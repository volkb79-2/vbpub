# The typed `ERASE` confirmation in guest VMs — 2026-12-01

Dated evidence record of one installer ISO answering its typed confirmation in
guest VMs, none on physical hardware. It is not a release claim. The current
behaviour is in [INSTALLATION-ARCHITECTURE.md](INSTALLATION-ARCHITECTURE.md); the
rationale is D43 in [DESIGN-GUIDE.md](DESIGN-GUIDE.md).

The run took place 2026-12-01 between 05:23 and 05:48 UTC, one guest at a time.

## Source and artifact

| Item | Value |
|---|---|
| ISO source commit | `2b42fc4a2` |
| ISO file | `debian-rollback-test-2b42fc4a2-grub.iso` |
| ISO SHA-256 | `3ea9ee4ec25e18e02aa058f1591ad8ced919af95b09f041c4957e0829e840682` |

## Guest setup

- UEFI through OVMF, with the GRUB target variant of the ISO.
- QEMU emulation without KVM (TCG).
- 2048 MiB RAM, 2 vCPU.
- One blank 20 GiB virtio disk as the install target.
- One guest at a time.

## Results

| Case | Action | Result |
|---|---|---|
| R1 | boot entry, no config, `ERASE vda` typed 20 s after the question | PASS: the login prompt was stopped before the question, the line was echoed whole, the install started and wrote the disk, the login prompt came back |
| R2 | boot entry, `ERASE vdb` | PASS: refused about 4 s after typing began, exit code 3, disk untouched, prompt back |
| R3 | boot entry, nothing typed | PASS: refused at the timeout (124.4 s from the marker, including the prompt's stop and restart), disk untouched, prompt back |
| R3b | login on the serial console, `sudo /opt/dr/dr-autoinstall`, wrong answer | the login session survived, disk untouched; the answer was NOT received (refused only at the timeout, the console showed three of the typed characters, `EEd`) |
| R3c | from a login, `sudo systemctl start --no-block dr-autoinstall.service`, wrong answer | PASS: the open login was ended, the question appeared, the line was echoed whole, refused 2.1 s after sending, prompt back |
| R3d (extra, same guest) | as R3b with the CORRECT answer | **FAIL** (in the safe direction): nothing echoed, refused at the timeout, the session survived, disk untouched |
| R4 | a driver answers the terminal's cursor queries (`ESC[6n`) like a terminal, `ERASE vda` | PASS: both queries came before the question, none during the wait, accepted |

## A hand run with `sudo` from a serial login did not receive the typed answer

- **Observed.** R3b and R3d. The command started under `sudo` ran on
  `/dev/pts/0`, while the installer read `/dev/console`, the serial port, and the
  typed answer was not received by the installer.
- **Inferred, not observed.** That `sudo`'s relay took the typed line is
  inferred: nothing recorded which consumer took the characters. `sudo` relays the
  terminal to its command and reads the serial line at the same time, which would
  explain how the line reached the relay instead of the installer. The login prompt
  is not the competitor here, because that line belongs to the logged-in session.
- **Not covered.** A hand run from another terminal (a monitor, or SSH) where
  nothing on that terminal reads the serial line, and a hand run started anywhere
  else than by `sudo` from a serial login.
- What worked in this run without a reboot: starting the installer unit (R3c),
  which ends the open login. A correct answer through a manual unit start was
  not typed; the same unit accepted it at boot (R1, R4).

## The hand-run fix came after this run

**It is therefore not proven in a guest.** A run by hand now asks on the terminal
it was started from and reads the answer there, and refuses when it has none
(D43, `iso/dr-autoinstall`). The offline test
`iso/test-dr-autoinstall-guard.sh` pins the terminal file it asks on, the right,
the wrong and the missing answer it reads there, the refusal without a terminal
(and with one it cannot open), and that the unattended entry leaves an existing
terminal file byte for byte as it was. It cannot pin what
`sudo`'s relay does with a real serial line; a guest run of the fixed ISO is still
owed. Nothing here shows that a hand run was impossible: one way of starting it,
`sudo` from a serial login, was tried, on the code before the fix.

## Memory and safety

- Guest peak: R1 1734 MiB, R2 1123 MiB, R3 1177 MiB, R4 1852 MiB (R1 and R4 were
  stopped once the disk was written). Swap 0.
- Memory pressure (PSI) `full avg60` maximum 2.09, `MemAvailable` minimum
  2124 MiB, the stop line was never reached. One start was held back until
  `MemAvailable` reached the 3.5 GiB minimum.
- A password scan of all 41 evidence and log files found 0 hits, with a positive
  control in the credentials document.

## Not covered

Physical hardware and a real serial line, a real serial-over-LAN console,
a monitor console, a hand run started any other way than with `sudo` from a serial
login, a USB stick,
Secure Boot, a finished install from this ISO (R1 and R4 were stopped once the
disk was written), and the hand-run fix of this change (which came after the
run).
