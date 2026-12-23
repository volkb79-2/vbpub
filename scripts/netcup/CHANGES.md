# Changelog

All notable changes to scripts/netcup are recorded here.

## [Unreleased]

### Fixed
- 2026-12-22: a `409 server.lock.error` response to an attempt-token-bound
  install now refuses to reattach to the existing task. The provider task list
  does not preserve the running task's launch token, so monitoring with the
  rejected request's new token could report a successful foreign task as
  unobserved. The refusal tells the operator not to rerun blindly: query
  `GET /api/v1/tasks?serverId=<server-id>&limit=50`, identify the running or
  most recently finished image-install task for that server, and check its final
  state. If it is still running, wait for it to finish. If it finished
  successfully, the host is already installed and there is nothing to rerun;
  only if it failed and the host is uninstalled should a new install be
  submitted. If either fact is not established, do not resubmit. Presence-only
  markers retain best-effort reattach. The README's `attemptToken` example now
  uses a validator-accepted 32-hex value and shows that presence-only markers
  omit the key.
- 2026-12-22: currently generated debian-install-v2 bundles return the fixed
  `/var/lib/vbpub/customscript-complete` path as `completionMarker`, independent
  of `state_dir`, plus an all-zero `attemptToken` replacement anchor. Netcup
  materializes one fresh 32-hex token
  immediately before every wizard, file-driven, or direct payload submission,
  substitutes it into the generated launcher, and monitors with that token. A
  saved current bundle re-run therefore carries a different token. An accepted
  round-7 bundle has only its old random token replaced: its `completionMarker`
  remains `<its_state_dir>/customscript_done`, and monitoring follows that
  legacy path rather than the current fixed path. A file-driven Debian-v2 marker
  without an anchor is refused, marker metadata is stripped from the provider
  request, and the monitor refuses a present marker carrying another attempt's
  token, so an earlier failed attempt cannot consume a later attempt's success.
  The marker does not prove stage one or stage two completed; the separate
  in-guest `<state_dir>/stage1_done` remains the stage-two unit's resume
  condition. A live install whose declared marker is not observed now exits 1
  after monitoring instead of silently returning success.
  Ctrl-C during monitoring is also an unobserved marker and exits 1 while the
  task continues server-side; an interrupt with no declared marker keeps its
  prior exit 0 because there is no completion evidence to certify.
- `remote-gate.py`'s `verdict_of()` answers only for the lane it was ASKED about. The old body returned the
  last verdict line in the log whatever lane it named, because it accepted a `lane` argument and never read
  it: a lane log that also carried another lane's verdict line (a seeded store, a spliced lane, a shared log,
  a sub-lane) certified that other lane's verdict as this one's (NC-68). A line for the requested lane, or
  for its own shard (`<lane>.shard<K>of<N>`, which the controller wrapper accepts too), counts; a log with no
  line for the requested lane is UNKNOWN, never another lane's verdict. Last-wins among lines for the SAME
  lane is unchanged, deliberately. Tests: `tests/test_remote_gate.py::test_verdict_parser_never_answers_with_another_lane_s_verdict`
  and `::test_verdict_parser_accepts_this_lane_s_own_shard_names`.
- The host-sat queue records the runner's `exit_code` beside the verdict it belongs to (F6), and refuses to
  call a record a PASS when the exit code is not 0. `result.json`'s `verdict` used to be read alone, so
  `verdict: PASS` with `exit_code: 1` was stored as a clean PASS with nothing in the ledger able to contradict
  it; such a row is now `INFRA:PASS_EXIT_MISMATCH`, logged as a refusal, and the exit code travels with it
  (`runner/host-sat-queue.sh` `result_verdict()`). `exit_code` is APPENDED as the ledger's ninth column, so
  rows written before it existed keep their first eight columns; `record()` refuses a row whose field count is
  wrong, which `printf` would otherwise print as a short row plus a stray line. `.done` gains `exit=<exit_code>`.
  Tests: `tests/test_host_sat_queue_ledger.py` (row shape, the refusal, and the ordinary PASS/absent states) and
  `runner/tests/test-queue.sh` (one nine-field row, a field-short row refused).
- `remote-gate.py collect` applies the same commit binding as the controller
  wrapper: a `PASS` is accepted only when `job.log` contains the runner's whole
  timestamped line `^<UTC timestamp> checkout <path> at <sha>$` for this run's
  commit. Echoed `run-gate` argv is not a binding. An unbound PASS exits 3, prints
  no PASS verdict, and leaves no `result.json` that could certify one (P-plat-34a).
- `runner/remote-gate.py` places the bundled `--base SHA` before run-gate pass-through arguments, so an extra-argument `--` cannot turn it into a lane argument and make a sharded run fail with NOT_RUN (P-plat-34a). Tests: `tests/test_remote_gate_repos.py::test_job_places_bundle_base_before_run_gate_pass_through`.
- `runner/remote-gate.py` inserts run-gate's end-of-options marker in front of the pass-through, so the documented ONE-marker form delivers a LANE-level flag (`--shard K/N`, `--merge-shards`) instead of run-gate consuming it as its own
  (`--shard, --merge-shards, … are assay-only; lane 'r2' has kind 'command'`, AGC-54). `lane_extra()` strips every
  leading `--` the caller supplied, so the older two-marker workaround resolves to the same `EXTRA` array and the same
  argv rather than a doubled separator; `meta.json`'s `extra` now records the normalised array. Tests:
  `tests/test_remote_gate_repos.py::test_one_marker_pass_through_delivers_a_lane_flag` (fails on the pre-fix template,
  which put `--shard 0/3` straight after the lane word).
- `remote-gate cancel` keeps the `--collect-store` store of the run it stops (plat-29): the job's TERM/INT handler stops the lane
  first, then packs `assay-store.tgz` + `assay-store.tgz.sha256` while the throwaway checkout still exists, and exits 143 — before
  this, `finish()` removed that checkout, so the store an interrupted mutation campaign would resume from was lost. An uncancelled
  run is unchanged (same `STORE-*` lines, same archive bytes, same rc, no new bound). A cancel handled before the run's own
  collection is bounded by TWO windows, so a lane that ignores TERM cannot eat the pack's time (`runner/remote-gate.py:96-97`):
  `STORE_CANCEL_STOP_CAP_S` = 120 s bounds only the wait for the stopped lane, and `STORE_CANCEL_PACK_CAP_S` = 90 s is a FRESH
  window opened once that lane is gone (or once the stop window expired) and bounds the pack — the store is then packed as it
  stands inside its own window, and a pack that
  hits that bound reports `STORE-COLLECT-CUT-SHORT <rel> cancel-window`. A cut is reported as a cut where the pack window is what
  ended the step (a tree error landing in the same wall second as expiry can still be reported as a cut, NC-78); a tree error
  itself keeps `STORE-COLLECT-FAILED`, and a cancel that found no checkout left reports `STORE-COLLECT-SKIPPED no-checkout`. This
  is not an unconditional stop-plus-pack worst case: a TERM/INT that arrives while the run's own collection is already packing,
  or while bash defers it until a foreground pack returns, is recorded but leaves that collection untouched and opens no fresh
  pack window (NC-76). The cockpit-side `kill` is one local docker client call and stays unbounded (NC-73). 0 in both caps means no bound at all, exactly
  as the single `STORE_CANCEL_CAP_S` = 0 meant before this change. `.part` is renamed only after a successful pack, so no
  half-written archive and no successful `.sha256` can be left behind. A second TERM/INT while the handler runs is ignored, so a
  job stuck in its own collection cannot be cancelled again; that limitation must not be read as a weaker archive guarantee
  (NC-76). After the lane's `docker exec` client is reaped the handler waits on no pid at all, and an interrupted main-job wait polls
  `jobs -p` within `STORE_CANCEL_STOP_CAP_S` and calls `wait` again only after its child is gone; a reused pid slot therefore
  cannot overwrite the lane rc. The cockpit-side lane stop itself can still TERM a reused container pid, which is pre-existing
  (NC-77). `collect` prints the `STORE-*` lines and exits 143 (verdict `CANCELLED`) for a cancelled run: a cut-short store is a
  line, never a `STORE_RC` (77)
  checksum failure, which stays the code of a run that ended 0. Tests: `tests/test_remote_gate_store.py`.
- `run-gate.toml` `[lanes.suite]` budget 5m -> 11m (P-plat-25): measured need, not a flakiness margin. Of 22 registered runs on 2026-11-24 before this change, 17 completed in 127-289 s and 5 on v1001 ended BUDGET_EXCEEDED at 300 s at 75-88% of their tests (slowest extrapolated need about 390 s); 11m = that need x 1.6, rounded up.
- `runner/remote-gate.py` ships the controller checkout's `origin/main` (after `git fetch -q --no-tags origin +refs/heads/main:refs/remotes/origin/main`; `--base main` resolves to it too), not its local `main` branch, and the
  host job creates both `refs/remotes/origin/main` and `refs/heads/main` at it (NC-66). A lane with `base = "origin/main"` failed in 4 s with
  GIT_FAILED on every host, and `base = "main"` lanes judged against a local main that was 36 commits behind. A failed fetch warns and uses the
  existing origin/main; an assay lane whose declared `judge.base` does not resolve is refused locally (exit 2) before anything is shipped.
  Tests: `tests/test_remote_gate_seams.py`.
- The `install-fleetd.sh` examples in `runner/README.md` and `CONSUMERS.md` name the published wheels (fleetd 0.1.0, cli-extended 0.8.0) instead of the `0.3.0`/`0.5.0` placeholders (P-fd-03). fleetd 0.1.0 was installed with it on v1001 and r1002 on 2026-11-24 (hash-verified from the published release assets; `fleet --version` = 0.1.0 as the runner user).
- The `install-augeaswrap.sh` examples in `runner/README.md` and `CONSUMERS.md` name cli-extended 0.8.0 (the version installed on v1001 and r1002) instead of 0.6.0; the first P-fd-03 pass fixed only the `install-fleetd.sh` blocks (found by the assay AW-2 reviewer). augeaswrap 0.2.0 requires `cli-extended>=0.5.3`, so 0.8.0 satisfies it. `tests/test_install_augeaswrap.py` keeps its own 0.6.0 fixture wheel names on purpose (fixtures, not the documented example).
- `runner/lib.sh` `load_host_endpoints` accepts `MDT_BUILDKIT_GID` equal to `MDT_HOST_DOCKER_GID` (NC-43): mdt-buildkitd
  hands its socket to group docker, so on a real host the two are the same GID and `start-cockpit-runner.sh` refused
  to start (r1002, 2026-11-12 and again 2026-11-24). cgprofile and topos GIDs must still differ from docker and from
  each other. The host-local lib.sh patch from 2026-11-12 is no longer needed.

### Added
- `runner/remote-gate.py run --collect-store <rel>` (repeatable, `--store-max-mib`, default 512; RG-298 part 1) packs a directory
  of the run's own host checkout into `assay-store.tgz` + `assay-store.tgz.sha256` after the lane exits and BEFORE the throwaway
  checkout is removed, and `collect` fetches both into the run dir and verifies the sha256. Absent, oversize (uncompressed tar bytes)
  and failed stores are reported as `STORE-ABSENT` / `STORE-TOO-LARGE` / `STORE-COLLECT-FAILED` job-log lines and never change the
  lane verdict or the job's exit code; absolute, `..` and symlinked paths are refused (exit 2 locally, again on the host); a
  checksum mismatch makes only `collect` fail (exit 77, archive kept as `.rejected`). Before this, every remote run's Assay store
  records died with the checkout. Tests: `tests/test_remote_gate_store.py`.
- `runner/remote-gate.py run --seed-store <local dir>=<rel>` (repeatable; RG-298 part 2) uploads a local store directory (tar +
  sha256, regular files and directories only, bounded by `--store-max-mib`) and unpacks it at `<rel>` of the run's own host
  checkout after the checkout is prepared and before the lane starts. A host-side refusal (checksum, size, special or outside
  members, symlinked component, tracked files at the target) ends the job as exit 78 / verdict `STORE_SEED_FAILED`, a transport
  error and never a lane FAIL. `scripts/controller/remote-gate.sh` forwards `--collect-store`, `--seed-store` and
  `--store-max-mib` to the runner (test: `scripts/controller/tests/test-remote-gate.sh`).
- `runner/remote-gate-cache.sh` (CTL-12) resolves a ref and publishes a cached copy of `runner/remote-gate.py` for a
  controller helper to run, under a per-invocation staging name and one atomic rename to a content-addressed
  `remote-gate-<blob>.py`, with the refresh serialised by `flock` on `<cache-dir>/.refresh.lock`. It replaces a
  controller-local helper that staged through one shared `<cache>.new` path, so concurrent launches collided (`mv:
  cannot move ... .new`) and the collision was reported as "cannot read the tool from origin/main" — a write failure
  published as a missing file. Three refusals are distinct: `could not refresh the cache` (exit 3), `the tool is absent
  from ref <ref>` (exit 4), and an unresolvable ref (exit 5); each names the ref, the tool path and the cache directory,
  and success prints `cache=`, `ref=`, `commit=`, `identity=blob:<id>` so a run record names the revision that actually
  ran. A copy already published for a blob is verified with `git hash-object` rather than trusted by name. Tests:
  `runner/tests/test_remote_gate_cache.sh` (8 concurrent starts report one identity, a seeded copy is replaced by rename
  not rewritten in place, a left-over staging file is invisible, a held lock refuses as a refresh failure, an absent tool
  and an unresolvable ref each get their own refusal).
- `runner/provision-gates-limits.sh` renders and applies the gates-tier memory policy of a pure test host (operator
  decision 2026-11-16) and `provision-runner.sh` runs it: drop-ins only, no unit-file edits. From the host's own
  `MemTotal`/`SwapTotal` it derives `MemoryMax = NOMINAL MemTotal - 1024 MiB floor - 512 MiB slack` and
  `MemorySwapMax = NOMINAL SwapTotal - 8192 MiB swap reserve` (each total rounded UP to `GATES_NOMINAL_STEP_MIB`, default
  1024 MiB, so an 8 GiB host whose kernel reports 7935 MiB derives 6656M instead of one MiB less), sets
  `MemoryHigh=infinity` (no throttling mark), gives every transient `docker-<id>.scope` `OOMPolicy=kill`
  (`memory.oom.group=1` per container, deliberately not on the slice), and puts `OOMScoreAdjust=-900` on `ssh.service`,
  `systemd-logind.service`, `systemd-journald.service`, `docker.service` and `cgprofiled.service` (written in place
  through `/proc/<MainPID>/oom_score_adj`, so no service restarts and no ssh session is dropped). It refuses a host fact
  it cannot read, an override that does not protect a floor or leaves the host no swap, a competing foreign drop-in
  (including a disagreeing `OOMPolicy`/`OOMScoreAdjust`; an equal one is kept and reported), and a slice restart while
  the tier has tasks (a restart resets the `memory.events` counters remote-gate's `INCONCLUSIVE-OOM` reads); an
  unreadable process list is not an idle tier (exit 3), a loaded-but-INACTIVE slice is a no-op (exit 0), a host with no
  swap refuses by design (exit 3), and a second run with matching live values changes nothing (`NC-59`).
- `provision-gates-limits.sh --adopt` (and `GATES_MEMORY_ADOPT=1` through `provision-runner.sh`) is the one-time
  migration for a host an operator configured by hand: only a file at the tool's own path whose every non-comment line is
  a section header it owns or a directive of the rendered policy is recognised (values are not compared: `56G` and
  `57344M` are the same amount spelled differently); its content is copied to `<file>.retired-<UTC stamp>` (never deleted)
  and replaced. Without the flag such a file is refused with a message naming `--adopt` (`NC-62`).
- `start-cockpit-runner.sh` starts the cockpit with `--oom-score-adj` (`COCKPIT_OOM_SCORE_ADJ`, default `-500`); the
  cockpit drives run-gate, so the global OOM killer must not prefer it (`NC-63`).
- `runner/remote-gate.py` admits a lane against LIVE memory instead of a static ceiling: `--mem-need-mb` (the lane's
  expected peak, the controller's weight), `--mem-floor-mb` (default 1024 MiB kept for the control plane) and
  `--wait-mem` (default 900 s). The expected peak is capped at `MemTotal - 2 x floor`, so one lane larger than RAM
  always runs alone and pages; one host-wide ticket (`~/rg/.mem-admit.lock`, held 20 s after a lane starts) keeps two
  callers from reading the same `MemAvailable`; unreadable meminfo is indeterminate and refuses. A refusal is exit 75
  with verdict `MEM_REFUSED` (never folded into `PSI_REFUSED`), decided from the job log's refusal LINE so a lane that
  was admitted and then failed is not mislabelled. **The default `--mem-need-mb 0` declares no peak and keeps the
  previous behaviour exactly: no ticket, no floor check, no wait** — the controller wrapper does not pass a peak yet,
  and a floor nobody declared a peak for would queue every lane for memory it never asked for. The memory fact is the
  kernel's own `/proc/meminfo`, with no environment override on the production path (`NC-59`).
- `runner/README.md` carries the policy section (values, overrides, the ssh `-900` inheritance, the slice-restart and
  counter-reset rule, the foreign-drop-in refusal, the one-time `--adopt` migration) and the live-admission section;
  `CONSUMERS.md` carries the convergence, adoption and verification steps; `DESIGN-GUIDE.md` carries the rationale and
  the rejected alternatives (raw-kB subtraction, silent overwrite); `README.md` links all three.
- Tests: `tests/test_provision_gates_limits.py` (the measured v1001 fixture plus 4 GiB and 16 GiB hosts, the nominal-size
  rule and its step/reserve mutants, idempotence, idle-only restart, an unreadable process list, the refusal codes, dry-run,
  in-place OOM scores, foreign and agreeing drop-ins, re-running on a hand-configured host with and without `--adopt`, and
  the provisioning exit contract including `GATES_MEMORY_ADOPT`) and `tests/test_remote_gate_memory.py` (the job's own
  `mem_admit_ok` against meminfo fixtures, the included floor boundary, the larger-than-RAM cap, unreadable facts, the
  real-flock ticket, the default-no-peak path, and the `MEM_REFUSED` verdict including its two negative cases).

### Changed
- `runner/start-cockpit-runner.sh` starts the cockpit with the image's keepalive CMD (MDT-107) instead of a trailing
  `sleep infinity`, which overrode it: under `--init --restart unless-stopped` a killed `sleep` made tini exit, the
  runner restarted and every lane inside died (`P-plat-19f`). It reads `docker image inspect -f '{{json .Config.Cmd}}'`
  before removing the old cockpit and matches the `while :; do sleep` loop text; an older image keeps `sleep infinity`
  with one `WARN ... no keepalive CMD (MDT-107)` line on stderr, and an inspect failure exits 2 before `docker rm`/`run`.
- The no-host-setup path's `MemoryMax=6G` instruction is superseded: the memory values come from
  `provision-gates-limits.sh`, and the unit fragment carries only what makes the slice a loaded installed slice for
  `cgroup-parent.sh` (`NC-59`).
- `runner/install-fleetd.sh` installs the fleetd and cli-extended wheels a
  managed host needs for `fleet facts collect` and `fleet guard validate`. It
  verifies both SHA-256 inputs before writing, installs offline into
  `/opt/fleetd/<version>/venv` (`--no-index --no-deps`), links
  `/usr/local/bin/fleet`, is idempotent for the same hashes and reinstalls when a
  hash changes, and never uses the system Python, which Debian 13 refuses
  (PEP 668). `--check` verifies the inputs and reports whether that exact wheel
  hash is already installed without writing, exiting 1 when it is not. It
  refuses a symlinked install path, an incomplete existing venv and a
  non-symlink file at the command path, and it touches nothing outside its
  prefix. `runner/README.md` and `CONSUMERS.md` carry the host sequence;
  `tests/test_install_fleetd.py` covers every refusal in a temp prefix only
  (`NC-57`).
- NC-42: `run-r2-campaign.sh ... --instances K` supervises K shard instances
  of one lane at once (Run-Gate `--shard`, one child campaign each with its own
  lock, container, stall counter and evidence), then one `--merge-shards` run
  whose verdict is the fleet's result. `--shard-total`/`--shard-offset` split a
  campaign across hosts, `--merge-only N` merges copied shard stores,
  `--carry-over-main TEXT` restarts across a judge change, `status <base>`
  reports every instance, `stop <base>` stops a whole fleet, and a memory
  guard refuses an uncapped lane without an explicit per-instance estimate;
  zero, empty or repeated option values are refused by name; and these options
  need a host Run-Gate with RG-265/RG-266 (checked
  from its `--help` before any campaign state; Run-Gate checks Assay 12.2.0),
  while the plain single campaign keeps working on an older Run-Gate.
- NC-48: fleet memory admission sums expected worker peaks, scaling the lane
  ceiling by each instance's worker share rather than charging every shard the
  full ceiling. For `jobs = "auto"`, omitted `--jobs` is split across the
  instance count and passed through to Run-Gate. Expected peaks fit
  `MemAvailable - reserve` plus only the explicit measured
  `R2_EXPECTED_PEAK_CREDIT_MIB` (default 0); swap and KSM state add no automatic
  credit. `R2_OVERCOMMIT` (default 2.0) applies only to the sum of full
  declared container caps against `MemAvailable`. The runner prints a CPU
  saturation hint for underused native R2 lanes and records the memory
  arithmetic plus KSM state and eligibility in preflight and `status`; missing
  KSM sysfs is reported as unavailable. It does not enable KSM or change
  Run-Gate's per-container cap.

### Fixed
- **`provision-gates-limits.sh` never lowers a unit's OOM protection** (`NC-64`, found
  by the v1001 adoption): `oom_score_adj` is a ranking, so a LOWER value is MORE protective. The live fix-up now
  writes `/proc/<MainPID>/oom_score_adj` only when the current value is HIGHER (less protective) than `-900` —
  sshd's own `-1000` listener score, `-999` and an already conforming `-900` are left alone and reported — and an
  unreadable live score is exit 8 instead of being treated as `0`. The persistent `30-oom-protect.conf` is rendered
  only for a unit whose OWN unit file sets nothing or something weaker (read from `FragmentPath`, never from the
  effective property, which already includes an earlier drop-in of this tool); a packaged stronger value keeps its
  protection, and a drop-in this tool rendered earlier is RETIRED to `<file>.retired-<stamp>` when the unit now
  protects itself, because it would otherwise keep winning at the next start. When a render would happen the
  EFFECTIVE score is compared too, so a vendor drop-in this tool cannot see under
  `/usr/lib/systemd/system/<unit>.d/` that already protects the unit more strongly is never replaced by a weaker
  `-900`. A foreign drop-in that sets a MORE protective value is kept and reported instead of refused as a
  contradiction — including one at this tool's own path, whose VALUE is read rather than assumed
  (`unit_section_value` was defined below its first call, so the decision used to see "unreadable" and refuse it).
  Every helper is now defined above the main flow, refusals are recorded and mutated only after all pre-flights
  (`plan_retire`/`plan_refusal`/`apply_retires`), the score parser is one base-10 helper with the kernel's
  `-1000..1000` bounds, and another owner's competing files are all named in one run across the slice, scope and unit
  paths. Tests: `tests/test_provision_gates_limits.py` grew from 96 to 138 cases: the parser boundaries (`010`/`0900` decimal,
  `0000000900` refused, `-1001`/`1001` outside the range), the foreign-file cases at `-1000`/`-999`/`-900`/`-500`/`0`,
  the `--adopt` migration shape (a hand `-900` over a unit's own `-1000` is retired and NOT replaced), a second pass
  after the unit fragment grew, and a whole-file test that no function is used before its definition. Mutants that
  were killed: the flipped comparison (`<=` -> `<`, caught by a read-only score file so no write can be attempted),
  the missing readability gates, the effective-property answer for the own value, a plain `rm` instead of a
  retirement, a rival listing that exits at the first file, and a helper defined below its first call.
- **The runner guide's `memory.oom.group` probe uses an image every runner already has**: `tester-base:local` (the tag
  `build-tester-base.sh` leaves behind) with `--pull=never`, instead of an `alpine` the host did not have, which made
  the documented check silently `docker pull` on a host that may have no network.
- **The gates-policy messages say what actually differs.** A plain `--dry-run` on a hand-configured host now names
  EVERY foreign file at the tool's own paths before refusing (it used to stop at the first, so an operator fixed one
  and met the next on the following run), and the "has a fragment … this drop-in deliberately overrides it" note is
  printed only for a fragment that really sets one of the memory keys to a DIFFERENT amount (same size in another
  spelling, `6G` against `6144M`, and a CPU-only fragment stay silent).

<!-- cmru: release history -->

### Fixed (WP-T3 persistent R2 supervisor)
- Select the cockpit Run-Gate binary through `RUN_GATE_BIN`, preserve the shared
  source checkout link during T3 imports, and require clean persistent checkouts.
- Give each campaign supervision a unique `-s<N>` evidence directory, count
  completed candidate events for stall detection, and add a supported stop
  command with label cleanup plus per-attempt exact-name fallback for older
  Run-Gate versions. Fail loudly if neither route identifies a lane container.
- Write final exit 4 and a NOT_PASS budget summary when the supervisor reaches
  its attempt cap or stalls. Update the T3 launch, adoption, and initial
  capacity-planning guidance, including the Run-Gate version requirements and
  copied-supervisor dependencies.
