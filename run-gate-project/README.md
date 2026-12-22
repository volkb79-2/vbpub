# run-gate — the per-project gate entrypoint

**Status:** released as a wheel (`run-gate-vX.Y.Z` tags; see `CHANGES.md`),
adopted by every internal project's gate (cmru's release gate, assay, ciu,
nyxloom, cgprofile, ...). This README describes the current user-facing surface; **`SPEC.md` is the
normative implementation contract**. The installed wheel's SemVer is the
public tool identity. Build-and-adopt handoff: `HANDOFF-P01-build-and-adopt-ciu.md`;
chronological build log incl. every failure:
`HANDOFF-P01-build-and-adopt-ciu-LOG.md`.

Test tiers T0-T3 are part of the public contract:
[adopt and map lanes by event](CONSUMERS.md#normative-test-tiers-t0-t3). The
rationale is in the
[feature design](docs/DESIGN-lane-rework-2026-11.md#2-features-needed) and
[T3 queue and distribution design](docs/DESIGN-lane-rework-2026-11.md#3-t3-trigger-and-distribution).
Assay <= 12.1.1 includes `jobs_max` in judge identity, so changing it
invalidates finished-candidate state. Assay >= 12.2.0 keeps reusable finished
records when only resource settings change; changes to tests, sources, `argv`,
`env`, or Assay version still invalidate. See the [versioned identity rule](CONSUMERS.md#native-r2-worker-selection).

Retained cross-project plan:
[RG-102 / CIU-141 ephemeral CIU launch](docs/PLAN-RG-102-CIU-141.md).

Ephemeral command and Assay lanes can declare `network = "none"` to disable
Docker networking for that lane container, with an optional environment
setting and lane-level override. The [consumer guide](CONSUMERS.md#lane-network-mode)
shows the config and [design guide](docs/DESIGN-GUIDE.md#per-lane-network-boundaries-belong-on-the-ephemeral-lane-container)
explains the mode boundary and compatibility choice.

## Built deltas vs this design (all recorded, none silent)

The build stayed faithful to the intent; four things crystallized differently
than the prose predicted (full rationale in `SPEC.md` §8 and the LOG):

1. **Central defaults (controller A2):** shared environment facts live in a
   repo-root `run-gate.root.toml` — the NEAREST STRICT ANCESTOR of the project
   dir. At P01 build time environments only (`[lanes.*]` there was
   rejected) — **superseded by RG-16 (`R-22`)**: central `[lanes.*]` are
   legal shared lanes every consuming project inherits BY NAME. Project
   tables shadow a central name entirely (auditable override, no field
   merging). Lookup stops at the project's Git toplevel, so a nested standalone
   repository cannot inherit an enclosing repository's config.
2. **Config discovery:** without `--worktree`, the project config is found
   in the current working directory. The installed console command carries
   no project identity in its executable path. With `--worktree`, run-gate first
   preserves that project's path relative to its Git toplevel, then reads
   `run-gate.toml` and the nearest `run-gate.root.toml` within that Git tree.
   A missing target `run-gate.toml` is an error; the invoking checkout's
   lanes are never substituted (see the
   [design rationale](docs/DESIGN-GUIDE.md#a-worktree-is-the-complete-judgment-boundary)).
   Invoke Run-Gate from the project directory that owns `run-gate.toml`.
3. **Slice policy (controller A3):** the repository root's central
   `[environments.tester-unified]` binds `cgroup_slice_env` to
   `$CGROUP_PARENT_DEV_GATES`, so every inheriting project uses the same
   host-provided gates tier. `cgroup_slice` remains available for an explicit
   per-environment override, and a project may use `cgroup_slice_env` when it
   needs a different host variable; where host systemd is reachable, run-gate
   requires `LoadState=loaded` and a non-empty `FragmentPath`, so a transient
   typo-created slice does not count as installed. In container contexts the
   outer gate launcher verifies host placement. nyxloom's dev gate migrated
   OFF its hardcoded `nyxloom-gates.slice` literal (prod-instance intent).
4. **Lane schema final:** `memory` (docker `--memory`, per-lane RAM
   overrides; superseded by `resources.memory`), `resources` (`R-29`: a
   table — `memory`, optional `memory_max` placement ceiling for daemon-backed
   exec/bare-host lanes, `memory_swap`, `pids` (`--pids-limit`), `cpu_weight`/`io_weight` advisory,
   `shared`, and — RG-48, `R-29` amended — `cpus`, a decimal string →
   `docker run --cpus`, with an environment-level fallback
   `[environments.<e>.resources] cpus = …`), `clean_tree` (default TRUE —
   refusals are the doctrine; nyxloom adopts `false` explicitly until
   NL-1), `assay_command` optional (omit it for the selected worktree's
   `assay/` source; supply it for an external immutable artifact), `budget` (hard wall-clock bound; assay state remains resumable), `stall_timeout` (rev 34,
   RG-36/`R-40c`: same `\d+[smh]` grammar as `budget` and read beside it,
   but it bounds SILENCE in the lane's liveness signal — an assay lane's
   progress file, or (RG-41, rev 36) a command lane's own log-stream
   arrival times, `SPEC` `R-40f` — never total elapsed time. Legal on both
   `assay` and `command` lanes since RG-41, and since RG-320 (`P1` of
   [the no-time-budgets design](../../docs/design/no-time-budgets/DESIGN.md))
   **every watched lane is bounded even when it declares nothing**: a COMMAND
   lane's default bound is `DEFAULT_STALL_BOUND_SECONDS` = 300 s, an ASSAY lane
   keeps the auto bound it already had (RG-7: `max(300s, 3x its published
   cadence)`, or 600 s between `command_finished` and the R2 `plan`) — and the
   disclosure line plus the run record's `stall_bound` name the number AND its
   source (`declared` / `auto` / `auto-derived`, the last for an assay lane,
   whose derivation is a RULE and is published as that rule rather than as a
   number invented before the lane ran). What judges the silence differs by
   kind: an assay lane's progress file; a container command lane's `docker logs -f` arrival
   times; an exec or bare-host command lane's own output stream (RG-320 added
   that signal — before it, a host/exec lane's `stall_timeout` loaded clean and
   did nothing); a SEQUENCE lane has none of its own, its members carry the
   watches (`SPEC` `R-40i`). An AUTO bound (only) pauses when host memory
   `full avg10` PSI exceeds 5; CPU contention and IO PSI alone never pause its
   300 s clock, exactly as `ProgressWatch` does
   ([design rationale](docs/DESIGN-GUIDE.md#every-watchable-lane-is-bounded-and-which-signal-is-never-guessed-rg-320)).
   The documented shape for
   a mutation lane is a generous assay `budget` +
   `judge.mutation.budget_per_candidate` + this key; progress output is
   scoped to the latest Assay run header, with rates and ETAs based on that
   run's candidate events ([design rationale](docs/DESIGN-GUIDE.md#progress-is-scoped-to-the-current-assay-run)),
   `profile` (RG-55:
   `false` to opt a lane out of profiling entirely, or a table
   `{enabled, damon}` overriding `[profile]`'s own defaults — SPEC
   `R-43h`); and `resource_observer = "cgprofile"` for an Assay or command
   lane in any resolved `mode = "ephemeral"` environment, which exposes only
   the read-only observer directory to recover hidden cgroup ancestors for native
   `R2. These lanes declare local memory and PID ceilings and cannot add arbitrary
   host mounts. `judge = "assay"` (RG-285) asks Run-Gate to provide the Assay
   judge to a command lane whose image has no Assay and no pip: the judged
   worktree's `assay/` and `libraries/cowtree` source are mounted read-only
   at their own paths and any other mount at or under them is refused, the
   judge's import roots are prepended to
   `PYTHONPATH` beside `RUN_GATE_JUDGE_PYTHON`, an in-lane `find_spec` guard
   refuses any other `assay`, and the judge's commit/version/dirty state is
   recorded with the verdict ([details](#run-gate-provides-the-assay-judge-rg-285)).
   A refusal names the module that was wrong and where it resolved (its origin
   file, the shadowing namespace directory, or that nothing of that name is
   importable); regenerated bytecode caches (`__pycache__`, `*.pyc`) do not
   count as a dirty judge.
   Run-Gate reads `CGPROFILE_CONTROL_SOCKET` and
   `CGPROFILE_OBSERVER_SOCKET` from its process environment; it does not read a
   host record file or supply a socket path default. Control is required when
   profiling is enabled and for every observer lane; the observer endpoint is
   required only for observer lanes. A missing value is an infrastructure error
   naming the variable and pointing to `cgprofiled doctor` and the host endpoints
   record. `RUN_GATE_PROFILE=off` explicitly opts out of profiling, while an
   observer lane still needs both endpoints for its version preflight and mount.
   If an endpoint or daemon capability check fails, the refusal names the
   observer declaration and explains that RUN_GATE_PROFILE=off does not waive
   this preflight.
   Before launch, Run-Gate requires the daemon to advertise observer contract 2
   at the observer environment value and `listening = true`, and checks the
   observer directory before mounting it read-only at the same path. The
   in-lane `ASSAY_RESOURCE_OBSERVER_SOCKET` value equals
   `CGPROFILE_OBSERVER_SOCKET`. A command wrapper that invokes Assay must
   preserve that variable for its Assay process. It does not expose the control
   socket or change the lane's private cgroup namespace. See the
   [R2 observer design](docs/DESIGN-GUIDE.md#private-namespace-r2-uses-a-read-only-cgroup-observer)
   and [consumer setup](CONSUMERS.md#native-r2-resource-observer).
   `[profile]` accepts profiling policy and bounded `admission_wait`; its
   removed `socket_path` key is refused by name. There is no legacy endpoint
   fallback. See the
   [endpoint design](docs/DESIGN-GUIDE.md#host-service-sockets-use-a-per-level-layout)
   and [consumer setup](CONSUMERS.md#profiling-endpoints-from-the-host-environment).
   Host Docker GID checks use the explicit `RUN_GATE_HOST_DOCKER_GID` override,
   then `MDT_HOST_DOCKER_GID` from the host launcher; the Docker API socket's
   owning GID is not a substitute. Run-Gate refuses a control socket in the
   Docker group and checks that the caller can access `cgprofile-control`.
   The control socket is the only carrier; the former `transport`, `daemon`, and
   `socket_path` settings and
   `RUN_GATE_PROFILE_TRANSPORT` were removed (RG-156) and are refused by name.
   An unreachable socket degrades to the basic profile with one warning that
   names the cause (`socket-not-mounted`, `socket-missing`, `daemon-refusing`
   or `socket-permission`).
   Daemon-backed exec and bare-host lanes may request measured memory
   placement; ephemeral lanes use the selected, verified gate cgroup parent.
   The inherited tester environment resolves it from `cgroup_slice`, then
   `cgroup_slice_env`, then `$CGROUP_PARENT_DEV_GATES`; a missing selected
   value is a hard error, never an unconfined Docker launch. Long-running
   application stacks receive `$CGROUP_PARENT_DEV_BACKGROUND` separately
   through the environment's declared `forward_env`.
   A daemon watch is one reader per session and records readings/verdicts;
   `killed` follows the declared stall path and `reported` is one warning,
   never a profiling verdict. The additive `unknown` state is informational:
   Run-Gate continues consuming the stream without calling it stalled, so a
   later `killed` verdict is still handled. When the daemon/watch is unavailable, the
   in-process assay watch bounds the baseline heartbeat, for an R2 lane the
   wait for the plan (600 s), and the plan's
   calibrated cadence and pauses its idle clock while host memory PSI `full avg10` is above 5. Before a
   daemon-backed lane starts, R-45 admission checks the verified gates slice;
   any wait is bounded by `admission_wait` (10m default), then the lane
   proceeds with one warning rather than being refused or changing its
   verdict. `--dry-run` reports `would-wait` without waiting, reserving
   capacity, starting a profiler session, or starting the lane. This is an
   observational headroom check, not an atomic reservation; see the
   [admission design rationale](docs/DESIGN-GUIDE.md#bounded-headroom-admission-is-observational-not-atomic).

## Gate and evidence

### Closed results and explicit runner modes

run-gate retains the judge's raw exit code in the result and returns one of
five process statuses: **PASS 0**, **FAIL 1**, **ERROR 2**, **NOT_RUN 3**, or
**BUDGET_EXCEEDED 4**. A command's non-zero code is a FAIL, including pytest
5 for an empty collection; an ERROR or NOT_RUN result names its reason. Use
`--json` to read `verdict`, raw `exit_code`, `reason`, `log_path`, and assay
outcome and admission as structured result fields. The full mapping is in
[the CLI contract](SPEC.md#2-cli-contract).
For an Assay lane, run-gate verifies that the process exit code equals the
verdict artifact's `exit_code`, and that the artifact's outcome uses Assay's
closed exit table (PASS 0, FAIL 1, ERROR 2, NO_MEASUREMENT 3,
BUDGET_EXCEEDED 4, INCONCLUSIVE 5). A missing or inconsistent value is
infrastructure ERROR with the raw process code and Assay outcome retained; a
PASS verdict alone cannot override a failed runner.
NOT_RUN reasons are closed: realness-mismatch, service-down,
environment-down, environment-mismatch, env-missing, external-missing,
external-down, dirty-tree, no-headroom, lock-busy, no-base, judge-floor,
judge-digest, provenance-mismatch, and state-mount.

### Host-owned job events

A host runner can request a private event stream with the paired flags
`--event-file /absolute/host/path/events.jsonl --job-id ID`. The file must
stay outside the judged checkout and every path mounted into the lane
container. Run-Gate writes the container identity before relaying lane output,
then writes its verdict after the anchored summary line; `--json` keeps its
JSON result on stdout and prints that summary on stderr. Missing verdict events
are never PASS. See the [consumer acceptance rule](CONSUMERS.md#host-owned-job-event-file)
for the ID grammar and the required agreement between event, log, process
status and container inspection (the checkout mount in both modes; Docker
labels only for a container Run-Gate started).

### Combined resource settings

Run-Gate reads one `[resources]` table from central/project defaults,
environment defaults, and each lane. Lane settings win over project,
environment, and central settings; `--io-sync` and `--cow off` are lane-run
overrides. `io_sync` defaults to `strict`; `durable` is lane-only, and
`relaxed` is allowed only for ephemeral lanes whose image advertises the
eatmydata library label. Relaxed runs mount a generated, read-only
`/etc/ld.so.preload` file and do not join history when selected by CLI
override. `--cow off` is also recorded and excluded from history. A durable
lane refuses every `--io-sync` override, including
`--io-sync strict`; its lane declaration is absolute. CoW mode comes from
`[resources.cowtree] mode` and maps to
`COWTREE_MODE`; `MDT_COW_ROOT`, when set, is bound at the same path for an
ephemeral lane. Run-Gate refuses commas, colons, or newlines in CoW and
repository mount paths before any Docker call; extra-mount paths reject commas
and newlines, with colon reserved as their list separator. `ram_target` and
lane-level `candidate_ram` stay inside Run-Gate and are not forwarded to Assay.
In vbpub, the central `tester-unified` environment and CMRU's separate
`cmru-mutation` environment select `io_sync = "relaxed"`; the general default
remains `strict`, and IO-measurement lanes stay `durable`. See the
[design rationale](docs/DESIGN-GUIDE.md#combined-resource-settings).
Ephemeral lane containers also preload the KSM opt-in shim advertised by
their image, by default. Use `ksm = false` on a lane, `[defaults].ksm =
false`, `RUN_GATE_KSM=0`, or `--no-ksm` to opt out; the image must carry
`org.vbpub.tester.ksm-optin`. Run-Gate composes KSM with eatmydata in one
read-only `/etc/ld.so.preload` mount and reports a best-effort merge count.
The shim is silent on stdout and stderr whether the kernel accepts or rejects
the opt-in; it has no verbose-banner setting. If the image is not local yet,
Run-Gate prints one notice and continues to Docker's usual pull. The current
CIU shim supports x86-64; ARM64 images without the label produce one notice
and continue without KSM. See the [KSM consumer contract](CONSUMERS.md#ksm-opt-in)
and [design rationale](docs/DESIGN-GUIDE.md#ksm-preload).
The measured identical-page probe shared about 359 MiB, while three pytest
workers shared about 1 MiB from roughly 390 MiB anonymous and gained little.
See the [KSM consumer contract](CONSUMERS.md#ksm-opt-in) and
[design rationale](docs/DESIGN-GUIDE.md#ksm-preload).
Native R2 Assay lanes
can opt into worker selection with `jobs = N` or `jobs = "auto"`; the
`--jobs N|auto` lane flag overrides that setting. Auto derives a count from
Assay's `jobs_max`, an enforced CPU cap, an enforced memory cap, the greater
of declared candidate RAM and measured candidate p95 RSS (or the conservative
1 GiB estimate when neither is available), and the remaining candidate
estimate. With no measurement history, a declared candidate RAM value is used
by itself. The selected estimate source is shown in the INFO line and recorded
in Run-Gate evidence.
Without an enforced CPU or memory cap, auto stays at one worker even if the
probe can see more host capacity. Run-Gate sends `--jobs` only to Assay 11.0.0
or newer; old or unknown versions keep auto/one-worker runs serial, and an
explicit count above one is refused. Run-Gate also selects at most one worker
unless Cowtree confirms the btrfs CoW workspace Assay requires. With no
`jobs` setting, Run-Gate leaves Assay's serial default untouched. An auto
selection may run the capacity and Cowtree probe during `--dry-run`, but it
does not start the judged mutation lane. `[resources] r2_oversubscribe`
(RG-266, default `"1.0"`, recommended opt-in `"1.5"`) places that many
workers per enforced CPU, because candidates spend part of their time in
I/O; memory is never oversubscribed. With Assay 12.2.0 or newer (checked
from the inventory version), a native R2 lane can also be run as shard
instances (`--shard K/N`, each with its own container, store and verdict)
and merged strictly (`--merge-shards N`: every shard store must exist and
be complete for the current judge and plan), resumed across a judge change
(`--carry-over DIR --carry-over-reason TEXT`), merged from another store
(`--merge-state`) or restricted to a candidate list (`--only-candidates`,
`--exclude-candidates`). Any other Assay flag — `--merge-manifest`,
`--carry-forward`, `--merge-shard-store`, `--reuse-from`,
`--candidates-file`, a future store flag — travels after `--` and is passed
to Assay unchanged: Run-Gate forwards those arguments opaquely and checks
only its own flags and the visibility of the paths, so a new Assay store
flag needs no Run-Gate change (the judge must report it in
`assay capabilities --json`, which is Assay 12.3.0 or newer: an older judge
refuses the forwarded form by name before a container starts). See
[shard, merge, carry over and target](CONSUMERS.md#shard-merge-carry-over-and-target-a-native-r2-lane-rg-265) and
[Assay flags after `--`](CONSUMERS.md#assay-flags-after----for-an-assay-lane-rg-297). See the
[consumer example](CONSUMERS.md#native-r2-worker-selection) and
[design rationale](docs/DESIGN-GUIDE.md#native-r2-worker-selection). A
source-backed lane uses the selected worktree's `assay/` even when its tester
image or Run-Gate wheel is newer; see the
[old-checkout restart recipe](CONSUMERS.md#restart-an-old-source-backed-checkout-after-a-judge-upgrade-rg-270).
A mixed-mode sequence is stored per
member and excluded as an aggregate history measurement. See the [resource settings design](docs/DESIGN-GUIDE.md#combined-resource-settings)
and [consumer examples](CONSUMERS.md#combined-resource-settings). Resource
RAM targets are configured in TOML; there is no `--ram-target` command-line
option.

**Interrupting a run (SIGTERM / Ctrl-C; RG-109).** A client stopped
gracefully while it waits on its lane removes the container it started and
clears the in-flight record on the way out (the same `finally` every other
exit takes; a second SIGTERM or SIGINT during that cleanup is deferred until
the container is gone and the record cleared, then re-raised — never raised
mid-cleanup), prints one `interrupted before a closed result` line and exits
ERROR 2. Two limits: the deferral is installed, and afterwards restored, one
signal at a time a few statements after the cleanup begins, so a signal in
either gap is handled by whichever handler is bound at that instant; and it cannot
outlast a supervisor's kill timer (`docker stop` sends SIGKILL after ~10 s,
systemd after `TimeoutStopSec`) — if the profiling `stop` or `docker rm -f`
is still running when SIGKILL lands, removal is not guaranteed and the next
invocation adopts or collects the container like any dead client's. Adoption by a
later invocation (follow / collect / `--fresh`) is for a client that DIED
(SIGKILL, crash, reboot), not for one that was asked to stop. The one window
in which a stopped client keeps its container is between a successful
`docker run -d` and the wait (the profiling `ctl start`, up to 10 s): the
container and its in-flight record are kept, adoptable, and the client says
so with the exact `docker rm -f <name>` to discard it and that the lane budget
is not enforced while no client is attached. An exec-mode lane's in-container
process is bounded by its own `timeout` wrapper regardless.

Container lanes receive Git's `safe.directory=*` through per-process
`GIT_CONFIG_COUNT` variables, appended after any entries the runner already
set. Run-Gate writes no global config or lock file, so its setup does not
contend on a shared config lock. This needs **Git 2.38 or newer** in the lane
image: older Git ignores the entry, and the lane refuses up front with exit 2
naming the floor instead of failing later as "dubious ownership". Live
concurrent exec-mode acceptance is the one remaining RG-99 item. Use one user
per test container. See the
[design rationale](docs/DESIGN-GUIDE.md#concurrent-exec-lanes-use-read-only-git-safety)
and [consumer guidance](CONSUMERS.md#exec-mode-git-safety).

Every `[environments.<name>]` declares `mode = "ephemeral"`, `"exec"`, or
`"host"`. Names carry no behavior: `host` and `bare-host` are ordinary names
that exist only when declared — `host` is a container only when its
declaration says `mode = "ephemeral"`, and a "no container" environment is
`[environments.bare-host]` with `mode = "host"`, which runs on the invoking
host. A lane naming either one undeclared is refused with that declaration
and the migration command below. Existing configs can be migrated one at a
time without losing comments:

```console
run-gate migrate-modes run-gate.toml
run-gate migrate-modes run-gate.root.toml  # when this repo has one
```

The tool refuses a missing mode. Review the diff, then migrate wrapper
assumptions separately. See the [mode rationale](docs/DESIGN-GUIDE.md#runner-modes-name-the-runtime-contract) and the
[consumer migration steps](CONSUMERS.md#closed-results-and-runner-mode-migration).

Ephemeral container environments may also declare `image_env = "NAME"`. If
that environment variable is set, its non-empty value selects the image for
that invocation; if unset, the declared `image` remains in effect. This lets a
release gate use a receipt-specific image without replacing a shared tag such
as `tester-unified:local`. Run-Gate prints the override source and effective
image, then records the declared image, selected value, and actual Docker image
ID (or why it could not be read) in `run-gate history --json`. The override is
read by the Run-Gate process that starts the container and is not forwarded
into it. See the
[image identity rationale](docs/DESIGN-GUIDE.md#per-invocation-image-identity)
and [consumer example](CONSUMERS.md#per-invocation-image-selection).
A Run-Gate release must be followed by a rebuild of the shared `tester-unified:local`
image, or the next tool's release gate refuses; see
[After a Run-Gate release: rebuild the image](../tester-unified/README.md#after-a-run-gate-release-rebuild-the-image).

### xdist workers for command lanes (RG-146, RG-147)

A pytest-based command lane can run its tests on parallel xdist workers
without run-gate rewriting its argv. The lane declares the count and carries
the token where the worker count belongs:

```toml
[lanes.unit]
kind = "command"
environment = "tester-unified"
argv = ["bash", "-c", "cd {worktree}/lib && exec python -m pytest -n {workers} -q"]
workers = "auto"        # int >= 1 or "auto"; absent = no xdist handling at all
workers_max = 4         # default 8
xdist_safe = true       # required for workers != 1
[lanes.unit.resources]
memory = "4g"           # enforced caps are required for workers != 1
cpus = "3"
worker_ram = "600m"     # optional conservative per-worker RAM when nothing is measured
```

- **Token.** `{workers}` is substituted in the argv (a lane with `workers`
  and no token, or a token without `workers`, is refused at load) and
  `RUN_GATE_WORKERS` is exported. `workers = 1` is the scaling baseline: one
  xdist worker plus the controller. `--workers N|auto` overrides the lane for
  one run.
- **Safety conditions.** `workers != 1` requires `xdist_safe = true` (the
  suite's isolation contract: Docker object names that include
  `PYTEST_XDIST_WORKER` and the run id, port 0 or per-worker port ranges,
  `tmp_path` only with `HOME`/`XDG_*` per worker, per-worker or file-locked
  session services, no process-global mutation, green under `-p randomly` and
  `--dist loadfile`). An ephemeral lane also needs enforced `resources.memory`
  and `resources.cpus`; a bare-host or exec lane needs
  `resource_observer = "cgprofile"` placement, and since run-gate cannot see
  those caps, `auto` stays at 1 there.
- **`auto`.** `max(1, min(workers_max, floor(cpus / max(0.25, per-worker cpu
  share)), floor((memory x 0.75 - controller RSS p95) / per-worker RSS p95),
  floor(io_write_cap / per-worker write rate) [only with an io write cap],
  floor(tests_collected / 20)))`. The inputs are the per-worker numbers of
  clean, passing runs: the latest `--scaling` run, or the last two or more
  runs (the highest recent p95 is used, like R2's candidate RAM). With no
  clean profile, or without caps, `auto` selects 1 and the INFO line
  (`run-gate: xdist workers: ...`) says why; the selection, every term and
  the basis are recorded as `workers` in the history entry. `worker_ram` is
  the per-worker RAM when no p95 is measured. There is no way yet to declare
  an io write cap, so the io term is never active.
- **Per-worker numbers.** The wheel installs the pytest plugin
  `run_gate_profile` (active only when `RUN_GATE_PROFILE_DIR` is set, which
  run-gate does for workers lanes). In the controller and in every worker it
  opens a cgprofile `process-tree` window and writes one
  `resource-profile/1` file; run-gate folds them into the history entry as
  `per_worker` (rss, cpu, io distributions: p50, p95, max, n), `controller`
  and `tests_collected`. Without an observer the profile is `NO_MEASUREMENT`
  and `auto` stays at 1. The cgprofile side of the window wire (CP-39) is not
  shipped yet, so these numbers appear once it is.
- **Isolation check at run time.** When a lane run at N > 1 fails with
  pytest's failure exit code, run-gate re-runs it once serially (`{workers}`
  = 1, `PYTEST_ADDOPTS=--lf`). A failure that passes serially is reported as
  `INCONCLUSIVE/XDIST_ISOLATION` naming the tests: verdict `FAIL` (the closed
  verdict table has no fifth value), reason `XDIST_ISOLATION`, history outcome
  `inconclusive`, never a PASS and never a history measurement. A failure
  that also fails serially is an ordinary FAIL.
- **`run-gate <lane> --xdist-parity [--workers k]`** runs N=1 and N=k (default
  2), compares per-test junit outcomes, and stores the proof in
  `.run-gate/xdist-parity/<lane>.json` keyed by the lane config digest
  (argv, environment, caps, ...; not `workers`/`workers_max`/`budget`). Every
  run at N > 1 prints the parity state (`proven`, `stale`, `absent`); a
  missing proof warns, it does not refuse.
- **`run-gate <lane> --scaling 1,2,3,4 [--repeat 1:3,*:2]`** runs the lane at
  each count, baseline first, one container at a time, every step recorded
  like an ordinary run (one history entry per commit and worker count), and
  prints the T2/T3 table: N, reps, wall p50, speedup, efficiency, lane memory
  peak, per-worker RSS p50/p95/max, per-worker CPU p50, IO write p95, stall,
  contaminated, same outcomes as N=1. A step whose record is contaminated is
  repeated once, then labelled; an outcome mismatch with N=1 is listed per
  test and ends the run as `XDIST_ISOLATION`. Native R2 `--scaling` (candidate
  subsets) is not implemented.

### PID 1 and cgroup resource failures

run-gate refuses to start as container PID 1, where orphaned lane processes
would accumulate instead of being reaped. Start Docker containers with
`--init` or set `init: true` on the Compose service. During each real lane,
run-gate samples its cgroup v2 `pids.events` and `memory.events` counters. A
refused fork or OOM kill forces ERROR/2 even if the lane reports success. Any
raw status already known remains in the result, including when the post-lane
counters are unavailable or cannot be compared safely. The standalone
`--version` operation remains available. See the [design rationale](docs/DESIGN-GUIDE.md#pid-1-and-cgroup-resource-events)
and the [consumer setup](CONSUMERS.md#init-reaping-and-resource-events).

Ephemeral gate lane containers start with Docker `--oom-score-adj 500`. Linux
uses this OOM score adjustment to make a gate lane more likely to be selected
than the controller when host memory is exhausted; `memory.low` does not choose
the OOM victim. Run-Gate prints the value and includes it in the live and
dry-run Docker argv. The setting covers only the detached gate lane container:
short `docker run --rm` probes, `docker exec` lanes, and bare-host lanes do not
receive it. See [the design guide](docs/DESIGN-GUIDE.md#gate-lane-oom-priority).

For Assay lanes, `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` maps to gate
`ERROR`: the R2 measurement could not be made safely, so the gate must not
report a product failure. Before applying that mapping, run-gate checks the
claims and external evidence in the verdict: an independent `BUDGET_EXCEEDED`
remains `BUDGET_EXCEEDED`, and an independent `FAIL`, `INCONCLUSIVE`, or other
`NO_MEASUREMENT` remains `FAIL`. Only an R2 observer refusal alongside passing
claims and evidence becomes infrastructure `ERROR`; malformed claim or
evidence records also become `ERROR`. Other Assay `NO_MEASUREMENT` and
`INCONCLUSIVE` outcomes retain their existing FAIL mapping. See the
[Assay result rationale](docs/DESIGN-GUIDE.md#assay-unavailable-observation-is-an-infrastructure-error).
This v16 reason-code contract requires Assay 10.0.0 or newer.

### Native sequences and imported assay lanes

`kind = "sequence"` runs declared member lanes in order, records each member
and the composite, and can stop at the first non-PASS result. A project can
declare `[project].trunk` once: a merge commit at the trunk tip uses its first
parent as the request base; a non-merge trunk tip returns NOT_RUN with
`no-base`. A sequence resolves that base once and passes it only to members
that request one. This replaces shell conjunctions that hide nested run-gate
statuses. The user guide has a [native sequence example](CONSUMERS.md#native-sequences-and-trunk-bases);
the [design guide](docs/DESIGN-GUIDE.md#sequences-own-the-whole-composite) explains
the base and status contract.

External Assay consumers can declare one pinned judge and import lane names
from `assay lanes --json` with
`import = { environment = "<e>", lanes = "all" | [<names>] }`. Imported
lanes inherit the shared command and pin; a project lane with the same name
overrides it. This is the v7 shape chosen to carry directly into CIU v8's
`[testing.judge] import` contract. See the [consumer example](CONSUMERS.md#shared-assay-lane-imports).
Run-Gate asks for inventory only when the answer needs it. Help, `--list`,
an omitted lane and unrelated local lanes never probe, so they stay usable
while a persistent judge is stopped; `--list` says on stderr that the import
was not queried and keeps its three-column machine-readable output. `doctor` except `--prune`,
`--check-env`, and `history` / `footprint` over every lane do resolve it, and
refuse with a remedy if the judge is unavailable rather than report a clean
result or write a manifest that omits imported lanes.

An assay lane can pass `--reuse-from PATH`, repeatable `--rejudge ID`, and
`--rejudge-outcome BUCKET` to one selected Assay run, and any OTHER Assay flag
after `--` (Run-Gate forwards it opaquely; see [Assay flags after
`--`](CONSUMERS.md#assay-flags-after----for-an-assay-lane-rg-297)); that
forwarded form needs Assay 12.3.0 or newer. A command
lane accepts arguments after `--` only when it declares
`accepts_args = true`; sequences and composite commands refuse them. See
[selective requests](CONSUMERS.md#selective-lane-requests)
and the [request-scope rationale](docs/DESIGN-GUIDE.md#selective-requests-stay-with-the-selected-lane).
Run-Gate checks the Assay inventory version before forwarding these options.
It accepts stable `X.Y.Z` releases and worktree source builds shaped as
`X.Y.Z.devN+g<7-64 lowercase hex digits>[.dYYYYMMDD]` (an optional leading
`v` is allowed). A stable version with local metadata, a `.devN` version
without its Git revision, or an opaque or below-floor version is refused; see
the [version-floor rationale](docs/DESIGN-GUIDE.md#selective-requests-stay-with-the-selected-lane).

Every assay lane receives `--resume`, a worktree-local progress file, and a
durable `--state-dir` under the checkout that owns the shared Git directory.
The default state root is `<checkout>/.run-gate`; container environments can
declare `state_root` for a different durable mount. For a fresh ephemeral
container or bare-host lane, Run-Gate creates its default root when absent
and refuses a symlink or other object in its
place, then checks that root and the deepest existing directory on the keyed
state path as the lane user. An explicitly configured `state_root` must
already be mounted and writable. For an ephemeral or bare-host lane, `doctor`
reports an uncreated default root as unverified until the lane creates and
probes it; an exec runner is probed directly. Run-Gate also derives
`GIT_CEILING_DIRECTORIES` and the test command's temporary path
(`RUN_GATE_TMPDIR`, and `TMPDIR` when safe — see below) from the verified
state path, so a guessed container path cannot move tests into an unmapped private
`/tmp`. An unavailable or unwritable state area is
NOT_RUN/`state-mount`, not a test failure. The durable-state option requires
Assay 5.2.0. Read the
[state contract](CONSUMERS.md#resume-progress-and-durable-assay-state) and
[mount rationale](docs/DESIGN-GUIDE.md#assay-resume-state-needs-an-environment-owned-mount)
before removing an ephemeral worktree.

Assay allocates its own snapshot scratch under `TMPDIR`, and that scratch must
be outside the judged repository. Run-Gate therefore never makes the default
in-repo `<checkout>/.run-gate` the Assay judge's `TMPDIR`: a state root inside
the judged worktree is exported only as `RUN_GATE_TMPDIR`, which Assay ignores,
so snapshot-isolated R1–R3 lanes run with the default root and every lane
keeps the same state layout. A root outside the judged worktree (an explicit
`state_root`, or the main checkout's root seen from a linked worktree) is also
exported as `TMPDIR`, so a lane that forwards `TMPDIR` by `env_passthrough`
is unchanged. To hand the verified path to the test command in the in-repo
case, map it in `assay.toml`; see the
[consumer recipe](CONSUMERS.md#resume-progress-and-durable-assay-state) and the
[scratch rationale](docs/DESIGN-GUIDE.md#assay-resume-state-needs-an-environment-owned-mount).

Projects inside the checkout keep their relative path key. A project outside
the checkout uses a separate `assay-state-external/<sha256>` path based on its
resolved absolute path, avoiding aliases between paths that sanitize to the
same string.

In internal source mode, run-gate checks and invokes Assay with the same
isolated Python interpreter and selected worktree source. It rejects regular
project-local shadow modules without executing them and ignores `PYTHONPATH`
shadows. It also checks that the verdict's `assay_version` and commit identify
the recorded run. External artifact mode continues to require complete
`judge_provenance`. An inflight Assay record keeps the launch-time identity
mode, so re-attachment does not reinterpret an old verdict after config
changes or pass it as a command result if the lane kind changed. See the [source identity rationale](docs/DESIGN-GUIDE.md#source-backed-assay-identifies-code-as-source)
and [Assay adoption and recovery](CONSUMERS.md#assay-lanes-projects-that-adopt-assay-the-quality-partnership).

### Private Run-Gate scratch root

Run-Gate's own private scratch for Git config overlays stays in the system
temp directory by default (normally `/tmp`, or the existing `TMPDIR` choice),
with its existing `<repo>/.run-gate/tmp` fallback. To deliberately use another
runner-visible directory, put this complete central config in
`run-gate.root.toml` and create/bind-mount the directory before running a lane:

<!-- run-gate-config -->
```toml
schema_version = 1

[defaults]
temp_root = "/mnt/gate-scratch"
```

The project `run-gate.toml` can set the same key and takes precedence. A
configured root must exist, be a real writable directory, and be visible on
the host through Run-Gate's mount mapping; an invalid root refuses before the
lane, without a fallback. Because the path becomes a Docker mount source, it
cannot contain commas, colons, LF, CR, or NUL. `--dry-run`, `doctor`, and
`doctor --prune` use the same selected root. This setting does not move Assay
state or test-command temporary files. See the [consumer recipe](CONSUMERS.md#private-run-gate-scratch-root)
and [design rationale](docs/DESIGN-GUIDE.md#explicit-placement-of-run-gates-own-scratch).

### Run-Gate provides the Assay judge (RG-285)

A language lane image deliberately ships neither pip nor Assay
(`tester-unified-rust` today), and a lane must not have to spell out an
`PYTHONPATH=<worktree>/assay/src:...` incantation to reach the judge: that
incantation let the LANE, not the gate, decide which judge judged it. One lane
key moves that decision to Run-Gate:

```toml
[lanes.assay-r1]
kind = "command"
environment = "tester-unified-rust"
judge = "assay"
```

`judge` is a closed vocabulary (`"assay"` only) and is legal on a
`kind = "command"` lane whose resolved environment is `ephemeral`. Run-Gate
then:

- mounts the judged worktree's `assay/` and `libraries/cowtree` **read-only at
their own paths**, and **refuses** any other mount (`RUN_GATE_EXTRA_MOUNTS`
included) whose target is at or under a judge tree — Docker resolves mounts by
DESTINATION depth, not by argv order, so a deeper mount would silently win for
its subtree;
- prepends the judge's import roots to the lane's `PYTHONPATH`, sets
`RUN_GATE_JUDGE_PYTHON` to the interpreter resolved in-lane, and refuses a
missing interpreter or a resolved `assay` that is not the provided one
(`PYTHONNOUSERSITE`/`PYTHONDONTWRITEBYTECODE` keep an image's own copy out and
the read-only tree unmodified); those two refusals end on the code Run-Gate
reserves and maps to ERROR itself, so a lane cannot declare its way to a PASS;
- records the judge's identity — commit, `assay-v*` version, and whether the
judge trees were dirty (ignored and untracked files included, read from
`git status`'s bytes so an odd filename cannot break the answer) — in the run
record and in `history`, and prints it, flushed as it is written, before the
lane starts; a re-attached run keeps the judge it was started with.

The judge's source is derived from the judged tree, never declared: in-repo
consumers take their own checkout's source (no pip, no install step, nothing to
fetch), so `network = "none"` lanes are unaffected. A checkout without assay
is NOT_RUN/`external-missing` before admission, locks or a container — never a
run that silently skipped the judge, and a SEQUENCE decides that for its judge
members before its first member starts. A lane whose resolved environment is
not `ephemeral` is refused at load, whichever config file declared the
environment. `kind = "assay"` lanes are unchanged and
keep their own pinned/installed judge. See the
[adoption recipe](CONSUMERS.md#run-gate-provided-assay-judge-rg-285) and the
[design rationale](docs/DESIGN-GUIDE.md#the-judge-is-provided-by-the-gate-not-the-image).

### Daemon-wide count admission and failed evidence

Count admission is an opt-in project switch backed by Docker-name tickets, so
gates on one daemon share one compare-and-swap and one published count cap.
It defaults off. Enabled runs, `admission set`, and `admission show` require a
local Docker Unix endpoint so every client addresses that daemon. Operators
publish and inspect the cap with
`run-gate admission set|show`; enabled lanes record their ticket, wait in
ticket order, and return NOT_RUN/`no-headroom` when the wait expires. The lane
budget starts once its runner locks and admission ticket are held, so queue
time is excluded. The [admission guide](CONSUMERS.md#daemon-wide-gate-admission) gives the config
and operator commands; the [design rationale](docs/DESIGN-GUIDE.md#docker-names-order-daemon-wide-admission)
covers the Docker object protocol.

`run-gate status [--worktree PATH] [--json]` reports the selected project's
inflight records, run-gate's host-wide exec-runner lock holders and waiters,
and the daemon's published admission cap, tickets, and tombstones. It only
reads those sources. A missing or unreadable source is reported as ERROR 2
with the available partial results. `doctor` checks an enabled admission
config's local ticket image, published object, and readable positive cap;
the image check uses `docker image inspect` and does not start a ticket
container. See the [status and doctor guide](CONSUMERS.md#runner-occupancy-status)
and [scope rationale](docs/DESIGN-GUIDE.md#status-uses-the-authoritative-host-signals).

Failed Assay lanes print a compact failure digest and preserve their verdict
and progress files under `.run-gate/failed/<lane>/<run_id>/` before a later
run can overwrite them. The archive keeps the latest ten per lane. Footprint
calibration can include completed profiled FAIL runs with `--include-failed`,
and `footprint --write --lane <name>` merges selected lanes into an existing
manifest. See [failure evidence and footprint updates](CONSUMERS.md#failure-evidence-and-selective-footprint-updates).

A live `kind = "assay"` lane also gets an automatic **campaign closeout**:
after `assay run`, Run-Gate runs Assay's `analyze campaign` over the lane's own
verdict, progress, state directory, judged commit and actual exit, and retains
the JSON and text under `<evidence dir>/lanes/<lane>/<run id>.campaign.*`.
The closeout is information only. It never changes the lane's verdict, exit or
reason; its own condition is a separate `status` (`complete`, `incomplete`,
`evidence_error`, `unavailable`, `invalid`, `retention_error` or
`not_applicable`) printed beside the unchanged lane result. `not_applicable`
needs a verdict whose claims are all `source = "computed"` and
`verified_by_assay = true`, with valid unique rigors and statuses and a valid
reason code, none of them R2; malformed or unverified claims are analyzed
instead. A
`kind = "command"` lane is never analyzed, even if it wraps Assay, and no key
opts it in (Assay decision A-497). See the
[adoption guide](CONSUMERS.md#automatic-assay-campaign-closeout-b108-phase-2)
and the [design rationale](docs/DESIGN-GUIDE.md#the-closeout-is-evidence-never-a-verdict-b108-phase-2).

### Version probe

`run-gate --version` prints exactly one `run-gate X.Y.Z` line from installed
wheel metadata, exits 0 without loading project configuration, and writes
nothing to stderr. Help, usage, argument errors, and configuration diagnostics
identify the same installed version. Missing or malformed package metadata is
a refusal; Run-Gate does not invent a version from source files. Lane runs end
with a one-line verdict summary; `--json` sends ordinary run output to stderr
and prints one result object on stdout.

This project's own `run-gate.toml` declares five lanes (dogfooding — see
"Built deltas" above):

1. **`selftest`** — the release gate's R1 component (`cmru.toml
   [steps.run-tests]` runs it; a release cannot be tagged unless it passes).
   It owns a
   capped `tester-unified` container and runs from the selected worktree's
   project directory. When CMRU releases this package, the run-tests step first
   builds the prepared-version wheel and tester image from those exact bytes,
   then writes a commit-bound receipt. The release step runs both `selftest`
   and the R3 canary through the receipt-specific image; each lane checks that
   image identity before testing. Wheel/image preparation requires CMRU's protected
   `CMRU_RELEASE_GATE_COMMIT` to match the selected checkout; a manual command
   cannot stamp a stable release version onto an unrelated tree. In `tester-unified`, it runs
   `/opt/tester-venv/bin/python -m pytest tests -q -rs --cov=. --cov-branch` (`-rs`:
   every skip is named in the gate log; a missing optional test dependency FAILS
   rather than skips — `tests/_testdeps.py`, opt out with
   `RUN_GATE_ALLOW_MISSING_TEST_DEPS=1` on a checkout that really lacks it; the
   one structural skip, the real-container smoke test, needs a Docker socket
   the lane container does not have and fails instead where
   `RUN_GATE_REQUIRE_CONTAINER_SMOKE=1` is set), followed by
   the vendored `tools/coverage_gate.py`, scoped to `--source run_gate.py`
   alone — a diff-coverage floor at 100% on every executable line changed
   since the newest reachable stable `run-gate-vX.Y.Z` release tag. The lane
   does not pass `--allow-first-release`: stable tags exist, so a checkout
   that cannot see one (a `--no-tags` clone) is an ERROR, never a `SKIPPED`
   exit 0 that would read as green (RG-116). The
   release transaction's preparation accepts a first release only when origin
   shows no stable tag, and refuses a checkout missing origin's release tags
   ([why](docs/DESIGN-GUIDE.md#the-release-gate-tests-the-published-wheel)); the
   separately run `assay-r1` campaign remains the whole-source line-and-branch
   qualification before merge. A stable tag that exists but is unreachable is
   still an error. This immutable baseline stays meaningful after merge; using `main` there would
   resolve the merge base to the candidate itself and hide the release's
   source changes. The comparison detects renames before filtering to
   `run_gate.py`, so replacing the retired compatibility symlink does not
   make the whole module appear new; see the [coverage design](docs/DESIGN-GUIDE.md#release-coverage-uses-a-fixed-tag-baseline-and-follows-content-across-renames)
   and [consumer adoption note](CONSUMERS.md#release-coverage-baseline).
   The release contract deliberately does not claim a
   whole-project 100% floor; the separate `assay-r1` lane is the broader
   line-and-branch judge. After the gate and tag, CMRU rebuilds the wheel and
   refuses publication unless its version and SHA-256 still match the receipted
   wheel and tester image; see [the exact-wheel release design](docs/DESIGN-GUIDE.md#the-release-gate-tests-the-published-wheel).
2. **`assay-r1`** (RG-55 wave, package P2, C2) — the stricter, SECOND
   judge in its own `tester-unified` container: the selected worktree's
   assay source running the same test command, `assay.toml [lanes.r1]`
   judging `source_roots = ["."]`
   — the whole project, not just `run_gate.py`. `tools/coverage_gate.py`
   itself is IN SCOPE here (a controller ruling, RW-8: "100% on every
   changed line" means every changed line in this project, and the
   coverage command already measures it with `--cov=.`); `tests/` stays
   excluded, as it is on every assay lane. The comparison base is
   delegated to the invoking gate request (`judge.base_source =
   "request"`), never hardcoded.
3. **`assay-r2`** — mutation testing (R2) over the same scope in a private
   `tester-unified` container, capped at 3 CPUs and configured for one worker
   by its Assay lane ceiling. Assay 11.0 can schedule multiple candidate
   windows with conservative attribution for overlapping resource events;
   Run-Gate lanes opt in separately with `jobs = N` or `jobs = "auto"`.
   Its `resource_observer = "cgprofile"` opt-in mounts only the
   daemon's read-only resource-observer directory after checking the daemon's
   contract-2 version advertisement; the control socket is not
   exposed, and the lane never uses `--cgroupns=host`. This lets Assay read
   the complete host cgroup ancestry required by B145 while keeping the
   mutation campaign inside its own container. The 4h budget is a lane-level
   outer bound, not a per-candidate performance verdict. Run separately,
   pre-merge — never a member of `gate-full` (below), so a routine "does
   this gate clean" check never has to pay for a lane that can take hours.
4. **`assay-r3`** — the canary: `tools/canary-run.sh` breaks one
   provably-covered invariant (today: `duration_stats`'s median, flipped
   to a mean) in a disposable copy and asserts the exact test that
   encodes it goes red in its own `tester-unified` container. Proves the
   suite is a real oracle, not a green
   checkmark that would pass on broken code too.
5. **`gate-full`** — the conjunction: `selftest` + `assay-r1` + `assay-r3`
   (r2 excluded for the reason above). Its `{base}` token forwards an
   explicit `--base REF` to `assay-r1`; use that form for a linked worktree
   without an upstream. It is not the release gate: `cmru.toml` directly runs
   the receipt-image `selftest` and R3 canary. R1's changed-line floor is
   `selftest`'s diff coverage; R2 mutation runs asynchronously on the latest
   release (KI-141).

## Intent — what problem this solves

Every project in this estate has a gate: the command whose green verdict means
"this change may ship". Today the *runnable mechanics* of that gate — the
`docker run` line, the cgroup slice, the mount pairs, the artifact-pin
verification, the clean-tree requirement — live in the **consumer's** config
(nyxloom's `nyxloom.toml [gates]` argv strings, cmru's `cmru.toml` step lists),
duplicated per consumer and per project, executed by machinery the project
itself never tests.

The measured cost of that arrangement, from a single review day (2026-08-20,
ciu checkpoint P07):

1. The committed gate argv had **never executed end-to-end** — it was validated
   with a substitute interpreter — and carried **three defects**, each invisible
   to a green 100%-coverage suite:
   - a missing `-e CGROUP_PARENT_DEV_GATES` (the image doesn't bake the
     var; env-passthrough cannot pass what does not exist),
   - an unconditional `systemctl` LoadState check that can never pass in a
     containerized context (the devcontainer ships a *shim* systemctl that
     exits 0 with advisory stdout),
   - `sha256sum -c` resolving the pin's bare filename against the wrong CWD.
2. The previous checkpoint (P06) had the same failure class: a `docker exec`
   argv pinned against a *fake* docker that real docker rejects (`--` executed
   as the in-container command, exit 127).
3. Manual gate runs require a four-trap recipe (cgroup env passthrough,
   dual-path mounts for worktree gitfiles, `safe.directory`, detached run form)
   that lives in AGENTS.md prose and is re-derived by every human who needs it.

**Root cause, stated once:** invocation mechanics that live in config strings
are code that nothing tests and only one consumer exercises. An argv proves
construction, not acceptance.

**The tool:** one tested Run-Gate wheel provides the installed `run-gate`
command and owns all lane mechanics. Every consumer (nyxloomd, CMRU,
Buildkite, a CLI agent, a human) invokes the command from the project's
directory:

```
run-gate <lane>          # run one gate lane
run-gate <lane> --base REF   # comparison base for a lane that delegates it
                         # (default inside a `ciu worktree`: its recorded fork commit, found
                         #  through the branch ciu records as `base_branch_ref` in record schema v6
                         #  or the symbolic `base_ref` in v1-v5; an unusable record is ignored with
                         #  a reason and `@{upstream}` applies — see CONSUMERS "recorded fork point")
run-gate doctor          # preflight: docker, slices, git, images, assay toolchains (sequence lanes: each member's environment)
run-gate doctor --worktree B   # … for tree B's state, not this checkout's
run-gate --check-env --worktree B   # … same redirect for the drift/toolchain report
run-gate history [LANE]  # what each lane last did + what it typically costs
run-gate history --json  #   … the same, machine-readable (this verb only)
run-gate history --worktree B   # … for tree B's store, not this checkout's
run-gate --list          # machine-readable lane inventory (for CI fan-out)
run-gate --list --json   # … with kind, members and each lane's derived rigor (R-55); asks the judge
run-gate lanes --check [--project DIR | --all] [--strict] [--json]  # offline lane-rule check (RG-296)
run-gate --help          # usage(), incl. the installed SemVer
```

A defect fixed in the tool is fixed for every consumer at once, and the
four-trap recipe becomes executable code with its own test suite instead of
doctrine prose.

## Design

### One parser, argv for everyone (the tar-pit line)

The estate explicitly REJECTED a neutral `gates.toml` meta-schema that all
consumers parse (D-110): N parsers of a shared format is a meta-CI system —
schema drift, per-consumer bugs, governance forever. What we build instead:

- **`run-gate`** — the ONLY parser. A shared tool distributed as a wheel.
- **`run-gate.toml`** — per project, in its project directory. Declarative
  lane definitions read by the installed CLI alone. No other program parses it.
- **Consumers speak argv.** nyxloom's `[gates]` entry shrinks to
  `argv = ["run-gate", "<lane>"]`. Buildkite steps, cmru release gates,
  and humans use the identical invocation.

Same TOML bytes as the rejected design — completely different maintenance
surface, because exactly one program owns the schema (the
`pyproject.toml`/`assay.toml` pattern).

### Orchestration vs judgment — the assay split

`run-gate.toml` owns **orchestration**: which environment (container image,
cgroup slice, mounts), optional external pins, clean-tree policy, budgets, and
the command to run. It does NOT own quality **judgment**.

For projects that adopt **assay**, judgment (coverage floors, R-levels,
changed-line policy, isolation snapshots) stays in `assay.toml`, and the
`run-gate.toml` lane is a thin wrapper referencing the assay lane by name:

<!-- run-gate-config -->
```toml
schema_version = 1
[lanes.ciu]
kind = "assay"            # install selected ../assay + run the judge
assay_lane = "ciu"        # judgment policy lives in assay.toml — one registry each
environment = "tester-unified"

[environments.tester-unified]
mode = "ephemeral"
image = "tester-unified:local"
```

No duplicate lane registry: `run-gate.toml` = where/how it runs,
`assay.toml` = what counts as passing. Projects that cannot adopt assay
declare `kind = "command"` lanes and get everything except assay's judgment.

The split is kept honest by DERIVING assay facts instead of restating them.
run-gate asks the judge (`assay lanes --json`, assay ≥ 3.2.0) two questions
before it runs a lane: **what toolchain does this lane need from its
environment** (RG-25 — reported by `doctor`/`--check-env` instead of
surfacing as a mid-run `MISSING_EXTERNAL_TOOL`) and **does this lane take its
comparison base from the gate** (RG-26 — `judge.base_source = "request"`,
supplied with `run-gate <lane> --base REF`). Neither becomes a
`run-gate.toml` key: a second spelling of a fact `assay.toml` already owns is
the drift this design exists to remove.

Asking has a price, stated rather than hidden: those questions are answered
INSIDE the lane's environment. `doctor` performs one inventory probe per
environment+judge, one batched `command -v` probe per environment, and at most
one Assay state-root check per assay environment. It reports a creatable but
absent default `.run-gate` root as `[SKIP]` in `ephemeral` and `host`
environments; a known invalid parent fails. Doctor does not create the root
or launch a lane-user probe. The first live lane in those environments
creates it and checks access. A configured `state_root` or an `exec`
environment is checked through its declared runner, never by host-statting a
container path. `--check-env` runs only the inventory and tool probes. A live
assay invocation adds one state-root check for its lane; `--dry-run`
discloses that check without running it. These checks judge nothing and write
nothing into your tree, and they never start your judged lane; a project with
no `kind = "assay"` lane starts none of them.

For ephemeral environments, these probes receive the configured container
user and RUN_GATE_EXTRA_MOUNTS just like the judged lane, so the preflight
sees the same mounted tools and access permissions.

### Environment mechanics the tool must own (the hard-won list)

These are the exact behaviors whose absence caused measured failures; they are
the tool's reason to exist and MUST be implemented + tested:

- **Cgroup placement:** resolve the slice ONLY from
  `$CGROUP_PARENT_DEV_GATES` (no literal, no fallback — absent is a hard
  error, AGENTS §4.2a), pass it BOTH as `--cgroup-parent` AND `-e` into the
  container (suites read it ambiently). Require `LoadState=loaded` plus a
  non-empty `FragmentPath` where systemd is reachable; containerized contexts
  rely on the outer gate launcher's host-side placement check.
- **Path namespaces:** derive the physical repo root from
  `/proc/self/mountinfo` (the bind mount whose mount point contains the repo;
  cmru `tester-gate` precedent — never from `ciu.env`, whose generated values
  have been observed stale); dual-mount physical AND devcontainer
  paths so worktree gitfiles resolve — when no alias is derivable (bare
  host, `phys == repo`) the lane refuses instead of silently collapsing to
  one mount; declare the second view via
  `$RUN_GATE_MOUNT_ALIAS='<host>=<namespace>'`. Run-Gate supplies
  `safe.directory=*` through per-process Git environment variables; no global
  config write is needed.
- **Mounts (RG-86):** an ephemeral container sees ONLY the judged worktree
  (all its own files, git-ignored ones included) plus the git common dir
  (read-write, ciu v8 SPEC S16.4.9), `<repo>/.run-gate` for assay state, and
  explicit `RUN_GATE_EXTRA_MOUNTS`; never the main checkout or other
  worktrees. `<common>/config` (and every `config`/`config.worktree` at any
  depth under `modules/`) is overlaid with a per-run credential-free copy.
  `<common>/worktrees/` is mounted read-only with its real contents and the
  judged worktree's own admin dir read-write on top, so an in-container `git
  worktree prune` fails (EROFS), `gc` keeps every sibling's objects and
  `branch -D` of a sibling's branch is refused; `git worktree add` cannot
  create a new admin dir inside the container. The common `hooks/` directory
  is overlaid with an empty read-only directory and common `info/` is mounted
  read-only, so a tester cannot plant a host hook or edit host exclude metadata.
  See the [shared Git mount design](docs/DESIGN-GUIDE.md#shared-git-metadata-keeps-host-hooks-inert).
  A plain (main) checkout is refused unless `--allow-main-checkout` /
  `RUN_GATE_ALLOW_MAIN_CHECKOUT=1` (WARNs). `mode = "exec"` lanes are
  unaffected. Isolation comes from mounting less; run-gate knows no
  project's secret file names.
- **Assay source or artifact:** internal lanes omit `assay_command` and
  `pins`; run-gate installs `assay/` from the selected worktree in the lane
  environment and the resulting verdict records the runtime version and
  source commit. Run-gate matches full SHA-1 or SHA-256 commit IDs; Assay's
  P22 snapshot source, used by high-rigor snapshot lanes, still requires
  SHA-1 object storage. External
  consumers may supply `assay_command` plus sha256/
  version pins; those are verified from the pin file's directory and the
  declared version is checked in-lane.
- **Env forwarding is declared, never implicit (RG-23):** a container/exec
  lane forwards `$CGROUP_PARENT_DEV_GATES` (the tool's own
  infrastructure) plus exactly the environment's `forward_env` list. The
  early hardcoded `MOCK_MODE`/`RUN_LIVE_TESTS` pair is GONE — consumers
  relying on it must migrate (CONSUMERS.md "BREAKING CHANGE"), because its
  absence produces a false GREEN, not an error. `--check-env` sweeps the
  project's Python for env reads no lane forwards or requires, including
  reads wrapped in the project's own helper functions. It names unreadable
  files and marks the scan incomplete; see the
  [design rationale](docs/DESIGN-GUIDE.md#env-drift-does-not-certify-unreadable-source).
- **Clean tree:** refuse a dirty judged tree by default (assay lanes get this
  from assay; command lanes get it from the tool) — a gate over uncommitted
  state is not evidence.
- **One uid owns the checkout, the CoW root and the lane user (RG-150):** an
  ephemeral lane is refused before it starts (NOT_RUN 3, reason
  `environment-mismatch`, one line naming every disagreeing owner and the uid
  the lane would run as) when the lane user's uid differs from the checkout
  owner or from the `MDT_COW_ROOT` owner the lane would use. The lane uid is
  read — a declared `[environments.<n>] user`'s numeric head, else the image's
  `Config.User` — and the check stays silent when no numeric non-root uid can
  be established (root, a named user, an image that needs a pull), rather than
  refusing a healthy estate on a guess. A uid of 0 is never compared: a
  CI-as-root or rootless-userns lane runs as uid 0, which maps onto the HOST
  owner, so it is not a mismatch. See the
  [design rationale](docs/DESIGN-GUIDE.md#one-uid-and-a-refusal-only-from-a-fact-rg-150)
  and CONSUMERS.md "Runner uid".
- **Effective tree:** `--worktree` doesn't just redirect checks — the lane
  EXECUTES in the selected tree (assay cd, pin verification, artifacts,
  host-lane cwd relocate; SPEC R-21), and lane plus inherited configuration
  are loaded from that same tree (RG-47/RG-65). The header prints
  `run-gate: config: <path>`; run history stores the selected config path and
  SHA-256, plus the nearest central config path and SHA when one was used.
  Exec-mode runner selection follows the same tree boundary (see the
  [design rationale](docs/DESIGN-GUIDE.md#the-runner-belongs-to-the-judged-worktree)).
  Judging checkout A while pointed at worktree B is the silent false-PASS
  class this kills. The missing-runner remedy uses
  `ciu up --dir <test-runner stack> --deploy --healthcheck`, which requires
  CIU 7.15.2 or newer (CIU-124). The READ-ONLY verbs follow the same config
  selection;
  `doctor`/`--check-env --worktree B` report B's git identity, host-lane
  view, and toolchain fitness, never the invoking checkout's under B's name
  (SPEC `R-37`, RG-30).
- **Run form:** detached container with Docker's init reaper + wait + logs
  (survives terminal loss and reaps orphaned descendants); the gate's exit
  status is the judged job's own — no wrapper/pipe masking.
- **Recovery records are ownership boundaries:** if a container lane finds
  an inflight record written by the exec runner, the live invocation refuses
  with exit 2 and starts nothing. It never treats “foreign” as “absent,” even
  with `--fresh`, because starting a replacement would overwrite the only
  recovery pointer to the still-owned runner (SPEC `R-39f`).
  `--fresh` is available only for ephemeral-container lanes; host and exec
  lanes require the named runner's lifecycle owner to confirm the run has
  stopped before its stale recovery record can be removed.
  Before imported Assay inventory or sequence admission, Run-Gate checks the
  requested lane's recovery record and every sequence node and member. A
  record left under a lane now configured as a sequence, or owned by a foreign
  runner, refuses before members start.
  A container-runner record left after the lane changes to host or exec mode
  also refuses before inventory or execution; the prior container's
  lifecycle owner must confirm it has stopped before the recovery record is
  removed.
  Run-gate uses ERROR 2 for configuration and infrastructure failures,
  and NOT_RUN 3 when a precondition prevents the judge from starting.
- **Gate-safe paths:** `{worktree}` is substituted textually into consumer
  shell strings, so a judged tree at a path with whitespace or shell
  metacharacters is refused up front (every lane kind) instead of
  word-splitting or executing downstream.
- **Verdict discipline:** print WHERE the verdict artifact lives; never bury
  it in a stream a consumer might truncate.
- **Lane cost is measured, not remembered (RG-27):** every run leaves a
  record in a per-(judged worktree × project) `.run-gate/history.json` — a
  `latest` slot holding the most recent invocation whatever happened to it,
  and a bounded per-commit/per-I/O-mode trend series that only trustworthy
  measurements join (completed, clean tree, no rebase in flight, real commit).
  `[history].keep` bounds the total measurement count across modes. Read it
  with `run-gate history [LANE] [--worktree PATH] [--json]` — the read
  scope follows `--worktree` exactly as the write scope does, and the answer
  names the tree it describes. run-gate MEASURES; the
  rigor/defer policy built on the numbers belongs to whoever reads them
  (CONSUMERS.md "What each lane costs"; SPEC `R-36`).
- **Lane cost is PROFILED too, when a cgprofile daemon is reachable
  (RG-55):** peak memory, +baseline, hot-set p90 (DAMON), CPU cores, and
  memory-full stall join `history`'s own duration series (schema 2, SPEC
  `R-36j`) — precisely from the daemon (over its control socket), or a coarser in-lane profile when it is
  absent: cgroup sampling for container/exec lanes and child-specific
  `wait4()` accounting for bare-host lanes. Bare-host daemon targeting uses
  a Docker object only after its mount namespace proves it is this process's
  container; a hostname match alone is never identity. Never nothing, unless
  profiling is disabled outright
  (`RUN_GATE_PROFILE=off`, `[profile] enabled = false`, or a lane's own
  `profile = false`). `run-gate footprint [LANE] [--json] [--write]`
  distills that history into a COMMITTED `run-gate.footprint.json` —
  budgets other projects and `doctor` can compare against, not just this
  invocation's own number (SPEC `R-44`).

- **A memory stall is a contamination flag, not a capacity number (RG-144):**
  a lane cgroup's memory-full stall counts the lane's own `memory.high`/`max`
  AND reclaim driven from above (parallel load, host pressure). run-gate
  owns one rule. `self_limited` means the lane leaf's own high/max/oom events
  are above zero: a capacity signal, printed as `memory limit reached N
  times`. `contaminated` means any of: an ancestor up to `dev.slice` recorded
  a `memory.events.local` high or max delta (needs cgprofile CP-40; when the
  observer does not report it, the criterion is skipped and recorded as
  `ancestor_events: unknown`, neither flagging nor clearing the run); an MDT
  PSI-guard action in `/run/mdt/psi-guard/events.jsonl` overlaps the window;
  or the lane's memory-full stall is at least `max(2 s, 0.5% of wall)` and the
  run is not `self_limited`. Host-wide `/proc/pressure` is context only. A
  contaminated run is stored with `contamination: {flagged, reasons}`,
  printed as `measurement contaminated (...); excluded from sizing`, and is
  excluded from the history medians, `candidate_ram_from_history`, and
  `jobs = "auto"`; with too few clean samples the basis is the declared or
  default value, never contaminated data. After an R2 run, the closeout lists
  contaminated `budget_exceeded` candidates with exact `run-gate <lane> --jobs 1
  --rejudge <id>` lines; `run-gate <lane> --rejudge-contaminated` runs them
  serially.
- **Per-lane resource profiles (RG-145):** each run appends one
  `lane-profile/1` record to `.run-gate/profiles/<lane>.jsonl` (append-only,
  bounded to the last 200 runs or 20,000 subject profiles, rotated
  oldest-first, written atomically). R2 candidates are ingested from assay
  progress: the assay 12 `profile` object (`resource-profile/1`), or, during
  the compatibility window, the assay <= 11 numeric keys. A candidate with
  neither is `NO_MEASUREMENT` (counted in `status_counts`, never in the
  distributions); there is no fallback reader. The record carries
  `per_candidate` p50/p95/max/n distributions of `rss_peak_bytes`,
  `cpu_seconds`, `io_read_bytes`, `io_write_bytes` and `wall_seconds`, the
  lane cgroup numbers, status counts, contamination, and the raw subject
  profiles. `history.json` stays schema 2; its entries gain an optional
  `profile_summary` (distributions without subjects, plus contamination), and
  older run-gate versions read the store unchanged. Cross-run percentiles are
  recomputed from the sidecar's raw subjects, never from stored p95s.
  `run-gate history <lane>` prints those pooled distributions plus the status
  and contamination counts.

  The v1.1 client opens one daemon watch per session. A daemon `killed`
  liveness verdict follows the existing stall exit path; `reported` is one
  warning and never changes the test verdict. The stopped session summary
  preserves a verified kill if the lane exits before its stream event is
  read. Shared-scope lanes without placement request reporting rather than
  authorizing a shared-cgroup kill. If the daemon or its watch is
  unavailable, the in-process progress fallback uses the assay stream's
  calibrated cadence and pauses its idle clock while host memory PSI is above
  the threshold. Host contention is therefore disclosed scheduling state,
  never a test result. Before a daemon-backed lane starts, gates-slice
  admission waits for headroom and then proceeds at the configured bound; it
  does not refuse a lane merely because the host was busy.

  When an exec or bare-host lane requests daemon placement, Run-Gate holds a
  token-bearing wrapper outside the lane body until the daemon confirms the
  leaf and reads back the requested limits. An explicit refusal or incomplete
  read-back aborts the wrapper and returns an infrastructure refusal before
  the body runs; no mutation candidate or candidate verdict is produced. If
  the profiler is unavailable before it returns a placement result, the
  documented R-36h non-verdict fallback still applies. See the
  [placement launch rationale](docs/DESIGN-GUIDE.md#explicit-placement-is-a-pre-body-launch-gate).

### Distribution — installed wheel

Run-Gate is distributed and invoked as the `run-gate` console command from
its installed wheel. Install the released wheel into each environment that
drives lanes. Run `run-gate --version` to read its SemVer compatibility
identity. There is no consumer script to copy, symlink, or synchronize.
The [design guide](docs/DESIGN-GUIDE.md#semver-names-the-installed-tool)
explains why release SemVer replaces the old copied-script revision marker.

#### Breaking migration in 24.0.0

Replace any copied `run-gate.py` file or symlink with the released Run-Gate
wheel. Invoke `run-gate <lane>` from the project directory that owns
`run-gate.toml`, and use `run-gate --version` to check the installed SemVer
floor. Integer `__revision__` values and saved `revision` fields remain only
as provenance; they are not compatibility versions.

Project lane declarations remain in `run-gate.toml`; the installed command
loads that file from the current project directory. Internal revision values
may appear in persisted history records to identify their writer, but they do
not identify the installed package or act as an upgrade floor.

Install the published artifact with pip:

```console
python -m pip install run_gate-<version>-py3-none-any.whl
run-gate --version
```

### Future: async long lanes

Mutation campaigns and fuzzing become additional `run-gate.toml` lanes with
large budgets, executed asynchronously by Buildkite agents on remote hosts —
which call the SAME `run-gate <lane>`. nyxloomd, the operator, and a
controller session are equal triggers. (Backlogged: assay B009 forward note;
carved after the dstdns config-cutover.)

## Decision trail

- dstdns `nyxloom-trove/decisions.md` **D-110** (gate layering, assay
  distribution, assay.toml role, async lanes) and **D-111** (+amendment:
  original run-gate.py/run-gate.toml naming, this home, one-parser rationale,
  distribution model; the script distribution was retired by RG-94).
- ciu backlog **CIU-40** (build + first adoption), assay backlog **B009**
  (assay.toml role docs + image-baked distribution), assay **B008** (the
  merge-tip R1 base-resolution finding from the same review day).
- vbpub `AGENTS.md` "Manual tester-unified gate runs — the four traps" — the
  prose this tool turns into tested code (the section gains a pointer here
  when the tool ships, and per-project AGENTS.md name `run-gate` as the
  canonical starting point IN the adoption carve, never before).

The installed parser's help, usage, and argument errors begin with `RUN-GATE <version> — per-project gate entrypoint`. The version comes from wheel metadata; missing metadata is an error.
