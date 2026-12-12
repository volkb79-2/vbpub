# Exec test-runner

This CIU stack is the idle target the LIVE `wpfixture` lane execs into. It is
read-only over the judged checkout, joins only the CIU per-worktree bridge, and
is started by an explicit `ciu up`, never by the lane itself.

```sh
RUN_GATE_TESTER_UNIFIED_IMAGE=tester-unified:local \
  ciu up --dir tests/runner --deploy --healthcheck
```

The image MUST carry `requests` and `beautifulsoup4` (the package's runtime
closure) and a Python 3.11+ interpreter at `/opt/tester-venv`. `run-gate` exec
mode does not inspect this image; the compose service `${RUN_GATE_TESTER_UNIFIED_IMAGE}`
is what runs.

## Image build (measured 2026-12-12)

Build it from the linked worktree (the context must carry `wordpress-salvage/`,
which main does not). The estate's default `mdt-managed` BuildKit ENDPOINT is
remote: it cannot see a locally tagged base such as `tester-base:local`. The
Docker driver can, so select it explicitly for this build:

```sh
export BUILDX_BUILDER=default BUILDKIT_HOST=
export CMRU_TESTER_UNIFIED_IMAGE=tester-unified:local CMRU_TESTER_MEMORY=1g \
  CMRU_TESTER_MEMORY_SWAP=16g CMRU_TESTER_CPUS=2.5 CMRU_TESTER_PIDS_LIMIT=4096 \
  CMRU_TESTER_CGROUP_PROBE_IMAGE=debian@sha256:d7e12182ce18b85b93007c1dedf31f2d29e01ccf3182cc4017c709b6259bc132
./tester-unified/build-image.sh --run-gate-published 25.10.0 --no-cache \
  --cgroup-parent dev-gates.slice
```

Measured result: image `sha256:129826666010473624bcf19f46476f491a1680f60648674dafba1e03a15dc1e7`,
`requests`/`beautifulsoup4` importable, LIVE and coverage lanes green on it. The
older `tester-unified:withdeps` (`docker commit` of a pip install) is superseded
and was never release input.

`run-gate.root.toml` also declares `image = "tester-unified:local"`, but Run-Gate
does NOT inspect it for `mode = "exec"`: the running container comes from this
stack's `${RUN_GATE_TESTER_UNIFIED_IMAGE}`. Keep the two names aligned by
starting the runner with the image the declaration names; the declaration is
documentation, not an enforced binding.
