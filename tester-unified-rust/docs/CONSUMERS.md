# Using tester-unified-rust

Declare the central Run-Gate environment `tester-unified-rust` and set
`network = "none"` on each Rust Cargo lane. The environment binds container
placement to the host's `CGROUP_PARENT_DEV_GATES` value; it has no fallback.
The Run-Gate lane owns the container network boundary.

From the repository root, build the local bootstrap image with:

```sh
nice -n 19 tester-unified-rust/build-image.sh
```

The script requires the host-injected gates slice, runs CMRU's host-systemd
preflight, builds with the managed BuildKit builder, and verifies the image
labels against `tester-base:local`, the digest-pinned Rust toolchain stage, and
the registry-set digest of
`hostobs/Cargo.lock`. Image builds use network access for `cargo install` and
`cargo fetch --locked`; lane containers do not have network access.

`--base-image IMAGE` and `--rust-image TAG@SHA256` select non-default inputs.
The release helper uses these to pass the released records from
`tester-unified-rust/cmru.toml`; a developer can use them to test an explicit
local or released base without moving `tester-base:local`.

The builder is selectable: `--builder NAME`, else the environment variable
`TESTER_UNIFIED_RUST_BUILDER`, else the default `mdt-managed` (NAME matches
`^[A-Za-z0-9][A-Za-z0-9._-]*$`; anything else is refused with exit 2 before any
docker call). Hosts without the managed builder, such as the gate host v1001 and
its cockpit container, which only have the `default` docker-driver builder, run
`build-image.sh --builder default ...`; the script never creates a builder.
The scripts take a slice-name input (`--cgroup-parent dev-gates.slice` or
`CGROUP_PARENT_DEV_GATES`) and derive the cgroup PATH for `docker buildx build
--cgroup-parent` themselves (systemd dash expansion: `dev-gates.slice` becomes
`dev.slice/dev-gates.slice`); the CMRU preflight and every `docker run` get the plain
name, which the systemd cgroup driver requires there. Measured on v1001 (2026-11-18,
docker cgroup driver systemd) with the docker-driver builder `default` only: with the
path form the BuildKit RUN-step processes run in
`/dev.slice/dev-gates.slice/buildkit/<id>`, inside the governed slice; with the plain
slice name they land in the ungoverned root-level `/dev-gates.slice/buildkit`
(`memory.max` is `max`). Other builders (`mdt-managed`, the docker-container driver):
not measured, verify the placement (`/proc/<pid>/cgroup` of a RUN-step process).
`--builder` changes nothing else:
`--cgroup-parent` stays required, the CMRU preflight, build arguments and label
checks are unchanged, and the script prints `builder=<name>` before it builds.

The CMRU preflight (`cmru tester-gate`, run by the script as its governance
check and never skipped) calls `discover_git_root` and refuses outside a git
worktree, so the checkout the script runs in must be a git repository or linked
worktree. A plain `git archive` export needs `git init && git add -A && git
commit` first (a local one-commit repository is enough, no remote). The
preflight uses the selected base image directly (`tester-base:local` for a
developer build or the recorded released `tester-base` for a release), plus
the digest-pinned probe image (`CMRU_TESTER_CGROUP_PROBE_IMAGE`) present or
pullable on the daemon, python3 >= 3.11 (`tomllib`), and
`hostobs/tools/verify-crate-cache.py` plus `cmru.orchestration.toml` in the
checkout.

### Release

The image has a registered CMRU release path:

```sh
cmru release tester-unified-rust
```

`prepare` builds one private candidate from the released first-party
`tester-base` and external Rust toolchain tag+digest records. `run-tests`
selects that candidate through `RUN_GATE_TESTER_UNIFIED_RUST_IMAGE` and runs
the registered `selftest` lane. The `build` step gives the exact tested image
`:latest` and its immutable version name; `push` publishes `:latest` first
and `:<VERSION>` last, then verifies the served digests. Do not hand-tag or
hand-push the image.

Consumers may select a published image without changing the lane contract:

```sh
export RUN_GATE_TESTER_UNIFIED_RUST_IMAGE=ghcr.io/volkb79-2/tester-unified-rust:<VERSION>
```

Prerequisites for a build on the gate host v1001, run inside its cockpit container:
- the digest-pinned probe image is present locally by its exact digest ref (the probe
  runs with `--pull=never`): pull it once with `docker pull <image>@sha256:<digest>`
  on the host daemon, then check `docker image inspect <that exact ref>`;
- the export is a git repository (`git init`, one commit) owned by uid 1003:1003, and
  the build runs as that uid (`docker exec -u 1003:1003`): the preflight's probe
  container runs as the image uid and creates `.cmru/` in the checkout, and git refuses
  a repository owned by another uid;
- `BUILDX_CONFIG` points at a private directory writable by that uid (the cockpit's
  `~/.config/docker/buildx` is root-owned);
- `--builder default` (or `TESTER_UNIFIED_RUST_BUILDER=default`) and
  `--cgroup-parent dev-gates.slice` (the slice name; the script derives the buildx path
  form); with this builder the build is governed by the slice (measured), and no other gate
  runs on the host meanwhile.
  Still watch the governed slice's `memory.current` (a build peaked at 3.3 GB).

In a Rust workspace, route all Cargo calls through a checked wrapper that
invokes `/usr/local/bin/verify-crate-cache` first, then sets
`CARGO_NET_OFFLINE=true` and calls Cargo with `--locked --offline`. The image
carries the hostobs lock's crate closure. A different workspace lock must be
included in a reviewed image rebuild before its lane can pass, with one
exception by design: a lock edit that only touches workspace members (a path
dependency between workspace crates) leaves the image identity unchanged and
needs no rebuild.

### Image identity

The identity baked into the image is the registry-set digest of the lock: the
sha256 of `lock-version N` followed by one sorted line per package that has a
`source` (`name version checksum`, plus the source text when it is not
crates.io; `-` for a missing checksum). Workspace members have no `source` and
are excluded. `python3 hostobs/tools/verify-crate-cache.py
--print-registry-digest --lock PATH` prints it; `build-image.sh` and the
Dockerfile both call that one function. Names: build arg
`HOSTOBS_LOCK_REGISTRY_SHA256`, image label
`org.vbpub.tester-unified-rust.hostobs-lock-registry-sha256`, baked file
`/usr/local/share/hostobs-Cargo.lock.registry-sha256`, wrapper flag
`--baked-registry-sha256`. The crates.io-only rule, the per-archive manifest
check, the "lock registry set equals the baked manifest set" check and the
on-disk archive sha256 recheck are unchanged.

### Which image runs what

An image is self-consistent: its baked verifier and its baked digest file
belong together. `tester-unified-rust:local` carries the whole-lock verifier,
`hostobs-Cargo.lock.sha256` and the old label, and it refuses any lock byte change.
Lane files that only call the baked `/usr/local/bin/verify-crate-cache "$PWD/Cargo.lock"`
work on both images (that call is unchanged), but a lock edit, even workspace-only,
passes only on an image built from this source.

The central `tester-unified-rust` environment in `run-gate.root.toml` names
`tester-unified-rust:rs-20261124b` (registry-set identity; `rs-20261124` and `rs-20261118` stay tagged on the hosts for rollback). `:local` is the older
whole-lock image; it is re-pointed to the new tag only after every Rust lane has passed
on it. A new tag is built with `build-image.sh --tag tester-unified-rust:<new>` and
adopted by changing that one `image` line. The project-local environment in
`tester-unified-rust/run-gate.toml` carries the release-candidate selector;
`scripts/release_image.py gate` uses it to test the private candidate.

### Developer container (not a gate)

`tester-unified-rust-dev` is built ON this image (`build-dev-image.sh`) and is used only through
`hostobs/tools/dev`; no lane selects it. See [`DEV.md`](DEV.md). Its evidence value is none: a
lane on a committed head is the only gate evidence.

The `selftest` lane in this project checks the precheck, lint-boundary guard,
crate-floor tool, and shell entrypoints. Hostobs's `lint` and `selftest` lanes
exercise the real Cargo toolchain and cache on `network = "none"`.
