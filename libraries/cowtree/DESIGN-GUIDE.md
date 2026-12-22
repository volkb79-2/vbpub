# cowtree design guide

## One adapter for three storage paths

Consumers use `open_run()` and inspect `Run.caps.cheap_clone`. The default
`COWTREE_MODE=auto` selects a configured CoW root; an unset `MDT_COW_ROOT`
selects the existing plain-copy behavior. `COWTREE_MODE=off` explicitly
selects the plain path, and other mode values raise `RootInvalid`. A set but
unusable root raises `RootInvalid` before cowtree allocates a run. The library owns
backend detection, run directories, manifests, leases, safe tree operations,
space admission, and cleanup. Consumers keep their domain-specific rules.

The backend vocabulary is `btrfs`, `reflink`, and `copy`. Btrfs uses raw Linux
ioctls for subvolume create, snapshot, read-only seal, and delete. Snapshots
from sealed templates are made writable for their candidate. The reflink
backend uses `FICLONE` for regular files and does not provide tree snapshots.
ZFS uses the reflink backend when OpenZFS block cloning is available; there is
no native ZFS dataset backend. On a plain run the `copy` backend preserves
files, symlinks, modes, and timestamps.

Sealing on copy and reflink backends clears write bits, so a later byte or
FICLONE walk would otherwise produce an unusable candidate. `clone_tree()`
restores owner write permission throughout a source tree explicitly sealed
through cowtree; an unsealed tree with read-only modes remains unchanged. A btrfs subvolume snapshot
instead clears the snapshot's read-only flag and retains the original file
modes. This keeps the clone-and-discard workflow writable across backends.

Clone operations inside a CoW run fail loudly when the required clone cannot
be made. `cp --reflink=auto` was rejected for those operations: its silent byte
copy fallback can turn a cheap-clone estimate into a full-copy workload after
admission. An input ingested from another filesystem is different: it is the
single initial write, so ingest may copy bytes when reflink returns `EXDEV`.
On ext4 without FICLONE support, leaving `MDT_COW_ROOT` unset selects the plain
copy backend; configuring that ext4 path as the CoW area is an error.

## Input-derived space admission

The consumer derives `SpaceEstimate(ingest_bytes, per_clone_bytes,
max_live_clones)` from its actual input. For btrfs and reflink, cowtree checks
`ingest_bytes + max_live_clones * per_clone_bytes`. For the copy backend it
checks `(1 + max_live_clones) * max(ingest_bytes, per_clone_bytes)`. Btrfs
admission also includes this process's bytes deleted in the preceding 60
seconds because block reclamation can lag. The pending-delete ledger is
process-local and keyed by the Btrfs filesystem ID returned by
`BTRFS_IOC_FS_INFO`. `statfs.f_fsid` is not sufficient for Btrfs because the
kernel mixes the subvolume root ID into that value. Ordinary filesystems use
the directory's `st_dev`. This groups Btrfs subvolumes that share a filesystem
and free-space pool, even though their `st_dev` values differ. Deletions
recorded by any run or GC scan on that filesystem contribute to every Btrfs
admission there. This bound can conservatively reserve bytes across distinct
roots on the same filesystem.
`Run.reserve(extra)` checks the current reservation plus an additional estimate
before the consumer grows concurrency. `SpaceRefused` reports the needed and
available bytes and the estimate values. Cowtree does not invent a fixed
capacity floor or move a run to another filesystem. Admission checks available
bytes at the actual run-allocation directory, `.cowtree/runs`.

## Ownership and identity

The validated area is owned by the non-root caller and is never created by
cowtree. Cowtree reserves `.cowtree/` for `VERSION`, run manifests, leases, and
the shared-tree lock; shared data lives under `shared/`. Each run has an
exclusive unique directory containing `owner.json`, `owner.lock`, and `trees/`.
The atomic owner manifest is written before `trees/` is created. `owner.lock` is
held with `flock(LOCK_EX | LOCK_NB)` for the run's lifetime. `gc` removes only a
valid `cowtree-run/1` manifest with a `flock` holder after obtaining that lock
and proving its owner process is dead. It compares boot ID, uid, hostname, PID
namespace inode, and PID start time; when the current namespace cannot compare
the owner, GC retains the run. A hostname mismatch is always unknown, even
when boot IDs differ, because a shared scan directory may contain a live run
from another host. On btrfs, GC removes each top-level tree through
the btrfs backend so subvolumes are destroyed with the required ioctl before
removing the run directory. GC reads no more than 64 KiB from `owner.json`;
larger manifests are retained as malformed without reading the full file.
Cowtree rejects labels that would make its own owner manifest exceed
64 KiB, so it cannot create a run that its GC reader refuses to parse.
External holders and malformed or missing manifests are reported and retained.
`open_run()` reports the presence of dead
flock-owned runs once per process; it never reaps them automatically.

An active `Run` keeps `(st_dev, st_ino)` pairs for its run directory,
`trees/`, and every run-owned top-level tree or file in memory. Tree operations
and close recheck those pairs and refuse when a path is already replaced at the
check. The pairs are not written to the manifest, so no inode identity survives
the run object. Cowtree assumes processes sharing the caller's effective UID
cooperate with the private `0700` run directories and use the `Run` API; it is
not a security boundary against a same-UID process that deliberately races
path mutation. Linux path-based unlink and recursive-delete operations cannot
atomically condition deletion on an inode identity. Cleanup moves a checked
entry with `renameat2(RENAME_NOREPLACE)` and rechecks the moved identity, which
protects against ordinary path replacement and prevents restoration from
overwriting a recreated name, but does not revoke access from another process
with the same UID. Deployments that need that isolation need a separate UID or
worker boundary. A nested `clone_file` destination adopts its top-level tree
into this cleanup set; a top-level file is tracked directly.
An exclusive-create collision is a separate refusal from a partial operation;
cleanup leaves the path that won the race intact. Backends capture each
created path's `(st_dev, st_ino)` before returning it; `Run` compares that
receipt before adopting the path. Partial tree cleanup removes only entries
whose identities the backend recorded. If an unowned entry appears inside a
partial tree, cowtree preserves that entry and its containing directory; a
later `close()` can report that it could not remove the run's `trees/`
directory. This favors preserving the competing data over silently deleting
it.

Tree sources for cloning must resolve inside the current run or the area's
`shared/` directory. Ingest is the explicit boundary for a source outside the
area, and refuses a source directory that contains its destination. Run-local
names use `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. Tree metadata
preservation does not imply inode identity: snapshots can keep inode numbers
with a different device, while reflink clones use new inodes. Compare
`(st_dev, st_ino)` pairs only. Sealed templates must never be executed; fixed
mtimes can otherwise expose stale bytecode. Consumers must unlink and rewrite
Git replacement files so the index sees fresh stat data, plant absolute links
inside each clone after verification, persist no cowtree inode identities,
and stage rename-sensitive files inside the destination tree.

## API clarification from the plan

The plan's `open_run(..., holder="external")` signature had no input for the
manifest's `external_ref`. Cowtree adds `external_ref=` and requires it for an
external holder instead of inventing an identifier. External runs still hold
their flock while open; `gc` never removes them, even after that flock is
released. The external owner remains responsible for their lifecycle.

## CLI exit statuses

Argparse reserves status `2` for syntax and usage errors. Cowtree maps each
`CowError.code` to a separate nonzero status so a configured but invalid root
cannot be mistaken for malformed command syntax: `cow` → `1`, `root-invalid`
→ `3`, `space` → `4`, `path` → `5`, `backend` → `6`, `lease` → `7`,
`busy` → `8`, `key-missing` → `9`, `tree-invalid` → `10`, `unrepairable` → `11`,
`level-unavailable` → `12` and `inspection` → `14`.
The generic `cow` status `1` is also the fallback for an unknown subclass code.

Default `gc` scans only the configured area's run directory. Plain-mode runs
are created under the selected temporary directory and require an explicit
`gc --scan DIR`; the CLI logs that instruction instead of implying it scanned
those runs.

## One config for the shared paths

Where ISOs, base images and VM state live used to be hardcoded in each script (`downloads/...`,
`<project>/artifacts/vm-lab`), so moving one folder onto the CoW filesystem meant editing every consumer.
One tracked `cowtree.toml` in the repo root (named after its owner, cowtree, which owns the schema and the resolver; the
repository owns the entries as data, one table per declaring consumer such as the vm-lab project, which owns ISOs, base
images and VM state; the host owns `MDT_COW_ROOT` and the mode, never this file; the file was renamed from `vm-lab.toml`) now names each shared path and says which of them also have a CoW
location; every consumer asks the resolver. The checkout stays on its ordinary filesystem (a repository on a
copy-on-write or compressed filesystem was rejected), and only selected folders are subvolumes, mirrored at
`$MDT_COW_ROOT/<repo-name>/<path>`: one set per user (each has their own `MDT_COW_ROOT`) and per repo (the
`<repo-name>` level). `<repo-name>` is a required top-level `repo` key of the file, not the checkout's directory
name: a worktree carries the same tracked file, so it resolves to the same CoW folders as the main checkout (it is
one repository, and the shared ISOs, base images and VM state must not fork per worktree), while its plain fallback
stays inside the worktree. `MDT_COW_ROOT` is the one environment input; the earlier rule that no environment variable
relocates a declared path is superseded for this reason.

The fallback is silent only for "there is no CoW area": an unset or empty `MDT_COW_ROOT`, `COWTREE_MODE=off`, an entry
without `cow`, or a CoW folder that has not been provisioned yet (a confirmed absence: `ENOENT`/`ENOTDIR`). All of these
are normal states (a plain host, a new repo) and the plain path is a correct answer. An **inspection failure is not one of
them**: an OS error that does not prove absence (`EACCES` for another uid, `ESTALE`, `EIO` ...) on the root or on the
target raises `InspectionFailed` (status 14) naming `MDT_COW_ROOT` or the exact target and preserving the `errno` and the
OS error (`__cause__`). Folding "could not look" into "nothing there" is the same class of defect as claiming CoW without
a subvolume: both hand the caller a confident answer that is not true, and the consumer then writes its VM disks or shared
inputs into a checkout folder instead of the configured shared one, possibly filling that filesystem. A caller tells the
states apart without guessing: the plain states return a `Resolved` with `mode="plain"`, and a permission, I/O or any
other inability to inspect raises. A configured but broken area is
loud (BTRFS-COW.md sections 5 and 8: verify the filesystem type and refuse otherwise): a set `MDT_COW_ROOT` that is
relative, not an existing directory, or on a filesystem other than btrfs raises `RootInvalid` naming what was found
(and `provision` lets the `detect()` refusals through, and refuses a non-btrfs area the same way), because a silent fallback would send a VM disk
to the checkout's filesystem while the operator believes it is on btrfs. `provision` refuses an existing plain
directory at the CoW location rather than migrating it, since moving data is a separate, reviewable step. `resolve`
also refuses that directory: a CoW answer is a claim that the target is a btrfs subvolume, and directory existence
alone cannot support that claim. It uses the existing read-only `lstat().st_ino == 256` check, so this distinction
adds no probe or write.
The module stays free of VM and Docker knowledge: names live only in the repository's file. A resolve performs no
write at all, which is why it does not use `detect()` (that writes `.cowtree/` and probes with a throwaway
subvolume and snapshot): it checks the environment, `stat` and the mountinfo filesystem type, so it is cheap
enough for a hot loop and works for a uid other than the area's owner: such a uid can usually `stat` the area root but
cannot enter it, so the `stat` of the folder below the root fails with EACCES and that is an `InspectionFailed` (it
could not use that folder either, so refusing is the honest answer), exactly as a `PermissionError` on the root itself
is; `resolve` also refuses a symlinked root, as `detect()` does). Only `provision` writes, and it does use `detect()`. Because the answer for a name flips from
`plain` to `cow` once its folder is provisioned, anything a consumer wrote to the plain location earlier is no
longer found: moving existing files is an explicit step of the consumer migration, never implied. Two rules about
the `repo` key: it must be unique among the repositories of one user (two repositories with the same key would
silently share their CoW folders), and `shared` is refused because cowtree keeps that directory in every area root.
Compression is `none` or `zstd` only: a level in the per-subvolume property is not guaranteed across btrfs versions
and cannot be read back uniformly (BTRFS-COW.md section 4 measured `zstd:3` accepted on btrfs-progs 7.1; older versions
are untested), so the config takes only the two portable values; a level is a mount-option matter. An unset property is treated as `none`: that is exact on a filesystem
mounted without `compress=`, but on one mounted with `compress=zstd` a folder declared `none` and never given an explicit
property would still compress; set the property explicitly there. COW-BL-01 (gitignored paths snapshotted into worktrees)
is a different table with a different consumer and is not folded into this one.

### Repo path survey

The normal `survey` report keeps its backend and run-inventory shape. Operators who need a whole-repository check use
`cowtree survey --repo-paths`, which reads every declared CoW target without calling `detect()` or writing state.
The report distinguishes `cow` (inode 256 subvolume), `missing` (confirmed absent and provisionable), `plain` (the hazard),
and `unreadable`; both text and JSON end with the `plain_hazards` count. `missing` and `unreadable` keep the distinction
`resolve` makes: a confirmed absence is a state (`missing` here, the plain answer there), while a failed lookup is named
(`unreadable` with its OS `error` here, `InspectionFailed` there), and the report adds `root_error` when the root itself
could not be inspected, because a report that let a denied root read as "no CoW area" would be the same silent degrade
in report form. This mode requires an active CoW root.
Entries using `{project}` require an explicit `--project DIR`, because reporting a guessed project path would hide
which per-project VM directory was inspected.

## Manifest fsync is not a correctness dependency

`_write_manifest` fsyncs the file and directory, but under the relaxed-fsync
default (preload no-op) a host crash may leave `owner.json` missing, empty or
truncated. Cowtree never depends on the fsync: `gc._manifest` returns `None` for
any unreadable or invalid manifest, so such a run is never trusted, never
collected automatically, and reported as `manifestless-or-invalid`. See SPEC
"Persistence declarations" (P1-P4) for the per-write table.

## Known limitation: owner manifest ahead of memory after a failed reserve write

`run.py` `_write_manifest` replaces `owner.json` and then fsyncs the directory.
If the directory fsync (or any step after `os.replace`) raises `BackendFailed`, the
manifest on disk already carries the new `reserved_bytes` while the in-memory
reservation is unchanged. A retry recomputes from memory and rewrites the
manifest, so the window is self-healing, but a crash in between leaves the
ledger ahead of reality until the next successful write. Fix: do the in-memory
update before the final directory fsync, or re-read the manifest on error.

## Shared keyed trees (AD2-3)

Lock order is fixed: the global GC lock, then one key lock; leases are taken
under a shared key lock and GC removes under an exclusive one. The cross-tool
guard is the host contract's: a lease is `LOCK_SH` on `<key>/.lease`, GC takes
`LOCK_EX|LOCK_NB` on it and holds it until the key is gone, and a lessee
re-validates after its `flock` (same inode at `<key>/.lease`, `COMPLETE`
still resolving), so a foreign GC that never sees `.locks/<key>` is still
safe. `.last-used` and `.lease` live in the key directory (as the contract
says); only `tree/` is sealed, never the key directory, so they stay usable.
All created directories and files get explicit modes (`0770`/`0660`, setgid
kept) because the umask would otherwise strip the group bits of the shared
design. Lock files under `.locks` are zero-byte and retained (unlinking a lock
file races with waiters); a tmpfs root clears them on reboot. Read-only
commands (`survey`, `verify`) create nothing. The mountinfo holder check reads
every process's table (a bind in another mount namespace is invisible to our
own), but the lease stays the primary guard: it is the only thing that protects
a mount taken after the scan. GC conservatism: anything it cannot judge (a
lease that is not a regular file, a key still named in mountinfo, an
unreadable process entry, a busy key lock, a root that is no longer a tmpfs)
is kept, so a false negative costs disk and a false positive is impossible
without a live holder disappearing. Interop is tested against the shipped
host GC (`tests/test_cache.py`, which loads `mdt_tree_cache.py` when present)
and against a reference GC written from the contract text.
Overlay hazards (`redirect_dir=on` needs a root mount; the upper's mode and
owner become the merged root's; an upper is bound to one lower) are encoded in
`cowtree.overlay` rather than left to callers.
