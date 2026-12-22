# Design guide: snapshot and rollback for Debian

Historical design and research baseline dated 2026-11-12. The opening status
and work order below predate the implemented M1/M2 work and are not current
status. See [INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md) for
the current implementation and install flows, and [`../TODO.md`](../TODO.md)
for the active work order. Evidence for the original research remains in
[RESEARCH-2026-11.md](RESEARCH-2026-11.md).

## 1. Goal

A user-friendly, safe Debian installation in which a package or kernel upgrade
can be undone by booting an earlier state of the operating system.

The model is a **safety belt for a normal, mutable Debian**: the user keeps
using `apt` as usual, installs packages and kernels, and has a way back into
"the old system" when apt broke the system or its dependencies.

It is not an appliance. TrueNAS ships each release as a complete image that is
unpacked into a new boot environment, and regenerates `/etc` from one
configuration database. Stock Debian has no such database, so that model does
not transfer (section 6).

## 2. Decisions

| # | Decision |
|---|---|
| D1 | Safety belt for a mutable, apt-managed system. Not an image-based or appliance model. |
| D2 | Reuse existing bootloaders and tools. Close gaps and build a usable product from vanilla Debian; do not reinvent. |
| D3 | Targets: remote VPS and rented servers, own bare-metal servers, desktops and laptops. |
| D4 | UEFI only. BIOS boot is dropped. |
| D5 | Failed boot: first a manual choice in the boot menu. Automatic fallback is planned as a later phase. |
| D6 | Booting an earlier state also brings back the earlier `/etc`. Accepted. |
| D7 | New installs only. No conversion of existing ext4 hosts. |
| D8 | Delivery: both an install medium and a cloud image. |
| D9 | Must work with the stable kernel and the backports kernel. Start on Debian 13 (trixie). If 13 makes it hard, targeting Debian 14 (forky, currently testing) and later is acceptable. |
| D10 | Disk encryption is nice to have. Secure Boot must be considered and is needed for desktops, not for cloud VPS. |
| D11 | Root on ZFS is acceptable even though cgroup v2 IO and memory limits do not apply to ZFS: production services and the repository can live on btrfs or ext4 on the same host. |
| D12 | The ZFS cache (ARC) should adapt to the host's memory demand, not be capped hard. Hosts run memory-overcommitted with about twice RAM as swap, plus zswap; the target is low memory pressure (PSI), and the OOM killer is not expected to act. |
| D13 | A mirrored (RAID1) root pool is nice to have, not needed now. |
| D14 | The filesystem (btrfs or ZFS) is **not decided**. It is decided after the experiments in [EXPERIMENTS.md](EXPERIMENTS.md). |
| D15 | The VM launcher in `truenas/unchained/tcg_vm.py` becomes a general tool in its own directory and stops being TrueNAS-specific (section 9). |
| D16 | Historical 2026-11-18 scheduling rule: keep planning until a host is free. Superseded by D21, which makes r1002 and v1001 available for this work without another approval request. |
| D17 | VM files (decided 2026-11-17, estate rule in AGENTS.md "Directory conventions and VM files"): project VMs in `<project>/vm-lab/`, ISOs in `downloads/iso/`, shared qemu base images in `downloads/vm-images/`. Raw disks on btrfs, per-VM disks as reflink copies of a base, zstd compression (storage is scarce; the random-write concern is kept in mdt-cockpit `BTRFS-COW-OPTIONS.md` 4.6, no benchmark yet). Run disks use `cache=unsafe`, **including the rollback experiments**: the host page cache survives a killed QEMU, so a hard power cut of the guest stays testable; a host crash is out of scope. |
| D18 | Operator 2026-11-18: outside the snapshot by default are `/home`, `/root`, `/srv`, `/var/www`, `/var/lib/docker`, `/var/lib/containers`, `/var/log`, `/var/lib/postgresql`, `/var/lib/mysql`. `/opt` is inside by default (it usually holds software that must match the OS state; opt-out per host in the install config). `/etc` stays inside: boot and system configuration (systemd units and slices, apt configuration) changes together with apt install/remove and must roll back with it. `/usr/local` stays outside (not asked, left as in this section). |
| D19 | Operator 2026-11-18: evaluate by hand first (PoC matrix: btrfs with snapper and GRUB, btrfs with systemd-boot, ZFS boot environments with ZFSBootMenu or GRUB); `debian-install-v2` stays separate (documented handoff point only). The original controller scheduling and host-lease sequence in this decision was superseded on 2026-11-20; see D21. |
| D20 | Operator 2026-11-20: M2 will have separate build-time Debian Live ISO variants for target-disk GRUB and systemd-boot. The Debian Live environment continues to boot through the base ISO's GRUB path in both variants. |
| D21 | Operator 2026-11-20: complete the systemd-boot PoC first and continue with the ZFS PoC later. r1002 and v1001 are available for project VMs without another approval request. Codex owns this work while Claude and its project controller/subcontroller are unavailable. |
| D22 | Historical ZFS checkpoint design. **Superseded by D28.** |
| D23 | Operator 2026-11-23: with the systemd-boot PoC complete, make ZFSBootMenu the first ZFS variant. Keep ZFS with restricted GRUB as a later comparison only if the ZFSBootMenu guest report leaves a specific question open. |
| D24 | Codex design choice for the first ZFS system-acceptance guest (subject to proof): use the current Debian 13/ZFSBootMenu 3.1 compatibility line (`openzfs-2.3-linux`), a 512 MiB ESP plus one pool partition, no target swap, 64 GiB disk, and 2048 MiB RAM for installed-system boot and recovery. Boot ZBM through the ESP fallback path without requiring writable NVRAM; measure the pinned EFI asset and keep three identical copies plus at least 128 MiB ESP free. Record the displayed countdown. `prune` defaults to the initial install plus two checkpoints, and pool capacity derives from measured BE `REFER`, persistent-data budget, and update/metadata reserve. ZFS reinstall safety has its own fail-closed signature guard with `REINSTALL=yes` as the explicit override. Retention default superseded by DR-85. |
| D25 | Operator 2026-11-24: keep the current TCG Live install at 3072 MiB, then test installed-system boot and recovery at 2048 MiB. The install RAM is a test setting, not a claimed 3 GiB minimum. Add a separate later 1–2 GiB usefulness experiment comparing no swap, ZRAM, and Zswap backed by a dedicated swap partition outside the ZFS pool; keep the current no-swap layout/default until that experiment reports evidence. **Superseded in part (2026-12-13):** the ZFS install measured 2048 MiB as a clean REFUSAL and 4096 MiB as a PASS, neither of them at 3072, so the 3072 figure above is a superseded run setting rather than a proven floor; the current requirement and its measured cause are stated in [REQUIREMENTS.md](REQUIREMENTS.md) §3, and the 1–2 GiB experiment this row asks for is `PLAN-2026-12-13.md` Phase 2 in the controller's session directory. |
| D26 | F11: stdlib Python, one CLI, runtime outside the OS states, versioned global formats (Q1). |
| D27 | **GRUB is the Secure Boot path, and systemd-boot has no signed chain here** (rewritten 2026-12-14; the earlier text said the opposite). `install-btrfs.sh --secure-boot` installs Debian's signed chain: `shim` as the first stage and its signed GRUB second (`poc/install-btrfs.sh:386-391`), recording `signed-shim` in `/etc/dr-boot-chain`; without the flag the chain is the unsigned `grub-mkimage` image, recorded `os`. The installer **refuses** `--secure-boot --bootloader systemd-boot` by name — "this installer has no signed systemd-boot chain" (`:212-219`) — and `build-iso.sh`/`build-combined-iso.sh` refuse it identically before writing anything. **Why the refusal rather than a fallback**: Debian does ship `systemd-boot-efi-amd64-signed`, but it would be the input of a different chain this product does not build, so the bootloader stays a decision the caller makes and never one the script picks. Secure Boot is first class on GRUB; "SB must be considered … needed for desktops" (D10) is met on the GRUB target. DR-108 (the reversed premise) is superseded, not revived. |
| D28 | ZFS checkpoint = native snapshot; BE by clone/promote on rollback; name = state ID; supersedes D22 (Q4, M7). |
| D29 | test images: commands via QGA or SSH; serial for boot observation; product agent-free (Q6, F2). |
| D30 | counter floor = max(counter, names, sidecars) (Q3, M6). |
| D31 | legacy `@os-0001`/`.conf` compatibility deleted; foreign `@os-*` unmanaged (Q2, H1). |
| D32 | loader contracts verified against the real loader (bootctl parser or loader boot), never only our own reading (H3; rewords the 2026-11-18 guest-only rule). |
| D33 | TODO.md is the only status page (M11). |
| D34 | No automatic retention yet (operator 2026-11-24); `prune` stays manual with a `check` warning; revisit after the P-rollback-40 ESP-exhaustion evidence; source DESIGN-CORE-SPLIT D34. |
| D35 | Operator 2026-11-30: no user may log in over SSH with a password, on every install, with or without a key. The installer writes `/etc/ssh/sshd_config.d/00-dr-no-password.conf` (`PasswordAuthentication no`, `KbdInteractiveAuthentication no`) and leaves `PermitRootLogin` at Debian's default, which admits key login. Console and serial logins are unchanged. The rule holds for global settings only: a `Match` block added later in any `sshd` config file, or a drop-in whose name sorts before `00-`, can turn SSH password login back on for what it matches; `sshd -T` shows the result (DR-150 files the hardened reader). |
| D36 | The install authorises **one** OpenSSH public key for root, from the install config (`ROOT_SSH_AUTHORIZED_KEY`) or `install-btrfs.sh --root-ssh-authorized-key` (NoCloud seed: `build-seed.sh --root-ssh-authorized-key-file`), written to the data subvolume mounted at `/root`. Without one, nothing is created and the install says SSH login is impossible. |
| D37 | The installer prints the target's host public keys as `DR-AUTOINSTALL-HOSTKEY <type> <base64>` console markers, and `iso/dr-parse-hostkeys` turns them into pins. A serial log of an unattended ISO install prefixes every installer line with the journal console prefix `[ <seconds>] dr-autoinstall[<pid>]: `, which the parser accepts (exactly one, in front of the bare line); any other text in front of or behind the line is refused. Before the DR-159 fix, SOURCE INSPECTION INDICATES the NoCloud builder also supplied cloud-init a second stream: the builder's `tee` inherited cloud-init's redirected stdout, and cloud-init's output `tee` inherited the `cloud-init-main.service.tmpl` process's `journal+console`, so the console could carry a `cloud-init[...]`-prefixed copy. No serial log retained that copy, so its runtime occurrence is UNOBSERVED, not zero. The fixed NoCloud path writes one bare marker copy to `/dev/ttyS0` and one to `/var/log/dr-build.log`, sends its inherited stdout to `/dev/null`, waits up to five seconds for that writer's final status, and makes an unwritable or incomplete trace a non-zero build result; a `cloud-init[...]` prefix therefore remains refused. Only the parsed pins are stored with a base; the raw install/serial log is not a base's record, and no root password or hash is written to it any more (D38, DR-146). |
| D38 | Operator 2026-11-30 (refined after the series review): the ISO build chooses what the image ships for root access, and the build writes a document saying what it chose. `build-iso.sh --root-ssh-keys FILE` bakes `authorized_keys`-style root keys in (or none), staged as `/dr/root-authorized-keys`; `--root-password first-boot|fixed` (default `first-boot`) stages `/dr/root-password-mode`, and a `fixed` build generates a 12-character `A-Z0-9` password, hashes it with `openssl passwd -6 -stdin`, and stages only the hash as `/dr/root-password-hash` while the plaintext goes to `<OUT>.credentials.md` (`0600`, atomic, path printed) and nowhere else. `install-btrfs.sh --root-ssh-authorized-key` is repeatable and gains `--root-password-first-boot`; `dr-autoinstall` reports `DR-AUTOINSTALL-ROOT-PASSWORD source=config|fixed|first-boot` instead of logging a generated password. There is no "no password" image. The accepted key types gain `ecdsa-sha2-nistp384` and `ecdsa-sha2-nistp521`. **A `first-boot` image makes and shows a new password on every boot until the first interactive root login**, which removes the shown password and the first-boot flag, so a rollback to a state from before that login makes a new password. The password is printed on **both** consoles (`console=tty0 console=ttyS0,115200`): a serial capture of the first boot holds it, and the operator runs `passwd` after the first login. The display is only supported on **trixie** (util-linux 2.41 reads `/run/issue.d`), so a first-boot install for any other suite is refused by name. |
| D39 | The ISO is a credential when it embeds a secret. One decision in `iso/build-iso.sh` counts the payloads: `--root-password fixed` (it stages `/dr/root-password-hash`) and any `--config` (embedded as `/dr/dr-install.conf` without being inspected, so it may set `ROOT_PASSWORD` in clear text); baked root SSH keys are public keys and do not count. Every build writes the ISO into a fresh `0700` directory in `--out`'s own directory (so the final move is a rename); only a build that embeds a secret runs the writer under `umask 077` and creates the image `0600`, and it reads the mode back and refuses a filesystem that did not apply it (the read-back does not turn a writer that ignored the umask into a refused build: the `0700` directory covers the write and the `chmod` repairs the finished file); the credentials document then says `ISO is a credential: yes (<reasons>), file mode 0600`, followed by the sentence that a copy does not keep the file mode, or `ISO is a credential: no (no password hash and no install config embedded)`. A build without a secret keeps the caller's umask. A later secret payload (DR-148's API key option) must set that same decision (DR-156). |
| D40 | (a) A build to the same `--out` REPLACES the earlier credentials document, a `fixed` password record included; operator decision 2026-11-30, kept simple on purpose: no refusal, no override flag, no automatic copy, and the documents tell the user to save a `fixed` root password elsewhere before any rebuild (and that for an already-installed machine the replaced document was its only record; the old document is removed just before the new ISO is moved into place, so a build that fails in those two final moves can lose it too). (b) A base ISO whose root already carries `/dr` is REFUSED instead of cleaned or stripped: the build cannot know what else an earlier build left in that tree (`root-authorized-keys`, `dr-install.conf`, a hash, anything a later version stages), and xorriso's `-map` merge would ship every member the new staging tree does not overwrite under a document that describes only the new payload. The refusal reads the base's ROOT listing and matches the name `dr` exactly, whatever the entry is. It fails closed: a listing that fails, or that does not name `/boot`, refuses the build. (c) DR-160: `iso/build-cidata.sh` uses the `0600` mechanism of D39 for EVERY image, unconditionally, because every CIDATA image carries the install config (a clear-text password included). |
| D41 | A medium that announces itself as the config medium is **used or the install is refused, and only one may announce it** (2026-11-30, rollback controller default; the operator was told that two media and an empty config are refused and has not answered; series review findings B1, X2, X4). `dr-autoinstall` matches the label `cidata` in any letter case but exactly, after stripping leading and trailing blanks (a vfat label may be padded, and `lsblk -r` writes those as the four characters `\x20` and a tab as `\x09`); a label that only contains it, such as `CIDATA2`, `xcidata` or `CI DATA`, is not the medium. A medium so labelled that cannot be mounted, or that has no top-level regular `dr-install.conf`, refuses the install with a message naming the medium and what to do instead of silently skipping it in favour of the ISO-embedded or URL config. The skipped fallback was the defect: the operator's `TARGET_DISK`, root password and SSH key were lost and the embedded config could name another disk. A cloud-init NoCloud seed carries the same label and no `dr-install.conf`, so it refuses the install too and must be removed; an old disk with that label refuses it as well when it has no top-level file, and one that still holds that file IS USED, however old, when it is the only labelled medium. **Exactly one** device may carry the label: with two or more the install is refused *before anything is mounted*, and the refusal names every one of them and says to leave exactly one attached; a hybrid image that shows the label on the disk and on its partition therefore counts as two (documented, not special-cased). Reason: nothing can tell the operator's stick from an old disk or a seed, and the old rule (whichever device name sorted first, with a warning) let an old disk on `sda`/`nvme0` outrank the operator's stick, whose warning scrolls by. `udevadm settle --timeout=30` runs first, and it only waits for device events the kernel has already queued: a stick that appears after the single listing is NOT seen, because media are listed once there and are not listed again before the later plan (DR-174). Every refusal after a successful mount unmounts the medium first, so a rerun with the same stick does not fail as `EBUSY` and blame the mount. Rejected: keeping first-by-name with a warning; matching only the upper-case spelling (a stick written `cidata` was skipped); a `gsub` that strips inner blanks too (`CI DATA` would match); falling back on an unmountable medium (the point of the rule is that the operator's settings win). |
| D42 | A config that **sets nothing** is refused, by `--check-config` too (2026-11-30, rollback controller default; the operator was told that two media and an empty config are refused and has not answered; series review finding X1). `dr-plan` refuses when no known key has a non-empty value: an empty file, one holding only comments and blank lines, or one holding only keys such as `TARGET_DISK=`. Such a file passes every other rule, and on a one-disk host it then installs unattended with none of the operator's settings and no typed confirmation, replacing the embedded config: no target, no password, no key. A zero-length `dr-install.conf` on a FAT stick pulled early is the realistic cause. The rule lives in `dr-plan` alone, so the install, both media/flash builds (`--check-config`) and any future caller share one check; `--no-config` is unchanged. An empty value still reads as "unset" for every key where the settings are used (`ROOT_PASSWORD=` is not a password and changes nothing), so `TARGET_DISK=` plus `HOSTNAME=h1` still installs; only a config with no non-empty known key at all is refused. Rejected: refusing every empty value (it would break `ROOT_PASSWORD=` meaning "no password"); duplicating the rule in `build-iso.sh` and `build-cidata.sh` (two copies, and a medium-carried config still reaches the installer). |
| D43 | The typed confirmation of a no-config install works on the console the kernel actually uses (2026-12-01, rollback controller default, from the 2026-12-01 guest run in [RESULTS-VM-ISO-2026-12-01.md](RESULTS-VM-ISO-2026-12-01.md)). `/dev/console` is the console named LAST on the boot line, and a getty for that same line reads what is typed too: in the guest run `serial-getty@ttyS0` echoed `RS vda` out of the typed `ERASE vda`, the installer read no matching answer, refused after 120 s, and nothing was erased, so the question could not be answered at all. The installer now stops that console's getty while it asks and brings it back in every outcome (right answer, wrong answer, nothing typed, end of file): `systemctl mask --runtime --now <unit>` before the question is written (one call, it stops a running getty and keeps a later start from happening), `stty sane` on the console with its status ignored (a getty stopped while it reads a login name can leave the line in raw mode, where Enter never ends `read`; read from code, not observed, and only when the mask was attempted), then the prompt and the `read`, then `systemctl unmask --runtime` and `systemctl start --no-block`, and only then the comparison and the refusal. The getty is chosen from the kernel's `console/active` list: `tty<digits>` maps to `getty@tty1.service` (each virtual console has its own `getty@ttyN`; `tty1` is the one `console=tty0` normally names as the foreground console, and for `console=tty2` this stops `getty@tty1` instead (ending any login there) and leaves a getty on `tty2`, if one was started, reading the answer), any other name N to `serial-getty@N.service`; an unreadable or empty list says so and touches no getty while still asking. It does this only when the unit `iso/config-hook` writes for the unattended entry sets `DR_AUTOINSTALL_UNIT=1`: exactly that value, so `0`, `yes` and unset are a run by hand. An unattended run therefore also ends a login someone already has open on that console (read from code; observed in the 2026-12-01 guest run of [RESULTS-VM-CONFIRM-2026-12-01.md](RESULTS-VM-CONFIRM-2026-12-01.md), case R3c). That run also answered the question at the boot entry (R1, R4), got the login prompt back after a right, a wrong and a missing answer (R1-R3), and answered the cursor queries the guest sent to it at once, from its own end of the local socket, in R4 only (R1-R3 got no replies); still unobserved there: a killed installer or a failed restore leaving the prompt off, a monitor console, and a slow real serial line. **A run by hand asks on its own terminal** (`CONFIRM_TTY=/dev/tty`, again a plain assignment) and reads the answer there, and it refuses before the question when that terminal cannot be opened for reading and writing (a service, or ssh without a tty), naming the target and telling the operator to run the installer from a terminal: it does not fall back to the console. Reason: in the same guest run the command started under `sudo`, from a serial login, ran on its own pseudo-terminal (`/dev/pts/0`) while the installer read the serial console, and the typed answer was not received (refused at the timeout, nothing written; R3b with a wrong answer and R3d with the right one). That `sudo`'s relay took the typed line is INFERRED, not observed: nothing recorded which consumer took the characters. Only `sudo` from a serial login was tried, on the code before this change, so a hand run from another terminal (a monitor included) is untested. Because that fix came after the run it is not proven in a guest. A failing systemctl call is reported with `say` and never changes the decision, the prompt, the marker, the timeout and the refusal are unchanged, and there is no `trap` (the mask is runtime-only, so a killed installer, or a restore whose `unmask`/`start` fails, leaves the console's login prompt off until the next boot). Rejected: a single early stop before the installer starts (the getty can start later, after it, and then reads the answer again, which is what happened in the guest run); refusing every no-config install (removes the last way to install on a one-disk host without preparing a config); asking on the monitor as well (it needs a second prompt and a second read with the same timeout and accepted answer; filed in the backlog, not built); keeping the console read for a run by hand and only documenting that the typed line may go to `sudo`'s relay instead (that leaves the typed line unanswered on the hand run the guest run tried, and the fix is one device choice, not a new flow). |
| D44 | **One CIDATA medium carries the install config and cloud-init's seed** (2026-12-04, rollback controller default). The installed system carries `cloud-init` (never `cloud-initramfs-growroot`: the root's size is this installer's and later `debian-install-v2`'s decision), so its first boot reads a NoCloud seed from a stick, and the operator must not have to prepare two sticks for one install. `iso/build-cidata.sh` therefore gains optional `--user-data FILE` and `--meta-data FILE`, imaged byte for byte under cloud-init's own names at the medium's TOP LEVEL beside `dr-install.conf`. The medium is ISO9660 (Rock Ridge) so that no root and no mount are needed to build it, and that is also the only form cloud-init reads: `dr-autoinstall` mounts any device labelled `cidata` read-only whatever its filesystem, but cloud-init's NoCloud datasource reads only a vfat or ISO9660 volume, so the same label on a btrfs or ext4 stick is an install config cloud-init skips silently (DR-184). `--config` stays REQUIRED: the medium is an install config first, and a medium carrying only a seed is refused by `dr-autoinstall`, whose message now names both causes (a cloud-init-only seed is not an install config, and the operator's own stick lost its config). Both seed names or neither: cloud-init reads both, so half a seed cannot run on a first boot. Each seed path is refused BY NAME when it is missing, a symlink, not a regular file or not readable — a seed may hold a password hash or a provider token, so it is a credential exactly like the config, and every image stays `0600` unconditionally (DR-160). NOTHING in the seed is validated: `dr-plan --check-config` reads `dr-install.conf` only and cloud-init is the seed's only reader, so a build that grew a rule of its own could refuse a good seed, or half-check a bad one and certify it. The installed system's identity is NOT the seed's: `poc/install-btrfs.sh` bakes `/etc/cloud/cloud.cfg.d/99-dr.cfg` with `ssh_deletekeys: false`, `ssh_pwauth: false`, `disable_root: true`, a named/locked/`bash` default user, `datasource_list: [ NoCloud, None ]`, `growpart: {mode: off}`, `resize_rootfs: false` and `manual_cache_clean: true`, so a seedless boot is inert and a seed cannot undo the installer's SSH decisions (DR-154). `dr-cloud-init-seed-report` prints ONE console line per boot and separates three states — the datasource it used, "no seed found" (cloud-init searched and recorded none), and "recorded no datasource yet" (still running or not started) — from the installer's own oneshot rather than cloud-init's per-version journal wording, and it never touches the first-boot password flag. `iso/examples/no-cloud-{user,meta}-data` are the copy-ready pair, and their guard covers `bootcmd` and `runcmd` ONLY. Those are two separate STAGES, and cloud-init renders the whole `runcmd` list into ONE `/bin/sh` script (`util.shellify`; `cc_scripts_user` then runs that one script through `runparts`, which catches a failing script and keeps going, so nothing else aborts the list). Within that one script a STRING entry is written literally and shares the outer shell, so its `exit 1` aborts every later STRING entry; a LIST entry (`- [ sh, -c, "..." ]`) is written as `'sh' '-c' '<the string>'`, one line that runs as its OWN process, so its `exit 1` ends only itself and a guard placed earlier cannot reach it. The example therefore ships `runcmd` as a list of STRING entries whose FIRST entry is the bare guard line, and shows the list-form shape with the guard repeated inside its own string, so the unsafe form is never presented as safe; any other top-level key (`write_files`, `packages`, `users`, `mounts`, ...) is run by cloud-init's own module on ANY machine the stick is attached to, before or regardless of that stage, which is why the pair carries nothing else. Its predicate is `test -f /etc/cloud/cloud.cfg.d/99-dr.cfg`, the file `poc/install-btrfs.sh` bakes into the root filesystem: present only on a system this product installed, READABLE when `bootcmd` runs (cloud-init-local, before `local-fs.target` mounts anything), and untouched by `cloud-init clean`; it lives in the root filesystem, which is the OS state subvolume, so a rollback restores it with the state it belongs to. `/.top/.dr-state/format` — dr-state's control marker on the top-level btrfs subvolume — is the STRONGER identity check but cannot be the predicate: `/.top` only becomes a MOUNT at `local-fs.target`, so from `bootcmd` that path resolves inside the root filesystem and finds nothing. The live image carries no `/etc/cloud` at all (its root is the stock live squashfs with only `files/`, one config hook and `grub.cfg` added), so nothing there reads a seed, and the guard would refuse there anyway. That is checked as two separate facts on the two surfaces each is true of: no member of the image's ISO tree is named after cloud-init (which covers what this build adds and every separate file the base ships), and the live root's own package record `/live/filesystem.packages` lists no cloud-init package (where a cloud-init installed in the live root would appear). Neither check looks inside the squashfs, so a file there whose name says nothing about cloud-init is invisible to both, and is left to the installed target. Debian's own packaged `/etc/cloud/cloud.cfg` already names its default user `debian`, with `lock_passwd: True`, `shell: /bin/bash`, `gecos: Debian`, the nine Debian `groups` and `sudo: ["ALL=(ALL) NOPASSWD:ALL"]`; the shipped `system_info.default_user` restates the first three and sets nothing else, so the gecos and the sudo rule survive exactly as Debian wrote them — the gecos is `Debian`, and the rule's value is `ALL=(ALL) NOPASSWD:ALL`. The decision on that is made (operator, 2026-12-04): this install adheres to Debian's own cloud-image defaults, so the shipped block keeps inheriting Debian's `sudo: ["ALL=(ALL) NOPASSWD:ALL"]` — no `sudo: false`, no rule of ours — and a later divergence is `debian-install-v2`'s own decision. What is NOT settled is which ACCOUNT that rule lands against on a first boot: `write_sudo_rules` builds each line as `<the account being created> <rule>` and writes `/etc/sudoers.d/90-cloud-init-users`, and the account being created is Debian's own `debian`, so the source reading is that the rule names `debian` — but that file has never been read on a booted target, so the account it really names (and whether a locked-password `debian` has passwordless sudo) is unproven; DR-183 is parked for that one observation, and nothing here is changed for it. They are documentation; no build stages them. Rejected: a single `--seed DIR` option (two explicit paths follow the repo path rule and name each credential); validating the seed with `dr-plan` (cloud-init's format is not this product's to judge); leaving `manual_cache_clean` at its default `false` (v2's stage2 runs `cloud-init clean`, so a retained local stick would otherwise never be re-read on a plain reboot — v2's NoCloud-replay note expects the opposite); using `/etc/dr-state.conf` as the guard (DR-86 removes it in favour of the ESP marker, and a rolled-back state carries its own copy); staging the seed example in the ISO payload (the image must carry nothing of debian-install-v2). |
| D45 | **An installed system's boot is bounded when the NIC gets no DHCP answer** (DR-189, merged `f6c231b32` for btrfs and `3d7129111` for ZFS, proven on installed disks 2026-12-09 and 2026-12-12). Before this, `networking.service` waited for `ifup eth0` with no bound, so a host whose NIC received no answer never reached a login. The whole fix is five numbers, and they are one budget, not five independent settings: **`dhclient` `timeout 15;` and `retry 15;`** in `/etc/dhcp/dhclient.conf` (`dhcp_window=15`), **`WAIT_ONLINE_TIMEOUT=5`** in `/etc/default/networking` (`wait_online_timeout=5`), **`TimeoutStartSec=20s`** on `networking.service` (`networking_margin=5`, `networking_timeout=$((dhcp_window + networking_margin))`) with `TimeoutStopSec=2s`, **`ifupdown-wait-online.service` enabled and ordered `After=networking.service`**, and **`TimeoutStartSec=12s`** on `cloud-init-network.service`. The btrfs installer writes them in `install_network_boot_policy` (`poc/install-btrfs.sh`), the ZFS installer in `install_zfs_network_boot_policy` (`poc/install-zfs.sh`); both are one managed block with `# BEGIN`/`# END` markers, so a rerun replaces its own lines and never the package's other directives (hostname, request, route). **Four of the five numbers are on both images; the fifth is btrfs-only.** `cloud-init`'s `TimeoutStartSec=12s` is written by `install_cloud_init_identity`, also in `poc/install-btrfs.sh`, because the ZFS debootstrap installs no cloud-init at all (`grep -c cloud-init poc/install-zfs.sh` = 0), so the ZFS target has no `cloud-init-network.service` to bound and the fifth number has nothing to apply to. **Why 15 and not 30**: the client's window has to expire *inside* the service's bound, or systemd kills `ifup` mid-negotiation and the interface is left half-configured; 15 s is a common DHCP server's own first retry interval, and 20 s leaves 5 s for ifupdown to notice the client gave up and for the provider's five `ifquery` polls. **The two later bounds do not stack**: `networking.service`'s cap runs first, and after it completes (success OR failure) the `WAIT_ONLINE_TIMEOUT` poll and the `cloud-init-network` timer can overlap, so the nominal foreground budget is about `20 + max(5, 12) ≈ 32 s` **on the btrfs image**, stated in `poc/install-btrfs.sh` beside the cloud-init dropin; **the ZFS image's budget is `20 s` plus its 5 s poll, because it has no cloud-init term**. `After=` waits for **completion, not success**, which is why the provider checks `ifquery --state` rather than assuming the interface came up. There is deliberately **no retry after the bound is hit**: the boot proceeds without an address, which is the outcome a host with no DHCP on its segment needs. **Interface ownership is part of the decision**: the btrfs target boots with `net.ifnames=0` so the NIC is always `eth0`, while a ZFS target keeps the firmware's name (the acceptance run's was `enp0s2`, derived from its IPv4 default route); both must be declared `auto` (not `allow-hotplug`), because a hotplug unit launches a second, **unbounded** `ifup` that no service timeout bounds. The ZFS installer therefore REFUSES to proceed unless `/etc/network/interfaces` declares the kernel's own name `auto` (`the target /…/interfaces does not declare <iface> as auto; networking.service cannot bound the DHCP wait`), which is what turns "the timeout exists" into "the timeout applies". **Measured**: with no DHCP answer, the installed disk reached a console login with an empty address and `Result=success`, and `networking.service` reached `active` **0.117 s** (TIER 1.7) and **0.133 s** (TIER 1.8) after it started (`EXECPRE`→`ACTIVE` monotonic timestamps on the guest) — the client gives up long before the service bound, so 20 s is a ceiling and not a fixed delay. Rejected: an unbounded `ifup` with a DNS-only fallback (it never reaches a login when there is no answer at all); a `nft`/firewall-level DHCP block as the **test** fixture (ISC dhclient uses `AF_PACKET` raw sockets, so an `nft` OUTPUT drop silently proves nothing — the fixture drops at the device layer with `tc`, which is why it is documented in `vm-lab/KNOWN_ISSUES_TODO_BACKLOG.md` as VML-BL-35); asking the operator to disable DHCP on a NIC that has no server (they cannot, the NIC is enumerated by the firmware). |
| D46 | **A live entry sizes the RAM-backed overlay at 75 %, not live-boot's 50 % default** (2026-12-13, rollback; the measured 2 GiB ZFS install). `live-boot` mounts the copy-on-write upperdir on a tmpfs whose `size` is `${OVERLAY_SIZE:-50%}` of RAM, computed **at mount time** (`/usr/lib/live/boot/9990-overlay.sh:306,311`; the parameter is parsed at `9990-cmdline-old:172-174`). The ZFS installer builds OpenZFS through DKMS **inside** that overlay, so the link of `zfs.ko` has to fit in it. At 2048 MiB the default ceiling is 983 MiB, and the link was measured failing with 113 MiB still free at 871/983 used — the 4096 MiB requirement was this ceiling, not ZFS itself. Both ZFS-capable builders therefore pass `overlay-size=75%` on **every** live entry (`iso/build-zfs-iso.sh`, `iso/build-combined-iso.sh`), and each builder test asserts the parameter is on exactly the live entries. **Why 75 and not an absolute size**: an absolute value would cap a large host's overlay below what it could afford, while a percentage scales with the RAM the host actually has and still leaves a quarter of it for the kernel, initramfs and the installer's own work. **Why a boot parameter and not swap**: a swap device does not raise a tmpfs `size=` account limit (`man 5 tmpfs`: `size=` is "an upper limit on the size of the filesystem"), so no amount of paging moves that ceiling; and the ZFS installer `sgdisk --zap-all`s the target and writes only ESP plus the pool (D24), so there is no target swap partition to page to. A swap device outside the overlay remains a reasonable **host** setting for a small installer host, but it is not the fix and no installer code was added for it. Rejected: keeping 50 % and documenting 4096 MiB as a hard requirement (the operator's goal is a 2 GiB host); mounting the overlay on disk (structurally better — installer memory stops depending on guest RAM — but a larger change to the boot flow, still open as the contingency); an absolute `overlay-size=` (above). |

## 3. What "the operating system" means here

The snapshot must contain exactly what a package upgrade changes, and nothing
the user would lose by going back.

| Inside the rolled-back state | Outside (never rolled back) |
|---|---|
| `/usr`, `/bin`, `/lib`, `/sbin` | `/home`, `/root` |
| `/etc` (decision D6), `/opt` (D18) | `/srv`, `/var/www`, `/usr/local` |
| `/var/lib/dpkg`, `/var/lib/apt`, `/var/cache/apt` | `/var/log` (so the log of the failed boot survives) |
| the kernel, initramfs and modules that belong to that state | service data (D18): `/var/lib/docker`, `/var/lib/containers`, `/var/lib/postgresql`, `/var/lib/mysql`, game-server data, VM images |
| the rest of `/var/lib` not listed on the right | |
| | swap |

Rules that follow from this:

- **The package database travels with the OS.** If `/usr` goes back and
  `/var/lib/dpkg` does not, dpkg believes packages are installed whose files
  are gone. openSUSE moved its package database into `/usr` for this reason.
- **Each state boots its own kernel.** A snapshot whose `/lib/modules` does not
  match the kernel the bootloader loads does not boot. This is the central
  boot-design constraint (section 5).
- **Service data moves forward only.** When a package upgrade migrates data on
  disk (a database major upgrade, a container engine upgrade), rolling the OS
  back leaves old binaries facing new data. No filesystem solves this and
  neither openSUSE nor Fedora nor TrueNAS does. The product states this
  plainly, keeps such data on separate volumes, and can warn when a data volume
  was written by a newer OS state than the one being booted. A pre-upgrade
  snapshot of the data volumes may be offered as a recovery point; it is never
  rolled back automatically, because that would silently drop data written
  since.
- **Identity survives.** Machine ID, SSH host keys and the journal must not
  change when an earlier state is booted. TrueNAS copies host ID and machine ID
  across explicitly.

Known consequence of D6: a configuration edit, or a user added to
`/etc/passwd`, after the snapshot is absent in the earlier state. It is not
lost: it remains in the abandoned state and can be copied out.

## 4. Phases

| Phase | Content |
|---|---|
| 1 | Layout at install time; snapshot before every apt run; boot menu lists earlier states; a command to make an earlier state permanent; pruning of old states |
| 2 | Automatic fallback: a new state boots on probation and becomes the default only after a health check passes |
| Later, optional | Upgrade inside a clone and reboot into it (the running system is untouched until reboot); mirrored root pool; disk encryption |

## 5. The two candidate designs

Both use the same layout idea from section 3 and the same delivery pipeline
(section 8). They differ in filesystem and in how an earlier state is booted.

### 5.1 Candidate B: btrfs with snapper

- Root is a btrfs subvolume; the "outside" paths of section 3 are separate
  subvolumes, so a snapshot of root does not contain them. Database and VM
  image directories are created with copy-on-write disabled.
- Snapshots before and after each apt run come from Debian's packaged
  `snapper`, which already ships the apt hook (`/etc/apt/apt.conf.d/80snapper`).
- Rollback follows the openSUSE model: `snapper rollback` makes a writable copy
  of the chosen snapshot the default subvolume.

Gaps in Debian that this project must close:

| Gap | Note |
|---|---|
| The Debian installer creates only one subvolume, `@rootfs` | Our installer creates the layout |
| `grub-btrfs` (one boot-menu entry per snapshot) is not packaged in Debian | Package it, or write a small generator of our own |
| No support in Debian's initramfs-tools for booting a read-only snapshot with a writable overlay | The existing helper covers mkinitcpio and dracut only. Alternative: boot a writable copy of the snapshot instead |
| Debian's snapper is three minor versions behind upstream (0.10.6 against 0.13.2) | Check whether anything needed is missing |

Bootloader choices under UEFI (decision D4):

| Bootloader | Each state's kernel | Phase 2 | Secure Boot |
|---|---|---|---|
| GRUB | Stays inside the root subvolume; GRUB reads btrfs directly, nothing is copied | Built by us: one-shot boot of the new state, promoted by a health check. GRUB 2.12 in Debian 13 cannot write its environment file on btrfs; GRUB 2.14 in Debian 14 can | Signed by Debian |
| systemd-boot | Must be copied to the ESP, one copy per state that should stay bootable (as CachyOS does with Limine, deduplicated by hash) | Built in: boot counting and `systemd-bless-boot`, present in Debian 13 | A signed package is believed to exist in Debian 13; not yet verified |

### 5.2 Candidate Z: ZFS with boot environments

- One pool. Each OS state is a boot environment, a dataset
  `rpool/ROOT/<name>` that holds `/`, `/etc`, the package database and `/boot`.
  The "outside" paths are separate datasets with fixed mount points.
- An apt hook (to be written; nothing packaged exists) snapshots the active
  boot environment before each apt run.
- Rollback: clone the snapshot into a new boot environment and boot it; promote
  it to make it permanent.

Bootloader choices under UEFI:

| Bootloader | How it works | Cost |
|---|---|---|
| ZFSBootMenu | One EFI file on the ESP: a small Linux that imports the pool, shows the boot environments and their snapshots, and starts the chosen kernel from inside that environment with kexec | Not packaged in Debian; not signed for Secure Boot (we would sign it with our own key); no automatic fallback; kexec is tested on KVM, a failure on Xen is on record |
| GRUB with a separate boot pool | A small `bpool` partition created with `compatibility=grub2` holds the kernels, `rpool` holds the rest. This is the OpenZFS guide's design | A boot environment becomes two datasets in two pools that must be snapshotted, cloned and activated together (the bookkeeping Ubuntu's abandoned `zsys` did). See below on upgrading the boot pool |
| GRUB with one restricted pool | What TrueNAS does: the whole boot pool is created with `compatibility=grub2`, each environment's kernel is inside it, activation sets the pool's `bootfs` and regenerates the GRUB menu | The whole root pool is limited to the features GRUB can read |
| systemd-boot | Kernels copied to the ESP (what Proxmox's `proxmox-boot-tool` does) | Same kernel-copy work as with btrfs; gives built-in boot counting |

**What happens if the GRUB-readable boot pool is upgraded.** `zpool upgrade`
enables every feature the installed ZFS supports. GRUB can only read a pool
whose active features it knows; once a feature it does not know becomes active,
GRUB refuses the pool and the next reboot stops in the GRUB prompt. Features
generally cannot be switched off again. It is repairable: boot a rescue or live
system that has ZFS, create a fresh boot pool with `compatibility=grub2`, copy
the kernels and initramfs back (they are regenerable anyway), reinstall GRUB.
The damage is an unbootable host until someone does that, discovered only at
the reboot. With the `compatibility=grub2` property set on the pool,
`zpool upgrade` is expected to stay inside the allowed feature set, which
defuses most of the trap; this must be verified on Debian's ZFS version before
relying on it. Ubuntu additionally patched `zpool upgrade` to skip pools named
`bpool`.

Preference among the ZFS options, given UEFI only: ZFSBootMenu, because it
needs neither a second pool nor a feature restriction. The separate boot pool
is the choice only if a Debian-signed GRUB chain is required. Even then the
ZFS kernel module is built locally by DKMS and needs a locally enrolled
signing key, so Secure Boot with ZFS needs key enrolment either way.

Risks specific to ZFS:

- **Out-of-tree module.** ZFS is rebuilt by DKMS for each kernel. When a new
  kernel is newer than what the packaged ZFS supports, the module does not
  build and that kernel cannot mount root. Debian bug #1121154 left ZFS without
  support for kernel 6.18 for 52 days. The estate pins backports at priority
  600, so kernels move to the backports series, which is the exposed pairing.
  Mitigation: an earlier kernel inside the same boot environment stays
  selectable, and the pre-upgrade snapshot exists.
- **cgroup v2.** ZFS dataset writes are attributed to the root cgroup, so
  `io.max`, `io.weight` and `io.latency` do not constrain them, and the ARC is
  probably not charged to a container's memory limit. Accepted in D11 by
  keeping services and the repository on btrfs or ext4.
- **Memory.** The ARC is separate from the kernel page cache. See section 7.
- **Swap.** Swap on a ZFS volume can deadlock under memory pressure. Swap
  stays on plain partitions, as the estate already does.
- **Rescue systems** of VPS providers usually have no ZFS. Keep a ZFS-capable
  rescue ISO.

### 5.3 Position on 2026-11-12

No decision (D14). The research favours btrfs as the default: it is in the
kernel, GRUB reads it, Debian packages the snapshot tool with its apt hook, and
cgroup limits work. ZFS has the more elegant boot-environment model (clone,
promote, per-dataset properties, cheaper with many snapshots, gentler when
nearly full) and the operator has good experience with it on TrueNAS. Both
candidates are built far enough in the VM lab to compare the rollback product,
and compared for performance and memory on a real host.

## 6. Rejected and deferred

| Option | Verdict | Reason |
|---|---|---|
| Image-based A/B updates (systemd-sysupdate with mkosi, ParticleOS) | Rejected | Removes normal `apt install`; systemd-sysupdate calls itself experimental; nobody ships production Debian this way |
| bootc or OSTree on Debian | Rejected | No official Debian support; the composefs backend is marked experimental |
| Vanilla OS ABRoot, Kairos, RAUC, Mender | Rejected | Appliance models with their own image pipelines; apt is not the normal path |
| TrueNAS model (fresh image per version, configuration kept separately) | Rejected | Depends on a single configuration database that Debian does not have |
| LVM thin snapshots with ext4 | Rejected | No per-directory exclusion without one volume per path; the boot-entry tools (snapm, boom) are not in Debian; does not solve kernel matching |
| In-place conversion with `btrfs-convert` | Rejected (and out of scope by D7) | The btrfs documentation itself recommends a fresh filesystem and copy |
| BIOS boot | Dropped (D4) | |
| Upgrade inside a clone, then reboot (openSUSE transactional-update, FreeBSD `bectl` with `pkg`) | Deferred | Safer and atomic, but maintainer scripts then run in a chroot that is not the live system, and nothing maintained exists for apt. Same storage layout as phase 1, so it can be added later |
| Provider snapshots (netcup `scp-api.py snapshots`) | Not a substitute | Whole-disk revert takes user data and services back too, and a provider reinstall deletes the snapshots |

## 7. ZFS memory behaviour

- For ordinary reads and writes, ZFS caches file data only in the ARC, not in
  the page cache. The ARC therefore replaces the page cache for files on ZFS.
- Default ARC limit (OpenZFS 2.3 and 2.4): the larger of RAM minus 1 GiB and
  5/8 of RAM. The lowest allowed limit is 64 MiB.
- **Memory-mapped files are cached twice**, once in the page cache (where a
  mapping must live) and once in the ARC. This is a limitation of ZFS on Linux.
  It affects only mapped files: running programs, shared libraries, and tools
  that map their data (git maps its pack files). It is bounded: the ARC copy
  is ordinary evictable cache and is dropped under pressure. Not measured yet.
- The ARC shrinks when applications need memory, but more slowly than the page
  cache, and it is not counted as available memory, so tools that read
  `MemAvailable` see a fuller host than it is.
- With swap and zswap (D12) the question is not OOM but balance: under
  pressure the kernel chooses between shrinking the ARC and swapping
  application memory, and there is no swappiness-style control for that
  choice. Whether an adaptive ARC keeps memory pressure (PSI) low on an
  overcommitted host is the main thing the real-host experiment measures.
- "1 GB of RAM per TB" is deduplication folklore; no primary source states it
  as a general requirement.

## 8. Delivery

Three ways onto a disk, one installer core:

| Path | Use | How |
|---|---|---|
| Install medium | Bare metal, desktops, VPS with ISO attach | A Debian Live ISO that runs our installer unattended |
| Rescue-system install | VPS where only the provider's images and a rescue system exist | The same installer run from the rescue system |
| Cloud image | Providers that accept custom images | The installer's output captured as a disk image; cloud-init grows it on first boot (it supports btrfs and ZFS) |

Reuse from this repository:

- `truenas/unchained/golden-iso` builds a Debian Live ISO that restores a
  captured disk image with no interaction and reports by webhook. The same
  pipeline fits, with one change: it writes a fixed-size image and never grows
  it; ours runs the installer from the live system (partition, create the
  layout, install), so any disk size works.
- `scripts/netcup/install-restore-iso.py` and `scp-api.py` attach an ISO to a
  netcup host and control boot order. netcup deletes uploaded ISOs after 48
  hours and does not restore boot order when an ISO is detached.
- `scripts/debian-install-v2` configures a provider-installed Debian (apt
  policy, swap, data area, reboot timer). It cannot change the root
  filesystem and its mount policy refuses mounts covering `/`, `/var`, `/etc`
  or `/boot`. It runs after our installer as the configuration stage; the two
  must agree on who owns the partition table.

Things in the existing estate the design must respect:

- Unattended upgrades run in `full` mode with backports pinned at 600; the
  snapshot hook must also fire for unattended runs.
- `vbpub-reboot-check.timer` is the single reboot mechanism. Phase 2 must hook
  into it rather than add a second one.
- `Remove-Unused-Kernel-Packages "true"` removes old kernels. An earlier state
  must not depend on a kernel package that only exists in the current state.
- Initramfs content must be present for every kernel the bootloader might
  pick; a hookless initramfs was a real failure on r1002.

## 9. Test bed: a general VM tool

`truenas/unchained/tcg_vm.py` (1627 lines) runs QEMU in a Docker container
without KVM. It already provides what boot-menu and rollback tests need:

- UEFI firmware (OVMF) with a variable store per guest, so boot entries and
  one-shot boot settings persist across reboots;
- `console sendkey` and `console screendump` through QMP, to press keys in a
  boot menu and capture the screen;
- a two-way serial console socket with a log;
- a copy-on-write overlay over a base disk, up to eight extra disks, and an
  ISO as CD-ROM;
- `--resume` with the same disk and firmware state;
- host protection: memory headroom check, guest-count limit, cgroup checks.

What is TrueNAS-specific or missing:

- 3 GB RAM and 2 CPUs are fixed; TrueNAS names, labels and an HTTPS port
  forward are built in;
- nothing puts the boot menu on the serial line, so a menu can only be checked
  by screenshot;
- no reset command, no boot-loop detection, no failure injection.

Decision D15: lift the generic part into the top-level project `vm-lab/`, a general VM
launcher and controller with no TrueNAS knowledge. `truenas/unchained` and this
project become its consumers; the existing Debian harness
(`scripts/debian-install-v2/testing/vm/vmctl`, BIOS only, no keyboard control)
can follow. Per the repository rule each VM keeps exactly one owning project
and its files stay in that project's `vm-lab/`, so the tool takes the
state directory as an argument and owns no VM state itself. `tcg_vm.py` is a
gated, tested tool; the extraction is a change of its own with its own review,
and TrueNAS behaviour must not change.

### 9.1 Synergy between the VM tool and pwmcp (proposal, 2026-11-12)

Not part of the extraction change; candidates for the VM tool's and pwmcp's
backlogs. Read from `pwmcp/tools/console-capture/` and
`pwmcp/docs/DESIGN-OCR-PHASE2-3.md`.

| # | Idea | Built in | Benefit |
|---|---|---|---|
| Y1 | Replace `pwmcp/tools/console-capture/launch-truenas-vm.sh` with the VM tool | pwmcp consumes vm-lab | That script is a third QEMU launcher in the repo. It runs QEMU inside the devcontainer with no cgroup cap (its header says so); the VM tool runs guests in the host background slice with admission checks |
| Y2 | Move the generic part of `console_capture.py` into the VM tool: record changed frames, type text, queue keys | vm-lab | The recorder is generic QEMU console work. QMP serves one client, so today the recorder and the VM tool's own console verbs cannot both hold the socket; one owner removes that conflict |
| Y3 | `console wait-for-text`: screendump, then pwmcp's OCR (the exact glyph-grid engine for fixed-font consoles) | vm-lab calls `pwmcp ocr --image`; optional, vm-lab keeps working without pwmcp | Boot menus (GRUB, ZFSBootMenu, systemd-boot) become readable as text with no serial-console setup in the guest. Also gives boot-loop detection: the same screen text seen again after a reset |
| Y4 | One console interface with two backends: "give me the screen" and "send keys", served by QMP for a local guest and by pwmcp's browser for a provider web console (netcup VNC canvas) | small shared library; pwmcp owns the browser backend, vm-lab the QMP backend | A scenario such as "wait for the boot menu, pick the earlier state" is written once and runs against a local VM and against a real netcup host |
| Y5 | The VM tool as corpus source for pwmcp: screens of the Debian installer, Grml, GRUB, ZFSBootMenu, systemd-boot | pwmcp corpus, captured through vm-lab | pwmcp's recognisers get the screens this project needs before any live host is used |
| Y6 | Serve a guest's VNC socket through a web VNC page and point pwmcp's browser at it | test fixture in pwmcp, guest from vm-lab | pwmcp's canvas path (change detection, `wait_for_text`, expect-send) gets an end-to-end test without netcup |

Dependency direction: pwmcp's tools depend on the VM tool; the VM tool never
requires pwmcp (Y3 is an optional call to the `pwmcp ocr` command).

State 2026-11-12: Y1 and Y2 are merged (vbpub@c46b0dfe8).

**Correction 2026-11-12: `libraries/vmscreen` already exists** and was missed
when Y3 and Y5 were written. It reads a local QEMU guest's console as exact
text without OCR (VGA text buffer, or the serial log), has `wait-text`
(regex, timeout exit code), `send` (keys and typed text) and `ocr-pair`
(screenshot plus exact text taken at the same instant, made as ground truth
for pwmcp's OCR). Consequences:

- Y3 is mostly a wiring task: `console wait-for-text` should call vmscreen
  first (exact text for text-mode screens and serial consoles: GRUB in text
  mode, systemd-boot, ZFSBootMenu on serial, the Debian installer in text
  mode) and use `pwmcp ocr --image` only where vmscreen reports no exact
  source (framebuffer consoles such as the graphical GRUB theme or a kernel
  framebuffer console). Boot-loop detection can use either source.
- Y5 should use `vmscreen ocr-pair` for every screen that has an exact-text
  source, so corpus entries come with ground truth; the VM tool's recorder
  covers framebuffer screens.
- The key table now exists in both the VM tool and vmscreen (vmscreen backlog
  VMS-BL-03). Decide there which one stays.
- vmscreen's own notes say QMP serves one client; the VM tool's recorder uses
  short-lived connections, so both can be used on one guest in turn.

Suggested order: Y1 and Y2 (remove duplication), then Y3 (needed by
experiment E1 to read boot menus), then Y5, Y4, Y6.

## 10. Open questions

| # | Question | Settled by |
|---|---|---|
| Q1 | btrfs or ZFS (D14) | VM lab scenarios and the real-host comparison |
| Q2 | Bootloader per candidate: GRUB or systemd-boot for btrfs; ZFSBootMenu or GRUB with a boot pool for ZFS | VM lab |
| Q3 | Boot a snapshot read-only with an overlay, or always boot a writable copy | VM lab; a writable copy needs no initramfs work |
| Q4 | Does the signed systemd-boot package exist in Debian 13, and does `compatibility=grub2` stop `zpool upgrade` on Debian's ZFS | **Answered by desk check 2026-11-12, both yes.** Debian 13 ships `systemd-boot-efi-amd64-signed` (257.x, installs `systemd-bootx64.efi.signed`, loaded through shim; the installer offers systemd-boot). `zpool-upgrade(8)`: with `compatibility` set, only features in the named sets are enabled, so `zpool upgrade` on a `compatibility=grub2` boot pool cannot make it unreadable for GRUB. Two caveats: `zpool status` then no longer warns about features that stay off, and the `grub2` set changed with GRUB 2.12 (older file `grub2-2.06`), so the set must match the installed GRUB. Still to confirm in the VM: Secure Boot actually boots through shim to systemd-boot (one report of a failure with the release-candidate installer). |
| Q5 | Does Debian's `grub-install` use the btrfs-header environment block in GRUB 2.14 | **Partly answered 2026-11-12.** Upstream GRUB gained an environment block in the reserved area of the btrfs header (at 256 KiB), used by `load_env`/`save_env` when `env_block` is defined. It is not used when the filesystem sits on LVM, RAID or encryption, so an encrypted btrfs root would still have no writable GRUB environment. Whether Debian 14's `grub-install` sets it up remains to be checked in a Debian 14 VM (experiment E1). |
| Q6 | How many states to keep, and how pruning interacts with kernel removal | Design, then VM lab |
| Q7 | Health check for phase 2: what counts as "booted well" (reachable by SSH, key services up) | Design |
| Q8 | Project name and final location | Operator |
| Q9 | Partition-table ownership between our installer and `debian-install-v2` | Design |

## 11. SSH identity at install time

Four choices here are not free, so the reasons are recorded once.

**Why the key lives on the data subvolume.** `/root` is one of the paths that
are *outside* the OS state (section 3, D18). An authorised key written to
`<target>/root/.ssh/authorized_keys` therefore survives every rollback: booting
an earlier state does not lock the operator out of their own host, which is the
entire point of a recovery mechanism that is reached over SSH. The install
writes the directory `0700` and the file `0600` itself, and asserts `root:root`
instead of inheriting the uid of whoever ran the script, so a pre-existing
`/root/.ssh` from an earlier attempt cannot keep a foreign owner.

**Why the drop-in is called `00-dr-no-password.conf`.** sshd keeps the **first**
value it reads for a keyword, and the `Include /etc/ssh/sshd_config.d/*.conf`
line that Debian ships near the top of `sshd_config` reads the directory in name
order. A later drop-in (cloud-init writes `50-cloud-init.conf`) could therefore
turn password login back on if ours sorted after it; sorting first is what makes
"no password login" binding rather than advisory. `sshd_config` itself is not
edited: the target's own distribution file stays readable and the local intent
is one small, greppable file.

**Why the install refuses when the drop-in would not be read.** sshd's
first-value rule cuts both ways: if the target's `sshd_config` has no active
`Include /etc/ssh/sshd_config.d/*.conf` line before any active
`PasswordAuthentication`/`KbdInteractiveAuthentication`, the drop-in is dead
text. The install then fails by name instead of reporting a system whose SSH
accepts passwords. The alternative considered and rejected was to `sed` the
target's `sshd_config`; that edits a file the distribution owns and one the
operator may also have edited, and it makes the local intent invisible.

**Why the host keys are printed instead of copied.** A pin is only useful if it
can be trusted without first contact, so the target announces its own keys on the
console it also reports every other install fact on. The installer reads only
`ssh_host_*_key.pub` regular files (never a private key, never a symlink) and
prints them through the same `DR-AUTOINSTALL-` marker prefix `dr-autoinstall`
uses, so the NoCloud seed path reaches `/dev/ttyS0` as the same bare marker line
without `dr-autoinstall`. Before the DR-159 fix, source inspection indicates
that its inherited `tee` stdout reached cloud-init's output pipe, whose own
`tee` inherited `cloud-init-main.service.tmpl`'s `journal+console`; that could
add a `cloud-init[<pid>]: `-prefixed console copy. No serial log retained one,
so the pre-fix runtime occurrence is unobserved, not zero. The fixed builder's
`tee` writes one serial copy and one `/var/log/dr-build.log` copy, then sends
its inherited stdout to `/dev/null`. Ordinary exit and `TERM`, `INT`, and
`HUP` all use the same finalizer: it closes the pipe and waits up to five
seconds for the writer's final status, then records an explicit
`drain=complete` or `drain=incomplete` result. Five seconds covers the backlog
that can remain after output had streamed throughout the build, while
preventing a blocked serial device from indefinitely delaying
`sync; poweroff`. If that bound expires, it signals only the exact `tee` PID the
writer reported (`TERM`, then `KILL` after one second), records
`drain=incomplete`, and makes that result non-zero; if no PID was published,
it terminates its own process-substitution wrapper instead. It also returns
non-zero when either destination failed. The whole set is validated before
the first line so a partial set cannot read as a complete one, and the parser
(`iso/dr-parse-hostkeys`) is the single place that decides what a line means;
the base rebuild consumes parsed pins, not log text.

**Why the parser accepts the journal console prefix (D37).** The documented step
`iso/dr-parse-hostkeys serial.log > base.hostkeys` runs on a log the install itself
wrote, and that log does not hold bare marker lines: `iso/config-hook` starts
`/opt/dr/dr-autoinstall` with `StandardOutput=journal+console`
(`StandardError=journal+console` too), so journald puts
`[ <seconds>] dr-autoinstall[<pid>]: ` in front of every installer line it copies
to the console and the serial port (kernel, systemd and getty lines in the same
log do not carry it). Five VM installs of 2026-11-30 each wrote three such lines,
and the parser, which anchored the bare line at the first character, refused all
of them — the pinning step of the product was unusable on a real install.
The unit was not changed to print bare lines because the installer's log file
(`/var/log/dr-autoinstall.log`) and the journal live in the RAM of the live system
and are gone after the poweroff: the serial capture is the record that survives,
and printing bare lines on the console would mean taking the unit's output out of
journald. So the prefix is what the product promises to read, and it is one named
pattern in front of the unchanged line rule: exactly one prefix, its exact form
(`[`, spaces, seconds, `.` and a fraction, `]`, one space, `dr-autoinstall[`, the
pid, `]:`, one space), and nothing else — a doubled prefix, another identifier, a
missing stamp or pid, or text in front of or behind the line is still refused,
because accepting a wider line would pin a key out of text nothing wrote. Three
unit settings shape that prefix: `ExecStart=` (its basename is the identifier
journald writes by default), `StandardOutput=` and `SyslogIdentifier=`. The
parser's own test checks all three as whole lines (`grep -Fxq`), and also that
there is exactly one `StandardOutput=` line and no `SyslogIdentifier=` line.

**When a log cannot be parsed.** The parser refuses the whole file rather than
pin a key out of text that is not exactly a key line, and a serial console can mix
text into a line: a login prompt reprinted while a key was printed, or a kernel
message splitting the long RSA line. In that case the keys can still be read from
the machine itself: log in on the console of the installed target and read
`/etc/ssh/ssh_host_*_key.pub`. Those are the files the pins are made from, so the
pins are recoverable without the log.

A cut inside the base64 of a type that appears once in the log is **not** detected
by the parser: the remainder simply becomes that type's pin, which matches no key
on the target (DR-158).

**Why the key rule gained two types (D38).** The rule has always been "one of
the OpenSSH types an operator actually holds", and the operator's own key is
`ecdsa-sha2-nistp521`. A narrower list than the keys in use is not a security
boundary: the point of the rule is that a *key* is validated as one key line
(no options, no quotes, no second line, no private-key text), which the type
alternation does not weaken. Every validator (`iso/dr-plan`,
`poc/install-btrfs.sh`, `poc/build-seed.sh`, `iso/build-iso.sh`) carries the
same five types, so a key one entry point accepts is never refused by the next
stop. The host-key *printer* and `iso/dr-parse-hostkeys` rules were left alone:
they read what the target generated, not what an operator typed.

**Why the password is chosen at build time, and why a document.** Two
constraints collide: the unattended installer must not ask a question, and the
operator must end up able to log in on the console of a machine that has no key
baked in. So the mode is fixed by the image and not by the config, and every
image ends up with a working console login (a locked-password image with no
documented way in is worse than a fixed password in a file only the operator
reads) — in `first-boot` mode that login exists from the moment the first boot
has made and shown the password. The `fixed`
plaintext exists only in `<OUT>.credentials.md`, created `0600` and moved into
place after the ISO, because every other channel the build has is either
copied (the ISO, the scratch), printed (stdout, `xorriso` output) or
argument-shaped (a process list). A `first-boot` image keeps the plaintext
nowhere at all until the installed system generates it and shows it above the
console login prompt; that is also why the marker carries only
`source=config|fixed|first-boot` and never the secret — the serial log is
copied as build evidence (DR-146).

**Why the ISO itself became a credential (DR-156).** The document protects the
plaintext, but the image carries the other half: `fixed` stages a hash of the
root password, and `--config` is embedded as the whole config file, which may
carry `ROOT_PASSWORD` in clear text — a clear password is not a lesser leak than
the document's own copy. The build therefore cannot treat the document as the
only protection: the ISO had to stop being world-readable while it carried such
a payload. Four choices follow from making them one decision.

- **Any `--config` counts, and its content is not inspected.** A build that
  grepped the config for `ROOT_PASSWORD` would be a check whose narrow
  comparison stands in for "this file may hold anything": the same file can hold
  a password under another name, a hash, a future option, or a comment the
  operator later edits into a value, and a `CIDATA` stick's config is outside the
  build's reach entirely. Refusing to embed a secret-bearing config was rejected
  too: it removes a deliberate feature for a property the mode can express.
- **A mode set after the write is not enough.** The requirement is that nobody
  but the owner can read the image *from the first byte*, which is why every
  build writes the ISO into a fresh `0700` directory beside `--out` (so the
  final move is still a rename on the same filesystem) and why, for a secret
  build, the writer runs under `umask 077`. The finished part file is then set
  to `0600` and read back: the read-back refuses a filesystem that does not
  apply that mode (on such a filesystem the mount's own options decide who
  can read the file, and the refusal comes only after the bytes were written), and it
  does **not** turn a writer that ignores the umask into a refused build — the
  `chmod` happens before the read and repairs such a file, while the `0700`
  directory keeps it unreadable during the write. A `chmod 600` after a plain
  0644 write in a world-readable directory would leave a window an unrelated
  process on the build host can read. Writing into the scratch on another
  filesystem was rejected because the final move across filesystems is a copy
  and not atomic: an interruption in the middle of it can leave a truncated
  image where a rename would have replaced it whole.
- **The claim and the mode come from one decision.** The document states
  whether the ISO is a credential and, after a `yes` line, that a copy (a Ventoy
  stick, an upload, another user's job directory) does not keep the file mode.
  A claim the mode could contradict, or a mode with no claim beside it, is
  exactly the silent disagreement DR-156 reported; a later secret payload (the
  API-key option of DR-148) must set the same decision, not add its own mode.
- **A build without a secret keeps the caller's umask.** Changing the mode of
  every ISO would hide which images actually are credentials, and the image an
  operator hands to someone else is not made safer by a permission its copy
  loses anyway.

**Why the generator ships inside the installer.** `poc/dr-serial.py` treats
`files/usr/local` as the installed rollback runtime and refuses a member it does
not know, so a console-side helper there would break the acceptance driver. The
installer therefore writes the generator from an embedded heredoc. The same
argument keeps the flag, the unit and the `profile.d` hook out of `files/`: they
belong to the installed state of a `first-boot` image only, and no other mode
may see them.

**Why the first-boot mode is the default but not the only safe choice.**
`first-boot` leaves no password anywhere before the machine boots, which is the
best available answer for a host whose console the operator controls; `fixed`
exists because a console is not always reachable and because an image built for
someone else cannot rely on "the operator is standing there". Neither is
forced: `--root-password` with a `--config` that sets a password is refused
rather than silently outvoted, since the document would then name the wrong
source.

**Why the flag outlives the generator, and who removes it (review M1/B1).**
The first design had the generator remove the flag right after `chpasswd`, and a
`profile.d` hook that removed the shown password at a root login. Both were
wrong, in opposite directions. Removing the flag in the generator makes a
reboot before the first root login leave `/run` empty, the flag gone and nothing
that could regenerate: a headless image without a key then has no way in at all,
and a rescue medium is the only recovery. So the generator now only makes and
shows a password; the flag — which lives in the root state and therefore rolls
back with it — is removed by the **first interactive root login**, together with
the issue file. Until that login every boot makes and shows a new password,
which also means the password above the prompt belongs to the boot that printed
it.

The hook itself is **sourced** by `/etc/profile` (`. $i` for every
`/etc/profile.d/*.sh`), so its `exit` was not a "leave root alone" guard but the
end of every user's login shell: any normal user's console logins were killed
outright, and `su - user` exited at once. A `profile.d` file must therefore never
call `exit` or `return` at top level; the hook is a plain `if` that acts in an
interactive root shell and only when the issue file exists. That is checked by
really sourcing the installer's own written bytes with a stubbed `id` for root
and non-root, interactive and not, and requiring the sourcing shell to continue
in every case.

**Why the hook owns no variables (review r1).** A sourced `profile.d` file also
shares the login shell's variables, so `ROOT`, `ISSUE` and `FLAG` were handed to
every login shell and to every script that sources `/etc/profile` — an exported
`ROOT` reached the shell's children too, and a script that sets `ROOT=/mnt/x`
before sourcing `/etc/profile` found it pointing at `/` afterwards. The file now
uses only `_dr_`-prefixed names, builds its two paths inline from
`${DR_FIRSTBOOT_ROOT:-}` (safe under `set -u`) and unsets them before it ends;
the test sources the installer's file with `ROOT`, `ISSUE` and `FLAG` preset
(one exported) and requires all three unchanged and no `_dr_` name left.

**Why the docs say nobody may set a password before the interactive login
(review r4).** The flag is what makes the generator run, so while it exists any
password set another way — `ssh -t root@host passwd`, `chpasswd`, automation,
a NoCloud seed's `runcmd`/`bootcmd` on that first boot — is overwritten at the next boot. That is the price of
"every boot makes and shows a new password", and it is not obvious from the code,
so the architecture page, the credentials document and DR-154 (a later step that
sets the password must remove the flag) state it.

**Why only a key gets in before the first boot (review r5).** In `first-boot`
mode the installer leaves root's hash at `!`, which every PAM password check
reads as locked, so the first console prompt accepts nothing typed at it; only a
baked SSH key works until the generator has run. The texts said the console was
the way in, which was wrong, and the same pass dropped an unproven claim about
a `0700` `/run/issue.d` (agetty runs as root, so that was never demonstrated):
the `755` on that directory is stated as what makes the block readable, not as
the one thing that could hide it.

**Why the first-boot display is trixie-only (review M2).** agetty reads
`/run/issue.d` only from util-linux 2.41; from 2.35 to 2.40 it reads that
directory only when `/etc/issue` does not exist, and Debian ships `/etc/issue`
(bookworm has 2.38). A first-boot install on another suite would set a password
nothing ever displays — a silent lockout on a keyless image. So the mode is
refused by name for any other suite at all three places that could start such an
install (the installer itself, `dr-autoinstall` before the installer, and
`build-iso.sh` for an embedded config), while a config password and a `fixed`
image keep working with any suite. The alternative — teaching the installer to
also write `/etc/issue.d` — was rejected: it must cover 2.38 *and* 2.41, and a
dangling symlink or a stale `/etc/issue.d` file fails open in exactly the silent
way this refusal exists to prevent.

**Why the password is also on the serial console (review m7).** The installed
kernel command line carries `console=tty0 console=ttyS0,115200`, so
`serial-getty@ttyS0` prints the same `/run/issue.d` block: a serial capture, an
IPMI/SoL log or a VM console recording of the first boot holds the password in
clear text, on every prompt until the first root login. The product does not
hide it — a headless host's serial console *is* its console — so the documents
say it plainly and tell the operator to run `passwd` after the first login; a
vm-lab capture that keeps the block is handled there (backlogged), not by
pretending the block is invisible.
