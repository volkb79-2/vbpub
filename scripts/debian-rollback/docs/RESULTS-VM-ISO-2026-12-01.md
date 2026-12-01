# debian-rollback installer ISO in guest VMs — 2026-12-01

Dated evidence record of a guest acceptance run of one installer ISO, all cases
in guest VMs, none on physical hardware. It is not a release claim. The current
behaviour is in [INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md); the
rationale of the configuration medium is D41 and D42 in
[DESIGN-GUIDE.md](DESIGN-GUIDE.md).

The run took place 2026-12-01 between 02:27 and 03:17 UTC, one guest at a time.

## Source and artifact

| Item | Value |
|---|---|
| ISO source commit | `3377adb1e` |
| ISO file | `debian-rollback-test-3377adb1e-grub.iso` |
| ISO SHA-256 | `96d665e6ebd59147844210ccfe747c60881da237976ce5e7cce64002d2510b4a` |

## Guest setup

- UEFI through OVMF, with the GRUB target variant of the ISO.
- QEMU emulation without KVM (TCG).
- 2048 MiB RAM, 2 vCPU.
- One blank 20 GiB virtio disk as the install target.
- One guest at a time.

## Results

| Case | Result |
|---|---|
| `build-cidata.sh` and `build-iso.sh` with an empty and a comment-only config | PASS: all four builds refused, no output file |
| ISO alone, nothing typed at the confirmation | PASS: refused after 120 s, exit code 3, target disk 0 bytes used |
| Extra check: type `ERASE vda` at the confirmation (see below) | **FAIL** (in the safe direction: nothing was erased) |
| Config label written as `" cidata"`, `TARGET_DISK=/dev/vdz` | PASS: the medium is recognised, `dr-plan` refuses, disk untouched |
| Empty and comment-only config on a medium | PASS: refused with "the config sets nothing", untouched |
| Two partitions labelled `cidata` | PASS: both are named, neither is mounted, untouched |
| Medium without `dr-install.conf`, then a manual rerun in the live system | PASS: the same refusal both times, medium unmounted, not reported as busy |
| Unattended install from a config medium | PASS: `DONE rc=0`, about 21 minutes, powered off by itself, the 8 GiB data disk byte-identical afterwards |
| Install, then SSH checks over the installed system | PASS, 0 failures |
| Serial login with the fixed password and the boot checks | PASS, 9 of 9 |
| Snapshot, boot-once rollback, and `set-default` on `apt` | PASS, 21 of 21 |
| SSH checks again on the rolled-back state | PASS, 0 failures |
| Broken initramfs, recovered from the boot menu (fresh copy) | PASS, 12 of 12 |
| Leak scan of the evidence, the measurements and all eight guest serial logs | 0 hits, with a positive control |

## The typed confirmation could not be answered

With no install config the installer writes its question to `/dev/console` and
reads the answer from it. `/dev/console` is the console named LAST on the
kernel's boot line, and `serial-getty@ttyS0` reads that same line in the live
system. The typed `ERASE vda` was split between the two readers: the login
prompt echoed `RS vda`, the installer read no matching answer, refused after
120 s, and nothing was erased.

From code, not run: the question goes only to the last `console=`, so an
operator at a monitor and keyboard never sees it. Config-driven installs do not
use this path.

**The fix of this question came after this run and is therefore not proven in a VM.** The installer now stops the console's login getty for the duration of the
question and brings it back in every outcome, and only when the unattended unit
started it (D43, `iso/dr-autoinstall`, `iso/config-hook`). What an offline test can
pin, `iso/test-dr-autoinstall-guard.sh` pins: the source order of the block (the
`read` before both restore calls, `stty sane` after the mask and before the prompt)
and the outcomes and the getty calls in a driver whose `systemctl` and `stty` are
stubs. It cannot pin that the real getty stops, that Enter ends the `read`, or that
the typed line arrives clean; a guest run of the fixed ISO is still owed.

## Memory (one guest)

- Live system waiting: container 1002 MiB (anonymous 910 MiB), peak 1031 MiB, swap 0.
  Peaks of the refusal cases: 959 to 1710 MiB.
- Installing: anonymous maximum 2218 MiB, the group at its 2560 MiB cap, swap
  maximum 344 MiB of 8 GiB, host full avg60 maximum 1.13, `MemAvailable`
  minimum 1912 MiB.
- Booted installed system running a scenario: anonymous maximum 1431 MiB, peak
  1645 MiB, swap 0.
- Whole run: host full avg60 maximum 1.86, the stop line was never reached, no
  out-of-memory kill. The hot set was not measured.

## Not covered

Physical hardware, a physical USB stick, disk selection by `by-id` with
serial/WWN, more than one install candidate disk, Secure Boot, systemd-boot, a
non-root user login, a kernel upgrade, swap (not implemented: the installed
system has none), cloud-init and the `debian-install-v2` first boot, and the
first-boot password mode.
