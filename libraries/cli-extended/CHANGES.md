# Changelog

All notable changes to cli-extended are recorded here. Entries marked
`cmru: generated` are produced from the project-scoped release range before the
release gate runs. The hand-written section below carries what a consumer must
know when upgrading; it is not generated.

## Contract and upgrade notes

### Unreleased — signal handlers and canary (CLI-EXT-50, CLI-EXT-51)

- **Behaviour change: a caller's own SIGTERM/SIGHUP handler is kept.**
  `run_capture`, `run_streaming` and `terminate_as_exit` no longer replace a
  SIGTERM or SIGHUP handler the caller installed. Such a caller no longer
  gets `SystemExit` or the automatic group reap on that signal unless its
  handler raises (and one it raises while the child is being spawned can leave
  the child running);
  nested scopes still work, because an enclosing scope's handler counts as
  the default.
- **Tests and gate: the `r3` canary needs a clean oracle failure.** The canary
  now runs a control first and counts only a clean failure of its oracle test
  (pytest exit 1, a `FAILED` line for that test, no error); infrastructure
  failures exit 2. A control run in which the oracle test did not actually pass
  also exits 2.

### Unreleased — adoption blockers (CLI-EXT-35, CLI-EXT-38, CLI-EXT-42, CLI-EXT-43, CLI-EXT-44)

- **Estate test policy (P-core-04b).** Tests only: cli-extended now loads
  `estate_test_policy` from the repository source, disables the installed
  `pytest11` entry point to prevent double registration, and enforces its
  `fail` mode. The local P11 leftover-child guard is retired in favour of TP-12;
  process-signalling `procio` tests carry `requires_contained_cgroup`, and the
  lanes that run them declare finite pids caps.
- **Colour policy (CLI-EXT-42).** `CliOutput.color_enabled()` now follows
  no-color.org and the cmru/ciu policy: an empty `NO_COLOR` is unset, and
  `TERM=dumb` disables automatic colour. This is behaviour-visible: a TTY with
  `NO_COLOR=""` now receives colour, while a TTY with `TERM=dumb` no longer
  does. Explicit `--color`/`--no-color` still win. `ProgressRenderer` colour
  follows the same rule; both now share `output.auto_color_enabled`.
- **Shared line-stream renderer (CLI-EXT-35, CLI-EXT-38).**
  `CliOutput.line_stream(stream)` returns the stdlib-only
  `LineStreamRenderer`, using that destination's colour decision and the
  invocation's JSON mode. It recognises `[INFO]`, `[WARN]`, and `[ERROR]` at
  each line start, preserves CMRU's plain text prefixes, strips input-origin
  CSI/OSC and unsafe C0/C1 controls before recognition, and never emits ANSI
  in JSON mode. Partial lines are buffered until LF or `flush()`, so adoption
  changes timing for non-newline progress writes even though final plain
  bytes remain compatible. CMRU/CIU adoption and the short-timestamp decision
  remain CLI-EXT-39 work; highlighting, Markdown, and OSC 8 remain deferred.
- **`procio` 0.8 API polish (CLI-EXT-43).** `StreamResult` and `CaptureResult`
  have `abandoned: bool`, true exactly when reading was abandoned regardless
  of whether holder pids were found. `StreamResult.outcome` is the exported
  `Outcome = Literal["exited", "watchdog"]`; its values are unchanged.
  `run_capture` accepts only `stdin=None` (today's inherit/input-pipe
  behaviour) or `stdin=subprocess.DEVNULL` (immediate child EOF). Combining
  `input` with `DEVNULL`, or passing any other `stdin` value, raises
  `ValueError` before spawning.
- **Supervision tiers (CLI-EXT-44).** SPEC section 16 now records that CLI
  tools use `procio`, judges keep independent supervision, and test suites
  prove descendant cleanup with `estate_test_policy` TP-12 rather than
  `procio`. The stdlib-only import guard now rejects relative and
  `cli_extended` imports as well as non-stdlib imports.
- **R2 lane contract, tests only (CLI-EXT-45).** `tests/test_r2_lane_contract.py`
  no longer restates the shard-instance shape, `merge_shards` acceptance and
  the outer-budget margin: `run-gate lanes --check --all --strict` runs in the
  new `estate-lint` lane and decides them. The remaining tests cover what that
  check does not: the lane resolves as a native Assay lane, the shard artifact
  lane name, `--carry-over`, the command-lane refusal, `select_r2_jobs`,
  `candidate_ram` and the observer/clean-tree/pids declarations. No
  runtime-visible change.
- **Gate liveness configuration (CLI-EXT-52; tests and gate configuration only).**
  The process-tree test waits for the child to reach its expected `sleep`
  entry before asserting the snapshot. The `r0-r1` lane now prints each test,
  uses unbuffered output, and has a 15-minute output-silence bound without a
  wall budget. The `r3` canary streams its expected failing test output and
  has a 15-minute output-silence bound without a wall budget. The aggregate
  `gate` has a 760-minute output-silence bound without a wall budget. The
  `r2` Assay lane retains its 720-minute campaign budget and 730-minute
  Run-Gate container budget. No product source changed.

### Unreleased — `cli_extended.procio`: one bounded subprocess reader

Library contract version remains 1 and the surface manifest schema remains 7;
the module adds no CLI control, so no `surface sync` is needed. The base install
still has no runtime dependencies.

- **New module `cli_extended.procio`** (design note
  `ciu/docs/DESIGN-NOTE-2026-11-CIU-215-CIU-220.md`, Decision 2; the scope
  widening from "CLI contract" to "CLI contract plus child-process supervision"
  was approved by the operator on 2026-11-18). `run_streaming` and `run_capture`
  stop reading `drain_seconds` after the child exits instead of waiting for
  pipe EOF (cmru KI-178, ciu CIU-220, mdt-cockpit MDT-104, nyxloom NL-83), keep
  the child's own exit code, name the processes still holding the pipe, run each
  child in its own session and process group, and reap that group on SIGINT,
  SIGTERM and SIGHUP. `run_streaming` adds the no-progress watchdog
  (`no_progress_seconds` is required and positive; there is no "off" and no
  library default) and returns the process tree taken before the kill.
  `terminate_as_exit`, `reap_process_group`, `pipe_holder_pids` and
  `process_tree` are public building blocks. Contract: SPEC section 16; call
  site to paste: the consumer guide. Each tool raises its `cli-extended` floor
  to the first release that ships `procio` when it adopts it.

### 0.6.0 — endpoint publisher ownership and damaged-fragment warnings

Library contract version remains 1 and the surface manifest schema remains 7.
The shared CLI controls and consumer route signatures are unchanged, so no
`surface sync` is required solely for this release.

- **Endpoint publisher removed from cli-extended.** `cli_extended.hostcfg`,
  `cli_extended.hostcfg.endpoints`, and the
  `python -m cli_extended.hostcfg.endpoints` command are gone. The API appeared
  during 0.6.0 development after 0.5.3 and was not in the 0.5.3 wheel, but any
  service installer or endpoint consumer that adopted it from `main` must
  migrate to Augeaswrap. Installers that publish endpoint fragments and
  consumers that require endpoint variables must add the `augeaswrap`
  dependency and change their imports:

  ```python
  from augeaswrap import Problem
  from augeaswrap.endpoints import (
      publish,
      require_env,
      validate_owner,
      withdraw,
  )
  ```

  Replace the CLI likewise:

  ```bash
  python3 -m augeaswrap endpoints publish ...
  python3 -m augeaswrap endpoints withdraw --owner ...
  python3 -m augeaswrap endpoints check --json
  python3 -m augeaswrap endpoints show
  ```

  The `/etc/host-endpoints.d` paths, fragment v1 format, shared generated
  files, and frozen `BEGIN` marker text are unchanged. Existing endpoint data
  needs no migration; after switching the code and dependency, rerun the
  owning installer to republish its fragment through Augeaswrap.
- **Skipped damaged fragments are reported.** If `publish` preserves valid
  owners but skips another owner's damaged fragment, it now warns for each
  skipped owner that those variables are omitted until that owner republishes.
  Use `python3 -m augeaswrap endpoints check --json` to inspect the damage,
  then rerun the damaged owner's install verb.

### 0.4.0 — fallback verb and doctor exit code/detail lines (LCR-1, LCR-2)

Library contract version is unchanged (1) and the surface manifest schema is
unchanged (7). Both additions are opt-in: a tool that uses neither behaves, and
exports its manifest and doctor JSON, byte-for-byte as before.

- **Fallback ("default") verb (LCR-1).** `VerbSpec(fallback=True)` marks one verb
  that runs when the first token is not a verb: `tool LANE ...` is `tool run LANE ...`.
  A registry may have at most one; it must declare at least one `ArgumentSpec`,
  cannot use `delegate=`, and is refused in a `single_command` registry (`ValueError`).
  `run_cli` and the new `RegisteredCli.parse_args(argv)` (which runs no handler)
  share one normalisation: leading options are scanned using the root parser's
  options **plus** the fallback verb's own, and the fallback name is put
  **first** (`tool --worktree X LANE` becomes `tool run --worktree X LANE`). A
  `--` or an unknown leading option, a leading `--help`/`--version`, and an
  empty argv are never rewritten (empty argv still prints help, exit 0).
  Registered verbs, delegates, `help` and `version` always win, so a lane named
  like a verb needs the explicit `tool run NAME` spelling. Errors are never
  swallowed: `tool docter` becomes `tool run docter` and fails in the handler.
  `RegisteredCli.fallback_verb` names the verb (`None` when absent).
- **Help.** The catalog marks the verb `[default verb]`, adds the usage line
  `tool [options] ARG ...`, and the verb's help shows `Behavior: default verb.`;
  `help <verb>` works as for any verb.
- **Surface export.** The route record carries `"fallback": true` only for that
  verb (the key is absent for every other route), the review text says "a first
  token that is not a verb selects this verb", and the key is part of the route's
  review-signature context. A tool without a fallback verb exports an identical
  manifest, so no `surface sync` is needed on upgrade. `surface check`, `audit`
  and `assert_cli_contract` work unchanged with a fallback verb present.
- **`register_doctor(..., fail_exit_code=1)` (LCR-2).** The exit status when any
  check fails; an integer 1..255 (`ValueError` otherwise, including bools).
  Clean and warn-only runs still exit 0. The default keeps today's exit 1.
- **`CheckResult(lines=())` (LCR-2).** Single-line strings printed in human output,
  indented four spaces under the check line and before `remedy:`. JSON adds a
  `"lines"` array to a check only when it is non-empty, so the doctor JSON of
  every existing tool is unchanged. A non-tuple or a multi-line entry is a `ValueError`.
- **Notes.** `VerbSpec.summary` and the route record's `summary` for the fallback
  verb now include `default verb` in the bracketed behavior labels; the route's
  `behavior` list is unchanged (the fallback marker is its own key).

### 0.3.0 — library backlog fixes (CX-BACKLOG, 2026-10-06)

Library contract version is unchanged (1). Behaviour changes a consumer can see:

- **Release policy (operator ruling 2026-10-06).** The CLI-EXT-27 testing-helper
  behaviour change below ships in a 0.x minor without a contract-version bump
  (the contract concerns the CLI controls, not the test helpers); 0.x minors may
  carry such documented behaviour changes.
- **Notes.** The CLI-EXT-28 marker is honoured in non-test files too, by design.
  `CliIdentity.resolve(version_probe=...)` (CLI-EXT-24) has no timeout: a caller
  wrapping a slow command (for example `git describe`) must bound it itself.
  An `exit_code` (an expected exception's, or `CliFailure`'s) outside 1..255,
  including 0, negatives, values above 255 and bools, becomes 1.

- **`cli_extended.testing` no longer edits `PYTHONPATH` implicitly (CLI-EXT-27).**
  `invoke_script`/`invoke_module` used to prepend the imported library's
  directory (a whole `site-packages` when installed), which shadowed a
  consumer's own pinned copy and hid a missing dependency. The child now gets
  `pythonpath` followed by the caller's inherited `PYTHONPATH`, nothing else.
  A test that relied on the implicit entry must either run under a
  `PYTHONPATH`/venv that already resolves `cli_extended`, or pass the new
  `library_path=True`. Check the netcup tests (`test_cli_contract.py`,
  `test_monitor_task.py`) and any `PYTHONPATH=…/src` gate lane.
- **`register_skills_verbs` forwards the parent's `global_options`
  (CLI-EXT-26)** (plus `identity_banner` and `error_help`) to its child
  registry. A consumer with a global option now gets it on every `skills`
  route, and `surface check` no longer reports `delegated parser does not
  register inherited global option(s)`. Re-run `surface sync` if the skills
  routes' review rows change.
- **`expected_exceptions` honours `exit_code` and `hint` (CLI-EXT-29).** A
  matched exception exits with its integer `exit_code` attribute (default 1)
  and prints its non-empty string `hint` after `[ERROR] <msg>`. Plain tuples
  and exceptions without those attributes behave as before.
- **New opt-ins, defaults unchanged (CLI-EXT-23).**
  `CliRegistry(identity_banner="never")` suppresses the identity headline
  before an error; `CliRegistry(error_help="usage")` prints the usage line and
  `Run '<prog> --help' for full help.` instead of the full help block on
  parser errors, a missing verb, an unknown help topic and
  `CliFailure(show_help=True)`. Exit codes are unchanged.
- **`CliIdentity.resolve(version_probe=…)` (CLI-EXT-24).** A zero-argument
  callable returning a version or `None`; it must agree with installed
  metadata and a version file (`VersionLookupError` on disagreement). The
  "no source" `ValueError` text now also names `version_probe`.
- **`invoke_*(python_args=…, isolated=True)` (CLI-EXT-19);
  `VerbSpec(dry_run_help=…)` (CLI-EXT-21).**
- **Audit (CLI-EXT-28, CLI-EXT-22).** AC-25 `no-path-hacks` accepts the
  `# cli-extended: allow-path-assertion` marker on (or immediately above) a
  line that asserts the library path is absent, and ignores comments; AC-01
  `version-source` ignores test files (`tests/`, `test_*.py`, `*_test.py`,
  `conftest.py`) that build a pinned `CliIdentity(...)`.

### 0.2.0 — first released wheel (unified adoption)

cli-extended is now a released wheel (`cli_extended-<version>-py3-none-any.whl`)
published on GitHub Releases under `cli-extended-v<version>`, with a moving
`cli-extended-latest/latest.json` pointer (`project`, `version`, `tag`, `asset`,
`sha256`, `url`). It is never published to PyPI: install it with
`pip install --no-index --find-links <dir-with-the-wheel> cli-extended`. Releases
stay on `0.x` until every vbpub CLI has adopted the library; `1.0.0` follows.

**Library contract version 1.** `contract.CONTRACT_VERSION = 1` names the set of
library-owned common controls (`--help`, `--version`, `--json`, `--yes`,
`--dry-run`, `--traceback`, `--color`/`--no-color`, `--quiet`, `--debug`/
`--verbose`, `--log-level`, `--progress`, `--debug-raw`). The surface manifest
(schema 7) records `library_contract` and per-route `common_controls`;
consumer review signatures cover only consumer grammar (the four reviewed
controls `--json`, `--yes`, `--debug-raw`, `--dry-run` keep their candidates
with a flag-and-route-only signature). Upgrading the library without a
contract bump leaves every consumer signature unchanged; a bump produces
exactly one `surface check` finding pointing here, not a re-review of every
route. Upgrading from a pre-0.2.0 manifest: run `cli-extended surface sync`
once. See SPEC "Library contract and contract version".

**Verb options now default to `None`/`False` instead of being absent.** A
`VerbSpec` option without an explicit `default` used to leave `args.<dest>`
unset when omitted (handlers crashed with `AttributeError`); it now has
argparse's own default. A destination shared with a global option or library
control still suppresses its default so a value parsed before the verb
survives. The surface manifest records these defaults, so manifests and the
review signatures of routes with such options change: run
`cli-extended surface sync` and re-review the cases `check` reports as
changed. `CONTRACT_VERSION` is not bumped: no library control changed, and
this lands before contract version 1 is first released, so it is part of the
version-1 baseline (SPEC "Library contract and contract version", rule 4).

When a future release bumps `CONTRACT_VERSION`, its entry below states what
changed in the controls and what a consumer must re-review.

New in this release (each documented in README, SPEC and docs/CONSUMERS.md):

- `CliIdentity.resolve(...)` — one version source (installed metadata and/or a
  VERSION file, which must agree), no literal fallback.
- `CliRegistry(expected_exceptions=..., unexpected_exceptions="report")` and the
  library `--traceback` control.
- `VerbSpec(dry_run=True)` — library `--dry-run`; `runtime.confirm()` returns
  False under it and prints `Dry run: no changes made.`.
- Declarative option constraints `Requires`, `Conflicts`, `RequiresChoice`, and
  the `SelectorList` value type.
- `register_skills_verbs(...)` — packaged agent skills with install, uninstall,
  check and list, frontmatter stamping, a banner and `.cli-extended-stamp.json`.
  `RegisteredCli.skills_package` carries the registration.
- `register_doctor(...)` — a shared `doctor` verb over named checks.
- Project configuration in `cli-extended.toml` or `[tool.cli-extended]`, and the
  `cli-extended` console script: `surface sync|check|template|pack|report`,
  `audit`, `skills`.
- The surface review workflow: `surface pack` plus the packaged
  `cli-extended-review` skill and review rubric, a findings file, and
  `surface check` refusing open blocker/major findings.
- `docs/ADOPTION-CHECKLIST.md` (AC-01..AC-25), `cli-extended audit`, and the
  packaged `cli-extended-adoption` skill.
- Test helpers `invoke_script`, `invoke_module`, `make_invoker` (mandatory
  absolute `home`; `HOME`/`XDG_*_HOME` cannot be overridden) and the opt-in
  `cli_extended.pytest_plugin` (`cli_case` marker; strict by default).

Behaviour changes a consumer can see:

- **Colour.** On Pythons whose `argparse` colours its own help (3.14+), that
  native palette is disabled; every colour comes from the cli-extended policy.
  On a TTY the help palette changes.
- **Help width.** `surface pack` renders help at a fixed 100 columns
  (`fixed_help_width`), so packs are byte-stable across terminals.
- **Deprecation.** `python -m cli_extended.surface_cli` still works, keeps its
  flags, and first writes `[WARN] ... is deprecated` to stderr. Use
  `cli-extended surface ...`; the shim is removed in a later release.

## [Unreleased]

<!-- cmru: release history -->

## [0.8.1] - 2026-12-18
<!-- cmru: generated -->
<!-- cmru: source-end=e06a37f2142d65723969ce410923a825d54b4c9c -->

### Fixed
- fix(cli-extended): procio keeps a caller handler that only compares equal to the default (46b7cf659)
- fix(cli-extended): remove gate wall budget (b31f6c693)
- fix(cli-extended): remove r3 wall budget (2d0e99bc7)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(run-gate): H1 second pass: the seven canary-runner lanes are silent by construction (RG-326, RG-328) (7d2b98142)
- fix(run-gate): H1 — declare an explicit silence bound on lanes that are silent by construction (RG-320 fix round 1) (ed9a28248)

### Changed
- cli-extended: canary needs a clean oracle failure (CLI-EXT-50); procio keeps a caller's SIGTERM/SIGHUP handler (CLI-EXT-51) (480a5216d)
- cli-extended: file CLI-EXT-53, the r2 lane's remaining wall bounds (1f29639e0)
- chore(cli-extended): remove r0-r1 wall budget (b72cc0ab5)
- docs and backlog: estate-lint owns the estate checks, budget tests slimmed (P-core-12 subtask 4) (6c779c3b4)
- budget tests lose the groups 'run-gate lanes --check' already decides (CLI-EXT-45) (f5b405543)
- cli-extended: test the project's own policy wiring; no resources block on the orchestrating gate lane (48ff756a2)

### Documentation
- docs(cli-extended): close the CLI-EXT-50/51 review findings in README, CHANGES, CONSUMERS and BACKLOG (cf86b52a5)
- docs(cli-extended): record lane liveness bounds (4f2aa2296)
- docs(backlog): file CLI-EXT-51 (procio signal scope replaces caller handlers) and TP-18 (analyze_source column-0 string crash) (17d63c31a)
- docs(cli-extended): P-core-04b review NITs to backlog (CLI-EXT-48..50) (8556c803d)

### Testing
- test(cli-extended): canary counts only a passing control and a real oracle failure (32fa947b9)
- test(cli-extended): drive the process tree witnesses with a fake clock (1578f0c6c)
- test(cli-extended): wait for stable process tree snapshot (4c5e5a1c0)
- test(cli-extended): adopt estate test policy (12cac6cc8)
- test(cli-extended): load estate test policy from source (03b6a8aec)


## [0.8.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=b260a1ce039a7476c14e1df9fc7442c6b486085c -->

### Added
- feat(cli-extended): add severity-only line-stream renderer (94ae24646)
- feat(cli-extended): adoption-blocking 0.8.0 fixes (CLI-EXT-42, 43, 44) (d2aa7ac5c)

### Fixed
- fix(cli-extended): recover malformed OSC streams (P-core-07 B1) (6a24b666c)
- fix(cli-extended): one colour policy helper for output and progress (CLI-EXT-42 review r1) (7a76cd183)
- fix(cli-extended): r2 contract test fails, never skips, when run-gate-project is missing; budget rule wording (CLI-EXT-35) (aeb632ec7)
- fix(cli-extended): r2 lane review fixes: carry-over path, auto-jobs wording, outer budget, contract test through run-gate's own code (CLI-EXT-35) (dff8c3769)

### Changed
- chore(cli-extended): add line_stream.py to the R2 mutation targets (7fb92c97e)
- build(cli-extended): r2 run-gate lane becomes a native assay lane so it can be sharded (CLI-EXT-35) (9a6517190)

### Documentation
- docs: propose shared line-stream renderer (8c0dbc4c8)

### Testing
- test(cli-extended): P11 meta-test cleanup lets the shell reap its own killed child (teardown leak found in the container run) (0051c9680)
- test(cli-extended): P11 review fix: pidfd-pinned kill in the guard, load-independent procio windows (af1c64196)
- test(cli-extended): P11 guard reports the ended status so a skipped SIGKILL is detected (hand-mutation survivor) (3a3d0e1af)
- test(cli-extended): P11 reap_orphans fixture for the four leaking procio tests, deflake orphan meta-test, docs (d03a921e1)
- test(cli-extended): P11 guard sets the child-subreaper flag like assay does, orphan scenario (12347a9d7)
- test(cli-extended): P11 leftover-children guard (autouse fixture) and its meta-test (644893c3c)

<!-- cmru: pending release notes begin -->
### Changed
- Tooling only, no action needed: the `r2` run-gate lane is now a native `kind = "assay"` lane (CLI-EXT-41), so `run-gate r2 --shard K/N`, `--merge-shards N` and `--carry-over` split and merge the whole-source mutation campaign. No library code or consumer contract changes.
- Tests only, no action needed: a leftover-children guard fails any test that leaves a child process of pytest behind (assay's R0/R2 judge the tree at the leader's exit), and four `procio` tests now reap their orphaned shell grandchildren.
<!-- cmru: pending release notes end -->

## [0.7.0] - 2026-11-18
<!-- cmru: generated -->
<!-- cmru: source-end=c70b15d820d87b3faab1dd3d4398b29cc9d77ea2 -->

### Added
- feat(cli-extended): procio, a bounded child-process reader (run_streaming, run_capture, no-progress watchdog) (4482c9c81)

### Fixed
- fix(cli-extended): pipe_holder_pids skips a vanished descriptor, not the whole process (4c8e8c36e)
- fix(cli-extended): procio review fixes (strict run_capture, stale-pgid guard, exception-safe handler restore, linear line assembly, wider test margins, deterministic fake-proc fixture) (1d74a3cf3)

### Documentation
- docs(cli-extended): procio contract (SPEC 16), README, consumer call site, CHANGES, CLI-EXT-34; stdin close-on-interrupt test (752ab4c73)


## [0.6.0] - 2026-11-09
<!-- cmru: generated -->
<!-- cmru: source-end=fb370fc26736d7901c7e1dc0712e9b6152d00682 -->

### Added
- feat(augeaswrap): add standalone endpoint publisher (8754cacb0)
- feat(cli-extended): publish host endpoint records (b7cee28a2)

### Fixed
- fix(cli-extended): endpoint review round 2 (N1-N5) (d121458fb)
- fix(cli-extended): endpoint review fixes F1-F12 and move into the hostcfg package (64637ab29)

### Changed
- chore(cli-extended): remove moved hostcfg endpoints (2b1d11e10)
- cli-extended: report skipped endpoint fragments (bfd72364a)
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)

### Documentation
- docs: say cgprofiled in the text merged from the endpoint work (cli-extended example, assay tool messages, netcup docs) (7a4159ffc)

### Testing
- test(cli-extended): isolate writer length validation (2dfe27d44)


## [0.5.3] - 2026-11-07
<!-- cmru: generated -->
<!-- cmru: source-end=2ce453d39913f5bc3f9f47aac010aaef63cc1c4b -->

### Testing
- test(cli-extended): kill the four 0.5.2 R2 survivors; drop equivalent exit-code bound and dead isolated defaults (CLI-EXT-33) (7de8fcf48)

<!-- cmru: pending release notes begin -->
- test(cli-extended): kill the four 0.5.2 R2 survivors; drop the unobservable `1 <=` exit-code bound and the dead private `isolated` defaults in `testing.py` (CLI-EXT-33)
<!-- cmru: pending release notes end -->

## [0.5.2] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=ce8bc97e94725293351b3966c347852b2f1a0336 -->

### Added
- feat(assay): R2 lanes declare jobs_max and run-gate jobs=auto (assay-jobs audit) (fe53428a8)

### Changed
- cli-extended, ciu: r2 lane cowtree path; ciu request base (601904faa)

<!-- cmru: pending release notes begin -->
### Fixed
- `run-gate.toml` lane `r2` puts `libraries/cowtree/src` on `PYTHONPATH` next to `assay/src`, so `assay.cli run` no longer crashes with
  `No module named 'cowtree'` when CoW isolation is on (no host-local patch needed).
<!-- cmru: pending release notes end -->

## [0.5.1] - 2026-11-03
<!-- cmru: generated -->
<!-- cmru: source-end=bc1e0d5ac3ee3b44531b58bb211faa8437c991c8 -->

### Fixed
- fix(cli-extended): CLI-EXT-30 filter drops only the colliding flag, keeps aliases; tests and AC-25 window docs (85a54d674)
- fix(cli-extended): skills verbs tolerate consumer --dry-run/--json; AC-25 catches piecewise paths (CLI-EXT-30, CLI-EXT-32) (add529e68)

### Changed
- mdt-cockpit: skills step bounded, warn-once, crash-aware; live docs name /opt/mdt/venv (368f57788)

### Documentation
- docs(cli-extended): backlog CLI-EXT-30/31/32 FIXED, CHANGES unreleased lines (c93454598)
- docs(cli-extended): name --cli-case-partial in README and adoption checklist (CLI-EXT-31) (1e8d0c8e1)

### Testing
- test(cli-extended): triage whole-source R2 survivors (fe6930764)

<!-- cmru: pending release notes begin -->
- fix(skills): `register_skills_verbs` no longer raises when the consumer declares a legacy global `--dry-run` or `--json`; the library-owned flags win (CLI-EXT-30)
- fix(skills): the CLI-EXT-30 collision filter removes only the colliding `--dry-run`/`--json` flag strings from a consumer global; its other aliases (`-n`, `-j`) and kwargs are kept
- docs: AC-25 documents the 400-character piecewise window and its near-miss behaviour
- fix(audit): AC-25 `no-path-hacks` flags a `sys.path` mutation that builds the library path from pieces such as `"libraries" / "cli-extended"` (CLI-EXT-32)
- docs: the adoption checklist (AC-22) and README audit section name `--cli-case-partial` for focused pytest runs (CLI-EXT-31)
<!-- cmru: pending release notes end -->

## [0.5.0] - 2026-10-21
<!-- cmru: generated -->
<!-- cmru: source-end=eaa1421fc7e2df2fbf287a4cb68243b7a73f238b -->

### Added
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat: add contract-2 resource event attribution (90dc9078d)

### Changed
- INT-01 amendment review of steps 1-3: fold duplicate KI-85 into KI-83 (3365d8de2)
- Merge cmru-candidate-integrated-20261017 (03c2f5bab) (INT-01 step 2) (66bd6c9f9)
- Merge cgprofile-v1.0.0 (a27fd282f) into estate-integration-20261019 (INT-01 step 1) (12d774477)
- Merge PWMCP-02 client CLI adoption (eddd0b5df)
- chore(gates): declare mutation resource ceilings (da06e52de)
- chore: integrate contract-2 release wave (336336d81)

### Documentation
- docs(pwmcp): PWMCP-02 report, backlog FIXED, program row 5; file cmru KI-70 and CLI-EXT-32 (194f01e1d)

## [0.4.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=99f337081f71a727f868d003dbb81e97bb319524 -->

### Added
- feat(cli-extended): LCR-2 doctor fail_exit_code and CheckResult.lines (902fef22b)
- feat(cli-extended): LCR-1 fallback verb, parse_args, surface fallback key (0be95b3b6)
- feat(cmru): W2-PKG5 item 3: surface lifecycle, reviewed catalog, S-CLI.9 generated region, pytest plugin (7e99b63eb)
- feat(cmru): W2-PKG0 registry factory and library-selector target adapter (a7272ace5)
- feat(debian-install-v2): adopt cli-extended as a released wheel (W9b) (2ccb8b65d)
- feat(cmru)!: retire cmru-agent/controller; CLI-04/05/14/18 + CLI-T1, doc drift (W0-RETIRE) (f6fef1d6b)

### Fixed
- fix(cmru): W2-PKG5 review round 1 B1 - one domain-error family (CmruError), exit codes per taxonomy, StepFailed; cli-extended backlog CLI-EXT-27..29 (2245651f2)
- fix(cmru): W2-INTEG review round 1 (C1-C7, run_step removal) (508bc83d6)
- fix(debian-install-v2): W9b review round 1 (exception boundary tests, https-only, hardening) (e94c30010)

### Changed
- Merge main into cli-ext-w9b-debian before landing (5d4a86192)
- Merge main (15b4fbe6a, cli-extended 0.3.0) into cmru-wave-2026-10 (314c275c5)
- backlog(cli-extended): CLI-EXT-23 error banner after every error, full help on parser errors (netcup LT-NC1 F4/B9) (d157f3ebf)

### Documentation
- docs(cli-extended): CLIX-04 adversarial review (ACCEPT-conditional) (fa24b7ddf)
- docs(cli-extended): CLIX-04 report (LCR-1/LCR-2, plants, gate verdicts) (6b00a80fc)
- docs(cli-extended): 0.4.0 contract notes, fallback verb and doctor lines in README/SPEC/guides (f3013ddb8)
- docs(cli-extended,nyxloom): record nyxloom's vendoring removal (NL-30 packaging items, program row 3); NL-38 note on the stack move (a6500c523)
- docs(cli-extended): W9b post-release live verification against cli-extended 0.2.0 (bc54d2977)

### Testing
- test(cli-extended): point the real-repo cmru skill test at cmru/src/cmru/skills (0b3d0c7c5)

## [0.3.0] - 2026-10-06
<!-- cmru: generated -->
<!-- cmru: source-end=0321ffc3c7009b31f17b3320611ad74a19567345 -->

### Added
- feat(cli-extended): name --cli-case-partial in the strict CLI-case coverage error (a63838063)
- feat(cli-extended): CLI-EXT-19/21/22/24 version_probe, python_args/isolated, dry_run_help, audit precision (code and tests) (7cfe227f3)

### Fixed
- fix(cli-extended): CX-BACKLOG review round 1 (audit row alignment, exit-code clamp, docs, backlog) (16fdee1f7)
- fix(cli-extended): CLI-EXT-23/26/27/28/29 library backlog fixes (code and tests) (f6ad8ce0c)

### Documentation
- docs(cli-extended): CX-BACKLOG 2026-10 report (933402fad)
- docs(cli-extended): CX-BACKLOG triage, backlog entries 23-29, CHANGES unreleased contract notes, consumer docs (919bafcbe)

### Testing
- test(cli-extended): sharpen AC-25 separator test; round 1 report (6b56d15b4)
- test(cli-extended): cover CliOutput policy validation (r0-r1 100% coverage) (318d6735b)

## [0.2.0] - 2026-10-05
<!-- cmru: generated -->
<!-- cmru: source-end=391c06cae51dff7eff93342f579277d7e652ef61 -->

### Added
- feat(netcup): scp-api review catalog (151 rows), tests still pending (bc9930b68)
- feat(cli-extended): netcup monitor-task surface re-signed to schema 7; W9a checkpoint 2 (4b5178882)
- feat(cli-extended): netcup adopts identity, policy, dry-run and test helpers (W9a checkpoint, BLOCKED on plugin multi-CLI bug) (15ba2804b)
- feat(cli-extended): adoption checklist and cli-extended audit verb (CLI-EXT-15) (eb5bf4418)
- feat(cli-extended): W6 consumer test helpers and opt-in pytest plugin (1d642e625)
- feat(cli-extended): W3b project config, cli-extended CLI, review workflow and findings (CLI-EXT-10, CLI-EXT-11) (ee21b4fb9)
- feat(cli-extended): W5 doctor options and (runtime, args) check signature (8888e458c)
- feat(cli-extended): W5 shared doctor verb (CLI-EXT-13) (3ca4f3d47)
- feat(cli-extended): declarative option constraints and SelectorList (CLI-EXT-02, CLI-EXT-12) (5a580bfa0)
- feat(cli-extended): W4 packaged agent skills (CLI-EXT-05) (bbc79f021)
- feat(cli-extended): library contract version; manifest names common controls, schema 7 (96e4839e2)
- feat(cli-extended): W1 version resolver, exception boundary and dry-run (41e475662)
- feat(cli-extended): add semantic CLI surface helpers (8c8dd2af2)
- feat(cli-extended): harden semantic surface validation (9fa071095)
- feat(cli-extended): validate semantic interaction shapes (e2c3604b1)
- feat(cli-extended): generate semantic interaction surfaces (77bfd5848)
- feat(cli-extended): enrich semantic surface review (0630cfee7)
- feat(cli-extended): generate semantic CLI review surfaces (525a73c76)
- feat: adopt cli-extended and resolve CMRU CLI decisions (f6b577f41)
- feat: adopt cli-extended for Debian installer (e3cd117c1)
- feat: migrate Netcup CLIs to cli-extended (cb84789a5)
- feat: adopt cli-extended in Netcup task monitor (666d9651e)
- feat: generate CLI surfaces from command registry (593da6fa0)
- feat: add shared cli-extended contract library (5e093c801)

### Fixed
- fix(cli-extended): W8c batch 7 dry-run notice under quiet, drop dead common-control record keys (65580a103)
- fix(netcup): install ignores NETCUP_SCP_API_SERVER_ID; hidden-flag and no-leak tests (b7d4a8fd6)
- fix(netcup): findings rulings, effects reworded, docs corrected (ffb302843)
- fix(cli-extended): W8c batch 4 required common-option flags, HelpCatalog traceback default test (cc6b8677b)
- fix(netcup): watch exits 1 for non-FINISHED terminal states; document --filter semantics (aaf453b74)
- fix(cli-extended): verb options keep argparse defaults unless dest collides with a root dest (f74e2a1d7)
- fix(cli-extended): W8b batch 2, non-ASCII pack tests, no falsy-swap exit constants (365d0c572)
- fix(cli-extended): W8b release blockers and mutation survivors (4b8351b72)
- fix(cli-extended): multi-CLI pytest plugin, audit synopsis evidence, Netcup-adoption docs (422c1b66a)
- fix(cli-extended): W7 review round 1 (unreadable files, RegisteredCli.skills_package, probes, exclusions) (a417e0216)
- fix(cli-extended): W6 review decisions for invoke helpers and plugin docs (449287b1f)
- fix(cli-extended): W3b review round 2 (validate pinned help width, pin-value and nesting tests, pack width test) (a381b7b55)
- fix(cli-extended): W3b review round 1 (fixed-width colour-free pack, argparse colour policy, finding ids, survivors, docs) (a0b62d719)
- fix(cli-extended): W5 review round 1 (single-line crash/remedy, NaN details, skills-name refusal, mutant tests) (4f7201171)
- fix(cli-extended): W2 review round 1 (shared dest, trigger check, presence refusals) (380337921)
- fix(cli-extended): W4 review round 2, tool-scoped interrupted-install leftovers (e2386291e)
- fix(cli-extended): W4 review round 1 (umask modes, symlinks, hidden entries, source errors, leftovers) (7225ef773)
- fix(cli-extended): W3a review round 1 (pin library-control shape, strip interaction syntax, marking tests) (fa2658237)
- fix(cli-extended): reconcile W3a contract with W1 controls (3a0a79c8a)
- fix(cli-extended): W1 review round 1 hardening (b6c86c0ad)
- fix(cli-extended): bound greedy option scan (bf8a0e432)
- fix(cli-extended): close mutation survivors (0b0dbecde)
- fix(cli-extended): model argparse value semantics (d7d92622f)
- fix(cli-extended): validate optional choice values (60abef4bd)
- fix(cli-extended): reject opaque choice semantics (a9a41d22f)
- fix(cli-extended): honor argparse typed choice semantics (409222553)
- fix(cli-extended): normalize required grammar checks (f49fdc138)
- fix(cli-extended): validate complete positional shapes (5af36d798)
- fix(cli-extended): clarify invocation and delegate surfaces (0d7348365)
- fix(cli-extended): harden generated surface review contracts (4ef01533a)
- fix(cli-extended): capture parser-scoped token rules (860c28eb4)
- fix(cli-extended): validate positional review assignments (b2a5c5a5d)
- fix(cli-extended): lex reviewed invocations by parser scope (683a03f58)
- fix(cli-extended): replace generated surfaces atomically (8ccf924a5)
- fix(cli-extended): skip option values when checking CLI routes (2d5cb3d9e)
- fix: enforce shared CLI option semantics across verbs (eecd1438f)
- fix: harden cli-extended adoption contract (0a43478fa)

### Changed
- Merge main into cli-extended-unified before release (ce1696562)
- Merge W9a: Netcup adopts cli-extended (three CLIs, reviewed surfaces, MT-001 fix) (0f2e644f3)
- Merge integration (W8c option defaults) into W9a (fd35de63e)
- Merge W8c: R2 survivors batch 1, verb options keep real defaults (bf996d5cb)
- Merge integration (W6b plugin fix, W8b) into W9a (5450fd1c7)
- build(cli-extended): size the final R2 run from measured throughput (1e6cc4895)
- Merge W8b: release blockers and first R2 survivors (225015534)
- chore(cli-extended): regenerate cmru dependency graph; program doc matches built API (7a85e3e32)
- Merge W10: planned cli-extended adoptions filed in each tool's backlog (20b7d601a)
- build(cli-extended): mutate every shipped module in R2 (8e083b307)
- Merge W8 groundwork: cmru release contract and wheel packaging (CLI-EXT-16) (87095f9c5)
- Merge integration (W6) into W7 (3e7a29cad)
- Merge W6: consumer test helpers and pytest plugin (CLI-EXT-14) (371d3f540)
- build(cli-extended): size the R2 mutation campaign for the wave (641c9710e)
- build(cli-extended): release as a wheel through cmru (CLI-EXT-16) (9f3c08377)
- Merge integration (W2, W5) into W3b (aed20895c)
- Merge W5: shared doctor verb (CLI-EXT-13) (a7710d770)
- Merge W2: declarative constraints and SelectorList (CLI-EXT-02, CLI-EXT-12) (c3a0f4410)
- Merge W4: packaged agent skills (CLI-EXT-05) (3f8811149)
- Merge integration (W1) into W3a (0cd3a7a52)
- Merge branch 'cli-extended-review' (583694b88)
- backlog(cli-extended): CLI-EXT-02 shared skills install/list/check verb group (ab52242e8)
- Record completed CLI surface gates (e203a609a)
- Record EOF boundary mutation triage (75c007e3a)
- Bound CLI review option values at EOF (827f67d70)
- Record CLI review gate triage (e0ec2c9e9)
- Clarify CLI review EOF and factory path errors (c88b7fd36)
- Pilot generated semantic CLI review on Netcup (77d139123)
- merge(cli-extended): argparse semantic review fixes (f017293ba)
- Close cli-extended prompt contract mutation gaps (6e5c6ef49)
- Add shared interactive prompt API to cli-extended (573194352)
- merge: sync CMRU CLI work with current main (b14643995)
- Adopt cli-extended across CMRU command surfaces (c54e90581)

### Documentation
- docs(cli-extended): W9a report, successor session 4 (962606c40)
- docs(cli-extended): contract v1 baseline is the 0.2.0 export (rule 4) (e48b4b66c)
- docs(cli-extended): W9a report checkpoint 3 (install-host catalog done, scp-api brief) (9fb893bbd)
- docs(cli-extended): W9b adoption friction (source run, plugin lanes, debug-raw; CLI-EXT-19..22) (18e8b3e02)
- docs(cli-extended): file planned adoptions in each tool's backlog (W10) (c8a56ad8f)
- docs(cli-extended): W4 skills spec, guides and report (dd311c760)
- docs(cli-extended): fix program anchors in backlog (5318b211f)
- docs(cli-extended): unified-adoption program plan and backlog CLI-EXT-06..16 (7121613b0)
- docs(cli-extended): correct gate launch instructions (afb2727cc)
- docs(cli-extended): record committed gate results (4d303f7b9)
- docs(cli-extended): correct mutation timeout analysis (b68f9d3fe)
- docs(cli-extended): record R2 findings (4b99816d4)
- docs(cli-extended): record R2 survivors (0e00c9688)
- docs(cli-extended): record mutation checkpoint findings (d38cd5807)
- docs(cli-extended): reconcile R2 checkpoint history (841657291)
- docs(cli-extended): record typed-choice gate status (33e645aa4)
- docs(cli-extended): refresh mutation progress estimate (11900d07a)
- docs(cli-extended): update R2 runtime estimate (c9eaf5714)
- docs(cli-extended): reconcile gate status in plan (88fa16371)
- docs(cli-extended): correct CMRU interaction evidence (dd51af8cb)
- docs(cli-extended): report active mutation gate (b156808b3)
- docs(cli-extended): clean plan formatting (ccfe62bf8)
- docs(cli-extended): record coverage and canary gates (cd4af48e5)
- docs(cli-extended): record gate progress (9c14091c2)
- docs(cli-extended): clarify cross-route surface checks (63c9b37bb)
- docs(cli-extended): record parser token surface (cb96fec1e)
- docs(cli-extended): define generated semantic review workflow (ce7655bde)
- docs(cli-extended): explain handler success normalization (98a203d81)
- docs(cli-extended): capture Nyxloom adoption lessons (b29cafdfc)
- docs(cli-extended): record adoption review lessons (e4e6b5ae0)
- docs(cli-extended): track consumer color policy gap (8a4a97092)
- docs: move cli-extended contract to project spec (8137885dc)

### Testing
- test(cli-extended): drop the pending Netcup rename exception (W9a merged) (be6f301f6)
- test(cli-extended): W8c batch 6 frontmatter indented line before metadata (2f888b966)
- test(netcup): reviewer survivors killed, effects audited, report (82bdedc0a)
- test(cli-extended): W8c batch 5 add_common_options defaults, Markdown dry-run per verb (6f1a5faa5)
- test(cli-extended): W8c batch 3 findings required fields, AST dataclass scan (5f826a018)
- test(cli-extended): W8c batch 1 survivors (positive int, plain verbs, frozen dataclasses) (b97ca91ac)
- test(cli-extended): W8b pack tolerates invalid interaction groups (2be21a5e5)
- test(cli-extended): pin the CliIdentity.resolve( call in version-source (f74d33fe7)
- test(cli-extended): resolve generated argument IDs (9f7099ef9)
- test(cli-extended): avoid duplicate const probe test (982a4cbd9)
- test(cli-extended): cover review helper edge cases (eea75868d)
- test(cli-extended): align positional semantics with argparse (fb5b5c811)
- test(cli-extended): assert positional rejection finding (ff9f2c5aa)
- test(cli-extended): cover optional const semantics (f5bc85c23)
- test(cli-extended): clarify interaction repeat checks (164c584fa)
- test(cli-extended): close surface review edge coverage (2ea6325f1)
- test(cli-extended): cover confirmation signature changes (d76e67c1d)
- test(cli-extended): verify exported parser abbreviation policy (f0d50a52d)
- test(cli-extended): keep consumer docs verifiable (74a55db3d)
- test(cli-extended): cover positional route checks (187fa56a8)
- test(cli-extended): cover none handler success (7269bfadb)
- test: harden CLI semantic checks and transaction context (9b2273d58)
- test: strengthen shared CLI contract assertions (9a71e21b5)
