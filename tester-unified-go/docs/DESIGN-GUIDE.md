# tester-unified-go design

## Language isolation

Go stays out of `tester-unified` because adding its toolchain and caches to the
shared Python image would rebuild and re-risk every Python gate for a language
that also needs independent cache and toolchain pins. The Go image is a
sibling, not an extension of the Python gate.

## Released base, external toolchain

The final filesystem starts from the released first-party `tester-base` image.
This is the base governed by the internal-resource regime: zero minimum age,
`resolved_regime = "released"`, and no fallback to a mutable local tag on the
release path.

The Go toolchain stage starts from a third-party `golang:1.25` index pinned by
digest. It remains external rather than `internal` because it is not a vbpub
artifact. Its committed record therefore keeps the estate's 14-day external
age window. The Dockerfile copies `/usr/local/go` from that stage into the
tested `tester-base` filesystem and records both source identities as labels.

## One candidate, late version

`scripts/release_image.py build` reads both committed tag+digest records and
builds once under `tester-unified-go:release-<source-commit>`. The release gate
selects that candidate through
`RUN_GATE_TESTER_UNIFIED_GO_IMAGE`; the `build` step tags the same image after
CMRU writes `VERSION`. No second build exists between the test and the push.

## Developer regime

`build-image.sh` defaults to `tester-base:local`, which lets a developer test a
newly built base before it has a release. There is no implicit base fallback:
a missing local tag is refused with the command that builds it. A release
candidate never uses that mutable tag.
