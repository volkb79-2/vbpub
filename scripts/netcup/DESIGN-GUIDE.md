# Netcup SCP tool design guide

## Authentication is an explicit command

The SCP API needs a long-lived OAuth refresh token, but obtaining it is a
browser-mediated device-code flow. `login` performs that flow and writes the
token to `.env`. Afterward, in an interactive terminal, it performs one
read-only server inventory request and offers only SCP internal names matching
`v<digits>` for a shared local protected-server policy. It does not create an
SSH key. Non-interactive login still saves the token and leaves the policy
unchanged.

The interactive candidates are enriched with server detail and interface
records so the operator sees the server ID, addresses, and configured rDNS
before selecting a name. If the provider or resolver cannot supply optional
presentation data, the wizard says so and still permits selecting the verified
name/ID; it never treats missing addresses as evidence that a server has no
addresses.

The policy is intentionally local rather than a claimed provider-side lock:
the SCP API has no account/server “lock” operation, and the SCP website does
not read local configuration. API commands fetch server details immediately
before acting and refuse a matching name or recorded ID. Login persists both
the selected name and ID; the ID prevents a rename from becoming a fail-open.
Invalid policy syntax or an indeterminate target response fails closed. Any
automated UI/PWMCP path must call the same
`netcup_scp_client.assert_server_operation_allowed` guard before operating on
a server; direct manual website actions can bypass the local policy.
The repository currently has no managed SCP UI flow, so this shared guard is
presently enforced by API-backed commands only; the `NETCUP_SCP_UI_*` settings
are not consumed by a repository command.
Account-level user-ISO storage and firewall policy definition are not server
mutations; attaching media, assigning a policy, power operations, task
cancellation, and Debian image installation are guarded.

The interactive `wizard` is the API-backed gather-and-install path. It resolves
the target through the same picker as normal installation, writes a complete
`target-host.<hostname>.jsonc`, asks for final confirmation, and starts the image install.
`configure` is only a compatibility alias for that wizard; it is not a
server-dependent default-recipe mode. A bare invocation prints usage and does
not authenticate or touch SSH state.

The file-driven `install` path reads exactly `target-host.jsonc` by default, or
the file supplied with `--config`. A file written by `wizard` under its runtime
directory is selected explicitly with `install --config FILE`; no path is
guessed between the two workflows. It validates the complete target locally
before authentication and key work, then submits the saved payload and follows
the task by default. `--no-monitor` is the explicit task-creation-only mode.
`sshKeyIds` and `customScript` are optional in the file: the former means no
persistent account keys are injected, and the latter means no cloud-init hook
is sent.

The operating-system installer owns customScript generation. Netcup's wizard
can consume a plain command or a JSON bundle from that producer with
`--custom-script-file`; file-driven installs send the reviewed `customScript`
as-is. The Debian-v2 partitioning plan and its root-geometry-specific offline
preview belong to the producer contract; Netcup documents the saved r1002 and
v1001 adoption commands in its [consumer guide](CONSUMERS.md#install-time-disk-plan-debian-install-v2-partitioning).
Netcup only expands the provider-neutral
`{{CONTROLLER_SSH_PUBKEY}}` marker and optionally waits for a declared
`completionMarker`. A marker is usable because its producer writes it after the
remote work it certifies has finished; a file that also controls whether that
work runs is not a completion marker. A currently generated Debian-v2 bundle
declares the fixed `/var/lib/vbpub/customscript-complete` path, written by the
outer customScript after its bootstrap exits successfully, and binds the
pathname to a launch-time attempt token. The bundle field is an all-zero
replacement anchor, not the identity of a launch. Netcup replaces it with one
fresh 32-hex token immediately before each wizard or file-driven submission,
monitors with that token, and refuses a generated Debian-v2 marker that has no
materializable anchor. This makes reuse of one saved current bundle mint a
new attempt. A saved round-7 bundle has only its random frozen token
replaced; its `completionMarker` remains the legacy
`<its_state_dir>/customscript_done` path, and monitoring follows that path
rather than the current fixed path. The consumer refuses a present marker
whose token belongs to another attempt; a
pathname check alone cannot bind overlapping executions or a retry that never
started its launcher. Also, file-driven marker metadata is consumed locally and
stripped from the provider POST, so a marker cannot be silently dropped while
the consumer advertises a token-bound contract. Its separate in-guest
`stage1_done` remains the stage-two unit's resume condition. A plain image
install can therefore complete without any temporary controller key.

Netcup does not expose a task's launch-time attempt token in its task list.
Consequently, a `409 server.lock.error` response to an attempt-token-bound
submission refuses to reattach rather than selecting the newest non-terminal
task and monitoring it with the rejected request's newly materialized token.
The refusal sends the operator to the same task list used by presence-only
reattach (`GET /api/v1/tasks?serverId=<server-id>&limit=50`) and requires
checking the running or most recently finished image-install task's final state
before any new submission. A successful task means the host is already
installed and there is nothing to rerun; a failed task with an uninstalled host
is the only state in which a new install is appropriate. This deliberately
gives up convenience reattach for token-bound markers because the provider
cannot prove task identity; a presence-only marker, which promises no attempt
identity, retains the legacy best-effort reattach.

## Generated target and source selection

`target-host.<hostname>.jsonc` is an operator-local reviewed request, not a
portable repository configuration. It is ignored because image IDs,
account-key choices, and target identity are account-specific facts. The
wizard writes per-host files under the ignored runtime directory by default;
`--out-dir` changes that directory. This avoids putting a customScript-bearing
payload in the checkout and keeps separate host plans distinct. `install`
reads its selected file. There is no hidden `default-recipe.jsonc` fallback.
An explicit wizard `--config` output is refused anywhere inside the source
worktree, even when the destination is nested below it, so generated
account-specific payloads cannot be accidentally added to the repository.

Non-interactive wizard runs require an explicit `--image ID` or the explicit
choice `--image newest`. The provider's newest image changes over time, so
automation must record the image it intends to install. `--yes` consents to
submission only after that selection and the local payload validation succeed.

The customScript source is intentionally outside `install-host.toml`. A
producer such as Debian v2 renders its URL, repository branch, strict JSON
configuration, credentials, and remote retention policy into a bundle. This
prevents the Netcup frontend from acquiring an operating-system-specific
environment-variable list or a second bootstrap template.

## Guarded destructive reinstall

The v1001/r1002 data-area-v2 preflight reuses the Debian-v2 config loader and
offline planner before it reaches the provider wizard. It checks the generated
bundle against its source config, embedded customScript config, completion
marker, image, disk, branch, and live root geometry, and records the bundle
SHA-256. The API guard identifies the expected Netcup server before the pinned
SSH helper checks the host name, server-ID file, disk name, and partition
geometry. Both dry-run and submit executions record `START` and `EXIT`; the
dry-run validates the wizard-generated request without sending a provider
install request.

The read-only export uses an explicit allowlist and redacts secret-like fields
and private-key blocks before writing local evidence. It lists Docker volume
names only. This limits the evidence copy to the partition table, fstab,
installer state/logs, iobench/iogovmon state, environment files, and checksums
needed for the reinstall decision.

The operator wrapper regenerates the customScript bundle from the reviewed
source config and requires byte-for-byte equality, so a valid-looking config
cannot be paired with a modified shell payload. It parses the actual wizard
dry-run payload before submission. `--yes` is bound to the SHA-256 shown by
that dry run, and `--expect-commit` binds the selected branch to the operator's
reviewed commit. Explicit `--ssh-key-id` values remove the wizard's account-key
prompt from the destructive path. Wizard output is streamed to the terminal
and log; a submitted task ID is persisted before further monitoring.

The exporter applies the same conservative redaction remotely and locally,
including JSONC and key/value pairs independent of filename. It checks a
1 MiB input file budget and a 4 KiB input-line budget before any redaction
regex runs. The allowlisted config and evidence lines are far shorter than
4 KiB; longer minified or encoded lines are skipped and listed. The scanners
also process tokens in linear time, so the size limit is defense in depth
rather than the only bound on work. Redaction can expand values, so the
exporter checks the 1 MiB budget again on the redacted output and the remote
collector skips and lists a file that grows past it.

The SSH collection subprocess starts in its own process group and kills that
group after its 300-second wall-clock limit, so a child `ssh` cannot continue
running after the controller reports a timeout. The iogovmon `scratch/` tree
and Docker volume contents are excluded. The pin updater does not trust a
first-seen key: it requires an authenticated provider fingerprint before
replacing the exact host entries.

## Notification backend and Mattermost boundary

The Debian-v2 producer carries an explicit `NOTIFY_BACKEND` selector with
`telegram`, `mattermost`, and `none` values. Those values and credentials are
validated by Debian v2 and embedded in its generated JSON; Netcup does not
read or rewrite them.

Mattermost is intentionally integrated through its post-only incoming webhook,
not through a PAT or a REST client. The public consumer contract in
`voice-screen-share/mattermost-server/CONSUMER.md` gives the external hostname, producer
identity, channel binding, and secret-file location. A Netcup VM must use that
public URL. The remote bootstrap is a dependency-free `curl | python3 -`
entrypoint, so importing nyxloom's tightly coupled notification module would
be the wrong boundary. The notification path is best-effort: a webhook outage
must not fail disk partitioning or stage completion.

There is no `libraries/mattermost-client` extraction in this change. A Python
import package would need an underscore name such as `mattermost_client`; a
hyphen is suitable for a distribution/project name, not for an import. An
extraction becomes worthwhile only if another dependency-free consumer needs a
stable, tested webhook contract.

## SSH identity timing

The normal install path creates a per-host, per-date identity only after it
knows which host it is targeting and only when the selected customScript needs
one. `login`, `wizard`, and `configure` must not create one merely because the
frontend was invoked. The generated controller public key is passed through
the opaque hook; the hook's own producer decides whether the remote key is
removed. The operator's persistent access key remains independent.

The Netcup account-level `sshKeyIds` choice is separate from that local
controller identity. Existing account keys are shown during the interactive
key step and the operator may select zero, one, or several; `--ssh-key-id ID`
pins existing keys for direct payload runs. The installer never registers the
temporary controller key as an account key and never creates account keys as a
side effect of an install.

The local controller key is retained by default so it can be reused for a
later installation. A producer may declare a generic completion marker; only
after that marker is observed can `--local-controller-key remove` delete the
local key. Failure to observe it exits 1 and always retains the key, so the
operator can inspect the host. The marker's meaning is still the producer's:
for a currently generated Debian-v2 bundle, the fixed
`/var/lib/vbpub/customscript-complete` marker proves its outer customScript
succeeded, not that stage two ran. Without the marker, the key remains for
diagnosis and reuse.
The remote key policy is not a Netcup concern.

Ctrl-C is not a terminal provider state, so it cannot supply a completion
verdict. When a marker was declared, the monitor records it as unobserved and
the command exits 1 even though the server-side task continues; this is the
loud-failure rule applied to the only remaining early return. A marker-less
interrupt has no completion evidence to certify and keeps its prior exit 0.

`netcup.toml` is the one API endpoint configuration source. `install-host.toml`
contains installer/SSH policy only, and `monitor-task.toml` contains
monitor polling only. Frontends import `netcup_scp_client`; they do not shell
out to `scp-api.py` or duplicate token/configuration setup.

## OpenAPI reference and SCP Screen

The canonical human API documentation is Netcup's
[SCP REST API page](https://www.netcup.com/en/helpcenter/documentation/servercontrolpanel/api).
The SCP publishes its OpenAPI document directly at
`https://www.servercontrolpanel.de/scp-core/api/v1/openapi`; the local
`netcup-scp-openapi.json` is a checked-in reference snapshot, not a runtime
dependency. `update-scp-openapi.py` validates the response shape and atomically
replaces that snapshot so a network or schema error cannot truncate the prior
copy.

The published API schema includes `/api/v1/servers/{serverId}/rescuesystem`:
`GET` reports state, `POST` activates the provider-managed rescue boot, and
`DELETE` deactivates it. This boots Netcup's minimal Grml rescue Linux outside
the installed OS, for network diagnosis, backup, and system repair. It is a
recovery environment, not a serial console or an ISO installation signal.
The status schema includes an `active` flag and optional temporary rescue
password; the CLI's normal output redacts that secret. Netcup requires the
server to be off before activation and notes that the provider firewall is
disabled while rescue mode is active.

Netcup documents its SCP “Screen” as browser VNC. That is a separate browser
surface from the REST API, whose published schema has no screen, VNC, or serial
console operation. A manual PWMCP check confirmed screen access and keyboard
delivery after clicking the console canvas; it did not validate screen-text
recognition. Credentials belong in the local mode-0600 `.env`; the URL is
public, and `netcup.toml` remains limited to API endpoint settings. The
browser may also require an interactive second factor. See the live check
below for the observed console and automation limit.

## Runner cockpit uses the host endpoint record

The runner cockpit is recreated from host setup facts rather than a second
copy of service paths and group IDs in `runner.env`. The endpoint publishers
own their socket paths and GIDs; the aggregate record is the source the
launcher reads. This keeps each service's configured path authoritative and
makes a missing install or stale publication fail before the cockpit is
replaced, with the missing variable named for repair.

The record is privileged input because the launcher controls Docker on the
host, so its loader treats the file as data rather than sourcing it. It
requires a regular non-symlink file owned by root with no group or other write
permission, accepts only comments, blank lines and the published `KEY=VALUE`
alphabet, rejects duplicate keys, and exports only the runner's known keys.
Paths must be absolute and each socket directory must match its socket's
parent; GIDs must be canonical positive decimal values. A malformed line
fails with its file and line number before any container is replaced.

The launcher gives the cockpit the record's numeric Docker, cgprofile-control,
topos-observe and BuildKit GIDs. Numeric IDs preserve the host group identity
inside the container even though its group table is different. The observer
GID is deliberately left for Run-Gate to grant to observer lanes, so the
cockpit itself does not gain observer access. Both the observer socket and
its directory are passed into the cockpit so Run-Gate observer preflights and
assay launchers can read the authoritative socket path. Socket directories
are mounted read-only at their recorded paths: Unix socket clients can
connect through these identity mounts while the container cannot replace host
directory entries. This also lets Run-Gate inspect the observer directory
before it creates a lane container.

Provisioning runs before the endpoint aggregate is normally published. During
that bootstrap step only, `provision-runner.sh` uses the host group named
`docker`; it does not select a numeric GID. Host-setup later publishes the GID
of that same group. A provisioning rerun checks an existing record, and
cockpit startup refuses if the record's Docker GID differs from the local
`docker` group. This preserves the published host fact without requiring the
record before its publisher has run.

The endpoint record is part of the runner host's installation contract. When
the launcher names a missing value, repair it through the service or host-setup
publisher that owns that value, verify the published record with the host
checker, and recreate the cockpit. Do not maintain a parallel endpoint list
in the runner configuration. The operational sequence is in
[CONSUMERS.md](CONSUMERS.md#runner-cockpit-endpoints).

There is no degraded cockpit mode. A host without host-setup has no authoritative
Docker/BuildKit socket paths, cgprofile observer, endpoint GIDs, or
`dev-gates.slice`; binding the raw Docker socket would silently create a runner
whose observer lanes and governed builds cannot work. The supported bootstrap
path is therefore provisioning, host-setup, then cockpit startup.

## Persistent T3 R2 campaign supervision

A campaign resumes in its persistent commit checkout because Assay state lives
under that checkout's ignored .assay directory. The checkout must stay clean:
Run-Gate refuses dirty command lanes, and a config change such as a shorter
budget is part of the judged tree, so it must be committed before the campaign
starts.

Every supervision has a unique -s<N> job name and campaign directory. The
campaign base remains stable for its lock, while each start keeps its own
attempt logs, final-exit, verdict and summary. This avoids both run-job's
existing-name refusal and stale terminal evidence without moving or deleting
the resume checkout. A supported stop command signals the supervisor, its
tracked docker exec client and sampler. Run-Gate 25.2.0 and newer supply job
and campaign labels for cleanup. The established 25.0.2 cockpit default has no
such labels, so the supervisor records each newly started container's exact
name using Run-Gate's anchored lane-name pattern. Run-Gate 25.0.2 names a
plain-clone container `run-gate-<checkout-basename>-<lane>-<pid>-<epoch>`; for
these imported trees the checkout basename is the full commit ID. The newer
schema starts `<repo>-run-gate-<project>-<lane>-` and uses the remote-derived
repository name. Stop uses the saved exact name as a fallback and fails
loudly if neither labels nor a recorded name identifies the lane; it never
broadens cleanup to a name prefix.

The stall guard counts completed Assay candidate events. A resumed baseline
can replay thousands of progress lines without completing a candidate, so
progress-file size or line growth is not evidence that the campaign advanced.
When the attempt cap is reached or two attempts add no completed candidates,
the supervisor writes final-exit 4 and a NOT_PASS summary with the budget and
stop reason.

Run-Gate selection stays a runner-host profile choice. The established
cockpit default remains available for compatible legacy hosts; label-based
stop requires Run-Gate 25.2.0 or newer, while cgprofile 3.0.0 hosts should
select a Run-Gate 25.4.x binary with RUN_GATE_BIN in runner.env.
The T3 importer preserves the shared vbpub-current source link so a release
checkout cannot silently become the source for later image builds or setup.

One rehearsal measured 10–15 seconds per completed candidate including slow
candidates, a 45-second baseline attempt, and about 3.1 GB peak gate memory.
That puts 1,459 candidates at roughly 4–6 hours for a three-CPU lane
allocation. Keep this as a planning observation; current resource summaries,
normalized to the reference benchmark, are the basis for release guarantees.

### Shard instances of one campaign (NC-42)

A fleet is a supervisor of ordinary child campaigns rather than a new
supervision loop, so every existing rule -- relaunch after exit 4, stall
detection, exact-name stop, per-start evidence -- applies to each shard
unchanged. Three guards keep it from lying or harming the host: options are
validated by presence (a zero must never silently turn a fleet into a single
campaign); the memory guard has no invented default for an uncapped lane,
because Run-Gate leaves it unbounded; and the functional floor probes the host
Run-Gate once before any state, because an old Run-Gate would reject `--shard`
only after the fleet had created its children. The legacy single campaign
never probes, so the older cockpit default keeps working for it.

### Memory admission, CPU guidance and KSM visibility (NC-48)

The declared `resources.memory` is a per-container enforcement ceiling. It is
not a useful estimate of resident demand when the lane uses only part of its
worker budget: Run-Gate has no per-invocation memory override, so every shard
still gets the full ceiling. The supervisor scales the lane ceiling by
`workers per instance / jobs_max` for disclosure and derives its default
per-worker expected peak as `ceil(lane ceiling / jobs_max)`. The scaled ceiling
is printed for arithmetic review, not used as a replacement Run-Gate cap. A
measured `R2_WORKER_MEM_MIB` can replace the derived worker estimate; the
existing `R2_INSTANCE_MEM_MIB` remains an explicit measured per-container
estimate.

When a lane declares `jobs = "auto"` and a fleet start omits `--jobs`, the
supervisor passes `--jobs max(1, ceil(jobs_max / K))` through to each shard.
This keeps the aggregate default worker count near the lane maximum as shard
count K grows, while Run-Gate remains the owner of job execution and the
per-container memory cap. An explicit `--jobs` overrides this default.

Expected peaks must fit `MemAvailable - R2_HOST_RESERVE_MIB`, with the reserve
defaulting to 1024 MiB. There is no automatic swap or KSM credit: free swap
does not make an expected peak fit in RAM, and KSM's `run=1` does not prove a
lane's processes opted in. An operator may explicitly add a measured value
with `R2_EXPECTED_PEAK_CREDIT_MIB` (default 0 MiB), for example a separately
measured KSM saving converted to MiB from shared-page count and page size.
This opt-in affects only the expected-peak budget.

The sum of full declared container caps, `K x resources.memory`, is compared
separately with `MemAvailable x R2_OVERCOMMIT`. The factor accepts 1.0..4.0,
defaults to 2.0, and applies only to this cap comparison. Swap is not added to
either budget. The stderr arithmetic line shows both comparisons, the explicit
expected-peak credit and the cap factor; fleet `status` saves that same line.
This separation keeps expected usage
inside available RAM after reserve while still allowing an operator-selected
cap overcommit ceiling. An uncapped lane still refuses unless
`R2_INSTANCE_MEM_MIB` supplies an explicit per-container estimate, because no
Run-Gate ceiling exists from which to derive a worker estimate.

KSM is observational here. The runner reports the kernel's `run`,
`pages_sharing` and `pages_shared` values and saves that snapshot for
`status <base>`. Missing sysfs values are shown as `unavailable` and do not
block a campaign. It reports lane eligibility as unverified because it cannot
infer whether the lane's processes opt in with `MADV_MERGEABLE` or
`PR_SET_MEMORY_MERGE`; KSM does not merge arbitrary process pages. The runner
does not enable KSM or automatically use its counters as memory credit. For
native Assay R2 lanes, an advisory names
`floor(nproc / workers per instance)` when that count is greater than one and
each worker is single-threaded; the advisory never changes the selected jobs.

## Pure test-host memory policy

A dedicated test host exists to run lanes, not to stay responsive. The 2026-11-16
decision (option 1) therefore protects **only the measured control plane** and lets
the lane tier overcommit RAM into swap: a lane that needs more RAM than the host
has finishes slowly instead of failing, which is what a test host is for. The
rejected alternative — a `MemoryHigh` throttling mark plus a hard `MemoryMax` —
throttles every lane before the control plane is ever at risk and turns
overcommit into an admission problem the host cannot solve.

Three choices follow from that, and each one is a trade-off rather than a
default:

- **No `MemoryHigh`, `MemoryMax = MemTotal - floor - slack`.** The measured
  control plane needs about 1.2 GiB (anon ≈ 0.1 + hot file ≈ 0.5 + kernel ≈ 0.3 +
  cockpit/run-gate ≈ 0.3), so the reserve is a 1024 MiB floor plus 512 MiB
  of slack. The ceiling comes from the host's **nominal** size, not its raw kB:
  a kernel reserves a little, so an 8 GiB host reports 7935 MiB, and raw
  arithmetic produced one MiB below the figure the operator had measured and
  chosen for it. Each total is rounded up to the install plan's step
  (`GATES_NOMINAL_STEP_MIB`, default 1024 MiB) before the reserve is subtracted,
  so 7935 MiB derives 6656M. That same host at 7 GiB fell to 107 MiB
  `MemAvailable` with 5.5 s ssh latency, at 6656M it kept 465-591 MiB with
  unchanged latency. Every number is derived from the host's own
  `MemTotal`/`SwapTotal`; a pin exists only for a value the operator measured.
  The rule was rejected as "subtract the raw kB directly": it is simpler to say
  and moves the ceiling whenever a kernel revision changes what it reserves,
  which is a silent drift no test would notice — hence the rule is exercised on
  three host sizes.
- **`OOMPolicy=kill` on transient `docker-<id>.scope`, never on the slice.** The
  drop-in gives each container its own `memory.oom.group=1`, so an OOM ends that
  container's process tree. A slice-level group was rejected: one runaway lane
  exhausting the tier would kill every lane with it.
- **`OOMScoreAdjust=-900` on the control-plane units.** The global OOM killer
  ranks candidates by process size and score; a cgroup floor never enters that
  ranking. On the measured kernel every adj-0 process scores about the same
  regardless of size (a 2 MiB sshd session and a 3 GiB lane process were within
  ~25 points), so a lane of many small processes ties with the host's services.
  The accepted cost is that ssh sessions inherit `-900`: a heavy process started
  by hand in a login is also hard to pick. Lanes are unaffected (Docker gives
  them their own score).
- **A protection value is never traded down.** `oom_score_adj` is a ranking: a
  LOWER number is MORE protective (`-1000` strongest). sshd sets its own
  listener to `-1000` at runtime (it protects itself), and containerd ships
  `-999`; both are stronger than this policy's `-900`. Two rejected alternatives were measured
  as defects on the 2026-11-16 adoption: writing the MainPID score
  unconditionally (`-1000 -> -900`, undone by hand on the host, and a re-run
  would repeat it), and rendering `OOMScoreAdjust=-900` for every protected
  unit regardless of what its own unit file says (a drop-in is merged AFTER the
  unit file, so it REPLACES `-1000` with `-900` at the next start — invisibly,
  because no cgroup read and no dry run shows the unit file it overrode). The
  adopted rule is one comparison in both halves: write the live score only when
  the current value is higher (less protective) than the target, and render the
  drop-in only for a unit whose own file sets nothing or something weaker;
  anything already stronger is reported and left alone. The own value is read
  from the unit's fragment (`FragmentPath`), never from the effective property,
  which would already include this tool's earlier drop-in and could make a
  second run believe the unit protects itself; the EFFECTIVE value is read for
  one decision only, when a render would otherwise happen, because a vendor
  drop-in this tool cannot see (`/usr/lib/systemd/system/<unit>.d/`) may already
  protect the unit more strongly than the policy. An unreadable value of either
  kind is an error, not a `0`: the read is what gates the write. A drop-in this
  tool rendered earlier is retired to `<file>.retired-<UTC stamp>`, never
  deleted: the superseded content stays readable for the operator who has to
  decide whether the unit really protects itself.

Consequences the tooling encodes rather than hides: **a slice restart is required**
to apply limits to an already-active slice (`daemon-reload` alone does not), and a
restart resets `memory.events` — including the `oom_kill` counter `remote-gate`
reads as a delta for its `INCONCLUSIVE-OOM` verdict. Provisioning therefore
restarts only an idle tier and refuses when it finds tasks, refuses to guess when
it cannot read whether the tier is idle, and treats a loaded-but-INACTIVE slice
(a fresh host) as a no-op: it has no live limit to compare and no counter to
reset. A host with no swap is refused rather than given a `MemorySwapMax`, because
this policy's whole point is that an oversized lane pages instead of dying.

A host an operator configured by hand is migrated **once and explicitly**
(`--adopt`), never silently: only a file at this tool's own path whose sections
and directives all belong to the rendered policy (with the value this host
derives) is recognised, and its content is copied to `<file>.retired-<stamp>`
rather than deleted. The rejected alternative — overwriting whatever sits at the
path — would turn a one-time migration into a silent policy change on a host
whose meaning nobody established.

Admission moves from a static high-water budget to live facts: the lane starts
when `MemAvailable - expected peak` still leaves the floor, the expected peak is
capped at `MemTotal - 2 x floor` so one oversized lane always runs alone, and a
single host-wide ticket keeps two callers from reading the same figure. A
figure that could not be read is indeterminate and refuses, never "plenty". A
caller that declares **no** peak (`--mem-need-mb 0`, still the default while the
controller wrapper does not pass one) keeps the previous behaviour exactly — no
ticket, no floor check, no wait — because a floor nobody declared a peak for
would queue every lane for memory it never asked for.

## Cockpit mounts vbpub at Assay's declared workspace

The runner binds the checkouts parent at `/workspaces` for generic remote
gates. Assay self-qualification also checks that its selected vbpub worktree
is below a bind whose target is exactly `/workspaces/vbpub`. The launcher
therefore adds a nested bind from the vbpub checkout to that target, using the
same cached-consistency setting as the parent mount. This keeps the lane's
filesystem check tied to the intended host checkout instead of accepting an
ancestor mount whose target has different semantics.

## Host Augeaswrap is installed from verified offline wheels

Host-setup needs the `augeaswrap` command on root's `PATH`, while the release
wheel also depends on `cli-extended`. The runner installer takes both release
versions and trusted SHA-256 values, verifies the files from a supplied wheel
directory, and installs both with pip's index and dependency resolution
disabled. This keeps installation independent of host network access and
avoids resolving an unpinned dependency set at install time. The versioned
venv preserves the selected release, and the root-PATH symlink gives
host-setup the command it requires. See the [consumer procedure](CONSUMERS.md#install-augeaswrap-for-host-setup).

## Runner rollback respects endpoint publisher ownership

Some rollback targets are wholly owned by this runner workflow: the additive
Run-Gate venv has a versioned path inside the cockpit user's home, and the SQL
lane uses one immutable PostgreSQL image reference. Their removal commands can
be derived from the checked-in installer and lane declarations. The endpoint
aggregate is different: host-setup, cgprofile and topos can each publish a
fragment, while the observed rollback was safe only when cgprofile was the
sole publisher. Removing the shared aggregate without checking live ownership
would hide still-installed endpoints, so mixed-publisher cleanup stays open
until a host inventory supports an exact command. See [NC-35](KNOWN_ISSUES_TODO_BACKLOG.md#nc-35--mixed-endpoint-publisher-rollback-can-delete-a-shared-aggregate).

## Run-Gate default waits for campaign state

Changing the host-profile Run-Gate can affect campaigns that still need to
resume from their existing state. HP-D10 therefore sets 25.4.1 as the target
default on both hosts only after old campaign state has been collected. Keep
existing pins and versions until then, and retain the prior venvs for rollback.
This is an accepted rollout rule; it does not assert that a host has switched.
## Shared CLI boundary

All four Netcup entrypoints—`scp-api.py`, `install-host.py`,
`monitor-task.py`, and `install-restore-iso.py`—use `cli-extended` for identity/version, grouped help,
registry-backed verb parsing, common output/diagnostic behavior, and clean
cancellation. Install the package in the same Python environment that runs
the scripts; they do not add a repository-root import-path fallback. Their
shared family version comes from `scripts/netcup/VERSION`, not the helper's
package version.

Each executable registers its verbs, summaries, full descriptions, groups,
arguments, options, and examples once. `summary_description` keeps the
top-level catalog concise while command help retains detailed behavior. The
top-level common output options can show the union supported by the CLI;
command-specific help is authoritative, and an unsupported mode is rejected
with that verb's help. Domain handlers still own provider semantics, API and
config validation, redaction inputs, result schemas, and confirmation timing.

Bare invocation, help, and version discovery construct the interface only;
they do not load `.env`, API settings, or credentials, create SSH identities,
or contact Netcup. Runtime configuration is loaded only after dispatch. The
`install-host.py attach` verb is a separate exception to the install/API
workflow: it loads local SSH settings and follows the provider customScript
log over SSH, but makes no Netcup API calls and never creates an identity key.
It uses normal SSH key/agent discovery unless an existing identity is
explicitly selected.

## Generic installer ISO handoff

The SCP API exposes the provider VM's state and ISO attachment, but not guest
console text or a portable installation-complete event. Guest-side
`CDROMEJECT` does not remove the provider attachment, and a normal reboot leaves
the VM running and can boot the same attached installer again. The generic
install verb therefore uses a configured shutdown handoff: the installer is
expected to power off after success. This is a workflow signal, not independent
proof that the guest installer succeeded; the generic workflow does not read
its logs.

The workflow records the uploaded ISO hash, saved provider boot order and each
completed mutation. It observes the guest reach `RUNNING`, then waits until
Netcup reports it off. While the guest is off it detaches the exact ISO this
workflow uploaded, restores the saved boot order, and powers on the server
from disk. It marks the install complete after Netcup reports `RUNNING` with
`configChanged=false`. A caller can optionally add an HTTP readiness probe,
but that is not part of the generic completion contract. On timeout, the ISO
remains attached and the checkpoint can resume; the tool does not guess that
the installer completed.

The provider polling first observes `RUNNING` with `configChanged=false`, then
waits for `OFF`, `STOPPED`, `SHUTDOWN`, or `SHUTOFF`. If the guest blocks at an
end screen asking for a key before poweroff, it remains running and the wait
times out. A PWMCP session can view the SCP Screen and send input after the
operator clicks the console canvas, after which the normal provider handoff
can resume. If the installer automatically reboots, the provider normally
continues reporting `RUNNING`, so the workflow cannot recognize that reboot as
completion. If a brief reboot appears as an `OFF` poll, the API provides no
reason code and the current check could mistake it for the handoff. Reboot-only
installers need a guest success signal or a system-specific readiness check.
The TrueNAS unattended image supports the handoff by selecting
`--post-install-action poweroff`; its GRUB entry also uses `noeject` to avoid
the live-boot media-removal prompt that would otherwise stop before shutdown.

#### Live SCP Screen check (2026-10-19)

On Netcup server 804027 (`v1001.vxxu.de`), PWMCP authenticated to the SCP and
opened the Screen popup at
`https://www.servercontrolpanel.de/scp-ui/servers/804027/screen?popup=1`. The
console showed TrueNAS `Console setup` and the guest's HTTP and HTTPS
management URLs; this is the installed, ready-to-use system screen, not an
installer finish prompt. Clicking the canvas and sending `0` without Enter
placed the character at the console prompt; Backspace removed it, and the
menu was restored by reopening the Screen. No menu option was submitted. A
read-only provider check afterward still reported `RUNNING`,
`configChanged=false`, no ISO attached, and boot order `HDD,NETWORK,CDROM`.

The console is rendered as a canvas. PWMCP's page snapshot exposes the browser
controls but not the console text, so automatic detection needs OCR or a
screen-specific image recognizer. The manual check verified screen access and
keyboard delivery; it did not observe an installer reboot or a finish prompt.
No PWMCP screen observer is part of the generic installer yet. A future
observer must treat an unrecognized screen as indeterminate and keep waiting;
provider `OFF` alone has no reason code that proves installer success.

## Restore ISO lifecycle

A restore ISO takes long enough that a single command cannot safely infer when
the destructive guest write has finished. `start` uploads and boots the ISO,
then records the saved provider boot order and returns control to the operator.
The guest reports target discovery, write progress, read-back verification,
and completion through Mattermost. The operator explicitly asserts completion
before `finish` can remove the provider media.

The finish stage calls SCP to detach the virtual media, restores the boot order
captured before attachment, waits for each provider task, cold-cycles the
server, and verifies both SSH and `boot-pool` health. Guest `CDROMEJECT` only
requests an eject from the virtual drive; it does not remove SCP's media
attachment. The state file is private and records each completed provider
stage so an interrupted CLI invocation can resume without guessing which
mutation succeeded. A read-only `status` command exposes that checkpoint.

`finish` requires the operator to assert the guest's completion notification
and disk read-back verification. When that evidence is unavailable, `recover
--try-disk-boot` performs the same provider detach, boot-order restoration,
cold cycle, and SSH/pool health check without recording restore completion.
Its terminal checkpoint is `recovered`, and `restore_certified=false`; this
distinguishes a healthy boot from proof that the ISO completed its write and
verification steps. A recovery attempt can resume from its persisted provider
stage after interruption.

This boundary keeps Netcup credentials and provider mutations on the controller.
The ISO only restores the disk, reports progress to Mattermost, and requests a
reboot; it does not try to call the SCP API or grow the ZFS partition.

### Task monitor behavior

The task monitor exposes `show TASK_UUID` to fetch one snapshot and
`watch TASK_UUID` to poll until a terminal provider state. JSON is a
presentation choice on `show`, not a separate operation; cancellation remains
under `scp-api.py tasks cancel`, the API-owning mutation path. The `--poll`
interval belongs only to `watch` and defaults from `monitor-task.toml`.

The monitor validates task UUIDs and rejects non-object API responses, while
treating missing optional task fields as unknown rather than crashing.
`cli-extended` owns the invocation shell; the Netcup handler owns response
field interpretation, request semantics, and terminal-state meaning.
`--debug-raw` is deliberately conspicuous because both JSON output and shared
client diagnostics can expose secret-bearing task data.

### Why monitor-task has a generated semantic catalog

The registered parser is the grammar source; a TOML catalog records the
product decisions that argparse cannot express by itself. The canonical
[`CLI specifications`](CLI-SPEC.md) (one per CLI) embed the generated inventory
and accepted/refused invocation table. Its JSON manifest makes parser changes
reviewable; synchronization cannot rewrite the human-owned decision catalog
or the surrounding spec text.

Netcup is the first real adopter of the library's surface workflow. Its command
is a hyphenated script with sibling imports, so the path-based factory loads
`monitor-task.py:build_cli` directly. The stable generated module name avoids
checkout-root churn in callable labels, and the loader keeps the script
directory importable without a consumer shim. The workflow links behavior
tests for important combinations: `show --poll` and `watch --json` refuse,
`show --json --debug-raw` deliberately exposes raw data with a warning, and
repeated `watch --poll` uses the last value. Product tests assert the resulting
status and effects; collection markers only prove the test exists under the
expected case ID.

The installer also declares `--monitor` and `--no-monitor` as a shared parser
mutex. Argparse rejects the invalid combination before `.env` or runtime
settings load, so the product no longer needs a later duplicate check.

## Account-wide API exploration

The SCP API makes most inventory endpoints server-scoped: there is no
account-level endpoint for image flavours or bootable ISO images. `scp-api.py` therefore
lists `/servers` first and queries each server when a read-only command has no
ID. It adds the source server to those rows so identical image names from two
VMs cannot be mistaken for one result. An explicit ID remains available for a
focused query, and filters are applied locally to the returned fields.

`status` is the deliberately compact account-wide view. It queries each
server's detail record and normalizes provider fields into one table: vname,
hostname (or nickname), run state, architecture, CPU count, RAM and disk GiB,
an SSH-connectivity/authentication result, and a final multiline column
containing configured/resolver-derived reverse-DNS entries. The address list
is deliberately sourced only from the detail record's `ipv4Addresses` and
`ipv6Addresses`; nested live interface data is not merged because it can add
link-local addresses, prefixes, or rDNS map keys that are not host addresses
for this compact view.

Status uses a bounded four-worker pool and retains input order in the table.
The local SSH settings and key scan are shared across the invocation. Each
server gets one 2-second SSH service preflight per address until one responds,
before key authentication is attempted; this avoids multiplying a closed-port
timeout by the number of keys. Matching server-name/hostname/nickname filenames are attempted first,
but all keys are still tested so every successful key can be reported. Reverse
DNS calls run concurrently and are intentionally not memoized across duplicate
addresses: each displayed address remains an independent live lookup. A
reachable SSH service for which every tested key fails public-key
authentication is reported as `no keys match`. An SSH-level/session refusal is
reported as `rejected`, while transport failure is reported as `no answer`.

Actions that change state cannot safely fan out. ISO detach, rescue-system
deactivation, snapshot creation, deletion, and restoration therefore require an
explicit server ID. Snapshot restore additionally requires a listed unique
snapshot name, checks for active provider tasks, supports a read-only dry run,
and asks for confirmation before submitting the asynchronous disk replacement.
This keeps the convenient account-wide default limited to inspection while
retaining the API's server boundary for mutations.

The same boundary applies to ISO attachment and firewall assignment: both
require an explicit server. Firewall `set` requires the complete replacement
policy assignment, but its MAC is optional when live server details prove
there is exactly one interface; multiple interfaces require an explicit MAC.
The CLI deliberately does not pretend that guest-agent status is installer
health. Firewall policy create/PUT and user-ISO upload are supported, but both
validate locally and remain confirmation-gated because they carry larger
lockout/storage failure surfaces than a read/list wrapper. Presigned ISO
uploads bypass the authenticated API request helper so the SCP bearer token is
never sent to object storage.

ISO attachment is provider state. A guest `CDROMEJECT` ioctl can make the
virtual drive report an eject request, but it does not call SCP or remove the
provider's media attachment. A TrueNAS 27 live check returned success from the
ioctl while `iso-attached` still reported the ISO attached. Use the confirmed
`iso-attached SERVER_ID detach` action for provider detachment, then inspect
boot order and `configChanged` before rebooting.

Firewall policy input is the API's `FirewallPolicySave` request shape, supplied
as strict inline JSON or a JSON file. The validator rejects unknown/read-only
fields, missing rule enums, malformed addresses, duplicate addresses, and
invalid ports before contacting SCP. The API remains authoritative for
provider-side semantic constraints and rule application order.

The policy examples cover the recurring operator cases: public services with
restricted administrator ports, WireGuard handshakes with public SSH blocked,
and an egress allow-list followed by protocol drops. A WireGuard `wg0` inside
the guest is not a distinct SCP interface, so the provider firewall cannot by
itself express “allow this post-decryption traffic only on wg0”; the guest
firewall must enforce that half.

Power operations share one `power` verb (`on`, `off`, `cycle`, `reset`) because
they are one API operation family: a PATCH of server state with an optional
`stateOption`. The sub-action names make the destructive distinction visible
in help while avoiding four unrelated top-level commands.

The account-level ISO collection uses the singular `user-iso` verb even though
the default action lists multiple objects; its explicit `upload` action makes
the state-changing path visible in both the command and help output. Help keeps
actions in their own group, separates list/write/confirmation options, and
shows an executable example for each action family. The public spelling is
`--help` (there is no short `-h` alias), so generated usage cannot hide the
documented interface behind argparse's shorthand.

### Why the case tests replay the catalog

Each CLI has its own spec, catalog, manifest and findings file because `sync`
supports one marked region per spec file; `CLI-SPEC.md` is only an index. The
case tests (`tests/test_cli_cases_install_host.py`,
`tests/test_cli_cases_scp_api.py`) read the catalog row and replay the row's own
invocation through the real `main()` with a fake client, then compare exit
status, output and the exact API calls with what the row claims. That keeps the
documented invocation and the executed one identical; a hand-written argv in a
test could drift from the row. The library controls (`--json`, `--debug-raw`,
`--yes`, `--dry-run`) are each one parametrised test across routes, because
every route shares the same contract, and each proves a contrast against the
same argv without the control. The rejected alternative was one bespoke test
per row, which for scp-api would be about 150 near-identical functions.

Review findings were fixed where the fix was local: `watch` now exits 1 when
the task ends in ERROR, CANCELED or ROLLBACK (0 only for FINISHED), each
`--filter` help line states its semantics (server-side API query on `tasks` and
`firewall-policies`, client-side case-insensitive text match on `imageflavours`
and `iso-bootable`), the install-host dry-run plan prints the SSH target and key
choice a live run would use, and the purely structural `attach-iso` and `power`
`configure` callbacks became declarative specs. The remaining scp-api
`configure` callbacks stay hand-written until the library can declare optional
action positionals and rules conditioned on a positional's value (cli-extended
CLI-EXT-17); `power` keeping its action-first argument order is recorded as a
`wontfix` compatibility finding.

A reviewed row must never claim more than its linked tests prove. The case
replay therefore checks each row's `effects` against what a replay can observe
(plan lines, API calls, files written, followers started); where an effect is
not observable under `--dry-run`, the row says so and names the live-run test
that covers it (for example the controller-key retention and monitor-argument
tests).

## Test boundary

The Debian installer’s ordinary tests run in `tester-unified`. Real loop/swap
commit tests remain in `debian-install-v2`'s explicit QEMU/TCG VM lane. The
Netcup merge must not resurrect the historical privileged-container harness,
because Docker shares the host kernel and cannot isolate host-global swap.

## Why a cached tool copy is content-addressed (CTL-12)

A controller helper that runs `runner/remote-gate.py` out of `origin/main` needs a local copy of the file, and
`runner/remote-gate-cache.sh` is the repository-owned way to make one. The design choice is the interesting part, because
the obvious implementation is the defective one.

The old helper refreshed `<cache>.new` and `mv`-ed it into place. **The staging name was shared**, so two launches
started in the same second wrote one file: one `mv` failed, and the failure was printed as "cannot read the tool from
origin/main". That is the estate's "a check is only as strong as what it actually compares" defect on top of a race: a
write failure and a genuinely missing file are two different facts, and the helper published the alarming one as the
benign one. The workaround was a human timing rule nobody wrote down.

Three properties follow from that, and each is a rejection of a plausible alternative:

1. **Content-addressed publish, not a fixed cache path.** The published name is `remote-gate-<blob>.py`, the git blob id
   of the file at the resolved commit. Two invocations racing on the same ref therefore publish identical bytes under
   one name, so a rename onto an existing path is *idempotent* rather than destructive; and two different revisions stay
   addressable side by side, which is what lets a run record's `identity=` still name the bytes that ran after a later
   refresh overwrote nothing. A fixed `remote-gate-main.py` cannot do either: it makes concurrent publishers mutate one
   reader's file, and it loses the identity the moment the ref moves.
2. **Unique staging, plus verification of what is already there.** Every invocation stages into
   `.remote-gate-<blob>.stage.<pid>.<rand>` and publishes with one `rename`. The serialised refresh already makes two
   stagers mutually exclusive inside one cache directory, so the unique name is not the race fix — it is what makes a
   crashed invocation's leftover invisible to every later one (nothing ever publishes another's staging file). And a
   copy already present is not trusted *by name*: it is re-hashed with `git hash-object` and must equal the blob, so a
   truncated file left by an interrupted write is replaced instead of being run.
3. **Three refusals, never two.** `could not refresh the cache` (exit 3) is the write/rename/git-read failure, `the
   tool is absent from ref <ref>` (exit 4) is decided only after the ref resolved and the path did not, and an
   unresolvable ref gets its own (exit 5). Folding the first into the second — which the old message did — destroys the
   only information a caller needs to decide between "retry" and "this ref has no tool".

The serialised refresh (`flock` on `<cache-dir>/.refresh.lock`, released by the kernel on death, bounded by
`REMOTE_GATE_CACHE_LOCK_WAIT`) is bounded for a reason: an unbounded wait turns one stuck holder into a stalled lane
batch, and a holder that lost its lock without the kernel noticing does not exist.

## Controller-side host-satellite queue

`scripts/netcup/runner/host-sat-queue.sh` schedules light Run-Gate lanes on
configured runner hosts. It uses the private host table already understood by
`remote-gate.py`, with `queue_lanes` added to each local host row. The table
owns addresses, SSH key paths, provider checks, server identity, and which
lanes a host should receive. That keeps deployment facts out of the repository
and lets the queue and remote-gate use the same identity evidence.

Pausing creates a flag that prevents another lane from starting. The current
lane completes and removes its `.current` marker after the remote result has
been collected. An operator drains that marker before stopping the loop. A
queue update stages a validated file next to the installed target and renames
it atomically only after the loop PID file disappears. This ordering protects
the current lane and avoids a running Bash process reading a partially copied
script. Automatic pauses include the failure context in the flag; if writing
that context fails, the queue still leaves an empty pause flag and records the
failure in its log.
