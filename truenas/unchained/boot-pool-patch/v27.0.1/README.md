# TrueNAS 27.0.1 adapter

This exact-build adapter targets `27.0.1`, the first point release after
`27.0.0` GA. The middleware tree was captured from the released ISO
(`TrueNAS-27.0.1.iso`, SHA-256
`d12b027bd75e93bed0bd98b4f3d7baec2e23a5a7c1780430fe28c5dd58de4502`); its
19 target files are fingerprinted in `targets.sha256`, whose manifest SHA-256
is `78a7908b9e892342dd48e2fc8f405503fd23ab08b8cb3129fb0d929f6a57732a`.

Eleven of those 19 pre-patch hashes differ from `27.0.0-RC.1` (the same
eleven files as `27.0.0` GA). Nine hunks across three series patches were
re-anchored onto this release; they moved with their surrounding context only
— insertions upstream, an import that changed name, and a `try`/`except` that
now wraps the destroy call. No patched behaviour was dropped. The remaining
six patches apply at zero fuzz with a line offset only.

The nine one-change patches are in [`series/`](series/), and the grouped
pre-series patches regenerated from the same stock-to-patched diff are in
[`legacy/`](legacy/); both orders produce byte-identical files. The generated
[series outline](../PATCH-SERIES.md#change-outline) is the review inventory.

This release is registered but not yet accepted on a live host: the fresh
install, update/reapply survival, API/UI and boot evidence for `27.0.1` are a
separate acceptance package. A host running an older build must not be handed
this adapter by a version-prefix match; only the exact registered version is
accepted.
