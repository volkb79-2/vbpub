<!-- backlog-format: 1; prefix: VML-BL- -->
# vm-lab backlog

Normative behaviour is in [README.md](README.md) and [docs/](docs/). Closed items are one line each in [archive/](archive/).
The format is [docs/BACKLOG-FORMAT.md](../docs/BACKLOG-FORMAT.md).

## VML-BL-03 — vmscreen floor or pin

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/pyproject.toml, vmscreen-v0.1.0

`pyproject.toml` depends on `vmscreen>=0.1.0`. The functional floor is the `--qemu-dump-dir` option (also checked at run time, `VMSCREEN_REQUIRED_OPTION`). The dependency has no public index to resolve from: install the vmscreen wheel from its GitHub Release (or from `libraries/vmscreen`) or use `--no-deps` for the vm-lab wheel.

The floor is 0.1.0, the first vmscreen release (`vmscreen-v0.1.0`, a GitHub Release wheel). The dependency-confusion risk of the bare name (an installer pointed at a public index could resolve a foreign `vmscreen`) is reduced by the floor but not removed: no public index carries the estate's vmscreen, so install the vmscreen wheel first (or use `--no-deps` for the vm-lab wheel) until the estate has a resolver for first-party wheels.

No vm-lab release exists yet, and its R2 mutation lane has never run (`core.py` is 62.8 % covered).

**Close-when:** vm-lab's first release notes state the install order (vmscreen wheel first, or `--no-deps`); first vm-lab release, then the R2 lane on it. The floor itself is done.

## VML-BL-04 — Start admission lock path in an installed wheel

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py

A wheel start and a checkout start share one lock only when both name the same directory (the repository's common Git directory); a wheel in a different place takes its own lock. A venv inside a repository resolves that repository's Git directory through the probe. The lookup order is in the README.

**Close-when:** the mdt-cockpit image recipe sets `VM_LAB_ADMISSION_LOCK_DIR` to the directory every starter on that host shares, and one live start from the installed wheel has taken the lock.

## VML-BL-05 — Image build placement

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** AGENTS.md

`vm-lab image build` runs a plain `docker build`; BuildKit ignores `--cgroup-parent`, so the build steps are not placed under `$CGROUP_PARENT_DEV_BACKGROUND` (AGENTS.md "Host cgroup placement"). The image is small (one apt layer), but the placement rule is not met.

**Close-when:** the build is placed on the background slice (or the rule is waived for this build in AGENTS.md), and the image is built live once on a test host.

## VML-BL-06 — Image never built; program name in messages

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/qemu-image

The Dockerfile has not been built (the package set mirrors `scripts/debian-install-v2/testing/vm/Dockerfile`). The profile `program` is still `vm_lab.py`, so messages read `vm_lab.py: ...` also from the `vm-lab` command; tests pin the text and the admission lock message.

**Close-when:** the image builds and one guest boots from it; the program name is `vm-lab` in messages, with the tests updated.

## VML-BL-07 — Start on a plain Docker host

**State:** in-progress · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab-20261124_060821-plain-host, DR-95, H6

`vm-lab start` needs a cockpit container today (self-inspection), so debian-rollback keeps a declared copy of vm-lab's argv in `poc/dr-qemu.sh`. Direction: skip self-inspection outside a cockpit container and take an explicit cgroup parent.

Source: .controller-state/design-review-2026-11-24/debian-rollback.md H6
In progress: vm-lab-20261124_060821-plain-host

**Close-when:** one live start on a test host without a cockpit container; debian-rollback `poc/dr-qemu.sh` deleted.

## VML-BL-08 — Guest session

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** DR-88, DR-95, H6

debian-rollback's `poc/dr-serial.py` has its own QMP client and a marker-framed serial `Guest` session (login, marker-framed run, reboot proven by boot_id, reset, keys). Direction: move that session into vm-lab on top of vmscreen's `QmpClient`; test images take commands via the QEMU guest agent or SSH, serial only for boot observation.

Source: .controller-state/design-review-2026-11-24/debian-rollback.md H6

**Close-when:** dr-serial imports it and has no QMP client of its own.

## VML-BL-09 — Boot an ESP fixture

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** DR-87, H3

A cheap loader-contract oracle. Build an mtools ESP image from a directory, boot it with a Debian kernel and a tiny initramfs that prints `/proc/cmdline` to serial and powers off, with OVMF vars preseeded by `virt-fw-vars` (for example `LoaderEntryOneShot`).

Source: .controller-state/design-review-2026-11-24/debian-rollback.md H3

**Close-when:** the debian-rollback lane `loader-boot` passes on a head.

## VML-BL-10 — ciu service for the image (was RP-07)

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** -

Offer the QEMU image through a ciu service instead of a local `docker build`, so every host pulls one built image.

## VML-BL-11 — TrueNAS docs miss the read-only cgroup and D-Bus mount requirement

**State:** closed · **Severity:** low · **Owner:** vm-lab · **Links:** truenas/unchained/docs/CONSUMERS.md, truenas/unchained/docs/DESIGN-GUIDE.md, truenas/unchained/tcg_vm.py

**Problem.** The TrueNAS docs (`truenas/unchained/docs/CONSUMERS.md`, `truenas/unchained/docs/DESIGN-GUIDE.md`) do not mention the read-only cgroup and D-Bus mount requirement that `tcg_vm.py` inherits from vm-lab. No TrueNAS test covers the new scope path, and `host_pid_cgroup` still needs `/hostproc`. **Wanted.** Document the mounts, add a test for the scope path, and decide whether `host_pid_cgroup` keeps the `/hostproc` requirement.

**Closed 2026-12-13.** TrueNAS documentation now names the single
`io.vbpub.hostctx=1` inspector, the read-only `/sys/fs/cgroup` and
`/run/dbus/system_bus_socket` mounts, and the systemd D-Bus scope path.
`truenas/unchained/tests/test_tcg_vm.py` proves the current TrueNAS verification
uses that scope and never calls `host_pid_cgroup`. The helper keeps its
`/hostproc/<pid>/cgroup` contract for explicit callers, but no current TrueNAS
start path depends on `/hostproc`.

## VML-BL-12 — Terminate an unresponsive guest

**State:** closed · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/README.md, vm-lab/src/vm_lab/core.py

**Problem.** `stop` only requests graceful ACPI shutdown and never force-kills, while `destroy` only removes an already stopped container. A panicked or otherwise unresponsive guest needs the operator to run `docker kill` before `vm-lab destroy`. **Wanted.** Add an explicit vm-lab verb that verifies the managed exact-name container, terminates it without deleting disk or firmware state, follows the backlog-compatible CLI conventions, and is documented in the one-host start recipe.

**Closed 2026-12-13.** `vm-lab force-stop` ships: it validates the name, requires this profile's managed label and a state directory that matches the container, deliberately does **not** require QMP to answer (that is the case it exists for), kills the exact container, and never removes it — `destroy` still owns removal, so the disk and firmware state survive. A QMP reply that is unparseable (a half-crashed QEMU emitting junk) is caught as `ValueError` and falls through to the kill rather than aborting before it. Five boundary tests cover terminate-and-keep-state, a silent QMP, junk QMP, another profile's guest, a mismatched state dir, and an already-stopped guest. Measured live the same day: a guest 123 s into a DKMS build ignored `system_powerdown` entirely and `stop` declined to force it, which is the exact scenario this verb handles.

## VML-BL-13 — Force-stop after failed placement or network verification

**State:** closed · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py

**Problem.** `cleanup_failed_start` never force-stops after a startup verification failure, including a placement or network identity failure that requires the container to stop immediately. **Wanted.** After a bounded graceful attempt, force-stop the exact managed container while preserving state; tests should cover placement and network-verification failures at the Docker boundary.

**Closed 2026-12-13.** The graceful attempt stays preferred and bounded; anything still running afterwards is force-stopped with `docker kill` on the exact container and then offered to `docker rm`, with the disk and firmware state preserved. When no QMP socket exists the wait is skipped rather than spent, because no shutdown was requested — that is the placement/network-identity failure this item names. Cleanup confirms absence only from a checked zero `docker rm` exit or Docker's exact typed absence; indeterminate inspect, kill or removal outcomes report their diagnostics instead of claiming removal. Three boundary tests: no socket → kill + rm; ACPI ignored through the whole timeout → kill + rm; the guest answers in time → still graceful, and the test asserts no kill was issued. The first version of those tests froze the fake clock and was itself OOM-killed by the gate lane; the fix advances the fake clock on every sleep and bounds the call list, because a runaway poll fails no assertion — it only eats the container.

## VML-BL-16 — Validate and verify CPU shares

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py, vm-lab/README.md

**Problem.** `--cpu-shares 1` is accepted although Docker's minimum is 2, and the running container's CPU shares are not included in post-start verification. **Wanted.** Reject values below Docker's minimum and verify the requested shares on the created container at the Docker boundary.

## VML-BL-17 — Cockpit slice validator accepts leading dash and colon

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py

**Problem.** The cockpit `validate_slice_name` regular expression accepts names beginning with `-` and names containing `:`, while plain-host mode uses the stricter unit-name grammar. **Wanted.** Apply one fail-closed systemd unit-name contract in both modes, with invalid-name tests at the placement boundary.

## VML-BL-18 — Transient-slice guard cannot reject real transient slices

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py, vm-lab/tests/test_vm_lab_plain_host.py

**Problem.** The transient-slice check only examines `FragmentPath` when systemd reports `Transient=yes`, but a real transient slice reports a non-empty `/run/systemd/transient/<name>` path. The current refusal cannot fire for a real transient unit, and its empty-fragment fixture is impossible; the real protection is the finite `memory.max` check. **Wanted.** Read `FragmentPath` unconditionally and refuse an empty value or a `/run/systemd/transient/` path, with a realistic systemd fixture.

## VML-BL-19 — Network-inspect parsing lacks Docker-output fixtures

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py, vm-lab/tests/test_vm_lab_plain_host.py

**Problem.** `inspect_network` must refuse zero, multiple, and malformed records from `docker network inspect --format '{{.Name}} {{.Driver}}'`, but the tests patch `inspect_network` and the fake Docker boundary ignores its argv. Neither the "N records" nor the malformed-output refusal is exercised. **Wanted.** Drive those refusals from representative Docker output at the fake process boundary.

## VML-BL-21 — Recipe network is not internal

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/README.md

**Problem.** The documented guest network is a dedicated bridge but not `--internal`, so it can reach external networks according to host routing policy. **Wanted.** Document the operations that need external reachability and when `--internal` is sufficient for the recipe.

## VML-BL-22 — Destroy resolves an ID prefix before an exact name

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py, vm-lab/README.md

**Problem.** `vm-lab destroy --name` passes the token to `docker inspect`, which accepts an ID prefix before it can establish that no exact container name exists. The ownership label limits the damage, but an all-hex token can still resolve to an unrelated managed container. **Wanted.** Resolve the exact name without Docker's ID-prefix fallback, and test the collision at the Docker boundary.

## VML-BL-23 — vmscreen floor reason omits direct guest imports

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/pyproject.toml, vm-lab/src/vm_lab/guest.py

**Problem.** The `vmscreen>=0.1.0` floor comment still says vm-lab runs the tool as a subprocess. `vm_lab.guest` imports `make_mark` and calls `read_serial(mark=)` directly, while `vm_lab.text` uses the subprocess path, so the recorded floor reason is incomplete. **Wanted.** State both the direct APIs and the subprocess use in the dependency rationale.

## VML-BL-24 — Wheel lane never imports `vm_lab.guest`

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/run-gate.toml, vm-lab/src/vm_lab/guest.py

**Problem.** The wheel lane builds and installs both wheels, but its smoke checks run only the console entry points and inspect the packaged image context. A missing vmscreen API needed by `vm_lab.guest` would not fail that lane. **Wanted.** Import `vm_lab.guest` from the installed vm-lab wheel and exercise the two vmscreen APIs it needs.

## VML-BL-25 — Cockpit identity scans every running container

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py

**Problem.** `inspect_current_container` runs `docker inspect` on every running container to identify itself, contrary to the operator rule to inspect only named containers. This can be expensive on a busy Docker host. **Wanted.** Read `/etc/hostname` and inspect only that exact container name, with a test at the Docker boundary.

## VML-BL-26 — `docker_inspect(name)` can resolve another object type

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py

**Problem.** `docker_inspect(name)` does not pass `--type container`, so an all-hex name can select another Docker object type before the ownership guard runs. The plain-name validator narrows the collision but does not remove it. **Wanted.** Add `--type container` and test an all-hex collision at the Docker boundary.

## VML-BL-27 — P-31b/P-31c consumer contracts after line search

**State:** open · **Severity:** medium · **Owner:** debian-rollback · **Links:** scripts/debian-rollback/poc/dr-serial.py, vm-lab/src/vm_lab/guest.py

**Problem.** P-31c still has to rewrite `INIT_FAILURE_RE` and the login patterns for the new rule that searches each rendered serial line independently. P-31b must keep installer output exactly `DR-HOSTKEY <type> <base64>` because the parser refuses a trailing comment. **Wanted.** Land both consumer contracts with their tests; do not change `vm_lab.guest` to compensate for whole-log or commented installer formats.

## VML-BL-28 — Live probe for SSH master startup under captured pipes

**State:** open · **Severity:** medium · **Owner:** operator · **Links:** vm-lab/src/vm_lab/guest.py

**Problem.** The live behaviour of `ssh -M -N -f` under `subprocess.run` with captured stdout and stderr pipes has not been confirmed. A forked master that inherits pipe descriptors could make every call wait for the full SSH timeout. **Wanted.** Run one leased probe confirming that `_invoke` returns promptly after the master is established, and record the result outside the repository.

## VML-BL-29 — Serial wait APIs treat implicit and malformed marks inconsistently

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/guest.py, vm-lab/tests/test_vm_lab_guest.py

**Problem.** `wait_serial(since=None)` silently reads the whole log because `read_serial` treats `None` as no mark, while `wait_ready(since=<malformed>, fail_on=None)` ignores the bad mark because failure checking is disabled. Equal-looking call shapes therefore have different mark semantics. **Wanted.** Define one fail-closed contract for implicit and malformed marks across both wait APIs, with truncation and malformed-mark tests.

## VML-BL-30 — Non-pattern serial arguments escape as `TypeError`

**State:** open · **Severity:** low · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/guest.py

**Problem.** `_search_serial` raises `TypeError` when `wait_serial` or `press_until` receives a value that is not a compiled pattern, bypassing the module's `GuestError` boundary. **Wanted.** Validate public serial-pattern arguments and normalize invalid inputs to `GuestError`, with behavior tests that do not depend on call shape.

## VML-BL-31 — Readiness can exhaust its budget opening the SSH master

**State:** open · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/guest.py

**Problem.** If the guest becomes ready near the wait deadline, `_open_master` gets about 0.1 seconds and raises `GuestTimeout` even though readiness was already proven. **Wanted.** Reserve a minimum master-connect budget or separate the readiness and master-establishment deadlines, with a near-deadline fake-clock test.

## VML-BL-32 — P-31a live probes run in P-31c's live check

**State:** blocked · **Severity:** medium · **Owner:** rollback · **Links:** blocked-by P-rollback-31b, P-rollback-31c, VML-BL-28, vm-lab/docs/DESIGN-GUEST-SESSION.md

**Problem.** `vm_lab.guest` is merged with its live behaviour pinned only at fake boundaries. Two live checks are still owed: design section 6's container-address reachability through `attached_to_network`, including a Docker `--internal` guest network, and VML-BL-28's `ssh -M -N -f` startup under captured pipes. They were not run for P-31a: the probe as written runs from the cockpit container, which is cockpit-only, and a stock Debian cloud guest has no working sshd without a seed, so an SSH-capable guest exists only after P-31b (install key and `DR-HOSTKEY` lines). **Wanted.** P-31c's leased live check runs both on the rebuilt bases, from a capped container standing in for the cockpit, and records the results in section 6 of the design note.

## VML-BL-33 — `start` cannot tell a Secure Boot guest from a plain one

**State:** closed (merged `33b00f474`; `--secure-boot` and `validate_secure_boot_firmware` at `core.py:2297-2341`, four tests at `vm-lab/tests/test_vm_lab.py:554-644`) · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/src/vm_lab/core.py, vm-lab/README.md#secure-boot-firmware, DR-186

**Closed 2026-12-14.** Every item under *Wanted* is delivered: `start --secure-boot` refuses before the
admission lock, Docker or any state write (`cmd_start` calls `validate_secure_boot_firmware` at
`core.py:2348`, above `vm_start_admission_lock` at `:2349`); the CODE must resolve to `OVMF_CODE_4M.secboot.fd` and
the VARS must carry the `Microsoft Corporation` marker, each with its own refusal naming the plain pair;
the refuse/accept paths are covered by four tests using the two real firmware pairs as fixtures; and
`CHANGES.md` carries the entry. The residual limitation is **unchanged and deliberate**: the check is a
filename resolution plus a byte-marker count, so a plain file renamed `.secboot.fd` with a pasted marker
would still pass. The in-guest `mokutil --sb-state` half of that stronger claim belongs to DR-186, not
here. The line reading **open** above was stale for as long as the merge has existed; the code was never
missing.

**Problem.** `start` stages the caller's `--ovmf-code` / `--ovmf-vars` into the guest state directory unchanged and never looks at which firmware build they are. A guest meant to prove a signed Secure Boot chain is therefore only SB if the caller happened to pass the SB pair (`OVMF_CODE_4M.secboot.fd` + `OVMF_VARS_4M.ms.fd`); with the plain pair (`OVMF_CODE_4M.fd` + `OVMF_VARS_4M.fd`) it boots with Secure Boot OFF and looks identical from the outside — the disk still boots, so nothing signals the miss. This bit the debian-rollback m1-20261201 run: its OVMF was byte-identical to the plain `OVMF_CODE_4M.fd`, so every SB claim would have been false. The README now documents the pair and a pre-run check (the `Microsoft Corporation` count in the VARS file), but documentation alone leaves the silent failure reachable from `start`.

**Wanted.** An explicit `--secure-boot` intent on `start` that fails closed: when given, `start` verifies the firmware it was handed is SB-capable (the CODE resolves to the secboot build, and the VARS carries non-zero Microsoft PK/KEK/db entries) and refuses with a message naming the plain pair as the alternative before any Docker call or state write; when absent, behaviour is unchanged (plain firmware stays legal for every existing caller). The refusal is the "no silent non-SB guest" guarantee the README only asks a human to remember. Add `run-gate`-visible tests for the refuse/pass paths using the two real firmware pairs as fixtures, and a CHANGES entry. The engine change is a coded run, not the controller's: filed so it is not a local workaround.

## VML-BL-34 — `--resume` cannot continue a media-free boot of a guest recorded with a config media

**State:** closed · **Severity:** medium · **Owner:** vm-lab · **Links:** vm-lab/README.md, vm-lab/docs/CONSUMERS.md, vm-lab/src/vm_lab/core.py (`check_runner_manifest`, `resume_runner_manifest`)

**Problem.** The documented workflow "install with `--iso` + `--config-disk`, then boot the installed disk media-free" cannot use `--resume` to continue the second stage. `check_runner_manifest` grants an allowance for an omitted `readonly_media` but none for an omitted `config_disk`, so a resume that names neither media is refused with `differing: config_disk`. The supported route is a fresh `create` into a **new, EMPTY** state dir with `--base-disk` pointing at the installed `disk.raw`; the create path reflink-clones the disk into that dir and attaches no media. Because the create path requires the state dir to be empty, the obvious next step — copying `disk.raw` into the new state dir first, to keep the install result — makes the dir non-empty and the start is refused with `state directory is not empty`. This cost a run on 2026-12-12: every boot launcher that pre-copied the disk was refused until the copy was removed and `--base-disk` was passed instead.

**Wanted.** One of: (a) extend `check_runner_manifest` with the same kind of allowance it already grants `readonly_media`, so `--resume` can drop `config_disk` and boot the installed disk in place; or (b) document the empty-dir/`--base-disk` route explicitly in README's "Boot the installed disk after an install" section, including that a pre-copied disk makes the dir non-empty and is refused. (a) is the better fix; (b) removes the trap in the meantime. Add a boundary test for the resume-with-no-config-disk refusal message so the behaviour is pinned either way.

**Closed 2026-12-13 — (a) and (b) both.** (a) `check_runner_manifest` gained `allow_config_disk_omission`, wired to `config_disk is None` on the resume path, exactly mirroring the `readonly_media` allowance beside it; and because `config_disk` is an *input* rather than one of the start-owned keys, `resume_runner_manifest` keeps the recorded entry, so a later resume still expects it. Omitting a config disk is accepted; substituting a *different* one is still refused with `differing: config_disk`, and the new test pins both halves plus the record-keeping. (b) README's second-stage recipe previously told the reader to "repeat `--config-disk` ... because those are still compared" — that instruction was the defect, since following it is what made the media-free stage impossible; it now says the opposite and explains why. README also gained the empty-dir trap: do not pre-copy `disk.raw`, point `--base-disk` at it instead.

## VML-BL-35 — run-gate lanes and the acceptance drivers are undocumented for consumers

**State:** closed · **Severity:** low · **Owner:** vm-lab · **Links:** poc/dr-serial.py (`scripts/debian-rollback`), vm-lab/README.md, vm-lab/docs/CONSUMERS.md

**Problem.** debian-rollback's acceptance runs depend on a driver and a lane that a consumer of vm-lab cannot learn from vm-lab's own docs. `scripts/debian-rollback/poc/dr-serial.py` exposes ~15 scenarios with non-obvious keys: the kernel-backports scenario's CLI key is `backports` (the function is `scenario_kernel_backports`), so `dr-serial.py SOCKET kernel-backports` prints `unknown scenario` and exits 2. `ROLLBACK-RECOVERY.md`'s code map names three of the scenarios and none of the ones the current acceptance matrix uses (`boot-check`, `s2-s3`, `backports`). The no-DHCP acceptance boot is proven by a fixture — a `tc qdisc add dev <if> clsact` + `egress dst_port 67 drop` + `ingress dst_port 68 drop` device-layer drop plus stale-lease deletion, because an `nft` OUTPUT drop does not stop ISC `dhclient`'s `AF_PACKET` raw sockets — and that fixture is documented in no repo file at all; it has to be re-derived each run. It is also interface-name sensitive: the ZFS target names its NIC `enp0s2` and the btrfs target `eth0`, so a fixture hard-coded to `eth0` silently fails to block on a ZFS guest.

**Wanted.** A short "acceptance drivers and fixtures" section (in vm-lab or in debian-rollback `docs/`) that lists `dr-serial.py`'s scenario keys verbatim, states the `backports` key trap, and ships the device-layer DHCP-block fixture with its interface-selection rule and its self-proof line, so a no-DHCP proof cannot be claimed from a fixture that silently did nothing.

**Closed 2026-12-13.** `vm-lab/docs/CONSUMERS.md` gained "Acceptance drivers and fixtures": the
`dr-serial.py` scenario keys verbatim, with the `backports` trap named explicitly and the note that a
wrong key lists every accepted one, so the fix is to read that list. The DHCP-block fixture now exists
as a script instead of prose — `scripts/debian-rollback/poc/dr189-no-dhcp-fixture.sh` — it detects the
interface rather than assuming `eth0`, drops both directions at the qdisc (`clsact` + `matchall action
drop`, because an `nft` OUTPUT drop does not stop `dhclient`'s `AF_PACKET` sockets), deletes any on-disk
lease, and **self-proves** with `NO-DHCP-FIXTURE-ARMED iface=<name> egress_filters=<n>
ingress_filters=<n>`, which must appear in the serial log of any run claiming no-DHCP. Teardown
(`poc/dr189-review-fixture-teardown.sh`) had the same hard-coded `eth0` defect in its own right and now
reads the armed interface back out of the marker file.

## VML-BL-36 — `status` reports another guest's disk for a stopped container

**State:** OPEN (still after round 7) · **Severity:** medium · **Owner:** rollback · **Links:** vm-lab/src/vm_lab/core.py (`cmd_status`, state identity), vm-lab/tests/test_vm_lab_disk.py, DR-193

**Problem.** `cmd_status` reads the disk fields from the `--state-dir` it was handed (`describe_state_disk`,
over an unrelated `state_dir`), and compares that directory's identity with the container's state label
**only inside `if state.get("Running")`**. For a stopped container the comparison is skipped entirely, so
`vm-lab status deb1 --state-dir <another guest's dir>` exits 0 and reports that other guest's
`disk_format`/`disk_file` as `deb1`'s. The identity comparison that would catch it already exists and is
already used by `cmd_stop`; only the stopped `status` path omits it. The defect is **pinned by a test**:
`test_status_prints_the_disk_format_and_file` (`test_vm_lab_disk.py:456-459`) calls `cmd_status` for a
stopped `deb1` with a separate `overlay-guest` directory and *asserts* that its QCOW2 file is reported,
so the wrong behaviour is certified rather than merely untested. Every other `state_dir` consumer
(`start`, `stop`) resolves it `strict=True` and compares the label; `status` is the one that does not.
**Blast:** an operator or script can associate another guest's disk with the named stopped guest and act
on it — a backup from the wrong disk, a resume onto the wrong base, or a repair decision about a disk the
named guest never had.

**Wanted.** Resolve and identify the state directory whenever `state_dir` is supplied, for running AND
stopped containers, and refuse a mismatch before any disk field is placed in the result, naming the
requested container and the supplied path. Keep the running-only `qmp_status` probe where it is. Replace
the pinning assertion with the refusal case (mismatched dir ⇒ error), keep a passing same-identity case,
and add a CHANGES entry. The `--state-dir` checks in the test that use an empty directory must still show
no disk fields.

**Round 5 diagnostic (superseded).** That change resolved the pathname and opened it as two separate
lookups, then compared the pathname's `(st_dev, st_ino)` with the descriptor before and after disk
discovery. A foreign directory moved onto the pathname between resolution and `os.open` made both
stat/fstat comparisons describe the foreign directory. The path-only identity label also matched it.
The round-5 CLI witnesses replace the directory only after the descriptor is open, so they did not cover
this earlier boundary.

**Round 6 closure.** `cmd_status` now opens the supplied path exactly once and derives both the resolved
path and identity comparison from that descriptor; no pathname is re-resolved for identity or disk
discovery. Disk names are inspected with `dir_fd` on the held descriptor, and the descriptor identity is
checked before and after discovery. `state_identity` now hashes the descriptor's resolved path together
with `st_dev`/`st_ino`; every in-repository producer and consumer uses that shared function, including
the TrueNAS front, so a legitimate guest's start label and `status` comparison use the same derivation.
The new `vm_lab.main()` witness moves a foreign directory with `disk-overlay.qcow2` into place
immediately before the single open. Against the pre-round-6 `core.py` it fails with `assert 0 != 0` and
the command emitted the foreign QCOW2 fields; the fixed implementation refuses with exit 1. Running
`status` QMP remains pathname-based under VML-BL-39, and the lifecycle/console reopen family is
VML-BL-40.

**Round 7 (2026-12-22).** Round 6's pathname+`st_dev`/`st_ino` digest was refused because inodes are
reusable after deletion; a deterministic witness now stubs the coordinate pair, deletes/recreates the
same pathname, and proves the coordinate digest is equal while the new identities differ. A fresh state
directory now owns a random nonce in `.vm-lab-state-identity` (format
`vm-lab-state-identity-v1`, 0600), read relative to the directory descriptor. Labels are versioned
(`v2:<domain-separated sha256>`); unprefixed 64-hex values are legacy/unversioned and never grant a
trusted read. Running `status` keeps the descriptor through the QMP connect via
`/proc/self/fd/<fd>/qmp.sock`, so VML-BL-39 is fixed. `guests_running_on_state_dir` raises on a legacy
or invalid label rather than returning an empty safe-looking result, which blocks promotion until the
old container is recreated. `start --resume --adopt-unversioned-state` is the explicit migration path
after the old container is removed.

**Still open.** A separate directory that copies, reflinks or hard-links the nonce file has the same
identity. A whole-state-directory clone or backup restore is indistinguishable from the original,
although a rename preserving that file is the same logical state. The measured live legacy container
also still needs a planned migration. The README records the exact one-container measurement and the
fact that its host state path was unreachable from the devcontainer.

## VML-BL-37 — Stopped lifecycle verbs skip the state-directory identity check

**State:** OPEN (filed 2026-12-22 by vbpub-rollback, from the round-2 review) · **Severity:** low · **Owner:** rollback · **Links:** vm-lab/src/vm_lab/core.py (`cmd_stop`, `cmd_terminate_paused`, `cmd_force_stop`, `cmd_quit`), vm-lab/tests

`cmd_stop`, `cmd_terminate_paused`, `cmd_force_stop` and `cmd_quit` return 0
before resolving or checking `args.state_dir` when the container is already
stopped. Measured scenario: `vm-lab quit --name a --state-dir <B's dir>` on a
stopped container `a` exits 0 and prints `[aborted] a is already exited`, even
though the directory belongs to `B`. The stopped branch takes the analogous
`[stopped] a is already exited` line for `stop`.

No disk is read and no destructive action occurs, which is why this is filed
rather than treated as an urgent runtime defect. The fix direction is to move
the identity check before the not-running early return, or perform the identity
check in both the running and stopped branches, with boundary tests for all
four verbs.

## VML-BL-38 — `status` follows disk-entry symlinks inside a matching state directory

**State:** OPEN (filed 2026-12-22 from the round-4 review) · **Severity:** medium · **Owner:** rollback · **Links:** vm-lab/src/vm_lab/core.py (`describe_state_disk`, `cmd_status`), vm-lab/tests/test_vm_lab_disk.py

This is **pre-existing at base `ae320a297`**, not introduced by
VML-BL-31/36/37. `describe_state_disk` tests `disk.raw` and
`disk-overlay.qcow2`; the round-5 relative lookup
(`core.py:2933`) deliberately preserves `os.stat(name, dir_fd=...)`'s default
symlink following, because rejecting those links belongs to this entry.
Measured case 1: a matching state directory containing
`disk.raw -> ../foreign/disk.raw` makes `status` exit 0 and report the owned
symlink path as `disk_file`; reading that path yields the foreign guest's
bytes. The former mode-000 directory case is now refused when the round-5
directory descriptor cannot be opened, but a disk-entry inspection failure in
an otherwise readable directory still needs the explicit distinction below.

The other disk verbs already reject symlinks in `cmd_disk_promote`
(`core.py:3297`), `validate_raw_disk_for_snapshot` (`core.py:3469`) and
`validate_raw_disk_for_restore` (`core.py:3549`); `status` should follow that
precedent. The round-4 directory check does not cover this case because the
state directory itself remains a matching directory.

**Fix direction.** Inspect each disk entry without following symlinks, and
distinguish a missing entry from a `stat` failure: reject a symlink and report
an uninspectable disk explicitly rather than silently emitting no disk fields.
Add boundary tests for both measured cases.

## VML-BL-39 — Running `status` QMP probe was reopened by pathname

**State:** fixed (2026-12-22, VML-BL-36 round 7) · **Severity:** low · **Owner:** rollback · **Links:** vm-lab/src/vm_lab/core.py (`cmd_status`, `qmp_command`), vm-lab/tests

The round-6 descriptor protects identity validation and disk discovery, but
`cmd_status` closes it before the running-only probe. A replacement between that
descriptor's final identity check and `qmp_command(state_dir / "qmp.sock", ...)`
can therefore make `qmp_status` come from another guest's directory. Disk
fields have already been found relative to the pinned descriptor, so this residual
is limited to the QMP result; it does not restore the disk-byte confused-deputy
defect.

**Fix direction.** Keep the directory descriptor open through the QMP probe and
connect through a descriptor-relative alias, or teach the QMP path layer to
accept `dir_fd`. Add a running-status replacement test that asserts the foreign
QMP result is never emitted.

**Closure.** `cmd_status` keeps the descriptor open through the QMP connection
and passes `/proc/self/fd/<descriptor>/qmp.sock`. The replacement witness uses
two real fake QMP Unix peers: the held directory's peer receives
`query-status`, the replacement peer receives zero calls, and the command
refuses at the final path witness without printing either QMP result.

## VML-BL-40 — Lifecycle and console verbs reopen a validated state pathname

**State:** OPEN (filed 2026-12-22 from the round-6 review closure) · **Severity:** medium · **Owner:** rollback
· **Links:** vm-lab/src/vm_lab/core.py (`cmd_stop`, `cmd_terminate_paused`, `cmd_force_stop`, `cmd_quit`,
`validate_console_guest`, console QMP/serial callers), vm-lab/tests

The running lifecycle verbs resolve and identity-check the state directory, then reopen
`state_dir / "qmp.sock"` by pathname for their action. The console entry point
`validate_console_guest` has the same shape: it resolves and checks a directory and returns the pathname,
which later callers reopen for QMP, serial, screendump, typing, recording and screen reads. VML-BL-37
covers only the stopped early return; VML-BL-39 covers only running `status` QMP.

The review reproduced the lifecycle consequence through `vm_lab.main()`: a running guest A's label
matched directory path `P`; a running directory B with a fake QMP server was moved onto `P` after validation;
`stop` exited 0 and `system_powerdown` reached B's foreign QMP server. The same reopen window applies to:

- `stop`: validation, then `qmp.sock` for `system_powerdown`.
- `terminate-paused`: validation, then `qmp.sock` for `query-status`; a foreign paused result then
  gates `docker kill` of A.
- `force-stop`: validation, then `qmp.sock` for the informational query before `docker kill`.
- `quit`: validation, then `qmp.sock` for QMP `quit`.
- console validation followed by QMP for screendump, sendkey, reset, type and recording, or by the serial
  socket path for `console serial`.

**Fix direction.** Open the state directory once, hold that descriptor through the complete
action, and address socket children through `/proc/self/fd/<fd>/<socket-name>` (or teach the socket and
consumer layers an equivalent descriptor-relative interface). Do not close the directory descriptor until
the QMP/serial action has connected. Add `vm_lab.main()` replacement witnesses for each family's
externally consequential path: no foreign QMP action, no foreign paused result driving a local kill,
and no foreign serial bytes. This is a separate unit of work from the round-6 `status` disk binding.
