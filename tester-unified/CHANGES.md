# Changelog

All notable changes to this project are recorded here. Entries marked `cmru: generated` are produced from the project-scoped release range before the release gate runs.

## [Unreleased]

<!-- cmru: release history -->

## [0.2.0] - 2026-12-31
<!-- cmru: generated -->
<!-- cmru: source-end=cb17bb7e94f05716bfc5a076ac8a9a1ef53d10be -->

### Added
- feat(tester-unified): a plain rebuild takes the resolved record, not the Dockerfile text (KI-250) (e4af076a4)

### Fixed
- fix(tester-unified): the run-gate lane-config scan names the file it cannot parse (KI-251 defect 1) (d7982c58e)
- fix(tester-unified): .dockerignore excludes the checkout's ciu.env, logs/ and evidence/ (KI-252) (833f944be)
- fix(tester-unified): pin cli-extended 0.8.1 so lanes carry CLI-EXT-51 (70902135a)

### Documentation
- docs(cmru,tester-unified): the wheel pin is resolved, recorded and checked (KI-250) (d4f6eb5f3)
- docs(tester-unified,cmru): the `**/evidence` count, measured as the delta the rule adds (b3aa35dff)
- docs(tester-unified): the build-context rule, in the README and why in the DESIGN-GUIDE (a2f789b90)

### Testing
- test(tester-unified): the pin witnesses build their project dir, and the script contract is the emitted pin (KI-250) (f62d23166)
- test(cmru,tester-unified): witnesses for the wheel source, the record-driven pin and drift (KI-250) (65e4ed48c)

<!-- cmru: pending release notes begin -->
### Changed
- feat(tester-unified): the cli-extended pin is the committed `resolved` record of
  `[versions.targets."github-release.cli-extended"]` (KI-250), not the Dockerfile's `ARG` text.
  `build-image.sh` passes the record's `url` + `sha256` as the build args, so a plain rebuild picks
  up a newly resolved release with no Dockerfile edit; the `ARG` defaults stay as the fallback pin
  and the fallback label source. Refreshing the record is an explicit
  `cmru versions resolve <project> --target github-release.cli-extended`, and
  `cmru versions drift --image REF` compares an image's `org.vbpub.cli-extended.wheel-sha256` label
  with the record, exiting 4 on a disagreement.

### Fixed
- fix(tester-unified): the `build-image.sh` refusal text no longer contains the literal
  `CGROUP_PARENT_DEV_GATES or --cgroup-parent is required`; `0a5312771` (2026-12-13) replaced it
  with the `missing_inputs+=(` entry and the `missing required tester-unified build input(s)`
  line, but `run-gate-project/tests/test_release_candidate.py:2106` still asserted the deleted
  literal. That assertion was RED on `origin/main` from 2026-12-13 until run-gate's own selftest
  repair pinned the current texts (vbpub@16ec4b4cc). The refusal behaviour is unchanged; only the
  wording a test pinned moved.
<!-- cmru: pending release notes end -->

## [0.1.0] - 2026-12-14
<!-- cmru: generated -->
<!-- cmru: source-end=c1092aa7cc1a8b102d3081ac073f0787b97b80b8 -->

### Added
- feat(tester-unified): register the image release on tester-base (c36bc5a6e)
- feat(cgprofile): publish and consume host endpoints (3fafa98a0)
- feat(tester-unified): install Augeas tools for augeaswrap (5e186258b)
- feat(tester-unified): install tmux for real-terminal UX checks (a2fdae2b0)
- feat(tester-unified): first-party packages have no age window (operator decision 2026-10-27) - test that fails if a first-party name could meet --uploaded-prior-to; iobench and vmscreen join the generator's refusal floor; rule documented (ed8641de3)
- feat(wheel-builder,tester-unified): age wheel-builder's pip installs 14 days; runbook and design notes for rebuilding the gate image against published tools (77e865ede)
- feat(tester-unified): build the gate image from the published Run-Gate wheel (fetch-run-gate-wheel.py, build-image.sh --run-gate-published) and age third-party packages 14 days (pip --uploaded-prior-to) (1f97a8b74)
- feat(tester-unified): declare pwmcp's gate test dependencies (pillow, websockets, jinja2, pyyaml) via pwmcp-client's test extra; runtime playwright pin stays out of the image (0c152cddf)
- feat(assay,ciu,cmru,cgroup-profiler,nyxloom,run-gate): complete integrated release wave (1fa737782)
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat(cmru): CMRU-FLOOR: cli-extended floor 0.3.0, remove KI-61 tolerance, surface sync (e09438f4a)
- feat(cmru): W3-ZERO build/release from zero releases, multi-level dependency graph + pyproject guard (2b842b3ca)
- feat(cmru): W2-PKG4 packaging: cli-extended as a real wheel dependency (fd2a60a79)
- feat(cmru): W0-TESTER tests, tester-unified image hardening, docs, backlog (76432bb35)
- feat(run-gate): implement v8-aligned backlog wave (1378407aa)
- feat(assay): share review evidence capture and analysis (fde9527ae)
- feat(tester-unified): codify cockpit gate launcher (411150b15)
- feat(cgroup-profiler): container/cgroup profiler with effective limits, phases and reports (4af86d571)
- feat(cmru): release from isolated source-first worktrees (bde0bd118)
- feat(nyxloom-P01): structlog-based logging core (log.py + paths + structlog dep) (25d552e81)
- feat(nyxloom-B62): mechanical diff-coverage gate (D-064 layer 2) (2de37c841)
- feat(tester-unified): single vbpub gating container (cockpit doctrine) (bc5e060af)

### Fixed
- fix(tester-unified): make the developer base default real (0a5312771)
- fix(tester-unified): accept the derived internal-image age policy (ce6daf350)
- fix(tester-unified): restore argument-first build refusals (17545cf91)
- fix(tester-unified): align the reviewed base and registry contracts (28a2a2ef7)
- fix(tester-unified): complete the registered suite fixtures (468303a87)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(cmru): P-core-06 r1 fix-forward: restore the Dockerfile floor equality test, tester-unified fetch floor 0.8.0, adoption notes (9cf84316d)
- fix(topos): review fixes for E2 (B1 generator exemption, B2 hash-pinned augeaswrap wheel kept out of the lock, N1-N6) (c255891ac)
- fix(tester-unified): wait for wheel identity parser (b3ace5dc1)
- fix(tester-unified,wheel-builder,cmru): TB-07, TB-08, TB-10, TB-11, TB-12 (88c851870)
- fix(patchseries): close patch stack review findings (f88ad3844)
- fix(tester-unified): review round 3 - both fetchers stage atomically and exclusively (temp name + link(2), partial removed on failure, OSError is a refusal); runbook states the orchestration file's release order and names the cmru-first wave as the deviation; first-party test also refuses a global PIP_UPLOADED_PRIOR_TO (b624fd876)
- fix(tester-unified): review round 2 - a truncated download or an unwritable staging dir is a refusal, not a traceback; exclusive create for the staged wheel; --help explains the published/age options; tester-base docs-sync lane survives the pin switch (22b963b7f)
- fix(tester-unified): review round 1 - one EXIT trap covers the published staging dir on every path, fetch only after cheap checks, script-level tests, pointer URL allowlist, warn on age without --no-cache (6dd233519)
- fix(tester-unified): pin cli-extended 0.5.0 (the pinned 0.3.0 GitHub release no longer exists) (39d8c9482)
- fix(run-gate): restore 24.0.0 history and bind tester base before build (5d5800bce)
- fix(run-gate): bind bootstrap image inputs to verified wheel bytes (eeb4e461b)
- fix: close release-wave followup findings (08632f747)
- fix: close release-wave review findings (49e4be092)
- fix(tester-unified): probe Run-Gate venv entrypoint explicitly (2c9f6be37)
- fix(ciu): bind enrollment gate to tester Run-Gate wheel (fcffeee8c)
- fix(ciu): run enrollment gate in isolated tester (bcb0e04d6)
- fix: bind image builds to exact source identity (a0ad6f40d)
- fix(cmru): W2-PKG4 review fix round 1 (bootstrap dist-info, https redirects, pinned image, skill symlink) (eedf2f164)
- fix(assay): refuse deeply nested analysis JSON and expose captured failures (b48e873d1)
- fix(tester-unified): preserve host-visible tmp for judges (b3f3d5c30)
- fix(tester-unified): keep temp outside git namespace (f336dbffd)
- fix(tester-unified): share admission and isolate temp (000f55ba9)
- fix(tester-unified): isolate temp without mount collisions (3d6c050dc)
- fix(tester-unified): give the run-uid a full identity (passwd+group+HOME+XDG) (da0e2e913)

### Changed
- tester-unified: carry wordpress-salvage runtime closure for the LIVE lane (a7b1e39cb)
- P-core-12 final-review fixes: DESIGN-DECLARED-PREFLIGHT names estate-lint (not a test-policy lane), tester-unified conftest premise, KI-194 residual and layout limits (f8b5b4b73)
- P-core-12 r1 fixes: estate-lint lane guards PYTHONPATH under set -u, README lane command, KI-190 layout sentence, 'seven' heavy-last files, conftest wording (7b8b27811)
- docs and backlog: estate-lint owns the estate checks, budget tests slimmed (P-core-12 subtask 4) (6c779c3b4)
- tester-unified judges its own image suite (pure move, KI-194/P-core-12 subtask 1) (0f64aaa5f)
- Defer estate-test-policy wheel installation (779e6730a)
- Pin tester-unified wheels and install bootctl (c0b52e4cd)
- debian-rollback: add state IDs and target ISO variants (eac530853)
- Add CIU KSM preload to ephemeral Run-Gate lanes (fe428ce6e)
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)
- chore: retire modern-debian-tools-python-debug; mdt-cockpit is its successor (2015c4e00)
- Add combined resource settings and IO sync delivery (da11e76b7)
- Add patchseries and Wings stack provenance (30e0d9868)
- tester-unified: Docker's pinned docker-compose-plugin instead of Debian's docker-compose (INT-01 D-006 decided) (2f33410e2)
- INT-01 fix round 2: base pull, marker guard, tester-base identity (reviews A-13..A-17, B-08, B-09) (792bcadc9)
- Gate-image base decisions and docs triad (review A-02, A-03, A-04, A-07, A-08, A-10, B-01, B-02, B-03) (0f3d2ba44)
- tester-unified: userland installs precede the source-built cmru wheel; fix a fixture stage (INT-01) (b83317d21)
- tester-unified: install the real systemctl client (INT-01 semantic-overlap fix) (e4c1872f2)
- tester-unified: node 26 ships no corepack; copy node, npm and npx only (709f4f7d9)
- tester-base: cmru versions records the pinned tag and digest (D-004); pins test compares the Dockerfile literals to the record (38e4ce116)
- tester-unified: no systemctl stub, node from the official image (D-001, D-004), host lanes off the root environment (D-002), R5, R7 (c3bd7f916)
- tester-unified: install nodejs (D-004): two pwmcp runtime-gateway tests skip without node (03efc1096)
- tester-base/tester-unified docs: record what the T8 skip-diff found and where each answer lives (7dd9033de)
- tester-unified: install zsh (D-003): test_path_hook's zsh cases are silently uncollected without it (f8e9864b4)
- tester-base/tester-unified: explicit systemctl stub (D-001) and pycache guard (D-002) found by the T8 skip-diff; topos backlog TP-SYSTEMCTL (262cb9c30)
- tester-base docs: build commands that work with the estate's remote default builder (2efd408ab)
- tester-base: minimal gate base image; tester-unified, wheel-builder and run-gate host move onto it (MDTC-02 T1-T5, T9) (d8f5fda2f)
- chore(gates): declare mutation resource ceilings (da06e52de)
- reap gate descendants before PID exhaustion (b552e0e28)
- chore: land run-gate root and dev-gates migration (41c1cafb3)
- cmru: centralize estate release policy (2281181ad)
- ciu: adopt isolated 100 percent coverage gate (128b8765f)
- build(cmru,mdt): containerize wheel-build, retire ad hoc repo venv, add host-escape (7a7d9b8ce)
- revert(nyxloom): restore SP01/RP01/SP02/SP04/LP01 tree clobbered by daemon commit 31dffbf (4caac9171)
- refactor: rename groop -> topos (deep, vbpub) (2860d3f53)
- refactor: rename handoffctl/handoffctl2 -> nyxloom (deep, vbpub) (d7e553a0d)
- refactor(tester-unified): derive test closure from pyprojects (SoT), python 3.14 (a3d5ed3c3)

### Documentation
- docs(tester-unified): describe the split developer and release base defaults (23ccd9e18)
- docs(tester-unified): tighten the builder runbook after review (f1a9e3f44)
- docs(tester-unified): rebuild the image after every Run-Gate release (checklist) (6d6212754)
- docs(tester-unified,wheel-builder,tester-base): runbook promotes both images, keeps rollbacks and selects by id; release order, bootstrap and failure modes written down; wheel-builder comment stops claiming every backend is pinned; backlog TB-08..TB-12 (0df37955d)
- docs(tester-unified): README build env vars, local-builder note, cli-extended pin pointer (found rebuilding 2026-10-27) (96297ecbb)
- docs: load tester image from remote builder (6b8615c5d)
- docs(cmru): CMRU-FLOOR C1 - cli-extended floor text 0.2.0 -> 0.3.0 (UPGRADING, tester-unified README, findings remedy, SPEC) (6bc3f860c)
- docs(gates): describe source-backed assay image (82bd569a6)
- docs(soulmask): persist measured startup console markers + phase timeline (31dffbf10)

### Testing
- test(tester-unified): execute the developer-base default (053047be2)
- test(tester-unified): prove the image release regimes and builder inputs (1cde94c88)
- test(tls-edge): include CLI dependencies in tester image (febc2c16b)
- test(cmru): align image checks with Run-Gate wheel build (fb2a502a6)
- test(gates): make source-backed assay runnable in tester (ed7884d7d)
