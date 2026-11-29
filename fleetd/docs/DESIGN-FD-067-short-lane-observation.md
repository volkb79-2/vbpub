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
