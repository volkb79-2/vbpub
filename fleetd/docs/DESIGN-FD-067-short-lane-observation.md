# FD-067 — closing the short-lane event-observation race

**Status:** design note only; no code. Filed 2026-11-27 (fleetd
`KNOWN_ISSUES_TODO_BACKLOG.md:1292`, FD-067). Citations are file:line in this
worktree; a line prefixed `~` is approximate.

## 1. The race as it is

### 1.1 The sequence

1. The worker derives the event path `executor_worker.py:2223`, has its helper
   create the parent directory (`:2226`), and starts Run-Gate with
   `--event-file <path> --job-id <job>` (`:2238`).
2. Run-Gate opens the sink append-only, `0600`, `O_NOFOLLOW`, single link
   (`run_gate.py:723-757`) after `validate_job_event_destination`
   (`run_gate.py:559`) proved it lies outside the worktree, repo and every
   Docker mount source (`:601-628`). `JobEventWriter.emit` (`:651`) writes one
   full compact line and then `os.fsync`es it (`:667`); a write failure emits
   exactly one WARNING and never changes the verdict (`:640-650`).
3. After a successful `docker run -d`, Run-Gate publishes `lane-started` with
   Docker's full id and image id: `run_gate.py:19536` (id present),
   `:19541` (id unrecognised), `:19546` (no id). Other emitters: adopted
   (re-attach) lane `:19004`/`:19007`; failed `docker run` `:19491`/`:19497`/
   `:19502`; exec lane `:19842`/`:19872`/`:19876`; sequence lane `:22833`
   (`composite-sequence-has-no-container`); host lane `:23202`
   (`bare-host-lane-has-no-container`).
4. The worker polls the file. `_follow_lane_events`
   (`executor_worker.py:2495`) is called on every poll iteration
   (`:2348`), once after the lane process exits (`:2392`), and at `:2015`.
   `_read_events` (`:2822`) enforces the closed line shape (`:2853-2872`) and
   the file's owner/link/mode (`:2881-2896`).
5. For each new `lane-started` (`:2508`) the worker inspects the container
   immediately, `require_stopped=False` (`:2515` → `_inspect_container_binding`
   `:3165`). A Docker failure that is not an `AdmissionError`, or a non-object
   answer, is `QUEUED_WITHDRAWN`, i.e. retried (`:3184-3190`, `:2529-2530`).
   **`answer is None` — Docker's ordinary "no such object" — returns `None`**
   (`:3189-3190`). With a non-null event id, `binding is None` raises
   `lane-started container <id> was gone at observation` (`:2516-2521`).
6. The worker records the loss: `{"index", "event", "error"}` (`:2531`),
   `self.lane_error` (`:2532`), durably saved as `lane_event_observations`
   (`:2542-2545`). Final binding maps it to `status: "inspection-error"`
   (`:3479-3487`), and `_bind_verdict` turns any `lane_error` into
   `verdict = ERROR` with the identity/transport exit code (`:3418-3422`),
   `binding.status = "refused"` with reasons (`:3444-3446`).
   **PASS is therefore unreachable even when the event, the anchored summary
   and the process status all agree.**
7. Run-Gate removes the container in `await_container`'s single `finally`:
   `docker rm -f <name>` (`run_gate.py:18573`), then `clear_inflight_record`
   (`:18594`) — on every arrival (clean, failed, stalled; see the comment at
   `~:18540-18560`) and **before** `finish()` writes `lane-verdict`
   (`run_gate.py:531`).

The losing window is exactly "between the `fsync` that publishes
`lane-started` and the worker's next poll". A lane shorter than one poll
interval (the worker's `waiter` is `time.sleep` by default,
`executor_worker.py:908`, and the loop uses `waiter(1)` at `:2348/:2366`) can
close it every time.

### 1.2 Which Run-Gate paths remove a container, and when

| lane shape | removal | relative to `lane-started` |
|---|---|---|
| ephemeral, fresh | `docker rm -f <name>` in `await_container` finally, `run_gate.py:18573`; record cleared `:18594` | after the event, at lane end |
| ephemeral, adopted/re-attach | same site `:18573` (and `:18698/:18699` when a follower is promoted after its owner died, `promote_follower` `:18630`) | after the event, at collect/end |
| ephemeral, `docker run` failed | `:19512`, immediately | **immediately after** the event (this case is documented: SPEC.md `:431-434`, the run is ERROR anyway) |
| ephemeral, `--fresh` | `:18971`, `:18972` | before the *new* run's event; removes a previous invocation's container |
| exec (`mode = "exec"`) | no `docker rm` anywhere in `run_exec_lane` (`run_gate.py:19800-20410`; verified by grep for `"rm"` in that range, which returns nothing); the inflight record is cleared at `:20120`, `:20136`, `:20390` | n/a — the persistent runner is not Run-Gate's to remove |
| host / `bare-host` | no container at all; the event carries null ids (`:23202`; `resolve_environment` returns `{}` for `mode = "host"`, `:3494-3495`) | n/a |
| sequence (composite) | the sequence lane itself has no container (`:22833`); **each member's own `await_container` removes its member container** at `:18573` (members are re-dispatched under `suppress_job_events(forward_starts=True)`, `:22127`, so the member's start fact reaches the parent's sink but the member's removal is the member's own) | after the forwarded member event |
| nested dispatch / xdist recheck / workers | same as the shape they run: `:14252`, `:23362`, `:23600` all use `suppress_job_events(forward_starts=True)` or hide the sink | after the forwarded event |
| shard | reports lane `<lane>.shard<K>of<N>` (SPEC.md `:385-388`); the container path is the ordinary one, so `:18573` applies | after the event |

So the race is a property of exactly the shapes where Run-Gate *starts and
then removes* a container: ephemeral (fresh, adopted, shard) and the members of
composite/nested dispatches. Exec, host and sequence-top lanes have no such
removal. The exec lane still depends on the persistent runner being present at
observation; if the operator or CIU removes it, that is the same ERROR, but not
a Run-Gate race.

### 1.3 What the worker holds in the losing case

`lane_error` plus a durable `inspection-error` observation (`:2531-2545`,
`:3479-3487`), a final result of `ERROR` with the identity/transport exit code
(`:3418-3422`), and — because it still reaches the teardown/collect/publish
path (`:3787-3806`) — the checkout and charge are released with an ERROR
result. Nothing is silently passed, and the container is already gone, so the
worker cannot even show the identity it refused.

## 2. Options

### (a) Run-Gate keeps the container until the host acknowledges the observation
*Contract:* Run-Gate waits for an acknowledgement line/file after the event and
only then removes. *Trust:* the ack is written by the runner uid — the same uid
that already owns the event file (`executor_worker.py:2891-2896` requires
`st_uid == runner_identity.uid`) and therefore the same uid FD-069 says can
rewrite it; a host-mode lane could forge the ack. *Crash:* if the consumer dies,
Run-Gate waits forever, so either a wall-clock bound is added (**forbidden by
the brief**) or a wedged gate slot becomes the new normal. *Consumer never
answers:* the gate hangs holding the host's one-gate slot — worse than the race
it fixes. *Composite/nested:* every member that removes must wait, and a member
is a child process that must not inherit the flags (SPEC.md `:396-401`), so the
ack must be forwarded through the parent — new plumbing on the removal path.
*Compatibility:* byte-identical without the flags. *Size:* large (new
protocol, new failure mode, docs). **Rejected:** it converts a consumer bug
into a hung gate and needs either a forbidden time limit or an unbounded wait,
and it widens the same-uid trust surface FD-069 already flags.

### (b) The host removes the container after observing it
Run-Gate stops removing a lane container it reported, clears only its inflight
record, and the consumer removes the container by the exact id and label set it
verified; the event says which containers are retained. *Trust:* the consumer
already holds Docker removal by exact full id and re-verifies identity before
removal (`executor_worker.py:3211-3249`, and the label-scoped sweep
`_ensure_job_containers_stopped` `:3007-3067` requires
`run-gate.job == job_id`, `:3038`, then removes exact ids, `:3051`). No new
authority is granted: a container the runner uid can already remove stays
removable. *Crash of the consumer:* a retained stopped container survives; the
worker's restart path removes it by label (`recovery.py:242-345`,
`:3788`) and the event file is append-only, so a restarted worker can still
observe it — this is the crash-restart win the ack design does not have.
*Crash of Run-Gate:* the container outlives its run-gate; the record still
names the dead run-gate pid, so the next invocation of that lane adopts/collects
it (`resolve_inflight` `:18786`, owner rules `:18930-18980`) — existing
behaviour, and the retained container is still labelled with the *old* job, so
this job never treats it as its own. *Consumer never answers:* one stopped
container per job waits for the label-scoped sweep; it does not block Run-Gate,
and it is discoverable by the documented label query (CONSUMERS.md
`:3120-3128`). *Composite/nested:* the member must know to retain; the member is
a child that does not inherit `--event-file` (`strip_job_event_options`,
`run_gate.py:704-721`, strips only the two event flags), so one extra flag
survives if the parent adds it to `member_argv` (`:22100-22130`) — mechanical,
not implicit. *Compatibility:* identical without the flags. *Size:* moderate —
one decision consulted at four removal sites (`:18573`, `:18698`, `:19512`,
plus the member argv sites) and one consumer check.

### (c) Another host-observable source of the same facts
*Docker's own stream:* no. A removed container leaves no durable record; the
daemon's event history is memory-only and a watcher would have to be armed
before the lane, with its own lifecycle, ordering and identity problem — larger
than (b) and still needs an inspect while the container exists.
*Run-Gate reports a pre-removal digest (labels, mounts, state) in a second
event:* **rejected** — it replaces the consumer's own `docker inspect` with the
writer's claim, which relaxes the identity check the brief forbids and is
forgeable by a same-uid host lane while FD-069 is open.
*Worker inspects on every poll faster than the lane can exit:* not a
mechanism, only a race-narrowing bet, and the brief forbids a timing argument.

### Why (b) and not (a)
(b) moves the release duty to the party that already has a verified removal
path, adds no wall-clock bound, adds no new blocking wait, survives either
side's crash, and is derived from facts the consumer already inspects. (a)
trades a hang for a race.

## 3. Recommended design: retain what you reported, remove what you verified

### 3.1 Contract (two opt-in additions, both inert without them)

1. **Run-Gate flag `--retain-lane-container`** — lane-run-only, paired with
   `--event-file`/`--job-id`, no environment fallback, refused with
   `--dry-run`. Parsed beside the existing pair (`run_gate.py:22206-22209`) and
   stripped by `strip_job_event_options` (`:704-721`) like them, so a nested
   dispatch never invents it.
2. **`lane-started` gains one closed-vocabulary field `retain` (`true`/`false`,
   never null)** in place of the current "exact key set or key set + reason"
   shape (`executor_worker.py:2853-2862`; SPEC.md `:381-386`). `retain` is
   `true` only when **all** hold: the flag was passed, the event's
   `container_id` is a full 64-hex id, and the run is neither the failed
   `docker run` path (`run_gate.py:19512`) nor a `--fresh` discard of another
   invocation's container (`:18971`). A null id always carries
   `retain: false` — there is nothing to retain.

### 3.2 Run-Gate change

At the two end-of-lane removal sites — `await_container`'s `finally`
(`run_gate.py:18573`) and the promoted follower (`:18698`) — the `docker rm -f`
becomes conditional on `not retain`. `clear_inflight_record` (`:18594`,
`:18699`) still runs unconditionally, because "this container exists and
belongs to this lane" stops being needed by Run-Gate: the container name is
per-invocation unique (`lane_container_identity` `:19188-19215`), so a retained
container can never collide with the next run's `--name`. Run-Gate prints one
disclosure line (name + full id + the consumer's job id from
`RUN_GATE_JOB`, which the worker already exports at `executor_worker.py:1283`,
labelled at `run_gate.py:19226`) and writes `lane-verdict` exactly as today
(`:531`), **after** the event and before nothing else — the retained container
is now the consumer's, and Run-Gate's own run is over. Resource accounting, the
stall watch, `save_container_logs` and the evidence paths are untouched.

Error paths keep removing: a failed `docker run` (`:19512`) and `--fresh`
(`:18971`). They are not the race and their containers belong to no PASS.

### 3.3 fleetd change

- `_run_lane_started` adds the flag after the existing pair
  (`executor_worker.py:2238`).
- **Refusal of an older Run-Gate is mechanical, before any work:** keep
  `_select_run_gate` (`:1719-1750`) but raise `_RG_VERSION_FLOOR` (`:61`) to the
  release that ships revision 78 **and** this flag, and additionally require
  the flag token in the selected binary's `--help` output; a missing token is
  `PREREQUISITE_MISSING` with the binary named, raised before the checkout is
  created (`_prerequisites` is called at `:3921`, after `_create_checkout` at
  `:3916-3918` — so the check moves before `_create_checkout`, which is a real
  code change and is listed in slice 3). A version string alone is a
  name-for-object check (§ anti-pattern 1); the `--help` token is the weaker
  of the two but it compares the shipped surface, and the floor compares the
  release identity; both are required.
- Nothing relaxes: `_inspect_container_binding` (`:3165-3210`), the exact-id
  comparison (`:3113`), the checkout mount (`:3116-3129`) and the label
  conjunction (`:3148-3158`) stay as they are. A retained container is
  inspected **while it exists**, so `answer is None` stays an ERROR
  (`:2516-2521`).
- Release duty: after the verdict the worker removes every retained container
  the existing label-scoped sweep already proves (`_ensure_job_containers_stopped`
  `:3007-3067`, `run-gate.job` check `:3038`, exact-id removal `:3051`) and
  `_teardown_containers` (`:3211-3247`) removes only `verified` bindings
  (`:3217`, exec skipped `:3215-3216`). No new removal authority is added.
- Exec (`mode = "exec"`) and host (`bare-host`) lanes are untouched: exec has no
  Run-Gate removal, host has no container; both keep their current rules
  (FD-069/FD-070 blockers).

### 3.4 Failure and recovery table

| event | Run-Gate | worker | charge |
|---|---|---|---|
| normal short lane | retains, writes verdict, prints disclosure | observes while present, PASS/FAIL as the verdict, then removes by label | released after removal |
| worker sees the line only after the lane ended | container still present (retained) | inspects, durably records, proceeds | released after removal |
| worker dies before observing | container retained and stopped | recovery reads the append-only event, re-inspects the retained container, removes by label (`recovery.py:242-345`) | stays charged until the sweep proves removal |
| worker dies after PASS but before removal | container retained | next `serve` tick of the same job removes by label | stays charged until then |
| Run-Gate killed mid-lane | container outlives its client, record names the dead pid (owner fields, `run_gate.py:18930-18980`) | this job never adopts it (different `run-gate.job`) | this job stays charged; the *lane's next invocation* reconciles the record |
| consumer never answers (no worker at all) | one stopped container per job, labelled | none | label query finds it (CONSUMERS.md `:3120-3128`) |
| failed `docker run` | removes as today (`:19512`) | ERROR (SPEC.md `:431-434`) | released with the ERROR result |
| exec / host lane | unchanged | unchanged | unchanged (FD-068/FD-069/FD-070) |

No wall-clock limit is added anywhere: retention is bounded by the consumer's
own teardown, and the charge is bounded by the existing label sweep, not by a
timer.

### 3.5 Tests that would prove the race closed (fake boundaries, deterministic)

The fake Docker asserts call sequences; none of these depend on elapsed time.

- **R1 (Run-Gate, positive):** with both flag sets, a lane whose fake container
  exits immediately produces: `lane-started(retain: true)` → `lane-verdict`,
  **no `rm -f` for that id**, record cleared, one disclosure line, exit code
  unchanged.
- **R2 (Run-Gate, negative/byte-identical):** without the flag the same fake
  records exactly today's sequence including `rm -f` at the `:18573` site, and
  the event line's key set is exactly the pre-change one. A second case pins
  that `--retain-lane-container` without `--event-file` is refused at parse
  time.
- **R3 (Run-Gate, composite):** a sequence whose member starts and exits
  immediately: the member's argv carries the flag, its forwarded event carries
  `retain: true`, and the member removes nothing.
- **R4 (Run-Gate, error paths):** failed `docker run` and `--fresh` still
  remove, and their events say `retain: false`.
- **R5 (fleetd, the closure proof):** a fake runner writes
  `lane-started(retain: true)` and a fake `docker inspect` answers the exact id
  **until the worker's own removal call**, then `None`. Assert: the
  observation is `verified`, the result verdict follows the `lane-verdict`
  event, and the removal call is the worker's (full id, `run-gate.job` label).
  The red-first control: run the same fake with `retain: false` and the
  container already gone at the first read — this must still be ERROR, which
  pins that the fix is the retention and not a relaxed check.
- **R6 (fleetd, version refusal):** a fake `run-gate` that prints a version
  below the new floor, and one above it whose `--help` lacks the flag: both
  refuse `PREREQUISITE_MISSING` naming the binary, **before** any checkout
  helper call (assert the helper fake was never invoked).
- **R7 (fleetd recovery):** a durable state whose event file is complete and
  whose retained container is stopped: the proof path returns the running set
  empty, the removal is by exact id after the `run-gate.job` label check, and
  the charge is released only after the sweep proves absence.
- **R8 (fleetd exec invariant):** an exec-mode job performs no removal request
  and its result is unchanged (`:3215-3216`, `:2458-2466`, `:3747-3753`).

### 3.6 Implementation slices (each one ~40 tool-turn run)

1. **RG-s1:** the flag, parse/refuse rules, the conditional at `:18573`, the
   disclosure line, `retain: false` on the two error paths; SPEC R-04d and
   CONSUMERS event text updated in the same change; R1/R2/R4.
2. **RG-s2:** the `retain` field in the event contract for every emitter
   (`:19004`, `:19491`, `:19536`, `:19842`, `:19872`, `:22833`, `:23202`) and
   the composite member forwarding (`:22100-22130`); R3; docs sync.
3. **FD-s3:** pass the flag (`:2238`), the floor/`--help` refusal and its
   placement before `_create_checkout` (`:3916-3921`), the closed shape check
   for `retain` (`:2853-2862`) so an old writer's line is read, and R6.
4. **FD-s4:** R5 (the closure proof), R7 (recovery/teardown of retained
   containers), R8 (exec invariant); CHANGES/SPEC/CONSUMERS for fleetd.
5. **Enablement (not this note's work):** the change that sets
   `executor_enabled = true` and adds `runner_user`, only after FD-068 is
   resolved, FD-067 closed, and the release carrying rG-s1..FD-s4 deployed on
   every host (`fleetd/docs/SPEC.md:428-436`).

Which released Run-Gate revision the design needs: **the release that ships
revision 78 (RG-329, `run_gate.py:20`, `CHANGES.md:11-23`) plus slices RG-s1/s2
in it.** Revision 78 is unreleased today: the newest release in `CHANGES.md` is
25.10.0 (`:29`) and its source end is `be24e4ec` (`:31`). Proposal: publish the
combined change as the next minor after 25.10.0 and set the fleetd floor to
that exact version; fleetd refuses anything below it with
`PREREQUISITE_MISSING` (`:1750`) before a checkout exists. (The exact version
number is a controller decision — open question Q2.)

## 4. FD-068 and the exec-mode gate

The ruling, verbatim:

> "FD-068: ruled into the exec-mode gate with FD-070 ONLY if the design note
> shows exec submissions are refused mechanically while it is open and a
> no-verdict end stays retained in every mode; otherwise it stays a common
> blocker. Write that into the note."

### 4.1 (i) Does anything today refuse an exec-mode submission mechanically?

**No.** The only mechanical refusal found is the host-wide switch, and it is a
global operator flag, not a per-mode decision:

- `agent_policy.py:248-250` reads `executor_enabled` (boolean, default false);
  `:233-236` is the closed key set — it contains `runner_user`,
  `executor_enabled`, `upload_collection_enabled`, the three checkout keys and
  `lane_log_max_bytes`, and **no per-mode key**. `:270-271` requires
  `runner_user` only when the executor is enabled.
- The executor refuses when the global switch is off:
  `executor.py:376` (`executor-disabled-by-agent-policy`) and
  `executor_worker.py:4426` (same string in the worker entry point).
- Nothing in `fleetd/src/fleetd/` refuses *mode* `exec`. A grep for `"exec"`
  over `executor_worker.py` finds mode handling only: `:840` (config validation
  accepts `host|exec|ephemeral`), `:1810-1820` (the exec prerequisite), `:2458`
  (cancel), `:3073/:3084-3090` (mode resolution), `:3215` (teardown skip),
  `:3376` (event requirement), `:3712/:3747` (retention). The
  `:1810-1817` check refuses when the persistent runner is **not running**
  (`PREREQUISITE_MISSING`) — a runtime prerequisite, not a refusal of exec
  mode, and it passes as soon as a runner exists.
- Documentation only, no code: `fleetd/docs/SPEC.md:433-434` and
  `fleetd/docs/CONSUMERS.md:193-194` say `mode = "exec"` "requires the live
  persistent-runner probe in FD-070". That is prose; nothing compares a fact
  to that requirement.

So the "refused mechanically while it is open" condition is **unmet**.

### 4.2 (ii) Does an end without a verdict proof retain checkout, containers and charge, in every mode?

**No — only `exec` retains; `ephemeral` and `host` release.**

- **exec — retained.** A cancel is refused (`executor_worker.py:2458-2466`,
  `exec-cancel-cannot-prove-runner-process-stopped`), and an end without
  exactly one correct `lane-verdict` is refused
  (`:3747-3753`, `exec-end-without-run-gate-verdict-cannot-prove-runner-process-stopped`);
  both write `state = "stopping"`, `retry_required = True` and loop
  (`:3751-3753`), so the checkout, the (running) runner and the charge are
  kept. An agent restart keeps it: `recovery.py:247` admits only
  `exec`/`ephemeral`, and `:270-273` demands exactly one verdict that is the
  last event, so an exec event file without it cannot be proved and stays
  retained. (FD-069's host-mode rule is the *other* reason recovery refuses,
  `:248`, `:306`.)
- **ephemeral — released.** With no verdict, `_bind_verdict` records
  `expected exactly one lane-verdict event, got N` (`:3379-3381`), the verdict
  becomes `ERROR` (`:3418-3422`), and `_finalize_lane` then runs
  `_teardown_containers` + `_ensure_job_containers_stopped(remove=True)`
  (`:3787-3788`), `_remove_checkout` (`:3790`) and `_publish_terminal`
  (`:3804`) — checkout removed, containers removed, charge released, with an
  ERROR result. That is the correct outcome for a verdict that is *wrong*, and
  it is exactly why it is not the *retention* FD-068 asks for.
- **host** — same path as ephemeral (`_remove_checkout` `:3790`,
  `_publish_terminal` `:3804`): released. Recovery cannot prove a host-mode
  observation at all (`recovery.py:306`, FD-069), so a *dead* worker's host
  job is retained — but that is the recovery path, not "an end without a
  verdict proof" in the live worker.

Only cancellation in `host`/`ephemeral` mode retains for one specific cause:
guard presence true with no callable `deregister`
(`:2477-2490` region, `thrashguard-deregister-unavailable`), and a failed TERM
(`:3723-3727`). Those are guard failures, not missing verdicts.

### 4.3 Classification

**FD-068 stays a common blocker** for FD-067: neither of its two conditions
holds today — nothing refuses an exec-mode submission mechanically (only the
global `executor_enabled` switch does), and a no-verdict end is released in
`ephemeral` and `host` while being retained only in `exec`, so "retained in
every mode" is false.

What would change that, as a proposal for the controller to decide (not
undertaken here):

- **FD-068-s1 (mechanical exec gate):** a closed key in `agent.toml`
  (for example `exec_mode_probe_ok`) that `agent_policy.py:233-236`,
  `:248-271` validates, and `executor.py:376`/`executor_worker.py:4426` require
  to be `true` before an exec-mode request is accepted — refused
  `PREREQUISITE_MISSING` naming FD-070, before a request record or an admission
  charge exists. This makes "refused while it is open" a comparison of facts
  rather than prose. A host-wide flag alone does not satisfy it.
- **FD-068-s2 (retention in every mode):** make the missing-verdict case
  retain in `ephemeral` and `host` as well, by separating the two causes
  `_bind_verdict` currently merges at `:3418-3422`: (a) verdict *contradicts* the
  anchored summary / process status → ERROR and release, as today; (b) no
  verdict event at all → `state = "stopping"`, `retry_required = True`, keep
  checkout/containers/charge, with the retained container available for the
  observations FD-067 needs. This is a fleetd behaviour change with its own
  review, and it interacts with FD-068's stop proof.
- **FD-068-s3:** the recovery proof (`recovery.py:242-345`) must then be
  extended to the same split, or recovery and the live worker disagree about
  the same state.

Deciding against s1/s2 keeps FD-068 a common blocker for both FD-067 and the
exec-mode gate with FD-070.

## 5. Open questions for the controller, and what was not verified

Each question carries the answer this note recommends.

- **Q1 — who removes a retained container?** *Recommend:* the worker, by full
  id after re-verifying `run-gate.job` (the path that already exists,
  `executor_worker.py:3007-3067`, `:3211-3247`). A host sweeper outside the job
  would be a new component with its own charge accounting.
- **Q2 — which Run-Gate release?** *Recommend:* the next minor after 25.10.0
  carrying revision 78 plus slices RG-s1/s2, with fleetd's
  `_RG_VERSION_FLOOR` (`executor_worker.py:61`) pinned to that explicit version
  (a controller decision taken at release time; the version number itself is
  not knowable now). Deploy it everywhere before the enablement change.
- **Q3 — new field on `lane-started`, or a separate `lane-retained` event?**
  *Recommend:* the field. A second event needs an ordering guarantee relative
  to `lane-verdict`, and the line shape is already closed
  (`:2853-2862`); one field is a smaller contract change.
- **Q4 — should ephemeral lanes retain always, or only under the flag?**
  *Recommend:* only under `--retain-lane-container`, so every existing lane
  (the whole estate) keeps today's byte-identical behaviour including its
  `rm -f`.
- **Q5 — FD-068-s2 (retain a no-verdict end in every mode):** *Recommend:*
  controller decision. If declined, FD-068 stays a common blocker and exec mode
  stays behind FD-070; nothing in this note assumes it is accepted.
- **Q6 — Run-Gate killed between the event and its own cleanup:** the container
  is retained with the *old* job label and the inflight record names a dead
  client (`run_gate.py:18930-18980`), so this job can neither adopt nor remove
  it. *Recommend:* accept and document; the lane's next invocation reconciles
  it (`resolve_inflight` `:18786`), and the alternative is the host sweeper
  Q1 rejects.

### Not verified in this note

- The exact released version that will carry revision 78 plus the new flag —
  revision 78 is unreleased today (`CHANGES.md:29-31` shows 25.10.0 as newest).
  Stated as a requirement, not as a fact.
- Whether `run-gate --help` actually prints the flag token in its installed
  form: argued from `run_gate.py:22206-22209` (a real `add_argument`), not run.
  `--help` is the weaker half of the FD-s3 gate; the version floor is the
  load-bearing one.
- `_wait_for_lane_containers` (`executor_worker.py:2943`) is reachable only from
  tests in this tree (`fleetd/tests/test_agent_executor.py:2453`,
  `:10456-10489`, `:11269-11284`); whether it is dead code in production is
  **unverified** — it also still requires a *running* container (`:2988-3004`),
  which the retention design would interact with if it were live.
- The interior of the xdist recheck / worker dispatch paths
  (`run_gate.py:14252`, `:23362`, `:23600`) was confirmed only as "the sink is
  suppressed or forward-only"; the removal inside them is assumed to be the
  ordinary container path (`:18573`) and was **not traced** end to end.
- The `promote_follower` removal (`:18698`) is reachable only when a follower
  outlives its owner; that this happens for a fleet-submitted lane is
  **unverified** (the fleet worker is the owner and waits on its own child).
- `thrashguard-deregister-unavailable` retention is cited from
  `executor_worker.py:~2477-2490` as an approximate region, alongside the exact
  sites `:3723-3727` (`stop_signal == "failed"`) and `:3725`.
- FD-069's trust claim (a same-uid host lane can rewrite the event file, so it
  could also forge `retain: true`) is taken from the backlog text and
  `executor_worker.py:2891-2896`; it was not exercised.
- No test, gate, Docker, or live probe was run: this is a design note only.
