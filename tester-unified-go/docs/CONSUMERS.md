# Using tester-unified-go

Build the local developer image from the repository root:

```bash
tester-unified-go/build-image.sh \
  --builder default \
  --cgroup-parent "$CGROUP_PARENT_DEV_GATES"
```

`--builder default` lets BuildKit see the developer base in the local Docker
daemon. Omit that override only when the selected base is visible to the
managed remote builder.

Run the registered image contract:

```bash
cd tester-unified-go
run-gate contract
```

To run a consumer gate against a specific candidate without moving the shared
local tag:

```bash
export RUN_GATE_TESTER_UNIFIED_GO_IMAGE="$(
  docker image inspect --format '{{.Id}}' tester-unified-go:release-<commit>
)"
```

The release path is the supported `cmru` transaction:

```bash
cmru release tester-unified-go
```

It builds from the released `tester-base` and `golang` records in
`tester-unified-go/cmru.toml`, gates the recorded candidate with the `contract`
lane, then publishes `latest` and the immutable `<VERSION>` tag. Do not
hand-tag or hand-push the image.

Consumers that currently accept a local development image can opt into a
published release without changing the gate definition:

```bash
export RUN_GATE_TESTER_UNIFIED_GO_IMAGE=ghcr.io/volkb79-2/tester-unified-go:<VERSION>
```
