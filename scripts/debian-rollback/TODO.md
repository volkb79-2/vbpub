# debian-rollback status

This is the project's only status page. Architecture and operating details are
in [INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md),
[ROLLBACK-RECOVERY.md](docs/ROLLBACK-RECOVERY.md), and
[DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md). Decisions are recorded in the design
guide; work packages are tracked below.

## Done

- **systemd-boot target variant:** merged in `9bd4e5dcd`; evidence is in the
  [M2 results](docs/RESULTS-SDBOOT-M2-2026-11-22.md) and [NoCloud builder results](docs/RESULTS-SDBOOT-NOCLOUD-2026-11-23.md).
- **M2 target ISO variants:** GRUB-target and systemd-boot-target are done;
  both are covered by the [M2 results](docs/RESULTS-SDBOOT-M2-2026-11-22.md).
- **Install key, host-key console lines, no SSH password login (P-rollback-31b):**
  `ROOT_SSH_AUTHORIZED_KEY` (or `install-btrfs.sh --root-ssh-authorized-key`,
  `build-seed.sh --root-ssh-authorized-key-file` on the NoCloud path), the
  `DR-AUTOINSTALL-HOSTKEY` markers with `iso/dr-parse-hostkeys`, and the
  `00-dr-no-password.conf` drop-in every install writes. Offline lane covered;
  the installed-target behaviour still needs a VM or real host (see
  [INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md) "SSH on the
  installed target").
- **Build-time credentials (P-rollback-cred):** `build-iso.sh --root-ssh-keys
  FILE` bakes root keys in, `--root-password first-boot|fixed` chooses where the
  target's root password comes from, `install-btrfs.sh`
  `--root-ssh-authorized-key` is repeatable and gained
  `--root-password-first-boot`, and every successful build writes
  `<OUT>.credentials.md` (0600, atomic). `dr-autoinstall` reads
  `/dr/root-password-mode` (refusing before any disk write when it is missing or
  invalid) and reports `DR-AUTOINSTALL-ROOT-PASSWORD source=config|fixed|first-boot`
  instead of logging a generated password (DR-146 closed). The accepted key types
  now include `ecdsa-sha2-nistp384` and `ecdsa-sha2-nistp521`. Offline lane
  covered; first-boot behaviour (issue file above the console prompt, `chpasswd`,
  the profile.d removal) still needs a VM or real host (see
  [INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md) "Root password
  and the credentials document").

2026-11-24: `poc/dr-qemu.sh` retired in favour of `vm-lab start --plain-host` (vm-lab VML-BL-07); source at `a5802b837:scripts/debian-rollback/poc/dr-qemu.sh`

## ZFS

The L3 core port now includes `storage/zfs.py` and `boot/zbm.py`; DR-84 records
the earlier core split. The separate ZFS builder and the combined
btrfs-or-ZFS builder are in the source tree. Both have since been built from
the checksum-verified stock Debian Live base and accepted in guests: the
combined image's btrfs and ZFS branches each installed a disk and booted it
media-free with and without a DHCP answer (2026-12-10 and 2026-12-12), and the
ZFS-only image the same (2026-12-12). What each run proves, and the RAM each
install needs, is in [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md). DR-96 tracks
the snapshot, clone/promote rollback and no-swap behaviour that those runs
exercise; DR-192 keeps only its remaining guest checks. PoC evidence is
archived outside git (it contains a password hash); the install and runtime
history remains in the [ZFS PoC plan](docs/ZFS-POC-PLAN.md) and its dated
reports.

2026-11-24: the last PoC candidate ISO (`findmnt-securehandoff`) installed in a TCG guest (3072 MiB, 4 vCPUs): `DR-ZFS-AUTOINSTALL-DONE rc=0` after 4,978 s, clean power-off. First-boot acceptance was not run: it tests the superseded state manager. The installed disk is kept read-only as the base for the ZFS guest acceptance.

## Work order

- Done:
  - Root-partition end as an install setting (`ROOT_GIB` in `dr-install.conf`,
    `--root-gib` on `install-btrfs.sh`): default 10 GiB, minimum 8, maximum the
    disk minus 1 GiB ESP and the 4 GiB tail debian-install-v2 grows into.
    `dr-plan` validates it against the chosen disk, and an explicitly empty
    value is refused rather than replaced by the default
    ([INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md) "Where
    the btrfs root ends").
  - Status documents (P-rollback-02).
  - vm-lab inspector (P-rollback-03).
  - Lint of the disk-wiping guards (P-rollback-04).
  - Core-split design (P-rollback-10, [DESIGN-CORE-SPLIT.md](docs/DESIGN-CORE-SPLIT.md)).
  - bootctl spike (P-rollback-11, [SPIKE-BOOTCTL-ORACLE.md](docs/SPIKE-BOOTCTL-ORACLE.md)).
  - ZFS plan rewrite (P-rollback-12, [ZFS-POC-PLAN.md](docs/ZFS-POC-PLAN.md)).
- In progress:
  - Stdlib Python core, first part (P-rollback-20a).
  - vm-lab start on a plain Docker host (P-rollback-30).
  - Backlog migration (P-rollback-05).
- Next:
  - Python core with the btrfs and GRUB backends (P-rollback-20b), then
    systemd-boot (P-rollback-21) and the apt hook and retention work
    (P-rollback-22).
  - Guest session in `vm-lab` (P-rollback-31).
- Later:
  - Loader-contract tier.
  - Release matrix on ISO-built disks.
  - Build the combined installer ISO from a verified Debian Live base and run
    P-44 guest acceptance against its ZFS selection (DR-192, DR-96).

## Open items

Open items are in [KNOWN_ISSUES_TODO_BACKLOG.md](KNOWN_ISSUES_TODO_BACKLOG.md) (DR-82 and up); closed ones are in [archive/](archive/).
