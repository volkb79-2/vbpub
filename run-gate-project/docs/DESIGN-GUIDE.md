# run-gate design guide

## SemVer names the installed tool

Consumers install Run-Gate as a wheel and invoke its `run-gate` console
command. The wheel's SemVer, read from installed distribution metadata, is the
public version and compatibility floor. `run-gate --version` and the normal
CLI banners all report that same value. Missing or malformed package metadata
is an error; Run-Gate does not guess from a source checkout.

The old integer `__revision__` existed to show whether copied scripts had
drifted. Once copied scripts and consumer symlinks are retired, that number
cannot tell an adopter whether its installed package satisfies a release
floor. Release tags therefore carry SemVer (`run-gate-vX.Y.Z`), and consumers
compare that value with their required version. Persisted `revision` fields
can remain where they identify the writer of older records or a record
format; those are data provenance, not the installed tool's identity.

This separates two questions: package compatibility is answered by SemVer,
while saved-record compatibility is answered by the record's schema and
provenance contract. See the [user-facing version contract](../CONSUMERS.md#distribution-installed-wheel-and-semver)
and [CLI overview](../README.md#distribution-installed-wheel).

## Release coverage uses a fixed tag baseline and follows content across renames

The selftest release coverage floor compares executable lines changed since
the newest reachable stable `run-gate-vX.Y.Z` tag. The tag remains a fixed
baseline after the candidate merges to `main`; a `main` merge-base would become
the candidate itself and report no changed source lines. The selftest lane
does not pass `--allow-first-release`: stable tags exist, so a checkout that
can see none (a `--no-tags` clone, a mount missing the tags) is an ERROR
rather than a `SKIPPED` that reads as green — an absent tag cannot be told
from a first release. Only `tools/release_candidate.py`'s prepare step may
accept a first release, and only after it has checked origin's tags. The
separate `assay-r1` campaign supplies whole-source line-and-branch
qualification before merge. If stable tags exist but none are reachable from
the candidate, the check remains an error. Git must identify renames before Run-Gate filters the diff to
`run_gate.py`. A path-limited diff hides the deleted path from rename
detection; when a compatibility symlink becomes the wheel module, Git then
reports every line in the module as newly added. The gate uses rename and
rewrite detection on the project diff, then applies its source filter to the
parsed paths. This keeps the denominator tied to changed content while still
ignoring unrelated files. See the [release-gate description](../README.md#version-probe)
and [consumer adoption note](../CONSUMERS.md#release-coverage-baseline).

## The release gate tests the published wheel

The CMRU `run-tests` step reads the new dated version section prepared in
`CHANGES.md` and refuses a section at or behind the newest release tag. It
requires CMRU's protected `CMRU_RELEASE_GATE_COMMIT` and verifies that it
matches the selected checkout, so a dated heading alone cannot stamp a stable
version onto an unrelated or manually prepared tree. For a first release, no
prior stable tag exists; the protected CMRU transaction may use its prepared
version as the initial stable identity. An empty local `git tag` listing is not
evidence of that: a clone made without tags lists nothing successfully. Inside
the transaction, preparation also reads origin with
`git ls-remote --exit-code --tags origin 'refs/tags/run-gate-v*'`. Only exit 2,
where origin answered with no matching ref, or a fully parsed listing with no
stable tag proves a first release. Preparation refuses three states:
- origin cannot be read, or its listing is malformed;
- origin has a stable tag this checkout lacks;
- the checkout's newest local tag is older than origin's.

CMRU's own release-plan check compares tags under its own suffix-tolerant
ordering and passes the gate only its commit, so Run-Gate reads origin itself
rather than relying on that. Preparation then
builds that wheel through CMRU's wheel builder and builds a uniquely tagged
`tester-unified` image from those exact wheel bytes. The selftest selects that
tag through `image_env`, leaving the shared `:local` tag alone. Before pytest,
the running gate checks the image labels, installed module paths and bytes,
distribution version, and the installed CLI's `--version` result against the
candidate receipt. After tagging, CMRU rebuilds the wheel from
the same candidate commit and refuses to publish if its version, filename,
digest, or tester image identity differs. This connects the bytes that ran in
the gate to the bytes attached to the release rather than treating matching
version strings as artifact identity.

The same rule covers the tester image's other inputs. Preparation validates the
base and `cli-extended` overrides before it builds anything. After the build, it
compares the image's base and `cli-extended` digest labels with the values the
builder was asked to use. `latest` follows a mutable pointer, so it is accepted
only with the published digest. A digest supplied for any other mode is refused
rather than ignored: an unused fact that looks like a pin is a silent wrong
answer. A label check, not the build command alone, is the evidence, because
Buildx only warns about an unconsumed build argument.

The receipt is stored under the candidate's ignored `.assay/` directory and
names the exact commit, wheel, and image. A normal local `run-gate selftest`
does not require a release receipt; CMRU sets the receipt variable only for its
release transaction. See the [consumer release workflow](../CONSUMERS.md#exact-wheel-release-verification).

## A recorded fork point is anchored on the base BRANCH, not the pinned commit

Inside a `ciu worktree` Run-Gate prefers the commit the tree forked from over
`@{upstream}` (RG-51), but only while that record still describes a live fork:
once the base branch has absorbed the tree, `merge-base(base, HEAD)` moves and
judging against it would silently drop the tree's own work. The check is the
equality of a freshly computed merge-base with the recorded `fork_point_sha`,
and it needs a MOVING anchor.

ciu record schema v6 pins `base_ref` to the fork commit's SHA. That is the right
thing to record (the fork never changes) and the wrong thing to ask git about:
a commit that is an ancestor of HEAD has `merge-base(commit, HEAD) == commit`
for ever, whatever `main` does, so a reader anchored on `base_ref` accepts
exactly the absorbed record it exists to refuse — a false green. The producer
therefore adds a separate `base_branch_ref`, and Run-Gate runs every freshness
clause against `refs/heads/<base_branch_ref>` while still handing the judge the
immutable `fork_point_sha`.

Alternatives rejected: recovering the branch from the SHA (`git branch
--contains` is ambiguous across branches, tags and remote-tracking refs, and
guessing a base is the failure this feature prevents); falling back to a
default `main` (names a branch the worktree may not have been forked from); and
treating a null branch as "unmoved" (a frozen adopt/tag/SHA base is exactly the
case where absorption is undetectable). Each of these refuses instead, with
an explicit-`--base` remedy — a refusal costs only the `@{upstream}` fallback.
The branch is resolved by its full `refs/heads/` name so a tag or
remote-tracking ref spelled like it cannot stand in, and a future schema is
refused rather than read as v6. Records v1-v5 keep the symbolic reading, where
`base_ref` already is the branch; a frozen SHA there is refused. See
[SPEC.md R-35a](../SPEC.md) and the
[consumer guide](../CONSUMERS.md#lanes-that-take-their-comparison-base-from-the-gate-rg-26).

## A worktree is the complete judgment boundary

`--worktree W` selects the source tree whose commit is judged. The lane policy
must come from that same tree: a worktree can add a lane, change an Assay pin,
or update a shared root config before any of those changes reach the invoking
checkout. Reading the invoking checkout's config would make the run look
successful while judging a different declared gate.

run-gate discovers the invoking project to learn its position inside the Git
toplevel, then maps that relative path into W. It reads the mapped project's
`run-gate.toml` and the nearest `run-gate.root.toml` inside W's Git toplevel.
Central lookup stops at that boundary, so a nested standalone repository
cannot inherit a parent's gate policy. The mapped project config is required.
The config path is printed before a lane starts,
and the run record stores the config path and SHA-256 for the exact bytes
parsed. It also records the path and SHA-256 of the inherited root config when
one supplied shared policy.

This rule preserves nested projects in a monorepo: a project at
`packages/service` in the invoking checkout maps to
`W/packages/service`, while the worktree root stays the Git judgment root.

## Shared Git metadata keeps host hooks inert

Linked-worktree container lanes need the common Git directory read-write for
object writes and in-lane commits. Making that entire mount read-only would
break supported lane behavior, while masking only Git config still leaves
`<common>/hooks` writable. A tester could write `post-commit` there and have a
later host commit execute tester-controlled code.

Run-Gate keeps the shared directory writable, but overlays its common `hooks/`
directory with a private empty directory mounted read-only. It mounts the real
common `info/` directory read-only as well, protecting host exclude metadata.
Both overlays follow the physical and namespace mount paths. Missing, symlinked,
or non-directory hook/info paths refuse as infrastructure before the lane
starts. The real-container oracle plants a host hook, proves the tester cannot
create a hook or edit `info/exclude`, and verifies the in-container commit
does not execute the host hook. A subsequent host commit runs the original hook
unchanged. This preserves normal in-container commits while keeping the host's
later Git operations outside the tester's hook-writing authority.

CMRU independently disables hooks around its own host Git calls while it
prepares release-baseline facts. That protects the aggregate controller's
credential-bearing Git operation; the Run-Gate mount protects later host Git
operations after a tester lane.

## Concurrent exec lanes use read-only Git safety

Run-Gate needs `safe.directory=*` because a container user may differ from the
host owner of the mounted checkout. Writing that setting with `git config
--global` creates a shared lock file in the runner. Two concurrent `docker
exec` lanes can then race during setup, and the loser can look like a product
failure. Run-Gate instead passes the setting through Git's `GIT_CONFIG_COUNT`
environment interface. Each lane process sees the value without writing a
config file, lock file, or adding mutual exclusion. Test containers are
single-user environments; this contract covers Run-Gate's own safety setting,
not arbitrary global Git configuration writes performed by lane bodies.

Two details are easy to get wrong. The entry must be **appended** at the count
the lane's environment already carries: a fixed index 0 silently overwrote
entries a runner or wrapper had injected, and only the lane's own shell knows
that count (an exec runner's environment is not the controller's). And the
mechanism has a **Git floor of 2.38**: Git reads `safe.directory` only from
protected configuration, and command-line scope — which the environment
variables are — joined it in that release. An older Git ignores the entry
silently and the lane fails as "dubious ownership", the very symptom RG-99
exists to prevent, so the inner command checks the version it finds and
refuses by name; an absent `git` is not this setting's concern. The previous
file-based approach also pinned `GIT_CONFIG_GLOBAL`, which hid the user's
global Git configuration from lanes; that isolation is gone by design, and
the SPEC says so. The oracle is Git itself: with
`GIT_TEST_ASSUME_DIFFERENT_OWNER=1` the repository is rejected without the
injection and accepted with it, not merely a string match on the environment.

The one remaining RG-99 item is live acceptance: two concurrent lane commands
observed inside the same running runner container. See
[SPEC.md R-19a](../SPEC.md#5-execution-contract)
and the [consumer guidance](../CONSUMERS.md#exec-mode-git-safety).

## The runner belongs to the judged worktree

An exec lane uses a persistent runner managed by that project's deployment
tool. In a multi-instance workflow, the runner's name, network, and rendered
environment belong to the selected worktree. run-gate derives the name only
from that worktree's rendered `ciu.global.toml`. If the file is missing, the
worktree has no known runner identity, so run-gate refuses and directs the
operator to start that worktree's test-runner with CIU (the file exists only
for a ciu-managed worktree, `ciu worktree create|adopt`, or the main checkout;
the refusal says so). The derived name is
`<project_name>-<environment_tag>-<environment name>` (CONSUMERS.md, RG-165). The prescribed
`ciu up --dir <test-runner stack> --deploy --healthcheck` remedy requires
CIU 7.15.2 or newer (CIU-124), which added those actions to `--dir` mode.
Before `docker exec`,
run-gate checks `docker ps`; a stopped runner receives the same worktree-local
remedy.

An environment may declare `container_name` when its deployment authority
provides that explicit stable name. CIU-derived names use the worktree-local
rendered file and report its path in the execution header.

## Runner modes name the runtime contract

Environment names cannot safely select execution behavior. The former
implicit `host` name meant a container, while `bare-host` meant a subprocess;
the same config line could therefore change meaning when built-in resolution
changed. Each environment now declares `mode` directly:

| mode | execution | required facts |
|---|---|---|
| `ephemeral` | a fresh container for this lane | `image` |
| `exec` | a persistent externally managed runner | `image` and a declared or judged-worktree-derived identity |
| `host` | subprocess on the invoking host | no image |

This makes the name ordinary data. `[environments.host] mode = "ephemeral"`
is a container; any other name with `mode = "host"` is a host subprocess.
Missing `mode` is an error instead of an implicit choice. `migrate-modes`
inserts the old implicit choice as literal config text, preserving comments
and requiring the operator to review the resulting diff. It migrates one
file per call so a project config and an ancestor `run-gate.root.toml` can be
checked independently.

A lane that still names `host` or `bare-host` without declaring it is refused
at resolution. The refusal prints the remedy the loader will accept — the
exact declaration (`mode = "host"` for `bare-host`, `mode = "ephemeral"` plus
an `image` for `host`) and the `migrate-modes` command — and picks the file
that command must run on: `migrate-modes` acts on the config it is given, so
a lane inherited from the central config is migrated there, not in the
project file where it would change nothing. The migration also sees names
referenced only by `[assay]` or `[assay.import]`. A remedy that names a
command the loader then rejects, or that is a no-op, would be worse than no
hint, so a test runs the printed command and reloads the config.

## Per-lane network boundaries belong on the ephemeral lane container

Hermetic command and Assay lanes need a way to declare that Docker must not
give their test process network access. The policy is optional at both
environment and lane scope: an environment can set a common value, and a lane
can override it. This lets a Rust test environment opt out once while keeping
an individual integration lane on Docker's default network. With neither key
set, Run-Gate keeps its current Docker argv; silently changing every existing
lane would make the feature a compatibility change instead of an opt-in.

The closed values are `"none"` and `"default"`. `"none"` adds
`--network none` to the disposable lane container's `docker run` command.
`"default"` adds no network option, including when it overrides an
environment's `"none"`. Network is a Docker launch property: a host lane
does not start a container, and an exec lane attaches to a container whose
network was chosen by its owner. Run-Gate refuses a declared network key in
those modes rather than implying it changed an already-running environment.

The setting affects the lane container argv only. Admission and observer
probes keep their own network behavior. The cgprofile observer endpoint is a
Unix socket mounted into the lane, so the lane can query it with network
access disabled; network isolation does not remove or rewrite that bind mount.
The [consumer guide](../CONSUMERS.md#lane-network-mode) gives a copyable
configuration example.

## Per-invocation image identity

Release gates must not replace a shared mutable image tag while proving which
wheel they tested. `image_env` is available only to ephemeral environments:
the Run-Gate process that starts the lane can select that invocation's image,
but an `exec` lane cannot replace the image of a persistent container. The
named host variable overrides the declared `image` when set and non-empty; when
unset, the declared value remains in effect. A set but empty value refuses.
Run-Gate prints the override source and effective image, then records that
selection and the actual Docker image ID in the lane history. This binds a
receipt-specific candidate to its evidence without moving a shared tag and
makes an environment override visible during later review.

## PID 1 and cgroup resource events

A Python supervisor running as container PID 1 does not reap orphaned
grandchildren. Process-heavy tests can therefore fill the container's process
limit with zombies while the lane keeps running. run-gate refuses that
process placement and names Docker `--init` or Compose `init: true` as the
remedy. A read-only version query remains available because it starts no
supervisor work.

Exit status alone cannot establish that a lane had enough process and memory
capacity: a test command can ignore a failed fork and still exit zero, and an
OOM kill may look like a test failure. run-gate compares the same cgroup's
v2 `pids.events:max` and `memory.events:oom_kill` counters immediately before
and after each real lane. Those monotone kernel counters identify resource
events without parsing test output. Any increment forces ERROR/2 and retains
the lane's raw status for diagnosis. Unreadable or inconsistent post-lane
counters also produce ERROR and retain the raw status when available, because
run-gate cannot certify the run. A dry run starts no lane and does not sample
these counters.

## Gate-lane OOM priority

Host memory exhaustion must not take down the interactive controller before
the disposable test container. Each detached ephemeral gate lane uses Docker
`--oom-score-adj 500`; the kernel's OOM score adjustment biases victim choice,
while `memory.low` is not a victim-selection mechanism. Run-Gate discloses the
constant in the printed lane facts and Docker argv, including dry runs. The
scope is deliberately the actual gate lane start: environment probes use
`docker run --rm`, exec lanes use `docker exec`, and bare-host lanes launch no
container, so none of those receives this option.

## Bounded headroom admission is observational, not atomic

Before a daemon-backed lane starts, R-45 reads the profiler's host document
and compares the verified gates slice's current memory plus the lane's declared
or derived request with 90% of its maximum. If headroom is short, run-gate
checks every 30 seconds for at most `[profile].admission_wait` (10 minutes by
default). Headroom appearing admits immediately; expiry emits one warning and
the lane proceeds. Missing or indeterminate capacity is disclosed as skipped.
Host pressure, profiler availability, and this wait never become a functional
or mutation verdict.

This policy is deliberately an observation and bounded courtesy wait, not a
capacity reservation. Two callers can read the same headroom before either
starts, so the check cannot promise that aggregate demand stays below the
slice ceiling. It improves disclosure and avoids some avoidable overlap; it
does not close the race or provide cross-worktree admission control. A dry run
performs only the read-only version/host probes needed to report `would-wait`;
it does not sleep, reserve capacity, start a profiler session, or start the
lane.

The atomic reservation protocol is a separate open RG-56 design. It requires
the daemon to validate and reserve demand against its complete live registry
before any lane process or container exists, then bind that reservation to
the eventual target. R-45 must not be described as delivering RG-56: its
non-reserving behavior and its non-effect on the verdict are intentional.

## Explicit placement is a pre-body launch gate

A placement request cannot safely be sent before the lane process exists:
cgprofile identifies the target from the per-invocation token in that
process's environment. Sending `ctl start --place` first can therefore create
a session with `place-refused:no-target-pids`, after which an ordinary
warn-and-run client would execute the workload outside the requested leaf.
That is not acceptable for an explicit placement request: the workload would
be an unaccounted shared-scope lane, and the record could imply controls that
were never applied.

Run-Gate instead starts a non-body wrapper carrying the unique token. The
wrapper emits a private ready marker and blocks. The client then asks the
daemon to start the session and placement, validates the returned leaf and
read-back limits against the request, and only then sends the release signal.
For exec lanes, `docker exec -i` carries that one-shot signal; after release,
a small input-forwarding thread preserves the caller's original stdin for the
lane. For bare-host lanes, a separate inherited control pipe leaves the
lane's stdin untouched, and the Python wrapper `exec`s the command in place.
The barrier's process identity is therefore the same one the daemon discovers,
and no candidate instruction can run before placement read-back succeeds.

An explicit placement error, absent leaf, malformed limit, or read-back that
is weaker than requested closes the launch gate: Run-Gate aborts/reaps the
wrapper, stops the profiling session, and returns an infrastructure refusal
before lane-body entry. It produces no assay candidate verdict. If the daemon
or transport is unavailable before returning a placement result, R-36h still
allows its disclosed measurement fallback; the wrapper is released without
the profile token. This distinguishes an unavailable optional measurement
from a daemon that affirmatively refused a requested control. The bounded
wrapper-ready timeout is likewise a pre-body infrastructure refusal, never a
candidate timeout or verdict.

R-45's headroom wait remains observational and does not reserve capacity. If
the separate Run-Gate lane-admission ticket is enabled, the existing runner
finally releases that ticket on refusal; no new atomic placement reservation
is implied (RG-56 remains separate). This ordering honors explicit placement
without turning host contention, profiler availability, or measurement data
into a functional or mutation result.

## Host service sockets use a per-level layout

The host owns cgprofile endpoint discovery. Run-Gate reads
`CGPROFILE_CONTROL_SOCKET` and `CGPROFILE_OBSERVER_SOCKET` from its process
environment only; it does not parse the endpoint record, embed a path, or
fall back to another source. The control endpoint is required when profiling
is enabled and for observer lanes, because the observer version preflight uses
it. The observer endpoint is required only for observer lanes. An unset or
empty value names the variable and directs the operator to `cgprofiled doctor` and
the host endpoints record. `RUN_GATE_PROFILE=off` explicitly disables
profiling, but an observer lane still requires both endpoint variables for
its capability checks. An endpoint or daemon-capability refusal names the
observer declaration and says `RUN_GATE_PROFILE=off does not waive this
preflight`, because the read-only observer mount is independent of sampling.

An observer lane bind-mounts the directory containing
`CGPROFILE_OBSERVER_SOCKET` read-only onto itself at that identical path.
Run-Gate sets `ASSAY_RESOURCE_OBSERVER_SOCKET` to the unchanged observer
endpoint inside the lane. The identity mount keeps the bind scoped to the
observer access level and avoids a second path that could drift from the host
endpoint record.

The level directories are `root:root`; the socket inode's group grants access.
The supported observer directory mode is `0755`. The preflight accepts the
exact set of modes with `mode & 0o010 != 0` (the group-search bit is set) and
`mode & 0o022 == 0` (neither group nor other may write); it does not test the
other-search bit. The directory is owned by `root:root`, so the group-search
bit applies to GID 0, not to the observer GID: `0750` passes the preflight but
is not usable by a non-root lane user that holds only the observer GID, which
needs the other-search bit (`0755`) to traverse the directory. Run-Gate
runs inside the cockpit container, whose group
database may map `docker` to another GID or omit it, so it never consults the
group database. The host Docker GID comes from the explicit
`RUN_GATE_HOST_DOCKER_GID` override first, then `MDT_HOST_DOCKER_GID` supplied
by the host launcher. A set value must be a positive decimal GID; malformed
values fail, and absence of both variables names both in the refusal. Run-Gate
does not stat the Docker API socket to infer the Docker group: a proxy or relay
may give that socket a separate access GID. The explicit override remains for
deployments where the launcher-provided GID needs an intentional correction.
Run-Gate refuses a control socket whose GID is zero or the Docker GID, and
checks caller access before every control connection. UID 0 is accepted for
the tester runner; other callers must have the socket GID as their effective
GID or among their supplementary groups. An access refusal names
`cgprofile-control` and says to recreate the devcontainer with its `--group-add`.
The control GID is not passed
to lane containers. The observer socket GID must be non-zero and distinct
from both the Docker GID and control socket GID. The observer directory's GID
does not grant socket access. Observer preflight lstats the directory selected
by the environment value and checks uid 0, gid 0, safe write bits, and group
traversal without requiring the observer GID on the directory. A host whose
launcher has not supplied the endpoint variables fails by name; Run-Gate has
no legacy endpoint mode.

## Private-namespace R2 uses a read-only cgroup observer

Assay B145 must see every enforcing ancestor of a mutation worker. A private
cgroup namespace intentionally hides those ancestors, so native R2 refuses
before candidates instead of treating a parent pids.max or memory limit as
a test failure. Giving the test container --cgroupns=host would solve
visibility by widening the workload's kernel view; granting host PID access
would also expose host process information. Neither is needed for a
read-only counter query.

The existing cgprofile daemon already has the host proc and cgroup view
required for its measurement and placement duties. Run-Gate's explicit
resource_observer = "cgprofile" lane setting mounts a separate
observer-only Unix socket, not the control socket, into the opted-in tester container.
It is supported on native Assay lanes and command lanes whose resolved
environment has `mode = "ephemeral"`. Its intended command use is a wrapper that
launches an Assay campaign (such as Assay's B105 self-qualification driver).
Run-Gate cannot establish from arbitrary command argv whether a script will
launch Assay, so the opt-in is defined by the declared lane rather than a
fragile command-string heuristic. This keeps the observer available across
the wrapper boundary without asking the wrapper to recreate Docker mount or
credential logic; the inherited endpoint variable must reach its Assay
process. Before launching the lane, Run-Gate queries the daemon's control
`version` response and requires an observer advertisement with contract 2,
the same path as `CGPROFILE_OBSERVER_SOCKET`, and `listening = true`. This catches stale daemons and
failed socket binds before test code starts. The advertisement is a startup
capability check; it does not prove the listener will remain healthy for the
whole lane.
Observer-backed container lanes also require explicit local memory and PID
ceilings. These put memory and process-count rejection events on the candidate
container's own cgroup, where Assay can distinguish them from an event caused
by a sibling. The observer uses a dedicated group and a stable directory bind,
so a daemon restart does not pin an already-running lane to an unlinked socket
inode. Observer lanes refuse extra mounts because they could expose the Docker
API to test code that receives the observer group.
The first cut restricted the setting to native Assay lanes, but that excluded
B105's qualification wrapper: it builds and installs the exact source wheel,
then runs Assay in a private venv, so replacing it with the ordinary lane
driver would discard its deadline and receipt guarantees. The initial command
lane extension allowed only `tester-unified`; revision 66 generalized it to
any command lane whose resolved environment is ephemeral. The environment name
does not grant the capability: the lane must still opt in explicitly. This
broadens which runner may receive the same read-only endpoint, not what the
endpoint can do: the daemon still binds each query to that peer's native thread
and returns only that peer's gates-slice ancestry, never a caller-selected
path, sibling cgroup, or control operation. The explicit lane declaration is
the grant; the command process is trusted with the same narrow query
capability whether or not it passes the endpoint onward to Assay.
The observer accepts only a resource-counter request; filesystem read-only
alone would not constrain the control socket's verbs. Docker also receives
the socket's observed GID as a supplementary group, and the socket path, type,
owner, group, and mode are checked before launch. Missing service or unsafe
socket state is an infrastructure refusal, never a reason to silently run
without B145. To reject a socket that uses Docker's powerful group, Run-Gate
takes the host Docker GID from `RUN_GATE_HOST_DOCKER_GID` or
`MDT_HOST_DOCKER_GID`, never a socket owner or group database. The observer
group must also differ from the control socket group, which keeps the two APIs
separately granted.

The client sends only its native thread ID. The daemon binds that request to
SO_PEERCRED, checks the thread's host/namespace PID mapping, verifies that
all peer threads share one cgroup and credentials, and derives the cgroup
path itself. Because the daemon has a private cgroup namespace too, host
procfs paths may begin with parent components such as /../../dev.slice/....
The observer accepts them only when their parent-component count exactly
matches the full-root cgroup2 mount's mountinfo root, then derives the
canonical hierarchy path and verifies it lies below the configured gates
slice. It returns that cgroup's ancestry counters and signatures only—no PIDs,
process listing, caller-selected path, or sibling data.

Assay prefers its local hierarchy and consults the observer only when the
local failure specifically proves ancestors are hidden. It validates the
remote identity and complete hierarchy, then compares counters per cgroup
across each candidate window. A shared-ancestor event without a matching leaf
delta aborts the lane without assigning a candidate bucket. Thus the query
adds no placement authority and cannot turn unrelated sibling pressure into a
mutation kill or survivor. The tradeoff is deliberate fail-closed behavior:
ambiguous shared-limit activity makes the lane ERROR and requires a clean
retry; it is not guessed away or assigned to whichever candidate happened to
run.

Assay 11.0 schedules concurrent candidate windows through one coordinator and
uses conservative attribution when their resource-event windows overlap.
Workers still share the tester container's leaf counters, so ambiguous
overlap can reduce mutation credit rather than being assigned to a candidate
without evidence. Run-Gate's own selftest R2 lane remains capped at one worker;
consumer lanes can opt in through the selection policy below. `--resume`
continues a budget-limited campaign on the same tree.

### Assay unavailable observation is an infrastructure error

Assay's `NO_MEASUREMENT` has several causes. Most describe a judged claim that
cannot be made and keep run-gate's established FAIL mapping. The specific
`CGROUP_OBSERVATION_UNAVAILABLE` reason means native R2 could not start because
its required counters were unavailable before the first candidate. The gate
maps that reason to `ERROR` only after validating the claim and evidence
records and confirming every other result passed. This preserves the outcome
precedence that the top-level `NO_MEASUREMENT` rollup can otherwise hide: an
independent budget stop remains `BUDGET_EXCEEDED`, and an independent failure
or inconclusive claim remains `FAIL`. A malformed claim or evidence record is
`ERROR`. The gate preserves the raw Assay outcome and reason. It does not say
that the tested code failed. If observation is lost after a candidate starts,
Assay itself returns `ERROR/EXEC_FAILED`; the candidate is withheld because
its event window cannot be attributed. See the
[consumer example](../CONSUMERS.md#native-r2-resource-observation-refusals).
The v16 reason-code mapping requires Assay 10.0.0 or newer because older
versions do not provide the independent claim and evidence rollup it inspects.

### Assay result requires agreement between process and artifact

An Assay verdict artifact is not a substitute for the process status that
produced it. Run-Gate compares the raw lane exit with the artifact's top-level
`exit_code`, then checks that this code matches the outcome's closed table
(PASS 0, FAIL 1, ERROR 2, NO_MEASUREMENT 3, BUDGET_EXCEEDED 4,
INCONCLUSIVE 5). Missing, malformed, or disagreeing codes produce infrastructure
ERROR with the raw runner status and Assay outcome preserved. The gate does not
repair a mismatch by trusting whichever source says PASS: the artifact can be
stale or forged, while the process can fail after writing its verdict. This
comparison keeps both facts visible and fails closed only on an actual
inconsistency.

## Env drift does not certify unreadable source

`--check-env` is a heuristic scan, so its result is only as complete as the
Python files it can read. A syntax error can use the documented line-regex
fallback; an I/O or decoding error cannot be scanned at all. Run-Gate names
that file and marks the overall scan incomplete instead of folding missing
input into a clean zero-reference result. The drift scan remains advisory:
it does not decide whether a lane is allowed to run, while a toolchain failure
still keeps its existing exit status.

## Preflight probes preserve lane context

An Assay inventory or toolchain probe must reach the same ephemeral
environment as its judged lane. It uses the lane's configured container user
and the same operator extra mounts. Without those, an imported Assay command
or tool can be unavailable to preflight even though it is present in the
actual lane, or a probe can pass under permissions the lane does not have.

## One uid, and a refusal only from a fact (RG-150)

A lane container that runs as a uid which does not own the checkout does not
fail where the problem is. It fails in three unrelated places, each naming
something else: `dubious ownership` deep inside pip's build log while
setuptools-scm reads Git during the editable Assay install; `Permission
denied` on `<project>/.run-gate` from the cockpit side; and Assay's own
`MDT_COW_ROOT must be owned by the non-root caller uid`. The operator sees a
product failure; the cause is an ownership fact about the host.

So the preflight compares numbers before the lane starts: the lane user, the
checkout owner, and — only when the lane would actually use it — the
`MDT_COW_ROOT` owner. The tempting shortcut is to compare the *declared* user
string or to assume a lane uid; both are the shadowing-default hazard. The
lane uid is READ instead: a declared `[environments.<n>] user`'s numeric head,
else the image's own `Config.User` from `docker image inspect`.

The harder design question is what to do when no uid can be established — a
named user, an image not pulled locally, no docker on PATH. There the check
**says nothing**. A guessed uid would either
refuse a healthy estate (and a gate that cries wolf gets switched off, after
which it protects nothing) or, worse, certify a mismatch as agreement. Silence
is the same choice `--check-env` makes for unreadable source: an inconclusive
probe must never be reported as a clean result.

Root is the case that decides the rule, and it decides it for BOTH sources at
once. uid 0 is not a lane fact to compare: a CI-as-root or rootless-userns
lane runs as container root, which maps onto the HOST owner, so "the lane uid
differs from the tree owner" is the normal shape there and refusing it would
break a supported deployment. The image branch always said so (RG-106);
comparing a DECLARED `user = "0"` (or an `invoker` that resolves to root)
would contradict it, so the boundary normalizes both: a uid of 0 is "no fact".

The refusal itself is `R-04`'s closed vocabulary, not a new error class:
NOT_RUN 3 with `environment-mismatch`, one line, and no invocation recorded
as a judge result — because nothing was judged. `mode = "host"` and
`mode = "exec"` lanes declare no lane user at all and are untouched.

## Imported lanes are resolved only when needed

An inventory import depends on a live Assay judge. Requiring that judge merely
to list lanes or run an unrelated local command turns a stopped optional
runner into a project-wide outage. Run-Gate therefore resolves inventory for
an imported lane selection, a local sequence that references an imported
lane, or a verb whose answer covers every lane; help, `--list` and an omitted
lane never probe, and keep their stable three-column output with a stderr note
that the import was not queried. A fallback to placeholders is only safe for a
display. `doctor`, `--check-env`, and `history` / `footprint` over every lane
(including `footprint --write`) used to skip resolution, and then answered from
the declared lanes alone: a doctor that reported a clean result without
checking imported lanes, and a manifest rewritten with their entries missing,
both exit 0. Those verbs now resolve, and when the judge is unavailable they
refuse with the runner remedy instead of degrading. A named lane (`history L`,
`footprint L`) resolves only when `L` is not declared locally, so a stopped
runner never blocks a question about a local lane. Failing closed here keeps
unknown inventory distinct from an empty inventory and avoids guessing
imported names.

## Source-backed Assay identifies code as source

Internal vbpub lanes install Assay from the selected worktree with an editable
install. That source tree is not a built wheel or zipapp, so an artifact digest
would claim evidence that does not exist. Both the import check and the actual
`assay.cli` command use Python isolated mode (`-I`), which removes `PYTHONPATH`
and the working directory from ordinary module lookup. Run-gate separately
checks the consumer directory with `PathFinder.find_spec` without executing
its contents. A regular local module or package is rejected; a namespace-only
directory is allowed because Python continues searching for the installed
regular package. It then checks that the installed package spec resolves to
the selected worktree's
`assay/src/assay/__init__.py`. It also requires the verdict to have a non-empty
`assay_version` plus a full Git commit matching the commit captured in the run
record. Both checks matter: the path binds Python to the chosen source tree,
while the commit binds the verdict to the tree run-gate sampled. A source-mode
verdict without that identity or with a different commit is ERROR. The same
Python interpreter both performs the import check and executes Assay, so a
different `assay` script on `PATH` cannot replace the checked package.

The source identity comparison accepts a full SHA-1 or SHA-256 Git object ID.
That check does not change Assay's P22 snapshot source, which currently
requires SHA-1 object storage for high-rigor snapshot lanes. Run-Gate's
evidence grammar stays separate from the judge's repository-format support.

External consumers use immutable artifacts and retain the full
`judge_provenance` check. The two modes use evidence appropriate to their
input: source location and selected commit for an editable source tree, or an
artifact digest for a built distribution. Run-gate does not convert one form
into the other.

Container re-attachment also needs the launch-time identity mode. The
inflight record stores `source` or `artifact` beside the verdict path, and
schema 2 makes that field part of the recovery grammar. Current config can
change while the old container is running; reading its verdict under the new
mode could either certify the wrong judge or report a false failure. The
collector therefore uses the recorded mode, and validates the mode and both
exact lane-derived artifact paths before inventory or admission touches
Docker for a container-runner record. A schema-2 record missing its mode, or
a non-Assay record carrying Assay artifact paths, is refused rather than
being treated as a command result. A lost container does not transfer its old
mode to a fresh replacement. If the current lane has changed away from Assay,
the recorded Assay mode still causes a refusal instead of passing the
container exit code as a command result. A promoted follower preserves the
mode until `_dispatch` parses the verdict; `finish()` then records that parsed
result, and history never stores the private mode. `--fresh` deliberately
discards an old run and uses the current mode only after the operator has
confirmed the old container has stopped, and is available only when the
current lane uses an ephemeral-container environment. Host and exec lanes
have no container for run-gate to replace, so recovery advice preserves the
record until that runner's lifecycle owner confirms the named run has stopped;
only then may the stale record be removed. When an older-schema record
identifies a non-container runner, `--fresh` also refuses rather than
removing that shared runner.

When a lane changes from an ephemeral container to host or exec mode, the
current runner no longer passes through container re-attachment. Starting it
without checking the old container could overwrite the shared verdict path, so
preflight refuses that container record before inventory, admission or lane
execution. The prior container's lifecycle owner confirms it has stopped
before the operator removes the record.

Recovery ownership must be checked before Assay inventory and sequence
admission because both can cause Docker side effects before a lane starts.
The preflight walks every sequence node and member, and refuses a record at a
sequence's own name because that lane has no runner to re-attach to. It also
refuses foreign-runner records before inventory, even with `--fresh`; that
flag authorizes replacement only for the current lane's ephemeral container.

The same closed-contract principle applies to process status. A raw command
status is preserved in `LaneResult`; run-gate returns only PASS 0, FAIL 1,
ERROR 2, NOT_RUN 3, or BUDGET_EXCEEDED 4. This prevents a command's code 2 or
3 from being mistaken for a run-gate refusal. ERROR means the gate could not
produce a judge result; NOT_RUN names a precondition that prevented the judge
from starting; a hard lane budget has its own status. `--json` and the human
summary carry the verdict and raw code so callers need not infer them from
stderr text.

See [the normative mapping](../SPEC.md#2-cli-contract) and [migration
instructions](../CONSUMERS.md#closed-results-and-runner-mode-migration).

## The judge is provided by the gate, not the image

A language image owns a toolchain, not a verdict. `tester-unified-rust`
deliberately ships neither pip nor Assay, so the first Rust lane could only
reach the judge through a per-lane `PYTHONPATH=<worktree>/assay/src:...`
incantation. That route works, and it has two structural defects: every
language lane would re-derive it, and the LANE's own shell — not the gate —
decided which Assay judged it, so nothing on disk could answer "which judge
produced this verdict" except that shell text.

Run-Gate owns mounts, cgroups, images and verdict records, so it owns the
judge. A lane declares `judge = "assay"` (one string, closed vocabulary, legal
on a `kind = "command"` lane with an `ephemeral` environment) and the gate
does the four things the shell used to guess at:

1. **Mounting.** The judged worktree is mounted read-write; the judge is two
   subtrees of it (`assay`, `libraries/cowtree`), so they are overlaid
   read-only at their own paths, dual-mounted like every other path. What
   makes the overlay effective is the DESTINATION, not the argv order —
   **measured, not assumed**: Docker orders bind mounts by destination DEPTH,
   and two mounts at one destination are refused outright as
   `Duplicate mount point`. A deeper destination inside a judge tree wins for
   that subtree (or fails container start when the path does not exist there).
   So Run-Gate does not rely on ordering at all: it refuses, before
   `docker run`, any other mount — the lane's own set,
   `RUN_GATE_EXTRA_MOUNTS`, the CoW root, the KSM preload, the observer
   socket — whose target is at or under a judge tree. (The decision this
   replaced was a comment claiming "a later bind mount wins"; that claim was
   wrong, and an oracle that pinned argv ORDER would have certified it.)
2. **Environment.** `PYTHONPATH` is prepended (never replaced) with the
   judge's three import roots, `RUN_GATE_JUDGE_PYTHON` names the interpreter
   resolved in-lane, `PYTHONNOUSERSITE=1` keeps an image's user-site copy out
   and `PYTHONDONTWRITEBYTECODE=1` keeps the read-only tree unmodified. The
   values are exported by the lane's own shell, not by `docker run -e`, so
   the same construction serves every image and a dry run describes exactly
   what a live run would do.
3. **Proof.** `find_spec` (no package code executed — the technique
   `assay_source_setup` already uses for source-mode Assay lanes) resolves
   `assay`, `assay_analysis` and `cowtree` and requires every origin to be
   one of the provided entries. Without it the export is a *request*: an
   image that already carries an Assay would silently judge with its own
   copy, and the recorded identity would describe code that never ran.
   When it refuses, the message names the MODULE and one of the three answers
   `find_spec` can give — the origin file, the namespace locations that
   shadowed the tree, or that nothing of that name is importable — because a
   refusal that printed a bare `None` (the first cut did, on a shadow directory
   in a real lane) is a false statement where a diagnosis belongs. Acceptance
   stays file-origin: a namespace portion imports nothing and cannot be a judge.
   The two in-lane refusals end on a code RUN-GATE RESERVES, and the gate maps
   that code to ERROR before it reads the lane's `exit_map`: the entity that
   emits a refusal owns its meaning, so "the judge was not provided" cannot be
   reported as a PASS or as a failed LANE depending on what a lane author
   happened to write. A lane that tries to remap the reserved code is refused
   at load — otherwise that entry would be legal and inert (the RG-32 shape).
4. **Identity.** `commit` (the judged tree's HEAD, i.e. exactly what the
   read-only mount contained), `version`
   (`git describe --tags --long --match assay-v*` — Assay's own tag grammar —
   or `null` WITH the reason stated, never a guessed number), and `dirty`
   (`git status --porcelain --ignored=traditional` scoped to the judge trees,
   forced to show untracked files, because the plain command both hides
   IGNORED build artifacts and obeys a repository's own
   `status.showUntrackedFiles=no`; regenerated bytecode caches
   (`**/__pycache__/**` and `**/*.pyc`) are EXCLUDED —
   `--ignored=matching` answers an ignored directory as one `!! <dir>/` entry
   that no pathspec exclude can remove, so a worktree where the judge ran on the
   host would warn DIRTY on every lane; `null` — with `dirty_source` stating the
   failure — when Git could not answer, never folded into "clean"). Recorded
   in the run record and therefore in `history`, so a verdict can be audited
   against the judge that produced it. It is derived at the preflight (where
   a refusal belongs) and RE-DERIVED at the container's own start, disclosing
   the difference, because the mount holds the working tree as it is then; the
   inflight record carries it, so a re-attach reports the judge the run STARTED
   with rather than today's checkout.
5. **Disclosure, and why its `flush` is a contract.** The identity line and
   its warnings are written with `flush=True`. That is not a habit: Run-Gate's
   stdout is a PIPE whenever a caller consumes it live (a controller, a gate
   wrapper, CI), and a pipe is block buffered — unflushed, the line naming the
   judge can arrive after the container output it is supposed to precede, and
   a lane that then hangs shows none of it at all. The oracle therefore
   records `write`/`flush` ORDER on a stream rather than the text, because
   text is identical either way: `flush=True` is pinned, not assumed. The same
   rule covers both warnings and a sequence's per-member line.
   **Bytes, not decoded text, where a decode could fail.** The dirt question
   is answered from `git status`'s BYTES (only "did it report anything" is
   asked), so a `core.quotepath=false` repository with a non-UTF-8 path inside
   a judge tree still yields a stated answer instead of a `UnicodeDecodeError`
   that no `except OSError` would catch. `git describe` is the one place a
   decode is unavoidable, so there it is STRICT and its failure is STATED
   (`version: null`, reason "a release tag whose name is not valid UTF-8") —
   a `replace`d character would instead let a non-UTF-8 tag satisfy the
   release grammar and record a version string whose bytes are not the tag's.

**Why no install step.** The source-mode path for `kind = "assay"` lanes
installs the package with pip and needs a writable tree; that is why such
lanes carry a per-worktree editable install and cannot run under
`network = "none"` with a no-pip image. Assay source is stdlib-only, so the
provider mounts it and prepends `PYTHONPATH` instead — no pip, no wheel, no
fetch, nothing written into the judge. The mount IS the install.

**Why the source is derived, not declared.** In-repo consumers follow
`assay/docs/INTERNAL-CONSUMERS.md`: the same-repository boundary is the
judged worktree's own `assay/`, so a `source =` key would be a second spelling
of an owned fact (the same reason `R-35` forbids a second reading of the
comparison base). The external boundary already exists as `kind = "assay"`
with `assay_command` + `pins`; a provider table offering a wheel or an OCI
image has no consumer and would duplicate that contract.

**Why the refusals are refusals.** A judge that cannot be provided is
NOT_RUN/`external-missing` BEFORE admission, locks or a container, naming the
missing path — and a native SEQUENCE asks that question at its own start for
every judge member, because a member is otherwise its own invocation and the
precondition would surface only after the members ahead of it had already
spent their budgets. The temptation is a warning that runs the lane anyway and
marks the verdict "unjudged"; that is a verdict-shaped artifact whose judge
silently did not run, which is the exact false-certification class this project
exists to remove. `python3` missing in-lane and an `assay` resolved elsewhere
are refusals on Run-Gate's OWN reserved code (never a fallback interpreter, and
never an exit code the lane's `exit_map` can reinterpret): the same rule as a
default without a source (`AGENTS.md`, "Defaults and fallbacks are hazards").

**Why `exec`/`host` are refused at LOAD, by the run-time resolver.** Run-Gate
can only mount into a container it starts. An `exec` runner is someone else's
persistent container and a bare-host lane has no mount boundary at all, so
"supported by luck of that environment's PATH" is the alternative — an
environment-dependent verdict nobody can reproduce. The refusal is decided at
load with `resolve_environment` — the SAME function every runner calls — not by
peeking at one config file, precisely so a lane inherited from
`run-gate.root.toml`, an undeclared name or a legacy `host`/`bare-host` name
cannot pass a load-only reader and then fail at run time. Two-levels of
validation remain: the runtime preflight is the belt for a config this client
did not load.

**Boundaries deliberately kept.** `kind = "assay"` lanes are byte-identical
(they keep their own installed/pinned judge and their own
`judge_provenance`); the `hostobs` interim route is NOT migrated by this
change; and this feature says nothing about the comparison base, which remains
delegated (`--base` / `{base}`) or derived exactly as before. See the
[design note](DESIGN-judge-provider-2026-11.md) for the rejected
alternatives and [consumer recipe](../CONSUMERS.md#run-gate-provided-assay-judge-rg-285).

## Sequences own the whole composite

A shell `&&` chain returns the wrapper command's status. That flattens a
nested gate's result and makes wrappers reimplement stop policy, worktree
forwarding, base selection, and history. A native `kind = "sequence"` keeps
the members and order in run-gate's lane model. It runs members serially,
records each result, and carries one admission ticket across the composite.

The sequence resolves its request base once. `[project].trunk` only supplies
a base when HEAD is a merge commit on that declared local branch; the first
parent is the base. A non-merge trunk HEAD has no post-merge change set, so it
is NOT_RUN with `no-base`. The resolved commit is passed only to member lanes
that request it. This avoids comparing different members against different
moving refs during one composite.

A sequence declares no environment of its own, so a preflight that walks lanes
and asks each for one has nothing to ask. `doctor` therefore walks a
sequence's members instead (RG-103) and reports each member with its
environment facts. The walk treats the lane table as untrusted input: a missing
member, a cycle, an empty member list or an environment-less member is a named
`[FAIL]`, because a preflight that raises `KeyError` hides every other finding
and one that silently skips a lane certifies something it did not check.

## Selective requests stay with the selected lane

Assay's `--reuse-from`, `--rejudge`, and `--rejudge-outcome` describe one
specific R2 rerun. run-gate accepts them only on a single assay lane and
forwards them only to that judge invocation; a sequence cannot accidentally
apply one candidate selection to every member. Command argv is closed by
default. A command must declare `accepts_args = true` before arguments after
`--` are appended, and composites refuse those arguments because their member
argv has separate ownership. The [consumer examples](../CONSUMERS.md#selective-lane-requests)
show both entry points.

Selective flags also require an inventory version that proves the requested
Assay feature is available. Internal lanes install the selected worktree's
Assay source, whose setuptools_scm identity is `X.Y.Z.devN+g<revision>` and
may carry a `.dYYYYMMDD` dirty-tree suffix. Run-Gate accepts that complete
source identity or a stable `X.Y.Z` release (with an optional leading `v`),
then compares the release part with the feature floor. It refuses an opaque
version, partial development identity, stable release with local metadata,
or development build at the floor itself. This keeps source-backed development
lanes usable without treating a guessed or incomplete version as evidence.
The [consumer guide](../CONSUMERS.md#selective-lane-requests) lists the floors
and exact accepted forms.

## Docker names order daemon-wide admission

An OS lock file coordinates only processes that share its filesystem. A host
shell, a devcontainer, and CI can all reach one Docker daemon while seeing
different filesystems, so run-gate allocates a ticket by attempting
`docker create --name ciu-res-gates-N`. Docker's name uniqueness is the shared
compare-and-swap. A conflict causes a fresh listing and retry; the ticket
number is the highest visible ticket or tombstone plus one.

Releasing the highest ticket starts its `/bin/true` container and waits for
it to exit, leaving a tombstone so a later gate cannot reuse the number. A
lower ticket can be removed once a higher number is visible. The published
count is a separate `ciu-admission-N` object, replaced by generation with
same-daemon `docker create --name` allocation. This mode is opt-in and count
only; resource governance stays independent.

Docker may ask systemd to auto-create a misspelled slice, which then reports
`LoadState=loaded` despite having no installed unit file. Where run-gate can
reach host systemd, it also requires a non-empty `FragmentPath`; containerized
gate clients rely on their outer launcher to verify the host unit before
launching.

An owner tuple includes boot id, pid, start ticks, and PID namespace inode.
A reader may prove an owner dead only when host, boot id, and PID namespace
match its own view. A different namespace is unknown and remains live until
the wait or run deadline; this avoids reclaiming a live ticket by mistaking
an invisible pid for a dead process. The cross-tool label contract is pinned
in the shared `tests/fixtures/admission-label-grammar.json` fixture so the
later CIU port can compare the same bytes.

Each lane's elapsed budget starts after the runner locks are held and count
admission succeeds. Waiting for another gate to release its ticket therefore
does not consume the lane's own execution budget.

## Status uses the authoritative host signals

The selected project's inflight file answers which lane and checkout wrote a
run record. It is useful context, but it is per worktree and can outlive its
owner. The exec lock answers a different question: whether any run-gate
process currently holds or waits for the exact persistent runner. The lock
file's contents are intentionally empty, so status matches its device and
inode against `/proc/locks`; a caller-side wrapper lock cannot stand in for
it because invocations that bypass the wrapper still take run-gate's lock.

Admission tickets answer the host-wide queue question for ephemeral as well
as exec lanes. They are read from the shared Docker daemon and decoded with
the same label grammar the allocator and future CIU port use. Status never
reaps, repairs, or starts anything. It shows project scope for inflight
records and host scope for locks and Docker tickets, and marks a source
unknown when it cannot read it. A partial answer exits with the closed ERROR
code so an unavailable `/proc` or Docker response cannot look like an empty
queue. `doctor` checks admission setup only when the project switch is on;
the image check is `docker image inspect`, with no ticket container probe.
When a visible publication has unreadable identity labels, doctor names it
and does not recommend `admission set`: that command refuses to replace an
object whose ownership cannot be verified.

## Progress is scoped to the current Assay run

The daemon's watch and Run-Gate's local silence timer cannot both be verdict
authorities at once. The daemon can pause its liveness clock under measured
pressure; a local timer running alongside it could call the same healthy lane
stalled. Run-Gate uses the local timer only after the watch transport is
unavailable, and reconciles a terminal daemon kill from the stopped session
summary when the lane exits before its last stream event is read. A shared
exec or bare-host cgroup without an explicit placement request cannot be a
kill target, so its daemon policy reports and leaves the declared local
watch in charge.

Assay keeps progress in an append-only JSONL file so a later `--resume` run
does not erase the earlier diagnostic history. Each invocation begins with a
`run` event; that record is the attribution boundary for every later event in
that invocation. Run-Gate therefore selects candidate events only after the
latest valid `run` header. If an already-running watcher sees another header,
it discards its previous candidate, ETA, and silence baseline before observing
the new invocation. The progress file is never truncated as a monitoring fix:
truncation would discard Assay's diagnostic history without addressing the
consumer's attribution mistake. Streams from older Assay versions without a
`run` event retain the previous whole-file behavior.

This boundary matters especially when a campaign is resumed after a budget
limit. The old run may have judged hundreds of candidates; those records are
still useful history, but they are not evidence that the new process has
started making progress. Reporting them as current can produce a false ETA or
let a stale event seed a silence timeout. The reader treats progress as
run-local telemetry; it does not change the Assay verdict. Assay also keeps
`candidate_index` campaign-wide while restarting `elapsed_s` at each `run`
header. Run-Gate counts candidate events in the active segment for rate and
uses `pending_total` for the remaining-work ETA when that field is present;
for a stream with a `run` header, an absent, invalid, or inconsistent
`pending_total` suppresses the ETA instead of falling back to a campaign
index. Only legacy streams with no `run` header retain that fallback. Dividing
a resumed campaign index by the new invocation's elapsed time would report an
artificially fast rate.

See [SPEC.md §5](../SPEC.md#5-execution-contract) for the normative reader
behavior.

## Liveness is evidence, not a verdict

An R2 mutation run has a baseline phase before Assay emits its calibrated
`plan` event. A fallback that starts watching only at `plan` leaves that
baseline unbounded; a fallback that treated a bare `run` header as activity
would instead time out valid R0/R1 runs that have no candidate stream. The
fallback therefore follows the events of the newest `run` segment in order:

```text
run header
  └─ command_started / command_running  → 300 s minimum idle bound
       └─ command_finished              → R2 lanes only: a 600 s bound while
            └─ plan                        awaiting the plan, then
                 │                         max(300 s, 3 × advertised cadence)
                 └─ candidate events    → each one resets the idle clock
verdict_written                         → nothing left to wait for
```

The heartbeat is a pure time-based tick Assay writes while its own command
runs (B064), so a silent baseline is genuinely silent; run-gate requests its
interval (`--progress-heartbeat 60`) rather than trusting a default, and
refuses an assay lane's `stall_timeout` below twice that. The tick exists for
the command phase ONLY. After `command_finished` an R0/R1 judge parses
coverage and judges changed lines and writes nothing (silences of up to 253 s
measured in real cmru R1 streams), so a bound there would kill healthy lanes;
the post-command bound is armed only when the judge inventory proves the lane
declares R2, i.e. a `plan` will follow. That window is NOT short: an R2 lane
runs its R1 judge between `coverage_parsed` and the sweep's `plan`, silently
(253 s measured on cmru-class trees; the 0.6 to 3.3 s gaps seen in 25 other
streams are tree-dependent, not a guarantee), so the R2 window is 600 s, more
than twice the measurement, and exists to catch a wedge. If R1 fails no plan
ever comes and the bound runs to `verdict_written`. When the declaration cannot
be proved, no post-command bound is applied (the pre-existing behavior) and one
line says so; never a guessed bound. Asking Assay for a judge-phase heartbeat
would let this window shrink. The previous
`run` segments are fenced off (see above), and during an automatic bound host
memory PSI `full avg10 > 5` pauses the clock: pressure-affected time is not
silence.

Liveness is not measurement, so disabling profiling does not disable the
assay lane's watch. A daemon watch is preferred; a missing or failed one falls
back to this stream. On a bare-host lane the fallback polls the exact child
with `wait4(WNOHANG)` at the progress cadence and later reaps the same child
with `wait4`, so the child's rusage survives. A watch that raises or a daemon
watch that cannot be re-attached is disclosed and degrades to ordinary
waiting; a broken diagnostic stream is not evidence about the child.

The daemon may report `unknown` when its monitor cannot make a trustworthy
liveness assessment. Run-Gate records that informational state without a
stalled warning and keeps consuming the stream, so a later `killed` verdict
still reaches the lane's declared stall path.

Most importantly, an idle-bound expiry is only an infrastructure interruption
of an incomplete run. It is never a mutant kill/survive classification or a
product PASS/FAIL. Resume the same judged tree and keep Assay's candidate
records; elapsed wall time and host scheduling are not correctness oracles.

## Every watchable lane is bounded, and which signal is never guessed (RG-320)

P1 of `docs/design/no-time-budgets/DESIGN.md` had to answer one question before
any cap could fall: *which* silence can stop a lane, and how long is too long.
The design's answer is the operator's: a cap may fall only where a watch exists,
so the watch came first and no cap fell (that is P2).

Three choices, each of which had a plausible alternative:

- **The default is 300 s for a COMMAND lane, and it names itself.** A lane that
  declares no `stall_timeout` is armed with `DEFAULT_STALL_BOUND_SECONDS` rather
  than left unbounded, because "declared nothing" used to mean "nothing stops
  it". The rejected alternative — require a declaration — makes a first-ever
  lane unwatchable at exactly the moment nobody knows its cadence. 300 s is the
  operator's answer to the design's Q4; it is never lower than `3x` a published
  cadence, which is why an ASSAY lane keeps `max(300, 3x cadence)` (or 600 s
  between `command_finished` and the R2 `plan`) — the bound RG-7 already armed
  it with, so for those lanes P1 changed the disclosure, not the number. The
  disclosure line and the run record say `declared`, `auto`, or
  `auto-derived` — the last for an assay lane, whose bound is a RULE and is
  published as that rule (`ASSAY_AUTO_BOUND_RULE`) instead of as one number
  invented before the lane ran, so an operator can tell a number they chose from
  one this tool chose.
- **One signal per kind, read from the declaration, never inferred per path.**
  A container command lane's silence is `docker logs -f`'s arrival age; an exec
  or bare-host command lane has no container log, so P1 gave it the arrival age
  of its own child's stdout (`OutputTee`). The rejected alternative was reading
  the lane's `log_path` file from a thread: the child may buffer, and
  `OutputTee` already holds the true in-process arrival event. The mode that
  chooses between them is stamped when the lane set is merged (`merge_lanes`),
  because the follow/re-attach paths no longer hold a resolved environment and
  would otherwise hardcode the container signal — the exact class of silent
  wrong answer this project files as a false certification.
- **Pressure pauses only an AUTO bound.** An auto bound is this tool's guess, so
  host memory `full avg10` PSI above 5 pauses its silence clock; CPU contention
  and IO PSI alone never do. A declared number is the operator's own and is
  never paused (the same rule `ProgressWatch` already followed).

What the default could not fix is stated rather than hidden: a child that blocks
on its own stdout buffering is silent for its whole run under this definition of
progress. That lane declares its own `stall_timeout` with the measured reason;
widening the default for it would make the default useless for every other lane.
A sequence lane has no signal of its own by construction — its members carry the
watches — so the key is refused there by name rather than accepted and inert,
which is the shape this project calls RG-32's lesson.

## Explicit placement of Run-Gate's own scratch

Run-Gate creates short-lived private directories for its sanitized Git-config
overlays. The existing allocation first tries `tempfile.gettempdir()` and then
the checkout's `.run-gate/tmp` when the temp candidate cannot be used or
mapped to the host. Keeping that sequence when no key is set preserves the
working `/tmp` behavior and its recovery path.

`[defaults].temp_root` is an explicit choice for a runner-side directory. The
project value wins over the central value; there is no lane or CLI setting,
because the overlays belong to the Run-Gate process rather than to a test
lane. A declared directory must already exist, be real and writable, and be
under a host bind mount if Run-Gate runs in a container. Run-Gate verifies
that with the same `physical_path()` mapping it uses for Docker sources and
tries to create the private root before a lane starts. If either check fails,
it refuses instead of reverting to `/tmp`: a successful run under the wrong
scratch policy would hide an operator's placement error. `doctor --prune`
scans the resolved directory as well as system temp so both new and older
scratch remain reclaimable. This setting does not choose Assay's durable
`state_root` or its snapshot `TMPDIR`; those
paths have separate owners. See [the consumer recipe](../CONSUMERS.md#private-run-gate-scratch-root)
and [the schema contract](../SPEC.md#3-config-schema-both-files-schema_version-must-equal-1).

## Assay resume state needs an environment-owned mount

Assay keeps verdict and progress beside the judged project for this run, but
mutation resume state must outlive a CIU-managed worktree. run-gate therefore
passes `--state-dir` under the checkout that owns the shared Git directory,
keyed by the project's path there. This keeps retries resumable after the
worktree is removed.

A worktree-owned runner may mount the worktree and `.git` separately. Docker
can create the missing repository parent as `root:root 0755`; the non-root
lane user then cannot create `.run-gate` under it. Creating that directory
inside the runner would make the immediate run pass but keep state in the
container's writable layer, which is lost when the runner is recreated.

Run-Gate creates its default checkout-owned `.run-gate` directory before a
live ephemeral container or bare-host Assay lane probes it. A symlink or
another object at that path is refused. An explicitly configured `state_root`
is an environment-owned mount and must already exist; Run-Gate does not
invent it. The root is then checked in the lane's own environment and must
be writable by the lane user. When keyed state directories already exist, the
deepest existing directory on that path must also be writable. `doctor`
reports a creatable but absent default `.run-gate` root as `[SKIP]` in
`ephemeral` and `host` environments; a known invalid parent fails. It neither
creates the root nor pretends it can certify the future lane user's access.
The first live lane in those environments creates the root and checks access.
A configured `state_root` or an `exec` environment is checked
through its declared runner, never by host-statting a container path.
When the default `<checkout>/.run-gate` path is not mounted there, the result
is NOT_RUN/`state-mount` with the required read-write mount named. A container
environment can set `state_root` when its durable mount uses another path;
`doctor` checks that path once per assay environment. The test command's
temporary path and `GIT_CEILING_DIRECTORIES` are derived from this same
selected state path; a fixed `/worktree` path would be wrong in a differently
mounted checkout. Run-Gate creates keyed per-project
descendants only beneath the checked root.

**Why the judge does not always get `TMPDIR` (RG-98).** An assignment before
the Assay command lands in the judge's own environment, and Assay allocates its
snapshot scratch from `TMPDIR`; the snapshot must not see its own scratch, so
Assay refuses a scratch root inside `repo_top`. RG-85 pointed `TMPDIR` at the
state root so pytest's temporary files land on a mounted path, which for the
default in-repo root also pointed Assay's scratch into the repository: every
snapshot-isolated lane failed before R0. Two fixes were considered. (a) Refuse
that combination in preflight and require an external `state_root`: rejected,
because it turns the default configuration into a refusal, probes the judge on
every run, and has no remedy at all for a bare-host lane (`state_root` is
forbidden for `mode = "host"`). (b) Keep the judge's environment free of the
in-repo path and give the test command its own channel: chosen. The state-root
path is always exported as `RUN_GATE_TMPDIR` (a name Assay does not read), and
as `TMPDIR` only when it is outside the judged worktree, where it is harmless
to Assay and keeps existing `env_passthrough = ["TMPDIR"]` lanes working. In the
in-worktree case the consumer maps `RUN_GATE_TMPDIR` onto the test command's
`TMPDIR` with Assay's own `required-env:` infrastructure fact; Run-Gate cannot
scope an environment variable to a grandchild process itself, and does not
parse `assay.toml` to guess. The cost is one `assay.toml` line for a lane that
needs the state path as `TMPDIR`; the saving is that no lane can ERROR before
R0 on scratch placement. See the
[consumer contract](../CONSUMERS.md#resume-progress-and-durable-assay-state)
for the config and mount requirement.

In-repository project keys keep their relative path so existing resume data
remains addressable. Projects outside the checkout use a separate namespace
and the SHA-256 digest of their resolved path. Replacing `/` with `-` is not
injective: `/a-b/c` and `/a/b-c` would share one state directory.

## Keep failed assay evidence outside short-lived worktrees

Assay writes its current verdict and progress under the judged project. A
retry intentionally overwrites those paths, and a CIU-managed worktree may
then be deleted. On a failed assay result, run-gate copies the current files
to the checkout's `.run-gate/failed/<lane>/<run_id>/` archive before the next
run can replace them. The archive is git-ignored, owner-only, and bounded to
ten entries per lane. A short digest is printed at the point of failure so
the operator can see the first failing node ids without opening the full
transcript.

## The closeout is evidence, never a verdict (B108 phase 2)

After an assay lane Run-Gate runs Assay's campaign analysis and retains its
text and JSON. Three rules, each answering a way this could have gone wrong.

**It cannot touch the result.** The lane's exit status is captured by the
script before the analysis starts and re-raised after it, so no analysis
failure (a nonzero exit, a judge that predates `analyze campaign`, a timeout)
can leave the shell early with its own status. On the host the lane's
`LaneResult` is already final when the closeout is read; the closeout reads it
for one comparison and returns a separate record. A closeout whose verified
verdict differs from the lane result is `invalid`, not a correction: the lane
result is computed from the verified verdict by Run-Gate and nothing the
analysis prints can promote, demote or mask it.

**It never guesses.** The analysis receives the exact verdict, progress, state
directory, request base and judged commit the run itself was given, and runs
under the same judge command in the same environment. `--verdict` and
`--command-exit` travel together and only when a verdict file exists, because
a command exit has nothing to bind to without one, and a progress stream is
never promoted to a verdict. A `kind = "command"` lane that wraps `assay run`
is not analyzed: its artifact paths are not facts Run-Gate holds, and
declaring them would need a new public key, and Assay's A-497 decides that for
this release there is none: command lanes have no opt-in, and nothing is
inferred from argv. The gate log is not handed to the analysis either: it is a
host file outside the lane environment, and the retained closeout is filed
beside it under the same run id.

**Each condition keeps its own name.** The closed set is `complete`,
`incomplete`, `evidence_error`, `unavailable`, `invalid`, `retention_error`
and `not_applicable`; the first three are Assay's own status and the rest
describe the closeout itself. Absent or zero-byte output is
`unavailable`, not an empty campaign (the script's own redirections create
empty files when the judge crashes, so emptiness proves nothing). Output that
is another lane's or commit's, whose text disagrees with its JSON, or whose
exits are not the ones its status documents is `invalid` and still retained for
forensics. A refusal from the analysis is `evidence_error`, its own result, not
a lane failure. A lane whose verified claim set (every entry computed and verified by Assay,
with a recognized unique rigor, a recognized status and a string-or-null
reason code, the same checks the observer-refusal rollup makes) has no R2
claim has no campaign (`not_applicable`); a malformed, unverified or partial
claim set proves nothing, because `assay_lane_result` does not validate
general claims, so it is analyzed. An unverified R0/R1 list must not be able
to say "no mutation judgment". The
decision comes from the verified verdict rather than from an inventory read (`R-38`'s
rule against a second reading of an assay-owned fact still stands). Stale
closeout files are deleted at script start, so a lane killed mid-run cannot
inherit an earlier run's. A lane stopped by its budget has no closeout; the
operator runs `assay analyze campaign` on its progress directly.

## Combined resource settings

Run-Gate keeps its settings in the existing `resources` table instead of
adding separate bind and I/O tables. That table has one precedence order:
CLI override, lane, project, environment, central, then the shipped default.
Consumer values stay under closed consumer subtables and are translated to
their own prefixed environment variables; run-gate-owned values such as
`io_sync`, `ram_target` and `candidate_ram` are never forwarded raw.

`[resources.cowtree] mode` is translated to `COWTREE_MODE`. With `mode =
"auto"` and `MDT_COW_ROOT` present, an ephemeral lane receives a same-path
bind and the unchanged path value. Run-Gate validates the spelling of that
root but never stats or translates it: the value belongs to the host mount
namespace, while the target process may run in a different one. The bind uses
Docker's `--mount type=bind` form so a missing source is refused instead of
silently created as an empty directory. Commas, colons, and newlines are
refused in `MDT_COW_ROOT` and repository bind paths before any Docker call,
because the mount arguments cannot safely represent them. Extra-mount paths
reject commas and newlines; their colon remains the list separator.

The fsync knob is owned by Run-Gate end to end. `strict` is the default and
adds no preload. `durable` is lane-only and cannot be weakened by a lower
scope; every `--io-sync` override, including `strict`, is refused on a durable
lane. `relaxed` is limited to ephemeral lanes. The
selected image must carry `org.vbpub.tester.eatmydata-lib`; Run-Gate uses that
image fact to write a lane-scoped preload file and mounts it read-only at
`/etc/ld.so.preload`. This avoids accepting a caller-supplied library path,
keeps the default image behavior unchanged, and lets the loader apply the
shim to the lane's dynamic processes. A CLI-selected I/O or CoW override is
recorded and excluded from history. History retains one measurement per
`(lane, commit, io_sync)` so relaxed and strict timings are not collapsed;
`[history].keep` bounds the total number of measurements across I/O modes.
A sequence with members on different I/O modes has no single aggregate mode,
so its aggregate record is excluded from history while each member retains its
own measurement.

vbpub opts into `relaxed` at environment scope for the shared
`tester-unified` environment and CMRU's separately declared `cmru-mutation`
environment. The general default remains `strict`; environment scope avoids
making host-mode lanes refuse, and each durable lane's own declaration wins.
The W0 host A/B reduced device flushes by 97% for CMRU's full coverage lane and
74% for cli-extended, with lane fsync counts dropping to zero. The functional
results matched and wall times were inside the measured noise band, so the
change reduces shared IO work without a measurable wall-time gain on r1002.
The [consumer guide](../CONSUMERS.md#combined-resource-settings) shows the
configuration and its durability boundary.

`ram_target` accepts a size or a percentage, and `candidate_ram` accepts a
size on a lane. For native R2 auto selection, `ram_target` is the memory
budget and `candidate_ram` is a declared per-candidate floor; neither is
forwarded to Assay. Configure `ram_target` in TOML; there is no
`--ram-target` command-line option.

## KSM preload

KSM only merges pages from processes that opted in with
`PR_SET_MEMORY_MERGE` or `MADV_MERGEABLE`. CIU already owns a libc-free
preload shim and caches its compiled library; Run-Gate reuses that contract
instead of creating a second C implementation. The single runtime library
ships in tester-base at `/usr/local/lib/ksm-optin.so`, and the image
advertises the absolute path in `org.vbpub.tester.ksm-optin`. tester-base
keeps a synchronized copy of CIU's source and tests byte equality against
`ciu/src/ciu/data/ksm-optin.c`; the tester-base source hash covers both
inputs. Run-Gate never carries a copy of the C file or guesses the library
path. CIU's current raw-syscall implementation is x86-64-specific, so
tester-base advertises the label only on amd64; ARM64 remains usable without
KSM until CIU provides that architecture's implementation.

An ephemeral lane defaults to KSM when the image has that label. Its path is
validated and combined with eatmydata, when selected, in one generated,
read-only `/etc/ld.so.preload` bind. This composes the loaders' library list
and avoids mounting two different files on the same target. An absent KSM
label is a compatibility case: Run-Gate emits one notice and continues
without injection. Docker's `No such image` result takes the same path, so
the usual pull-on-run behavior remains available; unrelated inspect failures
and malformed labels remain errors. The constructor is silent whether
`PR_SET_MEMORY_MERGE` succeeds or fails. It writes no child stdout or stderr,
and has no verbose-banner setting, because the preload runs inside every
dynamically linked child process.
The setting order is CLI, `RUN_GATE_KSM`, lane boolean, project defaults,
central defaults, then built-in true, matching CIU's
`governance.resolve_ksm_optin` and `cli_registry._KsmAction` policy.
Command-line and environment one-run overrides are recorded and excluded
from history.

The measurement is deliberately labeled best-effort. Run-Gate samples the
host-wide `/sys/kernel/mm/ksm/pages_sharing` counter and reports the greatest
increase observed while the lane container is alive; another host workload
can contribute to the same delta. The run record stores the effective setting
and sample count with the measurement. It is useful for checking that KSM is
active and for broad comparisons, but it is not a process-attributed count.

The measured workloads explain why KSM is the default with a specific opt-out.
The identical anonymous-page probe gained about 91,824 shared pages (359 MiB).
Pytest workers shared about 1 MiB from roughly 390 MiB anonymous, so ordinary
pytest lanes gain little. A lane that needs a different memory policy can set
`ksm = false`, and a one-run comparison can use `--no-ksm` or
`RUN_GATE_KSM=0`. See the [consumer instructions](../CONSUMERS.md#ksm-opt-in).

## Native R2 worker selection

Assay <= 12.1.1 includes `jobs_max` in judge identity, so changing it
invalidates finished-candidate state. Assay >= 12.2.0 keeps reusable finished
records when only resource settings change; changes to tests, sources, `argv`,
`env`, or Assay version still invalidate. See the [versioned identity rule](../CONSUMERS.md#native-r2-worker-selection).

Internal source-backed lanes install Assay from the selected worktree, so a
new tester image or Run-Gate wheel cannot replace an old checkout's judge.
The supported restart preserves the project's declarations and tests in a
reviewable commit that changes only `assay/`; explicit carry-over then records
why the judge-only upgrade cannot change outcomes. See the
[old-checkout restart recipe](../CONSUMERS.md#restart-an-old-source-backed-checkout-after-a-judge-upgrade-rg-270).

Choose the ceiling from available CPU and measured per-candidate memory. On a
four-core host, cap at three to reserve one core for the host and sampler; use
candidate RSS p95 and the lane memory budget to bound the workers. If RSS
history is unavailable, use an evidence-based `candidate_ram` estimate. Run-Gate
`jobs = "auto"` applies those CPU and memory limits up to `jobs_max`.

Assay 11.0.0 accepts an explicit `assay run --jobs N`, validates it against
the native lane's `judge.mutation.jobs_max`, and refuses parallel execution
unless its prepared workspace advertises `cheap_clone`. Assay never derives
`N`. Run-Gate checks `assay_version` from the inventory before forwarding the
flag. Older or unknown versions keep auto and explicit one-worker requests
serial without the flag; an explicit count above one requires Assay 11.0.0.
Run-Gate owns the choice only when a native R2 lane declares `jobs` or a
caller uses `--jobs`; an omitted option preserves Assay's existing one-worker
default and Run-Gate does not add `--jobs` to the argv.

`jobs` accepts a positive integer or `"auto"`. The CLI overrides the TOML
lane value. Auto calculates:

```text
max(1, min(jobs_max, floor(cpu_cap * r2_oversubscribe),
           floor(memory_budget / candidate_RSS_p95),
           candidates_remaining))
```

`r2_oversubscribe` (RG-266, default `"1.0"`, recommended opt-in `"1.5"`) is
explained in [Oversubscription and shard instances](#oversubscription-and-shard-instances-rg-265-rg-266).

The CPU cap is an enforced `resources.cpus` declaration on an ephemeral
container lane, from the lane or its environment, bounded by visible CPU
affinity. With no declared cap, auto uses one worker even if the probe sees
every host core. `docker exec` and host subprocesses cannot apply Run-Gate's
CPU setting, so their auto cap is also one. The memory cap is the enforced
lane `resources.memory` (or legacy lane `memory`) value for ephemeral
containers. A persistent `mode = "exec"` lane may use the target container's
own observed `memory.max`; other observed limits, including host RAM, do not
raise auto. Without an enforced lane memory cap, auto uses one worker. The
configured `ram_target` sets the budget within the enforced cap.

Candidate RSS is the nearest-rank p95 of Assay candidate `peak_rss_bytes`
samples, first from completed Run-Gate history and then Assay's append-only
progress history. `resources.candidate_ram`, when declared, floors this
estimate: Run-Gate uses the greater of the declaration and measured p95. With
no history it uses the declaration alone; with neither declaration nor
history it uses the conservative 1 GiB default. The selected estimate and
source (`declared`, `measured p95`, or `default`) are disclosed and recorded.
Candidates remaining come from the matching progress plan on resume, the
latest prior plan as a new-commit estimate, or the native lane's `max_mutants`
upper bound.
Assay requires a positive worker count, so a zero candidate or memory result
resolves to one worker.

Run-Gate probes these facts in the lane environment and emits one INFO line
with the selected count and its inputs. It stores the selection in Run-Gate
evidence/history and adds candidate RSS p95 and sample count at closeout for
the next selection. An explicit count above `jobs_max` is a configuration
error. For a count above one, Run-Gate requires a successful Cowtree
capability probe; explicit requests fail closed if it cannot confirm the
workspace, while `auto` clamps to one.

The Cowtree result must match the capability Assay actually prepares. In
Assay 11.0 that is a btrfs-backed cheap clone; Cowtree's standalone reflink
backend does not qualify for native R2 parallelism. This narrower test
prevents Run-Gate from reporting a parallel selection that Assay's own
workspace preflight will reject. An `auto` request may run the capacity and
Cowtree probes during `--dry-run`; the probe is skipped for an old or unknown
Assay version and never starts the judged lane. When it runs, Cowtree may
create private metadata and temporary capability files under `MDT_COW_ROOT`.
The selected worker count does not rewrite Docker's CPU cap. It is bounded by
the enforced declaration, and the existing lane configuration remains
responsible for applying that cap.

### Oversubscription and shard instances (RG-265, RG-266)

Why oversubscription is an opt-in factor and not the default: an R2
candidate alternates CPU work with I/O (clone materialization, imports,
result writes), so one worker per enforced CPU can leave CPUs idle -- a 2-CPU
lane ran three workers at 168 % CPU and 6.2 -> 10.5 candidates/min. But a
controller shares two gate slots with other agents, and the contention of two
oversubscribed slots is not measured yet; the safe default is therefore
`"1.0"`, with `"1.5"` the documented opt-in. Memory is never oversubscribed.

Why shards are separate lane instances and the merge is strict: Assay locks
one store per run, so parallel containers need separate stores, and a shard
instance must own its container, in-flight record, artifacts and store --
keyed by the Run-Gate lane as well as the Assay lane, since several Run-Gate
lanes may share one Assay lane. The merge is the only step that turns shard
work into a whole-lane verdict, so it must not be able to lie: a missing or
foreign shard is refused, never executed in its place (a silent
re-execution would hide a lost store and blur which run judged what).
Exec-mode and `resources.shared` lanes are refused for `--shard` rather than
serialized, because N "parallel" shards that queue on one lock are worse than
an honest unsharded run.
