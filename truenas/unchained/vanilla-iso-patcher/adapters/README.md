# Vendored experimental boot-pool adapters

These frozen adapter inputs were copied on 2026-10-17 from
`truenas/unchained/boot-pool-patch/` so the vanilla ISO generator is
self-contained. The source patch worktree remains independent; no files there
are modified by the generator.

The `v27/` adapter targets exactly `27.0.0-RC.1`, the `v27-27.0.1/` adapter
targets exactly `27.0.1`, and the `v28-nightly-20261014/` adapter targets
exactly `28.0.0-MASTER+20261014-230204`. Their `targets.sha256` files fingerprint
the installed middleware sources. The generator verifies those fingerprints
again inside the newly installed boot environment before changing it.

The `v27-27.0.1/` bundle was copied on 2026-12-22 from the exact-build
tree that `truenas/unchained/boot-pool-patch/supported-builds.json` registers
as `v27-27.0.1`: its six grouped patches and its nineteen-target manifest are
the registry's own bytes, and applying them at zero fuzz to the installed 27.0.1
middleware reproduces every post-patch hash in that build's `series-equivalence`
row. The vendored list applies `ui-pools.patch` before `zvol-blocksize.patch`, the
reverse of the registry's `legacy_patches` order; the two touch disjoint files,
and both orders were measured at zero fuzz with the same nineteen post-patch
hashes. The older `v27/` bundle carries the four grouped patches it was frozen with
(fourteen targets); `v27-27.0.1/` carries the full nineteen-target set.

These adapters remain experimental. Upstream boot-pool use is not a supported
TrueNAS configuration, and the source patch work still records open acceptance
items. The combined unattended flavor is for controlled evaluation, not a
general production image. Do not widen any release pin without new live
acceptance and an updated fingerprint manifest; `27.0.1` has build and delta
measurement only so far, and its live install acceptance is pending.
