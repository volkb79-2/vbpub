# Wings v1.13.4 to v1.13.6 forward-port report

Date: 2026-12-04

## Upstream pins

The [official Wings releases page](https://github.com/pterodactyl/wings/releases)
lists v1.13.5 and v1.13.6 after v1.13.4, with no v1.14 tag. Both new tags are
annotated; the pinned values are their peeled commits:

| Release | Tag object | Peeled commit |
| --- | --- | --- |
| v1.13.4 | `747bc43` | `747bc4393daf5d95fdf61d76382f5e23749cffe9` |
| v1.13.5 | `86ab5f4` | `3236480d078c09b823b8a8f21dab76c4029608a5` |
| v1.13.6 | `4ff4cae` | `4ff4cae99a0c84c3823013ec91d381701d232a2d` |

`stack.conf` pins `PTERODACTYL_REF="v1.13.6"` and
`PTERODACTYL_COMMIT="4ff4cae99a0c84c3823013ec91d381701d232a2d"`. Clone and
apply fetch the tag and refuse any other peeled commit. The Go image stays
`golang:1.27.2-alpine`: the v1.13.6 Dockerfile pins the same toolchain tag and
`go.mod` declares `go 1.26.0` with `toolchain go1.26.9`, unchanged from v1.13.4.

## Why no patch needed changing

v1.13.4..v1.13.6 is 14 commits (six `fix ...` commits by the upstream
maintainer, two dependency-bot commits, the security-policy commit
`63f91d9`, and five GitHub-Actions bumps). `git diff --stat v1.13.4 v1.13.6`
touches 29 files; the 13-patch series touches 39 files. The two sets are
disjoint, so no hunk of ours sits in a file upstream rewrote.

That was checked empirically as well as by file list: all 13 patches replayed
onto `v1.13.6` with `git am --3way` and every one applied as a normal `git am`,
with no three-way fallback and no conflict. The exported
`patches/pterodactyl-v1.13.6/` series was then compared patch-by-patch against
`patches/pterodactyl-v1.13.4/`: after stripping the per-patch `From`/`Date`
header and the `git format-patch` version trailer, **all 13 bodies are
byte-identical**. The series digest changes only because the pinned upstream
commit changed:

| Series | Series digest |
| --- | --- |
| `v1.13.4` | `fbe1fcddd19c59127f45d3afb923c532a15d054dfdd23f7d3f6c398c48838dec` |
| `v1.13.6` | `a7459f0b0497b44a7e30550f89b0422224ad04115f91e7ec517f07608f5dda8f` |

All 13 Change-Ids are carried unchanged, including the two v1.13.4 port
guards. `patchseries delta` reports all 13 as `changed` (release-specific
bytes) and none added or removed. `patchseries check` reports `OK: 13 changes`.

## The v1.13.4 guards are still required

Measured, not assumed: replaying patches 0001..0011 onto `v1.13.6` without
0012 and 0013 fails in three ways.

- `cmd/root.go:25:2: "github.com/containerd/errdefs" imported as cerrdefs and
  not used`
- `cmd/root.go:222:22: undefined: client`
- `cmd/root.go:320:36: undefined: ctx`
- `server` tests panic: `server/listeners.go:184` dereferences a nil
  configuration in `TestConsoleOutputIsCheckedAsItIsRead`.

With 0012 and 0013 restored, the full workflow passes. Both guards keep their
original Change-Ids (`wings-dependent-startup-v1-13-4-boot-fix`,
`wings-startup-resource-staging-v1-13-4-config-guard`); the suffix records where
the code shape was first found, and renaming would break Change-Id continuity
for the delta tooling.

## Upstream changes that touch this node's behaviour

None of these interact with a patch, but three are worth recording.

- **The file denylist is now enforced.** v1.13.6 applies an egg's
  `file_denylist` at `sftp/handler.go` (read, write, commands, and directory
  listing) and over the file API (`router/router_server_files.go`,
  `router/router_download.go`), and denies transfer tokens for denylisted
  servers. `server/filesystem/archive.go` and `compress.go` gained
  denylist-aware skip options. The live `/var/lib/pterodactyl/wings.db` has no
  egg with `file_denylist` set, and `config.yml` sets none, so behaviour on
  this node is unchanged; it becomes enforced if one is added later. Denial
  returns `sftp.ErrSSHFxPermissionDenied` in the handler, before the
  `sftp/server.go` path our 0010/0011 logging patches own.
- **`wings configure` no longer takes the data directory from the Panel**
  (`3236480`, v1.13.5) and can pull `allowed_mounts` from it (`02cd53c`). The
  node runs `allowed_mounts: []` and mounts are declared in Compose, so this
  only removes a way for a stale Panel base to move `system.data`.
- **Token records now live until the token's own expiry**
  (`router/tokens/token_store.go`, `IsValidTokenUntil`) instead of a fixed
  60-minute cache entry, and request errors log the URL **path** rather than
  the full URL (`router/middleware/request_error.go`). Neither touches the
  series.

## Validation

The registered `wings` Run-Gate lane (`scripts/test.sh pterodactyl`) runs in
`tester-unified:local` with Go 1.27.2 under `$CGROUP_PARENT_DEV_GATES`. It was
run twice on the ported tree, once against the working branch and once from a
linked worktree at the committed head `d441201f7` — verdict **PASS**,
`run-tests-in-gate.sh: ALL OK (pterodactyl)`, exit 0, every package `ok` and
no skips. The lane executes:

- `go build ./...`
- `go vet` over all packages except the configured pre-existing-dirty set
- `go test -count=1 ./config/... ./environment/... ./server/...
  ./internal/cgroups/... ./sftp/...`
- `go vet -tags dockerintegration ./environment/docker/` and
  `go vet -tags systemdintegration ./internal/cgroups/`
- the pytest workflow contracts, including the ledger/digest and doc-anchor
  checks updated for this port

Run-Gate refuses container lanes on the plain shared main checkout, so the gate
run needs a linked worktree with `scripts/clone.sh` + `scripts/apply.sh`
executed inside it first (`build/` is git-ignored and therefore not shared).

## Image

The `.6` image is built by `scripts/build-image.sh` from the exported series,
which re-applies all 13 patches to the pinned tree and requires the resulting
tree hash to equal the reviewed checkout before it builds. Provenance labels
carry the series digest above, upstream commit `4ff4cae`, patchseries `0.1.0`,
and the UTC build date; they were read back from the built image. The build
uses the managed `mdt-managed` builder under `nice -n 19 ionice -c 3`;
`golang:1.27.2-alpine` resolved to
`sha256:f92b6ef800e499660581efdabdf25d9d817a9d124eaf900924f0504e7e27e12d`,
the same digest recorded for the `.4.1` build.

| Field | Value |
| --- | --- |
| Tag | `wings-local:1.13.6-cgroup.1` |
| Image ID | `sha256:aa8af3f64dfce6908eb7c3059145337eb11c6b379238a6f40e65fdf1c773c121` |
| Build date label | `2026-12-04T00:59:28Z` |
| Series digest (= image label) | `a7459f0b0497b44a7e30550f89b0422224ad04115f91e7ec517f07608f5dda8f` |
| Binary version (`wings version`) | `wings v1.13.6-cgroup.1` |
| Binary SHA-256 | `a491feb99c16f6b54cbee56ec3f08c31186ce6ab433bf331f7b0f93a7062c6c4` |
| Binary size | 28,790,944 bytes |

The image is built on `gcr.io/distroless/static`, so it has no shell; the
binary hash was taken from the image layer rather than by running `sha256sum`
inside it.

### Build-environment note

The first build attempt failed before compiling anything, at
`load metadata for docker.io/library/golang:1.27.2-alpine`, with
`error getting credentials - err: exit status 255`. Root cause, measured later
the same day: the devcontainer's `~/.docker/config.json` names a Dev Containers
`credsStore` whose helper forwards over `$REMOTE_CONTAINERS_IPC`, and each
editor window's server answers only its own generation. With several VS Code
windows open, a shell from another window passes a socket the configured helper
does not serve, so every credential lookup returns exit 255, including plain
`docker pull`. The `/tmp/vscode-remote-containers-*.js` files the shim calls
were present all along; they were not dangling. This is a devcontainer
environment defect, not a stack defect, and it is fixed in `mdt-cockpit` by
`mdt-docker-auth` (commit `04db917d9`): the Docker Hub login now lives in the
config's `auths` and `docker pull`, `crane` and the `mdt-managed` builder all
resolve without an override. The first `.6` build used `DOCKER_CONFIG` pointing
at an empty config (anonymous), so the command recorded for it was:

```bash
DOCKER_CONFIG=/tmp/dockercfg-anon BUILDX_BUILDER=mdt-managed nice -n 19 ionice -c 3 \
  wings-patchstack/scripts/build-image.sh pterodactyl
```

No `DOCKER_CONFIG` override is needed for a rebuild from a fixed environment;
see `CONSUMERS.md`.

## Open items

- The `.6.1` image is built and loaded locally; the production Compose service
  was **not** changed and the running `1.13.4-cgroup.1` container was not
  restarted. Deployment is the separate, planned step in
  [`CONSUMERS.md`](../CONSUMERS.md#rebuild-and-deploy-later).
- The deployed Compose project is `ptero-wings-patched-134` at host
  `/root/ptero-wings-patched-13.4`, whose `docker-compose.yml` names
  `wings-local:1.13.4-cgroup.1` and whose notes describe `.3`-era behaviour.
  Renaming the project to match the release is deliberately left to the
  deployment step.
- The Assay R1 coverage lane carries `base = "v1.13.6"` and `fail_under = 50.0`
  unchanged. Because the patch bodies did not change, the measured figure
  should match the `.4` lane; it was not re-run as part of this port.
- The transient `TestPerUserLimitUsesAuthenticatedAccount` failure recorded in
  the `.3`→`.4` report did not recur in either full run of this port.
