# Consuming cowtree

`cowtree` is embedded from `libraries/cowtree/src/cowtree` into a consumer
wheel. Do not install a separately published or index-resolved package. During
development, put the source directory on `PYTHONPATH`.

The consumer owns its input facts and supplies them as a `SpaceEstimate`:

```python
from pathlib import Path

from cowtree import SpaceEstimate, open_run

input_tree = Path("/srv/templates/base")
ingest_bytes = sum(
    path.lstat().st_size
    for path in input_tree.rglob("*")
    if not path.is_symlink() and path.is_file()
)
estimate = SpaceEstimate(
    ingest_bytes=ingest_bytes,
    per_clone_bytes=ingest_bytes,  # conservative when divergence history is unavailable
    max_live_clones=1,
)

with open_run(
    "example-tool",
    estimate=estimate,
    labels={"purpose": "fixture"},
) as run:
    template = run.ingest_tree(input_tree, "template")
    run.seal(template)
    candidate = run.clone_tree(template, "candidate-001")
    if run.caps.cheap_clone:
        run.reserve(SpaceEstimate(0, ingest_bytes, 1))
    print(f"Prepared {candidate} with the {run.caps.backend} backend")
```

The estimate must come from the consumer's input or measured write history; do
not substitute a fixed size or percentage. `SpaceRefused` carries
`needed_bytes`, `available_bytes`, and the estimate. Catching it to switch to a
plain directory would bypass the admission decision.
After sealing a copy or reflink template with `Run.seal()`, `clone_tree()`
restores owner write permission recursively, so the candidate can be changed
and discarded. Unsealed source modes remain unchanged; btrfs
snapshots become writable by clearing the snapshot's read-only flag.

## Resolve the shared paths of a repository

Never hardcode `downloads/` or `vm-lab/`. The repository declares its shared paths in a tracked `cowtree.toml`
in its root (this is the shape; the repository's own file is authoritative; ask the resolver by entry name and do not
parse the file yourself):

```toml
schema = 1
repo = "vbpub"               # the repository's folder below $MDT_COW_ROOT, shared by every worktree

[paths.iso]
repo = "downloads/iso"       # plain location, relative to the repo root
cow = "downloads/iso"        # below $MDT_COW_ROOT/<repo>/ ; omit = never CoW
compression = "none"         # none | zstd (the two portable values; a level is not guaranteed across btrfs versions)

[paths.vm-lab]
repo = "{project}/vm-lab"    # per project: the caller passes the project directory
cow = "{project}/vm-lab"
compression = "zstd"
```

From a shell script (no install; `--project` is relative to the repo root):

```console
ISO_DIR=$(libraries/cowtree/repo-path iso --repo-root "$REPO_ROOT") || exit 1
VM_LAB=$(libraries/cowtree/repo-path vm-lab --project scripts/my-tool --provision --repo-root "$REPO_ROOT") || exit 1
```

Check the status and show stderr; never treat empty stdout as a folder. Status `14` (`inspection`) means the
configured CoW root or the target **could not be inspected** (permissions, a stale mount, an I/O error): that is
different from "no CoW area" (which prints the plain folder and exits 0), and it must stop the caller rather
than fall back, or the data lands in the checkout instead of the configured shared folder. A folder that cannot
be read can generally not be written either.

After setting an active `MDT_COW_ROOT`, inspect every declared CoW location in one command:

```console
python -m cowtree survey --repo-paths --repo-root "$REPO_ROOT" --project scripts/debian-rollback --json
```

The JSON has sorted `entries` with `name`, `path` and `status`, plus `plain_hazards`. A deployment check should
parse that count and fail when it is non-zero; each `plain` row means the configured target exists but is not a
btrfs subvolume. The command also reports `missing` (confirmed absent, provisionable) and `unreadable` targets;
an `unreadable` row carries `error` with the OS error, and a report whose CoW root could not be inspected carries a
top-level `root_error`, so "cannot look" is never rendered as "nothing there". The existing
`cowtree survey --json` report is unchanged.

From Python, with `cowtree` installed or `libraries/cowtree/src` on `sys.path`:

```python
from cowtree.repo_paths import find_repo_root, load_repo_paths
from cowtree.errors import InspectionFailed

resolved = load_repo_paths(find_repo_root(__file__)).resolve("vm-lab", project="scripts/my-tool")
resolved.path   # a pathlib.Path; resolved.mode is "cow" or "plain"
```

`mode="plain"` is only ever a *confirmed* answer: no CoW area configured (variable unset, mode `off`, entry
without `cow`) or a target that is confirmed absent. Wrap the call when you want to report the difference:
`except InspectionFailed as exc:` gives `exc.path` (the root or the exact target), `exc.errno` and `exc.__cause__`
(the OS error). Do not catch it and use the plain folder as a fallback: an inspection failure means "I could not
look", and the plain folder is what the caller was trying to avoid.

A resolve performs no write and is cheap, but each call is a process start: in a hot loop resolve once and cache the
path. Without `--repo-root` the CLI searches upward from the current directory. A refusal exits with the typed status
(unknown name or missing project: 2; invalid file: 5; broken `MDT_COW_ROOT`: 3; an inspection failure: 14).

## Area selection and commands

With `MDT_COW_ROOT` unset, cowtree logs one INFO line and returns a `Run` using
the `copy` backend under the selected plain directory (by default
`tempfile.gettempdir()`). Set `COWTREE_MODE=off` to force this path even when
the root variable is set. The only accepted mode values are `auto` and `off`;
other values raise `RootInvalid`. A set but invalid root raises `RootInvalid`;
callers must surface the infrastructure error rather than inventing another
root.

While a run is open, cowtree checks that its run directory, `trees/`, and
run-owned top-level trees or files still refer to their original
`(st_dev, st_ino)` pairs. If a path is already replaced when the check runs,
the operation refuses. Use the owning `Run` methods instead of mutating its
managed paths from a second process. Cowtree does not isolate against a hostile
process with the same effective UID; see the [design guide](DESIGN-GUIDE.md#ownership-and-identity).
If an exclusive create loses a destination-name race, cowtree raises
`PathRefused` and leaves the path created by the other writer untouched.
Partial tree cleanup removes only backend-created entries; an unowned child is
preserved, and `close()` can report that the run directory still contains it.

`clone_file` can write into an existing nested directory under `trees/`; its
top-level directory then belongs to the run and is removed at close. A
top-level file destination is tracked and removed the same way.

```console
python -m cowtree detect --json
python -m cowtree survey --json
python -m cowtree gc --json
python -m cowtree gc --scan /tmp/cowtree-runs --json
python -m cowtree make-shared template-cache --compression zstd:3
```

Default `gc` scans only the configured CoW area. Plain-mode runs need the
explicit scan directory shown above; `gc` logs this reminder when no CoW area
is configured. Cowtree rejects labels that would produce an `owner.json` larger
than 64 KiB; GC retains oversized manifests from other sources as invalid.
Btrfs pending-delete accounting is local to the process and shared by all
roots on the same filesystem for 60 seconds, including roots in different
subvolumes.

`gc` deletes a flock-owned run only after it acquires the lease and verifies
the recorded owner process is dead. It keeps runs whose owner identity cannot
be compared from the current host, boot, or PID namespace, along with external
or invalid runs. A boot-ID difference on another hostname is not proof of
death. For btrfs runs it destroys top-level subvolumes through the
btrfs backend before removing the run directory.

The backend values are `btrfs`, `reflink`, and `copy`; CLI detection reports
`off` when no area is enabled. `make-shared` accepts `zstd`, `zstd:N` (levels
1 through 15), `lzo`, or `none`; non-btrfs backends ignore per-tree compression
with an INFO message. On ZFS, configure a root with block cloning available;
cowtree selects `reflink` there and has no native ZFS backend. Shared trees are
retained by `gc`.

Scripts can handle the CLI's stable exit statuses while preserving the
original failure status:

```sh
if python -m cowtree detect --json; then
  :
else
  status=$?
  case "$status" in
    1) echo "cowtree reported a generic failure" >&2 ;;
    2) echo "check the cowtree command syntax" >&2 ;;
    3) echo "repair the configured MDT_COW_ROOT" >&2 ;;
    4) echo "reduce the space estimate or free space" >&2 ;;
    5) echo "check the requested path or destination" >&2 ;;
    6) echo "check the filesystem backend operation" >&2 ;;
    7) echo "resolve the run lease conflict" >&2 ;;
    *) echo "unknown cowtree status: $status" >&2 ;;
  esac
  exit "$status"
fi
```

The full status-to-error-code table is in the [README](README.md#cli-exit-statuses).

An external owner can make its reference explicit:

```python
base_image = Path("/srv/vm/base.qcow2")
base_allocated_bytes = base_image.stat().st_blocks * 512
run = open_run(
    "vmctl",
    estimate=SpaceEstimate(base_allocated_bytes, base_allocated_bytes, 1),
    holder="external",
    external_ref="vm-run:example-42",
)
```

External references are opaque owner labels, not proof of a live VM. Cowtree
never reaps an external holder; the VM owner must close and delete its run
after checking its own running and stopped users.

## Qualify the library source

The registered `cowtree` lane runs in `tester-unified` and enforces 100% line
and branch coverage over the library. It includes fake btrfs ioctl operations
and the opt-in live suite, which skips unless `COWTREE_LIVE_ROOT` points at a
CoW-capable area. `COWTREE_LIVE_ROOT` is reserved for a scratch-VM live run;
the root must also be visible inside the tester container. Run the lane from
this directory:

```console
run-gate cowtree
```
