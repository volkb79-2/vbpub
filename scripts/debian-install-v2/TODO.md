<!-- Evidence scrub 2026-11-10: environment-specific host identities, addresses, controller paths, and key material were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# debian-install-v2 — TODO / backlog

## DECIDED (operator, 2026-12-14): the rename and the top-level move — DIV2-BL-28

**State:** decided, not started. Operator's words:

> "so lets move the rename to backlog but decided: existing v1 goes to legacy, current v2 goes to
> `debian-host-provisioner` as top level project, not below scripts. --- once your work is done, do the
> rename/move/refactor. as you said this will be a large merge."

Three parts, and the order matters because part 3 collides with every current path:

1. **`scripts/debian-install/` (v1, the legacy shell bootstrap) moves under `scripts/legacy/`.**
   It is still referenced from `README.md:65`, `docs/SWAP_CONFIGURATIONS.md:584`,
   `scripts/ssh-keygen-deploy.py:90`, `scripts/setup-authorized-keys-server.sh:78` and
   `install-debian.json:14` (a `curl | bash` of `bootstrap.sh`). Those are live entry points, so each
   reference is updated in the same change, not left to rot.
2. **`scripts/debian-install-v2/` becomes a TOP-LEVEL project `debian-host-provisioner/`** — a sibling
   of `cmru`, `assay`, `hostobs` and `vm-lab`, not a member of `scripts/`.
3. **The `-v2` suffix dies with the move**, and so does the `Debian host installer` banner: the tool
   *provisions and converges* a host. `install` is one of its verbs, not its identity.

**Why it is a "large merge" rather than a `git mv`:** measured 2026-12-14 on `fdf0b186e` —
**262 files** mention the old name, **1829 textual occurrences**, **691 occurrences of the
`debian_install_v2` Python package name**, **153 tracked files** under the directory. The Python
package directory itself (> `<dir>/debian_install_v2/`) is an **import name**, so it changes too.

**The published-path hazard (DR-156's neighbour).** The seed ISO and `build-customscript` both EMBED a
bootstrap URL (`customscript.py` `BOOTSTRAP_URL_TEMPLATE`, `raw.githubusercontent.com/.../
scripts/debian-install-v2/bootstrap-remote.py`). Every seed ISO built before this rename points at the
old path, and the fetch runs **on a fresh Debian box at boot with no tooling but `python3`**. So the old
path needs a **self-contained compatibility shim** for at least one release, or every existing seed
breaks at its first boot. Same for every profile/branch combination already in the wild.

**Do it in this order, one gated change each, so a failure is bisectable:** shim at the old path first →
move the tree → sweep the textual references → sweep the Python package name last (it breaks every
import in the test suite at once, so it wants its own gate).

**What this is NOT:** it is not part of IC-M1c. IC-M1c proves the install-and-consume sequence; a
rename during that would invalidate the exact ISO the sequence was proven on. Backlogged deliberately.

## IMPLEMENTED, NOT YET WITNESSED (DIV2-BL-29, 2026-12-14): historical finding — a caller-written `stage2_done` defeated the stage-two unit

**Found live on r1002** while running the IC-M1c acceptance sequence, and it produced a *false green*: a
`stage2_done` containing `rc=0` sitting beside a disk whose root was still 13.50 GiB with **no `@cow`
subvolume** and no `/srv/cow` fstab row.

**Implementation state (2026-12-14): the separate installer-only sentinel (listed as (b) in this entry's own
fix-direction list) is IMPLEMENTED, not yet witnessed live.** The sentinel is
`<state_dir>/stage2_installer_complete`, and the stage-two unit's skip condition is
`ConditionPathExists=!<state_dir>/stage2_installer_complete`. Both genuine non-dry-run completion paths
(btrfs in `_stage2_btrfs()` and ext4 in `resume()`) write it, and `disable-stage2` writes it because disabling
means "stage two must never run again".

Before DIV2-BL-31, `stage2_done` was the bundle's caller-facing completion marker. That conflation is superseded
below by the separate customScript and stage-one markers; the unit's `ExecStartPost` cleanup and
`_refuse_completed_install()` still use `stage2_done`. Bootstrap's resume shortcut and
`Installer.resume()` now share ONE predicate: stage two is complete iff the installer sentinel exists OR
`stage2_done` exists AND either the fixed `/var/lib/vbpub/install-v2-complete` marker and a
`cloud_init_cache_cleanup` step in `success`/`skipped` exist, or saved `phase == "done"` AND
`status == "success"` exists without the fixed marker. The cleanup step is the evidence that the guarded
stage-two tail completed: both filesystem paths write the fixed marker immediately before that step, and a
later post-stage-two failure can therefore remain settled. A caller-written marker beside stage-one's
unfinished state cannot make either resume path no-op, and a fixed marker left by a failure inside the guarded
tail is not enough by itself. Missing, invalid, or internally contradictory saved state does not certify
completion.

**Known direct-API limitation:** `Installer.resume()` called directly (not via the CLI) can trust a foreign
manifest: a schema-valid `state.json` copied from another state directory with `phase=done,status=success`,
beside a caller-written `stage2_done`, makes `stage2_complete` True before `resume()` reaches its own
saved-`state_dir` check. The CLI refuses that mismatch earlier (`_stage2_config()`). This was true of the old
marker-only predicate too.

**Known CLI coverage limit:** the UTF-8 guard is not reachable from the CLI: invalid UTF-8 in `state.json`
raises `UnicodeDecodeError` out of `bootstrap.py`'s `_stage2_config()` before an `Installer` exists. The
property is safe, but the CLI path is not covered; `_make_resume_installer()` catches only `StateError` and
would need the catch.

**The contract nobody wrote down.** Stage one does *not* complete the disk work. It installs the packages,
writes `/etc/vbpub/bootstrap.env`, writes `vbpub-bootstrap-stage2.service`, touches
`/var/lib/vbpub/bootstrap/stage1_done`, records `reboot: scheduled`, and reboots. The **real** stage two is
that unit, which runs `resume --yes` on the *next* boot and is what calls `_stage2()` → `_stage2_btrfs()`:
the root grow (`_grow_root_to_plan()`), the data area (`_configure_data_area()`, which
creates `@cow`), the swap partitions, and finally the genuine completion marker.

The unit is written by `_install_stage2()`; before the installer-only sentinel it carried, by design:

```
ConditionPathExists=/var/lib/vbpub/bootstrap/stage1_done
ConditionPathExists=!/var/lib/vbpub/bootstrap/stage2_done
```

**So any caller that writes `stage2_done` after stage one returns 0 does two bad things at once:** it records
*stage one's exit code* under *stage two's* name, and it makes the unit skip itself, so the disk work never
happens. The state file then reads `phase: stage1 | status: running` while the marker claims success.

This was hit through the NoCloud seed runner, but the same trap applies to *every* consumer: a cloud-init
`runcmd`, a manual `resume --yes`, a CI wrapper, an operator following a recipe. `build_customscript_bundle`
returns `completionMarker` (`customscript.py:192`) and a caller can reasonably read that as "write this when
you are done" — which is exactly the wrong reading for a btrfs stage two.

**Fix direction (decide, then gate):** the bundle should not hand a caller a marker path that is the
installer's own resume condition. Either
(a) `build_customscript_bundle` returns no `completionMarker` for the reboot-crossing path, or a distinct
"stage-one-finished" sentinel that is **not** `stage2_done`, and `customscript.py`'s docstring says plainly
that stage two has not run yet; or
(b) the unit's condition keys on a separate sentinel written only by `_stage2_btrfs()`'s completion path, so a
stray `stage2_done` cannot suppress the unit.

Either way it needs a witness: a caller writes `stage2_done` → the unit still runs → `@cow` exists.
**Until this is witnessed live, no acceptance result may trust a `stage2_done` written by a caller; read
`@cow`, the root size and the fstab instead.**

**The interim workaround held.** Removing the marker write from the acceptance seed's generator (and
re-running against the `installed` checkpoint) produced a genuine stage two: the unit ran on the next boot
and the disk gained `@cow`, a grown root and the `/srv/cow` row. So (a) is a workaround, not a fix.

## IMPLEMENTED (DIV2-BL-31, 2026-12-22): the bundle advertises customScript completion and an unobserved marker fails loudly

**Implemented 2026-12-22.** The stage-two unit's in-guest resume condition is
`STAGE1_COMPLETE_MARKER = "stage1_done"`. The caller-facing bundle instead
advertises `CUSTOMSCRIPT_COMPLETE_MARKER = "customscript_done"`, written by the
generated command's outermost launcher after the bootstrap exits successfully.
The Netcup preflight validates the bundle's regenerated `completionMarker`
without reconstructing its path.
`install-host.py` exits 1 when the declared marker was not observed after
monitoring. Round 7 binds `customscript_done` to a random 32-hex `attemptToken`
carried by the bundle and written into the file, and the receiver refuses a
present marker carrying another attempt's token. The local controller key is
still retained on every failure path.

The actual consumer defect was the silent exit 0 plus a marker that did not
certify the consumed work. `custom_script_completed` remains scoped to the
declared customScript marker, not full installation success; every enforced
command site retains the local key before failing on that field. Tracking an
unobserved marker changes the command status, not that field's meaning.

**Round 3 closes the remaining evidence holes.** A fresh stage one clears a
previous run's `stage1_done` before its first fallible step, so a failed early
retry cannot expose stale evidence. An automatic reboot keeps the marker only
when the transient timer named by `systemd-run` is active; a non-active timer
raises and removes it. A monitoring interrupt with a declared marker records the
marker as unobserved and exits 1, while a marker-less interrupt keeps its prior
return.

**Round 6 separates the two receivers.** The old `stage1_done` file cannot mean
both "the in-guest unit may resume stage two" and "the provider-side
customScript poller observed success": the installer writes it before the outer
bootstrap can still fail. The generated command now owns a distinct
`customscript_done` marker, clears it before its download, and writes it only
after the child bootstrap exits 0. It also clears stale `stage1_done` evidence
before its download unless completed-install state or markers are present; the
installer repeats that clear after its refusal check for direct callers.

**Round 7 closes foreign-token rejection and malformed-state asymmetry.** A present
`customscript_done` with the wrong token is refused immediately rather than
waiting for timeout, so an earlier failed execution cannot consume a later
attempt's success. The launcher's completed-install predicate now mirrors
`StateStore.load`: only valid, installer-accepted, unfinished state clears
`stage1_done`; non-object JSON, corrupt UTF-8/JSON, and unsupported schemas
preserve it as refusal evidence.

**Round 8 makes the token a launch identity.** The bundle now carries an all-zero
replacement anchor; a consumer materializes one fresh 32-hex token immediately
before submission and the launcher refuses an unmaterialized anchor. Re-running
one saved bundle therefore cannot reuse attempt A's token, whether the bundle
was written by round 8 or still carries round 7's random frozen token. Netcup
also consumes file-driven `completionMarker`/`attemptToken` metadata instead of
silently dropping it, refuses a Debian-v2 marker without an anchor, and strips
the metadata from the provider request.

DIV2-BL-29's unit-side question is **not** closed here: a caller that separately
writes `stage2_done` can still create the old false-green artifact. What this
ticket closes is that trigger in every bundle in this tree, because no
`build_customscript_bundle` result now tells a caller to write `stage2_done`.

**Original finding (retained verbatim as found on 2026-12-14):**

This is pre-existing and is not part of DIV2-BL-29. `scripts/netcup/install-host.py` polls only the
`completionMarker` returned by `build_customscript_bundle`, which remains `<state_dir>/stage2_done`. A failure
can therefore leave a caller-visible `stage2_done` where no installer sentinel exists: ext4 `_stage2()` can
fail after the caller writes it, or a failure can happen before resume even enters its guarded block.

The in-product completion predicate is now safe: it requires the installer sentinel, or `stage2_done` backed
by completed state or the fixed installer-only disk-work marker. The third-party Netcup poller is not safe
because it observes only `stage2_done`; it can report success when stage two failed. Moving that poller to the
installer-only evidence needs its own change and witness.

## OPEN (DIV2-BL-32, 2026-12-22): the advertised completion marker lives under `state_dir`, so a rollback changes its meaning

The operator ruled (2026-12-22) that this is an immediate follow-up behind DIV2-BL-31, not part of it: BL-31 is
being merged for a different reason, and folding a path change into an already-refused commit would widen it and
move `_refuse_completed_install`'s gross behaviour in the same change that renames the marker.

**Problem.** BL-31 makes `build_customscript_bundle` advertise `f"{config.state_dir}/customscript_done"`. On a btrfs
root that path is inside the running `@os-*` state, and this repo says so itself (`README.md:641`): markers
"live under `/var/lib` inside the OS state and **roll back with it**". A rollback therefore erases or resurrects
the guard while **nothing errors** — the silent-degrade shape the project forbids. Coupling the external
poller's lifecycle predicate to rolling data makes it lie at both edges, and no consumer can detect that it has.

**Wanted.** Move the advertised `completionMarker` to a path that genuinely survives a rollback. Write it at the
same point in the sequence BL-31 round 3 establishes, keep the same cleanup on step/reboot failure, and leave
`stage2_done`, the installer sentinel, `ExecStartPost` cleanup and `_refuse_completed_install` keyed exactly as
they are. Replace the `README.md:641` sentence with the new contract and add a witness that a btrfs rollback
does not change the marker's meaning. Do not widen this into the rollback-side marker story.

**THIS ENTRY AS FIRST WRITTEN CONTRADICTED ITSELF — measured 2026-12-22, resolve before implementing.** It
cited `INSTALL_COMPLETE_MARKER = "/var/lib/vbpub/install-v2-complete"` (`installer.py:526`) as a
rollback-surviving precedent on the grounds that `@root` sits outside every state. **`@root` is mounted at
`/root`, not at `/root/.vbpub`** (`installer.py:6995`, `_BOOTSTRAP_DIR = Path("/root")`), and the marker is
under **`/var/lib`**, which is in no excluded mount list (`BTRFS_ISO_EXCLUDED_MOUNTS`, `layout_policy.py:145-149`,
and `_RESERVED_MOUNT_TREES` names only `/var/lib/dpkg`, `/var/lib/apt`, `/var/lib/systemd`, `/var/lib/cloud`)
and no `@os-*` subvolume. So that marker is inside the OS state and rolls back with it — it is **not** a
precedent, it is a second instance of the same defect.

**The only paths this repo itself documents as surviving are the two in `@root`:** `README.md:639-647` and
`docs/DESIGN-GUIDE.md:639-645` both say that C4's deletion of `/root/.vbpub/firstboot.json` and
`/root/.vbpub/firstboot.started` "live in `@root` outside every state" and are "what prevents v2's install from
replaying on that rollback". **Caveat to design against, not to assume away:** `@root` is the root user's
**home** directory, and the marker is written by a process running inside the `@os-*` state during stage one —
so a marker placed there may not appear where the writer believes, or may not appear at all, depending on which
subvolume is mounted at `/root` at that moment. **Measure the mount before choosing the path**; do not adopt
`/root/.vbpub/<marker>` on the strength of the sentence alone. The reader is a `test -f` over ssh as the
configured user (default `root`, `install-host.py:1226`), so a `0700` `@root` home is readable there; any non-root
poller would need an explicit grant.

**A correction to an earlier draft of this paragraph, measured after I first wrote it.** I had written that the
advertised marker "is announced but never consumed by `pre-reinstall.py`, which reads `INSTALL_COMPLETE_MARKER`".
Both clauses are false: `INSTALL_COMPLETE_MARKER` is a different marker (the installer's own sentinel), and
`scripts/netcup/pre-reinstall.py` **does** consume the advertised one, twice — it derives the default from it
(`completion_marker: str = f"{_Config().state_dir}/{CUSTOMSCRIPT_COMPLETE_MARKER}"`) and it pins the rendered
bundle's marker against a regenerated one (`if bundle["completionMarker"] != regenerated["completionMarker"]`).
**Consequence for this entry:** the move is not "the provider poller only" — it has a SECOND in-repo consumer
whose derived default moves with it, and that derivation must take the new path from ONE source. On today's
`origin/main` (`d039b639f`) that consumer instead hard-codes the literal, so whoever implements DIV2-BL-32 lands
on top of BL-31's change and must read the merged shape, not either side.

**Also decide, in this entry:** state the new path, its permissions, who writes it, who reads it, and what a
rollback does to each. A path assertion alone is not a witness; the witness must exercise a rollback.

## IMPLEMENTED, REMOTE GATE PASSED (DIV2-BL-30, 2026-12-14): the ext-only shrink-safety probe DID run on a btrfs root before the fix

**Implemented in `45b41090d`, with the fixed/swap cause refusal in `05878af2e`,
the measured counterfactual classification in `0b7e1e01f`, remedy re-planning in
`42db54ec5`, and actual installed-pool verification in `6b0899007`.** The branch was cherry-picked onto
`origin/main` because its original commit `9547de15d` was on a separate line based on an older
integration head, not on the current `origin/main`. `_validate_root_shrink_target` now refuses a
btrfs shrink plan at the decision point, and `_root_filesystem_facts` carries a generic refusal
before either ext-only probe. The operator-facing cause is measured, not inferred from
`swap_policy`: a fixed root target is classified directly, and every growable root kind is
classified by re-planning with the pool end excluding tail swap. Plan-caused remedies depend on
the root kind:

```
swap-caused:
the btrfs root cannot be shrunk to fit swap; <a re-planned remedy: reduce swap only when 1 GiB (the legal minimum) preserves the current root; otherwise set swap_policy: "off", or use a larger disk>

plan-caused, fixed root:
the plan itself would shrink the btrfs root from the current fixed size to the configured smaller size; btrfs cannot shrink it; raise partitioning.root to at least the current size only when that re-plan fits the actual installed pool; otherwise the message reports the actual rejection and names a proven swap reduction, the applicable partitioning.data/partitioning.reserve_gb allocation, or a larger disk

plan-caused, percentage root:
the plan itself would shrink the btrfs root from ...; btrfs cannot shrink it; the remedy is chosen
by a bounded joint search over same-change edits against the actual installed pool. Every candidate
must pass the FULL plan, with the exact predicate `plan_pool(...).root_size >= current_sectors`
(not merely growth past the planned size), and an LVM candidate must also pass `plan_lvs` with the
PV's estimated VG extents. The search checks every integer root basis point by one from the first
basis point above the configured percentage through 100%, paired with the first eight percentage data volumes
individually, a joint reduction across all percentage volumes, or the LVM `pv_size`; it also tests
`vg_free_gib = 0` and every non-star LV at its supported minimum, separately and combined. The
joint partition candidate computes each volume's floor from the actual pool and its filesystem,
then allocates the required reduction in proportion to each volume's remaining headroom. The
first-eight cap bounds one-dial probes only; the all-volume joint candidate covers later volumes.
When a fixed `partitioning.reserve_gb` is present, zero-reserve candidates are part of the same
joint root/data search, not only a separate pass; the all-volume joint candidate substitutes for
repeated one-dial reserve probes. A root-unchanged reserve-only witness remains the last fallback
after the joint candidates fail. The bound follows from the grid, not from one representative
shape. The LVM branch has at most eight candidate families per root basis point: `pv_size`,
`vg_free_gib = 0`, LV-size reduction, and LV-size plus free-space reduction, each also tried
under zero reserve when the configured reserve is nonzero. A percentage root leaves at most 9,999
basis points above its configured value, and exhaustion adds one final reserve-only probe, so the
executable upper bound is `8 * 9,999 + 1 = 79,993` calls. The 79,993-call policy is attained by
a 20,000 GiB disk with `root_start=2048`, `preserve_root_size_gb=1`, `root="0.01%"`,
`reserve_gb=1`, LVM `pv_size="99.99%"`, `vg_free_gib=1`, and 12 volumes: one 1 GiB ext4 LV,
ten `"8%"` `fs: none` LVs, and one `"*"` ext4 LV, against planned `root_size=4,192,256`.
At `current_sectors=41,938,841,600`, the search reaches an accepted witness on call 79,991;
at `current_sectors=41,938,841,601`, all 79,992 generated candidates fail and the final probe
raises the total to 79,993 calls. With `preserve_root_size_gb=4`, the minimum legal root is
`"0.03%"`, leaving 9,997 basis points; the attaining shape changes `pv_size` to `"99.97%"`,
reaches an accepted witness at `current_sectors=41,938,841,600` on call 79,975, and exhausts
all 79,976 candidates plus the final probe at `current_sectors=41,938,841,601`, for
`8 * 9,997 + 1 = 79,977` calls. The 4 GiB-floor shape plans `root_size=12,580,864`; the
1 GiB-floor shape plans `root_size=4,192,256`. The earlier 20,000 GiB disk with
`preserve_root_size_gb=4`, `root="1%"`, and `pv_size="99%"` is the non-maximal shape used in the
exact-count regression test: at `current_sectors=41,938,841,600` it accepts on call 79,199,
and at `current_sectors=41,938,841,601` its 79,200 candidates plus final probe exhaust at
79,201. Elapsed time is environment-specific and is not the deterministic bound.
The `lvm-volume-sizes` candidate itself lowers fixed-GiB LVs to 1 GiB and percentage LVs to the
planner's 64 MiB extent minimum before `plan_lvs` validates it. Advice is rendered from the accepted
candidate, so every LVM sentence names every edit it performs, including a percentage `pv_size`
reduction alongside the LV-size and/or `vg_free_gib` reduction.
Partition-volume advice precedes root-only. For LVM, `pv_size` precedes `vg_free_gib`, LV-size
reduction, and their combination; a `"*"` PV tries the unchanged root-only raise before the
LV-size fallback.
Otherwise the message says use a larger pool to grow the percentage root, meaning the bounded
search found no witness; it does not claim that no same-change edit exists outside the searched
space.

plan-caused, "*" root:
the plan itself would shrink the btrfs root from ...; btrfs cannot shrink it; use a larger disk or smaller partitioning.data/partitioning.reserve_gb allocations
```

Fake-boundary tests cover both causes, a dry run, the pre-supplied-facts decision point, the action
list, every root-kind remedy, actual-tail-swap re-plans that prove a fixed root and percentage
rebalance fit, a counterfactual-only fixed-root raise that is rejected, the
legal-minimum-swap/swap-off split, the swap-less-plan exception, size rendering, and the unchanged
ext4 probe/error shape. **The remote gate witness PASSED on `fcb413dd8`: `rgw-20261214T233604-p3220643-r0-r1-v1001`,
`verdict PASS`, `exit_code 0`, `run-gate.commit=fcb413dd8848cff0d4adf9c91a9d04025e25648c`, `2126 passed,
16 deselected`, `slice_oom_kill_delta=0`, with `binding: verified` on the independent
`rgw-20261214T233330-p3209150-r0-r1-v1001` as well.**

**Known limitation (pre-existing, not fixed on this branch).** `_is_btrfs_root()` fails open before
discovery because `root_fs` defaults to `"ext4"` and `_discover_root()`'s dry-run branch hardcodes
ext4, so `install --dry-run` on a real btrfs host previews an ext4-shaped plan and never reaches the
btrfs shrink refusal; every shipped live install path inspects the root filesystem first.

**Found live** on the first swap-partition acceptance attempt (`swap_policy: on`,
`swap_partition_count: 1`, on an ISO-installed btrfs root). Stage one ended `rc=1` with:

```
[ERROR] action failed (19): read root filesystem block size
```

**Where it comes from.** `_validate_root_shrink_target` → `_root_shrink_safety_facts` →
`_root_filesystem_facts` runs **`dumpe2fs -h`** and **`resize2fs -P`** against
`self.root_partition_path` to read `(block_size, minimum_blocks)`. Those are **ext2/3/4-only
tools**; on a btrfs root `dumpe2fs` exits non-zero, the action fails, and the run stops there. The
btrfs backend has no equivalent read-only pair.

**When it runs.** Only on the branch `if target_root_size < root_size` in
`_plan_swap_partitions`, gated by `validate_shrink_safety`. So it needs a plan that implies a
**shrink**. In the failing run that happened because the guest was booted from a disk whose stage two
had ALREADY grown the root 13.50 → 19.50 GiB, and 4 GiB of swap (`automatic_swap_size_gb` =
min(2 × 4 GiB RAM, 20 % of 20 GiB) = 4 GiB) no longer fitted after it — so the planner proposed
shrinking, on a filesystem that deliberately has **no** shrink hook (`root_shrink: skipped, no btrfs
shrink hook: the root cannot be shrunk`).

**Two defects, not one:**

1. **A btrfs root can reach a code path that calls ext-only tools.** The shrink is impossible on btrfs (the
   product says so), so the plan should never be *validated* as if it could happen. Either refuse with a
   btrfs-named reason ("swap of N GiB does not fit after the current root and the btrfs root cannot be
   shrunk; reduce swap_disk_total_gb"), or take the growth path. What must not happen is a `dumpe2fs` call on
   btrfs whose failure reads as "cannot read block size".
2. **The failure is late and opaque.** `action failed (19): read root filesystem block size` names an
   internal action, not the operator's decision (`swap_disk_total_gb` too large for the remaining space).

**Implemented fix:** the btrfs branch refuses shrink validation at its decision point because the
operation cannot happen, before either ext tool. Tests drive both a swap-caused shrink and a
fixed-`partitioning.root` shrink with swap off. The latter pre-supplies safety facts so removing the
decision-point guard cannot be masked by the lower probe-boundary guard.

**Not the same as IC-M1c:** this is independent of the mount-option item, and it is the first time
`swap_policy: on` has ever been run on a btrfs root.

## OPEN (IC-M1c, 2026-12-14; CORRECTED 2026-12-22): the live-mount check DOES work; the errno is the functional proof

The IC-M1c milestone says its last evidence is that the live `/srv/cow` mount *reports*
`user_subvol_rm_allowed`. **Measured on the acceptance run's own disk, that phrasing cannot be
executed**, and three attempted oracles were tried and each was rejected by a positive/negative
control rather than accepted on a plausible-looking green:

1. ~~**`/proc/mounts` does not carry it.**~~ **CORRECTED 2026-12-22 — this claim is FALSE, and it was
   the entry's central premise.** `user_subvol_rm_allowed` **IS** echoed per mount by the kernel. Measured
   on both hosts, not inferred: on r1002, `/proc/mounts` line 22 is
   `/dev/vda4 /srv/cow btrfs rw,noatime,discard=async,space_cache=v2,user_subvol_rm_allowed,subvolid=5,subvol=/`
   and `grep -c user_subvol_rm_allowed /proc/mounts` returns **1**; the devcontainer's own CoW mount
   (`/dev/mapper/gstammtisch--vg-devcontainers--cow` on `/srv/mdt-cockpit-cow/vb`) carries it too.
   `findmnt -o OPTIONS` — which `scripts/netcup/runner/provision-runner.sh:117` actually uses — returns it
   as well, so **both production checks already work.** The original reading came from a mount that did
   not have the option applied; the option being declared on a *row* is what puts it in that mount's
   option string, which is precisely the fact the check is meant to establish. **Do not rewrite IC-M1c
   around this premise.**
2. **"An unprivileged user can delete a subvolume it created" is vacuous.** btrfs lets a subvolume's
   **owner** delete it regardless of the flag. The pre-fix disk (which has no `user_subvol_rm_allowed`
   in `/etc/fstab` at all) answers *CAN delete* to that test exactly as the post-fix disk does.
3. **A non-owner delete is domain-filtered first.** With the flag ON the kernel moves the refusal from
   `EPERM` (`Operation not permitted`) to `EACCES` (`Permission denied`), which shows the flag is
   *reaching the kernel* — but in a containerised mount namespace the delete is still refused
   (`btrfs` also reports `cannot read default subvolume id: Operation not permitted`). So the errno
   distinguishes the two mount states, and the operation still does not succeed. Not a usable oracle:
   a test keyed to "delete succeeded" would be red on a correct host.

**So what CAN be asserted, and is what the acceptance run now records:** the option is present on the
`/srv/cow` row of `/etc/fstab` — the durable, reviewable artifact — **and it appears in the live mount's
option string (`/proc/mounts` and `findmnt -o OPTIONS`), which is the direct check.** Keep the errno
differential (item 3) as the *functional* proof that the flag reaches the kernel, and the owner
create+delete as the capability exercise. **Item 1 is withdrawn: the kernel does echo it, so the
"documented check is not its real check" conclusion does not follow.** (With the vfat UUID shape and the
`stage2_done` contract there are still two such cases in this product, not three.)

### the VM run (operator ruling 2026-12-14, "test with user in VM"): PASSED both ways

A guest booted from the acceptance-produced disk (`…/sb-run/stage2e/disk.raw`), with `/srv/cow` mounted
**by systemd from the disk's own fstab row** (`Mounted srv-cow.mount - /srv/cow`), then ran
`…/sb-run/inspect/in-vm-subvol-rm2.sh` as root at first boot:

| Signal | Measured | Meaning |
|---|---|---|
| non-owner delete errno | **`EACCES`** | flag is ON (a non-owner is refused only for ownership; flag OFF would be `EPERM`) |
| unprivileged **owner** creates + deletes its own subvolume | **`rc=0`** | the capability the option exists to grant, exercised with no privilege |
| `/srv/cow` fstab row | `…,user_subvol_rm_allowed,subvol=@cow 0 0` | the durable artifact |

**The first version of that script inverted its own verdict** and printed `REFUSED` for an `EACCES` — the
correct answer reported as a failure. The lesson is the entry's own point: a check that cannot distinguish
ON from OFF must not be trusted in either direction. **The errno is the discriminator, and the owner
create+delete is the functional proof; do not use "the delete failed" as evidence of anything.**

### RESOLVED by operator ruling 2026-12-14: swap IS partitions — C6 is withdrawn

`debian-rollback/docs/DESIGN-INSTALL-CONVERGENCE.md` §C6 used to say btrfs swap is **a swapfile in `@swap`**,
made by v2 with `btrfs filesystem mkswapfile`. **The operator ruled that out:** swap partitions are what
`debian-install-v2` sets up and what was always intended, and swap does not belong on the CoW partition. C6 is
rewritten to partitions and U7 is closed as not-needed.

The evidence that this was a *wiring* gap rather than a capability gap is kept because it bounds the
alternative: `mkswapfile` **is** present in Debian 13's btrfs-progs (v6.14 responds to `--help`, default 2 GiB,
minimum 40 KiB), and `BtrfsBackend.format_swap` (`root_backends.py:145`) is an explicit decision — "a swap
partition is a plain block device: the same `mkswap` ran on ext4 hosts". `@swap` stays in
`RESERVED_BTRFS_SUBVOLUMES` (`layout_policy.py:107-111`) and a config still may not declare it; nothing should
re-open it without a new operator ruling.

**So what is left is only evidence:** `swap_policy: on` with `swap_partition_count >= 1` on a btrfs root has
**never been run** — both acceptance sequences used `swap_policy: off`. IC-M1's item is "swap partitions active
and in fstab", which is a VM run, not a code change.

## OPEN (IC-M1a follow-ups, 2026-11-24): btrfs swap, installed-host re-benchmark, and integration

**Status:** open by the IC-M1a package split; no host or VM work belongs here.

- WP-10 P3 implements the ext4 install-time span transaction: one temporary
  `vbpub-swap-span` partition replaces the contiguous tail swaps for iobench,
  then the markers are wiped and the regular swaps are restored. It creates no
  permanent `iobench-raw` partition or `@swap` swapfile. Its resume table and
  refusal rules are in `IO-BENCHMARK-DESIGN.md`.
- Btrfs swap and the root grow are **applied**: a btrfs config may set
  `swap_policy: on` with a positive `swap_partition_count`, and stage two
  activates the planned tail swaps and grows the root partition and
  filesystem through `root_backends.py`'s `BtrfsBackend`. **PROVEN LIVE
  2026-12-14** on a 20 GiB QEMU guest (4096 MiB, TCG) installed by the dr ISO
  and consumed by stage two via `vbpub-bootstrap-stage2.service`: the kernel
  logged

  ```
  BTRFS info (device vda2): resize device /dev/vda2 (devid 1)
      from 14494466048 to 20935868416
  ```

  i.e. the root grew 13.50 GiB -> 19.50 GiB on a real installer-produced
  btrfs root, not the fake boundary and not a dry run. This closes the
  "one live probe must confirm the resize" item below. **What this does and
  does not cover:** the grow demonstrably happened and the device line came
  from the kernel rather than from the tool's own reporting; the
  `filesystem show --raw` read-back is still asserted only by the tool, so a
  later acceptance run should capture that line too before a release note
  quotes the geometry it reports.
- ~~**Unproven live:** `btrfs filesystem resize max /` has only been exercised
  against the fake boundary and a dry run, so one live probe must confirm the
  `filesystem show --raw` device line and the resize before a release note
  claims it.~~ **Resize: PROVEN (2026-12-14, see the entry above).
  `filesystem show --raw` read-back: still tool-reported only.**
- Btrfs benchmark support remains open. Planning retains
  `btrfs_iobench_raw_unavailable`, and stage two records
  `iobench_raw_unavailable_on_btrfs`; io.cost stays unconfigured there.
- Re-benchmarking an installed ext4 host remains open. The existing
  `tools/swap-bench-window.sh` behavior is unchanged by WP-10 P3.
- **IC-M1c owes the acceptance lane, and the docs cited one that does not exist.**
  `r1-vm-iso-btrfs` was cited as `run-gate.toml:117` in
  `debian-rollback/docs/DESIGN-INSTALL-CONVERGENCE.md` §C9; that line is
  `clean_tree = false` inside `[lanes.r2]` (`jobs = 2` is line 116, the one
  above it), and no lane of that name has ever been
  declared (`run-gate.toml` carries `r0-r1`, `r2`, `r3`, `fake-integration`,
  `r1-vm-real-commit`, `gate`). The citation now says so instead of pointing at
  the wrong line. **The lane is still owed**; `examples/iso-btrfs-cow.json` gives
  it a config to drive and does not stand in for the run.
- The ISO-installed btrfs root has **no live evidence at all**: `test_btrfs_root.py`
  is fake-boundary by its own docstring, and `btrfs filesystem resize max /` has
  only run against that boundary and a dry run (see the line above this pair).
  IC-M1c is the required integration check; nothing in this package discharges it.
- IC-M1b owns the dr first-boot hook/bundle handoff, the ISO netcup console
  option, and `/.top` mode 0700. IC-M1c owns the `r1-vm-iso-btrfs` lane and the
  runner's btrfs CoW mount/acceptance. IC-M1a must not add those files or claim
  their milestone evidence.
- IC-M6 owns ZFS-root support; IC-M1a detects it and refuses with
  `root_fs_unsupported`.
- `plan --dry-run` on a btrfs root now refuses with
  `btrfs_plan_requires_real_geometry` (it needs live geometry) instead of
  printing an invented ext4-shaped partition table; B1 below is closed by
  that refusal. Previewing a planned btrfs layout from values alone (the
  offline `--disk-size` preview shape) is still open.
- `swap_partition_count: 0` with `swap_policy: "on"` no longer has a config
  guard: schema 2 loads it and each root filesystem's own named plan rule
  refuses it (`ext4_swap_partition_count_required`, and for btrfs `the plan
  needs at least one partition slot`).
- Open design decision: data-subvolume fstab rows currently have no `nofail`, so a missing subvolume can send boot to emergency mode; decide whether that stricter boot dependency is intended.
- IC-M1b must add `user_subvol_rm_allowed` to the root btrfs option set in dr's `install-btrfs.sh` `OPTS`, and IC-M1c must verify the live `/srv/cow` mount reports it; v2 keeps the harmless data-row option meanwhile.
  **IC-M1b's own evidence: WITNESSED (2026-12-14).** On a stage-one checkpoint of the rebuilt ISO
  (`0d53e707f`, `stage1c/disk.snapshot-installed.raw`, sha256 `65e80d75f4278ba2…`, root subvolume
  `@os-000001-20261214-100904Z-install`) **every btrfs row dr wrote carries the option** — `/`, `/home`,
  `/root`, `/srv`, `/var/www`, `/var/log`, `/var/lib/docker`, `/var/lib/containers`, `/var/lib/postgresql`,
  `/var/lib/mysql`, `/usr/local`, `/.top` — where the pre-IC-M1b checkpoint (`fdf0b186e`,
  sha256 `1c37179d…`) had it on **no** row. Same installer, same d-i, same filesystem, one commit apart.
  The read was taken **read-only and before stage two**, which is the only point where dr's row is still
  dr's: stage two rewrites `/etc/fstab` and appends the option itself in
  `_btrfs_subvolume_fstab_entry()`, which is
  exactly how the previous run mistook v2's row for dr's. **IC-M1c's half of this line is the part that
  cannot be run — see the IC-M1c entry above.**
- B1: **closed** by `btrfs_plan_requires_real_geometry` (a dry-run btrfs
  preview refuses instead of reaching `_disk_facts()`). Build on it, do not
  re-open the invent-a-table fallback.
- B2: **closed** — `_stage2_btrfs` now guards the `stage2_done` marker with `not dry_run`, the same rule `resume()` applies to the ext4 path.
- B3: **closed** — the btrfs completion summary now heads the list "Btrfs skips/warnings", because a btrfs stage two really warns now (the benchmark skip) and no longer only skips.

## IMPLEMENTED (DIV2-BL-06, unreleased): bound KSM advisor work and scanner wakeups

**Status:** IMPLEMENTED in this unreleased change.

The KSM tmpfiles drop-in sets `advisor_max_cpu=10` percent of one core,
`advisor_target_scan_time=300` seconds, and `sleep_millisecs=100`. Host
measurements showed the advisor cap alone left ksmd near 15% of a core under
load, while the 100 ms sleep reduced it to about 4%. All three settings are
installer-configurable with validated `ksm_advisor_max_cpu_percent`,
`ksm_target_scan_time_seconds`, and `ksm_sleep_millisecs` values. The existing
best-effort behavior remains: a kernel missing one of the sysfs knobs gets a
warning for that tmpfiles entry and installation continues. README,
DESIGN-GUIDE, CONSUMERS, and CHANGES document the policy and the required
existing-host refresh command. Regression coverage pins rendered content,
config bounds, and missing-knob handling.

## OPEN (DIV2-BL-07, 2026-11-12): bound the KSM scanner sleep value to the kernel range

**Status:** OPEN; follow-up to the configurable `ksm_sleep_millisecs` setting
in the KSM tmpfiles work. Source: `debian_install_v2/config.py:479-480`,
`debian_install_v2/templates.py:186`; `reports/di2-ksm-sleep-REVIEW.md:25-30`.

**Finding.** The setting rejects values below 1 ms and malformed types, but
has no upper bound. Values above 4294967295 are accepted by configuration and
then rejected by the kernel's unsigned-int sysfs parser. Since the tmpfiles
write is best-effort, installation only warns and the kernel keeps its
previous sleep interval, which can differ from the requested configuration.

**Minimal solution.** Reject values above 4294967295 before rendering the
tmpfiles entry. A smaller documented ceiling is acceptable if the supported
policy does not need the full kernel range; never accept a value the kernel
cannot apply.

**Close when.** Configuration tests accept the selected maximum and reject
maximum plus one before any tmpfiles write; the rendered maximum reaches the
expected sysfs entry; existing zero, negative, bool, float, string, null, and
injection cases remain rejected; and the registered `r0-r1` lane passes.

## OPEN (DIV2-BL-08, 2026-11-15): apply control-plane MemoryMin to completed installations

The `div2-memorymin` installer change writes `MemoryMin` drop-ins for all
six fleetd units on the default profile (four when Docker installation is
disabled) plus the derived `system.slice` floor, including on an incomplete
stage-two resume. It does not retrofit
hosts whose install-complete marker is already present. The two
8 GiB hosts in the 2026-11-15 measurement therefore still need either
an in-place application of the documented drop-ins or a reinstall — and
the measured table now differs from whatever the placeholder round would have
written, so a retrofit must apply the current table, not the old numbers. This
is operator-approved host work to schedule separately; do not run the installer
or edit hosts as part of this backlog item. Verification permits absent or
masked cgprofile/psi-guard optional units; fleetd treats either as a missing
fact and keeps its profile-constant fallback until all six facts are positive.
Keep fleetd-reserve's per-service list aligned with
`docs/CONTROL-PLANE-MEMORY.md`.

## DONE in code (DIV2-BL-09, closed 2026-11-15): ancestor protection is installed and read back

**State:** closed by the measured-table change in this wave. **Filed:**
2026-11-15.

The installer now writes drop-ins for all six fleetd units AND for the
`system.slice` ancestor that makes them effective. The canonical units
`cgprofiled.service` (installed by `cgprofiled install`) and
`mdt-psi-guard.service` (installed by mdt-cockpit host-setup) are optional in
the DI2 profile; an absent or masked optional unit is still skipped by
verification. The six floors now total 345 MiB (361,758,720 bytes) — measured
hot sets at 1.25 × `H` — instead of the 640 MiB placeholders. The fact
collector must report each absent optional unit as missing, not zero, so
fleetd's all-six-positive rule falls back to its profile constant until all six
units are present and report positive values. Mandatory in the default DI2
profile: `ssh.service`, `systemd-journald.service`, `docker.service`, and
`containerd.service`; the Docker pair is omitted when Docker installation is
disabled.

What the measurement settled: on v1001, per-unit `MemoryMin` is inert while
`system.slice.memory.min` is 0, because cgroup2 is mounted with
`memory_recursiveprot` (docker refaulted 231–251 MiB with 1.5 × `H` unit floors
and no slice floor, versus 0–4 MiB with a slice floor). The installer therefore
derives a `system.slice` `MemoryMin` from the same per-service table (floors of
the units under `system.slice` + 32 MiB headroom = 373 MiB), refuses a derived
value above the documented 460 MiB ceiling, and reads the value back in
`verify`. The slice drop-in sets `MemoryMin` only, so an existing
`system.slice` `MemoryLow` (r1002's `1G`) stays as it is.

What remains open and is filed separately: the per-container increment for
docker/containerd floors (DIV2-BL-11); the unexplained large-floor anomaly
(DIV2-BL-10); r1002's 1.25 × figure, which is inferred between measured 1.0 ×
and 1.5 × `H`; and the retrofit/re-measurement work: existing completed
installs still need the separate, operator-approved retrofit or reinstall
recorded in DIV2-BL-08. fleetd's per-service fallback (FD-007c) has landed in
fleetd: v1001's missing psi-guard unit is a declared-absent optional unit and
contributes 0, so this table now takes effect there too.

## OPEN (DIV2-BL-10, 2026-11-15): unexplained refaults above large `system.slice` floors

Source: the 2026-11-15 hot-set measurement report (evidence
`control-plane-hotset`, section "The system.slice ancestor finding").

On v1001 the two steps with the largest `system.slice` floors (608 MiB and
585 MiB) showed refaults that the 430–455 MiB steps did not: docker 45–99 and
162–185 MiB journald refaults in one step, docker 95–147 and 64–72 MiB
journald in the other, although the units' `memory.current` (journald about
40 MiB, docker about 110 MiB) stayed far below their floors. The same 608 MiB
step was clean on r1002. Candidate causes (journal file churn from
`journalctl -t` scans, previous-step residue) were not isolated, so the effect
is unexplained rather than attributed.

**Current mitigation.** The installer refuses a derived `system.slice`
`MemoryMin` above 460 MiB (`CONTROL_PLANE_SYSTEM_SLICE_MEMORY_MIN_CEILING_MIB`),
so a future table change cannot silently cross into that range; the current
derived value is 373 MiB. This is a documented limit, not a diagnosis.

**Close when.** A repeat measurement at 585–610 MiB isolates the cause (for
example by removing journal churn and the previous step's residue as variables),
and either the ceiling is removed with the cause documented or the ceiling is
kept with a measured reason for the observed refaults. Do not raise the ceiling
on the strength of a single clean run.

## OPEN (DIV2-BL-11, 2026-11-15): per-container increment for docker/containerd floors

The measured docker (`H` 156–168 MiB) and containerd (`H` 69–73 MiB, including
the container shims, which live in containerd's cgroup) hot sets were taken with
the two containers that existed on the test hosts plus the probe containers.
Running containers add to both: docker's own bookkeeping and containerd's
per-shim pages. The floors in `docs/CONTROL-PLANE-MEMORY.md` are therefore a
**base, not a bound**, which is inferred, not measured.

**Close when.** docker/containerd hot sets are measured at several running
container counts (for example 2, 8, 32) with the same protocol, and the result
is either a measured per-container increment added to the table by code or a
documented container-count limit with a measured justification. Until then, do
not treat the documented floors as sufficient on a host that carries many
containers.

## DONE in code (DIV2-BL-12, closed 2026-11-15): installed-RAM bound on the control-plane floors

**State:** closed by the `div2-memorymin-rambound` change. **Filed:**
2026-11-15 (reviewer finding F1 of `pi-memorymin-measured`).

The per-service floors and the derived `system.slice` floor (373 MiB) are fixed
measured values, and the installer previously did not compare them with
installed RAM: on a host far smaller than the 8 GiB test hosts it would still
configure the same floors, and the kernel clamps them silently. `MemoryMin`
only protects pages the cgroup actually uses, so the practical exposure is
bounded by real `system.slice` usage, but a floor that is a large fraction of
RAM is no longer a "hot set" floor.

**What closed it.** The installer now charges the floors that actually claim
RAM — the derived `system.slice` floor plus the floors of units outside that
slice (`cgprofiled.service`) = 377 MiB (395,313,152 bytes) on the default
profile — and refuses when they exceed **10% of `MemTotal`**
(`CONTROL_PLANE_MEMORY_MIN_RAM_BOUND_PERCENT`). 4.6% is the measured ratio on
an 8 GiB host, so 10% accepts both 8 GiB test hosts with headroom while the
smallest accepted host is about 3.7 GiB. It refuses rather than scales: a
floor below about 1.0 × the measured hot set is the configuration the
2026-11-15 measurement showed failing, so a silently scaled table would be
meaningless. The refusal names `MemTotal`, the charged floors, the 10% bound and
the override; the check runs in configure before any drop-in is written and
again in `verify`. The documented test-guest override is
`VBPUB_ALLOW_CONTROL_PLANE_MEMORY_MIN_OVER_RAM_BOUND=yes` (explicit, no
default, forwarded to `bootstrap.env` only when set so a resumed stage-two run
agrees with stage one). `MemTotal` comes from the installer's existing
`_memory_total_bytes()` reader; a dry run keeps the 8 GiB planning assumption.
Full rationale and the boundary arithmetic: `docs/CONTROL-PLANE-MEMORY.md`
"The installed-RAM bound, and why it refuses" and `docs/DESIGN-GUIDE.md`.

Tests: `test_control_plane_memory_min.py` pins the charged-byte accounting,
accepts the real 8 GiB hosts' `MemTotal` (including values below the nominal
8 GiB), refuses a 2 GiB guest before writing anything, pins the inclusive
boundary (exact bound accepted, one byte less refused), proves the override is
the only way past it (other values are not overrides), proves the override
travels to `bootstrap.env` only when set, and proves `verify` re-checks the
bound without failing an 8 GiB host.

**What remains open.** The measurement itself was taken on 8 GiB hosts, so the
bound can only check the arithmetic share, not whether a 4 GiB host that passes
it protects its control plane as well as an 8 GiB host does; a re-measurement
on a smaller host would have to justify any change to the fraction.

## OPEN (div2-memorymin-inflated-slice-not-bound-checked, 2026-11-15, DIV2-BL-13): optional units inflate the derived floor on hosts that do not run them

The derived `system.slice` floor counts every child floor in the table
always, including `mdt-psi-guard.service` (5 MiB) on hosts where that optional
unit is not installed (v1001). The RAM bound therefore charges protection that
host cannot use, and the derived value is deliberately host-state independent
today. Closing it needs a decision between a host-independent value and a
host-accurate one; the current over-reservation (5 MiB) is inside the bound, so
this is not urgent.

## DONE (div2-data-area-v2, updated by WP-10 P3): explicit `partitioning` plan

Replaces the predecessor rule-sized layout and separate root-cap setting with
one whole-disk `partitioning` plan. It has no permanent benchmark partition,
numbers partitions by physical order, and refuses
unaccounted plans. See README "Disk layout" and
`docs/DESIGN-data-area-v2.md`. Unit tests cover the current planner; the
`r1-vm-real-commit` lane remains the real-disk-image validation and was not run
in this fix round. Deferred: `fs: zfs` as a managed filesystem, btrfs `subvol`.

## DONE (root-cap follow-ups, 2026-11-02; superseded by `partitioning`)

Stage one installs cloud-init and initramfs growth guards after the plan validates and before any initramfs
shrink hook is installed; stage two repeats them. They are installed whenever the plan fixes root (anything but `"*"`).

## DONE (requirements naming, 2026-11-02): name the optional wizard dependency by use case

Renamed the ad-hoc wizard manifest to `requirements-wizard.txt` and updated
the installer, tests, generated CLI surface, and adoption/design docs. Future
tool manifests are inventoried in the release-program requirements naming
report and will migrate in separate tool-scoped changes.

## OPEN (MDT-016 / D-HS-01-2, 2026-10-19): standalone io.cost calibration can measure through the hypervisor cache

`tools/iocost_coef_gen.py` (patched copy of the Linux generator, built by `tools/build-iocost-generator.py`)
runs `fio --direct=1 ... --time_based` and reports the mean. O_DIRECT does not defeat a hypervisor
write-back cache: one virtio host measured 4.3 GB/s read / 2 GB/s write / 94k IOPS from a disk that
saturated at ~20 MB/s with 35-60 ms write latency, so the numbers (and any io.cost model or io.max cap
derived from them) are cache readings. Shipped now for the standalone calibration consumers,
mdt-cockpit `mdt-io-baseline.py` and
`tools/iocost-calibrate.sh`): a plausibility REFUSAL for a rotational-flagged device above 1 GiB/s sequential or
20,000 random 4-KiB IOPS (one shared definition, `tools/iocost_plausibility.py`; override
`IO_BASELINE_ROTATIONAL_FLAG=ignore` for a fast virtio disk). NOT done (too large, touches the vendored patch series and the sha256): redesign the
generator to use `--fsync`/`--end_fsync` for writes, a working set larger than the cache the host can
see, and a steady-state tail measurement (ramp then measure only the last N seconds), recorded in the
output. Installer benchmarking uses the configured iobench rung against the temporary tail swap span and
does not use this generator; its measurements are also advisory and may reflect the guest-visible
virtual-disk cache. Tracked in mdt-cockpit as MDT-017.

## OPEN (operator note, 2026-10-06): evaluate Augeas for installer-managed config edits

Test Augeas as an alternative for installer-managed in-place config edits
(see [`docs/AUGEAS-EVALUATION.md`](docs/AUGEAS-EVALUATION.md)); the installer
still uses drop-ins plus whole-file templates. `augeas-tools` is now installed
with the base packages on every host for `augeaswrap`; this does not adopt
Augeas for edits performed by the installer. The only true in-place edit in v2
is the fstab swap filter, and the lens catalog has no deb822 lens. The
evaluation's code sketches were never executed; proving them in a throwaway
container remains the first step of any installer-side trial.

## IMPLEMENTED (LT-IOB, updated by WP-10 P3): io.cost benchmark step

`Installer._prepare_swap_span_benchmark()` temporarily writes the contiguous
tail swap span as `vbpub-swap-span`, runs the configured rung, wipes markers
after a final result, and restores the regular swap table through the existing
guarded transaction. The removed `iobench_raw_gb` key is accepted only when
absent or false. Installed-host re-benchmarking and btrfs swap/benchmark
support remain open above. See `IO-BENCHMARK-DESIGN.md`; fake-boundary coverage is in
`debian_install_v2/tests/test_io_benchmark.py`. The VM lane remains the real
partition-table validation and was not run in this fix round. Writing
`io.cost.model`/`io.cost.qos` remains a separate feature.

## Feature request: a zswap fill-watermark governor

There is no kernel-native way to keep the zswap compressed pool hovering
around a target fill level (e.g. "~80%, evict the excess to disk, but never
fully drain any one cgroup's pool"). The three runtime knobs under
`/sys/module/zswap/parameters/` are the entire menu, and none of them do
this:

- `max_pool_percent` — a hard ceiling on pool size, not a target.
- `accept_threshold_percent` — only matters *after* the ceiling is already
  hit; decides when to resume accepting pages, not a general fill target.
- `shrinker_enabled` — a generic, kernel-pressure-driven, cross-memcg LRU
  shrinker with no per-cgroup floor and no target percentage.

Confirmed live, twice, on the gstammtisch game host (2026-09-08, soulmask
periodic-stall investigation): enabling `shrinker_enabled` under real memory
pressure does not trim proportionally — it fully evacuates whichever
cgroup's pool it currently judges coldest, down to **0%**, with no
in-between state, and it does not recover on its own once off. First
occurrence drained one Soulmask instance's ~650-680M pool to 0 over ~7
minutes with the sibling instance untouched; re-enabled later to see if the
untouched instance would eventually go the same way, it drained a much
larger ~2.7G pool to 0 in **~2.5 minutes**, this time with a directly
observed severe stall (in-game FPS crashed to 8.3, disk-refault rate peaked
past 45,000/s). Turning `shrinker_enabled` back off stops the drain
immediately but does not restore what already moved to disk. Full
measurement detail: `scripts/gstammtisch-guide/OBSERVATION.md` §1.

**Ask:** a small userspace watcher/governor — poll
`/sys/kernel/debug/zswap/pool_total_size` (or the per-cgroup
`memory.zswap.current` for the specific cgroups that matter) against a
configured target band (e.g. 70-85% of the `max_pool_percent` ceiling), and
toggle `shrinker_enabled` on just long enough to trim back into the band,
then off again — instead of leaving it either permanently off (pool bursts
straight to disk once full, the original problem) or permanently on
(runaway full drain, the newly-discovered problem). This is host-tuning
scope, not game-specific, hence filed here rather than in gstammtisch-guide
— natural home given `debian_install_v2/README.md` §"Host tuning
(incorporated from gstammtisch-guide)" already owns `vm_swappiness`/KSM/oomd
config the same way.

Not designed or scoped beyond the above; no code exists yet.

_Captured 2026-09-08 from the live gstammtisch soulmask-stall investigation;
filed by Claude per operator request. debian-install-v2 has no CHANGES.md or
managed nyxloom backlog yet (checked `nyxloom.toml` for `[backlog_entries]`
— absent), so this file is the tracker. The host-escape helper request filed
earlier that session has since been implemented in `mdt-cockpit`.

_2026-09-08: feasibility report + implementation plan now exist —
[`zswap-shrinker-threshold-feasibility.md`](zswap-shrinker-threshold-feasibility.md)._

## DONE (LT-PREP, 2026-10-06): adopt nyxloom's Mattermost notification pattern (not the package itself)

Implemented as `debian_install_v2/notify.py` + `notify_backend` config; historical investigation below.

Operator asked (2026-09-08, netcup live-test session) whether the scp-api/
debian-install-v2 tooling could adopt nyxloom's Telegram/Mattermost
notification adapter (`nyxloom/src/nyxloom/notify.py`) instead of
maintaining its own separate Telegram-only sender, since nyxloom now has a
running Mattermost stack on main (`voice-screen-share/mattermost-server/`).

**Investigated. Findings:**

- `notify.py` is NOT a generic, importable library — it's nyxloom's own P06
  package, ~800 lines, tightly coupled to nyxloom's typed `Event`/
  `EventType`/`NotifyConfig` model plus its `storage`/`snapshot`/`log`
  modules (`from . import snapshot, storage`). Importing it would drag in
  most of nyxloom's core, not a small utility.
- Notably, nyxloom itself does **not** have a Telegram backend yet either —
  only `NtfyBackend`, the legacy `WebhookBackend`, and the new
  `MattermostBackend` are implemented (`notify.py`'s own docstring: "Telegram/
  Discord are additional subclasses later").
- What IS genuinely small and reusable: `mattermost_payload()` — folds a
  `{title, body, click, priority, tags}` note into Mattermost's incoming-
  webhook `{"text": ...}` contract (Mattermost ignores every other key),
  with priority folded into a fixed `:rotating_light:`/`:warning:` Markdown
  prefix since incoming webhooks have no real priority field. ~25 lines,
  zero third-party dependencies.
- **Why not import nyxloom as a dependency**: both `scp-api-install-host.py`
  and `debian-install-v2/bootstrap-remote.py` are deliberately single-file,
  dependency-free scripts — `bootstrap-remote.py` in particular runs on a
  freshly-imaged host with zero pip packages available, before the installer
  tree or shared CLI library exists, so pulling in a whole separate product's
  package there is a non-starter. (Same reasoning already applied the same session when
  `scp-api-install-host.py`'s `_load_env_file`/`_write_env_file` were
  duplicated rather than imported from the sibling `telegram_setup.py`.)
- **Where the real integration point is**: `debian_install_v2/installer.py`
  already has its own hand-rolled Telegram sender (`_split_for_telegram`,
  direct `api.telegram.org` calls) tightly coupled to
  `Config.telegram_bot_token`/`telegram_chat_id`/`telegram_verbose_progress`/
  `telegram_thread_id` and its own credential-file plumbing (systemd
  `LoadCredential`, `/etc/vbpub/credentials/telegram_*`).
  `scp-api-install-host.py` itself sends no notifications directly — it only
  passes `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` through into the
  customScript for `debian_install_v2` to use on the host.

**Recommendation:** borrow the pattern, don't import the package. Port a
small, adapted Mattermost-payload translator into `installer.py`, and
generalize its currently Telegram-only notifier into a pluggable backend
(new `Config` field, e.g. `notify_backend`/`webhook_url`, selecting
Telegram vs. Mattermost) — mirroring nyxloom's `NotifyBackend` shape without
depending on nyxloom itself. This is real, moderate-scope work (new Config
field(s), a new backend class, credential-file handling for a webhook URL
instead of bot-token/chat-id, a new customScript env var, tests) — scoping
it as its own follow-on task rather than folding it into the in-flight
live-test session, which is using the existing Telegram sender unchanged
for this round.

Not designed or scoped beyond the above; no code written yet.

_Captured 2026-09-08 from the netcup live-test session per operator request._

## DONE (root cap, 2026-11-02): write the boot growth guards only after the cap is validated

Stage one now installs the cloud-init and initramfs growth guards only after the planner accepts the capped tail-swap
layout, just before stage two is installed and the first reboot. The stage-one guard test covers capped, uncapped, and
refused-cap installs, asserting that refusal writes neither guard file.

## DONE (root cap, 2026-11-03): install growth guards before the initramfs shrink hook

Stage one resolves the root-shrink plan before writing anything that could
change boot behavior, then writes the cap guards before `_plan_root_shrink`
installs the hook and rebuilds initramfs images. An unplanned reboot during
`update-initramfs -k all` therefore has the guards already in place. The
recorded dry-run test asserts both guard writes precede the hook write and
initramfs rebuild; refused and uncapped paths remain covered.

## OPEN (operator decision 2026-11-04): the TrueNAS part of the seed-ISO recipe becomes a pointer to tnt

debian-install-v2 stays the seed-ISO builder only; no TrueNAS API code goes into it. The TrueNAS/Proxmox mention in
`docs/CONSUMERS.md` ("Build a private VM seed ISO", the paragraph naming TrueNAS SCALE, and the VM attach step) does not
say how the cloud image reaches the NAS. Change it so that the TrueNAS steps are a pointer to tnt (TNT-61 imports the cloud image
into a zvol, TNT-60 manages the devices), as:

1. Put the Debian cloud image (and its `.sha256` file) in the repo's `vm-images` folder and the seed ISO (and its `.sha256`) in the `iso` folder (`libraries/cowtree/repo-path vm-images` / `iso`; plain `downloads/vm-images/`, `downloads/iso/`).
2. `tnt files put <name> <dataset-dir>` (API upload from those resolved folders only, verified against the sha256; TNT-61 stage 1).
3. `tnt vm disk import <dataset-path> --zvol <pool/zvol>` (TNT-61 stage 2, with its capability probe).
4. `tnt vm create --iso <seed>`.
5. `tnt vm device add` (and `tnt vm device list/update/delete`, TNT-60, to inspect or fix the devices).

The Proxmox and Hyper-V mentions stay as they are. Acceptance: the section links tnt's CONSUMERS and names no TrueNAS API method; a
docs test (if the file has one) still passes; the existing recipe is kept as the manual fallback until tnt TNT-61 ships. Depends on tnt
TNT-60 and TNT-61 (`truenas/tnt/BACKLOG.md`).

## FIXED d951f417d (DIV2-BL-01, 2026-11-08): swap partitions carry no PARTLABEL; `vbpub-swapN` is the filesystem label

**Status:** FIXED 2026-11-09. The <host> reinstall runbook now distinguishes GPT PARTLABEL from filesystem LABEL, states that managed swap PARTLABELs are empty, and records `LABEL=vbpub-swapN` with fstab `PARTUUID`; the stale external runbook patch is retired. The preview, consumer guide, README, and wrapper use the same identifiers.

**Priority:** minor. Source: [div2-reinstall-host-RESULT.md](docs/evidence/div2-reinstall-host-RESULT.md) (layout section).

**Finding.** On the reinstalled <host> the swap partitions have an empty PARTLABEL; the names `vbpub-swap1..4` are swap filesystem labels set by `mkswap -L` in `_activate_swap_partitions()` (vda6..vda9). The plan preview printed by `show_plan()` prints the name under a `PARTLABEL` column, and [div2-reinstall-RUNBOOK.md](docs/evidence/div2-reinstall-RUNBOOK.md) lists "swap `vbpub-swap6..9`" as PARTLABELs. The swap-benchmark wrapper (see DIV2-BL-04) checks `PARTLABEL ^vbpub-swap[0-9]+$` and would refuse on this host. Only the raw iobench window depends on it, but the preview and runbook mislead.

**Fix.** Either write the PARTLABELs when partitioning (and keep the filesystem label), or key the wrapper and runbook on the fstab PARTUUID plus the filesystem label and rename the preview column. Decide one rule and state it in README "Disk layout".

**Close when.** The preview, runbook and wrapper name the same identifier and a test pins it against a planned layout.

## FIXED d951f417d (DIV2-BL-02, 2026-11-08): a failed advisory step keeps only the first line of the error

**Status:** FIXED 2026-11-09 in `d951f417d`. Failed advisory CPU and I/O steps write their complete already-redacted output under `<state_dir>` and name the log in the warned detail. Focused tests cover full text, notification, and an unwritable-log fallback.

**Priority:** minor. Source: [div2-reinstall-host-RESULT.md](docs/evidence/div2-reinstall-host-RESULT.md) (post-install check 5.2), [host-reinstall-EXEC-LOG.md](docs/evidence/host-reinstall-EXEC-LOG.md) (17:25Z).

**Finding.** An advisory step that fails is recorded as `warned` with a one-line detail: for iobench `str(exc).splitlines()[0][:400]` in `_run_io_benchmark()`, for the CPU benchmark `_cpu_benchmark_failure_text()`. On <host> the recorded state was only `iobench failed (advisory): action failed (1): run iobench veryquick on /dev/vda5`; the actual cause (`fio_option_unsupported`, DIV2-BL-03) was found only by re-running the runner by hand. The tool's stderr is not kept anywhere on the host.

**Fix.** Write the full (already redacted) stderr of a failed advisory action to a per-step log under `/var/lib/vbpub/bootstrap/` and put its path in the step detail and the notification.

**Close when.** A test with a failing advisory command shows the log file with the stderr and the path in the `warned` detail.

## OPEN — KNOWN ISSUE (DIV2-BL-03, 2026-11-08; operator decision 2026-11-10): Debian 13 fio can still refuse the installer benchmark

**Priority:** major for the installer's measured io.cost path. Source: [div2-reinstall-host-RESULT.md](docs/evidence/div2-reinstall-host-RESULT.md) (benchmark step), [host-reinstall-EXEC-LOG.md](docs/evidence/host-reinstall-EXEC-LOG.md) (17:25Z diagnostic; logs `<host>/iobench-diag-20261108/`).

**Finding.** `tools/iobench-install-runner --target /dev/vda5 ...` on the reinstalled <host> exited 1 in under a second with `Refusal: fio_option_unsupported: the installed fio does not document the option 'exclusive_open'`. Debian 13 ships fio 3.39-1: `fio --cmdhelp=exclusive_open` answers "No such command" and a `--exclusive_open=1` job is "unrecognized option". iobench hard-requires it (`devio.require_fio_option` from `stages.s0`) and its docs claim fio >= 3.30, so the installer's veryquick step can never pass on this OS image: `steps.io_benchmark = warned` and `steps.iocost = skipped: "io.cost not configured: no valid io benchmark result"` on every Debian 13 install. The root cause is an iobench item (`libraries/iobench/BACKLOG.md` IOB-BL-28); this entry tracks the installer's side.

**Fix.** After iobench fixes the exclusive-open mechanism, add a Debian 13 VM acceptance case (the `r1-vm-real-commit` style lane) where the step must reach `success` or fail with a named, recorded cause. Until then document that io.cost stays unconfigured on Debian 13 installs and must be measured later.

**Operator decision 2026-11-10.** io.cost stays unconfigured on both <host> and <host> as an explicit KNOWN ISSUE when the selected iobench rung refuses or produces no usable coefficients. WP-10 P3 now supplies the temporary end-of-disk swap span; the installer must not substitute generic earlier output, cache-inflated values, or a guessed model.

**Minimal solution.** Keep iobench's raw-write refusal as the default for general callers. The installer runner opts in only after it owns the exact planned span and verifies its size and PARTUUID. In the persisted install result and step detail, record a stable named reason together with any exact runner refusal or missing coefficient. Do not emit a vague "no valid result" or silently mark io.cost configured.

**Close when.** An install on a Debian 13 image completes the `io_benchmark` step or records a documented, named refusal in the README and persisted result, and both designated hosts show that named known-unconfigured state rather than an inferred io.cost setup.

## FIXED d951f417d and follow-up (DIV2-BL-04, 2026-11-08): swap-benchmark window wrapper hardening (review 3 nits N1-N5)

**Status:** FIXED 2026-11-09. The original N1-N5 hardening remains in place. Review blocker B2 is fixed: `end` reads the selected device's fstab options, restores only that device, and verifies its identity and active state. A fake-root test proves a second configured but inactive swap remains inactive.

**Priority:** recommended (N1), nit (N2-N5). Source: [swap-bench-window-REVIEW3.md](docs/evidence/swap-bench-window-REVIEW3.md) (verdict READY-FOR-<host>, no blocker). The wrapper is maintained in `tools/`; its former unmerged external runbook patch is retired because it described an older draft and unsafe restore scope.

**Finding and fix.**
1. N1 (script lines 78-85): the match `swapoff $dev ` misses a foreign swapoff given as `swapoff -v DEV`, `swapoff -a`, `swapoff A DEV`, or a by-partuuid/by-uuid/by-label name (systemd's own swapoff uses a by-partuuid path). `end` can then say "nothing to restore" and archive the state while that swapoff still runs (no wipe or mkswap risk; they need `active` false). Treat any live non-zombie `swapoff` process as relevant (scan `/proc/[0-9]*`, `comm = swapoff`, non-empty cmdline) and reword the "nothing to restore" text (line 196) so it does not claim as fact that no swapoff is running.
2. N2 (line 68): add `cat tr ls basename id date mv rm` to the required-tool loop (a missing `cat`/`tr`/`ls` makes `swapoff_running` and the holders check fail open); optionally pin `PATH=/usr/sbin:/usr/bin:/sbin:/bin` after line 24.
3. N3 (lines 170-173): add `lsblk -dno PARTLABEL` to the F5 identity re-check and use the low-level probe `blkid -p -s PART_ENTRY_UUID` instead of the cache-capable `blkid -s PARTUUID`.
4. N4 (runbook): run `begin --commit` inside `tmux`/`screen` (or `nohup`) so an SSH drop cannot SIGHUP the script between swapoff and wipe; a kill leaves a safe state but needs a manual `end`.
5. N5: the STILL RUNNING message says "the orphan holds the lock", true only for begin's own swapoff; a foreign swapoff does not hold `.lock`.

**Close when.** Each item is applied to the adopted wrapper or runbook, or struck out with a reason; the wrapper is in the repo with its rehearsal evidence referenced.

## OPEN (DIV2-BL-05, 2026-11-10): the install benchmark still needs measurement controls, bounded study, and live validation

**Priority:** major; blocks the measurement study and live acceptance. Source: operator decisions 2026-11-10 and `reports/iobench-iogovmon-DESIGN-2026-11.md` rev 4.1, sections 3, 5, 6, 8 and 9.

**Problem.** The installer benchmark is advisory and uses one selectable rung family. WP-10 P3 now supplies its temporary ext4 target by replacing the contiguous end-of-disk swap span with one unformatted Linux-type partition, then wiping markers and restoring swaps. Remaining work is the bounded study, measurement controls, model policy, and installed-host adjustment; this package does not add btrfs swap or installed-host re-benchmarking.

**Operator decision 2026-11-10 (design rev 4.1, binding).**

1. `run_io_benchmark` defaults to true. Every install selects one profile from `veryquick` (about 3 min), `quick` (about 7.5 min, the DEFAULT), or `standard` (about 30-35 min), with outer timeouts of 5, 12 and 45 min — the sizes the 2026-11-10 design then stated; the quick and standard wall times and all three outer timeouts are superseded by WP-10 P2 (below), which sets the outer timeouts from the rung budgets and documents about 11 and 59 min for quick and standard. All rungs use the same nested cell family and measure the same quantities at increasing length. **Superseded in WP-10 P2 (2026-11-24):** the key is `io_benchmark_profile` and the timeout table is `config.IO_BENCHMARK_OUTER_TIMEOUT_S` = veryquick 270 s, quick 780 s, standard 3660 s (each rung's iobench budget — 210, 720, 3600 s — plus 60 s). The old 45 min bound sat *below* standard's own 3600 s budget and would have killed a run iobench considers on time.
2. **Done in WP-10 P3:** on ext4, benchmark the contiguous tail swap span and restore its planned swap partitions afterward. There is no permanent benchmark partition or swapfile.
3. WP-10 P3 measures the ext4 tail-swap span directly. It adds no file-backed fallback, and a btrfs file is never used for the model. Future fallback choices remain gated on the bounded study; never substitute cache-inflated output, generic earlier output, or a guessed model.
4. During every run, `io.cost` is unconfigured and every cgroup IO control is off, with the state asserted by WP-3. The interim io.cost model is coarse and QoS stays off.
5. The bounded host study determines the verdict table and each rung's measured error by number and target type. It runs on <host> after the planned D2 install with host safety and identity checks; it is capped at 500 GB written, about 3 h active IO and 12 h elapsed, and uses adaptive repeats. No install or host change proceeds without the required operator GO.
6. Installed-host re-benchmarking remains a later package. It must use the existing guarded window workflow or a separately reviewed design; WP-10 P3 does not alter `tools/swap-bench-window.sh`.

**Minimal solution.** Implement the installer side in coordination with its owning dependencies:

1. Add `io_benchmark_profile = "quick"` with the allowed `veryquick` and `standard` values and the design's timeout table. Preserve explicit operator selection; no install silently changes rungs. **Done in WP-10 P2** (`config.IO_BENCHMARK_PROFILES`, `IO_BENCHMARK_OUTER_TIMEOUT_S`, one state dir per rung); the remaining items 2-5 stay open.
2. **Done in WP-10 P3:** route the selected rung through the iobench runner on the temporary tail-swap span; advisory failures retain their named detail and leave io.cost unconfigured.
3. Assert `io.cost` and every cgroup IO control are off before measurement, keep QoS off for the interim model, and retain the complete redacted result and refusal in the persisted install result.
4. Expose the rung summary line from the study table in the wizard. Add the final `fstrim -av` and keep `autodefrag` off.
5. Depend on the bounded study and WP-20's implementation of the nested cell family; do not infer rung accuracy or fallback eligibility from old file-target results. IOB-BL-39 owns the live rung and raw-target evidence; WP-21 owns the iogovmon scheduler and bounded adoption implementation.

**Where.**

- `scripts/debian-install-v2/debian_install_v2/config.py`, `installer.py`, `wizard.py`, and `tools/iobench-install-runner`: profile selection, measurement guards, and persisted result.
- `scripts/debian-install-v2/debian_install_v2/tests/`: default/selection, timeout, span identity and resume, refusal, IO-control-off, and no-I/O-mutation tests.
- `scripts/debian-install-v2/README.md`, `docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md` and `CHANGES.md`: rung meanings, temporary-span model, later study, and operator sequence.

**Acceptance idea.** Fake-boundary tests prove `quick` is the default, each named rung is selectable with its timeout, the temporary span is the only target, and every missing coefficient or runner refusal leaves io.cost unconfigured. They assert `io.cost` and all cgroup IO controls are off for the full measurement and that the step changes no host IO policy. The current package's controller lanes validate the table transaction; no live-host benchmark or btrfs target is claimed here.

**Close when.** The bounded study and IO-control-off assertions establish permitted coefficients, any later fallback is study-gated, the final fstrim and iogovmon handoff are implemented, live evidence on both designated hosts completes the selected rung or records the named refusal, and the operator decision is reflected in README, CONSUMERS, DESIGN-GUIDE and CHANGES `## [Unreleased]`.

## OPEN (DIV2-BL-14, 2026-11-17): the installed `vbpub-docker-cleanup.service` fails on `docker builder prune` because of the mdt buildx shim

**Observed.** On a debian-install-v2 host (r1002) the unit text `DOCKER_CLEANUP_SERVICE` (defined in `debian_install_v2/templates.py`, written by `installer.py`, which enables only its timer) fails every run since 2026-11-16 with `status=2/INVALIDARGUMENT`. Its first two `ExecStart=` lines (`docker container prune`, `docker image prune`) succeed (the journal shows `Total reclaimed space: 457.2MB`); the third, `/usr/bin/docker builder prune -af --filter until=240h`, goes through the mdt docker-buildx shim, which refuses with `MDT_BUILDKIT_SOCKET is unset; install or repair the mdt-host-setup endpoint record before building`. Result: the unit is `failed` after every timer run and build cache is never pruned.

**Related.** DIV2-BL-27 (same unit; which images must survive a prune, and who owns that knowledge).

**Do.** Decide the owner of build-cache pruning on a host that has the mdt shim: either (a) the unit supplies the endpoint the shim needs (`MDT_BUILDKIT_SOCKET` together with `BUILDKIT_HOST=unix://$MDT_BUILDKIT_SOCKET`, e.g. from the `/etc/host-endpoints.d/mdt-host-setup.env` record that mdt-host-setup publishes) and names the governed builder (`--builder NAME`) so the prune reaches the governed cache; `MDT_BUILDX_PASSTHROUGH=1` would prune only the default builder's cache and is not the same thing, or (b) the third `ExecStart=` is dropped or prefixed with `-` so a missing builder endpoint is a recorded skip rather than a failed unit, with the skip visible in the install result. Whichever is chosen, a host without buildx or without the endpoint record must not show a failed unit after a normal install.

**Acceptance idea.** A fake-root install test renders the service text and asserts the chosen behaviour for both a host with and a host without the shim endpoint; removing the guard (or the `-` prefix) makes it fail.

**Close when.** A fresh install shows `systemctl is-failed vbpub-docker-cleanup.service` false after one timer run on a host with the mdt shim, and the unit text and its test are in the repo.

## OPEN (DIV2-BL-27, 2026-12-09): the cleanup unit prunes the tester images the gate estate depends on

**Source.** TB-19 in `tester-base/KNOWN_ISSUES_TODO_BACKLOG.md` (cause found 2026-12-09), found through the hostobs
P5b-3 wave: `tester-unified-rust:rs-20261124b` had vanished from `v1001` and `r1002`, every hostobs lane died in
seconds with `Unable to find image 'tester-unified-rust:rs-20261124b'` plus `pull access denied` and
`docker run failed (exit 125)`, and the failure read as a lane defect rather than a missing input. TB-19 records the
mechanism: both hosts run this unit's `docker image prune -af --filter until=240h` weekly (next run
2026-12-14 00:04 CET) and the image was exactly 240 h old at the 2026-12-07 run.

**The ownership split, which is why this is not a one-file fix.** The prune *policy* is owned here
(`debian_install_v2/templates.py`, `DOCKER_CLEANUP_SERVICE`, written by `installer.py`); the knowledge of *what must
survive* is not owned here at all — it is the rest of the estate's declarations, today `run-gate.root.toml`
(`[environments.*] image = ...`) plus the cmru-released families (`tester-base/cmru.toml` + `VERSION`, and the
`:prev-<date>` rollback alias `promote-image.sh` keeps). A keep-list hand-copied into the unit would be a shadowing
default and would go stale silently (AGENTS.md, "Defaults and fallbacks are hazards").

**Concept (do not shrink this to a label filter).** Exempt image *instances*, never an image *family*:

1. **Derive the keep-set on every run; never type it.** Resolve the declared images from the estate's own files
   (the `run-gate.root.toml` environment images, the released family version, and the one rollback alias per family)
   to immutable ids with `docker image inspect --format '{{.Id}}'`, and refuse loudly when a declared image cannot
   be resolved — an unresolvable declaration is a fact to report, not a keep-set to guess.
2. **Prune by exact-id exclusion.** Enumerate candidates with
   `docker image ls -q --filter until=<hours>h --filter dangling=false`, subtract the resolved ids and remove the
   rest by id. Superseded generations then still go at the age bound. A `--filter label!=org.vbpub.tester` exemption
   would instead make every generation immortal and delete the disk lever this unit exists for.
3. **The pin must be a mutable alias, not a baked label.** Image labels are immutable, so a "keep" label written at
   build time stays on the old generation the moment a new one is promoted. The pin has to move at promote time
   (a `<family>:keep` alias beside the existing `:prev-<date>`), and the prune resolves it fresh each run.
4. **Treat the exemption as interim and schedule its deletion.** The durable answer is a published family
   (`ghcr.io/volkb79-2/tester-unified-rust:<VERSION>` — the cmru project `tester-base` already has and
   `tester-unified-rust` does not): with a registry the host copy is disposable, the age policy stays exactly as
   written today, and a missing image is re-pulled by digest. TB-19's contradiction ("cannot be both protected and
   prunable") then dissolves: the image is neither, it is *fetchable*.
5. **Independent of all of the above, add the preflight.** When a declared image is absent, the gate spawner must
   fail naming the condition ("tester image <tag> missing; pull or rebuild"), not surface
   `docker run failed (exit 125)`. That exit code is what let this look like a product defect for half a day.

**Do.** Record the decision on ownership: either the unit grows a derived keep-set whose only inputs are the estate
files (with a loud refusal when one cannot be resolved), or the families are published and the unit's age policy
stays untouched while the pull happens on demand. Either way add the preflight in the gate spawners (run-gate and
the `cmru tester-gate` path).

**Acceptance idea.** A fake-root install test renders the service text and asserts the exclusion mechanism (a declared
image id is in the rendered keep-set, an undeclared id is not); a preflight test proves the refusal names the missing
image tag and its remedy instead of the docker exit code; and a host run shows a generation older than the age bound
removed while the declared one survives.

**Close when.** A timer run on a fresh install leaves the declared image in place and removes a superseded generation
past the age bound, the preflight names a missing image by tag, and the unit's own docs record who owns the keep-set
input.

## OPEN (DIV2-BL-15, 2026-11-24): the `MemoryMin` readback must accept a host-setup raise

**Source.** `mdt-cockpit/host-setup/docs/DESIGN-DEDICATED-DEV-MEMORY.md` section 10 ("Cross-tool interplay"), review r1 finding 12c; the note calls this the DI2 backlog item.

**Finding.** DIV2-BL-08 applies control-plane `MemoryMin` only on hosts without host-setup. DI2's exact-equality `MemoryMin` readback in `_verify_control_plane_memory_min()` fails after a host-setup raise.

**Do.** Accept `>=` when a `95-mdt-memory-min.conf` is in `DropInPaths`. New floor rows go to DI2's table first; check them in `tools/hotset.py`.

## SUPERSEDED (DIV2-BL-16, 2026-11-24): the `run-gate.toml` `[lanes.r2]` budget (30m) is unsized

**Source.** WP-10 P2, contract item 7, and the IC-M1a rollback merge note: the first remote `r2` (`debian-install-v2-20261124_121348-icm1a-btrfs-root`, head `2ea1912ca`, host r1002) exceeded its budget while in mutation.

**Finding.** `[lanes.r2]` declares `budget = "30m"` (`run-gate.toml:81`) with no campaign measurement behind the number. It is a native assay mutation lane over the whole `debian_install_v2` subtree, so it executes mutants one by one; 30 minutes cuts the campaign, which then reports nothing usable and must be resumed in chunks.

**Do.** Run one full `r2` campaign on a test host, record its wall time and mutant count, and set `[lanes.r2] budget` from that measurement. Do not raise it to an arbitrary larger value in the same change: the point is a measured bound, not a guess. `run-gate.toml` is not changed by WP-10 P2.

**Original close when.** `[lanes.r2]`'s budget is a measured value, a complete r2 campaign finishes inside it on a test host (`MUTATION_EXIT=0`), and the campaign's wall time and mutant count are recorded next to the number.

**Superseded (2026-11-24).** Not run as this item's own campaign: the controller's separate v2 `r2` fix-forward package owns the measurement, the budget change and this item's closure.

## OPEN (DIV2-BL-17, 2026-11-24): the `iocost` step reads an `io-benchmark.json` it does not bind to this run

**Source.** WP-10 P2 r1 review, out-of-contract finding 1 (filed, not fixed on the gated head `cdb47c934`).

**Finding.** `_read_io_benchmark_record()` and its `_configure_iocost()`/`_health_gate_iocost()` consumers read `io-benchmark.json` without binding it to this install's `io_benchmark` step or to `record['profile'] == config.io_benchmark_profile`, so a failed runner beside an older complete file still configures io.cost. The docs say the file is safe because it names its rung (`README.md:870-871`, `docs/CONSUMERS.md:231-232`; `docs/DESIGN-GUIDE.md:350-355` says a partial model is never carried over), but the installer never compares that name to the configured rung.

**Do.** Bind the record to the run that produced it (step result plus `profile`) and record the named refusal when the file does not match.

**Close when.** A failed runner with an older complete file next to it leaves io.cost unconfigured and records the named refusal, with a focused test that goes red if the binding is removed.

## OPEN (DIV2-BL-18, 2026-11-24): README and `IO-BENCHMARK-DESIGN.md` still say the benchmark does not write io.cost

**Source.** WP-10 P2 r1 review, out-of-contract finding 2 (filed, not fixed on the gated head `cdb47c934`).

**Finding.** `README.md:880` and `IO-BENCHMARK-DESIGN.md:72-73` say the benchmark "is not used to write an io.cost model", while `README.md:646-658` (the `io.cost` section) and the `iocost` step in `_configure_iocost()` do write it from the same result. Two sections of one README state opposite outcomes.

**Do.** State one outcome in both places: the step is advisory, and when the result is complete and `iocost_enabled` is true the install writes the boot unit that applies it.

**Close when.** README and `IO-BENCHMARK-DESIGN.md` agree on the outcome and name the same conditions.

## OPEN (DIV2-BL-19, 2026-11-24): the `fio` package step sits outside the iobench outer timeout

**Source.** WP-10 P2 r1 review, out-of-contract finding 3 (filed, not fixed on the gated head `cdb47c934`).

**Finding.** The `_packages(["fio"], "io_benchmark")` call in `_run_io_benchmark()` runs before the runner and outside the iobench outer timeout, so the quoted "quick about 11 min" (`README.md:853`) is a floor, not a ceiling, whenever `fio` has to be installed.

**Do.** Give the package step its own named bound and state the measured total (rung plus package install) in README and the step detail.

**Close when.** The package step carries a named bound and the documented wall time includes it.

## OPEN (DIV2-BL-20, 2026-11-24): the `iobench-install-runner` allow-list does not anchor the state-dir root

**Source.** WP-10 P2 r2 review nit N1 (filed, not fixed on the gated head `cdb47c934`).

**Finding.** The allow-list in `debian_install_v2/actions.py:204-212` requires `Path(argv[10]).name == argv[2]` and `argv[12] == str(Path(argv[10]).parent.parent / "io-benchmark.json")`. That pins the output filename and the rung directory name, but any absolute directory works as the root: it does not tie either path to `config.state_dir`, so a caller bug can still redirect the runner, which runs as root, to an `io-benchmark.json` outside the install's state dir. `HostActions` carries no config, which is why it is unanchored today.

**Do.** Either pass the resolved `config.state_dir` to the allow-list and compare against it, or move that check into the installer-side caller where the config is known. Do not widen the current check as an alternative.

**Close when.** A state-dir root other than `config.state_dir` is refused with a named error, and the legitimate installer argv (both rung-parametrized cases) is still accepted.

## OPEN (DIV2-BL-21, 2026-11-26): the install-time Geekbench record as the CPU normalization source (recorded major's reference machine = 1.0)

**Source.** Operator, 2026-11-25: every host's Geekbench (single and multi thread) runs at OS install time and the result is persisted as the CPU normalization source for assay and fleetd.

**Exists already (read on origin/main, no live host checked).** The default-on stage-two step `run_cpu_benchmark` runs `tools/cpu_benchmark.py` once and writes `/var/lib/mdt/host-facts/cpu-benchmark.json` (mode 0644, schema `mdt-host-cpu-benchmark/1`, with `single_core` and `multi_core`; the claim link stays in a separate 0600 file). `mdt host-setup cpu-benchmark` writes the same record on hosts not installed by v2. fleetd reads it through `paths.geekbench_record` in `/etc/fleetd/facts.toml` and reports it in `host-facts/1`; cgprofile reads it (`cgprofile/src/cgprofile/machine.py`).

**Proposal.** Keep that path and schema; add no second file. fleetd host facts stay the report channel (`geekbench_major`, `geekbench_version`, `baseline_score`, `single_core`, `multi_core`, `basis`). Consumers derive `cpu_factor = single_core / baseline_score`; the record does not store the factor.

**Operator rules (2026-11-26).** Every score is recorded together with its Geekbench major version (the host record has `tool_major`; every place that copies or reports a score keeps the major beside it). A host without a record keeps its raw CPU values plus the processor model; no factor is invented for it.

**Gaps.** The record can be missing: the `vanilla` profile turns the step off, a failed step is advisory (`warned`), and aarch64 has no verified pin. A record without scores (tool exit 4) needs `--resolve`; `multi_core` may be null. The GB7 stdout shape is unverified. An existing record is not re-measured by an install (readers reject a CPU model or vCPU mismatch).

**Unit (operator decision 2026-11-26).** The recorded Geekbench major's own reference machine is 1.0 (`baseline_score`; GB7: 2500 single-core). 1500 is retired. Consumers derive `cpu_factor = single_core / baseline_score` and never compare across majors. assay SPEC TIM-030 (which still names 1500) and cgprofile CP-59 must follow this and the no-record rule above.

**Close when.** The factor and the major rule are written in one consumer-facing spec, assay and fleetd use it, and every estate host has a record or a named reason for none.

## OPEN (DIV2-BL-22, 2026-11-26): R2 host-load dependence and cross-checkout resume -- lane converted, host proof owed

**Source.** Survivors round 2 R2 campaigns and the pi final review (2026-11-25/26).

**Finding.** `budget_per_candidate` is `auto`, derived from the baseline measured at start. A quiet baseline (46.5 s, bound 139.6 s) followed by a loaded host ended eight slow `layout_policy.py` candidates as `budget_exceeded` with reason `LANE_TIMEOUT` although the lane bound was far off; under a loaded baseline (97.8 s, bound 293 s) the same head had none. Resume rejected earlier records in a new checkout: the 14-record rejection of 2026-11-24 is explained by the absolute `{worktree}` `PYTHONPATH` that `c2d7d6729`..`2ea1912ca` put in `env_passthrough` (assay B577's filed cause); the 186-record rejection of 2026-11-25 happened at a head where that value was ALREADY checkout-relative, and its cause (from code and recorded fingerprints, not reproduced) is the per-run `assay-liveness-*` directory that liveness, on by default in the old lane, prepends to the passed-through `PYTHONPATH` (`liveness.py:600-603`, `mutation.py:1601-1609`). A `kind = "command"` lane cannot shard either way.

**Do.** Convert the lane to a native R2 assay lane (shards, resume across checkouts) and take the verdict off host load: assay's CPU-time bound when it lands, else an explicit `budget_per_candidate` from the measured slow candidates (it is part of the judge identity, so it rebinds records). Check whether one per-candidate timeout should stop the remaining candidates. Record the four equivalent survivors (`_completion_skip_summary()`, `_configure_btrfs_subvolumes()`, `layout_policy.DataVolume`; proofs in CHANGES.md, not waivers). In the `_ensure_btrfs_subvolume()` survivor test, also assert that no create-path `btrfs subvolume create` is planned.

**Done (2026-11-26, this worktree).** `run-gate.toml [lanes.r2]` is `kind = "assay"` / `assay_lane = "r2"` (tester-unified, cgprofile observer, `jobs = 2`, `budget = "450m"`, `resources` 2g/8192 pids/`io_sync = "durable"`, no `shared`), so `--shard`, `--merge-shards`, `--carry-over`, `--merge-state` and `--only-candidates` are legal on it. `assay.toml [lanes.r2]` keeps its judge policy and now DECLARES a checkout-relative env (`PYTHONPATH = ".:../../libraries/cowtree/src"`) with `PATH` as the only passthrough: PYTHONPATH is out of `env_passthrough` entirely, so no passthrough value can carry a checkout path into `judge_sha256`, which is stronger than the relative value `c17b2f5f9` had already put there before this change (`f57ae80e2`). `judge.mutation.budget_per_candidate = "10m"` replaces `auto` (twice the 293 s bound under which all 194 candidates completed). The `_ensure_btrfs_subvolume()` test asserts no create-path argv is planned. `docs/R2-RUNBOOK.md` carries the procedure. Verified locally: `assay.cli lanes` accepts the lane, and `assay.cli plan r2 --request-base fdf60ffdc` plans 194 (shards 0/3 58, 1/3 72, 2/3 64); `run-gate r2 --shard 0/3 --dry-run` builds the native argv with `--shard`, `--merge-state` and `--jobs 2`; `run-gate r2 --merge-shards 3 --dry-run` REFUSES with the three missing store paths, which is the strict-merge proof.

**Still owed (not provable here: no host access, no mutation run).** The 3-shard campaign plus `--merge-shards 3` on two hosts, and a second run that resumes (`resumed_total > 0` in the progress stream). Each shard takes 2 of a host's 4 admission slots, so the campaign needs two hosts. Also unverified live: the image's `cli_extended-0.8.0` wheel import and Assay's editable install from the judged worktree (both fail loudly as an early lane ERROR, never a false pass). Both causes are removed (`liveness = false`, `PYTHONPATH` declared), so resume across checkouts is stable BY CONSTRUCTION, but no run has yet observed `resumed_total > 0` on this lane.

**Close when.** A 3-shard run with `--merge-shards` passes on two hosts, a second run resumes finished records, and the verdict does not change with host load.

## OPEN (DIV2-BL-23, 2026-11-27): the span cleanup overwrites the original disk transaction manifest

**Source.** WP-10 P3 review r1 finding L-5; controller ruling 8.

**Finding.** The second table write replaces the manifest's reference to the
original checksummed table backup with the temporary span table.

**Do.** Preserve the original manifest reference and both table-write backups.

**Acceptance idea.** After both writes, the manifest and checksum identify the
original table; span and final plans remain available.

**Close when.** A test verifies that reference after both writes.

## OPEN (DIV2-BL-24, 2026-11-27): canary source copy can fail during a concurrent project change

**Source.** `r3` gate `rgw-r3-20261127T002023-v1001`; this package did not edit
`tools/canary-run.sh`.

**Finding.** Concurrent project changes can make the copy fail with
`tar: .: file changed as we read it`.

**Do.** Make the copy tolerate or avoid concurrent project changes.

**Acceptance idea.** An overlapping copy completes or retries from a stable
snapshot without omitting changes.

**Close when.** The concurrent-change regression passes in `r3`.

## OPEN (DIV2-BL-25, 2026-11-27): swap-span review leftovers

**Source.** WP-10 P3 review r2, findings L-3 to L-5 and its out-of-contract items.

**Findings.**
- No test asserts the `Resolved capacity table` refusal in `plan_preview.py`.
- The resize-policy test in `test_disk_policy.py` no longer pins the swap
  position at the disk end.
- The GPT partition cap in `config.py` assumes the root number is at most two
  above the data start (fail-closed at the boundary only).
- After a `partx` failure, a resume without reboot runs on a stale kernel table,
  so the benchmark can end `warned`.
- The extent probe sees signatures at the span's start and end only.
- `_validate_btrfs_raw_plan` kept an unused `run_io_benchmark` parameter
  (closed by the btrfs layout package: that function is deleted, so there is
  no parameter to keep).

**Do.** Fix or document each item.

**Close when.** Each item has a test or a documented limit.


## OPEN (DIV2-BL-26, 2026-11-27): swap-span extent recovery was never run on a host

**Source.** WP-10 P3 swap span (main merge `5a4d33698`). This is a known issue.

**Finding.** The refusal message and the README give a manual recovery:
`losetup` over the named disk extent only, `wipefs` to list signatures,
`wipefs -a` on the loop device, `losetup -d`, then resume. Nobody has run this
sequence on a host. Treat it as unverified.

**Do.** Run it on a leased disposable host against an extent that carries a
leftover signature, then resume.

**Acceptance idea.** The signature is gone, the partition table is unchanged and
the resumed install passes the extent probe.

**Close when.** Host evidence records the run, or the message and the README are
corrected to what a host run showed.
