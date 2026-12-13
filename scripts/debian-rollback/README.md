# debian-rollback (working name)

Debian rollback is a safety layer for a normal Debian system managed with
`apt`: it snapshots OS state before package changes and lets an operator boot
an earlier state while keeping user and service data outside that rollback.
It is built from Debian's installer components and existing bootloaders; it is
not a separate Debian distribution or an image-based update system.

## What an install gives you

A `poc/install-btrfs.sh` install (from the unattended ISO or the NoCloud
builder seed) produces a Debian 13 target whose root can be reached over SSH
with the authorised public keys the install asked for, and whose SSH
**refuses password login for every user**. The installer prints the target's
host public keys on the console as `DR-AUTOINSTALL-HOSTKEY <type> <base64>`
lines and ships `iso/dr-parse-hostkeys` to turn them into the pins stored with
a base. A key comes from the install-config setting `ROOT_SSH_AUTHORIZED_KEY`
(`install-btrfs.sh --root-ssh-authorized-key`, repeatable, or on the builder
seed path `build-seed.sh --root-ssh-authorized-key-file`), or is baked into the
ISO at build time with `build-iso.sh --root-ssh-keys FILE`.

There is also a combined Live ISO builder, `iso/build-combined-iso.sh`, which
stages both the btrfs and ZFS installer payloads. Its resolved
`dr-install.conf` selects the filesystem with `FILESYSTEM=btrfs` or
`FILESYSTEM=zfs`; when the key is absent, including when there is no config,
the image selects btrfs. Every other value is refused. The ZFS branch uses
ZFSBootMenu and refuses root SSH keys and the btrfs signed-shim marker, which
the existing ZFS installer does not consume. The combined image has been built
from the official Debian Live ISO and both of its branches have installed a
disk and booted media-free in a guest: the btrfs branch with and without a DHCP
answer (2026-12-10), and the ZFS branch with and without one (2026-12-12). The
separate ZFS-only image is proven the same way. See
[the installation architecture](docs/INSTALLATION-ARCHITECTURE.md), which has
the three builders side by side in one table, and
[REQUIREMENTS.md](docs/REQUIREMENTS.md) for what each image has been proven to
do and what it needs to build, install and run.

**For the btrfs ISO, the operator chooses at build time what the image ships**,
and the build writes a document beside the image saying what it chose:

- `build-iso.sh --secure-boot` installs the **signed** boot chain instead of the
unsigned one: shim (`BOOTX64.EFI`), verified by the firmware against the
Microsoft CA, hands over to the signed GRUB, which chainloads the signed
kernel. On a host whose firmware has Secure Boot ON, nothing has to be
enrolled for that chain to boot; add a MOK only if the host keeps its own
keys. `--secure-boot` requires `--bootloader grub` (this installer builds no
signed systemd-boot chain) and the build refuses the pair. Without it the
image installs the unsigned chain, which a Secure Boot ON firmware refuses
(DR-186 records that the signed chain itself has not yet been booted here).
- `build-iso.sh --root-ssh-keys FILE` bakes root SSH keys in (or none);
- `build-iso.sh --root-password first-boot|fixed` chooses the root password. The
default `first-boot` locks the password at install time and, until the first
**interactive root login**, every boot generates a new 12-character one and
shows it above the console login prompt (also on the serial console, so a serial
capture of the first boot holds it). That login removes the shown password and
stops the generation; run `passwd` afterwards. `first-boot` is refused for any
suite other than trixie, because only trixie's agetty shows `/run/issue.d`. The
mode is never logged; `fixed` generates the password at build time and writes it
**only** into the credentials document.
- `build-combined-iso.sh --bootloader grub|systemd-boot --zbm-assets DIR`
  creates the combined image. `FILESYSTEM=btrfs` uses the btrfs installer;
  `FILESYSTEM=zfs` uses the ZFS installer; an absent key defaults to btrfs,
  including when no config is found; other values are refused. The choice is
  read from the resolved install config, never from the kernel command line.
- `<OUT>.credentials.md` (mode 0600, atomic, path printed by the build) records
the ISO's name and sha256, the target bootloader **and boot chain**
(`signed-shim` or `os`), where the root password comes
from, the baked public keys or `none`, that SSH password login is refused, and
that an install config can still add a key or set the password. It also states
whether **the ISO itself is a credential**.

The combined image's target bootloader, baked root SSH keys and signed-shim
Secure Boot marker apply to its btrfs branch. The ZFS branch uses ZFSBootMenu;
its existing installer refuses image-baked or config-provided root SSH keys
and refuses the signed-shim marker. That refusal belongs to the **combined**
dispatcher: the separate ZFS-only image accepts a config-provided key and
silently drops it (DR-196).

**An ISO that embeds a secret is a credential, and it is created as one.** The
image carries the crypt(3) hash of a `fixed` root password and/or the whole
embedded install config (`--config` is embedded without being inspected and may
set `ROOT_PASSWORD` in clear text). Every build writes the ISO into a fresh
private (`0700`) directory beside `--out`, so the final move stays a rename; only
such a secret-bearing build creates the image mode **0600** (the writer runs under
`umask 077`, then the mode is set to `0600` and read back), and the build
refuses to publish when the filesystem does not apply it; the
credentials document then says `ISO is a credential: yes (<reasons>), file mode
0600`. Anyone who can read that ISO, **or a stick or copy made from it** (Ventoy,
an upload, another user's job directory), can read what it embeds, and
a copy does not keep the file mode: treat every copy like the credentials
document. A build
that embeds no secret (no `fixed` password, no `--config`) claims
`ISO is a credential: no (no password hash and no install config embedded)` and
keeps the caller's umask. Baked root SSH keys are public keys, not a secret.

**A build to the same `--out` replaces the earlier credentials document**, so
save a `fixed` root password somewhere else before any rebuild: that document is
the only record of the password of a machine already installed from the older
ISO. The old document is removed just before the new ISO is moved into place,
so a build that fails in those two final moves can lose it as well. Every build
refuses a base ISO that already carries /dr: such a base is not
a stock Debian live ISO, and the remaster would otherwise keep its earlier keys,
config or hash while the new document describes only the payload this build
staged. `iso/build-cidata.sh` creates the `CIDATA` config image owner-only
(`0600`) the same way, in a fresh `.dr-cidata.*` directory beside `--out`: the
config it carries may hold a clear-text password.

**One `CIDATA` stick serves the install and the installed system's first boot.**
The installed system carries `cloud-init`, so its first boot can be seeded; `iso/build-cidata.sh
--user-data FILE --meta-data FILE` images those two files under cloud-init's own names at the
medium's top level, beside `dr-install.conf`. Both names or neither (`cloud-init` reads both, so
half a seed cannot run), `--config` stays required, and a seed path that is missing, a symlink, not
a regular file or unreadable is refused by name because a seed may also hold a password hash or
a token. Nothing in the seed is validated — `dr-plan --check-config` judges `dr-install.conf` only
and `cloud-init` is the seed's only reader. The medium must be ISO9660 or vfat: `cloud-init`'s
NoCloud datasource reads only a vfat or ISO9660 volume, so the same `CIDATA` label on a btrfs or
ext4 stick is an install config `cloud-init` never reads (the install itself still works).

`iso/examples/no-cloud-user-data` and `iso/examples/no-cloud-meta-data` are a copy-ready pair, and
their guard covers `bootcmd` and `runcmd` ONLY: cloud-init runs those two as separate STAGES, and it
renders the whole `runcmd` list into ONE `/bin/sh` script, so the guard goes first in the list as a
STRING entry — the guard's line is that outer shell, and its `exit 1` aborts every STRING entry after
it. A LIST entry (`- [ sh, -c, "..." ]`) is written as one line that runs as its own process, so the
guard cannot reach it and such an entry must repeat the guard inside its own string. Any other
top-level key would run on ANY machine the stick is attached to. That is why the pair carries
nothing else; on a stick it boots other machines too, and both files are readable by anyone who mounts
it. The predicate is `test -f /etc/cloud/cloud.cfg.d/99-dr.cfg`, a file the installer bakes into the
root filesystem, so the pair refuses to run on anything but a system this product installed — including
the live image, which carries no `cloud-init` at all: no member of its ISO filesystem is named after
cloud-init, and the live root's own package record (`/live/filesystem.packages`) lists no cloud-init
package. Both are facts about surfaces this build can read — the image's tree, and the live root's dpkg
record. Neither check looks inside the squashfs, so what is in there is the installed target's
business. A seeded system's default account, `debian`, keeps Debian's own `gecos` and its own
passwordless `sudo` rule, `ALL=(ALL) NOPASSWD:ALL`; the installer's block does not set either, so
both survive. Which ACCOUNT that rule lands against is the part no boot has read back: cloud-init writes it
as `<the account being created> <rule>` into `/etc/sudoers.d/90-cloud-init-users`, and the account being
created here is Debian's own `debian`, so reading the source says the rule names `debian`; but nobody has
read that file back on a booted target, so the account it really names is unproven (DR-183, parked). The
decision itself is made: this install keeps Debian's default, `ALL=(ALL) NOPASSWD:ALL`, so there is no
`sudo: false` and no rule of ours, and a later divergence is `debian-install-v2`'s to make. No build stages
the pair. With no seed attached the installed system prints one console line saying cloud-init found no
seed, so a forgotten stick is not mistaken for a slow boot.

**A medium labelled as the config medium is used, or the install is refused.**
The label counts in any letter case (`CIDATA`, `cidata`, `CiData`), and a label
padded with leading or trailing blanks counts too. A medium so labelled that cannot
be mounted, or that has no top-level `dr-install.conf`, refuses the install instead
of falling back to the ISO-embedded or URL config (which may name another disk). A
cloud-init NoCloud seed on its own — a medium with `user-data`/`meta-data` and no
`dr-install.conf`, which is how the cloud-image builder guest is seeded — is
therefore refused as a config medium; with the two files beside a top-level
`dr-install.conf` it is the same stick this product builds, and it installs.
An old disk with that label without a top-level `dr-install.conf` therefore refuses the install too;
an old medium that still holds the top-level `dr-install.conf` IS USED, however old, when
it is the only labelled medium, so check `lsblk -o NAME,LABEL` before attaching
one. Attach exactly one medium
labelled `cidata`: with two or more the install is refused before anything is
mounted (a hybrid image that shows the label on the disk and on its partition
counts as two). A config that sets nothing (no known key with a non-empty value)
is refused as well (D41, D42).

**For the unattended boot entry the typed confirmation appears only on the console named LAST on the boot line.**
With no config the installer asks `ERASE <disk>` there and reads the
answer from it. Our ISO names `console=tty0 console=ttyS0,115200`, so the kernel
makes `/dev/console` the serial port and the question lives on the serial console
at 115200 baud: an operator at a monitor and keyboard **does not see the question**
and cannot answer it, and should install with a config instead. A host whose serial
port does not work is the exception: the kernel may then keep the monitor as the
console, and the question appears there (read from code, not observed on real
hardware). While the question waits, the installer stops that console's login prompt
and brings it back afterwards, in every outcome, because that login prompt would
otherwise read what is typed (D43). A guest run on 2026-12-01 observed, on the
serial console, the boot entry's question answered, the login prompt back after a
right, a wrong and a missing answer, and a login someone already had open there
ended when the unit was started from it (no end-of-file answer was tried)
([RESULTS-VM-CONFIRM-2026-12-01.md](docs/RESULTS-VM-CONFIRM-2026-12-01.md),
rollback controller default 2026-12-01). Still unobserved: a killed installer, or a
restore that fails, leaving that login prompt off until the next boot, a monitor
console, and a real serial line.
**A run by hand** — the script started from a shell, for example under `sudo` from a
login — asks on the terminal it was started from and reads the answer there (in a
root shell on the serial console that terminal is the console); it stops no login prompt
and opens no other device for the question. It refuses when it has
no terminal instead of falling back to the console. No guest run has shown a run by hand
receiving the typed answer: in the 2026-12-01 guest run the code before this change,
started with `sudo` from a serial login, did not receive the typed line.
After a refusal, reboot to be asked again.

The 0600 guarantee needs a filesystem with POSIX modes for `--out` (and, for the
CIDATA image of `iso/build-cidata.sh`, for `$TMPDIR`). On vfat/exFAT (a stick)
`chmod` does not apply: the secret bytes lie under the mount's protection while
they are written, the build is refused unless the mount itself shows the
finished file as 0600, and that refusal comes only after they were written. Only
the finished part file's mode is read back, so the mode of the file while it is
being written, of the private directory and of `--scratch` is not checked at
all, neither on the same filesystem nor on another one. A
build that is killed leaves `.dr-iso.*` and `dr-build.*` directories behind, a
`<out>.credentials.md.tmp.*` file (mode `0600`, which a killed `fixed` build can
leave holding the clear password), and a `*.iso.part` file from an older version
of the script; such leftovers may hold the hash or the config, so check for them
and delete them.

There is no "no password" image: every image ends up with a working console
login — in `first-boot` mode the first boot makes and shows the password, and
until then only a baked SSH key gets in. See
[INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md), sections
"SSH on the installed target" and "Root password and the credentials
document", for the rules and the reasons.

## Status

[TODO.md](TODO.md) is the only current status page and work order. This
README describes the product and indexes its durable documents. Dated
RESULTS files are the evidence records for the builds and guests they name;
they are not current status.

## Documents

| Document | Purpose |
|---|---|
| [TODO.md](TODO.md) | Single current status page and work order |
| [KNOWN_ISSUES_TODO_BACKLOG.md](KNOWN_ISSUES_TODO_BACKLOG.md) | Open items (DR-NN); closed items are in [archive/](archive/) |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | What the product needs to build, install and run: builder host, guest host, RAM/disk per filesystem, install inputs, and what each image has been proven to do |
| [docs/INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md) | Canonical architecture, ISO variants, Debian changes, and install flows |
| [docs/ROLLBACK-RECOVERY.md](docs/ROLLBACK-RECOVERY.md) | Recovery contract, boot-menu operator flow, state management, and acceptance scenarios |
| [docs/DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md) | Product goals, decisions, and design rationale |
| [docs/WORK-PACKAGES.md](docs/WORK-PACKAGES.md) | Historical package plan and decision resolutions |
| [docs/SDBOOT-VARIANT-2026-11-18.md](docs/SDBOOT-VARIANT-2026-11-18.md) | systemd-boot implementation details and the `.conf` finding |
| [docs/ZFS-POC-PLAN.md](docs/ZFS-POC-PLAN.md) | Historical ZFS PoC plan, with superseded sections marked |
| [docs/RESEARCH-2026-11.md](docs/RESEARCH-2026-11.md) | November 2026 research sources and verification notes |
| [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) | Historical scenario definitions and filesystem comparison plan |
| [docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md](docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md) | GRUB-target M2 ISO evidence |
| [docs/RESULTS-VM-ISO-2026-12-01.md](docs/RESULTS-VM-ISO-2026-12-01.md) | Installer ISO guest acceptance run, 2026-12-01, and the typed confirmation it found unanswerable |
| [docs/RESULTS-VM-CONFIRM-2026-12-01.md](docs/RESULTS-VM-CONFIRM-2026-12-01.md) | Guest run of the typed `ERASE` confirmation, 2026-12-01: the boot entry answers it; a hand run under `sudo` from a serial login did not answer it, on the code before the fix |
| [docs/RESULTS-SDBOOT-M2-2026-11-22.md](docs/RESULTS-SDBOOT-M2-2026-11-22.md) | systemd-boot M2 Live ISO evidence |
| [docs/RESULTS-SDBOOT-NOCLOUD-2026-11-23.md](docs/RESULTS-SDBOOT-NOCLOUD-2026-11-23.md) | NoCloud builder install and systemd-boot guest evidence |
| [docs/RESULTS-ZFSBOOTMENU-POC-2026-11-23.md](docs/RESULTS-ZFSBOOTMENU-POC-2026-11-23.md) | ZFSBootMenu installer evidence, 2026-11-23 |
| [docs/RESULTS-ZFSBOOTMENU-POC-2026-11-24.md](docs/RESULTS-ZFSBOOTMENU-POC-2026-11-24.md) | ZFSBootMenu installer evidence and final-install outcome, 2026-11-24 |
