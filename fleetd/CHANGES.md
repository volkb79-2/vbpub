# Changelog

All notable changes to this project are recorded here.

## [Unreleased]

### Added
- The one host-session procedure for the executor's first enablement on one test host (`docs/CONSUMERS.md` "First enablement of the executor on one test host (FD-097, FD-104, FD-109)"), and the rulings behind it in every enable list: the acceptance run counts as an enablement, so its presence record, its submitters check and its set-back come first and last; one named test host only; the key is false again at its end whatever the result, aborts included. The procedure states its preconditions (run-gate 25.11.0 or later with revision 78, a fleetd release newer than `fleetd-v0.2.0` carrying FD-s4 and FD-126, `CGROUP_PARENT_DEV_GATES`, `legacy_jobs_dir` and the facts config), the guard-presence check recorded false on thrashguard's own config path before the key goes true, every way a request can reach the executor with one read-only check each, the retain-and-removal and bundle-collection run, the terminal-before-set-back order and, after the set-back, the read-back that `submit` refuses with exit 2. FD-104's retention is accepted for that first enablement on that one host; the supported release path filed as FD-130 is required before enablement beyond one test host. The repository ships no agent submit client and no host unit for `fleetd-agent serve`, so both are named as gaps in the procedure instead of invented (FD-097, FD-104, FD-067, FD-109, FD-129).
- Tests: a start requested and never confirmed, driven through the real agent `submit` and a real `HostJobExecutor` against the real book: `launch` raising, `launch` answering an inactive scope, a wrong unit or pid 0, the confirmed `state.json` write failing before its rename, and an interrupt at the same point: five of them leave exit 70, `start_confirmed: false` with `start_error`, the admitted record and its charge listed, no terminal record, a `stopping` cancel that releases nothing (before any lane runs), no second launch, a worker `run()` of 70 with no result and the recovery reason `worker start was not confirmed`, while the interrupt at the same write point propagates the `KeyboardInterrupt` with the same handle filed; a confirmed write that fails after its rename lands the record, so the worker passes its start gate, completes the job and releases the charge while the caller was told the charge is retained (FD-104, FD-120). Tests only, no source change; no live host run (FD-097).
- Tests: a `submit` and `status` reply built from the state document of a job a real worker finished, and exit 70 from `status` and `cancel` of a `fleet-admission/1` record when no executor is configured. FD-096, partly: the end-to-end test server still serves a fixed six connections.
- Refuse, before any lane runner starts, a lane in `exec` or `host` mode, a lane whose mode cannot be determined and a request or checkout layout under which Run-Gate could resolve a different lane or mode; the refused job ends `failed` with verdict `ERROR` and its charge released. FD-068, FD-069 and FD-070 block only `exec` and `host` modes; keep `executor_enabled` false until FD-067 is closed, run-gate 25.11.0 is released and deployed, and a live retain and removal run on a host has passed (FD-097); check the start-requested-but-unconfirmed case first (FD-104); and check FD-109 as well (first enablement is allowed only on a host whose recorded `guard_present` is false, measured on thrashguard's own config path; with presence true or unknown a cancel, the log ceiling and the checkout ceiling cannot stop a running lane, so the executor must not be enabled there). The one exception to keeping the key false until FD-067 is closed and FD-097 has passed is the acceptance run on one named test host under `docs/CONSUMERS.md` "First enablement of the executor on one test host", whose key is false again at its end whatever the result and which closes FD-067 only by the release, the deploy and the close-out after it; enablement of a second host additionally needs FD-130's supported release path.
- Bound FD-074 `resume_job` attempts to 16 per pass while finding at most one examinable dead-worker job. Each pass still lists admitted and completed record names, reads readable admitted records without terminal records, and sorts and rotates the list; that work grows with history (FD-080).
- Recover at most one eligible dead-worker job per `serve` reconciliation tick, in rotating `job_id` order. Recovery proves the exact scope stopped, reads the configured event file with the worker's strict final reader, validates the last request-lane verdict and its exact container observations, and inspects only those IDs. A shared three-times-`query_timeout_s` budget applies before the scope query and each inspect; a job that exceeds it stays charged. Preterminal finalization resumes safely across interruptions; only durable terminal completion releases admission. Containers and checkouts stay on disk. Host-mode started lanes stay charged until FD-069 closes: recovery does not release them (FD-074 slice 1).
- Add the standard-library host lane executor and worker, one transient systemd scope per confirmed job, runner-user checkout operations, bundle verification, seed/collect archives, Run-Gate verdict binding and host-written `result.json`. The executor remains disabled unless the optional `executor_enabled = true` policy key is set.
- Add opt-in upload object collection through `upload_collection_enabled`; collection preserves durable job inputs, protects bundles through job completion, ignores executor/worker outputs beside a valid `request.json`, accounts for cap and disk-floor deficits, and refuses futile deletion. A delayed submit reports missing seed/dev/candidate inputs by name; a missing bundle needed for checkout fails with `CHECKOUT_FAILURE`. Re-uploads remain charged.
- Persist FD-061 executor result fields before releasing the admission charge; terminal status reads them after restart. An `archive-store` pack failure is recorded as failed collection detail and does not rewrite the lane verdict; it is not retried (FD-071).
- Bound combined lane stdout and stderr at `lane_log_max_bytes` (default 256 MiB); overflow, log write failure, or post-start drainer setup or bootstrap failure requests normal lane stop and binds terminal ERROR after stop proof. The drainer owns and closes the one captured stdout stream and duplicate log descriptor on every path. Exit status is recorded once, and the summary scan counts raw bytes fetched against its ceiling (FD-075).
- When collection is enabled, record the published group jobs at each bundle put and retain the bundle until a later same-group submit reaches terminal completion. The record reader supports the declared maximum job history and job id length; larger records keep the bundle (FD-076).
- Optionally measure each job checkout repeatedly in the root supervisor against configured `checkout_max_bytes` and/or `checkout_max_entries`, counting the checkout root's allocated blocks, and poll after each walk that the checkout name still identifies the held directory without following links. An exceeded ceiling, failed walk, or moved/replaced checkout publishes a `checkout-storage-*` reason, requests normal stop, and binds terminal ERROR with the lane exit status after stop proof; without stop proof the job remains stopping and charged. Cleanup removes a replacement directory at the checkout name and leaves the moved original on disk; for a non-directory replacement it unlinks only the entry without following it, leaving any symlink target untouched. Both ceilings are opt-in; this is detection, not a kernel quota, and the identity check is polling. `checkout_scan_interval_s` defaults to 30 and the monitor waits for the greater of that interval and nine walk durations. Remove job checkouts with a link-safe helper that does not apply the generic tree bounds. FD-079 tracks runner-user writes outside the checkout.

### Changed
- The one-host enablement procedure now does every submitter and host check BEFORE the enable edit, and after the edit no failure ends in "stop": each goes to step f and then step g. The submitters check lists every login account with `sshd -T -C`, prints every named key and principals file whole, lists uid 0 accounts, the sudo configuration and `ps` for `fleetd-agent`, and covers `serve --listen-fd` as a second transport; `getent group <the policy's admission label>` is gone, because that label is not a Unix group. The procedure sets and restores `upload_collection_enabled` and `policy.max_upload_store_bytes`, names the `serve` launch with its `CGROUP_PARENT_DEV_GATES` and `PATH`, makes every submitted job terminal before set-back (a cancel, then a bound of 10 minutes and never less than three `lease_reconcile_interval_s`), and reads the set-back back only after the `ps` check shows one unwired `serve`. A non-terminal job keeps its whole admission charge and blocks the collection of every `in.bundle` of its group (FD-130). FD-104 and FD-105 are named in the preconditions as checks no live host run has shown, and FD-132 asks for the decision whether the host session also does one live cancel. Documents only (FD-129).
- The one-host enablement procedure is corrected after the 2026-12-01 re-check: the `sshd -T -C` key pattern is on one line (it was split inside single quotes, so GNU grep refused it and four keys could never match); d.1 and d.3 print the whole `[[identities]]` tables as root instead of the `transport` lines, so each peer row's `uid` and `gid` are judgeable; d.3 states that the driver runs as root and needs a named uid 0 peer row per d.3, and that any `chgrp` or `chmod` of the socket is a host change recorded and added to the d.1 check; e records `policy.max_upload_store_bytes` at its start and lowers it only after the e.2 job and every job of the group are `completed`, because it is read on every `put`; e.2 no longer requires its `put in.bundle` while no job of the group exists (the bundle's record lists the jobs that predate the put, and a later terminal job makes it collectable), names both store directories (`uploads/` and `.upload-submissions/`) and warns that other groups' unreferenced uploads and e.1's own bundle can be collected once its job is terminal; g.1 separates `agent.toml`'s next-start read from `facts.toml`'s per-`put` read; g.3 says dead-worker recovery stops for good rather than pausing, and the launch's `PATH` is the full one including the directory that holds run-gate; d.4 sends a post-launch failure to step f and then step g; the FD-130 record field is `charged_bytes` and a never-confirmed start has no unit remaining once the worker exits; FD-109's orphan paragraph is FD-105's cancel path; FD-100 and FD-105 stay required before `executor_enabled = true` and no ruling excepts them, with the host-session decision left to the main controller with the operator and FD-132 recording the live-cancel part. Documents only (FD-129, FD-130).
- A successful `submit`, `status` or `cancel` reply no longer carries the whole job state document: it carries the agent envelope and a closed list of job fields, each copied only under its expected type and bounded in size (strings 512 or 1024 encoded bytes, numbers at most 2^53 in magnitude), with null values omitted. Fields such as `checkout`, `event_file`, `scope`, `container`, `container_bindings`, `lane_event_observations`, `start_error` and `length` are no longer answered. The fields are listed in `docs/SPEC.md` and `docs/CONSUMERS.md`. FD-093, FD-095.
- The executor requires run-gate 25.11.0 or later, probes the bare `--retain-lane-container` refusal before creating a checkout, and
  passes the flag with every lane (FD-067 slice 2). Enabling the executor needs run-gate 25.11.0 or later released and deployed, and
  slice FD-s4, and a live agent, worker and Run-Gate run on a host that shows a retained lane container being removed
  (FD-097); the one exception is the acceptance run on one named test host under the procedure in `docs/CONSUMERS.md`,
  whose key is false again at its end whatever the result, and no second host is enabled that way;
  check the start-requested-but-unconfirmed case first (FD-104), and
  check FD-109 as well: first enablement is allowed only on a host whose recorded `guard_present` is false, measured on
  thrashguard's own config path (see the guard-presence section in `docs/CONSUMERS.md`)
  (main controller ruling 2026-12-01); with presence true or unknown a cancel, the log ceiling and the checkout
  ceiling cannot stop a running lane, and the executor must not be enabled there. After a cancel, finalization defers
  and the charge stays held while that worker lives; after a ceiling stop alone the lane runs to its own end and
  the job then finalizes as ERROR and releases the charge (test-proven by
  `tests/test_agent_executor.py::test_a_really_admitted_job_stopped_at_a_ceiling_completes_as_error`,
which runs the
  real worker `run()` against the real `AdmissionBook` for guard presence unknown and, as its second case, true, with
  the production wiring (no thrashguard client, so no deregister and no TERM in either case), and by
  `::test_finalize_lane_without_a_cancel_ignores_guard_presence`, a unit-level test that stubs publication and so
  proves the finalization, not the release; FD-129 F3); a cancel before the lane starts completes and releases
  the charge; and a deferred worker that dies releases the charge through recovery, which reads no guard fact.
  The live worker removes stopped
  job-labelled containers by exact id before it releases the charge (FD-067 slice 3:
  tests and docs only, no code change); a fleetd that includes slice FD-s4 removes the stopped retained containers its dead
  job's event file names, after the §3.4 container proof and before it releases the charge, and keeps the job blocked when any
  proof fails (FD-067 slice 4).
- The executor's Run-Gate event reader tolerates the four `lane-started` key sets of FD-067 slice 1: the required fields alone, with `reason`, with `retain`, or with both. `retain`, when present, must be a real boolean (null and non-booleans are refused as invalid lane-started fields) and is validated only; nothing acts on its value and no released Run-Gate writes it. Every other key set is still refused as an unexpected lane-started shape. This is consumer tolerance ahead of the emitter, so an old fleetd never sees the field.
- Conditionally wire `fleetd-agent` to the executor only when `executor_enabled = true`; an absent key means false, and a non-boolean refuses policy loading. `runner_user` is required only when the executor is enabled; when present while disabled it is name-checked but not looked up. Keep the key false until FD-067 is closed, Run-Gate revision 78 is released and deployed, and a live retain and removal run on a host has passed (FD-097); the one exception is the acceptance run on one named test host under the procedure in `docs/CONSUMERS.md`, whose key is false again at its end; FD-104 must be checked, and FD-104's retention is accepted for that first enablement on that one host, with the supported release path of FD-130 required before enablement beyond one test host; check FD-109 as well: first enablement is allowed only on a host whose recorded `guard_present` is false, measured on thrashguard's own config path (see the guard-presence section in `docs/CONSUMERS.md`); with presence true or unknown a cancel, the log ceiling and the checkout ceiling cannot stop a running lane, and the executor must not be enabled there. `exec` and `host` lanes are refused. With the key false, submit refuses with exit 2 before request record or charge, while status and cancel of an admitted job answer exit 70 (executor unavailable). C3b-1 does not install or enable host services. The worker records and inspects lane-started containers as events arrive, and confirms its scope and exact-label containers before collection or release. Cancellation refuses with a named deferral when guard presence is true or unknown and no merged `deregister` callable is available.

### Fixed
- `guard_present` is a three-valued fact and only a proven "does not exist" records absence. A `stat` that fails (permission denied, any other `OSError` such as `ENOTDIR`), a path that exists but is not a regular file, a symbolic link whose target is missing, a path below such a link, and a path below a dangling parent symbolic link now record **unknown** (`{"v": null, "reason": "guard configuration presence is unknown (<the failure>)"}`) with `guard.frozen_units` reason `guard-presence-unknown: ...`, instead of `false` with `thrashguard-absent`; a `stat` reporting `FileNotFoundError` below existing directories and below a parent link whose target directory exists still records false, and a regular file whose content cannot be read or parsed still records true. The predecessor answered `False` for a `stat` failing with `EACCES` on Python 3.14 and raised on Python 3.11 to 3.13, so an installed but uncheckable guard configuration read as absent on Python 3.14. Symbolic links are followed to the final target, as `os.stat` does, not once. Facts collection never raises because of the guard path (`fleetd/src/fleetd/facts.py:909-954`, FD-126). Tests: three injected-fault cases (`test_guard_stat_permission_denied_records_unknown_not_absent`, `test_guard_stat_other_oserror_records_unknown_not_absent`, `test_guard_symlink_whose_target_cannot_be_checked_records_unknown_not_absent`, which patch `os.lstat`/`os.stat`), three real filesystem states (`test_guard_path_below_a_non_directory_records_unknown_not_absent`, `test_guard_path_that_is_a_directory_records_unknown_not_absent`, `test_guard_path_dangling_symlink_records_unknown_not_absent`), plus `test_guard_path_below_a_dangling_parent_symlink_records_unknown_not_absent` (the red commit `d9dd92b1a`, fixed in `586856cf0`), `test_guard_path_below_a_parent_symlink_to_existing_directory_stays_absent`, `test_guard_symlink_to_regular_file_records_present` and the never-red `test_guard_regular_file_with_unreadable_content_is_still_present`. Every consumer already refuses on unknown except the start record: admission (`admission.py:402-408`, now covered by `test_unknown_guard_presence_refuses_admission`), the worker's cancel and both ceiling stops (`executor_worker.py:2584-2626`, `:4029-4050`) refuse, while the executor's start record (`executor.py:415-439`) keeps `present: null` and starts the job. `[paths] guard_config` is not necessarily the file thrashguard reads (`/etc/thrashguard/thrashguard.toml`, `thrashguard/src/config.rs:32`), so a false counts for the enable check only on that path (FD-126 H2, FD-127). No live host run has confirmed the new value on a host whose guard config cannot be checked.
- A really admitted job now completes through the real `AdmissionBook`, so the worker finishes with the terminal record and releases the admission charge instead of looping with state `stopping` and the charge held. `_complete_admission` builds the book with a real `clock` and `waiter` (`executor_worker.py:3896`) and passes `complete` exactly the seven `TERMINAL_RESULT_FIELDS`, not the lane path's eight keys. Tests run a job admitted through the real book, whose real job lock the worker holds, from `run()` to the durable terminal record: a finished lane (PASS, and a binding failure with its reasons), a refusal before the lane starts, a setup failure before the lane starts, and a cancellation with guard presence false. These run-level cases start a `host`-mode lane, which the production worker refuses, and, since `58d108fef`, an `ephemeral` lane, the only mode production runs (`_DEFAULT_LANE_MODES`, `:73`). Each leaves the terminal record with exactly the seven result fields, removes the admitted record and its charge, publishes `result.json`, and sets the job state to `done`, `failed` or `cancelled`. A terminal write that fails keeps the charge and the job lock with a visible reason, writes no terminal record and completes exactly once when the write succeeds; a cancel and a recovery pass release nothing while the worker holds the job lock, for a job whose durable start marker is still `false`, held by the constructed worker object only (that test never starts `run()` or the job thread); and a second completion after the terminal record refuses (the inherited live lock is gone) and changes nothing. Once the book has taken the job's handle, the descriptor number is never reused: the worker marks the completion unconfirmed and records the failure. A normal return of `book.complete` needs no readback, because the book wrote its durable terminal record before it closed the handle; only when the call raises after it closed the handle does the worker read that job's own terminal record back — at once for an ordinary exception, on the next retry after an interrupt (re-raised first), and again on every later retry until it reads — which is how a single failed readback or an interrupt from the book's close still ends in a published terminal result, a pre-lane job possibly with the wrong state and reason (FD-116). A publication that keeps failing after the durable terminal record keeps the recorded state, reason and exit code untouched; a deferral that `_note_deferred_finalization` or `_save_post_start_retry` reports after completion is logged once per distinct reason to `job.log`, and a final state save that keeps failing is not logged (FD-117, FD-105). No live host run happened (FD-097).
- A job state document larger than the 64 KiB frame cap no longer turns a `submit`, `status` or `cancel` reply into the exit-3 error frame with no job data: the bounded reply fields stay under the cap. FD-093.
- `status` and `cancel` of an admitted job whose executor job directory does not exist now exit 75 with a reason saying the directory does not exist and whether the job started is unknown, instead of exit 2 "is not private". A symlinked, non-directory, non-private or uninspectable job directory still exits 2. For a job directory without `state.json`, `status` still exits 75; `cancel`, which exited 2, now exits 75 and says the durable state record is missing. FD-094 is closed with FD-100: an admitted job whose start was never requested now gets its own reason, distinct from the missing directory and the tampered record.
- `cancel` releases the admission charge of an admitted job whose executor start was never requested, and answers 75 with the reason saying so; `status` and a repeated submit answer 75 with a reason naming the same condition, without reading executor state. The condition needs a durable `start_requested` of exactly `false` and no live holder of the job lock, and cancel re-reads both under `jobs/<job_id>/submit.lock`, the lock every start path holds, so a submit that starts the job first wins and cancel behaves as before. The released job leaves a durable terminal record, so its id reads `completed` and never starts. This is the only release of a job's charge an agent verb makes. A marker of `true`, an absent marker or a non-boolean one is retained, and recovery retains a never-requested job without `state.json`; the requested-but-unconfirmed case is FD-104. FD-100, which also gives FD-094's never-started case its own reason.
- A repeated submit of an admitted job with no `state.json` now answers 75 `executor has no state for job '<id>'`, as `status` and `cancel` do, instead of the 70 that named the idempotent path. FD-099.
- A failed `fstat` or read of an opened `state.json` answers 75 `cannot read executor state record: ...` through `status`, `cancel` and a repeated submit, instead of escaping as an unexpected agent failure. FD-102.
- `status` no longer answers "never requested" from a record it read before the job-lock check: once the flock shows nothing is running, it re-reads the durable record and gives that answer only while the record is still admitted with `start_requested` exactly `false`; a record that finished in those two reads answers its completed state, and any other record takes the ordinary path. Nothing is released by this re-read. FD-100 (review L5).
- The never-requested documents now match the code: a missing job directory exits 75, a repeated submit never answers the missing-directory row because the submit lock recreates the directory, the release and the repeated-submit answer need a private job directory and `submit.lock` (otherwise exit 2 while `status` still answers 75; a symlinked `submit.lock`, a directory in its place, or a job path (or the `jobs` path) that is not a directory exits 70 because the open or the directory creation fails), the sentence about the one release is narrowed to a job's charge, and a failed marker write in a running agent is named as a way into the never-requested state. FD-100 (review M1, L1-L4).
- An `extra_argv` holding the element `--` is refused with exit 2 before any request record or admission charge, even when the host allow-lists it, and the worker refuses a stored request holding it before the lane starts. Run-Gate would have read the `--event-file` and `--job-id` options appended after it as lane arguments. FD-088 and FD-085, the `--` part.
- A success reply to `submit`, `status` or `cancel` no longer loses the agent envelope: the job state document it answers with carries `"schema": "fleet-host-job-state/1"`, and that value overwrote the reply's `fleet-host-agent/1` schema, so `AgentClient` refused every reply with "host response schema mismatch" and no caller could use these verbs against a real executor. The agent's own `schema` and `agent_version` now always win over the reply fields, so the job state appears under the agent envelope and the client accepts it; no refusal, charge or disabled-executor behaviour changes. FD-092.
- A really admitted job is no longer refused as "not an admitted job": status and cancel accepted only `fleet-admission-job/1` while the admission book writes `fleet-admission/1`, so a caller that admitted a job through the book got exit 2 from both. The book now writes a module constant it shares with both readers, which accept both names; cancel still records stop intent only and releases no charge itself (FD-100 later adds the one release: a never-requested job's charge). FD-089.
- A new admission or lease record write that fails with an OSError, TypeError or ValueError before the rename no longer unlinks or fsyncs the target path, so a record that was already there stays byte-identical; a failure after the rename keeps its existing rollback. FD-055 (a).
- At wait expiry, a queued waiter that finds a record for its own request returns it as existing, with no handle, instead of reporting "never started"; a record with a different digest is refused. Admission while the waiter is still waiting is unchanged. FD-055 (b), partly.
- `_select_run_gate` now tries the next candidate when the `--version` query fails through the real runner: an `AdmissionError` caused by an `OSError`, `subprocess.SubprocessError` or `DockerInspectionError` is recorded as that binary's rejection, so the fallback is reachable and an unusable set of candidates reports `PREREQUISITE_MISSING`. An `AdmissionError` with any other cause still passes through. FD-084.

### Known issues (open; check for FD-109 before executor enablement)
- FD-109: a cancel does not stop a running lane and its finalization defers, because the worker has no deregister client. First enablement of the executor is allowed only on a host whose recorded guard presence is false, measured on thrashguard's own config path (see the guard-presence section in `docs/CONSUMERS.md`); with presence true or unknown, a cancel, the lane's log ceiling and its checkout ceiling cannot stop a running lane (`_request_worker_stop`, `executor_worker.py:2584-2626`) and the executor must not be enabled there. After a cancel, finalization defers and the charge stays held while that worker lives; after a ceiling stop alone, the lane runs to its own end, the job finalizes as ERROR from the recorded lane error and releases the charge; a cancel before the lane starts completes and releases the charge for any presence value; and if the deferred worker dies, recovery completes the job as ERROR and releases the charge after its scope and container proofs (`recovery.py:177-250`), which read no guard fact. Presence is the value `HostJobExecutor.start` wrote into the job's `state.json` before the worker started (`executor.py:415-439`), so a later host change does not reach a running job. FD-109 stays OPEN for the true and unknown cases. `_worker_main` passes no `thrashguard_client` (`executor_worker.py:4731`), so `_request_worker_stop` records `cancel_refused` without sending TERM when guard presence is `true` with no `deregister` callable, or is neither `true` nor `false`; the lane runs to its own end and the cancelled lane then defers in `_finalize_lane` (`:4029-4050`). Nothing in fleetd enforces the enable rule: no code refuses `start` or admission on a presence that is not false (FD-127). No deregister client exists: nothing in the repository registers a lane, no durable record holds a registration id, the current thrashguard cut thaws nothing and refuses `enforce`, and nothing installed gives the runner user access to the registrant socket. FD-109 is named by every enable list above.
- Not named by any enable list, so filed rather than blocking: FD-110, FD-111 and FD-112 are filed: a permanent completion refusal is retried for ever, a second completion silently drops different result details, and nothing finishes `result.json` after a worker death between the terminal record and the rename. FD-120 and FD-121 are filed beside them and are not named by any enable list either: a start whose confirmed record landed answers exit 70 "charge retained" while the worker can complete and release the job, and a failure before the executor's first `state.json` write leaves a charged job whose cause is visible only in the submit reply and which no verb releases. The main controller ruled on 2026-12-01 that neither of them blocks first enablement; both stay open with their priority, and FD-104 stays OPEN. FD-123 and FD-124 are filed with this series' re-check: the start gate's interruption settle is not replaced on the new test workers, and the recovery pass's outcomes are discarded and never logged. FD-127 and FD-128 are filed with the FD-109 series review: ruling D is enforced by documents only, so nothing refuses a start or an admission on a presence that is not false (FD-127); and the start-time guard record keeps only `not-collected` when the collection failed, no verb shows the `guard` block, the call has no time bound, and a FIFO at the configured path can hang the content read (FD-128). FD-129 is filed with the FD-109 series re-check: the remaining wording and test follow-ups of that document review, F3 to F9, one bullet each in the entry.

<!-- cmru: release history -->

## [0.2.0] - 2026-11-27
<!-- cmru: generated -->
<!-- cmru: source-end=eb6517dfd90c67866a74f2bb2fb172bcd37f0614 -->

### Added
- feat(fleetd): queue host admission and account leases (3140d540b)
- feat(fleetd): persist host admission charges (99d054d18)
- feat(fleetd): add host admission capacity primitives (8bdb852a5)
- feat(fleetd): consume host-facts/2 (a6a248f11)
- feat(fleetd): collect host-facts/2 (16add8a0d)
- feat(fleetd): validate host-facts/2 (a4c95defe)

### Fixed
- fix(fleetd): refuse a FIFO reservation record and supervise two upload tests (656578637)
- fix(fleetd): close C2 r2 H-1, M-1, M-2 and M-3, plus L-1, L-2, L-4, L-7 (controller fix-forward) (439cab41f)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(fleetd): persist re-clamped waiter priority (68ef2a523)
- fix(fleetd): close C1 r2 findings (CLI refusal wording, memory.min collection stated, job wrappers walked) (fd25db593)

### Changed
- refactor(fleetd): move unbound lease cleanup into one method (b04b2182b)
- Preserve orphan upload recovery scan errors (e1d8392cd)
- Cover upload recovery failure branches (c4e890ec2)
- Raise concurrent test watchdogs to 60 seconds (88b68c5a2)
- Recover upload reservations from stable owner locks (18dccb5d6)
- Keep full upload size reserved through commit (1c6449b19)
- Remove no-op lease cleanup branch (57e934a07)
- Expire unbound lease grants (8a643ad2a)
- Bound assay progress counting (1cf5928dc)
- Define nested agent response errors (b3152e5f2)
- Refuse lease records at job status and cancel (176e309e3)
- Replay terminal submits from durable records (c412669b2)
- Wake and drain active serve_once on close (3489b4676)
- Keep client descriptors worker-owned on shutdown (0f514df53)
- Bound aggregate host upload storage (c4f8248d3)
- Cover agent server lifecycle failures (405a028fd)
- Cover agent protocol validation branches (3b100022f)
- Cover agent policy validation failures (30e4ec97f)
- Fix agent entry error mapping (8029e7d35)
- Cover agent client protocol failures (960414500)
- Cover agent verb failure paths (400781602)
- Cover agent admission failure paths (adb5a957b)
- Cover hostside validation failures (949409d91)
- Cover agent capacity fact failures (8a62d5051)
- Cover host agent hardening edge cases (a130f0b43)
- Document fleetd pressure freeze policy (2d99b2209)
- Fix round-one host agent protocol findings (f86e5289d)
- Bound host agent connections and writes (f7e258926)
- Serialize same-job submit transactions (4aadf3526)
- Reconcile host agent leases safely (4814aecf0)
- Preserve nullable host-facts v2 policy keys (849fc6ef4)
- Design PSI-aware fleetd admission (fe97c80c1)
- Add fleetd host agent protocol and entry point (2b29d9c6e)
- Wire fleetd host admission (9b3a9dd46)
- Implement fleetd host filesystem verbs (369684af2)
- Add fleetd agent protocol validation (1faa41b92)
- Add host admission facts projection (6ee5d5952)
- Make campaign lock test exit without signals (1f7299435)
- Document admission review rulings and follow-ups (2f8b78336)
- Fix admission recovery and cover decision paths (97737d0c3)
- Fix admission queue and recovery findings (7e7c19c12)
- fleetd: align host-facts/2 documentation (2ceb183cf)
- fleetd: enforce nested host-facts reasons (0d6025952)
- fleetd: fix host-facts/2 round-one gate failures (1cf25a9bc)

### Documentation
- docs(fleetd): specify admission core and hostobs freeze facts (9562309b6)
- docs(fleetd): document host-facts/2 package (d05d33d21)

### Testing
- test(fleetd): expect the error object from the shipped CLI and wait for the lease worker before its outcome (b14f25113)
- test(fleetd): cover the passed-through capacity refusal and a wait that expires before any decision (c24b7418f)
- test(fleetd): reproduce C2 r2 H-1, M-1, M-3 and L-4 (expected to fail before the fix) (10ec1211c)
- test(fleetd): restore the killed-lock-holder test beside the signal-free variant (controller fix-forward) (c0b1cb67d)

<!-- cmru: pending release notes begin -->
### Added
- Add descriptor-safe, two-pass legacy-job listing with stable name-derived IDs and an entry ceiling; add exact Docker object and full-ID container identity inspectors with fixed argv/environment, capped output, and bounded output collection and reaping after synchronous process creation; wire them into `fleetd-agent` and require `agent.toml.legacy_jobs_dir`. The executor remains separate work. Process creation cannot be cancelled; see FD-066.
- Before C3b-2a wired these providers, `fleetd-agent` supplied no legacy-job or Docker inspector providers, so submit and lease refused on every host. No recovery or state-migration path was needed for those refused operations; this package does not add one.
- Add the standard-library host-agent protocol, closed policy validation, bounded framing, socket and forced-command server, local version-checking client, and `fleetd-agent` entry point. C3a does not ship the C3b executor or the C3c service installation.
- Wire `probe`, `facts`, `have`, `put`, `fetch`, `progress`, `submit`, `status`, `cancel`, and controller-local `lease` to host-owned state and the C2 admission book. Without an injected executor, submit refuses before admission or a durable `request.json` write.
- Bound capacity, legacy-list and object-inspector callbacks made under `queue.lock` with required `agent.toml.query_timeout_s`; apply the same timeout to every callback, mapping timeouts to 75 or `ERROR`.
- Add the stdlib host admission book for capacity fit, durable charges, executor and waiter flock liveness, priority queueing, aged reservations, legacy RAM/core charges, warm-sample decisions, and lease accounting.
- Persist terminal job group/digest records before releasing completed charges; the host agent package C owns terminal retention.
- Collect, validate and consume `host-facts/2` with explicit null reasons, load, gate-slice, disk, guard and policy facts; `fleet facts validate` retains `/1` for one migration release.
- Document the new facts and optional host policy keys without changing planner placement decisions; close FD-049's guard fact reshape.
- Require `aging_s`, `legacy_charge_bytes`, and `legacy_planned_cores` in every `host-facts/2` policy object; unconfigured values are null with a reason.
- Reconcile pending and bound lease records at startup and at required `agent.toml.lease_reconcile_interval_s`; pre-bind disconnect tombstones before exact-name inspection, and only confirmed absence releases the charge.
- Serialize same-job submit write, admission, cleanup and start transactions with a private per-job flock; status and cancel do not take that lock.
- Require positive `agent.toml.max_connections`; refuse excess ordinary connections with exit 3, release a granted lease from the ordinary count, and bound response write-idle time without limiting total transfer time.
- Require positive `agent.toml.lease_bind_timeout_s`; expire an incomplete or trickled bind frame on an absolute monotonic deadline and reconcile its tombstone before replying (FD-060).
- Require EOF after one ordinary request frame (after the declared body for `put`); clients half-close before dispatch, while lease keeps its write side open through bind and container life.
- Convert JSON parser depth and integer-digit failures to protocol errors, type-check closed enum fields, and keep their exit codes on the wire.
- Open lane declarations and progress streams through trusted directory descriptors without following any path component; cap progress ranges and client response bodies at 8 MiB.
- Return terminal status only from its durable completion record and refuse cancel of completed jobs. C3b owns executor-backed terminal details (FD-061).
- Advertise `lease` only when object, legacy-job and container-identity inspectors are configured; C3b-2a wires those providers from `agent.toml.legacy_jobs_dir`, so the shipped C3a CLI does not advertise it.
- Keep each upload's full declared size reserved through durable commit or partial removal; bytes buffered or written do not lower the upload filesystem disk-floor charge. Publish reservation records atomically under a stable owner lock and reclaim torn records only after confirming the owner is absent. FD-062 adds opt-in collection for new puts that exceed the store cap; a floor-only breach still refuses without collection.
- Bound Assay progress candidate counting to the opened file's 8 MiB snapshot; larger files return `done: null` with a reason, and incremental counting remains FD-063.

### Fixed
- Import the admission exception handled by `fleetd-agent`, so startup admission failures return their specified exit code instead of raising `NameError`.
- Keep ordinary client socket descriptors worker-owned during shutdown; the server shuts them down to wake workers but does not close a descriptor still in use.
- Wake an active synchronous `serve_once` during shutdown and let it close its listener descriptors after leaving the wait.
- Replay terminal submits from the durable completion record, matching `status` without consulting executor memory.
- Refuse lease records at the job `status` and `cancel` boundary before they can reach executor methods.
- Separate error envelopes from successful status data with the nested `error` object, including on held lease connections.
- Close FD-060 by applying the required absolute bind-frame deadline and pre-bind tombstone reconciliation on expiry.

### Changed
- Assign prerequisite-missing exit code 79 (moved from 76); 73 is reserved by fleetd's runner. Map preflight exit 4 to refusal 2. In `/1`, refuse non-null `resources.cpu_set` with 2, reserved like `shard`.
- The first aged waiter in queue order holds the reservation, fitting or not: nothing else is admitted before it except a strictly higher-priority merge gate. An expired wait names its last refusal, a raising capacity provider refuses with 75, and only the terminal record of a still-active job is read during admission. Lease reconciliation changes a record only on confirmed absence; explicit revoke tombstones while retaining its charge.
- Continue queue-order scanning after the aged reservation holder so a later-polled merge gate cannot pass an earlier fitting merge gate (FD-058).
- `fleet facts collect` emits `host-facts/2` only.
- The planner reads `/2` `cpu.online` and `memory.total_bytes`, and refuses `/1`; legacy `/1` `cpu.for_lanes` and `memory.for_lanes_bytes` are therefore accepted only by `fleet facts validate` during the migration release and no longer affect placement.
- The collector reads the parent control-plane slice's `memory.min` again and reports it as `control_plane.memory_min_bytes`; the planner ignores it.
<!-- cmru: pending release notes end -->

## [0.1.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=71adc3ab141df54e7e88d6b6638c981e2d800908 -->

### Added
- feat(fleetd): the default R2 producers — scope, sizing, measurement, merge check (d8e9cb325)
- feat(fleetd): complete the cli-extended adoption (surface, skills, docs, release edge) (843628ed9)
- feat(fleetd): register the fleet CLI on cli-extended (dependency boundary + grammar) (db286757e)
- feat(fleetd): add named-job campaign client (61feb2224)
- feat(fleetd): add deterministic RAM-first planner (4dabc733e)
- feat(fleetd): collect rooted host facts (7c07ddd70)
- feat(fleetd): add strict versioned contracts (adee9c10c)
- feat(fleetd): scaffold the stdlib campaign planner project (0ac933d68)

### Fixed
- fix(fleetd): returned-duplicate stop only touches jobs that were lost (P-fd-01 r2 A) (37dda0ab6)
- fix(fleetd): end the unreachable episode on an ERROR answer and decide the error episode once per tick (WP2b B1, B2) (28c91bbda)
- fix(fleetd): validate the cost fields before dividing and cross-check them in the measurement validator (WP3b review 3, 4) (0eed38192)
- fix(fleetd): re-plan the placeable candidates and defer only the unplaceable ones (FD-017) (4157958d3)
- fix(fleetd): widen the first stall window of a host without a comparable speed reference (FD-025) (3fc04670b)
- fix(fleetd): age a host that stays in ERROR and warn at 1800 s, never lose or re-queue it (FD-026) (18c8b30dc)
- fix(fleetd): reserve a share of the rolling slice for the never-judged remainder and report every deferred changed file (FD-038) (a6beb0b5a)
- fix(fleetd): start the host-loss clock at the first failed probe, report a timeout as SLOW (FD-020) (cb7a00b33)
- fix(fleetd): size R2 shard budgets from the per-candidate mean and a measured tail margin (FD-031) (63568d5d3)
- fix(fleetd): settle a job for probing only from its EXIT row; tests no longer need the checkout's hx.sh (WP1b) (1243f4f71)
- fix(fleetd): defer new batch starts on a host above the PSI threshold (FD-022) (7411617f3)
- fix(fleetd): name the hx wrapper with --hx or FLEETD_HX; refuse cleanly when installed (FD-023) (3258259fa)
- fix(fleetd): the probe no longer grows with the batch count (FD-014) (729b3671e)
- fix(fleetd): review fixes for the cli-extended adoption (entry guard, skill accuracy, CHANGES honesty) (47403a8a0)
- fix(fleetd): derive --state-dir at run time instead of baking a home into the surface (f07f51d6d)
- fix(fleetd): run the campaign-contract lane in the review plugin's partial mode (6f893059d)
- fix(fleetd): never fail a batch that never started (aa1adb69c)
- fix(fleetd): preserve progress probes within argv budget (40b9ad5c7)
- fix(fleetd): make campaign supervision progress-aware (9197fbce0)
- fix(fleetd): restore start clocks on a refused start; test the lock under real contention (8f654f22b)
- fix(fleetd): never contact refused hosts, refuse unsynced checkouts, lock state (68b828e73)
- fix(fleetd): align campaigns with runner layout and restart recovery (1016c9651)
- fix(fleetd): require full job digests and close recovery edges (2663be716)
- fix(fleetd): harden campaign recovery and collection (fc97b40f2)
- fix(fleetd): complete superseded-job scheduling (c806981e3)
- fix(fleetd): correct campaign starts and pin execution output (8883089d2)
- fix(fleetd): apply the control-plane reserve default (41d78c66b)
- fix(fleetd): declare the monorepo's unsafe-symlink omissions in assay.toml (587d10c0e)
- fix(fleetd): clarify selected-run closeout and exercise commands (ee81ac47d)
- fix(fleetd): clarify manual plans and empty ETA reference (d0cb1744b)
- fix(fleetd): unpack role validation and keep config oracle current (5de289adf)
- fix(fleetd): trust host role and eligible ETA inputs (2a49f23ee)
- fix(fleetd): track ignored fixtures, refuse oversized input, correct demand docs (9abd51d66)
- fix(fleetd): correct planner demand parsing and oracles (ff9220c0a)
- fix(fleetd): preserve unavailable cgroup facts (58f524447)
- fix(fleetd): validate collector failure states (dbfa1bca2)
- fix(fleetd): correct contract edge-case oracles (5ed5798c9)

### Changed
- P-fd-02: remove fleet-owned merge and guard surfaces (e56e281b9)
- Separate returned duplicate pending state from loss requeue (0ae83d029)
- File remaining hostside review findings (ca3fea82c)
- Keep returned duplicate handling pending until stopped (cc4c87fa5)
- Exercise the full shipped probe answer and restore group checks (31c330658)
- Harden hostside readers against non-string candidate ids (815dd3b3e)
- fleetd: document shared host-side evidence (cc22a68e6)
- fleetd: share hostside probe and fix campaign evidence (6226a08a1)
- fleetd: ship probe logic as stdlib hostside module (cc554ca80)
- fleetd: every later rolling pass sweeps the whole target again; shared-budget limit documented (FD-033 review, FD-038) (f10b5d228)
- fleetd: account retired paths from the discarded cursor under --rebaseline (FD-033 review round) (55667b902)
- fleetd: key the rolling whole-target sweep by file content, so an edit resumes it (FD-033) (410d21255)
- fleetd: failed-collection tables keep the profile constant; installer refuses an empty --root (3235584f2)
- fleetd tests: pin a partial per-service reserve table, and the host install docs (463d36b34)
- fleetd: per-service control-plane reserve fallback with provenance (FD-007c) (6c8bc700d)
- fleetd: record the sizing estimator gap in FD-031; drop an unused import (076994537)
- fleetd: review fixes for the R2-default producers (4cf2b306b)
- fleetd: retire parent slice memory min probe (415166445)
- fleetd: isolate reserve placement capacity assertion (df73bef78)
- fleetd: align plan tests with reserve capacity (280916687)
- fleetd: align service fact validation expectations (5fcc5244f)
- fleetd: derive control-plane reserve from facts (e04ba2d86)
- review(fleetd backlog): FD-025 states the real threshold formula and fallback, FD-026 traced and confirmed with the fake transport (25082c722)
- backlog(fleetd): FD-026 wording (code path not yet traced) (725994f45)
- backlog(fleetd): FD-025 first stall window without a comparable speed reference, FD-026 host in ERROR has no loss timer (67bbbecad)
- Exercise campaign safety edge branches (8a75af3f6)
- Record three-host deferred retry coverage (eff20232a)
- Cover deferred retries across three hosts (bee29cf0c)
- Prove progress windows exclude earlier Assay events (614a913c2)
- Resolve Assay artifact lane when starting jobs (c4b8a1e23)
- Close reviewer coverage gaps (673c6b8e8)
- Cover remaining planner and contract branches (580fac053)
- Place planner candidate above shared cap (df24bd749)
- Use feasible planner test candidates (402566cf9)
- Correct planner batch expectations (44e4db903)
- fleetd: repair selected batch execution (677deaa21)

### Documentation
- docs(fleetd): P-fd-02 r1 fix-forward: drop the remaining merge-check prose (ec9a5596a)
- docs: review r1 fixes for P-plat-00/03 (house rules consistency, interim exit 3, FD-041/043) (4dfd1fee0)
- docs(backlog): file CTL-37..54, MDT-106/107, FD-039..046 (P-plat-00) (696310699)
- docs(fleetd): document the WP2b episode rules and known limits, pin the returned-after-loss keys (51da9596b)
- docs(fleetd): document the WP2 supervision rulings and close FD-017, FD-020, FD-025, FD-026 (aadd58721)
- docs(fleetd): reword the sweep remainder order, state the 75 percent deferral and the uncapped margin (WP3b review 1, 2, 5, 6, 7, 8) (4c57ae8f0)
- docs(fleetd): mark FD-031, FD-035 and FD-038 done in the backlog with their commits (6e16775c0)
- docs(fleetd): document the mean-based budget, the sweep reserve and the FD-035 by-design limit (FD-031, FD-038, FD-035) (e5e97ac78)
- docs(fleetd): record the probe, hx wrapper and PSI start gate (FD-014, FD-022, FD-023) (c53d8f942)
- docs(fleetd): close five campaign review findings (a39dbdf19)
- docs(fleetd): record series-review findings FD-015..FD-024 and reserve decision (9b2130e34)
- docs(fleetd): state the probe size limit and file FD-014 (e9f5b7e3c)
- docs(fleetd): record campaign fix round and deferred state lock (04aa1c6ad)
- docs(fleetd): document campaign workflow and MVP-C backlog (ffd55cd4c)
- docs(fleetd): correct closeout paths and record host slice gap (114122d02)
- docs(fleetd): name public campaign schemas (36c839076)

### Testing
- test(fleetd): pin the boundaries and guards the WP2 hand-mutation review found unpinned (436153e70)
- test(fleetd): pin help completeness, the catalog check, and the domain precedence (4db3f2dd4)
- test(fleetd): characterize the fleet CLI before the cli-extended migration (feb6dc1d3)
- test(fleetd): pin the planner's not-reported rule without relying on the validator (be0e1681f)
- test(fleetd): pin the per-job candidate filter in refresh and collect (8b1d5aa24)
- test(fleetd): drop trailing blank line (09781ccfa)
- test(fleetd): cover restart and runner refusal branches (4fad6c582)
- test(fleetd): pin stall/loss constants and close surviving mutants (9e9e9c83f)
- test(fleetd): cover plans without execution context (5133b523f)
- test(fleetd): register campaign contract lane (f679b20aa)
- test(fleetd): cover runner state and deterministic collection edges (373a80870)
- test(fleetd): derive planner budgets from inputs and pin determinism, batch size and CLI overflow (78d25f281)
- test(fleetd): include SPEC in public doc checks (ca59ced65)
- test(fleetd): cover incomparable timing fallbacks (15faba780)
- test(fleetd): expect unavailable eligible ETA reference (eb0d776ea)
- test(fleetd): assert eligible ETA reference shape (6413b81bb)
- test(fleetd): pin large-candidate physical routing (92251270c)

<!-- cmru: pending release notes begin -->
### Fixed

- Host-side progress and verdict readers now skip non-string candidate ids
  instead of raising a `TypeError` while testing set membership. Their outcome
  bucket list is shared through `hostside.OUTCOME_BUCKETS`.
- Host-side probe logic is now the stdlib-only `fleetd.hostside` module shipped
  as source and imported by the controller. `FakeTransport` materializes a
  temporary host home and calls the same probe, lane resolution, progress
  filtering and verdict reader (FD-039; installed `fleet host ...` verbs remain
  P-fd-05). The probe now returns the observer's `profile.metrics.memory_peak_bytes`,
  and collection merges that measured value into a matching earlier record
  instead of dropping it (FD-040).
- A host that returns after loss keeps its returned-duplicate fact pending while
  the retry is unfinished or a stop fails; a later successful refresh stops the
  source duplicate once. A duplicate may finish too, and collection still
  chooses one owner (WP2c/L2).
- Campaign supervision (WP2). The host-loss clock starts at the first failed
  contact the controller observed instead of the last successful contact, so one
  failed probe after a long gap no longer marks a healthy host `LOST`; a probe
  timeout (rc 124) is reported `SLOW` (`HostSlow`, a `HostUnavailable` subclass)
  and counts toward the same 1800 s clock (FD-020). A host that stays in `ERROR`
  reports `error_since`, `error_seconds` and a `warning` from 1800 s in `status`
  and the campaign state; it is never declared lost or re-queued automatically
  (FD-026). A host without a comparable Geekbench reference gets its first stall
  window widened to 3 x the unscaled reference until it has observed a finished
  candidate (`NONCOMPARABLE_FIRST_WINDOW_FACTOR`, FD-025). `replan_pending`
  now returns `(batches, unplaceable)`: one candidate that does not fit the
  re-queue target no longer drops the placeable others, and the unplaceable ids
  wait in `deferred_requeues` with the planner's reason until a larger host is
  online, else `collect` reports them missing with that reason (FD-017).
- Campaign supervision follow-up (WP2b). An `ERROR` answer (a garbled probe, a
  digest mismatch) now ends an open unreachable episode like a good probe, so a
  later failed probe starts a fresh loss clock instead of declaring the host
  `LOST` at once and re-queueing work that still runs there (FD-020). The error
  clock is decided once per command from the host's final status, so an error
  raised after a good probe or a refused start no longer restarts it and the
  1800 s warning fires once (FD-026). A batch that exits on an `ERROR` host is
  deferred with an ERROR reason instead of "unreachable".
- Size R2 shard budgets from the per-candidate mean and a measured tail margin
  (FD-031). `fleet-r2-measurement/1` stays `/1` and its `summary` gains
  additive optional fields `cost_candidates`, `cost_seconds_sum`,
  `cost_seconds_mean`, `cost_seconds_stdev` and `cost_seconds_max` over killed,
  survived, `budget_exceeded` and `hung` candidates (the last two at their
  bound); the median fields are unchanged and a document written before them
  still loads and sizes from its median. `fleet sizing --measurement` now uses
  the mean and derives each shard's margin as `max(1.10, 1 + 1.645 x cv /
  sqrt(n))`; `--margin` (no longer defaulting to 1.10 on the command line) is
  the explicit override. Sizing documents gain `seconds_statistic`,
  `margin_source`, `dispersion` and a per-shard `margin` (additive to
  `fleet-r2-sizing/1`). The budget is an estimate: a remainder continues in a
  later instance. Effect: a measured heavy-tailed lane now gets a larger budget
  than before.
- Reserve a share of the rolling slice for the never-judged remainder (FD-038).
  `[r2] reserve_percent` in `r2-scope.toml` (integer 0 to 100, default **25**,
  rounded up, capped at `slice_size - 1`) keeps that share of every slice for
  non-changed candidates (never-judged and the pending candidates of a
  half-judged file, in path order), so a target edited every release by more
  than `slice_size` candidates still sweeps; a reserve the remainder cannot fill
  returns to the changed files, `0` restores the changed-first slice. The
  scope document's `slice` gains `reserve_percent`, `reserved_candidates`,
  `deferred_changed_candidates` and `deferred_changed_files` (every changed file
  that did not fit). The cursor document is unchanged, so every
  `fleet-r2-scope-cursor/2` file still loads. RISK: a heavy-churn release now
  judges fewer changed candidates and more sweep candidates than before.
- Probe follow-ups to FD-014/FD-022/FD-023 (WP1b). A job is now settled for
  probing only when a probe row reported it `EXIT` with its progress window
  closed (`probe_settled`), so a stall stop in the gap between the launcher's
  end-offset write and EXIT no longer leaves a job without its verdict records;
  states written before the flag keep the earlier rule. A host that becomes
  unreachable or errors drops its stored PSI reading. The tests no longer depend
  on the checkout's `scripts/controller/hx.sh`.
- The probe no longer grows with the batch count (FD-014). It sends one
  compressed job-name table per (campaign, host, commit, project, lane) group
  with an ID-file path template, keeps a single copy of the payload, and skips
  jobs that ended with a closed progress window; a 150-batch host probes with
  about 6 KB instead of failing at the 128 KiB argument cap near 100 batches.
- Name the hx wrapper with `--hx PATH` or `FLEETD_HX`; an installed fleetd with
  neither exits 3 with one actionable line instead of "could not launch hx
  transport" (FD-023). Precedence: `--hx`, then `FLEETD_HX`, then the source
  checkout default; `PATH` is never searched.
- Defer new batch starts on a host whose memory or IO PSI `some avg10` is above
  the plan's `psi_refuse_some_avg10`, whose PSI cannot be read, or whose plan
  records no threshold (FD-022). `status` names the reason in `start_deferred`;
  running batches are never stopped. Plan host rows carry
  `psi_refuse_some_avg10` (additive to `fleet-plan/1`; a campaign started from an
  older plan needs a re-plan before it starts new batches).

### Changed

- `host-facts/1.guard.enabled` is now a plain read of the merged top-level
  `enabled`: a boolean is reported as itself, while a missing or non-boolean
  value is `null` with a reason naming what was found. Rule validation is
  gone; runtime `state` is, as before, the owner-emitted string from the
  configured state source, and rule validation never fed it.
- Rewrite the rolling whole-target sweep so an edit no longer restarts it
  (FD-033). The `fleet-r2-scope-cursor/1` cursor resumed at an offset into a
  candidate-id list whose ids fold in the source-file hash, so nearly every
  release that changed a target file went `stale-cursor` and `--rebaseline`
  restarted at slice 0: rolling was a sample, not a sweep. The cursor is now
  `fleet-r2-scope-cursor/2`, keyed by **file content** (the git blob id at the
  judged commit) and by a location-stable candidate key
  `(path, operator, ordinal)`, never by an Assay candidate id; a path whose
  content changed is due again and judged whole, every other path keeps its
  marks, a plan shape that no longer matches a mark is reported as `changed`,
  and a path that left the plan is `retired` with its reason. The slice is a
  prefix of a deterministic order (changed files first, least recently judged
  first, then never/not-yet-judged candidates in path/line order), `slice_size`
  is a budget that re-slices the same sweep, a finished sweep starts a recorded
  new pass (`new_pass`) instead of an empty `nothing-to-judge`, the scope document
  carries the accounting and the cursor a whole-document `state_digest`, and a
  `fleet-r2-scope-cursor/1` cursor is refused with its migration
  (`--rebaseline`, reported as `slice.legacy_cursor`). `--rebaseline` is now
  rare instead of per-release. Rolling mode re-judges a changed file whole (a
  superset of the changed-lines scope); the remaining per-file cost is FD-037.
- Replace the all-or-nothing control-plane reserve with a per-service fallback
  (FD-007c). Each listed service contributes its reported `MemoryMin`, its
  documented default when the fact is missing or implausible, or `0` when a
  declared-optional unit is absent from that host; the fixed profile constant
  remains only for the case where no per-service fact exists at all. Plans and
  campaign status expose `reserve_services` provenance (`reported`, `default`,
  `absent-optional`) next to `reserve_bytes`, `reserve_source`,
  `reserve_missing_services` and `reserve_reason`. `host-facts/1` carries each
  unit's `load_state` (nullable with a reason) and
  `control_plane.service_memory_min_reason` when a facts root queries no unit.
  A reported value above 4 x its documented default, or a total above twice the
  documented floors, refuses the host with a reason instead of a clamped sum.
  The per-service table equals the one `scripts/debian-install-v2` writes, and
  `tests/test_control_plane_memory_table.py` parses the installer's source and
  its documented table so drift fails.
- Point the host install at the runner's `install-fleetd.sh` (`/opt/fleetd/
  <version>/venv`, hash-verified wheels, `--check`) instead of `pip install`
  into the system Python, which Debian 13 refuses (PEP 668; FD-034).
- Migrate the `fleet` CLI from a hand-built `argparse` parser to a registered
  `cli-extended` CLI. Every subcommand, flag spelling, default, output document
  and success or domain-error exit status is unchanged; the shared library now
  owns help, the identity banner, the output controls and the exception
  boundary. What the library changes, on purpose: the error line on stderr is
  `[ERROR] <message>` (was `fleet: ERROR <message>`) and a parse error is one
  such line without the argparse usage block (exit 2 as before); `-h` is gone
  (use `--help` or `fleet help [verb]`); option names must be spelled in full
  (argparse prefix abbreviations such as `--cand` are refused); a group without a
  verb (`fleet`, `fleet facts`) prints its help and exits 0 instead of 2; and
  every verb gains `--quiet`, `--debug` and the other shared controls (and
  `--json` where it emits a document).
  Callers that matched the old stderr prefix or relied on `-h` must be updated.
  The pre-migration
  contract is pinned by `tests/test_cli_characterization.py`, written before the
  change and green on both implementations.
- Declare `cli-extended>=0.5.0` as a real wheel dependency (unified-adoption
  CX-D1). It is never vendored and never put on `sys.path`; 0.5.0 is the
  revision the registered gate image installs, so a managed host and the gate
  run the same contract. `cmru`'s release graph gains the matching
  `fleetd -> cli-extended` edge, which moves fleetd from L0 to L1.
- The console script is now `fleetd.entry:main`: it imports only the standard
  library first, so a host without the declared dependency gets one actionable
  install line and exit 3 instead of a `ModuleNotFoundError` traceback. Any
  other missing module still raises. `python -m fleetd` keeps working.
- The package version comes from `CliIdentity.resolve(distribution="fleetd")`
  instead of a literal. An uninstalled source checkout refuses (exit 3) rather
  than inventing a version.

### Removed

- Remove `fleet merge-check`, the fleet-owned `fleet-shard-identity/1` and
  `fleet-shard-identity-set/1` documents, `assay-merge-manifest/1` validation,
  `fleet guard validate`, and the guard rule schema. Assay owns the manifest
  and the `owner-manifest`/`strict-shard` policies (B544/B565); thrashguard
  owns guard rules (TG-1).

### Added

- Surface lifecycle for the registered CLI: `docs/cli-surface.json`, the
  generated region in `docs/SPEC.md`, the reviewed catalog
  `docs/cli-review.toml` (94 characterized cases), `docs/cli-review-findings.toml`,
  and the `cli_extended.pytest_plugin` link between a catalog row and its test.
  `tools/gen-cli-review-catalog.py` regenerates the catalog from the exported
  surface.
- `fleet skills install|check|list|uninstall` from the library, backed by the
  packaged skill source `fleetd/skills/fleetd-campaigns/SKILL.md` (package data,
  one source of truth inside the wheel).
- Exit-code and entry-point boundary tests (`tests/test_cli_boundary.py`,
  `tests/test_cli_entry.py`) and packaging/skill tests
  (`tests/test_cli_skills.py`).
- Scaffold the standalone `fleetd` project and its R0/R1 gate.
- Add versioned host facts and work request contracts with strict validators
  and fixtures.
- Add a read-only, injectable-root host-facts collector with strict host-owned
  config, PSI/cgroup/KSM/control-plane facts, and privacy-filtered Geekbench
  records.
- Report bounded per-service control-plane `MemoryMin` facts and each host
  profile's fixed fallback reserve.
- Add a deterministic RAM-first plan library and CLI with physical candidate
  caps, explicit worker-wave budgets, per-host Geekbench ETA, memory-crash
  retries, and stable Run-Gate candidate-list commands.
- Add a transport protocol, in-memory fake hosts, and an hx-backed transport
  that delegates remote commands to the controller kit's identity-checked
  wrapper.
- Add runner command builders for digest-named idempotent jobs, progress
  probes, candidate-list transfer, and stop handling.
- Add `fleet run`, `status`, `tick`, and `collect` with atomic versioned local
  state, restart recovery, stall/loss handling, planner-based re-queues, and
  one-owner combined JSON and Markdown results.
- Add real-runner contract checks that execute generated start, probe, and stop
  scripts with the checked-in `run-job` and `run-r2-campaign.sh` under a
  temporary HOME, while stubbing only the lane command.

- Add `fleet scope`, the committed R2 candidate-scope producer: the default
  `changed-lines` mode selects candidates on lines added since the previous
  release tag (`git diff -U0`, renamed files judged whole), an empty scope is
  an explicit `nothing-to-judge` result (exit 4) that refuses to write an id
  file, and the opt-in `rolling-whole-target` mode walks a persisted sweep
  cursor keyed by file content (see the FD-033 entry above; a cursor for
  another lane or an older schema is refused, exit 3 / with its migration).
- Add a committed `r2-scope.toml` (`schema_version = 1`, `[r2]` with `mode`,
  optional `slice_size`, `cursor`, `note`) so a project declares its scope
  instead of passing a hand-prepared id file; no file keeps the default.
- Add `fleet sizing`, which derives instances per host, shard count, each
  shard's budget and the outer bound from the plan's host budgets, a per-worker
  unit and a fixed per-instance charge, and records whether the numbers are
  `measured` or `declared`.
- Accept optional `worker_memory`, `worker_cpu` and `instance_cpu` in the lane
  demand table, refusing a worker charge above `unit_memory`; sizing names the
  missing keys instead of guessing a unit.
- Add `fleet measurement`, which writes `fleet-r2-measurement/1` per-candidate
  elapsed seconds and observer memory peaks plus medians over killed and
  survived candidates; a missing number stays `null`, never zero, and the
  collector now carries the cgprofile `resource-profile/1` peak per candidate.
- Accept an optional `execution.image_digest` in plans so a shard can state the
  tester image it judged under, as measurement evidence.
- Add `docs/R2-DEFAULT.md` and consumer, README, SPEC and design-guide sections
  for the three commands, plus a docs test that every closed value a consumer
  types (`changed-lines`, `rolling-whole-target`, the four document schemas and
  the scope exit statuses) appears, every TOML example parses with the shipped
  loader, and every cross-document anchor resolves.
- File FD-029 (no workflow wires the producers), FD-030 (Run-Gate refuses the
  per-worker demand keys), FD-031 (budgets from medians, not a measured tail)
  and FD-033 (the rolling cursor goes stale when a target file changes).
- `fleet scope` refuses a checkout that is not exactly the named commit
  (different HEAD, or uncommitted changes to tracked files): FD-032 is done.
- The diff reader no longer drops or shifts files for a form feed, U+2028 or lone
  carriage return inside a source line, a path containing a space, or a changed
  file that is not UTF-8.

### Changed

- Read the host role from the existing host-setup source, ignore refused hosts
  when choosing the ETA reference, and reject demand units the R2 planner does
  not support.
- Report when no eligible host can provide an ETA reference, and document the
  host-role values in the `host-facts/1` specification.
- Make the manual command handoff explicit: copy only the matching host section
  to that host and run it there; the section creates its own ID files and
  fleetd has no transport.
- Record the omitted Run-Gate campaign-plan client under RG-276.
- Emit one serial `--only-candidates` Run-Gate call per host batch, with
  explicit jobs and `BUDGET_EXCEEDED` exit handling; reserve campaign-slot
  concurrency for the future supervisor.
- Balance placements by normalized reference work per worker when Geekbench
  scores cannot be compared, and retain a reason when a candidate's source
  host is absent from the current host set.
- Validate every candidate ID as Assay's lowercase 64-digit SHA-256 digest.
- Document that the manual command path cannot pass fleetd's per-host RAM
  budget into Assay, and track the enforcement contract for the Run-Gate
  campaign client.
- Execute generated batch scripts against a fake Run-Gate to pin status-4
  continuation, failure stopping, and candidate-file creation.
- Clarify that selected-run closeout copies the state path printed by Run-Gate
  and requires the same lane commit and tester image on every host.
- File FD-004 for the missing host-owned `dev-gates.slice` memory ceiling fact.
- Replace the rejected RAM-proportional control-plane reserve with the sum of
  all six positive per-service `MemoryMin` facts, or the host profile's fixed
  constant when any service is missing. Stop collecting parent-slice
  `memory.min`; accept it only as a legacy input field and ignore it. Expose
  reserve source and missing units in plans and campaign status.
- Test complete and partial reports, zero/infinity/unset parsing, profile
  fallback, RAM-independent reserve values, capacity and refusal changes, and
  reserve-driven lost-host placement. Retain the deterministic CLI golden plan
  for two 4-core, 8-GiB host profiles and 230 mixed-RAM candidates.
- Record FD-005 through FD-007 for host-factor learning, selected-run capacity,
  and reserve calibration; the rejected formula is replaced and p95-under-load
  profile calibration remains open as FD-007b.
- Correct Assay's tracked fixture-symlink omissions for the fleetd judge lane.
- Record MVP-C follow-ups for strict Assay merge, Run-Gate option forwarding,
  restricted host enrollment, baseline reuse, the always-on daemon, and
  campaign-aware guard enforcement in fleetd and their owning project
  backlogs.
- Fix the project-scoped ID path and plain-run Assay progress discovery against
  the runner layout. Probes carry ID-file paths rather than candidate arrays,
  and recover a missing startup digest from the uploaded ID file.
- Requeue queued as well as running batches from lost hosts, preserve one
  requeue for a stalled batch, and probe idle planned hosts as requeue targets.
- Persist controller boot IDs with monotonic/UTC deadline records so restart
  recovery re-bases deadlines; bump campaign state to schema 2. Backward UTC
  steps delay detection after reboot; forward steps count as downtime and can
  advance detection. Document runner option limits, project path rules,
  host-clock ownership skew, and fail-closed hx identity/guard refusals.
- File FD-013 for serializing concurrent state updates from overlapping
  `fleet run`, `status`, `tick`, or `collect` invocations.
- Never contact a host the planner refused when it owns no campaign job; the
  idle-host probe had reached refused (for example shared-prod) hosts on every
  command.
- Refuse to start a batch when the host's persistent checkout is not synced,
  before the ID-file upload would create `checkouts/<commit>/` as a plain
  directory that the supervisor refuses and the checkout sync cannot replace.
- Compute the probe's progress path lexically below the remote home, so a
  symlinked `checkouts` directory no longer fails every probe; report `null`
  instead of failing when no home-relative path exists.
- Restore a batch's start and stall clocks when its start is refused or the
  host is unreachable, so a start retried after more than 15 minutes is no
  longer stalled and stopped on the next tick; repeated refusals record one
  warning instead of one per tick.
- Close FD-013: hold a non-blocking per-campaign lock for each command; an
  overlapping command fails with "busy" and changes nothing.
- Pin per-host stall observations, repeated host loss, exit de-duplication
  against work in flight elsewhere, and the start script's ID-file digest check
  with tests (each closes a surviving hand mutant).
- File FD-015 to FD-024 from the Opus series review and record the operator's
  rejection of the RAM-proportional control-plane reserve under FD-007.
- Set stall windows from per-candidate host predictions and host-local observations, with an optional declared or observed baseline allowance for the first progress window.
- Fail zero-progress EXIT, missing-job, and stalled batches visibly with their failure reason and exit code when available; batches that made progress retain unlimited re-queue behavior.
- Record progress byte bounds in each runner job and combine batch candidate IDs with those bounds; use the batch verdict for resumed outcomes so stale append-only records cannot count as new progress.
- Keep Assay verdict entries marked process-tree `not-started` candidates as missing with a distinct reason, and include failed batches and reasons in collection.
- Continue supervising other hosts when a host probe or operation returns a transport or contract error; report the affected host as `ERROR`.
- Review of fleetd-fix4: a batch that never started (a QUEUED batch of a lost
  host, or a start interrupted while STARTING) is no longer failed as
  zero-progress when its host returns or the job is absent; it is re-queued or
  retried with fresh clocks, so a single-host campaign keeps its unstarted work.
<!-- cmru: pending release notes end -->
