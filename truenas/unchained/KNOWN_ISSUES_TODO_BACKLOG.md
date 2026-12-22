# truenas/unchained - known issues, TODO and backlog

Created 2026-11-04 when the operator's `truenas-restore-iso` work was integrated.
IDs are `TN-NN`, allocated sequentially in this file. Entries are forward-looking:
the evidence history stays in `boot-pool-patch/TODO.md`, `golden-iso/TODO.md`,
`TODO.md` and `docs/ACCEPTANCE-RESULTS.md`; each entry below names where the
detail lives. A FIXED entry means code, tests and docs landed together.

## Status

| ID | Summary | Severity | Status |
|---|---|---|---|
| TN-01 | `vanilla-iso-patcher create` needs root and leaves root-owned work trees; run it as the invoking user | Major | BLOCKED 2026-12-13 (no verified rootless path/toolchain) |
| TN-02 | Fold the generic API client and VM lifecycle CLIs (`truenas-api.py`, `install-vm.py`, `truenas_api_client.py`) into `truenas/tnt` (TNT-60 device verbs, TNT-61 disk-image import), then delete them here | Major | FIXED 2026-12-13 |
| TN-03 | Golden-image credentials are dynamic (random admin password and API key per capture, 0600 sidecar) and the baked-in secrets plus the post-restore rotation checklist are documented; each capture has an 8-hex ID in the image and sidecar names | Major | FIXED |
| TN-14 | Optional: first-boot rotation helper script that implements the post-restore checklist (golden-iso/README.md); restore itself stays unattended and unrotated by design | Minor (low priority) | OPEN |
| TN-04 | Exercise golden source/restore on a stable TrueNAS 27 release and run a live smoke test of the restore runtime on TrueNAS 28 | Minor | OPEN |
| TN-05 | Later v28 nightly: new guarded adapter plus the full API/UI matrix; never widen the exact-build fingerprint set | Minor | OPEN |
| TN-06 | Clean-target UI acceptance for the v27 `20261029-173417` bridge build | Minor | OPEN |
| TN-07 | Update/reapply retention of existing Path A container and VM records and UI Start/Stop; v28 natural update/reinstall with patched data present | Minor | OPEN |
| TN-08 | Open acceptance boundaries: guest OS boot and real KVM selection, NFS/SMB client access, real second-disk cache target and import order, UI cache controls, real SLOG/special behaviour, Path B auxiliary roles | Minor | OPEN |
| TN-09 | Legacy TrueNAS 24.10 API adapter (WebSocket/auth/job) for the shared client; moot once TN-02 lands on tnt | Minor | OPEN (live-host closure required by the TN-series brief) |
| TN-10 | Committed docs link to ignored evidence logs under `boot-pool-patch/artifacts/` and name host-specific absolute paths (`/home/vscode/...`); move durable evidence into `docs/acceptance-results/` and make references host-agnostic | Minor | OPEN |
| TN-11 | `vanilla-iso-patcher` upstream builds re-download the ISO into a per-run work directory; reuse the checksum-verified copy in the repo's ISO folder (`iso` of the path config, `downloads/iso/` in plain mode; was flat `downloads/` until RP-03; since RP-06 a copy that is still flat in the resolved `downloads` folder is reused too, and an `iso` folder created under sudo is handed to the invoking user, and so is the `.lock` file) | Minor | FIXED (19f71f7ff; RP-06 follow-up) |
| TN-12 | Registered gate lanes: confirm `unit` budget and the CoW/fsync-off lane switch (run-gate RG-149) once main's gate policy applies; keep live lanes manual | Minor | OPEN |
| TN-13 | Storage layout migration (vm-lab, downloads, cache modes, requirements naming) | Minor | FIXED (finish-truenas-iso-20261104) |
| TN-15 | `unit` and `unit-boot-pool-patch` lanes are red on main: the live-UI Playwright pin (1.64.0) no longer matches the pwmcp contract (1.64.1) | Major | FIXED (truenas-red-20261118) |
| TN-16 | `unit` and `unit-boot-pool-patch` lanes are red on main: the registered v27 RC.1 install bundle digest differs from the digest recomputed from the archive | Major | FIXED (truenas-red-20261118) |
| TN-19 | The frozen `vanilla-iso-patcher/adapters/v27/` bundle applies 14 of the 19 targets the registered `v27-rc1` build patches; decide whether that narrower set is deliberate, and re-vendor when a registered build's grouped patch set changes | Major | OPEN 2026-12-22 |
| TN-17 | Acceptance uses a fixed release-program lock path with no alternate-home override | Minor | FIXED 2026-12-13 |
| TN-18 | TrueNAS docs miss the read-only cgroup and D-Bus mount requirement inherited from vm-lab (tracked as `vm-lab` VML-BL-11) | Minor | FIXED 2026-12-13 |
| TN-20 | A7's live proof for 27.0.1 named v1001 as its venue, and v1001 is now a Debian 13 gate host; the proof depends on a peer-granted r1002 window | Major | OPEN 2026-12-22 (A7 pending, live run in flight) |

### TN-19 the frozen `v27` adapter covers 14 of the registered 19 targets

Measured 2026-12-22 while vendoring the 27.0.1 adapter, not caused by that change.
`vanilla-iso-patcher/adapters/v27/` was frozen on 2026-10-17 and holds four grouped
patches whose `+++ b/` headers name fourteen targets, and its `targets.sha256` has
the same fourteen rows. The registered `v27-rc1` build
(`boot-pool-patch/supported-builds.json`) has nineteen targets and six grouped
patches; the two copies also differ in bytes: `boot-pool-patch/v27/legacy/middleware.patch`
and `storage.patch` do not hash to the vendored files, while `libvirt.patch` and
`boot-mount.patch` do.

Targets the vendored bundle never touches:
`middlewared/plugins/boot.py`, `middlewared/plugins/disk_/availability.py`,
`middlewared/plugins/pool_/dataset_info.py`, `middlewared/plugins/pool_/export.py`,
`middlewared/plugins/pool_/pool.py` (the grouped `ui-pools.patch` set and
`zvol-blocksize.patch`, plus one `middleware.patch` file). So a 27.0.0-RC.1
`unattended-relaxed` ISO installs a 14-target patched state, while the install
bundle path (`live_v27_patch.make_bundle`, all nine series patches) installs all
nineteen.

What has to be decided: whether the narrower set was deliberate when the v27
bundle was vendored (if so, say so in `adapters/README.md` and state which
acceptance run judged it), or whether the bundle should be re-vendored from the
registered build. Either way nothing keeps a vendored adapter in step with
`boot-pool-patch` when the registered build's grouped set changes; the 27.0.1
adapter added on 2026-12-22 carries the full nineteen-target set (all six grouped
patches, proven at zero fuzz against the 27.0.1 middleware and equal to the
series result in the equivalence report).

## Entries

### TN-01 vanilla-iso-patcher must run as root

Cause: unsquashfs/mksquashfs need root to keep ownership, device nodes and xattrs
(`patch_iso.py`, `cli.py`). A killed run leaves a root-owned `.vanilla-iso-patcher-*`
work directory next to the output (230-280 MB), which breaks `git worktree remove`
and `ciu worktree rm`. Options and acceptance criteria: `TODO.md`, section
"vanilla-iso-patcher must run as root". Interim mitigation: a `--work-dir` outside
the worktree and a root cleanup helper. Closes when a full `create` runs as the
invoking user, leaves nothing root-owned, and `unsquashfs -ll` of the result equals
the root-built image except for the intended changes.

BLOCKED 2026-12-13. No rootless path could be verified in the implementation
environment. `sqfs2tar`, `tar2sqfs`, and `fakeroot` are absent (`rc=127` for
each); the standard `unsquashfs`/`mksquashfs` extraction still cannot preserve
numeric ownership, device nodes, and xattrs as the invoking user. A private user
namespace starts but does not make real device nodes creatable. Every reachable
ISO folder in this worktree and the shared downloads folder is empty, so neither
the full `create` nor the required `unsquashfs -ll` root-built comparison can
run. The throwaway-container and privileged-helper routes are outside this
run's no-root/no-Docker boundary. No partial `--work-dir` code was landed; the
measured details are also in `TODO.md`.

### TN-02 fold the shared API and VM CLIs into tnt

FIXED 2026-12-13. The capability lives in `truenas/tnt/src/tnt/`, which already
owned the offline-tested TNT-60 VM device verbs and
TNT-61 disk-image import/upload workflows (the TNT-61 live
virtual-size/convert probe remains tracked in the `tnt` backlog), plus VM lifecycle, read views, jobs,
transport, profiles, secrets, and guarded plan/apply. The remaining generic frontend
had no reviewed `cli-extended` surface and allowed caller-classified arbitrary writes
and event subscriptions that tnt's reviewed method policy intentionally does not
expose. Golden-image step 1 now validates its one-time capture key through
`tnt.profile` and `tnt.transport`; its new witness proves the profile, TLS
acknowledgement, `system.info` check, cleanup, and secret-scrubbed failure. The
retired `truenas-api.py`, `install-vm.py`, `truenas_api_client.py`, their test, local
config examples and dependency manifest were removed. `tcg_vm.py`,
`accept-update-survival.py`, and the remaining scripted workflows stay because they
drive local guests and acceptance rather than the TrueNAS API.

### TN-03 credential rotation (fixed)

Rule and detail: `golden-iso/TODO.md`; code in `golden-iso/credentials.py`, step 1
and step 2; tests `golden-iso/tests/test_credentials.py`. Step 1 replaces the sidecar
password and any earlier capture's API key at every capture. The restore is unattended
and keeps the baked-in secrets by design; the user rotates them afterwards with the
checklist in `golden-iso/README.md` ("Secrets baked into a golden ISO / what to change
after a restore"), which the Netcup restore controller points to.

### TN-14 first-boot rotation helper (optional)

A script that runs the post-restore checklist (admin password, API key, root
authorized key, SSH host keys, machine identity) on a restored host. Low priority; the
documented manual checklist is the supported path.

### TN-04..TN-09

Detail lives in `boot-pool-patch/TODO.md` ("Current checkpoint" list), `golden-iso/TODO.md`,
and `TODO.md` ("Shared API compatibility"). Live items need a TrueNAS test host or the VM
harness; they are not runnable in the shared devcontainer (no KVM, swap and loop-device
tests are forbidden on the shared host).

### TN-13 storage layout (fixed)

Disposable overlays use `cache=unsafe`, golden source disks `cache=writeback`; the API client
dependency comes from `truenas/tnt/pyproject.toml` (its `requirements-api.txt` was retired with
the frontends, TN-02). Tests: `tests/test_tcg_vm.py`,
`golden-iso/tests/test_storage_layout.py`.

Where the folders are (RP-03, supersedes the first TN-13 wording `artifacts/vm-lab/<vm>/` and flat
`downloads/`): no script hardcodes a path. `repo_paths_access.py` asks the repository path config
(through `libraries/cowtree`, `cowtree.repo_paths`) for `vm-lab` (project `truenas/unchained`; default
state dir of `tcg_vm.py`, golden step 1 and `qmp.py --socket` is `<vm-lab folder>/<name>`), `iso`
(`vanilla-iso-patcher` ISO cache and its `.<name>.lock` files) and `vm-images`. The answer is the CoW
subvolume under `$MDT_COW_ROOT/<repo>/...` when it exists, else the plain folder (`vm-lab/` in this
project, `downloads/iso/`, `downloads/vm-images/` at the repo root); outside a checkout the tools refuse
with one line naming the missing config. `golden-iso/artifacts/` still holds the built golden outputs and
secrets (not VM state). The flat files that used to sit in `downloads/` moved into the `iso` and `vm-images` folders (RP-06);
`downloads/iso/` and `downloads/vm-images/` are committed placeholders.

### TN-15 live-UI Playwright pin behind the pwmcp contract

FIXED 2026-11-18 (truenas-red-20261118). Found 2026-11-12 at main `5358386c1`.
`requirements-live-ui.txt` pinned Playwright 1.64.0 while `pwmcp/pwmcp.contract.json` (the
deployed server's coordinate, `1.64.1-r2` onward since 2026-11-04) said 1.64.1. The contract is
the source of truth because the ephemeral tester's client must match the deployed pwmcp server;
pwmcp resolves its Playwright version under the 14-day freshness rule, so the pin followed it:
`playwright==1.64.1`. The existing test `test_repository_live_ui_playwright_pin_matches_pwmcp_contract`
stays the guard; a pwmcp release that moves the contract fails it until the pin follows. Open
idea (not done): have pwmcp's `resolve-playwright-version.py --refresh` project the pin too.

### TN-16 v27 RC.1 bundle digest differs from the registry

FIXED 2026-11-18 (truenas-red-20261118). Found 2026-11-12 at main `5358386c1`. Cause: commit
`d8deaa1f9` (2026-11-03, a `run-gate.py` to `run-gate` wording sweep after dropping the dangling
launcher symlink) edited one line of `boot-pool-patch/v27/README.md`, which is a member of the
RC.1 install bundle (`v27/README.md`), so the recomputed digest moved to `0e670257...03b2` while
the registered `9d96a3ae...0409` still described the bytes of `31d4bda4d`. Proof: every other
bundle member is byte-identical to the registering commit, and restoring the README to its
pre-sweep bytes reproduces `9d96a3ae...0409` exactly; the nightly (own README, untouched) and v28
digests always matched. Fix: revert that one line (the sentence is a historical record of a
2026-10-16 run, when the launcher really was `run-gate.py`) rather than re-register, so installed
RC.1 hosts' recorded bundle digest and the nightly reapply allowlist stay valid. Guard: the
checker now prints every bundle member's SHA-256 on a mismatch, and DESIGN-GUIDE documents that
bundle members are digest-frozen.

### TN-17 acceptance lock is rooted in the release-program directory

FIXED 2026-12-13. `boot-pool-patch/acceptance/accept.py` retains the historical
`/home/vscode/vbpub-release-program-20261027/v1001.lock` default and accepts
`--lock-path PATH` or `TRUENAS_ACCEPT_LOCK_PATH=PATH`; the CLI wins over the
environment. Tests in `boot-pool-patch/tests/test_accept.py` cover both
overrides and the unchanged default. The consumer and design guides document
the precedence and the requirement that concurrent runs use the same lock.

### TN-18 TrueNAS docs miss the vm-lab mount requirement (cross-entry)

FIXED 2026-12-13 with `vm-lab` VML-BL-11. The TrueNAS README, consumer
guide and design guide now name the single `io.vbpub.hostctx=1` inspector and
its read-only `/sys/fs/cgroup` and `/run/dbus/system_bus_socket` mounts.
`tests/test_tcg_vm.py` witnesses the current scope path through the host
systemd/D-Bus inspector and proves TrueNAS start does not call
`host_pid_cgroup` or depend on `/hostproc`. The exported helper retains its
explicit `/hostproc/<pid>/cgroup` contract for standalone callers.

### TN-20 A7's named live venue (v1001) no longer exists

Found 2026-12-22. A7 is the goal's live-proof acceptance condition: "27.0.1 is proven
on a guest, on the allowed hosts" — one bounded 27.0.1 guest that boots, answers
the API, takes the patch (hash-verified), passes the Path A / Path B smoke, and
survives one update/reapply cycle, evidenced by a run record with the guest,
console capture, API transcript and patch state (`.controller-state/truenas/GOAL-2026-12-22.md`). The goal
named **v1001** as that host. Measured the same day through
`scripts/controller/hx.sh v1001`: v1001 is `Debian GNU/Linux 13 (trixie)`, a gate
worker, with no `midclt`/`cli`/`zpool`, no `/data`, no `/dev/kvm`, no TrueNAS ISO
in `/srv`, no `/srv/mdt-cockpit-cow`, and only the Docker images
`tester-unified:local`, buildkit and `pwmcp:1.64.1-r9` — no QEMU image. The
premise was false: the TrueNAS host this project's live lanes used no longer
exists. `boot-pool-patch/LIVE-V1001-HANDOFF.md` is stale for the same reason and
now carries a banner saying so.

The devcontainer was rejected as an alternative on measurement: its 8-core
daemon also runs two production `steamcmd` game-server containers (loadavg
6.89/7.51/10.30, read in the devcontainer on 2026-12-22 with 8 cores), so a
sustained TCG guest there spends production capacity. r1002 is the estate's only guest-capable daemon
(`debian-install-vm:0715a6723676` + `vm-lab-qemu:local`, TCG only, no `/dev/kvm`),
and A7 now depends on a peer-granted window there: a separately-named guest
(`truenas-l1-2710`, removed when the run ends), single-guest, never concurrent
with the peer's own witness, and the `debian-install-vm-harness-0715a6723676`
apt-cacher-ng container left untouched.

**A7 has not been claimed as run.** The implementer's live-run record
(`L1-27.0.1-live.md` in the controller's gitignored `runs/` directory) did not
exist when this entry was written, so the outcome is pending; the controller
replaces this paragraph with the record's verdict and its pointer, and a BLOCKED
verdict stays BLOCKED with its measurements rather than becoming an acceptance.

## TN-21 — Path A refuses any 27.0.1 build, and the fresh-install patch path has no 27.0.1 adapter

**Status:** OPEN 2026-12-22; measured on a real guest, not read from code. Severity: Major — these two defects are
why the live 27.0.1 proof stops at step 4, independent of venue. On the SAME guest, steps 1 (boot), 2 (install),
3 (API) and Path B (partition + provision, idempotent) all PASSED; steps 4-6 are what these block.

Both were measured on ONE bounded guest on r1002 holding **TrueNAS 27.0.1**, installed and root-shell verified
(`serial.log` carries `TrueNAS 27.0.1`, `Installation complete`, `reboot`, and ends `root@truenas[/]#`).
Evidence lines are quoted from `/home/runner/l1-live-r1002/logs/`.

### 1. Path A is gated on the build being literally a "v27 build"

`lane-path-a.log` (18:59:43Z):

```
A_START=2026-12-22T18:59:43Z
FAIL: Path A root provisioning is registered only for v27 builds, got '27.0.1'
PATH_A_EXIT=1
```

27.0.1 is registered (`supported-builds.json`: `27.0.1` -> `v27-27.0.1` / `v27.0.1` / 19 targets) and Path A has
exactly one meaning — create the empty 2 GiB managed root — but the lane refuses on a **version-string** test
rather than on the adapter's applicability. So the newest registered build cannot use Path A at all, while
`27.0.0-RC.1` can. **Path A is not version-specific in intent; the guard is.**

### 2. No exact fresh-install adapter for 27.0.1, though a fingerprint was accepted

`live-v27-patch-direct.log` (18:53:41Z):

```
[stage] uploading fingerprinted v27 adapter bundle sha256=e04f784d6f74c7d3de2c1990b51c07bcb17c0555382ee103ec385cb1f761ecc2
[readonly-inventory] profile=path-a version=27.0.1 direct_pools={'boot-pool': 'ONLINE'} user-data-absent=true ...
FAIL: remote command failed (1): bash
no exact v27 fresh-install adapter for 27.0.1
```

The bundle uploads under a verified fingerprint, then the remote rejects it as "no exact v27 fresh-install
adapter". This is **TN-19's prediction with a live consequence**: the frozen `adapters/v27/` bundle applies 14 of
the 19 targets the `v27-rc1` build patches, while 27.0.1's registry entry declares 19 — so the registered build
and the patch path disagree about what a 27.0.1 install is, and the disagreement is only visible on a real guest.

### What DID work on the same guest (for contrast, same evidence set)

- `lane-path-b-partition.log` **PASS** — reserved `/dev/vda4`, original GPT backed up
  (`/root/truenas-path-b-backups/truenas-path-b-gpt-20261222T190047Z-0c1d73c5.bin`), boot-pool untouched, no pool created.
- `lane-path-b-provision-2.log` **PASS** — pool created and middleware-imported, verified ONLINE on `/dev/vda4`,
  and a **repeat invocation made no changes** (idempotency proven).
- **Step 3 (API) PASSED — corrected twice, final state from the evidence.** `logs/api-jsonrpc.log` (18:51:36Z,
  authenticated JSON-RPC over websocket to the same guest) carries `auth.login_ex` → `SUCCESS` (API key),
  `system.version` → **`"TrueNAS-27.0.1"`**, and `system.info` → `version 27.0.1`, `boottime` matching the
  install's boot at 18:32:05Z, `uptime 1170.7 s`. That is a reachable, authenticated API on the installed system,
  so **the API step is PASS, not unevidenced and not failed.**
  A separate file, `api-rest-version.json` = `404: Not Found`, is NOT a reachability result at all: it is a plain
  HTTP GET to the **WebSocket** path `/api/current`, which 404s by design. (I first wrote "step 3 NOT evidenced"
  from that 404, then "UNVERIFIED" after a peer's caution, and both were wrong for the same reason — **a
  malformed probe is not a negative result, and I had the passing evidence in the same directory and did not
  read it.**)


