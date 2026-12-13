# Debian rollback: installation architecture

**Canonical installation architecture.** This page describes the media, layers,
install flows, and Debian changes. [TODO.md](../TODO.md) is the only current
status and work order; dated RESULTS reports are the only place for result
counts.

## Architecture

- The product is a normal Debian installation managed with `apt`. It adds OS
  snapshots and bootable rollback states while keeping user and service data
  outside the OS-state rollback.
- The btrfs target supports separate build-time GRUB-target and
  systemd-boot-target ISO variants. Both Live environments boot through
  Debian Live's GRUB menu; `/dr/target-bootloader` fixes the target choice.
  The NoCloud cloud-image builder is a separate provisioning path.
- New installations use
  `@os-000001-YYYYMMDD-HHMMSSZ-install`. Later states use a never-reused
  creation sequence, UTC timestamp, and origin/reason slug. The counter and
  metadata live outside the OS-state subvolumes.
- The NoCloud seed is required only by the cloud-image builder recipe. It is
  optional for the M2 product install.
- The shared `dr-state` core includes btrfs and ZFS storage backends, plus a
  ZFSBootMenu backend (`boot/zbm.py`): ZFS snapshots are checkpoints,
  clone/promote creates a boot environment, and ZBM's `bootfs` property selects
  the persistent default. `iso/build-combined-iso.sh` stages both installer
  payloads and selects one from `FILESYSTEM` in the resolved install config.
  Its synthetic-base build is covered offline. No real Debian Live ISO has
  been built from this candidate, and no guest boot or install of the combined
  image has run; guest acceptance remains open (DR-192, DR-96, P-44). See
  [TODO.md](../TODO.md) and [the ZFS PoC plan](ZFS-POC-PLAN.md).

## The layers

There are three ways to provision the target-system design: the btrfs Live
installer, the combined Live installer that chooses btrfs or ZFS from its
resolved config, and the cloud-image PoC builder. Their boot environments and
automation differ, while both installed filesystem variants use the shared
`dr-state` runtime.

```mermaid
flowchart TB
  subgraph M2[Product install path: bootable Debian Live ISO]
    LIVEBASE[Official Debian Live ISO]
    LIVEISO[M2 btrfs ISO or combined filesystem-choice ISO]
    LIVEENV[Debian Live environment<br/>boots through GRUB]
    LIVECTRL[dr-autoinstall<br/>resolved config + disk safety checks]
    LIVEBASE --> LIVEISO --> LIVEENV --> LIVECTRL
  end

  subgraph POC[Automated builder path: cloud image plus NoCloud seed]
    CLOUD[Debian generic cloud image]
    BUILDER[Cloud-image builder guest<br/>cloud-init]
    SEED[NoCloud seed ISO<br/>user-data + installer payload]
    BLANK[Blank target data disk]
    CLOUD --> BUILDER
    SEED --> BUILDER
    BLANK --> BUILDER
  end

  LIVECTRL -->|btrfs or absent FILESYSTEM| BTRFS[install-btrfs.sh + debootstrap]
  LIVECTRL -->|FILESYSTEM=zfs| ZFS[dr-zfs-autoinstall.sh<br/>install-zfs.sh]
  BUILDER --> BTRFS
  BTRFS --> TARGETB[Installed btrfs target<br/>OS states + persistent data]
  ZFS --> TARGETZ[Installed ZFS target<br/>boot environments + persistent data]
  TARGETB --> RUNTIME[shared dr-state runtime + hooks]
  TARGETZ --> RUNTIME
```

### Layer responsibilities

| Layer | What it does | Shared or path-specific |
|---|---|---|
| Debian input media | Supplies a Debian Live installer environment or a booted cloud-image builder guest | Path-specific |
| Installation media | Adds the M2 installer payload to Debian Live, or gives cloud-init its NoCloud instructions and PoC payload | Path-specific |
| Install configuration | Chooses target disk and install settings; M2 config can also set hostname, suite, mirrors, credentials, and `ROOT_GIB`; combined config additionally selects `FILESYSTEM` | M2 uses `dr-install.conf`; the builder uses cloud-init data. Image-level password mode and baked keys are chosen at ISO build time, not here |
| Disk planning and guards | Selects/validates a whole target disk and refuses ambiguous or unsafe targets | M2 runs `dr-plan`; the cloud PoC controls its disposable VM disks |
| Target installer | Partitions the target and installs Debian with `debootstrap`, then creates btrfs subvolumes or a ZFS pool and installs the corresponding boot path | Filesystem-specific: `poc/install-btrfs.sh` or `poc/install-zfs.sh` |
| Rollback runtime | Snapshots before package changes, refreshes boot entries, lists states, changes defaults, selects one-shot boots, and manages state retention | Shared `dr-state` and hooks; boot-entry writer is backend-specific |
| Installed target | Boots a chosen btrfs OS-state subvolume or ZFS boot environment and keeps persistent data outside rollback | Shared runtime; GRUB/systemd-boot or ZFSBootMenu supplies the filesystem-specific boot path |

The rollback runtime is shared; installer setup is filesystem-specific. The
Live path uses `dr-autoinstall` to resolve configuration, select an installer,
and make a guarded disk decision. The cloud-image PoC uses cloud-init to
automate a disposable builder guest. Neither the cloud image nor the seed ISO
is installed onto the final target disk.

## ISO and disk artifacts

An ISO is a generated artifact. Source scripts and the checksums of downloaded
inputs describe it; generated images belong in the resolved ISO artifact
directory, not in Git.

| Artifact | Boots by itself? | Role and contents | Use |
|---|---|---|---|
| Official Debian Live ISO | Yes | Upstream Live installer and GRUB boot path; read-only input to the M2 remaster | Read-only input |
| M2 Debian rollback Live ISO, GRUB target | Yes | Debian Live plus `/dr` installer payload, live-config hook, and added GRUB entries; installs GRUB on the target | Product ISO variant |
| M2 Debian rollback Live ISO, systemd-boot target | Yes | Same Live install experience, with the build-time choice passed to the target installer | Product ISO variant |
| ZFS-only Debian rollback Live ISO | Yes | Debian Live plus the fixed ZFS installer path, shared `files/` payload, and pinned ZBM EFI assets | Product ISO variant built by `iso/build-zfs-iso.sh` |
| Combined Debian rollback Live ISO | Yes | Debian Live plus both installer payloads and one `dr-autoinstall` entry point; `/dr/target-filesystem` declares `combined` | Product ISO variant built by `iso/build-combined-iso.sh` |
| M2 `CIDATA` configuration ISO | No; attach to the M2 Live guest | A `dr-install.conf` volume for `dr-autoinstall`, and, when the build was given `--user-data`/`--meta-data`, cloud-init's NoCloud seed beside it: ONE medium serves the install and the installed system's first boot | Optional configuration medium and first-boot seed |
| NoCloud seed ISO | No; attach to the cloud-image builder guest | `user-data`, `meta-data`, installer scripts, and a `bootloader` marker | Automated builder input |
| Debian generic cloud image | Yes | Boots the automated builder guest; it is not the rollback product image | Builder input |
| Installed target disk | Yes, after installation | UEFI ESP, btrfs OS state and persistent-data subvolumes, or a ZFS pool with boot environments | Installed system |

The two btrfs-target M2 Live ISO variants differ in the **bootloader installed on
the target disk**. Both Live media continue to boot the Debian Live
environment through GRUB. The systemd-boot variant does not need a separate
systemd-boot live environment.

For the btrfs ISO variants, target bootloader selection belongs to the ISO
build, not the install config. `build-iso.sh` requires
`--bootloader grub|systemd-boot` and writes `/dr/target-bootloader`; the
combined builder has the same btrfs choice and ZFS always uses ZFSBootMenu.
The separate ZFS builder carries a fixed ZFS choice. A `dr-install.conf` file
or optional config medium cannot override the btrfs target bootloader. The
NoCloud builder instead uses a one-line `bootloader` marker on the seed.

### The three image builders side by side

The paragraphs above and in [README.md](../README.md) describe each builder in
prose. This table is the same facts in one place, one row per builder, so a
consumer can pick a builder without reading all three. Every cell restates
something the scripts or the sections above already say; nothing here is a new
claim. `iso/build-seed.sh` is not in this table: it is a builder input (a
cloud-image seed), not an image of the product.

| | `iso/build-iso.sh` (btrfs) | `iso/build-zfs-iso.sh` (ZFS-only) | `iso/build-combined-iso.sh` |
|---|---|---|---|
| Payload staged under `/dr/` | btrfs installer: `dr-autoinstall`, `dr-plan`, `dr-pick-disk`, `install-btrfs.sh`, `files/` | ZFS installer: `dr-zfs-autoinstall.sh`, `install-zfs.sh`, ZBM assets and their manifest, shared `files/` | **both** complete payloads, plus `/dr/target-filesystem` = `combined` |
| Target bootloader | `--bootloader grub\|systemd-boot`, required; written as `/dr/target-bootloader` | none to choose: ZFS always boots through ZFSBootMenu, whose EFI asset `--zbm-assets` supplies | `--bootloader` for the btrfs branch only (same two values); the ZFS branch is ZFSBootMenu |
| Filesystem selection | none at install time: the image is a btrfs image | none at install time: `/dr/target-filesystem` = `zfs`, fixed in the payload | at install time, from the **resolved config's** `FILESYSTEM`: `btrfs`, `zfs`, absent → btrfs (the no-config path included); any other value refused by name. Never read from `/proc/cmdline` |
| Root password source | `--root-password first-boot\|fixed` (default `first-boot`), or `ROOT_PASSWORD`/`ROOT_PASSWORD_HASH` in a config | config `ROOT_PASSWORD`/`ROOT_PASSWORD_HASH`, else the combined image's baked `fixed` hash when it dispatches here, else a password generated in the live session and printed to the local console | btrfs branch as `build-iso.sh`; ZFS branch as `build-zfs-iso.sh` |
| Root SSH keys | `--root-ssh-keys FILE` bakes them as `/dr/root-authorized-keys`, and `ROOT_SSH_AUTHORIZED_KEY` in a config is honoured | **no key is delivered** — and only the build-time path is loud about it: the builder itself has no `--root-ssh-keys` option (it dies `unknown argument`), but a `ROOT_SSH_AUTHORIZED_KEY` in a `--config` passes `dr-plan --check-config` and is then **silently dropped** at install time; `iso/dr-zfs-autoinstall.sh` reads only the password/identity keys, so the installed system gets no root key and no message says so (DR-196) | the options are accepted on the build, but they apply to the **btrfs branch**; a ZFS dispatch **refuses** a config that sets `ROOT_SSH_AUTHORIZED_KEY` |
| Secure Boot | `--secure-boot` = the signed shim/GRUB chain; requires `--bootloader grub` and refuses the pair with `systemd-boot` | none: ZFSBootMenu is the boot path and the builder takes no secure-boot option | `--secure-boot` same rule as `build-iso.sh`, and it describes the **btrfs** branch; the ZFS branch is ZFSBootMenu |
| What each refuses | a base ISO that already carries `/dr`; a missing `.sha256` beside `--base` without `--allow-unverified`; an `/dev/…` output; `--secure-boot` with `systemd-boot`; `--root-password` plus a config that sets a password; `first-boot` with a non-trixie `SUITE`; a key file with no usable key | the same base-ISO, device-path and checksum rules; a ZBM manifest whose version, EFI name, hash or signer fingerprint differs from the pin; an unknown option (there is no `--root-ssh-keys`), but **not** a config-provided root SSH key, which it accepts and then drops | everything the two rows above refuse, applied to whichever branch; a staging tree missing either payload, `dr-autoinstall`, or `dr-plan`; `target-filesystem` not exactly `combined`; on a ZFS dispatch, a config-provided root SSH key or image-baked keys |
| Proven by a guest install + media-free boot | yes, with and without a DHCP answer | yes, with and without a DHCP answer | yes, both branches, each with and without a DHCP answer |

Each acceptance run, its image sha256 and its evidence report are listed in
[REQUIREMENTS.md](REQUIREMENTS.md), "What each image has been proven to do".

### Combined filesystem selection

`iso/build-combined-iso.sh` writes `/dr/target-filesystem` as `combined` and
stages both complete installer payloads under `/dr/`. At install time,
`dr-autoinstall` resolves the config through the existing CIDATA, embedded
config, and URL flow, then reads `FILESYSTEM` from `dr-plan`'s emitted plan.
The selector is not read from `/proc/cmdline` and it is separate from btrfs
geometry settings such as `ROOT_GIB`.

- `FILESYSTEM=btrfs` runs the existing `install-btrfs.sh` path.
- `FILESYSTEM=zfs` dispatches through the existing `dr-zfs-autoinstall.sh` and
  `install-zfs.sh` path.
- If `FILESYSTEM` is absent, btrfs is selected. This includes a config without
  the key and the no-config path, which still asks for typed disk confirmation.
- Any other value is refused with the value named in the error.

The combined image's `dr-autoinstall` dispatcher may select the ZFS branch only
when it carries the combined marker and passes payload checks for both
installers. The separate ZFS-only image declares `target-filesystem=zfs` and
uses its standalone ZFS hook. A btrfs-only image refuses a ZFS config instead
of falling back or starting a second installer entry point. The combined image
has only one live-config hook, so the two installers cannot race for the target
disk.

## What changes from vanilla Debian

### On the M2 Live ISO

`iso/build-iso.sh` starts from the official Debian Live ISO and uses `xorriso`
to add or replace files in its ISO filesystem:

- `/dr/` contains `dr-autoinstall`, `dr-plan`, `dr-pick-disk`,
  `install-btrfs.sh`, `dr-state`, and optionally an embedded
  `dr-install.conf`; `/dr/target-bootloader` fixes the target bootloader for
  this ISO build, `/dr/root-password-mode` (`first-boot` or `fixed`) fixes where
  the target's root password comes from, `/dr/root-password-hash` carries the
  hash of a `fixed` one, and `/dr/root-authorized-keys` carries the baked root
  SSH keys when the build was given any. See "Root password and the credentials
  document" below.
- `/live/config-hooks/10-dr-autoinstall` starts the installer service in the
  Live environment when the selected GRUB entry includes `dr.mode=auto`. That
  unattended entry also carries `noeject`, so a finished install powers the
  machine off by itself instead of waiting for a person to press ENTER at the
  "please remove the live-medium" prompt.
- `/boot/grub/grub.cfg` gains an unattended-install entry and a Live entry
  that leaves the Live system available for manual use.

The Live squashfs and initrd are not rebuilt. Debian's Live userspace and
packages remain upstream. The base ISO's boot catalog is replayed; the added
GRUB menu is for UEFI, while the base BIOS menu is unchanged. This project
currently supports UEFI only. The M2 installer needs network access for
`debootstrap` and packages. Because nothing but this project's own payload is
added, the Live image carries no `/etc/cloud` at all: cloud-init is installed
by `poc/install-btrfs.sh` on the target and never staged here, so a stick left
attached at the Live boot has no seed reader (and the seed example's guard
would refuse there anyway). Two separate facts stand behind that, and
`iso/test-build-iso.sh` checks each on the surface it is about: no member of
the ISO filesystem is named after cloud-init (a scan of the image's own tree,
which sees every separate file the base ships and everything this build adds,
but nothing inside the squashfs), and the Live root's own package record,
`/live/filesystem.packages`, names no cloud-init package (where a cloud-init
INSTALLED in the live root would show up). Neither check looks inside the
squashfs, so a cloud-init file there under an unrelated name would pass both;
what settles that remainder is the installed target's own filesystem, not this
image.

### On the combined Live ISO

`iso/build-combined-iso.sh` adds the btrfs and ZFS installer files, ZFS helper
scripts, the shared `/dr/files/` runtime, and the pinned ZBM EFI asset and
manifest to one Debian Live image. It declares the combined contract at
`/dr/target-filesystem` and installs only the `10-dr-autoinstall` hook. That
entry point resolves the install config and dispatches to one installer after
`dr-plan` emits `FILESYSTEM`; see [Combined filesystem selection](#combined-filesystem-selection).
The offline lane built this image from a synthetic ISO fixture and checked the
extracted `/dr/` listing. No image has been built from a real Debian Live base,
and no combined-image boot or guest install has run.

### On the installed target

`poc/install-btrfs.sh` wipes the selected whole target disk, creates a 512 MiB
EFI System Partition and a btrfs root partition, then uses Debian
`debootstrap` to create a fresh Debian system. The target's package list names
`dbus`, `dbus-user-session` and `libpam-systemd` explicitly (rather than relying
on `debootstrap`'s choice among alternative dependencies), so `systemd-logind` is
active on the installed system and an ACPI power-button press powers it off. The
OS lives in a writable
subvolume such as `@os-000001-20261121-120000Z-install`. Separate subvolumes hold `/home`, `/root`, `/srv`,
`/var/www`, `/var/log`, `/var/lib/docker`, `/var/lib/containers`,
`/var/lib/postgresql`, `/var/lib/mysql`, and `/usr/local`; rolling back the OS
does not roll these paths back.

The installed system uses the normal Debian package manager. The project adds
`dr-state`, an APT `Pre-Install-Pkgs` hook that captures the package plan and
snapshots before dpkg changes files, a `Pre-Invoke` fallback with a dedupe
window, an apt post-invoke hook that refreshes boot entries, and kernel
post-install/post-remove hooks that refresh entries after kernel changes. This
is not an immutable OS or an alternate package manager.

`dr-state` mounts `/.top` itself from its `/etc/fstab` entry whenever a verb
reads or writes states there, and it refuses to publish a boot menu into an
unmounted `/boot/efi`; a `--sysroot DIR` tree that an operator assembled is only
checked, never mounted. `poc/install-btrfs.sh` therefore does not need to mount
`/.top` inside the chroot, and it verifies after unmounting the target that
nothing of it is still mounted. A mount table that cannot be read is not an
empty one: the installer then refuses to report a finished install as successful
(and a failed run says its unmount could not be checked) instead of claiming
success with nothing looked at.

### The boot chains, and Secure Boot

The btrfs installer supports two chains, and which one it installs is fixed at
**ISO build time**, not at install time. The combined ZFS branch uses its ZBM
EFI payload and does not use the image's btrfs target-bootloader marker:

- **The signed chain (`build-iso.sh --secure-boot`, record value `signed-shim`).**
  The firmware reads the ESP's `EFI/BOOT/BOOTX64.EFI`, which is Debian's
  `shim-signed` shim under that name and verifies it against the Microsoft UEFI
  CA in the firmware's own `db`. Shim verifies `EFI/BOOT/grubx64.efi` using
  Debian's signing keys embedded in shim, then hands over to the signed Debian
  GRUB ([Debian Secure Boot documentation](https://wiki.debian.org/SecureBoot)).
  The signed GRUB image carries the embedded prefix
  `/EFI/debian`, so the file it reads is `EFI/debian/grub.cfg` — the delegator,
  not the menu. That file is two lines: a `search --no-floppy --fs-uuid
  --set=root` naming the ESP's UUID, then `configfile /EFI/dr/grub.cfg`. It is
  written BOTH by `install-btrfs.sh`, which knows the ESP's UUID at install
  time, and by `dr-state install-grub` (`_install_signed_chain`) from the
  recorded `/etc/dr-boot-chain`, so an installed signed system can restore the
  whole chain without the installer. Selecting the ESP by UUID and never by
  label or partition number keeps a second disk with the installer's ESP label
  but a different UUID from being chosen instead. `/EFI/dr/grub.cfg` — the
  menu `dr-state` owns and regenerates — then loads the signed kernel of the
  state it selects.
  The ESP is vfat, whose UUID `blkid` prints as two four-hex groups
  (`XXXX-XXXX`); the delegator's `search --fs-uuid` uses that exact fstab value,
  and dr-state validates the same shape case-insensitively.
  Known limitation: if another attached ESP has the same UUID, `search --fs-uuid` may resolve the wrong ESP; the offline exact-match check proves what dr-state wrote, not what GRUB resolves at boot.
  What is **not** signed: the `EFI/debian/grub.cfg` delegator, `/EFI/dr/grub.cfg`,
  the kernel command line, and every state. Nothing we build needs a signature
  for that to work: shim's signature covers shim, GRUB's covers GRUB and Linux's
  covers the kernel, and the configuration those signed binaries read afterwards
  is deliberately unsigned data — which is what lets a rollback change the boot
  target without re-signing anything.
- **The unsigned chain (no `--secure-boot`, record value `os`).** `dr-state
  install-grub` builds an EFI image with `grub-mkimage` (prefix `/EFI/dr`) and
  writes it to `EFI/BOOT/BOOTX64.EFI` itself. Nothing in it is signed, and a
  firmware with Secure Boot ON refuses it.

On both GRUB chains, the selector environment file is `<ESP>/EFI/dr/grubenv`.
The generated menu reads it with `load_env -f /EFI/dr/grubenv` and clears a
one-shot selection with `save_env -f /EFI/dr/grubenv next_entry`. These paths
are rooted at the ESP, so the signed chain does not look for the file beneath
its `/EFI/debian` prefix.

`--secure-boot` requires `--bootloader grub`. This installer builds no signed
systemd-boot chain: its `bootctl` / `install-systemd-boot` path lays down the
unsigned `systemd-bootx64.efi` at the removable-media path with no shim in
front of it, and a Secure Boot firmware starts nothing there unless
Microsoft-signed shim is the first stage. Refusing the pair by naming both
options is what keeps that a refusal instead of a silently dropped chain
choice; the installer applies the same rule to its own options.

Debian **does** ship a signed systemd-boot EFI —
`systemd-boot-efi-amd64-signed`, which `Provides: systemd-boot-efi-signed`, and
`systemd-boot` depends on it first ahead of the unsigned alternative. Existing
in the archive is not the same thing as a chain we build: that binary would be
the input of a signed systemd-boot chain that would need shim in front of it,
which is the flavour the MOK paragraph below describes and which is **not
implemented** here.

**On a host whose firmware has Secure Boot ON, an operator does nothing.** The
firmware already trusts the Microsoft CA chain shim verifies against, so the
signed chain needs no enrolment step. That it boots is **not** yet proven: no
guest with Secure Boot ON has been booted here, which is DR-186. A MOK
enrolment would be needed only on a host that has its **own** keys in the
firmware and ours is not among them; a Secure Boot flavour with an
owner-owned key and a MOK path is **not implemented** here.

### SSH on the installed target

`install-btrfs.sh` decides what SSH can do on the installed system, and the
install config only supplies one optional input for it. In the combined image,
the ZFS installer path refuses a config key or image-baked key because that
existing path does not consume root SSH keys.

- **One root key, optional, and repeatable on the command line.** `ROOT_SSH_AUTHORIZED_KEY` in `dr-install.conf`
  names exactly one OpenSSH public key (`ssh-ed25519`, `ecdsa-sha2-nistp256`,
  `ecdsa-sha2-nistp384`, `ecdsa-sha2-nistp521` or
  `ssh-rsa`; one base64 field; an optional comment). It is validated by
  `dr-plan` with its own rule, because the generic config value charset has no
  space; the refusal names the key and never echoes the value. The same value is
  passed unchanged to
  `install-btrfs.sh --root-ssh-authorized-key KEY`, which validates it again (the
  script can also be run by hand) and writes it to the target's
  `/root/.ssh/authorized_keys`: directory `0700`, file `0600`, `root:root`.
  On the command line the option is **repeatable**: each occurrence is validated
  on its own, the lines are written in the order given, and an identical line is
  written once. The ISO build bakes its keys in with
  `build-iso.sh --root-ssh-keys FILE` and hands them to the installer as
  repeated `--root-ssh-authorized-key` arguments, ahead of the config's key.
  Without any key nothing under `/root/.ssh` is created.
- **The NoCloud builder path** uses
  `build-seed.sh --root-ssh-authorized-key-file FILE` instead: `FILE` must hold
  exactly one public-key line, which is validated and staged on the medium as
  `root-ssh-authorized-key`; `poc/seed/user-data` passes it to the installer only
  when that staged file exists.
- **No user can log in with a password.** Every install, with or without a key,
  writes `<target>/etc/ssh/sshd_config.d/00-dr-no-password.conf` (`0644`,
  `root:root`) holding `PasswordAuthentication no` and
  `KbdInteractiveAuthentication no`, with a comment saying who wrote it. The name
  starts with `00-` because sshd keeps the **first** value it reads, so a
  drop-in that sorts later (cloud-init writes one) cannot turn password login back
  on. That holds for global settings only: a `Match` block added later in any
  file can turn password login back on for the addresses/users it matches (sshd
  matches a later `Match` after skipping the earlier global lines), and so can a
  drop-in whose name sorts before `00-` (for example `000-dr-...conf`). Both are
  outside what a fresh Debian target ships, and both are visible in
  `sshd -T`/`sshd -T -C user=root`. `sshd_config` itself is not edited. `PermitRootLogin` stays at Debian's
  default (`prohibit-password`), which admits key login and refuses password
  login for root; console and serial logins are unchanged.
- **The installer refuses when the drop-in would not be read.** If the target's
  `/etc/ssh/sshd_config` has no active
  `Include /etc/ssh/sshd_config.d/*.conf` line before any active
  `PasswordAuthentication`/`KbdInteractiveAuthentication` line, the install fails
  by name instead of installing a system whose SSH still accepts passwords.
- **Without a key the install still succeeds** and prints one line saying SSH
  login is impossible until a key is added.

#### Where the btrfs root ends: `ROOT_GIB`

The installer writes the ESP and a btrfs root, and then stops: the root
partition **ends** at `ROOT_GIB` whole GiB from the disk start, and the tail
after it stays unpartitioned **on purpose**. debian-install-v2 grows that root
into the free tail later and carves the data and swap partitions there, so the
tail must still be free when it runs.

- `ROOT_GIB` in `dr-install.conf`, or `--root-gib N` on `install-btrfs.sh`
  directly. Both name the root's **end**, not its size.
- Default **10** when the config does not set it. An explicitly empty
  `ROOT_GIB=` is refused by name: it is a value, not an absence, so it is never
  quietly replaced by the default.
- Minimum **8**: the btrfs root holds the base system and one OS state.
- Maximum is the target disk's size in GiB **minus 1 GiB of ESP budget minus 4
  GiB of free tail** that debian-install-v2 needs. `dr-plan` refuses a value
  above it and refuses a disk too small to hold the minimum; a value that does
  not fit is refused, never shrunk.
- A whole number of GiB only: `10.5`, `10G`, `+10`, `0x10` and a negative value
  are refused by name, and `010` is ten, not eight.

#### Paste-ready examples

An install config with one root key (the value is one line; the comment is
optional), and the same install driven from a shell on a bare target:

```text
# dr-install.conf
TARGET_DISK=/dev/disk/by-id/ata-EXAMPLE
HOSTNAME=drpoc
ROOT_GIB=10
ROOT_SSH_AUTHORIZED_KEY=ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... operator@laptop
```

```sh
# a build that bakes two root keys in and fixes the root password; the plaintext ends up in
# <OUT>.credentials.md (mode 0600) and nowhere else, and the build prints that path. Because the
# image embeds the password hash, the ISO itself is a credential: created 0600 (DR-156)
build-iso.sh --base debian-live.iso --out dr.iso --bootloader systemd-boot \
  --root-ssh-keys root-keys.pub --root-password fixed
```

```sh
# two keys for the same target, one of them spelled identically twice: written once, in this order
install-btrfs.sh --device /dev/vdb --yes --bootloader grub \
  --root-ssh-authorized-key "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... operator@laptop" \
  --root-ssh-authorized-key "ecdsa-sha2-nistp521 AAAAE2VjZHNhLXNoYTItbmlzdHA1MjEAAAAI... backup@laptop"

# and a target whose root password is generated at its first boot instead
install-btrfs.sh --device /dev/vdb --yes --bootloader grub --root-password-first-boot

# a root that ENDS at 160 GiB on a disk with room to spare: the ESP comes first, the root runs
# up to 160 GiB, and everything after it stays unpartitioned for debian-install-v2 to grow
# into (the value names the root's END, never its size)
install-btrfs.sh --device /dev/vdb --yes --bootloader grub --root-gib 160
```

```sh
# one key, then the pins the base should be stored with
install-btrfs.sh --device /dev/vdb --yes --bootloader grub \
  --root-ssh-authorized-key "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... operator@laptop"
iso/dr-parse-hostkeys /path/to/serial.log > base.hostkeys
```

On the NoCloud builder path the same key goes in a file of exactly one line:

```sh
printf '%s\n' "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI... operator@laptop" > root-key.pub
build-seed.sh --bootloader grub --root-ssh-authorized-key-file root-key.pub seed.iso
```

#### Host public keys on the console

After the install steps have succeeded and before the target is unmounted,
`install-btrfs.sh` prints one line per target host public key:

```text
DR-AUTOINSTALL-HOSTKEY <type> <base64>
```

The lines come only from regular `<target>/etc/ssh/ssh_host_*_key.pub` files (a
symlink is refused, a private-key file is never read), and the comment field is
dropped. The prefix is `dr-autoinstall`'s marker prefix, written by the installer
itself because the NoCloud seed path runs without `dr-autoinstall`. The whole set
is validated before the first line is printed: a `.pub` file that does not yield
such a line, or a missing ed25519 key, fails the install by name, so a partial
set can never look complete to whoever pins it. `--dry-run` prints no key line.

`iso/dr-parse-hostkeys FILE` turns those lines (rendered serial output or an
install log; one trailing CR per line is ignored) into `<type> <base64>` pins,
unique, in order of first appearance. In a serial log recorded from the unattended
ISO, every installer line carries the journal console prefix
`[ <seconds>] dr-autoinstall[<pid>]: ` (kernel, systemd and getty lines do not),
which the parser accepts in front of the bare marker line; any other text in front
of it (another identifier, a second prefix), or anything after the base64 (kernel
text, a comment), is refused. It exits non-zero with nothing printed when a line
containing the marker does not match. A line cut before the key field is refused;
a line cut *inside* the base64 of a type that appears once on the log is not
detected and becomes that type's pin, which is DR-158. So the refusals are: a cut
before the key field, a prefixed line carrying other text, a doubled prefix, one
type with two different keys, or no `ssh-ed25519` line at all. The prefix is
accepted rather than removed from the installer's output because printing bare
lines on the console would mean taking the unit's output out of journald
(`StandardOutput=journal+console` in `iso/config-hook`, which the parser matches):
the journal copy is what the running live system keeps, and the recorded serial
capture is the record that survives the power-off, because the journal and the
installer's own `/var/log/dr-autoinstall.log` are both in the RAM of a live system.

If the parser refuses a log, the keys can still be read from the machine itself:
log in on the console of the installed target and read the public keys from
`/etc/ssh/ssh_host_*_key.pub`. Those files are exactly what the pins are made
from. A refusal is typically caused by text the console mixed into a key line
(a login prompt reprinted while a key was printed, or a kernel message splitting
the line on a serial console).

**What is stored with a base:** only the parsed pins. The raw install log or
serial log is not a base's record: it is not advertised as one, a `.pub` file
line with a comment is not a pin, and no root password or hash is written to it
any more (DR-146 is closed by the build-time credential choice described below).

### Root password and the credentials document

The root password source depends on the filesystem branch, and the build writes
a document beside the image describing its choices. The btrfs branch uses the
image-level mode; the combined ZFS branch uses a resolved config password/hash,
the image-baked hash when mode is `fixed`, or the existing generated-password
flow. There is no "no password" image: every image ends up with a working
console login. On the btrfs `first-boot` path, the first boot generates and
shows a password; before then only a supported SSH key can log in. The ZFS
generated-password path displays its password during installation.

- **`build-iso.sh --root-password first-boot|fixed`** (default `first-boot`)
  selects where the password comes from and is always staged as
  `/dr/root-password-mode`.
  - `first-boot`: the installer locks root's password (the `!` hash) and the
    installed system generates one at its first boot. `fixed`: the build
    generates 12 characters from `A-Z0-9` out of `/dev/urandom`, hashes them with
    `openssl passwd -6 -stdin` and stages **only the hash** as
    `/dr/root-password-hash`. The plaintext appears in the credentials document
    and nowhere else: not in an argument list, not in the ISO, not on stdout,
    stderr or in any file left behind. A `fixed` image whose hash file is
    missing or is not a crypt(3) hash is refused by `dr-autoinstall` before any
    disk write. Because the image now carries the hash, **a `fixed` build makes
    the ISO itself a credential** (see the subsection "The ISO is a credential
    when it embeds a secret" below).
- **The combined image's password sources are branch-specific.** Its btrfs
  branch uses the same image-level mode and baked hash as `build-iso.sh`. The
  ZFS branch uses a password or hash from the resolved config, the image-baked
  hash when the image mode is `fixed`, or the existing ZFS generated-password
  flow. ZFS selection refuses when the image contains baked root SSH keys or
  the btrfs signed-shim marker. A **config-provided** key is a different case:
  the combined dispatcher refuses it too, but a ZFS-only image accepts it and
  silently drops it (DR-196).
- **`build-iso.sh --root-ssh-keys FILE`** (optional) bakes the image's root SSH
  keys in, `authorized_keys` style: blank lines and lines starting with `#` are
  skipped, one trailing CR is ignored, and every other line must pass the key
  rule. Zero keys, or one bad line, refuses the build naming the line number and
  never echoing the line. The keys are staged as `/dr/root-authorized-keys`.
- **The config still wins.** A `dr-install.conf` (embedded with `--config` or
  attached as a `CIDATA` medium) may set `ROOT_PASSWORD` or
  `ROOT_PASSWORD_HASH`, and that password wins at install time over the image's
  own choice; the document says so and does not pretend otherwise. An **empty**
  `ROOT_PASSWORD=` is not a password: `dr-plan` carries a config value through only
  when it is non-empty, so the install falls back to the image's own source, and
  the build and the document treat it the same way. An empty
  `ROOT_PASSWORD_HASH=` is refused by name instead (`dr-plan` applies its crypt-hash
  rule to the value: `ROOT_PASSWORD_HASH is not a crypt hash`), because an empty
  hash is not a password but a mistake in the config. A `CIDATA` medium's config
  **replaces** the embedded one rather than being merged into it, so the embedded config's
  keys and password do not apply to such an install. Passing `--root-password`
  explicitly together with a config that sets a password is therefore refused by
  the build instead of silently losing.
- **On the btrfs branch, password precedence at install time** is exactly one of three sources, and
  `dr-autoinstall` names the one it used with the marker
  `DR-AUTOINSTALL-ROOT-PASSWORD source=config|fixed|first-boot` (no secret): the
  config's own `ROOT_PASSWORD_HASH`/`ROOT_PASSWORD`, else the hash baked into a
  `fixed` image, else `--root-password-first-boot`.
- **`<OUT>.credentials.md`** is written beside every successful build: mode
  `0600` from the moment it exists, moved into place atomically after the ISO.
  It records the ISO file name and sha256, the target bootloader, where the root
  password comes from (the password itself only for `fixed`), the baked public
  key lines or `none`, that SSH password login is refused, that an install
  config can still add a key or set the password, and whether the ISO is itself
  a credential. The build prints its path. A build that fails writes no new ISO
  and no document, but one that is interrupted between the two final moves can
  leave the new ISO at `--out` with no document beside it; and because the old
  document is removed just before the new ISO is moved into place (the
  credentials document is moved last), a build that
  fails in those two final moves can lose the earlier one too, while a failure
  of the document's own move leaves no ISO at `--out`. A document from an earlier
  build of the same `--out` therefore never survives beside a newer ISO. **A build
  to the same `--out`
  replaces the earlier credentials document without asking**, and for a `fixed`
  image that document is the only record of the root password of a machine that
  was already installed from the older ISO (and the only place its plaintext
  exists at all): save the password somewhere else before any rebuild, or build
  to a different `--out`. There is no refusal, no override flag and no
  automatic copy for this (operator decision 2026-11-30, D40).

#### The ISO is a credential when it embeds a secret

An ISO carries a secret when the root password mode is `fixed` (it holds
`/dr/root-password-hash`, a hash of the installed system's root password) or
when `--config` was given (`/dr/dr-install.conf` is embedded **without being
inspected**, so any config counts: one may set `ROOT_PASSWORD` in clear text).
Baked root SSH keys are public keys and do not count. The build decides this in
one place and derives both the file mode and the document's claim from it, so
the two cannot disagree silently (DR-156).

- **Every build writes the ISO into a fresh private directory**, `mktemp -d`
  mode `0700`, in `--out`'s own directory, so the final move into place stays a
  rename on one filesystem. **Only a build that embeds a secret creates the
  image `0600`:** the writer runs under `umask 077`, then the finished part
  file's mode is set to `0600` and read back. Anything but `0600` fails the
  build with a message naming the file mode it read, leaving neither a new ISO
  nor a new document, and leaving an older pair at `--out` untouched. That also
  holds when an older, wider file already sits at `--out`. The read-back checks
  what the filesystem applied: it refuses a filesystem that does not apply that
  mode, and it does not turn a writer that ignored the `umask` into a refusal:
  the `chmod 0600` runs before the read and repairs such a file, while the `0700`
  directory is what keeps the image unreadable during the write.
- **A build without a secret keeps the caller's umask**: the image is written
  into the same private directory, but it is not `chmod`ed (a plain `first-boot`
  image with no `--config` is `0644` under `umask 022`, `0640` under `umask 027`).
- **The base must be a stock Debian live ISO.** The build lists the base's
  root read-only before anything is created. The remaster merges the mapped
  payload tree into the base's tree, so a base ISO that already carries /dr is
  refused by name: an earlier build's `/dr/root-authorized-keys` (the
  installer passes those keys to the target while this build's document says
  `none`), `/dr/dr-install.conf` or `/dr/root-password-hash` would otherwise
  survive into an image whose new document describes only what this build
  staged. A listing
  that fails, or one that does not name `/boot`, refuses the same way: absence
  of `/dr` is decided from a successful root listing, never from a failed lookup
  of `/dr` (DR-161).
- **Only the finished part file's mode is read back.** The private directory's
  mode, the part file's mode while it is being written and the mode of
  `--scratch` **is not checked at all**, on the same filesystem or on another
  one: the read-back reads the `0600` of the finished file and nothing else, and
  `--scratch` is used as it is given, whatever its own mode is and whatever a
  mount does to it.
- **The guarantee needs a filesystem with POSIX modes.** With `--out` on `vfat`
  or `exFAT` (a stick), or on a mount whose mode is decided by the mount itself,
  `chmod` does not apply: the secret bytes of the part ISO and of the scratch
  (default beside `--out`: the hash and a copy of the config) lie under the
  mount's protection while they exist, the build is refused unless the mount
  itself shows the finished part file as `0600`, and that refusal comes only after
  they were written. Read from the code and from how those filesystems behave, not
  measured.
- **Leftovers from a killed build are not cleaned up by a later build.** A
  build that dies without its `EXIT` trap leaves `.dr-iso.*` and `dr-build.*`
  directories beside `--out` (or in `--scratch`) and a
  `<out>.credentials.md.tmp.*` file (mode `0600`, which a killed `fixed` build
  can leave holding the clear password); a `*.iso.part` file from an older
  version of this script is no longer removed by a later build either. They may
  hold the password hash, the clear password or the embedded config, so check
  for them and delete them.
- **The document states the claim**, right after the sha256 line, in one of
  two forms: `ISO is a credential: yes (<reasons>), file mode 0600`, where
  `<reasons>` is `root password hash`, `embedded install config`, or both
  joined with `, `; or `ISO is a credential: no (no password hash and no install
  config embedded)`. A config-only build therefore writes `yes (embedded install
  config), file mode 0600`. After a `yes` line one sentence follows: anyone who
  can read the ISO, or a stick or a copy made from it, can read what it
  embeds, and a copy does not keep the file mode. **A copy loses that
  protection** (a Ventoy stick, an upload, another user's job directory), so a
  copy must be handled like the credentials document.

#### The first boot of a `first-boot` image

With `--root-password first-boot` the installer writes four things and, in
another mode, none of them: the flag `/etc/dr-firstboot-password.pending`
(`0600`), the generator `/usr/local/sbin/dr-firstboot-password`, the oneshot
`dr-firstboot-password.service` (`ConditionPathExists=` the flag,
`Wants=`/`Before=getty-pre.target`, wanted by `multi-user.target`), and
`/etc/profile.d/dr-firstboot-password.sh`. **Every boot until the first
interactive root login** runs the generator, which makes a fresh 12-character
password from `A-Z0-9`, writes `/run/issue.d/50-dr-root-password.issue` (`0600`,
the directory itself `0755`) with a line naming the root password and the
password itself, and sets it through `chpasswd` on stdin. agetty prints
`/run/issue.d/*.issue` above the login prompt. The password never reaches
stdout, stderr, the journal, an argument list or any other file, and the
generator never runs under `set -x`. **The generator does not remove the flag.**
On failure it removes the issue file, keeps the flag and exits non-zero, so the
next boot tries again.

The `profile.d` hook is **sourced** by `/etc/profile` for every login shell, so it
never calls `exit` or `return` at top level (that would end the login shell of
every user, root's included) and it leaves no variable of its own in the shell
that sourced it (its names are `_dr_`-prefixed and unset before it ends, so a
`ROOT` or `ISSUE` the caller already held is neither changed nor exported to its
children). It acts only in an **interactive root** shell and only when the issue
file exists, and then removes the issue file *and* the flag; the next boot
therefore keeps the current password. The first login sets no password — it
only removes the flag and the shown block, so `passwd` remains the thing that
changes the password. Non-interactive root
shells (`ssh root@host command`, `su -c`), any non-root user and login shells
without a shown password change nothing.

The console display is only supported on **Debian trixie**: agetty reads
`/run/issue.d` only from util-linux 2.41, and bookworm ships 2.38, which reads
the directory only when `/etc/issue` does not exist (Debian ships it). So a
first-boot install for any suite other than trixie is refused by name before
anything touches a disk — by `install-btrfs.sh` itself, by `dr-autoinstall`
before it starts the installer, and by `build-iso.sh` when an embedded config
asks for another suite while the mode is first-boot and the config sets no
password. A config password and a `fixed` image carry the password elsewhere and
work with any suite.

Four consequences an operator must plan for, three of which live in the root
state:

- **The password is also on the serial console, so a serial capture records it.**
  The installed kernel command line carries `console=tty0 console=ttyS0,115200`,
  so `serial-getty@ttyS0` prints the same issue block on every prompt until the
  first root login. A serial log, an IPMI/SoL recording or a VM console capture
  of the first boot holds the password in clear text. Keep such a capture like a
  credential, and run `passwd` after the first login so the shown password stops
  being the one that works.
- **A rollback to a state from before the first root login makes a new
  password.** The flag and the shadow entry roll back with the OS state, so the
  next boot generates and shows another password.
- **Until the first root login, every boot replaces the password.** The
  password printed above the prompt belongs to the boot that printed it; a
  reboot before that login makes and shows a new one, so a reboot or a power cut
  cannot leave a machine that shows no password and has none. **That includes a
  password set without an interactive root login:** while the flag exists, a
  password set by `ssh -t root@host passwd`, by `ssh root@host chpasswd`, by
  automation, or by a NoCloud seed's `runcmd`/`bootcmd` on that first boot,
  is overwritten at the next boot, so
  log in interactively first (the hook then removes the flag) and change the
  password after that.
- **Before the first boot has set a password root's password is locked.** There
  is no "no password" image, but in `first-boot` mode the `!` hash makes every
  PAM password check fail until the generator runs, so at that first console
  prompt only a baked SSH key gets in: the console prints the prompt and accepts
  nothing typed at it. The first boot then makes and shows the password that
  works.

State names use the same schema with either bootloader. The sequence is first,
so lexical order matches creation order even if the guest clock moves backward
or a state is deleted. The timestamp is UTC and readable at a glance. Examples:

```text
@os-000001-20261121-120000Z-install
@os-000002-20261121-121500Z-apt
@os-000003-20261121-123000Z-manual-before-driver
```

The first install receives sequence `000001`; a snapshot reserves the next
sequence before it is created. `/.top/.dr-state/last-sequence` is a durable
high-water mark. Deleting or pruning a state never decreases it, so gaps are
expected and IDs are never reused. If the counter is missing or malformed,
snapshot creation fails closed instead of guessing. It must remain outside the
OS-state subvolumes and must not be deleted as cleanup. This fresh-install
schema does not migrate historical `@os-0001` disks; their state names remain
as they were, and they must keep using their matching existing runtime. There
is no migration or counter-adoption command.

A manual snapshot can include a concise reason and an optional note, for
example:

```sh
dr-state snapshot --reason before-upgrade --note "Before testing graphics driver 2.4"
```

Each initialized install state and new snapshot has a report sidecar under
`/.top/.dr-state/metadata/`, outside the OS subvolumes. It records the sequence
and slug as well as the full reason, optional note, OS release, kernel, selected
package versions, and APT plan. For the initial install state that kernel is the
state's own newest complete kernel/initrd pair, not the kernel of the environment
that ran `initialize-state` (inside the installer chroot `uname -r` reports the
Live ISO's kernel). `dr-state list` gives a compact inventory,
`dr-state list --long` expands every state, and `dr-state show STATE` reports
the captured UTC creation time, source, reason, note, parent state, OS release,
running kernel, selected core package versions, and any APT package actions.
APT snapshots automatically record their planned package changes. The sidecar
survives OS rollback but is not part of the boot recovery chain; supported
state deletion and pruning remove the matching sidecar.

The target bootloader changes how each OS state is made bootable:

- **GRUB:** the installer installs Debian's GRUB EFI package. GRUB reads a
  state's kernel from btrfs; `dr-state` generates menu entries and manages the
  persistent default and one-shot selection.
- **systemd-boot:** the installer installs `systemd-boot`,
  `systemd-boot-efi` and `systemd-boot-tools`, runs `bootctl install --no-variables`, and records the
  backend in `/etc/dr-state.conf` and an ESP marker. `bootctl` is in `systemd-boot-tools`, not
  `systemd`: both this install and every later `set-default`/`boot-once`/`gen-menu` run it. Since systemd-boot cannot
  read kernels from btrfs, `dr-state` copies each bootable state's kernel and
  initrd to the ESP and writes Boot Loader Specification entries. The apt and
  `zz-dr-state` kernel hooks ship as root-owned files under `files/etc/` and are
  shared with GRUB, but activate only after the initial state and default menu
  exist. The installer diverts
  Debian's `/etc/kernel/postinst.d/zz-systemd-boot` and
  `/etc/kernel/postrm.d/zz-systemd-boot` scripts into
  `/etc/kernel/dr-disabled/`, outside both hook directories, so neither
  ordinary nor LSB-aware `run-parts` invokes them. The systemd-boot package
  post-install script also calls `kernel-install` directly, so the installer
  disables the stock `/usr/lib/kernel/install.d/90-loaderentry.install`
  writer with `/etc/kernel/install.d/90-loaderentry.install -> /dev/null`.
  `dr-state` is then the sole writer of per-state BLS entries.

## Installation and use flows

### Product installation: M2 Debian Live ISO

1. Build or obtain the chosen UEFI Live ISO variant and boot it on the machine
   that will receive Debian. The variant fixes the target bootloader at build
   time.
2. Choose the unattended-install menu entry, or boot the Live system entry for
   manual work. The unattended entry starts `dr-autoinstall` through
   `live-config`.
3. Optionally provide install settings from one source: an attached `CIDATA`
   medium containing `dr-install.conf`, a config embedded in the ISO, or the
   `dr.config=https://…` kernel parameter. The same medium may also carry the
   INSTALLED SYSTEM's first-boot seed: `user-data` and `meta-data` in its top
   level beside `dr-install.conf` are read by cloud-init after the target boots
   for the first time. The medium's label counts in any
   letter case (`CIDATA`, `cidata`, `CiData`), and a label padded with leading
   or trailing blanks counts too. A medium so labelled is USED or the install
   is REFUSED: one that cannot be mounted, or that has no top-level
   `dr-install.conf`, refuses the install instead of falling back to the
   embedded or URL config, so a cloud-init NoCloud seed carrying only
   `user-data`/`meta-data` (which is how the builder guest is seeded) or an old
   disk carrying that label **without a top-level
   `dr-install.conf`** refuses it too; an old medium that still holds the
   top-level file IS USED, however old, when it is the only labelled medium. Attach exactly one medium carrying the label: with two
   or more the install is refused before anything is mounted (a hybrid image
   that shows the label on the disk and on its partition counts as two), and a
   config that sets nothing (no known key with a non-empty value) is refused as
   well (D41, D42). Only without any such medium does the installer check the
   remaining sources in this order: embedded file, URL. Media are listed once,
   before the disk plan; a medium that appears after that listing is not seen
   (DR-174).
4. `dr-autoinstall` asks `dr-plan` to choose or validate a whole target disk.
   With no config, it proceeds only when there is one qualifying internal
   disk and requires typed confirmation before wiping it. Ambiguous or unsafe
   selections are refused. It downloads Debian tools, plans again, and refuses
   if the target identity changed or the disk already contains a rollback
   system without an explicit reinstall setting.

   **Where that typed confirmation appears.** For the unattended entry the question is asked, and its
   answer read, on the console named LAST on the kernel's boot line: it goes
   to `/dev/console`, which the kernel makes that console. Our ISO boots with `console=tty0
   console=ttyS0,115200`, so the question appears, and is answered, only on the
   serial console at 115200 baud: an operator sitting at a monitor and keyboard
   **does not see the question** and should install with a config instead. A host
   whose serial port does not work is the exception: the kernel may then keep the
   monitor as the console, and the question appears there (read from code, not
   observed on real hardware). While it waits, the installer stops that console's
   login prompt, which would otherwise read what is typed, and brings it back
   afterwards in every outcome (right answer, wrong answer, nothing typed), and a
   login someone already opened on that console is ended by that stop. On 2026-12-01
   a guest run observed, on the serial console, that the boot entry's question could
   be answered, that the login prompt was back after a right, a wrong and a missing
   answer, and that an open login was ended when the unit was started from it (R1-R4,
   R3c of [RESULTS-VM-CONFIRM-2026-12-01.md](RESULTS-VM-CONFIRM-2026-12-01.md),
   rollback controller default 2026-12-01). Still unobserved are a killed installer
   or a restore that fails, leaving the console's login prompt off until the next
   boot, a monitor console, and a real serial line. A **run by hand** — the script
   started from a shell, for example under `sudo` from a login — asks on the terminal it was started from
   (`CONFIRM_TTY=/dev/tty`, a plain assignment beside the console) and reads the
   answer there; it stops no login prompt and opens no other device (a login on the
   serial console has that console as its terminal), and it refuses, asking the
   operator to run the installer from a terminal, when that
   terminal cannot be opened (a service, or ssh without a tty), instead of falling
   back to the console. In the same guest run the command started under `sudo` from a
   serial login ran on its own pseudo-terminal (`/dev/pts/0`) while the installer read
   the serial console, and the typed answer was not received (R3b with a wrong answer,
   R3d with the right one); that `sudo`'s relay took the typed line is inferred, not
   observed, and only that way of starting a hand run was tried, on the earlier code.
   That hand-run fix came after the run and is not proven in a guest. After a refusal,
   reboot to be asked again (D43).
5. The ISO's embedded target choice is validated and passed with the checked
   disk to `install-btrfs.sh`. The installer creates the timestamped initial
   state, writes its `000001` metadata and sequence counter, generates the
   selected boot menu, and powers off by default. Remove the Live media and
   boot the target.
6. Use Debian normally. Before package changes, the APT hook snapshots the
   running OS state and records the planned package operations. Before a
   manual change, create a snapshot with `--reason` and an optional `--note`.
   Use `dr-state list` to inventory states and `dr-state show STATE` for the
   captured OS, kernel, package, and note details. After manually booting a
   known-good older state, `set-default` makes it permanent and
   `delete STATE --yes` removes an unusable inactive OS state.
   `prune --keep N` removes excess older snapshots. User and service data
   stays in separate subvolumes.

The optional M2 `CIDATA` medium is a **configuration medium**: it supplies
`dr-install.conf` directly to `dr-autoinstall`. The installed system carries
cloud-init and runs it on every boot, so the same medium can also carry the
seed of that first boot: `iso/build-cidata.sh --user-data FILE --meta-data FILE`
images both under cloud-init's own names at the medium's top level, beside
`dr-install.conf`, so ONE stick serves the install and the installed system's
first boot (D44). The seed is the operator's file: the build copies it byte for
byte, validates nothing in it (cloud-init is its only reader), requires both
names together, and refuses a missing, symlinked, non-regular or unreadable one
by name. The medium is ISO9660 (Rock Ridge): `dr-autoinstall` mounts any device
labelled `cidata` read-only whatever its filesystem, but cloud-init's NoCloud
datasource reads only a vfat or ISO9660 volume, so a stick carrying that label
on btrfs or ext4 is an install config cloud-init never reads (DR-184), and its
seed is silently ignored rather than refused.

A medium that carries only a seed and no `dr-install.conf` is not a config
medium: `dr-autoinstall` refuses that install, and its message names both causes
(a cloud-init-only seed is not an install config, and the operator's own stick
lost its config). The medium's label counts in any letter case, and a label
padded with leading or trailing blanks counts too; a medium so labelled is
either used or the install is refused (D41): without a top-level
`dr-install.conf` it refuses it, so a cloud-init-only seed must be removed before
the install; so does an old disk with that label **without a top-level
`dr-install.conf`**, a medium that cannot be mounted and one without a
top-level `dr-install.conf`. An old medium that still holds the top-level
file IS USED, however old, when it is the only labelled medium. Attach exactly one medium carrying the label: with two or more the install
is refused before anything is mounted, and a hybrid image that shows the label
on the disk and on its partition counts as two. A config that sets nothing (no
known key with a non-empty value) is refused as well (D42). Media are listed
once: a stick that appears after that listing is not seen (DR-174). Without
such a medium,
path. `iso/build-cidata.sh` builds it, and because the config it carries may set
`ROOT_PASSWORD` in clear text, **every CIDATA image is a credential**: the
script applies the same mechanism the ISO build uses, with no secret test in
front of it. The image is written under `umask 077` inside a fresh `0700`
directory `.dr-cidata.*` beside `--out` (so the final move into place is a
rename on one filesystem), the finished file is set to `0600` and its mode is
read back, and a filesystem that does not apply that mode is refused instead of
published. An older file at `--out` survives a failed build untouched: the
script removes only what it created, never a part file it found. It writes no
credentials document, and it does not create a missing output directory. A
**copy** of the medium (a stick written with `dd`, an upload, another user's job
directory) does not keep the mode, so treat every copy exactly like the
password the config holds. On `vfat`/`exFAT` (a stick), or on a mount whose modes
are decided by the mount itself, the same limit applies as for the ISO: `chmod`
does not apply, the build is refused unless the mount itself shows the finished
image as `0600`, and that refusal comes only after the bytes were written. The
config itself is copied in clear text into a `cidata.*` directory under `$TMPDIR`
before it is imaged, where only that directory's `0700` mode protects it: a
`$TMPDIR` without POSIX modes does not give it that mode and nothing checks it.
A build that is killed can leave `.dr-cidata.*` beside `--out` and
a `cidata.*` directory in `$TMPDIR` (default `/tmp`) holding a copy of the
config; a later build does not clean them up, so check for them and delete
them.

### Automated PoC installation: cloud image plus NoCloud seed

1. Boot a Debian generic cloud image as a builder guest with a blank target
   virtual disk attached.
2. Attach the NoCloud seed ISO. Cloud-init reads its `user-data` and
   `meta-data`; the user-data installs the build tools, mounts the seed, reads
   the `bootloader` marker, and runs `install-btrfs.sh` against the disposable
   target disk.
3. Shut down the builder guest. Boot the installed target disk on its own,
   then run guest scenarios for snapshots, rollback, defaults, kernel
   handling, and bootloader behavior.

The NoCloud seed ISO is required by this **automated builder recipe as
currently written**. Another way to provision the builder guest could replace
it. It is not the product installer ISO, is not installed on the target, and
is not needed by the M2 Live installation flow.

### Direct answer: is the NoCloud seed optional?

**Yes, it is optional for installing the product with the M2 Live ISO.** The
M2 installer can get its settings from an embedded file, an HTTPS URL, or the
guarded console-confirm path. An attached M2 `CIDATA` config medium is also
optional. The NoCloud seed is needed only by the current cloud-image PoC
automation, where cloud-init uses it to start the builder install.

## Code and evidence map

| Topic | Source or evidence |
|---|---|
| M2 btrfs ISO construction and config flow | `iso/build-iso.sh`, `iso/dr-autoinstall`, `iso/dr-plan`, `iso/build-cidata.sh` |
| Combined filesystem selection and image construction | `iso/build-combined-iso.sh`, `iso/dr-autoinstall`, `iso/dr-zfs-autoinstall.sh`, `iso/dr-plan`, `iso/test-build-combined-iso.sh` |
| ZFS-only ISO construction | `iso/build-zfs-iso.sh`, `iso/dr-zfs-autoinstall.sh`, `iso/zfs-config-hook.sh`, `iso/fetch-zbm-efi.sh` |
| Root SSH key, no-password SSH, host-key pins | `poc/install-btrfs.sh`, `iso/dr-plan`, `iso/dr-parse-hostkeys`, `poc/build-seed.sh`, `poc/seed/user-data` |
| Shared target installation and layout | `poc/install-btrfs.sh` |
| Snapshots, menus, boot-once, defaults, deletion, pruning | `files/usr/local/sbin/dr-state` and `files/usr/local/lib/dr-state/dr_state/` |
| Recovery contract, destructive acceptance scenarios, and recovery boundary | [ROLLBACK-RECOVERY.md](ROLLBACK-RECOVERY.md) |
| Cloud-image NoCloud builder | `poc/build-seed.sh`, `poc/seed/user-data`, `poc/seed/meta-data` |
| Installed system's cloud-init identity and the seed on the CIDATA medium | `poc/install-btrfs.sh` (`# BEGIN cloud-init identity`), `iso/build-cidata.sh`, `iso/examples/no-cloud-user-data`, `iso/examples/no-cloud-meta-data`, `iso/test-no-cloud-example.sh` |
| M2 guest evidence and limits | [RESULTS-M2-UNATTENDED-ISO-2026-11-18.md](RESULTS-M2-UNATTENDED-ISO-2026-11-18.md) |
| Installer ISO guest acceptance run, 2026-12-01, and the unanswerable typed confirmation it found | [RESULTS-VM-ISO-2026-12-01.md](RESULTS-VM-ISO-2026-12-01.md) |
| Typed `ERASE` confirmation in a guest, 2026-12-01: the boot entry answers it and the login prompt returns; a hand run under `sudo` from a serial login did not answer it, on the code before the fix | [RESULTS-VM-CONFIRM-2026-12-01.md](RESULTS-VM-CONFIRM-2026-12-01.md) |
| systemd-boot implementation, guest findings, and offline coverage | [SDBOOT-VARIANT-2026-11-18.md](SDBOOT-VARIANT-2026-11-18.md) |
| Product decisions and rationale | [DESIGN-GUIDE.md](DESIGN-GUIDE.md) |
| Current work order | [`../TODO.md`](../TODO.md) |

Update this page when media contents, bootloader selection, config precedence,
target layout, or install flow changes. Keep dated reports tied to the exact
build and guest evidence they record.
