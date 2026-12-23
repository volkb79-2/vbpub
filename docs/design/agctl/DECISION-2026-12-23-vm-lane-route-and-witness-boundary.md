# DECISION — there is NO VM "lease" to grant; the route to a real guest is a REGISTERED LANE, and the lane's coverage of DIV2-BL-29 is UNVERIFIED

**Date:** 2026-12-23 · **Owner:** vbpub-agctl · **Trigger:** a peer escalation from `vbpub-rollback`
(DIV2-BL-29 / T6) that asked me, as "owner of `scripts/controller/**` and of VM leases", to GRANT an
r1002 VM lease. Every claim below is a measurement made in this checkout on 2026-12-23, with the
command that produced it. Nothing here is inferred from a schema or from another session's report.

## Status

**Binding on how this estate answers a "VM lease" request.** It does not create a lease mechanism; it
records that none exists, names the route that does, and fixes the boundary a successor must keep.

## 1. There is no lease object, so "grant" is not a power anyone holds

Three independent facts, each measured:

- `remote-gate.sh:4-7` — its own header: *"Run ONE registered run-gate lane on a remote gate worker
  through the host table."* It has no lease verb.
- `vm_lab/*.py` (the guest tooling) contains **no** lease function; a grep for a lease verb returns
  nothing.
- Admission is **not** a grant. It is a kernel `flock` on a bare file, taken by the CALLER itself
  (`<host>.slot<N>` / `<host>.admit`, `remote-gate.sh:184-195`).

**Consequence for a controller asked to grant one:** the honest answer is *"there is nothing to grant"*,
**not** *"I am not allowed to grant it"*. Those are different answers with different consequences.
Recording the second sends a peer to wait on a person who is not needed. While answering this request I
came within one step of recording exactly that comfortable-but-wrong answer.

## 2. The route to a REAL GUEST is `[lanes.r1-vm-real-commit]`

`scripts/debian-install-v2/run-gate.toml:168`:

| field | value |
|---|---|
| `kind` | `command` |
| `environment` | `bare-host` |
| description | *"Real loop/swap commit tests inside an isolated QEMU/TCG guest"* |
| `argv` | `bash {worktree}/scripts/debian-install-v2/testing/vm/run-vm-tests.sh` |
| `budget` | `30m` (and `stall_timeout = "30m"`, silent by construction — RG-320/RG-326) |

It is explicitly **NOT** part of `[lanes.gate]` (`run-gate.toml:6-10`), so running it does not gate
another session's merge. Any session may start it by taking a slot:

```
remote-gate.sh r1002 scripts/debian-install-v2 r1-vm-real-commit <sha>
```

**A peer's premise that "a lane is not enough because the witness needs a real guest boot" is therefore
half wrong: THIS lane boots a real guest.** The premise is right only for the narrower question in §3.

## 3. THE BOUNDARY — the lane's ABILITY to host DIV2-BL-29's negative half is UNVERIFIED

BL-29's witness needs a **negative** run: a caller writes `stage2_done` alone (rc=0) and the resulting
root / `@cow` subvolume / `/srv/cow` fstab state is recorded. **Reading `testing/vm/run-vm-tests.sh`
settles what the lane actually covers today, and it does not cover that.**

`run-vm-tests.sh` runs a **FIXED list** of test modules in two invocations (no discovery, no argument
that adds a module):

1. `test_inuse_partition_editor.py`
2. `test_inuse_partition_editor_r1.py`
3. `test_root_growth_crash.py`
4. `test_data_area_vm.py`
5. `test_lt_mem.py` (second invocation, `-m os_integration`)
6. `test_io_benchmark.py` (second invocation, `-m os_integration`)

Measured reference counts for `stage2_done|@cow|/srv/cow` in those six files: **0, 0, 0, 0, 0, 1**, and
the single hit is a `/srv/cow` **mount descriptor** in `test_io_benchmark.py:1369`, not a stage-two
consumer assertion.

**So the record must not say "the witness is available because the lane exists."** To host BL-29's
negative half, SOMEONE must either extend `run-vm-tests.sh`'s fixed list with a stage-two module or
register an additional lane — **a decision in DIV2's own scope, not agctl's, and not made here.**

## 4. Two criteria a successor will re-run (stated explicitly, as requested)

- **The stage-two condition is NEGATED.** `templates.py:1245-1246` carries
  `ConditionPathExists=!{state_dir}/{installer_complete_sentinel}`. A **SKIP** therefore means the
  sentinel **EXISTS**. Any witness asserting the systemd skip reason must assert it in the **negated**
  form; asserting it positively grades nothing.
- **The build-contains-the-sentinel check is `grep -c` on the BUILT harness, not on the repo.**
  `grep -c installer_complete_sentinel /source/debian_install_v2/templates.py` inside the harness
  container. Measured on r1002's image (`debian-install-vm:0715a6723676`): **1** occurrence, with
  `STAGE2_INSTALLER_COMPLETE_SENTINEL = "stage2_installer_complete"` at `:1226`. That is closer to guest
  evidence than a repo-side assertion, and still one step short of the installed unit — criterion (b)
  and (c) remain the real witness.

## 5. The image must be REBUILT from the branch — and the reason is not the one first given

A peer stated the r1002 harness image *"PREDATES `templates.py:1226`'s sentinel (added 2026-12-22)"*.
**False, and the date matters:** the sentinel is `8a261d0d6`, **2026-12-14 16:50Z**, and it IS in the
image (measured, §4). The image was built **2026-12-15T08:40:38Z**.

The conclusion survives on a different measurement — marker counts inside the image vs `main`:

| symbol | image | `main` |
|---|---|---|
| `stage1_complete_marker` | **0** | **1** |
| `stage2_done` | **1** | **2** |
| `installer_complete_sentinel` | 1 | 1 |
| `CUSTOMSCRIPT_COMPLETE_MARKER_PATH` | **0** | **1** |

That is `6c6ec9878` (BL-31, *"advertise stage-one completion"*, 2026-12-22) absent from the image, whose
own commit message keeps stage-two resume and cleanup semantics **on `stage2_done`** and documents the
producer/consumer contract — **precisely the contract BL-29's negative half tests.**

**Therefore: rebuild from the branch, because the image predates the `stage2_done` producer/consumer
work — NOT because it lacks the sentinel.** A witness on the 2026-12-15 image grades a tree that is not
`main`, and the 2026-12-15 boot proof stays non-citable for the same reason.

## 6. Occupancy is a MOVING fact — never quote one you did not take this minute

`remote-gate.sh status --occupancy r1002` measured **1 of 8 held** (vbpub-91's cmru lane,
`rgw-20261222T232013-p2224891-r2-r1002`, `pid-state=present`) at one point in this investigation, and
**0 of 8 held** with memory pressure `avg10/avg60/avg300` all `0.00` twenty minutes later.

A figure older than the minute it was taken is a claim, not a measurement. **This is AGC-56's fault
repeated at the level of prose**: and note that AGC-56's own recorded trap — *"grep on `/proc/locks` will
tell you it is free when it is not"* — is still live in agctl's own reader, filed this window as
**AGC-85**. The only sound read for a slot is `flock -n "$slotfile"` (what `remote-gate.sh:42,124` does),
never `ls`, never mtime, never `/proc/locks`.

## What this decision does NOT do

It grants nothing, starts nothing, and does not extend any lane. It records a measured boundary so the
next request is answered from fact rather than from an imagined power, and it keeps the distinction a
successor most needs: **a route existing is not coverage**, and **an answer that only needs no
permission is not the same as an answer that is true.**
