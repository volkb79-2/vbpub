# Changelog

All notable changes to cowtree are recorded here. Cowtree is an embedded
internal library, not a separately published release target.

## [Unreleased]

### Changed
- Treat an existing plain directory at a declared CoW location as an error in `resolve`, give `provision` an empty-versus-populated repair instruction, and add `cowtree survey --repo-paths` for a read-only inventory of CoW target states.
- Rename the repo config `vm-lab.toml` to `cowtree.toml` (`CONFIG_NAME`): the file declares CoW folder mappings, which
  is cowtree's mechanism; entries stay data owned by the declaring consumers, and the host owns `MDT_COW_ROOT` and
  `COWTREE_MODE` (SPEC "Ownership"). Migration hint: a repository that holds only `vm-lab.toml` is refused by
  `find_repo_root` and `load_repo_paths` with a `UsageError` that says the file was renamed and gives the `git mv`;
  the old file is never read (no fallback). Entry names and the `repo` key are unchanged.

### Fixed
- `RepoPaths.resolve` no longer answers `plain` when it could not inspect a configured CoW location: only a *confirmed*
  absence (`MDT_COW_ROOT` unset/off, an entry without `cow`, or `ENOENT`/`ENOTDIR` on the target) is the plain path, and a
  permission, stale-handle, I/O or other OS error on the root or target raises the new `InspectionFailed`
  (code `inspection`, status 14) naming the root or the exact target and preserving `errno` and `__cause__`. `cowtree survey
  --repo-paths` keeps its `missing`/`plain`/`unreadable` vocabulary but names the cause: an `unreadable` row carries the OS
  `error` and a failed root adds `root_error`, so the report and the resolver now tell "cannot look" the same way. The
  README status table, SPEC RP3/RP7 and CONSUMERS carry the new status and the absence-versus-failure rule.
- COW-BL-04: declare per-write persistence expectations under relaxed fsync
  (SPEC P1-P4) and test that a truncated `owner.json` is untrusted and retained.
- F3: a cache key whose `COMPLETE` marker exists but cannot be read is kept by
  `cowtree cache gc` and its result names `COMPLETE` and the OS error, instead of
  being deleted as an incomplete build; `ensure`, `lease`, `verify` and
  `require_complete` raise `backend` (exit 6) for that state rather than
  `key-missing`. Only a genuinely absent or malformed marker means "not published".
- F4: `cowtree cache gc` keeps a published key whose `.lease` pathname is gone, because
  a lessee can still hold its flock on the now-unlinked inode; a missing pathname is not
  proof of zero holders. `HOST-CONTRACT.md` item 4 states the rule the host GC must
  follow; the shipped `mdt-cockpit/host-setup/mdt_tree_cache.py` still maps that case to
  unleased and is tracked as mdt-cockpit MDT-121.
- F8: a standard `survey` returns an empty `runs` list only when the runs directory is
  genuinely absent; an inspection failure (permission, I/O, or a present non-directory)
  raises `backend` (exit 6) naming the path and the OS error instead of reporting an area
  with no runs.

### Added
- Add `cowtree.repo_paths` and the repo-root `cowtree.toml` config (first named `vm-lab.toml`, renamed under Changed): one tracked file names a repository's shared
  paths (top-level `repo` key naming the CoW folder, shared by every worktree; plain location, optional CoW location
  below `$MDT_COW_ROOT/<repo>/`, compression), a resolver
  (`load_repo_paths`, `find_repo_root`, `RepoPaths.resolve` and `.provision`) returns the CoW folder only when the
  area is a valid btrfs one and the folder exists, else the plain path. CLI `cowtree path NAME [--project DIR]
  [--repo-root DIR] [--provision] [--json]`, the `libraries/cowtree/repo-path` shell wrapper, new typed errors
  `RepoPathsInvalid` (status 5) and `UsageError` (status 2). SPEC "Repo paths" RP1-RP6. `resolve` performs no write
  (no `detect()`); compression is `none` or `zstd`; `repo = "shared"` is refused.
- Add the shared keyed-tree mechanism (AD2-3): `cowtree.cache` (`Cache.ensure`
  atomic publish with a verification manifest and an optional `identity=` guard
  (`key-collision`, exit 13), flock leases on `<key>/.lease` in the layout of
  `HOST-CONTRACT.md` item 3 (a host GC honours them; interop tested against the
  shipped `mdt_tree_cache.py`), `release`, holder-checked `gc` that honours
  leases and every process's mountinfo (binds and overlay `lowerdir=`),
  mandatory `require_tmpfs=` (explicit opt-out; CLI `--allow-non-tmpfs`),
  explicit umask-independent `0770`/`0660` modes, read-only `survey`/`verify`,
  plain-path configuration), `cowtree.provision` (standalone `Settings`,
  capability `Probes`, `decide` picking and reporting degradation levels A
  overlay, B tmpfs copy, C reflink, D copy, and a `Provisioner` giving every
  level the same publish/lease/worker/release/cleanup interface), the
  `cowtree.adapters` module as the only place that names `MDT_*` host policy, and
  `cowtree.overlay` (dockerd local overlay volume and `--mount` builders,
  per-worker upper/work creation, reuse guard, cleanup with a helper-container
  fallback, `reset_worker`, `repair_entry`, `upper_full`). CLI:
  `cowtree probe` and `cowtree cache survey|gc|verify --root`; new exit statuses 8-12.
- Add the stdlib-only run API, btrfs/reflink/copy backends, input-derived
  admission, owner manifests, flock leases, conservative garbage collection,
  CLI, fake ioctl tests, and opt-in live suite.
- Add full-suite tester-unified R0/R1 qualification with 100% line and branch
  coverage, without fail-fast truncation.
- Require explicit external owner references and verify boot/PID identity before
  GC removes a lease-free run; remove btrfs subvolume trees through the backend
  and make snapshots of sealed templates writable for candidates. Active runs
  retain path identities in memory and refuse replaced run, `trees/`, and
  run-owned tree paths. Nested `clone_file` destinations adopt their top-level
  tree for cleanup.
- Make sealed copy/reflink tree clones owner-writable, refuse recursive ingest,
  preserve colliding destinations, key delayed-delete accounting to the
  admission area, and retain cross-host runs whose boot IDs differ. Reject
  non-ASCII compression levels before creating a subvolume. Capture backend
  creation identities before `Run` adopts outputs and clean partial trees by
  recorded child identity, preserving unowned children. Isolate cleanup paths
  with non-replacing `renameat2` and verify the moved identity before deletion.
- Classify non-regular owner locks as invalid before opening them, and report
  failed or short writes while initializing the private metadata version as a
  typed invalid-root error. Expand fake-ops coverage for backend cleanup,
  identity races, shared-tree leases, and metadata initialization failures.
- Preserve typed btrfs deletion inspection failures and use the module cleanup
  helper when btrfs ingest or walk-clone population fails. Close the lock fd if
  dead-run inventory cannot inspect its file type.

<!-- cmru: release history -->
