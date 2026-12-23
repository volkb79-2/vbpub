# vm-lab

A general launcher for QEMU guests without KVM. Each guest runs in its own
Docker container under a selected systemd slice, with UEFI firmware (OVMF), a
per-guest firmware variable store, a copy-on-write overlay over a read-only
qcow2 base disk or a reflink clone of a raw base disk, optional extra disks and
media, and a QMP socket for keys, screenshots and reset. The default mode runs
from a cockpit container; `--plain-host` runs directly on a local Docker host.

A *profile* carries every product-specific value (labels, names, sizing,
ports). `truenas/unchained/tcg_vm.py` is one profile front. A project without its
own front uses the command line here.

Two TrueNAS traces remain in the launcher, on purpose, because the host cap is
shared: the registry of known VM labels (`KNOWN_VM_LABELS`) lists the TrueNAS
label so TrueNAS guests are counted, and the start lock file keeps its
historical TrueNAS filename so a TrueNAS start and a vm-lab start take the same
lock. See the [design guide](docs/DESIGN-GUIDE.md#one-lock-and-one-cap-for-every-profile).

The tool owns no VM state. Every verb that touches a guest takes `--state-dir`,
and the project that owns the VM keeps that directory in its own
`scripts/<project>/vm-lab/<vm>/`.

vm-lab is a top-level project of the repository (`vm-lab/`): the Python package
`vm_lab` in `src/` (`core`, `console`, `text`, `guest`, `cli`), the console script
`vm-lab`, and the QEMU container image context in `src/vm_lab/qemu-image/` (package data: the wheel carries it).

Start with the [consumer guide](docs/CONSUMERS.md). The reasons behind the
design are in the [design guide](docs/DESIGN-GUIDE.md).

## Install and run

| Form | Command |
| --- | --- |
| Bare checkout, nothing installed | `vm-lab/vm-lab <verb> ...` (a shell wrapper: it puts `vm-lab/src` on `PYTHONPATH` relative to itself and runs `python3 -m vm_lab`) |
| Editable, into the estate venv | `/opt/mdt/venv/bin/python -m pip install -e vm-lab` |
| Wheel | `python -m pip wheel --no-deps vm-lab`, then `pip install` the wheel |
| Module | `PYTHONPATH=vm-lab/src python3 -m vm_lab <verb> ...` |

`pip install` puts the `vm-lab` command in the venv's `bin/`; that directory
must be on `PATH` (the estate venv's `/opt/mdt/venv/bin` is). The dependency
`vmscreen` (exact screen text) is a separate wheel of this repository: install
`libraries/vmscreen` first (released as `vmscreen-v0.1.0` on GitHub Releases, not
on a public index, so a plain `pip install vm-lab` cannot find it; install the
vmscreen wheel first, or use `--no-deps` for the vm-lab wheel and install
vmscreen from its checkout). The CLI still invokes vmscreen as a subprocess for
screen text and falls back to OCR when it is unavailable. The driver module
`vm_lab.guest` imports vmscreen's `qmp`, `keys`, `sources` and `serialtext`
modules directly; those modules need no `cli-extended`, and `cli`, `core`,
`console` and `text` never import `vm_lab.guest`. The wrapper does not add
vmscreen: it must be installed where `python3` runs, or on `PATH`.

The QEMU image is built once per Docker host with `vm-lab image build` (see
below); `start` finds it by its tag.

## Command line

```
vm-lab <verb> [options]
```

| Verb | What it does |
| --- | --- |
| `image build` | Build the QEMU image with `docker build` on the packaged `qemu-image/` (Debian trixie-slim, `qemu-system-x86`, `qemu-utils`; no OVMF, no KVM, no privileges). `--tag TAG` (default `vm-lab-qemu:local`), `--context DIR` (override; default is the `vm_lab/qemu-image` directory next to the module, which a checkout and an installed wheel both carry). |
| `start` | Admit and start a guest. Needs `--name`, `--base-disk`, `--ovmf-code`, `--ovmf-vars`, `--state-dir`, `--memory-mib`, `--cpus` and at least one `--forward`. Add `--plain-host` when it runs directly on a local Docker host. |
| `status` | Print container state as JSON, plus `disk_format` (`raw` or `qcow2`), `disk_file`, Docker's `published_ports`, and `qmp_status` plus the scalar `qmp_state` when the guest is running. |
| `disk promote` | Publish a stopped guest's raw disk either as the default flat base (`<name>.raw` plus 0444 `.sha256`) or, with `--golden`, as a private self-contained directory (`source.raw` or `source.raw.zst`, its `.sha256`, and optional `secrets.toml`). Both modes hold the start admission lock while copying and hashing. See [docs/CONSUMERS.md](docs/CONSUMERS.md#start-from-a-raw-base). |
| `stop` | Ask the guest to power down (ACPI) and wait. Never force-kills. |
| `force-stop` | Terminate an unresponsive guest that ignores ACPI (no logind, a panic, a wedged install). Verification and refusal rules are the same as `terminate-paused`, but the guest's QMP state is not required to be `paused`: a guest too wedged to answer QMP at all is exactly this verb's case. State is kept. |
| `quit` | Send QMP `quit` to a managed running guest and wait for QEMU to exit. This asks QEMU itself to quit and never issues `docker kill`; `force-stop` is the separate kill path for an unresponsive QEMU. State is kept. |
| `terminate-paused` | Stop the QEMU process of a guest QEMU reports as paused. State is kept. |
| `destroy` | Remove a stopped container. Disk and firmware state are kept. |
| `rebind-media` | Point a stopped guest at an ISO with identical bytes at a new path. |
| `console screendump` | Save the current screen as a PPM (P6) file in the state directory. `--filename` must be one simple filename, never an absolute or nested path. |
| `console sendkey KEY` | Send one QEMU key name or a hyphen-separated combination. QMP `send-key` reaches the guest's VGA keyboard only. A console program that draws *and* reads on the serial chardev (the TrueNAS installer's ncurses TUI on `ttyS0`, measured 2026-12-22) ignores it: the serial log does not change by one byte. Write the bytes to the serial socket instead (`vm_lab.guest.Guest.serial_write`, or `console serial` interactively); see "Serial console input is not `sendkey`" below. |
| `console reset` | Hard-reset the guest (QMP `system_reset`), like the reset button. |
| `console serial` | Attach the terminal to the guest serial socket. Leave with Ctrl-]. |
| `console type` | Type US-layout ASCII text through QMP `send-key`; the whole text is validated before any key is sent. |
| `console record` | Run the changed-frame recorder in the foreground; it also executes commands queued with `console ctl`. |
| `console ctl` | Queue keys, text, a QMP command, or `--quit` for a running recorder. `--keys`/`--type` are VGA-keyboard input (see "Serial console input is not `sendkey`"); `--qmp-json` reaches QMP's own commands such as `{"execute":"eject"}`. |
| `console mark` | Print a mark token (the only stdout line) for the current end of the guest's serial log (`<state-dir>/serial.log`; QEMU writes it for every guest, so this works whenever the log exists). A stale mark (log truncated or replaced since) is an error, exit 1. |
| `console text` | Print the current screen as text once: the serial log (exact; guests started with `--serial-console`), else exact VGA text through vmscreen, else OCR through `pwmcp ocr`. |
| `console wait-for-text PATTERN` | Poll the screen text until `PATTERN` (a regular expression) shows up; also stops on a fail pattern or a detected boot loop. With `--engine serial` it sees only text written after the wait began; in `auto` only while the serial log has new text (see `--since-mark`). |

`--state-dir` is required on every verb that takes it (all except `destroy`).
`status` opens the supplied directory exactly once. On a fresh first start,
vm-lab creates the directory-owned regular file
`.vm-lab-state-identity` (format `vm-lab-state-identity-v1`, mode 0600) with a
random 32-byte nonce. Its Docker label is versioned: `v2:` followed by a
SHA-256 over a fixed domain and that nonce. Pathname, device and inode are not
part of the durable identity, because an inode may be reused after deletion.
Every start path that may create that nonce first confirms that this exact
container name is absent with a container-scoped Docker inspect. A confirmed
container or an indeterminate inspect refuses before the nonce is written.
The nonce is read through the descriptor, not by reopening the supplied
pathname. Disk entries are inspected relative to the same descriptor, and the
running QMP probe connects through
`/proc/self/fd/<descriptor>/qmp.sock`; the descriptor stays open until that
probe and its final checks finish. A path that is missing or not a directory,
or one that belongs to another guest, or a legacy/unversioned label is a hard
error: `status` exits non-zero with `RunnerError` and emits no status JSON.
An unreadable or permission-denied directory reports
`cannot inspect state directory …`; a mismatched directory names both the
supplied and resolved paths.

An unprefixed 64-hex label is legacy/unversioned and is never treated as
evidence of identity. A running guest carrying one also makes
`guests_running_on_state_dir` refuse rather than return an empty result, so
live-disk promotion cannot silently proceed. The lifecycle verbs
`stop`, `terminate-paused`, `force-stop` and `quit` still reopen their QMP
paths after validation only while the container is running; that separate
family remains VML-BL-40. An already-stopped container takes its early return
instead.

**Legacy-container migration measured at this closure (2026-12-22):** exactly
one container carried `org.vbpub.vm-lab.state-dir-sha256`:
`p16-swap-2355` (container `0e675a3b…`, started
`2026-12-15T00:51:03Z`, `Running=true`, a live swap-install guest). Its state
directory is the host path
`/home/vb/mdt-cockpit-vbpub-tmp/swap1-20261214/scripts/debian-install-v2/vm-lab/p16-swap-2355/vm-stage1`;
that path is not reachable from the devcontainer, so neither the old nor the
new identity could be recomputed there. No claim is made about any other
container.

For that measured guest, let the live install finish, then stop it with the
pre-v2 launcher that created it (the new launcher refuses an untrusted legacy
identity). The current `destroy` verb can remove the stopped container and
preserves the state directory. On the host that owns the directory, run
`start --resume --adopt-unversioned-state` with the same base, firmware,
network, placement, image and ports. That explicit flag is the migration
boundary: it creates the new state-owned nonce after the old container is gone
and recreates the container under a v2 label. The old path-only label is
never accepted as identity. If the guest cannot be completed safely, preserve
its output and recreate it instead; there is no automatic migration.

One residual is deliberately documented: a separate directory whose identity
file is copied, reflinked or hard-linked with the same nonce has the same
identity. A backup restore, whole-state-directory clone, or malicious same-user
copy can therefore preserve identity across two directory objects. A rename
of the same directory retaining the file is the same logical state, not a
collision. This residual, together with the measured legacy container above,
keeps VML-BL-36 OPEN even though reusable pathname/device/inode coordinates no
longer determine identity.

### Serial console input is not `sendkey`

Two channels exist and they are not interchangeable. `console sendkey`, `console
type` and `console ctl --keys/--type` all inject through QMP `send-key`, which is
the VGA keyboard. The serial chardev socket (`<state-dir>/serial.sock`, QEMU
`server=on,wait=off`) is the other channel: bytes written there go to the guest's
`/dev/console` when the kernel command line names `console=ttyS0`.

A boot loader reads the VGA keyboard, so `sendkey` drives a GRUB menu. A serial
console *application* reads the chardev: an ncurses program started on `ttyS0`
(the TrueNAS installer, measured 2026-12-22 on `truenas-l1-2710`) sees nothing
from `sendkey` and repaints nothing, so a `sendkey` sequence that "did nothing"
does not prove the guest is stuck. To steer one from a script, send raw bytes
(`\x1b[A`/`\x1b[B` arrows, `\t`, `\r`, ` `) to the serial socket, or use
`vm_lab.guest.Guest.serial_write`; read the result with `console text --engine serial`.

### Booting the installed disk after an install

An installer boot records `boot_order: "dc"` in `runner.json` (CD-ROM, then
disk), so the guest's own reboot lands back in the installer's boot menu while
the medium is still attached. Two ways to boot the installed disk from there:
the recorded route, `stop` then `start --resume` (whose default `--boot-order c`
boots the disk and keeps the recorded media), or, without a restart, eject the
medium in the running guest: HMP `info block` names the device (`ide2-cd0` on
the TrueNAS profile) and `vm_lab.qmp_human_monitor_command(qmp_sock, "eject -f
ide2-cd0")` opens the tray; a bare HMP `eject` fails with `block device name
expected`. Measured 2026-12-22 on `truenas-l1-2710`: after that eject the
installed `27.0.1` booted from `boot-pool/ROOT/27.0.1` with no further action.

### Start one guest on a test host

Run this outside a cockpit container, with a local Docker daemon. The
`--plain-host` flag is the explicit declaration that vm-lab is on the Docker
host; vm-lab never guesses the mode from files such as `/.dockerenv`. Without
the flag the default cockpit path is unchanged: `start` self-inspects the
calling container to translate bind paths and chooses the host cgroup inspector.
With the flag it skips both container lookups, uses the local paths directly,
and reads the loaded systemd slice and cgroup from the host.

Prerequisites:

- run the command below from the repository checkout, whose `libraries/cowtree`
  resolver and `vm-lab/vm-lab` wrapper the recipe uses (a git checkout: the
  shared admission lock lives in its Git directory; from a plain source copy, add
  `--lock-dir DIR` with one directory that every guest on the host shares);
- Python 3.11 or newer, as required by vm-lab;
- a reachable local Docker daemon;
- run vm-lab as an unprivileged user in the `docker` group, never as root:
  `start` refuses `os.getuid() == 0` before any Docker call and before it writes
  anything, because the container runs as the invoking UID and the guest's QEMU
  would be container UID 0. There is no override flag (VML-BL-14);
- the QEMU guest image, either built as the local `vm-lab-qemu:local` tag with
  `vm-lab/vm-lab image build` or named by `VM_LAB_QEMU_IMAGE`;
- the host OVMF code and variable template (Debian package `ovmf`; the guest
  image does not ship them; without root, `apt-get download ovmf` and
  `dpkg-deb -x` into a job directory work) at
  `/usr/share/OVMF/OVMF_CODE_4M.fd` and `/usr/share/OVMF/OVMF_VARS_4M.fd`. For
  a **Secure Boot** guest use the SB-capable pair instead of these two — see
  [Secure Boot firmware](#secure-boot-firmware) below. The plain pair boots with
  Secure Boot DISABLED and proves nothing about it; picking the wrong pair
  silently produces a non-SB guest.

Choose one exact guest token and reuse it unchanged in the container name, state
directory basename, network name, and every teardown command. Use plain ASCII
letters, digits and hyphens for the token, including at least one hyphen: plain-host
mode requires it so an all-hex token cannot also match an unrelated Docker ID
prefix. Do not use wildcards or discover a guest by a prefix.

```sh
GUEST='<guest-name>'                 # exact token for this one run
# debian-rollback-specific; another topic replaces this line.
PROJECT=scripts/debian-rollback
STATE_DIR=$(libraries/cowtree/repo-path vm-lab --project "$PROJECT")/"$GUEST"
NETWORK="$GUEST-net"
SLICE="${CGROUP_PARENT_DEV_BACKGROUND:?host lease must set the loaded slice}" # selected by host policy
# debian-rollback-specific; another topic replaces this line.
BASE=$(libraries/cowtree/repo-path vm-images)/debian-13-generic-amd64.raw
# debian-rollback-specific; another topic replaces this line.
SEED=$(libraries/cowtree/repo-path iso)/debian-rollback-builder.iso
mkdir -p "$STATE_DIR"

docker network inspect "$NETWORK" >/dev/null 2>&1 ||
  docker network create --driver bridge "$NETWORK"

vm-lab/vm-lab start \
  --plain-host \
  --name "$GUEST" \
  --state-dir "$STATE_DIR" \
  --network "$NETWORK" \
  --cgroup-parent "$SLICE" \
  --max-concurrent-guests 1 \
  --base-disk "$BASE" \
  --base-format raw \
  --allow-full-copy \
  --ovmf-code /usr/share/OVMF/OVMF_CODE_4M.fd \
  --ovmf-vars /usr/share/OVMF/OVMF_VARS_4M.fd \
  --memory-mib 2048 \
  --cpus 2 \
  --cpu-shares 64 \
  --display-device std \
  --forward 2222:22 \
  --seed-iso "$SEED" \
  --boot-order dc \
  --serial-console
```

The network must be a dedicated user-defined network whose Docker driver is
`bridge`; vm-lab refuses `host`, `none`, `container:<name>`, and networks on
`macvlan`, `ipvlan`, or `overlay`. For a CIDATA
configuration image, add `--config-disk "$CONFIG_DISK"`; it is attached read-only
as a virtio disk.

### Secure Boot firmware

The OVMF pair above (`OVMF_CODE_4M.fd` + `OVMF_VARS_4M.fd`) is the **plain**
build: it boots with Secure Boot OFF. `start` still takes the pair you supply
and stages it into the guest state directory unchanged. Add `--secure-boot` when
the guest is meant to boot with Secure Boot ON: before taking the start lock or
calling Docker, vm-lab checks that `--ovmf-code` resolves to the `.secboot.fd`
build and that `--ovmf-vars` contains Microsoft's enrolled PK/KEK/db entries.
It refuses if either check fails and names the plain pair as the alternative.
Without `--secure-boot`, plain firmware remains legal.

The same Debian package `ovmf` ships the SB pair beside the plain one:

```sh
--ovmf-code /usr/share/OVMF/OVMF_CODE_4M.secboot.fd \
--ovmf-vars /usr/share/OVMF/OVMF_VARS_4M.ms.fd \
--secure-boot
```

- `OVMF_CODE_4M.secboot.fd` is the Secure Boot-capable firmware binary. The
  `OVMF_CODE_4M.ms.fd` name is a symlink to it — either works for `--ovmf-code`.
- `OVMF_VARS_4M.ms.fd` is the variable store with **Microsoft's certificates
  already enrolled** (the PK/KEK/db that a stock Secure Boot host trusts). That is
  what lets this repository's Debian-signed shim (`shimx64.efi`) and GRUB chain
  verify against firmware defaults without your own key ceremony. The plain
  `OVMF_VARS_4M.fd` ships an empty/placeholder store and will not verify a signed
  chain.
- Verify the pair you are about to use actually carries the Microsoft keys before
  a run, because a wrong pair fails silently as a non-SB boot:

  ```sh
  python3 - <<'PY'
  d = open("/usr/share/OVMF/OVMF_VARS_4M.ms.fd", "rb").read()
  print("Microsoft cert entries:", d.count(b"Microsoft Corporation"))  # want > 0
  PY
  ```

  (10 or more entries is the normal count. Zero means you passed a non-SB VARS
  file and the guest is not proving Secure Boot.)

To read the firmware's own Secure Boot state from inside the booted system, use
`mokutil --sb-state` (prints `SecureBoot enabled` / `disabled`). Confirm shim
loaded and the second stage verified from the serial console and `dmesg`.
Never infer SB from "the disk booted" — the plain firmware boots a signed disk
too; only the SB pair changes what the firmware will accept.

### Boot the installed disk after an install

The command above is the *install* start: it boots the installer ISO
(`--boot-order dc`) and the guest installs onto its own disk. Once the
installation is complete, the guest powers off (or `vm-lab/vm-lab stop` ends
it), and the same guest continues from its disk with the same name, state
directory and disk, and the media detached:

```sh
vm-lab/vm-lab start \
  --plain-host \
  --name "$GUEST" \
  --state-dir "$STATE_DIR" \
  --network "$NETWORK" \
  --cgroup-parent "$SLICE" \
  --max-concurrent-guests 1 \
  --base-disk "$BASE" \
  --base-format raw \
  --allow-full-copy \
  --ovmf-code /usr/share/OVMF/OVMF_CODE_4M.fd \
  --ovmf-vars /usr/share/OVMF/OVMF_VARS_4M.fd \
  --memory-mib 2048 \
  --cpus 2 \
  --cpu-shares 64 \
  --display-device std \
  --forward 2222:22 \
  --resume \
  --serial-console
```

That is the install command without the media options and without
`--boot-order dc`, and with `--resume`. `--config-disk` is **omitted here too**, which
is the point of this stage: resuming with no config disk is accepted and the
recorded `config_disk` entry stays in `runner.json`, so a later resume still
expects it. Repeat every `--data-disk-size` value of the install start, because
those are still compared. `--resume` accepts the omission of the media, attaches
no CD-ROM, keeps the recorded `readonly_media` entry in `runner.json`, and does not
need the recorded ISO file to still exist. The recorded boot order is replaced by
this start's (`c`, so the key is absent as on any disk boot). A resume that gives
`--readonly-media`/`--iso`/`--seed-iso` must name the recorded ISO exactly; a
different ISO is refused, also after any number of media-less resumes. A resume
that gives a *different* `--config-disk` is refused the same way: omitting one is
this stage, substituting one is an identity change.

**Keep the installer ISO if the guest may ever boot it again.** Deleting or
replacing it is irreversible for that guest: `rebind-media` can move the record
to a new path only while the recorded file is still present and unchanged, a
resume that names a re-downloaded copy is refused (its inode and mtime differ),
and a media-less resume keeps the entry in `runner.json`, so once the recorded
file is gone no later start can attach media again. (The reason is in the
[design guide](docs/DESIGN-GUIDE.md#boot-inputs-are-a-record-not-identity).)

**If you would rather start a fresh state directory than resume**, the directory
must be genuinely EMPTY when you start: a non-empty one is refused
(`state directory is not empty; use a fresh directory or --resume`) before the
container is created. Concretely, do *not* pre-copy the installed `disk.raw` into
the new directory to save the install — that is exactly what makes it non-empty
and what cost a run on 2026-12-12. Point `--base-disk` at the installed disk
instead: the create path reflink-clones it into the new directory and attaches no
media, so the install result is preserved without a copy.

The selected slice must be active and loaded. An inactive slice has an empty
`ControlGroup`, so vm-lab refuses it; the host lease must select one that is active
under host policy.

The container caps are 2 vCPUs (quota), CPU shares 64, guest RAM 2 GiB plus
512 MiB container overhead, zero swap, PID limit 128, all Linux capabilities
dropped, `no-new-privileges`, a read-only root filesystem, a 64 MiB
`noexec,nosuid` `/tmp`, and no host PID or IPC namespace. Ports are forwarded to
the guest inside the container network and are not published on the host.

Use one guest per host. `--max-concurrent-guests 1` makes the shared admission
lock count vm-lab and other registered profiles together; do not start another
managed guest on the same host while this one runs.

Teardown uses the same exact names; state is kept unless removed explicitly:

```sh
vm-lab/vm-lab stop --name "$GUEST" --state-dir "$STATE_DIR"
vm-lab/vm-lab destroy --name "$GUEST"
docker network rm "$NETWORK"
```

`stop` requests a guest ACPI shutdown and never force-kills. `destroy` removes
only the stopped, exact-name container. Remove the network only after no
container uses it. To resume the same guest in the state it was left in, rerun
the `start` command with `--resume` and the same base, firmware, network and
slice. Boot inputs are a record, not identity: the media may be omitted on
resume (see [Boot the installed disk after an install](#boot-the-installed-disk-after-an-install)),
and `--boot-order` may change between starts. A resume that names media must
match the recorded ISO exactly.

If QEMU reports the guest as paused, stop that paused QEMU process while keeping
state:

```sh
vm-lab/vm-lab terminate-paused --name "$GUEST" --state-dir "$STATE_DIR"
```

If the guest is otherwise unresponsive, including after a panic or a boot with no
working logind (where ACPI shutdown is ignored forever), terminate it while keeping
the disk and firmware state:

```sh
vm-lab/vm-lab force-stop --name "$GUEST" --state-dir "$STATE_DIR"
```

`force-stop` checks the same exact name and ownership label as `stop`, then
terminates the QEMU process and reports the QMP state it observed (`unavailable`
when the guest was too wedged to answer QMP, which is the case this verb exists
for). It never removes the container, so the disk survives and a following
`destroy` cleans up.

Use `quit` instead when QEMU is responsive and should exit itself:

```sh
vm-lab/vm-lab quit --name "$GUEST" --state-dir "$STATE_DIR"
```

`quit` sends QMP `quit`, waits for the container to stop, keeps the disk and
firmware state, and never calls `docker kill`. `force-stop` remains the
explicit fallback for a wedged QMP.

### Drive a guest from Python

`vm_lab.guest` is the driver API. It treats SSH as the command channel, the
serial log as the boot/failure channel, and short-lived QMP connections as the
machine channel. It is not imported by `vm_lab.cli`: the CLI's screen-text
path can still degrade to OCR when vmscreen is unavailable.

SSH credentials are a directory containing `id_ed25519` (the private test key)
and `known_hosts` (the base image's recorded host keys). The latter may contain
standard `known_hosts` lines or the installer's `DR-HOSTKEY <type> <base64>`
markers. `ssh_endpoint` re-keys them under the guest name, copies both files
into the driver's private directory, and enforces directory mode 0700 and file
mode 0600. An empty host-key file is refused: there is no trust-on-first-use.

```python
import json
import re
from pathlib import Path

from vm_lab.guest import Guest, attached_to_network, ssh_endpoint

state_dir = Path("/path/to/vm-lab/guest-name")
credentials = Path("/path/to/base/credentials")
private_dir = Path("/path/to/driver-private")
runner = json.loads((state_dir / "runner.json").read_text())

with attached_to_network(runner["network"], plain_host=False):
    ssh = ssh_endpoint(state_dir, credentials, private_dir=private_dir)
    guest = Guest(state_dir, ssh)
    try:
        old_boot_id = guest.wait_ready(1200)
        result = guest.run("printf '%s\\n' \"$BASHPID\"", timeout=60)
        if result.rc:
            raise RuntimeError((result.rc, result.out, result.err))

        mark = guest.serial_mark()
        guest.trigger("sleep 1; exec systemctl reboot")
        new_boot_id = guest.wait_ready(
            1200,
            not_boot_id=old_boot_id,
            fail_on=re.compile(r"Kernel panic - not syncing: (?:No working init found|Attempted to kill init!)"),
            since=mark,
        )
        print("reboot proven", old_boot_id, new_boot_id)
    finally:
        guest.close()
```

`Guest.run` returns `Result(rc, out, err)`; stdout and stderr are separate and
decoded as UTF-8 with replacement. Pass `input=bytes` for a payload read from
the remote command's stdin. A started command is never retried. `Guest.reboot`
is the shorthand for the explicit boot-id sequence above. `Guest.reset` and
`Guest.send_keys` use QMP; keys are validated as one sequence before any key
is sent. `serial_write`, `wait_serial`, `serial_mark` and `press_until` cover
serial input and per-line waits. Call `close()` to drop the SSH master.

Serial wait patterns are searched unchanged against each rendered line
independently. Inline flags such as `(?i)` work, but a pattern cannot span a
newline. Use `^` and `$` when a match must be a complete line rather than a
fragment such as a prompt-looking suffix of a kernel banner. `$` also matches
the unfinished final line, so a prompt is visible before its terminating
newline; trailing spaces are stripped from rendered output, so
anchor on the last visible prompt character.

With `wait_ready(..., fail_on=PATTERN, since=None)`, the call marks the serial
log on entry and watches only output written after that point. Pass `since`
explicitly when the failure may already be present when the call starts.

On a plain Docker host, use `attached_to_network(network, plain_host=True)` or
call the API without the context manager. In a cockpit container it connects
the calling container to the exact guest bridge for the block and disconnects
only if this call made the connection.

### Console options

`console record` requires Pillow in the Python environment that runs the VM
tool (`pip install 'vm-lab[record]'`; the core package does not depend on it).
The other console verbs do not need it.

`console screendump --filename NAME` writes `NAME` inside the guest state
directory, never to an arbitrary host path: `NAME` must be one simple filename
made of letters, digits, `.`, `_` or `-`. The output is an uncompressed P6 PPM.
An existing file is refused, so choose a new name for each capture.

| Verb | Option | Meaning |
| --- | --- | --- |
| `console type` | `--text TEXT` | Type the given US-layout ASCII text. |
| `console type` | `--text-file FILE` | Read the text when the verb runs and strip exactly one trailing newline. |
| `console record` | `--out DIR` | Recording output directory. Required. |
| `console record` | `--interval S` | Poll interval; default 3.0, positive. |
| `console record` | `--diff-threshold F` | Minimum changed-pixel fraction; default 0.00002, positive. |
| `console record` | `--cursor-w PX` | Cursor-box width for blink suppression; default 24, at least 1. |
| `console record` | `--cursor-h PX` | Cursor-box height for blink suppression; default 40, at least 1. |
| `console record` | `--cap N` | Maximum kept frames; default 2000, at least 1. |
| `console record` | `--max-runtime S` | Runtime measured from the original start; default 14400, positive. |
| `console record` | `--qmp-timeout S` | Timeout for every QMP connection; default 30, positive. |
| `console record` | `--stop-guest-on-exit` | Gracefully stop the guest on every exit after the recording loop started, except `ctl --quit`. A recorder refused at start never stops the guest. Run the recorder as the same user that started the guest: it creates the screendump file mode 0600 and the QEMU container runs as that uid, so another uid makes every screendump fail and ends the recording after 10 skipped polls. After the first SIGTERM or SIGHUP further ones are ignored until the stop is done, so a hung guest stop cannot be interrupted by a second SIGTERM (use SIGKILL). |
| `console ctl` | `--keys K` | Queue comma-separated sends; `+` joins one chord. |
| `console ctl` | `--type TEXT [--secret]` | Queue text, optionally redacting it in `keys.jsonl` only. |
| `console ctl` | `--type-file FILE` | Queue a file to read at execution time; one trailing newline is stripped. |
| `console ctl` | `--qmp-json JSON` | Queue one QMP command object. |
| `console ctl` | `--quit` | End the recorder without stopping the guest. |
| `console text`, `console wait-for-text` | `--engine {auto,serial,vmscreen,ocr}` | Screen reader. `serial` reads the guest's serial console log exactly (the exact-text source of UEFI guests; an explicit choice that works for any guest whose `serial.log` exists, an error otherwise), `vmscreen` reads the VGA text buffer exactly (text modes only), `ocr` recognises a PNG screendump with `pwmcp ocr` (needs pwmcp's OCR sidecar). `auto` (default) tries `serial`, then `vmscreen`, then `ocr`. QEMU writes `serial.log` for every guest, so `auto` uses `serial` only for a guest whose `runner.json` records `"serial_console": true` (started with `--serial-console`; a state directory without the record, or `false`, never uses it in `auto`) and only while the log has text (after the mark, if any): a quiet log is "not yet", never a failure by itself, and the next engine runs. While serial applies, every `auto` poll costs one extra vmscreen call (a QMP connection) before VGA and OCR. |
| `console text`, `console wait-for-text` | `--since-mark TOKEN` | Serial engine only: read only text written after the mark `console mark` printed. The other engines ignore it with one stderr note. Six dot-separated fields (vmscreen's mark); anything else is a usage error (exit 2). Without it, `wait-for-text` takes an implicit mark at its start on the serial engine (there is no `--since-start`). That promise (nothing printed before the wait began can match) holds for `--engine serial`; in `auto`, a quiet serial log falls through to VGA and OCR, which read the current screen and may still show old text, so use `--engine serial` for a strict wait. A mark whose log was truncated or replaced since is an error (exit 1, "the serial log was truncated or replaced since the mark was taken") for an explicit mark, the implicit one, `auto` and `--engine serial` alike. |
| `console text`, `console wait-for-text` | `--json` | `text`: one `{"text", "engine", "exact"}` object. `wait-for-text`: one result object (see below). |
| `console wait-for-text` | `PATTERN` | Python regular expression, searched in the screen text with `re.MULTILINE`. Not empty. |
| `console wait-for-text` | `--literal` | Treat `PATTERN` as plain text. |
| `console wait-for-text` | `--timeout S` | Seconds to wait on a monotonic clock. Required, positive. |
| `console wait-for-text` | `--interval S` | Seconds between polls; default 2, positive. |
| `console wait-for-text` | `--fail-pattern REGEX` | Stop at once with exit 4 when it matches a screen. Repeatable. |
| `console wait-for-text` | `--loop-pattern REGEX` | Boot-loop detection: count how often it goes from absent to present on the screen. |
| `console wait-for-text` | `--loop-count N` | Stop with exit 5 when the loop pattern has appeared `N` times; default 3, at least 2. Needs `--loop-pattern`. |

`console ctl` accepts exactly one command option. A value that starts with `-`
needs the equals form, for example `--type=-x` or `--text=-x`.

### Screen text: `console text` and `console wait-for-text`

`console text` prints the screen text once on stdout and one line
`vm-lab: engine=<name> exact=<true|partial|n/a>` on stderr. `exact` is
vmscreen's verdict (`true`: every cell agrees with the screendump, `partial`:
all but a possible cursor cell; `stream` for the serial log: the rendered stream
the guest printed to ttyS0, escape sequences and CR already applied by vmscreen);
OCR text is never exact (`n/a`). `console record` needs Pillow: run the launcher
with a Python that has it (the vmscreen venv may not).

A serial capture of a first-boot install is **credential-shaped**. The
debian-rollback first-boot generator writes the password block to
`/run/issue.d/50-dr-root-password.issue`, and `serial-getty@ttyS0` reprints it
above every login prompt until the first interactive root login. Every vm-lab
EMIT path (`console text`, `console wait-for-text`, or a `GuestError` serial
tail) redacts a first-boot password block that is visible in the window it
reads: the password line after the fixed sentence is replaced with
`[redacted: first-boot root password]`. A marked read ordinarily renders one
bounded 8,384-byte window across the mark as one evidence stream. A separately
rendered prefix proves the mark only when that render ends with the appended
`VBPUB-SEAM` sentinel and its text through the mark is a prefix of the evidence
render; guest-printable sentinel text alone cannot satisfy that proof. If fewer
than one complete block's rendered width follows the seam, vm-lab widens once
to EOF before emitting text. If the sentinel proof or prefix agreement fails and
the marked output exposes a password-shaped line or fragment, vm-lab proves the
cut once from the true log start; without visible password-shaped text it returns
and caches a bounded plain result. Whole-log fallback output contains only marked
text and its marker, never text that existed solely before the mark; if no producer
block crosses the mark, the result is plain redaction of the marked text. The
bounded window is sufficient when the mark is at EOF or when the proof exposes
enough following text to rule out a straddling block. A marked poll whose log
identity, mark, and rendered marked text are unchanged reuses the cached redaction
result, so invisible bytes appended inside an unfinished escape cannot cause
repeated fallback reads and renders. A live EOF that exposes only the sentence and
a strict prefix of the password is shielded until the line completes; a prefix
reprinted after a marked CR is shielded from two characters upward.
The producer's line-start anchor is preserved, so an indented lookalike is not
redacted. The
raw `<state-dir>/serial.log` is not rewritten: it still contains the password,
so keep that file like a credential and do not paste it into reports or stored
evidence.

`console wait-for-text` exit codes (module constants in `vm_lab/text.py`):

| Exit | Meaning |
| --- | --- |
| 0 | `PATTERN` matched; stdout has the matching line(s). |
| 1 | Error: an engine is unavailable, or 10 screen reads in a row failed. |
| 2 | Usage: invalid regular expression, `--loop-count` without `--loop-pattern`, bad number. Nothing connects first. |
| 3 | Timeout. |
| 4 | A `--fail-pattern` matched. |
| 5 | Boot loop: the loop pattern appeared `--loop-count` times. |

Per poll the order is: read the screen, `PATTERN` (a match wins), the fail
patterns, the loop counter, the timeout, then sleep `--interval`. A read that
fails (QMP error, unreadable image, an engine that had worked before) is
skipped. On timeout, fail pattern and boot loop, stderr gets one `vm-lab:`
line and, without `--json`, the last screen text. With `--json` stdout gets one
object `{"result": "matched"|"timeout"|"failed"|"boot-loop", "engine", "exact",
"elapsed_s", "pattern", "matched_text", "loop_count", "last_text"}`; the exit
code is the same. Exit 1 (both verbs) prints one `vm-lab: <message>` line on
stderr and, with `--json`, one `{"result": "error", "error": "<message>"}`
object on stdout. Every external call of a poll (the vmscreen probe, `vmscreen`,
the screendump, `pwmcp`) is bounded by the time left to `--timeout`, taken just
before that call (at least 1 s), so a slow first call shrinks the allowance of
the next and a hung reader ends in exit 3 shortly after the deadline.
A `pwmcp` failure on the very first OCR call is an immediate error (a sidecar
that was never enabled looks the same as a busy one).

vmscreen must be installed (`pip install` of `libraries/vmscreen`; an editable
install is enough). It does not run from a bare source tree. The VM tool probes
the `vmscreen` executable on PATH first (`text --help` must exit 0 and list
`--qemu-dump-dir`); if that probe fails, or there is no such executable, it
probes `python -m vmscreen` the same way. The first form that passes is used for
the whole run and probed only once. Only when both fail is vmscreen unavailable:
`auto` says so once (naming both failures) and uses OCR, and `--engine vmscreen`
is an error. `--engine ocr` never starts the probe. OCR
needs `pwmcp` on PATH and pwmcp's OCR sidecar enabled. See
[docs/CONSUMERS.md](docs/CONSUMERS.md) for a worked example and
[docs/DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md) for the reasons.

### `start` options

- `--memory-mib N`: guest RAM, 512 to 8192. The container memory limit is
  `N + 512` MiB with swap disabled. Required.
- `--cpus N`: guest CPUs, 1 to 4. Also the container CPU limit. Required.
- `--forward HOST:GUEST`: forward a TCP port of the container to a guest port.
  Repeat for more (up to 8). At least one is required. Nothing is forwarded by
  default. Ports are reachable at the container address on its Docker network.
  They are not published on the host unless `--publish` names one.
- `--publish NAME:HOSTPORT`: publish a named `--forward` (or a fixed profile
  forward) on the host. The container side is that forward's existing container
  port; `HOSTPORT` is range-checked and duplicate published ports are refused.
  Repeat for more. The default bind address is `127.0.0.1`.
- `--publish-host-wide`: with at least one `--publish`, bind on `0.0.0.0`
  instead of loopback. This prints a warning because it exposes the guest
  beyond the host; use it only when host-wide reachability is deliberate.
- `--display-device {std,virtio}`: required. `std` uses QEMU's standard VGA;
  `virtio` adds `virtio-vga`, needed when the standard device produces garbage
  screendumps for the guest's kernel console.
- `--image`: QEMU image. Without it, the variable `VM_LAB_QEMU_IMAGE` is used;
  without that, the local image `vm-lab-qemu:local` if Docker has it
  (`docker image inspect`; built by `vm-lab image build`). With none of the three,
  start refuses and says to run `vm-lab image build`. A Docker that cannot be
  asked (no daemon, no client) is reported as such, never as "not built". The
  TrueNAS front has no tag fallback: it uses only `--image` or `TRUENAS_TCG_IMAGE`.
- `--plain-host`: run directly on the local Docker host. This explicit flag
  skips cockpit self-inspection and the inspector-container lookup, uses local
  paths as Docker sees them, and verifies the loaded systemd slice and local
  `/sys/fs/cgroup` and `/proc/<pid>/cgroup` directly. Without it, cockpit mode
  and its mount/scope inspection are unchanged. A missing or empty slice always
  refuses; a value must be a plain `*.slice` unit name, never a cgroup path.
- `--network`, `--cgroup-parent`: default to `DOCKER_NETWORK_INTERNAL` and
  `CGROUP_PARENT_DEV_BACKGROUND`. Start refuses when neither the option nor the
  variable is set. An explicitly empty `--cgroup-parent` also refuses; it does
  not fall back to the environment. The network message says the value comes
  from the ciu stack environment or the devcontainer (`ciu env print` shows it).
- `--cpu-shares N`: optional positive Docker relative CPU shares. Omitted means
  Docker's default. The plain-host test command uses 64 to match the historical
  rollback guest configuration.
- `--boot-order {c,dc}`: `c` boots the disk (default); `dc` boots CD-ROM then
  disk and refuses unless read-only media is attached to *that* start. The
  value is recorded in `runner.json` (`dc` only; absent means `c`) and is not
  part of the resume identity, so an install started with `dc` may resume with
  `c` and boot the installed disk; the record then follows that start.
  (`--boot-order dc` still needs media on the resume itself.)
- `--lock-dir DIR` (also on `disk promote`): where the start admission lock file
  lives, used only when no Git repository is found next to the installed module
  (a wheel in site-packages); otherwise the variable `VM_LAB_ADMISSION_LOCK_DIR`
  is used. A checkout, the wrapper, an editable install and the TrueNAS front
  always use the repository's common Git directory and ignore both. With no
  repository and no directory, `start` refuses and names both. The file name is
  the shared historical one; give the repository's common Git directory
  (`git rev-parse --git-common-dir`) to share one lock with checkout starts.
- `--base-format {auto,qcow2,raw}`: format of `--base-disk`. `auto` (the
  default) reads the first four bytes: `QFI\xfb` is qcow2, and **any other file
  is treated as raw**, including a vmdk, vhdx or compressed image, which would
  boot as garbage. Pass `--base-format qcow2` to state that the base must be
  qcow2 (it must match the magic, else `start` refuses). An explicit `raw` is
  taken as stated.
  A qcow2 base is mounted read-only under a qcow2 overlay in the state directory
  (`disk-overlay.qcow2`). A raw base is never mounted: `start` clones it into
  `<state-dir>/disk.raw` with `cp --reflink=always`, and the guest boots that
  file with `cache=unsafe`. A symlink is refused as a raw base. A profile with
  fixed sizing (the TrueNAS front) defaults to qcow2 without reading the file.
- `--allow-full-copy`: raw base only. Without it, a clone that cannot be a
  reflink (base and state directory not on one btrfs filesystem) fails `start`
  with one error line. With it, `start` copies the whole file instead and says so.
- `--readonly-media ISO` (aliases `--iso` and `--seed-iso`; only one spelling
  may be given), `--config-disk IMAGE` (read-only raw virtio disk at
  `/media/config.img`), `--data-disk-size SIZE` (repeat, up to 8),
  `--vnc-console`, `--serial-console`, `--resume` (reuses the existing
  overlay or `disk.raw`; the recorded disk format must match; a raw guest
  resumes even when its base file was moved, replaced or deleted).
  On `--resume` the media may be omitted: no CD-ROM is attached, the recorded
  `readonly_media` entry stays in `runner.json`, and the recorded ISO file need
  not exist any more. Media that is given must match the recorded entry exactly;
  a guest recorded without media may still add one on a resume. Media and boot
  order are how one start boots the guest, not what the guest is, so neither is
  part of the resume identity.
- `--max-concurrent-guests N` (1 to 3, default 3) and
  `--memory-psi-full-avg10-limit`: see the admission rules below.

Why a raw clone and not a mounted base:
[design guide](docs/DESIGN-GUIDE.md#raw-bases-and-reflink-clones). A worked
example, including `disk promote`, is in
[docs/CONSUMERS.md](docs/CONSUMERS.md#start-from-a-raw-base).

## Host protection

Start refuses unless all of these hold: the systemd slice is loaded and has a
finite `memory.max`; memory pressure (PSI) at the slice and its ancestors is
under policy; the slice CPU quota allows `--cpus`; the Docker network and image
exist; and fewer than the allowed number of guests are running. It also refuses
`os.getuid() == 0` (every profile, both modes) before any Docker call and before
anything is written: the container runs as the invoking UID, so a root start
would run QEMU as container UID 0. There is no override flag; run vm-lab as an
unprivileged user in the `docker` group.

In cockpit mode vm-lab discovers exactly one running host cgroup inspector by
the Docker label `io.vbpub.hostctx=1`; the inspector mounts the host cgroup v2
filesystem and system D-Bus socket read-only. A missing, duplicate, or
read-write labelled inspector is refused. It can keep private PID and cgroup
namespaces: vm-lab resolves the Docker container's systemd scope and checks
that it is loaded, active, and has tasks before reading the scope's resource
limits. That path does not need a host PID namespace or writable access to host
cgroups.
`--plain-host` instead checks the loaded slice with the local systemd manager,
reads `/sys/fs/cgroup` directly, and verifies the launched container through
`/proc/<pid>/cgroup`. The current TrueNAS start path also resolves guest
placement with the system D-Bus scope, so it does not read `/hostproc`.
`host_pid_cgroup` remains available to callers that explicitly need a PID
mapping; that helper reads `/hostproc/<pid>/cgroup` and requires the inspector
to expose `/hostproc` read-only.

All profiles share one start lock (in the repository's common Git directory, or
in `--lock-dir` / `VM_LAB_ADMISSION_LOCK_DIR` from an installed wheel)
and one guest count. A running TrueNAS guest and a running vm-lab guest count
against the same cap. Verbs that act on one guest refuse a container that does
not carry the calling profile's labels.

## Profiles

A profile is a frozen `VmProfile` passed explicitly. There is no global current
profile and no environment variable that selects one. Its fields are:

- `program`, `product`, `description`, `start_help`: names used in messages and help.
- `vm_label`, `state_label`, `label_value`: the Docker labels on the container.
- `socket_alias_prefix`: prefix of the short `/tmp` alias for long socket paths.
- `image_env`: variable that names the QEMU image.
- `extra_disk_drive_prefix`, `extra_disk_serial_prefix`: names of extra disks inside the guest.
- `readonly_media_path`: where the ISO is mounted in the container.
- `max_concurrent_guests`, `default_max_concurrent_guests`.
- `guest_memory_mib`, `cpus`, `forwards`: fixed sizing. With `sizing_from_cli=True`
  they come from `--memory-mib`, `--cpus` and `--forward` instead.
- `publish`: fixed `PublishedPort(name, host_port)` host bindings for named
  forwards. A start command's `--publish` overrides this tuple.
- `display_device`: the fixed display device, or unset until a
  `sizing_from_cli=True` profile resolves the required `--display-device`.

See [How a project defines its own profile](docs/CONSUMERS.md#define-a-profile-front-for-a-project).

## Used by TrueNAS consumers

The TrueNAS consolidation has one front for fixed product values and uses the
generic publish, golden-directory and console capabilities here. Its consumer
side is `truenas/unchained`; vm-lab remains local-only and contains no
remote-host code.

## Tests

```
cd vm-lab && run-gate unit --worktree <worktree>
```

The tests use no Docker and no QEMU.
