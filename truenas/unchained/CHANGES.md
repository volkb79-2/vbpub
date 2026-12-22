# truenas/unchained changes

## [Unreleased]

### Added
- 27.0.1 is a registered exact build in `boot-pool-patch/supported-builds.json`:
  adapter `v27-27.0.1`, directory `v27.0.1`, train `TrueNAS-27`, 19 targets, the
  nine series patches with the drifted hunks re-anchored (11 of the 19 pre-patch
  hashes differ from 27.0.0-RC.1). Re-checking it against the 27.0.1 middleware
  tree gives `PASS 27.0.1: 19 pre-patch target hashes and 9 zero-fuzz patch dry-runs
  match`, and the series-to-grouped-patch equivalence report carries a 27.0.1 row
  covering all nineteen patched files.
- `vanilla-iso-patcher/adapters/v27-27.0.1/` vendors that adapter so the ISO
  generator stays self-contained, and the patcher's release pin map now maps
  `27.0.1` to it. `--flavor unattended-relaxed` therefore builds for 27.0.1;
  before this change it refused with "unattended-relaxed is pinned to 27.0.0-RC.1
  or 28.0.0-MASTER+20261014-230204". The vendored bytes are the registry's own
  six grouped patches and nineteen-target manifest, not a retyped subset; four of
  them are the grouped set the older `v27/` bundle predates.
- Both 27.0.1 installer images are built from the checksum-pinned download and
  their hashes are recorded in
  [vanilla-iso-patcher/COMPATIBILITY.md](vanilla-iso-patcher/COMPATIBILITY.md):
  `TrueNAS-27.0.1-bounded-16GiB.iso` (`67656dd3…46bb0fc`, 144,069-byte VCDIFF)
  and `TrueNAS-27.0.1-unattended-relaxed-16GiB.iso` (`a8ff02c6…ad48a521`,
  40,052,315-byte VCDIFF), both 2,727,995,392 bytes against input
  `d12b027b…de4502`.

### Changed
- The refused-flavor message lists the pinned releases from the pin map instead
  of repeating them as a literal, so adding a build cannot leave a stale list
  behind.
- The consumer and design guides name `27.0.1` among the releases the relaxed
  flavor covers, and show the checksum-pinned local-ISO command for it.

### Known gaps
- 27.0.1 has build and delta measurements only. Live install, the post-install
  adapter transaction, update/reapply survival, and API/UI acceptance are not
  recorded; `27.0.1` remains experimental in the vendored adapter metadata until
  that run exists.
