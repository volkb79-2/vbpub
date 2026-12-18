<!-- Evidence scrub 2026-11-10: environment-specific host identities, host addresses, controller paths, SSH key material and fingerprints were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
<!-- Evidence scrub 2026-11-10: environment-specific home, checkout, worktree, and per-run temporary paths were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# run-gate — known issues, TODO, and backlog

Created 2026-08-22 from the adversarial review of the estate-wide adoption
wave (`vbpub@4c6eb2b6..91959b3a`: eight projects adopted run-gate as SSOT
test definition, consumers shrunk to thin pointers, full gate sweep green).
Two independent fresh-eyes reviewers (correctness + consumer UX) plus a CLI
audit; every entry below was confirmed in source before filing. IDs are
`RG-N`, allocated sequentially in this file (no other allocator exists).

Normative behavior belongs in [`SPEC.md`](SPEC.md) (§9 already tracks some
deferred items — cross-references noted per entry). A FIXED entry means code,
tests, and docs landed together. Relationship to SPEC §9's own open items:
budget enforcement (RG-7 context), async long lanes, dstdns adoption, and
Docker-probe slice verification are NOT re-filed here; they stay owned by
SPEC §9.

## Status

| ID | Summary | Severity | Status |
|---|---|---|---|
| RG-1 | Conjunction lanes silently drop `--worktree` and `--allow-dirty` — a daemon override can vanish into a false PASS | Major | FIXED 2026-08-24 |
| RG-2 | Pointer↔lane linkage untested estate-wide: meta-tests certify `run-gate.toml` while the daemon executes the trove pointer | Major | FIXED 2026-08-24 |
| RG-3 | Dual-mount degenerates outside the cockpit namespace (`phys == repo` collapses both mounts) | Minor | FIXED 2026-08-24 |
| RG-4 | `pins.version` is validated but never checked — provenance theater claiming more than the check performs | Minor | FIXED 2026-08-24 |
| RG-5 | `{worktree}` textual substitution: quoting/injection surface, doubled sites in pointer argvs | Minor | FIXED 2026-08-24 |
| RG-6 | Exec-mode refusal prescribes a ciu-specific remedy for every project | Minor | FIXED 2026-08-24 |
| RG-7 | `usage()`/`--list` do not surface the environment contract or lane metadata (budget, clean_tree, description) | Minor | FIXED 2026-08-24 |
| RG-8 | No `--dry-run`: resolved docker argv/mounts/slice cannot be inspected without executing | Enhancement | FIXED 2026-08-24 |
| RG-9 | No `doctor` preflight subcommand | Enhancement | FIXED 2026-08-24 |
| RG-10 | Verdict/evidence artifact path printed only for ephemeral-container assay lanes; exec-mode prints nothing | Minor | FIXED 2026-08-24 |
| RG-11 | Uniform exit code 1 for every refusal — scripting cannot distinguish config error / dirty refusal / infrastructure failure | Minor | FIXED 2026-08-24 |
| RG-12 | Failing-container evidence destroyed: only last stderr line kept, container removed in `finally` | Minor | FIXED 2026-08-24 |
| RG-13 | Docs gaps: no end-to-end worked example; gitignore obligation unstated; adoption step 4 executed by zero projects; no root-level discovery; budget↔timeout drift unguarded | Minor | FIXED 2026-08-24 |
| RG-14 | Release model: wheel as second artifact beside the canonical script | Enhancement | FIXED 2026-08-24 |
| RG-15 | Assay lanes must execute in the selected worktree, not the invoking checkout | Major | FIXED 2026-08-24 |
| RG-16 | Central configs should be allowed to define shared lanes | Major | FIXED 2026-08-24 |
| RG-17 | required-env forwarding completeness (schema-oracle credentials silently dropped) | Major | FIXED 2026-08-24 |
| RG-18 | no pg_dump/PostgreSQL version-mismatch guard for schema lanes | Minor | OPEN — dstdns-side scope (schema-gate.sh), not run-gate.py; see body |
| RG-19 | schema-lane credential propagation must be verified by the gate, not by test failure | Major | FIXED 2026-08-24 |
| RG-20 | replace global gate flock with resource-aware admission | Enhancement | FIXED 2026-08-24 |
| RG-21 | linked-worktree checkouts break host-path-mapped lanes (srdm covergate evidence) | Minor | FIXED 2026-08-31 (rev 26) — directions 2+3 (doctor warning + docs); direction 1 is harness-side, not run-gate's to build |
| RG-22 | `git config --global safe.directory "*"` fails when global config already has safe.directory entries | Minor | FIXED 2026-08-24 |
| RG-23 | exec-mode's hardcoded env-forward allowlist was dropped with no consumer migration; unmigrated consumers silently stop forwarding `RUN_LIVE_TESTS`/`MOCK_MODE` | Major | FIXED 2026-08-31 (rev 25) — run-gate half; dstdns half open in its own repo |
| RG-24 | `resolve_container_name()` derives an exec-mode container's name from the shared-`.git`-owning repo's `ciu.global.toml`, never the judged worktree's own — a multi-instance (Mode-B) worktree's live lane silently targets the WRONG deployed container | Major | FIXED 2026-08-31 (rev 24) |
| RG-25 | `doctor`/`--check-env` cannot see that an assay lane's language needs a toolchain (node, go helper) in its environment — consume `assay lanes --json` (assay B044) for a per-lane fitness check; backport of ciu CIU-72 (b) | Enhancement | FIXED 2026-08-31 (rev 27) |
| RG-26 | no `--base REF` passthrough to `assay run --request-base` — assay B019 (≥ 3.0.0) unusable from the gate; delegating lanes DERIVED from `assay lanes --json`, no new lane key; backport of ciu CIU-72 (c), absorbs v8 proposal N12 | Major | FIXED 2026-08-31 (rev 28) |
| RG-28 | `run_host_lane` raised `KeyError('argv')` for a `kind = "assay"` lane on the built-in `host` environment — a config the validator ACCEPTS, so a traceback for a legal declaration (R-04) | Minor | FIXED 2026-08-31 (rev 28) |
| RG-29 | `cmru/run-gate.toml [lanes.assay]` pins a sidecar (`tools/assay/assay-2.2.0.pyz.sha256`) that no longer exists — cmru vendored 2.3.0 — which makes run-gate-project's OWN gate lane red via `validate-pointers` | Major | FIXED 2026-08-31 — cmru-side config (`cmru/run-gate.toml`), all four filename sites moved to 2.3.0 |
| RG-27 | run-gate has no persisted per-lane-per-commit invocation history and no query verb — a controller deciding sync-vs-async/defer rigor has no data; retriaged from ciu CIU-55 (2026-08-25) to run-gate, which is the layer with direct invocation visibility in the current (pre-v8) architecture | Enhancement | FIXED 2026-08-31 (rev 30, run-gate-P03) — `history [LANE] [--json]` verb; store `<project>/.run-gate/history.json`, per (judged worktree × project) |
| RG-30 | `doctor` and `--check-env` both pass `None` to `resolve_repo_and_worktree` (`run-gate.py:1789`, `:2068`) instead of the caller's `--worktree` value, so `doctor --worktree B` silently reports the INVOKING tree's answers, not B's — including RG-21's worktree-specific host-lane git-view WARN, which is exactly the per-tree answer that can legitimately differ | Medium | FIXED 2026-08-31 (rev 31, run-gate-P04) — new shared `resolve_worktree_scope()` (validates a real git worktree, refuses by name otherwise); `doctor`'s per-tree checks (git identity, RG-21 warning, mountinfo) and the shared `assay_toolchain_findings()` probe's `cd` target (used by both `doctor` and `--check-env`) now resolve/relocate under `--worktree`, disclosed in the report; `--check-env`'s env-drift scan follows it too and refuses upfront on a bad override (no per-check ledger to degrade into). SPEC `R-37` (`R-37a`/`R-37b`/`R-37c`). `./run-gate.py selftest` green: 394 passed, 2 skipped, diff-coverage 22/22 = 100.0%, exit 0 (commit `929be064`) |
| RG-31 | `assay_toolchain_findings()`'s own `resolve_repo_and_worktree` call (the toolchain-fitness probe shared by `doctor` check 5 and `--check-env`) still takes the RAW `worktree_override` string, not RG-30's new validated `resolve_worktree_scope()` — so a bad `--worktree` combined with an assay lane present degrades safely (a `[SKIP]` on that check, no false-`[OK]`) but with a MISLEADING reason string (blames "an assay older than 3.2.0" rather than naming the real `--worktree` problem, which `doctor` check 3 already reported correctly two checks earlier in the same report) | Low | FIXED 2026-09-01 (rev 32) — routed through `resolve_worktree_scope()`, the same validated resolver check 3 and `--check-env` already use; a bad override now raises the identical `GateError` and the existing per-lane `except GateError` SKIP handler reports the real cause, never a guess about assay's version. New regression test `test_bad_worktree_skip_names_the_real_problem_not_assay_version` asserts the SKIP line repeats check 3's own "not a directory" cause and never says "older than 3.2.0". `./run-gate.py selftest --allow-dirty` green: 395 passed, 2 skipped, diff-coverage 0/0 = 100.0% (pre-commit run), exit 0 |
| RG-32 | `[lanes.*.pins.*].budget` is silently inert — run-gate never read it, the governing value is the target `assay.toml`'s own `[lanes.<assay_lane>] budget`, and the key sits one nesting level below a REAL lane-level `budget` that reads identically (misread three times in one dstdns session) | Major | FIXED 2026-09-02 (rev 34, SPEC `R-08a`) — **BREAKING**: refused at load by name with the owner and the remedy; pin tables now validate their keys (`sha256`, `version`, nothing else), and a misplaced key that is itself a LANE key is named as one ("move it, do not delete it"); migration is TWO rounds over 18 of 35 dstdns lanes as measured 2026-09-03 (parsed, RW-13/RW-30; re-measure command in CHANGES), in CHANGES |
| RG-33 | `kind = "assay"` mutation lanes never receive `--resume` (or `--progress`), so a budget-capped retry re-tests every mutant from #1 — dstdns `sql-mutation`, three 120-minute retries spent on the first of four target files, `.assay/mutation-state/` never written | Major | FIXED 2026-09-02 (rev 33, SPEC `R-38`) — every assay-kind invocation now carries `--resume --progress .assay/progress-<assay_lane>.jsonl` unconditionally (no-ops without R2, per assay's own contract); a pin declaring a judge older than 2.4.1 refuses by name at argv construction; five new tests in `TestResumeAndProgressAlways` including the executed host-runner argv and the dry-run docker argv line; assay's own gate script mirrors it in the assay wave |
| RG-34 | a `kind = "command"` container lane whose `argv[0]` is a bare relative script path resolves against the container's `--workdir`, so it dies with `exit 127` in any container that mounts only the judged worktree (dstdns P152's `schema` lane, 100% reproducible) while working under the shared full-repo mount | Major | FIXED 2026-09-02 (rev 34, SPEC `R-30b`) — run-gate's half: `doctor` names the lane, the element, the fix and the mechanism; a WARNING, never a refusal, and run-gate never rewrites a consumer's argv. CLOSED 2026-09-03 (RW-26): the argv edit itself is dstdns-side, so the live `scale-admission` hit is a line in the dstdns notification, not an acceptance box run-gate can never tick |
| RG-35 | a lane's container outlives a dead run-gate client (`docker run -d` … `rm -f` in a `finally` the client never reaches), but nothing re-attaches: exit status, evidence and history are lost and the next invocation starts a DUPLICATE container for the same lane — the one-gate rule broken by the tool | Major | FIXED 2026-09-02 (rev 34, SPEC `R-39`) — `.run-gate/inflight/<lane>.json`, automatic re-attach/collect/report-lost, `--fresh` escape, commit mismatch refused |
| RG-36 | the only liveness signal for a long assay lane was a guessed total `budget`; progress made rate/ETA/stall observable but run-gate initially read none of it | Major | FIXED 2026-09-02 (rev 34, SPEC `R-40`) — progress disclosure and `stall_timeout`; **budget enforcement was added in rev 49 under RG-63** and now bounds execution time after admission and runner-lock acquisition |
| RG-37 | exec-mode container derivation (`run-gate.py` `resolve_container_name`, R-14a) reads `deploy.project_name` + `deploy.environment_tag` (fallback `deploy.network_name`) from the consumer's rendered `ciu.global.toml`; a CIU v8 checkout (SPEC-V8 draft.3, ciu CIU-92) renders `ciu.resolved.toml` instead, with identities as data under `[resolved.identities.<realization>.<service>] container_name`, and has no `deploy` table — every dstdns exec lane would fail container resolution the day dstdns moves to v8, while the operator decided (2026-09-02) that run-gate STAYS maintained in parallel with `ciu gate` and is "aligned with future changes in ciu v8" | Major | OPEN 2026-09-02 — filed from the v8 design review (ciu `docs/CIU-V8-ADVERSARIAL-REVIEW-2026-09-02.md` R-01, proposal §4.4 V8-19 / §4.11 N18): additive lookup order — when `ciu.resolved.toml` exists in the judged checkout, resolve `environments.<n>.container_name` (or a new `exec_in = "<realization>.<service>"` key) through `resolved.identities`, otherwise keep the v7 path; `kind = "sequence"` in-process conjunction lanes (N21) are the second alignment item |
| RG-42 | `TestPointerLinkageEstate`'s estate-wide sweep (`glob("*/nyxloom-trove/nyxloom.toml")`) certifies every subproject's declared gate pointers against real lanes on EVERY run-gate-project selftest, with no way for a subproject that is mid-bootstrap to say "not yet" — the ciu8 carve (`ciu8-P001`) hand-declared `[gates.tester-unified]` pointing at a `run-gate.toml` its own Part A bootstrap contract creates LATER, by design (mirrors `ciu/nyxloom-trove/nyxloom.toml`'s own pattern), which makes run-gate-project's OWN registered gate red for every consumer from the moment that trove is committed until the subproject's bootstrap actually lands — confirmed NOT caused by this wave or by RG-39 (reproduced identically on main's tip immediately before RG-39's own merge, `471703ee`) | Medium | OPEN 2026-09-03 — self-resolving once `ciu8-P001`'s Part A bootstrap creates `ciu8/run-gate.toml` (tracked separately in ciu8's own trove, not here); if a subproject bootstrap regularly outlives one gate cycle, the estate sweep could gain an opt-out (e.g. a `bootstrapping = true` key in `[project]`, skipped by `ESTATE_DOCS` until cleared) rather than every consumer tolerating a red selftest meanwhile — not built, no second occurrence yet to justify the mechanism |
| RG-43 | `'host' becomes a container default, 'bare-host' is the literal old behavior` (rev 36, SPEC `R-42`) landed on `debian-install-update` (commit `e7d5cd7c`) tagged `RG-39`/`R-39` in its own comments and `__revision__` history at merge time — a real collision with main's OWN unrelated RG-39 (exec-mode internal mutual exclusion, rev 35, SPEC `R-41`), caught and renumbered while merging `origin/main` into that branch (2026-09-03) rather than at the point of origin. The feature itself: `environment = "host"` (default) now resolves to a synthetic container environment instead of literal bare execution; `environment = "bare-host"` is the new name for the old behavior | Major | FIXED (the flip itself; SEE OPEN NOTE) 2026-09-02 (rev 36 numbering as of the 2026-09-03 merge) — the flip's own commit message says explicitly: "NOT done here, deliberately: the estate-wide sweep across every other `environment = "host"` lane (~14 projects) this flip affects." That sweep has not happened as of this filing — every one of those ~14 projects' `host` lanes now runs containerized instead of bare the moment this branch reaches main, unverified. **2026-09-08 (run-gate-P05):** the sweep gap reached run-gate-project's OWN code too — `main()`'s `--fresh` refusal (`not env` branch) is now reached only by `environment = "bare-host"` (the built-in host env resolves non-empty post-flip), but the refusal MESSAGE still said "the built-in host environment" and `TestFreshFlagScope::test_a_host_lane_refuses_it` still constructed an `environment = "host"` lane to exercise it — silently testing NOTHING once RG-43 shipped (the refusal never fires for `host` anymore; the test passed only because `--fresh` on a fresh `host` lane happens to also exit non-zero for an unrelated reason, a real container-launching lane trying to reach `ghcr.io`, which coincidentally matched `== 2` on THIS host's docker access but is environment-dependent and not what the test claims to prove). Fixed: message corrected to name `'bare-host'`, the test renamed and reconfigured to actually exercise it, and a new regression guard (`test_a_host_lane_no_longer_refuses_it`, fully docker-mocked) pins that `environment = "host"` genuinely does NOT refuse `--fresh` post-RG-43, so a future accidental re-widening of the `not env` check is caught. Found while getting run-gate-project's own `./run-gate.py selftest` gate green for the RG-44/RG-38/RG-40 batch — this is the estate-wide sweep's remaining scope (~14 external projects) still open, unrelated to this internal fix |
| RG-41 | a container `kind = "command"` lane has NO liveness signal at all: `stall_timeout` is refused there (rev 34, R-40c — it is judged from a progress file only an assay lane writes), so the lane shape most likely to hang is the one run-gate cannot bound except by a `budget` it never enforces | Major | FIXED 2026-09-08 (rev 38, run-gate-P06) — `stall_timeout` is legal on a `kind = "command"` container lane too now, judged from log-stream silence via a new `LogStreamWatch` (mirrors `ProgressWatch`'s poll-and-report shape, sourced from a background thread pumping `docker logs --timestamps -f`'s stdout). The pass-through stays live and in order (RW-9's own stated cost of this item); source disclosed by name on the fresh, re-attach and follow paths alike (`print_lane_bounds`, one site). An assay lane's behavior is unchanged. Round-1 adversarial review found the re-attach case was NOT actually correct (a hung container's replayed backlog read as `age ≈ 0`, silently granting amnesty) — fixed via the same wall-clock-translation mechanism RW-27 already proved for `ProgressWatch`'s mtime, using docker's own per-line `--timestamps` stamp. Proven end to end against a real container poll loop (a dedicated fake-docker log-stream shim) plus a red-first-proven unit suite for `LogStreamWatch`, including the re-attach-staleness case itself. Follower stall-detection (a pre-existing, unrelated gap RG-41 only widens exposure to) filed separately as RG-46 |
| RG-40 | `tools/coverage_gate.py` takes its changed-line numbers from `git diff base..HEAD` (committed) but its coverage from the file ON DISK, so running the `selftest` lane with `--allow-dirty` over an uncommitted change reports lines as uncovered that are covered — the two are offset by whatever the working tree added above them | Medium | FIXED 2026-09-08 (rev 37, run-gate-P05) — `_git_added_lines` now diffs `base_rev` alone (working tree, not `HEAD`): byte-identical to the old result on a clean tree, correct on a dirty one, no dirty/clean branch to keep in sync. Red-first proven with a real temp-git-repo regression test |
| RG-38 | resume state lives under the JUDGED project root, so a fresh worktree per run (cmru release transaction, Mode-B instances) loses it and a retry restarts from mutant #1 despite `--resume` | Medium | FIXED 2026-09-08 (rev 37, run-gate-P05) — assay B066 (`--state-dir`) shipped in assay-v5.2.0, unblocking this; every assay-kind lane on all three runners (container, exec, bare-host) now passes `--state-dir <repo>/.run-gate/assay-state/<project>/`, `repo` (the checkout owning the shared `.git`) being durable by construction even when the judged worktree is not; an older pin refuses by name (R-38's own floor extended to 5.2.0). Verified via the real, executed judge argv (fake-assay end-to-end test); the resume mechanics themselves are assay's own, already covered by assay's suite |
| RG-44 | `GONE_SIGNALS` matches docker's "gone" stderr case-sensitively; this docker version emits lowercase and the container-truly-gone case is never recognized | Major | FIXED 2026-09-08 (rev 37, run-gate-P05) — case-folded the match (`signal.lower() in stderr.lower()`); a genuinely gone container on this host's docker no longer wedges the lane with a stale inflight record. Red-first proven with a regression test reproducing the exact reported wording |
| RG-45 | a `vitest`-backed lane (`kind = "command"` or `kind = "assay"` coverage) can exit non-zero purely from vitest's own internal worker/main RPC heartbeat (birpc, hardcoded 60s timeout, no config path in any pool type) tripping under HOST-WIDE multi-tenant CPU contention across DIFFERENT repos' containers — RG-39's exec lock only serializes SAME-container access within one tool, it does not bound the SUM of concurrently-active gate containers' CPU quotas against the host's real core count | Major | CLOSED 2026-09-30 — resolved in Assay B078 (released in assay-v7.1.1); no run-gate fix required, detailed disposition below |
| RG-46 | a FOLLOWER (a client re-attaching to a lane whose inflight record names a still-alive owner) performs no independent stall detection of its own — `follow_container` arms neither `ProgressWatch` nor `LogStreamWatch`, by design (RW-14: "does NOT remove the container... all three belong to the client that started the run"), so if the OWNER is killed before its own `stall_timeout` fires, the follower just blocks on `docker wait`/`docker logs -f` forever, with nothing left to notice the container is silent | Minor | OPEN 2026-09-08 — found during RG-41's round-2 adversarial review; pre-existing (the same gap already applied to any assay lane declaring `stall_timeout` — `follow_container` has never armed a watch), RG-41 only widens exposure by lane COUNT (5 command lanes vs 3 assay lanes, RG-41's own backlog count). Not fixed as part of RG-41: a follower deciding to act on a stall it detects independently is a real design question (does it save evidence and `rm -f` a container it does not own? at minimum it would need the SAME owner-liveness re-check `promote_follower` already does before acting) that deserves its own scoped decision, not a silent addition to an unrelated item |
| RG-39 | run-gate has no internal mutual exclusion around the `docker exec`/`docker run` it performs into a resolved container, so every consumer must remember to wrap each invocation in its own `flock` (dstdns `GUIDE.md` §1) or two lanes racing the SAME container silently contaminate each other's evidence — but `resolve_container_name()` (the same function RG-37 tracks) already computes the exact container identity BEFORE that exec, every single call, so the tool already has everything it needs to serialize itself | Medium | FIXED 2026-09-03 (rev 35, SPEC `R-41`) — refinements (1) and (2) below, built exactly as specified; refinement (3) deliberately NOT built (RG-37, the v8 `ciu.resolved.toml` container-identity path, doesn't exist yet). New `acquire_exec_lock()` takes `<run-gate-state>-exec-<container>.lock` (RG-20's `_open_lockfile()` discipline, now factored into a shared helper) on the container name `resolve_container_name()` resolves — resolved ONCE in `main()`, threaded into `run_exec_lane()` (no longer re-derived there) so the lock key and the `docker exec` target can never drift apart. Acquired strictly after `acquire_shared_locks()`'s locks in `main()`'s dispatch, released from the SAME `finally` (`exec_lock_fd`, closed before the shared-infra fds — LIFO, not load-bearing). `LOCK_EX` blocking with a `waiting for container '<name>' — another gate holds <path>` line; `--dry-run` prints the planned lock (name + path) and never blocks. Five new tests in `TestExecModeMutex`: same-container serialization (thread-raced, proven genuinely red pre-fix — a leaked lock fd on that test's own assertion failure path self-deadlocked the NEXT test via flock()'s per-open-file-description semantics, fixed with a try/finally, unrelated to the shipped fix itself), isolated containers never contend, `--dry-run` never blocks, the lock releases even when the lane raises (finally path), and a direct ordering assertion (shared-infra locks acquired before the exec lock); a sixth test (added after the first `selftest` run below caught it uncovered) exercises `acquire_exec_lock()`'s OSError branch, in-process (a `run_tool()` subprocess, RG-20's own precedent's pattern, is invisible to this suite's coverage instrumentation). Red-first proven: a scoped `git stash` of `run-gate.py` alone (fix reverted, tests kept) reproduced 3/5 new tests failing for the expected reasons before the fix, restored clean after. `./run-gate.py selftest` green (post-commit `2c6b2bbc` + a same-day coverage follow-up): 495 passed, 2 skipped, diff-coverage 25/25 = 100.0% (≥ 100.0% floor), exit 0. Originally filed from dstdns (D-321/D-339/D-321-correction): acquire an internal `flock` keyed by the resolved container name (or `${project_name}-${environment_tag}`, the same pair `resolve_container_name()` already reads) around the exec/run call itself, so a caller-side `flock` is no longer required for correctness, only for pre-emptive scheduling (e.g. a caller who wants to skip a busy container rather than block). A genuinely independent container (different `project_name`/`environment_tag`, including a Mode-B instance) naturally gets a distinct lock name and runs unblocked; two consumers that resolve to the SAME container (main's shared instance, or ciu's `--shared-infra-ref-services`) naturally serialize correctly with no caller coordination needed. Cross-reference RG-37: whichever container-identity resolution path RG-37 adds for `ciu.resolved.toml` (v8) should feed the SAME lock key, not a second scheme. **2026-09-03 (ciu v8 design, SPEC-V8 draft.5 / proposal rev 3.2 §4.11 N22): buildable as described, with three refinements.** (1) Exec mode only — an ephemeral `docker run` container is per invocation, there is nothing to serialize. (2) Take the lock AFTER `acquire_shared_locks()`' sorted shared-infra locks and release it in the same `finally` — a fixed global order (shared-infra, then the exec target) so no ABBA with RG-20 is possible; `<run-gate-state>-exec-<container>.lock` with RG-20's 0600+O_NOFOLLOW discipline, LOCK_EX blocking with a "waiting for container X — another gate holds …" line, dry runs plan but never block (`acquire_shared_locks` is the pattern to copy); hold across the whole `run_exec_lane()` including evidence collection, and keep `flush_run_record` outside it (RG-27). (3) Alignment with v8: once RG-37 reads `ciu.resolved.toml`, key the lock on the owning Realization's **stack directory** (`[realization.<R>] location` of the container's owner, `flock` on the directory) instead of a name — draft.5 S14.4.7 declares the checkout root and the stack directory the ONLY canonical lock keys, `ciu gate` exec lanes take that same directory lock (S16.5.7) and `ciu lease acquire --realization` exposes it, so v7 run-gate and v8 ciu serialize against each other during the cutover; the name-keyed `/tmp` file is the v7-only form. The caller-side `flock` of dstdns GUIDE §1 stays valid as an outer lock (always acquired first → consistent order) and becomes optional for correctness |
| RG-47 | `--worktree` selected the judged files but not `run-gate.toml`, so main's lanes could judge a worktree and hide lanes that existed only there | Major | FIXED 2026-10-04 (rev 47): project and inherited config resolve from the selected worktree, including monorepo-relative projects; missing project config refuses; path and SHA-256 are printed/recorded. Merged duplicate RG-65 here |
| RG-48 | lane worker count could disagree with the environment CPU cap when `resources.cpus` was absent | Major | FIXED 2026-09-12 — `doctor` names the missing cap; environment-level `resources.cpus` now supplies the shared limit |
| RG-49 | `--state-dir` setup fails against root-owned parents in partial-bind worktree containers | Major | FIXED 2026-10-04 (rev 50), collision follow-up rev 54: read-only state-root preflight and durable mount; external project keys use SHA-256 to avoid path-separator collisions |
| RG-50 | B065's first-candidate rate calculation produced a negative rate from Assay's `-1` baseline | Minor | FIXED 2026-09-10 |
| RG-51 | delegated lanes could derive their default comparison base from stale upstream state | Major | FIXED 2026-09-11 (rev 40), with ciu CIU-106 |
| RG-52 | composite-lane base substitution used unquoted shell text | Major | FIXED 2026-09-11 (rev 40) |
| RG-53 | `coverage_gate.py` ignored `missing_branches` while claiming branch coverage | Minor | FIXED 2026-09-12 (RG-55 wave) |
| RG-54 | Assay's merge-commit base behavior contradicted the apparent resolved base | Major | CLOSED 2026-09-30 — first-parent behavior is deliberate and false PASS is blocked |
| RG-55 | no per-lane resource profile was measured or persisted | Major | FIXED 2026-09-12 |
| RG-56 | profiler-registry admission has no atomic capacity reservation | Minor | OPEN |
| RG-57 | bare-host lanes did not record resource profiles | Minor | FIXED 2026-09-12 |
| RG-58 | bare-host `stall_timeout` declarations had no config-load warning | Minor | FIXED 2026-09-12 |
| RG-59 | daemon-absent profiling warning named the wrong cause | Minor | FIXED 2026-09-12 |
| RG-60 | exec-lane profiling had no inflight recovery record | Major | FIXED 2026-09-12 |
| RG-61 | RG-55 wave left documentation drift | Minor | FIXED 2026-09-12 |
| RG-62 | two order-/timing-sensitive selftest flakes were found live | Minor | FIXED (tests only): developed 2026-10-07 in package RG-SMALL, integrated into main 2026-10-21 (INT-02); no production code change: the pairing rot-guard scans the troves itself; the history duration test freezes its clock |
| RG-63 | assay lane budget included time queued on the exec lock | Major | FIXED 2026-10-04 (rev 49): budget starts after admission and runner locks |
| RG-64 | caller-side lock checks could not reliably diagnose actual container occupancy | Minor | FIXED 2026-10-04 (rev 51): `status` reads internal exec-lock holders/waiters, selected-tree inflight records, and daemon-wide admission state |
| RG-65 | duplicate of RG-47: worktree-only lanes were hidden by invoking-CWD config resolution | Major | MERGED INTO RG-47 2026-10-04 (rev 47) |
| RG-66 | no way to pass assay's `--reuse-from` / `--rejudge` through `run-gate <lane>`, so assay 7.1+ provenance-safe selective R2 reruns cannot be used via the gate | Minor | FIXED 2026-10-04 (rev 49): assay-only selective flags are forwarded |
| RG-67 | no per-environment (per-runner-container) invocation limit, and a composite lane does not declare which runners its members use, so consumers hand-hold whole-invocation flocks and the composite over-holds a second runner — **(a) WITHDRAWN 2026-10-03 (D-667); (b) remains** | Minor | FIXED 2026-10-04 (rev 49): (a) remains withdrawn; (b) uses native serial sequences |
| RG-68 | `footprint` only counts PASS runs; a completed FAIL (for example surviving mutants) is a valid resource measurement, so first-run budget calibration stalls on a red first run | Minor | FIXED 2026-10-04 (rev 49): completed profiled FAIL is opt-in with `--include-failed` |
| RG-69 | `footprint --write` could not update one lane without regenerating the whole manifest | Minor | FIXED 2026-10-04 (rev 49): repeatable `--lane` merges selected entries |
| RG-70 | no canonical way to run a repository script inside a worktree's test-runner | Minor | ABSORBED into ciu CIU-118 `ciu exec` (implementation tracked by CIU-118; no separate run-gate v7 work) |
| RG-71 | schema lane could not target one file for fast iteration | Minor | FIXED 2026-10-04 (rev 49): `accepts_args = true` enables `--` command args |
| RG-72 | failed assay lanes left no durable failure evidence before the next run overwrote it | Minor | FIXED 2026-10-04 (rev 49): digest plus bounded failed-run archive |
| RG-73 | an `ephemeral` environment cannot stand in for a per-worktree runner: literal `image`, and the judged worktree is not mounted at the image's canonical root | Major | OPEN 2026-10-03 |
| RG-74 | post-merge trunk base (`HEAD^1`) and composite-member base propagation are consumer scripts (dstdns `gate-base.sh`), not run-gate derivations | Minor | FIXED 2026-10-04 (rev 49): `[project].trunk` and native sequence base propagation |
| RG-75 | no lane-scoped throwaway service (database): schema/mutation lanes hand-provision and tear down their own Postgres | Major | OPEN 2026-10-03 |
| RG-76 | external-assay consumers restate judge command, pin and one lane block per assay lane (dstdns: 118 identical pin blocks); import lanes from `assay lanes --json` | Minor | FIXED 2026-10-04 (rev 49): v8-shaped `{ environment, lanes }` import |
| RG-77 | the per-assay-lane `--state-dir` contract (RG-38) and its root-owned-parent repair (RG-49) are in no SPEC rule or skill, so consumers restate them in their own instruction files | Minor | FIXED 2026-10-04 (rev 49): shipped state contract documented; RG-49 implementation is tracked separately |
| RG-78 | adopt the ciu v8 closed exit table and explicit environment modes in run-gate now (backport, operator ruling D-654): lane exit passthrough overlaps the 2/3 refusal codes, and the built-in `host` environment is a container | Major | FIXED 2026-10-04 (rev 49): single finish path, AST guard, byte-status lane oracle |
| RG-79 | exec-mode resolution **silently falls back to main's runner** when the judged worktree has no rendered ciu config (a shadowing default, AGENTS §4.2a); the worktree's own test-runner is the design (D-647 #2, D-666), so run-gate must refuse and name "start this worktree's own test-runner" (reframed 2026-10-03; originally filed as a stray-render defect) | Major | FIXED 2026-10-04 (rev 47; same implementation as RG-47) |
| RG-80 | no daemon-wide cap on concurrent gates: the cross-worktree cap is a consumer flock wrapper (dstdns `gate-slot.sh`); build SPEC-V8 S21's count mode (Docker-name tickets, tombstones, deadlines, run marker, published `ciu-admission-<g>` object) behind an off-by-default switch, so the wrapper retires before v8 | Major | FIXED 2026-10-04 (rev 49; operability rev 51): ticket/publish and owner/reaping packages; read-only status view and enabled-policy doctor checks |
| RG-81 | internal source-backed Assay lanes fail because editable installs omit artifact `judge_provenance`; verify selected source, bind the verdict commit, and preserve source/artifact mode across re-attachment | Major | FIXED in run-gate 23.10.0 (2026-10-07; rev 54): `CHANGES.md` [23.10.0] "Source-backed Assay identity and recovery (RG-81, rev 54 ...)" and "RG-81 recovery and inventory follow-up (rev 53)" |
| RG-82 | Adopt cli-extended (unified adoption, order 7 of 8): full grammar re-registration of the 11k-line single-module launcher, real wheel dependency (CX-D1, CX-D12) | Enhancement | PARTIAL — run-gate 24.0.0/24.0.1 shipped the wheel-SemVer-only interface (`CHANGES.md` [24.0.0] "make wheel SemVer the only supported interface"); the cli-extended grammar re-registration and real `cli-extended` wheel dependency are NOT shipped (`pyproject.toml` `dependencies = []`, `RunGateArgumentParser` still in `run_gate.py`). Filed 2026-10-05 as RG-81, renumbered at the merge with main's RG-81; requires cli-extended 0.2.0 |
| RG-83 | `tests/test_run_gate.py`'s `install_fake_assay` writes its fake `assay`/`assay.real` into the FIRST ENTRY OF THE REAL `$PATH` (the operator's `~/.local/bin`) when a test has not already prepended a tmp shim dir | Major | FIXED by RG-87 (filed 2026-10-05 as RG-82, renumbered at merge; leaked files observed 2026-10-04 14:36; recurred 2026-10-06 22:51) |
| RG-84 | run-gate runs as an unreaping PID 1 (no init) and keeps reporting lane verdicts after the container hits `pids.max`; refuse PID 1, and treat `pids.events`/`memory.events` increments as infrastructure errors | Major | FIXED in run-gate 23.10.0 (2026-10-07; rev 55): `CHANGES.md` [23.10.0] "Init and cgroup resource-event guard (RG-84, filed as RG-83, rev 55)"; live PID 1 and low-pids acceptance PASS; contaminated R2 outcomes were discarded |
| RG-85 | assay lanes need `.run-gate/` to exist before launch (TMPDIR and ceiling point into it) | Minor | FIXED in RG-55 candidate: derive both pytest/Git paths from the verified state root, create the default root before fresh container or bare-host lanes |
| RG-86 | Every ephemeral gate container mounts the whole main checkout read-write, so every git-ignored file in it (secrets) and every other worktree are visible, and `.git/config` leaks the remote credential; mount only the judged worktree + git common dir and overlay a credential-free git config | Major | FIXED in run-gate 23.10.0 (2026-10-07): `CHANGES.md` [23.10.0] "Narrow container mounts and credential-free git config (RG-86)." (package RG-NARROW) |
| RG-87 | `shim_dir_of` returned the first WRITABLE `$PATH` entry, so a test run outside tester-unified replaced the operator's real `~/.local/bin/assay` with a PASS-fabricating fake (2026-10-06 22:51 recurrence of RG-83); shims now live only in private per-test dirs prepended to PATH, plus a session guard that fails on any write into a real PATH dir, `~/.local/bin` or `~/.venv/bin` | Major | FIXED (package `run-gate-shimleak`, same untagged 23.10.0 release; also closes RG-83) |
| RG-88 | footprint disclosure assumes `damon.hot_bytes` is an object; a valid unavailable-DAMON summary with `hot_bytes: null` raises during cleanup formatting, discards otherwise valid profile resources, and emits `profiling cleanup crashed` while leaving the lane verdict unchanged | Minor | FIXED in run-gate-v24.0.0 (reproduced by RG-55 cgroup-profiler r0-r1 on 2026-10-07; formatter guard and regression test shipped; status reconciled against the tag 2026-10-21) |
| RG-89 | native Assay R2 requires ancestor cgroup-v2 event counters, but Run-Gate's private-cgroup-namespace tester environment hides them and no trusted observer interface is provided; native R2 refuses before candidates | Major | IN PROGRESS (read-only observer socket shipped in source rev 58; rev 66 adds contract-2/path/listener preflight and arbitrary ephemeral-environment support; exact release gates pending) |
| RG-90 | Run-Gate reads append-only Assay progress across invocation boundaries: an old candidate can appear current, and resumed campaign indexes paired with a reset elapsed clock can produce a false rate/ETA | Minor | FIXED (rev 60: latest-run fencing, run-local rates, and no ETA without a trustworthy current-run `pending_total`; regression tests cover legacy and current-run shapes) |
| RG-91 | Run-Gate's cgprofile control and watch clients pretty-print JSON to a newline-delimited socket, so the daemon reads only `{` and refuses the request | Major | FIXED in candidate rev 65; byte-at-a-time newline-framing regressions cover control and watch requests; exact gate and release pending |
| RG-92 | cgroup observer unavailability maps Assay's pre-candidate `NO_MEASUREMENT` to a product FAIL; observer group validation reads the devcontainer's potentially unrelated `docker` name | Major | FIXED in the contract-2 candidate; reason-specific ERROR mapping and host numeric GID check are implemented, exact gate pending |
| RG-93 | the shared Git directory stays read-write for tester commits, letting a container plant a common hook that a later host commit executes and alter host `info/exclude` | Major | FIXED IN CANDIDATE rev 67; focused mount tests pass; registered real-container test pending |
| RG-94 | Run-Gate still presents its internal source revision as the consumer compatibility identity although supported consumers install the wheel | Major | FIXED in run-gate-v24.0.0 (wheel-only distribution): `run-gate --version` reads the installed distribution's SemVer, no script/symlink is supported, and persisted `revision` values are record provenance only (RG-119 item 1 reconciled the row against CHANGES.md) |
| RG-95 | Run-Gate can accept Assay PASS without checking the artifact exit code against the runner's raw status | Major | FIXED in run-gate-v24.0.0 (CHANGES 24.0.0: the Assay verdict `exit_code` must be a non-boolean integer equal to both the runner status and the closed outcome table's code) |
| RG-96 | selftest diff coverage treats a symlink-to-module migration as a full-file addition | Major | FIXED in run-gate-v24.0.0 (rename detection before the diff-coverage scope filter; CHANGES 24.0.0) |
| RG-97 | `--check-env` silently treats unreadable or undecodable Python sources as a complete scan | Minor | FIXED in run-gate-v24.0.0 (unreadable/undecodable sources are named and the scan is `INCOMPLETE`; CHANGES 24.0.0) |
| RG-98 | RG-85 regression: `TMPDIR=<state_root>` is exported to the Assay judge process itself, so with the default in-repo `.run-gate` root Assay's isolation scratch root lands inside `repo_top` and every snapshot-isolated Assay lane ERRORs (`scratch_root must be outside repo_top`) | Major | FIXED in run-gate-v24.0.1 (an in-worktree state root is exported only as `RUN_GATE_TMPDIR`, never as the judge's `TMPDIR`; the interim preflight refusal was removed) |
| RG-99 | concurrent lanes in one exec container race on the fixed `<run-gate-state>-gitconfig` (`git config --global --replace-all` lock), and the loser is reported as a product FAIL (exit 255) instead of a setup ERROR | Major | FIXED in run-gate-v24.0.1 (code); OPEN for live exec acceptance only: lock-free `GIT_CONFIG_COUNT` injection appends at the existing count, enforces a Git 2.38 floor, and is tested against Git's real ownership check (`GIT_TEST_ASSUME_DIFFERENT_OWNER=1`); two concurrent `docker exec` lanes in one live runner and the registered gate pending. The preferred consumer model is one lane per CIU `run --rm` container from the existing service declaration (CIU-141, v7); RG-102 tracks Run-Gate integration. Secrets stay with CIU; v8 can build its gate environment on the same lifecycle primitive |
| RG-100 | `[assay.import]` is resolved eagerly: with the runner down, `--list`, host-only lanes and docs lanes all ERROR (`import could not read the judge inventory`) | Minor | FIXED in run-gate-v24.0.1 (help, `--list` and an omitted lane never resolve the import; `doctor`, `--check-env`, `history` and `footprint` refuse with the runner remedy instead of reporting a clean result) |
| RG-101 | SPEC.md:126 still calls `bare-host` a built-in name while SPEC.md:263 and RG-78 make it an ordinary name needing `mode = "host"`; the load refusal does not name `run-gate migrate-modes` | Minor | FIXED in run-gate-v24.0.1 (SPEC's `bare-host` terms contradiction resolved; the undefined-environment refusal names the declaration and a `migrate-modes` command the loader accepts) |
| RG-102 | Run-Gate raw Docker ephemeral launch duplicates CIU service identity and cannot preserve CIU-rendered network/secrets/mounts/cgroup/user or hand the exact one-shot container identity to the RG-89 observer | Medium | OPEN — after the current release wave, integrate with CIU-141's v7 `ciu run`; structured container-ID and observer lifecycle handoff required |
| RG-103 | `run-gate doctor` crashes with `KeyError: 'environment'` when the config declares a `kind = "sequence"` lane: the per-lane environment pass calls `resolve_environment`, which reads `lane["environment"]`, a key R-07/RG-74 forbid on sequences | Major | FIXED in run-gate-v24.0.1 (filed 2026-10-15, dstdns P242): `doctor` walks sequence members and reports each member's environment facts, names malformed members, and `--check-env` skips the sequence; behavioral tests; shipped in the tagged release |
| RG-104 | The observer-unavailable rollup rejects Assay's own pre-R0 refusal: Assay (B148/A-484) refuses the whole lane before R0 and stamps `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` on every requested rigor, but `_observer_unavailable_rollup` accepts the reason only on an R2 claim, so a correct environment refusal surfaces as ERROR `invalid-assay-observer-refusal-claim` (a malformed-verdict reason) | Minor | SUPERSEDED by Assay A-494/A-496 (filed 2026-10-15, dstdns P242 under the 24.0.0 candidate). A-494 replaced the pre-R0 whole-lane refusal with an R2-only one: completed R0/R1 claims and the independent R3 claim are kept, and `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` is stamped on R2 alone, which `_observer_unavailable_rollup` already accepts; A-496 sets the verdict-v16 floor at Assay 10.0.0, which CONSUMERS requires. The all-rigors shape is no longer produced, so no production change; `test_observer_refusal_follows_assay_a494_r2_only_shape` pins R0/R1 PASS + R2 refusal + R3 PASS and refuses the old shape. |
| RG-105 | `DEFAULT_HOST_IMAGE` still names the 8 GB MDT cockpit image; move it onto `tester-base` | Major | OPEN (filed 2026-10-18 by mdt-cockpit MDTC-02) |
| RG-106 | environments have no `user` key; a root-run `host` environment (tester-base) can leave root-owned files in the bind-mounted worktree | Major | FIXED in run-gate-v24.1.0 with `user = "invoker"` or a numeric `uid[:gid]` (oracles 1-4); oracle 5 (a resolved uid with no passwd entry) shipped separately as RG-118 in 24.4.0 |
| RG-107 | `TestPointerLinkageEstate::test_cmru_release_body_uses_the_versioned_changelog` needs a local `run-gate-v*` tag, so the `assay-r1` lane fails in R0 | Minor | FIXED 2026-10-21 (commit `test(run-gate): RG-107 ...` on `rg55-fin-20261021`; found by the INT-01 `assay-r1` run, 2026-10-19; lane-only) |
| RG-108 | `stop-pending` / `finalization-failed` cgprofile sessions are treated as unavailable, dropping the session id and kill evidence | Medium | OPEN (renumbered 2026-10-21 from the duplicate RG-105 of park/stash@2; must release before a CP-24 daemon is installed) |
| RG-109 | A SIGTERM to `run-gate` while a detached lane container runs ends the wrapper but leaves the container running: an orphan that keeps load on a production-shared host (found 2026-10-21 on a `gate-provisional` run, 24.0.1) | Medium | released in run-gate-v24.1.0 (a second SIGTERM during cleanup is deferred; the pre-wait window is disclosed with the exact `docker rm -f`; an interrupted run prints one `interrupted` line); the remainder tracked as RG-114 was fixed in 24.4.0 |
| RG-110 | a tester-unified image built from the source tree carries a development Run-Gate wheel, which CMRU's release gate refuses | Medium | FIXED 2026-10-27 by the tester-image stream (`build-image.sh --run-gate-published`); the wave's duplicate was dropped at merge |
| RG-111 | the 24.1.0 release gate runs with the R2 mutation campaign waived (operator) | Medium | OPEN (the waiver is the item) |
| RG-112 | `git gc` inside a narrow lane container fails: reflog expiry locks sibling worktrees' read-only admin dirs | Low | BY DESIGN, DOCUMENTED 2026-10-27 |
| RG-113 | the B108 closeout cap was half of the remaining budget per call, and there are two calls | Medium | FIXED IN CANDIDATE 2026-10-27 (`81a7d3ee5`) |
| RG-114 | the exec-lane cleanup has no SIGTERM deferral | Low | FIXED 2026-11-04 (4568a5340) |
| RG-115 | a follower still collects the Assay closeout (duplicate evidence, spurious `unavailable` WARNING) | Low | FIXED 2026-11-04 (1b5ecf768) |
| RG-116 | diff-coverage gate candidates from the 2026-10-27 audit (no-newline marker, `--allow-first-release` in the lane, single `--source`, `+++` content line, git colour/ext-diff, continuation lines) | High | FIXED 2026-11-04 (3fea77a5b; items 1, 2 and 5 earlier, in 24.3.0) |
| RG-117 | admission / runtime candidates from the 2026-10-27 audit (inspect race, secret values on argv, `save_container_logs` symlink window, slice nesting, uncaught exceptions exit 1, ticket resume by name) | Medium | FIXED 2026-11-04 (4568a5340, bdc80a4d2); relative `RUN_GATE_EXTRA_MOUNTS` hypothesis closed as not reproducible |
| RG-118 | RG-106 oracle 5: refuse an image with no passwd entry for the resolved `user` uid | Low | FIXED 2026-11-04 (4568a5340) |
| RG-119 | docs-vs-code drift remainder from the 2026-10-28 audit (anchors, LANE-AUTHORING TODO table, history example, host paths, versions, `--lock-wait`, `exit_map`, `members`, `load_config`) | Low | CLOSED 2026-11-16 (pi-rg-wave2): items 1/2 reconciled and guarded by doc oracles, 4–8/10 documented, 9 refuses a written-null `schema_version`; item 3's GitHub em-dash slug form stays an UNVERIFIED open question (anchors agree with the repo's own slug oracle) |
| RG-120 | the a245908 R2 follow-up remains nonqualifying: one current-source candidate crashed during process-tree cleanup; two survivors have new oracles but no post-oracle mutation verdict | Medium | OPEN 2026-10-29; current-source pilot and candidate IDs in `docs/R2-MUTATION-TRIAGE-2026-10-29.md` |
| RG-121 | one a245908 R2 candidate exceeded the configured 900 s per-candidate budget without a final judgment | Medium | CLOSED 2026-10-29; current-source equivalent `377c0f5a5777` was killed with a clean process tree; see `docs/R2-MUTATION-TRIAGE-2026-10-29.md` |
| RG-122 | `pytest-cov --cov-fail-under` can exit successfully while printing a raw coverage result below the floor because its exit check rounds to configured precision; a `kind = "command"` Run-Gate lane trusts that exit status | Medium | FIXED 2026-11-04 (3fea77a5b; project config `precision = 2` plus a pytest-cov boundary test; other consumers follow CONSUMERS.md) |
| RG-123 | Assay's merged-baseline parallel-safety regression lane has a stale red-first premise after merge; consolidate the load-verdict docs and retire the lane | Low | OPEN; Assay B177 WP5 follow-up after WP2–WP4 |
| RG-124 | `RUN_GATE_EXTRA_MOUNTS` used `-v`, which can create a missing bind source as an empty host directory | Minor | FIXED IN THIS BRANCH (CW4); see `extra_mount_flags()` and `TestExtraMounts::test_extra_mount_flags_use_mount_form_for_missing_source_refusal` |
| RG-125 | host-mode resource resolution rejects mount delimiters in `MDT_COW_ROOT` although no bind is built | Minor | FIXED IN THIS BRANCH (RG-241); `test_host_cow_root_pass_through_does_not_apply_docker_delimiters` |
| RG-126 | the `MDT_COW_ROOT` refusal calls a host-mode value a Docker mount path | Minor | FIXED IN THIS BRANCH (RG-241); validation is limited to ephemeral bind sources and names that context |
| RG-127 | extra-mount validation runs before an attached-container return and is repeated then discarded in dispatch | Minor | FIXED IN THIS BRANCH (RG-241); `test_attached_ephemeral_lane_ignores_unused_extra_mounts` |
| RG-128 | `container_mount_flags()` can raise `TypeError` for a missing worktree instead of `GateError` | Minor | FIXED IN THIS BRANCH (RG-241); `test_container_mount_flags_missing_worktree_is_a_gate_error` |
| RG-129 | `dual_mount_flags()` validates the alias namespace path twice | Minor | FIXED IN THIS BRANCH (RG-241); `test_dual_mount_alias_namespace_is_validated_once` |
| RG-130 | users are not told that Run-Gate has no `--ram-target` option | Minor | FIXED IN THIS BRANCH (RG-241); consumer docs and `test_ram_target_docs_name_the_supported_toml_surface` |
| RG-131 | the planned R2 worker-count policy is not implemented | Enhancement | FIXED IN THIS BRANCH (PR3): native R2 `jobs` / `--jobs` selection, caps, cheap-clone gate, and Run-Gate RSS history |
| RG-132 | per-candidate resource metrics are not yet carried into Run-Gate history and footprint data | Enhancement | OPEN 2026-10-30; PR3 adds candidate RSS p95/sample count to history for worker selection; footprint and other metrics remain |
| RG-133 | the translated generated preload source path was not checked against Docker mount delimiters | Minor | FIXED IN THIS BRANCH (RG-241); `test_relaxed_preload_rejects_translated_source_delimiters` |
| RG-143 | native R2 worker selection does not derive a matching container CPU cap or report repeated RAM-target overshoot | Enhancement | OPEN; split from RG-131's deferred PR0 follow-up |
| RG-255 | `TestRg109InterruptedClient` couples client completion to stdout-pipe EOF and a fixed 60 s deadline; the immediate process-lifecycle neighbours repeat the pattern | Minor | FIXED 2026-11-10; file-backed capture, process-event waits, ready/release stdout-holder and controlled-clock regressions; next ID after main RG-254 |
| RG-261 | lanes cannot require a healthy ciu stack or receive instance-derived endpoints, so operators hand-source env and suites fail late | Medium | OPEN 2026-11-11 |
| RG-262 | no per-lane secret-file mounts; one lane's credentials are forwarded to its lane process through `docker exec` on a persistent runner | Medium | OPEN 2026-11-11 |
| RG-263 | delegated mutation lanes run an expensive baseline without first proving the requested comparison base changes the lane's declared source scope | Medium | OPEN 2026-11-11; addendum OPEN 2026-11-24 (docs-only diff reports FAIL exit 5 NO_MUTANTS; should be NOT_APPLICABLE) |
| RG-264 | native R2 worker/resource identity semantics vary by Assay generation and the user docs need an explicit version boundary | Major | RESOLVED 2026-11-11 (Assay B529; versioned docs) |
| RG-265 | native R2 cannot be sharded across containers, merged, carried over a judge change or restricted to a candidate list from Run-Gate | Enhancement | FIXED IN THIS BRANCH (run-gate-r2-flex-20261111) |
| RG-266 | `jobs = "auto"` places one R2 worker per CPU, so I/O phases leave CPUs idle | Enhancement | FIXED IN THIS BRANCH (run-gate-r2-flex-20261111) |
| RG-267 | `r2_oversubscribe = "1.5"` has no two-slot host measurement, so the default cannot be decided from evidence | Enhancement | OPEN 2026-11-12 |
| RG-268 | the save-container-logs foreign-owner test's fake `fstat` result lacks fields required by Python 3.14, so a rebuilt tester image makes selftest fail | Minor | FIXED 2026-11-16; delegates complete `stat_result` shape |
| RG-269 | tests replace shared `os.*` syscalls process-wide and depend on Pytest's private filesystem usage | Medium | FIXED 2026-11-16; scoped fakes plus unrelated-fd delegation oracle |
| RG-271 | Decide whether tester-base should pin or float pytest | Medium | OPEN 2026-11-12; estate-level runner-policy question from the pytest 9.2 audit |
| RG-272 | a valid request base on a merge-commit HEAD produces zero mutation candidates despite changed source | Should-fix | FIXED 2026-11-18 by assay B552 (`94809846b`, review round `5cfb6fbf6`, merged in `a429c0761`; unreleased); a lane that does not declare `base_source = "request"` keeps B008's first-parent rule |
| RG-273 | ephemeral Run-Gate lanes opt in to the image-advertised KSM shim by default | Enhancement | IMPLEMENTED and released in Run-Gate 25.6.0; tester images rebuilt/deployed 2026-11-12; host lane smoke open |
| RG-275 | lane campaigns cannot be placed across compute hosts: no lane demand model (expected charge vs cap, efficient upper bound), no central scheduler over host capabilities and RAM, supervision lives in a host-local netcup script | Enhancement | OPEN 2026-11-12 (design rev 5) |
| RG-276 | Run-Gate has no campaign-plan client to assemble candidate and host inputs for fleetd | Enhancement | OPEN 2026-11-13; fleetd MVP-A exposes a standalone fleet plan CLI |
| RG-277 | Run-Gate cannot forward fleetd's explicit candidate-owner manifest to Assay's strict store merge | Enhancement | OPEN 2026-11-13; fleetd MVP-B-lite collects candidate files only |
| RG-278 | Run-Gate 25.6.0 KSM R2 survivor test debt | Major | CLOSED 2026-11-14; behavioral tests kill all 17 non-equivalent survivors and document the six equivalents |
| RG-281 | the repo-level run-gate skill has no install or check path, so an installed copy silently rots | Enhancement | OPEN 2026-11-15 |
| RG-282 | A package that adds or edits a lane declaration in another project's `run-gate.toml` merges without the run-gate-project `selftest` lane (gate-coverage gap) | Major | OPEN 2026-11-15; the instance (assay `rust-r1-qualification`) is fixed, the coverage rule is not built |
| RG-283 | both host-blindness warnings prescribe a remedy the same message or the estate cannot satisfy (admission names an export that a private cgroup namespace makes useless; the Docker-GID warning asks for a value nothing publishes) | Minor | FIXED on branch run-gate-20261118_045223-rg-bugs-20261118 (2026-11-18, not yet merged or released); disclosure only, no verdict change |
| RG-284 | a remote run cannot keep or reuse its checkout, so a lane pair that must judge one tree (assay `tester-unified` then full `self-qualification`) cannot run through the supported runner | Major | OPEN 2026-11-16; assay B551 names the cheaper sequence-lane alternative |
| RG-285 | a language lane image carries no Assay and no pip, so every such lane had to spell out the judge's `PYTHONPATH` incantation itself — the LANE, not the gate, decided which judge judged it | Enhancement | FIXED 2026-11-16 — lane key `judge = "assay"` (SPEC `R-08f`/`R-57`): read-only dual-mounted judge trees, PREPENDED import roots + `RUN_GATE_JUDGE_PYTHON`, an in-lane `find_spec` identity guard, judge commit/version/dirty recorded in the run record, `external-missing` refusal instead of a silent skip |
| RG-286 | the `judge = "assay"` evidence never runs REAL Assay under a REAL image, and the fake docker executes the inner script on the host where `:ro` is an argv string, not a kernel mount | Major | OPEN 2026-11-16; required BEFORE the `hostobs` interim lane migrates — real-image smoke of `judge = "assay"` (real Assay source, real `tester-unified-rust`, Docker refusing writes into `assay/` and `libraries/cowtree`) |
| RG-287 | Run-Gate cannot provide the Assay judge to a checkout that has no `assay/` of its own (a standalone consumer such as `dstdns`), so such a project is refused `external-missing` | Enhancement | OPEN 2026-11-16; the external path today is `kind = "assay"` + `assay_command` + `pins`; a run-gate-owned judge source (pinned wheel or pinned checkout) is unbuilt |
| RG-288 | `git_hook_info_mount_flags` overlays only `<common>/hooks` and `<common>/info`; `<common>/modules/**/hooks` and `modules/**/info` stay writable by the runner, so a runner can plant a submodule hook; whether and when host git runs it is UNVERIFIED (run-gate's own host git readers disable hooks, so the exposure is other host git use on the checkout) | Medium (unverified exposure) | OPEN 2026-11-18 (filed, not fixed); ciu's CIU-215 branch overlays them in its rw mode only (branch `ciu-20261118_055457-ciu215-gitdir-mount-20261118`, not on `origin/main` at filing) |
| RG-289 | the host-side `git config --file` reads in `git_config_overlay_flags` follow symlinks at names a runner can plant in the writable common dir (`config.worktree`, `<admin>/config.worktree`, `modules/**/config`, the `modules` root, `worktrees/*` directory links), so a host file that parses as git config is copied sanitized into a runner-visible overlay | Medium | OPEN 2026-11-18 (filed, not fixed) |
| RG-290 | `TestExecMode::test_exec_mode_declared_name_refusal_prescribes_project_authority` asserted `"ciu" not in proc.stderr`, but the refusal quotes the lane-config path, so a checkout whose path contains `ciu` (for example a `ciu worktree` named `ciu-...`) failed the whole selftest | Minor | FIXED 2026-11-18 (test only) |
| RG-291 | the release gate ran only `selftest`, so it did not prove R3 canary rejection in the exact receipt-specific tester image before tagging | Major | FIXED 2026-11-18 (P10c-rg) |
| RG-292 | `tools/canary-run.sh` treats any non-zero pytest exit as the expected canary rejection, so a broken image or collection failure would be reported as a successful rejection | Minor | OPEN 2026-11-18 (P10c-rg review) |
| RG-293 | private scratch lane-caps work | Enhancement | WITHDRAWN 2026-11-24 |
| RG-294 | private scratch directories leak into the repository | Major | FIXED 2026-11-24 (P-core-01) |
| RG-295 | no owner-side scratch prune | Minor | FIXED 2026-11-24 (P-core-01) |
| RG-296 | projects restate lane rules instead of checking them | Minor | FIXED IN THIS BRANCH (P-core-08) |
| RG-297 | run-gate re-validates Assay flags it should forward opaquely | Minor | FIXED IN THIS BRANCH (RG-297) |
| RG-298 | durable R2 store transport is not shipped or re-seeded | Minor | OPEN 2026-11-24 (Opus design review; owner T3/T1, file only) |
| RG-299 | a signal during scratch cleanup re-raises after the verdict | Minor | OPEN 2026-11-24 (P-core-01 review round 1) |
| RG-300 | `doctor --prune` ignores `--worktree` and imported lane budgets | Minor | OPEN 2026-11-24 (P-core-01 review round 1) |
| RG-301 | `doctor --prune` from a linked worktree scans the wrong store | Minor | OPEN 2026-11-24 (P-core-01 review round 2) |
| RG-302 | prune never reclaims a root whose owner liveness is unknown | Minor | OPEN 2026-11-24 (P-core-01 review round 2) |
| RG-303 | `doctor --prune --older-than 0s` is accepted | Minor | OPEN 2026-11-24 (P-core-01 review round 2) |
| RG-304 | prune hygiene: doubled kept counts, flag check, fixture order, stale allowlist | Minor | OPEN 2026-11-24 (P-core-01 review round 2) |
| RG-305 | `.run-gate` producers that neither own their lifetime nor are known to prune | Major | OPEN 2026-11-24 (core, after the 2026-11-24 prune) |
| RG-306 | run-gate's own assay lanes leave `pytest-of-<user>` in the shared state root | Minor | OPEN 2026-11-24 (core, after the 2026-11-24 prune) |
| RG-307 | 16 assay wrappers had a zero outer-budget margin | Minor | FIXED IN THIS BRANCH (P-core-RG307); all raised to inner + 5m, `--strict` clean |
| RG-308 | runtime Assay-budget warning conflicts with R-59 (a), and argparse accepts ambiguous option prefixes (b) | Minor | (a) FIXED IN THIS BRANCH (P-core-RG307); (b) OPEN 2026-11-24 (P-core-08 review) |
| RG-309 | `lanes --check` treats an Assay-accepted canary budget spelling as a hard `canary` FAIL | Minor | OPEN 2026-11-24 (P-core-08 review round 2) |
| RG-310 | the new `lanes --check` options break more option abbreviations than CHANGES and RG-308(b) record | Minor | OPEN 2026-11-24 (P-core-08 review round 2) |
| RG-311 | `lanes --check` test and wording follow-ups: real-repository test pins every finding to `budget-margin`, plus five nits | Minor | OPEN 2026-11-24 (P-core-08 review round 2) |
| RG-312 | R-59 does not cover enclosing `kind = "command"` lanes or consumer timeouts; P-core-RG307 r1 follow-ups | Minor | OPEN 2026-11-24 (P-core-RG307 review r1; the two known enclosing budgets were fixed forward) |
| RG-313 | `TestRg109InterruptedClient::test_a_sigterm_during_the_wait_removes_the_container_and_clears_the_record` asserts "no direct child left" immediately after the client exits, racing the fake `docker logs -f` shell's 0.2 s `sleep` window | Minor | OPEN 2026-11-24 (rg307b gate-full on v1001, assay-r1 R0; passed in the selftest lane on the same sha) |
| RG-314 | `lanes --check` does not warn when a lane's env value contains `{worktree}` AND the same variable is in the Assay lane's `env_passthrough`: Assay folds passthrough values into `judge_sha256`, so every remote-gate throwaway checkout rejects a seeded resume | Minor | OPEN 2026-11-24 (rollback `rgw-r2-20261124T162538-r1002`, `rejected_total=14`, Assay B577) |
| RG-315 | a remote r2 lane does not collect `r2-progress.jsonl` into `artifacts.tgz` (the collector glob is `progress*.jsonl`) | Minor | OPEN 2026-11-25 (filed by RG-297; owner of `scripts/netcup/runner`) |
| RG-316 | `run-gate lanes --check` does not decide several lane-contract rules (lane pairing, canary policy, native r2 contract) | Minor | OPEN 2026-11-25 (filed by RG-297) |
| RG-317 | two tests judge other projects from run-gate's suite (`test_lanes_check.py` real-repository sweep, `test_tester_unified_base_variants.py`) | Minor | OPEN 2026-11-25 (filed by RG-297) |
| RG-318 | the assay version pin for forwarded store flags (`assay >= 12.3.0` floor, `capabilities` probe at run time) | Minor | CLOSED IN THIS DOCUMENTATION-AND-CODE CHANGE 2026-11-25 (`assay-v12.3.0` released) |
| RG-319 | no per-run `--env` in `remote-gate`: a job's only environment is the per-repo PROFILE `env` table | Minor | OPEN 2026-11-25 (filed by the RG-297 fix round) |
| RG-320 | no stall watch on exec/bare-host command lanes or on any lane that declares no `stall_timeout`; RG-58's WARN asserted the gap | Enhancement | FIXED IN THIS BRANCH (P1 of `docs/design/no-time-budgets/DESIGN.md`): auto bound on every watchable kind, NEW output-stream signal for exec/bare-host, disclosure + run record name the bound and its source (an assay lane publishes the RG-7 RULE it already had, `auto-derived`); sequence stays unwatched by decision (members carry the watches); command lanes without measured output declare a bound, as a rule equal to their budget, and every command lane without one needs progress evidence in `estate-lint/stall-progress-inventory.toml`, enforced by estate-lint (RG-326, finding RG-328); `budget = "unbounded"` remains P2 |
| RG-321 | ephemeral gate lane containers do not lose host OOM selection to the interactive controller | Enhancement | FIXED IN THIS BRANCH (rev 76) |
| RG-322 | RG-297 review L-a/L-b/L-c follow-ups: refusal text, remedy and precedence | Low | FIXED IN THIS BRANCH (rev 76) |
| RG-323 | gate containers lack Assay's benchmark record and host identity inputs for effective CPU-time bounds | Enhancement | OPEN 2026-11-26 |
| RG-324 | Run-Gate's non-judgement mapping of Assay's wall stop is not pinned to the final reason contract | Minor | OPEN 2026-11-26 |
| RG-325 | A future Assay lane inventory schema bump needs a Run-Gate release that accepts only the new version | Minor | OPEN 2026-11-26 |
| RG-329 | a host runner cannot trust the shared lane log for container identity or verdict | Enhancement | FIXED IN THIS BRANCH (rev 78) |
| RG-331 | the job event sink check and acceptance rule can be hardened (mount-source resolution, non-empty file, image id shape) | Low | OPEN 2026-11-27 |
| RG-332 | the retained-container slice in this branch (RG-s1): retained marker, reconcile, `--fresh` escape, and the docs that state them | Enhancement | DONE IN THIS BRANCH (RG-s1 run 5 docs); see body |
| RG-333 | a failed `docker run` removes a container-name conflict by `docker rm -f <name>`, which can destroy another client's container | Minor | OPEN 2026-11-29 |
| RG-334 | argparse accepts abbreviations of `--event-file`/`--job-id` that `strip_job_event_options` does not strip, so an internal worker dispatch inherits them | Minor | OPEN 2026-11-29 |
| RG-335 | `--retain-lane-container` is accepted with no effect and no message on exec, host and bare-host lanes, which the design lets it be passed to | Minor | OPEN 2026-11-29 (RG-s1 review) |
| RG-336 | `resolve_inflight`'s adopt/collect path does not hand its record to `run_record["_inflight"]`, so `recorded: true` would not be stamped if a marked record ever reached it | Minor | OPEN 2026-11-29 (RG-s1 review; unreachable today) |
| RG-337 | a retained container its consumer `docker rename`s is not found by the reconcile's name lookup, so a `recorded: true` record is cleared while the container survives under the recorded full id | Minor | OPEN 2026-11-29 (RG-s1 review r2) |
| RG-342 | a FAIL verdict names the failure COUNT but not the failing TESTS: the 65,536-B stdout TAIL is consumed by traceback bodies, so `FAILED <nodeid>` lines are cut while `===== N failed =====` survives; plus a host-side preflight is wanted (pytest is NOT assumed outside the test container) | Major | OPEN 2026-12-18 |
| RG-343 | an exec-mode lane in a checkout with NO rendered `ciu.global.toml` fails LATE as "infrastructure" instead of refusing early, naming the absent file, the command that produces it (`ciu render` / `ciu up`) and, where the endpoint is also missing, `DOCKER_HOST=unix://…` | Minor | OPEN 2026-12-18 |
| RG-344 | a `suite` lane's 90m budget is calibrated at concurrency 1 ("slowest measured x 1.6", run-gate.toml:12-13), yet admission has 8 interchangeable slots and no lane CLASS: 27 solo suite lanes on v1001 take 51-64m (median 57), while both long overlapping pairs ran 91m and ended BUDGET_EXCEEDED. `cpu_weight` makes sharing fair, not free, and nothing bounds the sum | Major | OPEN 2026-12-18 |
---

## RG-1 — conjunction lanes silently drop `--worktree` and `--allow-dirty`

**Found by:** adversarial correctness review of the adoption wave, 2026-08-22.

### Observed mechanism

`cmru/run-gate.toml` `[lanes.gate]` (the conjunction pattern introduced by the
adoption and endorsed by CONSUMERS.md "Gate-conjunction lanes") invokes
sub-lanes as bare sibling calls:

```
argv = ["bash", "-c", "./run-gate.py assay && ./run-gate.py coverage && …"]
```

The argv contains **no `{worktree}` token**, so `substitute_worktree`
(`run-gate.py::substitute_worktree`) is a no-op, and argparse flags given to
the parent invocation are not forwarded — each sub-process re-derives the
judged worktree from *its own* cwd/git toplevel (`resolve_repo_and_worktree`)
and receives none of the parent's `--worktree`/`--allow-dirty`.

### Reproduction

```bash
cd /repo/cmru                       # any checkout whose toplevel is NOT the attempt tree
./run-gate.py gate --worktree /attempts/w1 --allow-dirty
# parent lane: clean_tree=false → no check anywhere
# sub-lanes:   judge /repo (clean), print `lane 'gate' exit 0`
# /attempts/w1 was never tested — silent false PASS
```

Not reachable through today's shipped pointer shape (`cd {worktree}/cmru &&
exec ./run-gate.py --worktree {worktree} gate` makes cd-target ≡ override),
which is why the sweep was green — but SPEC R-02's daemon case ("daemon
substitutes its attempt path textually before invoking") is precisely the
invocation class that breaks, and every future conjunction copies this one.

### Why run-gate owns it

Flag semantics are run-gate's contract (R-02/R-03); the tool accepts an
override and then lets a config pattern discard it silently. That is the
estate's masked-default hazard class ("a default is legitimate only when…
if this default is wrong, does anything fail loudly?" — nothing does here).

### Proposed contract (either side suffices; both are compatible)

1. **Forward:** conjunction-conventional substitution token, e.g. sub-invocations
   written as `./run-gate.py --worktree {worktree} assay && …` (cmru-side,
   mechanical), and/or
2. **Reject:** if `<lane>`'s argv contains neither `{worktree}` nor any
   sub-invocation marker, error when `--worktree`/`--allow-dirty` are passed
   to a lane whose kind would ignore them — loud, naming the lane.

### Oracles

- Parent invoked with `--worktree W` ⇒ every sub-lane judges W (assert via a
  fake inner command recording its cwd/toplevel).
- Controlled wrong implementation: today's argv under `--worktree W` must
  fail oracle 1.
- `--allow-dirty` reaches sub-lanes (dirty sub-lane proceeds instead of
  refusing).

**FIXED 2026-08-24** (both halves, per interview; sequenced after RG-15 as
planned):
1. **Forward:** `cmru/run-gate.toml [lanes.gate]` now writes
   `./run-gate.py --worktree {worktree} <sub>` for EVERY sub-invocation —
   the reference shape, mirrored in CONSUMERS' conjunction recipe.
2. **Reject:** SPEC `R-25` — a CONTAINER command lane (ephemeral or exec)
   invoked with `--worktree` whose argv has no `{worktree}` token refuses
   (exit 2) before execution. Assay lanes relocate automatically (R-21) and
   host lanes relocate via cwd, so both are exempt.

Discovery worth recording: post-RG-15 the BARE host conjunction is safe BY
CONSTRUCTION (the host runner's cwd relocates into the override tree, so
bare sub-calls derive the same toplevel) — the residual hazard is exactly
the container class, which the guard covers. `--allow-dirty` is NOT
forwarded by any mechanism: conjunctions that want dirty-tolerance write it
per sub-call explicitly; anything else would silently weaken sub-lanes'
clean-tree checks (the loud-refusal direction is the safe one). Oracles:
forwarded shape judges W (nested fixture records the SUB-lane's docker run);
controlled wrong shape (token-less ephemeral lane under --worktree) refuses
with docker never invoked. Tests: TestConjunctionOverrideGuard x5.

**SPEC owner:** §2 (R-02/R-03) + §5 execution contract; CONSUMERS.md
conjunction recipe must change with it.

## RG-2 — pointer↔lane linkage untested: the dispatched artifact is certified by no test

**Found by:** adversarial correctness review, 2026-08-22 (second reviewer
independently flagged the weakened assertion form).

### Observed mechanism

Post-adoption, what nyxloomd actually executes is each project's *pointer*
in `nyxloom-trove/nyxloom.toml [gates.*].argv`
(`… cd {worktree}/<proj> && exec ./run-gate.py --worktree {worktree} <lane>`).
The meta-tests updated during adoption were repointed at `run-gate.toml`
(the SSOT) — correct for mechanics coverage, but **no test reads the
pointer**: renaming a lane in `run-gate.toml` while updating the tests in the
same commit leaves the suite green and every daemon dispatch dying on
`unknown lane '<name>'`. Additionally, `assay/tests/test_cgroup_parent.py::
test_nyxloom_gate_uses_verified_value_without_a_literal_slice` replaced exact
list equality with substring checks (`"run-gate.py" in pointer`), which a
broken pointer (`echo run-gate.py tester-unified`; `cd …/assayX`;
`tester-unified-typo`) satisfies trivially.

Affected today: ciu, assay, topos pointers (each `nyxloom.toml [gates.*]`),
and cmru's `[steps.run-tests]` pointer (same linkage, different consumer).

### Reproduction

```bash
# in any adopted project, e.g. topos:
sed -i 's/topos-suite/topos-suiteX/' topos/run-gate.toml   # rename lane, keep pointer
pytest topos/tests/test_gate_environment.py -q             # green
cd topos && ./run-gate.py topos-suite                      # unknown lane — loud, but only live
```

### Why run-gate owns it

The linkage contract (pointer names a real lane, with the canonical flag
shape) is run-gate's vocabulary. Per-project tests can enforce it, but only
if run-gate defines what a correct pointer IS.

### Proposed contract

A pointer-validation helper, exposed either as `run-gate.py validate-pointers
<path-to-trove-toml>` or as a documented assertion recipe, checking:
pointer parses → contains exactly one `cd <project-dir>` target matching this
project → invokes `./run-gate.py --worktree {worktree} <lane>` → `<lane> ∈
[lanes]`. Then one such test per adopted project. Substring assertions in
assay's meta-test restored to structural checks (parse the pointer string).

### Oracles

- Renamed-lane scenario above must go RED at test time, not dispatch time.
- Controlled wrong implementation: pointer with `assayX` dir or missing
  `--worktree` fails validation.

**SPEC owner:** §2 (CLI contract gains validate verb or documented recipe);
CONSUMERS.md adoption steps gain "add the linkage test".

**FIXED 2026-08-24** (SPEC `R-27`): new verb `run-gate.py validate-pointers
CONSUMER.toml [--root DIR]`. Schema-agnostic: it walks any parsed TOML and
certifies EVERY run-gate invocation it finds (an argv-style list whose first
element is run-gate.py is joined into one pointer — cmru's list-form release
step). Per invocation it enforces exactly one `{worktree}`-relative cd
target whose project has a run-gate.toml (no cd → the document's own
directory when that IS a project), `--worktree {worktree}` present whenever
the pointer substitutes `{worktree}` at all (the RG-1 false-PASS class,
caught at test time), and exactly one positional lane name that EXISTS in
the effective lane set — loaded with the REAL parser including central
inheritance, never a second parse. Exit 2 on any defect; documents that
never invoke run-gate (srdm's gate.sh pointers) are trivially clean. Estate
linkage now runs on every suite run: TestPointerLinkage ×9 construction pins
(renamed-lane oracle goes RED at test time) + TestPointerLinkageEstate —
all five trove nyxloom.toml files plus cmru.toml certified against their
SSOT lanes (6 real invocations, all green today). assay's meta-test
substring assertion restored to STRUCTURAL checks: exact cd target, exact
token list `--worktree {worktree} tester-unified`, lane-exists-in-SSOT.
CONSUMERS adoption gains step 3a ("Certify the linkage").

## RG-3 — dual-mount degenerates outside the cockpit namespace

**Found by:** adversarial correctness review, 2026-08-22.

`run_container_lane` mounts `-v <phys>:<phys> -v <phys>:<repo>`
(`physical_path` derived from `/proc/self/mountinfo`). Inside the devcontainer
phys=`<checkout>`, repo=`<checkout>` → two distinct
views, reproducing AGENTS trap #2. On a bare host `/.dockerenv` is absent and
`physical_path` returns the path unchanged (`phys == repo`) → both `-v` flags
collapse and containers see ONLY the host path, whereas every pre-adoption
consumer argv pinned `-v <checkout>:<checkout>`
unconditionally. Latent (all current triggers run inside the cockpit) but a
silent divergence from the documented four-traps recipe the tool embodies.

**Proposed contract:** derive the second namespace view from mountinfo when
present; when absent, either declare the constraint loudly at startup
("container lanes assume the devcontainer namespace alias; found none") or
accept an explicit env fact. Never collapse silently.

**FIXED 2026-08-24** (explicit env fact — the "5b" explicitness choice):
`dual_mount_flags(repo, phys)` emits the two `-v` views only when they are
DISTINCT. When `phys == repo` (bare host — mountinfo offers no alias) the
lane refuses (exit 2, message names "collapse") unless
`$RUN_GATE_MOUNT_ALIAS='<host>=<namespace>'` declares the second view;
malformed entries and a host side ≠ repo root are refused by name. The alias
only ever changes the container-side path of the SECOND view — both flags
always bind-mount the same physical tree. SPEC `R-23`; README path-
namespaces bullet and CONSUMERS resolution-order paragraph amended. Test
note: the end-to-end refusal is driven in-process (`run_gate.main`) because
subprocess runs derive REAL mountinfo views and this devcontainer's `/tmp`
bind mount hides the bare-host collapse from them.

**Oracle:** simulated mountinfo without an alias → loud refusal or explicit
single-mount notice naming both paths tried; controlled wrong implementation
(today's silent collapse) fails it.

## RG-4 — `pins.version` is validated but never checked (provenance theater)

**Found independently by BOTH reviewers**, 2026-08-22.

`_validate_lane` requires `pins.*.version` as a string (run-gate.py ~:136);
nothing ever reads it (`build_assay_inner` uses only `sha256`). Both shipped
configs declare `version = "2.1.0"` (ciu/run-gate.toml, cmru/run-gate.toml),
and CONSUMERS.md's example comment claims it is "verified against the judge
the image carries" — the message states a conclusion the code never performs.
This is the cmru KI-12 anti-pattern class ("a check's message states a
conclusion; the comparison is narrower").

**Reproduction:** set `version = "9.9.9"` in either config → lane runs
identically green; sha256 sidecar still guards bytes, but the declared
version is fiction.

**Proposed contract:** make it honest — either (a) mechanical: after pin
verify, run `<assay_command> --version` (or read the pyz's embedded version)
inside the container and fail on mismatch with the declared value; or (b)
rename the key to `note`/drop it from the schema and examples. (a) preferred:
cheap, stdlib, closes the gap.

**Oracles:** mismatched version → lane refuses naming both values; equal →
silent; controlled wrong implementation (today's no-check) fails oracle 1.

**FIXED 2026-08-24** (option a, mechanical): `build_assay_inner` gains an
in-lane probe per pin declaring `version` — `<assay_command> --version` must
succeed and its output match the declaration, else the lane exits 2 naming
both values. Empty declarations rejected at validation. Oracles include a
LIVE shell execution of the generated inner (fake artifact reporting the
wrong/right version). SPEC R-08 + CONSUMERS schema comment updated: declaring
`version` asserts the `--version` convention.

## RG-5 — `{worktree}` textual substitution: quoting/injection surface

**Found by:** adversarial correctness review, 2026-08-22.

Pointers embed `{worktree}` twice into a `bash -c` STRING
(`cd {worktree}/ciu && exec ./run-gate.py --worktree {worktree} ciu`); a path
containing spaces/shell metacharacters word-splits or executes. Old argvs had
one site and equally held `docker run`, so no privilege boundary changed —
but the surface doubled, and the daemon controls paths only by convention.
Hardening options: reject paths outside `^[A-Za-z0-9_./ -]+$` at the daemon
boundary; or move the worktree out of band entirely (env var consumed by
run-gate, e.g. `RUN_GATE_WORKTREE`, reducing pointers to
`cd "$PWD" && exec ./run-gate.py <lane>`). The latter also shrinks RG-2's
linkage surface.

**SPEC owner:** R-02 (substitution contract).

**FIXED 2026-08-24** (charset guard now; env-var migration deferred to the
CIU-V7 cutover, per interview): `check_worktree_charset(worktree)` enforces
`^[A-Za-z0-9_./][A-Za-z0-9_./-]*$` on the RESOLVED worktree before any lane
runs — every kind uniformly (the daemon pointer recipe embeds `{worktree}`
into bash strings regardless of what an individual lane does with it).
Refusal is exit 2 naming the offending characters and the reason; mid-path
leading-dash components are deliberately ALLOWED (absolute paths always
start with `/`, so the flag look-alike hazard never materializes — tighter
than the backlog's sketch, which wrongly admitted spaces). SPEC R-02
amended; README "Gate-safe paths" bullet; CONSUMERS adoption step 3.
Revisit at V7 cutover: out-of-band `RUN_GATE_WORKTREE` to shrink pointer
argvs (and RG-2's linkage surface) entirely.

## RG-6 — exec-mode refusal prescribes a ciu-specific remedy for every project

**Found by:** consumer-UX review, 2026-08-22.

`run_exec_lane`'s not-running refusal hardcodes `start it via 'ciu up --dir
tools/test-runner' or the project's runner lifecycle command` (run-gate.py
~:462-467) for ANY exec-mode project. dstdns — the stated exec-mode adopter —
gets told to run a ciu directory that does not exist there. Violates the
estate rule that a remedy message must prescribe a CORRECT fix.

**Fix:** derive the suggestion from `name_src` (already in hand): declared
`container_name` → "declare/start it in your deployment authority";
ciu.global.toml-derived → name that file and `ciu render`/`ciu up` as
applicable. **Oracle:** exec lane with stopped container → message names the
source actually used; dstdns-shaped project never sees ciu's command.

**FIXED 2026-08-24** (remedy derived from resolution source, per the entry):
`resolve_container_name` now returns `(name, source, start_remedy)` — a
declared `container_name` yields "start it via YOUR project's deployment
authority", ciu-derived names yield `ciu render`/`ciu up` naming the config
file used. The not-running refusal interpolates the remedy verbatim; the
hardcoded `ciu up --dir tools/test-runner` is gone. SPEC R-14a amended;
CONSUMERS dstdns recipe notes the rule. Oracle covered both ways: declared-
name refusal asserts `"ciu"` appears NOWHERE in stderr; ciu-derived refusal
asserts the lifecycle AND `ciu.global.toml` are named.

## RG-7 — usage()/`--list` hide the environment contract and lane metadata

**Found by:** consumer-UX review + CLI audit, 2026-08-22.

`usage()` prints rev, two usage lines, and a lanes table of
`name/kind/environment` only; the flags section documents neither semantics
nor caveats; the environment contract is invisible until first failure:

- `$CGROUP_PARENT_DEV_GATES` required for container lanes (absent = hard
  error at runtime);
- `RUN_GATE_EXTRA_MOUNTS` colon-separated `host=container` pairs (ephemeral
  lanes only) — documented only in SPEC R-14b;
- `--allow-dirty` says nothing about assay lanes enforcing their OWN
  clean-tree rule regardless (two-layer refusal confuses: user passes the
  flag they were told about, assay refuses mid-streamed-logs);
- budgets/clean_tree/memory exist per lane but appear nowhere;
- exec-mode passthrough allowlist (`MOCK_MODE`, `RUN_LIVE_TESTS`) lives only
  in a code comment; ephemeral lanes have no arbitrary-env mechanism at all.

**Proposed:** ENVIRONMENT section in usage(); table gains budget +
clean_tree columns; optional `description` lane key (validated, shown);
document the gitignore obligation for command-kind artifacts (see RG-13).
Schema change additive; one parser owns it.

**FIXED 2026-08-24:** `usage()` gains FLAGS (`--worktree`; `--allow-dirty`
with the explicit two-layer caveat that assay still enforces its own
clean-tree rule) and ENVIRONMENT CONTRACT sections naming all three
variables the tool reads — `CGROUP_PARENT_DEV_GATES`,
`RUN_GATE_EXTRA_MOUNTS`, `RUN_GATE_MOUNT_ALIAS` — with failure semantics.
The human lane table now shows `clean_tree`, advisory `budget`, `memory`,
and a new validated optional `description` key (one line, `--help` only).
`--list` stays THREE columns by design: it is the machine-readable contract
(CONSUMERS anti-goal) and never grows columns. SPEC R-01/R-08 amended;
CONSUMERS schema comment updated. Gitignore obligation for command-kind
artifacts lands with RG-10/RG-13. Tests: TestUsageEnvironmentContract x5.

**Current contract (rev 49, 2026-10-04):** the lane table still displays
`budget`; it is a hard run-gate wall-clock limit that starts after admission
and runner-lock waits (RG-63/RG-78), not an advisory value.

## RG-8 — no `--dry-run`

**Enhancement, 2026-08-22 (CLI audit; wanted repeatedly during the adoption
sweep).** The docker argv/mounts/slice/env are fully assembled before
execution (`run_container_lane` prints them, then runs). Add `--dry-run`:
print the plan (image, slice+source, mounts incl. extra mounts, memory, inner
command) and exit 0 without `docker run`. Invaluable for debugging adoption
(mount/slice mistakes) cheaply; zero new machinery.

**Oracle:** `--dry-run <container lane>` performs no `docker run` (fake
docker records argv), prints the identical argv the live run would use.

**FIXED 2026-08-24** (SPEC `R-28`): `--dry-run` on every lane kind. The
flag is a REHEARSAL, not a bypass: all preflights run exactly as live
(config, required-env, worktree resolution + charset guard,
override-reachability, clean-tree — `--allow-dirty` composes), then the
runners return the fully assembled plan and exit 0 instead of executing.
Container lanes print the identical docker argv (same assembly code path;
only `--name` differs by pid/epoch — the oracle normalizes it in tests);
exec lanes rehearse name resolution AND the runner-running check (a stopped
runner gives its real exit-2 refusal); host lanes print argv + cwd. No
evidence-path disclosure on dry runs — nothing ran, nothing landed. Tests:
TestDryRun ×6 including the oracle (live vs dry argv equality with name
normalized) and both preflight rehearsals.

## RG-9 — no `doctor` preflight subcommand

**Enhancement, 2026-08-22 (consumer-UX review).** Recompose existing checks
into `./run-gate.py doctor`: docker present; slice resolvable (var or
declared) + LoadState where systemd reachable; physical-path derivability
from mountinfo; git identity/worktree resolution; referenced images exist
locally. One command turns four first-contact failure classes into a
preflight a newcomer runs once. All inputs already implemented — pure
recomposition, stdlib only.

**FIXED 2026-08-24** (SPEC `R-30`): `./run-gate.py doctor`. One
`[OK]/[WARN]/[FAIL]` line per check + summary; exit 2 iff any FAIL. Checks:
docker present; per-environment slice resolution + LoadState where systemd
reachable (distinct envs deduplicated); git worktree resolution; mountinfo
derivability (bare-host view = WARN naming `$RUN_GATE_MOUNT_ALIAS`, per
RG-3); referenced images present
locally (advisory WARN — a missing image may legitimately pull). Doctor
runs nothing and must itself survive a broken host: a preflight that
tracebacks on exactly the machine that needs it defeats its purpose, so an
unrunnable git is a `[FAIL] git` line, not a traceback. Tests: TestDoctor
×6 (healthy all-OK, unresolvable-slice refusal, missing-image advisory,
docker-absent failure, host-only skip, mountinfo always reported).

## RG-10 — verdict/evidence path printed only for ephemeral-container assay lanes

**Found by:** consumer-UX review, 2026-08-22 (R-18 intent: "print WHERE the
verdict artifact lives").

`run_container_lane` prints `.assay/verdict-<lane>.json` post-run;
`run_exec_lane` prints nothing equivalent; command-kind lanes' evidence paths
(`.assay/mutation-cmru.json`, `.assay/coverage-canary-cmru.json`) exist only
inside opaque argv strings. After a green run a consumer is often not told
where evidence landed.

**Proposed:** optional `artifacts = ["path", …]` lane key (validated, printed
on every lane exit, `{worktree}`-substituted), defaulting to the assay-verdict
convention for assay-kind lanes in both runner modes. Backfill cmru's three
evidence paths.

**FIXED 2026-08-24** (SPEC `R-08` + `R-18` amendment): `artifacts` is a
validated lane key (non-empty list of non-empty strings); new
`print_lane_artifacts` runs after EVERY lane exit in ALL THREE runners —
ephemeral, exec, host — any kind, success or failure. Assay lanes always
disclose `.assay/verdict-<assay_lane>.json` resolved against the EFFECTIVE
project dir (the ephemeral runner's inline print was replaced by the helper,
so the path is now worktree-correct under `--worktree` too, not just
present); declared entries are `{worktree}`-substituted,
absolute-or-project-relative, and deduplicated against the verdict
convention. A failed lane still names its evidence — that is exactly when
the reader needs the paths. cmru's three evidence paths backfilled as
declared `artifacts`. Tests: TestArtifactsDisclosure ×8 (ephemeral command
lane disclosure, verdict dedup, `{worktree}` substitution, exec assay
verdict, host lane, failed-lane disclosure, invalid-key rejection ×2).

## RG-11 — uniform exit code 1 for every refusal

**Found by:** consumer-UX review, 2026-08-22.

All `GateError`s exit 1 (`main()`'s except handler): config errors, dirty-tree
refusals, docker failures, unknown lanes are indistinguishable to scripts.
Messages carry the information; machines don't. With CI fan-out consuming
`--list` (CONSUMERS.md) this becomes load-bearing.

**Proposed reserved codes:** 2 = configuration/refusal (incl. dirty tree,
unknown lane), 3 = execution-infrastructure failure; document in usage().
Cheap now, breaking later.

**FIXED 2026-08-24** (SPEC R-04 amended): `GateError.exit_code` = 2
(configuration/refusal), `GateInfraError` = 3 (docker absent/failing, git
failures, mountinfo underivation, unreadable wait status). Documented in
usage() with a red-guard test; all ten exit-code pins reclassified.

## RG-12 — failing-container evidence destroyed

**Found by:** consumer-UX review, 2026-08-22.

On failed `docker run` only the LAST stderr line is kept
(`detail[0]`); image-pull/network failures are multi-line and the interesting
line is rarely last. On lane failure the container is `rm -f`'d in `finally`
— post-mortem diagnosis = rerun and stare.

**Proposed:** before removal, copy logs to `<run-gate-state>/<container>.log`,
print the path on failure; keep ≥ last N stderr lines in the immediate
message. **Oracle:** forced-fail lane leaves a readable log at the printed
path after the container is gone.

**FIXED 2026-08-24** (SPEC `R-26`): `save_container_logs` copies the full
logs to `$RUN_GATE_EVIDENCE_DIR/<container>.log` (default `<run-gate-state>`)
BEFORE every `rm -f`; a failed lane prints the preserved path, and the
oracle holds — the file exists and reads back after removal. A failed
`docker run` also preserves partial logs and its refusal now shows up to
the last 10 stderr lines (indented block) instead of only the last one.
Capture is best-effort: failure to capture never changes the lane's exit
status, it only downgrades the message to "could NOT be captured".
Exec-mode containers are externally owned — never removed, never captured.
Tests: forced-fail lane (wait 7 → passthrough 7 + readable log),
run-failure with TWO stderr lines both present in the refusal, and the
evidence-dir override honored.

## RG-13 — docs gaps (CONSUMERS.md + adoption hygiene)

**Found by:** consumer-UX review, 2026-08-22. Five items, one entry because
they share the same fix surface:

1. **No end-to-end worked example** stitching run-gate × assay: obtaining the
   pyz + sidecar, minimal R0 `assay.toml`, `kind="assay"` lane with pins,
   consumer pointer, first run, reading `.assay/verdict-*.json`. Both halves
   exist separately (CONSUMERS orchestration layer defers to assay's docs;
   assay/docs/CONSUMERS.md covers judgment) — nobody stitches them. Half a
   page of glue.
2. **Gitignore obligation unstated:** command-kind lanes writing artifacts
   into the tree (`.assay/`, `coverage.json`) depend on those being ignored
   or the NEXT lane's clean-tree check refuses mysteriously. The monorepo
   root ignores both for internal projects; copied-script repos must
   replicate — say so.
3. **Adoption step 4 executed by zero projects:** CONSUMERS.md requires one
   AGENTS.md/README line naming `./run-gate.py` as canonical entrypoint; no
   adopted project has any (verified by ls). Retro-execute during the next
   touch of each project.
4. **No root-level discovery affordance:** repo-root has central
   `run-gate.root.toml` but no pointer down to "cd <project> && ./run-gate.py
   --list"; add one line to the root README.
5. **Budget↔timeout drift unguarded:** every project pairs run-gate `budget`
   with a consumer `timeout_seconds` by manual sync; assay pioneered the
   assert-it test pattern (`test_self_lane.py`). Replicate per project or
   provide an estate sweep.

Related but separate: assay's own CONSUMERS.md teaches the superseded
pre-adoption cmru wiring — filed as assay B011, not here.

**FIXED 2026-08-24 (rev 21) — all five items, closed LAST as the estate
retro:**

1. **Worked example added** to CONSUMERS.md ("Worked example — run-gate ×
   assay, end to end"): pyz + sidecar acquisition → minimal R0 `assay.toml`
   (template keys verbatim) → `kind="assay"` lane with pins → canonical
   consumer pointer → first run → reading/verifying
   `.assay/verdict-<lane>.json`. R1+ adoption noted as an assay.toml-only
   edit.
2. **Gitignore obligation stated** as adoption step 5: copied-script repos
   must replicate the monorepo root's ignores for every path their lanes
   write (union of declared `artifacts` lists = checklist), else the NEXT
   lane's clean-tree check refuses on yesterday's evidence.
3. **Step 4 retro-executed ×9 adopters** (assay, ciu, cmru, nyxloom, topos,
   pwmcp, shared-ramdisk-depot-manager, modern-debian-tools-python-debug,
   plesk-mailbox-create). Deviation with reason: no project carries an
   AGENTS.md, so the canonical-entrypoint line landed in each project's own
   README under "## Testing" (srdm's existing Testing section amended to
   lead with it).
4. **Root-level discovery added**: vbpub root README gained the
   `cd <project> && ./run-gate.py --list` line pointing at CONSUMERS.md.
5. **Budget↔timeout drift guarded by test**, estate-wide:
   `TestEstateBudgetTimeoutPairing` loads each nyxloom-trove project's lanes
   with the REAL parser and asserts consumer `timeout_seconds >= lane
   budget` wherever a gate argv names the lane as a whole token (8 live
   pairings across assay/ciu/nyxloom/topos/srdm; cmru.toml steps carry no
   timeout field — nothing to pair; srdm canary-run.sh names no lane —
   skipped by construction). The sweep caught ONE real drift on its first
   run and it was reconciled: srdm `[gates.privileged-e2e]` timeout 2400s
   truncated the `e2e` lane whose budget is 60m → widened to 3600s with a
   comment naming this rule. Rule documented in CONSUMERS.md ("Consumer
   timeouts must not cut lanes short") + SPEC `R-32`.

With this entry the RG sweep (RG-1…RG-20) is complete.

## RG-14 — release model: wheel as second artifact beside the canonical script

**Enhancement, 2026-08-22 (operator question, answered in review session).**

Keep symlink-in-monorepo (internal) + copy-external as PRIMARY —
zero-install-on-fresh-clone is the design win and must not regress. Add a
wheel as a SECOND artifact: pyproject wrapping the single stdlib module with
a console-script entry point, tags `run-gate-vX.Y.Z`, published through
cmru's wheel-publish like assay/ciu. Serves pip-managed external repos and
CI images wanting it baked. Discipline: a test asserting wheel version ≡
in-file `__revision__` so copies' drift marker stays truthful; CONSUMERS.md
must state the script remains canonical and the wheel never becomes required.
A pyz zipapp was considered and rejected: adds packaging without covering
anything the wheel doesn't.

**Oracles:** fresh clone with zero installs runs `./run-gate.py --list`
(script path, unchanged); `pip install`ed wheel exposes `run-gate` console
script with identical behavior; version-mismatch between wheel and script
fails the discipline test.

**FIXED 2026-08-24 (rev 20).** `pyproject.toml` wraps the module for
setuptools (toolchain pinned exactly, assay/ciu precedent). The hyphenated
filename cannot be a py_module, so a committed symlink
`run_gate.py -> run-gate.py` gives the build an importable name for the SAME
bytes (dereferenced at copy time); the wheel ships only that module plus
dist-info, byte-identical to the canonical script. Console script
`run-gate = run_gate:main`. Version discipline made structural rather than
test-compared: `[tool.setuptools.dynamic] version = {attr =
"run_gate.__revision__"}` DERIVES the wheel version from the script at build
time — dual bookkeeping (and therefore drift) is impossible by construction,
and tests/test_run_gate.py::TestWheelPackaging pins the derivation plus
builds/installs the wheel in-suite asserting identical `--list` output
between copied script and installed console script. Deliberate deviation:
the entry's `run-gate-vX.Y.Z` tag shape becomes `run-gate-v<derived>` (e.g.
`run-gate-v20`) because the script's whole version story is the bare
revision integer until semver meaning exists; the enforced invariant is
tag-body == wheel version. CONSUMERS.md gained "Distribution — script first,
wheel second"; SPEC §7 rewritten + `R-31`. First release: tag
`run-gate-v21` after merge (the RG-13 rev bump rides along), publish via
cmru's wheel-publish.

**AMENDED 2026-08-24 (release-adoption program).** The `__revision__`-attr
version coupling above is SUPERSEDED, not the wheel-as-second-artifact
design: `bump_version("22")` is unparseable by cmru's conventional-commit
version automation, and an integer counter cannot drive semver. The wheel's
version is now DERIVED from the git tag by setuptools-scm
(`[tool.setuptools_scm]`, matching ciu/cmru/assay/topos/nyxloom exactly);
`__revision__` stays the copy-drift marker but is no longer the version
SOURCE. Two tiers, two jobs — see CONSUMERS.md's "Distribution" section.
SPEC `R-31` rewritten; new `R-33` covers the estate release-orchestration
registration this necessitated. Load-bearing consequence: because the
pre-existing tag `run-gate-v22` itself parses as version `22` under the new
tag pattern, the first real semver release must be numbered `>= v23` or
version ordering inverts.

## RG-15 — assay lanes must execute in the selected worktree, not the invoking checkout

**Filed 2026-08-23 (dstdns repair program; reproduced with linked worktrees).**

### The observation

`run_container_lane` and `run_exec_lane` build assay lanes with the project/config
checkout (`project_dir`) instead of the selected `--worktree`. Invoking
`./run-gate.py <assay-lane> --worktree <linked-worktree>` therefore judged the wrong
tree: dstdns saw `verdict`/`commit` from main while intending to test a feature branch,
and locally committed wrapper fixes were silently not exercised.

### Required behavior

For both command and assay lanes, all user-declared execution paths resolve against the
effective judged tree:

```text
effective_tree = --worktree if provided else invocation toplevel
```

Assay lanes must:
- `cd` into `<effective_tree>`;
- verify pinned artifacts relative to it;
- run assay with its `<effective_tree>`-relative config;
- write verdict/coverage artifacts under `<effective_tree>/.assay/`.

### Oracle

Linked worktree A at commit A plus checkout B at commit B:
`./run-gate.py <assay-lane> --worktree A` must record A's HEAD and write artifacts under
A. Exit-status-only tests are insufficient; assert verdict commit + artifact location.

**FIXED 2026-08-24** (`R-21` in SPEC Rev 3): `effective_project_dir` relocates the
project into the judged tree for both runner modes AND host-lane cwd; pin
verification and verdict paths follow. Oracle landed as `TestEffectiveTreeExecution`
(container assay, exec assay, host cwd, identity-without-override,
outside-toplevel refusal).

## RG-16 — central configs should be allowed to define shared lanes

**Filed 2026-08-23 (same session).**

Current validation rejects any lanes table in a central repo-root config (“central defines
environment facts only”). That blocks the intended estate pattern where every package uses
the identical lane pointer without copying definitions.

### Required policy

Allow central configs to define shared environments AND shared lanes, keeping:

- project entries shadow central entries by name deterministically;
- central lane paths must exist in every consumer project or validation fails;
- malformed central/project tables still fail loudly.

If compatibility is desired, gate via explicit config (e.g. schema_version bump or
`[options] allow_central_lanes = true`) rather than guessing intent from shape.

Local fix reference: dstdns controller branch commit `7b17d331`
(`central and lanes and not envs` interim guard), superseded by this requirement.

**FIXED 2026-08-24** (unconditional admission, per interview): central
`[lanes.*]` schema-validated and inherited; `merge_lanes` shadows by name
wholesale; per-consumer pin-sidecar existence enforced at load naming both
files; argv strings deliberately never stat'd (they are shell text — a check
narrower than its message is the KI-12 class). usage()/`--list` show the
effective set with `*` marking inherited entries; SPEC R-22 + §1 amended,
CONSUMERS central-defaults section rewritten with a real shared-lane recipe.

## RG-17 — env forwarding allowlists silently drop schema-oracle credentials (SCHEMA_GATE_PW)

**Filed 2026-08-23 (dstdns repair program; consumer evidence from P121/P126 sessions).**

### The observation

dstdns' central `run-gate.root.toml` declared
`forward_env = ["SCHEMA_GATE_DSN", "SCHEMA_GATE_PG_DUMP"]` but omitted `SCHEMA_GATE_PW`.
The schema lane's `as_role` fixture reads `os.environ["SCHEMA_GATE_PW"]`; when absent, the
privilege oracles could not connect as service roles. The mutation helper's equivalence run
reported green while privilege assertions never executed — the exact hollow-green failure
mode the schema lane exists to prevent. Fix required adding `SCHEMA_GATE_PW` (and later
`SCHEMA_GATE_PG_IMAGE`) to the allowlist; each omission was discovered only by manual diff.

### Why this is a run-gate defect class, not a one-off typo

Allowlist-based forwarding is the right security model, but it has no completeness check:
a credential consumed by tests but forgotten in `forward_env` fails silently or, worse,
fails only some assertions. The tool accepts the config without verifying that declared
lane targets consume what they need.

### Proposed contract (either suffices; both compatible)

1. **Declared-consumption check:** lanes may declare
   `required_env = ["NAME", ...]`. Validation refuses to start if any name is missing from
   the resolved environment after forwarding, with an error naming the lane and variable.
2. **Drift sweep:** a lint mode that scans test source for `os.environ[...]` /
   `getenv` literals and warns when such names are neither forwarded nor declared as not
   required.

### Oracles

- Lane declares `required_env = ["X"]`; invoke with X unset ⇒ refuse before execution.
- Controlled wrong implementation: remove `forward_env` entry for a required var ⇒ oracle 1 fires.

**FIXED 2026-08-24** (both proposals, compatible, per the "5b explicitness"
interview choice): lanes gained a validated `required_env` key; the gate
refuses (exit 2) before ANY execution when a declared name is absent or
empty in the invoking environment (RG-19 preflight), and — container lanes
only — when a required name is NOT on the environment's forward_env
allowlist at all (the completeness check this entry demanded: such a
requirement could never reach the lane). The advisory drift sweep is
`--check-env`: scans the project's Python sources for `os.environ[...]` /
`os.environ.get(...)` / `getenv(...)` literals and flags names covered by
neither allowlist nor required_env; heuristic by nature, so it WARNS and
exits 0 — enforcement lives in required_env + preflight. SPEC R-24;
CONSUMERS env-facts paragraph + schema comment. Oracle covered: unset ⇒
refusal with docker never invoked; empty string counts as absent.

## RG-18 — no pg_dump/PostgreSQL version-mismatch guard for schema lanes

**Filed 2026-08-23 (dstdns repair program; consumer evidence: pg_dump 17.11 client vs TimescaleDB PG18 server produced equivalence artifacts that failed silently inside assay snapshots).**

### The observation

dstdns' SQL mutation lane runs `pg_dump` *inside* the server container to guarantee
client/server version match, but the general schema-gate path allowed a runner-baked
pg_dump of a different major version. Mismatches surfaced only as unexplained equivalence
failures during archive inspection — the tooling never named the version pair.

### Proposed contract

`schema-gate.sh` (and any lane that pairs dump client with server) must:

1. read `SHOW server_version_num` from the target server;
2. resolve the matching `pg_dump` binary path (container-internal preferred);
3. refuse loudly with both versions in the error when majors differ;
4. record the resolved versions in any emitted artifact/log line.

### Oracles

- Server PG18 + client PG17 ⇒ refusal naming both versions.
- Matching pair proceeds and records versions in output.

**Sweep-audit note (2026-08-24):** stays OPEN by scope, not neglect — the
guard belongs in `schema-gate.sh` / the dstdns schema lane, not in
run-gate.py; run-gate has no dump/server pairing to guard. Tracked for the
dstdns adoption of these gates.

## RG-19 — schema-lane credential propagation must be verified by the gate, not by test failure

**Filed 2026-08-23 (same evidence as RG-17).**

Schema lanes that provision roles need role passwords (`SCHEMA_GATE_PW`) forwarded into
the runner. When omitted, privilege assertions cannot connect; depending on assertion
shape this is either a loud fixture error or — worse — silently skipped coverage inside an
otherwise green run.

### Required behavior

1. Gate config validation: any lane whose argv/tests reference provisioning credentials
   must declare them in `forward_env`; a static sweep/lint flags undeclared references
   (see RG-17).
2. Runtime preflight: before executing schema tests, verify required credential env vars
   are non-empty; otherwise fail fast naming the missing variable and its consumer.
3. Verdict/log lines record which forwarding keys were present at start (names only,
   never values).

### Oracle

Controlled wrong implementation: remove `SCHEMA_GATE_PW` from forwarding ⇒ gate refuses
pre-execution naming it, instead of tests failing mid-run or skipping.

**FIXED 2026-08-24** (jointly with RG-17, see there): the runtime preflight
is `preflight_required_env` — presence + non-emptiness verified before any
execution, refusal naming lane and variable. The forwarding record is
`log_forwarded_env`, printed at every container-lane start: which
forward_env keys were present and which declared-but-absent — NAMES ONLY,
never values. Discovered during implementation and fixed in the same
entry: the R-05 docker-argv print would have echoed credential VALUES via
`-e KEY=value`; it now masks forwarded payloads (`KEY=<redacted>`) so the
mechanics stay visible without leaking secrets into logs. Test asserts the
sentinel value appears nowhere in the run output.

## RG-20 — replace global gate flock with resource-aware admission

**Filed 2026-08-23 (dstdns repair program; motivated by multi-stack CIU v6+ and cmru's memory-governance pattern).**

### The observation

The current single-gate-at-a-time flock (`/tmp/<project>-testrunner.lock`) serialises all
gates globally, even when they target fully isolated CIU instances with separate networks
and volumes. With multi-stack, this is unnecessarily restrictive: two worktree instances
with independent PG/Redis can run their suites concurrently without contention.

Conversely, the flock does NOT protect against the real hazard — memory pressure. Two
concurrent gates each consuming 2 GB on a host running live services WILL degrade prod,
regardless of whether they share a database.

### The real constraint hierarchy

| Resource | Contention risk | Correct control |
|----------|----------------|----------------|
| CPU | Low (cgroup weights handle fair sharing) | cpu.weight per lane |
| RAM | HIGH (memory bursts cascade into live services) | mem_limit + memswap_limit per lane; sum concurrent lanes against host budget |
| I/O | Medium (heavy DDL/test IO starves other workloads) | io.weight per lane |
| Shared state (same DB volume, same Redis) | HIGH (data corruption / flaky results) | serialize via instance/service-name lock |

CPU weights are sufficient because Linux cgroup CPU scheduling provides proportional
fair-sharing under contention without throttling when idle. RAM is the actual bottleneck
because swap absorbs bursts but cannot prevent OOM cascades into co-resident live
services when combined usage exceeds physical+swap.

cmru's proven pattern (`CMRU_TESTER_MEMORY = "1g"`, `CMRU_TESTER_MEMORY_SWAP = "16g"`)
demonstrates the right shape: tight RAM prevents pressure cascades; ample swap absorbs
transient bursts without OOM kills.

### Proposed contract

Replace global flock with resource-aware admission:

1. Each lane declares `resources.memory`, `resources.io_weight`, `resources.cpu_weight`
   (defaults from config or rigor preset).
2. Gate admission checks:
   - concurrent lanes' summed `resources.memory` fits within the dev-tier slice budget;
   - no shared-infra collision (two lanes targeting the same rendered service name
     cannot run concurrently).
3. Fully isolated instances (separate networks + separate volumes + separate PG/Redis)
   run in parallel freely.
4. Shared-infra serialization uses an instance/service-scoped lock
   (`/tmp/<project>-<service>-gate.lock`), not a global project lock.

### Oracles

- Two isolated instances with disjoint resources ⇒ both gates run concurrently.
- Two gates sharing the same PG instance ⇒ second waits for first.
- Combined declared memory exceeds host dev-tier budget ⇒ second refuses with message
  naming current consumers and required headroom.

**FIXED 2026-08-24** (SPEC `R-29`; interview choice: full §5.7-shaped
admission MINUS rigor presets, budget DERIVED from the slice's cgroupfs
memory.max). Note: run-gate.py itself never had the global flock — that was
the retired dstdns `testing-exec.sh` shim — so this entry IMPLEMENTS
admission rather than removing a lock. Lane key `[lanes.<name>.resources]`:
`memory` (supersedes top-level `memory`; declaring both refused),
`memory_swap` (docker `--memory-swap`, cmru's tight-RAM/ample-swap pattern),
`cpu_weight`/`io_weight` (validated + printed ADVISORY — docker has no
portable cgroup-v2 flag; pretending otherwise would be enforcement theater;
CIU V7 §5.7 owns cgroup-adjacent enforcement), `shared` (service names).
Memory admission reads kernel truth at admission time:
`slice/memory.current + declared <= slice/memory.max` under
`$RUN_GATE_CGROUPFS_ROOT` (default /sys/fs/cgroup, systemd dash-nesting
resolved) — counts EVERYTHING in the slice (other gates AND live services),
so no cross-process bookkeeping can drift. Over budget → exit 2 refusal
naming usage/budget/need/overage; no derivable ceiling → loud warning,
shared-infra-only admission. Shared-infra: per-name flock at
`<run-gate-state>-shared-<name>.lock`; second gate WAITS with a notice then
proceeds; isolated names never meet. Locks acquired after all fast-fail
preflights, released in finally; `--dry-run` plans but never blocks. Slice
resolution moved from runner into main() so admission and execution share
one resolution. cmru backfilled: all four container lanes declare
1g/16g (the proven CMRU_TESTER_MEMORY values). Tests: TestResourceAdmission
×17 including all three oracles (over-budget refusal with numbers,
same-service serialization with a real held flock, unbounded-slice
degradation).

## RG-21 — linked-worktree checkouts break host-path-mapped lanes (srdm covergate evidence)

**Filed 2026-08-24 (phase-B verification of this sweep; evidence: srdm
coverage lane run from `.worktrees/run-gate-rg-sweep`).**

### The observation

run-gate's `{worktree}` forwarding places lane execution in the selected
worktree correctly, and exit-status passthrough stayed honest — this is NOT a
run-gate.py defect. But a downstream harness that bind-mounts the repo into a
container by HOST path mounts only its own `$repo_root` subtree. From a linked
worktree that subtree is the worktree itself, whose `.git` FILE points at an
absolute gitdir under the MAIN checkout; when that path is not inside the
mount, every in-container git plumbing call fails:

```
covergate: git rev-list --parents -n 1 HEAD failed: exit status 128:
fatal: not a git repository: <checkout>/.git/worktrees/run-gate-rg-sweep
```

Same family: `SRDM_HOST_REPO_ROOT` cannot be auto-derived for a worktree path
(the devcontainer's docker inspect maps only `<checkout>`), so it must
be exported by hand. Evidence site:
`shared-ramdisk-depot-manager/tools/gate.sh` (`repo_root` = worktree toplevel;
single `-v "$host_repo_root:$repo_root"` mount). On the main checkout the same
lane passes — `.git` is a directory inside the mount.

### Candidate directions

1. Harness-side (real fix): also mount the common gitdir into the container
   (`-v <main>/.git:<expected path>`) or resolve the worktree gitdir and hand
   `GIT_DIR` to the container explicitly.
2. run-gate-side (narrow): `doctor` could WARN when a host-path-mapped lane
   runs from a linked worktree whose gitdir lies outside `{worktree}`
   (detection is cheap: `.git` is a file, not a directory). Listing verbs and
   non-git lanes stay unaffected either way.
3. Document: until one of the above lands, host-path-mapped lanes are
   main-checkout-only when the tree is a linked worktree.

### Oracles

- From a linked worktree, srdm coverage passes (today it fails with the
  gitdir error above).
- `doctor` names the condition before the lane fails mid-run.

**FIXED 2026-08-31 (rev 26) — directions 2 and 3. Direction 1 is deliberately
NOT taken here.**

Direction 1 (mount the common gitdir / hand over `GIT_DIR`) is the real fix
and it is HARNESS-side: the `docker run` that mounts only `$repo_root`
belongs to `shared-ramdisk-depot-manager/tools/gate.sh`, not to run-gate,
which owns neither that argv nor srdm's repo. Building it here would mean
run-gate reaching into a consumer's own container construction — the exact
inversion the one-parser design (D-110) exists to prevent. What run-gate CAN
own is telling the operator before the lane dies mid-run, and telling every
future harness author how to fix their own mount.

- **Direction 2 (`doctor` warning), `R-30a`:** `linked_worktree_gitdir()`
  returns the absolute gitdir when `<worktree>/.git` is a FILE whose target
  lies OUTSIDE the tree, and `None` for both benign shapes (plain checkout;
  gitfile pointing inside the tree — that one travels with any mount, so
  reporting it would be a false alarm). `doctor` emits ONE `[WARN]` naming
  the worktree, the gitdir, the exact symptom (`not a git repository:
  <gitdir>`) and three remedies. It never moves doctor's exit code:
  run-gate is not defective here, and a warning that overstated itself into
  a refusal would block a lane that works fine on the main checkout.
  **Scoped to projects declaring an `environment = "host"` lane** — the only
  kind that can reach such a harness, since run-gate's own container/exec
  lanes dual-mount the REPO root (`R-23`) and cannot hit this. With a host
  lane and a plain checkout the check records `[OK]`, so a reader can tell
  it ran rather than inferring health from silence.
- **Direction 3 (document):** CONSUMERS "Host lanes that delegate to a
  host-path-mounting harness (RG-21)" — the real srdm error verbatim, the
  doctor line, and THREE pasteable harness-side fixes (mount
  `--git-common-dir`, export `GIT_DIR`, or declare the lane main-checkout-
  only in its `description`), plus the `SRDM_HOST_REPO_ROOT` note that a
  worktree's host path cannot be auto-derived from `docker inspect`.

Tests: `TestLinkedWorktreeHostLaneWarning` ×7 — the gitdir helper in all four
shapes (plain checkout, real `git worktree add`, gitfile pointing inside the
tree, gitfile with no `gitdir:` line) and doctor in all three states (linked
worktree + host lane → WARN naming the symptom and the remedies; plain
checkout + host lane → OK; linked worktree, container lane only → the check
does not appear at all).


## RG-22 — `git config --global safe.directory "*"` fails when global config already has safe.directory entries

**Filed:** 2026-08-24, from dstdns P126/P127 adoption (linked worktrees with
per-worktree instance runners).

### The bug

`build_assay_inner()` and `build_command_inner()` both emit:

```python
shlex.join(["git", "config", "--global", "safe.directory", "*"])
```

Git's `--replace-all` is the correct mode here, but the code omits it. When
`~/.gitconfig` already contains one or more `safe.directory` entries (which is
the NORMAL state after any prior gate run in a multi-worktree estate, or after
any tool that adds a project-specific entry), this command fails:

```
error: cannot overwrite multiple values with a single value
       Use a regexp, --add or --replace-all to change safe.directory.
```

With `set -euo pipefail`, the inner script exits 129 immediately. The lane
reports exit 5 (run-gate's generic failure), and the operator sees only the
cryptic git error — no indication that the fix is trivial.

### When it fires

1. First gate run: works (no pre-existing entry → single-value write succeeds).
2. A second run in a DIFFERENT linked worktree whose runner shares `/root`
   but has a different `.git/config`: also works (still one value).
3. Any scenario where another tool (CIU hooks, IDE integration, or a previous
   run-gate invocation using a DIFFECT gitconfig) has already added a
   project-specific `safe.directory` path alongside `*`: FAILS.

This last case is the dstdns trigger: CIU's per-instance provisioning writes
`safe.directory = <checkout>/.worktrees/<name>` into the shared
`<home>`. The next run-gate lane then hits "multiple values" on its
own `*` write.

### Why it matters

The failure is silent in the sense that the error message points at git's
config syntax rather than at run-gate's own missing flag. An operator seeing
"cannot overwrite multiple values" has no reason to suspect a one-line fix in
the harness. Worse, the error is INTERMITTENT from the operator's view: it
appears only after some other tool has populated the config, so the same
command can pass and fail depending on what ran before it.

### Fix

Add `--replace-all` to both call sites:

```diff
-shlex.join(["git", "config", "--global", "safe.directory", "*"]),
+shlex.join(["git", "config", "--global", "--replace-all", "safe.directory", "*"]),
```

Two locations: `build_assay_inner()` (~line 1145) and
`build_command_inner()` (~line 1186). The semantic intent is already "make
this the ONLY safe.directory value for this ephemeral gitconfig" — which is
exactly what `--replace-all` does.

### Alternative considered

Use `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0` env vars instead of writing a file,
sidestepping the overwrite problem entirely:

```python
parts.append("export GIT_CONFIG_COUNT=1")
parts.append("export GIT_CONFIG_KEY_0=safe.directory")
parts.append("export GIT_CONFIG_VALUE_0=*")
```

This avoids mutating any persistent state, which is arguably cleaner (the
gitconfig at `<run-gate-state>-gitconfig` exists solely as a side-channel for
this one directive). However, `--replace-all` is the minimal change and keeps
the existing file-based mechanism intact.

### Oracle

```bash
# Pre-populate the global config with an extra entry
git config --global --add safe.directory "/some/project"
# Then invoke any exec-mode lane; before fix: exit 129 with "cannot overwrite"
# After fix: passes cleanly
```

**FIXED 2026-08-24 (rev 23).** `--replace-all` added to both call sites, as
proposed above; the `GIT_CONFIG_COUNT` alternative was not taken (minimal
change, no behavior change to the isolated-gitconfig mechanism). SPEC `R-19a`
now states the write is idempotent under pre-existing entries. Oracle landed
as `test_safe_directory_write_survives_preexisting_entries`, which
pre-populates the real isolated gitconfig with two entries and runs the built
inner command as a live subprocess (fails pre-fix with "cannot overwrite
multiple values", passes after).

RG-99 later replaced this historical file-based implementation for current
Run-Gate inner commands with `GIT_CONFIG_COUNT` injection. The current path
creates no global config, lock file, or mutual exclusion.

## RG-23 — exec-mode's hardcoded env-forward allowlist was dropped with no consumer migration; unmigrated consumers silently stop forwarding `RUN_LIVE_TESTS`/`MOCK_MODE`

**Filed:** 2026-08-25, from the vbpub controller's assay 2.1.0→2.3.0
review-gap audit (`vbpub/assay/nyxloom-trove/reports/assay-review-gap-audit-2026-08-25.md`
§5, finding ba-D — filed against assay's commit `ba8908d6` because that
commit's SQL/infrastructure-forwarding work is what motivated this change,
but the defect itself is entirely inside `run-gate.py`).

### The bug

`run_exec_lane` (`run-gate.py:1394`, at `ba8908d6`) replaced a hardcoded
allowlist with a declaration-driven one:

```diff
-for key in ("MOCK_MODE", "RUN_LIVE_TESTS", CGROUP_ENV_VAR):
+for key in (CGROUP_ENV_VAR, *env.get("forward_env", [])):
```

No consumer `.toml` was migrated to add `RUN_LIVE_TESTS`/`MOCK_MODE` to its
`forward_env` list, and neither `SPEC.md` nor `CONSUMERS.md` records the
removal as a breaking change requiring migration. Still live on `main` today
— unchanged since `ba8908d6`.

### Confirmed consumer impact (dstdns)

`<checkout>/run-gate.toml`'s `[environments.test-runner]`
`forward_env` (line 12) lists 13 names; `RUN_LIVE_TESTS` is not among them.
`[lanes.release]`'s own comment (line 189) still reads "Consumer must set
RUN_LIVE_TESTS=1 (forwarded by run-gate exec-mode)" — true before this
commit, false since. Reproduced by replaying the exec-lane env-forwarding
logic against the real dstdns `run-gate.toml`: `RUN_LIVE_TESTS` is not among
the `-e` flags the container actually receives.

**Failure scenario:** an operator exports `RUN_LIVE_TESTS=1` as the lane's
own comment instructs and runs `release`
(`pytest -m 'integration or observability or e2e or infra'`). The variable
never enters the container; dstdns's `tests/conftest.py` (`:588`, `:611-613`)
skips every selected test on its absence; an all-skipped pytest run exits 0.
**The lane reports GREEN having executed no live test** — a silent false
green on the exact class of test the lane exists to run.

Neither of run-gate's own safety nets catches it: the `release` lane
declares no `required_env` (so `preflight_required_env` never fires), and
`--check-env`'s `ENV_REF_RE` needs a string literal inside `getenv(...)`,
while dstdns reads the flag through `os.getenv(name, "")` wrapped in a
helper (`_env_flag_enabled(name)`), which the regex does not match.

### Why this is run-gate's bug, not (only) a consumer config gap

The allowlist→declaration change is a breaking API change for every exec-mode
consumer that relied on the two implicit names, shipped with no migration
pass across consumers and no CONSUMERS.md/SPEC.md note that `forward_env`
must now explicitly list them. A silent false-green on a live-test lane is
exactly the failure class run-gate's own `--check-env`/`required_env`
machinery exists to catch, and it does not catch this one.

### Fix

Two independent halves:
1. **run-gate-project (this repo):** document the breaking change in
   `SPEC.md`/`CONSUMERS.md` explicitly (the two names are no longer
   implicit — every consumer relying on them must add them to its own
   `forward_env`), and consider whether `--check-env` should be extended to
   catch the `os.getenv(name, ...)`-wrapped-in-a-helper shape dstdns uses
   (or document that limitation explicitly so consumers know a bare-regex
   check will not see the flag).
2. **dstdns (separate repo, not fixed here):** add `RUN_LIVE_TESTS` to
   `[environments.test-runner]`'s `forward_env`, and preferably add it to
   `[lanes.release]`'s `required_env` so a missing value refuses loudly
   instead of silently skipping every selected test.

### Oracle

A real exec-mode lane, driven through the installed `run-gate.py`, whose
declared `environment_command`/test suite asserts a forwarded env var is
present — before this fix: absent when relying on the old implicit names;
after: present once `forward_env` is corrected, refused loudly by
`required_env` if omitted.

### Acceptance

- [ ] `SPEC.md`/`CONSUMERS.md` document the breaking change and the
      migration every exec-mode consumer must make;
- [ ] a decision recorded on whether `--check-env` should be extended to
      catch helper-wrapped `getenv` reads, or documented as a known
      limitation;
- [ ] every vbpub-estate exec-mode consumer's `forward_env` audited for
      env vars it relied on implicitly before `ba8908d6`;
- [ ] dstdns's own fix (see above) tracked and confirmed landed — cross-repo
      pointer, not owned here.

**FIXED 2026-08-31 (rev 25) — the run-gate half. The dstdns half stays OPEN
in its own repo (cross-repo pointer, deliberately not owned here).**

1. *Breaking change documented, with the migration.* SPEC `R-24a` (forwarding
   is DECLARED, never implicit — `CGROUP_PARENT_DEV_GATES` is the sole
   exception, being infrastructure the tool itself owns), CONSUMERS "BREAKING
   CHANGE — migrate if you use `mode = "exec"`" (a pasteable two-half
   migration: `forward_env` restores the old behaviour, `required_env` is
   what converts the silent-skip into a loud refusal), README env-forwarding
   bullet. The implicit names deliberately do NOT return: reinstating them
   would re-create the shadowing default the declarative key removed. The
   entry's own preferred shape — document + consider extending `--check-env`
   — is what shipped; the allowlist was NOT restored.

2. *Decision on `--check-env` (the entry's open question): EXTENDED, not
   documented away.* A sweep whose comparison is narrower than its message
   issues a false certification, which is worse than no check (AGENTS "a
   check is only as strong as what it actually compares") — and this one had
   already certified a clean bill of health over the exact variable whose
   absence made the lane green. `scan_env_references()` replaces the line
   regex with an AST pass that sees `os.environ[...]`,
   `.get/.setdefault/.pop`, `getenv`, `"X" in os.environ`, and a literal
   handed to the project's own env-reader helper (a function reading the
   environment through one of its parameters — dstdns's
   `_env_flag_enabled("RUN_LIVE_TESTS")` shape), with bound-method parameter
   offsets accounted for so a method never reports a name taken from the
   wrong argument position. It remains ADVISORY (exit 0) and `R-24b`
   documents what it still cannot see (runtime-assembled names, non-Python
   sources) so a clean sweep reads as evidence, not a certificate. An
   unparseable file is named and falls back to the old regex — "could not
   read it" is never rendered as "there is nothing there".

3. *Estate audit performed.* At rev 25 NO vbpub project declares
   `mode = "exec"`, none declares `forward_env`, and none references
   `MOCK_MODE`/`RUN_LIVE_TESTS` in any `run-gate.toml` — the estate-side
   blast radius is empty and the confirmed impact is dstdns alone. The audit
   is kept as a TEST (`TestEstateExecForwardEnvAudit`) rather than a note, so
   a future estate exec-mode adopter that reacquires the assumption fails
   here instead of shipping a false green.

Tests: `TestEnvReferenceScan` ×9 (every read shape, the helper oracle, the
async/bound-method offset, the positional-only position, lookalike dict reads
NOT reported, too-few-arguments call sites, `SyntaxError` propagation, and
both end-to-end `--check-env` paths) + `TestEstateExecForwardEnvAudit`.

## RG-24 — `resolve_container_name()` reads `ciu.global.toml` from the shared-`.git`-owning repo, never from the judged worktree, so a multi-instance (Mode-B) worktree's exec-mode lane silently targets the WRONG deployed container

**Filed:** 2026-08-30, dstdns-P147b (`dstdns@1171d8d3`,
`nyxloom-trove/decisions.md` D-247; worktree
`<worktree>`).

### The bug

`resolve_container_name()` (`run_gate.py:1319-1361`), for an exec-mode
environment with no declared `container_name`, derives the container name
from `repo / "ciu.global.toml"`'s `[deploy] project_name`+`environment_tag`
(or, failing that, `network_name` stripped of `-network`). `repo` here is
NOT the judged worktree — per `resolve_repo_and_worktree()`'s own
docstring, `repo` is deliberately "the checkout owning the shared `.git`"
(worktrees live under it), i.e. the MAIN checkout, for ANY git worktree,
regardless of the `--worktree` CLI argument. This split (`repo` for
git-object-store concerns, `worktree` for judged-tree concerns) is the
right design for locating SOURCE CODE — a linked worktree shares one
object store with its main checkout — but it is the WRONG source for
locating a LIVE DEPLOYED CONTAINER's name under any consumer that runs a
genuinely separate, per-worktree deployment (dstdns's own "Mode-B"
pattern, `nyxloom-trove/GUIDE.md` §3: `ciu worktree adopt` gives a
worktree its OWN isolated stack, its OWN rendered `ciu.global.toml` with a
worktree-specific `project_name`/`environment_tag`, and its OWN persistent
`test-runner` container on its OWN docker network).

### Reproduced

A dstdns Mode-B worktree at
`<worktree>` has its own
correctly-rendered `ciu.global.toml`
(`project_name = "p147b-vertical-corpus-e2e"`, `environment_tag =
"8a6bc3"`) and its own deployed, healthy
`p147b-vertical-corpus-e2e-8a6bc3-test-runner` container on its own
network. Running `run-gate <live-lane> --worktree
<worktree>` from within that
worktree (so the worktree's OWN `run-gate.toml` is correctly loaded for
lane/environment table lookup — that half works) nonetheless executed the
lane's pytest INSIDE `dstdns-98535c-test-runner` — the MAIN landscape's
own, separately-deployed, pre-existing `test-runner` container —
confirmed by the failing test's own `controller_url` fixture resolving to
`http://dstdns-98535c-controller:8080` (the MAIN landscape's controller
alias) rather than `http://p147b-vertical-corpus-e2e-8a6bc3-controller:8080`
(this worktree's own). `resolve_container_name()` had derived
`dstdns-98535c-test-runner` from the MAIN checkout's `ciu.global.toml`
(`project_name = "dstdns"`, `environment_tag = "98535c"`), exactly as its
current logic dictates.

**Why the failure mode is partial, not total, and easy to miss:** both
`test-runner` containers bind-mount the SAME host repo root (`.worktrees/`
is a subdirectory of it in both), so the lane's own `cd {worktree} &&
pytest ...` argv still `cd`s to and collects the CORRECT test files even
when exec'd into the wrong container — only that container's OWN baked
runtime environment (network attachment, env vars such as
`CONTROLLER_URL`) is wrong. A lane with no live-network dependency
(dstdns's own MOCK_MODE fast lane; a schema lane provisioning its own
throwaway Postgres) produces IDENTICAL, believable results regardless of
which container ran it — only a lane depending on THIS worktree's own
live, instance-scoped network resources exposes the defect. Worse, a
fixture that shells out to `docker exec <container-name-from-config> ...`
and returns only `.stdout` (discarding `.stderr`/`.returncode`) can fail
completely SILENTLY under this misrouting — an empty string, not a loud
crash — if the wrongly-resolved config also causes it to target a
nonexistent resource in the wrong deployment (observed independently as a
dstdns-side defect, `nyxloom-trove/decisions.md` D-246, compounding this
one's symptoms in the same live run).

### Why no existing mechanism helps

An explicit `container_name` on `[environments.test-runner]` is the only
current escape hatch, and it does not fit: it would have to be hardcoded
to ONE instance's own generated name (`p147b-vertical-corpus-e2e-8a6bc3-
test-runner`) in the TRACKED `run-gate.toml`, which is shared by every
OTHER lane using that environment AND by every future worktree/instance —
correct for exactly one running instance, wrong for the very next one
created (the same class of hazard dstdns's own AGENTS.md §4.2a names for
a "shadowing default": a literal standing in for a value that has an
authoritative source elsewhere).

### Fix

`resolve_container_name()` should read `ciu.global.toml` relative to the
JUDGED WORKTREE (the function already receives enough context — or could
receive the `worktree` parameter already threaded through
`run_exec_lane`'s own call site — to do this) for THIS ONE purpose:
deriving a live deployed container's name. `repo`-relative resolution
remains correct for everything else `resolve_repo_and_worktree()` serves
(e.g. pin-sidecar existence checks, which are legitimately about the
shared object store's own tree, not a live deployment). A worktree with no
own `ciu.global.toml` (i.e. not itself a `ciu worktree adopt`-managed
Mode-B instance) should fall back to the current `repo`-relative
resolution unchanged — this is an ADDITIVE precedence fix, not a
replacement.

### Workaround used (disclosed, not a fix)

This package's own live-lane evidence was gathered via a direct `docker
exec -w <worktree> <correct-instance-test-runner-container> bash -c
'<the lane's own argv, verbatim>'` — the identical command `run-gate`
would run, against the container `run-gate` should have chosen — rather
than trusting `run-gate`'s own container resolution for this one
worktree-scoped live lane.

### Acceptance

- [ ] `resolve_container_name()` (or its caller) accepts/derives the
      judged worktree and prefers `<worktree>/ciu.global.toml` over
      `<repo>/ciu.global.toml` when the former exists and differs;
- [ ] a regression test constructs two `ciu.global.toml`s (one at a fake
      "repo", one at a fake "worktree" beneath it) with different
      `project_name`/`environment_tag` and asserts the worktree's own
      config wins;
- [ ] `SPEC.md`/`CONSUMERS.md` document the worktree-vs-repo distinction
      for this one resolution path explicitly, since it is easy to
      conflate with the (correct, unchanged) repo-relative resolution used
      elsewhere.

**FIXED 2026-08-31 (rev 24).** `resolve_container_name()` takes the judged
`worktree` (already threaded through `run_exec_lane`) and resolves
`<worktree>/ciu.global.toml` → `<repo>/ciu.global.toml` in that order;
a declared `container_name` remains the top of the precedence chain
(unchanged). Additive, exactly as the entry asks: a worktree without its own
config keeps repo-relative resolution byte-for-byte. Two visibility changes
came with it, because the defect's real cost was that "which config decided
this" was never printed: the resolution source now carries a SCOPE label
(`judged worktree:` / `repo:` + the path), and it is now part of the
pre-execution `container …` disclosure line (R-05), not only of the
not-running refusal. A missing-config refusal names BOTH candidate paths when
they differ — naming one would send an operator to `ciu render` the wrong
tree. The disclosed workaround (`docker exec` by hand into the correct
instance) is NOT reproduced anywhere in the tool; it was evidence-gathering,
not a design. Tests: `TestWorktreeScopedContainerName` ×5 — the regression
oracle runs with BOTH containers present and running in `docker ps`, since a
test where only the right one exists would pass against the buggy code by
`not running` refusal rather than by correct resolution. SPEC `R-14a`;
CONSUMERS "Python app estate with its own runner" (worked disclosure line +
an explicit "do not pin `container_name` as a workaround" warning).

## RG-25 — `doctor`/`--check-env` cannot see that an assay lane's LANGUAGE needs a toolchain in its environment; consume `assay lanes --json` (assay B044) for a per-lane fitness check

**Filed:** 2026-08-30, from the assay 3.1.0 design review
(`assay/nyxloom-trove/reports/assay-3.1-js-adapter-design-review-2026-08-30.md`
§4 D3) — the current-gate backport of ciu **CIU-72 (b)**; backportable
because the gate on the current schema IS run-gate and the change is
additive (the v8 proposal's own §4.11 "ship now" class). **SPEC
ownership:** §2 `R-01` (`--check-env`, `doctor`), `R-05` (disclosure); §5
execution contract (preflight). Code: `cmd_doctor` (`run-gate.py:964`),
`cmd_check_env` (`run-gate.py:1598`), `build_assay_inner`
(`run-gate.py:1141-1180`, the existing in-environment `--version` probe).

### The gap

run-gate reads nothing from `assay.toml` — the `assay_lane` name is a
string it passes through (`build_assay_inner`). `doctor` checks docker,
per-environment resolution and slice state (`run-gate.py:975-1020`);
`--check-env` checks the env-forward contract (RG-17/19/23). Neither can
know that `[lanes.ui-unit] kind = "assay"` → `assay.toml
[lanes.ui_unit] judge.language = "javascript"` needs `node`/`npm` on PATH
inside `environment = "test-runner"`, or that a future Go lane needs
assay's statement-position helper (assay A-239). Today the first sign is
the lane itself: `NO_MEASUREMENT`/`MISSING_EXTERNAL_TOOL` at best; with
`npx` and no `--no-install`, an unpinned registry fetch inside the gate
container (assay B041). The fact is knowable statically; assay B044
(`assay lanes --json`) makes it askable without run-gate ever parsing
`assay.toml` — it asks the judge, the same way it already asks
`--version`.

### Fix (additive; `schema_version = 1` unchanged)

- In `cmd_doctor` and `cmd_check_env`, for every `kind = "assay"` lane whose
  environment resolves: run `<assay_command> lanes --json --file assay.toml`
  INSIDE the lane's environment through the SAME exec/ephemeral probe path
  the pin `--version` check uses (one docker construction site, never a
  second), find the entry named `assay_lane`, and `command -v` each of its
  `external_tools` and its `argv0` inside the environment. Report in
  doctor's existing `record()` format: `[OK] lane 'ui-unit' toolchain:
  node, npm` / `[FAIL] lane 'ui-unit' needs 'node' in environment
  'test-runner'`; `--check-env` exits 2 on a FAIL (its existing severity
  for a broken contract).
- The named `assay_lane` missing from the inventory → `[FAIL] assay lane
  'ui_unit' not declared in assay.toml` — a run-time refusal becomes a
  doctor finding (validate-pointers' spirit).
- Judge unreachable, or an assay without `--json` (older than B044) →
  `[SKIP]` naming why; NEVER a FAIL for an older judge — the pin declares
  the version, run-gate must not require a floor it never declared.
  `inventory_schema != 1` → `[SKIP]` with the value.

### Acceptance

- [ ] `doctor` and `--check-env` emit the per-lane lines; tests with a fake
      `assay_command` script: inventory with `external_tools = ["node"]`
      against a fake environment lacking `node` → FAIL naming
      lane/tool/environment; with `node` → OK; script without `--json` →
      SKIP; lane absent from the inventory → FAIL;
- [ ] grep proves ONE in-environment probe builder shared with the pin
      probe (no second `docker exec`/`docker run` argv construction);
- [ ] SPEC §2 `R-01` (`--check-env`/`doctor`) updated; CONSUMERS
      `kind = "assay"` section names the check beside the closure note
      added 2026-08-30.

**FIXED 2026-08-31 (rev 27), SPEC `R-34` (+ `R-01`, `R-30` amendments).**
`assay_toolchain_findings()` emits one `(status, topic, detail)` per assay
lane; `cmd_doctor` feeds them to its existing `record()` and `cmd_check_env`
prints them and exits 2 on a FAIL. `build_env_probe_argv()` is the single
in-environment probe builder (reusing `resolve_container_name()` for exec and
`physical_path()`/`dual_mount_flags()` for ephemeral); a test asserts by
source inspection that the only functions constructing a `docker run`/`docker
exec` argv are `run_container_lane`, `run_exec_lane` and
`build_env_probe_argv`. Ephemeral probes carry `--cgroup-parent` like any
container this tool starts, and SKIP rather than run unconfined where no
slice is derivable.

**Deviation from the entry's letter, and why (flagged for controller
review).** The entry says to `command -v` "each of its `external_tools` and
its `argv0`". Implemented as `external_tools` ∪ `argv0` ∪ a `language`
toolchain table, because assay 3.2.0's own `docs/CONSUMERS.md` states that
`external_tools` is `()` for EVERY shipped adapter today and that "a gate
consumer should not build a `MISSING_EXTERNAL_TOOL` preflight around this
field expecting it to name node/npm for a javascript lane — that check today
has to come from `language` itself". Following the letter alone would have
shipped a check that reports a clean bill of health for a JavaScript lane in
an environment with no Node — precisely the gap this entry was filed for, and
precisely the false-certification class AGENTS forbids. The entry's OWN
example output (`[OK] lane 'ui-unit' toolchain: node, npm`) is only reachable
via `language`, so the two readings agree on the outcome. The table is kept
minimal (`javascript`, `go` — the two assay documents), and an unmapped
language attaches an explicit caveat to the line rather than being silently
read as "nothing needed".

Deliberately NOT implemented (not in the entry's contract; noted for a future
entry): `rigor` vs `rigor_reachable` — the inventory also exposes rigor levels
a lane declares that THIS assay build cannot reach for its language, which is
a second preflightable mid-run refusal. It belongs in its own entry rather
than smuggled in here.

Tests: `TestAssayToolchainFitness` ×18, driven through a docker shim that
actually EXECUTES the probe script on the host (a shim echoing canned output
would pin construction, not acceptance — the substitute-interpreter failure
this whole project exists to kill). Covered: missing `external_tools` → FAIL
naming lane/tool/environment; present → OK listing them; `language =
"javascript"` against a constructed Node-less PATH → FAIL naming both, then
node-only → FAIL naming only npm, then both → OK (the devcontainer has real
node/npm in `/usr/bin` beside `bash`, so the absent case had to be built);
lane absent from the inventory → FAIL naming what IS declared; judge without
`--json` → SKIP; non-JSON → SKIP; `inventory_schema = 2` → SKIP with the
value; `command -v` transport failure → SKIP, never a clean bill; `host`
environment → SKIP; docker absent → SKIP; no slice derivable → SKIP; exec
environment probes via `docker exec` and starts no container; `--check-env`
exit 2/0; a command-lane project emits no toolchain line at all; and the
one-probe-builder source assertion.

## RG-26 — no `--base REF` passthrough to `assay run --request-base`: B019 (assay ≥ 3.0.0) is unusable from the gate; derive the delegating lanes from `assay lanes --json`, not a new lane key

**Filed:** 2026-08-30, from the assay 3.1.0 design review (§4 D3) — the
current-gate backport of ciu **CIU-72 (c)**; absorbs the v8 proposal's
§4.11 **N12**, which was never filed here (N12 cited "RG-24", but RG-24 is
the exec-mode container-resolution bug; the proposal row now points here).
**SPEC ownership:** §2 CLI (beside `R-02`), `R-05`; §5 assay invocation
(`build_assay_inner`, `run-gate.py:1178-1179`); RG-1's conjunction
propagation rule.

### The gap

`build_assay_inner` always emits `assay run <lane> --file assay.toml
--verdict-json …`. assay 3.0.0 shipped `judge.base_source = "request"` +
`--request-base REF` (B019/A-328): a changed-line lane that leaves
`judge.base` out and takes the comparison base from the gate — the shape
every PR-scoped lane wants (the v8 demo's `p129_enumeration_cursor` shows
it). Such a lane invoked WITHOUT `--request-base` refuses
`ERROR`/`BAD_LANE_CONFIG` by design (assay never falls back to `HEAD`).
run-gate has no `--base` flag, so no consumer can adopt B019 until v8's
`ciu gate` — months of a shipped judge feature sitting unusable.

### Fix (additive)

- `run-gate <lane> [--base REF]`. For a `kind = "assay"` lane: query
  `<assay_command> lanes --json --file assay.toml` in the environment
  (RG-25's shared probe); if the named lane reports `base_source ==
  "request"`, append `--request-base <REF>` to the assay argv, where `REF`
  is `--base` if given, else the judged worktree's `git merge-base HEAD
  @{upstream}`; no upstream → exit 2 `run-gate: lane 'x' delegates its
  comparison base; pass --base REF (worktree has no upstream)`. A lane that
  does NOT delegate, invoked with `--base` → exit 2 naming the lane (assay
  would refuse anyway; refuse earlier and clearer). Conjunction lanes
  propagate `--base` to every sub-invocation (RG-1's rule: an override
  given to the gate reaches every sub-lane).
- **No new `run-gate.toml` key.** The fact lives in `assay.toml` and is
  DERIVED, so the current gate never restates it (v8's S16.5 `request_base`
  restatement is CIU-72 (c)'s concern there; v7 gets the one-spelling
  property for free).
- Judge without `--json` and no `--base` → behaviour unchanged; judge
  without `--json` and `--base` given → exit 2 naming the assay version that
  first carries the inventory (B044).
- `--dry-run` shows the resolved `REF` and the appended flag; `R-05`'s
  pre-execution disclosure prints it.

### Acceptance

- [ ] `--base` accepted on lane and conjunction invocations and propagated;
- [ ] tests: delegating lane + `--base` → assay argv carries
      `--request-base REF`; delegating lane without `--base`, with and
      without an upstream; non-delegating lane + `--base` → exit 2; judge
      without `--json` in both shapes;
- [ ] `--dry-run` and the disclosure show it; SPEC §2/§5 and the CONSUMERS
      worked example updated (a `base_source = "request"` lane beside the
      existing one);
- [ ] N12's row in `ciu/docs/CIU-V8-TESTING-GATE-PROPOSAL.md` §4.11 points
      here (done 2026-08-30).

**FIXED 2026-08-31 (rev 28), SPEC `R-35`.** `--base REF` is accepted on every
lane invocation; `plan_comparison_base()` decides what (if anything) the lane
gets, and every refusal is exit 2 naming the lane.

- **Delegation is DERIVED, not declared.** `assay_inventory_entry()` reuses
  RG-25's probe; a lane reporting `base_source == "request"` gets
  `--request-base <REF>` appended to its assay argv. No `run-gate.toml` key
  was added, so v7 gets the one-spelling property the v8 proposal's S16.5
  restatement has to work for.
- **Cost, disclosed rather than hidden:** because delegation must be known
  even when `--base` is absent (a delegating lane invoked bare needs the
  merge-base default), the inventory probe runs for EVERY `kind = "assay"`
  lane invocation. It is short, read-only (`assay lanes` executes nothing)
  and uses `R-34`'s single builder. SPEC `R-35` and CONSUMERS both state it.
- **Default ref** is the judged worktree's `git merge-base HEAD @{upstream}`,
  via `derive_upstream_base()` — deliberately not `git_out()`, because a
  missing upstream is an ordinary state to report, not infrastructure to
  abort on. No upstream → the entry's exact refusal. There is no fallback to
  `HEAD` or a default branch name.
- **Conjunction propagation** uses `R-25`'s mechanism rather than inventing a
  second one: a `{base}` token in the conjunction lane's own argv,
  substituted into every sub-invocation, resolved by the same policy (so a
  `{base}` lane on an upstream-less tree refuses instead of substituting an
  empty string). A command lane WITHOUT the token, given `--base`, refuses —
  the two rules would otherwise contradict each other for a conjunction,
  which is a command lane that does not itself delegate.
- **Older judge:** with `--base`, exit 2 naming assay `3.2.0` (B044) as the
  version carrying the inventory; without `--base`, behaviour is byte-for-byte
  unchanged.

Tests: `TestComparisonBasePassthrough` ×14 — delegating + `--base`;
delegating with a real upstream (asserting the actual merge-base SHA reaches
the argv); delegating without an upstream → the exact refusal; non-delegating
+ `--base` → exit 2 naming the declared `base_source`, with NO judged run
started; non-delegating without `--base` → unchanged; old judge both ways;
lane absent from the inventory + `--base`; conjunction propagation (asserted
at fd level, since the sub-shell's stdout is not a Python write);
conjunction without upstream; command lane without the token; a `host`-
environment assay lane probing locally with no docker at all; `--dry-run`
disclosing the ref while starting no judged container; and the substitution
leaving `{base}` alone when no base was resolved.

The test-suite helpers `lane_runs()`/`lane_execs()` were added because an
assay lane now issues a probe before the judged run — `docker_runs(log)[0]`
is no longer necessarily the lane, and four existing tests were silently
asserting against the probe instead (one of them, `test_exec_assay_lane_
judges_selected_worktree`, still PASSED against the probe because both
scripts `cd` to the same tree; it now asserts `--verdict-json` to pin the
judged exec specifically).


---

## RG-27 — persisted per-lane-per-commit invocation history (bounded window) + a query verb, machine- and human-readable

**Filed by:** operator directive, 2026-08-31, retriaging ciu CIU-55 (originally
filed `dstdns/nyxloom-trove/decisions.md` D-204, 2026-08-25). CIU-55 argued CIU
should own this because it holds the per-instance identity and an existing
persisted-state file (`ciu.global.toml`); the operator's re-read: in the
CURRENT (pre-v8, pre-gate-absorption) architecture run-gate is the layer that
actually invokes each lane and already has direct, unmediated visibility into
start/stop timestamps and exit status — CIU would have to wrap or intercept
run-gate's own invocation loop to get the same data first-hand. v8's §4.3.2
absorption of run-gate into `ciu gate` eventually collapses this distinction,
but that is not-yet-implemented; this entry fixes the gate consumers actually
run today. CIU-55 is retained as a pointer to this entry, not deleted (its
"why CIU owns it" reasoning is a real recorded design discussion, now
superseded).

### The gap

Lane duration and outcome are informal: an operator or controller notices a
lane "took a while" from wall-clock observation while waiting on it, and the
observation is lost once the terminal scrolls past it. Nothing durable
records, per lane: how long THIS run took, on THIS commit; how that compares
to recent runs of the same lane; which lanes are cheap-to-always-run vs.
expensive-enough-to-consider deferring. Without this, a provisional-merge /
defer-heavy-rigor policy is a guess dressed as a decision (dstdns explicitly
declined to adopt such a policy blind on 2026-08-25, D-204, for exactly this
reason).

### Proposed contract

- **History**: keyed by (lane, commit), bounded to the last **N commits per
  lane** (default 10, operator-configurable). A rolling window — the oldest
  entry is evicted once the bound is exceeded, never unbounded growth. Each
  history entry: duration, outcome (pass/fail), start timestamp, worktree/
  instance identity.
- **Latest**: a single always-current slot per lane holding the most recent
  invocation's result **regardless of outcome** — pass, fail, error, or
  aborted/interrupted — and regardless of whether that invocation ran
  against a clean, committed HEAD (a dirty-tree or mid-rebase run still
  updates "latest"). Always available to the caller via the query verb.
- **Latest does not feed history**: an unsuccessful or aborted run updates
  "latest" for immediate diagnostics but is NOT appended to the bounded
  per-commit history log — history is a curated trend series for "what does
  this lane typically cost", and an aborted run has no stable duration/
  commit pairing worth keeping in that series. (Flagged as a design call for
  the implementer to confirm: whether a *completed* fail — a real commit ran
  the full lane and it failed — still belongs in history alongside passes,
  since its duration is real data even though its outcome is not a pass.
  Current reading: yes, completed fails join history; only aborted/
  interrupted/dirty-tree runs are excluded.)
- **Query verb**: run-gate gains a subcommand to display/query this data in
  both human-readable (default, a table) and machine-readable (`--json`)
  form — at minimum: latest result for a lane, and its bounded history.
  Exact verb name/flags are an implementer design call, following this
  project's existing `doctor`/`--dry-run`/`--list` subcommand conventions.
- **Storage**: a run-gate-owned, gitignored, per-instance file (location is
  a design call — sibling to how ciu treats `ciu.global.toml` as its
  per-instance persisted-state surface, but run-gate has no existing
  equivalent to extend, so this is greenfield). Concurrent-write safety
  matters: two worktrees' gates can run simultaneously against lanes that
  key into the same file if the storage location is not itself per-instance
  scoped — needs an explicit design answer, not an assumption.
- Explicitly OUT of scope: run-gate does not decide any rigor/defer POLICY
  itself — it measures and persists; a controller (dstdns or otherwise)
  reads the data and decides.

### Oracles

Not yet written — needs a design pass first (storage location, concurrent-
instance write safety, exact verb/flag names, and the completed-fail-vs-
history question flagged above).

- Controlled wrong implementation to watch for: recording only the latest
  invocation with no rolling stat (the same trap CIU-55 flagged) — a single
  slow outlier run would look like the lane's permanent cost, defeating the
  point of informed decision-making.
- Controlled wrong implementation to watch for: an aborted/dirty-tree run
  silently corrupting the bounded history's commit-keyed entries (e.g.
  overwriting a real commit's history slot with a dirty-tree duration).

**SPEC ownership:** new surface — no existing `SPEC.md` section owns
invocation-timing telemetry. Cross-reference: ciu CIU-55 (superseded pointer,
`ciu/KNOWN_ISSUES_TODO_BACKLOG.md`).

### FIXED 2026-08-31 (rev 30, package `run-gate-P03`)

Landed as `SPEC.md` **`R-36` (a-i)** with `R-01`/`R-06`/`R-08` amendments.
79 new tests; `./run-gate.py selftest` green (359 passed, 2 skipped,
diff-coverage **229/229 = 100%**, exit 0). Full record:
`nyxloom-trove/reports/run-gate-P03-{LOG,REPORT}.md`. Several things here
were left to implementer judgment — what was actually decided, and why:

**Verb: `history [LANE] [--json]`** (`R-36i`). A positional verb, not a flag,
because it reads the world and reports — the `doctor` shape; flags in this
project are discovery surfaces (`--list`, `--check-env`, `--dry-run`). No
LANE reports every declared lane; an unknown LANE refuses (exit 2) naming the
known lanes and the config path, exactly like the run path. `--json` mirrors
the existing machine/human split. `history` joins `doctor` and
`validate-pointers` as a RESERVED lane name (`R-08`). Rejected: `stats` (the
most-used answer is a single record, not a statistic) and `timings` (drops
the outcome half of the record).

**Storage: `<effective project dir>/.run-gate/history.json`, JSON**
(`R-36f`). "Per-instance" resolves to **per (judged worktree × project)**,
and it is DERIVED rather than invented: `R-21` already relocates the
effective project dir into the judged tree, so `--worktree B` writes B's
measurement into B's store, and lane-name collisions across the estate
(`selftest` exists in several projects) cannot merge. Anchoring at `repo`
instead — the checkout owning the shared `.git`, i.e. MAIN for every linked
worktree — was rejected as both the contention hazard AND the same false
attribution `R-21` exists to prevent. Format is JSON because run-gate is
stdlib-only and the stdlib has no TOML *writer* (`tomllib` is read-only);
hand-rolling TOML emission for a file rewritten after every run is a bug
farm. `<run-gate-state>/` (the evidence-dir neighbourhood) was rejected:
evidence is a post-mortem for one failure, history is a series that must
accumulate over days, and `/tmp` is tmpfs on many hosts — the series would
silently reset. No env-var relocation override was added.

**Concurrency: scope first, arbitration second** (`R-36f`). Cross-worktree
contention is eliminated by construction — two worktrees address two files
and never meet; a layout with no collision beats a lock that arbitrates one.
The residual case is real (two lanes of ONE project in ONE tree) and is
serialized by an exclusive `flock` on a **sibling** `.run-gate/history.lock`
(`O_NOFOLLOW`, 0600) held across the whole read-modify-write, plus
write-temp-then-`os.replace`. Sibling because the store is REPLACED by
rename: a lock on the store guards an inode nobody writes next. Atomic
rename is also what lets the query verb read with **no lock at all**. The
wait is BOUNDED (5s), unlike `R-29`'s shared-infra lock which blocks forever
on purpose — that one protects the correctness of the run, this one protects
a measurement, and a gate that hangs to write telemetry has inverted the
priority.

**Gitignore obligation made executable** (`R-36g`). Writing into the judged
tree would otherwise leave it dirty for the NEXT lane's clean-tree check, so
run-gate asks git before every write and REFUSES to write an un-ignored
store, naming the remedy. Two details were verified against real git rather
than assumed, and both would have shipped as silent defects: the query names
the FILES, never the bare directory (`git check-ignore .run-gate` answers
"not ignored" while the directory does not exist yet, even under a
`.run-gate/` pattern — recording would have been dead on every project's
first run and alive on the second), and the verdict is read from the REPORTED
PATHS, never the exit status (`git check-ignore a b` exits 0 when ANY
argument matches — the false-certification shape AGENTS.md names, which would
certify a store whose LOCK file still dirties the tree). Root `.gitignore`
gained `.run-gate/`; CONSUMERS adoption step 5 names it for copied-script
repos.

**Open question 1 — does a COMPLETED fail belong in history? YES, with a
qualification** (`R-36c`). Agreeing with this entry's own reading, but the
plain "yes" is not safe: a failing lane can SHORT-CIRCUIT (this project's own
`pytest && coverage_gate` never reaches the gate when pytest is red), so
fails and passes are not samples of the same quantity and averaging them
understates the lane's cost in exactly the direction that makes a "cheap,
always run it" call wrong. Resolution: fails join history CARRYING their
outcome, and the reported statistic is SPLIT (`stats.passes` vs
`stats.completed`), both published in both output forms. run-gate hands over
both series and picks neither — picking is policy, which is out of scope.
This paid off immediately: the store's first two real entries are this
package's own gate runs, and the failing one took 56.4s against the passing
one's 47.7s (the coverage gate ran to a verdict rather than short-circuiting)
— a pass-only series loses that point, a merged series reports 52.0s as "what
selftest costs" when the answer for a passing run is 47.7s.

**Open question 2 — what else is excluded, and how "unknown" is handled**
(`R-36b`). Eligibility is a conjunction: completed with its own exit status,
clean tree, no git operation in flight (`rebase-merge`, `rebase-apply`,
`MERGE_HEAD`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`, `BISECT_LOG`), resolvable
commit. Each failure records its reason on the entry, visible in both output
forms. "Could not determine" EXCLUDES — a wrong trend entry is invisible, a
missing one shows up in `count`. Dirtiness is sampled independently of the
lane's `clean_tree` POLICY (the test is whether the tree WAS dirty, never
whether dirt was permitted — otherwise every `clean_tree = false` lane's
series silently halves) and BEFORE the lane runs (a lane that leaves
artifacts must not retro-disqualify its own valid measurement).

**Two further calls the entry did not ask about but which the contract
needs.** Keyed by (lane, commit) means a re-run of the same commit REPLACES
its entry and moves to the tail (eviction = least recently measured);
appending would let ten re-runs of one commit evict nine other commits from a
ten-deep window. And the headline statistic is the **MEDIAN**, never the
mean, with min/max/count — the trap named below is one slow outlier reading
as the lane's permanent cost, and the mean is precisely the statistic that
permits it; `max` still publishes the outlier.

**Retention bound**: `[history] keep` (integer ≥ 1, default 10), a new
top-level config table; a project's shadows the central one entirely per
`R-09`. Declared config, not an env var: how much trend to keep is an
auditable decision, unlike the per-instance data it bounds.

**Recording discipline** (`R-36e`/`R-36h`). An invocation begins at the
clean-tree refusal and ends at the lane's own exit status; earlier failures
are configuration errors naming no invocation and record nothing, and
`--dry-run` records nothing. Refusals and aborts inside the window update
`latest` and re-raise/return unchanged. Every recorder failure — un-ignored
store, held lock past the bound, corrupt store, write error — degrades to ONE
warning line on stderr (never a traceback, `R-04`) and never changes the
lane's exit status.

**Both named controlled-wrong-implementations are caught**, verified by a
20-mutant probe campaign against the real source (all caught, zero survivors,
source restored byte-identical). Trap 1 is caught at both levels it can
occur: structurally (`TestHistoryRollingSeries::
test_series_survives_across_commits_not_just_the_last` — a latest-only store
keeps 1 entry where 3 commits ran) and statistically
(`::test_one_slow_outlier_does_not_become_the_typical_cost` — the reported
median is 10.0s where the mean would be 40.0s, i.e. (10+10+100)/3; `max`
still publishes the 100.0s outlier, which is the separate point that an
outlier stays visible rather than being discarded). Trap 2's literal form is
`TestHistoryEligibilityGuard::test_dirty_run_never_overwrites_the_commits_history_entry`
(clean 10.0s pass on commit C, then a DIRTY 999.0s run on the same C: C's
entry still reads 10.0s, `latest` moved to 999.0s with
`history_eligible: false` and a reason naming the dirt), with siblings for
the aborted, errored, mid-rebase and indeterminate routes to the same
corruption.

**Round-2 review fixes** (adversarial review returned ACCEPT-conditional; two
blockers, both fixed here, each with its own mutant):

- **B1 — `history` ignored `--worktree` and answered with the WRONG tree's
  data**, silently: `cmd_history` ran before `resolve_repo_and_worktree` and
  got the raw project dir, so the write side honored the flag (`R-36f`) and
  the read side did not. Fixed by HONORING it — the verb reads the selected
  tree's store and DISCLOSES which tree it describes (`tree:` line;
  `worktree_scope` in JSON). Resolution is opt-in so an unflagged query stays
  git-free. Writing the error-path test found a second hole in the same fix:
  a READ has no downstream to fail in, so an unresolvable override used to
  compute a store path under a nonexistent tree and answer "(not written
  yet)" — B1 through the error path. A non-directory now refuses (exit 2) and
  a non-work-tree refuses (exit 3, carrying git's own line).
- **B2 — Ctrl-C during the telemetry write became an uncaught `KeyError`.**
  The normal-path flush sits inside the tool's own exception scope and is not
  instantaneous (it spawns `git check-ignore` and can wait up to the 5s lock
  bound), so an interrupt landing there reached the abort handler, which
  flushed the same already-consumed record and raised — replacing the real
  signal with a traceback `R-36h`/`R-04` both forbid. Flushing is now
  at-most-once with the claim staked BEFORE the work, plus a None-safe start
  stamp; a record with no measured duration is refused by the eligibility
  conjunction (clause 1) rather than stored.
- **S1** — `--json` was accepted and ignored outside `history` (`--list
  --json` handed a TSV to a caller asking for JSON). It is now refused by
  name, the same rule as RG-1's `--worktree` and RG-26's `--base`.
- **S2** — the reserved-lane-name change is a LOAD-TIME breaking change for
  any consumer with a `[lanes.history]`; zero estate projects have one, but
  it is now flagged as a BREAKING CHANGE block in CHANGES.md and CONSUMERS.md
  the way RG-23's was.

**Out of scope, honored:** run-gate decides no rigor/defer POLICY. It
measures and persists; a controller reads and decides. Follow-ups a consumer
may want (age-based retention, an estate-wide roll-up, a `--worktree`-aware
query, and the v8-absorption reopening of the scoping question) are named in
the REPORT §7 and deliberately not filed as entries without a real consumer
asking.

## RG-28 — `run_host_lane` raised `KeyError('argv')` for `kind = "assay"` on the built-in `host` environment

**Filed and FIXED 2026-08-31 (rev 28)**, found while implementing RG-26.

`_validate_lane` accepts `kind = "assay"` with `environment = "host"` — no
rule forbids it, and the assay/host combination is a reasonable shape for a
project whose judge runs on the machine (run-gate-project's own selftest lane
is a host lane; an assay-judged sibling would look exactly like this).
`run_host_lane` nonetheless did `substitute_worktree(lane["argv"], …)`
unconditionally, so such a lane died with a `KeyError('argv')` traceback —
`R-04` names a traceback for a config/usage error a defect outright. It now
builds the same assay inner the two container runners build
(`build_assay_inner`), whose `GIT_CONFIG_COUNT` injection (`R-19a`) does not
write the operator's Git config. SPEC `R-19`
amended. Covered by `TestComparisonBasePassthrough::
test_host_assay_lane_probes_locally_without_docker`, which drives a host
assay lane end to end with docker never invoked.

## RG-29 — `cmru/run-gate.toml` pins a vanished assay sidecar, which turns run-gate-project's OWN gate red

**Filed:** 2026-08-31, from the run-gate-P02 bundle (RG-21/23/24/25/26). Not
fixed by that package: the defect is in `cmru/run-gate.toml`, outside that
project's scope, and its own scope statement forbade touching it.

**Fixed:** 2026-08-31, directly on `main` by the controller (same pattern as
the earlier `ciu/run-gate.toml` assay-pin fix). All four sites named below
moved from `2.2.0` to `2.3.0`; `sha256sum -c` verified against the vendored
`cmru/tools/assay/assay-2.3.0.pyz` before committing;
`./run-gate.py validate-pointers ../cmru/cmru.toml` confirmed `OK`.

### The bug

`run-gate-project`'s gate lane (`./run-gate.py selftest`) includes
`TestPointerLinkageEstate::test_cmru_release_step_names_a_real_lane`, which
runs `validate-pointers ../cmru/cmru.toml`. That fails:

```
run-gate: DEFECT steps.run-tests.commands[0].argv[argv]: loading
../cmru/run-gate.toml: lane '[lanes.assay]': pin 'assay' sidecar
tools/assay/assay-2.2.0.pyz.sha256 does not exist in this project (../cmru)
— vendor it or shadow the lane
run-gate: validate-pointers FAILED: 1 defect(s) across 0 invocation(s)
```

`cmru/tools/assay/` contains `assay-2.3.0.pyz` + `assay-2.3.0.pyz.sha256`;
`cmru/run-gate.toml` still declares the **2.2.0** sidecar. Confirmed
pre-existing on `main` at `858766d1` (identical failure from the primary
checkout and from a fresh worktree, and `git ls-tree` shows only the 2.3.0
pair tracked).

**Why it matters beyond cmru:** because the selftest lane's argv is
`pytest … && coverage_gate`, a red pytest SHORT-CIRCUITS the diff-coverage
floor — so while this is broken, run-gate's own gate cannot report a coverage
verdict at all, and any consumer reading `./run-gate.py selftest`'s exit
status sees red for a reason unrelated to run-gate.

### Fix (cmru-side)

**FOUR things move together, not one.** `cmru/run-gate.toml` names the
vanished artifact in four places, and bumping only the pin leaves the lane
broken in a different way — it would then verify a 2.3.0 sha256 and
immediately try to execute an `assay-2.2.0.pyz` that is not there:

1. `[lanes.assay.pins.assay] sha256` → `tools/assay/assay-2.3.0.pyz.sha256`;
2. `[lanes.assay.pins.assay] version` → `2.3.0` (it is VERIFIED in-lane
   against `<assay_command> --version`, RG-4/`R-08`, so a stale value fails
   the lane loudly rather than silently);
3. `[lanes.assay] assay_command` (`cmru/run-gate.toml:21`) → the literal
   filename `tools/assay/assay-2.3.0.pyz`;
4. `[lanes.mutation] argv` (`cmru/run-gate.toml:55`) → its
   `--assay-zipapp tools/assay/assay-2.2.0.pyz` carries a fourth copy of the
   same filename, inside a free-form shell string that `validate-pointers`
   deliberately never stats (`R-22`: argv strings are shell text, not
   declared paths), so nothing will tell you about this one.

Alternatively vendor the 2.2.0 pair back. Then re-run
`run-gate-project/run-gate.py selftest`.

### Acceptance

- [x] `./run-gate.py validate-pointers ../cmru/cmru.toml` exits 0;
- [x] `grep -n 'assay-2\.2\.0' cmru/run-gate.toml` returns nothing — pin AND
      `assay_command` both moved;
- [x] `run-gate-project`'s `selftest` lane is green end to end, including
      the diff-coverage step that currently never executes.

## RG-32 — `pins.assay.budget` in `run-gate.toml` is silently inert; the governing value lives only in the consuming lane's `assay.toml`

**Found 2026-09-02 in dstdns**, three independent times in one session
(two different Opus code-review agents plus the controller), on the SAME
`kind = "assay"` lane, each initially misreading which `budget` value
governed a long-running mutation-testing gate before checking with
`tomllib` instead of eyeballing `sed` output.

### The bug

For a `kind = "assay"` lane, `run-gate.toml` accepts a `budget` key
directly under `[lanes.<name>.pins.assay]` (adjacent to `version`, `sha256`,
`clean_tree`) — the shape looks like a normal, load-bearing lane setting,
and both consumer authors and reviewers plausibly assume it constrains or
documents the lane's run time. It does not: `run-gate` never reads
`pins.assay.budget` for anything. The actual governing value, if any, is
whatever the target `assay.toml`'s own `[lanes.<assay_lane>]` block declares
as `budget` — a SEPARATE file, SEPARATE key path, silently unconnected to
the one in `run-gate.toml`. Confirmed via `tomllib` on dstdns's own
`run-gate.toml`:

```
sql-mutation                    lane.budget=None    pins.assay.budget='90m'
assay-p129-enumeration-cursor   lane.budget=None    pins.assay.budget='10m'
```

Both `90m` and `10m` are dead text. `dstdns`'s `assay.toml` separately
declares `budget = "120m"` for the `cw2b_schema` lane `sql-mutation` points
at (raised from `90m` in an unrelated, later, per-project decision) — the
two numbers drifted apart with nothing to notice or prevent it.

**Why it matters beyond one misreading.** `kind = "command"` lanes (e.g.
`scale-admission`, `schema`) DO carry a genuine lane-level `budget` (no
`pins` sub-table), which some consumer-side tests key off of directly
(dstdns's `test_o11b` asserts `timeout_seconds == _budget_to_seconds(budget)`
against that real value). The two shapes look identical at a glance —
same key name, same-looking TOML nesting one level apart — so a reviewer or
implementer has no local signal that one is real and the other is
decorative. This is a `R-04`-class defect (a config value indistinguishable
from a real setting through normal reading, silently doing nothing) rather
than a cosmetic nit.

### Initial proposed fixes (superseded by the D-666 amendment below)

Either (a) `_validate_lane` rejects an unrecognized `budget` key under
`[lanes.*.pins.assay]` outright (a `kind = "assay"` lane's budget, if
run-gate is meant to enforce one at all, belongs at the lane level like
`kind = "command"` lanes, not inside `pins.assay`), or (b) if the intent was
always "the consuming assay.toml owns budget enforcement, run-gate's copy is
purely informational," rename the key (e.g. `budget_hint`) so it cannot be
mistaken for an enforced value, and add a `validate-pointers`-style check
that a declared `budget_hint` still matches the target `assay.toml` lane's
real `budget` at least at declaration time (catching exactly the kind of
silent 90m/120m drift found here).

### Acceptance

- [x] A `pins.assay.budget` key (however named going forward) either
      enforces something real or cannot be typo'd/misread as if it did;
- [~] `validate-pointers` (or an equivalent check) catches a declared value
      that has drifted from the target `assay.toml` lane's real `budget`;
      — **deliberately not built**, see the status note: option (b) was
      rejected, so there is no declared value left to drift.
- [ ] Existing dstdns lanes with a stale `pins.assay.budget` (`sql-mutation`
      `90m` vs real `120m`; likely others — not exhaustively swept from this
      report) get a follow-up cleanup pass once the mechanism is fixed here.
      — **dstdns-side**, and now forced rather than optional: the key
      refuses at load from rev 34, so dstdns must delete it before upgrading
      (controller notifies dstdns-23 at release).

### Status — FIXED 2026-09-02 (rev 34, SPEC `R-08a`), BREAKING

Option **(a) refuse**, per ruling RW-7 of the "resumable, observable gate"
wave. Option (b) — rename to `budget_hint` + a `validate-pointers` drift
check — was rejected on the record: the cross-check would be a SECOND
reading of an assay-owned fact, which `R-35` already forbids for the
comparison base, and a decorative key is still a key every reviewer has to
learn to ignore.

`[lanes.<name>.pins.<pin>]` now validates its keys at all: `sha256` and
`version`, nothing else. `budget` gets its own message rather than the
generic unknown-key one, because the person reading it needs to be told
where the value they meant actually lives:

```
<file> [lanes.sql-mutation].pins.assay: pin 'assay' declares 'budget' —
run-gate never enforced it; the lane's budget lives in the consumer's
assay.toml [lanes.cw2b_schema] (delete this key; the lane-level run-gate
'budget' stays advisory)
```

The generic unknown-key refusal is the durable half of the fix: a pin table
that accepted anything is HOW `budget` came to live there. Four tests in
`TestPinKeysAreValidated`, including one that pins the surviving
lookalike — a real lane-level `budget` still loads and stays advisory.

No vbpub-estate `run-gate.toml` declares the key (swept 2026-09-02, all
eleven configs parsed).

**Amended 2026-09-02 after adversarial review round 1 (B1, ruling RW-13).**
The first consumer-impact sweep was a text `grep`, which cannot tell a
lane-level `budget` from one inside a pin table — the exact nesting confusion
this item is about. PARSED with the rev-34 loader over every dstdns lane:

- **18 of 35 lanes as measured on 2026-09-03** refuse at load, not 2:
  `assay-dlq`, `assay`, `sql-mutation`, `assay-p129-enumeration-cursor`,
  `worker-execution-admission`,
  `worker-execution-admission-r2-{compare,boolop,flips,falsy}`,
  `assay-p169-op-override-projection`,
  `assay-p169-op-override-projection-r2-{compare,boolop,falsy}`,
  `assay-p166-result-dedup`,
  `assay-p166-result-dedup-r2-{compare,boolop,flips,falsy}`. It was 13 of 29
  on 2026-09-02 (dstdns merged the `assay-p166-result-dedup` family in
  between). **Re-measured, not trusted** — the command lives in CHANGES
  `[Unreleased]` beside this entry (RW-30): a hard-coded count of a peer
  repo's config cannot stay true between a review and a merge.
- The migration is **two rounds**: the `budget` refusal fires first and masks
  every other misplaced key in the same table. Four of those lanes
  (`assay-dlq`, `assay`, `sql-mutation`, `assay-p129-enumeration-cursor`)
  then refuse again on `clean_tree = false`, which sits in the same
  misplaced position.
- **A misplaced key that is itself a legal LANE key is now named as one**, so
  the fix does not merely rename its own defect class: `'clean_tree' is a
  lane key; it belongs one level up in [lanes.<n>], where it is load-bearing
  — move it, do not delete it (under a pin table it has never done anything,
  so the lane has been running with the default instead)`. `budget` is
  excluded from that clause and keeps its own message: it is the one
  misplaced key whose remedy really is deletion. Three further tests in
  `TestPinKeysAreValidated` cover the new clause, the plural form and
  `budget`'s precedence over it.
- **Found in passing, and it is dstdns's to file:** those four lanes'
  `clean_tree = false` has been inert since it was written — they have been
  running with `clean_tree = true`.

## RG-33 — `sql-mutation`-style assay mutation lanes never pass `--resume`, so a budget-exceeded retry re-tests everything from scratch

### What's wrong

`assay run` supports `--resume` (persists completed mutation candidates
under `.assay/mutation-state/`, keyed by a deterministic id derived from the
mutated file's path, exact source bytes, mutated byte span, replacement
bytes, and operator — CONSUMERS.md §"Resume and shard a long mutation
lane"). A real source change produces a different id, so `--resume` never
masks a genuine change; it silently re-executes whatever no longer matches.

`run-gate` never passes `--resume` (or `--progress`) when invoking an
assay-kind mutation lane. Confirmed live on dstdns's `sql-mutation` lane
(2026-09-02, retry r3): the actual docker exec argv was `python3
tools/assay/assay-4.0.0.pyz run cw2b_schema --file assay.toml
--verdict-json .assay/verdict-cw2b_schema.json` — no `--resume` anywhere.
That attempt ran its full 120-minute budget, hit `budget_exceeded` on
172 mutants of the FIRST of 4 target files, and ended
`ERROR`/`EXEC_FAILED`. Checking the worktree's `.assay/` directory:
`mutation-state/` does not exist at all, confirming `--resume` has never
been used on this lane — every one of that lane's retries so far has
started file 1 over from mutant #1.

### Why it matters

A mutation lane whose budget is already tight (raised 90m→120m once
already for exactly this reason, per the target `assay.toml`'s own history)
throws away a full budget window's worth of real progress on every retry
that doesn't finish in time — the exact scenario `--resume` exists to
avoid. On a host under any contention (the discovery context here: a
shared dev/test host also running a production workload, CPU-starved per
`/proc/pressure/cpu`), a lane that structurally cannot finish in one
budget window can never finish at all under the current wiring, no matter
how many times it's retried.

### Proposed fix

Have `run-gate` pass `--resume` unconditionally for every `kind = "assay"`
lane invocation whose target declares an `R2` (mutation) rigor — it is
safe by construction (resume never trusts a record whose source no longer
matches) and there is no real scenario where re-testing already-verified
mutants from scratch is the desired behavior. Optionally also wire
`--progress <path-outside-the-worktree>` for observability, per
CONSUMERS.md's own guidance to keep it off the tracked/judged tree.

### Acceptance

- [ ] A `kind = "assay"` lane with `R2` in its target's `declared_rigor`
      gets `--resume` in its constructed argv, verified via the actual
      docker exec command line, not just the TOML declaration;
- [ ] A controlled two-attempt test (first attempt killed/budget-capped
      mid-sweep, second attempt re-run against the same commit) shows the
      second attempt's candidate count for already-completed mutants come
      back from `.assay/mutation-state/` rather than re-executing;
- [ ] A genuine source change between attempts (one target file edited)
      still re-executes every candidate touching that file — resume must
      never mask a real regression.

### Source

`dstdns` P165 (`nyxloom-trove/decisions.md` D-318/D-319), discovered while
investigating why its `sql-mutation` retry needed a full budget window
without finishing even one of its four target files.

### Status — FIXED 2026-09-02 (rev 33, SPEC `R-38`)

Operator directive the same day (vbpub session): "all assay lanes make use of
`resume` and `progress`". Landed as `build_assay_inner` appending `--resume
--progress .assay/progress-<assay_lane>.jsonl` to EVERY assay-kind
invocation — unconditionally rather than rigor-gated, because assay ignores
both on a lane without R2 (its `--progress` help says so, and resume state
is only touched by the mutation sweep), so the proposal's "whose target
declares R2" condition would have been a second reading of an assay-owned
fact for no behavioural gain. Acceptance: (1) DONE — five tests in
`TestResumeAndProgressAlways`, including the executed argv on the host
runner (RG-28's echo judge) and the dry-run docker argv line; (2) and (3)
are assay's contract, not run-gate's, and are proven in assay's own suite
(`tests/test_mutation_resume_sharding.py`,
`tests/test_mutation_progress_budget_plan.py`; the candidate id folds in the
file's exact bytes, so an edited file re-executes every candidate touching
it) — run-gate's suite has no R2 lane and a two-attempt R2 run here would be
a copy of that suite. Judge floor: `--resume` is assay 2.4.0, `--progress`
2.4.1; a pin declaring an older `version` now refuses by name at argv
construction (cmru was the only estate consumer below it, at 2.3.0 —
re-pinned in the same package). Not fixed on the assay side: assay's OWN
gate (`assay/tools/tester-unified-gate.sh`) invokes `assay run` directly,
not through run-gate — routed to the running assay wave to mirror.

## RG-34 — `schema` lane's argv doesn't template `{worktree}` into its own script path, breaking any Mode-B worktree with a dedicated (non-shared) test-runner container

### What's wrong

`run-gate.toml`'s `[lanes.schema]`:

```toml
argv = ["scripts/schema-gate.sh", "{worktree}"]
```

Only the ARGUMENT is templated with `{worktree}`; the script path itself
(`scripts/schema-gate.sh`) is a bare relative string, resolved against
whatever `--workdir` the docker exec uses. The sibling `p128-schema-lineage`
lane gets this right: `argv = ["bash", "{worktree}/scripts/p128-assay-schema.sh"]`.

For MAIN's shared `test-runner` container this is invisible: it bind-mounts
the WHOLE host repo root at `<checkout>`
(`docker inspect`: `<home>/.../dstdns -> <checkout>`), so
`--workdir <checkout>` + bare `scripts/schema-gate.sh` happens to
resolve correctly regardless of which worktree's tests are actually being
judged. A Mode-B instance's own DEDICATED test-runner container (one per
worktree, not the shared one) mounts only that worktree's subtree, remapped
to the SAME container path: `docker inspect` on
`p152-...-test-runner` shows `<home>/.../dstdns/.worktrees/p152-... ->
<worktree>` — nothing is mounted at bare
`<checkout>` in that container at all. `scripts/schema-gate.sh`
relative to `--workdir <checkout>` then resolves to a path that
genuinely doesn't exist in that container's filesystem, even though the
identical file exists both on the host and inside the container under its
real mount point. Confirmed live 2026-09-02: `run-gate gate --worktree
.../p152-real-fault-harness-restart-matrix` failed immediately —
`bash: line 1: scripts/schema-gate.sh: No such file or directory`,
`lane 'schema' exit 127`, `lane 'gate' exit 127` — while
`docker exec p152-...-test-runner sh -c 'ls scripts/schema-gate.sh'`
(relative to the container's own default cwd, which IS its worktree root)
finds the same file without issue.

### Why now, not always

This traces to TODAY's retirement of `./scripts/testing-exec.sh`
(dstdns `CLAUDE.md`, 2026-09-02): the old Mode-B gate path ran
`testing-exec.sh` FROM INSIDE the worktree with the worktree's own `ciu.env`
sourced (GUIDE.md §3.4, "VALIDATED 2026-07-16"), so a bare relative script
path always resolved correctly by construction — cwd itself was already the
worktree root. The direct `run-gate <lane> --worktree` replacement path
never carried that same-cwd guarantee forward for lanes whose argv wasn't
already `{worktree}`-prefixed on the script path.

### Impact

Total, silent-until-hit: the `schema` lane (and therefore the composite
`gate` lane, which runs it) cannot pass against ANY Mode-B worktree with its
own dedicated test-runner container, ever — not flaky, not budget-related,
100% reproducible. Confirmed on `dstdns` P152.

### Proposed fix

Template `{worktree}` into the script-path element of `[lanes.schema]`'s
argv too, matching `p128-schema-lineage`'s already-correct pattern:
`argv = ["{worktree}/scripts/schema-gate.sh", "{worktree}"]`. More
generally: audit every `kind = "command"` lane's argv for the same
class of defect (a relative script path NOT prefixed with `{worktree}`,
relying on `--workdir` alone) — `schema` was found only because P152
happened to be the first Mode-B package to exercise the composite `gate`
lane's schema sub-lane against a dedicated container since
`testing-exec.sh`'s retirement today.

### Acceptance

- [x] `[lanes.schema]`'s argv resolves correctly against a worktree whose
      test-runner container mounts only that worktree's own subtree (not
      the full repo root) — verified via a real Mode-B dedicated-container
      run, not just main's shared-container case;
      — **dstdns-side**: the argv lives in dstdns's `run-gate.toml`, and
      run-gate deliberately does not rewrite a consumer's declared command.
      **Done at `dstdns@65582354`** (the P152 merge): that lane now reads
      `argv = ["{worktree}/scripts/schema-gate.sh", "{worktree}"]` with an
      RG-34 comment above it.
      (The one dstdns lane that still trips the new WARN,
      `[lanes.scale-admission]`, is NOT a box here — see the close note
      below, RW-26.)
- [x] Every other `kind = "command"` lane's argv is swept for the same
      unprefixed-script-path pattern — for the vbpub estate, and by
      `doctor` from now on for every consumer;
- [x] A regression test (or `doctor`/`validate-pointers`-style static check)
      catches a lane argv whose first element lacks `{worktree}` when its
      environment is `test-runner` and it takes a `--worktree` argument.

### Status — FIXED 2026-09-02 (rev 34, SPEC `R-30b`) — run-gate's half

Ruling RW-8: **`doctor` warns; run-gate does not rewrite argv.** The argv fix
itself is the consumer's (dstdns P152), and it is one edit; a tool that
silently rewrote a declared command would be a worse defect than the one it
patched. A refusal was rejected too: the same argv is CORRECT under a
full-repo mount, and which mount a lane gets is not visible to run-gate
statically — a check that broke working consumers to prevent a hazard that
may not apply to them would be switched off, and then it protects nothing
(`R-30a`'s own reasoning).

`doctor` now emits ONE `[WARN]` per `kind = "command"` lane on a NON-host
environment whose `argv[0]` is a relative path containing `/` and not
starting with `{worktree}`:

```
run-gate: doctor: [WARN] lane 'scale-admission' argv[0] (RG-34): 'scripts/schema-gate.sh'
is a RELATIVE path, resolved against the container's --workdir instead of the
judged tree — declare it '{worktree}/scripts/schema-gate.sh'. A container that
mounts ONLY the judged worktree (a Mode-B instance's own runner, not the
shared one) has nothing at the bare repo root --workdir names, so this argv
dies there with 'No such file or directory' while working under a full-repo
mount. A warning, not a refusal: which mount the lane gets is not visible to
run-gate statically
```

It reads the DECLARATION only, so it still answers for a lane whose
environment failed to resolve, and with at least one container command lane
and nothing to flag it records one `[OK]` so a reader can tell it ran.
Doctor's exit code is unchanged by it. Six tests in
`TestDoctorNamesUnprefixedScriptPaths`, including the three shapes that must
NOT warn (`{worktree}`-anchored, absolute, bare command name) and the two
lane kinds outside the check (host lanes, whose cwd is the effective project
dir; assay lanes, which have no argv of their own).

**Estate sweep, 2026-09-02** (`tomllib` over every `*/run-gate.toml` in
vbpub, not `grep`): no vbpub lane trips the check.

**Which dstdns lane still trips it (corrected, review round 1 S7).** The
lane this item was FILED from — `[lanes.schema]` — was fixed in the P152
merge itself (`dstdns@65582354`) and now reads
`argv = ["{worktree}/scripts/schema-gate.sh", "{worktree}"]`. Parsing every
dstdns lane with `tomllib` (2026-09-02, re-run 2026-09-03) gives exactly one
hit, and it is a different lane:

```
RG34-FLAG scale-admission scripts/schema-gate.sh | env test-runner
```

(`<checkout>/run-gate.toml:81`, `argv = ["scripts/schema-gate.sh",
"{worktree}", "tests/schema/test_scale_admission.py"]`.) The notification to
dstdns names that lane. RG-34 therefore lands with a LIVE consumer hit
rather than an already-fixed one — the transcript above is written for
`scale-admission` accordingly.

**CLOSED as FIXED, 2026-09-03 (RW-26).** run-gate's half is the `doctor`
WARN and it is shipped; that is the whole of what this item can deliver. The
`scale-admission` hit is a fact for the **dstdns notification** and a dstdns
filing, not an acceptance box in run-gate's backlog: the argv lives in
dstdns's `run-gate.toml`, run-gate deliberately never rewrites a consumer's
declared command, and a box run-gate can never tick makes a closed item read
as open forever. Re-measured 2026-09-03 with `tomllib` over every dstdns
lane: still exactly ONE hit, still `scale-admission`.

### Source

`dstdns` P152 (`nyxloom-trove/decisions.md` D-319), discovered live while
finishing P152's own composite gate run under the operator's single-stack
host-contention directive.

### Second independent reproduction, BROADER consequence (dstdns P156, 2026-09-02)

Same root fact (a Mode-B worktree's own dedicated test-runner container
mounts ONLY that worktree's subtree, never the main checkout's `.git`), a
DIFFERENT and wider-reaching symptom than the schema-lane argv bug above:
running `run-gate test-runner --worktree <p156 worktree>` (the disclosed
RG-24 `docker exec` workaround, since run-gate's own container resolution
still targets the MAIN landscape per RG-24, still open) surfaced 12 failed
+ 14 errors across FIVE unrelated files, ALL tracing to the identical cause
— a bare `subprocess.run(["git", ...], cwd=REPO_ROOT, ...)` where
`REPO_ROOT` is `Path(__file__).resolve().parents[N]` (correctly resolving
to the worktree checkout itself, NOT the P152 script-path bug) but that
worktree's `.git` FILE names a `gitdir:` target
(`<checkout>/.git/worktrees/<name>`) unreachable from inside the
container:
```
fatal: not a git repository: <checkout>/.git/worktrees/p156-scale-admission-live-bounds
```
Files hit: `tests/config/test_lane_membership_census.py` (2 tests, `git
ls-files`), `tests/config/test_workflow_stream_sources_agree.py` (all 14
nodes error, `git ls-files '*.toml' '*.j2'`), `tests/config/
test_doc_hygiene.py` (2 tests), `tests/config/
test_legacy_config_system_is_gone.py` (6 tests), `tests/config/
test_service_identity_inline.py` (2 tests, `git show <rev>:<path>`).
Confirmed as environmental, not a P156 regression, via the discriminating
test the acceptance criteria above already call for: the SAME 26 test
nodes, run unchanged against `main`'s shared Mode-A test-runner (full repo
root mounted, real `.git`), all PASS. Zero of these five files are P152's
`schema-gate.sh`, so this is proof the mount gap is not scoped to one
script — it is ANY in-container `git` subprocess call, repo-wide, and this
backlog's own SPEC.md `R-23` claim ("run-gate's OWN container lanes are
unaffected, because R-23 dual-mounts the REPO root") does not hold for this
call path: R-23 only fires when run-gate itself constructs the container's
mounts, and RG-24's disclosed Mode-B `docker exec` workaround never goes
through that construction — it execs into a container ciu already deployed
with its own (single-mount) compose definition.

**Where the real fix belongs, most likely NOT here:** the test-runner
container's mount set is a dstdns-owned artifact
(`tools/test-runner/ciu.compose.yml.j2`), not something run-gate
constructs for the RG-24 exec path — so the durable fix is almost
certainly a second, read-only bind mount of the main checkout's `.git`
into every Mode-B dedicated test-runner (git worktrees are DESIGNED to
share one object database this way; it would not compromise per-worktree
file isolation). Filed here rather than only as a dstdns-local note because
this entry is where the mount-scope fact already lives, and because R-23's
"container lanes are unaffected" claim in SPEC.md needs a caveat for the
RG-24 exec-into-existing-container path specifically, independent of
whichever repo lands the compose-mount fix. dstdns-local workaround applied
in the interim, scoped to exactly one already-in-scope file (`test_
lane_membership_census.py`): a cheap `git rev-parse --git-dir` liveness
probe, `pytest.mark.skipif` on the one test needing `git ls-files`, honest
`reason=` naming this exact gap — mirroring `test_run_gate_pointer_linkage.
py`'s own "skip, don't fail, when the environment genuinely can't" pattern.
The other four files were left unfixed (out of P156's own scope; this
finding is the report of that decision, not a claim they were repaired).

## RG-35 — a lane's container outlives a dead run-gate client, but nothing re-attaches; a restart starts a duplicate

**Filed 2026-09-02 (vbpub controller session), from the operator's ask to make
dstdns's "progress artifact + re-attachable runs + unbounded budget" pattern
the default for assay/run-gate too. This is the re-attach leg.**

### What's wrong

`run_container_lane` does `docker run -d --name <lane-pid-ts>` →
`docker logs -f` → `docker wait` → `docker rm -f` in a `finally`
(`run-gate.py:2500-2554`). When the CLIENT dies — SIGKILL, a devcontainer
restart, a harness that reaps a background command (measured the same day:
the Claude harness killed a detached-by-mistake `cmru release` after 33 s
and its inner gate container ran to completion unobserved) — the container
keeps running and the judge still writes `.assay/verdict-<lane>.json` into
the bind-mounted worktree, but nobody collects the exit status, no evidence
is captured (RG-12), no history record is written (RG-27), and the next
invocation of the same lane on the same worktree starts a SECOND container
— the one-gate-at-a-time rule broken by the tool itself, on a host that
shares 8 cores with a production game server (load 85 that afternoon).

### Proposed fix

- On a successful `docker run -d`, write `.run-gate/inflight/<lane>.json`
  (git-ignored, R-36's store discipline): container name and id,
  `started_at`, judged commit, worktree, verdict path, progress path.
- On invocation, if an inflight record names a container that still
  EXISTS: re-attach — `docker logs -f --since <recorded>` + `docker wait` —
  instead of starting one, disclosed as
  `run-gate: re-attached to <name> (started <t>, <elapsed> ago)`; if it has
  already exited: collect exit code, logs (evidence on failure) and the
  verdict, finish the run exactly as an attached one would, then remove the
  container. `--fresh` forces a new run (removes the old container first,
  disclosed by name). The record is cleared in the same `finally` that
  removes the container.
- RG-27 history records a re-attached run once, with the real duration from
  `started_at`.

### Acceptance

- [x] kill -9 the client mid-lane (fake docker AND one live probe — the
      live one is recorded in the wave REPORT): the container finishes; a
      second invocation prints the re-attach line, yields the container's
      real exit code, records history once, and starts NO second container;
- [x] an inflight record whose container is gone (host reboot) is reported
      and cleared, never silently ignored;
- [x] `--dry-run` discloses an existing inflight record.

### Status — FIXED 2026-09-02 (rev 34, SPEC `R-39`)

Landed under the "resumable, observable gate" wave (RW-1..RW-3 of
`<checkout>/run-gate-project/nyxloom-trove/WAVE-PROMPT-2026-09-02-resumable-gate.md`
— the MAIN checkout's, not this branch's, whose `nyxloom-trove/` holds
`reports/` only (review round 1 N5); decision D4 of the
post-v10 plan — automatic re-attach with `--fresh` as the escape, not an
`--attach` flag).

**Red proof (the controlled wrong implementation was the shipped rev 33).**
`TestReattachAcrossADeadClient` drives a real client to its death against a
STATEFUL fake docker (`fake_docker_stateful`: `run -d` creates a container,
`inspect` answers from it or exits 1 like `No such object`, `wait` returns
the recorded code, `rm -f` destroys it, a `.hang` marker makes `logs -f`
block). Against rev 33 (measured on a detached worktree at `f6d3a858`):

```
AssertionError: a SECOND container was started for a lane that already had
one running: [… '--name', 'run-gate-repo-suite-1779582-1788385365' …],
             [… '--name', 'run-gate-repo-suite-1779695-1788385369' …]
assert 2 == 1
```

Same test post-fix: one `docker run`, `run-gate: re-attached to
run-gate-repo-suite-…`, exit 0, container removed, record cleared.

**What landed.** `.run-gate/inflight/<lane>.json` written on a successful
`docker run -d` (R-39a); `resolve_inflight()` taking the five-way decision
before anything is built (R-39b: re-attach / collect / report-lost-and-run /
refuse on a commit mismatch / `--fresh`); `await_container()` as the single
finish shared by all three arrival paths (R-39c); `--fresh` refused by name
on host lanes, exec lanes and every verb (R-39d). History records such a run
once, with the duration from the container's own start (RW-3).

**Live acceptance probe** (a fake-docker argv proves construction, not
acceptance — AGENTS.md): one real `tester-unified:local` run, client killed
mid-lane, second invocation re-attaches. Run under the host's
one-container-at-a-time rule; transcript in
`nyxloom-trove/reports/run-gate-WAVE-RESUMABLE-REPORT.md`.

## RG-36 — liveness judged from the progress file, not from a guessed wall budget: `stall_timeout` and ETA disclosure for assay lanes

**Filed 2026-09-02, same ask as RG-35; this is the "unbounded budget by
convention" leg.**

### What's wrong

`budget` is advisory in run-gate (`run-gate.py:2519`, printed, never
enforced) and a hard lane-wide bound in assay (`LANE_TIMEOUT`). The only way
to bound a long mutation lane today is to guess a TOTAL number: dstdns raised
`sql-mutation` from 90m to 120m once and it still could not finish a
budget window (RG-33's transcript). Since rev 33 every assay lane writes
`.assay/progress-<lane>.jsonl` — per-candidate events carrying
`candidate_index` / `candidate_total` — so health can be judged from
progress instead: rate, ETA, and stall.

### Proposed fix

- While the container runs, tail the progress file and print
  `run-gate: progress <lane>: candidate 37/172, 1.9/min, ETA 71m` at a fixed
  interval (disclosure only, R-05). No progress file (an R0/R1 lane, or a
  judge that writes none) is disclosed once and never treated as a fault.
- Optional lane key `stall_timeout = "15m"`: the lane is stopped (`docker rm
  -f`, evidence saved, exit 3 naming the stall and the last event seen) only
  when the container is still running AND no event has been appended for
  that long — never on total elapsed time. `budget` stays advisory; the
  documented shape for a mutation lane becomes a generous assay `budget` +
  `judge.mutation.budget_per_candidate` + run-gate `stall_timeout`.
- Dependency: assay's events carry no timestamp today (`_progress_event`,
  `mutation.py:755`), so ETA uses run-gate's own clock from the first event
  it observed and stall uses the file's mtime — coarse but measured; assay
  B065 (per-event `emitted_at` / `elapsed_s`) makes both exact.

### Acceptance

- [x] a progress file advancing under a fake judge produces the ETA line
      with the right arithmetic; a frozen file + running container trips
      the stall at the configured time with evidence saved and exit 3;
- [x] no `stall_timeout` declared → behaviour unchanged;
- [x] an R0/R1 lane (no events) never stalls and says why, once.

### Status — FIXED 2026-09-02 (rev 34, SPEC `R-40`) — the COARSE half

Rulings RW-4/RW-5/RW-6. The "exact timing" half waits on assay **B065**
(per-event `emitted_at`/`elapsed_s`) and is E-3 of the post-v10 plan; the
code here already PREFERS an event's `elapsed_s` where one exists, so B065
makes the same implementation exact without a rewrite.

**Disclosure (`R-40a`/`R-40b`).** While an assay lane's container runs, the
file R-38 already asks for is read every `PROGRESS_POLL_SECONDS = 30` (a
module constant with its reason: 30 s judges a 15-minute `stall_timeout` to
within 3% and costs a 4-hour lane 480 `stat()`s) and, when something changed,
one line is printed:

```
run-gate: progress sql-mutation: candidate 29/172, 1.9/min, ETA 75m
```

The FIRST observation prints the count alone — one event and no clock in the
file is a baseline, not a measurement, and inventing a rate there would be
the guess this replaces. No file, a header-only file (R0/R1), or a torn last
line yields `progress <lane>: no candidate events (not an R2 lane, or the
judge writes none)` exactly ONCE, and is healthy.

**`stall_timeout` (`R-40c`).** Optional lane key, the `budget` grammar,
assay lanes only. The lane is stopped only when the container is STILL
RUNNING and the file has not advanced for that long — and "still running" is
structural, not asserted: the check runs only inside the poll of a `docker
logs -f` that has not returned. Stop = `docker rm -f`, evidence saved, exit
3:

```
run-gate: lane 'mutation' STALLED: the container is still RUNNING but
progress-cw2b_schema.jsonl has not advanced for 900s (stall_timeout 900s);
last event seen: candidate 37/172. The container was removed; container logs
preserved at <run-gate-state>/run-gate-....log
```

Never on total elapsed time — `budget` stays advisory, its print unchanged,
and the two are disclosed side by side saying which is which. Declared on a
`kind = "command"` lane the key is REFUSED at load: it could never do
anything there, which is exactly RG-32's defect one key over.

**Correction, 2026-10-04 (rev 49, RG-63):** the historical proposal above
predates enforcement. `budget` is now a hard wall-clock limit. Its clock
starts after admission and runner locks are acquired, so queue wait does not
consume execution time; `stall_timeout` remains the separate silence bound.

**Tests** (22): `TestProgressWatch` drives the arithmetic and the silence
rule on a substituted clock (rate from run-gate's clock, rate from a
B065-shaped `elapsed_s`, no-change prints nothing, no-events disclosed once,
header-only, torn line, stall at exactly the configured age, movement resets
the stall clock, no `stall_timeout` = disclosure only, absent total = no
ETA); `TestStallTimeoutLaneKey` the validation and the two disclosures;
`TestStallEndToEnd` the real container loop through `main()` — a frozen file
under a blocking `docker logs -f` exits 3 with the container removed and the
inflight record cleared, and a file a thread keeps advancing never stalls.

## RG-38 — resume state does not survive an ephemeral worktree (cmru release worktrees, Mode-B worktrees)

**Filed 2026-09-02, same ask; this is the durability half of the resume leg.**

### What's wrong

assay writes `.assay/mutation-state/<candidate-id>.json` under the JUDGED
project root (`mutation.py:797-806`). With a persistent worktree (dstdns's
main checkout) retries now resume (rev 33). cmru's release transaction and
dstdns's Mode-B instances create a FRESH worktree per run, so a retried
release or Mode-B mutation lane starts from mutant #1 despite `--resume`.
Candidate ids fold in the file's exact bytes, span, replacement and
operator, so state is safe to share across worktrees and commits by
construction: a record either matches the candidate exactly or is ignored.

### Proposed fix

Bind-mount a per-repo durable directory (`<repo>/.run-gate/assay-state/
<project>/`, git-ignored) at the container path assay writes to. That needs
assay to accept a state location (`--state-dir`, assay **B066**) because the
path is derived from `project_root` today; until B066 ships, a disclosed
copy-in / copy-out of `.assay/mutation-state/` around the lane is the
fallback. Once B007 (multi-target canary) and F015 (R4) land, the same
directory holds their per-target / per-attempt records.

### Acceptance

- [ ] two invocations on two DIFFERENT worktrees of the same commit: the
      second's progress file shows `event: resume` with `resumed_total > 0`;
- [ ] a source edit between them re-executes every candidate touching the
      edited file (resume must never mask a change — RG-33's third item,
      inherited).

### Source (RG-35, RG-36, RG-38)

Operator, 2026-09-02, after dstdns's own drive()/drive_corpus() fix (progress
JSONL a caller polls; run ids persisted and re-attached; an unbounded budget
once health comes from the progress file): "can we make this a default
pattern/best practice to be used with assay/run-gate as well?" The three
legs map onto RG-35 (re-attach), RG-36 (progress-judged liveness) and
RG-38 + assay B065/B066/B067 (durable resume state, timestamped events,
per-unit bounds). R0/R1 lanes are one command each and cannot resume below
that grain by construction; canary (R3) and red-first (R4) have mutation's
per-unit shape and get the same mechanism through assay B064/B066.

### Note (dstdns controller, 2026-09-08) — the blocking dependency has shipped, this is now buildable

Assay **B066 (`--state-dir PATH`) shipped in assay-v5.2.0** (2026-09-08,
`CHANGES.md` "`--state-dir PATH`: resume state that outlives its
worktree"): the store's ROOT is now the consumer's choice (default
unchanged, byte-for-byte), the record's NAME still folds the source
file's exact bytes/span/replacement/operator (so a shared store is safe
by construction, exactly as this entry's own "Proposed fix" already
assumed), and a `--state-dir` inside the judged tree that git can see is
refused before any work (never a silent `DIRTY_TREE` surprise on the
NEXT run). Confirmed this session that run-gate's own mutation-lane argv
construction (`run-gate.py`'s RG-33 site, `run_argv = [..., "run", ...,
"--resume", "--progress", progress]`) still does NOT pass `--state-dir` —
`.assay/` under the judged worktree remains the hardcoded root, so this
entry's actual defect is unchanged and still live. The dependency this
entry was explicitly waiting on is the only thing that changed: nothing
upstream blocks implementing the proposed fix (bind-mount a per-repo
durable directory + pass `--state-dir` in the same argv construction)
anymore. Flagged for priority — dstdns has hit the exact symptom this
entry describes multiple times (`sql-mutation`, three retries, state
never written, cited above) and would adopt the fix immediately once it
ships.

### Resolution — FIXED 2026-09-08 (run-gate-P05)

`build_assay_inner` now takes `repo: Path` (threaded through all three
runners — `run_container_lane`, `run_exec_lane`, `run_bare_host_lane` — the
last of which did not carry `repo` at all before this, added here) and
unconditionally appends `--state-dir <repo>/.run-gate/assay-state/
<project's path relative to repo>/` to every assay-kind lane's `run` argv,
right after `--progress` and before RG-26's `--request-base`. `mkdir -p`
runs on that directory in the same inner script that already creates
`.assay`. Proven via `TestResumeAndProgressAlways::test_state_dir_is_
created_and_points_outside_the_judged_tree` (builder-level) and
`test_the_executed_judge_receives_both_flags` (real subprocess execution
against a real repo/proj git fixture, asserting the EXACT computed path in
the judge's own echoed argv). Full suite green (638 passed, one
pre-existing unrelated failure — `TestFreshFlagScope::test_a_host_lane_
refuses_it`, reproduces identically on a clean, unmodified checkout, an
environment-dependent docker-pull assumption unrelated to this fix — since
fixed in the same batch, see the RG-43 table note).

**Round-2 adversarial review found three real gaps, all fixed same-batch:**
(1) `ASSAY_FLAG_FLOOR` had not actually been raised to 5.2.0 despite this
note already claiming it was — a pin between 2.4.1 and 5.1.x cleared the
stale floor and failed inside the already-started container instead of at
construction. (2) the state-dir key was a bare `project_dir.name` — two
projects sharing a directory basename could collide on one shared store;
now keyed by the project's full path relative to `repo` via a new
`assay_state_dir()`, which `build_assay_inner` and the extended (now
3-tuple) `assay_artifact_paths()` both call, so the two constructions can
never drift apart. (3) the state directory was absent from RG-10's own
unconditional evidence-disclosure (`print_lane_artifacts`) — `repo`
threaded through it and its two callers (`await_container`,
`follow_container`); every assay-kind lane run now prints `run-gate: state
directory: <path>`. Three new regression tests added; full suite green
again (643 passed); real gate (`./run-gate.py selftest`) green on the
clean committed tree (diff-coverage 100%).

## RG-40 — `coverage_gate.py` reports misleading uncovered lines on a dirty tree

**Found 2026-09-02** while implementing the rev-34 wave, twice, each time
costing a full gate round (~70 s of suite plus the investigation).

### What's wrong

`tools/coverage_gate.py` derives the set of changed lines from
`git diff --relative --unified=0 <base> HEAD -- <source>` — **committed**
state — while `coverage.json` describes the file **on disk**. With a clean
tree those agree. With `--allow-dirty` over an uncommitted change they do
not: every line below the working tree's insertions is offset, so the gate
reports lines as uncovered that the suite covered, and (worse, silently)
would report lines as covered that are not.

Measured, same source in both runs, one commit apart:

```
dirty:      diff-coverage FAIL: 175/177 changed executable lines covered (98.9%)
            Uncovered changed lines: run-gate.py: [3070, 3365]
committed:  diff-coverage OK:   153/153 changed executable lines covered (100.0%)
```

`3070` and `3365` are HEAD-side numbers pointing at lines that, in the file
coverage actually measured, are 22 lines further down.

### Why it matters

`--allow-dirty` is the DOCUMENTED way to gate work in progress (every wave
prompt in this estate uses it), and the number it prints in that mode is not
just imprecise — it names specific line numbers to go and test, which is an
instruction to do the wrong thing. The two rounds this cost were both spent
writing tests for lines that were already covered.

### Proposed fix

Either (a) when the judged tree is dirty, diff the WORKING TREE (`git diff
<base>` with no `HEAD`, plus untracked-file handling) so both halves
describe the same bytes; or (b) detect the mismatch (`git status
--porcelain` on the source path) and DISCLOSE it — "diff-coverage measured
against committed state while the tree is dirty; line numbers may not
correspond" — or refuse outright, which is this estate's usual answer to a
number that cannot be trusted (R-04). (a) is the useful one; (b) is the
minimum.

### Acceptance

- [ ] The `selftest` lane run with `--allow-dirty` over an uncommitted change
      reports the SAME uncovered set as the same code reports once committed;
- [ ] Or, if the answer is (b), the run says plainly that its line numbers
      describe the committed tree and the coverage describes the working one.

### Source

run-gate rev 34's own implementation wave
(`nyxloom-trove/reports/run-gate-WAVE-RESUMABLE-LOG.md`, entries E5 and E7).

### Resolution — FIXED 2026-09-08 (run-gate-P05), oracle (a)

`_git_added_lines` now runs `git diff --relative --unified=0 <base_rev> --
<source>` — a single-ref diff, which compares `base_rev` to the WORKING
TREE directly (staged + unstaged), not to committed `HEAD`. On a clean
tree this is byte-identical to the old two-ref form (working tree == HEAD
there); on a dirty one it reports every added line at its real, on-disk
position — the same position coverage.json's own line-number keys already
describe, since coverage.py measures the bytes actually on disk. No
dirty/clean branch to keep in sync. Red-first proven with a real temp-git
-repo regression test (`test_git_added_lines_reports_the_working_trees_
own_line_numbers_dirty`): a committed addition pushed 2 lines by an
uncommitted prepend reproduces the exact reported mismatch (98.9% dirty
vs 100.0% committed) without the fix, and reports the correct line
numbers with it.

## RG-41 — a container `kind = "command"` lane has no liveness signal: judge silence from the LOG STREAM

**Filed 2026-09-02 by controller ruling RW-9**, out of the rev-34 wave's own
decision ask: `stall_timeout` was refused on command lanes, and the refusal
STANDS — but the gap it leaves is real and is this item.

### What's wrong

`R-40c` bounds a lane by SILENCE in `.assay/progress-<assay_lane>.jsonl`.
Only an assay lane writes that file, so `stall_timeout` on a
`kind = "command"` lane could never do anything and is refused at load —
correctly, because an inert key that reads like a real one is exactly
`R-08a`'s defect (RG-32), and run-gate does not guess a second signal it was
never given.

The consequence is that the lane shape MOST likely to hang has no bound at
all. A container command lane is an arbitrary consumer command (a pytest
suite, a schema gate, a conjunction of sub-lanes) running detached on a host
shared with a production workload; the only thing declared about its
duration is `budget`, which run-gate prints and never enforces (`R-15`
disclosure, not a bound). A wedged suite therefore holds a gate container
until a human notices — the failure mode RG-36 was filed to end, still open
for the majority of the estate's lanes.

### Measured evidence

run-gate's own refusal message, rev 34 (`_validate_lane`):

```
<file> [lanes.<n>]: 'stall_timeout' is judged from
.assay/progress-<assay_lane>.jsonl, which only a kind = "assay" lane writes —
a command lane has no progress file and could never stall by this rule; use
the command's own timeout instead (R-40)
```

Scope of the gap, counted with `tomllib` over every `*/run-gate.toml` in
vbpub (2026-09-02): **5 container `kind = "command"` lanes vs 3 container
assay lanes** (plus 9 host lanes, which run in-process and are outside this
question entirely). So `stall_timeout` is available to the minority of the
containerised lanes, and unavailable to the majority — including every
gate-conjunction lane, which is a `kind = "command"` lane by construction
(CONSUMERS "Gate-conjunction lanes") and is the shape nyxloom's daemon
invokes.

### Proposed fix (RW-9)

run-gate ALREADY tails the container's output: `await_container` streams
`docker logs -f` for the whole run. The ARRIVAL TIME of the last line, on
run-gate's own clock, carries exactly the semantics `R-40` gives the
progress file's mtime — a lane that has printed nothing for 15 minutes is
silent in the same sense, and "silence, never total elapsed" is the same
rule. So:

- make `stall_timeout` legal on a container `kind = "command"` lane, judged
  from log-stream silence;
- DISCLOSE the source at start, since the two signals differ in what they
  can miss: `run-gate: stall_timeout 15m (source: progress file)` vs
  `(source: log stream)`. A lane that legitimately prints nothing for long
  stretches (a single silent compile) is the log stream's known blind spot
  and the reason the source must be named, not inferred;
- keep the assay-lane behaviour exactly as `R-40` defines it — the progress
  file stays the better signal where it exists, and an assay lane must not
  silently downgrade to the weaker one;
- the stop, the evidence, the exit code and the message shape are `R-40c`'s
  already: `docker rm -f`, evidence saved, exit 3, naming the stall, the
  last thing seen and the age.

The implementation seam is one line: the poll loop in `await_container`
already runs every `PROGRESS_POLL_SECONDS` and already owns the process
whose output would be timestamped. Reading the stream's arrival times means
`docker logs -f` can no longer inherit run-gate's stdout untouched — that is
the real cost of this item and the reason it is not a footnote to RG-36.

### Acceptance

- [ ] A container command lane declaring `stall_timeout` loads, and its run
      discloses `source: log stream` at start;
- [ ] A lane whose container is running and has printed nothing for the
      declared window is stopped: `docker rm -f`, evidence saved, exit 3,
      naming the age and the last line seen;
- [ ] A lane that keeps printing is never stopped, and its output still
      reaches the operator's terminal unbuffered and in order (the
      pass-through must not regress into a captured-then-replayed stream);
- [ ] An assay lane is unchanged — it still judges from the progress file
      and discloses `source: progress file`, never downgrading to the log
      stream because a file has not appeared yet;
- [ ] **The source-of-signal line is printed on the RE-ATTACH and FOLLOW
      paths too, not only on the fresh one** (controller ruling RW-18, out
      of review round 1's S6). Rev 34's first cut printed `budget` and
      `stall_timeout` on the fresh path alone, so a re-attached lane was
      stopped against a `stall_timeout` its own invocation had never
      mentioned; rev 34 fixes that (`print_lane_bounds`, called from all
      three paths), and this item inherits the rule rather than the defect.
      The `source:` clause belongs on the same line, so adding it to
      `print_lane_bounds` covers every path by construction — a second print
      site is how the two drift apart again.

### Status — FIXED 2026-09-08 (rev 38, run-gate-P06)

Implemented per the proposed fix above, exactly: `_validate_lane`'s
kind-based refusal is gone (`stall_timeout` now validates by the same
duration grammar as `budget`, regardless of `kind`); a new `LogStreamWatch`
class (immediately after `ProgressWatch`) gives a `kind = "command"`
container lane the SAME "silence, never total elapsed" semantics off its
own log stream, timed by line-arrival instead of file-mtime. Constructed
inside `await_container` itself (not by its callers, unlike
`ProgressWatch`/`make_progress_watch`) since it needs the live `Popen`
handle on the `docker logs -f` process — captured (`stdout=PIPE`) only when
a command lane actually declares `stall_timeout`, every other lane keeping
the zero-overhead inherited-stdout path unchanged. A background thread
re-prints each line to run-gate's own stdout as it arrives and records its
arrival time; `LogStreamWatch.join()` drains anything still in flight
before `await_container`'s own status lines print, so the pass-through
never regresses into a captured-then-replayed stream and "lane X exit 0"
cannot outrun the container's own last few lines. `print_lane_bounds`
discloses the source (`progress file` vs `log stream`) on the fresh,
re-attach and follow paths alike, one print site, per the acceptance
criterion above.

Verified: a red-first-proven unit suite for `LogStreamWatch` (arrival
tracking, stall detection with age/last-line, the never-prints-anything
case, ordered live pass-through, `join()` draining, and the pipe-severed
mid-read exception path); end-to-end tests through `main()` against a
dedicated fake-docker log-stream shim (`fake_docker_logstream`, kept
separate from the widely-shared `fake_docker_stateful` so nothing here
could regress RG-35/R-39's own fixture) covering: source disclosure on the
fresh path, a silent lane stopped with evidence/exit 3/last-line, a lane
kept alive by periodic output never stopped with its lines proven to print
live and in order, and source disclosure on the re-attach and follow paths.
100% diff-coverage on the real `selftest` gate; full suite green (657
passed).

Adversarial review (round 1, folded into this SAME unreleased rev) found a
real bug in the above and fixed it here: **the re-attach case was not
actually correct.** `LogStreamWatch` timed every line's arrival by its OWN
clock, which is right for a FRESH lane but wrong for a re-attach — `docker
logs -f` REPLAYS a hung container's entire backlog in a burst, so a lane
that has been silent for hours arrived at the watch within milliseconds of
construction and read as `age ≈ 0`, silently granting a fresh full stall
window to the exact case `stall_timeout` exists to catch (CONFIRMED by
direct reproduction). Fixed the same way `ProgressWatch` already fixed its
own analogous re-attach gap (RW-27, review round 2 G1): `await_container`
now invokes `docker logs -f --timestamps` for a watched command lane, and
`LogStreamWatch` reads each line's own RFC3339Nano stamp (parsed via the
same `parse_docker_timestamp` RW-17 already trusts) and translates it into
the watch's own clock domain via the IDENTICAL arithmetic `ProgressWatch`
uses for a file's mtime — the timestamp prefix is stripped before the line
is re-printed, so the pass-through stays byte-identical to a lane with no
`stall_timeout`. Two secondary findings from the same round also fixed:
`LogStreamWatch.join()` now returns whether the drain actually finished,
and `await_container` discloses (WARNING, stderr) rather than silently
proceeds when it did not; and a real read-then-emit race in the NEW
`fake_docker_logstream` test shim (a line appended between a `wc -l` count
and a separate `tail` read could be re-emitted) was fixed by reading the
stream once per check, with the "keeps printing" end-to-end test
strengthened from substring containment to an exact, order-checked line
list so a recurrence would fail loudly rather than pass by accident. A
follower's own lack of independent stall detection was identified as a
real, pre-existing gap RG-41 merely widens exposure to — filed separately
as **RG-46**, not fixed here (see its own entry for why: it is a design
question about follower authority, not a rev-38 oversight).

A confirming round-2 review of the round-1 fix above (folded into this SAME
unreleased rev) found a real bug IN the fix itself, triple-independently
reproduced: `log_watch.join()` was called on the STALL branch, but a
stalled container's pump thread is, BY DEFINITION, still blocked reading a
pipe with nothing more coming (that is what "stalled" means) — nothing
unblocks that read until `finally`'s `proc.terminate()` runs, AFTER the
join call. The bounded `join(timeout=2.0)` therefore timed out on EVERY
single stall, not the rare host-contention case the disclosure was written
for, printing a confusing (and, separately, malformed — a doubled
apostrophe from `{lane_name!r}` already quoting the name before a literal
`'s` was appended) WARNING alongside every genuine STALLED message. Fixed
by moving the drain+disclosure to the non-stalled completion branch only,
where the ordering concern it protects against (a trailing container line
racing this function's own status prints) actually exists — the stalled
branch's own message prints to stderr and never races the pump's stdout
lines, so there was nothing to protect there in the first place. A new
assertion (the WARNING text must be ABSENT) was added to the existing
silent-lane stall test, red-first proven against the pre-fix code. Two
further round-2 findings also addressed: `_translate`'s wall-clock-
translation arithmetic was duplicated verbatim from `ProgressWatch`'s own
mtime-seeding line — extracted into a single shared `_seed_from_wall_clock`
helper both watchers now call, so a future correction cannot silently apply
to only one; and a new construction-level test
(`test_the_real_docker_logs_call_requests_timestamps`) pins that the real
`docker logs -f --timestamps` argv is actually issued for a watched command
lane — closing the blind spot where `TestLogStreamWatch`'s direct
`FakeContainerProc` construction would never notice the flag silently
dropped from `await_container`'s own `Popen` call. Two more round-2
findings (recomputing the wall-clock translation on every line rather than
once, like `ProgressWatch`; and `_split` trusting docker's `--timestamps`
prefix without verifying the flag is honored) were considered and
deliberately NOT changed: the per-line recompute is self-correcting against
a wall-clock step between lines (a translate-once design would instead
freeze whatever skew existed at its one seeding moment), and an
unrecognized `--timestamps` flag fails the whole `docker logs` invocation
loudly (Docker CLI flag parsing is strict, not silently ignored) rather
than producing the silent-misparse scenario the finding described.

A round-3 confirming review of the round-2 fix (folded into this SAME
unreleased rev) explicitly ACCEPTED the join()-relocation as correct —
independently reproduced the round-2 bug via mutation testing (reverting
only that hunk reproduces the exact spurious WARNING, doubled apostrophe
included) and confirmed the negative test and the new construction-level
`--timestamps` test are both real, not decorative — and confirmed both
"deliberately not fixed" round-2 items hold up independently. Its own
requested broader sweep surfaced real residual gaps, all addressed here:
(1) the stall branch never joined the pump thread even AFTER `finally`'s
`proc.terminate()`/`proc.wait()` had genuinely unblocked its read, leaving
thread lifecycle unsynchronized with this function's return — sharpest
under IN-PROCESS reuse (this project's own test suite calling `main()`
repeatedly in one interpreter, where a straggler thread can land a line in
the NEXT test's capture). `finally` now joins unconditionally (no
disclosure needed there — by that point the process really is gone).
Proven by tracking the CALL rather than thread liveness afterward: against
this fixture's own fast teardown the thread often finishes on its own
before anything checks, which the reviewer's own empirical check already
found (PLAUSIBLE, not reproduced live) — a call-tracking test is
deterministic where a liveness-diff test is not. (2) `LogStreamWatch._pump`'s
`except (OSError, ValueError): pass` also catches `UnicodeDecodeError` (a
`ValueError` subclass) from `text=True`'s STRICT decoding — a single
non-UTF-8 byte anywhere in a container's real output silently ends the
pump thread, freezing its liveness signal so a perfectly healthy lane
eventually reads as falsely stalled with nothing pointing at the real
cause. Fixed with `errors="replace"` on the `Popen` construction (never
fatal on something the container did, the same discipline
`ProgressWatch`'s torn-line handling already uses); proven against a REAL
subprocess (the `FakeContainerProc` unit tests bypass Python's
text-decoding machinery entirely, since their `stdout` is already an
in-memory string iterator). (3) `join()`'s own docstring now names its
CALLER PRECONDITION explicitly (only safe once the process feeding the
pipe is confirmed no longer producing output) — named for RG-46's own
future follower stall detection, a concrete next caller that cannot copy
`await_container`'s terminate-then-join structure (RW-14 forbids a
follower from `terminate()`ing a container it does not own) and would
otherwise have no way to discover the constraint from the class itself.
Two nits also fixed: a stale `__revision__` comment still claiming the two
watches "are never both armed" (the in-code comment already correctly
qualified this in round 1) now matches; the new construction-level test's
unused `capsys` fixture param (a copy-paste artifact) was removed, and the
stall test's WARNING-absence assertion now checks both stdout and stderr,
not stderr alone. One finding was assessed and left as pre-existing,
out of scope: `_seed_from_wall_clock`'s clamp only guards one direction of
clock skew (source clock ahead of this host) — a pre-existing property of
`ProgressWatch`'s own RW-27 mechanism this round only extracted into a
shared function, not introduced by it, and affecting both watchers
equally; not filed separately given how narrow and pre-existing it is.

A round-4 confirming review of the round-3 fix (folded into this SAME
unreleased rev), scoped tightly to the round-3 diff alone per its own
closing-round framing, ACCEPTED both fixes as correct (confirmed the
`finally`-join placement empirically via the same red-first method used
here, and confirmed `errors="replace"` cannot land a replacement character
inside the parsed timestamp portion in any way that produces a NEW failure
mode — a malformed prefix already falls back to arrival-time, the same
path a stray `U+FFFD` there would take). It found two non-blocking test
gaps and one optional latency note, all closed or triaged here: the new
non-UTF-8 test proved `LogStreamWatch` tolerates bad bytes when correctly
configured but never pinned that `await_container`'s REAL `Popen` call
actually passes `errors="replace"` (confirmed empirically: removing it
from the real call site left the full suite green) — closed with a new
construction-level test tracking the real `subprocess.Popen` call directly
(the same "construction proves construction" philosophy as the
`--timestamps` argv pin, applied to a kwarg `_docker_calls` cannot see),
red-first proven. A second, fresh instance of the exact "unused `capsys`"
copy-paste artifact this same rev's own commit message already claimed to
have cleaned up elsewhere was found and removed. The third finding — the
`finally` block's unconditional join can add ANOTHER bounded wait on the
non-stalled path if the first, disclosed join already failed to fully
drain — was assessed and left as-is: it only adds latency in an already-
disclosed, already-anomalous (real host contention) case, and giving the
thread MORE chance to finish before the function returns is the correct
direction for the concern this round's own fix exists to close.

## RG-44 — `GONE_SIGNALS` matches docker's "gone" stderr case-sensitively; this docker version emits lowercase and the container-truly-gone case is never recognized

### Observed mechanism and reproduction

`run-gate.py:1512` declares:

```python
GONE_SIGNALS = ("No such object", "No such container")
```

checked at `run-gate.py:1609` via `if any(signal in stderr for signal in
GONE_SIGNALS)` — a case-sensitive substring test. On this host's docker
version, `docker inspect <gone-name>` prints:

```
error: no such object: <name>
```

lowercase `no such object`, which never matches either `GONE_SIGNALS`
entry. Reproduced live (nyxloom-P103 post-merge verification,
2026-09-08): a `tester-unified` lane's client process was killed by the
harness's own low-memory guard mid-run (the container itself survived,
`docker run -d`); the operator manually `docker rm -f`'d the finished
container once its verdict had already been recorded. The next invocation
— including with `--fresh`, whose whole purpose is this exact case —
refused with the same message every time:

```
run-gate: docker inspect could not answer for container <name> (exit 1):
error: no such object: <name> — that is not a 'No such object' answer, so
run-gate will not read it as one: the inflight record is untouched and
nothing was recorded. Fix docker and re-run — if the container is still
running, the record can still find it
```

The error text quotes `GONE_SIGNALS[0]` verbatim ("No such object") right
next to the actual stderr it failed to match ("no such object") — the two
strings differ only in the leading letter's case, visible in the message
itself once you diff them character-by-character.

Workaround used: manually deleted the stale
`.run-gate/inflight/tester-unified.json` record (safe here only because
the container's actual verdict had already landed in
`.assay/verdict-tester-unified.json` before the record went stale) and
re-ran clean.

### Why this matters

This is exactly the class of bug RG-35/RG-39's own commit history (rev 34
onward) is full of hardening against: a stale inflight record silently
blocking every future invocation of a lane, on a host that runs ONE gate
container at a time by policy — a single false negative here wedges the
lane indefinitely for every client until someone finds and deletes the
record by hand, which is not something an unattended/automated caller can
safely do (deleting a record for a container that is NOT actually gone
would let two clients run concurrently, the exact hazard R-39e's owner-pid
check exists to prevent).

### Proposed contract

Make the gone-detection resilient to docker's own message casing rather
than depending on an exact string match against one docker version's
wording. Options, not mutually exclusive:
1. Case-fold the comparison (`signal.lower() in stderr.lower()`) — cheapest,
   but still brittle against a docker version that rewords the message
   entirely rather than just re-casing it.
2. Prefer `docker inspect`'s EXIT CODE plus a distinguishing marker docker
   guarantees more stably than its prose (if one exists across supported
   versions) over a hardcoded English string at all.
3. At minimum, log the exact docker CLI version this host reports
   alongside the mismatch, so a future occurrence is diagnosable without
   needing to reproduce the exact stderr by hand.

### Oracles

- A `docker inspect` stderr of `error: no such object: NAME` (this host's
  actual wording, lowercase) is recognized as GONE, not as an ambiguous
  failure — on both the plain re-attach path and `--fresh`.
- A genuinely ambiguous docker failure (daemon unreachable, permission
  denied) is still NOT treated as gone — the fix must not widen the match
  into false positives, which would reintroduce the R-39e concurrent-run
  hazard the strict check exists to prevent.
- Regression coverage should pin the exact docker version(s) this project's
  CI/gate containers actually run, not just assert against a hand-picked
  string literal that happens to satisfy today's code.

### SPEC ownership

`run-gate.py`'s `GONE_SIGNALS`/gone-detection logic (rev 35, RG-35/R-39e's
owner-pid hardening); this project's own `KNOWN_ISSUES_TODO_BACKLOG.md`.

### Provenance

Found during nyxloom-P103's post-merge gate verification, 2026-09-08 — not
nyxloom's own bug, filed here per estate cross-repo convention rather than
worked around locally and forgotten.

### Status — FIXED 2026-09-08 (run-gate-P05)

Case-folded the match: `stderr.lower()` compared against `signal.lower()`
for each of `GONE_SIGNALS`, both directions widened together (a future
docker version emitting either casing still matches; the phrase itself
must still appear, so this widens WHAT casing matches, never what
matches). Red-first proven with `test_a_gone_container_is_recognized_
regardless_of_docker_stderr_casing`, which overrides the shared fake-
docker shim's `inspect` branch with this host's exact reported wording
(`error: no such object: NAME`, lowercase) and asserts the same recovery
path (cleared, reported, lane runs fresh) the existing exact-case test
proves — not merely that the comparison returns true in isolation.
Reproduces the exact bug (wedged, exit 3, record untouched) without the
fix; passes with it.

## RG-45 — a vitest-backed lane can spuriously fail from vitest's own internal RPC heartbeat under host-wide multi-tenant CPU contention, independent of test correctness

### Observed mechanism

vitest 3.2.7's own internal worker/main RPC channel (`birpc`, the same
one every `[vitest-worker]: Timeout calling "..."` message names) has a
hardcoded `DEFAULT_TIMEOUT = 6e4` (60s, `vitest/dist/chunks/index.B521nVV-.js:3`)
with no path through any documented `vitest.config.ts` option for either
pool type — traced `createRuntimeRpc` (`rpc.-pEldfrD.js`) →
`worker.getRpcOptions(ctx)` (`worker.js`) → both `createThreadsRpcOptions`
and `createForksRpcOptions` (`utils.CAioKnHs.js`): neither sets a `timeout`
field, so the 60s default always applies. When a worker's periodic
`onTaskUpdate` progress-report call to the main/orchestrator process isn't
acknowledged within 60s, vitest throws this as an "Unhandled Error" and
`process.exitCode = 1` — **regardless of whether every actual test in the
run passed.** A `dangerouslyIgnoreUnhandledErrors` config option exists but
is a blanket, config-wide suppressor of ALL unhandled errors (including
genuine async application bugs — the same channel that surfaces a real
leaked-promise/re-entrant-callback defect), so a consuming project
disabling it to work around this specific benign case would also blind
itself to real future defects of the same shape.

### Reproduction (dstdns P176, 2026-09-08)

Reproduced 4/4 identical failures in one session against dstdns's
`[lanes.frontend-unit]` (`kind = "command"`, `npm ci && npm run typecheck
&& npx vitest run`) and `[lanes.ui_unit]` (`kind = "assay"`, coverage mode,
`npx --no-install vitest run --coverage`): 1 full `run-gate gate` composite
run + 3 standalone `frontend-unit` retries + 1 standalone `ui_unit`
attempt, **every single one** showing all real tests green (140/140 or
154/154 depending on merge state) with exactly the same 1-2 unhandled
`onTaskUpdate` timeout errors and a non-zero exit. This is not an
occasional flake under current host conditions — it was deterministic
across every attempt made.

Root-caused past the point of "the container's own CPU quota is too low"
(the package's own `vitest.config.ts` already caps `poolOptions.threads.
maxThreads` to match the container's real `cpu.max` cgroup quota — a
genuine, separate, measured improvement, but insufficient alone):

1. Snapshotted `/sys/fs/cgroup/cpu.stat` immediately before/after an
   isolated, failing single-file run (99.25s wall clock): `nr_throttled`
   and `throttled_usec` had **zero delta** — the container was never
   actually throttled by its own quota during this specific failure.
2. `node --cpu-prof`'d the actual test-execution process during a failing
   run: **99.3% of sampled time was `(idle)`** — the process was waiting
   on a pending RPC/timer callback, not CPU-bound computation.
3. Confirmed a concrete, independently-running sibling gate from a
   DIFFERENT repo (this repo's own `tester-unified` lane, via a `cmru
   release` invocation) active via `ps`/`pgrep` during one dstdns failure,
   coincident with a load-average spike to 13.15 on an 8-core host.

### Why run-gate (not vitest, not the consuming project) is the right layer

vitest's own timeout is out of any consumer's reach and unlikely to change
upstream on this project's timeline. The consuming project (dstdns) cannot
fix host-wide CPU oversubscription from inside a single package's
`vitest.config.ts` — it already did everything available to it (matching
its OWN container's thread pool to its OWN cgroup quota). What's missing is
coordination ABOVE the single-container level: RG-39's `acquire_exec_lock()`
already serializes access to the SAME resolved container (same
project/environment), so two lanes racing one container never contaminate
each other — but it has no notion of the SUM of CPU quotas across
DIFFERENT containers (different repos, different `project_name`s) exceeding
the host's real core count. Each container's own quota is individually
correct and individually respected (point 1 above proves this); the
oversubscription happens ACROSS containers, a dimension no single
container's `cpu.max` can see or bound.

### Candidate directions (not prescribing — flagging for judgment)

1. A lane-level "retry on this specific failure signature" policy,
   distinct from RG-33's existing mutation-lane `--resume` (that is a
   mutation-STATE concept; this is a plain process-exit-code retry): detect
   the `[vitest-worker]: Timeout calling` signature in a `kind = "command"`
   or `kind = "assay"` lane's stderr, and — ONLY when every reported test
   count shows 0 failures — offer a single automatic re-run rather than a
   hard fail, disclosed as a retry in the report (never silent).
2. A host-level (not per-repo) coordination primitive above RG-39's
   per-container exec lock: something that tracks the SUM of active gate
   containers' declared CPU quotas against the host's real core count
   across REPOS (dstdns, this repo, groop, nyxloom, ...), and either queues
   or warns before oversubscribing — RG-39's lock key is `resolve_container_
   name()`'s per-project identity, which is exactly the wrong granularity
   for this (it prevents same-container races, not cross-container
   oversubscription).
3. Nothing to fix in `run-gate` itself if the estate's operating model is
   "the operator manages host-wide concurrency by policy, not tooling" (the
   host is documented as intentionally shared, per dstdns's own "Host
   shared with prod game server" / D-338 3-core-per-gate-container cap) —
   in that case this entry's value is purely the disclosure + evidence
   trail for future triage, so a future occurrence is recognized instantly
   rather than re-diagnosed from scratch.

### SPEC ownership

Not yet assigned a SPEC section — this is a genuinely new dimension (cross-
container host CPU oversubscription) that RG-39/R-41 (same-container mutual
exclusion) and RG-36/R-40/RG-41 (assay-lane liveness/stall signals) do not
cover; a maintainer call on whether this belongs in SPEC §9's async-long-
lanes tracking or a new section.

### Provenance

`dstdns` P176 (`nyxloom-trove/reports/dstdns-P176-LOG.md`, entries dated
2026-09-08 "CPU-quota mismatch diagnosed and fixed..." and "First full
composite gate run..."), filed here per the estate cross-repo convention
(findings about a TOOL are filed in the tool's own backlog, never worked
around locally and forgotten).

### Note (dstdns controller, 2026-09-08, 5th reproduction) — reproduces under QUIET load too, weakening the pure heavy-contention framing

Deliberately re-ran the same composite `run-gate gate` at branch head
`ed76cd5b` under confirmed quiet-ish host conditions (load average
2.5–4.4 on this 8-core host, no sibling gate process observed via `ps`)
specifically to test whether the failure clears when contention is low —
it did not. **5th identical reproduction**: `frontend-unit` exit 1,
154/154 real tests passed, exactly 2 unhandled `onTaskUpdate` timeout
errors, same signature as all 4 prior attempts. This is meaningfully
different evidence from the first 4 (all coincident with or shortly after
heavier contention): a load average of ~4/8 with no named competing gate
process is not remotely the 13.15 spike that coincided with the earlier
failures, yet the failure reproduced anyway. Does not refute the
birpc-starvation mechanism outright (a lower-but-nonzero contention floor,
or some other periodic host activity below `ps`'s sampling resolution, is
still consistent with it) but does weaken candidate direction 3's
"nothing to fix, purely an operator-policy question" framing — the trigger
condition looks lower than "another repo's full gate actively running,"
which matters for how each candidate direction is prioritized. dstdns
disposition recorded as `decisions.md` D-404: proceeding to code review
with this gap disclosed rather than blocking on it further, since the
signature is proven independent of application/test correctness across
all 5 attempts.

### Disposition (2026-09-08) — not run-gate's to fix; moved to assay

Traced past the three candidate directions above: the actual defect is
assay's own R0 evaluation (`runner.py`'s `execute_command`, A-073), which
judges the wrapped target command by its raw exit code alone — the same
blind spot reproduces identically whether the lane is `kind = "command"`
(no judgment layer at all) or `kind = "assay"` (`[lanes.ui_unit]`
reproduced the identical failure), confirming this is not a run-gate-layer
gap. run-gate itself needs no change: assay's own exit-code contract
(`Outcome`/`EXIT_CODES`) is untouched by the proposed fix, so run-gate
keeps trusting it exactly as today, and that trust becomes correct once
assay's R0 stops trusting the wrapped target's bare exit code. Design doc:
`vbpub/assay/nyxloom-trove/R0-STRUCTURED-REPORT-DESIGN.md`; tracked as
assay B078. This entry stays OPEN here as the pointer/provenance record,
not because run-gate.py itself needs a fix.

### Status — CLOSED 2026-09-30 (resolved in Assay B078; no run-gate fix)

Assay B078 owns the defect: R0 now accepts a nonzero wrapped-command exit
only when the declared structured report proves the complete test run had no
failures. Its live Vitest `onTaskUpdate` reproduction and report-completeness
oracles are recorded in `assay/nyxloom-trove/reports/assay-WAVE-B078-REPORT.md`.
B078 is merged and included in released `assay-v7.1.1`. run-gate remains a
pass-through for Assay's verdict; it must not retry or suppress the Vitest
signature itself. This closes RG-45 as a run-gate responsibility while
preserving this row as the cross-project provenance pointer. Any later defect
in report parsing or completeness belongs in Assay.

## RG-47 — `run-gate.toml` resolves relative to the invoking process's CWD, not `--worktree`; a stale/diverged config from outside the target worktree silently wins

### Observed mechanism and reproduction

`run-gate <lane> --worktree PATH` scopes the JUDGED tree and the exec
target (which container/worktree the lane actually runs against) to
`PATH` — but it resolves its OWN `run-gate.toml` (lane definitions,
`[lanes.*.pins.assay]` versions, everything) relative to the INVOKING
PROCESS's current working directory, not to `--worktree`. The two are
silently assumed to agree, and normally do, because a worktree's
`run-gate.toml` is a checked-out copy of the same file at whatever
commit its branch is on — so in the common case CWD-config and
`--worktree`-config are byte-identical and the divergence is invisible.

Reproduced live (dstdns, 2026-09-08, during the assay 5.2.0 -> 6.1.0
pin bump on `main`): an ad-hoc `run-gate ui_unit --worktree
<worktree> --base ...`, run from
the MAIN checkout (CWD = `<checkout>`), picked up **main's**
already-upgraded `run-gate.toml` (pinned to `assay-6.1.0.pyz`) instead
of the worktree's own still-5.2.0 copy, and failed looking for an
artifact that worktree never had:

```
sha256sum: tools/assay/assay-6.1.0.pyz.sha256: No such file or directory
```

(first symptom; a config edited to tolerate the missing pin instead
produces a spurious `NO_MEASUREMENT/EMPTY_COVERAGE` further downstream,
which is the more dangerous failure mode — it looks like a real gate
result, not a configuration error). `cd`-ing into the worktree before
the same invocation fixed it immediately: config and judged tree agree
again.

### Why this matters

This is the same *class* of bug as RG-24/RG-27..RG-31/RG-34 (a
sub-mechanism silently resolving from the repo/CWD instead of the
validated `--worktree` scope) — but for the config file itself, which
is more fundamental than any of those: every lane definition, every
pin version, every `[lanes.gate]` composite comes from it. Two
concrete hazards:
1. **Silent wrong-version pin.** A multi-package wave routinely has
   several worktrees each mid-migration on a tool-version bump (like
   this one); an ad-hoc invocation from the wrong CWD does not refuse
   or warn — it just judges against a DIFFERENT lane definition than
   the one committed on the target branch, and nothing in the output
   says so.
2. **It only ever surfaces when the two configs have actually
   diverged**, which is rare and momentary (the exact window a pin
   bump is in flight) — so a project can go a long time between
   reproductions and each one looks like an unrelated, unreproducible
   flake rather than a structural CWD-vs-`--worktree` gap.

### Resolution

With `--worktree W`, resolve the project directory as W plus the
project's path relative to the shared Git repository root. This keeps
monorepo projects scoped to their matching directory in W. Load the
project config and inherited root config from that selected tree. If
the project's `run-gate.toml` is missing, refuse rather than reading
the invoking checkout's config. Print the selected config path in the
run header and store that path and its SHA-256 in the history record.

The same worktree boundary applies to exec-mode runner selection:
`ciu.global.toml` is read only from the judged worktree. Missing config
or a stopped derived runner refuses with the instruction to start that
worktree's own test-runner. A declared literal `container_name` remains
an explicit shared-runner choice.

### Oracles

- Invoke from a checkout whose config differs from W's and prove a
  lane declared only in W is selected and run from W's config.
- Use a nested monorepo project and prove project and inherited root
  configs both come from the corresponding paths under W.
- Omit W's project config while main has one and prove run-gate refuses
  with W's missing path; it must not list or run main's lane.
- Prove the header names the selected config and the history record
  contains that path and the SHA-256 of the bytes parsed. Change only
  the root config and prove its own recorded path and digest follow W.
- With `--worktree W`, prove `ciu.global.toml` in W selects W's runner
  even when main declares another runner. If W's config is absent,
  refuse with the own-runner remedy and issue no `docker exec`; if its
  runner is stopped, use the same remedy before attempting exec.
- A declared literal `container_name` remains the explicit shared-runner
  exception.

### Status — FIXED 2026-10-04 (rev 47; RG-65 merged here)

The project and inherited configs now resolve from the selected
worktree, preserving a nested project's repository-relative path.
Missing project config refuses. The config path is printed and the
parsed config's SHA-256 and path are saved in run history. Exec mode
uses only the worktree's `ciu.global.toml`, and checks that its derived
runner is running before execution. Regression coverage exercises
worktree-only lanes, monorepo config inheritance, missing-config
refusal, recorded provenance, no main-runner fallback, and stopped
runner refusal.

RG-65's independent reproduction added an important oracle: a green
shared lane declared identically in main and W does not prove that a
worktree-only lane resolves correctly. That reproduction and its false
green wrapper report are merged into this issue; the wrapper's exit-0
was not attributed to run-gate itself.

### SPEC ownership

`run-gate.py`'s own `run-gate.toml` discovery/load path; this
project's `KNOWN_ISSUES_TODO_BACKLOG.md`.

### Provenance

Found during dstdns's assay 6.1.0 adoption (P176-P179 core-workflow
repair wave), 2026-09-08 — documented locally first as a standing
operational rule (`decisions.md` D-431 addendum: "cd into the target
worktree before any ad-hoc invocation from outside it"), filed here per
the estate's own cross-repo convention rather than left as a
workaround-only lesson.

---

## RG-48 — an environment that declares no `resources.cpus` leaves the lane's worker count and the operator's CPU cap to be decided in two places that contradict each other

> **ID note:** filed from the `nyxloom-P109` worktree, whose base predates
> main's RG-47. Confirmed at merge time (2026-09-09) that 48 was still free
> on `main` — no renumbering needed.

**Found by:** nyxloom-P109 gate runs, 2026-09-09.

`[environments.tester-unified]` in the monorepo-root `run-gate.root.toml` declares
`image` only — no `resources.cpus`. The gate container therefore starts
**CPU-uncapped**, restrained only by `$CGROUP_PARENT_DEV_GATES`
(`dev-gates.slice`), which deprioritises but does not bound it. Because
this host is shared with a live production game server, every agent prompt
carries a standing rule to run `docker update --cpus=3` on any container it
launches, immediately after launch. Meanwhile the lane's judged argv is
`pytest tests -n auto`, documented in nyxloom's `assay.toml` as "the measured
optimum on this 8-core host" — i.e. 8 workers.

So the two halves of the decision live in different files owned by different
people, and they disagree by 2.7x. Measured consequence on nyxloom at commit
`16c3e361`, same tree every time:

| container cap | outcome |
| --- | --- |
| `--cpus=3` | `FAIL / COMMAND_FAILED` — 2 failures in `tests/test_behavioral.py`, a file the branch under test did not touch |
| `--cpus=3` (retry) | `BUDGET_EXCEEDED / LANE_TIMEOUT` at `budget = "30m"`; container pinned at 295% of its 300% ceiling for the duration |
| `--cpus=6` | **PASS**, 9m24s |

The failing tests are bounded `for _ in range(20)` daemon-tick loops driving
real subprocesses; oversubscribed, they exhaust their tick budget before the
state they poll for lands. Controls at the identical commit: full suite serial
= 3932 passed; full suite `-n 4` = 0 failures; `test_behavioral.py` alone under
xdist = 14 passed.

**Addendum, same day, at `--cpus=6`.** Two further runs at a later commit on
the same branch, four minutes apart, both at the lane-matching cap:

| host load at start | outcome |
| --- | --- |
| ~6, rising to ~15 during the run | `FAIL / COMMAND_FAILED` — one failure, `test_behavioral.py::test_fake_approved_review_reaches_merge_ready` (a sibling of the two above). R1 passed at 100.0% |
| ~8 | **PASS**, 2m10s |

Two things follow. First, the cap is only half the problem: at the *correct*
cap the lane still goes red once unrelated work pushes the 8-core box past
~15, so declaring `resources.cpus` bounds the gate's own footprint but does
not make the lane robust against the rest of the host. The other half belongs
to the tests — bounded tick loops measure wall-clock progress with no bound on
what shares the machine. Second, note the wall times: **9m24s versus 2m10s at
the same cap on the same lane**, a 4x spread driven purely by ambient load,
which is also why `budget = "30m"` is not a meaningful timeout here.

The damage is not the slowness, it is that **the first failure mode is a
plausible-looking red gate on files the change never touched** — an implementer
who trusts it goes hunting a nonexistent regression, and one who doesn't trust
it has learned to discount red gates. (RG-45 is the neighbouring problem —
host-wide contention across *different* repos' containers — and was moved to
assay as B078. This one is narrower and entirely inside run-gate's own config:
a single repo's environment and lane contradicting each other with no
contention from anyone else required.)

**Possible shapes, not yet decided:** declare `resources.cpus` on the
environment so run-gate applies the cap itself and one file owns the number;
and/or let a lane declare the worker count it needs (or derive `-n` from the
environment's declared cpus) so `-n auto` cannot read the *host's* core count
through a cgroup that does not grant it. A cheaper interim: have run-gate warn
when a lane's argv contains `-n auto` while its environment declares no cpu
bound, since that is precisely the configuration whose behaviour depends on
what an operator does to the container out-of-band after launch.

### Status — FIXED 2026-09-12 (RG-55 wave, package P2)

Both halves this entry's own "possible shapes" named, landed together.
`resources.cpus` (lane `[lanes.<n>.resources]`, decimal string, docker's
own `--cpus` grammar) → a real `docker run --cpus <n>` on ephemeral
container lanes — the SAME argv position `--memory` already occupies. An
environment-level fallback, `[environments.<e>.resources] cpus = …` (the
ONLY resources key an environment accepts), so a project can own the
number in ONE place when every lane on an environment should share it,
without repeating it per lane; a lane's own value still wins when both
declare one. The cheaper interim ALSO landed, not instead: `doctor` warns
by name when a container lane's argv contains `-n auto`/`--workers auto`
and neither the lane nor its environment declares `cpus` — the exact
"configuration whose behaviour depends on what an operator does to the
container out-of-band" this entry named. Exec lanes get the pre-existing
naming-only WARNING (`R-29`'s rule — docker exec can neither place nor cap
work) rather than a refusal, extended to cover a `cpus`-only declaration
(the check already fired on any truthy `resources`, but had never been
proven against `cpus` alone before this landing). SPEC `R-29` amended.
This entry's OWN measured 2.7x-disagreement case (`-n auto` against an
uncapped environment) is exactly what a project now closes by declaring
`resources.cpus` on `[environments.tester-unified]` — the FIX is
available; whether nyxloom's own config adopts it is a separate,
per-consumer step this entry does not track.

## RG-49 — RG-38's `--state-dir` fix `mkdir -p`s against a root-owned synthetic parent in a Mode-B (partial-bind-mount) worktree container

**Found by:** dstdns-P175 implementer dispatch, 2026-09-09, worker-io
`worker-execution-admission` R1 lane, first attempt.

**Corroborated independently, 2026-09-11:** dstdns-P93's `run-gate gate`
composite hit the identical failure on its `assay` lane (`p93-xfail-inventory-burndown-42f8ce-test-runner`,
same "cannot create directory '<checkout>/.run-gate'" message),
cascading `assay` → `gate` exit 1. Not a one-off — the same `docker exec -u root
mkdir -p <checkout>/.run-gate && chown <uid>:<gid>` workaround
(top-level `.run-gate` only, not the full `assay-state/<path>` tree — the
app user can `mkdir -p` its own subdirs once the parent is writable) fixed
it a second time, in a different worktree/container. Two independent hits
in 3 days is enough to treat this as a standing Mode-B gate-reliability gap,
not an edge case — worth prioritizing over the `--resume` cache-keying gap
(B088) if only one gets picked up first.

### What's wrong

RG-38's shipped fix (`run-gate-P05`, above) unconditionally appends
`--state-dir <repo>/.run-gate/assay-state/<project-relative-path>/` to every
assay-kind lane's argv and `mkdir -p`s that directory in the same inner
script that already creates `.assay`. That assumes `<repo>` (here,
`<checkout>`) is a real, writable-by-the-app-user directory inside
the container. It is not, for a **Mode-B isolated worktree**
(`nyxloom-trove/GUIDE.md` §3.4): that worktree's own dedicated
`test-runner` container (per `tools/test-runner/ciu.compose.yml`) bind-mounts
only `.worktrees/<branch>` and `.git`, both individually, at
`<checkout>`. Docker has no directory to bind those two paths
*under* until it auto-creates the missing parent (`<checkout>`
itself) inside the container's filesystem layer — and it creates that
synthetic parent `root:root 0755`. The container's actual runtime user is
correctly non-root (uid 1003 in this instance), so `mkdir -p
<checkout>/.run-gate/...` fails outright:

```
mkdir: cannot create directory '<checkout>/.run-gate': Permission denied
```

This is the same Docker behavior AGENTS.md §4.2a anti-pattern #2 already
names for the SOURCE side of a bind mount (a missing bind source silently
becomes an empty root-owned directory, ciu CIU-14) — RG-49 is the identical
mechanism hitting the DESTINATION/parent side of a *partial* multi-path bind
onto one container mountpoint, which RG-38's fix did not have in view
because its own acceptance criteria (two full-tree worktrees of one repo)
never exercises a partial bind.

**Worked around by the implementer, out of its own scope** (no tracked file
edited — not a fix, a pre-flight): `docker exec -u root` pre-created
`<checkout>/.run-gate/assay-state/.worktrees/<branch>` and
`chown -R <uid>:<gid>` it before the first R1 attempt. That is a manual,
per-worktree, per-run step today; nothing in `ciu`'s Mode-B compose
generation or run-gate's `--state-dir` construction does it automatically.

### Status — FIXED 2026-10-04 (run-gate rev 50; originally filed 2026-09-09)

The preflight now runs in the lane's own environment before Assay. It checks
the durable root and deepest existing keyed-state ancestor as the lane user;
an unavailable root is NOT_RUN/`state-mount`, while an indeterminate probe is
an infrastructure ERROR. The registered `tester-unified` selftest passed
(`1530 passed, 1 skipped`; changed-line coverage `198/198` and branches
`86/86`). A fresh Dstdns worktree's own test-runner then passed its first
`assay` lane without manual setup (exit 0, 618.365 s).

**Recurrence 2026-10-03 (dstdns-P234, PRIORITY EVIDENCE — third independent hit).**
Installed run-gate `23.9.2.dev1126+g998a43552` (latest vbpub main at the time). A Mode-B worktree
instance (`p234-silo`, its own test-runner) failed the composite's `assay` lane with
`mkdir <checkout>/.run-gate: Permission denied`; the implementer worked around it by creating
the directory as root inside that worktree's runner. This matters more now: dstdns is moving
toward worktree-owned test environments as the default (dstdns D-646, run-gate RG-73), which makes
Mode B the common path rather than the exception.

**Amendment 2026-10-04 (dstdns D-666; fourth hit; supersedes "Proposed fix" and extends "Acceptance").**

*Scope correction.* "Mode B" is no longer an isolated-worktree special case. Since dstdns D-666
(2026-10-03) a worktree is ALWAYS judged in its own test-runner (`ciu up --dir tools/test-runner`
inside the worktree; judging in main's runner is retired), and that runner mounts only the worktree
and the git common dir. Every freshly created worktree runner therefore fails every `kind = "assay"`
lane. The earlier passes only worked because somebody had created the directory as root by hand.

*Fourth hit (dstdns-P239 code review, 2026-10-03 23:25).* The P239 worktree runner was recreated at
23:22. `run-gate ui_unit --worktree <p239>` printed `mkdir: cannot create directory
'<checkout>/.run-gate': Permission denied` and ended `lane 'ui_unit' exit 1`, while the lane's
`.assay/verdict-ui_unit.json` still held the PREVIOUS run's PASS (23:18). Inside both live worktree
runners (`p239-wallclock-*`, `p241-worktree-env-*`) `<checkout>` is `root:root` and holds no
`.run-gate`.

*Second defect in the same symptom: the refusal is reported as a lane failure.* The `mkdir` fails
inside the lane's inner script, so run-gate reports exit 1, the code of a lane that ran and failed.
A reader (or wrapper) sees a red test lane, not a missing environment precondition. Together with
the stale verdict file left behind, this reads as "the tests failed" (cf. RG-72, RG-78).

*Why the earlier proposals are rejected.* The root-context `mkdir`/`chown` and
container-start `chown` proposals create the directory in the CONTAINER's
writable layer. The resume state then dies with the runner, which is exactly
the durability RG-38 was built for ("`repo` ... durable by construction even
when the judged worktree is not"). A root step also widens what every lane's
inner script runs as.

*Amended contract (dstdns D-666; replaces "Proposed fix").*
1. **Preflight, not mid-lane failure.** Before executing an assay-kind lane, run-gate probes, in the
   lane's own environment, that the durable state root exists and is writable, and that the deepest
   existing directory on the keyed state path is writable by the lane user. If not,
   it refuses before execution with NOT_RUN 3/`state-mount` (RG-78). The message names the path, the
   container and the remedy: "mount `<repo>/.run-gate` into
   this environment, or declare `state_root`". `--dry-run` shows the probe.
2. **The state root is declarable.** `[environments.<e>] state_root = "<container path>"`, default
   `<repo>/.run-gate` (today's RG-38 value, unchanged for full-tree mounts). A consumer whose runner
   mounts the durable state elsewhere names it, and run-gate never guesses or invents a directory.
3. **The durable directory belongs to the consumer's environment.** run-gate does not create mounts
   for exec environments. It documents that an exec runner must mount `<repo>/.run-gate` (or the
   declared root) read-write, and `doctor` checks it per environment (R-37 per-tree scope).

*Consumer decision and live acceptance (dstdns D-666).* A fresh CIU-managed
worktree (`run-gate-rg49-live-20261004`) mounted main's `<repo>/.run-gate`
read-write into its own `test-runner`. The first `assay` lane passed and wrote
the keyed state directory without manual in-container setup. Dstdns keeps this
mount as its required durable root: it matches run-gate's default
`state_root` path, and the per-worktree key keeps resume state isolated while
the common root survives runner recreation. Dstdns documents the required
mount and removed the obsolete workaround/shortcoming label in
`dstdns@305d8519`. The `docker exec -u root mkdir` pre-flights used in
P175/P93/P234/P239 remain testing-only, not the workflow.

*Acceptance (replaces the superseded pre-amendment list).*
- [x] A fresh Dstdns worktree runner with the durable root mounted read-write
      ran its first assay-kind lane without manual setup; run-gate reported
      `<checkout>/.run-gate/assay-state/.worktrees/run-gate-rg49-live-20261004`
      as its state directory and the lane passed (exit 0).
- [x] Unavailable or unwritable roots/ancestors refuse before Assay as NOT_RUN
      3/`state-mount`, without creating or chowning the root or descendants.
      Oracles: `test_state_root_probe_is_read_only_and_checks_directory_and_write_access`,
      `test_state_root_probe_does_not_create_missing_root_or_state_descendants`,
      `test_missing_state_root_under_synthetic_readonly_repo_refuses_without_mkdir`,
      and `test_state_root_preflight_refuses_before_assay_and_uses_exact_runner`.
- [x] Refusals name the environment, container-visible path, and mount remedy;
      `doctor` reports once per assay environment. Oracles:
      `test_state_mount_refusal_names_ephemeral_or_host_runner` and
      `test_doctor_checks_state_root_once_per_assay_environment`.
- [x] A declared `state_root` replaces the default mount root in state-dir argv,
      and `--dry-run` discloses its probe and resulting path. Oracles:
      `test_declared_state_root_replaces_only_the_mount_root` and
      `test_state_root_dry_run_discloses_probe_without_running_it`.
- [x] The durability oracle recreates the runner while preserving the declared
      mount and observes resume state; its container-layer control loses state
      after recreation: `test_resume_state_survives_runner_recreation_not_container_layer`.
- [x] RG-38's two-full-tree-worktree behavior remains covered by the registered
      selftest; all 1530 tests passed, with 1 skipped.

---

## RG-50 — `ProgressWatch._rate_per_min`'s B065 own-clock branch divides by an index of 0 (the first real candidate) and produces a nonsensical negative rate for assay's own `-1` baseline sentinel

A native R2 mutation lane's `candidate_index` is 0-based, so the FIRST
candidate to finish carries `candidate_index: 0`. B065's own-clock branch
(`index / elapsed * 60.0`, gated only on `elapsed > 0`) evaluated this as a
literal `0.0`, not "nothing measured yet" — and `_report`'s ETA line
(`(total - index) / rate`) then divided by that zero and crashed the whole
gate run with an unhandled `ZeroDivisionError`, killing the run BEFORE any
verdict was produced (the underlying assay container itself had already
completed candidate 0 cleanly; only run-gate's own client-side progress
print crashed):

```
File "run-gate.py", line 3345, in _report
    print(f"{head}, {rate:.1f}/min, ETA {(total - index) / rate:.0f}m", ...)
ZeroDivisionError: division by zero
```

A related, non-crashing cosmetic defect from the SAME unguarded branch:
assay's progress schema emits a `"baseline"` event (the pre-sweep full-suite
run, proving the lane is green before any mutant) carrying `candidate_index:
-1` as a sentinel, not a real candidate. Un-guarded, this produced lines
like `candidate -1/81, -3.3/min, ETA -25m` — negative rate and ETA, silently
wrong rather than caught.

### Provenance

Found running the real `session-extract` mutation lane in nyxloom (a vbpub
sibling project) while verifying an unrelated fix, 2026-09-10 — not
nyxloom's own bug, filed here per estate cross-repo convention.

### Status — FIXED 2026-09-10

`_rate_per_min`'s B065 branch now also requires `index > 0` before treating
`index / elapsed` as a real measurement; `index <= 0` (the first real
candidate at 0, or assay's `-1` baseline sentinel) falls through to the
existing `None` path, which `_report` already renders as the bare
`candidate N/M` count with no rate/ETA — the same degrade-gracefully shape
already used for "no clock yet" and "the file moved but the candidate
didn't." Two regression tests added to `TestProgressWatch`
(`test_the_first_real_candidate_at_index_zero_yields_no_rate_not_a_crash`,
`test_a_baseline_sentinel_at_index_negative_one_yields_no_rate`); full
suite green (668 passed, 3 pre-existing unrelated skips).

**Correction to this entry's first cut**: every in-monorepo consumer's own
`run-gate.py` (nyxloom, assay, ciu, topos, pwmcp, cmru,
plesk-mailbox-create, shared-ramdisk-depot-manager,
modern-debian-tools-python-debug) is in fact a real SYMLINK to
`../run-gate-project/run-gate.py` (`ls -la` confirmed on several), not an
independent copy — this file's own header note about vendored copies
needing re-sync describes consumers OUTSIDE this monorepo (dstdns and
beyond), which this fix does not reach automatically. Every in-repo
consumer already sees this fix the moment this commit lands; nothing to
re-sync there. (An earlier draft of this paragraph incorrectly `cp`'d over
one of these symlinks' target file directly, momentarily dirtying an
unrelated worktree's git state with a duplicate of this same fix — caught
and reverted before it was ever committed anywhere.)

## RG-51 — a delegating lane's DEFAULT comparison base (`--base` omitted) is `merge-base HEAD @{upstream}`, the identical stale-origin hazard `judge.base` literals have, just relocated into run-gate itself

`resolve_comparison_base` (run-gate.py:2629) is explicit that a lane
declaring `judge.base_source = "request"` and invoked WITHOUT `--base`
falls back to `derive_upstream_base(worktree)` — `merge-base HEAD
@{upstream}` — rather than refusing. The docstring frames this as
deliberate ("otherwise the judged tree's own merge-base with its
upstream. No fallback to HEAD or to a default branch name"), treating
`@{upstream}` as a legitimate default rather than a guess.

That's only true while `@{upstream}` (typically a remote-tracking ref
like `origin/main`) stays in sync with local work. Under any workflow
that batches commits locally before pushing — this estate's own standing
"not pushed yet, flagged separately" policy, a long review cycle, a slow
CI queue — `@{upstream}` drifts behind without anyone touching a single
line of config, and the DEFAULT path silently reproduces the exact
`judge.base = "origin/main"` staleness hazard (see assay's own README,
"Pitfall: a `judge.base` literal pointing at a remote-tracking ref rots
silently", added 2026-09-11) — just one layer removed, inside run-gate's
own fallback instead of a project's `assay.toml`. A lane author who
migrates to `base_source = "request"` specifically to escape that
pitfall gets no protection unless every real invocation remembers to
pass `--base` explicitly, every time, forever.

### Provenance

Found 2026-09-11 investigating why nyxloom's and ciu's `tester-unified`/
`ciu` lanes' `judge.base = "origin/main"` had gone stale (85+ commits)
under this exact policy — operator asked why a worktree/feature-branch
gate run couldn't just compare against the local branch it forked from,
which led to reading `resolve_base`'s merge-base semantics and this
fallback path. Not itself the cause of that incident (neither lane
declared `base_source = "request"`), but the same root hazard, one layer
down, and next in line to bite the first lane that migrates to request-
delegation without also building an always-inject-`--base` wrapper
(dstdns's `scripts/gate-base.sh` is the one working precedent for this —
not itself vbpub's to adopt wholesale, but the shape of what closes this
gap).

### Status — FIXED 2026-09-11 (rev 40), third direction, with ciu CIU-106

Round 3's residual is closed. It could not be closed inside run-gate
alone: reconstructing a fork point from `base_ref` is impossible once the
base has absorbed the branch, so **ciu CIU-106** now records
`fork_point_sha` at `worktree create` time and run-gate requires
`merge-base(base_ref, HEAD)` to still EQUAL it.

Why equality rather than the "refuse when merge-base is a strict
descendant of the fork" this entry originally proposed: a base that gains
UNRELATED commits leaves `merge-base` exactly where it was, so equality
already admits the healthy long-lived worktree, and any inequality — in
either direction — means shared history moved and the record is spent.
Simpler, and with no ordering assumption to get wrong.

Equality does NOT subsume the "base already contains HEAD" clause, which
was checked against the real function rather than derived: a worktree
that has committed nothing of its own has `fork == merge-base == HEAD`,
which passes equality and would judge zero lines. Both clauses ship.

run-gate also now hands the judge the verified fork COMMIT rather than
the branch name, which closes round 3's remaining SHOULD-FIX (a
re-resolution window between run-gate's check and the judge's own
`merge-base` minutes later).

### What was built (third direction)

The third candidate below turned out to need no new plumbing at all: the
provenance IS recorded today. `ciu worktree create|add` writes
`ciu.worktree-instance.json` at the managed worktree's CIU root, and its
top-level `base_ref` string is the exact `--base` ref the worktree was
forked from (default `main`); `ciu worktree adopt` writes the adopted
checkout's HEAD into the same field.

`resolve_comparison_base` now consults that record BETWEEN the winning
`--base` flag and the unchanged `@{upstream}` fallback:

- Read as a FILE FORMAT — stdlib `json`, well-known filename — never a
  Python import from `ciu`. The two are separate projects and this
  launcher must run on a fresh clone with zero installs.
- Both the judged worktree root and the effective project dir inside it
  are checked, in that order: ciu writes the record at the CIU root,
  "which can be below the Git worktree root in a monorepo" — i.e. at
  `<worktree>/<project>/`, the shape every vbpub consumer has.
- **The recorded ref is used only when it is gate-safe ref text, the
  record's `branch` still matches the tree, git resolves it to a LOCAL
  branch there, `merge-base(base, HEAD)` still equals the recorded
  `fork_point_sha`, that branch does NOT already contain the tree's
  HEAD, and the fork point and HEAD do not have the same TREE.** See
  "Review findings" below — each clause closes a way the record would
  have been WORSE than the `@{upstream}` it displaces, and three of them
  were false-greens found only by review.
- **What is handed downstream is the verified fork COMMIT**, not the
  branch name: equality has just proven the two resolve to the same
  object, and an OID cannot be moved by a concurrent session in the
  window between this check and the judge's own `merge-base`.
- Every failure mode degrades to the pre-existing `@{upstream}` path:
  absent, unreadable, permission-denied, a non-regular file (a FIFO
  would block the read forever), not JSON, not an object,
  `RecursionError` from deeply nested JSON (a `RuntimeError`, NOT a
  `ValueError`), missing/non-string/blank `base_ref`, and every
  rejection above. A better default, never a requirement — a malformed
  record must not abort a gate run.
- `--base` still wins outright, and the primary checkout is bit-for-bit
  unchanged (`adopt` structurally refuses the primary worktree, and the
  record is git-excluded, so it can never arrive there by checkout).
- Disclosure runs BOTH ways, because half of this entry was that
  staleness must be visible: a winning record is named together with
  the `@{upstream}` ref it displaced (`run-gate: <record> pins this
  tree's fork point at <sha> (its base_ref still resolves there) —
  using that COMMIT instead of merge-base HEAD @{upstream} (<sha>)`,
  plus `(from ciu.worktree-instance.json fork point)` on the
  comparison-base line), and a record that is found and REJECTED prints
  `run-gate: ignoring <record>: <why>`. A silently ignored record would
  be the same silence this entry objects to, in a new place.
- One deliberate widening: a tree with a USABLE record but NO upstream
  now resolves instead of refusing. Nothing is guessed — the ref is one
  ciu wrote down at creation, git has just resolved it to a live
  branch, and its merge-base with HEAD has been proven unmoved since.
  Only the base STRING changes here; what the judge does with it is the
  judge's own contract (see RG-54 for where that contract is weaker
  than this rule).
- **Usability cliff, accepted knowingly:** merging the base INTO the
  branch, or rebasing onto it, moves the merge-base and therefore spends
  the record — the feature goes inert (falls back to `@{upstream}`)
  exactly where an operator was keeping a long-lived worktree current.
  The fallback errs WIDE, so this is a loss of benefit, not a new
  hazard; distinguishing it from a base that absorbed the branch needs
  another recorded fact, one level up in ciu again. Documented in
  CONSUMERS.md rather than worked around.

### Review findings — all THREE cuts of this fix were false-greens

Three independent adversarial review rounds, each a fresh agent, each
finding one BLOCKING defect IN THE FIX. All three were in the same
direction — narrowing the judged diff, the direction that PASSES — and
none was visible from the tests the previous cut shipped with. Each fix
moved the collapse one step further out rather than removing it.

The lesson worth carrying: for a change that picks a comparison BASE,
"does it produce an answer" is not the property to test; "does the
answer still leave the branch's real work to judge" is. And when three
successive rounds find the same class, the premise is the suspect, not
the predicate.

#### Round 5 — reviewing round 4's own fixes; no fifth false-green, two real defects

A fresh reviewer, spanning both projects, took round 4's fixes as its
surface — the classic place a regression hides. It swept every path
reaching `_finish_allocation` (four interrupt points, reproduced against
real temp repos), confirmed no create path leaves the field permanently
absent and no path captures without the reset, and ran 15 graph shapes
(criss-cross, octopus, sibling-merge, base rewound, HEAD rewound,
ambiguous tag/branch, `branch: null`, detached HEAD, …) through the real
function with an oracle asserting no branch-unique commit is an ancestor
of the returned base. Every acceptance held. **No fifth false green** —
and the structural reason is worth writing down: the function returns the
verified merge-base, which by construction cannot contain a commit unique
to the branch, so an accepted record is exactly `--base <base_ref>`
evaluated at check time and pinned to an OID. It can never be NARROWER.

Two real defects, both reproduced before being accepted:

- **A graph clause is not the same question as "is there work".** Every
  clause here asks the commit graph something. A branch that committed
  work and then REVERTED it has a real fork point, an unmoved merge-base
  and ancestry in neither direction — all clauses pass — and still
  produces an EMPTY diff, which `tools/coverage_gate.py` scores as
  `0/0 = 100%`. Nothing ESCAPES the judge (there is none to escape), so
  this is not the false-green class the other clauses exist for; it is
  another inlet into RG-53. Closed with `git diff --quiet <fork> HEAD`,
  fail-closed, for the cost of falling back to a base that has something
  to judge. It logically subsumes the containment clause (containment
  implies identical trees, never the converse — checked against the real
  functions, not derived); containment is kept, and kept first, because it
  names a far more common cause and answers from the graph.
- **ciu `adopt()` could leave a record that destroys work on resume.** It
  wrote the instance record and then called `_write_worktree_overlay`
  unguarded, while `ensure()` reads `recovery_status in (None,
  "checkout-incomplete")` as "needs a checkout" — so a failed overlay
  write left a record whose resume ran `git reset --hard <the adopted
  HEAD>` in the operator's own worktree, discarding every commit made
  there since, and stamped a `fork_point_sha` onto an adopt-shaped record
  the docs promise never carries one. Pre-existing in its destructive
  half; CIU-106 made the second half visible. Wrapped and marked
  (red-proven: pre-fix, the resume really does lose the commit). The
  structural half no `try`/`except` can reach — a SIGKILL between the
  record write and the marker — is filed as ciu **CIU-107**.

Also corrected from the same round: stale quotes of the pre-round-3
disclosure message in this entry and in the `rev 40` comment; a docstring
still saying RG-52 "is NOT fixed here"; a CONSUMERS.md claim that a
recorded ref "self-updates" and that assay applies merge-base to whatever
it is handed (both false since round 3 and RG-54 respectively); clause
numbering that ran 1,2,3,5,4,6; and clause 2's rationale, which is now
defence-in-depth (the function returns a COMMIT, so a recorded string can
no longer reach shell text) plus two live concerns of its own.

#### Round 4 — no fourth false-green; two real SHOULD-FIXes, both reproduced

The first round to clear. A fresh reviewer spanning both projects
derived the four-clause chain independently, then mutation-tested it
(10 run-gate mutants, 11 ciu mutants) and confirmed 0 missing lines and
0 missing branches in both new regions. No BLOCKING defect.

Two SHOULD-FIXes, each reproduced against the real code before being
accepted:

- **The fork point was captured in the wrong place.** `create()`
  resolved `git rev-parse <base>` in `repo_root` right after
  `git worktree add --no-checkout`. But it is the later
  `git reset --hard record.base_ref` inside `_finish_allocation` that
  actually sets the new branch's tip — and it re-resolves `base_ref`
  then. A commit landing on `main` in between (another session; this
  estate runs several) makes the recorded SHA differ from the tip the
  worktree really forked from, and run-gate's equality clause then
  refuses a perfectly healthy record. Capture moved into
  `_finish_allocation`, immediately after that reset, reading the
  worktree's own `HEAD^{commit}`. Regression test races a real commit
  onto `main` from inside a patched `_write_worktree_overlay`.
- **The "has MOVED" refusal asserted a cause that may not have
  happened.** The same inequality is produced by the base absorbing the
  branch, by the branch merging the base in, by a rebase, or by a record
  describing a different tree. Telling an operator to tear down a
  worktree for a reason that did not occur is its own defect; the
  message now enumerates the possibilities instead.

#### Round 3 — the guard is exact-containment only; ONE follow-up commit re-opens it

`git merge-base --is-ancestor HEAD <base>` answers "is the diff empty
RIGHT NOW", not "does this base still leave the branch's work to judge".
It fires only at the instant `merge-base(base, HEAD) == HEAD`. Add one
commit to a merged-but-not-torn-down worktree and the guard reports
"genuinely divergent — usable", while `merge-base` sits on the PRE-MERGE
BRANCH TIP: everything the branch did before the merge silently leaves
the changed-line set.

Reproduced independently against the real `recorded_worktree_base`
(branch off `main`, 3 lines of work, `--no-ff` merge into `main`, then
one follow-up commit):

```
STATE 1 (merged, nothing new)      -> rejected, "already contains this tree's HEAD"
STATE 2 (merged + ONE more commit) -> ACCEPTED 'main', no warning
   merge-base(main, HEAD) = the old branch tip, not the fork
   judged diff for the branch's own file vs recorded base : (empty)
   judged diff for the branch's own file vs TRUE fork     : 3 insertions
```

Reachability is not hypothetical: three of the seven real ciu worktrees
here (`hypothesis-followups`, `mattermost-stale-test-fix`,
`render-qa-prefix-fix`) are merged-and-not-torn-down with
`base_ref = "main"` and zero commits since — i.e. each is exactly ONE
commit away from state 2, with 5-9 files of branch work that would
vanish. Adding a follow-up commit is the natural next act in a worktree
you deliberately kept. Neither consumer catches it: assay's
`check_base_is_head` only refuses when the resolved base EQUALS HEAD,
and both assay and `tools/coverage_gate.py` score a zero denominator as
100% (RG-53).

**Why this is not fixable with another predicate.** In the
fast-forward-merge case there is NO local signal distinguishing "the
base absorbed my work" from "I forked here": `merge-base` is the maximal
commit shared by base and HEAD in both situations, and ciu's record does
not carry the fork commit. A rule that separates them needs a fact that
is not written down today.

**What made this sound — DONE.** `ciu worktree create|add` knows the fork
commit at creation and now records its OID alongside `base_ref`
(**CIU-106**, implemented in the same change as this fix). run-gate
requires `merge-base(base_ref, HEAD)` to still EQUAL it — equality, not
the "strict descendant" test this paragraph originally proposed, because
a base gaining UNRELATED commits leaves `merge-base` unmoved and so
equality already admits the healthy case with no ordering assumption to
get wrong. Fail-closed on a missing or malformed `fork_point_sha`
(`adopt` never records one, nor did any ciu before CIU-106), so an
existing worktree keeps its old `@{upstream}` behaviour and SAYS so until
it is recreated.

**Still worth doing, and not implemented:** disclose the resulting RANGE
(`… → N commits / M files to judge`) so a near-empty judgment is visible
rather than merely refused. Every collapse this entry describes is now
REFUSED with a reason, so this is no longer a correctness gap — but it
would have made all three rounds' defects self-evident at the first real
run, which is worth something on its own.

Round 3 also found, and these ARE fixed on the branch: the FIFO alarm
guard sat on the test that no longer reaches `read_instance_record`'s
`is_file()` check rather than the one that does, so a regression hung
instead of failing; four documents claimed clause 5 subsumes the
frozen-SHA `adopt` case when in fact clause 4 catches it (the same
false-security-property pattern round 2 found in five other places); a
leading `-` was inside the recorded-ref charset; and the option-like-ref
test attributed its refusal to `--end-of-options` when `--verify` is
what actually refuses. Round 3's remaining SHOULD-FIX is
also closed: run-gate hands the judge the verified fork COMMIT rather
than a mutable branch name, so there is no re-resolution window between
its check and the judge's own `merge-base` minutes later, and a
no-common-history base now falls back here instead of hard-erroring in
both downstream consumers.

#### Round 2 — a live branch is NECESSARY but NOT SUFFICIENT

The round-1 fix accepted any `base_ref` resolving to a branch other than
the tree's own. That still collapses whenever **HEAD is an ancestor of
the base**: a worktree whose work has been merged into `main` (or fast-
forwarded onto it) and not torn down has a perfectly real `base_ref =
"main"` that local `main` has since absorbed, so `merge-base(main,
HEAD) == HEAD` and there is nothing left to judge. This was not
hypothetical — **4 of the 7 real ciu worktrees in this estate were in
exactly that state** when the check was written (`hypothesis-followups`,
`mattermost-stale-test-fix`, `render-qa-prefix-fix`,
`session-extract-gate`), i.e. the majority.

Downstream an assay lane would hit assay's own `BASE_IS_HEAD` refusal
(`measurability.py`) three layers down, naming neither the record nor
the remedy; a `kind = "command"` lane has NO such guard, and
`tools/coverage_gate.py` scores zero changed lines as `0/0 = 100%` —
a silent pass (see RG-53). Fixed with `base_already_contains_head`
(`git merge-base --is-ancestor HEAD <base>`, FAIL-CLOSED on any error),
which also subsumes the round-1 own-branch and literal-`HEAD` cases.
dstdns's `scripts/gate-base.sh` case 3 is the estate's prior art for
this exact refusal.

Same round, also fixed: `current_branch_ref` had no `try/except` at all,
so a non-UTF-8 branch name (git permits one) or a missing `git` raised
straight out of it and aborted the gate run — breaking the "nothing here
raises" contract the code and SPEC both asserted; `refs/remotes/` was
accepted, which contradicted the entry's own rationale (a remote-tracking
ref is precisely what RG-51 exists to stop defaulting to) and is now
refused; the "requiring git to resolve it disposes of every injection
hazard" claim was FALSE — git ref names legally permit `;`, backticks,
`$` and more, and `git branch 'main;touch$IFS<temp-path>'` is accepted and
executes through `{base}`, so the reader now applies a conservative
allow-list before asking git and the pre-existing hole is filed as
**RG-52**; and the "report the FIRST rejection" branch was the one
uncovered branch in the change, which the selftest lane could not see —
filed as **RG-53**.

#### Round 1 — the first cut was a false-green

Independent adversarial review of the first implementation (which used
`base_ref` verbatim whenever it was a non-blank string) found a BLOCKING
defect, reproduced from a scratch repo:

`ciu worktree adopt` writes `base_ref = git rev-parse HEAD` of the
ADOPTED CHECKOUT — the tip of the work already on that branch, not a
fork point (`ciu/src/ciu/worktree.py`, `adopt()`). Because that commit
is an ANCESTOR of HEAD, `merge-base(base_ref, HEAD)` resolves to the
commit itself, so every line committed BEFORE the adopt leaves the
changed-line set. Branch off `main`(A), commit B and C, adopt at C,
commit D: the old path judged 3 changed lines, the first cut judged 1 —
and running the gate immediately after the adopt makes the base HEAD
itself, i.e. **zero changed lines and a trivially passing lane**. The
recorded SHA is always a descendant of (or equal to) the old fork
point, so the judged set was always narrower or equal, never wider:
strictly the false-green direction, and strictly worse than the
`@{upstream}` it displaced. The backlog's own "a frozen SHA … is at
best a stopgap, not a fix" applied to the fix itself.

Fixed by requiring git to resolve `base_ref` to a branch, which also
disposes of a tag or deleted/renamed ref (frozen or absent the same
way) and the literal `HEAD`. Also fixed from the same review:
`RecursionError` escaping the `(OSError, ValueError)` guard on deeply
nested JSON, a FIFO at the record path blocking `read_text` forever
with nothing disclosed, a stale record from a REUSED worktree (`git
checkout -B other origin/release-1` leaves a record naming the first
task's base) now refused on the `branch` cross-check ciu's own reader
already performs, and the silent-rejection gap above. Round 2 then
found that "a branch" was still not enough.

The other two directions stay unimplemented and are NOT superseded; they
address a case this fix does not (a non-ciu worktree, or a plain checkout
whose `@{upstream}` has rotted):

- Warn loudly (stderr, not just the existing `run-gate: comparison base
  {ref} (from {source})` line) when the DEFAULT path fires and the
  resolved base is more than some threshold of commits behind the
  branch's own local upstream-of-record (e.g. `main`), so staleness is
  visible the moment it happens rather than discovered later via an
  unrelated `EXCLUDED_LINES` failure.
- Or: require an explicit `--base` for every `base_source = "request"`
  lane (remove the silent default entirely) — matches assay's own stated
  philosophy ("a changed-line judgment whose base was guessed is not a
  changed-line judgment") more literally, at the cost of breaking any
  existing invocation that currently relies on the implicit
  `@{upstream}` fallback.
- Or: default to the worktree's own creating branch's fork point (`ciu
  worktree add --base <ref>`'s own `<ref>`, if recoverable) instead of
  `@{upstream}` — closer to "what this worktree actually forked from"
  without needing a per-invocation flag, but needs that provenance to
  actually be recorded and recoverable at gate time, which is not
  confirmed to exist today. **← taken; the provenance does exist.**

## RG-52 — a comparison base is substituted into a conjunction lane's inner `bash -c` as UNQUOTED SHELL TEXT

A `kind = "command"` lane declares base propagation with a `{base}`
token in its own argv (`R-25`/`R-35`), e.g.

```toml
argv = ["bash", "-c", "./run-gate.py --base {base} cursor && ./run-gate.py unit"]
```

`substitute_worktree` replaces the token inside that STRING, and
`build_command_inner`'s `shlex.join` then quotes the whole element for
the OUTER shell — but the element **is** the script the inner `bash -c`
re-parses, so metacharacters inside the substituted ref are interpreted
there. A base of `main;touch <temp-path>` yields

```
bash -c './run-gate.py --base main;touch <temp-path> cursor && ...'
```

and on a `bare-host` lane that executes on the real host. Demonstrated
against the real functions during RG-51's round-2 review, with both a
`;` and a backtick payload.

### Provenance and scope

Predates RG-51: the reachable source today is `--base` on the operator's
own command line (RG-26), which is low-severity — an operator who types a
metacharacter into their own flag has other ways to run the same command.
RG-51 was reviewed specifically for whether it WIDENS this, because a
`ciu.worktree-instance.json` is a git-excluded file `git status` never
shows and could travel with a copied worktree. It does not: RG-51's
reader applies a conservative allow-list (`GATE_SAFE_BASE_RE`,
`[A-Za-z0-9._/+@-]`) to the recorded ref BEFORE git is asked, and a
branch legally named `main;touch$IFS<temp-path>` — git accepts that name —
is refused with `is not gate-safe ref text`. `check_worktree_charset`
(RG-5) is the same precedent for `--worktree` paths; the fix below makes
that one regex serve the `--base` path too.

### Status — FIXED 2026-09-11 (rev 40), first direction taken

`check_base_charset` refuses any comparison base outside
`GATE_SAFE_BASE_RE` (`[A-Za-z0-9._/+@]` then `[A-Za-z0-9._/+@-]*`) before
it can reach `substitute_worktree`, `{base}`, `--request-base` or any
inner shell. It is the exact counterpart of `check_worktree_charset`
(`R-5`) for the other value consumer pointers embed into shell strings,
and it is deliberately NARROWER than git's own ref grammar: git accepts
`;`, backticks, `$`, `|`, `&` and quotes in a ref name, this gate does
not.

Two asymmetries, both deliberate:
- **`--base` REFUSES (exit 2); a `ciu.worktree-instance.json` `base_ref`
  DEGRADES** to the `@{upstream}` fallback with a disclosure line. An
  operator's explicit argument that cannot be honoured safely is a
  refusal; a file must never be able to abort a gate run (RG-51).
  Both share the one regex, so the two paths cannot drift apart.
- **A leading `-` is refused on POSITION grounds**, with its own
  message: `-` is legal later in a ref, so listing it as an "offending
  character" would misdescribe the problem. `R-5` makes the identical
  distinction for `{worktree}`, and the hazard is the same — a
  sub-invoked `./run-gate.py --base -weird` parses it as an option.

Why this direction over the other candidate (substituting with
`shlex.quote` when the token appears inside a `bash -c`-style element):
"which argv element is a script" is not something run-gate can know in
general — a lane author can put `{base}` inside single quotes, inside a
heredoc, or in an element that is never re-parsed at all — so quoting
would be right in some lanes and visibly wrong in others. The charset
refusal is decidable without knowing the lane's shape, costs nothing at
runtime, and matches a precedent this project already ships. The
narrower rule also means no real base shape is affected: branch names,
remote-tracking refs, tags, slashed and dotted names and raw SHAs all
pass unchanged.

Not closed by this, and deliberately out of scope: a lane author can
still write a `{base}`-carrying argv whose quoting is wrong for some
OTHER reason. The charset guarantees the substituted VALUE is inert, not
that the surrounding script is well written.

### Provenance of the fix

Filed from RG-51's round-2 review, then folded in before RG-51's own
release on an explicit operator size call (RG-53, the other finding from
that round, was judged too large — it changes `coverage_gate.py`'s
pass/fail semantics for every `--cov-branch` lane in the estate — and
stays OPEN for its own cycle).

## RG-53 — `tools/coverage_gate.py` never reads `missing_branches`, so the selftest lane's `--cov-branch` is decorative for the DIFF judge

`run-gate.toml`'s `selftest` lane runs pytest with `--cov-branch` and
this project's own README/backlog describe the enforced floor as
"changed-line coverage (line+branch)". The judge does not implement the
second half: `_verdict` reads only `executed_lines` and `missing_lines`
from the coverage JSON (`tools/coverage_gate.py`, around the
`_validate_cov_record` call) and never looks at `missing_branches`. A
changed line whose `if` has an untaken arm therefore scores as fully
covered.

Found 2026-09-11 by RG-51's round-2 review, which located a real uncovered
BRANCH in that change (`recorded_worktree_base`'s "report the FIRST
rejection" arm — the `if rejected is None:` false path) that the lane
reported as 100% clean. The branch was then covered by a new test, but
the judge gap remains: the same class would slip through again.

Related, same file: `pct = 100.0 if total_changed_exec == 0 else …` — the
0/0-is-100% trap (assay A-026/A-035, and TESTING-METHODOLOGY's first
"Definition of done" line). It is correct for a diff that genuinely
changes no executable line, but it is also exactly what turns a
degenerate comparison base into a SILENT green (see RG-51's round-2
finding, where a merged-but-not-torn-down worktree produced
`merge-base == HEAD`, hence zero changed lines, hence `0/0 OK`).

### Status — FIXED 2026-09-12 (RG-55 wave, package P2), BREAKING

Both directions landed together, in `tools/coverage_gate.py`:
- `_validate_cov_record` now also validates the OPTIONAL `missing_branches`/
  `executed_branches` keys (list of `[source_line, target_line]` int pairs —
  coverage.py's own JSON shape, `jsonreport.py` `_convert_branch_arcs`).
  `evaluate()` builds a per-source-line branch-arc map (`_branch_maps`) and
  counts a changed line as uncovered when it executed but left an arm
  untaken, not only when it never ran. `Verdict` gains `branches_total`,
  `branches_missed` (both scoped to the changed+executable line set only —
  reported BESIDE the line counts, never a second whole-file denominator)
  and `branch_partial_lines` (which uncovered lines ran but had a missed
  arm, vs. never ran at all); the CLI's OK/FAIL lines print the branch
  tally and mark branch-partial lines `(branch)` in the FAIL listing.
- `total_changed_exec == 0` is now reported as **SKIPPED** by the CLI
  (`main()`, exit 0) — `Verdict.verdict == "skipped"`, never `"ok"`, never
  a bare `100.0%` line — naming the resolved base and how HEAD relates to
  it. `evaluate()` itself is UNCHANGED in this respect (still a pure
  0/0-is-100% classifier producing the same `pct`/`passed`; only the new
  `Verdict.skipped`/`.verdict` fields distinguish the case) — the SKIPPED
  reporting is deliberately CLI-level so existing direct callers of
  `evaluate()` are unaffected; `_base_relation` (git ancestry/count) and
  `_empty_diff_notice` (pure formatter) are the two small helpers the CLI
  calls, each tested independently. Hard refusal (exit 2, naming the three
  known routes to a false 0/0) is OPT-IN via the new `--refuse-empty-diff`
  flag; `--allow-empty-diff` no longer exists. `run-gate.toml`'s `selftest`
  argv is UNCHANGED — on `main` itself it now prints SKIPPED and exits 0;
  on a branch whose diff touches `run-gate.py` it judges those lines
  normally, same as every other consumer.

### Rework — RW-5 (2026-09-12, RG-55 wave controller ruling)

This entry's FIRST landing (above) made a `changed_executable == 0`
verdict a hard refusal (exit 2) by default, gated behind
`--allow-empty-diff`. That put THIS PROJECT'S OWN `selftest` lane
permanently red on `main` (merge-base(main, HEAD) == HEAD there, so the
diff-coverage phase is always 0/0) and would have blocked every
`cmru release` of this project, whose release gate was then the selftest lane.
RW-5 corrected the design: the false-green hazard RG-51/RG-54 describe is
a WRONG BASE hiding real source changes, and the judge cannot tell that
apart from "this change genuinely touches no source line under
`--source`" by the zero alone — so instead of either silently passing
(the pre-RG-53 bug) or refusing outright (this entry's first landing),
the zero is made VISIBLE and NAMED: a distinct `diff-coverage SKIPPED: ...`
stdout line (exit 0) naming the resolved base and the exact base/HEAD
relationship (`HEAD is on the base`, or `HEAD is N commits ahead of the
base; the diff touches no executable source line`). The hard refusal
becomes opt-in (`--refuse-empty-diff`) for a consumer that wants it. The
wrong-base guard for a case that DOES matter stays RG-51's fork-point
rule, unaffected by this rework.

Evidence: `tests/test_coverage_gate.py` grew from 20 to 23 tests (net —
5 tests from the first landing tied to `--allow-empty-diff`/
`_check_nonempty_diff` were removed and replaced with 8 covering the new
design: `Verdict.verdict` tri-state for both the 0/0 and nonzero cases,
`_base_relation`'s two shapes against a real tmp_path repo, the
`_empty_diff_notice` pure formatter for both the default SKIPPED and
`--refuse-empty-diff` outcomes, an end-to-end `main()` pair proving the
default exit-0/stdout SKIPPED behavior and the opt-in exit-2/stderr
refusal, and the arg-parser default for the renamed flag) — `pytest
tests/test_coverage_gate.py -q` → 23 passed. **BREAKING** for every
consumer of the vendored judge (topos pattern, RG-53's own analysis
above): re-copying `tools/coverage_gate.py` picks up all three semantic
changes (branch awareness, the SKIPPED 0/0 design, and the renamed/
inverted-default empty-diff flag); see `CHANGES.md` `[Unreleased]` for the
consumer-facing note. SPEC amendment (a rule id under the R-33
diff-coverage floor family) lands with this wave's other spec/backlog
pass (C8).

## RG-54 — whatever base run-gate resolves, assay DISCARDS it when HEAD is a merge commit and judges against HEAD's first parent instead

run-gate's whole comparison-base path — `--base`, the RG-51 recorded fork
point, `@{upstream}` — decides one thing: which ref string to hand the
judge. What the judge does with it is assay's contract, and assay's
`resolve_base` (`assay/src/assay/git.py`, `base_resolution_mode`, B008)
does NOT always compute `merge-base(base, HEAD)`. When HEAD is a merge
commit it returns HEAD's **first parent** and discards the supplied base
entirely.

The consequence is the same class RG-51 exists to close, one layer
further down: a branch that merged a sibling branch in and then ran the
gate on that merge commit has the whole second parent's contribution
outside the judged diff, no matter how correct the base run-gate picked.
`tools/coverage_gate.py`'s own `_resolve_base` has the identical
first-parent rule, so the vendored thin gate behaves the same way.

**Observed in an artifact, not only derived.** RG-51's own pre-merge
`main`-into-branch merge produced exactly this, on both projects' gates,
in the same minute it was filed:

```json
"resolved": {"base": "d8b6f70a…", "base_resolution": "first-parent"}
"coverage": {"covered": 0, "executable": 0, "branches_total": 0, "pct": 100.0}
```

`ciu`'s lane reported `PASS` having judged nothing, and run-gate's own
`selftest` printed `diff-coverage OK: 0/0 changed executable lines
covered (100.0% ≥ 100.0% floor)` on the same commit. Nothing was wrong
with either change — the merge genuinely brought in no work of its own on
those paths — but the two verdicts are indistinguishable, in the
artifact, from a merge that brought in a great deal. That is the whole
item: `base_resolution` names the behaviour honestly and a reader who
does not look at that field cannot tell the cases apart. The meaningful
measurements for that change were the ones on its last NON-merge commit
(124/124 and 26/26 lines, 8/8 branches).

Found 2026-09-11 by RG-51's round-4 review, as a BOUNDARY note rather
than a defect in that change: it predates RG-51, is unaffected by it,
and reproduces identically under `--base` and under `@{upstream}`. RG-51
therefore documents its rule as "sound at run-gate's OWN boundary only"
(`SPEC.md` R-35a) rather than claiming an end-to-end guarantee it cannot
make.

### Status — CLOSED 2026-09-30 (first-parent is deliberate; false PASS is blocked)

The first-parent policy itself remains deliberate and unchanged. Assay B008
resolved the silent-certification defect by recording
`judgment.resolved.base_resolution = "first-parent"` on merge-commit HEADs and
documenting that field for consumers; B008 is in released `assay-v7.1.1`.
run-gate rev 41 (23.7.0) also made its own empty changed-line coverage result
refuse by default, naming merge-commit first-parent resolution as a route to
0/0; only an explicit `--allow-empty-diff` permits that result. Native Assay
R2 with no selected mutants is `INCONCLUSIVE/NO_MUTANTS`, not PASS. Thus the
behavior remains visible and cannot certify an unjudged diff as green. This
closes the false-certification issue without changing Assay's intentional
merge semantics. A future request to judge sibling-branch work at a merge tip
with merge-base semantics is a new product decision, not an open RG-54 fix.

Historical disposition before closure:

- The first-parent rule is deliberate in assay (B008) — for a merge that
  only brings in an already-judged upstream, first-parent is the RIGHT
  base, and merge-base would judge nothing.
- The bad case is specifically a merge of a SIBLING topic branch whose
  work has never been judged. Distinguishing the two needs a fact about
  the second parent's provenance that neither tool currently records.
- A cheap partial: run-gate could DISCLOSE, when it has resolved a base
  and HEAD is a merge commit, that the judge may ignore it — the same
  "make the staleness visible" half that RG-51 insisted on. That is
  run-gate's to do and does not touch assay's semantics.
- The real fix, if there is one, belongs in assay's backlog next to
  B008; file it there before implementing anything here.

## RG-55 — no per-lane resource-usage profile (peak RSS, hot-set, CPU, wall-clock) is measured or persisted, so concurrent-lane scheduling has no footprint signal to schedule against

Filed from a dstdns consumer session, 2026-09-12, while scoping a
test-improvement program that raises how many lanes/stacks may run
concurrently on a host shared with co-resident production workloads.

`.assay/` already persists a per-lane snapshot — `progress-<lane>.jsonl`
(live progress, survives a resume) and `verdict-<lane>.json` (the last
verdict, pass/fail plus coverage/mutation numbers) — but only the LATEST
run, and neither carries anything about the run's actual resource
footprint: peak RSS, hot memory-access set size, CPU count actually used,
wall-clock duration. A consumer scheduling several lanes concurrently
today has only a flat concurrency count to reason with (dstdns: "N
concurrent stacks, M concurrent gates"), which cannot distinguish a lane
using 1 CPU / 100MB from one using 2 CPU / 700MB peak / 200MB hot-set —
either wastes spare capacity by under-packing, or risks real memory
thrashing by over-packing, because the actual constraint that matters
(memory pressure causing thrashing, not raw usage — a host can tolerate
tens of GB of swap and full CPU saturation just fine, but must never let
`/proc/pressure/memory` start climbing) has no data feeding a scheduling
decision at all.

Two tools already exist in this estate for exactly this measurement and
are not yet wired into any lane-execution path: `scripts/cgroup-profiler/`
(cgroup-scoped resource accounting) and `scripts/damon-analysis/`
(`damon_cli.py`, DAMON-based memory access-pattern profiling, already
consumed by `topos`'s own CLI dispatch — `topos/src/topos/damon`). Neither
speaks to run-gate/assay's lane-execution machinery today.

### Status — FIXED 2026-09-12 (RG-55 wave, package P2)

Scoped and shipped as a TWO-package wave (contract-first, per the plan of
record `WAVE-PLAN-2026-09-12-rg55-profiling.md`): P1, the cgroup-profiler
daemon (`cgprofile serve`/`ctl`, its own worktree/backlog), and P2, this
package — the run-gate CLIENT. Answers the three open design questions
this entry originally left open:

- **Where it lives:** run-gate proper, per the entry's own reasoning
  (it owns the lane-dispatch entry point) — NOT assay, NOT a thin wrapper.
- **What is captured, and how:** a resource profile (peak memory
  [+baseline, p90], DAMON hot-set, CPU cores, memory-full stall) wrapping
  the lane's actual cgroup — precisely via the daemon (`docker exec
  cgprofile-host-daemon cgprofile ctl ...`, `RG55-INTERFACE-CONTRACT.md`)
  when reachable, or a coarser in-lane cgroup sample (`method: "basic"`)
  when it is not — never nothing, short of profiling being disabled
  outright. Persisted as an EXTENSION of the existing history mechanism
  (RG-27's `history.json`, schema 2 — `resources`/`profile_error`/
  `profile_ref` per entry, five new series alongside duration), exactly
  the "short history, not one noisy sample" shape this entry asked for.
  `run-gate.footprint.json` (SPEC `R-44`) is the distilled, COMMITTED
  form — a stable estimate a scheduler (or a human sizing
  `resources.memory`/`resources.cpus`) reads instead of one run.
- **Live acceptance, real docker** (this package's own numeric criteria):
  an ephemeral lane allocating ≥ 100 MiB, no daemon present (basic-path
  fallback), measured a peak of **115523584 bytes (110.17 MiB)**,
  `source: "memory.peak"`. An exec-mode (`container-shared`) lane
  allocating 80 MiB on a persistent runner measured
  `peak_over_baseline_bytes` of **88612864 bytes (84.51 MiB)** over a
  90.14 MiB baseline (`source: "sampled-max"`), with ≥ 2 samples taken
  mid-run. Both against this package's own acceptance thresholds (≥ 100
  MiB / ≥ 70 MiB respectively) — full transcripts in
  `nyxloom-trove/reports/run-gate-WAVE-RG55-P2-REPORT.md`.

Atomic admission control on top of this data was deliberately deferred from
the measurement-only P1/P2 implementation and remains **RG-56 OPEN**. P5
consumes measured data only for R-45's bounded, observational headroom
wait-then-proceed behavior; it does not reserve capacity or close the race
between concurrent callers. The historical acceptance evidence in this RG-55
row remains measurement-only. This entry's dstdns cross-reference
(`docs/testing/RIGOR-COVERAGE-POLICY.md` "Resource-profiling and
scheduling") is RG-56's to apply.

## RG-56 — atomic admission reservation on the profiler registry (future wave)

**Provenance:** RG-55 plan D-6 (`run-gate-project/nyxloom-trove/WAVE-PLAN-2026-09-12-rg55-profiling.md`),
operator interview 2026-09-12 ("swap usage is never the gate; PSI is").

### Mechanism

Run-Gate R-45 currently reads a snapshot of the gates slice's memory usage and
may wait briefly before proceeding. That read does not reserve capacity: two
callers can observe the same headroom and both start. There is no accepted
daemon operation that accounts atomically for pending and live demand across
projects and worktrees. R-45 improves visibility but is not cross-worktree
capacity control.

### Proposed contract (design-only; not delivered by P5)

The future implementation must obtain authoritative host-unit, memory-PSI,
finite-limit, complete-registry, generation, and checked aggregate-demand
facts from the daemon. It must reserve a normalized positive
`reservation_bytes` atomically before an ephemeral container, exec/bare-host
child, profiler session, or mutation worker starts; a later target-bound start
binds that reservation to the actual target and verifies placement. Missing,
stale, incomplete, or unexplained state and unknown demand refuse as
infrastructure coordination, never as a functional or mutation result.
Pressure override, wait bounds, lifecycle, provenance, reason codes, and
dry-run semantics follow the separate corrected RG-56 design-only handoff and
its dependency/acceptance gates. No slot count is inferred from CPU limits or
telemetry.

### Oracles (future implementation)

- Prove atomic reservation under concurrent callers; one caller cannot spend
  the same observed headroom twice.
- Prove complete live/pending registry reconciliation, owner/generation
  binding, checked aggregate arithmetic, and refusal on missing or stale facts.
- Prove exact gates-slice provenance, memory/PSI policy, target-binding and
  placement read-back, wait/override lifecycle, and dry-run without waiting or
  reserving.
- Keep all capacity refusals distinct from lane and mutation verdicts.

### Archive note (2026-11-04)

The earlier design and implementation branches were removed in the worktree
close-out (operator Q6: RG-56 stays archived; run-gate has since been rewritten
and RG-80 shipped a different, count-based admission). Their tips are preserved
as the git tags `archive/rg56-admission` (design handoff, review, repair
reports) and `archive/rg56-admission-implementation` (pure admission
arithmetic and manifest validation in the old `run-gate.py`; it does not apply
to the current `run_gate.py`). Memory-reservation admission is still open here.

### Status — OPEN (RW-283; future dependency-gated admission wave)

P5 delivers only the non-reserving R-45 behavior specified in `SPEC.md`.
Do not mark RG-56 fixed based on that wait or its tests.

## RG-57 — bare-host lanes record no resource profile (RG-55 v1 gap)

**Provenance:** RG-55 plan D-5 (bare-host lanes explicitly out of v1 scope;
"pid attribution through the env token is filed as a follow-up").

### Mechanism

run-gate itself runs inside a devcontainer with its own private cgroup
namespace (`cgroupns=private`, `0::/`); a bare-host lane's child process is
a plain `subprocess`/`Popen` in that SAME pid namespace, but the daemon
(`cgprofile-host-daemon`) runs `--pid=host` on the bare metal host, one
level further out — from inside the devcontainer there is no host-visible
pid for that child to hand the daemon, so `--target containerid:<lane
pid>` has nothing correct to name; the daemon cannot be pointed at "this
bare-host child" by pid the way it is pointed at a container by cgroup.

### Delivered contract

The same env token run-gate already generates for exec/ephemeral lanes
(`RUN_GATE_PROFILE_SESSION`, contract §4.1) is exported into the bare-host
child's environment too. run-gate then calls `ctl start --target
containerid:<the devcontainer's OWN container id>` (read from
`/etc/hostname` or a self `docker inspect`, resolved once per run-gate
process) with `--scope container-shared` and the token — the daemon's
existing token-subtree resolver (contract §4.3: scan `cgroup.procs` pids'
`/proc/<pid>/environ`, follow descendants) then attributes exactly the
bare-host lane's own pids inside the devcontainer's cgroup, the same
mechanism exec-mode already relies on. The reported cgroup numbers
(memory, CPU, PSI) are disclosed as devcontainer-wide, not lane-exclusive
(the devcontainer may be running other work concurrently) — same caveat
`container-shared` scope already carries for exec lanes, not a new one.

**Alternative for hosts with no daemon reachable at all:**
`os.wait4()` on the lane's own child, recorded as `method: "rusage"` in the
summary (`ru_maxrss * 1024` converts Linux KiB to bytes; `ru_utime` and
`ru_stime` are that child's exact CPU seconds) — coarser than the daemon path
(no cgroup, PSI, DAMON, or sampling series) but requires nothing beyond the
stdlib and works even with the daemon down.

Conjunction lanes stay unprofiled by design either way (RG-55 plan §3.1:
"members record their own"); this entry is about the leaf `bare-host`
lane, not the conjunction wrapping it.

### Oracles (sketch)

- A fake `docker inspect` of "self" plus a fake token-subtree registry →
  assert `ctl start` is called with `--target containerid:<devcontainer id>
  --scope container-shared --token <the exported token>` and the returned
  summary is stored exactly as `container-shared` numbers are today.
- The daemon-absent path: assert `os.wait4()` on the lane's own child becomes a
  `method: "rusage"` summary with `ru_maxrss * 1024` bytes and the correct
  key subset (no `damon`, `host.slice`, cgroup, or pressure data — i.e.
  `null`, never fabricated).

### Status — FIXED 2026-09-12 (RG-55 wave, package P4, `c37b6e94`), SPEC
`R-43i`

Both halves shipped as filed (RW-27b): daemon path via self container id +
token, scope always `container-shared`, disclosed DEVCONTAINER-WIDE;
daemon-absent path is `os.wait4()` on the lane's own child,
`method: "rusage"`, `memory.source: "rusage-maxrss"`,
`memory.peak_bytes = ru_maxrss * 1024`, `scope: null` (a design decision —
rusage measures via `wait4()`, not a cgroup read, so no contract `scope` value
is honest), everything else `wait4()` cannot supply left `null`, NEVER falls
back to a `BasicSampler` on this path.
`RESOURCE_SERIES_GETTERS`/`series_stats`/`_lane_stats`/
`build_footprint_manifest` needed zero code changes; `build_footprint_
manifest` gained one new `source` key, disclosed by `footprint`/`doctor`
only when it is `"rusage-maxrss"`. Live acceptance: this project's own
`footprint --write` (all five lanes bare-host) stopped refusing after one
real profiled run (see `CONSUMERS.md` "The footprint manifest" for the
transcript). Tests: `tests/test_run_gate.py` `TestBareHostProfilingWiring`
(rewritten, incl. both R-36h exception plants; recounted at the RW-46/S5
tip: 17 — B1/RW-43's rusage rewrite and RW-46b's floor_bytes wiring each
added more since RG-61's own "actually 7" correction) +
`TestFootprintVerbCLI.test_bare_host_rusage_run_makes_write_stop_refusing`.

**P4 final review repair (2026-09-15):** self-container discovery no longer
certifies a Docker object merely because `/etc/hostname` resolves as its
name. It requires a full 64-hex id and equality between this process's mount
namespace and the candidate's namespace read through bounded `docker exec`;
failure is disclosed as indeterminate and takes the rusage path. Rusage
duration now uses a monotonic interval instead of subtracting whole-second UTC
display stamps, and a `wait4()` failure preserves the earlier fallback reason,
adds its own reason, and truthfully reports that no profile was recorded.

## RG-58 — a bare-host lane declaring `stall_timeout` gets no warning at config-load time

**Provenance:** RG-55 wave P2 review round 1 S1/D5
(`run-gate-project/nyxloom-trove/reports/run-gate-WAVE-RG55-P2-REVIEW-round1.md`).
RW-23b (controller ruling) removed the misleading `stall_timeout` key from
the one lane that had it (`assay-r2`) and corrected its comment, but left
D5's own question — refuse, warn, or accept as documented-inert — unruled;
review round 2 confirmed "the concrete hazard is gone ... what remains is
a genuine open product question, correctly deferred."

### Mechanism

`run_bare_host_lane` (`run-gate.py`) is a plain `subprocess.run` with no
`ProgressWatch`, no `LogStreamWatch`, no timer of any kind; a
`stall_timeout` key on a `kind = "command"`/bare-host lane's config is
accepted at load and then silently INERT for the lane's entire run —
nothing bounds a stuck-but-still-running invocation the way
`stall_timeout` does on a real container/exec lane. A future bare-host
lane's author, copying a container lane's config as a template, can
declare `stall_timeout = "20m"` and reasonably believe it is enforced; it
is not, and nothing tells them so beyond a comment on a DIFFERENT lane.

### Proposed contract

D5's own three options, still open:
1. **Refuse at config-load** (exit 2) when a bare-host lane declares
   `stall_timeout` — loudest and safest, at the cost of breaking a config
   someone wrote believing the comment.
2. **Warn once** (at load, or via a `doctor` check mirroring `R-30a`'s own
   precedent for a similarly cheap, load-time-computable config-shape
   warning) naming the inert key and the reason, without refusing.
3. **Accept as documented-inert** — the RW-23b comment already states the
   rule on the one lane that had it; no further code change. Weakest
   guarantee: a comment is read only by someone who goes looking, and only
   on that one lane.

No option is picked here; this is the decision D5 raised and RW-23
explicitly did not rule on.

### Oracles (sketch)

- A bare-host lane config declaring `stall_timeout` → assert the chosen
  behavior (refusal at load naming the lane and key; or a `doctor`/load-
  time WARN naming both; option 3 needs no new oracle beyond the existing
  comment).

### Status — FIXED 2026-09-12 (RG-55 wave, package P4, `e698835f`), SPEC
`R-30c`

RW-27a: option 2 (warn, never refuse). A bare-host lane declaring
`stall_timeout` now gets ONE load-time `run-gate: WARNING lane <name>:
stall_timeout is inert on a bare-host lane` (`_validate_lane`) and a
matching `doctor` WARN (new "2d" per-lane check), both from the SAME
shared `bare_host_stall_timeout_inert_reason()` so the two surfaces cannot
drift apart. Config still loads; exit code unchanged; container/exec
lanes untouched. Tests: `tests/test_run_gate.py`
`TestBareHostStallTimeoutWarning` (3 tests — recounted at the RW-46/S5
tip; unchanged since RG-61's own "actually 3" correction).

## RG-59 — the live-run daemon-absent warning names the wrong cause ("produced unparsable stdout" instead of "container ... is not running")

**Provenance:** RG-55 wave P2 review round 1 S6; confirmed unchanged
through fix round 1 (explicitly deferred: "the LIVE-RUN warning's
wrong-cause text ... is UNCHANGED — deferred") and review round 2 ("S6 ...
still exactly as in round 1; I saw the same text on every probe this
round").

### Mechanism

When the `cgprofile-host-daemon` container is not running (today's
default state in this environment), `ProfilerClient._ctl`'s `docker exec`
fails; its stdout is empty/non-JSON, so the generic `json.JSONDecodeError`
branch fires and the LIVE-run warning reads: `run-gate: WARNING
profiling: \`cgprofile ctl version\` produced unparsable stdout (exit 1);
stderr: Error response from daemon: container <id> is not running — basic
in-lane sampling only`. The real cause is present only inside the
`stderr_tail` fragment, not named as the headline reason — a consumer has
to parse docker's own error text to understand what to do next.
`doctor`'s OWN daemon-absence text (a separate code path,
`run-gate.py`'s `cmd_doctor`) is already good ("profiler daemon not
running — basic in-lane sampling only (start it: cd
scripts/cgroup-profiler && ciu up)"); only the LIVE-run warning has the
wrong-cause text.

### Proposed contract

When `_ctl`'s `docker exec` failure's `stderr_tail` matches docker's own
"No such container" / "is not running" text, the live-run warning should
say so and name the remedy — the same text `doctor` already uses — rather
than reporting a generic "unparsable stdout", which should stay reserved
for an ACTUALLY malformed daemon response from a daemon that IS running.

### Oracles (sketch)

- A fake `docker exec` returning docker's real "... is not running"
  stderr with non-JSON/empty stdout → assert the live-run warning names
  "daemon ... not running" (matching `doctor`'s own wording), not
  "produced unparsable stdout".
- A genuinely malformed (non-JSON, non-docker-error) stdout from a
  RUNNING daemon → assert the existing "produced unparsable stdout"
  wording is preserved for that case.

### Status — FIXED 2026-09-12 (RG-55 wave, package P4, `b5e4a9c6`)

`ProfilerClient._ctl`'s `json.JSONDecodeError` branch initially matched
docker-owned stderr to tell a daemon-absent `docker exec` failure apart from
a running daemon's genuinely malformed response. **P4 final review repair
(2026-09-15):** the FIXED implementation now requires both a Docker-owned
prefix and specific missing/stopped-container wording. Exit 125 alone and a
prefixed permission/transport failure are indeterminate and never receive the
"not running ... ciu up" remedy; 126/127 retain their distinct broken-image/
PATH reason. `doctor` likewise distinguishes a failed `docker ps` from an
empty successful result. `daemon_not_running_reason()` remains the shared
wording only for positively established absence; "produced unparsable
stdout" remains the running-daemon malformed-output case.

## RG-60 — an exec lane's profiling session has no inflight/recovery record if the client dies mid-run

**Provenance:** RG-55 wave P2 review round 1 S13, code half (the doc half
— `SPEC.md` R-43f/R-43a claiming the token IS recorded for exec lanes —
is corrected directly in this close-out, not filed; review round 2: "The
*code* half ... is a new code path and correctly deferred: backlog.").

### Mechanism

`write_inflight_record` (`run-gate.py`) is called only from
`run_container_lane`; `run_exec_lane` writes no inflight record at all. A
container lane whose run-gate client dies mid-run leaves a recovery
record naming the profiling session (`profile_token`/`profile_daemon`/
etc.) so a later invocation can reconcile or clean it up; an exec lane in
the identical situation leaves nothing on disk for anything to recover or
reconcile against if the client process dies between starting the
daemon session and finishing it.

### Proposed contract

`run_exec_lane` gains the same `write_inflight_record` call
`run_container_lane` already makes, at the equivalent point in its own
lifecycle (after the profiling token/session is established, before the
exec begins), and the equivalent clearing call in its own success/failure
paths. The record's shape is already defined by the existing mechanism;
this wires it into the second lane kind that currently lacks it, not a
new design.

### Oracles (sketch)

- An exec lane run with profiling enabled → assert an inflight record is
  written before the `docker exec` begins and cleared in the `finally`,
  mirroring the existing `TestAwaitContainerProfilingWiring`-style
  coverage `run_container_lane` already has.
- A killed exec-lane client (simulated) → assert the inflight record
  survives on disk, matching the container-lane recovery path's existing
  behavior.

### Status — FIXED 2026-09-12 (RG-55 wave, package P4, `a6716422`), SPEC
`R-43a`/`R-43f` amended

`run_exec_lane` now writes the same inflight record `run_container_lane`
writes (schema/lane/container/container_id/owner/commit/worktree/
profile_token/profile_daemon/profile_session), written after the
profiling session (if any) is established and before the `docker exec`
begins, cleared in the same `finally` that finishes profiling —
unconditionally, profiled or not (RW-1's own rule: a client can die
mid-run either way). Not wired into `resolve_inflight`/re-attach — RG-60's
own scope is the record existing to be FOUND, not a new re-attach design.
Tests: `tests/test_run_gate.py` `TestExecLaneInflightRecord` (4 tests as
of the RW-46/S5 tip: record-exists-at-exec-time via a `Popen` spy, the
daemon-path-only `profile_session` compare (added by B2/RW-43), killed-
client survival, and profiling-disabled coverage). **S3 (round-1
review):** the killed-client test originally hand-wrote a payload with
`write_inflight_record()` and read it straight back — it never called
`run_exec_lane` at all, so it stayed green with this whole feature fully
reverted. Rewritten to mirror the container lane's own precedent
(`TestReattachAcrossADeadClient`): a REAL client subprocess against a
real (shimmed) exec-mode project, killed mid-`docker exec`, the record
read back from OUTSIDE that process — proven to fail when the write is
reverted.

**P4 final review repair (2026-09-15):** the container runner's foreign-record
branch originally printed “refusing” but returned the same `None` sentinel as
“no record,” so the caller immediately started a fresh container and overwrote
the record. It is now a terminal exit-2 refusal for live and `--fresh`
invocations; dry-run names that exact outcome and also stops there. Regression
tests assert no lane launch and byte-identical preservation of the record.

## RG-61 — SPEC/README/CONSUMERS/CHANGES/backlog documentation drift left over from the RG-55 wave (S14 remainder)

**Provenance:** RG-55 wave P2 review round 1 S14 (consolidated list); fix
round 1 explicitly deferred all of it beyond the B2/R-44d fix ("pure
prose/doc drift, no test pins them, and this round's time budget went to
the 5 blockers + the RW-23 items with real behavioural consequences
first"); review round 2 spot-checked the highest-value items and
confirmed each still present at the ACCEPTed tip ("S14 remainder ... I
spot-checked the highest-value items and they are indeed unfixed").

### Mechanism

Eight separate drift items, none affecting behavior, re-verified present
at this close-out's own starting tip (`f08080e7`):
1. `SPEC.md:555` and `:1660` cross-reference **`R-44`** for `doctor`'s
   "profiler" check; `R-44a`-`e` are entirely the footprint manifest, and
   `R-30` (Doctor) is untouched — the C7 deliverable (the `doctor`
   profiler check itself) has no rule id of its own.
2. `R-30` still says the summary counts "all four" statuses; the code has
   emitted a fifth, `INFO`, since before this wave.
3. The RG-53 SPEC amendment promised at this file's own RG-53 entry never
   landed (`R-33` untouched), and `SPEC.md:756` (`R-35a`) still states the
   now-false "scores `0/0` as 100% — a silent false green" (made false by
   RW-5's own 0/0 rework this wave).
4. `[profile]`/`[footprint]` are documented as prose only, nowhere as a
   structured key-by-key block — `CONSUMERS.md` (the adoption contract,
   which gives `[history]` and `[lanes.<n>.resources]` their own
   full-schema blocks) has no equivalent `[profile]` block; `RUN_GATE_
   PROFILE` is documented there as `off`-only, while `on`-over-lane-opt-
   out and the by-name-value refusal appear only in SPEC/`usage()`.
5. `CONSUMERS.md`'s `footprint --write` transcript is fabricated from the
   contract's golden fixture and shows an impossible run (all five lanes
   of this project are bare-host, so `--write` refuses, confirmed live);
   its column layout also does not match `print_footprint_report`'s real
   output.
6. `CHANGES.md`'s `[Unreleased]` header comment still reads "Verified
   empty as of 2026-09-11's release" above 100+ new lines added since,
   with no `__revision__` drift-marker bump note (every prior dated entry
   has one).
7. `usage()` (`run-gate.py`) omits `RUN_GATE_PROC_ROOT` while listing its
   sibling `RUN_GATE_CGROUPFS_ROOT`; `SPEC.md:178`'s lane-schema text
   still points the `profile` key at `R-43g` (it is `R-43h` — README
   already gets it right); `SPEC.md:50`'s "both had shipped in code"
   claim (`resources`/`cpus`) is inaccurate for the `cpus` half.
8. Backlog RG-53's own evidence cites a stale test-count delta, and this
   file's FIXED entries generally cite no commit hashes; LOG test-count
   claims in two places do not match the tests actually added.

### Proposed contract

A documentation-only sweep (no behavior change, no new tests beyond what
a prose fix needs) correcting all eight items in place, the same shape
C8's own revision-41 sweep used for the rest of this file family. Low
individual risk, moderate total size (eight file-shaped edits across
`SPEC.md`/`CONSUMERS.md`/`usage()`/`CHANGES.md`/this backlog file) —
better suited to its own small package or a documentation-sweep session
than folding into another wave's close-out.

### Oracles (sketch)

None needed beyond the existing prose-consistency review this class of
fix always gets — no behavior changes, so no new pytest coverage is
implied by fixing any of the eight items.

### Status — FIXED 2026-09-12 (RG-55 wave, package P4, this commit)

All eight items fixed in place: (1) new SPEC `R-30c` for `doctor`'s
profiler check; (2) `R-30`'s status-line count corrected to five
(`INFO`); (3) the RG-51 narrative's stale `0/0 -> 100%` text corrected to
describe RW-5's actual SKIPPED-verdict design (two spots); (4)
`CONSUMERS.md` gained full `[profile]`/`[footprint]` schema blocks and the
`RUN_GATE_PROFILE` `on`-override + by-name-refusal behavior; (5)
`CONSUMERS.md`'s fabricated `footprint --write` transcript replaced with a
real one from this project's own profiled run (RG-57 makes this possible
for the first time — see "The footprint manifest"); (6) the `[Unreleased]`
header comment corrected and every entry under it now names its own RG id
and the rev-42 bump; (7) `usage()` gained `RUN_GATE_PROC_ROOT`, the stale
`R-43g`/`R-43h` lane-schema cross-reference fixed, the "both had shipped
in code" claim corrected for `resources.cpus`; (8) this package's own five
FIXED entries (RG-57/58/59/60/61) got commit hashes above, and its own
LOG file's test-count claims were audited and TWO real mismatches were
found and corrected (`TestBareHostStallTimeoutWarning`: claimed 4,
actually 3; `TestBareHostProfilingWiring`: claimed 9, actually 7) — this
entry's own "physician heal thyself" invitation, taken literally. **These
two counts were true AT `c37b6e94`, not at any later tip** — round-1
review's own S5 caught this drift again (B2/RW-43's rusage rewrite and
RW-46b's floor_bytes wiring each added more `TestBareHostProfilingWiring`
tests after this correction was written); see the RG-57/RG-58/RG-60
entries above for the counts recounted at the RW-46/S5 tip. A test count
in prose rots the moment the next commit touches that class — treat every
number above as "true when written," not a live invariant.

## RG-62 — two pre-existing order-/timing-sensitive test flakes found live while gating P4 (RW-46)

**Provenance:** found live during RW-46/session 5's `assay-r1` gate
verification (3 attempts, 2 distinct failures, neither touching any file
this package's own diff modified). Filed here (this package's own
backlog) per this session's own dispatch instructions and the estate
convention that a tool's own defects, found while working in it, are
recorded in the tool's backlog — never worked around locally without a
record.

### Status — FIXED (tests only): developed 2026-10-07 in package RG-SMALL, integrated into main 2026-10-21 (INT-02); no production code change

The two flakes (named in `nyxloom-trove/reports/run-gate-WAVE-RG55-P4-LOG.md`, session 5):

1. `TestEstateBudgetTimeoutPairing::test_estate_pairing_sweep_is_alive` read a class-level `PAIRINGS_SEEN` list that the parametrized sibling tests filled, so its verdict depended on which siblings had run first (pytest-randomly): it silently SKIPPED when run first (a hollow guard) and failed `collapsed to [('ciu', 'tester-unified')]` when only some siblings had run. Reproduced deterministically before the fix with `-p no:randomly` and the order `[ciu]` then the aggregate. Fix: a pure `_pair(trove)` helper; the per-trove test asserts over it and the aggregate scans every trove itself. No shared state remains.
2. `TestHistoryEligibilityGuard::test_tree_state_is_sampled_before_the_lane_not_after` stamped `_started_monotonic = time.monotonic() - 4.0` and then let `finish_run_record` read the real clock, so any delay (host load) gave 4.001 != 4.0. Fix: the test freezes the clock `finish_run_record` reads (`run_gate.time` replaced by a stand-in whose `monotonic` is constant; every other attribute delegates to the real module). No sleep, no retry, no tolerance widening.

**Oracles.** Both tests, 20 serial runs each under `nice -n 19 ionice -c 3`: 20/20 pass; pairing class also 20/20; reversed order (aggregate first, aggregate after one sibling, flaky history test before the aggregate) all pass; 20 distinct `--randomly-seed` runs of both together all pass. Plant: a clock that is 1 ms off restores `assert 4.001 == 4.0`. Other tests that build `_started_monotonic` from `time.monotonic() - N` (for example near the `record_invocation` tests) were not audited for the same hazard; none of them failed in the evidence runs. Known unaudited follow-up on main: six such sites remain in `tests/test_run_gate.py` (around lines 12356, 13411, 13978, 14081, 14189, 18600).

## RG-65 — duplicate config-resolution defect merged into RG-47

This entry's independent 2026-09-18 reproduction and its worktree-only-lane
oracle are incorporated into [RG-47](#rg-47). The background wrapper's
reported exit 0 was wrapper behavior; it is not attributed to run-gate.

---

## RG-64 — caller-side lock checks can mistake queued container execution for a hang

**Provenance:** found live 2026-09-18 during dstdns Track B Wave B2 (same
six-package concurrent-container wave as RG-63), by a package (`p194-b2-io-fault`)
diagnosing why its own backgrounded gate run never produced a verdict.

### What's wrong

dstdns's own dispatch convention has each package take a caller-side
per-instance lock file (`/tmp/<repo>-<instance>-testrunner.lock`) before
running a gate, intended to serialize concurrent packages' access to a
shared `test-runner` container. Separately, `run-gate` itself always takes
its own internal exec lock (`<run-gate-state>-exec-<container>.lock`,
referenced elsewhere in this file as the RG-63 mechanism) before actually
touching the container. These are two independent locks with no relationship
enforced between them:

- A package holding the CONVENTIONAL lock is not guaranteed exclusive
  container access — a sibling package that never took the convention's
  lock (e.g. dispatched without that instruction, or simply not following
  it) can still be mid-execution via run-gate's own internal lock alone,
  and the first package's gate will queue invisibly behind it.
- Checking `fuser`/liveness on the CONVENTIONAL lock alone is therefore not
  a reliable way to distinguish "queued behind a real holder" from "never
  acquired, actually stuck" — it will only correctly diagnose contention
  when the actual occupier happens to also be using the same convention.
  The reporting package got a correct diagnosis once this way purely
  because that specific sibling used the convention too; it does not
  generalize, and the package's own BRIEF nearly propagated the false
  confidence forward to its successor before self-correcting.

The package's own concrete incident: a backgrounded `run-gate` invocation
held its conventional instance lock the entire time but produced ZERO
executed tests for 30+ minutes; the actual blocker was a sibling package
mid-run in the shared container holding run-gate's own internal exec lock
(`<run-gate-state>-exec-dstdns-98535c-test-runner.lock`), which the
conventional-lock check never surfaced.

### Why it matters

`run-gate`'s own internal exec lock is the only universally-taken,
authoritative signal of real container occupancy (it is architecturally
guaranteed by `run-gate` itself, not opt-in). Any dispatch convention, doc,
or agent guidance that tells a caller to check its OWN convention's lock as
a proxy for "is the container free" is checking the wrong thing — it can
report false negatives (looks free, isn't) whenever a sibling invocation
does not participate in that same convention.

### Proposed fix

- Document explicitly (in `run-gate`'s own docs, and in any consumer's
  dispatch guidance) that `<run-gate-state>-exec-<container>.lock` is the ONLY
  authoritative liveness signal for a shared container, and that a
  caller-side convention lock is a scheduling nicety, never a substitute.
- Consider whether `run-gate` should expose a documented, first-class way
  to query current exec-lock holder/queue depth directly (rather than a
  caller having to `fuser` a raw lock file path and interpret PIDs itself),
  so consumers don't need to reason about lock internals at all.
- Not fixed by this session; dstdns's own dispatch prompts/BRIEFs should be
  corrected to check the internal exec lock, not the convention lock, when
  diagnosing "is my gate actually queued or stuck" — a dstdns-side action
  item, tracked in that project's own controller record.


### Status — FIXED 2026-10-04 (rev 51)

`run-gate status [--worktree PATH] [--json]` reads the selected project's
inflight records, maps `<run-gate-state>-exec-<container>.lock` device/inode
pairs to `/proc/locks` holders and waiters, and reads the shared Docker
admission object, live tickets, owner/deadline labels, and tombstones. A
controlled regression oracle holds only the internal exec lock; status reports
its holder without creating a caller-side wrapper lock. Unreadable sources
produce a partial JSON document and ERROR/2, never an empty result.

## RG-63 — an assay lane's `LANE_TIMEOUT` budget appears to include exec-lock queue-wait time under multi-package contention, not just execution time

**Provenance:** found live 2026-09-18 during dstdns Track B Wave B2, six
concurrent T1 implementer packages sharing ONE `test-runner` container
(`dstdns-98535c-test-runner`). Filed here per the standing convention (a
tool defect found while working in it goes in the tool's own backlog, not
worked around locally).

### What's wrong

A package's (`p195-b2-ctl`) `assay` lane failed `BUDGET_EXCEEDED/LANE_TIMEOUT`
("the lane-wide deadline expired") against its declared `budget = "30m"`.
The run-gate log for that attempt shows it first blocked on a SECOND,
finer-grained lock before the mutation run itself began:

```
run-gate: lane 'assay': waiting for container 'dstdns-98535c-test-runner' —
another gate holds <run-gate-state>-exec-dstdns-98535c-test-runner.lock
```

five other T1 packages' own gates/assay lanes were concurrently contending
for the same shared container's exec lock at that moment. The package's own
after-the-fact measurement (not run-gate's own diagnostics, which don't
surface this breakdown): `main`'s history for this lane runs in ~450-470s;
this attempt ran 1887.6s against the 1800s (30m) budget — and the lane's own
footprint recorded 1.19 cores avg sustained (i.e. genuinely executing, not
merely parked once it started) plus 158.5s stalled on memory (full). Whether
the exec-lock queue-wait itself is counted inside the 1800s deadline, or the
deadline only started once execution began (making the ~4x overrun purely
instrumentation+memory-stall cost), is not something either the log or the
`.assay/progress-*.jsonl` heartbeat distinguishes — the package correctly
declined to assert either reading and is retrying the lane alone instead.

### Why it matters

RG-36 (fixed) added progress-file disclosure so a genuinely-slow mutation
lane's health can be judged from candidate-rate/ETA rather than a guessed
wall budget — but that's about the lane's OWN execution taking long. This is
a different failure shape: a healthy, normal-duration lane can be pushed
over its fixed budget purely by how many OTHER packages are queued on the
same shared container's exec lock, with no signal distinguishing
"contention ate my budget" from "my mutation run is genuinely slow this
time" in the lane's own output. On a host running several concurrent
gate-dispatched packages against one shared container (this project's own
normal multi-package wave pattern), this makes `LANE_TIMEOUT` an
ambiguous verdict rather than a real judgment.

### Proposed fix

- Emit the exec-lock acquisition wait duration explicitly in the lane's own
  log/progress output (e.g. `run-gate: lane 'assay': exec lock acquired
  after 812s wait`), separate from execution time, so a reader (human or
  agent) doesn't have to reconstruct it from `main`'s history and the
  lane's own footprint sampling.
- Consider whether the `LANE_TIMEOUT` deadline should start counting only
  once the exec lock is actually acquired (execution time only), rather
  than from lane invocation (which bundles in an unbounded, contention-
  dependent queue wait) — or, if deliberate, document that choice explicitly
  so a BUDGET_EXCEEDED verdict's cause is knowable without independent
  forensics.
- Not fixed by this session; not touched by any Wave B2 package's own diff.

### Update 2026-09-18 (same day, later) — a THIRD attempt on a genuinely quiet host also timed out; the pure-contention explanation is likely wrong, or at least incomplete

The same package (`p195-b2-ctl`) retried this lane a third time, deliberately timed against a host with `some avg10=0.14` memory PSI (confirmed quiet, no other package's docker exec active at launch) — and it **still** hit `BUDGET_EXCEEDED/LANE_TIMEOUT`, this time recording only **0.36 cores avg** (i.e. genuinely NOT CPU-bound this run, unlike attempt 1's 1.19 cores avg). The package's own corrected diagnosis, arrived at by abandoning its own earlier (more convenient) contention explanation once the evidence stopped fitting it: `test-runner` runs a *superset* of the paths this lane covers in 535s, while `assay` covers *fewer* paths and still exceeds 1800s — and the lane's own ~450-470s historical baseline predates roughly a week of six Wave B2 packages each adding tests to the very suite this lane instruments. The working hypothesis is that the instrumented suite has organically outgrown its 30-minute budget over the course of the wave, independent of any single package's diff (the reporting package's own statement coverage in the measured modules has zero delta, confirmed via AST comparison) and independent of concurrent-exec-lock contention (this attempt's low core-average argues against CPU contention specifically, though it doesn't rule out I/O-level contention the controller's own host-wide PSI checks that same day did still show elevated).

**The decisive experiment — running this exact lane against `main` (no package's diff applied) on an equally quiet host — is named but was deliberately NOT run**, correctly left to whoever owns the shared config (the controller, or this backlog's resolver) rather than a package agent altering shared infrastructure to explain away its own gate. Recorded here rather than left only in the dstdns session record so the next person to hit this (in this project or another consumer) has both data points (contended AND quiet-host timeouts) rather than re-deriving the contention half of the story from scratch.

**Sharpened proposed fix**: in addition to the exec-lock-wait disclosure above, a `budget` that hasn't been re-measured against a growing instrumented suite is exactly the "unbounded budget by convention" shape RG-36 was partly written to close — worth checking on this project's own next assay-lane budget review whether `[lanes.assay]`-shaped budgets anywhere in this estate are still sized against a stale baseline. Not fixed by this session.

### Update 2026-09-18 (same day, later still yet again) — likely the actual root cause: an R2 lane re-runs its FULL R1-scoped argv once PER MUTATION CANDIDATE, so a slow baseline argv multiplies straight past any budget

A third package in the same wave (`p195-b2-ctl`/P201) measured, rather than guessed, the actual per-candidate cost of one of its own R2 lanes (`p201_controller_main`): the lane's declared argv (inherited from its R1 baseline) takes **533s to execute once**. assay's R2/mutation mode re-executes that SAME argv once per surviving-candidate probe — ten mutants at ~533s each is **~90 minutes of real, necessary work** against a 20-minute budget. This is not a queue-wait artifact and not a stale-budget artifact: it reproduces on an uncontended lane, with a budget that was never touched, purely because the declared per-mutant test command is broad (the whole R1 target set) rather than narrow (just the fast unit tests that actually exercise the mutated lines). The package's own conclusion, which reads as the most concrete, actionable explanation of the whole RG-63 thread to date: **this class of `BUDGET_EXCEEDED` is not fixable by tuning `budget` or `max_mutants`** — the fix has to be a narrower per-mutant argv declared at the lane level, so each candidate's re-run cost is seconds, not many hundreds of seconds. Everything in this backlog entry's four earlier updates (queue-wait ambiguity, "suite outgrew its budget," the LANE_TIMEOUT-vs-`assay.toml`-budget mismatch) is consistent with — and possibly fully explained by — this same underlying mechanism: R2 lane argvs across this wave were declared by copying the R1 lane's own (broad, whole-module) argv, and multiplying any broad argv's runtime by a double-digit candidate count was never going to fit a 20-45 minute budget regardless of what number is in the config.

**Sharpest proposed fix yet**: document explicitly, wherever R2/mutation lane declaration is taught (this project's own lane-authoring docs, `nyxloom` AUTHORING.md's R2-lane guidance, or both), that a mutation lane's argv must be scoped to the FASTEST test subset that still exercises the mutated code — never simply copy-pasted from the R1 lane's own (whole-module, broader-coverage) argv — and that `budget` should be sized as `candidate_count × per-candidate-argv-runtime × safety-margin`, not picked independent of that arithmetic. Consider whether `assay` itself could warn (not block) at lane-declaration or first-run time when a lane's own measured per-candidate cost times its candidate count would obviously blow its configured budget, so this is caught before a wasted 20-90 minute run rather than after. Not fixed by this session.

**CORRECTION 2026-09-18 (same day, later) — the 533s figure above was contention-inflated; re-measured on a quiet container at 70s.** The SAME package re-measured the SAME 17-file argv once host contention had eased: 70s, not 533s — a ~7.6x difference. Ten candidates at 70s each is ~12 minutes quiet, comfortably inside a 20-45m budget without any narrowing at all. **This materially changes the conclusion above**: the per-candidate-argv-cost mechanism is still real and mathematically sound (multiplying any argv time by candidate count is a genuine cost, and narrowing the argv is still a correct, independently-verified improvement — see below), but it was NOT, on its own, sufficient to explain the original 90-minute-vs-20-minute gap this update reported. Contention was the dominant term in that specific measurement, putting this finding back closer to this entry's ORIGINAL 2026-09-18 hypothesis (queue-wait/host-load inflating a lane's effective per-candidate cost) rather than superseding it. **The corrected picture: both mechanisms are real and compound** — a broad argv makes each candidate more expensive, and contention makes each candidate more expensive on top of that; neither alone was "the" root cause. Any downstream fix (dstdns's own D-498, this session) that narrowed an argv anyway remains a real, valid improvement (verified via branch-coverage-equivalence, not just line-coverage, catching a partial-arc regression a naive narrowing would have silently introduced) — narrowing an argv is good practice regardless of which mechanism dominates on a given run. But do not carry forward "argv breadth alone explains BUDGET_EXCEEDED" as settled; both this entry's contention-based updates and its argv-based updates are each partial explanations of the same wave's failures.

### Update 2026-09-18 (same day, later still) — a fourth data point: raising the assay-level `budget` had ZERO effect, pointing at a separate, un-configured timeout surface

A different package in the same wave (`p196-b2-db-ops`) hit `BUDGET_EXCEEDED/LANE_TIMEOUT` on its `worker_db_main_r2_compare` lane after having ALREADY raised that lane's own `assay.toml` `budget` from 20m to 45m specifically to get ahead of this class of failure (commit `5c3c8222`, disclosed and reasoned, not a cover-up). The run still failed at **~21.7 minutes elapsed** (`.assay/progress-worker_db_main_r2_compare.jsonl`: `end` event at `elapsed_s=1256.8`, `verdict_written` at `elapsed_s=1302.8`, `exit_code=4`, `reason_code="LANE_TIMEOUT"`) — well under half of the newly-configured 45-minute (2700s) budget, and the progress file shows all 13 declared mutation candidates actually ran to individual completion (9 killed, 3 survived, 1 internally bucketed `budget_exceeded`) before the overall verdict was still stamped as budget-exceeded.

This is a sharper data point than either of the two above: it isn't ambiguous between queue-wait and execution time, because the number that mattered here (~21-22 min) did not move at all when the package doubled-plus its own `assay.toml` lane budget. That strongly suggests `LANE_TIMEOUT` as a *reason_code* is being enforced by a **separate timeout surface** the `assay.toml` per-lane `budget` field does not control at all — most likely a run-gate exec-lock/wrapper-level env var or config default (plausibly literally named something like `LANE_TIMEOUT`) that sits outside `assay.toml` and was never touched by either package's own budget bump. If so, every package's per-lane `budget` increase this wave (P196's 20m→45m, and any other package's similar move) has been sizing a knob that isn't the one actually cutting the run off — worth checking directly against the run-gate/exec-lock source for a hardcoded or separately-configured ~20-minute default before assuming any `assay.toml` budget value is load-bearing for this failure mode at all. Not fixed by this session; P196 was asked to investigate which config surface is actually enforcing the cutoff and report back.

**1. `TestEstateBudgetTimeoutPairing::test_estate_pairing_sweep_is_alive`
is order-dependent.** `PAIRINGS_SEEN` (a class-level `list`) is populated
incrementally by the class's OTHER, parametrized test
(`test_consumer_timeouts_never_cut_lanes_short`, one instance per sibling
`nyxloom-trove/nyxloom.toml` found under `RUN_GATE_DIR.parent`) as each
instance runs; the aggregate test then asserts `len(PAIRINGS_SEEN) >= 3`.
This implicitly assumes ALL parametrized instances run to completion
BEFORE the aggregate check — true only under pytest's default
definition-order collection. `pytest-randomly` 5.0.0 is installed and
active for this project's own `tests -q` invocation (no `-p no:randomly`
anywhere in this repo's pytest config or in the `selftest`/`assay-r*`
lane argv), so EVERY invocation gets a fresh random seed and CAN place
the aggregate test before enough of its sibling instances have run,
under-counting `PAIRINGS_SEEN` and failing an otherwise-healthy estate.
Reproduced directly: `python3 -m pytest tests/test_run_gate.py -k
TestEstateBudgetTimeoutPairing -q` run 3 times in immediate succession —
PASS, PASS, FAIL (`estate-wide pairing collapsed to
[('nyxloom', 'tester-unified'), ('ciu', 'tester-unified')]`) — same code,
same tree, different random seed each time. **Prescription:** either
(a) make the aggregate a `pytest.fixture(scope="class", autouse=True)`
teardown (runs after every test in the class regardless of order), or
(b) mark the parametrized test and the aggregate with an explicit
`@pytest.mark.order` (pytest-order) / a session-scoped fixture ensuring
collection order, or (c) simplest: pin `-p no:randomly` for this one test
module/class via a local `pytestmark`. Not fixed by this session
(out of P4's RG-57..61 scope; not touched by this package's diff).

**2. `TestHistoryEligibilityGuard.test_tree_state_is_sampled_before_the_
lane_not_after` is a floating-point timing flake under host load.**
`rec["_started_monotonic"] = time.monotonic() - 4.0` then asserts
`duration_seconds == 4.0` exactly — observed failing as `4.001 == 4.0`
during a loaded moment on this shared host (this session's own gate
attempts + sibling RG-55 packages' concurrent pytest/gate runs).
**Prescription:** `pytest.approx(4.0, abs=0.05)` or similar tolerance,
matching this suite's OWN `pytest.approx` precedent used elsewhere for
timing-derived assertions. Not fixed by this session (same reasoning as
above).

Both are genuine, reproducible, PRE-EXISTING defects — neither is new,
neither touches code this package's diff modified, and both were
confirmed non-deterministic (pass on a retry) before being recorded here
rather than "fixed" by silently retrying past them without a trace.

## RG-55/P5 — run-gate v1.1 transport, watch, placement, and admission seams

**Provenance:** RG-55 plan D-6 and D-17..D-30; controller rulings RW-29..
RW-35; interface contract v1.1 §8. This row is the implementation record for
the policy author, daemon-watch consumer, transport seam, placement requests,
and R-45 bounded headroom wait delivered by P5. It does not close RG-56.

### Mechanism

The run-gate client currently reaches the optional cgprofile daemon only by
`docker exec`, samples progress in-process, leaves placement to the ambient
Docker/systemd parent, and applies its older slice-memory check before a
lane starts. Those separate paths cannot consume the v1.1 daemon's socket
carrier, streaming watch, or read-back placement. The old slice-memory check
also lacked the bounded R-45 disclosure behavior. Cross-worktree atomic
reservation remains a separate RG-56 problem; P5 does not implement that
registry protocol.

### Proposed contract

Add one validated `[profile]` transport choice (`auto`, `exec`, or `socket`)
and socket path, with `auto` selecting the socket only after a successful
version probe and otherwise using the existing exec carrier. Build one
contract request and parse one contract response behind both carriers.
Author the daemon policy from the lane's progress stream and stall settings;
consume one streaming `ctl watch` per session, falling back to the existing
in-process watch without changing a verdict because profiling is unavailable.
For exec and bare-host lanes, request a derived or declared memory placement,
record the daemon's applied result, and hold a token-bearing wrapper outside
the lane body until the daemon confirms the leaf and read-back limits. An
explicit placement refusal or absent/malformed/looser read-back aborts and
reaps the wrapper and returns an infrastructure refusal before any lane body
or mutation candidate executes; it is not a candidate verdict. If the profiler
or transport is unavailable before returning a placement result, retain the
disclosed R-36h fallback. Before starting a daemon-backed lane, read `ctl host` and wait,
bounded by `admission_wait`, while the gates slice lacks 10% headroom for the
lane request; after the bound, proceed with one warning. Never turn host load,
daemon reachability, transport failure, or profiling data into a lane verdict
(R-36h); only the declared stall policy may take the existing stall exit path.
Ephemeral containers resolve their gates parent from the environment's
`cgroup_slice`, then `cgroup_slice_env`, then the required
`CGROUP_PARENT_DEV_GATES`; an absent selected source refuses before launch.
History schema remains 2 and gains nullable `watch` and `placement` fields.

The no-daemon fallback is cadence-aware: a `plan` event arms
`max(300s, 3 * expect_next_event_within_s)` even before the first candidate,
and the automatic idle clock pauses while host memory PSI `full avg10` is
above 5. An explicit `stall_timeout` retains its existing semantics. A watch
reader that exits is retried once; a second failure falls back in-process, and
an ended stream without a verdict is never itself a lane verdict.

### Oracles (sketch)

- Assert every socket request against the v1.1 request goldens byte-for-byte;
  exercise auto fallback, explicit carrier failures, and doctor/dry-run
  disclosures.
- With a fake daemon stream, assert readings update the inflight record,
  `killed` follows the existing stall exit path, `reported` warns once, and
  an idle stream reattaches once before the in-process fallback.
- Assert declared and manifest-derived placement requests, host-cap ceiling,
  placement read-back, and throttling warning for exec and bare-host lanes.
  A refusal or invalid read-back must abort/reap the wrapper before the body
  and produce no candidate verdict; ephemeral Docker argv uses the gates slice.
- With a fake host registry/clock, assert immediate admission, wait-then-
  proceed after pressure clears, bounded proceed with one warning, and that
  dry-run never waits. At CLI level, cover all three lane modes: report
  `would-wait` from read-only probes without sleeping, reserving, starting a
  profiler session, or starting the lane. Re-prove schema-2 history
  round-trips with both new nullable fields and run the complete R1/R2/R3
  gates before release.

### Status — FIXED in P5 implementation; final status closes with the P5
R1/R2/R3 evidence and release.

### Update 2026-09-18 (same wave, sixth package) — a fifth data point corroborating the ORIGINAL queue-wait-inside-the-budget-clock hypothesis, with a nuance: partial real progress before the aggregate clock still tripped

A sixth package in the same wave (`p199-b2-io-main`) hit
`BUDGET_EXCEEDED/LANE_TIMEOUT` on its `worker_io_main_r2_compare` lane
(`python:compare-swap` over two small target files, only 8 total
candidates — nowhere near `max_mutants=200`, so this was never a
candidate-volume problem). The verdict bucketed **2 killed, 1 survived,
5 `budget_exceeded`** — i.e. real, individual candidate execution
genuinely happened and completed for 3 of the 8 (one of them a genuine,
non-equivalent surviving mutant, later fixed with a new test), yet the
LANE still tripped `LANE_TIMEOUT` overall. The lane's declared aggregate
`budget` was `"60m"`; the invoking host-side `run-gate` process itself
had been launched (and left legitimately queued on the shared
container's exec lock, `<run-gate-state>-exec-<container>.lock`, contended
by five OTHER concurrently-dispatched packages in this same wave) hours
before assay ever got a chance to execute a single candidate. Re-running
the SAME lane once the exec lock actually freed up (assay's own
`--resume` picking up from `.assay/mutation-state/`, only re-testing the
one candidate whose source had changed via the fix) completed normally,
comfortably inside budget.

This is a straightforward, low-ambiguity corroboration of the entry's
ORIGINAL 2026-09-18 hypothesis (queue-wait counted inside the lane-wide
deadline, not just execution time) — it does not by itself distinguish
between "the deadline clock starts at host-side process launch" vs.
"starts at container-exec-lock acquisition", since both readings predict
the observed outcome here equally well. The nuance worth recording
separately from the other data points in this thread: **partial genuine
completion (3/8 candidates individually judged, including a real
survivor) can still end in an aggregate `LANE_TIMEOUT`** — so seeing SOME
real candidate outcomes in a `BUDGET_EXCEEDED` verdict's bucket counts is
not, by itself, evidence against the queue-wait-inside-budget mechanism;
a reader should not conclude "the lane was genuinely almost done" just
because a few candidates completed before the clock tripped. Not fixed
by this package's diff (same reasoning as every other update in this
thread) — filed as a note per the standing convention (a second/Nth
reproduction of the SAME underlying defect goes here, not a new entry).

### Status — FIXED 2026-10-04 (rev 49): the hard assay budget starts after admission, following shared-infra and exec-runner locks. Lock-wait time no longer consumes the execution budget.

## RG-66 — no pass-through for assay's `--reuse-from` / `--rejudge`

**Provenance:** found in dstdns 2026-09-30 (R2 campaign planning, `nyxloom-trove/decisions.md` D-569..D-573, dstdns@682c7ef4); run-gate 23.9.2.dev305, assay 7.2.0.

**Observed:** `build_assay_inner` (`run_gate.py` ~l.6250-6340) constructs the assay argv from the lane declaration plus a fixed set of flags (`--resume --progress --state-dir`, base, verdict). The request surface (`run-gate <lane> [--worktree] [--allow-dirty] [--base] [--fresh]`) has no way to add assay's `--reuse-from PRIOR_VERDICT` (assay 7.1.0, B106, provenance-safe reuse of killed native mutants) or `--rejudge ID` / `--rejudge-outcome` (assay 5.2.0, B091). Assay 7.1+ selective reruns therefore cannot be driven through the gate; the only routes are invoking `assay run` by hand (a manual path AGENTS.md 4.9 forbids) or a custom lane.

**Why run-gate owns it:** run-gate owns the argv of an assay lane and refuses unknown flags; a consumer cannot append to it.

**Proposed contract:** explicit, named request flags (for example `--reuse-from PATH`, `--rejudge ID` repeatable, `--rejudge-outcome BUCKET`), each valid only for `kind = "assay"` lanes that declare R2, refused by name elsewhere, and forwarded verbatim. `--reuse-from` paths must be resolved into the container namespace (the verdict must be readable inside the lane's environment). Bump the `ASSAY_FLAG_FLOOR` to the release that knows the flags when used, refusing by name otherwise. The reuse source and rejudge ids must appear in the run record so history shows the run was selective.

**Oracles:** `--dry-run` shows the forwarded flags; a command lane given `--reuse-from` refuses; a judge older than the floor refuses at construction; a controlled wrong implementation that forwards the flags for every lane kind must fail the refusal test.

**Spec owner:** SPEC (assay lane argv construction, R-38).

### Status — FIXED 2026-10-04 (rev 49). Run-gate forwards `--reuse-from`, repeatable `--rejudge`, and `--rejudge-outcome` only to assay lanes, validates the reuse path inside the judged worktree, records the request, and enforces the 5.2.0 judge floor.

## RG-67 — no per-environment invocation limit; composite lanes do not declare their runners

**Provenance:** found in dstdns 2026-09-30 while carving P220, which adds a second runner container (`test-runner-ui`); `nyxloom-trove/decisions.md` D-573.

**Observed:** RG-39 (FIXED, `acquire_exec_lock`) serializes exec-mode invocations per resolved container with a blocking exclusive lock. Two gaps remain. (1) There is no declarable limit N per environment: a runner that can safely host two lanes is either exclusive (N=1) or unguarded, and consumers add their own whole-invocation `flock` (dstdns GUIDE section 1) to get a cap. (2) A composite lane (`[lanes.gate]`, `environment = "host"`) does not declare which runner environments its members use, so a consumer wrapping the composite in one flock over-holds: it blocks a concurrent lane that only needs the second runner, since run-gate cannot tell the wrapper which locks the composite will take.

**Why run-gate owns it:** it is the only component that knows, at resolution time, which container each member of a composite will execute in.

**Proposed contract:** (a) an optional `max_concurrent` per environment in `run-gate.toml` (default 1, preserving RG-39), implemented as N lock slots keyed by container. (b) `run-gate <composite> --dry-run` and `--list` print the transitive set of environments the composite's members use, and run-gate takes each member's exec lock itself, so a consumer needs no outer flock for correctness. Keep the RG-39 ordering rule (fixed global order) to avoid ABBA.

**Oracles:** with `max_concurrent = 2` a third invocation blocks and two run; a composite using runner A does not block a lane using runner B; `--dry-run` lists the composite's environments; a controlled wrong implementation that keeps a single global lock must fail the second-runner test.

**Spec owner:** SPEC R-41 (exec lock).

**Consumer evidence (dstdns 2026-10-01, `dstdns@5cf2ed55`, decisions D-619/D-620):** the operator authorised two concurrent gates on the shared `dstdns-98535c-test-runner`: the container ceiling is 3000M, a mock suite peaks at about 1.3–1.5 GB and uses about 0.9 cores, the host has 8 cores, and CPU PSI was about 5–8%. Six gates were queued behind N=1. A caller-side two-slot semaphore did nothing alone, because R-41's exec lock kept the second run "waiting for container". The working consumer workaround, `scripts/gate-slot.sh`, gives slot 2 its own `RUN_GATE_LOCK_DIR`. That is safe there only because the project declares no RG-20 shared-infra locks; under a project that declares them, the knob would also silently split the shared-infra mutex. This hazard is the strongest argument for (a): `max_concurrent` keyed per container, which leaves the shared-infra locks single. A second gap belongs with (a): with N>1, the per-invocation resource profile (RG-27 history, `footprint`) measures a container cgroup shared by both runs. Either record `concurrent_with` in the history entry, or refuse `footprint --write` from a run that overlapped another.

**Consumer evidence, 2026-10-03 (dstdns tooling-boundary pass, `dstdns/docs/proposals/TOOLING-BOUNDARY-2026-10.md`).** Three further facts for whoever builds this:
- **The workaround has two latent defects that a native cap would not.** `dstdns/scripts/gate-slot.sh:44,47` treats a wrapped command's exit 75 as "slot busy" and silently re-runs the whole gate, because run-gate passes the lane's own status through (R-04/RG-11). And `:41` gives slot 2 a fixed `RUN_GATE_LOCK_DIR=<run-gate-state>-slot2` that is not keyed by instance. Two different projects or instances using the same wrapper would share one slot-2 exec-lock namespace.
- **The cap now has three hand-maintained homes in the consumer:** the wrapper's slot count, the D-570/D-636 decision records, and the runner's `mem_limit` sizing comment (`tools/test-runner/ciu.defaults.toml.j2:43-45`). Under (a), the count would live once, in `run-gate.toml`, next to the environment it bounds.
- **Placement of the count.** (a) should apply to `mode = "ephemeral"` environments too, not only exec. R-29's memory admission cannot see the gates slice from the devcontainer, where every gate is launched. Live 2026-10-03: `/proc/self/cgroup` reads `0::/` and `/sys/fs/cgroup/dev.slice` is absent. R-29 therefore degrades to "admission by shared-infra rules only", and the only working bound on concurrent ephemeral lanes is a count (until RG-56 admits through the profiler daemon). Proposed: `max_concurrent` (default 1 for exec; default unbounded for ephemeral) per environment, enforced as N slot locks keyed by container for exec and by environment name plus project for ephemeral.
- **v8 conflict to resolve.** SPEC-V8 S16.5.7 says an exec target is used by one lane at a time "and a project that wants two lanes inside one container at once has no way to say so". Proposal §4.10 gap 18 adds "revisit only with a real consumer". dstdns is that consumer (D-619/D-636). The recommended resolution (dstdns memo, Q2): keep S16.5.7 for v8, and move dstdns's hermetic lanes to ephemeral environments (RG-73). Then N>1 is needed only as a v7 bridge for the exec runner. The ephemeral-environment count (third bullet) is needed in v8 as well, as the S16.6.1 fallback where the slice cgroup directory is invisible.
- **v8: absorb** (as S16.6's count fallback; exec N>1 stays v7-only).


**Amendment 2 (2026-10-03, dstdns D-658 rulings; SPEC-V8 draft.9 splits v8.0 from v8.1; still not built):** the v7 build of RG-67 (a per-environment count) is unchanged. Its **v8 absorption moves to v8.1**: v8.0 keeps an exec target at one lane at a time (S16.5.7) and has no per-environment count, and ephemeral concurrency is v8.1's admission (SPEC-V8 S21: gap-free name tickets, a byte budget, `unreadable_policy = count` only for unreadable facts, one switch `[ciu] admission`, default off). The max_concurrent oracle joins the v8.1 parity set.

**Amendment 3 (2026-10-03, dstdns D-661; SPEC-V8 draft.10 S21; still not built):** Amendment 2's claim that the v8 absorption moves to v8.1 is **superseded**. The daemon-wide cap on concurrent gates is **8.0**: SPEC-V8 S21's count mode (gap-free name tickets `ciu-res-gates-<n>` with tombstones, the published object `ciu-admission-<g>` carrying `tiers.gates.max_concurrent`, `ciu host admission set|show`, deadline and group reaping), behind the grouped switch `[admission] enabled` (default `false`). The v7 build of RG-67 (a per-environment count) is unchanged, an exec target stays at one lane at a time (S16.5.7), and only the byte budget (warm-set charge, `usable`, PSI, floors, the stack placeholder) stays v8.1. The `max_concurrent` oracle (`max_concurrent = 2`: a third invocation blocks, two run) is carried into the **8.0** parity set, run with admission enabled and the limit published, across two worktrees on one Docker daemon. dstdns retires its `gate-slot.sh` wrapper (D-570/D-636) at its gate cutover, in the same commit that enables admission and publishes the limit (SPEC-V8 Appendix A step 8).

**Amendment 4 (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11; still not built):** the daemon-wide cap that dstdns needs is **RG-80** (the count mode of SPEC-V8 S21, Docker-name tickets), not this entry: Amendment 3's sentence "dstdns retires its `gate-slot.sh` wrapper at its gate cutover" is superseded by D-666 (retire it **before** v8, by RG-80), and the `max_concurrent = 2` oracle that Amendment 3 carried into the 8.0 parity set belongs to RG-80's oracle 1. What stays here is (a), a per-environment N for **one persistent exec runner** that several lanes share, as a v7 feature for a consumer that has such a runner; dstdns no longer has one, because every worktree owns its own runner (D-647 #2, D-666: Mode A, judging in main's runner, is retired), so the 'consumer evidence' above (a shared `dstdns-<id>-test-runner` hosting two gates) describes the retired mode. (b) (composite lanes declare their runners) is unaffected. v8 keeps S16.5.7 (an exec target serves one lane at a time) and absorbs the daemon-wide count as S21.4.5 (RG-80), not as a per-environment count.

**Amendment 5 (2026-10-03, dstdns D-667; controller ruling on the r5 review §9.3 and §10 Q3): (a) is WITHDRAWN.** The per-environment N > 1 for one shared exec runner has no consumer since D-666 (dstdns, its only consumer, runs one runner per worktree; Mode A is retired) and it contradicts SPEC-V8 S16.5.7 (an exec target serves one lane at a time), so it would be a v7-only feature with nothing to port. It leaves run-gate's Phase A build list (proposal N24, D-651 Q2). The daemon-wide cap is RG-80. This file has only OPEN and FIXED statuses, so the entry stays **OPEN for (b)** (composite lanes declaring their runners, kept only while a composite consumer remains) and its index row says (a) is withdrawn; if (b) is also dropped the entry should be closed by a later note rather than deleted.

### Status — FIXED 2026-10-04 (rev 49) for the remaining composite item. Native `kind = "sequence"` declares ordered member lanes; run-gate resolves each member runner and runs serially under one composite invocation. D-667 withdrew per-environment N; no such cap was built.

## RG-68 — `footprint` ignores completed FAIL runs

**Provenance:** found in dstdns 2026-09-30 (first-run budget calibration for new R2 lanes, D-572 section 3).

**Observed:** `build_footprint_manifest` (`run_gate.py` ~l.3974-3990) distills PASS plus history-eligible entries for the numeric series; a lane whose only completed runs are FAILs (for example an R2 lane that finished with surviving mutants) is omitted from the manifest ("absent means unknown"), though `completed_runs` counts fails. A red first run of a new lane is a full, valid resource measurement (peak RSS, CPU, wall-clock), yet `run-gate footprint` reports nothing, so the consumer's first-run budget has nothing to calibrate against until a run goes green, which for a mutation lane may take many runs.

**Why run-gate owns it:** it owns the profile store and the eligibility rule.

**Proposed contract:** keep PASS as the default population for the committed manifest, but let `footprint` (report mode) include completed FAIL runs whose profile is complete (a measured `resources`, run reached its natural end, not timeout/kill/infra error), labelled `outcome=FAIL` in every line, and add a flag (for example `--include-failed`) for the manifest write so the choice is explicit. A TIMEOUT or aborted run stays excluded (its peak is a floor, not a measurement).

**Oracles:** a lane with one completed FAIL and no PASS reports a measured footprint under `--include-failed` and stays omitted without it; a killed run is never included; a controlled wrong implementation that includes timeouts must fail.

**Spec owner:** SPEC R-44 (footprint manifest).

### Status — FIXED 2026-10-04 (rev 49). `footprint` can include history-eligible completed profiled FAIL runs with explicit `--include-failed`; timeout, abort, dirty, infrastructure, and unprofiled runs remain excluded.

## RG-69 — `footprint --write` has no per-lane mode: a package cannot record one new lane's footprint without regenerating the whole tracked manifest

**Provenance:** found in dstdns 2026-09-30, P224 (adds a lane); `nyxloom-trove/decisions.md` D-572 section 3. run-gate rev 46.

**Observed:** `run-gate footprint --help`: "A LANE filter queries one lane's numbers but is REFUSED together with --write (a partial write would silently drop every other lane's data)" (`cmd_footprint`, `run_gate.py` ~l.4104-4140: `fail("footprint --write does not accept a LANE filter ...")`). `--write` rewrites all of `run-gate.footprint.json`, a TRACKED file, from the local history store. A package that adds one lane and wants its first footprint committed must regenerate every lane's entry from whatever the current checkout's store holds (a worktree store may lack other lanes' history), producing a large unrelated diff and risking dropped entries.

**Why it matters:** dstdns makes `footprint --write` controller-only after merge to avoid exactly that conflict-prone whole-file rewrite, so a new lane's manifest entry lands a step late and packages cannot carry their own calibration.

**Proposed fix direction:** `footprint --write --lane X` (repeatable) that reads the existing manifest and replaces or adds only the named lanes' entries, leaving every other entry byte-identical (the refusal's stated reason, silent drop, does not apply to a merge). Refuse by name when the named lane has no completed, profiled run; refuse when the existing manifest is absent or unparseable rather than writing a one-lane file silently.

**Oracles:** with a two-lane manifest, `--write --lane B` changes only B's entry (other entry bytes equal); unknown/unprofiled lane refuses with exit 2; a missing manifest refuses; a controlled wrong implementation that writes only the named lane (dropping others) must fail the first oracle.

**Spec owner:** SPEC R-44 (footprint manifest).

### Status — FIXED 2026-10-04 (rev 49). Repeatable `footprint --write --lane NAME` merges selected lane entries into an existing schema-1 manifest and preserves other entries.

## RG-70 — no canonical way to exec a repo script or command inside a worktree's test-runner (the app-runtime dependency closure)

**Provenance:** found in dstdns 2026-09-30, P224 (needs `scripts/regen-openapi.py` run in the app's dependency closure against the package worktree). run-gate rev 46.

**Observed:** run-gate's request surface is `<lane> [--worktree] [--allow-dirty] [--base] [--fresh]` plus `--list/doctor/history/footprint/validate-pointers`; `main()` (`run_gate.py` ~l.8444) has no verb that runs an arbitrary command in a lane environment. A task that must run a repo script in the runner's dependency closure (the cockpit venv carries different pins, so it is not equivalent) has no sanctioned path: implementers improvise `docker exec <container> ...`, guessing the container name (RG-24 shows the name resolution is worktree-sensitive, Mode-A shared vs Mode-B per-worktree) and the in-container path of a worktree (Mode-B mounts only the worktree subtree). The one declared-lane route requires a committed lane per script.

**Why it matters:** AGENTS.md 4.9 makes run-gate the canonical tool and forbids manual alternatives, yet nothing canonical exists here, so the mandated behaviour cannot be followed; improvised `docker exec` also bypasses the exec lock (RG-39) and profiler.

**Proposed fix direction:** `run-gate exec [--environment ENV] --worktree <wt> -- <cmd...>`: resolves the environment's container exactly as a lane would (same worktree-aware resolution as RG-24), translates the worktree path into the container namespace, takes the RG-39 exec lock, runs with the lane env forwarding, and returns the command's exit status. Default environment: the project's primary runner. Alternatively, document a `kind = "command"` lane idiom with a caller-supplied argv (less general). Refuse by name when the environment is not a container environment.

**Oracles:** `run-gate exec --worktree <wt> -- python -c 'import sys; print(sys.prefix)'` runs in the runner, not the host; a Mode-B worktree resolves to its own container; `--dry-run` prints the resolved container and translated cwd; a concurrent lane on the same container is serialized by the lock; a controlled wrong implementation that runs on the host must fail the first oracle.

**Spec owner:** SPEC (exec-mode environments, R-41).

**Consumer evidence, 2026-10-03 (dstdns tooling-boundary pass).** The improvised "find the runner and `docker exec`/`docker run` a clone of it" pattern is already copied five times in dstdns: `scripts/p128-assay-schema.sh`, `p129-assay-schema.sh:41-51`, `p165-assay-schema.sh:47-92`, `p167-assay-schema.sh`, `p201-assay-schema.sh:100-145`. Each one derives the runner's name itself (see also `scripts/schema-gate.sh:214-219` and `scripts/config_helper.py:151,180`), five derivations in total. Each then reads the image, binds, network and cgroup parent back off the running container with `docker inspect`. `p129:34-39` even re-implements ciu's instance-id hash (`sha256(path)[:6]`), which ciu 7.15's base36 derivation (vbpub@d1eb98770) has made silently wrong. The per-package `P1xx_TEST_RUNNER`/`P1xx_PHYSICAL_REPO_ROOT` names hand-listed in dstdns's `[environments.test-runner] forward_env` (`run-gate.toml:12-21`) are this pattern's plumbing. dstdns would delete all of it given RG-70 plus RG-75 (lane-scoped throwaway services). ciu already ships the container-resolution half for managed worktrees (`ciu worktree exec --target`, S16.7, with a mount proof). RG-70 should reuse that resolution rather than add a fourth one. **v8: absorb** (`ciu instance exec --env`, SPEC-V8 S14.6.3).

**Controller ruling (2026-10-04): absorbed into ciu CIU-118.** The supported
`ciu exec` path owns this capability and its dstdns caller migration; RG-70 is
not a separate run-gate v7 feature. CIU-118 tracks the implementation, so
this entry is not marked FIXED until that work lands.


## RG-71 — the `schema` lane cannot take a single-file target: iterating on one `tests/schema/` test costs the full lane every time

**Provenance:** found in dstdns 2026-09-30 (schema-test authoring in the P2xx packages). run-gate rev 46.

**Observed:** dstdns's `[lanes.schema]` is a fixed-argv command lane (`["{worktree}/scripts/schema-gate.sh", "{worktree}"]`). The script itself accepts an optional second argument `pytest-target` (header: "scripts/schema-gate.sh <worktree-path> [pytest-target], defaults to tests/schema"), but run-gate has no way to forward a per-invocation argument into a declared lane's argv, so the only way to run one new test is to invoke the script by hand, bypassing run-gate (AGENTS.md 4.9 forbids that as a first choice) and its lock, profiler and history. Every iteration therefore pays the full schema lane (throwaway PG provisioning plus the whole suite).

**Why it matters:** an implementer adding one `tests/schema/` test iterates many times; the canonical path makes each iteration a full-lane run, which pushes agents to the manual path.

**Proposed fix direction:** a generic, declared pass-through for command lanes: lane key `accepts_args = true` (or `passthrough = "pytest"`) plus CLI `run-gate <lane> [...] -- <args>` appended to the lane argv after `{worktree}` substitution, refused by name for lanes that do not opt in and for composite and assay lanes. Such ad-hoc runs are recorded in history as `selective` and never count toward the footprint manifest or a ship signal (a single-file run is not a gate). The throwaway-DB provisioning stays in the script, so the isolation is unchanged.

**Oracles:** `run-gate schema --worktree <wt> -- tests/schema/test_x.py::test_y` runs only that node and still provisions and disposes the throwaway DB; the same flag on a non-opted lane refuses by name; history marks the run selective; a controlled wrong implementation that lets a selective run satisfy the gate lane's freshness check must fail.

**Spec owner:** SPEC (lane argv construction).

### Status — FIXED 2026-10-04 (rev 49). Command lanes may declare `accepts_args = true`; invocation arguments after `--` are appended after the lane argv. Assay and composite command lanes refuse them.

## RG-72 — a failed `kind = "assay"` lane leaves no failing-test evidence in the gate log, and the next run overwrites its verdict

**Provenance:** found in dstdns 2026-10-02 (package P231). run-gate rev 46, assay 7.2.0. dstdns@10f9df30, branch `p231-doc-truth`.

**Observed:**
- A composite `run-gate gate` failed its `assay` member. The log shows only `mock: FAIL/COMMAND_FAILED (exit 1)` and `lane 'assay' exit 1`. It carries no failing node ids, no error kind and no pytest summary line.
- The implementer read the detail (5 errors in `tests/config/test_fault_boundary_completeness.py`) from `.assay/verdict-mock.json` before re-running.
- The green re-run then rewrote `.assay/verdict-mock.json` and `.assay/progress-mock.jsonl` at the same fixed paths. Nothing kept the failing run's evidence.
- The failure looked like a load-induced flake: the same run's test-runner member peaked at 3598 MiB and stalled 35.8 s on memory with two gates sharing one container. Without the verdict, the flake can no longer be characterised. Was it an error kind, a timeout or an OOM-kill?

**Why it matters:**
- A flake is a defect to diagnose (dstdns withdrew its flake-retry allowances). The canonical retry destroys the only evidence.
- Agents that keep a log of each run still lose the detail, because the log never had it.

**Proposed fix direction (either; both preferred):**
- (a) On a non-PASS assay verdict, run-gate prints a bounded failure digest into the lane log: the verdict status, the first N failing or erroring node ids with their exception class, and the pytest summary line.
- (b) run-gate copies a non-PASS verdict, and its progress file, to a run-keyed path, e.g. `.assay/failed/<lane>-<run-id>.json` or under the run-gate history store, before the next run of that lane can overwrite it. The run record names that path.

**Oracles:**
- A lane forced to fail (one asserting-false test) prints that node id and `AssertionError` in the gate log.
- After a subsequent green run of the same lane, the failed run's verdict is still readable at the path the failed run's record names.
- A PASS run writes no digest and no archived copy.

**Spec owner:** SPEC (assay-kind lane result handling) and the run-history store.

### Status — FIXED 2026-10-04 (rev 49). Non-PASS assay verdicts print a bounded digest and archive current verdict/progress under `.run-gate/failed/<lane>/<run_id>/`, retaining ten per lane and recording the archive path.

## RG-73 — an `ephemeral` environment cannot stand in for a per-worktree runner: its image is a fixed literal and the judged worktree is not mounted at the image's canonical root

**Provenance:** dstdns tooling-boundary pass, 2026-10-03 (`dstdns/docs/proposals/TOOLING-BOUNDARY-2026-10.md` Q1). run-gate rev 46, ciu 7.15.1.

**Observed:**
- dstdns judges almost every worktree inside main's one persistent exec runner (GUIDE §3 "Mode A"). That runner bakes main's identity: `REPO_ROOT={{ ciu.repo_root }}` and `PYTHONPATH={{repo_root}}:{{repo_root}}/scripts` (`tools/test-runner/ciu.compose.yml.j2:41` and `:29-57`).
- Consequences of that bake:
  - Every worktree lane must `cd {worktree}` (`run-gate.toml`, 11 lanes) and must defend against main's `REPO_ROOT` (D-362; `scripts/gate-slot.sh:33-37` pins it by hand).
  - A worktree can never change the test runtime it is judged in, because the image and its dependency closure are main's.
- The worktree-owned alternative today is a full Mode-B ciu stack with its own exec runner. It costs a stack (vault, consul, redis, postgres) per worktree on a host capped at 2-3 stacks (dstdns GUIDE §3.0).
- run-gate's own `mode = "ephemeral"` (R-07/R-15) would remove the stack entirely for hermetic lanes (mock suite, assay R0-R2, frontend unit, schema with a throwaway DB). Two gaps stop dstdns from using it:
  1. `[environments.<n>] image` is a literal string. A worktree that rebuilt its runner image (new pins in `requirements.txt`) has no way to name its own tag, and it must not overwrite the shared `:latest` (dstdns GUIDE §3.2 "Images"; ciu CIU-117).
  2. R-15 dual-mounts the REPO at its physical and namespace paths. The image's canonical root (`WORKDIR <checkout>`, `tools/test-runner/Dockerfile:167`, with `PYTHONPATH` baked to it) is therefore main's checkout, not the judged worktree. A lane that imports by `PYTHONPATH` silently imports main's copy of `libs/` and `scripts/`. UNVERIFIED whether the importlib import mode (`pytest.ini`) masks this for every dstdns lane; the hazard class is D-362's.

**Why run-gate owns it:** it constructs the ephemeral container's argv (image, mounts, workdir). A consumer cannot change them.

**Proposed contract:**
- (a) `image` may be derived per checkout. Proposed form: `image_from_ciu = "<stack>.<service>"`, resolved through the judged checkout's rendered ciu config (the RG-24/RG-37 resolution path). With v8, this becomes `image_from` (SPEC-V8 S16.4). A literal stays legal. The resolved image reference and its id are recorded in the run record.
- (b) `mount_worktree_at = "<abs path>"`: the judged worktree, never the repo root, is bind-mounted at that path. It becomes the container workdir, and `{worktree}` substitutes to it. The shared `.git` is mounted where the worktree's gitfile expects it (dstdns already does this in compose, `ciu.compose.yml.j2:84-124`). Refuse when the path collides with another declared mount.
- (c) `doctor` warns when an ephemeral environment's image declares `WORKDIR`/`PYTHONPATH` under a path that is not `mount_worktree_at`.

**Oracles:**
- A lane `python -c 'import scripts, sys; print(scripts.__file__)'` run with `--worktree W` prints a path under W's mount, not main's.
- With `image_from_ciu`, a worktree whose rendered config names `dstdns/test-runner:w1` runs that image; `--dry-run` shows it.
- Two worktrees run the same ephemeral lane concurrently with no shared container.
- A controlled wrong implementation that keeps R-15's repo-root dual mount while also mounting the worktree at `mount_worktree_at` must fail the first oracle when main's checkout carries a different `scripts/__init__.py`.

**Spec owner:** SPEC R-07 (environment keys), R-15 (container lanes), R-23 (mounts).

**v8: absorb** (S16.4 `image_from`; the mount rule belongs in S16.4.3's mount proof).

**Amendment (2026-10-03, ciu v8 adversarial review, dstdns D-658; SPEC-V8 draft.9 S16.12 is the per-oracle table; not yet built, amended before the build):** drop proposed contract (b) `mount_worktree_at`. dstdns D-653 Q7 decided option A: the worktree is mounted at **its own path** plus the git common directory (read-write, at its own path, derived from the gitfile and its `commondir`); an image may bake no checkout path or content (`WORKDIR`, `PYTHONPATH`, a `COPY` of imported sources, an editable install of a copied tree), and `doctor` (c) checks that instead. `workdir` defaults to the checkout's own path and `{worktree}` is that path. Oracles 1, 2 (as `image_from`), 3 and 4 stand; in a linked worktree `image_from` resolves to the instance-scoped tag when present locally, else the primary's declared reference, and records the image id in the run record. Reference: ciu `SPEC-V8.md` S16.4.6, S16.4.9, S16.11.6.

**Amendment 2 (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11; still not built):** the premise of Observed is corrected, not the contract. Judging every worktree inside main's one persistent runner ("Mode A") is the **retired** mode (D-647 #2), and the worktree-owned runner is not "a full Mode-B ciu stack ... a stack (vault, consul, redis, postgres) per worktree": it is **one stack**, the project's `tools/test-runner`, started in the worktree with `ciu up --dir tools/test-runner` (shared image, zero rebuild; dstdns GUIDE §3.4), whose cost is an idle container (D-666's resource note); and the lane `cd {worktree}` and the `REPO_ROOT` pin in `gate-slot.sh` were Mode A's defences. This entry's contract (an `ephemeral` environment whose image is derived per checkout, `image_from`) therefore stays as the **stackless** alternative for hermetic lanes — it lets a worktree change its runtime without starting any container of its own — and is no longer the route out of Mode A. The decision that a judged worktree resolves **its own** runner, never main's, is RG-79's. Everything in Amendment 1 (own-path mount plus the git common directory, S16.4.6, S16.4.9, S16.11.6) is current in draft.11; the v8.2 split (remote deployment) does not touch it.

**Amendment 3 (2026-10-13, Assay B167 migration design):** for native R2
lanes that need the worktree's database or other stack services, the preferred
target is still an ephemeral lane container, attached to the CIU network of
the selected worktree. A continuously running test-runner container is not
required just to reuse its image or reach those services. Extend this entry's
ephemeral contract with an optional network fact derived from the judged
worktree's rendered CIU configuration (the same authority CIU uses for
`deploy.network_name`); never resolve it from the invoking checkout. Run-Gate
starts one independently identified container per lane invocation and passes
the selected network to Docker. The CIU Compose project still owns the
services and network; Run-Gate's ephemeral test container is not a Compose
service and does not need the Compose project name as its container name.
Multiple containers from the same image may run concurrently, subject to
host gate admission and lane-level locks for shared mutable services. Assay
resume state remains on an explicit host bind mount and does not come from a
prior container's writable layer.

**Additional contract and oracles:** `--dry-run` names the selected worktree's
network source; a live lane in worktree W1 joins W1's network even when the
invoking checkout or another worktree declares a different network; a missing
or unresolved configured network refuses before launch. Two concurrent
ephemeral lanes from the same image receive distinct Docker identities and
both can reach the intended worktree network. A shared database is isolated
per lane or serialized by a declared shared-resource lock. A fresh-container
retry resumes from the same declared Assay state mount.

**Amendment 4 (2026-10-13, CIU v8 lifecycle clarification):** after the v8
merge, `ciu gate` is the consumer-facing lane command and owns container
creation, the selected worktree's network, evidence collection, and cleanup.
`ciu up` owns the selected CIU worktree instance's declared service stack; it
does not start duplicate lane runners. CIU assigns a run-scoped identity, so
parallel gate runs from one worktree can use the same declared image and
network without a separate worktree per lane. A separate CIU worktree is for
independent checkout configuration or a genuinely separate service stack,
not for Docker name uniqueness. Consumers must not hand-roll `docker run`;
until cutover they use the registered `run-gate` command. The lane container
must have no relied-upon persistent local state: only explicitly declared
state such as Assay resume data survives its cleanup. Database/service state
is governed independently through per-lane isolation, reset, or a shared
resource lock.

## RG-74 — the post-merge trunk base and the composite-member base are consumer scripts, not run-gate derivations

**Provenance:** dstdns tooling-boundary pass, 2026-10-03. run-gate rev 46.

**Observed:**
- RG-51 (FIXED, rev 40) made a worktree lane's default base the ciu-recorded fork point (CIU-106). Two cases remain consumer-scripted. dstdns's `scripts/gate-base.sh` (79 lines, 93 references) covers both.
- **(1) Post-merge trunk gate.** On the trunk, with a `--no-ff` merge commit at HEAD, the correct base is `HEAD^1` (`gate-base.sh:109-111`). run-gate derives nothing there, because no worktree record exists on the trunk. assay's first-parent rule (RG-54) only coincidentally agrees, and only for merge commits.
- **(2) Composite members.** dstdns's composite `[lanes.gate]` (`run-gate.toml:511`) is a string conjunction. It must compute `GATE_BASE="$(bash {worktree}/scripts/gate-base.sh {worktree})"` itself and pass it to the one changed-line member, because a conjunction's members never see the parent's resolution. `--base` is refused on the composite by design (dstdns AGENTS §6.1).
- `gate-base.sh` also hardcodes the trunk name `main`, with an `origin/main` fallback (`:95-97`). That is the RG-51 stale-remote hazard again, in consumer code.

**Why run-gate owns it:** it already owns comparison-base resolution (`resolve_comparison_base`, R-35, RG-51) and the composite's invocation. Every consumer with a merge-commit trunk workflow re-writes the same three cases.

**Proposed contract:**
- (a) An additional resolution step after the RG-51 record and before `@{upstream}`: if the judged tree's HEAD is a merge commit on the declared trunk, the base is `HEAD^1`. The trunk name is declared once (`[project] trunk = "main"` or the central config), never guessed. Recorded as `base_source = "trunk-merge-first-parent"`.
- (b) `kind = "sequence"` lanes (RG-37's second alignment item, ciu proposal N21) resolve the base once and pass it to every member whose assay lane reports `base_source = "request"`. This removes the need for `GATE_BASE` plumbing.
- (c) A non-merge HEAD on the trunk refuses by name, which is gate-base.sh's case 3.

**Oracles:**
- On a trunk whose HEAD is a merge commit M, `--dry-run` reports base `M^1` with source `trunk-merge-first-parent`.
- A sequence lane passes that base to its `base_source = "request"` member only.
- A non-merge trunk HEAD refuses with exit 2.
- A controlled wrong implementation using `merge-base HEAD trunk` (which equals HEAD on the trunk) must fail the first oracle.

**Spec owner:** SPEC R-35 (comparison base), R-25 (conjunctions) / the sequence-lane section once written.

**v8: absorb** (SPEC-V8 S16.5.4/S16.5.5: sequence lanes and request-base pass-through. The trunk-merge step is missing there too).

**Amendment (2026-10-03, ciu v8 adversarial review, dstdns D-658; SPEC-V8 draft.9 S16.12 is the per-oracle table; not yet built, amended before the build):** oracle 3 ("a non-merge trunk HEAD refuses with exit 2") becomes NOT_RUN/`no-base`, exit 3, after RG-78: a base that cannot be derived is a precondition refused before execution, not a configuration error. The same holds for `--base` outside R-35b's charset. Reference: ciu `SPEC-V8.md` S16.7.4, S16.8.

### Status — FIXED 2026-10-04 (rev 49). `[project].trunk` derives a merge-at-trunk first-parent base or returns NOT_RUN/`no-base`; native sequences resolve once and pass it only to delegating members.

## RG-75 — no lane-scoped throwaway service (database): every schema/mutation lane provisions and tears down its own Postgres by hand

**Provenance:** dstdns tooling-boundary pass, 2026-10-03. Related: RG-18 (pg_dump version guard, OPEN, scoped dstdns-side), RG-70.

**Observed:**
- dstdns has seven hand-rolled copies of "start a throwaway Postgres on the instance network, wait for it, create roles, apply DDL, export a DSN, run tests, remove it":
  - `scripts/schema-gate.sh` (220 lines; `:94` image read off the running stack, `:102` literal `dstdns-schemagate-$$`, `:144-149` `docker run` with tmpfs, `:160-165` readiness loop)
  - `scripts/sql-mutation-gate.sh` (177)
  - `scripts/p128-`, `p129-`, `p165-`, `p167-` and `p201-assay-schema.sh` (119-292 lines each, each copied from the previous one)
- They run inside the exec runner and spawn sibling containers through the mounted docker socket. Each one re-derives the runner's identity, network and cgroup parent (RG-70 note). Each one owns its own cleanup on signal paths. `p167-assay-schema.sh:14-24` documents that the copied derivation branch is dead and broken.
- None of this is dstdns-specific. Any project with a relational schema needs a disposable database for schema and mutation lanes.

**Why run-gate owns it:** run-gate owns the lane lifecycle (start, budget, kill, evidence, `finally` cleanup, inflight record and re-attach, RG-35). A sidecar started by a lane script escapes all of it. A killed client leaves the sidecar running, which nothing reaps.

**Proposed contract:**
- `[environments.<n>.services.<s>]` (or per lane) with:
  - `image` (literal or `image_from_ciu`, RG-73)
  - `tmpfs`
  - `env`
  - `ready` (argv run in the service until exit 0, bounded)
  - `init` (argv run once after ready, e.g. a DDL apply script from `{worktree}`)
  - `expose_env` (e.g. `DSN = "postgresql://...@{host}:{port}/db"`, delivered to the lane)
- The service gets a run-scoped name and network, joins the lane container's network (ephemeral) or the target's network (exec), and is placed in the same slice.
- It is started after admission and removed in the same `finally` as the lane. It is recorded in the inflight record so that a re-attaching client (RG-35) can remove it.
- The `pg_dump` client-version guard (RG-18) becomes a `ready`-time check that the declared client matches the service's server major.

**Oracles:**
- A lane declaring a pg service sees `DSN` and can connect.
- After the lane (PASS, FAIL, budget kill), no container carrying the run's label remains.
- A client killed mid-lane leaves the sidecar, and the next invocation of the lane removes it.
- Two concurrent invocations get distinct services.
- A controlled wrong implementation that removes the service only on PASS must fail the second oracle.

**Spec owner:** SPEC §5 (execution contract), new subsection.

**v8: absorb** (SPEC-V8 S16.4 ephemeral environments with `binds`; a lane-scoped Realization or `[testing.externals]`-style typed service is the natural home).

**Amendment (2026-10-03, ciu v8 adversarial review, dstdns D-658; SPEC-V8 draft.9 S16.12 is the per-oracle table; not yet built, amended before the build):** align with ciu `SPEC-V8.md` S16.4.7. (1) Drop the service keys `env` and `init`: the lane's own argv applies DDL from `{worktree}`; a service has `image`/`image_from`, `tmpfs`, `ready`, `expose_env`, `resources`. (2) Drop the join of an exec target's network: lane services are an `ephemeral`-environment feature, started on the lane's network; an `exec` or `host` environment declaring `services` refuses. (3) `resources.memory_max` is mandatory unless a manifest entry exists, and the service's charge is part of the lane's admission reservation. (4) `expose_env` values may use `{host}`, `{port}` and `{secret}` only. The oracles on `DSN` delivery, removal after PASS, FAIL and budget kill, a killed client's sidecar removed by the next run, and distinct services per concurrent run stand.

**Amendment 2 (2026-10-03, dstdns D-658 rulings; SPEC-V8 draft.9 splits v8.0 from v8.1; still not built):** a lane service's memory is charged inside the lane's admission ticket only when v8.1 admission is on (S21.5.1); with admission off (the default) the service has `resources.memory_max` as its cap and nothing else. The 8.0 oracles are unchanged.

## RG-76 — an external-assay consumer must restate the judge command, its pin and one lane block per assay lane: dstdns's `run-gate.toml` is ~70% boilerplate

**Provenance:** dstdns tooling-boundary pass, 2026-10-03 (`dstdns/docs/proposals/TOOLING-BOUNDARY-2026-10.md` Q3). run-gate rev 46, assay 7.2.0.

**Observed:**
- dstdns's `run-gate.toml` has 2131 lines and 142 lanes. Of those, 118 are `kind = "assay"` lanes, and every one of them carries an identical `[lanes.X.pins.assay] version = "7.2.0", sha256 = "tools/assay/assay-7.2.0.pyz.sha256"` block.
- 102 of them also carry `assay_command = ["python3", "tools/assay/assay-7.2.0.pyz"]`. The other 16 prefix that command with the same `env GIT_CONFIG_COUNT=1 ... safe.directory ...` triple.
- The judge version string is repeated in more than 236 places, so a judge upgrade is a 236-site edit.
- 69 lanes are mutation families (`<target>-r2-{compare,boolop,flips,falsy}`) that differ only in `assay_lane`, which already names a lane that `assay.toml` declares.
- Per-package variables are listed twice: once in `required_env` and again in the environment's `forward_env` (`run-gate.toml:12-21`).
- vbpub-internal projects avoid all of this through source mode (R-08: `assay_command` and `pins` omitted). External consumers cannot use source mode.

**Why run-gate owns it:**
- run-gate already reads `assay lanes --json` (RG-25/RG-26) to derive each lane's `base_source` and toolchain. The lane list itself is therefore derivable from the same document. A consumer restating it creates a second source of truth that drifts. dstdns keeps a meta-test, `tests/config/test_assay_pin_integrity.py`, just to hold the two in step.

**Proposed contract:**
- (a) A top-level `[assay]` table holding `command`, `pins` and `environment`, inherited by every `kind = "assay"` lane that does not override it.
- (b) `[assay] import = "all" | [<glob>...]` auto-declares one `kind = "assay"` lane per lane that `assay lanes --json` reports. An explicit `[lanes.<n>]` may still override an imported lane by name. `--list` marks imported lanes as such.
- (c) A lane's `required_env` is forwarded automatically in its environment; `forward_env` then becomes only the extra set.

**Oracles:**
- With (a) and (b), a fixture `assay.toml` with three lanes and a `run-gate.toml` holding only `[assay]` lists three runnable lanes, each verifying the single pin.
- An explicit lane override wins.
- A lane removed from `assay.toml` disappears from `--list` with no edit to `run-gate.toml`.
- A `required_env` variable reaches the container without being listed in `forward_env`.
- A controlled wrong implementation that imports lanes but skips pin verification for imported lanes must fail the first oracle (by tampering with the sha256 sidecar).

**Spec owner:** SPEC R-06/R-08 (config schema), R-24 (required_env).

**v8: absorb** (`[testing.judge]` already declares the judge once, S16.3; lane import from `assay lanes --json` belongs in S16.5/S16.7).

**Amendment (2026-10-03, ciu v8 adversarial review, dstdns D-658; SPEC-V8 draft.9 S16.12 is the per-oracle table; not yet built, amended before the build):** drop (c) and its oracle ("a `required_env` variable reaches the container without being listed in `forward_env`"). ciu `SPEC-V8.md` S16.4.5 requires a lane's `required_env` to be a subset of the environment's available set (`forward_env` ∪ `env` ∪ binding variables ∪ lane-service `expose_env` ∪ the fixed `CIU_*` variables), checked by `ciu check`, and an auto-forward would make that check vacuous. (a) and (b) and their oracles stand, with names only (no globs) in `import`.

**Amendment 2 (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11; still not built):** key mapping for the v8 absorption, so the v7 build and the port stay one shape. v7 `[assay] command` + `pins` (a version and a `sha256` **sidecar file**, e.g. `tools/assay/assay-7.2.0.pyz.sha256`) is v8 `[testing.judge] command` + an inline `sha256` (the digest, not a path; S16.3 (a)); an estate-internal consumer's `source` mode is `[testing.judge] source`; `[assay] environment` and `import = "all" | [names]` is `[testing.judge] import = { environment = "<e>", lanes = "all" | [<names>] }`, names only (S16.3). Oracle 1's "tampering with the sha256 sidecar" is, in v8, a digest that differs from `testing.judge.sha256`, NOT_RUN/`judge-digest` (S16.3.3). The `[testing.judge]` version floor (`version`) has no v7 `[assay]` key: run-gate's own pin check (RG-33's judge floor) is its v7 form. Nothing else in Amendment 1 changes.

### Status — FIXED 2026-10-04 (rev 49). `[assay].import = { environment = "...", lanes = "all" | [names] }` imports from `assay lanes --json` with the shared command and pin. The nested import shape matches CIU v8.

## RG-77 — the assay-lane `--state-dir` contract (RG-38) and its repair (RG-49) are documented nowhere a consumer reads

**Provenance:** dstdns P235 (agent-instructions restructure, D-648), 2026-10-03. run-gate rev 46.

**Observed:**
- SPEC `R-38` documents the unconditional `--resume --progress .assay/progress-<lane>.jsonl` (RG-33). But it never mentions `--state-dir <repo>/.run-gate/assay-state/<project-relative-path>/`, which RG-38 added to every assay-kind lane on all three runner kinds. `grep -c state-dir SPEC.md README.md CONSUMERS.md LANE-AUTHORING.md` gives 0 for each file. Only CHANGES.md and this backlog carry it.
- At filing, RG-49's proposed repair (prove containment, then `chown` a root-owned synthetic parent in a partial-bind-mount worktree container) was likewise only in CHANGES.md and backlog prose. D-666 superseded that repair on 2026-10-04 with a read-only preflight and a declared durable mount root; container-layer `chown` is rejected because it loses resume state when the runner is recreated.
- The `run-gate-cli` skill mentions none of resume, progress or state-dir.
- dstdns therefore had to carry two paragraphs restating this in its own AGENTS.md §6.1, including "a fresh worktree keeps resume state" and "a permission error under `.run-gate/assay-state/` means check the run-gate version first". P235 cut them to a pointer (D-648 "cut now, file gaps"). That pointer currently lands on the skill and CHANGES.md, so a consumer can learn the behavior only from the changelog.

**Why run-gate owns it:** run-gate constructs the argv, so the state-dir location, its keying (the checkout owning the shared `.git`, plus the project-relative path) and its durability across throwaway worktrees are run-gate's contract, not the consumer's.

**Initial proposed contract (superseded by the D-666 amendment below):**
- Extend SPEC `R-38` (or add a sibling rule) to state the `--state-dir` argument and its location derivation. It should also say why that location survives a deleted worktree, state the initial containment-then-chown proposal, and name the exact refusal a failure produces.
- Add a "Resume and progress" section to the `run-gate-cli` skill covering the three flags, where to tail progress, and the version floor.
- Add a one-paragraph mention to CONSUMERS.md.

**Oracles:**
- A doc-drift test asserts that every flag appended unconditionally by the assay argv builder (`--resume`, `--progress`, `--state-dir`) is named in SPEC and in the skill.
- A controlled wrong implementation, a new unconditional flag added to the builder without a SPEC mention, must fail that test.

**Spec owner:** SPEC R-38.

**v8: absorb** (the v8 gate inherits the argv builder, so the same drift test belongs there).

**Amendment (2026-10-04, D-666):** RG-49 now uses a read-only preflight in the lane's environment, `[environments.<name>].state_root` for a durable mount at another container path, and NOT_RUN/`state-mount` when the root or deepest existing state ancestor is unavailable or unwritable. The environment owner provides the durable read-write mount; run-gate creates only the per-project descendants beneath it. An indeterminate probe is ERROR, never evidence that the root is writable.

### Status — FIXED 2026-10-04 (rev 50): SPEC, skill, README, DESIGN-GUIDE, and CONSUMERS document `--resume`, `--progress`, `--state-dir`, the 5.2.0 floor, durable path, `state_root`, and preflight result. RG-49 implementation, registered gate, and fresh Dstdns worktree-runner acceptance are complete.

**Revision 54 correction:** project paths inside the checkout keep their
existing relative state key. For an external project path, run-gate hashes the
resolved absolute path with SHA-256 rather than replacing slashes with hyphens;
the latter collided for distinct paths such as `/a-b/c` and `/a/b-c`.

## RG-78 — adopt v8's closed exit table and explicit environment modes now, not at the ciu8 cutover

**Provenance:**
- dstdns D-654: the operator chose v8 Q11 option A and directed a backport into run-gate, because ciu v8 is far away.
- ciu v8 proposal rev 4.1 (vbpub@1602bbbac) §4.1.10 and Q11.
- The analysis behind the choice is in dstdns `nyxloom-trove/decisions.md` D-654.

**Observed:**
- `run-gate <lane>` passes the lane's own exit code through. RG-11 reserved 2 (configuration/refusal) and 3 (infrastructure) for gate refusals, so a lane exiting 2 (pytest "interrupted"/usage error) or 3 cannot be told apart from a gate refusal, and pytest's 5 ("no tests collected") passes through as an unexplained non-zero.
- This is the bug class behind dstdns `gate-slot.sh`'s exit-75 rerun (D-646): the wrapper's own code collided with a lane's.
- Agents misread raw lane codes repeatedly: vitest exiting 1 with every test passing (RG-45), and "killed" statuses that mask a finished run.
- The built-in `host` environment is a container, while `bare-host` is the subprocess. That is a standing naming trap.

**Why run-gate owns it:** the gate is the only component that knows both the lane's raw result and its own refusal reasons. Every consumer (nyxloom gate pointers, cmru, CI, shell wrappers, agents) otherwise reconstructs the distinction from logs.

**Proposed contract (v8 S16 Q11 option A, verbatim semantics):**
- **Exit table, closed:**
  - PASS 0;
  - FAIL 1 (the lane ran and failed, including a mapped "collected nothing");
  - ERROR 2 (the gate could not run the lane because of config or infrastructure; replaces RG-11's 2/3);
  - NOT_RUN 3 (a precondition refused before execution: dirty tree, missing base, admission);
  - BUDGET 4 (the budget was exceeded and the lane is resumable).
  - No other code ever leaves run-gate.
- **LaneResult:** the JSON result (`--json`) and a one-line human summary always carry `verdict`, the lane's raw `exit_code`, `reason` (for ERROR/NOT_RUN, naming the fix), and the log path.
- **Raw-code mapping:** a documented table per lane kind. For example: pytest 5 → FAIL; a vitest non-zero with every test passing stays FAIL but `reason` names RG-45; a timeout or kill → BUDGET or ERROR as appropriate. The table is declared per lane where it differs from the default.
- **Environment modes:** each environment declares `mode = "ephemeral" | "exec" | "host"`, and implicit built-in names go away. `host` means a bare subprocess.
- **Cutover (D-652 Q13 style, atomic):** a `run-gate migrate` (or a documented one-shot) rewrites consumer `run-gate.toml` environments and lists wrapper scripts that branch on raw codes. Pin tests are reclassified. The CHANGES entry carries a consumer checklist: nyxloom `[gates.*]` pointers (0/non-0, unaffected), dstdns `gate-slot.sh` (deleted by RG-67) and `gate-base.sh`, CI workflows, cmru tester-gate.

**Oracles:**
- A lane exiting 2 yields FAIL with `exit_code: 2`, distinguishable from an ERROR refusal.
- A pytest lane collecting nothing yields FAIL with a reason.
- A dirty tree yields NOT_RUN.
- A budget overrun yields BUDGET, and `--resume` then continues.
- No code outside 0–4 can be produced (fuzz the lane's exit across 0–255).
- An environment without `mode` refuses with ERROR, naming the key.
- A controlled wrong implementation that passes the raw code through for FAIL must fail the first oracle.

**Spec owner:** SPEC R-04 (exit codes), R-18 (verdict discipline), R-06 (environments). The ciu8 port inherits the same table (parity test).

**Amendment (2026-10-03, ciu v8 adversarial review, dstdns D-658; SPEC-V8 draft.9 S16.12 is the per-oracle table; not yet built, amended before the build):** (1) The fourth verdict is `BUDGET_EXCEEDED`, not `BUDGET`: it is the token assay emits and the ciu `SPEC-V8.md` S16.8 vocabulary; "BUDGET 4" above is shorthand for it, and the LaneResult key is `verdict`. (2) Drop the oracle "a budget overrun yields BUDGET, and `--resume` then continues": v8 has no `ciu gate --resume` (assay resumes itself, S16.7.2), so the oracle is "a budget overrun yields `BUDGET_EXCEEDED` and the lane is resumable by assay's own state". (3) "missing base" is NOT_RUN with reason `no-base`; a lock the gate cannot take within `--admission-wait` is NOT_RUN/`lock-busy`; a judge-artifact digest mismatch is NOT_RUN/`judge-digest`; a verdict without judge provenance is ERROR. (4) assay's six outcomes map `NO_MEASUREMENT` and `INCONCLUSIVE` to FAIL, keeping the raw outcome as `assay_outcome`. (5) A multi-lane invocation exits as a sequence does (PASS iff all passed, else the first non-PASS in argument order); `gate exec` returns the command's own status and is outside the table; sub-verbs (`history`, `footprint`, `doctor`, `--list`) use the general table. Reference: ciu `SPEC-V8.md` S16.8, S16.8.2, S16.8.2a.

**Amendment 2 (2026-10-03, dstdns D-658 rulings; SPEC-V8 draft.9 splits v8.0 from v8.1; still not built):** the closed exit table and the explicit modes stay **8.0** scope (the backport of D-654 is not delayed). Corrections to Amendment 1: a lock the gate cannot take is bounded by `--lock-wait D` (default 10 m), not `--admission-wait`, and expires as NOT_RUN/`lock-busy`; the NOT_RUN reason `no-headroom` and exit 4 as an admission refusal belong to **v8.1** (SPEC-V8 S21.4.6) and do not exist when admission is off; the closed reasons of 8.0 are `realness-mismatch`, `service-down`, `environment-down`, `environment-mismatch`, `env-missing`, `external-missing`, `external-down`, `dirty-tree`, `lock-busy`, `no-base`, `judge-floor`, `judge-digest`, `provenance-mismatch` (SPEC-V8 Appendix E). Oracles that exercise admission move to the v8.1 parity set.

**Amendment 3 (2026-10-03, dstdns D-661; SPEC-V8 draft.10 S21; still not built):** Amendment 2 moved the NOT_RUN reason `no-headroom` to v8.1; with the count mode in 8.0 it is an **8.0** reason: a lane whose ticket waits past `--admission-wait` (default 10 m), or whose published limit is unreadable under `unreadable_policy = refuse`, is NOT_RUN/`no-headroom`, **exit 3** in the gate's closed table (the NOT_RUN class; 4 stays BUDGET_EXCEEDED). The closed reasons of 8.0 are therefore `realness-mismatch`, `service-down`, `environment-down`, `environment-mismatch`, `env-missing`, `external-missing`, `external-down`, `dirty-tree`, `no-headroom`, `lock-busy`, `no-base`, `judge-floor`, `judge-digest`, `provenance-mismatch` (SPEC-V8 Appendix E, `not_run_reasons`). Exit code 4 for `ciu up`/`ciu dev` as an admission refusal and the stack placeholder remain v8.1 (S21.4.4, S21.4.6). The flags `--admission-wait D` and `--override-admission` belong to `ciu gate` in 8.0 and are accepted and ignored with one notice while admission is disabled (S21.1.3), so a pointer or CI line that passes them never breaks.

**Amendment 4 (2026-10-03, dstdns D-666; reviewed against SPEC-V8 draft.11; still not built):** (1) the "Cutover" checklist line "dstdns `gate-slot.sh` (deleted by RG-67)" is corrected: `gate-slot.sh` is deleted by **RG-80** (the count mode), before v8. (2) `no-headroom` (NOT_RUN, exit 3, Amendment 3) exists in the v7 closed reason set only once RG-80 lands; until then run-gate never produces it, and the accepted-and-ignored flags `--admission-wait` and `--override-admission` do not exist in the v7 CLI either (they arrive with RG-80, accepted-and-ignored while its switch is off, S21.1.3). (3) RG-79's refusal (no rendered config in the judged worktree; the worktree's own runner is down) is ERROR/exit 2 on the v7 line and, after this entry, `environment-down` NOT_RUN/exit 3 for a derived runner that is not running (S16.4 `exec`: "NOT_RUN/`environment-down` when not healthy"), while a worktree with **no rendered config at all** stays a configuration refusal (ERROR, exit 2; S16.11, S1.5.3). Draft.11's v8.2 split (remote deployment) changes nothing here; the closed reason list is unchanged (`not_run_reasons`, 14 values).

### Status — FIXED 2026-10-04 (rev 49). Normal dispatch returns `LaneResult` through `finish()`, command exit bytes map to PASS/FAIL without escaping, and every environment declares one of the three modes.

## RG-79 — exec-mode resolution silently falls back to main's runner when the judged worktree has no rendered ciu config; it must refuse and name "start this worktree's own test-runner"

*Originally filed 2026-10-03 as: "exec-mode container resolution keys on the presence of a rendered `ciu.global.toml` in the judged worktree, so a stray render breaks every exec lane".*

**Reframe (2026-10-03, dstdns D-666; supersedes the framing of everything below, which stays as filed).** The per-worktree runner is the **design**, not an accident: a worktree contains its own test-runner and ciu starts it there (`ciu up --dir <test-runner stack>` in that worktree; shared image, zero rebuild; dstdns GUIDE §3.4), and `ciu worktree` gives the worktree a unique instance id for exactly that purpose (D-647 #2 retired Mode A, which borrowed main's runner; the P224/P236–P240 gates that ran in Mode A tested worktree code but in the retired mode). The defect is the **opposite** of what this entry first said. In `resolve_container_name` the line `if worktree_toml.is_file(): global_toml = worktree_toml` *else the repo's* is a **silent fallback to main's runner**: when the judged worktree has no rendered config, run-gate quietly judges the worktree inside a runner that sits outside the worktree and bakes main's identity. That is a shadowing default (AGENTS §4.2a anti-pattern 1: a literal standing in for a value that has an authoritative source), and the stray-render symptom below is only how it was noticed: a worktree that *does* have a rendered config names its **own** runner, which is right; the refusal's remedy ("`ciu render` ... then `ciu up`") was wrong because it did not say *which* runner to start. Not a Mode-B-only matter: a gate verdict must always name the runner it judged in.

**Corrected contract (replaces "Proposed contract" below).**
- (a) Exec-mode resolution for an environment with no declared `container_name` reads the **judged worktree's own** rendered ciu config and nothing else. There is **no fallback to the repo's config**. The `runner_scope` key proposed below is withdrawn: it added the retired mode back as an option (SPEC-V8 S16.4 `exec_in` resolves the judged checkout's own identities, S1.5.3, with no such scope).
- (b) When the judged worktree has no rendered config, run-gate **refuses** (exit 2, a configuration refusal) naming the remedy exactly: *start this worktree's own test-runner — `ciu up --dir <test-runner stack> --deploy --healthcheck` in that worktree*, and names the worktree path it looked in. When the config exists but the runner it names is not running, the refusal names the same remedy and the container it derived.
- (c) A project that deliberately shares one runner declares it: `container_name = "<literal>"` on the environment (unchanged by this entry), or, in v8, nothing (S16.5.7: one exec target, one lane at a time).

**Oracles (corrected; the RG-24 Mode-B oracle stays).**
1. **RG-24 regression (kept):** a lane judged with `--worktree W`, where W's own rendered `ciu.global.toml` names its own runner, `--dry-run` shows W's runner and the source line names W's file; the lane execs into W's runner and never into main's.
2. W has **no** rendered config and main's runner is up: the lane refuses, exit 2, the text contains W's path and the words `start this worktree's own test-runner` and `ciu up --dir`; it does **not** exec into main's runner.
3. W has a rendered config whose runner is down: the lane refuses with the same remedy, naming the derived container.
4. An environment with a declared literal `container_name` is unaffected: W with no rendered config still execs into that container.
5. A controlled wrong implementation that falls back to the repo config when W has none fails oracle 2 (the original defect); one that keeps the fallback only when the derived container is down fails oracle 3.

### Status — FIXED 2026-10-04 (rev 47; implemented with RG-47)

Exec-mode resolution now reads only the judged worktree's `ciu.global.toml`;
there is no fallback to main. Missing worktree config and a stopped derived
runner both refuse before `docker exec`, with the remedy to start that
worktree's own test-runner using `ciu up --dir <test-runner stack> --deploy --healthcheck`.
A declared literal `container_name` remains the explicit shared-runner choice.

*Related:* RG-80 (the daemon-wide gate cap that replaces the Mode-A runner's two-slot wrapper), RG-73 (the stackless ephemeral alternative), RG-24 (FIXED, the origin of the config lookup); dstdns P241 (`WORKTREE-OWN-TEST-ENV`: GUIDE §3.4, the dispatch templates and skills; the validated recipe) and the proposal row N29 (`CIU-V8-TESTING-GATE-PROPOSAL.md` §4.11).

*Original filing follows unchanged.*


**Provenance:** dstdns P240 carve (SCHEMA-LANE-SELF-DERIVE), 2026-10-03; dstdns D-664 recorded the trap. run-gate rev 46, ciu 7.15.1. CHANGES.md checked: RG-24 introduced the rule, nothing since changes it.

**Observed (source-grounded, `resolve_container_name`, `run-gate.py` ~7729):**
- `worktree_toml = worktree / "ciu.global.toml"`; `if worktree_toml.is_file(): global_toml = worktree_toml`, else the repo's. The docstring says "a worktree that is not itself an adopted instance falls back", but the test applied is file presence, not adoption.
- `ciu.global.toml` is a gitignored RENDERED file. `ciu render`, `ciu up --dir ... --dry-run` and a half-finished `ciu up` all write it into the worktree they run in. A worktree judged in the project's shared runner (dstdns Mode A, the default) then resolves `<project>-<tag>-test-runner` from the worktree's own render, names a container that was never started, and the lane refuses with exit 2.
- The refusal's remedy (`ciu_remedy`: "'ciu render' if stale, then 'ciu up'") is wrong for that project: it prescribes starting a per-worktree stack that the project deliberately does not run (host capped at 2-3 stacks).
- `ciu.worktree-instance.json` cannot be the discriminator: `ciu worktree create` writes it for every managed worktree, Mode A included.

**Why run-gate owns it:** the which-config choice is run-gate's own rule (RG-24); a consumer cannot influence it except by deleting a file that a ciu verb is entitled to write.

**Proposed contract:**
- An environment key (name open, for example `runner_scope = "repo" | "worktree"`) states which tree owns the runner. Default stays today's behavior; dstdns declares `repo` until it adopts per-worktree runners (RG-73). Explicit declaration, not presence sniffing.
- Whatever the scope, when the resolved container is not running and the config it was derived from sits in the judged worktree while another candidate exists (repo-scoped file present), the refusal NAMES the file and both remedies (start that runner, or delete the stray render / declare `repo` scope). It never prescribes only `ciu up`.

**Oracles:**
- A lane judged with `--worktree W`, where W holds a rendered `ciu.global.toml` and `runner_scope = "repo"`, execs into the repo-resolved container; `--dry-run` shows its name and the source line names the repo file.
- Same W with the default scope and a non-running derived container refuses with exit 2, and the text contains the full path of W's `ciu.global.toml` and the word `delete` or `scope`.
- A controlled wrong implementation that silently falls back to the repo config whenever the derived container is not running must fail a third oracle: W declares scope `worktree` and its runner is down, and the lane must still refuse.

**Note (dstdns P240 carve review):** the refusal exit stays 2 (a configuration refusal, not a lane verdict); the existing RG-24 Mode-B behavior (the worktree's own config wins when scope is `worktree`) is the regression oracle for the default path.

**Spec owner:** SPEC (exec-mode container resolution, RG-24 rule).

**v8: absorb** (explicit environment modes, RG-78).

## RG-80 — no daemon-wide cap on concurrent gates: the cross-worktree cap is a consumer-written flock wrapper, so every project re-writes it and the Docker daemon, the one object all gates share, is never consulted

**Provenance:** dstdns D-666 (2026-10-03: "the Docker-name ticket count cap as a run-gate feature, retiring `gate-slot.sh` before v8"), D-661 (SPEC-V8 S21's count mode is 8.0), D-570/D-636 (the 2-gate cap), run-gate rev 46. CHANGES.md checked: rev 17 (RG-20) added a resource-aware memory admission from cgroupfs, and RG-55/RG-56 profiling and admission are filed against the profiler daemon; nothing counts concurrent gates through Docker, and RG-67 (OPEN) is a per-environment lock count. Not a duplicate of either.

**Observed:**
- dstdns caps concurrent gates at two with `scripts/gate-slot.sh`: a two-slot semaphore of lock files under `/tmp`, keyed by the main checkout's instance prefix, wrapped around every `run-gate` call. Its own header lists what it is not: not a fairness queue (a waiter polls every 5 s), not usable from a linked worktree's copy (it refuses; the cap would be lifted), and slot 2 needs a hand-set `RUN_GATE_LOCK_DIR` because R-41's exec lock is fixed at one. RG-67's consumer evidence records two latent defects (a wrapped command's exit 75 is read as "slot busy" and the whole gate silently re-runs; slot 2's lock directory is not keyed by instance) and the three hand-maintained homes of the number.
- A lock file counts only the processes that share that filesystem. The devcontainers, the host shell and CI do not share `/tmp`; the **Docker daemon** is the one object every gate on the host can see, which is why SPEC-V8 S21 orders admission through Docker object names and takes no lock.
- With every worktree owning its own test-runner (D-666), the per-container exec lock (RG-39/R-41) no longer bounds anything across worktrees, so the cap must be daemon-wide.

**Why run-gate owns it:** it starts every gate lane, knows its budget, owner and cleanup path (`finally`, inflight record, re-attach, R-39), and is the only component that can release a ticket on every exit path. A wrapper cannot see a lane's budget or its re-attach.

**Proposed contract (the count mode as SPEC-V8 draft.11 S21 states it for 8.0; names are SPEC-V8's, so the v8 port inherits them and a v7 run-gate and a ciu8 gate can share one daemon):**
- (a) **Switch, default off.** A top-level `[admission]` table in `run-gate.toml` with the one closed key `enabled` (default `false`; S21.1.2). With `false` run-gate behaves exactly as today: no ticket, no wait, no Docker call for admission, the LaneResult records `admission = null`, and `--admission-wait` / `--override-admission` are accepted and ignored with one notice (S21.1.3), so a pointer or CI line that passes them never breaks. `[admission]` is never inherited from the central config.
- (b) **The published object.** `run-gate admission set [--replace] --max-concurrent N | show` publishes one `created`, never-started container `ciu-admission-<g>` (`<g>` a generation) with the labels `ciu.admission.tiers.gates.max_concurrent`, `ciu.admission.unreadable_policy` (`unbudgeted` default | `refuse`), `ciu.admission.generation` and `ciu.admission.owner`; a new generation is created and **every older generation removed in the same step** (S21.3.1); `set` refuses a remote Docker endpoint and an object not carrying `ciu.admission.generation`. Every enabled run reads the object fresh at each fit check; when none exists the limit is an unreadable fact: one notice (`run run-gate admission set`), then `unreadable_policy`. (The v8 form reads the limit from the local host row `[hosts.<h>.admission]`, S21.2; run-gate has no host inventory, so the number is typed once on the verb.)
- (c) **Tickets.** **Label values are fixed** (SPEC-V8 S21.4.8, Appendix E `label_value_grammar`, cited verbatim; R5-04): `ciu.reservation.owner` is compact JSON, keys sorted, with exactly `boot_id`, `host`, `lane`, `pid`, `pid_ns`, `run_id`, `start_ticks` (`pid` and `start_ticks` integers, the rest strings); `ciu.reservation.deadline` is a decimal integer, epoch seconds UTC; `ciu.admission.owner` is compact sorted JSON with exactly `ciu_version`, `host`, `time` (integer epoch seconds UTC), `user`; counts and generations are decimal integers; `override` is `true`. A label that does not parse makes its ticket count as live and is reported, never released. An enabled gate lane first takes a ticket: a `created`, never-started container `ciu-res-gates-<n>`, `n` = the highest visible number (tombstones included) + 1, atomic by `docker create --name`; on a name conflict wait (bounded 30 s) until the name is listed and re-list, or retry the same `n` when it is free. Release = **remove**, except the highest ticket, which is **started so that it exits at once** and stays as an `exited` tombstone (so no number is ever reused); a tombstone is removed once a higher ticket is visible (S21.4.2). Labels `ciu.reservation.{tier,kind,owner,deadline,scheme,group,override}`. The fit check counts the live (`created`) tickets numbered up to and including its own and starts only if the count is at most `max_concurrent`; otherwise it waits in place, rechecking every few seconds with a notice (`waiting for a gate slot: 1 of 1 in use`), up to `--admission-wait D` (default 10 m), then releases its ticket and the lane is NOT_RUN/`no-headroom` (exit 3, RG-78's class). `--override-admission` starts anyway, disclosed and labelled.
- (d) **Groups, marker, reaping.** The lane's own container and its lane services (RG-75) carry `ciu.reservation.group=<ticket>` and are never counted. On admission the owner creates the run marker `ciu-run-<ticket>` with the true run deadline (admission + the lane's `budget`, or 24 h, + 1 h grace), also written to `run.json`. A ticket is abandoned when its owner is provably dead in the reader's own PID namespace (the owner tuple `{ host, boot_id, pid_ns, pid, start_ticks }`; run-gate already has `pid_ns_inode`, R-39a/R-39e), or it is past its short wait deadline with no marker, or its marker is past its deadline, **and** no member of its group other than the marker holds memory. Every recheck runs the janitor, which **stops** (never removes, never collects) the running members of a group whose marker deadline has passed, found by label, and then releases the ticket as (c) says, never removing the highest (S21.6.1–S21.6.5). **A waiter never collects** (R5-05): `run.json`, the evidence and the inflight record (`.run-gate/inflight/`) live in the owning checkout, which a waiter in another worktree cannot see; collection (R-39) stays with the owning lane's next invocation. Liveness bound: with `max_concurrent = 1` one killed gate holds the slot for nothing (same PID namespace), its wait deadline (before admission) or its run deadline (while running).
- (e) **The ticket image has no default, and it is also the object's image** (R5-06): `run-gate admission set` creates `ciu-admission-<g>` from `ticket_image` too. SPEC-V8 builds tickets from the ciu helper image (S8.5.2b), which does not exist before ciu8. For the v7 build `[admission] ticket_image` names an image already present locally whose entrypoint can be set to a binary that exits 0 at once (the project's own test-runner image works, `--entrypoint /bin/true`); when `enabled = true` and it is absent or unusable run-gate refuses (AGENTS §4.2a: a default would be a silent invention). The v8 port replaces it with the helper image digest; **names and labels do not change.**
- (f) **Outputs.** The LaneResult carries `admission = { tier, ticket, waited_s, override }`; a refusal, a `no-headroom` or a wait is printed with the readings. A host that has no Docker needs `enabled = false` (S21.4.7).
- (g) **Build order** (R5-06): RG-78 (the closed exit table) lands before RG-80, or RG-80 carries RG-78's exit 3 for `no-headroom` as its one reason.
- (h) **Out of scope (v8.1):** bytes, `usable`, PSI, the stack tier and placeholders, the charge and the footprint manifest. A v8.1 participant sharing the daemon counts an 8.0/v7 ticket as 1 and charges it nothing (S21.4.5).

**Consumer follow-through (dstdns, separate package):** set `[admission] enabled = true` and `ticket_image`, run `run-gate admission set --max-concurrent 2` once per daemon, delete `scripts/gate-slot.sh` and every call of it, and remove the cap's prose homes (D-570/D-636 records stay as history; GUIDE §1/§3.4, AGENTS, the runner `mem_limit` comment).

**Oracles:**
1. `max_concurrent = 2`, enabled, the object published: two gates started from **two different worktrees and two different PID namespaces** run, a third waits (`waiting for a gate slot: 2 of 2 in use`) and starts when one ends (the 8.0 half of RG-67's `max_concurrent` oracle, now across worktrees).
2. Ordering: N invocations started at the same instant with `max_concurrent = 1` run strictly one at a time, in ticket order, and no two live tickets ever share a number (inject a slow `docker create` so the creation-time window is exercised).
3. Liveness: `kill -9` of the only slot's holder frees the slot at the next waiter's recheck when they share a PID namespace; killed before admission, after its wait deadline; killed while running, at the marker deadline, where the waiter **stops** the expired container and releases the ticket without collecting it, and the owning lane's next invocation collects it (an injectable clock; the waiter runs in a worktree that cannot see the owner's checkout).
4. Monotony: after the highest ticket releases, the next ticket's number is greater than every number ever visible (a tombstone exists); a tombstone is removed once a higher ticket is visible.
5. `enabled = false` with an object published: no ticket is created and Docker is not invoked for admission (assert no Docker call), the flags are ignored with one notice, `admission = null`.
6. Enabled with no object published: one notice and `unreadable_policy` applied (`refuse` → NOT_RUN/`no-headroom`).
7. The ticket is released on PASS, FAIL, a budget kill and SIGTERM.
8. **Cross-tool interoperability (R5-04):** with a ciu8-format ticket and a run-gate-format ticket on one daemon (each tool creating tickets with the other's helper image), each tool's janitor releases the other's **abandoned** ticket and neither releases the other's **live** one; the labels of both parse under the one grammar (a fixture of the `label_value_grammar` surface), and a ticket whose owner label is malformed is counted live and reported. **Same-namespace case (r6):** a ticket of the other tool whose owner is dead **in the same PID namespace** is freed at the next recheck, which holds only if both tools write the pinned forms (`pid_ns` = decimal inode string of `/proc/self/ns/pid`, `boot_id` = stripped `/proc/sys/kernel/random/boot_id`, `host` = unqualified `gethostname()`; SPEC-V8 S21.4.8); a fixture with a differing form must fall back to the deadline path and never release a live ticket.
9. A controlled wrong implementation that orders by Docker's `Created` time fails oracle 2; one that **removes** the highest ticket instead of tombstoning it fails oracle 4; one that reads the limit from the local config instead of the published object fails a test with two worktrees whose configs differ.

**Spec owner:** SPEC (execution contract, admission: new subsection); contract of record SPEC-V8 draft.11 S21.1–S21.4, S21.6, S21.8, S21.9.

**v8: absorb.** This is ciu8's V8-38 (checkpoint D, `gate/admission.py`); the oracles above are its parity tests. Proposal row N28 (`CIU-V8-TESTING-GATE-PROPOSAL.md` §4.11). Related: RG-67 (Amendment 4), RG-78 (the `no-headroom` reason), RG-79.

### Status — FIXED 2026-10-04 (rev 49) in two implementation packages: (1) Docker-name CAS ticket allocation/release, published generations, disabled-by-default switch and budget start at admission; (2) owner PID-namespace proof, wait/run deadlines, group reaping, tombstone cleanup and the shared v8 label fixture. Byte admission, stack tickets and v8.1 policy stay out of scope.

### Amendment 1 (2026-10-04): operator status and doctor preflight

`status` provides a read-only view of the local Docker daemon's published
count cap and ticket queue, alongside run-gate's internal exec locks and the
selected project's inflight records. It decodes live tickets and tombstones
with the shared label grammar; it never calls the janitor or any Docker
mutation. `doctor`, when `[admission] enabled = true`, verifies that the
configured ticket image is local using image inspect only, that a valid
`ciu-admission-<g>` object is published, and that `max_concurrent` is a
readable positive integer. Each ordinary setup failure names its repair
command or exact config field. If a visible object's identity labels are
unreadable, doctor names that object and reports that `admission set` refuses
to replace it; the daemon owner must resolve that specific object before
publishing another cap.

**Status — FIXED 2026-10-04 (rev 51).** The `status` JSON fixture covers one
running ticket, one queued ticket, and one dead-owner ticket; doctor oracles
cover missing image, missing publication, and unreadable cap. The shared
module remains independent of run-gate globals for direct CIU v8 porting.

## RG-81 — source-backed Assay lanes reject the verdict shape of an editable install

**Observed:** internal vbpub lanes omit `assay_command` and pins, then install
Assay from the selected worktree with `pip install -e`. Assay intentionally
omits `judge_provenance` for a source checkout because there is no built
artifact to hash. Run-gate nevertheless required artifact provenance for every
Assay verdict, so healthy internal source lanes failed after the judge ran.

**Contract:** a fresh attempt clears its previous verdict before setup begins.
Source mode uses isolated Python to reject a consumer-local `assay` module or
package without executing it, while allowing a namespace-only directory,
then checks that the installed package spec resolves to the selected tree's
`assay/src/assay/__init__.py`. Both the check and actual `assay.cli` invocation
use `-I`, so a `PYTHONPATH` shadow cannot replace the verified package. The
source command invokes `assay.cli` through that same interpreter and requires
a non-empty `assay_version` plus a Git `commit` matching the selected run
commit. Run-Gate accepts full 40-hex SHA-1 and 64-hex SHA-256 IDs at this
identity boundary; Assay's P22 snapshot source still requires SHA-1 object
storage for high-rigor snapshot lanes. External explicit-command mode
continues to require full artifact `judge_provenance`; no artifact digest is

synthesized for editable source. Integer inflight schema 2 stores `source` or
`artifact`, and re-attachment uses that launch-time mode. Schema 2 requires
the mode key; Assay records also require non-empty verdict and progress paths,
while non-Assay records cannot carry Assay artifact paths. On container-runner
records, corrupted mode or path combinations, including artifact paths other
than the exact derived lane paths, refuse before inventory Docker probes and
admission. A command lane with a null mode and an Assay verdict path refuses
as well. The launch mode is attached to the run
record only after the recorded container is proven to be followed, re-attached,
or collected, so a lost artifact-mode container cannot override the source
mode of its fresh replacement. If a follower is promoted, the private mode
stays on the run record until `_dispatch` parses the verdict; `finish()` then
records the parsed outcome without that private field. `--fresh`
discards the old result only after its container is confirmed stopped. For an
older-schema record marked with a non-container runner, `--fresh` refuses as
well; its lifecycle owner must confirm the run is over before the recovery
record is removed. If the current lane kind changed away from Assay, its
recorded mode also refuses reinterpretation as a command result. Private mode
state does not enter history or the parsed public record.

For recovery safety, a container-runner record left after an Assay lane
changes to host or exec mode refuses before imported inventory, admission, or
execution. Ephemeral inventory probes use the configured user and extra
mounts. Sequence-name records with malformed identity modes fail closed with
recovery guidance.

**Oracles:** a matching internal source verdict maps all six closed Assay
outcomes; missing identity and a verdict for a different commit are ERROR; a
same-commit previous PASS is deleted before a fresh attempt; external
artifact mode without judge provenance stays ERROR; a local `assay` shadow
that forges `__file__` is rejected without running its marker; a local
`pip.py` cannot replace pip; and an `assay` executable on `PATH` cannot
replace the checked Python module. A malicious `PYTHONPATH` package cannot
replace the verified module or execute its marker; a namespace-only consumer
directory passes, while a regular local package refuses without execution.
The source identity path accepts the 64-hex commit read from a real
SHA-256-format Git repository; this does not claim Assay high-rigor snapshot
support for SHA-256. Re-attachment follows the recorded identity mode after
config changes and refuses missing mode, substituted/NUL artifact paths, or a
changed lane kind before Docker access; a command record with a null mode and
Assay path refuses before Docker too. Imported-lane contract validation
refuses before the inventory Docker probe. Lost-container recovery
keeps today's mode, and promoted-follower parsing succeeds with the recorded
mode while history/public state omit it. An older-schema exec-runner record
refuses `--fresh` without touching the runner. Unknown-schema recovery advice
offers `--fresh` only for ephemeral-container lanes; host and exec lanes name
the lifecycle-owner confirmation and recovery-record removal path instead.
Sequence nodes and all members are checked before imported Assay inventory or
admission; an old record under a lane now configured as a sequence refuses.
Foreign-runner records refuse even when `--fresh` is requested. The source
identity construction assertion now matches the `PathFinder` implementation,
and `CHANGES.md` names rev 53 and the schema-1 recovery requirement. Null and
floating-point schema versions refuse as malformed.

**Rev 53 oracles:** a container-runner Assay record surviving a switch to
host or exec mode refuses before imported inventory and remains on disk until
the prior container's lifecycle owner confirms it stopped. Ephemeral inventory
probe argv includes every configured extra mount and the lane's configured
container user. Sequence-root records with list or object identity-mode values
return a closed recovery refusal before inventory or admission.

**Files:** `run-gate.py`, `tests/test_run_gate.py`, `SPEC.md`, `README.md`,
`docs/DESIGN-GUIDE.md`, `CONSUMERS.md`, `CHANGES.md`, and this backlog entry.

### Status — FIXED in run-gate 23.10.0 (2026-10-07; rev 54). Evidence: `CHANGES.md` [23.10.0] "Source-backed Assay identity and recovery (RG-81, rev 54 ...)" and "RG-81 recovery and inventory follow-up (rev 53)"; the release ran the registered `selftest`.

## RG-82 — Adopt cli-extended (unified adoption, order 7 of 8)

**Status: PARTIAL (checked 2026-10-21 against main). Delivered in run-gate 24.0.0/24.0.1: the wheel is the only supported interface (design D2: no zero-install script; D3 in part: SemVer is the public identity, but `__revision__` (currently 68) and the persisted `revision`/`run_gate_revision` keys remain as provenance). NOT delivered: the design's Q9 rename of those keys to `run_gate_version`; the cli-extended adoption itself (the grammar re-registration, `cli-extended` as a wheel dependency, `unexpected_exceptions="report"`, surface lifecycle, skills/doctor verbs); `pyproject.toml` still has `dependencies = []` and `run_gate.py` still defines `RunGateArgumentParser`. Design of record: [`docs/DESIGN-RG82-RUN-GATE-24.md`](docs/DESIGN-RG82-RUN-GATE-24.md). Filed 2026-10-05 by the cli-extended unified-adoption program, W10, as RG-81; renumbered RG-82 when merged with main, whose RG-81 is the source-backed Assay lane entry above.**

**Source documents.** [`libraries/cli-extended/docs/PROGRAM-2026-10-UNIFIED-ADOPTION.md`](../libraries/cli-extended/docs/PROGRAM-2026-10-UNIFIED-ADOPTION.md) (decisions CX-D1..CX-D12, section "W10 - planned adoptions"; CX-D12: run-gate fully adopts, independent of the v8 merge into ciu) and [`libraries/cli-extended/docs/ADOPTION-CHECKLIST.md`](../libraries/cli-extended/docs/ADOPTION-CHECKLIST.md) (AC-01..AC-25). **Dependency:** cli-extended 0.2.0 released first (W8, the controller). Not executed in the program's session.

**Observed mechanism (verified in source).** `run-gate.py` is one 11302-line module (`run_gate.py` is a committed symlink to it, `pyproject.toml` `py-modules = ["run_gate", "run_gate_admission"]`, console script `run-gate = "run_gate:main"`, `dependencies = []` at `:34` with the comment "stdlib-only is the design win"). The same file is the gate entrypoint of other projects through committed symlinks: `assay/run-gate.py`, `ciu/run-gate.py` and `pwmcp/run-gate.py` all point at `../run-gate-project/run-gate.py`. It contains no `cli_extended` reference. (Line numbers below were taken at filing time, before main's rev 51–54 changes; re-locate by content.)

- Grammar and parser (AC-03, AC-04, AC-07): `RunGateArgumentParser(argparse.ArgumentParser)` at `run-gate.py:311`; one `_dispatch` builds `RunGateArgumentParser(add_help=False, prog=PROG)` at `:10468` with an overloaded positional `lane` (and `target`) that also selects the sub-commands `validate-pointers` (`:10646`) and `doctor` (`:10722`), 25 `add_argument(` calls, and flag-style modes (`--version`, `--list`, `--check-env`, `admission set|show`, `status`, ...). CX-D12 requires the whole grammar re-registered (real verbs/arguments/options), not wrapped.
- Version (AC-01): `--version` is a `store_true` flag (`:10473`) printing `run-gate rev <__revision__>` (`:10550-10551`) where `__revision__` is a hand-bumped integer (`:17`); the wheel's version comes from setuptools-scm (`pyproject.toml` `dynamic = ["version"]`, tag regex `run-gate-v*`). The library's resolver requires a semver string from installed metadata and/or a VERSION file and has no literal fallback; the carve must decide how the integer revision (used in provenance and docs, e.g. "rev 49") coexists with it (library change request against cli-extended if it cannot).
- Exception boundary (AC-10, AC-11): `main()` at `:11261` installs a SIGTERM-as-exit handler and wraps `_dispatch` in its own try/except around `SystemExit`/`KeyboardInterrupt` (five `SystemExit` mentions); the module has 16 `except Exception` sites (e.g. `:1901, :1936, :2314, :2549, :2574, :3936, :7018, :8432, :8518, :9210, :9424, :9539, :9557, :9666, :9750, :9810`), most of them deliberate lane-isolation guards that must be classified one by one. The closed exit-code table (RG-78, "closed exit mapping" in the module docstring) must survive: `unexpected_exceptions="report"` exits 1, so the carve must map the table to `CliFailure` exit codes explicitly. No `--traceback` exists.
- `--json` (AC-05): `main()` decides on the literal test `"--json" not in arguments` (`:11273`) before parsing; this is a hand-rolled copy of a library-owned control.
- `--dry-run` / `--yes` (AC-05, AC-12): own `--dry-run` at `:10527` (RG-8 resolved argv/mounts/slice without executing); no `--yes` found. Becomes `VerbSpec(dry_run=True)` with the same output.
- `sys.path` (AC-25): `run-gate.py:148-151` inserts its own module directory (to import `run_gate_admission` when loaded as a console script); none toward `libraries/cli-extended`. The zero-install property is a documented design requirement (the RG-51 comment near the top of the file states the launcher "must run on a fresh clone with zero installs"): a real wheel dependency (CX-D1) and the symlinked copies in assay/ciu/pwmcp mean the carve must say how a bare checkout obtains `cli_extended` (CX-D3: installed library for scripts, zipimport from the verified release wheel where no pip exists), without weakening the existing zero-install guarantee silently.
- Skills (AC-19): `.claude/skills/run-gate-cli/SKILL.md` is the source tree; move to package data and register `skills`.
- Doctor (AC-20): `run-gate doctor` exists (RG-9, handler dispatched at `:10722`); it becomes the shared `doctor` verb with its per-lane/toolchain checks as named checks.
- Tests (AC-23): `tests/test_run_gate.py:474` (`run_tool`), `:725` and `tests/test_run_gate_admission.py:655` each call `subprocess.run([sys.executable, <run-gate.py or symlink>, ...])`, with the module-level symlink fixture at `tests/test_run_gate.py:54-56`; these are the candidates for `invoke_script(home=..., ...)`. See RG-83: the same suite already leaked into the real home once.

**Common shape (tick each, cite the AC row).**

- [ ] `[project].dependencies` gains `cli-extended>=0.2.0` (currently `[]`); no vendoring; `py-modules` unchanged unless the carve splits the module (AC-24).
- [ ] Resolve the zero-install question for the script and its three symlinked copies (CX-D3); no `sys.path`/`PYTHONPATH` onto the library in project sources (AC-25).
- [ ] `CliIdentity.resolve(...)` and an explicit story for `__revision__` (AC-01, AC-02).
- [ ] Re-register the full grammar (CX-D12): lane/target arguments, `doctor`, `validate-pointers`, `admission`, `status`, `--list`, `--check-env`, `--json`, `--dry-run`, ... as verbs and options; delete `RunGateArgumentParser` (AC-03, AC-04, AC-05, AC-06, AC-07).
- [ ] `unexpected_exceptions="report"` with the closed exit table preserved; classify the 16 `except Exception` sites (AC-10, AC-11).
- [ ] Surface lifecycle: review/manifest/spec, `surface check` (AC-16, AC-17, AC-18).
- [ ] Skills via `register_skills_verbs` (AC-19); `doctor` as the shared verb (AC-20).
- [ ] Tests: `assert_cli_contract`, `invoke_script` (fixing RG-83), plugin if a catalog exists (AC-21, AC-22, AC-23).

**Acceptance.** `cli-extended audit` reports no `fail`; `cli-extended surface check` passes; run-gate's own registered gate passes (`run-gate.toml`; read the verdict in a separate step); a released run-gate version is deployed (merge + `cmru release` + devcontainer install; remember "two same-project releases leave two artifact dirs"). The assay, ciu and pwmcp symlinks keep working from a fresh clone.

**Oracles.** For every existing lane in the estate, `run-gate <lane> --dry-run` output is byte-identical before and after (golden); every refusal keeps its exit code from the RG-78 table; a controlled wrong implementation that maps an unexpected exception to exit 1 where the table says another code fails the exit-table test; `python3 assay/run-gate.py --version` (through the symlink) works in a checkout with no installed `cli_extended`, or the documented CX-D3 bootstrap is the only extra step.

## RG-83 — `install_fake_assay` writes its fake `assay` and `assay.real` into the first entry of the real `$PATH` (the operator's `~/.local/bin`) in tests that have not isolated PATH

**Status: FIXED by RG-87 (2026-10-07): the leak mechanism (shims written into the real `PATH[0]`) recurred on 2026-10-06 and is closed there, with a session guard; see the RG-87 section below. The other asks here (repoint HOME/XDG at tmp, the `invoke_script(home=...)` route) are NOT done and stay tracked under RG-82 AC-23. Originally filed 2026-10-05 by the cli-extended unified-adoption program, W10, as RG-82; renumbered RG-83 at the merge with main; severity Major: a test run replaces or shadows the operator's real tool on the host.**

**Observed (source and filesystem; line numbers at filing time).**

- `tests/test_run_gate.py:355` is `path = shim_dir_of(monkeypatch) / name` inside `install_fake_assay` (def at `:348`), and `shim_dir_of` (`:418-419`) is `return Path(os.environ["PATH"].split(":")[0])`: the first `$PATH` entry, whatever it is. `:360` writes `<name>.real` and `:362` writes the wrapper `<name>` there, both with `chmod +x`. Nothing in `install_fake_assay` creates an isolated directory or sets `PATH`.
- The first entry is only a throwaway directory when a test has already called a fake-docker fixture, which does `monkeypatch.setenv("PATH", f"{shim_dir}:{os.environ['PATH']}")` (`:280`). Two call sites do not: `TestRG76AssayLaneImports._project` (class at `:8411`, `def _project` at `:8424`) calls `install_fake_assay(...)` at `:8455` with no prior PATH isolation, and `test_import_all_drops_a_lane_removed_from_inventory` calls it again at `:8504`. In the devcontainer `$PATH` starts with `<home>/.local/bin`, so those tests write there. `_judge` (`:6509`) has eleven or more callers (e.g. `:6517, :6533, :7825`); the ones read (`:6513-6517`) call `fake_docker_executing` first, so they are safe only by call order, and the remaining callers were not individually audited when this was filed.
- On 2026-10-04 14:36 the real directory held `~/.local/bin/assay` (633 bytes, mode 755, the wrapper that begins `if [ "$1" != "run" ]; then exec "$0.real" "$@"; fi`) and `~/.local/bin/assay.real` (391 bytes, mode 744), whose body is the `INVENTORY` JSON of `TestRG76AssayLaneImports` (lanes `alpha`, `beta`, `gamma`, `assay_version` 7.2.0), exactly what `:8455` writes. Both were still present when this entry was filed. They were NOT deleted (operator instruction); the operator decides. **Update 2026-10-05:** with operator approval both files were verified (same fake wrapper and three-lane inventory) and removed. They had been the ONLY `assay` on the devcontainer `PATH`, and no real assay was installed in `~/.venv`, so every `assay` call on the cockpit had been answered by the stub. assay 7.2.0 was reinstalled into `~/.venv` from the sha256-verified release wheel. The test defect itself remains open.

**Why it matters.** Any shell on the host that resolves `assay` through `~/.local/bin` runs the fake (it prints a three-lane inventory for `lanes --json` and fabricates a PASS/FAIL verdict file for `run`), and a genuine `assay` installed at that path would have been overwritten (not determined: whether one existed). A gate that calls `assay` could therefore be judged by a stub.

**Proposed fix direction.** `install_fake_assay` must never write into an inherited directory: create `tmp_path / "bin"` (or take the directory as a required argument), prepend it with `monkeypatch.setenv("PATH", ...)`, and point `HOME`/`XDG_*` at `tmp_path`. This is what `cli_extended.testing.invoke_script(..., home=...)` already enforces for subprocess tests (AC-23); the in-process variant needs the same guarantee. Add a suite-level guard (an autouse fixture or `conftest` check) that fails the session if `$HOME/.local/bin` gains or changes any file during the run.

**Oracles.** After the full `tests/test_run_gate.py` run with a sentinel `HOME`, `$HOME/.local/bin` is byte-for-byte unchanged (compare a before/after listing with hashes); the guard fixture fails a deliberately wrong test that still writes to `PATH.split(":")[0]` without isolating `PATH`; the existing 28 `install_fake_assay` call sites (29 text matches including its `def`) still pass; controlled wrong implementation: isolating only `HOME` while leaving `PATH` untouched fails the first oracle.

**Related:** RG-82 (the cli-extended `invoke_script(home=...)` adoption), the cli-extended program's oracle rule B ("never write to the real `$HOME`; a run-gate test leaked a fake `assay` into the real `~/.local/bin` on 2026-10-04").

## RG-84 — run-gate runs happily as an unreaping PID 1 and reports lane verdicts from a container that can no longer fork

**Status:** FIXED in run-gate 23.10.0 (2026-10-07; filed 2026-10-05 as RG-83, renumbered RG-84 at the merge with main; rev 55). Evidence: `CHANGES.md` [23.10.0] "Init and cgroup resource-event guard (RG-84, filed as RG-83, rev 55)"; live PID 1 and low-pids acceptance passed; the release ran the registered `selftest`. See the [live acceptance report](nyxloom-trove/reports/run-gate-RG84-live-acceptance-2026-10-05.md).

**Observed.** `cmru tester-gate` started `tester-unified:local` without `--init` (cmru KI-52), so `./run-gate.py --base main assay-r2` ran as PID 1 of container `pedantic_antonelli`. git's detached auto-maintenance orphaned one `git` per commit to that PID 1, which never reaps; 19,108 zombies filled `pids.max` (19,115/19,117) at 03:11Z. The operator's contamination notice requires discarding the campaign's Assay state and progress and invalidates all post-03:11Z candidate outcomes and its final verdict; none are evidence for this entry. run-gate's own `docker run` launches already pass `--init` (`run-gate.py:5873`, `:9856` at filing time); the gap is run-gate *being* PID 1 under someone else's launcher.

**Expected / fix.**
- (a) At start-up, when `os.getpid() == 1`, refuse with an infrastructure error naming the remedy ("run-gate is PID 1 with no init: start the container with `--init` (docker) or `init: true` (compose)"). An explicit opt-out is not provided: an unreaping PID 1 is not a safe supervisor for process-heavy lanes.
- (b) Before and after each real lane, read `pids.events` (`max`) and `memory.events` (`oom_kill`) from the cgroup containing run-gate. Any increase makes the lane verdict an infrastructure error regardless of its raw exit status (generic guard; assay B145 is the in-judge guard). Missing, malformed, moved, or unreadable cgroup data is also an infrastructure error; dry runs do not sample counters.

**Oracles.** The live PID 1 refusal and low-`--pids-limit` checks passed in a detached `tester-unified` container; the latter's command returned zero while `pids.events:max` increased, and run-gate returned ERROR with raw `exit_code: 0` retained. Tests cover a changed `memory.events:oom_kill` counter, unchanged counters, unreadable files, moved cgroups, and raw-status preservation. The registered `selftest` lane with 100% changed-line coverage remains pending.

**Related:** cmru KI-52 (launcher without `--init`; git `maintenance.autoDetach` mechanism and image hardening), assay B145, dstdns D-670 TEST-RUNNER-INIT (same mechanism under a `sleep infinity` runner).

## RG-86 — every ephemeral gate container sees the whole main checkout (all ignored files, all worktrees) and the git remote credential

**Status:** FIXED in run-gate 23.10.0 (2026-10-07; filed 2026-10-06, package RG-NARROW). Evidence: `CHANGES.md` [23.10.0] "Narrow container mounts and credential-free git config (RG-86)." (package RG-NARROW); review rounds are in `nyxloom-trove/reports/run-gate-RG-NARROW-2026-10-REPORT.md`.

**Observed.** `resolve_repo_and_worktree` returns the common-dir owner as `repo`, and `dual_mount_flags(repo, ...)` bind-mounted that whole checkout read-write at both its physical and namespace paths for every ephemeral lane and probe. Every gate container of every project therefore saw the main checkout, every other worktree and every git-ignored file in them (including `cmru.secret.toml`), and could read `.git/config`, whose `remote.origin.url` embeds a credential. Only cmru's own gate wrapper hid one named file.

**Operator decisions (2026-10-06).** run-gate operates only on the worktree it is started for, and has NO knowledge of any project's secret files: isolation comes from mounting less, not from masking named files.

**Fix (`container_mount_flags`, one mount set for lanes and probes).**
- Linked worktree: the judged worktree plus the git common dir, each dual-mounted (physical + namespace path), read-write (ciu v8 SPEC S16.4.9; assay's snapshot runs `git worktree add`), plus `<repo>/.run-gate` for assay lanes that declare no `state_root`. The rest of the main checkout and every other worktree are not mounted. The judged worktree keeps all its own files, git-ignored overlays and rendered files included.
- `<common>/config` (and `config.worktree` files) are overlaid read-only with a per-run sanitized copy kept in a private temp dir: userinfo stripped from every URL value, `credential.*`, `*.extraheader`, `include*`, `core.askpass`/`sshCommand`, password/token-like keys and credential-bearing `url.*.insteadOf` rewrites dropped. Generic git hygiene; no project knowledge.
- Plain (main) checkout: ephemeral lanes and probes are REFUSED unless `--allow-main-checkout` or `RUN_GATE_ALLOW_MAIN_CHECKOUT=1`; the opt-in WARNs that every ignored file is visible and still sanitizes the config.
- `mode = "exec"` lanes are not affected: those containers belong to ciu or the project's stack.
- Round 3 (review fixes): the credential key denylist drops whole `sendemail.*`/`imap.*` sections, any key ending in pass/passwd/password/token/secret/apikey/api-key/api_key, and treats `<x>+http(s)://` as a web scheme; `<common>/modules/*/config` is sanitized too. Prune hazard: `git worktree prune` inside the container deleted sibling worktrees' admin dirs on the HOST because the common dir is read-write, so every sibling `<common>/worktrees/<name>` is hidden under an empty read-only mount (prune fails EBUSY on the mountpoint).
- Follow-up to consider (D3, not done): the `<repo>/.run-gate` read-write mount for assay lanes could be narrowed to `.run-gate/assay-state`; TMPDIR and `GIT_CEILING_DIRECTORIES` also point into `.run-gate` (see RG-85), so that needs care.

**Consequence.** cmru's gate-side masking of its secret file (`cmru/tools/run_release_gate.py`) becomes removable once this ships; cmru tracks that. Callers that ran ephemeral lanes from a main checkout (nyxloom-merge-p post-merge gates, Buildkite agents) must use a worktree or opt in; listed in the RG-NARROW report.

**Oracles.** Mount-set unit tests for both checkout kinds, sanitizer tests for every credential form, refusal and opt-in tests, an exec-lane-on-main test, and a real-container smoke test asserting that a planted ignored secret, the main checkout's files and a sibling worktree are absent, the worktree's own ignored file is present, no credential is visible, and `git log`/`status`/`diff`/`rev-parse` work. Planted regressions (whole repo mounted, sanitizer skipped, main checkout allowed without opt-in) are each killed.

## RG-85 — assay lanes need `.run-gate/` to exist before launch (TMPDIR and ceiling point into it)

**Status:** FIXED in the RG-55 candidate. Filed 2026-10-06 during the 23.10.0 release-prep review (`run-gate-2310-adopt`). Severity Minor: the release gate (`selftest`) is unaffected, because it creates its own scratch root.

**Observed.**
- `assay.toml:43` and `:84` set `TMPDIR` and `GIT_CEILING_DIRECTORIES` to `/worktree/.run-gate`.
- In a fresh checkout that directory does not exist. Python silently ignores a nonexistent `TMPDIR`, so tests fall back to `/tmp`.
- Result: `assay-r1 --base main` failed with 116 tests, and it returned NOT_RUN when no writable `.run-gate` state mount existed. Both passed once `.run-gate/` was created by hand.

**Fix.** Run-Gate creates and validates its default `.run-gate/` root before container mounting or a fresh bare-host Assay launch. `build_assay_inner` derives `TMPDIR` and `GIT_CEILING_DIRECTORIES` from that same verified mount path; the consumer assay.toml explicitly passes both values through to pytest. This avoids both the missing-directory fallback and the old guessed `/worktree/.run-gate` namespace path.

**Oracles.** Unit tests require fresh bare-host state-root creation, reject a symlink root, pin both derived environment assignments, and require R1/R2 to pass them through. The registered assay-r1 lane must PASS from a fresh checkout with no manual setup; removing root creation or either derived assignment must fail a targeted test and this live lane.

## RG-87 — `shim_dir_of` wrote test shims into the first writable real `$PATH` directory and replaced the operator's real `assay` with a fabricating fake

**Status:** FIXED by package `run-gate-shimleak` (2026-10-07), shipped in the same untagged 23.10.0 release; `__revision__` unchanged because only tests changed. Severity Major (damaged the developer host). Recurrence of RG-83, which is closed by the same fix.

**Incident (2026-10-06 22:51).** `tests/test_run_gate.py` `shim_dir_of(monkeypatch)` returned the FIRST entry of `$PATH` whenever that directory was writable. `install_fake_assay` then wrote `<dir>/assay` (a wrapper that fabricates PASS verdict JSON with a fake digest) and `<dir>/assay.real` there. On the devcontainer `PATH[0]` is `<home>/.local/bin`, so a test run outside tester-unified replaced the user's real `assay`. Every later `assay` call on the host ran the fake, and `assay run --verdict-json` wrote fabricated verdicts. The controller removed the files and kept copies in its scratchpad.

**Root cause.** The helper's writability probe was meant only to detect tester-unified's read-only venv bin and fall back to a private dir. It treated "writable" as "safe", so any writable pre-existing `PATH` directory (the common case outside tester-unified) was written into. Shims were only isolated by accident, when `fake_docker` had already prepended its own `tmp_path/shim`.

**Fix.**
- `shim_dir_of` returns `PATH[0]` only when that directory is one this suite created (`fake_docker` registers its `tmp_path/shim`). Otherwise it makes a private `run-gate-test-bin-*` dir and PREPENDS it via `monkeypatch.setenv`. No pre-existing `PATH` directory is ever written to.
- `tests/conftest.py` gains a session guard (`pytest_sessionstart`/`pytest_sessionfinish`): it snapshots every `PATH` directory plus `$HOME/.local/bin` and `$HOME/.venv/bin` (entry name, mode, size, mtime_ns) and fails the session with exit code 1 if anything was created, modified or removed there.
- Oracles: `test_rg87_shims_never_land_in_a_preexisting_path_dir` and `test_rg87_fake_docker_dir_is_reused_for_later_shims` in `tests/test_run_gate.py`; `tests/test_path_write_guard.py` plants a write into a PATH dir and into `$HOME/.local/bin` in a real inner pytest session and requires the session to fail. Plants: restoring the `PATH[0]` behaviour fails the first oracle; disabling the guard hook fails the two planted-write tests.

## RG-88 — nullable unavailable-DAMON measurements crash footprint disclosure formatting

**Status:** FIXED in run-gate-v24.0.0 (reconciled against the tag 2026-10-21;
the guard is absent from run-gate-v23.10.0 and present in run-gate-v24.0.0).
Formatter guard and regression oracle were implemented in Run-Gate rev 56. Severity
Minor: the exception occurs during profile cleanup and does not alter the lane
verdict, but loses valid profile-resource disclosure.

**Observed.** A valid profile summary may contain
`resources.damon.hot_bytes = null` when DAMON is unavailable. The footprint
disclosure assumed both `damon` and `hot_bytes` were objects and called
`.get("p90")`; cleanup then logged `profiling cleanup crashed unexpectedly`
and omitted otherwise valid profile resources.

**Fix and oracle.** The formatter checks that `damon` and `hot_bytes` are
objects before reading `p90`, while retaining the rest of the disclosure.
`tests/test_run_gate.py::test_unavailable_damon_with_null_hot_bytes_keeps_the_disclosure`
plants the unavailable-DAMON shape and asserts the line survives without a
cleanup exception.

## RG-89 — native Assay R2 has no trusted ancestor-counter view in the private-cgroup test environment

**Status:** IN PROGRESS. The read-only observer socket shipped in source
revision 58; exact registered gates and release are pending. Filed 2026-10-07
after the RG-55 Run-Gate rev 56 candidate's Assay 8.0.0 R2 attempt stopped
before candidate execution. Severity Major: without a supported observer
path, registered native mutation lanes return `ERROR/EXEC_FAILED` before
judging any mutants.

**Observed.** Assay B145 intentionally refuses native R2 when the cgroup
namespace hides process ancestors, because it cannot soundly observe
`pids.events`/`memory.events` at enforcing ancestors. Run-Gate's tester-unified
container retains a private cgroup namespace, so `/proc/thread-self/cgroup`
resolves to `/` and Assay reports that the process's parent cgroups are hidden.
The RG-55 attempt ran the R0 baseline, then returned `ERROR/EXEC_FAILED` with
all three candidates pending. The exact verdict and progress artifacts are in
the candidate worktree's ignored `scripts/cgroup-profiler/.assay/` directory.

**Constraint.** Do not bypass this refusal with `--cgroupns=host`; gate and
workload namespaces remain private. A read-only external view must not become
a candidate-controlled source of evidence or leak broader host process data.

**Fix direction.** Coordinate a supported Run-Gate/Assay/tester-unified
observer contract that can bind before/after resource-event samples to the
exact executing candidate and its real enforcing ancestors while the gate
container retains a private cgroup namespace. Preserve fail-closed behavior
when identity, ancestry, mounts, or counters cannot be verified. The design
must also prevent unrelated sibling activity from being attributed as a
candidate result; if attribution is uncertain, no mutant bucket may be
fabricated.

**Oracles.** Native R2 reaches candidate execution in the standard private-
cgroup-namespace tester environment with a trusted exact-candidate observer;
the worker's cgroup identity and sampled ancestry are bound across each
candidate window. Missing/hidden/overmounted ancestors and missing enforcing
counters still refuse before mutation. A real candidate resource-limit event
is classified as infrastructure, never `killed`; unrelated sibling activity
cannot produce a candidate kill or survivor. No gate/test container joins the
host cgroup namespace or receives an unbounded host-process view.

Run-Gate must also query cgprofile's version before launching an opted-in lane
and refuse as infrastructure unless the control response advertises observer
contract 2, the configured socket path, and `listening = true`. The observer
option is valid for any resolved `mode = "ephemeral"` environment, not only
the environment named `tester-unified`.

## RG-90 — append-only Assay progress leaks the previous run's candidate into the current status

**Status:** FIXED (rev 60; the original stale-candidate report and the
follow-up malformed-current-run ETA finding are both closed).

**Observed.** Assay appends a `{"event":"run"}` header for every invocation
to the same progress JSONL path so `--resume` can preserve its history. Run-
Gate's `ProgressWatch._newest()` previously selected the last
`candidate_index` anywhere in the file and ignored those run boundaries. A
new R2 invocation therefore displayed the previous invocation's last
candidate as current progress. Its fresh file mtime could also make the old
candidate look newly active; a stale file on re-attach could seed the stall
clock from an event that did not belong to the current run. Separately,
Assay preserves campaign-wide `candidate_index` values but restarts `elapsed_s`
at each run header; dividing those fields directly exaggerates the rate after
a resume.

**Fix direction.** Treat the latest valid Assay `event = "run"` record as the
start of the active progress segment. Ignore candidate events before it, and
when a live watcher sees a newer run header, reset its candidate, ETA, and
silence baselines. Compute rate from candidate events in that segment and use
Assay's `pending_total` for the remaining-work estimate when available. Keep
the file append-only so Assay's own resume history is preserved. Streams
predating run headers retain their legacy behavior.

The final review also found a related declaration boundary: when a current
`run` header exists but its `candidates` event omits or invalidates
`pending_total`, do not fall back to `candidate_total - candidate_index`.
That index is campaign-wide and its remainder is not authoritative for this
invocation. The legacy index fallback is limited to streams with no `run`
header.

**Oracles.** A fresh watcher over old candidates plus a current run header
reports no candidate progress and cannot stall on the old event. An already
attached watcher observes the new header, clears prior state, and reports only
the new run's candidates. A resumed campaign with a high campaign index and
low run-relative elapsed time reports rate and ETA from current-run candidate
events and pending work. Same-run movement, re-attach silence, torn-line
handling, malformed/missing current-run `pending_total`, and legacy streams
without headers continue to pass.

## RG-91 — cgprofile control requests violate newline-delimited socket framing

**Status:** FIXED in source revision 65 in the current release candidate;
byte-at-a-time framing regressions pass, with the exact registered gate and
release pending.

**Observed.** The daemon dispatches a request at its first newline. Both the
control client and the streaming watch client sent indented JSON, so the first
line was only `{` and the daemon rejected a valid request as `bad-argument`.
The existing socket test read to EOF, which did not exercise the daemon's
newline framing.

**Fix and oracle.** Both clients now send compact single-line JSON followed by
one newline. The socket fixture reads one byte at a time and dispatches at the
first newline; control and watch tests assert the received line is complete
valid JSON. The default auto transport may otherwise hide the control failure
by falling back to Docker exec, but an explicit socket transport still fails.

## RG-92 — cgroup observer unavailability is mapped to a product FAIL

**Status: FIXED IN THE CONTRACT-2 CANDIDATE; exact registered gate pending.**

Assay's `NO_MEASUREMENT/CGROUP_OBSERVATION_UNAVAILABLE` means native R2 could
not start because its required resource counters were unavailable. Run-Gate
previously mapped every Assay `NO_MEASUREMENT` to FAIL, so a missing observer or
hidden hierarchy looked like a product regression.

**Fix:** validate the claim and evidence arrays before mapping the R2 refusal.
If every other claim and evidence entry passed, map it to infrastructure
`ERROR`. Preserve `BUDGET_EXCEEDED` when another result has that status, and
preserve product `FAIL` when another result is `FAIL`, `INCONCLUSIVE`, or a
different `NO_MEASUREMENT`. Malformed arrays or records map to `ERROR`; the raw
Assay outcome and reason remain in the result. **Historical rule, superseded
by RG-243 (2026-11-07):** the observer launch guard derived the host Docker GID
from the root-owned `/run/cgprofile` control directory's numeric group instead
of the devcontainer's possibly unrelated `docker` group-name entry, and
refused if that source was not root-owned with a non-root group and mode
`0770`.

**Oracle:** reason-specific tests prove an isolated R2 observer refusal maps
to ERROR, independent R1/R3 failures and evidence failures remain FAIL, a
budget stop remains `BUDGET_EXCEEDED`, and malformed records map to ERROR;
`EMPTY_COVERAGE` remains FAIL. Observer tests cover a matching Docker group,
an unavailable or unsafe group source, and a dedicated observer GID. README,
DESIGN-GUIDE, CONSUMERS and SPEC state the mapping; the exact registered
`selftest` and observer lanes provide integration evidence.

## RG-93 — tester can plant a shared Git hook for a later host commit

**Status:** FIXED IN CANDIDATE rev 67; focused mount tests pass; registered real-container lane pending. Severity High: a gate could execute tester-controlled code later on the host.

**Observed.** RG-86 intentionally keeps the shared Git directory read-write so lanes can write objects and commit. Sanitized, read-only config overlays did not protect `<common>/hooks`, however. A tester could write `post-commit` there; a later host `git commit` in that worktree would execute it. The same mount left `<common>/info` writable, allowing changes to host `info/exclude`.

**Fix.** For linked and opted-in plain-checkout ephemeral lanes, Run-Gate overlays the common `hooks/` directory with a private empty read-only directory and mounts the real common `info/` directory read-only at both physical and namespace paths. Missing, symlinked, or non-directory paths fail before launch. The common Git directory remains read-write for in-lane Git behavior. CMRU also disables local hooks around its host-side mutation-baseline Git calls.

**Oracles.** Mount tests require both dual-path overlays and read-only flags. The registered real-container test plants a host `post-commit` hook, proves the in-container commit cannot run or replace it or edit `info/exclude`, then checks that a subsequent host commit still runs the original hook unchanged. The exact-tree Run-Gate gate and independent review remain release requirements.

## RG-94 — public compatibility identity is an internal revision number

**Status:** FIXED in run-gate-v24.0.0 (wheel-only distribution; RG-119 item 1
reconciled this stale "candidate" status against CHANGES.md).

**Observed.** Run-Gate's supported distribution is a wheel with a console
entrypoint, but the public `--version` output, help banner, lane banners,
consumer docs, and CMRU judge floor still use or describe `rev N`. The
revision number originated as a drift marker for copied `run-gate.py` files.
That copied-script contract is no longer supported, so it has no consumer
compatibility value and cannot be compared consistently with SemVer-based
tool releases.

**Decision.** Public consumers use the installed Run-Gate wheel and its
SemVer distribution version. The release that removes the source-script
consumer contract is a major release. Internal revision fields may remain in
historical records where they describe the record writer or stored schema;
they must not be presented or checked as the installed-tool version or a
consumer upgrade floor.

**Fix.** Make the installed console CLI the supported entrypoint, read its
version from installed distribution metadata, and fail clearly when the
wheel metadata is absent or invalid. Migrate active consumer lane/release
commands and docs from `./run-gate.py` to `run-gate`, remove estate consumer
symlinks, install and assert the released wheel in tester-unified, and change
consumer floors to SemVer. Keep schema/provenance revision fields only where
their existing record compatibility contract needs them. Update the root
agent instructions, Buildkite generator, pointer validation, and all three
user docs (README, DESIGN-GUIDE, CONSUMERS) in the same change.

**Oracles.** A fresh project with only `run-gate.toml` can invoke the
installed CLI from its project directory; `run-gate --version`, help,
argument errors, and lane banners identify the same installed SemVer. Missing
or malformed distribution metadata fails closed. Active estate configs and
release steps contain no script pointer; `validate-pointers` reports legacy
script references. The tester image proves its installed Run-Gate artifact
and version. Config examples parse, public CLI examples use the wheel, and
docs cross-links resolve. The exact registered selftest, full gate, canary,
and release workflow pass at the reviewed candidate commit.

## RG-95 — Run-Gate can accept Assay PASS without checking the verdict exit code against the runner

**Status:** FIXED in run-gate-v24.0.0 (CHANGES 24.0.0: the Assay verdict's
`exit_code` must be a non-boolean integer equal to both the runner status and
the closed outcome table's code; RG-119 item 1 reconciled this status).

Severity: Major (a false PASS can certify a lane whose process failed). Type: bugfix. Filed 2026-10-13 from the B108 xhigh design review.

**Observed.** `assay_lane_result()` mapped the Assay `outcome` to the gate verdict and retained the raw runner status, but ignored the verdict artifact's top-level `exit_code`. The regression test `test_assay_outcomes_follow_the_closed_table_and_retain_raw_outcome` passed raw status `1` together with outcome `PASS` and expected gate PASS. The artifact and process therefore could disagree while run-gate certified success.

**Required contract.** Require a non-boolean integer Assay verdict `exit_code`; compare it with the raw status returned by the lane process; and require the code to match Assay's closed outcome table (PASS 0, FAIL 1, ERROR 2, NO_MEASUREMENT 3, BUDGET_EXCEEDED 4, INCONCLUSIVE 5). Missing or malformed runner/artifact status, raw/artifact mismatch, or outcome/code mismatch returns infrastructure ERROR. Preserve the raw runner code, Assay outcome and reason in the result. Keep the existing NO_MEASUREMENT observer-refusal rollup only after these integrity checks pass. Apply the rule to source-backed and artifact-backed Assay identity modes.

**Oracles.** (1) Each closed outcome with its matching raw and artifact code preserves the current gate mapping. (2) PASS with runner code 1 and artifact code 0 returns ERROR and retains raw 1. (3) A raw/artifact match of 1 with outcome PASS returns ERROR because the outcome/code pair is invalid. (4) FAIL with runner code 0 and artifact code 1 returns ERROR. (5) Missing, boolean, or malformed artifact codes return ERROR. (6) Source and artifact identity checks and the observer-refusal rollup remain intact after valid exit agreement. A controlled regression that ignores the raw/artifact comparison must fail the existing false-PASS oracle.

**Release evidence.** README, DESIGN-GUIDE, CONSUMERS and SPEC document the comparison. The registered Run-Gate selftest and a live Assay-lane acceptance on the exact release commit are required before marking fixed.

## RG-96 — selftest diff coverage treats a symlink-to-module migration as a full-file addition

**Status:** FIXED in run-gate-v24.0.0 (rename detection runs before the
diff-coverage scope filter; CHANGES 24.0.0; RG-119 item 1 reconciled this
status).

**Observed.** The selftest diff-coverage helper passed `--source run_gate.py`
as a Git pathspec before Git performed rename detection. During the wheel-only
migration, `run_gate.py` changed from a symlink to the old `run-gate.py` script
into the full module, while the old script was retired. Git therefore could
not match the deleted source to its replacement and counted the entire module
as newly added. That made the 100% changed-line gate refuse the candidate even
though the actual source delta was much smaller.

**Fix.** Compare the project-relative working-tree diff with rewrite and
rename detection enabled, then apply the existing source-prefix filter to the
parsed file paths. Keep the dirty-tree line-number behavior: the diff must
still describe the exact bytes measured by the same run's coverage report.

**Oracles.** A temporary Git repository starts with a regular `run-gate.py`
and a `run_gate.py` symlink, then replaces them with a mostly unchanged
`run_gate.py` module plus an unrelated source edit. The helper reports only
the new module lines and the unrelated file separately; `evaluate()` counts
only the selected module. Existing dirty-tree line-number coverage remains.
The registered selftest must show 100% coverage of changed executable lines
and branches on the exact candidate tree.

## RG-97 — `--check-env` silently treats unreadable Python sources as a complete scan

**Status:** FIXED in run-gate-v24.0.0 (an unreadable or undecodable source is
named and the scan is reported `INCOMPLETE`; CHANGES 24.0.0; RG-119 item 1
reconciled this status).

Severity: Minor. Type: bugfix. Found while closing Run-Gate R1 changed-line
coverage on 2026-10-14.

**Observed.** `cmd_check_env()` skipped a Python source when `Path.read_text()`
raised `OSError`, then could print `0 uncovered reference(s)`. A source file
that could not be read or decoded was therefore indistinguishable from a file
with no environment reads. That output claimed a complete scan while omitting
part of its input.

**Required contract.** Name each unreadable or undecodable Python file and
report the overall scan as `INCOMPLETE`, including the number of skipped
files. Preserve the existing advisory behavior and exit status; this heuristic
does not become a lane refusal. Parsing errors retain their existing named
line-regex fallback.

**Oracles.** A direct `cmd_check_env()` case with a read failure names the
relative file, marks the summary incomplete, reports any readable uncovered
reference once, and remains exit 0. A clean direct scan reports zero without
`ADVISORY ONLY` or `INCOMPLETE`. A decoding failure follows the same incomplete
path. Existing toolchain failures still determine the command's exit status.

**Documentation.** Keep README, DESIGN-GUIDE, CONSUMERS, SPEC, and CHANGES
aligned on the incomplete-scan status and its advisory exit behavior.

## RG-98 — RG-85 regression: the Assay judge inherits `TMPDIR=<state_root>`, so an in-repo state root puts Assay's isolation scratch inside `repo_top`

**Status:** FIXED in run-gate-v24.0.1 with contract (a) (RG-119 item 1 reconciled this stale status), superseding the interim preflight refusal (contract (b)), which two independent reviews held against the release: it made the default configuration a refusal, probed the judge on every run, and printed a remedy (`state_root`) that the loader rejects for `mode = "host"`. In-worktree state roots are now exported to the judge only as `RUN_GATE_TMPDIR`; `TMPDIR` is exported only for an out-of-worktree root. Consumer-style fixture (default root + snapshot-isolating judge reaches R0, with a control that errors under the old shape) added; the registered gate remains. Filed 2026-10-15 from the dstdns deep review (`dstdns@305d8519`, from-scratch measurement campaign). Observed with run-gate 24.0.0, the unreleased candidate wheel built from `.worktrees/tool-release-wave-fixes-20261014`. Severity Major: every snapshot-isolated Assay lane of a consumer that keeps the default in-repo `.run-gate` root ERRORs before R0.

**Observed.** dstdns lane `assay-dlq` (and 35 other R0/R1 lanes) ERROR in about 3 s. The inner argv run-gate builds ends with:

```
TMPDIR=<checkout>/.run-gate GIT_CEILING_DIRECTORIES=<checkout>/.run-gate \
  python3 tools/assay/assay-7.2.0.pyz run durable_dlq --file assay.toml ... --state-dir <checkout>/.run-gate/assay-state
```

Assay's `default_scratch_root()` (`assay/src/assay/runner.py:376`) is `tempfile.TemporaryDirectory(prefix="assay-p23-")`, so it follows `TMPDIR` into `<checkout>/.run-gate/`. `IsolationSpec.__post_init__` (`assay/src/assay/isolation.py:209-210`, same check in 7.2.0 and on assay main) then raises `ValueError: scratch_root must be outside repo_top`. The verdict file is never written and run-gate reports `verdict ERROR ... assay verdict unavailable`. The same lanes passed in dstdns's last green composite (D-671, run-gate 23.x, before RG-85).

**Why run-gate owns it.** RG-85's fix was meant to direct pytest's temporary files and the Git ceiling at the verified state mount. It exports both onto the judge's own process, which also governs Assay's own scratch allocation. Assay's rule that scratch must be outside the repository is a deliberate isolation invariant (a snapshot must not see its own scratch), not a defect.

**Proposed contract.** Either (a) the state-root-derived `TMPDIR`/`GIT_CEILING_DIRECTORIES` reach only the lane's pytest child (via the Assay lane env / passthrough RG-85 already requires), never the judge process; or (b) preflight refuses, before any `docker exec`, when the resolved state root is inside the judged repository for a lane whose judge isolates, with a remedy naming a durable mount outside the worktree. A silent ERROR from inside Assay is never the outcome.

**Oracles.** With the selected contract (b), an isolating lane plus the default in-repo root returns NOT_RUN/`state-mount` with the external-mount remedy before the lane command; an R0-only lane with the same root remains allowed, and an isolating lane with an external root reaches its normal R0 path. RG-85's pytest-temp and Git-ceiling checks remain covered. A fixture configured with an external root reaches R0 without the observed scratch-root ERROR.

**SPEC owner.** R-19a / the Assay inner-argv construction (`build_assay_inner`), R-49 (state mount). Related: RG-85 (this regresses its fix), RG-49.

## RG-99 — concurrent lanes in one exec container race on the fixed `<run-gate-state>-gitconfig`

**Status:** Code FIXED in run-gate-v24.0.1 (reconciled 2026-10-21; CHANGES.md 24.0.1 lists it). OPEN for live exec-mode acceptance only. Lock-free `GIT_CONFIG_COUNT` injection now appends at the existing count (no overwrite of index 0), enforces and documents a Git 2.38 floor (refusing older Git by name), and is verified against Git's real ownership check (`GIT_TEST_ASSUME_DIFFERENT_OWNER=1`), not a string match. Two concurrent `docker exec` lanes in one live runner and the registered gate remain. Filed 2026-10-15 from the dstdns deep review (run-gate 24.0.0 candidate), amended on vbpub main at `974dc9ac4` to enforce one user per test container and prohibit config files, lock files, and mutual-exclusion mechanisms. Severity Major: a setup collision becomes a false product FAIL.

**Observed.** dstdns launched `test-runner` and `schema` at the same second into the same persistent exec runner (`dstdns-<id>-test-runner`). Both inner argvs run `export GIT_CONFIG_GLOBAL=<run-gate-state>-gitconfig && git config --global --replace-all safe.directory '*'`. Git takes `<run-gate-state>-gitconfig.lock` exclusively; the loser prints `error: could not lock config file <run-gate-state>-gitconfig: File exists`, `set -e` stops the lane, and run-gate reports `verdict FAIL; exit_code 255` after 2 s. RG-80 admission explicitly permits more than one gate per daemon, and consumers with one exec runner per worktree run several lanes in it.

**Why run-gate owns it.** The inner argv and this side-channel file are run-gate's (introduced by RG-22's `--replace-all` fix). RG-22 itself recorded the lock-free alternative.

**Contract.** Inject `safe.directory` through `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=safe.directory`, `GIT_CONFIG_VALUE_0=*`. Use no config file, no lock file, and no mutual exclusion. A test container has one user. Run-Gate does not isolate arbitrary global Git writes performed by lane bodies.

**Oracles.** Run two actual `docker exec` lane commands concurrently in the same single-user runner container. Both must observe `safe.directory=*` and reach their bodies, with no `<run-gate-state>-gitconfig*` file or lock. Include command and Assay inner builders. The focused regression and registered Run-Gate gate must pass before closing this entry.

**SPEC owner.** R-19a (Git isolation), R-78 closed result table. Related: RG-22.

**Amendment (2026-10-15, dstdns operator direction).** The consumer-side remedy is **one user per test container**, with one lane invocation per container. The preferred v7 path is `ciu run <stack>[:<service>] -- ARGV`: CIU starts a fresh `docker compose run --rm` container from the existing rendered test-runner service. The service already declares its user, network, CIU-rendered secrets, mounts and cgroup placement; no duplicate container description or v8 instance binding is required. This removes the shared-`/tmp` collision, PID-1 zombie accumulation (RG-84 class), and cross-lane leftovers by construction. CIU-141 tracks the lifecycle verb; RG-102 tracks Run-Gate's adapter.

This entry stays OPEN because exec mode remains supported and any concurrent exec consumer still hits it. The lock-free `GIT_CONFIG_COUNT` injection is still the right exec-mode fix; no lock file, no mutual exclusion.

**Lifecycle and package boundary (2026-10-15 operator direction).** This backports to CIU v7: `ciu run` reuses the exact service definition already used by `ciu up`, so network attachment, secrets, mounts, cgroup parent and user remain in CIU's rendered configuration. It does not require v8's cross-instance bindings, byte-budget admission, LaneResult/evidence model or gate doctor. The v8 gate environment should build on the same v7 lifecycle primitive rather than introduce a second launch path.

Run-Gate continues to own its inner argv, state-root checks, deadlines, verdict mapping and evidence. For RG-89/R2, CIU must return the exact container ID through a structured launch event before the lane command finishes; Run-Gate needs that identity to start and stop cgprofile's observer session. Do not scrape output or rediscover the container by substring. The observer-only socket must be available through the CIU-rendered service or a narrowly typed one-shot attachment, with its read-only mount and observed GID preserved; deciding and testing that seam is part of RG-102/CIU-141.

**Release plan.** Keep CIU-141 and RG-102 out of the current release candidate: they add a cross-tool launch lifecycle and an observer handoff, beyond the current package's lock-free exec fix and RG-98/100/101 fixes. After the current release wave, package CIU-141 as the v7 primitive, then land and release the Run-Gate RG-102 adapter. This still delivers the dstdns one-lane-per-container model before v8 and lets v8 reuse it.

## RG-100 — `[assay.import]` is resolved eagerly, so a stopped runner breaks `--list` and host-only lanes

**Status:** FIXED in run-gate-v24.0.1 (RG-119 item 1 reconciled this status). Filed 2026-10-15 (dstdns deep review, auditor C04 F12). Severity Minor. The first fix left `doctor`, `history` and `footprint` unresolved (a false clean `doctor`, a `footprint --write` that dropped imported lanes) and let `--list` still probe; the final contract is in SPEC R-49.

**Observed.** With the dstdns cutover branch's config (which declares `[assay.import] environment = "test-runner"`) and the runner container absent, `run-gate run-gate-docs --dry-run` (a host-only lane) returned ERROR: `[assay] import could not read the judge inventory`. `run-gate --list` fails the same way.

**Proposed contract.** Resolve the import only when an imported lane or a sequence that references one is selected, or when `--check-env` needs the full set. Listing, help, and unrelated local lanes must not depend on the judge; `--list` reports known import names as unresolved on stderr, without changing its three-column stdout. Selecting an imported lane with the runner down refuses with a remedy.

**Oracles.** Runner absent: a host lane's `--dry-run` succeeds; `--list` exits 0 and marks imports unresolved; selecting an imported lane refuses with the remedy. An eager implementation fails the first two.

**SPEC owner.** R-49 (`[assay.import]`, RG-76).

## RG-101 — SPEC still calls `bare-host` built-in; the load refusal does not name the migration

**Status:** FIXED in run-gate-v24.0.1 (RG-119 item 1 reconciled this status). The SPEC terms contradiction is resolved, the refusal covers legacy `host` as well as `bare-host`, and its remedy is round-trip tested against the shipped loader (central config targeted for inherited lanes; `[assay]`/`[assay.import]` references materialized). Filed 2026-10-15 (dstdns deep review). Severity Minor.

**Observed.** `SPEC.md:126-127` says "`host` and `bare-host` are both built-in names (never definable)". `SPEC.md:263` and RG-78 (CHANGES 23.10.0) say `bare-host` is an ordinary name that must be declared `mode = "host"`. dstdns's seven `bare-host` lanes, including its composite `gate`, ERROR at load with `environment 'bare-host' is not defined in .../run-gate.toml (no central run-gate.root.toml exists)`, which does not mention `run-gate migrate-modes`.

**Proposed contract.** Correct SPEC.md:126-127. The undefined-environment refusal for the name `bare-host` names `run-gate migrate-modes PATH` and the one-table fix `[environments.bare-host] mode = "host"`.

**Oracles.** A doc test asserts SPEC.md makes no built-in claim for `bare-host`; an error-text test requires the migration hint for that name.

**SPEC owner.** R-07 / R-78.

## RG-102 — Run-Gate should delegate CIU-backed ephemeral lanes to `ciu run`

**Status:** OPEN (2026-10-27: blocked, CIU-141 `ciu run` is not on main) — coordinated follow-up package after the current release wave. Severity: Medium. Type: feature. SPEC owners: Run-Gate R-07/R-19a/RG-89 environment-launch contract; CIU S10.8/S8 owns one-shot Compose lifecycle. Depends on CIU-141. Related: RG-89, RG-99, CIU-113/118/141.

**Observed.** Run-Gate's current `mode = "ephemeral"` starts a raw Docker container from an image. That is appropriate for independent environments, but a CIU-managed test-runner already has the complete service declaration: instance network, CIU-rendered secrets, mounts, cgroup parent and user. Starting it outside CIU either duplicates those settings in Run-Gate configuration or bypasses CIU's authority. Keeping the service persistently `up` solely for `docker exec` recreates the shared `/tmp`, process-reaping and cross-lane-leftover risks of RG-99.

**Required contract.** Add an explicit CIU-backed ephemeral launch selection that names the exact CIU root/stack/service and invokes `ciu run` once per lane. Do not copy the service's Compose definition into Run-Gate, run raw Docker for that selected environment, or fall back to a persistent `exec` container. CIU owns service resolution, networks, secrets, mounts, cgroup placement, user and one-shot lifecycle. Run-Gate owns the lane argv, admission/deadline, Assay state-root preflight, raw verdict handling, evidence and cgprofile observer session. The adapter must receive structured lifecycle records on a dedicated machine-readable channel, never lane stdout/stderr: first the exact container ID when known, then the raw command status and cleanup result. CIU must retain enough lifecycle state for terminal status collection and observer shutdown; automatic removal must not race away the result. A detached launch alone does not guarantee the observer starts before a fast lane exits, so specify and test that ordering with an immediate-exit command. If R2 requires measurement from the lane's first instruction, the protocol must include and verify a readiness barrier before releasing lane argv. The `resource_observer = "cgprofile"` path must preserve its read-only socket, observed GID, private cgroup namespace and observer session lifecycle without parsing command output; determine whether the observer socket is part of the rendered service or a narrowly typed transient attachment and test that contract with CIU.

**Oracles.** (1) A Run-Gate lane starts when its declared CIU service is not already running and uses the exact selected instance's service definition. (2) Two concurrent lanes receive distinct container IDs, each use one container/user, and both see the declared network, secrets, mounts and cgroup placement. (3) A missing or ambiguous CIU service and an unready CIU instance refuse before the lane body with an actionable CIU remedy; there is no raw-Docker or persistent-exec fallback. (4) Command and Assay lanes preserve argv, TTY, exit status, budget, timeout cleanup and state-root behavior. (5) R2 receives the exact container ID over the lifecycle channel, starts/stops cgprofile against that ID, and preserves its observer-only access controls. (6) A very short lane proves observer startup ordering and terminal-status collection cannot race with lane exit or container cleanup; test a readiness barrier if first-instruction sampling is required. (7) Success, failure, timeout and interruption leave no one-shot container behind. The registered Run-Gate gate and one live CIU+Run-Gate+cgprofile acceptance must pass.

**File list.** `run_gate.py`, lane schema/loader and launch adapter; Run-Gate README, DESIGN-GUIDE, CONSUMERS, SPEC, CHANGES and this backlog; CIU launch-event contract and focused integration tests; `scripts/cgroup-profiler/docs/RG55-INTERFACE-CONTRACT.md` only if its target identity contract must change. Keep CIU-141 as the v7 primitive and make the Run-Gate adapter a later package; do not combine either with the current release candidate.

## RG-103 — `run-gate doctor` crashes on any config that declares a `kind = "sequence"` lane

**Status:** FIXED in run-gate-v24.0.1 (reconciled 2026-10-21; CHANGES.md 24.0.1 lists it). `doctor` walks sequence members (transitively) and reports each with its environment facts; malformed members (missing, environment-less, cyclic, empty, unresolvable environment) are named `[FAIL]`s; `--check-env` skips the sequence. Filed 2026-10-15 from dstdns package P242 (consumer cutover to native sequences), with the run-gate 24.0.0 candidate wheel. Severity Major: every consumer that adopts RG-74 native sequences loses `doctor`, the documented pre-flight before debugging a gate.

**Observed.** In the dstdns cutover worktree, whose `[lanes.gate]` is `kind = "sequence"` with no `environment` (R-07/RG-74 forbid one on a sequence), `run-gate doctor --worktree "$PWD"` passed its first four checks (docker, ticket image, published admission count, slice) and then died: `KeyError: 'environment'` in `resolve_environment` (`run_gate.py`: `name = lane["environment"]`), called from `cmd_doctor`'s per-lane environment pass (`resolve_environment(lanes[name], ...)` at about line 8746 of the installed 24.0.0 module). `sequence_environments()` already handles sequences correctly by visiting members; the doctor pass does not use it.

**Why run-gate owns it.** The configuration is valid by run-gate's own validator; a traceback for a legal declaration is the RG-28 class.

**Proposed contract.** The doctor's per-lane environment pass skips sequence lanes (or resolves them through `sequence_environments()`), and reports per member. No traceback for any config that `--list` accepts.

**Oracles.** A fixture config with a sequence lane whose members use two environments: `doctor` exits with its normal summary and checks both member environments once; the current implementation raises `KeyError` (controlled wrong implementation). A property test: every config accepted by the loader runs `doctor` without an uncaught exception.

**SPEC owner.** R-07, RG-74 (sequences), the doctor contract (RG-64). Related: RG-28.

## RG-105 — `DEFAULT_HOST_IMAGE` still names the 8 GB MDT cockpit image; move it onto `tester-base`

**Status:** OPEN (2026-10-27: blocked on the first tester-base release digest; not started) (filed by mdt-cockpit MDTC-02 / tester-base, 2026-10-18; CHANGES.md checked: no
earlier entry, SPEC.md:130 documents the current default).

**Observed.** `run-gate-project/run_gate.py` (`DEFAULT_HOST_IMAGE`, run-gate 24.0.1 line 521; filed against the pre-24 `run-gate.py:384`) is the floating
`modern-debian-tools-python-debug-vsc-devcontainer:...-latest` tag, used by the `host` environment
whenever neither a declared `[environments.host].image` nor `$RUN_GATE_HOST_IMAGE` applies. That
image is the developer cockpit: 8 GB, floating, with baked release CLIs on PATH. MDTC-02 introduced
`tester-base/` (python:3.14-trixie digest-pinned + docker client + minisign + shellcheck) and moved
the estate's declared `[environments.host].image` in `run-gate.root.toml` onto `tester-base:local`,
but the code default is a separate fact that package was forbidden to touch
(then `run-gate-project/run-gate.py`, now the `run_gate.py` module).

**Fix direction.** Change `DEFAULT_HOST_IMAGE` (and SPEC.md:130, README/CONSUMERS mentions) to the
published `ghcr.io/volkb79-2/tester-base@sha256:<digest>` once tester-base has its first CMRU release.
Derive the value from one place (the declared environment) rather than a second literal; if no
declared host image exists, refuse instead of falling back (estate "defaults are hazards" rule).
Bump `__revision__`, update the consumer transcript.

**Oracles.** A project with no `[environments.host].image` and no `$RUN_GATE_HOST_IMAGE` either
refuses with a message naming both knobs, or resolves to the single declared tester-base digest; a
grep over the tree finds no remaining MDT-cockpit image reference in run-gate code or SPEC.

**Numbering note (INT-01, 2026-10-19):** the parked `pending stop drops CGProfile session and kill evidence` item (park/stash@2) also used `RG-105`; this entry keeps `RG-105`/`RG-106` because it is the one merged. The parked item is now filed as **RG-108** (below); `RG-107` is the assay-snapshot tag item.

## RG-106 — environments have no `user` key; a root-run `host` environment (tester-base) can leave root-owned files in the bind-mounted worktree

**Status:** PARTIALLY FIXED 2026-10-27 (wave-run-gate-20261027): `user = "invoker"` / numeric `uid[:gid]` implemented with oracles 1-4 (validator, resolution, existing `--user` argv at both launch sites); oracle 5 (refuse an image without a passwd entry for the resolved uid) remains OPEN. Original filing: (filed by mdt-cockpit MDTC-02 fix round 2, 2026-10-19, operator decision D-007; to be implemented
in the release program's Run-Gate wave). CHANGES.md checked: no entry mentions an environment `user`. Sits next to
RG-105 (the `DEFAULT_HOST_IMAGE` literal), which it completes.

**Observed.** `tester-base` (the new minimal gate base) creates no user and so runs as root; `run-gate.root.toml`
declares `[environments.host]` on it. The first full skip-diff run on that image failed lane after lane with
`PermissionError: .../__pycache__/...pyc` — a `host` lane (`topos py-compile`, which runs `py_compile` over the
changed files) had left root-owned `__pycache__` directories in the bind-mounted worktree that the uid-1003
gate lanes could not then write (29 + 26 + 9 + 8 ... root-owned pycache dirs across `mdt-cockpit`, `pwmcp`,
`scripts/debian-install-v2`, found with `find -user root`).

**Measured in run-gate.py (rev 64, identical on main and in the rg55-p5 rev-64 worktrees; no other worktree
touches it).**
- `_validate_environment` accepts only `image, cgroup_slice, cgroup_slice_env, mode, container_name,
  forward_env, resources, state_root` (run-gate.py:784). There is no `user` key a config can set.
- A `user` is added in exactly one place: when `$RUN_GATE_HOST_IMAGE` is set, `resolve_environment` sets
  `resolved["user"] = f"{os.getuid()}:{os.getgid()}"` (line 1822), and `docker run` then gets `--user` (lines
  7034-7037, 11734-11744). So the DERIVATION exists (the invoker's uid:gid) — but only behind an environment
  variable, not in config.
- The old MDT-based `host` image ran as its own `vscode` (uid 1000, with passwd, group and HOME `<home>`);
  the worktree is owned by the invoker (uid 1003 here), so even that never matched the owner.
- Lanes that use `host` today: `topos py-compile` and `plesk-mailbox-create smoke` (both only `py_compile`). MDTC-02
  moved both onto `tester-unified` (which has the uid-1003 identity) and added a test (cmru
  `test_tester_unified_image.py`) that no lane, `[assay]` default or central lane uses `host`.

**Fix direction.** Add an environment key `user` whose value is either a literal `uid[:gid]` or the derived form
`"invoker"` meaning `os.getuid():os.getgid()` (never a hard-coded uid with a source), pass `--user` for it on every
container the environment starts (lane, probe, doctor), and refuse an environment whose image has no passwd entry for
the resolved uid unless it declares what to do (the estate rule: the run-uid needs passwd, group, HOME and XDG —
`tester-base` gives none). Then `[environments.host]` can say `user = "invoker"` together with an image that provides
the identity, and RG-105 can move `DEFAULT_HOST_IMAGE` onto it. Bump `__revision__`, SPEC.md environment section,
CONSUMERS.md.

**Oracles.** (1) a config with `user = "invoker"` starts the container with `--user <getuid>:<getgid>`; (2) the same
config without the key does not; (3) an unknown `user` value or a literal that is not `uid[:gid]` is rejected at
load; (4) a lane that writes into the worktree through such an environment leaves files owned by the invoker;
(5) an environment on an image with no passwd entry for the resolved uid is refused with the estate-rule message.

## RG-107 — `TestPointerLinkageEstate::test_cmru_release_body_uses_the_versioned_changelog` needs a local `run-gate-v*` tag, so the `assay-r1` lane fails in R0

**Status:** FIXED 2026-10-21 (commit `test(run-gate): RG-107 ...` on `rg55-fin-20261021`: the test no longer reads ambient tags; the newer-than-latest-tag half now runs on a throwaway repository with its own `run-gate-v23.9.9` tag, and a mutated fixture changelog turns it red). Originally found by the INT-01 `assay-r1` run, 2026-10-19; severity: minor, lane-only. Pre-existing: the test,
`tools/release_candidate.py` and `assay.toml` are byte-identical to `run-gate-v24.0.1` (`git diff run-gate-v24.0.1 HEAD`
over them is empty).

**Observed.** `assay-r1` runs `pytest tests` on assay's isolated snapshot of the resolved commit, which by design carries no
refs or tags (assay DESIGN-GUIDE, "Snapshot refs and tags are intentionally not ..."). Once `CHANGES.md` has a dated
`[24.0.0]` section the test calls `candidate._latest_release_tag()`, which lists local `run-gate-v*` tags and raises
`NoStableReleaseTag`; it is the only failure of 2184 (`1 failed, 2183 passed, 2 skipped`). `selftest` passes the same test
because it runs in the worktree where the tags exist. The INT-01 conflict-marker guard passed in the same run (it is not
the cause).

**Fix direction.** Make the test independent of ambient tags: build its own throwaway repository with a `run-gate-v24.0.0`
tag (the pattern of the neighbouring `test_first_release_*` tests) instead of reading the checkout's, or skip with a stated
reason when the checkout has no tags. A checked-in lane that is red for an environment reason hides real R0 failures.

## RG-108 — `stop-pending` / `finalization-failed` sessions are treated as unavailable, dropping the CGProfile session id and kill evidence

**Status:** OPEN, PARKED 2026-10-27 (cgprofile 1.1.0 ships CP-24 only as a backlog entry, no `stop-pending` daemon behaviour, so nothing in this wave needs it; it must land before the CP-24 daemon is installed). Filed (renumbered 2026-10-21 from the duplicate `RG-105` of park/stash@2; `RG-105` stays the merged
`DEFAULT_HOST_IMAGE` item). Severity Medium. Tracked in the RG-55 finish plan as W9 / "RG-105(a)". Design only, in the
parked CP-24 packet (`park/stash-2026-10-17-park-cp-24-25-26-work-from-cgprofile-rel`); no code on main.

**Observed (parked analysis).** Once the cgprofile daemon gains the CP-24 stop protocol, a session in `stop-pending` or
`finalization-failed` carries a session id and kill evidence. Run-gate would map any non-`active` state to "profiler
unavailable", discarding both.

**Ordering constraint.** Must release before the CP-24 daemon is installed. Not needed for cgprofile 1.0.x/1.1.0 daemons.

## RG-109 — a SIGTERM to `run-gate` leaves the detached lane container running

**Status:** FIXED 2026-10-27, released in run-gate-v24.1.0 (fable-run-gate-20261027; decision taken by reading the code, no contradiction with adoption). The code ALREADY did (a) for the common case: `main()` turns SIGTERM into `SystemExit`, and `await_container`'s `finally` removes the container and clears the record on that exit too — adoption (RW-14 follow / R-39 collect) is for a client that DIED, not one asked to stop. Two real holes explain the observed orphan and are closed: (1) a SECOND SIGTERM arriving while that `finally` runs (daemon `stop`, up to 30 s) raised a new `SystemExit` mid-cleanup and skipped `docker rm -f` — now `deferred_sigterm()` records the signal during the cleanup and re-raises it after; (2) an interruption between a successful `docker run -d` and the wait (the profiling `ctl start`) kept the container and record silently — now disclosed with the exact `docker rm -f <name>`, the re-run-to-adopt remedy and the note that no budget is enforced unattended. Also: an interrupted run printed NOTHING (`finish` has no lane name for it) and exited 2 — now one `interrupted before a closed result` line. Oracles: `TestRg109InterruptedClient` (real SIGTERM to a client subprocess: container gone, record gone, exit 2; deferral unit tests; the window disclosure via `main()`). README "Interrupting a run". Open remainder: RG-114 (no history entry for an interrupted run; exec-lane `finally` has no deferral). Earlier text: (2026-10-27 triage: the in-flight record + `docker logs -f` follow design (SPEC R-15/R-17, RW-14: a second invocation FOLLOWS a live run) deliberately lets a detached lane outlive its client, so `stop and remove on SIGTERM` contradicts the adoption contract; choose between (a) stop+remove on SIGTERM/SIGINT, (b) keep adoption and print the exact `docker rm -f <name>` line on interruption. Not implemented in 24.0.2). Filed (found 2026-10-21 ~03:50 UTC, filed by BL-01; severity: medium). No existing entry covers it (checked this
file and `CHANGES.md` for SIGTERM, signal, orphan and stale-container wording: the nearest are RG-44 `GONE_SIGNALS`, an unrelated
docker-stderr match, and the ticket release on SIGTERM at the transient-ticket section, which is about the runner lock, not
the container).

**Observed (controller-reported; source: controller report 2026-10-21, not in repo, no file in the repo records it).**
`run-gate gate-provisional` (24.0.1) was sent SIGTERM during its `assay` lane. The wrapper ended with `GP_EXIT=2` and left the
detached lane container `run-gate-vbpub-assay-3611285-1792554054` running. The controller removed it by its exact name.

**What the code does today (read in `run_gate.py` `main()` and the container lane path).** `main()` installs
`_sigterm_as_exit`, which raises `SystemExit(128 + signum)` so lane cleanup (including the Docker ticket `finally`) can run, and
wraps `_dispatch` in an `except (SystemExit, KeyboardInterrupt)` that turns the interruption into
`LaneResult("ERROR", reason="interrupted-before-a-closed-result")`. So a SIGTERM is already converted to an exit and the wrapper
does end. The detached lane is started with `docker run -d --name run-gate-<repo>-<lane>-<pid>-<epoch>`, and an in-flight record
(owner pid, start ticks, container name) is written so that a later invocation can follow or adopt the run. The
`docker rm -f <name>` calls seen on this path are in the failed-`docker run` branch, the `--fresh` branch and the post-completion
path; none was found in a handler for the SIGTERM exit. **Why the container survived is not determined:** whether the
interrupted wait reaches any cleanup was not traced to the end, and the survival may be intended adoption behaviour (hypothesis,
unverified) rather than an oversight.

**Expected.** A signal to run-gate stops and removes the lane container it started (the detached form, `nyxloom/reference/
LESSONS.md` L18), or at least prints the container name to remove, so an interrupted run cannot silently keep running.

**Why it matters.** An orphaned gate container keeps CPU, memory and disk load on a host shared with production workloads, and
nothing reports it: the wrapper's exit code looks like an ordinary interruption.

**Fix direction (proposal, depends on the open question above).** `main()` already converts SIGTERM to `SystemExit`; if the
interrupted path indeed runs no teardown of the started lane container, extend that exit path (a try/finally or handler around
the detached-lane wait) to run `docker stop`/`docker rm` on exactly the container name it started (never a filter such as `ancestor=`: see the 2026-09-12 incident where an `ancestor=` filter
destroyed a live mutation-lane container), and on a failure to do so print `docker rm -f <exact name>`. Oracle: start a lane
with a long-running fake command, send SIGTERM to run-gate, and assert the named container is gone (or the printed removal
command names it).

**Observation only (not a defect filed here; controller-reported).** The same run printed `cgprofile ctl version could not reach the daemon at
/run/cgprofile/ctl.sock` (exit 3) as a profiling WARNING. It degrades profiling, not the verdict.

## RG-110 — a tester-unified image built from the source tree carries a development Run-Gate wheel, which CMRU's release gate refuses

**Status:** FIXED 2026-10-27 by the tester-image stream (on main): `tester-unified/build-image.sh --run-gate-published latest|X.Y.Z` builds from the published wheel, staged and digest-verified by `tester-unified/fetch-run-gate-wheel.py` (pointer + sidecar + downloaded bytes must agree; atomic exclusive staging); runbook `tester-unified/docs/CONSUMERS.md`. This wave's duplicate of the same idea (`--run-gate-release`, `fetch-run-gate-release.py`, `tests/test_tester_unified_run_gate_release.py`) was dropped when the wave merged main (reconciled to ONE mechanism). The default stays the source wheel for Run-Gate's own candidate gate. Severity Medium (blocks every other tool's gated release until the image is hand-restored). Fetcher hardening follow-ups (size cap, retry) are tester-base TB-12.

**Observed.** `tester-unified:local` rebuilt on 2026-10-27 (`build-image.sh --wheel-dir run-gate-project/dist`) labelled `org.vbpub.run-gate.version=24.0.2.dev542+g0c152cddf`. `cmru/tools/run_release_gate.py::_check_tester_image_identity` requires the selected image's `org.vbpub.run-gate.version` / `wheel-sha256` labels to equal the PUBLISHED wheel of the installed Run-Gate (24.0.1), so the cmru release gate refused it and needed `RUN_GATE_TESTER_UNIFIED_IMAGE=tester-unified:prev-20261027` (the 24.0.1 image). The code is behaving as designed; the build flow had no way to produce the image the gate wants.

**Oracles.** (`cmru/tests/test_tester_unified_image.py`) The fetcher refuses a digest mismatch, a malformed sidecar, a non-SemVer version, a pointer that disagrees with the sidecar and a non-empty destination; `build-image.sh` rejects `--run-gate-published` with `--wheel-dir`. Open: the image must be rebuilt again after each Run-Gate release so its labels follow the installed judge (release order in `tester-unified/docs/CONSUMERS.md`).

## RG-111 — the 24.1.0 release gate runs with the R2 mutation campaign waived (operator, 2026-10-27; the candidate was first labelled 24.0.2)

**Status:** OPEN (the waiver is the item). The wave policy waives R2 for every release (cmru 7.0.0 style `gate-provisional`, KI-79 window); all other lanes and the regular tests stay mandatory. Closing it means one full R2 campaign over the run-gate sources changed since `run-gate-v24.0.1` (the RG-55 baseline-liveness bound, B108 phase 2 closeout, v6 worktree-record reader, RG-106 `user`), run after the waiver window closes.

## RG-112 — `git gc` inside a narrow lane container fails: reflog expiry locks every sibling worktree's HEAD under the read-only `worktrees/` admin mount

**Status:** BY DESIGN, DOCUMENTED 2026-10-27 (fable-run-gate-20261027). Severity Low. Found while making `TestRgNarrowRealContainer` run end to end for the first time (it had never run: no Docker socket in the selftest lane container, and locally its fixture forked the worktree before the project was committed).

**Observed.** On git >= 2.4x `git gc` runs `reflog expire --all`, which locks `worktrees/<sibling>/HEAD` for every linked worktree; RG-NARROW mounts the siblings' admin dirs read-only, so `gc` fails with `cannot lock ref 'worktrees/<x>/HEAD' ... Read-only file system` / `fatal: failed to run reflog`. `git repack -a -d` and `git prune --expire=now` (same reachability, no locks) work and keep the siblings' objects.

**Decision.** The siblings stay untouchable; a lane that needs object maintenance uses repack/prune. The smoke test does exactly that. No code change; a consumer that runs `git gc` in a lane gets git's own error line.

## RG-113 — the B108 closeout cap was half of the remaining budget PER CALL, and there are two calls

**Status:** FIXED IN CANDIDATE 2026-10-27 (`81a7d3ee5`, review round 3 of 076c381f5). Severity Medium.

**Observed.** `assay_closeout_group` ran `analyze campaign --format json` and `--format text` each under `timeout $((left/2 - 5))`, so the pair could spend `left - 10` s: nearly the whole remainder, contradicting the CHANGES claim and leaving BUDGET_EXCEEDED reachable for a lane that finished in budget. Fix: a quarter per call (pair <= half), skip under 40 s, a json call that times out skips the text call, and the skip or timeout is written to the `.err` file so the host's `unavailable` closeout names the cause (before: "the lane may have been stopped before it ran"). Oracles: the real inner script in bash with a slow fake judge (`test_a_json_call_that_times_out_skips_the_text_call`, `test_the_closeout_is_skipped_when_the_lane_budget_is_nearly_spent`).

## RG-114 — the exec-lane cleanup has no SIGTERM deferral

**Status:** FIXED 2026-11-04 (4568a5340): the exec `finally` in `run_exec_lane` runs under `deferred_sigterm()`; oracle `tests/test_run_gate_rg2.py::TestSecondSigtermDuringExecCleanup` (a SIGTERM raised inside the profiling stop does not skip `clear_inflight_record`; the deferred signal is re-raised afterwards, exit 2). Earlier status: OPEN 2026-10-27 (remainder of RG-109). Severity Low. (First filed as "an interrupted run leaves no history entry" — wrong: `_dispatch`'s own `except BaseException` calls `flush_run_record(record, error=exc)` before re-raising, so an interrupted run IS recorded as `aborted` once its record exists (SPEC R-36e); only `finish` prints nothing for the lane-less result, which RG-109's `interrupted before a closed result` line now covers. Corrected 2026-10-28 after the docs audit.)

**Observed.** `run_exec_lane`'s `finally` (profiling stop, up to 30 s) runs without `deferred_sigterm()`; a second SIGTERM there skips the profiling stop. No container of run-gate's own can be orphaned on that path (the in-container process is bounded by its `timeout` wrapper), so the stakes are lower than the ephemeral path's.

**Fix direction.** Wrap the exec `finally` in `deferred_sigterm()`. Oracle: the `TestRg109InterruptedClient` deferral unit tests applied to an exec-lane run with a `.hang` runner.

## RG-115 — a follower (disowned record) still collects the Assay closeout and can print an "unavailable" WARNING or retain duplicate evidence

**Status:** FIXED 2026-11-04 (1b5ecf768): `finish_assay_closeout` skips a record carrying `_flushed` (prints `assay closeout: the owning client records it`); a `None` record still collects, as before (existing behaviour with history off). Test `test_a_disowned_follower_record_skips_the_closeout`. Severity Low.

**Observed.** `_dispatch` runs `finish_assay_closeout` for every non-dry-run assay lane. A follower's record is disowned (`disown_run_record` sets `_flushed`) and writes no history, yet the closeout reads the OWNER's `.assay/campaign-*` files, retains a second copy under its own random run id and, when the owner has not finished writing them, warns `assay closeout unavailable`.

**Fix direction.** Skip collection when `record is None or record.get("_flushed")`, printing one `closeout: the owning client records it` line instead. Oracle: an assay lane followed by a second client (`TestTwoClientsOneLane` shape) whose follower output carries no closeout WARNING and whose evidence dir has one retained pair.

## RG-116 — diff-coverage gate (`tools/coverage_gate.py`) candidates from the 2026-10-27 read-only audit

**Status:** FIXED 2026-11-04 (3fea77a5b): items 3 (repeatable `--source`, lane judges `run_gate_admission.py`), 4 (hunk-count parsing) and 6 (AST statement heads for continuation lines) landed with tests in `tests/test_coverage_gate.py`; item 2 re-checked against `run-gate.toml` (no `--allow-first-release` in the selftest argv, pinned by `test_testdeps_policy.py`). Earlier status, kept for the record: items 1, 2 and 5 FIXED IN CANDIDATE 2026-10-28 (fable-run-gate-20261027: the `\` marker is skipped, verified by reading the parser; the diff is requested with `-c color.diff=false --no-color --no-ext-diff --no-textconv`; `--allow-first-release` dropped from the selftest lane, pinned by `test_testdeps_policy.py`; tests in `tests/test_coverage_gate.py`). Items 3, 4 and 6 OPEN for 24.1.1, audit findings (Sonnet, read-only; items marked PROBE were reproduced by the auditor with a `python3 -c` probe, not re-verified by the wave). Severity High for the honesty of the selftest gate; none changes a lane verdict.

1. (PROBE) `tools/coverage_gate.py:99-102`: a `\ No newline at end of file` marker line is counted as a context line, mis-numbering the added lines after it (`{11,12}` for true `{10,11}`); a changed last line escapes the denominator. Fix: `elif line.startswith("\\"): continue`, or drive line numbers from the hunk header counts.
2. `run-gate.toml` selftest lane passes `--allow-first-release` permanently; with 19 stable `run-gate-v*` tags that mode is no longer legitimate, and a tagless checkout (`--no-tags` clone) makes the diff check SKIPPED with exit 0. Fix: drop it from the lane; only `release_candidate` passes it after its origin check.
3. (PROBE) `--source run_gate.py` alone: `run_gate_admission.py` (shipped in the wheel) is never diff-judged by selftest (`evaluate(...).skipped` is True for it). Fix: `--source` as `action="append"`, pass both (docs/DESIGN-RG82-RUN-GATE-24.md:364 already specifies it).
4. (PROBE) `:81`: an added content line beginning `++ ` is read as a `+++ ` file header and mis-attributes following lines. Fix: headers only outside a hunk; count from the header.
5. (PROBE) `:416-420`: `git diff` not hardened against `color.diff=always`, `diff.external`, textconv — no hunk matches, SKIPPED, exit 0. Fix: `--no-color --no-ext-diff --no-textconv -c core.quotepath=false -c diff.noprefix=false`.
6. `evaluate`: changed continuation lines of multi-line statements are never judged (coverage.json lists statement first lines only). Fix: map changed lines to statement spans (ast `end_lineno`) and judge the span's first line.

## RG-117 — admission / runtime candidates from the 2026-10-27 read-only audit

**Status:** FIXED 2026-11-04 (4568a5340, bdc80a4d2), every item verified against the code first. (a) secret values off argv: `forward_env` and the profile token are `-e KEY` with the value in the docker client env (`env_flags_by_name`); resource facts stay `-e K=V` (not secrets). (b) `save_container_logs`: `O_NOFOLLOW`, mode 0600 at creation, dir 0700, foreign owner refused. (c) `slice_cgroupfs_dir` cumulative prefixes, test corrected. (d) `main()` catches `Exception` into ERROR exit 2. (e) hypotheses: ticket resume by name CONFIRMED and fixed (owner JSON persisted in the admission result and compared on resume; a record without one re-acquires); malformed EXITED ticket counted live CONFIRMED and fixed (tombstone, as `status_snapshot`); bare "conflict" as name collision CONFIRMED and fixed; bare `int()` on empty `memory.max` CONFIRMED and fixed; `effective_image` before the `RUN_GATE_HOST_IMAGE` override CONFIRMED and fixed; unbounded pressure pause CONFIRMED and fixed (`PRESSURE_PAUSE_MAX_SECONDS` = 1800); `isdecimal()` accepting non-ASCII digits and leading zeros CONFIRMED for `pid_ns`, fixed (deadline stays lenient on leading zeros: the shared grammar says only "decimal integer"); relative `RUN_GATE_EXTRA_MOUNTS` source NOT REPRODUCED: the lane uses `--mount type=bind`, and docker answers `invalid mount path: 'data' mount path must be absolute` (checked with `docker create`). Earlier status: the `_containers` inspect race FIXED IN CANDIDATE 2026-10-28 (`check=False`; survivors kept when stderr says only `No such object`/`No such container`; tests in `tests/test_run_gate_admission.py`). The rest was OPEN for 24.1.1, audit findings (same audit as RG-116; PROBE = auditor-reproduced, not re-verified by the wave).

- (PROBE, Medium, FIXED) `run_gate_admission.py` `_containers`: `docker ps -aq` then `inspect <ids>` with `check=True`; a concurrent gate removing a tombstone in between made `inspect` exit 1 ("No such object") and the healthy lane ended ERROR.
- (Medium) `run_gate.py` `docker run`/`docker exec` argv carry forwarded secret VALUES (`-e KEY=value`), readable in `/proc/<pid>/cmdline` for the life of `docker exec`; only the printed copy is redacted. Fix: `-e KEY` and pass the value through the subprocess `env`.
- (Medium) `save_container_logs`: `write_text` then `chmod 0o600` (world-readable window; follows a pre-planted symlink in predictable `<run-gate-state>/<name>.log`). Fix: `os.open` with `O_CREAT|O_EXCL|O_NOFOLLOW`, 0600, like `allocate_lane_log`; create the dir 0700 and verify owner/mode.
- (PROBE, Medium) `slice_cgroupfs_dir`: wrong nesting for 3+ dash components (`dev-test-gates.slice` → `dev.slice/test.slice/...` instead of `dev.slice/dev-test.slice/...`; `tests/test_run_gate.py` pins the wrong value); `memory.max` then reads absent and admission falls back to admit-with-warning. Fix: the parent of `a-b-c.slice` is `a-b.slice`.
- (Medium) `main()` catches only SystemExit/KeyboardInterrupt; any other uncaught exception exits 1 (= FAIL) with a traceback instead of ERROR 2. Fix: `except Exception` → `finish(LaneResult("ERROR", reason="unexpected-exception: ..."))`.
- (hypothesis, Medium) `DockerAdmission.resume` binds a ticket by name only; after a prune that resets the allocator a stale inflight record could adopt another gate's live ticket and release it. Fix: persist the owner JSON in the admission result and require the label to equal it.
- (Low) a malformed EXITED ticket counts as live forever in `acquire` (`status_snapshot` disagrees); any stderr containing "conflict" is treated as a name collision; bare `int()` on cgroup file contents (`memory.max` empty → ValueError); `image_selection.effective_image` recorded before the `RUN_GATE_HOST_IMAGE` override; the pressure-based stall pause is unbounded (a budgetless lane under sustained pressure never stalls out); `isdecimal()` accepts non-ASCII digits and leading zeros in label grammar.
- Unverified hypothesis: a relative `RUN_GATE_EXTRA_MOUNTS` source (`data=/d`) makes docker create a named volume silently.
- Not substantiated by the audit: tester-image identity (sha256 compared in `_require_same_wheel` and the Dockerfile; installed modules byte-compared); no non-zero lane exit maps to PASS.

## RG-118 — RG-106 oracle 5: refuse an image with no passwd entry for the resolved `user` uid (design)

**Status:** FIXED 2026-11-04 (4568a5340): `passwd_entry_guard()` prefixes the lane's inner script when the environment has a `user`; skipped when the image has no `getent`; oracles `tests/test_run_gate_rg2.py::TestPasswdEntryGuard` (real bash run against a failing/succeeding/absent `getent`). RG-151's overlay (open) supersedes it for `user = "owner"`. Earlier status: OPEN 2026-10-27 (RG-106 remainder). Severity Low.

**Design.** No extra container start: only when `env["user"]` is set, prefix the inner script with `getent passwd "$(id -u)" >/dev/null || { echo "run-gate: uid $(id -u) has no passwd entry in the image; git and pip fail obscurely without one" >&2; exit 2; }`. The lane then fails with a named line instead of `fatal: unable to look up current user in the passwd file`. Oracle: a fake image whose `getent` stub fails for the uid; the lane log carries the line and the verdict is FAIL with exit 2.

## RG-119 — docs-vs-code drift remainder from the 2026-10-28 read-only audit

**Status:** CLOSED 2026-11-16 (pi-rg-wave2). Severity Low; every item is
documentation except item 9, which is one new refusal. Fixed in the same pass
(the earlier 2026-10-28 half): every "exit 3" that the code answers with ERROR 2
(SPEC R-36i/R-40c/R-39 text, CONSUMERS, the `--help` stall line); SPEC's flat
`timeout 900` closeout claim; SPEC R-33 calling the selftest lane `bare-host`;
the `user` key missing from CONSUMERS; the README status header; the backlog
index rows RG-106/RG-109 and the missing RG-110+ rows; RG-114's wrong first
half; the 24.0.2 naming.

Remaining items, each with what was done and the oracle that keeps it done:

1. **Reconciled** index rows RG-95..RG-98, RG-100, RG-101 (and RG-106, RG-109)
   to name the release they shipped in, and their section statuses likewise.
   `TestUserDocumentationOracles::test_a_released_backlog_row_never_still_reads_in_flight`
   derives every id named in a DATED `CHANGES.md` section and fails if its
   index row still says "in the integrated candidate", "pending release",
   "FIXED IN CANDIDATE", "registered gate remains" or "full gate pending".
2. **Reconciled** `LANE-AUTHORING.md` §7: the two swapped ids are corrected
   (the stall item is RG-41, the coverage-offset item RG-40) and RG-35/RG-38/
   RG-40/RG-41/RG-55-P5/B065 now read SHIPPED with their release. Guards:
   `test_lane_authoring_todos_do_not_cite_shipped_items_as_open` reads the
   table's own STATE column and fails when a row still says OPEN while the
   backlog index marks that id FIXED/CLOSED/SHIPPED/MERGED/SUPERSEDED/`BY DESIGN`;
   `test_lane_authoring_release_numbers_name_the_release_that_shipped_it`
   compares each row's cited run-gate version against the dated `CHANGES.md`
   section, which is what caught the fix-round errors below (an HTML-comment
   tombstone in one section is stripped first — it would otherwise count as
   evidence for the wrong version).
   **Fix round 1 corrections:** RG-41's entry said "released in 23.6.2" but its
   code (`8055e4e6`) is in **23.6.1's** own changelog section (23.6.2 carried the
   RG-51/RG-52 detail and only a tombstone comment naming RG-41); RG-38 said
   "run-gate 23.10.0 passes `--state-dir`" but `6075a645` landed in **23.6.0**
   (rev 37), and 23.10.0's section never names RG-38; the RG-55/P5 row cited
   **24.1.0** although the transport/watch/placement/admission seams are in
   **24.0.0** (`4d12c430b`, + `ae0ff0979`); assay B065 shipped in **5.2.0**, not
   5.1.0. Each was re-derived from `CHANGES.md` plus `git tag --contains` on the
   implementing commit; the seven index rows the first pass touched (RG-94/95/
   98/100/101/106/109) were re-checked the same way and hold.
3. **Anchors: decided, no change, and NOT a defect that can be closed by
   guessing.** The three em-dash anchors (`README.md` →
   `CONSUMERS.md#assay-lanes-…`, `docs/DESIGN-GUIDE.md:21-22`) resolve under
   GitHub's *naïve* slugger only if an em dash renders as `--`; that form is
   **UNVERIFIED in this repository** — no Markdown renderer, GitHub API or
   `github-slugger` is reachable from the cockpit, so no offline experiment
   can establish it. What IS established: the anchors agree with the
   repository's own slug oracle, `tests/test_run_gate.py`'s
   `_heading_slugs`/`test_cross_document_markdown_anchors_resolve`, which
   passes. Rewriting three working anchors to satisfy an unverifiable
   renderer is the change that would break them for the readers this estate
   can test. **Open question carried forward:** whether GitHub renders an em
   dash as `-` + `-`; settle it by opening the rendered README on a host with
   network access, not by editing slugs.
4. **Regenerated** CONSUMERS' history `--json` example from a real
   `run-gate history selftest --json` run: history **schema 2**, `revision` 69,
   with `closeout`, `resources`, `profile_ref`, `profile_error`,
   `profile_summary`, `placement` and `watch`, and every checkout-, evidence-,
   image- and run-specific value replaced by a `<placeholder>`. Also refreshed
   the install lines to the released `run-gate-v25.6.0` wheel. The
   `/workspaces/…` paths that remain are the deliberate monorepo examples
   (`--worktree`'s dual-mount namespace, the linked-worktree gitfile refusal):
   they illustrate a path SHAPE the tool derives, not a machine fact, so
   rewriting them would make the examples less true. `LANE-AUTHORING.md`'s
   `/opt/tester-venv/bin/python` is likewise the documented tester-venv
   interpreter, not a host fact.
5. **Documented**: `--lock-wait` (default `10m`, bounds a WAIT for the RG-20/
   R-41 locks), `--version` and `migrate-modes` in the usage text, the
   `RUN_GATE_HOST_IMAGE` override and the removed `RUN_GATE_PROFILE_TRANSPORT`
   (refused by name) in the environment contract, and `exit_map` (CONSUMERS
   lane-schema example) and `--list --json`'s `members` (already in SPEC,
   R-55). Oracle: `TestUsageEnvironmentContract::
   test_help_documents_every_verb_flag_and_env_it_refuses_or_reads` asserts
   each token is in `--help` — measured absent before the fix against the
   installed wheel.
6. **Added** SPEC text: R-36e now states the RG-109 interruption exception
   (`main()` converts a caught interruption into `ERROR` 2 with one
   `interrupted before a closed result` line and records nothing; every other
   abort re-raises unchanged), the R-36 record field list gains `closeout`
   (the closeout has been writing it since 24.1.0 without appearing there),
   and a Rev 24 log line covers this wave. The cgprofile 1.1.0 stop-retry/
   caveat text (`R-43g`) was already present and verified.
7. **Corrected** `DEFAULT_HOST_IMAGE`'s own comment in `run_gate.py`: since
   RG-101 it is a `migrate-modes` migration seed, never a runtime fallback —
   a lane naming `host` without declaring it is REFUSED.
8. **Labelled** `load_config` as a TEST-ONLY compatibility wrapper (51 test
   callers, no production call site), which is the alternative item 8 offered.
9. **Aligned by REFUSING, not by widening the legacy read.** `usable_recorded_base`
   dispatched on `doc.get("schema_version") is not None`, so a record with an
   ABSENT key (legacy, correct) and one with a WRITTEN `null` (a version slot
   the writer left empty) took the same path — the absence-for-emptiness shape
   this estate's rules forbid. A present key is now read by presence, so
   `null` is refused by name ("its 'schema_version' None is not a positive
   integer") with the same explicit-`--base` way out, and this path still
   never raises. Oracle:
   `TestRecordedWorktreeBaseLegacySchemas::
   test_a_written_null_schema_version_is_refused_not_read_as_legacy`, red-first
   proven against the pre-fix dispatch; the existing
   `test_a_record_with_no_schema_version_keeps_its_legacy_reading` still pins
   the genuinely-legacy shape.
10. **Revised** CONSUMERS' two install lines to the released `run-gate-v25.6.0`
    wheel and named the Assay floor for the automatic closeout in the same
    paragraph (`analyze campaign` first shipped in Assay **8.0.0**); `cmru.toml`'s
    header no longer claims the next release is 24.0.0.

**Hand-mutants** (each restores the defect and must fail the owning oracle):
(1) restoring "IMPLEMENTED in the integrated candidate" on RG-95's index row
fails `test_a_released_backlog_row_never_still_reads_in_flight`; (2) restoring
`| run-gate RG-40 | OPEN, E-3 candidate |` for the stall item fails
`test_lane_authoring_todos_do_not_cite_shipped_items_as_open`; (9) restoring
`version = doc.get("schema_version"); if version is not None:` fails
`test_a_written_null_schema_version_is_refused_not_read_as_legacy`. Items 3-8
and 10 are documentation, where the oracle is the assertion itself (item 5's
token check and item 1/2's guards are the two that can go red).

**Gate evidence:** the registered `selftest` lane on the final commit of this
branch.

## RG-120 — ten a245908 crash records still need a qualified rejudge disposition

**Status:** OPEN 2026-10-29. Severity Medium.

**Observed.** The R2 campaign on `a24590839fa6d5e3758bd7f7e9362f56d7ca9fba`
accounted for ten `crashed` candidates but none has a valid test verdict. The
read-only evidence is in
`.worktrees/r2-plan-a245-20261028/run-gate-project/.assay/campaign-r2.json`
and `progress-r2.jsonl` (campaign checkout; do not edit those files). Six
progress records have `leader_status=exited`, `descendants_signalled=1`, and
`outliving_descendants=1`: candidate IDs beginning `682672b18035`,
`7547a1ceebfb`, `803fcbd66db7`, `9a3474bead1f`, `b573c49b8c39`, and
`dfec68964a8c`. Four records have `leader_status=signaled`, peak RSS from
1,815,023,616 to 1,936,281,600 bytes, and a +1 delta in both cgroup-v2
`memory.events.oom` and `oom_kill`: `d66ca73db681`, `42641e6c6553`,
`83f25251146d`, and `26100d0e2d15`. The registered R2 lane has a 2 GiB memory
cap. Assay therefore marks these records `crashed`; they cannot be counted as
mutation kills or survivals.

**Verified cause and branch fix.** The `docker logs -f` processes in
`await_container` were spawned before its cleanup `try/finally`; in
`follow_container`, `docker wait` and `docker logs -f` had no shared cleanup
guard. An exception during watch setup or the second spawn could leave a
helper process behind. The two-client subprocess test also omitted the
`child_process_scope` fixture used to kill and reap adopted children. The
rusage stall fake accumulated every `wait4` poll without a ceiling, so
mutations that skipped termination could grow the list until the gate's 2 GiB
limit killed pytest. The branch moves both log-stream launches under cleanup,
reaps both follower helpers on every exit, scopes the two-client test, and
caps the rusage fake at 16 polls with an assertion on exhaustion. The audit
also found and guarded the same post-spawn exception window in
`spawn_bare_host_placement_barrier`.

**Current-source rejudge pilot (2026-10-29).** The 11 current-source
equivalents for the ten crashed candidates and the one budget-exceeded
candidate completed as 8 KILLED, 2 SURVIVED, and 1 CRASHED. This was a
nonqualifying pilot: R0 passed, R2 ended `ERROR/EXEC_FAILED`, and the run had
no judge provenance because Assay was imported from the source checkout. Nine
of the ten original crash candidates now have candidate-level outcomes; the
remaining crashed equivalent is `2e82d927b973` (`IsNot->Is`,
`run_gate.py:14295`). Its intended test failed, but the runner recorded two
outliving descendants and signalled them during cleanup, so this remains a
crash, not a kill.

The two pilot survivors were `3c1b59b5b700` (empty `base_branch_ref`,
`Or->And`) and `ec9c79b40e7e` (fallback warning flush, `True->False`). Commit
`f84b1a9b4` adds the specific malformed-input diagnostic assertion and stderr
flush assertion for those cases. Those tests were committed after the pilot;
neither survivor has a post-oracle mutation verdict. The crash candidate's
stall test now uses `child_process_scope` and asserts that the process group was
killed. Its teardown reaps adopted helper children before Assay's outer
process-tree audit; the pilot record does not identify the original spawn sites
of the two descendants. The scratch mutant probe and this branch's registered
selftest evidence are recorded in the triage doc.

**Status remains OPEN.** The third registered selftest attempt passed 2,445
tests with one expected skip, but its diff-coverage gate failed at 45/50
changed executable lines (90%; all 20 branches were taken). Targeted coverage
was added after that attempt. The controller then verified the final tree with
the registered `selftest` lane on clean commit
`6650bd3f58f2be4e3ec40ba5315c74fac2e5d805` (2026-10-29; run
`36c16001a136fad42be6e751e0473ba3`, log
the historical Run-Gate log, which is no longer retained): 2,446 passed,
one skipped in 217.95 seconds, diff coverage 48/48 changed executable lines
(100.0%) and 20/20 branches, exit 0. The original campaign's ten crash entries
remain `crashed` in the historical evidence; this pilot does not rewrite them.
The current-source pilot improves the candidate record but does not
qualify as a complete R2 result: one run is still crashed, and the two newly
added survivor oracles have not been mutation-rejudged. Keep this issue open
until those three candidate outcomes are cleanly established. No R2 campaign
was run in this change.

## RG-121 — one a245908 R2 candidate exceeded its configured budget

**Status:** CLOSED 2026-10-29 (candidate `183c6b7fe3d2` re-judged killed on the current source; see the rejudge note below). Severity Medium.

**Observed.** Candidate `183c6b7fe3d2` (`run_gate.py:14371`,
`python:compare-swap`, `IsNot->Is`) did not finish within the R2 lane's
`budget_per_candidate = "900s"`. Its progress record at line 7504 reports
905.433 seconds elapsed, 843.05 CPU seconds, `decision =
configured-budget-expired`, and `candidate_session_finish_seen = false`. It
has no cgroup OOM delta or outliving-child evidence. No final test judgment
was written. The full evidence is in the same read-only campaign checkout
listed under RG-120.

**Verified cause and branch fix.** The candidate changes the fallback stall
guard from `stalled is not None` to `stalled is None`. The affected fake
processes repeatedly raise `TimeoutExpired` while the fake watcher reports a
stall; with the mutated guard, the termination and loop break are skipped, so
the loop can spin until the 900 s candidate limit. The two affected fallback
watch tests now cap process waits at eight and assert on exhaustion. This
preserves the real 900 s lane budget and lets a future mutation run report a
test failure instead of consuming the full candidate window.

**Closed 2026-10-29.** Its current-source equivalent `377c0f5a5777`
(`run_gate.py:14390`, `IsNot->Is`) was **KILLED** in the current-source pilot;
the candidate finished with a clean process tree and did not hit the 900 s
budget. The pilot as a whole was nonqualifying because of the separate RG-120
crash, but this candidate has a valid candidate-level result. No R2 campaign
was run in this change.

## RG-122 — pytest-cov can exit green below the displayed coverage floor in a command lane

**Status:** FIXED 2026-11-04 (3fea77a5b) by consumer configuration, as the entry preferred: `run-gate-project/pyproject.toml` sets `[tool.coverage.report] precision = 2`, `tests/test_coverage_precision.py` runs real pytest-cov (96.97% against `--cov-fail-under=97` must exit nonzero; a precision-0 control documents the upstream behaviour), and CONSUMERS.md tells command-lane consumers to do the same. Run-Gate does not parse tool output. A tester-image-wide default (`--cov-precision`) was not added: that is a tester-unified change. Severity: medium. Earlier consumer workaround: `truenas/tnt/pyproject.toml`.

**Observed.** A tnt `r0-r1` log recorded by TNT-53 showed 96.937% coverage and printed a two-digit failure message
(`96.94%` against a 97% floor), while pytest-cov exited 0. The lane is `kind = "command"`, so Run-Gate maps that
process exit to PASS. The mismatch is between pytest-cov's `coverage.results.should_fail_under` exit check
(`pytest_cov/plugin.py:373-381`, `coverage/results.py:483-502`, `coverage/config.py:232`) and the terminal report
(`pytest_cov/plugin.py:411-421`): the former uses configured precision, which defaults to 0, while the latter
compares and displays a more precise total. The tester closure receives pytest-cov 7.1.0 through
`assay/pyproject.toml:39-42` and `tester-unified/gen-requirements.py:48-56`.

**Expected.** A command lane whose raw coverage report is below `--cov-fail-under` exits nonzero, and Run-Gate records
FAIL. Add an executable regression at the pytest-cov/coverage/tester image boundary or otherwise align the exit check
with the reported precision. Consumer configuration can mitigate the mismatch but does not resolve the shared tool
behavior.

## RG-123 — retire the stale merged-baseline parallel-safety regression lane

**Status:** OPEN; follow Assay B177 after WP2–WP4 land. Severity Low.

**Observed.** The regression lane's red-first premise compares against
`origin/main` and becomes stale after the implementation merges. Keeping that
lane then tests an obsolete baseline instead of the parallel-safety behavior
it was meant to protect. Assay tracks the owning change as B177 in
`assay/nyxloom-trove/4-backlog.md`.

**Follow-up.** After B177's WP2–WP4 are integrated, remove the merged-baseline
regression lane, keep one canonical load-verdict design-guide section, and
synchronize the Run-Gate-facing README, CONSUMERS, changelog, and backlog
references. Acceptance runs the integrated tester and provisional
qualification gates and checks every cross-document anchor. Do not change
Assay files as part of this Run-Gate implementation; the lane remains until
the stated trigger is met.

## RG-124 — `RUN_GATE_EXTRA_MOUNTS` used `-v` for host bind sources

**Status:** FIXED IN THIS BRANCH (CW4, 2026-10-30). Severity: minor.

**Finding.** Docker's `-v host:container` form can create a missing host source
as an empty directory. An operator typo in `RUN_GATE_EXTRA_MOUNTS` could
therefore look like a successful mount while exposing an empty path.

**Fix and oracle.** `run_gate.py::extra_mount_flags()` emits explicit Docker
`--mount type=bind` entries, which refuse absent sources. The registered
oracle is `tests/test_run_gate.py::TestExtraMounts::test_extra_mount_flags_use_mount_form_for_missing_source_refusal`.

## RG-125 — host-mode resource resolution rejects mount delimiters in `MDT_COW_ROOT`

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** `run_gate.py:1831-1839,1849-1857` calls
`_validate_cow_root()` for an auto-mode CoW setting whenever `MDT_COW_ROOT` is
set, without checking the environment mode. A host-mode lane therefore refuses
a value containing a comma, colon, or newline even though host mode passes it
directly to the process and builds no Docker bind for it. `CONSUMERS.md:323-324`
describes the restriction as applying to paths used in bind mounts.

**Fix and oracle.** Apply the Docker-source validation only when an ephemeral
bind will be built; host-mode and exec-mode pass-through keeps the supplied
value unchanged. `tests/test_run_gate.py::TestCowtreeAndIoSyncResources::
test_host_cow_root_pass_through_does_not_apply_docker_delimiters` constructs a
host-mode value containing comma and colon and checks it is forwarded without
producing a bind.

## RG-126 — the CoW root refusal names Docker mount paths in host mode

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** The error at `run_gate.py:1855-1857` says “Docker mount paths”
cannot contain delimiters. The same validator is reached during host-mode
resource resolution, where `MDT_COW_ROOT` is not used as a mount path, so the
message describes a condition that is not true for that invocation.

**Fix and oracle.** `_validate_cow_root()` now runs for this setting only when
Run-Gate will use it as an ephemeral Docker bind source, and its refusal says
"Docker bind source" at that point. The RG-125 host pass-through oracle also
proves this refusal is not issued for a host-mode value.

## RG-127 — extra-mount validation runs before attachment is resolved and is discarded in dispatch

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** `run_gate.py:13532` computes `extra_mount_flags()` before
`resolve_inflight()` can return an already-running container at `:13540-13546`;
that attached run never uses the flags. A malformed `RUN_GATE_EXTRA_MOUNTS`
can therefore refuse an invocation that will not build a Docker command. The
ephemeral dispatch path also calls `extra_mount_flags()` at `:16032-16033` and
discards its result before the runner computes it again.

**Fix and oracle.** Remove the discarded dispatch-time parse and parse the
extra mounts only after `resolve_inflight()` determines a new container is
needed. `tests/test_run_gate.py::TestCowtreeAndIoSyncResources::
test_attached_ephemeral_lane_ignores_unused_extra_mounts` exercises the
dispatcher and runner together with an attached result and an otherwise
malformed unused mount value.

## RG-128 — a missing worktree can escape `container_mount_flags()` as `TypeError`

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** `validate_resource_mount_inputs()` explicitly tolerates
`worktree is None` (`run_gate.py:1840-1844`), but
`container_mount_flags()` passes its `worktree` argument directly to
`validate_docker_mount_path()` (`:11922-11940`). With a missing value,
`os.fspath()` raises `TypeError` instead of Run-Gate's named `GateError`.

**Fix and oracle.** `validate_docker_mount_path()` converts invalid path-like
inputs into a named `GateError`; the public mount helper now refuses a missing
worktree through that path. The focused test asserts the error class and
message.

## RG-129 — `dual_mount_flags()` validates the alias namespace path twice

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** `run_gate.py:11596-11597` validates `namespace`, then the
`root == repo` branch validates the same value again as `mount alias path` at
`:11602-11603`. This duplicates the same delimiter check on the ordinary
repository-alias path.

**Fix and oracle.** Remove the duplicate validation in the root-alias branch;
the namespace path is still validated before either branch returns. The
focused test counts validation calls for that alias target.

## RG-130 — the consumer docs do not say that Run-Gate has no `--ram-target` option

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Observed.** Run-Gate accepts `ram_target` as resource metadata, but there is
no `--ram-target` command-line option. `CONSUMERS.md:331-334` explains the
metadata behavior without warning an operator who tries the flag; argparse
returns only its generic unrecognized-argument error. The worker-policy text
in `docs/DESIGN-GUIDE.md:948-951` is also silent about the absent option.

**Fix and oracle.** `CONSUMERS.md`, `README.md`, `docs/DESIGN-GUIDE.md`, and
the unreleased notes state that `ram_target` is configured in TOML and has no
`--ram-target` command-line option. The user-documentation oracle pins the
consumer-facing statement.

## RG-131 — the planned R2 worker-count policy was not implemented

**Status:** FIXED IN THIS BRANCH (PR3). Severity: enhancement. Filed
2026-10-30.

**Delivered.** Native R2 Run-Gate lanes accept a positive `jobs` count or
`"auto"`; `--jobs` overrides TOML and is forwarded only when the inventory
proves Assay >= 11.0.0. Older or unknown versions keep auto and explicit
one-worker runs serial; an explicit count above one is refused with the Assay
floor. Auto uses only enforced CPU and memory caps, clamps to one when either
is absent, and bounds workers by `jobs_max`, `ram_target`, candidates
remaining, and the candidate RAM estimate. That estimate is the greater of
lane `candidate_ram` and measured nearest-rank p95 RSS, with the declaration
alone when no history exists and the 1 GiB default when neither source
exists. Parallel selection also requires Assay's supported cheap-clone
workspace. Evidence and INFO output include the selected count and candidate
RAM source; history carries p95 samples. Tests cover the caps, p95, version
floor, refusals, argv, evidence and history.

**Residual.** Dynamic Docker `--cpus N` selection and repeated RAM-target
overshoot reporting were not part of PR3. They are now RG-143.

## RG-132 — per-candidate resource metrics are not yet carried into Run-Gate history and footprint data

**Status:** OPEN. Severity: enhancement. Filed 2026-10-30 as the PR0 residual;
PR3 adds candidate RSS p95 and sample count to history for worker selection.

**Observed.** Assay candidate progress supplies `peak_rss_bytes`, and
Run-Gate records the p95 and sample count in eligible R2 history so RG-131's
auto worker policy can use a high measured candidate-memory estimate. The broader PR0 plan
still calls for `write_bytes`, cores and judge-share history, plus a
`candidate_ram_p95` value in `run-gate footprint`; those facts are not
currently exposed there.

**Proposed fix.** Extend Run-Gate history with the remaining reviewed
candidate-resource metrics and publish candidate RSS p95 through
`run-gate footprint`. Add event, rolling-window and footprint oracles.

## RG-133 — the generated preload source was not validated after path translation

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Finding.** Relaxed I/O creates a generated file under the project history
directory, translates that file with `physical_path()`, and inserts the result
directly into Docker's comma-delimited `--mount` value. A translated host path
containing a comma could change the mount options even when the repository
path itself passed validation (for example, when the generated file lives
through an existing directory alias).

**Fix and oracle.** Validate the translated source path before composing the
Docker argument. On refusal, close and remove the generated file. The focused
test supplies a translated path containing a comma and asserts both the
`GateError` and cleanup.

## RG-134 — history reports measurements but labels them as commits

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Finding.** I/O-mode history can contain multiple measurements for the same
lane and commit, but the human report said “N of at most K commit(s).” That
label contradicted both the `(lane, commit, io_sync)` replacement identity and
the total measurement retention limit.

**Fix and oracle.** The report now says “measurement(s),” and the consumer
example shows the `IO_SYNC` column and current history version. The focused
history-report and user-documentation oracles pin those details.

## RG-135 — CLI CoW overrides were still eligible for history

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Finding.** `--cow off` changes the lane's resource behavior for one
invocation, but run records only marked CLI `--io-sync` overrides as
ineligible. A clean completed CoW-override run could therefore replace or add
a normal measurement under the same `(lane, commit, io_sync)` identity.

**Fix and oracle.** Run records now persist whether a CoW override was used,
and `finish_run_record()` excludes it from history. The focused oracle
constructs a completed record with `cow_override=True` and checks its
exclusion reason.

## RG-136 — footprint policy mixes statistics from different I/O modes

**Status:** FIXED 2026-11-04 (270a15d83). Severity: medium. Filed 2026-10-31 during RG-241 review.

**Fix.** Manifest lane entries carry `io_sync` (policy mode via `footprint`,
history-latest for sequences); `build_footprint_manifest`, `print_footprint_line`
and `doctor` read one mode's statistics through `lane_mode_stats`; a manifest
without a mode is strict and `doctor` names the migration. Oracles:
`TestFootprintIoModeSeparation`. Not changed: `footprint_manifest_lane_expected`
(daemon `--meta`, placement) still reads the entry regardless of mode; the
combined `stats.passes` stays for `history` output.

**Finding.** `lane_history_report()` now exposes statistics grouped by
`io_sync`, but it also retains combined `stats.passes` and `stats.completed`.
Policy and baseline consumers still read the combined fields:
`print_footprint_line()` uses `stats.passes.memory_peak_bytes`, `doctor`
compares that same aggregate to the committed manifest, and
`build_footprint_manifest()` builds its lane statistics from all modes
together. After a lane has strict and relaxed measurements, those consumers
can report or write a baseline that mixes the two measurement conditions,
even though history output correctly keeps their trends separate.

**Proposed fix.** Carry the I/O mode in footprint manifest entries and make
footprint display, `doctor`, and manifest writing select the same mode as the
declared/effective lane policy. Define a migration rule for existing manifests
that lack a mode. Add strict/relaxed mixed-history oracles for each consumer
before removing or narrowing the legacy aggregate statistics.

## RG-137 — consumer docs omitted a closed VM disk-cache value

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: minor.

**Finding.** The shipped loader accepts `unsafe|writeback` for
`[resources.vm] disk_cache`, but the adopter explanation only named the
`unsafe` example. A consumer who needed the other supported value could not
discover it from the user-facing docs.

**Fix and oracle.** `CONSUMERS.md` now lists both values and the forwarded
`VM_DISK_CACHE` key. `TestUserDocumentationOracles::
test_closed_public_vocabularies_are_documented` checks every value in the
public closed vocabulary appears in the adopter-facing document set.

## RG-138 — a double-slash CoW root bypasses the non-root bind guard

**Status:** FIXED IN THIS BRANCH (RG-241). Severity: high.

**Finding.** `_validate_cow_root()` rejects `/` and requires
`os.path.normpath(root) == root`, but POSIX `normpath("//")` preserves the
double-slash root spelling. Docker/host path handling resolves `//` to the
filesystem root, so `MDT_COW_ROOT=//` could pass the guard and request a
same-path bind of the host root into every ephemeral lane using auto CoW.
`//..` is another spelling that survives `normpath()` as `//..` while
resolving to root.

**Fix and oracle.** Reject double-slash-prefixed roots before composing the
bind, while retaining lexical validation without statting a namespace-
translated host path. `TestCowtreeAndIoSyncResources::
test_cow_refuses_bad_root_value` now includes both `//` and `//..`; the
oracle was run red before the guard change.

## RG-139 — R2 campaign closeout never passes the coverage artifact to the analyzer

**Status:** FIXED 2026-11-04 (1b5ecf768), run-gate side. The closeout forwards the inventory-declared `judge.coverage.artifact` as `--coverage` (feature-detected from `analyze campaign --help`, so a judge without the flag keeps the old closeout), retains it as `<run-id>.coverage.json` when the analysis reports `parsed_and_reverified_r1`, and prints `coverage artifact <status>` in the closeout line. `assay analyze campaign --coverage` already exists in the assay source tree (`assay/analysis/src/assay_analysis/campaign.py`, parser `--coverage`); whether the assay release installed in a lane has it is detected at run time. Live confirmation that a campaign now closes `complete` needs a real R2 lane run on an assay with the flag (not done here).

The automatic closeout that follows an `r2` lane invokes `assay analyze
campaign` with the lane file, progress, state directory, verdict and observed
exit code, but without `--coverage`. The analyzer then reports
`coverage.artifact_status=not_supplied` with the blockers
`coverage_not_reverified` and `lane_timeout_or_unstarted`, so a campaign whose
candidates are all judged can never close out as `status=complete`.

**Expected.** Retain the lane's `coverage.json` as run evidence and forward it
to the closeout via `--coverage`; if no artifact exists, say so explicitly in
the closeout text instead of leaving the blocker unexplained. A test should
assert the argv built for the closeout includes `--coverage` when the artifact
is present.

**Pointers.** `run_gate.py` closeout argv construction near lines 11508-11549;
analyzer contract in `assay/analysis/src/assay_analysis/campaign.py`.

## RG-140 — the stall test leaks a direct child process on a loaded host

`tests/test_run_gate.py` (the lane-stall case that ends with `assert _direct_child_pids() == []`) failed once in the `selftest`
lane with one remaining direct child of the pytest process, and passed on the immediate rerun with identical source. The stalled
fake `docker logs -f` child is not always reaped by the time the assertion runs.

**Expected.** The stall path waits for (or kills and reaps) every child it started before returning, so the assertion is
deterministic; the test polls for the children to disappear with a generous bound instead of sampling once.

## RG-141 — `status --json` reports a held exec lock as `idle` on a runner with a bind-mounted scratch directory

`test_status_json_reads_internal_exec_lock_inflight_and_admission` holds the exec-lock file with `flock` and expects
`status --json` to report `state == "running"`. On a Btrfs CoW runner whose lane containers bind-mount an ext4 host scratch
directory at `/tmp`, the same test reports `idle` in both pilot arms, while it passes in the devcontainer's tester-unified.

**Expected.** Either the lock status resolves the lock file through the same physical path the lane holds, or the test states the
layout it needs and skips with a reason when the lock directory is not shared with the status reader. Root cause to be confirmed
on that runner (mount layout versus `flock` semantics).

## RG-142 — `test_daemon_start_with_null_optional_target_still_stops_session` is flaky on a Btrfs scratch runner

The test failed in the R0 baseline of an unmutated tree on a Btrfs CoW runner (roughly 1 in 10 runs that reach it), and stopped
two unrelated mutation candidates in a serial arm. Like the exec-lock status test (RG-141) it takes the exec lock under a
Btrfs temporary directory, so a device-number or lock-path mismatch is the first lead. **Expected.** Deterministic result
on that runner; if the layout cannot be supported, the test states its requirement and skips with a reason.

## RG-143 — native R2 worker selection does not derive a matching container CPU cap or report repeated RAM-target overshoot

**Status:** OPEN. Severity: enhancement. Filed from the deferred part of
RG-131 during Run-Gate PR3.

Run-Gate selects Assay's worker count from declared and visible CPU and memory
caps, but it does not change the container's CPU quota to match the selected
worker count or aggregate repeated candidate overshoots against
`ram_target`. Those are separate placement and measurement policies; the
current worker selection remains bounded by existing lane caps.

**Expected.** Define and test an explicit relationship between selected
workers and container CPU quota, then record repeated RAM-target overshoot as
history/footprint evidence without changing mutation verdicts.


## RG-144 — "time stalled on memory" is a contamination flag: exclude contaminated samples from every sizing basis

**Status:** IMPLEMENTED IN CANDIDATE 2026-11-03 (unreleased; branch fan-rg-profile-20261103; live M5 calibration and the
cgprofile CP-40 ancestor field still pending, see CHANGES.md Unreleased). Severity: enhancement (measurement correctness). Filed 2026-11-03 from the operator's resource-profile
decisions. Design: `docs/design/RESOURCE-PROFILES.md` §6.1. (RG-143 is taken by
the R2 CPU-cap and overshoot item. This entry feeds its overshoot half.)

**Problem.** The footprint line prints "N s stalled on memory (full)" next to peak, p90 and cores, as if it were a lane
property. A lane cgroup's `memory.pressure full` counts stall time from two causes:

- the lane's own `memory.high` or `memory.max`;
- reclaim driven by ancestors or global reclaim, that is, parallel load and host pressure.

The second cause is not a property of the lane. Samples taken under it also inflate RSS, through refaults, and
durations. Today they enter `candidate_ram_from_history` and the duration medians unfiltered.

**Decision record (operator, 2026-11-03).**

- Stalled-on-memory is a contamination flag.
- It flags the measurement and excludes it from the p95 basis.
- It is never presented as a capacity number.

**Design.**

- **One rule, owned by run-gate**, applied to every lane run and every subject profile. The two flags are
  independent; a run can be both.
  - **`self_limited`:** the lane leaf's `memory.events.local` high + max + oom delta is > 0. This is a capacity signal,
    printed as "memory limit reached N times", and it is not contamination.
  - **`contaminated`:** any of the following holds:
    - an ancestor up to and including `dev.slice` recorded a `memory.events.local` high or max delta during the window
      (reclaim driven from above the lane; needs cgprofile CP-40);
    - an MDT PSI-guard action overlaps the window (`/run/mdt/psi-guard/events.jsonl`, read if mounted);
    - the lane's memory full stall is ≥ max(2 s, 0.5% of wall) **and** the run is not `self_limited`.
  - Host-wide `/proc/pressure` figures are recorded and printed as context, never as a criterion. On the shared host,
    host-wide memory `full` is often well above 1% from the production service's own swapping. A host-wide criterion
    would flag every run there and leave no sizing basis.
  The thresholds are the named constants `CONTAMINATION_*`, calibrated by design §9 M5.
- **Effect.**
  - Contaminated runs and subjects are stored with `contamination: {flagged: true, reasons: [...]}`.
  - They are excluded from `candidate_ram_from_history`, the R2 `jobs=auto` inputs, lane `workers=auto` (RG-146) and
    the duration medians.
  - The footprint prints `measurement contaminated (<reasons>); excluded from sizing`.
  - If the clean samples fall below the minimum, the basis is the declared or default value. It is never the
    contaminated data.
- **R2 closeout.** It lists `budget_exceeded` candidates whose profile is contaminated, with the exact
  `run-gate r2 --jobs 1 --rejudge <id>` lines. `--rejudge-contaminated` runs them serially (the 2026-09-14
  contention-agnostic rule: a pressure-affected result is inconclusive and retried).

**Acceptance.**

- **One fixture per reason** (a lane stall, host stall, guard overlap, avg60), each giving `flagged` with that reason.
- **Self-limit:** an own `memory.events` high delta with a stall gives `self_limited` and not `contaminated`.
- **Exclusion:** a history holding one contaminated run with a huge p95 and two clean runs gives the clean basis. All
  contaminated gives the declared or default basis.
- **Footprint text** golden lines.
- **Closeout:** it lists exactly the contaminated `budget_exceeded` ids.

**Test plan.**

- Unit tests over the Summary and profile fixtures (cgprofile golden summaries plus synthetic context).
- Live: design §9 M5 (controlled memory hog against none; false-positive target 0 over the M2/M3 runs).

**Order.** Can ship first in 24.4.0. It uses the Summary fields that exist today, and profile context once
RG-145 lands.

## RG-145 — per-lane resource profiles: `resource-profile/1` ingestion, distributions, bounded sidecar, history summary

**Status:** IMPLEMENTED IN CANDIDATE 2026-11-03 (unreleased; branch fan-rg-profile-20261103; the released-24.3.0-wheel
compatibility test and the live design §9 tables T2/T3 are still pending; xdist worker profiles arrive with RG-146).
Severity: enhancement. Filed 2026-11-03. Design §2, §6.4.

**Problem.** History keeps per-run summaries only: peak, p90, average cores, and the R2 per-run candidate RSS p95. The
existing code says that p95s cannot be recombined, and it takes the maximum of recent p95s. There are no per-worker or
per-candidate distributions of CPU, IO or wall time, and nothing records where a number came from or why it is
missing.

**Design.**

- **Ingestion.** Read assay 12 progress `profile` objects (B206) and the xdist worker profiles (RG-146). During the
  compatibility window, also read assay ≤ 11 progress numeric keys (RG-148).
- **Per run.** Append one `lane-profile/1` record (design §6.4) to `.run-gate/profiles/<lane>.jsonl`.
  - `per_worker` or `per_candidate` distributions (p50/p95/max/n) of `rss_peak_bytes`, `cpu_seconds`,
    `io_read_bytes`, `io_write_bytes` and `wall_seconds`.
  - Plus the controller's numbers, the lane cgroup numbers, the status counts, contamination (RG-144) and the raw
    subject profiles.
  - Append-only, bounded to the last 200 runs or 20,000 subjects, rotated oldest-first, written atomically.
- **History.** `history.json` **stays schema 2**. The entry gains an optional `profile_summary`: the distributions
  without the subjects, plus contamination. `r2_candidate_ram_p95_bytes` and `r2_candidate_ram_samples` are now
  computed from clean profiles.
- **Percentiles across runs** are recomputed from the raw subjects in the sidecar, not from stored p95s.
- **`run-gate history <lane>`** prints the distributions and the status and contamination counts.

**Acceptance.**

- **Ingestion:** golden assay 12 progress and old progress both produce the same distribution for equal numbers.
- **`NO_MEASUREMENT`:** such profiles count in `status_counts` and never in the distributions.
- **Rotation bound** is enforced (a test with 25,000 subjects).
- **Compatibility:** a history v2 store written by this version is read without error by the released 24.3.0 wheel
  (a compatibility test installs it in a temporary venv).
- **Percentiles:** cross-run percentiles over raw subjects match a reference computation.

**Test plan.** Unit tests on fixtures, plus the released-wheel compatibility test. Live: every design §9 run writes
these records, and the tables T2/T3 are produced from them.

**Order.** In 24.4.0, with RG-148.

## RG-146 — `workers` for non-R2 (pytest-xdist) lanes: auto from clean per-worker profiles, enforced caps, isolation checks, cgprofile worker plugin

**Status:** IMPLEMENTED 2026-11-03 on branch `fan-rg-xdist-20261103`, unreleased, with these open parts. (1) The
`run_gate_profile` plugin speaks the design §3.1 window wire, which needs cgprofile CP-39; until then profiles are
`NO_MEASUREMENT` and `auto` stays at 1. (2) The io term of the formula is never active: no lane key declares an io
write cap. (3) The inconclusive result is verdict `FAIL` with reason `XDIST_ISOLATION` (history outcome
`inconclusive`), because the verdict table is closed; a fifth verdict is a contract change. (4) Raw per-worker profiles
are folded into the history entry only; the bounded sidecar is RG-145. (5) The contamination flag (RG-144, landed) is read
through `workers_entry_is_clean`. Delta-review 2026-11-04 fixes (unreleased): plugin write failures degrade to
`NO_MEASUREMENT` (H1), selftest diff-judges `run_gate_profile.py` (H2), inconclusive reasons print
`INCONCLUSIVE/<reason>` (H3), resource env rides the client environment (M1). (6) Live runs (design §9 M3) are not done. (7) The plugin is not yet
in the release-candidate wheel verification (`tools/release_candidate.py` checks `run_gate` and `run_gate_admission`).
Severity: feature. Filed 2026-11-03. Design §6.2, §6.3.

**Problem.** Plain pytest lanes run serially. Neither the lane config nor the history knows how many xdist workers a
lane could run inside its caps, and suites are not checked for xdist isolation. The lane footprints (pwmcp r1 peak
722 MiB / 0.54 cores, worktree 512 MiB / 0.91 cores, ciu 1,143 MiB / 0.93 cores) show that per-lane parallel headroom
exists but is unmeasured.

**Decision record (operator, 2026-11-03).**

- Per-worker numbers come from a scaling run (1 worker as the baseline, then `-n N`) and are recorded as profiles.
- `workers`/`jobs` for non-R2 lanes is auto from p95 RSS, CPU and IO, with enforced caps required as for R2.
- The cgprofile observer is the only number source.

**Design.**

- **Lane keys:**
  - `workers = <int ≥ 1> | "auto"` (absent = 1, unchanged);
  - `workers_max`;
  - `xdist_safe = true` (required for workers ≠ 1).
- **Arguments.**
  - The argv must contain the declared token `{workers}`. Run-gate never rewrites argv, and a lane with `workers` but
    no token is refused. `RUN_GATE_WORKERS` is exported.
  - `workers = 1` substitutes `1` (one xdist worker plus the controller), which is the baseline shape.
- **The auto formula** uses clean samples from at least 2 runs or the latest scaling run:

  ```
  max(1, min(workers_max,
             floor(cpu_cap / max(0.25, p50 per-worker cpu_seconds / wall)),
             floor((memory_cap × 0.75 − controller rss p95) / per-worker rss p95),
             floor(io_write_cap_bps / per-worker write bps p95)   (only with an io write cap),
             floor(tests_collected / 20)))
  ```

  With no clean profile, the result is 1, and the line says why.
- **Caps.** `workers ≠ 1` requires `[resources] memory` and `cpus` on ephemeral lanes. Bare-host and exec lanes also
  require cgprofile placement; otherwise the lane is refused.
- **Isolation** (`xdist_safe` contract, design §6.2 table):
  - Docker object names carry `PYTEST_XDIST_WORKER` and the run id;
  - port 0 or per-worker port ranges;
  - `tmp_path` only, with `HOME` and `XDG_*` per worker;
  - per-worker or file-locked session services;
  - no process-global mutation;
  - passes under `-p randomly` and `--dist loadfile`.
- **Run-time check.** When a test fails at N > 1, run-gate re-runs once with `-n 1 --lf`. A failure that passes
  serially makes the lane `INCONCLUSIVE/XDIST_ISOLATION`, naming the tests; it is never a PASS.
- **First enablement.** `run-gate <lane> --xdist-parity` runs N=1 against N=k, compares per-test outcomes (junit), and
  stores the proof keyed by the lane config digest.
- **Worker numbers.** A pytest plugin `run_gate_profile`, an entry point in the run-gate wheel installed in
  tester-unified, opens a cgprofile `process-tree` window (CP-39) per worker and for the controller. It writes the
  profiles to `$RUN_GATE_PROFILE_DIR`, and run-gate collects them.
  - The observer directory is mounted read-only under the existing §9.3 rules, extended to command lanes with
    `workers`.
  - Without an observer the profiles are `NO_MEASUREMENT`, and auto stays at 1.

**Acceptance.**

- **Config:** token enforcement; the caps-required refusal; the `xdist_safe`-required refusal.
- **Auto:** picks 1 without clean profiles. The formula is tested with each limiting term (cpu, mem, io, tests).
- **Isolation check:** a fixture suite with a fixed `/tmp` file fails at N=2, passes serially, and gives
  `INCONCLUSIVE/XDIST_ISOLATION`.
- **Plugin:** writes one profile per worker plus the controller, against a fake observer.
- **Parity:** `--xdist-parity` stores and reads the proof.

**Test plan.**

- Unit tests with fake pytest runs.
- An integration lane over a tiny real xdist suite in tester-unified.
- Live: design §9 M3 (cli-extended, iobench r0-r1 unit part, libraries/worktree tests, and the docker-using ciu suite
  as the isolation negative).

**Order.** After CP-39 for live numbers (it ships without it, staying at 1 worker); with or after RG-145.
`pytest-xdist` must be in tester-unified (checked in the rebuild).

## RG-147 — `--scaling` measurement mode (1 worker baseline, then N) producing the scaling tables

**Status:** IMPLEMENTED 2026-11-03 for command lanes on branch `fan-rg-xdist-20261103`, unreleased. Open: native R2
`--scaling --candidates`, the T3b table (auto pick and limiting term against the measured peak; the pick and limit are
stored in `workers` but not printed as a table), and live M2/M3 runs. Severity: feature. Filed 2026-11-03. Design §6.5, §9.

**Design.**

- **Command.** `run-gate <lane> --scaling 1,2,3,4 [--repeat 1:3,*:2]` runs the lane at each worker count in order,
  baseline first. It runs one gate container at a time, with enforced caps at every step.
- **Records.** It writes the RG-145 records and prints:
  - **T2/T3:** N | reps | wall p50 | speedup T1/TN | efficiency | lane memory peak | per-worker RSS p50/p95/max |
    per-worker CPU p50 | per-worker IO write p95 | stall | contaminated | identical outcomes to N=1.
  - **T3b:** the auto pick and its limiting term, and the measured peak against the cap.
- **Native R2:** `--scaling` with `--candidates <file|N>` runs a stratified candidate subset (by file, plus the
  longest), comparing buckets against N=1.
- **Stopping.** Any N whose run is contaminated is repeated once. If it stays contaminated, it is reported as
  inconclusive, never as a scaling result.

**Acceptance.**

- On a fixture lane, the printed tables equal the reference computed from the stored records.
- A contaminated step is repeated and then labelled.
- An outcome mismatch with N=1 is reported per test or per candidate.

**Test plan.** Unit tests with a fake lane runner. Live: design §9 M2/M3 produce T2/T3.

**Order.** After RG-145 and RG-146.

## RG-148 — compatibility window for assay 12: dual v17/v18 verdict reader, dual progress reader, admission budget passed to assay, two-ended R2 `jobs=auto`

**Status:** OPEN. Severity: release prerequisite. Filed 2026-11-03. Design §4.2, §6.2b, §8.

**Problem.**

- Assay 12.0.0 cuts the verdict to v18 (B208) and removes the numeric progress keys (B206: no aliases).
- Run-gate reads both artifacts, and `assay_progress_candidate_ram` reads `peak_rss_bytes`.
- The R2 `jobs=auto` formula divides the budget by the all-candidate RSS p95, so rare high candidates lower N for
  everyone. With two-ended matching (B207) the highs are handled by admission instead.

**Design.**

- **Readers.**
  - Read v17 and v18 verdicts.
  - Read progress candidate RSS from `profile.metrics.rss_peak_bytes` (assay 12, clean and present only), or from
    `peak_rss_bytes` (assay ≤ 11).
- **R2 `jobs=auto`:**
  - B = memory_cap × ram_target;
  - r_norm = the clean normal-class p95 (design §5.3 thresholds);
  - jobs = max(1, min(jobs_max, floor(cpu_cap / c_core), floor(B / r_norm), remaining)).
- **What run-gate passes to assay:** `--memory-budget-bytes B`, or `ASSAY_R2_MEMORY_BUDGET_BYTES` for assays that
  accept it. It is detected through `assay lanes --json` capabilities, never by version string.
- **Reporting.** The INFO line and the run record report B as the "predictable RAM need", together with r_norm, the
  class counts and the last run's admission-overshoot count.
- **Release order.** Ships in 24.4.0, released and baked into tester-unified **before** assay 12.0.0. Run-gate 25.0
  removes the v17 verdict reader and the old progress-key reader.

**Acceptance.**

- The golden v17 and v18 verdicts both read.
- Old and new progress give the same candidate RSS basis.
- A history with 3 high candidates among 1,200 gives N = floor(B / r_norm), not floor(B / overall p95).
- B is passed only to an assay advertising the capability.
- The tester-unified image check confirms the released wheel (KI-111 lesson).

**Test plan.** Unit tests with the cross-repo golden fixtures from assay B208. Image check in the tester rebuild.

**Order.** First of the run-gate items to ship (24.4.0), together with RG-144 and RG-145.

## RG-149 — `relaxed` becomes the default `io_sync` for ephemeral lanes; `strict` and `durable` are explicit

**Status:** OPEN. Severity: throughput; operator direction 2026-11-04. Filed 2026-11-03.

**Problem.**

- `io_sync` defaults to `strict` (no preload). Every fsync in a disposable run (pytest tmpdirs, git, sqlite, package
  installs, assay R2 candidate clones) is paid in full, on a CoW filesystem where the data is regenerable by
  construction.
- fsync cost is the likely bottleneck at high worker counts with short tests (RG-146, B207).
- Operator direction: tests and mutation campaigns on the CoW setup (worktrees, cowtree clones, R2 candidate clones, VM
  disks) run without fsync by default. Only declared special cases keep it.

**Decision record.**

- **Default flips to `relaxed`** for a lane that is ephemeral and whose image carries the
  `org.vbpub.tester.eatmydata-lib` label.
- **A default is never an error.** If the lane is not ephemeral, or the label is missing or invalid, the effective mode
  is `strict`, with exactly one INFO line naming the lane and the reason. The existing refusal for an explicit
  `relaxed` (lane key or `--io-sync relaxed`) stays.
- **`strict` and `durable` are explicit opt-ins.** `durable` stays lane-only and absolute. `--io-sync strict` is the
  operator override on non-durable lanes.
- Page cache survives a process or container kill; only a host crash or power loss loses unsynced data. That is
  acceptable for disposable lanes, and is why the special-case matrix below names what needs the guarantee.

**Special-case matrix.**

| Lane kind | Mode | Why |
|---|---|---|
| IO or fsync measurement (iobench R0-R1/R2) | `durable` | the measurement is the real IO |
| asserts durability or crash consistency (own persistence tests) | `durable` | the test is the point |
| host-level or bare-host lane (no container, no preload possible) | `durable` (declared) | the preload mechanism does not apply; the lane says so instead of falling back silently |
| operator wants the old behavior for one run | `strict` via `--io-sync strict` | ineligible for history (existing rule) |
| everything else ephemeral with the label | `relaxed` (default) | |

**Design.**

- **Resolution order:** lane `durable` > command-line override > lane key > project default > built-in default. The
  built-in default is `relaxed` where eligible, else `strict` plus the INFO line.
- **History identity** stays `(lane, commit, io_sync)`. Old entries without the field keep meaning `strict`, so the flip
  does not rewrite history. After the flip, a lane's new measurements land in the `relaxed` bucket and its trend
  restarts there.
- **Marking the flip.** The run record and history output carry the effective `io_sync` and whether it came from the
  built-in default or a declaration. `history --json` gains a `default_flip` marker at the first relaxed-by-default
  entry per lane. The CHANGES entry and README state that relaxed and strict samples are never mixed in one statistic
  (existing rule) and that sizing bases (RG-144/RG-145 profiles) read only same-mode samples.
- **Docs.** README and SPEC `io_sync` text changes "absent means `strict`" to the resolution order above.
  The tester-unified image keeps installing `libeatmydata1` and the label.
- **Declarations to add with the flip:** `durable` on the iobench lanes and on any lane that asserts crash consistency;
  an audit of every `run-gate.toml` in the estate lists lanes to review, run as a read-only report before the release.

**Acceptance.**

- An ephemeral lane with the label and no `io_sync` key resolves to `relaxed` and mounts the preload read-only.
- The same lane without the label resolves to `strict` with one INFO line and exit 0, not a refusal.
- A non-ephemeral lane resolves to `strict` with one INFO line.
- An explicit `relaxed` on a lane without the label still refuses.
- A `durable` lane rejects every override, as today.
- `--io-sync strict` runs strict and stays out of history.
- History keeps old entries as `strict`, separates statistics by mode, and marks the first default-relaxed entry.
- Sequence members on different modes remain excluded from aggregate measurement.

**Test plan.** Resolver table tests over (lane kind, label present, override, project default). History fixture with
pre-flip strict entries plus new relaxed entries. One tester-lane run showing `/etc/ld.so.preload` mounted and the
`RUN_GATE_IO_SYNC` value. The measurement for the benefit is part of assay B209.

**Order.** In 24.4.0 or later, after RG-146 (workers), so the worker-count work and the fsync flip are measured
separately. Ships with the `durable` declarations in the same release.

## RG-150 — lane user, checkout owner and cockpit user must be one uid; a mismatch surfaces as three unrelated errors

**Status:** CLOSED 2026-11-16 (pi-rg-wave2) for the preflight part; the optional Git-error surfacing and RG-151's
`user = "owner"` remain open elsewhere. (Recipe documented in CONSUMERS.md "Runner uid: one owner for checkout, cockpit and
lane".) Severity: usability. Filed 2026-11-04 from the <host> reinstall (six failed `worktree` lane attempts).

**Observed.** The `tester-unified` lane user is uid 1003 (image `USER`, `/opt/tester-venv` and `<home>` owned by
it). On <host> the runner account and the cockpit `vscode` user were uid 1000, so a checkout had to belong to one of two
uids and each choice failed somewhere else:

- Checkout owned by 1000 (cockpit user): the lane container (1003) reaches Git through setuptools-scm during
  `pip install --editable assay` (and through Assay's own Git, which runs with `GIT_CONFIG_NOSYSTEM=1` and
  `GIT_CONFIG_GLOBAL=/dev/null`) and Git reports `dubious ownership`. Run-Gate printed only
  `run-gate: editable assay install failed`; the Git line is buried in pip's build log. RG-99's
  `safe.directory=*` environment injection cannot help: `vcs_versioning` removes every `GIT_*` variable except a short
  keep list from its Git environment (verified: a throwaway `XDG_CONFIG_HOME` global config does reach it, so the
  install step alone could be made to pass, but Assay's own run-time check still refuses by design: "Run assay as the
  repository owner or fix the tree's ownership/uid mapping").
- Checkout owned by 1003: the cockpit's `run-gate` host-side Git (`git_out`, hardened with `GIT_CONFIG_NOSYSTEM=1` and
  `GIT_CONFIG_GLOBAL=/dev/null`) ignores any `safe.directory` in the system or global config. Only a `GIT_CONFIG_COUNT`
  entry from the process environment survives (`host_git_environment` appends to it). The cockpit user also cannot
  create `<project>/.run-gate` or `.assay` in a 1003-owned tree, and the Assay CoW root must be owned by the lane uid
  (`MDT_COW_ROOT must be owned by the non-root caller uid 1003`), which a runner-owned `/srv/cow/mdt-cow` (0700) is not.

**Root cause.** A uid mismatch between the account that owns checkouts and the CoW root and the fixed lane uid. The estate
convention is that the host dev user is uid 1003 (the devcontainer's `updateRemoteUserUID` step maps `vscode` onto the
workspace owner); <host> provisioned `runner` as 1000 and its docker-run cockpit has no such step.

**Fix applied on <host> (no Run-Gate code change).** `runner` and the cockpit `vscode` user are uid/gid 1003; home, checkouts
and the CoW root are owned by it; the lane then passes with no `safe.directory`, ACLs or world-writable directories
(`worktree` lane PASS, see the <host> report). Provisioning now sets the runner uid from `RUNNER_UID` (default 1003) and the
cockpit start script remaps `vscode` to the runner uid.

**Expected (open part).** A preflight in `run-gate` that compares the owner uid of the judged tree (and of the
`MDT_COW_ROOT`) with the lane user's uid (`environments.*.user`, else the image user) and refuses with one actionable line
("checkout owned by uid 1000, lane runs as 1003: see CONSUMERS.md runner uid recipe") before the editable install, instead of
`editable assay install failed`. Optional: surface the Git error line when the editable install fails.

**IMPLEMENTED 2026-11-16 (pi-rg-wave2) — the preflight half; the optional Git-line surfacing stays open.**
`preflight_lane_uid_ownership` (`run_gate.py`) runs in `main()` immediately after RG-78's `preflight_assay_pins` and
BEFORE admission, the shared-infra lock and the runner, so it is reached on every ephemeral lane. `lane_container_uid`
reads the lane uid as a NUMBER: a declared `[environments.<n>] user`'s numeric head, else the selected image's own
`Config.User` from `docker image inspect --format {{.Config.User}}`. `path_owner_uid` stats the judged tree and, only when
the lane would actually use it (`[resources.cowtree] mode = "auto"` and `MDT_COW_ROOT` set), the CoW root. A disagreement
raises `GateNotRunError("environment-mismatch", ...)`: NOT_RUN 3, ONE line naming every disagreeing owner with its uid,
the uid the lane would run as and where that uid came from, and the CONSUMERS.md section. Both symptoms the entry
measured are quoted in that line as the thing the refusal replaces.

*Every clause is DERIVED.* An absent declared user, a non-numeric declared or image user, an image that is not
inspectable locally (needs a pull), a missing `docker` on PATH, an `OSError` from the probe, and a path whose owner cannot
be `lstat`ed all yield `(None, why)` and the check says nothing at all. That is deliberate and is the superset-refusal
lesson: an invented uid would either refuse a healthy estate (the refusal gets switched off, and then it protects
nothing) or certify a mismatch as agreement. `mode = "host"` and `mode = "exec"` lanes declare no lane user and are
untouched.

*Two `And->Or` survivors, closed by oracles (review round 2).* R2 on `5e73ea11d` reported the only two survivors in this
item's new code: `isinstance(declared, str) and declared` (2924) and the dispatch guard `if env and env.get("mode") ==
"ephemeral"` (19945).

- `isinstance(declared, str) and declared` -> `or`: the mutant lets a truthy NON-STRING user into `declared.split`
 (`AttributeError`) and treats `""` as a declared name (a false "names no numeric uid" refusal). `_validate_environment`
 already refuses a non-string `user`, so a PARSED config cannot carry one — but `lane_container_uid` is a READ that tests
 and callers may hand a raw environment table, so the code must not assume the schema held. Oracles
 `test_a_non_string_declared_user_falls_through_to_the_image[1003|1003.0|["1003"]|{"uid": 1003}]` (both faces: image answer
 is returned, no-image answer is the absent-image reason, never a raise) and
 `test_an_empty_declared_user_falls_through_to_the_image`. The rule is also stated at the condition so the next reader
 knows WHY it is written defensively.
- dispatch `and` -> `or`: the mutant returns the truthy ENVIRONMENT DICT itself, so every non-ephemeral mode that carries
 data (`exec`) asks a container-only preflight. Measured faces, one of which is silent by nature: an `exec` env witnesses
 it, `mode = "host"` (empty dict) does NOT (`{} or {}.get(...)` still evaluates the right operand and answers False), and
 `ephemeral` is the positive control; an ABSENT env cannot reach this line at all (an earlier `env.get` dereference ends
 the run as ERROR 2, pinned by its own oracle). `test_a_missing_or_non_ephemeral_environment_never_asks_the_preflight`
 spies on the CALL (the preflight's own `mode` guard would swallow a wrongly-issued call silently) and asserts 0 calls for
 host and exec, 1 for ephemeral. The guard therefore needs no unobservable `(env or {}).get(...)` spelling: plain
 `env and env.get(...)` is kept, and the reason it is mutation-observable in that form is written above it.
- Re-swept by hand while fixing: every condition line this branch adds — `usable_recorded_base`'s written-null dispatch
 and its schema clauses, every `lane_container_uid` face, every `preflight_lane_uid_ownership` clause, `path_owner_uid`'s
 `except OSError`, and the dispatch guard — 29 mutants in all, each with a named oracle. 28 die; the one survivor
 (`version > CIU_BASE_BRANCH_SCHEMA_VERSION` -> `>=`) is EQUIVALENT because the `==` branch above it absorbs the only
 differing value, and that is recorded rather than "fetched" by reshaping an unreachable clause. The table with the mutant
 and the killing test is in the wave report (`reports/pi-rg-wave2-REPORT.md` §9.3).

*A uid of 0 is never compared (review round 1).* A declared `user = "0"`, `"0:0"` or an `invoker` resolving to root and
an image whose `Config.User` is root all mean the container runs as container root, and in a CI-as-root or rootless-userns
lane uid 0 maps onto the HOST owner — so "the lane uid disagrees with the tree owner" is the normal shape there, not a
defect. The image branch always said so (RG-106); the first cut of this preflight compared a DECLARED root anyway and
would have refused a healthy deployment. Both sources now normalize 0 to "no fact".

*Oracles* (26, `TestRunGatesLaneUidOwnershipPreflight`): each derivation face; a mismatch naming the checkout; a CoW-root
mismatch naming ONLY the CoW root when the checkout agrees; `mode = "auto"` vs `off`; declared `"0"`/`"0:0"`/`"0:<gid>` and root-capable `invoker` lanes that are NOT refused (ending in a real lane start); and the `mode == "ephemeral"`
guard pinned BOTH ways — the same disagreeing uid facts under `mode = "host"` (no refusal) and under `mode = "ephemeral"`
(refusal), asserted at `main()` and again at the preflight's own entry point (a host run alone cannot catch a deleted
function-level guard, because a host environment yields no lane uid at all). Red-first: dropping the declared-root clause
fails 4 oracles; deleting the function-level `mode` guard fails the pair; replacing the `main()` call with `pass` makes the
end-to-end oracle fail (the lane runs and exits 0). All restored.

Spec: new `R-56` (SPEC.md §5) and Rev 24's log line. Docs: CONSUMERS.md's "Runner uid" section now states the refusal and
its silence conditions instead of listing the three symptoms as the outcome. Still open here: surfacing the Git line
inside `editable assay install failed`, and phase 1's `user = "owner"` (RG-151).

<!-- Id note (2026-11-04): RG-150 (lane user, checkout owner and cockpit user must be one uid) exists only on branch
     fix-<host>-gate-ownership-20261104. The ids below start at RG-151; the controller resolves ordering on merge. -->

## RG-151 — lanes run as the checkout owner: `user = "owner"`, generated passwd/group overlay, per-lane HOME (lane-uid phase 1)

**Status:** OPEN. Filed 2026-11-04. Supersedes RG-118 (RG-106 oracle 5). Keeps the RG-150 preflight as the safety net.

**Problem.** `tester-unified` bakes `tester:1003` and the tester environment runs as that uid. Every host must therefore use exactly uid
1003 for the checkout, the CoW root and the cockpit user, or lanes fail with an obscure git "dubious ownership" error (RG-150, assay
"editable install failed", NC-04, MDT-052). RG-106 added `user = "invoker" | "uid[:gid]"`, but "invoker" inside a cockpit is `vscode`,
which equals the owner only after a remap; the real requirement is "owner". cowtree also requires the CoW root owner to equal the caller
(`libraries/cowtree/src/cowtree/paths.py:89-90`), and assay replaces git's config and setuptools-scm strips `GIT_*`, so `safe.directory`
(RG-99) cannot help.

**Decision record (operator, 2026-11-04, binding).** Lanes run as the checkout owner with a generated read-only passwd/group overlay, a per-lane
HOME and a read-only tester venv. Four-phase rollout (this entry is phase 1; phases 2 to 4 are TB-13, B211/KI-114 and RG-153). RG-150's owner
preflight stays as a safety net. The baked uid 1003 rule retires at phase 4.

**Design (phase 1).**

- New `[environments.<n>] user = "owner"`: resolve the uid:gid by `stat` of the judged worktree root (the checkout root, not `.run-gate/`), pass it
  as `--user uid:gid`, and refuse uid 0 and a gid/uid that cannot be a lane user. "owner" is also the new documented value for
  `tester` once phase 4 flips the default (RG-153).
- Generated overlay: read the image's `/etc/passwd` and `/etc/group` once per image id (cached under the lane-independent run-gate state
  directory), append one line for the resolved uid (`lane:x:<uid>:<gid>::<home>:/bin/bash`, group `lane`) unless the image already has
  that uid, write both files read-only to the lane directory and bind-mount them `:ro` over `/etc/passwd` and `/etc/group`.
  No nss_wrapper and no LD_PRELOAD (static and Go binaries would escape it).
- Per-lane HOME: a writable directory in the lane scratch area, plus `XDG_CACHE_HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `TMPDIR` under it;
  `HOME=<home>` inside. It is removed with the lane directory (the lane's CoW clones, if any, are the user's responsibility as today).
- Fold RG-118 in: refuse a resolved uid with no passwd entry when no overlay applies (so "invoker"/"uid" environments keep the old guard).
- RG-150 owner preflight: before the lane starts, refuse with ONE line naming the three owners when the worktree owner, the CoW root owner
  and the effective lane uid differ, so the old failure class never surfaces as three unrelated errors.
- `RUN_GATE_*` lane environment gains `RUN_GATE_LANE_UID/GID/HOME` so gate scripts and assay can use them (documented once in
  `tester-unified/docs/CONSUMERS.md`, TB-13).
- Docker-using lanes still add the socket gid, derived by `stat` of the socket the lane mounts (RG-152), never a configured number.

**Acceptance criteria.**

- `user = "owner"` resolves uid:gid from a temp checkout owned by a non-1003 uid; passes `--user`; refuses root.
- The overlay contains exactly the image's entries plus one line; `getpwuid`, `getpass.getuser`, `git`, `ssh` and `whoami` work inside a
  lane whose uid is absent from the image (live tester lane).
- Mount flags are `ro`; the lane cannot modify `/etc/passwd`.
- The RG-150 preflight reproduces its single-line refusal when the CoW root owner differs.
- **Non-mdt path (operator criterion, 2026-11-04).** A test shows that on a plain Debian host or a non-mdt devcontainer, where the user's uid is
  whatever the OS gave (for example 1000) and there is no cockpit remap, `user = "owner"` runs the lane with that uid and nothing consults
  or requires `mdt-docker`, `/etc/mdt` or any mdt group; docker-socket lanes use the gid of the socket actually mounted.

**Test plan.** Resolver and overlay unit tests with fake `stat` and a fixture passwd; command-construction tests (`--user`, ro binds, HOME);
one tester-lane smoke on the real image; regression tests for RG-106's `invoker` and `uid:gid` forms and RG-118's refusal.

**Dependencies and order.** First package of the lane-uid rollout (RG-151, then TB-13, then B211 and KI-114 in parallel, then RG-153).
Independent of RG-152. After branch fix-<host>-gate-ownership merges (RG-150).

## RG-152 — observer and Docker GID sources follow the host launcher contract; level groups stay distinct

**Status:** PARTLY SUPERSEDED by RG-243 (2026-11-06), amended 2026-11-07. The current source order is the explicit `RUN_GATE_HOST_DOCKER_GID` override, then `MDT_HOST_DOCKER_GID` from the host launcher. RG-243's Docker API socket-owner fallback is dropped: the API socket's GID describes access to that socket and can differ from the host Docker group when a proxy or relay owns it. If neither variable is set, Run-Gate refuses and names both; it does not inspect the Docker socket node. Therefore the old Docker-socket-node checks are moot and removed. The new preflight still rejects control and observer socket GIDs equal to Docker, rejects a control socket in group 0, and requires the observer GID to differ from both Docker and control. Obsolete here: the `/run/cgprofile` directory-GID clauses (level directories are root-owned in the new layout) and the `docker exec` carrier fallback (removed by RG-156). Remaining open scope: non-mdt, no-cgprofile acceptance and broader table coverage beyond RG-243.

**Original status:** OPEN. Filed 2026-11-04.

**Problem (original filing).** `run_gate.py` asserted observer separation using socket and directory GIDs, while `ctl.sock` access depended on the cockpit's inherited `docker` GID. The original proposal addressed proxy sockets by statting the socket node; the 2026-11-07 amendment instead uses the launcher's host Docker GID as the authority.

**Decision record (operator, 2026-11-04; amended 2026-11-07).** Original decision: derive GIDs from socket nodes, never group names. Current decision: consumers receive the host Docker GID as numeric `MDT_HOST_DOCKER_GID`; Run-Gate retains `RUN_GATE_HOST_DOCKER_GID` as an explicit override. Neither group databases nor the Docker API socket owner are authoritative. This keeps non-mdt use while avoiding a proxy socket's unrelated GID.

**Design.**

- Current source order: `RUN_GATE_HOST_DOCKER_GID`, then `MDT_HOST_DOCKER_GID`; both are positive decimal values. If neither exists or the selected value is malformed, refuse by name. Do not stat or otherwise inspect the Docker API socket: its GID may be assigned by a proxy and is not the host Docker group fact.
- The observer assertion is: observer gid differs from the launcher-provided Docker GID AND from the control socket GID. Level-directory GIDs are irrelevant to socket access. On a host without cgprofile the existing infrastructure refusal stays.
- Control access: require a non-root control-socket GID distinct from Docker, then require the caller's supplementary groups to include the control GID unless its UID is 0. On `EACCES` or missing membership, name `cgprofile-control` and the devcontainer `--group-add` remedy. The `docker exec` carrier remains removed by RG-156.
- Forwarding to lanes: only the observer gid is added as a supplementary group, never the socket group (unchanged).

**Acceptance criteria.**

- Table tests over Docker, control, observer, process UID and supplementary-group cases: Docker collisions and repeated level GIDs refuse; UID 0 and a caller with the control GID pass.
- No reference to `DOCKER_GID`, `getgrnam("docker")` or the name `mdt-docker` in `run_gate.py` outside docs/tests.
- **Non-mdt path.** A test with the host launcher-provided numeric GID and no `/run/cgprofile` shows Docker use works and cgprofile features report "observer unavailable" cleanly; no mdt group name or Docker API socket stat is required.

**Test plan.** Unit tests with temp sockets and directories chowned to test gids where permitted, otherwise injected `stat` results.

**Dependencies and order.** After CP-43 (the model) and with or after MDT-053. Assay B212 mirrors this in its launchers.

## RG-153 — `owner` becomes the default lane user for the tester environment; retire the baked uid 1003 rule (lane-uid phase 4)

**Status:** BLOCKED on RG-151, TB-13 and B211/KI-114. Filed 2026-11-04.

**Decision record (operator, 2026-11-04).** After phases 1 to 3 the default flips and the "everything is uid 1003" host rule retires.

**Design.** The shipped `tester` environment default (`run-gate.root.toml`, project templates, docs) becomes `user = "owner"`;
the `== 1003` assertions in `tester-unified/run:259,305` and `assay/tools/self-qualification-container.sh:601` become `== owner`
(owned by TB-13 and B211); NC-04 and MDT-052 are relaxed through MDT-059 ("any uid, as long as checkout, CoW root and cockpit share it").
The RG-150 preflight stays. Docs: one CONSUMERS statement of the lane user contract.

**Acceptance.** The registered gate of run-gate, assay, cmru and one third project passes with a non-1003 owner uid on a scratch host;
a test pins that no committed default names 1003.

**Dependencies and order.** Last package of the rollout; then MDT-059.

<!-- Id note (2026-11-04, ops-dstdns-r2 session): the ids below start at RG-154, one past the highest id on main (RG-153); other branches
     carry RG-150 to RG-153 as well. The controller resolves ordering on merge. -->

## RG-154 — `--jobs N>1` / `--jobs auto` are refused for every external consumer that pins an Assay zipapp: the R2 capacity probe imports `cowtree` from the lane interpreter, not from the pinned artifact

**Status:** FIXED 2026-11-04 (fix-rg-154-20261104; oracles (a) and (b) are tests, (c) needs a live dstdns re-run). Filed 2026-11-04. Severity: Major for external consumers (dstdns), none for vbpub's internal source-backed lanes. Found by the first dstdns native R2 pilot ([DSTDNS-R2-PILOT-2026-11-04.md](../docs/design/dstdns/R2-PILOT-2026-11-04.md)).

**Observed.** dstdns declares `command = ["python3", "tools/assay/assay-11.0.0.pyz"]` and runs lanes in its own `dstdns/test-runner` image on a host whose
`/srv/cow/mdt-cow` is btrfs with `cheap_clone=True`. `run-gate inf_events_obs_r2 --jobs 3` ends with
`--jobs 3 requires a cheap-clone workspace; Assay could not confirm the supported btrfs CoW backend`. The cause is `r2_capacity_probe`
(`run_gate.py`, `_R2_CAPACITY_PROBE_CODE`): for an `assay_command` whose first token is a Python interpreter it runs `python3 -I -c '<probe>'`, and the
probe starts with `import cowtree`. `-I` ignores `PYTHONPATH`, the pyz is not on `sys.path`, and the image has no `cowtree`, so the probe reports
`cheap_clone_reason = cowtree-probe-ModuleNotFoundError` and `select_r2_jobs` fails. The same pyz bundles `cowtree/` (11 files), so the run itself would work;
only the pre-flight cannot see it. (A first workaround attempt that copied the module into the image with mode 0600 gave `cowtree-probe-PermissionError`
for the lane uid; the refusal text hides the probe's `cheap_clone_reason` in both cases.)

**Workaround used.** A derived image `dstdns/test-runner` plus `COPY cowtree` (extracted from the pinned pyz) into site-packages, `chmod a+rX`.

**Required.** (1) The probe must use the same artifact as the run: for a pyz `assay_command`, ask the pinned artifact (a small `assay` subcommand or
`python3 pyz -c`-style entry) or insert the pyz on `sys.path` without `-I`. (2) The refusal message must include `cheap_clone_reason` (`cowtree-probe-<Exc>`,
`cow-root-unset`, `cowtree-no-area`, `assay-requires-btrfs`) so the three causes are distinguishable. (3) CONSUMERS gets one paragraph: what an external image needs for
`--jobs N>1`, and that `jobs_max` must be at least N in `assay.toml` (`jobs` is only an alias).

**Oracles.** (a) A fake external pyz bundling a stub `cowtree` and an image without `cowtree` yields `cheap_clone=True` in the probe. (b) Each `cheap_clone_reason`
value appears in the refusal text in a table test. (c) The dstdns pilot lane runs `--jobs 3` in the unmodified `dstdns/test-runner` image.

## RG-155 — the lane header prints `budget 300m (hard limit)` while an Assay lane's own `budget` in `assay.toml` ends each attempt (LANE_TIMEOUT)

**Status:** PARTIAL 2026-11-04 (fix-rg-154-20261104; RG-308a, P-core-RG307): header and exec/bare paths print the Assay lane budget with its source and warn when the run-gate wrapper budget is below `inner + 5m` (the R-59 margin; `outer < inner` gets the stronger wording). The warning against the plan's estimated wall time is OPEN (needs `assay plan --json`, assay B213). Filed 2026-11-04. Severity: Minor.

**Observed.** `inf_events_obs_r2` declares `budget = "3m"` in dstdns's `assay.toml` and its plan estimates 2880 s serial. Run-Gate printed
`run-gate: budget 300m (hard limit; clock starts after admission and lock waits)` (its own wrapper limit) and the first attempt ended
`BUDGET_EXCEEDED/LANE_TIMEOUT (exit 4)` after about 3 minutes with 7 of 32 candidates done; five or six resumed attempts were needed, each paying about 40 s for the
baseline and snapshot again. Resuming is the designed path and the supervisor handled it, but nothing in the header, the dry run or `doctor` showed the effective bound.

**Required.** Print the effective bound and its source (`assay.toml lane budget 3m` versus `run-gate.toml 300m`) in the header and in `--dry-run`, and WARN when the
Assay lane `budget` is below the plan's estimated wall time (data from `assay plan --json`, see assay B213).

**Oracle.** A dry run on a lane whose Assay budget is below the plan estimate prints the warning and both budgets.

## RG-102 amendment (2026-11-04, evidence from the dstdns pilot)

A pure-pytest native R2 lane (no PG/Redis) runs today on a raw `mode = "ephemeral"` environment built from the consumer's own test image, with
`user = "invoker"`, `resource_observer = "cgprofile"`, `memory`/`pids` ceilings and the released Assay 11.0.0 zipapp: 32 of 32 candidates judged,
identical buckets twice (<host> and <host>). So `ciu run` (CIU-141) is required only for lanes that must attach to a CIU-rendered network, secrets or services;
it is not on the critical path for the 80 dstdns R2 lanes whose tests use mocks (`MOCK_MODE=true`). Lanes that import `tests/pipeline` or live fixtures must be checked per lane.

## RG-156 — run-gate talks to the cgprofile daemon over the control socket only; the `docker exec` carrier and its transport setting are removed

**Status:** FIXED 2026-11-04 (c14b897f9, renumbered from RG-154 on merge with main). Package 4 of the cgprofile 2.0 plan
(`CGPCTL-PLAN-2026-11-04.md` §2 and §4.2). BREAKING for run-gate (a user-visible setting is removed).

**Problem.** `ProfilerClient` had two carriers: the control socket and `docker exec cgprofile-host-daemon cgprofile ctl ...`,
chosen by `[profile] transport = auto|exec|socket` (and `RUN_GATE_PROFILE_TRANSPORT`), plus `[profile] daemon` (the
container name) and a `docker ps` check in `doctor`. cgprofile 2.0 retires the daemon container and the `cgprofile` command,
so the exec carrier has no target.

**Change.** Socket only, no aliases. Removed: `ProfilerClient._exec_ctl`, the `auto` probe, the exec watch reader, the
`daemon` and `transport` keys, `PROFILE_DAEMON_DEFAULT`, `PROFILE_TRANSPORTS`, `RUN_GATE_PROFILE_TRANSPORT`, the
`daemon_not_running_reason`/`daemon_broken_reason` docker-stderr classifiers, the `docker ps` doctor check, the `report`
wire verb, and the `profile_daemon`/`profile_transport` inflight fields (`profile_ref` carries `socket_path`). Each removed
key or variable is refused by name at exit 2. **Historical socket default,
superseded by RG-243 (2026-11-07):** `[profile] socket_path` formerly defaulted
to `/run/cgprofile/ctl.sock`; the current default is
`/run/cgprofile/control/cgprofile.sock`. `resource_observer_version_preflight`
now uses the configured path rather than a second default. When the socket is
unreachable run-gate degrades as for an absent profiler and the one warning names the CP-31 cause tag
(`socket-not-mounted`, `socket-missing`, `daemon-refusing`, `socket-permission`), classified client-side from errno and the
socket directory because the socket carries no tag when nobody answers.

**Compatibility.** Works against the 1.x daemon unchanged: `version`, `host`, `status`, `start`, `stop` and `watch` are the
only operations run-gate sends and their socket protocol is untouched (contract 1). Docs updated: README, SPEC R-43h/R-43j,
CONSUMERS, LANE-AUTHORING, `RG55-INTERFACE-CONTRACT.md` and its byte-identical mirror in `scripts/cgroup-profiler/docs`.
Tests use an in-process fake socket daemon (`set_cgprofile_plan`); the docker shim no longer answers `cgprofile ctl`.

**Release impact.** Conventional-commit `feat(run-gate)!:` takes run-gate from 24.4.0 to 25.0.0 at the next release.

## RG-157 — run-gate-project's own `assay-r1`/`assay-r2` lanes fail R0 in the lane container: the test command's TMPDIR never arrives, so in-process `doctor` tests fail their mountinfo check

**Status:** FIXED 2026-11-05 (fix-r2-lanes-20261105); live R0/R1 re-run recorded in [fix-r2-lanes-REPORT.md](docs/evidence/fix-r2-lanes-REPORT.md). Found by the host-compute R2 session
(`test_one_stale_lock_is_reported_with_the_singular_noun` -> `run-gate doctor: [FAIL] mountinfo: could not derive a physical host path for <pytest-temp>/...`).

**Cause.** After RG-98 run-gate exports the state-root path to the Assay judge as `RUN_GATE_TMPDIR` only when the state root is inside the judged
worktree (the default `<checkout>/.run-gate`); `TMPDIR` is exported only for an external root. `assay.toml` still forwarded `TMPDIR` by `env_passthrough`,
which therefore carried nothing, and pytest's `tmp_path` fell back to the container's `/tmp` overlay. Inside the lane `/.dockerenv` exists, so `doctor`
(correctly) refuses a repo that is not on a bind mount. The product behaviour is right; the consumer config was stale. Every in-process `doctor` test is
affected, `-x` only shows the first.

**Fix.** Both lanes drop `TMPDIR` from `env_passthrough` and declare `[lanes.<n>.infrastructure] TMPDIR = "required-env:RUN_GATE_TMPDIR"` (Assay refuses the same
name in both places). Oracle: `TestShippedGateFullDeclaration::test_assay_test_commands_use_the_tester_unified_python` pins the mapping and the absence of the
dead passthrough; the live oracle is the `assay-r1` lane passing R0 in the lane container.

## RG-158 — `test_capacity_probe_resolves_cowtree_from_the_pinned_pyz` assumes the interpreter has no `cowtree`: in the lane image (cowtree installed) the "without the artifact" half gets `RootInvalid`

**Status:** FIXED 2026-11-05 (fix-r2-lanes-20261105). Found by the first full `assay-r1` run of run-gate-project (R0: expected `cowtree-probe-ModuleNotFoundError`,
got `cowtree-probe-RootInvalid`).

**Cause.** The RG-154 oracle's second half ran the probe with `sys.executable` and expected `ModuleNotFoundError`. That holds only where `cowtree` is not
importable; in `tester-unified` it is, so the real `detect()` rejects the fixture `MDT_COW_ROOT` instead. Product code (probe) is correct; the fixture
leaked the image into the oracle.

**Fix.** The second half now probes through a wrapper `python` that execs the test interpreter with `-S` (no site-packages), so the result is
`cowtree-probe-ModuleNotFoundError` in every image. Verified in the host venv and by the lane run.

## RG-159 — `TestHistoryStoreReadableByTheReleasedReader` requires the `run-gate-v24.3.0` git tag, absent from Assay's tagless snapshot

**Status:** FIXED 2026-11-05 (fix-r2-lanes-20261105).

**Cause.** The released reader's source was read with `git show run-gate-v24.3.0:...`; the `assay-r1`/`assay-r2` lane judges a snapshot without tags, so the
test failed in the lane (`invalid object name`).

**Fix.** The test lists the `run-gate-v24.*` tags that exist, takes the oldest at or above 24.3.0 (24.3.0 itself where present), and skips with an explicit
reason only when the checkout carries no `run-gate-v*` tag at all (the tagless snapshot): there is no hermetic route to a released reader without a tag, and
vendoring a copy of the released source would drift. A checkout with tags but no usable 24.x tag fails. The skip is the third, documented structural exception in
`tests/_testdeps.py` (`test_no_test_bypasses_the_policy` now pins three markers). Developer clones and the normal `cmru` gate still run the test.

## RG-160 — two intermittent, lane-only R0 failures in the `assay-r1`/`assay-r2` lane container that do not reproduce by hand: `test_clean_session_passes` (inner pytest hangs to the 120 s timeout) and `test_reattach_adopts_recorded_session_stop_called_with_it` (`ctl stop` answered an unparsable response)

**Status:** OPEN (watch), 2026-11-05 (fix-r2-lanes-20261105). Four full `assay-r1` runs on this worktree: run 1 failed `test_clean_session_passes` (+ RG-157/158/159 items), runs 2 and 3 failed
only the reattach test, run 4 PASSED R0 and R1 (2875 passed). `test_clean_session_passes` then passed in every later run, in a narrowed lane (single file, and the seven files before
`test_run_gate`) and by hand; the reattach test passes by hand in a `tester-unified` container, alone and with the whole class, and in a full host run of `tests/test_run_gate.py`.

**What is known.** The reattach test's fake cgprofile daemon (`_FakeCgprofileDaemon`) answered `ctl stop` with an empty or truncated body in the failing runs; no cause was found
without evidence of the bytes. **Diagnostic landed:** the `unparsable response` profiling warning now names the response length and its first 60 characters, so the next occurrence names
the cause. No product defect is claimed. **Next step:** when either test fails again in a lane, read the warning (reattach) or add `faulthandler`/`py-spy` output to the inner session
(clean-session) before changing code; treat a differing result between runs under load as inconclusive.

## RG-163 — no lane key for the container's shm/tmpfs size, which Assay's `isolation.materialize = "tmpfs-worker"` (B223) needs

**Status:** OPEN, 2026-11-05 (filed from assay-tmpfs-20261105). The lane container is started with `--memory`, `--cpus`, `--pids-limit` and mounts but no `--shm-size` / `--tmpfs`, so `/dev/shm` is Docker's default 64 MiB, below one worker tree (about 175 MB for a 7.6k-file repository). Assay falls back to clone materialization with one stderr advisory when the directory is too small, so nothing fails, but the option has no effect. **Fix shape:** an optional `resources.shm_size` (and/or `resources.tmpfs = ["/path:size"]`) lane key passed as `--shm-size` / `--tmpfs ...:rw,exec,size=N`, validated against `resources.memory` (tmpfs pages are charged to the container). Until then a measuring run can pass the flag through a wrapper.

**Measured follow-up (2026-11-12).** The ciu tmpfs-worker comparison was not
run. Phase timings bound `materialize` + `integrity` + `teardown` at about
0.25 s of the 118.6 s candidate (0.2%); this is an upper bound, not a measured
saving, and tmpfs-worker would replace only part of those phases. Strict
`io_sync` was measured at 8.4% slower sweep wall than relaxed. Ciu and pwmcp
already use CoW with relaxed sync, so neither tmpfs nor strict sync is a
current throughput win. Keep the feature measurable without claiming a gain.

**A/B contract.** Add a documented, repeatable comparison using the same
commit, image, lane, worker count, and candidate IDs, changing one variable
per pair: default versus tmpfs, relaxed versus strict `io_sync`, or CoW versus
the supported non-CoW mode. Use declared Run-Gate resource/config controls;
do not commit a host-local copy of a lane file. The CIU contract test
`ciu/tests/tests/test_ciu_documentation_contract.py::test_assay_lane_declares_the_complete_rigor_ladder`
fails when the checked-in lane is replaced with a local copy that drops its
observer or liveness declaration; keep that integrity check in the A/B setup.

**Close when.** `resources.shm_size` and optional `resources.tmpfs` are
validated and mapped to the exact Docker arguments, including on
`resource_observer = "cgprofile"` lanes; tests cover memory accounting,
observer-lane acceptance, and invalid sizes. The documented A/B procedure
holds the run identity constant, changes one supported knob, reports verdicts
and time/resource measures, and forbids host-local lane copies. The registered
Run-Gate suite passes.

## RG-161 — `run-gate --list --json`: lane inventory with derived rigor (rigor-evidence package RG-d)

**Status: FIXED on branch rigor-rgd-20261105 (2026-11-05); not on main, not released.** Design authority: the rigor-evidence memo amendment 2 and row RG-d (release program [RIGOR-EVIDENCE-DESIGN-MEMO-2026-11-05.md](../libraries/rigor-record/docs/DESIGN-MEMO-2026-11-05.md)). SPEC R-55, `README.md`, `CONSUMERS.md`, tests `TestListJsonDerivedRigor` in `tests/test_run_gate.py`. The three-column `--list` is untouched (R-01); `--json` with any other verb is still refused.

**Decisions the memo left open (review these).** (1) A sequence's own `rigor` is `["R0"]` and its `members` are its direct members; the members' levels sit on their own rows (the memo says "R0 for every member of a sequence lane": every row holds R0, assay rows hold what the judge declares). (2) `rigor` is the judge's DECLARED list; `rigor_reachable` is also passed through. A level is a claim only once a verdict proves it (assay `claims`). (3) A probe that fails gives `rigor: null` plus `rigor_reason`, not a refusal of the whole listing, so a consumer can still read command and sequence rows; the consumer decides. (4) `--list --json` resolves an `[assay.import]` (plain `--list` still never probes). (5) New schema id `run-gate-list/1`, owned by run-gate (SPEC R-55); the ciu v8 S16.9.2 port is CIU-V8-RIGOR.

**Open.** Command lanes whose argv runs `assay run` (most estate R1/R3 lanes) stay `declared-not-judged` until adopters move them to `kind = "assay"`; that is an adoption task per project, not a run-gate change.

## RG-162 — load-sensitive flaky selftest tests: `test_lock_wait_does_not_consume_lane_budget` (1 s budget timing) and `test_reattach_adopts_recorded_session_stop_called_with_it` (`profiling: cgprofile ctl stop produced an unparsable response`)

**Status:** FIXED 2026-11-05 (rigor-rgd-20261105); test-only change, no product defect. Related to RG-160 (same reattach test; its cause is this one).

**Root cause (reproduced, instrumented).** `_FakeCgprofileDaemon.close()` closed the listener while its accept thread was blocked in `accept()`; that does not wake the thread, and the freed fd number is
reused by the next test's listener. The stale thread then accepted the NEXT test's connections and answered them from its own deleted plan directory (no plan file: close with 0 bytes), and the new daemon never
saw the request (instrumentation showed a `stop` for the reattach test answered by the `test_wrong_contract_...` daemon's plan path). It also explains the doctor test (`[OK] profiler daemon` missing) and
`basic`-instead-of-`daemon` failures in sibling tests. **Fix:** the accept loop polls with a 50 ms timeout and `close()` sets a stop event and joins the thread before releasing the fd. Assertions untouched.
**Lock-wait test:** same oracle (lock wait alone exceeds the lane budget, lane still PASSes) with a 2 s budget, 0.5 s command and 2.2 s lock hold, so the command has 1.5 s headroom instead of 0.25 s.
**Proof.** Before: the seven fake-daemon classes failed 1 to 2 tests in about 1 of 3 runs under 4 nice spinners. After: 25 consecutive such runs, 0 failures; each of the reattach, doctor-pressure and lock-wait tests run 20x alone, 0 failures.
The remote `TestHistoryStoreReadableByTheReleasedReader` failure was the thin-bundle tag gap, fixed in remote-gate (branch remote-gate-20261105).

**Evidence.** Three local `run-gate selftest` runs on the rgd branch each failed exactly one test of ~2886, and the failing test differed between runs, with no relation to the change under test:
`TestRG78ClosedExitTable.test_lock_wait_does_not_consume_lane_budget` (its 1-second lane budget is exceeded by scheduler delay under host load) and
`TestReattachProfilingWiring.test_reattach_adopts_recorded_session_stop_called_with_it` (fails with `profiling: cgprofile ctl stop produced an unparsable response` under load).

**Next step.** Make the lock-wait test's budget independent of wall-clock jitter (inject the clock or widen the budget relative to the measured wait) and, for the reattach test, read the length/prefix now named in the
warning (RG-160 diagnostic) before changing code. Until then a differing single-test failure under load is inconclusive, not a PASS.

**Update 2026-11-05 (remote runs on <host> and <host>, quiet hosts, PSI cpu under 3).** Run 1 (<host>) failed the reattach test with `0 bytes, starts ''`: the fake daemon closed without a body, so this is a
race or plan-file gap in `_FakeCgprofileDaemon`, not load. Run 2 (<host>) did not hit it but failed a doctor test (`'[OK] profiler daemon'` missing from the doctor output), another intermittent failure of the same family.
Both runs also failed `TestHistoryStoreReadableByTheReleasedReader` deterministically: the remote-gate checkout is built from a thin git bundle and carries only a few `run-gate-v25.*` tags, so RG-159's
"tags present but no `run-gate-v24.>=3` tag" assertion fires. Remote `selftest` can therefore never be clean until remote-gate syncs all `run-gate-v*` tags (or the test skips on a tag-incomplete checkout).

## RG-164 — `run_gate_profile` pytest plugin raised INTERNALERROR (unknown hook `pytest_xdist_node_collection_finished`) in any pytest without xdist (tnt 0.3.0 release gate)

**Status:** FIXED 2026-11-05 (fix-tnt-gate-20261105).

**Cause.** RG-146 (7273126b6) added the `pytest11` entry-point plugin `run_gate_profile`, loaded into every pytest in the tester venv. Its `pytest_xdist_node_collection_finished` hook has its hookspec only from pytest-xdist; tnt's lanes run `-p no:xdist`, so pluggy's `check_pending` raised `PluginValidationError` during collection (deterministic, not load-related).

**Fix.** `@pytest.hookimpl(optionalhook=True)` on the hook; regression test registers the module in a real pytest config with `-p no:xdist` and runs `check_pending`. Any lane using `-p no:xdist` or a venv without xdist was affected (every consumer on the venv with the RG-146 wheel).

## RG-165 — docs: the exec-mode container-name derivation rule is only in the source

**Status:** FIXED on branch `rg-docs-20261105` (CONSUMERS.md "Container-name derivation rule (RG-165)" incl. environment name = ciu service name and a multi-runner recipe; DESIGN-GUIDE cross-reference; the missing-config refusal now also names declared `mode = "ephemeral"` environments, seam proposal (a); a `command-exit-map` ERROR verdict line echoes `last_output`, seam proposal (b); tests in `tests/test_run_gate.py::TestExecMode`); severity: docs (found adopting run-gate in netcup-api-filter, `netcup-api-filter@38f8731`). `CONSUMERS.md` shows only a declared `container_name` (and prose about a "ciu-derived" name). The rule, `<deploy.project_name>-<deploy.environment_tag>-<environment name>` read from the judged worktree's rendered `ciu.global.toml` (fallback: `network_name` minus `-network`, then `<prefix>-<env>`), lives only in `run_gate.py`. Wanted: state the rule in the exec-mode section, including that the ENVIRONMENT NAME is the service name, so a project with several runners (one per Python version) names its ciu services and environments consistently; add it to the per-project-type recipe for "app estate with its own runner".

## RG-166 — docs: a plain `git worktree add` checkout cannot run exec lanes; the refusal's remedy does not say so

**Status:** FIXED on branch `rg-docs-20261105` (the refusal now says the file exists only in a ciu-managed worktree, `ciu worktree create|adopt`, or the main checkout, and that a plain `git worktree add` checkout cannot run exec lanes; same in CONSUMERS.md and DESIGN-GUIDE; test asserts it); severity: docs. In a worktree made with plain `git worktree add`, `run-gate <lane> --dry-run` refuses: "needs a declared container_name or this worktree's rendered .../ciu.global.toml ... run 'ciu up --dir <test-runner stack> --deploy --healthcheck'". Neither the refusal nor `CONSUMERS.md` says that the file only exists for a ciu-managed worktree (`ciu worktree create` or `adopt`) or the main checkout, so the remedy cannot succeed on a plain worktree. Wanted: name `ciu worktree create|adopt` as the prerequisite in the refusal and in the "Worktree config and runner follow the JUDGED TREE" section.

## RG-167 — an exec lane that declares `resources.memory` dies in the placement handshake when the runner prints to stdout from `LD_PRELOAD` (`[ksm-optin] KSM enabled ...`)

**Status:** FIXED on branch `rg-167-168-20261105`: `wait_for_placement_barrier` ignores complete non-marker lines (bounded 64 KiB), accepts only the exact marker with the placement nonce, still refuses a wrong-nonce marker and a missing marker (EOF error quotes the last ignored lines). Root cause detail: the ciu shim already writes to stderr (`ciu/src/ciu/data/ksm-optin.c`, fd 2), but the barrier's `docker exec` is spawned with `stderr=STDOUT`, so the shim's line merged into the handshake stream; no shim change or image rebuild is needed. Tests: `test_unrelated_stdout_before_marker_is_ignored`, `test_marker_for_a_different_nonce_is_never_ignored`, `test_missing_marker_after_noise_is_still_an_error`, `test_endless_noise_before_marker_is_bounded`, `test_invalid_ready_marker_aborts_exec_wrapper`. Original report: severity: major (any ciu-governed runner with `ksm_optin` cannot use placed lanes). Found in netcup-api-filter (`netcup-api-filter@3786024`, run-gate 25.1.1): lane verdict `ERROR; reason placement wrapper emitted an invalid readiness marker: [ksm-optin] KSM enabled (PR_SET_MEMORY_MERGE=1)`. ciu's governance overlay preloads `tooling/ksm-optin/ksm-optin.so` into every process of the runner; each process, including the placement wrapper's helper, prints that line on stdout before the wrapper prints its marker. Workaround used: do not declare `resources.memory` (lane runs unplaced). Wanted: the handshake reads the marker as a line it recognises (prefix/regex on its own token) and ignores unrelated stdout lines, or documents that stdout must be clean; ksm-optin should write to stderr or be silent unless asked.

**Follow-up (RG-273 fix round 3).** CIU's canonical KSM shim is now silent by default on stdout and stderr; the updated tester-base image must be rebuilt and redeployed for its processes to receive the change.

## RG-168 — the cockpit's `MDT_COW_ROOT` is forwarded into an exec container that does not mount it, and assay then refuses the lane (`EXEC_FAILED: copy-on-write workspace failed: MDT_COW_ROOT does not exist`)

**Status:** FIXED on branch `rg-167-168-20261105`: exec lanes (lane run and assay probes) forward `COWTREE_MODE=auto` + `MDT_COW_ROOT` only when `docker inspect` of the runner lists a mount destination equal to or above the path (lazy lookup, only when a root is set); otherwise both are dropped and the plan line reads `resource env (forwarded: ..., not forwarded (no mount): COWTREE_MODE, MDT_COW_ROOT)`; an inspect failure is an infra error. CONSUMERS.md "Copy-on-write root in an exec runner (RG-168)". Tests: `test_exec_cow_root_forwarded_only_when_container_mounts_it`, `test_exec_mount_lookup_is_lazy_and_callable`, `test_resource_env_log_names_the_unmounted_cow_root`, `test_container_mount_destinations_reads_docker_inspect`, `test_container_mount_destinations_inspect_failure_is_infra`. Original report: severity: minor/major (first R1 lane of a new consumer fails with a misleading cause). Found in netcup-api-filter (`netcup-api-filter@3786024`). run-gate prints `resource env (forwarded: COWTREE_MODE, MDT_COW_ROOT, RUN_GATE_IO_SYNC)` and passes the host path into the runner; assay validates it inside the container, where it does not exist, and refuses ("assay does not silently change to a weaker storage path"). Workaround: per-lane `resources = { cowtree = { mode = "off" } }`. Wanted: forward `MDT_COW_ROOT` only when the same path is a mount of the target container (or say in the plan line that it is not), and document in CONSUMERS that a runner without the CoW mount needs `cowtree.mode = "off"` per lane (an environment accepts only `resources.cpus`).

## RG-169 — R2 mutation survivors in `lane_rigor_facts` / `cmd_list_json` (run-gate 25.1.1, checkout `b0a3a0aab`): `if env and not docker` And->Or, and `sort_keys=True` / `flush=True` True->False

**Status:** FIXED on branch `rg-survivors-20261105` (test-only; no product defect): the `--list --json` path had no test that a host-mode environment is probed without docker, that a container environment is probed when docker is present, nor that the listing is key-sorted and flushed. Tests: `TestListJsonDerivedRigor::test_a_host_environment_is_asked_even_without_docker`, `::test_a_container_environment_is_asked_when_docker_is_present`, `::test_list_json_is_key_sorted_and_flushed`; each verified to fail with its mutation applied by hand.

## RG-242 — lane container names do not say which repo/project is under test (`run-gate-<40-hex>-assay-r2-s4-<pid>-<epoch>`), and nothing machine-readable identifies a lane container

**Status:** FIXED on branch `rg-container-names-20261105` (operator directive 2026-11-05; needs independent review before merge); severity: operability. A release/throwaway checkout is a directory named by commit, so `run-gate-<repo.name>-<lane>-<pid>-<epoch>` read as `run-gate-<sha>-...`; a person looking at `docker ps` could not tell the project, and tools (cancel recipes, remote-gate cleanup, campaign scripts) had to parse the name by prefix. Now `<repo>-run-gate-<project>-<lane>-<sha8>-<yymmdd-HHMM>-<ns9>` plus labels `run-gate.{repo,project,lane,commit,started,name-schema}` (+ `run-gate.job`/`run-gate.campaign` from `RUN_GATE_JOB`/`RUN_GATE_CAMPAIGN` when set). Consumers filter by label and keep the legacy `^run-gate-` match for containers started before the change. Tests: `tests/test_container_names.py`, `tests/test_run_gate.py::...test_command_lane_full_docker_argv`, `scripts/netcup/tests/test_remote_gate.py::test_job_cleanup_finds_label_and_legacy_names_once`.

## RG-243 — Run-Gate's cgprofile preflight and defaults need the per-level host socket layout

**Status:** FIXED on branch `sockets-rg-20261105`, amended 2026-11-07 for the no-docker-groups ruling; its default endpoint and in-lane target behavior were superseded by WP-E3 / RG-244 on 2026-11-07. Severity: major (phase-1 clients require the host socket cutover).

At the time of this entry, Run-Gate used the per-level control and observer layout described above. WP-E3 / RG-244 records the current endpoint contract: the host process environment supplies both paths, and Run-Gate has no endpoint default or in-lane path translation. The remaining GID checks and strict `RUN_GATE_HOST_DOCKER_GID` then `MDT_HOST_DOCKER_GID` source order from this entry remain in force.

Regression tests cover both GID sources and strict malformed-value refusals, the lack-of-source refusal, control and observer metadata and group collisions, UID 0 and supplementary membership, the mounted-directory lstat contract, missing-path cutover hints, and the daemon-advertised observer path.

## RG-244 — Run-Gate cgprofile endpoints must come only from the host environment

**Status:** IMPLEMENTED on branch `x02-e3-20261107` (WP-E3); requested gates and commit are recorded in the WP-E3 report. Severity: major (a consumer endpoint default can silently diverge from the host endpoints record).

Run-Gate must not open `/etc/host-endpoints.env`, import `cli-extended`, or substitute a built-in socket path. It reads `CGPROFILE_CONTROL_SOCKET` when profiling is enabled or a lane needs the observer preflight, and reads `CGPROFILE_OBSERVER_SOCKET` only for observer lanes. Missing or empty required values fail through the infrastructure channel, name the variable, and direct the operator to `cgprofiled doctor` and the host endpoints record. `RUN_GATE_PROFILE=off` explicitly disables profiling; observer lanes still need the control endpoint for version preflight and the observer endpoint for the mount. `[profile].socket_path` is a named removed key with no compatibility behavior.

Observer lanes retain the root-owned directory/socket checks, Docker/control/observer GID separation, and control-socket access preflight. The bind source and target are both `dirname(CGPROFILE_OBSERVER_SOCKET)` with read-only access; Run-Gate passes the unchanged endpoint as `ASSAY_RESOURCE_OBSERVER_SOCKET`. Assay lanes needing this host fact declare `ASSAY_RESOURCE_OBSERVER_SOCKET = "required-env:ASSAY_RESOURCE_OBSERVER_SOCKET"` in their existing infrastructure map. User docs and both RG55 contract mirrors describe the same behavior. Both endpoint values are shape-validated at resolution (absolute, `[A-Za-z0-9_./:@+-]`, no `..`/empty/`.` component, no trailing `/`, observer directory never `/`; the derived directory also passes `validate_docker_mount_path`, which additionally refuses a colon) and are never echoed in the refusal. `run-gate doctor` reports an unusable control endpoint as a WARN and continues. Recovery paths use the `profile_control_socket` recorded in the run record and report, rather than guess, when it is absent. The regression suite checks unset/set endpoint resolution, removed-key refusal, identity mount flags, required-env forwarding, and source absence of literal endpoint paths.

## RG-245 — Run-Gate stops consuming a cgprofile watch when it receives additive state `unknown`

**Status:** FIXED on branch `cgp-fs-20261107`; `run-gate selftest` passed with 3,074 passed, 1 skipped, and 100% diff line/branch coverage. Severity: minor (the parser reports a malformed verdict and stops draining a valid stream, so a later terminal `killed` line can be lost).

The cgprofile watch contract includes `unknown` when the monitor cannot support a liveness conclusion. Run-Gate's parser accepted only the earlier state list, so `unknown` became a transport warning and ended stream consumption. Run-Gate now accepts `unknown`, records the event normally, emits no “lane stalled” warning for that informational state, and continues to receive a later `killed` verdict. The behavioral test sends `unknown` followed by `killed` through `ProfilerWatch._accept` and verifies the consumer returns the kill reason without a stalled warning. The same change is recorded in both byte-identical RG55 contract copies and Run-Gate CHANGES.md.

## RG-246 — the selftest fake docker treats any `docker logs` of a container whose name contains `-f` as the streaming form

**Status:** FIXED in 25.4.1 at `081b2e9f6` (re-review hardening `b86efa8c3`; merge `c6eb38a04`). Severity when filed: major for selftest reliability (a harness bug, about 1 in 16 selftest runs on one host class hung until the lane budget).

**Finding.** The `fake_docker_stateful` shim (`tests/test_run_gate.py:18090`, the `case "$*" in *-f*)` at line 18187) decides "streaming `logs -f`" by a substring match over the whole argument string. Container names contain an 8-hex-digit hash (`...-mutation-<hash>-...`); a hash starting with `f` (1 in 16, derived from the per-run random tmp dir) makes the non-streaming evidence call `docker logs <name>` match, so it blocks in the shim's `while [ -f .hang ]` loop. `TestStallEndToEnd.test_a_silent_lane_is_stopped_with_evidence_and_error_status` (line 21262) then deadlocks inside `save_container_logs()` and every `.hang` test can do the same. Observed on <host> and <host>: 3 of 20 selftest runs on 2026-11-08 hung at 56% and ended `INFRA:BUDGET_EXCEEDED` (about 20 minutes against a typical 255 s); the diagnosed run's cgroup showed 556 MiB of 2 GiB, no memory events, no pressure, so it is not a resource problem. The call log of the test shows five docker calls and no `rm`: run-gate detected the stall and reached the evidence capture.

**Fix.** Match the flag on an argument boundary: loop over `"$@"` and test `[ "$a" = "-f" ] || [ "$a" = "--follow" ]`. Add a test that a container named `...-f0000000-...` captures evidence without hanging.

**Close when.** The new test passes and the old substring match, re-applied, fails it. This acceptance is met by `tests/test_run_gate.py::TestStallEndToEnd::test_f_prefixed_container_name_captures_evidence_without_hanging` and `::test_follow_flag_is_still_matched_as_a_whole_argument`; the fake shim's `-f|--follow` whole-argument match is the shipped fix.

**Source.** [host-selftest-stall-REPORT.md](docs/evidence/host-selftest-stall-REPORT.md) (recommended fix 1; the controller-side raw log is no longer retained).

## RG-247 — `save_container_logs` has no timeout, so evidence capture can block the removal of a stalled lane

**Status:** FIXED in 25.4.1 at `081b2e9f6` (merge `c6eb38a04`). Severity when filed: minor product hardening.

**Finding.** `save_container_logs` (`run_gate.py:8269`) runs `docker logs <name>` with `subprocess.run(..., capture_output=True, text=True)` and no timeout, although its docstring says evidence is best-effort and "the lane result stands". A wedged docker daemon (or the RG-246 shim) blocks it, and the following `docker rm -f` of the stalled lane never runs.

**Fix.** Pass a bounded timeout (for example 60 s), treat `TimeoutExpired` as "capture failed" (return None, disclose it by name), and continue to the removal.

**Close when.** A test with a `docker logs` that never returns shows the capture abandoned within the bound and `rm -f` still issued. This acceptance is met: `CONTAINER_LOG_CAPTURE_TIMEOUT_SECONDS` is 60 seconds, and `TestStallEndToEnd::test_evidence_capture_timeout_still_removes_the_stalled_container` pins the timeout and the following removal.

**Source.** [host-selftest-stall-REPORT.md](docs/evidence/host-selftest-stall-REPORT.md) (recommended fix 2).

## RG-248 — the end-to-end stall tests have no per-test timeout, and selftest has no shorter lane budget

**Status:** FIXED for the stated acceptance in 25.4.1 at `081b2e9f6` (merge `c6eb38a04`). Severity when filed: minor. The optional shorter selftest budget and queue retry recommendation was not adopted and is not part of this closure.

**Finding.** A hang in an end-to-end stall test (`TestStallEndToEnd`) burns the whole 20 minute selftest lane budget before run-gate cancels it as `INFRA:BUDGET_EXCEEDED`, against a typical run of 252-256 s. The host queue's own cancel is 60 minutes.

**Fix.** Give the stall tests a per-test timeout (for example 120 s) so a hang fails that one test with a traceback. Optionally set a shorter budget for the selftest lane (about 900 s) and, in the host queue, treat `INFRA:BUDGET_EXCEEDED` on selftest as "re-run once" before escalating.

**Close when.** A hanging stall test fails by itself within the per-test bound. This acceptance is met by `TestStallEndToEnd`'s autouse 120-second `alarm_guard`, which converts a hang into a normal test failure before the lane budget. The shorter selftest budget / one-retry recommendations remain future tuning, not a shipped claim.

**Source.** [host-selftest-stall-REPORT.md](docs/evidence/host-selftest-stall-REPORT.md) (recommended fixes 3 and 4).

## RG-249 — an inflight record whose owner lives in another PID namespace cannot be cleared by run-gate

**Status:** OPEN (filed 2026-11-08). Severity: minor (blocks the lane until an operator edits state by hand).

**Finding.** `.run-gate/inflight/<lane>.json` records the owning client pid. When the owner died in a different PID namespace (a devcontainer or Codex client killed or OOM-restarted), `resolve_inflight` (`run_gate.py:15734`) still treats the record as live: both a plain run and `--fresh` refused, even with the container exited hours earlier. Seen twice: after the devcontainer OOM kill at 03:41Z on 2026-11-08 (two `resume` tries only "followed" the dead run until the record was moved aside by hand, `shard-move-s4`), and `pwmcp/.run-gate/inflight/r1.json` left by a dead Codex client (pid 238439) before the pwmcp 4344 fix round. Both were solved by moving the record aside, with no supported command.

**Fix.** Give run-gate a supported way to clear it: when the recorded pid cannot be checked (not visible in this PID namespace) and the named container is exited or gone, treat the record as stale and say so by name; or add `run-gate inflight clear <lane>` that refuses while the named container is running. Either way disclose what was cleared.

**Close when.** A test with a record owned by an invisible pid and an exited container runs fresh with the disclosure, and the same record with a running container still refuses.

**Source.** [shard-s4-FINAL-REPORT.md](../cmru/docs/evidence/shard-s4-FINAL-REPORT.md) (timeline 11:02Z), [pwmcp-4344-fix2-REPORT.md](docs/evidence/pwmcp-4344-fix2-REPORT.md) (tool finding).

## RG-250 — a lane with `resource_observer` needs the observer socket even with `RUN_GATE_PROFILE=off` (25.0.2 wrapper contract)

**Status:** FIXED 2026-11-16. Severity: minor, documentation or contract.

**Finding.** `preflight_profile_endpoints` (`run_gate.py:1036-1042`) requires the control socket when profiling is enabled or the lane declares `resource_observer`, and the observer socket for every observer lane. `RUN_GATE_PROFILE=off` therefore waives profiling but not the observer preflight. On 2026-11-08 the reinstalled <host> refused `assay-r2-s13` ("cgprofile control socket /run/cgprofile/ctl.sock unreachable ... socket-not-mounted") although the campaign wrapper sets `RUN_GATE_PROFILE=off`; the same lane ran on the controller only because the controller has the socket. The log line "in-process watch - profiling disabled" appears for either host and does not tell the two cases apart.

**Fix.** State the rule in SPEC and in the refusal text ("this lane declares resource_observer; `RUN_GATE_PROFILE=off` does not waive it"), and decide whether an explicit flag may waive the observer for a lane whose R2 judgement does not need it (never a silent default; it changes resume identity if done through the lane declaration).

**Close when.** The refusal text names the cause and SPEC states the rule; if a waiver is added, a test covers both the flag and the refusal.

**Resolution.** No waiver was added: `resource_observer` declares a lane
capability whose endpoint and daemon preflight remain required when sampling
is disabled. Endpoint resolution and daemon capability refusals now retain
their cause, name both required environment variables, and state that
`RUN_GATE_PROFILE=off` does not waive the preflight. README, CONSUMERS,
DESIGN-GUIDE, and SPEC state the same behavior. Tests cover both missing
endpoints, an unavailable daemon response, and the documentation contract.

**Evidence.** Registered `selftest --allow-dirty` PASS: 3,274 passed, one
container-only test skipped, and 21/21 changed executable lines covered with
both changed branches taken. The pre-fix hand mutant was killed by the two
profile-off endpoint-refusal cases (2 failed; 3,270 passed).

**Source.** [shard-s13-REPORT.md](../cmru/docs/evidence/shard-s13-REPORT.md) (why <host> refused), [host-reinstall-EXEC-LOG.md](../scripts/debian-install-v2/docs/evidence/host-reinstall-EXEC-LOG.md) (s13 resume refusal).

## RG-251 — three in-repo r2 lanes run `assay.cli` from source without `libraries/cowtree/src` on PYTHONPATH and die with `ModuleNotFoundError: cowtree` in 4 seconds

**Status:** FIXED 2026-11-16 (route guard and lane declarations landed in `2e443acf9`, `fb221e05a`, `26a203e2b`). Severity: should-fix (the lanes cannot run on a host or image whose tester venv has no cowtree wheel; they only worked while it was installed). Found by the <host> cockpit agent after the cut-over (2026-11-08): `scripts/gstammtisch-guide` r2, `scripts/damon-analysis` r2 and `scripts/debian-install-v2` r2 each failed in about 4 s.

**Finding.** The three lanes run the in-repo assay straight from source and set only `PYTHONPATH={worktree}/assay/src` (debian-install-v2 adds `libraries/cli-extended/src`), but assay loads `cowtree` (`assay/src/assay/_cow_workspace.py:22`, lazily, when copy-on-write candidate trees are requested) and the lanes do request them. The lines: `scripts/gstammtisch-guide/run-gate.toml:50`, `scripts/damon-analysis/run-gate.toml:50`, `scripts/debian-install-v2/run-gate.toml:78`. `assay/run-gate.toml:59` and `:84` already carry `{worktree}/libraries/cowtree/src`; these three were not updated when cowtree became an assay import. No other `run-gate.toml` in the tree uses the source-PYTHONPATH form without it (checked with `git grep` on origin/main at `2f7f386cc`).

**Fix.** Add `:{worktree}/libraries/cowtree/src` to the `export PYTHONPATH=...` of the three r2 lanes (the lane env, not a venv install, so a clean tester image works), and add a guard so it cannot recur: a docs/lane test that every lane argv containing `{worktree}/assay/src` also contains `{worktree}/libraries/cowtree/src` (or a smoke lane `python -c "import assay.cli"` with that PYTHONPATH). Decide whether assay should instead vendor the path itself (a `sys.path` entry resolved relative to the assay source tree) so source-run consumers need no PYTHONPATH knowledge; the lane-level fix is the minimum.

**Close when.** Each of the three r2 lanes starts its assay run on a host without a cowtree wheel in the tester venv (at least `python -c "import assay.cli"` under the lane env passes), and the guard test fails if the path is removed again.

**Resolution.** The three source-run R2 lanes now include
`{worktree}/libraries/cowtree/src` in their effective `PYTHONPATH`. The
Run-Gate estate guard enumerates source-Assay lane contexts and requires the
Cowtree route, including nested importers; its real-file oracle also proves a
hand-removed route is rejected. The changes are already in the current tree;
this wave adds no other-project edits.

**Evidence.** `TestEstateSourceAssayPythonPathGuard::test_real_files_and_hand_mutations_are_guarded`
audits every real source-Assay lane declaration in the checkout (including the
three R2 lanes below) and kills the missing-route mutations;
`test_real_rust_r1_lane_declares_its_cowtree_route` pins Assay's Rust R1 lane
the same way. The fix was released in run-gate 25.4.1. Current `scripts/{gstammtisch-guide,damon-analysis,
debian-install-v2}/run-gate.toml` entries all declare the Cowtree source on
their source-Assay R2 `PYTHONPATH`. Both guard tests pass in the registered
Run-Gate selftest.

**Source.** `HANDOFF-STATE-20261107.md` (22:25Z entry, "Backlog to file"); [host-cockpit-EXEC-LOG.md](../scripts/netcup/docs/evidence/host-cockpit-EXEC-LOG.md).

## RG-252 — run-gate 25.4.0 `host_docker_gid()` requires `RUN_GATE_HOST_DOCKER_GID` or `MDT_HOST_DOCKER_GID`, and no publisher provides either on a host without mdt host-setup

**Status:** OPEN (filed 2026-11-09). Severity: should-fix (decision plus small change; the <host> cockpit works only because the value was set by hand).

**Finding.** `run_gate.py:8846-8877` takes the host Docker GID only from `RUN_GATE_HOST_DOCKER_GID` or `MDT_HOST_DOCKER_GID` and refuses otherwise ("host Docker GID is unavailable; set ..."); the docstring rules out the Docker socket's owning GID on purpose (a proxy or relay can give the socket another access group). The value is meant to come from "the host launcher", which today means mdt host-setup. On a host with mdt host-setup the record carries `MDT_HOST_DOCKER_GID` (see MDT-086 in `mdt-cockpit/KNOWN_ISSUES_TODO_BACKLOG.md`); on a host reinstalled without host-setup (<host>, 2026-11-08) nothing publishes it: the endpoint record `/etc/host-endpoints.env` carries the CGPROFILE_* values but not the Docker GID. The cockpit agent had to set `MDT_HOST_DOCKER_GID=990` as a container-only env var by hand in `start-cockpit-runner-cgprofile.sh` (evidence `<host>/cockpit-20261108/`). Related: GID 986 is `CGPROFILE_CONTROL_GID`, which the cockpit receives; the observer lane gets `--group-add 985` from `CGPROFILE_OBSERVER_GID` in the record ([host-cockpit-EXEC-LOG.md](../scripts/netcup/docs/evidence/host-cockpit-EXEC-LOG.md)). The Docker GID has no equivalent record key. The other host-without-host-setup gap seen the same day, the slice check of `assay/tools/cgroup-parent.sh` ("Docker-host unit dev-interactive.slice is not a loaded installed slice"), is filed as NC-25 in `scripts/netcup/KNOWN_ISSUES_TODO_BACKLOG.md`.

**Decide.** Who publishes the Docker GID. Options: (a) the owning installer adds an endpoint-record fragment (for example `DOCKER_HOST_GID=` in `/etc/host-endpoints.d/docker.env`, published through `augeaswrap endpoints` with the numeric group resolved at install time, never from the socket at run time by a consumer) and the cockpit launcher maps it to `MDT_HOST_DOCKER_GID`; (b) the cockpit launcher stats the real host socket before the container starts (host side, where the group is meaningful) and passes the value, documented as the supported path; (c) keep manual. Prefer (a) with run-gate unchanged (the strict-source rule stays), and have the cockpit start script (NC entry, see NC-21) read the record.

**Fix.** Implement the chosen publisher, document it in `run-gate-project/CONSUMERS.md` next to the other host endpoints and in the runner README, and add a launcher test that the variable is present and matches `^[1-9][0-9]*$` before run-gate starts.

**Close when.** A freshly reinstalled host without host-setup starts the cockpit with the Docker GID provided by the documented publisher, with no hand-set variable, and a run-gate lane that needs it passes.

**Source.** `HANDOFF-STATE-20261107.md` (22:25Z entries); [host-cockpit-EXEC-LOG.md](../scripts/netcup/docs/evidence/host-cockpit-EXEC-LOG.md).

## RG-253 — design: exact per-lane PASS verdict reuse

**Status: DESIGN** (2026-11-09). Design: [`docs/DESIGN-verdict-reuse.md`](docs/DESIGN-verdict-reuse.md).

**Finding.** Run-Gate history is best-effort telemetry keyed by commit and selected resource modes; it is not a reusable verdict authority. Release qualification can repeat the same deterministic R1 and coverage work, while some lanes prove live facts and must always execute.

**Design contract.** Use a closed, recomputable `identity_components/1` object covering the lane/kind, selected-tree manifest, snapshot manifest, complete visible-ref digest, configuration, Assay and Run-Gate payloads, SCM context, arguments/environment/resources, immutable tester image, runtime/plugins, vendor/wheel dependencies, build context, and resolved R1 base. Only Run-Gate writes PASS records: after a live PASS it stages a non-reusable candidate, then promotes it only after Run-Gate independently revalidates the candidate identity, immutable snapshot, visible refs, clean tree, and lane outputs using the same read-only validator as CMRU. CMRU may request promotion using the public candidate nonce only; there is no JSON receipt or caller-written success assertion. V1 lookup and candidate creation require an immutable CMRU gate-snapshot view; mutable direct invocations remain live-only. Every `exec`, `host`, and `bare-host` environment is `never` in v1 because image identity alone cannot validate a persistent runtime. CMRU requests reuse only for a deterministic leaf lane with a proven empty prep read set and discloses every hit. The current full-suite `assay` and `coverage` lanes remain live because both include `cmru/tests/test_w3_prep_changelog_preflight.py`, which reads `cmru/CHANGES.md`; so do `ref-probe`, `installed-wheel-live`, R2, the independent coverage canary, and all network/time/host-dependent lanes. Release-prep-only paths are project-declared and omitted from the digest only for lanes with a proven empty read set; every lane with non-empty or unknown `release_prep_reads` is `never`, even when its prep paths are unchanged.

**Measured opportunity.** Investigation measured the Assay lane at ~1,249 s (41.8%) and coverage at ~751 s, but these are gross upper bounds, not current v1 savings: both current full-suite selections read `cmru/CHANGES.md` and therefore stay live. Verdict reuse saves 0 s in the current CMRU layout until a later design establishes a complete read-free selection. The old 4a103 PASS is not reusable because it has a resource warning and no verified Run-Gate payload identity. No legacy backfill.

**Implementation closeout.** Implement only after the protected persistent evidence-root trust boundary and an immutable eligible lane view are available. The CMRU promotion request follows its post-lane Run-Gate identity recheck and successful `finish_lane`, but Run-Gate rechecks the same snapshot/ref/output contract itself; a forged success receipt, skipped finalization, or rejected output must leave only a staged candidate and a lookup miss. Add deterministic identity/schema, snapshot race/ref verification, promotion ordering, persistent-runtime veto, record-ordering, cache miss/refusal, coverage-completeness, forged/replayed/other-invocation receipt, and always-live prep-reader tests. Hand-mutate every new guard once and add a test for every survivor. Keep the README, DESIGN-GUIDE, and CONSUMERS docs in sync in the implementation change.

## RG-255 — the RG-109 client test waits for stdout-pipe EOF under a fixed 60 s deadline

**Status:** FIXED IN THIS BRANCH (2026-11-10). Severity: Minor; a test-harness
host-speed dependency made the registered `selftest` lane fail under load.
RG-254 landed on `origin/main` in `6355cd907`; RG-255 is the next free ID on
this branch.

**Finding.** The test methodology report's `Gate` item 10 recorded
`TestRg109InterruptedClient::test_a_sigterm_during_the_wait_removes_the_container_and_clears_the_record`
failing once at `0a606b192` (1 failed, 3,079 passed) during a run flagged
memory-stall contaminated, then passing unchanged on retry (3,080 passed).
The failure was `client.communicate(timeout=60)` at
`tests/test_run_gate.py:19151`. The `Popen` in the traceback already had
`returncode: 2` and the expected interrupted output; its inherited stdout pipe
never reached EOF because a descendant still held it. `communicate()` therefore
treated the descendant's lifetime as part of client completion. This is a
test synchronization defect, not a product cleanup or race defect.

**Fix.** `_start_captured_process()` redirects stdout and stderr to a
test-owned file. `_wait_for_captured_process()` waits on the client process
event, closes the file, and reads the output. Completion no longer depends on
every descendant closing the same pipe. The mechanical sweep covers the same
class and immediate neighbours:

- `TestRg109InterruptedClient::test_a_sigterm_during_the_wait_removes_the_container_and_clears_the_record`
- `TestReattachAcrossADeadClient::test_a_killed_client_leaves_a_container_the_next_run_re_attaches_to`
- `TestTwoClientsOneLane::test_the_second_client_follows_and_the_owner_reports_its_own_result`

Those paths' 30 s, 3 s and 60 s synchronization deadlines are replaced by
polling the actual record/container/log events. `_wait_for()` has no elapsed
time oracle; the gate lane's own budget remains the hang failsafe.

**Evidence.**
`test_client_completion_does_not_wait_for_a_descendant_holding_stdout` starts
a child that inherits its parent's stdout. A ready pipe makes the parent wait
until the child is blocked on a test-owned release pipe; the test then proves
the adopted child is live after the parent exits and releases/reaps it in
`finally`. The earlier fixed-sleep version survived the exact
`communicate(timeout=60)` mutation and was replaced by this handshake.
`test_wait_for_does_not_treat_elapsed_time_as_an_event`
uses a controlled clock that advances 60 s per poll; restoring the old 30 s
deadline made it red, while unbounded event polling passed.

**Source.** Controller session record dated 2026-11-10; registered selftest
failure log for head `0a606b192bb044eb83a249081a5b0eea65273208` (methodology
report, Gate item 10).
## RG-254 — the fake log-stream shim can orphan its polling sleep during stall cleanup

**Status:** FIXED 2026-11-10. Severity: test harness defect; host load widened a short process-registration race and made the selftest intermittently red.

**Finding.** `TestStallEndToEndCommandLane.test_a_silent_command_lane_is_stopped_with_evidence_and_error_status` asserts that no direct child remains after `run_gate.main()` returns. The <host> selftest at candidate `78908e3357e630ce883f3c5c7bc992ada8b6928c` failed that assertion with PID 16703 ([lane log](docs/evidence/rg-254-remote-selftest-lane.log); 1 failed, 3,079 passed, 1 skipped). The [test-policy documentation report](docs/evidence/rg-254-remote-selftest-REPORT.md) also records this test failing with PID 16708 at candidate `b8c00b6226a7cd20f790f8dedba52427a4104608` (1 failed, 3,079 passed, 1 skipped).

**Cause.** `fake_docker_logstream()` started `sleep 0.05` in the background and assigned `$!` on the next shell command. If Run-Gate's stall cleanup sent TERM in that interval, the trap saw an empty `__sleep_pid` and exited without killing or waiting for the helper. The test's child-subreaper then adopted that still-running child. This is not an early `/proc` snapshot or a Run-Gate cleanup defect: `await_container()` terminates and waits for its `docker logs -f` process, then joins the pump thread before returning. A controlled reproduction at base `28a321f50aa52125dcd38ab2f6e0bf997982d360` held a `sleep 30` child before PID registration; the assertion failed and identified `(PID 35, sleep)`.

**Fix.** Normal polling uses foreground `sleep 0.05`, keeping the shell responsible for its child until it exits. A deterministic parameter of the end-to-end regression starts a 30-second child then holds the parent before `$!` registration until Run-Gate's stall cleanup sends TERM; the test trap defers exit until the parent captures, kills, and reaps that PID. The immediate `_direct_child_pids() == []` oracle remains in place, so a child that survives shim cleanup fails the test without host timing.

**Close when.** Both natural and forced-window command-lane stall cases pass in tester-unified, and hand-mutating the TERM trap back to the pre-registration-unsafe PID check fails the forced case at the direct-child assertion. The required full clean-head `selftest` result is reported separately.

**Evidence.** Failing run commit `78908e3357e630ce883f3c5c7bc992ada8b6928c`; report's separate failure commit `b8c00b6226a7cd20f790f8dedba52427a4104608`; deterministic red at base `28a321f50aa52125dcd38ab2f6e0bf997982d360`. On the clean focused head `93fb98fb9dc2ac78c67d58ca5ad5ad19c41a5184`, both regression parameters passed (2 passed, 2,557 deselected). The hand mutant reintroducing background polling with the original PID-only TERM trap failed both parameters at the direct-child assertion (adopted child PIDs 82 and 108; 2 failed, 2,557 deselected). Logs: [focused green](docs/evidence/rg-254-focused-green.log) and [forced-window mutant](docs/evidence/rg-254-focused-mutant.log).

## RG-260 — Run-Gate 25.0.2 lane-label lookup did not work during the s4 campaign, forcing name-based guarding and hand-applied limits

**Status:** OPEN (filed 2026-11-10); severity: minor operability and compatibility investigation.

**Problem.** During the CMRU s4 campaign, Run-Gate 25.0.2's lane-label lookup did not work. The guard fell back to container names, and CPU/memory limits had to be applied by hand with `docker update`. Current source adds explicit `run-gate.*` identity labels and label-based discovery, but no backlog item records the old-version failure or the supported-version boundary, so a host still using 25.0.2 can repeat the manual and error-prone path without a named remedy.

**Evidence.** `reports/shard-s4-FINAL-REPORT.md` anomaly 2 records the 25.0.2 failure and the name-based fallback. Current Run-Gate records lane labels and a name that carries repo/project/lane identity in the RG-242 implementation and regression tests. The first condition has an execution environment and version that differ from the current source.

**Minimal solution.** Verify the supported label contract on the exact versions used by <host> and <host>. Add a focused acceptance check that starts a command lane and proves `docker ps --filter label=run-gate.lane=<lane>` finds exactly that container while the name fallback is not needed. If 25.0.2 cannot provide the contract, document it as unsupported for label-driven guarding and name the upgrade floor or a version-specific fallback. Do not add a silent fallback to names for current versions; absence of the expected lane is a refusal.

**Where.**

- `run-gate-project/run_gate.py`: lane identity labels and container discovery.
- `run-gate-project/scripts/netcup/tests/test_remote_gate.py` if present, `run-gate-project/tests/test_container_names.py`, and the full-argv tests in `tests/test_run_gate.py`.
- `scripts/netcup/runner/README.md`: supported version pair and guard procedure.

**Acceptance idea.** On the installed host version, a fake or live Docker acceptance finds the running lane by label and refuses when no labelled lane exists. A 25.0.2 fixture either proves the label contract or refuses with an explicit unsupported-version message; name matching is never presented as equivalent to missing-label success.

**Priority.** Minor. The current code has label support; the missing half is evidence and a named compatibility boundary for the hosts.

**Close when.** The host-version acceptance is recorded, any unsupported version refuses by name, and the queue/guard runbook no longer instructs hand-applied `docker update` on a version that claims label-based guarding.

## RG-256 — lanes cannot declare `network = "none"`, and the ephemeral lane container argv never adds `--network none`

**Status:** CLOSED (2026-11-11); severity: should-fix (test isolation and reproducibility gap). Implementation, focused contract tests, hand-mutation results, and the clean-final-head selftest evidence are recorded in the WP-RG task report.

**Problem.** `LANE_KEYS` has no network setting and the ephemeral lane argv never contains `--network`. A command or Assay lane that has no legitimate network dependency therefore silently inherits Docker's default bridge network. That makes host/network state part of a supposedly hermetic lane and gives a mutated command avoidable egress exposure.

**Evidence.** `assay/docs/RUST-R0-SPIKES.md` on branch `rust-r0-20261110` (the design file is absent from `main`), Rust R-0 spike S6, found no per-lane network field and no `--network none` in the constructed ephemeral argv. The controller session record 2026-11-10 carried that S6 finding into this filing.

**Resolution.** Add the closed `network = "none" | "default"` key to environments and lanes. Lane scope wins; an explicit key is valid only when the resolved mode is `ephemeral`. The effective `"none"` inserts exactly `--network none` into the disposable lane container argv. `"default"` emits no network option, including as a lane override of an environment's `"none"`. Absence at both scopes keeps the existing argv. Dry-run names the effective value and source. Admission and observer probes keep their own network behavior; bind-mounted cgprofile Unix sockets remain available in an isolated lane.

**Where.**

- `run-gate-project/run_gate.py`: `LANE_KEYS`, lane config validation, `run_container_lane`'s Docker argv construction, and dry-run rendering.
- `run-gate-project/SPEC.md`, `README.md`, `CONSUMERS.md`, `LANE-AUTHORING.md`, and `docs/DESIGN-GUIDE.md`.
- `run-gate-project/tests/test_network_policy.py`: config validation, precedence, full lane-container argv, dry-run disclosure, socket mount, and documentation-sync tests.

**Acceptance test idea.** Environment and lane declarations accept only `"none"` or `"default"`; the lane wins, and the effective `"none"` produces exactly one `--network none` before the image in both dry-run and executed fake-Docker argv. Effective `"default"` and no declaration preserve the current argv. A lane declaring either value in host/exec mode refuses by name. Hand-removing the argv insertion, the vocabulary check, or the resolved-mode restriction makes its focused oracle fail; docs-sync covers SPEC, README, CONSUMERS, LANE-AUTHORING, DESIGN-GUIDE, and CHANGES.

**Close when.** CLOSED 2026-11-11: lane/environment vocabulary and precedence, `--network none` argv, mode refusal, explicit-default and absent-key compatibility, dry-run disclosure, and cgprofile socket mounting are covered by focused tests. The probe-argv oracle verifies that `network = "none"` does not add a network option to an ephemeral environment probe; admission and observer probes retain their independently defined argv. Docs-sync locks the exact `--network none` mapping in both CONSUMERS and LANE-AUTHORING, along with the normative spec, README, design guide, and changelog. Hand mutations that inject the lane policy into the probe builder and replace the consumer mapping with “changes the disposable” are killed, as are the vocabulary, mode, and lane-argv guard mutations. The task report records the PASS selftest on the clean final head and exact commit-bound gate evidence. A recorded decision to reject lane-level network declaration remains the alternative close path, not the selected resolution.

**Priority.** Should-fix. The implementation is small and makes network isolation a declared, testable lane property.

## RG-257 — `io_sync = "relaxed"` exists but no checked-in gate environment uses it; enable it per environment and measure the A/B

**Status:** FIXED 2026-11-16 by measured environment-scoped adoption in `aed77bf92`; severity: performance enhancement with a host-safety qualification.

**Problem.** Run-Gate supports `resources.io_sync = "relaxed"` and the eatmydata preload mount, but no lane/environment in the checked-in configs selects it. The obvious alternative, one central default, is wrong: a non-container host lane cannot receive the container-side `/etc/ld.so.preload` mount and would refuse or misreport. The performance benefit therefore remains unmeasured and unusable in the intended tester environments.

**Evidence.** The controller session record 2026-11-10 records that `io_sync = "relaxed"` has existed since Run-Gate 24.2.0 and no lane uses it. Current validation accepts environment-level `resources.io_sync`; `run-gate.root.toml`'s `tester-unified` resources declare only `cpus`, and `cmru/run-gate.toml`'s `cmru-mutation` environment likewise selects the default strict mode.

**Proposed minimal solution.** Keep strict as the host default. Select `io_sync = "relaxed"` explicitly on the ephemeral `tester-unified` environment in the central root config and on CMRU's `cmru-mutation` environment in its owning project config, after the A/B proves the required durability boundary. The setting remains environment-level, never project-wide or global, so bare-host and other non-container environments stay strict. `durable` remains a lane-only override where a particular test must survive host failure; the precedence and preload mount already exist.

Run an A/B on representative heavy lanes (the CMRU mutation lane plus the run-gate full selftest or another documented I/O-heavy lane) with identical commit/image/resources, strict versus relaxed, recording wall time, lane verdict, and any filesystem semantic failures. A relaxed result with a different verdict is a failed measurement, not a speedup. Record the numbers in CONSUMERS/DESIGN-GUIDE and the footprint history by `io_sync`.

**Where.**

- `run-gate.root.toml`: `[environments.tester-unified.resources]`.
- `cmru/run-gate.toml`: `[environments.cmru-mutation.resources]`.
- `run-gate-project/run_gate.py`: environment resource resolution and `relaxed_io_sync_mount_flags`.
- `run-gate-project/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`, and `SPEC.md`.
- `run-gate-project/tests/test_run_gate.py` and the CMRU config-resolution lane tests.

**Acceptance test idea.** Config tests assert relaxed resolves only for the two named ephemeral environments and that a bare-host lane remains strict. A dry run shows the preload mount and `RUN_GATE_IO_SYNC=relaxed`. The A/B report records comparable PASS verdicts and times, and a deliberately mismatched verdict blocks adoption. Hand-removing the environment-level setting makes the focused config test fail; moving it to a global default makes the non-container-control test fail.

**Close when.** The A/B records comparable PASS verdicts and resource/time evidence for the named heavy lanes, the per-environment selection is implemented only where the durability boundary is proven, a mismatched verdict blocks adoption, and config/dry-run tests plus the user documentation pass on a clean final commit. A recorded decision to retain strict mode also closes the item when it records the measured comparison or why measurement was deferred and leaves all environments explicitly strict.

**Resolution.** W0 measured strict versus relaxed on the CMRU coverage and
cli-extended R0-R1 shapes, then adopted `io_sync = "relaxed"` only on the
ephemeral central `tester-unified` and CMRU's separate `cmru-mutation`
environments. The general default remains strict and IO-measurement lanes
remain durable. A different test verdict would invalidate the measurement;
both recorded comparisons had the same PASS/skipped counts.

**Evidence.** `docs/DESIGN-lane-rework-2026-11.md` records the r1002 A/B:
CMRU device flushes fell from 10,518 to 330 and lane fsyncs from 4,617 to 0,
with 6,486 passed and 6 skipped in both runs; wall time was +3.4%, inside the
7.6-17.6% noise band. cli-extended flushes fell 74% and fsyncs from 156 to 0;
wall time was +8.8%, also inside noise. Current central and CMRU configs retain
the environment-scoped settings. Run-Gate config, dry-run, and docs oracles
cover the selection. Deviation: the A/B measured CMRU `coverage` and
cli-extended `r0-r1` rather than the CMRU mutation lane and the run-gate
selftest named above, and relaxed gave no wall-time gain (only less shared
flush/fsync I/O); strict remains the default and I/O-measurement lanes stay
`durable`.

**Priority.** Medium. This is a measured performance opportunity with no unmeasured global change to host lanes.

## RG-258 — test scratch and Assay temp state do not default to the CoW area, and command lanes do not receive the verified temp root

**Status:** OPEN (filed 2026-11-10); severity: should-fix (root-disk pressure and unnecessary copies during large R2/R0 lanes).

**2026-12-14 partial status:** `[defaults].temp_root` now permits an explicit
host-visible scratch location for Run-Gate's own private overlays. Absent the
key, the `/tmp`-first allocation and in-repo fallback are unchanged; a bad
explicit root refuses without fallback, and `doctor --prune` follows it.
The operator retained the default `/tmp` behavior, superseding the earlier
global CoW-default proposal below. Still open: Assay and command-lane
state-root preflight/mount/temp coverage, and the representative CoW A/B for
R0 and R2 with equal verdicts and root-disk evidence.

**Problem.** Assay's external state root is supported, but the checked-in central environment does not select a CoW-backed root. Command lanes (`kind = "command"`) do not perform the Assay state-root preflight or mount at all, so their `TMPDIR` and test scratch remain on the container/root filesystem. Large R2 mutation shards copy the judged tree and per-candidate scratch repeatedly; the controller session measurement attributes roughly 2.5 GB per shard to the root disk. CMRU also needs a declared infrastructure fact to map the Run-Gate-provided temp location onto its lane command's `TMPDIR`.

**Evidence.** The controller session record 2026-11-10 records that CoW placement moves ~2.5 GB per R2 shard off the root disk while requiring no host-specific hardcoding in consumers. The current source confirms `state_root` is validated and resolved per environment, `assure_assay_state_root` returns immediately for non-Assay lanes, `with_state` is enabled only for Assay lanes, and `build_command_inner` has no verified temp-root prefix. Existing RG-38/RG-98 established durable Assay state and the safe `RUN_GATE_TMPDIR` versus `TMPDIR` split; this item extends that work to the CoW root and command lanes.

**Original CoW proposal, superseded for defaults.** This proposed declaring one CoW-backed `state_root` on the central ephemeral `tester-unified` environment, with the corresponding host mount owned by the runner setup and verified by a live probe. The 2026-12-14 operator decision keeps the default `/tmp` behavior; any CoW placement must be an explicit deviation. Do not silently fall back to `<checkout>/.run-gate` when a configured CoW root is unavailable.

Extend state-root preflight and mount coverage to command lanes, not only Assay. For every container lane with a verified root: export `RUN_GATE_TMPDIR`; export `TMPDIR` when the root is outside the judged worktree; and include the state mount in the docker argv. Refuse before the lane when the root or nearest existing ancestor is absent, non-directory, or unwritable. The root remains a container path and is never stat'ed through a host namespace translation.

Add a CMRU infrastructure fact (`TMPDIR = "required-env:RUN_GATE_TMPDIR"` where appropriate) to command lanes that need the path, preserving RG-98's rule that an in-worktree root never becomes the Assay judge's `TMPDIR`. `--dry-run` prints the selected CoW root, the mount, and the command environment. Record an A/B of root-disk bytes/high-water mark, runtime, and PASS verdict for one representative R0 and R2 shard.

**Where.**

- `run-gate.root.toml`: `[environments.tester-unified]` `state_root`.
- `run-gate-project/run_gate.py`: `_validate_environment`, `assay_state_root`, `assure_assay_state_root`, `container_mount_flags`, `build_command_inner`, and `run_ephemeral_lane`.
- `cmru/run-gate.toml` and `cmru/assay.toml`: CMRU temp-path infrastructure.
- `run-gate-project/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`, `SPEC.md`, and `scripts/netcup/runner/README.md`.
- `run-gate-project/tests/test_run_gate.py` and CMRU config-resolution tests.

**Acceptance test idea.** A fake Docker fixture asserts both command and Assay lanes receive the configured state mount and verified temp variables; a missing/unwritable root refuses before command execution; an in-worktree root still withholds `TMPDIR` from the Assay judge. A command-lane fixture writes a scratch file and asserts it appears under the CoW root and not under the judged checkout or default root. The A/B records the root-disk reduction and equal verdicts. Hand-removing the command-lane mount or the preflight refusal must fail those tests.

**Close when.** Command and Assay fake-Docker fixtures prove the configured CoW mount/temp contract and fail-closed preflight; the representative R0 and R2 A/B records equal verdicts with the root-disk evidence; and specification, consumer, design, and runner documentation pass with the focused tests on a clean final commit. A recorded decision that central CoW placement is unavailable also closes the item when it records the deployment blocker and keeps every environment's non-CoW behavior explicit rather than silently falling back.

**Priority.** Should-fix. Large shards are already capacity-sensitive, and central CoW placement removes repeated root-disk pressure without changing test semantics.

## RG-259 — the remote T3 host queue fixes a 60-minute cancel against 4-24-hour R2 budgets and lacks host pinning, resumable attempts, footprint return, and a supersede ledger

**Status:** OPEN (filed 2026-11-10); severity: high; no implementation in this documentation-only filing.

**Problem.** The T3 remote host queue currently cancels each remote run after a fixed 60 minutes, while registered R2 lane budgets range from 4 to 24 hours. A legitimate campaign is therefore killed long before Run-Gate's declared budget, and the next scheduling attempt has no complete contract for resuming it. The queue also lacks all facts needed to make placement and deduplication safe: a campaign is not pinned to the host that owns its state/image, per-candidate footprint history stays remote instead of reaching the placement controller, and multiple loops can operate on one host. There is no durable authoritative result ledger or latest-release-only supersede rule.

**Evidence.** The controller session record 2026-11-10 records the queue's 60-minute cancel and R2 lane budgets of 4-24 hours, together with the absence of the host-pinning/resume/footprint/ledger controls. Related records are RG-38 (durable Assay state), RG-132 (candidate footprint data still incomplete), RG-248 (host-queue 60-minute cancellation), and `scripts/netcup/runner/remote-gate.py`'s per-run lifecycle.

**Proposed minimal solution.**

1. Run-Gate exposes the accepted lane `budget` in machine-readable `--list --json` form. The queue sets its per-attempt watchdog from that value plus one declared startup/cancel grace; the fixed 60-minute value is only a fallback for a lane whose budget cannot be read, and such a fallback must be disclosed in the ledger.
2. A budget exit is classified separately from product FAIL and infrastructure ERROR. The queue requeues the same campaign with Assay's existing `--resume` state until the campaign completes or its declared total attempt budget is exhausted.
3. Campaign start records an exact host pin, campaign id, release tag, repository, lane, image digest, judge identity, and state location. Resume refuses a different host/image/version rather than silently starting a fresh campaign.
4. After each attempt the queue copies the bounded Run-Gate history/footprint record and candidate resource summary back to the controller. Placement reads only these copied facts; it never reaches into a test host.
5. One host loop owns a host-scoped lock/lease. Duplicate loops either wait or refuse by name.
6. `t3-results.tsv` is the append-only authoritative ledger: timestamp, release tag/version, campaign id, host, lane, attempt, exit class, Run-Gate budget, cancellation source, state/record reference, and superseded status. A newer release mark supersedes older unfinished work at scheduling time; never retro-run an older release after a newer release has started T3.

Keep the queue control plane outside the judged tree and make every transition atomic. Do not infer a host from a path or choose one by load default.

**Where.**

- `run-gate-project/run_gate.py`: machine-readable lane inventory, budget/exit classification, history/footprint export.
- `run-gate-project/SPEC.md`, `CONSUMERS.md`, and `docs/DESIGN-GUIDE.md`: T3 queue contract and ledger schema.
- `scripts/netcup/runner/remote-gate.py`: per-run timeout, host pin, state collection, and resume evidence.
- The host-sat queue implementation/documentation in `scripts/netcup/runner/` (its eventual supported location is also NC-24).
- Tests in `run-gate-project/tests/test_run_gate.py` and `scripts/netcup/tests/test_remote_gate*.py`.

**Acceptance test idea.** An offline queue simulator presents a 24-hour R2 lane and asserts the watchdog exceeds the lane budget; it does not cancel at 60 minutes. A simulated budget exit resumes the same campaign/host and increments the ledger attempt rather than restarting. A moved host/image or second live loop refuses. Footprint facts arrive locally. A newer release marks the older queued item superseded, while an already-running latest-release campaign continues. All scheduling decisions are deterministic under an injected clock. Removing each of timeout derivation, host pin, resume identity, host-loop lock, footprint copy, and supersede checks must fail its focused oracle.

**Close when.** The offline queue simulator proves budget-derived watchdogs, resumable same-host attempts, single-loop admission, local footprint return, and latest-release supersede behavior in the acceptance contract; the ledger schema and operator controls are documented; and the focused Run-Gate and runner tests pass on a clean final commit. A recorded decision that the external queue is retired or cannot support T3 also closes the item when it disables that scheduling path explicitly and preserves the evidence for any in-flight campaign.

**Priority.** High. A fixed one-hour watchdog makes the current T3 queue incapable of completing the campaigns it is meant to schedule.

## RG-261 — a lane cannot require a healthy ciu stack or receive instance-specific endpoints

**Status:** OPEN (filed 2026-11-11); severity: medium (late, confusing lane failures and operator-sourced state); reporter: the netcup-api-filter (naf) controller session; no implementation in this documentation-only filing.

**Problem.** `forward_env` and `required_env` are static name lists. A lane that needs "this ciu stack is up and healthy" plus per-instance endpoints cannot declare either fact. Container names derive from the instance id and differ per worktree, so the operator must source environment files by hand and the suite otherwise fails late with an endpoint or connection error. RG-17, RG-19, and RG-23 establish the existing static allowlist/preflight behavior; none can resolve a running instance.

**Evidence.** naf's `run-gate e2e` requires `set -a; . ./.env.services; set +a` and a manually exported `PLAYWRIGHT_SERVER_WS` before invocation; the recipe is only a comment block above `[lanes.local-build]` in naf's `run-gate.toml`. A planned on-demand `e2e-public` lane needs the public deployment stack up and healthy, credentials present, and endpoints belonging to this instance (PowerDNS, frontend behind the host edge, and real mail/netcup credentials).

**Proposed minimal solution.** Add an optional lane table, `requires_ciu`, naming the required stacks and a closed set of environment values resolved from the instance. Preflight `ciu status --json` once before any lane starts, with three distinct refusal classes:

1. `compose_project: null` means the path does not exist or is not a ciu stack. Refuse by naming the path and prescribe scaffolding or fixing the stack configuration, never `ciu up --dir`.
2. A registered stack with `containers: []` is not started. Refuse with the matching `ciu up --dir <stack>` remedy.
3. A required container that is present but unhealthy or not running refuses with its observed status and prescribes inspecting logs and restarting the service or stack as appropriate.

A non-zero `ciu status` is "no determination" and an infrastructure refusal. Resolve values only from named status fields or explicit composition of a named container/service and lane-declared port, never from ambient env or a hardcoded instance name. `ciu/docs/CONSUMERS.md` section 13 is the source contract; if an endpoint needs facts it does not expose, extend that contract rather than parsing rendered TOML or Docker output opportunistically. Disclose resolved environment names, never credential values.

**Where.**

- `run-gate-project/run_gate.py`: `LANE_KEYS` and `_validate_lane()` validation, `resolve_environment()`, `preflight_required_env()`/`check_required_reaches_container()`, and the main preflight sequence before lane execution.
- `run-gate-project/SPEC.md`, `CONSUMERS.md`, and `docs/DESIGN-GUIDE.md`: `requires_ciu`, its closed derivation grammar, refusal classes, and the `ciu status --json` dependency.
- `ciu/docs/CONSUMERS.md` section 13 and the CIU status JSON producer for any missing machine-readable endpoint fact.
- `run-gate-project/tests/test_run_gate.py`: config validation, preflight ordering, fake `ciu status` responses, and exact forwarding.

**Acceptance test idea.** A fake healthy status for two different instance-derived compose projects produces two distinct endpoint values and passes them to the lane without ambient sourcing. An unscaffolded/missing stack (`compose_project: null`) refuses with the scaffold/fix-configuration remedy and never mentions `ciu up`; a registered stack with `containers: []` refuses with `ciu up --dir <stack>`; a listed required container that is unhealthy or not running refuses with its status and an inspect/restart remedy. A non-zero status is an infrastructure refusal. An unknown derivation, an ambient-name fallback, or a hardcoded container name is refused. Hand-removing the preflight or the per-instance derivation makes the corresponding oracle fail.

**Priority.** Medium. The current workaround is possible but brittle, and the failure arrives only after a lane has started.

**Close when.** The missing/unscaffolded, registered-but-not-started, and unhealthy/not-running cases each pass their distinct remedy oracle, including the rule that `ciu up` is never prescribed for `compose_project: null`; `ciu status` preflight, instance-derived forwarding, refusal ordering, and two-worktree distinctness also pass on a clean final commit; the schema and user documentation describe the same closed grammar; and no lane must source an environment file by hand to obtain its declared stack facts.

## RG-262 — no per-lane secret-file mounts: one lane's credentials are forwarded to its lane process through `docker exec` on a persistent runner

**Status:** OPEN (filed 2026-11-11); severity: medium (operator credentials must currently be present in the forwarding process's environment and are made available to lane processes on a persistent runner also used by unrelated lanes); reporter: the netcup-api-filter (naf) controller session; no implementation in this documentation-only filing.

**Problem.** An environment's `forward_env` is a name list applied to every
lane using that environment, including lanes that run through one persistent
runner. In exec mode, Run-Gate constructs a `docker exec` invocation and
forwards the named values from the invoking process into that lane process's
environment; it does not add them to the persistent runner container's ambient
environment. A credential needed by one lane therefore still has to be present
in the forwarding process's environment and is exposed to every lane using
that environment on the shared runner. The run-gate environment schema has no
lane- or environment-scoped declaration of secret files to mount for one
lane's execution scope only.

**Evidence.** naf's `run-gate.toml` environments `test-runner-py311` and
`test-runner-py314` use `forward_env`; its plan WP6/WP7 adds an on-demand live
lane, and the independent Opus review's "Secrets" finding directs that live
credentials never be exported in the cockpit and instead be mounted only into
the application and a dedicated live runner. That naf evidence is external
context reported by the filing session and was not independently re-read for
this entry. In `run-gate-project/run_gate.py:1152-1155`,
`_validate_environment()` accepts `forward_env` but no `secret_files` or
mount key; `:1217-1225` validates `forward_env` as an environment-name
list. `run_exec_lane()` uses a persistent runner
(`:16592-16597`) and builds `docker exec` with the forwarded values
(`:16631-16640`). RG-17/RG-19/RG-23 define the existing environment-name
forwarding and preflight contract; RG-86 narrows ordinary container mounts;
RG-102 proposes CIU-backed one-shot runners. RG-117a
(`run-gate-project/KNOWN_ISSUES_TODO_BACKLOG.md:6553-6559`) keeps
forwarded environment values off argv, but does not establish a rule for
secret-file contents in logs. None provides a read-only file mount scoped to
one lane's execution scope on the existing exec path. RG-261's stack
prerequisites are a different preflight: they do not deliver credentials.

**Proposed minimal solution.** Add a lane/environment key that maps named
secret files to read-only in-container paths. Configuration names host paths
from operator config, never values. For an exec environment, the selected
source must either already be mounted on the dedicated runner or the runner
must be recreated or delegated to a per-lane one-shot container with the mount
present; the implementation must state which lifecycle it uses and must not
silently widen the shared runner for other lanes. A `secret_files` preflight
checks every source and destination before any container work, emits one
refusal per missing or unsafe source without printing contents, and exposes
the mounted file read-only only in the selected lane's execution scope.
RG-117a separately keeps forwarded environment values off argv; this item
adds an independent requirement that secret-file contents never appear in
logs or dry-run output.

**Where.**

- `run-gate-project/run_gate.py`: `_validate_environment()`'s accepted-key set,
  `preflight_required_env()`, and both `run_container_lane()` and
  `run_exec_lane()` mount planning.
- `run-gate-project/SPEC.md`, `CONSUMERS.md`, and `docs/DESIGN-GUIDE.md`:
  `secret_files`, source/destination validation, exec-runner lifecycle, and
  disclosure rules.
- `run-gate-project/tests/test_run_gate.py`: schema, preflight ordering,
  read-only mount argv, exec-runner selection, missing files, and log/content
  non-disclosure.

**Acceptance test idea.** A lane declaring one secret file sees it at its
declared in-container path; another lane using the same runner does not. A
missing source refuses before any `docker run`/`docker exec`, naming the lane
and file and printing no content. Logs and dry-run output expose only names
and paths. A controlled implementation that adds the source to the runner's
ambient environment or to all lanes fails the isolation oracle.

**Priority.** Medium. The current route disperses a live credential across
agent-visible environment state and unrelated lane execution.

**Close when.** The supported schema and lifecycle provide read-only file
isolation for one lane, a second lane on the same runner cannot see that
content, every missing or unsafe source refuses before container work with
content-free diagnostics, RG-117a's no-values-on-argv constraint remains
true together with this item's independent no-content-in-logs rule, and the
schema and user documentation describe the same mechanism on a clean final
commit.

## RG-263 — delegated mutation lanes run an expensive baseline without first proving the requested comparison base changes the lane's source scope

**Status:** OPEN (filed 2026-11-11); severity: medium (wasted multi-minute baselines and ambiguous `NO_MUTANTS` results); source: host-campaign controller session record 2026-11-11; no implementation in this documentation-only filing.

**Problem.** RG-26 passes a request-sourced comparison base into Assay, correctly. It does not verify that the base changes the lane's judged source scope before Run-Gate materializes the tree and executes the R1/R2 baseline. When the target release changed only tests, a correct base can therefore produce zero source candidates and end `NO_MUTANTS` only after the baseline. Conversely, an ad hoc base can change the candidate population without being visible in the lane/gate identity. Consumers need one generic, read-only preflight that distinguishes "valid source mutation campaign" from "base selected, but this lane has no source work."

**Evidence.** The host-campaign controller session record 2026-11-11 ran the CIU lane for `ciu-v7.24.1` with the previous release `ciu-v7.24.0` as base. That release changed no file under the lane's source scope, so the run spent about four minutes on a baseline before ending `NO_MUTANTS`/exit 5. A broader base produced 9-10 source files and 627 candidates. CIU's lane declares `base_source = "request"`, so RG-26's `--base` passthrough was followed exactly; the missing capability is the source-diff preflight, not base propagation. The netcup campaign contract that records and freezes the base is NC-37.

**Proposed minimal solution.** Before any baseline for a delegating lane whose rigor/judged mode can discover mutation candidates, resolve `<base>` and `<target>` to immutable commits and run a read-only `git diff --stat <base> <target> -- <source paths>`. The source paths must come from the lane's declared/derived Assay comparison scope; if no trustworthy scope is exposed by the lane inventory or declaration, refuse without defaulting to the repository root. With no changed files, stop early with a named `NO_SOURCE_CHANGES` planning result that is not a mutation PASS and does not claim `NO_MUTANTS`; with changes, disclose the resolved commits and changed-file count in the run plan/disclosure. Do not pass a base into an R2 lane without this check once the preflight ships. Cache nothing across invocations and do not treat the check as evidence that the baseline/tests pass.

**Where.** `run-gate-project/run_gate.py`: the RG-26 `plan_comparison_base`/disclosure path and the pre-baseline sequence; Assay lane inventory or an explicit comparison-scope field needed to derive source paths; `run-gate-project/SPEC.md`, `CONSUMERS.md`, and `docs/DESIGN-GUIDE.md`; `run-gate-project/tests/test_run_gate.py` with fake Git repositories and a fake Assay inventory.

**Acceptance test idea.** A delegating R2 lane with a base whose diff touches the declared source path proceeds and discloses both commits plus the changed-file count. The same lane with a tests-only diff stops before materialization or baseline with `NO_SOURCE_CHANGES`. An unresolved ref refuses with both refs named; an unavailable comparison scope refuses and never assumes `.`. A non-delegating lane and an R0/R1 lane retain current behavior. Hand-removing the diff call, defaulting the scope to the repository root, or mapping an empty diff into ordinary `NO_MUTANTS` fails its focused oracle.

**Priority.** Medium. The cost is already measured and grows with full-suite per-candidate campaigns, while the generic preflight prevents both wasted work and hidden base drift.

**Close when.** Delegating mutation lanes disclose the resolved commits, source scope, and changed-file count before baseline; an empty source diff stops early with a distinct planning refusal; unavailable scope and unresolved refs fail closed; and the non-delegating/control lanes plus documentation pass on a clean final commit.

**Addendum OPEN 2026-11-24 (docs-only diff reports FAIL, not a not-applicable verdict).** Second measured case, this time on a diff with no code at all (docs only). A remote-gate run of nyxloom's `session-extract` mutation lane with `--base 54f9d5cd7` at head `16ee4d550` ran the whole baseline and ended `run-gate: lane 'session-extract' verdict FAIL; exit_code 5; reason NO_MUTANTS` (run-gate 25.7.0; evidence `/workspaces/vbpub/.controller-state/platform/logs/plat-22d0-nyxloom-session-extract-base-v1001-132519.log`, lines 21-22). A lane whose base..head diff has nothing to mutate is not a failed gate: the controller has to read the log to learn that the FAIL is vacuous. Fix, in addition to the pre-baseline `NO_SOURCE_CHANGES` refusal above: when the diff has no files in the lane's source scope (or Assay reports `NO_MUTANTS` with `planned=0` for a request base), run-gate reports `NOT_APPLICABLE` (preferred; exit code distinct from FAIL) or a disclosed vacuous PASS, never FAIL exit 5. Acceptance: a docs-only `--base` run on a mutation lane yields the not-applicable verdict and the verdict JSON names base, head and zero in-scope files; a code diff whose mutants all fail to plan (Assay B552 case) stays `INCONCLUSIVE/NO_MUTANTS`, not not-applicable.

## RG-264 — native R2 worker/resource identity semantics vary by Assay generation

**Status:** RESOLVED 2026-11-11 by Assay B529 and the version-scoped docs. Severity at filing: major. Source: host-parallel R2 controller record 2026-11-11. Related to Assay B088/B527 and supervisor preflight contract NC-41.

**Problem (historical).** Under Assay <= 12.1.1, changing `judge.mutation.jobs_max` or Run-Gate resource configuration changed the whole judged-tree identity, so a resume replanned finished candidates. Starting with Assay >= 12.2.0, B529 projects those execution-resource settings out of judge identity and records their digest separately. An unconditional warning is therefore false for new campaigns; docs must name both boundaries and preserve the rule that changes to tests, sources, `argv`, `env`, or Assay version still invalidate.

**Evidence.** The host-parallel R2 controller record changed the CIU lane configuration and observed all 627 candidates become pending after 355 candidates had finished under the tag-time identity. B529 reuses `killed` and `survived` records across resource changes and re-executes resource-sensitive `crashed`, `hung`, or `budget_exceeded` records when their resource digest changes.

**Resolution.** README, CONSUMERS, LANE-AUTHORING, DESIGN-GUIDE, the T3 design, the CIU lane comment and both affected Unreleased entries state the Assay <= 12.1.1 and Assay >= 12.2.0 boundary. CONSUMERS owns the detailed projection and resume behavior; the other docs link to it. The Run-Gate docs-sync guard requires both version tokens, the invalidation behavior and the consumer link, and rejects the former unconditional sentence.

**Where.** `ciu/assay.toml`, `ciu/CHANGES.md`, `run-gate-project/README.md`, `CONSUMERS.md`, `LANE-AUTHORING.md`, `docs/DESIGN-GUIDE.md`, `docs/DESIGN-lane-rework-2026-11.md`, and `tests/test_test_tier_docs.py`. Assay B529's authoritative projection details are in `assay/docs/CONSUMERS.md#resource-settings-are-not-judge-identity-b529`.

## RG-269 — tests replace shared `os.*` syscalls process-wide and depend on Pytest's private filesystem usage

**Status:** FIXED 2026-11-16; syscall fakes were scoped in the pytest 9.2
audit, with an explicit delegation oracle added here. Pytest 9.2 calls
`os.fstat` during capture and teardown. The
closeout reader, Docker-socket preflight, control-socket preflight,
namespace-inode, migration, lane-log, and progress-reader tests originally
replaced shared `os.fstat`, `os.stat`, `os.lstat`, `os.open`, `os.fdopen`, or
`os.read` with incomplete or raising fakes for every caller.

**Contract.** A process-wide `os.*` patch must match the descriptor or path
under test and delegate every other call to the saved real function. It must
preserve the original accept/truncate, socket-refusal, indeterminate-metadata,
mode-migration, best-effort logging, and invalid-progress oracles. This
generalizes RG-268 from one incomplete `st_size` result to the patch's
process-wide scope.

**Close when.** No non-delegating exact-symbol test patch remains in the
Run-Gate selftest, the focused image gate passes the touched tests, and a
deliberate removal of an unrelated-call fallback fails the owning test.

**Resolution.** The pytest 9.2 audit (`0d9de342f`) scopes the Run-Gate
`fstat`, `stat`, `lstat`, `open`, and `fdopen` fakes to the descriptor or path
under test and delegates every unrelated call to its saved implementation.
This wave adds a direct assertion that the foreign-owner `fstat` fake returns
the real result for a separate descriptor.

**Evidence.** The registered `selftest --allow-dirty` hand-mutant removed the
unrelated-descriptor fallback and was killed by
`test_a_file_owned_by_someone_else_is_refused_untouched` (1 failed, 3,273
passed, 1 skipped). The fallback was restored. The registered selftest on the
branch head passed (3,274 passed, 1 skipped).

## RG-271 — decide whether tester-base should pin or float pytest

**Status:** OPEN; operator policy decision pending. No tester-base files were changed.

**Why Run-Gate owns it.** Run-Gate executes project lanes in tester-unified, so the pytest version supplied by tester-base is an estate-wide test-runner compatibility fact.

**Question.** Should tester-base pin pytest, or float it within a declared compatibility range?

**Context.** The old tester-unified image carries pytest 9.1.1 and the new image carries pytest 9.2.0 on the same Python 3.14.7. Pytest 9.2 calls `os.fstat` during capture and teardown, exposing tests whose process-wide filesystem fakes did not delegate unrelated calls. The audit fixed the observed test hazards; the image policy remains an operator decision.

**Close when.** The operator records the selected pin-or-float policy, how the effective version is recorded and checked before project lanes run, and whether projects may declare a narrower runner-version floor.

## RG-265 — native R2 cannot be sharded across containers, merged, carried over a judge change or restricted to a candidate list from Run-Gate

**Status:** FIXED IN THIS BRANCH (`run-gate-r2-flex-20261111`, 2026-11-11; merge pending review). Requires Assay 12.2.0 (B529-B531).

**Problem.** The 2026-11-11 host campaigns could only use more of a host by raising `--jobs` inside one container (whose CPU/memory caps bound it) and lost 355 finished candidates on a config change. Assay's `--shard` existed, but one Run-Gate lane could not run twice at once (one in-flight record, one store with Assay's per-store lock, one verdict path), and nothing merged shard state.

**Fix.** `--shard K/N` runs the lane as instance `<lane>.shard<K>of<N>` (in-flight record, container name and labels, history key, `.assay/{verdict,progress}-<assay_lane>.<lane>.shard<K>of<N>.*` artifacts and the matching closeout family, store `.run-gate/assay-shards/<project>/<lane>/<assay_lane>/<K>of<N>` -- all its own, keyed by the Run-Gate lane as well as the Assay lane) and reads the main store via Assay `--merge-state`. `--merge-shards N` STRICTLY merges all N stores (each must exist and pass Assay's `--merge-shard-store`) into the main store and writes the whole-lane verdict. `--carry-over`/`--carry-over-reason`, `--merge-state`, `--only-candidates`, `--exclude-candidates` pass through; paths must be under the checkout or worktree; the judge's support is checked in-container from `assay run --help` (dev builds fail the version floor). Runs are recorded `selective` with an `r2_flex` block. Non-flex lanes generate a byte-identical inner script.

**Independent review (deepseek, FIX-FIRST on `d664a1428`), fixed:** B1 `--merge-shards` never creates a missing store, refuses absent stores before admission (default state root) or in the lane script (container `state_root`), and uses Assay's STRICT `--merge-shard-store`; B1a `--shard` refuses exec-mode and `resources.shared` lanes by name; B2 the Assay 12.2.0 floor is checked from the inventory version before admission; B3 shard artifacts and stores are keyed by the Run-Gate lane as well as the Assay lane; B4 README/SPEC (R-53, R-53a)/LANE-AUTHORING/CONSUMERS synchronized and pinned by doc tests; a shard of an ephemeral lane refuses an image absent from the host.

**Named limits.** Test-level shared fixtures (a golden DB file, fixed ports, browser session names) are the lane's concern. A cross-host merge needs the remote shard stores copied to the merging checkout. Two concurrent flex runs of one Run-Gate lane with the same `K/N` are prevented by the in-flight record, not by the store path.

**Tests.** `tests/test_run_gate_r2_flex.py`.

## RG-266 — `jobs = "auto"` places one R2 worker per CPU, so I/O phases leave CPUs idle

**Status:** FIXED IN THIS BRANCH (`run-gate-r2-flex-20261111`, 2026-11-11; merge pending review).

**Problem.** Operator 2026-11-11: "io phases should not block cpu." A candidate's clone materialization, imports and result writes are I/O-bound, so `min(jobs_max, cpu_cap, ...)` left CPUs idle during those phases.

**Fix.** `[resources] r2_oversubscribe` (decimal `"1.0"`..`"4.0"`, every resources scope) multiplies the CPU term: `floor(cpu_cap * factor)`. Default `"1.0"` after the independent review (no two-slot controller measurement yet); `"1.5"` is the recommended opt-in. Memory, `jobs_max` and remaining candidates still bound the count; the container CPU quota still caps CPU use. The factor is disclosed in the INFO line and history.

**Named limit.** Opting into `"1.5"` raises the auto count (3 CPUs -> 4 workers) when memory and `jobs_max` allow; its contention with a second concurrent gate slot is not yet measured.

**Tests.** `tests/test_run_gate_r2_flex.py` (oversubscription section).

## RG-267 — measure native-R2 serial, three-worker and 1.5x-oversubscribed execution on CIU and PWMCP lanes

**Status:** OPEN (filed 2026-11-12); severity: medium (the default remains at the conservative `1.0` until host evidence justifies a change). Depends on the `r2_oversubscribe` implementation in RG-266; no implementation in this documentation-only filing.

**Problem.** RG-266 makes CPU oversubscription explicit and leaves `r2_oversubscribe = "1.0"` as the default because no two-slot controller measurement existed. A one-worker-per-CPU policy can leave CPUs idle during candidate clone/materialization, import, and result-writing phases, but `1.5x` may also increase memory/IO pressure or reduce throughput when another gate lane shares the host. The current evidence cannot distinguish a real wall-time gain from contention displacement.

**Proposed minimal solution.** Run a controlled host study on the native R2 CIU and PWMCP lane shapes at the same source/judge identity and with comparable candidate windows: (1) serial `jobs = 1`, (2) `jobs = 3`, and (3) `jobs = "auto"` with `r2_oversubscribe = "1.5"` on the three-CPU lane configuration. Repeat each case alone and beside a second representative gate slot. Record wall time, completed candidates in equal windows, CPU busy/utilization relative to the applied quota, memory peak and p95, CPU/IO/memory PSI, OOM/event counters, and whether the second slot's runtime regresses. Keep raw campaign evidence outside the repository; summarize host-independent distributions in the backlog closeout and release evidence. Inspect the result through the host queue rather than hardcoding host limits in a lane.

**Where.** `run-gate-project/tests/test_run_gate_r2_flex.py` for the implemented selection contract; `ciu/run-gate.toml`, `ciu/assay.toml`, `pwmcp/run-gate.toml`, and `pwmcp/assay.toml` for the measured lane shapes; `run-gate-project/CONSUMERS.md` and `docs/DESIGN-GUIDE.md` where the final default/opt-in guidance is recorded; controller/host-queue measurement records and resource-observation evidence.

**Acceptance test idea.** For each lane and each configuration, a report names the exact judged commit and worker selection, includes matched measurement windows, and reports wall time plus candidate throughput, CPU busy/quota, memory peak/p95, all three PSI series, and OOM/resource events. The two-slot cases report both lanes separately and identify any displacement or admission effect. A repeatable analysis command or script compares the distributions without host-name normalization. The closing decision either changes the repo default with documented break-even evidence or records why `1.0` remains the safer policy.

**Priority.** Medium. Oversubscription is an operator-visible scheduling default, and changing it from a single-lane anecdote risks harming concurrent release work.

**Close when.** The CIU and PWMCP serial, three-worker, and 1.5x-oversubscribed campaigns have comparable evidence with and without a second gate slot; the report records runtime, throughput, CPU, memory, and PSI distributions plus resource events; and either the default is updated with measured justification or the existing `1.0` default and its named limits are retained by an explicit evidence-based decision.

## RG-268 — the save-container-logs foreign-owner test fake lacks `st_size`, so a rebuilt tester image makes selftest fail

**Status:** FIXED 2026-11-16; priority minor for product behavior, major for clean selftest evidence on
rebuilt images. Source: r1002 reinstall execution record 2026-11-12.

**Problem.**
`tests/test_run_gate_rg2.py::TestSaveContainerLogsCreation::test_a_file_owned_by_someone_else_is_refused_untouched`
monkeypatches `run_gate.os.fstat` with a `_Foreign` object that supplies only `st_uid`
(`tests/test_run_gate_rg2.py:240-245`). The patch replaces the shared `os.fstat` module-wide, so any other code
that calls `os.fstat` while it is active receives the incomplete object. The production path itself is correct:
`run_gate.py:8427-8431` opens the file, checks `os.fstat(fd).st_uid`, returns on a foreign owner and only then
calls `os.ftruncate`, so the foreign-owned target is never truncated. Under the Python 3.14.7 runtime in a
newly rebuilt `tester-unified` image, the incomplete fake is read for `st_size` during the context-manager
teardown (`contextlib.__exit__`) and raises `AttributeError: '_Foreign' object has no attribute 'st_size'`.
The test fails after the ownership refusal path ran, because of the test fake, while the production ownership
guard remains intact.

**Evidence.** The r1002 reinstall execution record 2026-11-12 ran the registered Run-Gate selftest on a freshly
built image and observed 1 failed / 3,210 passed / 1 skipped. The only failure was the named test, with the
exact `st_size` error (traceback in `contextlib.__exit__`). On the older image it had passed, so a clean source tree can become red solely because
the selftest image was rebuilt with a newer interpreter. Earlier records had already observed the same test
fake as fragile.

**Minimal solution.** Make `_Foreign` a transparent delegation wrapper around the real `os.stat_result`
(for example `__getattr__` delegates every field, then `st_uid` is overridden) or patch only the ownership
predicate instead of the complete `fstat` API. Keep the test's actual oracle: a foreign-owned existing target
is refused and its bytes remain untouched. Do not change `save_container_logs` for a test-fake defect.

**Where.** `run-gate-project/tests/test_run_gate_rg2.py`,
`TestSaveContainerLogsCreation.test_a_file_owned_by_someone_else_is_refused_untouched`. Production
`save_container_logs` remains unchanged.

**Acceptance test idea.** In a tester-unified image with Python 3.14, the focused test reaches the intended
ownership refusal and confirms the target bytes are unchanged even when the fake override supplies only a
different uid. A fake with an incomplete stat shape fails test-construction validation rather than
masquerading as a product failure. The clean full selftest reports zero failures.

**Priority.** Minor. This does not weaken the production guard, but it invalidates clean selftest evidence on
every image rebuild.

**Close when.** The foreign-owner test delegates a complete stat result and passes under the rebuilt
tester-unified Python, the full registered selftest passes on a clean final commit, and no production
ownership behavior was changed to accommodate the fake.

**Resolution.** The test fake wraps the real `os.stat_result`, overrides only
`st_uid`, and delegates every other attribute. The owning test asserts the
mode, size, and timestamp fields while preserving the actual refusal and
untouched-byte oracle. `save_container_logs` production behavior was not
changed.

**Evidence.** Commit `3c9e9840f` records a clean Run-Gate selftest PASS on
`925afcab3` after the shape fix. The registered selftest on this branch head also passed (3,274 passed,
1 skipped); the fix was released in run-gate 25.5.0.

## RG-270 — restarting an old-checkout campaign with carry-over needs the source-backed judge documented

**Status:** FIXED 2026-11-16; priority should-fix for T3 restart
operability. Source: 2026-11-12 host R2 restart record; cross-reference
assay B529-B531, B535 and NC-42.

**Problem.** Internal Assay lanes are source-backed: when
`assay_command` is omitted, Run-Gate installs `<selected-worktree>/assay`
editable at lane runtime and verifies the imported source
(`run-gate-project/run_gate.py:9644-9725`). The tester image deliberately does
not contain Assay (`tester-unified/README.md:143-147`). A persistent T3
checkout at an older release tag therefore keeps that checkout's older judge
even after the image and Run-Gate are upgraded. Run-Gate 25.5.0 correctly
refuses `--carry-over`/`--shard` below the flexible Assay floor, but the
restart documentation does not explain that replacing the image cannot change
the source-backed judge. The refusal checks the selected judge's `assay run
--help` for the flex capability and names the Assay >= 12.2.0 floor
(`run-gate-project/run_gate.py:14254-14257`,
`run-gate-project/CONSUMERS.md:772-776`).

**Minimal solution.** Add a "restart an old campaign after a judge upgrade"
recipe to Run-Gate's consumer documentation: identify the judge from the
selected checkout; replace only `assay/` with the intended newer Assay source in
a reviewable checkout commit (preserving the judged project and its tests);
then use the normal carry-over flags. State that these flags require Assay
>= 12.2.0 and that the reason must identify the judge-only checkout change.
Link the runner's persistent-checkout and fixup procedure rather than copying
its commands.

**Where.** `run-gate-project/CONSUMERS.md` (native R2 restart/carry-over
section), with a link from `run-gate-project/README.md`; cross-reference
`scripts/netcup/runner/README.md` and NC-42. No runtime change is requested.

**Acceptance test idea.** A docs contract checks the source-backed judge fact,
the >= 12.2.0 flexible-run floor, the judge-only checkout recipe, and the
carry-over reason obligation. A fake old checkout and newer Assay tree prove
that the documented replacement changes only `assay/`; a floor fixture proves
the recipe remains unavailable for an older judge.

**Close when.** The consumer guide gives one complete old-checkout carry-over
restart recipe, its documentation test passes, and the recipe is exercised
successfully against an old-tag checkout whose project sources remain
byte-identical.

**Resolution.** CONSUMERS now explains that the selected worktree supplies the
judge, gives the judge-only `assay/` update and review procedure, sets the
Run-Gate 25.5.0 and Assay 12.2.0 floors, and requires a carry-over reason that
names the judge-only change. It links the persistent T3 runner procedure rather
than reproducing its commands. README and DESIGN-GUIDE explain the fact and
rationale; a docs contract pins all three.

**Evidence.** `test_old_source_backed_checkout_restart_recipe_is_complete`
checks the recipe and docs links. In a throwaway Git worktree at
`run-gate-v25.4.1`, checking out `assay-v12.2.0` changed 126 paths, all under
`assay/`, and no project source or lane declaration. Existing flex-floor tests
cover refusal below Assay 12.2.0. The full registered selftest previously
passed this documentation contract, as does the registered selftest on the
branch head.

## RG-272 — a valid request base on a merge-commit HEAD produces zero mutation candidates despite changed source

**Status:** FIXED 2026-11-18 by assay B552 (filed 2026-11-12; the title said
"non-tag checkout" until 2026-11-18, which was misleading: the trigger is a
MERGE-commit `HEAD`). The fix is assay's, in commit `94809846b` plus its review
round `5cfb6fbf6`, merged to main in `a429c0761`; no assay release contains it
yet. Priority was should-fix for an R2 lane that delegates its comparison
base. Source: [KSM evidence report](../mdt-cockpit/docs/evidence/hosts-ksm-instances-REPORT-2026-11-12.md)
sections 0.8 and 10.1. Related: RG-26 and RG-263; this is distinct from RG-263's
empty source-diff case.

**Problem (as reported).** The same CIU lane and `--base ciu-v7.22.0` produced
`INCONCLUSIVE/NO_MUTANTS` with `planned=0` on a non-tag main checkout, in
both single and sharded runs. On a checkout at the `ciu-v7.25.0` commit plus
one empty commit, the same base produced 715 candidates. The report records
4,292 insertions under `ciu/src` between the base and the main target.

**Fix (assay B552).** For a lane that declares `judge.base_source = "request"`,
assay's `git.resolve_base` and `git.base_resolution_mode` now take
`delegated=True`: the requested base resolves to `merge-base(request, HEAD)` on
every HEAD shape, and the verdict records `base_resolution = "merge-base"`.
`assay_analysis`'s campaign reconstructs a delegated base the same way
(`5cfb6fbf6`). No Run-Gate code changed for this entry. See assay's backlog
entry B552 (`assay/nyxloom-trove/4-backlog.md`).

**Remaining caveat.** A lane that does not declare `base_source = "request"`
(a lane-declared `judge.base`) still takes the first parent on a merge-commit
HEAD, by B008's deliberate rule, so a `--base` given to such a lane does not
change the comparison there.

**History (diagnosis 2026-11-18, kept for the record).** The reported non-tag
`main` HEAD (`b6a6274df`, `ciu-v7.25.0-9`) is a merge commit and the
tag-plus-empty-commit control is not. Before B552, `resolve_base` answered a
merge `HEAD` with its first parent and ignored the supplied base; the first
parent of `b6a6274df` is the `ciu-v7.25.0` tag commit, where
`git diff first-parent..HEAD -- ciu/src` is empty, while
`git diff ciu-v7.22.0..HEAD -- ciu/src` is 14 files and 4292 insertions, the
report's figure. The workaround until the fix is released: run the campaign
from a non-merge HEAD (a detached commit on the tag).

## RG-273 — lane containers do not opt in to KSM (ciu does)

**Status:** IMPLEMENTED and released in Run-Gate 25.6.0 (tagged 2026-11-12).
tester-base and tester-unified were rebuilt from the published wheel and
deployed on 2026-11-12 with the KSM label; controller smoke confirmed preload.
No host lane-level `ksm_merge_any` or `pages_sharing` smoke has been recorded.
Netcup NC-53 tracks runner-script synchronization and the selected
`run_gate_bins` profile check.

**Problem.** CIU provides a libc-free preload shim that calls
`prctl(PR_SET_MEMORY_MERGE, 1)`, but Run-Gate's ephemeral containers did not
load it. KSM cannot merge anonymous pages that the process has not marked
mergeable. The first attempted Python-helper/image-label implementation was
superseded; the corrected design reuses CIU's shipped source through
tester-base.

**Fix.** tester-base builds the shim at
`/usr/local/lib/ksm-optin.so`, advertises that path with
`org.vbpub.tester.ksm-optin`, and verifies its checked-in source copy
matches CIU's canonical `ciu/src/ciu/data/ksm-optin.c`. Run-Gate adds this
library to the same read-only `/etc/ld.so.preload` list as eatmydata when
needed. KSM defaults on for ephemeral lanes; lane/global booleans and
`RUN_GATE_KSM`/`--ksm`/`--no-ksm` control it. An absent image label is
disclosed once and remains compatible. Fix round 3 also makes the canonical
shim silent whether `prctl` succeeds or fails, and treats Docker's `No such
image` response like a missing label so the existing pull-on-run path remains
available; other Docker inspect failures remain infrastructure errors. A
host-wide `pages_sharing` delta is recorded as best-effort telemetry. Measured
identical anonymous pages merged substantially, while pytest workers shared
only about 1 MiB across roughly 390 MiB anonymous, so workload-specific opt-out
remains available.

**Where.** Run-Gate `run_gate.py`, fake-Docker coverage and the docs triad;
tester-base Dockerfile, synchronized C source, source-hash/build tests and
docs triad; the tester-base source hash consumers in CMRU and tester-unified.

**Acceptance.** Registered Run-Gate selftest and tester-base lane(s) pass on
the final commit. Evidence records preload composition with and without
eatmydata, missing-label and missing-local-image notices with container start,
config/environment/CLI precedence and validation, source synchronization,
silent real-shim subprocesses under actual and test-forced syscall results,
and a zero-`DT_NEEDED` shim build where `readelf` is available. This backlog
change did not rebuild images; the 2026-11-12 rollout rebuilt and deployed
tester-base/tester-unified with the KSM label, and controller smoke confirmed
preload. Host lane-level KSM evidence remains open under TB-16. Run-Gate 25.6.0
is released.

## RG-275 — lane campaigns cannot be placed across compute hosts

**Status:** OPEN (filed 2026-11-12, design only, rev 5); Enhancement. Design
record:
[`docs/DESIGN-compute-hosts-and-campaigns-2026-11.md`](docs/DESIGN-compute-hosts-and-campaigns-2026-11.md).
Cross-references: RG-56 (atomic reservation), RG-265/RG-266, LR-KI-10/11
(`docs/DESIGN-lane-rework-2026-11.md` §3), netcup NC-42, NC-48, NC-52, assay
B529-B531, ciu CIU-93 (`ciu host enroll`).

**Problem.** A long lane campaign (native R2 first) is placed on hosts by hand.
The operator picks the host, `--instances`, `--jobs` and the cross-host shard
offsets, copies shard stores by hand and starts the merge
(`scripts/netcup/runner/README.md` "Persistent T3 R2 campaigns"). The lane's
`resources.memory` serves as both the container cap and the only admission
number, so caps are multiplied per instance and CPUs stay idle. Nothing records
which campaign holds which share of which host. Supervision is a host-local
bash script under `scripts/netcup/`, although nothing in it is
provider-specific.

**Decision (design rev 5, operator interviews 2026-11-12, two independent
reviews answered).** One small central scheduler/distribution service on the
controller host (working name `fleetd`, own user, no Docker access) owns host
state, named batch jobs, allocation and the campaign tick. Clients reach it only
through group-gated observe and control Unix sockets: the cgprofile layout,
without peer-uid authorization, endpoints delivered by the host endpoints
record. Run-Gate stays the lane layer:

- `run-gate campaign plan|submit|status` is the client;
- `run-gate campaign supervise` executes instances on the hosts.

Further decisions (rev 4, operator interview 3):

- **Enrollment** uses the implemented `ciu host enroll`, run as the fleetd
  user: per-host keys, `restrict`/`from=`/forced-command entry, rotation,
  `--revoke-old`, re-enroll after a reinstall. Provider credentials stay out
  of fleetd.
- **Lanes declare demand** (`[lanes.<lane>.demand]`): RAM per unit (median and
  high class) and wall time at the Geekbench reference speed. A lane declares
  nothing about hardware.
- **Wall time** is extrapolated from Geekbench single-core scores (linear;
  double the score means half the time for CPU-bound work) times one learned
  correction factor per host.
- **RAM drives placement:** per-candidate RAM from Assay history builds
  per-host candidate lists (`--only-candidates`) that mix low- and high-RAM
  candidates, route big candidates to big hosts, and retry memory crashes
  once on the biggest host. Expected charges are summed against RAM for
  lanes x 1.5. A single candidate's routing and retry are bounded by
  physical RAM, never by the overcommitted budget.
- **No leases.** Batches run as idempotently named jobs, re-adopted after a
  restart. A host lost for more than 30 min has its batches re-queued.
  Duplicates are ignored by a strict merge manifest (one owner store per
  candidate). The deadline is a progress-based stall detector. fleetd and
  ctlstat show progress and ETA.
- **The cgprofile guard** samples every 2 s and acts on memory PSI `full`
  only, never while useful lane CPU stays high (except above a hard
  threshold). It ships in report mode. It freezes + reclaims the lane with the
  least progress per RAM, thaws when pressure stays low, and reads `/etc/cgprofile/guard.toml` plus drop-ins (SIGHUP). The
  control plane runs in a slice with `memory.min` and `cpu.weight` 10000. It
  needs an amendment of D-651 Q4 / ciu SPEC-V8 S21.4.1.
- **Preparation** overlaps only plan, workspace setup and staging.
  Candidates start after the host-local baseline, which is measured once per
  host per campaign.
- **The controller host runs no fleet work in the MVP.**

**Review follow-ups.** In design §4.3, a parked job contributes zero to
`O_h`; `thaw_reserve_h` is the only term that reserves its expected charge, so
the job is not charged twice. The design report's note to add the
`fleetd_endpoints` component “when estate-req merges” is stale: estate-req has
merged, but the component is not in `ESTATE-REQUIREMENTS.toml` yet. The design
doc plans to add it in WP3, so it is not an available input today.

**Where.** Run-Gate: the lane schema, the `campaign` client and `supervise`.
A new `fleetd` project for the service. cgprofile for the guard. Assay for
frozen-candidate invalidation and the host-local baseline cache. ciu for the
`host enroll` extension. The `scripts/netcup/runner` wrapper.

**Work packages.** WP0-WP13 in design §5.2. The first stage is WP0 (schemas)
+ WP1(a) (facts collector) + WP2 (`fleet plan` library/CLI and
`run-gate campaign plan`), with no daemon; it places by declared RAM until
WP8 profiles host runs. The daemon (WP3) depends on MDT-086. Batch dispatch
(WP5) depends on WP8 (measured RAM) and WP13 (baseline cache).

**Close when.** WP2-WP6 have landed with their oracles:

- the allocator never exceeds host capacity or a lane's bound (property tests
  and mutants killed);
- placement never exceeds a host's RAM budget, no single candidate exceeds a
  host's physical RAM for lanes, and high-RAM candidates go only to hosts
  that can run them;
- a fake-transport campaign survives host loss and a service restart
  (jobs re-adopted by name), and its merge manifest ignores duplicate runs;
- placement and thaw tests prove a parked job is excluded from `O_h` and
  charged only through `thaw_reserve_h`;
- one real two-host campaign PASSes with its placement, named batch jobs and a
  predicted-against-actual ETA recorded.

## RG-276 — the Run-Gate campaign-plan client is not implemented

**Status:** OPEN (filed 2026-11-13); Enhancement. Design record:
docs/DESIGN-compute-hosts-and-campaigns-2026-11.md, §4.4 and WP2 in §5.2.

**Problem.** fleetd MVP-A now accepts a candidate table, a host-facts set, and
the lane's [lanes.<lane>.demand], then emits a deterministic per-host plan
and run-gate <lane> --only-candidates FILE commands. Run-Gate has no
campaign plan verb to derive the candidate table from Assay records, assemble
the host set, invoke fleetd, or present the result in its own CLI.

**Contract for the follow-up.** Add a read-only run-gate campaign plan
client. It derives candidate IDs and measured per-candidate RAM/time from the
existing Assay plan and final records, reads lane demand from the selected
Run-Gate TOML, accepts a caller-supplied host set/facts file until fleetd's
daemon exists, and invokes fleetd's planner library or CLI. It prints the
per-host candidate lists and existing --only-candidates FILE commands. It
must not start campaigns, probe hosts, add transport, or invent facts.

**Prerequisite.** Released Run-Gate refuses `demand` as an unknown lane key
(`LANE_KEYS`, `_check_keys` in `run_gate.py`), so a project cannot yet keep the
table in its own `run-gate.toml`; fleetd's CLI reads it from a separate TOML
file until the loader accepts and validates `[lanes.<lane>.demand]` (RG-275).

**Close when.** Candidate/facts/demand assembly is covered by deterministic
contract tests, output matches fleetd's fleet-plan/1 behavior, and the
Run-Gate registered lane plus docs gates pass.

## RG-277 — forward the candidate-owner manifest to Assay's strict merge

**Status:** OPEN (filed 2026-11-13); Enhancement. Related: fleetd FD-008 and
Assay B544.

**Problem.** fleetd MVP-B-lite collects verdict and progress files into one
candidate-level result, but it cannot ask Assay to merge per-host state stores
into one strict same-judge whole-lane verdict. Assay's planned
`assay-merge-manifest/1` contract owns candidate ownership and merge rules;
Run-Gate must not duplicate or interpret those rules.

**Contract for the follow-up.** Add a campaign closeout option that accepts
the explicit Assay merge manifest and forwards it unchanged to the supported
Assay merge verb. Validate that the supplied file is present and pass its path
through the same controlled argument-building path used for other Assay
inputs. Preserve the ordinary single-store closeout path. Do not infer owner
stores from host names, read candidate records to choose a winner, or silently
fall back to the lite JSON result.

**Close when.** A fake Assay invocation proves the exact manifest path and
bytes reach Assay, malformed/missing paths fail before merge, the existing
single-store closeout remains unchanged, and the registered Run-Gate lane plus
consumer docs pass. The Assay gate separately proves strict merge semantics
under B544.

## RG-278 — Run-Gate 25.6.0 KSM R2 survivor test debt

**Status:** CLOSED 2026-11-14 by the survivor-test package; Run-Gate `selftest`
and the hand-mutant checks pass on its final commit. Related: RG-273, whose
KSM opt-in behavior shipped in 25.6.0.

**Scope.** The 25.6.0 R2 campaign left 23 rows classified as survivors: 17
non-equivalent behavior gaps and six equivalents. This entry closes the test
debt without changing shipped KSM behavior. The tests cover CLI opt-out and
ephemeral-only refusals (19158, 19161, both 19693 mutations, 19290),
high-water and unreadable-counter telemetry (15767, 15754), sequence and
history recording including nested forwarding (18960, 18969, both 18970
mutations, 18987, 19042, 19801), and owner/follower/attach measurement plumbing
(16135, 16319, 16802).

**Equivalent rows, recorded individually.** 15775 is equivalent because an
unavailable baseline and unavailable best delta are both `None` by
construction. 2299, 15780, 15794, 15808, and 16926 change only `flush=True`
on notices; their text and program decisions are unchanged.

**Evidence boundary.** Candidate 16300 remains counted as killed by the hang,
while its progress record says `budget_exceeded`; that verdict/progress
disagreement is filed under Assay B545. It is not changed by this test package.

**Close when.** The registered selftest passes on the final commit, with the
new tests included, and hand-mutating each of the four behavioral test groups
causes its owning oracle to fail.

**Not filed here.** The native-R2 supervisor retry observation and the
`jobs_max` versus `--instances` guidance belong to the runner, not to
Run-Gate: `--instances` is a `scripts/netcup/runner/run-r2-campaign.sh`
option and the supervisor lives there. They are recorded as confirmations
under netcup NC-36 and NC-49.

## RG-281 — the repo-level run-gate skill has no install or check path

**Status:** OPEN (filed 2026-11-15 during the estate-wide skills refresh);
severity: minor (documentation drift, no gate behaviour).

**Problem.** `run-gate-project/.claude/skills/run-gate-cli/SKILL.md` is
hand-written and versioned with the tool, but nothing installs it: cmru, ciu and
pwmcp ship a cli-extended `skills` verb that stamps the installed copy and makes
`skills check` exit 1 when it is stale, and run-gate has none. The refresh
measured the drift this permits — the 2026-10 text said "rev 49, unreleased" for
a released 25.6.0, never named `--jobs`/`--workers`, RG-265's shard/carry-over/
targeted-candidate set, `--allow-main-checkout`, KSM opt-in, `network` policy
or `io_sync`, and did not describe the worktree base derivation. A consumer that
copied it once has been reading a skill three releases behind.

**Wanted.** Adopt the cli-extended `skills` verb (as cmru/ciu/pwmcp do), package
the SKILL as data under the run-gate distribution, and either retire the
repo-level `.claude/skills` copy to a pointer or keep it as the source both the
package and `skills install` read. `run-gate skills check` then fails on a stale
install, which is the only mechanism that cannot be forgotten.

**Close when.** `run-gate skills install|check|list|uninstall` exist and work
against a tmp destination; `check` goes red on a stale copy and green after
install; the existing `test_assay_resume_state_contract_is_documented_in_spec_and_skill`
still passes against the packaged path; and the docs name the install step.

## RG-282 — lane declarations in any project merge without the run-gate-project `selftest` lane (gate-coverage gap)

**Status:** OPEN (filed 2026-11-15); severity: major (a merged package left `main` red in the run-gate-project `selftest` lane; found only by a later estate run). Same family as cmru KI-174 (`cmru/KNOWN_ISSUES_TODO_BACKLOG.md`): an estate-wide guard lives in one project and the packages that can break it are judged only by their own project lane set. Coordinate the selection mechanism with KI-174; one path-triggered mechanism should serve both.

**Observed (run).** `main` at 4503bc7e1 fails `selftest` with `assay/run-gate.toml:[lanes.rust-r1-qualification] runs Python in a project with Cowtree importers but declares no Cowtree source or verified Assay artifact route`. The merged assay RustAdapter package added that lane (with `PYTHONPATH="src"` only); its own gate ran the assay lanes, not run-gate-project `selftest`.

**Root cause.** `TestEstateSourceAssayPythonPathGuard` in `run-gate-project/tests/test_run_gate.py` reads every project's `run-gate.toml` and Python sources (and `assay/pyproject.toml`, `run_gate.py`), so it constrains lane declarations everywhere. No lane selection ties an edit of a `run-gate.toml` outside run-gate-project to that lane. The guard did its job; the package simply never ran it.

**Instance fix.** The assay lane now declares `PYTHONPATH="src:{worktree}/libraries/cowtree/src"`, as its sibling Python lanes do. The guard was not changed: the lane imports source Assay, whose lazy copy-on-write workspace importer is a Cowtree importer, and the guard deliberately has no per-lane opt-out. The new test `test_real_rust_r1_lane_declares_its_cowtree_route` pins that lane against the real file with a hand-mutant.

**Second instance (2026-11-18, package P3b).** After RP-04 gave `scripts/debian-install-v2`, `scripts/truenas` and `truenas/tnt` Cowtree importers (the VM path resolver), `selftest` was red on origin/main with 27 lanes flagged (debian-install-v2 `r0-r1`, `fake-integration`; scripts/truenas 21 lanes; tnt `r0-r1`, `ux-focused`, `live-v27`, `live-update`). Fixed by adding `{worktree}/libraries/cowtree/src` to each lane's PYTHONPATH, no guard change. Guard blind spot noted for the coverage rule: a python command whose leading assignments are not only `PYTHONPATH=` (for example `PYTHONPATH=... PYTHONDONTWRITEBYTECODE=1 nice python -m pytest`) is not seen as a Python invocation, so tnt exports `PYTHONDONTWRITEBYTECODE=1` separately.

**Wanted.** A rule, enforced mechanically rather than by reviewer memory, that a change which adds or edits a lane in any tracked `run-gate.toml`, or edits the files the estate guards scan (`run-gate-project/run_gate.py`, `assay/pyproject.toml`, `assay/src/**/*.py` import statements of `cowtree`), includes the run-gate-project `selftest` lane in its gate set. The cheapest form is a path-triggered lane requirement in package-gate selection (run-gate or the nyxloom merge step) with the trigger list derived from the guards' own scan selection so the two cannot drift; the fallback is a checklist line in the package brief template.

**Close when.** A change that adds a lane to `assay/run-gate.toml` is refused or auto-extended with the run-gate-project `selftest` lane, shown by a test of the selection rule, and the trigger list is derived from the guard's own file selection.

## RG-283 — both host-blindness warnings prescribe a remedy that the same message (or the estate) cannot satisfy

**Status:** FIXED 2026-11-18 on branch `run-gate-20261118_045223-rg-bugs-20261118`
(pending merge and release). `admission_no_ceiling_warning()` names the profiler
daemon and `run-gate doctor` alone under a private cgroup namespace, the
`$RUN_GATE_CGROUPFS_ROOT` export alone when `memory.max` is absent and the
namespace is not private, and no remedy when `memory.max` is readable but not a
number; `host_docker_gid_unavailable_message()` names both variables, says the
host launcher publishes `$MDT_HOST_DOCKER_GID` and that nothing in the container
can derive it, and the profiling warning still appends what degrades. Tests:
`TestRg283WarningsNameOneApplicableRemedy`. The publisher itself stays RG-252.
Original filing (2026-11-16): severity: minor for each message, should-fix
for the class (a refusal/warning whose repair instruction is wrong trains
operators to ignore the warning). Source: the di2 KSM evidence report of
2026-11-12 (`reports/` outside the repository; the two lines are quoted below
as measured) and the 2026-11-16 pre-release gate report (finding F4).
Related, and deliberately NOT re-filed here: RG-252 owns the missing
publisher for the Docker GID fact itself; SPEC `R-29` owns the documented
decision that a host-blind admission is a WARNING plus shared-infra-only
admission rather than a refusal; RG-55/C7 owns the private-cgroup-namespace
explanation.

**Problem.** Two different "this process cannot see a host fact" warnings are
printed by two different code paths, and each one's repair instruction is
either impossible in the environment it is printed in, or asks the operator to
supply a fact that has no publisher:

1. **Admission (memory ceiling), `check_slice_memory_admission`, printed when
   the slice's `memory.max` is unreadable**:

   ```
   run-gate: admission WARNING: no derivable memory ceiling for slice
   dev-gates.slice (.../memory.max absent; export $RUN_GATE_CGROUPFS_ROOT if
   the host cgroupfs hides here) — /proc/self/cgroup is '0::/' and no slice
   directory is visible: cgroupns=private; host-side slice truth is only
   reachable through the profiler daemon (run-gate doctor's own 'profiler'
   check, RG-55/C7) — admission by shared-infra rules only
   ```

   The first clause tells the reader to `export $RUN_GATE_CGROUPFS_ROOT`; the
   second clause, in the SAME sentence, says the slice directory is not
   visible at all and that only the profiler daemon can answer — i.e. that the
   export cannot help. `cgroup_namespace_is_private()` is exactly the test that
   knows which case this is (`run_gate.py:3957-3972`), so the two remedies
   (`export` and `run doctor`) are distinguishable at the point the message is
   built, and today both are offered at once, before the one that applies.

2. **Profiling (Docker GID), `host_docker_gid()`'s `fail_infra` text surfaced
   through `print_profile_warning` as the per-lane WARNING**:

   ```
   run-gate: WARNING profiling: host Docker GID is unavailable; set
   $RUN_GATE_HOST_DOCKER_GID or $MDT_HOST_DOCKER_GID to the host Docker group's
   numeric GID — basic in-lane sampling only
   ```

   `host_docker_gid()` deliberately refuses every other source (RG-152: not the
   socket node's GID, not the group database), so the value is a fact that must
   be *published* by the host launcher. On a host without mdt host-setup
   nothing publishes it (RG-252), and the value cannot be derived inside the
   cockpit: the reporter measured exactly that on a freshly reinstalled host and
   had to hand-set the variable in the launcher. The message therefore asks an
   operator to type a number they have no way to read, from inside a container,
   and the per-lane line repeats it on every lane invocation of every gate run.

**Why it matters.** This is the estate's "an error message that prescribes a fix
must prescribe a *correct* one" rule, twice. It also confuses the two facts into
one: the 2026-11-12 report summarised both gate logs as "the host Docker GID was
unavailable, so profiling used basic in-lane sampling" — accurate about the
profiling line, but the same runs also printed the admission warning, whose
cause is the private cgroup namespace and whose remedy is not an export at all.
A collector that keeps one stream sees only one of the two (see the acceptance
test).

**Minimal solution.** Name the remedy that actually applies, and only that one:
in `check_slice_memory_admission`, print the `export $RUN_GATE_CGROUPFS_ROOT`
clause only when `cgroup_namespace_is_private()` is false (i.e. when the
cgroupfs root really is the wrong one), and print the `run doctor` /
profiler-daemon clause only when it is true; in `host_docker_gid()`'s message,
state that the value must be published by the host launcher, name the record
that carries it (or say plainly that nothing publishes it on this host yet and
point at RG-252's decision), and stop presenting "set $VAR" as the whole
remedy. Do not change either behaviour: both stay warnings (R-29, contract
Sec 4 obligation 3), and profiling keeps degrading to the basic sampler. Do not
add a fallback that reads the Docker socket's GID (RG-152 forbids it).

**Where.** `run-gate-project/run_gate.py` (`check_slice_memory_admission`
starting `:5113`, the warning block `:5144-5161`, `host_docker_gid` at `:9092-9116`, and
`print_profile_warning` at `:4603-4616`), `run-gate-project/tests/`
(`test_run_gate.py`'s admission and profiling-warning tests),
`run-gate-project/SPEC.md` (`R-29`'s warning text and `R-43`'s fallback text)
and, for the disclosed facts only, `run-gate-project/CONSUMERS.md`.
Cross-reference RG-252 (the publisher), RG-55/C7 (the namespace check) and
RG-59 (a *fixed* instance of the same class: the daemon-absent warning already
names its real cause).

**Acceptance test idea.** Two fixtures distinguish the cases: (a) a
private-namespace fixture (`/proc/self/cgroup` = `0::/`, `$RUN_GATE_PROC_ROOT`
injected) must emit a warning that names the profiler daemon and `run-gate
doctor`, and must NOT contain the `export $RUN_GATE_CGROUPFS_ROOT` instruction;
(b) a fixture with a readable `/proc/self/cgroup`, a wrong
`$RUN_GATE_CGROUPFS_ROOT` and an existing slice directory the reader misses
must emit the export instruction and must NOT claim the namespace is private.
A third fixture for the GID warning asserts the text names the publisher (or
says none exists) and does not present "set $VAR" as the only remedy. A
mutation that swaps the two branches must fail one of the two.

**Priority.** Minor per message, should-fix as a class. Neither message
changes a verdict, but both are printed on every affected invocation, and the
wrong instruction is what an operator will follow.

**Close when.** Each of the two warnings names exactly the remedy that applies
to the case it detected (verified by the case fixtures above), the Docker-GID
text either names a publisher or says that nothing publishes it yet, and the
SPEC `R-29`/`R-43` text quotes the same wording the code prints.

## RG-284 — a remote run cannot keep or reuse its checkout, so a lane pair that must judge one tree cannot run through the supported runner

**Status:** OPEN (filed 2026-11-16); severity: major for release qualification
through the runner (one whole class of lane is unreachable there), minor for
every other run. Source: the 2026-11-16 pre-release gate report (finding F2)
and the remote gate worker report of the same day. Related: assay `B551`
(a lane pair that only works in one checkout), NC-47 and NC-58 (which both
concern what a collected run *reports*, not the checkout's lifetime).

**Problem.** `scripts/netcup/runner/remote-gate.py` makes ONE throwaway checkout
per invocation and removes it when the job exits — on success and on failure
alike:

- the checkout's directory name is already a run identity,
  `CK=rg-<run name>-<sha12>` under `CKROOT=$HOME/checkouts/$REPO/.worktrees`;
- the job's `finish()` trap removes it (`rm -rf -- "$CKDIR"` plus the
  cockpit-side `docker exec ... rm -rf -- "$CKIN"`), after removing this run's
  lane containers;
- the run is started as `run-job rg-<name>`, and `run-job` refuses an existing
  run name.

So the identity that WOULD let a second invocation find the same tree is
computed and then thrown away; there is no `--keep-checkout`, no way to name a
checkout to reuse, and no documented way to run two lanes in one tree. Everything
a lane writes into that tree outside the collected artifact filter (NC-47:
`.assay/registered-gate/...`, `.run-gate/inflight/...`, a lane's own scratch under
`.assay/`) is destroyed with it.

That makes a whole class of lane unreachable through the estate's supported
remote route: assay's full `self-qualification` requires a same-commit
`tester-unified` receipt written into the SAME worktree by a previous lane
(`assay/tools/self-qualification-gate.sh`, `b105_report_check.py
--receipt-only`) — measured live: `ERROR; exit 2` in 11 s with an opaque
`container exit 2`, i.e. the full lane (the one carrying R2) cannot pass on a
remote host at all (assay B551). The persistent-checkout sibling
`run-r2-campaign.sh` has the opposite limitation: it requires
`$RUNNER_HOME/checkouts/<commit>` to exist, refuses any other commit and
refuses a dirty tree, and has no option to create it — so it can reuse a tree
only when a human made one out-of-band (NC-45 documents the neighbouring
layout constraint).

**Minimal solution.** One supported, explicit lifetime for the remote checkout,
expressed as a flag rather than inferred: `--checkout-lifetime
once|keep` (or `--keep-checkout`), where `keep` leaves the checkout at its
already-derived path, prints that path and its `HEAD`, and lets a LATER
invocation of the same repo at the same commit+tree re-attach to it — with the
existing safety checks preserved verbatim and applied to the re-attach: the
HEAD assertion (`git rev-parse HEAD == SHA`), a CLEAN tracked tree, and the
project directory present. A re-attach at a different commit/tree, a dirty tree
or a malformed path must refuse by name (compare `run-r2-campaign.sh`'s
refusals) rather than silently start a second checkout. Default stays `once`,
and the collected `result.json` records which lifetime was used and the checkout
path. Do not make the runner GC a kept checkout implicitly; a kept checkout is
stated to be operator-owned (NC-38 already asks for retention/disk policy).
`assay`'s cheaper alternative — a `kind = "sequence"` lane, which needs no
runner change — stays available and is B551's recommended first option; this
entry is the generic capability, not a substitute for that decision.

**Where.** `scripts/netcup/runner/remote-gate.py` (`render_job`, its
`JOB_TEMPLATE` heredoc, `finish()`/`CKROOT` handling, `cmd_run`'s argument
parsing and `collect`), `scripts/netcup/tests/test_remote_gate.py` and
`scripts/netcup/runner/README.md` (the remote-gate section, plus the
checkout-retention paragraph NC-38 owns), and `scripts/netcup/CONSUMERS.md`'s
remote-gate section.

**Acceptance test idea.** A fake host job with `--checkout-lifetime keep`
leaves the checkout and reports its path and HEAD; a second invocation of the
same repo/commit re-attaches (asserted: HEAD equal, tree clean, no second
directory created, the lane log shows the re-attach and the path). A kept
checkout at a different commit, or dirty, refuses by name and creates nothing.
The default invocation still removes its checkout and its lane containers, and
a `kill -9` of the client leaves no partially removed tree that a later
re-attach mistakes for a kept one. A `result.json` from each mode records the
lifetime used and the path.

**Priority.** Major for qualification evidence (a release-gating lane class is
unreachable), minor otherwise. Nothing in the estate currently tests this
lifetime because nothing could depend on it.

**Close when.** The documented flag keeps a checkout at a reported path, a
second same-commit invocation re-attaches under the HEAD/clean-tree checks
above, every mismatch refuses by name, the default still removes it, and the
runner guide and `CONSUMERS.md` describe the same two lifetimes.

## RG-285 — a language lane image carries no judge, so the LANE decided which Assay judged it

**Status:** FIXED 2026-11-16 (rev 60), SPEC `R-08f` / `R-57`. Severity:
enhancement for the missing capability, but the interim shape was a
correctness hazard (see "Why it was not merely convenience").

**Found by.** The operator decision of 2026-11-16 ("I recommend run-gate
providing the judge"), taken while the `hostobs` `assay-r1` lane was being
proven: `tester-unified-rust` ships python3 and NO pip and NO assay wheel, so
the lane could only reach the judge by setting
`PYTHONPATH=<worktree>/assay/src:<worktree>/assay/analysis/src:<worktree>/libraries/cowtree/src`
inside its own `bash -c` argv. That route works — it produced a real PASS and a
real negative-probe FAIL on the interim lane — and it was carried as an
INTERIM, with the migration left to a later package.

**Why it was not merely convenience.** Two defects, both structural rather than
cosmetic:

1. **The judge identity lived in the lane's shell text.** Nothing on disk could
   answer "which Assay, from which commit, produced this verdict": the run
   record carried the *lane's* commit and nothing else. Two projects could
   (and did) reach the judge through two different spellings, and a lane that
   forgot one path element silently ran the judge with a partially importable
   tree — the in-lane failure surfaced as whatever the judge's own import error
   happened to be. A declaration the loader validates replaces a heuristic the
   reader has to audit.
2. **The image decided the route.** A lane whose image happens to carry its own
   `assay` would have judged with the image's copy while the argv claimed the
   source: the interchange the operator was trying to escape, one layer down
   (and the `kind = "assay"` source-mode guard already exists for exactly this
   reason — `DESIGN-GUIDE.md`, "Source-backed Assay identifies code as source").

**Fixed shape (SPEC `R-08f`/`R-57`, design note
`docs/DESIGN-judge-provider-2026-11.md`).** One closed-vocabulary lane key,
`judge = "assay"`, legal on a `kind = "command"` lane with an `ephemeral`
environment (and refused together with `pins`). Run-Gate mounts the judged
worktree's `assay/` and `libraries/cowtree` read-only at their own paths and
refuses any OTHER mount whose target is at or under a judge tree (Docker orders
binds by destination depth and rejects a same-path duplicate — measured; the
first cut's "a later mount wins" claim was wrong), exports `PYTHONPATH` (provided
roots PREPENDED) plus `PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1` and
`RUN_GATE_JUDGE_PYTHON` from the lane's own shell, proves the interpreter
resolves the provided judge through a `find_spec` origin guard, and records the
judge's `commit`, `version` (`git describe --tags --long --match assay-v*`, or
`null` with `version_source` stating why), and `dirty` (scoped to the judge trees
with untracked and ignored files shown, `null` + `dirty_source` when Git could
not answer) in the run record and history. Nothing is installed and nothing is
fetched, so `network = "none"` lanes are unaffected. A missing judge tree is
NOT_RUN 3 `external-missing` BEFORE admission, locks or a container — or before
a sequence's FIRST member; there is no silent-skip mode. The in-lane refusals
end on a RESERVED code that Run-Gate maps to ERROR before `exit_map`, so a
missing judge can never be reported as PASS or as a failed lane.

**Not fixed here, deliberately.** The `hostobs` interim route is byte-identical
until its own migration package moves it (the two routes must reproduce the same
totals and the same negative-probe FAIL first). `kind = "assay"` lanes are
untouched. `exec` and `host`/`bare-host` environments cannot be served — Run-Gate
can only mount into a container it starts — and are refused at load rather than
supported by luck of the PATH. A wheel/OCI judge artifact is out of scope: in-repo
consumers follow `assay/docs/INTERNAL-CONSUMERS.md` (source, no pinned copy) and
the external boundary already exists as `kind = "assay"` + `assay_command` +
`pins`.

**Evidence.** `tests/test_judge_provider.py` (117 parametrized oracles):
declaration validation (including every ENVIRONMENT-RESOLUTION path — an
inherited central declaration, an undeclared name, a legacy `host`/`bare-host`
name — refused at load, the case the first cut left to the runtime preflight),
mount flags (both namespace views, read-only, and the COLLISION refusals: a same
path and a path under a judge tree to
`Duplicate mount point`/`INSIDE the judge tree`, EACH with its OWNER direction
pinned — a sibling that merely shares the prefix (`assay2`, `assay-extra`,
`libraries/cowtree2`) must be ACCEPTED — and every documented destination
spelling, `target=`/`dst=`/`destination=`, parsed from one tuple), identity
derivation (no tag
→ stated `null`, dirtiness scoped to the judge trees with IGNORED and
untracked files reported while regenerated bytecode (`__pycache__`, `*.pyc`)
is not, a failing `git status` → `null` + `dirty_source`, a
lookalike tag rejected, re-derivation at container start varying EACH of the
three compared fields, a REAL `git status`
over a real repository for both the clean and the modified answer, and a
non-UTF-8 path/tag name that must still be ANSWERED rather than raise),
disclosure ORDER (every judge line flushed immediately after its own write,
recorded as `write`/`flush` events because text alone is identical either way),
the reserved
refusal code's verdict mapping under three `exit_map` configurations, the
in-lane guard's refusal NAMING the module and one of the three answers
`find_spec` can give (origin file / shadowing namespace portions / nothing on
`sys.path`) — run in a HERMETIC interpreter (`-S`, scrubbed environment,
neutral cwd, both trees fixture-written) so no oracle depends on what the
RUNNING interpreter has installed,
the closed refusals, a SEQUENCE preflighting a judge member among NON-judge
members (exactly one preflight line, for the judge member, and the non-judge
member runs unchanged),
and an END-TO-END lane whose `PATH` carries no `pip` and no console-script
`assay` — the assembled inner script really executes and the verdict artifact
is read back (`outcome PASS`, both claims PASS), with the negative probe turning
the same lane red when the test it runs is removed.

**What that evidence does NOT prove** (two oracles are honest about it): the
fixture's `assay.cli` is a stand-in judge, and the fake docker executes the
assembled script on the HOST, where `:ro` is an argv string rather than a kernel
mount. Real Assay source under the real `tester-unified-rust` image, and Docker
actually refusing writes into the judge trees, are filed as **RG-286** and must
be proven by a real-image smoke before `hostobs` migrates. `run-gate-project`'s
`selftest` lane is the release gate for this change.

## RG-286 — the judge-provider evidence never runs the real judge under a real image

**Status:** OPEN 2026-11-16. Severity: **Major** as a prerequisite, not as a
defect: the shipped feature's own oracles are honest about what they do not
prove, and this entry is the gap they name.

**Found by.** The round-1 review of RG-285, which asked what the
`tests/test_judge_provider.py` end-to-end oracle actually exercises.

**The gap, stated exactly.**

1. The fixture's `assay.cli` is a **stand-in judge** (`_minimal_judge` writes a
   small package into the fixture repository). It reads a lane file, runs the
   lane's command and writes a verdict-shaped artifact. It does not import,
   execute or exercise Assay. So "the real Assay source imports under a real
   `tester-unified-rust` interpreter, with `libraries/cowtree` resolving the
   way Assay's lazy workspace importer expects" is UNTESTED here.
2. The fixture's docker is a **shim that executes the assembled inner script on
   the host** (`fake_docker_running_lane`). The judge trees are mounted
   `:ro` in the argv it records, but nothing in this project's gate suite makes
   a kernel enforce that. Docker's own refusal to write into a read-only bind
   was verified manually while designing this feature (a write into
   `<w>/assay` fails with `Read-only file system`, and a deeper mount inside a
   judge tree either wins for its subtree or fails container start), but there
   is no ORACLE for it, so a future change that dropped a `:ro` — or a daemon
   that ignored one — would not turn this project red.

**Why it must be closed before `hostobs` migrates.** `hostobs`' interim
`assay-r1` lane is the live route this feature replaces. Moving it onto
`judge = "assay"` on the strength of a stand-in judge and a host-executed
script would be exactly the "green in a fixture" certification this estate
forbids. The migration needs the real smoke first: a real container lane, the
real assay source and the real language image, with a negative probe proving
Docker itself refuses a write into the judge trees.

**What "done" looks like.** One lane (registered so `run-gate <lane>` runs it)
that declares `judge = "assay"` in an image carrying no pip and no assay —
either `run-gate-project`'s own suite starting one real container, or a
`hostobs`-side lane during the migration — proving:

- the real `assay` imports and runs from the mounted source (a real verdict
  artifact, read back, with the judge's own totals);
- a write into `<w>/assay` or `<w>/libraries/cowtree` from inside the lane fails
  with the kernel's read-only error (the `:ro` is REAL);
- the same lane FAILS when the test it runs is removed (the RG-285 negative
  probe, at the real-image boundary).

**Interim answer, deliberately not a substitute.** The stand-in judge and the
host-executed inner script are kept, and every docstring that touches them says
what they prove and what they do not. They are the mechanism's regression
oracle; RG-286 is the acceptance oracle.

## RG-287 — Run-Gate cannot provide the judge to a checkout that has no Assay source

**Status:** OPEN 2026-11-16. Severity: enhancement (a missing capability,
with a working alternative at the external boundary).

**Found by.** The round-1 review of RG-285, item 7: what does a consumer
OUTSIDE this monorepo do with `judge = "assay"`?

**The gap.** `judge = "assay"` derives its source from the JUDGED worktree
(`<w>/assay` and `<w>/libraries/cowtree`) — the in-repo rule
`assay/docs/INTERNAL-CONSUMERS.md` establishes for same-repository consumers.
A standalone project (`dstdns` and anything else outside this monorepo) has no
such tree, so the lane is refused NOT_RUN 3 `external-missing`. That refusal is
correct (Run-Gate will not invent a judge source it cannot derive) and it is
now stated in `CONSUMERS.md` with the alternative: `kind = "assay"` plus an
explicit `assay_command` and `pins`, which verifies the artifact it runs.

What does NOT exist, and this entry is that gap: a way for `judge = ...` to name
a judge SOURCE that is not the judged tree's — a pinned Assay wheel, or a pinned
Assay checkout fetchable by the gate — so that an external project could use the
mount-and-`PYTHONPATH` shape (no pip in the lane image, `network = "none"`)
without carrying Assay's source in its own repository.

**Why it is not built here.** RG-285's operator decision, and the design note's
rejected-alternatives table, deliberately split `judge = { source = ... }`: a
declared path is a second spelling of a fact the in-repo boundary already
DERIVES, and the external boundary already has a working contract. Building it
needs a real decision about WHO pins the wheel (Run-Gate's wheel list?
assay's?) and where it lives on a host with a no-network lane, which is not a
detail to guess at while landing the mount mechanism.

**What "done" would look like.** A closed declaration for an external judge
source (wheel digest pinned where the estate pins artifacts), a preflight that
verifies it before admission, and identity fields that record the compared
digest — reusing `pins`' verification rather than inventing a second one
(R-35's rule).

## RG-288 — the container mount layout leaves submodule `hooks` and `info` writable by the runner

**Status:** OPEN 2026-11-18 (filed, not fixed). Severity: Medium, with the
exposure UNVERIFIED (a lane runner can plant a hook file in a submodule git
dir; that host git executes it was not demonstrated, see Mitigation).

**Found by.** Comparing Run-Gate's layout with ciu's CIU-215 implementation,
which overlays submodule `hooks` and `info` (in its rw mode); Run-Gate's layout
does not.

**Current behaviour (read from `run-gate-project/run_gate.py`).**
`container_mount_flags` mounts the judged worktree and the shared git common
directory read-write (`_dual(plan["common"], repo)`), then layers
`git_worktrees_mount_flags` (`<common>/worktrees` read-only, the judged admin
dir read-write on top), `git_config_overlay_flags`, `git_hook_info_mount_flags`
and `git_worktree_pointer_mount_flags`. `git_hook_info_mount_flags` overlays
exactly two paths, `<common>/hooks` (an empty read-only private directory) and
`<common>/info` (read-only, real contents), and refuses the lane when either is
a symlink or missing. Nothing overlays `<common>/modules/<path>/hooks` or
`<common>/modules/<path>/info`: a submodule's git dir lives under
`<common>/modules`, which is inside the read-write common mount, so the runner
can create `modules/x/hooks/<hook>` (and edit `modules/x/info/exclude` or
`info/attributes`). `git_config_overlay_flags` already walks `modules` for
`config` files (`_nested_git_config_files`), so the layout knows these git dirs
exist; only the hooks and info overlay is missing.

**Mitigation and what is unverified.** `host_git_environment`
(`run_gate.py`) sets `core.hooksPath=/dev/null` (and `core.fsmonitor=false`)
for the host git calls that pass through it (four read-only host git calls in
`run_gate.py` do not pass it: two `rev-parse` calls, `diff --quiet` and
`merge-base --is-ancestor`; none of those commands runs hooks), so Run-Gate's own host git calls do not run a planted
submodule hook. The remaining exposure is OTHER host git use
on the checkout after a lane (for example an operator running
`git submodule update` or a checkout inside the submodule, where a
`post-checkout` hook would be looked up in the submodule git dir). That a
planted hook is run there was read from the layout and git's hook lookup and
was not demonstrated by a run; the severity is filed as Medium on that
unverified basis.

**Partly handled elsewhere.** ciu's CIU-215 `_gitdir_mount_specs`
(`ciu/src/ciu/engine.py`) overlays an empty read-only `hooks/` and read-only
`info/` for every git dir found by `scan_modules` under `modules/**`, but only
in its own rw mode, and its code treats a submodule git dir without `hooks/`
or `info/` as an accepted limit (the `FileNotFoundError` branch `continue`s, so
a directory the runner may create stays writable). At filing that code is on
branch `ciu-20261118_055457-ciu215-gitdir-mount-20261118` (merge `bbe6da1e4`),
not on `origin/main` (`git grep _gitdir_mount_specs origin/main -- ciu` finds
nothing). Run-Gate's own layout was not changed; the Wanted overlay below
should decide the missing-directory case explicitly rather than copy that
limit.

**Wanted.** The same overlay: for every git dir under `<common>/modules` (the
directories that hold a `HEAD`), an empty read-only `hooks` mount and a
read-only `info` mount, dual-mounted like the common ones, with an lstat check
that refuses the lane when `hooks` or `info` is a symlink or the walk meets a
non-directory where a directory is required; subject to the existing
`_MAX_GIT_OVERLAYS` bound.

**Close when.** A test plants `<common>/modules/x/hooks/` and
`<common>/modules/x/info/` in a linked worktree's common dir and shows, in the
lane's mount set, that the submodule `hooks` is an empty read-only directory and
`info` is read-only; and that a symlinked `hooks` or `info` under `modules/**`
refuses the lane with the path named.

## RG-289 — host-side git config reads follow symlinks a runner can plant

**Status:** OPEN 2026-11-18 (filed, not fixed). Severity: Medium (host file
content that parses as git config reaches a runner-visible copy; the lane can
also be refused by a planted name).

**Current behaviour (read from `run-gate-project/run_gate.py`).**
`git_config_overlay_flags` builds its target list from `<common>/config`,
`<common>/config.worktree`, the judged `<admin>/config.worktree`,
`_nested_git_config_files(<common>/modules)` and
`<common>/worktrees/*/config.worktree`. The `config.worktree` names are tested
with `Path.is_file()`, which follows symlinks; the sibling names come from
`Path.glob`, which also matches a symlinked `worktrees/<name>` directory; the
module names come from `os.walk(modules)`, which lists a symlink to a file in
`files` (not descended, but read) and, because `modules` itself is the walk top,
walks through it when the runner replaced the `modules` directory by a symlink.
Each target is then read by `read_git_config_entries`, which runs host
`git config --file <path> --list -z`; git follows the link. The sanitized text
is written to a private per-run copy that is bind-mounted into the container at
the target's own path. Run-Gate always mounts the common dir read-write, so
every one of these names can be created or replaced by a lane and is read on
the host at the next lane start (whether a file that is already bind mounted
resists replacement during the same lane was not tested).

**Reach.** Any host file the run-gate user can read that parses as git config:
git rejects key names with an underscore, so `~/.aws/credentials` fails with
"bad config line" and the lane is refused (`fail_infra`); a file with dashed or
plain keys, such as a `.pypirc` (checked: `git config --file` parses it and
follows a symlink to it) or another user's `.gitconfig`, is read, passed through
`sanitize_git_config_entries` and its copy mounted into the lane. The sanitizer
drops only the credential-looking keys it recognises (a last segment ending in
`pass`, `passwd`, `password`, `token`, `secret`, `apikey`, `api-key` or
`api_key`, `credential.*`, `include.*`, `includeif.*`, `sendemail.*`, `imap.*`,
`*.extraheader`, `*.cookiefile`, `core.askpass`, `core.sshcommand`) and strips
URL userinfo; every other value passes through unchanged, so a key such as
`authorization = Bearer ...` or `private-key = ...` in a planted-link target
would reach the copy (confirmed in a scratch test against
`sanitize_git_config_entries`: both keys pass through unchanged). A
replaced `modules` root can also make the walk read and refuse on any
`config` file below the link target. Where Docker places a bind mount whose
destination is a symlink was not exercised.

**Wanted.** lstat-based checks (`S_ISREG` for each config file, `S_ISDIR` for
`modules`, `worktrees` and each sibling directory), `os.walk(followlinks=False)`
with the top itself lstat-checked, no `is_file()`/`glob` on planted names, and a
refusal that names the path when a candidate is a symlink or another non-regular
file. This is the same fail-closed lstat discipline ciu's CIU-215 branch applies
to these candidates.

**Close when.** Planted-symlink tests, one per name (`<common>/config`,
`<common>/config.worktree`, `<admin>/config.worktree`, `modules/x/config`,
`modules/x/config.worktree`, the `modules` root, a `worktrees/<name>` directory
link), each pointing at a readable file that parses as git config, show the lane
refused with the path named and no read of the link target.

## RG-290 — a selftest assertion depends on the name of the directory it runs in

**Status:** FIXED 2026-11-18 (filed and fixed in the same package; tests only,
no behaviour or message change). Severity: Minor.

**Observed.** On 2026-11-18 the whole `run-gate selftest` failed in a checkout
whose path contained `ciu` (a `ciu worktree` named `ciu-...`):
`TestExecMode::test_exec_mode_declared_name_refusal_prescribes_project_authority`
asserted `"ciu" not in proc.stderr`.

**Cause.** The RG-6 oracle is about the refusal's instruction text (a project
that declares `container_name` and has no `ciu.global.toml` must never be told
to run a ciu command). The refusal also quotes the lane-config path, and the
selftest lane keeps pytest's basetemp under the checkout, so the path of the
checkout reached the asserted text.

**Fix.** The assertion removes every absolute-path token (`/[^\s)]*`) from
stderr before it looks for `ciu`. A neighbouring test builds the repository
under `<tmp>/ciu-checkout` and asserts the same refusal properties; run against
the old assertion it failed (`'ciu' is contained here: ...ciu-checkout/repo/proj/run-gate.toml...`),
and it passes with the path-stripped assertion. The other negative-text
assertions in `tests/` were reviewed; none else is path-sensitive (the nearest,
`"main-only" not in proc.stderr`, names a lane, not a path word, and the
`"refused"`/`"must own the checkout"` ones read runs whose paths come from test
names that do not contain those words).

**Close when.** Closed: both tests pass in any checkout directory name.

## RG-291 — the release step does not run the R3 canary in the receipt image

**Status:** FIXED 2026-11-18 (package P10c-rg). Severity: Major (release
contract).

**Observed.** `run-gate-project/cmru.toml` `[steps.run-tests]` ran
`tools/release_candidate.py prepare` and then `run-selftest`. The declared
`assay-r3` canary existed and could reject known-bad code, but the release step
did not invoke it. Its own comment therefore described `selftest` as the whole
release gate and left a bounded R3 conjunction as a follow-up.

**Cause.** `tools/release_candidate.py` embedded one anonymous candidate
program whose final call was hard-coded to `run_gate.main(['selftest'])`. The
receipt-bound, module-ownership-checked candidate environment was therefore
usable only for the selftest lane, and the release step had no command that
could run a second lane in the same prebuilt image.

**Fix.** The embedded program is now derived by
`_candidate_lane_code(lane)`, preserving the module-ownership check and changing
only the final `run_gate.main([<lane>])` call. `run_candidate_lane` owns the
receipt, commit, wheel, image, environment and isolated-CLI checks;
`run_selftest` and new `run_canary` are thin lane-specific wrappers. The new
`run-canary` CLI command runs `assay-r3` with
`RUN_GATE_TESTER_UNIFIED_IMAGE` set to the receipt's image ID. `cmru.toml`
now runs prepare, receipt-image selftest, and receipt-image R3 canary in that
order. Tests pin the ownership program, canary argv/environment, commit
refusal, CLI return and error mapping, and the parsed three-command order.

**Close when.** Closed: the focused release-candidate tests pass, the config
oracle parses exactly the prepare/selftest/canary sequence, and the final
registered gate reports 100% diff coverage for the changed code.

## RG-292 — the canary conflates gate rejection with pytest infrastructure failure

**Status:** OPEN 2026-11-18 (filed by the P10c-rg independent review). Severity:
Minor.

**Observed.** `tools/canary-run.sh` runs the selected test under pytest and
accepts every non-zero exit code as proof that the injected source defect was
rejected. A broken candidate image (for example, missing pytest), a collection
error, an invalid test path, or another infrastructure failure also exits
non-zero and would therefore print `ok (assay-r1 would reject it)`.

**Cause.** The script distinguishes only pytest's zero and non-zero process
status. It does not inspect whether pytest collected and ran the intended test,
whether the test failed for its assertion, or whether the environment could run
the test at all.

**Wanted.** Separate the expected assertion/gate rejection from infrastructure
failure. The latter must make the canary fail with evidence naming the failure;
only a test result that proves the injected defect reached the target oracle
may count as a successful R3 rejection.

**Close when.** The canary distinguishes a gate-rejection exit from an
infrastructure failure and a controlled-wrong image fails the lane.

## RG-293 — private scratch lane-caps work

**Status:** WITHDRAWN 2026-11-24.

WITHDRAWN 2026-11-24: superseded by TP-13 (operator Q4); work archived at tag archive/run-gate-p7a-caps-20261122 (dc47f99e2), not merged.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-294 — private scratch directories leak into the repository

**Status:** FIXED 2026-11-24 (P-core-01). Severity: Major.

**Observed.** The main checkout held 79,301 `run-gate-gitcfg-*` directories,
approximately 4.7k `run-gate-test-bin-*` and 253 `run-gate-test-invoke-*`
directories; `/tmp` held another 216. `atexit` could not run after SIGKILL,
OOM or container-budget termination.

**Fix.** Every `main()` invocation owns one lazy 0700 scratch root under a run
id, removes it in `try/finally`, and records that id in inflight state.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-295 — no owner-side scratch prune

**Status:** FIXED 2026-11-24 (P-core-01). Severity: Minor.

`run-gate doctor --prune [--older-than DUR] [--dry-run]` now removes only old,
non-live matching entries under the repository scratch store and system temp.
It starts no container.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-296 — projects restate lane rules

**Status:** FIXED IN THIS BRANCH (P-core-08). Severity: Minor.

`run-gate lanes --check [--project DIR | --all] [--strict] [--json]` now
checks the effective lane set offline: two-tier outer/Assay budget relations,
canary bounds, Assay-lane existence, and native-R2 shard/merge admission.
The rules were ported to `run-gate-project/tests/test_lanes_check.py`; the two
restating project tests remain until their own P-core-12 gates.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-297 — run-gate re-validates Assay flags

**Status:** FIXED IN THIS BRANCH (RG-297). Severity: Minor.

**Forward path.** An assay lane accepts Assay's own flags after `--`
(`run_gate.py` `parse_assay_forward`): the tokens are kept verbatim and in
order (both `--flag VALUE` and `--flag=VALUE`), appended AFTER Run-Gate's own
constructed argv, and recorded in history as `selective` with an
`assay_forward` token list. Lanes that forward nothing generate the same inner
script as before.

**Owned flags refused by name** (exit 2): `--state-dir`, `--progress`,
`--progress-heartbeat`, `--verdict-json`, `--file`, `--request-base` are
injected by Run-Gate; `--jobs`, `--shard`, `--merge-shards` are Run-Gate's
own and must be given before `--`. A bare token is legal only as the value of
the preceding flag.

**Mount rule.** Every path value of `--merge-state`, `--merge-shard-store`,
`--merge-manifest`, `--carry-over`, `--carry-forward`, `--reuse-from`,
`--only-candidates`, `--exclude-candidates` and `--candidates-file` is made
absolute -- a RELATIVE value against the project directory the lane runs in
(`project_dir`), which is the directory the judge resolves it against, never
the invoking cwd -- and must resolve under the repo or the judged worktree,
reusing `validate_r2_flex_paths`; a `--merge-manifest` is checked on its
parent directory tree. Run-Gate adds no mount and never opens or parses a
manifest. A forwarded flag that repeats a name this same invocation's own
options put on the argv (`--rejudge-outcome`, `--carry-over`, `--merge-state`,
`--merge-shard-store` from `--merge-shards`, ...) is refused too, because a
duplicate is last-wins (replace-valued) or silently additive (append-valued)
at the judge; its own line says the remedy, `<flag> is already set by a
Run-Gate option in this invocation; drop it after '--'` (review r2 L3 -- "give
it before '--'" was dead advice, since it already is).
`--rejudge-contaminated` refuses `--` arguments (it forces its own selection).

**Capability probe and floor.** Forwarded store flags need `assay >= 12.3.0`
(RG-318), read from the inventory version before a container starts. Only when
tokens were forwarded, the lane runs `<judge> capabilities --json` and
Run-Gate reads exactly `schema` (must be `assay-capabilities/2`; anything
else, unparseable output or a non-zero exit is refused) and `commands.run`
(every forwarded long flag must be listed by EXACT name -- the text before the
first `=`, so `--merge-manifest-x` is a different flag -- else `this judge does
not support <flag> (assay capabilities)`). Above the floor the probe, not the
version, is what decides. A judge that refuses `capabilities` itself keeps its
own line, unreworded. The `run --help` grep for Run-Gate's OWN flags stays
(it covers the flexible R2 flags of Assay 12.2.0, which has no `capabilities`).

**Removed duplicated checks (Assay owns them now).** `--carry-over` paired
with a non-empty `--carry-over-reason` (Assay `mutation_store.py`), the
"`--only-candidates`/`--exclude-candidates` is not a file" check (Assay
`cli.py`'s candidate reader), and `--rejudge-outcome requires at least one
--rejudge ID` (Assay documents the bucket as a union with the ids). Each now
has a test showing the argv reaches Assay unchanged.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-298 — durable R2 store transport

**Status:** OPEN 2026-11-24 (Opus design review; owner T3/T1, file only).
Severity: Minor.

Ship and re-seed `.assay/r2-store/<lane>/` with remote-gate artifacts.
Source: .controller-state/design-review-2026-11-24/SYNTHESIS.md section 5 (and cmru-cli-extended.md M5 for RG-296)

## RG-299 — a signal during scratch cleanup re-raises after the verdict

**Status:** OPEN 2026-11-24 (P-core-01 review round 1). Severity: Minor.

`deferred_sigterm()` re-raises a second signal after root cleanup, replacing a
closed verdict/status with exit 143. Filed only; no behavior change in this
round.
Source: P-core-01 review round 1, 2026-11-24.

## RG-300 — prune ignores `--worktree` and imported lane budgets

**Status:** OPEN 2026-11-24 (P-core-01 review round 1). Severity: Minor.

`doctor --prune` does not honor `--worktree`, and imported Assay lane budgets do
not contribute to the default `--older-than`. Filed only; no behavior change
in this round.
Source: P-core-01 review round 1, 2026-11-24.

## RG-301 — `doctor --prune` from a linked worktree scans the wrong store

**Status:** OPEN 2026-11-24 (P-core-01 review round 2). Severity: Minor. Related: RG-300.

`cmd_doctor_prune` takes the repository from `git rev-parse --show-toplevel`,
so a prune started in a linked worktree `W` scans `W/.run-gate`. Lanes write to
the store of `resolve_repo_and_worktree(project_dir, None)`, which is the main
checkout's `.run-gate`. The prune reports success and removes nothing that
matters.

Wanted: take the repository from `resolve_repo_and_worktree(project_dir, None)`,
with one test that runs the prune from a linked worktree. Until then, run prune
from the main checkout.
Source: P-core-01 review round 2 (F1), 2026-11-24.

## RG-302 — prune never reclaims a root whose owner liveness is unknown

**Status:** OPEN 2026-11-24 (P-core-01 review round 2). Severity: Minor.

Owner liveness is "unknown" when the boot_id differs, when the PID namespace
differs, or when `owner_start` or `pid_ns` is null. An unknown root is kept for
ever, so the orphans of a devcontainer restart or a host reboot are never
reclaimed.

Wanted:
- A boot_id mismatch is provably dead, so treat it as dead.
- A namespace mismatch may use a long age cap instead of "keep for ever".
Source: P-core-01 review round 2 (F2), 2026-11-24.

## RG-303 — `doctor --prune --older-than 0s` is accepted

**Status:** OPEN 2026-11-24 (P-core-01 review round 2). Severity: Minor.

A zero age is accepted. With it, a concurrent prune can hit the window between
a root's `mkdir` and its owner write, and it removes live legacy (ownerless)
dirs.

Wanted: refuse an age below 1 minute, with a closed refusal message.
Source: P-core-01 review round 2 (F5), 2026-11-24.

## RG-304 — prune hygiene: doubled kept counts, flag check, fixture order, stale allowlist

**Status:** OPEN 2026-11-24 (P-core-01 review round 2). Severity: Minor.

- F4: when `TMPDIR == <repo>/.run-gate`, the repo-direct pass and the
  system-temp pass scan the same directory, so the kept counts are doubled.
  Cosmetic. Wanted: scan each resolved path once.
- F7: the `doctor --prune` flag check tests every other argparse attribute for
  truthiness, so a future option with a truthy default silently breaks
  `--prune`. Wanted: name the conflicting options explicitly.
- F6: `isolate_scratch_run` tears down before the monkeypatch undo, which
  leaves a WARN and a root inside the basetemp in
  `test_prune_live_state_and_cleanup_edges`. Harmless. Wanted: reorder the
  fixtures.
- F8: the stdlib-import allowlist in `tests/test_run_gate.py` still lists
  `atexit`, with a stale comment. Wanted: drop it if unused.
Source: P-core-01 review round 2 (F4, F6, F7, F8), 2026-11-24.

## RG-305 — `.run-gate` producers that neither own their lifetime nor are known to prune

**Status:** OPEN 2026-11-24 (core, after the 2026-11-24 prune). Severity: Major.

RG-294 gave run-gate's own scratch roots an owner record, and RG-295 added
`doctor --prune` for them. Other producers also write into the shared state
root `<repo>/.run-gate`. They do so through `TMPDIR`/`RUN_GATE_TMPDIR`, or by
mounting a subdirectory into a container. Each leaves dirs that no one removes.

Observed after the 2026-11-24 prune, which removed 85,626 dirs and took the
store from 11G to 9.9G. The rest of the 9.9G was outside the prune contract:
- `pf-ciu{,2,3}-20261118`: 1.0G of ciu pytest tmp from containers that mounted
  them as `/tmp/rgtmp`. Removed by hand.
- `pf-ciu{4,5,6}-20261118` and `pf-p13-*`: about 50M.
- `pytest-of-tester`: 390M (RG-306).
- `assay-liveness-*`, `assay-mutation-witness*`, `assay-state*` and `failed/`:
  Assay-side, about 120M left after vbpub-assay's cleanup.

Wanted, one of these for every producer:
- (a) The producer owns its lifetime: an owner record as in RG-294, or its own
  trap/cleanup. Or
- (b) `doctor --prune` knows its prefix and an age rule for it.

Unknown top-level entries are listed by `doctor --prune` as "foreign, kept",
with their size, so that new producers become visible.

Acceptance: a test plants one dir per known prefix plus one unknown dir. Prune
removes the known, expired ones and reports the unknown one with its size.
Source: vbpub-main-controller post-prune task (c), 2026-11-24; prune log
`~/core-runs/prune-real-main-13h.log`.

## RG-306 — run-gate's own assay lanes leave `pytest-of-<user>` in the shared state root

**Status:** OPEN 2026-11-24 (core, after the 2026-11-24 prune). Severity: Minor. Related: RG-305.

`run-gate-project/assay.toml` lanes `r1` and `r2` map
`TMPDIR = "required-env:RUN_GATE_TMPDIR"`, which is the shared state root, and
run pytest without `--basetemp`. pytest therefore creates its default
`$TMPDIR/pytest-of-tester/pytest-N`. It keeps the newest three, so nothing ever
removes the directory.

Observed: `/workspaces/vbpub/.run-gate/pytest-of-tester`, 390M, dated
2026-11-18. `pytest-1609` had 5,699 entries: 3,445 `run-gate-locks*` and
run-gate test names. The `selftest` lane is not affected, because it uses a
per-run `mktemp -d` with `--basetemp` and a trap.

Wanted: the assay lanes get a per-run TMPDIR or basetemp under a root that is
removed at exit. Either run-gate hands Assay lanes a per-run subdirectory as
`RUN_GATE_TMPDIR`, which fixes it for every consumer, or the lane wraps pytest
as `selftest` does. Assay's own per-mutant basetemp for R2 must keep working.
Source: vbpub-main-controller post-prune task (b), 2026-11-24.

## RG-307 — 16 assay wrappers had a zero outer-budget margin

**Status:** FIXED IN THIS BRANCH (P-core-RG307): all 16 outer budgets raised
to `inner + 5m`, so `run-gate lanes --check --all --strict` now exits 0 with
zero findings estate-wide. Severity: Minor.

`run-gate lanes --check --all` used to report 16 wrappers whose outer budget
equalled the inner Assay lane budget. Container start and the editable Assay install
consume that same window, so a near-limit run can end as an outer timeout
instead of Assay's BUDGET verdict. These WERE `budget-margin` warnings; RG-307 raised them
and the real-repository test now asserts zero findings.

| Project | Run-Gate lane | Old outer | New outer | Assay lane | Inner |
|---|---|---|---|---|---|
| cgprofile | r2 | 24h | 1445m | r2 | 24h |
| ciu | ciu | 8h | 485m | ciu | 8h |
| cmru | assay-first-release-r2 | 7h | 425m | cmru-first-release-r2 | 7h |
| libraries/cowtree | cowtree | 180m | 185m | cowtree | 180m |
| libraries/iobench | r2 | 360m | 365m | iobench | 360m |
| libraries/test-policy | r2 | 120m | 125m | test-policy | 120m |
| libraries/vmscreen | r2 | 120m | 125m | vmscreen | 120m |
| libraries/worktree | worktree | 8h | 485m | worktree | 8h |
| mdt-cockpit | assay-full | 2h | 125m | host_setup | 2h |
| nyxloom | tester-unified | 30m | 35m | tester-unified | 30m |
| nyxloom | session-extract | 10h | 605m | session-extract | 10h |
| pwmcp | r1 | 15m | 20m | r1 | 15m |
| pwmcp | r2 | 4h | 245m | r2 | 4h |
| run-gate-project | assay-r1 | 30m | 35m | r1 | 30m |
| run-gate-project | assay-r2 | 4h | 245m | r2 | 4h |
| vm-lab | r2 | 240m | 245m | vm-lab | 240m |

Wanted (now done): each project raised its outer budget by at least 5m; the
estate lint lane can run with `--strict` from now on. The raises above went in
as one package (P-core-RG307), with two one-line pinned follow-ups: cgprofile's
`tests/test_docs.py` restated the `r2` budget (`24h` -> `1445m`), and
nyxloom's consumer gate timeout kept covering the whole lane
(`nyxloom/nyxloom-trove/nyxloom.toml`: `timeout_seconds` 1800 -> 2100 for the
new 35m budget, R-32's pairing rule). Oracle: `lanes --check --all --strict`
exits 0 with zero findings, and `tests/test_lanes_check.py`'s real-repository
test asserts exactly that, so a new zero-margin wrapper turns it red on the
commit that introduces it.
Source: P-core-08's `run-gate lanes --check --all` audit, 2026-11-24;
fixed by P-core-RG307, 2026-11-24.

## RG-308 — Assay-budget warning and argparse prefix ambiguity

**Status:** (a) FIXED IN THIS BRANCH (P-core-RG307); (b) still OPEN
2026-11-24 (P-core-08 review). Severity: Minor.

(a) `assay_lane_budget_lines()` used to warn whenever the inner Assay budget
was below the outer Run-Gate budget. R-59 requires the outer budget to be at
least the inner budget plus five minutes, so once RG-307 raised the estate's
wrappers every fixed lane would have warned on every run. The warning now
follows R-59 exactly: silent from `inner + LANES_CHECK_BUDGET_MARGIN_SECONDS`
(5m) up; a margin wording naming both budgets, the required margin and the
remedy in the band `inner <= outer < inner + 5m`; and a stronger BELOW wording
for `outer < inner`, where the container is killed before Assay can close its
verdict. The "effective per-attempt bound" line is unchanged, and an
unreadable inner budget behaves as before. Oracles:
`test_wrapper_budget_warning_follows_r59` (four cases) and
`test_margin_warning_names_the_margin_and_the_remedy`; SPEC R-59 states the
run-time rule next to the offline one.

(b) `RunGateArgumentParser` keeps argparse's default `allow_abbrev=True`, so
new prefixes such as `--proj` and `--str` are accepted silently. The new exact
`--check` flag also displaces the former abbreviation of `--check-env`.
Disable abbreviations (`allow_abbrev=False`) and require full option names.
The current change documents the `--check-env` consequence but does not alter
the parser.
Source: .controller-state/design-review-2026-11-24, P-core-08 review round 1.

## RG-309 — `lanes --check` rejects a canary budget that Assay accepts

**Status:** OPEN 2026-11-24 (P-core-08 review round 2, finding M1). Severity: Minor.

RG-296 (`lanes --check`) reads the Assay canary budget (`budget_per_attempt`)
through Run-Gate's own duration grammar. A spelling Assay itself accepts, such
as `budget_per_attempt = "1m30s"` or `"1.5m"`, is a hard `canary` FAIL
(exit 1, even without `--strict`), and the finding detail names the wrong key
(`'budget' must look like ...`). The inner budget got the matching treatment
in P-core-08 (`"unbounded"` skips the comparison; any other unreadable inner
value is one `budget-unreadable` WARN). Give an unreadable canary the same
single WARN, pass `key="budget_per_attempt"` to the detail, and add a test,
without a second duration parser. Alternative: record the FAIL as by-design
in SPEC R-59. No tracked `assay.toml` uses such a spelling today. Settle this
before P-core-12 runs `lanes --check --strict` estate-wide.
Source: `~/core-runs/P-core-08-review-r2.md` (reproduced with the real script).

## RG-310 — more option abbreviations break than recorded

**Status:** OPEN 2026-11-24 (P-core-08 review round 2, finding L1). Severity: Minor.

The new `--project` option makes `--pr` (formerly an unambiguous prefix of
`--prune`) ambiguous, and `--ch` .. `--chec` are now ambiguous with the new
exact `--check`; both refuse with exit 2 (`doctor --pr` now fails; confirmed).
CHANGES and RG-308(b) record only the `--check-env` abbreviation. No tracked
caller uses these prefixes and no other subcommand changed behaviour.
Documentation fix: list the broken prefixes in CHANGES and in RG-308(b);
RG-308(b) (`allow_abbrev=False`) removes the class.
Source: `~/core-runs/P-core-08-review-r2.md`.

## RG-311 — `lanes --check` test and wording follow-ups

**Status:** OPEN 2026-11-24 (P-core-08 review round 2, L2 and NITs). Severity: Minor.

- (Bullet 1 superseded by P-core-RG307: the real-repository test now asserts
  ZERO findings and `--strict` exit 0. A future valid Assay-only duration
  spelling would turn it red for a non-defect; reconcile with RG-309.)
- The RG-296 body says the rules were "ported to tests/test_lanes_check.py";
  they live in `run_gate.py` and the project tests remain.
- `budget-unreadable` fires even when there is no outer budget or canary to
  compare against.
- An unbounded lane's canary value is no longer validated at all.
- A broken `assay.toml` in single-project mode can exit 1 or 2 depending on the
  error kind.
Source: `~/core-runs/P-core-08-review-r2.md`.

## RG-312 — R-59 does not check enclosing command lanes or consumer timeouts

**Status:** OPEN 2026-11-24 (P-core-RG307 Opus review r1: M1, M2, L2, NITs). Severity: Minor.

- **Enclosing command lanes (M1).** `lanes --check` compares a wrapper `budget` with its inner Assay budget only. A `kind = "command"` lane that runs other lanes in sequence (`run-gate-project` `gate-full` = selftest 20m + assay-r1 + assay-r3 15m; `vm-lab` `gate` = r0-r1 20m + wheel 10m + r2) has a hard budget that must stay above the SUM of its steps. RG-307 raised `assay-r1` 30m -> 35m and `vm-lab` `r2` 240m -> 245m, which made both enclosing lanes too short (70m vs 1h; 275m vs 270m); fixed forward in P-core-RG307 (75m, 280m). Wanted: a check that parses `run-gate <lane>` steps out of a command lane's argv and warns when the budget is below the sum, plus an estate-wide review of other command lanes that chain wrapped lanes.
- **Consumer timeouts have no headroom (M2).** `nyxloom/nyxloom-trove/nyxloom.toml` `[gates.tester-unified]` `timeout_seconds = 2100` equals the 35m lane budget exactly (main's ruling, the smallest value that satisfies `TestEstateBudgetTimeoutPairing`). Nyxloom's clock also counts run-gate admission and lock waits. topos has the same 1800 vs 30m pairing. Wanted: the pairing test requires headroom (for example `timeout >= budget + 300`), then raise nyxloom (>= 2400) and topos.
- **L2.** No test covers a lane with a valid inner Assay budget but no wrapper `budget`; removing that guard in `assay_lane_budget_lines()` would crash such lanes unnoticed.
- **NIT 1.** The margin warning prints a false equation: `(100s + 5m = 7m)` when the remedy is rounded up; say "raise to at least 7m".
- **NIT 2.** `tests/test_run_gate.py` `assert run_gate.budget_seconds("7m") >= 100 + 300` compares two constants and cannot fail.
- **NIT 3.** The R-59 sentence in `SPEC.md` (~:256) needs a wording pass (two issues named in the review).
- **NIT 4.** The header line and the BELOW warning contradict each other when outer < inner (pre-existing): the header still names the inner budget as the effective bound.
- **NIT 5.** The margin branch's "+ 5m" text is not asserted; a mutant on `margin_s // 60` in the margin wording survives.
- **NIT 7.** The nyxloom.toml comment says "R-32/R-59 pair them"; only R-32 pairs consumer timeouts (R-59 is wrapper vs inner).

Source: vbpub-core, P-core-RG307 Opus review r1 (`~/core-runs/rg307b-review-r1.md`).

## RG-313 — SIGTERM client test races the fake `docker logs -f` shell exit

**Status:** OPEN 2026-11-24 (found by the rg307b gate-full on v1001, lane `assay-r1` R0, run `rgw-gate-full-20261124T144400-v1001`, head 1193575c2). Severity: Minor, a test defect (flaky red, no product defect).

- **Test.** `tests/test_run_gate.py:19501`
  `TestRg109InterruptedClient::test_a_sigterm_during_the_wait_removes_the_container_and_clears_the_record`. The leak assertion is `assert leaked_children == []` (`:19554`), taken from `_direct_child_pids()` (`:119`) straight after `_wait_for_captured_process()` returns. The test makes itself a child subreaper (`_set_child_subreaper(True)`, `:105`), so the fake Docker shell is adopted by the test process when the client dies.
- **Evidence.** The failing run printed `SIGTERM cleanup left the fake docker logs process tree behind: [(17377, 'docker')]`. The 3510-test `selftest` lane on the SAME sha passed this test, and the branch does not touch it or its helpers (last change 886452561, 2026-10-28, "reap SIGTERM fake docker sleeper"). The leaked pid is the fake `docker` shell itself (`comm` is `docker`), not a `sleep`.
- **Probable cause (read from the shim, not reproduced).** The fake `logs -f` shim (`:19136-19148`) polls `sleep 0.2` in the foreground under `trap '__stop_logs' TERM INT`. A POSIX shell runs the trap only after the current foreground command ends, so after SIGTERM the shell lives for up to 0.2 s more. If the client exits and the test reads `/proc/self/task/*/children` inside that window, the shell is still a live (or not yet reaped) direct child. The window is a sleep, so the verdict depends on host load.
- **Fix direction.** Wait on the child, not on a sleep window: replace the one-shot `_direct_child_pids()` read by a bounded wait that reaps adopted children (`os.waitpid(pid, 0)` per pid, with the same deadline style as `_kill_and_reap_direct_children`, `:138`) and only then asserts that NONE of them survived the deadline; or make the shim's wait end on the signal itself (`sleep 0.2 & wait $!` so the trap runs at once, and kill the sleeper in the trap). Either gives an explicit synchronisation point. Do not widen the sleep or add a fixed `time.sleep`. Any sibling test that reads `_direct_child_pids()` once after a SIGTERM (`tests/test_run_gate.py:19675`, `:22423`, `:22618`, `:32287` at 1193575c2) has the same race; fix them together.
- **Close when.** The test passes under a loaded host without a fixed delay, and a hand mutation that makes the shim ignore TERM still fails it.

Source: vbpub-core, rg307b gate-full failure 2026-11-24 (`~/controller/remote-gates/rgw-gate-full-20261124T144400-v1001/`), main's ruling "file RG-313 now" (load-independent testing rule).

Second sighting 2026-11-26 (`rgw-gate-full-20261126T211128-v1001`, head 690bb5e49, assay-r1; passed in the selftest lane
and in the retry). Review note, not reproduced: the client waits for the follower, so the sleep window alone does not explain a
leaked shell; SIGTERM arriving inside `Popen`, before `proc` is bound, would. RG-320 adds a pipe to that call (every command
lane), which may widen such a window; no evidence either way.

## RG-314 — a `{worktree}` env value that is also passed through to Assay breaks every seeded resume

**Status:** OPEN 2026-11-24 (reported by vbpub-rollback from the R2 run `rgw-r2-20261124T162538-r1002`: `rejected_total=14`, Assay B577). Severity: Minor, a lane-authoring trap with a lint gap (no product defect).

- **Mechanism.** Assay folds the values of the variables named in a lane's `env_passthrough` into `judge_sha256` (B142). A remote gate checks the sha out into a throwaway directory, so a lane env value that embeds `{worktree}` renders to a different path on every run. The same variable listed in the Assay lane's `env_passthrough` therefore changes the judge hash on every run, and a seeded (carried-over) resume is rejected as a judge mismatch for every mutant (14 rejected in the run above).
- **Where it was found.** `scripts/debian-install-v2/run-gate.toml:78` exports `PYTHONPATH={worktree}/assay/src:...`, and `scripts/debian-install-v2/assay.toml:35` has `env_passthrough = ["PATH", "PYTHONPATH"]`. Many `run-gate.toml` files put `{worktree}` into `PYTHONPATH` (a rough grep finds more than a dozen); the only other `assay.toml` that passes `PYTHONPATH` through is the `ciu/docs/v8-dstdns-demo` example, which is not a gated lane. The pairing is therefore currently live only in debian-install-v2. The pairing is easy to create by accident and nothing reports it.
- **Wanted.** `run-gate lanes --check` warns (not fails) for a lane whose env or argv sets a variable to a value containing `{worktree}` when the Assay config the lane runs lists that variable in `env_passthrough`, and names both files and the remedy: keep the path out of the passed-through variable (set it inside the lane command only, or use a worktree-relative value), or drop the variable from `env_passthrough` if the judge does not need it. A test pins the warning with a lane that has both, and a lane with only one of the two stays silent.
- **Close when.** `lanes --check` warns for the debian-install-v2 pairing before it is fixed, and a seeded resume across two throwaway checkouts is accepted once the pairing is removed.

Source: vbpub-core, filed on vbpub-rollback's report 2026-11-24.

## RG-315 — a remote r2 lane does not collect `r2-progress.jsonl`

**Status:** OPEN 2026-11-25 (filed by RG-297; owner of `scripts/netcup/runner` decides). Severity: Minor.

- **Cause (verified).** `scripts/netcup/runner/remote-gate.py` (~758-762) collects
  `\( -path './.assay/*' -o -path './.run-gate/*' \) -type f \( -name 'verdict*.json' -o -name 'progress*.jsonl' ... \)`: the glob is anchored at the basename start, so `progress*.jsonl` matches native run-gate assay lanes' `progress-<artifact_lane>.jsonl` but NOT `r2-progress.jsonl`. The command lane `scripts/debian-install-v2/run-gate.toml` passes `--progress .assay/r2-progress.jsonl` itself (its `artifacts = [...]` lists it), so the file exists on the remote host and is simply not collected.
- **Effect.** Nobody can tell how many candidates resumed from a seeded store. Evidence run `rgw-r2-20261124T230949-r1002`: the collected `artifacts.tgz` holds only `./.assay/verdict-r2.json`; the Assay side is B577/B580.
- **Wanted.** The collector's glob also matches `*progress*.jsonl`, which is a one-line change in the tracked runner.
- **Not fixed here.** RG-297 does not touch `scripts/netcup/runner/**`.
Source: RG-297 workspace filing (P-core-12 follow-up note), evidence run `rgw-r2-20261124T230949-r1002`.

## RG-316 — `run-gate lanes --check` does not decide several lane-contract rules

**Status:** OPEN 2026-11-25 (filed by RG-297). Severity: Minor.

- **Gap.** `lanes --check` does not decide: exact outer-to-inner lane pairing; the canary policy (cmru's `r0-r1` has no canary, cmru has `budget_per_attempt`); a command-lane mutation `--timeout-seconds` >= 1800; and the entire native r2 lane contract (`kind = "assay"`, `assay_lane`, ephemeral environment, `carry_over` accepted, `attach_r2_flex`'s refusal of a command-kind r2 lane, `select_r2_jobs` worker counts, `candidate_ram` >= 256 MiB, `resource_observer`/`clean_tree`/`pids`, no argv).
- **Kept today** in `cmru/tests/test_gate_budgets.py` and `libraries/cli-extended/tests/test_r2_lane_contract.py` (CLI-EXT-45 PARTLY DONE).
- **Wanted.** Extend `lanes --check` to these rules or accept the loss explicitly.
Source: P-core-12.

## RG-317 — two tests judge other projects from run-gate's suite

**Status:** OPEN 2026-11-25 (filed by RG-297). Severity: Minor.

- `run-gate-project/tests/test_lanes_check.py:383-412 test_real_repository_all_has_no_findings` duplicates step 2 of the `estate-lint/suite` lane and turns Run-Gate red for any OTHER project's bad budget.
- `run-gate-project/tests/test_tester_unified_base_variants.py` WATCHES `tester-unified/Dockerfile` (read at `tests/test_tester_unified_base_variants.py:27`), another project's image, rather than judging one of Run-Gate's own rules.
- **Wanted.** Decide keep/remove for the first and move the second to `tester-unified/tests`.
Source: P-core-12.

## RG-318 — the assay version pin for forwarded store flags

**Status:** CLOSED IN THIS DOCUMENTATION-AND-CODE CHANGE 2026-11-25 (`assay-v12.3.0`
is now RELEASED: tag `assay-v12.3.0`, wheel sha256
`18b03b198830a9d2732da7f235c431118ab6567d13371c46d41dd19c3c2873ba`).
Severity: Minor.

- **The floor, as the repo expresses version floors.** Run-Gate's own
  mechanism for a feature floor is a named tuple compared against the
  judge's INVENTORY version (`assay_inventory_version_meets_floor`), exactly
  as `R2_FLEX_ASSAY_FLOOR = (12, 2, 0)` holds the flexible R2 flags.
  `ASSAY_FORWARD_ASSAY_FLOOR = (12, 3, 0)` is the new one: a lane that
  forwards arguments after `--` is refused, exit 3 / NOT_RUN
  `judge-floor`, with `requires assay >= 12.3.0 (RG-318)` before any
  container starts. No new mechanism was built.
- **The check stays at run time.** Above the floor the `capabilities --json`
  probe decides: an unknown schema, unparseable output, a missing
  `commands.run`, or a forwarded flag the judge does not list is refused. A
  version claim alone never accepts a flag the judge does not advertise.
- **An unreadable inventory is refused too (review r2 M1).** The floor is read
  FROM the inventory version, so a judge whose `assay lanes --json` cannot
  answer at all used to skip the floor entirely and be refused only by the
  in-lane probe, inside a container. `plan_comparison_base` now refuses a
  forwarding lane in that state as well, before a container starts, with its
  own line (`arguments after '--' for lane 'x' need an inventory proving the
  judge accepts them (assay >= 12.3.0, RG-318): <why>. Update the checkout, or
  re-pin the judge to >= 12.3.0`); a lane that forwards nothing keeps its old
  behaviour. Both refusals name the remedy (update the checkout, or re-pin
  the judge to >= 12.3.0; the first starts it with a capital `Update`).
- **tester-unified carries assay from SOURCE, not as a wheel.** The image
  copies `assay/` (`tester-unified/Dockerfile:361`, metadata at `:203`) for
  dependency-closure generation and denies the name to any PyPI-bound pip
  (`tester-unified/gen-requirements.py:43`), and Run-Gate's source-backed
  lane setup installs the SELECTED WORKTREE's `assay/` into
  `/opt/tester-venv` at lane runtime (`run_gate.py` `assay_source_setup`).
  There is therefore no assay version pin in the image to raise: any
  checkout carrying `assay-v12.3.0` (or later) satisfies the floor, and a
  checkout older than it is refused loudly by the floor above.
- **What an image rebuild still has to do (not done here, and none of it in
  this package):** none of it moves the judge's version. A rebuild is needed
  only for the usual reasons (a new Run-Gate wheel, a moved cli-extended
  pin), and after it a source-backed lane must still install the worktree's
  `assay/` at or above `assay-v12.3.0`.
Source: RG-297.

## RG-319 — no per-run `--env` in `remote-gate`

**Status:** OPEN 2026-11-25 (filed by the RG-297 fix round). Severity: Minor.

- **Gap.** `scripts/netcup/runner/remote-gate.py:1323-1354` (`run`) accepts
  `--hosts-file`, `--out-dir`, `--project-dir`, `--repo`, `--base`,
  `--min-run-gate`, `--allow-exec-env`, `--name`, `--detach`, the resource
  and PSI/wait flags, `--collect-store`, `--seed-store`, `--store-max-mib`,
  `--poll` and the trailing `extra nargs="*"` (run-gate arguments after
  `--`) — and NO flag for one run's environment. The only environment a job
  receives is the per-repo PROFILE `env` table of the hosts file
  (`scripts/netcup/runner/remote-gate.py:162-168` validates it, `:870`
  renders it into `ENVX` as `docker exec -e K=V ...`, `:746` uses it), and
  `RESERVED_ENV` (`:87`) only guards names the job itself sets.
- **Effect.** A lane whose declared inputs change per run cannot be gated
  remotely. Concretely, cmru's lane `r2` needs `CMRU_ASSAY_BASELINE_FACTS`
  (`cmru/run-gate.toml:234` `required_env`, and
  `cmru/run-gate.toml:207` forwards it into the ephemeral environment); a
  remote run of it therefore requires editing the controller's private copy
  of the hosts file (a repo-profile `env` entry, which then applies to EVERY
  lane of that repo, not to this run). Run-Gate's own `preflight_required_env`
  (`run-gate-project/run_gate.py:9009-9021`) refuses the missing variable by
  name, so the run fails rather than misjudging — loud, but unavoidable in
  the current surface.
- **Wanted.** A repeatable `--env KEY=VALUE` on `remote-gate run`, rendered
  into the job's `docker exec` environment for that run alone, with the same
  validation the profile table already gets (`ENV_KEY_RE`, and the
  `RESERVED_ENV` / `RUN_GATE_ALLOW_*` refusals — a per-run override must not
  be able to displace the safety posture). The value must never be logged or
  written into the run record.
Source: RG-297 fix round (subtask 5); verified against the script, not inferred.
## RG-320 — a stall watch on every watchable lane kind (P1 of the no-time-budgets design)

**Status:** FIXED IN THIS BRANCH (P1 of `docs/design/no-time-budgets/DESIGN.md`,
operator decision 2026-11-25 "no time budgets that constrain a run"). No cap is
removed here and `budget = "unbounded"` is still refused (that is P2). Severity: Enhancement.

- **What was wrong.** Silence was bounded only where somebody had declared
  `stall_timeout`: exactly two lanes in the estate
  (`truenas/tnt/run-gate.toml` `live-v27`, `live-update`). An assay lane at least
  had RG-7's auto bound; a `kind = "command"` lane that declared nothing was
  unwatched, and G1 of the design (exec/bare-host command lanes) had NO signal at
  all — RG-58's load-time WARN said so out loud ("accepted, but inert").
- **What ships.** (1) `stall_bound_facts(lane)` is the one derivation of the
  bound, its SOURCE (`declared`/`auto`) and the text; a lane that declares
  nothing is armed with `DEFAULT_STALL_BOUND_SECONDS` = 300 s (operator answer
  Q4), disclosed as `run-gate: stall bound 300s (source: auto)` and recorded as
  `run_record["stall_bound"] = {seconds, source, signal}` (never
  `run_record["watch"]`, which is the cgprofile payload). (2) A NEW signal for
  the exec and bare-host runners: `StreamWatch` over `OutputTee`'s chunk
  arrivals (`make_output_stream_watch` returns `None` for any non-command kind —
  an assay lane's liveness stays its progress file, and two differently shaped
  bounds on one lane would double-report). (3) Container command lanes arm
  `LogStreamWatch` for EVERY such lane, not only the ones declaring the key.
  (4) Both watches pause under host memory PSI (`full avg10` above 5) — but ONLY on an auto bound: a
  declared number is the operator's own and is never paused. (5) Doctors/load
  WARN retire with the fact they asserted (`host_mode_stall_timeout_inert_reason`
  survives only as an unused compatibility helper).
- **Sequence lanes stay unwatched BY DECISION (design G2).** A sequence returns
  from the dispatch before any runner, so nothing is disclosed or recorded for the
  sequence itself; each member is watched by its own runner, and `_validate_lane`
  still REFUSES `stall_timeout` by name there — no accepted-and-inert key is possible.
  Rejected alternative: a "did the member history move" heartbeat, which is
  written only on member completion and therefore cannot show progress.
- **Docs in this change:** README, SPEC (`R-40f` extended, new `R-40i`, `R-08`,
  `R-30`), CONSUMERS, LANE-AUTHORING, CHANGES.
- **Open, reported not fixed:** no archived measurement of COMMAND-lane log
  silence exists, so the 300 s default is a judgement for those lanes rather
  than a measurement. Known quiet-by-design candidates that may legitimately
  exceed it are `ciu` `enroll` and `ciu-run-os-integration` (both host-mode, 20 m)
  and any lane whose child blocks on its own stdout buffering; a false STALL on
  such a lane is answered by an explicit `stall_timeout` in ITS toml with the
  measured reason, not by widening the default. The assay side of this (legit
  1935 s inter-event gaps measured on healthy runs, saved only by the PSI pause)
  belongs to P4.

Source: vbpub-core, P1 of `docs/design/no-time-budgets/DESIGN.md`.

## RG-326 — lanes that are silent by construction need a real progress signal

**State:** open · **Severity:** medium · **Owner:** - · **Links:** RG-320, docs/design/no-time-budgets/DESIGN.md

**Problem.** RG-320 armed a silence bound on every watchable lane kind, but a
watch can only judge a signal that moves. Several lanes in this estate are silent
BY CONSTRUCTION for the whole duration of one step: their script captures the
interesting subprocess's output itself (`subprocess.run(..., capture_output=True)`
around `docker load` / `docker build`, `docker run -d` + `docker wait` +
`docker logs`, a shell `out="$(...)"` around a canary's pytest call), or the
progress they emit goes to a FILE that only an `assay`-kind lane reads while the
lane itself is `kind = "command"`. For those lanes the only sound bound is their
own `budget`, which is why each of them now declares `stall_timeout` EQUAL to its
`budget` (`estate-lint/stall-progress-inventory.toml` names the command lanes that stay
unbounded, one on 2026-11-26 out of 131 outside test fixtures; annotated lanes include `assay`
`rust-r1-qualification`/`rust-r2-qualification`/`replay-pilot` and `cmru`
`installed-wheel`/`installed-wheel-live`; `mdt-cockpit`
`oci-push`/`image-runtime`/`image-runtime-built`/
`vm-system`, `ciu` `enroll`/`ciu-run-os-integration`,
`shared-ramdisk-depot-manager` `unit`/`coverage`, `cgprofile` `r0-r1`/`gate`,
`augeaswrap`-family r2 lanes, `wings-patchstack` `wings`/`coverage`, the
`gate`/`gate-full` wrappers, and others — each `run-gate.toml` comment names the
exact silent step and says that no silence bound has been measured). The
`r3`/`assay-r3` CANARY RUNNERS are the same shape and were found in the
fix-round audit (`run-gate-project` `assay-r3`, `cgprofile` `r3`, `augeaswrap`
`r3`, `libraries/cli-extended` `r3`, `scripts/damon-analysis` `r3`,
`scripts/debian-install-v2` `r3`, `scripts/gstammtisch-guide` `r3`): each
`tools/canary-run.sh` runs its selector with output CAPTURED
(`out="$(... pytest ... 2>&1)"`, or `>/dev/null 2>&1`) and prints only the
verdict after it returns, so the lane is silent for the whole of every
selector with a bound of its own `budget`. An equal-to-
budget bound cannot fail a lane `main` would let finish, but it also does not
detect a wedge: it converts "no progress signal" into "no protection". A false
STALL cannot happen; a real hang is not caught either.

**Wanted.** A real progress signal per lane, so the bound can be tightened below
the budget honestly:
- `assay` run from a `kind = "command"` lane: either run it as `kind = "assay"`
  (so run-gate reads the progress file it already writes), or give the lane a
  heartbeat on stdout — Assay's `ProgressStream` already records
  `expect_next_event_within_s` per candidate, which is the fact a bound needs.
- the `docker load`/`docker build` steps: stream instead of capture
  (`capture_output=False`), or print a per-step marker from the driver before
  each import, so the lane's own stdout moves.
- the detached `docker wait` gates: `docker logs -f` in the background, or a
  per-suite marker printed as each target finishes.
- the `out="$(...)"` canary pattern (`tools/canary-run.sh`, seven lanes above):
  `tee` through a file, or print the selector's name BEFORE the captured call.
  Then each lane's `stall_timeout` can be measured and lowered; until then its
  comment stays true and its bound stays equal to its budget.

The five additions in round 2 were checked against their producers: Rust R1
captures all Cargo output and prints no progress; Rust R2 captures each
cargo-mutants case and reports after it returns; replay-pilot captures pytest
and reports after each mutant/pristine pair; installed-wheel captures its
build/install/render commands and prints after completion.

Source: H1 of the RG-320 fix rounds 1 and 2 (reviews `ntb-p1-review-r1.md` and
`ntb-p1-review-r2b.md`, controller rulings H1); every claim above was checked
in the code that produces the output, not inferred from lane names.

## RG-327 — a STALLED `exec` lane leaves the in-container command running

**State:** open · **Severity:** medium · **Owner:** - · **Links:** RG-320, RG-41, run-gate-project/run_gate.py (exec stall path)

**Problem.** A stall on an `exec` lane terminates the `docker exec` CLIENT
process group. `docker exec` disconnecting does not reliably stop the
in-container child (`run_gate.py` says so at its own exec-spawn comment, and the
same fact is why the container path calls `docker kill`), so a stalled exec lane
reports `STALLED`/`ERROR` while the suite it started keeps consuming the shared
persistent runner's CPU. Before RG-320 this path was reachable only for an assay
lane's progress watch; RG-320 arms every `exec` command lane, so the exposure
widened from a few lanes to all of them. The STALLED message now says the
in-container command may still be running (one sentence, added in the RG-320 fix
round), so the operator is not misled, but nothing stops the survivor.

**Wanted.** On the exec stall path, ask the runner to stop the in-container child
before/after terminating the client — e.g. a per-invocation `timeout` wrapper
around the in-container command (the `budget` wrapper the lane already uses when
it declares one), or a `docker exec <container> pkill -f <marker>` using a marker
run-gate itself put on the command line, disclosed by name in the STALLED
message. Do NOT kill by container: the exec target is SHARED between lanes.
Failures of the stop attempt must be reported, never swallowed — a survivor that
nobody noticed is the defect this item exists for.

Source: L1 of the RG-320 fix round 1.

## RG-328 — a lane's `stall_timeout` and its `budget` are read side by side but nothing checks that the bound is fitting

**State:** open · **Severity:** low · **Owner:** - · **Links:** RG-320, RG-326, RG-320 fix round 1 (H1)

**Problem.** H1 of the RG-320 fix round declared `stall_timeout` EQUAL to each
lane's own `budget` wherever a lane is silent by construction, which is an
honest and safe bound (it can never stop a lane `main` would let finish) but it
also means those lanes are effectively UNWATCHED: a real wedge in them is only
noticed when the budget ends the lane, so P1 adds no protection there and RG-326
records that as "no protection" rather than "protection". Today nothing notices
such a pairing: `budget` and `stall_timeout` are separate keys with the same
duration grammar, read side by side by `print_lane_bounds`, validated
independently, and never compared. A lane that later drifts into the same shape
(silent by construction, bound declared, bound set wrong) is invisible, and the
reverse case — a `stall_timeout` declared SHORTER than a lane's own legitimate
silent window — is invisible too, right up to the false STALL that H1 exists to
prevent.

**Wanted.** A load-time (or `lanes --check`) FINDING, not a refusal, that names a
lanes whose `stall_timeout >= budget` as "this lane is silent-by-construction or
declares a bound it can never reach: the bound protects nothing" — so the estate
can see how many lanes are in that state, and so a new lane in the same shape is
visible at review instead of only on a wedge. Pair it with RG-326's progress-signal
work: the finding should disappear exactly when a lane gains a real signal and
its bound can be lowered below its budget.

**Do not** turn it into an error: a bound equal to a budget is legitimate (a lane
of unknown cadence whose budget is the only fact anyone has), and refusing it
would make a first-ever lane unwatchable again — the exact trade-off Q4 already
settled in the other direction.

Source: H1 of the RG-320 fix round 1, and the seven canary runners found in the
same audit (RG-326's own note).


## RG-321 — ephemeral gate lanes should lose host OOM races before the controller

**Status:** FIXED IN THIS BRANCH (rev 76). Severity: Enhancement.

The operator's 2026-11-26 host policy makes RAM the limiting resource: when
the host OOM killer must choose, disposable gate lane containers should be
selected before the interactive controller. `memory.low` does not steer victim
choice, so each ephemeral lane's detached `docker run -d` now sets
`--oom-score-adj 500` from one named module constant. Run-Gate prints the value
and includes it in the visible/dry-run argv. The short inventory and fitness
probe (`docker run --rm`), exec lanes (`docker exec`), and bare-host lanes are
outside this setting.

**Oracle.** The ephemeral argv test asserts `--oom-score-adj 500` before the
image and the lane-fact disclosure. Separate assertions keep the option out of
the probe and exec argv.
Source: operator direction, 2026-11-26.

## RG-322 — close RG-297's three Low review follow-ups

**Status:** FIXED IN THIS BRANCH (rev 76). Severity: Low.

- **L-a.** `CONSUMERS.md` now quotes the actual no-inventory prefix,
  `arguments after '--' for lane ...`.
- **L-b.** The no-inventory refusal ends with the same actionable checkout or
  judge-pin remedy as the readable-but-too-old version refusal; the consumer
  text and this backlog quote match the emitted line.
- **L-c.** If the inventory is unreadable and the invocation combines Run-Gate
  selective/flexible controls with forwarded `--` tokens, the refusal names
  the RG-318 forwarded-arguments cause first. It still happens before the lane
  starts; the no-forwarded-token path remains unchanged.
- The capability-probe docstring no longer says a normally versioned
  pre-12.3.0 Assay reaches the probe: the readable inventory floor rejects it
  earlier. It now describes a judge that passes the inventory floor but lacks
  the capability command.

**Oracles.** Regression tests assert the quoted prefix and remedy, exercise the
combined unreadable-inventory case with no judge run, and retain the existing
no-forwarded-token control.
Source: RG-297 independent final review L-a/L-b/L-c (2026-11-26), rechecked
against the current code and docs.

## RG-323 — provide effective CPU-time benchmark and host identity inputs

**Status:** OPEN 2026-11-26. Severity: Enhancement.

- **Wanted, first stage.** The Run-Gate launcher read-only bind-mounts
  `/var/lib/mdt/host-facts/cpu-benchmark.json` into each gate container at the
  same path and sets `ASSAY_HOST_ID` to a stable host name or machine-id hash.
- **Wanted, after hostobs HOB-90.** Provide the hostobs socket and its group,
  plus the gate container's host cgroup path and cgroup id (`cgroup_id`).

These inputs let Assay derive host-relative effective CPU-time bounds and
attribute per-cgroup measurements without a host-name-dependent resource
summary. Source: `assay/docs/DESIGN-EFFECTIVE-CPU-TIME.md` §5 (record path),
§8, “Packages” (core/run-gate), and §9, Q3.

## RG-324 — pin the non-judgement mapping of Assay's wall stop with a test

**Status:** OPEN 2026-11-26. Severity: Minor.

Assay's decided wall-stop result is outcome `BUDGET_EXCEEDED` with reason
`LANE_TIMEOUT`, exit 4; there is no wall-stop code and no `INCONCLUSIVE`
mapping. Run-Gate already maps `BUDGET_EXCEEDED` to `BUDGET_EXCEEDED` and
records it as resumable, so no behaviour change is expected. Open: once Assay
ships the final reason contract, confirm it and pin that mapping with a test.
Do not change how `INCONCLUSIVE` is mapped. Sources:
`assay/docs/VERDICT-V21-DELTA.md` §8.1 (b) and
`assay/docs/DESIGN-EFFECTIVE-CPU-TIME.md` §6.4, wall-time bullet.

## RG-325 — if Assay bumps the lane inventory schema, accept only the new one

**Status:** OPEN 2026-11-26. Severity: Minor.

Today Assay defines only `LANE_INVENTORY_SCHEMA_VERSION = 1` in
`assay/src/assay/cli.py`, and Run-Gate accepts only that inventory version.
As decided today Assay 13.0.0 / verdict v21 does not bump it (it stays 1 and
only removes two keys). If a later Assay release bumps it, Run-Gate must move
to accepting only the new schema in a release that follows Assay's. Do not add
dual-version support. Sources: `assay/src/assay/cli.py` and
`assay/docs/VERDICT-V21-DELTA.md` §8.1 (a).

## RG-329 — host runners need a private Run-Gate start and verdict event stream

**Status:** FIXED IN THIS BRANCH (rev 78, P-fd-05 package A2, review r1 fix round 1). Severity: Enhancement.

A fleet runner cannot trust the shared lane log for container identity or
verdict: lane output can forge Run-Gate's anchored summary, and Run-Gate can
exit before printing its own. Paired `--event-file` and `--job-id` flags now
write host-owned JSONL events outside the checkout and lane mounts. Start
events carry Docker's identity (or explicit nulls); the sole normal `finish`
path writes the verdict only after its anchored summary. Nested member, retry,
and worker dispatches never inherit the event file. Consumer acceptance
requires agreement among the event, anchored log line, process status and
container inspection: the submitted checkout mount in both modes, Docker labels
only for a container Run-Gate started.

**Oracles.** Tests cover paired-option and ID validation, path refusals and
mode, ephemeral and adopted IDs, foreign same-name rejection, null-container
events, a forged lane summary, abrupt exit without `finish`, JSON and plain
output, event-write failure, and composite/worker non-inheritance. The forged
summary and sequence-inheritance tests were observed failing before their
implementation.

Source: P-fd-05 package A2 controller rulings and design §§2.2, 4.4, 7.

**Review r1 closure.** Existing event files must be single-link regular files;
container IDs are published only as recognized lowercase 64-hex values; the
consumer selects exec or Run-Gate-started inspection from its own resolved
request and checks the checkout mount in both modes. A write error after a
partial line may leave an unparseable tail, which is ignored; a missing or
duplicate job verdict is not passed. Tests cover path and descriptor hardlink
refusals, post-validation `ELOOP`, inspect-by-ID argv and the foreign-name red
proof, strict mount-source refusal, a forged PASS relayed by a failing lane,
the direct `_dispatch` PID-1 library guard, and shard-name verdict fallback.
The consumer contract also says a cleanup-time signal status mismatch and a
container removed after a partial start are not-pass cases.

**Review r2 closure.** The re-attach record keeps a start line that is not a
recognised id, so the same-name identity check cannot be skipped; the
symlink-swap oracle now makes the kernel refuse because of `O_NOFOLLOW`; an
unidentified container publishes no image id; the contract states the lane
names of shard and composite runs, what any other unparseable line means and the
mount-namespace assumption. Left open as RG-331.

## RG-331 — the job event sink check and acceptance rule can be hardened

**State:** open · **Severity:** low · **Owner:** - · **Links:** RG-329

**Problem.** (1) The event path is compared with every mount source as a
normalised string in run-gate's own mount namespace: a symlinked source, or a
runner mounting the directory under another namespace's path, passes although the
lane can see the file. The acceptance rule rejects extra or forged lines, so this
is not a way to a pass; whether Docker reports a symlinked source resolved was
not checked. (2) An existing non-empty event file is accepted and appended to;
one fresh path per invocation is only a consumer duty. (3) An image id is
published as Docker prints it, without a shape check.

**Candidate fixes.** Resolve local sources best-effort before comparing; refuse a
destination with `st_size > 0` at the path and descriptor checks; accept only
`sha256:` followed by 64 lowercase hex characters, else null with a reason.

Source: P-fd-05 package A2 review r2, findings N3, N4 and N5.

## RG-330 — the command-lane liveness check has known escapes and untested rules

**State:** open · **Severity:** low · **Owner:** - · **Links:** RG-320, RG-326

**Problem.** `estate-lint/tests/test_command_liveness_inventory.py` reads only files named `run-gate.toml` (a central
`[lanes.*]` table in `run-gate.root.toml` would escape; none exists today); its `RUN_GATE` spellings omit `run_gate.py`
and path forms; calls made inside scripts are not followed; sequence members and derived assay bounds are not compared
with a wrapper's bound; the progress evidence check is textual, so a false guarantee passes it. No synthetic test covers
`_progress_errors`, a removed or renamed lane, the undeclared wrapper's 300 s default, or a stale wrapper entry.

**Wanted.** Close the escapes that are cheap to close, add a synthetic test per untested rule, and review each new
inventory entry against a gate log (longest observed gap between output lines).

Source: vbpub-core, RG-320 P1 delta review, 2026-11-26.

## RG-332 — the retained-container slice states what it does, where a consumer reads it

**State:** done in this branch · **Severity:** enhancement · **Owner:** - ·
**Links:** RG-329, `fleetd/docs/DESIGN-FD-067-short-lane-observation.md`

`--retain-lane-container` (RG-s1) now hands a lane's container to the owning
job's consumer when the flag, a full lowercase 64-hex container id and a
nonempty `run-gate.job` label all hold; the in-flight record keeps a `retained`
marker `{container, container_id, job}` (schema stays 2) and gains `recorded:
true` only after the run's history entry exists. A marked record is reconciled
from the RECORD: a live owner is followed, a present container with no live
ower refuses (exit 2), a gone container is cleared silently only when `recorded`
is exactly `true`, and any unreadable or disagreeing marker refuses. `--fresh`
removes such a container only with a well-formed marker, owner liveness exactly
`dead` and one inspect by the recorded full id answering the same id, the same
name and `State.Running == false`; the removal is `docker rm <full id>` without
`-f`.

**Docs in this slice:** SPEC `R-04d` (the flag belongs to the event pair and is a
request) and `R-39c` "Retained lane containers" (the whole contract above, plus
the failed-`docker run` `retain: false`), CONSUMERS "Retained lane containers"
(the consumer's own steps: verify id and `run-gate.job`, read the container's
facts while it exists, remove by exact id; the `--fresh` escape), and CHANGES.
No run writes `retain: true` on a `lane-started` event yet (RG-s2), so a consumer
must not read that field's absence as "not retained".

Source: core-rgs1 run 5 (2026-11-29).

## RG-333 — a failed `docker run` may `docker rm -f` another client's container

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-12, RG-331

A `docker run -d` that fails on a container-name conflict (or after creating
part of a container) reaches the RG-12 cleanup, which runs
`subprocess.run([docker, "rm", "-f", name], ...)` (`run_gate.py:20081`).
The name is the lane's deterministic container name, so when the conflict came
from ANOTHER client's container wearing that name — a live gate run in another
terminal, or a retained container whose record this client never read — that
`rm -f` destroys it. RG-12's intent was this run's own partial container; the
code names the container by NAME, which is not an identity. RG-s1 made this
sharper: a retained container is deliberately left standing under exactly that
name.

**Wanted.** Remove the partial container only when its id was observed on
stdout/inspect from THIS `docker run`; otherwise preserve the logs (if they
belong to this run) and refuse naming the foreign container instead of removing
it. Oracle: a fake docker whose `run -d` exits nonzero while a live container
wears the requested name — the foreign container's `rm` argv is never issued,
and the refusal names it.

Source: core-rgs1 run 5 (2026-11-29).

## RG-334 — option abbreviations of the event pair escape `strip_job_event_options`

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-308(b), RG-329

`RunGateArgumentParser` keeps argparse's default `allow_abbrev=True`, so every
unambiguous prefix of `--event-file` and `--job-id` is accepted (for example
`--event-f`, `--job-i`). `strip_job_event_options` removes only the exact
spellings `--event-file`, `--job-id`, their `=value` forms, and the
`--retain-lane-container` prefixes. An internal worker/retry dispatch built
from the child argv therefore inherits an abbreviated event pair the parent
refused to forward — the opposite of RG-329's "nested dispatches never inherit
the event file".

**Wanted.** Either disable abbreviations for the whole parser (RG-308(b)'s
owner decision) or strip by the same acceptance rule the parser uses (every
unambiguous prefix), with a test per prefix. No tracked caller uses an
abbreviated event flag today.

Source: core-rgs1 run 5 (2026-11-29).

## RG-335 — `--retain-lane-container` is accepted and ignored on exec, host and bare-host lanes

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-329, RG-332

`--retain-lane-container` reaches `run_container_lane` only (the
`run_container_lane` dispatch in `main()`; `run_gate.py`'s own comment there
says sequence members and the exec/bare-host runners start no container of
run-gate's own and are not forwarded the flag in this slice). The flag is
accepted alongside `--event-file`/`--job-id` on exec, host and bare-host lanes
too, where nothing says so: no line names the flag and the lane runs exactly
as without it. Those runners keep no container of their own, so this is not a
removal hazard, but it is a request silently dropped.

**Wanted.** A DISCLOSURE line, not a refusal: the design lets the flag be
passed on those lanes, so the lane must run and the line must say the flag
has no effect there. Take it with the slice that writes `retain` on the other
emitters (RG-s2), where each emitter's own truth about retention lands. Oracle:
an exec, a host and a bare-host lane invoked with the full event pair plus the
flag each print one line naming the flag and why it does not apply, and no
existing lane behaviour changes.

Source: core-rgs1 (RG-s1 review, 2026-11-29).

## RG-336 — the adopt/collect path keeps no in-flight record for a `recorded` stamp

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-332

`mark_retained_recorded` stamps `recorded: true` from
`run_record["_inflight"]` after the run's history entry was written. Exactly
two paths assign that key: the fresh `docker run -d` write and the owner-alive
FOLLOW in `resolve_inflight`. The ADOPT/COLLECT path — dead owner, container
still present — populates the run record through `adopt_inflight_start`
(duration, image selection, judge, start epoch) but never `_inflight`, so a
RETAINED record reaching it would finish without the `recorded` stamp
(`mark_retained_recorded` returns without writing when the payload carries no
readable marker) and leave a marker claiming a result that was recorded.
Unreachable today: a retained record with no live owner refuses (exit 2)
rather than adopting, so only an ordinary (unmarked) record is adopted, and
unmarked records are never stamped.

**Wanted.** Assign the record to `run_record["_inflight"]` on the adopt/collect
path as the follow path does, so the stamp rests on the same fact. It must not
add record rewrites for runs without the flag: the stamp function already
returns without writing when `record_retained_container` finds no marker, so
no unmarked run gains a write. Oracle: a fake-docker adopt of a `retained`
record (built directly, since the live guard refuses that state) yields one
history entry and a record whose marker carries `recorded: true`; an adopt of
an ordinary record issues no in-flight rewrite.

Source: core-rgs1 (RG-s1 review, 2026-11-29).

## RG-337 — a renamed retained container is not found by the reconcile's name lookup

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-332, R-39b

`resolve_inflight`'s retained branch decides presence from
`container_state(docker, name)` — a lookup by the record's CONTAINER NAME. A
retained container belongs to the job's consumer, and that consumer may
`docker rename` it between the run and the next invocation. After a rename the
name lookup answers "no such object" for a container that still exists, so the
record reads GONE: with `recorded: true` it is cleared silently while the
container survives under the full id the record named, and without it the run
is recorded `aborted` and a second container is started for the lane — the
duplicate `R-39` exists to prevent.

Name-based reconciliation is pre-existing for unmarked records (`R-39b`): the
name lookup has always been the presence question there, and a renamed
container is equally invisible to it. The marker makes the loss worse, because
the record is the only thing naming the container by its full id.

**Wanted.** Optional probe by the recorded full id before absence is declared
(tolerant: an id that answers means present, whatever name it now wears), so a
`recorded: true` record is not cleared while the container survives. Not
demonstrated live; the reconcile branch and the id lookup are both in
existence (`inspect_container_identity` already asks by id).

Source: core-rgs1 (RG-s1 review r2, 2026-11-29).

## RG-338 — a retained run loses the xdist isolation reason

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-332

When this run's container is retained (`--retain-lane-container`, `R-39c`) the
xdist serial recheck is skipped, because the first container and its record are
kept for the owning job and cannot be started beside. A command lane at N > 1
that exits 1 therefore keeps its plain `FAIL` rather than being re-run serially,
so a failure that would have passed at `{workers} = 1` is never reported
`XDIST_ISOLATION`.

**Wanted.** A serial re-run that can start beside a retained container, or
another way to establish the reason, so the retained path keeps the isolation
diagnosis it loses today.

Source: core-rgs2 (RG-s2, 2026-11-29).

## RG-339 — nested sequences can run one lane twice under --retain-lane-container

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-332

Direct duplicate members of a sequence are refused at load. A lane reachable
twice through a NESTED sequence is not: with `--retain-lane-container` the
second run of that lane meets the first run's retained in-flight record, and the
first run's container is kept for the owning job rather than removed.

Not demonstrated; read from the code. **Wanted.** Refuse that shape when the
flag is given, or give the second run its own record.

Source: core-rgs2 (RG-s2, 2026-11-29).

## RG-340 — a skipped xdist recheck leaves no field in the run record

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-338

When a retained run skips the serial recheck, only the printed line says so: the
run record carries no `xdist_recheck` field, so a reader of the record cannot
tell a failure that was never rechecked from one that did not qualify.

**Wanted.** Record the skip and its reason, and describe the field in SPEC R-54.

Source: core-rgs2 (RG-s2 review, 2026-11-29).

## RG-341 — the retained keep line names a record that may not have been written

**State:** open · **Severity:** minor · **Owner:** - · **Links:** RG-332

When the in-flight record write returns false (an un-ignored `.run-gate/`,
R-36g), the lane continues and keeps the container, but the line about a retained
container can still say the re-attach record is kept at its path.

Read from the code, not demonstrated. **Wanted.** Say that no record exists.

Source: core-rgs2 (RG-s2 review, 2026-11-29).

## RG-342 — a FAIL verdict names the failure COUNT but not the failing TESTS, because the raw stdout tail is consumed by traceback bodies

**State:** open · **Severity:** major · **Owner:** - · **Links:** RG-97 (the same class: a result that
claims completeness while omitting part of its input)

**Measured, not read** (2026-12-18, vbpub-ciu, from the retained verdict artifacts):
every `ciu-gate` FAIL under `artifacts/release-program-20261027/logs/rgw-*-ciu-gate-*.verdict-1.json`
carries a `result_stdout_tail` of **exactly ~65,536 B**, in which the failure COUNT survives
(`===== 26 failed, …`) but **`FAILED <nodeid>` lines do not: `named=0` on every one**, across 13
consecutive FAILs with counts of 4, 8, 9, 12, 20 and 26.

**Root cause, measured.** The cap is a TAIL (`result_stdout_tail`, exactly 65,536 B), and pytest's
verbose traceback bodies fill it. In `rgw-20261216T171416-p1907248` the
`=== short test summary info ===` header sits at **offset 63,671 of 65,524 — 97.2% into the tail —
with only 1,853 B left after it**, which was consumed by `SKIPPED` lines. The `FAILED` lines had
already been cut off the top. The count survives only because it is on the LAST line. A quieter
suite survives by luck: a `cmru` verdict of the same shape kept all 26 names, so this is
**size-dependent**, not a blanket behaviour — which is why it was never noticed as a defect.

**Cost, measured in agent runs.** A successor implementer cannot recover the names from the verdict,
so it pays a local reproduction plus a duplicate full lane: in the ciu PLAN-2 cohort every yielding
run wrote its handover's `§6 Failing tests` as "UNKNOWN NAMES" and every successor but one then
spent calls and a ~9-minute lane recovering them. The one that did not was the run whose CONTROLLER
had already reproduced locally and put the ten names in its brief.

**Required contract.** A verdict must carry the failing-test NAMES as a STRUCTURED field, not only
inside a byte-capped prose tail. The names are known to run-gate before truncation. Minimum: capture
and store the `short test summary info` block (and any `FAILED <nodeid>` lines) as its own bounded
field, keyed per lane, so a consumer never has to parse a tail whose head was discarded. **Do not
raise the cap**: a bigger blob has the same failure mode at a larger threshold, and the defect here is
that the resume-critical fact is the part that gets dropped first.

**A PREFLIGHT companion was requested by the operator and belongs in the same entry.** The operator's
constraint, verbatim: *"no pytest can be assumed present in the environment outside the test
container. some cheap preflight checks might be good for early and informed results before work
commences."* So any early-failure surface MUST be preflight-shaped: checks that need only run-gate's
own dependencies (declared lane resolvable, `run-gate.toml` parseable, toolchain paths present, image
present, worktree clean, base resolvable, `--check-env`-style scans) — never a `pytest` invocation on
the host. A host-side `pytest --maxfail=1` is explicitly NOT the answer: pytest lives in the tester
container. **Wanted:** a `check`-shaped verb (or an existing one extended) that reports these cheap
facts and their verdict BEFORE a lane is dispatched, so an implementer is informed early instead of
buying a lane to learn a fixture is broken.

**Oracles.** A FAIL verdict exposes one structured entry per failing nodeid, and the entries agree in
count with the `===== N failed =====` line. A tail that would drop the names still yields correct
structured entries (build a synthetic 200 KB traceback). A PASS verdict carries an empty collection,
not an absent field. The preflight names each precondition it can check and refuses only the ones
that genuinely block, with exit status preserved as advisory unless the operator opts into refusal.

**Documentation.** SPEC needs the verdict field, its bound and its guarantee; CHANGES on the release
that ships it; README/CONSUMERS for the preflight verb.

Source: vbpub-ciu controller (2026-12-18), measured on the PLAN-2 cohort's own retained verdicts.

## RG-343 — an exec-mode lane refuses LATE when the checkout has no rendered `ciu.global.toml`

**State:** open · **Severity:** minor · **Owner:** - · **Links:** CIU-216 (ciu's own backlog; the
entry this was split out of)

Filed by the `ciu` project controller as the cross-project half of **CIU-216**. The two halves were
split deliberately, and the split is recorded in CIU-216's own `Disposition (PKG-11 …)` paragraph:
`ciu` ships what a prepare-only `ciu worktree create` can honestly say, and the consumer that
**needs** the rendered file owns the refusal.

**What ciu already ships (PKG-11, merged `90e446b59`).** `ciu worktree create` stays prepare-only
(CIU-161). Its existing INFO, `worktree._report_docker_endpoint_for_preparation`
(`ciu/src/ciu/worktree.py:6476`), now states that `ciu.global.toml` is rendered later by `ciu render`
or `ciu up`, and keeps naming every socket path it tried plus `DOCKER_HOST`. `create` adds **no**
refusal. An offline root (S2.8b) gets no endpoint line at all. Pinned by
`ciu/tests/tests/test_ciu_216_create_info_names_the_renderer.py`.

**What belongs here, and is NOT in ciu.** The consumer that reads the rendered file — a run-gate
exec-mode lane — currently fails on **infrastructure, late, without naming its cause**. It should
refuse **early**, in one message, naming:

1. the absent file (`ciu.global.toml`) and the absolute path it looked for;
2. the command that produces it (`ciu render`, or `ciu up`);
3. where the endpoint is also missing (`DOCKER_HOST` unset and no default socket), the endpoint
   itself and the remedy spelling `DOCKER_HOST=unix:///path/to/docker.sock`;
4. that this is a PREPARATION gap, not a failure of the code under test — so a lane verdict must not
   read as a product FAIL.

**Measured context.** Found in `netcup-api-filter` on CIU 7.25.0 under `env -i` with the socket at a
non-default path; setting `DOCKER_HOST`, or copying a sibling's rendered file, restored the lane.
Not re-reproduced on 7.25.1.

**Close when.** A lane run in a freshly created worktree with no `ciu.global.toml` ends with that
refusal rather than a late infrastructure failure, and a test pins the message under a clean
environment (`DOCKER_HOST` unset, socket at a non-default path); the negative half is that a
checkout WITH the rendered file and a reachable endpoint behaves exactly as today.

Source: vbpub-ciu controller (2026-12-18), filing the run-gate half of CIU-216 after PKG-11 shipped
ciu's half.

## RG-344 — a suite lane's 90m budget is calibrated at concurrency 1, and a SUITE-CLASS lane is admitted concurrently with another SUITE-CLASS lane on the same host, so every overlapping pair costs a full lane run

status: open
2026-12-18 (vbpub-agctl controller, measured from the live store — 84 suite lanes on v1001)

**THE MEASUREMENT.** Every `suite` lane on v1001 whose start and end I could read, split by how many
other suite lanes were in flight at its midpoint:

| concurrency | count | durations | verdicts |
|---|---|---|---|
| **1** | 27 | **51–64 min** (median 57) | PASS (the 4 FAILs are 1–2 min reds, a different population) |
| **≥2** | 11 | up to the 90m deadline | **every long one ended `BUDGET_EXCEEDED`** |

The two suites that hit the deadline are the cleanest pair of the whole store:
- `rgw-20261218T121133-p233295` 12:11→13:42 **91m**, conc≥2, `BUDGET_EXCEEDED`
- `rgw-20261218T124209-p497176` 12:42→14:13 **91m**, conc≥2, `BUDGET_EXCEEDED`

Both ran **91 minutes** against a **90 minute** budget while a sibling suite was in flight. Their
sibling-free peers finish in **56–64**. So an overlapping pair needs ~1.4x the solo time and lands
just past a deadline that has **no headroom for a second tenant**.

**AND THE BUDGET SAYS SO ITSELF.** `scripts/controller/run-gate.toml:12-13` records that the budget
"is the slowest measured time x 1.6 (about 88 min, rounded up to 90m)", where the slowest measured
time is a **solo** 55m14s. There is no `x 1.6` left for a co-tenant — the calibration assumes the
lane has the host.

**THE ADMISSION HOLE.** `run-gate` admits up to **8 slots** per host (`remote-gate.sh status
--occupancy` lists v1001 slot1..slot8, plus an `admit` ticket) and has **no notion of lane CLASS**.
Every slot is interchangeable, so two `suite` lanes — the most expensive class the estate runs — take
two slots and contend on the same cores. `cpu_weight` (the `resources.cpu_weight` RG-45 already
discusses) makes the sharing **fair**; it cannot make it **free**, and nothing bounds the sum. That
is exactly the gap RG-80 named for cross-worktree gate containers, one layer up: RG-80 caps *gates*,
not *lanes within a gate host*.

**THE EVIDENCE IT IS RECURRING, NOT MY LUCK.** It is in this store on **2026-12-17**:
`rgw-20261217T044803-p3964404` (11m, conc≥2, `BUDGET_EXCEEDED`) and `rgw-20261217T050123-p4014602`
(11m, conc≥2, `BUDGET_EXCEEDED`) — two more, a day earlier, same shape. This is not a one-window
artefact and it was happening before this controller touched anything.

**IT IS ALSO MY SCHEDULING ERROR AND I AM RECORDING BOTH HALVES.** On 2026-12-18 I launched the
AGC-71 re-lane at 13:49 "EXCLUSIVE, slot 1 of 8" and believed that stated the isolation. It did not:
slots are interchangeable, the occupancy read showed slot2 already HELD by the AGC-65 docs lane
(since 12:47), and I had checked concurrency by reading result files rather than by asking
`status --occupancy` before launching. **A slot is not a queue position.** The tool even documents
the supported way to ask (`remote-gate.sh:18-20`), and I did not use it before dispatch.

**THE FIX TO CONSIDER (not decided here):** admission should know a lane's CLASS and a class's
measured cost, so a second SUITE-CLASS lane either waits or is admitted with a budget that reflects
the co-tenant. Two shapes worth measuring before choosing: (a) refuse/wait a second `suite` on a host
that already has one, and (b) admit it but scale its deadline by the measured overlap factor (~1.42).
**(b) is a budget change and the operator's standing rule forbids raising the 90m suite budget —
so this ticket does NOT propose raising it.** The honest reading of the rule is that 90m is correct
FOR A LANE THAT HAS THE HOST; the defect is admitting a second one. (a) or an explicit
"co-tenant" admission decision is the direction to evaluate, not a bigger number.

**A controller-side mitigation that needs no code (already binding on me):** before dispatch, ask
`remote-gate.sh status --occupancy` and do not start a `suite` lane on a host that already lists one
HELD. That is a discipline fix for today; the ticket is that the tool lets the mistake through.

**Related:** RG-80 (no daemon-wide cap on concurrent gates), RG-45 (host-wide multi-tenant CPU
contention breaking a vitest lane), RG-68 (budget calibration). NC-82 is the companion defect: when
this happens the `reason` written says the budget was not the cause.
