# vm-lab design guide

## Why it exists

`truenas/unchained/tcg_vm.py` launches QEMU guests without KVM inside a Docker
container, so TCG CPU use and guest memory stay out of the interactive
devcontainer. A second project, Debian snapshot and rollback, needs the same
launcher with Debian guests. Copying the file would give two launchers to keep
correct. So the generic part moved here, and TrueNAS became one consumer.

TrueNAS behavior did not change. Its command line, messages, exit codes, Docker
arguments and QEMU command line are the same as before the move. Its tests
still run unchanged except for the module that names are imported from and
patched on.

## A top-level project, a package and an image (2026-11-17)

The tool outgrew `scripts/`: it ships a CLI and a container image, depends on the
`vmscreen` wheel, is consumed by several projects (TrueNAS, debian-rollback) and
is installed into the mdt-cockpit image as a wheel. It is therefore a project of
its own, `vm-lab/`, with the package `vm_lab` in `src/` and the console script
`vm-lab`. Decisions:

- **Three modules, one package.** `core` (profiles, admission, lifecycle, disks,
  the parser), `console` (QMP recorder, typing), `text` (screen text). `__init__`
  re-exports only what profile fronts import by name; tests that replace a
  function patch `vm_lab.core`, because the functions call each other there.
- **Bare checkouts keep working.** The wrapper `vm-lab/vm-lab` sets `PYTHONPATH`
  relative to itself, like `libraries/cowtree/repo-path`; the TrueNAS front puts
  `vm-lab/src` on `sys.path` from its own location. Neither needs an install.
- **The image is built, not pulled.** `src/vm_lab/qemu-image/Dockerfile` (package data, so the wheel carries it) carries the same
  plain package set as the debian-install-v2 test-VM image (QEMU for TCG, no KVM,
  no privileges) minus what only that harness uses. `vm-lab image build` runs
  `docker build` on it (default tag `vm-lab-qemu:local`). OVMF is not in the image:
  the caller's host files are bind-mounted, so firmware changes need no rebuild.
  `start` resolves the image as flag, then `VM_LAB_QEMU_IMAGE`, then the local
  tag if Docker has it, else it refuses and says to build; an unreachable Docker
  is reported as unreachable, not as "not built". Only the generic profile has
  the tag fallback; the TrueNAS front names its image through its own variable.
- **The admission lock works from a wheel.** The lock file is found by asking Git
  next to the module, which only a checkout answers. When that fails, the
  directory comes from `--lock-dir` or `VM_LAB_ADMISSION_LOCK_DIR`, validated
  (absolute, existing, writable), else the start is refused naming both: no
  default path is invented, because a lock in a guessed directory would silently
  stop excluding the other starters. The probe stays first so that checkout,
  wrapper, editable and TrueNAS use cannot change; the file name stays the one
  shared historical name. Two starters exclude each other only when they resolve
  the same directory, so the cockpit image sets the variable to the repository's
  common Git directory.
- **No paths in the package.** Every verb takes `--state-dir` and `--base-disk`;
  consumers derive them from the path resolver (`cowtree.toml`, `repo-path`), and
  the package does not import cowtree.
- **Environment defaults stay** (`DOCKER_NETWORK_INTERNAL`,
  `CGROUP_PARENT_DEV_BACKGROUND`), and a missing network says where it comes from
  instead of only naming the variable, because the fix is to read the value
  (`ciu env print`), not to invent one.
- **Not part of this move:** release registration (cmru, assay lane) is done
  (VML-BL-01, archived), and the first release itself is still open together
  with the vmscreen install order (VML-BL-03). A ciu service for the image is
  VML-BL-10. Open items are in `KNOWN_ISSUES_TODO_BACKLOG.md`.

## A profile instead of globals

Everything product-specific is a field of a frozen `VmProfile`, passed
explicitly to each function that needs it. The earlier file had these as module
constants. Constants worked for one product. With two, the choice would need a
module-level "current profile" or an environment variable, and either one can be
wrong without any visible sign. An explicit argument cannot.

The cost is a profile argument on the functions that use labels, names or
sizing. The benefit is that the TrueNAS values live in one place, in
`tcg_vm.py`. Two TrueNAS traces stay in `vm_lab.core` on purpose: the TrueNAS
entry in the label registry and the historical lock filename. Both exist
because the host cap is shared (see below).

`tcg_vm.py` keeps its old module-level names and function signatures, bound to
the TrueNAS profile. Other files import from it as before.

## One lock and one cap for every profile

The host is shared with a production workload. Two launchers that each count
only their own guests could together exceed the safe number of TCG guests.

- There is one start lock file. Its path and name are unchanged
  (`truenas-tcg-vm-admission.lock` in the common Git directory). The name is
  historical: a TrueNAS start must keep taking the same lock a vm-lab start
  takes, and renaming the file would split them into two locks. Every profile
  takes it, so two starts never pass the count and pressure checks together.
- Admission counts running containers that carry any known VM label.
  `KNOWN_VM_LABELS` in `vm_lab.core` is the one registry. Each entry is a
  `(label key, label value)` pair and is queried with its own value, so a
  profile whose value is not `true` is still counted. The registry lists the
  TrueNAS label because a TrueNAS guest that is already running must keep being
  counted against the same cap. A new profile must add its pair, and start
  refuses a profile whose pair is missing, so its guests can never go uncounted.
- Verbs that act on one guest (`status`, `stop`, `console`, `destroy`, and the
  rest) still require the calling profile's own labels. One tool cannot stop or
  destroy another product's guest by mistake.

## Sizing is required, not defaulted

A launcher that quietly picks 3 GiB and 2 CPUs gives every consumer the
TrueNAS answer. A wrong default here is a host-capacity decision made by
accident. So the generic command line has no default for `--memory-mib`,
`--cpus` or `--forward`. Each is required, and each is range checked
(512 to 8192 MiB, 1 to 4 CPUs, valid ports).

The container memory limit is guest RAM plus 512 MiB for QEMU overhead. With
swap disabled, a guest that outgrows the limit is killed by the kernel, not
slowed. 3072 MiB gives 3,758,096,384 bytes, which is the TrueNAS value, so the
rule reproduces the old constant. The memory-headroom admission check uses the
computed limit.

A profile may instead fix its sizing. TrueNAS does. That keeps the TrueNAS
front free of new options.

## State belongs to the consumer

The tool takes `--state-dir` and keeps nothing of its own. Each VM has exactly
one owning project, and its files live in that project's `vm-lab/`.
The generic command line therefore requires `--state-dir` on every verb that
takes it. TrueNAS keeps its older default of `artifacts/vm-lab/<name>` beside
`tcg_vm.py`, filled in by the TrueNAS front, until it moves to `vm-lab/`
(mdt-cockpit MDT-044 follow-up).

The directory is not merely a caller-chosen output location. On a fresh first
start vm-lab creates `.vm-lab-state-identity`: format
`vm-lab-state-identity-v1`, a random 32-byte nonce, mode 0600. `status` opens
the supplied path exactly once with `O_RDONLY|O_DIRECTORY|O_CLOEXEC`; the nonce
file is opened relative to that descriptor and its SHA-256 domain-separated
v2 label is compared with the container's state label.

The order matters on the create paths. Before writing a nonce, vm-lab checks
the exact name with `docker inspect --type container`. Confirmed presence, an
unreachable daemon, or any other unrecognised nonzero result refuses the start;
only Docker's exact typed absence diagnostic permits the state mutation. The
same result is reused later in the start sequence rather than reclassified.
Failed-start cleanup likewise treats only that typed absence as confirmed:
every indeterminate inspect result enters one shared force-cleanup path that
attempts `docker kill` and `docker rm` and reports the inspect, kill and
removal diagnostics. Indeterminate includes a nonzero inspect, a raised
exception or timeout, malformed JSON, and valid JSON whose `State.Running`
shape is wrong. Cleanup claims removal only after a checked zero `docker rm`
exit or Docker's exact typed absence.

Why not hash the pathname and `st_dev`/`st_ino`: the allocator may hand the same
coordinates to a replacement directory at the same pathname after deletion.
A state-owned nonce survives a rename of the same logical state and does not
depend on reusable coordinates. Coordinates are used only as a transient
same-object witness between the held descriptor and the currently supplied
pathname; while the descriptor stays open, its inode cannot be reused. They
never enter the durable label.

Disk entries are inspected with `os.stat(..., dir_fd=...)`. The running QMP
probe uses `/proc/self/fd/<descriptor>/qmp.sock`, and the descriptor remains
open through the probe and the final identity/path checks. Thus replacing the
supplied path after validation cannot redirect either disk discovery or QMP;
the command refuses at the final path witness rather than printing information
from two directories. Missing paths, paths that are not directories, unreadable
or permission-denied directories, or another guest's directory are refused
with `RunnerError` before emitting status JSON. Legacy/unversioned labels are
refused separately. An unreadable directory reports
`cannot inspect state directory …`; a mismatch names both the supplied and
resolved paths.

The old unversioned shape is distinguishable because the new label starts with
`v2:`. Both the original path-only digest and round 6's coordinate digest were
64 bare hex characters; neither is accepted. `guests_running_on_state_dir`
raises on a running legacy or otherwise invalid state label instead of folding
it into “no matching guest”, because that empty result gates live-disk
promotion. The one-container migration/method measured at VML-BL-36's round-7
closure is in the README. `start --resume --adopt-unversioned-state` is the
explicit migration boundary after the old container is removed; it creates the
nonce for an intentional preserved directory and never accepts the old label.

The lifecycle/console verbs still reopen their QMP paths after validation
(VML-BL-40). This does not change VML-BL-38's separate handling of a disk-entry
symlink inside a legitimate state directory.
The lifecycle verbs `stop`, `terminate-paused`, `force-stop` and `quit` make
that check only while the container is running; an already-stopped container
takes its early return instead.

**Residual.** A separate directory can share identity if its identity file is
copied, reflinked or hard-linked with the same nonce; a backup restore or
whole-state-directory clone does this. That is not coordinate reuse, and a
rename preserving the file is the same state, but the copyability is a real
limit. VML-BL-36 remains OPEN until the project accepts or closes that
state-copy boundary; this guide does not claim two arbitrary directory objects
can never share a nonce.

## Host publication is explicit and default-off

QEMU user-mode networking listens inside the container. A forwarded port is
reachable at the container's address on its Docker network, from containers on
the same network. A start with no `--publish` adds no Docker host binding, so
nothing is exposed on the host; every existing profile keeps that behaviour.

`--publish NAME:HOSTPORT` names an existing forward and adds
`--publish 127.0.0.1:HOSTPORT:<container port>` to `docker run`.
`VmProfile.publish` carries fixed mappings for profile fronts, and a command's
`--publish` entries override the tuple. Names and ports are validated under the
start admission path, including range checks and duplicate published host
ports, before Docker starts.

Loopback is the default because host reachability is itself a security change:
it makes SSH/API available without a Docker-network peer. `--publish-host-wide`
is the separate opt-in for `0.0.0.0`, prints a warning, and is refused without a
`--publish`. This keeps a host-wide exposure from being inferred from a typo or
from an unrelated profile default. Docker remains the source of truth after a
start: `status.published_ports` reports the bindings Docker actually applied.

## `console reset`

Sends QMP `system_reset`. It checks the guest the same way as `sendkey`: managed
by this profile, state directory matches, container running. It is also on the
TrueNAS front.

## Console QMP connections are short-lived

QMP serves one client. The former pwmcp recorder held that client for its
whole run, so the VM tool's own `sendkey`, `reset`, `screendump` and `stop`
verbs could not work at the same time. The recorder now opens one QMP
connection per poll and one per queued command, uses it, and closes it. Every
call has the recorder's `--qmp-timeout` (30 seconds by default).

This also lets `console type` and `console ctl` coexist with the recorder.
The cost is one local Unix-socket connect per poll, which is negligible next
to a screendump and image comparison.

## Status has a scalar QMP state

`status` keeps `qmp_status` (the complete QMP `query-status` object) and adds
`qmp_state`, its scalar `status` value, while the guest runs. A consumer wait
loop can therefore poll one stable field instead of parsing a nested object,
and stopped containers report `null`. This is an additive JSON change: existing
keys and their shapes stay the same.

## Screendumps are PPMs inside the state directory

`console screendump` asks QEMU for a PPM and accepts only one simple filename.
The file is resolved inside `--state-dir`, never from a caller-supplied host
path, because the QEMU container sees `/state` rather than arbitrary host
paths. The output is P6 PPM and an existing file is refused. Consumers that
need pixels decode it themselves; the internal PNG recorder name remains hidden
and is not a public screendump destination.

`console text --engine vmscreen` is exact only when `vmscreen` is installed for
the Python that runs vm-lab on the host (or its executable is on `PATH`). A
host-package absence is not a vm-lab code failure: the forced engine reports
why it cannot run, while `auto` can fall back to OCR.

## Recorder frames pass through the state directory

QEMU runs in a container with only `/state` writable. A host-side output path
inside `--out` is therefore not visible to QEMU. The recorder asks QEMU for a
PNG at the hidden temporary name `/state/.vm-lab-console-record.png`, reads
it with Pillow as RGB, and saves a kept frame in `DIR/frames/`.

The hidden name cannot be requested by `console screendump`, whose filename
rules require an ordinary visible name. An already existing temporary file is
refused rather than overwritten. Each poll creates the file itself with
`O_EXCL` (mode 0600; QEMU runs as the same user, so the recorder must too, and
overwrites it in place) and remembers its device and inode. If QEMU replaced the
file by a rename, a regular file of the recorder's own uid at the name is adopted
after the successful screendump; anything else stays foreign. The file is removed after every read and in the
recorder's final cleanup, including error exits, but only while the path still
has that identity: a file another recorder or process put at the name is never
deleted, and at a poll it makes that poll a skipped one. Pillow is imported
only by `console record`; the other console verbs do not need it.

Transient console failures are tolerated by skipping and counting. A QMP
screendump error or an unreadable/truncated PNG skips one poll and sleeps for
the normal interval; any successful poll resets the counter, while ten
consecutive failures end the recording with an explicit reason. This matches
the old recorder's behavior during mode changes and boot transitions without
letting a dead screen path spin forever. A queued command failure is recorded
in `keys.jsonl` and does not stop the recording. Stop-on-exit is armed only
when the validated recorder loop is ready to run: refusing a conflicting
temporary file or failing to import Pillow must not power down a guest that
this invocation never recorded.

## Two key tables, one set of names

The key table behind `console type` (US-layout ASCII to QEMU key names, in
`vm_lab.console`) and the key table of `libraries/vmscreen` (its `send` verb)
are deliberately two copies. `cli`, `core`, `console` and `text` do not import
vmscreen (the CLI runs it as a subprocess for screen text), while the driver
module `vm_lab.guest` imports vmscreen's `keys` table and adds no third table.
`console type` therefore still works without vmscreen. Both tables must list the same key names. The tests
cannot compare them mechanically: `libraries/vmscreen/docs/cli-surface.json`
names the `--keys` option but not the key names, so the rule is stated here and
checked by review when either table changes (vmscreen backlog VMS-BL-03, closed by this rule).

## No process killing

The former standalone launcher owned its QEMU process and kept a pidfile so it
could signal QEMU as a last resort. The VM tool starts QEMU in a managed
container and has a graceful `stop` verb. `--stop-guest-on-exit` calls that
same stop path for cap, max-runtime and error exits, but not for an explicit
`console ctl --quit`, which only ends the recorder. Without the option the
guest remains running. The recorder never kills a pid. SIGTERM and SIGHUP end
the recording cleanly; the first one claims the stop, and every further
SIGTERM or SIGHUP is ignored until the guest stop and `DONE` are finished, so a
repeated signal (a supervisor that retries) cannot abort the stop and leave the
guest running. A failed stop is reported on stderr and never changes the
`DONE` reason or the exit status.

The launcher has two distinct explicit QEMU-exit paths. `quit` sends QMP
`quit`; QEMU exits itself and vm-lab waits for the container to stop.
`force-stop` is the separate Docker `kill` fallback for a guest whose QMP is
wedged. Neither signals a host PID, neither removes state, and `destroy`
remains the separate container-removal verb.

## The display device is an explicit choice

Standard VGA and `virtio-vga` are not interchangeable for every guest:
TrueNAS's kernel console produced garbage screendumps with standard VGA under
QEMU 10. A silent default would make every consumer inherit whichever choice
the first consumer needed. Generic starts therefore require
`--display-device {std,virtio}`. TrueNAS keeps its historical `std` device,
and its fixed profile does not expose the new option. `virtio` adds the same
`-device virtio-vga` the removed private launcher used.

## Raw bases and reflink clones

Decided 2026-11-17 (AGENTS.md "Directory conventions and VM files"). `start`
has two disk models, chosen by `--base-format` (default `auto`: the first four
bytes, `QFI\xfb` is qcow2, anything else raw).

- **qcow2 base (unchanged).** The base is bind-mounted read-only into the QEMU
  container and the guest writes to a qcow2 overlay in the state directory. The
  generated script and the `docker run` arguments are byte for byte what they
  were, because TrueNAS depends on them.
- **raw base.** The guest's disk is `<state-dir>/disk.raw`, a reflink copy of the
  base made once on the host with `cp --reflink=always -- <base> <state>/disk.raw`.

Why raw: on btrfs a raw file reflinked from a base costs no space and no time
until the guest writes, needs no `qemu-img` chain to keep alive, and a clone is
an ordinary file that can be copied, promoted or deleted on its own. A qcow2
overlay ties the guest to its backing file for good.

Why the base is not mounted: nothing in the container needs it. Mounting it
would let a run (or a QEMU bug) open the shared base for writing, and would tie
the run to a bind-mount path that has to be translated to a host path. The base
is only ever a `cp` source, so the container gets one writable mount, the state
directory. A symlink is refused as a raw base, so the file that is copied is the
file that was named.

Why `cache=unsafe` always: a raw run disk is disposable. Relaxed fsync is the
estate default for such disks. A host crash may corrupt one; killing QEMU does
not, because the host page cache survives it. Anything that judges storage
durability must not use this model.

Why the clone failure is loud: `cp --reflink=always` fails on a different
filesystem or one without reflinks (`Invalid cross-device link`, `Operation not
supported`). Silently falling back to a full copy would turn an instant clone
into minutes of IO and a doubled disk footprint, and would hide a misplaced
base. `start` exits 1 with one line naming both paths and the cause and removes
any partial `disk.raw`, so the state directory is still empty for a retry.
`--allow-full-copy` is the explicit opt-in: it retries once with
`--reflink=auto` and prints `[disk] full copy of <base> (no reflink possible)`.
The clone happens before firmware is staged or `runner.json` is written, and
only on a first start; `--resume` reuses `disk.raw`. The copy is written to
`.disk.raw.partial` (`.<name>.raw.partial` for a promote) under umask 0077 and
renamed onto its final name only after `cp` succeeded and the size matches, and
the temporary file is removed on any failure that raises an exception,
including Ctrl-C, so the final name is either complete or absent and never
exists with the base's mode. `disk promote` turns SIGTERM and SIGHUP into an
exception for the length of the command (first signal only; later ones are
ignored during cleanup; handlers restored afterwards), so a killed promote
removes `<name>.raw`, the digest and both partials like Ctrl-C does. `start` does
not: a start killed by SIGTERM, and any command killed by SIGKILL, leaves the
hidden `.<name>.partial` behind, a retry refuses it, and the operator removes it
by hand (the refusal says so). Wrapping `start` was rejected as machinery for a
rare case; it runs the same copy but its state directory is still empty for a retry.
A full copy of a large base holds the start admission lock for its whole
duration (up to the one-hour copy timeout), so another `start` is refused as
"in progress" meanwhile; a reflink is instant and does not.

State: `runner.json` records `disk_format`. For raw it records the base path and
its size for information only: a raw guest no longer depends on the base file
once it is cloned, so a resume ignores those two values and works even when the
base was renamed, replaced or deleted (everything else, including the format,
is still compared). A qcow2 guest records the base's device, inode, size and
mtime, and a changed base blocks its resume. A guest
recorded before this change has no `disk_format` and resumes as qcow2. A resume
whose recorded and requested formats differ is refused, naming both. The
fixed-size TrueNAS front keeps qcow2 as its default and does not open the base
file unless `--base-format` is given.

Why `disk promote` needs a stopped guest: QEMU holds the raw file open and
writes to it, so a reflink of a running guest's disk is a crash-consistent
snapshot at best and a torn image at worst. The check looks for any running
managed container, of any profile, whose state label matches the state
directory; a Docker failure while asking is an error, not "stopped". The check
and the copy run under the same admission lock a `start` takes, so a
`start --resume` cannot boot the disk in between. The lock is held until the
promotion is finished, that is also while the copied file is hashed (a read of
the whole image), so every `start` is refused as "in progress" for that time;
the lock is simple and the wait is the cost of a stable check. Promotion
reflinks `disk.raw` to `<dest>/<name>.raw`, hashes the final file (streamed in
1 MiB chunks, so the digest is of the bytes that were written), writes
`<name>.raw.sha256` in `sha256sum` format and sets both to 0444. It refuses to
overwrite and removes both files if any step fails, so a half-promoted base
cannot be mistaken for a good one.

### Golden directories co-locate private material

The flat promote layout serves public, non-secret bases in `vm-images/`. A
golden can instead bake credentials into its disk, so splitting image and
secret sidecar between a shared public folder and a project folder would make
the safe layout depend on human memory. `disk promote --golden` writes one
self-contained directory: material (`source.raw` or `source.raw.zst`), its
checksum and optional `secrets.toml`. The directory is 0700 and files are 0600.

The secrets input is validated by metadata only: a regular, caller-owned,
exact-mode-0600, non-symlink file. vm-lab copies bytes for placement but never
opens them to parse, inspect or print contents. The complete directory is
assembled under a hidden partial and renamed into place, so a failure does not
leave a half-golden. `--zstd` is explicit because compression changes the
stored filename and the hash subject; the host `zstd` tool is required. The
default flat layout is untouched.

## Boot inputs are a record, not identity

The disk and the firmware variable store **are** the guest. A boot order and an
attached ISO are only *how one start boots it* (VML-BL-15, VML-BL-20). They
therefore sit in
`runner.json` beside `serial_console`, as records of the last start, and a
resume accepts any boot order and may attach no media:

- an install start (`--boot-order dc` + installer media) resumes with `c` and no
  media, booting the disk the installer just wrote. This is the whole point: the
  old rule made a valid, installed guest unresumable, and the recipe had to keep
  a builder ISO attached to a finished install (VML-BL-20).
- the record follows the start that did it, like the serial-console record:
  `boot_order` is written only for `dc` (absent means `c`) and rewritten or
  dropped by each resume, so `runner.json` never claims a boot the last start
  did not do.
- media is recorded (path, device, inode, size, mtime, SHA-256) and, when a
  resume supplies media, still compared exactly as before: a different ISO is
  refused, also after any number of media-less resumes. A media-less resume
  attaches no CD-ROM and **keeps** the recorded entry, so the comparison still
  has something to compare against, and the recorded file need not exist for
  that start to work.

  **Deleting the recorded media is irreversible for that guest.** `rebind-media`
  can move the record to a new path only while the recorded file is still present
  and unchanged, and a resume that names a re-downloaded copy is refused as
  different media (its inode and mtime differ), while a media-less resume keeps
  the entry — so once the recorded file is gone or replaced, no start of this
  guest can ever attach media again. Keep the ISO if the installer may ever be
  booted again in this guest (a rescue boot, a second install pass); abandon the
  state directory only if the disk may be lost.
- `--boot-order dc` still needs media on **that** start: `dc` with no CD-ROM
  would boot the disk anyway, so accepting it would silently mean `c`.

What a resume still compares exactly: the guest identity fields of
`runner_manifest`. Both media and firmware are compared as file identity — path,
inode, size, mtime and SHA-256 — and media also keeps its recorded device number,
while for the **source OVMF code and variable template** the device number is
tolerated (a changed `/dev` entry is not a changed firmware); their bytes and
metadata must still match. A repackaged or re-extracted OVMF source therefore
refuses a resume, which is why the refusal names the differing field (see
`check_runner_manifest`).

Why not a separate "identity" record: the alternative considered was splitting
`runner.json` into a compared identity and a start record, or a distinct
`--install` verb that owns the transition. Both add a second file or a second
code path for one decision (which inputs belong to the guest), and the whole
manifest already needed exactly this treatment for the serial console
(`SERIAL_CONSOLE_KEY`); `RECORDED_START_KEYS` is that list, and any future start
input belongs there rather than in a new mechanism.

Why a refusal for root starts (VML-BL-14): the container runs as the invoking
host UID (`--user <uid>:<gid>`), so a root invocation would run QEMU as container
UID 0 behind an otherwise hardened container. `start` refuses
`os.getuid() == 0` first, in both modes and for every profile, before the
admission lock, before any Docker call and before anything is written; there is
no override flag, because an override would be a passwordless way back to the
one configuration the hardening contradicts. The UID is read through
`current_uid()`, a seam the tests patch so they state the UID instead of
inheriting the gate's.

## Screen text: three engines, one poll loop

`console text` and `console wait-for-text` (module `vm_lab.text`) read the
screen as text with three engines, because no single reader covers every screen:

- **serial** reads `<state>/serial.log` with `vmscreen text --source serial`.
  **Why it is the exact-text source of UEFI guests:** OVMF shows a graphical
  framebuffer (GOP), never the VGA text buffer, so the vmscreen VGA engine
  finds no text and OCR needs a sidecar; but a guest with its console on
  ttyS0 prints everything it says, exactly, into the serial log. vmscreen
  already renders the stream (escape sequences stripped, CR/BS applied), so the
  VM tool adds no terminal handling of its own. **When `auto` uses it:** QEMU is
  given `-serial file:/state/serial.log` for EVERY guest, so the file existing
  says nothing about `--serial-console`; a TrueNAS or BIOS guest that merely
  prints to ttyS0 would otherwise shadow the VGA and OCR engines on every poll.
  The launcher therefore records `"serial_console": true|false` in `runner.json`
  at each start (it is a record, not part of the resume identity; a resume
  rewrites it to the value of that start), and `auto` uses the serial engine
  only when it says true and the log exists. A state directory without the
  record means false. `--engine serial` is the explicit choice and works for any
  guest whose log exists. `auto` also needs text in the log (after the mark): an
  empty result means "not yet", never a wait failure by itself, so the next
  engines get their turn.
  vmscreen connects to QMP for every `text` call, serial included, so the guest
  must be running.
  The one deliberate exception is a first-boot password block: because serial
  captures are copied as evidence, vm-lab replaces the exact generated password
  line with `[redacted: first-boot root password]` before returning screen text.
  It does not rewrite `<state>/serial.log`, which remains raw evidence and must
  be kept like a password; the producer writes the block through
  `/run/issue.d/50-dr-root-password.issue`, which `serial-getty@ttyS0` reprints
  until the first root login.

- **vmscreen** reads the VGA text buffer through QMP and cross-checks it
  against a screendump, so the text is exact, not recognised. It applies only
  while the guest is in an 80+ column VGA text mode (SeaBIOS, a boot loader
  that stays in text mode); not for Linux's framebuffer console.
- **OCR** takes a PNG screendump through the VM tool's own QMP path
  (`/state/.vm-lab-console-text.png`, refused if it exists, removed in every
  path) and recognises it with `pwmcp ocr`. It works for graphical screens
  (UEFI GOP, framebuffer console, themed GRUB) but is only as good as the OCR,
  so a pattern that triggers a keystroke should be a distinctive line.

**Engine order.** `auto` tries serial first (exact and cheap: a file read), then
vmscreen, then OCR (the only one that needs a sidecar and a screendump). It uses
OCR where vmscreen reports that no exact source applies or that its text is
unverified. If vmscreen cannot be started at all, `auto` says so once on stderr
and uses OCR only (the serial engine also runs through vmscreen, so it is off
too); with `--engine vmscreen` or `--engine serial` that is an error. When the
log exists but is still quiet and OCR cannot work, `auto` returns the empty
serial text with one stderr note (vmscreen's own last-resort rule) so a wait
keeps polling.

**Mark semantics.** A serial log accumulates across boots and resets, so a wait
for `login:` can be satisfied by the previous boot. `console mark` prints
vmscreen's mark of the log's current end (offset plus inode and head/tail
fingerprints, so a truncated, replaced or rewritten log is refused rather than
re-read from a wrong offset); `--since-mark` passes it to every serial read.
A `wait-for-text` without a mark takes one at its start, before its first read
(a failing implicit mark is an error, never a silent unmarked wait), so with
`--engine serial` it sees only text written after the wait began. In `auto` that
promise is weaker: a quiet serial log falls through to VGA and OCR, which read
the current screen and may still show text from before the wait; a strict wait
uses `--engine serial`. A mark whose log was truncated or replaced makes vmscreen
exit 4, the same code as "no source applies"; the VM tool tells them apart by
vmscreen's reason and fails closed (exit 1, "the serial log was truncated or
replaced since the mark was taken") for an explicit or implicit mark, in `auto`
and forced alike, because such a mark can never apply again. While serial
applies, each `auto` poll costs one extra vmscreen call (a QMP connection)
before VGA and OCR. `--since-start` was deliberately not
added: the implicit mark is that, and a second spelling would only invite a
disagreement about "start". Only the serial engine can honour a mark; the others
ignore an explicit one with one stderr note. A mark taken after the action it
should precede loses that action's early output: take it first.

**Why the CLI uses vmscreen as a subprocess, and where it comes from.** The
launcher modules `cli`, `core`, `console` and `text` remain usable without
vmscreen: the CLI runs it as a subprocess, so a machine without it degrades to
OCR instead of breaking the other verbs, and QMP stays strictly sequential
(QMP serves one client, so the VM tool never holds a connection while vmscreen
connects). The separate driver module `vm_lab.guest` imports only vmscreen's
standard-library `qmp`, `keys`, `sources` and `serialtext` modules; those do
not import `cli-extended`. `cli` does not import `guest`, so the CLI's
degradation is unchanged.

vmscreen must be **installed**: `pip install` of `libraries/vmscreen` (an
editable install is enough). It does not run from a bare source tree, because
its CLI takes its version from the installed `vmscreen` distribution
("distribution 'vmscreen' is not installed"); the VM tool does not paper over
that by editing `PYTHONPATH`. Once per run the tool probes the `vmscreen`
executable on PATH with `text --help` (that must exit 0 and list
`--qemu-dump-dir`, so a missing install and an older copy without the option,
added by VML-03a, are both failures with a reason). If that probe fails, or
there is no such executable, it probes `python -m vmscreen` of the Python that
runs the VM tool the same way: a stale or broken script on PATH must not hide a
working module install. The first form that passes is kept. Only when both fail
is vmscreen "not available"; `auto` then says so once (naming both reasons) and
uses OCR, and `--engine vmscreen` is an error. Nothing is probed again, and
`--engine ocr` never starts the probe.

**Order of checks per poll.** Read the screen; `PATTERN` first (a match wins
over everything else on the same screen); the fail patterns; the boot-loop
counter; the timeout; then sleep. The loop counter counts transitions from
"not on the screen" to "on the screen". Only a successfully read screen moves
that state: a menu that stays up for many polls counts once, and a poll that
failed or on which the forced engine cannot read the screen (unverified,
graphical) is "unknown" and leaves the state unchanged. In `auto` the engine
may change between polls (vmscreen, then OCR); an OCR misreading of the loop
pattern can then look like the menu going away and coming back, so prefer a
pattern OCR reads reliably, or force one engine. The last sleep is shortened to
the deadline and there is one last poll at the deadline. Every external call
of a poll (the vmscreen probe and run, the QMP screendump, `pwmcp`) is bounded
by the time left to the deadline, with a floor of one second; a subprocess that
hits its limit is a skipped poll, so a hung reader ends in exit 3 shortly
after the deadline. The bound is re-taken before each call of a poll (the
reader turns the time left at the start of the poll into a deadline and
subtracts what earlier calls of the same poll used), so a slow first call
shrinks the next one; the one-second floor can still add up to one second per
call after the deadline has passed. Usage errors (exit 2) print no
JSON object even with `--json`. `console text` has no deadline and keeps the fixed
defaults (30 s probe/QMP, 90 s vmscreen, 120 s pwmcp).

**Failures.** A failed read is skipped and counted; ten in a row end the wait
with exit 1 and the last error. An engine that cannot work from the start is
an immediate exit 1 instead of ten retries: vmscreen that cannot start with
`--engine vmscreen`, `pwmcp` missing from PATH, or a `pwmcp ocr` call that
fails before OCR has ever worked (typically: the sidecar is not enabled). That
last rule is by design: a transient failure (a busy sidecar) on the very first
OCR call is also an immediate error, because it cannot be told from a sidecar
that was never enabled; after one successful OCR read, `pwmcp` failures are
skipped polls (exit 2 of `pwmcp`, "no sidecar configured", is always immediate).
Every error ends as one `vm-lab: <message>` line on stderr and exit 1, and with
`--json` also as one `{"result": "error", "error": "<message>"}` object on
stdout (both verbs). The exit codes (0 matched, 1 error, 2 usage, 3 timeout, 4 fail pattern, 5 boot
loop) are module constants and are named in both verbs' `--help`.

## Open items (not built yet)

- None for the console verbs: boot-loop detection is `console wait-for-text
  --loop-pattern`.
- Failure injection: no verb cuts power, drops a disk, or corrupts the overlay
  on purpose.
- Serial boot-menu setup: nothing puts a boot menu on the serial line, so a menu
  can only be checked by screenshot (`console screendump`) and keys
  (`console sendkey`).
- The Debian install harness (`scripts/debian-install-v2/testing/vm/vmctl`,
  BIOS only, no keyboard control) can move to this tool later.
