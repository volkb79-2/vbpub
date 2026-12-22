# Shared TrueNAS tooling follow-up work

The boot-pool patch and golden-image workflows keep their own open work under
their project directories. This file tracks shared API, VM runner, and installer
infrastructure.

## 2026-10-22 vanilla-iso-patcher must run as root: make it run as the invoking user

### Problem

`vanilla-iso-patcher create` refuses to run unless it is root (`patch_iso.py:271-275`,
`cli.py:278-279`; `CONSUMERS.md` lines 20 and 166). The stated reason: it unpacks the live
filesystem with `unsquashfs -d`, edits files, and rebuilds it with `mksquashfs`, so root is needed
to keep SquashFS ownership, device nodes and extended attributes. A non-root user cannot `chown`,
`mknod`, or set `security.*` xattrs, so a user-owned unpack would build a wrong OS image.

Consequences observed or inferred:
- The work directory is `.vanilla-iso-patcher-*` inside the output ISO's directory
  (`patch_iso.py:290`, so inside the worktree). A killed run leaves a root-owned extraction tree
  (230-280 MB per version) there; `ciu worktree rm`, `git worktree remove`, branch pruning and plain
  cleanup then fail halfway or need sudo.
- Delta artifacts and probe trees end up root-owned.
- It cannot run in the unprivileged devcontainer user without sudo, and a root process in the
  devcontainer (which has SYS_ADMIN) can touch more than it needs.
- `golden-iso/step2-build-unattended-restore-iso.py` also drives `xorriso` (check whether it needs
  root too; not verified).

Goal: a full `create` as the invoking user, leaving nothing root-owned, with an image equivalent to
today's root-built one.

### Solutions to explore (none verified against this ISO)

1. **No unpack at all: `sqfs2tar | patch the tar stream (Python tarfile) | tar2sqfs`**
   (squashfs-tools-ng, not installed here). Ownership, device entries and xattrs travel inside the tar;
   nothing is extracted to disk (saves 230-280 MB of writes per run, which matters at 10-20 MB/s).
   Check: xattr fidelity (`security.capability`), compression and block size parity, that
   `unsquashfs -ll` of old and new differ only in the patched files. `patch_iso.py` already reads single
   files with `unsquashfs -cat`, which suggests only a handful of files change; list them first.
2. **`fakeroot` around unsquashfs, edit, mksquashfs**. Keeps ownership and
   device nodes; weaker for xattrs. It was absent from the 2026-12-13
   implementation environment, so this route still needs a verified toolchain
   and a full-create comparison.
3. **User namespaces (`unshare -Ur`)**: uid 0 inside, but real device nodes cannot be created in a user
   namespace, so this does not work without emulation (1 or 2).
4. **A disposable root elsewhere: a rootful throwaway container or a VM** (plausible, the project already
   runs QEMU). The patcher runs as root inside it; inputs/outputs move through a mount or a disk image;
   the result is chowned to the user. Strongest isolation and no root-owned files in the worktree, but
   QEMU TCG is slow without KVM (mksquashfs of 250 MB), and exchanging files adds plumbing.
5. **Narrow the root step and move the mess**: keep root only for unpack/repack, put the work directory in
   a private scratch directory (`--work-dir`, not next to the output), clean it with a root helper (for
   example `docker run -u 0` on the bind mount), and never leave it in the worktree. Interim mitigation.
6. **Do not rebuild the squashfs**: apply the patches at ISO level (the repo has
   `multisession_overlay_poc.py`) or at delta level. Needs the changed files to be reachable without
   rewriting the live filesystem; feasibility unknown.

### 2026-12-13 verification status

No rootless option was verified, so no implementation was substituted for the
required full-create acceptance:

- `sqfs2tar` and `tar2sqfs` are absent from the implementation environment
  (`rc=127`), so the tar-stream route could not be exercised.
- `fakeroot` is absent (`rc=127`), and the standard extraction cannot preserve
  device/xattr metadata as the invoking user.
- `unshare -Ur` starts a private user namespace, but device-node preservation
  still requires emulation; that was not accepted as a SquashFS equivalence
  proof.
- Every reachable `iso` folder, including the shared downloads folder, contains
  no ISO. There is therefore no input for a full `create` or a
  root-built-versus-rootless `unsquashfs -ll` comparison.
- The rootful throwaway-container and privileged-helper routes were not used:
  this run forbids Docker and root probes, and those routes do not satisfy the
  invoking-user acceptance.

Reopen with `squashfs-tools-ng` (or a verified xattr/device-preserving
equivalent), a real installer ISO, and a root-built reference image.

### Acceptance

- Output ISO boots and passes the existing install/boot tests, and `unsquashfs -ll` of the rebuilt
  filesystem equals the root-built one except for the intended changes (ownership, modes, devices, xattrs).
- No file in the worktree is root-owned after success or after a killed run.
- Context and rationale: `mdt-cockpit/docs/BTRFS-COW-OPTIONS.md` (storage design review, 2026-10-22).

## 2026-10-21 v1001 public-host access check

### Paused live-test result

The fingerprint-pinned `live-ui-observed-v1001` workflow verified the exact
17-file source manifest, provisioned the guarded empty 2 GiB Path A root, and
authenticated through PWMCP. The first child dataset create failed in
middleware with `NameError: name 'mountpoint' is not defined` from
`pool_/dataset.py:117`; no child dataset was created and no adapter patch was
applied. The registered unit gate passed with 194 tests and 45 subtests. See
the [patch checkpoint](boot-pool-patch/TODO.md#current-checkpoint-2026-10-21-v1001-live-test-stop-point-v28-migration-remains-open)
and its restricted live log
[`live-ui-observed-v1001-child-create-nameerror-20261021.log`](boot-pool-patch/artifacts/live-ui-observed-v1001-child-create-nameerror-20261021.log).

The supported Netcup restore of snapshot
`truenas-v27-rc1-base-20261021`
(`b8e286a2-9248-4c35-b9ad-ca82fd2fde95`) finished under task
`fbad4f98-cfb0-4740-96dc-dff1e562113f`; the server-details response reported
`SHUTOFF`, uptime 0. This is the agreed stop point. Before the next live test,
rotate `truenas_admin` away from the publicly known `truenas` password on the
first boot, generate a random host-specific value, and save it in a protected,
gitignored host-secret TOML. Do not start another VM or power on v1001 until
testing resumes.

The operator confirmed v1001 still uses its install-time `truenas_admin`
credential. The earlier browser login failure used the golden-sidecar
password; it was a credential-selection mistake. The registered `live-ui-auth`
lane subsequently authenticated through PWMCP and loaded the dashboard. The
registered `live-ui-prepare-ssh` lane then installed the supplied root Ed25519
key while keeping root/global SSH password authentication disabled, enabled
SSH autostart, and started SSH. A post-snapshot SSH timeout was a boot-readiness
race: PWMCP login and SSH both succeeded after the server finished booting.

Before any storage UI test, a read-only `live-inspect` passed against v1001:
TrueNAS `27.0.0-RC.1`, Path A, `boot-pool` ONLINE, no user-data root, no Path B
pool, no VM/container records, and no patch-install marker. The supported
Netcup CLI created snapshot `truenas-v27-path-a-ssh-ready-20261021`
(`2cda033b-aec0-4f7f-8e6b-853c81bea5f8`) before storage mutations; the
provider completed its controlled shutdown/snapshot/restart. Recheck the
snapshot list through `scripts/netcup/scp-api.py` before relying on it for a
rollback. At that point v1001 was the only active TrueNAS VM, so no local QEMU
process was to run at the same time. The latest checkpoint below records the
completed restore and current shutoff state.

The guarded `live-v27-patch` installer refused before any write or service
stop: 14 of its 15 expected source fingerprints differ from the live files.
Read-only comparison found two custom modules that exactly match this
worktree, but `/root/v27-boot-pool-patch-install.json` is absent and the other
source changes have unknown provenance. The observed 17-file fingerprint is
[`observed-v1001-unrecorded-code-20261021.json`](boot-pool-patch/v27/observed-v1001-unrecorded-code-20261021.json).
It is for exploratory UI checks only; do not force the current adapter over
this state. The new guarded `live-ui-observed-v1001` lane verifies those hashes
before a bounded PWMCP UI workflow. It does not certify the current adapter.
The latest run result and snapshot restore are recorded above; do not repeat
the workflow until the middleware NameError is understood and host credentials
have been rotated.

The host presents a self-signed TLS certificate whose subject is
`CN=localhost`; the existing API config disables certificate verification.
The API-key authentication attempt used that unverified endpoint and returned
`Invalid API key` before any method call. Treat that key as exposed; do not
reuse it. The golden sidecar password was also captured in an earlier tool
snapshot and must be rotated on its source VM before another image capture.
The host's install-time password and the golden sidecar password are separate
credentials. See
[`golden-iso/TODO.md`](golden-iso/TODO.md#preserve-the-golden-image-credential-boundary).

This does not establish a defect in the API client. The rejected golden-image
API key is exposed and must not be reused; the golden sidecar password also
needs rotation on its source VM before another capture. Use the registered
live UI gates and do not start a local QEMU guest while v1001 is the active
test VM. The operator authorized provider snapshot/reinstall resets as needed.

## 2026-10-17 v28 VGA capture and serial console path

The resumed v28 installer guest reached UEFI, but the QMP screenshot and a
direct Unix-VNC capture were both reported as patterned/corrupt at 800x600
with a 32-bit RFB pixel format. The serial log stopped at GRUB; no install
input was sent. The operator stopped only that v28 guest cleanly and retained
its COW and OVMF state; the v27 guest remains untouched. There is not enough
capture evidence here to attribute the VGA symptom to QEMU, the guest, or the
RFB decoder.

The runner now has an opt-in `--serial-console` chardev backed by a bidirectional
Unix socket and an interactive `console serial` relay. It preserves a serial
log and adds no TCP listener. Unit coverage exercises QEMU argv construction,
socket aliasing, and terminal input/output. The registered unit lane passed
with 139 tests and 45 subtests. A serial-enabled v28 installer guest has since
been resumed, but its live serial console path still needs inspection. A serial
socket does not force UEFI or GRUB to mirror the menu to COM1; the boot entry
must route output there.

## 2026-10-17 installer-console resume and duplicate QEMU options

The operator resumed their stopped v28 installer state with the new VNC mode.
Admission passed for the second guest, but its runner exited and was cleaned
up; the COW overlay and OVMF variables remain in
`vanilla-iso-patcher/artifacts/qemu-test/v28-install`. Inspection found that
`host_command_script()` expanded its optional-argument list twice, duplicating
the installer CD-ROM and, in VNC mode, the same Unix VNC listener. The saved
serial log ends at the earlier clean poweroff, so it contains no new guest-side
failure detail. The runner now emits the optional list once, and its shell
argv test asserts one CD-ROM and one VNC listener. The registered unit lane
later passed with 139 tests and 45 subtests. A serial-enabled resume has since
started, but no successful installer console interaction is recorded here;
leave the running v27 guest untouched.

## 2026-10-16 isolated TCG runner status

The reusable [`tcg_vm.py`](tcg_vm.py) runner starts a disposable guest in its
own Docker container under `$CGROUP_PARENT_DEV_BACKGROUND` (resolved to
`dev-background.slice`). It requires a loaded finite background slice, checks
ancestor memory headroom, resolves bind mounts from Docker's live mount table,
and verifies the placed container and limits. The guest container is capped at
200% CPU and 3.5 GiB memory with swap disabled; the guest receives 3 GiB RAM.
Its COW disk and explicit OVMF state live in a private `.vm/` state directory;
the base image is mounted read-only. The registered unit lane most recently
passed with 139 tests and 45 subtests.

Patch VM, release adapter, and acceptance history now lives in
[`boot-pool-patch/TODO.md`](boot-pool-patch/TODO.md), with its test logs under
`boot-pool-patch/artifacts/`. Keep this file focused on the shared runner and
its resource boundary.


## Shared API compatibility

- Implement and test a separate legacy WebSocket, authentication, and job
  adapter for TrueNAS 24.10. The current shared client targets the v27+ API.
