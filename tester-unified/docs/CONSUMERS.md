# tester-unified consumers

## Running a project gate

From a vbpub checkout or linked worktree, keep the gate command after `--` so
its argv is passed without a second shell parse:

Build the Run-Gate wheel from the checkout, then use the supported image
builder (see the [image build steps](../README.md#tester-unified)). The builder
passes the exact wheel bytes through a named BuildKit context, checks its
version and digest, and installs that wheel into the image. It requires
`$CGROUP_PARENT_DEV_GATES` or `--cgroup-parent`, verifies the host slice through
CMRU's `tester-gate` probe, passes the same parent to Buildx, and checks the
loaded image labels against the wheel's version and SHA-256. With an explicit
`--base-image`, the unprivileged preflight uses that image, so the first tester
image does not depend on an existing `tester-unified:local` image. The
privileged host-systemd probe remains digest-pinned and pull-disabled.
CMRU release steps inject the required tester settings; a direct shell build
must export `CMRU_TESTER_MEMORY`, `CMRU_TESTER_MEMORY_SWAP`,
`CMRU_TESTER_CPUS`, `CMRU_TESTER_PIDS_LIMIT`, and
`CMRU_TESTER_CGROUP_PROBE_IMAGE` from `cmru.orchestration.toml`. The probe
image must already be available locally.

The default base is the local `tester-base:local` (build it with `cmru/build-initial-standalone.sh`, or with
`docker buildx build --load --build-arg TESTER_BASE_SOURCE_HASH="$(cd tester-base && sha256sum Dockerfile ksm-optin.c | sha256sum | cut -d' ' -f1)"
-t tester-base:local tester-base/`: without that argument the image's source-hash label is empty and the bootstrap
script reads it as stale; a missing base fails the build). tester-unified and
wheel-builder reset the inherited `org.vbpub.tester-base.*` labels, so only a real tester-base build carries them. For a zero-release
bootstrap you may instead choose the upstream Python base explicitly, so building the gate image does
not require any published vbpub image. Bootstrap CMRU
and cli-extended from this checkout first, then pass the digest that command
prints for its source-built cli-extended wheel:

```bash
SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CMRU=0.0.0+bootstrap.source \
  CMRU_BOOTSTRAP_CLI_EXTENDED=source cmru/build-initial-standalone.sh
cp libraries/cli-extended/dist/cli_extended-*.whl tester-unified/local-wheel/
CLI_EXTENDED_SHA256='<source-wheel sha256 printed by the bootstrap command>'
tester-unified/build-image.sh \
  --base-image mcr.microsoft.com/devcontainers/python:3.14-trixie \
  --cli-extended-resolve local \
  --cli-extended-wheel-sha256 "$CLI_EXTENDED_SHA256" \
  --wheel-dir run-gate-project/dist \
  --tag tester-unified:bootstrap
```

Every image carries an `org.vbpub.cli-extended.wheel-sha256` label naming the exact
`cli-extended` wheel it installed, and `build-image.sh` fails if that label differs from the
expected digest. Its `org.vbpub.tester-unified.base-image` label names the base the image
was built FROM, and the builder likewise fails unless it equals `--base-image` (or the
builder's `tester-base:local` developer default when that flag is omitted):

```bash
docker image inspect --format '{{index .Config.Labels "org.vbpub.tester-unified.base-image"}}' \
  tester-unified:bootstrap
```

The image also installs `libeatmydata1` and labels the readable library path
as `org.vbpub.tester.eatmydata-lib`. Inspect it with:

```bash
docker image inspect --format '{{index .Config.Labels "org.vbpub.tester.eatmydata-lib"}}' \
  tester-unified:bootstrap
```

Run-Gate uses that label only when an ephemeral lane opts into
`io_sync = "relaxed"` (or the lane is invoked with `--io-sync relaxed`). The
builder refuses an unsupported architecture or a library path that is not
readable in the image. Strict is the default; durable lanes cannot be
relaxed. The generated `/etc/ld.so.preload` mount is lane-scoped and
read-only. See [Run-Gate's resource settings](../../run-gate-project/CONSUMERS.md#combined-resource-settings).

After a real `cli-extended` release, rebuild with
`--cli-extended-resolve latest --cli-extended-wheel-sha256 "$PUBLISHED_SHA256" --no-cache`
(`latest` is refused without the published digest) or with `pinned` once the Dockerfile's
pinned defaults name the released asset.

Before running a release gate, point Run-Gate at the immutable image ID:

```bash
RUN_GATE_TESTER_UNIFIED_IMAGE="$(docker image inspect --format '{{.Id}}' tester-unified:bootstrap)"
export RUN_GATE_TESTER_UNIFIED_IMAGE
```

```bash
tester-unified/run --workdir run-gate-project -- run-gate selftest
tester-unified/run --workdir run-gate-project -- run-gate --base BASE_SHA assay-r1
```

### Invoking Run-Gate from a CMRU step

When CMRU has already started this image for a declared workflow step, invoke
the installed console script directly:

```console
$ run-gate enroll
```

The image installs the exact Run-Gate wheel into `/opt/tester-venv`; that venv
is first on `PATH`. The selected checkout provides `run-gate.toml` and the
worktree being judged. This console command is available to the non-root tester
user and does not depend on a script path inside the project's directory.

Assay's offline wheel/self-hosting phases can run through the same launcher:

```bash
tester-unified/run --network none --workdir "$WORKTREE/assay" -- \
  bash "$WORKTREE/assay/tools/tester-unified-gate.sh" --inner "$WORKTREE"
```

`WORKTREE` is the absolute, committed checkout to judge. The `--inner` driver
builds its exact-OID wheel and temporary environments within this container;
it launches no second outer gate container. Preserve the resulting launcher
directory and consume it with `assay analyze launcher DIRECTORY
--expected-commit HEAD` or as a named input to `assay analyze receipt`.
`--network none` is the only explicit network selection, is verified against
Docker inspect and recorded in `launch.txt`. See
[why offline gates share the launcher](DESIGN-GUIDE.md#offline-gates).

For a linked worktree, invoke that worktree's launcher or give an absolute
workdir. The launcher derives the enclosing workspace bind and records the
exact commit, temp root, and container facts it used.

The image must be rebuilt from the same checkout after changing Assay's
`[build-system]` requirements. Internal vbpub lanes leave `assay_command` and
`pins` out of `run-gate.toml`; run-gate installs the selected worktree's
`assay/` source into the image's writable `/opt/tester-venv` and the verdict
records the runtime version and source commit.

`tester-unified:local` is a mutable tag shared across worktrees, so a changed
`run-gate-project/` checkout can otherwise be judged by an older wheel. From
the repository root, build the wheel from the selected checkout and rebuild
the image using the supported procedure in the
[tester-unified README](../README.md). CIU's registered lane compares installed
module bytes and console-entry-point targets with the selected checkout and
refuses a stale image.

Alternatively, add a source-match preflight to the consumer's gate. CIU runs
that preflight before its suite and enrollment commands; the failure message
gives the exact rebuild command. If concurrent gates need different Run-Gate
revisions, use distinct image tags; gates using the shared
`tester-unified:local` tag must serialize image rebuilds.

To place evidence somewhere else, use an explicit path:

```bash
tester-unified/run --evidence-dir /workspaces/vbpub/.assay/my-gate \
  --workdir run-gate-project -- run-gate doctor
```

Do not invoke pytest in the cockpit and do not reproduce the launch with a
hand-written `docker run`: the launcher owns the detached `--init` reaper as
well as the cgroup, identity, mounts, and wait/log collection. If the launcher
refuses pressure, cgroup, mount,
socket, image, or concurrency preflight, correct that fact and retry; the
refusal is not a product pass or failure.

See [what the launcher guarantees](../README.md) and
[why those guarantees are required](DESIGN-GUIDE.md#cockpit-and-gate-boundary).

## Running a Go project gate

The image includes the Go toolchain selected in
`wings-patchstack/stack.conf` for Wings' registered Run-Gate lane. The toolchain
is part of the tester-unified image; the lane runs `go build`, `go vet`, and
`go test` directly inside that gate container. It does not start a nested Go
container or request a host Docker socket for integration tests.

From a prepared checkout, the Wings script delegates to the registered lane:

```bash
wings-patchstack/scripts/test.sh pterodactyl
```

Run-Gate resolves and validates `$CGROUP_PARENT_DEV_GATES` through the lane's
`cgroup_slice_env` setting. Direct lane invocation is also supported:

```bash
cd wings-patchstack
run-gate wings
```

## Running an Augeas consumer gate

`tester-unified` provides Debian's `augeas-tools` package. `augeaswrap`'s
`r0-r1` lane uses `augparse` for its overlay-lens checks and `augtool` for
tests against the real Augeas engine. Run the registered lane from the project
directory:

```bash
cd augeaswrap
run-gate r0-r1
```

The lane fails if either executable is unavailable; the test image contract
also checks that Debian's `augeas-tools` package owns both commands.

## Rebuilding the gate image against published tools (release waves)

Run this after a Run-Gate release (and after the tester-base release, so the base is a registry reference)
and before the next gated release of any other tool. Why the order matters: CMRU's release gate compares the
host's installed Run-Gate judge with the published release and requires the selected image's
`org.vbpub.run-gate.version` / `.wheel-sha256` labels to be that same release (see the
[design guide](DESIGN-GUIDE.md#the-image-that-gates-a-release-published-inputs)); an image built from a
developer `run-gate-project/dist` wheel can never pass it.

1. Preconditions: the Run-Gate release is published (`gh release view run-gate-v<X.Y.Z>` lists the wheel and its
   `.sha256`), the host's Run-Gate judge is that version (`run-gate --version`), and the tester-base release is
   published. After the first tester-base release replace the three base pin sites with its digest reference
   (`ghcr.io/volkb79-2/tester-base@sha256:<digest>`, as reported by `cmru`): the `ARG TESTER_UNIFIED_BASE_IMAGE=`
   default in `tester-unified/Dockerfile`, the `ARG WHEEL_BUILDER_BASE_IMAGE=` default in
   `wheel-builder/Dockerfile` and `[environments.host].image` in `run-gate.root.toml`; run
   `tester-unified/tests/test_tester_unified_image.py` and `tester-base/tests/test_docs_in_sync.py` and commit that on its own.
2. Select `--builder default` (only the docker-driver builder sees a local base; not needed for a
   registry base), and export the resource environment (the values are those of `cmru.orchestration.toml`):
   `CGROUP_PARENT_DEV_GATES`, `CMRU_TESTER_MEMORY`, `CMRU_TESTER_MEMORY_SWAP`, `CMRU_TESTER_CPUS`,
   `CMRU_TESTER_PIDS_LIMIT`, `CMRU_TESTER_CGROUP_PROBE_IMAGE`, `CMRU_TESTER_CGROUP_PARENT`, and
   `CMRU_TESTER_UNIFIED_IMAGE` naming an image that still exists (the preflight probes in it).
3. Build to a branch-specific tag, never the shared one, from a clean checkout of the merged tools:
   `tester-unified/build-image.sh --run-gate-published latest --no-cache --tag tester-unified:wave-<date>`
   (about 4 minutes). It fetches the published wheel, verifies pointer, sidecar and bytes, builds CMRU from the
   checked-out source, resolves every third-party package at least `PIP_MIN_RELEASE_AGE` (14 days) old, and
   re-reads the identity labels. The fetcher caps every response at 64 MiB, retries a transient transport failure
   (three attempts in all) and leaves the digest it verified beside the wheel as `<wheel>.sha256`, which the builder
   compares with its own hash of the staged file. A base that is absent locally is pulled only when its reference
   names a registry host (`ghcr.io/...`, `localhost:5000/...`); a Docker Hub reference (`python:3.14-trixie`) needs
   `--pull-base`, and a bare local tag is never pulled. `wheel-builder` follows the same rule (the age window also
   covers the build backends `cmru handler wheel-build` installs at run time, through the image's
   `PIP_UPLOADED_PRIOR_TO`: a backend pin younger than the window fails that build until it ages, and
   `CMRU_WHEEL_BUILD_AGE_OVERRIDE_REASON="<reason>"` lifts it for one build and logs the reason):
   `docker buildx build --load --no-cache --cgroup-parent "$CGROUP_PARENT_DEV_GATES" -f wheel-builder/Dockerfile -t wheel-builder:wave-<date> .`
4. Verify before promoting: the labels equal the published release
   (`docker image inspect --format '{{index .Config.Labels "org.vbpub.run-gate.version"}}' tester-unified:wave-<date>`,
   and the sha256 label against the release's `.sha256` file), then run a project's registered gate against the
   exact candidate, selected by its immutable id as the README does (a tag can be moved under a running gate):
   `RUN_GATE_TESTER_UNIFIED_IMAGE="$(docker image inspect --format '{{.Id}}' tester-unified:wave-<date>)" run-gate <lane>`
   (the cmru `coverage` lane exercises the image-contract tests and the whole suite).
5. Promote both images with `tester-unified/promote-image.sh --image tester-unified --candidate
   tester-unified:wave-<date>` and `tester-unified/promote-image.sh --image wheel-builder --candidate
   wheel-builder:wave-<date>` (`CMRU_WHEEL_BUILDER_IMAGE` in `cmru.orchestration.toml` names the latter, and cmru
   checks only its kind label, so nothing else notices a stale builder). Each run resolves the candidate to its
   immutable id, keeps the image currently tagged `:local` as `<image>:prev-<date>`, writes the replaced and
   promoted ids to `.assay/promotions/<image>-<date>.json`, and promotes by id. It REFUSES to overwrite an existing
   `prev-*` tag (a second promotion on the same day needs `--date <date>-b`). Roll back with `docker tag
   <image>:prev-<date> <image>:local`. Remove nothing by pattern; use exact tag names.
6. Re-run step 3 to 5 whenever the host's Run-Gate judge changes version, and when a build must pick up newer
   aged third-party releases (`--no-cache` is what re-resolves them).

### Where the rebuild sits in the release order, and the bootstrap

The authoritative order is `cmru.orchestration.toml` (`project_order` with `depends_on`): cli-extended,
cgprofile, run-gate-project, cmru, ciu, assay, topos, nyxloom, pwmcp, tls-edge,
mdt-cockpit, tester-base. `cmru` declares `depends_on = ["cli-extended",
"run-gate-project"]` for exactly the reason below: its gate needs a published Run-Gate that the host judge and the
selected image both carry. **Rebuild this image between run-gate-project and cmru** in that order; no node exists
for the step (TB-09). tester-base is last and nothing depends on it, which is harmless while the consumers default
to the local tag and wrong after the pin switch (TB-02).

Releasing cmru BEFORE run-gate (the 2026-10-27 wave: cmru 7.0.0 first) is a deviation this runbook documents, not
the declared order. It works only because any published Run-Gate satisfies cmru's gate: the host judge stays on the
previous release and `RUN_GATE_TESTER_UNIFIED_IMAGE` selects an image built on it (`tester-unified:prev-20261027`,
24.0.1). The consequences: cmru is gated by the previous Run-Gate, not the one released later in the same wave, and
the image still has to be rebuilt after the Run-Gate release for everything that follows.

Three checks bind a tester image to a Run-Gate, and they agree at exactly one point:

- **cmru's release gate** (`cmru/tools/run_release_gate.py`) requires the host judge to be a published stable
  release and the selected image's labels to be that release's exact wheel. It is the only gate that reads the
  labels; no other project refuses a stale image on its own (backlog TB-09).
- **run-gate's own release** (`run-gate-project/tools/release_candidate.py prepare`) builds its candidate image with
  `--wheel-dir` from the candidate wheel it just built (`tester-unified:run-gate-candidate-<commit>`) and runs the
  selftest in it. That build goes through `cmru tester-gate`'s preflight, which probes in `CMRU_TESTER_UNIFIED_IMAGE`:
  any existing tester-unified, built on the PREVIOUS Run-Gate, satisfies it, and when none exists `--base-image`
  makes the preflight probe in the base instead (the zero-release path in `docs/BOOTSTRAP-FROM-ZERO.md`). That is
  the whole bootstrap: the previous image builds the next one, and the candidate image never has to pass cmru's
  label check.
- **ciu's release gate** (`ciu/scripts/check_run_gate_wheel.py`, run by ciu's `run-tests` step) requires the image's
  installed `run_gate.py` and `run_gate_admission.py` bytes to equal the selected checkout's `run-gate-project/`. A
  published-wheel image therefore gates ciu only while the checkout's `run-gate-project/` is byte-identical to the
  released modules: release ciu before the next edit to `run-gate-project/` lands on main, or ciu waits for the
  next Run-Gate release.

So after a Run-Gate release: install the published wheel as the host judge, rebuild this image with
`--run-gate-published latest`, promote, then release cmru and the consumers. No tool runs or checks the rebuild
step for the non-cmru consumers; this runbook is its only record.

### What fails, and how

- Offline, a 404 (no such release), a 429, an HTML body in place of JSON, a truncated body, or a redirect that is
  not https on a GitHub host: `fetch-run-gate-wheel.py` refuses with one line and `build-image.sh` exits 2 before
  BuildKit starts; the staging directory is removed. There is no retry; rerun.
- `--pip-min-release-age` is parsed by pip itself (`P<n>D`, whole days only; the builder rejects any other spelling
  first). pip applies it per index link: a release younger than the window is skipped, and an index that serves no
  `upload-time` metadata (a bare mirror) fails the install outright instead of ignoring the window. The cutoff is
  taken when pip runs, so an unchanged RUN text can reuse a layer resolved earlier (the builder warns unless
  `--no-cache` is given).
- **First-party packages have no age window** (operator decision 2026-10-27): our own tools (cmru, assay, run-gate,
  ciu, cli-extended, topos, nyxloom, pwmcp, cgprofile, iobench, vmscreen, worktree) are always the latest
  published release; the 14-day rule is for third-party dependencies only. In this stack a first-party package
  never meets an aged pip: cli-extended and the Run-Gate wheel are fetched as published releases and installed
  `--no-index --no-deps`, cmru is built and installed offline from the copied source, `gen-requirements.py` refuses
  every first-party name on the index-bound path, tester-base runs no pip, and wheel-builder's two aged installs
  are `pip` and `build`. `tester-unified/tests/test_tester_unified_image.py::test_the_age_window_never_applies_to_a_first_party_package`
  fails if any of that changes.
- An exact `==` pin in a project's pyproject (assay's `packaging`, `hypothesis` and `pytest-cov`, nyxloom's
  `questionary`) that is younger than the window fails the build. That is the policy applied, not a builder fault.
