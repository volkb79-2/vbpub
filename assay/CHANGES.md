# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs. A marked `backfilled-after-release` entry was generated after its immutable tag already existed.

## [Unreleased]

### Fixed
- B658: the release gate's controller reader now refuses a host configuration
  line it cannot interpret instead of skipping it and running with defaults.
  Its `tooling-tests` witnesses cover unsupported shell commands, a fatal
  `set -u` construct, and a legal newline in a controller path.
- B526: when a mutation run exceeds `max_mutants`, the progress `end` record's `candidate_total` is now the measured candidate inventory (with `candidate_total_exact`, false when it is only a lower bound) instead of `max_mutants + 1`. The count is also bounded: it runs only with a progress stream, gets at most a tenth of the remaining lane time and at most 60 seconds (a limit checked between files, and inside a file by adapters that check the deadline, so a step already running can pass it), and a failure of the count leaves the outcome alone; the time it spends comes out of the lane's budget. The verdict is unchanged: `candidate_count` stays the `max_mutants + 1` refusal sentinel.
- B649: when the lane deadline ends in an R2 step after a passing R0 and before a mutation payload exists, the run renders `BUDGET_EXCEEDED`/`LANE_TIMEOUT` as before, and `assay verify` now accepts that verdict instead of rejecting the runner's own artifact. Beside a non-passing R0 only the identical pair is accepted; B652 records the cleanup case that stays refused. An older `assay verify` still refuses the shape.
- B646: an ingested mutation lane whose report file exists but is empty, is `{}` or otherwise does not match the declared format's signature still renders `ERROR`/`FORMAT_MISMATCH` — the outcome and the reason code are unchanged — but `assay verify` now accepts that verdict instead of rejecting the runner's own artifact. Beside a non-passing R0 the verifier still rejects it, as it does for every post-baseline-only terminal.
- B644 (tests only; no `assay/src` change): the real pytest child's environment and its timeout handling are each built by a helper with its own assertions, the child's `PYTHONPATH` is the plugin directory only, and the mutation import walk is tested with a `package=` keyword that names another package.
- B186: a mutation-state record whose diagnostic-only `resources` value is malformed is now a rejected record, not a fatal error: a resume counts it in `rejected_total` and re-executes the candidate. A record that contradicts the identity it is filed under still fails the lane.
- B555: an ingested mutation lane whose command exits 0 but writes no report at all now reads as `ERROR`/`UNREADABLE_ARTIFACT` instead of a payload-free `NO_MEASUREMENT`/`EMPTY_COVERAGE` that `assay verify` rejects. This changes the outcome consumers see for a missing report; it is still never a pass.
- B571: judge temporary directories carry a locked owner marker, and the start of a run or plan removes marked, unlocked directories directly under the temporary root that are older than their recorded lane budget. Directories without a marker, including earlier leftovers, are left in place.
- B597: a candidate stopped by the armed no-progress wall stop is dispatched after the other pending candidates on the next resume, so a repeated stall no longer keeps later candidates from running. The run still ends at the stop and saves no candidate record.
- B637/B638: the lane cut-off and no-progress wall-stop messages no longer promise a retry on resume. They state that the cut-off attempt saves no record, that a candidate with no saved record runs again, and that a record saved by an earlier attempt is kept under the usual resume rules. Resume behaviour is unchanged; B638 records the decision to write no record, not even a `budget_exceeded` one, for a cut-off attempt (the lane result still lists a cut-off first attempt as `budget_exceeded`).
- B625/B626/B627/B628/B629/B630/B636 (tests and test comments only; no `assay/src` change): the judge digest is shown to consume the infrastructure digests; the accepted set of linked SPEC destinations and the full provenance strength order are pinned; the stored-hint real-path test writes the prior record with the production writer and asserts the lookup counts; the real pytest child drops every `PYTEST_*` name, disables plugin autoload and reports a readable timeout; the mutation import walk reports only assay's module and covers `__import__` and relative `import_module`.
- B634/B635/B581/B592/B640 (gate shell and gate tests only; no `assay/src` change): `cgroup-parent.sh` reports a probe capture file it cannot remove, with its path and the captured inspect stderr, instead of an ownership failure; `release-gate.sh` reads the controller values NUL-separated, so a newline in one value no longer shifts the others, and signals the remote client or heartbeat only while bash still lists it as a running job; a teardown helper in the self-qualification container test also accepts a process that exits while it is being read.
- B631/B632/B633 (gate tests only; no `assay/src` change): the lane coverage check now also collects `*_test.py` files, counts only pytest's positional arguments as run (and refuses `--ignore`, `--deselect`, other unknown options and shell operators on the pytest line), also fails on lane scripts or pytest configuration it cannot read reliably (here-documents, shell blocks, `PYTEST_ADDOPTS`, other invocation forms, `addopts`, collection hooks), and requires every exclusion to carry a reason kind from a closed set; the 15 not-yet-evaluated files are tracked by B639.
- B576/B601/B608 (test- and tooling-only; no `assay/src` change): the import-contract walk of `mutation_store` now also reports `from assay import mutation` and `import_module("assay.mutation")`, each with a negative fixture; a new `gate/tests/test_gate_lane_coverage.py` fails when a `gate/tests` file is in neither the `tooling-tests` lane nor its exclusion table (with a per-file reason), and the lane now also runs `test_cgroup_parent.py`, `test_changed_tests_lane.py` and the new file; and `tools/cgroup-parent.sh` returns 3 when `rm -f -- "$stderr_file"` fails, so a failed capture-file removal no longer passes for an absent query container: there is no unmounted retry and the probe identity stays for the EXIT trap.
- The changelog fold preflight test (`gate/tests/test_changes_fold_preflight.py`) now copies every `wheel_pyprojects` file a copied project config declares (resolved against that config's directory, as cmru does), so cmru's dependency preflight sees the repository's declared wheel pyprojects instead of reporting them missing (test-only).

### Added
- B525: a native Python R2 lane whose argv names test FILES explicitly now warns before any mutant runs when a test file of the judged commit -- `test_*.py` or `*_test.py` anywhere under the lane's project directory -- statically imports a mutated target while the argv neither selects it nor declares it with a per-file `--ignore`. The warning (count, each `test file -> target`, the remedy) goes to the diagnostics stream, the run's outcomes and exit codes are unchanged, and the same text is appended to a non-`PASS` R2 claim's `detail` after any detail it already had, under the existing 2048-byte bound. `judge.mutation.strict_test_selection = true` (opt-in, absent means false) refuses the same omission as `ERROR`/`BAD_LANE_CONFIG` before discovery; the loader refuses that key where the check cannot run (not `judge.language = "python"`, argv that does not invoke pytest, a pytest option assay cannot read, ingested R2) and accepts it on a readable pytest argv with no positional test file; an appended argument that makes the options unreadable refuses a strict lane at run time. No verdict schema, reason code or new field: the declared `--ignore` is already on `argv_declared`. Limits, documented in `docs/CONSUMERS.md`: indirect and relative imports, shell- or script-wrapped argv, other languages, ingested lanes, directory-only and `-k`/`-m` selections, a passing verdict (stream only) and merged shard results.
- B573: `run-gate changed-tests --base <ref>` runs the test files the branch added or changed. `tools/changed-tests-select.sh` selects them from git (`<base>...HEAD`, `test_*.py` under `tests/`, `gate/tests/` or `analysis/tests/` outside `tests/fixtures/`, deletions and renamed-from paths excluded) and the lane runs exactly those in `tester-unified`. A new test file was in no `tooling-tests` selection, so no short pre-merge lane ran it; the release-sized `tester-unified` and host qualification lanes, which run whole suites (`assay.toml` runs `pytest tests gate/tests`), already ran it: `tests/core/test_mutation_carry_forward.py` passed every `tooling-tests` run and failed 8 tests on its first host qualification. The lane selects by FILE ONLY, so a change to a conftest, helper, fixture or source file selects nothing, and an empty selection passes having run nothing. It fails closed on any git error rather than reporting an empty selection, and it is diagnostic pre-merge evidence, not a qualification or release receipt.

### Fixed
- B600/B602/B603 (consumer-visible effect): the resume component-digest sidecar now carries a checksum binding its components to the judge it is named for (schema `assay-judge-components/3`), and only the current `.diagnostics/judge-components/<judge>.json` path is read. A sidecar written by assay 12.4.1 is no longer used, so the first resume that rejects such records after upgrade reports the component digests as unavailable; record acceptance never depends on the sidecar.
- B611/B620/B615 (test-only; no runtime change): the campaign-deadline scope test now asserts both directions and goes red on either wrong carry (deleting the `expiry_scope` argument, or copying it unconditionally), so it no longer passes by the constructor default; the infrastructure-identity test runs `_infrastructure_identity_digests` and feeds its digest to `judge_sha256` for the absent-from-`env_effective` refusal, which names the fact and never its value; SPEC reference validation reads a linked label without its Markdown destination, so `SPEC [ID](SPEC.md#anchor)`, `[SPEC ID](SPEC.md)` and `SPEC [ID][ref]` validate while `SPEC [IDx](...)` and `[SPEC IDx](...)` still fail.
- B574: a chained carry no longer aborts when the stored record's provenance `match` is `hint`. Both the survivor path and the kill path keep the weaker of the stored and the current match, and ranked them through a three-value tuple that omitted `hint`, so a valid stored record raised an uncaught `ValueError` and ended the run. One module constant `_PROVENANCE_MATCH_ORDER` (`exact-id`, `locus`, `window`, `hint`) now ranks both sites; `hint` is only a stored value, because a current lookup still reports three kinds. Nothing writes `hint` today; P-assay-13 will.
- B578 (extraction gap only; `Status: OPEN`): `first_failing_test` names the first test the plugin reported as failed in `setup`, `call` OR `teardown`, not only a failed `call` phase. A fail-fast (`-x`) candidate stops on the first failed report of any phase, but the plugin writes `call` as `test` and the other two phases as `phase`, and the reader selected only `test` records -- so a suite failing in a fixture's setup or teardown exited 1 with `first_failing_test: null`. With no `test` record at all (the first test failed in setup) the reader now ignores a foreign producer's stamped pid when the session owner is stamped. A name from `setup` or `teardown` shows which test failed first, not that the mutant caused it: the classification rule for an unattributed non-zero exit (B578 Wanted 2/3) is still open and belongs to P-17.
- B617: linked-directory contents and resolved infrastructure values now contribute to native-R2 judge identity by default. Every lane declaring `link_paths` or a hashed infrastructure fact gets a one-time cache miss and re-executes stored candidates; a release already does this through `tool_version`. Infrastructure facts can opt out per fact with `{ source = "required-env:NAME", identity = false, reason = "..." }` (a required, non-empty one-line reason). Run-Gate's R2 lane passes `GIT_CEILING_DIRECTORIES` through `env_passthrough` alongside the host scratch path, so that value is hashed; shard workers need the same effective value or cross-host merge refuses. Linked content can change during the digest scan, yielding a digest of a state that never existed, possibly a prior state, and allowing a stored kill or survivor to be reused.
- B621-B624 (test-only; no runtime change; `assay/src` unchanged): the B578 real-behaviour test now bounds its pytest child with `timeout=120`, turns `TimeoutExpired` into a failure message carrying the child's output, drops `PYTEST_ADDOPTS`/`PYTEST_PLUGINS`/`PYTEST_DEBUG`/`PYTEST_CURRENT_TEST` from the child environment and pins its config discovery with `-c pytest.ini --rootdir`; a relayed xdist setup failure in a stream with no `test` record is pinned to the owner-stamped relay rather than the worker record; a new test compares `_PROVENANCE_MATCH_ORDER` with `_PROVENANCE_MATCHES` (same values, no duplicate, `hint` last), going red on a vocabulary-only addition; and a stored `hint` kill reaches `Hint.match == "hint"` through the real matcher and the real record loader, with no stub of either, going red on a current-match-only ranking.
- fix(assay): disclose unwatched R3 canary halves and binding budgets (69942c7c0)
- fix(assay): print a usable carried-survivor rejudge command with the lane and explicit state directory (9e90d160b)
- fix(assay): identify per-attempt canary budget expiry when it is the nearer deadline (4ee6a6c0c)

### Testing
- test(assay): pin and document the existing native-R2 tail-retry admission (B583/B595; no behaviour change, gate evidence pending)
- test(assay): accept canary progress after mutation end (8ab930f08; gate evidence pending)
- test(assay): preflight two consecutive CMRU changelog folds against docs tests (B596)

### Documentation
- docs(assay): lower the cargo-mutants lane template floor to 25 s (B560; multiplier 10 unchanged, consumers change their own lane argv, the timed hostobs rerun stays owed)

<!-- cmru: release history -->

## [12.4.1] - 2026-11-28
<!-- cmru: generated -->
<!-- cmru: source-end=e94f74ebc376e9c5cb968f28381ca83b2e94f1c7 -->

### Fixed
- fix(assay): track B577 component sidecar evidence (45bff0aa6)
- fix(assay): isolate judge diagnostics from record commits (ebd069b5f)
- fix(assay): harden B577 passthrough diagnostics (66e3ccb6e)
- fix(assay): diagnose B577 resume judge mismatches (754d2761a)
- fix(assay): read Docker's absent statement from a file, with no pipeline (B599 review) (353b1fce6)
- fix(assay): compare Docker's absent statement byte for byte (B599 round-3 review) (aa2a1ab85)
- fix(assay): require exit 1 and the exact absent statement for the B599 probe (6104416d6)
- fix(assay): accept Docker's real absent-object answer for the B599 probe (efa9aae16)
- fix(assay): retain ambiguous unit probe ownership (c93755545)
- fix(assay): count reclaimable cache in B105 admission (b427d48d9)

### Documentation
- docs(assay): file B610 coverage gate and closure (428c67614)
- docs(assay): file B609, one shard judged one mutant two ways (acbd8bfc0)
- docs(assay): file B577 review follow-ups (c0f4b836c)
- docs(assay): describe isolated judge sidecars (54fc513f2)
- docs(assay): file B608 and name the B599 capture fix commit (79dde954a)
- docs(assay): document B577 migration and digest limits (d19934d73)
- docs(assay): close B577 resume identity entry (928c471f4)
- docs(assay): record the B599 round-2 closure references (60c0802b3)
- docs(assay): record the B599 fix-forward references (964c59d6c)
- docs(assay): file B601, tooling-tests lane runs only part of gate/tests (721e647b7)
- docs(assay): record B599 review fix references (8f561676f)
- docs(assay): mark B599 issue as historical context (a7910db6b)
- docs(assay): close B599 reclaimable headroom backlog (1f2b75f51)
- docs(assay): file B600, advisory-budget comment wording (P-assay-4f review low) (9e2ec7cb7)

### Testing
- test(assay): close B577 component sidecar coverage gap (739c3793d)
- test(assay): pin B577 review findings red (aee37b238)
- test(assay): cover B577 privacy and hostile diagnostics (79136e9ff)
- test(assay): pin B577 resume identity diagnostics (0600b4c85)
- test(assay): a failing text tool must not turn Docker's exit into definite absence (red) (9822c7ead)
- test(assay): extra stderr bytes after Docker's absent statement must stay ambiguous (red) (a822202f4)
- test(assay): require an exact absent answer for the B599 probe (c4dc20c85)
- test(assay): pin the real Docker absent-object shape for the B599 probe (2ee5aa9a4)
- test(assay): fix generated probe busctl stub (a6b9f193a)
- test(assay): pin B599 probe cleanup and reader execution (f94090150)
- test(assay): cover reclaimable B105 headroom admission (c0f7817d2)

<!-- cmru: pending release notes begin -->
### Fixed
- fix(assay): include reclaimable file cache and slab in B105 RAM admission
  (B599)
- B610: add behavioral coverage for every B577 component-sidecar line and branch missing from the 12.4.1 self-qualification-provisional run (739c3793d).
- B577: the `PYTHONPATH` entries Assay itself injects (run-local plugin
  directories) are no longer part of the native-R2 judge identity, so they no
  longer make a resume reject stored records. A consumer's own `PYTHONPATH`
  change still changes the identity. A passthrough variable with non-UTF-8
  bytes is accepted.
- B577: when a resume rejects records for a judge mismatch, the `resume`
  progress event and stderr name the differing components, never a value or a
  value fingerprint. **Only `PATH` and `PYTHONPATH` receive per-name
  passthrough value digests**; the other passthrough variables share one
  digest. The digests are stored in
  `.diagnostics/judge-components/<judge>.json` inside the state store. A store
  without usable metadata reports the components as unavailable.

### Upgrade notes
- Records stored by an earlier Assay release are not resumed: the Assay version
  is part of the judge identity, so they re-execute, as after every upgrade.
- Independently of the version: on the first resume under the new identity rule,
  old records whose judge included run-local assay-injected `PYTHONPATH`
  entries re-execute once,
  including when `PYTHONPATH` was absent before injection
  and not passed through. A present non-passthrough consumer
  `PYTHONPATH` and plans with no Assay insertion are unchanged by this rule.
  Records made under a stale post-resolution `PYTHONPATH` snapshot also miss
  once when the current value differs from the recorded insertions.
<!-- cmru: pending release notes end -->

## [12.4.0] - 2026-11-27
<!-- cmru: generated -->
<!-- cmru: source-end=92203057faa57b12f345321dc8dfa7fc2a562b87 -->

### Fixed
- fix(assay): drop the redundant advisory-warned flag (6c51ecf6b)
- fix(assay): inspect opened event stream descriptor (36b1143d6)
- fix(assay): disarm progress bounds for broken event streams (37980e741)
- fix(assay): keep event reader progress cumulative (4876ff7fb)
- fix(assay): keep event progress monotonic across resets (32575b3a3)
- fix(assay): keep injected liveness for idle lanes (13053b72a)
- fix(assay): stop armed candidates stalled without progress (b34868fa7)
- fix(assay): attribute liveness records to session owner (7010cc267)
- fix(assay): preserve release gate signal diagnostics (d3d828b3d)
- fix(run-gate): close the RG-320 delta review findings (controller fix-forward) (5ea5145d6)
- fix(assay): clear reaped release client before heartbeat stop (6fe093201)
- fix(run-gate): close RG-320 P1 review findings (3b2076056)
- fix(assay): a silent defaults import names its exit status (B579 round 3) (d2efe71a0)
- fix(assay): the heartbeat trap names only jobs its own loop owns (B579 round 3) (ae997bd6f)
- fix(run-gate): arm container stall watch by runner (2e84cedaf)
- fix(assay): S2's test_start hook must join the witness liveness pin set (325bdf3ca)
- fix(assay): name the defaults temp-file failure, and correct which check runs first (f6b8be0c0)
- fix(assay): release-gate heartbeat trap never signals the inherited $! (B579 round 2) (fe15f0efc)

### Changed
- assay: credit pressure in no-progress stop (c751a6b19)
- chore(assay): raise the self-qualification-provisional lane budget to 150m (29a898d57)
- Revert "test only: restore the old order for the red proof" (9300d52ca)
- test only: restore the old order for the red proof (a42c55662)
- Correct B577 PYTHONPATH workaround (1b15e891b)
- Document P4 liveness limits and cleanup (699610357)
- Bound compacted liveness evidence (3390e291c)
- Fix per-test CPU window timing (777e3f666)
- Fix per-test liveness windows (7400360ff)
- chore(assay): add mutation_runtime.py to every whole-target judge lane (d4b61b1e6)

### Documentation
- docs(assay): add --only-candidates evidence under B532 (23981d8ab)
- docs(assay): refresh P4 review test line references (74b7cafca)
- docs(assay): file B599, B105 headroom counts file cache as used (c7eb90044)
- docs(assay): clarify fallback ends the mutation sweep (23ee40754)
- docs(assay): disclose liveness wall fallback risk (5874b40c4)
- docs(assay): record P4 follow-up backlog closure (66457dfd0)
- docs(assay): disclose P4 liveness stop behavior (edb509410)
- docs(assay): fix the A3 review findings that are text only (B596 facts, CHANGES entry, Rust R2 status wording, B593/B595) (87a64954c)
- docs(assay): fix rejudge guidance and file A3 findings (2cf8f00d8)
- docs(assay): address P-assay-14c review findings (e621058d0)
- docs(assay): close B591 review follow-ups (25d3890c4)
- docs(assay): file B590 and B591, P-assay-14b final-review follow-ups; fix B581 citation (78b9e4a2f)
- docs(assay): B579's round-3 commits in its status line (9ce67a977)
- docs(assay): the release gate's exit-code split, B581's citations and CHANGES (ea7f6e542)
- docs(assay): A2 — the one v21 delta amendment (wall-stop result, timeout kills, P-13 decoupled) (d937b74be)
- docs(assay): S4 language matrix generated from one code source, advisory-budget migration note (73d9b3ade)
- docs(assay): design — effective CPU time (A1) (a8ff8fde8)
- docs(assay): design — effective CPU time (A1) (cc0fcb0ae)
- docs(assay): SPEC TIM-030 — CPU normalization unit is the recorded Geekbench major's reference machine (01524eb6a)
- docs(assay): SPEC.md fix round 1 (independent review findings F1-F23) (d66a8094e)
- docs(assay): SPEC.md chapters 5-9 (store, liveness, time semantics, CLI, consumer contract) (72480d0a6)
- docs(assay): SPEC.md chapters 0-4 (purpose, rigor, verdict, judge identity) (26c3013ab)

### Testing
- test(assay): cover remaining R1 liveness evidence branches (b7ca0b87f)
- test(assay): cover event reader open races (e5c176cd4)
- test(assay): expect cumulative reader counts (fa25982ee)
- test(assay): exercise liveness stop in parallel mutation run (f6e397d0e)
- test(assay): cover liveness event reader resets (1647b43d9)
- test(assay): refresh liveness reader and coverage pins (c56273ab5)
- test(assay): read the one-time Rust baseline CHANGES entry from the whole history, so the next release does not fail the docs lane (153737031)
- test(assay): pin liveness progress to session owner pid (b9b4c775f)
- test(assay): pin B590 reaped client signal window (7792fba2d)
- test(assay): pin the reverted branches the round-2 review found, and shellcheck both scripts (c92c9556c)
- test(assay): S1's pressure test asserts the CPU evidence policy, dropping an unused local (b1a6bee88)
- test(assay): window-host budget-kill test no longer races process START-UP (14f81bb97)
- test(assay): S3 advisory-vs-binding budget regimes, hung rejudge/resume, B581/B582, protocol /3 (3bab655a1)
- test(assay): S2 per-test CPU bound tests (looping, slow-but-under, unknown nodeid, xdist, overlap) (25af53625)
- test(assay): S1 CPU-without-progress bound, monotonic CPU series, compacted trace (567fe9e22)

<!-- cmru: pending release notes begin -->
### Changed
- `self-qualification-provisional` keeps a 150-minute assay-command budget
  (was 60) and its campaign expiry is now 3 hours from init (was 2). A loaded
  gate host needed 1991 s for the baseline alone and the lane ended
  `BUDGET_EXCEEDED` before the canary finished
  (`rgw-self-qualification-provisional-20261126T225114-v1001`). The whole
  container invocation is bounded by its 3-hour inner command cap; Run-Gate's
  outer budget is 210 minutes. The effective total is therefore at most 3
  hours from container entry, including setup and finalization, while the
  assay command itself remains capped at 150 minutes.
- A native Python/pytest R2 lane now detects a candidate that stops making
  progress, instead of ending it on elapsed wall time. The idle,
  CPU-without-progress, and per-test bounds are reported as `hung` (never
  `killed`) and both new decisions are accepted by the durable evidence path,
  resume and `--rejudge-outcome`:
  * **CPU without progress** -- process-tree CPU seconds since the last
    COMPLETED plugin event (a `test` or a `phase` report; stdout/stderr growth,
    `test_start` and `test_finish` do not reset it) exceeds `max(3x baseline wall,
    baseline wall + 60s)`. The CPU series is monotonic: a descendant exiting
    banks its peak instead of lowering the total, so a spinning candidate
    cannot erase work it did. It ignores pressure state entirely -- no pause,
    no eligibility.
  * **Per-test CPU bound** -- while exactly one test is in flight, CPU seconds
    since its `test_start` exceed `max(10x that nodeid's baseline
    setup+call+teardown seconds, 60s)`. Skipped under xdist and when more than
    one test is in flight (the process-tree bound is then the backstop), and
    skipped for a nodeid the baseline never measured. The evidence names the
    nodeid, the bound and the measured value.
  * The existing pressure-adjusted idle rule is unchanged.
  * An armed watch also has a no-progress wall stop: when no completed
    `test`/`phase` event arrives for four times the CPU-without-progress bound,
    the attempt ends unclassified as `BUDGET_EXCEEDED`/`LANE_TIMEOUT`. It
    writes no candidate result or mutation bucket and is retried on resume; it
    is neither `hung` nor `budget_exceeded`. It does not depend on candidate
    CPU readability. Its clock uses the pressure-credit rule described under
    Known issues below. The CPU and per-test `hung` bounds and lane deadline
    still win when they fire first.
  A retained resource trace is now COMPACTED past its 1024-sample cap instead of
  being marked incomplete, so no hang verdict is disabled by trace length and
  the stored evidence stays bounded.
- `judge.mutation.budget_per_candidate` is **advisory** for an armed watch
  only after that candidate's process-tree CPU is readable; if its CPU remains
  unreadable, the budget binds at runtime. The `plan` record reports
  plan-time eligibility only, based on liveness injection and baseline plugin
  records. Whether a candidate's budget is advisory is decided at runtime
  after its CPU reads. One WARN is printed the first time a candidate overruns
  an advisory budget. `budget_per_candidate = "none"` is still refused under
  `budget = "unbounded"`: unbounded admission is unchanged, and its
  docstring/message now describe the advisory semantics.
- README publishes a generated "what each runtime actually watches" matrix
  (anchor `#mutation-runtime-matrix`), rendered from
  `src/assay/mutation_runtime.py` and pinned byte for byte by
  `tests/core/test_mutation_runtime_matrix.py`. It corrects a stale cell: SQL
  never produces a `hung` result, because liveness is injected only for a
  Python/pytest lane. `docs/CONSUMERS.md` gains the advisory-budget migration
  note, and `docs/DESIGN-GUIDE.md` explains why the matrix is generated. The
  `assay-capabilities/2` output is unchanged.

### Fixed
- The CPU-without-progress bound no longer loses a descendant's work when that
  descendant exits mid-candidate (the process-tree total used to drop, which
  could have handed a spinning candidate a "no CPU burned" verdict).
- A resource trace longer than 1024 samples no longer disables the hang
  verdict it supports.
- The `[10.1.0]` entry's `--resume --rejudge crashed` is wrong: `--rejudge` takes candidate ids.
  Use `--resume --rejudge-outcome crashed`; README, CONSUMERS and DESIGN-GUIDE are corrected. The
  carried-survivor note no longer names the nonexistent `--rejudge-carried`; it prints
  `assay run <lane> --resume --rejudge-outcome survived`. The README's Rust support row now says
  that real Rust R2 qualification passed and that hostobs has a hand-run lane.
- release-gate.sh (B579 round 2 and round 3): a failed defaults import names its own cause,
  including a temporary file that cannot be created and an import that dies printing nothing;
  the heartbeat trap signals only a job its own loop owns. The failure branch used to quote the
  import's last stderr line, so an import killed with no output (a host SIGKILL or a cgroup
  OOM-kill) left the reason empty and both consumers reported `DEFAULT_HOSTS resolved to an empty
  path`, a path nothing supplied; it now falls back to `remote-gate.py defaults import exited
  <status>`, and an unreachable `TMPDIR` is reported as `cannot create a temporary file for the
  remote-gate.py defaults import`. In 12.3.0, the heartbeat trap signalled the `$!` inherited
  from the wrapper (the `remote-gate.py` child) if interrupted before the loop's first sleep;
  this entry fixes that by taking targets from the subshell's own job table
  (`jobs -p`) rather than `$!`, so it can name a live sleep this loop owns or nothing at all,
  never the pid `wait` just reaped. CONSUMERS.md no longer says a missing
  `remote-gate.py` is judged after the settings (it is judged before them, exit 3, and the CMRU
  binding after), and it documents why the two `mktemp` failures exit 3 and 2 respectively. New
  pins: the heartbeat trap window and its live sleep, the reader's `-e`-free `set -uo pipefail`,
  an unusable explicit `REMOTE_GATE_OUT`, set-but-empty explicit values, a failing
  module-defaults import and one that prints nothing, and the missing-script ordering.
  `release-gate.sh` is shellchecked by the suite too. The B579 changes do not alter the lane's
  exit status, cancel path or heartbeat interval.
- release-gate.sh (B590): 12.3.0 kept `remote_gate_pid` set while stopping the heartbeat after
  `wait`, so a signal there could target the reaped client. The fix clears it before
  `stop_heartbeat`; Bash may still run a trap after `wait` returns and before that assignment.
  After the assignment, a signal still requests remote cancellation when run metadata exists,
  because a failed client does not prove the host job ended. 12.3.0 could also lose these
  messages when a signal arrived while `stop_heartbeat`'s stderr redirect was active; the fix
  saves the wrapper's stderr and restores it in the handler.
- assay's backlog frontmatter gains the `B580` line whose entry body already existed (filed
  2026-11-25, recorded in the 12.3.0 notes): a gap fill, with no code or behaviour change.

### Known issues
- The no-progress wall stop ends the mutation run with
  `BUDGET_EXCEEDED`/`LANE_TIMEOUT`, leaves the stopped candidate without a
  result record, and retries that missing identity on resume. With one job,
  if it is the first outstanding candidate, the same stop repeats on every
  resume and candidates after it remain untried. With multiple jobs, already
  in-flight candidates drain and persist their results before the fatal stop;
  unstarted candidates remain for normal dispatch on resume. Ending only the
  stopped candidate and continuing the sweep is the remaining design option
  tracked by B597.
- The no-progress wall stop uses the idle rule's pressure-credited clock after
  pressure data has produced one comparable interval. A comparable interval
  is one the resource comparator calls `clear` or `stalled`. Only `clear`
  intervals advance `liveness_clock`: any positive delta in host or cgroup
  CPU PSI (`some`), memory or I/O PSI (`some`/`full`), or cgroup CPU throttle
  counters (`nr_throttled`, `throttled_usec`) makes an interval `stalled` and
  ineligible. Missing, incomplete, reset, or mismatched snapshots are
  `unknown` and also ineligible. Before the first comparable interval the
  stop uses plain wall time, so pressure data that is unreadable throughout
  the run does not disable it. Once comparability has been established, later
  unreadable intervals remain `unknown` and pause the eligible clock; they do
  not restore the wall fallback. Sustained pressure can therefore delay or
  prevent the stop.
- The wall fallback can stop a candidate starved by host load when pressure
  data is never comparable: with readable CPU and no completed event, four
  times the bound can pass without the candidate receiving useful CPU. This
  ends the sweep as an unclassified lane timeout; it does not identify whether
  the candidate stalled or the host starved it.
- An event stream breaks after at least one record has been read if the file
  is replaced (device/inode change), truncated, vanishes, or cannot be read;
  its first appearance is not a break. From the detecting poll, the
  CPU-without-progress `hung` bound, the per-test bound, and the no-progress
  wall stop are disarmed for the rest of that candidate run, even if the file
  returns. The candidate budget then binds through the same path used when
  candidate CPU is unreadable. With `budget_per_candidate = "none"`, only the
  lane deadline remains. The idle rule keeps its origin/main current-file
  counting: a vanished file reads as zero and an empty return is not progress.
- Detection uses device/inode and length, not content comparison. A same-inode
  rewrite that is not shorter than the reader's offset between polls looks
  like an append, so candidate code can forge progress; B585 tracks this limit.
- The CPU-without-progress threshold is derived from baseline **wall** seconds
  (`max(3 x baseline wall, baseline wall + 60s)`) and compared with
  process-tree CPU. This is lenient for a serial suite because tree CPU grows
  no faster than wall time. A parallel suite can consume more baseline tree
  CPU than wall time, so a healthy candidate can be stopped as `hung`; this
  never counts as `killed`.
- The per-test threshold (`max(10 x that test's baseline seconds, 60s)`) is
  also compared with process-tree CPU. Background processes, tests that fan
  out far beyond 10x, or setup cost moving to another nodeid under randomized
  test order can stop a healthy candidate as `hung`.
- The P4 behavior is not yet synchronized with SPEC LIV-070/075/080 and
  LIV-110..140. Backlog B584 tracks that documentation update.
<!-- cmru: pending release notes end -->

## [12.3.0] - 2026-11-25
<!-- cmru: generated -->
<!-- cmru: source-end=95aa79347c6ac6c1627287b6cdf3203719657c3d -->

### Added
- feat(assay): publish store-combine capabilities v2 (c591cc3ce)
- feat(assay): add owner manifest store combine (f3ccc12fa)
- feat(assay): expose prior kill hints without changing replay (58d2cb4be)
- feat(assay): compose carry-forward across campaigns (fddaa3bfe)
- feat(assay): record loci and schema 2 carry-over (60ca3f8ae)
- feat(assay): add pure candidate locus keys (B561 WP1) (451f85f59)
- feat(assay): B245 U5c: zero-mutant synthesis (absent report + exit 0 + changed_lines handoff => INCONCLUSIVE/NO_MUTANTS with report_absent; every other absent state stays fail-closed) (bc39035b4)
- feat(assay): B245 U5b-2: changed-diff production, argv placeholder substitution at the process boundary, judgment.r2.changed_diff (806cc462a)
- feat(assay): B245 U5b-1 lane-load validation of the {assay.changed_diff} argv placeholder (design 2.2): whole-token, once, required on cargo-mutants changed_lines, refused elsewhere (4f025e593)
- feat(assay): B245 U5a-2 step C (part 1): workspace root read from the committed blob; end-to-end run_lane tests over the real cargo-mutants cases (51f33ee63)
- feat(assay): B245 U5a-2 step B (source): post-run directory state reader, R2 directory ingest, workspace-root anchor, content_tier per-mutant-diff (b5951959d)
- feat(assay): B245 U5a-2 step A: runner wiring of the cargo-mutants directory artifact (59fadbda1)
- feat(assay): B245 U5a-2 step 4: read_verified forwards the command window to windowed readers (e175d4034)
- feat(assay): B245 U5a-1 lane-load validation of a cargo-mutants-outcomes lane (92c212559)
- feat(assay): B245 U4 the cargo-mutants-outcomes R0 result-report reader (5f175ae3e)
- feat(assay): B245 U3b binding of cargo-mutants mutants to committed bytes (spans, genre, diff tier, sources); tests for U3b still to come (6946079b0)
- feat(assay): B245 U3a cargo-mutants outcomes.json grammar, D5 status normaliser, directory-kind format registry (d12384277)
- feat(assay): B245 U1 safeio directory-artifact reservation (reserve_directory_output, DirectoryArtifactReservation, ABSENT), B049 replaced-directory check factored into a shared module function (cbff3c571)
- feat(assay): add Rust R1 adapter (B243) (0a7351c4c)
- feat(rust): add offline tester image and hostobs baseline (B242) (49633252d)

### Fixed
- fix(assay): release-gate refusal sources, controller read, and cancel races (B579 round 1) (7ef807f80)
- fix(assay): cover merge-manifest state-root refusal (48e1b3538)
- fix(assay): make manifest refusals keyword-safe and write-free (29addc196)
- fix(assay): keep the weaker chained carry link (c0d77bd4e)
- fix(assay): preserve original carry-forward provenance (1d1f5d963)
- fix(assay): simplify B556 snapshot OSError detail (ec8ebe634)
- fix(assay): drop per-version R2 waiver window (aa13d96a8)
- fix(assay): mark baseline phase before liveness temp dirs (ab76d8785)
- fix(assay): campaign analysis reports a schema-2 same-judge carry_over (from == into) as an import: the writer emits one on a deadline-binding change (7a76e3bea)
- fix(assay): a schema-2 carry_over with from == into is a current-judge replay in the campaign analysis (c7b9b2206)
- fix(assay): classify campaign carry-over replays (5e06d2dea)
- fix(assay): payload sort key never raises on hostile class metadata; record the no-raise contract in CHANGES (4cb393c97)
- fix(assay): pin candidate locus no-raise data boundary (cb13b9622)
- fix: reject non-UTF-8-encodable locus strings (8ff8e3d84)
- fix(assay): harden candidate locus segment parsing (d958ab135)
- fix(assay): B245 U5b review: the handoff diff is re-read after the baseline unit (size+sha256, O_NOFOLLOW; a rewritten/missing file makes R2 ERROR/UNREADABLE_ARTIFACT), diff write failures are a lane refusal, R3 beside the placeholder refused at load, rename test pins --no-renames, unreachable clause dropped, schema/config text corrected (56f2b8f38)
- fix(assay): B245 U5a review round 2: lane-load refusals (-o spelling, --output after --, artifact inside a source root), content_tier validated, directory ceilings as module constants with oversize tests, placeholder-refusal scope documented, CHANGES/design/B555 corrected (d767df007)
- fix(assay): B245 U5a review round 1 (partial): cargo workspace root resolved before the command (lane-level BAD_LANE_CONFIG, verifiable), manifest size/symlink/[workspace]-table rules, backward clock step is an unusable report, consume memo cleared on every path; tests pin findings 1-5 and 8 (079801bee)
- fix(assay): B245 U5a-2 an absent cargo-mutants report fails closed as ERROR/UNREADABLE_ARTIFACT (verify rejects the payload-free NO_MEASUREMENT beside a PASS R0); decode the file-kind report first again; CHANGES, B245 status, B555 filed for the file-kind twin (6bb5c4d5e)
- fix(assay): B245 U4 review: config refuses result_report cargo-mutants-outcomes until U5a; ASCII-only stamps, same-instant span test, memo note, import edge (c64c9bd6e)
- fix(assay): B245 U3b review: tie mutant replacement, name and removed lines to the diff exactly; bounded span check, unmeasured phase shapes, column pins, run_cwd note (02f83096a)
- fix(assay): B245 U3c review fixes: refuse directory-kind format at config load, harden outcomes.json grammar (2916ff807)
- fix(assay): B245 U3a cargo-mutants grammar refuses a non-string summary as unreadable (was TypeError); pin the config remedy text, directory-kind format load split, and the U3b stub (d068ab215)
- fix(assay): B245 U2 review findings: changed_diff is a changed_lines-mode field, report_absent pins cargo-mutants/outcomes.json, newline-strict new schema patterns, reuse docs match the code, mutation-survivor tests (d2b00ce0b)
- fix(assay): B245 U1 review round 1: strict-UTF-8 and non-str member names refuse, non-ENOENT lstat errors refuse, arm re-checks <out> is empty; FIFO, chmod and intermediate-component tests (84d70126e)
- fix(assay): B552 review round: assay_analysis campaign reconstructs a delegated base the same way, plan-path and diverged-base tests, stale docstrings, B105 line map (5cfb6fbf6)
- fix(assay): a delegated request base is honoured on a merge-commit HEAD (B552, run-gate RG-272) (94809846b)
- fix(assay tests): never inherit the host CoW area (MDT_COW_ROOT) in the suite (1e5a5b24f)
- fix(assay-tests): make the self-lane refusal fixture runnable in the container lane, and put the file in that lane (B536) (5357e11c6)
- fix(assay): bound the P22 source bootstrap and refuse a plain repository's unsafe topology before any git child (B226) (593f82454)
- fix(assay): split the end record's budget_exceeded count into dispatched and never-started work (B524) (0816fc1e7)
- fix(assay): publish the /proc state letter for leaked descendants, and accept the argv the schema never declared (B234) (27b556943)
- fix(assay): plan answers unsupported for an ingested R2 lane instead of raising TypeError (B215) (699fbc7d2)
- fix(assay): review fixes for the Rust R1 adapter (B243, B547) (77dea4c3b)
- fix(assay-tests): skip unreadable unrelated proc entries (c8678cb0c)
- fix(assay-tests): unblock R2 from ambient tags and leaked test children (866ce0999)
- fix(assay): guard launcher cleanup by process identity (9648ffc35)
- fix(assay): use split process cleanup for completed log client (ffa056a26)
- fix(assay): launcher cleanup signals every background client before waiting for any (FL-03 / TP-02) (8ca145ccd)
- fix(rust-r1): close review documentation findings (aac50e980)
- fix(assay): include Rust parser in qualification scope (a12844fee)
- fix(docs): complete host and key scrub in persisted evidence (176e5ad15)
- fix(docs): complete host and key scrub in persisted evidence (35a98f69a)
- fix(docs): scrub evidence paths and reconcile persistence inventory (6cb74ce43)

### Changed
- release-gate: resolve the remote settings from one source, refuse all at once (B579) (38598081d)
- assay backlog: B577 evidence (relative PYTHONPATH did not restore seeded resume) and B580 (verdict lacks resume counts) (db833c14b)
- release-gate: heartbeat the remote wait, and validate its interval (B579) (58ef72042)
- refactor(assay): centralize mutation store combine stages (095c2e6bd)
- style(assay): restore class spacing after store extraction (38aad6ecb)
- refactor(assay): retarget mutation store tests (54223f93d)
- refactor(assay): retarget mutation store consumers (34dd91982)
- refactor(assay): group record judge facts in RecordContext (9f6140c80)
- refactor(assay): extract mutation state store (8165c8c9a)
- refactor(assay): re-express carry-forward on WP2 provenance (bcd9f7962)
- assay(B571): independent-read fixes (bugfix type, TMPDIR condition, prune names, stmtpos site, close-when scope) (e15d320df)
- assay(B571): file the judge temp-directory leak into the run-gate scratch (0dbbc07a0)
- assay(B563): schema-1 positive control uses distinct from/into digests (review) (b45c5a123)
- assay(B563): cover schema-1 carry-over read and reason-less provenance (self-qualification coverage gap) (28ce218ee)
- assay(B567): v21 delta list review round 1 fixes (P-assay-09) (2a095ee89)
- assay(B567): v21 verdict delta list (P-assay-09) (a98b20cb1)
- assay(B563): rejection rows fail on their own defect; positive control (1600733fb)
- assay: apply B563 review round 1 corrections (4f722514a)
- Unify the analysis package capability seam (a7390164f)
- assay(B562): WP0b replay pilot measurements (r = 3.81 s, 19/20 replay, Phase 2 parked) (5e8eb128e)
- assay: pin fresh record provenance absence (e647dd67b)
- assay: unify record provenance and make locus advisory (B563) (ff75288ad)
- assay(replay-pilot): pass --cli-case-partial to cmru, artifacts under assay/.assay, per-pick exit lines (0cdf418ec)
- Add versioned assay capability document (9ea09eb68)
- assay(B556): review r1 wording: fd path resolved at report time; phase comment (71009dbc3)
- assay(P-assay-03b): review round 1: exit 2 counts as a replayed kill; reconstruction test uses assay's own progress emitter (65db3da1b)
- assay(P-assay-03b): WP0b replay pilot tool and registered replay-pilot lane (B562 part 1) (7f1312251)
- assay(P-assay-07): review round 2 wording: shard slice ids from an empty state dir (3569e5f9c)
- assay(P-assay-07): review round 1: shard-safe seeding, strict vs lenient merge, hard-link .new, judge-bound completeness (4dc60962a)
- assay(P-assay-00): review nits: B561 close-when, B558 status, §3.3 stale-locus pointer (cfb14aed9)
- assay(P-assay-07): store note: host stores die with the throwaway checkout; agreed transport details (c63cbdf36)
- assay(P-assay-07): design note: R2 store of record (B562 part 3) (61459cf63)
- assay(P-assay-02): WP2 contract note: one provenance object, advisory locus (B563) (705e356eb)
- assay(P-assay-00): file B562-B570, amend B556/B558/B561, design note 2026-11-24 amendment (8cd2d0b47)
- Fix carry-forward across judge identities (257b3c255)
- Fix B556 review findings (70e9e19ee)
- assay: add carry-forward skeleton (149bdd262)
- Fix B556 snapshot OSError diagnostics (bcdd0d726)
- assay: bind locus records and index candidate sites (633823fee)
- assay: B105 exclusion lines follow the mutation.py import shift (B561 WP2) (8de421e8e)
- assay: P4 design note: scope the strict-mode kill invariants to release claims (D2), review fixes (587ca4a38)
- assay: P4 design note: second wording pass after the decisions (D1, D2, D6, order) (a46138b20)
- assay: P4 design note: remove stale open-decision wording after the operator decisions (review fixes) (bb28683a0)
- assay: fail closed for bare-CR candidate loci (6338fd253)
- assay: list candidate_locus.py in the four judge target sets (B561 WP1) (84d813ae2)
- Fix locus churn tool review findings (4dc35c5fc)
- assay: P4 design: operator decisions D1-D6 recorded (2026-11-18), B561 status (4625f9cbc)
- Add offline locus churn measurement tool (9feb5c35a)
- assay: P4 design note: fact-check corrections and specification gaps (section 8) (707378f38)
- assay: limit request-base diffs to judged paths (B558) (22af0e8ab)
- assay: backlog B561 (sub-file candidate identity / stale carried kills), pointer to the P4 design note (036ec3a75)
- assay: P4 design note: sub-file candidate identity for R2 carry-over (1f6866a7a)
- assay: K15 docs: two historical sentences say stayed-open (review nits) (4292c2421)
- assay: K15 closure docs: OOM wording limited to what was observed, start time, count reconciliation note, B559/B560 wording, stale K15 sentences (review findings) (7871ffb53)
- assay: K15 closed by the real hostobs R2 run (345 mutants, 17 min); backlog B559 (timeouts outrank survivors) and B560 (timeout floor does not follow the baseline) (6d1c1ff51)
- assay: B245 Status line: measured vs inferred wording for the memory-cancelled runs (91a6b9411)
- assay: K15 evidence wording: measured vs inferred, mutant proven for the captured run only, cap on the unmerged branch (review) (1c2c841c4)
- assay: K15 evidence: the runaway is a hang mutant of the hostobs client crate (captured /proc and sha256 evidence), typo (1232803bf)
- assay: K15 evidence wording per review (single sample, undetermined cause, real timings, evidence provenance) (65ec92922)
- assay: K15 evidence from the first hostobs assay-r2 runs (zero-mutant shake-down, three memory-cancelled attempts, the runaway client test) (52d7520aa)
- hostobs: declare the hand-run Rust R2 lane assay-r2 (assay B245 U8b) (f67bd5470)
- assay B556: root-cause wording (fd depth inferred for the real lane, trace pending) (373b0ee0c)
- assay B556: root cause of the dstdns errno-12 GIT_FAILED (root-owned files from the sibling runner), proposed dstdns diff, decision point (bdf2594b2)
- assay: backlog docs review fixes (no overclaim on descendants, honest timing, B557 names every window site) (326c7125e)
- assay: file B556 (non-git OSError reported as GIT_FAILED) and B557 (drop the per-version R2 waiver window); record the B245 U7 real run (2c91d37df)
- assay B245 U7: review round 2 (preflight tolerates stdout noise/No-mutants notice, wider import catch, corrected outliving-descendants risk note) (5a83e3b17)
- assay B245 U8a: review minors (README R2 qualifier, docstring wording, rust:-prefixed native refusal test) (1cef2a07b)
- assay: B245 U7 tighten two detector test expectations (teeth: 27 mutants killed) (8ea3b8f33)
- assay B245 U8a: register Rust at R2 (ingested cargo-mutants lanes only) in the CLI registry (a49f93be7)
- assay: B245 U7 review round (detector tests, --preflight, deviation evidence, per-case outcome/exit asserts, known risks) (68b15719e)
- assay B245 U6: close review findings (D8 timeout flags, tracked-out terminal, terminal precedence, member dirs, README/methodology Rust R2 status, docs test controls) (f4ffae80c)
- assay B245 U5c review: pin that only an absent report is synthesised; document the zero-mutant signal limits (2579289fe)
- assay B245 U7: qualify_rust_r2_real tool and rust-r2-qualification lane (9c82c4673)
- assay B245 U6: Rust R2 (cargo-mutants) consumer docs, lane template test, status text (00a5300e1)
- refactor(assay): B245 U5b-2 step 1: git.run_bytes is public (was _run_bytes), exported in __all__; B105 exclusion map re-keyed (git.py pragma lines 406/407, 1413/1414) (7e7f48b83)
- chore(assay): list mutation_parsers/cargo_mutants_outcomes.py in the four assay.toml source target lists (the B105 report check refused the missing tracked source) (bdcf06bf1)
- assay: bump verdict fixtures and version tests to schema v20 (B245 U2) (a31fec2b0)
- assay: verdict schema v20 source (B245 U2 WIP): cargo-mutants operator namespace, judgment.r2.report_absent and changed_diff, verifier rules (92c87e78e)
- assay backlog B553 fix round 1 (follow-up 2): the observation is a tail loss (16edb4515)
- assay backlog B553 fix round 1 (follow-up): no claim the log "proves" the cause (319cc6aed)
- assay backlog B551/B552/B553 fix round 1: separate verified from inferred (c8492cc52)
- assay backlog: file B551..B553 (receipt unreachable from a throwaway remote checkout, delegated base discarded on a merge HEAD, inner die text deleted with the scratch dir) (d8a0d32ae)
- Revert "fix(assay): publish the /proc state letter for leaked descendants, and accept the argv the schema never declared (B234)" (8c5b5b3cd)
- assay docs: a Rust assay lane has two honest routes, and hostobs proved the one without an image change (29e821d3d)
- assay+hostobs docs: the adopted lane's evidence, B523/B550, B549, plane M1 (2edad6422)
- assay: declare the Cowtree source on rust-r1-qualification's PYTHONPATH; pin it in the run-gate-project estate guard; file RG-282 (lane-declaration gate-coverage gap, cross-ref cmru KI-174) (ef2bad75c)
- assay: add adapters/rust.py to the assay-r2 lane targets (integration with assay-r2-lane; its scope-equality test failed on the merged tree) (43f34284c)
- skills: refresh agent skills, drop fleetd-cli (fleetd ships its own), add skills-sync.sh with tests and mutants (squash of pi-skills-refresh-20261115 at b7354f626, rebuilt on current main because the branch carried an untrailered merge commit; content equals the reviewed three-dot diff) (6eeceb398)
- assay: review fixes for the native assay-r2 lane (1a4af12e6)
- assay: pin native lane declaration inventory (edd5bd99c)
- assay: record controller dry-run preflight limitation (ed678c9f3)
- assay: add native T3 R2 lane for self-qualification (cd3b25572)
- assay: rename the Rust LCOV test into its component folder, run the layout rule in tooling-tests (host R1 finding on the merged R-1 branch) (19b5e90f7)
- Persist cited controller evidence slice (e89045795)
- Persist controller program notes and inventory (9b911ba25)
- backlog: correct filing9 review facts (5f877bd88)
- backlog: fix filing9 review and file follow-ups (cd933d7ba)
- Place audit backlog entries outside upstream append points (ea6b8f682)
- Reconcile pytest audit backlogs with fresh main (c33b66a87)
- fix proc hygiene teardown under monkeypatch (647d579b2)
- backlog: file R2 restart and cockpit follow-ups (6e972a588)
- Correct assay syscall fake dispatch after image gate (0c11e39bd)
- Scope pytest 9.2 filesystem syscall fakes (0d9de342f)

### Documentation
- docs(assay): the release gate's combined refusal and heartbeat windows (B579 round 1) (8801bc5c3)
- docs(assay): the release gate's environment and heartbeat, B579 fixed (d0a893048)
- docs(assay): file B579, release-gate.sh needs a host, hosts file and output dir nothing supplies (12.3.0 release) (e5c862ffa)
- docs(assay): file B578, rc!=0 with no failing test named counts as killed (backfill pilot evidence) (8c7cb02da)
- docs(assay): file B577, a resume that rejects every record names no judge component (rollback report) (2ec9bf276)
- docs(assay): document capabilities v2 and owner manifests (38cf4fc9a)
- docs: file B576 (P-assay-11 review Lows), cmru KI-206 (release-gate needs gh auth, local or release-only) and KI-207 (KI-141 stale comments) (7088403e0)
- docs(assay): P-assay-12 design note, controller decisions D1-D5 accepted (5efe71383)
- docs(assay): P-assay-12 design note, one store-combine (B565, B544) (a46b16645)
- docs(assay): fit the B566 section to its line budget (ee3c9cf78)
- docs(assay): record the mutation store boundary (82a8bbddd)
- docs(assay): file B572-B575 (judge provenance, tooling-tests gap, hint order, WP3a notes) (89cd6c904)
- docs(assay): restore the resumed-provenance rule (89bca1508)
- docs(assay): define the WP3a carry-forward contract (26bd0d7da)
- docs: pin B558 symlink-leaf narrowing (900609e3f)
- docs(assay): B558 review fixes (third call site, rename and symlink behaviour stated) (1dce8ead4)
- docs(assay): file B558 (request-base diff covers the whole repository; > 64 MiB refuses old bases) (e0e15f220)
- docs(assay): B245 U2 v19 to v20 migration notes, CHANGES entry, current-version mentions, backlog status (60776301f)
- docs(assay): B245 design section 8 item break, test list entries for the empty-out precondition (3dd2ca610)
- docs(assay): B245 design reserve/arm step 6 (non-empty <out> refusal) specified in section 1, section 8 wording corrections, report host-state caveat (430975741)
- docs(assay): B245 U1 changelog entry and backlog status (aee2ca9ca)
- docs(assay): B245 design section 7 items 13-18 (who raises, bytes cache, order, superseded numbers, sequencing, U0 size and stop gate) (3cbd37617)
- docs(assay): B245 design revised after independent review (binding section 7: four-state consume, aggregate bounds, relative --output measurement, changed_diff biconditional, scratch_root and bytes diff, U2 gate prerequisites, terminals, U5 split); B552 pre-release-gate note (0aa3d316e)
- docs(assay): B245 code-level design (D2 directory-artifact reservation, D7 argv placeholder, work packages U0-U8) from an independent Opus read; Q1-Q4 decided (1537863ae)
- docs(assay): R-3a design row states D3 and D6 as decided, D2 and D7 as open (59333a3d6)
- docs(assay): R-3a second review round: empty-diff exit measured, zero-mutant verdict payload and snapshot-only scope stated, Build-phase baseline shape, stale design and backlog text synced, README and script nits (d5350a978)
- docs(assay): R-3a revision after independent review: re-measured empty/zero/mismatch outputs, test-workspace default, empty mutants.out rotation, real git diff; D1-D8 rewritten against safeio and the argv model; operator decisions D3 and D6 (v20) recorded; design section D synced; E402 fix in the CoW fixture test (8f947087d)
- docs(assay): R-3a cargo-mutants spikes measured on tester-unified-rust (B244): span units, in-diff granularity, zero-mutant and baseline-failure artifacts, --test-workspace false kills, reservation and schema decisions D1-D8 (54f2cf4ba)
- docs(assay): renumber this branch's own new backlog item B551 to B554 (b28c340dd)
- docs(assay): correct B551's reproduction path in its measured output (e5214851e)
- docs(assay): block B234 on verdict schema v20, and file the cmdline schema hole as B551 (d4de8b5d6)
- docs(assay): reconcile the product definition with the Go toolchain the standard image actually carries (B185) (dc5f6d2f5)
- docs(fleetd): document campaign workflow and MVP-C backlog (ffd55cd4c)
- docs(assay): reconcile B195 initial probe with reruns (0b147c912)
- docs(backlog): resolve index collision without merge (9882b7290)
- docs: file 2026-11-12 backlog findings (5f46ef553)
- docs(assay): close B242 with Rust R-1 evidence (0dbdcfa96)
- docs: persist release designs and cited evidence (e1d5fb29c)

### Testing
- test(assay): read CHANGES [Unreleased] plus the newest release, never older ones (P-assay-14c) (08e27ea7f)
- test(assay): P-assay-12 hints test compares judgement, not host-measured run evidence (9e04a892d)
- test(assay): P-assay-12 r2 R2-1: merge-state over strict-shard pinned with a differing shard bucket (1e482429f)
- test(assay): pin manifest refusals and keyword-only records (13bf99968)
- test(assay): cover chained carry-forward hint provenance (224407ef4)
- test(assay): close P-assay-12 lane and review gaps (21fdc3339)
- test(assay): keep manifest CLI campaigns host-independent (543b42623)
- test(assay): cover store combine and merge manifest oracles (a94eee7d6)
- test(assay): point the untrusted-JSON sweep pin at mutation_store (P-assay-11 review r1) (ce5525112)
- test(assay): pin mutation store boundaries and targets (a58b9a42b)
- test(assay): match the plural native-R2 refusal (76eb7a68d)
- test(assay): make R0 and shard fixtures layout-safe (8437f9b54)
- test(assay): pin carry-forward lane and shard terminals (ef0ed9ca8)
- test(assay): align carry-forward cases with the contract (641d9852d)
- test(assay): close carry-forward branch coverage (d90c107a8)
- test(assay): pin the WP3 carry-forward record contracts (2b61e3f60)
- test(assay): pin WP3 carry-forward provenance and composition (ea73c6f99)
- test(assay): B245 U5b-2: drop an unused import (0857e12e3)
- test(assay): B245 U5a-2 runner end-to-end tests: crashed-f4, subdir, refusals, absent report, consume-once, timeout, _directory_report_error and _cargo_workspace_root branches (0b679696f)
- test(assay): B245 U5a-2 step A: drop unused imports (pyflakes gate) (6ea8cfd03)
- test(assay): B245 U3 the sql-kill-signal config test names its file-kind format explicitly (sorted(registry)[0] became the directory-kind cargo-mutants-outcomes); found by the host self-qualification lane, which runs the whole tests/ tree (02f42f521)
- test(assay): B245 U3b binding tests (real cases, hand-built refusals, 100% line+branch); changes, backlog, dataclass contract, layout table (b01425838)
- test(assay): B245 U3 prerequisite, the U0 cargo-mutants real fixtures (assay/tests/fixtures/rust/cargo-mutants, byte-identical to main@5361dc4f8) brought into the U3 stack (7951c654d)
- test(assay): B245 U2 pyflakes: the v20 field tests wrap a shared document builder in their own fixture instead of importing a fixture (678f37d2b)
- test(assay): B245 U2 dataclass contract and trust-boundary base list gain ChangedDiff and JudgmentR2.report_absent (e8aaa588c)
- test(assay): B245 U2 tests for report_absent, changed_diff, the cargo-mutants namespace and the crashed ingested mutant (R8), both directions at schema, model and raw layers (074592800)
- test(assay): B245 U0 revision after independent review: capture v2 (real exit codes recorded before any pipe, controls for the empty and gitignored in-tree output, independent directory/package naming matrix, real git diffs, script reproduces the fixtures), inputs and scripts in the repo, report and design section 8 corrected (9b1ccbfe6)
- test(assay): B245 U0, real cargo-mutants 27.1.0 fixtures (14 cases, two labelled synthetic), measurements report, scripts and run output; design section 8 records the consequences (workspace-root diff anchor, qualified function names, in-tree <out> precondition, non-ASCII member names) (cf3587858)
- test(assay): the B105 coverage-exclusion map follows git.py's moved pragma lines (B552) (3bf208f87)
- test(assay): cover the B226 pre-check's marker-lstat deferral branch (the final-head R1 UNCOVERED_LINES) (204ed6147)
- test(assay): probe whether this git blocks on a FIFO before asserting the B226 deadline half (539796dba)
- test(assay-tests): fix the skipped fixture-root message and state that [main-checkout] stays host-run (3eaa5a4b4)
- test(assay): pin the linked-worktree half of B226 end to end, and state its unbounded limit (b4285c00d)
- test(assay): pin the release-tag control the ambient-tag fix introduced (B540) (d2b8d2596)
- test(assay): execute the normalize_coverage_text Protocol stub (host preflight UNCOVERED_LINES at base.py:374) (ca985cf24)
- test(run-gate): close KSM R2 survivor debt (79811de07)
- test(assay): reap liveness helper children before exit (8b8175743)
- test(assay): assert direct Git and liveness child cleanup (fd566bf11)
- test(assay): keep completed log follower alive deterministically (bde15f695)
- test(assay): pin completed log follower cleanup (1701c7330)
- test(assay): fix launcher diagnostic capture syntax (7616fe82d)
- test(assay): provide observer socket for cancellation fixture (14aea37c5)
- test(assay): retain launcher diagnostics on handshake failure (a43a7e3b6)
- test(assay): keep launcher workspace facts deterministic (7789b4a64)
- test(assay): share fake workspace mount fixture (ca4d03e7e)
- test(assay): fake workspace mount in cancellation regression (1f1808902)
- test(assay): include trace when cancellation setup fails (c899f9fb0)
- test(assay): drain launcher trace during cancellation handshake (598d1e0b2)
- test(assay): make cancellation-order oracle fail immediately (1fdfe31de)
- test(assay): bind Rust lane stub and R2 note (244292ed2)
- test(assay): retain real LCOV branch data (8235b8394)
- test(assay): preserve malformed Rust LCOV records (87f7edbec)

<!-- cmru: pending release notes begin -->
### Added
- Added `assay capabilities --json`, now a closed `assay-capabilities/2` document with runtime-derived command flags, the complete store-policy map, and `combine_policies` in fixed precedence order (B565/B544; RG-297 consumer follow-up). It needs the analysis package: without it `assay capabilities` refuses with exit 2, and `assay analyze` now refuses with exit 2 instead of a traceback.
- B565: native-R2 store reuse now has one `combine` stage owner and the five named policies `same-judge`, `strict-shard`, `owner-manifest`, `import-unverified`, and `carry-forward`; existing flags retain their order and events, while prior kills are exposed as hints for P-assay-13.
- B544: `assay run --merge-manifest FILE` accepts a bounded, duplicate-key-refusing `assay-merge-manifest/1`, proves exactly one owner for every planned candidate, materializes each owner before own-store resume, and reports ignored records and target replacement.
- B561 WP3a: repeatable `--carry-forward DIR` carries prior survivors with canonical schema-2 provenance, requeues every prior kill for a fresh full run, composes with shards/merges/selections, and reports the survivor loop.
- candidate_locus (B561 WP1), now wired by WP3a; contract decided 2026-11-18: the key functions and `Locus.from_record` never raise for untrusted data (source bytes, str/int arguments, JSON records), `LocusIndex(...)` raises `ValueError`/`TypeError` for malformed identities as a documented precondition, hostile Python objects are out of scope except the payload sort key and the exact-dict check; token-based decorator starts and AST-boundary comment semantics are covered
- B245 U8b first hostobs runs (2026-11-18, v1001, hand-run lane `assay-r2`): base `7835ec25a` ended R0 PASS, R2 INCONCLUSIVE/NO_MUTANTS (exit 5, run-gate FAIL by the fail-closed exit map) because every changed line under the source roots is a doc comment or a `#[cfg(test)]` function, so the lane, the diff handoff, zero-mutant synthesis, verify and the expected-commit check work end to end on the real workspace; base `0dd7230b1` lists 345 mutants (about 2.4 h at `--jobs 1`) but three attempts were cancelled on memory before any mutant verdict existed: a captured run showed the growing process is a cargo-mutants mutant run of the hostobs client crate (`client.rs` differs from git) whose test `transport_failures_are_classified` grows about 0.2 GB/s (inferred to outrun the 120 s test timeout; the unmutated test passes); the lane then ran for real on head `87d2d6e39` (container capped `--memory 2500m`, cb's transport-call guard merged, base `0dd7230b1`): `345 mutants tested in 17m: 21 missed, 271 caught, 47 unviable, 6 timeouts`, assay exit 4, R0 PASS, R2 BUDGET_EXCEEDED/LANE_TIMEOUT (the timeouts outrank the survivors, B559; the 6 timeouts cost 12 of the 17 minutes at the 120 s floor, B560), the container was not OOM-killed. K15 is closed by this evidence for the ingested Rust R2 path (see `docs/RUST-B245-U0-MEASUREMENTS.md`).
- B245 U8b: hostobs declares the hand-run Rust R2 lane `assay-r2` (`hostobs/assay.toml`, the D8 cargo-mutants flag set, `changed_lines` with `base_source = "request"`, `cargo-mutants-outcomes` for `judge.mutation` and `result_report`) and a matching Run-Gate command lane that forwards `--base` through `{base}`; the first hand runs are recorded above and K15 is closed by the real run.
- B245 U7 real run (2026-11-18, v1001, `tester-unified-rust:rs-20261118`, bound to `5a83e3b17`): `rust-r2-qualification` PASSED, all 12 cases met their expected verdict and exit code against real offline cargo-mutants 27, and the `--preflight` listing matched every expected mutant count; the measurements are in `docs/RUST-B245-U0-MEASUREMENTS.md`. Backlog B556 (a non-git `OSError` is reported as `GIT_FAILED` without call or path; from the CIU-215 probe) and B557 (drop assay's per-version R2 waiver window, operator decision 2026-11-18) are filed.
- B245 U7: `tools/qualify_rust_r2_real.py` and the Run-Gate lane `rust-r2-qualification` (`tester-unified-rust`, no network, 2g, artifacts `.assay/rust-r2-real`) qualify the ingested Rust R2 lane against REAL `cargo mutants` 27.x with `cargo-nextest`. Per case (`full`, `indiff`, `subdir`, `zero-mutants`, `basefail-test`, `basefail-build`, `crashed-f4`, `w-true`, `ws-sub`, `methods`, `paths`, `unicode`) it builds a throwaway git repository from `docs/rust-b245-u0/inputs`, commits an R0+R2 `cargo-mutants-outcomes` lane with the `{assay.changed_diff}` placeholder, runs the runner in process with the real `RustAdapter`, and asserts the verdict, `judgment.r2.changed_diff`, `report_absent` and the mutation counts against the committed fixture (tolerance only for the timing-dependent timeout mutant of `full`); every verdict goes through `verify_document`, and the verdict `outcome` and `exit_code` of EVERY case are asserted (also `basefail-*`: no mutation payload, fixture lists the mutants). Review round: unit tests doctor a real verdict document once per deviation detector (mutation-checked on a copy of the tool); `--preflight` (documented in the docstring and the lane) imports `assay.runner`/`verify`/`config`/`adapters.rust`, checks python >= 3.11, git, cargo, rustc, cargo-nextest and a 27.x cargo-mutants, then builds each case's repository, produces assay's `--in-diff` diff (`--- /dev/null` new-file shapes, git's trailing TAB, subdir `--relative`) and runs the REAL `cargo mutants --list --json --in-diff` comparing the count with the fixture's `mutants.json` (exit 0 ok, 1 deviation, 2 missing tool); the main run does the same first and aborts with 2 (`--no-preflight` skips it) and compares the verdict's `changed_diff.sha256` with the preflight diff; a deviating case keeps its lane file, changed diff and real `assay-out` under `deviations/<case>/` (bounded). The summary (`summary.json`) carries per-case wall seconds. Exit 0 all cases matched, 1 a deviation (a crashed case counts), 2 a missing or unqualified binary, an unknown `--case` or a failed preflight. The `ws` input is rebuilt with member directories `crate_a`/`crate_b` because directories named `a`/`b` match no mutant under `--in-diff`. Unit tests drive the tool with a fake `cargo`; the real run on a host is pending.
- B245 U3a: the `cargo-mutants-outcomes` directory-kind mutation format is registered and its `outcomes.json` grammar, status normaliser (Killed/Crashed/Survived/Timeout/Unviable) and `load_mutation_directory` entry point exist; `MutationFormatSpec` gains `artifact_kind`, `parse_directory`, `status_buckets`, `discarded_statuses` and `accepts_changed_diff`, and `ingest_mutation_report` reads its status tables from the spec (Stryker's moved unchanged). Mutant binding (U3b) and the runner wiring (U5) are not in yet, so a lane that declares a directory-kind format is refused at config load (naming work package U5a) and never runs. The grammar also refuses a Baseline whose summary disagrees with its phase statuses, a failed Baseline with any mutant, a Baseline that is not first, mutant summaries inconsistent with their phase shapes, top-level counts that disagree with the outcomes, a negative or non-finite duration, a reversed span, out-of-range exit numbers and any version but `27.<minor>.<patch>`; `load_document` returns a read-only tree and `parse_directory` releases its memo. A failed Baseline with zero mutants still parses (U4 decides R0). `DISCARD_REASONS` now lives in `assay.vocabulary` (still exported from `assay.verdict`).
- B245 U4: `cargo-mutants-outcomes` is a registered R0 result-report format (`assay.result_reports.cargo_mutants_outcomes`, so `RESULT_REPORT_FORMATS` and the config vocabulary now name it). The reader shares the memoised `load_document` parse (every grammar, duplicate-key, size, Baseline-first and `end_time: null` refusal surfaces as `ReportUnusable`) and reports `total = 1 + total_mutants` and `failed = 0` when the Baseline succeeded, else `1`, so a failed baseline becomes an R0 FAIL decided by the report. `read(raw, *, window=None)` also takes the command's `ReportWindow`: the report's `start_time`/`end_time` must lie inside it widened by a fixed 5 s (`CARGO_MUTANTS_CLOCK_TOLERANCE_SECONDS`, nanoseconds truncated to microseconds); the registry's bytes-only `read_verified` passes no window until the runner wiring (U5) does, and the timestamp grammar accepts ASCII digits only. The directory-artifact runner wiring (U5) is not in yet, so config refuses a lane that declares `result_report` format `cargo-mutants-outcomes` (naming work package U5a); the reader stays registered and tested.
- B245 U3b: the `cargo-mutants-outcomes` parser binds every mutant to the committed source bytes. Each span (1-based character columns) becomes UTF-8 byte offsets on the blob read once from the prepared commit (path = the run directory's prefix in the repository joined with the mutant's `file`); `BinaryOperator` and `MatchArmGuard` are bound by the token their `name` carries, `FnValue` by `fn <last ::-segment>` inside the function span; other genres (`UnaryOperator` included, whose name shape is unmeasured) by the span and the diff alone. Each `diff/<name>.diff` member must name the mutant file and agree line for line with the blob (old-side numbering, hunk counts) and tie the mutant to the diff exactly: the removed lines are exactly the span's lines, there is exactly one added row, directly after them, equal to the first span line up to the start column plus the replacement plus cargo-mutants' `/* ~ changed by cargo-mutants ~ */` marker plus the last span line from the end column (so `replacement` cannot differ from the diff and one site cannot be bound as several mutants), and the `+++` text equals the mutant `name` after its `<file>:<line>:<col>: ` prefix; a Build-phase timeout and an Unviable mutant with a Signalled/Other Build status are refused as unmeasured phase shapes; missing, extra or duplicate members, a member name outside `diff/<one component>.diff`, a non-normal `file`, a non-UTF-8 source or diff and sources over the report-size bound refuse as unreadable. Operators are `cargo-mutants:<Genre>` and `project_root` is `None` (bound by content). The `mutants.json` cross-check (Q4) is deferred: the directory artifact carries only the `diff/*.diff` members, so `safeio` cannot yet expose that file to a parser.
- `assay.safeio.reserve_directory_output` and `DirectoryArtifactReservation` (B245 U1): a single-owner reservation for a DIRECTORY artifact that a tool writes into an output directory assay holds, the seam cargo-mutants' `mutants.out` ingestion needs. The held descriptor is `<out>` itself, never the child, because cargo-mutants renames an existing `mutants.out` to `mutants.out.old` and a held child would follow the rotated inode. `<out>` is created empty (only with `create_missing_parents`, as in B006(b)) or must already exist EMPTY, since a pre-created `<out>` is copied into every mutant tree and a test could read its contents; a pre-existing child, rotated name, or non-empty `<out>` refuses at reserve and the absence checks repeat at arm. `consume` raises `ERROR`/`UNREADABLE_ARTIFACT` on every refusal (a deleted-and-recreated `<out>` with the B049 text, now a shared module function that `OutputReservation` also calls with unchanged behaviour; a renamed-away or replaced `<out>`; a rotated copy; a symlink or non-directory child; a child swapped between inspection and open; a missing report; a hard-linked or symlinked report or member; a member name outside exactly `diff/<name>.diff`, a duplicate or missing member; a count, per-member or aggregate size over its bound; a child replaced while being read), returns the distinguished `ABSENT` when the tool wrote no child, and raises `RuntimeError` on a second call. It adds no outcome state of its own: the runner wraps it later. Member names must be strict UTF-8 text (a lone surrogate, including a `surrogateescape` spelling that would alias a raw-byte file name, and any non-`str` refuse as `UNREADABLE_ARTIFACT`), every `lstat` that fails for a reason other than absence (for example `EACCES` after the command chmods `<out>`) refuses instead of raising, and `arm` re-checks that `<out>` is still empty. Nothing consumes it yet, so no behaviour changes for any lane.
- Registered the pure-Python Rust adapter at R1 for `.rs` changed-line LCOV judgments. Stable Rust's zero-only branch markers normalize to branch-unavailable, and R2/R3 remain unregistered. Added a Rust-image qualification lane that captures real nextest, libtest, and cargo-llvm-cov output offline.

- B245 U5a (config and runner wiring of the `cargo-mutants-outcomes` directory artifact). Config: `_check_cargo_mutants_lane` validates at lane load that a lane ingesting `cargo-mutants-outcomes` declares the matching `result_report` (same format, `path` equal to `judge.mutation.artifact`), that its argv names `--output <dir>` or `--output=<dir>` exactly once, before any `--` separator, and equal to that artifact (the short `-o` spelling is not recognised and is refused as an error), that `judge.mutation.artifact` is neither equal to nor inside any `judge.source_roots` entry (appended argv under `allow_argv_append` is not looked through), that no `CARGO_MUTANTS_OUTPUT`-style environment or passthrough spelling can redirect it, and that the changed-diff placeholder (`{assay.` in argv, env values or `environment_command`) is validated on every lane (U5b allows it, exactly once and as a whole token, only on a cargo-mutants `changed_lines` R2 lane). A usable fresh report decides R0 like `vitest-json` whatever the exit code (1, 70, -9, 4); exit 4 with a baseline-failure report is an R0 FAIL decided by the report. The cargo workspace root is resolved before the command (an unusable manifest is a lane-level `BAD_LANE_CONFIG`), the directory ceilings are the module constants `DIRECTORY_ARTIFACT_*`, and `ingest_mutation_report(content_tier=...)` raises `ValueError` for anything but `None` or `"per-mutant-diff"`. Runner: the runner reserves the tool's output directory once, holds it in a consume-once handle that stores one of four states (not consumed, absent, refused, present), reads it after the command with the command window as the report window, and feeds the one read to both R0 (the result-report summary) and R2 (the directory ingest). The cargo workspace root, the anchor of the tool's own `file` values, is read from the committed blob of the prepared commit (never the materialised checkout the lane's command could have rewritten). `mutation.ingest_mutation_report` gains `content_tier="per-mutant-diff"`, binding each mutant's content to the committed blobs through its own diff rather than a whole-file `source` embed. An absent report (the command exited 0 but wrote no `outcomes.json`) is `ERROR`/`UNREADABLE_ARTIFACT`, which `assay verify` accepts: the zero-mutant `INCONCLUSIVE`/`NO_MUTANTS` case is synthesised by U5c, and until then the lane fails closed. The same gap in the FILE kind is filed as B555.
- B245 U5c (zero-mutant synthesis): a cargo-mutants run that wrote no `mutants.out` and exited 0 on a `changed_lines` lane handed the `{assay.changed_diff}` placeholder (an empty diff, or one with nothing to mutate) is now `INCONCLUSIVE`/`NO_MUTANTS`, never a PASS: R0 passes by exit code, `judgment.r2.report_absent` is true, the producer is `cargo-mutants` / `unobserved` / `outcomes.json`, and `lines_without_candidates` lists the diff's added lines under the declared source roots. Every other absent report (no diff handoff, a failed exit, a rewritten handoff file) is unchanged: fail-closed or decided by the exit code. `IngestedMutationResult` gains `report_absent` and `assay.mutation.synthesize_zero_mutant_result` builds the result. Limits (design section 8 item 11): the absent-report signal does not prove the tool ran (`...; true`, an appended `--list` or `--output elsewhere` give the same `INCONCLUSIVE`/`NO_MUTANTS`, which may hide mutants that really ran), `lines_without_candidates` uses rename detection while the handoff diff uses `--no-renames` (a pure rename into a source root lists nothing), and a wrong anchor cannot be told apart from a comment-only change.
- B245 U5b (D7: the changed-lines diff and the `{assay.changed_diff}` placeholder). A cargo-mutants `changed_lines` lane whose argv holds the placeholder (config requires it exactly once, whole-token) now receives a real diff: before the baseline unit the runner clears the existing `BASE_IS_HEAD` guard, runs `git diff --no-ext-diff --no-textconv --no-color --src-prefix=a/ --dst-prefix=b/ --no-renames --relative=<cargo workspace root> <base> <head> -- <source roots>` inside the snapshot (the anchor is the workspace root U5a resolved, `--relative` is omitted at the git top, the pathspecs are the lane's source roots as repository-top-relative paths, and there is no runtime "diff touches a source path" check), and writes the raw bytes (an empty diff included) to `<scratch root>/changed-diff/in-diff.patch`, outside every snapshot, in a 0700 directory with a 0600 file created `O_EXCL|O_NOFOLLOW`, fsynced; it is deleted with the scratch root. The path replaces the placeholder only at the process boundary (`runner.materialize_argv`, used by `execute_plan`); a plan that holds the placeholder with no handoff, more than once, or in a CLI-appended token is `ERROR`/`BAD_LANE_CONFIG` and the literal never reaches a process. `argv_declared`, `argv_effective` and the `command_started` event keep the placeholder; `judgment.r2.changed_diff` records `base_rev`, `head_rev`, `relative_to` (the workspace root relative to the git top, `.` at the top), the SHA-256 and the byte count of the written patch. `CommandPlan` gains `changed_diff: ChangedDiffHandoff | None` (only the baseline plan carries it). A base equal to head is the existing `NO_MEASUREMENT`/`BASE_IS_HEAD` lane refusal before any diff exists. An absent report after an empty diff is still `ERROR`/`UNREADABLE_ARTIFACT` until U5c. U5b review hardening: after the baseline unit the runner re-reads the handoff file (`O_NOFOLLOW`, at most size+1 bytes) and compares size and SHA-256; a command that rewrote, truncated, replaced or deleted it makes R2 `ERROR`/`UNREADABLE_ARTIFACT` (so `judgment.r2.changed_diff` never attests bytes the tool did not read); a failure to write the diff (ENOSPC, EACCES) is the same lane-level refusal instead of a raw OSError; a cargo-mutants lane that holds the placeholder and declares R3 is refused at config load; `materialize_argv` drops a clause no run could reach.

### Changed
- B566: moved persisted mutation state and record validation into internal
  `assay.mutation_store`, grouped shared judge facts in `RecordContext`, and kept behavior and `assay.mutation.__all__` unchanged.
- B245 U8a: Rust is now registered at R2 in the CLI registry (`assay.cli._built_in_registry` entry `rust` = `{"R1", "R2"}`), for INGESTED `cargo-mutants-outcomes` lanes only, mirroring `javascript`/Stryker (B046). `assay run` therefore accepts a hostobs-style Rust R2 lane directly (until now it was refused and callers had to use `runner.run_lane` in-process). A native Rust R2 lane (no `judge.mutation.format`) is still refused at lane load (`BAD_LANE_CONFIG`, no `rust` mutation operator exists) and `RustAdapter.generate_mutation_sites` stays unconditionally `UNSUPPORTED`; Rust R3 stays unregistered. `assay lanes --json` reports `rigor_reachable = ["R1", "R2"]` for `rust`.
- MAJOR release: verdict schema v20 is a hard cut from v19 (B245, unit U2). `assay verify` accepts only v20, no compatibility shim; `--reuse-from` refuses a v19 verdict as an unsupported schema version (only v12-v15 start cold). `assay lanes --json` advertises the capability `verdict-v20` in place of `verdict-v19`. The ingested operator namespace gains `cargo-mutants` beside `stryker` (the schema's `mutation_operator` pattern and `assay.vocabulary.INGESTED_OPERATOR_NAMESPACES` change together). An ingested `judgment.r2` gains the optional `report_absent` (the tool wrote no report because it ran zero mutants; legal only with `INCONCLUSIVE`/`NO_MUTANTS`, zero totals, the `cargo-mutants` producer with report schema `outcomes.json` and the literal `producer_tool.version` `unobserved`) and `changed_diff` (`{base_rev, head_rev, relative_to, sha256, bytes}`, the changed-lines diff handed to cargo-mutants through the argv placeholder `{assay.changed_diff}`; required exactly when that placeholder is in `argv_declared`, the producer is `cargo-mutants` and the R2 `mode` is `changed_lines`, forbidden otherwise and under `native`). See the v19-to-v20 migration notes in `docs/CONSUMERS.md`.

### Fixed
- B579: `tools/release-gate.sh` no longer needs three hand-set values to reach
  a remote host. It resolves the remote-gate host table and output directory
  from `REMOTE_GATE_HOSTS`/`REMOTE_GATE_OUT`, then from the controller's own
  read-only configuration (`CONTROLLER_REMOTE_HOSTS_FILE`/`CONTROLLER_HOSTS_FILE`,
  `CONTROLLER_REMOTE_OUT`/`$CONTROLLER_HOME/remote-gates`), then from
  `remote-gate.py`'s defaults, and reports every missing or unusable setting in
  one refusal (exit 2) before any work, each line naming the source that
  supplied the bad value. The controller configuration is read only while
  `REMOTE_GATE_HOSTS` or `REMOTE_GATE_OUT` is unset, so an explicit pair still
  runs on a machine whose `controller.local.env` is broken. `ASSAY_RELEASE_GATE_HOST`
  stays required, and an unset host or HOME is now exit 2 (was 3).
- The same wrapper prints one progress line per `ASSAY_RELEASE_GATE_HEARTBEAT_S`
  seconds (30-1500, default 300) while a remote release lane runs, so CMRU
  7.5.0's per-step no-progress watchdog (1800 s by default) no longer ends a
  lane that is merely quiet. An interval outside 30-1500 is refused in the same
  combined message as the host settings. The lane's exit status and the
  `INT`/`TERM` cancellation path are unchanged (B579).
- B556 (items 1-2): a non-git `OSError` during snapshot preparation or cleanup
  remains `ERROR`/`GIT_FAILED`; its detail is the last stage entered followed
  by `str(exc)` plus the `/proc/self/fd` path for an integer fd (best effort, at report time).
- B557: removed assay's per-version R2 waiver window from the provisional
  self-qualification gate, lane configuration and public docs; any release is
  R0/R1 plus R3 plus independent review, while R2 remains owed and runs asynchronously on the latest release.
- A request-base changed-line lane now limits its `git diff` to the declared
  source roots and exact source files, using both their lexical and resolved
  spellings, and `--no-renames` for deterministic boundary-rename handling.
  Accepted narrowing: a tracked symlink leaf outside the roots whose target
  resolves inside a root is not diffed under its own path; a git symlink's
  diff text is its target string, not source lines, and the target file is
  diffed under its real path. Large out-of-root repository changes no longer
  exhaust the 64 MiB Git-output guard before `assay plan` or `assay run`
  reaches the lane's candidates; an empty/unusable path declaration keeps the
  previous full-diff fallback (B558).
- A lane that delegates its comparison base (`judge.base_source = "request"`) had the requested base accepted and then DISCARDED whenever `HEAD` was a merge commit: `git.resolve_base` answered with the first parent, so R2 planned zero candidates (`NO_MUTANTS`) on source that really changed and the verdict recorded `base_resolution = "first-parent"` as if the request had been honoured (run-gate RG-272 measured it on a campaign run from a merge head). A delegated base now resolves `merge-base(request, HEAD)` on every `HEAD` shape and records `"merge-base"`; a base the lane declares itself (`judge.base`) keeps B008's first-parent rule unchanged. An unresolvable requested ref still refuses `GIT_FAILED`. Named limit: a retained pre-fix verdict of a delegated lane with `base_resolution = "first-parent"` was judged against a comparison nobody asked for (B552).
- `gate/tests/test_self_lane.py`'s `[main-checkout]` refusal fixture created its scratch repository under the SHARED checkout's `.worktrees` directory and died with `PermissionError` under the `tooling-tests` container user, so the file's release-wrapper assertions never ran in the lane built to run them. The fixture root is now derived explicitly per parameter, and an unwritable one produces a NAMED skip (directory, uid, remedy) instead of a traceback; a writable checkout runs the same assertions. The file is now in `tooling-tests`' fixed list and in its binding pin (B536). Named limit: the container lane proves the SKIP and the `[selected-worktree]` parameter, never `[main-checkout]`'s own assertions against the shared checkout — those stay host-run (`self-qualification-provisional`), so that parameter's regressions are a release-lane fact, not a quick-gate one.
- `assay.git._p22_open_source` bounded nothing before its bootstrap: it called `_resolve_repo` without the P22 deadline, so the `rev-parse --absolute-git-dir` child had no timeout, and a consumer repository whose `objects/info/alternates` is a writer-less FIFO blocked that child in `wait_for_partner` indefinitely (measured: nine such children, 15–28 hours old; one test file hung past a 90 s bound). The bootstrap call is now bounded by the caller's deadline, and the filesystem-only topology checks (`alternates`/`grafts`/`shallow`) run BEFORE any git child for the ordinary `<repo_top>/.git`-directory layout, where the common directory is known without asking git; a gitfile/linked-worktree layout keeps the bounded path plus the existing post-resolution check. The `alternates-fifo` case now refuses in milliseconds with the same `ERROR`/`GIT_FAILED` (B226). The deadline half is also pinned END TO END on a real linked worktree: a FIFO alternates in that worktree's common directory refuses as the lane's own `BUDGET_EXCEEDED`/`LANE_TIMEOUT` after 2.01 s (measured; with the deadline removed the bootstrap never returns). That end-to-end test now PROBES the hazard with a raw bounded `git rev-parse --absolute-git-dir` first, because whether a git blocks on the FIFO is a property of the GIT BINARY and not of the product: where it blocks the exact `BUDGET_EXCEEDED`/`LANE_TIMEOUT` refusal and the mutant kill are asserted unchanged, and where it returns immediately (the `tester-unified` lane image's git, which refused `ERROR`/`GIT_FAILED` in 0.00 s at R0) the test asserts the product still REFUSED promptly and then SKIPS with the git version and the measured probe result named, since the deadline half is unobservable there. Named limits: an UNBOUNDED lane (`math.inf`) still has no bound for a gitfile/linked-worktree layout — that is B067's intended "no timeout", and such a lane must not be pointed at a repository whose `objects/info/alternates` is a blocking device; the deadline half is observable only on a git that blocks; and no test covers a `core.worktree` layout, which is bounded by the same deadline. The pre-check's own `lstat` of the marker is a second syscall on a path the marker walk already accepted, so a repository removed or made unsearchable between the two is deferred to the authoritative resolution instead of being refused here; that branch is reachable (ENOENT, EACCES, ESTALE or ELOOP can arrive between the calls) and is now covered by `test_p22_precheck_defers_when_the_marker_vanishes_before_its_own_lstat`, which also pins that the resolution's own exception is still the one a caller sees.
- `nyxloom-trove/2-product-definition.md` F008-A3's rationale for the opt-in Go qualification entries said "tester-unified has no Go"; the standard image copies `/usr/local/go` from the Wings toolchain image for downstream Go consumers (measured: `go version go1.27.2` in this checkout's image, and `DESIGN-GUIDE` §10 already said so). The criterion now says the true reason these entries stay opt-in — no registered assay lane depends on that toolchain, and the dedicated Go image carries only `golang:1.25`'s inherited no-pip Python, so those entry points build the shipped ZIPAPP (B185).
- Pinned the release-tag control that `866ce0999` introduced: `gate/tests/test_distribution_build_release.py` now has a regression test asserting, through the shipped `build_release.head_release_tag` reader, that the two temporary release fixtures are the same commit with deliberately different tag state and that the untagged one is not the ambient checkout. The behaviour was already fixed; without this the item's own property (the test no longer depends on ambient tag state) had no oracle that goes red on a release-tag host (B540).
- The mutation sweep's terminal `end` progress record collapsed two different situations into one count: `buckets.budget_exceeded` holds both a candidate that got a worker and hit its own or the lane's deadline, and a candidate the sweep never reached (campaign deadline, fatal worker error, or a candidate selection). CMRu's s4 attempt A reported 23 budget failures for the one candidate that had started. The record now also states `budget_exceeded_dispatched` and `budget_exceeded_unstarted`, which sum to the bucket; the verdict bucket, `judge_mutation`, `assay verify` and the schema are unchanged (B524).
- `assay plan` on a lane that INGESTS a mutation report (`judge.mutation.format`) no longer ends in `TypeError: unsupported operand type(s) for +: 'NoneType' and 'int'`. Such a lane declares `max_mutants = None` by contract, so planner discovery now answers `MUTATION_UNSUPPORTED` after the repository-level facts and before the candidate-collection sentinel, and `assay plan` renders the documented `status = "unsupported"` answer naming the ingestion. Every caller already handled that sentinel (B215).
- `tools/self-qualification-container.sh` (FL-03 / TP-02): a cancellation (SIGTERM) that arrived while the launcher blocked on `docker wait` could leave its cleanup hanging forever, so the registered lane failed `test_runner_cancellation_stops_and_removes_its_owned_container` with a 60 s timeout and the owned container was never stopped. Cleanup waited for the already-ended log follower before it had killed the still-running docker-wait client; bash cannot always reap an ended child by a blocking `wait <pid>` when its status was consumed while the cancelled `wait` was interrupted, and the only child that could wake that wait was the one cleanup had not yet killed. Cleanup now signals every live background client (group and the client itself) before reaping any of them. Each launch records the child's parent PID and immutable `/proc` start time, and every group or direct signal revalidates that identity through a live group and a fresh process check, so a reaped and reused PID/PGID is never signalled. The normal completion path uses the same guarded helpers to stop and reap an unfinished log follower. Regression tests cover the cleanup order, mismatched process identities, and a FIFO-driven completed-log follower that must be stopped and reaped before the final log collection.
- Added the Rust LCOV normalizer to the self-qualification whole-source target inventories so the B105 lanes continue to measure every tracked Assay source file.
- Added the Rust adapter to those same whole-source inventories so the B105 R0/R1 gates measure it at the existing 100% floor.
- The Rust LCOV normalization test is named `test_coverage_rust_lcov_normalization.py` so the test-layout rule (`tests/core/test_import_contracts.py`) keeps it in `tests/parsers/coverage`; the host R1 lane found the old name misplaced. `tooling-tests` now runs that layout rule as well, so a misplaced new test file fails before merge instead of at the release gate.

### Documentation

- B245 U6: `docs/CONSUMERS.md` gains "Rust R2 lanes (cargo-mutants)": a copy-paste lane (loaded by the shipped lane loader in `tests/core/test_docs_examples_and_vocabulary.py`, with must-fail controls) and the rules lane load and the runner enforce. They cover the D8 timeout flags (`--timeout-multiplier 10 --minimum-test-timeout 120`, measured in spike 5b; the U0 capture used `--timeout 20 --jobs 1`; a fixed `--timeout` under `--test-workspace=true` can mark every mutant `Timeout`) and why `--test-tool nextest` is required (documented, not enforced at load), the whole-token `{assay.changed_diff}` placeholder, the three spellings of `--output <out>` and their refusals, the committed `.gitignore` entry, the cargo workspace-root anchor, the terminal table, the `judgment.r2.changed_diff` and `report_absent` fields, and what is not measured (the `mutants.json` cross-check is deferred). README, DESIGN-GUIDE (result-report and language tables), DESIGN-RUST-ADAPTER (§D status, R-3b row, K15) and RUST-R3A-SPIKES name `cargo-mutants-outcomes` and the shipped status; K15 stayed open until the hostobs lane (U8) and is closed by its real run of 2026-11-18.
- B245 U0: real cargo-mutants 27.1.0 fixtures (`tests/fixtures/rust/cargo-mutants/`, 14 cases, two of them labelled synthetic) and `docs/RUST-B245-U0-MEASUREMENTS.md`: a relative in-tree `--output` works, a NON-empty one is copied into the tree under test (also when `.gitignore`d) and an empty one is safe, `--in-diff` anchors on the cargo workspace root and a wrong anchor silently selects nothing with exit 0, source names keep non-ASCII, function names are qualified, a member directory named `b` never matched. Design section 8 records the consequences. No code change.
- Updated the Rust adapter matrix, consumer instructions, methodology status, and B243/B523 evidence. Hostobs has now adopted the `assay-r1` consumer lane (whole-target R1, 33 `src` files, 95.0% line floor) alongside its `selftest`; its verdict reports branch capability `unavailable` (B523). The lane is a `kind = "command"` lane that runs the judge from the mounted worktree's own `assay/src` with `PYTHONPATH`, so it installs nothing and the locked offline `tester-unified-rust` image needs no `pip` (B549 stays open only for the `kind = "assay"` shape). The lane was proven through Run-Gate, not in throwaway copies: PASS with the measured totals in the lane log, and `FAIL/UNCOVERED_LINES` when one kernel test file is deleted and that deletion is committed in a temporary worktree. CONSUMERS.md now states both routes (add pip to the image, or declare a command lane) and the post-checks a command lane must own.
- R-1 `tester-unified-rust` image and hostobs `lint`/`selftest` baseline use an image-bound crate cache, offline locked lanes, and per-crate 90% line / 85% region floors. R-2 now adds Assay's changed-line R1 judgment. Rust R2 is a known issue, not a per-release waiver. The T2 sequence and single canary stay the target design.

### Known issues
- A verdict that records a leaked descendant's `cmdline` is invalid against the packaged JSON Schema: B233 added the field to the producer, to the R0 claim detail and to `docs/CONSUMERS.md`, but never to `src/assay/schemas/verdict.schema.json`, whose descendant items are `additionalProperties: false` with only `pid`, `ppid` and `comm`. `assay verify` accepts it; a consumer validating against the shipped schema refuses it. Declaring the property changes a RELEASED version's schema bytes, which operator decision D2 (A-477's `_VERDICT_SCHEMA_SHA256` test) freezes, and the only precedent for such an edit (v16's `resource_limit_evidence`) carried an explicit operator decision and a `Schema compatibility` line. Filed as B554 and BLOCKED-ON-V20 together with B234's `/proc` state letter; both land with verdict schema v20 (B532's cut) unless the operator grants a D2 exception for v19 (B554).
<!-- cmru: pending release notes end -->

## [12.2.0] - 2026-11-12
<!-- cmru: generated -->
<!-- cmru: source-end=140d3f3e93f5c1c0e6905114afa3341f1a63e1a1 -->

### Fixed
- fix(assay): publish candidate recovery outcome atomically (332b4bcfe)

### Changed
- assay: the provisional lane comment dates the window extension 2026-11-12, matching A-507 (review consistency fix) (d50f84027)
- assay: extend the B169 R2 postponement window to < 12.3.0 for the flexible-R2 release 12.2.0 (operator decision 2026-11-12, A-507); assay's own R2 becomes the T3 post-release check, known issue B535 (c35cb8b3c)
- assay: cover the B251 lines the 12.2.0 release R1 lane found uncovered, remove one unreachable branch, and require the R1 lane before merging src changes (B534) (6c66fd836)
- assay analysis: cover the B530 malformed carry_over refusal and the carry-over closeout line from analysis/tests (the analysis lane's R1 found them uncovered on v1001; B533) (32a8fb37a)
- assay: termination table follows B251 (a timeout or hang keeps its bucket after cleanup), verify import base gains CandidateOutcomeError, tooling-tests runs the cross-cutting contract tests (B533; 12.2.0 release attempt cd77603bb) (5954666db)
- assay: strict shard merge also pins the manifest candidate_total against the shard's plan (review F3-R2) (22d945871)
- assay tests: reconcile with ptleak (v19, B251) (91ba2db29)
- assay: strict shard-store merge (--merge-shard-store, shard.manifest) refuses absent, duplicate, foreign-judge, changed-plan, incomplete or polluted shard stores before anything runs (run-gate review B1) (ec162dc8f)
- assay: record the generation-directory durability rule in CHANGES and B529 (review F1) (b9e63524c)
- assay: sync new judge-generation directories through their parents before the flat record is replaced (review F1); pin carry-over importability per bucket (review M7a) (390eb57c0)
- assay: records for the projection types, pinned dataclass contract and B105 exclusion lines, edge tests for every flexible-R2 guard (100% changed lines) (d2d441197)
- assay: add _judge_projection.py to the self-lane targets (B105 tracked-source check), drop two unused imports (2e6f53c35)
- assay: name the LANE_TIMEOUT reason code of a partial selection (B532) (2303a1691)
- assay: one carry-over pairing check (FlexOptions), assert merge-state refusal reasons (95d88c037)
- assay: document flexible R2 campaigns (B527/B529-B532), test campaign analysis imports (ba2e075ae)
- Persist candidate recovery and reject stale leak state (d3eba6f76)
- assay: flexible R2 campaigns (resource projection, judge generations, carry-over, merge-state, targeted candidate sets) (789815e58)
- File host-parallel R2 findings (67cb01f00)
- Fix R2 process-tree leak projection (80d35314b)
- backlog: file host-campaign findings H1-H7 and cross-host campaign constraints (0c6ea9de4)
- backlog: file naf-reported gaps (assay R2 test selection, run-gate stack prerequisites, cmru floating image tags) (1300ae206)
- Fix Rust docs-sync lane-level assertion (871d88dd2)
- Fix Rust R-0 spike review findings (9beda6aed)

### Documentation
- docs(backlog): fix review findings for backlog filing (54fead686)
- docs(backlog): file backlog-filing2 items (f59972d13)
- docs: preserve Rust R-0 evidence and R-1 handoff (830bba94b)
- docs(backlog): file NL-57..59, KI-146..147, RG-256..259, NC-29..30, B523 (ea774a73d)
- docs(assay): name the Rust coverage floor per crate (a87f5543b)
- docs(assay): record Rust R-0 spikes and amended adapter design (b3213a61d)
- docs(assay): align Rust methodology with tier decisions (172c909fe)
- docs(rust): persist Rust methodology and work packages (670b6d9ec)

<!-- cmru: pending release notes begin -->
### Added

- B561 WP2: native records and `candidate` events carry advisory `locus`/`window_key`; bad metadata is dropped and counted, never blocks exact-id resume.
  `--carry-over` writes schema-2's six metadata keys beside one canonical top-level `provenance` object; schema-1 blocks remain read-only compatibility.
  Campaign analysis classifies fresh/imported/carried/replayed from provenance rather than judge equality.
- B529: execution-resource settings are no longer part of the native-R2 judge identity. The loaded lane file and the `run-gate.toml` beside it are projected before the judged-tree digest: `budget`, `judge.mutation.jobs`/`jobs_max`/`max_mutants`/`shard_*`/scheduling hints, isolation materialization knobs, `[isolation.limits]`, canary `budget_per_attempt`, and Run-Gate's lane `budget`/`stall_timeout`/`memory`/`resources`/`jobs`/`workers*`/`profile`/`description` plus top-level `profile`/`footprint`/`resources`. Comment-only edits of those two files no longer invalidate either. Tests, fixtures, sources, argv, env, `budget_per_candidate`, liveness and every other file still invalidate (B088). Every new state record stores `resource_sha256`; a resumed `crashed`/`hung`/`budget_exceeded` record re-executes when it changed (`resume.resource_rejudged_total`).
- B527: a changed judge never overwrites another judge's record. Before a write replaces `<store>/<id>.json` of a different judge, that file is hard-linked to `<store>/judges/<judge>/<id>.json` (bytes untouched), and the new `judges/` and `judges/<judge>/` entries and the link are synced to disk before the flat record is replaced; a returning judge resumes its generation and promotes it back (`resume.promoted_total`).
- B530: `assay run --resume --carry-over STATE_DIR --carry-over-reason TEXT` reuses `killed`/`survived` records of another judge identity (flat and `judges/*` generations) with provenance: `judge_sha256` stays the executing judge and a `carry_over` block names the judge it was imported into, the source, the reason, the time and the importer version. Records filed under the wrong identity, of a refused shape or another bucket are not taken. `--merge-state STATE_DIR` copies records of the same judge from another store (permissive). `--shard K/N` runs leave a `shard.manifest` (index, count, judge, plan digest) in their store, and `--merge-shard-store STATE_DIR` (one per shard) is the STRICT whole-lane merge: an absent, empty, duplicated, foreign-judge, changed-plan, incomplete or polluted store refuses `BAD_LANE_CONFIG` before anything runs. Progress events `carry_over`, `candidates.imported_total`; `assay analyze campaign` reports `state.imported` and a `carry-over:` text line.
- B531: `--only-candidates FILE` / `--exclude-candidates FILE` restrict execution in every mode (with `--shard` too); left-out candidates without a resumed or carried-over record are reported never started, the R2 claim is not a PASS and its detail starts `PARTIAL:`. `assay plan <lane> --list-pending --state-dir DIR [--judge SHA]` prints the ids still to do, one per line, in plan order.

### Fixed

- B251: keep the completed command outcome through the window-host process-tree protocol, so an exited leader with surviving descendants is recorded as `crashed` instead of aborting candidate projection. Validate the final outcome before the candidate's first mutation-state write, so a validation error and its `crashed/EXEC_FAILED` disposition are committed together and resume cannot retain a pre-projection bucket. The campaign continues; judge identity `/15` rejects pre-fix `/14` completed-leak records for re-execution, while malformed records with the current identity still fail validation. Budget and hung cleanup keep their own buckets.
- B533: the 12.2.0 release attempt (`cd77603bb`, full tester-unified suite) failed four tests that the pre-merge `tooling-tests` lane never ran. The shared termination table still expected a timeout whose cleanup reaped a descendant to classify `LEAKED`/`crashed`; B251/A-506 made a timeout or hang keep `budget_exceeded`/`hung` after cleanup, so the row is now `timeout-beats-cleanup-leak` with a `hang-beats-cleanup-leak` sibling. The verify trust boundary now lists the v19 `CandidateOutcomeError` record type that `assay verify` rebuilds. `tooling-tests` now also runs the termination table and its consumers, the trust boundary, the dataclass contract and the B105 exclusion controls. The `analysis` lane's R1 coverage of the B530 carry-over refusal and text closeout line now comes from `analysis/tests`.
- B534: the 12.2.0 release attempt 2's R1 lane (`self-qualification-provisional`) found 15 uncovered `src/assay` lines from B251. They are now covered by behavioural tests: the `CandidateOutcomeError` refusals, `MutantOutcome`'s `candidate_error` type/ledger/ingested refusals, the state-record `candidate_error` refusals, the window-host `underlying_outcome` wire refusal, and the missing-projection invariant. One unreachable branch was removed. The merge checklist now requires the R1 lane for changes to `assay/src/**`, and tester-unified for changes to `assay/analysis/src/**`.
- A-507 / B535: the R2 postponement window of `self-qualification-provisional` (B169) is extended to `< 12.3.0` by operator decision 2026-11-12, so 12.2.0 is released gated by R0, R1 and the R3 canary; assay's own R2 runs afterwards as the T3 check on the 12.2.0 release and stays a named known issue until a PASS is recorded.

### Changed

- Verdict schema v19 is a hard cut from v18. Native crashed candidates may carry bounded `candidate_error` evidence; completed process-tree leaks require the completed `underlying_outcome` unless that candidate is explicitly recorded with a projection error. See the v18-to-v19 consumer migration.

### Documentation

- Added and aligned the planned Rust methodology, README matrix, design rationale, consumer guidance, decisions A-498-A-505, and backlog entries B241-B250 with operator decisions D1-D8. Rust remains unimplemented; the docs define the T2 sequence and single canary, asynchronous diff-scoped T3 R2 policy, and `tester-unified-rust` image cache with `cargo fetch --locked` and offline locked lanes.
- B251 / A-506: document the R2 leak root cause, per-candidate crash recovery, v19 consumer migration, and acceptance conditions.
<!-- cmru: pending release notes end -->

## [12.1.1] - 2026-11-09
<!-- cmru: generated -->
<!-- cmru: source-end=520e9ae660dbd0462959fa5151a55d30af078339 -->

### Fixed
- fix(assay): harden release-gate checks after 12.1.0 (B236-B240) (04622d0de)

### Documentation
- docs(assay): correct B236-B240 commit records (3985d0329)
- docs(assay): record B236-B240 verification and status (1439d3350)
- docs(assay): correct B239 failure groups and B240 HOME evidence (40e66a2dc)
- docs(assay): file B236..B240 (b105 lane policy tests, release-gate HOME guard, waiver-window docs binding, pre-merge gate set, post-R0 phase risk) (d0cbd6571)

<!-- cmru: pending release notes begin -->
### Fixed
- B236: the B105 report checker's full-qualification lane environment policy now has refusal-direction tests for extra, missing, emptied, reordered and wrongly shaped environment and infrastructure declarations. B237: remote release-gate delegation refuses unset or empty `HOME` with the remote-gate configuration remedy while local delegation remains available. B238: the public-docs test derives the R2 waiver interval from `WINDOW` and binds the README, consumer and design-guide spellings after whitespace normalization. B239: the pre-merge `tooling-tests` lane now includes the B105 checker and public-docs window tests, with the path trigger recorded in `nyxloom-trove/WORKFLOW.md`. B240: all four container-side launchers no longer write `safe.directory` to a container-user global Git config; per-invocation config or `GIT_CONFIG_*` environment replaces that HOME dependency. The full delegated release gate needed to close B240's live phase evidence remains pending. (04622d0de)
<!-- cmru: pending release notes end -->

## [12.1.0] - 2026-11-09
<!-- cmru: generated -->
<!-- cmru: source-end=2f7f386cccc3f73f84dd5519289130507df7df25 -->

### Added
- feat(assay): use env-only observer endpoints and delegate release gates (531c57e9e)
- feat(assay): observer launchers use the per-level cgprofile socket path; host Docker GID from override or docker.sock (B522) (c7b439ccb)
- feat(assay): leaked-process-tree names the leaked processes (pid/ppid/comm/argv) in claim detail, progress and stderr (B233) (cdc14e42e)
- feat(assay): judge.mutation.candidate_fail_fast, candidate-only -x and no coverage for native pytest R2 (WP1) (882c7aaa1)
- feat(assay): isolation.materialize = tmpfs-worker, one restored-in-place tmpfs tree per mutation worker (B223) (14930488a)
- feat(assay): B224 export carries the verified claim set and declared paths (rigor-evidence A-1a) (063519163)
- feat(assay): B219 assay analyze export, the rigor-fragment judgment facts (rigor-evidence A-1) (df7300385)

### Fixed
- fix(assay): registered release gate green in the delegated HOME-less lane (b105 checker env-only policy, release-gate test HOME, docs window derived) (8e4b5acc7)
- fix(assay): close x02-e4 review gaps (c3488d82a)
- fix(assay): close host socket review findings (a4ff1f445)
- fix(assay): strict Docker GID source (non-unix DOCKER_HOST and root-group socket refused), GID-bearing collision message, deterministic default-socket tests, B212/B522 reconciliation, RESOURCE-PROFILES observer name (24c9f53be)
- fix(tnt): R2 lane qualifies from a tag (TNT-63): drop docstring-only init targets, private-socket tmux teardown, deadline-based TUI waits (f3aac7c4d)
- fix(assay): B233 review: zombie describe test, stronger cmdline redaction, capped progress list, docs (30371d34b)
- fix(assay): B229 import on Python 3.11 (Coverage line-map defaults via default_factory) + 3.11 floor guard test (db44d9d0e)
- fix(assay): candidate_fail_fast preflight runs the exact candidate command to a full PASS, bounded timeout, -x guidance, tests (WP1 review M1/L1-L5) (38d8413e4)
- fix(assay): list _tmpfs_worker.py in the self-qualification whole-source target lists (B223) (4611221b3)
- fix(assay): B105 launcher env/mount checks no longer race SIGPIPE under pipefail (grep -q on a here-string, not a printf pipe) (a3505563a)
- fix(assay): prime the template index, bound the child closure to new objects, tiered clone verification (B219 B220 B222) (fb2cf5e27)

### Changed
- docs/test(lows-1): review fixes (ciu CIU-114 catalog wording, assay unattended-cancel credential scrub assertion) (4b238d15f)
- assay: extend provisional R2 postponement window (7ad24b884)
- assay: harden gate observer and signal checks (16a9e318b)
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)
- assay: apply host service socket amendment (511456d68)
- backlog: assay B229 does not import on Python 3.11 (found in netcup-api-filter@cf6de42) (2f41dcb45)
- assay: B217 per-step materialize timings, B218 raw fsync vs eatmydata preload (found writing dstdns PARALLELISM-AND-PERFORMANCE) (93db7f90f)

### Documentation
- docs: say cgprofiled in the text merged from the endpoint work (cli-extended example, assay tool messages, netcup docs) (7a4159ffc)
- docs(assay): B226 fix needs both the deadline and a hoisted topology check; orphan cause and observation hedged (review round 1) (712630ff7)
- docs(assay): B226 root cause measured (P22 bootstrap rev-parse runs without the deadline); drop duplicated B225/B226 blocks (db084ba5e)
- docs(assay): file B234 (zombie vs live leaked descendant state) from B233 review F4 (179139734)
- docs(assay): B233 backlog and CHANGES (7a2797c26)
- docs(assay): remove stray merge markers from the backlog (4678caf80)
- docs(assay): B223 status carries the measured cow vs tmpfs-worker comparison (no wall gain on btrfs CoW; needs cheap_clone) (4ce7280cc)
- docs(assay): drop stray merge marker line (a0190a17b)
- docs(assay): renumber the isolation-hang backlog item to B226 (B225 is the ZFS evaluation) (e7327da2f)
- docs(assay,cowtree): backlog B225, COW-BL-07/08 from the OpenZFS evaluation (v1001) (38e1eba72)
- docs(assay): file B225 (test_isolation topology test hang, investigation) (8725b877d)
- docs(assay): backlog B219-B223 from the materialization-backend experiment (v1001) (5678f4f6c)

### Testing
- test(assay): cover the materialize/tmpfs lane-file loader and the tiered max_total_object_bytes refusal (12.1.0 self-qualification-provisional UNCOVERED_LINES) (0c12456d0)
- test(assay): a release without a verdict-schema change must not fail the CHANGES schema-note check (12.1.0 release gate failure) (01c11a32e)
- test(assay): fix three B219/B220 test-side defects (stripped porcelain column, no-op child commit, reason-code name) (659e8305f)

<!-- cmru: pending release notes begin -->
### Added
- B233: a `leaked-process-tree` refusal now names the leaked processes. The R0 claim detail reads `leaked-process-tree: pid=N ppid=M comm=C argv=...` (bounded by the claim detail limit), the `command_finished` progress event gains `leaked_descendants` (first 20 of `pid`, `ppid`, `comm`, optional `cmdline`) and `leaked_descendants_total`, and the run prints `assay: leaked process outlived the command: ...` on stderr. The optional `cmdline` of a process-tree descendant is at most 16 arguments of 200 characters, best-effort redacted (secret-named `NAME=value`/`NAME: value`, `Bearer`/`Basic` tokens, URL userinfo, `-pSECRET`, the argument after `-H`/`--header`/`-u`/`--user`/`-p`/`--env` or a secret-named flag, all but a 24-character prefix of a `-c`/`-e`/`-E` string); treat it as possibly containing secrets. The verdict schema accepts `cmdline` as an optional key and is unchanged, but a verdict containing it fails the key-set check of an assay older than this change. Documented in `docs/CONSUMERS.md`.
- `assay analyze export` (B227, rigor-evidence package A-1): verifies a verdict and writes its judgment-fact fragment (`urn:vbpub:rigor-fragment:1`, kind `assay-lane`: outcome, R1 coverage, R3 canary, R2 counts, score and survivors, no resource numbers). Verdict schema 18 only (older verdicts fail with `VERDICT_SCHEMA_ARCHIVED`); more than 500 survivors go to a `<out>.survivors.json` sidecar. Verdict schema unchanged. See `docs/CONSUMERS.md`.
- `assay analyze export` fragment gains `claims` (the verified claim set `[{rigor, outcome}]`, R0..R3, the only source of R1/R2/R3 for a consumer), `inputs` (`isolation.link_paths`) and `judged_paths` (`judge.source_roots`) (B228, rigor-evidence A-1a). Additive: optional keys of `rigor-fragment/1`, no major bump, verdict schema unchanged. `docs/CONSUMERS.md` is now the normative text and the canonical schema copy of the assay-lane fragment.
- `assay.mutation.JUDGE_IDENTITY_LABEL`: public name of the judge identity label (`assay-judge-identity/15`), used by the export. The new identity re-executes `/14` records so completed-leak corruption and durable candidate-error state are evaluated under the current contract.
- WP1: new lane key `judge.mutation.candidate_fail_fast` (opt-in, native pytest lanes): candidate commands, never the baseline, drop their pytest-cov options and gain `-x -p no:pytest_cov`, so a killed mutant stops at its first failing test and pays no coverage cost. A preflight runs the exact candidate command (witness plugin included) to a full PASS on the unmutated snapshot and refuses the lane with `BAD_LANE_CONFIG`, naming the exit and the first failing test, otherwise (every nonzero exit would otherwise be a false kill, including a test that fails only at setup once pytest-cov is off); it has its own timeout, twice the baseline's wall time. The transform is folded into `judge_sha256` only when on (turning it on or off invalidates resume records; all existing identities are unchanged), is ignored under `--cold-witness`, and leaves the failed-call witness active only when the lane's declared argv has no `-x`/`--maxfail` (a user `-x` disables the failed-call witness: adopting the key means removing `-x` from the lane argv).

### Changed
- B522 / WP-E4: the tester and self-qualification launchers require `CGPROFILE_OBSERVER_SOCKET` from the host environment and mount its directory read-only at the same path inside the container. All six observer lanes declare `ASSAY_RESOURCE_OBSERVER_SOCKET` as `required-env`; a missing endpoint now names its variable and remedy. The 2026-11-08 operator decision extends the B169 R2 waiver to `assay >=10.0.0, <12.2.0` for the release carrying this E4 env-only launcher and delegated release-gate work; R2 will run later on the latest release. Version 12.1.0 is inside the window; 12.2.0 and later require a new operator waiver decision. `tools/release-gate.sh` accepts the required `ASSAY_RELEASE_GATE_HOST` selector (`local`, `v1001`, or `r1002`); remote runs transfer the candidate Git bundle and are accepted only when `meta.json` matches `CMRU_RELEASE_GATE_COMMIT` and `result.json` is `PASS`. The CMRU transaction and credentials remain on the controller. See `docs/CONSUMERS.md` and `docs/DESIGN-GUIDE.md`.
- B219: the sealed snapshot template's Git index is refreshed once before sealing (`update-index --refresh`), so `git status` in a copy-on-write clone validates by `lstat` instead of hashing the whole worktree for every candidate (measured on a 7.6k-file repository: 173.6 MB to 37.2 MB read and 2.31 s to 0.33 s materialize per candidate). A clone that does not preserve inode numbers or timestamps still hashes and stays correct.
- B220: under `verify_clone = "tiered"` the child closure limits are computed from totals recorded when the seed was prepared plus the objects the replacement adds (commit, trees on the path, new blob) with one `cat-file --batch-check`, instead of two `rev-list --objects` walks over the whole pack per candidate. The limits fire at the same thresholds; a path containing a newline, a repository prepared without base facts, and `verify_clone = "full"` keep the full walk.
- B222: new lane key `isolation.verify_clone = "tiered" | "full"` (default `tiered`). Tiered proves the sealed template completely once (at build), repeats the complete clone proof for the first and every 25th clone, and otherwise checks the replacement's identity (HEAD, index tree, the blob at the replaced path, the replaced file's bytes and mode). The post-command dirt check is unchanged and still runs for every candidate. `full` keeps the pre-B222 per-clone proof.
- B223: new lane keys `isolation.materialize = "cow" | "tmpfs-worker"` (default `cow`), `isolation.tmpfs_root` (default `/dev/shm`) and `isolation.tmpfs_max_mib` (default 1024). With `tmpfs-worker` each mutation worker thread owns one tree on the declared memory-backed directory, copied once from the sealed template (index refreshed inside the final location) and fully proved on its first candidate; per candidate only the replaced file is written, and afterwards the file, index, `HEAD`, planted `link_paths` and added loose objects are restored and the whole tree is scanned against its pristine stat map (entries a candidate added are removed; a changed or missing entry drops the tree, which the next candidate rebuilds). A directory that is not a tmpfs, a tree above `tmpfs_max_mib`, too little free space or a write error falls back to the copy-on-write clone path with one stderr advisory. Baseline materializations, nested materializations and non-copy-on-write workspaces always use the old path. Verdict inputs and the post-command dirt check are unchanged; see docs/CONSUMERS.md for the run-gate side (a sized `/dev/shm` or `--tmpfs`).

### Fixed
- The registered release gate runs green in a delegated, HOME-less lane again: `tools/b105_report_check.py` accepts the env-only observer lane policy (`env_passthrough = ["PATH"]` plus the `required-env` infrastructure entry; it rejected every valid full R2 report), the `release-gate.sh` tests no longer depend on the caller having `HOME`, and the provisional-lane docs test derives the waiver window from the gate script's single `WINDOW` and ignores line wrapping.
- B229: assay imports on Python 3.11 again (12.0.0 died at `import assay` with `ValueError: mutable default <class 'mappingproxy'> for field unclassified_lines`). The three `Coverage` line-map fields (`unclassified_lines`, `excluded_lines`, `missing_branch_lines`) now use `field(default_factory=...)` instead of a shared `MappingProxyType({})` default, which 3.11 rejects (3.12+ only rejects list/dict/set). Values and verdict output are unchanged. New `tests/core/test_b229_python311_floor.py` parses every shipped source file with the 3.11 grammar and rejects any unhashable dataclass field default, so the declared `requires-python = ">=3.11"` floor is tested.
<!-- cmru: pending release notes end -->

## [12.0.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=506744371ccb24276854b2f6d3e1e5f774f614d1 -->

### Fixed
- fix(assay): scheduler integration tests ignore the ambient observer socket (64ff04a77)
- fix(assay): cold-witness autoload tests ignore unrelated runner-image plugins; merge status in backlog/CHANGES (33bea83cd)
- fix(assay): extend the B169 R2 postponement window to below 12.1.0 (operator D1, 2026-11-04) (48d7ba544)
- fix(assay): B085 R3 canary honours allow_test_path_targets, B187 shared R0 observation mapping, B194 small pilot fill; test: B184 synthetic 10.0.1 fixtures (a3aefbd49)
- fix(assay): lazy cowtree import, dead-run collection, cleanup advisory (B196 B197 B199) (301d31d10)
- fix(run-gate): address PR3 capacity review (5e1a2aae2)

### Changed
- assay: B216 backlog note (e961ab176)
- assay: B216 SQL qualification launcher probes the daemon socket DOCKER_HOST names when the host path is absent in the devcontainer (4a9850613)
- assay: B216 cover the archived-v17 verdict shape check (analysis R1 gate) (263df0409)
- assay: B216 standalone R2 gate tests state the v18 fields; frozen schema digest; CHANGES, backlog (07957f01f)
- assay: verdict schema id/title v18; drop unused imports (gate pyflakes); temp artifact diff (395158d74)
- Merge branch 'main' into merge-assay-20261104 (f867dc322)
- Merge branch 'finish-p220-assay-20261104' (a6b7827e2)
- Merge branch 'fix-assay-1-20261104' (db7125e2f)
- Merge branch 'fix-assay-2-20261104' (1439be1ed)
- assay tests: window-host fakes accept the optional profile kwarg (22fc4ac69)
- Merge fan-assay-b206-20261103 (B206 observer profiles, B208 verdict v18) into B207 scheduler line (418f6a2b4)
- Merge branch 'backlog-platform-20261104' (e69a27940)
- Merge branch 'finish-assay-1-20261104' (82ffbccbf)
- Merge branch 'finish-assay-rg-iob-1-20261104' (475d6e8c7)
- Merge branch 'fan-assay-sched-20261103' (406201506)
- assay backlog: owner-uid launcher overlay, drop ASSAY_GATE_HOST_DOCKER_GID (B211, B212) (9df778234)
- assay: B207 coverage gaps: guard-path tests, drop unreachable canonical-exhausted return (88db8c2ee)
- assay: _schedule.parse_history catches RecursionError like every untrusted JSON parse site (a9403e9bc)
- assay: shift B105 coverage-exclusion map for mutation.py import added by B207 (ef55a1a84)
- assay(gate): the SQL witness canonicalizes the profile summary only when the verdict carries one (7769d3037)
- assay: B207 _schedule.py joins whole-source target lists, records decorators, dataclass contract (0c3b7fffd)
- assay: observer profiles replace Assay's own resource sampler; verdict schema v18 (B206, B208, B203, B205) (cf620c444)
- assay: cgprofile observer contract 3 client and resource-profile/1 builder (B206) (b4f2e6e00)
- assay backlog: B209 durability and fsync cost under the relaxed default (0887e93c7)
- assay: wire B207 scheduling into native R2 dispatch, config, CLI and analysis (c557efd46)
- assay: two-ended-matching scheduler core for parallel native R2 (B207) (19eb687c2)

### Documentation
- docs(assay): renumber the duplicate backlog id B213 (ingested-lane plan TypeError) to B215 (68f64423b)
- docs(backlog): file RG-154, RG-155 and B213, B214 from the first dstdns native R2 pilot (fd834b932)
- docs(assay): file B213 (plan crashes on an ingested-mutation lane; dstdns@8250c2ee context) (180c9706e)
- docs(assay): backlog status for B085 B187 B194 B184 (a3154e1a0)
- docs(assay): backlog status for B196 B197 B199 B200 (3f98df4f4)
- docs(assay): file B210, rename build/lint requirements manifests to the use-case-prefix convention (ed21a05d0)
- docs: point B103 and RG-56 at their archive tags after worktree close-out (94f3ee478)
- docs(assay): B206 resource profiles from the cgprofile observer, verdict v18 migration notes, backlog status (e5ca644b4)
- docs(assay): file B206-B208 (resource numbers from cgprofile only, ordering, profile schema) (c1d6f0698)

### Testing
- test(assay): liveness window close, mutation B203/B206 record/telemetry, schedule history edges (56da20b22)
- test(assay): verdict v18 summary checkers and bucket rules edge coverage (B203/B206/B207/B208) (e9e44e9a6)
- test(assay): observer_windows edge coverage (B206) (ce8964463)
- test(assay): cover B197/B199 adapter and runner branches (d91af0feb)
- test(assay): CoW parity test compares git status and index (B200) (43f38ef7c)

<!-- cmru: pending release notes begin -->
### Added
- B207: two-ended-matching candidate scheduling for parallel native R2 (`--jobs` above 1). Candidates are classed high, normal or low by predicted peak RSS and dispatched longest-first with at most one high running; `--memory-budget-bytes` (`ASSAY_R2_MEMORY_BUDGET_BYTES`) adds an admission rule on the predicted RSS sum (one candidate always runs, a queued high reserves the slot). Predictions come from what assay already records (`elapsed_seconds`, `peak_rss_bytes`, kept in `.schedule-history.v1` in the state directory), then live and last-campaign file medians, lane medians, and the new lane keys `judge.mutation.prediction_wall_seconds` and `prediction_rss_bytes`; the class factors are `schedule_high_factor` and `schedule_low_factor`. Progress candidate events gain `dispatch_position`, `prediction` and `prediction_error`; the state directory gains `schedule-summary.v1` (not `*.json`, so candidate-record globs stay exact); `assay lanes --json` gains `capabilities` (`r2-memory-budget`, `r2-schedule-tem`). Results are unchanged and independent of the order. Cgprofile-sourced numbers (B206) and the verdict schema fields (B208) are not part of this change.

- B206: native R2 resource numbers come only from the cgprofile observer (contract 3). Every started candidate gets one measurement window on its root process (`window-open` after spawn, `window-close` after the root exits and before it is reaped, so CPU is exact; `cgroup` mode at `--jobs 1`, `process-tree` above) and records a `resource-profile/1` object as progress `profile`, state `profile` and one line in `profile-<lane>.jsonl`. Without the observer the profile is an explicit `NO_MEASUREMENT` with a reason code (`OBSERVER_UNAVAILABLE`, `OBSERVER_REFUSED`, `OBSERVER_CONTRACT_UNSUPPORTED`, `OBSERVER_ERROR`, `WINDOW_LOST`, `NOT_STARTED`); there is no fallback reader and no second sampler, and a missing measurement never changes a bucket, an outcome or an exit code. The candidate root is a child subreaper. The scheduler history is `assay-schedule-history/2` (profile digests; history/1 from 11.x is still read).
- B203, B205: every native state record stores its `worker_count`; every native killed candidate records `first_failing_test` (progress, state and verdict; null when unknown).
- `assay lanes --json` capabilities `r2-resource-profile` and `verdict-v18`.

### Fixed
- B216: the packaged verdict schema's `$id` and `title` now name v18 (they still said v17 after B208, so the wheel and zipapp loaded a schema whose identity disagreed with `VERDICT_SCHEMA_VERSION`); unused imports removed from the B206/B208 tests; the standalone real-R2 gate tests state the v18 `judgment.r2` fields (`worker_counts`, `profile`, `schedule`) and `first_failing_test`, normalizing only the host-dependent observer breakdown.
- B085: the R3 canary target's test-path veto honours `judge.allow_test_path_targets` (a test FILENAME is still refused) and its refusal names the flag.
- B187: R0 result classification maps the observation status through `contention.observation_input` instead of a hand-written copy.
- B194: `tools/b110_pilot_select.py --size` below the per-file plus missing-operator minimum falls back to a seeded operator-covering fill; only a size below the operator count is refused.
- B184: synthetic 10.0.1-shape `crashed` and `budget_exceeded` state fixtures prove the resume rejection for every bucket.
- Test hygiene: the cold-witness child-pytest tests that rely on plugin autoload now switch off the unrelated entry-point plugins the runner image installs (xdist, anyio, run-gate profile, platformdirs), which made the "pytest-cov only" receipt assertions fail with the current tester image. The scheduler integration tests no longer inherit the gate container's `ASSAY_RESOURCE_OBSERVER_SOCKET` (they assert the no-observer profile).
- B196: the copy-on-write adapter no longer imports `cowtree` when `MDT_COW_ROOT` is unset (and `COWTREE_MODE` is `auto` or `off`), so a missing sibling package cannot become an import error before any verdict.
- B197: a run now collects dead copy-on-write runs (killed by SIGKILL or a container kill) through `cowtree.gc` before opening its own run; collection failure is an advisory.
- B199: a copy-on-write workspace that fails to close after the measurement finished is reported as `assay: advisory:` and the verdict stands; a leaked snapshot state still refuses.
- B200: the CoW-versus-plain snapshot parity test now compares `git status`, the index entries and the index tree against HEAD's tree. The real-btrfs CI run of it remains open.

### Changed
- **Verdict schema v18 (B208), a hard cut from v17** (assay 12.0.0; requires run-gate 24.4.0, which reads both shapes). `judgment.r2` gains `worker_counts` (candidates per worker count; `jobs` is now the campaign maximum), `profile` (counts of profile statuses and reason codes, with the observer identity) and `schedule` (policy, thresholds, budget, prediction-source counts, error summary), and every native killed mutant carries `first_failing_test`. No per-candidate resource number enters the verdict. `assay verify` refuses v17; `assay analyze campaign` still reads an archived v17 verdict (shape-checked, read-only) and writes analysis schema 3, where a candidate carries `profile` instead of `peak_rss_bytes` and `cpu_seconds`. The judge identity label is `assay-judge-identity/14`, so assay 11 state records are cache misses on resume.
- Extend the provisional-release R2 postponement (B169) to assay versions below 12.1.0 (operator decision D1, 2026-11-04) so 12.0.0 ships under it; R2 runs later with `--jobs` on the scratch host. The window is one constant in `tools/self-qualification-gate.sh` and the full `self-qualification` lane is unchanged.
- Native R2 progress and state now drain by dispatch position instead of canonical index when scheduling is active (`--jobs` above 1); a serial run is unchanged. `assay analyze campaign` accepts a progress stream whose finished candidates are a contiguous prefix of dispatch order rather than of canonical index.
- Documented the supported `--jobs` range and the limits that bind at high worker counts (consumer guide, "Candidate scheduling and the admission budget").

### Removed
- B206 (no aliases; run-gate 24.4.0 reads both shapes): the progress, state and analysis keys `peak_rss_bytes`, `cpu_seconds`, `write_bytes`, `judge_rss_bytes` and the progress `resources` object; the liveness monitor's own RSS and IO reads (`tree_sample`, `process_rss_bytes`, `/proc/<pid>/io`, `/proc/<pid>/statm`) and numeric tally; the `LivenessRunner` `sampler` argument; the sidecar's numeric keys (it keeps `spawned_at`). Liveness keeps only its CPU-progress read of `/proc/<pid>/stat`, never recorded.
<!-- cmru: pending release notes end -->

## [11.0.0] - 2026-11-02
<!-- cmru: generated -->
<!-- cmru: source-end=d3cfab031ff73ceacdad639646321c3dcdf7fd8f -->

### Added
- feat(assay): 11.0.0 prep (B169 window <11.1.0, tolerant procfs ppid scan, schema notes for jobs/attribution) (5a0545e5d)
- feat(assay): isolate serial mutation windows (412273eaa)

### Fixed
- fix: close WP8 v17 full-suite gaps (1272121e5)
- fix: import report summary through public surface (75233fdc4)
- fix(assay-analysis): honor jobs_max in campaign analysis (254a3403f)
- fix(assay): close PR1b gate regressions (9eeb3d0df)
- fix(assay): harden window-host result parsing (8e991cdd8)
- fix(assay): forward termination through window hosts (ee8e00c51)

### Changed
- Fix WP8 review findings (960981951)
- assay: add verdict schema v17 for 11.0.0 (755b0502f)
- assay: implement parallel native mutation scheduling (37900dc9f)

### Documentation
- docs(assay,run-gate): known issue for flaky-kill credit (B204, B205); RG-142 (6204dd4d7)
- docs(assay): file 10.2.0 pre-release review follow-ups B196-B201 (346b6fc67)

### Testing
- test(assay): postponement window assertion matches <11.1.0 (d3cfab031)
- test(assay): drop unused signal import (49b023434)
- test: refresh reviewed dataclass contracts (e12a64886)
- test: carry v17 canary cause evidence (82d89a662)
- test: align v16 reuse refusal expectation (6c9f264df)
- test: refresh B105 exclusion line inventory (c2d3646bf)
- test: align policy presence fixture with verdict v17 (6700f8fc8)
- test(assay-analysis): cover PR1b jobs_max lane semantics (12f721e66)
- test(assay): self lanes declare jobs_max, not jobs (b1b392fd2)
- test(assay): cover native R2 runtime worker default (8ffbfe704)
- test(assay): distinguish mutation policy from runtime jobs (fb36b3a54)
- test(assay): pin immutable limit broker responses (7fa1e22fd)
- test(assay): pin PR1b gate regressions red first (8e136027d)
- test(assay): cover PR1a liveness cleanup branches (407972710)
- test(assay): cover PR1a worker boundary regressions (1e7790358)
- test(assay): specify isolated mutation window host (fe85f8839)

### Documentation
- A flaky suite test can turn a surviving mutant into a recorded kill in any run, serial or parallel (B204, B205). The 56-candidate `--jobs 1` versus `--jobs 3` pilot agreed on 53 candidates; all three disagreements trace to intermittent failures in the project under test, and `--jobs 3` matched isolated serial replays on every candidate. Treat bucket differences between runs as suite flakes unless an isolated serial replay reproduces them.

### Added
- Extend the provisional-release R2 postponement (B169) to assay versions below 11.1.0 so 11.0.0 ships under it; the full `self-qualification` lane is unchanged.
- Run native R2 candidate windows concurrently with `assay run --jobs N` up to the lane's `judge.mutation.jobs_max`, using coordinator-ordered progress/state and conservative overlapping limit-event attribution.
- Add `jobs` and `attribution` to the progress run event and `worker_index` to candidate events; resume identity stays independent of worker count, and the WP7 retry tail remains serial.
- Record this invocation's effective native R2 worker count and attribution in
  verdict schema v17. Resumed candidate state does not retain earlier worker
  counts, so these fields do not summarize a mixed-count campaign;
  campaign-wide attribution is tracked in B203. Retain the underlying suite
  outcome and descendant identities when cleanup finds a process-tree leak,
  while keeping that candidate in `crashed`.

### Changed
- Require a cheap-clone workspace for native R2 runs with more than one worker. Assay 11.0.0 makes verdict schema v17 a hard cut from v16, replaces process-tree `cleanup_seconds` with signal and descendant identity evidence, and adds `canary_attempt.cause` so verification can re-derive the R3 attempt.
- Consumers must regenerate v16 verdicts; v16-era judge identities cause resumed campaign records to be re-executed. Run-Gate reads only top-level verdict fields, CMRU reads exit codes, and dstdns remains on its v15 pin.

### Fixed
- Make campaign analysis read v17 `judgment.r2.jobs` and `attribution`, and refuse v16 verdicts consistently. The one-worker default still applies when a native lane has no runtime selection.

## [10.2.0] - 2026-11-01
<!-- cmru: generated -->
<!-- cmru: source-end=2266ee8c2f1da5b359e320e255e1d29c1dd2f2f6 -->

### Added
- feat(assay): add sealed CoW snapshot templates (89a7a9fb7)
- feat(assay): add CoW workspaces and raw fsync (ed0872495)

### Fixed
- fix(assay): fall back to plain snapshots for a non-btrfs CoW area (ec5374fec)
- fix(assay): use the raw fsync syscall only on 64-bit Linux (897c144f1)
- fix(assay): re-fix the replaced file's directory mtime in Level B clones (f78e3c065)
- fix(assay): include cowtree in SQL witness bootstrap (f6f72ef99)
- fix(assay): drop unreachable None guard in _close_repository (00a2fcda2)
- fix(assay): repair CW8 preflight and tester gates (1defadb9c)
- fix(assay): include cowtree in sparse clones (11b0b3c1e)

### Changed
- chore(assay): prepare 10.2.0 inputs (B169 window <10.3.0, B194/B195, CHANGES) (391456ce0)

### Documentation
- docs(assay): record the 10.2.0 review fixes (16f3ddca0)
- docs(assay): file B192 launcher cancellation test flake (9170dc585)

### Testing
- test(assay): specify CW9 sealed template clones (b20bc6b5d)
- test(assay): cover SQL witness bootstrap and diagnostics (0bbc07e55)
- test(assay): pin CW8 gate regressions (165c15784)
- test(assay): specify CoW workspace seam (ec2f8a6e6)
- test(assay): specify preload-safe fsync fallback (0b889d661)
- test(assay): specify raw fsync durability seam (51a125f3a)

<!-- cmru: pending release notes begin -->
### Added
- Auto-detect a user-owned btrfs workspace for higher-rigor snapshots and reflink packed Git objects through cowtree, with the existing copy path retained when no CoW area is configured.
- For cheap-clone workspaces, seal one verified base snapshot and clone it per execution unit, applying replacements inside each clone while preserving the existing no-CoW path and verdict buckets.

### Changed
- The R2 postponement for self-qualification (B169) is valid for release versions `>=10.0.0,<10.3.0`.
- Run each serial native R2 command window in a dedicated Assay process while retaining the existing candidate buckets, resource evidence, resume records, and v16 verdict shape.

### Fixed
- Use the Linux fsync syscall directly for mutation state, pilot state, and verdict writes, so replacing `os.fsync` cannot bypass durability. Only a 64-bit Linux interpreter uses the raw syscall; other platforms use `os.fsync`.
- A valid CoW area whose backend is not btrfs (XFS reflink, or btrfs without unprivileged subvolume deletion) keeps the plain copy path with one advisory line instead of failing every snapshot lane.
- A cheap-clone replacement restores the fixed mtime of the replaced file's directory, matching the plain snapshot exactly.
- Keep B105 target inventories sorted, classify the new workspace estimate through the shared record contract, and exercise CoW cleanup failures without replacing the original refusal.
- Refresh the B105 exclusion line map after the CW8 source import shifted its reviewed `TYPE_CHECKING` block.
- Include stdout and stderr tails when SQL qualification's assay run fails before writing its verdict artifact.
<!-- cmru: pending release notes end -->

## [10.1.0] - 2026-10-31
<!-- cmru: generated -->
<!-- cmru: source-end=33123538c07316632b618c8e3587dbee881c65e5 -->

### Added
- feat(assay): retry unresolved R2 candidates serially (bb440b2df)
- feat(assay): add PR0 candidate resource metrics (4680e0054)
- feat(assay): require receipt for R3 import-break (76ac1371e)
- feat(assay): add WP1 termination classifier (aa3adbcf4)

### Fixed
- fix(assay): keep retries inside candidate budget (8cfee5ad3)
- fix(assay): keep R1 judged after a self-signaled R0 FAIL (ff9f8046c)
- fix(assay): correct AP-4 R0 and R1 wiring (a6e1c8ef7)
- fix(assay): complete WP3 receipt canary fixes (1c11a5b71)
- fix(assay): attribute ancestor events with missing candidate counters (9f8595e47)
- fix(assay): preserve replay errors and unknown counters (a636d5fe5)
- fix(assay): apply AP-1 review corrections (d5cf8a82b)
- fix(assay): align replay and state revalidation (4f37c0116)
- fix(assay): refresh coverage exclusion line map (1e42dec6d)
- fix(assay): align R2 termination and resource evidence (415b35f1d)
- fix(assay): preserve canary and timeout semantics (065091320)
- fix(assay): withhold kill credit from unobserved failures (da3fe963c)
- fix(assay): wire R0 termination and telemetry (72acc0573)
- fix(assay): correct real-Go qualification rationale (034d04269)
- fix(assay): align R2 pilot checks with optional limits (62bf8805b)
- fix(assay): preserve non-clean R2 terminal classifications (3f8c5cd00)
- fix(assay): refresh coverage exclusion line inventory (051598e14)
- fix(assay): keep unstable R2 resource windows as telemetry (6451f7fcd)
- fix(assay): cover the WP1 classifier target (3524c7a98)
- fix(assay): construct contention evidence in tests (b6137aedc)
- fix: repair merged R2 gate failures (80e3d81fd)
- fix: repair whole-source R2 start failures (5b042b60b)

### Changed
- Merge origin/main into assay-pr0-20261031 (9fe1b72d4)
- Merge origin/main into assay-wp2-20261030 (a8511d0f4)
- Merge origin/main into assay-pr0-20261031 (6b8f3a4dd)
- Merge origin/main into assay-wp7-20261031 (3b979e252)
- Merge origin/main into assay-wp2-20261030 (e57dfc9ca)
- Merge remote-tracking branch 'origin/main' into assay-wp3-20261030 (40183f724)
- Merge assay AP-1 r2fix (termination classifier, limit-window identity/value split, P2-c) (5f9a8af68)
- Cover WP2 telemetry branches and evidence (702b8cc30)
- Merge remote-tracking branch 'origin/main' into assay-r2fix-20261030 (f29d10373)
- keep Assay Go preflight fixture portable (2bb8ed461)
- Fix WP1 P3 documentation findings (391c71931)
- assay: key no-measurement table projection by row name (d7e30981e)
- assay: assert termination table's no-measurement projection (cfe56b189)
- assay: reconcile WP1 termination contract and targets (e3395f81f)
- Merge R2 start fixes: sorted R1 targets (PWMCP), failure summary ignores coverage banner, IOBench leak and maxfail; backlog id renumbered B171 -> B181 against the descendant-evidence entry (646d445ed)

### Documentation
- docs(assay): close release review notes (c204f1371)
- docs: file assay B183-B185 backlog notes and cowtree owner-manifest known limitation (239403475)
- docs(assay): consolidate WP5 and prepare 10.1.0 (05911789c)
- docs(assay): record WP1 preflight acceptance (3518847f4)
- docs(assay): record WP1 gate status (6d828e37a)
- docs: record R2 triage gate evidence (d909cd3d5)

### Testing
- test(assay): cover retry budget and import-break exit (c62cef169)
- test(assay): update B169 waiver window expectations (160d06484)
- test(assay): capture AP-4 R0 and R1 regressions (9c5a31935)
- test(assay): align standalone R3 lane expectations with receipt semantics (2a1f035b9)
- test(assay): update python import-break statement expectation to the one-line form (360611e43)
- test(assay): pin final AP-5 retry evidence (c6003baa3)
- test(assay): assert retry resource windows (42a60be49)
- test(assay): align fixtures with AP-5 retries (2cb4a73a1)
- test(assay): script AP-5 retry receipts (572348121)
- test(assay): update JS import-break shape assertion to the one-line ts-ignore form (46e8a9773)
- test(assay): let the mutation test driver repeat its last step for the serial retry (36ccf72d7)
- test(assay): specify PR0 candidate resource metrics (258a82365)
- test(assay): cover AP-5 serial tail retries (37e9dd2b5)
- test(assay): add AP-3 receipt canary regressions (43bc47d71)
- test(assay): update stale missing-leaf-counter observer test to ancestor attribution (0e3356019)
- test(assay): keep comparison error fixture uncomparable (e80cdce8a)
- test(assay): align ancestor event expectations (f20891239)
- test(assay): separate terminal projections from classifier rows (acaf0410e)
- test(assay): pin AP-1 regressions before fixes (c3c00ea13)
- test(assay): close AP-1 coverage gaps (b2e97da29)
- test(assay): expect refusal for malformed witness (ea6562dea)
- test(assay): add AP-1 classifier and resource alignment oracles (81b36baab)
- test(assay): expect inconclusive for unattributed canary failures (9efe81b9d)
- test(assay): cover unobserved state revalidation branches (3625c4de7)
- test(assay): distinguish unobserved cached kills (3c678368a)
- test(assay): specify receipt-backed R3 canary (f4c194b15)
- test(assay): add WP2 R0/R1 oracles (66c663559)
- test(assay): use immutable command result fixtures (cf6afce5d)
- test(assay): close R2 telemetry coverage gaps (90317aa32)
- test(assay): cover degradable R2 resource observations (a2cd5d48c)
- test(assay): define WP1 termination decision table (3faa78781)

<!-- cmru: pending release notes begin -->
### R0 and R1
- On a failed R0 command, an external signal, direct resource-limit event, or
  required unavailable observation produces `ERROR/EXEC_FAILED` with
  deterministic detail. A self-inflicted fatal signal such as `SIGSEGV`
  remains `FAIL/COMMAND_FAILED`; a completed PASS remains PASS. A complete
  report failure stays a functional failure unless a higher-precedence limit
  event was observed. `execute_command()` applies this R0 mapping for library
  callers.
- R1 inherits a non-judgeable R0 termination as `ERROR/EXEC_FAILED`, including
  `NOT_RUN`; it cannot use a coverage artifact to mask that infrastructure
  failure. A self-signaled R0 failure keeps R1 judged. When R0 is judgeable,
  R1 applies its usual coverage rules. Declared whole-target paths are sorted
  in R1 and native/ingested R2 verdicts, and R0 execution errors are not
  reported as measured test failures (B181).

### R2
- A PASS with an exited leader remains `survived` even when a direct limit
  event is observed; a PASS with a signaled leader is `crashed`. Any positive
  failure-relevant pids or OOM event makes a non-PASS candidate `crashed` and
  denies kill credit, even with a failed-call witness. After the fail-closed
  initial capability probe, an unavailable or identity-changed candidate
  window is recorded as unobserved telemetry and the campaign continues. A
  `killed` result requires an ordinary exit 1, a current-run pytest failed-call
  witness and clean leader exit. That is the only failure shape that earns
  kill credit with an unobserved window; bare nonzero exits, signals and
  shell-wrapped statuses such as 137 are `crashed`. A configured limit-value
  change keeps the window observed. A completed
  witness-prefix replay with a positive event is discarded in favor of a full
  command with a fresh window; replay errors still propagate.
- After the initial sweep, Assay retries once and serially each candidate run
  in the current invocation that ends `crashed`, per-candidate
  `budget_exceeded`, or `hung`. A deadline mask closes the retry phase. Before
  each retry, if a per-candidate budget is known, the remaining campaign time
  must fit that full budget; otherwise Assay keeps the first-run result. The
  retry uses the shared classifier and replaces saved candidate state (B179).

### R3
- An `import-break` catch requires a normal nonzero exit, the expected
  `COMMAND_FAILED` reason and a matching receipt written by the injected
  statement. Signal deaths, report-derived failures with exit status zero, and
  static checks that fail before the statement runs are `INCONCLUSIVE`; lanes
  that lint or type-check before tests should use `uncovered-line` when R1 is
  declared. A clean control `FAIL` remains visible in the attempt evidence,
  and the verifier derives incomplete transformed runs as `INCONCLUSIVE`.

### Progress and diagnostics
- Native R2 candidate progress and resumable state add process-tree
  `write_bytes`, nested `cpu_seconds` and `peak_rss_bytes`, and the judge's
  `judge_rss_bytes`; unavailable procfs measurements remain null. Candidate
  progress reports configured limit changes in `resource_limit_changes` (an
  empty list when unchanged). Progress retains the top-level `cpu_seconds` and
  `peak_rss_bytes` keys alongside the nested `resources.*` keys. Each serial
  retry emits `candidate_retry` with the first and final buckets.
- `command_finished.resources` carries the window duration, observation
  status, PSI deltas, CPU-throttling duration and direct limit-event deltas.
  R0 emits one advisory line after a failed command with measured PSI or CPU
  throttling. Pressure telemetry stays out of verdict fields, claim details,
  canary descriptions and captured output tails; causal infrastructure
  evidence remains in deterministic claim detail.

### Schema compatibility
- Native R2 accepts optional `resource_limit_evidence` within verdict schema
  v16, the recorded D2 exception to A-477. No verdict key or schema version
  changed.

### Resume state
- A new Assay build re-executes resumed campaign state because the Assay
  version is part of the judge identity. A matching cached `crashed` record is
  reused on `--resume`; use `--resume --rejudge crashed` to execute it again.
<!-- cmru: pending release notes end -->

## [10.0.1] - 2026-10-30
<!-- cmru: generated -->
<!-- cmru: source-end=504b7a9983781bc8cc232f9de1ef4f57d1272525 -->

### Fixed
- fix(assay): close final 10.0.1 review findings (85e20585c)
- fix(assay): preserve clean verdicts under contention (211ad4f77)
- fix(assay): align WP0 regression oracles with shipped output (41bb1f41f)
- fix(assay): restore 10.0.0 canary and load semantics (643db74b0)
- fix(assay): normalize SQL witness resource telemetry (c9432a840)
- fix(assay): report frozen witness mismatch paths (11f095d46)
- fix(assay): raise PSI-only retry threshold (2010d675f)
- fix(assay): bind canary proof to exact injected frame (67741f929)
- fix(assay): attribute contention from direct evidence (c7aff7bf7)
- fix(assay): preserve expected R3 failure under PSI (9c6545f92)
- fix(assay): align R3 verifier with incomplete canary outcomes (d2ab21578)
- fix(assay): scope gate attribution and repair release regressions (8ea6ee6df)
- fix(assay): complete parallel gate regression proof (7e586c260)
- fix(assay): allow parallel gates with resource attribution (2627f64b2)
- fix(assay): preserve campaign scope qualification (a24590839)
- fix(assay): preserve non-R2 campaign completion (a9374f471)
- fix(assay): keep unjudged native R2 incomplete (e6c864502)
- fix(assay): distinguish absent R2 verdict policy (521c4563b)

### Changed
- Cover negative import-break proof paths (4a16139e1)
- Cover assay contention and R3 canary proof (b59228e8c)
- Fix R3 PSI import-break attribution (af5567bca)
- Merge assay parallel release gate: no host-busy refusal from peer gates, B105 checks kept (luna-reviewed; backlog id renumbered B171->B172 against the run-gate leak entry) (eb09b59da)

### Documentation
- docs(assay): clarify import-break marker is diagnostic only (20e9702e2)
- docs(assay): plan descendant leak evidence retention (6650bd3f5)
- docs(assay): use an absolute path for parallel gate example (bb32847b5)

### Testing
- test(assay): cover resource-limited canary control (115ce0d9d)
- test(assay): preserve pilot state in the Docker fake (738e1258a)
- test(assay): preserve pre-existing pilot state records (f4870fba1)
- test(assay): make B110 fake progress publication stable (e8f6217b0)
- test(assay): resolve lane observer from passthrough source (c5ef541b9)
- test(assay): scope focused lane to available observer data (03aaa2b50)
- test(assay): expect baseline docs failure (0ff47e490)
- test(assay): isolate baseline gate regression clone (0db339947)
- test(assay): cover absent native R2 policy (f3cb5ad22)

<!-- cmru: pending release notes begin -->
### Fixed
- fix(assay): allow concurrent gates through admission independent of Docker-name snapshots; attribute direct resource-limit events to the measured cgroup
- fix(assay): make the R3 verifier derive incomplete transformed canary runs as INCONCLUSIVE, matching the producer
- fix(assay): keep completed R0/R1/R3 PASS results final despite direct
  resource-limit events or unavailable direct-counter samples; these
  observations can make only a failed result incomplete
- fix(assay): keep PSI and CPU-throttling sample availability out of
  R0/R1/R3 failure classification
- fix(assay): require an ordinary nonzero process exit for an import-break
  canary catch; signal deaths and report-derived `COMMAND_FAILED` results with
  exit status zero remain inconclusive
- fix(assay): remove resource-window observations from verdict tails, details
  and canary descriptions; compare SQL witness stderr exactly without a
  telemetry exception

### Campaign analysis
- fix(assay): keep campaign analysis incomplete and non-qualifying when a
  native R2 lane's verified verdict has no `judgment.r2`, because it cannot
  establish a native inventory or prove an ingested producer. Tests:
  `analysis/tests/test_analysis_campaign.py::test_failed_baseline_verdict_does_not_establish_native_r2_inventory`;
  `analysis/tests/test_analysis_campaign_residual.py::test_a_non_native_mutation_lane_is_reported_not_supported`.
<!-- cmru: pending release notes end -->

## [10.0.0] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=8429862e154b1aeb89248a90a816c1e494298c1b -->

### Added
- feat(assay): self-qualification-provisional lane (R0, R1 whole-source, R3 canary; R2 postponed with an operator-decision-keyed marker) (e08fbcd29)
- feat(assay,ciu,cmru,cgroup-profiler,nyxloom,run-gate): complete integrated release wave (1fa737782)
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat(assay): make plan JSON output explicit (d29d5d850)
- feat(assay)!: ship verdict v16 and process boundaries (4104a79c1)
- feat: add contract-2 resource event attribution (90dc9078d)
- feat(rg55): adopt observer contract 2 and local events (2b1bd7f39)
- feat(rg-89): observe native mutation resource limits (219997c93)

### Fixed
- fix(assay): forward CMRU release binding to gate container (74f98777e)
- fix(assay): bind provisional waiver to release transaction (beb4128fd)
- fix(assay): close provisional release review findings (8ce3a2e9b)
- fix(assay): keep the TYPE_CHECKING exclusion fixture lines stable (helper moved to the end of liveness.py) (4ab0bb0b1)
- fix(assay): provisional lane leaves the coverage-archive export hook unarmed so the R3 canary's control run is not refused (ccbf5af0e)
- fix(assay): SQL witness carries process-tree evidence (v16) with the measured cleanup time normalized (a6f579f12)
- fix(assay): SQL qualification runner gets the read-only cgroup observer (v16 native R2 refuses without observation) (ba5d5fe22)
- fix(assay): SQL qualification runner joins the host Docker group verified by the launcher (devcontainer socket group differs from the host socket's) (980eb75d9)
- fix(assay): repair the registered tester-unified R0 lane: process-tree latch isolation and subreaper restore, plan --json callers, stale gate-driver harnesses, broken-baseline None-plan crash, unused imports, rg-free container wrapper, real-selector analysis test (490a48899)
- fix(assay): accept the .claude/worktrees checkout location in the registered gate drivers (bdc241541)
- fix(assay): repair main's red assay tests: v16 fixture evidence, empty-shard verdict fixture, frozen schema digest, state-dir missing refusal, iobench lane config; fix doc anchors; document schema v2 of analyze campaign (154983976)
- fix(assay): preserve memory max as telemetry (87eb333f7)
- fix: bind release gates to exact tool candidates (cd673fecd)
- fix: close release-wave followup findings (08632f747)
- fix: close release-wave review findings (49e4be092)
- fix: bound Assay refusals and harden observer setup (ad173675f)
- fix(assay): validate pilot process tree evidence (099ee7962)
- fix(assay): bound analysis campaign artifacts (2feb6cc21)
- fix(assay): bind analysis pilot state to source revision (f34575e3d)
- fix(assay): admit reviewed Hypothesis cold-witness hooks (aec06c3e6)
- fix(assay): forward observer to analysis R2 tests (13aacc3c7)
- fix: retain frozen witness receipt compatibility (6d40f426b)
- fix(assay): attribute resource events by cgroup scope (8c874ce87)
- fix(assay): bound context scans and cold witness checks (2372bd34d)
- fix(assay): preserve deadline-free mutation preflights (8dcc4ff14)
- fix(assay): bound SQL context deadline scans (0dec47f7e)
- fix(assay): bound SQL context and Docker cap updates (d752368f8)
- fix(assay): bound resource observer preflight (df270a15d)
- fix(assay): correct B105 Docker group inspection (d4ea3ab35)
- fix(assay): harden SQL schema and role analysis (832c9a690)
- fix(assay): close SQL and warning edge cases (778057227)
- fix(assay): close SQL mutation safety gaps (2980858be)
- fix(assay): count complete R0 refusal detail (e437eaba7)
- fix(assay): parse quoted SQL ALTER identifiers (5220acf26)
- fix(assay): guard SQL type context and retain R0 detail (f22b93386)
- fix(assay): complete B146 diagnostics and warnings (853da74ff)
- fix(assay): cover git pump EOF and test placement (e7dc4629c)
- fix(assay): complete SQL mutation safety context (d6b3a48eb)
- fix(assay): resolve SQL mutation context safely (e7674e1e2)
- fix(assay): harden SQL mutation qualification (ea2b79061)
- fix(rg89): align leaf-counter oracle and close RG-45 index (7f2340729)
- fix(assay): use valid coreutils timeout durations for R2 gates (1587b05c2)
- fix(assay): keep nested gate namespaces private (80254340b)
- fix(rg89): qualify nested R2 observer and bound JSON parsing (b7a32f149)
- fix(run-gate): support observer-backed command lanes (c9d488fc1)

### Changed
- debian-install-v2: assay jobs = 1 and a live-consumer config guard test (INT-01 I4) (7f41ea242)
- Merge main into CGProfile release candidate (f4933a2d5)
- backlog: file B156 (acceptance contract as assay consumer doc), note B005 span half (filed from dstdns W21) (b92efaea3)
- merge Assay analysis pilot and Run-Gate verdict fix (4d2495194)
- Merge branch 'assay-b108-phase1-closeout-20261013' into assay-pilot-tree-evidence-20261013 (8b0060337)
- wip: checkpoint integrated release candidate (91a4ab26a)
- chore: integrate contract-2 release wave (336336d81)
- assay: preserve completed pilot summary shape (572aa1c7a)
- assay: tighten incomplete pilot diagnostic oracles (2e5eb11d0)
- assay: report diagnostics for every incomplete pilot (ad4c14abe)
- assay: retain incomplete pilot claim diagnostics (00539db42)
- Merge branch 'assay-b132-b134-review-fixes' into cgprofile-cp20-contract2-20261012 (97e203c00)
- test assay resource preflight deadline deterministically (8b28c5352)
- fix assay SQL and deadline gate regressions (1217b931d)
- fix assay review findings and SQL deadline paths (1d9a3a804)
- merge main into assay B132-B134 review fixes (36e5abfb3)
- Merge branch 'main' into rg89-p1-r2-20261009 (1ba536805)
- Merge branch 'main' into rg89-p1-r2-20261009 (2631d8981)
- merge: reconcile RG-89 with current main (a4d68181b)
- Record RG-55 integration probe evidence (40d284ce0)
- Merge main into RG-89 integration branch (a9b2ff7c6)
- Forward resource observer into Assay analysis lane (5c43550b1)
- Preserve specific cgroup slice refusal diagnostics (dc1ffcd59)
- Avoid cgroup probe ID fixture variable collision (456540b53)
- Report bounded diagnostics for malformed cgroup probe IDs (fe3ab85d9)
- Assay: accept observer in qualified lane policy (1266057b3)
- Assay: repair observer qualification fixtures (9a89b5685)
- assay: keep probe diagnostic off slice output (c94388ab2)
- assay: query host slice over unprivileged system bus (8655daf71)
- merge: RG-89 observer reconciled with current main (8ff8af93f)
- Merge main into rg89-resource-observer (3cd1b1444)

### Documentation
- docs(assay): cite the final-tree provisional lane run (660123784)
- docs(assay): CHANGES and B170 describe what the provisional lane runs and its measured verdicts (4aca915ac)
- docs(assay): land B108 truncated-list continuation oracles and docs; record 10.0.0 breaking list and the R2 waiver (B169) (e0d9b6f62)
- docs(assay): align B167 with CIU v8 gate lifecycle (68dd3c6ef)
- docs: track release notes and adoption blockers (3af2bc238)
- docs(assay): save system review report (0c4b17e77)
- docs(assay): clarify cgroup event attribution (9a951ed96)
- docs(assay): record B132 gate follow-up (f5baaa91d)
- docs(assay): record pilot admission refusals (8a2afc3ce)
- docs(assay): scope SQL hazard assertions precisely (b403b2ba6)

### Testing
- test(assay): wait for the background log follower's trace instead of racing the launcher exit (fb88461ca)
- test(assay): close the whole-source R1 gap (886 lines / 711 branches) with five closure test files; remove unreachable branches; fix the cold-witness R2 baseline post-reason TypeError; run the provisional lane in the assay release step (a6341d76b)
- test(assay): provisional lane shape, registration and postponement-marker window tests (29357ec40)
- test(assay): sleeping-mutant start marker and recorded leader status; validate cleanup_seconds before zeroing; CHANGES + B170 for the lanes not run in the 10.0.0 gate (ce9336e3a)
- test(assay): close the analysis lane's R1 line and branch coverage gaps (24 tests) (47675d694)
- test(assay): normalize accepted budget-exceeded leader status before the full artifact comparison (7775cc385)
- test(assay): launch_env supplies the host docker gid; budget-exceeded process-tree status accepts the verifier's allowed set (f7b9bb1f6)
- test(assay): make gate-container-only failures deterministic: valid hung state record in the rejudge test (was vacuous without witness hooks), generous lane budget in the budget-outlives test, launcher stderr in cancellation test failures (45378a98c)
- test(assay): cover socket-vs-directory group mismatch in the observer gid guard; iobench lane enforces branch coverage (f372310c2)
- test(assay): align cold-witness hook expectations (6c46f59ef)
- test: keep analysis refusal fixture valid under v16 (bee8c81b8)
- test(assay): repair gate failure oracles (6fc0e86f2)
- test(assay): call resource observation preflight API (139b9f9f3)
- test(assay): avoid nested shallow plan snapshots (a96dff786)
- test(assay): keep local-role SQL witness in session (5d64e59c5)
- test(assay): exercise revoked-schema hazard in source session (90f2e3abd)
- test(assay): expect R0 failure detail in standalone claim (a8a18d0e4)
- test(assay): make SQL hazard probes construct specific (3743a6c3e)
- test(assay): clean read-only gate fixtures (efaf11294)
- test(assay): pin resource observer lane opt-in (7dc6ebeec)

<!-- cmru: pending release notes begin -->
### Breaking Changes
- Verdict schema v16 is a hard cut from v15. `assay verify` rejects v15 and
  older verdicts, and v12-v15 reuse state starts cold under the new judge
  identity. Upgrade to Assay 10.0.0 and follow the
  [v15-to-v16 migration notes](docs/CONSUMERS.md#migration-notes-v15-to-v16).
- Native R2 requires `judge.mutation.jobs = 1` (and `--pilot-jobs 1` /
  `--project-jobs 1` for bounded pilots): candidate runs share the lane's cgroup
  event counters. Change native R2 lane configs in the same consumer commit that
  repins Assay.
- Executed native R2 state records require `process_tree_evidence`; the B110 and
  B131 pilot checkers refuse records without it.
- `assay plan` prints a human summary by default; the machine-readable plan is
  `assay plan --json` (B166). Scripts that parse its stdout must add `--json`.
- The `assay analyze campaign` report is schema version 2 (was 1): `schema_version`
  is const 2, `qualifying` is a boolean (always false for pilots and sharded
  analyses) rather than const true, `complete_blockers` gains `shard_not_merged`,
  and pilot analysis adds `plan_json`/`selection_file` evidence. Parsers pinned to
  version 1 or to `qualifying == true` must be updated.
- A coverage lane that pairs coverage with pytest fail-fast now warns
  (`lane_validation_warnings`); the test extras pin `pytest-cov==7.1.0` and
  `hypothesis==6.169.0` for the reviewed cold-witness hook implementations.
- Native R2 reports `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` when the
  complete cgroup counter hierarchy is unavailable before any candidate starts;
  Run-Gate must be a release that maps it to an infrastructure error.

### Release notes
- 10.0.0 is a provisional release for mutation purposes: the R2 mutation campaign
  was waived by operator decision on 2026-10-27 and extended by the operator on
  2026-10-31 through the 10.1.0 release (see B169).
  No R2 pass is claimed. Every other gate (R0, R1 line and branch coverage, the
  analysis lane, the independent self-hosting witness and the distribution build)
  ran.
- Added the `self-qualification-provisional` Run-Gate lane (and the assay release
  step, `cmru.toml` `run-tests`): the full qualification minus R2. It runs R0,
  R1 over all of `src/assay` (whole-target 100% line and branch) and the R3
  canary, and records `.assay/mutation-postponed-assay.json` (tracking id B169,
  operator decision 2026-10-27, extended by operator on 2026-10-31, valid only
  for a prepared release version in `[10.0.0, 10.2.0)`, result `provisional`,
  never an R2 pass). The marker check
  reads the first dated release heading after `Unreleased`, requires it to
  match CMRU's protected release-transaction version, and requires a visible
  stable `assay-vX.Y.Z` tag below 10.2.0; it refuses when no stable tag can be
  listed. Its `cmru_release_gate_version_bound` boolean records whether the
  protected transaction version was received and matched.
  CMRU runs this lane after the self-hosted gate and before tagging, so the
  prepared version check also refuses the 10.2.0 release before its tag exists.
  The 210-minute lane requires the gate coordinator to keep other registered
  gates serial across projects; Run-Gate's Assay resource lock covers only
  Assay lanes. The full `self-qualification` lane is unchanged and clears the
  marker. Run at `fb88461ca` it passed R0, R1 (all of
  `src/assay`, 100% line and branch, no exclusions beyond the reviewed
  TYPE_CHECKING ones) and the R3 canary. Closing the pre-existing 886-line /
  711-branch R1 gap took five closure test files and the removal of unreachable
  branches (B170).

### Added
- Native R2 records process-tree evidence for executed candidates and
  distinguishes candidate-local resource failures from events at enforcing
  ancestors. When needed, an ephemeral Run-Gate lane can obtain contract-2
  observations from cgprofile.

### Fixed
- Treat `memory.events:max` as resource telemetry rather than candidate
  failure evidence; only failed-fork or OOM-related counters invalidate an R2
  result. Successful reclaim at `memory.max` no longer marks a mutant crashed.
- Redact passed-through secrets from subprocess output before clipping verdict
  tails, including secrets that cross the tail boundary.
- Emit schema-valid non-qualifying campaign summaries for sharded analyses.
- A dirty tree or moved HEAD detected after the cold-witness R2 baseline is now a
  typed `NO_MEASUREMENT` refusal carrying that reason (it raised a bare
  `TypeError` by raising a `ReasonCode`).
- Name the post-baseline refusal reason (`DIRTY_TREE` or `HEAD_CHANGED`) in its
  own diagnostic instead of calling both cases Git-visible state.
- Refuse unknown SQL schema-event kinds instead of processing them as transaction
  events.
- Validate the provisional R2 waiver against the prepared release heading and
  fail closed when the first heading is malformed, disagrees with CMRU's
  transaction version, or stable assay release tags are missing or unreadable.
  The outer wrapper clears a stale marker before its dirty-tree and host
  admission refusals. A Run-Gate admission refusal before wrapper startup can
  leave the prior marker, which only counts alongside a successful same-source
  Run-Gate result.
- Removed unreachable defensive branches in the cold-witness pytest-option
  scan, the SQL `IN` widening and event scan, and pilot-state handling, so the
  whole-source R1 floor can be met without exclusions.
- Treat a complete `0/1` shard as whole-plan qualification because it contains
  the full deterministic candidate inventory.
- Prove that a truncated `analyze campaign` list can be continued to its last
  record: `adverse.<bucket>.next_offset` is the `--offset` for
  `--outcome <bucket>` in `candidate_details` (B108).
<!-- cmru: pending release notes end -->

## [9.0.0] - 2026-10-10
<!-- cmru: generated -->
<!-- cmru: source-end=dcbc73d31c11fdb30ac61e0f15294c2c1dd14584 -->

### BREAKING CHANGE
- verdict schema v15 is a hard cut from v14. `assay verify` rejects v14 and
  older verdicts; v12–v14 verdicts are cold starts for `--reuse-from`, and
  mutation state with an older judge identity is re-executed. Consumers must
  repin Assay before relying on v15 verdict fields.

### Added
- feat(assay): integrate B114, B118 pilot, and B131 (f01944ebf)
- feat(assay): attest B110 bounded pilot evidence (012293e04)
- feat(assay): add bounded analysis R2 pilot (63801dc27)
- feat(assay): declare analysis R2 lane for B131 (bfa33c79c)
- feat(assay): add B110 pilot and screen gates (f0814096c)
- feat(assay): add bounded B110 pilot selection (7b7143d68)

### Fixed
- fix(assay): validate pilot resume segments correctly (4b620ee7a)
- fix(assay): harden bounded R2 pilot evidence (80b11d3fd)
- fix(assay): recheck pilot artifacts before success (1ee2a4ed6)
- fix(assay): bind pilot evidence to R2 collection and cost (2e7f04c9a)
- fix(assay): harden B131 pilot completion evidence (cfbe9d874)
- fix(assay): verify pilot markers and complete screen inventory (982c67813)
- fix(assay): restore B105 inventory gate after B114 (1fb63396e)
- fix(assay): close B114 deadline and inventory gaps (8b3bffe0c)
- fix(assay): anchor B105 fixture worktree at repo root (1dd54c91f)
- fix(assay): close B114 probe and replay gaps (976b5c410)
- fix: harden B114 xdist and host unit proof (e97156e32)
- fix: close B114 config and cgroup review findings (ea9de716e)
- fix(assay): close B105 and cold witness gaps (0720efc56)
- fix(assay): harden B105 admission and cleanup (a50d1e1b6)
- fix(assay): guard opt-in JavaScript qualification runtime (5fb7c2822)
- fix(assay): make JavaScript canary lint-safe (6a9c3d1b7)
- fix(assay): support CommonJS uncovered-line canaries (b8a17389a)
- fix(assay): complete v15 SQL witness fixture (869b49248)
- fix(assay): synchronize receipt descriptor ownership (b3e706adc)
- fix(assay): close receipt setup failures safely (b0d97239c)
- fix(assay): classify receipt reader startup failures (4ec3b35ea)
- fix(assay): harden receipt capture cleanup (c43c97764)
- fix(assay): isolate receipt drain descriptors (dee6f9a3d)
- fix(assay): secure cold-witness receipt boundary (6c89ea61a)
- fix(assay): leave interrupted candidates unclassified (c08afa4be)
- fix(assay): qualify v15 cold witness and cgroup preflight (e1e6b5d6c)
- fix(assay): require proof for cold-policy full kills (4fe8c25a9)
- fix(assay): pin liveness hooks and bound B105 inputs (52d601632)
- fix(assay): close B114 hook and B105 input review gaps (70bf4493e)
- fix(assay): harden B114 cold witness and B105 retries (e3a33c5eb)
- fix(assay): close B114 cold-witness proof gaps (14c2a5f4d)
- fix(assay): harden B114 cold-witness proof (6ccf0297c)

### Changed
- merge: Assay B087 into B131 integration (1b5f61a91)
- merge: current Assay main into B131 (896087018)
- merge: latest Assay main into B131 (5291fb584)
- Repair B114 acceptance test fixtures (cb26ee27a)
- B087: close out dstdns canary evidence (47fbaac66)
- Fix Assay cold-witness and cgroup admission (03f3c592c)
- assay: register JavaScript R3 canaries (64ff969fc)
- assay: close B114 cold witness review findings (50060dc57)
- assay: implement B114 cold-witness campaign (82cee58ce)

### Documentation
- docs(assay): clarify B117 prerequisite evidence (dcca9e912)
- docs(assay): reconcile B110 pilot and gate status (551924752)
- docs(assay): record integrated B114 B118 B131 acceptance (595b4069b)
- docs(assay): record B131 review disposition (e568fbaf4)
- docs(assay): add B131 pilot report (d4d2cb285)
- docs(assay): record B087 provisional integration (8bee38a08)
- docs(assay): reconcile B131 dependency plan (c592ab6bc)
- docs(assay): record B131 latest-main reconciliation (61514d3b1)
- docs(assay): record B114 integration review acceptance (970acb1c6)
- docs(assay): record B114 integration gate repair (30fd138b9)
- docs(assay): record B118 P7a implementation commit (e3c3f4c82)
- docs(assay): record B114 focused test result (e32e57594)
- docs(assay): record B114 review closeout (2aec1becf)
- docs(assay): record final B087 review (ad17ab38a)
- docs(assay): record B087 rebase on v15 main (8ba0f14cd)
- docs(assay): record B087 real JavaScript qualification (3769d6484)
- docs(assay): record B114 cap review (af46e6fde)
- docs(assay): record B114 oracle review (65a912f3e)
- docs(assay): record final B114 review (fadf35ecf)
- docs(assay): record B114 follow-up lint checks (4beb41c27)
- docs(assay): record cockpit cgroup diagnostic (c7096fb8d)
- docs(assay): record final B114 review (5d1ff0583)
- docs(assay): record B114 verification checkpoint (941fa055f)
- docs(assay): reconcile B110 prerequisites against Wave A (c6c1567d3)
- docs(assay): reconcile B114 for verdict v15 (549f9a283)

### Testing
- test(assay): verify final analysis pilot source check (dcbc73d3)
- test(assay): synchronize fake pilot log completion (e413254c)
- test(assay): scope schema note check to current release (14365c139)
- test(assay): accept versioned schema migration notes (4dbe27605)
- test(assay): fix B131 pilot launcher oracle tuple (b8713d567)
- test(assay): pin deferred B110 ledger refusal (8c4b9c84a)
- test(assay): reject non-array mutation buckets (6133f78d6)
- test(assay): protect every mutation outcome bucket (046f4831c)
- test(assay): refresh B105 exclusion inventory (26f79288b)
- test(assay): allow candidate oracle to submit fixture sites (18476448f)
- test(assay): target candidate receipt startup failure (466a94eeb)
- test(assay): inject receipt failure in inline candidate (e2f5109f3)
- test(assay): contain receipt reader cleanup (d324754c8)
- test(assay): contain late-reader oracle cleanup (8fe585ec3)
- test(assay): prove late reader cannot access reused fd (9ffec7644)
- test(assay): prevent timeout oracle natural-exit false pass (1b2a82e71)
- test(assay): bound timeout oracle cleanup safely (66cbe5f2d)
- test(assay): exercise real auto-budget timeout cleanup (a3d38ddae)
- test(assay): make timeout cleanup oracle deterministic (de3939a3a)
- test(assay): widen auto-timeout child cleanup observation (936283f08)
- test(assay): fail on stale verdict schema fixture (f2ad0ac63)
- test(assay): follow current verdict schema in analysis oracle (6ddbd213e)
- test(assay): fixture cgroup observation refusal (40f93c0d9)
- test(assay): close B114 review oracle gaps (6fe264626)
- test(assay): align B114 gate fixtures with v15 (37470c55f)
- test(assay): stabilize receipt fd reuse regression (6078d159b)
- test(assay): close B114 proof gaps (d3d3e458f)

## [8.0.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=e464cebcfc17c1929354f3ebc6bf9e3e355576a8 -->
<!-- Hand-folded from [Unreleased] before release; source-end advanced with it so cmru (REL-02) keeps this section verbatim. -->

### BREAKING CHANGE
- Verdict schema v14 is a hard cut from v13: `assay verify` rejects v13 and
  earlier verdicts on the schema version alone, and a v12/v13 mutation state
  is a cold start under v14. Consumers repin their gate to 8.0.0 (wheel or
  `.pyz`) and re-run in one commit; see `docs/CONSUMERS.md`, "Migration notes
  (v13 to v14)". v14 records the effective `env_passthrough` allowlist and
  per-name SHA-256 fingerprints of passthrough values (B140-B142).

### Added
- feat(assay): explicit project-level `[defaults].env_passthrough`, ordered
  union with lane lists, and exact-file `source_roots`; verdict schema v14
  records the effective allowlist (B140, B141)
- fix(assay): redact every effective passthrough value in verdict JSON and
  mask exact echoes before tail truncation in command tails, crash-resume
  records, failed probe diagnostics and Go helper refusals; record each
  present value's per-name SHA-256 fingerprint for cross-verdict comparison
  and mutation resume identity (B142)
- feat(assay): `assay plan` names its lane and reports why ingested R2
  candidate enumeration is unsupported; first-run budget sizing for Stryker
  is documented without inventing an estimate (B137)
- feat(assay): `assay analyze plan-estimate`; `assay plan` JSON `commit`/`tree`
  and a stderr hint; `candidate` progress `cpu_seconds`/`peak_rss_bytes`/
  `phase_seconds`/`startup_seconds` and state `resources` (with the
  `<events>.resources.json` sidecar); baseline `test` `setup_s`/`teardown_s`.
  All additive; no schema version changes (B111)
- feat(assay): `assay analyze campaign <lane>` (B108 phase 1), a read-only,
  deterministic campaign closeout: `--file`, `--expected-commit`, `--progress`,
  `--verdict`, `--command-exit`, `--state-dir`, `--request-base`, `--project`,
  `--project-jobs`, `--coverage`, `--log`, `--outcome`, `--path-prefix`,
  `--offset`, `--limit`, `--format`. Its JSON (schema
  `analysis-campaign.schema.json`) carries `errors[].source`,
  `complete_blockers`, `reclassified`, `state`, `adverse`, `unresolved`,
  `projection` and `campaign.selected_total`; exit 0/1/2/3 (3 is `incomplete`,
  unlike `analyze report`, where 3 is `running`). Additive judge surfaces it
  needs: the `candidates` progress key `judge_sha256`; the `assay plan` row keys
  `source_sha256` and `mutated_file_sha256`; the public `cli.plan_jobs` and
  `mutation.candidate_identity_fields`; and the public aliases replacing the
  private judge names the analysis package used to reach. No existing verdict,
  progress or plan key changes meaning; no schema version changes

### Fixed
- fix(assay): the `assay run` summary now adds an `R0: FAIL (first failing
  test: NAME)` line when the retained R0 output names a failing test (pytest,
  `go test` text/JSON, vitest, jest) and the headline is not PASS, so a failing
  suite that also dirtied the tree is not summarised as a bare
  `NO_MEASUREMENT`; the headline pair is unchanged and output with no
  recognised failure adds nothing (B146)
- fix(assay): prevent cgroup process-limit or OOM events from becoming native
  R2 kills or survivors; sample candidate and visible-ancestor event counters,
  bind them to the executing worker's cgroup, capabilities, and selected mount,
  reject affected resume records, and advance the judge identity to `/7`,
  cold-starting the earlier `/4`, `/5`, and `/6` B145 evidence (B145)
- fix(assay): disable automatic Git maintenance and detached maintenance for
  every Assay Git child, independent of image, system, or consumer config
  (B147)
- fix(assay): release-gate blockers found by the registered self-hosted gate:
  `src/assay/failure_summary.py` joins the self-qualification and preflight R1
  targets so the B105 report check matches the tracked sources, the shipped
  tests are pyflakes-clean again, and the CONSUMERS schema-cut test reads the
  topmost CHANGES section instead of requiring an `[Unreleased]` heading

### Changed
- refactor(assay): repeated judge rules now live once: `assay.records` (the
  frozen/keyword-only record decorators), `assay.guards` (strict-int, finite,
  positive, at-least, sha256-hex and aware-datetime predicates), producer-side
  claim/policy helpers in `verdict`, and same-side helpers in git, isolation,
  liveness_resources, runner, mutation, cli, evaluate and coverage; the raw
  verifier `assay.verify` keeps its own independent copies (A-182). Messages,
  exception types and reason codes are unchanged, and `assay.verdict.__all__`
  gains only `claim_for` and `claim_carries` (the runner uses both); mutation
  candidates in `src/assay` fall from 3733 to 3367. Assay-internal: no
  consumer-facing change (B129)
- chore(assay): assay's own two B105 self-qualification lanes now use the
  shallow snapshot (`snapshot_history = "shallow"`, the A-451 default) instead of
  full history, since no collected judge test reads history; a new test proves a
  shallow snapshot has no `HEAD~1`. Assay-internal: no consumer-facing change
  (B128)
- feat(assay): the registered gate has an explicit shared-host opt-in,
  `ASSAY_GATE_ALLOW_SHARED_HOST=1` (and `qualify_sql.py --allow-shared-host`),
  that runs alongside other projects' `run-gate-*` containers and prints
  `ASSAY_GATE_SHARED_HOST=<names>`. Two scopes: the gate
  (`ASSAY_GATE_ALLOW_SHARED_HOST=1`) still refuses any other `run-gate-assay-*`
  container, and the harness (`--allow-shared-host`) still refuses only another
  `run-gate-assay-sql-*` container; the default stays the exit-3 `host busy`
  refusal (CD50). Assay-internal: no consumer-facing change
- refactor(assay): judge tests (`tests/`) and tooling tests (`gate/tests/`, for
  the gate script, checker, wheel and zipapp, packaging and lane-config drift)
  are separate trees; `tester-unified` runs both, the B105 lanes collect
  `tests/` only without `--override-ini`, and the full `self-qualification`
  lane requires a same-commit `tester-unified` receipt
  (`assay/.assay/registered-gate/tester-unified.json`, written by the gate
  script after a green run); the gate exits 3 with
  `ASSAY_GATE_INCONCLUSIVE=host busy` when another `run-gate-*` container is
  running. Assay-internal: no consumer-facing change (B123, A-476)
- chore(assay): the registered gate retires the Topos and CMRU qualification
  harnesses and the historical schema phases; one refusal test per schema
  remains (A-475/A-477, B124/B125). Nothing in the product changes.
- refactor(assay): move `assay analyze` into a second top-level package,
  `assay_analysis`, shipped in the same wheel and zipapp; `assay analyze`
  behaviour, exit codes and schema paths are unchanged (a usage error for
  unrecognized arguments now prints the `assay analyze` usage line and prefix),
  the undocumented `import assay.analysis` is removed, an editable install
  made before this change must be re-run so `assay analyze` finds the new
  package, the package has its own R0+R1 lane, and the B105 report checker
  now names its scope (`src/assay` only; analysis out of scope by A-478)
  (B127)

### Fixed
- fix(assay): `plan-estimate` binds its baseline to both the plan's lane and
  commit, validates lane identity on every progress run header, and returns
  the lane in its JSON result (B136)
- fix(assay): liveness test leak; CONSUMERS 'upper bound' claim (the plan
  estimate is declaration-derived, not an upper bound); the B105 report checker
  refuses a partial, sharded or foreign R2 campaign against the plan (B111)
- fix(assay): require time-aligned resource evidence and a CPU-quiet window
  before classifying an R2 candidate as hung (B107/RW-57)
- fix(assay): restart the hung CPU window when an exiting descendant lowers
  the live process-tree CPU total, and reject cached hung traces that cannot
  prove their idle span or contain malformed counters (B107 final review)
- fix(assay): single-operator mutants of the Go, JavaScript, SQL and go.mod
  scanners, and of the git tree parser, now fail fast instead of spinning until
  the per-candidate budget; the `git.py` pipe-drain loop's exit test
  no longer offers a mutant that blocks forever (B113/A-466)

### Testing
- test(assay): characterization tests pin the accept/refuse verdict and exact
  message of every judge rule that B129 consolidated, a dataclass-contract test
  (resolved decorator objects plus a committed fixture), boundary-value tests
  for the shared guard predicates, and `tests/core/test_trust_boundary.py`,
  which keeps `assay.verify` free of `assay.guards`/`assay.records` and of the
  producer-only verdict helpers (B129)
- test(assay): G1–G5 snapshot invariant guards (B111)
- test(assay): deterministic mutant-guard tests, one per component, under a
  line-event budget (B113)


## [7.2.0] - 2026-09-30
<!-- cmru: generated -->
<!-- cmru: source-end=5248b345d018d3917cde6c25b88a06149f705eec -->

### Added
- feat(assay): committed SQL witness (24 rows) and the three witness tests (B126, A-480) (ae5e97f8)
- feat(assay): campaign evidence modes, state reconciliation, rows, ETA, projection (B108 steps 3b-3f, code) (70ab9239)
- feat(assay): CD50 shared-host opt-in for the gate and the SQL harness (98195e04)
- feat(assay): campaign exit mapping and evidence_error documents (B108 step 3a) (c71bd31b)
- feat(assay): port campaign analysis draft (B108 phase 1) (e251f6ef)
- feat(assay): public plan_jobs, candidate identity fields and judge in the candidates event (B108 phase 1 J1-J5) (814494ac)
- feat(assay): B105 checker refuses partial or foreign R2 campaigns via --plan-json; driver plans first (W8-C, B111) (42405437)
- feat(assay): assay analyze plan-estimate and assay plan commit/tree/hint (W8-P+H, B111) (0484018c)
- feat(assay): per-candidate resource, phase and startup evidence (W8-R, B111) (73003664)
- feat(assay): self-contained SQL qualification on a digest-pinned PostgreSQL 18.6 (B126, A-480) (a0cca9db)
- feat(assay): forward baseline setup_s/teardown_s on test progress events, O9 (W8-S, B111) (9675b112)
- feat(assay): B105 self-qualification lanes use snapshot_history=shallow (B128 W7, commit SHALLOW) (a3a6d733)
- feat(assay): require_advance loop guards, git drain exit test without mutation sites (B113, A-466) (f13bf1d0)
- feat(assay): B105 scope check, analysis gate lane and package tests (B127, W2 steps 7-9, T3, T8-T10) (4f2fd892)
- feat(assay): move assay analyze into the assay_analysis package (B127, W2 steps 1-6, T1-T7) (1cd16baf)
- feat(assay): retire cross-project harnesses and historical schema phases from the gate (B124, B125, A-475, A-477) (bb696f53)
- feat(assay): retain B105 snapshot coverage arcs (8ed5c2b6)
- feat(assay): add full-source self-qualification gate (B105) (97031375)

### Fixed
- fix(assay): unknown judge cannot vouch for a resume claim (W9 V-1) (883a74de)
- fix(assay): W9R-1/W9R-2 — complete needs an event per pending candidate and a backed resume claim (e7127416)
- fix(assay): W5 review fixes W5C-1..W5C-6 (docker ps inconclusive, pins at run time, rm failure loud, lost docker env, CD50 scope docs) (e1cd59cf)
- fix(assay): --command-exit without --verdict is an evidence error (CD55 Q12, B108) (db6cecad)
- fix(assay): K18/K20 catch restrict_violation (CD53), re-pin probes digest (b45b8ae1)
- fix(assay): campaign error source names the refused input (CD51 Q1, B108 step 3a) (94e1f616)
- fix(assay): CD41 commit/tree check also runs when only expected_tree is given (B111, W8R-4) (1359762c)
- fix(assay): plan-estimate refuses a projection that overflows to infinity (B111, W8R-3) (3df040e7)
- fix(assay): a failing docker ps is inconclusive, exit 3, receipt untouched (B123, W4R-2) (353f8431)
- fix(assay): the tester container proves it judged the host-captured commit (B123, W4R-8) (210b45dd)
- fix(assay): a non-zero exit after launch removes the tester-unified receipt (B123, W4R-1) (3d51d412)
- fix(assay): re-pin liveness.py TYPE_CHECKING exclusion after B107 (55611561)
- fix(assay): add B107's liveness_resources.py to the B105 whole-source targets (ef9bb3bb)
- fix(assay): close B107 final review evidence gaps (76325aa5)
- fix(assay): require CPU-quiet post-finish grace (RW-57) (3c63ca34)
- fix(assay): make hung classification pressure-aware (B107) (193b8dd0)
- fix(assay): bound unfinished B105 qualification gate (b152ea3a)
- fix(assay): bind B105 evidence to exact runs (67ac2872)
- fix(assay): unify R2 classification and close B105 coverage gaps (62b41112)
- fix(assay): preflight B105 before full qualification (61bc5f43)
- fix(assay): qualify the isolated source snapshot (afd8c5bf)
- fix(assay): use tester interpreter for B105 lane (9f1d78bb)

### Changed
- merge: Wave A W9 campaign analysis (B108 phase 1, assay analyze campaign) into landing (2ab0e737)
- merge: Wave A W10 DRY consolidation (B129; records/guards; 3733→3367 candidates) into landing (82ae03d2)
- refactor(assay): W10 step 5 — same-side cluster helpers E1-E3, E5-E10 (B129 I4) (44755782)
- refactor(assay): W10 step 4 — policy-iff-attempted and claim lookup helpers (B129 I3) (7e715276)
- refactor(assay): W10 step 3 part 3 — verdict and verify private twins (B129 I2) (8e23eddc)
- merge: Wave A W5 self-contained SQL qualification + CD50 shared-host opt-in into landing (2b12781f)
- refactor(assay): W10 step 3 part 2 — config, mutation, runner, isolation, liveness, liveness_resources, adjudication (B129 I2) (8f48a2f9)
- refactor(assay): W10 step 3 part 1 — guards.py, test_guards.py, first eight producer files (B129 I2) (6f70871e)
- refactor(assay): W10 CD57 — rename local record loop variables to record_entry (pyflakes clean) (6de38226)
- refactor(assay): W10 step 2 — @record/@positional_record replace 81 dataclass decorators (B129 I1) (c6809420)
- merge: W9 judge seams J1-J5 (814494ac) as W10 base (CD52) (e32b09d6)
- merge: Wave A W8 measurement hygiene + plan-estimate (P0, B111) into landing (5a695516)
- Merge assay-b110-landing (W6 and latest decisions) into wave-a-w7-shallow (08d059ad)
- Merge assay-b110-landing (W6 and latest decisions) into wave-a-w5-sql (c8e6b783)
- Merge W6 (B113): P2 loop guards (75ceb9e9)
- Merge W2 (B127): assay analyze as its own package in the same distribution (42dd7285)
- Merge W1 (B124/B125): retire cross-project harnesses and historical schema phases (83f099e5)
- Merge W3 (B130): component boundaries report, import contracts, component test layout (eb0acea6)
- Merge assay-b110-landing (latest Wave A decisions) into wave-a-w6-guards (20846716)
- Merge assay-b110-landing (latest Wave A decisions) into wave-a-w2-analysis (4c53f28c)
- Merge assay-b110-landing (latest Wave A decisions) into wave-a-w1-retire (762b500d)
- merge: main (B107 load-independent tests) into assay-b110-landing (1e3c8a49)
- merge: main (B107 pressure-aware liveness) into assay-b110-landing (7d7b0fb9)
- review(assay): accept B107 current-main candidate (415686f5)

### Documentation
- docs(assay): W9 LOG — V-1 fix, READY-FOR-GATE 883a74de (code commit) (ab65c996)
- docs(assay): W9 LOG — review fixes (W9R), READY-FOR-GATE d2e4b0b3 (da68919b)
- docs(assay): CD60 — W9 review rulings (90459553)
- docs(assay): W10 review fixes (W10R-1 CHANGES __all__ wording, W10R-2 CD56 fail_under ruling) (ac52eba1)
- docs(assay): W9 checkpoint 11 (QUESTIONS 24-25, controller's gate run, READY-FOR-GATE 14bc8588) (827b51c5)
- docs(assay): W10 traceability table, finish results, gate-run notes, READY-FOR-GATE f5498920 (488c3809)
- docs(assay): analyze campaign in README, DESIGN-GUIDE, CONSUMERS and CHANGES; B108 boxes 1, 2, 4 (B108 step 4, W9) (33076c79)
- docs(assay): W10 steps 7-8 — moved-path comments, B129 docs, assay.toml targets, final inventory (CD43, CD48) (f5498920)
- docs(assay): W10 step 5 LOG and checkpoint 10 continuation (step 6 next) (6ee92c4e)
- docs(assay): W10 checkpoint 9 continuation (step 4 done; step 5 next) (ee52f10a)
- docs(assay): W10 LOG step 3 parts 2-3, O1 and O3 results (304e9c2f)
- docs(assay): W10 checkpoint 8 continuation (step 3 done; O1 break done; step 4 next) (b4588822)
- docs(assay): W9 checkpoint 8 (CD58 deletions logged, state/verdict tables, continuation brief) (592a039b)
- docs(assay): W5-LOG review fixes (W5C) and READY-FOR-GATE e1cd59cf (fe857a7e)
- docs(assay): W10 checkpoint 7 continuation (step 3 part 2 done; verdict.py and verify.py remain) (1a48ffcf)
- docs(assay): CD59 — W5 code review rulings (f56e744a)
- docs(assay): W10 checkpoint 6 continuation (CD57 and step 3 part 1 done) (8e12475e)
- docs(assay): CD58 — W9 Q22 accepted, Q23 redundant raises deleted not pragma'd (302abf88)
- docs(assay): W9 checkpoint 7 (O15, O25, Q18 done; step 3a table in progress; continuation brief) (163db49f)
- docs(assay): CD57 — rename shadowing loop variables for pyflakes (a706c68d)
- docs(assay): W10 checkpoint 5 continuation (steps 1-2 finished) (46de81b6)
- docs(assay): W5 Work 0 re-run, Work 5 results, final log and continuation (READY-FOR-GATE ae5e97f8) (429ff988)
- docs(assay): CD56 — W10 drops E4; deliberate transcriptions stay (741fc4c1)
- docs(assay): W10 checkpoint 4 continuation (step 1 finished) (3800afa9)
- docs(assay): W9 checkpoint 5 (oracles O1-O14a, O16b, O22-O26 partly done; continuation brief) (0d3683c6)
- docs(assay): W10 checkpoint 2 continuation brief and step-1 LOG (c26c2623)
- docs(assay): CD55 answers W9 questions 9-18 (81237fc9)
- docs(assay): W9 checkpoint 4 after the campaign core (continuation brief, LOG questions 9-18) (db340684)
- docs(assay): CD53 (K18/K20 restrict_violation) and CD54 (CD50 env hygiene) (74b20e7e)
- docs(assay): W5 Work 0 result: K18/K20 probes fail unmutated on PostgreSQL 18.6 (blocked, QUESTION 1) (b36e31e5)
- docs(assay): W10 checkpoint 1 continuation brief (0331d74f)
- docs(assay): W10 step 0 base inventory LOG (B129) (4a448cba)
- docs(assay): CD52 — W10 early base, gate ownership, FORCE_COLOR test pin (be7f02e6)
- docs(assay): Wave A stage-2 integration — CD49, handoff rows, 2026-09-30 operator rules (ce86fed4)
- docs(assay): CD51 answers W9 questions 1-8 (075023d7)
- docs(assay): W9 checkpoint 3 after exit mapping (continuation brief) (c5d980a6)
- docs(assay): W9 checkpoint 2 after the port (continuation brief) (500112f7)
- docs(assay): W9 checkpoint 1 after judge step (continuation brief) (a91d463d)
- docs(assay): W8 review recorded (40317e29)
- docs(assay): W8 review fixes logged, READY-FOR-GATE 7e83bcab (B111) (b6096460)
- docs(assay): state the TreeSample lower-bound semantics and which candidates carry phase_seconds (B111, W8R-5) (30a38b93)
- docs(assay): W7 review recorded (8b5ff9ac)
- docs(assay): W7 log READY-FOR-GATE after review fixes (B128) (baf24995)
- docs(assay): record the step-0 root-layout directory follow-up (B128, W7R-4) (9e1a932f)
- docs(assay): flag the W7 full-run figures as approximate (B128, W7R-3) (988feed6)
- docs(assay): W7 log carries the counts-capable drift proof and local result (B128, W7R-1) (1d777195)
- docs(assay): W8 LOG complete, READY-FOR-GATE 2d3a0e58 (B111) (cd110f2c)
- docs(assay): W8 docs sync, measured plan estimate, resource evidence, R2 plan check (B111) (f5fb9098)
- docs(assay): correct what the shallow seed holds for the B105 lanes (B128, W7R-2) (952a5329)
- docs(assay): W8 checkpoint 2 continuation after P+H, C, G (B111) (8c7abdbd)
- docs(assay): W8 checkpoint LOG and continuation after step R (B111) (d461e91b)
- docs(assay): W5 log and continuation checkpoint (host busy; container steps pending) (c45d0e1b)
- docs(assay): SQL qualification design, out-of-scope list, decision notes and backlog (B126, B132, A-480) (d2143b06)
- docs(assay): W7 log and READY-FOR-GATE (B128) (bdd9cde7)
- docs(assay): B105 lanes use the shallow snapshot; CHANGES and backlog B128 (W7) (157421f2)
- docs(assay): W4 log, review fixes and READY-FOR-GATE (B123) (21a7b1f0)
- docs(assay): W4 report lists the out-of-scope files naming moved test paths (B123, W4R-6) (f9ba8212)
- docs(assay): S1 and CD32 operational rules in README, CONSUMERS, DESIGN-GUIDE (B123, W4R-5) (fb784413)
- docs(assay): W4 review recorded; CD48; B135 (witness ignores pytest.toml) (fae0727c)
- docs(assay): CD47 W4 P5 stand-in for go_stmtpos is two judge files (2bdd7ef0)
- docs(assay): W4 log and report, READY-FOR-GATE (B123) (d9f1a990)
- docs(assay): W4 two test trees and S1 in README, DESIGN-GUIDE, CONSUMERS, CHANGES, decisions, backlog; moved-test path prose (B123, CD43) (da355733)
- docs(assay): handoff timestamp fix (068c7729)
- docs(assay): W6 review-fix log and READY-FOR-GATE (B113) (7a02c24d)
- docs(assay): correct the O4 missing anchor in the W6 log (B113, W6R-5) (fa59dad7)
- docs(assay): scope the drain 'cannot block' claim to its exit test (B113, W6R-4) (12690707)
- docs(assay): Wave A handoff: W2 merged, W6 in fix, W4 dispatched (957252e6)
- docs(assay): B134 host-dependent git-marker test; W6 review recorded; W5 new ids from B135 (11ace522)
- docs(assay): W4 brief: nyxloom.toml pythonpath comment (W2 D10) (00b42101)
- docs(assay): W2 review-fix log, oracle results and READY-FOR-GATE (B127) (f0492d23)
- docs(assay): correct verify_scope wording, assay.toml pythonpath comment and B127 status (B127, W2R-6) (141ac746)
- docs(assay): tell pre-B127 editable installs to reinstall (B127, W2R-5) (617d1055)
- docs(assay): W2 review recorded; CD46, CD31 amended (package-based fixture loader) (eaa9fccb)
- docs(assay): W6 READY-FOR-GATE marker (4979f6d0)
- docs(assay): W6 loop guards docs and log (B113) (8036bd8d)
- docs(assay): Wave A handoff: stage gates; W3 and W1 merged (40ecb20f)
- docs(assay): W1 review recorded (e920e0db)
- docs(assay): W1 review-fix log, READY-FOR-GATE (B124/B125) (f98f58e0)
- docs(assay): REPORT anchor-shift note and review-fix records (B124/B125, W1R-7) (9b567d0e)
- docs(assay): B124 status notes the open dstdns-checkout item (B124/B125, W1R-6) (0c306c03)
- docs(assay): correct the REPORT's tests/qualification classification (B124/B125, W1R-5) (15fa9940)
- docs(assay): retire the stale A-468 --ignore in the B105 criterion (B124/B125, W1R-4) (a7775c49)
- docs(assay): Wave A handoff: W1/W2 done and in review, W6 dispatched (17c46012)
- docs(assay): W2 final log, oracle table and READY-FOR-GATE (B127) (e81dce9c)
- docs(assay): W1 docs, decisions, backlog, log and report (B124, B125) (fb4b0cc7)
- docs(assay): document the assay_analysis package boundary (B127, W2 step 11) (d816dbf4)
- docs(assay): W2 checkpoint log and continuation brief (B127) (5e763cb2)
- docs(assay): Wave A handoff: W3 fixed and queued, W1/W2 dispatched (bd08657b)
- docs(assay): W3 review-fix log (B130) (7a9c8948)
- docs(assay): fix W3 durations.py component attribution on post-move junit (B130, W3R-5) (b4139c18)
- docs(assay): W3 review recorded; CD43 moved-path prose, CD44 controller owns gates, CD45 tests/core ignore trap (1fc887a3)
- docs(assay): Wave A handoff: controller owns package gates; W3 status (e54deb16)
- docs(assay): W3 log, oracle results; gate not run (host busy) (ea990a53)
- docs(assay): W8/W9 pre-dispatch review applied; CD39-CD42, CD38 amended (189ec19a)
- docs(assay): W5 brief round-2 review applied; CD21 exit-3 rule (9e34f7f9)
- docs(assay): Wave A handoff status (03cd67f3)
- docs(assay): Wave A W8/W9 self-contained briefs (CD26); CD34-CD38 (ec427945)
- docs(assay): Wave A W5 brief fixed per review; CD21 amended, CD32 gate-entry host check, CD33 (43abf9e8)
- docs(assay): W3 Part 1 component boundaries report (B130) (be0357de)
- docs(assay): Wave A controller handoff (living file) (76ad4c1c)
- docs(assay): apply Wave A pre-dispatch review to W1-W4, W10 and rebase notes; CD31 (3daf62a7)
- docs(assay): Wave A pre-dispatch review round 1 and carver decisions CD25-CD30 (f27fbdea)
- docs(assay): Wave A briefs W1-W5, W10, P0/P2 and P8 rebase notes, carver decisions CD1-CD24 (be803c3a)
- docs(assay): preserve the uncommitted B108 campaign-analysis draft for W9 (c40ec3b8)
- docs(assay): Wave A -- B130 moves to stage 0; implementers are Sonnet only (2160de12)
- docs(assay): record Wave A decisions A-475..A-480, backlog B123..B130, plan (5bbd916e)
- docs(assay): record B107 load-independent final review (ad32d14e)
- docs(assay): file B122 pluggable per-candidate scratch provider (CoW requirements) (02e46b1a)
- docs(assay): apply round-2 verification of the B110 reuse/testability report (a41cf441)
- docs(assay): apply fresh review of the B110 reuse/testability report (29b791bd)
- docs(assay): add structural research R9-R11 and Part C to the B110 reuse review (84e4618f)
- docs(assay): add B110 reuse and testability review (non-binding) (95622e3a)
- docs(assay): apply round-3 (final) pre-dispatch review to the B110 plan (5eb5768f)
- docs(assay): apply round-2 pre-dispatch review to the B110 plan (210d6130)
- docs(assay): apply round-1 pre-dispatch review to the B110 plan (3ee09b61)
- docs(assay): carve B110 runtime plan, split into B111-B121 (a3b68800)
- docs(assay): record B105 runtime ceiling and proof plan (db85f747)
- docs(assay): record B105 gate results and capacity bounds (509feb89)
- docs(assay): record stopped B105 runtime attempt (be2d2dff)
- docs(assay): record B105 gate launcher refusal (94b547e5)
- docs(assay): file B106 impact-aware reuse follow-up (f8ad7b3b)
- docs(assay): file campaign analysis backlog item (8cdaed3c)
- docs(assay): capture prior B105 gate failure (13477882)
- docs(assay): record final B105 candidate plan (25c4f4ea)
- docs(assay): record B105 whole-source preflight (5b851bc4)
- docs(assay): record B105 mutation plan (e138f0c3)
- docs(assay): qualify B107 cross-run comparison (659a92a5)
- docs(assay): track pressure-ambiguous candidate liveness (4241cdc1)

### Testing
- test(assay): W9R-3..W9R-6 pins and W9R-7 CONSUMERS correction (d2e4b0b3)
- test(assay): pin keyword-before-punctuation case in _preceding_word (W5b) (e1b0c76e)
- test(assay): owed controlled breaks for campaign pins; two weak pins strengthened; CD58 deletes the unobservable in-selection filter; complete raise-to-case map (B108 step 3a, W9) (14bc8588)
- test(assay): pin drop-not-null with no preceding word (sql.py:157 coverage) (f37d9595)
- test(assay): campaign.py to 100% line+branch over table rows and pins; CD58 deletes the candidate_id None branch; controlled breaks owed (B108 step 3a, W9) (b9a2225d)
- test(assay): W10 step 6 — trust-boundary contract for verify vs guards/records (B129 O5) (2918cb89)
- test(assay): --coverage block over a real R1 run; owed controlled breaks recorded; CD58 deletes 13 coverage-block raises and the redundant commit check (B108 step 3a, W9) (190d91de)
- test(assay): state-dir and verdict refusal tables; CD58 deletes 10 verifier-dominated verdict-shape raises and 5 reader-dominated progress raises (B108 step 3a, W9) (2181a9e8)
- test(assay): campaign refusal table, field helpers, verdict bytes, lane-file binding rows (B108 step 3a, W9) (78aab8ff)
- test(assay): campaign refusal-reachability table, progress half (B108 step 3a, W9) (9b9e35fc)
- test(assay): campaign oracle O15 on a real R2 rejudge run; fix effective judge.mode default (B108, W9) (001a3b95)
- test(assay): campaign oracles O17-O19 on real R1 evidence; fix two coverage-path crashes (B108, W9) (c7084318)
- test(assay): W10 step 1 finished: verify int sites and I4 E1-E10 pins (48c300f4)
- test(assay): W10 step 1 verify strict-int/text pins; checkpoint 3 continuation (fa8a0725)
- test(assay): campaign oracles O4, O5, O8, O9, O14a, O22, O23 (B108, W9) (39cb2707)
- test(assay): W10 step 1 I3 verify-side raw policy-presence pins (93afecbd)
- test(assay): W10 step 1 I3 producer-side policy-present-iff-attempted pins (6abbd8c4)
- test(assay): campaign oracles O1-O3, O6, O7, O10, O12, O13, O16b, O24, O26 (B108, W9) (4699cb44)
- test(assay): W10 CD52 _no_ambient_color autouse fixture in the three conftests (c35a4254)
- test(assay): characterize runner, mutation and liveness scalar guards (B129 W10 step 1) (18c2dfaf)
- test(assay): drop ASSAY_GATE_ALLOW_SHARED_HOST from gate-test subprocess envs (CD54) (e4b4769d)
- test(assay): move W10 characterization files into their layout folders (2320fcbf)
- test(assay): characterize adapter and parser strict-int guards (B129 W10 step 1) (44c67854)
- test(assay): characterize verdict policy and execution guards (B129 W10 step 1) (dd2e17ec)
- test(assay): characterize attestation, provenance, shard and runner guards (B129 W10 step 1) (76907bc8)
- test(assay): characterize config scalar guards before guard helpers (B129 W10 step 1) (cc7e6760)
- test(assay): characterize isolation, mutation and liveness scalar guards (B129 W10 step 1) (8e016971)
- test(assay): characterize verdict wire validators before guard helpers (B129 W10 step 1) (08b3f996)
- test(assay): dataclass contract test and fixture, resolved-decorator detection (B129 W10 step 1) (0ec04d82)
- test(assay): O7 diagnostics-never-fail tests cover normal, hung and timeout rows (B111, W8R-7) (7e83bcab)
- test(assay): plan-estimate fixture has jobs 3 so dividing by jobs is caught (B111, W8R-6) (80926dbb)
- test(assay): O8 resume must reuse both records with none rejected (B111, W8R-2) (5835f56a)
- test(assay): pin the startup_seconds differences by value (B111, W8R-1) (602ff951)
- test(assay): analysis package file set names plan_estimate.py (W8, B111) (2d3a0e58)
- test(assay): snapshot invariant guards G1-G5 (W8-G, B111, A-472) (7f6b7cf7)
- test(assay): scope liveness plugin unit tests off the outer stream, O10 (W8-L, B111) (eee1de96)
- test(assay): negative proof that a shallow snapshot hides HEAD~1 (B128 W7, commit FULL) (c1c0e817)
- test(assay): allow root *_support.py helpers in the layout check (CD23 amended; W4+W6 integration) (a4a0010a)
- test(assay): allow root *_support.py helpers in the layout check (CD23 amended; W4+W6 integration) (2faa6426)
- test(assay): the S1 refusal test asserts the receipt is the cause (B123, W4R-7) (5aaa9e4c)
- test(assay): gate/tests imports W2's one judge-conftest loader, with a one-loader test (B123, W4R-4) (91979dda)
- test(assay): the pytest config pin also covers pytest.toml and native tool.pytest keys (B123, W4R-3) (737b7dd3)
- test(assay): the shipped-tree lint test links gate/tests into its scratch clone (B123, W4) (730f2db7)
- test(assay): split judge tests from tooling tests; same-commit tester-unified receipt binds self-qualification (B123, W4) (8a8dc69e)
- test(assay): positive control for the drain exit-test site check (B113, W6R-3) (8bccafdf)
- test(assay): reach all 8 guarded lines with ordinary input and assert results (B113, W6R-2) (094667f6)
- test(assay): O4b refuses a wait before the group kill and always cleans up its child (B113, W6R-1) (f0e2258d)
- test(assay): pin the no-analysis-tree lint refusal to its own message (B127, W2R-7) (194cf74a)
- test(assay): run the zipapp analyze test without site-packages (B127, W2R-2) (6d3cf1bd)
- test(assay): pin the analysis to judge module dependency set (B127, W2R-8) (1b1c66b2)
- test(assay): key analysis sources by path and pin the packages under analysis/src (B127, W2R-3) (34651582)
- test(assay): make analysis/tests a package so its conftest never rebinds the judge's (B127, W2R-1) (c84bdd7d)
- test(assay): exact, distinct shard schema refusal rows (B124/B125, W1R-3) (241e32f6)
- test(assay): refuse a non-current hung-evidence schema version (B124/B125, W1R-2) (f299aef8)
- test(assay): freeze the shipped verdict schema bytes per version (B124/B125, W1R-1) (2e0265f8)
- test(assay): W6 red - scanner progress guard tests, drain and exclusion structure tests (B113) (06e0a790)
- test(assay): guard cross-folder test-module imports (B130, W3R-4) (5a072d0b)
- test(assay): forbid *_test.py files that escape the layout rule (B130, W3R-3) (175cf326)
- test(assay): guard adapter and parser modules against silent core classification (B130, W3R-2) (c2da2f2a)
- test(assay): commit W3's import-contract test that the root .gitignore hid (B130, W3R-1) (b751a37f)
- test(assay): W3 component import contracts and component-organized judge-test layout (B130) (f2c249fe)
- test(assay): remove timing-dependent liveness assertions (35adca38)
- test(assay): reject inflated cached idle spans (801fa033)
- test(assay): preserve deterministic B107 liveness coverage (afa0ef40)
- test(assay): close B105 source coverage gaps (f9d8910f)
- test(assay): close B105 source coverage gaps (35eede15)

## [7.1.1] - 2026-09-26
<!-- cmru: generated -->
<!-- cmru: source-end=94009fbba09c798d8759dce5c4039db2ddb2b196 -->

### Documentation
- docs(assay): correct Wave C closeout date (4b3ff6e2)
- docs(assay): close Wave C release records (35540ab6)

## [7.1.0] - 2026-09-25
<!-- cmru: generated -->
<!-- cmru: source-end=e5e9b95c5ac8be3452c93f1066f9436347f862fd -->

### Added
- feat(assay): add provenance-safe selective mutation reuse (d43167c6)
- feat(assay): add bounded live gate report (0624ab95)

### Fixed
- fix(assay): preserve legacy Topos release smoke (7d45deaa)
- fix(assay): report progress for nested gate runs (11ff984f)
- fix(assay): name shard-scoped rejudge refusal (045dac4c)

### Changed
- merge: current main into B106 P5 worktree (bf2e5ab2)
- perf(assay): bound mutation liveness monitor state (09d1f38d)
- merge: current main into Wave C P2 worktree (f7895bd2)
- Merge branch 'main' into assay-b080-js-default-arg (c5a13a4a)
- Preserve Wave C refusal evidence and doc anchors (a0daf185)
- Fix Wave C refusal diagnostics and classification (e7c5dbe4)
- Merge current main into Wave C P1 (40bd4906)
- Fix statement-less JavaScript default-arg coverage (86c16f85)
- Record Wave C P0 tester-unified gate evidence (24fad0c2)

### Documentation
- docs(assay): record Wave C P5 gate pass (b5014bc3)
- docs(assay): record stale-base P5 gate stop (a0e2fe23)
- docs(assay): record B106 v13 reuse contract (3f117b27)
- docs(assay): record Wave C P4 gate result (dc7c5cbe)
- docs(assay): carve Wave C P4 report command (63d618ac)
- docs(assay): record Wave C P3 gate evidence (5c83bf92)
- docs(assay): record P2 final gate evidence (587c4a57)
- docs(assay): tighten B106 verdict and replay contract (247cb72a)
- docs(assay): approve B106 provenance-safe reuse as P5 (8d79a48a)
- docs(assay): reconcile Wave C gate evidence (b42156a4)
- docs(assay): record Wave C P1 review and gate (e6c7685a)
- docs(assay): file selective mutation rerun use case (0777a571)
- docs(assay): record Wave C P1 review (b925d203)
- docs(assay): correct resolved B028 cross-reference (c0ce884f)
- docs(assay): carve B080 default-arg classification (b13707ad)
- docs(assay): correct Wave C review chronology (26ec6b39)
- docs(assay): close v7 release records and log Wave C findings (36723684)
- docs(assay): Wave C handoff -- fix-verification corrections (9dcb7a3e)
- docs(assay): Wave C handoff for a third-party controller (B080, refusals, liveness, B100) (ab66c149)
- docs(assay): close B101 release records (a3e0dcce)

### Testing
- test(assay): repair v13 self-hosted gate fixtures (c28fbbb9)
- test(assay): preserve verdict successors through v13 (222c8cb8)
- test(assay): align historical gate check with schema v13 (8aa1d61d)
- test(assay): preserve qualification diagnostic stub (f21f9629)
- test(assay): align rejudge message assertions (9595548e)
- test(assay): guard all Wave C documentation anchors (5ba8e0a5)
- test(assay): close Wave C P1 adversarial case (e29c1fb0)

### Added (hand-written release detail)
- feat(assay): add provenance-safe selective native R2 reruns using current
  pytest kill-witness replay, with bounded v13 candidate inventory and a
  full-suite fallback for uncertain cases (B106)

### Fixed (hand-written release detail)
- fix(assay): classify istanbul `default-arg` signature lines from the
  enclosing function's call count (`fnMap`/`f`) when an arm of that same
  branch is attributed to the node's physical line, preserving its branch arcs
  even when the default is unused (B080; resolves withdrawn duplicate B089).
  Judged files now produce coverage numbers instead of a contradictory-record
  refusal; bystanders keep their arcs without a contradiction diagnostic.
  Previously-PASS numbers are unchanged. Multiline defaults whose arms all
  start on other lines retain their unclassified node-line gap (A-459); the
  broader function-call alternative would change some prior 0/0 PASS counts
  to 1/1. Previously-refused whole-target lanes can now count those signatures:
  the measured consumer artifact gains
  six executable lines (ChartCard 54→55, DataTable 105→108, StatCard 1→2,
  StatTile 37→38). Required missing, malformed, or ambiguous function metadata
  refuses `UNREADABLE_ARTIFACT`. B054's braceless-`if` disposition and all
  `FileCoverage` invariants are unchanged.
- fix(assay): replace Git's unreachable `safe.directory` remedy on dubious-
  ownership failures, and classify unknown/stale `--rejudge` ids as
  `BAD_LANE_CONFIG` while preserving corrupt-store errors (B081/B094)

### Documentation (hand-written release detail)
- docs(assay): explain Git ownership refusals, rejudge input classification,
  and the consumer remedies (B081/B094)
- docs(assay): document selective R2 reuse, v12 cold starts, and supported
  JavaScript R2 ingestion (B106)

### Testing (hand-written release detail)
- test(assay): drive unknown, stale, valid, and corrupt `--rejudge` state
  through the CLI and `assay verify`; guard the attestation-timeout
  infrastructure forward (B094/B025)
- test(assay): verify B106 identity inventories and current pytest witness
  replay, including fallback to a full run (B106)

## [7.0.0] - 2026-09-23
<!-- cmru: generated -->
<!-- cmru: source-end=e434b2938551ad6edfb49d35da88ce5eac996822 -->

### Added
- feat(assay)!: record v12 isolation provenance (452cf976)
- feat(assay): use shallow snapshot seeds by default (5bf832a4)

### Fixed
- fix(assay): advance dstdns witness to verdict v12 (c183a371)
- fix(assay): avoid pyflakes field shadowing (4ed15f31)
- fix(assay): refresh dstdns qualification witness (c6a97f1e)
- fix(assay): consume the pre-snapshot resolved base inside P22 snapshots (port of assay-b096 84baffb4; B101 P1) (36f8551c)

### Changed
- backlog(assay): operator triage 2026-09-23 and the B101 wave plan (96ac8197)
- Merge assay B101 P1: consume the pre-snapshot resolved base inside P22 snapshots (e785b955)
- backlog(assay): audit — complete B001-B087 status normalization, finish report (83446781)
- backlog(assay): audit — complete frontmatter index, normalize B088-B103 status (5689b85d)
- backlog(assay): B101 design interview decided; file B102 dirty-tree override (ffa1264a)
- Share native Git worktree inventory across CIU and CMRU (b9cad87c)
- Merge main into workspace instance feature (e2a4a68d)
- backlog(assay): B101 -- note that a design interview is needed before implementation (d05939b9)
- backlog(assay): B101 -- snapshot_selection=repository's max_total_object_bytes measures full git-history closure, unconfigurable, 74-lane blast radius on dstdns (0361b211)
- Merge branch 'main' into feat/ciu-cmru-workspace-instance (19828b67)
- harden workspace lifecycle and gate oracles (8d634211)
- reap gate descendants before PID exhaustion (b552e0e2)
- Retry transient Assay Git child launch failures (d14c9ddb)
- Bound Assay Git index preload resources (294aaf94)

### Documentation
- docs(assay): close provisional gate evidence (e434b293)
- docs(assay): record B101 wave gate evidence (171c9045)
- docs(assay): fix B101 wave handoff per independent review (4 blocking, 12 major) (a02dcb32)
- docs(assay): B101 isolation wave handoff for a third-party controller (7a3c0571)
- docs(assay): fix independent-reviewer findings in backlog audit (B047, B089/B080, B092, frontmatter titles, ID-collision mechanism, dates, B104) (a127067e)
- docs(assay): B101 P1 review nits -- stale re-resolution prose, R3 test scope (260055ee)
- docs(assay): preserve assay-b096 review records and gate-repair briefs (6bd0ed51)
- docs(assay): fix B096-B099 release date/version citations in audit (080bdb2c)
- docs(assay): correct assay-b096 WIP finding using the B101 triage (baaf780c)
- docs(assay): B101 shallow-seed explanation and assay-b096 triage (f5e702bc)
- docs(assay): audit checkpoint — continuation brief for B001-B087 (390e651b)
- docs(assay): audit — WIP-branch findings and ID collisions (5aeb0f84)
- docs(assay): begin backlog audit report (93d64b29)
- docs(backlog): B089 -- two more reproductions of the istanbul branch-arc contradiction (e7fbb50f)

### Testing
- test: close CMRU mutation survivors and Git spawn retries (67c45c8d)

### Added (hand-written release detail)
- feat(assay): make P22 seeds shallow by default, add an explicit full-history
  lane opt-in, project-level snapshot limits, and a judged-tree blob ceiling
  (B101)
- feat(assay): record snapshot dirty-path provenance, support declared
  `dirty_ignore` globs and the snapshot-only `--allow-dirty` override, and
  refuse release receipts for overridden verdicts (B102)
- feat(assay): keep higher-rigor liveness side files outside the checkout and
  retain their bounded evidence in the verdict (B093)
- feat(assay): distinguish ingested compile and runtime discards with the
  `discard_reason` vocabulary (B079)

### Documentation (hand-written release detail)
- docs(assay): document shallow source/seed distinctions, snapshot limits,
  Go lane-file cleanliness, source unshallowing, measured Go image support,
  and the current dstdns assay pin (B082-B084/B101)
- docs(assay): document verdict schema v12, dirty-tree provenance, liveness
  cleanup, and ingested discard reasons (B079/B093/B102)

### Fixed (hand-written release detail)
- fix(assay): refresh the W3 dstdns SQL witness for the shipped v11 liveness
  fields and normalize its per-run derived candidate budget (B104)
- fix(assay): base checks inside P22 snapshots and `assay plan` diffs on the
  base resolved before snapshot creation (B101 P1, port of `assay-b096`
  `84baffb4`); `judgment.resolved.base`, `BASE_IS_HEAD`, and the merge-HEAD
  first-parent rule retain their existing behavior
- fix(assay): include the scenario artifact and bounded assay/pytest output
  when a P25 qualification scenario's terminal mismatches; other mismatch and
  missing-artifact errors keep their prior evidence behavior

### Testing (hand-written release detail)
- test(assay): cover history-cut snapshots with real Git for R1, a merge HEAD's
  first-parent rule, R2 without R1, and the R3 canary control; the transformed
  R3 half remains outside this fixture's scope

## [6.5.0] - 2026-09-19
<!-- cmru: generated -->
<!-- cmru: source-end=55473fd56a77ba8f4a209f64bdd207ac82366641 -->

### Added
- feat: add estate cli version compatibility (05f373a4)

### Fixed
- fix: preserve nested gate stack governance (eb9a0a59)

### Changed
- Merge branch 'feat/estate-cli-version-20260919' (0795ebb9)
- cli: universalize vbpub parser diagnostics (aa0e69fa)
- chore: land run-gate root and dev-gates migration (41c1cafb)

### Documentation
- docs(assay): add bounded gate report backlog item (e225d705)

## [6.4.0] - 2026-09-17
<!-- cmru: generated -->
<!-- cmru: source-end=8512408c83c37759bb317d5023c94e554f708013 -->

### Added
- feat(skills): add canonical single-tool skills for ciu, run-gate, assay, cmru, cgprofile (33c0b0c2)
- feat(assay): consume captured gate failures without replaying tests (d3bacd31)
- feat(assay): share review evidence capture and analysis (fde9527a)

### Fixed
- fix(skills): repair defects found by independent review of new canonical skills (abcb6e27)
- fix(assay): preserve verdicts for resume decoder resource errors (a84581fc)
- fix(assay): read ignore provenance as bounded NUL-delimited Git records (0320a160)
- fix(assay): decode quoted Git ignore origins with shared path parser (3a7f6f3e)
- fix(assay): keep receipt argv schema consistent and refuse special files (da0c3a58)
- fix(assay): refuse deeply nested analysis JSON and expose captured failures (b48e873d)
- fix(assay): refuse non-object mutation resume records (12e061b1)

### Changed
- Merge accepted Assay RG-49 B9 provider repair (fb24a852)

### Documentation
- docs(assay): record completed review evidence tooling qualification (0ae3c56c)
- docs(assay): record evidence extraction and blocked final gate admission (9cb98651)

### Testing
- test(assay): retire guarded resume decoder exemption (e6ac4730)
- test(assay): invoke shipped CLI and use valid capture metadata (f55bfba8)
- test(assay): qualify failure and refusal oracles across gate interpreters (25269e30)

### Release detail (hand-written)
- `assay analyze` records commands with before/after Git identities and actual
  job exits; collects and checks portable artifact archives; inspects verdicts
  and appended mutation progress; and produces receipts from these facts and
  `tester-unified/run` evidence. JSON is the default output; verdict inspection
  also offers a concise text summary. No runtime dependencies are added.

### Fixed
- fix(assay): reject non-object JSON mutation resume records as structured
  `ERROR`/`UNREADABLE_ARTIFACT` instead of allowing a `TypeError` traceback
  and a missing verdict (B099, RG-49 review B9)
- fix(assay): preserve that structured refusal when bounded JSON exceeds
  the decoder's integer-conversion or nesting limits (RG-49 review B11)

## [6.3.1] - 2026-09-16
<!-- cmru: generated -->
<!-- cmru: source-end=f07cc6c55dc784b7b03141b58a331f4dd300947c -->

### Testing
- test(debian-install-v2): harden isolated VM lane (d472d58d)

## [6.3.0] - 2026-09-16
<!-- cmru: generated -->
<!-- cmru: source-end=51d6dec32d02189eaf098b1380d264e2d120b363 -->

### Added
- feat(assay): filter native R2 resume identity (176a06a5)

### Fixed
- fix(assay): implement B097 per-process liveness identities (1daf6e62)
- fix(assay): B096 derive rejudge outcome help from vocabulary (6f76e471)

### Changed
- refactor(gates): consume assay from selected worktree source (cd4d19b0)
- review(assay): accept RG-55 merged sidecar (e8d7a79a)

### Documentation
- docs(assay): qualify source lane environment (4609bc34)
- docs(assay): record B097 review verification status (0303a24d)
- docs(assay): record B097 review fix verification (aa075851)
- docs(assay): fix B097 brief EOF whitespace (23b75167)
- docs(assay): freeze B097 adversarial review handoff (b83b9941)
- docs(assay): add B096 implementation and review handoffs (ee41553d)
- docs(assay): record B096 verification (de1ef799)
- docs(assay): record B092 B098 adversarial review (49a0e51c)

### Testing
- test(assay): fix B097 regression import and record validation (a8ac0d5c)

### Added
- feat(assay): B092 native-R2 `judge.mutation.identity_exclude` filters
  report-only paths from the tree-content half of `judge_sha256` while
  preserving the omitted-key legacy identity.

### Fixed
- fix(assay): B098 documents every excluded mutation bucket, including
  `crashed`, while preserving the `killed / (killed + survived)` arithmetic.
- fix(assay): B096 derives `--rejudge-outcome` help from the canonical
  `MUTATION_BUCKETS` vocabulary while retaining the CLI-only `error` alias.
- fix(assay): B097 stamps liveness records and parses xdist timelines by
  producer pid, preserving legacy records and owner-only session finishes.

### Documentation
- docs(assay): sync README, DESIGN-GUIDE, and CONSUMERS with B092 adoption
  semantics and B098's canonical mutation-score vocabulary.
- docs(assay): document B096's canonical rejudge bucket source and alias.

### Testing
- test(assay): cover B092 normalization, malformed declarations, native-only
  scope, legacy digest compatibility, filtered-tree directions, and B098's
  canonical bucket enumeration.
- test(assay): prove rejudge help follows a changed owner vocabulary.

## [6.2.0] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=b54aa1f23ac9f91ddacf66aec02b59cc394603ef -->

### Added
- feat(assay): B091 A5 -- --rejudge/--rejudge-outcome (c15f6040)
- feat(assay): B091 A4 -- progress stream gains test events, slowest_test_s/expect_next_event_within_s, tests_completed (5baf2670)
- feat(assay): B091 A3 -- active LivenessRunner monitoring loop, hung bucket (44dd12ca)
- feat(assay): B091 A2 -- materialized pytest liveness plugin + os._exit candidate wrapper (D-23/RW-33) (f4fa1788)
- feat(assay): B091 A1 -- budget_per_candidate = "auto" default (D-23) (de32bb91)

### Fixed
- fix(assay): guard xdist session-finish liveness grace (cd1f84fe)
- fix(assay): B091 P7 round-1 S-item fold-in (S2, S4, S7, S8, S9, S10) (ef247935)
- fix(assay): B091 P7 round-1 B2 -- calibrate the idle bound on observed gaps (07e121d9)
- fix(assay): B091 P7 round-1 B3 -- tests_completed reads the RESOLVED run cwd (5c1b9ef8)
- fix(assay): B091 P7 round-1 B1 -- os._exit sentinel prevents false SURVIVOR (802f0855)
- fix(assay/tests): B091 P7 gate finding -- test_standalone.py's real-wheel expected-artifact drift (3 R2 tests never exercised by the deferred sweep) (ee24ced6)
- fix(assay): B091 P7 gate finding -- pyflakes unused imports + RecursionError guard on liveness.py's two untrusted JSON parse sites (95d02f50)
- fix(assay): B091 A6 gate finding -- W7's locked v11 schema copy drifted from the shipped schema (b3f31506)
- fix(assay): B091 A3 remainder -- real e2e liveness fixture tests + a real plugin JSON bug found by them (99463ae5)
- fix(assay): B091 RW-36 -- liveness via argv_appended + judge.mutation.liveness gate (e27b107b)

### Documentation
- docs(assay): B091 P7 round-1 B4 + B5 -- disclose the v11 same-number break, restructure CHANGES (4ef3985f)
- docs(assay): B091 A6 -- CHANGES/CONSUMERS/README + backlog close-out (A1-A5) (afda58fd)

### Testing
- test(assay): B091 A3 -- >=3 planted-mutant table for the monitoring loop (BRIEF-3/4's own ask) (d1540eda)
- test(assay): fix a stray leftover assertion in the A1 diagnostics=None regression test (f649a249)

## [6.1.2] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=ebc26e83da5d2d55b619890eca7a33e60b8e81db -->

### Fixed
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.1.0 -> 6.1.1 (assay-v6.1.1) (dd8b07f1)

### Changed
- design(rg55): liveness/placement/admission design of record (D-17..D-26) + RW-29 -- P7 assay B091, P8 mdt slices handoffs, SPEC-V8 D.7 (11ac5d67)
- backlog(assay): B090 -- budget_per_candidate has no default; a hung mutant blocks the whole R2 run (seen live in the RG-55 wave) (ce27b14a)

### Documentation
- docs(assay): B089 -- istanbul branch-arc self-contradiction on some .tsx files (2659af3a)

## [6.1.1] - 2026-09-11
<!-- cmru: generated -->
<!-- cmru: source-end=53d841a84ae16545025921ff126ade7cc167dbe8 -->

### Fixed (detail)

- **`--resume` replayed a stale `survived` verdict after a test-only fix
  (B088).** A persisted candidate record's identity was computed from the
  mutant alone — path, source bytes, byte span, replacement, operator — and
  from nothing that JUDGES the mutant. A mutant's source bytes are the same
  bytes whether the suite about to run against them just gained the assertion
  that kills them or not, so adding a test (zero bytes of the mutated source
  touched) left the candidate id bit-identical and `--resume` replayed the old
  `survived` instead of re-executing: a real fix landing, and a mutation gate
  staying red — or, worse, a later run staying green — on a cached verdict the
  current suite never produced. Measured twice in one week, in two
  repositories (dstdns `worker-execution-admission-r2-flips`, 2026-09-09; this
  repository's own nyxloom `session-extract` lane, 2026-09-10), each time
  fixed only by deleting the state directory by hand.

  A record now also carries `judge_sha256`: a digest of the **content of the
  judged commit's tree** (every leaf's path, mode and Git object id, plus the
  declared `unsafe_symlink_omissions` — so a changed `conftest.py`, fixture or
  helper counts, and a touched-but-unchanged file does not) together with the
  **resolved argv, the lane's declared `env` by value, the NAMES of whatever
  else the resolved environment carried, cwd, the project prefix, the declared
  `link_paths`, and assay's own version**. Passthrough and `infrastructure`
  values are folded by name and never by value: they are per-invocation by
  design (a worktree's own host path, a per-instance DSN, `TERM`), and folding
  them by value would make resume impossible across exactly the
  ephemeral-checkout case `--state-dir` was built for. A mismatch — and the
  absence of the field, which is what a pre-B088 record looks like — is a cache
  miss: the candidate is silently re-executed, never a lane failure, following
  B021's own disposition for the other field not folded into the candidate id.
  The check runs *after* every identity-vs-filename check, so a routine test
  edit can never launder a hand-edited state file into a silent rerun.
  `MUTATION_STATE_SCHEMA_VERSION` is deliberately **not** bumped: the field is
  additive with a safe absence, and that one constant is also the shard-summary
  document's version, which `merge_mutation_shards` refuses outright on any
  other value — assay's own version is folded into `judge_sha256` instead, so
  an upgrade that changes how a result is classified still invalidates records.

  Resume is now per-**tree**, not per-commit: identical trees at different
  commits still resume each other, and a commit that touched any file in the
  judged tree re-executes every candidate. The uses `--state-dir` exists for —
  several worktrees of one commit, budget-capped retries, `--shard` fan-out —
  judge the same tree with the same command and keep resuming, including when
  a per-instance passthrough value differs between the runs.

- **`--resume` said nothing when it resumed nothing (B088, round-1 review).**
  The `resume` progress event fired only on a successful resume, so a store
  whose every record was refused emitted no event at all and was
  indistinguishable from an empty one — a permanently cold cache with no
  symptom anywhere in the progress stream or the verdict. The event now also
  fires when records were REFUSED, and carries `rejected_total` alongside
  `resumed_total`.

- **`budget = "unbounded"` was voidable by declaring R3.** Both arms of the
  refusal were conditioned on the *absence* of R3, so an R0/R1+R3 lane — and
  an ingested-R2+R3 lane, whose entire R2 evidence is that one command — was
  admitted and ran its own evidence-producing command with no bound at all,
  which is the exact state the refusal's message calls impossible. The
  predicate is now about the lane's own top-level command and is independent
  of which other tiers are declared. Found by adversarial review.

- **The `--state-dir` containment check failed open across a symlink.** The
  "inside the judged tree" test compared a lexically-normalised destination
  against a fully-resolved project root; when the two disagreed the path was
  silently classified "outside the tree" and resume records were written into
  the real work tree, leaving it dirty. Both namespaces are now checked, in
  both directions, and any of them saying "inside" refuses. Found by
  adversarial review.

### Fixed
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 6.0.0 -> 6.1.0 (assay-v6.1.0) (ec868f14)

### Changed
- mutation: fold the round-1 review's findings into B088's judge identity (fd50183e)
- backlog(assay): B088 -- FIXED, with three residuals recorded (dd62d88b)
- mutation: resume identity folds in the judging suite (B088) (fd08df8f)
- README: document the judge.base origin-drift pitfall (B019 follow-up) (734a6763)
- backlog(assay): B088 -- second independent hit in vbpub nyxloom session-extract lane (e5455b2b)
- backlog(assay): B086+B087 -- Go mutation (R2) and JS canary (R3) registration; B073 corroborated live (0865b2e6)
- backlog(assay): B080 addendum -- predicted latent tripwire fired live (dstdns D-433) (568d866b)

### Documentation
- docs(assay): B088 -- --resume's candidate identity omits the judging test suite, replaying a stale verdict after a test-only fix (2abcb2a3)
- docs(assay): canonical rigor-level explanation + language support matrix (509c3b89)

## [6.1.0] - 2026-09-09
<!-- cmru: generated -->
<!-- cmru: source-end=e1ab92ddc3006e6383a299620c7b44d06c3c9d22 -->

### Added
- feat(assay): B074 reaches R2's declared-target gate, and gains the lane-level tests that defend it (15258dfc)
- feat(assay): B074 -- judge.allow_test_path_targets lets a DECLARED whole-target entry name library code under tests/ (991ede05)
- feat(assay): B078 -- the [lanes.X.result_report] opt-in declaration (5b2cecea)
- feat(assay): B078 -- result-report readers and the completeness core (60b83a0c)

### Fixed
- fix(assay): B078 -- exclude canary halves, sweep every execution site (blockers 2, 3) (f535f04e)
- fix(assay): B078 -- wire the R0 command of every R1+ lane (review blocker 1) (388f23a2)
- fix(assay): move the locked v11 schema asset with the shipped one (B074) (427157c1)
- fix(assay): B078 -- guard the vitest reader's parse, repin the mutation target (c80d94d4)
- fix(assay): B077 -- name the symlink instead of passing through git's raw pathspec fatal (dc944932)
- fix(cmru,ciu,nyxloom): re-pin assay gate zipapps 5.2.0 -> 6.0.0 (assay-v6.0.0) (ec0bc47f)
- fix(assay): B078 -- R0 judges a verified-complete report, not the exit code (6073749c)

### Changed
- Merge assay B074+B077 -- whole-target test-path opt-out (extended to R2), named symlink refusal (e4573cf3)
- Merge assay B078 checkpoint 1 -- R0 judges a verified-complete test report, not the exit code (8998cfb2)
- backlog(assay): B081-B084 -- dubious-ownership GIT_FAILED proposes an impossible fix, plus three Go-consumer documentation gaps (wings-cgroups-filed) (57d52972)

### Documentation
- docs(assay): tick B074+B077 -- fix-verification ACCEPT (0 blockers), close-out gate GREEN (72b44944)
- docs(assay/backlog): B085 -- judge.canary.target's own test-path veto is untouched by B074's opt-out (c3d982cf)
- docs(assay): B074+B077 round-2 fix verification -- ACCEPT (337b5c7f)
- docs(assay): tick B078 Checkpoint 1 -- fix-verification ACCEPT, close-out gate GREEN (c997d4f3)
- docs(assay): B074+B077 fix round landed + gate re-verified, fix-verification dispatched (bbfdcee9)
- docs(assay): B074+B077 LOG/REPORT revised for the fix round -- gate GREEN at 15258dfc (bdbb8e91)
- docs(assay): B078 fix-verification ACCEPT-conditional, one-line test close-out dispatched (c475cfa3)
- docs(assay): B078 -- fix-verification round 2 (ACCEPT-conditional, 1 test-only condition) (ad90bdc4)
- docs(assay): B078 fix round landed + gate re-verified, fix-verification dispatched (e281a7fe)
- docs(assay): B078 -- LOG/REPORT for the round-1 repair (8735b68d)
- docs(assay): correct 5 stale B074 comments to B075 (RecursionError sweep) (30858058)
- docs(assay): B074+B077 round-1 review ACCEPT-conditional -- extend flag to R2, fix dispatched (d8aaf08b)
- docs(assay): B074+B077 round-1 adversarial review -- ACCEPT-conditional, 3 blockers (12321837)
- docs(assay): B078 -- the verdict never carried returncode (blocker 4, OBS 4/5) (92803df3)
- docs(assay): B078 round-1 review REJECT -- real repro path unwired, rulings made, fix dispatched (0a029f31)
- docs(assay): B078 checkpoint 1 -- adversarial review round 1 (REJECT, 4 blockers) (27b66c25)
- docs(assay): B078 checkpoint 1 landed + gate re-verified, review dispatched (a39f43c3)
- docs(assay): B078 checkpoint 1 -- implementer LOG and acceptance REPORT (b03b0afc)
- docs(assay): B074+B077 implementation landed + gate re-verified, review dispatched (935af5e9)
- docs(assay): B074+B077 wave LOG and REPORT -- gate GREEN at 427157c1 (b3a33415)
- docs(assay): B078 -- document result_report in DESIGN-GUIDE 6 and CONSUMERS (286320db)
- docs(assay): B080 -- default-arg branch on the function-signature line contradicts FileCoverage's executed|missing invariant for a fully- executed file; found via dstdns D-422/D-423 (P176/P177 this session) (865cf70d)

### Testing
- test(assay): B078 -- make the canary-exclusion test actually able to fail (0f18cad7)

## [6.0.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=55881596de882df322c078a3db59980b6ee1e90e -->

### Added
- feat(assay): W7 -- the frozen v11 generation, and the gate's own demotion of W6 (B070) (621ae8cc)
- feat(assay): verify gains the FOURTH re-derivation over judgment.r2.discarded (B070) (00cca2f3)
- feat(assay): ingest RECORDS the discarded mutants it used to drop (B070) (0a67eae9)
- feat(assay)!: verdict schema v10 -> v11 -- judgment.r2.discarded becomes a listed, verified field (B070) (4fc13ca2)

### Fixed
- fix(assay): the model re-narrows the sentinel disposition, and carries BLOCKER 1's own half (review BLOCKER 3) (1be233d2)
- fix(assay): the candidate ceiling becomes producer-aware -- B070 was refusing the honest high-discard report (review BLOCKER 1) (504b1453)
- fix(cmru,ciu,nyxloom): re-pin stale assay gate zipapps to 5.2.0, file KI-27 (583faad7)

### Changed
- Merge assay B070 -- verdict schema v10 -> v11, judgment.r2.discarded becomes a listed, verified field (55881596)

### Documentation
- docs(assay): B070 fix-verification round 2 -- ACCEPT, all three blockers closed (2c2342be)
- docs(assay): B070 fix round landed + gate re-verified, fix-verification dispatched (cb3886f5)
- docs(assay): B070 fix-round LOG + REPORT -- gate GREEN at 05df0450 (f23d6420)
- docs(assay): the ingested size bound, the honest limit of "refused by name", and B078 (review BLOCKER 1 + OBS 1/2/3) (05df0450)
- docs(assay): B070 round-1 review logged, 3 blockers ruled, fix dispatched (42d8d756)
- docs(assay): B070 review round 1 -- BLOCKER 3 confirmed on the full suite (d7e53e53)
- docs(assay): Wave 3 (B070) adversarial review round 1 -- ACCEPT-conditional, 3 blockers (b46d0467)
- docs(assay): Wave 3 (B070) LOG + REPORT -- gate GREEN at 6797d4fa (efd3920a)
- docs(assay): the v10 -> v11 migration notes, written not implied (B070) (6797d4fa)
- docs(assay,run-gate): design R0 structured-report tiebreak, file B078, move RG-45's disposition (10a413c1)
- docs(assay): Wave 2 post-release checklist completed + Wave 3 (B070) dispatched (eb93f0b3)
- docs(assay): Wave 3 prompt -- B070 v11 schema cut, list-the-discarded-mutants shape (361cf628)

### Testing
- test(assay): the latent-lie fix and the sentinel disposition now have tests that kill their mutants (review BLOCKERS 2+3) (697088c3)
- test(assay): the local suite for the v11 discarded-mutants cut (B070) (e6920f60)
- test(assay): a SECOND real StrykerJS artifact, with 40 genuine CompileErrors (B070) (aebf7fda)

## [5.2.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=763c14b4ee3ae3d5666c3b6fa7d21a0dfd90187e -->

### Added
- feat(assay): --state-dir -- resume state that outlives its worktree (B066) (243de634)
- feat(assay): the progress stream reaches every tier, ticks, and carries time (B064/B065) (940b5ba2)
- feat(assay): budget = "unbounded", admissible only where every unit is bounded (B067) (7f2ba056)

### Fixed
- fix(assay): round-1 review -- B1 blocker, SF-1/5/6, six nits (B067/B064/B065/B066) (b5532895)

### Documentation
- docs(assay/backlog): B077 -- symlink-into-judged-tree destinations fail closed with a raw git passthrough, not a named refusal (6ea26609)
- docs(assay): fix-verification round 2 of the progress/resume wave -- ACCEPT (078e3703)
- docs(assay): LOG/REPORT for round-1 fixes -- gate GREEN from scratch at b5532895 (e1db9655)
- docs(assay): adversarial review round 1 of the progress/resume wave -- NOT ACCEPT (842921ef)
- docs(assay): Wave 2 controller log -- PR-R3, all items landed gate GREEN, review dispatched (9ffd56c7)
- docs(assay): progress/resume wave LOG + REPORT -- all four items, gate GREEN (48561aba)
- docs(assay): Wave 2 controller log -- PR-R2, checkpoint verified, fresh successor dispatched (845f1502)
- docs(assay): E-008 checkpoint after B067 -- continuation brief, gate GREEN at 7f2ba056 (8bc6b9ad)
- docs(assay): Wave 2 (progress/resume) dispatched -- wave prompt + controller log (651b9ffa)

## [5.1.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=309bedca062a76a08ae5d626f6604597a6ca58bd -->

### Added
- feat(assay): a crashed mutation candidate's state record keeps the output that explains it (B071) (b12ec9f2)

### Fixed
- fix(assay): redo B072's sweep properly -- it missed 4 sites, 3 of them crashing (review blocker) (93e6f7fc)
- fix(assay): verify_text catches RecursionError too -- the third and last site of one gap (B074) (767393d1)
- fix(assay): the suite skips, honestly, when there is no parent repository to read (B063) (e426c29f)
- fix(assay): sweep tests/ pyflakes-clean and widen the gate's lint phase to cover it (B062) (c2d89888)
- fix(assay): parse_attestation catches RecursionError too (B072); sweep finds a third instance, filed B074 (9cd5ef28)
- fix(assay): a severed linked worktree is NAMED, not passed through as git's fatal (B068) (96973575)
- fix(run-gate): estate-wide sweep of environment="host" lanes broken by RG-43 (f62642c6)

### Changed
- merge(assay): B068 + quick-wins -- linked-worktree gap named, 3 RecursionError sites closed, tests/ pyflakes-clean, honest skips outside a repo, crash diagnostics kept (B068/B072/B062/B063/B071/B074) (309bedca)
- Merge remote-tracking branch 'origin/main' (cafbb8a5)
- Merge remote-tracking branch 'origin/main' into debian-install-update (2161b7d3)
- Merge remote-tracking branch 'origin/main' into debian-install-update (6aa14599)
- chore(assay): sync worktree to origin/main (assay-v2.4.2) (276c1912)

### Documentation
- docs(assay): fix-verification -- ACCEPT, the review blocker is discharged (1a494e83)
- docs(assay): gate re-run GREEN at 001a1f24 after the review-blocker fix (12b4a3ed)
- docs(assay): record the retracted sweep, item 7, and the re-measured B063 numbers (001a1f24)
- docs(assay): adversarial review round 1 -- ACCEPT-conditional, one blocker on B072's sweep record (7ec114c6)
- docs(assay): Wave (B068+quickwins) controller log -- QW-R2/QW-R3, review dispatched (83d5ebda)
- docs(assay): add B074 as wave item 6; gate re-run GREEN at 767393d1 (7bcf089a)
- docs(assay): B068 quick-wins wave -- implementer LOG and REPORT; gate GREEN at b12ec9f2 (95177803)
- docs(backlog): B074 — a whole-target judge cannot grade deployed library code under a tests/ segment (5f17c60b)
- docs(assay): Wave (B068+quickwins) dispatched -- wave prompt + controller log (a78d0280)
- docs(assay/backlog): B073 -- per-language live test progress adapter, filed only (faaa49c2)
- docs(assay/backlog): B072 -- attestation.py has the identical uncaught-RecursionError gap adjudication.py had before f0126b35 (3dd08b12)
- docs(assay/backlog): B071 -- R2 mutation candidate stdout/stderr computed then discarded (9862f96e)
- docs: estate-wide assay live-install policy for in-repo consumers; fix debian-install-v2 README link (44664150)

## [5.0.0] - 2026-09-03
<!-- cmru: generated -->
<!-- cmru: source-end=d761838df269c6ce8d8bb2bb9d1ee12c963e3065 -->

### Added
- feat(assay): B004, the whole carve -- adjudicated image provenance (A-442) (d9fc22eb)
- feat(assay): a canary declares SEVERAL probes, in order, with a stated aggregation (B007, A-440) (d30b313b)
- feat(assay): a refusal's own sentence reaches the wire -- claim.detail's producers (B053, A-439) (d0e212e2)
- feat(assay): non-repudiation tier three -- an ingested report's source must be the commit's own bytes (B052, A-438) (83c31f18)
- feat(assay): judgment.r2.fail_under becomes a floor that is TAKEN (B050, A-436) (962211cd)
- feat(assay)!: verdict schema v9 -> v10 -- the integrity cut (B050/B053/B004/B007/F015) (b2fd09f3)
- feat(assay): the gate's own assay run carries --resume --progress (A-429); phase-2 design rows A-427/A-428; file B064 (f254b702)

### Fixed
- fix(assay): adjudication.py's json.loads catches RecursionError too (R-2 round-2 finding) (f0126b35)
- fix(assay): verify.py checks the budget_exhausted bookkeeping member (R-2 SF-1) (78a786fc)
- fix(assay): the last silent terminal in runner.py announces (DA-R15/SF-6, A-426) (b69a9248)
- fix(assay): bound the LANE_TIMEOUT commit-label read by a documented grace (DA-R13, A-425) (ba2f1133)
- fix(assay): R-1 round 1's fix package -- both blockers and all five should-fixes (A-418..A-424) (8895ffbf)
- fix(assay): the registered gate lints its own source, from its own hash-bound closure (B024, A-417) (7c9e8dd1)
- fix(assay): the canary side-run resolves infrastructure; B029's premise corrected by measurement (B029, A-416) (81228b25)
- fix(assay): a lane that runs out of time writes its verdict, and a timeout is never called GIT_FAILED (B028, A-415) (dd8f4d2c)
- fix(assay): the last six silent refusals speak, and a superseded one stops (B053, A-414) (21bdf19d)
- fix(assay): the release builder writes nothing outside --outdir; three rulings recorded (B060, B056, B055, B009) (c80b3452)
- fix(assay): a self-contradictory istanbul branchMap is one file's defect, not the verdict's (B054, A-410) (c37ca3fb)
- fix(assay): every refusal says WHY, once, through one emitter (B053 a+b, A-409) (440d5da9)
- fix(assay): a replaced output directory is named, not read as EMPTY_COVERAGE (B049, A-408) (3b2b8e62)

### Changed
- merge(assay): Wave D -- verdict schema v9 -> v10, image-provenance adjudicator (B004); 5.0.0 (d761838d)
- backlog(assay): B068 -- R0/R1 lane GIT_FAILED in a linked-worktree container whose main .git is not mounted (dstdns-filed); wave plan carries it (f6d3a858)
- backlog(run-gate,assay): the progress/re-attach/unbounded-budget pattern as estate default -- RG-35..RG-37, B065..B067 (b57b2d12)
- backlog(assay): B063 -- three test modules git -C PROJECT_ROOT.parent, so the suite cannot run from a copy (e3ae8ada)
- backlog(assay): B024's gate wiring is blocked -- measured, nothing landed (DA-D15) (93188912)

### Documentation
- docs(assay): Wave D R-2 round 2 -- ACCEPT, RecursionError blocker found+fixed (f0126b35) (cfc2ec2c)
- docs(assay): generation 13 verified -- B004 complete, Wave D implementation DONE, DA-R34, R-2 round 2 dispatched (23fe2c98)
- docs(assay): Wave D generation 13 -- B004 complete, gate GREEN on `d9fc22eb` (0c6863ff)
- docs(assay): correct DA-R33 routing -- SF-1 landed by R-2 itself (78a786fc), N-1 append-only via A-443, real generation 13 now messaged (b8ea728a)
- docs(assay): R-2 round 1 ACCEPT-conditional -- DA-R32 (SF-1) / DA-R33 (N-1), routed into generation 13 (4969bbc6)
- docs(assay): Wave D R-2 round 1 review -- ACCEPT-conditional, SF-1 filed (2128e464)
- docs(assay): generation 12 returned -- B007 + migration notes gate-green, DA-R30/DA-R31 ruled (2cadd57a)
- docs(assay): Wave D generation 12 checkpoint -- B007 + migration notes gate-green, BRIEF-12 (a4528144)
- docs(assay): the v9 -> v10 migration notes, and the anchors that now resolve (A-441) (fd489620)
- docs(assay): Wave D generation 11 checkpointed at 97907425 -- B053 verified green; DA-R28 reorders B007 -> migration notes -> B004; generation 12 dispatched (aa3b7b8e)
- docs(assay): Wave D generation 11 checkpoint -- B053 producers gate-green, BRIEF-11 (97907425)
- docs(assay,run-gate): limits reset -- three implementers dispatched in parallel (assay gen 11, run-gate fix successor, E-5 Buildkite seams) (c4cdd5e9)
- docs(assay): Wave D generation 10 checkpointed at 9de276bd -- B051 + B052 verified gate-green; no successor dispatched (session limit) (8e0425f1)
- docs(assay): Wave D generation 10 checkpoint -- B051 + B052 gate-green, BRIEF-10 (9de276bd)
- docs(run-gate): LANE-AUTHORING.md + REMOTE-LANES-BUILDKITE.md -- sibling guides to CONSUMERS; E-5 (remote/async lanes) recorded in the post-v10 wave plan (780f9a98)
- docs(assay): judgment.r2.discarded is DECLARED, NOT VERIFIED (B051, A-437) (5b2730b6)
- docs(assay): Wave D generation 9 returned -- B069 + B050 verified green, B051 blocked; DA-R25..R27; generation 10 dispatched (850a45fe)
- docs(assay): Wave D generation 9 checkpoint -- B069 + B050 gate-green, B051 BLOCKED, BRIEF-9 (1b127356)
- docs(assay): Wave D generation 8 returned -- the v10 cut b2fd09f3 verified green; DA-R22..R24; generation 9 dispatched (9d664b3a)
- docs(assay): Wave D generation 8 checkpoint -- the v10 cut is green, BRIEF-8 (af1df91d)
- docs(run-gate,assay): run-gate resumable-gate wave dispatched (E-1: RG-35/36/32/34 -> 23.4.0); operator rulings D1-D7 accepted, F015 leaves Wave D (DA-R21) (dc6e88c4)
- docs(run-gate,assay): RG-37/RG-38 id swap -- resume-state durability is RG-38, RG-37 is the ciu v8 session's container-derivation row (05e123d3)
- docs(assay,run-gate): wave plan after v10 -- the progress/re-attach/unbounded-budget pattern folded in, sequencing E-1..E-4, decisions D1..D7 (8f2f939f)
- docs(assay): A-434 -- DA-R18 amends A-433, RED_FIRST_UNPROVEN is a judged FAIL (4538bd66)
- docs(assay): Wave D controller log -- generation 7 verified (design complete, B007 measured), DA-R18..DA-R20, generation 8 dispatched for the v10 cut (48c48599)
- docs(assay): Wave D generation 7 checkpoint -- A-430..A-433, B007 measured, BRIEF-7 (0016d6cf)
- docs(assay): the last three phase-2 design rows -- B004, B007 (measured), F015/R4 (A-430..A-433) (26b38cc4)
- docs(assay): Wave D controller log -- generation 6 verified (gate-green on bfb55e3f), DA-R16 F015 = R4, DA-R17 B007 measured first, generation 7 dispatched (6917423d)
- docs(assay): Wave D generation 6 checkpoint -- A-425/A-426/A-429 gate-green on bfb55e3f, BRIEF-6 (ed287d73)
- docs(assay): Wave D controller log -- operator directive on resume/progress handled estate-wide, two items routed to the branch (13df60ec)
- docs(assay): Wave D controller log -- R-1 round 2 ACCEPT-conditional on e3ae8ada, DA-R15 (SF-6 rides with A-425) (72eabede)
- docs(assay): Wave D controller log -- generation 5 verified (fix package gate-green on e3ae8ada), DA-R13/DA-R14, R-1 round 2, generation 6 (4f2ca8e7)
- docs(assay): Wave D generation 5 checkpoint -- R-1's fix package landed and gate-green on e3ae8ada, BRIEF-5 (fb8d03f5)
- docs(assay): R-1 round 1's FINAL report, verbatim (839 lines, superseding the 756-line interim) (e44c1056)
- docs(assay): Wave D controller log -- generation 4 verified (B024 gate-green on 7c9e8dd1), DA-R12, generation 5 dispatched (c35baa9e)
- docs(assay): Wave D generation 4 checkpoint -- B024 landed and gate-green on 7c9e8dd1, R-1 round 1 filed, ciu assets re-captured, BRIEF-4 (efbab2bb)
- docs(assay): Wave D controller log -- R-1 round 1 NOT ACCEPT, rulings DA-R8..DA-R11, fix package routed (c5692c4c)
- docs(assay): Wave D controller log -- second escalation, paused probes killed to stop swap-out (c23a4558)
- docs(assay): Wave D controller log -- load incident escalation, reviewer probes serialized (2268cae4)
- docs(assay): Wave D -- host-load incident recorded, serial-test/one-gate rule added to the wave prompt (92af352f)
- docs(assay): Wave D controller log -- phase 1 complete (gate PASS on 93188912), DA-R7 ruled (B024 lint closure), R-1 and generation 4 dispatched (72bc041f)
- docs(assay): Wave D generation 3 checkpoint -- phase 1 complete, BRIEF-3, green gate on 93188912 (b90ca598)
- docs(assay): Wave D controller log -- generation 2 verified (7/10 phase-1 items, gate PASS on c80b3452), DA-R3..DA-R6 ruled, generation 3 dispatched (ba741c3b)
- docs(assay): Wave D generation 2 checkpoint -- BRIEF-2 and the green gate on c80b3452 (10d9390d)
- docs(assay): Wave D controller log -- generation 1 verified (B049/A-408, gate PASS on 299d18a0), DA-R1/DA-R2 ruled, generation 2 dispatched (602e1930)
- docs(assay): record the green registered gate on 299d18a0 (36ac802c)
- docs(assay): Wave D generation 1 checkpoint -- BRIEF-1 and the gate log (299d18a0)
- docs(assay): Wave D dispatched -- wave prompt (16 rulings, 3 phases, one v10 cut) and controller log (a4a865da)
- docs(assay): Wave C closed -- controller log final entry, DA-R3 note on B053, srdm P14 note (0556d309)

### Testing
- test(assay): a local tripwire for the gate harnesses' contract pins (B069, A-435) (61b8d836)
- test(assay): the gate's assay stubs read --verdict-json from argv, not $5 (A-429 follow-up) (bfb55e3f)

## [4.1.0] - 2026-09-02
<!-- cmru: generated -->
<!-- cmru: source-end=1e80268181516b9a6ad83a63b8e71a5f9908c3c5 -->

### Added
- feat(assay): derive a Go lane's module path from its own go.mod (B057, A-404) (4b5e7707)
- feat(assay): helpers[] gets its first producer, and its real-toolchain proof (B047 item 5) (77d9d6b9)
- feat(assay): register the Go adapter at R1, and open the go-cover producer vocabulary (367bbdf5)
- feat(assay): wire the Go statement-attribution chain end to end (c85c703a)
- feat(assay): declare the Go helper as package data, and retract my own blocker claim (428f69e2)
- feat(assay): keep Go block extents and correct them (A-239 items 1+3) (fe9aaf7c)
- feat(assay): the Go statement-position oracle (B047 item 1, A-217) (271af037)

### Fixed
- fix(assay): A-407 -- drop an orphaned helper where the payload went (0fb6fb94)
- fix(assay): BLOCKER 1 (A-405) and DA-R1 (A-406), with should-fixes 4, 5, 6, 7 (4c3e83f4)
- fix(assay): should-fix 1 -- restore a CLI test of the unknown-language branch (bdbb2557)
- fix(assay): should-fix 2 -- three go.mod divergences from the real parser (7cda9d11)
- fix(assay): BLOCKER 2 -- registry.py's two stale docstring facts (4c876306)
- fix(assay): B061 -- the statement join kept only the LAST record for a repeated block, so covered code reported as uncovered (875382d2)
- fix(assay): F008-A4 -- the Go coverage fixtures are real toolchain output, and their expectations are the oracle's (394c6cc2)
- fix(assay): reach the Go oracle from the shipped zipapp (A-403) (8d7f8740)

### Changed
- merge(assay): Wave C -- Go at R1, statement-granular, through the shipped zipapp (1e802681)
- chore(assay): renumber Wave C backlog ids B053-B058 -> B055-B060 (main's B053/B054 landed first) (e7eb5241)
- backlog(assay): file B053 (ERROR verdict messages never surfaced) + B054 (never-executed file's istanbul quirk refuses the whole verdict) (a050a467)

### Documentation
- docs(assay): Wave C review round 3 -- reviewer's report, verbatim (5091a413)
- docs(assay): Wave C controller log -- generation 8 verified (gate run 12 PASS on 99d2a443), round 3 sent to the reviewer (7288b3dc)
- docs(assay): correct this generation's own claim about its mutation probes (4889b742)
- docs(assay): Wave C generation 8 -- gate run 12 PASS on 99d2a443 (e1d8128f)
- docs(assay): Wave C generation 8 -- REPORT sections 50-53 (494c8ee2)
- docs(assay): SF-R2-3 -- CONSUMERS' Go refusals say what a consumer sees (74c64858)
- docs(assay): Wave C review round 2 -- reviewer's report, verbatim (71a59967)
- docs(assay): Wave C controller log -- review round 2 NOT ACCEPT (one pre-existing blocker, fix proven), DA-R3 ruled, final fix round dispatched (12e028c7)
- docs(assay): Wave C controller log -- fix generation verified (gate run 11), reviewer resumed for round 2 (d71e0a0e)
- docs(assay): Wave C generation 7 -- gate run 11 PASS on 4c3e83f4 (1d464fc4)
- docs(assay): Wave C review round 1 -- reviewer's report, verbatim (210812f6)
- docs(assay): Wave C controller log -- review round 1 ACCEPT-conditional, DA-R1/DA-R2 ruled, fix generation dispatched (5b6f77cc)
- docs(assay): Wave C controller log -- generation 6 verified, scope complete (F008 shipped, M6 done), reviewer dispatched (a74bc6f6)
- docs(assay): Wave C generation 6 -- BRIEF-7, gate run 10 PASS on 3355d238 (d938ab8c)
- docs(assay): F008-A5 -- the srdm qualification ran; F008 is shipped, M6 is done (3355d238)
- docs(assay): Wave C controller log -- generation 5 verified (A-404 landed, F008-A3 proven), DA-9 lane shape, generation 6 dispatched (53eba55b)
- docs(assay): Wave C generation 5 -- gate run 9 verdict for dd1e2c46 (86b4efae)
- docs(assay): fold in main's B053, tick F008-A3, and BRIEF-6 (dd1e2c46)
- docs(assay,srdm): B053 corroboration note, Wave C id-collision ruling, srdm pointer corrected (173eda68)
- docs(assay): Wave C generation 5 -- A-404's record, B057 closed, B058 filed (1885d64e)
- docs(assay): Wave C controller log -- generation 4 checkpoint verified, DA-8 ruled (derive the Go module path from go.mod) (3a95459e)
- docs(assay): Wave C generation 4 checkpoint -- BRIEF-5, and the gate verdict for 9714361c (524dd16c)
- docs(assay): file B057 and decision ask DA-8 -- a CLI Go lane cannot resolve its own coverage keys (854d20c3)
- docs(assay): reword F008-A5, and record the in-image harness ruling (A-401, A-402) (2f0cd223)
- docs(assay,srdm): Wave C controller log -- 2026-09-01 assessment, DA-4..DA-7, generation 4 rulings (237b9585)
- docs(assay): Wave C checkpoint 4 -- gate verdict for 91b05186 (4cff97bc)
- docs(assay): Wave C controller log -- session checkpoint, gate green on 91b05186 (ce08d077)
- docs(assay): Wave C controller log -- goal cleared, closing out the last in-flight gate (4ad164da)
- docs(assay): Wave C generation 3 continuation brief (BRIEF-4) (91b05186)
- docs(assay): Wave C controller log -- checkpoint 3, gate green, DA-3 resolved (a259bc98)
- docs(assay): Wave C checkpoint 3 -- gate verdict for c85c703a (4a326ddc)
- docs(assay): Wave C controller log -- generation 2 implementer dispatched (055115ba)
- docs(assay): Wave C controller log -- checkpoint 2, dispatching fresh successor (ddbcf9af)
- docs(assay): Wave C checkpoint 2 -- gate verdict for 428f69e2 (335636b4)
- docs(assay): Wave C controller log -- gate PASS, self-correcting the packaging call (a80832c0)
- docs(assay): Wave C controller log -- checkpoint 1, both decision asks resolved (8fd9dd68)
- docs(assay): Wave C checkpoint 1 -- LOG/REPORT/BRIEF, and file B053 (4408622b)
- docs(assay): Wave C controller log -- created, implementer dispatched (205b0cd2)
- docs(assay): Wave C dispatch plan -- the P27 re-carve, scoped to F008-A3/A4/A5 (25b1f7fb)
- docs(assay): Wave B controller log -- Wave C pre-dispatch research dispatched (106aea3a)
- docs(assay): Wave B controller log -- release published, deployed, dstdns notified (97d4b409)

### Testing
- test(assay): A-407's control -- a judged R1 lane KEEPS its helper (99d2a443)
- test(assay): SF-R2-1/SF-R2-2 -- kill the two surviving A-405 mutants (ba09eb61)
- test(assay): the Go qualification driver resolves judge provenance, as cmd_run does (9714361c)

## [4.0.0] - 2026-08-31
<!-- cmru: generated -->
<!-- cmru: source-end=12234a9742066ed3b622af7946c74fe53e66899d -->

### Added
- feat(assay): B046 -- R2 by evidence ingestion, and javascript at R2 (d0aab6fd)
- feat(assay): B041(b) -- isolation.link_paths, with the teardown canary (9bb52280)
- feat(assay): B043 -- a lane-level cwd, honoured at every execution site (143e927e)
- feat(assay)!: verdict schema v8 -> v9 -- the producer cut (B045/B046/B043/B041(b)) (af14021f)
- feat(assay): B045 (2/2 non-schema) -- real branch arcs under a declared istanbul producer, and the type-only lexer (B038 a+b) (cc4e955f)
- feat(assay): B045 (1/2) -- the coverage PRODUCER as a declared, per-format, closed fact (fac1b73b)

### Fixed
- fix(assay): the raw verifier's three missing ORDER checks and its unclosed producer vocabulary; file B051 (4780c4ba)
- fix(assay): the report-schema major pin admits an unmeasured major; B037 docstring is stale (9848d5ca)
- fix(assay): BLOCKER -- cwd x link_paths composed into a snapshot escape (52b1f86b)

### Changed
- merge(assay): Wave B -- producer wave, verdict schema v8->v9 (B045/B046/B043/B041(b)) (5692ad37)
- backlog(assay): file B052 -- an ingested report's `source` is never checked against the snapshot's committed bytes (c1176bd0)

### Documentation
- docs(assay): Wave B controller log -- merged to main, starting release (12234a97)
- docs(assay): B037's ruling is made -- the second copy of the stale claim, in generate_mutation_sites' own docstring (7263716f)
- docs(assay): Wave B controller log -- fix-verification ACCEPT (d3c194be)
- docs(assay): Wave B controller log -- fix-verification round 2 interim (168b4445)
- docs(assay): Wave B controller log -- fix round 1 complete and green (bcc9335b)
- docs(assay): fix round 1 -- the rewritten gate record, and REPORT section 15 (05947625)
- docs(assay): Wave B controller log -- fix round 1 status, B051 bookkeeping gap (b62e9ec1)
- docs(assay): Wave B controller log -- review round 1 complete verdict (58bb314b)
- docs(assay): Wave B controller log -- review round 1, ACCEPT-conditional (85e90140)
- docs(assay): Wave B controller log -- implementation complete, gate green (a1d1dec3)
- docs(assay): the Wave B gate transcript (a4bf1bc3)
- docs(assay): the Wave B report (1a783f3e)
- docs(assay): Wave B controller log -- checkpoint 3, schema cut landed (624673db)
- docs(assay): Wave B checkpoint 3 -- continuation brief for the post-schema-cut half (f620c97b)
- docs(assay): Wave B controller log -- checkpoint 2, endorse required-fields fork (25d02d94)
- docs(assay): Wave B checkpoint 2 -- continuation brief + LOG entry for cc4e955f (b1a2f0e9)
- docs(assay): Wave B controller log -- checkpoint 1, dispatching generation 2 (a6e6ebe6)
- docs(assay): Wave B checkpoint 1 -- continuation brief (b85d3a6e)
- docs(assay): Wave B controller log -- report-vs-pause operating rule (c36a06a5)
- docs(assay): Wave A shipped status + operator ruling on B/C sequencing (76de935f)

### Testing
- test(assay): W5 -- the v9 frozen drift-guard generation, and the gate wiring that demotes W4 (1577fa45)
- test(assay): commit a REAL StrykerJS mutation-testing-report-schema artifact (B046 evidence) (384f3c0f)

## [3.2.0] - 2026-08-30
<!-- cmru: generated -->
<!-- cmru: source-end=71ddc7d952720ea2cf1d0e2dcb56ddf2489f01e5 -->

### Added
- feat(assay): B044 -- `assay lanes --json`, a machine-readable lane inventory (04ad5688)

### Fixed
- fix(assay): list JavaScript R1 in `assay run`'s own help/docstring (64e9382a)
- fix(assay): B039/B047-4 -- one shared classified-line ceiling for every expanding coverage parser (1eeab9db)

### Changed
- merge(assay): Wave A -- JS consumer wave (B044/B042/B041(a,c)/B039/B047-4/B048) (71ddc7d9)
- backlog(assay): Wave A -- file B049, record A-347..A-350, tick acceptance boxes (917c1e92)
- backlog(run-gate,ciu,assay): RG-25/RG-26 -- backport ciu CIU-72 (b)/(c) to the current gate; CIU-73 needs no code (b2884e76)
- backlog(assay,ciu): 3.1.0 design review -- file B041-B048, resolve B037, rule the v9 producer wave; CIU-72/73 (8b196f0b)

### Documentation
- docs(assay): commit the confirming registered-gate transcript (fix commits) (70bd6775)
- docs(assay): Wave A REPORT/LOG -- record review round 1 verdict and fixes (cfe512a8)
- docs(assay): Wave A review round 1 -- fix 3 blockers + 6 should-fixes (efb825bc)
- docs(assay): the gate transcript, and the REPORT's final gate section (225dd6ad)
- docs(assay): commit the qualification transcript (renamed past *.log gitignore) (e9424676)
- docs(assay): Wave A REPORT, and LOG entries for the housekeeping commits (8353ff25)
- docs(assay): fix a dangling "see the qualification harness below" reference (4a70e09e)
- docs(assay): Wave A commit LOG (4a4056b6)
- docs(assay): B041(a)/B042/B044/B048/B049 -- README and CONSUMERS updates (5bd20c71)
- docs(assay): PROVENANCE entries for the c8 and vite-plugin-istanbul artifacts (28b39344)

### Testing
- test(assay): B044 golden coverage for env_required/environment_command/infrastructure_facts (15e24ffa)
- test(assay): B041(c) -- real Vitest qualification through the real assay CLI (0ea21a05)
- test(assay): B048 -- a real `vite-plugin-istanbul` artifact proves original src/*.ts(x) keys (0fbe1261)
- test(assay): B042 item 2 -- measure `c8`'s v8-to-istanbul remapper against the same defect probe (5e347d04)

## [3.1.0] - 2026-08-30
<!-- cmru: generated -->
<!-- cmru: source-end=c0b0e18225935138628099d44f23e93d5f5e7f49 -->

### Added
- feat(assay): a JavaScript/TypeScript adapter, registered at R1 (B036) (26c92be9)
- feat(assay): coverage-istanbul-json, a fifth coverage format (B036) (d019b624)

### Changed
- merge(assay): bring feature/assay-b036-js-adapter up to date with main (B018/B019/B035 v8 + B037 ruling) before landing (408c3d57)
- backlog(assay): rule B037's native-vs-evidence-ingestion fork -- Stryker Mutator (b0bef83a)

### Documentation
- docs(assay): B036/A-346 -- fix "written to FAIL if fixed" overreach (round-2 nit) (e580de02)
- docs(assay): B036 report -- round-2 registered gate transcript, exit 0 (B036) (3a677f95)
- docs(assay): B036 report -- round-2 response, and commit the review it answers (B036) (d8b54de8)
- docs(assay): rule @vitest/coverage-v8 unsafe for judged lanes (A-346, B040) (0e2f111b)
- docs(assay): correct three overstated claims in the JS adapter's own source (B036) (14b5c47e)
- docs(assay): correct the phase-marker count in the B036 report (371a4f7b)
- docs(assay): record the registered gate transcript for B036 (95a83968)
- docs(assay): B036 implementation report (8aa62c62)
- docs(assay): document the javascript language and istanbul format (B036) (53dca7d5)

### Testing
- test(assay): pin the v8 provider defect and replace the vacuous span pin (B036) (c115a107)
- test(assay): real fixtures for the v8 provider defect and the canary (B036) (6aa8e08b)
- test(assay): real vitest coverage fixtures for both providers (B036) (e2395b66)

## [3.0.0] - 2026-08-30
<!-- cmru: generated -->
<!-- cmru: source-end=b6aca39de509ab188148c149d352a74401d09fa0 -->

### Added
- feat(assay)!: drop the withdrawn operator spellings at the v8 cut (A-331) (74c89475)
- feat(assay): judge provenance, request-supplied base, r2 judging scope (B018/B019/B035) (86ceb527)

### Fixed
- fix(assay): round-2 review remediation -- retract two false root causes, fix the diagnostic properly (A-334) (652962af)
- fix(assay): round-1 review remediation -- M1/M2/M3 + m1..m8, N1/N3/N6 (A-332/A-333) (0fad7842)
- fix(assay): name the dirtying paths when the self-hosted lane goes DIRTY_TREE (28d6e41d)

### Changed
- merge(assay): B018/B019/B035 -- judge provenance, request-supplied base, r2 judging scope (v7->v8) (b6aca39d)
- backlog(assay): B036/B037 -- JS/TS language adapter for dstdns's React UI (62fe368f)

### Documentation
- docs(assay): round-3 review polish, release housekeeping, migration notes (B018/B019/B035) (feff8948)
- docs(assay): make the report's gate invariant self-checking, not self-dating (ea6c2daa)
- docs(assay): report section 9 -- round-2 outcome and the retractions (ba62cd54)
- docs(assay): correct the changed-file count (91 -> 92) (c27273af)
- docs(assay): point the report's gate invariant at the remediation commit (e8990bf5)
- docs(assay): report section 8 -- round-1 review outcome and the re-run gate (15dea56d)
- docs(assay): state the gate coverage as an invariant, not a hash that goes stale (6b40e3ad)
- docs(assay): B017 recurrence 3 resolved upstream; record the second green gate (9c39e271)
- docs(assay): state which commit the gate judged, and prove the gap is prose (0a315100)
- docs(assay): final gate transcript at 745ac377 and complete the commit table (7515c57d)
- docs(assay): wave report for B018/B019/B035 with the real gate transcript (ef3a6930)
- docs(assay): B017 -- third recurrence, first inside vbpub's own worktree (97a82a1f)
- docs(assay): record A-327..A-331 and document the v8 contract (B018/B019/B035) (b72a3c5b)
- docs(assay): B017 -- second recurrence of the untracked CIU render-input class (45755014)

### Testing
- test(assay): prove the zipapp provenance branch against a real .pyz (B018) (745ac377)
- test(assay): cover B018 provenance, B019 base delegation, and the v8 vocabularies (f7450b0a)

## [2.4.2] - 2026-08-26
<!-- cmru: generated -->
<!-- cmru: source-end=fd6cbb5fafcec4255f2d9b74d098fc559ab9957d -->

### Fixed
- fix(assay): B033/B034 round-2 review fixes (blocker + findings 2, 3, 5) (a667862c)
- fix(assay): B033 whole-target scope + B034 operator withdrawal (A-325, A-326) (6e0dca84)

### Documentation
- docs(assay): record the second round-2 gate run, at the actual branch tip (5fe87fa2)
- docs(assay): round-2 notes in the LOG and REPORT, with the re-run gate (a72f0d72)
- docs(assay): state B033(a)'s verifier-weakening cost outright (round-2 finding 4) (6eb0f925)
- docs(assay): complete the B033/B034 LOG (entries for the three doc commits) (f2283598)
- docs(assay): fill in the B033/B034 registered-gate transcript (green at 40127f76) (b3648130)
- docs(assay): say in the SQL consumer section how a whole-target SQL lane differs (40127f76)
- docs(assay): B033/B034 LOG, and correct README's "which question R1 asks" (949cac2f)
- docs(assay): record A-325/A-326, correct B015, file B035, update consumer docs (1fedb8fa)

## [2.4.1] - 2026-08-26
<!-- cmru: generated -->
<!-- cmru: source-end=d0d2f25bb1978b729cceba76e59d7052021e691d -->

### Fixed
- fix(assay): round-2 review fixes -- honest probe-timeout bound, honest --progress refusal (B031/B032) (3f47d5fa)
- fix(assay): guard A-320's candidate_ids producer against an empty shard (d58265bc)
- fix(assay): B031/B032 -- opt-in progress artifact, registered verify fields, honest probe refusals (A-320..A-323) (ae09425d)
- fix(assay): B030 -- assay plan discovers against the real project root (A-319) (6a0f9a04)

### Documentation
- docs(assay): fill in the B030-B032 round-2 gate transcript (registered gate green) (775d44cb)
- docs(assay): B030-B032 round-2 LOG and REPORT (235a6f2e)
- docs(assay): round-2 review bookkeeping -- tick B030/B031/B032 acceptance boxes, restate A-320's no-bump argument, CHANGES.md (D1) (7cf34c2f)
- docs(assay): fill in the B030-B032 gate transcript (registered gate green) (fcdfde92)
- docs(assay): B030-B032 remediation LOG and REPORT (0e6cab39)
- docs(assay): file the 2.1.0->2.3.0 review-gap audit and its backlog (B030-B034, RG-23) (142143a4)

## [2.4.0] - 2026-08-25
<!-- cmru: generated -->
<!-- cmru: source-end=f0f063e642abb88dc7d349b93d373029f42f25c1 -->

### Added
- feat(assay): inject declared infrastructure facts before lane execution (11b20645)
- feat(assay): add mutation resume, deterministic sharding, merge proof (7a4f6333)

### Fixed
- fix(assay): assay.verify never learned base_resolution/env_effective_incomplete (f0f063e6)
- fix(assay): re-witness the W2 locked v7 schema drift-guard (c31ffd12)
- fix(assay): stabilization wave GO fold-ins — positive probe test + docstring fix (21205b78)
- fix(assay): stabilization wave round 2 — close review findings on e2169d46 (b97f3aaf)
- fix(assay): stabilization wave — B008, B021, B022, B024, B025, B026, B027 (e2169d46)
- fix(assay): close N-6 — cli.py's refuse_lane sites also needed infrastructure forwarding (869235a8)
- fix(assay): round-3 remediation — close N-1..N-4 and a merge-proof gap from round-2 review (45ea7d0b)
- fix(assay): remediate B012/B013/B016/B017 defects found by independent adversarial review (7941fdcb)
- fix(assay): prove every snapshot manifest leaf before yield (00da6510)
- fix(assay): honor standard excludes without masking tracked dirt (18debcae)

### Changed
- backlog(assay): B008 second reproduction — also collapses R2 mutation lanes (9328f69f)
- backlog(assay): B017 new reproduction — dirty_paths() false-positive on every ciu worktree (2669ef9d)
- backlog(assay): B017 — dirty_paths uses narrow exclude flag, forcing brittle consumer patterns (6d1eea84)

### Documentation
- docs(backlog): B027 — mutant-timeout crash in execute_plan's _bounded_tail (0ab258f5)
- docs(assay): resolve the new B017 worktree-dirty reproduction — no assay bug (6c28153c)
- docs(assay): fix A-298 round-label slip, note the untested LANE_TIMEOUT forward (6e8a51fb)
- docs(assay): file CIU V8 preparation backlog B018-B020 (4644a464)
- docs(assay): file B016 — snapshot omits source files when __pycache__ exists (acc82d86)

## [2.3.0] - 2026-08-24
<!-- cmru: generated -->
<!-- cmru: source-end=ab87caade1dfb8ebfbe1002db493b41d9a51f555 -->

### Added
- feat(assay): W2 verdict schema v7 successors (f3ce3d0a)
- feat(assay): B015 semantic Python mutation operators (126ef577)
- feat(assay): B014 bounded command output tails (37462618)

### Fixed
- fix(assay): align P25 oracle tests with v7 sentinels (ab87caad)
- fix(assay): normalize P25 runtime identities to literal sentinels (7a926ebe)
- fix(assay): use v7 P25 template in normalization negatives (d6708836)
- fix(assay): pin P25 qualification to the v7 contract (f8178d9b)
- fix(assay): omit runtime tails in P25 v7 templates (9c7bfa88)
- fix(assay): require judgment delta in source-root decoy oracle (9e94a0f8)
- fix(assay): treat judgment-only decoy delta as no root discrimination (50d34711)
- fix(assay): ignore runtime tails in source-root decoy discrimination (291f81d3)
- fix(assay): normalize B014 diagnostic tails in P25 comparisons (615a924e)
- fix(assay): point P25 Topos qualification at v7 templates (3d53847d)
- fix(assay): distinguish captured timeout tails from no-process timeouts (ebdd8f6c)
- fix(assay): keep pre-command budget fixture tail-free (46f1368d)
- fix(assay): align runner fixtures and SQL witness with v7 (b6d9615c)
- fix(assay): W2 gate and v7 test migrations (6b777274)
- fix(assay): import sys for W1 hard-cut gate probe (56d6c2c5)

### Changed
- chore(assay): name differing fields in template qualification (ae54e8cf)
- chore(assay): drop dead runtime-field guard in decoy oracle (893af414)
- Merge branch 'feature/assay-B015-semantic-python-operators': B015 semantic Python mutation operators (6324548d)
- chore(assay): gate v6 locked successors for the v7 hard cut (ee6d9cb1)
- Merge branch 'main' into run-gate-rg-sweep (72cc1f47)
- run-gate RG-2: validate-pointers verb + estate pointer↔lane linkage tests (7e5612c1)

### Documentation
- docs(assay): B013 update — schema-wrapper lanes with sibling runners hit same isolation wall (7c56fa8c)
- docs(assay): clarify B015 is independent of candidate budgets (5cc36a26)
- docs(assay): file B015 UUID/enum operator gap (4819cf8b)
- docs(assay): reconcile shipped M4/M5 product statuses (d2769483)
- docs(run-gate): RG-13 adoption hygiene + estate budget↔timeout sweep (df5c9c10)

### Testing
- test(assay): make correct-root decoy control fail loudly (ef3eabfe)
- test(assay): relax decoy oracle message after tail normalization (823a1741)
- test(assay): update wrong-root decoy oracle for B014 normalization (13247f7b)

## [2.2.0] - 2026-08-24
<!-- cmru: generated -->
<!-- cmru: source-end=f64307a9bd02e6ae2d9918bb54fa4fad35c7b0a5 -->

### Added
- feat(assay): B010/B012 preflight and mutation observability with review fixes (8a2a4731)
- feat(gates): whole-target SQL mutation targets and declared env forwarding (ba8908d6)

### Changed
- backlog: file run-gate adversarial-review findings — RG-1..14 (new backlog), cmru KI-19 (mutation skip emits no evidence), assay B011 (stale cross-tool wiring example) (75593bcc)
- run-gate: estate-wide adoption as SSOT test definition (CIU-40 adoption half) (4c6eb2b6)
- backlog(ciu,assay): CIU-41..43 + assay B010 — four upstream findings from dstdns P111's Mode-B live pass (7f64090c)
- run-gate-project: README (design authority) + CONSUMERS (adoption guide) + HANDOFF-P01 (build + ciu first adoption) — estate D-110/D-111+amendment (647364ab)
- backlog: CIU-40 + assay B009 refined per D-111 (run-gate.py + gates.toml, one parser, orchestration/judgment split) (910d8b8e)
- backlog: assay B009 (assay.toml role docs + image-baked distribution) + ciu CIU-40 (run-gate.sh + de-vendor) per estate D-110 (e9bd9b27)
- backlog(assay): B008 — R1 base resolves to first-parent on merge-commit HEADs, silently narrowing the changed-line floor (measured, ciu gate) (f0d6f858)
- ciu+assay: sync main to the worktree branch's resolved config-wave docs (backlog with CIU-39 renumber, brief rev 2, re-frozen handoffs); assay provenance refs CIU-28 -> CIU-39 (d3f80b9c)
- assay: wave 3 complete -- W3-RESUME is the standing successor brief (e0462ebe)
- backlog(assay): correct B001 and B004's frontmatter rows (3bf9e571)

### Documentation
- docs(assay): document and disposition B010/B011/B012 (f64307a9)
- docs(backlog): file B014 bounded subprocess output capture on failure (93f0eae1)
- docs(backlog): file B013 SQL infrastructure injection requirement (c057199c)
- docs(backlog): file B012 mutation execution requirements (ab4a75d7)
- docs(estate+assay): two general hazards, and why the rigor levels differ (4ec6437a)
- docs(assay): consumer practices, and reconcile B002/B003 as COMPLETE (273ba944)

### Testing
- test(assay): self-hosting cgroup-wiring meta-test reads the SSOT run-gate.toml lane, not the trove pointer argv (91959b3a)
- test(assay): gate-pointer meta-test asserts the run-gate SSOT chain — trove pointer → host lane → self-hosting driver; driver safety assertions unchanged (e1c8cfd2)

## [2.1.0] - 2026-08-18
<!-- cmru: generated -->
<!-- cmru: source-end=52534ef7e78d5c113c7873db5e8dc8f2940542d6 -->

### Added
- feat(assay): P34 W9 -- real-PostgreSQL qualification at a pinned dstdns revision (746a24b5)
- feat(assay): P34 W5+W6 -- classification, artifact plumbing, CLI wiring (2c1a57cc)
- feat(assay): P34 W3+W4 -- the external-tool preflight and the config surface (67e396bf)
- feat(assay): P34 W1+W2 -- the DDL lexer and the SQL adapter (fbb5e15b)

### Fixed
- fix(assay): wave 1's release embargo could not survive its own success (A-278) (9bd0cf72)

### Changed
- merge(assay): wave 3 -- P34/B001 the source-oriented SQL/DDL adapter (W0-W8) (ccf9ca55)
- evidence(assay): freeze the A-279 ordering pair; rule A-287, A-288 (545d5213)
- decide(assay): A-279..A-283 -- the P34 carve corrections, ruled (9a5b68d5)
- review(assay): W3 -- adversarial review of the P34 carve (5 blocking) (d7a78a60)
- carve(assay): W3 -- P34/B001 source-oriented SQL/DDL adapter (cdd16adc)
- assay: wave 2 complete -- nothing to release, and why that is the right call (f6c7196b)
- disposition(assay): B004 deferred (A-275/A-276); A-270 finds its first defect (A-277) (a86d70b5)
- review(assay): B004 carve -- READY WITH CORRECTIONS, defer implementation (1237a39f)
- carve(assay): B004 provenance-verified -- and it is blocked twice (5a14d70c)
- backlog(assay): B007 has no v7 partner, so wave 2 and 3 go first (ca63c8cc)
- assay: wave 1 complete -- assay-v2.0.0 released, .pyz verified, dstdns notified (611279c2)

### Documentation
- docs(assay): P34 W7+W8 -- the sixth derived vocabulary and the SQL documentation (7d4ad61d)

## [2.0.0] - 2026-08-17
<!-- cmru: generated -->
<!-- cmru: source-end=5460d9371cb11b4b80dbe8b0ea920c72b29cda83 -->

### Added
- feat(assay): B006(b) -- create the coverage artifact's missing parent inside the snapshot only (7e869e71)
- feat(assay): B006(a) WI-3 -- coverage-artifact/omission collision and the embargo (7d2da7f3)
- feat(assay): B006(a) WI-2 -- P22 exact unsafe-symlink omissions (57d620d7)
- feat(assay): lane schema v2 -- IsolationConfig and the R0/R1+ isolation conditional (c56a13ea)

### Fixed
- fix(assay): finish the P25 harness's v6 migration and split its v1/v2 lanes (3da074ec)
- fix(assay): withdraw coverage.py branch-summary cross-check (A-272) (4894bae6)
- fix(assay): R1 never worked for a nested project -- reconcile the key spaces (d547c75a)
- fix(assay): W1-WI5 report -- correct §7 with the real O7 command output (bb5153c6)

### Changed
- merge(assay): wave 1 -- B005 whole-target judge, B006 monorepo snapshots, v6 (e7e2c616)
- assay: record the gate green on the branch, and CMRU's real R1/R2/R3 claims (000ae29a)
- assay: re-witness P25's two v6 templates from a real run (A-274) (d355a434)
- assay: rule A-274 -- the migration needed a fifth bucket, RE-WITNESS (b0aa10fb)
- assay: rule A-273 -- correct A-263's percentage claim, do not chase the number (dd03dea6)
- assay: rule A-272 -- the branch-summary cross-check refuses real coverage.py (662f288b)
- assay: record the three release blockers the acceptance test found (2cffc884)
- assay(B006a): WI-5 CMRU qualification harness -- lands the proof, finds a real R1 defect (cd83ae8d)
- backlog(assay): add B007's frontmatter row to match its body (ee88ca23)
- assay: wave-1 item 5 -- README/DESIGN-GUIDE/CONSUMERS for B005+B006, and the three A-270 checks (f0e391cd)
- assay: discharge the B005 end-to-end proof through the real CLI (3328a01f)
- assay: bring the wave state current, and sequence B007 after the release (29ce78b0)
- backlog(assay): B007 -- multi-target R3 canary, assessed and deferred to v7 (b869db79)
- assay: rule A-271 -- the two path grammars differ on purpose (9cb0e310)
- assay: verify the v6 cut, and close section 5's self-contradiction (3149d822)
- fixup(assay wave-1): classify the v6 successor suite in the migration script (507ca1c7)
- assay: wave-1 branch coverage, whole-target judge, verdict schema v6 (71d98965)
- assay: record wave state -- B006 is built, the v6 cut is dispatched (dae5b7c7)
- assay+estate: rule A-270 -- user-facing docs merge with the change (8269fe5d)
- assay: widen the documentation work item -- the plan missed both user docs (66382ab5)
- assay: controller's independent verification of WI-3 (678f93fc)
- assay: sweep the wave contract for surviving withdrawn-design instructions (1b563dea)
- assay: correct the one B006(b) sentence that still named the withdrawn scope (80de2a6c)
- assay: verify WI-2 against the real substrate, and remove one dead branch (88f24a85)
- assay: controller's independent verification of WI-1 (f76a3f32)
- assay: measure the B006(a) carve's open M20 — CMRU in tester-unified (75d50a7e)
- assay: rule A-269 and kill the superseded B006(a) design in place (c74dce86)
- assay: B006(a) is unblocked — record the recarve as the live state (5d6d525c)
- assay: fold review round 1 into the B006(a) carve, body first (3d745924)
- assay: independent review of the B006(a) recarve — READY WITH CORRECTIONS (c313589b)
- assay: recarve B006(a) as unsafe-symlink omission, not a project boundary (d3173e61)
- assay: stop B006(a) at the review budget, correct two stale decision rows (c3b00729)
- assay: fold round 2-of-3's nine blocking findings into section 1 (2f9495b5)
- assay: dispatch review round 2-of-3 on the revised section 1 (18b08fc5)
- assay: make notifying dstdns part of the release step, not an afterthought (465393d3)
- assay: take round 3's eight blocking findings as decisions, and widen the wave (d57cb2f1)
- assay: WI-3 verified, and B006(a) stopped at the 3-round review cap (7835ed8c)
- coverage(parsers): wire branch arcs into all four formats (wave-1 S3.1a/S3.3) (bd99bb7a)
- coverage(model): add BranchCoverage and FileCoverage.branches (wave-1 S3.1/S3.2) (759bea03)
- assay: add the wave-1 resume point (172f1550)
- assay: stop claiming a sandbox the substrate cannot deliver (A-267) (0a96dc7e)
- assay: adapt wave 1 to main's rewritten B006 -- project-scoped snapshots (A-266) (571cf2b5)
- merge(assay): take main's rewritten B006 -- project-scoped snapshots supersede the allowlist (0791d9c4)
- decisions(wave1): record A-257..A-265 (branch coverage, whole-target judge, verdict v6) (6bd75c0c)
- assay: rewrite the wave-1 carve against an independent review's 11 findings (59af6b4b)
- assay: carve spec addendum -- the carver's own corrections (77c40ee7)
- assay: stop the coverage fixtures from joining the project's own suite (af918715)
- assay: pin the two branch-arc spellings that reject a reasonable parser (39fa7af2)
- assay: carve wave 1 -- branch coverage, whole-target judge, verdict v6 (4286e501)
- backlog: B005 whole-module/per-callable coverage judge; B006 snapshot substrate papercuts (b5d0c894)

### Documentation
- docs(assay): complete WI-1 audit log with real post-commit numbers (9b02e5e8)
- docs(assay): classify scoped snapshot as capability (010d1813)
- docs(assay): specify safe monorepo snapshot scope (c7bc9b59)

### Testing
- test(assay): witness O5, the dstdns nginx-symlink incident shape (364415ad)

## [1.0.0] - 2026-08-16
<!-- cmru: generated -->
<!-- cmru: source-end=389c288d19fb32db023a016eb084422140fcf488 -->

### Added
- feat(cmru)!: adopt strict portable project contracts (6abbc2e8)

### Changed
- cmru: centralize estate release policy (2281181a)

## [0.1.0] - 2026-08-12
<!-- cmru: generated -->
<!-- cmru: source-end=ab2c130b7e536402d68211f560a423862bc217ae -->
<!-- cmru: backfilled-after-release tag=assay-v0.1.0 -->

### Added
- feat(assay): P25 real Python-project qualification over a disposable Topos tree (2607cb7d)
- feat(assay): P24 versioned wheel contract over the locked five-wheel closure (c16a7436)
- feat(assay): P23 exact reexecution integration over P22 snapshots (8268467f)
- feat(assay): P22 committed-object snapshot substrate (487deaf1)
- feat(assay): P21 verdict v4 evidence contract (5bf87de2)
- feat(assay): P19 -- isolated R3 CLI pipeline (710b2f3e)
- feat(assay): P18 -- Python R2 CLI pipeline (7fc7e7a3)
- feat(assay): P17 -- Python R1 CLI pipeline, real assay run R0+R1 (e5b81d4c)
- feat(assay): P16 -- schema v3, judgment binding, assay verify rederives R1/R2/R3 (bba57771)
- feat(assay): P15 -- measurement input integrity (266f3764)
- feat(assay): P14 self-hosted conformance -- assay verify + self-hosting (A-128..A-133) (461ed28f)
- feat(assay): P13 -- standalone wheel proof (b9073b62)
- feat(assay): P12 -- baseline-gated, isolated, jobs-bounded mutation execution (8848ac09)
- feat(assay): P11 -- valid mutant construction (102d8559)
- feat(assay): P10 -- attested evidence staleness, never verified (2b13ecef)
- feat(assay): P09 -- cause-sensitive canary proves the gate rejects for cause (08048d56)
- feat(assay): P08 -- Go adapter boundary proof (5c08706e)
- feat(assay): P07 -- statement-span attribution (A-100/A-101) (7aa474f7)
- feat(assay): P06 -- Python LanguageAdapter, the union of dstdns/topos/nyxloom (5a04508a)
- feat(assay): P05 -- language-free evaluation core (four-way union, adapter protocol, registry, R1 runner integration) (ff83f9ce)
- feat(assay): P04 -- runner, CLI run subcommand, and R0 verdict emission (352cab50)
- feat(assay): P03 -- coverage formats registry (coverage.py JSON, lcov, Cobertura, Go coverprofile) (972e52c4)
- feat(assay): P02 -- changed-line extraction and measurability guards (128ae1b7)
- feat(assay): P01b -- the verdict model and a schema that REJECTS (d0ff79ce)
- feat(assay): P01a — skeleton and the assay.toml loader that refuses to invent (c85d610d)

### Fixed
- fix(assay): attach test closure before P26 gate phase (18b93242)
- fix(assay): P22 scope correction — revert two forbidden test paths (93c0a30e)
- fix(assay): close P20 exclude and stderr bounds (dfcfe0ee)
- fix(assay): P19 controller review -- A-149..A-151 repaired (6e65c59a)
- fix(assay): P18 controller review -- 4 defects repaired (A-145..A-148) (9750b54e)
- fix(assay): P18 self-review -- operator-filter oracle, misleading param name (7d2df553)
- fix(assay): P17 controller review -- 3 defects repaired (A-139..A-141) (d9839e81)
- fix(assay): P17 self-review -- stale docstrings, a non-discriminating test, one more terminal shape (3acab968)
- fix(assay): P16 controller repairs -- five defects in code that was never written (50110247)
- fix(assay): P15 controller repairs -- three input boundaries decided by  default, not by assay (A-134) (9ae961b2)
- fix(assay): P07 -- wire unclassified_lines through runner.evaluate_r1 (9b9d38e8)
- fix(assay): P04 -- relocate the R0-only rigor gate out of cli.py (fd7ae88e)
- fix(assay): rename P01a/P01b -> P00/P01 -- letter-suffixed ids fail nyxloom's schema (c1bb518d)
- fix(assay): apply A-071 to the four handoffs it governs -- it was ruled, never landed (3b419090)
- fix(assay): the schema's timestamp anchor meant two different things (59fc9132)
- fix(assay): refuse judge config for an undeclared rigor level (A-062) (0e1dc7dd)

### Changed
- assay: ship env_required for dstdns's real-lane isolation (A-254/A-255/A-256, B004) (e414f475)
- assay: P34's scope updated -- both decisional gates cleared (72a870a3)
- assay: close the hollow-PASS/FAIL schema gap (A-251/A-252), and rule the external-tool preflight to P34 (A-253) (6750e7c1)
- assay: P34 pre-carve SCOPE (not a carve, not dispatchable) (18a8547f)
- assay: land ship -- cmru adoption + reproducible zipapp (A-249/A-250) (0239513a)
- assay: resequence -- ship (cmru + zipapp) moves ahead of P34 (A-248) (1b369e23)
- assay: persist Fable round-4 review (ciu-synergy check, A-237/A-240/A-241 doctrine recommendation) — last Fable round (1082f4eb)
- assay: draft the nyxloom spine documents (1-north-star, 2-product-definition, 3-roadmap) (95196be0)
- assay: scope cmru adoption + a parallel zipapp, and stop short of landing (A-247/B002/B003) (d5d9865a)
- assay: decision-record hygiene sweep (A-246) (c1b26f6b)
- assay: record A-245 and mark A-241 FIXED (00049d5f)
- assay: close A-241's real half in verify.py, and correct its example (a7c16d0c)
- assay: persist Fable round-3 review (fidelity check, A-240/A-241 re-verify, Open-section audit, full validity audit, two follow-ups) (59a94473)
- assay: land the accepted Fable rulings (A-239 - A-244) (7fcf1020)
- assay: append Fable's open-decisions discussion to the v3 review report (ad83e084)
- assay: act on the Fable full-codebase review (A-234 - A-238) (35a6e4f3)
- assay: persist the post-P33 Fable full-codebase review report (3c8dc988)
- assay: add top-level README (737ef7da)
- assay: P33 -- reinstall the repaired locked v5 schema (9afea879)
- assay: merge main to pick up P33's carve-asset repair (62305df3) (a9166feb)
- assay: post-implementation carve-asset repair for P33 (5 fixes) (62305df3)
- assay: P33 review -- isolate invariant 1's four clauses (work item 3) (6ce66717)
- assay: P33 -- verdict schema v5 (language-qualified mutation, judgment.resolved) (f13e78a2)
- assay: fix the three gate-wiring oracle bugs round 6 found (e82da152)
- assay: commit P33's round-6 mandatory adversarial carve review (NOT READY) (c2d8659b)
- assay: record round 5 and A-232 at the resume point (6a7f9764)
- assay: record P33 round 5 -- anchor, hashes, and the pasted-output record (081d945b)
- assay: re-carve P33 round 5 -- run every claim, classify every red (cb5ceeab)
- assay: commit P33's round-5 mandatory adversarial carve review (NOT READY) (27e3a998)
- assay: reconcile P33 counts, anchor and round-4 record (7bf86042)
- assay: re-carve P33 round 4 -- two independent reviews, verification closed (51668c0d)
- assay: commit P33's round-4 mandatory adversarial carve review (NOT READY) (f9363543)
- assay: record P33 round 3 -- sweep v2, CA8 taken, anchor refreshed (8617051d)
- assay: re-carve P33 round 3 -- close the sweep own gaps and pin it (c22c6073)
- assay: commit P33's round-3 mandatory adversarial carve review (NOT READY) (8877910b)
- assay: record P33 round 2 and the inventory at the resume point (61de2912)
- assay: re-carve P33 after round-2 NOT READY -- close the class by inventory (fba0b88d)
- assay: commit P33's round-2 mandatory adversarial carve review (NOT READY) (50558d4c)
- assay: disambiguate the P27/P33 boundary in the resume marker (147592e0)
- assay: discharge P33 re-carve residuals and re-anchor the handoff (2e42d7f4)
- assay: re-carve P33 after NOT READY -- answer all 17 review defects (7a774d57)
- assay: commit P33's mandatory pre-dispatch adversarial carve review (NOT READY) (b22ebd56)
- assay: point the resume marker at the carved P33 (495b71f3)
- assay: carve P33 -- verdict schema v5, ready for carve review (b6f0b3bf)
- assay: design schema v5 and resequence the wave SQL-first (b03555d7)
- assay: point the resume marker at the A-O19 ruling and the B001 resequence (5a7af3f6)
- assay: rule A-O19 as option 2 and repair the P27 carve after review (a22842c2)
- assay: record P27's blocked carve at the documented resume point (bf7be597)
- assay: P27 JIT carve -- BLOCKED on the Go block-to-line grammar (A-O19) (239f6671)
- assay: make the wave controller run block OID-self-consistent (016863a4)
- assay: re-platform the wave controller for a Claude-only carve loop (ac9919ba)
- assay: schedule SQL adapter design checkpoint (9b167ba2)
- Merge current main into P26 gate-repair branch (d3f91a5c)
- review(assay): close P26's mutation deadline gap, surrogate escape, and dot-component spelling (50726383)
- assay: implement P26 attested evidence CLI hardening (06e44b4e)
- backlog(assay): B001 — SQL/DDL adapter for R2/R3 on PostgreSQL schema (f05c9942)
- assay: JIT-freeze P26 attestation hardening (d610dbb4)
- review(assay): witness the P25 single-witness guard that A-208 relies on (1a43c5a1)
- Merge current main into P25 review branch (145c7059)
- handoff(assay): ratify P25 budget scope and numeric witness (8164fca1)
- review(assay): pin the copied Topos witness to its hand manifest and unbreak the lane budget (c5633491)
- handoff(assay): JIT-freeze P25 Topos qualification (f311dc3d)
- review(assay): refuse an undecodable METADATA member instead of crashing (d7869110)
- carve(assay): freeze P24 distribution contract (c7ff15a1)
- carve(assay): correct P23 locked adapter fixture (7c52ecc2)
- review(assay): P23 phase-2 reconciliation, target-selection repair, audit closure (ff2617fe)
- review(assay): P23 blind-phase-1 combined-axis attacks and two bounded repairs (d85125dc)
- carve(assay): freeze P23 exact reexecution (0d46e954)
- review(assay): P22 phase-2 reconciliation, cleanup-contract repair, dead-code removal (cf49ec85)
- review(assay): P22 blind-phase-1 combined-axis attacks and four bounded repairs (b96cba90)
- carve(assay): freeze P22 snapshot substrate (cffec359)
- review(assay): repair P21 verifier terminal and vocabulary audit (bbf5cc46)
- merge(assay): apply P21 A-183 correction (76ecc814)
- carve(assay): resolve P21 unsupported mutation seam (ddad505b)
- blocked(assay): P21 mutation seam needs forbidden go.py (71b1b961)
- carve(assay): freeze P21 verdict v4 contract (20beeda1)
- Merge branch 'main' into feat/assay-P20-repository-artifact-boundary-integrity (ff7b09e7)
- Merge branch 'main' into feat/assay-P20-repository-artifact-boundary-integrity (a0a034d4)
- carve(assay): close P20 routed boundary gaps (7beb56ab)
- review(assay): P20 reviewer repairs — commit identity, bounded reads, gated hostile-Git (6251adc8)
- implement(assay): P20 repository/artifact boundary integrity (30188240)
- carve(assay): freeze P20 adversarial contract (b674d3e3)
- merge(assay): P15 -- measurement input integrity (v1.1 series opens) (326507f1)
- carve(assay): P25 -- real Vitest coverage is parsed without losing or inventing judgment (bcf9afb9)
- carve(assay): P24 -- a real Go pipeline catches each canary for its intended cause (6f116df8)
- carve(assay): P23 -- Go changed-line mutants are valid single-site programs judged by real go test (ae665a6c)
- carve(assay): P22 -- a real Go toolchain produces an R1 verdict through the installed CLI (1756be25)
- carve(assay): P21 -- every consumable assay wheel has a stable non-placeholder identity (701c1f3b)
- carve(assay): P20 -- declared attested evidence is bounded, contained, and path-current (75a5f143)
- carve(assay): P19 -- assay run proves a declared canary in an isolated real pipeline (94867b23)
- carve(assay): P18 -- assay run constructs and executes the declared changed-line mutants (2bff5d16)
- carve(assay): P17 -- assay run executes a declared Python R1 lane end to end (8e6090bb)
- carve(assay): P16 -- schema v3, assay verify actually rederives R1/R2/R3 status (14577e3f)
- carve(assay): P15 -- measurement input integrity (v1.1, sol) (48771e48)
- rule(assay): P14 readiness findings -- A-128 through A-133, land before dispatch (56c821c2)
- rule(assay): P13 readiness findings -- A-123 through A-127, land before dispatch (a42fe02a)
- rule(assay): P12 readiness findings -- A-116 through A-122, land before dispatch (f828d14e)
- rule(assay): P11 readiness findings -- A-112/A-113/A-114/A-115, land before dispatch (887bae41)
- rule(assay): P10 readiness findings -- A-110/A-111, land before dispatch (aa5b28c7)
- rule(assay): P09 readiness findings -- A-105..A-109, land before dispatch (23122f9b)
- rule(assay): P08 readiness findings -- A-102/A-103/A-104, land before dispatch (c6bb7aa6)
- rule(assay): P07 readiness findings -- A-100/A-101, land before dispatch (90f9de44)
- rule(assay): P06 readiness findings -- A-098/A-099, land before dispatch (05ab843e)
- rule(assay): P05 readiness findings -- A-096/A-097, land before dispatch (0958efdf)
- rule(assay): P04 readiness findings -- A-094/A-095, land before dispatch (bfc467b8)
- rule(assay): P03 readiness findings -- A-092/A-093, land before dispatch (e97d6e6f)
- merge(assay): P02 -- changed-line extraction and measurability guards (89a489a0)
- rule(assay): P02 readiness findings -- A-090/A-091, land before dispatch (04e72c9a)
- Make the Go no-code proof toolchain-independent (e86c81c8)
- Close missing-tool and mutation-command contracts (88798f03)
- Withdraw defective handoffs and reissue the assay series (98901252)
- Repair verdict and execution contracts before recarving (9bd7d206)
- merge(assay): P01b -- the verdict model and a schema that REJECTS (caf4fc78)
- chore(assay): close A-O01/A-O02 and record the implementation loop (37a710cd)

### Documentation
- docs(assay): correct the reviewer module's own header after phase 2 (fb768163)
- docs(assay): record the P22 scope correction in the package LOG (f77fdafd)
- docs(assay): promote P21 missing-tool fixture (d82e9c02)
- docs(assay): promote P21 Go ordering contract (58f3fb40)
- docs(assay): normalize P22 report whitespace (f5fdaaa2)
- docs(nyxloom): make frozen wave pilot executable (8aad3dc3)
- docs(assay): normalize adversarial review markdown (b91ef9af)
- docs(assay): recarve pre-adoption wave P20-P32 (257f2e7e)
- docs(nyxloom): define frozen fork workflow and contract ladder (2f2167f5)
- docs(nyxloom): make complex handoffs solution-bearing (f521bfaa)
- docs(assay): review P15-P19 and recarve successor wave (ebbe208c)
- docs(assay): P19 gate reverified on main after merge (1d31eae1)
- docs(assay): record P19 gate counts measured inside tester-unified (2215fdfc)
- docs(assay): P19 LOG, rulings A-149..A-152, A-O18, STATE.md, P24 amended (67533325)
- docs(assay): P19 successor-brief -- implementer notes carried into P24 (6747386a)
- docs(assay): A-O17 -- one AssayError still escapes evaluate_r1, assigned to P22 (91d29390)
- docs(assay): P18 LOG, rulings A-145..A-148, STATE.md (c5697871)
- docs(assay): P18 successor-brief -- implementer notes carried into P19/P23 (3a902c4b)
- docs(assay): record P17 gate counts measured inside tester-unified (c26acd00)
- docs(assay): P17 rulings -- A-139..A-144, A-128 closed, four handoffs amended (1232793d)
- docs(assay): P17 successor-brief -- implementer notes carried into P18/P19 (1e66c09c)
- docs(assay): P16 rulings -- A-136/A-137/A-138, A-O16, and five handoffs amended (7b376fbb)
- docs(assay): STATE.md -- P15 merged and reviewed; A-O15 (attestation path transport) (279f7026)
- docs(assay): P15 rulings -- A-134 (input boundaries), A-135 (contradictory fixtures) (a8357405)
- docs(assay): STATE.md -- P15-P25 carved and landed, P26/P27 blocked on usage cap (75c845a2)
- docs(assay): persist sol's post-series adversarial review; STATE.md update (9782ddf9)
- docs(assay): STATE.md final update -- P00-P14 series complete (e1851eec)
- docs(assay): P14 LOG + final-state BRIEF -- series close (c89a80e6)
- docs(assay): propagate P13's landing -- P14 citations, STATE.md resume (b1a49d65)
- docs(assay): P13 LOG + successor BRIEF for P14 (8ceca57c)
- docs(assay): propagate P12's landing -- STATE.md resume, no handoff changes needed (652d1d00)
- docs(assay): propagate P11's landing -- P12 Mutant/generate_mutants citation, STATE.md resume (6db09cba)
- docs(assay): P11 LOG + successor BRIEF for P12 (53e3ddbf)
- docs(assay): propagate P10's landing -- P12 assemble_verdict citation, STATE.md resume (9e8cf78a)
- docs(assay): P10 LOG + successor BRIEF (81b429aa)
- docs(assay): propagate P09's landing -- P11 stale-citation watch, STATE.md resume (c0d341fd)
- docs(assay): P09 LOG + successor BRIEF (39bcd7ba)
- docs(assay): correct STATE.md's own "protocol frozen for good" overreach (29760a03)
- docs(assay): propagate P08's landing -- STATE.md resume (2990f2a6)
- docs(assay): P08 LOG -- record the actual commit hash (302d9b87)
- docs(assay): propagate P07's landing -- P08 O2 tension, STATE.md resume+trim (c1439965)
- docs(assay): P07 LOG and successor brief (6c9885b6)
- docs(assay): propagate P06's landing -- P07 vocabulary gap, STATE.md resume (0975214a)
- docs(assay): P06 LOG and successor BRIEF for P07 (bd0b33b5)
- docs(assay): propagate P05's landing -- BRIEF pointers, STATE.md resume (2c7b4725)
- docs(assay): P05 LOG -- fill in implementation commit hash (af0b0e06)
- docs(assay): propagate P04's landing -- A-O14, STATE.md resume (fb7b702b)
- docs(assay): P04 LOG -- record the implementation commit hash (8fe0bc30)
- docs(assay): propagate P03's landing -- STATE.md resume (6d64a8b2)
- docs(assay): record P03's own commit hash in its LOG (5a3e8ad9)
- docs(assay): propagate P02's landing -- P10 git.run trap, STATE.md resume (ec770651)
- docs(assay): P02 LOG and successor brief (c6c95c90)
- docs(assay): persist session state; correct two WORKFLOW claims that measurement disproved (faf502ed)
- docs(assay): trim the P01b brief under the 500-word limit (c68ead5d)
- docs(assay): trim the P01b brief under the 500-word limit (4579e4ce)
- docs(assay): trim the P01b brief under the 500-word limit (4c2c5759)
- docs(assay): P01b LOG and successor brief (13b736a0)
- docs(nyxloom,assay): handoff review belongs to the reviewer, not the implementer (bf604d8d)
- docs(assay,nyxloom): measurement protocol; reconcile P01a's brief instead of annotating it (902ea7d7)
- docs(assay,nyxloom): ratify P01a's rulings, pay forward its debts, backlog the brief (659e02d6)
- docs(assay): P01a successor brief (c497111c)
- docs(assay): P01a LOG -- gate output, per-oracle evidence, self-review (9c03e0a5)
- docs(assay): close 13 spec defects the P01 pre-flight found; split P01 (61052ae4)
- docs(assay): scope the standalone testing/rigor library -- design only, no source (a0c9e515)

### Testing
- test(assay): bind gate receipts to checked driver (cfd340cc)
- test(assay): P10 -- pin A-110's remap independently of the outer catch (911af565)
- test(assay): close the last untested rejection paths in the loader (c9119092)
