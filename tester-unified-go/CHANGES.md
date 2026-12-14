# Changelog

## [Unreleased]

### Added

- Release machinery for `tester-unified-go`: `VERSION`, a CMRU OCI-image
  project, one-build/private-candidate release helper, a registered `contract`
  lane, and an executable developer build entry point.
- The final image now starts from a released first-party `tester-base` while
  copying the pinned Go toolchain from its separate upstream stage.
