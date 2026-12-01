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
   (`:2822`) enforces the closed line shape (`:2853-2886`) and the file's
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
   `binding.status = "refused"` (`:3440`). **PASS is unreachable even when the
   event, the anchored summary and the process status all agree.**
7. Run-Gate removes the container in `await_container`'s single `finally`:
   `docker rm -f <name>` (`run_gate.py:18573`), then
   `clear_inflight_record` (`:18594`) — on every arrival (clean, failed,
   stalled; `:18588-18594`) and **before** `finish()` writes `lane-verdict`
   (`:531`). The stalled arrival is the sharpest case: the lane failed to
   exit, so its container is exactly the one the worker most wants to observe,
   and it is removed at the same site.

The losing window is exactly "between the `fsync` that publishes
`lane-started` and the worker's next poll". A lane shorter than one poll
interval closes it every time (`waiter` is `time.sleep` by default,
`executor_worker.py:908`; the loop waits `waiter(1)` at `:2348`, `:2366`).

### 1.2 Run-Gate paths that remove a container, and when

`grep '"rm"' run_gate.py` — re-confirmed in fix round 1 — returns exactly
four sites: `:18573` (the
`await_container` finally), `:18698` (`promote_follower`), `:18971`
(`--fresh`) and `:19512` (failed `docker run`); `docker kill` (`:18396`,
`:18408`) is budget expiry, not removal, and `run_exec_lane` (`:19800-20410`)
contains none.

| lane shape | removal | relative to `lane-started` |
|---|---|---|
| ephemeral, fresh | `rm -f` in `await_container` finally `:18573`; record cleared `:18594` | after the event, at lane end |
| ephemeral, adopted | same site `:18573`; and `:18698`/`:18699` when a follower is promoted after its owner died (`promote_follower` `:18630`) | after the event, at collect/end |
| ephemeral, failed run | `:19512` | **immediately after** the event (documented ERROR case, SPEC.md `:431-434`) |
| ephemeral, `--fresh` | `:18971`, `:18972` | before the *new* run's event; removes a previous invocation's container, and only finds it through the in-flight record (`:18959-18980`) — with no record there is no name to remove |
| exec (`mode = "exec"`) | none; only `clear_inflight_record` (`:20120`, `:20136`, `:20390`). The persistent runner is never removed | n/a |
| host / `bare-host` | no container: event carries null ids (`:23202`); `resolve_environment` returns `{}` for `mode = "host"` (`:3494-3495`) | n/a |
| sequence (composite) | the sequence itself has none (`:22833`); each **member's own** `await_container` removes its container at `:18573` (members re-dispatch under `suppress_job_events(forward_starts=True)`, `:22127`) | after the forwarded member event |
| nested dispatch / xdist recheck / workers | the shape they run: `:14252`, `:23362`, `:23600` suppress or forward the sink | after the forwarded event |
| shard | instance `<lane>.shard<K>of<N>` with its own record, name and labels (SPEC.md `:3251-3256`); ordinary container path, so `:18573` | after the event |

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
already owns the event file (`executor_worker.py:2891-2896`) and therefore the
one FD-069 says can rewrite it, so a host-mode lane could forge it. *Crash:*
if the consumer dies Run-Gate waits forever, so either a wall-clock bound is
added (**forbidden**) or a wedged host slot becomes normal. *Never answers:* the
gate hangs holding the host's one-gate slot — worse than the race. *Composite:*
each removing member is a child that must not inherit the flags
(SPEC.md `:396-401`), so the ack needs forwarding on exactly the removal path.
*Size:* large. **Rejected:** trades a race for a hang and widens the same-uid
surface FD-069 already flags.

**(b) The host removes the container after observing it.** Run-Gate stops
removing a container it reported and says so in the event; the consumer removes
by the exact id it verified. *Trust:* no new authority — the worker already
removes by full id after re-verifying `run-gate.job` (`executor_worker.py:3007-3067`,
label check `:3038`, exact-id removal `:3051`) and through `_teardown_containers`
(`:3211-3247`). *Crash:* a retained stopped container must still be findable
after BOTH sides die — that needs the in-flight record kept (§3.2) and a
recovery removal by exact id from the event file recovery already reads (§3.4);
neither exists today (`recovery.py` performs no removal at all). *Composite/nested:*
one extra flag must survive into `member_argv` (`:22100-22130`)
(`strip_job_event_options` `:704-721` strips only the two event flags) —
mechanical. *Compatibility:* identical without the flags. *Size:* moderate plus
one new recovery slice.

**(c) Another host-observable source.** *Docker's own stream:* no — a removed
container leaves no durable record, and a pre-armed watcher is a larger
lifecycle problem that still needs an inspect while it exists. *Run-Gate reports
a pre-removal digest (labels, mounts, state):* **rejected** — it replaces the
consumer's inspect with the writer's claim, relaxing the identity check the
brief forbids and forgeable by a same-uid host lane while FD-069 is open.
*Poll faster:* not a mechanism, and the brief forbids a timing argument.

## 3. Recommended design: retain what you reported, remove what you verified

### 3.1 Contract

1. **`lane-started` gains one optional field `retain` (bool, never null)**,
   written only under the new flag, in exactly **four** accepted key sets:
   `{required}`, `{required}+reason`, `{required}+retain`,
   `{required}+reason+retain`. `retain` means: this container is a
   Run-Gate-started, per-invocation ephemeral container that Run-Gate will NOT
   remove, and whose removal duty passes to the consumer that holds its
   `run-gate.job` label. The line keeps today's shape when the field is absent,
   so both `{required}` and `{required}` (+ `reason` + `retain`) must parse
   (`executor_worker.py:2858-2874` is the shape check to widen to all four).
2. **A field, not a second event:** the line is already closed and an extra
   event would need ordering against `lane-verdict`.
3. **`--retain-lane-container`** — lane-run-only, paired with
   `--event-file`/`--job-id`, no environment fallback, refused with `--dry-run`,
   parsed beside the existing pair (`run_gate.py:22206-22209`) and stripped by
   `strip_job_event_options` (`:704-721`) like them. Absent flags: Run-Gate
   behaviour is byte-identical (no field, removal as today).

**Writer contract per emitter class** (which `retain` value, and who removes):

| emitter class | sites | `retain` | remover |
|---|---|---|---|
| fresh ephemeral, id recognised | `:19536` | `true` iff the flag was passed and the id is a full 64-hex id | the job's consumer, by exact id after re-verifying `run-gate.job` |
| fresh ephemeral, id not recognised / absent | `:19541`, `:19546` | `false` (there is no id to retain) | Run-Gate removes by name as today (`:18573`) |
| adopted ephemeral (owner dead, container present) | `:19004`, `:19007` | `false` | Run-Gate: it is *collecting* this container and owns the finish (`:18573`); the consumer only observes |
| shard ephemeral | `:19536` under `<lane>.shard<K>of<N>` | as fresh | as fresh |
| failed `docker run` | `:19491`, `:19497`, `:19502` | `false` | Run-Gate, immediately (`:19512`) |
| `--fresh` discard | no own event for the discarded container | the new run's event follows the fresh-ephemeral row above | the DISCARDED container is removed by Run-Gate; the new run is a fresh ephemeral run and follows the fresh-ephemeral row above (it retains per the flag) |
| exec (`mode = "exec"`) | `:19842`, `:19872`, `:19876` | **always `false`** | nobody: the persistent runner is never retained and never removed, by either side (`executor_worker.py:3215-3216`, `recovery.py:338-345`) |
| sequence top lane | `:22833` | `false` (no container) | n/a |
| host / `bare-host` | `:23202` | `false` (no container) | n/a |

The exec row is the one to enforce in code, not by prose: `emit_lane_started`
must hard-code `retain: false` when the resolved mode is `exec`, because
`:19872-19876` passes `adopted=True` for the runner and a literal reading of
"retain when adopted is false" would mark the runner.

### 3.2 Run-Gate change

- **Removal becomes conditional** at `:18573`, `:18698` and their record
  side `:18594`/`:18699` on the same `not retain` fact. `promote_follower`
  (`:18630-18705`) promotes a run whose owner died; under this design its
  `clear_inflight_record` at `:18699` obeys exactly the `:18694` rule — the
  record is kept when the container is retained, otherwise the follower's
  removal and its record clear stay simultaneous.
- **The in-flight record is NOT cleared when the container is retained.** It
  stays, with a `"retained": {"container": <name>, "container_id": <id>,
  "job": <RUN_GATE_JOB>}` marker, because the record is the only place Run-Gate
  or a later invocation can learn that a container it reported still exists
  (`:18588-18594` says exactly that). `INFLIGHT_SCHEMA` (`:1096`) **stays 2**:
  the key is additive, an older reader ignores it, and a record without it
  means "not retained" (`load_inflight_record` `:7544-7630` and the schema
  refusal `:7581-7630` are untouched). This replaces the invariant
  **SPEC.md `:2257-2262` (R-39c)** — "record cleared in the SAME `finally` that
  removes the container" — with: *the record is cleared when the container is
  removed by Run-Gate, or when a later invocation proves the container absent;*
  a retained container keeps the record, and the record plus `run-gate.job`
  carries its facts. (The review attributed this invariant to R-36h; R-36h is
  `SPEC.md:1900`, "recording is best-effort and never changes a verdict", which
  this design does not touch.)
- **`resolve_inflight` reconciles the retained record** (`:18786`, fresh
  branch `:18959-18980`):
  - container **present** and marked retained → Run-Gate removes nothing;
    it prints one line naming the container, the id and the owning job and
    **refuses to start a second container** for that lane (exit 2, naming the
    record path and the operator escape below). Starting a second container is
    the one-gate rule broken by the tool itself.
  - container **absent** → today's gone branch (`:18945-18956`):
    `record_lost_run` + clear, run fresh. Unchanged.
  - `--fresh` against a retained record → **refused** while the record's owner
    may be live (the existing rule repeated for retained records: Run-Gate
    never removes another client's container), and **permitted only under the
    explicit operator escape** below.

**The escape (operator-invoked, never automatic).** A retained record must
never block a lane for ever, so `--fresh` gains one narrow meaning for a
retained record, decided from three proved facts: (1) the record's owner is
**provably dead** — the three-valued judgement `_status_inflight_owner_liveness`
(`:7667-7705`) must return `"dead"`; `"unknown"` refuses. A bare `None` from
`live_owner_pid` (`:7993-8024`) is **never** read as dead: it folds "another
boot" (`:8017-8020`) and a foreign PID namespace (`:8011-8016`) into the same
`None`, and the RW-29 disclosure (`:18840-18862`) turns exactly that case back
into *treated as LIVE* — reading it as dead is how two clients sharing one
worktree destroy each other's containers; (2) `docker inspect` of **the
record's `container_id`** reports the same full `Id` and `Running == false`
(today `container_state(docker, name)` `:18863` inspects by name and compares
ids — inspecting by the recorded id is **new code in RG-s1**); (3) the
record's name and id agree. With all three, `--fresh` prints the retained
container's name, full id, owning job id and the record path, **removes by the
exact id from the record** (never by name, never by label, never by pattern),
then clears the record and runs fresh. It removes nothing today's `--fresh`
rules would keep: a live owner, an `"unknown"` owner, a mismatched id, or a
container still running all refuse.

**The running case has its own escalation.** A retained container that is
still running with a dead owner is refused by both `--fresh` and this escape,
and Run-Gate stops and removes nothing automatically (no `docker stop`, no
wall-clock limit). Its only ways out are: the **worker's** own removal if the
worker lives (`executor_worker.py:3007-3067`, by exact id after the
`run-gate.job` check), else **a person runs two exact commands**, which the
refusal prints with the recorded full id and name:

```
docker stop <recorded full id>
run-gate <lane> --fresh          # retries the escape; the container is now stopped
```

The record keeps the lane blocked — visibly, by name, id and pid — until one
of those two happens. The escape destroys the job's evidence: fleetd recovery
that later reads an absent container gets **absence, not proof** — it completes
as today's `recovered-dead-worker` **ERROR** (`recovery.py:212-222`) and
releases the charge there, never as PASS.
- Run-Gate prints one disclosure line (name, full id, job id from
  `RUN_GATE_JOB`, exported by the worker at `executor_worker.py:1283` and
  labelled at `run_gate.py:19226`) and writes `lane-verdict` exactly as today
  (`:531`), still after the start event. Resource accounting, the stall watch,
  `save_container_logs` and the evidence paths are untouched; the two error
  paths (`:19512`, `:18971`) keep removing.

### 3.3 fleetd change

- **Read tolerance first:** `_read_events` accepts exactly the **four**
  `lane-started` key sets of §3.1 — `{required}`, `+reason`, `+retain`,
  `+reason+retain` — and validates `retain` when present (`:2858-2874`); any
  other key set stays refused. This is the FIRST slice, before any emitter
  writes the field (§3.6).
- `_run_lane_started` adds the flag before the existing pair.
- **Refusal of an older Run-Gate, mechanically and before any work:**
  `_select_run_gate` (`:1719-1750`) keeps rejecting below the floor, but
  `_RG_VERSION_FLOOR` (`:61`) is raised to the release that ships revision 78
  and the field, and the selected binary must also answer a bare
  `--retain-lane-container` call with exit 2 and `--retain-lane-container requires
  --event-file and --job-id` on stderr; anything else is `PREREQUISITE_MISSING`
  naming the binary. (An earlier text asked for the token in `--help`; `--help`
  needs a `run-gate.toml` in the cwd, which the repo root lacks.) The check
  moves **before** `_create_checkout` (today `_prerequisites` runs at `:3921`,
  after the checkout at `:3916-3918`). A version string alone is a
  name-for-object check; the floor compares the release identity, the probe the
  shipped surface; both are required.
- **Nothing relaxes:** `_inspect_container_binding` (`:3165-3210`), the
  exact-id comparison (`:3113`), the checkout mount (`:3116-3129`), the label
  conjunction (`:3130-3144`) and the exec-name compare (`:3117-3119`) are
  unchanged, and `answer is None` stays an ERROR (`:2516-2521`).
- **Release duty (live worker):** after the verdict it removes every retained
  container the existing label-scoped sweep proves (`:3007-3067`, `:3038`,
  `:3051`) and `_teardown_containers` removes only `verified` bindings
  (`:3217`, exec skipped `:3215-3216`) — **before** `_publish_terminal`
  (`:3804`), so the charge is released only after removal is proven.

### 3.4 A retained container whose owner dies: who finds it, who removes it

This is the part option (b) only buys if it is built, so it is a slice with its
own tests (§3.6 slice 5). No label, ancestor or pattern query enters recovery:

| who died | what proves the container exists | removal | charge |
|---|---|---|---|
| worker alive, Run-Gate gone | the in-flight record (`retained` marker) + the event line; the worker's own `run-gate.job` sweep | the worker, by exact id (existing paths) | this job's charge stays until the sweep proves absence (`:3007-3067`, `:3057-3061`) |
| worker alive, observation succeeded | the durable observation + label sweep | the worker, by exact id | released after removal (`:3788` before `:3804`) |
| worker died before observing | **today: the leak is a skip, not a gap in the id set.** `recovery.py:294-313` adds observation ids and `:314-325` adds **every `lane-started` event's `container_id`** from the re-read event file, so a retained id **is** in the set and **is** inspected (`:326-345`); but only `Running is True` is collected into `running`, so a stopped one falls through, `_container_proof` returns `running, running` (`:344`), `left_running_container_ids` is empty (`:224`) and `handle.complete` (`:212`) releases the charge while the container survives. `recovery.py` performs no removal at all (no `remove_stopped`/`_ensure_job_containers_stopped` anywhere in it) | **FD-s4, no new durable key:** the ids are derived from the event file recovery must read anyway (`:258-269` require it and exactly one verdict). A stopped id that passes the conjunction is reported in state `recovery.removed_container_ids` and **removed by exact id**; one failing a clause stays, is reported, and blocks. The conjunction *calls* `HostJobWorker._verify_container_observation` (`executor_worker.py:3096-3158`) — today's recovery checks only `Id`/`State`/`Restarting`/`Running` (`recovery.py:326-345`), so the label, mount, lane, repo, project and commit checks are **new work the slice adds**, not something already applied; it is feasible because `recovery.py:167-180` builds a `HostJobWorker` and calls `worker._read_request()`, so `checkout_rel` (`executor_worker.py:1389`) and `repo_root` are available | **unreleased** until that proof passes; exactly today's release point (`handle.complete`, `:216-222`) |
| worker died, container already removed by Run-Gate (no retention) | the event + absent inspect | none | released as today |
| host / exec mode | recovery refuses outright (`recovery.py:248`, `:306`; FD-069) | none | retained, unchanged |
| nobody answers (no worker, no reconciliation) | the record and the label | nobody | one stopped container per job; the label query in CONSUMERS.md `:3120-3128` finds it |

No retained charge is released that today's rules keep: the host-mode and
FD-069 retentions are untouched, every other row releases only after an exact-id
removal or a proven absence, and a container failing the proof is reported and
blocked (`recovery.py:197-199`). A missing container is **absence, not proof**
(`:331-332` skips a `None` inspection) and never turns into a PASS.

### 3.5 Failure and recovery table (live path)

| event | Run-Gate | worker | charge |
|---|---|---|---|
| normal short lane | retains, writes verdict, discloses | observes while present, verdict as the event, then removes by exact id via the label sweep | released after removal |
| the worker reads the line only after the lane ended | container still present (retained) | inspects, records durably, proceeds | released after removal |
| worker dies before observing | container retained, record retained | recovery: the event-file id, proven by the §3.4 conjunction, is removed; failing that the job is blocked and reported | unreleased until the proof passes |
| worker dies after PASS, before removal | container retained, record retained | next `serve` tick removes the event-file ids, each proven by the §3.4 conjunction | stays charged until then |
| Run-Gate killed mid-lane | container outlives its client, record names a dead pid (`:18930-18980`) and stays retained | this job never adopts it (different `run-gate.job`). If the worker lives it removes by exact id; if the container is stopped the §3.2 escape removes it; **if it is still running the escape and `--fresh` both refuse** and a person runs `docker stop <recorded full id>` then `run-gate <lane> --fresh` (the refusal prints both) | this job stays charged until one of those proves the container gone |
| consumer never answers | one stopped, labelled container per job | none | label query finds it |
| failed `docker run` | removes as today (`:19512`) | ERROR (SPEC.md `:431-434`) | released with the ERROR result |
| exec / host lane | refused before start (FD-068 narrowed) | refused before start | refused before start (FD-068/069/070 block these modes) |

No wall-clock limit is added: retention is bounded by the consumer's teardown
and the charge by the existing sweep and the §3.4 proof, never by a timer.

### 3.6 Tests (fake boundaries, deterministic; fake Docker asserts call sequences)

- **T1 (four shapes parse, ships first):** each of the **four** accepted
  `lane-started` key sets parses — `{required}`, `{required}+reason`,
  `{required}+retain`, `{required}+reason+retain` (the last is what the failed-run
  path produces, `run_gate.py:19494-19505` with `retain: false`) — while any
  other key set is still refused (`executor_worker.py:2858-2874` currently allows
  exactly two). Red-first: the pre-change reader refuses the new shapes,
  which is why T1's slice precedes any emitter.
- **T2 (Run-Gate, positive):** both flag sets, a lane that exits immediately
  → the event order **`lane-started` fsync, then `lane-verdict`** (assert
  order, not presence), no `rm -f` for that id, the record kept with its
  `retained` marker, one disclosure line, exit code unchanged.
- **T3 (Run-Gate, negative/byte-identical):** without the flag the same fake
  records today's exact sequence including `rm -f` at `:18573`, and the event
  key set is exactly the pre-change one; `--retain-lane-container` without
  `--event-file` is refused at parse time.
- **T4 (Run-Gate, reconciliation and escape):** a retained record whose
  container is present → a second invocation refuses by exit 2 and removes
  nothing; `--fresh` against it refuses while the owner may be live; with
  owner `"dead"` by `_status_inflight_owner_liveness` (`:7667-7705`) + same full
  id from the record + `Running == false`, `--fresh` removes **by that exact id
  only**, prints name/id/job/record path, clears the record and runs fresh;
  it still refuses and removes nothing when the owner is live, when liveness is
  **unknown** (another boot or a foreign pid_ns, `:8007-8020`, `:18840-18862`
  — a bare `None` is never dead), when the id mismatches, or when the container
  is still running (that refusal must print the `docker stop <id>` + retry
  escalation, and no removal happens). Inspecting by the recorded id rather
  than by name (`:18863`) is new code in RG-s1. `promote_follower`
  (`:18698`/`:18699`) keeps the record when it retains and clears it when it
  removes. Amended-R-39c test: a non-retained run still clears the record in
  the same `finally` as `rm -f`. Schema test: `INFLIGHT_SCHEMA` stays 2 and a
  record without `retained` behaves exactly as today.
- **T5 (Run-Gate, emitter contract):** each emitter class writes the `retain`
  value in §3.1's table, and every exec emitter writes `false`.
- **T6 (Run-Gate, composite):** a sequence whose member starts and exits
  immediately — member argv carries the flag, the forwarded event says
  `retain: true`, the member removes nothing.
- **T7 (fleetd, closure proof):** a fake runner writes
  `lane-started(retain: true)` and a fake inspect answers the exact id until
  the worker's own removal, then `None`: the observation is `verified`, the
  verdict follows the event, the removal is the worker's (full id,
  `run-gate.job`). Red-first control: `retain: false` with the container
  already gone is still ERROR — that pins the fix to retention, not to a
  relaxed check.
- **T8 (fleetd, version refusal):** a fake `run-gate` below the new floor, and
  one above it that fails the flag probe: both refuse
  `PREREQUISITE_MISSING` naming the binary, **before** any checkout helper
  call (assert the helper fake was never invoked).
- **T9 (fleetd recovery):** durable state with complete events and a stopped
  container whose id came from the `lane-started` event file: it is removed by
  exact id after every clause of §3.4, and the conjunction used is
  `_verify_container_observation` (called or factored, not re-implemented); a
  container failing one clause stays, is reported and the job stays blocked
  with its charge; an **absent** container is absence, not proof (it completes
  as today's ERROR and never PASS); a job with no `retain: true` event
  recovers exactly as today (byte-identical).
- **T10 (fleetd exec invariant):** an exec-mode job performs no removal request
  and its result is unchanged (`:3215-3216`, `:2458-2466`, `:3747-3753`).

### 3.7 Implementation slices (each one ~40 tool-turn run, in this order)

1. **FD-s1 — consumer tolerance (ships first):** widen `_read_events`
   (`:2858-2874`) to the four key sets of §3.1; no emitter writes the field
   yet; T1. An old fleetd refuses a new line (that is why this ships first);
   an old fleetd never sees one, because Run-Gate writes the field only under
   the new flag.
2. **RG-s1 — flag and retained removal:** the flag, parse/refuse rules, the
   conditional at `:18573`, the record retention and `resolve_inflight`/`--fresh`
   reconciliation (§3.2), the disclosure line, `retain: false` on the two error
   paths; amend SPEC R-04d and R-39c (`:2257-2262`) and CONSUMERS in the same
   change; T2, T3, T4.
3. **RG-s2 — every emitter class:** `retain` in all emitters with §3.1's
   values, exec hard-coded `false`, the composite member forwarding
   (`:22100-22130`); T5, T6.
4. **FD-s2 — flag and floor:** pass the flag (`:2238`), the floor/flag-probe
   refusal moved before `_create_checkout` (`:3916-3921`); T8.
5. **FD-s3 — closure proof and release duty:** T7, and the live-worker sweep
   before `_publish_terminal`; T10. Implemented as tests and docs only: the live sweep and `_teardown_containers` already ran before `_publish_terminal`. T10 rests on two facts: teardown skips exec bindings, and a persistent runner, created before the job, cannot carry the job's label; the label sweep is mode-agnostic.
6. **FD-s4 — recovery removal:** derive the retained ids from the event file
   recovery already reads (`recovery.py:314-325`; line numbers in this item and in §3.4 are the pre-FD-s4 ones at bcaf4d12a), report each removed one in state `recovery.removed_container_ids`
   instead of silently skipping it (`:344`), and remove it by exact id only
   after calling `_verify_container_observation` (§3.4); T9; fleetd
   CHANGES/SPEC/CONSUMERS.
7. **Enablement (not this note's work):** `executor_enabled = true` plus
   `runner_user`, only after FD-067 is closed (FD-068 blocks only exec mode
   since the 2026-11-29 ruling), the FD-097 live retain and removal run on a
   host has passed, the FD-104 requested-but-unconfirmed case has been checked,
   and FD-105's completion fix is merged (the worker now completes a really
   admitted job through the real `AdmissionBook`: a finished lane, a binding
   failure, and a refusal, setup failure or cancel before the lane starts;
   FD-105); check FD-109 as well (first enablement is allowed only on a host
   whose recorded `guard_present` is false, measured on thrashguard's own config
   path (see the guard-presence section in `docs/CONSUMERS.md`); with presence
   true or unknown a
   cancel, the log ceiling and the checkout ceiling cannot stop a running lane, so
   the executor must not be enabled there); the one exception to keeping the key
   false until FD-067 is closed and FD-097 has passed is the acceptance run on
   one named test host under `docs/CONSUMERS.md` "First
   enablement of the executor on one test host", whose key is false again at its
   end whatever the result, which enables no second host, and which closes FD-067
   only by the release, the deploy and the close-out after it; FD-104's retention
   is accepted for that run and the operator may override that acceptance; before
   enablement beyond that one test
   host, FD-104's supported release path (FD-130) is also required; and the release
   carrying FD-s1..FD-s4 is deployed on every host
   (`fleetd/docs/SPEC.md:428-436`).

**Release needed:** the release that ships revision 78 (RG-329,
`run_gate.py:20`, `CHANGES.md:11-23`) **plus RG-s1/s2 in it**. Revision 78 is
unreleased today (newest release 25.10.0, `CHANGES.md:29-31`). Proposal: publish
the combined change as the next minor after 25.10.0 and pin fleetd's floor to
that exact version; fleetd then refuses anything below it with
`PREREQUISITE_MISSING` (`:1750`). The number is a controller decision (Q2).

## 4. FD-068 and the exec-mode gate

The ruling, verbatim:

> "FD-068: ruled into the exec-mode gate with FD-070 ONLY if the design note
> shows exec submissions are refused mechanically while it is open and a
> no-verdict end stays retained in every mode; otherwise it stays a common
> blocker. Write that into the note."

**Both conditions are judged from today's code, on the live-worker end path.**
The dead-worker path is a separate rule (FD-069 for host lanes) and is named
where it applies, so the two facts are not read as one.

### 4.1 (i) Mechanical refusal of an exec submission

**Unmet.** The only mechanical refusal is the host-wide switch, a global
operator flag, not a per-mode decision: `agent_policy.py:248-250` reads
`executor_enabled`; the closed key set (`:233-236`) has no per-mode key;
`:270-271` requires `runner_user` only when enabled. The refusal sites are
`executor.py:376` and `executor_worker.py:4426`
(`executor-disabled-by-agent-policy`). Nothing refuses *mode* `exec`: grepping
`"exec"` in `executor_worker.py` finds mode handling only (`:840`, `:1810-1820`,
`:2458`, `:3073`, `:3084-3090`, `:3215`, `:3376`, `:3712`, `:3747`);
`:1810-1817` refuses a runner that is not running (`PREREQUISITE_MISSING`) —
a runtime prerequisite that passes once a runner exists, not a refusal of exec
mode. `fleetd/docs/SPEC.md:433-434` and `CONSUMERS.md:193-194` state the FD-070
requirement in prose; nothing compares a fact to it.

### 4.2 (ii) An end without a verdict proof: per mode, live worker

- **exec — retained.** Cancellation is refused (`:2458-2466`) and an end
  without exactly one correct `lane-verdict` is refused (`:3747-3753`);
  both write `state = "stopping"`, `retry_required = True` and loop, so
  checkout, runner and charge are kept. An agent restart keeps it:
  `recovery.py:247` admits only `exec`/`ephemeral` and `:270-273` demands
  exactly one verdict as the last event.
- **ephemeral — released.** Without a verdict `_bind_verdict` records
  `expected exactly one lane-verdict event, got N` (`:3379-3381`), the verdict
  becomes `ERROR` (`:3418-3422`), and `_finalize_lane` runs
  `_teardown_containers` + `_ensure_job_containers_stopped(remove=True)`
  (`:3787-3788`), `_remove_checkout` (`:3790`), `_publish_terminal` (`:3804`,
  releasing the charge through `_complete_admission` `:3628-3649`).
- **host — released by the same path** (`:3787-3790`, `:3804`); the
  `mode == "exec"` guards at `:3712` and `:3747` are the only mode-specific
  branches in that loop. **A host-mode lane whose worker DIES is retained instead** —
  that is FD-069's rule, not a verdict rule: `recovery.py:248` refuses
  recovery without a captured `exec`/`ephemeral` mode, and `:306` refuses a
  host-mode observation; SPEC.md `:433-434`, CONSUMERS.md `:193-194`.
- Live-worker retention in `host`/`ephemeral` exists only for guard failures: guard present with no callable `deregister` (`:2477-2493`,
  `thrashguard-deregister-unavailable`) and a failed TERM (`:3721-3735`). Those
  are not missing verdicts.

### 4.3 Classification

**Superseded 2026-11-29 (main controller ruling):** fleetd refuses exec- and
host-mode lanes, composite members included, before runner start, so FD-068
blocks only those modes. The text below records the state at design time;
FD-068-s1..s3 are not implemented.

**FD-068 stays a common blocker** for FD-067: (i) is unmet — nothing refuses an
exec-mode submission mechanically, only the global `executor_enabled` switch
— and (ii) is unmet — a live no-verdict end is released in `ephemeral` and
`host` and retained only in `exec`, so "retained in every mode" is false (the
host retention that does exist is FD-069's dead-worker rule, a different fact).

A proposal, for the controller to decide (not undertaken here):

- **FD-068-s1 (mechanical exec gate):** a closed key (e.g.
  `exec_mode_probe_ok`) validated in `agent_policy.py:233-236`, `:248-271` and
  required `true` by `executor.py:376`/`executor_worker.py:4426` before an
  exec-mode request is accepted — `PREREQUISITE_MISSING` naming FD-070, before
  a request record or charge exists. A host-wide flag does not satisfy the ruling.
- **FD-068-s2 (retention in every mode):** split the two causes
  `_bind_verdict` merges at `:3418-3422`: (a) a verdict contradicting the
  anchored summary/process status → ERROR and release, as today; (b) no
  verdict event at all → `state = "stopping"`, `retry_required = True`, keep
  checkout, containers and charge.
- **FD-068-s3:** `recovery.py:242-345` must be extended to the same split, or
  recovery and the live worker disagree about the same state.

Declining s1/s2 keeps FD-068 a common blocker for FD-067 and for the exec-mode
gate with FD-070.

## 5. Open questions for the controller, and what was not verified

- **Q1 — who removes a retained container?** *Recommend:* the job's consumer,
  by exact id after re-verifying `run-gate.job` (`:3007-3067`, `:3211-3247`),
  and `recovery.py` for a dead worker only from the `lane-started` ids in the
  event file recovery already reads (`recovery.py:314-325`); no new durable key.
  No label sweep enters recovery.
- **Q2 — which Run-Gate release?** *Recommend:* the next minor after 25.10.0
  carrying revision 78 plus RG-s1/s2, `_RG_VERSION_FLOOR`
  (`executor_worker.py:61`) pinned to it at release time. Deploy everywhere
  before enablement.
- **Q3 — field or separate `lane-retained` event?** *Recommend:* the field.
- **Q4 — retain always, or only under the flag?** *Recommend:* only under the
  flag, so every existing lane keeps today's byte-identical behaviour.
- **Q5 — the `retained` record marker, the exit-2 refusal and the escape:**
  *Recommend:* keep the marker and the refusal (a second container for one lane
  is the one-gate rule broken by the tool), **with** the §3.2 operator escape
  as the only way out, so no record can block a lane for ever. The alternative
  considered and rejected is an automatic `run-gate` reap: it would take a
  decision that needs an operator's judgement (owner dead, container stopped)
  and could release something today's rules keep. If the controller instead
  prefers a dedicated verb over `--fresh`, the same three preconditions and
  the same exact-id removal apply; `--fresh`'s existing semantics stay
  untouched for non-retained records either way.
- **Q6 — FD-068-s1/s2 accepted?** *Recommend:* a controller decision; declining
  keeps FD-068 a common blocker. Nothing here assumes acceptance.

### Not verified

- The exact release version carrying revision 78 plus the field — revision 78
  is unreleased (`CHANGES.md:29-31`); a requirement, not a fact.
- The flag probe was run by hand on the 25.11 candidate (exit 2 and the sentence) and on 25.10.0 (usage error); `--help` without a
  `run-gate.toml` exits 2 on both.
- `_wait_for_lane_containers` (`executor_worker.py:2943`) has no production
  call site — the review's grep agrees (tests only:
  `test_agent_executor.py:2453`, `:10456-10489`, `:11269-11284`, `:11538`,
  `:11840-11864`, `:12838`); it should be
  wired or deleted, and is left untouched by every slice above.
- The interiors of the xdist/worker-dispatch paths (`run_gate.py:14252`,
  `:23362`, `:23600`): removal inside them is *assumed* to be `:18573` and was
  not traced end to end.
- `promote_follower`'s removal (`:18698`) is reachable only when a follower
  outlives its owner; that this happens for a fleet-submitted lane is
  unverified.
- FD-069's forgeability of `retain: true` (backlog text plus
  `executor_worker.py:2891-2896`); reasoned, not exercised.
- No test, gate, Docker or live probe was run: design note only.
