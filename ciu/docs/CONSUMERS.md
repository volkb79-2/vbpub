# CIU — Consumers guide: structured worktree control (HOW)

Worked examples for adopting CIU's machine-readable worktree surface. Read
this after [README.md](../README.md) (what) and [DESIGN-GUIDE.md](DESIGN-GUIDE.md)
(why); the normative contract is [SPEC.md](SPEC.md) (§S16.4, §S16.5).

Everything below is copy-paste-able. All examples assume a CIU-managed
worktree family: run `ciu worktree create` first (see below).

## 1. Declare the config a consumer needs (valid TOML)

A consumer project declares the ordinary global configuration that this
surface reads:

```toml
[ciu.worktree]
max_concurrent_instances = 3
up = ["core", "db", "test"]

[deploy]
project_name = "myapp"
environment_tag = "dev"
network_name = "$DOCKER_NETWORK_INTERNAL"
landscape_id = "prod-eu"

[deploy.profiles.core]
stacks = ["infra/vault", "infra/consul-server", "infra/redis-core"]

[deploy.profiles.db]
stacks = ["infra/db-core", "infra/db-init"]

[deploy.profiles.test]
stacks = ["infra/seeded-targets", "infra/pwmcp", "tools/test-runner"]
```

This dstdns-shaped example keeps the database profile's `core` prerequisite
inside the same deployment selection and includes the profile that starts
`tools/test-runner`. CIU starts all three profiles in one `ciu up` process;
see [why the startup is one combined deploy](DESIGN-GUIDE.md#why-worktree-startup-is-one-declared-combined-deploy).

`landscape_id` is opt-in [S3.11](SPEC.md#s3--configuration-model): a
DNS-label-safe slug (`^[a-z][a-z0-9-]{0,62}$`) that a consumer renders its
Consul KV root (`dstdns/<landscape_id>/…`) and mesh ACL tags from.

## 2. Create a managed workspace

```console
$ ciu worktree create pkg-under-test --base "$(git rev-parse HEAD)" --json
{"schema_version": 1, "operation": "create", "status": "ready", "instance": {...}}
```

Creation discovers every committed `ciu.global.defaults.toml.j2` from the
allocated checkout's exact commit and prepares each root. A `ready` response
means every discovered root has readable generated facts and the shared
workspace record contains the matching root-entry list. CIU does not report
`ready` while nested-root preparation is in progress. The optional ignored
`ciu.global.instance.toml.j2` overlay is not a discovery marker. Every
lifecycle verb (`create`, `ensure`, `adopt`) with `--json` emits the same
envelope. `status` is one of `allocating`, `ready`,
`recovery-required`; a `recovery-required` instance carries a closed
`recovery_status` of `checkout-incomplete`, `env-generation-failed`,
`runtime-collision`, or `runtime-verification-failed`. A proven duplicate
identity or foreign network is a collision; an unreadable Git-family registry
or failed Docker ownership probe is indeterminate and uses
`runtime-verification-failed`. Resume a partial allocation with `ensure` after
the registry or probe is available.

CIU must prove the checkout's exact commit before it can select the committed
root set. If Git cannot provide that commit, creation leaves the allocated
checkout `recovery-required` instead of reporting `ready`; after the Git
problem is corrected, retry with `ciu worktree ensure NAME`.

When you pass initial overlay options, CIU validates and renders the local
overlay before allocating the checkout, then saves the exact payload
in the schema-v5 worktree record before writing the file. In a monorepo, run
the command from the CIU root whose overlay you want, or pass that root with
`--root-folder`; CIU refuses overlay options when it cannot identify a
committed target root. For example:

```console
$ ciu worktree create pkg-under-test --base main \
    --profile core,db
```

Use that same selected root for follow-on worktree commands such as `inspect`,
`up`, `lease`, `exec`, `list`, and `rm`. Git operations still use the whole
worktree family, while CIU record lookup uses the selected root's recorded
offset. This matters in a monorepo with several CIU roots.

CIU resolves the requested `--base REF` to one full commit before creating the
workspace. It uses that same commit for committed-root validation, workspace
creation, and the first checkout reset. If `main` advances after this snapshot,
the allocation stays on the validated commit; an explicit `ensure --base main`
then refuses until `main` again names the recorded allocation commit.

Use names declared by this project's profiles. An adopted checkout can receive
the same initial selection with `ciu worktree adopt NAME PATH --profile P1,P2`.
`ensure NAME --profile P1,P2` creates an absent worktree with that selection.
When a record already exists, omit overlay options: the saved intent is used
for interrupted recovery and a ready overlay remains operator-owned. CIU
refuses explicit overlay options for an existing record instead of silently
ignoring them.

Shared-infrastructure selections use the same saved overlay:

```console
$ ciu worktree create pkg-under-test --base main \
    --shared-infra primary \
    --shared-infra-services api,worker \
    --shared-infra-ref-projects idp-dev-idp,vault-dev-vault
```

If that allocation is interrupted, `ensure` restores the recorded overlay if
it is missing. It refuses a symlink, non-file, or different existing content
without replacing it. Once creation reaches `ready`, the overlay is ordinary
operator-owned configuration; later edits are preserved. A new CIU-written
overlay has mode `0644`: it contains non-secret configuration and may need to
be read by a test or application container running under a different uid. For
an adopted checkout, omitting overlay options preserves any existing overlay.
Passing options that would create an overlay where one already exists refuses
before CIU records ownership.

The one-time recovery marker is cleared when the first allocation becomes
`ready`. If a later root repair is itself interrupted, the next `ensure` still
repairs generated facts but does not replay the original overlay, so operator
edits and deletions remain in place. Ready records from schemas 1 through 4
remain readable; an incomplete schema-v3 record is refused because it predates the overlay
recovery marker and cannot prove whether it represents initial allocation or an
interrupted repair.
New schema-v5 and later allocations record whether the worktree was created or adopted;
the origin of a migrated older ready record remains unknown. Allocation origin
or failure status alone never proves network ownership: CIU needs a saved Docker
object id, a matching `io.ciu.instance-id` owner label, or an explicit claim for
a known unlabelled legacy network.

CIU labels each network it creates with its instance id and records the
verified Docker network object id in schema v5. Schema v6 adds `base_branch_ref` (the local branch the frozen `base_ref` SHA was taken from, or null; always null for `adopt`); v5 records keep a SHA `base_ref` without it and consumers that need the moving branch must be given an explicit base for them. `ensure` checks a present
network against that saved id or the CIU owner label, including on its ready
fast path. A same-name replacement with no matching owner proof changes the
record to `recovery-required`; a network outage does not erase the last saved
object id. For a known legacy network with no CIU owner label, explicitly
claim the exact object once with `--adopt-existing-network` on `adopt` or
`ensure`, while the record has no saved network object id:

```console
$ ciu worktree ensure pkg-under-test --adopt-existing-network
```

A conflicting owner label always refuses.
After an object id is saved, this flag cannot replace it with a different
unlabelled network. `worktree up` checks a present network immediately before
launching the managed `ciu up` child. Direct native and shipped `ciu up` verify
the managed record and network before accepting or creating the network, then
verify again after creation before attaching the devcontainer. Full
`ciu env generate` also verifies ownership before creating or attaching a
network. The shared Compose runner performs a final verification immediately
before it starts Compose; if the managed network disappeared or no longer has
ownership proof, Compose is not launched. This is a point-in-time check:
Compose resolves the network by name afterward, so an external Docker actor can
still replace that name in the short interval before Compose's lookup.

A Docker permission or execution failure is an unknown result and refuses; it
is not treated as proof that the network is absent. A same-name replacement
without a matching object id or owner label is reported as
`runtime-verification-failed`; a foreign owner label or duplicate readable
identity is a proven `runtime-collision`. An unreadable sibling record under a
CIU root at the selected root offset also blocks runtime identity admission,
including during direct startup. Sibling root membership comes from its
committed `HEAD` tree, so deleting the marker only in the working tree cannot
hide the sibling. Listing remains best effort and malformed rootless siblings
do not block admission. A genuinely absent Docker executable or network
remains a supported local-only state.

If direct startup says the CIU instance record is missing but its shared
workspace record proves that the checkout is managed, restore it before
starting:

```console
$ ciu worktree ensure pkg-under-test --json
$ ciu up
```

`ensure` validates the shared snapshot against the checkout path, branch, base
commit, and selected-root offset. A ready snapshot does not include initial
overlay payload, so restoring a lost ready record cannot overwrite later
operator edits or recreate a deleted overlay. A primary checkout without a
managed shared workspace record is still allowed to start normally.

When a worktree command needs a selected CIU root, `--root-folder` may name
that exact CIU root or the Git-family root. If it names the family root, the
current directory selects the nearest nested CIU root even when the family
root also has a marker. An arbitrary existing descendant is an error; CIU
will not walk up to a different root or silently use one from the caller's
current directory.

If root preparation fails, keep the checkout and retry through CIU:

```console
$ ciu worktree ensure pkg-under-test --json
```

`ensure` regenerates missing root facts and metadata before returning `ready`.
It also checks older ready records against their discovered roots, repairing
ones that were interrupted before the ready-ordering fix when their allocation
commit is still provable. Repair keeps the recorded identity and can proceed
while that instance's network remains present; it does not ask you to tear down
the stack first. Resume uses the saved fork point or full-SHA target;
for older records with only a symbolic base, it uses the neutral workspace's
`base_commit` only while checkout HEAD still equals it. If a no-fork-point
checkout moved or the allocation target cannot be proven, `ensure` marks the
record `recovery-required` and refuses. If a fork point was saved before the
interruption, `ensure` repairs against that exact commit and preserves later
commits. If the first `reset --hard` may have run but CIU could not save its
exact resulting commit, `ensure` refuses to repeat that reset; inspect and
recover the checkout manually so staged deletions or other operator work are
not erased. It never resets an existing checkout during resume. For an
existing record, an explicit `--base REF` must resolve to its saved allocation
commit, and an explicit `--worktree-dir DIR` must resolve to its recorded
checkout path. Omit those options to resume from the saved allocation.

A Git family with no committed `ciu.global.defaults.toml.j2` is also valid.
CIU records the Git worktree as ready with null runtime identity, because no
CIU root or runtime exists there. Removal skips `ciu clean` for that exact
rootless case and removes the Git checkout through the shared lifecycle
adapter. A null identity is accepted only while the checkout's own root marker
is absent; a CIU-root record with missing identity still refuses. An unreadable
unrelated sibling is warned about and counted, but does not block this
worktree's create, list, lease, branch survey, reap survey, or removal. An
unreadable record at the requested name or checkout path still refuses.

For a root-specific operation, enter that root (or pass `--dir`) and use the
ordinary stack verb. The canonical explicit selector is:

```console
$ ciu up --dir services/api --root-folder services/api
```

To stop just one stack, preserve its volumes, and leave other profile stacks
running, select its rendered Compose project:

```console
$ ROOT="$(git rev-parse --show-toplevel)"
$ ciu down --dir tools/admin-debug --profile admin --root-folder "$ROOT"
```

`--dir` accepts every flag `ciu down --help` lists, so a non-interactive caller
may pass `--yes` (a no-op: `down` never prompts), `--phases N,M` (a stack outside
those phases is refused) and `--i-understand-this-is-protected` (required, as on
the project-wide form, when the instance declares `[deploy] protected = true`).

`--profile` is required when the stack is optional. CIU uses the exact Compose
project label from that selected stack and refuses a failed Docker query rather
than treating it as an empty stack. When the deploy tags are shared with other
checkouts (`environment_tag` not per-instance), every `ciu down` form stops
only the containers whose ownership labels name this checkout (CIU-193); in a
worktree the other checkouts' containers stay up and are listed:

```console
$ ciu down --dir tools/admin-debug --profile admin --root-folder "$ROOT"
[INFO] Leaving 2 container(s) running that this checkout does not own:
[INFO]   NOT stopping naf-dev-admin-debug: unlabelled (cannot be attributed to this worktree instance)
[INFO]   NOT stopping naf-dev-mailpit: owned by another instance (wt0003)
[INFO]   Unlabelled containers carry no CIU ownership labels (started before S16.9, from a checkout without a CIU worktree record, or a shipped stack), so a worktree cannot prove they are its own; if one is, stop it by name with `docker stop <name>`.
[SUCCESS] stopped 1 container(s) for tools/admin-debug
``` See [why shutdown is scoped this way](DESIGN-GUIDE.md#stop-one-stack-without-stopping-its-neighbors).

To start a worktree's committed test environment as part of creation, put its
host profiles in `[ciu.worktree].up` (each profile can contribute one or more
stacks) and run:

```console
$ ciu worktree create pkg-under-test --base main --up
$ ciu worktree up pkg-under-test
$ ciu worktree up pkg-under-test --all
```

`--up` and `worktree up` run all declared profiles in one `ciu up` process, so
cross-profile dependency checks see the full selection. [The design guide
explains why splitting profiles into separate deploys is incorrect](DESIGN-GUIDE.md#why-worktree-startup-is-one-declared-combined-deploy).
`--all` explicitly
selects the default deploy set. Without `create --up`, creation remains
prepare-only. If startup fails, CIU keeps the created worktree and tells you
to retry with `ciu worktree up pkg-under-test`.

Do not source another checkout's `ciu.env` to select a root. `REPO_ROOT` is
export-only; CIU derives the nearest marker and refuses when no marker exists.

The generated identity record is exact and versioned:

```toml
[ciu.instance.generated]
schema_version = 2
repo_name = "example"
instance_id = "abc123"
network = "example-abc123-network"
physical_repo_root = "/host/example"
repo_root = "/workspaces/example"
public_fqdn = "example.invalid"

[ciu.instance.machine]
schema_version = 2
env_type = "native"
docker_gid = "999"
host_mdt_tmp = ""
user_name = "vscode"
user_uid = "1000"
user_gid = "1000"
docker_uid = "1000"
container_uid = "1000"
container_gid = "999"
python_executable = "/usr/bin/python3"
pip_executable = "/usr/bin/pip3"
```

`ciu.env` is still available for shell exports (`eval "$(ciu env print)"`),
but CIU internals read only the generated facts file at the selected root.

## 3. Inspect one instance with fresh Git facts

```console
$ ciu worktree inspect pkg-under-test --json
{"schema_version": 1, "operation": "inspect", "status": "ready",
 "instance": {...}, "git": {"registered": true, "path": "...",
 "branch": "myapp-...", "detached": false, "primary": false,
 "head": "abc12345", "dirty": false}}
```

`git.*` is freshly read from Git, never inferred from the record. A record
whose checkout is gone, a branch mismatch, a duplicate logical identity, or
an unreadable `git status` is a refusal on stderr with exit 2 — never a
guessed value. `dirty` is true when `git status --porcelain` is non-empty.

## 4. List every managed instance

```console
$ ciu worktree list --json
{"schema_version": 1, "operation": "list", "status": "ready",
 "instances": [{"operation": "inspect", "status": "ready", "instance": {...},
 "git": {...}}]}
```

The prose `ciu worktree list` still shows every git worktree; `--json` shows
only managed instances, each with fresh Git facts.

## 5. Remove and read the removal document

```console
$ ciu worktree rm pkg-under-test --json
{"schema_version": 2, "operation": "remove", "status": "removed",
 "removed_path": "...", "branch": {"name": "...", "tip": "...",
 "outcome": "kept-unmerged", "reason": "..."},
 "discarded_state": [], "removed_by_clean": [], "discarded_changes": [],
 "phase_report": {"schema_version": 2,
 "phases": {"target_resolution": "complete", "resource_cleanup": "complete",
 "lease_release": "complete", "lifecycle_preflight": "complete",
 "checkout_deletion": "complete", "privileged_retry": "skipped",
 "git_registration": "complete",
 "branch_removal": "kept-unmerged", "ciu_record_removal": "complete",
 "shared_record_removal": "complete"}}, "instance": {...}}
```

`rm` runs `ciu clean` then removes the Git checkout (that order is normative,
[SPEC §S16](SPEC.md#s16--worktree-instances-ciu-worktree)). If the target's CIU
root marker is missing, CIU reads the exact shared workspace record and uses
its recorded root offset and identity to run `clean` from the primary checkout.
It resolves the target's physical CIU root and passes that as
`--expected-checkout`; when the old checkout's generated facts contain a
physical root, CIU cross-checks the logical root, instance ID, and detected
physical path before using it. The identity-clean path requires every matching
resource's `ciu.repo-root` label to match that physical path and refuses if the
ID is the primary root's current identity. It refuses if the record, committed
root, primary identity, or resource owner label cannot be verified. CIU-151
remains open until this physical-path behavior is verified live on a stack;
the stubbed owner-label test is not live evidence. `--force` can proceed after
a failed identity clean and strand resources.
A markerless managed CIU record with no runtime identity is record-only and
skips `clean`.

When the checkout is a DEREGISTERED LEFTOVER — Git no longer registers it, so
the directory stays on disk with a dangling `.git` pointer — the same
identity-clean seam decides whether CIU may delete it (CIU-183). With both
consents (`--discard-protected-state BRANCH --discard-changes BRANCH`) CIU
runs `ciu clean` by the instance id recorded in the exact shared workspace
record against that instance's physical checkout, then releases the record's
lease, then deletes the path. It refuses, and leaves the checkout on disk,
when the record does not prove a managed instance, when it carries no instance
id, when the primary/exact identity cannot be resolved, when the clean exits
non-zero, or when the clean could not run at all. `--force` does not override
any of those refusals. Predict it first:

```console
$ ciu worktree rm pkg-under-test --dry-run --discard-protected-state pkg-under-test --discard-changes pkg-under-test
dry run: would adopt and finish leftover /work/repo/.worktrees/pkg-under-test
branch: pkg-under-test (kept-leftover)
would clean by identity first: ciu clean --root-folder /work/repo --identity abc123 --expected-checkout /work/repo/.worktrees/pkg-under-test
nothing was changed
```

The same dry run on an unnameable leftover prints
`would stop before removal: the shared record for 'pkg-under-test' does not
prove a managed CIU instance owns this leftover; ...` and the JSON document
carries the same prediction under `resource_cleanup`.

A committed `ciu.global.defaults.toml.j2` marks a CIU root; a native stack is
marked by its `ciu.defaults.toml.j2`. A global-only root may also contain an
install override, but it owns no stack to clean. For example:

```console
$ cd /srv/pwmcp/standalone
$ ciu clean
[INFO] global-only root: nothing to clean
```

`ciu clean --vanilla` in that root still removes its workspace identity
network and the generated reset files.

For a worktree with multiple committed CIU roots, removal runs a read-only
`ciu clean --dry-run` plan for every sibling root and the selected root before
the first cleanup. Without `--force`, a nonzero plan refuses removal before
any root is cleaned; `ciu worktree rm --dry-run` reports the same cleanup
blockers. `--force` keeps its existing behavior for accepting failed cleanup
results. See the
[reasoning](DESIGN-GUIDE.md#global-only-roots-and-stack-cleanup).

Branch deletion is conservative. A branch is deleted by default only when its
recorded tip is proven contained in its recorded base branch (or the default
mainline when no base branch was recorded). An unmerged or unproven branch is
kept and its tip is reported. `--keep-branch` keeps even a merged branch;
`--delete-branch` explicitly requests deletion, including an unmerged branch.
The tip is compared again during deletion, so a branch that moved during
checkout removal is preserved and reported as a failed branch phase.

Tracked and non-ignored untracked changes also block removal. To authorize
their loss, pass `--discard-changes BRANCH` with the exact checkout branch.
Only one branch name is accepted, `all` is refused, and `-y` does not imply
consent. For example:

```console
ciu worktree rm pkg-under-test --yes --discard-changes pkg-under-test
```

CIU rechecks these paths after cleanup and refuses if a new tracked or
non-ignored untracked path appeared. Paths removed by cleanup do not block the
retry. If cleanup removed the original paths but a later removal phase failed,
repeat the same command with the same exact branch name; CIU accepts the flag
as no-op consent when that branch is now clean. A wrong branch name and a
detached checkout still refuse. Failure JSON keeps the full current set in
`uncommitted_changes`; the diagnostic shows at most 20 paths and the total
count.

The survey includes ignored entries. Protected `.assay/` resumable state and
any `vol-*` path component, including below nested CIU roots, block removal
unless the exact branch is named with `--discard-protected-state BRANCH`;
exactly one branch is accepted and `all` is refused. `-y` alone never
authorizes that loss. Git may list only the parent of a wholly ignored
directory, so CIU scans below that parent for `.assay` and `vol-*` names. A
found descendant makes the displayed parent group protected; if the bounded
scan caps or errors before it can rule out protected content, CIU treats that
group as protected too. Each ignored entry reports `protected_reason`: `name`
means its own name is protected, `descendant` means a protected name was found
below it, `walk-capped` means the scan limit was reached, and `unreadable`
means sizing or enumeration failed. One 100,000-entry walk budget applies to
the whole checkout; entries left unvisited when it runs out are protected.
This also blocks `branches -y`. Logs, artifacts,
evidence and other fully inspected ignored paths remain unclassified: CIU
lists them in the discard report and removes them. Before cleaning and
immediately before deletion, CIU inventories ignored state and reports the
latest list. When cleanup clears the lease, CIU verifies its own record
contents and allows only that record's expected byte-count change. A group
that cannot be sized stays in the inventory with `capped: true` and a
`size_error`; its exact discard flag is required. For a confirmed Git
`EACCES`/`EPERM` failure after successful cleanup, `--root-escalation BRANCH`
authorizes CIU's S6.5 helper to remove only the reported permission-blocking
descendants for that exact branch. Without the flag, the failure document
includes a retry command. If Git already dropped its registration, the shared
workspace record preserves the successful-cleanup and Git identity evidence so
the same command can resume. CIU rechecks the checkout inode, `.git` link,
shared record, and captured Git administration identity before each helper
call; it refuses symlinks and paths outside the real checkout. Before dispatch,
CIU re-derives the host checkout path from mount information and requires it to
match the shared record's `physical_worktree_path`. The helper compares the
device/inode identities of the mounted parent and failed target with the
identities captured from the logical checkout, then refuses any mount below
`/t`. Its bind uses `bind-recursive=disabled`; Docker CLI and Engine 25.0.0
or newer are required, and an unknown or older version refuses before the
helper starts. For a deferred retry, CIU walks the whole leftover checkout
with a 100,000-entry limit and refuses new `.assay` or `vol-*` components
unless they are nested below an ignored parent checkpointed as
`class: protected` with `protected_reason: descendant`. This reason means the
inventory found protected content below a Git-collapsed ignored parent. A
name-only, size-capped, unreadable, or non-protected entry does not authorize
additional nested protected names. CIU still refuses entries newer than the
saved checkpoint, unreadable paths, or a capped walk.
After helper work, it repeats the bounded comparison immediately before the
local recursive deletion. A helper failure reports remaining paths; the JSON
keeps the full list and the diagnostic shows at most 20 paths plus the total.
`--force` does not authorize this retry. When the exact failed target is
protected ignored state, also pass the separate
`--discard-protected-state BRANCH` consent.

For example, after checking `privileged_retry.targets` and confirming that the
checkout's reported branch is `feature/api-retry`, rerun the named checkout
with that exact branch value:

```console
ciu worktree rm pkg-under-test --yes --root-escalation feature/api-retry
```

If the failure document printed a retry command, use that command so the
logical checkout name and exact branch stay tied to the saved checkpoint.

On success, `discarded_state` is the second ignored-state inventory: entries
still present when the Git checkout is deleted. `removed_by_clean` lists
grouped entries present before cleanup and absent after `ciu clean`. The second
inventory refuses only if an entry appeared, changed class, gained a new
`size_error`, or grew in file count or bytes (including becoming newly capped).
Disappearing entries and entries that shrink are allowed because `ciu clean`
removes ignored files by design. After a partial failure, retry with the same
exact `--discard-protected-state BRANCH` or `--discard-changes BRANCH` used on
the first attempt. If cleanup already removed the protected state or changed
paths, the matching branch name is accepted as no-op consent. A different
branch name still refuses.

The JSON report lists discarded ignored entries and their measured file count
and byte size, plus the exact uncommitted paths authorized with
`--discard-changes`. On a refusal, the complete current path list is in
`uncommitted_changes`; the diagnostic includes at most the first 20 paths and
the total count. `discarded_changes` is populated only after checkout deletion
succeeds. Its `phase_report` has `schema_version: 2` and a fixed `phases`
map for target resolution, resource cleanup, lease release, lifecycle
preflight, checkout deletion, privileged retry, Git registration verification,
branch removal, CIU record removal, and shared record removal. The normal
`privileged_retry` phase is `skipped`; other values include `offered`,
`refused-no-blocked-target`, `refused-inventory-capped`, `awaiting-consent`,
`running`, `failed`, and `complete`. A failed retry includes `remaining` paths
when the checkout or captured Git admin directory is still present. Successful
phase values state what ran; skipped and failed values preserve partial
progress on error. Top-level worktree lifecycle JSON
uses `schema_version: 2`.
If failure stops before a planned deletion, branch outcome is `not-deleted`;
if Git attempts and refuses it, the outcome is `failed` and the reported tip
is the pre-cleanup tip.
`--json` prints that failure document to stdout and the diagnostic to stderr,
then exits 2. See the [design rationale](DESIGN-GUIDE.md#why-worktree-removal-preserves-refs-and-reports-ignored-state-ciu-151153154).

## 5b. Clean up forgotten branches — grounded, never age-based (S16.8)

After weeks of parallel worktree waves the repo accumulates merged branches
and their checkouts. `ciu worktree branches` proves what is safe instead of
guessing:

```console
$ ciu worktree branches
branch hygiene vs 'main' — 2 prunable, 0 merged-dirty, 1 merged-protected, 0 merged-ignored-unknown, 3 unmerged, 1 managed-instance, 1 current, 1 base

prunable:
  fix/net-leak @ /repo/.worktrees/fix-net-leak  ahead 0 behind 4 changed 0 file(s)  last 2026-08-01

managed-instance:
  feat/api @ /repo/.worktrees/api  ahead 0 behind 2 changed 0 file(s)  last 2026-08-19  ciu:api(ready)

unmerged:
  feat/wip  ahead 3 behind 1 changed 12 file(s)  last 2026-08-21  ciu:wip(ready)

merged-protected:
  feat/assay @ /repo/.worktrees/feat-assay  ahead 0 behind 4 changed 0 file(s)
      ignored .assay [protected] 4 file(s), 8192 bytes
```

Survey only — nothing is removed. `--yes` removes `prunable` branches and keeps
`merged-protected` branches with a named skip reason. To authorize one
protected branch, name it exactly: `ciu worktree branches --yes
--discard-protected-state feat/assay`. The option is repeatable for separate
exact branch names; it accepts no glob or `all`. A failed ignored-state
enumeration is `merged-ignored-unknown`, never an empty inventory, and is
never pruned. Other ignored files are still listed with their size and class;
regenerable caches and unclassified files do not block pruning. `dirty` keeps
its Git meaning (tracked and non-ignored untracked changes). What the gating
actually guarantees: **a candidate's checkout is never destroyed by a
refusal this command could have foreseen.** Three
read-only checks run before anything is touched — the base must be contained
in the primary checkout's HEAD (or origin/HEAD) or `-y` refuses outright; a
branch tracking an upstream that lacks its tip is reported `FAILED`; and a
branch not contained in the primary's HEAD (the HEAD `git branch -d` judges
against) is reported `FAILED`. Git can still refuse a step for a reason only
Git knows — that branch becomes a `FAILED` line and the prune continues with
the rest. Every outcome is printed (`removed:` / `FAILED: <branch> —
<reason>` lines), no failure aborts the run, and a partial prune exits
non-zero in **both** `--json` and human output — never a silent success. Git
re-verifies cleanliness and mergedness on every step; nothing is ever
force-deleted.

Run it from any checkout: every destructive Git command executes from the
PRIMARY worktree, so a linked checkout that is behind the mainline cannot
make merged branches look unmerged, and the checkout you are standing in is
never a candidate in its own run.

The categories are closed: `base`, `mainline` (the origin/HEAD default branch
— never prunable even when measured against another ref), `current` (the
primary checkout's branch, or the one you invoked from), `managed-instance`
(its checkout carries a CIU-managed instance record — **never** pruned here
at any lifecycle state, because a bare `git worktree remove` would destroy
the config that tells CIU what to clean; use `ciu worktree rm NAME`, which
runs `ciu clean` first), `prunable`, `merged-dirty` (merged but its checkout
has uncommitted work — decide by hand), `merged-protected` (merged and clean,
but has protected ignored state), `merged-ignored-unknown` (ignored-state
enumeration failed; never prunable), and `unmerged`. Every branch with a
checkout includes `ignored_state`, including regenerable (`ciu.env`, generated
facts, common tool caches) and unclassified entries; file and byte counts are
capped, and symlink targets are not followed. Protected entries include the
closed `protected_reason` value `name`, `descendant`, `walk-capped`, or
`unreadable`. The per-checkout walk stops after 100,000 entries and protects
the remaining groups. Every branch carries
`ahead`/`behind`, `changed_files` vs the merge-base, last-commit date, and
its ciu instance linkage, so a human can rule on the rest. No age heuristic
exists anywhere in this command: a branch one minute old that is fully merged
is prunable, a branch six months old that is not is not.

Automation allowlists the capability id `worktree.branches.v1`
(`ciu schema capabilities --json`) instead of inferring the feature from SemVer;
the `--json` document is versioned (`schema_version: 4` — 3 adds the current
protected-reason field and checkout-wide walk cap, 2 predates the ignored-state categories,
operations `branches`/`branches-prune`, statuses
`survey`/`pruned`/`partial`).

```bash
ciu worktree branches --json | jq '.branches[] | select(.category=="prunable")'
```


## 5b-2. Reclaim a crashed dispatcher's Docker resources (`worktree reap`, S16.10)

`branches` is the Git half of the cleanup. `ciu worktree reap` is the Docker
half — containers, volumes and networks a crashed dispatcher or a forgotten
teardown left running. It is the only CIU verb that deletes resources it did
not create in the same command, so read what it will and will not touch
before you use `-y`.

**Survey first — it is a pure read.**

```
$ ciu worktree reap
docker resource reap — owned 2, lease-expired 1, checkout-missing 1, orphaned 0, partial-cleanup 0, unattributable 1, ambiguous 0

owned:
  myrepo-a1b2c3-api  3 container(s) 2 volume(s) 1 network(s)
      instance 'api' is registered, its checkout exists, and nothing says its claim has lapsed

lease-expired:
  myrepo-d4e5f6-api  3 container(s) 2 volume(s) 1 network(s)
      instance 'nightly-run' s held lease expired at 2026-08-24T02:00:00Z (holder ciu@builder:d4e5f6)

checkout-missing:
  myrepo-9f8e7d-api  2 container(s) 1 volume(s) 1 network(s)
      labelled ciu.instance=9f8e7d, claimed by no record and no registered checkout, and its own
      ciu.repo-root label (/repo/.worktrees/crashed) names a directory that no longer exists

unattributable:
  postgres-shared  1 container(s) 1 volume(s) 0 network(s)
      no `ciu.instance` label and no identity-form compose project name — CIU cannot prove whose
      these resources are, so it will never remove them

2 resource group(s) are provably disposable (checkout-missing=1, lease-expired=1); re-run with
-y/--yes to reap them (add --dry-run first to see the exact commands). 1 group(s) are
unattributable and are NEVER reaped ...
```

**See the exact commands, then run them.**

```bash
ciu worktree reap --yes --dry-run          # prints, executes nothing
ciu worktree reap --yes                    # reaps the four provable categories
ciu worktree reap --yes --category orphaned  # narrow it further
```

What the categories guarantee:

- **`owned` is never reaped**, and it is deliberately generous: a valid or
  perpetual lease, *no* lease at all (a pre-lease schema-v1 record, or one
  that explicitly released its claim), or simply a registered checkout whose
  own `[ciu.instance.generated]` table declares that `instance_id` with no
  record at all (its `ciu.env` before 7.7.0 — §11b). Age never
  moves anything out of it — a year-old instance with a perpetual lease is
  owned, and a five-minute-old one whose lease lapsed is not.
- **`unattributable` and `ambiguous` are never reaped and cannot be
  selected.** `--category unattributable` is a refusal (exit 2), not a
  selection. There is no flag anywhere that forces them, because those
  categories mean exactly that no proof of ownership exists. Your unrelated
  compose projects on the same host land here and are safe.
- **A surviving checkout is disposed of by `ciu clean --yes` run inside it**,
  never by a bare `docker rm`: `clean` knows the rendered config, the `vol-*`
  host directories and the privileged removal helper. If that clean fails,
  reap reports it and stops — it does not second-guess it.
  **What decides that, and what it costs when the answer is no (7.7.0).** The
  test is whether the checkout carries a `[ciu.instance.generated]` table —
  `ciu.env`'s readability before 7.7.0 (§11b), moved because `clean` now
  derives its network and its compose project from that table. A checkout that
  has only the legacy export is NOT refused: it falls through to the bare
  `docker rm` / volume / network removal, which leaves every `vol-*` hostdir on
  disk. The reap now says so in that group's notes, naming the checkout and the
  `ciu env generate` + `ciu clean` repair. If you have long-lived worktrees
  created before 7.7.0, run `ciu env generate` in them once — that writes the
  table and restores full `clean` delegation.
- **A shared network is never torn out from under a live instance.** If any
  container this pass did not just remove is still joined (the S16.1
  shared-infra case), the network is left standing and the result says so.

One group's failure never aborts the sweep: it becomes a `FAILED` line with
the real error, every other targeted group is still processed, and a partial
pass exits **1** in both `--json` and human output. The returned document is a
re-survey of the post-state, not the plan.

Automation allowlists `worktree.reap.v1` (and `worktree.lease.v1`, which it
consults) via `ciu schema capabilities --json`. The reap document is separately
versioned (`schema_version: 1`, operation `reap`, statuses
`survey`/`dry-run`/`reaped`/`partial`), and `counts` always carries all seven
categories including the zero-valued ones, so a consumer can key on them
without probing.

```bash
ciu worktree reap --json | jq '.groups[] | select(.category=="lease-expired") | .key'
```

Declare ownership explicitly rather than letting a TTL decide for you:

```bash
ciu worktree lease nightly-run --extend 48h   # bounded claim
ciu worktree lease bench-rig  --perpetual     # long-lived ON PURPOSE
ciu worktree lease scratch    --release       # claims nothing (still never reaped)
```

After you legitimately rebase a managed worktree onto a newer trunk, its
recorded `fork_point_sha` is spent and run-gate (R-35a) refuses `NOT_RUN
no-base`. `ciu worktree inspect NAME` reports `fork_point: stale` and names the
remedy; `ciu worktree refork NAME [--onto TRUNK]` re-records it as
`merge-base(trunk, HEAD)` (it refuses a dirty tree and a branch that diverged
rather than rebased). `ciu worktree rm` cleans every committed CIU root of the
checkout, not only the selected one, and keeps the checkout if any root fails.
The cleanup target comes from the worktree's record and its own generated
identity only, never from the shell: ambient `INSTANCE_ID`/`REPO_ROOT`/
`COMPOSE_PROJECT_NAME`/`ENVIRONMENT_TAG` are dropped from the child, a shell
exporting a third instance's identity is refused, and containers/volumes that
share the deploy tags but carry another instance's `ciu.instance` label are
left alone (CIU-191); a compose network is judged by its OWN `ciu.instance`/
`ciu.repo-root` labels (the shared `com.docker.compose.project` label is not
ownership), so a stopped foreign stack's network survives too. The plan and the
clean are two separate processes: the clean re-enumerates and applies the same
filters, so anything that appeared in between is judged by labels, never by the
printed list. `ciu down` (bare, `--profile`/`--phases` and `--dir`) applies
the same label filter (CIU-193): in a worktree it stops only containers
labelled for that worktree and prints `NOT stopping <name>: <reason>` for the
rest; the main checkout still stops its own unlabelled containers. A
worktree leaves every unlabelled container running, its own included
(started before the labels, in a plain `git worktree add` checkout without a
CIU record, or a shipped stack), and says to stop it by name with
`docker stop <name>` if it is the worktree's.
`ciu worktree rm NAME --dry-run` (and `ciu clean
--dry-run`) print the plan: what is removed by name and what is left, with the
reason.


## 5c. Declare a cross-profile secret producer (`produced_by`, S13.6)

When ONE profile's provisioning writes the Vault path another stack reads,
declare it beside the directive so a partial selection refuses UPFRONT
naming the producer instead of failing at materialization with only the
bare path:

```toml
[controller.secrets]
bootstrap_token = { directive = "ASK_VAULT:authentik/bootstrap_token", produced_by = "identity" }
```

```console
$ CIU_SERVICES_PROFILE=core,db ciu up
[ERROR] Provisioning producers missing from the selection (S13.6):
  stack 'applications/controller': ASK_VAULT secret 'bootstrap_token' reads Vault path 'authentik/bootstrap_token', which is provisioned by profile 'identity' — none of its stacks are in your selection (core,db). Deploy the producer profile or its stacks, or seed the path out-of-band before deploying.
```

Producer presence is judged by DEPLOYED STACKS (the producer profile's
`stacks` list plus its phases' services), not the label — an alias profile
deploying the same stacks satisfies it. The value must name a profile in
`[deploy.profiles]`; a typo is a configuration error even when nothing else
would check it.

## 5c-bis. Share one operator credential across checkouts (`ASK_HOST`, S4.14a, CIU-206)

A real mailbox or DNS-provider password used by every worktree belongs to the
operator, not to a checkout. `ASK_EXTERNAL` caches per stack per checkout (and
lets an exported env value overwrite the cache, now with a `[NOTICE]`), so
each worktree asks again. Declare it as a host secret instead:

```toml
# tooling/app/ciu.defaults.toml.j2
[app.secrets]
smtp_password = "ASK_HOST:mail/smtp_password"
```

```console
$ ciu up --dir tooling/app                       # first checkout, on a TTY
Enter value for host secret 'mail/smtp_password' (stored once in /home/me/.ciu/secrets/mail/smtp_password, shared by every checkout):
$ cd .worktrees/feature && ciu up --dir tooling/app --yes   # no prompt: same host file
$ ciu up --dir tooling/app --yes                 # on a fresh cockpit, non-interactive:
[ERROR] [S4.14a] ASK_HOST secret 'smtp_password' has no value: create /home/me/.ciu/secrets/mail/smtp_password (mode 0600) or run interactively once; the value is never read from the environment
```

What to know before adopting:

- Never export the credential: ASK_HOST never reads the value from env, so
  an agent subprocess that inherits the cockpit environment cannot leak or
  replace it.
- Keep it private: CIU refuses a host file readable by group or others, a
  store directory writable by them, and symlinks below the store root.
- Containers get `/run/secrets/smtp_password` from a copy in
  `<stack>/.ciu/secrets/`, rewritten every run. Under Docker-outside-of-Docker
  that in-checkout path is translated to `PHYSICAL_REPO_ROOT` (S1.4); an
  `ASK_FILE` pointing at `~/...` or at another checkout's store is NOT, and
  reaches the daemon as a path it does not have.
- Rotate by editing the host file; the next `ciu up` copies the new value.
  `ciu secrets reset` deletes the copy, never the host file.
- "Host-wide" means per cockpit user: under DooD `~` is the devcontainer
  user's home. Set `CIU_HOST_SECRETS_DIR` (absolute) to point elsewhere, for
  example a directory mounted into the cockpit.

## 5d. Tell provenance which images are vendor artifacts (`[deploy.provenance]`, S17.5)

Vendor images (vault, authentik, consul…) carry no ciu bake, so
`ciu provenance` could never reach `verified-match` on deployments built
from them. Declare the exact references you expect to be third-party:

```toml
[deploy.provenance]
vendor_images = [
  "hashicorp/vault:1.15",
  "ghcr.io/goauthentik/server:2024.2.2",
]
```

A running container whose image equals a declared entry (compared on
Docker-canonical spellings) reports status `match`→commit or
`vendor-pinned`; the same image name at another reference is drift →
`mismatch`; anything undeclared and unlabelled stays `unlabelled`, visible
in every document. Provenance documents are emitted at `schema_version: 2`
— strict consumers refuse unknown members rather than guess.

## 5e. Qualify a stack's `hostname:` and `internal_host` defaults (avoid the §3.6 cockpit-alias hazard)

When you author your own compose template's service and your own
`topology.services.<name>` declaration, qualify BOTH the same way
`container_name:` already is — a bare value resolves to whichever
same-shaped CIU instance's container Docker's resolver happens to answer
with once a second instance joins the network. See
[DESIGN-GUIDE.md](DESIGN-GUIDE.md)'s "Why bare `hostname:` / `internal_host`
defaults are dangerous (CIU-48/CIU-49, §3.6 cockpit-alias-ambiguity)" section
for why; this is the paste-able "what to write."

Your own `ciu.compose.yml.j2`:

```yaml
services:
  vault:
    container_name: {{ deploy.project_name }}-{{ deploy.environment_tag }}-vault
    hostname: {{ deploy.project_name }}-{{ deploy.environment_tag }}-vault   # same variables as container_name:
```

Your own `ciu.global.defaults.toml.j2` (or per-stack defaults):

```toml
[topology.services.vault]
internal_host = "{{ deploy.project_name }}-{{ deploy.environment_tag }}-vault"
internal_port = 8200
```

A stack freshly scaffolded via `ciu init` already writes the qualified
`hostname:` form (S19); this is the pattern to carry into any compose
template or `topology.services` declaration you author by hand yourself,
including ones that predate this default.

## 5f. Give a per-checkout test runner a working git in a linked worktree (CIU-215, S16.9a)

A runner stack that mounts only the checkout has no usable git in a linked
worktree (its `.git` file points outside the mount), so assay lanes end in
`GIT_FAILED`. Add two lines to the runner stack's config and delete any
hand-written `{% if '/.worktrees/' in ciu.repo_root %}` mount block:

```toml
[test_runner.linked_worktree]
git_common_dir = "ro"
```

`ro` is recommended: git inside the runner can read (`status`, `diff`, `log`,
`rev-parse`) but not commit. In both modes the checkout's `.git` file is
bound read-only at the checkout's own path, so a runner that mounts the
checkout at that path cannot repoint host git at another gitdir. A service
that mounts the checkout elsewhere (for example `/app`) leaves `/app/.git`
writable; CIU logs a warning when no selected service mounts the checkout path.
`ciu` refuses to write through a `.ciu` or `.ciu/gitdir` that is a symlink or
not owned by you, and refuses when git cannot say whether the checkout is
linked. With `"rw"`, submodule `hooks/` and `info/` under `modules/**` are
overlaid too; `config.worktree` creation and submodule working-tree gitfiles
stay writable (accepted limits), as does a submodule git dir that has no
`hooks/` (nothing to overlay), and a runner racing a concurrent `ciu up` with
directory swaps is not excluded. A symlink or other non-regular entry at a git
config name, or in `modules/`, refuses instead of being skipped. Use `"rw"` only when a lane must commit in the
runner. Add `services = ["runner"]` for a mixed stack. Primary checkouts are
unchanged. Until you delete the hand-written block, a service that already
mounts the common dir keeps its own mount and mode. The mount applies only to
`ciu up`/`ciu render` of a linked worktree.

## 6. Start the selected instance, exactly (S16.6)

```console
$ ciu worktree up pkg-under-test
```

`up` resolves one `ready` managed record, reads **that** checkout's
`[ciu.instance.generated]` table by exact path (its `ciu.env` before 7.7.0 —
§11b), strips every inherited CIU identity/root/network key
from the ambient environment, overlays the target's own facts, and invokes
CIU's existing up entry point in that root. The target's `REPO_ROOT`,
`INSTANCE_ID`, and `DOCKER_NETWORK_INTERNAL` must match the record — a
missing, mismatched, or not-ready instance refuses before anything starts.
The exact child exit code is returned. Plain `ciu up` from a shell inside the
primary checkout would run the PRIMARY instance, not this one; `worktree up`
exists precisely so a consumer cannot get that wrong.

## 7. Run exact argv in the selected root (no shell, no implicit up)

```console
$ ciu worktree exec pkg-under-test -- ./scripts/gate.sh --strict
$ ciu worktree exec pkg-under-test -- echo 'a b' '$(whoami)' ';' '-x' '*'
```

`exec` runs the exact argv (after the mandatory `--`) with **no shell** in
the selected checkout, under the same sanitized target environment as `up`.
Spaces, globs, `$()`, semicolons, and leading dashes arrive byte-for-byte at
the child; nothing is interpreted by a shell and nothing is misparsed as a
CIU flag. It **never** runs `up`, `render`, or `clean` implicitly — it is the
execute-in-this-exact-place primitive, so a non-container consumer can gate
against the checkout without starting anything. The child's exact exit code
is returned.

## 8. Run inside a declared container target (S16.7)

Declare the target in the selected instance's global config — a Git-safe
alias with exactly these four keys:

```toml
[ciu.worktree.exec_targets.tester]
stack = "test"                        # required non-empty string
service = "tester"                    # required non-empty string
workdir = "/workspace"                # required absolute container workdir
requires_worktree_mount = true        # optional boolean; true by default
```

```console
$ ciu worktree exec pkg-under-test --target tester -- ./scripts/gate.sh --strict
```

`exec --target` resolves the declared target's exact rendered stack and
Compose project/service/network under the instance's own identity record
(§11b), requires
**exactly one already-running container** (zero or multiple refuse; `up` is
never started implicitly), and — by default — proves that container has a
bind mount whose host source is the selected Git worktree at a path
containing the declared `workdir` before running `docker exec -w WORKDIR
CONTAINER -- ARGV...` (no shell, exact argv, exact exit code). Set
`requires_worktree_mount = false` only for a deliberate non-source utility
container; it does not weaken project/service/network uniqueness.

## 9. Discover capabilities instead of guessing from the version

```console
$ ciu schema capabilities --json
{"schema_version": 1, "capabilities": ["worktree.exec-local.v1",
 "worktree.exec-target.v1", "worktree.identity.v1",
 "worktree.inspect.v1", "worktree.lifecycle-json.v1", "worktree.up.v1"]}
```

Allowlist the identifiers you depend on.

## Failure vocabulary, one place

`allocating` — allocation in progress; `ready` — a complete, closed runtime
identity; `recovery-required` — an interrupted allocation with a closed
`recovery_status`; `removed` — the terminal removal state. Every JSON document
carries `schema_version: 1` and a closed `operation`. Unknown shapes fail
fast.

## 10. Derive feature flags from the selected profile set (S3.12, CIU-44)

A stack that integrates with an optional upstream no longer hardcodes the
coupling — it reads the selection. Paste into any stack's
`ciu.defaults.toml.j2`:

```jinja
[myapp.my_service.features]
# on exactly when this invocation deploys infra/pwmcp (any profile name that
# selects it — the template sees the resolved STACK set, not the flag spelling):
enable_pwmcp_mcp = {{ 'infra/pwmcp' in ciu.deployed_stacks }}

[myapp.my_service.upstream]
{% if 'infra/vault' in ciu.deployed_stacks %}
host = "{{ vault.internal_host }}"
{% endif %}
```

Semantics worth knowing before you adopt (the facts merge into your config's
own `[ciu]` table — existing switches like `auto_connect_network` stay visible):

- `ciu.selected_profiles` is the ordered named profiles of THIS invocation
  (`[]` = default all-phases); `ciu.deployed_stacks` is the full stack set it
  will deploy — visible from EVERY selected stack's render, not just its own.
- `ciu dev` resolves its profile exactly as `ciu up` does (`--profile`, then
  `[ciu.instance] service_profiles`, then `CIU_SERVICES_PROFILE`) and checks an
  existing CIU-205 selection record before any Docker call without ever creating
  one (CIU-209); it declares exactly its one target stack; so does `ciu up --dir
  <stack>` (CIU-205), whose `ciu.selected_profiles` is the checkout's default
  selection (`[ciu.instance] service_profiles`, then `CIU_SERVICES_PROFILE`),
  as for a plain `ciu up`. `--dir` still applies none of the profile's
  `env_overrides`/`compose_profiles`/`topology_overrides`, so derive flags from
  the facts, not from an override. Profile-mode `ciu up` does apply an active
  profile's `topology_overrides` to every stack's render, so a template reading
  `topology.services.<name>.<key>` sees the same value `ciu resolve` reports
  (CIU-208).
- Outside a deployment render (`ciu.*` used where no selection exists) the
  render FAILS with a Jinja `UndefinedError` naming `ciu` — you will never
  silently ship an empty-selection default.
- Hooks see the identical snapshot as `ctx.selected_profiles` /
  `ctx.deployed_stacks`, plus `ctx.instance_id` / `ctx.network` from this
  workspace's own `[ciu.instance.generated]` facts file — **not `ciu.env`,
  since CIU-75** (§11b); read identity from ctx, never from ambient env
  (a sourced sibling checkout's `ciu.env` is the CIU-41 contamination path).
- `ctx.instance_id` / `ctx.network` both `None` is ambiguous by itself —
  "genuinely unmanaged, no `ciu env generate` here" and "the record exists
  but CIU could not parse it" look identical. `ctx.identity_unreadable`
  (CIU-80) tells them apart: `False` in the genuinely-absent case, `True`
  only when the record is present but unreadable. A hook that needs to branch
  differently on "unknown" versus "absent" reads this field; one that
  doesn't care can ignore it (it defaults `False`).

  CIU-75 changed **which record** that flag is about, and sharpened it: it is
  now the generated facts file, and a path that exists and cannot be read
  at all — a directory where the record belongs, an unreadable mode — counts
  as unreadable. Under CIU-80 alone that case answered "absent" (`False`),
  because the check was `ciu.env.is_file()`. **A hook that was branching on
  `identity_unreadable` needs no change**; it just stops being lied to.

### 10a. Keep a checkout's deployment type stable (`[ciu.selection_record]`, CIU-205)

A deployment type picked by profile (`internal` vs `public`) must not change
between invocations of one checkout: first-boot data keeps the first choice.
Commit the guard, choose per checkout, and let CIU refuse a switch:

```toml
# ciu.global.defaults.toml.j2 (committed)
[deploy.profiles.internal]
stacks = ["tooling/app-local"]
[deploy.profiles.public]
stacks = ["tooling/app-local", "tooling/backend-powerdns"]

[ciu.selection_record]
profiles = ["internal", "public"]
```

```toml
# ciu.global.instance.toml.j2 (this checkout, gitignored)
[ciu.instance]
service_profiles = ["public"]
```

```jinja
{# any stack template #}
[app.edge]
enabled = {{ 'public' in ciu.selected_profiles }}
```

```console
$ ciu up --dir tooling/app-local
[INFO] [CIU-205] recorded this instance's guarded profile selection ['public'] in /repo/.ciu/selection-record.json
$ ciu up --profile internal
[ERROR] [CIU-205] this instance was first deployed with guarded profiles ['public'] (record /repo/.ciu/selection-record.json); this invocation selects ['internal'] ...
$ ciu clean --yes && ciu up --profile internal     # reselect: clean removes data and record
```

A selection that adds unguarded profiles (`--profile public --profile tools`)
is accepted; one that drops the guarded profile (`--profile tools` alone) is
refused, because it would render the instance untyped. The record is written
when the first stack's pipeline (render, hooks, Compose start) begins: a run
refused by a preflight records nothing, but one that failed inside a stack's
pipeline (even a template error) still pins its choice.
This replaces a
consumer-side `pre_compose` guard that stores the type itself.

Clearing: only a `ciu clean` without `--profile`/`--phases` that exits 0
removes the record. A restricted clean, a `--dry-run`, and a failed or
partial clean (including `--ignore-errors` runs that hit an error, which exit
1) keep it. **This deliberately differs from SPEC-V8 S9.4.3**, where a plain
`ciu clean` keeps the record and only `ciu clean --vanilla` clears it: v8's
plain clean keeps the instance data (`ciu-data/`), while v7's unrestricted
clean deletes containers, named volumes and `vol-*` data, so in v7 the record
would otherwise pin a choice whose data no longer exists. Expect the v8 rule
after the v8 cutover.

## 11. What `ciu clean` removes — and what it names (S6.4a, CIU-43)

```console
$ ciu clean --yes                   # in a managed worktree instance
[INFO] Removed 2 network(s): myapp-abc123-network, myapp-dev-vault_default
[SUCCESS] clean complete
$ docker network ls | grep myapp-abc123   # → nothing; zero identity objects remain
$ ciu clean --dir apps/vault --yes   # ONE stack: its containers/volumes/rendered files;
                                     #        the sibling stacks keep their containers and volumes

$ ciu clean --yes                   # in the MAIN workspace (no instance record)
[INFO] kept: myapp-abc123-network (workspace network of the main workspace (devcontainer residence))
[SUCCESS] clean complete (kept: myapp-abc123-network)
```

Contract: an S16 instance's clean leaves zero identity-scoped objects —
containers, volumes (including bare-project-prefix names like
`myapp-vault-data`, caught via the exact per-project compose-label pass),
networks including compose `*_default`. A lingering endpoint (your
devcontainer joined the instance network) is disconnected first; one that
cannot be disconnected is NAMED and the clean exits 1 — it is never silently
kept. The main workspace keeps its own workspace network (your devcontainer
lives on it) and says so twice: a `kept:` line and the final success line.

If `docker compose down` fails, CIU checks all containers carrying that exact
Compose project label before removing any host `vol-*` directory or rendered
configuration. It continues only when the query succeeds and returns no
containers. If containers remain or Docker cannot answer, `ciu clean` exits
with an error and keeps the host directories and cleanup files for retry.
Symlinked `vol-*` paths are refused before deletion so the root helper cannot
follow a link and erase data outside the stack directory.

**Shipped stacks without deploy tags (CIU-46).** A stack deployed via
`ciu up --dir <stack> --shipped` on a checkout whose config sets neither
`deploy.project_name` nor `deploy.environment_tag` runs under the
workspace-identity compose project `REPO_NAME-INSTANCE_ID-<stack>` (from
this checkout's `[ciu.instance.generated]` table — its `ciu.env` before
7.7.0, see §11b) — and `ciu clean` derives the SAME name from the
same record, so its containers, `*_default` network, and named volumes are
removed like any other stack's:

```console
$ ciu up --dir vendor/vault --shipped
[INFO] [S8.7] deploy.project_name/environment_tag not set — shipped stack uses the workspace-identity compose project 'myapp-abc123-vault'
$ ciu clean --yes
[INFO] Removing 2 container(s): myapp-abc123-vault-vault-1, myapp-abc123-vault-vault-init
[SUCCESS] clean complete
```

This is a breaking change against pre-6.5.0 behavior: the withdrawn fallback
let docker derive the project from the directory basename — identical for
every checkout of your repo (cross-checkout collisions) and invisible to
`ciu clean`. One-time migration for deployments created before this change:
tear the old-named objects down manually once
(`docker compose -p <old-basename> down -v --remove-orphans`, then
`docker network rm <old-basename>_default`), or re-up under a tagged config.
A `[ciu.instance.generated]` table with `repo_name`/`instance_id` must exist
in `ciu.instance.generated.toml` for a config-less shipped `up` or `clean` to
name the project — `ciu env generate` writes it. **Since 7.7.0 that table, not
`ciu.env`, is what must be present**: a checkout carrying only the legacy
export can no longer name its own project (§11b).

**What clean does NOT remove, and the `--vanilla` opt-in (S6.4b, CIU-60).**
Ordinary `ciu clean` leaves your rendered `ciu.global.toml`, your `ciu.env`,
your `ciu.global.instance.toml.j2` and your `ciu.instance.generated.toml`
exactly where they are — that has always been true and does not change. When
you want a workspace back at freshly-CLONED state, ask for it explicitly:

```console
$ ciu clean --vanilla --yes
[SUCCESS] clean complete
[INFO] --vanilla: removed ciu.global.toml, ciu.env, ciu.global.instance.toml.j2, ciu.instance.generated.toml
```

Only those four, only on an explicit `--vanilla`, and only when the teardown
above actually succeeded (a failed clean keeps them — since 7.7.0 it is the
`[ciu.instance.generated]` table, not `ciu.env`, that carries the identity
your retry resolves from). Committed inputs are never touched. An
already-absent file is fine. **Note that this deletes any hand-authored
content in `ciu.global.instance.toml.j2`** — service profiles, a shared-infra
join, your own sparse overrides. `ciu env generate` regenerates
`ciu.instance.generated.toml`, not your edits.

## 11a. Reading workspace identity in templates and shells (S3.1b, CIU-60)

In a **template**, read identity facts from the config chain, not from `env`:

```jinja
volumes = ["{{ ciu.instance.generated.physical_repo_root }}:/repo:ro"]
```

`{{ env.PHYSICAL_REPO_ROOT }}` is the raw process environment (S3.2). If the
shell running `ciu` once sourced a sibling checkout's `ciu.env` — a documented
convenience — that is the path it renders, silently, into your bind mount.
`ciu.instance.generated.*` comes from `ciu.instance.generated.toml`, which
`ciu env generate` writes for THIS repo root; the six keys are `repo_name`,
`instance_id`, `network`, `physical_repo_root`, `repo_root`, `public_fqdn`.

**That file is CIU's, not yours.** It is rewritten in full on every
`env generate`, so any hand edit to it is gone on the next one. Your own
tables and comments go in `ciu.global.instance.toml.j2` next to it. A managed
`create`/`adopt` may write an explicitly requested initial selection before
the worktree is ready; after that, CIU does not rewrite the file. (Both roles
shared one file, `ciu.global.worktree.toml.j2`, before the split; see §21.)

In a **shell**, `ciu env print` prints the existing `ciu.env` as `export`
lines:

```console
$ eval "$(ciu env print)"
$ echo "$DOCKER_NETWORK_INTERNAL"
myapp-abc123-network
```

It prints; it cannot change your shell by itself (no subprocess can), which is
why it is `print` and not `apply`/`source`. It generates nothing — if
`ciu.env` is missing it says so and names `ciu env generate`.

## 11b. Migrating off `ciu.env` as an identity source (CIU-75, ciu 7.7.0) — BREAKING

**What changed.** As of **ciu 7.7.0**, the `[ciu.instance.generated]` table is
the **only** place CIU itself reads your instance identity from — these six
facts. (The table lived in the per-checkout overlay until the ciu-P47 split;
its file is `ciu.instance.generated.toml` now — see §21.)

| generated fact | legacy `ciu.env` / shell name | what it is |
|---|---|---|
| `repo_name` | `REPO_NAME` | lowercased repository name, the compose-project prefix |
| `instance_id` | `INSTANCE_ID` | deterministic id for this checkout's path |
| `network` | `DOCKER_NETWORK_INTERNAL` | this instance's own Docker network |
| `physical_repo_root` | `PHYSICAL_REPO_ROOT` | host-visible repo root, for bind mounts (DooD) |
| `repo_root` | `REPO_ROOT` | repo root as this process sees it |
| `public_fqdn` | `PUBLIC_FQDN` | detected/configured FQDN; `""` when there is none |

That mapping is the whole translation between the two records — nothing else
in `ciu.env` is identity. Everything ELSE the file carries (`CONTAINER_UID`,
`DOCKER_GID`, `ENV_TYPE`, `PUBLIC_IP`, `PUBLIC_TLS_*`, `PYTHON_EXECUTABLE`,
`HOST_MDT_TMP`, …) describes the MACHINE, not the instance, and is unaffected
by this change.

Two consequences, and the second one surprises people:

1. `ciu.env` is a **legacy, write-only export** for identity. `ciu env
   generate` still writes it, identical key set and format, and no CIU code
   path takes an identity fact from it.
2. **Exporting an identity variable no longer overrides a run.** Every verb
   now seeds `REPO_NAME`/`INSTANCE_ID`/`DOCKER_NETWORK_INTERNAL`/
   `PHYSICAL_REPO_ROOT`/`REPO_ROOT`/`PUBLIC_FQDN` into its own environment
   from the table, overwriting whatever your shell had. That is the point: a
   shell that had `source`d a SIBLING checkout's `ciu.env` used to win, and
   containers joined the sibling's network. If you were deliberately
   overriding one of these six, change the record instead — `ciu env generate`
   (which still honors a pre-set value when it is consistent with what it
   derives) or edit the table.

**What does NOT break.** Sourcing still works, byte for byte, this release:

```console
$ ciu env generate            # writes ciu.env AND ciu.instance.generated.toml
$ source ciu.env              # still works
$ eval "$(ciu env print)"     # the forward path — same values, quoted safely
```

You will see one new `[WARN]` deprecation notice per `ciu env generate` and
per `ciu env`. It changes no exit code and refuses nothing. **Which stream it
uses is a contract, not a detail:** the verb you TYPE (`ciu env generate`)
announces on stdout, while `ciu env` and any regeneration triggered from
inside another verb's startup announce on **stderr** — so `ciu env`'s
`key=value` stdout stays parseable and, more importantly, `ciu check --json`'s
document is never preceded by a warning line. If you stop maintaining
`ciu.env` and let CIU regenerate it, `ciu check --json | jq` keeps working.

**What DOES break — the pattern to look for.** Anything that treats `ciu.env`
as an *input* rather than a *shell convenience*: parsing it, grepping a value
out of it, or re-running `ciu env generate` and then reading the file back to
learn what CIU decided. Those consumers now hold a copy that CIU does not
consult, so nothing detects it going stale. Concretely:

| pattern | replace with |
|---|---|
| `grep -oP '(?<=^INSTANCE_ID=).*' ciu.env` (or any grep/awk/sed of the file) | `eval "$(ciu env print)"; echo "$INSTANCE_ID"` — or read `[ciu.instance.generated].instance_id` from `ciu.instance.generated.toml` with a TOML parser |
| a **Python** helper that parses `ciu.env` into a dict (a vendored `load_workspace_env`, a `dotenv`-style loader) | the `read_ciu_identity` helper below — a plain `tomllib.load` of `ciu.instance.generated.toml` — or shell out to `ciu env print` |
| exporting `INSTANCE_ID=… ciu up` (or any of the six) to steer a run | change the record: `ciu env generate` (it still honors a consistent pre-set value). Since 7.7.0 the export is overwritten at startup, and hand-editing the generated file does not survive the next generate |
| `ciu env generate` **then** read `ciu.env` back to discover the network / instance id | read `ciu.instance.generated.toml`, which is what CIU itself now reads; the two are written from the same in-memory values by the same command |
| a **template** using `{{ env.PHYSICAL_REPO_ROOT }}` | `{{ ciu.instance.generated.physical_repo_root }}` — see §11a; this has been the correct form since CIU-60 and is now the only one CIU agrees with |
| `echo 'export CIU_SERVICES_PROFILE=…' >> ciu.env` | unaffected — that key is read from the process environment, not from the file; keep sourcing, or export it directly |

**Reading the facts yourself, without `ciu.env` at all.**
`ciu.instance.generated.toml` is **plain TOML, not a template** — that is the
point of it having its own file. Hand the whole thing to `tomllib`; there is
nothing else in it and nothing of yours in it. (Before the ciu-P47 split the
table lived inside the Jinja overlay, and a consumer had to slice the block out
by hand first; if you carry that older helper, this is the version that
replaces it.)

```python
# ciu_identity.py — the same file CIU itself reads (ciu >= 7.10.0)
import tomllib
from pathlib import Path

HEADER = "[ciu.instance.generated]"


def read_ciu_identity(ciu_root) -> dict[str, str]:
    """The six facts, or {} when this checkout has never been generated.

    Raises ValueError on all FIVE of the present-but-unreadable cases CIU
    itself refuses (OS read error, non-UTF-8 byte, malformed TOML, the table
    path occupied by a NON-table, and a non-string fact). Do not collapse
    those into {}: "not a CIU instance" and "this instance's identity cannot
    be determined" call for different behaviour on your side too.
    """
    path = Path(ciu_root) / "ciu.instance.generated.toml"
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}                      # never generated here — a real state
    except OSError as exc:
        raise ValueError(f"could not read {path}: {exc}") from exc

    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"malformed {path}: {exc}") from exc

    # Walk the dotted table path with an isinstance guard at every step, the
    # same shape CIU's own reader uses. A bare `.get("ciu", {}).get(...)`
    # chain leaks an AttributeError instead of the ValueError this function
    # documents whenever a segment is occupied by a scalar — `ciu = "x"`, or
    # `ciu.instance.generated = "x"`. Both are indeterminacy, not emptiness.
    facts = document
    for part in ("ciu", "instance", "generated"):
        if not isinstance(facts, dict):
            raise ValueError(
                f"{path} nests {part!r} under a non-table value, so it "
                f"carries no readable {HEADER}"
            )
        if part not in facts:
            return {}                  # present but carries no table yet
        facts = facts[part]
    if not isinstance(facts, dict):
        raise ValueError(
            f"{HEADER} in {path} is {type(facts).__name__}, not a table"
        )

    for key, value in facts.items():
        # The fourth indeterminacy case, and the easiest to skip: every
        # generated fact is a string by construction, so a bare number here
        # (a hand-edit, a bad writer) would otherwise flow into a compose
        # project name or a docker label as str(int) — silently wrong instead
        # of loudly refused. CIU's own reader refuses it; so must yours.
        if not isinstance(value, str):
            raise ValueError(
                f"{HEADER}.{key} in {path} is {type(value).__name__}, "
                "not a string"
            )
    return facts
```

```console
$ python3 -c 'from ciu_identity import read_ciu_identity as r; print(r(".")["network"])'
myapp-abc123-network
```

If you would rather not carry any parser at all, `eval "$(ciu env print)"`
gives you the same six values under their shell names (plus the machine facts)
and stays correct if the record ever moves again.

**Known-affected consumers, from a real sweep (2026-08-31, re-audited at
`dstdns@96fcf762`).** The primary consumer repo, `dstdns`, was swept for this
pattern. Everything below keeps working this release; all of it should be
re-pointed before `ciu.env` stops being written:

1. **`scripts/ciu/workspace_env.py`** — a vendored stub that parses `ciu.env`
   into a dict (`load_workspace_env` / `ensure_workspace_env`), reachable as
   `ciu.workspace_env` only inside the test-runner container, which puts
   `scripts/` on `PYTHONPATH` and has no real `ciu` wheel installed. This is
   the most load-bearing one: a **second implementation** of a read CIU has
   now moved. It should read `ciu.instance.generated.toml`'s
   `[ciu.instance.generated]` table
   instead — same checkout, no `ciu` import needed (see the helper above).
   **Three importers, not one:** `scripts/config_helper.py:30` (uses
   `DOCKER_NETWORK_INTERNAL`), `scripts/url_builder.py:18` (uses `REPO_ROOT`),
   and `tests/smoke/test-deployment-validation.py:144-148`, whose `sys.path`
   hack adds `scripts` but imports bare `workspace_env` — one directory too
   shallow, so that probe has only ever raised `ModuleNotFoundError` into a
   swallowed "Failed to read ciu.env" message. Fix that while re-pointing it.
2. **`scripts/ciu/config_constants.py`** — the sibling stub the two live
   importers above also depend on (`url_builder.py:17`,
   `config_helper.py:31`, both for `GLOBAL_CONFIG_RENDERED`). Any migration of
   (1) touches this file's package too. Note `scripts/render_template.py:20`
   imports `STACK_CONFIG_ACTIVE` from it, which exists in neither the stub nor
   real ciu — that module is already unimportable, and four `infra/*/start.sh`
   scripts invoke it. Independent of CIU-75, but it is found by the same
   sweep.
3. **Shell: nine `source` statements across eight files, and no key
   extraction anywhere.** `scripts/ciu-env.sh:66` is the canonical loader
   (asserting `REPO_ROOT`/`PHYSICAL_REPO_ROOT` at `:68`; sourced in turn by
   `scripts/devcontainer-exec.sh:28` and `scripts/admin-debug-exec.sh:26`),
   plus `.vscode/run-ciu-render.sh:12`, `.vscode/run-ciu-render-all.sh:13`,
   `.vscode/run-deploy.sh:16`, `.vscode/copilot-cmd.sh:53`,
   `env-workspace-setup-generate.sh:256`, and
   `.devcontainer/finalize.post.d/10-dstdns-ciu.sh` **twice** (`:29`, and
   `:68` inside the `~/.bashrc` block it writes, which sources `ciu.env` into
   every interactive shell).

   **The ninth is the one to migrate first:**
   `scripts/devcontainer-exec.sh:83-104` (`get_network_name`, called at `:148`
   and `:183`) sources `ciu.env` *specifically to fetch*
   `DOCKER_NETWORK_INTERNAL`, and hard-fails when the file is absent. It is
   live code that consumes one identity fact, i.e. exactly the shape this
   section is about — a whole-file `source` only incidentally. It is also why
   a naive sweep misses sites: the source target is the variable `"$env_file"`,
   not the literal `ciu.env`.

   All nine keep working; `eval "$(ciu env print)"` is the forward form. Note
   `ciu-env.sh:48-50` documents "ciu.env wins over anything already in the
   environment" — that precedence now AGREES with CIU's own (§11b consequence
   2), where before 7.7.0 the two could disagree.
4. **`nyxloom-trove/handoffs/dstdns-P147-vertical-corpus-e2e.md:473`** — the
   one grep-the-file recipe in the repo (`grep -oP
   '(?<=^CIU_INSTANCE_ID=).*' ciu.env`), in a handoff doc rather than in
   executable code, and *already* wrong: the key is `INSTANCE_ID`, and
   `CIU_INSTANCE_ID` has never existed. It should read the overlay.
5. **`.github/workflows/ciu-env-cicd-test.yml:57,80`** — `cat ciu.env` and
   uploads it as a CI artifact. Diagnostic only, but it no longer shows what
   CIU reads; the overlay is the file worth capturing now.

**What does NOT need changing, and why it is worth knowing:** dstdns's
templates consume all six identity keys as `$VAR`
(`ciu.global.defaults.toml.j2:51,52,74,75,76,134,135,136,431,438…`, plus the
`${PHYSICAL_REPO_ROOT:?…}` guards in a dozen compose templates). Those are
resolved from the process environment CIU itself seeds from the overlay
(§11b consequence 2), so they are not only unaffected — they are now *more*
correct, because a stale sibling value can no longer reach them.

If you maintain another consumer, the sweep that finds these is:

```console
$ git grep -nE '(grep|awk|sed|cut|open|read_text|dotenv)[^\n]*ciu\.env'
$ git grep -nE 'ciu env generate' -A3 | grep -n 'ciu\.env'
```

**Sanity check after migrating.** Two checks, and the second is the one that
actually proves something:

```console
$ ciu env generate
$ rm ciu.env
$ ciu status --json | head -3        # still names your compose projects
$ ciu clean --yes                    # still finds and removes your network
```

That one is weaker than it looks — CIU regenerates the export it no longer
reads, so a passing run does not by itself prove where the answer came from.
This one does:

```console
$ DOCKER_NETWORK_INTERNAL=not-my-network ciu check --json | jq -r '.[0].network // empty'
myapp-abc123-network                 # the RECORD wins; the export did nothing
```

If either now fails — or if that second command echoes `not-my-network` back
at you — the failure is CIU's, not yours: file it.

**Finally: `.gitignore`.** Both `ciu.global.instance.toml.j2` and
`ciu.instance.generated.toml` must be gitignored, and the second must not be
deleted casually. It has always been declared gitignored (S3.1b), but it is now
the only record of your instance identity. A checkout that loses it cannot name
its own compose project, network or ownership labels until `ciu env generate`
puts it back. `ciu clean --vanilla` removes it deliberately (that is a full
reset); plain `ciu clean` preserves it. `ciu migrate --check` reports a
`.gitignore` missing either entry.

## 11c. Use a root without Docker, and without a cockpit (CIU-160, CIU-248)

`DOCKER_GID` is no longer something you provide. It is the group of the Docker
socket **this command will talk to**: the path in `DOCKER_HOST` when it is a
`unix://` URI, else `/var/run/docker.sock`, else `/var/run/docker-host.sock`.
There is nothing to export, nothing to copy from another host, and no `docker`
group name is resolved — so a plain Debian host, a CI runner, or a devcontainer
that is not the mdt cockpit all work without `mdt-docker` and without a cockpit.

```bash
# The gid follows the socket (docker's own default path here):
DOCKER_HOST=unix:///var/run/docker.sock ciu env generate
grep -n '^docker_gid' ciu.instance.generated.toml   # the derived value, recorded
```

`ciu.env` no longer carries the key, and `ciu env print` stops exporting it. A
shell that needs the number for its own `docker run` reads it from the socket it
mounts instead:

```bash
DOCKER_SOCK=${DOCKER_HOST#unix://}
DOCKER_SOCK=${DOCKER_SOCK:-/var/run/docker.sock}
GID=$(stat -c '%g' "$DOCKER_SOCK")
```

If an old `ciu.env` still exports `DOCKER_GID`, the value is **ignored** — one
`[WARN] [CIU-160] … is IGNORED` on stderr says so when it disagrees.

**A root that only renders and validates needs no socket at all.** Declare it in
the root's own committed defaults, and `ciu env generate`, `ciu check` and
`ciu up --dry-run` all work with no Docker anywhere:

```toml
# ciu.global.defaults.toml.j2
[ciu]
offline = true
```

That is the supported answer to the fresh-root trap: `.gitignore` ignores
`ciu.env`, yet `ciu check` refuses a root with no identity — and generating that
identity no longer needs Docker unless the root will start containers. A verb
that DOES start containers refuses the `offline` placeholder and names
`ciu env generate --online` (on a host that reaches a socket). The same
declaration is what an offline gate lane needs (see
[§12](#12-the-implementation-gate-assay-backed-s18)): no ambient variable and no
host-specific gid in a tracked file.

**Refusals you may meet, and what each one means:**

| Refusal | What to do |
|---|---|
| `DOCKER_GID not found: no Docker socket exists at …` (three paths listed) | Point `DOCKER_HOST` at the socket this environment uses, or declare `[ciu] offline = true` if the root never starts a container |
| `DOCKER_GID not found: … cannot be examined (PermissionError …)` | The path was found but your process may not `stat` it — fix the socket directory's permissions/mount, not the gid |
| `[WARN] [CIU-160] DOCKER_GID=… is IGNORED` | You still export the removed input; unset it and re-`eval "$(ciu env print)"` from a fresh generate |
| `[INFO] preparing this worktree without a Docker group id` | `ciu worktree create` prepared a checkout whose `docker_gid` is empty. Harmless for a render-only root; a later `ciu up` there refuses and names the same two escapes |

## 12. The implementation gate (Assay-backed, S18)

CIU's implementation lane is judged by Assay installed from the **selected
vbpub worktree**. There is no consumer-owned pyz or fixed version to refresh.
Run the registered lane through the installed Run-Gate CLI from the `ciu/`
directory of the worktree you want tested:

```console
$ run-gate ciu
```

Run-Gate starts the declared `tester-unified` environment, installs Assay from
that selected worktree, and invokes the lane with resume and progress reporting.
To target a different checkout explicitly, add `--worktree /absolute/path/to/vbpub`.
For the full CIU release-test sequence, including the isolated real-system
enrollment lane, use the registered CMRU workflow:

```console
$ cmru run ciu --step run-tests
```

The Assay lane runs the full suite with the configured coverage floor,
changed-line judgment (R1), native mutation (R2), and import-break canary
(R3). R2's liveness monitor ends an IDLE stall only; the per-candidate bound
(`budget_per_candidate = "auto"`, derived from this run's own baseline) is what
ends a candidate that keeps working, reported `budget_exceeded`.
If no more than the derived bound remains in the lane, its deadline can end
the lane as `BUDGET_EXCEEDED`/`LANE_TIMEOUT` and leave that attempt
unclassified; see [SPEC S18.2](SPEC.md#s18--implementation-gate-assay-backed).
`--maxfail=1` stops a failing mutant at its first failed test without
shortening a successful full run. The verdict and progress stream live outside
the judged tree in gitignored `.assay/`.

Contract notes for a consumer of the gate:

- The lane **refuses a dirty tree** (`NO_MEASUREMENT`/`DIRTY_TREE`): commit or
  stash uncommitted work (the untracked `_last-summary.txt` is gitignored by
  design — see DESIGN-GUIDE "clean-tree requirement").
- The coverage artifact and `.coverage` data file are gitignored repo-wide;
  the verdict is written under gitignored `.assay/`. Nothing else may be left
  untracked.
- The gate's exit status is the Assay job's own; a red lane is a red gate.
- The container slice comes only from `$CGROUP_PARENT_DEV_GATES`
  (verified `LoadState=loaded` before `docker run`, fail-closed) — see
  vbpub AGENTS.md "Manual tester-unified gate runs — the four traps" for a
  hand-rolled run.

The CIU test extra includes Hypothesis because the gate contains property
checks for path translation, Docker-style resource sizes, and shared-infra
argument grammar. These properties supplement the full 100% line-and-branch
suite; they do not replace the declared Assay judgment.

### The enrollment security lane also gates releases (CIU-131)

The release workflow runs the real-system enrollment lane after the isolated
suite, inside `tester-unified` with CMRU's isolated nested Docker daemon. The
outer `cmru tester-gate` verifies the host gates slice before it starts the
sidecar and test container. The lane then creates a disposable sshd fixture and
verifies the authorized-key write, ownership and modes, host-key fingerprint,
and login without access to the host Docker socket.

Run the complete registered release test sequence from the repository root:

```console
$ cmru run ciu --step run-tests
```

Run this from a committed checkout with no tracked or untracked changes. The
registered Run-Gate lane refuses a dirty judged tree; CMRU's isolated release
worktree satisfies that requirement when the release workflow runs it.

The step invokes the installed Run-Gate CLI as `run-gate enroll` inside
`tester-unified`. CMRU supplies the lane's required isolated-Docker endpoint
and gates-slice environment; use the registered `cmru run` sequence above for
that complete setup. There is no checkout-relative `../run-gate.py`
dependency. Before the release step starts, CIU checks that the installed
Run-Gate module bytes and console-entry-point targets match the selected
checkout; it does not compare unrelated wheel metadata. If either check
differs, rebuild `tester-unified` from this checkout as described in the
[tester-unified build guide](../../tester-unified/README.md). The registered
lane requires the exact DinD endpoint and forwarded `$CGROUP_PARENT_DEV_GATES`
value created by CMRU. With
`CIU_ENROLL_REQUIRED=1`, the enrollment oracle fails if that endpoint is
missing; it does not silently skip the security assertions.

Run-Gate supports `mode = "host"` as a general execution mode: the lane runs
in the environment where the Run-Gate CLI is invoked. If an operator invokes
it from a cockpit, pytest can run there; Run-Gate permits this and each
consumer chooses its own policy. A stable, declared test environment gives
repeatable dependencies and resource conditions. MDT's cockpit policy
specifically requires the devcontainer to drive gates while that environment
hosts the suite. See the
[MDT testing design](../../mdt-cockpit/docs/DESIGN-GUIDE.md#two-environments-two-claims).
This lane sets `profile = false`: its isolated
Docker daemon cannot inspect the outer tester container's host cgroup, while
CMRU applies the host placement and container caps. If stronger independence
from the host kernel and container daemon is needed, an externally managed VM
runner is an alternative architecture for lanes that declare a VM runner. It
is not a drop-in for this CIU lane: the registered enrollment gate requires
CMRU's `tcp://localhost:2375` DinD endpoint. A VM version needs its own runner
declaration plus endpoint and placement checks. A VM gives the lane its own
guest kernel and Docker daemon, but still shares physical CPU, memory, and I/O
with its host unless those resources are reserved. CIU and CMRU do not
provision a VM in this release workflow; CIU's registered path uses CMRU's
tester-unified DinD setup. See
[the design rationale](DESIGN-GUIDE.md#why-enrollment-runs-in-the-isolated-gate).

## 13. Read the per-stack status report (`ciu status --json`, S7.10, CIU-QOL-6)

```console
$ ciu status --dir apps/vault --json    # ONE explicitly selected stack, same report shape
$ ciu status --profile core --json
{
  "schema_version": 1,
  "profile": "core",
  "stacks": [
    {
      "path": "apps/vault",
      "name": "vault",
      "phase_key": "phase_1",
      "compose_project": "myapp-dev-vault",
      "containers": [
        {"name": "myapp-dev-vault-vault-1", "status": "healthy", "image": "hashicorp/vault:1.15"}
      ]
    },
    {
      "path": "apps/worker",
      "name": "worker",
      "phase_key": "phase_2",
      "compose_project": "myapp-dev-worker",
      "containers": []
    },
    {
      "path": "apps/not-yet-scaffolded",
      "name": "not-yet-scaffolded",
      "phase_key": "phase_3",
      "compose_project": null,
      "containers": []
    }
  ]
}
```

Reading this document: `apps/vault` has one running, healthy container.
`apps/worker`'s compose project resolved (`compose_project` is a string) but
`containers` is empty — its stack has not been started yet; that is a
legitimate result, not an error. `apps/not-yet-scaffolded`'s
`compose_project` is `null` — its stack directory does not exist on disk at
all, a DIFFERENT condition from "not started" and distinguished structurally
by the field, never collapsed into the same shape. `status` is
`health_pkg.classify`'s closed vocabulary
(`healthy`/`starting`/`unhealthy`/`no-healthcheck`/`not-found`); `image` is
the container's `Config.Image` verbatim, unnormalized.

If the Docker daemon itself cannot be reached, `ciu status` does NOT print
any of the above — it exits 2 with `[ERROR] ciu status: <reason>` on
stderr. A consumer scripting against this surface should treat a non-zero
exit as "no determination was made" and a `containers: []` row as "checked,
found nothing running" — the two must never be confused.

## 14. Preflight a config change without deploying (`ciu check`, S13.4a / S9.5)

`ciu check` walks the whole config pipeline **in memory**. It creates no
hostdir, materializes no secret, writes no rendered compose/overlay/configfile
(not even a `__pycache__` beside a hook it imports), executes no hook `run()`,
and never contacts Docker. Use it for read-only validation. `ciu up --dry-run`
creates no hostdir either (it resolves and reports them); it still runs
`pre_secrets`/`pre_compose`, and it skips each `post_compose` hook unless that
hook declares itself safe for dry-run with a literal module-level
`DRY_RUN_SAFE = True`. An unsafe hook is skipped before
import, so import-time code does not run either. The opt-in is an assertion by
the hook author that the hook is safe to run against the currently live stack
even though Compose was not updated.

```console
$ ciu check --profile core          # prose, per stage
$ ciu check --profile core --json   # one versioned object
$ ciu check --profile core --live   # ALSO probe live provisioning state
```

For a dry-run-safe `post_compose` hook, put the declaration at module scope:

```python
DRY_RUN_SAFE = True

def run(ctx):
    # This hook must be safe against the already-running stack.
    return None
```

The declaration must be a literal `True`; computed values and function-local
assignments do not opt in. `ciu show profiles` is a read-only listing too: it renders
in memory and does not create or update `ciu.global.toml`.

Exit codes are S13.4's: `0` clean, `2` any static configuration error
(including every stage below), `1` **only** a `--live` probe failure. A static
failure short-circuits before any live probing happens.

### You no longer have to remember to run it (`ciu up`'s own preflight, S13.4c)

Since CIU-64, **`ciu up` runs this same static pipeline itself, by default**,
before STEP 1 — before any hostdir, secret or container exists — and refuses
on any ERROR-severity finding with exit `2`, exactly as it already refuses on
an `[S7.x]` provisioning-graph failure. Nothing opts in.

```console
$ ciu up --profile core
[INFO] Preflight: running `ciu check`'s static validation (S13.4a, CIU-64)
...
[INFO]   [x] hooks-preflight: fail
[ERROR]         infra/db-core: [post_compose_db.py] registry.database is missing
[ERROR] [S13.4a] `ciu check` found ERROR-severity finding(s) — refusing to deploy
        before anything starts. ...

$ ciu up --profile core --skip-check      # break-glass, and it says so
[WARN] --skip-check: skipping the `ciu check` static preflight (S13.4a,
       break-glass) — a configuration error it would have refused now surfaces
       mid-deploy, after stacks have already started
```

You still run `ciu check` explicitly when you want the `--json` envelope, the
`--live` probes, or a validation pass with no deploy attached.

### Teach a hook to validate its own config (`validate_config`, S9.5)

Any hook may add an OPTIONAL second entry point beside its `run`. CIU calls it
during `ciu check` **and** during `ciu up`'s automatic preflight above — the
same side-effect-free call; your `run()` is never invoked by either:

```python
# infra/db-core/post_compose_db.py

def run(config: dict, ctx) -> dict:
    """Normal execution — provisions users, databases."""
    ...


def validate_config(config: dict, ctx) -> list:
    """Optional preflight. Return one finding per problem; [] = OK.

    Receives the SAME merged, guarded config and HookContext that run() gets,
    so it validates exactly what run() will consume — before any container
    exists.
    """
    findings: list = []
    registry = config.get("registry", {})
    if "database" not in registry:
        # A bare string is an ERROR: it blocks `ciu check` (exit 2) and
        # refuses `ciu up`. This is the pre-CIU-65 shape and still means
        # exactly what it always did.
        findings.append("registry.database is missing")
    users = registry.get("postgresql", {}).get("users", {})
    for user in ("controller", "workerdb"):
        if user not in users:
            findings.append(f"registry.postgresql.users.{user} is missing")

    # A (severity, message) pair lets a finding be worth knowing WITHOUT
    # being must-block. WARN is printed as a note and blocks nothing.
    if "readonly" not in users:
        findings.append(
            ("WARN", "registry.postgresql.users.readonly is absent — the "
                     "reporting sidecar will fall back to the owner role")
        )

    # Secrets appear as SecretGuard objects (S4.21): you can confirm one is
    # DECLARED by name, and you must never stringify it.
    if "admin_password" not in config.get("db_core", {}).get("secrets", {}):
        findings.append("db_core.secrets.admin_password is not declared")

    return findings
```

Rules worth knowing before you write one:

- **Return a `list` of findings, never a bool.** `[]` means valid. A
  `True`/`False` return is reported as a contract violation, not read as a
  verdict. `None` is tolerated as "no findings".
- **Each finding is a message string, or a `(severity, message)` pair**
  (a 2-element tuple *or* list — both work). The severity vocabulary is
  exactly **`WARN`** and **`ERROR`**, matched case- and
  whitespace-insensitively, so `"warn"` and `" Error "` are both fine. A bare
  string means `ERROR`. Anything else — `"warning"`, `"info"`, `"NEVER"` — is
  REFUSED as its own ERROR finding naming the two accepted values, rather
  than guessed at: a typo must never quietly downgrade a blocking finding.
  (`NEVER` is excluded on purpose. It is an `ciu.exit_on` *threshold*, not
  something a finding can be.)
- **`ERROR` blocks, `WARN` does not.** An ERROR fails the `hooks-preflight`
  stage: `ciu check` exits 2 and `ciu up`'s preflight refuses. A WARN is
  recorded as a stage NOTE — it prints as `note: [WARN] …`, appears in the
  `--json` envelope's `notes` array with the same `stack`/`hook` keys a
  finding carries, and changes no exit code and blocks no deploy.
  `ciu.exit_on` / `$CIU_EXIT_ON` deliberately do NOT affect this routing:
  your machine-readable check verdict must not change with ambient shell
  state.
- **`ctx.secret_file(name)` raises `KeyError` for every name.** `ciu check`
  materializes nothing, so there is no store file to point at. Validate that a
  secret is *declared* (as above); if your check genuinely needs to read a
  materialized secret's contents, it cannot run at check time — keep that part
  in `run()`.
- **`ctx.wait_healthy` / `ctx.wait_tcp` are `None`** at check time. Nothing is
  running, and a preflight must not perform I/O anyway.
- `ctx.stack_dir`, `ctx.repo_root`, `ctx.instance_id`, `ctx.network`,
  `ctx.identity_unreadable` (CIU-80 — see §10 above), `ctx.selected_profiles`
  and `ctx.deployed_stacks` are all populated exactly as during a real run.
- **No side effects.** No Docker, no network, no writes. Like S9.4's
  env-mutation rule, this is a contract CIU does not sandbox.
- **An exception is your hook's finding, not everyone's.** If your
  `validate_config` raises, CIU reports it against that hook and keeps
  checking every other hook and stack.
- Defining `validate_config` is entirely optional; a hook without one is
  skipped with a note, never an error.
- Your hook file is imported **exactly once** per `ciu check` run, even when
  it is declared at several hook points or by several stacks.

### Keep the hook your defaults require (`required_hooks`, S9.1a)

Your stack's hooks are read from the **merged** config, and an override
replaces a list wholesale (`S3.3`). So a site that writes
`[<root>.hooks] pre_secrets = []` drops the validator the shipped defaults
declare — and the validator cannot report it, because its check runs inside
the hook that was removed. The **defaults** close that hole by naming, per hook
point, the hooks no override may remove:

```toml
# ciu.defaults.toml.j2 — the SHIPPED side declares what may not be removed
[infra.required_hooks]
pre_secrets = ["hooks/validate_edge.py"]

[infra.hooks]
pre_secrets = ["hooks/validate_edge.py"]
```

`ciu check` then refuses any merged config whose `[<root>.hooks]` list no longer
contains one of those names, naming the hook and the point in the
`hooks-required` stage; `ciu up` inherits the refusal through its own static
preflight (S13.4c). Declare nothing and nothing changes — the table is opt-in
on the defaults side.

To **append** a hook, restate the whole list rather than truncating it — that
is the same wholesale-replace rule, seen from the site's side:

```toml
# ciu.toml.j2 — the SITE override (plain TOML, never templated)
[infra.hooks]
pre_secrets = ["hooks/validate_edge.py", "hooks/site_extra.py"]
```

`["hooks/site_extra.py"]` on its own would be refused, and the refusal says
which entry to keep. The requirement is read from the merged config, so an
override that declares `[infra.required_hooks]` itself is deliberately
re-policing the stack, not silently dropping a hook.

### The `--json` envelope

```console
$ ciu check --json
{
  "schema_version": 1,
  "operation": "config-check",
  "status": "fail",
  "profile": "core",
  "stages": [
    {"stage": "render", "status": "pass", "findings": [],
     "notes": [{"message": "3 stack config(s) rendered"}]},
    {"stage": "shape", "status": "pass", "findings": [], "notes": []},
    {"stage": "secrets", "status": "pass", "findings": [], "notes": []},
    {"stage": "provisioning", "status": "pass", "findings": [], "notes": []},
    {"stage": "governance", "status": "pass", "findings": [], "notes": []},
    {"stage": "configfile", "status": "pass", "findings": [], "notes": []},
    {"stage": "hooks-load", "status": "pass", "findings": [], "notes": []},
    {"stage": "hooks-preflight", "status": "fail",
     "findings": [{"message": "registry.consul.acl.default_policy missing",
                   "stack": "infra/consul-server",
                   "hook": "post_compose_consul.py"}],
     "notes": []},
    {"stage": "compose-render", "status": "pass", "findings": [], "notes": []},
    {"stage": "leak-scan", "status": "pass", "findings": [], "notes": []},
    {"stage": "consumption", "status": "pass", "findings": [],
     "notes": [{"message": "[S4.20] declared secret 'ca_bundle' is consumed by no channel visible to `ciu check` ...",
                "stack": "infra/app"}]}
  ]
}
```

`stages` is a **list in pipeline order**, so a consumer can render it as-is.
`findings` fail the run; `notes` never do. A `--live` run adds a top-level
`"live": {"status": ..., "unsatisfied": [...]}` — deliberately not a stage,
because it is the one failure class that exits `1` rather than `2`.

Two behaviours to script against deliberately:

- **A declared-but-unconsumed secret is a note, not a failure.** `ciu up`
  itself only warns here, and `ciu check` cannot see the S5 configfile
  consumption channel without rendering — so treating it as red would both
  contradict the real pipeline and produce false positives.
- **Registry validation covers the two fields CIU itself reads — and only
  those** (S13.4b, stage 7): `[registry.postgresql].database` and
  `[registry.consul].token_vault_path`. CIU ships **no** model for your
  Redis/MinIO/Vault/PostgreSQL-users registry tables — it has never read one,
  so it has no shape to check and does not invent one. Do not read a green
  stage 7 as "my whole registry shape is correct". To validate the rest,
  declare `[ciu].registry_validator = "infra/registry_validate.py"` with a
  module-level `validate_registry(config) -> list[str]`; its findings fail the
  check the same way. Model validation needs the optional extra
  `pip install 'ciu[registry]'` — with a validated table declared and the
  extra missing, `ciu check` fails loudly naming it rather than skipping.

Under `--json` the check itself prints only the document, and — since
CIU-84 — so does everything ahead of it in the orchestrator: `ciu check
--json`'s stdout is now the JSON document and nothing else (verified with
`json.loads` on the full captured stdout, not a substring check), so a plain
`ciu check --json | jq` works without skipping any leading `[INFO]` lines.
The same fix applies to `ciu graph --json`'s orchestrator-level
prose; `action_graph`'s own internal notes/errors are a narrower, still-open
gap (CIU-86) — `ciu graph --json` piped straight into `jq` can still
see a stray line on its error/empty-graph paths, though not on the common
"the graph rendered cleanly" path.

## 15. Adopt a shipped hook template instead of hand-writing one (`ciu init --hooks`, S19.1)

`ciu init` can copy a hook implementation straight out of CIU's own hook
template library (`ciu.hook_templates`) into a stack it scaffolds, instead of
you writing one from scratch:

```console
$ ciu init --project-name myapp --stacks db-core --hooks post_compose_db
wrote ciu.global.defaults.toml.j2
wrote applications/db-core/ciu.defaults.toml.j2
wrote applications/db-core/ciu.compose.yml.j2
wrote applications/db-core/hooks/post_compose_db.py
```

`--hooks NAME1,NAME2` copies each named template into **every** stack this
same invocation scaffolds (here, just `db-core`), at
`<stack_dir>/hooks/<name>.py`. Read the first line of the copy — it is a
stamp CIU writes at copy time, not part of the template's own code:

```console
$ head -1 applications/db-core/hooks/post_compose_db.py
# ciu-hook-template: post_compose_db.py rev=1
```

That `rev=1` is the template's `template_revision` **at the moment you
copied it** — your own copy from here is yours to edit freely; CIU never
touches it again. A future revision-comparison feature can read this exact
line back to tell you when upstream has moved past the revision you copied.

Two things worth knowing before you wire it up:

- **The copy is inert until you declare it.** `ciu init` writes the file; it
  does not add `[<root>.hooks].post_compose = ["./hooks/post_compose_db.py"]`
  to your stack's `ciu.defaults.toml.j2` — add that yourself, the same way
  any other hook is declared (S9.1). If the defaults keep a validator in
  `[<root>.required_hooks]`, that declaration is where its name belongs too
  (see §14 above); a site override appends by restating the whole list.
- **An unknown template name refuses before anything is written**, naming
  the bad name and the available list (exit 2); so does `--hooks` given with
  no `--stacks` to copy into. Like every other `ciu init` output file, a copy
  is never silently overwritten — an existing `hooks/post_compose_db.py`
  makes the whole run refuse, naming it.

CIU ships one reference template today, `post_compose_db.py` — deliberately
generic (a database-readiness wait via `ctx.wait_healthy` plus a
`ctx.secret_file` presence check) and honest about not being a real
PostgreSQL/MySQL/etc. bootstrap. Treat it as a starting point to copy and
extend with your own provisioning logic.

## 16. Fan a service out by `instances` instead of hand-rolling a compose loop (V8-PREP-6)

Before this, a replicated service needed a hand-written compose loop AND,
separately, a configfile section that either restated the same count or
relied on the S5.3 base-selector mechanism to fan a single shared render
out — two independently-maintained mechanisms that could silently disagree.
V8-PREP-6 unifies them: declare `instances` once, and BOTH the compose
template's own loop and the configfile's per-instance render read from the
one CIU-resolved count.

```toml
[myapp.api]
instances = 3    # sibling of [myapp.api.configfile.*], not inside it

[myapp.api.configfile.main]
template  = "config.toml.j2"
target    = "/etc/api/config.toml"
instances = 3    # REQUIRED restatement -- see the warning box below
```

The compose template reads the resolved count from `ciu.instances`, never
from `myapp.api.instances` directly (that only works when the count is
declared at the service level; `ciu.instances` also carries the resolved
value when a configfile is the ONLY thing that declared it):

```jinja
services:
{% for i in range(1, ciu.instances.api + 1) %}
  api-{{ i }}:
    image: {{ myapp.api.image_name }}:{{ myapp.api.image_tag }}
    environment:
      - API_INSTANCE=api-{{ i }}
{% endfor %}
```

`{% for i in range(1, ciu.instances.api + 1) %}` naming `api-{{ i }}` is the
sanctioned loop shape — 1-based, matching exactly what
`_configfile_mount_services` already understands for the configfile side
(S5.3/S7.5b). CIU does **not** generate compose service blocks itself: your
own `{% for %}` loop still writes the YAML, now driven by one CIU-resolved
count instead of a value you'd otherwise have to keep in sync by hand. A
template that only needs to know WHETHER a service fans out (not by how
much) checks membership: `{% if 'api' in ciu.instances %}`. A service with
no declared `instances` anywhere (service-level or configfile-level) is
simply absent from the mapping — never present with a value of `1`.

Unlike `ciu.selected_profiles`/`ciu.deployed_stacks` (§10 above), which fail
loudly with a Jinja `UndefinedError` when referenced outside a deployment
render, `ciu.instances` itself is **always present** in every deployment
render's context — an empty mapping `{}` when nothing anywhere declares a
fan-out count, never an absent name (CIU-74). This is deliberate: `'api' in
ciu.instances` is the sanctioned way to ask "does this service fan out at
all", and that idiom must keep working with no `instances` declared anywhere
— an absent name would make the membership test itself raise under CIU's
`StrictUndefined` render environment (see the note below).

> **CIU-74 (StrictUndefined):** every Jinja render in CIU raises
> `jinja2.UndefinedError` on a reference to an undefined name, attribute, or
> item at any depth — a mistyped leaf like `{{ deploy.environment_tg }}`
> (missing the `_tag`) now fails the render instead of silently producing
> `dstdns--postgres`. `ciu.instances` being always-defined-but-possibly-empty
> is what keeps the membership idiom above legal under that same strictness.

> **The configfile's `instances = 3` above is required, not decoration.** A
> configfile that OMITS `instances` while its service declares one > 1
> REFUSES (S7.5e) — it does not silently inherit the service-level count.
> Before V8-PREP-6, an omitted configfile-level `instances` meant "render
> once, let the S5.3 base-selector mechanism fan the same shared file out to
> every replica"; silently reinterpreting that omission as "render N
> independent times" the moment a service declares `instances` would be a
> silent behavior change for any stack already shaped this way. Restate the
> same value explicitly to opt into the new per-instance render (as above),
> or don't declare `instances` on `[myapp.api]` at all if this configfile is
> intentionally a single shared render. See
> [SPEC.md S7.5e](SPEC.md#s7--orchestration-ciu-up)
> and [CHANGES.md](../CHANGES.md) — the `applications/workers` test-repo
> stack had exactly this shape and was migrated to this pattern as part of
> landing V8-PREP-6.

Declaring a service-level default and a configfile-level value that
DISAGREE (e.g. `instances = 3` on `[myapp.api]` but `instances = 5` on its
configfile) refuses too, naming both values — the two mechanisms can never
silently drift apart.

## 17. Migrate a hand-rolled `internal_host` override to `--shared-infra-ref-services` (S16.1a, CIU-49/CIU-52)

Before CIU-52 shipped the reference-service addressing described in
[CONFIG.md's shared-infra join example](CONFIG.md#shared-infra-join-example-s161)
(specifically its `--shared-infra-ref-services` sub-section, S16.1a), a
consumer joining a reference instance's shared infra could reach it —
`--shared-infra` connects the network — but had no CIU-derived NAME to call
its service by. The one real case on file (CIU-49) is dstdns's
`dstdns-mstest` worktree template, which hand-types the reference vault's
already-qualified container name straight into its own override:

```toml
internal_host = "dstdns-mstest-f2d1cb-vault"  # instance config: scoped (GUIDE 3.6)
```

That value is correct on the day someone types it and never checked again.
If the reference instance is ever re-created under a new identity — a new
`INSTANCE_ID`, a new network, the ordinary result of a `ciu worktree rm`
followed by a fresh `create` — the container this string names is simply gone,
and nothing here re-checks it: the frozen literal ships forward unchanged,
and every worktree template copied from `dstdns-mstest` afterward carries
the same stale name one copy-paste further from the instance it was
actually true for.

`--shared-infra-ref-services` replaces the hand-typed literal with a
CIU-derived, re-authenticated one. Joining the same reference and addressing
its vault by the alias `vault` (values below are illustrative — the fixture
used to verify this example, not the mstest environment's own actual
project/instance identity):

```console
$ ciu worktree create mstest --base main
worktree ready: /repo/.worktrees/mstest
  next: cd /repo/.worktrees/mstest && ciu up
```

produces this instance's own `[topology.services.vault]` block, derived —
never hand-typed — from the reference's live, rendered configuration:

```toml
[topology.services.vault]
internal_host = "dstdns-aaaaaa-vault"
internal_port = 8200
```

The exact flag grammar, the `[ciu.instance.shared_infra.ref_services.vault]`
sub-table this is derived from, and the full derivation/authentication
mechanism are CONFIG.md's material (cross-referenced above), not repeated
here.

> **What the migration buys you.** The hand-typed override is checked
> exactly once — by whoever typed it, against whatever was running that
> day. `ref_services` is re-derived at every `create`/`ensure`/`adopt`
> that declares it, and re-authenticated against live Docker state again at
> every `ciu up` that joins the network: CIU re-renders the reference's own
> config, re-derives its qualified container name, and re-proves that exact
> container is live on the reference's network before writing or trusting
> it. A reference re-created under a new identity fails loudly at the next
> `ciu up` (CONFIG.md's "never hand-edit the recorded `container`" note); a
> hand-typed override instead fails silently, whenever the application next
> happens to need that connection.

This is specifically the case of naming a REFERENCE instance's service
after joining its network (S16.1a). Qualifying a stack's OWN
`internal_host`/`hostname:` default — no shared-infra join involved — is
the separate case covered in §5e above.

## 18. Write a stack's `build.context` (and `dockerfile`) as repo-root-relative (S8.1a, CIU-71)

Every compose invocation CIU makes passes `--project-directory <repo root>`
(S8.1a), so a relative `build.context` in a stack's compose template
resolves against the **repo root**. This is NOT the convention CIU's other
relative paths follow — hostdirs, `ASK_FILE` secret sources, and configfile
schema/template paths all resolve **stack-dir-relative** (see the note
below) — `build.context` is the deliberate exception, because a Dockerfile
`COPY` of a repo-shared asset needs the repo root, the same way a
consumer-repo build would. It does NOT resolve against the compose file's
own directory, which is `docker compose`'s default when no
`--project-directory` is given.

**`dockerfile:` moves with `context:`.** Compose resolves a `build.dockerfile`
path relative to `build.context`, not relative to `--project-directory`
directly (the same rule `ciu dev`'s own `_build_dev_image` applies —
`src/ciu/dev.py`'s `Path(context) / dockerfile`). Once `context` becomes
repo-root-relative, an UNSET or bare `dockerfile: Dockerfile` now looks for
`<repo root>/Dockerfile`, not `<stack dir>/Dockerfile` — almost never what a
stack author wants. **Both keys need to move together.**

**`ciu dev`'s `[<root>.dev].build.context`/`dockerfile` share this exact
convention (CIU-79).** `ciu dev` runs a plain `docker build`, not `docker
compose`, so there is no `--project-directory` flag to reach for — CIU
resolves `context` to an absolute repo-root-relative path itself before
building the `docker build` argv, then joins `dockerfile` onto that same
resolved context, matching this section's rule exactly. A `[<root>.dev]`
profile's `build.context = "."` therefore means the same thing a stack's
`ciu.compose.yml.j2` `build.context = "."` does — the repo root, not the
stack dir — so a stack that dual-ships both a production `build` block and
a `[<root>.dev].build` block can write `context`/`dockerfile` identically in
both places.

> **This is a BREAKING change for `ciu dev`, not purely additive** (unlike
> the rest of this bundle): every `[<root>.dev].build` written before
> CIU-79 assumed `context`/`dockerfile` resolved against the STACK DIR (the
> bug this fix closes), so a profile whose Dockerfile lives in the stack
> directory — the common shape, since that was the only one that ever
> worked — now fails to find it. An UNSET or bare `dockerfile: Dockerfile`
> (or an explicit `context = "."` with no `dockerfile` override) now looks
> for `<repo root>/Dockerfile`, not `<stack dir>/Dockerfile` — almost never
> what a stack author wants, same as the compose-side migration note below.
> **If you have an existing `[<root>.dev].build` block**, either move the
> Dockerfile to the repo root, or point `dockerfile` at its real,
> repo-root-relative location: `dockerfile = "<stack-path>/Dockerfile"`
> (e.g. `dockerfile = "apps/api/Dockerfile"` for a stack at `apps/api/`) —
> both keys move together, exactly as the compose-side rule above states.
> There is no dstdns/vbpub consumer stack affected today (no shipped
> `.j2`/fixture declares `[<root>.dev].build`), but a downstream consumer's
> own repo may have one.

Concretely, if a stack directory `infra/mock-targets/` declares:

```toml
# infra/mock-targets/ciu.defaults.toml.j2
[mock_targets.image]
build_context = "."
dockerfile = "infra/mock-targets/Dockerfile"
```

and its Dockerfile `COPY`s a path relative to the **repo root**:

```dockerfile
# infra/mock-targets/Dockerfile
COPY tests/fixtures/mock_data /data/mock_data
```

then `tests/fixtures/mock_data` MUST live at the repo root
(`<repo>/tests/fixtures/mock_data`), not inside `infra/mock-targets/`. This
is the natural, repo-root-relative way to write it — matching how
`build.context` now resolves — and it is what `ciu up` actually runs
against. Live-verified (see `nyxloom-trove/reports/ciu-P37-REPORT.md`): the
`dockerfile:` line above is not optional — omitting it and leaving the
compose default (`Dockerfile`, resolved against the now-repo-root context)
fails `failed to read dockerfile: open Dockerfile: no such file or
directory`.

**`.env` also relocates.** Compose loads a bare `.env` file from the
**project directory** (S8.1a) ONLY — it does not also check the compose
file's own directory as a fallback. So a stack-local `.env` beside
`ciu.compose.yml` stops being read at all once `--project-directory` points
at the repo root: it is dropped unconditionally, whether or not a
repo-root `.env` exists (live-verified: with a stack-local `.env` only and
no repo-root `.env`, the variable it set came back unset post-fix, not
"shadowed" by anything). CIU itself never depends on this (it always passes
the compose process environment explicitly, S8.2, and never relies on
compose's own bare-`.env` loading), so this only matters for a stack with
its OWN stack-local `.env` a maintainer authored outside CIU's secret/config
mechanisms — check for one before upgrading.

> **If you are migrating a stack that carried a workaround for the pre-CIU-71
> bug** (a stack-relative `build_context`, e.g. `"../.."`, in an untracked
> `ciu.toml.j2` override, to compensate for compose resolving `.` against the
> compose file's own directory): remove the override and go back to the
> plain repo-root-relative form (`"."` or a repo-root-relative subpath) for
> BOTH `build_context` AND `dockerfile` — a stack that only moved
> `build_context` back and left `dockerfile` stack-relative (or unset,
> defaulting to `Dockerfile`) breaks the same way the live repro did, just
> one field over. Also check for a stack-local `.env`: if one exists beside
> the compose file, move its values into CIU's own config/secret mechanisms
> or into a repo-root `.env` — it will no longer be read from its old
> location at all.

This applies to BOTH the native `up` path and the `--shipped` passthrough
(S8.6) — a maintainer's own pre-shipped `docker-compose.yml` gets the same
`--project-directory` treatment as a CIU-rendered `ciu.compose.yml`.

**Note on CIU's OTHER relative paths (S8.1a):** `build.context`/`dockerfile`
are the ONE thing CIU deliberately makes repo-root-relative via
`--project-directory`. Everything else CIU resolves relative to a path
(hostdir `vol-*` directories, `ASK_FILE` secret sources, configfile
schema/template paths) resolves **stack-dir-relative**, not repo-root-
relative — the two conventions genuinely differ within the same stack. See
S8.1a for the full accounting and why.

## 19. Root selection is explicit or derived (S1.1, CIU-54)

**Affected verbs:** the `--host` branches of `render`/`up`/`down`/`health`,
`up --layout`, `layouts`, `host-secrets`, `ssh`.

Historically, these branches used several incompatible root-selection paths:
some read ambient `REPO_ROOT`, some fell back to the current directory, and
some ignored `--root-folder`. That made a remote or listing invocation depend
on how the caller's shell happened to be prepared, and could forward a local
path into a remote command by accident.

All of these sites now use the same resolver. `--root-folder <path>` is an
explicit local selection; otherwise CIU walks upward from `--dir` (or the
current directory) to the nearest directory containing the committed
`ciu.global.defaults.toml.j2` marker. `ciu.env` is export-only and is never
used as an implicit source of truth. If no marker is found, CIU refuses and
the caller must provide the correct root explicitly. See
`docs/DESIGN-GUIDE.md#workspace-and-root-identity`.

> **Migration note.** Scripts that previously depended on an ambient
> `REPO_ROOT` should pass `--root-folder <path>` when their working directory
> is not inside the intended CIU root. Scripts that run inside a checked-out
> root need no environment setup: the marker walk derives the root directly.

### 19a. Vendoring ciu in your own project root — do NOT touch your bootstrap (CIU-254, S1.1b)

A bundle that installs ciu INSIDE its own root (the installer layout: a private
venv under `<root>/current/venv`, your project's
`<root>/stack/ciu.global.defaults.toml.j2`, and the installer's `<root>/stack/ciu`
stub) no longer has to `cd` before invoking it. The CIU root is a DESCENDANT of
whatever cwd the user happens to have, so the upward walk can never reach it;
CIU now reads a **vendored anchor** instead, and that anchor is read by ciu
itself, which is why your launcher and `bootstrap.sh` stay exactly as they are.

What CIU does for that shape (S1.1b): it finds the INSTALL ROOT from
`sys.prefix` — the nearest ancestor holding the installer's atomic `current`
pointer or a `state.json` — and takes the CIU root as that install root itself,
or as its **unique** immediate child carrying `ciu.global.defaults.toml.j2`. So:

- keep exactly ONE CIU root as a direct child of the install root (a second one
  makes the anchor ambiguous and it is deliberately not guessed);
- do not pass `--root-folder` from the wrapper to make this work (it still
  works if you want it, and it always wins); you do not need it;
- do not rely on `sys.argv[0]` or on the stub carrying your root: the stub is
  caller-owned, and CIU never reads a root from it.

If your installer would rather state the root explicitly, write ONE line — the
absolute CIU root — into `<venv>/.ciu-root` (the venv `sys.prefix` names). CIU
prefers that marker over the derivation. Nothing in this repository writes one
today: it is an opt-in, and a marker that is stale, relative, unreadable or
naming a non-root is ignored silently (it never turns a working case into a
refusal), with the refusal naming that it was seen and ignored.

What still refuses, unchanged: a PLAIN installed wheel (no marker, no installer
layout) invoked from a directory with no CIU root above it. That refusal keeps
its exact text so an operator can diagnose it in one step — and it gains one
clause naming the ignored anchor when one was present.

> **Relative `--dir` (CIU-228).** `--dir` resolves against your cwd, once,
> never against `--root-folder`. From `<root>/sub`, `--dir apps/one` names
> `<root>/sub/apps/one`; use `--dir ../apps/one` to reach the root's stack.

---

## 20. Move a hook's secret-shaped `[state]` value onto `persist: "secret"` (S9.4a / S3.4a, CIU-P46, ciu 7.9.0) — BREAKING

**Action needed if your hook currently persists a secret-shaped value into
`[state]`.** The archetype is a Vault bootstrap hook returning
`{"root_token": {"value": …, "persist": "state"}}`, but the rule is general:
any `[state]` key whose last `_`-separated component is `password`, `token`,
`secret`, `api_key`, `credential`, `passphrase`, `private_key` or `key`,
paired with a literal string of 8 or more characters that is not a
`{{ … }}`/`$VAR` reference and contains no `/`.

**Why.** `[state]` lives in the stack's rendered `ciu.toml`: an ordinarily
rendered, ordinarily readable plaintext file that sits **outside every S4
leak-prevention mechanism** — no masking, no post-render leak scan (S4.22),
no 0440 mode (S4.10). A credential there is exposed to anything that can read
the repo. This is F4 from `docs/CIU-V8-TESTING-GATE-PROPOSAL.md`, backported
onto v7 ahead of the full v8 cutover.

**What changed, concretely.**

1. `ciu check` gained a `state-secrets` stage that REFUSES such a key
   (`[S3.4a]`, exit 2), naming the stack and the key and never the value.
   Because `ciu up` runs `ciu check`'s static pipeline automatically
   (S13.4c, CIU-64), this reaches `ciu up` as well as the explicit verb.
2. `persist: "secret"` (S9.4a) is the sanctioned channel. It writes into the
   ordinary per-stack secret store — `<stack>/.ciu/secrets/<name>`, 0440,
   atomic, under the stack's lock — using the exact machinery a directive
   uses. It is for values **no directive could express**; Vault's own
   `operator init` output is the canonical case.
3. S4.16's Vault-token source #3 now reads
   `<vault.stack_path>/.ciu/secrets/root_token` instead of the vault stack's
   `[state].root_token`. **There is no fallback** — the old read path is
   gone, deliberately: a dual read would keep the unsafe copy worth writing
   indefinitely.

**Migration, for a hook that mints the value (the normal case):**

```python
# before
return {"root_token": {"value": token, "persist": "state"}}
# after
return {"root_token": {"value": token, "persist": "secret"}}
```

...and delete `root_token` from the stack's `[state]` table. Nothing else
changes: the name is unchanged, so S4.16 source #3 keeps resolving, and
`ciu secrets list` now shows the value's name with kind `HOOK` and locator
`hook:<script>` (`ciu secrets reset` removes it).

**Migration, for a hook that merely RE-persists an already-declared secret:**
delete the return entry entirely. If `root_token` is declared in the stack's
own secrets table (e.g. a dev-mode `GEN_LOCAL:demo/vault_root_token`), it is
ALREADY materialized safely and `persist: "secret"` for that name is refused
outright as an S4.6 uniqueness collision — one name, one writer. Point
`[vault].token_file` (S4.16 source #2) at that store file instead. CIU's own
`test-repo` fixture is exactly this shape and now does exactly this; see
`test-repo/infra/vault/post_compose_vault.py` and
`test-repo/ciu.global.defaults.toml.j2`.

**Two rules `persist: "secret"` will refuse, worth knowing before you write
the hook:** combining it with `apply_to_config` (that would inject the raw
value into the in-memory config every later template and hook reads,
bypassing S4.21's guard entirely — read it back with `ctx.secret_file(name)`
instead), and a dotted path (a secret name is flat; it IS the compose secret
name and the `/run/secrets/<name>` basename).

**Also new in the same release, same area:**

- `ciu check`'s `vault-presence` stage (`[S13.4d]`) refuses a stack declaring
  `ASK_VAULT`/`GEN_TO_VAULT` with no `topology.services.vault` — previously a
  runtime-only failure, mid-`ciu up`.
- `ciu migrate --check [--root-folder PATH] [--json]` (S13.7) reports stale
  pre-cutover artifacts in a checkout. CIU performs hard cutovers with no
  legacy-compat shims anywhere in its normal code paths; this verb is the one
  place that knows the version history, so a stale artifact is a named
  finding with a remediation instead of a silent break. Run it after any CIU
  upgrade. It exits non-zero on ANY finding; the same rules also run as
  `ciu check`'s `migration` stage, where WARN findings only note.

**Not affected: CIU-38.** Per-service Vault AppRole provisioning stays open
and deferred, and needs none of this: AppRole credentials route through Vault
itself (a hook mints them into Vault with its own `hvac`/HTTP calls; the
consumer reads them back with an ordinary `ASK_VAULT` directive), which
already works today with no new CIU mechanism.

## 21. Rename the per-checkout overlay and pick up `ciu.instance.generated.toml` (S3.1b, ciu-P47, ciu 7.10.0) — BREAKING

**What changed, in one sentence:** the one gitignored per-checkout file became
two, and the one you hand-edit was renamed.

| before (≤ 7.9.0) | after (7.10.0) | who owns it |
|---|---|---|
| `ciu.global.worktree.toml.j2` — your sparse overrides AND CIU's `[ciu.instance.generated]` table | `ciu.global.instance.toml.j2` | **you, after any initial managed selection.** CIU does not rewrite it once ready |
| (same file) | `ciu.instance.generated.toml` | **CIU.** Plain TOML, rewritten in full by every `ciu env generate` |

**Nothing changes for a template.** `{{ ciu.instance.generated.* }}` reads
exactly as before, from the same point in the S3.3 merge chain. This was
weighed against adopting v8's richer `instance.*` binding now and declined on
purpose: the binding name is not part of this change, so no stack template
anywhere needs a single character edited.

**This is a hard cutover.** CIU reads only the new names — there is no
fallback read of `ciu.global.worktree.toml.j2` anywhere, and an existing
checkout's copy of it stops being merged into any render the moment you
upgrade. That is deliberate (no legacy-compat shims in normal code paths), and
`ciu migrate --check` is how you find out rather than being broken silently:

```console
$ ciu migrate --check
[WARN] retired-overlay-file: found 'ciu.global.worktree.toml.j2' at the ciu root — this filename is retired and its content is NO LONGER merged into any render
          fix: move any hand-authored overrides from 'ciu.global.worktree.toml.j2' into 'ciu.global.instance.toml.j2' by hand, then delete 'ciu.global.worktree.toml.j2'. Its CIU-owned [ciu.instance.generated] table needs no hand-copying — `ciu env generate` rewrites those facts into 'ciu.instance.generated.toml'; copy nothing from it.
[ERROR] migration-check: 1 finding(s)
```

**Migration, per checkout, once:**

1. `ciu migrate --check` — or just `ciu up`/`ciu check`, whose `migration`
   stage runs the same rule and notes the finding.
2. Copy your OWN content out of `ciu.global.worktree.toml.j2` into
   `ciu.global.instance.toml.j2`: `[ciu.instance] service_profiles`, a
   `[ciu.instance.shared_infra]` join, `[topology.services.*]` aliases, any
   ordinary sparse global overrides. **Do not copy the
   `[ciu.instance.generated]` table** — it is CIU's, and step 4 regenerates it.
3. `rm ciu.global.worktree.toml.j2`.
4. `ciu env generate` — writes `ciu.instance.generated.toml`.

A checkout with nothing hand-authored in the old file (the common case: it was
created by `ciu env generate` alone) needs only steps 3 and 4, in either order.

**`.gitignore`:** `ciu init`'s canonical set now lists
`ciu.global.instance.toml.j2` and `ciu.instance.generated.toml`, and no longer
lists the retired name. Add both to an existing repo's `.gitignore`;
`ciu migrate --check`'s `gitignore-gaps` rule names them if you forget.
Removing the old pattern is optional hygiene and does not affect detection —
the retired-overlay rule asks the filesystem, not your `.gitignore`.

**`ciu clean --vanilla` now removes four files**, not three: the new generated
file joins `ciu.global.toml`, `ciu.env` and the (renamed) overlay. Both are
artifacts of one `ciu env generate`, so removing one and keeping the other
would leave the workspace in neither state `--vanilla` promises. Plain
`ciu clean` still preserves all four.

**If you parse the identity facts yourself**, §11b's `read_ciu_identity` helper
is simpler now: `ciu.instance.generated.toml` is plain TOML with nothing else
in it, so a whole-file `tomllib.load` is correct — the block-slicing an older
helper had to do (because the surrounding overlay was a Jinja template) is no
longer needed. Copy the current version from §11b; do not just delete the
slicing from your own copy. The published helper now refuses **five**
present-but-unreadable shapes rather than four (the fifth is the table path
being occupied by a non-table — `ciu = "x"`, or
`ciu.instance.generated = "x"`), because a whole-file parse makes those
reachable where the old block-slice did not. A naive
`document.get("ciu", {}).get("instance", {}).get("generated")` chain leaks a
bare `AttributeError` on both.

When collecting CIU diagnostics, preserve the first line of help, usage, and
argument errors at every verb depth: `CIU <version> — Container Infrastructure
Utility`. The top-level `ciu --version` probe is exactly one identity line;
normal command output is unchanged.

Check the installed console entrypoint before selecting a CIU verb:

    ciu --version

It prints `ciu <version>` on stdout, exits 0, and writes nothing to stderr.

## 22. The registered CLI: what a script or agent can rely on (ciu 7.20, CIU-114) — BREAKING

Every verb is registered with `libraries/cli-extended`; `ciu help [verb]` / `ciu <verb> --help` is
generated from that registration and `docs/cli-surface.json` + SPEC S10.8 export it.

| Was | Is | Action |
|---|---|---|
| `-y` | `--yes` | replace in every script (`ciu clean -y` → `ciu clean --yes`) |
| `secrets ... -d PATH`, `up --dir ... -f NAME` | `--dir PATH`, `--file NAME` | replace |
| `-h`, `--prof`, `--hos=…` (prefixes) | `--help`, exact spellings | prefixes are usage errors (exit 2), never a silent fall-through |
| `health [--preflight]` | `status --gate`, `status --preflight` | the gate's verdict is its exit status |
| `profiles`, `layouts` | `show profiles`, `show layouts` (+ `--json`) | read-only listings |
| `ksm build`, `iops-baseline` | `governance ksm`, `governance iops-baseline` | |
| `capabilities` | `schema capabilities` | the allowlist document is unchanged |
| `migration-check` | `migrate --check` | |
| `host-secrets HOST …` | `secrets host HOST …` | |
| bare `ciu env`, `up --check`, `provenance --force`, `graph --format json` | `env print`, `ciu check`, `--ignore-mismatch`, `graph --json` | removed |

- Machine output: `--json` where a verb offers it (`status`, `diagnose`, `check`, `graph`, `resolve`
  (always JSON), `provenance`, `schema capabilities`, `migrate --check`, `show profiles|layouts`,
  `worktree create|ensure|adopt|rm|list|inspect|lease|refork|branches|reap`, `doctor`, `skills`).
- Exit codes: `0` success, `1` runtime failure (an unexpected exception is one `[ERROR]` line;
  `--traceback` shows the stack), `2` usage/configuration refusal, `3` environment/bootstrap (also: a
  source tree that was neither built nor installed has no version), `130` prompt cancelled. `4` and `5`
  are reserved for v8.
- Diagnostics lead with `[ERROR] …`, then the headline and usage; help screens start with the headline.
- `ciu doctor [--check NAME] [--json]` verifies the environment; `ciu skills install|check|list|uninstall`
  manages the agent skills the wheel ships (re-run `install` after every upgrade).
- One selection rule for `--dir` (CIU-246 / CIU-242): **an explicit `--dir` selects that one
  stack on every verb** (`up`, `down`, `clean`, `status`), and is never refused because the active
  profile omits it. The profile governs only invocations that name no path — so the `--dir` that
  started a stack is also the `--dir` that stops it, cleans it and reports it. What may be
  REMOVED is unchanged: teardown is still ownership-filtered (CIU-193).
- Install order: `cli-extended` (a released wheel, published on GitHub Releases only) before `ciu`
  (`--no-index --find-links` or `--no-deps`); `get.py` already hoists it.

## Configure CIU resource limits

Governance can place a stack without adding per-container resource caps.
Memory and CPU controls are unset by default. IOPS controls are also unset:
`read_iops = 0` explicitly opts into baseline-derived capping, while
`write_iops = 0` means no write IOPS cap. `read_bps` and `write_bps` default
to zero (uncapped). Set only the limits this workload needs in its stack's or
global governance table:

```toml
[app.governance]
enabled = true
mem_limit = "4g"          # optional RAM cap
mem_swap_limit = "8g"     # optional combined RAM+swap total
mem_reservation = "1g"    # optional memory.low protection
cpus = "2"                # optional CPU quota
read_iops = 0              # explicit opt-in to baseline-derived read cap
write_iops = 400           # explicit write cap; omit or use 0 for no cap
```

The stack's `[app.governance]` overrides matching values from the global
`[governance]` table. A value authored directly on a Compose service still
wins for that service. An empty string leaves memory, CPU, or read IOPS unset;
`read_iops = 0` has the documented derive meaning only when the key is
explicitly present. The Compose key CIU emits for `mem_swap_limit` is
`memswap_limit`; its value is the combined RAM+swap total, not swap alone.
If the measured read IOPS formula produces zero, CIU refuses to omit the
requested cap; set a positive read value or update the baseline.
See [CONFIG.md](CONFIG.md) for the full configuration guide and
[SPEC S15](SPEC.md#s15--stack-wide-resource-governance-cgroups) for the
normative behavior.

Existing stacks that relied on CIU's previous implicit values must now set
the limits they still want in the global or stack table. Those former values
were `mem_limit = "1g"`, `mem_swap_limit = "17g"`,
`mem_reservation = "256m"`, baseline-derived `read_iops = 0`, and
`write_iops = 400`. CIU does not migrate them into consumer config
automatically.

## 22. Query identities and run a command in one service (CIU-118)

Ask CIU for resolved service data instead of rebuilding a Compose name or
instance id in a script. `ciu resolve` requires JSON output and does not write
rendered files or contact Docker unless `--live` is supplied:

```console
$ ciu resolve --stack tools/test-runner --service test-runner --json
$ ciu resolve --profile test --stack tools/test-runner --service test-runner --json
$ ciu resolve --stack tools/test-runner --live --json
```

The response groups service identities under `resolved.identities`, keyed by
repo-relative stack path and exact Compose service key. Pass `--profile` once
per profile when the exact stack is declared only in an optional profile. The
profiles compose in order, just as they do for `ciu up`; with no explicit
profile, CIU uses the configured or ambient default selection. It includes the
container name, Compose project, network, image, and any configured internal
host and port. `--live` adds current Docker state and health.

Run an exact command in one already-running service:

```console
$ ciu exec --profile test tools/test-runner:test-runner -- python --version
```

`exec` uses exact Compose project/service/network labels, refuses zero or
multiple matches, never starts the service, and returns the command's exit
status. Arguments after `--` are passed without a shell. A declared worktree
exec target also gets the selected-checkout mount proof from S16.7. When both
stdin and stdout are terminals, `ciu exec` allocates a Docker terminal so an
interactive shell works; scripted and piped calls stay non-interactive.

## 23. Run one command in a fresh rendered service (CIU-141)

Use `ciu run` when a command needs the user, mounts, secrets, network, and
cgroup settings already declared for a Compose service, but should get its own
container for one invocation. CIU renders the selected stack and passes the
arguments after `--` exactly as supplied; it does not start `depends_on`
services. The selected service's network must already exist. For a runner
stack on a network owned by the test environment, start that environment first.

```console
$ ciu run --profile test tools/test-runner:test-runner -- pytest -q
$ ciu run tools/lint-runner:lint -- ruff check .
```

With no service after the colon, CIU proceeds only when the selected stack has
one runnable service. An explicit `--name` is used verbatim and must be a valid
Docker name. `--env-name` forwards only the named variable from CIU's
environment; an unset variable stays unset. `--label KEY=VALUE` adds a
non-reserved container label. A typed `--extend FILE` may add per-run resource
limits, supplementary groups, non-colliding mounts, literal environment
entries, labels, or `init`; CIU refuses ambiguous merge collisions and
extension keys outside that allowlist (including `cap_add` and `security_opt`),
and bind sources of `/`, a Docker/containerd/podman socket (or its parent
directory), or anything inside `/etc`, `/proc`, `/var/lib/docker` or
`/var/lib/containerd`. That list is a narrow safety net, not a sandbox: the
extension file is operator-trusted input and other host paths are not refused. A `--name` that is already held by
any container (for example a persistent `test-runner`) is refused before
anything is created and that container is never touched; a name made only of
hex characters is refused because Docker would read it as a container ID.

Preparation normally runs the selected stack's `pre_secrets` and `pre_compose`
hooks. Use `--skip-hooks` only when the caller intentionally does not need
their effects. A detached supervisor MUST pass its own PID with `--owner-pid`
so `ciu run reap` tracks that supervisor's lifetime. Without it CIU records its
parent process, which is the owner only when the parent is the long-lived
controller; behind a short-lived wrapper shell the owner is dead at once and
`ciu run reap --yes` may remove the run 300 seconds after it exits (or once it
has run past the reap age bound). Collect the exit status and remove your own
container well inside that window.

Foreground runs inherit stdout and stderr. CIU allocates a terminal and
forwards stdin only when both stdin and stdout are terminals (a piped
`echo data | ciu run ... -- cat` gets EOF immediately). SIGINT, SIGTERM and
SIGHUP are forwarded to the container (the first one only; later ones are
ignored during the grace period) and, with a terminal, window resizes are
relayed. It writes lifecycle JSONL separately from the command streams when
`--events-fd N` or `--events-file PATH` is supplied; the events report the
inspected container ID, command exit status, and removal result, and
`launched` is emitted only for a container that actually started. If the sink
breaks (for example the observer closed its pipe), CIU reports it once on
stderr and keeps running the command. The event file is created with mode
`0600`.

Preview what a real run would do without starting a container:

```console
$ ciu run --dry-run --json tools/test-runner:test-runner -- pytest -q
```

The preview runs the same read-only checks as a launch (network ownership,
name availability) and fails where the launch would. It is not side-effect
free: stack preparation still runs first (hooks unless `--skip-hooks`, secret
materialisation, rendered files); only the container is not started. It reports the effective
container name (generated when you give none), the `ciu.run.*` runtime labels
(run ID and start time are placeholders), the injected variables
(`CIU_RUN_CONTAINER_NAME`, `CIU_RUN_ID`, `CIU_RUN_CGROUP_PARENT`) and the
forwarded `--env-name` variable names, never values.

For an observer that must inspect the container, detach and keep it after CIU
returns:

```console
$ ciu run --detach --json --name lane-123 tools/test-runner:test-runner -- pytest -q
```

The JSON response contains the exact full container ID and name. Detached
containers are not auto-removed, including commands that exit immediately.
`ciu run reap` first surveys abandoned CIU one-shots; add `--yes` to remove
eligible ones. It requires a dead controller; an exited run is removed (without
force) only 300 seconds after its `State.FinishedAt`, whatever `--older-than`
says, and a running one only once it is older than the bound (one hour by
default). `ciu down` leaves one-shots running. `ciu clean` removes one-shots
owned by the selected checkout and stack; before it removes anything it checks
every selected stack and refuses (also under `--dry-run`) if another or unknown
checkout owns a matching one-shot.

See the [lifecycle rationale](DESIGN-GUIDE.md#why-ciu-run-uses-a-fresh-one-shot-service-container)
and the normative contract in [SPEC S8.9](SPEC.md#s89-one-shot-compose-runs-ciu-run-ciu-141).

## 24. Migrate an outdated generated identity safely (CIU-115 / CIU-119)

CIU reads the old generated format and checks Docker before rewriting it. When
no network or exact `ciu.instance` ownership label carries the old id, CIU
regenerates the file and reports the old-to-new id. If old resources remain,
the read refuses with a `ciu clean --identity <old-id>` remedy so resources do
not become orphaned under an id the checkout no longer knows.

Review and remove only the retired identity's labeled resources, then rerun
identity generation:

```console
$ ciu clean --identity OLD_ID --root-folder /path/to/checkout
$ ciu env generate --root-folder /path/to/checkout
```

`clean --identity` does not load the stale rendered config. When cleanup runs
from a primary checkout for a retired linked checkout, it can require the old
CIU root explicitly:

```console
$ ciu clean --identity OLD_ID --root-folder /path/to/primary-ciu-root \
    --expected-checkout /path/to/old/ciu-root
```

That form requires the exact `ciu.repo-root` label to match the absolute old
CIU root and refuses when the requested identity is the primary root's current
identity. Current-format corruption remains a refusal and is not overwritten
as a migration.

## 25. Resume an interrupted adopt without resetting the checkout (CIU-107)

CIU records the adopted checkout's HEAD before preparing its environment. If
`ensure` resumes after an interruption, it compares the live HEAD with that
recorded target and continues only when they match. If HEAD moved, the command
refuses and preserves the commits. Review the checkout before deciding how to
continue; do not reset it to make the record match.

## 26. Isolate worktree image tags and check explicit container names (CIU-117, CIU-104)

By default, CIU gives project-built image references in a linked Git worktree
the checkout's instance suffix. Pulled images stay unchanged, and the primary
continues using its declared tag. A deployment also checks any explicit
`container_name` against existing containers; CIU proceeds only when Docker's
Compose labels prove that the exact name belongs to this checkout, project,
and service. A different or unknown owner is a refusal before Compose runs.
Before a linked worktree builds, CIU also resolves the primary checkout's
active image map and refuses if the final scoped tag is one that map names.
Change the worktree's declared image tag to remove that collision. A failed
primary render refuses too, since CIU cannot certify an empty map from missing
evidence. If a linked Git checkout has no resolvable CIU root or generated
identity, CIU refuses an unscoped Bake by default; pass `--allow-shared-tag`
only when that build is intentionally meant to use shared tags. See the
[design rationale](DESIGN-GUIDE.md#why-worktree-images-and-explicit-container-names-have-separate-guards-ciu-117-and-ciu-104)
for why image tags and explicit container names use separate checks.

If your v7 project intentionally shares one built image tag across all
checkouts, opt out in the primary checkout's committed configuration:

```toml
[ciu.worktree]
shared_image_tags = true
```

For one Bake invocation, pass `--allow-shared-tag` instead. These options do
not bypass the explicit container-name ownership check; the Bake flag also
explicitly bypasses the primary image-tag collision check. Give worktrees
distinct explicit names when a declared `container_name` would otherwise
collide. If the template derives the name from `deploy.environment_tag`, set
that value to `"$INSTANCE_ID"`.

CIU resolves explicit container-name interpolation with Docker Compose before
checking ownership, using the same files, environment, and active profiles as
the upcoming deployment. A Compose configuration failure refuses before
containers can change. Project image references imported with Compose
`include` or service `extends` refuse linked-worktree image scoping until the
image declarations are present in the rendered file. A fully interpolated
project image reference with no literal repository path or tag separator
also refuses; render enough of the image name in the CIU template for CIU to
append the instance tag safely.

## 27. Enroll a fleetd-only SSH key (CIU-218, S14.7e)

Use `ciu host enroll`'s opt-in restricted mode when a fleetd client needs to
reach the host agent without receiving a general-purpose SSH shell. The mode
requires the installed agent path and authenticated group explicitly; there
is no guessed executable path or group:

```console
$ ciu host enroll <host-name> --forced-command \
    --agent-path <absolute-agent-path> --fleetd-group <fleetd-group>
```

`--agent-path` must be an absolute normalized path containing only ASCII
letters, digits, `.`, `_`, `+`, `-`, and `/`. `--fleetd-group` follows
fleetd's `[A-Za-z0-9][A-Za-z0-9._-]{0,127}` identifier grammar. Both reject
quotes, backslashes, whitespace, controls and shell metacharacters. Add
`--agent-policy <absolute-path>` only when the host agent should use an
explicit policy file; otherwise the agent applies its own policy default.
Restricted mode cannot be combined with `--from`. The public key must be one
bare supported key type on one line; options, malformed/noncanonical base64,
embedded type mismatches and a second line are refused.

Step 1 prints the public key, the target-side enrollment command, and a
target-side `remove-restricted` command. The target entry has exactly this
shape:

```text
restrict,command="<agent-path> forced-command --group <fleetd-group> [--policy <policy-path>]" <type> <base64> <comment> <CIU marker>
```

OpenSSH's `restrict` option disables pty, forwarding and user-rc. CIU installs
only fleetd's fixed `forced-command --group GROUP` argv, with `--policy PATH`
when explicitly supplied. The command is exactly
`<absolute agent path> forced-command --group <group> [--policy PATH]`;
`fleetd/src/fleetd/agent_entry.py::_parser` defines its argument interface.
CIU does not create a wrapper, accept a remote command, or parse one from the
SSH connection. Fleetd's host agent owns the operation grammar over framed
stdin/stdout. Its request grammar is tested in
`fleetd/tests/test_agent_protocol.py::test_validate_request_covers_request_shape_argv_candidate_and_dev_errors`
and `fleetd/tests/test_agent_verbs.py::test_agent_dispatch_returns_admission_documents_for_submit_status_and_cancel`;
the forced-command framing, group binding and unknown-group refusal are tested
in `fleetd/tests/test_agent_server.py::test_forced_command_uses_framed_stdin_stdout_and_transport_group`
and `test_forced_command_refuses_unknown_transport_group_on_wire`.

Step 1 records restricted mode, group, path and optional policy beside the
pending key and prints what step 2 will do. Step 2 still scans and checks the
host fingerprint and pins that identity on every SSH step. For restricted
mode it starts SSH with no remote command, no PTY and empty stdin closed at
EOF; no protocol request bytes are sent. The forced command's agent answers
the truncated-frame condition with one length-prefixed JSON frame. Step 2
accepts empty stderr and exactly one stdout `fleet-host-agent/1` frame with
string `agent_version`, non-empty `error.reason`, `error.exit_code = 3`, and SSH
exit status 3. The JSON object has exactly `schema`, `agent_version` and
`error`; `error` has exactly `exit_code` and `reason`. Duplicate keys, extra
or missing keys, and non-standard JSON constants are refused. That is
the fleetd identity-or-transport error proving login, forced-command execution
and group resolution. A refusal (including unknown group), stderr or plain
shell output, extra/truncated/oversized bytes, no output, timeout or mismatched status
refuses and writes no inventory row. The probe is bounded to 20 seconds and
65,540 combined output bytes. It proves no fleetd operation. Ordinary step 2
continues to run `ciu version`.

The target writer preserves all unrelated `authorized_keys` bytes, including
CRLF, unparseable records and a missing final newline. It uses installer-owned
state in `/var/lib/ciu/enroll-state` (root-owned directory mode `0700`, state
files mode `0600`) to identify the exact line bytes written for each target
user and name, plus the decoded key blob and whether CIU inserted a separator
LF. The comment marker alone does not prove ownership. Rotation and removal
require that the exact recorded line be present exactly once. Any unrecorded
marker or restricted forced-command shape is refused with its line number.
The installer holds `/run/lock/ciu-enroll-authorized-keys.lock` across
authorized-keys reads, checks and writes; ordinary enrollment does not read CIU
ownership state. This lock serializes CIU writers only. The installing root
host must have `/run/lock` and its parent directories available as real,
root-owned directories that are either not writable by group or other users or
protected by the sticky bit, and must be able to create/use the root-owned
mode-`0600` lock file. An ordinary `/run/lock` is mode `1777` — sticky and
world-writable — and is ACCEPTED, because the sticky bit stops another user
from unlinking or replacing a file they do not own; a world-writable directory
WITHOUT the sticky bit is refused. Lock acquisition retries
nonblocking for at most 10 seconds before refusing with the lock path and
recovery advice. Before atomic replacement,
the restricted writer rechecks the original file identity and contents as its
last step before `os.replace`. The target account owns `.ssh` and may edit
`authorized_keys` without taking CIU's lock; an outside write between the
final check and atomic replacement can be lost (a possible lost update). CIU
does not claim to exclude or preserve such an outside write. A restricted add
or rotation records a
prepared transaction before changing `authorized_keys`, then commits state;
retries recover either side by exact hashes. Removal persists its pending
record before replacement.
Re-running is idempotent, and add/remove restores the original bytes even if
the file initially had no final newline.

If the state file is lost, restore a trusted root-owned backup. If none exists,
back up `authorized_keys`, inspect and recover the entry manually, and rerun;
CIU will not infer ownership from a marker or line shape. Equivalent base64
spellings of one key blob are detected in either enrollment order, so a blob
cannot exist in both restricted and unrestricted forms. Without the new
flag, ordinary enrollment keeps its prior output, messages, exit codes and
append behavior, including appending after unparseable lines; its only new
key refusal is a same-type, same-decoded-blob key on a visible CIU restricted
marker or fixed restricted-command-shape line, recorded or not. It names the
line and leaves the file unchanged. Use the printed target-side `remove-restricted` command to remove a
recorded restricted key; it leaves general enrollment keys and every other
line in place.

## 28. Convert an existing compose stack, and run an offline lane (CIU-244, CIU-248)

The full walkthrough — the two SOURCE files, the source-vs-generated table, a
complete three-service example (web + Postgres + a one-shot init hook), the
`[GOVERNANCE]` line, loopback `ports:`, and the `{% if deploy is defined %}`
guard — is [ADOPT-EXISTING-STACK.md](ADOPT-EXISTING-STACK.md). Start there when
you are converting a `docker-compose.yml`; this entry is the pasteable summary.

```bash
# in the converted stack directory
ciu env generate
ciu check --dir .                 # static, side-effect-free
ciu up  --dir . --dry-run         # read the [GOVERNANCE] ... line it prints
ciu up  --dir . --healthcheck
ciu down --dir .
```

Never edit `ciu.toml` / `ciu.compose.yml` (both GENERATED and rewritten on
every render). A directory holding only those is a RENDERED-ONLY stack and
`ciu check` refuses it by name, telling you which source file is missing.

### The offline lane (a CI container with no Docker socket)

A root whose lane only renders, validates and runs unit tests declares it once,
in its own committed config:

```toml
[ciu]
offline = true
```

Then, with **no Docker socket, no `docker` group and no `DOCKER_GID`**:

```bash
ciu env generate                  # works: writes DOCKER_GID as the placeholder "offline"
ciu check                         # validates everything (S2.2 is unchanged)
ciu render                        # byte-identical whether or not a socket exists
```

What is suppressed is the daemon SIDE EFFECT — the network create, the
devcontainer attach and the TLS probe — never the validation: an empty
`DOCKER_NETWORK_INTERNAL` is still the S2.2 hard failure.

Consequences, exactly:

- `DOCKER_GID` is written as `offline`; a value copied out of this checkout
  cannot mount a socket under a wrong group. A verb that STARTS containers
  refuses it (`ciu up` exits 3 naming the remedy).
- `ciu up --dry-run` on any root creates nothing: no network, no TLS probe,
  no hostdir (CIU-227). The pure case, `--render-toml`, writes no runtime state
  at all.
- A project that also needs a host lane keeps the declaration and derives a
  real identity on the host, explicitly:

```bash
ciu env generate --online         # per-invocation flag: never ambient, never a default
```

- A root WITHOUT the declaration keeps today's behaviour: no socket and no
  `docker` group is a hard `DOCKER_GID not found` refusal. The declaration,
  not the environment, is what changes the behaviour, and the witness asserts
  both directions so they cannot collapse.

For the reasoning (why not an ambient variable, why not `CIU_TEST_SUITE`, why
the gid is never derived), see
[DESIGN-GUIDE — Why the offline declaration is a root property](DESIGN-GUIDE.md#why-the-offline-declaration-is-a-root-property-ciu-248).

## 29. Render a named operational mode — `ciu up --mode <name>` (CIU-249)

A **mode** is *which files get rendered* for a stack: a name for one operational
state of the same stack (a one-time `init`, a repeatable `configure`, a reduced
`normal`), declared by the CONSUMER and rendered by ciu. ciu interprets no
domain meaning — the mode's name, its templates and its environment are yours.

**Declare the modes in your root's own committed global config.** They live
under `[deploy]` — the table that already owns named deployment parameter sets
(`[deploy.profiles]` is which stacks run here, `[deploy.layouts]` is which hosts
get which bundles; a mode is which file set a stack renders):

```toml
[deploy]
project_name = "myapp"
environment_tag = "dev"
network_name = "$DOCKER_NETWORK_INTERNAL"
log_level = "INFO"
default_mode = "normal"          # what a bare `ciu up` renders

[deploy.modes.normal]
compose_templates = []           # base template only

[deploy.modes.init]
compose_templates = ["ciu.compose.init.yml.j2"]
env_overrides = { MYAPP_INSTALL_GATE = "1" }
repeat = "refuse"                # one-time: a repeat of this mode REFUSES

[deploy.modes.configure]
compose_templates = ["ciu.compose.configure.yml.j2"]
```

Then, in the STACK's own directory, put the templates the mode names next to
the base `ciu.compose.yml.j2`. They are ordinary Jinja compose templates
rendered with the same guarded context as the base one, and they merge over it
as **real Compose overlays** (`-f` files, the same mechanism CIU already uses
for `.ciu/ciu.compose.overlay.yml`). A mode can also name a plain (non-Jinja)
compose fragment:

```jinja
{# applications/app/ciu.compose.init.yml.j2 — the init-only file set #}
services:
  installer:
    image: {{ app.image_name }}:{{ app.image_tag }}
    environment:
      - MYAPP_URL={{ env.PUBLIC_URL }}
      # the mode's own declared fact is visible to the template:
      - MYAPP_GATE={{ env.MYAPP_INSTALL_GATE }}
    labels:
      - ciu.mode={{ ciu.mode.name }}
```

Run it — the same flag on **both** `ciu up` paths:

```bash
ciu up                              # renders [deploy] default_mode (here: normal)
ciu up --mode init                  # renders the init file set
ciu up --dir applications/app --mode init   # the single-stack path, same mode
ciu up --mode reinstall             # refuses, naming normal / init / configure
```

What each mode changes in the compose invocation:

```bash
# mode "init":   -f ciu.compose.yml -f .ciu/rendered/ciu.compose.init.yml -f .ciu/ciu.compose.overlay.yml
# mode "normal": -f ciu.compose.yml                                     -f .ciu/ciu.compose.overlay.yml
```

The mode's overlays merge **after** the base render and **before** every
CIU-generated fragment, so CIU's secrets, configfile mounts, governance,
ownership labels and gitdir mount always win.

**Three facts to rely on:**

- A mode template is **opt-in per stack**: a selected stack that does not carry
  the named file keeps its base render, and CIU prints one `[CIU-249]` INFO
  line about it. Nothing is silently skipped.
- `env_overrides` are applied to the process environment for that invocation
  only and restored afterwards (`{{ env.MYAPP_INSTALL_GATE }}` above).
- A base template can branch on the mode **today** without `{% include %}`:
  `{% if ciu.mode.name == 'init' %}` (with `ciu.mode.repeat` available too).
  Use `{% if ciu.mode is defined %}` in a template that must also work in a
  root that declares no modes — and note that `ciu.mode` and the mode's
  `env_overrides` reach the stack TOML, compose, configfile and hook renders,
  not the global config render (which necessarily runs before the declaration
  it is reading).

**The mode is a lifecycle fact, not a one-shot flag.** CIU records which mode
a stack last COMPLETED in `<stack>/.ciu/mode-record.json` (a file, not a
container) and acts on it in two ways:

- **It refuses to repeat a finished one-time install.** `repeat = "refuse"` on
the `init` mode means "this must never run again after it succeeded". A second
`ciu up --mode init` on that stack refuses with exit 2, names the completed
mode, its timestamp and the record, and names `ciu down` as the remedy. A mode
declared `"allow"` (the default) is never refused, and neither is a mode that
never completed on that stack — so a failed install is retryable.
- **A mode change owns its residue.** `docker compose up -d` reconciles only the
services the NEW render selects, so the previous mode's one-shot init container
survives it, exited and still pinning the project's named volumes (CIU-3). On a
mode CHANGE, `ciu up` removes exactly those containers — the ones in this stack's
compose project whose service the new render no longer declares — within this
checkout's ownership (the CIU-141/CIU-193 label proof). A `ciu run` one-shot is
never touched, and another checkout's container is reported and left running.

```bash
ciu up --mode init                    # the one-time install; recorded on success
ciu up --mode init                    # REFUSES now: 'init' already COMPLETED … run `ciu down`
ciu up --mode configure               # a DIFFERENT mode: reconciles, no refusal
ciu up                                # renders [deploy] default_mode, and PRINTS the last completed mode
```

**Which flow gets which shape** (the rule the operator decided 2026-12-17:
reconcile is general, a deny exists only for a repeat of a completed
`repeat = "refuse"` mode):

| your flow | what CIU does | why |
|---|---|---|
| `--mode init` on a root whose init ALREADY SUCCEEDED (`repeat = "refuse"`) | REFUSE, naming the completed mode and `ciu down` | a one-time install must never re-run; this is the only genuinely non-repeatable operation |
| `--mode init` → `--mode configure` → bare `up` on ONE root (the wp-aio adoption flow) | RECONCILE | each step is a DIFFERENT mode. Denying would force a full `down --volumes` between steps and destroy the very volume `init` just created — the flow becomes impossible. Reconcile removes the previous mode's one-shots and lets the next step run |
| switching one long-running mode to another on a live root | RECONCILE | the stack keeps running, the new render's services start, the services the new render no longer selects stop. A deny here taxes every deliberate mode change with a full teardown |
| re-running `up` with the SAME mode on an already-running stack | neither — ordinary reconcile | not a mode transition at all; `up` reconciles as it does today, and no new refusal applies |

**Do not expect a mode change to need a teardown.** If CIU denied every mode
change while the stack runs, every `init` → `configure` step would cost a
`ciu down --volumes`: the data `init` created is destroyed before `configure`
can use it, and a long-running stack would go dark for every deliberate switch.
That is the concrete harm the narrow deny avoids.

**Your bare `ciu up` never silently reselects a mode.** It prints the last
completed mode and renders the declared `default_mode` (or no mode at all):
reselecting a completed `refuse` mode would re-run the install the refusal
forbids, and reselecting any other recorded mode would make `up` depend on
state instead of on your config.

**`clean` is still the volume backstop, in any mode.** `ciu down`/`--stop` keep
the mode record (they stop containers; they do not uninstall). `ciu clean` and
`ciu up --reset` remove it together with the stack's volumes and rendered
configuration — because a stack whose data is gone must be installable again.
A mode cannot hide anything from `clean`: a mode is an extra `-f` overlay, so it
changes services but never the compose project, and clean's volume passes key on
exactly that project name (including the CIU-43 labelled pass that catches
named volumes carrying the bare project prefix).

**Reading the declaration is not optional.** A malformed mode table — an
unknown key, a non-`allow`/`refuse` `repeat`, a template name that is absolute
or contains `..`, an `env_overrides` value that is not a string, or a
`default_mode` naming no declared mode — refuses on every render path with an
`[CIU-249]` message, before any Docker work. A mode record that exists and
cannot be read refuses the mode it would protect (remove the file, or run
`ciu clean`, to reset that stack's mode memory).

Why the shape is this shape (and the alternatives rejected):
[DESIGN-GUIDE — why a completed one-time mode is the only refusal](DESIGN-GUIDE.md#why-a-completed-one-time-mode-is-the-only-refusal-ciu-249).
