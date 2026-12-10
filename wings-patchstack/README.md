# Wings patch series

`wings-patchstack/` is the canonical home for Wings patch files, metadata, and
workflow scripts. The active Pterodactyl series targets `v1.13.6` in
[`patches/pterodactyl-v1.13.6/`](patches/pterodactyl-v1.13.6/). The previous
`v1.13.4` series is retained at
[`patches/pterodactyl-v1.13.4/`](patches/pterodactyl-v1.13.4/) as the recorded
base for the deployed `.4.1` image, and `v1.13.3` at
[`patches/pterodactyl-v1.13.3/`](patches/pterodactyl-v1.13.3/) as the recorded
base for the retired `.3` image. The separate F1 filesystem series is under
`patches/filesystem/pterodactyl-v1.13.1/`. Every patch carries `Change-Id`,
`Capability`, `Role`, `Risk`, and `Requires` trailers checked by the shared
[patchseries library](../libraries/patchseries/README.md).

The former `wings-cgroups/v1-legacy/patchstack/` layout was consolidated here.
The original deployed v1 patch bytes and configuration remain under
[`archive/deployed-v1/`](archive/README.md). The stale Pelican series and earlier
v2 proposal snapshot are also retained in the archive; active scripts refuse
to build the stale Pelican series. The F1 filesystem series remains a proposal.

The capability and role inventory below is rendered from patch trailers.
Design decisions and the v1.13.6 forward-port are in the
[design guide](DESIGN-GUIDE.md#forward-porting-and-image-builds); adopter
commands and later deployment steps are in the
[consumer guide](CONSUMERS.md#rebuild-and-deploy-later). The detailed comparison
and build evidence are in the
[forward-port report](reports/forward-port-v1.13.3-to-v1.13.4.md).

## Series inventory

<!-- patchseries: inventory:start -->
## Capabilities

| Capability | pterodactyl-v1.13.3 | pterodactyl-v1.13.4 | pterodactyl-v1.13.6 | filesystem-pterodactyl-v1.13.1 |
| --- | --- | --- | --- | --- |
| configuration-diagnostics | 1 change (+135/-1) | 1 change (+122/-1) | 1 change (+122/-1) | — |
| dependent-startup | 1 change (+665/-23) | 2 changes (+668/-28) | 2 changes (+668/-28) | — |
| node-placement | 2 changes (+233/-2) | 2 changes (+233/-2) | 2 changes (+233/-2) | — |
| readonly-volume-startup | — | — | — | 1 change (+40/-0) |
| scope-resource-control | 2 changes (+2021/-34) | 2 changes (+2019/-32) | 2 changes (+2019/-32) | — |
| server-placement | 1 change (+186/-9) | 1 change (+186/-9) | 1 change (+186/-9) | — |
| sftp-log-hygiene | 2 changes (+244/-13) | 2 changes (+176/-4) | 2 changes (+176/-4) | — |
| startup-resource-staging | 2 changes (+2219/-63) | 3 changes (+2220/-65) | 3 changes (+2220/-65) | — |

## Roles

| Role | pterodactyl-v1.13.3 | pterodactyl-v1.13.4 | pterodactyl-v1.13.6 | filesystem-pterodactyl-v1.13.1 |
| --- | --- | --- | --- | --- |
| enable | 5 changes (+5106/-110) | 5 changes (+5104/-111) | 5 changes (+5104/-111) | 1 change (+40/-0) |
| guard | 5 changes (+532/-20) | 7 changes (+455/-15) | 7 changes (+455/-15) | — |
| plumbing | 1 change (+65/-15) | 1 change (+65/-15) | 1 change (+65/-15) | — |
<!-- patchseries: inventory:end -->

Patch authoring uses the closed trailer vocabulary in `vocabulary.toml`:
`Capability` is `configuration-diagnostics`, `dependent-startup`,
`node-placement`, `readonly-volume-startup`, `scope-control`,
`scope-resource-control`, `server-placement`, `sftp-log-hygiene`, or
`startup-resource-staging`; `Role` is `enable`, `guard`, or `plumbing`; and
`Risk` is `low`, `medium`, or `high`. Series statuses are `active`, `proposal`,
and `archived`. The `upstream` values are `pterodactyl` and `pelican`; active
scripts currently refuse the archived Pelican series.

## Pinned upstream and provenance

The active target is the official [Pterodactyl Wings v1.13.6 release](https://github.com/pterodactyl/wings/releases), pinned in `stack.conf` to commit
`4ff4cae99a0c84c3823013ec91d381701d232a2d`; the upstream tag is annotated and
the workflows verify the peeled commit. The preceding `v1.13.4` series is
pinned to `747bc4393daf5d95fdf61d76382f5e23749cffe9` and `v1.13.3` to
`6987d5e6f0612133e031255a99655e822d30579a`. Clone, apply, and image
build workflows verify a fetched ref against the corresponding full commit SHA.

`build-image.sh` assigns each successful image build a unique `cgroup.N` suffix
for its upstream version, then records the source digest from the ordered patch
bytes and pinned upstream commit, image ID, and build date in
[`image-ledger.json`](image-ledger.json). Rebuilding unchanged source receives
a new suffix so each suffix identifies one image. The digest excludes filenames,
the `patchseries` version, and build time. The UTC build date and tool version
are separate image labels. Before building, the script reserves a suffix in the
ledger under a lock and consumes that reservation after a successful build.
See the [design guide](DESIGN-GUIDE.md#series-digest-and-image-suffix) for the
reservation and recovery rules.

The `.4` port retains all 11 original Change-Ids; two v1.13.4-specific guard
patches preserve upstream boot and console behavior. The `.6` port keeps all
13 of those Change-Ids and re-uses the same 13 patch files byte-for-byte:
upstream `v1.13.4`..`v1.13.6` changed 29 files and the series touches 39, with
no overlap, so all 13 replayed through `git am --3way` without a conflict. The
two v1.13.4 port guards remain load-bearing on `v1.13.6` — a build without them
fails to compile `cmd/root.go` and panics in
`TestConsoleOutputIsCheckedAsItIsRead`. One behavioural consequence of the new
base applies to this node: `v1.13.6` enforces the per-server file denylist at
SFTP and over the file API, which no egg on this node sets, so files behave as
before.

## Images observed and built

| Image | Image ID | Wings binary SHA-256 | Current source digest | Digest in existing image label |
| --- | --- | --- | --- | --- |
| Running `wings-local:1.13.3-cgroup.6` | `sha256:abd25f6ee6fadd865ba06d2b2192bfb466b5b5e0280751b78de76f273abf5468` | `8d41e704662c815c67ef3427dc92757a2c25c8685afb1db0346aca0e893a080f` | Unknown; original image has no provenance labels | Unknown |
| Local `wings-local:1.13.3-cgroup.7` | `sha256:eb10b720d51694acbfe8e777020ba83c65172caf3bdd710757e6f3f6a5797e97` | `0af71bce2de452a9a515b99ee5eac5318332c46e55fc5a542f2b15e106222941` | `3f9df8045b72c0346a0a2bc9aeac7fa1af1fb033e3e395d7c568ab22fae2558b` | `358e0116e1ceca1296daa156ea2b4e82ebf0719197d9731c6ee950523d028d66` |
| Local `wings-local:1.13.4-cgroup.1` | `sha256:a4ceb4632f3e93b8c1c87b7e01d71211de590d27a90b5df954d5890cc4f554ec` | `ff35d939a2986b7813a6c37c7f5acdf6406a4df14e08f7a8b3c513c3c0ccb54c` | `fbe1fcddd19c59127f45d3afb923c532a15d054dfdd23f7d3f6c398c48838dec` | `923d9296e08ab5dcbaaec6a722625c99f0e14a968f424685e8c48dfc452257c7` |
| Local `wings-local:1.13.6-cgroup.1` | `sha256:aa8af3f64dfce6908eb7c3059145337eb11c6b379238a6f40e65fdf1c773c121` | `a491feb99c16f6b54cbee56ec3f08c31186ce6ab433bf331f7b0f93a7062c6c4` | `a7459f0b0497b44a7e30550f89b0422224ad04115f91e7ec517f07608f5dda8f` | `a7459f0b0497b44a7e30550f89b0422224ad04115f91e7ec517f07608f5dda8f` |

The current source digests use the ordered patch-byte-plus-upstream-commit
definition. The `.3.7` and `.4.1` images retain labels written with the earlier
digest definition; the ledger records those label values separately, and they
were not rebuilt to change the labels. The `.6.1` image was built with the
current definition, so its label and ledger digest agree. The `.3.6` binary
was reproduced byte-for-byte from the current `.3` patch series with Go 1.24.11
and the recorded Dockerfile recipe. The `.3.7` binary has a different SHA
because its embedded version changed from `1.13.3-cgroup.6` to
`1.13.3-cgroup.7`. The `.4.1` and `.6.1` images were built locally and were not
deployed or pushed. Full build settings, patch outcomes, and test results are
in the [`.4` forward-port report](reports/forward-port-v1.13.3-to-v1.13.4.md)
and the [`.6` forward-port report](reports/forward-port-v1.13.4-to-v1.13.6.md).

## Checks

```bash
PYTHONPATH=../libraries/patchseries/src python3 -m patchseries check \
  patches/pterodactyl-v1.13.6 --vocabulary vocabulary.toml
scripts/prove-v1-equivalence.sh
scripts/test.sh pterodactyl
```

The equivalence proof applies the archived and canonical v1.13.3 series to
their pinned base and checks the resulting tree hashes. It reports the
v1.13.3 source digest recorded for `.7`; it does not compare source trees
across upstream releases. `test.sh` delegates to the registered `wings`
Run-Gate lane, which runs in tester-unified under `$CGROUP_PARENT_DEV_GATES`.
The lane runs the Go build, vet, affected package tests, workflow contract
tests, and integration compile checks without starting a nested container.
Run-Gate refuses container lanes on the shared main checkout, so run it from a
linked worktree after `scripts/clone.sh` + `scripts/apply.sh` inside it.
Its wrapper refuses Run-Gate extra mounts and `DOCKER_HOST`; its worker checks
that the standard host Docker socket is absent, and `INTEGRATION=1` is refused.
The separate registered `coverage` lane runs Assay R1. Exporting a patch series
stages and validates the full replacement before swapping the canonical
directory.
