# debian-rollback (working name)

Debian rollback is a safety layer for a normal Debian system managed with
`apt`: it snapshots OS state before package changes and lets an operator boot
an earlier state while keeping user and service data outside that rollback.
It is built from Debian's installer components and existing bootloaders; it is
not a separate Debian distribution or an image-based update system.

## What an install gives you

A `poc/install-btrfs.sh` install (from the unattended ISO or the NoCloud
builder seed) produces a Debian 13 target whose root can be reached over SSH
with **one** authorised public key, if the install asked for it, and whose SSH
**refuses password login for every user**. The installer prints the target's
host public keys on the console as `DR-AUTOINSTALL-HOSTKEY <type> <base64>`
lines and ships `iso/dr-parse-hostkeys` to turn them into the pins stored with
a base. The key is the install-config setting `ROOT_SSH_AUTHORIZED_KEY`
(`install-btrfs.sh --root-ssh-authorized-key`, or on the builder seed path
`build-seed.sh --root-ssh-authorized-key-file`). See
[INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md), section
"SSH on the installed target", for the rules and the reasons.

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
| [docs/INSTALLATION-ARCHITECTURE.md](docs/INSTALLATION-ARCHITECTURE.md) | Canonical architecture, ISO variants, Debian changes, and install flows |
| [docs/ROLLBACK-RECOVERY.md](docs/ROLLBACK-RECOVERY.md) | Recovery contract, boot-menu operator flow, state management, and acceptance scenarios |
| [docs/DESIGN-GUIDE.md](docs/DESIGN-GUIDE.md) | Product goals, decisions, and design rationale |
| [docs/WORK-PACKAGES.md](docs/WORK-PACKAGES.md) | Historical package plan and decision resolutions |
| [docs/SDBOOT-VARIANT-2026-11-18.md](docs/SDBOOT-VARIANT-2026-11-18.md) | systemd-boot implementation details and the `.conf` finding |
| [docs/ZFS-POC-PLAN.md](docs/ZFS-POC-PLAN.md) | Historical ZFS PoC plan, with superseded sections marked |
| [docs/RESEARCH-2026-11.md](docs/RESEARCH-2026-11.md) | November 2026 research sources and verification notes |
| [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) | Historical scenario definitions and filesystem comparison plan |
| [docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md](docs/RESULTS-M2-UNATTENDED-ISO-2026-11-18.md) | GRUB-target M2 ISO evidence |
| [docs/RESULTS-SDBOOT-M2-2026-11-22.md](docs/RESULTS-SDBOOT-M2-2026-11-22.md) | systemd-boot M2 Live ISO evidence |
| [docs/RESULTS-SDBOOT-NOCLOUD-2026-11-23.md](docs/RESULTS-SDBOOT-NOCLOUD-2026-11-23.md) | NoCloud builder install and systemd-boot guest evidence |
| [docs/RESULTS-ZFSBOOTMENU-POC-2026-11-23.md](docs/RESULTS-ZFSBOOTMENU-POC-2026-11-23.md) | ZFSBootMenu installer evidence, 2026-11-23 |
| [docs/RESULTS-ZFSBOOTMENU-POC-2026-11-24.md](docs/RESULTS-ZFSBOOTMENU-POC-2026-11-24.md) | ZFSBootMenu installer evidence and final-install outcome, 2026-11-24 |
