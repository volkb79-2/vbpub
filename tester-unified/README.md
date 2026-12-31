# tester-unified

`tester-unified` is the vbpub gate environment. The devcontainer is only the
cockpit used to launch it; pytest and the actual gate command run in the image.
The image carries Python 3.14, Node.js for pwmcp, and the Go toolchain selected
by Wings' `PTERODACTYL_GO_IMAGE`; Go tests run inside the same registered gate
container, with Run-Gate setting its cgroup placement. See the [design guide](docs/DESIGN-GUIDE.md#userland-added-on-top-of-the-base)
and [consumer examples](docs/CONSUMERS.md#running-a-go-project-gate).

The image also includes Debian trixie's `augeas-tools` package (`augtool`,
`augparse`, `augmatch`, and `augprint`) for `augeaswrap`'s lens checks and real
Augeas tests. See the [design guide](docs/DESIGN-GUIDE.md#userland-added-on-top-of-the-base)
for why these tools live in the shared gate image and the
[consumer guide](docs/CONSUMERS.md#running-an-augeas-consumer-gate) for the
registered lane invocation.

The image includes Debian trixie's `xorriso` package for debian-rollback's
registered offline lane, which builds NoCloud seed ISOs and extracts their
bootloader markers. The lane fails if the real ISO packing tool is missing.

The image includes Debian trixie's `systemd-boot-tools` package for T6
(`debian-rollback`), which invokes `/usr/bin/bootctl`. The build proves the
binary is executable, is owned by the package, and answers `bootctl --version`.

The image is built FROM `tester-base` (the minimal gate base: `python:3.14-trixie` +
docker client + minisign + shellcheck; see `tester-base/README.md`), through
`ARG TESTER_UNIFIED_BASE_IMAGE`. The Dockerfile's committed default is the released
tag+digest; `build-image.sh` explicitly selects `tester-base:local` for developer builds
and `scripts/release_image.py` passes the committed release record. There is no implicit
fallback. The argument keeps the name Run-Gate 24.0.1's release
preparation parses. It no longer derives from the MDT cockpit image, so a cockpit release
cannot change the gate environment and none of the cockpit's baked release CLIs sit on PATH.
This image adds the `/opt/tester-venv` closure, the uid-1003 identity and the git foreground
maintenance config; its `PATH` starts with `/opt/tester-venv/bin` and the copied
Go toolchain, followed by the base's own.

Things the old cockpit base supplied implicitly are now explicit in this image (the
[skip-diff section of the tester-base design guide](../tester-base/docs/DESIGN-GUIDE.md#what-the-skip-diff-found-mdtc-02-t8-and-where-each-answer-lives)
has the evidence): `zsh` (the mdt-cockpit login-hook tests exercise it and FAIL, rather than lose their
zsh cases, when `MDT_REQUIRE_SHELLS=1` and it is absent), Node.js with npm and npx (copied
from the digest-pinned official `node:26.x-trixie` image; pwmcp's runtime-gateway tests run `node`), Go
(copied from the image selected by `wings-patchstack/stack.conf`; Wings' registered gate runs Go directly
inside tester-unified instead of launching a nested toolchain container), and
the uid-1003 identity, and the real `systemctl` client (Debian's `systemd` package: the cgprofile
placement probe `tools/gate.sh` / `lib/access.py` runs `systemctl show <slice>` inside this image against
the host system bus, which it can reach only when the bus socket and `/run/systemd/system` are mounted;
in a plain container it exits 1, and no systemd runs here). There is deliberately no *fake* `systemctl`:
topos handles an unavailable one itself. See the [DESIGN-GUIDE](docs/DESIGN-GUIDE.md#userland-added-on-top-of-the-base).

Build the Run-Gate wheel from the same checkout first, then build the base and use the
supported image builder to install those exact wheel bytes into the image. The wheel
version and SHA-256 are checked during the build, and CIU's source-match preflight verifies
that the installed wheel modules match the selected checkout. Build the base from the
repository root:

```bash
docker buildx build --load -t tester-base:local tester-base/
# a local-only base needs the docker-driver builder (a remote builder cannot see the local store)
```

`build-image.sh` is the developer-build entry point: its default base is the newest local
resource, `tester-base:local`. Pass `--builder default` when that image exists only in the local
Docker daemon; a remote BuildKit builder cannot see local images. `--base-image` selects another
base explicitly (for example the upstream Python devcontainer, which has no vbpub dependency at
all); the chosen reference is recorded in the
`org.vbpub.tester-unified.base-image` label and compared by the builder. A registry reference that is not
local is pulled first (explicitly, then identified: the id lands in `org.vbpub.tester-unified.base-image-id`);
a registry-less tag such as `tester-base:local` that is absent is refused with how to build it:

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

The Dockerfile installs and checks its required host-facing tools on any base,
installing only what the base lacks. The Docker client is Docker's `docker-ce-cli` (tester-base, MDT
base) or, only when `docker` is absent (the upstream Python base), Debian's `docker-cli`. Compose is
always real `docker compose`: the MDT base ships Docker's plugin, which is kept; on any other base
(tester-base keeps the plugin out, T2) Docker's own `docker-compose-plugin` is installed at an exact
version from a pinned, sha256-checked package (never Debian's unpinned `docker-compose`), and the build
fails unless `docker compose version` answers. CMRU, Assay, project sources, and the exact Run-Gate wheel still come
from the selected vbpub checkout. Set the lane image to its immutable ID before
running release gates:

```bash
RUN_GATE_TESTER_UNIFIED_IMAGE="$(docker image inspect --format '{{.Id}}' tester-unified:bootstrap)"
export RUN_GATE_TESTER_UNIFIED_IMAGE
```

For a release candidate, set the exact planned SemVer before building the
Run-Gate wheel. This 23.x-to-24.0.0 transition uses:

```bash
SETUPTOOLS_SCM_PRETEND_VERSION_FOR_RUN_GATE=24.0.0 \
  cmru handler wheel-build --cwd run-gate-project
```

For an ordinary local image, the wheel's scm-derived version is sufficient:

```bash
cmru handler wheel-build --cwd run-gate-project
```

After either build, build and load the image from that exact wheel. The builder
requires the configured `$CGROUP_PARENT_DEV_GATES` (or an explicit
`--cgroup-parent`), checks the host slice through CMRU's `tester-gate` probe,
and passes the same parent to Buildx. When `--base-image` is supplied, the
unprivileged preflight container uses that image. This lets the first tester
image be built before `tester-unified:local` exists. The separate host-systemd
probe remains digest-pinned and pull-disabled. The builder verifies the loaded
image labels still name the exact wheel version and SHA-256:

The image also installs Debian's `libeatmydata1` package and advertises its
architecture-specific library path as `org.vbpub.tester.eatmydata-lib`.
Run-Gate reads that label only for an ephemeral lane explicitly configured
or invoked with `io_sync = "relaxed"`; the image itself does not set
`/etc/ld.so.preload`. See the Run-Gate
[resource settings consumer guide](../run-gate-project/CONSUMERS.md#combined-resource-settings).

For a direct shell invocation, export the required
`CMRU_TESTER_MEMORY`, `CMRU_TESTER_MEMORY_SWAP`, `CMRU_TESTER_CPUS`,
`CMRU_TESTER_PIDS_LIMIT`, and `CMRU_TESTER_CGROUP_PROBE_IMAGE` values from
`cmru.orchestration.toml`; the probe image must already be present locally.
A direct run additionally needs `CMRU_TESTER_UNIFIED_IMAGE`, `CMRU_TESTER_CGROUP_PARENT` and
`CMRU_TESTER_CGROUP_FORWARD_GATES_VAR` (same file), or the matching command-line options. The
builder refuses every missing input together before downloading or building:

```bash
tester-unified/build-image.sh --builder default --wheel-dir run-gate-project/dist --tag tester-unified:local
```

### Release regime: released base, recorded digest

`tester-unified` is registered in `cmru.orchestration.toml` as an OCI-image project with the
artifact edge `tester-unified <- tester-base`. `cmru release` does not call `build-image.sh` directly:
`tester-unified/scripts/release_image.py` builds once from the committed
`[versions.targets."oci.tester-base"]` tag+digest record under a private per-release tag, gates that
recorded tag with the `suite` lane, then gives the same image `:latest` and `:<VERSION>` names.
`:latest` is pushed first and `:<VERSION>` last; `promote-image.sh` remains a developer-regime
rollback tool only.

### The image that gates a release: published inputs, aged third parties

A `--wheel-dir run-gate-project/dist` image carries a developer build (`24.0.2.dev...`). CMRU's release
gate refuses it: it accepts only an image whose Run-Gate labels are the exact version and sha256 of the
PUBLISHED stable release the host judge came from. The image that gates other tools' releases is therefore
built with the published wheel, staged and digest-verified by `fetch-run-gate-wheel.py`:

```bash
# latest stable (the run-gate-latest pointer), or an explicit X.Y.Z; --no-cache so the aged third-party
# layer is re-resolved rather than reused
tester-unified/build-image.sh --run-gate-published latest --no-cache --tag tester-unified:wave-<date>
```

Three statements of the wheel digest must agree before the build (the pointer, the release's `.sha256`
sidecar, the downloaded bytes). `--run-gate-published` and `--wheel-dir` are mutually exclusive. CMRU itself
stays source-built (`+tester.unified`, installed for its dependency closure; the suites run against the bound
worktree); Assay is not installed in the image (run-gate installs the selected worktree's `assay/` at lane
runtime). Third-party packages are never pinned in the Dockerfile: every index-capable `pip install` carries
`--uploaded-prior-to ${PIP_MIN_RELEASE_AGE}` (default `P14D`, label `org.vbpub.tester-unified.min-release-age`),
so the build resolves the newest release that is at least 14 days old. Override with
`--pip-min-release-age P21D` (day durations only). The Debian base digest and the node image digest keep their
own age records (`cmru versions`).

The image labels and `/etc/tester-unified-run-gate-wheel.json` record that
wheel's version and SHA-256. The builder verifies the loaded labels, and
Run-Gate's release lane checks the in-container identity against its
commit-bound receipt before running the suite.

`cmru handler wheel-build` runs the project build in CMRU's declared
`wheel-builder` container. From this repository root, CMRU resolves the image
from the enclosing CMRU configuration and refuses if no builder is declared;
the configured host cgroup placement and Docker access must also be available.
Do not substitute a local host-Python wheel build.

Image contents worth knowing (KI-52 / BG-05, 2026-10):

- **git maintenance is foreground-only.** The image sets
  `git config --system maintenance.autoDetach false` and `gc.autoDetach false`
  (asserted at build time). Detached `git gc --auto` daemons are orphaned to
  PID 1; a gate makes thousands of commits, and on 2026-10-05 that left 19,108
  zombies and exhausted the host pids ceiling. This is defence in depth: the
  launchers (`tester-unified/run`, `cmru tester-gate`) also run under
  `docker run --init` with an explicit `--pids-limit`. A caller that sets
  `GIT_CONFIG_NOSYSTEM=1` (assay's hermetic git environment) bypasses
  `/etc/gitconfig` and must set the same keys in its own git config (assay
  backlog B147).
- **pwmcp's test needs are declared, not accidental.** `pwmcp/client/pyproject.toml` has a `test` extra
  (pillow, websockets, jinja2, pyyaml, pytest) that `gen-requirements.py` adds to the closure. Only the extra:
  pwmcp-client's runtime `playwright==1.64.0` pin is deliberately not installed (`TEST_EXTRAS_ONLY`; its tests stub
  the browser). Before 2026-10-27 Pillow was present only as a transitive dependency of another project, and
  `websockets` was absent, so the sidecar's image tests and the user-agent override test could skip silently.
- **Estate-internal packages never come from an index.**
  `tester-unified/gen-requirements.py` derives the third-party closure from the
  copied `pyproject.toml` files and REFUSES any estate-internal name
  (`worktree`, `cmru`, `assay`, `ciu`, ...) or direct-URL
  requirement, because the closure goes to a PyPI-default `pip` and an
  unclaimed or look-alike name would be installed into an image that is handed
  the host Docker socket. The packaged-wheel exception is `cli-extended` (cmru declares
  `cli-extended>=0.3.0`): the generator SKIPS that line, so no cli-extended
  requirement ever reaches pip, and the image installs the RELEASED wheel by
  default: `fetch-cli-extended.py` downloads the asset named by the committed `resolved`
  record of `[versions.targets."github-release.cli-extended"]` in `cmru.toml` (KI-250),
  which `build-image.sh` passes as the `CLI_EXTENDED_WHEEL_URL` +
  `CLI_EXTENDED_WHEEL_SHA256` build args. A plain rebuild therefore installs whatever
  `cmru versions resolve <project> --target github-release.cli-extended` last recorded —
  no Dockerfile edit — and the Dockerfile's `ARG` defaults are only the fallback pin for
  a checkout with no record. Refreshing the record is an explicit resolve plus a commit;
  `cmru versions drift --image REF` then compares the image's label with the record and
  exits 4 when they disagree.
  `--cli-extended-resolve latest` is the explicit opt-in that reads the
  pointer instead (also pass `--no-cache`); it additionally REQUIRES
  `--cli-extended-wheel-sha256 <the published wheel's digest>`, and the build refuses a
  pointer or download that names any other bytes, so no mode installs unverified bytes.
  Every image carries `org.vbpub.cli-extended.wheel-sha256`, the digest of the wheel it
  installed (the Dockerfile pin, the `local` digest, or the `latest` digest), verified
  against the installed file during the build and re-read by `build-image.sh` afterwards.
  The `estate-test-policy` wheel is intentionally not installed yet: test-policy's own
  suite must first tolerate its auto-loaded `pytest11` entry point (double registration
  with `-p estate_test_policy.plugin` and coverage of pre-parsed module-level lines),
  tracked in the test-policy backlog.
  A separate source-backed test exception covers cgprofile's `augeaswrap>=0.1.0` edge:
  the generator excludes it from the PyPI closure, and `cgprofile/tools/gate.sh`
  places the bound checkout's `augeaswrap/src` on `PYTHONPATH`. The endpoint
  helper is therefore imported from the same reviewed tree as cgprofile, not
  from an index or a stale wheel.
  It also carries `org.vbpub.tester-unified.base-image`, the base reference its stage was
  built FROM (`--base-image`, or the builder's local developer default); `build-image.sh` fails if that
  differs from the requested base.
  `--cli-extended-resolve local` on `build-image.sh` is the ZERO-RELEASE path (three modes
  in all: `pinned` default, `latest`, `local`; see `docs/BOOTSTRAP-FROM-ZERO.md`):
  with no release to fetch, build the wheel with cmru's own wheel builder
  (`CMRU_BOOTSTRAP_CLI_EXTENDED=source cmru/build-initial-standalone.sh` logs its
  sha256 and leaves it in `libraries/cli-extended/dist/`), copy exactly that one
  `cli_extended-*.whl` into `tester-unified/local-wheel/` (git-ignored) and pass
  `--cli-extended-wheel-sha256 <that sha256>`. The supported builder forwards
  the explicit mode and digest to BuildKit. The
  digest is checked with `sha256sum`, the wheel is installed `--no-index
  --no-deps` before cmru, and the build asserts it carries a PEP 440 local
  version segment such as `+bootstrap.source` (pinned/latest assert the opposite).
  It is never a fallback: a missing release
  in `pinned` mode simply fails. Redirects must stay https on a GitHub
  host. Either way it requires and verifies the sha256, and the wheel is installed
  `--no-index --no-deps` BEFORE cmru. cmru is built offline from the COPYed
  `cmru/` and `libraries/worktree/` sources (`pip wheel --no-index --no-deps
  --no-build-isolation` in a throwaway venv for its pinned build backend) with a
  `+tester.unified` local version. Run-Gate is separately installed from the
  exact wheel supplied by `build-image.sh`. The build asserts that
  `cli_extended` and `worktree` import from `/opt/tester-venv`, that cmru is the
  local build and that cli-extended matches the selected resolve mode. Gate lanes put only
  `src:../libraries/worktree/src` on `PYTHONPATH`; cli_extended always comes from
  the installed, digest-verified wheel (released or explicit local bootstrap).
  The repo-root `.dockerignore` whitelists exactly the
  inputs used by the image build, and excludes the checkout state Git ignores — a project's local
  `ciu.env`, `logs/` and `evidence/` — so a build never carries the caller's own working files into
  `/src/<project>` (KI-252). CMRU is built as an internal wheel from the
  copied repository source and installed into `/opt/tester-venv`. See the
  [design rationale](docs/DESIGN-GUIDE.md#the-installed-run-gate-cli) and
  [consumer command](docs/CONSUMERS.md#invoking-run-gate-from-a-cmru-step).

- **Run-Gate is installed from the exact wheel.** The builder copies the single
  wheel into a named BuildKit context, verifies its SHA-256 before and during
  the image build, installs those bytes into `/opt/tester-venv`, and verifies that
  `run-gate --version` agrees with installed distribution metadata. Run-Gate
  remains a stdlib-only package. Its source is not rebuilt from mutable files
  inside the image. The image contains no project-local `run-gate.py` CLI script or
  revision-marker compatibility shim; it uses the installed wheel.

Inside the image, Run-Gate reports the exact SemVer from the installed wheel.
The image digest and the CIU source-match preflight bind that package identity
to the checkout under test; no synthetic local version suffix is used.

Run a gate through the canonical launcher:

```bash
tester-unified/run --workdir run-gate-project -- run-gate selftest
```

The launcher requires the cockpit-provided
`CGROUP_PARENT_DEV_GATES`; it never invents a slice. It derives the
Docker host's workspace path from mountinfo, dual-mounts that workspace,
creates a disposable host-backed temp root, mounts it at `/tmp`, and exports
that path as `TMPDIR`/`TMP`/`TEMP` (when the workspace itself is rooted at
`/tmp`, the collision-free target is `/var/tmp/tester-unified`); it mounts the
Docker socket for nested contract tests,
selects `/opt/tester-venv`, and verifies uid 1003, the cgroup parent, a 3-CPU
cap, workdir, environment, and all required mounts. Runs are detached with
Docker's init reaper, so orphaned descendants are reaped before they can
accumulate against the gate cgroup's PID ceiling. Their inspect data, logs,
Docker wait status, launch PSI, and job marker are kept below the judged
worktree's ignored `.assay/tester-unified-runs/`.

The image includes Assay's declared build backend and a writable
`/opt/tester-venv`. Internal vbpub `run-gate.toml` lanes omit a versioned
Assay artifact, and run-gate installs the selected worktree's `assay/` source
there at lane runtime. Rebuild this image when Assay's `[build-system]`
requirements change.

Pass `--network none` for an offline gate. The launcher verifies Docker's
accepted network mode and records it in `launch.txt`; without this option it
preserves Docker's existing network selection. See the
[offline gate rationale](docs/DESIGN-GUIDE.md#offline-gates).

The complete option vocabulary is `--workdir PATH`, `--evidence-dir PATH`, `--network none`,
`-h`/`--help`, and the required `--` command separator. The image, uid, CPU
cap, and cgroup environment variable are deliberately not per-run options.

See [why the boundary is shaped this way](docs/DESIGN-GUIDE.md#cockpit-and-gate-boundary)
and the [worked adoption commands](docs/CONSUMERS.md#running-a-project-gate).

### After a Run-Gate release: rebuild the image

The release gates of other tools require `tester-unified:local` to carry the
PUBLISHED wheel of the newest Run-Gate release: CIU's `scripts/check_run_gate_wheel.py`
(run by the registered lanes in its `cmru.toml`) refuses an image whose installed
wheel differs from the selected checkout, and CMRU's `Run-Gate image identity`
release precondition compares the image's Run-Gate labels with the release the
host judge came from. An image left on the previous wheel therefore makes the NEXT
tool's release gate refuse, so every Run-Gate release is followed by these steps:

1. Build from the published wheel, with the `CMRU_TESTER_*` settings from
   `cmru.orchestration.toml` exported for a direct run (the list is in the
   direct-run paragraph earlier in this README, the one beginning "When called
   inside a CMRU release step"; do not copy the values):

   ```bash
   tester-unified/build-image.sh --builder default --run-gate-published latest --no-cache --tag tester-unified:wave-<date>
   ```

2. Verify the new tag before anything points at it:
   - the labels `org.vbpub.run-gate.version` and `org.vbpub.run-gate.wheel-sha256`
     equal the Release's version and wheel SHA-256;
   - `importlib.metadata.version("run-gate")` inside the image prints the same version;
   - `scripts/check_run_gate_wheel.py` of the CIU checkout passes against that
     checkout inside the new image.
3. Only then retag `tester-unified:local` to the new image, keeping the previous
   one as `tester-unified:prev-<date>` for rollback.

Image changes on a shared host are decided by whoever owns the host; the steps
above are the checklist, not an authorization. Separately, the pins that are
started with `--pull=never` (the cgroup probe image and the nested-Docker image)
must already be present locally before a release; see "Refreshing a digest pin" in
the [CMRU consumer guide](../cmru/docs/CONSUMERS.md).
