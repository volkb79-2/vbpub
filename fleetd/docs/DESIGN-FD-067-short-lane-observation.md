# FD-067 — closing the short-lane event-observation race

**Status:** design note only; no code. Backlog entry: fleetd
`KNOWN_ISSUES_TODO_BACKLOG.md:1292`. Citations are file:line in this worktree.

## 1. The race as it is

### 1.1 The sequence

1. The worker derives its event path (`executor_worker.py:2223`), has the
   parent created (`:2226`) and starts Run-Gate with
   `--event-file <path> --job-id <job>` (`:2238`).
2. Run-Gate opens the sink append-only, `0600`, `O_NOFOLLOW`, single link
   (`run_gate.py:723-757`) after `validate_job_event_destination`
   (`:559`, path rules `:601-628`). `JobEventWriter.emit` writes one full
   compact line and `os.fsync`s it (`:651-667`); a write failure prints one
   WARNING and never changes a verdict (`:640-650`).
3. After a successful `docker run -d` Run-Gate publishes `lane-started` with
   Docker's full id and image id: `:19536` (id), `:19541` (id unrecognised),
   `:19546` (no id). Other emitters: adopted lane `:19004`/`:19007`; failed
   `docker run` `:19491`/`:19497`/`:19502`; exec lane `:19842`/`:19872`/
   `:19876`; sequence lane `:22833`; host lane `:23202`.
4. The worker polls that file: `_follow_lane_events`
   (`executor_worker.py:2495`), called on every loop iteration (`:2348`), once
   after the lane process exits (`:2392`), and at `:2015`. `_read_events`
   (`:2822`) enforces the closed line shape (`:2853-2872`) and the file's
   owner/link/mode (`:2881-2896`).
5. For each new `lane-started` (`:2508`) the worker inspects immediately with
   `require_stopped=False` (`:2515` → `_inspect_container_binding` `:3165`).
   A Docker failure that is not an `AdmissionError`, or a non-object answer,
   is `QUEUED_WITHDRAWN`, i.e. retried (`:3184-3190`, `:2529-2530`).
   **`answer is None` — Docker's ordinary "no such object" — returns `None`**
   (`:3189-3190`). With a non-null event id, `binding is None` raises
   `lane-started container <id> was gone at observation` (`:2516-2521`).
6. The worker records the loss: `{"index", "event", "error"}` (`:2531`), sets
   `lane_error` (`:2532`), and durably saves `lane_event_observations`
   (`:2542-2545`). Final binding maps it to `status: "inspection-error"`
   (`:3479-3487`); `_bind_verdict` turns any `lane_error` into `verdict = ERROR`
   with the identity/transport exit code (`:3418-3422`) and
   `binding.status = "refused"` with reasons (`:3444-3446`). **PASS is
   unreachable even when the event, the anchored summary and the process
   status all agree.**
7. Run-Gate removes the container in `await_container`'s single `finally`:
   `docker rm -f <name>` (`run_gate.py:18573`), then
   `clear_inflight_record` (`:18594`) — on every arrival (clean, failed,
   stalled; comment at `~:18540-18560`) and **before** `finish()` writes
   `lane-verdict` (`:531`).

The losing window is exactly "between the `fsync` that publishes
`lane-started` and the worker's next poll". A lane shorter than one poll
interval closes it every time (`waiter` is `time.sleep` by default,
`executor_worker.py:908`; the loop waits `waiter(1)` at `:2348`, `:2366`).

### 1.2 Run-Gate paths that remove a container, and when

| lane shape | removal | relative to `lane-started` |
|---|---|---|
| ephemeral, fresh | `rm -f` in `await_container` finally `:18573`; record cleared `:18594` | after the event, at lane end |
| ephemeral, adopted | same site `:18573`; and `:18698`/`:18699` when a follower is promoted after its owner died (`promote_follower` `:18630`) | after the event, at collect/end |
| ephemeral, failed run | `:19512` | **immediately after** the event (documented ERROR case, SPEC.md `:431-434`) |
| ephemeral, `--fresh` | `:18971`, `:18972` | before the *new* run's event; removes a previous invocation's container |
| exec (`mode = "exec"`) | none: no `"rm"` in `run_exec_lane` (`:19800-20410`, grep finds nothing); only `clear_inflight_record` (`:20120`, `:20136`, `:20390`) | n/a — the runner is not Run-Gate's to remove |
| host / `bare-host` | no container: event carries null ids (`:23202`); `resolve_environment` returns `{}` for `mode = "host"` (`:3494-3495`) | n/a |
| sequence (composite) | the sequence itself has none (`:22833`); each **member's own** `await_container` removes its container at `:18573` (members are re-dispatched under `suppress_job_events(forward_starts=True)`, `:22127`) | after the forwarded member event |
| nested dispatch / xdist recheck / workers | the shape they run: `:14252`, `:23362`, `:23600` suppress or forward the sink | after the forwarded event |
| shard | reports lane `<lane>.shard<K>of<N>` (SPEC.md `:385-388`); ordinary container path, so `:18573` | after the event |

So the race belongs exactly to the shapes where Run-Gate *starts and then
removes* a container: ephemeral (fresh, adopted, shard) and the members of
composite/nested dispatches. Exec, host and the sequence top lane have no such
removal; an exec lane still ERRORs if its runner disappears, but that is not a
Run-Gate race.

### 1.3 What the worker holds in the losing case

`lane_error` plus a durable `inspection-error` observation (`:2531-2545`,
`:3479-3487`), a final `ERROR` with the identity/transport exit code
(`:3418-3422`), and — because it still reaches the teardown/collect/publish
path (`:3787-3806`) — the checkout and charge are released with an ERROR
result. Nothing is silently passed, and the container is gone, so the worker
cannot even show the identity it refused.

## 2. Options

**(a) Run-Gate keeps the container until the host acknowledges the
observation.** *Trust:* the ack comes from the runner uid — the uid that
already owns the event file (`executor_worker.py:2891-2896` requires
`st_uid == runner_identity.uid`) and therefore the one FD-069 says can rewrite
it, so a host-mode lane could forge it. *Crash:* if the consumer dies Run-Gate
waits forever, so either a wall-clock bound is added (**forbidden by the
brief**) or a wedged host slot becomes normal. *Consumer never answers:* the
gate hangs holding the host's one-gate slot — worse than the race. *Composite:*
each removing member is a child that must not inherit the flags
(SPEC.md `:396-401`), so the ack must be forwarded — new plumbing on exactly
the removal path. *Compatibility:* identical without the flags. *Size:* large.
**Rejected:** it trades a race for a hang, needs a forbidden time limit or an
unbounded wait, and widens the same-uid surface FD-069 already flags.

**(b) The host removes the container after observing it.** Run-Gate stops
removing a lane container it reported, clears only its inflight record, and the
event says which containers are retained; the consumer removes by the exact id
it verified. *Trust:* no new authority — the worker already removes by full id
after re-verifying `run-gate.job` (`executor_worker.py:3007-3067`, label check
`:3038`, exact-id removal `:3051`) and through `_teardown_containers`
(`:3211-3247`). *Crash of the consumer:* a retained stopped container survives;
the restart path removes it by label (`recovery.py:242-345`) and the
append-only event file still lets a restarted worker observe it — the crash
win (a) lacks. *Crash of Run-Gate:* the container outlives its client and the
record names a dead owner (`:18930-18980`), so this job never adopts it
(different `run-gate.job`); the lane's next invocation reconciles it
(`resolve_inflight` `:18786`). *Consumer never answers:* one stopped
container per job waits for the label sweep, blocks nobody, and is discoverable
by the documented label query (CONSUMERS.md `:3120-3128`). *Composite/nested:*
one extra flag must survive into `member_argv` (`:22100-22130`)
(`strip_job_event_options` `:704-721` removes only the two event flags) —
mechanical, not implicit. *Compatibility:* identical without the flags.
*Size:* moderate — one decision at the removal sites and one consumer check.

**(c) Another host-observable source of the same facts.** *Docker's own
stream:* no — a removed container leaves no durable record, and a pre-armed
watcher has its own lifecycle, ordering and identity problem, larger than (b)
and still needing an inspect while the container exists. *Run-Gate reports a
pre-removal digest (labels, mounts, state) in a second event:* **rejected** —
it replaces the consumer's own inspect with the writer's claim, relaxing the
identity check the brief forbids and forgeable by a same-uid host lane while
FD-069 is open. *Poll faster than a lane can exit:* not a mechanism, only a
race-narrowing bet, and the brief forbids a timing argument.

## 3. Recommended design: retain what you reported, remove what you verified

### 3.1 Contract (two opt-in additions, both inert without them)

1. **`--retain-lane-container`** — lane-run-only, paired with
   `--event-file`/`--job-id`, no environment fallback, refused with
   `--dry-run`; parsed beside the existing pair (`run_gate.py:22206-22209`) and
   stripped by `strip_job_event_options` (`:704-721`) like them.
2. **`lane-started` gains one closed-vocabulary field `retain` (bool, never
   null)**, replacing today's "exact key set, or key set + reason" shape
   (`executor_worker.py:2853-2862`; SPEC.md `:381-386`). It is `true` only when
   the flag was passed, the event's `container_id` is a full 64-hex id, and the
   run is neither the failed `docker run` path (`:19512`) nor a `--fresh`
   discard (`:18971`). A null id always carries `retain: false`.

### 3.2 Run-Gate change

At the two end-of-lane removal sites — `await_container`'s `finally`
(`:18573`) and the promoted follower (`:18698`) — `docker rm -f` becomes
conditional on `not retain`. `clear_inflight_record` (`:18594`, `:18699`) still
runs unconditionally: the name is per-invocation unique
(`lane_container_identity` `:19188-19215`), so a retained container can never
collide with the next run's `--name`. Run-Gate prints one disclosure line
(name, full id, and the consumer's job id from `RUN_GATE_JOB`, already exported
by the worker at `executor_worker.py:1283` and labelled at `run_gate.py:19226`)
and writes `lane-verdict` exactly as today (`:531`). Resource accounting, the
stall watch, `save_container_logs` and the evidence paths are untouched. The
two error paths keep removing (`:19512`, `:18971`): they are not the race and
their containers belong to no PASS.

### 3.3 fleetd change

- `_run_lane_started` adds the flag after the existing pair (`:2238`).
- **Refusal of an older Run-Gate, mechanically and before any work:**
  `_select_run_gate` (`:1719-1750`) keeps rejecting below the floor, but the
  floor (`_RG_VERSION_FLOOR`, `:61`) is raised to the release that ships
  revision 78 **and** the flag, and the selected binary must also print the
  flag token in `--help`; a missing token is `PREREQUISITE_MISSING` naming the
  binary. The check moves **before** `_create_checkout` (today
  `_prerequisites` runs at `:3921`, after the checkout at `:3916-3918`) — that
  move is a real code change, listed as slice 3. A version string alone is a
  name-for-object check; the floor compares the release identity, `--help`
  compares the shipped surface, and both are required.
- Nothing relaxes: `_inspect_container_binding` (`:3165-3210`), the exact-id
  comparison (`:3113`), the checkout mount (`:3116-3129`) and the label
  conjunction (`:3148-3158`) are unchanged. A retained container is inspected
  while it exists, so `answer is None` stays an ERROR (`:2516-2521`).
- Release duty: after the verdict the worker removes every retained container
  the existing label-scoped sweep already proves (`:3007-3067`, `:3038`,
  `:3051`); `_teardown_containers` removes only `verified` bindings (`:3217`
  and skips exec at `:3215-3216`). No new removal authority is added.
- Exec and host lanes are untouched and keep their current rules
  (FD-069/FD-070 blockers).

### 3.4 Failure and recovery table

| event | Run-Gate | worker | charge |
|---|---|---|---|
| normal short lane | retains, writes verdict, discloses | observes while present, verdict as the event, then removes by label | released after removal |
| the worker reads the line only after the lane ended | container still present (retained) | inspects, records durably, proceeds | released after removal |
| worker dies before observing | container retained and stopped | recovery reads the append-only event, re-inspects, removes by label (`recovery.py:242-345`) | stays charged until the sweep proves removal |
| worker dies after PASS, before removal | container retained | next `serve` tick of the job removes by label | stays charged until then |
| Run-Gate killed mid-lane | container outlives its client, record names a dead pid (`:18930-18980`) | this job never adopts it (different `run-gate.job`) | this job stays charged; the lane's next invocation reconciles |
| consumer never answers | one stopped, labelled container per job | none | label query finds it (CONSUMERS.md `:3120-3128`) |
| failed `docker run` | removes as today (`:19512`) | ERROR (SPEC.md `:431-434`) | released with the ERROR result |
| exec / host lane | unchanged | unchanged | unchanged (FD-068/069/070) |

No wall-clock limit is added: retention is bounded by the consumer's teardown
and the charge by the existing label sweep, never by a timer.

### 3.5 Tests that would prove the race closed (fake boundaries, deterministic)

Fake Docker asserts call sequences; none depends on elapsed time.

- **R1 (Run-Gate, positive):** both flag sets, a lane that exits immediately →
  `lane-started(retain: true)` → `lane-verdict`, **no `rm -f` for that id**,
  record cleared, one disclosure line, exit code unchanged.
- **R2 (Run-Gate, negative):** without the flag the same fake records today's
  exact sequence including `rm -f` at `:18573`, and the event key set is
  exactly the pre-change one; plus `--retain-lane-container` without
  `--event-file` is refused at parse time.
- **R3 (Run-Gate, composite):** a sequence whose member starts and exits
  immediately — the member argv carries the flag, its forwarded event says
  `retain: true`, and the member removes nothing.
- **R4 (Run-Gate, error paths):** failed `docker run` and `--fresh` still
  remove and their events say `retain: false`.
- **R5 (fleetd, the closure proof):** a fake runner writes
  `lane-started(retain: true)` and a fake inspect answers the exact id **until
  the worker's own removal call**, then `None`: the observation is `verified`,
  the verdict follows the `lane-verdict` event, and the removal is the worker's
  (full id, `run-gate.job` label). Red-first control: the same fake with
  `retain: false` and the container already gone at the first read must still
  be ERROR — that pins the fix to retention, not to a relaxed check.
- **R6 (fleetd, version refusal):** a fake `run-gate` below the new floor, and
  one above it whose `--help` lacks the flag: both refuse
  `PREREQUISITE_MISSING` naming the binary, **before** any checkout helper call
  (assert the helper fake was never invoked).
- **R7 (fleetd recovery):** durable state with a complete event file and a
  stopped retained container: the proof returns the running set empty, removal
  is by exact id after the `run-gate.job` check, and the charge is released
  only after the sweep proves absence.
- **R8 (fleetd exec invariant):** an exec-mode job performs no removal request
  and its result is unchanged (`:3215-3216`, `:2458-2466`, `:3747-3753`).

### 3.6 Implementation slices (each one ~40 tool-turn run, in order)

1. **RG-s1:** the flag, parse/refuse rules, the conditional at `:18573`, the
   disclosure line, `retain: false` on the two error paths; SPEC R-04d and
   CONSUMERS event text in the same change; R1/R2/R4.
2. **RG-s2:** `retain` in every emitter (`:19004`, `:19491`, `:19536`,
   `:19842`, `:19872`, `:22833`, `:23202`) and the composite member forwarding
   (`:22100-22130`); R3; docs sync.
3. **FD-s3:** pass the flag (`:2238`); the floor/`--help` refusal and its move
   before `_create_checkout` (`:3916-3921`); read the new field without
   breaking an old line (`:2853-2862`); R6.
4. **FD-s4:** R5 (closure proof), R7 (recovery/teardown of retained
   containers), R8 (exec invariant); fleetd CHANGES/SPEC/CONSUMERS.
5. **Enablement (not this note's work):** `executor_enabled = true` plus
   `runner_user`, only after FD-068 is resolved, FD-067 closed, and the release
   carrying RG-s1..FD-s4 is deployed on every host
   (`fleetd/docs/SPEC.md:428-436`).

**Release needed:** the release that ships revision 78 (RG-329,
`run_gate.py:20`, `CHANGES.md:11-23`) **plus slices RG-s1/s2 in it**. Revision
78 is unreleased today (newest release 25.10.0, `CHANGES.md:29-31`). Proposal:
publish the combined change as the next minor after 25.10.0 and pin fleetd's
floor to that exact version; fleetd then refuses anything below it with
`PREREQUISITE_MISSING` (`:1750`). The version number is a controller decision
(Q2).

## 4. FD-068 and the exec-mode gate

The ruling, verbatim:

> "FD-068: ruled into the exec-mode gate with FD-070 ONLY if the design note
> shows exec submissions are refused mechanically while it is open and a
> no-verdict end stays retained in every mode; otherwise it stays a common
> blocker. Write that into the note."

### 4.1 (i) Does anything today refuse an exec-mode submission mechanically?

**No.** The only mechanical refusal is the host-wide switch, a global operator
flag, not a per-mode decision:

- `agent_policy.py:248-250` reads `executor_enabled` (boolean, default false);
  the closed key set (`:233-236`) contains `runner_user`, `executor_enabled`,
  `upload_collection_enabled`, the three checkout keys and `lane_log_max_bytes`
  — **no per-mode key**. `:270-271` requires `runner_user` only when enabled.
- The executor refuses when that switch is off: `executor.py:376` and
  `executor_worker.py:4426`, both `executor-disabled-by-agent-policy`.
- Nothing in the package refuses *mode* `exec`. Grepping `"exec"` in
  `executor_worker.py` finds mode handling only: `:840` (config accepts
  `host|exec|ephemeral`), `:1810-1820` (prerequisites), `:2458` (cancel),
  `:3073`/`:3084-3090` (mode resolution), `:3215` (teardown skip), `:3376`
  (event requirement), `:3712`/`:3747` (retention). `:1810-1817` refuses when
  the persistent runner is **not running** (`PREREQUISITE_MISSING`) — a runtime
  prerequisite, not a refusal of exec mode, and it passes once a runner exists.
- Documentation only, no code: `fleetd/docs/SPEC.md:433-434` and
  `CONSUMERS.md:193-194` say exec "requires the live persistent-runner probe in
  FD-070". Nothing compares a fact to that requirement.

Condition (i) is **unmet**.

### 4.2 (ii) Does an end without a verdict proof retain checkout, containers and charge in every mode?

**No — only `exec` retains; `ephemeral` and `host` release.**

- **exec — retained.** Cancellation is refused
  (`executor_worker.py:2458-2466`,
  `exec-cancel-cannot-prove-runner-process-stopped`), and an end without exactly
  one correct `lane-verdict` is refused (`:3747-3753`,
  `exec-end-without-run-gate-verdict-cannot-prove-runner-process-stopped`); both
  write `state = "stopping"`, `retry_required = True` and loop, so the
  checkout, the runnning runner and the charge are kept. An agent restart keeps
  it: `recovery.py:247` admits only `exec`/`ephemeral` and `:270-273` demands
  exactly one verdict as the last event. (FD-069's host rule is the other
  reason recovery refuses, `:248`, `:306`.)
- **ephemeral — released.** Without a verdict `_bind_verdict` records
  `expected exactly one lane-verdict event, got N` (`:3379-3381`), the verdict
  becomes `ERROR` (`:3418-3422`), and `_finalize_lane` runs
  `_teardown_containers` + `_ensure_job_containers_stopped(remove=True)`
  (`:3787-3788`), `_remove_checkout` (`:3790`) and `_publish_terminal`
  (`:3804`): checkout removed, containers removed, charge released. Correct for
  a *contradicting* verdict, but not the *retention* FD-068 asks for.
- **host — released** by the same path (`:3790`, `:3804`). Recovery cannot
  prove a host-mode observation at all (`recovery.py:306`), so a *dead* worker's
  host job is retained — the recovery path, not a live end without a verdict.

The live worker retains in `host`/`ephemeral` only for guard failures: guard
present with no callable `deregister` (`~:2477-2490`, reason
`thrashguard-deregister-unavailable`) and a failed TERM (`:3723-3727`). Those
are not missing verdicts.

### 4.3 Classification

**FD-068 stays a common blocker** for FD-067: neither condition holds — nothing
refuses an exec-mode submission mechanically (only the global `executor_enabled`
switch), and a no-verdict end is released in `ephemeral` and `host` while
retained only in `exec`, so "retained in every mode" is false.

A proposal for the controller to decide (not undertaken here):

- **FD-068-s1 (mechanical exec gate):** a closed key (e.g.
  `exec_mode_probe_ok`) validated in `agent_policy.py:233-236`, `:248-271` and
  required to be `true` by `executor.py:376`/`executor_worker.py:4426` before
  an exec-mode request is accepted — refused `PREREQUISITE_MISSING` naming
  FD-070, before a request record or a charge exists. This compares facts, not
  prose; a host-wide flag alone does not satisfy the ruling.
- **FD-068-s2 (retention in every mode):** split the two causes `_bind_verdict`
  merges at `:3418-3422`: (a) verdict contradicts the anchored summary/process
  status → ERROR and release, as today; (b) no verdict event at all →
  `state = "stopping"`, `retry_required = True`, keep checkout, containers and
  charge, with the retained container available to the FD-067 observations.
  A fleetd behaviour change with its own review.
- **FD-068-s3:** `recovery.py:242-345` must be extended to the same split, or
  recovery and the live worker disagree about the same state.

Declining s1/s2 keeps FD-068 a common blocker for FD-067 and for the exec-mode
gate with FD-070.

## 5. Open questions for the controller, and what was not verified

Each carries this note's recommended answer.

- **Q1 — who removes a retained container?** *Recommend:* the worker, by full
  id after re-verifying `run-gate.job` (existing paths,
  `executor_worker.py:3007-3067`, `:3211-3247`). A host sweeper would be a new
  component with its own charge accounting.
- **Q2 — which Run-Gate release?** *Recommend:* the next minor after 25.10.0
  carrying revision 78 plus RG-s1/s2, with `_RG_VERSION_FLOOR`
  (`executor_worker.py:61`) pinned to that explicit version at release time
  (the number is not knowable now). Deploy everywhere before enablement.
- **Q3 — new field on `lane-started`, or a separate `lane-retained` event?**
  *Recommend:* the field — a second event needs an ordering guarantee against
  `lane-verdict`, and the line shape is already closed (`:2853-2862`).
- **Q4 — retain ephemeral lanes always, or only under the flag?**
  *Recommend:* only under the flag, so every existing lane keeps today's
  byte-identical behaviour including its `rm -f`.
- **Q5 — FD-068-s1/s2 accepted?** *Recommend:* a controller decision. If
  declined, FD-068 stays a common blocker and exec mode stays behind FD-070;
  nothing here assumes it is accepted.
- **Q6 — Run-Gate killed between its event and its cleanup?** The container is
  retained under the *old* job label and its record names a dead client
  (`run_gate.py:18930-18980`), so this job can neither adopt nor remove it.
  *Recommend:* accept and document; the lane's next invocation reconciles it
  (`resolve_inflight` `:18786`).

### Not verified

- The exact released version carrying revision 78 plus the new flag — revision
  78 is unreleased (`CHANGES.md:29-31`). A requirement here, not a fact.
- That `run-gate --help` prints the flag token in its installed form: argued
  from a real `add_argument` (`run_gate.py:22206-22209`), not run. `--help` is
  the weaker half of FD-s3; the version floor is load-bearing.
- `_wait_for_lane_containers` (`executor_worker.py:2943`) is reached only from
  tests (`fleetd/tests/test_agent_executor.py:2453`, `:10456-10489`,
  `:11269-11284`); whether it is dead in production is **unverified**. It also
  still requires a *running* container (`:2988-3004`), which the retention
  design would interact with if it were live.
- The interiors of the xdist recheck / worker dispatch paths
  (`run_gate.py:14252`, `:23362`, `:23600`) were confirmed only as "sink
  suppressed or forward-only"; removal inside them is *assumed* to be the
  ordinary container path (`:18573`) and was **not traced** end to end.
- `promote_follower`'s removal (`:18698`) is reachable only when a follower
  outlives its owner; that this happens for a fleet-submitted lane is
  **unverified** (the worker is the owner and waits on its own child).
- The `thrashguard-deregister-unavailable` retention region is cited as
  approximate (`executor_worker.py:~2477-2490`); the exact TERM-failure sites
  `:3723-3727` are confirmed.
- FD-069's trust claim (a same-uid host lane can rewrite the event file, hence
  could forge `retain: true`) is taken from the backlog text and
  `executor_worker.py:2891-2896`; not exercised.
- No test, gate, Docker or live probe was run: design note only.
