# fleetd known issues and TODO backlog

## Summary

| ID | Item | Priority | State | Filed |
|---|---|---|---|---|
| FD-001 | Lite campaign dispatch, restart recovery, progress supervision, and candidate-result collection | P1 | DONE | 2026-11-13 |
| FD-002 | Standalone lane demand does not derive Assay mutation.jobs_max | P1 | OPEN | 2026-11-13 |
| FD-003 | Manual Run-Gate commands cannot pass fleetd's per-host RAM budget to Assay | P1 | OPEN (solved at host admission, FD-042) | 2026-11-13 |
| FD-004 | Host facts and planning do not account for the dev-gates slice memory ceiling | P1 | OPEN (solved at host admission, FD-042) | 2026-11-13 |
| FD-005 | Learn one bounded f_h per host from independent timing samples | P2 | PARKED 2026-11-24 (until the live campaign) | 2026-11-13 |
| FD-006 | Lift the one-slot-per-host and J worker cap in the campaign supervisor | P2 | PARKED 2026-11-24 (until the live campaign) | 2026-11-13 |
| FD-007 | Replace the RAM-proportional control-plane reserve with service MemoryMin facts or a fixed profile constant | P1 | DONE | 2026-11-13 |
| FD-007b | Calibrate the fixed profile reserve from measured p95 under load | P2 | OPEN | 2026-11-15 |
| FD-007c | Per-service reserve fallback with provenance for optional and missing units | P1 | DONE | 2026-11-15 |
| FD-008 | Strict whole-lane result merge from an explicit candidate-owner manifest | P1 | MOVED to assay B565 strict merge | 2026-11-13 |
| FD-009 | Restricted host enrollment for the existing hx transport | P1 | OPEN | 2026-11-13 |
| FD-010 | Consume Assay's exact-key baseline reuse in campaign execution | P2 | OPEN | 2026-11-13 |
| FD-011 | Optional persistent campaign scheduler after the one-shot loop is proven | P2 | PARKED 2026-11-24 (until the live campaign) | 2026-11-13 |
| FD-012 | Export campaign progress for cgprofile guard policy and evidence | P2 | CHANGED: thrashguard registration | 2026-11-13 |
| FD-013 | Serialize concurrent campaign state updates | P2 | DONE | 2026-11-14 |
| FD-014 | Probe command grows with the number of batches and hits the 128 KiB argument limit near 100 batches per host | P2 | DONE | 2026-11-14 |
| FD-015 | Cold-start stall threshold ignores the predicted candidate time, so slow lanes stall and re-queue without end | P1 | DONE | 2026-11-14 |
| FD-016 | A batch that exits without progress is re-queued on every exit, without limit | P1 | DONE | 2026-11-14 |
| FD-017 | One candidate that does not fit the re-queue target drops every other pending candidate of its batch | P2 | DONE | 2026-11-14 |
| FD-018 | Collect counts a verdict's never-started budget_exceeded candidates as timeouts and hides missing work | P1 | DONE | 2026-11-14 |
| FD-019 | Stale records in the append-only progress file count as finished for a later campaign on the same commit | P2 | DONE | 2026-11-14 |
| FD-020 | Host loss is measured from the last contact, and a slow probe counts as unreachable | P2 | DONE | 2026-11-14 |
| FD-021 | A transport or contract error on one host aborts the scheduling step for every host | P2 | DONE | 2026-11-14 |
| FD-022 | Dispatch does not re-check memory/IO PSI before starting the next batch | P2 | DONE | 2026-11-14 |
| FD-023 | The hx wrapper path is derived from the source checkout and fails from an installed wheel | P3 | DONE | 2026-11-14 |
| FD-024 | Deferred re-queue de-duplication is not pinned for three or more hosts | P3 | DONE | 2026-11-14 |
| FD-025 | The first stall window uses unscaled reference seconds when no comparable host speed reference exists | P3 | DONE | 2026-11-14 |
| FD-026 | A host that stays in ERROR has no loss timer | P3 | DONE | 2026-11-14 |
| FD-029 | Nothing wires `fleet scope`/`fleet sizing`/`fleet measurement` into a release or campaign workflow | P2 | OPEN | 2026-11-15 |
| FD-030 | The new per-worker demand keys are not accepted inside `run-gate.toml` | P2 | OPEN | 2026-11-15 |
| FD-031 | Sizing budgets come from medians and a fixed margin, not a measured tail | P2 | DONE | 2026-11-15 |
| FD-032 | `fleet scope` reads a checkout it never checks for uncommitted or untracked work | P3 | DONE | 2026-11-15 |
| FD-033 | The rolling cursor goes stale on every release that changes a target file | P2 | DONE | 2026-11-15 |
| FD-034 | No host-install script for fleetd; the docs prescribed a system-Python pip install that Debian 13 refuses | P2 | DONE | 2026-11-15 |
| FD-035 | `host-facts/1` validation does not bound a service `MemoryMin`, so an implausible fact is first refused at plan time, not at collect or validate time | P3 | DONE (by design) | 2026-11-15 |
| FD-037 | Rolling mode keys a candidate by its file's content, so a partial edit re-judges the whole file | P3 | PARKED 2026-11-24 (until the live campaign) | 2026-11-15 |
| FD-038 | Rolling mode's changed candidates share the `slice_size` budget, so heavy per-release churn can defer them and starve the never-judged remainder | P3 | DONE | 2026-11-15 |
| FD-039 | Host-side probe logic was a Python string and `FakeTransport` reimplemented it | P1 | PART 1 FIXED | 2026-11-24 |
| FD-040 | The real probe lost the cgprofile `memory_peak_bytes` that the fake returned | P1 | FIXED | 2026-11-24 |
| FD-041 | Delete `fleet merge-check`, `fleet-shard-identity/1` and `fleet guard validate`; assay owns `assay-merge-manifest/1` | P1 | FIXED IN THIS BRANCH (P-fd-02) | 2026-11-24 |
| FD-042 | Two schedulers book v1001: host-local weighted admission in the shared runner | P1 | OPEN | 2026-11-24 |
| FD-043 | Campaign unit = assay shard range per host | P2 | OPEN | 2026-11-24 |
| FD-044 | Rolling scope frozen; delete it after B561 carry-forward | P2 | OPEN | 2026-11-24 |
| FD-045 | Docs are a second, prose-pinned source of truth | P2 | OPEN | 2026-11-24 |
| FD-046 | Facts tables and one lane-cost store | P2 | OPEN | 2026-11-24 |
| FD-047 | FakeTransport rewrites progress mtimes after the shared probe | P3 | OPEN | 2026-11-24 |
| FD-048 | Malformed Run-Gate lane config can crash the host probe and fake start | P3 | OPEN | 2026-11-24 |
| FD-049 | host-facts/2: guard_present reshape together with FD-012 | P2 | DONE in P-fd-05 C1 | 2026-11-24 |
| FD-050 | Add admission queue and legacy charges to the host policy schema before deployment | P1 | FIXED IN THIS BRANCH (C3a) | 2026-11-26 |
| FD-051 | Retain and prune completed admission terminal records in host agent package C | P2 | OPEN | 2026-11-26 |
| FD-052 | An inspector ERROR at a fitting lease waiter blocks every later waiter until expiry | P2 | OPEN (known limit) | 2026-11-26 |
| FD-053 | Prevent overlapping authenticated group prefixes in package C policy | P2 | FIXED IN THIS BRANCH (C3a) | 2026-11-26 |
| FD-054 | Package C must bound every provider and inspector call made under the queue lock | P1 | FIXED IN THIS BRANCH (C3a) | 2026-11-26 |
| FD-055 | A stray record after an unconfirmed rollback can leave a charge the waiter never claims | P2 | OPEN | 2026-11-26 |
| FD-056 | The wait deadline is not rechecked after the queue lock is taken | P3 | OPEN | 2026-11-26 |
| FD-057 | Admission subprocess tests have no timeout, and the two-process test is weak | P3 | OPEN | 2026-11-26 |
| FD-058 | Aged-holder scan can skip queue-ordered merge-gate waiters | P1 | FIXED IN THIS BRANCH (C3a) | 2026-11-27 |
| FD-059 | Measure and design PSI-aware admission before enforcing a prediction | P1 | OPEN (design only) | 2026-11-27 |
| FD-060 | A granted lease client can stay connected forever without binding | P2 | FIXED IN THIS BRANCH (C3a) | 2026-11-27 |
| FD-061 | Persist executor result details for terminal status | P2 | FIXED IN THIS BRANCH (C3b-1) | 2026-11-27 |
| FD-062 | Retain and garbage-collect host upload objects | P2 | FIXED IN THIS BRANCH (C3b-2; opt-in) | 2026-11-27 |
| FD-063 | Incrementally count large Assay progress files | P2 | OPEN | 2026-11-27 |
| FD-064 | A legacy job directory without EXIT after host reboot remains charged | P2 | OPEN | 2026-11-27 |
| FD-065 | Legacy-job listing is point-in-time and completed directories consume the entry ceiling | P2 | OPEN | 2026-11-27 |
| FD-066 | Synchronous Docker process creation cannot be cancelled by the query deadline | P2 | OPEN | 2026-11-27 |
| FD-067 | Close the short-lane event-observation race before enabling the executor | P1 | OPEN; BLOCKER BEFORE ENABLEMENT (STAYS OPEN UNTIL RELEASE, DEPLOY AND CLOSE-OUT) | 2026-11-27 |
| FD-068 | Prove persistent exec-lane work stopped before cancellation releases its charge | P1 | OPEN; blocks exec mode only | 2026-11-27 |
| FD-069 | Protect host-owned Run-Gate events from a same-uid host lane | P1 | OPEN; transport limit | 2026-11-27 |
| FD-070 | Verify exec checkout mount against a real persistent runner before enablement | P1 | OPEN; LIVE PROBE REQUIRED | 2026-11-27 |
| FD-071 | Preserve store collection failure detail in the host result | P2 | FIXED IN THIS BRANCH (C3b-1) | 2026-11-27 |
| FD-072 | Bind Run-Gate repo/project labels to the request | P2 | FIXED IN THIS BRANCH (C3b-1) | 2026-11-27 |
| FD-075 | Bound total lane log bytes and summary scan before executor enablement | P1 | CLOSED | 2026-11-28 |
| FD-076 | A client upload can be collected before its delayed submit | P2 | CLOSED; REMAINING WINDOW DOCUMENTED | 2026-11-28 |
| FD-077 | Lane-controlled checkout files have no aggregate storage ceiling | P2 | CLOSED; DETECTION BOUND | 2026-11-28 |
| FD-078 | Kernel-enforced quota for a hard checkout storage bound | P2 | OPEN | 2026-11-28 |
| FD-079 | Runner-user lane can write outside its checkout | P2 | OPEN; RESIDUAL | 2026-11-28 |
| FD-080 | Per-tick admitted-job recovery scan is unbounded over skipped records | P2 | FIXED; admitted listing remains history-sized | 2026-11-28 |
| FD-081 | Finish unfinished publication after a durable terminal record | P2 | OPEN, parked (not merged) | 2026-11-28 |
| FD-082 | FD-s1 review lows: a now-subset reader test awaits a ruling (reflow, subset test and retain observation test) | P3 | FIXED | 2026-11-29 |
| FD-083 | FD-s1 review lows: no case pairs `retain` with an invalid reason, `adopted` or `image_id` | P3 | FIXED | 2026-11-29 |
| FD-084 | `_select_run_gate`'s fallback is unreachable for a timeout or OSError of `run-gate --version` | P3 | FIXED | 2026-11-29 |
| FD-085 | FD-s2 review lows: a `--` in extra_argv, the second repo-root open, the probe's sentence coupling | P3 | OPEN | 2026-11-29 |
| FD-086 | FD-s3 review lows: no case re-enumerates an id after a successful removal; the scenario helper has no cleanup of its own | P3 | OPEN | 2026-11-29 |
| FD-087 | FD-s4 review lows: a partial removal is not recorded in state; the checkout path is re-derived; some proof arms are untested | P3 | OPEN | 2026-11-29 |
| FD-088 | A cancel that lands during a prerequisite refusal reads ERROR; an allow-listed "--" in extra_argv would swallow the event flags | P3 | OPEN | 2026-11-29 |
| FD-089 | Agent status and cancel refuse every admitted job | P1 | FIXED | 2026-11-29 |
| FD-090 | Run-Gate selection leftovers: the `admission show` cause, the retain-probe candidate, the every-candidate reading | P3 | OPEN | 2026-11-29 |
| FD-091 | Unused admitted-job schema name still accepted | P3 | OPEN | 2026-11-29 |
| FD-092 | Job state replaced the agent reply schema | P1 | FIXED | 2026-11-29 |
| FD-093 | A job state reply larger than the 64 KiB frame cap answers exit 3 with no job data | P2 | FIXED | 2026-11-30 |
| FD-094 | An admitted job that never started had no distinct exit-75 reason (the absent-directory refusal is closed; the never-requested reason is FD-100) | P3 | FIXED | 2026-11-30 |
| FD-095 | A job reply has no discriminator for the state document version (its `schema` is not copied); the `length` part is closed | P3 | OPEN | 2026-11-30 |
| FD-096 | Test gap on the state-reply path: the end-to-end test serves a fixed six connections | P3 | OPEN | 2026-11-30 |
| FD-097 | No live agent, worker and Run-Gate retain and removal run on a host is known | P1 | OPEN | 2026-11-30 |
| FD-098 | An error frame above 64 KiB is dropped silently, so the request gets no reply | P3 | OPEN | 2026-11-30 |
| FD-099 | A repeated submit of an admitted job with no state record answered 70 while status and cancel answer 75 | P3 | FIXED | 2026-11-30 |
| FD-100 | No agent verb released the charge of an admitted job that never started; check the requested-but-unconfirmed case (FD-104) before executor enable | P2 | FIXED FOR THE NEVER-REQUESTED CASE | 2026-11-30 |
| FD-101 | Policy load accepts `--` in the `extra_argv` allow-list | P3 | FIXED BY DOCUMENTATION | 2026-11-30 |
| FD-102 | A failed read of an opened `state.json` answered 70 through status, not 75 | P3 | FIXED | 2026-11-30 |
| FD-103 | The job reply has no field for deferred finalization (`retry_required` is not copied) | P3 | OPEN | 2026-11-30 |
| FD-104 | A start requested and never confirmed keeps its charge with no supported release; check before executor enable | P2 | OPEN (RETENTION ACCEPTED FOR THE FIRST ENABLEMENT ON ONE TEST HOST) | 2026-11-30 |
| FD-105 | The worker cannot complete an admission: it omits the book's `clock` and `waiter`, and the lane path hands `complete` eight keys where it requires seven | P1 | FIXED | 2026-11-30 |
| FD-106 | A cancel's never-requested release does not retain when `state.json` exists but the marker is `false` | P3 | OPEN | 2026-11-30 |
| FD-107 | A job a cancel released reads `completed` with no verdict | P3 | OPEN | 2026-11-30 |
| FD-108 | Recovery spends one job per tick on never-requested records | P3 | OPEN | 2026-11-30 |
| FD-109 | A cancel does not stop a running lane and its finalization defers, because the worker has no deregister client | P2 | OPEN FOR THE TRUE AND UNKNOWN PRESENCE CASE; FIRST ENABLEMENT ALLOWED ONLY WHERE RECORDED PRESENCE IS FALSE | 2026-11-30 |
| FD-110 | A permanent completion refusal is retried for ever | P2 | OPEN | 2026-11-30 |
| FD-111 | A second completion silently drops different result details | P3 | OPEN | 2026-11-30 |
| FD-112 | Nothing finishes result.json after a worker death between the terminal record and the rename | P2 | OPEN | 2026-11-30 |
| FD-113 | Small simplifications in the never-requested release | P3 | OPEN | 2026-11-30 |
| FD-114 | A cancel during pre-lane finalization keeps a `NOT_RUN` or `ERROR` result | P3 | OPEN | 2026-11-30 |
| FD-115 | A terminal record stays accepted when both the directory fsync and the rollback unlink failed | P3 | OPEN | 2026-11-30 |
| FD-116 | An interrupt after a pre-lane completion publishes the wrong state and reason | P3 | OPEN | 2026-12-01 |
| FD-117 | A stuck final state save and two publication errors leave no reason in `job.log` | P3 | OPEN | 2026-12-01 |
| FD-118 | An interrupt in the completion record leaves a stale descriptor number | P3 | OPEN | 2026-12-01 |
| FD-119 | Two false comments and three assertions that cannot fail around the completion | P3 | OPEN | 2026-12-01 |
| FD-120 | A start whose confirmed record landed answers exit 70 "charge retained" while the worker can complete and release the job | P2 | OPEN | 2026-12-01 |
| FD-121 | A failure before the executor's first `state.json` write holds the charge with no state record, so submit, status and cancel answer 75 and recovery cannot record a reason | P2 | OPEN | 2026-12-01 |
| FD-122 | `HostJobExecutor.start` does not refuse an existing `state.json`, so only the admission book prevents a second launch | P3 | OPEN | 2026-12-01 |
| FD-123 | `_settle_interruption_before_run` is not replaced on the new test workers, so a start-gate regression raising something other than `AdmissionError` or `OSError` could still spin (PLAUSIBLE, not shown) | P3 | OPEN | 2026-12-01 |
| FD-124 | Recovery outcomes are discarded and never logged, so a refusal that cannot be written into state is invisible | P3 | OPEN | 2026-12-01 |
| FD-125 | The thrashguard design's `register` example sends a `unit` key the wire refuses | P3 | OPEN | 2026-12-01 |
| FD-126 | An unreadable or unstattable guard config read as absent, so `guard_present` was false and `frozen_units` said `thrashguard-absent` | P2 | FIXED (NO LIVE HOST RUN) | 2026-12-01 |
| FD-127 | Ruling D is enforced by documents only, and nothing refuses a start on a presence that is not false | P2 | OPEN | 2026-12-01 |
| FD-128 | The job record loses the guard reason, no verb shows the block, the start call has no time bound, and a FIFO can hang the content read | P3 | OPEN | 2026-12-01 |
| FD-129 | The FD-109 series re-check's remaining wording follow-ups (F3 to F9) in the FD-109 documents | P3 | FIXED | 2026-12-01 |
| FD-130 | No supported release path exists for a requested but unconfirmed start; required before enablement beyond one test host | P2 | OPEN | 2026-12-01 |
| FD-131 | With presence true and `guard_deregistered` true, finalization falls into the "presence unknown" branch and defers forever; unreachable while no deregister client exists | P3 | OPEN | 2026-12-01 |
| FD-132 | Decide before the host session whether it also does one live cancel of a running lane on a host with guard presence false | P2 | OPEN | 2026-12-01 |

## FD-001 Lite campaign lifecycle

**State:** DONE in MVP-B-lite. **Priority:** P1. **Filed:** 2026-11-13.

MVP-B-lite adds one-shot dispatch through the existing identity-checked hx
transport, deterministic named runner jobs, local restartable state, progress
and ETA reporting, stall/loss detection, planner-based re-queues, and a
one-owner combined candidate result. `fleet run` starts work and returns;
`status`, `tick`, and `collect` are explicit calls. The operator can repeat
`run` after restart to re-adopt jobs by name. There is no daemon, socket,
lease, or wall-clock campaign budget. Strict whole-lane Assay store merging
remains FD-008; this item does not claim it.

## FD-002 Demand upper bound is not joined to Assay inventory

**State:** OPEN. **Priority:** P1. **Filed:** 2026-11-13.

WP2 accepts `[lanes.<lane>.demand].efficient_upper_bound` from a standalone
TOML file because Run-Gate 25.6.0 does not accept the `demand` key in
`run-gate.toml`. The same value must be no greater than the lane's authoritative
Assay `judge.mutation.jobs_max`; the current `fleet plan` CLI cannot derive that
inventory and therefore cannot reject a stale or oversized declaration. Until
the Run-Gate campaign client owns demand parsing, operators must keep these
values aligned. The follow-on client must derive the upper bound from Assay or
refuse a mismatch before rendering an executable command.

## FD-003 Fleet RAM budget is not sent to the current runner

**State:** OPEN; solved at host admission (FD-042), 2026-11-24. **Priority:** P1. **Filed:** 2026-11-13.

`fleet plan` computes `B_h` and proves each planned wave against it, but the
current Run-Gate `--only-candidates` interface has no per-invocation
host-specific Assay memory-budget argument. The printed command supplies the
planned worker count only; it does not enforce `B_h`. Runtime admission remains
owned by the host's existing Run-Gate, Assay lane, and cgroup configuration.
The Run-Gate campaign client must carry the selected host budget into Assay's
memory admission (or establish an equivalent enforced bound) before treating
the plan's wave proof as an execution guarantee.

## FD-004 Host slice memory ceiling is not part of the planner facts

**State:** OPEN; solved at host admission (FD-042), 2026-11-24. **Priority:** P1. **Filed:** 2026-11-13.

WP1(a) reports physical lane memory and per-service control-plane `MemoryMin`,
while WP2 computes `B_h = P_h × overcommit − O_h` as specified in the compute-host
design. The facts do not include the host-owned `dev-gates.slice` `memory.max`
ceiling, so the planner cannot report when its estimate exceeds that execution
limit. The design lists slice `MemoryMax` as a downstream safety net; this MVP
keeps the specified physical-RAM budget and does not reinterpret the cgroup
ceiling as available RAM. A follow-up should collect the ceiling with a reason
when unavailable and derive an effective limit that also accounts for current
slice use and other running jobs before treating planned capacity as enforceable.

## FD-005 Learn the per-host correction factor

**State:** PARKED 2026-11-24 (until the live campaign). **Priority:** P2. **Filed:** 2026-11-13.

WP2 accepts one stored `f_h` per host, defaults it to 1.0, and validates it in
`[0.5, 2.0]`; this package deliberately does not learn it. WP5 should implement
the design's EWMA of actual/predicted time from finished candidates only when
their normalized reference came from another host or from the declared value.
Skip a sample normalized from that host's own prior measurement, reset on CPU
model change or re-enrollment, and never fit by lane or hardware flavor.

## FD-006 Lift the manual one-slot-per-host and J cap

**State:** PARKED 2026-11-24 (until the live campaign). **Priority:** P2. **Filed:** 2026-11-13.

The current manual planner uses one campaign slot per host because concurrent
same-lane selected runs share Run-Gate's in-flight identity and Assay store,
and it caps `W_h` at the lane's `efficient_upper_bound` J. On a four-core host
with oversubscribe 1.25 and J = 3, that leaves two of five CPU-derived worker
slots unused. This is an accepted safety deviation for the no-supervisor MVP.
WP4/WP5 should give selected runs distinct identities and schedule enough
independent instances to use the remaining safe capacity without sharing state.

## FD-007 Replace the rejected RAM-proportional control-plane reserve

**State:** DONE. **Priority:** P1. **Filed:** 2026-11-13. **Completed:**
fleetd-reserve wave, design rev 6.

The rejected `clamp(256 MiB + 6% × MemTotal, 768 MiB, 2 GiB)` rule and the
`max(reported ctl.slice/memory.min, default)` floor are replaced. Fleetd sums
the positive `MemoryMin` facts for its fixed control-plane service list only
when every listed service reports a positive value. If any service is absent,
zero, or `infinity`, it uses that host's fixed profile constant and reports the
missing service units. The compatibility profile constant is 768 MiB, the
former lower bound and above the measured 450–500 MB near-idle hot RSS on the
two 8 GiB hosts (2026-11-14). No reserve term depends on installed RAM.

Parent `ctl.slice/memory.min` plays no part in the reserve: the planner ignores
`control_plane.memory_min_bytes`. (`host-facts/2` collects that field again, for
reporting only.) Fleetd
emits `reserve_bytes`, `reserve_source`, and
`reserve_missing_services` in plan and campaign status output. Old host facts
without the new service values use their profile constant, allowing host
setup's per-service drop-ins to roll out without a flag day. This close covers
the replacement rule only; measured-p95 calibration is FD-007b.

## FD-007b Calibrate profile reserve from measured p95 under load

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-15.

The 768 MiB compatibility value is a safe starting profile constant, not a
calibrated target. The measured near-idle hot RSS on the two 8 GiB hosts was
about 450–500 MB; it does not establish the protected working set under
representative fleet load. Calibrate the fixed constant separately for each
host profile from measured p95 control-plane use under load. Do not scale the
reserve with `MemTotal`, pool samples across hardware flavors, or infer a
calibration from idle RSS.

**Close when.** The workload and measurement window are recorded, each profile
has a measured p95 and an explicit fixed reserve derived from it, and the
profile values are updated in host-owned facts configuration with tests
showing that planning uses the selected value. Keep the existing fallback
until that evidence is accepted.

**Per-service floors.** This entry covers the FIXED profile constant, which is
now used only when no per-service fact exists at all (see FD-007c). The
per-service fallback introduced by FD-007c already carries the installer's
measured floors, so a host with the documented drop-ins gets the measured table
rather than the constant. Calibration below is still open for the
`profile-constant` case, and for any host whose per-service table drifted
above twice the documented floors (the plan then refuses with FD-007b named in
the reason).

## FD-007c Per-service reserve fallback with provenance

**State:** DONE. **Priority:** P1. **Filed:** 2026-11-13 (as a reference),
completed 2026-11-15 in the `pi-fleetd-followups` package.

The old rule summed per-service `MemoryMin` facts only when every listed
service reported a positive value, and otherwise used the host's fixed profile
constant. `mdt-psi-guard.service` is optional and absent on hosts that do not
run it, so every such host fell back to the constant forever and the measured
per-service table could never take effect there.

The planner now resolves one term per listed service and sums them. A reported
positive value, at or below that service's documented per-service ceiling, is
used as reported. A service with no positive value — or a value above its
ceiling — contributes that service's documented default from
`CONTROL_PLANE_SERVICE_MEMORY_MIN_DEFAULTS` (the measured table the Debian
installer writes: ssh 10, docker 210, containerd 92, journald 24, cgprofiled 4,
psi-guard 5 MiB). A service in `CONTROL_PLANE_SERVICE_OPTIONAL_UNITS`
(`cgprofiled.service`, `mdt-psi-guard.service` from the installer's own set) whose
systemd `LoadState` is `not-found` or `masked` contributes 0 — and only that
case may contribute 0. An unknown or uncollected load state is a missing fact,
never an absent unit. The total therefore never falls below the sum of what was
actually reported.

The collector queries each unit's `LoadState` alongside its `MemoryMin`, carries
both as `host-facts/1` facts (`control_plane.service_memory_min.<unit>`
gains nullable `load_state` + reason), and emits
`control_plane.service_memory_min_reason` instead of a table when a facts root
queries no service. Plans and campaign status expose `reserve_services`, one
`{unit, source, bytes}` row per service with the provenance value
(`reported`, `default`, `absent-optional`), beside `reserve_bytes`,
`reserve_source`, `reserve_missing_services`, and `reserve_reason`. The fixed
profile constant remains ONLY for the no-per-service-fact case, and
`reserve_source = "profile-constant"` says so.

Two derived sanity bounds refuse instead of summing: a reported value above
4 x its own documented default, and a total above twice the documented floors
(690 MiB). A refusal names the unit or the total and the FD-007b re-measurement,
and the host is not planned that wave; nothing is clamped. Tests parse
`scripts/debian-install-v2/debian_install_v2/templates.py` and
`scripts/debian-install-v2/docs/CONTROL-PLANE-MEMORY.md` and fail on drift
with fleetd's copy.

## FD-035 `host-facts/1` does not bound a service `MemoryMin`

**State:** DONE, closed as BY DESIGN (fleetd WP3, 2026-11-18; fleetd@e5e97ac78).
**Priority:** P3. **Filed:** 2026-11-15. The contract validates type only and
planning refuses implausible values; `docs/SPEC.md` says so in one sentence
("By design (FD-035)"). No code change, per the document-limits-instead-of-
machinery rule.

The contract validator checks the TYPE of `control_plane.service_memory_min.<unit>.memory_min_bytes` (a nullable
non-negative integer) but not its magnitude, because `host-facts/1` is a
host-report contract and the sanity bound lives in planning policy. Planning
refuses what the contract accepts: a value above 4 x that service's documented
default, or a total above twice the documented floors, refuses the host with
`reserve_reason`. So an implausible report degrades from "the plan refuses this
host and says why" instead of "`fleet facts collect` refuses to emit it", which
is the intended split, but it means a collector run on a misconfigured host
still produces a document a reader may take as valid.

Either direction is defensible; the open question is whether the bound belongs
in the contract (with a config or table source) or stays a planning refusal.
Recorded rather than silently left as an asymmetry, so a reviewer does not
have to rediscover it. No code change in this package on purpose.

## FD-034 Host-install script for fleetd

**State:** DONE. **Priority:** P2. **Filed:** 2026-11-15. **Completed:**
`pi-fleetd-followups`.

The docs described a host install but no script existed, and both the README
and the consumer guide told an operator to `pip install` the two wheels with
`python3 -m pip`, which Debian 13 refuses for the system Python (PEP 668).
`scripts/netcup/runner/install-fleetd.sh` verifies both wheel hashes, installs
offline into `/opt/fleetd/<version>/venv`, links `/usr/local/bin/fleet`, is
idempotent for the same hashes, and has a `--check` mode that writes nothing.
`fleetd/README.md`, `fleetd/docs/SPEC.md`, `fleetd/docs/CONSUMERS.md` and both
netcup guides point at it. The script was exercised only against temp prefixes
and fake wheels; no host was touched, so live host acceptance remains a
separate step for the host board.

## FD-008 Strict whole-lane result merge

**State:** MOVED to assay B565 strict merge (2026-11-24). **Priority:** P1. **Filed:** 2026-11-13.

MVP-B-lite collects candidate verdict and progress files into one
`fleet-campaign-result/1`; it does not merge the same-judge Assay state stores
or produce a Run-Gate whole-lane verdict. The collector currently elects one
candidate owner by earliest finished record and counts later duplicates.

The follow-up must create an explicit `assay-merge-manifest/1` that binds each
planned candidate to exactly one owner store. Assay validates judge identity,
refuses missing or conflicting owner records, ignores and counts non-owner
duplicates, and merges only same-judge final records. Run-Gate forwards the
manifest without interpreting it. Dependencies: Assay B544 and Run-Gate
RG-277.
Fleetd's own `assay-merge-manifest/1` validation and owner-record selection
were deleted in P-fd-02; this moved item remains assay-owned.

## FD-009 Restricted host enrollment

**State:** OPEN. **Priority:** P1. **Filed:** 2026-11-13.

MVP-B-lite uses the existing identity-checked hx wrapper and its local host
aliases. It does not create a fleet-specific restricted account or
forced-command entry. CIU should add an opt-in enrollment mode that installs a
forced command for the existing runner protocol, restricts the accepted
operations, and refuses general shell access. Fleetd must use that enrollment
contract without storing keys, addresses, or aliases in the repository.
Owner: CIU-218.

## FD-010 Exact-key baseline reuse

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-13.

Campaign start currently invokes the existing runner for each named batch and
does not reuse host-local baseline facts itself. Integrate Assay's exact-key
baseline cache when it is available, preserving the cheap environment smoke
and refusing reuse when judge identity, commit, image, resources, or collection
changes. Assay's existing B542 is the source contract; do not create a second
cache or weaken the baseline PASS requirement.

## FD-011 Optional persistent campaign scheduler

**State:** PARKED 2026-11-24 (until the live campaign). **Priority:** P2. **Filed:** 2026-11-13.

The supported controller interface is deliberately one-shot: `run` starts
available jobs and returns, while callers invoke `status` and `tick` as needed.
Only consider a persistent scheduler after the named-job and restart-recovery
contracts have operational evidence. Preserve idempotent names, no leases,
progress-based stall detection, pause on unreachable hosts, and requeue after
30 minutes; do not introduce a campaign wall budget. Any daemon/socket process
model needs a separately reviewed lifecycle and local-state contract.

## FD-012 Campaign progress for guard policy

**State:** CHANGED 2026-11-24: thrashguard registration (job registration on the thrashguard socket, owner TG-1). **Priority:** P2. **Filed:** 2026-11-13.

MVP-B-lite reports progress but does not connect campaign ownership or
progress to cgprofile's report/enforce guard. Define a host-local, read-only
progress input that lets the guard rank useful lane work by progress per RAM,
then specify evidence and refusal behavior before enabling enforcement.
Fleetd owns stable campaign progress and ownership facts; cgprofile owns the
guard decision and any cgroup action. Track the cgprofile side in CP-64. The
lite controller itself must remain report-only with respect to guard rules.

## FD-013 Serialize concurrent campaign state updates

**State:** DONE (Opus series review, 2026-11-14): each command holds a
non-blocking `fcntl.flock` on `<campaign>.lock`; an overlapping command fails
with "busy" and changes nothing. **Priority:** P2. **Filed:** 2026-11-14.

Each `fleet run`, `status`, `tick`, and `collect` call currently reads and
atomically replaces the same campaign JSON without a per-campaign lock. Two
overlapping controller invocations can therefore both make valid transitions
from the same prior file and let the last rename discard the other's records.
Named runner starts remain idempotent, so this is a state-accounting race.
Add an exclusive lock at `<campaign>.lock` around each command's full
read/modify/write interval. Keep locks local to the state directory and do not
add leases, host-side locks, or a daemon.

## FD-014 Probe size is bounded by batches per host

**State:** DONE (fleetd-wp1-20261118, 729b3671e). **Priority:** P2. **Filed:** 2026-11-14.

Residual (WP1b): the name table still grows by about 11 bytes per non-settled job, so one host's probe reaches the 128 KiB argument cap at about 11 000 non-settled jobs; `probe_settled` closes the stall-in-the-end-offset-gap race.

`probe_script` carries one JSON target per job (name, ID-file path, commit,
project, lane) twice: once as the base64 payload argument and once in the
leading metadata comment that only the fake transport reads. The whole script
is one remote shell argument, capped at 128 KiB (`MAX_ARG_STRLEN`), so a host
with more than about 100 batches in one campaign (all non-superseded jobs are
probed, finished ones included) fails every probe with `Argument list too long`.
The 230-candidate golden plan uses 18 batches on its larger host. Fix by
uploading the targets with `put` and probing only non-terminal jobs, or by
deriving paths on the host from the job name; drop the duplicate comment from
the real script. Until then keep campaigns under about 100 batches per host.

## FD-015 Cold-start stall threshold ignores the predicted candidate time

**State:** DONE (2026-11-14). **Priority:** P1. **Filed:** 2026-11-14 (Opus series review).

Design §3.9: `T_stall = max(15 min, 3 × p95 predicted candidate time on that
host)`. `campaign.py` `_stall_threshold()` uses only *observed* elapsed times
on the host. Until the first candidate on a host finishes, the threshold is
the 15-minute floor, measured from the job start, and that window also has to
cover the batch's Assay baseline (no baseline reuse yet, FD-010). A replacement
batch starts the baseline again. So a lane whose baseline plus first candidate
takes more than 15 minutes never records an observation and is stopped and
re-queued without end. Known per-candidate times: Assay self-qualification
about 505-560 s, pwmcp per-candidate cap 900 s.

Fix: compute the predicted host time of each candidate already in the plan
(`time_ref_seconds × baseline_score / host single_core × f_h`, or the
reference time when no Geekbench comparison exists) and use
`max(900, 3 × p95(predicted for the job's candidates), 3 × p95(observed on
that host))`. Add the declared or observed baseline time to the first window.
Only the host's own values are used.

**Fix/evidence:** Use each batch's candidate predictions and host-local
observations, adding the declared or same-host observed baseline in the first
window. `test_first_stall_window_uses_batch_prediction_and_declared_baseline`,
`test_first_stall_window_uses_baseline_observed_on_the_same_host`, and
`test_stall_threshold_never_pools_observations_across_hosts` (commit
`9197fbce0`).

## FD-016 Zero-progress exits are re-queued without limit

**State:** DONE (2026-11-14). **Priority:** P1. **Filed:** 2026-11-14 (Opus series review).

`_requeue_exited()` re-plans the unfinished candidates of every `EXIT` batch
on the same host, every time. A batch that fails before any candidate
finishes therefore gets a new batch number and a new runner job on each
`tick`, forever, for example after a lane configuration error, missing
tester image, or a candidate table built from another commit (Assay refuses
`--only-candidates` IDs absent from its plan). `run-r2-campaign.sh` also
ends with exit 4 after two attempts without progress, which takes the same
path. The design's "no max-attempt cap" applies to the relaunch loop while
candidates advance, not to batches that made no progress.

Fix: when an exited batch (`EXIT`, `missing_job`, or `STALLED`) added no
finished candidate since it started, mark it `FAILED`, do not re-queue it,
and surface its failure reason and exit code when available in `status` and
`collect`. The operator re-runs after fixing the cause. Re-queue stays
unlimited for batches that made progress.

**Fix/evidence:** Zero-progress exits, missing jobs, and stalls become visible
`FAILED` batches and are not re-queued; progress-making batches still re-plan
pending candidates. `test_failed_zero_progress_batch_is_not_requeued_across_ten_ticks`,
`test_stall_floor_and_unreachable_pause_are_progress_based`, and
`test_refresh_digest_mismatch_and_missing_running_jobs_are_detected` (commit
`9197fbce0`).

## FD-017 Re-plan of a lost batch is all-or-nothing

**State:** DONE (2026-11-18, 4157958d3). **Priority:** P2. **Filed:** 2026-11-14 (Opus series review).

`_enqueue_replanned()` calls `replan_pending()` with the whole pending list of
one batch. If one candidate does not fit the target host (larger than its
`cap_alone` or sum budget), `replan_pending()` raises, the warning is
recorded, and every other pending candidate of that batch is neither
re-queued nor deferred. Reproduced: a 9 GiB candidate planned on a larger host,
that host lost, 7 placeable candidates of the same batch dropped. The two
current 8 GiB hosts are affected only when their other running charges
differ.

Fix: let `replan_pending()` return placed batches plus the unplaceable IDs;
re-queue the placed ones and keep the unplaceable ones deferred until a host
with enough `cap_alone` is online (or report them missing with the reason).

**Resolved (2026-11-18, 4157958d3).** `replan_pending` returns `(batches, unplaceable)`; the placeable candidates are re-queued and the unplaceable ids stay in `deferred_requeues` with the planner's reason (and a state warning) until a larger host is online, and `collect` reports them missing with that reason.

## FD-018 Verdict fallback hides never-started candidates

**State:** DONE (2026-11-14). **Priority:** P1. **Filed:** 2026-11-14 (Opus series review).

Assay lists every candidate of a selected run that did not start (unselected,
or the deadline remainder) under `budget_exceeded` with not-started evidence
(`assay/src/assay/mutation.py` `_append_unselected`, deadline mask). Progress
`candidate` events exist only for candidates that ran. `_collect_result()`
adds a verdict record for every batch candidate without a progress event on
that host, so a candidate that never ran anywhere is reported as `timeout`
instead of `missing`. Finished campaigns are unaffected (a real progress
record owns the candidate); an incomplete campaign reports `missing` too low,
and an operator can take it as complete.

Fix: skip verdict `budget_exceeded` entries whose process-tree evidence says
not started, or use the verdict only when the batch has no progress artifact
at all.

**Fix/evidence:** Verdict entries with `process_tree_evidence.leader_status`
`not-started` remain missing with a distinct reason and do not increase the
timeout total. `test_collect_reports_assay_not_started_candidates_as_missing`
(commit `9197fbce0`).

## FD-019 Stale progress records from an earlier campaign

**State:** DONE (2026-11-14). **Priority:** P2. **Filed:** 2026-11-14 (Opus series review).

Assay opens `progress-<lane>.jsonl` with `O_APPEND` and never truncates it.
The probe filters records by candidate ID only, so records left by an earlier
campaign on the same commit, project, and lane count as finished for a new
batch with the same IDs, and "earliest record wins" gives the old record
ownership. This matches Assay's own resume when the store reused those
results, but not when Assay re-judges them (judge, image, or resource
change).

Fix shape: a plain byte-offset or `emitted_at >= job start` filter is not
enough. Candidates that Assay resumes from its store emit no new event, so the
batch would look like it made no progress and loop (FD-016). Record the
progress file size at launch and count only newer events, and count resumed
candidates from the batch verdict's resumed set (or a per-candidate Assay
"resumed" event).

**Fix/evidence:** Each runner job records start/end byte offsets; progress is
filtered by that range and the job's candidate IDs. Resumed results come from
that job's verdict. `test_prior_campaign_progress_does_not_count_for_a_new_batch_on_same_commit`
and `test_real_run_job_starts_non_root_project_and_recovers_digest_from_ids_file`
(commits `9197fbce0`, `c4b8a1e23`, `614a913c2`). The real runner resolves
the declared Assay artifact lane before recording the job's start offset.

## FD-020 Host loss timing and slow probes

**State:** DONE (2026-11-18, cb7a00b33). **Priority:** P2. **Filed:** 2026-11-14 (Opus series review).

The loss clock starts at the host's last successful contact, not at the first
failed probe. With manual or sparse `tick` calls (more than 30 minutes apart),
one transient failed probe marks the host `LOST` immediately, and all its
queued and running batches move to the other host. Reproduced with 31-minute
ticks. The transport timeout (30 s) also maps a slow probe (rc 124) to
"unreachable". The probe re-reads the shared progress file once per job, so a
loaded host with a large progress file can drift toward that limit.

Fix: start the loss clock at the first failed contact (or at
`max(last_contact, previous tick)`), and treat a timeout as "slow" separately
from ssh exit 255. Until then, call `tick` every few minutes (SPEC, README).

**Resolved (2026-11-18, cb7a00b33).** The loss clock starts at the first failed contact the controller observed (`unreachable_since = now`, persisted, at every contact-failure site); a timeout (rc 124) raises `HostSlow` and is reported `SLOW`, feeding the same 1800 s clock; ssh 255 is unchanged.

**Follow-up (WP2b, 28c91bbda).** An `ERROR` answer now also ends an open unreachable episode (one shared helper with the good-probe path); before, a probe-level error left the old clock open and the next failed probe declared the host `LOST` at once and re-queued batches still running there. A host already `UNREACHABLE` when this code takes over a state keeps its old clock and may go `LOST` on the first new tick (documented in SPEC).

## FD-021 One host's error aborts the scheduling step

**State:** DONE (2026-11-14). **Priority:** P2. **Filed:** 2026-11-14 (Opus series review).

`_refresh()` catches only `HostUnavailable`. A `TransportError` (hx exit 97/98,
a failing probe, a stop refused during the start race) or a `ContractError`
(digest mismatch) on any one host ends the whole `tick`, so no host is
refreshed, re-queued, or started. Failing closed for identity and guard
refusals is intended (it must not become a loss signal), but the other hosts
should still be supervised.

Fix: record the error per host (status `ERROR` with the message), skip that
host for the step, and continue with the others; still never treat 97/98 as
loss.

**Fix/evidence:** Catch transport and contract errors at host scope, persist
the message as host `ERROR`, and continue refreshing the other hosts.
`test_one_host_probe_error_is_reported_without_stopping_other_hosts` (commit
`9197fbce0`).

## FD-022 Dispatch does not re-check PSI

**State:** DONE (fleetd-wp1-20261118, 7411617f3). **Priority:** P2. **Filed:** 2026-11-14 (Opus series review).

Design §4.3 says fleetd starts nothing new on a host whose memory or IO PSI
`some avg10` exceeds 25. `fleet plan` applies that once, from the facts
snapshot; `_start_available()` starts the next batch without fresh PSI. Over a
multi-hour campaign, admission therefore rests on the plan-time value and the
host guard.

Fix: have the probe also return `/proc/pressure/{memory,io}` `some avg10`
and defer starts on that host above the plan's `psi_refuse_some_avg10`
(no stop, only no new start).

## FD-023 hx wrapper path only valid in a source checkout

**State:** DONE (fleetd-wp1-20261118, 3258259fa). **Priority:** P3. **Filed:** 2026-11-14 (Opus series review).

`HxTransport()` defaults to `Path(__file__).resolve().parents[3] /
"scripts/controller/hx.sh"`, which exists only when fleetd runs from the
repository (`PYTHONPATH=fleetd/src`). From an installed wheel the path is
wrong, every probe raises "could not launch hx transport", and the command
fails closed. Add a `--hx` option or a `FLEETD_HX` setting before fleetd is
installed as a wheel.

## FD-024 Deferred re-queue de-duplication with three or more hosts

**State:** DONE (2026-11-14). **Priority:** P3. **Filed:** 2026-11-14 (Opus series review).

The in-flight filter in `_retry_deferred()` excludes the source host by design
(its work is the work being moved). With three or more hosts it also prevents
re-queuing candidates already in flight on a third host. The existing code
implemented the filter, but the suite did not pin this cross-host case.

**Fix/evidence:** Add `test_deferred_retry_skips_work_already_running_on_a_third_host`
to assert a deferred candidate already running on a third host is not enqueued
again. Removing the in-flight filter is killed by that test (commit
`bee29cf0c`).

## FD-025 First stall window with a non-comparable speed reference

**State:** DONE (2026-11-18, 3fc04670b). **Priority:** P3. **Filed:** 2026-11-14 (fix4 review, for the Opus final review).

`CampaignManager._predicted_candidate_seconds` scales a candidate's
`time_ref_seconds` by the reference baseline, the host's single-core score and
`f_h` only when the host's Geekbench major, version and baseline score match the
plan's `time_reference`. Otherwise it uses `time_ref_seconds` unscaled (and
ignores `f_h`); the SPEC documents this fallback. The stall threshold is
`max(900 s, 3 x predicted p95, 3 x observed p95)` plus the declared (or
host-p95) `baseline_seconds` while the batch has finished no candidate. A host
that is slower than the reference by more than that margin, with no comparable
score, can therefore be stopped during its first candidate; the batch then has
no finished candidate and becomes `FAILED` (not re-queued, FD-016). The
host-observed p95 corrects the threshold only after a candidate has finished on
that host. The 900 s floor and the baseline term hide the gap for short
candidates but not for long ones.

**Wanted.** Without a comparable score, widen the first window by a documented
factor, or require a first observed candidate time per host before the first
stall decision, or have the planner refuse to start a non-comparable host
without an explicit stall allowance. **Close when.** A test with a non-comparable
host whose first candidate takes more than `3 x time_ref_seconds + baseline`
(and more than 900 s) is not stalled in its first window, and the SPEC and
design guide state the new rule.

**Resolved (2026-11-18, 3fc04670b).** Ruling: while a host without a comparable Geekbench reference has observed no finished candidate, its predicted candidate time is `NONCOMPARABLE_FIRST_WINDOW_FACTOR` (3) x the unscaled reference, so the first window is `max(900 s, 9 x reference)` plus the baseline; documented in the SPEC and design guide.

## FD-026 Host in ERROR has no loss timer

**State:** DONE (2026-11-18, 18c8b30dc). **Priority:** P3. **Filed:** 2026-11-14 (fix4 review, for the Opus final review); code path traced and confirmed 2026-11-14.

FD-021 records a `ContractError` or non-`HostUnavailable` `TransportError` on one
host as `ERROR` and keeps supervising the others. The loss timer lives only in
the `HostUnavailable` branch of `CampaignManager._refresh`
(`unreachable_since_mono`, `LOST` after `LOST_AFTER_SECONDS`); `_record_host_error`
neither starts nor evaluates it. `_detect_stalls` skips any job whose host is not
`ONLINE`, and `_handle_lost_hosts` acts only on `LOST`, so the batches on a host
that keeps answering with an error are neither stopped, declared stalled nor
re-queued. Confirmed with the fake transport: a probe that raised a
`ContractError` on every tick for 5 hours of campaign time left the host
`ERROR`, `unreachable_since_mono` unset, `loss_requeued` false and its batches
`RUNNING`. The same applies to a host that was `UNREACHABLE` and then answers
with an error: its existing timer is not evaluated while the status is `ERROR`.
The campaign shows the error text but nothing ages it, so an unattended campaign
can wait on that host indefinitely.

**Wanted.** Decide the policy and document it: either age a persistent `ERROR`
(status reports the time in error and the campaign warns past a threshold), or
declare `LOST` after the same 1800 s as an unreachable host and re-queue its
unfinished candidates elsewhere (a returning host may duplicate work, as for any
lost host; contract faults mean its batches may in fact be alive). **Close when.**
Tests show a host in `ERROR` beyond the threshold is reported (and, if LOST is
chosen, has its unfinished candidates re-queued) and that a recovery before the
threshold keeps its batches; SPEC and design guide state the rule.

**Resolved (2026-11-18, 18c8b30dc).** Ruling: age and warn only. `status` host rows carry `error_since`, `error_seconds` and a `warning` from 1800 s; no automatic LOST and no re-queue (an ERROR host may have live batches), the operator decides.

**Follow-up (WP2b, 28c91bbda).** The error clock is decided once per command from the host's final status (after the start step for `run`/`tick`, at the end of the refresh for `status`/`collect`/`measurement`); an error raised after a good probe (digest mismatch, invalid record, refused stop or start) no longer restarts it, so the 1800 s warning fires exactly once. Known limit: a `status` between ticks ends a refused-start episode (it probes successfully and cannot start); the next refused start begins a new clock.

## FD-029 Nothing wires the default R2 commands into a workflow

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-15.

`fleet scope`, `fleet sizing` and `fleet measurement` are committed, tested
producers, but nothing calls them yet: a release step does not regenerate the
candidate-id file and a campaign does not size its shards from the plan.
(`fleet merge-check` and the shard identity document were deleted by FD-041;
strict shard merging is assay's, B565 `strict-shard`.)
Today an operator runs each command by hand and passes the results on. The
intended callers are the Run-Gate campaign client (RG-276) and the Assay
supervisor (`--shard`, `--instances`), and neither has the wiring yet.

**Wanted.** Decide which owner calls each producer and at which step: the
changed-lines id file at the release step (cmru release), the sizing document
at campaign start, and the measurement recorder after collection. **Close
when.** One end-to-end invocation of a real campaign runs all three without an
operator retyping a path, and a test pins that a stale id file stops the flow
instead of being noticed later.

## FD-030 The per-worker demand keys are not accepted inside `run-gate.toml`

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-15.

`worker_memory`, `worker_cpu` and `instance_cpu` are fleetd demand keys. Run-Gate
25.6.0 refuses `demand` inside `run-gate.toml` altogether (RG-275/RG-276), so a
project keeps its demand in a separate TOML file and passes it to
`fleet plan --demand`. Until Run-Gate owns the table, the declaration that
sizing reads and the declaration the lane runs under are two files that can
drift, and `efficient_upper_bound` still cannot be joined to Assay's
`judge.mutation.jobs_max` (FD-002).

**Wanted.** When RG-276 lands, accept the three new keys in the same table the
lane declares, so one declaration feeds plan, sizing and Run-Gate. **Close
when.** A `run-gate.toml` declaring `demand` with the per-worker unit plans and
sizes the campaign with no separate TOML file, and Run-Gate refuses a
`worker_memory` above `unit_memory` the same way fleetd does.

## FD-031 Sizing budgets use medians and a fixed margin, not a measured tail

**State:** DONE (fleetd WP3, 2026-11-18; fleetd@63568d5d3, docs fleetd@e5e97ac78).
**Priority:** P2. **Filed:** 2026-11-15.

**Resolution.** `fleet-r2-measurement/1` keeps its median fields and gains
additive optional summary fields (`cost_candidates`, `cost_seconds_sum`,
`cost_seconds_mean`, `cost_seconds_stdev`, `cost_seconds_max`) over killed,
survived, `budget_exceeded` and `hung` candidates at their bounds. Sizing uses
the mean and derives each shard's margin as `max(1.10, 1 + 1.645 x cv /
sqrt(n))` (the one-sided 95th percentile of a sum of `n` candidates); `--margin`
is the explicit override; a document without the new fields sizes from its
median. The budget is documented as an estimate whose remainder continues in a
later instance. Tests: `tests/test_sizing.py` (a dispersed measurement yields a
budget at or above its measured tail, the override still works, older documents
load). Original finding below.

`fleet sizing` computes each shard's budget from `candidates x
per_candidate_seconds / workers + baseline`, multiplied by a fixed `--margin`
(1.10 by default), and the per-candidate seconds are the campaign MEDIAN over
killed and survived candidates. A heavy-tailed lane therefore gets a budget
derived from its typical candidate: if a shard meets several candidates far
above the median, its sum exceeds the estimate and the derived budget stops it
part way. The measurement document already records `elapsed_seconds_max`, so
the tail is observable; sizing does not use it.

Review addition: a shard's wall time is the SUM of its candidates, so the
estimator that matches the budget is the MEAN, not the median, and a
right-skewed distribution has mean above median. The median is also taken over
`killed` and `survived` only: candidates that ended `budget_exceeded` or `hung`
are excluded from it yet still occupy their workers for their full per-candidate
bound, so a lane with a few percent of those is under-budgeted by exactly that
share. The measurement document has no sum or mean field yet.

**Wanted.** Either derive the budget from a measured tail (for example the p95
of the per-candidate sum, or median plus a measured dispersion term) with the
margin as an explicit override, or document plainly that a heavy-tailed lane is
expected to hit its budget and be continued by a later instance. **Close
when.** A test with a dispersed measurement shows the derived budget covering
the measured tail, or the limitation is stated in the SPEC and design guide
with a reason and the backup path.

## FD-032 The scope producer does not check the checkout it reads

**State:** DONE (review, 2026-11-15): `fleet scope` now refuses a checkout whose
HEAD is not the named commit or whose tracked files have uncommitted changes,
with a test for each path; untracked files are ignored. **Priority:** P3.
**Filed:** 2026-11-15.

Original finding: `fleet scope` computes the diff between a release tag and the commit it is told
to judge, and reads the candidate list from an `assay plan --json` file. It
never checks that the working tree is clean, so a scope computed in a checkout
with uncommitted work is a valid-looking document about a tree that is not the
commit it names: the plan may list candidates from the dirty tree while the
diff describes the committed one. The result is internally inconsistent without
saying so. `assay plan` itself reads the working tree; nothing here decides
whether that is the intended behaviour.

**Wanted.** Decide whether the producer should refuse a dirty checkout (the
safe default, since the diff and the plan would otherwise describe two trees)
or record the dirty state in the document as a distinct fact that a consumer
must acknowledge. **Close when.** A scope generated from a dirty checkout is
either refused with a reason or carries a field that says so, with a test for
each path, and the SPEC states the rule.

## FD-033 The rolling cursor goes stale on every release that changes a target file

**State:** DONE (`pi-fd033-20261115`). **Priority:** P2. **Filed:** 2026-11-15
(review of the R2-default package). **Completed:** 2026-11-15.

A candidate id folds in the SHA-256 of its source file and of the mutated file
(`assay/src/assay/candidate_identity.py`), so the whole-target list digest the
`fleet-r2-scope-cursor/1` cursor was validated against changed whenever any target
file changed. `fleet scope` then refused with `stale-cursor`, and `--rebaseline`
restarted at offset 0 of the new, id-sorted list: the refusal was fail-closed,
but rolling mode was a sample of the first slice, not a sweep of the target.

**What changed.** The sweep state is now a `fleet-r2-scope-cursor/2` document
keyed by **file content** and by a location-stable candidate key, not by the
candidate-id list:

- per path, the cursor records the **git blob id** of the content its marks
  belong to, the planned candidate **count**, the **candidate keys** judged at
  that content, and the **pass** in which the path was last judged;
- a candidate key is `sha256(path, operator, ordinal)` where the ordinal counts
  within one `(path, operator)` group in line order. It is derived in fleetd
  from what `assay plan --json` already emits; `assay/src` is untouched and no
  assay change is required;
- a path whose current blob differs from its mark is **due again immediately**
  and judged whole (a changed site identity shifts when anything before it
  moves); a path whose blob still matches keeps its marks, so an edit to
  another file never invalidates the cursor;
- a mark that cannot be confirmed against the current plan (a different
  planned count for the path, or a judged key the plan no longer contains) makes
  that path due again and is reported as `changed`; a path with no planned
  candidate is `retired` with a reason. Nothing is dropped silently, and a
  candidate is never marked judged while its file changed since the mark;
- the slice is a **prefix** of the deterministic order (changed files first,
  least recently judged first, then never-/not-yet-judged candidates in
  path/line order), and `slice_size` is a budget that re-slices the same sweep;
- a **finished sweep** starts a recorded new pass (`new_pass: true`) instead of
  reporting an empty `nothing-to-judge`; in rolling mode that status now means
  only "the plan is empty";
- the document carries the accounting (`changed_files`, `changed_candidates`,
  `never_judged_candidates`, `pending_candidates`, `judged_candidates`,
  `retired`) and a whole-document `state_digest`, so a hand-edited cursor is
  refused rather than trusted;
- the cursor is resumed only for its own lane (`stale-cursor`, exit 3, otherwise).
  A `fleet-r2-scope-cursor/1` cursor is refused with its migration: `--rebaseline`
  is that migration (one new pass from the current content) and reports the
  schema it migrated from in `slice.legacy_cursor`.

Rolling therefore means: **the candidates of files changed since they were last
judged** (a changed file is judged whole) **then the next slice of never-/
least-recently judged candidates, all within one `slice_size` budget** (FD-038:
the changed candidates are not exempt from the budget). A mark counts only for
the pass it was written in, so every later pass sweeps the whole target again.
`--rebaseline` is now rare and explicit rather than a per-release ritual.

**Evidence.** `tests/test_scope.py` covers a synthetic target of 60 candidates
across five releases (full coverage in `ceil(N / slice_size)` releases, then a
recorded new pass; every later pass sweeps the whole target again, the review
round's regression), an edit between releases (edited file judged whole, others
resume, no candidate skipped, no re-judge of untouched files), file adds/
deletes/plan-shape changes (`changed`/`retired` accounting), determinism
(identical input sequences produce identical slices), corrupt/stale/hand-edited/
other-lane/legacy cursors refused, and the CLI round trip. Documentation: `docs/
R2-DEFAULT.md` ("Scope: what an R2 campaign judges"), `docs/DESIGN-GUIDE.md`
("Why the sweep is keyed by file content"), `docs/SPEC.md`, `docs/CONSUMERS.md`
and `CHANGES.md`.

**Not covered, by decision.** A release that edits part of a file re-judges that
whole file (FD-037); the key assumes `assay plan` reports a stable `operator`
for a site; cross-worktree/other-origin id collisions are assay's problem, not
the cursor's, because the cursor keys on content rather than on ids.

## FD-038 Rolling mode's changed candidates share the `slice_size` budget

**State:** DONE (fleetd WP3, 2026-11-18; fleetd@a6beb0b5a, docs fleetd@e5e97ac78).
**Priority:** P3. **Filed:** 2026-11-15 (review of FD-033).

**Resolution.** A separate cap for the sweep share: `[r2] reserve_percent`
(default 25, 0 to 100, rounded up, capped at `slice_size - 1`) of every slice is
reserved for the non-changed remainder, and the scope document's `slice` reports
`reserve_percent`, `reserved_candidates`, `deferred_changed_candidates` and
`deferred_changed_files` (every deferred changed file). `0` restores the
changed-first slice. `fleet-r2-scope-cursor/2` is unchanged. Tests:
`tests/test_scope.py` (a target edited every release still judges the reserved
share and no deferred file is absent from the accounting). Original finding
below.

The rolling slice is a prefix of one order: files whose content changed since
their mark first, then never-/not-yet-judged candidates. A release that changes
more candidates than `slice_size` judges only a prefix of them (the rest of a
half-judged changed file continues in path order, not first), and a target whose
files are re-edited every release by more than `slice_size` candidates never
reaches the never-judged remainder. `changed-lines` has no such budget.

**Wanted.** A decision: either the changed candidates are exempt from
`slice_size` (rolling = changed-lines + a budgeted slice, at the cost of an
unbounded release), or a separate cap for the sweep share (a minimum number of
never-judged candidates per release), with the accounting naming what was
deferred. **Close when.** A synthetic target edited every release shows the
chosen rule and a test pins that no file is deferred without being reported.

## FD-037 Rolling keys a candidate by its file's content, so a partial edit re-judges the whole file

**State:** PARKED 2026-11-24 (until the live campaign). **Priority:** P3. **Filed:** 2026-11-15 (with FD-033).

Rolling whole-target mode (FD-033) keys a candidate to its file's **content**
(the git blob id) rather than to a line span, because Assay's candidate id folds in the
source file's SHA-256 and a line number shifts whenever anything above a site
moves. The consequence, deliberately accepted for FD-033: a release that edits
one line of a 2000-line target file marks every candidate of that file due
again, so the release re-judges the whole file even though the changed-lines
scope would have judged only the sites on the added lines. That is a superset
of the changed-lines scope — coverage is never lost — but it is extra
mutation work on big files.

**Wanted.** A refinement that keeps the fail-closed property without the
whole-file cost, for example keeping per-site marks with a content digest of
the site's own neighbourhood (the enclosing block/scope text, or the file span
between two unchanged sites) so a local edit re-judges the local sites and an
insertion invalidates only the marks below it. Any such key must still make a
site due again whenever its content changed and must never re-point a mark at
another site.

**Close when.** A synthetic target with a partial edit shows the release judging
only the edited region's candidates while every unedited region keeps its
marks, and the accounting names the sites that were re-judged and the sites that
were kept.

## FD-039 Host probe/start are string programs re-implemented by FakeTransport

**State:** PART 1 FIXED (2026-11-24, `6226a08a1`); installed `fleet host ...`
verbs remain P-fd-05. **Priority:** P1. **Filed:** 2026-11-24.

fleetd: host-side logic as a real module (hostside.py) shared by the shipped probe and FakeTransport; then installed `fleet host …` verbs with a versioned `fleet-host-agent/1` answer.

Source: .controller-state/design-review-2026-11-24/fleetd.md H1

**Evidence.** `fleetd.hostside` is stdlib-only source shipped through
`importlib.resources`; the probe, Assay-lane resolution, progress filtering and
verdict reading each have one implementation. `FakeTransport` materializes a
temporary host home and calls the same functions:
`test_the_shipped_probe_equals_the_direct_hostside_answer` and
`test_fake_start_and_probe_resolve_the_declared_assay_lane`.

## FD-040 `memory_peak_bytes` is always null on real hosts

**State:** FIXED (2026-11-24, `6226a08a1`). **Priority:** P1. **Filed:** 2026-11-24.

Collect's de-duplication drops the progress records that carry the peak, so `memory_peak_bytes` is null for every candidate collected from a real host. Fix with the hostside module (FD-039): real-format progress files collect a non-null peak.

Source: .controller-state/design-review-2026-11-24/fleetd.md H1

**Evidence.** The shared probe reads `profile.metrics.memory_peak_bytes` from
Assay `resource-profile/1` progress events, and collection merges a measured
duplicate into the first-owned record instead of dropping it:
`test_measurement_writes_per_candidate_evidence_from_owner_records`,
`test_collect_keeps_a_measured_peak_when_the_probe_record_lacks_it`, and
`test_progress_parser_reads_only_a_positive_profile_memory_peak`.

## FD-041 Delete `fleet merge-check`, `fleet-shard-identity/1` and `fleet guard validate`

**State:** FIXED IN THIS BRANCH (P-fd-02). **Priority:** P1. **Filed:** 2026-11-24.

fleetd: delete `fleet merge-check` now (assay strict merge owns it); assay owns `assay-merge-manifest/1`. Drop guard.toml validation (owner: thrashguard/TG-1); FD-012 becomes job registration on the thrashguard socket. Also delete `fleet-shard-identity/1` (fd-H5 Direction).

Source: .controller-state/design-review-2026-11-24/fleetd.md H5, M1

## FD-042 Two schedulers book v1001: host-local weighted admission in the shared runner

**State:** OPEN — P-fd-05 package C2 delivers the admission library only; it is not wired to a host agent or any caller. **Priority:** P1. **Filed:** 2026-11-24.

`fleetd.admission` now supplies the stdlib host book: capacity checks, durable charges, a priority queue, aged reservations, and lease accounting. The remaining FD-042 work is the host agent and socket, wiring remote-gate, fleetd, run-gate and ciu callers to that one book, and exposing the held charges in the host probe. FD-003/FD-004 are not closed until that integration ships.

Source: .controller-state/design-review-2026-11-24/fleetd.md H3

## FD-043 Campaign unit = assay shard range per host

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-24.

fleetd: campaign unit = assay shard range per host (sizing → --shard-offset/--shard-total); retire batch candidate lists except the memory-crash retry; collect = store copy + strict --merge-shards. Operator decision 2026-11-24 (option C): shard ranges per host now; RAM-ordered lists later only with measured per-candidate RAM.

Source: .controller-state/design-review-2026-11-24/fleetd.md H2; .controller-state/PROGRAM-2026-11-24/PROGRAM.md 2026-11-24 05:23Z (operator: option C)

## FD-044 Rolling scope frozen; delete it after B561 carry-forward

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-24.

fleetd: freeze rolling scope; delete `fleet scope` and the rolling cursor after assay B561 carry-forward exists.

Source: .controller-state/design-review-2026-11-24/fleetd.md H5

## FD-045 Docs are a second, prose-pinned source of truth

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-24.

fleetd docs: design moves to fleetd/docs/DESIGN.md, rules stated once in SPEC, closed FD items one line, drop sentence-pinning doc tests.

Source: .controller-state/design-review-2026-11-24/fleetd.md M5

## FD-046 Facts tables and one lane-cost store

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-24.

fleetd facts: per-service floors from host facts.toml (installer-written), drop the copied table + drift test; speed resolution same as cgprofile machine/1. One lane-cost store (run-gate footprint/history); remote-gate weight and fleet sizing read it; fleet measurement retired.

Source: .controller-state/design-review-2026-11-24/fleetd.md M3, M4

## FD-047 FakeTransport rewrites progress mtimes after the shared probe

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-24.

`FakeTransport._probe` replaces each shared-probe `progress_mtime` with the
per-job `FakeJob.progress_mtime`. The real probe returns the progress file's
`stat` mtime, so jobs sharing a file have one mtime and a file with content gets
that mtime even when the fake job field is null. Remove the override, or document
and justify the deliberate divergence in FD-039. Close when the fake row is the
direct `hostside.probe_document` value and no test depends on fake-only timing.

Source: fix-round review finding 4; `fleetd/src/fleetd/transport.py:427-429`.

## FD-048 Malformed Run-Gate lane config can crash the host probe and fake start

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-24.

A non-table `lanes` value or lane declaration raises `AttributeError` in
`resolve_assay_lane`; the fake start catches only `ValueError`. One unsafe lane
declaration also fails the whole host probe, and the shipped entrypoint prints a
traceback instead of one concise error line. Validate the table shape and define
the per-job versus whole-probe error boundary for fake and shipped execution.
Close with malformed-config tests through both paths.

Also: a garbled artifact can still crash the whole host probe. `math.isfinite(float(x))`
on a huge JSON integer raises `OverflowError`, which `probe_document` (it catches
`OSError` and `ValueError`) does not catch. Sites: `hostside.progress_records` (strict),
`verdict_reading` (baseline `wall_s`) and `campaign.py:686`. The old runner had it too.
Close with a huge-integer artifact test through both paths.

Source: fix-round review finding 5; `fleetd/src/fleetd/hostside.py:33-43,245`;
r2 review finding B.

Nit (r2 finding C): `returned_after_loss` is set on every refresh while pending and
nothing reads it except tests. Document it as a status marker or drop it.

## FD-049 host-facts/2: guard_present reshape together with FD-012

**State:** DONE in P-fd-05 C1. **Priority:** P2. **Filed:** 2026-11-24.

`host-facts/2` now reports `guard_present`, `guard_state`, `config_digest`, and
`frozen_units` with explicit wrapped values and null reasons. Freeze events
remain null until their source is available. This closes the guard-fact reshape
only. FD-012 remains the separate follow-up to register each started campaign
job on thrashguard's registrant socket when present; fleetd does not validate
or enforce guard rules.

Source: .controller-state/design-review-2026-11-24/fleetd.md M1; FD-012

## FD-050 Add host admission policy keys before deployment writes them

**State:** FIXED IN THIS BRANCH (C3a). **Priority:** P1. **Filed:** 2026-11-26.

`facts.py` and the `/2` validator accept `policy.aging_s`,
`policy.legacy_charge_bytes`, and `policy.legacy_planned_cores`; the facts
projection carries their units, source and unknown reasons. `aging_s` is
required for every queue decision; the two legacy charge values are required
when a listed job lacks an `EXIT` marker. Host configuration must still wait
until a release containing this schema is installed. Unknown
`policy.legacy_planned_cores` returns 75 with that key in the refusal reason.

Source: P-fd-05 C2 controller ruling M4 and the package C host-facts/2 policy
row.

## FD-051 Retain completed admission terminal records

**State:** OPEN for host agent package C. **Priority:** P2. **Filed:** 2026-11-26.

`fleetd.admission` writes terminal group/digest state before removing the active
charge-bearing record and does not prune terminal records. The host agent
package C owns the retention policy and safe pruning boundary.

Source: P-fd-05 C2 controller ruling M2.

## FD-052 Lease inspector ERROR can block later waiters

**State:** OPEN (known limit). **Priority:** P2. **Filed:** 2026-11-26.

A fitting lease waiter whose inspector keeps answering `ERROR` holds no charge
but can block every waiter that sorts after it, in lower priority classes too,
until its admission wait expires. The book fails closed; package C may add an
explicit recovery or retry policy.

Source: P-fd-05 review r1 Low 2 and controller ruling.

## FD-053 Prevent overlapping authenticated group prefixes

**State:** FIXED IN THIS BRANCH (C3a). **Priority:** P2. **Filed:** 2026-11-26.

The current id check is textual: group `ops` can claim `ops-ci-run-1`, which
also has a valid-looking prefix for group `ops-ci`. `agent_policy._identities`
rejects a policy with overlapping groups; the `/1` id grammar remains
unchanged.

Source: P-fd-05 C2 controller ruling for FU12 group-prefix ambiguity.

## FD-054 Bound every call made under the admission queue lock

**State:** FIXED IN THIS BRANCH (C3a). **Priority:** P1. **Filed:** 2026-11-26.

`capacity_provider`, `legacy_jobs_provider` and the Docker `inspector` run while
`queue.lock` is held, and that flock blocks without a timeout. One hung call
stops every submit, completion, status, cancel and wait expiry, so a merge gate
waits forever and a finished job keeps its charge. C3a wraps each call in a
single-outstanding daemon worker with the positive `agent.toml.query_timeout_s`:
capacity and legacy-list timeout to 75, inspector timeout to `ERROR`. A timed
out worker never owns `queue.lock`; later calls cannot create an unbounded
backlog behind it.

Source: P-fd-05 C2 review r2 M-2.

## FD-055 Stray charged record after an unconfirmed rollback

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-26.

`_atomic_new_json` unlinks the path even when the write failed before the rename,
and the wait loop does not look for an existing record before admitting. If a
rollback cannot be confirmed, the waiter counts the stray record against itself
and expires with "never started" while the record stays charged. Unlink only
after a successful rename, and check for the record inside the loop.

**Partly done (2026-11-29):** a write failure positively before the rename leaves
the target untouched, and at expiry a waiter returns a record for its own request
instead of reporting "never started". **Still open:** the wait loop counts the
request's own leftover record against it, so when the capacity fits the charge
once but not twice the waiter expires, a job caller gets 70 ("executor has no
state") and nothing in the product releases the charge. Returning the record from
the loop was rejected in review: it removes the recovery that admits again over
that record. Wanted: leave the request's own unlocked record out of the fit and
admit over it. Also open: a BaseException before the rename, or a failed removal
of the temporary file, still takes the rollback. Close when: a test with that
capacity admits with a handle.

Source: P-fd-05 C2 review r2 L-5.

## FD-056 Wait deadline is not rechecked under the lock

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-26.

The wait loop checks its deadline before it takes `queue.lock`, so a decision
delayed by lock contention can admit after the deadline. Harmless for an
in-process caller; the socket agent must handle a late grant.

Source: P-fd-05 C2 review r2 L-6.

## FD-057 Admission subprocess tests: no timeout, weak two-process case

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-26.

A stalled child hangs the test run instead of failing it, and the two-process
admission test detects a missing lock only when the interleaving is unlucky. It
cannot fail spuriously.

Source: P-fd-05 C2 review r2 L-8.

## FD-058 Preserve queue order when merge gates pass an aged reservation

**State:** FIXED IN THIS BRANCH (C3a). **Priority:** P1. **Filed:** 2026-11-27.

`AdmissionBook._queue_allows` stops its scan as soon as it finds the aged
reservation holder. It could therefore miss a fitting merge-gate waiter that
must precede the candidate being polled, allowing admission order to depend on
which waiter reacquires `queue.lock` first. `_queue_allows` now continues
collecting queue-order blockers after identifying the reservation holder. The
holder remains the first aged, statically eligible waiter; admitted merge gates
may pass it only in the already-defined queue order. A regression test proves
that the second fitting merge gate cannot pass the first while the aged holder
is non-fitting.

Source: P-fd-05 C3a controller ruling for FD-058.

## FD-059 PSI-aware admission prediction

**State:** OPEN; design only, not implemented. **Priority:** P1. **Filed:** 2026-11-27.

The proposed sustained refusal uses `psi.memory.full_avg60_pct >= 10`; the 10%
threshold is operator-specified and has no supporting measurement yet. A missing
or unreadable full-avg60 value must refuse rather than become zero. This is
separate from the configured `policy.psi_refuse_some_avg10` check against
memory `some avg10`, and from the existing full-`avg10` admission check.

The predictive rule has no model or reclaimable-memory input today. It needs
`memory.available_bytes` (MemAvailable from `/proc/meminfo`, bytes), a separately
defined non-overlapping reclaimable-memory input (source unresolved, bytes),
`resources.declared_peak_bytes` (submitter declaration, bytes), or measured job
warm use (`memory.current - memory.stat[inactive_file]`, cgroup v2, bytes), and
`psi.memory.full_avg60_pct` (`/proc/pressure/memory`, percent). C3a must not
invent a prediction or treat missing facts as zero. The design requires an
observation-only calibration against real PSI and warm-use outcomes before any
predictive refusal is enabled; no coefficients, sample counts, or error bounds
have measurement support yet.

The pressure response is also design only. Estimate an actual RAM shortfall
from `psi.memory.{some,full}_avg{10,60}_pct` (`/proc/pressure/memory`, percent),
`memory.available_bytes` (`/proc/meminfo:MemAvailable`, bytes), refault evidence,
and admitted-job working sets (cgroup v2 `memory.current -
memory.stat[inactive_file]`, bytes). `host-facts/2` does not collect refault
counters or per-job working sets; the refault source and fact shape remain
unresolved. Select one freeze candidate whose freeze can cover the measured
shortfall, preferring the most recently admitted job when it covers it. Never
freeze all dev work or all jobs considered causal; `wings` and the game server
are never candidates. No formula, threshold or measurement-free constant is
chosen.

Thaw one job at a time only after the cause changes: a job finishes or freed
memory covers the frozen job's working set. Do not thaw because a pressure
number crosses a threshold. A freeze preserves the job and its charge; it does
not automatically stop, tear down, reschedule or move it. Moving depends on
progress, whether partial results resume, and another host being idle; fleetd
decides. If other hosts are busy, retain a `frozen-queued` state on the current
host.

This refines DESIGN §3.3's `memory full avg10 >= 3` admission-only sentence and
§3.5's frozen-time stall sentence. It clarifies that §4.3's cancel/TERM thaw and
stop sequence requires explicit cancellation or TERM, not a pressure freeze;
§3.4's `frozen_units > 0` check remains an admission refusal only.

Source: operator ruling for P-fd-05 C3a subtask 6 (2026-11-27).

## FD-060 Granted lease never binds while its connection stays alive

**State:** FIXED IN THIS BRANCH (C3a). **Priority:** P2. **Filed:** 2026-11-27.

The required positive `agent.toml.lease_bind_timeout_s` bounds the complete
bind frame from grant on the monotonic clock; trickled bytes do not extend the
deadline. Expiry tombstones before inspecting the exact name, releases the
charge only on confirmed absence, and keeps it on inspector error or presence.
The client receives an error and the connection ends. Late create attempts are
refused by the tombstone. The deadline ends when the bind frame completes.

Source: P-fd-05 C3a fix round 2 controller ruling (2026-11-27).

## FD-061 Persist executor result details for terminal status

**State:** FIXED IN THIS BRANCH (C3b-1). **Priority:** P2. **Filed:** 2026-11-27.

C3b-1 writes `verdict`, `exit_code`, `lane`, `api`, `collected_at`,
`result_sha256` and `result_size` into the durable terminal record before
removing the admission charge. `status` returns those details after restart.
Old C2 records remain readable; absent executor fields remain unknown. Cancel
of a terminal record remains a refusal. Completion-write failure leaves the
charge in place.

## FD-062 Retain and garbage-collect host upload objects

**State:** FIXED IN THIS BRANCH (C3b-2; collection is opt-in). **Priority:** P2. **Filed:** 2026-11-27.

C3a bounds aggregate stored and in-flight upload bytes with
`policy.max_upload_store_bytes`. C3b-2 adds host-opt-in collection, preserving
objects referenced by durable job request records, protecting group bundles
until each job has a valid terminal admission record, and coordinating with
active uploads. Collection preflights both cap and disk-floor deficits and
deletes nothing when the reclaimable set is insufficient. A disk-floor breach
alone still refuses without collection. Re-uploads remain charged. There is no
expiry or quota default. A durable `request.json` published before admission
but left without a book record continues protecting its named objects and its
group's bundles; if submission never reaches a terminal book record, protection
can persist indefinitely. Valid requests remain classifiable regardless of
executor/worker output files beside `request.json`; only missing-request job
directories use the strict writer-shape allowlist.

Source: P-fd-05 C3a round 2 controller ruling (2026-11-27).

## FD-076 A client upload can be collected before its delayed submit

**State:** CLOSED; REMAINING WINDOW DOCUMENTED. **Priority:** P2. **Filed:** 2026-11-28.

With collection enabled, each `in.bundle` put (including a repeated put)
atomically records under the upload-store lock, in a private state directory
outside `uploads/`, the same-group job ids whose `request.json` is published at
that moment. Collection requires both the existing all-jobs-terminal rule and
a valid record with at least one terminal same-group job absent from that list.
Missing, malformed, unreadable, or non-private records keep the bundle and do
not refuse collection; removing the bundle also removes its record. A bundle
with no later submit, or without a usable record, stays until manual removal
and counts against the cap; over-cap refusal reports its held bytes. The
remaining window is that another same-group job submitted between a put and
its own submit can make the bundle collectable once every group job is
terminal. Seed, dev and candidate objects retain today's behavior: they may be
collected before submit, submit refuses by name, and the client re-uploads.
That behavior is by design. A missing bundle still is not detected by submit
and checkout can fail with `CHECKOUT_FAILURE`. `have` remains the repo-checkout
ref listing. A replay collected while its body streams is republished at
commit or refused.

Source: P-fd-05 controller rulings FD-076 (2026-11-28).

## FD-063 Incrementally count large Assay progress files

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-27.

C3a bounds the Assay candidate-count scan to the opened file's 8 MiB snapshot.
Larger progress files report `done: null` with a reason rather than making the
host rescan an unbounded JSONL history on every progress request. A future
incremental design must preserve duplicate candidate de-duplication and the
no-follow descriptor safety of the current reader. No checkpoint format or
retention policy is defined here.

Source: P-fd-05 C3a fix round 2 controller ruling (2026-11-27).

## FD-064 Legacy job directories without EXIT remain charged after host reboot

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-27.

The admission provider charges every entry in `legacy_jobs_dir` without a
regular `EXIT` marker. If a host reboots while a legacy `run-job` command is
running, the command may never write that marker, so the directory continues
to consume its legacy RAM and planned-core charge after reboot. This package
does not infer completion or remove the directory; someone must remove the
stale directory for its charge to clear. Restart recovery and cleanup are
separate work.

Source: P-fd-05 C3b-2a controller ruling (2026-11-27).

## FD-065 Legacy-job scan observation and directory retention

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-27.

The admission scan lists the pinned `legacy_jobs_dir` twice and checks that the
configured path still names that directory. It does not coordinate with
`scripts/netcup/runner/run-job`, which does not take `queue.lock`: a job created
after the final listing is not seen until the next admission observation. The
jobs-directory owner is trusted to manage its own `EXIT` markers. Completed
job directories remain in the namespace and count toward
`MAX_LEGACY_JOB_ENTRIES` (65,536); an operator must prune them before the
ceiling or admission refuses with 75. No cleanup or writer protocol is part of
this package.

Source: P-fd-05 C3b-2a controller ruling F2/F5 (2026-11-27).

## FD-066 Docker process creation is synchronous and uncancellable

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-27.

`subprocess.Popen` creation is synchronous. While it is blocked, the caller
cannot cancel it, and the admission thread may remain occupied after its
`query_timeout_s` outer wait has refused. If creation later returns, the
provider immediately signals the new process group and makes a bounded reap
attempt. The deadline still bounds output collection, reaping and the answer
from the outer admission call; it cannot bound process creation itself.

Source: P-fd-05 C3b-2a fix round 2 controller ruling R2-2 (2026-11-27).

## FD-067 Close the short-lane event-observation race before enabling the executor

**State:** OPEN; BLOCKER BEFORE ENABLEMENT. **Priority:** P1. **Filed:** 2026-11-27.

The worker follows the host-owned event file while Run-Gate is running and
inspects and durably records each `lane-started` observation. If Run-Gate removes
a very short-lived container before the worker can inspect it, the observation
is an ERROR and the job cannot PASS. Close this race in Run-Gate or establish an
equivalent host-observable handoff before enabling executor submissions. Do not
relax the identity or checkout-mount checks. Keep the global `executor_enabled`
policy false until this item is closed and Run-Gate revision 78 is released and
deployed, and until the live retain and removal run on a host of FD-097 has
passed, the requested-but-unconfirmed case of FD-104 has been checked and the
FD-109 check made (first enablement is allowed only on a host whose recorded
`guard_present` is false, measured on thrashguard's own config path (see the
guard-presence section in `docs/CONSUMERS.md`); with presence true or unknown a
cancel, the log ceiling
and the checkout ceiling cannot stop a running lane, so the executor must not be
enabled there). **Ruling 2026-12-01 (main controller): the one exception is the
acceptance run on one named test host under `docs/CONSUMERS.md` "First enablement
of the executor on one test host" — that run counts as an enablement, its presence
record, submitters check and set-back come first and last, and the key is false
again at its end whatever the result.** FD-067 stays OPEN until release, deploy
and close-out. FD-068 blocks only exec mode since the lane mode refusal
(main controller ruling 2026-11-29).

Slice FD-s1 (consumer tolerance) is implemented: the executor event reader
accepts exactly four `lane-started` key sets (required, `+reason`, `+retain`,
`+reason+retain`), validates `retain` as a real boolean when present, and still
refuses every other shape; nothing acts on `retain` yet. FD-067 stays OPEN for
the remaining slices (Run-Gate emission, retained removal, and the close-out).

Slice FD-s2 is implemented: floor 25.11.0, the bare-flag probe before checkout, and the flag on every lane command. Enabling needs run-gate 25.11.0 or later released and deployed, slice FD-s4, and the FD-097 live run, the FD-104 requested-but-unconfirmed check and the FD-109 check (first enablement is allowed only on a host whose recorded `guard_present` is false, measured on thrashguard's own config path (see the guard-presence section in `docs/CONSUMERS.md`); with presence true or unknown a cancel, the log ceiling and the checkout ceiling cannot stop a running lane, so the executor must not be enabled there). The one exception to keeping the key false until FD-067 is closed and FD-097 has passed is the acceptance run on one named test host under `docs/CONSUMERS.md` "First enablement of the executor on one test host", whose key is false again at its end whatever the result and which closes FD-067 only by the release, the deploy and the close-out after it; enablement of a second host additionally needs FD-130's supported release path.

Slice FD-s3 is implemented (tests and docs only): the live worker's removal runs before admission completion, proven by tests that fail if the removal or the ordering breaks; an exec binding is never removed: teardown skips it, and the persistent runner exists before the job, so it cannot carry the job's `run-gate.job` label (the label sweep itself does not look at the mode). FD-067 stays OPEN for FD-s4 (recovery removal). Host-mode retention is unchanged.

Slice FD-s4 is implemented: dead-worker recovery removes the stopped retained containers its event file names, after the full container proof, before it releases the charge; a failed proof keeps the job blocked. Closing FD-067 is the main controller's decision.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for H3 (2026-11-27).

## FD-068 Persistent exec cancellation cannot prove the in-runner process stopped

**State:** OPEN; blocks only exec mode. **Priority:** P1. **Filed:** 2026-11-27.

The executor cannot prove that terminating the local `docker exec` client stopped
the process inside a persistent runner. Cancellation of `mode = "exec"` and an
end without the Run-Gate verdict proof therefore retain the checkout, containers
and admission charge. Define and test a host-observable stop protocol before
allowing either path to finalize. Limit: an ephemeral lane whose script calls
run-gate indirectly cannot be detected before start. Exec-mode lanes are refused
before runner start while this item is open (main controller ruling 2026-11-29);
the refusal proves nothing about an in-runner process. The same refusal also
covers a request whose `extra_argv` holds `--worktree` or `--project` (or an
abbreviation) or whose `env` names `PATH`, `HOME` or a `PYTHON*`, `LD_*` or
`GIT_*` variable, a project below an intermediate `run-gate.root.toml`, a
project `.` that does not declare the lane and its environment in its own
`run-gate.toml` (an assay lane there without its own `assay_command` also needs an `[assay]` `command` in that file, because Run-Gate takes an inherited one for project `.` from a root config above the job checkout, which fleetd does not read), and an assay lane that inherits an `[assay]` command invoking
run-gate, because Run-Gate could resolve another lane or mode. The global
`executor_enabled` policy stays false until FD-067 is closed and Run-Gate
revision 78 is released and deployed, a live retain and removal run on a host
has passed (FD-097), the requested-but-unconfirmed case has been checked
(FD-104: its charge is retained with no supported release; its retention is
accepted for the first enablement on one test host, and FD-130's supported
release path is required before enablement beyond that one test host) and the FD-109 check made (first
enablement is allowed only on a host whose recorded `guard_present` is false,
measured on thrashguard's own config path (see the guard-presence section in
`docs/CONSUMERS.md`);
with presence true or unknown a cancel, the log ceiling and the checkout ceiling
cannot stop a running lane, so the executor must not be enabled there). The
acceptance run on one named test host under `docs/CONSUMERS.md` "First enablement
of the executor on one test host" is the one exception to that rule; the key is
false again at its end whatever the result.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for H4 (2026-11-27).

## FD-069 Same-uid host lanes can modify the host-owned Run-Gate event file

**State:** OPEN; transport limit. **Priority:** P1. **Filed:** 2026-11-27.

The event file is outside the checkout and inaccessible to the lane container,
but a host-mode lane runs as the configured runner uid that owns the file. It can
rewrite that file and influence event binding. Before host-mode submissions are
enabled, move event ownership behind a host-only writer or provide an equivalent
mechanism that preserves the Run-Gate event contract. Even after the FD-067 and
Run-Gate revision 78 rollout conditions are met, host-mode lanes are refused
before runner start until this item is closed and a later change lifts the
refusal. Host-mode started lanes
stay charged until FD-069 closes: recovery does not release them.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for M6 (2026-11-27).

## FD-070 Verify exec checkout mount against a persistent runner

**State:** OPEN; live probe required. **Priority:** P1. **Filed:** 2026-11-27.

The executor keeps the strict requirement that the inspected persistent runner
has a bind mount whose source is this job's checkout. No real persistent runner
has been probed to establish that the configured runner can satisfy that
per-job source. Keep exec-mode enablement behind a live acceptance probe; do not
weaken the mount check. Exec-mode lanes are refused before runner start until
this probe and FD-068 are complete and a later change lifts the refusal; the
FD-067 and Run-Gate revision 78 rollout conditions apply too.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for M7 (2026-11-27).

## FD-071 Preserve store collection failure detail in the host result

**State:** FIXED IN THIS BRANCH (C3b-1). **Priority:** P2. **Filed:** 2026-11-27.

An `archive-store` pack failure is returned as final
`collection.status = "failed"` with its per-store `pack-failed` details. That
pack failure is not retried; terminal completion may proceed and the lane
verdict remains unchanged. Other retryable worker finalization failures retain
the job and charge while the worker retries.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for L5 (2026-11-27).

## FD-072 Bind Run-Gate repository and project labels to the request

**State:** FIXED IN THIS BRANCH (C3b-1). **Priority:** P2. **Filed:** 2026-11-27.

Container binding requires the `run-gate.repo` and `run-gate.project` label
values to equal the authenticated request, in addition to requiring the full
Run-Gate label set. This prevents a correctly named job/lane/commit container
from another repository or project from satisfying the binding.

Source: P-fd-05 C3b-1 fix round 1 controller ruling for L2 (2026-11-27).

## FD-073 Carry the authenticated current main OID for main-based lanes

**State:** OPEN. **Priority:** P1. **Filed:** 2026-11-28.

The executor deletes `main` and `origin/main` imported from a host seed because
the seed does not authenticate the controller's current main value. A lane
whose effective base is `main` or `origin/main` is refused unless the request
already carries an explicit base commit. Extend the authenticated request with
the controller's current main OID and verify that commit before supplying those
refs to a checkout. Until then, main-based lanes without an explicit request
base remain unavailable.

Source: P-fd-05 C3b-1 fix round 2 controller ruling F2 (2026-11-28).

## FD-074 Recover jobs after the scoped worker dies or the host reboots

**State:** SLICE 1 DONE; slice 2a bounded scan DONE, publication recovery remains open. **Priority:** P1. **Filed:** 2026-11-28.

Slice 1 recovers at most one eligible dead-worker job per `serve`
reconciliation tick. A pass lists the admitted and completed record names,
reads each readable admitted record that has no terminal record, and sorts and rotates
that list by `job_id`; only `resume_job` attempts are capped at 16 per pass.
Listing and reading still grow with job history. A
null `job_id` cannot stall the cursor: `admitted_job_records` reads each record
that has no terminal record with `expected_id=file stem` and skips unreadable or
invalid ones silently, so such a record is not listed. It reacquires the job flock,
validates matching state/request records, proves the exact scope stopped, and
uses the worker's strict final event reader to require one last verdict for the
request lane plus consistent observations and read-only inspections of exact
container IDs. A shared budget of three times `query_timeout_s` is checked
before the scope query and every inspect; a job that exceeds it stays charged.
Preterminal finalization safely resumes after interruption, and only durable
terminal completion releases the charge. Containers and checkouts remain on
disk; failed proofs set `recovery_blocked_reason` only when it changes.
Recovery does not run through forced-command. Slice 2 remains open for
ambiguous starts, jobs without confirmed start, dead lanes without verdict
events, terminal records with unfinished result or state publication (FD-081),
remaining reboot cases, and cleanup of leftover containers and checkouts.

Original filed scope, now split between completed slice 1 and open slice 2: If the worker process dies or the host reboots after a lane may have started,
the durable admission charge can remain while the scope, lane process or
container needs stop proof. C3b-1 does not reconnect to or reap that work. C3b-2
must discover the durable job, re-establish ownership, prove all processes and
job containers stopped, finalize the terminal record, and only then release the
charge. Do not infer safety from an expired process handle or reboot alone.

Slice 2 must handle an ambiguous lane-start interruption outside
the `OSError`/`ValueError` cases that prove no child was created. When the start
call did not return a process handle, C3b-1 records
`lane-start-outcome-uncertain-no-worker-handle`, leaves the job stopping and
charged, and exits rather than waiting for an exit status that no process can
write. Recovery must discover the actual scope and job containers, prove they
are stopped, and then finalize or retain the charge on failed proof.

Source: P-fd-05 C3b-1 fix round 2 controller ruling F5 and round 3 controller
ruling C2 (2026-11-28).

## FD-080 Bound the per-tick admitted-job recovery scan

**State:** FIXED in FD-074 slice 2a. **Priority:** P2. **Filed:** 2026-11-28.

`recover_jobs()` calls `resume_job` for at most 16 admitted records per pass.
If all 16 are held/skipped, the cursor advances to the last tried record, so
later records receive a turn on a subsequent pass. A pass that tries fewer
than 16 records keeps its prior behavior. A null `job_id` cannot stall the
cursor: `admitted_job_records` reads each record that has no terminal record with
`expected_id=file stem` and skips unreadable or invalid ones silently, so such a
record is not listed.

Each pass lists admitted and completed record names, reads each listed
readable admitted record that has no terminal record, and sorts and rotates that list.
Only the `resume_job` attempts are capped at 16; listing and admitted-record
reads grow with job history. This is the accepted FD-080 cost.

## FD-081 Finish unfinished publication after a durable terminal record

**State:** OPEN, parked (not merged). **Priority:** P2. **Filed:** 2026-11-28. **Links:** FD-112.

This was part (b) of FD-074 slice 2a. If the process dies between writing the
durable terminal record and publication, `result-pending.json` stays unrenamed,
`terminal-pending.json` may remain, and `state.json` keeps a non-final state;
the admission charge is already released.

An attempt is on the local, unmerged branch `core-fd074s2b`, head
`fa91a9238a569afbd3bce17a74764a2297a3814a` (base `335b2ba57`). Open there: one
new test fails with `NameError` (`tests/test_recovery.py` near line 687); branch
194->196 of `recovery.py` is uncovered; the behavior is not documented. It has
had no independent review, which must include the narrowed `except Exception`
in `_scope_stopped` (also used by `recover_jobs`).

FD-112 is the same publication window on the now-live completion path: a
worker death between the durable terminal record and the
`result-pending.json` -> `result.json` rename (`executor_worker.py:3859-3866`).
Both entries share one window, which starts after the durable terminal record
with the charge already released: `result-pending.json` stays unrenamed,
`terminal-pending.json` may remain, and `state.json` keeps a non-final state.
This entry is the recovery-side attempt that repairs that window; it starts
from completed job records (`AdmissionBook.completed_job_ids`) and does not
remove containers.

## FD-075 Bound total lane log bytes and summary scan

**State:** CLOSED. **Priority:** P1. **Filed:** 2026-11-28.

`agent.toml.lane_log_max_bytes` defaults to 268435456 and accepts only an
integer from 1048576 through 4294967296. The worker drains the merged stdout
and stderr pipe and writes at most that many bytes to `lane.log`. On the first
overflow it discards further output while requesting the existing worker stop
path; after stop proof, finalization binds ERROR with
`lane-log-limit-exceeded`. A `lane.log` write failure also drains and discards
remaining output, requests the same stop path, and reports
`lane-log-write-failed: ...`. A pre-existing cancellation retains CANCELLED
precedence. If stop cannot be proven, the existing stopping/charged behavior
applies. A post-start drainer creation, start, or pipe-reader bootstrap failure
preserves the live process handle, requests stop, closes the captured stdout
pipe and duplicate log descriptor, and reports `lane-log-setup-failed: ...`
after stop proof. A stop request that already observes exit records that status
once and does not restore `running` state. The drainer exits after a bounded
pipe-capacity drain when the lane process exits. `_last_lane_summary` uses raw
chunks and counts all fetched bytes against the ceiling. There is no lane
runtime limit.

The lane can still create arbitrary files in its checkout; FD-077 closes this
with a repeated supervisor measurement, not a kernel quota. FD-078 tracks the
residual need for kernel enforcement.

Source: P-fd-05 controller rulings FD-075 (2026-11-28).

## FD-077 Lane-controlled checkout files have no aggregate storage ceiling

**State:** CLOSED; DETECTION BOUND. **Priority:** P2. **Filed:** 2026-11-28.

A root supervisor measures the job checkout repeatedly while its lane runs,
including the root directory's allocated blocks, and binds ERROR after stop
proof if a configured allocated-byte or entry ceiling, or supported depth, is
exceeded. Both ceilings are opt-in with no defaults:
`checkout_max_bytes` accepts 1048576 through 1099511627776, and
`checkout_max_entries` accepts 1024 through 16000000. The final synchronous
measurement catches growth after the last pass. `checkout_scan_interval_s`
defaults to 30 and accepts 1 through 3600; after each walk, the monitor waits
for the greater of this interval and nine walk durations. A job checkout is
removed by a link-safe helper without the generic tree entry, listing-size, or
depth bounds.

This bound is detection by repeated measurement, not a kernel-enforced quota.
A lane can overshoot by what it writes during one walk, the scan pause, and the
stop interval; overshoot grows with the interval and slow walks. Files deleted while still open and writes outside the checkout
(container layers, other mounted paths, or host paths) are not counted. The
metadata-only walk by the root supervisor is the exception to “drops privileges
for every step that touches checkout content.” Ceilings are per job. FD-078
tracks the residual need for a kernel-enforced hard bound. After each completed
walk, the supervisor polls that the checkout name still identifies the held
directory; a rename and restore between scans is not detected. If replacement
is detected, cleanup removes what is at the checkout name and leaves the moved
directory on disk. FD-079 tracks the broader residual that a runner-user lane
can write outside its checkout.

An exceeded ceiling, failed walk, or moved/replaced checkout publishes a
`checkout-storage-*` reason and requests normal stop. After stop proof, the job
records terminal ERROR and the lane exit status. Without stop proof it remains
stopping and charged.

Source: P-fd-05 FD-075 implementation inspection (2026-11-28).

## FD-078 Kernel-enforced quota for a hard checkout storage bound

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-28.

FD-077 detects a checkout ceiling breach with repeated host metadata walks but
does not prevent allocation. A kernel-enforced per-job quota is needed to
remove overshoot during scans and stop, and to provide a hard storage bound.

Source: P-fd-05 FD-077 residuals (2026-11-28).

## FD-079 Runner-user lane can write outside its checkout

**State:** OPEN; RESIDUAL. **Priority:** P2. **Filed:** 2026-11-28.

FD-077 polls after completed walks that the checkout name still identifies the
held directory. A rename followed by restore between scans is not detected. On
detection, the worker requests normal stop and binds ERROR after stop proof
with the published `checkout-storage-unmeasurable` reason; without stop proof,
the job remains stopping and charged. If a replacement directory is at the
checkout name, cleanup removes it and leaves the moved original on disk. If a
non-directory replacement is at the name, cleanup unlinks only the entry
without following it; a symlink target is untouched. A lane running as the
runner user can also write outside its checkout; those files and
container-layer or other mounted writes are outside FD-077's measurements.
Eliminating this residual requires an ownership or isolation redesign.

Source: P-fd-05 FD-077 review ruling (2026-11-28).

## FD-082 — FD-s1 review lows: prose reflow and two missing test neighbours

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-29.
**Links:** FD-067, FD-074, FD-080, FD-081.

From the FD-s1 review (`/home/vscode/core-runs/fd067-s1-review.md`; file these
with the next fleetd CODE branch):

- **S1-L1:** reflow the "readable" paragraphs
  (`docs/DESIGN-GUIDE.md` ~363-365, `docs/SPEC.md` ~229-230); the backlog
  ~1400/~1447 neighbour sentences still say "reads each record", and two
  edited lines are over-long. The wording must keep the fact that
  `admitted_job_records` skips unreadable or invalid admitted records silently.
  Fixed.
- **S1-L2:** `test_event_reader_rejects_an_extra_lane_started_field` is now a
  subset of `test_event_reader_refuses_unknown_lane_started_key`; whether to
  remove the subset needs a main ruling before it is touched. Ruled by main 2026-11-29: removed; covered by case `{"retain_extra": True}` of
  `test_event_reader_refuses_unknown_lane_started_key`. Fixed.
- **S1-L3:** no test carries a retain-bearing `lane-started` event through
  observation save, `_container_proof` and `_bind_container_events`. Fixed. The
  new test does not exercise removal ownership of a retained container (FD-067
  slices s3/s4).

Source: core-rgs1 run 5 (2026-11-29), from the FD-s1 review notes.

## FD-083 — FD-s1 review low: `retain` is never paired with an invalid neighbour field

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-082, FD-067.

From the same FD-s1 review:

- **S1-L4:** no case pairs `retain` with an invalid `reason`, `adopted` or
  `image_id`, so the accepted key sets in
  `docs/DESIGN-FD-067-short-lane-observation.md` 3.1 are not all exercised
  against a bad neighbour value. Add one case per neighbour.

Fixed by `test_event_reader_refuses_retain_beside_invalid_field`, which pairs
`retain=True` and `retain=False` with each of the invalid `container_id`,
`reason`, `adopted` and `image_id` values.

Source: core-rgs1 run 5 (2026-11-29), from the FD-s1 review notes.

## FD-084 — `_select_run_gate` cannot fall back when a version query fails

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-067.

The real runner turns a timeout or OSError of `run-gate --version` into
AdmissionError(QUEUED_WITHDRAWN), so `_select_run_gate`'s `except (OSError,
SubprocessError)` never tries the fallback binary and the job does not report
PREREQUISITE_MISSING. Found while building FD-067 slice 2; unchanged by it.

Done: the `--version` query also catches `AdmissionError`; when its `__cause__`
is an `OSError`, `subprocess.SubprocessError` or `DockerInspectionError`, that
binary is recorded as rejected and the next candidate is tried, and an
`AdmissionError` with any other cause is re-raised unchanged. The unreachable
fallback and the missing PREREQUISITE_MISSING are both covered by tests, one of
them through the real `SubprocessRunnerCommands`.

Source: FD-067 slice 2 implementation (2026-11-29).

## FD-085 — FD-s2 review lows: `--` in extra_argv, repo-root re-open, probe sentence coupling

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-067.

- S2-L2 (predates FD-s2): `agent.toml.extra_argv` is checked for allow-list
  membership only. An allowed `--` token makes Run-Gate read the retain flag and
  the event pair as lane arguments, so the lane runs without job events and the
  executor fails it afterwards.
  Done 2026-11-30: submit refuses a `--` element with exit 2 before any request
  record or admission charge, and the worker refuses it before the lane starts.
  The other bullets stay open.
- S2-L3: `_open_repo_root` runs twice per job. The second open is a new path
  lookup, not an identity check against the directory the probe used, and a
  failing close of the previous descriptor would leak the new one.
- S2-L4: the probe matches Run-Gate's refusal sentence byte for byte. Rewording
  it in Run-Gate makes every host refuse although the version floor is met.
- S2-L1 residual: the generic job-container cleanup waits without a deadline
  while a job container is running. FD-s3 must not widen that with retention.

Source: FD-s2 review (2026-11-29).

## FD-086 — FD-s3 review lows: re-enumeration arm and test helper cleanup

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-067.

- S3-L3: the fake Docker ties an empty enumeration to the removal, so no case
  returns the id once more after a successful `rm` and checks the second removal
  and re-query before admission completion.
- S3-L4: `_finalize_scenario` can raise after `_ready_worker` opened the worker's
  descriptors and has no cleanup of its own.

Source: FD-s3 review (2026-11-29).

## FD-087 — FD-s4 review lows: partial-removal record, checkout path source, untested proof arms

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-067.

- S4-L1: a recovery tick that removes a retained container and then refuses
  records no `removed_container_ids`; the job log line is the only trace, and a
  removal whose following budget check or inspection fails is not logged either.
- S4-L3: recovery derives the checkout path from the job id instead of reading
  `checkout.json`; a changed checkout placement would block every retained job.
- Untested: a non-string or relative mount `Destination`, a retained id whose
  `State` has no `Running` key or is not a mapping, a shard-form member lane,
  two retained lanes that both pass, and a completing tick after a partial removal.

Source: FD-s4 review (2026-11-29).

## FD-088 — Late cancel reads ERROR on a prerequisite refusal; `--` in `extra_argv`

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-068.

- A cancel that arrives between the last cancel checkpoint and a prerequisite refusal ends `failed` / `ERROR` instead of
  cancelled. Nothing starts and the charge is released.
- A host allow-listed `extra_argv` containing `--` would turn the worker's appended `--event-file` and `--job-id` into lane
  arguments. Not a mode change; the allow-list is host-owned.
  Done 2026-11-30: submit refuses a `--` element with exit 2 before any request record or admission charge, and the worker
  refuses it before the lane starts. The late-cancel bullet stays open.

Source: FD-068 review (2026-11-29).

## FD-089 — Agent status and cancel refuse every admitted job

**State:** FIXED. **Priority:** P1. **Filed:** 2026-11-29. **Links:** FD-067.

`AdmissionBook._admit_locked` writes schema `fleet-admission/1`
(`admission.py:1224`), but `AgentAdmission.status` and `.cancel` accept only
`fleet-admission-job/1` (`agent_admission.py:436` and `agent_admission.py:467`)
and answer "is not an admitted job" for every record the book actually writes.
The tests build fake records under the second name (`tests/test_agent_admission.py`,
`tests/test_recovery.py:74`), so none of them sees the mismatch. Reproduced on a
gate host by the tests of commit a7387a7ef. Fix before `executor_enabled` is ever
set.

Close when: a test admits a job through `AdmissionBook` and `status` and `cancel`
accept it.

**Done (2026-11-29):** `admission.py` writes the module constant
`ADMITTED_JOB_SCHEMA` (`"fleet-admission/1"`) and `_admit_locked` uses it; `agent_admission.py`
imports it and refuses a record only when its schema is in
`_ADMITTED_JOB_SCHEMAS` (`ADMITTED_JOB_SCHEMA` plus `fleet-admission-job/1`, kept
for existing tests, FD-091), so the two new tests of a7387a7ef pass and status
and cancel still refuse a lease record with exit 2 and answer exit 70 without a
configured executor. No charge is released by either verb.

Source: FD-055 fix review (2026-11-29).

## FD-090 — Run-Gate selection leftovers

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-084.

- In `_prerequisites` (`executor_worker.py:1908-1915`) the `admission show` query
  catches only `OSError` and `subprocess.SubprocessError`, so the real runner's
  `AdmissionError` (`executor_worker.py:261-262`) exits 75 instead of
  `PREREQUISITE_MISSING`.
- A candidate whose retain probe fails does not try the next candidate
  (`executor_worker.py:1786`).
- A runner failure on every candidate reads as `PREREQUISITE_MISSING`
  (`executor_worker.py:1790`).

Source: FD-084 review (2026-11-29).

## FD-091 — Unused admitted-job schema name still accepted

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-29. **Links:** FD-089.

Production writes only `fleet-admission/1` (`admission.py`'s
`ADMITTED_JOB_SCHEMA`). `fleet-admission-job/1` is accepted only because
`tests/test_agent_admission.py` and `tests/test_recovery.py` build fake records
with it, so `AgentAdmission.status`/`.cancel` keep a second name
(`agent_admission.py:36`) that no writer produces.

Close when: those tests build records with `fleet-admission/1` (needs the main
controller's approval to edit existing tests) and the name is removed from
`_ADMITTED_JOB_SCHEMAS`. The only producers of the second name are
`tests/test_agent_admission.py:595`, `:683`, `:714`, `:764`, `:797` and
`tests/test_recovery.py:74`.

Source: FD-089 fix (2026-11-29).

## FD-092 — Job state replaced the agent reply schema

**State:** FIXED. **Priority:** P1. **Filed:** 2026-11-29. **Links:** FD-089.

`AgentVerbService._envelope` (`agent_verbs.py:355-358`) built the reply as
`{"schema": AGENT_SCHEMA, "agent_version": ..., **fields}`, so a field named
`schema` in `fields` won. For `submit`, `status` and `cancel`, `fields` is the
executor state document, which carries `"schema": "fleet-host-job-state/1"`
(`executor.py:409`): the reply's top-level schema became the job state's own and
`AgentClient._validate_agent_response` (`agent_client.py:81`) refused it with
"host response schema mismatch", before any job data was read. No caller could
use these three verbs against a real executor. The tests of commits
4ed9186c8..8b2a2bb27 reproduce it on a gate host, the last one end to end
through the real client, server, service and executor.

Close when: submit, status and cancel replies keep `fleet-host-agent/1` and the
agent's `agent_version` while still carrying the job fields.

**Done (2026-11-29):** `_envelope` spreads `fields` first and sets `schema` and
`agent_version` last, so the envelope keys always win; the reserved `error`
refusal is unchanged, no caller passes `schema` or `agent_version` as a reply
field on purpose, and no other reply path (lease frames, the server's error
documents, `facts`'s nested `host-facts/2`) carries a top-level `schema` that
could overwrite the envelope. The three verbs now answer `fleet-host-agent/1`
with the job state fields, so `AgentClient` accepts them; nothing releases a
retained charge and the executor stays disabled.

## FD-093 — A job state reply larger than the frame cap answers exit 3 with no job data

**State:** FIXED. **Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-092,
FD-067; `docs/SPEC.md` "Host agent protocol" (64 KiB frame cap), the state-record
ceiling table, and the `submit`/`status`/`cancel` paragraph.

Fixed 2026-11-30: the three replies carry a closed, type-checked and
byte-bounded projection of the job document (`job_reply_fields`,
`agent_verbs.py`), so the reply stays under the frame cap whatever the state
document holds. The durable record is unchanged. The text below describes the
code before the fix.

`write_frame` refuses a body above `MAX_FRAME_BYTES = 64 * 1024`
(`agent_protocol.py:26`, `:214-216`) and `serve_connection` maps that `FrameError`
to the exit-3 error frame (`agent_server.py:334-336`). The job state document
that `submit`, `status` and `cancel` answer with is bounded at 1 MiB instead
(`_EXECUTOR_JSON_MAX`, `executor.py:34`, `:243-244`;
`MAX_STATE_RECORD_BYTES = _EXECUTOR_JSON_MAX`, `executor_worker.py:87`), with a
separate 256 KiB allowance for persisted `lane-started` observations
(`MAX_EVENT_OBSERVATIONS_BYTES`, `executor_worker.py:91`) and up to 128 events
(`MAX_EVENT_COUNT`, `:90`). A job whose `lane_event_observations`
(`executor_worker.py:2674`), `container_bindings` (`:4066`) or
`collection.store` (`:2956`) grow past 64 KiB is readable by `read_state`
(`executor.py:502-527`) but cannot be answered at all: every state reply carries
the whole document, so the caller gets exit 3 and no job data. For `submit` that
refusal can arrive after the job has started, because the reply is composed
(`agent_verbs.py:1469`) after `executor.start`.

Not introduced by FD-092's commits — the base built the same reply document —
but made reachable by them: before FD-092's fix `AgentClient` refused every
state reply, so no caller reached the frame cap, and every test of this path
stubs a small hand-written state (FD-096).

Close when: a reply may carry a state document above 64 KiB, either by raising
the reply cap and stating the value in `docs/SPEC.md` or by bounding what a
reply carries (for example omitting `lane_event_observations` from the reply
while the durable record keeps them). Settle before `executor_enabled` is ever
set; a live magnitude (a real completed job's serialized `state.json`) has not
been measured.

Source: FD-089/FD-092 review (2026-11-30, finding M-2).

## FD-094 — A missing executor job directory reads as a permission refusal

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-089,
FD-067, FD-100.

Fixed. An absent job directory raises exit 75 "executor has no state for job
...: the executor job directory does not exist, so whether the job started is
unknown"; a symlinked, non-directory, non-private or uninspectable one still
exits 2; `cancel` of a job directory without `state.json` exits 75 (it exited
2) and names the missing durable record. The second part is closed by FD-100: an
admitted job whose start was never requested (a durable `start_requested` of
exactly `false` and no live holder of the job lock) now gets its own reason,
"job '<id>' admitted, executor start never requested; ...", distinct from a
missing directory and from a tampered or unreadable record, and `cancel`
releases its charge. The remaining case, a requested-but-unconfirmed start,
keeps its charge with no supported release and is FD-104.

Agent submit creates the job directory and writes `request.json` into it before
admission, so a submit that stopped before the executor's first state write
normally leaves the directory: `status` answers "executor has no state for job"
and `cancel` "the durable state record is missing".

The text below describes the code before these changes.

`HostJobExecutor._job_dir(create=False)` (`executor.py:339-353`) checks
`path.is_symlink()`, then `not path.is_dir()` in the same test as the mode bits,
and raises `REFUSAL` (2) "executor job directory {id!r} is not private" for a
directory that does not exist at all. So a job the admission book admitted but
the executor never started (an agent restart between `book.submit` and
`executor.start`) answers `status` with exit 2 and that message, where
`AgentAdmission.status` intends exit 75 "executor has no state"
(`agent_admission.py:446-448`); `cancel` is stopped the same way before
`request_stop`'s own exit-2 refusal at `executor.py:492` is reached.

Separately, exit 75 does not distinguish the two conditions it is used for:
"admitted but never started" and a tampered or unreadable record
(`agent_admission.py:446-448`, `:479-483`) both answer `QUEUED_WITHDRAWN` with
one generic reason, so a caller whose own submit crashed before `executor.start`
is told the same thing as one whose state file was edited.

Close when: an absent job directory raises exit 75 "executor has no state for
job", `REFUSAL` stays for the non-private and non-directory cases, and the
never-started reason differs from the tampered-record reason.

Source: FD-089/FD-092 review (2026-11-30, finding L-3 and "Beyond the
questions" 3).

## FD-095 — The success envelope refuses only `error`

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-092,
FD-093.

Updated 2026-11-30. Closed: a `submit`, `status` or `cancel` reply copies only
listed job fields, so a state key `length`, `error` or `schema` never reaches
the frame (it is omitted, not refused by name), and `fetch` and `progress` keep
their body `length`. Open: a job reply has no discriminator for the state
document version, so a `fleet-host-job-state/2` writer would be invisible to a
client. The text below describes the code before this change.

`AgentVerbService._envelope` (`agent_verbs.py:355-360`) refuses only the key
`error` and then sets `schema` and `agent_version` last. Two other frame keys
are unguarded:

- A top-level `length` in a job state document would be read by the client as
a streamed body length (`agent_client.py:193`, `_read_body` at `:96-110`), so
the reply would fail with exit 3 "agent response body was truncated". No writer
produces it today (grep: `length` absent from `executor.py` and
`executor_worker.py`).
- The reply's top-level `schema` is always the agent's, so the state's own
`fleet-host-job-state/1` is dropped and a future `fleet-host-job-state/2` would
be invisible to a client reading the reply; the version change would show up
only as unknown `state` values (review "Beyond the questions" 8).

A guard must apply to state replies only: `fetch` and `progress` pass `length`
to `_envelope` on purpose, for the body they stream (`agent_verbs.py:1822-1825`,
`:1984-1997`).

Close when: a version-2 state document has its own discriminator in a reply.
Reserved frame keys of a state document are omitted by the job reply's closed
field list, not refused by name at the envelope (ruled design, 2026-11-30), and
`fetch`/`progress` keep their body `length`.

Source: FD-089/FD-092 review (2026-11-30, finding L-1 and "Beyond the
questions" 1 and 8).

## FD-096 — Test gaps on the admitted-job state reply path

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-089,
FD-092, FD-093, FD-094.

Updated 2026-11-30. Closed: the first two bullets. A `done` state document
written by the real worker finalizer, with lane event observations, reaches
`submit` and `status` replies, and a `fleet-admission/1` record with no executor
is asserted at exit 70 for `status` and `cancel`. Open: the third bullet, the
end-to-end server's fixed six connections.

- Only two state shapes ever reach a reply in the suite: `running` (the hand
copy `_EXECUTOR_STATE`, `tests/test_agent_verbs.py:3750-3762`) and `stopping`
(the end-to-end cancel). No reply test uses `starting`; it appears only in
executor and recovery tests that read `state.json` directly. No test drives a
`lane-starting`, `collecting`, `done` or observation-bearing document through `status` or
`submit` (review M-3), so a writer that adds a colliding top-level key
(`error`, `length`) or a size over the frame cap (FD-093) later in the
lifecycle would not be caught. Smallest addition: one case reading a document
produced by the real worker fixture (`tests/test_agent_executor.py::_ready_worker`)
or a `collecting`/observation-bearing variant of `_EXECUTOR_STATE` through
`service.handle("status")`.
- No test asserts exit 70 with a disabled executor for a record whose schema is
`fleet-admission/1`. The only disabled-executor exit-70 cases use the writer-less
`fleet-admission-job/1` (`tests/test_agent_admission.py:764`, `:797`), and the
`fleet-admission/1` cases pass an executor (`tests/test_agent_admission.py:1076`,
`:1093`);
`tests/test_agent_entry.py:236` covers only `submit`, whose refusal is exit 2
before any record exists. Add one case: a real book record plus
`executor=None`, status and cancel, exit 70.
- The end-to-end test serves a fixed six connections
(`tests/test_agent_client.py:512-521`), a count coupled to the client's probe
plus verb pairing; if the client ever reuses a connection, the worker blocks in
`select` and the failure surfaces as the liveness assertion instead of the true
cause (review "Beyond the questions" 4).

Close when: a non-`running` real-worker state document reaches a reply, a
disabled-executor `fleet-admission/1` record is asserted at exit 70 for status
and cancel, and the end-to-end server stops on an event rather than on a
connection count.

Source: FD-089/FD-092 review (2026-11-30, finding M-3 and "Beyond the
questions" 4).

## FD-097 — No live retain and removal run on a host is known

**State:** OPEN. **Priority:** P1. **Filed:** 2026-11-30. **Links:** FD-067.

Enable checklist. No live agent -> worker -> `run-gate
--retain-lane-container` -> container removal run on a host is known; the suite
exercises these steps with test doubles.

The same run also covers bundle-upload collection after a worker-completed job.
The suite runs the agent's real collection functions
(`agent_verbs.py` `_terminal_upload_jobs_locked:910`,
`_referenced_upload_objects_locked:976` with its terminal-record check,
`_bundle_is_submitted:1329-1333`) on hand-written job, submission and upload
records, and one test (`tests/test_agent_upload_gc.py:433`) additionally
completes a submitted job through the real `handle.complete()`, so that test's
terminal record is real book state. What no test does is collect, retain or
reclaim a bundle against a record a **live** worker finished.

Close when: such a run on a host has passed. It is needed after the Run-Gate
release that carries the retain flag, and before `executor_enabled = true`.

The one exception to keeping the key false until FD-067 is closed and FD-097 has
passed is the acceptance run of `docs/CONSUMERS.md` "First enablement of the
executor on one test host": one named test host only, the key false again at its
end whatever the result, FD-067 still closed only by the release, the deploy and
the close-out after that run, and FD-130's supported release path required before
enablement beyond that one host.

## FD-098 — An oversized error frame is dropped, so the request gets no reply

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-093.

`_write_error` (`agent_server.py:298-307`) puts the whole reason into the frame
and returns silently when `write_frame` raises `FrameError`, which it does for a
body above 64 KiB (`agent_protocol.py:214-215`). Reasons are not bounded: the
unknown-field refusal joins the request's own key names
(`agent_protocol.py:259`), so a request just under the frame cap can produce an
error frame above it, and the caller gets no reply.

Close when: every error reason is bounded so that the error frame is written.

## FD-099 — A repeated submit answered 70 where status and cancel answer 75

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-094.

Fixed: `_submit_locked` now answers exit 75 `executor has no state for job
'<id>'` when the executor returns no state for an admitted idempotent job
(`agent_admission.py`), the same condition and code `status` answers, instead of
the 70 "executor has no state for the admitted idempotent job". Tested in
`tests/test_agent_admission.py` (`test_a_missing_executor_state_record_answers_seventy_five_three_times`).

The text below describes the code before the fix.

A repeated submit of an admitted job with no `state.json` answers exit 70
"executor has no state for the admitted idempotent job"
(`agent_admission.py:411-413`). `status` and `cancel` of the same job answer
exit 75.

Close when: the three verbs answer one documented exit code for this condition.

## FD-100 — No agent verb released the charge of a job that never started

**State:** FIXED for the never-requested case; the rest is FD-104.
**Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-067, FD-094, FD-099,
FD-104.

Fixed. A job is "never requested" when its admitted record holds
`start_requested` as exactly `false` (`AdmissionBook._admit_locked` writes
`false`; `AdmissionBook.mark_start_requested` is the only writer that sets it to
`true`, and agent `submit` does that durably before `executor.start`) and no
live holder of its job lock exists. `status` and a repeated submit answer 75
with `_retained_start_never_requested` (`agent_admission.py`), without reading
executor state; `cancel` takes `jobs/<job_id>/submit.lock`, which every start
path holds, re-reads the record under it and releases the charge
(`_release_never_started`), answering 75 with `_RELEASED_NEVER_STARTED` and
leaving a durable terminal record, so the id reads `completed` and never starts.
A marker of `true`, an absent marker or a non-boolean one is retained and
behaves as before. Recovery retention for this case is tested
(`tests/test_agent_admission.py`:
`test_recovery_retains_a_never_requested_job_and_a_later_cancel_releases_it`).

The rest is FD-104: a start that was requested keeps its charge with no
supported release, whether it failed in the running agent
(`_uncertain_start_handles`, never removed) or the agent died during launch.
Must be checked before `executor_enabled = true`.

## FD-101 — Policy load accepts `--` in the `extra_argv` allow-list

**State:** FIXED by documentation. **Priority:** P3. **Filed:** 2026-11-30.
**Links:** FD-088.

Fixed as documentation rather than a loader refusal: the entry is documented as
unusable. `_argv_set` (`agent_policy.py:156-167`) accepts any non-empty string
token, so `agent.toml.extra_argv` may list an entry holding `--`, and every
request carrying it is refused with exit 2 before any request record or
admission charge, so the entry can never be used. The documents say so
(`docs/SPEC.md`, `docs/CONSUMERS.md`). No loader refusal was added because
existing tests load `--` in a policy (`tests/test_agent_verbs.py:4037`,
`tests/test_agent_protocol.py:635`).

## FD-102 — A failed read of an opened `state.json` is not wrapped

**State:** FIXED. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-094.

Fixed: `HostJobExecutor.read_state` now wraps an `OSError` from the following
`os.fstat` or `os.read` of the opened `state.json` as
`QUEUED_WITHDRAWN` (75) with the reason `cannot read executor state record: ...`
(`executor.py`), naming the state record on every path; `cancel` reaches the same
reason through `_job_state_lock`. Tested in `tests/test_agent_executor.py`.

The text below describes the code before the fix.

`HostJobExecutor.read_state` wraps a failed open, but an `OSError` from the
following `os.fstat` or `os.read` (`executor.py:535`) escapes it. Through
`status` or a repeated submit the server answers exit 70 "unexpected agent
failure" instead of the documented 75. Through `cancel` the surrounding
`_job_state_lock` turns it into 75 with the reason "cannot lock executor state",
which names the wrong operation.

Close when: such a failure answers 75 naming the state record on every path.

## FD-103 — The job reply has no field for deferred finalization

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-093.

The worker records deferred finalization with `retry_required: true` and state
`stopping` (`executor_worker.py`). Some writers add a reason and `exit_code` 75
(`_save_post_start_retry` among them), some a reason only, and the
running-container writers neither, only `live_containers`. The bounded reply
copies neither `retry_required` nor `live_containers`, so a client sees a
deferral only where `reason` or `exit_code` shows it; `state` `stopping` alone
does not say it.

Close when: the reply carries a typed field for it, or the documents say that no
client may depend on telling a deferred finalization apart.

## FD-104 — A start requested and never confirmed keeps its charge with no supported release

**State:** OPEN (retention ACCEPTED FOR THE FIRST ENABLEMENT ON ONE TEST HOST; the host confirm still owed). **Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-100,
FD-094, FD-067, FD-130.

A job whose start was requested keeps its admission charge and no supported
agent verb releases it. The release in FD-100 needs `start_requested` to be
exactly `false` (`agent_admission.py`), so it does not reach this case; here the
marker is `true`, absent or a non-boolean, and all three are retained.

Ways a start is requested and never confirmed:

- A start that failed in the running agent: `_submit_locked` files the handle in
  `_uncertain_start_handles` (`agent_admission.py`) and never removes it, and
  `cancel` records stop intent through `executor.request_stop` and releases no
  charge.
- An agent that died during launch, before `executor.start` confirmed the start.
- A marker write that landed and whose directory fsync then failed: `_atomic_json`
  renames the record first and fsyncs its directory after, so a failure after the
  rename leaves `start_requested` as `true`, requests no start, closes the handle
  and keeps the charge unreleasable
  (`tests/test_agent_admission.py`:
  `test_a_marker_write_that_fails_after_the_rename_starts_nothing_and_retains_the_charge`).
- A refusal inside `executor.start` after the marker
  (`executor.py:392-413`: an unknown `runner_user` from `_resolve_runner`, a
  missing or unusable `request.json`): the marker reads `true`, no lane was
  launched, and nothing releases the charge (B2 of the series review).

An agent that died between the marker and the worker's first `state.json` write
is retained for a different reason: `_recover_one` reads the state before it
looks at `start_confirmed`, that read raises "cannot open state.json: ...", and
the caller wraps it as "recovery proof or finalization failed: cannot open
state.json: ..." (`recovery.py:139-146,178-179`,
`executor_worker.py:491-495,1220-1228`, FD-108).

Recovery retains such a job unless `start_confirmed` is true: `_recover_one`
(`recovery.py`) reasons "worker start was not confirmed" and leaves the charge
held (`tests/test_recovery.py` covers that reason). The worker's own
unconfirmed-start path is tested in isolation
(`tests/test_agent_executor.py`:
`test_worker_does_not_consume_or_complete_an_unconfirmed_start` returns 70,
writes no `result.json` and leaves the state at `starting`), and the executor
keeps its admission handle in that case
(`test_executor_keeps_the_admission_handle_when_scope_start_is_unconfirmed`).

Now tested against the real book (`tests/test_agent_admission.py`, branch
`core-fd104`, driven through `AgentAdmission.submit` with a real
`HostJobExecutor`). What the tests fake or patch: the scope launcher, the user
resolver, the runner factory, the waiter (`_bounded_waiter`, whose limit is
paired with a test worker whose `_settle_worker_interruption` re-raises instead
of retrying, so a regression fails instead of hanging), the clock, the guard,
the Docker boundary, the procfs scope reader, the finder, the executor's
write/fsync functions, the capacity stub (`_queue_capacity`) and the publisher
wrapper (`_publish_completed_result`); every fake delegates or stands in for an
operating-system boundary, except the hang guard (`_reraising_settle`, which
replaces a worker error handler so a regression fails instead of hanging):

- `test_a_start_requested_and_never_confirmed_keeps_its_charge_to_the_end`, six
  faults: `launch` raises (`launch-raises`); `launch` answers an inactive scope
  (`launch-inactive`), a wrong unit (`launch-wrong-unit`) or pid 0
  (`launch-zero-pid`); the confirmed `state.json` write fails before its rename
  (`write-before-rename`); a `KeyboardInterrupt` at the same point
  (`write-interrupted`, which propagates instead of becoming exit 70, so the
  caller sees an interrupt, not an exit code). The five that answer 70 leave
  `submit` at exit 70 with `executor start failed; durable request and
  admission charge are retained: <cause>`, and all six leave `state.json` at
  `start_confirmed:
  false` with `start_error`, the admitted record and its charge listed and no
  terminal record; `status` answers that state (the wire reply carries neither
  `start_confirmed` nor `start_error`), `cancel` answers `stopping` and
  releases nothing (the cancel here precedes any lane, the only state in which
  `request_stop` accepts it, `executor.py:514-515`), a repeated submit answers
  the state document and launches no second worker
  (`scenario.executor.starts == 1`), the real worker's `run()` returns 70 and
  writes no result, and after
  the agent's death (its handle gone and the worker dead) a new
  `AgentAdmission` with a real `JobRecovery` retains the
  job with the reason `worker start was not confirmed` while the charge stays
  listed. This is the case the close condition asks about: the retention is
  stated and tested, and there is still no supported release (FD-100's release
  needs `start_requested` exactly `false`).
- `test_a_confirmed_write_that_fails_after_the_rename_lets_the_worker_finish_and_takes_the_lock`:
  the record lands before the failing directory fsync, so `start_confirmed`
  reads true although `start` raised; the worker passes its start gate, completes
  the job (`completed`, `NOT_RUN`, exit 79 on a host without a usable Run-Gate),
  publishes `result.json` matching the terminal `result_sha256`/`result_size` and
  releases the charge, while the caller was told the charge is retained and the
  agent keeps a live but stale handle. A future `handoff()` there would close
  that descriptor without unlocking (the worker's descriptor of the same open
  file description keeps the lock), so the job stays charged until the worker
  completes it or dies; `close()` there would `LOCK_UN` a live worker's lock.
  That the agent restarts and the lock stays held is `code-read`, not asserted by
  this test. Filed as FD-120.

Still unverified: no live host run (FD-097). A real scope, a real Run-Gate and a
real runner-user worker have never shown either case.

Must be checked before `executor_enabled = true`, in addition to FD-097
and the FD-109 check (recorded `guard_present` false, measured on thrashguard's
own config path; otherwise do not enable).
FD-110, FD-112 and FD-120 are OPEN limits beside this one;
none of them is added to the enable checklist with this filing.

**Ruling 2026-12-01 (main controller): the retention is accepted for the first
enablement of the executor on the one named test host of `docs/CONSUMERS.md`
"First enablement of the executor on one test host", and that acceptance is the
operator's to override.** The item stays OPEN for the host confirm: the
requested-but-unconfirmed case has not been shown on a live host (FD-097). It
stays open for every other host too: before enablement beyond one test host, a
supported release path for a requested but unconfirmed start is required, filed
as FD-130, and until one exists a held charge keeps that job's RAM charge and
planned cores counted against admission capacity and leaves its
`admitted/<job_id>.json` record and its job directory on disk
(`admission.py:1031`, `:1224-1237`, `:1346-1355`).
Close when: worker and recovery behaviour for this case is confirmed by tests
and there is either a stated, ruled way to release the charge or a ruling that
accepts the retention.

## FD-105 — The worker cannot complete an admission

**State:** FIXED (2026-11-30, branch `core-fd105`: `18bf2632c`, tests from
`bc5ecb12e`, `9fd1b5f86` and `181691476`). **Priority:** P1. **Filed:**
2026-11-30. **Links:** FD-097, FD-104, FD-109, FD-100, FD-067.

Two errors stacked here, both read from source at the 2026-11-30 base.

1. `_complete_admission` built `AdmissionBook(self.state_dir)` without the
   keyword-only `clock` and `waiter` the constructor requires
   (`admission.py:971-977`), so every completion raised `TypeError`.
2. The normal lane path handed `complete` eight keys. `_bind_verdict` returns
   `verdict`, `exit_code`, `result_sha256`, `result_size`, `lane`, `api`,
   `collected_at` and `binding_reasons`; `AdmissionBook.complete` requires
   exactly `TERMINAL_RESULT_FIELDS` (`admission.py:2095`, seven keys,
   `:35-37`), so once item 1 was fixed it raised `REFUSAL`.

What happened before the fix: only the first error was reached, because item 1
failed before `complete` was called. On the lane path `_finalize_lane_with_retry`
caught the `TypeError`, saved state `stopping` with a "finalization deferred"
retry reason and called `_finalize_lane` again, which raised the same error; a
failure or refusal before the lane started reached `_handle_run_error` and
`_settle_worker_interruption` retried it for ever. The worker therefore looped,
held its job lock and kept the admission charge with no terminal record, and
recovery skipped the job while the lock was held (`recovery.py:135`). Both
errors had been hidden by fakes: a one-argument fake of `AdmissionBook`
(`tests/test_agent_executor.py`), stubs of `_complete_admission` and
`_publish_terminal`, and lane tests that returned `binding_reasons` while
stubbing `_publish_terminal`. No test ran the real book across the lane
boundary.

How it is fixed:

- `_complete_admission` builds the book with a real `clock` and `waiter`
  (`time.time`, `time.sleep`) and passes `complete` exactly the seven
  `TERMINAL_RESULT_FIELDS`, copied from the details; the binding reasons stay in
  `result.json` and the job state where they were already recorded.
- The only existing test fake of the book now has the real signature
  (`__init__(self, state_dir, *, clock, waiter)`) and records both, asserting
  `clock is time.time` and `waiter is time.sleep`; no other existing test was
  changed.
- New tests run a job admitted through the real `AdmissionBook` in the worker's
  state directory, whose real job lock the worker holds with the real group and
  digest, from `run()` to the durable terminal record: a finished lane (PASS, and
  a binding failure as ERROR with its reasons), a refusal before the lane starts,
  a setup failure before the lane starts (NOT_RUN), and a cancellation with
  guard presence `false`. The run-level lane cases start a `host`-mode lane,
  which the production worker refuses, and since `58d108fef` an `ephemeral` lane,
  the only mode production runs (`_DEFAULT_LANE_MODES`,
  `executor_worker.py:73`). Each asserts the terminal record with exactly the
  seven result fields, the admitted record and charge gone, `result.json`
  published, the job state `done`/`failed`/`cancelled`, the book's status
  answering the verdict, and the binding reasons still readable.
- Also tested against the real book: a terminal write that fails keeps the charge
  and the job lock with a visible reason, writes no terminal record and completes
  exactly once when the write succeeds; a cancel and a recovery pass release
  nothing while the worker holds the job lock, for a job whose durable start
  marker is still `false`, held by the constructed worker object only (that test
  starts neither `run()` nor the job thread); and a second completion after
  the terminal record refuses (the inherited live lock is gone) and changes
  nothing.
- The completion holds what the book took: once `book.complete` has accepted the
  job's handle, the descriptor number is never reused; the worker marks the
  completion unconfirmed and records the failure.
  A normal return of `book.complete` needs no readback: the book's terminal
  record is what it wrote before it closed the handle. Only when the call raises
  after it closed the handle does the worker read that job's own durable
  terminal record back: at once for an ordinary exception, on the next retry
  after an interrupt (which is re-raised first), and again on every later retry
  until it reads, so a transient readback failure or an `OSError` heals and an
  interrupt from the book's close still ends in a published result; a pre-lane
  job may then show the wrong state and reason (FD-116). A deferral that
  `_note_deferred_finalization` or `_save_post_start_retry` reports after
  completion is written to `job.log` once per distinct reason; a final state
  save that keeps failing is not logged (FD-117). A publication that keeps
  failing after the durable terminal record leaves the recorded state, reason
  and exit code alone.

Still open around this path: FD-109 (a cancel does not stop a running lane, so a
running lane's cancellation still defers), FD-110, FD-111 and FD-115 to FD-119;
no live host run happened (FD-097), and a live lane being cancelled is not
covered by a test.

Must be checked before `executor_enabled = true`, in addition to FD-097, the
FD-104 check and the FD-109 check (recorded `guard_present` false, measured on
thrashguard's own config path; otherwise do not enable). No live host run has
shown this cancel path: the tests run it through the real worker `run()` and the
real book, and the one-host acceptance run of `docs/CONSUMERS.md` does not close
it.

Source: FD-100 series re-check (2026-11-30, findings H1, L2 and B2); fixed in
branch `core-fd105` (FD-105 series).

## FD-106 — A cancel's never-requested release does not retain when `state.json` exists but the marker is `false`

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-100,
FD-104.

The component that releases a never-requested charge is `cancel`'s
`_release_never_started` (`agent_admission.py:502-527`), not recovery. Recovery
does not read `start_requested` (`_recover_one`). Without `state.json` it
retains such a job with "cannot open state.json"; but in this scenario, a
restored `state.json` with `start_confirmed` true, recovery could finalize the
job if its other proofs pass, so the safeguard in `cancel` does not cover
recovery.

The series review's cheap extra safeguard (its B3) belongs in that release: it
could retain a carried-over job also when `jobs/<id>/state.json` exists, not only
when the state is unreadable. A restored, copied or otherwise inconsistent state
directory can show `start_requested` as `false` while a child of the same state
directory exists; the release then frees a job that may be running, because a
restored copy gets a new job-lock inode, so the flock `cancel` re-reads under
`submit.lock` does not show the holder.

This only adds retention to the one release, so the smaller risk is the delay
of a release that would have been correct.

Close when: `cancel`'s release retains an admitted job whose state directory
holds any `state.json`, or a test proves why the marker `false` alone is enough
even for a restored state directory, and recovery's handling of the same
inconsistent record is decided and tested.

## FD-107 — A job a cancel released reads `completed` with no verdict

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-100.

The never-requested release leaves a `fleet-admission-terminal/1` record whose
`state` is `completed` and whose only other fields are `completed_at` and the
identity (`admission.py:2087-2149`; the terminal record carries no `verdict`
and no `exit_code` at all, and `agent_admission.py:532-544` `_terminal_state`
copies only the keys that are there). A poller that reads `state` alone, as the review
noted (B4), can take a released job for a passing run although no work ran.

Close when: a released job answers a state or verdict that cannot be read as a
successful run, or `docs/SPEC.md` and `docs/CONSUMERS.md` state the exact
terminal shape of a released job and warn pollers off `state` alone.

## FD-108 — Recovery spends one job per tick on never-requested records

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-100.

Recovery handles one job per tick and keeps retrying records it must retain
(`recovery.py:126-157`). A never-requested record is retained on every pass, so
a few of them delay real recoveries. A job that died between the marker and the
first `state.json` write is retained with "cannot open state.json" from the
state read that precedes the `start_confirmed` check
(`recovery.py:177-183`), not with "worker start was not confirmed"; the reason
that names the real cause is the one a caller sees.

Close when: never-requested records are skipped or released without costing a
tick, and a missing `state.json` is reported with the reason that names the true
condition.

Source: FD-100 series review (2026-11-30, findings B4 and B5, and L4).

## FD-109 — A cancel does not stop a running lane and its finalization defers, because the worker has no deregister client

**State:** OPEN FOR THE TRUE AND UNKNOWN PRESENCE CASE; FIRST ENABLEMENT ALLOWED ONLY WHERE RECORDED PRESENCE IS FALSE. **Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-100,
FD-105, FD-067, FD-125, FD-126, FD-130, FD-131.

The main controller ruled on 2026-12-01 (ruling D): first enablement of the
executor is allowed only on a host whose recorded guard presence is `false`;
with presence `true` or unknown, a cancel and both ceiling stops do not stop a
running lane; the executor must not be enabled there.

Source check after the ruling: the charge stays held only after a cancel, while
that worker lives; if the worker dies, recovery completes the job as ERROR and
releases the charge; a ceiling stop alone is not a cancel, so once
`_finalize_lane` finds `cancel_requested` not `true` it neither reads the guard
nor defers (`executor_worker.py:4021`), the lane runs to its own end,
`_bind_verdict` turns the recorded `lane_error` into ERROR (`:3558-3560`), and
the job completes and releases its charge. A cancel before the lane starts
releases the charge for any presence value (`_cancel_checkpoint`, `:1378-1381`,
then `_finish_unstarted`, `:4132-4180`, which reads no guard fact).
This entry stays OPEN for that case and no deregister client is built now. The
one exception to keeping the key false until FD-067 is closed and FD-097 has
passed is the acceptance run
on one named test host under `docs/CONSUMERS.md` "First enablement of the executor
on one test host": it too needs a recorded presence of `false`, measured on
thrashguard's own config path (see the guard-presence section there), checked
and written down before the key goes true.

FD-105's cancel path: no live host run has shown that path either: the cancel
calls run through the real worker `run()` and the real `AdmissionBook`, and
this acceptance run does not close it. FD-132 asks the operator to decide before
the host session whether that session also does one live cancel of a running
lane on a host with guard presence false.

The value is a snapshot, not a live reading. `HostJobExecutor.start` calls
`agent_entry.guard_presence()` (which collects host facts, `:93-101`) and writes
`guard: {present, reason}` into the job's first `state.json` before it launches
the worker (`executor.py:415-439`). Every later decision reads that record
(`executor_worker.py:2603`, `:4027`), so a guard configuration that appears on
the host after the value was read does not change a job already running, and
nothing re-reads host facts for it. The new record is not rejected: a new job
whose admission collection sees true is admitted when its recorded guard state is
`off` or `report`, unknown at admission is refused (75, `admission.py:405-413`),
and the second collection at start can still record unknown for an admitted job.
A running lane of a job recording true or unknown cannot be stopped by a cancel
or a ceiling stop.

`_worker_main` builds its worker with `HostJobWorker(args.state_dir, policy,
args.job_id, args.lock_fd)` (`executor_worker.py:4731`) and passes no
`thrashguard_client`, so the worker's `thrashguard_client` stays `None`
(`:923`, `:950`). In `_finalize_lane` a cancelled lane reads the recorded
guard presence and, when it is `true` and no `deregister` callable is
available, saves `stopping` with "thrashguard-deregister-unavailable" and
defers one second at a time (`:4029-4045`); when the presence is neither `true`
nor `false` it does the same with "thrashguard-presence-unknown"
(`:4046-4050`).

While the lane is running, `_request_worker_stop` (`:2584-2626`) with presence
`true` and no `deregister` callable, or with presence neither `true` nor
`false`, records `cancel_refused` and returns without sending TERM. The cancel
therefore does not stop the lane: it runs to its own end, and only then does
finalization defer. So the charge stays held only while that worker lives. If the
deferred worker dies, recovery completes the job as ERROR and releases the charge
after its scope and container proofs (`recovery.py:177-250`,
`test_recovery_releases_a_cancelled_job_without_consulting_guard_presence`).
Recovery also requires `start_confirmed` to be `true`, a job state it can recover
(`starting`, `running`, `lane-starting` or `stopping`), and no ambiguous lane start
(`:180-186`). Its proofs are the exact job scope `inactive` or `failed` with an
empty control group (`:44-84`), the durable request's digest and group matching
the admission record (`:177-201`), and `_container_proof` (`:336-455`): exactly
one `lane-verdict` as the last event, naming the request's lane with a verdict
inside the closed Run-Gate table and, only when a lane status was recorded, a
process status equal to it (`:375`), a `lane-started` event for that lane, the
recorded container observations, and a
Docker inspection of every recorded id: an id Docker no longer knows passes
(`:428-430`), a running or restarting container fails, except that in exec mode
the recorded persistent runner of that lane may still be running (`:441-451`), and
a container whose `Running` is neither `true` nor `false` fails (`:451-452`). **No
part of recovery reads guard presence; `recovery.py` names no `guard` fact.**
The same guard also stops the log-ceiling and checkout-ceiling
stop requests, which call the same method (`_check_lane_log_limit`,
`:1198-1218`, `_check_checkout_limit`, `:1054-1066`), but only a cancel is
refused: after a ceiling stop alone the lane runs to its own end, `_bind_verdict`
turns `lane_error` into ERROR (`:3558-3560`), and the job completes and releases
the charge.

With presence `false` the stop path is unchanged: the worker sends TERM and a
cancelled pre-lane job releases its charge (FD-105). A cancel before the lane
starts completes and releases the charge for any presence value
(`_cancel_checkpoint`, `:1378-1381`, then `_finish_unstarted`, `:4132-4180`,
which reads no guard fact).

Unverified: which presence value an ordinary production host records.
`agent_entry.guard_presence()` returns `None`, not a boolean, when facts
collection fails or the fact is null (`agent_entry.py:93-101`), and only a
live host tells whether the configured guard config path exists. A host with no
`/etc/fleetd/facts.toml` cannot answer at all: `fleet facts collect` refuses
(`facts.py:161-175`), so the value is unknown, never false.

**Why no deregister client exists (run 1, 2026-12-01).** Each reason with its
source line:

- Nothing in the repository registers a lane. No code sends a
  `register` line: the version string `thrashguard-registration/1` appears in
  `thrashguard/src/lib.rs:50`, `thrashguard/src/wire.rs:6`,
  `thrashguard/src/socket.rs:442` and the design (`DESIGN.md:172`) besides the
  two examples in `thrashguard/docs/CONSUMERS.md:145-161`; no client code outside
  thrashguard sends it, run-gate does not register
  anything (`thrashguard/docs/CONSUMERS.md:228`), and fleetd's own registrant is
  FD-012, unbuilt.
- No durable record holds a registration id. Ids are client-chosen and
  `register` needs `id` **and** `container` (`thrashguard/src/wire.rs:266-276`,
  `:278-279`);
  the worker's state has only `guard: {present, reason}` (`executor.py:436`) and
  no registration field, and it would send its own `job_id`
  (`executor_worker.py:2614`, `:4037`), which is not a registered id.
- The current thrashguard cut thaws nothing and refuses `enforce`.
  `deregister` only removes the registration and journals `deregistered`
  (`thrashguard/src/daemon.rs:370-382`, `units.rs:769-773`); no thaw happens, and
  the pressure-release path only simulates a thaw
  (`"simulated: the observe cut froze nothing to thaw"`, `daemon.rs:216-220`).
  `frozen[]` is always empty
  (`daemon.rs:417-419`, `:461-467`), and `mode = enforce` is refused at the run
  boundary (`thrashguard/src/config.rs:204-211`). So an ok reply proves no thaw.
- Nothing installed gives the runner user access to the registrant socket.
  It is `/run/thrashguard/registrant/thrashguard.sock`, `root:thrashguard-registrant`
  `0660` with `0750` on the directory
  (`thrashguard/deploy/systemd/thrashguard-registrant.socket:9-16`,
  `thrashguard/deploy/tmpfiles.d/thrashguard.conf:16`); fleetd has no `deploy/`
  directory, C3b-1 installs no host services
  (`fleetd/docs/CONSUMERS.md:776`) and fleetd never connects to this socket
  (`thrashguard/docs/CONSUMERS.md:230`).

The design assumes a deregister that thaws: `docs/design/fleetd-runner/DESIGN.md:588-597`
("the merged thrashguard `deregister` interface (whose server side effect thaws a
frozen job)"). That is the P2 contract; the shipped P1 daemon thaws nothing
(`thrashguard/src/daemon.rs:216-220`). The design is not rewritten here.

Must be checked before `executor_enabled = true`, in addition to FD-097,
FD-104: check the recorded presence is `false` before enabling, measured on
thrashguard's own config path (see
"The guard-presence value the enable decision turns on" in
`fleetd/docs/CONSUMERS.md`), and do not enable the executor on a host whose
presence is true or unknown. No supported operator instruction exists to stop a
running unit or container by hand, to rewrite the book, records or state files,
to remove, move or change the guard config so that presence reads false, or to
submit the same work under a new job id; none of those is offered.

Close when: a cancel on a host with guard presence true or unknown stops the
running lane and the job reaches its terminal record with the charge released,
which needs a registration the worker owns and a thrashguard cut whose
`deregister` thaws (FD-125's socket contract, thrashguard P2, and FD-012). A job
cancelled before its lane starts, with guard presence `false`,
leaves its terminal record with the charge released (FD-105 covers that case
against the real book, and the same path releases it for any presence value); the
running-lane case above still defers. For unknown presence a deregister client
changes nothing: the worker refuses before it would call one
(`executor_worker.py:2622-2625`, `:4046-4050`), so closing also needs a ruling or
a code change for that case, and the same for a ceiling stop with no cancel. Ruling
D is enforced by documents only; no code refuses `start` or admission when
presence is not false (FD-127). FD-131 must be closed before any deregister
client is merged: with presence true and `guard_deregistered` true the
finalization defers for ever, so the first client would make that path reachable
on every cancelled true-presence job.

Source: FD-100 series re-check (2026-11-30, "Beyond the questions", finding B1).

## FD-110 — A permanent completion refusal is retried for ever

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-105.

`_publish_terminal` (`executor_worker.py:3812-3856`) retries every
`AdmissionError`, a `REFUSAL` included, instead of failing visibly. Before the
FD-105 fix the constructor's `TypeError` was reached first; no test covers a
permanent refusal yet.

Close when: a permanent refusal ends in a visible, bounded failure that keeps
the charge, proven by a test.

Source: FD-100 series re-check (2026-11-30, finding L1).

## FD-111 — A second completion silently drops different result details

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-105.

`AdmissionBook.complete` compares only `group` and `digest` for a job with a
terminal record (`admission.py:2123-2127`); the worker would then write its own
details into `state.json` and `result.json`. A retry after an unconfirmed
completion also accepts the book's record without comparing details: `_completion_durable`
(`executor_worker.py:3945-3966`) reads the terminal record back and checks only
its schema and `digest`.

Close when: differing details are refused or reported, proven by a test.

Source: FD-100 series re-check (2026-11-30, finding L1).

## FD-112 — Nothing finishes result.json after a worker death between the terminal record and the rename

**State:** OPEN. **Priority:** P2. **Filed:** 2026-11-30. **Links:** FD-105, FD-081.

Nothing finishes `result.json` if the worker dies between the durable terminal
record and the rename (`executor_worker.py:3859-3866`): the book reads
`completed`, `result-pending.json` is never published and
`fetch artifact=result.json` refuses that the file is missing.

FD-081 is not a different window: it is the same publication window, after
the durable terminal record with the charge already released. What FD-081 adds
on the local, unmerged branch `core-fd074s2b` is a recovery-side repair of
exactly this window: `JobRecovery.finish_publications` walks completed job
records, takes each job's own lock without waiting, checks the pending result
against the terminal record's `result_sha256` and `result_size`, renames it and
saves the final state. It removes no container. The current `serve` recovery
pass skips a job that already holds a terminal record
(`recovery.py:135`), so nothing repairs this window today.

Close when: a test shows the artifact published after such a death, on either
the recovery side (FD-081) or the worker side.

Source: FD-100 series re-check (2026-11-30, finding L1).

## FD-113 — Small simplifications in the never-requested release

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-105.

The `if ... is False` guard before `mark_start_requested` in
`agent_admission.py` could be unconditional for a fresh handle, and the record
returned by `_release_never_started` is unused (verify both with grep).

Close when: simplified, or kept with a stated reason.

Source: FD-100 series re-check (2026-11-30, unfiled minor findings B6).

## FD-114 — A cancel during pre-lane finalization keeps a `NOT_RUN` or `ERROR` result

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-105.

`request_stop` (`executor.py:502-518`) refuses only a job already in `done`,
`failed` or `cancelled` (`:513`) and refuses once `lane_process_status` is set
(`:515`), so a pre-lane job that is already finalizing still accepts the cancel:
the state becomes `stopping` with `cancel_requested` and `cancel_reason`. The
worker's `_finish_unstarted` computes the verdict at `executor_worker.py:4159-4163`
and then enters the publication loop at `:4164`; nothing re-reads the cancel, so
the durable terminal record and `result.json` keep `NOT_RUN` or `ERROR` while
`state.json` carries the cancel. Older than this series.

Close when: a test shows such a cancel yielding a `CANCELLED` result, or an
explicit terminal result that states the cancel was too late.

Source: FD-100 series re-check (2026-11-30, finding L4).

## FD-115 — A terminal record stays accepted when both the directory fsync and the rollback unlink failed

**State:** OPEN. **Priority:** P3. **Filed:** 2026-11-30. **Links:** FD-105.

`_atomic_new_json` (`admission.py:737-755`) writes the terminal record. When the
directory fsync fails after the rename and the rollback `unlink` or its fsync
fails too, it raises
`new admission record write failed and rollback could not be confirmed; its charge is retained`
while the terminal record may be on disk. The handle is still live, so the
worker keeps the charge and retries; the retry finds the terminal record
(`admission.py:2123-2126`), skips the write, removes the admitted record and
closes the handle (`admission.py:2142-2148`), and no step repeats the failed
fsync of the completed directory. The job is then treated as completed without
confirmed durability. `_load_records` (`admission.py:1009-1021`) reads the same
record as completed and drops the stale admitted file from the charge list.
Older than this series. (A failed unlink of the admitted record in `complete`
is not part of this item: the code states that the durable terminal record takes
precedence over a stale active file.)

Close when: a test failing both steps shows the retry confirming the terminal
record's durability (or refusing) before the charge is dropped.

Source: FD-105 series re-checks (2026-11-30 first item; 2026-12-01 L-1).

## FD-116 — An interrupt after a pre-lane completion publishes the wrong state and reason

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-105.

A `KeyboardInterrupt` that the book's close raises after a pre-lane
`book.complete` leaves `terminal_completed` false and is re-raised
(`executor_worker.py:3911-3926`). `_settle_worker_interruption` then retries
through `_finish_unstarted` with the interrupt's own exit code and text
(`:2184-2187`): `RUNNER_FAILURE` and `worker interrupted before lane start:
KeyboardInterrupt: ...`. The terminal record comes from `terminal-pending.json`
(`:4172-4174`), but `final_state` and `reason` come from those new arguments
(`:4162-4163` and `:4187`), so a job the book completed as `CANCELLED` ends with
state `failed` while its verdict stays `CANCELLED`, and an `ERROR` job loses its
own reason. The charge, the book's record and `result.json` are right. The lane
path is not affected: `_finalize_lane` derives the state from the terminal's
verdict (`:4113-4116`).

Close when: a test shows the original final state and reason after such an
interrupt.

Source: FD-105 series re-check 2 (2026-12-01, L-2).

## FD-117 — A stuck final state save and two publication errors leave no reason in `job.log`

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-105.

`_retry_state_save` (`executor_worker.py:2549-2582`) retries every `OSError` and
every `AdmissionError` that is not the state-record size refusal for ever, with
no log line; an unreadable `state.json` or a bad `state.lock` after completion
therefore leaves no reason anywhere. `_settle_interruption_before_run`
(`:2199-2226`) also swallows a publication error its early `_finish_unstarted`
call raises, without a log line. The same holds for an ordinary exception from
the book's close that reads back successfully: `_complete_admission` returns
without one (`:3926-3927`).

Close when: each of the three leaves a reason in `job.log`, once.

Source: FD-105 series re-check 2 (2026-12-01, L-3).

## FD-118 — An interrupt in the completion record leaves a stale descriptor number

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-105.

A `BaseException` raised between `book.complete` returning and
`completion_unconfirmed = True` (`executor_worker.py:3907-3931`) leaves `lock_fd`
holding a number the book has already closed. Every retry then fails `fstat`
(`:3892-3895`), or, if the number has been reused, closes an unrelated
descriptor. Plausible, from reading; not observed.

Close when: a test with that interrupt shows the job finishing and the number
never used again.

Source: FD-105 series re-check 2 (2026-12-01, L-4).

## FD-119 — Two false comments and three assertions that cannot fail around the completion

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-105.

The `elif` comment in `_publish_terminal` (`executor_worker.py:3840-3847`) names
a recovery-created completion, but nothing in recovery sets a worker's
`terminal_completed`, so only a test reaches that branch
(`tests/test_agent_executor.py:11597-11599`). The `_completion_durable` docstring
(`:3945-3952`) says the name check raises raw `OSError` where `_validate_name`
raises `AdmissionError` (`admission.py:350-353`). In the tests, the pre-close test
takes `live` from `worker.lock_fd >= 0` (`:16156-16157`, used at `:16191`) where
the held flock is meant (`book.is_live`);
`test_the_pre_lane_retry_does_not_rewrite_a_completed_state` (`:16349-16352`) reads
`job.log` once before the second call, so its "logged twice" assertion cannot
fail; and the final `saved ... after_fsync` block of the publication test
(`:16305-16319`) checks that the result file was renamed, never that an fsync ran.

Close when: comments are true and each assertion can fail.

Source: FD-105 series re-check 2 (2026-12-01, L-5 and L-6).

## FD-120 — A start whose confirmed record landed answers exit 70 "charge retained" while the worker can complete and release the job

**State:** OPEN. **Priority:** P2. **Filed:** 2026-12-01. **Links:** FD-104,
FD-105, FD-112, FD-121, FD-122.

`HostJobExecutor.start` writes the confirmed record and then hands the job lock to
the worker (`executor.py:466-472`). A failure after the record's rename but inside
its own durability work — `_atomic_json` renames first and fsyncs the directory
second (`executor.py:237-260`) — raises out of `start` although
`start_confirmed: true`, `state: running` and `executor_pid` are durable. The
agent's own failure path then files the handle in `_uncertain_start_handles`
(`agent_admission.py:453-461`) and answers exit 70 with
`executor start failed; durable request and admission charge are retained: <cause>`, because it reads the exception, not the record. `admission.handoff()` never
ran, so the parent keeps its descriptor.

The job lock itself is one open file description shared with the worker: `start`
passes the agent's descriptor to the scope (`pass_fds=(lock_fd, handshake_write_fd)`,
`executor.py:104-112`), the worker's `flock` succeeds on that same description
(`executor_worker.py:4730-4731`), and both descriptors therefore hold one lock.
The worker needs no transfer of it: its evidence is the durable confirmed
record, which it reads at its start gate (`executor_worker.py:1383-1398`).
When the book completes the job it calls `_unlock_close`
(`admission.py:693-697`), whose `LOCK_UN` releases that lock for the agent's
descriptor too; after completion the agent holds an open fd and no lock. So a
confirming reply must use `handoff()` (`admission.py:782-786`, which closes
without `LOCK_UN`) and never `close()` (`:788-791`, which does `LOCK_UN`):
`close()` on the retained handle would unlock a live worker's lock.

`handoff()` raising is a third shape: it clears `_lock_fd` before `os.close`
(`admission.py:782-786`), so the agent files a dead handle even though
`os.close` raised. The caller still gets the contradictory exit 70, but a
dead worker is then recoverable without an agent restart. Very narrow and
PLAUSIBLE only: an interrupt between that clear and the close orphans the fd,
which keeps the lock and blocks recovery until the agent restarts if the worker
dies.

The result is two views of one job, and only the second one is durable:

- The reply says the start failed (`executor start failed; durable request and
  admission charge are retained: <cause>`), which overstates it: the record is
  confirmed. The agent
  holds a live handle (a stale view) plus an entry in `_uncertain_start_handles`
  that nothing removes. The reply carries no `start_error` for a confirmed
  record, so a failed start can look healthy on the wire.
- The book and the worker agree the job started `running`: the worker proceeds,
  consumes the request, runs the lane and can complete the job — writing the
  terminal record, publishing `result.json` and releasing the charge
  (`executor_worker.py:3812-3875`) — after which `book.is_live` reads false and
  recovery reports nothing to do, because a completed job is not listed
  (`admission.py:1139`) and a terminal record a race still lists is skipped
  (`recovery.py:135`).

Proven by `tests/test_agent_admission.py`:
`test_a_confirmed_write_that_fails_after_the_rename_lets_the_worker_finish_and_takes_the_lock`
(real book, real executor, real worker; the scope launcher, the user resolver,
the runner factory, the waiter (`_bounded_waiter`, paired with a test worker whose
`_settle_worker_interruption` re-raises instead of retrying), the clock, the
guard, the Docker boundary, the procfs scope reader, the finder, the two
executor write/fsync functions, the capacity stub `_queue_capacity` and the
publisher wrapper `_publish_completed_result` are
faked or patched, and every fake delegates or stands in for an operating-system
boundary except the hang guard, `_reraising_settle`, which replaces a worker
error handler). The test asserts the reply, `start_confirmed` with no `start_error`,
the retained lock, the repeated submits it makes (before the cancel, after it,
while the worker is publishing and after completion), the worker's completion
and the recovery pass afterwards. It does not submit through a restarted agent,
and it does not free the lock before completion: both replies are `code-read`.

Retrying the identical request (same job id; every field but
`requested_by.version` equal, else exit 2) starts no second worker in this
case either: `submit` returns the existing record with no handle and answers
the job's state document — `running` before the cancel, `stopping` after it,
`completed` once the terminal record exists — without `start_error` on the
wire. `tested` for those replies (the test's retries: a repeat before the cancel,
after it, while the worker is publishing and after completion:
`tests/test_agent_admission.py:2305`, `:2318`, `:2411`, `:2420`);
`code-read` for a repeated submit while the worker holds the lock and before it
starts, for a submit through a restarted agent with the lock still held in the
after-rename case, and for
a submit with the lock free before the worker completes; and for
all three 75 answers from a job with no `state.json`, which
`test_a_missing_executor_state_record_answers_seventy_five_three_times` asserts
(FD-121). Do not run the same work under a new job id after this exit
70: the first job may be running or already done, so that is a second run.

`cancel` in this state writes `stopping`; the worker then records a
cancellation and releases the charge **only if it is still alive to finalize**,
and the named test ends `failed`/`NOT_RUN` rather than `cancelled`, because the
cancelled job here has no usable Run-Gate. If the worker dies while the agent
lives, nothing is released: the agent's descriptor keeps the lock, so recovery
skips a live owner and the job stays `running` and charged until the agent
restarts. A cancellation is recorded only if the
Run-Gate check and the checkout succeed (code-read). No agent verb can
reconcile the two views.

Close when: the reply distinguishes a confirmed-but-raised start from an
unconfirmed one — re-read the durable record, and if it is confirmed use
`handoff()` (never `close()`) and answer the state, with tests for the reply,
the lock and a later recovery — or a ruling accepts the reported behaviour.

Source: FD-104 series review (2026-12-01, H2, L1, L2, L3 and the `handoff()`
path from section 2).

## FD-121 — A failure before the first state write holds the charge with no state record

**State:** OPEN. **Priority:** P2. **Filed:** 2026-12-01. **Links:** FD-104,
FD-094, FD-099, FD-102, FD-120.

`HostJobExecutor.start` does several things before it writes the initial
`state.json`: it resolves the runner user (`executor.py:397`, `:378-389`, an
unknown `runner_user` refuses), creates and checks the job directory
(`executor.py:398`, `:339-370`), opens the durable request record
(`executor.py:399-413`, missing or unusable `request.json`), reads the guard,
and only then writes the initial document (`executor.py:424-439`). The agent has
already marked `start_requested: true` and charged admission by then
(`agent_admission.py:439-453`), so a failure at any of those steps leaves the
job charged with **no `state.json`**.

Every agent verb that reads the state then answers exit 75: submit
(`agent_admission.py:429-435`), status (`:497-499`) and cancel
(`agent_admission.py:566-570`, through `executor.request_stop`
`executor.py:502-511`) all refuse that the executor has no durable state. The
recovery pass cannot record a reason either: `_blocked` needs `worker._state()`
(`recovery.py:170-175`) and `_state()` raises on the missing file
(`executor_worker.py:1220-1228`), so the pass retains the job with the
wrapper reason `recovery proof or finalization failed: cannot open state.json:
...` (`recovery.py:139-147`) and writes nothing into the state it could not
read. No worker ran, so there is no `job.log` either: only the worker writes
that file (`executor_worker.py:1244`), and this failure is before any worker
exists. The cause is visible in the submit reply, which carries it in the exit
70 reason `executor start failed; durable request and admission charge are
retained: <cause>` (`agent_admission.py:453-461`); after that, no verb repeats
it. The charge stays held: nothing releases it, because the record's
`start_requested` is already `true` and the only agent release needs exactly
`false` (`agent_admission.py:557-566`), while the recovery pass cannot read the
state it would have to release. Only an operator reading the admitted record and
the submit reply can tell this apart from a job whose state file was readable
and later vanished. This is probably
the likeliest real misconfiguration (a typo in `runner_user`), and no test
among the FD-104 ones covers it.

No recovery reason is recorded or shown, before or after an agent restart:
while the agent holds the failed start's handle its descriptor keeps the job
lock and the pass skips the job as a live owner (`recovery.py:133-136`), and
the serve loop discards the pass's outcome (`agent_server.py:117`), so the
submit reply is the only place the cause appears. Correcting the cause
(for example `runner_user`, which is read once at policy load,
`agent_policy.py:266-271` / `agent_entry.py:81`) therefore needs an agent
restart, and must happen before submitting any other job (this work is not
resubmitted): every further job whose submit fails this way holds another
charge.

A later fix worth considering: resolve the runner user before
`mark_start_requested` (`agent_admission.py:439-442`), or at policy load, so a
bad `runner_user` refuses before the charge is taken. Source changes belong to a
later series.

What a caller's retry of the same request does: it is not a second launch. The
book returns the existing record with no handle, so `_submit_locked` never
reaches `executor.start` (`agent_admission.py:415-434`) and the reply is exit 75
(`executor has no state for job ...`, `:429-435`); `status` and `cancel` answer
the same 75. All three 75 answers are `tested`
(`test_a_missing_executor_state_record_answers_seventy_five_three_times` asserts
each of them). A same-id retry therefore answers 75 and launches nothing: the
work does not start that way either. Running the same work under a new job id
would start it, and that is exactly what the caller must not do — it is a
separate run that takes its own charge while this one stays held.

Close when: a failure before the first state write either answers a reason that
names the failed step and releases or states the retention, or recovery can
record it with no `state.json`.

Source: FD-104 series review (2026-12-01, "Failures before the first state
write").

## FD-122 — Nothing but the admission book refuses a second launch of a started job

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-104,
FD-105, FD-120.

`HostJobExecutor.start` writes the initial `state.json` without asking whether
one exists (`executor.py:424-439`; `_atomic_json` overwrites), and the later
confirmation write overwrites it again.
Today the only guard against a second launch is the
admission book: `submit` returns an existing record with no handle
(`admission.py:1053-1079`) and `_submit_locked` returns before `executor.start`
(`agent_admission.py:415-434`). Any bug or new caller path that reaches
`start` with a live record therefore overwrites a running job's state
(`executor.py:424-439`, `_atomic_json`). A second scope is not shown: a launch
needs a live handle, and systemd is expected to refuse a still-active unit
name, which this host's tests have not verified. The certain harm is the state
overwrite.

Close when: `start` refuses an existing record it did not write, with a test
that a second `start` of the same job id is refused and that the start's own
initial and confirmation writes still land.

Source: FD-104 series review (2026-12-01, "No second line of defence").

## FD-123 — The start gate's interruption settle is not replaced on the new test workers

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-104,
FD-119.

The FD-104 test workers replace `_settle_worker_interruption` with
`_reraising_settle` (`tests/test_agent_admission.py:2192`, `:2359`) so that a
regression fails quickly instead of hanging (that method catches `BaseException`
and retries, `executor_worker.py:2165-2196`). `_settle_interruption_before_run`
(`executor_worker.py:2199-2226`) keeps its own `while True`, and no worker built
by these FD-104 tests replaces it. It is called from the start gate
(`executor_worker.py:4198-4201`, around the `_await_scope_confirmation` call)
and from the worker entry for any other `BaseException` (`:4743`). Its loop
retries `_await_scope_confirmation` and waits through `self.waiter(1)`; a start
step that raises something other than `AdmissionError` or `OSError` could
therefore spin there instead of failing at the assertion the test meant to
reach. **PLAUSIBLE, not shown**: the obvious guard does not cover it — this loop
swallows both the interruption (`executor_worker.py:2205-2209`, `:2219-2224`)
and the waiter's own failure, so the tests' `_bounded_waiter` raising its
`AssertionError` there would be swallowed and the loop would continue. Nothing
on this branch drives that path: the method's own two tests
(`tests/test_agent_executor.py:5851-5893`) use a waiter that raises on its
first call, which this method treats like any other interruption and retries.

Close when: the test workers' hang guard covers the start gate too (replacing
`_settle_interruption_before_run` as well, or driving the same bounded waiter
through it), with a test that a start-gate regression fails on its own assertion
rather than on the waiter's limit.

Source: FD-104 series re-check (2026-12-01, L8).

## FD-124 — Recovery outcomes are discarded and never logged

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-104,
FD-121, FD-110.

The serve loop calls the recovery pass and throws its result away:
`agent_server.py:114-119` calls `recover_jobs()` inside a `try` whose `except
Exception: pass` swallows even the call's failure, and the returned outcomes
(`recovery.py:102-156`, one mapping per job) reach nothing. A retention it
cannot write down is therefore invisible: `_blocked` writes the reason into
`state.json` and appends it to `job.log` (`recovery.py:170-175`), but when
`worker._state()` raises — no `state.json`, as in FD-121 — its own caller
swallows the refusal (`recovery.py:141-147`) and the reason exists only in the
return value this loop discards. A retainer whose state is readable is not
invisible (`_blocked` also appends the reason to `job.log`), but nothing at all
records a retention whose state could not be written, nor the call's own failure.
The same discard applies to every job's outcome, not only the FD-121 one.

Close when: the serve loop logs each pass's outcome (job id, status and reason)
where an operator can read it, or writes an unreadable-state reason durable
somewhere else, with a test that a pass which cannot write into state still
leaves a readable record of why.

Source: FD-104 series re-check (2026-12-01, "Beyond the questions").

## FD-125 — The thrashguard design's `register` example sends a `unit` key the wire refuses

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-012,
FD-049, FD-109.

The `register` request's allowed-key list is `COMMON_KEYS` plus `id`,
`container`, `score`, `priority`, `kind`, `owner`, `run` and `heartbeat_s`
(`thrashguard/src/wire.rs:266-276`); any other key is refused `unknown-key`
through `into_object` (`wire.rs:276`, vocabulary `thrashguard/src/socket.rs:179-197`).
`unit` exists only in the `candidates` reply row
(`thrashguard/src/wire.rs:570-579`).

`docs/design/thrashguard/DESIGN.md:399-402` (section 6a) states fleetd's contract
as one `register` per job with
`{unit: <job name>, container: <container id>, score, priority, owner: "fleetd", run: <campaign/job id>}`. An implementer following it
builds a request the daemon refuses, and it omits a required key as well: `unit`
is not a key this verb accepts, and `id` is required
(`thrashguard/src/wire.rs:278`), so removing `unit` alone would still be refused.

Nothing was changed in `thrashguard/`; the design sentence is left as it stands
and the finding is recorded here.

Close when the design's `register` example names only keys the wire accepts
(`id`, `container`, `score`, `priority`, `kind`, `owner`, `run`, `heartbeat_s`),
names every required one (`id` and `container`, `thrashguard/src/wire.rs:278`), or
the wire is widened by a thrashguard change with its own review.

Source: FD-109 run 1 (2026-12-01, finding 1/2).

## FD-127 — Ruling D is enforced by documents only, and nothing refuses a start on a presence that is not false

**State:** OPEN. **Priority:** P2. **Filed:** 2026-12-01. **Links:** FD-109,
FD-126, FD-049.

First enablement of the executor is allowed only on a host whose recorded guard
presence is false, measured on thrashguard's own config path (main controller
ruling D, 2026-12-01), and the enable lists and
`fleetd/docs/CONSUMERS.md` say so. Nothing enforces it: `HostJobExecutor.start`
records the presence (`executor.py:415-439`) without refusing, and admission's
`_check_guard` (`admission.py:404-415`) admits `true` with the guard state `off`
or `report`, so a host can run a job whose running lane no cancel and no ceiling
can stop. A later code gate must refuse in `executor.start`, or at admission,
when the presence is not `False`, and it must cover the two separate presence
collections (the agent's admission pass and the executor's start pass), not only
one of them. It must also enforce the H2 path point: a recorded `false` counts
only when `[paths] guard_config` names the file thrashguard reads
(`/etc/thrashguard/thrashguard.toml`, `thrashguard/src/config.rs:32`, or the
`--config` of its unit, `thrashguard/deploy/systemd/thrashguard.service:10`); a
code default or check that keeps the collector's `false` bound to any other path
would certify a guard absence it never measured.

Close when a code path refuses a `start` or an admission whose presence is not
false, or whose guard config path is not the file thrashguard reads, with a test
showing the refusal and the enable path still working where presence is false.

Source: FD-109 series review (2026-12-01, ruling (2) and "Beyond the questions").

## FD-128 — The job record loses the guard reason, no verb shows the block, the start call has no time bound, and a FIFO can hang the content read

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-109,
FD-126.

Four limits of the start-time presence record:

- `agent_entry.guard_presence()` swallows every exception
  (`agent_entry.py:93-101`), so the executor's start pass records only a null
  presence with reason `not-collected` (`executor.py:421-423`) and the
  collection's own failure is lost.
- No verb shows the `guard` block a job's `state.json` recorded, so an operator
  cannot read from a supported command the value a job actually took.
- The `guard_presence()` call at start has no time bound, unlike admission's
  capacity call, so a slow guard path can stall `start`.
- A FIFO or an endless device at the configured guard config path can hang or
  exhaust the content read; that predates FD-126 and the presence `stat` does
  not cover it.

Close when the start record keeps the collection's own failure reason, a
supported verb answers a job's recorded `guard` block, the start-time call is
bounded, and a non-regular path (a FIFO included) can neither hang nor exhaust
a content read.

Source: FD-109 series review (2026-12-01, "Beyond the questions").

## FD-129 — The FD-109 series re-check's remaining wording follow-ups (F3 to F9) in the FD-109 documents

**State:** FIXED. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-109,
FD-126, FD-127.

The FD-109 series re-check
(`.controller-state/core/reviews/fd109-series-recheck-20261201.md`) closed B1
and F1 to F2 in a documents-only run; these are its remaining follow-ups, none
blocking, each as the report words it. All of them are closed: F3 by the two
tests named in its bullet, F4 to F9 in the documents; the bullets below stay as
written, for the record.

- **F3** (`docs/CONSUMERS.md:824-828`; also cited in `docs/SPEC.md` and
  `CHANGES.md`): the ceiling-stop test
  `test_a_ceiling_stop_alone_binds_error_without_a_cancel_even_with_unknown_presence`
  (`tests/test_agent_executor.py:996-1019`) presets `lane_error` and calls only
  `_bind_verdict`, so it pins only the ERROR binding; it never requests the stop,
  calls `_finalize_lane` or checks the release, and would still pass if
  finalization started deferring ceiling-only stops. The documents now mark the
  release after a ceiling stop alone as `code-read`
  (`executor_worker.py:4021`). Close with a real finalize-and-release test: a
  ceiling-stop-only lane that runs to its own end, finalizes as ERROR and releases
  its admission charge.
- **F4** (`KNOWN_ISSUES_TODO_BACKLOG.md:2427-2434`): the FD-109 ruling paragraph
  puts new facts into the ruling's mouth. Close by keeping the ruling's sentence as
  ruled and adding "Source check after the ruling: the charge stays held only after
  a cancel, while that worker lives; ...".
- **F5** (`docs/CONSUMERS.md` Cancel section and the FD-109 entry): the list of
  recovery proofs was incomplete. Close with: recovery also requires
  `start_confirmed`, a recoverable job state and no ambiguous lane start
  (`recovery.py:180-186`); the status comparison applies only when a status was
  recorded (`:375`); a recorded container that no longer exists passes; in exec mode
  the recorded persistent runner may still be running (`:441-451`); and replace
  "every recorded id that is not running or restarting" accordingly.
- **F6** (`docs/CONSUMERS.md` Cancel section, `:830-838`): the section cited
  `test_a_really_admitted_job_cancelled_before_its_lane_completes_as_cancelled`
  for "any presence value", while its docstring says presence false. Close by
  saying "(tested with presence false; for other values this is from source)".
- **F7** (`CHANGES.md:41`, and `docs/CONSUMERS.md` FD-126 passages and the
  `{"v": false}` table row): "read as absent there" points at 3.11-3.13, which
  raised, so say "on Python 3.14"; "Symbols are followed" should be
  "Symbolic links are followed"; "keeps `present: null` and admits the job"
  should say "and starts the job"; "The one difference from FD-126's predecessor"
  should be "What changed with FD-126", with the dangling parent link added to its
  list; and the `{"v": false}` table row should add "and no parent is a dangling
  link" and "only with the path check below".
- **F8** (`KNOWN_ISSUES_TODO_BACKLOG.md:3118-3124`): FD-126's run 3 red record
  overstates the red run: only the dangling-parent test failed on behaviour
  (`assert False is None`); the other two failed with `KeyError: 'reason'` from a
  wrong assertion, which `586856cf0` corrected. Close by adding that sentence.
- **F9** (`docs/SPEC.md`, `CHANGES.md`, `docs/DESIGN-FD-067-short-lane-observation.md`,
  `docs/CONSUMERS.md:767`): the enable lists say only "recorded false". Close by
  adding "measured on thrashguard's own config path (see the guard-presence
  section)" to each.

Close when every bullet is closed in the documents and F3 has a real
finalize-and-release test that would fail if a ceiling stop alone deferred.

Source: FD-109 series re-check (2026-12-01, follow-ups F3 to F9).

## FD-130 — No supported release path exists for a requested but unconfirmed start; required before enablement beyond one test host

**State:** OPEN. **Priority:** P2. **Filed:** 2026-12-01. **Links:** FD-104,
FD-097, FD-109, FD-067.

FD-104 is the case: a start that was requested and never confirmed keeps the
job's admission charge, and no supported agent verb releases it. The one
release an agent verb makes needs a durable `start_requested` of exactly
`false` (`agent_admission.py:557-566`), so a marker that reads `true`, is absent
or is a non-boolean is retained; `cancel` records stop intent and releases
nothing, and recovery retains the job.

The main controller ruled on 2026-12-01 (ruling 3) that this retention is
accepted for the first enablement of the executor on the one named test host of
`docs/CONSUMERS.md` "First enablement of the executor on one test host", and
that the operator may override it. This item files the missing capability that
ruling requires next: **a supported release path for a requested but unconfirmed
start, required before enablement beyond one test host.**

What a held charge costs the host meanwhile, read from source and not guessed.
Each admitted record keeps its whole admission charge: `charged_bytes` and
`planned_cores` per record become one `Charge` in the book's charge list
(`admission.py:195` the `Charge` fields, `:1224-1237` record fields,
`:1346-1355` `_book_charges`), and the
admission decision sums those charges against the host's capacity, so a charge
that is never released reduces the RAM bytes and the cores later candidates may
use (`admission.py:1424`, `fits = remaining_bytes >= eligibility.charge_bytes
and remaining_cores >= float(candidate["planned_cores"])`). On disk the job keeps two things: its admitted record
`<state-dir>/admission/admitted/<job_id>.json` (`admission.py:1029-1031`) and
its job directory `<state-dir>/jobs/<job_id>` with `request.json`, `state.json`
and `job.log` (`executor.py:330`, `:339-344`). No checkout was created: the
worker waits for its start confirmation (`executor_worker.py:4197-4202`) and
only then reads the request and creates the checkout (`:4207`, `:4216`), and a
start that is never confirmed never reaches that point; no unit of its own
remains once the worker exits (`executor.py:102`,
`systemd-run --scope --collect`, whose `--collect` drops the unit when the
process exits). While the job is not terminal, none of its group's `in.bundle` objects
can be collected either: one non-terminal job of a group protects every bundle
of that group from collection (`agent_verbs.py:1027-1036`, `:315-324`), so the
upload store can fill and refuse later `put`s. Nothing in the repository
releases that charge for this case today.

**An operator must not clean it up by hand**: no hand edit of the admission
book, of a job record or of `state.json`, and no resubmission of the same work
under a new job id (a new id is a second charge for work that may already be
running). No `inspect`, `status` or `fetch` verb shows this record's charge
either; `status` answers exit 70 for an admitted job while the executor is not
configured (`agent_admission.py:479-480`).

Close when: a supported, tested release path exists for a record whose
`start_requested` is not `false` after its start was requested and never
confirmed, and the documents name it.

## FD-131 — With presence true and `guard_deregistered` true, finalization falls into the "presence unknown" branch and defers forever

**State:** OPEN. **Priority:** P3. **Filed:** 2026-12-01. **Links:** FD-109,
FD-105, FD-125.

Filed only, not fixed, and unreachable today: no deregister client exists, so
`guard_deregistered` can never become true in production. The finalization in
`executor_worker.py:4029-4048` reads the guard as:

```python
if present is True and state.get("guard_deregistered") is not True:
    ...deregister...
elif present is not False:
    ...thrashguard-presence-unknown, defer...
```

With `present is True` and `guard_deregistered is True` the first `if` is false
and the `elif` is true, so the job is deferred as `thrashguard-presence-unknown`
for ever instead of finalizing. `_request_worker_stop` sets that flag
(`executor_worker.py:2621`, and the `_retry_state_save(guard_deregistered=True)`
in the same function), so every cancel that uses a future deregister client
reaches this state on its next finalization pass. The shape of the fix is
`elif present is not True and present is not False`.

Must be checked before any deregister client is merged: the first client makes
this path reachable on every cancelled true-presence job.

Close when: presence true with `guard_deregistered` true finalizes normally, and
a test with a deregister client proves it.

Source: FD-129 series review (2026-12-01, "Beyond the questions", B1).

## FD-132 — Decide before the host session whether it also does one live cancel of a running lane on a host with guard presence false

**State:** OPEN. **Priority:** P2. **Filed:** 2026-12-01. **Links:** FD-105,
FD-109, FD-097.

FD-105's cancel path has never been shown on a live host: the tests run it
through the real worker `run()` and the real `AdmissionBook`, and no live cancel
of a running lane exists. FD-105 says "Must be checked before
`executor_enabled = true`". The first-enablement host session is scarce, so this
decision is filed to be taken BEFORE it: does that session also do one live
cancel of a running lane, on this host, whose guard presence is false?

The acceptance procedure names this decision under its preconditions
(`docs/CONSUMERS.md` "First enablement of the executor on one test host", item
a) and requires the answer in the run record before the key goes true. The
procedure itself adds no third job for it; a decision to do the cancel adds it as
part of that run, not as a separate run.

Close when: the decision is recorded for the host session, or the workspace has
no such session left to decide for.

Source: FD-129 series review (2026-12-01, "Beyond the questions") and the main
controller's ruling of the same day.

## FD-126 — An unreadable or unstattable guard config read as absent, so `guard_present` was false and `frozen_units` said `thrashguard-absent`

**State:** FIXED (NO LIVE HOST RUN HAS CONFIRMED IT). **Priority:** P2.
**Filed:** 2026-12-01. **Links:** FD-109, FD-049, TG-1.

`_guard_facts` decided presence with `present = config_path.is_file()`
(`fleetd/src/fleetd/facts.py:910` before this fix). `Path.is_file()` answers
`False` when its `stat` fails with `EACCES` on Python 3.14 (measured here with an
injected fault), and on Python 3.11 to 3.13 the same call raised; either way a
guard configuration that is installed but cannot be checked, or cannot be
stat'ed at all, was
recorded as `guard_present: false` and `guard.frozen_units` as
`thrashguard-absent` (or, on the versions that raised, made collection fail).
That is the "absence for emptiness" shape: the consumer
cannot tell "there is no guard config" from "I could not tell". A wrong `false`
is the one value that permits first executor enablement under ruling D, so the
fold was a false certification in the direction that matters.

Corrected (`fleetd/src/fleetd/facts.py:909-954`): only a `stat` that reports
`FileNotFoundError` records false, and only when no parent of the path is a
symbolic link whose target is missing; the path's own `lstat` status being a
regular file (symbolic links are followed to the final target) records true,
including when its content is unreadable or unparsable; a failing `stat` with
any other `OSError` (EACCES, EIO, ENOTDIR, ...), a path that exists but is not a
regular file, a symbolic link whose target does not exist, and a path below such
a link record **unknown** (`{"v": null, "reason": "guard configuration presence
is unknown (<the failure>)"}`) with `frozen_units` reason
`guard-presence-unknown: <the same failure>`. Facts collection does not raise
because of the guard path on any Python version.

The red commit is `264d9fa84`: its lane run failed exactly the six new cases
(`test_guard_stat_permission_denied_records_unknown_not_absent`,
`test_guard_stat_other_oserror_records_unknown_not_absent`,
`test_guard_path_below_a_non_directory_records_unknown_not_absent`,
`test_guard_path_that_is_a_directory_records_unknown_not_absent`,
`test_guard_path_dangling_symlink_records_unknown_not_absent`,
`test_guard_symlink_whose_target_cannot_be_checked_records_unknown_not_absent`,
all in `tests/test_facts.py`) and passed the rest, including
`test_guard_regular_file_with_unreadable_content_is_still_present`. The fix
commit is `a6bfeb2bc`, whose `r0-r1` lane passed with coverage at the floor.

The series review of `470beb872` added the remaining cases (run 3, 2026-12-01):
the red commit `d9dd92b1a` added
`test_guard_path_below_a_dangling_parent_symlink_records_unknown_not_absent`,
`test_guard_path_below_a_parent_symlink_to_existing_directory_stays_absent` and
`test_guard_symlink_to_regular_file_records_present`; its `r0-r1` lane failed
exactly those three (run `rgw-r0-r1-20261201T142438-v1001`), and the fix commit
`586856cf0` made its `r0-r1` lane pass (run `rgw-r0-r1-20261201T142652-v1001`) with
coverage at the floor. That red run was overstated at first: only the
dangling-parent test failed on behaviour (`assert False is None`); the other two
failed with `KeyError: 'reason'` from a wrong assertion, which `586856cf0`
corrected. The run was red, but two of the three were red for the assertion
rather than for the recorded value. The fix answers unknown for a dangling or uncheckable link
in a parent of the configured path, and keeps false below existing directories and
below a parent link whose target directory exists.

**H2 — the configured path is not necessarily the file thrashguard reads.** No
code ties `[paths] guard_config` to the configuration thrashguard loads: the
collector answers only for the path the configuration names. Any later code
default or check that reads a guard configuration must use the file thrashguard
reads — `/etc/thrashguard/thrashguard.toml` (`thrashguard/src/config.rs:32`) or
the `--config` of its unit (`thrashguard/deploy/systemd/thrashguard.service:10`) —
and must not accept a `false` measured on another path as guard absence.

Every consumer treats unknown correctly already: admission refuses on an
unknown `guard_present` (`admission.py:402-408`, test
`test_unknown_guard_presence_refuses_admission`); the worker's running-lane
cancel and both ceiling stops refuse to send TERM when presence is neither `true`
nor `false` (`executor_worker.py:2584-2626`, `:4029-4050`, via
`_check_lane_log_limit` `:1198-1218` and `_check_checkout_limit` `:1054-1066`);
`HostJobExecutor.start` records `present: null` with reason `not-collected`
(`executor.py:415-439`); `agent_entry.guard_presence` maps a non-boolean to
`None` (`agent_entry.py:93-101`); and `agent_capacity.py:156` keeps the fact
unknown through `Fact.unknown`. No current caller of these facts treats unknown
as absent.

Unverified: no live host run has produced the new value. The main controller's
read-only check of 2026-12-01 found `/etc/cgprofile` present and `guard.toml`
absent on v1001 and r1002, with no `facts.toml` there, so no host has yet shown
unknown presence or a stat failure in production. That check read the
`/etc/cgprofile` path fleetd's own example names, not the file thrashguard
reads (`/etc/thrashguard/thrashguard.toml`), so it says nothing about a
thrashguard guard on those hosts.

Close when a live host whose guard config path cannot be checked (`stat` fails,
a dangling link at the path or in a parent, a non-regular path) records
`guard_present` as null with that reason, and its admission and cancel paths
refuse accordingly. An unreadable or unparsable *content* does not count: that
records true.

Source: FD-109 run 1 (2026-12-01, finding 4) and the main controller's ruling of
the same day.

