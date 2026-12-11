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

## Interim image (2026-12-11)

The real `tester-unified` rebuild is blocked: under Docker 29.10 BuildKit cannot
resolve a locally tagged base image (`tester-base:local` is looked up on Docker
Hub). The green measurement used an interim image built without BuildKit:

```sh
docker run --name tu-deps tester-unified:local \
  /opt/tester-venv/bin/python -m pip install --no-cache-dir 'requests>=2.28' 'beautifulsoup4>=4.11'
docker commit --change 'CMD ["python3"]' tu-deps tester-unified:withdeps
docker rm tu-deps
```

That image is a diagnostic unblock only: it has no reproducible provenance and
MUST NOT be used as release input (CMRU/B4 requires the built image).
