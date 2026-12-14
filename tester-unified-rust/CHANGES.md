# Changelog

## [Unreleased]

<!-- cmru: release history -->

## [0.1.0] - 2026-12-14
<!-- cmru: generated -->
<!-- cmru: source-end=1e0025177f480ef74183f6aa2990ff20f4ce0d3d -->

### Added
- feat(tester-unified-rust): add released image regime (99092eb16)
- feat(rust): add offline tester image and hostobs baseline (B242) (49633252d)

### Fixed
- fix(tester-unified-rust): stop inheriting tester-base OCI identity (e9eab4abd)
- fix(tester-unified-rust): derive the zero-age base policy (896f4c8d7)
- fix(tester-unified-rust): complete the injected toolchain setup order (98ffb54c1)
- fix(tester-unified-rust): record the explicit zero-age base policy (9928c923c)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(hostobs): P-hostobs-09 r1: conformance binary path, contract test, config key names (203ac685c)
- fix(hostobs,tester-unified-rust): P-hostobs-08 review r1 fixes (a97ae5a4d)
- fix(rust): lock cargo deny to the image graph (bc3e2dba7)
- fix(rust): scope cargo-deny to the imported lock (4a514fb21)
- fix(rust): mark workspace lane scripts executable (f70b614e8)
- fix(rust): repair initial selftest guards (a849c95d2)

### Changed
- refactor(hostobs): P-hostobs-12: r1 fixes (serve cast lints, floor 98/96, WIRE hub path, nits) (eb9151fd5)
- refactor(hostobs): P-hostobs-12: docs, lints, assay and floors follow the move (cbbf65a9a)
- build: point the hostobs dev profile and docs at rs-20261124b (P-hostobs-09) (3bc01d21f)
- build: move the Rust lanes and tools/dev to rs-20261124b (8aa6ef29f)
- build: move the tester-unified-rust lanes and hostobs tools/dev to rs-20261124 (P-hostobs-08) (00895b3e4)
- hostobs: declare the hand-run Rust R2 lane assay-r2 (assay B245 U8b) (f67bd5470)
- tester-unified-rust: scope the governed-build claims to the measured builder, make the UTF-8 locale test bite, narrow the old-text test (7e7ab22a9)
- tester-unified-rust: derive the buildx cgroup path from the slice name so image builds run inside the governed slice (b1200c990)
- hostobs: conformance lane review round: contract test expects four lanes, stale manual-run statements, WIRE.md version rule and D-W15, lane script (cf9e48e94)
- build-dev-image: say plainly that a docker-driver build is not in the governed cgroup (measured on v1001), docs and tests follow (96513177e)
- hostobs dev: no lock descriptors or auto-gc in host helpers, base image behind a content-named tag with a layer-stack check, exit-124 wording, parallel and first-call caveats (6c4d50be3)
- tester-unified-rust: test that a non-hex HAVE line from the host is ignored (62a0f8ec9)
- tester-unified-rust: dev tests for the global lock, stale cid, stop/clean under a sync, deadline, bounded limit, hostile host lines (fbf7ee43b)
- hostobs/tools/dev: host-global lock, early cid reset, stop/clean lock, in-container deadline, bounded mem limit variable, validated host data; build-dev-image FROM the base id (310474f9a)
- docs+run-gate: state the Rust lane image after the switch; drop the unused parallel environment (06626c523)
- run-gate: point the tester-unified-rust environment at tester-unified-rust:rs-20261118 (12e9e0183)
- tester-unified-rust: dev tests with hostile inputs, a faithful hx stub and an executed build-dev-image.sh (b75db18a9)
- hostobs/tools/dev: review fixes (quote every word, bounded limits, read-only .git, hardened sync, fail-closed gates, per-worktree lock, runtime limit, stop) (837e63177)
- tester-unified-rust: docs state the cgroup pass-through as unverified, list preflight needs (ff546baf4)
- tester-unified-rust: locale-proof builder name check, harden builder tests (af6100048)
- tester-unified-rust: stub-driven tests for the dev container wrapper and image sources (68d37bd1c)
- tester-unified-rust: dev layer image (Dockerfile.dev) and build-dev-image.sh (d4fcc753b)
- tester-unified-rust: selectable BuildKit builder for build-image.sh (5b5964949)
- tester-unified-rust tests: assay-r1 locked/offline, floors ratchet, exact fractional floors (87e35bab1)
- verify-crate-cache: read and parse the lock once, digest from the same document (6ad1beaf0)
- tester-unified-rust tests: follow the current floors and write-guard text (beebf2bca)
- tester-unified-rust: lock identity is the registry-set digest, not the whole Cargo.lock (55ae0d9f0)
- tester-unified-rust: pin the CMRU_TESTER_* handoff behaviourally and quiet shellcheck SC2163 in build-image.sh (136aac96c)
- cmru, tester-unified-rust: make the estate scan git-tracked and pass tester-gate bounds by environment (KI-172, KI-173, KI-174) (26d60e2cc)

### Documentation
- docs(tester-unified-rust): DEV.md keeps the image build, toolchain, vetting and debugging; the wrapper sections point at scripts/controller/docs/DEV.md (P-plat-02) (895db6817)
- docs(tester-unified-rust): the dev layer builds on the id of --base; use the image the lanes name (dc25df00c)
- docs(DEV): global lock, parallel mode, stop/clean under a sync, in-container deadline, local mode limits, FROM the base id (1c2019541)
- docs(tester-unified-rust): the docker driver honours --cgroup-parent; list the v1001 build prerequisites (ecd352dcb)
- docs(DEV): read-only .git and hardening, bounded limits, runtime limit, stop, builder and record, no history narration (ca00e794e)
- docs: developer container (DEV.md) and pointers from the READMEs, CHANGES and CONSUMERS (8196f781f)
- docs: deployed :local still checks the whole lock; unused patch entries (4ba857ef6)
- docs: registry-set image identity, which image runs what, rollout order (4ad509372)

### Testing
- test(tester-unified-rust): align the lane with the new final stage (ae2004788)
- test(tester-unified-rust): drop the old dev-wrapper tests (replaced by scripts/controller/tests/test_dev.py), keep image/build tests, add hostobs shim tests (P-plat-02) (c1f3d89ec)
- test(rust): match the locked file precheck (3ad2a4882)
- test(rust): assert cgroup placement for both builds (2f6830988)
- test(rust): bind image lock and cgroup prechecks (45b4d0e94)
- test(rust): reject lock entries absent from the cache (217e7869e)
- test(rust): cover cache identity failure modes (1f87d5930)
- test(rust): exercise every write capability token (cc21d0d8b)
- test(rust): reject missing crate floors (7db350982)
- test(rust): enforce workspace policy boundaries (25de77c66)
- test(rust): separate cache identity controls (4d0700a53)
- test(rust): isolate lock checksum oracle (c96c51c94)
- test(rust): isolate cache rejection oracles (d7c936af8)
- test(rust): bind central lane environment guards (47572af6a)
- test(rust): cover malformed crate cache rows (d87ba26e7)
- test(rust): exercise cache and offline policy guards (a8db9eec1)

<!-- cmru: pending release notes begin -->
### Changed

- **The final image now starts from the first-party `tester-base` instead of the upstream Rust image.** The digest-pinned `rust` image remains a separate `cargo-tools` stage; its `/usr/local/cargo` and `/usr/local/rustup` trees are copied into the final filesystem. This lets releases consume the released, internal, zero-age `tester-base:0.2.0@sha256:940c...` record while keeping the external Rust toolchain under the estate's 14-day age rule. Developer builds default to `tester-base:local`.
- The image lock identity is the registry-set digest (`lock-version N` plus one sorted line per package with a `source`; workspace members excluded) instead of the sha256 of the whole `hostobs/Cargo.lock`, so a path dependency between workspace crates needs no image rebuild. One function in `hostobs/tools/verify-crate-cache.py` defines it, exposed as `--print-registry-digest --lock PATH`; the Dockerfile and `build-image.sh` call it. Renamed: build arg `HOSTOBS_LOCK_REGISTRY_SHA256`, label `org.vbpub.tester-unified-rust.hostobs-lock-registry-sha256`, baked file `/usr/local/share/hostobs-Cargo.lock.registry-sha256`, wrapper flag `--baked-registry-sha256`; `build-image.sh` prints `hostobs_lock_registry_sha256=`. The `tester-unified-rust` environment in `run-gate.root.toml` names the image built from this source, `tester-unified-rust:rs-20261118`; `tester-unified-rust:local` keeps the whole-lock identity until it is re-pointed.

### Fixed

- **The buildx cgroup path is derived from the slice name; with the docker-driver builder `default` on v1001 the build runs inside the governed slice.** Measured ONLY there (v1001, 2026-11-18, docker cgroup driver systemd, docker-driver builder `default`); any other builder, `mdt-managed` (the `build-image.sh` default) included, was not measured: verify its placement via `/proc/<pid>/cgroup` of a RUN-step process. `docker buildx build --cgroup-parent dev-gates.slice` put the BuildKit RUN steps in the ungoverned root-level `/dev-gates.slice/buildkit/<id>`, while the path form `dev.slice/dev-gates.slice` puts them in `/dev.slice/dev-gates.slice/buildkit/<id>`, inside the governed slice; `docker run` takes only the slice name (the path form is refused: `invalid slice name`). `build-image.sh` and `build-dev-image.sh` still take ONE input, the slice name (`--cgroup-parent` / `CGROUP_PARENT_DEV_GATES`), validate it strictly (letters, digits, underscore, single `-` between non-empty components, ending `.slice`; anything else is refused with exit 2 before any docker call) and derive the path by systemd dash expansion (`a-b-c.slice` becomes `a.slice/a-b.slice/a-b-c.slice`): `docker buildx build` gets the path, every `docker run` (the dev-image probes) and the `cmru tester-gate` preflight get the name. The earlier `build-dev-image.sh` NOTE and docs that called the build ungoverned (and the path form untested) are replaced by this measured result. Tests: `tests/test_image_contract.py` (`SliceCgroupPathTests`, argv pins), `tests/test_dev_environment.py`.
- The `selftest` guard tests follow `coverage-floors.toml` (per-crate floors) and the current write-guard message, and the lane-set test knows `assay-r1`; they were red at the merge base.
- `build-image.sh` passes the `cmru tester-gate` bounds through `CMRU_TESTER_*` variables instead of shell-expanded option values, so the estate argv check in cmru parses the invocation (KI-173).

### Added

- CMRU OCI-image release machinery: `VERSION`, `cmru.toml`, and
  `scripts/release_image.py`. The helper builds one private candidate from the
  released tester-base and Rust toolchain records, gates that exact image with
  the `selftest` lane, applies version tags without rebuilding, and verifies
  registry digests before reporting a push.
- **Developer layer image source** `Dockerfile.dev` (`FROM` the content-named tag of the id of the `--base` image, default `tester-unified-rust:local`, adds gdb, strace, procps, less, ca-certificates, rust-src and rust-analyzer on the already installed toolchain; the build fails if `rustc -vV` changes) and `build-dev-image.sh` (`--tag`, `--base`, `--builder`, `--cgroup-parent`, `--record FILE` for the 14-day vetting). Source only: no image was built; the gate image is unchanged. Use and limits: `docs/DEV.md`; wrapper: `hostobs/tools/dev`; tests: `tests/test_dev_environment.py`; the `selftest` lane also `bash -n`s the new scripts.
- `build-image.sh --builder NAME` (environment `TESTER_UNIFIED_RUST_BUILDER`, option first, default `mdt-managed`) selects the buildx builder for the preflight inspect and the build, for hosts that only have the `default` docker-driver builder (v1001); invalid names are refused with exit 2 before any docker call, `--cgroup-parent` stays required, and `builder=<name>` is printed before the build. Nothing else changes (the cgroup spelling of the build is described under Fixed). The builder-name check runs under `LC_ALL=C` so it is locale-proof.
- Added the dedicated Rust gate image with a lock-bound offline crate cache, cache precheck, and registered selftest lane.
<!-- cmru: pending release notes end -->
