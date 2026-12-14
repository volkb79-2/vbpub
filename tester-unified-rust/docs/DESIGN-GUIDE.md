# tester-unified-rust design

Rust uses a sibling image because adding the toolchain to `tester-unified`
would rebuild the shared Python gate environment for a separate language
consumer. The final filesystem starts from the same released first-party
`tester-base` as every other gate image. The upstream `rust` image is a separate
external toolchain stage: the Dockerfile copies `/usr/local/cargo` and
`/usr/local/rustup` from it into the tester-base filesystem and records both
source identities as labels.

This split is deliberate. `tester-base` is our own artifact, so its committed
pin carries `internal = true`, derives `age_window_days = 0`, and is resolved
in the released regime. The upstream Rust toolchain is not ours, so it keeps
the estate's normal 14-day external age window. Starting the final image from
the Rust image would instead make an external image the effective base and
hide that policy distinction.

CMRU's reviewed Rust version resolver and lock/image refresh remain the source
of the committed tag+digest records. Developer builds use `tester-base:local`
and the Dockerfile's Rust pin; the CMRU release path uses only released
records.

The image fetches the hostobs lock during build, then stores only the Cargo
tool binaries, registry index, and `.crate` archives. It does not vendor
dependencies in Git. The precheck binds three facts before Cargo runs: the
checkout lock's registry-set digest equals the image's baked identity, the
lock's crates.io package set equals the cache manifest, and each archive
matches both the lock checksum and the baked manifest digest.

The identity is the registry-set digest, not the whole lock file, because
what the image cache depends on is the downloaded packages (name, version,
checksum, source) and the lock format version. A path dependency between
workspace crates only rewrites the `dependencies` arrays of workspace members
(packages without a `source`), which changes no downloaded crate, so it must
not force an image rebuild. Nothing is weakened: any added, removed or
changed registry or git package, checksum or source, and a changed lock
`version`, still changes the digest and fails closed, and a non-crates.io
source is still refused. Package order in the file is irrelevant (the lines
are sorted). One function in `hostobs/tools/verify-crate-cache.py` defines
the digest; the Dockerfile and `build-image.sh` call it through
`--print-registry-digest` instead of re-implementing it in shell.

`[[patch.unused]]` entries in the lock are not part of the digest: Cargo fetches
nothing for an unused patch. If such a patch later became used, `cargo --locked`
rejects the stale lock before any build.

BuildKit and gate containers use `CGROUP_PARENT_DEV_GATES`; host policy owns
their CPU and memory capacity. The image and lane files do not set per-machine
resource ceilings.

Every lane selects `network = "none"` and uses `--locked --offline`. A lock
change of the registry set therefore requires a reviewed image rebuild (a
workspace-member-only edit does not); a missing crate or altered archive is a
named precheck failure, before Cargo can attempt a network request.

The release transaction follows `tester-unified`'s established image shape:
build once under a private per-commit candidate tag, gate that exact image,
then apply and verify registry names without rebuilding. `VERSION` stays
`0.0.0` until CMRU writes the release version; only the controller publishes
the resulting `:latest` and immutable version tag.
