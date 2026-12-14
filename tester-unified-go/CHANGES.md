# Changelog

## [Unreleased]

<!-- cmru: release history -->

## [0.1.0] - 2026-12-14
<!-- cmru: generated -->
<!-- cmru: source-end=3160f815c03142526538e726f7865e699501c978 -->

### Added
- feat(tester-unified-go): add released image regime (bbc87bea7)

### Fixed
- fix(tester-unified-go): restore the writable GOPATH tree (3ad2b85da)
- fix(tester-unified-go): derive the zero-age base policy (3e88d61d1)
- fix(tester-unified-go): expose the standard sbin path (e1890509f)
- fix(tester-unified-go): record the explicit zero-age base policy (292a2437e)

### Changed
- infra(srdm+vbpub): promote the Go gate toolchain to a shared tester-unified-go image (3dd397d43)

### Documentation
- docs(tester-unified-go): name the builder needed for a local base (eb51c3f58)
- docs(tester-unified-go): record the inherited Python interpreter (assay A-402) (217083448)

<!-- cmru: pending release notes begin -->
### Added

- Release machinery for `tester-unified-go`: `VERSION`, a CMRU OCI-image
  project, one-build/private-candidate release helper, a registered `contract`
  lane, and an executable developer build entry point.
- The final image now starts from a released first-party `tester-base` while
  copying the pinned Go toolchain from its separate upstream stage.
<!-- cmru: pending release notes end -->
