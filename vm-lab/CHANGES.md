# Changelog

All notable changes to vm-lab are recorded here.

## [Unreleased]

### Added
- **Explicit host publication for named forwards.** `start --publish
  NAME:HOSTPORT` binds a named forwarded container port on the host. The
  default binding is `127.0.0.1`; `--publish-host-wide` is the separate,
  warning-printing opt-in for `0.0.0.0`. `VmProfile.publish` carries fixed
  mappings for profile fronts. Published host ports are range-checked and
  duplicate bindings are refused under the start admission boundary, while a
  start without the option still publishes nothing. `status` reports Docker's
  actual `published_ports` mapping.
- **Golden directory mode for `disk promote`.** `--golden` writes
  `<dest-dir>/<name>/` atomically with `source.raw`, its `.sha256`, and an
  optional caller-supplied `secrets.toml`; `--zstd` stores
  `source.raw.zst` instead. The directory is 0700 and its files are 0600.
  The secrets input must be a caller-owned regular mode-0600 file and is never
  read or printed by vm-lab. The default flat promote layout is unchanged.
- **QMP console parity.** `quit` sends QMP `quit` and waits for QEMU to exit;
  it never issues `docker kill`, unlike the separate `force-stop`. `status`
  retains `qmp_status` and adds the scalar `qmp_state` field for consumer wait
  loops. `console screendump` remains a state-directory-only PPM writer.
- **Explicit Secure Boot intent on `start` (VML-BL-33).** `--secure-boot`
  requires `--ovmf-code` to resolve to `OVMF_CODE_4M.secboot.fd` and `--ovmf-vars`
  to contain Microsoft's enrolled PK/KEK/db marker. A mismatch refuses before
  the start lock, any Docker call, or guest-state write, and names the plain
  pair as the alternative. Without the flag, plain firmware remains legal. The
  README documents the option and the Debian firmware pair.

### Changed
- **First-boot serial captures are redacted when vm-lab emits them (DR-155).**
  The password line written by debian-rollback's first-boot generator is
  replaced with `[redacted: first-boot root password]` in serial screen text,
  guest serial matching, and `GuestError` tails; the fixed sentence remains.
  A marked read renders one bounded 8,384-byte window across the mark as one
  evidence stream. A separately rendered prefix proves the seam only when it
  ends with the appended `VBPUB-SEAM` sentinel and its text through the mark
  prefixes the evidence render; guest-printable sentinel text cannot satisfy
  that proof. An inconclusive bounded window widens once to EOF before emitting
  text. If the sentinel proof or prefix agreement fails and the marked output
  exposes a password-shaped line or fragment, vm-lab proves the cut once from the
  true log start; without visible password-shaped text it returns a cached
  bounded plain result. Whole-log fallback output contains only marked text and
  its marker, never text that existed solely before the mark; if no producer block
  crosses the mark, the result is plain redaction of the marked text. A live EOF
  exposing only a strict password prefix is shielded until the line completes, and
  a strict prefix of two or more characters reprinted after a marked CR is
  shielded. Marked polls whose log identity, mark, and rendered marked text are
  unchanged reuse the cached redaction result, so invisible growth inside an
  unfinished escape cannot force repeated fallback reads and renders. Repeated
  guest errors on an unchanged log reuse
  the rendered serial tail instead of re-rendering it in every retry. The raw
  `<state-dir>/serial.log` is never rewritten and remains credential-shaped;
  the README and guest-session design say to keep it like a password.
- **Cockpit collector discovery uses its Docker label.** `start` classifies the
  host cgroup inspector by `io.vbpub.hostctx=1`, refuses duplicate labelled
  containers, and still refuses any labelled container whose cgroup or system
  D-Bus mount is not read-only. The README and estate hint now state that
  contract.
- **Install from media, then boot the installed disk (VML-BL-15, VML-BL-20).**
  Boot order is a record, like the serial console, not part of the resume
  identity: an install started with `--boot-order dc` resumes with `c` and boots
  the disk, and `runner.json` follows each start (`boot_order` only for `dc`).
  The media may be omitted on a resume: no CD-ROM is attached, the recorded
  `readonly_media` entry stays in `runner.json`, and the recorded ISO file no
  longer needs to exist. Media that is given must still match the record
  exactly, also after any number of media-less resumes, and a guest recorded
  without media may still add one. `--boot-order dc` still needs media on that
  start. The README recipe, `docs/CONSUMERS.md` and the design guide document
  the installed-disk resume command and the reason for the rule.
- **A refusal for an empty media value.** `--readonly-media ""` (also `--iso=`
  and `--seed-iso=`, such as an unset variable behind `--seed-iso "$SEED"`) is
  refused with "--readonly-media needs a path; omit the option for a start
  without media", before any write and before any Docker call, on a first start
  and on a resume. It used to be read as "no media", which since the media
  omission became legal would silently boot a resumed guest with no CD-ROM.
- **The resume-identity refusal names the fields that differ.** It keeps its
  prefix ("resume identity differs from the existing guest in <path>") and now
  appends the sorted names of the recorded fields whose values actually differ
  (`; differing: cpu_shares, firmware_code`), including fields present on one
  side only, instead of a fixed list of fields that may all be unchanged.
- **A root `start` is refused (VML-BL-14).** `start` refuses `os.getuid() == 0`
  first, in cockpit and plain-host mode and for every profile, before the
  admission lock, before any Docker call and before anything is written, and
  says to run the start as an unprivileged user in the `docker` group — the
  wording names no program, because `main` already prefixes the refusal with the
  front's own name (`vm_lab.py`, `tcg_vm.py`). There is no override flag. The
  container runs as the invoking UID, so a root start ran QEMU as container
  UID 0. Other verbs are unchanged.
- **Plain Docker-host start (VML-BL-07).** `start --plain-host` runs directly
  on a local Docker daemon: it skips cockpit/inspector-container lookups,
  translates no bind paths, verifies a loaded `*.slice` and local cgroups
  directly, and still uses the same operator-configured slice, hardening and
  container builder. Plain-host names require a hyphen, and its network must
  resolve by exact name to a Docker network on the `bridge` driver.
  `--cpu-shares`, `--boot-order c|dc`, `--config-disk`, and `--iso`/`--seed-iso`
  aliases were added for rollback-launcher parity; the copied rollback launcher
  is retired. Cockpit mode remains the default.
- **Cockpit-visible changes in this release.** An explicit empty
  `--cgroup-parent ""` now refuses instead of falling back to
  `CGROUP_PARENT_DEV_BACKGROUND`; the placement, network, and network-identity
  refusal texts changed; the post-start `HostConfig.NetworkMode` verification
  now also applies in cockpit mode; and the `[started]` JSON object now includes
  `"mode": "cockpit" | "plain-host"`.
- **Cockpit cgroup inspection without the host PID namespace.** Self-inspection now requires read-only host cgroup-v2 and system D-Bus mounts, a loaded and active Docker systemd scope with a readable nonzero `TasksCurrent`, and a well-formed 64-character container ID. It resolves the scope's cgroup through D-Bus and verifies that the scope lies within the selected slice. The Docker-scope path no longer needs a host PID namespace; `host_pid_cgroup` (used by the TrueNAS live gate) still needs `/hostproc` from the inspector. Mounts at or beneath the required paths must all be read-only, and the scope's cgroup path must end in `docker-<id>.scope`.
- **vmscreen floor (VML-BL-03):** `dependencies = ["vmscreen>=0.1.0"]`, the first vmscreen release (`vmscreen-v0.1.0`, 2026-11-18), which has the `--qemu-dump-dir` option that `vm_lab.text` requires.
- **vm-lab is a top-level project (RP-02, mdt-cockpit MDT-044).** The tool moved from `scripts/vm-lab/` (`vm_lab.py`, `vm_lab_console.py`, `vm_lab_text.py`) to `vm-lab/` with the package `vm_lab` in `src/` (`vm_lab.core`, `vm_lab.console`, `vm_lab.text`, `vm_lab.cli`), a `pyproject.toml` (name `vm-lab`, Python >= 3.11, dependency `vmscreen`, console script `vm-lab = vm_lab.cli:main`) and `python -m vm_lab`. History follows (`git mv`). Importers: `from vm_lab import core as vm_lab` for the functions tests patch; `from vm_lab import <name>` still works for the names `truenas/unchained/tcg_vm.py` re-exports. The TrueNAS front only changed its `sys.path` entry (`<repo>/vm-lab/src`) and its import lines.
- `python3 scripts/vm-lab/vm_lab.py <verb>` is gone; use `vm-lab/vm-lab <verb>` (a wrapper that sets `PYTHONPATH` to `vm-lab/src` relative to itself, so a bare checkout needs no install) or the installed `vm-lab` command.
- The start refusal for an unset `DOCKER_NETWORK_INTERNAL` now says the value comes from the ciu stack environment or the devcontainer (`ciu env print`).
- The `vm-lab` unit lane moved with the project (`vm-lab/run-gate.toml`, `cd {worktree}/vm-lab`; `pytest.ini` puts `src` and `tests` on the path).

- **The QEMU image build context ships with the wheel (VML-BL-02).** `qemu-image/` moved to `src/vm_lab/qemu-image` and is declared package data (`vm_lab/qemu-image/*`); `QEMU_IMAGE_CONTEXT` resolves next to the module, so `vm-lab image build` works from a checkout, an editable install and an installed wheel without `--context`. `--context DIR` stays the override; an empty value counts as not given. The "no Dockerfile" refusal no longer suggests running from a checkout.
- The unit lane is now `r0-r1` (`vm-lab/run-gate.toml`: coverage floor 72 %, measured 74.0 %), next to the new `r2` (assay mutation lane), `wheel` and `gate` lanes. A test builds a wheel from a copy of the project, so the lane first installs the pinned build tools (`setuptools==82.0.1`, `wheel==0.47.0`, `setuptools_scm==10.0.5`).

### Fixed
- **Round-10 absence handling.** Every start path that can create a state
  nonce now performs one container-scoped presence check before writing it;
  confirmed presence and indeterminate inspect results refuse without creating
  `.vm-lab-state-identity`. Failed-start cleanup now shares the exact typed
  absence classifier. Every indeterminate inspect result, including a raised
  runner exception or timeout and malformed or wrong-shaped JSON, enters one
  shared force-cleanup path that attempts `docker kill` and `docker rm` and
  reports the command diagnostics. Cleanup claims removal only after a checked
  zero exit or Docker's exact typed absence; a failed kill or removal is
  reported instead of being folded into a success claim.
- **State identity is a versioned nonce, and running `status` is descriptor-relative
  through QMP (VML-BL-36 round 7, VML-BL-39).** A fresh state directory gets
  `.vm-lab-state-identity` (format `vm-lab-state-identity-v1`, a random 32-byte
  nonce, 0600). The container label is `v2:` plus a domain-separated SHA-256 of
  that nonce; pathname, device and inode are no longer durable identity inputs.
  Unprefixed 64-hex labels are classified as legacy/unversioned and refused.
  `guests_running_on_state_dir` raises when it sees one instead of returning
  “no matching running guest”, so promotion fails closed. `status` keeps the
  opened state-directory descriptor through disk discovery, the QMP probe and
  the final checks; QMP uses `/proc/self/fd/<descriptor>/qmp.sock`, and a path
  replacement at the probe is refused without emitting the result. The
  `start --resume --adopt-unversioned-state` refuses while an old managed
  container still exists; after that container is removed it creates a new
  nonce. Copying/reflinking/hard-linking the nonce file still reproduces
  identity and is the documented residual that keeps VML-BL-36 OPEN. The
  lifecycle/console reopen family remains VML-BL-40.
- **VML-BL-34 regression retained.** `check_runner_manifest` still accepts
  `allow_config_disk_omission=True`, and the regression test covers a resumed
  guest whose recorded config disk is omitted while the record is kept for a
  later start.
- **Guest session review fixes (P-31a).** Serial patterns now search each
  rendered line unchanged, so realistic panic lines and inline regex flags
  work; implicit failure watches start at their own mark; and success/failure
  ordering follows the earliest stream position. Readiness replaces any stale
  SSH master before reuse. Private credentials cannot live below the state
  directory, must be owned by the caller, and reject SSH path expansion
  hazards; malformed marks, invalid timeouts, NUL commands and missing
  container identity become `GuestError`. A network disconnect no longer
  masks an exception from the managed block.

### Added
- **Guest session module (VML-BL-08 / P-31a).** `vm_lab.guest` provides
  `ssh_endpoint`, `attached_to_network`, `Guest` and the guest-session error
  types. SSH command authentication uses a pinned base host key with no TOFU;
  serial remains the boot/failure channel; QMP provides reset and validated
  key sequences. Reboots are proven by a changed Linux `boot_id`, and serial
  waits use vmscreen marks and rendered, line-anchored text. The module copies
  the private key only into an enforced 0700 driver directory at mode 0600.
- **Release registration (VML-BL-01):** `cmru.toml` (tag `vm-lab-v*`, wheel only to GitHub Releases, notes in `VM_LAB_RELEASE_NOTES`), `assay.toml` (judged lane `vm-lab`) and an entry in `cmru.orchestration.toml` that releases `vmscreen` first. The `vmscreen>=0.1.0` floor is set (VML-BL-03).
- `wheel` gate lane: builds the vmscreen and vm-lab wheels from copies of the sources, installs both into a throwaway venv, runs `vm-lab --help` and `vmscreen --help` and checks the packaged Dockerfile. No Docker, no QEMU.
- Admission lock from an installed wheel: when the Git probe next to the module finds no repository (or no git), the lock directory is `--lock-dir` (on `start` and `disk promote`), else `VM_LAB_ADMISSION_LOCK_DIR` (absolute, existing, writable); neither: refusal naming both. The lock file name is unchanged; checkout, wrapper, editable and TrueNAS use are unchanged.
- `vm-lab/qemu-image/Dockerfile`: the QEMU container image (`debian:trixie-slim`, `qemu-system-x86`, `qemu-utils`, `procps`; no OVMF, no USER, no privileges), and the verb `vm-lab image build [--tag TAG] [--context DIR]` (default tag `vm-lab-qemu:local`; runs `docker build`).
- Image resolution for `start` with the generic profile: `--image`, else `VM_LAB_QEMU_IMAGE`, else the local tag `vm-lab-qemu:local` when `docker image inspect` finds it, else a refusal that says to run `vm-lab image build`. A Docker that cannot be asked is reported as such. The TrueNAS front has no tag fallback (`VmProfile.default_image` is unset there).
- Documented path recipes in `docs/CONSUMERS.md` (`libraries/cowtree/repo-path vm-lab --project <project>` for state, `repo-path vm-images` for bases) and the install forms (wrapper, editable, wheel, image build, vmscreen dependency, PATH note).
