# Requirements: what debian-rollback needs from its surroundings

This page is the one place that lists what this product needs to build, to
install, and to run. It is written so a reader who has only this page and the
scripts can do all three. Where a number is a **test setting** rather than a
requirement, it says so; where a requirement is not yet met (ZFS install on a
2 GiB host), it says that too instead of hiding it.

Sources for every row are the scripts named beside it, the other documents this
repository already ships, and the dated acceptance reports listed at the end.
Nothing here is a new claim.

## 1. Builder host (where an ISO is built)

| Requirement | Why, and where it is enforced |
|---|---|
| Linux with `bash`, `xorriso`, `sha256sum`, `openssl`, `awk`, `mktemp`, `stat`, `find` | Every builder checks its tools and refuses without them (`iso/build-iso.sh`, `iso/build-zfs-iso.sh`, `iso/build-combined-iso.sh`); `openssl passwd -6 -stdin` is how a `fixed` root password is hashed |
| A **stock Debian Live ISO** (this product's runs use `debian-live-13.7.0-amd64-standard.iso`) | The base must not already carry `/dr`: a remaster of an earlier output would keep its stale keys, config and hash under a document that describes only the new payload. The builder lists the base's root and matches the name `dr` exactly, failing closed if the listing fails (`build-iso.sh`/`build-zfs-iso.sh`/`build-combined-iso.sh` "the base ISO already carries /dr") |
| That ISO's `.sha256` beside it, **or** an explicit `--allow-unverified` | Without either, every builder refuses: an unverified base is not a pinned input (`no $BASE.sha256 next to the base ISO`) |
| The pinned ZFSBootMenu EFI asset and its manifest, for the ZFS and combined builders | `--zbm-assets DIR` is required; the builder refuses unless the manifest's version (`v3.1.0`), EFI name, sha256 and signer fingerprint all match the pin, and the asset's bytes and sidecar agree. Produce the directory with `iso/fetch-zbm-efi.sh`, which verifies the release signature and checksum while fetching |
| Enough space for the image (~2.1 GB per ISO) plus a scratch directory | The builder stages a payload and remasters; `--scratch PARENT_DIR` selects where, defaulting beside `--out`. Scratch holds a baked password hash and any embedded config, so it is a credential |
| A filesystem with **POSIX modes** for `--out` and `$TMPDIR` | An image that embeds a secret is created `0600` and the mode is read back; on vfat/exFAT (a stick) `chmod` does not apply and the build is refused after writing. See DR-156/DR-160 and [INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md) "The ISO is a credential when it embeds a secret" |

The builder does **not** need root, a Docker daemon, a network (except
`fetch-zbm-efi.sh`, which fetches the pinned asset once), or any write to a
device: the output is a file and a `/dev/…` output path is refused.

## 2. Guest host (where an image is installed and booted in a guest)

The acceptance runs use [`vm-lab`](../../../vm-lab/README.md) on a test host
with **no KVM**. Every row below is a thing the runs needed; the numbers are
run settings, not product minimums, unless labelled a requirement.

| Item | Requirement |
|---|---|
| QEMU via the `vm-lab` image | `vm-lab image build` once per Docker host; the image carries no OVMF |
| OVMF firmware | `--ovmf-code`/`--ovmf-vars` (the host's own files, e.g. `/usr/share/OVMF/OVMF_CODE_4M.fd`); a per-guest variable store is created |
| A loaded host background slice | `CGROUP_PARENT_DEV_BACKGROUND`, or `--cgroup-parent`; `--plain-host` runs directly on a Docker host |
| A Docker network | `DOCKER_NETWORK_INTERNAL` (the devcontainer or ciu stack provides it) |
| Python ≥ 3.11 for `vm-lab` itself | `vm-lab/pyproject.toml`: `requires-python = ">=3.11"` |
| The `vmscreen` wheel, installed where `vm-lab`'s Python runs | Not on a public index (released as a GitHub release); install `libraries/vmscreen` first. Screen text falls back to OCR when it is absent |
| An **unprivileged Docker-group user**, never root | The runs are driven as `runner`; a root run changes what the guest's cgroup and state directory own |
| Exact names, one managed guest per run | Every verb takes `--state-dir` and an exact guest name; teardown is by exact name only |
| A media-free boot needs `/state` alone | The boot guests mount no ISO and no CIDATA |

**Working on a host that is shared**: everything above is sized by *hot RAM*,
not by guest count. Keep `--max-concurrent-guests` at the value the host's
owner set, and treat a peer guest as someone else's work.

## 3. Guest RAM and disk, per target filesystem

| Target | Install guest RAM | Disk | Installed system |
|---|---|---|---|
| btrfs (btrfs-only or combined's btrfs branch) | **2048 MiB** is proven | 20 GiB proven; `ROOT_GIB` sizes the root's END | boots with no media at 2048 MiB |
| ZFS (ZFS-only or combined's ZFS branch) | **2048 MiB** is proven, on images built with D46; **4096 MiB** for an image built before it | 20 GiB proven; one pool partition plus a 512 MiB ESP | boots with no media at 2048 MiB (D46 images); 4096 MiB on older images |

**Why ZFS install needed 4096 MiB, honestly.** The installer builds the OpenZFS
module with DKMS **on the live system**, and the live system's root is an
`overlay` whose writable layer is a **tmpfs sized 50 % of guest RAM** (983 MiB
at 2048 MiB RAM). The final `zfs.ko` link ran out of space there:
`ld: .../module/zfs.ko: final close failed: No space left on device`, the
installer reports `DR-ZFS-AUTOINSTALL-REFUSED … target was not written`
(rc 3) and does not touch the disk. At 4096 MiB the same ISO and seed install
cleanly. Measured record:
`.controller-state/rollback/reports/TIER13-zfs-refused-2gib-20261210.md`.

**The fix is a boot parameter, not more RAM (D46).** `live-boot` sizes that
overlay from `overlay-size=`, so both ZFS-capable builders now pass
`overlay-size=75%` on every live entry: at 2048 MiB the ceiling becomes about
1536 MiB instead of 983 MiB, which clears the ~113 MiB shortfall. An image
built from those builders is therefore **expected** to no longer need 4096 MiB
(and it is now proven not to: see the "2 GiB claim is **made**" paragraph
below); an image built before them still does. Swap
does **not** substitute: a tmpfs `size=` is an
account limit that a later `swapon` cannot raise (`man 5 tmpfs`), and the
installer zaps the target and writes only ESP plus pool (D24), so there is no
target swap partition anyway (D46 states the full reasoning).

Debian ships **no prebuilt ZFS kernel module** for trixie in main, contrib or
backports (only `zfs-dkms` and userland), so this live build cannot be avoided
by choosing another package. **The 2 GiB claim is MADE.** It requires a
2048 MiB install **and** both boot faces on **both** ZFS images, and all six
measurements are now recorded:

| Image | 2048 MiB install | media-free, WITH DHCP | media-free, NO DHCP answer |
|---|---|---|---|
| combined | `DR-ZFS-AUTOINSTALL-DONE rc=0`, 2 h 43 m 52 s, 0 ENOSPC/OOM | `enp0s2 10.0.2.15/24` | fixture ARMED from both console sinks |
| ZFS-only | `DR-ZFS-AUTOINSTALL-DONE rc=0`, 2 h 45 m 57 s, 0 ENOSPC/OOM | `enp0s2 10.0.2.15/24` | fixture ARMED from both console sinks |

The records are `reports/PROOF-A-combined-2048-20261213.md` and
`reports/PROOF-B-zfs-only-2048-20261213.md` in the controller session directory
`bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6`. Both installs linked `zfs.ko`
(`ZFS: Loaded module v2.3.9-0+deb13u1`) at 2048 MiB — the DKMS build is what
the 983 MiB overlay could not hold, and D46's 75 % ceiling holds it with room
left. What this does **not** cover: a cold boot of a real physical disk (both
proofs are TCG guests), and `debian-install-v2`, which is a different product.
The feasibility analysis behind the fix remains
`reports/ZFS-2GIB-FEASIBILITY-20261213.md`.

**The installed system's own needs** are ordinary Debian 13: it boots to
multi-user and a console login with no medium attached, its root filesystem is
the btrfs subvolume set or the ZFS boot environment that was installed, and its
network is `ifupdown`-owned DHCP with the bounded wait described in
[DESIGN-GUIDE.md](DESIGN-GUIDE.md) (D45). SSH password login is refused on
every install; a key is the only remote path unless the config or the build
supplied one.

## 4. Install-time inputs

| Input | Rule |
|---|---|
| Install config (`dr-install.conf`) | Known keys only: `TARGET_DISK`, `HOSTNAME`, `SUITE`, `MIRROR`, `SECURITY_MIRROR`, `ROOT_PASSWORD`, `ROOT_PASSWORD_HASH`, `ROOT_SSH_AUTHORIZED_KEY`, `REINSTALL`, `FILESYSTEM`, `ROOT_GIB`. An unknown key, a bad character or a duplicate is refused, and so is a config with **no** non-empty known key (`iso/dr-plan`, D42) |
| Config precedence | A medium labelled `CIDATA` **wins or the install is refused**: exactly one such medium, with a top-level `dr-install.conf`; then the ISO-embedded config; then `dr.config=https://…`; else no-config (typed `ERASE <disk>` confirmation) (D41) |
| `FILESYSTEM` | Only the combined image reads it: `btrfs`, `zfs`, absent → btrfs; any other value refused by name. A btrfs-only image refuses a ZFS config rather than falling back |
| Root SSH key | Accepted on the btrfs branch. On the ZFS branch the key is **silently dropped, not refused**: it is accepted at build time and passes `dr-plan --check-config`, but `iso/dr-zfs-autoinstall.sh` copies only `HOSTNAME`, `SUITE`, `MIRROR`, `SECURITY_MIRROR`, `ROOT_PASSWORD`, `ROOT_PASSWORD_HASH` and `REINSTALL` out of the plan, so the installed ZFS system gets no root key and nothing says so (DR-196). The **combined** image is the exception: its dispatcher (`iso/dr-autoinstall`) refuses a ZFS dispatch whose config sets the key, and refuses image-baked keys too |
| Root password | `first-boot` (default, trixie-only) or `fixed` at build time; the plaintext of a `fixed` password exists only in `<OUT>.credentials.md` (`0600`). There is no "no password" image (D38) |

## 5. What each image has been proven to do

Each row is a guest install followed by a **media-free** boot; "without DHCP"
means the device-layer DHCP drop fixture (no DHCP answer at all).

| Image | With DHCP | Without DHCP | Evidence |
|---|---|---|---|
| btrfs-only | PASS 2026-12-09 | PASS 2026-12-09 | `.controller-state/rollback/reports/TIER11-btrfs-with-dhcp-20261209.md`, `TIER12-btrfs-no-dhcp-20261209.md` |
| combined, btrfs branch | PASS 2026-12-10 | PASS 2026-12-10 | `.controller-state/rollback/reports/TIER14-combined-20261210.md`, `TIER16-combined-no-dhcp-20261210.md` |
| combined, ZFS branch | PASS 2026-12-12 | PASS 2026-12-12 | `.controller-state/sessions/bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6/reports/TIER17-combined-zfs-20261212.md` |
| ZFS-only | PASS 2026-12-12 | PASS 2026-12-12 | `.controller-state/sessions/bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6/reports/TIER18-zfs-only-20261212.md` |
| combined / btrfs, DR-97 release matrix | 47 PASS, 0 FAIL | — | `.controller-state/rollback/reports/TIER15-dr97-20261210.md` |
| **combined, ZFS branch at 2048 MiB** (D46) | PASS 2026-12-13 | PASS 2026-12-13 | `.controller-state/sessions/bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6/reports/PROOF-A-combined-2048-20261213.md` |
| **ZFS-only at 2048 MiB** (D46) | PASS 2026-12-13 | PASS 2026-12-13 | `.controller-state/sessions/bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6/reports/PROOF-B-zfs-only-2048-20261213.md` |

Install guests were 4096 MiB for the 2026-12-12 ZFS runs and 2048 MiB for the btrfs ones,
where 2048 MiB is also the RAM the corresponding installed disks **booted** at
(§3). **The two 2026-12-13 rows are the whole point of D46**: install guest, boot
guest and installed system were all 2048 MiB, on both ZFS images, and the
no-DHCP face carries `NO-DHCP-FIXTURE-ARMED` from both console sinks in the
boot's own serial log. TIER 1.2's no-DHCP run boots the TIER 1.1 installed disk,
so its RAM is that disk's boot setting, not a separate install. The controller's
own session directory holds the reports for the 2026-12-12 and 2026-12-13 runs
because the central `rollback/reports/` tree is frozen.

## 6. Documents this page depends on

| Document | What it adds |
|---|---|
| [../README.md](../README.md) | The product, what an install gives you, and the credential rules |
| [INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md) | The three builders side by side, install flows, boot chains, SSH and password rules |
| [DESIGN-GUIDE.md](DESIGN-GUIDE.md) | Why the decisions are what they are (D1–D46) |
| [ROLLBACK-RECOVERY.md](ROLLBACK-RECOVERY.md) | The recovery contract and acceptance scenarios |
