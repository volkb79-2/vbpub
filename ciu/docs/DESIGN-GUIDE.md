# CIU — Design guide: structured worktree control (WHY)

For adopters and reviewers who want the reasoning behind the machine-readable
surface, not just how to use it. The authoritative normative contract is
[SPEC.md](SPEC.md) (§S16.4, §S16.5); the adoption walkthrough is
[CONSUMERS.md](CONSUMERS.md); the capability list is `ciu schema capabilities`.

## Workspace and root identity

The Git worktree and a CIU root are different scopes. The shared workspace
library derives a six-character lower-case base-36 identity from the canonical
physical checkout path; CIU derives a second identity from each root's
physical path. This prevents two same-named stacks below different roots from
joining one Compose project or network. A collision is a refusal naming both
paths, because choosing one would certify an ambiguous runtime owner.

Worktree lifecycle uses committed `ciu.global.defaults.toml.j2` markers from
the selected base commit. The optional, ignored
`ciu.global.instance.toml.j2` overlay is deliberately not a discovery marker:
it is local state and may not exist in a newly created checkout. Explicit
`create`/`adopt` options can create its initial profile/shared-infrastructure
selection, but the allocation records the rendered bytes first. If setup is
interrupted, `ensure` can restore only that exact missing payload; it refuses
to replace a conflicting file. After the checkout is ready, the overlay is
operator-owned and later edits are left alone. The workspace operation still
prepares all committed roots, while ordinary stack verbs resolve the nearest
root above their invocation directory.

### Global-only roots and stack cleanup

`ciu.global.defaults.toml.j2` is the committed CIU-root marker. The per-stack
`ciu.defaults.toml.j2` marks a native stack; a shipped `docker-compose.yml`
also names a stack, while `ciu.install.override.toml.j2` does not. A root can
therefore own global configuration and an identity without owning a stack.
Keeping it in root discovery preserves the root's lifecycle identity and lets
its global settings remain available. Direct `ciu clean` in that root is a
successful no-op with `[INFO] global-only root: nothing to clean`; only the
stack, container and volume parts are skipped, so `ciu clean --vanilla` still
removes the workspace identity network and then the generated reset files
(the root's identity record is what names that network). A nested CIU
root has its own identity and cleanup, even when its parent root is global-only.

Worktree removal discovers roots from the target checkout's committed tree.
When there are sibling roots, it runs `ciu clean --dry-run` for every sibling
and for the selected root before the first cleanup. Without `--force`, a
nonzero plan refuses removal before any root is cleaned; `--dry-run` shows the
root-plan blockers. A single-root removal keeps `ciu clean`'s existing
stack-level preflight. The root preflight doesn't make later cleanups atomic,
but prevents a known failure in a later root from stranding an earlier root
after a partial teardown.

The schema-v5 record keeps `initial_overlay_pending` separate from the
worktree's lifecycle state. It starts true and is cleared in the same record
write that first publishes `ready`. Root repair can later move a ready record
through `allocating`; if that repair is interrupted, the false marker survives
and a retry does not mistake the repair for unfinished first-time setup. This
is why operator edits and deletions remain intact even across a failed repair.
New schema-v5 and later allocations also record whether CIU created or adopted the
checkout; a legacy ready record keeps an unknown origin during migration. A
network name alone does not prove ownership: CIU records the Docker object id
after verification and labels networks it creates with the instance id. Every
ready `ensure` checks a present network against that id or matching label. If
the network is absent, CIU keeps the last id so a later same-name replacement
cannot erase the evidence. A legacy unlabelled network can be claimed only by
an explicit `--adopt-existing-network`; a conflicting owner label always
refuses.

The CLI accepts `--profile` on create and adopt, and on `ensure` when creating
an absent checkout, so consumers can request the same initial overlay that the
API already supports. For an existing record, `ensure` refuses explicit
overlay options rather than returning success while ignoring them; recovery
reads the saved request, and ready overlays remain operator state.
The profile is written to the selected committed CIU root. The command derives
that root from the current directory or an explicit `--root-folder` that names
the nested root; if no root is selected, overlay and network-claim options
refuse instead of creating an unused overlay at the Git root.
The same root selection is used by follow-on worktree commands. Git worktree
operations remain family-wide, but record lookup must retain the selected
root's offset; sending a nested-root record through the Git root loses its
identity and makes a successful allocation appear missing.

The requested base is resolved to one immutable commit before allocation.
Using that commit for root validation, the shared workspace record, and the
first checkout reset prevents a branch update between those steps from
changing which tree CIU validates. A later commit to `main` does not silently
move an allocation that was already accepted.

An explicit legacy-network claim is available only before CIU has recorded an
object id, so it cannot erase evidence after a same-name replacement.
`worktree up` and direct native or shipped `ciu up` both verify the managed
record and live network before startup. The direct path checks before network
creation or attachment, then checks again after creation so the new object's
id is saved. Full `ciu env generate` uses the same ownership check before it
creates or attaches the network; allocation may pass only after the generated
identity has been checkpointed in its `allocating` record. The shared Compose
runner performs one final check immediately before starting Compose, and
refuses if the managed network disappeared or no longer has ownership proof.
That check is deliberately point-in-time: Compose resolves the configured
network by name after CIU's inspection, and the Docker API offers no atomic way
to hand the inspected object id to Compose. An external Docker actor can still
replace the name in that interval, so CIU does not claim race-free binding.
A Docker permission or execution error is indeterminate and refuses without
being mistaken for an absent network; a genuinely missing Docker executable or
network remains a supported local-only state where the startup path permits it.

The neutral Git-family record keeps a snapshot of CIU's allocation record so a
crash between writing the shared record and the checkout-local record can be
recovered. `ensure` validates the snapshot against the exact checkout,
recorded branch, base commit, and nested-root offset before restoring it. A
ready snapshot clears the initial overlay payload and pending marker: restoring
a lost ready record must not replay the original overlay over later operator
edits or recreate an operator-deleted file. Direct startup refuses when the
shared record proves a checkout is managed but its CIU-local record is
missing; the operator first runs `ciu worktree ensure NAME` to restore the
record. A primary checkout with no managed shared record remains a valid
unmanaged checkout.

Unreadable sibling membership comes from the sibling's committed `HEAD` tree,
not its mutable working-tree marker. Deleting a marker locally therefore
cannot make an uncertain CIU-root sibling disappear from runtime identity
admission. Direct startup repeats family admission as well as checking its own
record and network, so a duplicate or unreadable CIU-root sibling blocks it.

For worktree commands, an explicit `--root-folder` is either the exact CIU
root or the Git-family root. When the family root is selected, the invocation
directory chooses its nearest nested CIU root even if the family root itself
also has a marker. An arbitrary descendant is refused instead of being walked
up to a plausible root.
During allocation, a proven duplicate or ownership conflict is recorded as
`runtime-collision`; inability to read the worktree registry or inspect the
network is recorded as `runtime-verification-failed`. This keeps a tool failure
from being presented as a finding that another instance owns the identity.
An unlabelled replacement with a different saved object id is also unproven,
so it uses `runtime-verification-failed`; a foreign owner label is positive
evidence of a conflict and uses `runtime-collision`. Allocation also refuses
to certify uniqueness when an unreadable sibling record belongs to a CIU root
at this root offset. Listing stays best effort, and a malformed rootless
sibling does not claim a CIU runtime identity.

The one-time `--adopt-existing-network` option asserts ownership of an exact
existing unlabelled Docker object. If the network is absent, there is no object
to claim and CIU refuses the operation.

The CIU record is shared mutable state: lifecycle transitions and lease writes
take the same Git-family lock, then read and update the record under that lock.
This prevents a lease update based on an `allocating` snapshot from restoring
the pending overlay bit or erasing a network id after creation reaches
`ready`. The record writer fsyncs the file before rename and the parent
directory after rename, which makes the checkpoint durable across power loss
where the filesystem supports directory fsync.

The family registry also records generic Git worktrees whose selected base
contains no CIU root. Their ready record has null runtime values because there
is no CIU instance to identify; the reader accepts that exact state only when
the checkout itself has no root marker. Keeping the record format unchanged
lets older CIU versions in the same Git family continue reading it. Registry
scans isolate sibling failures so one stale or corrupt record cannot block an
unrelated checkout; the requested name or path still refuses when its own
record cannot be trusted. Branch cleanup protects unreadable checkouts because
a Git-only removal cannot prove that CIU owns no runtime state.

The aggregate CIU record's `ready` state is a completion claim. CIU keeps it
`allocating` while it discovers committed roots from the allocated checkout's
exact commit, generates their facts, and persists the matching root-entry list
in the shared workspace record. Only then does it write `ready`. If generation
fails, the record remains attributable as `recovery-required`; `ensure` repeats
the missing work. This ordering avoids a false-ready window and lets recovery
repair records written by older code. Discovery uses the allocated commit
rather than resolving a symbolic base such as `main` again, since that name can
move after checkout creation. Repairing a historical `ready` record preserves
its recorded identity and tolerates its network remaining present; sibling
identity collisions are still checked. This lets `ensure` restore generated
facts without first tearing down a stack the record already identifies. v8
already writes generated and host facts plus
the instance file before its linked-worktree record (SPEC-V8 S14.1.1 and
S14.7.1); it has no v7 multi-root aggregate list to persist. For old records
without a fork-point SHA, CIU accepts the neutral record's base commit only if
the checkout still points there. If a new allocation cannot prove its exact
commit, it stays `recovery-required` rather than guessing which roots to
prepare. If a no-fork-point checkout moved or an allocation target cannot be
proven, `ensure` demotes an unverified `ready` record to `recovery-required`
before refusing. The shared record also holds
lease and root-entry metadata, so both writers
re-read and merge under the same Git-family lock; an old lease snapshot cannot
erase newer root evidence.

Root selection is explicit or derived: `--root-folder` wins, then the nearest
marker above `pwd`/`--dir`; a missing marker refuses. Ambient `REPO_ROOT` is an
export for child processes, not a selector. This closes the cross-checkout
leak where a shell sourced from one checkout caused a command in another to
name and clean the wrong runtime.

Generated identity facts have one owner and one path:
`<ciu-root>/ciu.instance.generated.toml`, with
`[ciu.instance.generated].schema_version = 2` and the six required string
facts plus the complete `[ciu.instance.machine]` table. Reads are exact-path
and strict; malformed or wrong-version facts are not replaced by a sibling
file, ambient variables, or legacy `ciu.env`. `ciu.env` remains an export-only
compatibility file for shell consumers.

## Why worktree startup is one declared combined deploy

A worktree's own test environment is committed policy, not an operator's
remembered command. `[ciu.worktree].up` names the profiles CIU starts after
creating the worktree, and `create --up` requests that startup as part of the
same lifecycle operation.

CIU passes all declared profiles to one `ciu up` process. Cross-profile
preflights inspect the whole selected set; dstdns's `db` profile requires the
services in `core` to be selected in the same invocation. Running one deploy
per profile would make `db` fail its preflight even though `core` had just
started. CIU keeps each profile's declared stack order.

This maps to the v8 rule in SPEC-V8 S14.1.6: `[ciu.instances]
default_bundles` supplies a new worktree instance's default bundles, and
`ciu instance init --up` starts the selected bundles after initialization.
See the [consumer declaration and create command](CONSUMERS.md#1-declare-the-config-a-consumer-needs-valid-toml).

## Stop one stack without stopping its neighbors

Profile-mode `ciu down` is project-wide, which is too broad for a helper that
owns one stack inside a project. `ciu down --dir` resolves that stack through
CIU's selected configuration, then filters running containers by the exact
`com.docker.compose.project` label emitted for the stack. The Docker daemon
returns container IDs for that exact project; CIU stops only those IDs and
preserves volumes. A failed Docker query is an error, never an empty result.
When a stack exists only in an optional profile, pass that profile explicitly
so resolution does not substitute the default selection.

A Compose project name or a `{project}-{env}-` name prefix is not ownership:
two checkouts that share deploy tags (a main checkout and its worktrees, when
`environment_tag` is not per-instance) produce the same names. So every
`ciu down` form, like `ciu clean` (CIU-191), stops a candidate only when its
`ciu.instance`/`ciu.repo-root` labels prove it is this checkout's (CIU-193).
The rejected alternative was to refuse `down` in a worktree until the
consumer makes its tags per-instance: that blocks the common case to protect
a rare one, while the labels CIU already stamps answer the question exactly.
The asymmetry for unlabelled containers is deliberate: a primary checkout's
containers carry no labels (S16.9), so the primary keeps stopping them, and a
worktree, which cannot prove an unlabelled container is its own, leaves it
running, names it and says how to stop it by name. Compose's `working_dir`
and `config_files` labels were tried as evidence for a worktree's own
unlabelled containers and dropped after seven review rounds: each round found
a supported layout (nested worktrees and CIU roots, hidden `.git`, a CIU root
below its git toplevel, a shipped stack's deleted override) where the path
heuristic stopped a neighbour or skipped its own, and the labels are Compose
client metadata, not a credential. Failing closed is exact; consumers that
need worktree `down` to be complete use per-instance tags and labelled
(non-shipped) stacks. An untagged config is not filtered because its project
names already derive from the checkout identity. Rejected in review: skipping
the filter when `environment_tag` equals the checkout's instance id (a local
match says nothing about another checkout's literal tag), and refusing in an
unrecorded linked worktree (it blocks stopping its labelled containers).

The v8 interface selects a Realization for `ciu down`; a stack that is meant
to stop independently maps to its own Realization. The v7 path is the scoped
compatibility surface for existing stack-oriented projects.

## Governance resource limits

Enabling CIU governance for cgroup placement must not silently impose
per-container resource limits. Memory and CPU controls are empty by default;
read IOPS is unset by default, and write IOPS defaults to zero (uncapped).
Bandwidth caps also default to zero. CIU emits each resource cap only when
the stack or global config sets it.
`read_iops = 0` is an explicit choice that asks CIU to derive a cap from the
host baseline. This keeps parent-slice policy separate from a workload
author's choice to cap one service. A Compose service's own key still wins.
Memory defaults are recorded in
[D-013](../nyxloom-trove/decisions.md#d-013--governance-memory-settings-are-explicit-only-2026-09-27);
the explicit-only IOPS rule is recorded in
[D-014](../nyxloom-trove/decisions.md#d-014--ciu-resource-caps-require-explicit-config-2026-09-27).
The full contract is in [S15.1–S15.4](SPEC.md#s151--declaration). `ciu init`
puts the complete governance table in the generated global config with
governance disabled and all caps unset, making the supported settings visible
and editable without imposing a policy on new projects.

## Why a versioned, closed JSON surface at all

CIU's worktree lifecycle is an *environment provider* for human tools, IDEs,
test fan-out, and durable automation (nyxloom). Before this milestone an
automation consumer could only:

- parse CIU's **prose** output (fragile: phrasing changes freely);
- infer what CIU can do from its **version number** (SemVer says nothing about
  which capabilities a given build shipped);
- trust a **name or stale record** as if it were a current Git fact (a
  worktree can move, be removed, or sit on a branch it was not created on).

All three are the same failure: an automation boundary that treats *presentation
or inference* as *identity*. The decision D-009 (see `nyxloom-trove/decisions.md`)
replaces them with two explicit contracts:

1. **Structured JSON documents** (`schema_version: 1`) with a closed
   `operation` and closed `status` vocabulary. A consumer can validate the
   shape against the shipped vocabulary instead of string-matching.
2. **A versioned capability allowlist** (`ciu schema capabilities --json`). A consumer
   allowlists the identifiers of the contracts it actually depends on; a CIU
   that does not advertise an identifier cannot be silently trusted to provide
   the feature, and a CIU that does is pinned to the code path that shipped
   with that identifier in the same release.

## Why Git facts are freshly derived, never frozen or guessed

The CIU adapter record (`ciu.worktree-instance.json`) deliberately stores
**no current HEAD** and no derived state that Git already owns (decision
D-003). It stores CIU's compatibility-facing facts: logical name, display name,
branch, Git path, CIU-root offset, allocation time, base reference, lifecycle
state, and runtime identity. The neutral family record at
`<git-common-dir>/.workspace-instances/<workspace-id>.json` owns generic Git
lifecycle, physical identity, and leases; CIU mirrors the lease into its
historical record so existing S16 JSON and lease consumers remain compatible.
Inspection (`ciu worktree inspect`) therefore re-derives current Git facts from
the live `git worktree list` and `git status --porcelain` every time.

This split has one rule: **a mismatch is a refusal, never a repair.** If the
record says branch `feature-x` but Git registers `main`, or the record's
checkout is no longer a registered worktree, CIU refuses with the discrepancy
instead of quietly reporting either value. The alternative — "repairing" the
record or reporting an inferred value — is precisely the silent-wrong-answer
anti-pattern the estate doctrine forbids: an automation consumer that reads a
"branch" from a stale record would run the wrong checkout's tests with a
convincing-looking label on the result.

### Aggregate family records and runtime identity

The worktree root and a CIU root are related but not interchangeable. A Git
family can contain several nested CIU roots, or none, while the family root
itself has no `ciu.global.defaults.toml.j2`. CIU still needs one family record
to own the Git checkout and lifecycle. That aggregate record is `ready` with
`runtime.instance_id` and `runtime.network` both null: no runtime is attached
to the aggregate root. Each discovered nested CIU root is prepared separately
and receives identity facts derived from its own path. `ready` is the
aggregate's completion claim: CIU writes it only after every marker discovered
from the allocated checkout's exact `HEAD` has a readable generated-facts file
and the matching root-entry list is persisted in the shared workspace record.

The order is deliberate. An earlier implementation wrote the CIU `ready`
record after preparing only the selected root, then prepared nested roots and
their shared metadata afterward. A concurrent inspector could observe a false
ready state, and a failure followed by `ensure` could take the generic-root
shortcut and mark the allocation ready without retrying those roots. The
writer now leaves the CIU record `allocating` across all root work, commits
root metadata, and writes `ready` last. A caught failure becomes
`recovery-required`; a hard interruption before the final write leaves a
non-ready state. `ensure` repeats preparation for incomplete records and
validates the recorded root evidence before fast-returning a historical ready
record, repairing records left by the old ordering.

The neutral workspace record also carries mutable lease and adapter metadata.
Root-entry persistence therefore re-reads and updates that record while
holding the Git-family workspace lock, changing only `root_entries`; CIU's
lease-mirror writer uses the same lock and re-reads under it. Atomic file
replacement alone would not serialize these read-modify-write operations and
could silently discard a concurrent lease or opaque metadata field.

Root discovery uses the allocated checkout's recorded commit rather than
re-reading a symbolic base such as `main` in the primary checkout. New CIU
records use their `fork_point_sha`; an adopted record uses its recorded full-SHA
`base_ref` (from schema v6 the frozen SHA is always `base_ref`, and the moving local branch, if any, is the separate `base_branch_ref`, decided once at create and never inferred from the SHA); an older record with only a symbolic base can use the shared
workspace's `base_commit` only while the checkout still points there. A partial
allocation with a saved fork point resumes against that exact commit and keeps
later commits. If a no-fork-point target cannot be confirmed, `ensure` refuses
instead of selecting roots from a later `HEAD`. Resume never runs
`git reset --hard` on an existing checkout. If an older `ready` record cannot
be verified, CIU demotes it before refusing so inspection does not continue to
certify incomplete state. This adds no runtime identity to a generic family
root and requires no record-schema change.

An explicit `ensure --base REF` is a constraint on the existing allocation,
not a request to move it: `REF` must resolve to the saved allocation commit.
An explicit `--worktree-dir` must resolve to the recorded checkout path. When
the first `reset --hard` may have run but the exact resulting commit was not
saved, CIU refuses to repeat it. A pristine `--no-checkout` tree and a tree
whose tracked files were staged for deletion have the same Git status, so
status inspection cannot safely distinguish them during recovery.

The writer already emits this generic shape when the exact root marker is
absent. The old reader then contradicted it by demanding a complete runtime
identity for every `ready` record, so creation appeared successful but later
inspect/list/create calls refused the persisted record. The reader now uses
the same exact-root marker predicate as allocation. A CIU-root record still
requires both runtime strings; a partial pair is always malformed; a marker
lookup error refuses instead of turning uncertainty into “no CIU root.” Only
a truly absent marker path permits the generic shape. If the path exists, its
target must resolve to a regular file: directories, dangling symlinks, and
unreadable entries refuse. This keeps an indeterminate or malformed marker
from silently erasing the runtime identity requirement.

Two alternatives are deliberately rejected. Requiring identity for every
aggregate would make a generic Git workspace impossible to represent and
would prevent discovery of nested roots. Inventing an identity for the family
root would be worse: it would create an unowned runtime identity unrelated to
any CIU configuration. The two-null representation already exists in the
record schema, so this clarifies its constrained meaning without a schema
bump or a fallback identity. The normative rule is [S16.4](SPEC.md#s164--structured-json-documents-d-009);
the inspection example and operator interpretation are in
[CONSUMERS.md](CONSUMERS.md#2-create-a-managed-workspace).

The same refusal applies to `git status` being unreadable: an unknown state is
reported as a refusal (`[S16] could not read git status`), never collapsed into
"clean". And `(detached)` is its own boolean, never folded into "attached" or
"unknown".

## Why `env generate` never trusts ambient identity values (CIU-41)

`ciu.instance.generated.toml` is the machine-identity record every later ciu
command trusts; `ciu.env` is only the shell/export surface, so generation must
be immune to the shell that happens to run it. The
documented convenience pattern — a login shell sourcing a checkout's
`ciu.env` — means an agent's non-interactive shell carries ANOTHER checkout's
`DOCKER_NETWORK_INTERNAL`; the pre-2026-08 generator adopted that ambient
value unconditionally, so a fresh worktree's generate silently pointed the
new instance at the main stack's network (a Mode-B instance becoming Mode-A
with no error anywhere — the masked-default anti-pattern: invisible in every
context where you'd notice, surfacing only in exactly the fresh-worktree run).

The fix extends the S2.7 refined precedence already proven for
`PHYSICAL_REPO_ROOT`: derive from this physical root alone; adopt an ambient
value only when consistent; on mismatch warn naming the ignored value and the
S16.1 remedy. The strict alternative ("ignore ambient outright") was rejected
because consistency-checking keeps deliberate pinning working while still
failing safe, and because the warning text is the teaching moment for
`worktree create --shared-infra` — which is the *supported* mechanism for
reusing another instance's infra (per-service selective join with validation),
not whole-instance network inheritance.

## Why ambient `REPO_ROOT` is never a selector

`dev.resolve_repo_root` and every CIU worktree verb answer a destructive
question: which checkout am I operating on? A login shell may carry another
checkout's `REPO_ROOT`, so treating that variable as a fallback can select a
real but unrelated Git family. CIU therefore derives from the nearest
`ciu.global.defaults.toml.j2` above cwd/`--dir`, or uses an explicit
`--root-folder`; with neither fact it refuses. `REPO_ROOT` is written to child
processes only after that decision. This makes a stale shell export unable to
redirect `list`, `rm`, `clean`, or runtime naming.

## Why identity facts moved into a real, gitignored FILE — not a Jinja global (CIU-60)

The two sections above close the ambient-trust hazard for the values
`env generate` DERIVES and for the resolver that decides WHICH repo a verb
operates on. This one closes it for the facts a TEMPLATE consumes about the
workspace that was already discovered — the last leg of the same question an
operator asked directly: *should the `env` / `ciu.global.defaults.toml.j2`
usage be reconsidered for every `ciu` verb?*

The gap was real and asymmetric. Hooks stopped trusting ambient environment in
S9.3: a hook receives `ctx.instance_id`/`ctx.network` read from THIS
workspace's own record by exact path — `ciu.env` at the time, the
`[ciu.instance.generated]` facts file since CIU-75 (see the section below). Jinja template rendering never got
that treatment — S3.2's `env` context is still raw `os.environ`. So the exact
scenario CIU-41 and CIU-53 were filed over (a login shell that once sourced a
sibling checkout's `ciu.env`, which is a *documented* convenience) renders a
template's `{{ env.PHYSICAL_REPO_ROOT }}` as the OTHER checkout's host path —
silently, into a bind mount, with no error anywhere.

The obvious fix was to inject the facts into the render context as fresh Jinja
globals (`ciu.physical_repo_root` and friends, computed per render). That was
proposed and **rejected**, correctly: it manufactures a variable that appears
from nowhere, backed by no file, that an operator cannot inspect, diff, or
`cat` — the "magically available var" hazard this whole line of work exists to
remove. Trading an ambient value for an invisible one is not a fix; it just
moves where the surprise lives.

What shipped instead reuses a mechanism that was already there, already
gitignored, already merged into every render, and already proven out by CIU-52
for a different field: the per-checkout overlay (then named
`ciu.global.worktree.toml.j2`). `ciu env generate` upserted one CIU-owned table
into it, `[ciu.instance.generated]`, carrying the same six values it just
wrote to `ciu.env`, from the same in-memory tuple. Templates then read them
the way they read every other config value, through the ordinary merge chain,
with no new context-building code anywhere. Three properties fall out of that
choice rather than having to be engineered:

- **Every value is backed by a file.** `cat ciu.instance.generated.toml` shows
  exactly what CIU derived for this checkout. A wrong render is now diffable.
- **The primary checkout is covered for free.** `render_global_chain` reads
  this file unconditionally by exact path, with no S16 instance-record gating,
  so the write side does not gate either — which matters, because the main
  workspace is where the operator was standing when they hit the bug, and a
  worktree-only fix would have left exactly that case broken.
- **`ciu clean` already preserves it** (S3.1b), so the facts survive a
  teardown; a full reset is the explicit `--vanilla` opt-in.

The rendered `ciu.global.toml` was considered as the destination and rejected
on a mechanical fact, not taste: it has no state preservation. Only a stack's
own `ciu.toml` preserves a `[state]` table across re-render (S3.4); the global
rendered file is regenerated whole from its source layers on nearly every
verb, so anything written directly into it that is not re-derived identically
every time is silently lost. `ciu.global.toml.j2` was rejected because it is
committed — writing machine-specific host paths into a tracked file is how one
developer's mount path reaches everybody.

The write was a **surgical text replace of that one table**, not a
`tomllib` parse plus a `tomli_w` dump of the whole file. A full round-trip
would carry every VALUE across correctly and destroy every comment and every
hand-chosen bit of formatting on the way — in a file S3.1b explicitly invites
operators to edit. Owning exactly the bytes between the table's own header and
the next table (minus the trailing comment run that belongs to that next
table) was what let CIU rewrite its facts on every single `env generate`
without ever touching a line a human wrote.

## Why that mechanism was then deleted rather than hardened (ciu-P47)

Everything above is true of the design as it shipped, and the surgical replace
did its job. It was still the wrong shape, for a reason that has nothing to do
with whether the implementation was correct: **it existed only because two
owners shared one file.** A byte-level scan for a table header, a scan for the
next table, and a walk back over the trailing comment run are three chances to
be subtly wrong about a file whose contents CIU does not control — and the
docstring had to carry a known, accepted limit (a line reading exactly
`[ciu.instance.generated]` inside a multi-line string elsewhere in the file
would be mistaken for the header).

ciu-P47 removed the shared ownership instead of hardening the scan. The
CIU-owned facts moved to `ciu.instance.generated.toml`, a file nothing but CIU
ever writes, so the writer became a full-file rewrite with no preservation
logic at all. The operator's own file — renamed
`ciu.global.instance.toml.j2` in the same change, because every checkout is an
instance and not every checkout is a git worktree — no longer has an ongoing
CIU writer. CIU-135 adds one narrow exception: an explicit managed lifecycle
request may publish the initial overlay once, after persisting the exact
payload in the schema-v5 lifecycle record. Resume can restore that payload
only when the file is missing. A differing operator file is never replaced,
and CIU does not check, restore, or rewrite the overlay after the allocation
becomes ready. New overlays use mode `0644` because this is non-secret config
that a container with a different uid may need to read.

The general lesson, which outlives this file pair: when a mechanism exists to
make two owners safe in one place, ask whether the two owners have to be in one
place. Splitting is usually cheaper than the machinery for sharing, and it
converts a property you have to keep proving into one that is true by
construction.

## Why the SECOND record then had to become the ONLY one read (CIU-75)

CIU-60 above left two records of the same six facts: `ciu.env`, which CIU
itself read, and the generated table, which templates read. Written together
from one in-memory tuple, so they agree at birth — and nothing anywhere
noticed when they later disagreed. That is the shape this codebase keeps
finding: not a wrong value, but two places a value can come from and no rule
about which wins.

The v8 proposal's F2 fork settled it in the direction the estate already
argues for — a real file, in this repo root, that you can `cat` — and CIU-75
backported it: **the table is the only record CIU reads instance identity
from**, and `ciu.env` becomes an export nobody inside CIU consults for
identity. `ciu env generate` keeps writing it, unchanged, because a shell
`source`ing it is a legitimate consumer and breaking every one of those on the
same day would be gratuitous.

Two design choices in that cutover are worth the ink, because both look
arbitrary until you try the alternative.

**The reader is a direct parse of CIU's own record, not a config render.**
The obvious implementation is "render the merged chain and read
`ciu.instance.generated`". It fails on its own terms, and the reasons survive
ciu-P47's file split unchanged: six of the twelve call sites read a checkout
that is NOT this process's repo root (a shared-infra reference, a budget
candidate, a reap group) whose committed chain may legitimately be absent or
broken; and the record is merged last, so its own bytes ARE the merged value —
a render could only agree with it.

What DID change is how that "readable with no context at all" property is
obtained. At CIU-75 the facts were a table inside the operator's own Jinja
overlay, so the reader had to *slice* to CIU's own block before parsing — a
Jinja `{% if %}` or a bare `$VAR` an operator wrote elsewhere in that file
would otherwise have broken the identity read, and the consumer helper
published in `docs/CONSUMERS.md` §11b had to do the same slicing for the same
reason. ciu-P47 removed the cause instead of the symptom: the facts live in
`ciu.instance.generated.toml`, which is plain TOML, has no operator content in
it and is not a template, so both readers are now an ordinary whole-file
`tomllib` parse and the slicing is gone from both. See "Why that mechanism was
then deleted rather than hardened" above for why the shared file was split
rather than the slicing hardened.

**Moving the twelve reads was not the cutover — the process environment was.**
The first implementation migrated all twelve call sites, documented the
boundary, and was still wrong end-to-end: STEP 1 of every verb seeded
`os.environ` from `ciu.env` and seeded it *skip-if-present*, so an inherited
value was never displaced. Around 26 internal sites read those keys straight
from ambient, and so does every `$VAR` in a rendered config — the shipped
`network_name = "$DOCKER_NETWORK_INTERNAL"` among them. The documented
convenience of a login shell sourcing a sibling checkout's `ciu.env`
therefore still won a real render, and containers would have joined the
sibling's network: CIU-41's hazard, surviving in the one place a per-site
migration cannot reach. The fix seeds the six facts from the table
**unconditionally** — override, never skip-if-present, because skip-if-present
only helps in the case that does not bite.

That override is a deliberate behaviour break: exporting `INSTANCE_ID` no
longer steers a run. It has to be. "The record is authoritative *unless* your
shell disagrees" is not an authority; it is the two-records problem again with
extra steps. The way to change identity is to change the record —
`ciu env generate`, which still honors a pre-set value when it *agrees* with
what it derives (S2.7's refined precedence), or the table itself.

The lesson generalizes past this feature: **a cutover is complete when the
old source cannot influence the answer, not when every direct read has been
rewritten.** The direct reads were the visible half. The process environment
was the half that carried the bug, and it was invisible to an oracle that
drove the migrated functions directly — and to every other test in the suite,
because `tests/conftest.py` scrubs ambient identity before each one. Proving a
cutover therefore needs an oracle of a different kind from the one that proves
each site: a real verb, a hostile ambient value, and an assertion about what
the render actually saw.

## Why templates see `ciu.*` selection facts but nothing is persisted (CIU-44)

A feature flag like reverse-proxy's "enable the MCP proxy if pwmcp is
deployed" is a fact about the SELECTION, not about the machine — so it
belongs in the render context, computed once per invocation and threaded
unchanged to every template and hook (S3.12). The two rejected alternatives
both fail the same way: writing `CIU_SERVICES_PROFILE` into `ciu.env`
conflicts with S2.7's "generated facts only" rule AND creates a stale-file
authority (generate writes X, operator runs `up --profile Y`, template sees
X); exporting an environment variable re-creates the ambient-inheritance
vector CIU-41 just closed. Outside deployment renders the key is omitted so
references fail loudly — an empty-list default would be a silent wrong answer
wearing a fallback's reputation.

## Why `--dir` gets the facts, and why the selection record is a constraint (CIU-205)

`ciu up --dir` is a deployment render, so it must see the same facts a plain
`ciu up` would compute: it resolves the checkout's default selection through
the same wrapper (`deploy.resolve_profiles`, which reads `[ciu.instance]
service_profiles`) and declares only its own stack, as `ciu dev` does. It
derives the FACTS only. Applying the profile's `compose_profiles` or
`env_overrides` under `--dir` would change which services start for every
existing `--dir` user, and topology overrides are not applied by the
profile-mode per-stack engine render either, so `--dir` and profile mode stay
identical apart from `deployed_stacks`.

The opt-in record answers "may this invocation's selection differ from the
one this checkout was first deployed with?". It is a constraint, never a
source (S3.12 clause 4): the selection still comes from `--profile` or the
instance overlay every time, and the record only refuses a different guarded
subset. Guarding a named subset of profiles, not the whole selection, keeps
legitimate partial runs (`--profile public --profile tools`, restricted
`up`) working while refusing exactly the switch that re-renders the instance
as another type. It lives in the S1.7-ignored `.ciu/`, not in the
operator-owned overlay (CIU must not rewrite it, S3.1b) and not in `ciu.env`
(generated facts only). Rejected: refusing at every `up` with no record
(that blocks the first deploy) and recording in a hook (every consumer
re-implements it, and a hook cannot see a profile-mode `up` before its first
render).

Clearing diverges from SPEC-V8 S9.4.3 on purpose: v8's plain `clean` keeps
`ciu-data/` and therefore keeps the record; v7's unrestricted `clean` removes
the containers, named volumes and `vol-*` data the record protects, so the
record goes with them and `--vanilla` is not needed to reselect. At the v8
cutover the record moves into `ciu.instance.json` `realness.<layout>` and
v8's clean semantics apply.

## Why `clean` removes networks and names what it keeps (CIU-43)

v1's "network removal NOT performed" posture leaked one identity-scoped
network per ephemeral teardown while printing `clean complete` — twice
reproduced live on released versions. The instance-vs-main split follows from
what each checkout IS: an S16 worktree instance is ephemeral by contract, so
unconditional removal of everything carrying its identity is the correct
default and no flag should be needed to ask for it; the main workspace's
network hosts the devcontainer itself, so removal would cut the operator's
own cockpit off — hence keep-with-notice, where the output names the kept
object in plain words AND in the final success line. Endpoints are
disconnect-or-refuse-named (never silently kept), and the post-clean
invariant re-reads Docker STATE rather than trusting command exit codes or
diagnostic text.

Host-directory deletion follows a separate proof boundary. A nonzero
`docker compose down` is not evidence that no service is using the bind mount;
CIU continues only after an exact project-label query succeeds and finds no
containers. An unavailable query is indeterminate and stops cleanup. Before
using the privileged root helper, CIU also refuses symlinked `vol-*` paths and
checks the resolved path remains under the stack directory. This keeps a
cleanup failure recoverable and prevents a path link from widening the
deletion target.

## Why there is no compose project without `-p` (CIU-46 cutover)

The pre-CIU-46 fallback let a config-less shipped stack run under docker's
directory-derived project name. That name is a silent-invention default in
the exact sense this estate forbids: it substitutes "what the cwd happens to
be called" for identity, it is IDENTICAL for every checkout of a repo (so a
second worktree's `up` adopts the first one's containers), and it was a value
CIU itself never learned — clean's S6.4a enumeration could not see it, which
is how shipped stacks' `*_default` networks and label-prefixed volumes
survived a printed `clean complete`. Three shapes were considered:

1. **Enumerate what docker derived** — clean predicts the basename name.
   Rejected: prediction is not knowledge; any divergence between compose's
   normalization and ours silently recreates the leak.
2. **Keep the basename fallback, computed and passed as `-p`** — up/clean
   agree by construction, but the cross-checkout collision class survives.
3. **Derive the name from workspace identity** (`REPO_NAME-INSTANCE_ID-stack`
   from THIS checkout's own generated-facts record, read by exact path) —
   adopted. Unique per
   checkout AND per stack; up and clean call the same function; a checkout
   that cannot produce the name refuses loudly instead of inventing one.

The basename fallback is withdrawn outright rather than deprecated: the
estate rule is derive-read-fail, never invent, and "whatever this directory
is called" is invention. Cost: deployments created before the cutover keep
their old-named objects until migrated once by hand (CONSUMERS.md §11); the
S8.7 migration guard still catches the collision on the next tagged `up`.
The S16.1 shared-infra join refusal fell out as dead code — it existed
because the fallback's name was unknowable, and now nothing is.

## Why bare `hostname:` / `internal_host` defaults are dangerous (CIU-48/CIU-49, §3.6 cockpit-alias-ambiguity)

Docker independently registers **two** network-resolvable DNS aliases for a
container: the compose service KEY (always, automatically — CIU-51, a
separate, v8-scale item this section does NOT eliminate) and whatever value a
`hostname:` line sets. Both are looked up the same way by anything on the
network. When two CIU-deployed instances of the *same stack shape* coexist on
a shared/joined network — the exact `ciu worktree` + `--shared-infra`
scenario S16.1 exists to support — a **bare** value on either axis (a
`hostname:` literally set to the plain service name, or an
`internal_host` config default rendering the plain service name) resolves to
*whichever* instance's container Docker's resolver happens to answer with:
non-deterministic from the caller's perspective, and silent — no error, no
warning, just occasionally the wrong instance's data. This is the §3.6
cockpit-alias-ambiguity hazard (matching the dstdns filing's own term), named
here so a reader can find the same term in `KNOWN_ISSUES_TODO_BACKLOG.md`'s
CIU-48/CIU-49 history.

```
# before — bare, ambiguous once a second instance joins the network
hostname: vault

# after — qualified with the SAME identity facts container_name() already
# uses, unique per (project, environment_tag) pair
hostname: {{ deploy.project_name }}-{{ deploy.environment_tag }}-vault
```

Both `hostname:` (a compose template's own declared value, CIU-48) and
`topology.services.<name>.internal_host` (an application-config default,
CIU-49) are values CIU's render layer already has the qualifying identity
facts (`deploy.project_name`/`deploy.environment_tag`) to derive uniformly —
exactly the facts `container_name()` (`src/ciu/deploy.py:138-151`) already
uses, so qualifying them is not a new derivation, only reusing the existing
one instead of leaving the field bare. **What this does NOT cover:** Compose's
automatic bare service-key alias is a mechanism Compose itself creates with
no documented per-network suppression (CIU-51) — nothing in this package
removes it. Qualifying `hostname:`/`internal_host` closes the two
consumer-controllable value defaults; the service-key alias remains available
regardless (so intra-stack bare-name reachability is not lost), and closing
it fully is out of scope here.

## Why provenance declares vendor images by reference, not digest (CIU-39)

`ciu provenance` compared every running image's OCI revision label against
the commit under test — a check that can never pass for an image ciu never
built. Vendor artifacts (vault, authentik, consul) carry no ciu bake, sat at
`unlabelled`, and pinned all-vendor deployments at `not-verified-no-evidence`
forever; `verified-match` was unreachable live, which blocked assay's
adjudicated-provenance integration (B004). Two shapes were on the table:

1. **Digest pin file** (`image@sha256:...`, verified against RepoDigests) —
   the stronger guarantee, rejected for now: it creates a pin-file
   maintenance surface no consumer has (dstdns pins tags in its service
   registry, not digests), adds `docker inspect` surface, and its failure
   mode (stale pin after a routine upstream bump) would train operators to
   ignore red provenance — a gate that cries wolf protects nothing.
2. **Declared references** — adopted. The declaration says exactly what the
   operator knows: "this exact reference is expected to be third-party."
   Reference equality is checkable from evidence provenance already collects
   (`docker ps`'s image string), so the feature has zero new docker surface —
   compared on Docker-canonical references (registry-host case, implicit
   docker.io/library defaults) so spelling differences cannot defeat pin or
   drift detection. Drift (same canonical name, different reference) is a
   mismatch because the declaration vouches for one artifact; undeclared
   unlabelled images stay `unlabelled` in the document and contribute
   nothing, so a forgotten bake of an own image is never HIDDEN — but be
   precise about the verdict: a pin converts a tree that would have warned
   `not-verified-no-evidence` into a green `verified-match` once no container
   disagrees, exactly as an own-image `match` always has. Only auditable
   config (falsely declaring an own image as vendor) escapes entirely.

A declared image is never judged by the commit label even when it carries
one: an upstream revision belongs to the upstream build. The vocabulary
widening bumps every document to `schema_version: 2`; the seven CIU-20-era
fixtures stay frozen as the schema-1 historical record, and strict consumers
refuse unknown members — fail-closed in both directions.

## Why one envelope and one closed vocabulary for every document

`create`/`ensure`/`adopt`, `inspect`, `list`, and `remove` all speak the
same envelope: `schema_version`, `operation`, `status`, `instance` (the
persisted record), plus `git` where fresh facts apply. There is exactly one
place a consumer must learn the shape, and the closed vocabulary is a single
constant in code (`WORKTREE_JSON_OPERATIONS` / `WORKTREE_JSON_STATUSES`), so a
new value cannot be introduced accidentally.

Removal keeps the same contract under partial failure: CIU captures the
validated pre-state, runs `ciu clean` **then** `git worktree remove` (the
normative order — see SPEC §S16), and only then emits `"status": "removed"`.
A failed clean or failed git removal raises the existing `WorktreeError`,
which names the retained resources; there is never a success document for a
removal that did not happen. This matters because the failure mode is
unrecoverable-by-CIU: once the checkout is gone, so is the rendered config
that told CIU what to clean, and root-owned `vol-*` directories can then only
be removed by hand.

## Why `capabilities` is a separate, sorted, closed allowlist

`worktree.identity.v1`, `worktree.inspect.v1`, `worktree.lifecycle-json.v1`,
`worktree.up.v1`, `worktree.exec-local.v1`, and `worktree.exec-target.v1` are
the identifiers advertised in this release. Each maps to a shipped code path:

- `worktree.identity.v1` — schema-v1 instance records and the create/adopt/
  ensure/add lifecycle;
- `worktree.inspect.v1` — the inspect document and the managed list document;
- `worktree.lifecycle-json.v1` — the lifecycle JSON envelopes;
- `worktree.up.v1` — exact selected-worktree `up` (S16.6);
- `worktree.exec-local.v1` — exact local `exec` (S16.6);
- `worktree.exec-target.v1` — declared container-target `exec` (S16.7).

An identifier is added to `WORKTREE_CAPABILITIES` in the same commit as the
code path it names, or not at all.

## Why enrollment runs in the isolated gate

The enrollment oracle creates a disposable sshd container, writes an
authorized key with the expected owner and modes, checks the host-key
fingerprint, and logs in with that key. The ordinary tester-unified suite has
no host Docker socket. CMRU's `tester-gate --enable-docker` gives this one
registered lane a disposable nested Docker daemon instead of exposing the host
daemon, which would grant root-equivalent host access.

Before starting either container, CMRU verifies the declared host gates slice
and places both the DinD sidecar and the tester-unified container there. The
lane's nested fixtures inherit the sidecar's placement and resource ceiling;
they do not try to name a host systemd slice that the nested daemon cannot
resolve. The in-test preflight requires the exact CMRU DinD endpoint and the
forwarded gates-slice fact. Before invoking the installed Run-Gate CLI,
`run-gate enroll`, CIU compares the installed module bytes and console
entry-point targets with the selected checkout and refuses a stale tester
image. This keeps the gate on the installed wheel while checking the source
files and command mapping used by this lane; it does not claim byte-for-byte
identity for unrelated wheel metadata. Inside tester-unified, this
lane's declared `mode = "host"` means a subprocess in the current tester
container. Run-Gate is a general tool and allows host-mode execution; each
consumer sets its own policy. An operator may invoke a host-mode lane from a
cockpit, in which case the suite runs there. A stable, declared test
environment makes dependencies and resource conditions repeatable. The MDT
cockpit policy requires the devcontainer to drive gates while that environment
hosts the suite; see the
[MDT testing design](../../mdt-cockpit/docs/DESIGN-GUIDE.md#two-environments-two-claims).
This CIU path chooses a stable tester image so package versions and the test
environment are declared.
This lane sets `profile = false` because the tester container's Docker view is
the nested daemon, which cannot inspect the outer tester container in the host
cgroup tree. CMRU still enforces host placement and CPU/memory caps; the lane
does not claim a Run-Gate resource profile from that nested view.

A VM runner is an alternative design for a lane that is configured to execute
inside that guest. The VM isolates guest process, filesystem, kernel, and
daemon state from host containers, but shares physical CPU, memory, and I/O
unless the host reserves those resources. CIU-131's enrollment lane is not
VM-compatible today: its release step uses CMRU's DinD sidecar and requires the
`tcp://localhost:2375` endpoint. Supporting a VM requires a declared VM runner
and a runner-specific endpoint and placement preflight; changing only the
Docker address would not establish the host resource evidence. CIU and CMRU do
not provision a VM in this release flow. The current CIU release path keeps
host placement evidence in the outer tester-gate receipt, separate from the
enrollment assertions.

## Why `up` and `exec` take one exact selected instance

A worktree family has one primary checkout and many linked ones; each linked
checkout is a distinct CIU instance with its own six-character base-36
`INSTANCE_ID`, network, and `REPO_ROOT`, derived from the canonical *physical*
path (S2). Running a command "in the
worktree" from the wrong process environment is therefore the same failure as
the one inspection guards against: the ambient `REPO_ROOT` describes the
PRIMARY checkout, so a naive `cd <worktree> && ciu up` would argue about which
instance is real, and could act on the wrong one.

Both `worktree up` and `worktree exec` therefore build the child environment
from the SELECTED instance's own generated facts, read by exact path, after stripping every CIU identity
key from the ambient environment. The selected value must
agree with the durable record (`REPO_ROOT` = the record's CIU root, and the
record's `INSTANCE_ID`/network) — a mismatch refuses rather than running with
a mixed identity. This is the same "derive or read, never invent" rule as
inspection, applied to where a command executes.

`exec` deliberately never starts anything: it is the *execute-in-this-exact-
place* primitive, not a shortcut for `up`. It requires a `--` separator and
passes argv to `subprocess.run` as a list with no shell, so spaces, globs,
`$()`, semicolons, and leading dashes arrive byte-for-byte at the child and
cannot be interpreted by a shell or misparsed as CIU flags. The child's exit
code is returned exactly — an automation lane that runs a gate command through
`exec` needs that code, not a wrapper's guess.

## Why `ciu run` uses a fresh one-shot service container

The rendered Compose service already owns the runtime facts a command needs:
its image, user, working directory, network, secrets, mounts and cgroup parent.
`ciu run` prepares that service through CIU, then asks Compose to run one
command in a new container under the same project. A caller does not need to
rebuild the service environment or keep a shared runner alive between tasks.

The command always suppresses dependencies and service aliases. CIU stacks
already have an explicit startup order, and creating or attaching another
service during a one-shot would change that lifecycle. The declared network
must exist before `ciu run`; this makes a missing or foreign network a refusal
instead of a hidden network-creation side effect.

Foreground execution uses `docker compose run --name N` without `--rm`.
Compose streams the command correctly and keeps even an immediate exit
inspectable. CIU polls the exact supplied name, emits the full inspected ID,
checks the inspected exit status, and then removes that exact container. A
detached run emits the inspected ID as JSON and leaves cleanup to its caller.
This preserves an observer's chance to attach and avoids an auto-remove race.
CIU forwards SIGINT and SIGTERM to the named container because Compose's
foreground run does not forward them itself.

The observer can attach after the launch event, but v1 has no first-instruction
readiness barrier. A barrier would require changing the container entrypoint
and would constrain images that do not contain a shell. If measured gate
evidence shows that early work is missed, add a separately designed barrier;
the v1 run contract makes no claim that sampling begins before the command's
first instruction.

CIU gives every one-shot ownership labels so a dead controller can be
recovered with `ciu run reap`. The reaper combines Compose's project and
one-off labels with CIU's run marker, then checks the exact container's root,
stack, and owner process identity before removing its full ID. `ciu down`
preserves these one-shots. `ciu clean` uses `down --remove-orphans`, so it
removes this checkout's own runs and refuses before teardown if a matching
one-shot belongs to another or unknown checkout.

The per-run extension is a narrow YAML fragment, not an alternate service
definition. CIU validates its keys and rejects mount-target or append-field
collisions before Compose runs. Compose appends `group_add`; other accepted
settings merge by their normal Compose rules. `cap_add` and `security_opt` are
not accepted at all, and a bind source of `/`, of a container-daemon socket
(or its parent directory), or inside `/etc`, `/proc`, `/var/lib/docker` or
`/var/lib/containerd` (also through a symlink) is refused: a per-run fragment
should not casually widen the container's privileges or hand it the daemon.
This is a safety net against the common mistakes, not a sandbox; the extension
file is operator-trusted and symlinks resolve in the controller's own mount
namespace only. That explicit boundary lets a
gate add measured resource limits and a read-only observer mount while leaving
the rendered service authoritative.

The cleanup rule is deliberately one-directional. A name collision is detected
before anything is created and is a refusal, not something CIU "fixes": a fixed
`--name` such as a persistent `test-runner` must never be removed because a
second launch used the same name. Once CIU has created a container, it removes
only by full ID and only after proving the container carries this run's
`ciu.run.id` label; Compose failures, mismatched IDs and unstarted containers
are cleaned up through that label query, never through the name.

## Why worktree startup is one declared, combined deploy

A worktree's test environment is project policy: every new linked checkout of
that project needs the same set of stacks. CIU reads `[ciu.worktree].up` from
the selected checkout and starts those profiles together in one `ciu up`
process. Running one process per profile would split static preflight from the
selection it must validate; for example, a database profile can require the
core profile in the same invocation. `create --up` is only a convenience over
`worktree create` followed by `worktree up`: if startup fails, the durable
checkout remains available for inspection and retry.

The single-stack and profile modes share `--deploy` and `--healthcheck` via one
parser parent. The `--dir` health gate runs after the selected stack starts and
is skipped on dry-run because no live stack was started. Profile mode keeps its
phase-by-phase health ordering. Single-stack mode keeps its existing validation
pipeline; `--check` remains a profile-mode action.

## Why reporting and dry-run paths do not run live hooks

`ciu show profiles` reports the declared profiles, so it renders the shared config
in memory and never writes `ciu.global.toml`. `--dry-run` is not a general
read-only mode: it still runs the pre-deploy preparation steps and pre-hooks.
The live `post_compose` hook is different because it can provision accounts or
change an external service even when Compose itself was skipped. CIU therefore
skips that hook unless its source has the literal module-level declaration
`DRY_RUN_SAFE = True`. CIU checks this with Python's AST and skips before
importing an unsafe hook, so import-time side effects are skipped too. This is
an explicit hook-author contract, not an inference from a function name or
its return value.

## Why the defaults lock hook NAMES (CIU-226)

A stack's hook lists are read from the merged config, so a site override that
writes `[<root>.hooks] pre_secrets = []` removes the shipped validator, and
nothing reports it: the validator's own `validate_config` runs *inside* the
hook the override removed. The stack cannot defend itself, so the defence has
to come from somewhere the override is not replacing. The defaults name, per
hook point, the hooks an override may not drop (`[<root>.required_hooks]`),
and `ciu check` refuses a merged config that no longer declares one — naming
the hook and the point rather than "a required hook is missing".

Three shapes were weighed.

1. **A lock marker on the hook entry itself** (a table per hook instead of a
   bare path). Rejected: it makes the hook *list* un-replaceable, so a site
   could never append its own hook, and it invents marker syntax that S9
   otherwise does not have.
2. **List CONCATENATION in S3.3** for hook lists only. Rejected: it changes
   the merge contract every other list in the tree already relies on, to
   solve one table's problem, and it would silently make "remove" impossible
   everywhere a list is merged. Restating the entry is a visible, local
   answer instead.
3. **Names per point, in a sibling table of `[<root>.hooks]`** (chosen). A
   sibling table rather than a key inside the hooks table, because
   `hooks_runner` iterates that table's point→list values and a mapping among
   them would be indistinguishable to a reader. Because S3.3 replaces a list
   wholesale, an appending override must restate the shipped entry — and the
   restated entry satisfies the requirement, so `APPEND` stays available
   while `DROP` becomes a refusal.

Two placements follow from where the fact lives, not from convenience.
Whether a required hook is still *declared* is a merged-config fact, so it is
judged by a dedicated static stage (`hooks-required`) in `ciu check`, which
`ciu up` already runs as its preflight (CIU-64/S13.4c) — not by a second
implementation inside `engine.main_execution`, which would then have to be
kept in agreement with the first. That stage runs **before any hook module is
imported**: folded into `hooks-load`, a dropped declaration would be reported
by the same stage that reports import failures — the `--json` envelope could
not tell "the declaration was dropped" from "the file is broken" — and the
requirement is never observable to the loader at all, because it walks only
the hooks that ARE declared. The table's *shape*
(unknown point, non-list, duplicate name) is instead validated at engine
Step 5 beside CIU-215's table, so a malformed declaration refuses on every
checkout, while the stage reads it defensively and never invents a second
finding for it.

**Stated boundary.** The requirement is read from the **merged** config, at
exactly the site the deploy path reads its hook lists, so the check and the
runtime cannot disagree. The consequence is deliberate: a site override that
declares `[<root>.required_hooks]` participates in that merge, so it can also
loosen the requirement it is itself subject to. Reading the requirement from
the un-merged defaults would need a second render of
`ciu.defaults.toml.j2`, and the two renders could then disagree about which
hooks exist — the failure mode this table is meant to prevent. A site that
edits the declaration is therefore editing policy on purpose, not silently
dropping a hook.

## Why CIU owns service identity queries

Names such as Compose project, container, network, internal host, and port are
facts CIU resolves from the selected config and identity record. Consumers
that rebuild those formulas can silently select another instance after an
identity change. `ciu resolve --json` returns those facts grouped by exact
stack path and Compose service key, in a shape aligned with v8's
`resolved.identities`; `--live` adds Docker state. Repeated `--profile`
options select the same profile composition as `ciu up`, so an exact stack
that belongs only to an optional profile can be resolved without silently
falling back to the default selection. `ciu exec` uses the same resolution,
requires exactly one already-running container, and passes argv without a
shell. It never starts a missing service. When both stdin and stdout are
terminals, it requests Docker's interactive terminal; scripted calls remain
non-interactive. A declared exec target retains the worktree-mount proof for
consumers that need it.

## Why identity migration checks Docker before rewriting

An outdated generated identity is CIU-owned state and can be derived again,
but its old id may still own labeled Docker resources. Rewriting first would
orphan them under an id the checkout no longer knows. CIU checks the old
network and exact ownership labels first; if any remain it refuses and names
`ciu clean --identity <old-id>`, which removes resources for that id using
labels. Corrupt current-format data remains a refusal because it is not a
format-only migration.

An interrupted `worktree adopt` has the opposite risk: the checkout belongs to
the operator, and a retry cannot assume it is still at the original HEAD. CIU
records the target HEAD and resumes only if HEAD still matches. If it moved,
the commit is preserved and the operator must review the checkout before
adopting again.

## Why container targets are declared aliases, not arbitrary services

`exec --target` lets an automation lane run a command *inside* the stack's
tester container. The dangerous alternative is "pick any service by name" —
an arbitrary service-selection escape hatch where a consumer could reach a
container that was never meant to be an execution boundary. CIU therefore
requires the target to be **declared** in the instance's own global config
(`[ciu.worktree.exec_targets.<alias>]`) with exactly four keys (`stack`,
`service`, `workdir`, `requires_worktree_mount`) — no arbitrary selection, no
invented defaults. The alias is a Git-safe single component, and an unknown
key or malformed value refuses before Docker is ever touched.

Selection is by the **exact** compose project/service/network identity of the
selected instance (derived with the existing naming rule and the instance's
own `DOCKER_NETWORK_INTERNAL`), and exactly one already-running container must
match. `up` is never started implicitly: a missing container is a refusal, not
an invitation to create one.

## Why the worktree-mount proof exists, and why it reads Docker's output

A container that looks like the right project/service could still be the
WRONG checkout — the primary worktree mounted while a linked worktree is
selected, or a sibling's container on a different network. By default
(`requires_worktree_mount = true`), CIU proves the container has a bind mount
whose host source is the selected Git worktree's **physical** path at a path
containing the declared `workdir` before running anything.

The proof reads only Docker's own `inspect` output, never a local filesystem
predicate on a path belonging to the other namespace. The host-side `Source`
is compared against the physical translation of the record's Git path (via
`to_physical_path` with the target's own REPO_ROOT/PHYSICAL_REPO_ROOT), and
the container-side `Destination` against the declared container `workdir` —
each value is compared in the namespace it belongs to. This is the estate's
namespace-translation rule applied to containers: an `is_file()` on a
container→host translation would ask the wrong kernel, exactly the CIU-15 /
dstdns class of incident the doctrine records. `requires_worktree_mount =
false` is the explicit opt-out for a deliberate non-source utility container;
it never weakens project/service/network uniqueness.

## Why worktree images and explicit container names have separate guards (CIU-117 and CIU-104)

CIU can isolate an image reference because it sees both the rendered
`build:` declaration and the Git worktree identity. It appends that instance
id only to project-built references, including other services in the same
Compose model that consume the reference. Pulled images stay unchanged, and
the primary keeps its declared tag. `ciu bake` uses Buildx's resolved plan so
target aliases and multiple tags are preserved. Before a linked build proceeds,
CIU resolves the primary checkout's image map and refuses a final tag that the
primary names; a failed primary render is not treated as an empty map. This
closes the remaining collision case where the primary deliberately uses the
linked checkout's derived tag. This is a v7 compatibility feature for existing
templates; `shared_image_tags` and
`--allow-shared-tag` intentionally retain the old shared-tag behavior when
requested. If a linked Git checkout has no CIU root and generated identity,
the default is refusal: without that fact CIU cannot derive an isolated tag.
The explicit Bake flag remains the one-invocation escape hatch for operators
who deliberately choose shared tags.

Container names need a different check. A fixed explicit name can bypass the
instance-specific Compose project and point two checkouts at one live
container. Before `up`, CIU compares exact names and accepts an existing
container only when its Compose project, service, and checkout labels prove
that it belongs to this checkout. Host and container checkout paths may be
two known aliases for the same root. Missing or contradictory evidence is an
unknown owner, so CIU refuses before Compose runs. This check belongs at
deployment time because worktree allocation does not yet know which selected
stack will start. See [the normative rules](SPEC.md#s88-explicit-container-name-ownership-preflight-ciu-104)
and [the consumer steps](CONSUMERS.md#26-isolate-worktree-image-tags-and-check-explicit-container-names-ciu-117-ciu-104).

## Why `ASK_HOST` copies a per-user file into the stack store (CIU-206)

Operator credentials (a live mailbox, a DNS-provider account) are shared by
every checkout and must not live in a checkout, in the cockpit environment
(every agent subprocess inherits it, and `ASK_EXTERNAL` lets env overwrite its
cache) or in a tracked file. `ASK_HOST:<entry>` reads one per-user file and
nothing else. It is a seventh directive under S4.7's `VERB_PROVIDER` rule
rather than a new mode of an existing one, because each existing directive's
contract would change: `ASK_EXTERNAL`'s env-first order is relied on by
consumers, and `ASK_FILE`'s in-place reference is its point.

The value is delivered as a copy into the per-stack store, rewritten every
run. That is the Docker boundary: S1.4 translates only paths under
`REPO_ROOT` to `PHYSICAL_REPO_ROOT`, so a host file referenced in place would
reach the daemon unchanged, as a path that does not exist on the host when the
cockpit is a devcontainer. The copy is a cache, never a source, so it cannot
drift into a second authoritative value. Rejected: (1) an `ASK_FILE` pattern
for a host file, which works only where the cockpit and daemon paths are
identical and cannot be verified from the cockpit (CIU-15); (2) extending
S14.3a host secrets, whose store is inside the checkout and which are SSH
bootstrap material, never delivered to stacks; (3) a host store under
`/var/lib`, which needs root and a mount that the cockpit does not have.
SPEC-V8 S10.6.1 keeps one store per instance and has the same gap; the v8
spelling of this source is open, only the directive name would be lost.

## Why a mode is WHICH FILES GET RENDERED, and not a compose profile (CIU-249)

**The decision (operator, 2026-12-16).** A *mode* is which files get rendered,
and `--mode` **absorbs** the `--extend` mechanism's shape (one extra compose
file merged onto the stack) rather than sitting beside it as a second mechanism.

Four alternatives were available and all four were rejected:

| alternative | why not |
|---|---|
| Docker Compose `profiles:` | the entry forbids it: compose's service-level profiles are unrelated to ciu's `[deploy.profiles]`, and they carry **no ordering and no postcondition** — which is exactly what a one-time install step needs. |
| `{% include %}` in one base template | `render_compose` builds its Jinja `Environment` **with no loader**, so `{% include %}` raises `TypeError: no loader for this environment specified`. Requiring it would have forced a Jinja-loader package into a mode package; ciu's own sanctioned in-template gate is `{% if %}` + a documented context value, and S7.12 gives templates `ciu.mode` for exactly that. |
| a second `--extend`-style flag for `ciu up` | two mechanisms that both merge a compose file is the defect, not the fix: `--extend` remains a `ciu run` one-shot concept (a file merged onto a fresh container), and a stack render is a different axis. Modes reuse `compose_file_args`'s one merge mechanism. |
| a per-stack `[<root>.modes]` table | one `--mode` flag must mean one thing for every selected stack, so the declaration has to be root-wide. A per-stack table would let two stacks disagree about what `init` names. |

**Why the spelling is `[deploy.modes.<name>]`.** `[deploy]` is already the
table of *named sets of deployment parameters*: `[deploy.profiles.<name>]`
(which stacks run on this host, S7.4) and `[deploy.layouts.<name>]` (which
hosts get which bundles, S7.5c). A mode is the third such set — which file set
a stack renders — so it belongs in the same place, is validated by the same
`validate_declared_features` pass, and reads naturally beside `--profile` on
the command line. `[deploy.profiles]` itself is untouched: a profile selects a
deployment scope, a mode selects a file set. They are different axes and S7.4's
"distinct concepts, documented side-by-side" rule is what keeps them apart.

**Why the mode's overlays merge BEFORE CIU's generated fragments.** A Compose
overlay's own keys win over the files before it. The mode is the consumer's
file set; `.ciu/ciu.compose.overlay.yml` is CIU's machine-derived wiring
(secret-store and configfile paths that embed `PHYSICAL_REPO_ROOT`,
governance injection, ownership labels, the gitdir mount). Putting the
consumer's overlay last would let a mode template silently override a
materialized secret mount — the exact class of "the render says one thing, the
container does another" defect `compose_file_args` exists to prevent. The
order is stated as a contract in S8.1 because it is load-bearing, not cosmetic.

**Why resolution is root-wide and happens in the engine, early.** It sits
immediately after the global render and before the selection record,
`ensure_workspace_network` and every Docker mutation: an unknown mode name is a
config refusal (exit 2) naming every declared mode, never a stack that starts
and then fails. `--mode` on an action that renders no compose, or together with
`--shipped`, is refused rather than accepted and ignored — a flag that
silently does nothing is a masked default, not a safety net.

**Why a mode template is opt-in PER STACK.** A root-wide mode names a file that
some selected stacks may legitimately not have (a database stack has no
installer). Silently skipping those would make `--mode init` do nothing on some
stacks with no trace; refusing outright would make the mode unusable in a
mixed root. The middle is the honest one: the stack keeps its base render and
CIU prints one `[CIU-249]` line naming the stack and the missing file.

**What carve (a) deliberately did not build (and carve (b)/(c) did).** The
declaration shipped first, with `repeat` validated and readable but unenforced.
Mode memory in `.ciu` (carve (b)) is what makes `--mode init` on an already-installed
volume refuse; residue removal on a transition (carve (c)) is what removes an
init-only container after a switch back to `normal` — the `up` path still passes
no `--remove-orphans`, because CIU does the removal itself under an ownership
proof. The rule those two carves settled (reconcile general, deny narrow) is
the next section.

## Why a completed one-time mode is the only refusal (CIU-249)

**The decision (operator, 2026-12-17).** RECONCILE is the general rule for a
mode change; a DENY applies ONLY to a repeat of an already-completed
`repeat = "refuse"` mode. Two candidate rules were on the table, and the
asymmetric one won:

| candidate rule | verdict |
|---|---|
| **(c-i)** `up` refuses whenever the stack is running, so a mode change requires `ciu down` first | REJECTED as a general rule. It buys nothing (c-ii) does not: (c-ii) can stop everything a deny would stop on a CHANGE, without making a mode change require a teardown. What it costs is concrete — every mode change becomes a full stack teardown, and with `--volumes` the data goes too. The adoption flow `--mode init` → `--mode configure` → `up` would be impossible: `init`'s volume would have to be destroyed before `configure` could run. It survives only where "repeating this at all is the error" — a completed one-time install |
| **(c-ii)** `up` stops the containers the new render no longer SELECTS | ADOPTED, generally. It is a SUPERSET of the deny on a change, and it keeps the stack (and its volumes) alive across a deliberate switch |

**Why the narrow deny is still needed.** A one-time install is genuinely
non-repeatable: re-running it re-applies migrations, re-seeds a database and
re-generates credentials against data that already exists. `wp-aio`'s contract
says it verbatim — `--mode init` "must exit cleanly and must NEVER re-install" —
and a refusal with `ciu down` as the remedy is the only mechanism that makes
that contract hold against an operator who typed the flag again. The fact must
therefore outlive the containers: it is a ``.ciu`` FILE per stack, not a
container (a container is residue, and the whole point of carve (c) is that
residue disappears), and it survives ``ciu down`` because a stuck container is
not an uninstall. It is removed by ``clean``/``--reset``, which DO uninstall —
otherwise the refusal would block the legitimate case it was written for
("I cleaned this stack's data, install it again").

**Why the precondition is the conjunction of two things.** POLICY lives in the
consumer's declaration (``repeat``), FACT lives in the stack's record. Keeping
them apart is what makes each one independently reviewable: relaxing a mode to
``repeat = "allow"`` stops the refusal immediately with no state to migrate, and
a mode that never SUCCEEDED on a given stack is never refused even when declared
``refuse``. A record that exists and cannot be read is INDETERMINATE, so the
refusal refuses rather than reading an unreadable file as "never ran" — that
fold would silently re-enable the install (the absence-for-emptiness anti-pattern).

**Why a bare ``up`` reports and does not reselect.** The alternatives were
"bare ``up`` selects the recorded mode" (rejected: it silently re-runs a
completed one-time install, exactly the thing the refusal forbids, and it makes
an unrelated ``up`` depend on remote state) and "bare ``up`` ignores the record"
(rejected: the operator then has no way to know which mode the stack is in).
Reporting is the middle: the deterministic render stays the consumer's declared
``default_mode``, and the record is visible context.

**Why the transition REUSES CIU-141/CIU-193 instead of a new rule.** The
removal is a destructive pass over containers a project name selects, and
checkouts that share deploy tags (CIU-104) legitimately see each other's
containers under that name. A second ownership rule would drift from
``clean``'s; sharing the label proof means the transition and the teardown
answer "is this mine?" identically. The asymmetry is deliberate: what the
transition cannot prove it LEAVES and reports (shared tags make that state
ordinary, so refusing the ``up`` over it would be a superset refusal that blocks
the case the guard was written for), while what ``clean`` cannot prove it
REFUSES, because ``clean`` deletes volumes and the wrong answer there is
destructive. Everything a transition cannot even READ is indeterminate and
refuses the run: a transition that cannot say what it left behind must not
claim it reconciled.

**Why `clean` must stay mode-agnostic, and it is a requirement both ways.**
NEGATIVE: the transition must not make anything ``clean`` can see invisible to
it — a mode's own services carry the S16.9 ownership labels (CIU-252), so
``_owner_verdict`` attributes them instead of refusing them. POSITIVE: ``clean``
stays the BACKSTOP — with no transition ever run, ``clean`` alone still removes
a mode's volumes, because a mode is an ``-f`` overlay and cannot move the
compose project name its volume passes key on. If the transition became the
only path that removed residue, an upgraded or never-transitioned stack would
leak volumes forever.

**A measured residue fact, and what it changed.** wp-aio measured on
2026-12-16 (before 7.29.0) that after ``init`` -> ``configure`` -> ``up`` two
exited one-shot containers survived and ``ciu down`` could not remove them at
all. Re-measured on this package's base: the residue is ONE exited compose
service container (``wp-aio-cgt2xh-cli-init``, service ``wp-cli-init``,
``com.docker.compose.oneoff=False``, created by the mode overlay
``.ciu/rendered/ciu.compose.init.yml``), and it carries NO ``ciu.instance`` /
``ciu.repo-root`` labels because it predates CIU-252 — which is why ``down``'s
label proof refused it. Newly created mode services DO carry the labels
(CIU-252), so ``down`` can now stop them; the transition removes the container
rather than merely stopping it, which is what releases the volumes.

## Rejected alternatives

- **SemVer-based feature inference** — rejected: a version bump carries no
  per-capability signal, and consumers would parse version strings (the same
  string-matching fragility as prose). Capability identifiers are the
  allowlist primitive instead (D-009).
- **Freezing HEAD in the instance record** — rejected (D-003): the record is
  durable identity, not a cache; a frozen HEAD goes stale the moment the
  branch moves and would then be a *wrong* answer wearing a *durable* label.
- **A single unbounded JSON blob with whatever keys happen to exist** —
  rejected: closed vocabulary + a fixed schema version is what lets a
  consumer fail fast on an unexpected shape instead of silently ignoring
  unknown fields.
- **Shell-form exec (`sh -c "..."`)** — rejected: a shell rewrites argv
  (spaces, globs, `$()`, `;`), so an automation lane could not trust that
  what it asked to run is what ran. A list argv with no shell and a mandatory
  `--` is the only faithful form.
- **Arbitrary service-name target selection** — rejected: a consumer could
  reach a container never intended as an execution boundary. Declared aliases
  with a closed key set are the only surface (D-007).

## Why the implementation gate is Assay-backed (S18)

**Why internal gates use selected-worktree source, while external gates use a
vendored artifact.** CIU, cmru, and nyxloom live beside Assay in the same
reviewed git tree. Their run-gate lanes therefore omit `assay_command` and
`pins`; run-gate installs the selected worktree's `assay/` source with no
dependency resolution, and the verdict records the runtime version and source
commit. This removes the recurring stale-copy failure without consulting an
ambient image install. A separate repository has no such source identity, so
it retains the immutable `.pyz` + `.sha256` boundary and verifies it before
the lane. Baking Assay into `tester-unified` remains wrong for both: an image
rebuild would silently change every consumer at once.

**Why the full R0-R3 ladder with `repository-minus-unsafe-symlinks`.** The
gate's R0 command remains the full suite and its R1 half (the old
`nyxloom.coverage_gate` changed-line floor) exists so a changed
executable line can never ship uncovered — and pragma-excluded lines are
invisible to `--cov-fail-under=100`, so only a *diff-aware* judgment can
enforce "no pragma on changed code". Assay's R1 reproduces exactly that
floor and adds a verifiable verdict. R2 and R3 then exercise the same selected
source with native mutation and an import-break canary, so coverage, mutation,
and known-bad rejection cannot drift into separate unjudged commands. R2 also
enables Assay's liveness monitor, and `--maxfail=1` stops a failing mutant at
its first failed test; the successful baseline remains a full-suite run. Liveness
ends an idle stall only (and only with a complete pressure-free resource
trace); the candidate bound in `assay.toml` (`budget_per_candidate = "auto"`,
DERIVED from this run's own baseline) is what ends a candidate that keeps
working. If no more than the derived bound remains in the lane, its deadline
can end the lane as `BUDGET_EXCEEDED`/`LANE_TIMEOUT` and leave that attempt
unclassified; see [SPEC S18.2](SPEC.md#s18--implementation-gate-assay-backed).
This
prevents one mutation's failure cascade from reaching unrelated later tests.
R1+ runs
in an isolated snapshot of the
committed tree; this monorepo tracks exactly three absolute-target
security-fixture symlinks (topos), which the snapshot substrate refuses, so
the lane declares them via the documented monorepo shape. That carries a
maintenance obligation on purpose: a *new* unsafe symlink anywhere reds the
lane until its owner reviews it — nobody's evidence silently widens to cover
a fixture nobody looked at.

**Why a clean-tree requirement.** The diff `base..HEAD` is committed-to-
committed. An uncommitted change under a source root would be invisible to
it, so "0 changed lines" from a dirty tree would certify a measurement that
never actually saw the change under test. Refusing a dirty tree
(`NO_MEASUREMENT`/`DIRTY_TREE`) is the only honest reading; it is why the
pre-existing untracked `_last-summary.txt` is gitignored rather than left to
poison every gate run.

**Why the cgroup slice comes only from the environment.** A literal slice in
the gate config is a shadowing default for a fact that has an authoritative
source (`$CGROUP_PARENT_DEV_GATES`, injected by the devcontainer).
Systemd silently auto-creates a typo'd slice as an unlimited transient
slice, so the gate both refuses an absent variable (`${VAR:?}`) and verifies
the named unit is `LoadState=loaded` before launching Docker — fail-closed on
both axes.

**Why the gate's status is the Assay job's.** The Assay lane's exit code IS
the gate's exit code — no trailing wrapper, pipe, or `|| true` can turn a
failed job green. The verdict JSON is written outside the snapshot (gitignored
`.assay/`), so evidence survives without dirtying the judged tree.

**Parser identity.** CIU's operational parser families share one dynamic package/generated version source, so copied help or refusal output identifies the installed build without introducing a second version setting.

The compatibility contract has two parts: `ciu --version` emits exactly one
`ciu <version>` identity line with exit 0 and no stderr; every help, usage, or
configuration diagnostic at every verb depth starts with the same headline as
line 1. This formatter is applied to nested parsers as they are built, while
normal command output remains unchanged.

## Top-level version compatibility

The console entrypoint accepts `ciu --version` before verb dispatch and
prints `ciu <version>` on stdout with exit 0. The existing `ciu version`
verb remains available. Keeping both paths on the same `get_cli_version()`
source makes compatibility a spelling change rather than a second identity
or a configuration lookup.

**Why property tests are part of the test closure.** CIU's path translation,
resource-size parsing, and shared-infrastructure argument grammar have compact
invariants with many valid inputs. Hypothesis exercises those input families
inside the same tester-unified dependency closure as the 100% line-and-branch
gate. This is supplemental behavioral evidence: Assay still judges the
declared coverage artifact and changed-line contract, and Schemathesis is not
used because CIU's release-facing lane is a CLI/library surface without an
owned HTTP/OpenAPI contract.

## Why worktree removal preserves refs and reports ignored state (CIU-151/153/154)

`rm` establishes who owns a markerless old checkout before cleaning it. The
exact shared workspace record supplies its identity and root offset; the
primary checkout supplies the committed CIU root at that offset. Identity
cleanup receives the target's physical CIU root as `--expected-checkout`, so
Docker labels must prove that exact owner even when the container and host use
different path prefixes. A physical path recorded in the old checkout's
generated facts is accepted only after it agrees with the logical root,
instance ID, and physical-root resolver that stamps those labels. CIU also
rejects an identity matching the primary root's current generated identity.
An edited or stale record therefore cannot redirect cleanup at the primary
stack, and a label mismatch leaves the checkout in place. CIU-151 remains open
until this path behavior is verified live on a stack; current regression
coverage uses physical-prefix Docker-label stubs. `--force` can still proceed
after a failed clean, so the error says resources may be stranded.

A DEREGISTERED LEFTOVER — a checkout Git no longer registers, whose `.git`
pointer therefore dangles — is the one shape where "the first `rm` already
cleaned it" used to stand in for proof: `rm NAME` deleted the directory and
marked `resource_cleanup`/`lease_release` as `skipped-leftover`. That
assumption was wrong in exactly the case the ticket describes: a leftover
whose instance still had containers lost its checkout, and its port and lease
records were never released, so the allocation leaked. The branch now applies
the SAME identity-scoped seam as a markerless managed root instead of inventing
a second cleanup path, and it refuses where that seam cannot prove ownership:
the instance identity can only come from the shared record (Git is gone), so
an absent record, an absent instance id, an unresolvable primary root, or a
physical checkout that disagrees with the leftover's generated facts stops the
removal before anything is deleted. A non-zero clean stops it too — a failed
clean is precisely the state in which containers may still be running, which
is why `--force` deliberately has no arm here (the sibling markerless arm
consults it; this branch must not make a refusal force-able). The lease is
released only AFTER that clean succeeded, because a failed clean must leave the
lease exactly as it was — it is the evidence that something still owns those
Docker resources. `release_own_lease` cannot serve this shape: its mirror step
rediscovers the checkout's Git family through the very dangling `.git` pointer
that defines a leftover, so the branch releases the shared record it already
holds with the same lock-protected `release_lease` write the markerless arm
uses once a record's own instance store is gone.

The branch policy belongs in CIU because mergedness depends on its recorded
base branch. A tip contained in that branch is deleted with an expected-tip
compare so a concurrent ref move is preserved. An unmerged or unproven tip is
kept and printed; `--keep-branch` and `--delete-branch` make operator intent
explicit. The neutral worktree library only implements conditional ref
deletion and lifecycle callbacks, leaving product policy to its adapter.

Git's dirty result retains its existing meaning: tracked and non-ignored
untracked changes. `rm` requires an exact `--discard-changes BRANCH` when those
paths exist; `-y` alone does not authorize their loss. Ignored data has a
separate inventory because some paths are regenerable, `.assay/` holds
resumable progress, and `vol-*` directories hold CIU stack data. Any `vol-*`
path component is protected, including below a nested CIU root. Logs,
artifacts, evidence and other ignored paths remain unclassified and are
disclosed before deletion. Git can collapse a wholly ignored directory to its
parent in the listing, so the bounded size walk also looks for protected names
below that parent. If it finds one, or if the walk caps or errors before
proving none is present, the displayed group is protected. This keeps partial
evidence from making `rm` or `branches -y` treat the group as ordinary
disposable cache. Protected ignored state requires its own exact branch
disposition.

The inventory is read once before cleanup and once again just before checkout
deletion. Cleanup may take minutes, so CIU refuses if a path appears, becomes
protected, gains a new sizing error, or grows in file count or bytes; it reports
the second inventory. Paths removed or shrunk by `ciu clean` are allowed
because cleaning ignored worktree artifacts is expected. A protected entry
that becomes unclassified or regenerable is a legitimate downgrade: CIU no
longer needs its earlier reason to preserve that data. Any escalation to
protected still refuses. The second inventory becomes `discarded_state`, while
grouped entries present initially and gone after clean are reported separately
in `removed_by_clean`. When successful cleanup clears the worktree lease, CIU
keeps its existing exception for that record's byte count while still checking
class and file-count growth.

The walk has one 100,000-entry budget for the entire checkout. A per-root cap
could otherwise multiply into roughly one hundred million metadata calls on a
large ignored tree. When the shared budget runs out, every remaining group is
protected and reports `protected_reason: walk-capped`. The four reason values
are `name`, `descendant`, `walk-capped`, and `unreadable`; they tell the user
why the exact-branch discard consent is being requested.

Both discard consents are tied to the exact checkout branch and are idempotent
across retries. If clean removed protected state or uncommitted paths before a
later phase failed, repeating the same `--discard-protected-state BRANCH` or
`--discard-changes BRANCH` allows removal to resume; the second cleanup has no
such state or paths left to discard. A different branch name still refuses,
and `--discard-changes` still requires an attached local branch. Dirty-path
rechecks use the same monotonic rule: new paths refuse, paths that cleanup
removed do not. Refusal messages cap dirty paths at 20 and give the total; the
failure JSON retains the full `uncommitted_changes` list for inspection.

The `rm --json` phase report records resolution, resource cleanup, lease
release, lifecycle preflight, checkout deletion, privileged retry, registration
verification, branch action, and record removal separately. A failed JSON
removal still prints its failure document to stdout and the diagnostic to
stderr. Git can partially delete a checkout before returning an error, so the
error names that possibility. The shared library removes its workspace record
before its compare-and-delete branch action; a concurrent branch move
therefore leaves a usable branch without stranding a workspace record.

### Permission-specific retry and durable removal evidence

`--root-escalation BRANCH` is a separate, exact-branch consent for a helper
retry after Git reports `EACCES` or `EPERM`. The ordinary removal never starts
the helper. Without this flag, the failure report offers a command the operator
can run after inspecting the exact paths; it does not prompt or infer consent
from `-y` or `--force`. If protected ignored state is among the failed targets,
the operator also needs `--discard-protected-state BRANCH` because deleting
that state and using root permissions are separate decisions.

The adapter persists successful cleanup and the exact Git, checkout, branch,
admin-directory, and shared-record identities before it asks Git to remove the
checkout. Git can drop its registration before failing on one protected
descendant, so the durable shared record is the evidence for a second command.
The retry rechecks the record, checkout inode, checkout `.git` link, Git
family, captured admin inode and reverse link, then targets only validated
descendants under the real checkout root. Symlinks, root targets, escaped
paths, and changed identities refuse before helper invocation.

The helper path is re-derived at retry time from mount information for the Git
family and must equal the shared record's physical checkout path. This closes
the stale-record route without statting a path from another namespace. The
helper also receives the parent and target device/inode captured through the
logical checkout. It checks both identities after Docker resolves the bind
source, so a swapped parent or target fails before removal. Device numbers are
compared with inodes because Linux bind mounts preserve both values; there is
no namespace-local probe of the translated host path. The bind disables
recursive submounts, and the helper refuses any mount listed below `/t`.
Docker CLI and Engine 25.0.0 or newer are required for this mount option. The
configured cgroup slice must still be verified loaded.

A later invocation can be separated from the checkpoint by an arbitrary
amount of time. Before any further privileged or local removal, CIU performs a
bounded, no-follow walk of the leftover checkout. It refuses new `.assay` or
`vol-*` components except below an ignored parent recorded as
`class: protected` with `protected_reason: descendant`; that reason proves the
checkpoint scan found protected content inside the Git-collapsed parent.
Name-only, size-capped (`walk-capped`), unreadable, and non-protected entries
do not authorize additional nested protected names. The walk still refuses
entries whose modification time is newer than the checkpoint, unreadable
paths, and a walk that reaches its 100,000-entry cap.
After the helper removes only checkpointed blockers, CIU compares the tree
again and runs the same check immediately before local recursive deletion.
This allows the consented target to disappear while preserving any other new
or changed entry.

Git admin cleanup removes only the captured identity and checks that no other
registered checkout owns it; no broad prune can discard unrelated
registrations. Failed retries retain the complete remaining path list in JSON
and cap the diagnostic at 20 paths plus the total. The neutral library
supplies the permission-only recovery callback, a residual-checkout guard, and
a separate exact-checkpoint finalizer, while CIU owns target discovery,
consent and helper policy.

The normative contract is in [SPEC S16.4 and S16.8](SPEC.md#s16--worktree-instances-ciu-worktree),
with pasteable commands in [CONSUMERS §5 and §5b](CONSUMERS.md#5-remove-and-read-the-removal-document).

## Why the git common-dir mount is opt-in and `ro` (CIU-215)

A per-checkout runner in a linked worktree needs the git common dir, but CIU 7
has no exec-runner concept: the runner is a service of the project's own
compose template. Three shapes were weighed. Exporting the common dir as a
fact makes every project copy the same mount block and changes every primary
checkout's facts file. Injecting automatically for every service that binds
the worktree root is not provably safe: it adds a mount to services that never
asked for one, "binds the worktree root" cannot be detected reliably (the
gitfile path is absolute, so a service may mount the checkout at another
target and still need the common dir), and tools in the image start to see a
working git. An opt-in stack-config table (`[<root>.linked_worktree]`) keeps
primary checkouts and non-adopting stacks byte-identical and puts the decision
where the project can see it. It is a stack-config table, not a compose field
or label, because a compose field would also appear in a primary checkout's
rendered file.

`ro` is the recommended value because the known consumers (assay's snapshot
and Run-Gate's readers) only read git; `rw` reuses Run-Gate's RG-NARROW/RG-86
layout so a runner can still commit without being able to plant hooks, edit
config or prune sibling worktrees, including the hooks and info of submodule
git dirs under `modules/`. What `rw` does not protect is stated, not hidden: the
read-only gitfile bind covers a checkout mounted at its own path only, a newly
created `config.worktree` and submodule working-tree gitfiles stay writable,
and `.ciu/` sits inside the runner's own read-write mount, which is why CIU
writes it with lstat discipline and refuses a planted link. Which of the two a dstdns lane needs is
settled by the live acceptance probe, not by this document.

## Why the offline declaration is a root property (CIU-248)

A consumer project needs two lanes: an offline one on every commit (render,
validate, run unit tests, start nothing) and a host one before merge (real
`ciu up`, healthchecks, edge reachability). The host lane was fine; the offline
lane could not exist, because the only supported way to give a fresh own-root
its identity reached for a Docker socket, and `up --dry-run` still created the
workspace network.

Three shapes were weighed for the signal.

1. **An ambient environment variable** (`CIU_OFFLINE=1`) exported by the lane.
   Rejected: it is invisible in the tree, must be recreated by every consumer
   and every developer's shell, and it is exactly how this estate got the
   `DOCKER_GID=0` footgun — a host-specific number typed into a lane that must
   keep working on any host. A value that is a property of the project cannot
   live in one developer's environment.
2. **`CIU_TEST_SUITE=1`.** Rejected outright: S2.8a reserves that name as a
   test-suite signal, requires an exact match precisely so ambient state cannot
   weaken a real run, and a consumer using it would also disarm the network
   join of any real provisioning run in that environment.
3. **A root property in the root's own committed config**, read as text before
   any render — the shape `standalone_root` already has. Adopted: it travels
   with the tree, survives into CI, names no host fact, and cannot be switched
   on by accident in someone's shell.

Two sub-decisions follow from one principle — *suppress the side effect, never
the check* (S2.8a):

- **The gid is never derived under the declaration, rather than derived when
  possible.** Deriving it would make the render depend on whether a socket
  happened to exist, so the same root would render differently in the offline
  lane and on the host — the property "these bytes are what this root is"
  would be false. Writing a recognisable placeholder (`offline`) instead keeps
  the value S2.2's `DOCKER_GID` is seeded from non-empty, makes the render
  byte-identical either way, and
  turns the old `DOCKER_GID=0` hazard into a loud refusal: a runtime verb will
  not consume it, and the refusal names `ciu env generate --online`.
- **Every validation keeps running.** The network CREATE is skipped; the empty
  `DOCKER_NETWORK_INTERNAL` check is not. `up --dry-run` is made side-effect
  free through the same suppression rather than by renaming the flag, because
  the flag's promise ("everything except starting containers") was already the
  right contract — it was the implementation that broke it.

The accepted cost, stated rather than hidden: an offline root cannot `ciu up`,
so a project that needs both lanes regenerates its host-lane identity with
`--online` (an explicit flag, not a default). The alternative — two roots, or a
host-specific gid in the lane — is what CIU-248 measured and rejected.

## Why the Docker group id is DERIVED from the endpoint (CIU-160)

**The invariant: the group id is a property of the ENDPOINT, not of this host's
`/etc/group`.** Two endpoints may legitimately belong to different groups — the
mdt cockpit's relay socket is `mdt-docker` (2751) while a plain Debian host's
`/var/run/docker.sock` is usually `docker` (994) — and the only one that matters
is the socket the client this process drives will actually use.

Three shapes were weighed.

1. **An environment input (`DOCKER_GID=<n>`) — the pre-CIU-160 state.**
   Rejected: it is a machine fact typed by hand, wrong on every other host
   (the estate had already been burned by lanes carrying `DOCKER_GID=0`, and by
   a cockpit value pasted into a tracked `run-gate.toml`), and it made the tool's
   own advice self-defeating — a root that never starts a container could not
   create its identity without a number nothing had measured.
2. **A group NAME (`getgrnam("docker")`).** Rejected: inside an image that name
   can mean another gid entirely, and it answers a question about the host's
   group database rather than about the socket in front of the process.
3. **`stat` of the effective socket, on demand.** Adopted: the path in
   `DOCKER_HOST` when it is a `unix://` URI (the relay case), else the Docker
   client's own default `/var/run/docker.sock`, else
   `/var/run/docker-host.sock`. No constant, no per-host configuration, and the
   answer is the group the client will meet.

The operator's acceptance criterion is what `2751` would have broken: the tools
must keep working for a user who does **not** use the mdt cockpit. Nothing in the
derivation names a cockpit, a group name or a fixed number, so a plain host, a CI
runner and a non-mdt devcontainer all derive from their own socket.

Removal has **no alias**, deliberately. An exported `DOCKER_GID` is ignored, and
named in one `[WARN]` on **stderr** when it disagrees with the derived value, so
a stale export (or a stale `ciu.env`) cannot silently win — it is not merged, not
preferred, and not accepted as an escape. (`stderr` because this derivation also
runs as `ciu worktree create`'s preflight, where stdout may be one JSON document
or an empty "silent" contract.) The `ciu.env` export goes with it: a number in a
gitignored file follows a checkout to another host. The value is not lost —
`ciu env generate` writes `docker_gid` into `[ciu.instance.machine]` and every
child/template environment is seeded from that record, so
`deploy.env.shared.DOCKER_GID` still renders and hostdir ownership (S6.3) is
unchanged.

**Refusing is the last resort, and it is specific.** With no socket at any of the
three paths the derivation raises `DockerGidUnavailableError` naming every path
tried plus both supported escapes: `DOCKER_HOST=unix://<socket>` (its group is
then read from it) or `[ciu] offline = true` in the root's own
`ciu.global.defaults.toml.j2` (CIU-248). A socket that exists but cannot be
`stat`ed names the path and the OS error rather than hiding behind "no socket".

**`ciu worktree create` needed no new refusal (CIU-239).** CIU-161 had already
decided that preparing a worktree must not require the Docker socket, so the new
checkout's `ciu env generate` runs with `CIU_PREPARE_WITHOUT_DOCKER_GID=1` and
writes an empty `docker_gid` instead of failing. What CIU-239 measured was ORDER
and WORDING: the operator learned it only after the checkout and both records
existed, from advice to export the input CIU-160 removes. `create` now derives
the endpoint in the PARENT, before it touches the Git family, so the report is
printed first and a refusal at that call site leaves no directory, no branch and
no record. Refusing there instead would reverse CIU-161's decision (a CI runner
or plain host creating a worktree for a root whose lanes never start a
container); the hard, remedy-bearing refusal belongs to a verb that STARTS
containers, and it names the same two escapes.
