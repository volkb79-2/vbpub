<!-- backlog-format: 1; prefix: DR- -->
# debian-rollback backlog

Normative behaviour is in [README.md](README.md) and [docs/](docs/). The current status page and work order are [TODO.md](TODO.md).
Closed items are one line each in [archive/](archive/). The format is [docs/BACKLOG-FORMAT.md](../../docs/BACKLOG-FORMAT.md).

## DR-82 — F11: stdlib Python, runtime outside the states, versioned formats

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-20, P-rollback-21, H2, M2, scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md

**Problem.** F11 is decided by DESIGN-CORE-SPLIT (stdlib Python, runtime outside every state, a `format` file per global format), but the code is still the bash `dr-state`. **Wanted.** Implement the decision in P-rollback-20 and P-rollback-21.

## DR-83 — One state-ID grammar; foreign `@os-*` unmanaged; legacy code removed

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-20, H1

**Problem.** Three name grammars coexist and about 25 legacy and `.conf` code paths serve no supported disk. **Wanted.** `states()` returns only names that pass the canonical grammar, other `@os-*` objects are listed as unmanaged and never touched, and the legacy readers, migrations and tests are deleted.

## DR-85 — Snapshot never fails on menu capacity

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-22, P-rollback-40, H5, F13

**Problem.** A full ESP makes `gen-menu` fail after the snapshot exists, apt aborts, and a retry inside the dedupe window slips through. **Wanted.** Snapshot success means subvolume plus sidecar, the menu degrades (default and running entries first), `prune` is capacity-aware (DESIGN-CORE-SPLIT D20) with no automatic retention (DESIGN-CORE-SPLIT D34, operator 2026-11-24), and a guest scenario exhausts the ESP.

## DR-86 — Bootloader from the ESP marker only

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-20, M1

**Problem.** The backend is chosen from two sources, one of which (`/etc/dr-state.conf` inside each state) rolls back, so a rolled-back state can make every command die, including `set-default`. **Wanted.** The ESP marker is the only source; `BOOTLOADER=`, the conflict logic, their tests and the dr-serial mirror are removed.

## DR-87 — Loader-contract tier: bootctl offline and ESP boot in vm-lab

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-24, P-rollback-32, H3, VML-BL-09

**Problem.** Loader contracts are verified only by a full guest, so a wrong reading of the loader costs a 19-minute build. **Wanted.** An offline test running the real `bootctl --no-variables list --json=short` on a generated tree, plus a small QEMU/OVMF ESP-fixture boot (lane `loader-boot`).

## DR-88 — `check`, `--json`; dr-serial observes only

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-24, P-rollback-26, H4, L4

**Problem.** The guest driver mirrors dr-state's grammars and temp names, and selects recovery entries by position. **Wanted.** `dr-state check` and `list/show --json` own the invariants, scenarios assert observable behaviour and select by title, and the mirror parsers are deleted.

## DR-89 — One APT hook

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-22, M3, scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md

**Problem.** Pre-Invoke and Pre-Install-Pkgs both snapshot, and only the dedupe window keeps it to one. **Wanted.** `DPkg::Pre-Install-Pkgs` alone (DESIGN-CORE-SPLIT D18), proven on removal-only runs.

## DR-90 — Metadata `kind` and `pinned`

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-22, M4

**Problem.** Retention policy is derived from name slugs, and the running state keeps stale install-time metadata. **Wanted.** Sidecar fields `kind=live|checkpoint` and `pinned`; `list` marks the live state as changed since capture.

## DR-91 — Kernel hash cache

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-23, M5

**Problem.** `gen-menu` re-hashes every kernel and initrd on each call, roughly 0.5-1 GB read several times per apt upgrade. **Wanted.** A hash cache keyed by device, inode, size and mtime in the control directory.

## DR-92 — Counter floor from names and sidecars

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-22, M6

**Problem.** A missing or corrupt counter file blocks all package management. **Wanted.** The floor is the maximum of the counter, the sequences in names and the sequences in sidecars; a repair under the lock with a warning, and the rare repeat documented.

## DR-95 — Matrix runner committed; dr-qemu.sh retired; evidence archived

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-30, P-rollback-33, H6, VML-BL-07, VML-BL-08

**Problem.** The runner scripts and evidence are archived only in controller state outside git; the runner is not committed and evidence is not durably archived. `poc/dr-qemu.sh` also copies vm-lab's argv. **Wanted.** The matrix runner (manifest, admission, fresh overlay per scenario, SHA256SUMS) is committed, `dr-qemu.sh` is deleted, and evidence is archived durably.

## DR-96 — ZFS snapshot checkpoints with clone/promote rollback: backends built (L3), guest behaviour unproven

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/ZFS-POC-PLAN.md, P-rollback-42, P-rollback-44, M7

**Problem (original).** The ZFS storage and ZBM boot backends described in ZFS-POC-PLAN were unbuilt; wanted in P-rollback-42 on the core: a checkpoint is `zfs snapshot <live>@<ID>`, a boot environment is created by clone and promote on rollback, and the dataset name equals the state ID.

**Status 2026-12-05 (L3 merged, `f4562cc8d`).** The build half is DONE: `storage/zfs.py` (`ZfsStorage`) and `boot/zbm.py` (`ZbmBoot`) are in the shared core behind the UNCHANGED `Storage`/`Boot` protocols, with `tests/test_zfs.py`, `tests/test_zbm.py` and a fake boundary in `tests/_zfs_support.py`. What is NOT proven is the runtime on a real ZFS guest — the backends have never executed against a real pool. **Wanted (this is ladder P-44).** Build the ZFS image, then on its installed disk demonstrate: snapshot-before-apt, clone/promote rollback booting the pre-change checkpoint, booting with NO swap device or file created, and the state persisting across a reboot. That is the whole of the remaining acceptance.

## DR-97 — Release matrix on an ISO-built disk

**State:** closed (verified on an ISO-built disk 2026-12-10 — see §Resolution) · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-40, L5

**Problem.** The current-source matrix ran on the NoCloud builder disk and the M2 ISO evidence is older. **Wanted.** "Matrix on an ISO-built disk" is the release criterion.

### Resolution, verified on an ISO-built disk 2026-12-10 (vbpub-rollback)

The release matrix ran against a disk installed by the **combined ISO** built from `f6c231b32` (GRUB target; `target-filesystem=combined`, chosen `btrfs` by the seed → subvol `@os-000001-20261210-054920Z-install`), driven by `poc/dr-serial.py` on the guest host with the PoC `root`/`root` login: `boot-check` (9), `s2-s3` (21), and `backports` (17) — **47 PASS, 0 FAIL**. It covers state subvolume booted from `/proc/cmdline`, apt pre-change snapshot + metadata capture, exactly-one-snapshot hook, boot-once to an earlier state, `/home` and service-data survival, `/etc` rollback, one-shot auto-return to default, `set-default`, and a trixie-backports kernel upgrade (`6.12.117`→`7.3.4+deb13-amd64`, both kernels bootable with module-matching, ESP untouched by the upgrade, no grub-install side effect). The systemd-boot-only scenarios (`sdboot-esp`, `sdboot-oneshot-consumed`, recovery) are N/A for a GRUB-target image and are covered by the dated M2 systemd-boot reports. Record: `.controller-state/rollback/reports/TIER15-dr97-20261210.md`.

## DR-98 — kernel-install plugin instead of dpkg-divert

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-41

**Problem.** The `dpkg-divert` of `zz-systemd-boot` and the masking of `90-loaderentry` are fragile across systemd updates. **Wanted.** A kernel-install plugin, the supported extension point.

## DR-99 — The seed `user-data` embeds an unlinted disk-wiping script

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-25, L3, scripts/debian-rollback/poc/seed/user-data

**Problem.** `poc/seed/user-data` embeds `dr-build.sh`, which picks the disk by size and runs `install-btrfs.sh --yes`, and nothing lints it (found in the P-rollback-04 review). **Wanted.** Extract the script to a file, or lint the embedded text, in the offline lane.

## DR-100 — The APT hook wrapper must drain fd 3 and warn on a missing runtime

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-22, P-rollback-25, DESIGN-CORE-SPLIT D18, scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md

**Problem.** The wrapper's early exits (`DR_STATE=none`, missing runtime) leave fd 3 unread, which can break apt with a plan larger than 64 KiB, and a missing or unmounted `/usr/local` skips the snapshot silently (found in the P-rollback-10 review). **Wanted.** Every early exit drains fd 3, the DESIGN-CORE-SPLIT D18 proof uses a plan above 64 KiB, and a missing runtime warns on stderr.

## DR-101 — Installer cases that follow the wrapper

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-22, P-rollback-25, scripts/debian-rollback/poc/test-install-btrfs-bootloader.sh, scripts/debian-rollback/docs/DESIGN-CORE-SPLIT.md

**Problem.** The cases `apt-preinstall-hook`, `apt-plan-version` and `apt-plan-fd` in `test-install-btrfs-bootloader.sh` assert the old hook text (found in the P-rollback-10 review). **Wanted.** Adapt them to the wrapper and the `files/` payload in the same packages, and list them in DESIGN-CORE-SPLIT D29/D31.

## DR-103 — ZFS naming for duplicate checkpoint names, and related leaks

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-42, DESIGN-GUIDE D28, scripts/debian-rollback/docs/ZFS-POC-PLAN.md

**Problem.** Objects that repeat a checkpoint name without a clone or holder relation can pass as managed, and the received `<dup>@<bare>` snapshot of an ENTER duplicate collides with the checkpoint (found in the P-rollback-12 review). **Wanted.**
- Report such objects under a name that fails `parse()`, `running()` included.
- Verify whether the `org.dr-state:parent` source is local or received under `send -p`.
- Fix the `X@X` origin-snapshot leak after the dependent boot environment is deleted.
- Make S3 and U4 list non-OS boot environments the same way.
- Read the command line from the holder's current value.

## DR-104 — ZFS install hardening leftovers

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-43, scripts/debian-rollback/docs/ZFS-POC-PLAN.md

**Problem.** Small ZFS install items are unfiled (found in the P-rollback-12 review). **Wanted.**
- Keep the `zpool.cache` copy and the `umask=0077` option on the ESP fstab line.
- Move the `iso/zfs-config-hook` heredoc unit into files.
- `fetch-zbm-efi.sh` pins no mutable URL and records the key SHA-256.

## DR-105 — Stale lease status and unhomed operating rules

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/WORK-PACKAGES.md, scripts/debian-rollback/README.md

**Problem.** `WORK-PACKAGES.md` line 31 and the OP6 row carry a stale test-host lease status, and the old operating rules (cowtree for shared ISO and VM paths, tests only through registered lanes) have no home in the README (found in the P-rollback-02 review). **Wanted.** Correct both lines and add the rules to the README.

## DR-106 — E2: filesystem comparison on a real host

**State:** parked · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/EXPERIMENTS.md

**Problem.** The filesystem comparison (E2) needs a real host, and every reinstall wipes that host's other installs and journals. **Wanted.** Revive it when the core is built on btrfs and ZFS and the operator offers a host for one reinstall per variant.

## DR-107 — Phase 2: automatic fallback after a failed boot

**State:** parked · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/DESIGN-GUIDE.md

**Problem.** A state that fails its health check is not the default at the next boot only if phase 2 builds the probation and fallback; today a real host needs a watchdog. **Wanted.** Revive it after DR-93 (boot-counting rule) is implemented and the operator answers design question Q7 (what counts as "booted well").

## DR-108 — Secure Boot on systemd-boot

**State:** closed — superseded (2026-12-14) · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/DESIGN-GUIDE.md, DR-186

**Problem (as filed).** The GRUB target is non-Secure-Boot and systemd-boot is the Secure Boot path (DESIGN-GUIDE D27), but no signed boot chain is built or tested. **Wanted.** Revive it when a desktop target needs Secure Boot (DESIGN-GUIDE D10).

**Superseded 2026-12-14 — do not revive.** The premise above was backwards. D27 has been rewritten: **GRUB
is the Secure Boot path**. `install-btrfs.sh --secure-boot` installs Debian's signed shim + signed GRUB chain
(`poc/install-btrfs.sh:386-391`) and refuses `--secure-boot --bootloader systemd-boot` by name
(`:212-219`), and all three ISO builders refuse that pair identically. So "GRUB is non-SB" and
"systemd-boot is the SB path" are both false as of the signed-chain work, and this item's premise no
longer exists. A signed systemd-boot chain would be a *new* product decision, not the revival of this
one. The proof DR-186 owns is what establishes the GRUB chain; nothing here depends on systemd-boot.

## DR-109 — Low-memory install and swap experiment (DESIGN-GUIDE D25)

**State:** parked · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/DESIGN-GUIDE.md

**Problem.** DESIGN-GUIDE D25 asks for installed-system boot and recovery at 2048 MiB, then a 1-2 GiB usefulness experiment (no swap, ZRAM, Zswap on a swap partition outside the ZFS pool). **Wanted.** Revive it when the ZFS guest acceptance has reported and the operator wants the memory floor measured.

## DR-110 — Restore-image ISO and licence audit

**State:** parked · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/ZFS-POC-PLAN.md

**Problem.** A prebuilt restore-image ISO (ZFS-POC-PLAN) is unbuilt, and shipping one needs a licence audit of its contents. **Wanted.** Revive it when the ZFS install path works end to end and the operator wants a distributable image.

## DR-111 — ZFS with restricted GRUB as a comparison

**State:** parked · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/ZFS-POC-PLAN.md

**Problem.** DESIGN-GUIDE D23 keeps ZFS with a restricted GRUB as a later comparison only. **Wanted.** Revive it only if the ZFSBootMenu guest report leaves a specific question that the comparison answers.

## DR-113 — Python core is tested on 3.14, not the 3.13 minimum

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-20a, DESIGN-CORE-SPLIT.md U1

**Problem.** The `offline` lane runs the unit suite under CPython 3.14.7 (`/opt/tester-venv/bin/python`). The launcher's minimum is 3.13, the Debian 13 `python3`, and no lane runs on it. **Wanted.** A 3.13 run of the unit suite in a lane (for example `/usr/bin/python3` in a Debian 13 image), or the guest acceptance in P-rollback-40 recorded as the 3.13 evidence.

## DR-115 — Small core hardening gaps against bash

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-22, scripts/debian-rollback/files/usr/local/lib/dr-state/dr_state/{lock,metadata}.py

**Problem.** From the P-20a reviews:
- the lock file is opened without `O_NOFOLLOW`;
- a created control or metadata directory gets `0o700` minus the umask, an existing one keeps its mode (bash runs `chmod 700` every time), and a missing `/.top` exits 70 where bash `mkdir -p` would create it;
- a valid sidecar whose `sequence` is 0 or absent contributes nothing to the counter floor, while a corrupt one contributes the sequence in its name.
**Wanted.** `O_NOFOLLOW` on the lock, an explicit `chmod 0o700` after creation, and `max(name sequence, sidecar sequence)` for the floor, each with a unit test.

## DR-117 — btrfs unmanaged-object scans disagree

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** scripts/debian-rollback/files/usr/local/lib/dr-state/dr_state/storage/btrfs.py

**Problem.** `delete`'s dependents scan skips unmanaged `@os-*` objects, while `list()` reports `@os-*` entries that are not directories. This was found in the P-20b fix round 1.
**Wanted.** Scan every unmanaged `@os-*` object that can be a btrfs parent for delete safety, and classify non-directory `@os-*` entries consistently with the storage protocol.

## DR-118 — Initialize identifies a missing counter by message text

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/files/usr/local/lib/dr-state/dr_state/core.py

**Problem.** `cmd_initialize` distinguishes a missing counter by comparing `CounterRead.issue` with the exact formatted message. This was found in the P-20b fix round 1.
**Wanted.** Carry a structured missing/absent state from the metadata reader instead of matching human-readable text.

## DR-119 — Initialize pins the live state before D22

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-22

**Problem.** `initialize-state` writes `pinned=True` before D22's `pin`/`unpin` and retention semantics land. This was found in the P-20b fix round 1.
**Wanted.** Check the default pin policy against D22 when metadata `kind` and `pinned` semantics are completed, and change the initialization value if the policy differs.

## DR-121 — Post-Invoke gen-menu under DR_STATE=none

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-22, DESIGN-CORE-SPLIT.md D18

**Problem.** The D18 apt wrapper guards only Pre-Install. Under `DR_STATE=none`, the Post-Invoke `gen-menu` still runs and selects from the command-line running state or candidates. P-20b restored command-line precedence to avoid publishing the oldest state, but the escape's intended Post-Invoke semantics remain undecided.
**Wanted.** Decide whether Post-Invoke `gen-menu` honours `DR_STATE=none`, then implement and test the chosen wrapper/configuration behavior.

## DR-122 — Replace the temporary --json refusal in P-24

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-24, DESIGN-CORE-SPLIT.md D25

**Problem.** P-20b temporarily refuses a global or verb-option `--json` with `Unsupported` (exit 4) while preserving `--json` as a value after `--note`, `--reason` or `--apt-actions`.
**Wanted.** In P-24, replace the refusal with per-verb support, including `show STATE --json` and `check --json`, using the D25 schemas.

## DR-124 — Acceptance scenarios need a verify-only fresh-disk path

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-25, P-rollback-40, poc/dr-serial.py

**Problem.** Under `DR_ACCEPTANCE=1`, the hot-patch helpers refuse as designed, but s2-s3, recovery-kernel, recovery-library, recovery-dependency, s7, s8, window-negative and s9b still call one of them and therefore cannot run on a freshly built disk.
**Wanted.** Give those eight scenarios a verify-only path, such as `verify_current_dr_state`, before the controller's leased acceptance run.

## DR-125 — Payload modes come from the checkout

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-21, P-rollback-25, DESIGN-CORE-SPLIT.md D27, files/

**Problem.** Seed `-rock`, ISO `-map` and installer tar packing preserve source modes. A builder with umask 002 can produce root-owned files and directories with mode 0664 or 0775 in both the runtime tree and the three hooks. The hook mode tests expect 0644 and 0755; the runtime had the same source-mode behavior before P-25.
**Wanted.** Normalize or prove mode pins for the complete payload at the seed, ISO and installer boundaries, including runtime files and directories and all three hooks, while preserving root ownership and existing target directory metadata.

## DR-126 — Tight ESP refresh refusal happens after shrink work

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-22, P-rollback-40, DESIGN-CORE-SPLIT.md D19

**Problem.** On a tight ESP, an initrd refresh can pass selection-time fit using every owned pair of a kept state as credit, including the pair its entry is about to stop using. Phase 1 cannot remove that pair while the remaining entry still references it, so the menu shrinks and the later copy check refuses, leaving the stale initrd after filesystem mutations. This can happen on every `update-initramfs -u`, not only when the kernel version changes.
**Wanted.** Decide whether the superseded pair of a kept state counts as capacity credit and move the capacity refusal before any shrink mutation. P-40's ESP-exhaustion scenario should cover an initrd refresh as well as a kernel upgrade.

## DR-127 — Foreign selectors refuse strict delete and prune

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-24, DESIGN-CORE-SPLIT.md §3.3

**Problem.** A real foreign default such as `windows.conf` is rejected by strict selector parsing, so `delete` and `prune` exit 3 instead of treating it as an entry that contains no owned state.
**Wanted.** Decide and test foreign-selector behavior in P-24; preserve refusals for malformed selectors that could identify an owned entry unsafely.

## DR-128 — bootctl ignores `--sysroot` for firmware variables

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-24, DESIGN-CORE-SPLIT.md §3.3

**Problem.** `bootctl set-default` and `set-oneshot` ignore `--sysroot` and can mutate the host firmware variables while a command is pointed at a mounted target. The sysroot-boundary classification added for DR-133 (`mounts.py` `boundary_for`) now makes a `--sysroot` context reach these calls with a boundary that mounts nothing, so the reachability is broader than it was when the item was filed.
**Wanted.** Refuse firmware-variable mutations for a non-host sysroot or use an interface that demonstrably targets the requested firmware state; add a regression test.

## DR-129 — sdboot.py exceeds its design size target

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-23, P-rollback-24, DESIGN-CORE-SPLIT.md D23

**Problem.** `sdboot.py` is about 1,125 lines against the design target of about 750, which increases review and maintenance cost for the backend.
**Wanted.** Reassess the target during P-23/P-24 and split cohesive filesystem, publication and selector responsibilities where that reduces complexity without moving the boot contract across unclear boundaries.

## DR-130 — Serial runtime refresh removes the old tree before replacement

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-25, poc/dr-serial.py

**Problem.** `install_current_dr_state` removes `/usr/local/lib/dr-state` before extracting the replacement archive, and `_update_dr_state` removes it before copying from the seed. A failed extract or copy leaves the dev guest without the runtime.
**Wanted.** Stage each replacement in a temporary sibling tree, verify its digest, then atomically replace the current tree.

## DR-131 — Installer extract follows an intermediate destination symlink

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-21, poc/install-btrfs.sh

**Problem.** On a target with an intermediate symlink, the installer treats the link as an existing directory, omits it from the archive, and tar writes descendants through it. An absolute link resolves against the Live system root; a relative link escapes only when it points outward. A fresh debootstrap target has no such links, and the prior `cp -a` path behaved the same way, so this is not a regression.
**Wanted.** Refuse an intermediate symlink or resolve every destination beneath the target root without following links; add an offline regression fixture.

## DR-132 — Future runtime hook must join the hot-patch manifest

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-22, DESIGN-CORE-SPLIT.md D27, poc/dr-serial.py

**Problem.** P-22 plans `usr/local/sbin/dr-state-apt-hook`, but the current archive allow-list and guest digest path list do not include it. The archive refuses it by name, while the whole-`files/` manifest includes it and the guest digest does not. As soon as the file exists, `verify_current_dr_state` and `_update_dr_state` report a digest mismatch even with the archive refusal still in place.
**Wanted.** When adding the hook, extend the accepted archive paths and guest digest list together, then keep the offline equivalence test proving both sides hash the same file set.

## DR-139 — A mount-table refusal reaches no reader: the menu silently goes stale

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-24, files/usr/local/lib/dr-state/dr_state/mounts.py, files/etc/kernel/postinst.d/zz-dr-state, docs/DESIGN-CORE-SPLIT.md §3.3

**Problem.** `ensure_esp` refuses when the ESP path carries no mount of its own (`st_dev` identity), which is correct on the installed system's separate vfat partition. But the refusal is only loud in the unit's own output: the apt post-invoke hook ends with `|| true` and `zz-dr-state` swallows the message, so if `/boot/efi` ever stops being a separate mount (a subdirectory, a bind mount, or an automount that the check triggers later than expected) every `gen-menu` stops publishing and nothing an operator reads says so. The failure surfaces as a stale boot menu after a kernel upgrade, which is a boot failure on the next reboot, not as a refusal at the time.
**Wanted.** Make the condition visible where an operator or a test can see it: an automount-aware check, a `check`-level violation that names the unmounted ESP, and a dry-run case in which the boot-menu publication is refused and reported rather than silently dropped.

## DR-140 — `detect_storage` asks a mount-table question that is blind inside the chroot

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-24, files/usr/local/lib/dr-state/dr_state/core.py, DESIGN-CORE-SPLIT.md §3.3

**Problem.** `mounts.py` argues that a mount-table question is unusable inside the installer's `chroot`, and then `make_context` calls `detect_storage`, which runs `findmnt --target /`. Inside the chroot that lists the live system's paths, so it may answer overlay, squashfs, tmpfs or the live root and raise `StorageError("unsupported storage backend")`, exit 1. The 2026-11-29 run answered `btrfs` because of the live rootfs's own mount, which is luck rather than a guarantee. The `--sysroot`/real-root split already names the right derivation. This is a pre-existing path, not a regression of DR-133.
**Wanted.** Read the target backend from `/.top`'s own view (`os.statvfs(paths.top)` filesystem magic after `_ensure_top`, or the fstab line for `/.top`), and keep `findmnt` only for the assembled `--sysroot` case.

## DR-141 — `target_has` invents the target `PATH` instead of reading it

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-21, poc/install-btrfs.sh

**Problem.** `target_has` probes a hardcoded six-name directory list (`usr/local/sbin usr/local/bin usr/sbin usr/bin sbin bin`) for a target program. It is correct for trixie today and will silently stop covering the target the day Debian moves a bin directory further into the `usr` merge; it also accepts an executable in a user overlay such as `usr/local/bin/bootctl` as proof that the package installed `bootctl`.
**Wanted.** Ask the package manager instead of a directory guess (`chroot "$T" dpkg-query -W -f='${db:Status-Abbrev}' "$package"` after `debootstrap`), or derive the directory list from the target's own `DEFAULT_PATH` once in the installer; never treat a user overlay as package evidence.

## DR-142 — Review nits N2-N5: ESP predicate twins, message ownership, show field name

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-24, files/usr/local/lib/dr-state/dr_state/boot/grub.py, files/usr/local/lib/dr-state/dr_state/boot/sdboot.py, files/usr/local/lib/dr-state/dr_state/core.py, poc/install-btrfs.sh

**Problem.** Four small asymmetries from the M1b review. N2: `install-grub` succeeds with `/.top` unmounted while the next `gen-menu` refuses, and nothing says so. N3: `boot/grub.py` and `boot/sdboot.py` still decide "ESP usable" by `is_dir()`, a second and weaker predicate of the fact that `Mounts.ensure_esp` now decides strictly, so a later caller that skips `_publish` gets the loose behaviour back. N4: a failed success-path verification prints two lines (`die` plus `cleanup`), which reads like a second unrelated failure. N5: `show`'s `running-kernel-at-snapshot:` field carries the state's kernel, not the running one (`core.py:1202`), so the field name contradicts its value.
**Wanted.** N2: state the asymmetry or make the two verbs use the same preconditions. N3: have those publication paths call `Mounts.ensure_esp`. N4: decide which layer owns the message (the reviewed suggestion is `die` only, leaving `cleanup` silent for that status). N5: rename the field or add a `kernel:` line, so the log names what it holds.

## DR-143 — The offline lane is one `set -e` chain, so the first red step hides the rest

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-30, run-gate.toml, scripts/debian-rollback/poc/test-dr-serial.py, scripts/debian-rollback/tests

**Problem.** The `offline` lane's `argv` is a single `bash -c` chain under `set -euo pipefail`: shellcheck, the `bash -n` pass, `git diff --check`, the shell suites, the unittest discovery and the serial suite run in order and the first failure ends the lane. The Python suites therefore went unrun for two heads while the lane stood green on an earlier step, and every "READY TO GATE" claim rests on one step that a later step cannot report past.
**Wanted.** Split the lane into separate reported steps (several lanes, or a driver that runs each step, records its status and exits non-zero at the end), so one red step does not hide the next.

## DR-144 — `RESEARCH-2026-11.md` cites a `CHANGES.md` this project does not have

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** docs/RESEARCH-2026-11.md, docs/BACKLOG-FORMAT.md

**Problem.** `docs/RESEARCH-2026-11.md:27` supports its statement about btrfs subvolumes and ZFS with `README.md`, `CHANGES.md:58`, `TODO.md:11`, but this project ships no `CHANGES.md`; the backlog format puts the change record in git history. The citation has been dangling since the research note was written and was inherited unchanged by later edits.
**Wanted.** Replace the `CHANGES.md` citation with the document or commit that actually carries the statement, and check the sibling research notes for further citations of the same kind.

## DR-145 — Acceptance mode refuses s2-s3 because it hot-patches an already matching guest

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-31c, poc/dr-serial.py, docs/DESIGN-CORE-SPLIT.md D27

**Problem.** `install_current_dr_state` and `_update_dr_state` call `_hot_patch_refused`, so with `DR_ACCEPTANCE=1` every scenario that reaches them refuses — including s2-s3, which then cannot run at all in acceptance mode even when the guest's installed payload digest already equals the `files/` tree under test. The refusal is correct only when something would actually be replaced.
**Wanted.** Compare the guest's installed payload digest with the local manifest first and skip the upload when they are equal; refuse only a real replacement, so an acceptance run of s2-s3 is possible on a guest whose runtime already matches (P-31c).

## DR-146 — The generated root password marker lands in every serial log

**State:** closed · **Severity:** high · **Owner:** rollback · **Links:** P-rollback-31b, P-rollback-40, P-rollback-cred, iso/dr-autoinstall, poc/install-btrfs.sh, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** When the install config sets neither `ROOT_PASSWORD` nor `ROOT_PASSWORD_HASH`, `dr-autoinstall` generates a 16-character root password and prints it as `DR-AUTOINSTALL-ROOT-PASSWORD-GENERATED <plaintext>`. Everything it prints is also teed into `/var/log/dr-autoinstall.log`, and the console copy is captured in every VM's `serial.log` and in the base-build evidence. So a generated root password is written in clear text to a file that survives on the installed target and to console logs that are copied around as build evidence.
**Wanted.** Mark the password instead of printing it: the marker names that a password was generated (or that one was baked/random, per the credential decision), and the plaintext reaches only the operator's own channel, not the log. Until that lands, a recorded serial log from an install that generated a password is a credential and must not be stored with a base (the host-key pins parsed by `iso/dr-parse-hostkeys` are the only lines meant to be kept).
**Closed by P-rollback-cred.** The install-time generator and its marker are gone: `dr-autoinstall` no longer generates a password at all and prints the source-only marker `DR-AUTOINSTALL-ROOT-PASSWORD source=config|fixed|first-boot` (`iso/dr-autoinstall`). The password is now a build-time choice — `build-iso.sh --root-password first-boot|fixed`, whose `fixed` plaintext exists only in `<OUT>.credentials.md` (`0600`, atomic) — or comes from the install config, and the `first-boot` mode's password is generated on the target by `/usr/local/sbin/dr-firstboot-password` and shown only in `/run/issue.d/50-dr-root-password.issue` above the console login prompt, never in a log. The raw install log is therefore no longer a credential; `iso/test-dr-autoinstall-guard.sh` fails if the old marker comes back, and `docs/INSTALLATION-ARCHITECTURE.md` states the current rule.

## DR-147 — DR-80's cloud image regenerates the recorded host-key pins

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** DR-80, P-rollback-31b, iso/dr-parse-hostkeys, docs/DESIGN-GUIDE.md §3

**Problem.** A base image's SSH host keys are recorded beside it as the pins an operator or driver trusts without first contact: `install-btrfs.sh` prints them as `DR-AUTOINSTALL-HOSTKEY` lines and `iso/dr-parse-hostkeys` turns those into `<type> <base64>` pins. DR-80 (the cloud-image form of the product) has cloud-init regenerate machine ID and SSH host keys on first boot, and DESIGN-GUIDE §3 ("Identity survives") requires host keys to survive. Any base built that way has a different host key from the one recorded, so every pin beside it is stale and a first boot silently replaces the keys an operator was told to trust.
**Wanted.** Decide the identity contract for an image-based base: either the first boot keeps the keys that were recorded beside the image (the pin then stays true), or the recorded pins are explicitly per-boot and are re-observed after each boot before anything trusts them. The marker lines and the parser stay as they are; what must change is the sentence that tells an operator which keys a base has.

## DR-148 — The API-key build option has no consumer yet

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-cred, iso/build-iso.sh, docs/DESIGN-GUIDE.md D38

**Problem.** P-rollback-cred made the ISO build choose what ships for root access (`--root-ssh-keys`, `--root-password first-boot|fixed`, and the `<OUT>.credentials.md` document), but deliberately added **no** API-key build option: nothing in the product consumes an API key today, so an option would be a guess about a future consumer's shape (per-key scope, where it is read, what it authenticates).
**Wanted.** Add the build option when a consumer exists, and design it against that consumer: its scope, where the image reads it, and how it is kept out of the ISO, the logs and the credentials document in the same way the root password is. Until then a build may carry no API key at all; the credentials document already says what a bake can and cannot set. **When the option lands, the API key must also add its reason to the one secret decision in `iso/build-iso.sh`** (`ISO_SECRET_REASONS`, next to `root password hash` and `embedded install config`): an image that carries an API key is a credential, and the file mode and the document's claim derive from that single place (DR-156).

## DR-149 — The key rule accepts truncated or type-mismatched keys

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-cred-fix1, iso/build-iso.sh, iso/dr-plan, poc/install-btrfs.sh, poc/build-seed.sh, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** All four validators (`iso/build-iso.sh`, `iso/dr-plan`, `poc/install-btrfs.sh`, `poc/build-seed.sh`) check one public key line with a regular expression over the base64 field only: `ssh-ed25519 AAAA`, a half-pasted RSA line or a `ssh-ed25519` line followed by an RSA base64 blob all pass. sshd then ignores the line, and on a `fixed` or `first-boot` image built without a bake the operator learns that SSH does not work only after the install. The rule's own comment claims it proves "one public key"; the shape of the base64 field is never checked against the type it is declared with.
**Wanted.** Validate the type the way an OpenSSH client does — decode the base64 blob and compare its embedded type string with the declared one (or run `ssh-keygen -l -f` per line at build time, which needs `ssh-keygen` in the tester image), and keep the refusal by line number that never echoes the line. Record the extra refused shapes (a truncated key, a type mismatch) as tests in each validator's test file, and state in the architecture page that a key is now checked by its own type, not only by its charset.

## DR-150 — `sshd_include_state` is case-sensitive and ignores `Match`

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-cred-fix1, poc/install-btrfs.sh, iso/test-install-btrfs-ssh.sh

**Problem.** `sshd_include_state` (`poc/install-btrfs.sh`, "ssh and hostkey helpers") compares the keywords `Include`, `PasswordAuthentication` and `KbdInteractiveAuthentication` case-sensitively, although sshd's own keywords are case-insensitive, and it treats a `Match` line as an ordinary line. So a target config holding `passwordauthentication yes` above the `Include`, or an `Include` placed after a `Match` line (where it only applies inside that block), can answer `ok` while the `00-dr-no-password.conf` drop-in is not in effect. Unreachable on a fresh Debian `sshd_config`; it is a false-pass path in the install's own verification.
**Wanted.** Lower-case the keyword before comparing, and treat an active `Match` line as "the drop-in is not globally effective" (a distinct answer, refused by name like `missing-include`), with a test per case in `poc/test-install-btrfs-ssh.sh`.

## DR-151 — The secrecy tests do not record `openssl` arguments and read only `/dr` of the ISO

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-cred-fix1, iso/test-build-iso.sh, iso/build-iso.sh

**Problem.** `iso/test-build-iso.sh`'s `fixed-mode` case greps the build's output and the whole `$WORK` directory for the plaintext, and extracts `/dr` from the ISO for the same check. Two gaps follow: `openssl passwd -6 "$PW"` — the plaintext as an argument, visible in a process list — would pass, because no `openssl` stub records its argv; and the ISO check reads only `/dr`, so a member staged elsewhere (`/live/...`, a scratch copy mapped into the ISO) would not be searched. The mode's comment claims the plaintext exists on the document "and nowhere else".
**Wanted.** Put an `openssl` stub on `PATH` for the fixed-mode build that records each invocation's argv and refuses (or records) a plaintext argument, and search the whole ISO tree (or a staged manifest of every mapped member) for the plaintext, not only `/dr`.

## DR-152 — Nothing says how many root keys were baked in

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** P-rollback-cred-fix1, iso/dr-autoinstall, iso/build-iso.sh, poc/install-btrfs.sh

**Problem.** `dr-autoinstall`'s `baked_key_lines` returns an empty line set for a missing or unreadable `/dr/root-authorized-keys`, which is the same answer as "this image was built with no key". The installer's own message ("no root SSH key was given") cannot tell them apart either, so an image that was meant to carry a key and lost it installs silently keyless — on a `first-boot` image that is a console-only host, and the operator learns it from the credentials document, which was written at build time, not from the install.
**Wanted.** A console marker naming the count of baked keys the runner could read (`DR-AUTOINSTALL-ROOT-KEYS baked=N`), and a sentence when a key file exists but yields nothing usable, so an install whose key set vanished is visible on the same console as the rest of the install.

## DR-153 — A failing first-boot generator shows nothing on the console

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-cred-fix1, poc/install-btrfs.sh, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** When `/usr/local/sbin/dr-firstboot-password` fails (no `chpasswd`, an unwritable `/run`, genrandom trouble), it removes the issue file, keeps the flag and exits non-zero, so the next boot retries — but the console then shows only a failed systemd unit, and the login prompt shows no password and no explanation. With the flag kept, a repeated failure repeats that silent state on every boot, and nothing on the console tells an operator standing at the machine what is wrong.
**Wanted.** On failure write a second, separate issue file (for example `/run/issue.d/50-dr-root-password-failed.issue`) naming the failed step in one line and *not* the password, remove it on the next success, and document it; the automated check then reads the failed unit's journal rather than the console.

## DR-154 — The cloud-init step must keep `ssh_deletekeys: false` and settle `ssh_pwauth`, `disable_root` and its default user

**State:** closed · **Severity:** high · **Owner:** rollback · **Links:** DR-147, P-rollback-cred-fix1, P-rollback-cred-step3, poc/seed/user-data, docs/DESIGN-GUIDE.md §3

**Problem.** The cloud-init payload for the next step of this programme has four defaults that contradict what the installer just did. `ssh_deletekeys` defaults to `true`, so the first boot regenerates the host keys and every `DR-AUTOINSTALL-HOSTKEY` pin recorded beside the image (DR-147) becomes stale. `ssh_pwauth` and `disable_root` decide password login and root's SSH access, and cloud-init writes its own `sshd` drop-in, which the installer's `00-dr-no-password.conf` shadows only because it sorts first — a drop-in or `Match` added later wins (DR-150). And cloud-init's default user needs a login shell that the `profile.d` hook must not end for it. None of this is decided or tested yet, and it is the identity contract of the product.
**Wanted.** Set `ssh_deletekeys: false` explicitly, settle `ssh_pwauth: false`, `disable_root: true` and the default user's password/login shape, and add a test that the generated cloud-init config carries exactly those values (a value left at cloud-init's default is the defect this item exists to prevent). **A later step that sets the root password must remove the first-boot flag** (`/etc/dr-firstboot-password.pending`): while it exists (review r4) every boot of a `first-boot` image overwrites the password it finds, so a password this step set by `chpasswd` or `passwd` would be gone after the next boot.

**Closed by L2 (always-install-cloud-init).** The installed system now carries cloud-init and the four values are written instead of inherited: `poc/install-btrfs.sh` bakes `/etc/cloud/cloud.cfg.d/99-dr.cfg` with `ssh_deletekeys: false`, `ssh_pwauth: false`, `disable_root: true` and a named (`debian`), password-locked, `/bin/bash` default user, narrows the datasources to `[ NoCloud, None ]` so a seedless boot is inert, turns `growpart`/`resize_rootfs` off (the root's size is this installer's and later `debian-install-v2`'s decision) and sets `manual_cache_clean: true` so a local stick is re-read after v2's `cloud-init clean`. `poc/test-install-btrfs-cloud-init.sh` pins every one of those values, so returning any of them to cloud-init's default fails the lane. The first-boot password stays the generator's alone: the cloud-init config sets no password and `dr-cloud-init-seed-report` never touches the flag. The forward requirement below still stands and is not discharged by this item: a later step that itself sets a root password must remove the first-boot flag.

## DR-155 — vm-lab serial captures should redact the first-boot password block

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** P-rollback-cred-fix1, vm-lab, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** The installed kernel command line carries `console=ttyS0,115200`, so the first-boot issue block (`/run/issue.d/50-dr-root-password.issue`) is printed by `serial-getty@ttyS0` on every prompt until the first root login, and a VM's `serial.log` keeps it. vm-lab captures are copied around as evidence, so a capture of a `first-boot` install currently holds a working root password in clear text; the product documents this (review m7 in P-rollback-cred-fix1) but nothing enforces it.
**Wanted.** In vm-lab, redact the two-line password block from every stored serial log (a marker in its place, with the raw log kept only where the host already treats it as a credential), and state in the project's own docs that a serial capture of a first-boot install is credential-shaped.

## DR-157 — Install markers print before the suite refusal

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** DR-146, iso/dr-autoinstall, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** In the same VM run a config naming an unsupported suite printed `DR-AUTOINSTALL-INSTALL` and `DR-AUTOINSTALL-TARGET-CONFIRMED` and only then `DR-AUTOINSTALL-REFUSED`; the disk is untouched. The suite rule lives in `installer_args` (`first_boot_suite_check`, `iso/dr-autoinstall` ~:97), which runs after those two markers (the `marker` calls at ~:288 and ~:305, the call at ~:308), so a driver that waits for `INSTALL` has already been told an install started for a config that cannot install anything. The rule is reached only when the password source is `first-boot` (`first_boot_suite_check`, ~:97-100, called from `installer_args` ~:112 with `password_source` ~:76-81): a config that sets `ROOT_PASSWORD` or `ROOT_PASSWORD_HASH` makes the source `config` and is allowed on any suite. And it refuses late: after the apt installer-tool install (~:291) and, when the decision is `confirm`, after the typed `ERASE <disk>` confirmation (~:279-282).
**Wanted.** Every refusal that depends only on the configuration — today the suite rule, which a config can reach only through the first-boot password source — happens before the `DR-AUTOINSTALL-INSTALL` and `DR-AUTOINSTALL-TARGET-CONFIRMED` markers, and a test pins the order of the markers of a refused config.

## DR-158 — The host-key parser can pin a damaged key

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** DR-149, P-rollback-cred-fix1, iso/dr-parse-hostkeys, iso/test-dr-parse-hostkeys.sh, docs/INSTALLATION-ARCHITECTURE.md

**Problem.** `iso/dr-parse-hostkeys` decides what a host-key line is by one regular expression over the console line, and three defects follow from that. (1) A line cut *inside* the base64 still matches the line rule, and when it is the only line of its type — the normal case on a real log — the truncated blob is printed as that type's pin, which matches no key on the target. A cut *before* the key field is refused; a cut inside it is not. (2) The file is read into a variable (`INPUT=$(cat ...)`, ~:33 and ~:36), and that drops NUL bytes, so a line with a NUL inside the key is read as a different key and pinned: the "from its first to its last character" rule is applied after those bytes were removed. (3) The script sets no `LC_ALL=C`, so the bracket ranges of the key class (`[A-Za-z0-9+/]`) may follow the caller's locale collation instead of ASCII.
**Wanted.** Check the key blob's own type header and length (the base64 carries its type, as an OpenSSH client does), refuse input that contains a NUL byte, and set `LC_ALL=C` in the script; each of the three with a case in `iso/test-dr-parse-hostkeys.sh`. The second and third defects are read from the code and not yet reproduced; the first is DR-149's shape applied to this parser instead of the four input validators, and DR-149 covers only the validators.

## DR-159 — The NoCloud serial log may carry host-key lines the parser refuses

**State:** builder fix in place at DR-159 series HEAD; runtime prefixed-console observation still open (no serial log) · **Severity:** medium · **Owner:** rollback · **Links:** DR-147, P-rollback-cred-fix1, poc/seed/user-data, iso/dr-parse-hostkeys, iso/DR159-MEASUREMENT.md, docs/INSTALLATION-ARCHITECTURE.md

**Measured (2026-12-22).** No real serial log containing host-key markers was found in the worktree, so there is **no runtime count** (not a count of zero). The tree-wide matches for `cloud-init\[.*DR-AUTOINSTALL-HOSTKEY` are prose in this entry and `iso/DR159-MEASUREMENT.md`, not observed output. SOURCE INSPECTION INDICATES that the pre-fix builder did produce the `[ <seconds>] cloud-init[<pid>]: DR-AUTOINSTALL-HOSTKEY ...` console copy: its `tee` echoed to cloud-init's redirected stdout, and cloud-init's own output `tee` inherited the `cloud-init-main.service.tmpl` process's `StandardOutput=journal+console`. The filed guess named the wrong stage service (`cloud-final`) but described the right effect. The prefixed copy remains **UNOBSERVED at runtime** until a builder boot retains its serial log.
**Resolution.** The builder's `tee` now discards its inherited stdout, so with writable destinations it writes one bare serial copy and one log copy while cloud-init receives no second stream to prefix. Ordinary exit and `TERM`/`INT`/`HUP` converge on one finalizer. It closes the build's copy of the pipe and waits up to five seconds for the writer's final status, then records an explicit `drain=complete` or `drain=incomplete` result; five seconds covers the residual streamed-output backlog without letting a blocked serial destination indefinitely delay `sync; poweroff`. On that bound it signals only the exact `tee` PID the writer reported (`TERM`, then `KILL` after one second), records the incomplete result, and returns non-zero when either destination failed or did not complete; without a reported PID it terminates its own process-substitution wrapper. The parser still accepts exactly one `dr-autoinstall` journal prefix and still refuses `cloud-init`, doubled prefixes, and trailing text. `iso/DR159-MEASUREMENT.md` records the corrected stdio trace, source lines, log search, absence of a runtime count, and the deliberate trace-failure/completion behavior.

## DR-163 — A directory at `--out` receives the file, and the build reports success

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/build-iso.sh, iso/build-cidata.sh

**Problem (read from code).** Both scripts check `--out` early (`[ ! -e "$OUT" ] || [ -f "$OUT" ]` and the same shape in `build-cidata.sh`) and then move the finished file with a plain `mv "$part" "$OUT"` without `-T`. A directory that appears at `--out` after that check (another user, another job, a retry) receives the file INSIDE it, the `mv` succeeds, and the build reports success while nothing exists at the path the operator asked for; the credentials document of `build-iso.sh` then describes an ISO at a path that holds a directory.
**Wanted.** Move with `mv -T` (and `--` in front of the paths), so a non-regular entry at `--out` fails the build instead of swallowing the image; a test per script that places a directory at `--out` after the early check.

## DR-164 — A failed base listing hides why it failed

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/build-iso.sh, DR-161

**Problem (read from code).** `iso/build-iso.sh` discards the listing's stderr (`2>/dev/null`) and refuses with "could not be listed (xorriso failed on -indev)". An operator whose base ISO is damaged, is not an ISO9660 image at all, or is locked by another process gets one sentence that names neither the reason nor the disk-level message xorriso printed; the remaster path by contrast captures its log and prints its tail.
**Wanted.** Capture the listing's stderr into the scratch or a variable and print its tail with the refusal, so the operator can tell a bad download from a bad file from a busy device; keep the refusal fail-closed.

## DR-165 — `INDEX.md` is stale: it lists no entry newer than DR-132

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** INDEX.md, docs/BACKLOG-FORMAT.md, agctl

**Problem.** `INDEX.md` is a generated view (`agctl backlog index`, "do not edit") and its newest row is DR-132, while this file now extends through DR-190. The index is stale for later entries and cannot be repaired by hand without breaking its generated contract. The open backlog still contains entries marked closed (DR-146, DR-154 and DR-182); DR-146 and DR-154 also have archive lines, and the format error can make regeneration fail.
**Wanted.** Move every closed-marked entry out of the open backlog, adjust any tests that pin those entries, run `agctl backlog index` and `agctl backlog check`, then add the check to the lane so the index cannot go stale again. This checkout does not provide `agctl`, so the generated index and cleanup remain open.

## DR-166 — The target fingerprint compares equal when `lsblk` fails

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-autoinstall, DR-162

**Problem (read from code, not reproduced).** `make_plan` ends with `FP=$(lsblk -dnbo SIZE,SERIAL,WWN,MODEL "$target" 2>/dev/null | tr -s ' ')` and never checks the status of that call. `make_plan` runs twice (before the tool installation and again after it) and the install only goes ahead when both plans name the same disk with the same identity (`[ "$target" = "$first_target" ] && [ "$FP" = "$first_fp" ]`). If `lsblk` fails on both runs — a transiently unreadable device, a kernel that has dropped it — both fingerprints are the empty string, so the identity check passes on the disk NAME alone, although the second snapshot exists precisely to notice that the disk behind that name changed.
**Wanted.** Refuse when the fingerprint cannot be read: capture the status of the `lsblk` call and refuse the plan (`refuse "cannot read the fingerprint of $target"`) instead of carrying an empty identity into the comparison, so an unreadable fingerprint can never compare equal to another unreadable one.

## DR-167 — A listing with exit 0 and no rows, or with empty mount columns, reads as free

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-autoinstall, iso/dr-plan, DR-162, DR-166

**Problem (unproven).** Both mount tests decide by the listing's text alone: `[[ "$mounts" =~ ^[[:space:]]*$ ]] || refuse` at `iso/dr-autoinstall:422` (inside the `# BEGIN target mount check` block, `:410`) and the same anchored test in the busy list at `:293`. `lsblk -nr -o MOUNTPOINTS "$target"` exits 0 with an empty listing when the mount state could not be read but the device itself is print-friendly (from memory of util-linux, `lsblk` ignores a failure to read `/proc/self/mountinfo`), and a multi-device btrfs shows its mount point on one member only (also unproven). Either way the target disk reads as "nothing mounted" and the installer may wipe a disk that has mounted filesystems.
**Wanted.** A positive control instead of the absence of text: list `NAME,MOUNTPOINTS` (or `NAME,MOUNTPOINT`) for the target and refuse when no row names the target, or whatever a real `lsblk` on a live system requires to tell "the tool could not read the mount state" from "nothing is mounted". Settle it on a VM/host with a real `lsblk`, not from this file. **A row check alone is not that control:** the row for the target is printed even when the mount table could not be read, only with an empty mount column, so "no row names the target" never fires there; the control has to tell an EMPTY COLUMN from "no mounts", which the text alone cannot (read from code; only a real `lsblk` settles it).

## DR-168 — dr-plan matches TARGET_DISK as a regex, and the final refusal omits busy and unreadable disks

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-plan, iso/dr-autoinstall, DR-162

**Problem (read from code).** `iso/dr-plan:201` matches the candidate list with `grep -qx "/dev/$name" <<<"$candidates"`: the pattern is a basic regular expression, so `TARGET_DISK=/dev/vd.` matches `/dev/vda` and emits `TARGET=/dev/vd.`. Where it is stopped depends on the config: the `-b` test at `iso/dr-autoinstall:260` runs only for a `/dev/disk/by-*` spec (inside `resolve_target`, after `readlink -f`), so a plain kernel-name pattern is not stopped there. Without `REINSTALL=yes` the first stop is `guard_reinstall` (`iso/dr-autoinstall:317-321`): `holds_our_system /dev/vd.` fails closed when `lsblk` fails and refuses with the misleading "already holds a debian-rollback system (btrfs label drroot)". With `REINSTALL=yes` that guard passes and the final `[ -b "$target" ]` test at `:408` stops it. And the final refusal (`iso/dr-plan:204`) lists "missing, partition, removable, USB, too small, or the install medium" as reasons but never "mounted, in use as swap, or unreadable", so a person at the console whose disk was excluded by the busy list is told it is none of the reasons it actually is.
**Wanted.** Match the name literally (`grep -qxF`), and name the busy/unreadable reason in the refusal (the busy names are the caller's `--busy` arguments, which dr-plan already has).

## DR-169 — `chmod 700` on the private build directory may refuse every build on a default vfat mount

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/build-iso.sh, docs/DESIGN-GUIDE.md (D39, D40), DR-156

**Problem (unproven).** `iso/build-iso.sh:265` runs `chmod 700 "$ISO_STAGE"` for EVERY build and dies when it fails. From memory of the vfat driver, a vfat mount created without a `fmask`/`dmask` option can refuse a mode change, so even a secret-free build written straight to a stick would be refused, which the header and the documents do not say (they describe the refusal only for a filesystem that does not apply `0600` to the finished file).
**Wanted.** Settle on a real vfat mount whether `chmod 700` on a directory can fail there, and either make the refusal's message name the directory's mode as the cause (so an operator on a stick knows it is not the config) or fall back to the mount's own protection where the mode cannot be set, as D39 already does for the finished image.

## DR-170 — install-btrfs.sh keeps the slow (quadratic) mount-state substitution

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** poc/install-btrfs.sh, iso/dr-autoinstall, DR-162

**Problem (read from code).** `poc/install-btrfs.sh:228` still decides with `[ -z "${mounts//[[:space:]]/}" ] || die "$DEVICE has mounted filesystems; refusing"`. It fails closed, and a real disk's mount listing is small, so it is not a hole; but the substitution is quadratic in the listing's size and was the reason `iso/dr-autoinstall` moved to an anchored regex, measured at minutes on a few MB of `lsblk` output.
**Wanted.** Use the same anchored test as `iso/dr-autoinstall:422` (`[[ "$mounts" =~ ^[[:space:]]*$ ]] || die ...`), which has the same polarity and is linear (the one measurement on record is 0.05 s for a 4.7 MB listing of device names, whose first line carries a mount point, so it does not measure a long scan of blank or near-blank lines; DR-175), so both wipe guards read the same way. The review that found this said to leave it alone unless the line is touched; this entry is that decision written down.

## DR-171 — Installer guard test gaps: an extracted block's POSITION is never pinned, and several assertions never went red

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/test-dr-autoinstall-guard.sh, iso/dr-autoinstall, DR-162

**Problem (read from code, and from the logs of DR-162).** The block tests extract by comment (`sed -n '/^# BEGIN /,/^# END /p'`), so their position in the script is not pinned: nothing would notice a block moved below `"$HERE/install-btrfs.sh" "${args[@]}"` (`iso/dr-autoinstall:431`) or into a function nothing calls, and every case would stay green. `target-mount-check-argv` (`iso/test-dr-autoinstall-guard.sh:353-354`) also sees only the LAST case, because `run_mount` truncates `$WORK/mount-args` per run, so it would pass on an empty file. Never shown failing in any log of that package: `target-mount-check-argv`, the forbidden-text arm of `mount_case`, the two "is gone" extraction guards, `busy-list-*: make_plan exited`, and `big-candidate-list-target-absent-REFUSES`. The new tests also use `printf | grep -Fq` under `pipefail`, the shape DR-162 removed from the code (harmless in practice: the outputs are tiny).
**Wanted.** Assert that each extracted BEGIN/END block runs before the step it guards (e.g. grep the line numbers of the block and of `install-btrfs.sh` in the source), union the argv of every case instead of the last one, and show the named assertions failing once (a deliberate edit in a `MUTATION`-style commit, or a fixture that must fail) so they are not assertions that cannot go red.

## DR-172 — Unchecked steps in the disk exclusion: an `awk` over the disk list, and a booted-medium fallback to a partition name

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-autoinstall, DR-162, DR-166

**Problem (read from code).** (a) After the CHECKED capture of the disk list (`iso/dr-autoinstall:284-285`), the parse at `:287` is unchecked: `for n in $(awk '$2=="disk" {print $1}' <<<"$disks")`. If the here-string or `awk` fails, the loop runs zero times, the busy list is empty, and a mounted non-target disk becomes a candidate. A mounted disk chosen that way is still refused at the mount check (`:410-423`), so no wipe follows, but the refusal's reason is then about the target and not about the disk that should have been busy. `names=$(awk ...) || refuse` is the fix the series review named. (b) The booted medium is excluded by `med=$(findmnt -no SOURCE /run/live/medium 2>/dev/null || true)` and `d=$(lsblk -no PKNAME "$med" 2>/dev/null | head -n1); [ -n "$d" ] || d=${med#/dev/}` (`:278-279`): when the booted device IS a partition (a stick booted from its first partition) and `PKNAME` fails or is empty, the fallback excludes the PARTITION name, not the disk it is on, so the booted medium's own disk stays a candidate; a busy or mounted medium is caught only by the busy list.
**Wanted.** Check both: `names=$(awk ...) || refuse "cannot read the disk list"`, and make the booted-medium exclusion fail closed (refuse, or exclude every disk whose PKNAME chain reaches the medium) instead of degrading to a partition name. Settle (b) with a real booted stick on a VM/host.

## DR-173 — Review text nits: two SIGPIPE comments, DR-166's example, DR-165's sentence

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/dr-autoinstall, iso/dr-plan, DR-165, DR-166

**Problem (read from code).** (n1) Two comments say SIGPIPE gives "the same non-zero status" as a failure: `iso/dr-autoinstall:288-289` and `iso/dr-plan:199-200`. SIGPIPE is 141; a failed `lsblk` is 1, 32 or 64 and a non-match is 1, so they are equal only in being non-zero — say "a non-zero status, which reads like ...". (n4) DR-166's Problem says "a kernel that has dropped it" would make both fingerprints empty; such a disk is already refused later by the block-device and mount checks (`iso/dr-autoinstall:408`, `:422`), so the shape is "a TRANSIENT failure of those two calls", with `lsblk` succeeding again for the later ones. (n5) DR-165's corrected sentence ("DR-160, DR-161 and DR-162 were closed and archived later") drops that DR-160/DR-161 were the CIDATA series, and puts history into the item's "Wanted"; nothing in it is false, but the counts it asserts (DR-139..DR-166 = 24 headers, 23 `open`, DR-146 closed) should be re-read whenever an entry is added. They were re-read after the last entry of this series was added, and DR-165 now states those counts: `grep -c '^## DR-'` and an `awk` over the ids, nothing more.
**Wanted.** Reword both comments, DR-166's and DR-165's text as above. No behaviour changes.

## DR-174 — Media are listed once: a medium that appears after the listing is never seen, and a label whose probe is not done reads as empty

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-autoinstall, DR-167, docs/DESIGN-GUIDE.md (D41)

**Problem (read from code, series review X3).** `dr-autoinstall` looks for the config medium exactly once, right after DHCP (`iso/dr-autoinstall:189-235`, the `# BEGIN config medium` block): `udevadm settle --timeout=30`, one `lsblk -nrp -o NAME,LABEL` listing, the selection, and the mount. A stick the kernel has not enumerated yet, or one plugged in at the console after that listing, is therefore ignored with no sign beyond the `DR-AUTOINSTALL-CONFIG source=` marker naming some other source. The title this entry carried before this package ("an old labelled medium ... is never seen") was false: an old labelled medium that IS present at that listing is seen, and is used or counted as the second medium. Only media that appear later are missed. One more path skips a labelled medium silently (read from code, unproven on a real host): `lsblk -nrp -o NAME,LABEL` can exit 0 with an EMPTY label column for a labelled device whose udev/blkid probe is not done, and that row then matches nothing in the filter, so the medium is not selected and the install goes on without it and without a refusal. This matters because the plan is made again minutes later (`:402` calls `make_plan` a second time after the tool installation and any console confirmation), so the installer spends minutes on a host whose config it never read: the operator sees a confirm prompt or an embedded/URL config that may name another disk, while the stick they just plugged in sits unread.
**Wanted.** List the media again at the final check, next to the second plan, and refuse when a labelled medium is present that is not the one the install used (`CONFIG_SRC`/`CONFIG_DISK`), naming it and saying to reboot and install again. Only a VM or a host settles the timing.

## DR-175 — Review text nits: timing figures that measured another input, and an assertion that cannot fail

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/dr-autoinstall, iso/test-dr-autoinstall-guard.sh, iso/test-dr-ssh-docs.sh, docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md

**Problem (read from code, comments and gate logs; series review m1, m3, n4, n5).** (m1) The timing comment of the target mount check (`iso/dr-autoinstall:419-421`) says "the anchored form is linear in the listing's size (probed here at 4.7 MB of device names: 0.05 s; 2 MB of blank lines: under 1 ms)". The blank-line figure measured an EMPTY string: `s=$(<file-of-newlines)` strips every trailing newline, so the input the test matched was `""` and the run says nothing about a long scan. The 4.7 MB figure is not a long-scan measurement either: that input has the mount point on its first line, so the matcher stops there, and the same holds for DR-170's "linear (probed at 4.7 MB)". Neither figure shows how the anchored test behaves on many MB of blank or near-blank lines, which is the shape the comment warns about. The settle message (`iso/dr-autoinstall:202-203`) also says "the first listing", although the installer makes exactly ONE listing of the media, the `lsblk -nrp -o NAME,LABEL` at `:204`; "the listing" is what it is. (m3, what this package's tests do not settle) `iso/test-dr-autoinstall-guard.sh` cases 3 and 4 forbid `CONFIG_SRC=iso-embedded`, which the extracted block never sets (vacuous); case 5 checks the substring `CONFIG=`, which matches any value; the `lsblk` stub answers TYPE `part` only, so the `disk|rom` branch (a whole-disk label, which `build-cidata.sh` images and a virtio config disk carry), the `cannot tell which disk` refusal and the failed `cp` refusal are never exercised, nor is the post-mount `umount` on those two paths; and the doc test's `'NoCloud seed'` term for the architecture page matched that page before D41 as well, so it cannot go red for that rule (`iso/test-dr-ssh-docs.sh`, the D41 term loop). (n4) `iso/dr-autoinstall:262` puts a `# first line only: ...` comment after a `refuse` line, where it reads as part of the command; `iso/test-dr-autoinstall-guard.sh:333-335` says "the red run of this case shows both readings in one lane run", but a red run shows only the OLD reading; and the comment above the huge busy-list case lost its "far larger than a pipe buffer" sentence to a blank line. (n5) `docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md:32` still reads "config (first a block device labelled `CIDATA` holding `dr-install.conf`, else the file embedded in the ISO...)" with no pointer to D41, so the dated page reads as current behaviour and its "first" no longer exists.
**Wanted.** Measure the blank-line case again with an input whose last character is not a newline (for example `$'\n\n\nx'`), state only what was measured, or drop the figure; correct the settle message's "first listing" to "the listing" (there is exactly one); make the mount-check stub answer TYPE `disk` and `rom` and pin the `cannot tell which disk` and failed-`cp` refusals with their `umount`; replace the vacuous forbidden strings with real ones; move the `first line only` comment onto its own line; correct the 0xFF note; restore the busy-list comment's sentence; and add a "superseded by D41" pointer to the 2026-11-18 page. **Three more unproven follow-ups (series review N3, N4 and section 1, 2026-12-01).** `iso/dr-autoinstall:362-385` sends `systemctl`'s stderr to `/dev/null`, so the `say` lines can report that the getty was not stopped or not put back but never why (N3). The console is opened three times once the getty is stopped (`stty`, the `printf`, the `read`), and on a serial port each last close may drop DTR and drop input that arrives before the next open; one `exec {fd}<>"$CONFIRM_CONSOLE"` would remove that (N4, read from code, unproven). systemd 257 asks the terminal for its size (`ESC[6n`, seen in the 2026-12-01 VM log), so a real terminal answering late could prefix the typed line with the reply bytes (safe direction; low confidence; a driver that does not answer such queries would not show it). The 2026-12-01 guest run of `docs/RESULTS-VM-CONFIRM-2026-12-01.md` did not exercise that shape: both queries came before the question, the driver answered them at once from its own end of the local socket, and the line typed after the question was accepted (R4), so a terminal that answers LATE, over a slow real serial line, is still unproven.

## DR-176 — A monitor and keyboard cannot see or answer the unattended entry's typed confirmation

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-autoinstall, docs/DESIGN-GUIDE.md (D43), docs/RESULTS-VM-ISO-2026-12-01.md

**Problem (read from code; only the serial split was observed, in the 2026-12-01 guest run).** For the unattended entry (the unit `iso/config-hook` writes, which sets `DR_AUTOINSTALL_UNIT=1`) the typed confirmation is written to `/dev/console` and read from it, and the kernel makes that the console named LAST on the boot line (`iso/dr-autoinstall:324-391`, the `# BEGIN typed confirmation` block); a run by hand asks on the caller's terminal instead (DR-178). The ISO boots with `console=tty0 console=ttyS0,115200`, so for that entry the question exists only on the serial port: the virtual console a monitor and keyboard show (`tty0`, whose login is `getty@tty1.service`) never carries it, and nothing on that screen says an install is waiting for an answer. An operator who boots the unattended entry with no config and sits at the machine sees a normal login prompt, the installer refuses 120 s later, and the disk is untouched — safe, but that question cannot be answered from there. The 2026-12-01 guest run showed the serial getty taking part of the typed answer before the fix (D43); that the question reaches no monitor is read from the code and was not observed in that run. This also matters for netcup, whose console is VNC only (`docs/DESIGN-INSTALL-CONVERGENCE.md:92`), so on that target nobody sees the question either.
**Wanted.** Either ask on the monitor as well (`/dev/tty0`) with a separate read, or say on `/dev/tty0` that the question is waiting on the serial console and how to attach. Both are design work: a second prompt has to name the same timeout and the same accepted answer, and a serial-only install must keep working when there is no `tty0`. Until then the documents say so and send the operator to a config.

## DR-177 — A line typed before the question appears is read as the answer

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/dr-autoinstall, DR-176

**Problem (read from code; unproven on a real console).** `read -r -t "$t" ans <"$confirm_dev"` (`iso/dr-autoinstall:379`) consumes the NEXT line the device it reads produces, whichever line that is: the console (`/dev/console`) for the unattended entry, the caller's terminal (`/dev/tty`) for a run by hand. Both are shared lines (for the console: the kernel, the live system's own output and the installer all write there; for the terminal, whatever the login session and the shell also read or write). The direction is safe, because only the exact `ERASE <this target>` line is accepted and anything else refuses with nothing written. `read` returns at the FIRST full line, so an early line typed after the question appears is judged at once: a matching one is ACCEPTED, a wrong one refuses immediately and does not wait out the 120 s timeout. A genuine answer typed before the question may be lost (unproven); if it reaches the `read` it is accepted. Such a line needs buffered input on the line discipline to survive until the `read`, and each close of the console by `stty` and by the `printf` may drop it.
**Wanted.** Say so in the documents (the answer must be typed after the question appears), or drain the console's pending input immediately before the question is written, without touching the tty in a way that drops a getty's own state. Which of the two is measured on a real console is unsettled; nothing here is reproduced, and whether an early line reaches the `read` at all is the open question.

## DR-178 — A run by hand asks on the caller's terminal, and that is not proven in a guest

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/dr-autoinstall, DR-175, docs/DESIGN-GUIDE.md (D43), docs/RESULTS-VM-CONFIRM-2026-12-01.md

**Problem (unproven in a guest).** A run by hand (any `DR_AUTOINSTALL_UNIT` value other than exactly `1`) now asks and reads on the terminal it was started from (`iso/dr-autoinstall:369-376`, `CONFIRM_TTY=/dev/tty` at `:147`) and refuses before the question when that terminal cannot be opened for reading and writing, so it opens only the caller's terminal and stops no getty. What remains is that this path has never run in a guest: the guest run observed the OLD behaviour, on the code before this change: R3b typed a wrong answer and R3d the right one, both refused at the timeout with nothing written (`docs/RESULTS-VM-CONFIRM-2026-12-01.md`); the observed fact is that the command under `sudo`, started from a serial login, ran on `/dev/pts/0` while the installer read the serial console and the answer was not received, and that `sudo`'s relay took the typed line is inferred, not observed. Only that way of starting a hand run was tried, and the fix came after the run. Whether `sudo`'s relay and a `read` on the new pseudo-terminal carry a typed line is unobserved, and so is the refusal of a run that has no controlling terminal at all (a service, or ssh without a tty); a hand run from another terminal, a monitor included, is untested.
**Wanted.** One guest run of a hand run under `sudo` from a serial login with the right answer (installed) and one with a wrong or no answer (refused, disk untouched), plus one with no controlling terminal (refused before the question). Only a VM or a real host settles it.

## DR-179 — The two-media refusal has no test for one device listed under two whole-disk names

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** iso/test-dr-autoinstall-guard.sh, iso/dr-autoinstall

**Problem (read from code).** Since D41 the install is refused when more than one device name carries the label. A multipath or otherwise doubly-named device (one filesystem shown as `/dev/sda` and `/dev/mapper/...`) can therefore refuse a legitimate install medium, and the only fixture that comes near this case lists one PARTITION twice (`iso/test-dr-autoinstall-guard.sh:657`, the one-device-listed-twice case), which is deduplicated by the `sort -u` because the name is identical. Nothing tests two DIFFERENT names for one device, and no code tells them apart.
**Wanted.** Settle on a host whether a live system gives one labelled filesystem two names, and either accept it (a label matched once per filesystem rather than per name) or say in the refusal that a device listed under two names counts as two. Only a real `lsblk` on such a device settles it.

## DR-180 — The no-seed console line has never been seen on a real serial console

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** poc/install-btrfs.sh, usr/local/sbin/dr-cloud-init-seed-report, docs/INSTALLATION-ARCHITECTURE.md, DR-154

**Problem (unproven).** `install-btrfs.sh` installs cloud-init on the target and writes `dr-cloud-init-seed-report` plus its unit (`After=`/`Wants=cloud-final.service`, `StandardOutput=journal+console`), whose whole purpose is ONE operator-readable line per boot that separates "a seed was used", "no seed found" and "cloud-init has recorded nothing yet". Nothing has ever run it on a real serial console: not that the line appears exactly once (the unit is `Type=oneshot` in `multi-user.target`; a second start would print it twice), not that it lands after `cloud-final` rather than racing it, not that `/run/cloud-init/cloud-id` holds `none` rather than an empty file on a seedless boot, and not that journald's console prefix leaves the sentence readable. The three states are covered offline against a fixture through `DR_CLOUD_INIT_ROOT` (`poc/test-install-btrfs-cloud-init.sh`), which proves the script's decisions and not one byte of the console.
**Wanted.** One VM boot of an installed target with no stick attached, and one with the NoCloud stick attached, both serial logs kept: count the `dr-cloud-init:` lines per boot (exactly one each), record the state each printed, and record whether the line appeared before or after the login prompt. Only a boot settles it.

## DR-181 — Whether sshd keeps `00-dr-no-password.conf` over cloud-init's drop-in is unproven

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** poc/install-btrfs.sh, iso/test-dr-ssh-docs.sh, DR-150, DR-154, docs/INSTALLATION-ARCHITECTURE.md

**Problem (unproven).** The installer writes `/etc/ssh/sshd_config.d/00-dr-no-password.conf` (`PasswordAuthentication no`) and relies on sshd keeping the FIRST value it reads in the sorted `Include` order (DR-150); cloud-init writes its own `50-cloud-init.conf`, which sorts later, so the installer's file wins. The installed system now also carries cloud-init and its `ssh_pwauth: false`, so the two AGREE (`99-dr.cfg`), but agreement is not proof: `00-dr-no-password.conf` is the only thing that wins over a later drop-in, and no test or run has shown `sshd -T` on a booted target reporting `passwordauthentication no` with cloud-init's drop-in present. A drop-in added later whose name sorts before `00` would silently reopen password login, and that defeat is currently only documented rather than observed.
**Wanted.** On a booted target, record `sshd -T` and `sshd -G` with the cloud-init drop-in in place and the sorted `Include` list; assert `passwordauthentication no` and `permitrootlogin` at Debian's default. Then record the same after adding a deliberately earlier-sorting drop-in, so the documented defeat becomes a fact.

## DR-182 — A seed guarded on `/.top` could never have worked at the first boot, and nothing tested the position

**State:** closed · **Severity:** high · **Owner:** rollback · **Links:** iso/examples/no-cloud-user-data, iso/test-no-cloud-example.sh, docs/DESIGN-GUIDE.md (D44), README.md

**Problem.** The shipped seed example guarded every command on `test -f /.top/.dr-state/format`, and `docs/DESIGN-GUIDE.md` (D44) described that as "present only on a system this product installed, absent on the live ISO". Both halves were wrong in the same direction. `/.top` is a btrfs subvolume that becomes a MOUNT at `local-fs.target`, while `bootcmd` is cloud-init-local and runs BEFORE it, so from `bootcmd` the path `/.top` resolves inside the root filesystem and `-f` finds nothing on any machine — the guard refused the very first boot it was written for, keeping the operator's first-boot commands from ever running. The example's prose was wrong too: it said cloud-init runs each `bootcmd` and each `runcmd` item as its own command, so the guard had to be repeated in every item. That first correction was itself wrong in the other direction (it was carried into the shipped example, the README, D44 and a test pin, and corrected in fix run 2): `bootcmd` and `runcmd` are two separate STAGES, and cloud-init renders the whole `runcmd` list into ONE `/bin/sh` script, but a STRING entry of that list is a line of the outer shell (its `exit 1` aborts the entries after it) while a LIST entry (`- [ sh, -c, "..." ]`) is rendered as one line running as its OWN process (its `exit 1` ends only itself). The example now ships a STRING-entry list whose first entry is the bare guard and shows the list-form shape with the guard repeated inside its own string. And the scope of the guard was never stated at all: `bootcmd`/`runcmd` are the only keys a command can gate, so a seed carrying `write_files`, `packages`, `users` or any other top-level key would act on ANY cloud-init machine the stick was attached to, before or regardless of the guard. The test re-typed the predicate instead of reading it off the command, so it would have gone on passing after the guard's meaning changed.
**Closed by L2 (seed-guard).** The guard now reads `test -f /etc/cloud/cloud.cfg.d/99-dr.cfg`, the file `poc/install-btrfs.sh` bakes into the root filesystem (`CLOUD_CFG`, inside the OS state subvolume, so a rollback restores it), which cloud-init-local can read before anything is mounted. The example's header states the guard's scope (`bootcmd` and `runcmd` ONLY, with the ten other top-level keys named), the two-shells/one-`/bin/sh` model, the predicate and why the `/.top` stamp cannot be it (documented instead as the stronger identity check for INSIDE a guarded command), and that the live image carries no `/etc/cloud` and the guard would refuse there anyway. `iso/test-no-cloud-example.sh` extracts the predicate from the command, proves item 1's POSITION with a mutant whose first item is unguarded, requires the header to name all ten other keys, proves every forbidden-term entry against a copy, and executes the predicate on four fixture roots (installed, live, marker-is-a-directory, stamp-only).

## DR-183 — Which account the seeded default user's passwordless sudo rule names is unproven

**State:** parked · **Severity:** medium · **Owner:** rollback · **Links:** poc/install-btrfs.sh (`# BEGIN cloud-init identity`), DR-154, README.md, docs/DESIGN-GUIDE.md (D44)

**Problem (unproven).** The installer's `system_info.default_user` sets three values — `name: debian`,
`lock_passwd: true`, `shell: /bin/bash` — and nothing else. Its comments once said the account therefore
replaces cloud-init's default user (`ubuntu`, a random password, `/bin/sh`), and that an unset `sudo`
therefore left a rule naming `ubuntu`; both were wrong about the distro. On Debian 13 the packaged
`/etc/cloud/cloud.cfg` already carries `name: debian`, `lock_passwd: True`, `gecos: Debian`, the nine
`groups`, `sudo: ["ALL=(ALL) NOPASSWD:ALL"]` and `shell: /bin/bash`, and a file in `cloud.cfg.d` is merged
ahead of `cloud.cfg`, so the installer's three values restate Debian's own and the other three survive
UNCHANGED: the gecos is `Debian`, and the sudo value is `ALL=(ALL) NOPASSWD:ALL`. The unproven part is not
the value but the ACCOUNT: `write_sudo_rules` builds each line as `<the account being created> <rule>` and
writes `/etc/sudoers.d/90-cloud-init-users`, and the account being created is the distro default's `debian`,
so the source reading is that the rule names `debian`; but no boot has read that file back, so the account
it really names — and whether a locked-password `debian` really has passwordless sudo — is unobserved.
Every answer is a statement about how an operator reaches this machine. What a test CAN pin without a boot, it now
does: `poc/test-install-btrfs-cloud-init.sh` requires the installer's `system_info.default_user` block to set EXACTLY
`name`, `lock_passwd` and `shell` and no fourth key, so a later edit that started setting `gecos` or `sudo` — and
thereby silently overriding Debian's value — fails there instead of shipping.
**The decision is made (operator, 2026-12-04).** This install adheres to Debian's own cloud-image defaults, the ones the operator's cloud images were installed with: the installer keeps restating Debian's three values and inheriting Debian's `gecos: Debian` and `sudo: ["ALL=(ALL) NOPASSWD:ALL"]`, so there is NO `sudo: false` override and no sudo rule of ours. A later divergence is `debian-install-v2`'s own decision, not this image's, and nothing here pre-empts it. REJECTED, recorded so they are not re-offered: setting `sudo: false` here and proving a seeded first boot is without passwordless sudo; and adding `kubernetes`, `sudoers` or the second `sudo:` form naming the account explicitly. Both depart from the defaults the operator chose, and neither answers the observation below. No operator question is outstanding.
**Parked, because what remains is one observation and nothing else.** The format's own definition applies: deferred on purpose, the body saying what would revive it. It is not `blocked` (nothing waits on another party's answer) and it is not closed (a boot has still not read the file back). What revives it is the one longer guest run sequenced after L2 and L4 are merged: on that booted target, record `/etc/sudoers.d/90-cloud-init-users` (the ACCOUNT it names), `/etc/passwd`'s gecos field, `sudo -l -U debian` and `su - debian -c 'sudo -n true'`. That is what turns the source reading above into an observation; until it runs, the account — and whether a locked-password `debian` really has passwordless sudo — stays stated as unproven wherever it is documented.

## DR-184 — A NoCloud medium cloud-init does not read is accepted and its seed is silently lost

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/build-cidata.sh, docs/INSTALLATION-ARCHITECTURE.md, README.md, DR-168, D44

**Problem (read from upstream behaviour, not reproduced).** cloud-init's NoCloud datasource reads a seed from a `vfat` or `ISO9660` volume; this product's label rule is filesystem-agnostic by design, because `dr-autoinstall` only needs the label and mounts whatever it finds (`iso/build-cidata.sh`: "mounts any device labelled cidata read-only, whatever its filesystem"). A stick written with the right label on `btrfs` or `ext4` therefore installs correctly and silently loses its seed: cloud-init never reads the medium, prints no refusal, and the first boot behaves exactly like a seedless one. `iso/build-cidata.sh` writes ISO9660 (Rock Ridge) — the one form both readers accept — and `iso/test-build-cidata.sh` now asserts the finished image's `TYPE` from `blkid` for that reason, but the advice in the documents stopped at "any filesystem", which is true of the installer and false of the seed.
**Wanted.** The documents now state the two-filesystem rule (README, INSTALLATION-ARCHITECTURE and D44); what remains is (a) one live check that cloud-init on the installed system really ignores a `btrfs`-labelled stick and prints nothing, so the silent-loss claim stops being upstream-read-only, and (b) a decision on whether `dr-cloud-init-seed-report`'s "no seed found" line should name the medium's filesystem when a labelled medium was present but unreadable as a seed — a line that tells the operator *why* the seed was not used, instead of only that none was found.

## DR-185 — No efibootmgr/NVRAM registration: a firmware that ignores the removable path will not boot the installed system

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** files/usr/local/lib/dr-state/dr_state/core.py, poc/install-btrfs.sh, DR-186, D45

**Problem (read from code, not reproduced).** Both chains this installer writes live at the *removable* EFI path: the signed branch copies shim to `EFI/BOOT/BOOTX64.EFI` and GRUB to `EFI/BOOT/grubx64.efi`, plus both again under `EFI/debian/` (`files/usr/local/lib/dr-state/dr_state/core.py`, `_install_signed_chain`); `EFI/debian/grub.cfg` is the delegator the signed GRUB reads; and the unsigned branch writes the `grub-mkimage` image to that same name (`core.py`, the unsigned branch of `cmd_install_grub`). Nothing in either branch calls `efibootmgr`, and nothing writes a `Boot####` variable into the firmware's NVRAM, so the installed disk is reachable only through the UEFI fallback removable path `\EFI\BOOT\BOOTX64.EFI`. That path is what most firmwares try when no boot option matches, but it is a fallback, not a requirement: a host whose firmware does not enumerate removable media — or one whose `BootOrder` a later OS install rewrote — sees no bootable entry on the disk at all, and the installed system is unreachable although both ESP files are correct. The install reports success either way.
**Wanted.** Decide the NVRAM policy (write one `Boot####` entry pointing at the chain, or keep relying on the removable path and document that requirement per host), then implement it behind the existing `install-grub` verb with the same fail-closed reading the rest of this installer uses — an `efibootmgr` that cannot report its state must not read as "registration succeeded". **Do not settle it from this file:** whether a given host's firmware falls back is a property of that firmware, so the decision needs the sequenced VM run in DR-186 and, for the target hosts, one observation each in `efibootmgr -v`.

## DR-186 — The signed chain is unproven until a guest boots with Secure Boot ON

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/build-iso.sh, iso/dr-autoinstall, poc/install-btrfs.sh, DR-185, D45

**Problem (the chain is assembled from upstream documentation, never booted here).** The signed chain is implemented and covered offline: `iso/build-iso.sh --secure-boot` stages `/dr/secure-boot` and refuses `--bootloader systemd-boot`, `iso/dr-autoinstall` reads the marker fail-closed and passes `--secure-boot`, and `dr-state install-grub` writes shim to `EFI/BOOT/BOOTX64.EFI`, GRUB to `EFI/BOOT/grubx64.efi`, and the delegator to `EFI/debian/grub.cfg`; `dr-state gen-menu` writes the real menu to `/EFI/dr/grub.cfg`. What has **never** happened is a boot with Secure Boot ON: no guest has loaded shim, verified the second stage with Debian's signing key embedded in shim, and chainloaded the signed kernel. The one fact the layout depends on — that upstream shim's default stage-2 name resolves to `grubx64.efi` beside `BOOTX64.EFI` — is **upstream behaviour, not an observation here**; shim's built-in default was read from its documentation, and every test in this repository stops at the files on the ESP.
**Wanted.** One sequenced VM run that installs from a `--secure-boot` ISO and then boots that installed system with OVMF Secure Boot enabled (Microsoft keys enrolled), recording: the firmware's own Secure Boot state, that shim loaded, that the stage-2 verification passed, that the delegator was followed, and that a rollback to an earlier state still boots under Secure Boot. Until that run is recorded, every document stating the signed chain must state it as implemented-but-unproven (README, `docs/INSTALLATION-ARCHITECTURE.md`), and DR-183's parked observation is the same shape: a booted target is the only thing that turns a source reading into a fact.

**Progress 2026-12-05 (SB guest run 3, ISO built at merged head `641400846`).** The firmware state, the signed
chain, and the L1 geometry are now observed: the `--secure-boot` ISO installed unattended under OVMF secboot
(`secureboot: Secure boot enabled`, `DR-AUTOINSTALL-BOOT-CHAIN chain=signed-shim`, `DR-AUTOINSTALL-DONE rc=0`),
and the installed disk booted with Secure Boot ON (`secureboot: Secure boot enabled`, `Kernel is locked down from
EFI Secure Boot`, GRUB menu entry `@os-000001-…`, `root=UUID=… rootflags=subvol=@os-000001-…`). Two items remain
**unproven** and keep this open: (a) **the delegator was NOT demonstrably followed** — the installed boot printed
`error: file '/EFI/debian/grubenv' not found` and booted via the subvolume-entry path (`BOOT_IMAGE=/@os-…`), not the
`EFI/debian/grub.cfg -> configfile /EFI/dr/grub.cfg` delegator; (b) **the in-guest `mokutil`/stage-2-verification and
the rollback-under-Secure-Boot steps were not captured**, because the installed system hung at `networking.service`
(no console login — see DR-189) and the reseed set no SSH key. Evidence report
`.controller-state/rollback/reports/dr186-sb-proof-20261205.md`; disk `…/sb-20261205/rollback-vm-sb/disk.raw` is
preserved as the base for those steps.

**Correction 2026-12-05 11:45Z — item (a) is now PROVEN, from the preserved disk's ESP, not from the console.**
The installed disk `disk.raw` was read offline (`mtools` at the GPT offset 1048576 from the GPT entry table) and the
ESP carries `/EFI/debian/grub.cfg` = `search --no-floppy --fs-uuid --set=root A8AD-258F` +
`configfile /EFI/dr/grub.cfg` (78 B, exactly the installer's template at `poc/install-btrfs.sh:498`), and
`/EFI/dr/grub.cfg` is the `# generated by dr-state gen-menu` menu. The signed GRUB image at both
`EFI/debian/grubx64.efi` and `EFI/BOOT/grubx64.efi` is byte-identical (sha256 `970bccf3…`) and its only embedded
prefix string is `/EFI/debian`, and the boot's sole config-bearing menu was `# generated by dr-state gen-menu`, whose
text exists only in `/EFI/dr/grub.cfg`. So the signed GRUB ran the delegator, the delegator handed over, and the menu
it printed is dr-state's own — **the delegator IS followed.** The `error: file '/EFI/debian/grubenv' not found` line
is not a failure of the delegator; it is the separate defect DR-190 below (the env file `load_env` reads lives at
the prefix, not at `/EFI/dr`). What remains open for DR-186 is only (b): the in-guest `mokutil`/`efi-readvar`
stage-2-verification and a rollback-to-an-earlier-state under Secure Boot, still blocked by DR-189 (no console login
while `networking.service` blocks) — and note the serial console went silent after cloud-init's IPv6-only report at
11:10Z with no `getty` line, so this guest has no usable console either.

**Update 2026-12-14 — the stated blocker is gone, and a second one was hiding behind it.**
i. **DR-189 is closed** (`State: closed`, merged `f6c231b32` for btrfs and `3d7129111` for ZFS, verified on real
   installed btrfs and ZFS disks 2026-12-09 and 2026-12-12). The "no console login while `networking.service`
   blocks" sentence above is therefore stale: that host now reaches a login with no DHCP answer. Half of (b) —
   a login to run `mokutil` in — is available.
ii. **But `mokutil` and `efi-readvar` are not in the target payload.** Neither `poc/`, `files/` nor `iso/` installs
   `mokutil` or `efitools`, so the installed system this item wants to interrogate has no such command. **The
   in-guest half of (b) cannot be recorded until the payload carries the tool**, and that is a payload decision
   (a new package in the target) rather than a run.
iii. The console finding above still stands as a risk, not a blocker: with DR-189 closed, a getty should appear.
   Verify it on the next run rather than assuming either state.

So the order for closing this is: add `mokutil` to the target payload (or record the SB state another way, e.g.
`efivarfs` reads of `SecureBoot`/`PK`), then one SB-ON boot that records `mokutil --sb-state`, `efi-readvar`, and
a rollback to an earlier state. The firmware state, signed-chain load and delegator are already PROVEN (above);
only the in-guest verification and the SB rollback are missing.

## DR-187 — Duplicate ESP UUIDs are ambiguous to GRUB search

**State:** parked · **Severity:** medium · **Owner:** rollback · **Links:** files/usr/local/lib/dr-state/dr_state/core.py, docs/INSTALLATION-ARCHITECTURE.md

**Known limitation.** The delegator's `search --fs-uuid` cannot disambiguate a duplicate ESP UUID at boot; offline checks prove only what dr-state wrote, not which ESP GRUB resolves. This is a physical-environment limitation, not a defect; no mechanism is requested. Reopen only if the product takes responsibility for resolving duplicate UUIDs.

## DR-188 — debootstrap does not pull python3-cffi-backend through cloud-init's virtual dependency

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** poc/install-btrfs.sh

On the SB guest run 2026-12-05, `python3-cryptography` failed to configure (rc=1) because `python3-cffi-backend-api-min` and `python3-cffi-backend-api-max` were unsatisfied, cascading through `python3-oauthlib` and `cloud-init` until debootstrap failed. The cloud-init dependency reaches the real `python3-cffi-backend` only through virtual `Provides:` packages, which debootstrap does not reliably resolve; `install-btrfs.sh` now names `python3-cffi-backend` explicitly. The installer bootstraps from an UNPINNED live mirror, so future mirror drift can expose the same class of gap again; a pinned snapshot mirror is the durable answer if the product wants one, and that is a separate decision not made here.

## DR-189 — An installed system hangs at `networking.service` when the NIC gets no DHCP answer

**State:** closed (merged `f6c231b32` for the btrfs image and `3d7129111` for the ZFS image; verified on real installed btrfs AND ZFS disks, 2026-12-09 / 2026-12-12 — see §Resolution and §Scope correction) · **Severity:** high · **Owner:** rollback · **Links:** poc/install-btrfs.sh (`install_network_boot_policy`, `install_cloud_init_identity`), poc/zfs-network-config.sh, poc/install-zfs.sh (`install_zfs_network_boot_policy`), DR-186, DR-195

**Problem (measured 2026-12-05 on the SB guest run 3).** The installed system boots to
`Starting networking.service - Raise network interfaces...` and does not proceed: no
`Reached target multi-user.target`, no `serial-getty`, no console login. The installer writes
`allow-hotplug eth0` + `iface eth0 inet dhcp`, so `ifupdown`/`dhclient` blocks waiting for a lease.
On a network with no DHCP server — the normal case for a freshly restored or recovered host on a
bench, and for this guest until the DHCP reply arrives — the machine never reaches a usable console,
which is exactly what a recovery product must not do. The boot was still blocked ≥5 minutes after
multi-user would normally be reached; the serial console was unresponsive. After ~7 minutes the DHCP wait
finally FAILED (`Failed to start networking.service`), `network.target` was reached, and cloud-init
proceeded with IPv6-only routes — so the block is bounded but still long (~7 min) and lands before the
console is usable.

**Wanted.** Either make the network wait bounded so `multi-user` (and the serial console) is reached
without a lease, or confirm the intended behaviour explicitly. This overlaps DR-176/DR-180 (console
access) and blocks the in-guest half of DR-186 (a console login is needed for `mokutil`/`dr-state`).

**Resolved mechanism, measured 2026-12-09 (vbpub-rollback) — the DHCP wait is HALF the problem.** Four boots
of the same preserved installed disk show the ~7 min block is not `networking.service` alone:
`networking.service`'s DHCP wait does FAIL and `network.target` IS reached (bounded, as written above), but
the boot still does not reach `multi-user`: **cloud-init waits on it**, twice, and nothing times cloud-init out.
Read from cloud-init **25.1.4**'s own systemd templates (`.tmpl`, rendered per distro — the raw sources are
templates, so a packaged file is what matters):
- `cloud-init-generator.tmpl` symlinks `cloud-init.target` into **`multi-user.target.wants/`**;
- `cloud-config.service`: `Wants=/After=network-online.target cloud-config.target`, **`TimeoutSec=0`**;
- for the **debian** variant, `cloud-init-network.service` is **`After=networking.service`** *and*
  `After=systemd-networkd-wait-online.service`.
So with plain `ifupdown` (no `network-online` provider) plus a failing/slow `networking.service`, the config
stage is unboundedly ordered behind the network. A boot with `cloud-init=disabled` on the kernel line — which
every one of those units conditions on — reaches **`multi-user.target` + a login prompt at guest 24 s** (proven
on a copy of the disk, artifact untouched). The installer's own comment (`poc/install-btrfs.sh:781-782`,
`:814`) states the `cloud-config.service` ordering correctly; it understates that cloud-init-network also
orders on `networking.service`.

**Consequence.** Bounding `ifupdown`'s DHCP wait shortens the delay but does NOT by itself deliver a console, so
DR-189's acceptance needs BOTH: a bounded DHCP wait AND the config stage no longer ordered behind a network the
installed system does not need — its `datasource_list` is `[ NoCloud, None ]`, a LOCAL medium. A
`cloud-config.service.d` drop-in with an empty `Wants=` is the candidate fix (do not disable cloud-init:
`debian-install-v2`'s first-boot seed is NoCloud). Filed alongside DR-195, whose ordering cycle is independent
and only suppresses the report unit.

### Resolution, merged `f6c231b32` and verified on a real installed disk 2026-12-09 (vbpub-rollback)

The fix has
BOTH halves, in `poc/install-btrfs.sh`, and the earlier "candidate" (`cloud-config.service.d` with empty `Wants=`)
was NOT what shipped — do not look for that drop-in:
- **Bounded DHCP wait** (`install_network_boot_policy`): `dhclient` `timeout 15`/`retry 15` in
  `/etc/dhcp/dhclient.conf` (preserving the package's other directives), `WAIT_ONLINE_TIMEOUT=5` in
  `/etc/default/networking`, `TimeoutStartSec=20s`/`TimeoutStopSec=2s` in
  `networking.service.d/10-dr-dhcp-timeout.conf`, and an `ifupdown-wait-online.service` drop-in `After=networking.service`.
- **cloud-init bounded** (`install_cloud_init_identity`): `TimeoutStartSec=12s`/`TimeoutStopSec=2s` in
  `cloud-init-network.service.d/10-dr-network-timeout.conf`, and `datasource_list: [ NoCloud, None ]` / `network: {config: disabled}`.
  Nominal foreground boot budget ≈ `20 + max(5,12) = 32 s`.

**Measured on a REAL installed btrfs disk (not a fixture):** WITH a DHCP answer the disk booted media-free to `rbm2 login:`
and got a real lease `10.0.2.15/24` on eth0 (`ci-info`: `eth0 | True | 10.0.2.15 | 255.255.255.0 | global`, default
route via `10.0.2.2`); WITH no DHCP answer (a `tc` device-layer egress/ingress drop, self-proof
`TIER12_TC_BLOCK_APPLIED=OK EGRESS_DROP=1 INGRESS_DROP=1 LEASES_LEFT=0`) `networking.service` **`Finished`** within its
bound (no hang, no failure), eth0 had **no IPv4** (`grep -c 10.0.2.15`=0), `No DHCPOFFERS received`, and the **console
reached `rbm2 login:`** anyway. So the original ~7-minute block is GONE in both cases on a real install, which is DR-189's
acceptance. Records: `.controller-state/rollback/reports/TIER11-btrfs-with-dhcp-20261209.md`, `.controller-state/rollback/reports/TIER12-btrfs-no-dhcp-20261209.md`, and
`.controller-state/rollback/reports/VERIFIED-N1-installed-target-20261209.md` (loop-mounted proof of `/etc/default/networking` 34 lines, exactly one
active line `WAIT_ONLINE_TIMEOUT=5` inside its sentinel, package file preserved). This closes the DR-189 row for the
btrfs image; the remaining wire-level case (SLIRP always answers DHCP, a truly silent L2 segment) is DR-193 and the
offline INSTALL is DR-194, both separate rows.

### Scope correction (ZFS gap)

The `f6c231b32` fix landed ONLY in
`poc/install-btrfs.sh`. The **ZFS** installer was never given it: `poc/zfs-network-config.sh` renders the installed
`/etc/network/interfaces` as bare `allow-hotplug <if>` + `iface <if> inet dhcp`, and `poc/install-zfs.sh` (writing it
directly) never applied `install_network_boot_policy` — there is no `dhclient timeout`, no `networking.service`
`TimeoutStartSec`, no `WAIT_ONLINE_TIMEOUT`, and the ZFS debootstrap carries no cloud-init. The ZFS image (and the
combined image installed as ZFS) therefore lacked the bounded wait entirely. That conclusion was **derived from the
installer source, not observed in a boot**: the pre-fix ZFS no-DHCP boot was never run, so no measurement of the
hang exists. It was closed by the later fix, whose proof on both ZFS images is recorded in §ZFS parity resolution
immediately below.

### ZFS parity resolution, merged `3d7129111` and verified on real installed ZFS disks 2026-12-12 (vbpub-rollback)

This gap has no backlog id of its own: `docs/BACKLOG-FORMAT.md` allows a trailing letter but forbids creating a
new suffixed id ("no new ones are created"), and `iso/test-dr-ssh-docs.sh`'s duplicate check truncates a suffix so
`DR-189b` would read as `DR-189`. It is recorded here, inside DR-189, rather than under a new id.
The gap above is closed. The fix is a port of `install_network_boot_policy` into the ZFS installer, as
`install_zfs_network_boot_policy "$T" "$NETWORK_INTERFACE"` (sentinelled `# BEGIN/END network boot policy`, matching
the btrfs reference so the existing extraction convention works), plus `zfs-network-config.sh` emitting `auto <if>`
instead of `allow-hotplug <if>` so `networking.service` owns interface startup and its `TimeoutStartSec` bound applies.
It writes `dhclient timeout 15`/`retry 15`, `WAIT_ONLINE_TIMEOUT=5`, `networking.service
TimeoutStartSec=20s`/`TimeoutStopSec=2s`, the `ifupdown-wait-online.service` `After=networking.service` drop-in, and
enables `ifupdown-wait-online.service` (visible on the target as `Created symlink
'/etc/systemd/system/network-online.target.wants/ifupdown-wait-online.service'`).

**Measured on REAL installed ZFS disks, both ZFS images, both boot faces:**

| Image | WITH DHCP | WITHOUT DHCP |
|---|---|---|
| combined image installed as ZFS (`contract=combined selected=zfs`) | `ADDR=10.0.2.15/24` on `enp0s2`, `networking.service Result=success` | `ADDR`/`ANYIPV4` empty, `Result=success`, 0.117 s |
| ZFS-only image (`target-filesystem=zfs`) | `ADDR=10.0.2.15/24` on `enp0s2`, `Result=success` | `ADDR`/`ANYIPV4` empty, `Result=success`, 0.133 s |

No-DHCP was genuine: a `tc` device-layer drop (`qdisc add dev <if> clsact`, egress `dst_port 67` drop, ingress
`dst_port 68` drop) plus stale-lease deletion, injected in-guest (the host has no ZFS), self-proving on the serial as
`TIER17_TC_BLOCK_APPLIED=OK IFACE=enp0s2 EGRESS_DROP=1 INGRESS_DROP=1 LEASES_LEFT=0`. Each run was a reboot to a new
boot id, and the only IPv4 lease in the log belongs to the with-DHCP boot. The long hang at `networking.service` is
GONE on ZFS in both cases. Records: `.controller-state/sessions/bd4e7b45-184e-48a6-9f3b-506bfdd0b2c6/reports/TIER17-combined-zfs-20261212.md`
and `…/TIER18-zfs-only-20261212.md` (session `bd4e7b45` reports dir — session state, not the frozen rollback dir).

## DR-190 — Under the signed chain `load_env`/`save_env` read and write `/EFI/debian/grubenv`, but dr-state only ever creates `/EFI/dr/grubenv`

**State:** closed · **Severity:** high · **Owner:** rollback · **Links:** files/usr/local/lib/dr-state/dr_state/boot/grub.py (`_menu_text`, `default`, `one_shot`), files/usr/local/lib/dr-state/dr_state/paths.py (`esp_grubenv`), files/usr/local/lib/dr-state/dr_state/core.py (`cmd_install_grub`), poc/install-btrfs.sh, DR-186, DR-187

**Fixed 2026-12-05 (1b2181ff0848a59383b66ede5acb6553f993fef1):** `_menu_text` now emits `load_env -f /EFI/dr/grubenv` and `save_env -f /EFI/dr/grubenv next_entry`, deriving that ESP-relative path from `paths.esp_grubenv`. The signed and unsigned chains therefore use the one environment block dr-state creates. The unsigned chain was never affected: its `/EFI/dr` prefix already selected that same file.

**Problem (measured 2026-12-05 on the preserved SB-install disk, from its ESP bytes plus the boot's serial).** At the
time of measurement, dr-state's menu began `load_env` / … / `save_env next_entry` with **no `-f FILE`** (then in
`boot/grub.py`'s `_menu_text`).
GRUB's default env file is `$prefix/grubenv`, and the *signed* GRUB's embedded prefix is `/EFI/debian` (the code
comment at `core.py:1396` states this, and the shipped image confirms it: the only prefix string in the binary is
`/EFI/debian`). dr-state, however, creates and writes exactly one env block, `context.paths.esp_grubenv` =
`esp_dir / "grubenv"` = `/EFI/dr/grubenv` (`paths.py:87`, written by `grub-editenv` at `grub.py:204`/`:214`,
`grub.py:344`/`:348`, `core.py:1499`). On the installed disk the two are different files and only `/EFI/dr/grubenv`
exists — so the observed boot printed `error: file '/EFI/debian/grubenv' not found` (serial line 2293/2294 of run 3), `load_env`
leaves `saved_entry` and `next_entry` unset, `set default="${saved_entry}"` yields an empty default, and GRUB falls
through to its first menu entry.

**Why this was high, not cosmetic.** At the measured code revision, the rollback selector was inert on the signed
chain: (a) `dr-state set-default` wrote `saved_entry` into `/EFI/dr/grubenv`, which that boot never read, so "make
state N the default" did not change what booted; (b) the one-shot path (`next_entry`) was likewise never seen, so a
one-shot rollback silently persisted instead of clearing; (c) `_targets` sorted targets by `state.name` ascending
(`core.py`, `_targets`), so the install state `@os-000001-…` happened to sort first and boot — the default only
"worked" while the oldest state sorted first. A lower-sorting state (sequence `000000`, or a slug sorting before
`install` at equal prefix) could make the system boot a state the operator had not chosen. The **unsigned** chain was
never affected: its `grub-mkimage -p /EFI/dr` prefix (`core.py:1472-1473`) matched `esp_grubenv` exactly, which is why
the offline tests and unsigned VM runs passed.

**Resolution.** The generated menu names the one env block at `/EFI/dr/grubenv` for both chains. Its path is rendered
from `paths.esp_grubenv` relative to the ESP, which is GRUB's root after the signed delegator runs. The registered
offline lane's publication test asserts both command lines and the signed-chain tests still pass. This change did not
include a post-fix Secure Boot VM boot.
## DR-191 — ZFS prune `--dry-run` omits the reasons a skipped victim would be refused

**State:** open · **Severity:** low · **Owner:** rollback · **Links:** scripts/debian-rollback/docs/ZFS-POC-PLAN.md, scripts/debian-rollback/files/usr/local/lib/dr-state/dr_state/core.py, DR-84

**Problem.** ZFS `prune --dry-run` lists retention candidates as `would delete` without reporting that a held checkpoint, other snapshot, child or dependent clone will refuse deletion. The plan's P-42 row requires each skipped victim's reason, while `Storage` intentionally has no blocker-inspection method. (Re-numbered from the L3 branch's own DR-190 by the merge: main had already filed the signed-chain `load_env` defect as DR-190.)
**Wanted.** Provide a read-only ZFS blocker view without changing the storage protocol, or revise that plan decision with evidence.

## DR-192 — Combined ZFS ISO and guest acceptance after the core port

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** DR-84, P-rollback-42, P-rollback-43, P-rollback-44, scripts/debian-rollback/docs/ZFS-POC-PLAN.md, DR-96

**Problem.** The artifact tooling includes the separate ZFS builder (`iso/build-zfs-iso.sh`) and the combined builder (`iso/build-combined-iso.sh`), which carries both installer payloads and selects btrfs or ZFS from `FILESYSTEM` in the resolved config; an absent key selects btrfs. The registered `offline` lane PASS is bound to code head `e01f4da76c31bb1076dd807d7945c01d4f9feadd`: 20 shell test scripts (the 19 existing scripts plus the combined-builder test), 240 unittest cases, and `test-dr-serial: OK`. Its synthetic-base test extracts the combined `/dr` tree and checks both installers, the shared `files/` runtime, ZBM assets, and the `combined` marker. **That sentence is superseded by the Progress lines below**: the combined ISO has since been built from a checksum-verified Debian Live base and both of its branches have installed a disk and booted it media-free, so the acceptance this entry asks for is met (see `docs/REQUIREMENTS.md` §5 and the TIER 1.4/1.7/1.8 reports it names). The older separate ZFS PoC guest run does not establish combined-image acceptance.
**Wanted.** Build the combined ISO from a checksum-verified Debian Live base, install it on the target box with `FILESYSTEM=zfs`, then run P-44 and record the boot, rollback, and no-swap observations. Verify its absent-key btrfs default on a guest as part of that acceptance. This remains the ISO and guest acceptance half of DR-96, so it stays in this row rather than creating a separate row for the combined artifact.

**Progress 2026-12-05 (vbpub-rollback).** All three ISOs are now built from the real, checksum-verified Debian Live base at merged head `7a0101cfe`, and the btrfs one completed an unattended guest install (`DR-AUTOINSTALL-DONE rc=0`, 3 host keys, `FILESYSTEM selected=btrfs`, self-poweroff, exit 0, 0 refusals). The ZBM assets that blocked the ZFS and combined builders now exist and verify (`9910458d…a2198`), and the combined image's absent-key default is proven only as far as `dr-plan`'s own tests — not on a guest. **The acceptance is nevertheless BLOCKED at the booted-system stage by DR-193**, so the install is proven and the post-install checks are not.

## DR-193 — vm-lab guests are on SLIRP user-mode networking, not the Docker network, so a guest cannot reach the estate and boot-time DHCP is not reproducible

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** vm-lab/src/vm_lab (qemu netdev), DR-189, DR-186, DR-192

**Corrected 2026-12-05 18:0xZ — my first write-up of this row was WRONG and is replaced below.** It claimed SLIRP "never answers" DHCP. It does: the same live system on the same SLIRP netdev pulled **239 packages from `deb.debian.org`** during the install, and the install log's own `net.ifnames=0` cmdline is the same one the installed system boots with, so NIC naming is not the difference either.

**What is actually measured.** The QEMU process that `vm_lab start` launches carries `-netdev "user,id=net0,hostfwd=tcp:0.0.0.0:${VM_FWD1_PORT}-:22"` with `-device virtio-net-pci,netdev=net0` — SLIRP user-mode, **no bridge or tap device**. Two consequences, both verified:
1. **A guest can never reach anything on the Docker networks** (including the devcontainer's), and nothing on them can reach a guest except through QEMU's `hostfwd`. A `dnsmasq` placed on `rollback-vm-net` received **zero** DHCP packets, which is the proof the guest is off the bridge — it is not evidence about DHCP working.
2. **Boot-time DHCP is non-deterministic.** At install the live system got a lease; after install the booted system did not — `networking.service` FAILED, cloud-init reported **IPv6 link-local only** (`fec0::/64`, `fe80::/64`), `cloud-init-network.service` started and never finished, the serial console went silent indefinitely, and port 22 never opened. The 2026-12-01 run booted the same image to `multi-user`, so the same nondeterminism is the reason that run passed. **Cause not yet established** — SLIRP's timing versus `dhclient` on a cold boot is a hypothesis, not a finding.

**Wanted (two separate deliverables, do not conflate them).**
- **Harness:** a deterministic guest network path for `vm_lab start` — either a bridge/tap netdev attached to the requested Docker network (which also gives guests access to the estate, useful for acceptance), or an explicit `-net user,dhcpstart=` contract documented as the lab's guarantee. Either way an acceptance boot must be reproducible.
- **Product (operator asked 2026-12-05):** an installed system must reach a console **with no DHCP server present at all**. That is DR-189's original ask and is independent of this row; the installer currently writes `iface eth0 inet dhcp` with no bounded wait (`poc/install-btrfs.sh:483`).
This row should be closed only when a boot with **no** DHCP server still reaches `multi-user` + a console, and a boot **with** one gets a lease — both cases tested.

## DR-194 — The installer cannot install offline: it bootstraps from a live network mirror, so no network means no install

**State:** open · **Severity:** high · **Owner:** rollback · **Links:** poc/install-btrfs.sh (`debootstrap`, `:41`, `:395`), iso/build-iso.sh, PLAN-2026-11-29-install.md, DR-193

**Problem (operator asked 2026-12-05: "our rollback installer should allow installation also when no DHCP/network is available (the vanilla debian does also work)").** It cannot, and this is not a cloud-init question — it is `debootstrap`. `poc/install-btrfs.sh:41` hardcodes `MIRROR=http://deb.debian.org/debian` and `SECURITY_MIRROR=…debian-security`, and `:395` bootstraps the whole base system from that mirror. Measured on the 2026-12-05 acceptance install: **239 package retrievals** over the network, before a single byte reaches the target disk. `MIRROR` is a config key, but changing it only points at a *different* live server; nothing in the ISO can supply a local package set. **With no network the installer does not fail gracefully — it cannot produce a system at all.** This also means every install so far has depended on an unpinned live mirror, which is the same exposure DR-188's cffi defect came from.

**Wanted.** An install path that needs no network, matching the vanilla-Debian behaviour the operator expects: a Debian-installer-style base on the medium (a full mirror or a curated base package set baked into the ISO, e.g. a `debootstrap --make-tarball`/local-`file://` repository), selected explicitly rather than as a silent fallback; the network path stays available and unchanged as the default. The combined image's `FILESYSTEM` key and the config-medium contract must keep working on both paths.

**Why it is not just "point MIRROR elsewhere".** `file://` works for `debootstrap` only when the package set is actually on the medium, and a `trixie` base set is large; the ISO builder currently stages only the `dr` payload and never a package set (`iso/build-iso.sh` overlay list). So this is a builder + installer change, not a config change.

**Note on ordering.** DR-193 (deterministic guest network) is not a prerequisite for this row and should not gate it; this row *removes* the installer's dependence on the network that DR-193 is about.

## DR-195 — `dr-cloud-init-seed-report.service` is in an ordering cycle and is SKIPPED on every boot

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** poc/install-btrfs.sh (`:869-870`, `:882`), DR-193

**Problem (measured 2026-12-05 on the btrfs acceptance boot).** systemd logs, at every boot:
`cloud-final.service: Found ordering cycle on multi-user.target/start` → `dependency on
dr-cloud-init-seed-report.service/start` → `dependency on cloud-final.service/start` → **`Job
dr-cloud-init-seed-report.service/start deleted to break ordering cycle`** → `[SKIP] Ordering cycle found,
skipping dr-cloud-init-seed-report.service`.

**Cause.** The unit is written with `Wants=cloud-final.service` + `After=cloud-final.service`
(`install-btrfs.sh:869-870`) and `WantedBy=multi-user.target`. cloud-final is itself pulled into `multi-user`,
so ordering this unit *after* cloud-final while pulling it *from* multi-user closes the loop, and systemd
resolves it by deleting the unit's start job. **Net effect: the unit never runs, so the one-line console report
it exists to produce never appears on any installed system.** Nobody has ever seen its output.

**Wanted.** Break the cycle without losing the ordering intent — the unit must run after cloud-final *when
cloud-final is in this transaction*, so it should be pulled by something other than `multi-user`
(`WantedBy=cloud-final.service` would be circular too, so a `multi-user.target.wants`-free pull such as
`WantedBy=cloud-config.service` would still be wrong if cloud-config also orders on it). The correct shape needs
a decision, not a guess, and the red test should assert that systemd no longer logs an ordering cycle for this
unit and that its `ExecStart` actually runs.

**Addendum 2026-12-09 (vbpub-rollback), measured — and it changes what "the cycle" means.** The cycle is
**`multi-user.target → dr-cloud-init-seed-report.service → cloud-final.service → multi-user.target`**, and
`cloud-final.service` (read from cloud-init 25.1.4's templates) really is `After=multi-user.target` *and*
pulled by `cloud-init.target`, which the generator symlinks into `multi-user.target.wants/`. So the third edge
of the loop is legitimate upstream behaviour; **our unit is the one that closes it**, by ordering itself after
cloud-final while being pulled from multi-user. Two facts that bound the fix:
- The cycle was logged **even with `cloud-init=disabled`** on the kernel line, so DR-195 is independent of
  cloud-init and must be fixed on its own terms.
- Because cloud-final is `After=multi-user.target`, a once-oneshot ordered after cloud-final can only run
  *after* multi-user has been reached. That is compatible with the 2026-12-04 decision's intent (one console
  line telling an operator cloud-init found no seed) **only if the unit is pulled by cloud-final itself**
  (`WantedBy=cloud-init.target` / `PartOf=` + an explicit `After=cloud-final.service`), never by
  `multi-user.target` — otherwise the loop reappears or the unit waits for an edge that will not exist.
  Prefer a shape that also prints the line when cloud-init never runs at all (the `cloud-init=disabled` and
  no-datasource cases), so an operator is never left with silence.

**Why this matters for the console question.** It is the only unit in the boot designed to *report* on the
console when cloud-init cannot find a seed. That is precisely the situation DR-189 and DR-193 leave an operator
in — a boot that says nothing on the console about why it stopped — and the reporting unit is silently skipped
by a cycle of our own making.

## DR-196 — The ZFS-only image silently drops a config-provided root SSH key

**State:** open · **Severity:** medium · **Owner:** rollback · **Links:** iso/dr-zfs-autoinstall.sh (`:192-193`), iso/dr-plan (`:216`), iso/dr-autoinstall (`:407-410`), DR-189, D45

**Problem (found 2026-12-13 by an independent docs review, verified against the code).** A `dr-install.conf` that
sets `ROOT_SSH_AUTHORIZED_KEY` is **validated and then discarded** on the ZFS-only image. The chain is:
`iso/build-zfs-iso.sh:113` runs `dr-plan --check-config`, which accepts a well-formed key (`iso/dr-plan:82-88`),
and `emit_settings` then emits it in the plan (`iso/dr-plan:216`). But `iso/dr-zfs-autoinstall.sh:192-193`
copies out only `HOSTNAME|SUITE|MIRROR|SECURITY_MIRROR|ROOT_PASSWORD|ROOT_PASSWORD_HASH|REINSTALL`, so the key
never reaches the install. `grep -in ssh iso/dr-zfs-autoinstall.sh` returns **nothing at all** — there is no
refusal, no warning and no console line. The installed ZFS system simply has no root key, and the operator's
only clue is that the login they expected does not work.

**Why it is a defect and not just a gap.** This is the silent-downgrade shape the project rules forbid: a
setting is accepted at build time, passes validation, and is then dropped without a message. The **combined**
image handles the same input correctly — `iso/dr-autoinstall:407-410` refuses a ZFS dispatch whose config sets
the key, and also refuses image-baked keys — so the two images disagree about one config key, and the louder
behaviour is the newer one.

**Wanted.** Decide and then make the ZFS-only path agree with the combined dispatcher: either **refuse** the key
naming it (matching `dr-autoinstall:407-410`), or **consume** it and install it as the target's
`/root/.ssh/authorized_keys` the way the btrfs installer does. Refusing is the smaller change and matches the
shipped contract; consuming it is the better product. Either way the ZFS-only image must never accept a key it
does not deliver.

**Done when:** a config that sets `ROOT_SSH_AUTHORIZED_KEY` and is installed by the ZFS-only image either
(a) produces a `REFUSED` marker naming the key, or (b) yields an installed `/root/.ssh/authorized_keys`
containing it — and a test at the installer boundary pins the chosen path so a silent drop cannot come back.
**Until this lands, `docs/REQUIREMENTS.md` and `docs/INSTALLATION-ARCHITECTURE.md` state the silent drop
explicitly**, so no reader is told the ZFS branch refuses a key it in fact ignores.

## DR-197 — the `r1-vm-real-commit` lane records FAILs against `main` heads that never touch `debian-install-v2`, all at `vbpub-swap-activate.service`

**State: OPEN · **Severity:** medium (a real failure wearing the wrong attribution: it is read as
"this commit broke the lane" when the commit never entered the judged tree) · **Owner:** this
project (rollback / DIV2), NOT the controller-instrumentation audit that measured it.
**Filed:** 2026-12-23, moved here from `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-166 on
operator instruction: the lane is declared in THIS project (`scripts/debian-install-v2/run-gate.toml`
`[lanes.r1-vm-real-commit]`), so its regressions belong in this backlog.

**What is measured.** Between 2026-12-23T12:24Z and 14:00Z the `r1-vm-real-commit` remote lane on
v1001 recorded **20 FAILs and 8 CANCELLED** against a long list of `main` heads, including
`5a939c59a` and `1a2b37f2f` — the first of which is a CONTROLLER-ONLY commit. Every FAIL ends in
the same place:

```
debian_install_v2.actions.ActionError: action failed (1): enable and start swap activation
Job for vbpub-swap-activate.service failed because the control process exited with error code.
  debian_install_v2/actions.py:320: ActionError
```
inside `_configure_swap_activation`, from
`debian_install_v2/tests/test_data_area_vm.py::test_real_*_data_area_on_loop_disk`.

**The attribution half, which is why this was filed at all.** `git show --name-only` on the
failing heads shows **ZERO** `debian-install-v2` lines changed (counted for `5a939c59a` and
`1a2b37f2f`). The lane judges `scripts/debian-install-v2/`, so its verdict says nothing about a
diff that never enters that tree. Reading a FAIL here as "the commit broke the lane" is the
mistake this ticket exists to stop — and it is not hypothetical: it produced 20 red records
against an audit series that could not have caused them.

**What is NOT known, and must not be claimed otherwise.** Whether this is (a) a genuine regression
in the swap-activation path, (b) stale host state on v1001 (a service left behind by an earlier
install), or (c) a fixture problem. This ticket records the observation and the zero-diff check
only. Note the prior evidence: `debian-install-v2-swap-boot-activation-fix` records a **BOOT PROOF
PASSED 2026-12-15** (all 4 swaps ACTIVE, installer-produced, from a real install off disk), so the
last known-good state is proven rather than assumed — which makes a REGRESSION the least likely of
the three and (b) the one to rule out first.

**First diagnostic, before any code change:** run the same lane once on a head that IS
`debian-install-v2`'s last green, and once with the host's swap unit state cleared, and compare.
If both fail identically, the variable is the HOST, not the commit.

**Related:** `r1-vm-real-commit` is declared at `run-gate.toml:168` (`kind = "command"`,
`environment = "bare-host"`, 30 m budget); it is not part of `[lanes.gate]` and nothing else in
that file depends on it passing (`:6-10`). Controller-side context (the zero-diff measurement
method) is `scripts/controller/KNOWN_ISSUES_TODO_BACKLOG.md` CTL-166, retained there as a CLOSED
pointer so the audit trail is not lost.

