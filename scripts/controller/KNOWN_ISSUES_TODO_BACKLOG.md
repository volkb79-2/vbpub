# controller — known issues, TODO, and backlog

Created 2026-11-12 from the backlog-filing review of the controller-side job
launchers and resume tooling. IDs are `CTL-N`, allocated sequentially in this
file (no other allocator exists).

Normative behavior belongs in this directory's `README.md`, `rules.md`, and
`docs/` guides. A FIXED entry means code, tests, and documentation landed
together.

## Status

| ID | Summary | Severity | Status |
|---|---|---|---|
| CTL-01 | OpenCode and incomplete Codex run-name guards can reuse stale completion or mixed run records | Major | SUPERSEDED by CTL-37 (2026-11-24) |
| CTL-02 | Host queue status is read from the configured controller home; retained queue state must move with that home before purge | Minor | OPEN 2026-11-13 |
| CTL-03 | `pi-impl.sh` passes the whole prompt file as one argv element; a prompt above about 128 KiB fails to start, and a leading `@` may be read as a file reference | Minor | OPEN 2026-11-14 |
| CTL-04 | The parallel-start test rarely fails without the account-state lock, and no mutant depends on it | P2 | OPEN 2026-11-15 |
| CTL-05 | The account state `threads` map grows by one entry per thread and is never pruned | P3 | OPEN 2026-11-15 |
| CTL-06 | `find-thread-account` falls back to reading every run stream in the runs directory | P3 | OPEN 2026-11-15 |
| CTL-07 | A catalog-guard refusal on the automatically picked account does not try the other account | P3 | OPEN 2026-11-15 |
| CTL-08 | Experiment harnesses overwrite their own logs; no per-run log directory and no teed driver output | P3 | OPEN 2026-11-15 |
| CTL-09 | The Codex compaction retest records no per-run compaction setting and reads no app-server compaction item | P3 | OPEN 2026-11-15 |
| CTL-10 | Worker briefs do not state the measured harness environment limits, so workers rediscover them | P3 | OPEN 2026-11-15 |
| CTL-11 | A readback built by a non-Claude controller has no layout (no recent-prose tail, no marker) until NL-65 | P3 | OPEN 2026-11-15 |
| CTL-12 | The remote-gate helper refreshes its cached `remote-gate.py` through a shared `.new` temp name, so concurrent launches collide before anything reaches the host | P2 | FIXED 2026-11-16 (repository successor `scripts/netcup/runner/remote-gate-cache.sh`) |
| CTL-13 | A final assistant message with `stopReason=stop`, a tool call and no text classifies `SUCCESS` although the documented contract requires text | Minor | FIXED 2026-11-16 |
| CTL-14 | Nothing stops two wrappers from running the same run name (or session) at once; both write the same `.done`, `.events` and retry counter | Should-fix | FIXED 2026-11-16 |
| CTL-15 | `.live`'s `latest_total_tokens` reads `0`: a zero usage report stands in for the measured context size | Should-fix | FIXED 2026-11-16 |
| CTL-16 | `since-commit` shows the branch's last-commit age unqualified, so before the run's first commit it reports the base commit's age | Minor | FIXED 2026-11-16 |
| CTL-17 | `stopReason=length` (the context window filled) is classified `INCOMPLETE`, so the controller cannot tell a truncated run from a broken stream | Should-fix | FIXED 2026-11-16 |
| CTL-18 | `HUNG-TOOL` is decided on wall-clock alone: the sidecar carries no progress evidence, no tool command and no child identity, so a heavy-but-progressing tool (or one blocked by the agent's own FIFO) reads as hung | Should-fix | FIXED 2026-11-17 (2026-11-16 fix reopened in review round 1: it summed the wrapper's whole subtree) |
| CTL-19 | A wrapper that dies without writing `.done` is indistinguishable from a running one in `job-check` (`RUNNING (no .done)`), and `codex-impl.sh ... resume` never writes a marker on a kill | Should-fix | FIXED 2026-11-16 |
| CTL-20 | An epoch the sidecar could not re-read is lifted to the tool's start, so `HUNG-TOOL` is again decided on wall-clock alone | Should-fix | FIXED 2026-11-17 |
| CTL-21 | The progress rule compares an exactly-equal pid set, so any churn (`make -j`, per-test subprocesses) resets the baseline and a silent churning tool reads `LONG-TOOL` indefinitely | Should-fix | FIXED 2026-11-17 |
| CTL-22 | The Codex ownership-descriptor close on the resume and auto-resume exec lines has no individual test or mutant, so deleting it there passes the suite | Should-fix | FIXED 2026-11-17 |
| CTL-23 | The owner record is written before the route, account and credential refusals, so a refused launch overwrites the previous owner's identity and `job-check` reports `DIED` for a name that never started | Should-fix | FIXED 2026-11-17 |
| CTL-24 | The tool-subtree scope for the progress rule is all of the agent's descendants, so a long-lived helper the agent keeps as a child reads as progress (errs toward `LONG-TOOL`) | Known limit | BY DESIGN 2026-11-17 |
| CTL-25 | `job-check`'s read-only lock probe holds an exclusive `flock -n` for about a millisecond, so a claim that lands in that window fails with `already owned by pid <unknown>` (exit 2) | Should-fix | OPEN |
| CTL-26 | `pi-live.py` makes the whole progress reading `None` when one member vanishes between the process scan and its `/proc/<pid>/stat` read, and a churn-only tool under an idle parent reads `HUNG-TOOL` while the row's `steer=` points at the parent | Should-fix | OPEN |
| CTL-27 | `ctl-status.sh` lacks three generic sections the older controller-local copy had: the controller memory/swap/load/PSI line, the "worktrees with work" table (ahead of origin/main, dirty, or committed in the last 24 h) and a `--remote` one-call status of the newest remote-gate run | Nice-to-have | OPEN |
| CTL-150 | A remote-gate lane that FINISHES on the host is indistinguishable, locally, from a dead one: `result.json`/`lane.log`/`job.log` are written only by the client's `collect()` after ITS OWN follow loop returns, so a detached or killed controller leaves a frozen heartbeat and NO verdict while the host ran the lane to `exit=0` | Should-fix | OPEN 2026-12-22 |
| CTL-28 | `scripts/netcup/runner/remote-gate.py` hardcodes the controller's program directory as `DEFAULT_OUT`, so a direct run without `--out-dir` or `REMOTE_GATE_OUT` writes into an unversioned, controller-local path | Should-fix | OPEN |
| CTL-29 | `remote-gate.sh` repeats `hx.sh`'s guard-wrapping and quoting for its OOM-counter probe instead of calling one shared function, so a change to one can drift from the other | Should-fix | OPEN |
| CTL-30 | `scripts/netcup/runner/remote-gate-hosts.example.json` carries a controller-local home path (`run_gate_bins`) in a committed example, against the no-local-paths rule | Nice-to-have | FIXED 2026-11-18 |
| CTL-31 | `ctl-doctor.sh` reads `controller.local.env` line by line (a multi-line assignment reads as a stray line) and does not run the identity check | Nice-to-have | OPEN |
| CTL-32 | `ctl-state-backup.sh` has no restore helper, and keys/pins are outside the archive by design | Nice-to-have | OPEN |
| CTL-33 | The local gate slots are hardcoded to two (`CONTROLLER_GATE_LOCK`/`CONTROLLER_GATE2_LOCK`); the count should be configurable | Should-fix | DONE 2026-11-18 |
| CTL-37 | A run is ten loose files keyed by a caller name | Must-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-38 | Auto-continued Codex runs lose the final answer | Must-fix | FIXED 2026-11-24 (0c366bf2fa11743281cf4bbcddb0cc981ebba5d1; r1 follow-ups 93fe8963d, 2f52b9793) |
| CTL-39 | Routes in about nine places | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-40 | agctl package; bash frozen | Should-fix | REJECTED 2026-12-13 (the freeze was never in force; the package half is done — see `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md` section 2) |
| CTL-41 | ctl-clean treats the symptom | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-42 | Limit note on the launch path | Should-fix | PARTIAL 2026-11-24 (0c366bf2fa11743281cf4bbcddb0cc981ebba5d1; sol + wrapper wording fixed; limits-reader and OD ordering remain OPEN) |
| CTL-43 | Live ctx hook untracked, contradicts AG-HANDOVER-PRIORITY | Must-fix | FIXED-pending-wiring 2026-11-24 (P-plat-05: tracked `hooks/ctx-hooks.py`) |
| CTL-44 | HANDOFF is an append-only log | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-45 | Launcher twins | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-46 | Four readers of run records | Nice-to-have | OPEN 2026-11-24 (Opus design review) |
| CTL-47 | Credential loading differs per launcher | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-48 | remote-gate local worktree | Nice-to-have | OPEN 2026-11-24 (Opus design review) |
| CTL-49 | agctl DESIGN behind the operator | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-50 | Brief house rules | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-51 | Three tree-shipping transports | Nice-to-have | OPEN 2026-11-24 (Opus design review) |
| CTL-52 | Dev container is hostobs-only and admits one job host-wide | Must-fix | FIXED 2026-11-24 (P-plat-02: generic `scripts/controller/dev`) |
| CTL-53 | Worktree sprawl | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-54 | Backlogs and SPECs are append-only | Should-fix | OPEN 2026-11-24 (Opus design review) |
| CTL-55 | `test-pi-impl.sh` `check_live_snapshot` waits a fixed ~10 s of wall clock for the live sidecar, so the suite fails under host load | Should-fix | FIXED 2026-11-24 |
| CTL-56 | P-plat-04 r1 leftovers: locale oracle, interim-message fake, misplaced Pi mutant reference, Unicode continuation digits | Should-fix | OPEN 2026-11-24 |
| CTL-61 | P-plat-21 r1 leftovers: resume-helper prompt limits, test gaps, fail-open input check, live smoke before relying on clear-resume (B2-B13) | Should-fix | OPEN 2026-11-24 |
| CTL-57 | `gate-run.sh` local admission only queues on the slot locks; it starts a gate while the cockpit is at the memory-PSI stop signal | Must-fix | FIXED 2026-11-24 |
| CTL-58 | `push-image.sh` destroys the host's rollback image: `docker load` untags the old `<image:tag>` and no `:prev-*` tag is kept | Should-fix | OPEN 2026-11-24 |
| CTL-59 | P-plat-02 r2 leftovers (dev tool) | Nice-to-have | OPEN 2026-11-24 (Opus r2 review) |
| CTL-60 | P-plat-20 r1 leftovers: fourth-snapshot assertion, never-started sidecar reported as inconclusive, no-PSI host refused with 75, chain-run shows 75 as STOPPED-ON-FAIL | Should-fix | OPEN 2026-11-24 |
| CTL-62 | remote-gate admission holds the admit ticket while waiting, is not PSI-only, and lets an identical live launch through | Must-fix | OPEN 2026-11-24 |
| CTL-63 | `ctl-hygiene.sh` B1 is blind to 6 of the 21 tracked backlogs: `**State:** DONE` files and files without any status line read as all-open, and the `unparsed` report fires only at 0 entries | Nice-to-have | OPEN 2026-11-24 |
| CTL-64 | `ctl-hygiene.sh` reads the backlogs (B1) of the checkout that holds the script, the state of the main checkout: a lagging worktree reports stale B1 numbers next to fresh state numbers | Nice-to-have | OPEN 2026-11-24 |
| CTL-65 | The pi PID namespace guard's same-user-writable assets can be edited by an implementer, changing how later commands launch | Known limit | BY DESIGN 2026-11-27 (H2 ruling) |
| CTL-67 | P-plat-26d review follow-ups: guard test gaps, no live isolation coverage, a process-group kill in a test, a missing mutant file counting as killed | Nice-to-have | OPEN |
| CTL-68 | P-plat-35 review follow-ups: progress lines stop while the mutation queue drains; a missing runner mutant file counts as killed | Nice-to-have | OPEN |
| CTL-69 | Pi automatic compaction summaries grow without bound and omit older in-flight status | Medium | OPEN 2026-11-27 |
| CTL-79 | `pi-ctl-send.sh` has a check-then-use window after its symlink scan | Known limit | BY DESIGN 2026-11-28 (main ruling) |
| CTL-80 | `compact-resume.sh` can deliver `/compact` as pasted text and then send the resume prompt although no compaction ran | High | FIXED 2026-11-28 (P-plat-CTL80 r3) |
| CTL-81 | A fresh pi controller session saves the previous session's monitor-restart notice as its original goal | Medium | FIXED 2026-11-28 (P-plat-CTL80) |
| CTL-82 | An IDE selection chip in an empty Claude Code prompt row is read as typed input | Medium | OPEN 2026-11-28 (main smoke evidence) |
| CTL-85 | `controller.local.env` and launcher-specific route/environment precedence | Known limit | BY DESIGN 2026-11-28 (main decision) |
| CTL-86 | `start_job` prints `job-check.sh` with the requested Codex route, not the effective configured route | Medium | OPEN |
| CTL-87 | pi implementers got no yield block unless the controller pasted an untracked file, so a run auto-compacted instead of yielding | Medium | FIXED 2026-11-29 (P-plat-CTX item 1) |
| CTL-88 | A headless pi implementer cannot see its context size, so it spends tool calls reading `.live` or never yields | High | FIXED 2026-11-29 (extension); remainders in CTL-90 |
| CTL-89 | the yield block told the agent to read a `<run>.live` gauge file, and `pi-impl.sh` defaulted to `max` thinking, so implementers spent their output on reasoning | Medium | FIXED 2026-11-29 (P-plat-CTX item 2); its precedence sentence is false, see CTL-92 |
| CTL-90 | remainders of the pi context extension (CTL-88): preflight, docs ties, unused mutation targets | Low | OPEN 2026-11-29 |
| CTL-91 | remainders of the review of P-plat-CTX items 1+2 (L2, L3, L5, L7, L9, L10, L11) | Low | OPEN 2026-11-29 |
| CTL-92 | a caller's non-empty launch variable loses to `controller.local.env` (`set -a`, only two restored), so the stated precedence (caller, then local file, then `start_job` effort) is false for `PI_THINKING`, `E021_SOFT`/`E021_HARD` and `CONTROLLER_LOGS_DIR` | Medium | OPEN 2026-11-30 |
| CTL-93 | remainders of the 2026-11-30 Sonnet review of `59006efce..c9f459ae6` (L1-L7 and the "Beyond the questions" bullets) | Low | OPEN 2026-11-30 |
| CTL-94 | open Lows of the guidance review (L2, N2, N3, N4) and the unchanged 9e `return 1` guard | Low | OPEN 2026-11-30 |
| CTL-95 | a controller cannot steer, abort or compact a running pi implementer or reviewer (print mode has no input channel) | Medium | OPEN 2026-11-30 (RPC transport shipped; steer, abort, abort during compaction and compaction shown live 2026-12-01; a dialog and both commands in one inbox pass still unproven) |
| CTL-96 | pi runs: written command bans do not hold; a mechanical command guard is wanted (a guard was written but is PARKED, NOT MERGED; its further gaps are CTL-97) | High | OPEN 2026-12-01 (parked; no guard on main judges the command text) |
| CTL-98 | pi RPC run control: remaining gaps — the series review's L1, L2, L3, L7, L9, the unverified `LC_CTYPE` question and `job-check.sh`'s aborted settle, plus the R1-R5 follow-ups of the re-check at `6843db395`, the undocumented `finish` exit-1 rule and `ps` failing inside the implementer's PID namespace | Low | OPEN 2026-12-01 |
| CTL-102 | `codex-impl.sh` lacks the pi wrappers' implementer scaffolding: no E-021 yield block with the priming-brief path, no `--report`/`NO-REPORT`, no `.live` progress sidecar, no steering, and no prompt-rules append. Measured 2026-12-05 from the operator's switch to Codex-luna implementers: a luna fix run stopped after its first subtask with **no report and no `.prime.md`**, so the successor-priming discipline did not exist for it | High | OPEN 2026-12-05 |
| CTL-103 | `pi-review.sh` derives the reviewed diff from `merge-base HEAD origin/main`, which on a long-lived branch is the FORK POINT, not the series base: an L4 Secure Boot review was handed 46 commits and 23 files including L2's cloud-init/CIDATA work and then reported out-of-scope changes as a finding (the true series diff is 18 commits, 13 files, 0 CIDATA). Every review through this wrapper is silently widened or narrowed | High | OPEN 2026-12-05 |
| CTL-104 | `start_job` resolves the repository from the controller's LAUNCH cwd, so a controller launched with `PI_CTL_CWD` inside a git worktree treats that worktree as the repository and refuses every job with `ENOENT ... lstat '<worktree>/.worktrees'`; the whole dispatch path is dead for a sub-controller that legitimately sits in its own worktree, and no `cd` in a tool call can fix it | High | OPEN 2026-12-05 |
| CTL-105 | `resume-read.sh` has a fixed role list, so a project sub-controller role reads nothing after a compaction: the hook's own first command exits 2 with a usage line | Minor | FIXED 2026-12-05 |
| CTL-106 | an explicit-empty `PI_EXTRA_ARGS` was honoured but unscored: no mutant targeted `pi-impl.sh:275` and no test paired an empty caller value with a `controller.local.env` naming a flag | Minor | FIXED 2026-12-05 |
| CTL-107 | RETRACTED: `check_retry_streams_into_run` is not red. I "reproduced" it in a bwrap pid namespace where `$$`=2 while /proc is the host's, so `readlink /proc/$$/fd/1` cannot resolve for ANY code; the gate host runs the unmutated file and passes | -- | RETRACTED 2026-12-05 |
| CTL-108 | `PI_CTL_PIDNS` typo refusal was correct and tested but unscoreable: `test-pi-ctl.sh` derived the script path, so no mutant could be injected | Minor | FIXED 2026-12-05 |
| CTL-109 | the bwrap sandbox is still unconditional on the implementer path: `pi-impl.sh` loads `pi-pidns-extension.js` for every implementer run and refuses a launch whose wrapper probe fails, while the controller pane already defaults `PI_CTL_PIDNS=off`; every implementer's bash therefore runs sandboxed regardless of the configured value, and the pi-ctl monitor path uses the same wrapper | High | OPEN 2026-12-09 |
| CTL-110 | the wrapper's bare `umask 077` (`pi-pidns-bash-worker.sh:87`) protects last-mile-only status storage but applies to EVERY tool-shell command: all 1489 dirs and 9955 of 10366 files of a fresh worktree are 0700/0600 and not one is 0644, so a checkout copied by `docker build`/an image build lands `root 0600` and dies with `Permission denied` -- worked around twice already (`mdt-cockpit/Dockerfile:48 chmod -R a+rX`, `local_dev.py:205,216 chmod 0644`), and silent because it only bites after a COPY | Major | OPEN 2026-12-09 |
| CTL-112 | `controller-policy.toml` is a second config system: the parked `plat-27-policy` branch (`28542e26c`, 7 commits, suite FAIL at its head) adds `controller-policy.toml` + `policy.py` and wires every knob through it, competing with `.env.controller`, the estate's one committed source (and with the config sweep in flight). Decision: do not merge as a second source; salvage the bounded run-stream scans and the ctx-hooks session-naming fixes only | Medium | OPEN 2026-12-09 (decision recorded) |
| CTL-111 | the codex REVIEW path is blind, dead or mis-scaffolded by four separate defects: `review-prompt-rules.md` asserts a tool surface codex lacks (so an obedient review cannot read the files it must cite), `codex-review.sh:12` defaults `CODEX_HOME_REVIEW` to the dead `~/.codex` while overriding an exported `CODEX_HOME`, the same script never sets `CODEX_RUN_MODE=review` so the brief is scaffolded with implementer rules, and `AGENTS.md` (84,823 B) exceeds codex's 32,768 B prompt budget so every agent silently reads the first 38 % | High | OPEN 2026-12-09 (the budget defect, item 4, is FIXED by P-plat-34a 2026-12-10: every exec, manual resume and automatic continuation passes `-c project_doc_max_bytes=131072`, and the wrapper refuses to launch when the installed CLI does not name that key. Items 1-3 stay open) |
| CTL-120 | the route/account/model surface is not one decision: `start_job`'s enums cannot start the `openai-codex-*` routes that `pi-impl.sh`/`pi-review.sh` implement, `model-defaults.json` knows neither pi subscription account, and `codex:github2` records `gpt-6.2-sol` as unentitled although it answered (2026-12-13) | Medium | OPEN 2026-12-13 |
| CTL-121 | `cancel_wakeup` reports success and the wake-up still arrives: it deletes the persisted record even when the prompt was already injected into pi's queue, so "Wake-up … cancelled" is a promise the code cannot keep (measured three times in one hostobs session) | Minor | OPEN 2026-12-13 |
| CTL-127 | the forced-yield hook derives a role's own plan path from `CTX_ROLE`/`PI_CTL_NAME`, but `ctl new`'s Claude launch line exported neither, so a Claude project controller resolved to `main` and its permitted plan file stayed `<state>/../plan.yaml` (AGC-43) | Minor | FIXED 2026-12-16 (`6f187a4cc`) |
| CTL-128 | two netcup mutants are judged through a pytest NODE-ID selection with no `--cli-case-partial`, so cli-extended's CLI-case guard aborts collection (exit 4, "no tests ran") before the killing test executes; `expect_killed` accepts any non-zero status, so both are recorded KILLED by a collection error, not by the assertion | Medium | OPEN 2026-12-16 |
| CTL-129 | `test-hardening-tools.sh` leaks its backgrounded lock holders: when the fixture dir vanishes mid-block the script's `fail`→`exit` cannot run its EXIT trap while those jobs are alive, so they park forever in `wait_for_partner` on a deleted FIFO — a later test file then HANGS, reads as "the change broke the suite", and burns the run; three instances measured, one three days old | Medium | FIXED 2026-12-16 (`8fe2c13db`, on main) |
| CTL-130 | `ctl compact`'s multi-file apply is not crash-atomic: one claim file serializes plan-and-apply (A5), but a process killed between two `write_atomic` renames can leave the later element unwritten while the earlier one landed. Known limit, recorded rather than engineered away — a refusal changes zero bytes, which is the guarantee the review asked for | Minor | KNOWN LIMIT 2026-12-18 |
| CTL-171 | `ctl prime` SHIPS a guessed path: it always rendered `docs/design/<role>/`, which does not exist for seven of thirteen roles, and handed a successor a write path it cannot use | Major | FIXED 2026-12-23 (`6d30f68f9`, corrected `377b31d54`) |
| CTL-172 | `ctl-session.project_roles` adds a `RESERVED` exclusion set that `ctx-hooks.derived_project_roles` lacks, so the two role lists can disagree — the very drift its own docstring claims cannot happen. The two migration files the kit created (`migration-inventory.sh`, `ctl-session.py`) were also absent from the suite's shellcheck and AST-parse lists, so the lane linted neither; `migration-inventory.sh --json` was advertised as machine-readable but emits markdown | Minor | FIXED 2026-12-23 |
| CTL-173 | `ctl handoff --block-file` REFUSES a role that has no `HANDOFF.md`, and NO verb can create a first one, so a role whose HANDOFF is simply missing (the migration inventory lists `core`, `edge`, `hostobs`) cannot be given its first handover block by the only verb allowed to write one — the migration brief assumes it "will create it" and it does not | Major | FIXED 2026-12-23 (creation admitted ONLY for block #1 onto an absent file; #2+ and `--check` still refuse, symlink refused) |
| CTL-176 | the generic prime's **Persistence contract** table hard-coded `.controller-state/<role>/` for STATE/HANDOFF/DECISIONS, so for EVERY role with a registered session dir (assay, cmru, hostobs, rollback, main) the prime named files the reader never serves — the role directory is frozen history. Reported by the `hostobs` migration agent against the one role whose session dir holds all three | Minor | FIXED 2026-12-23 (template carries `{{PERSIST_BASE}}`, filled from `ctl-compact.compact_write_base`; suffix-asserting witness + control, mutant-proven) |
| CTL-177 | `test-suite-coverage.sh` scanned only `test-*.sh`, so a pytest file on disk with NO lane running it reported "0 unwired". Widening it to `.py` immediately found `test-ctl-handoff.py` — 13 passing tests, run by nothing | Minor | FIXED 2026-12-23 (witness scans both extensions, both files wired; 54 files accounted, 0 unwired) |
| CTL-175 | **NO verb could rewrite STATE in place** — `ctl state` is `prune` only (delete whole sections or leave a pointer) and `ctl compact` writes a whole new STATE but needs a live pane. So a controller could only delete sections or replace the entire file, never change a FACT, and stale authority lines in core/edge/platform/assay STATE could only be fixed by a role's next full compaction or an operator rewrite. The mechanism for selective rewrite + rotation + self-compaction is designed in `docs/design/controller-instrumentation/STATE-EDIT-AND-SELF-COMPACT.md` | Major | **PARTS 1-2 SHIPPED 2026-12-23** — `ctl state edit` (`f88ec52c5`/`0f95b16f5`) and `ctl state rotate` (`08a8fc8ec`); both proven in PRODUCTION on core, edge and platform by their own controllers (see CTL-178). REMAINING: self-compact-on-idle (item 3b) is now only the DECISION half — the verbs it needs all exist — because self-compact-**with-pane** shipped as `ctl compact --self` (CTL-181) |
| CTL-178 | **A `ctl state edit`/`rotate` plan id moved with the WALL CLOCK, so its own apply was refused.** The id hashed texts that embed `now_utc()` at minute resolution (edit: the archive header; rotate: the pointer line, the archive header AND the timestamped backup filename). Measured on a byte-identical file: edit `bb4475bd…`@23:33 then `200fede6…`@23:34, rotate `1d4ca853…` then `666e9013…`. A `--plan` at 09:00:59 and `--apply` at 09:01:00 therefore refused with "the STATE file or the plan inputs changed since --plan" when nothing had moved — and the archive's clock is an OUTPUT of the plan, not an input. Both repointing agents hit it in the field; the shipped witnesses only tested a GENUINELY concurrent write, so a green suite could not see it | Major | FIXED 2026-12-23 — the id binds a `PLAN_STAMP` placeholder and the apply renders the real stamp from ONE constructor per text; 2 witnesses per verb, all THREE rotate-stamped outputs covered, mutant-proven (re-binding the stamped text fails both id witnesses) |
| CTL-179 | **Nothing could STOP the cache-warmth watcher warming a session.** The operator's sequence is keepalive → idle-compact → STOP warming, because after a compaction the context is cheap and every further ping regrows what was trimmed. The watcher's abort marker could only be written BY the watcher and is anchor-scoped, so it stopped one ping, not the warming — step three had no mechanism | Major | FIXED 2026-12-23 (`d0761ff4e`) — `ctl hop-off` writes that marker at the CURRENT anchor (warming resumes by itself on the session's next turn; `--stop` resumes it at once). Python witnesses + an END-TO-END witness against `ctl-keepalive.sh`'s own source, both wired and mutant-proven |
| CTL-180 | **Two silent defects in `ctl hop-off`'s own first version**, both found only by the end-to-end witness: (a) **the anchor's UNIT** — the watcher stores an EPOCH INTEGER from `analyze`, and the verb wrote the ISO timestamp, so every marker was INERT: the receipt claimed warming had stopped while it continued. (b) **coverage was compared against the session ID** while the watcher compares the session's NAME — measured, they are different kinds of value (`2bd3b531-…` is the id of the session NAMED `vbpub-main-controller`), so a session the watcher warms every hour was refused | Major | FIXED 2026-12-23 (`d0761ff4e`) — the anchor is epoch via the watcher's own conversion, coverage asks the live session record's name. Mutant-proven both ways: re-ISO-ing the anchor fails the end-to-end witness; comparing the id fails six python ones. A STALE record is not coverage (25 of this estate's 27 records are stale) |
| CTL-181 | **Self-compaction had no gating verb, and the pane-less case had no honest answer.** The design's order is rotate → preflight → `/compact` → resume prompt, but nothing ran it: a controller hand-assembled four tool calls, and `--pane` was `required=True` at the argparse level, so a session with no `TMUX_PANE` got argparse's terse "the following arguments are required" — which says nothing about the fold it could still perform or the successor path it should use instead. Two adjacent hazards: the fold (pane-free) placed after the preflight would be cancelled by the very pane it does not need; and `ctl state rotate` hard-codes its archive to the sibling `STATE-archive.md`, so a `--self` run appending to a caller-named `--archive` would have split one run's history across two files while the live pointer line named only one of them | Major | FIXED 2026-12-24 — `ctl compact --self` (+ `--keep`/`--first`, `--pane` read from `TMUX_PANE`) runs the fold FIRST through rotate's own PLAN/APPLY pair, then gates the pane with its own exit 3 whose message names what LANDED and what was NOT written; `ctl state rotate --archive` threads the caller's archive through the fold. 7 new witnesses, all four claims mutant-proven (omitting `apply_id` — i.e. planning the fold and writing nothing while the receipt says it landed — is one of them) |
| CTL-174 | `ctl prime` FUSED every owned path onto one line: `{{OWNED_PATHS}}\n` marker ate the template's newline while substituting a string with none, rendering ``- `tls-edge/`- `.controller-state/edge/` `` — one broken path to any reader. Measured on 9 of 12 rendered primes; the occurrence-count witness could not see it | Major | FIXED 2026-12-23 (marker names no newline, each stated line carries its own; witness asserts line structure and is mutant-proven) |
| CTL-184 | **`test-ctx-hooks.sh` calls a helper `pass` that is DEFINED NOWHERE in the file** — the CTL-169 block's own success branch (`if <reader agrees>; then pass "…"`) prints `line 815: pass: command not found` on EVERY green run. The lane still exits 0 and still reports its own PASS line, because the failure is only in the *reporting* of one satisfied assertion: the `echo`-shaped helper is missing, the assertion ITSELF still runs and its `else` branch still calls the real `fail`. So the CTL-169 claim is genuinely checked AND genuinely untested in its reporting half — a witness that cannot say it passed | Minor | FIXED 2026-12-24 (`0944f29c8`) — one definition, `pass() { echo "ok: $*"; }`. Proven BOTH ways on a staged tree: green prints `ok: CTL-169: the reader serves the newest block too` with zero `command not found`; and with the READER regressed to its pre-CTL-169 last-line selection (hook left correct, so the FIRST assertion still passes) the arm now prints `FAIL: CTL-169: the reader did not serve ONLY the newest block` and the lane exits 1 — where before the fix that same regression printed `pass: command not found` and exited 0 |
| CTL-185 | **Nothing ever REMINDED a controller to stop warming after a compaction** — the design doc's last open answer. The operator's sequence is keepalive → idle-compact → stop warming, and all three verbs are shipped, but the third step was discoverable only by reading a skill. A hook may not run `ctl hop-off` (whether a session is finished or merely parked is a controller's call), so the reminder is the whole available answer | Minor | FIXED 2026-12-24 — the SessionStart hook prints it, gated on `source: "compact"` (the one event that makes a context cheap), and ASKS the verb (`--dry-run`, which writes nothing) for coverage instead of restating the watcher's NAME rule. A refusal is SILENCE (6 of 6 live panes are unwarmed, and this text is read on every resume), and a marker already at the anchor says "warming is already off" rather than proposing work already done — CTL-183's lie class, in the reminder. 4 witnesses, 4 mutants, each dying on its own arm (incl. dropping `--dry-run`, which makes the reminder WRITE) |
| CTL-190 | **`PROGRAM-*/PROGRAM.md` was served to EVERY role on every resume — its `## 1-3.` headings and its `§8` tail — and both slices are now RETIRED from the read.** `read_main` printed the `§8` tail (`section8_tail`); `read_topic` printed BOTH the `## 1-3.` heading lines and the `§8` tail. The file is ONE artifact of the single-controller era: `§1-7` (9.4 KB) is 2026-11-24 binding operator decisions, process rules and a `T0-T7` owners table, and `§8` (187.6 KB, 95%) is an append-only milestone log from 2026-11-24 to 2026-12-05 ending on an `AWAITING OPERATOR` cmru question nothing else holds. Its role was GONE (12 of 13 roles read their own `PRIME.md`); what remained was the harm — a `core`/`edge` controller was handed a 2026-11-24 world-view, topical owners and a pre-migration merge discipline, as its orientation. The operator's question on 2026-12-24 settled the design ("*what is role/need of the "PROGRAM" file when we have per-controller separate state files?*" → it has none). **The defect was in the READER, not the directory**, which is why the fix is independent of whether the directory can yet be deleted. FIXED 2026-12-24: both call sites and `section8_tail` removed, `CAP_HEADINGS`/`CAP_SECTION8` dropped from `.env.controller` AND from the mirror (`READ_SLICE_KEYS`/`MAIN_SLICES`/`TOPIC_SLICES` in `ctl-compact.py`), the hook's role rule and `AGENTS.md` no longer promise the slice, and the inventory reports "NOTHING". **ARITHMETIC CONSEQUENCE, measured:** the decided-topic declared sum fell 32,000 → 29,200, so the freed 2,800 B returned to the remaining slices and EVERY effective cap ROSE (STATE 12,250 → 13,424; plan/successor 1,312 → 1,438; block 3,500 → 3,835; prime 2,625 → 2,876; updates 1,050 → 1,150), while the plain-topic shape (25,200 against 28,000) is now scaled not at all. THREE test fixtures had to MOVE, not just their literals: a fixed 3,800 B block and a 12,500 B STATE used to sit OUTSIDE their cap and came to sit INSIDE it, silently disarming the arm they exist for — they are now derived from `authority_cap`. Witnesses: `resume-read-program-headings.sh` and `resume-read-program-section8.sh`, each dying on its OWN arm (verified: the headings mutant fails the topic arm, the section8 mutant fails main's arm; and the whole new test fails against the pre-CTL-190 reader at that arm) | Major | FIXED 2026-12-24 — the file itself is preserved, NOT deleted: `docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md` (198,830 B, `§8` region sha256 identical before/after). The DIRECTORY stays while `PRIME-rollback.md` is the only prime `rollback` has and `rollback` is LIVE (operator rule: LAST or never). Design record: `docs/design/controller-instrumentation/CONTROLLER-RESUME-READ-2026-12-24.md` |
| CTL-189 | **The handover block's END boundary is `^## ` — ANY level-2 heading — so a block that uses `## FIRST ACTION` / `## READ FIRST` as its own section dividers is served as its first few lines, silently.** `resume-read.sh:resume_block` (`:413`) computes `end` as the next `/^## /` line, but `## FIRST ACTION` and `## READ FIRST` are the two labels a handover is REQUIRED to carry (`controller-handover` skill; `ctx-hooks.py` parses them). MEASURED on `.controller-state/harness-audit/HANDOFF.md` #28: the reader served **295 B of a 4,308 B block** (lines 2-5, i.e. the `## FIRST ACTION` line is the terminator, so the FIRST ACTION body, `## READ FIRST`, the in-flight list and every rule were DROPPED) with **no WARN** — `emit` was never reached with an over-cap body. The same block under the intended boundary is 4,308 B. Only `harness-audit` has this shape today (1 of 9 handover files; the rest put no level-2 heading inside a block), so it is invisible estate-wide until a controller adopts the documented sub-heading style. The SAME predicate is copied in `ctx-hooks.py:read_order`, and there it is worse: `block = text[chosen.start():]` takes **NO END BOUND AT ALL**, so `lines` runs to EOF and `SECTION_RE` (`^(?:…|## )`) breaks the READ-FIRST scan at the bare `## FIRST ACTION` line anyway — MEASURED: on session start this pane was handed **no FIRST ACTION and no READ FIRST**, and fell back to the generic "read the newest block" text. Two consumers, one rule (the CTL-188 class). The correct terminator is the next `## RESUME HERE #N` heading **or** the next level-1 `# ` heading; the last level-2-only fix is wrong because `ciu`'s #13 is closed by the `# Sections above this line were rotated…` marker, which `^## ` truncates correctly only BY ACCIDENT today | Major | OPEN 2026-12-24 — found while checking this session's own handover against the reader, after two blocks had shipped with the defect. Fix: one shared `handover_block_end` predicate used by the reader and the hook, the inline labels recognised at level-2, and a witness per arm (level-2 divider kept AND `## RESUME HERE`/`# ` still terminating) — each must be shown to FAIL against the current `^## ` code. Mutant: revert the predicate to `^## ` |
| CTL-187 | **`CTL_SESSION_DIR`/`RESUME_SESSION_DIR` make `main` read ANOTHER role's `PRIME.md` as its own rules** — REGRESSION introduced by CTL-186 (`ebbfa4636`). `session_dir main` returns `CTL_SESSION_DIR` UNCONDITIONALLY, before the index, and the pi launchers export it on every pane. Before CTL-186 main's prime was immune (it went straight at the programme directory); now any pi pane running `resume-read.sh main` serves its OWN session dir's `PRIME.md` as main's rules. REPRODUCED: a `rollback`-shaped session dir holding `ROLLBACK-PRIME-IS-NOT-MAINS-RULES` is served by `resume-read.sh main` | Major | OPEN 2026-12-24 — filed by the independent review; main's PRIME must come from `main`'s OWN directory or a session dir REGISTERED FOR `main` in `sessions/index.tsv`, never from an exported `CTL_SESSION_DIR` that names a different role. Fix must keep the HANDOFF branch's existing behaviour intact or deliberately align it | Major | FIXED 2026-12-24 (`4e353ab23`) — `indexed_session_dir` trusts a session directory only when `sessions/index.tsv` registers it FOR that role; witness dies on its own arm and the regression is registered as lane mutant `resume-read-main-prime-exported-dir` so it cannot return silently. SUPERSEDED BY CTL-188, which removed the session-dir branch for primes entirely |
| CTL-188 | **The CTL-186 reporter resolves main's prime with a DIFFERENT predicate than the reader, so it can print the INVERSE of its warning** — `resume-read.sh:470-473` picks a session dir on `-e $main_sdir/PRIME.md` (existence, whether or not that dir has a `STATE.md`); `ctl-session.py:205-211` uses `base` from `compact_write_base`/`role_base`, which selects a session dir ONLY when it holds a `STATE.md`. REPRODUCED with a session dir holding `PRIME.md` and no `STATE.md`: the reader serves `<sessions>/s1/PRIME.md` while the reporter says `main/PRIME.md` is the own prime — i.e. a `main` is told it reads its own file when the reader serves a different one, and (with `main/PRIME.md` absent) told it reads a STALE SHARED prime when the reader in fact serves the session dir's own. Also: the reporter's `$PROGRAM` fallback GLOBS `PROGRAM-*/` and takes the sorted-FIRST, while the reader uses the CONFIGURED `RESUME_READ_PROGRAM`; and the two use three different file predicates (`-e`/`-r`/`is_file`), so a `chmod 000` or a directory at that path makes them disagree. Compounding it, `ctl prime main` writes `<root>/main/PRIME.md`, which the reader IGNORES when a session dir owns the prime — the report's own printed REMEDY cannot satisfy the reader | Major | FIXED 2026-12-24 (`2187acd27`) — ONE rule shared by reader and reporter: the role's OWN `<state>/<role>/PRIME.md`, else the CONFIGURED `$state/$PROGRAM/PRIME-<role>.md`, NEVER a session directory. The settling measurement OVERTURNED the session-dir branch itself: `read_topic` never serves a session directory's `PRIME.md` for any of the twelve project roles, so that branch was an embellishment in CTL-186 and the sole cause of both CTL-187 and CTL-188. The fallback is now located by CONFIGURATION, not by `sorted(glob)` (which takes the alphabetically-first dir, not the configured one). 4 witnesses (reader parity + reporter a/b/b2), each dying on its OWN mutant; dead `indexed_session_dir` removed |
| CTL-186 | **`main` could never read its own `PRIME.md`, and nothing reported it** — `read_main()` hardcoded `$PROGRAM/PRIME-main-controller.md` and had no local branch at all, so CTL-167's "a role's own PRIME.md WINS" applied to every PROJECT role except `main`. Measured: with BOTH `main/PRIME.md` and the shared file present, the shared one was served and the own one served 0 times. `ctl-session` compounded it — it labelled the PROGRAM file main's OWN prime and `if role != "main"` skipped it from the shared-prime warning, so main could not be TOLD it was reading a stale shared prime, which is the one warning that report exists to give. This mattered beyond main: retiring `PROGRAM-2026-11-24` BEGINS by rendering main's prime, and that render could not take effect until the reader looked at it | Major | FIXED 2026-12-24 (`ebbfa4636`) — the reader prefers the session dir's or `<state>/main/PRIME.md` with the programme file as the FALLBACK; the reporter resolves the same way and reports a stale shared prime for `main` too. 3 witnesses, 3 mutants each dying on its OWN witness. Two measurement mistakes filed with it: a `not_contains` of `'MARKER\n'` is green on the bug (`grep -qF` is literal), and the reporter's mutant must be a VARIANT DIRECTORY because `ctl-session.py` imports `ctl-compact.py` by path — a lone mutated file dies on `FileNotFoundError` BEFORE reaching any assertion |
| CTL-182 | **A fresh read-only review of the three shipped state verbs found 8 defects, one CRITICAL.** F1: `ctl state rotate` silently DELETED the STATE preamble (`section_spans` starts at the first `## `, so the title and the `Role:`/`Plan:` authority paragraph were in neither the kept set nor the archive — surviving only in the timestamped backup while the live pointer line claimed the archive held it; measured on edge's real 582 B preamble, and `--self` folds through this verb). F2: the append half re-rotated with no knowledge of `--keep` and archived the `--first` section. F3: the retry the no-pane refusal RECOMMENDS was refused at the fold. F4: post-fold refusals claimed "nothing was written" after three files landed. F5: the backup filename collided within one minute and destroyed the first's recovery copy. F6/F8 documented only (one `--update-preamble` per plan; two `--first` selectors yield `[2nd,1st]`). F7 is CTL-183 | Major | FIXED 2026-12-24 (`f3e83e6a3`) — preamble SURVIVES verbatim by default (`--drop-preamble` ARCHIVES it, no third option); `--self` appends with `rotate=False`; a keep-set that already is the whole file is a recorded `no_op` PLAN FACT, not a refusal; refusals are built from the `fold` object; backup names gain a counter. 5 new rotate witnesses + 3 compact ones, all four mutants die. **The lesson is filed with it: a witness whose FIXTURE lacks the defect's shape is green on the bug** |
| CTL-183 | **`ctl hop-off --stop --dry-run` reported `"removed": true` over a marker still on disk** (found as F7 of the CTL-182 review). The dry-run receipt reported the outcome of a run it did not perform — CTL-180a's lie class, one field over. The field could not be trusted by any caller: a controller deciding whether to run the real `--stop` read "already removed" from a call that wrote nothing | Minor | FIXED 2026-12-24 — `removed` names an act the call PERFORMED; `would_remove` carries the intention (`changed` keeps its write-arm meaning). Witnessed in BOTH arms (over a present marker: `removed: false`, `would_remove: true`, file intact; over an unmarked session: both false), plus a 6th end-to-end step against the watcher's own seams. Each arm's mutant dies on its OWN witness — a field that is always `true` is not a report |
| CTL-191 | **`ctl-keepalive.sh`'s ping cap never stops a session: the counter caps CONSECUTIVE pings but each ping's own reply becomes the next anchor, so `analyze()` restarts the count and the watcher pings the same pane forever.** Operator-observed on the `rollback` session (`bd4e7b45`): 20 `[keepalive] cache refresh only` prompts between 2026-12-23T19:50Z and 2026-12-24T12:22Z, at a 125,944-token context, AFTER the pane had reported "Goal achieved". MEASURED in the watcher's own log `/home/vscode/controller/logs/keepalive.log`: the sequence is `ping 1/3` → `2/3` → `3/3` and then `ping 3/3` **19 times in a row**, with `skip cap 3/3` appearing exactly ONCE ever (2026-12-05). Instrumented `analyze()` on the real 220,618,257 B transcript returns **n=2** while 19 pings exist in that episode, confirming the counter is an artifact of how far back the newest run of consecutive ping-records reaches — not an episode count. `KEEPALIVE_CTX_MAX` derives from `controller.force_tokens` = 300,000 (`context-policy.json:21`) via `controller_policy_threshold`, so the "context >= cap: compact instead" gate at line 227 cannot fire on a 125k controller either: the ONE mechanism that would have escalated to `ctl hop-off`'s idle-compact is at the FORCE threshold while the observed over-warming happens at 125k. Operator's rule, already recorded (2026-12-22): keepalive and idle-compaction are a SEQUENCE, not alternatives — "we can safely do keep-alive like 5 times and then do idle-compact … e.g. if context larger than 100k" | Major | **FIXED 2026-12-24 (`d8d114292`).** The root cause was measured, and it was neither candidate in the original note: the counter is correct and the CAP logic is correct, but `analyze()` read a FIXED 400,000 B tail, and on `bd4e7b45` each ping cycle grows the transcript ~144 KB — the third-newest ping sat **437,881 B from EOF**, so the walk saw exactly TWO pings and `n` pinned at 2. The window is now CAPACITY, not policy: it grows until the walk reaches a real prompt (which ends the streak BY POLICY), the start of file, or a 64 MB ceiling. Part two: the CTX gate now reads `controller.compact_at_tokens` (150k) instead of borrowing `force_tokens` (300k, the forced-yield line), so a 125k controller can trip it. Witnesses: `widecap` asserts `analyze()`'s n DIRECTLY (a scenario-level 'no calls' assertion goes vacuous the moment the anchor leaves the window — measured, my first three attempts at this arm all passed against the OLD code), plus `bigctx200k`/`underctx`. All three arms were proven to FAIL against the pre-fix code. |
| CTL-229 | **No skill or hook teaches `ctl compact --self`: a fresh controller session was told at 200k/250k to write a handover, but neither the `controller-handover` skill (only `--spec`) nor the hook reminder names the `--self` verb, so the operator had to dictate the recipe by hand.** Measured on session `bc079ddf` (pane %74, 2026-12-25): first self-compact failed out of the box (no receipt); the second worked only after the operator pasted the exact one-call form. `controller-handover` names `--spec` seven times and `--self` zero; `controller-onboarding` has one `--self` bullet; `ctx-hooks.py`'s 200k/250k advisory names `--spec` and not `--self`; `ctl compact --self` works end to end (19:02:02Z → 19:03:44Z receipt `%74.json`), so the gap is discoverability, not function. Proposed fix: the handover skill gets a self-compact section naming `--self --pane "$TMUX_PANE" --state-dir .controller-state/<role> --role <role> --keep 'marker-prefix:## <heading>' --spec -`, plus the rule that the helper waits for the `SessionStart(compact)` receipt and types the resume prompt; and the hook reminder names `--self` alongside `--spec` | Medium | OPEN 2026-12-25 -- measured on the live session that hit it |
| CTL-230 | DEC-011 scoped mutation: per-build runs judge only mutants on CHANGED files (baseline LOCAL main / worktree merge-base HEAD main); unselected print `SKIPPED (out of scope: <file>)` and are counted separately in SUMMARY; `[lanes.suite]` stays unscoped; `test-suite-coverage.sh` guard asserts every changed production file has a mutant | Major | MERGED 2026-12-25 (`40e26ce07` merge of `mutation-scope-20261225`; anchor retarget `5de896a82`) — CONTROLLER_MUTATION_SCOPE auto/paths/all, manifest `$root/mutation-manifest.tsv` (688 rows), runner `skipped=%s`, coverage guard + RED proofs, witnesses; suite on merged head f6f3997d9 PASS 669/669 killed=669 skipped=0 (2026-12-26T01:44:27Z, suite-f6f3997d9.log) |
| CTL-231 | Model ids literal in SCRIPTS are a defect class (operator rule): move gpt-6-luna/sol defaults in h-codex-job.sh:283,289 and h-pi-job.sh:1464 into config and read them; lib.sh:1187 historical ids stay | Medium | MERGED 2026-12-25 (`efc5081d0` merge of `ctl231-model-ids-20261225`, 3 commits): `.env.controller` gains CODEX_MODEL_LUNA/CODEX_MODEL_SOL/PI_SUB_MODEL; h-codex-job.sh + h-pi-job.sh read them with `${VAR:?}`; witnesses in test-wrappers.sh + test-pi-impl.sh; docs follow-up in CTL-235; suite on merged head f6f3997d9 PASS 669/669 |
| CTL-232 | `claude-window.sh` readiness probe false alarm: reports "did not show its prompt box within 30 s" for an opendesign pane that did come up ready | Minor | MERGED 2026-12-26 (`19ae76466` merge of `ctl232-window-readiness-20261226`, 3 commits `4609dee79` core fix + `a73e53c05` ASCII-space arm + `7bac3ad4c` comment): the probe now normalises the NBSP prompt row (`❯\xc2\xa0`) before the idle-row grep (glibc `[[:space:]]` does not match U+00A0 under any locale — the measured root cause of the false alarm), and the timeout message classifies the last captured frame: `Not logged in` branch unchanged; `esc to interrupt` → `still BUSY/STARTING` (with/without box shape); box shape → `shows its prompt box but NOT an idle one`; neither → the old `did not show its prompt box`. Readiness stays strict (idle empty row + no busy marker), exit 3, pane left open. Tests: test-claude-window.sh new cases 8–12 (busy, placeholder, delayed-box, no-box + logged-out regression, ASCII-space row; CW_NOT_LOGGED_IN/CW_BUSY/CW_BOX_TEXT/CW_DELAY_TICKS/CW_ASCII_SPACE) + two pre-existing SC1007 fixes; HOWTO §1 reworded; suite on merged head f6f3997d9 PASS 669/669 (test-claude-window.sh re-run on `19ae76466` PASS, shellcheck rc=0) |
| CTL-233 | DEC-018 DECISIONS.md front-matter WRITER missing: `render_decisions_front_matter(order="descending")` in ctl-compact.py has NO caller, no verb declares `decisions-order`, and live DECISIONS.md files carry no block (ciu, harness-audit, rustdesk, truenas, wp-aio, sessions/bc079ddf, sessions/bd4e7b45, sessions/vbpub-hostobs) — so the reader's decisions-order half is implemented but can never be declared | Major | MERGED 2026-12-26 (`3aef36203` merge of `decisions-fm-layout-20261226`, commit `2d874a3a3`): `ctl decisions declare --state-dir DIR --order ascending\|descending [--remove-front-matter]`; archive path keeps the block first bytes; witnesses test-ctl-decisions.py + test-resume-read.sh; migration DONE 2026-12-26 by the harness-audit controller: 8 main-root DECISIONS.md files declared (ciu, truenas, wp-aio, rollback bd4e7b45, harness-audit bc079ddf + role copy descending; hostobs vbpub-hostobs + rustdesk ascending), body bytes sha-verified, peer nginx-mariadb-cx session dir done by the peer; suite on merged head f6f3997d9 PASS 669/669 |
| CTL-234 | `state-layout` declaration gap: `ctl state edit --declare-order` emits `state-layout: log` even for blockless standing roles (core, rollback, wp-aio) — no `--declare-layout` verb; standing detection still outranks the declaration so both ends are served (advisory only) | Minor | MERGED 2026-12-26 (`3aef36203`): `ctl state edit --declare-layout log\|flat\|standing+log` (alone to correct an existing block; with --declare-order on a blockless file; same value = nothing-to-do refusal); witnesses test-ctl-state-edit.py; the 3 roles' layout correction DONE 2026-12-26 by the harness-audit controller: core, wp-aio and rollback session bd4e7b45 set `state-layout: standing+log` via `ctl state edit --declare-layout`; suite on merged head f6f3997d9 PASS 669/669 |
| CTL-235 | CTL-231 docs follow-up: `scripts/controller/docs/CONFIGURATION.md` key table + `scripts/controller/README.md` route/subscription rows still name gpt-6-luna/gpt-6-sol as script defaults; they should name the `.env.controller` keys (CODEX_MODEL_LUNA, CODEX_MODEL_SOL, PI_SUB_MODEL) | Minor | MERGED 2026-12-26 (`ce110dab8` merge of `ctl227-py-config-20261225`, 2 commits `e20e5ea88` docs + `833ceb36d`): CONFIGURATION.md key table lists CODEX_MODEL_LUNA/SOL + PI_SUB_MODEL with `${VAR:?}` refusal + precedence; README route table + subscription paragraph + AGENTS.md rows name the config keys (current value shown as such); CONFIGURATION.md migration table CODEX_ROUTE row no longer says `CTL_MODEL_JOB_OPENAI=gpt-6-luna`; same branch fixes the pre-existing CTL-227 `pi-ctl/core.mjs:2137 PYTHON python3` finding (literal `spawnSync("python3", ...)`), test-config-centralized now 0 findings; suite on merged head f6f3997d9 PASS 669/669 |
| CTL-236 | harness coupled to operational role: `ctl -H codex start` is the implementer `codex-tmux.sh` path; no Codex controller harness | Major | FIXED 2026-12-28 (U1 `5ca19563b`, merge `252abf5c0`; CTL-239 pane-exit hook follow-up `4fbea29a5`): `codex-window.sh` controller launcher, `ctl -H codex start` dispatch, witnesses + mutants; limits: no codex resume (use fresh `--prose-from`), no context-pressure notes/in-harness `/compact`, `agctl.harnesses.codex` stays capability-only |
| CTL-237 | `ctl -H claude start --new-window --prose-from <id> harness-audit` launches with composer `❯ harness-audit` only — the seed prose is dropped because `--prose-from` needs an explicit `--topic` | Major | FIXED 2026-12-28 (`1b08f23fd` merge of the CTL-237 follow-up): `--prose-from` without a topic refuses loudly (exit 2 naming `--topic`), a lone positional `<topic>` is the topic, never forwarded; witnesses in `test-claude-window.sh` (CTL-237 cases 14-15) |
| CTL-238 | provider/account/model/effort chosen by launcher defaults, not limit-aware: selector (`agctl select`, ctl-limits) is not wired into `ctl start`/`ctl job` (next-expiring fit for controller+worker, overrides allowed) | Medium | FIXED 2026-12-28 (slices 1,2,3,4a,4b,5; shas `57d0de69c`, `c7fa0a75f`, `049f5d545`, `2e88f8035`, `460d61046`, docs in the same series): `selection.defaults.toml` shipped policies; `agctl limits --from-shell` join; `scripts/controller/ctl-pick.py` + `ctl pick`; picker wired into `pi-ctl-launch.sh`/`claude-window.sh` (fresh controller starts) and `h-pi-job.sh`/`h-codex-job.sh`/`h-claude-job.sh` (fresh job/review launches via `lib.sh` `controller_pick_query`, caller-origin keys skip, `CTL_PICK=on|off`, static default fallback, resume never re-picks); docs DESIGN §16 + README/CONSUMERS/CONFIGURATION/controller README. NOTE: `review-sol` divergence RESOLVED 2026-12-29 (`a410f9f59`/merge `612037945`, operator ruling): both `routes.defaults.toml` and `.env.controller` state `gpt-6.2-sol`/`medium`; selector hints (`blocked_until`) not used in ranking (documented limit) |
| CTL-239 | exiting the harness leaves the tmux pane dead instead of returning to the previous shell (remain-on-exit only; no shell wrapper / respawn hook) | Medium | FIXED 2026-12-28 (`c92abc81a`, merged `259cb7979`): pane-scoped one-shot `pane-died` hook -> `@vbpub_harness_exited=1` + `respawn-pane -- $CTL_PANE_EXIT_SHELL`; waiters read the marker; S3 follow-up (`scripts/controller` branch `step0s3-ctl239-20261228`): resume-lib `check_pane` marker refusal + witnesses + docs. REMAINING: `codex-window.sh` (CTL-236 controller launcher) lacks the hook |
| CTL-241 | `ctl decisions archive <ID>` refuses fold-candidate entries (only retire-class rotates) and no verb folds a fold-candidate to rule + pointer; hand-editing DECISIONS.md is forbidden, so the reported fold-candidates cannot be acted on | Minor | FIXED 2026-12-29 (`236a1b66f`, merge `ea36f481d`): `ctl decisions fold <ID> --state-dir DIR --rule-file PATH` (or `-` stdin) shrinks ONE fold-candidate to the controller-supplied rule + a `Pointer: folded to DECISIONS-archive.md by ctl decisions at …` line, archiving the exact original entry text (archive first, then live); `classify()` gains the `folded` disposition; `report()` counts gain `folded`; two mutants wired. Controller ran it on the harness-audit session DECISIONS.md 2026-12-29: DEC-015/018/011/010/001 folded, 28,368 B → 23,682 B, counts folded 5 / keep 17 / fold-candidate 0 |
| CTL-242 | `test-mutation-runner.sh` is RED at HEAD: its scope fixtures (`main-branch`, `worktree-fixture`, `guard-fixture`, `guard-manifest-fixture`) copy only `scripts/controller` + `scripts/netcup/runner`, but `mutate-sources.py` now unconditionally copies `agctl/src` (`9d46e4f71` / merged `8a888f9b8`) -> `FAIL: auto scope staging failed` | Major | FIXED 2026-12-28 (Step 7G `bf95fb899`, merged `15c01b286`): fixtures mirror `agctl/src` via `copy_agctl_tree`; `test-mutation-runner.sh` PASS on merged tree |
| CTL-243 | `ctl compact --self` fold NO-OP path (`already_folded: true`, keep-set == live set) skips 7F's preamble pointer strip AND skips the append's pointer strip (`rotate=False` + over-cap `rotate and` gate), so a STATE stacked with pointer lines whose keep-set equals the live sections never recovers through `ctl compact --self`; the strip only runs on a real rotation | Minor | FIXED 2026-12-29 (`598a906e8`, merge `2882361cb`): the compact append strips BOTH pointer wordings unconditionally (shared `PREAMBLE_POINTER_RE` in `ctl-compact.py`, imported by `ctl-state-rotate.py`), a `rotate=False`/no-rotation append collapses a stacked preamble to the FIRST pointer verbatim, and a keep-everything fold with ≥2 pointer lines is no longer a no-op (collapses via backup-first rewrite, archive untouched, receipt `pointers_collapsed`); 4 red-first witnesses + 3 mutants |
| CTL-244 | `test-suite-coverage.sh` auto-scope guard has a `set -uo pipefail` SIGPIPE race: `printf '%s\n' "${manifest_sources[@]}" | grep -qxF -- "$normalized"` — `grep -q` exits on first match, `printf` gets SIGPIPE (141) and `pipefail` makes the pipeline non-zero, so a changed production file that DOES own a mutant is falsely reported `changed production file has no mutant` (reproduced 15/30 trials with the same 777-row manifest; also hit on `ctl-doctor.sh` once) | Minor | FIXED 2026-12-29 (here-strings replace the four `printf | grep -q` list checks in `tests/test-suite-coverage.sh`; structural witness in `tests/test-mutation-runner.sh`; measured 10/100 pipe false negatives vs 0/100 here-string) |
| CTL-245 | `scripts/controller` suite lane hits its 90m budget: the mutation phase grew past the 2026-11-24 calibration (expect_killed 152 -> 256 -> 262; lane 9 PASS 87m15s of 90m, lane 10 killed at 90m with 742/765 KILLED, 0 SURVIVED, 0 FAIL) | Medium | FIXED 2026-12-29 (`run-gate.toml` `[lanes.suite]` budget/stall_timeout 90m -> 150m; CHANGES entry) |
| CTL-197 | **`ctl prime --owns` renders a path that DOES NOT EXIST as an authoritative 'Where you act' line, so a rendered PRIME can tell a role it owns a directory that is not there.** MEASURED 2026-12-24: rendering `rollback`'s prime with `--owns rollback/` produced `- \`rollback/\`` as the role's FIRST owned path, and `ls -d rollback/` returns NO SUCH FILE -- the verb's OWN help promises it 'never invents paths it was not given' (CTL-171), and the check it does run is about PLACEHOLDERS, not about whether the path exists. The real cost: the role's migration agent measured that the rendered prime's Where-you-act list named a phantom directory plus its own state dir, and OMITTED every tree the role actually owns (`vm-lab/`, `scripts/debian-install-v2/`, `scripts/debian-rollback/`, `scripts/truenas/`), so the authority paragraph pointed a successor at nothing (fixed by re-rendering with the real paths; the RENDERER is still wrong). Two further renderer behaviours found in the same render: the template ALWAYS appends a `- \`.controller-state/<role>/\`` 'your own state; git-ignored' line, so passing that path as `--owns` as well yields it TWICE (measured: 5 occurrences of the path, one duplicated bullet); and a `--force` re-render SILENTLY REPLACES a prime that was already correct. Proposed contract: `--owns` REFUSES a path that is neither an existing directory nor explicitly `--allow-missing`, naming what it checked (absolute, relative to --repo-root, and relative to the state dir), and `--owns <state-own-path>` is de-duplicated against the template's automatic line | Major | OPEN 2026-12-24 -- found by the rollback migration agent, measured, the role's file now correct but the VERB unchanged |
| CTL-196 | **Harness parity is complete for the two CONTROLLER harnesses and DOES NOT extend to the implementer ones — recorded so it is not later mis-read as a gap.** MEASURED 2026-12-24: there are four launchers with harness semantics, and only two of them start a CONTROLLER. `pi-ctl-launch.sh` + `h-pi-controller.sh` and the claude path (SessionStart hook `ctx-hooks.py`) run a role and receive parity's four parts (first command, prose step, handover pointer, reality check — `85d51eb5a`, `aad6c8b8b`, `908d2574a`). `h-codex-job.sh` and `h-opencode-job.sh` launch an IMPLEMENTER or REVIEWER: they take a BRIEF file (`codex-impl.sh <worktree> <prompt-file> <run-name>`), append `implementer-prompt-rules.md` / `review-prompt-rules.md`, and have no role, no slices and no handover to hand over. `h-codex-job.sh` mentions a 'rule file' and a priming brief, which is the E-021 yield contract, NOT a controller role — and that is why a naive grep for `resume-read`/`PRIME` counts 0 in `h-opencode-job.sh` without any defect existing. The boundary rule: parity binds the harnesses that execute the CONTROLLER contract; an implementer's equivalent of parity is the brief + rule paragraph contract, which is a different seam | Info | BY DESIGN 2026-12-24 — measured during the parity work, recorded to stop a false finding |
| CTL-195 | **Every role's `PRIME.md` is OVER its read cap, and the cap is smaller than the template** that produces it, so a successor is always served a truncated prime. MEASURED 2026-12-24 across all rendered roles: ciu 3,808 B, core 3,859, assay 3,905, hostobs 3,960, platform 4,060, edge 3,772, truenas 3,769, harness-audit 4,016 — against `RESUME_READ_CAP_PRIME=3000` (`scripts/controller/.env.controller:382`), which `fit_caps` scales to **2,876** for any role that has a `DECISIONS.md`. Only `agctl` (2,598) fits, and only because it was never re-rendered. The SOURCE is `agctl/src/agctl/templates/controller-prime.md` at 4,020 B: a render CANNOT fit any cap it is served under, so this is not a role's untidiness — it is a template/cap arithmetic defect. What the truncation drops is the TAIL, which is the `## Persistence contract` table and the 'where your files live' paragraph: measured on ciu it begins at byte 2,866 of a 2,876 cap — TEN bytes of margin. If the template grows at all, every role silently loses the table that tells its successor which directory is authoritative (the CTL-176 class). The fix is a decision, not a trim: either the template shrinks to fit its declared cap (splitting the role-independent invariants into the cap and the per-role 'Where you act' into the plan), or the cap rises to the size of the generic prime and the total is re-budgeted. Do NOT 'fix' it by hand-trimming nine role files: the template would re-create them on the next render | Major | OPEN 2026-12-24 — measured on every rendered role during the migration |
| CTL-194 | **`ctl resume-prose` cannot serve 5 of the 13 roles: they have NO recorded session id, and two of the ids that WERE recovered from state are dead.** CTL-193 shipped the verb so a role's last-session prose arrives in one call, and the 2026-12-24 migration exercised it on every role: **8 of 8 refused**, which at first read as a verb defect. Three of those refusals WERE verb defects (fixed `d8d114292`: the header crashed when a render already fit the budget; a namespaced pi id matched no pattern; `sorted(hits)[0]` served the OLDEST). The rest are a STATE defect: `.controller-state/sessions/index.tsv` records only SIX roles (main, assay, hostobs, rollback, cmru, harness-audit), so `core`, `edge`, `platform`, `truenas`, `wp-aio`, `ciu` and `agctl` have no id to resolve — and MEASURED, no transcript in `~/.claude/projects/-workspaces-vbpub/` or `~/.pi/agent/sessions/` is named for any of them either (role-name grep: 0 hits; pi transcripts carry no role marker in content), so the id cannot be recovered by search. `core`'s own STATE.md carries `01a21ad9-5e4f-7532-8e24-31187b963af3`, which resolves to NO file anywhere: recording an id from prose would have been a fabricated attribution. This is the honest limit of the prose leg: a role whose session predates the index has NO last-session prose, and `ctl resume-prose` should therefore say so as a CLASS ("this role has no recorded id; prose unavailable, read STATE") rather than as `no session id recorded`, which reads like a fixable local omission. The forward fix is a recorded id at session start (a hook that writes `<role>\t<sessionId>` on SessionStart), not a retroactive guess | Minor | OPEN 2026-12-24 — measured across all 13 roles during the migration |
| CTL-192 | **A mutant can be STAGED but judged by NOTHING, and `test-suite-coverage.sh` does not look at mutants at all.** Found while fixing CTL-190's own unwired witnesses: suite31 passed `checks=669 killed=669` — the SAME count as suite30, which ran BEFORE CTL-190 — because CTL-190's two mutants were staged by `mutate-sources.py` and never scored by `test-mutations.sh`, which enumerates its resume-read mutants as an explicit `expect_killed` list. MEASURED: `mutate-sources.py` declares 22 mutants via `mutant()`, and the two dev-profile ones are judged by nothing — `dev-profile-image-regex` and `dev-profile-work-mount`, both in `dev_profile.py:2691-2692`, both staged under `<ROOT>/mutants/scripts/controller/`, no test or lane naming them. The same class was 8 instances older on the TEST side (`run-suite.sh:135`), which is why `test-suite-coverage.sh` exists for files; the mutant side has no equivalent. **The PROPERTY to assert is the WEAK one**: a mutant is accounted for iff its name appears ANYWHERE in `test-mutations.sh` (an `expect_killed`, a loop case list, or a hand-built inline reference). The strong property — parsing `expect_killed` against every emitter — yields 19 FALSE POSITIVES, because most mutants are scored through `for … in` case lists, so building a witness on it would itself be green over the wrong population (the CTL-186 lesion at one level up) | Major | OPEN 2026-12-24 — CTL-190's half is FIXED (`c833f947a`: both `resume-read-program-headings` and `resume-read-program-section8` are now `expect_killed`, each verified to die on its OWN arm — headings on the topic arm, section8 on main's — with the unmutated tree passing first). Still open: (a) decide for each of the two dev-profile mutants whether to wire it or DOCUMENT an exclusion with a reason, then (b) add the mutant-coverage section to `test-suite-coverage.sh` using the weak property, with the two dev-profile mutants as its own first assertion — a guard that ships with its list already empty is a guard that has never fired |

---

## CTL-01 — a reused run name silently consumes stale completion and report records

**Status:** SUPERSEDED by CTL-37 (2026-11-24). Was: OPEN (filed 2026-11-12); severity: major (a caller can report a completed or passing job while the new child is still running or has failed). `codex-impl.sh` now refuses a new run when `.done`, `.jsonl`, or `.err` exists unless `CONTROLLER_RUN_FORCE=1`; the remaining record-set and OpenCode gaps below are open.

**Problem.** The current Codex launcher checks only `.done`, `.jsonl`, and `.err` before a new run; other name-owned records such as `.last.txt`, `.wt`, `.route`, `.thread`, and auto-resume records are not part of that check. `opencode-impl.sh` has no collision preflight: it truncates the named `.jsonl` and `.err` files, then writes `.done` only after the child exits. A previous `<run>.done` therefore remains visible while the new OpenCode child runs, so `job-check.sh` can observe a stale `EXIT=0`, evaluate a stale report or gate log, and present a completed result for a job that has only just started. Brief/report paths can also be silently replaced or mixed across jobs. Two controller incidents observed the collision behavior with the run names `review-rg-selftest-fix` and `r2-jobs-fix`.

**Proposed minimal solution.** Use one run-name ownership preflight across Codex, OpenCode, review, resume, and scheduling launchers. For a new job, refuse if any name-owned record exists in the selected runs directory, including `.done`, event/error streams, final text, worktree binding, route, thread, brief/report identity, and auto-resume records; print the conflicting files before any overwrite or child start. Preserve an explicit force path (Codex currently uses `CONTROLLER_RUN_FORCE=1`) only for an intentional replacement, and make it reset the complete name-owned record set atomically while leaving unrelated runs and controller logs untouched. A deliberate same-thread resume uses the existing resume flow and must not acquire ownership through implicit name reuse. Bind resolved brief/report paths in run metadata and refuse a changed path unless forced.

**Where.** `scripts/controller/lib.sh` shared configuration; `scripts/controller/codex-impl.sh`; `scripts/controller/opencode-impl.sh`; `scripts/controller/codex-review.sh`; `scripts/controller/resume-usage-limited.sh` and `start-after.sh` where they invoke a launcher; `scripts/controller/job-check.sh` completion lookup; `scripts/controller/tests/test-wrappers.sh` and focused resume/job-check fake-root tests; `scripts/controller/README.md`, `docs/CONSUMERS.md`, and `docs/DESIGN-GUIDE.md`.

**Acceptance test idea.** Pre-seed a fake runs directory separately with each record type (`.done`, `.jsonl`, `.err`, `.last.txt`, `.wt`, `.route`, `.thread`, and auto-resume files) and assert every new-run launcher refuses before truncating a file or starting a fake child. A concurrent `job-check` while a fake child is running cannot see an old completion marker. The explicit force path replaces exactly the named run's full record set and records its previous identity. A same-thread resume retains its explicit session identity without being mistaken for a fresh name collision.

**Priority.** Major. The failure mode can falsely report success and undermine the controller's central completion-evidence guarantee.

**Close when.** Every launcher refuses the full pre-existing run-name record set by default, the explicit force path is atomic and name-scoped with prior identity disclosed, brief/report/worktree identity is bound for the run, and fake-root collision, force, resume, and concurrent job-check tests pass on a clean final commit with the user docs synchronized.

## CTL-02 — host queue status depends on state under CONTROLLER_HOME

**Status:** OPEN (filed 2026-11-13); documentation of the current state-location
contract and the remaining migration step.

**Dependency.** `scripts/controller/ctl-status.sh` reads per-host queue
markers from `$CONTROLLER_HOME/logs/host-sat-queue/`, the results ledger from
`$CONTROLLER_HOME/logs/host-sat-results.tsv`, and per-host pause flags from
`$CONTROLLER_HOME/host-sat-queue.disabled.*`. The shared configuration in
`scripts/controller/lib.sh` supports selecting another controller home, so
the status command works without the old program directory when those state
files are available under the configured home.

**Limitation.** Changing `CONTROLLER_HOME` does not migrate the queue logs,
markers or pause flags. If they are absent from the selected home,
`ctl-status.sh` cannot report the previous queue state. Preserve or recreate
the required state before retiring the current controller home.

**Close when.** The controller-home migration procedure names these files,
retains the needed status history and pause state, and a fake-root check
confirms `ctl-status.sh` reads them from an alternate configured home.

---

## CTL-03 — pi-impl.sh delivers the prompt as a single command-line argument

**Status:** OPEN (filed 2026-11-14); known limit of the pi route, not a defect in a
shipped guard.

**Limit.** `pi-impl.sh` reads the prompt file into one shell variable and passes
it as the last argv element of `pi -p --mode json ... -- <prompt>`. Linux caps a
single argv element at 131072 bytes (measured: a 100000-byte argument runs, a
200000-byte one fails with "Argument list too long", exec status 126), so a
prompt file above that size makes the wrapper record `OUTCOME=ERROR` without
starting pi. `pi --help` documents the form `pi [options] [--] [@files...]
[messages...]` and states that `--` treats the remaining arguments as
messages or files, so a prompt whose first characters are `@` may be read as a
file reference; this was read from the help text only, because a check needs a
model request and the kit rule is no token spend in review.

**Close when.** Either the wrapper refuses a prompt above a documented size
before launching, or it passes the brief through an `@file` argument that the
real pi accepts, and a fake-pi test covers a prompt beginning with `@` and one
larger than the limit. Re-measure the `@` behavior against the real pi in a
controller session with budget for one request.

---

## CTL-04 — the parallel-start test rarely fails when the account-state lock is removed

**Status:** OPEN (filed 2026-11-15); priority P2. Filed from the Open Design
account (`od-accounts`) review of the controller kit (merged).

**Problem.** `tests/test-wrappers.sh` starts 20 automatic DeepSeek launches
simultaneously and then asserts an even split of the recorded routes and an
intact account state. The wrapper mutation lane switches that block off for
speed (`CONTROLLER_TEST_PARALLEL_OD_STARTS=0` in `tests/test-mutations.sh`), and
no mutant depends on it. With the exclusive state lock replaced by a no-op, the
test failed in only 2 of 3 runs, so in its present form it is not a discriminator
for a lost lock. The lock is not unguarded: the `od-exclusive-state-flock`
mutant (`LOCK_EX` downgraded to `LOCK_SH`) is killed by `tests/test-hardening-tools.sh`,
which asserts that the exclusive lock operation is requested. That test checks
the call, not the serialization it provides, and no mutant removes the lock
entirely, so the race itself is covered only by the weak parallel-start test.

**Where.** `scripts/controller/tests/test-wrappers.sh` (the parallel-start block
and its `CONTROLLER_TEST_PARALLEL_OD_STARTS` gate);
`scripts/controller/tests/test-mutations.sh` (which sets the variable to `0`);
`scripts/controller/tests/mutate-sources.py` (the `od-exclusive-state-flock`
mutant that downgrades the lock).

**Wanted.** Make the race reliable rather than incidental: raise the number of
simultaneous starts, or add a test-only delay hook between the state read and
the state write so a no-op lock loses the split deterministically, and make at
least one mutant depend on the test (add a mutant that removes the lock
entirely and judge it against `test-wrappers.sh` with the parallel-start block
enabled, and the lane declares the runtime cost of that mode).

**Priority.** P2 — the only test of the account-state serialization race is
unreliable and outside the mutation lane; that state is the guard behind the
account-blocking and 402 accounting.

**Close when.** With the lock replaced by a no-op, a repeated campaign of the
parallel-start test fails every time; a mutant that removes the lock is killed
by that test inside the mutation lane; and the mutation lane and the test's own
comments state the start count, the enabled-in-mutation mode, and its runtime
cost.

---

## CTL-05 — the account state `threads` map grows without bound

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the `od-accounts`
review of the controller kit (merged).

**Problem.** The account state records one `threads` entry (thread id to account)
for every start or resume that supplies a thread id and never removes any. Nothing ages an entry,
and nothing drops one whose run evidence is gone, so the state file grows by one
entry per thread for the life of the runs directory and carries stale ids
indefinitely. Entries also carry no timestamp today, so an age rule cannot be
applied to the existing file as it stands.

**Where.** `scripts/controller/opendesign-accounts.py` (`fresh_state`,
`locked_state`, `save_state`, `record_start`, the `record-thread` and start
actions), and the same file's schema validation (`normalize_state`), which must
keep accepting a pruned state file.

**Wanted.** Prune entries older than a documented retention window or whose run
files (`.jsonl`, `.route`, `.thread`) are gone; record a timestamp with each
entry (or derive age from the named run's files) so the age rule has a source;
run the prune at a defined point (selection, save, or bootstrap) so it cannot be
skipped silently; and document the retention rule where the state format is
described.

**Priority.** P3 — slow state growth; no incorrect selection observed.

**Close when.** Retention is documented, the prune is implemented and covered by
fake-root tests (an old entry and a vanished-run entry are dropped, a live one
is kept), the schema still validates a pruned file, and no caller depends on a
pruned id for a resume that is still live.

---

## CTL-06 — `find-thread-account` falls back to scanning every run in the runs directory

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the `od-accounts`
review of the controller kit (merged).

**Problem.** The threads map is consulted first, but on a miss
`account_for_thread` globs every `*.route` file in the runs directory, reads the
matching `.thread` file and then reads the whole run stream to recover the
thread id. A resume therefore costs work proportional to the whole runs
directory whenever the map does not hold the id (for example after a state
reset or a prune), and large streams are parsed in full only to find one entry.
The map-first path is already correct; the fallback is what is unbounded.

**Where.** `scripts/controller/opendesign-accounts.py` (`account_for_thread`,
`thread_in_stream`, the `find-thread-account` action) and its callers
`scripts/controller/codex-impl.sh` and `scripts/controller/pi-impl.sh`, which run
it on every resume.

**Wanted.** Bound the fallback: use an index (the map, or a small thread-id index
derived from run metadata) as the primary lookup, and keep the directory scan as
a last resort. The scan already compares a run's `.thread` file before parsing
that run's stream; what is still unbounded is that the stream of every run whose
`.thread` file does not match is read in full (`Path.read_text`), so for example
make a first pass over all `.thread` files only, and parse streams only when
that pass finds nothing.

**Priority.** P3 — a cost and latency issue, not an incorrect answer.

**Close when.** The lookup answers from the map/index in the common case with a
test that asserts no run stream is read, the residual scan is bounded and
documented, and the multi-account ambiguity refusal still fires.

---

## CTL-07 — a catalog-guard refusal on the automatically picked account does not try the other account

**Status:** OPEN (filed 2026-11-15); priority P3. Product decision needed, see
`Wanted`. Filed from the `od-accounts` review of the controller kit (merged).

**Problem.** An automatic start picks an available account, then checks that
account's provider catalog and refuses (`exit 3`) when it cannot be read or
carries a non-null `tool_mode`. At that point the other account's catalog, which
may be healthy, is never considered, so an automatic start fails while a
correct automatic answer existed. Pinned routes must keep their current
behaviour and must not fail over: a pinned route names an account deliberately.

**Where.** `scripts/controller/opendesign-accounts.py` (`pick_available`,
`ensure_catalog_safe`, the automatic form of the `start` action) and
`scripts/controller/codex-impl.sh` where the selected account is used after the
call. The `start-pi` action performs no catalog check (pi owns its provider
catalog), and `start-resume` checks the catalog of a recorded account, so
neither is the case described here.

**Wanted.** Decide and implement one of two outcomes: (a) an automatic pick tries
the other available account when the first one's catalog is unsafe, printing one
log line that names the refusal and the account tried, and recording the account
actually started; or (b) keep the refusal as by design and document it, including
what an operator does next, so the behaviour is intentional rather than a
default nobody chose.

**Priority.** P3 — a lost automatic start in a rare catalog-corruption case.

**Close when.** The chosen behaviour is implemented, tests assert both
directions (automatic start fails over or refuses with the documented reason;
pinned start never fails over), and the user-facing documentation states which
case applies.

---

## CTL-08 — experiment harnesses overwrite their own logs

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the compaction-steering
(`ctx-steer`) research review of `docs/design/ctlstat` (merged).

**Problem.** The X1-X5 experiment runs kept one scratch subdirectory per experiment
and reused driver and agent log filenames within it, so later runs overwrote earlier raw logs (the
passive hook log of the basic run, the pi extension log and RPC outputs of the
earlier runs, and the driver console output with the SIGINT exit codes). Those
claims now rest on the author's run notes, and the experiment document had to
record what could not be re-read.

**Where.** `docs/design/ctlstat/EXPERIMENT-compaction-steering-2026-11.md`
(evidence retention section) and the experiment conventions it relies on; a
small runner helper or convention belongs beside the kit's other experiment
practice rather than in a single experiment note.

**Wanted.** One log directory per run, created by the runner and named by run
and experiment, with the driver output teed into it so console-only results
(exit codes, timing) are retained as files; state the convention in the
experiment template/brief so a future experiment inherits it, and keep a directory
per run instead of per experiment so a rerun cannot overwrite the previous
run.

**Priority.** P3 — evidence hygiene; the findings themselves were measured, but
their re-readability depends on notes.

**Close when.** The convention exists as a helper or documented runner rule,
a new experiment brief uses it, and an experiment rerun leaves the earlier run's
raw logs intact and re-readable.

---

## CTL-09 — the Codex compaction retest records no per-run compaction setting and reads no app-server compaction item

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the compaction-steering
(`ctx-steer`) research review of `docs/design/ctlstat` (merged).

**Problem.** For the Codex harness only the key name and `exec resume` were
established; the compaction event never fired under the tried settings, so its
shape is UNTESTED. Two gaps make a retest hard to compare: the exact compaction
setting used in each attempt was not recorded per run, and the compaction was
looked for only in the `exec --json` stream, although the binary carries a
`contextCompaction` thread item that the app-server exposes.

**Where.** `docs/design/ctlstat/EXPERIMENT-compaction-steering-2026-11.md`
(the X3/X4 sections and the open-items list).

**Wanted.** Retest with a task that really grows the context (tens of thousands
of tokens) and a threshold just below the measured per-request size; record, per
run, the exact compaction setting (key and value) and the harness version; read
the compaction item from the app-server (`contextCompaction` thread item) instead
of inferring it from the `exec --json` event stream; and write the observed
event shape into the document with one captured example.

**Priority.** P3 — an untested claim in a research document, not a shipped
behavior.

**Close when.** The retest records the setting and version per run, an app-server
compaction item is captured and its shape documented, and the document's
UNTESTED marker for that item is replaced by the measurement or by a
declared decision to stop pursuing it.

---

## CTL-10 — worker briefs do not state the measured harness environment limits

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the compaction-steering
(`ctx-steer`) research review (`docs/design/ctlstat`, merged); the worker-facing
rules bullet landed with this filing, the per-harness re-measurement is open.

**Problem.** Two limits cost worker runs in this devcontainer: a Codex worker
started with a read-only sandbox fails (its nested bubblewrap cannot mount
`/proc`), and the Claude Code Bash tool rejects a long foreground sleep such as
`sleep 40`. Both were rediscovered inside experiment runs because no worker-facing
document listed them; `BRIEF-TEMPLATE.md` section 6 sends a worker to `rules.md`,
and `rules.md` had no environment-limits bullet. These are harness properties,
not properties of the devcontainer as such: in the pi control-plane run of
2026-11-15 a shell-level bubblewrap probe succeeded and a foreground `sleep 40`
was accepted.

**Where.** `scripts/controller/rules.md` (worker-facing binding rules);
`scripts/controller/BRIEF-TEMPLATE.md` section 6 points at it and needs no list of
its own unless the dispatcher, not the worker, must see the limits first.

**Wanted.** State both limits in the worker-facing rules list, each qualified by
the harness it belongs to and the date it was measured, so a worker does not
spend a run rediscovering them; and treat the qualification as the contract —
re-measure per harness instead of generalising a limit to every agent that runs
here.

**Priority.** P3 — repeated avoidable token and time spend per worker run.

**Close when.** The worker-facing rules carry both limits with their harness and
measurement date, and a small per-harness probe (read-only Codex sandbox, Claude
Bash tool, pi Bash tool) records which limits still apply, so a stale limit is
dropped rather than carried forever.

## CTL-11 — a non-Claude controller's readback has no layout until NL-65

**Status:** OPEN (filed 2026-11-15); priority P3. Filed from the readback
layout work of `pi-readback-auto-20261115`, which is Claude Code only by
construction.

**Problem.** `nyxloom-harness extract --preset readback` now emits a three-part
layout (opt-in goal anchor, the newest user/assistant prose of the session, delta)
and ends with a `[readback marker: …]` line. The preset is `claude_only`: its
intent and agent-communication surface, and now its `--since marker` resolution
and goal discovery, are all Claude Code-specific. A controller running on
Codex, opencode or pi therefore falls back to
`extract --profile all --agent-comms full`, which emits no recent-prose tail
and no marker line. That fallback also cannot use `--goal-file` (the CLI
refuses the layout-specific goal option without the readback preset), so a
non-Claude controller must record the source marker itself and keep a spawned
session's goal prompt in its own state files.

`scripts/controller/hooks/ctx-hooks.py` inherits the same limit: its
`pre-compact` runs the preset, so it only produces a laid-out readback where a
Claude Code transcript exists. Its marker parsing degrades to "keep the
previous marker" when the extract emits none, which is honest but meaningless
on those harnesses.

**Where.** `nyxloom/src/nyxloom/session_extract/` (the `readback` preset,
`layout.py`, and each adapter's `--since` marker rule);
`nyxloom/docs/session-extract.md`; `scripts/controller/hooks/ctx-hooks.py`;
`docs/design/ctlstat/HARNESS-COMPACTION-CHECKLIST.md` (the rows that name the
fallback).

**Wanted.** Either extend the layout to the Codex, opencode and pi adapters
(NL-65 is the open entry for the weighting half of this), or make the fallback
explicit and mechanical: a documented profile that emits a marker line and a
prose tail without the Claude-only selection classes, so one recipe works on
every harness. Whichever is chosen, the checklist rows must stop describing a
capability that only one harness has.

**Priority.** P3 — the Claude Code controller is the only one currently running
this recipe; a second harness makes it P1.

**Close when.** A readback with a recent-prose tail and a `[readback marker: …]`
line exists for at least the Codex and opencode adapters (fixture-tested, with
the no-duplication property), or the checklist and the hook docs say plainly
which harnesses have no layout and name the substitute the controller uses
instead.

## CTL-12 — the remote-gate helper refreshes its cached copy through a shared `.new` name, and concurrent launches collide

**Status:** FIXED 2026-11-16 (code, test, mutants and the documents in one
change); priority P2. The controller-local helper (`codex/remote-gate.sh` in the
controller's program directory) is deliberately OUTSIDE the repository, so the
fix landed as the repository-side successor the entry asked for:
`scripts/netcup/runner/remote-gate-cache.sh` with
`scripts/netcup/runner/tests/test_remote_gate_cache.sh`. It stages under a
per-invocation name (`.remote-gate-<blob>.stage.<pid>.<rand>`), publishes by one
atomic `rename` to the content-addressed `remote-gate-<blob>.py`, verifies an
already published copy with `git hash-object` instead of trusting its name,
serialises the refresh with `flock` on `<cache-dir>/.refresh.lock` (bounded by
`REMOTE_GATE_CACHE_LOCK_WAIT`, default 60 s), and keeps three distinct refusals:
`could not refresh the cache` (exit 3), `the tool is absent from ref <ref>`
(exit 4), and an unresolvable ref (exit 5), each naming the ref, the tool path
and the cache directory. Success prints `cache=`, `ref=`, `commit=` and
`identity=blob:<id>` so a caller records the revision that actually ran. Mutants
`remote-gate-cache-inplace-publish`, `remote-gate-cache-name-only-validity`,
`remote-gate-cache-lock-ignored`, `remote-gate-cache-absent-as-refresh` and
`remote-gate-cache-identity-missing` are killed. Docs: `scripts/netcup/CHANGES.md`
[Unreleased], `DESIGN-GUIDE.md` ("Why a cached tool copy is content-addressed"),
`CONSUMERS.md` (a copyable call) and `runner/README.md`. The per-invocation
staging NAME is deliberately not mutated into a shared name: the serialised
refresh makes two stagers mutually exclusive inside one cache directory, so such
a mutant would be equivalent on observable behaviour; the unique name is still
required, and the left-over-staging check covers the property that matters (a
crashed invocation's file is never published by another one).

**Problem.** The helper runs the repository's
`scripts/netcup/runner/remote-gate.py` from a cached copy of `origin/main`,
which it refreshes by writing `<cache>.new` and `mv`-ing it into place. The
`.new` name is shared, not per-invocation, so two launches that start in the
same second race on it: the observed instance was three calls started together,
of which one failed with `mv: cannot move ... remote-gate-main.py.new` and
another with `cannot read remote-gate.py from origin/main`, both exiting 3
before anything was sent to the host (so no host time was lost, but the batch
lost two lanes). A stagger of a few seconds avoids it, which is exactly the
unsafe state: the fix is a human remembering a timing rule nobody documented.

The failure shape is the interesting part. The helper's contract is "run the
current origin/main tool"; the race publishes a cache write failure AS a
"cannot read the tool from origin/main" refusal, so a reader cannot tell a
concurrent refresh from a genuinely missing file. Two invocations disagree
about what they are running, and nothing in the run record names which copy
was used.

**Why this belongs in this repository.** The requirement is that the
capability the helper provides (resolve a ref, take a slot, write a run log and
a commit binding, run the repository tool, collect evidence) is owned by
code inside the repository, where it can be tested and reviewed. The `.new`
race is one symptom of a tool that exists only as a controller-local script.

**What a repository-side successor needs.** (a) A per-invocation unique temp
name plus an atomic rename, so two starts never share a staging file. (b) A
lock (or a per-process staging directory) around the cache refresh itself, so
one invocation's refresh cannot invalidate another's in-flight read. (c) A
distinct refusal for "could not refresh the cache" versus "the tool is absent
from the resolved ref", each naming the ref it tried. (d) The refreshed copy's
identity (resolved commit of the tool file) recorded in the run's own evidence,
so a reader knows which revision ran.

**Where.** No file in this repository today. The successor belongs beside the
runner tooling this repository already owns
(`scripts/netcup/runner/`), with its tests in `scripts/netcup/tests/`; this
entry is the requirement, and it should be closed by that successor plus a test
that starts several refreshes concurrently.

**Acceptance test idea.** N concurrent starts against one cache, each with a
different staging name, all complete and all report the same resolved tool
identity; a deliberately held staging file makes one invocation wait or refuse
BY NAME (refresh failure, not absence); a missing tool at the resolved ref
produces the other refusal. No invocation ever moves another's staging file.

**Priority.** P2 — it costs whole lane launches per batch and the workaround is
undocumented timing.

**Close when.** A repository-owned helper (or an unambiguous documented
successor) provides the same capability with unique staging, a serialised
refresh, two distinct refusals, and the refreshed tool's identity in the run
evidence, and a concurrency test covers it.

## CTL-13 — `stop` with a tool call and no text classifies `SUCCESS`, against the wrapper's own documented contract

**Status:** FIXED 2026-11-16 (code, fixture, test, mutants and the four
documents in one change); severity Minor. The classifier now decides
`TOOL-CALL-NO-TEXT` before either the `EMPTY-COMPLETION` branch or the
`SUCCESS` fall-through; fixture `tests/fixtures/pi-stop-tool-call-no-text.jsonl`;
test `check_outcome_tool_call_no_text` (`tests/test-pi-impl.sh`, focus
`outcome-tool-call`); mutant `pi-tool-call-no-text-success` (killed); docs
`pi-impl.sh` header, `README.md`, `docs/DESIGN-GUIDE.md`,
`docs/CONSUMERS.md`, `docs/design/ctlstat/REQUIREMENTS.md` §15.1 item 5.
The alternative in the entry (declaring a tool call to be completion evidence)
was not taken: the guard's own message claims the run said what it did, and a
truncated or resumed turn that ends on a call is exactly the shape a caller
must not read as done. Found by the independent
review of the overwatch package (`pi-overwatch-REVIEW.md`, finding F7: "not
fixed, noted") and re-verified against the merged code.

**Problem.** The wrapper's contract, stated in `pi-impl.sh`'s own header, the
`docs/DESIGN-GUIDE.md` classification section and the `.done` vocabulary, is
that `SUCCESS` requires the final assistant message to carry text. The decision
order in `classify_run()` gets there differently: it checks
`has_text != 1 && has_tool_call != 1` for `EMPTY-COMPLETION` and then falls
through to `SUCCESS`, so a final message with `stopReason: stop`, a tool call
and NO text is certified successful. That is the same false-certification class
the package exists to remove (a status word asserting a stronger thing than it
checked), just one branch further down.

The measured risk is low for the pi harness as it runs today: real pi streams
emit `toolUse`/`toolCall` parts for tool-calling turns and the review's edge
matrix never produced that shape from real data. That is why the review fixed
nothing and noted it. It is still a defect of the *check*: the guard's message
("SUCCESS means the run said what it did") is stronger than its comparison
("the run either said something or called a tool").

**Minimal solution.** Decide the contract explicitly rather than by fall-through:
either tighten the classifier so a final message with no text can never be
`SUCCESS` (adding a distinct word, because `EMPTY-COMPLETION` is defined as
"no text AND no tool call" and the auto-continue is bound to that class), or
state in the header/guides that a tool call counts as completion evidence and
make the check assert it. Tightening is preferred: a resumed or truncated turn
that ends on a tool call is exactly the shape a caller must not read as done.
A new word must keep the `EXIT=<n> OUTCOME=<word>` first line and must be
additive (every consumer matching `EXIT=0` keeps working), and the harness
documentation for any new class belongs in the same change.

**Where.** `scripts/controller/pi-impl.sh` (`classify_run`, and the header
vocabulary), `scripts/controller/tests/test-pi-impl.sh` (a focused case and one
hand mutant), `scripts/controller/tests/fixtures/` (a new fixture shaped like a
real stream: `message_end` with `content: [{type: toolCall}]`, `stopReason:
stop`), and `scripts/controller/docs/DESIGN-GUIDE.md` plus
`docs/design/ctlstat/REQUIREMENTS.md` §15's closed anomaly vocabulary if the
word set changes.

**Acceptance test idea.** A fixture whose last assistant message holds one
`toolCall` part, no text, `stopReason: stop`, a settled stream and a clean
worktree produces the tightened outcome, and a mutant that reintroduces
`has_tool_call` into the success path makes the focused case fail. A real-text
`SUCCESS` case and the `EMPTY-COMPLETION` case stay green, and the `.done`
first line keeps its shape.

**Priority.** Minor — not reproducible from real pi streams today, but it is a
silent false-positive path in the one function whose job is to prevent those.

**Close when.** The classifier's behaviour and the documented contract agree
(one of them changed with a test that goes red on the old behaviour), the new
or clarified rule has a focused case and a killing mutant, and the vocabulary
documentation is in sync.

## CTL-14 — two wrappers can run the same run name at once and silently share its records

**Status:** FIXED 2026-11-16, extended 2026-11-17 in review round 1 (the Codex
child inherited the lock; see below). Severity Should-fix. Implemented as `lib.sh` `controller_run_claim`/`controller_run_release`/
`controller_close_ownership_fds`/`controller_run_retire_records` plus the claim,
trap and forced-retire path in `pi-impl.sh`; tests `two-wrappers-one-run`,
`ownership-force` and `ownership-release` in `tests/test-pi-impl.sh`; mutants
`pi-run-name-claim`, `pi-run-name-child-close`, `pi-run-name-live-owner-bypass`,
`pi-run-name-retire-deletes`; docs `README.md`, `docs/DESIGN-GUIDE.md`,
`docs/CONSUMERS.md`. Both launch paths close the ownership descriptor before every
exec (`pi-impl.sh` since the first change, `codex-impl.sh` including its
resume/new/autoresume paths since review round 1). The remaining launcher path of
CTL-01 still owes the same guard (OpenCode), tracked there. Found by the same
review (`pi-overwatch-REVIEW.md`, finding F8: "no cross-invocation guard"), and
re-verified: `pi-impl.sh` takes no lock on the run name.

**Problem.** Everything a run owns is keyed by its NAME: `<run>.done`,
`<run>.events`, `<run>.jsonl`, `<run>.err`, `<run>.last.txt`, `<run>.thread`,
`<run>.live`, and the retry counter, which lives in the invocation itself. Two
wrappers started for the same run name — a manual relaunch while a background
launch is still alive, or two schedulers racing — therefore interleave on the
same files with no error: the second truncates `.events` (`: > "$out/$name.events"`
on a new run), both append to the same stream, the pid in `.live` is whichever
wrote last, and each writes its own `.done`. A reader (`.done` or
`job-status.sh`) then sees a completion from one invocation while the other is
still working, which is precisely the "stale completion read as the new job's
result" class the backlog already tracks across launchers (CTL-01) — here for
pi, and with the additional hazard that the account bookkeeping (`block-run`)
is also name-scoped.

The review's own assessment is that this is a pre-existing property of the
launcher, bounded per invocation, and that a pid-file lock is "a separate
package". This entry is that package's requirement.

**Minimal solution.** One ownership guard, in the shared library so every pi
launcher path (new run, `resume`, auto-continue) gets it: take an exclusive
lock keyed on the run name (the kit's `gate-run.sh`/queue already use `flock`
and `O_NOFOLLOW`-style discipline; `lib.sh` is where a reusable helper
belongs), write the owning pid + start-time into the lock's own record, and
refuse a second invocation BY NAME, naming the live owner and the supported
ways forward (wait, a different run name, or an explicit force that first
retires the previous owner's records). A dead owner's lock must be recoverable
(the same recycled-pid/start-time conjunction the review asked for in the
other direction), and the guard must not strand a lock when the wrapper exits
by `TERM`/`KILL` or on an error path. `resume` of the SAME session keeps
working: it is a different invocation of an owned run, so it takes the same
lock rather than a second dimension.

**Where.** `scripts/controller/lib.sh` (shared lock helper),
`scripts/controller/pi-impl.sh` (acquire before anything writes, release on
every exit path including the trap), `scripts/controller/tests/test-pi-impl.sh`
(a two-invocation case), and `scripts/controller/README.md` /
`docs/CONSUMERS.md` for the refusal's wording and the force path.

**What landed (2026-11-16).** The lock is `<runs-dir>/<name>.lock`, an
exclusive kernel `flock`, and the lock file itself is the owner record
(`pid=`, `started_epoch=`, `started_utc=`, `pid_start_ticks=`, `boot_id=`),
so a reader can name a dead owner as well as a live one (CTL-19 consumes it).
The wrapper claims before it writes any name-owned record; the trap releases
on success, on an error path and on SIGTERM, and SIGKILL is covered by the
kernel because the agent and the sidecar close their inherited copy of the
descriptor (`controller_close_ownership_fds`). `CONTROLLER_RUN_FORCE=1` is
refused while an owner is alive; for a dead owner it RETIRES the whole record
set into `retired/<run>/<utc-stamp>/` with the previous owner written into
`PREVIOUS-OWNER.txt`. The new-run evidence preflight now covers the full
record set (`done`, `jsonl`, `err`, `events`, `live`, `last.txt`, `wt`,
`route`, `thread`, `autoresume.log`).

**Acceptance test idea.** A first fake run holds the lock; a second invocation
with the same name refuses with exit 2 before truncating anything, naming the
owner and the run's records; a different run name proceeds concurrently; killing
the first wrapper (-TERM and -KILL cases) leaves the run name usable again;
`resume` of the same session while the same run is live refuses rather than
interleaves. Mutants: removing the acquire, acquiring after the `.events`
truncate, and dropping the release on the error path are each killed.

**Priority.** Should-fix — the failure mode reports a completion that belongs to
another process, and the estate's rule about narrowed checks applies: a
completion check that reads a name-shared file certifies one job with another
job's evidence.

**Close when.** Two invocations of one run name can never interleave (each
refusal names the owner), every exit path releases the lock, a dead owner is
recoverable safely, and the two-invocation, resume and kill cases pass with
killing mutants.

## CTL-15 — `.live` reports `latest_total_tokens: 0` for the long runs it exists to describe

**Status:** FIXED 2026-11-16 (code, fixtures, tests, mutants and the documents
in one change); severity Should-fix. Evidence framing below corrected in review
round 1 the same day. The zero was OBSERVED in live `job-status`
output during the 2026-11-16 controller work: a run at 568 assistant turns and
619 tool calls published `"latest_total_tokens": 0`, while a neighbouring run of
the same day published `258492`. No capture of that stream was kept, so the
observing run cannot be re-read — which is itself part of the fix asked for
below.

**Problem.** `pi-live.py`'s incremental reader keeps the LAST integer
`usage.totalTokens` it saw, from either shape, with no test on whether that
value is a measurement or a placeholder (`pi-live.py:110-116`: `message_end`
usage and `message_update` usage both assign `self.total_tokens`
unconditionally). So any event that reports `0` overwrites the real context
figure, and the sidecar then publishes `0` for a run that is large.

**What the repository's own fixtures do and do not show.** They do not show the
placeholder premise. `tests/fixtures/pi-usage-only.jsonl` and
`pi-empty-usage.jsonl` both carry a `message_update` whose
`assistantMessageEvent.type` is `thinking_delta` and whose
`usage.totalTokens` is **101** — a streaming delta with a NON-ZERO total, which
is the opposite of "every delta event reports 0". What the fixtures DO show is
that the unconditional assignment accepts a `0` wherever it appears:
`pi-402.jsonl`, `pi-402-unknown.jsonl` and `pi-error-other.jsonl` each carry a
`message_end` with `totalTokens: 0`, and `pi-live.py` would publish that 0 as the
latest figure (the existing checks assert exactly that behaviour for the delta
fixtures: `check_live_usage_trend` requires `latest_total_tokens == 129` from
`pi-empty-usage.jsonl`, and the `live-usage-trend` case requires `101` from
`pi-usage-only.jsonl` — both figures come from a `thinking_delta`).

So two statements are separable and only the first is established: (a) the code
publishes whatever integer arrived last, including a 0 that means "not
measured" [code-verified above]; (b) STREAMING deltas in particular always carry
0 [NOT established by any captured stream, and contradicted by the two fixtures
that carry 101 on a delta]. Statement (b) was asserted in the first version of
this entry as fact; it is now a hypothesis to be measured, not a premise to fix
against.

**Consequence, established either way.** A status line that looks measured and
is wrong: the value is not `null` (which the design says an unreadable fact must
be), it is a false 0, which reads as "the context is empty" on a run that may be
at 200k. The token figure is also the input to the restart-vs-continue decision
the ctlstat requirements call for (`docs/design/ctlstat/REQUIREMENTS.md` §15
items 4 and 6), so a 0 there is worse than an absent value.

**Minimal solution.** Do not accept a usage record that is structurally a
placeholder as the latest measurement: keep the last NON-ZERO reading (or
distinguish "reported 0" from "reported" and prefer the last completion event's
usage), and keep `null` for "never read one" so the distinction the design
requires survives. Because 0 is also a legitimate value for a fresh stream
before the model reports anything, the rule must be stated. The safest
mechanism-independent form is the second one — carry BOTH the last non-zero
figure and a "last report was 0" fact — because it does not depend on the
placeholder hypothesis above being true; a rule keyed on the event's own
`assistantMessageEvent.type` is only justified once a captured stream shows that
only placeholder deltas report 0. Record the chosen semantics in the
`pi-live.py` docstring, `docs/DESIGN-GUIDE.md`'s liveness section, and
`job-status.sh`'s header.

**Where.** `scripts/controller/pi-live.py` (`Snapshot.consume` and `payload`),
`scripts/controller/job-status.sh` (the printed field's label if the semantics
become two facts), `scripts/controller/tests/fixtures/` (a fixture capturing
which events report 0, built from a real long run — plus, if the capture
differs from it, a synthetic case where a real completion is followed by
zero-valued reports), `scripts/controller/tests/test-pi-impl.sh` (the focused
case plus a mutant), `scripts/controller/tests/fixtures/README.md` (the captured
stream's shape), and the three documents named above.

**Acceptance test idea.** TWO things must be asserted, one of each kind.
Behaviour: a fixture where a real completion with a non-zero `totalTokens` is
followed by events reporting `0` must publish the non-zero figure (or publish
both facts, with the zero labelled as a zero report), never a bare 0 that reads
as the context size; a stream with NO usage publishes `null`, not 0; a stream
whose only usage is a genuine 0 states that. A mutant that keeps the last usage
record unconditionally must fail the first case. Evidence: the rule about WHICH
events report 0 must be established from a captured stream, so the acceptance
work includes capturing a sanitized fixture from a real long pi run (the shape
that produced the observed 0) and recording in the fixture README whether a
delta carries 0 or a real total — because the two delta fixtures already in the
repository carry 101 and 129, which is why the placeholder hypothesis is not
assumed here.

**Priority.** Should-fix — a wrong number in the only live read of a run, on the
runs the tool was built for.

**Close when.** A captured, sanitized real stream establishes which events report
0 and which carry a real total (its shape recorded in the fixtures README, since
the two delta fixtures already in the repository carry 101 and 129); the sidecar
distinguishes "no usage read yet" (`null`), "a report arrived saying 0", and a
real total, and never publishes a placeholder 0 as a context figure; the focused
cases and the mutant behave as described; and the three documents state the
semantics.

## CTL-16 — `since-commit` shows the branch's last-commit age with no qualification, so before the run's first commit it reports somebody else's commit

**Status:** FIXED 2026-11-16 (code, tests, mutants and the documents in one
change); severity Minor. The first version of this entry was rewritten in review
round 1 because it claimed the payload cannot tell whether the run committed,
which is false. Observed in live `job-status` output on 2026-11-16
(several runs printed a `since-commit=…s` figure immediately after starting) and
re-verified against `scripts/controller/pi-live.py` and
`scripts/controller/job-status.sh` on origin/main.

**Problem.** `job-status.sh` prints `since-commit={age}s` from
`payload["last_commit_epoch"]` (`job-status.sh:125`), and `pi-live.py` fills that
field from `git log -1 --format=%ct HEAD` (`pi-live.py:141,167`). For a run
started on an existing branch — the normal case, where the worktree is created
from `main` and its tip IS the base commit — the value is the BASE commit's age,
possibly days or weeks, from the very first tick. It is not an arithmetic error
(the field is recomputed every tick, so a commit the run makes does move it); it
is a fact without provenance: nothing in the row, and nothing in the field name,
says whose commit that age belongs to, so a reader asks "how long since this run
last committed" and is answered about somebody else's commit — and cannot
tell "this run has not committed yet" from "this run committed long ago".

**What the payload already has, and why that makes the fix cheap.**
`pi-live.py` publishes `commits_ahead` (`rev-list --count <base>..HEAD`,)
(`pi-live.py:137,163`) and `job-status.sh` prints it as `ahead=` on the SAME
line as `since-commit=` (`job-status.sh:123,125`). So the qualifier the reader
needs is already present one field away: `ahead=0` means the run has no commit
of its own and the age describes the base commit. The first version of this
entry asserted that the information "did this run commit at all" was not in
the payload; that was wrong (and the `commits_ahead` field is the correction).

**Minimal solution.** Qualify or suppress the figure, using the fact already
published: when `commits_ahead` is 0, print `since-commit=no-commits-yet`
instead of an age (or, if the reader needs a duration, print the age since the RUN
started, with its own label and source), and print the commit age only when
`commits_ahead` is a positive count — at which point the age really is this
run's last commit. Keep the `ahead=` field as authority for the distinction and
make `since-commit` cite it in the row (for example `since-commit=…s(ahead=1)`
versus `since-commit=no-commits-yet(ahead=0)`), so a reader cannot see one
without the other. `commits_ahead` that cannot be read is `null` (the existing
rule) and then `since-commit` must print `null`, never a bare age: an unreadable
qualifier must not silently become a licence to show the number. Update the
`job-status.sh` header line, which today describes the field as "seconds since
the last commit" without naming whose.

**Where.** `scripts/controller/job-status.sh` (the row and its header line),
and `scripts/controller/pi-live.py` only if a run-start epoch is added (the
`commits_ahead` fact needed for the distinction is already published, so no
new git call is required for the primary fix);
`scripts/controller/tests/test-pi-impl.sh` plus the fixtures under
`scripts/controller/tests/fixtures/` (a run-shaped case with a base commit older
than the run and no commit of its own); and the liveness paragraph of
`docs/DESIGN-GUIDE.md` / `scripts/controller/docs/DESIGN-GUIDE.md` if it names
the field.

**Acceptance test idea.** A fixture run whose base commit is days old and which
has not committed (`commits_ahead` = 0): the printed row shows no bare
`since-commit` age — it shows `no-commits-yet` (or a clearly labelled
since-run-start age) — and it shows that beside `ahead=0`, never an unqualified
age. After one commit made by the fake agent (`commits_ahead` = 1), the field
names that commit's age, qualified by `ahead=1`. A fixture whose
`commits_ahead` is `null` (git cannot answer) prints `null` for `since-commit`
too, so an unreadable qualifier cannot license an unqualified number. A mutant
that prints the age whenever `last_commit_epoch` is readable fails the first
case.

**Priority.** Minor — it misleads a controller reading a status line, and it is
cheap to record honestly; it costs nothing on the lane path.

**Close when.** A run with `ahead=0` never prints an unqualified `since-commit`
age, a run with `ahead>0` prints its own last commit's age with that qualifier
visible, an unreadable `commits_ahead` suppresses the age (`null`), both fixtures
pass, and the reader/guide text says which commit the age belongs to.

## CTL-17 — a run stopped by `stopReason=length` (context window full) reads as `INCOMPLETE`, which hides the one class the controller acts on

**Status:** FIXED 2026-11-16 (code, fixture, tests, mutants and the five
documents in one change); severity Should-fix. `classify_run` decides
`CONTEXT-FULL` after the settling check and BEFORE the generic
`stopReason != stop` branch; the retry loop still matches only
`EMPTY-COMPLETION`. The existing `pi-length` fixture now yields
`EXIT=0 OUTCOME=CONTEXT-FULL` (`check_outcome_length`, focus `outcome-length`),
and `tests/fixtures/pi-settled-other-stop.jsonl` pins that every OTHER
unattributable stop stays `INCOMPLETE` (`check_outcome_stop_other`, focus
`outcome-stop-other`). Mutants `pi-context-full-missing`, `pi-context-full-order`
and `pi-context-full-continued` are killed. Docs: the wrapper header,
`README.md`, `docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md` (the successor action)
and `docs/design/ctlstat/REQUIREMENTS.md` §15.1 item 5. Filed from the
controller's own live experience of long pi runs and from the operator decision
of 2026-11-16 recorded in the controller state (classify `stopReason=length` as
`CONTEXT-FULL` so the overwatch can start a successor). Verified against the
merged classifier: `classify_run()` sends every `stopReason != stop` to
`INCOMPLETE`.

**Problem.** `INCOMPLETE` is documented as "a settled or unreadable stream that
is not a stop" — a catch-all for states the controller cannot attribute. A run
whose final `stopReason` is `length` is not unattributable: the harness stopped
the model because the context window filled, the work is intact, the session can
be continued or succeeded by a fresh session seeded from the state file, and the
controller's restart decision is exactly what it exists to make. Folded into
`INCOMPLETE` it is indistinguishable from a broken/absent stream, from a run
that never settled, and from an empty thread; the three have different remedies
(continue the session, restart from a brief, investigate the harness), and the
closed anomaly vocabulary in `docs/design/ctlstat/REQUIREMENTS.md` §15 does not
contain the class at all, so ctlstat cannot report it either. The current
gate test pins the collapse (`check_outcome_length` expects
`EXIT=0 OUTCOME=INCOMPLETE` for the `pi-length` fixture), so this is a deliberate
decision made once, not an oversight — but it is a decision made before the
overwatch needed the distinction, and it now costs the distinction.

**Minimal solution.** Add `CONTEXT-FULL` to the outcome vocabulary for a settled
run whose final `stopReason` is `length`, decided BEFORE the generic
`stopReason != stop` branch, and (per the operator decision) treat it as the
class where the controller starts a successor from the forward-oriented brief
rather than auto-continuing: the wrapper itself must NOT continue it
(`EMPTY-COMPLETION` remains the only continued class, because continuing a
full context window is the one continuation that cannot succeed). Keep the
`.done` first line's shape, keep the exit status as pi's own, extend
`docs/design/ctlstat/REQUIREMENTS.md` §15's closed vocabulary with the new word
(and with the successor-start requirement it implies), state the distinction in
the wrapper header and DESIGN-GUIDE, and update the existing
`check_outcome_length` expectation in the same change — that is a behavioural
change to a documented contract, so the documents are part of the same commit.

**Where.** `scripts/controller/pi-impl.sh` (`classify_run`, header vocabulary),
`scripts/controller/tests/test-pi-impl.sh` (`check_outcome_length` plus a
killing mutant), `scripts/controller/tests/fixtures/pi-length.jsonl` (fixture
already exists and is right), `scripts/controller/docs/DESIGN-GUIDE.md`,
`scripts/controller/docs/CONSUMERS.md`, `scripts/controller/README.md`, and
`docs/design/ctlstat/REQUIREMENTS.md` §15 (anomaly vocabulary + the
successor-start rule).

**Acceptance test idea.** The `pi-length` fixture produces
`EXIT=0 OUTCOME=CONTEXT-FULL`; the retry loop does not continue it (no
`empty-completion-retry` event appears); a `stopReason=error`/`aborted`/unsettled
stream still produces `ERROR`/`INCOMPLETE`; `EXIT=0` consumers still see the
first line unchanged. Mutants: removing the new branch, placing it after the
generic branch, and letting the retry loop catch it are each killed.

**Priority.** Should-fix — it is a real, common end state of the long runs this
tooling exists for, and today it costs a controller the decision input.

**Close when.** The classifier, the closed anomaly vocabulary, the four
documents above and the retry rule agree, the length fixture yields
`CONTEXT-FULL`, the retry loop provably ignores it, and the mutants are killed.

## CTL-18 — `HUNG-TOOL` is decided on wall-clock alone, and the row cannot show what the tool is or what to kill

**Status:** FIXED 2026-11-17 after being REOPENED in review round 1. The
2026-11-16 fix added the facts (`progress_epoch`, the tool command, the child
pids) but summed the WRAPPER's whole subtree, which also holds the sidecar and
the agent: both grow every tick, so a blocked tool still read as working and
`HUNG-TOOL` was unreachable - the accepted change did not implement the entry's
own acceptance case. The round-1 change sums only the in-flight tool call's
subtree, defines progress as a strictly positive delta on the same process set,
keeps an unreadable `/proc` unknown, and is judged by checks that drive a fake
`/proc` on a tick clock. Original filing follows. Filed from the controller's
own overwatch experience of 2026-11-16 (a slow `grep` over a large
tree, an agent's own blocking experiment, and a long `pytest` all read as
`HUNG-TOOL` while they were working) and verified against the merged code.

**Problem.** `job-status.sh` derives `HUNG-TOOL` from one quantity: the age of
`tool_in_flight_started_epoch` past `JOB_STATUS_HUNG_TOOL_SECONDS`
(`job-status.sh:...`, "elif tool_seconds is not None and tool_seconds > hung_limit").
The sidecar publishes nothing that says whether the tool is still doing
anything: `pi-live.py` counts `tool_execution_start`/`tool_execution_end` and
publishes the tool's NAME and start epoch only. It does not read
`tool_execution_update` (whose `partialResult` is the tool's own output growth),
it does not read the tool's `args` (so the row cannot say `command: git diff`),
and it does not name the process doing the work (so the only steering action
available to a controller reading that row is to kill the wrapper, which the
estate forbids). The result is a word (`HUNG-TOOL`) that asserts a stronger
thing (the tool is stuck) than what was checked (the tool has been running for
N seconds), which is the same false-certification shape the estate's
"a check is only as strong as what it actually compares" rule names.

Two separable conditions collapse into that one word:

1. a tool that is heavy but progressing (a slow `grep`, a long `pytest`, a
   build): the right answer is `ACTIVE`/`LONG-TOOL` with the age visible, not
   `HUNG-TOOL`;
2. a tool blocked by the agent's own experiment (a `git` command waiting on a
   FIFO the agent created, a read of a file nothing writes): no progress
   evidence of that kind is available, and a human has to decide, so the row
   must show the tool's COMMAND and AGE and the exact child pid to steer.

**Minimal solution.** Publish evidence of progress and identity, and let the
reader decide on it:

- `pi-live.py` keeps `tool_progress_epoch`: the last tick at which the run
  showed progress, derived from observable growth only (bytes appended to the
  run's event stream, or the CPU and IO counters of the wrapper's own process
  subtree from `/proc/<pid>/stat` fields 14/15 and `/proc/<pid>/io`
  `read_bytes`/`write_bytes`). A fact that cannot be read stays `null`.
- The sidecar also publishes `tool_in_flight_command` (the tool's own
  `args.command`, bounded) and `tool_process_tree` (the wrapper's live
  descendants as `[pid, short command line]`, bounded), so the row can name the
  work and the controller can kill the exact child pid, never the wrapper.
- `job-status.sh` splits the word: `HUNG-TOOL` only when the tool is past the
  threshold AND its progress age is past the threshold too; a tool past the
  threshold WITH recent progress is `LONG-TOOL`. Both print the command, the
  tool age, the progress age and the child pids.
- The steering rule is documented where the state word is defined: kill the
  exact child pid shown in the row, never the wrapper (a wrapper kill discards
  the run's classification and its `.done` marker).

**Where.** `scripts/controller/pi-live.py` (`Snapshot.consume` for
`tool_execution_update` and `tool_execution_start.args`, `payload`, the
`/proc` progress probe); `scripts/controller/job-status.sh` (the state decision
and the row); `scripts/controller/tests/test-pi-impl.sh` (a progressing tool and
a genuinely stuck one, both synthetic, plus a real-fixture sidecar case);
`scripts/controller/tests/fixtures/` (a `tool_execution_update`-carrying stream,
from the captured `/tmp` run in the CTL-15 work); `README.md` and
`docs/DESIGN-GUIDE.md`/`docs/CONSUMERS.md` (the states list and the steering
action); `docs/design/ctlstat/REQUIREMENTS.md` §15 item 2 (progress is a
separate column from liveness, which this entry now makes true in the kit's
read side).

**Acceptance test idea.** A sidecar fixture with a tool age past the threshold
and a progress age inside it prints `LONG-TOOL` (never `HUNG-TOOL`) and names
the tool's command; one with both ages past the threshold prints `HUNG-TOOL`
and names the command and the child pids; a stream that only gained
`tool_execution_update` lines keeps the progress age fresh; a `/proc` that
cannot be read leaves the progress fact `null` and does not invent progress.
Mutants: `HUNG-TOOL` decided on the tool age alone; `LONG-TOOL` never produced;
the progress age not refreshed by tool output; the command and pids dropped
from the row.

**Priority.** Should-fix — it is the word that makes a controller kill a
working job, and the row cannot name what to do instead.

**Close when.** `HUNG-TOOL` requires absent progress evidence as well as age,
a progressing tool reads `LONG-TOOL` with its command, the row shows the
command and child pids, the steering rule is in the state-word documentation,
and the focused cases and mutants behave as described.

## CTL-19 — a wrapper that died without `.done` reads as a running job, and the Codex resume writes no marker at all

**Status:** FIXED 2026-11-16 (code, tests and docs in the same change);
severity Should-fix. Filed from the
controller's own experience of 2026-11-16 (a Luna `codex-impl.sh ... resume`
that was killed mid-run left no `.done`, so every later `job-check` said
`RUNNING (no .done)` and the job looked active for hours) and verified against
the merged code: `codex-impl.sh` writes `<run>.done` only on its normal exit
path, and `job-check.sh` prints `RUNNING (no .done)` and exits 0 whenever the
marker is absent, without any evidence that a process still exists.

**Problem.** `job-check.sh`'s no-marker branch is `echo "RUNNING (no .done)";
exit 0`. The word `RUNNING` asserts a stronger thing than it checked: it did not
look at any process, at any sidecar, or at any lock record. A wrapper killed by
`TERM`/`KILL`, an OOM kill, or a container restart therefore reads as a live
job forever, and the controller's only other signal for that run
(`job-status.sh`) requires a `.live` sidecar that the Codex wrapper never
writes at all. The narrower claim ("no completion marker was found") is mixed
with the stronger one ("the job is running") in the same word, which is exactly
the collapse the estate's comparison rule forbids.

The Codex half is worse in one respect: `codex-impl.sh` writes `.done` on its
normal path, and a resume that is killed between the state call and the marker
leaves the name with a stream, an `.err` and no completion fact; the caller
then cannot distinguish "still working" from "died", and the automatic
continuation (`CODEX_AUTO_CONTINUE`) has its own loop that can exit through a
`break` with a stale `rc`.

**Minimal solution.** Give every wrapper the same name-owned liveness record
it already has to take for CTL-14 (`<runs-dir>/<name>.lock`: owner pid, start
epoch, the pid's kernel start ticks, boot id), keep it on every exit path, and
make the readers use it:

- `codex-impl.sh` claims the run name (the same `lib.sh` helper as
  `pi-impl.sh`), releases it on every exit path, and writes the marker in the
already-documented shape with an outcome word: `EXIT=<n> OUTCOME=<word>
AUTORESUME=<k>` (additive to the existing `EXIT=`/`AUTORESUME=` first-line
  contract).
- `job-check.sh` reads `<run>.lock`: pid gone (or the recorded kernel start
ticks no longer match that pid) AND no `.done` is `DIED (wrapper pid <pid> gone,
  no .done)` and a red flag, never `RUNNING`; a live recorded owner keeps
  `RUNNING`; no record at all keeps the prototype's `RUNNING (no .done)` with
  exit 0, and the line says that no owner record exists.

**Where.** `scripts/controller/lib.sh` (`controller_run_claim`,
`controller_pid_start_ticks`, `controller_run_owner_pid`);
`scripts/controller/codex-impl.sh` (claim, trap, `.done` with `OUTCOME`);
`scripts/controller/job-check.sh` (the no-marker branch and its pid/start-time
check); `scripts/controller/tests/test-job-check.sh` (a dead wrapper, a live
wrapper, and no record) and `scripts/controller/tests/test-wrappers.sh` (a
Codex run and a Codex resume marker); `scripts/controller/tests/test-mutations.sh`
and `tests/mutate-sources.py` (mutants); `README.md` and
`docs/DESIGN-GUIDE.md`/`docs/CONSUMERS.md` (the `DIED` word and the
`.done`/lock-record contract).

**Acceptance test idea.** A run with a lock record whose pid is gone and no
`.done` prints `DIED` and a red flag; the same record with a live pid prints
`RUNNING`; a record whose pid exists but whose kernel start ticks differ (a
recycled pid) is `DIED`, not `RUNNING`; no record at all keeps `RUNNING` with
exit 0 and says so. The Codex wrapper's normal exit and its resumed invocation
both write `EXIT=<n> OUTCOME=<word>AUTORESUME=<k>`. Mutants: the pid test
replaced by `true`; the start-ticks comparison dropped; the marker not written
on the resume path; the lock released before the child exits.

**Priority.** Should-fix — a dead job that reads as running stops the
controller from relaunching it, which is the same class of hour-cost the other
entries in this file describe.

**Close when.** `.done` is written on every wrapper exit path (including
Codex resume), `job-check` reports a dead owner without a marker as `DIED` and
keeps a live owner and an unrecorded run distinct, the focused cases pass, and
the documents state the lock record and the `DIED` word.

## CTL-20 — an epoch the sidecar could not re-read is read as measured progress, so `HUNG-TOOL` is decided on the tool's age again

**Status:** FIXED 2026-11-17 (code, fixtures, tests, mutants and the three
documents in one change); severity Should-fix. Found by the independent review
of the CTL-18 package (`pi-controller-burn-REVIEW.md`) and re-verified against
the merged code: `pi-live.py`'s `payload()` lifted an epoch older than the
in-flight tool up to the tool's start, and `job-status.sh` read that lifted
epoch as measured progress.

**Problem.** `Progress.observe` correctly refuses to treat an unread tick as
progress, and correctly leaves `progress_epoch` null when the tool's subtree
cannot be located (`progress_reason=unread`). But `progress_epoch` is not the
only fact the reader uses: `payload()` bounded it with

```python
if tool_started is not None and progress_epoch is not None:
    if progress_epoch < tool_started:
        progress_epoch = tool_started
```

which is a bound on a MEASURED fact only in appearance. The run's own stream
bytes (a `session` event, a turn start, a tool's own end) are progress evidence
for the RUN, and they are appended before the next tool call starts. So the
sequence "the stream grew, then a tool started, then the tool's subtree became
unreadable" publishes `progress_epoch == tool_started` while nothing about the
tool was ever read. `job-status.sh` then computes `progress = age(tool_started)`
— the tool's own age — and the only remaining test is
`tool_seconds > hung_limit`, so `HUNG-TOOL` is decided on wall-clock alone: the
exact defect CTL-18 exists to remove, in its third form (the first was a null
clamped up to the start, which the earlier fix removed; the second was the
wrapper's whole subtree being summed).

The existing `progress-unknown` case could not see it. Its fixture's stream
bytes ARE the tool's `tool_execution_start`, so the progress epoch and the tool
start are the same instant and a lifted epoch is indistinguishable from a
measured one.

**What separates the two facts.** *Which tick the epoch came from* is one fact;
*whether that tick measured the CURRENT tool* is another. A reader needs both,
so `pi-live.py` now publishes `progress_measured` beside `progress_epoch`:

- true only when the current tick read the in-flight tool's own subtree, or
  evidence was produced this tick (stream growth, the tool's own output);
- false when the tick could not read it (`progress_reason == "unread"`, the
  previous epoch carried forward as a leftover) or when the epoch is older than
  the in-flight call (the epoch is then published as `null`, never lifted).

`job-status.sh` takes the flag as the licence and nothing else: an unmeasured
epoch is unknown, the row prints `progress=-` with its reason, and the word is
`LONG-TOOL`. A payload that predates the field is unknown for the same reason —
absence of a measurement is not a measurement.

**Where.** `scripts/controller/pi-live.py` (`Progress.measured`, `payload`),
`scripts/controller/job-status.sh` (the row and the state decision),
`scripts/controller/tests/test-pi-impl.sh` (cases (5), (5b) and the status
fixture), `scripts/controller/tests/mutate-sources.py` +
`tests/test-mutations.sh` (hand mutants), `README.md`,
`docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`.

**Acceptance test idea (as landed).** A fake `/proc` with no agent subtree at
all, driven on a tick clock, where the stream grew BEFORE the tool started:
tick 1 is a real measurement of the run, every later tick carries the epoch
unmeasured, the snapshot publishes `progress_epoch: null` with
`progress_measured: false`, and the row built from that payload is `LONG-TOOL`
with `progress=- progress-why=unread` although the tool is past the hung
threshold. Mutants `pi-live-progress-lift-unmeasured`,
`pi-live-progress-measured-kept`, `pi-live-progress-null-clamped`,
`job-status-progress-unmeasured-as-measured` and
`job-status-progress-absent-flag-as-measured` are each killed by that case.

**Close when.** An epoch the sidecar could not re-read can never reach the
`HUNG-TOOL` decision as a progress age, the producer and the reader agree on
the two facts, the focused case fails on the old behaviour (and on each
mutant), and the three documents state the distinction.

## CTL-21 — any churn of the process set resets the progress baseline, so a silent churning tool never reads `HUNG-TOOL`

**Status:** FIXED 2026-11-17 (code, tests, mutants and the three documents in one
change); severity Should-fix. Found by the independent review of the CTL-18
package (`pi-controller-burn-REVIEW.md`) and re-verified against the merged code.

**Problem.** `Progress.observe` accepted a counter reading as comparable only
when `previous.identity == sample.identity` — an EXACTLY EQUAL pid set — and any
other reading replaced the stored sample and left the baseline where it was. That
is right for a tool whose set is stable, and wrong for the tools the fact exists
for: `make -j` forks and reaps workers continuously, `pytest -n` and per-test
subprocesses do the same, and a shell pipeline's children come and go. Every such
tick was a set change, so a tool that was silent but churning could hold
`LONG-TOOL` indefinitely: the absence-of-progress evidence the word `HUNG-TOOL`
needs was never established, and the controller waited instead of acting. The
rule was stated over the set ("the SAME set of processes"), which cannot express
"these members are the same process and did not move while the set around them
churned".

**The rule, stated precisely.** Compare MEMBERS, not the set:

* a member is a `(pid, kernel start ticks)` identity, so a recycled pid number is
  a different process;
* a SURVIVOR is a member present in BOTH readings with the same identity. Only a
  survivor's strictly positive CPU/IO delta is progress;
* a set change alone (members added or removed) is NOT progress and does NOT
  reset the quiet clock: the baseline is the tick the CURRENT tool call's
  counters were first read, and it stays there for that call;
* the consequences follow directly: churn with idle survivors is quiet (so
  `HUNG-TOOL` at the threshold), churn with a CPU-burning survivor is progress
  (`LONG-TOOL`), and a pid recycled between two ticks is not a survivor at all.

**Where.** `scripts/controller/pi-live.py` (`Sample` per-member counters,
`survivor_delta`, `read_counters`, `Progress.observe`),
`scripts/controller/tests/test-pi-impl.sh` (cases 4b-i, 4b-ii, 4b-iii and the
`progress-churn` row), `scripts/controller/tests/mutate-sources.py` +
`tests/test-mutations.sh` (mutants), `README.md`,
`docs/DESIGN-GUIDE.md`, `docs/CONSUMERS.md`, `CHANGES.md`.

**Acceptance test idea (as landed).** On a fake `/proc` and a tick clock: (i)
three ticks of churn (a worker added and reaped each tick) around two idle
survivors produce no progress, `measured` true on every tick, and the baseline
identical on every row — and the row built from that payload is `HUNG-TOOL` at
the threshold; (ii) the same churn with a survivor whose CPU grew is progress at
that tick (`reason=counters`); (iii) a pid whose start ticks changed between two
ticks is not a survivor and its larger counter is not progress. Mutants
`pi-live-progress-sum-delta`, `pi-live-progress-churn-resets-baseline` and
`pi-live-progress-pid-recycle` are each killed by these cases.

**Close when.** A silently churning tool reaches `HUNG-TOOL` at the threshold, a
churning tool with a working survivor stays `LONG-TOOL`, a recycled pid is never
a survivor, and the documents state the rule as members rather than as a set.

## CTL-22 — the Codex resume and auto-resume exec sites close the ownership descriptor without an individual test or mutant

**Status:** FIXED 2026-11-17 (tests, mutants and the documents in one change);
severity Should-fix. Found by the independent review of the CTL-14/CTL-19
package (`pi-controller-burn-REVIEW.md`) and re-verified against the merged
code.

**Problem.** `controller_close_ownership_fds` is what keeps a run name claimable
after a wrapper is killed: the flock belongs to the wrapper's open file
description, a forked child inherits it, and a Codex agent can outlive its
wrapper by hours. `codex-impl.sh` calls it at THREE exec sites — the new launch,
the manual `resume`, and the automatic continuation loop — but the evidence was
one shared-function mutant (a `lib.sh` variant where `controller_close_ownership_fds`
is a no-op, judged by the SIGKILL case for the NEW-LAUNCH path only). Deleting
the call from the `resume` line, or from the auto-resume line, passed the whole
suite: the lib mutant is still present at the other sites, so a killed resume
never happened in the check and its close was never exercised. The resume path
is the ROUTINE one — every follow-up of a long job is a resume — so the single
least-used site was the only one actually judged.

A shared-function mutant cannot fix this: it makes ALL sites lose the close at
once, which one case detects. The defect is a missing INDIVIDUAL assertion per
call site, so the fix is a per-site case plus a per-site mutant.

**What landed.** `tests/test-wrappers.sh` now kills a wrapper for real (SIGKILL)
at each site and asserts the same facts at each: the agent's own process is
still alive, the setsid daemon it left behind is still alive, the wrapper's wait
status is 137 (a real SIGKILL), the run name is free to an OUTSIDE `flock -n`
reader, and the relaunch is accepted (no "already owned by pid" refusal; the
new-launch and auto-resume cases relaunch with `CONTROLLER_RUN_FORCE=1`, the
resume case needs none). The fake agent gained deterministic hooks:
a per-CALL hold (`FAKE_CODEX_HOLD_ON_CALL`, so the FIRST call finishes and the
auto-resume loop is actually reached before the wrapper is killed) and a
reasoning-ending stream (`FAKE_CODEX_REASONING`, the stream shape the
continuation is defined on), and the held agent publishes its own pid
(`FAKE_CODEX_HOLD_PID`) — no sleep decides any case (the hold loop is released
by a file the check creates and is capped so a failed check leaves no process
for more than five minutes).

Mutants `codex-newlaunch-child-close`, `codex-resume-child-close` and
`codex-autoresume-child-close` delete the call from ONE exec line each; the
shared-function `codex-run-name-child-close` stays as the guard for the library
function itself. All four are killed, each by the case of its own site.

**Where.** `scripts/controller/tests/test-wrappers.sh` (the three SIGKILL cases
and the fake agent's hooks), `scripts/controller/tests/mutate-sources.py` +
`tests/test-mutations.sh` (the three per-site mutants), `docs/DESIGN-GUIDE.md`
("Every exec site, not just the first one"), `CHANGES.md`.

**Acceptance test idea (as landed).** For the resume site: start a resume,
wait until the fake agent's own pid and its daemon pid are published (the hold
file is written by the held call itself), SIGKILL the wrapper, `flock -n` the
lock from outside, then relaunch with `CONTROLLER_RUN_FORCE=1` and assert the
refusal never fires and the relaunched invocation writes its own `.done` (no
force is needed for a resume: the evidence preflight is a new-run rule). The
auto-resume site is the same, with `CODEX_AUTO_CONTINUE` left at its DeepSeek
default and the hold on call 2 so the continuation is the child that is killed.

**Close when.** A killed wrapper at each of the three exec sites leaves its run
name claimable while the agent and daemon it started still live, and a mutant
that removes the close from that one line makes its own case fail.

## CTL-23 — the owner record is written before the refusals that can still follow the claim

**Status:** FIXED 2026-11-17 (code, tests, mutants and documents in one change);
severity Should-fix. Found by the independent review of the CTL-14/CTL-19
package and re-verified against the merged code.

**Problem.** The claim takes the run name's lock and a launch then writes its
identity into the lock file (`controller_run_record_owner`). `codex-impl.sh` and
`pi-impl.sh` wrote it right after the evidence preflight, BEFORE the route
validation, the continuation-count check, the Open Design account selection
(blocked accounts exit 3) and, in `pi-impl.sh`, the local credential file and
key checks. A launch refused at any of those points had already overwritten the
previous owner's identity with its own pid, which then died: `job-check` read
that record as `DIED (wrapper pid <refuser> gone, no .done)` for a name that
never started, and the real previous owner's identity (what a forced retire
archives, what a reader names) was lost. `pi-impl.sh` also rewrote `.wt`,
`.route` and `.thread` and removed the previous `.done` before its credential
checks, so a refused resume destroyed the previous completion marker, and a
refused first launch left evidence that refused its own retry.

**What landed.** The record is written only once the launch is real:
`codex-impl.sh` writes it after the account selection, immediately before its
first name-owned record; `pi-impl.sh` writes it after the credential and key
checks and moves the `.wt`, `.route`, `.thread` and `.done` handling behind the
same point, in the same relative order as before. A refused launch leaves the
previous records byte-identical, and a refused launch of a fresh name leaves
only the empty lock file the claim created. `job-check.sh` reads that file as
its own state instead of the misleading `RUNNING`: an empty lock with no stream
that nobody holds is `NOT-STARTED` (red, exit 1, tells the controller to read
the launch's own refusal and relaunch); the same empty lock while a wrapper
holds it is that wrapper still preflighting and stays `RUNNING`; an unparsable
lock or an empty one beside a stream keeps the no-owner-record wording.

**Tests and mutants.** `tests/test-wrappers.sh` refuses Codex launches at the
route, the count and the blocked-accounts checks (and a resume, and a fresh
name) and compares the lock byte for byte; `tests/test-pi-impl.sh`
(`refusal-keeps-records`) does the same for the unknown route, blocked
accounts, missing credential file and missing key and also checks the previous
`.done`, `.wt`, `.route` and `.thread`; `tests/test-job-check.sh` covers the
four lock states. Mutants write the record just before each refusal
(`codex-record-owner-early`, `-before-count`, `-before-accounts`,
`pi-run-name-refusal-overwrites`, `pi-record-owner-before-accounts`,
`pi-record-owner-before-credentials`), restore the `.done` removal and the
`.route` write ahead of the credential checks (`pi-done-removed-before-credentials`,
`pi-route-written-before-credentials`) and weaken the `NOT-STARTED` reading
(`job-check-not-started-off`, `-held`, `-stream`, `-content`); each dies on its
own case.

**Review follow-up (same entry, landed 2026-11-17 after the independent review).**
Four refinements, each with its own test and mutant:

- A HELD lock whose record still names a dead previous owner (a `DIED` name being
  resumed, now in the preflight window before its own record) was read as `DIED`.
  `job-check.sh` probes the lock whenever the recorded owner is dead and prints
  `RUNNING (preflighting, previous owner gone)` when a wrapper holds it; the same
  record with a free lock is still `DIED`. Mutants `job-check-died-held-lock`,
  `job-check-died-no-probe`.
- An ACCEPTED pi resume is pinned from the other side: while its agent works the
  lock names the wrapper's own pid, the previous `.done` is gone and `.thread` is
  the resumed session (`accepted-resume-records`). Mutants
  `pi-resume-block-inverted`, `pi-record-owner-new-only`.
- `CONTROLLER_RUN_FORCE=1` no longer retires the previous records before the
  refusals: the evidence preflight only decides that a retirement is wanted, and
  the retirement runs with the owner record once the launch is real, in both
  wrappers. A forced launch refused at the route, the accounts or the
  credentials moves nothing into `retired/` and leaves the owner record. Mutants
  `codex-force-retire-early`, `pi-force-retire-early`,
  `pi-force-retire-before-credentials`.
- The `lib.sh` header says the lock file records who STARTED the name last, not
  who claimed it.

**Where.** `codex-impl.sh`, `pi-impl.sh`, `job-check.sh`, the three test files and
`tests/mutate-sources.py` / `tests/test-mutations.sh`, `README.md`,
`docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md`, `CHANGES.md`.

**Close when.** A launch refused after the claim leaves the previous owner
record, completion marker and worktree/route/thread records byte-identical, a
refused fresh name reads `NOT-STARTED` and never `DIED`, and each mutant above
fails its case.

## CTL-24 — the tool-subtree scope is every descendant of the agent

**Status:** BY DESIGN 2026-11-17 (documented, no code); severity: known limit.

**Note.** The progress rule counts the CPU/IO deltas of the in-flight tool's
subtree, and the sidecar locates that subtree structurally: the agent is the
wrapper's other direct child and ALL the agent's descendants are in the set. It
cannot tell which descendant belongs to which tool call, so a long-lived helper
the agent keeps as a child (a language server, a watcher, a dev server) is in the
set and, while it works, reads as progress. That errs toward `LONG-TOOL`, the
weaker word: the controller waits longer on a tool that is really stuck and never
kills one that is working, which is the safe direction. Narrowing the set needs
the agent's own call-to-pid mapping, which the stream does not carry. The scope
is stated in `docs/DESIGN-GUIDE.md` ("Scope of the tool's subtree").

**Revisit when.** The agent stream carries the pid or process group of each tool
call, or a stuck tool behind a busy helper is seen in practice.

## CTL-25 — the job-check lock probe can make a concurrent claim fail

**Status:** OPEN (filed 2026-11-17 by the CTL-23 review, not fixed); severity
Should-fix, low probability.

**Problem.** `job-check.sh` decides `NOT-STARTED` versus a wrapper that is still
preflighting (and, since the CTL-23 review follow-up, `DIED` versus a resume that
is preflighting) by opening the run's lock file read-only and taking
`flock -n`. A non-blocking exclusive lock held for the instant of the probe (about
a millisecond) makes a wrapper's `controller_run_claim` that lands in that window
fail its own `flock -n` and exit 2 with `run name '<name>' is already owned by pid
<unknown>`: a read-only status check can refuse a real launch. The window is tiny
and the launch can simply be repeated, but it is a reader changing what a writer
sees.

**Fix direction.** Read `/proc/locks` (a held lock appears there with the
holder's pid and the file's inode) instead of taking the lock; a shared lock
would not help, because a shared holder also makes an exclusive `flock -n` fail.
If the `/proc/locks` read is not wanted, document the window as a known limit in
the job-check section of the design guide.

**Close when.** A status read cannot make a claim fail, with a test that holds the
probe open across a claim, or the limit is documented as by design.

## CTL-26 — one vanished member voids the progress reading; churn under an idle parent points steering at the parent

**Status:** OPEN (filed 2026-11-17 by the CTL-23 review, not fixed); severity
Should-fix for the first part, by-design note for the second.

**Problem 1.** In `pi-live.py` (around the per-member `/proc/<pid>/stat` read
of the progress sums) a member that exits between the process scan and its stat
read makes the whole reading `None`. A churning tool (`make -j`, per-test
subprocesses) makes that race common, so the reading is voided exactly when
churn is the question, and the reader takes the weaker word for that tick. The
fix is to skip the vanished member and keep the survivors' readings; a member
that disappears is a set change, which the rule already says is not progress.

**Problem 2 (by design, to document).** A tool that only churns children while
its own parent is idle makes no survivor progress, so it reads `HUNG-TOOL` at the
threshold while the row's `steer=` prints the idle parent: a working `make -j`
can be pointed at for killing. The rule deliberately does not count churn as
progress (CTL-21), and the sidecar cannot tell churn that works from churn that
spins. The mitigation is the row text, which names the command and the pid so the
controller can look before acting.

**Close when.** A vanished member no longer voids the reading (test with a member
that exits between scan and read, mutant that restores the whole-reading `None`),
and the by-design note is in the design guide next to the CTL-24 scope note.

## CTL-27 — ctl-status lost three generic sections in the rewrite

**Status:** OPEN (filed 2026-11-18 by the controller-import inventory; not fixed).

The controller-local copy of `ctl-status.sh` printed (a) one line of the
controller cgroup's anon/swap/max memory, load and memory PSI, (b) a table of
worktrees with work (ahead of `origin/main`, dirty, or last commit under 24 h),
and (c) with `--remote`, one identity-checked status call for the newest
remote-gate run. The repo rewrite is lib.sh-driven and deliberately read-only
(no fetch, SSH or Docker), and has none of them. (a) and (b) are generic and
cheap and need `tests/test-ctl-status.sh` cases with a fake root; (c) needs the
remote-gate result layout and should come with its own test, or be dropped.

**Close when.** (a) and (b) are in with tests and mutants, and (c) is either
implemented with a test or recorded as not wanted.

## CTL-28 — remote-gate.py defaults its output directory to a controller-local path

**Status:** OPEN (filed 2026-11-18 by the controller-import inventory; not fixed,
`remote-gate.py` was out of scope for that work).

`DEFAULT_OUT` in `scripts/netcup/runner/remote-gate.py` is an absolute path inside
the unversioned program directory. `remote-gate.sh` always passes `--out-dir`, but
a direct invocation silently writes there. The default should come from
`REMOTE_GATE_OUT` or `$CONTROLLER_HOME/remote-gates` and refuse when neither is
resolvable.

**Close when.** The runner has no controller-local literal and its tests show the
refusal.

## CTL-29 — one shared host-command function for hx.sh and remote-gate.sh

**Status:** OPEN (filed 2026-11-18 by the controller-import; not fixed).

`hx.sh` runs a command on a host through the table's `ssh` argv, the `guard`
text under `set -e` and `shlex.quote`. `remote-gate.sh` needs the same wrapping
for its OOM-counter probe against its own host table and repeats it
(`remote_probe`). Extract `controller_host_run <host> <command> [hosts-file]`
into `lib.sh`, make `hx.sh` and `remote-gate.sh` call it, and keep the existing
`hx.sh` tests and mutants (the identity-check and guard-failure mutants move with
the code).

**Close when.** Both callers use one function, with the hx and remote-gate tests
green and a mutant for the guard wrapper killed in both.

## CTL-30 — a committed example carries a controller-local home path

**Status:** FIXED 2026-11-18 (DONE in the controller-import review round; filed the same day by the controller-import hygiene grep).

`scripts/netcup/runner/remote-gate-hosts.example.json` listed `run_gate_bins`
under a home-directory path of the controller account. It now carries
placeholder paths. The same literal also sat in the comments of
`scripts/netcup/runner/runner.env.example` (the `RUN_GATE_BIN` lines: a default path and a venv
path under the controller account's home); those two comment lines now read
`<cockpit home>/.local/bin/run-gate` and `/path/to/venv/bin/run-gate` (package
pi-ctl33; no netcup test reads those comments: `test_runner_host_endpoints.py` only
scans the file for endpoint-path and GID literals, `test_runner_scripts.py` and
`test_cow_select.py` read variable names and `COW_DEVICE`).

**Close when.** Done: a `git grep` for the controller account's home directory name over `scripts/netcup/runner/remote-gate-hosts.example.json` and `scripts/netcup/runner/runner.env.example` prints nothing. Other files (docs, evidence, `scripts/netcup/runner/README.md`) still name controller-local paths in prose and are outside this entry.

## CTL-31 — ctl-doctor reads controller.local.env line by line and does not run the identity check

**Status:** OPEN (filed 2026-11-18 by the import's doctor work; by design for now).

`ctl-doctor.sh` flags (and stops before sourcing) every line of
`controller.local.env` that is not a `NAME=value` assignment, so a legitimate
multi-line assignment reads as a stray line (an assignment with a command
substitution passes the filter and runs when `lib.sh` sources the file), and it only checks that each host's `api_check` command is an
executable file: it does not run it (the identity check talks to the provider). A
`--live` option could run `api_check` per alias and report the exit code only.

**Close when.** Either the env-file scan understands quoted multi-line values and
`--live` exists with a test and a mutant, or the README keeps the limit stated.

## CTL-32 — no restore helper for ctl-state-backup, and keys/pins are outside it by design

**Status:** OPEN (filed 2026-11-18 by the import's backup work; not fixed).

`ctl-state-backup.sh` writes `repo/`, `home/` and `runs/` members and the operator
restores by hand (`tar -xf`, then copy). SSH keys and pin files are deliberately
not saved. A `--restore <archive> <dir>` that extracts into an empty directory and
prints the copy commands (never overwriting) would remove the manual step; keys and
pins stay a documented operator duty (`docs/STATE-VS-WORK.md`).

**Close when.** `--restore` exists with a test for the no-overwrite refusal, or the
by-design note stays in `docs/STATE-VS-WORK.md`.

## CTL-33 — the local gate slot count is hardcoded to two

**Status:** DONE 2026-11-18 (package pi-ctl33; filed the same day in the controller-import review round).

`gate-run.sh` knew exactly two local slots, `CONTROLLER_GATE_LOCK` and
`CONTROLLER_GATE2_LOCK`. `CONTROLLER_GATE_SLOTS` (an integer from 1 to 8, default 2)
now sets the count: slot 1 and 2 keep their variable names, slots 3.. are
`gate<N>.lock` in `CONTROLLER_GATE_LOCK_DIR` or beside `CONTROLLER_GATE_LOCK`
(`lib.sh` `controller_gate_derived_lock`; the exact rule is in the README). Unset
behaves and prints exactly as before. `ctl-doctor.sh` prints the effective count and
checks every slot lock; `chain-run.sh` needed no code change (it only calls
`gate-run.sh`), its documentation names the count. Tests: `tests/test-gate-slots.sh`
(N = 1, 2, 3, 4 and 8) and the doctor test; hand mutants for both.

Reasoning kept: the DEFAULT stays 2 because the local slots guard the controller's
own devcontainer, which has an 8 GiB memory cap and was OOM-killed once when too
much ran at the same time. The remote hosts already run four weight-based slots
(`CONTROLLER_REMOTE_SLOTS`, a different mechanism), and the fleet daemon's RAM-first
admission is meant to replace static slot counts altogether; this change covers the
interim only.

**Close when.** Done: `git grep -n CONTROLLER_GATE_SLOTS -- scripts/controller` shows
`gate-run.sh`, `ctl-doctor.sh`, the docs and the tests. Open question for the fleet
daemon: retire the static count when its admission exists.

## CTL-37 — a run is ten loose files keyed by a caller name

**Status:** OPEN (filed 2026-11-24).

Generated id, a synchronous `RUN <id>` before `--detach`, `runs/<id>/run.json` plus stream and `last.txt`, one runs dir. *Supersedes CTL-01.*

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H1

## CTL-38 — auto-continued Codex runs lose the final answer

**Status:** FIXED 2026-11-24 (commit
`0c366bf2fa11743281cf4bbcddb0cc981ebba5d1`; filed from the same-day design
review).

A new Codex run used `-o` for `.last.txt`, but manual `resume` and automatic
continuation did not. A reasoning-only first turn therefore left either no final
text or the previous invocation's text, including after the continuation produced
the actual final answer.

`codex-impl.sh` now has one `codex_extract_last_text` function used after the new,
manual-resume and each auto-continue child exits. It takes the last completed
`agent_message` item from that child's JSON stream, replaces `.last.txt`
atomically, and removes an older file when the stream has no final text. The new
run no longer passes `-o`; the child exit and `.done` classification are unchanged.

`check_ctl38_last_text_all_paths` covers `FINAL-A` to `FINAL-B` on resume across a
reasoning-only first turn, automatic continuation, and stale-file removal for a
no-text stream. The wrapper suite also asserts a positive new-run extraction.
A hand mutant that removed the resume extraction was killed by the focused gate
test (`CTL-38 resume did not derive exactly FINAL-B from its stream`).

Review r1 closed two remaining gaps. Commit `93fe8963d` removes the old
`.done` and `.last.txt` before a resume launch and extracts from the current
stream on the EXIT/signal path; its focused test holds a resumed child, verifies
the old text is gone, recreates it once, and then SIGTERMs the wrapper.
Commit `2f52b9793` extracts from this invocation's accumulated `$name.jsonl`
after an auto-continuation, so a later empty attempt does not erase text already
produced by attempt 1.

**Close when.** Done: all Codex exec paths derive `.last.txt` from their own
stream, and the no-text and stale-file cases are tested.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H1

## CTL-39 — routes in about nine places

**Status:** OPEN (filed 2026-11-24).

`routes.toml` plus a local overlay, read by the launchers, job-check, the limits reader and the docs; no effort override.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H2

## CTL-40 — agctl package; bash frozen

**Status:** REJECTED 2026-12-13 — the second half is withdrawn; the first half is delivered and tracked as AGC-6/AGC-11/AGC-13.

The *package* half is right and exists (`agctl` on cli-extended, with `config`, `runs`, `routes`,
`providers`, `capability`, `sources`, `estate`; the `opendesign-accounts` and `ctl-limits` ports are
AGC-11 and still open; skills shipping via `register_skills_verbs` is AGC-13 and still open).

The **freeze** half is measurably not in force and must stop being cited. Measured on
`scripts/controller`, non-test files, since this entry was filed 2026-11-24:

- `+25,665 / −7,274` lines over **346 commits** to non-test controller files; **82 distinct non-test
  files** changed in December alone (`+10,141/−4,598`);
- **54 files exceed a 50-line entry-point budget**, **15 exceed 500 lines** (`pi-ctl/core.mjs` 2,328,
  `h-pi-job.sh` 1,878, `pi-rpc-driver.py` 1,287, `lib.sh` 884);
- files **added after the freeze**: `ctl`, `account-home.py`, `pi-ctl/{core,bridge,extension}.mjs`,
  `pi-rpc-driver.py`, `codex-tmux.sh`, `pi-pidns-bash-worker.sh`, `resume-read.sh`, ten `h-*.sh`;
- nothing enforces it — `tests/test-entrypoints.sh` checks mode bits, not line counts.

**Replacement rule (binding).** No line budget. Instead: (a) new cross-cutting logic goes into `agctl`
Python, not into another bash heredoc; (b) a file may stay bash only while it is *one harness's
execution shim* and owns no decision (route, role, mode, default, allowance interpretation); (c) every
changed file keeps its registered-lane evidence.

Reasoning and the full measurement: `.controller-state/agctl/DECISION-route-selection-and-roles-20261213.md`
section 2. The archive line is recorded when this backlog migrates to `docs/BACKLOG-FORMAT.md`
(`BACKLOG-FORMAT.md:141` makes migration a one-commit, on-first-touch act; P-plat-16 owns it).

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H3

## CTL-41 — ctl-clean treats the symptom

**Status:** OPEN (filed 2026-11-24).

Drop the branch; RG-294/295 plus the assay p23 prune; one-off cleanup after OK.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H4

## CTL-42 — limit note on the launch path

**Status:** PARTIAL 2026-11-24 (commit
`0c366bf2fa11743281cf4bbcddb0cc981ebba5d1`; sol and wrapper wording fixed,
limits-reader and Open Design ordering remain open); filed from the same-day
design review.

The unmerged `ctl-routes-limits-20261118` branch was reviewed as two separable
changes. Its useful route correction was re-applied by hand: `codex-impl.sh`
accepts `sol` with the independent review home, Luna defaults to `$HOME/.codex2`,
and `CODEX_HOME_OVERRIDE` wins for Luna and explicit `CODEX_ROUTE=sol` Codex
launches. `codex-review.sh` deliberately chooses `CODEX_HOME_REVIEW`, which wins
for reviews. The env example, config/consumer docs, and AGENTS.md wording now
name the wrapper rather than a Codex home.

The branch's launch-path limits note, standalone limits reader, reader test, and
detached reader fix were not carried. Tests `route-home-luna`, `route-home-sol`,
both override cases, and the review-route assertion exercise the salvaged
behavior. A hand mutant restoring the Pi Open Design default from `max` to `high`
was killed by the focused gate test.

Remaining open work: make the read-only limits reader consume the planned
`routes.toml` and run registry and cover Pi routes, and make Open Design
`blocked_until` an ordering hint rather than a refusal based on stale local state.

**Close when.** The limits reader has the new sources and Pi coverage, and the
Open Design picker treats local blocking as ordering with the provider's 402 as
authority.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H5

## CTL-43 — live ctx hook untracked, contradicts AG-HANDOVER-PRIORITY

**Status:** FIXED-pending-wiring 2026-11-24 (package P-plat-05): `scripts/controller/hooks/ctx-hooks.py` is a drop-in for the untracked `.controller-state/hooks/ctx.py`. Remaining controller steps: the operator swaps the five hook paths in `.claude/settings.local.json` (path only, mode words unchanged); `.controller-state/hooks/ctx.py` is deleted after one clean day. AGENTS.md "Context pressure ladder" and the controller-handover skill step 7 now name `ctx-hooks.py` (review r1 fix). Swapping drops the live `state-*.json` cadence state, so each live session gets one extra note at its current step.

Wire `hooks/ctx-hooks.py` and delete the copy. Ceiling per model; past the soft threshold, handover, READY, end of turn.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H6

## CTL-44 — HANDOFF is an append-only log

**Status:** OPEN (filed 2026-11-24).

One current file plus an archive, with a generated header. `plan.yaml` gets one `state` key and a schema check; PROGRESS entries move out.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md H7

## CTL-45 — launcher twins

**Status:** OPEN (filed 2026-11-24).

`agctl run --route` with adapters and a shared classifier; the old names become shims.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md M1

## CTL-46 — four readers of run records

**Status:** OPEN (filed 2026-11-24).

`agctl status`/`check`; `check` also flags direct hx.sh/docker/pytest use in implementer streams.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md M2

## CTL-47 — credential loading differs per launcher

**Status:** OPEN (filed 2026-11-24).

Load only the route's `key_var`.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md M3

## CTL-48 — remote-gate local worktree

**Status:** OPEN (filed 2026-11-24).

`--commit <sha>` bundles from the repo; drop `CONTROLLER_REMOTE_GATE_WORKROOT`.

Source: .controller-state/design-review-2026-11-24/controller-tooling.md M4

## CTL-49 — agctl DESIGN behind the operator

**Status:** OPEN (filed 2026-11-24).

Rev 4: slice 1 = registry, handover cycle and hook; finalize/prime second; §8a reduced to one threshold. *Absorbs informal CTL-36, drops the CTL-34 `.env.<name>` rename, folds CTL-35 into run dirs.*

Source: .controller-state/design-review-2026-11-24/controller-tooling.md M6

## CTL-50 — brief house rules

**Status:** OPEN (filed 2026-11-24).

Compile and test via the remote dev container before each commit; contract plus target size; at most 2 review rounds; explicit launch effort until CTL-39; unique run names; resumed runs verified from git until CTL-38.

Source: .controller-state/design-review-2026-11-24/hostobs.md F4; SYNTHESIS.md T14

## CTL-51 — three tree-shipping transports

**Status:** OPEN (filed 2026-11-24).

One shared host runner, home fleetd (`fleet host …` agent + client) for remote-gate, the dev tool, fleetd and the dr runner; carries `.assay/r2-store/<lane>/`.

Source: .controller-state/design-review-2026-11-24/fleetd.md H4; SYNTHESIS.md T11

## CTL-52 — dev container is hostobs-only and admits one job host-wide

**Status:** FIXED 2026-11-24 (package P-plat-02; guide `scripts/controller/docs/DEV.md`).

Generic `scripts/controller/dev` with Python and Rust profiles (`scripts/controller/dev-profiles.toml`). Admission is host-local and memory-PSI-only (host-admission/1: memory `full` avg10 >= 3 waits, bounded by `AGENT_DEV_WAIT_S`, then exit 75); RAM overcommit (finite MemoryMax, large swap) is by design. `gc`, a NOT-EVIDENCE banner, and the hostobs shim.

Source: .controller-state/design-review-2026-11-24/hostobs.md F4; operator 2026-11-24

## CTL-53 — worktree sprawl

**Status:** OPEN (filed 2026-11-24).

43 merged worktrees plus 2 rgw worktrees. One-off removal by exact path after dirty and ignored checks; later `agctl worktrees prune`.

Source: .controller-state/PROGRAM-2026-11-24/PROGRAM.md §5

## CTL-54 — backlogs and SPECs are append-only

**Status:** OPEN (filed 2026-11-24).

`docs/BACKLOG-FORMAT.md` plus `agctl backlog index|check`. Pilot on scripts/controller and mdt-cockpit.

Source: .controller-state/PROGRAM-2026-11-24/PROGRAM.md §6

## CTL-55 — the live-sidecar test waits a fixed wall-clock time

**Status:** FIXED (2026-11-24, P-plat-20: `check_live_snapshot` waits on sidecar progress; the 300 s hang guard is reported as inconclusive).

`tests/test-pi-impl.sh` `check_live_snapshot` polls 100 × `sleep 0.1` (about 10 s of wall clock) for `"tool_in_flight": "bash"` in the `.live` sidecar, which is written every `PI_LIVE_INTERVAL_SECONDS=1` by a process tree started under the same load. On 2026-11-24 the `suite` lane at 0314fdf1b (a docs-only change) failed with `the live sidecar never reported the tool call in flight` while another session's mutation lane loaded the host (load average ~6 on 8 cores). Against the estate rule that verdicts do not depend on host load. Fix: wait on a progress condition instead of a clock, for example until the fake pi's own "tool started" marker exists AND the sidecar has completed at least two write cycles (a sidecar sequence counter), with only a generous outer bound (minutes) that reports "inconclusive under load" separately from "never reported".

Source: suite lane log of 2026-11-24 (run-gate lane `suite`, head 0314fdf1b).

## CTL-56 — P-plat-04 r1 leftovers

**Status:** OPEN (filed 2026-11-24).

- Finding 4: the locale test does not discriminate on glibc ≥2.28 or the
  tester-unified `C.UTF-8` locale; the explicit ASCII digit list is correct, but
  the oracle needs a locale where the old range admits `٣`, or a direct
  validator-list check.
- The CTL-38 fake resume stream has no interim `agent_message` before
  `FINAL-B`, so a first-message-wins extractor could still pass.
- CTL-42's text still cites the Pi `max` mutant, which belongs to the launcher
  effort change rather than the route-salvage item.
- `CODEX_AUTO_CONTINUE` is ASCII-checked in shell and then passed to Python
  `int()`, which accepts Unicode digits; reject those explicitly at the wrapper
  boundary.

Source: P-plat-04 r1 Opus review findings 4 and 9, explicitly deferred by the
controller.

## CTL-61 — P-plat-21 r1 leftovers (resume helpers)

**Status:** OPEN (filed 2026-11-24 from the Opus r1 and r2 reviews `.controller-state/platform/reviews/plat-21-r1-opus.md`, `plat-21-r2-opus.md`; F1-F3, R1 and R2 fixed).

Not blocking, for `compact-resume.sh`, `clear-resume.sh`, `resume-lib.sh` and their tests:
- **B2 prompt limits undocumented:** keep prompt and guidance short (the tmux client refuses a command line over about 16 KiB, "command too long"), no trailing `;` (tmux drops it as a command separator), no leading `/` or `!` (Claude Code treats them as commands) and no trailing `@mention` (Enter accepts the completion). Document in AGENTS.md; consider refusing such input with exit 2.
- **B3 test gaps:** a compact scenario where the spinner appears only after 3 or more idle polls (pins `START_TRIES` and the start-wait loop), a frame with the `Compacting` line 5-6 lines up (pins `FOOT_LINES=6`), and the stub recording the `capture-pane` target (a wrong `-t` survives today).
- **B4 defaults unpinned:** no test pins poll 2 s, idle 900, clear 30, start 60, done 1800 (surviving mutants `IDLE_TRIES 900->5`, `CLEAR_TRIES 30->1`, `poll 2->0.01`, `START_TRIES 60->2`, `$idle_tries` used in place of `$done_tries` in the done wait).
- **B5 missing lib:** `source resume-lib.sh` failing under `set -u` ends as exit 3 "never idle" with nothing sent; use `|| exit 2`.
- **B6 broad shellcheck disables:** the file-wide `disable=SC1091,SC2034,SC2154` in both helpers hides real unused/unassigned variables; run `shellcheck -x` in `tests/run-suite.sh` and narrow them.
- **B7 DESIGN 6a:** a compaction is not a "fresh session" (step 3 framing); the SessionStart[compact] note of section 6.4 ("the handover predates it") will false-alarm on every deliberate compact; `agctl successor <pane> <prompt-file> [--clear]` needs a guidance argument for the default compact mode.
- **B8 self-compaction example** uses the relative `scripts/controller/...` and `>/dev/null 2>&1`: launched from the wrong cwd it fails invisibly after the session has ended its turn. Give an absolute or tools-relative path (the controller tools run from `.worktrees/controller-tools`) and log to a file.
- **B9 fail-open input check:** a pane with NO `❯` row counts as ready (the cleared fixtures depend on it), so a permission or selection menu with an indented cursor could receive our Enter. Measure the real empty row (`❯` plus NBSP) and treat "no input row" as not ready.
- **B10 live smoke before relying on clear-resume again:** neither helper's empty-input check has been observed on a live pane. a plain `capture-pane -p` drops attributes, so dim suggestion text in an empty input box read as typed text (all five live helpers hung on 2026-11-24); the check now captures with `-e` and drops dim runs (stub-tested only). Other dim placeholders after `/clear` or a reverse-video cursor cell are unmeasured. One operator-watched run of EACH helper settles it.
- **B11 type/Enter race:** text the operator types between the third ready check and the send, or during the `type_pause` before Enter, merges into ours; inherent to polling, document it.
- **B12 first-line-empty input:** an input whose first line is empty with text only on continuation lines (Shift+Enter first) reads as empty.
- **B13 timeout classification:** `wait_idle` reports 3 or 5 from the LAST poll only, so a pane that had text for 29 min and was busy at the final poll reports 3 (cosmetic).

Source: Opus r1 review of P-plat-21 at head 4b9563cbd and r2 review at head b2162f3f1.
## CTL-57 — gate-run.sh starts local gates at the memory-PSI stop signal

**Status:** FIXED (2026-11-24, P-plat-20: `gate-run.sh` waits for memory PSI `full` avg10 < 3 after taking a slot, bounded by `CONTROLLER_GATE_PSI_WAIT_S`; exit 75 "not admitted, nothing ran", unreadable PSI exits 75 at once).

**Update 2026-11-27 (operator via main):** the threshold is now memory PSI `full` avg60 >= 10; avg10 spikes are ignored. Still open: one rule for `gate-run.sh`, `dev` host-admission/1 (`full` avg10 >= 3) and `remote-gate.py` (memory `some` / io `full` avg10 > 25); see CTL-62, whose avg10 >= 3 wording predates this decision. The text below records the original defect.

`gate-run.sh` admitted a local gate as soon as one of its slot locks was free. At 07:50Z on 2026-11-24 the cockpit host ran 4 local gates at memory PSI `full` avg10 3-6, above the programme's only stop signal (>= 3). Sessions can be told to stop, but external codex implementers that call `gate-run.sh` mid-run cannot. Same semantics as host-admission/1 of `scripts/controller/dev` (CTL-52, package P-plat-02), so one rule covers both.

Source: vbpub-main-controller, 2026-11-24 07:50Z (cockpit PSI 3-6 with 4 local gates).

## CTL-58 — push-image.sh destroys the host's rollback image

**Status:** OPEN (filed 2026-11-24, routed from vbpub-core / T2 via the main controller).

`scripts/controller/push-image.sh <host> <image:tag>` streams the image and runs `docker load` on the host. When the tag already exists there, docker untags the old image ("The image tester-unified:local already exists, renaming the old one with ID sha256:04ad9c4010f4… to empty string"), and the host keeps no `:prev-*` tag, so a host-side rollback is impossible without re-pushing the old image from the cockpit. Seen 2026-11-24 pushing tester-unified:local = dcaf4222c68d to v1001 and r1002; on the cockpit, `tester-unified/promote-image.sh` kept `tester-unified:prev-20261124b`, the hosts have no such tag.

Wanted: before `docker load`, retag the host's current `<image:tag>` as `<image>:prev-<date>`, never overwriting an existing prev tag (the same rule as `tester-unified/promote-image.sh`); print the kept image id. Test at a fake docker boundary (current tag present / absent / prev tag already present).

Interim rollback path: push `tester-unified:prev-20261124b` from the cockpit.

## CTL-59 — P-plat-02 r2 leftovers (dev tool)

**Status:** OPEN (filed 2026-11-24, from the Opus r2 review of `scripts/controller/dev`, bound to aaa56b27e).

Six small items, none of which blocks the tool:

1. A signal that arrives before the cidfile is written orphans the container: `cleanup` finds no cid, and the background `timeout`/docker client goes on to create and run it with nobody waiting. Bounded by `max_s`; the next call exits 3 "container exists, use dev stop". Fix: with an empty cid, `docker rm -f "$NAME"` (safe under the lock after the exists check) and/or kill the background job.
2. A few host steps still fail with errexit's code 1 or 2 and no `dev: exit 3` line: `rm -rf "$W"`, `rm -rf`/`mkdir` of `.git/hooks`, and the upload `tar -xf - -C "$UP"` in `upload_text`. Wrap them in `step`/`own 3` like the sync steps.
3. `--dry-run` shows the image tag in its argv, while a real run uses the host image id. Say so in DEV.md or print "image id resolved at preflight".
4. The signal test's assertion message "removed only after the client ended" says the opposite of what it checks; reword it.
5. The docker command is built in two places (`build_docker_argv` for dry-run and tests, `container_command_text` for the run), so the read-only `.git` mount had to be added at both and the `dev-git-ro` mutant covers only one. Derive the run text from the arrays.
6. `dev` is 552 lines against DESIGN §0's "~250 lines on top of the moved code": grow in Python (`dev_profile.py`), not in the shell. (This used to cite a CTL-40 bash freeze; CTL-40 is REJECTED, so the reason is the design target, not a line budget.)

## CTL-60 — P-plat-20 r1 leftovers

**Status:** OPEN (filed 2026-11-24, from the P-plat-20 round-1 Opus review; CTL-56 here is P-plat-04's; the older plat-docs-20261124 CTL-56 (remote-gate admission) is now CTL-62 and its duplicate CTL-55/CTL-57 were dropped).

1. `check_live_snapshot` asserts on the third distinct snapshot only; a `tool_in_flight` that decays on idle ticks is caught only by the fourth, the first guaranteed idle tick. Also assert on it (about 1 s).
2. A sidecar that never starts, dies at once or writes to the wrong `--out` is reported after 300 s as `inconclusive: no sidecar progress`. Detect that the held marker exists, the wrapper lives and no pi-live child is left, and fail with a definite message.
3. A host without PSI (`CONFIG_PSI` off, `psi=0`) makes every local `gate-run.sh` exit 75, "retry later" for a permanent condition. ctl-doctor should report PSI readability and the docs should say what to do.
4. `chain-run.sh` reports a `gate-run.sh` exit 75 ("not admitted, nothing ran") as `STOPPED-ON-FAIL: lane exited 75`, which reads like a lane verdict. It needs its own marker.

## CTL-62 — remote-gate admission: ticket held while waiting, not PSI-only, duplicate launches

**Status:** OPEN (filed 2026-11-24; package P-plat-14b; renumbered from CTL-56 when plat-docs-20261124 merged, because CTL-56 is P-plat-04's).

**Update 2026-12-18 — the ticket clause is CLOSED (`64dca4d45`); the other clauses stand.**
The ticket is no longer held while waiting: it is taken per SELECTION PASS and `flock -u`'d
before the sleep and before both `break`s, so one heavy lane can no longer block every other
caller from choosing slots. Witness `test-remote-gate.sh` holds all four slots and requires
`flock -n <host>.admit` to be FREE; measured pre-fix (fails in 75 s) and post-fix (passes the
whole file in 99 s). The witness reads the lock, not a clock — a wall-clock version measured 5 s,
which is the acquire loop's own `sleep 5` — and slot 4 is held by a sibling `bash -c` because a
descriptor opened in the forking shell is inherited by the caller and an inherited copy keeps the
flock.
**Still open here:** (a) the PSI-only admission rewrite this entry describes as the ticket's
successor (`CONTROLLER_REMOTE_SLOTS`/`BUDGET_MB` as no-ops, `mem_admit_ok` PSI-only, the
`remote-gate.sh` header's ticket design retired) — note `remote-gate.py:1033` still admits on
`MemAvailable`, and the wrapper still takes slots, so admission is NOT PSI-only today; (b) the
duplicate live-launch clause; (c) the **per-HOME lock over-admit** (AGC-30): two controller homes
cannot see each other's `<host>.slot*` and can over-admit the same host — that needs a SHARED
coordination point (a lock directory outside `$CONTROLLER_HOME`, or a host-side arbiter), not a
bigger ticket.

Wanted: the admit ticket is never held while waiting; admission is memory-PSI-only (programme rule: memory `full` avg10 >= 3 waits), so `CONTROLLER_REMOTE_SLOTS` / `CONTROLLER_REMOTE_BUDGET_MB` become no-ops, `remote-gate.py` `mem_admit_ok` becomes PSI-only, and its host-side `psi_high` / `--wait-psi` check (today memory `some` > 25 or io `full` > 25) moves to memory `full` avg10 >= 3; the anti-starvation ticket design in the `remote-gate.sh` header is retired with it; a second identical live launch (host + project + lane + sha + args digest) is refused with exit 2. P-plat-34a gives the controller run name a PID before the truncatable lane and host fields and stages each runner output privately; only an invocation's own `meta.json` record is published or read, and a refusal without one says `run record: NOT CREATED`. Duplicate live-launch admission remains open.

Source: P-plat-14b plan; observations in runs rgw-assay-first-release-r2-20261124T054814-v1001 (vbpub-assay) and rgw-r0-r1-20261124T060903-v1001 (vbpub-hostobs).

## CTL-63 — ctl-hygiene.sh B1 cannot see 6 of the 21 tracked backlogs

**Status:** OPEN (filed 2026-11-24, P-plat-22b-C review r1 F4; a spec decision for the controller).

B1 counts an entry as closed only from a `Status:` line (or a closed word in the heading's parentheses). `fleetd` (46 entries), `scripts/debian-rollback` (36) and `vm-lab` (30) use `**State:** DONE|open` instead; `hostobs` (58), `tls-edge` (10) and `truenas/unchained` (10) carry no status line at all. Every entry then counts as open and B1 stays silent, and the `unparsed` report only fires for a file with 0 entries. Cheap fix that keeps the spec's closed-word rule: also report `B1 <path>: unparsed: <n> entries but no Status line` when a file has entries, no Status line and no closed heading. Whether `State:` becomes an accepted alias for `Status:` is the controller's call.

## CTL-64 — ctl-hygiene.sh B1 reads the script's own checkout, the state comes from the main checkout

**Status:** OPEN (filed 2026-11-24, P-plat-22b-C review r1 F6).

`ctl-hygiene.sh` resolves `state_dir` to the main checkout's `.controller-state` but leaves `repo` at the checkout that holds the script. Run from a lagging worktree such as `.worktrees/controller-tools`, B1 reports stale backlog numbers beside fresh state numbers. Fix: resolve the default `repo` to the main checkout too (`${common%/.git}`), or say in the header that B1 follows the script's checkout.

## CTL-65 — the same-user implementer can edit the Pi signal guard for later commands

**Status:** BY DESIGN (filed 2026-11-27; controller and main ruling on P-plat-26d H2).

The extension, Python bootstrap, Bash worker, and launcher live in the
controller checkout writable by the implementer. The bootstrap runs Python
interpreter startup before bwrap with `-I -S`, which ignores `PYTHON*`
interpreter settings and skips site initialization; its original environment
is still passed through to the command. The guard prevents accidental signal
commands from an agent using the current launch path, but it does not stop a
same-user agent from editing those files and changing how a later command
starts. This is a documented limit, not a tamper-resistance guarantee.

No stronger same-user protection is part of P-plat-26d. If that guarantee is
needed later, the enforcement assets must be installed somewhere the agent UID
cannot modify and mounted or owned read-only to that UID.

Source: P-plat-26d final safety review H2; controller and main ruling, 2026-11-27.

## CTL-66 — remote-gate admission line prints `slice_oom_kill_delta=-1` for "could not read"

**Status:** OPEN (filed 2026-11-27 by vbpub-core on main's request). Do not fix with this entry.

Run rgw-r2-20261127T021120-v1001 (cmru `r2`, shard 1) ended with `admission: weight=2048MiB slots=1/8 slice_oom_kill_delta=-1`. A counter delta cannot be negative. Read from `scripts/controller/remote-gate.sh`: `oomd` starts at `-1` and is replaced only when both readings of the `dev-gates.slice` `oom_kill` counter are non-negative integers; `oom_kill()` prints `-1` when the identity check or the probe fails. So `-1` is most likely the "unreadable" sentinel (not established for this run: the two readings are not logged). It is also indistinguishable from a real difference of -1, which a recreated slice could produce. Wanted: print an explicit `unknown` with the reason (which reading failed), and report a decreased counter by name instead of subtracting.

## CTL-67 — P-plat-26d review follow-ups: guard test gaps and the missing mutant file

**Status:** OPEN (filed 2026-11-27 by vbpub-platform on main's request).

From the static delta review of P-plat-26d:

- No mutant covers the Bash startup-hook stripping in `pi-pidns-bash` or `sanitize_bash_child_environment`, and the continuation leg of that check in `tests/test-pi-impl.sh` ignores the launch status and counts no invocations, so it can pass without a launch.
- The live PID namespace check is skipped in the gate image (no `/usr/bin/bwrap`): add bwrap to the image, or record one `PI_PIDNS_TEST_FOCUS=live` run in a capped container that has it. `CHANGES.md` names only the "gate forbids user namespaces" skip.
- `tests/test-wrappers.sh` still sends `kill -TERM` to a process group, against the exact-recorded-PID rule.
- `tests/test-mutations.sh` must report ERROR, not KILLED, when any mutant's target file is missing. Today only the three pi override variables are covered.

## CTL-68 — P-plat-35 review follow-ups: queue progress and the missing runner mutant file

**Status:** OPEN (filed 2026-11-27 by vbpub-platform on main's request).

From the static re-review of P-plat-35 (head `eaabf89ea`), two Low findings:

- `PROGRESS:` lines print only from `expect_killed`, which no longer blocks. All of them appear at submission with `reaped=0`, and `mutation_runner_finish`, where nearly the whole run happens, prints none. Call `mutation_runner_progress` after each reap in `finish`.
- A missing or misspelled `CONTROLLER_MUTATION_RUNNER_SCRIPT` in `tests/test-mutation-runner.sh` fails at `source`, exits 1 and is counted as KILLED. Not live at that head (all names match). Print the `ERROR: unreadable override` line, exit 2, and add the variable to the override `case` in `tests/mutation-runner.sh`.

## CTL-69 — Pi automatic compaction summary grows without bound and omits older in-flight status

**Status:** OPEN (filed 2026-11-27 from the P-plat-PICTL closure review; Medium, M1). FILED, NOT FIXED.

`core.mjs` copies `preparation.previousSummary` into each automatic compaction summary in full. Repeated compactions therefore grow the retained summary without a bound. The transcript excerpt is bounded to the latest 32 messages, so in-flight status mentioned only in older messages can disappear.

**Proposed minimal fix:** enforce a fixed summary budget while explicitly carrying the current in-flight list and identifiers forward. Add a test that performs consecutive automatic compactions with a long previous summary and verifies the bound and retained in-flight state.

**Where:** `scripts/controller/pi-ctl/core.mjs:1295-1331` at review head `46ecf967cf0e4b87c1283063d8cfc6321f2eb984`.

**Acceptance test idea:** pass a long previous summary through multiple automatic compactions; each returned summary stays under the budget and retains the current in-flight identifiers even when their source messages predate the latest 32-message excerpt.

## CTL-70 — remote-gate's ssh argv must always carry `IdentityAgent=none`

**Status:** OPEN (filed 2026-11-28 on the main controller's order).

Since about 2026-11-28T00:01Z the forwarded VS Code ssh agent made every ssh from the controller hang. The workaround is `-o IdentityAgent=none` in the local controller hosts file, which another hosts file or a new host entry would not carry. Hand-written ssh needs `env -u SSH_AUTH_SOCK`.

**Proposed minimal fix:** add `-o IdentityAgent=none` where the ssh argv is built (`controller_host_argv`, `scripts/controller/lib.sh:417`, used by `remote-gate.sh:127`), whatever the hosts file says, and check the other ssh callers of that helper.

**Acceptance test idea:** with a fake hosts file that has no `IdentityAgent` option, the recorded ssh argv still contains `-o IdentityAgent=none` exactly once.

**Also in scope (added 2026-11-28 on the main controller's order): ssh inside `pi-pidns-bash`.** In the wrapper's user namespace root-owned files show as uid 65534, so ssh stops with `Bad owner or permissions on /etc/ssh/ssh_config.d/20-systemd-ssh-proxy.conf`. This broke `scripts/controller/dev ... test` in a pi implementer job. The local workaround is `-F <empty user-owned file>` in the controller hosts file's ssh argv.

**Proposed fix:** `controller_host_argv` always adds `-F <empty user-owned file>` as well as `-o IdentityAgent=none`.

**Acceptance test idea:** `test-pi-ctl` runs one ssh dry check through `pi-pidns-bash`.

## CTL-71 — a claimed inbox message can be lost when pi aborts before persistence

**Status:** OPEN (filed 2026-11-28 from P-plat-PICTL-FIX F1b). The controller
cannot distinguish a still-queued custom message from one dropped by Escape or
another abort while the same pi session runtime remains live. At each
`agent_end`, it logs and queues a one-line notice when a processing claim has no
persisted pi entry: `N inbox message(s) claimed but not confirmed; restart or
ask the sender to resend`. The notice does not start a turn, and the durable
claim is not re-injected into the live queue. Restarting the session runtime
replays the claim; otherwise the sender may resend after checking its id.
The same notice can also be sent by the idle-observation path. A later
`agent_end` sends it again while the claim remains unconfirmed; this is BY
DESIGN per the rule, “At each agent_end, the harness logs it to the event log
and injects a one-line notice.”

optional: repeat the notice only when the claimed set changes.

**Where:** `scripts/controller/pi-ctl/core.mjs` claim reconciliation and the
fake-pi queue model in `scripts/controller/pi-ctl/test-core.mjs`.

**Close when:** pi exposes a reliable way to prove the accepted copy was
dropped without risking a duplicate in its live queue, with a gate test for
abort loss and no notice-triggered turn loop.

## CTL-79 — pi-ctl-send has a symlink scan check-then-use window

**Status:** KNOWN LIMIT (accepted 2026-11-28 by main). `pi-ctl-send.sh` checks
the state path for symlinks, then uses it later for `mkdir`, `mktemp` and
`mv`. A same-uid writer could swap a path component between those operations.
This is accepted because a same-uid writer can write directly into the inbox
anyway.

**Where:** `scripts/controller/pi-ctl-send.sh` symlink scan and inbox writes.

## CTL-72 — self-compaction waits for `agent_end`

**Status:** OPEN (observed 2026-11-28; filed from P-plat-PICTL-FIX). The
controller checks its token threshold only at `agent_end`. A model run that
continues without ending its turn therefore delays self-compaction.

**Where:** `scripts/controller/pi-ctl/core.mjs` self-compaction lifecycle hooks.

**Close when:** the extension can request compaction at a supported safe point
while a long-running turn remains active, with a fake-pi test proving it does
not interfere with the active run.

## CTL-73 — post-compaction resume readback supports only topic roles

**Status:** OPEN (filed 2026-11-28 from P-plat-PICTL-FIX). The completion
message directs every role to `scripts/controller/resume-read.sh <role>`, but
that helper works only for the topic roles.

**Where:** `scripts/controller/pi-ctl/core.mjs` compaction completion message
and `scripts/controller/resume-read.sh` role handling.

**Close when:** every supported controller role has a correct bounded readback
path after compaction, with a test for each role class.

## CTL-74 — shutdown leaves stopped monitors in their state files until restart

**Status:** OPEN (observed 2026-11-28; filed from P-plat-PICTL-FIX). A monitor
stopped during session shutdown remains listed in `monitors/<name>.json` until
the next session start reconciles the monitor state.

**Where:** `scripts/controller/pi-ctl/core.mjs` monitor shutdown and recovery.

**Close when:** shutdown removes or marks every stopped monitor in durable state
before the extension returns, with a fake-pi test that reads the state before
any subsequent start.

## CTL-75 — pi-ctl-send derives the repository from the caller's working directory

**Status:** OPEN (filed 2026-11-28 from the P-plat-PICTL-FIX review; Medium).
The outside-repository guard searches upward from `$PWD`. A caller launched from
outside a checkout can point `PI_CTL_ROOT` into that checkout without the guard
discovering the repository.

**Where:** `scripts/controller/pi-ctl-send.sh` repository-root check.

**Close when:** the repository boundary comes from a trusted source independent
of the caller's working directory, and a test invokes the sender outside the
checkout with its state root inside that checkout and verifies no write.

## CTL-76 — pi-ctl-send stages stdin without a bound

**Status:** OPEN (filed 2026-11-28 from the P-plat-PICTL-FIX review; Medium).
The sender copies all stdin to a temporary file before measuring it against
`PI_CTL_MAX_SEND_BYTES`; an oversized or endless stream can consume unbounded
disk space or wait indefinitely before refusal.

**Where:** `scripts/controller/pi-ctl-send.sh` stdin body staging.

**Close when:** staging reads no more than the configured maximum plus one byte,
refuses overflow promptly, and an oversized-input test proves the temporary
file's size is bounded.

## CTL-77 — pi-ctl-send ignores inbox chmod failure

**Status:** OPEN (filed 2026-11-28 from the P-plat-PICTL-FIX review; Medium).
The sender suppresses errors from setting the inbox directory to mode 0700 and
can publish while an existing directory retains wider permissions.

**Where:** `scripts/controller/pi-ctl-send.sh` inbox permission setup.

**Close when:** a chmod failure refuses publication and the directory mode is
verified as 0700 before the message is published.

## CTL-78 — fake pi queues triggerTurn:false notices differently from pi 1.6.0

**Status:** OPEN (filed 2026-11-28 from the P-plat-PICTL-FIX review; Medium).
The fake puts F1b `triggerTurn:false` notices into its follow-up queue. Pi 1.6.0
appends such a notice to the session immediately when idle and defers it to the
end of the active run when streaming, without creating a follow-up turn.

**Where:** `scripts/controller/pi-ctl/test-core.mjs` fake `sendMessage()` model.

**Close when:** the fake models immediate idle persistence and the streaming
pending-custom-message path, with an assertion that the notice is persisted and
does not start a turn.

## CTL-80 — compact-resume can paste `/compact` and resume without a compaction

**Status:** FIXED 2026-11-28 (P-plat-CTL80 r3). The command prefix and guidance are sent separately; all long literal text is chunked at Unicode-safe boundaries, and the resume prompt is withheld unless a changed receipt from the session's `SessionStart(compact)` hook is observed. When known, the receipt's session id must match the explicit expected id or the caller's id when `TMUX_PANE` matches the target; without a known id, any changed pane receipt is accepted, so a different session sharing that pane can confirm. Spawned sessions do not write receipts. A missing or mismatched receipt with an idle pane exits 8; a pane that remains busy is bounded by `DONE_TRIES` and exits 4. Live pane behavior remains for the controller's smoke check.

Filed 2026-11-28, reported by main; High. At about 11:28Z on
pane `%13` both the `/compact <guidance>` line and the resume prompt arrived in
Claude Code as pasted content. `/compact` did not run as a command, and the
script sent the resume prompt as if the compaction had finished. The same script
worked at 03:59Z on that pane.

**Observed:** the failed run (`main-compact35`) had a guidance file of 988
characters and a prompt of 983; the working run (`main-compact34`) had 698 and
709. Run files are in `~/controller/successor-runs/`; no `main-compact35`
compact log was found there. Likely cause, not verified: the single long
`tmux send-keys -l` in `resume-lib.sh` `send_text` is treated as a paste above
some length.

**Where:** `scripts/controller/resume-lib.sh` `send_text`;
`scripts/controller/compact-resume.sh`, which now requires a changed per-pane
receipt written by `ctx-hooks.py` on `SessionStart(compact)` before it can send
the resume prompt.

The tests pin the separate command prefix, bounded chunks (including multibyte
text and a semicolon at a potential boundary), no-prompt exit 8 without a changed
receipt, and empty-guidance submission. The live pane check is still required
before relying on the new typing behavior. The pane's session must run the
checkout's compact SessionStart hook; otherwise the compact may finish without a
receipt and the helper will safely exit 8.

## CTL-81 — a fresh pi session takes a stale monitor notice as its goal

**Status:** FIXED 2026-11-28 (P-plat-CTL80). The monitor notice is skipped by the PRIME/goal hook; the next real prompt becomes the saved goal and consumes PRIME once. Monitor state is stored per role. A `--fresh` start after an earlier
session of the same role injects that session's `monitor-restart` notice as the
first message. It starts a model turn without any prompt, and the PRIME/goal
step saves the notice as `pi-ctl-original-goal`. A role with no earlier pi state
is not affected. Related: CTL-74.

**Where:** `scripts/controller/pi-ctl/core.mjs` monitor restart notice and
original-goal capture.

The fake-pi test pins the monitor notice, next real prompt and one-shot PRIME
behavior. The live-pi side remains for the controller's smoke check.

## CTL-82 — an IDE selection chip is mistaken for typed input

**Status:** OPEN 2026-11-28; pre-existing on main. Severity: Medium.

An IDE-connected Claude Code pane with an editor selection displays a coloured
(not dim) `[⧉ N lines selected]` chip in an otherwise empty input row.
`pane_state_of` reads the chip as typed text, so the resume helpers wait until
they exit 5 instead of typing over the selection.

**Evidence:** `/workspaces/vbpub/.controller-state/platform/smoke/evidence-20261128-ctl80/frame-ide-chip.ansi`
(Claude Code 2.1.332).

## CTL-83 — no test for an invalid expected compact session id

**Status:** OPEN 2026-11-28. Severity: Low.

`compact-resume.sh` exits 2, sending nothing, when the expected session id
(`COMPACT_RESUME_SESSION_ID`, or the self-launch `CLAUDE_CODE_SESSION_ID`)
contains characters outside `[A-Za-z0-9-]`. `tests/test-compact-resume.sh`
has no case for that refusal.

## CTL-84 — a job launched from a pi bash call dies when the call ends

**Status:** FIXED 2026-11-28 (detached `start_job`, owner identity and liveness,
tests, docs). Found by the hostobs pi pilot. Severity: Medium.

A child started from a pi bash tool call (observed with `codex-impl.sh`, also
under `setsid`) dies when the call returns. `pi-pidns-bash-worker.sh` runs each
call under `bwrap --unshare-pid --die-with-parent`, so a new session does not
leave the call's PID namespace.

**Resolution.** The pi-ctl `start_job` tool launches only `codex-impl.sh`,
`pi-impl.sh`, or `pi-review.sh` from the controller's own directory, with the
validated arguments and route/effort environment. It detaches the process,
closes the controller session-lock descriptor, logs to `<run>.launch.log`, and
has no `start_job` runtime cap or stop tool for Codex and pi implementer jobs.
`pi-review` keeps `PI_REVIEW_MAX_SECONDS` (default 7200) and
`PI_REVIEW_MAX_STREAM_BYTES` (default 268435456 bytes), and stops its review
when either limit is exceeded. The tool returns after the owner record changes,
or reports an early exit / 30-second preflight. A live session receives one
`pi-ctl-job` completion notice; after restart, use
`job-check.sh '<run>' '<worktree>' '<route>' [ '<report>' ]`.

Codex launches run through `pi-pidns-bash`. Pi launchers run directly because
the wrapper cannot be nested: the attempted nested `bwrap` fails opening
`/proc/10/ns/ns` with exit 125. `pi-impl.sh` performs its own wrapper preflight
and starts the agent's bash calls inside that wrapper.

**Closed when.** `start_job` is registered, the owner record holds the
procfs-visible pid and start ticks, `job-check.sh` recognizes an outer procfs
owner that `kill -0` cannot reach, and fake-pi tests pin the launcher and
completion contract.

## CTL-85 — controller.local.env and launcher-specific start_job precedence

**Status:** BY DESIGN 2026-11-28 (main decision); severity: known limit.

`controller_init` sources `controller.local.env`, but field precedence depends
on the launcher. `codex-impl.sh` sources it after launch setup, so a local
`CODEX_ROUTE` wins over an inherited or `start_job` route. `pi-impl.sh` restores
nonempty caller `PI_ROUTE`, `PI_MODEL`, `PI_THINKING`, and `PI_SESSION_DIR`; a
caller-set `PI_EXTRA_ARGS` or `PI_RUN_MODE` wins even when empty. When those
values are absent (or empty for the first four fields), the local file can
supply them. `pi-review.sh` passes its account-derived `PI_ROUTE` explicitly
and sets `PI_RUN_MODE=review` and `PI_EXTRA_ARGS=''`, which win for that child.
The launcher documentation records these distinctions.

**Where:** `scripts/controller/lib.sh` (`controller_init`) and launcher docs.

## CTL-86 — `start_job` prints a `job-check.sh` command with the requested Codex route

**Status:** OPEN; severity: medium.

`start_job` builds its printed `job-check.sh` command from the requested route
(`params.route`, defaulting to `luna`). `codex-impl.sh` then sources
`controller.local.env` through `controller_init`, where a configured
`CODEX_ROUTE` can replace that route. The printed command can therefore select
the wrong route-specific completion expectation for the launched run.

**Where:** `scripts/controller/pi-ctl/core.mjs` (`start_job` response) and
`scripts/controller/codex-impl.sh` (`controller_init` route precedence).

## CTL-87 — pi implementers got no yield block unless the controller pasted one

**Status:** FIXED 2026-11-29 (P-plat-CTX item 1). Found by the platform
controller. Severity: Medium.

The voluntary-yield rule for a `deepseek-pi` implementer (experiment E-021)
lived in an UNTRACKED controller file (`$CONTROLLER_HOME/.controller-state/...`
blocks), and the controller pasted it into the brief by hand. A launch whose
controller forgot it therefore had no yield contract at all. Observed
2026-11-29: an implementer ran 538 turns with no yield block, auto-compacted at
302k of a 328k window and spent a third of its reads re-reading the compacted
context. `pi-impl.sh` already appended the mode's rule paragraph to every
prompt, so the same mechanism was available and was not used.

**Resolution.** `implementer-yield-block.md` is tracked beside the wrapper and
`pi-impl.sh` appends it, rendered for this run name, to the first prompt AND to
the EMPTY-COMPLETION continuation prompt of every implementer launch. Review
mode never carries it. Rendered placeholders: the run name, its priming-brief
path `<runs-dir>/<name>.prime.md`, its gauge `<runs-dir>/<name>.live`, and the
two thresholds `E021_SOFT` (default 120000) and `E021_HARD` (default 250000).
Both must be positive integers, soft must not exceed hard, and the block file
must be readable: each is refused with exit 2 before the run name is claimed,
so a refusal leaves no evidence behind. Every pattern replacement is quoted
(`${var//pattern/"$value"}`): bash 5.2 expands an unquoted `&` in a replacement
to the matched text, and a run name or runs directory may contain one.
A prompt that already renders THIS run's block is not appended twice (the
wrapper says so); a block naming another run is left visible and this run's is
appended, so the mismatch cannot hide. `<run>.prime.md` joins
`controller_run_record_extensions`: a new-mode launch of a name with an old
priming brief refuses it and `CONTROLLER_RUN_FORCE=1` retires it into
`retired/`. `implementer-successor-block.md` is the tracked successor template
(section 2 of block v4, adjusted for the block now arriving at the END of the
prompt), and `BRIEF-TEMPLATE.md` section 9 states the controller procedure:
brief shape, no turn cap, the thresholds, the yield line, the successor command
and the STALL-only stop backstop.

**Where:** `scripts/controller/pi-impl.sh` (block preflight and prompt
assembly), `scripts/controller/lib.sh` (`controller_run_record_extensions`),
`scripts/controller/implementer-yield-block.md`,
`scripts/controller/implementer-successor-block.md`,
`scripts/controller/BRIEF-TEMPLATE.md` section 9,
`scripts/controller/tests/test-pi-impl.sh` and
`scripts/controller/tests/mutate-sources.py`.

**Closed when.** The rendered block is present on both prompts of an
implementer launch and absent from a review, the own-run dedupe holds, each
refusal exits 2 before the name is claimed, an old priming brief is a run
record, and every added mutant (append dropped, appended in review mode,
continuation dropped, file refusal dropped, threshold guard dropped, soft/hard
order dropped, own-run dedupe dropped or keyed on the wrong run) is killed by
the focused case that covers it.

## CTL-89 — the yield block handed the agent a gauge file, and pi defaulted to `max` thinking

**Status:** FIXED 2026-11-29 (P-plat-CTX item 2). Found by the operator
(measured runs spent most of their output on reasoning and ran for hours).
Severity: Medium.

Two costs in the same instrument. (a) `implementer-yield-block.md` named the
run's own `<runs-dir>/<name>.live` JSON file as "your gauge" and told the agent
to read `latest_total_tokens` from it once at each boundary, once after each
test or gate run and otherwise about every 25 tool calls. Context size already
arrives as the harness's `[context]` notes added to tool results, so each of
those reads was one command bought for a figure the agent already had. (b)
`pi-impl.sh` launched every implementer at `thinking=${PI_THINKING:-max}`, the
largest reasoning budget the routes offer; a measured implementer run spent
most of its 120000-token output on reasoning and ran for hours.

**Resolution.** The block's intro no longer names a gauge, and the `Gauge:`
paragraph and its two bullets are replaced by one `Context size:` paragraph:
the harness tells the agent in `[context]` notes, it must not read any gauge or
run file for the figure, and `gauge=` in the YIELD line is the last figure such
a note gave it. `@E021_SOFT@` and `@E021_HARD@` are unchanged. `pi-impl.sh` no
longer renders an `@E021_LIVE@` placeholder (the placeholder is gone from the
block, so a leftover replacement would be dead code), while the own-run dedupe
literal it compares (`Your run name is <name>, your priming-brief path is
<runs-dir>/<name>.prime.md`) still occurs verbatim in the rendered block. The
wrapper's thinking default is `high`; what was meant to win over it is a
`PI_THINKING` from a caller, one from `controller.local.env`, or `start_job`'s
`effort` argument. That precedence sentence is NOT true as written: the caller's
value loses to `controller.local.env` (see CTL-92). `pi-review.sh` sets only
`PI_ROUTE` and `PI_REPORT`, so a review takes the same
`high` default: reviews run at `high` too (P-plat-CTX item 2, rule of 2026-11-29).

**Where:** `scripts/controller/implementer-yield-block.md`,
`scripts/controller/pi-impl.sh` (the `@E021_LIVE@` replacement and
`thinking=${PI_THINKING:-high}`), `scripts/controller/controller.local.env.example`,
`scripts/controller/README.md`, `scripts/controller/BRIEF-TEMPLATE.md` section
9d, `scripts/controller/docs/CONFIGURATION.md`,
`scripts/controller/docs/DESIGN-GUIDE.md`, `scripts/controller/tests/test-pi-impl.sh`
(the renamed `check_pi_default_thinking_high`, the rendered-block assertions)
and `scripts/controller/tests/mutate-sources.py` (the `pi-default-thinking`
mutant now mutates `high` -> `max`). `scripts/controller/tests/test-pi-review.sh`
has the review-default case.

**Closed when.** The rendered block names no `<run>.live` path and states the
`[context]` note as its source, the wrapper's default argv carries
`--thinking high`, an explicit `PI_THINKING` still reaches pi unchanged, a review
whose `controller.local.env` names no `PI_THINKING` launches with
`--thinking high`, and the `pi-default-thinking` mutant is killed by the focused
`default-thinking` case in `tests/test-mutations.sh`.

**Not true as written (2026-11-30):** the precedence sentence above. See CTL-92
for the observed behaviour and the recorded decision.

## CTL-90 — remainders of the pi context extension (CTL-88)

**Status:** OPEN 2026-11-29 (closure review of CTL-88); severity: low unless noted.

- Medium: an invalid `context-policy.json` or `E021_SOFT`/`E021_HARD` is found only
  inside pi, after the run name is claimed. `pi-impl.sh` now validates the two
  THRESHOLDS (`soft_tokens`/`hard_tokens` when the variables are unset) before
  the claim; the rest of the policy is still checked only inside pi.
- No successor start; review runs get no context notes.
- No mutation targets for `pi-ctx-extension.js`, its `-e` argument or its preflight.
- No test ties `docs/CONFIGURATION.md`, `docs/CONSUMERS.md` and the design heading
  to the extension's fields and example values.
- No load-time bound relating the grace and blocked counts to the window reserve.
- The compaction cancel is tested against a fake pi only; no live run has been
  driven to the hard limit.
- The variables keep the experiment's `E021_` names beside `PI_CTX_*`.
- `tests/fixtures/README.md` has no rows for the two `pi-ctx-blocked*` fixtures.
- The backlog row about run records repeats the extension list that
  `controller_run_record_extensions` defines.
- L1 (CTL-88 review): `job-check.sh:4-5` opens "Completed pi runs carry their
  terminal class in `.done` and in the stream", which its own `CONTEXT-BLOCKED`
  entry (`:13-15`, "Only `.done` shows it") contradicts. Smallest fix: "...in
  `.done`; most also show it in the stream".
- L2 (CTL-88 review): the record-list loop at `pi-impl.sh:1167-1169` swallows a
  failing `controller_run_record_extensions` through its process substitution
  (fail-open: an empty `existing` launches as if the name had no evidence).
  Smallest fix: capture the function into a variable with `|| exit 2` and loop
  over that, or share the checked helper `lib.sh:246-251` already uses.
- L4 (CTL-88 review): no docs check asserts `CONTEXT-BLOCKED`, although
  `README.md`, `CHANGES.md`, `docs/CONSUMERS.md`, `docs/DESIGN-GUIDE.md` and
  `pi-impl.sh` all name it; the docs focus in `tests/test-pi-impl.sh` asserts
  only the pre-existing classes.
- Medium (pre-existing, not introduced by CTL-88): `job-check.sh` prints
  `JOB-CHECK: green` for `EXIT=0 OUTCOME=NO-REPORT` when the caller passes no
  report path (`pi-impl.sh` writes that marker with the settled exit 0). Make
  the marker's class authoritative: red unless `OUTCOME` is
  `SUCCESS`/`UNCOMMITTED`/`CODE-EXIT`/`REVIEW-BUDGET`, keeping the stream check
  as the corroborating reader.
- `job-status.sh:336-350` and `ctl-status.sh:93-95` show a `CONTEXT-BLOCKED` run
  as `FINISHED EXIT=0 OUTCOME=CONTEXT-BLOCKED` without leading the row with the
  class, because only the four `REVIEW-*` words are promoted; one line each
  would make the three readers agree on the rule they already share.

**Where:** `scripts/controller/pi-ctx-extension.js`, `pi-impl.sh`, `tests/`.

## CTL-91 — remainders of the review of P-plat-CTX items 1+2

**Status:** OPEN 2026-11-29 (review of `59006efce`); severity: Low. Every item is
in tracked docs or in the yield-block machinery; none blocks the yield rule.

- **L2** — the documented successor command renders `@E021_PRED_PRIME@` with an
  UNQUOTED `sed` replacement (`BRIEF-TEMPLATE.md:203`), while `pi-impl.sh` quotes
  precisely because a runs directory may contain `&` (same shape in the ledger's
  `e021_render`).
- **L3** — the "replacements are quoted because bash 5.2 expands an unquoted
  `&`" claim is untested: `assert_yield_block` (`tests/test-pi-impl.sh:499-536`)
  repeats the wrapper's own substitution and no case uses a runs directory with
  `&` or a space, so reverting to unquoted would survive.
- **L5** — `<run>.prime.md` in the shared record list makes a leftover brief
  refuse a REVIEW launch of that name too (`pi-impl.sh:1158-1170`), while a Codex
  launch of the same name does not refuse it (`codex-impl.sh:131` still tests
  only `done jsonl err`): one rule, two behaviours.
- **L7** — the block is read at the point of use with a tolerated failure
  (`pi-impl.sh:1326`, `|| :`), so a block file that becomes unreadable after the
  pre-claim check yields an implementer prompt with no yield section and a
  normal `.done`; the rule file has the same pre-existing shape.
- **L9** — the cited experiment record still defines the E-021 arms as
  "thinking (`max`, the pi-impl default, `pi-impl.sh:192`)", wrong in both the
  value and the line.
- **L10** — `BRIEF-TEMPLATE.md:182` makes a HARDCODED absolute path into an
  operator's private state dir a mandatory step, so the step cannot run for any
  other controller or checkout.
- **L11** — `BRIEF-TEMPLATE.md:242` reads the digest with `jq` and `|| echo 0`,
  so a host without `jq` degrades to a wait that only ends on `.done`, while
  `job-status.sh` reads the same `.live` without it.

**Where:** `scripts/controller/BRIEF-TEMPLATE.md`, `tests/test-pi-impl.sh`,
`pi-impl.sh`, `codex-impl.sh`, `nyxloom/docs/design-context-lifecycle-experiments.md`.

## CTL-92 — a caller's launch variable loses to `controller.local.env`

**Status:** OPEN 2026-11-30 (findings M1 of the 2026-11-30 delta review); Medium.
Decision recorded, code fix not done: the caller's NON-EMPTY value wins.

`lib.sh:18-30` sources `controller.local.env` with `set -a` in `controller_init`
and restores only `CONTROLLER_RUNS_DIR`/`CONTROLLER_RUN_TOKEN` (`:24-30`), so a
variable that file ASSIGNS replaces the caller's exported value (observed: a
caller's `CONTROLLER_LOGS_DIR`). `pi-review.sh:116` calls it and restores no
caller `PI_THINKING`/`PI_MODEL`/`E021_*`, so `PI_THINKING=max pi-review.sh ...`
and `start_job` `effort: max` launch `--thinking high` while
`controller.local.env.example:53` names that value. `pi-impl.sh` restores a
caller's `PI_ROUTE`, `PI_MODEL`, `PI_THINKING`, `PI_SESSION_DIR` (`:212-215`
captured, `:242-245` restored) and — only when the caller SET it, empty included
— `PI_EXTRA_ARGS` (`:216-221`/`:250`) and `PI_RUN_MODE` (`:222-224`/`:256`), but
not `E021_SOFT`/`E021_HARD`. `pi-ctl/core.mjs:1129-1135` passes `effort` as the
child's `PI_THINKING`, so it ranks as the caller, not third. The same shape
reaches the gate allow-list: `remote-gate.sh:28` calls `controller_init` before
`:98-100` reads `CONTROLLER_REMOTE_GATE_HOSTS`, and
`controller.local.env.example:59-60` tells the operator to set that variable in
the local file, whose value then replaces a `CONTROLLER_REMOTE_GATE_HOSTS="v1001
r1002"` prefix — a local list without `r1002` refuses the documented fallback
host. **False because of this:** `CHANGES.md:17`, `pi-review.sh:82-87`,
`README.md:613-615`, the CTL-89 resolution and row (now marked there).
Fix: restore from a copy taken before the `set -a` source, or fail loudly. Also
cite `README.md:169` (an exported `E021_SOFT`/`E021_HARD` "wins") as the same
unqualified claim.

## CTL-93 — remainders of the 2026-11-30 review of `59006efce..c9f459ae6`

**Status:** OPEN 2026-11-30; Low. Lines are checked against this package's head;
the 9b sentence this package fixed is not repeated.

- **L1** — "an unusable policy file refuses the launch before the claim" is false:
  `CHANGES.md:21`, `BRIEF-TEMPLATE.md:162-164`, `docs/CONSUMERS.md:178-179`,
  `README.md:171-174`, `pi-impl.sh:868-870` (both variables exported → invalid JSON
  passes the preflight and fails inside pi after the name is claimed). The code
  gap is filed as CTL-90; the sentences contradict `docs/CONFIGURATION.md:98-101`.
  Its second failure case is unchanged by that gap: with both variables exported
  a bad `step_tokens` or a missing `texts.how` text always passes the preflight.
- **L2** — `docs/CONFIGURATION.md:100-101` ("an invalid other field or a bad variable
  fails the run there"): a bad `E021_*` is now refused before the claim, so no
  `ERROR` marker and no used-up name follow.
- **L3** — `CHANGES.md:21` says prompt and enforcement "cannot disagree", but only
  `PI_CTX_RUN`/`PI_CTX_PRIME` are exported (`pi-impl.sh:1347`) and the extension
  re-reads the policy: a mid-run edit leaves a continuation with the old numbers.
- **L4** — `pi-impl.sh:823-825` ("`-` and not `:-` on both") describes a removed
  expansion; the code uses `${E021_SOFT+x}` (`:877`).
- **L5** — `docs/CONSUMERS.md:180-181` and `BRIEF-TEMPLATE.md:178-179` say a yield
  ends `NO-REPORT`/`UNCOMMITTED`, `docs/CONSUMERS.md:401` says
  `SUCCESS`/`UNCOMMITTED`: `classify_run` gives `NO-REPORT` only with a named missing
  report (`pi-impl.sh:1567`) and `SUCCESS` otherwise (`:1569`).
- **L6** — `BRIEF-TEMPLATE.md:189-190` claims a REJECT for headings "not in
  order"; `check-prime` (`e021-pi-measure.py:167-170`) checks size and one
  occurrence only, not order.
- **L7** — `tests/test-pi-impl.sh:9-17` does not unset `E021_SOFT`/`E021_HARD`, so an
  exported value breaks the 120000/250000 and policy assertions and launches the
  `policy-zero`/`policy-text` cases.
- **Beyond the questions** — `BRIEF-TEMPLATE.md:229-230` needs the last
  `[context]` note for the stall backstop, which 9g's counts-only reading
  (`:237-250`) cannot see, and the notes also stop after the grace
  (`pi-ctx-extension.js:97-101,134`), so the backstop loses its input in exactly
  the state it watches; the fix is to read `latest_total_tokens` from `<run>.live`
  for the CONTROLLER (the no-gauge rule is for the agent, `:170-171` of the
  README). `docs/CONSUMERS.md:397-412` is a second successor procedure with no
  secret check and no successor block; `AGENTS.md:766-768` repeats
  120000/250000 and goes stale; `pi-impl.sh:790-791`/`:1642` and
  `:916-917`/`:1589` accept `^[0-9]+$` into shell arithmetic (`08`/`09`, huge
  values) instead of the bounded `10#` check — the `PI_LIVE_INTERVAL_SECONDS`
  arithmetic is at `:917` and the accepted value is passed on to `pi-live.py` at
  `:1589`; no case covers a bool, an over-999999999 or an unparsable policy and
  no mutant removes the 9-digit bound alone (`CHANGES.md:25` omits the two new
  mutants). The stale line refs found there were corrected in CTL-90 and CTL-91.
- **Beyond the questions (2026-11-30 series review)** — (a) the tracked block
  names host aliases, `/workspaces/vbpub` and a dated artifacts path
  (`implementer-run-and-selfcheck-block.md:6-8`) while
  `BRIEF-TEMPLATE.md:57-58` says docs stay agnostic of host, server and container
  names: verbatim tracking was ordered, so a later change should render host and
  repository root like `@LANES@`. (b) `BRIEF-TEMPLATE.md:39-42` (hand-mutate each
  new guard once) states no way for a pi implementer to do it, since that
  implementer may not run tests in the devcontainer: say whether "red first"
  replaces the hand mutation, or give the mutant-as-commit form. (c) A simpler
  design for the house-rule override: let `pi-impl.sh` or one tracked "pi house
  rules" file carry the pi variant of rules 1-2, so a controller never pastes
  text that is then overridden elsewhere in the same brief.

**Where:** `scripts/controller/{BRIEF-TEMPLATE.md,CHANGES.md,README.md,pi-impl.sh,pi-review.sh}`,
`scripts/controller/docs/{CONSUMERS.md,CONFIGURATION.md}`, `scripts/controller/tests/test-pi-impl.sh`.

## CTL-94 — open Lows of the 2026-11-30 guidance review

**Status:** OPEN 2026-11-30 (re-check of `3ce2e7fd7`); severity: Low. Line numbers are as of `835fc895d`.

- **L2** — `BRIEF-TEMPLATE.md:95` "anything short of that is PARTIAL" turns a BLOCKED run (house rule 6) into
  PARTIAL, contradicts a yield (no outcome line) and sits in the generic section 7. Fix: end the sentence after "(9h)".
- **N2** — `BRIEF-TEMPLATE.md:287` "which are otherwise pasted with house rules 1-2" is false (nothing pastes the
  standing rules); 9h puts both the rendered block and the exception paragraph "directly after the house rules"
  without saying in which order.
- **N3** — the render command (`BRIEF-TEMPLATE.md:265-270`) leaves `LANES=<lanes>` unquoted and unchecked: with two
  lanes typed bare the variable stays unset and every guard passes. Use `LANES='<lanes>'` and
  `: "${PROJECT_DIR:?}" "${LANES:?}"`. Its `exit 1` also closes an interactive shell.
- **N4** — CTL-92 ends with a leftover instruction ("Also cite ...") that should be a statement of one more false
  text; CTL-93 L1 limits the second failure case to both variables exported, while a bad `step_tokens` or text
  passes the preflight in every case.
- **9e** — `BRIEF-TEMPLATE.md:210` keeps the `|| { ...; return 1; }` guard that 9h argues against; align the two.

**Where:** `scripts/controller/{BRIEF-TEMPLATE.md,KNOWN_ISSUES_TODO_BACKLOG.md}`.

## CTL-95 — no input channel to a running pi agent

**Status:** OPEN 2026-11-30 (P-plat-3B(a)); severity: Medium; the RPC transport shipped, and the live proof was taken
on 2026-12-01 (steer, abort, abort during a real compaction and a successful compaction shown live; a dialog and both
commands in one inbox pass still unproven, and `print` stays the default).
Operator decision 2026-11-29: use pi RPC mode.
Wanted: the controller and the harness can send a running pi implementer or reviewer a note, abort it or compact it.

**Done by P-plat-3B(a) and fix 1 (2026-12-01):** `PI_TRANSPORT=rpc` starts `pi-rpc-driver.py` instead of
`pi -p --mode json -- <prompt>` (`print` stays the default with a byte-identical argv); the driver owns the pi child,
writes the same `<run>.jsonl` stream and the same `.done` classes, and takes every command file from
`<runs-dir>/<run>.ctl/` through `pi-run-ctl.sh <run> state|steer|abort|compact` (exit 0/2/3/4). Answers are
whitelisted before they reach the stream; a `steer` result carries pi's own answer (`disposition`) and the journal
records `delivered` when the text is seen as a user message; `abort` is `clear_queue` then `abort` and ends
`INCOMPLETE`; `compact` interrupts the current tool call (pi aborts first) and the driver resumes the run with the
compaction's own prompt (the note label, `compaction succeeded|failed: error`, then "Continue the task"), so the
false empty-completion text is never used there. An abort during a cycle ends it without a resume prompt once both
answers are in (either order, also when both files are taken in one inbox pass); a later `steer`/`compact` is
rejected `abort requested` until pi answers the abort, and a `success:false` abort clears that flag again. Every pass
takes every command file (only `steer`/`compact` are held during a cycle, and `abort` while its resume prompt is
unanswered); on every end path a queued file is answered `rejected`/`stale` and removed and a taken-but-unanswered
command gets `failed`, a dot-prefixed file is left to its sender, and `send` removes its own file when the driver is
gone (exit 3, "was not executed"). The run gains `<run>.control.journal` (append-only JSON lines carrying `ts`) and
the `<run>.ctl/` directory, both retired with the rest of the run records; the journal is deliberately not a
`*.jsonl`, so the `runs/*.jsonl` readers are unaffected. The trust boundary is the runs directory: a same-user writer
can queue a command, the running agent included, by design — an audit trail, not a tamper boundary.
`tests/test-pi-rpc.sh` proves argv, stream, journal, answer, refusal, end-path and abort/compaction behaviour against
a fake pi; lane `suite` passes on the final head.

**Live proof (2026-12-01, `reports/plat-rpc-smoke.md`):** real pi, wrapper at
`6843db395a3ae4c4caeed4cb9cc8265d04666f2c` (route `deepseek-pi-github2`; the head main merged as `8d448768d`).
Shown live: the implementer runs in its own PID namespace with the docker and tmux sockets hidden; `state` answers are
filtered and no journal or result file carries an authorization, bearer, api-key or header word; a steer on a running
agent was answered, journalled `delivered` and obeyed; a FAILED compaction ("Nothing to compact") gave `failed`, send
exit 3, a resume prompt and a run that went on; an abort on a running agent ended the run `INCOMPLETE` with an empty
inbox; an abort DURING a real compaction ended it `INCOMPLETE` within 20 s with no hang; a steer held during that cycle
stayed queued (send exit 4) and ended `rejected: run settled`; a successful compaction (51565 tokens before, "compaction
succeeded" after 21 s) sent its resume prompt, and the held steer went only after it; the compaction pushed the agent
into the forced yield and it ended `SUCCESS` with a YIELD line; review mode called only `read`, `grep`, `find` and `ls`
and left the worktree unchanged; one `*.jsonl` per run. NOT shown live: a dialog request (`ui-cancelled`), and an abort
and a compaction taken in one inbox pass.

**Still open:** the default transport stays `print` until real packages have run on `rpc`. For the two unproven cases
(a dialog is answered `cancelled` at once; both commands in one pass end the cycle) the evidence is at most the fake
pi in `tests/test-pi-rpc.sh` (in one pass only the abort-first order is tested, CTL-98 R2), and the tests prove
behaviour against a fake pi, not against real pi.
No automatic notes exist yet: no start check, no ~50-call digest, no review "write the report now", and no successor
started on a yield. The remaining smaller gaps are CTL-98, and CTL-96 records the parked command guard.

**Where:** `scripts/controller/{pi-rpc-driver.py,pi-run-ctl.sh,tests/test-pi-rpc.sh,README.md,CHANGES.md}`.

## CTL-96 — pi runs: written command bans do not hold; a mechanical command guard is wanted

**Status:** OPEN 2026-12-01; severity: High. A guard was written but is PARKED, NOT MERGED: no guard on main judges
the command text.

Pi implementer runs have partial mechanical limits on main: the `pi-shims` PATH guard refuses `pkill`, `killall` and a
signalling `pgrep`; the PID namespace keeps signals inside it and hides the tmux and Docker sockets; a review run has
no shell. None of these is a security boundary (`README.md`). Nothing refuses, for example, `git remote`/`git config`,
a test run or `remote-gate.sh cancel`: there the written bans and the controller's audit of each run's bash calls are
what applies, and the audit happens after the call has run. The written bans (for example
`implementer-prompt-rules.md`: "Never kill by pattern") are prose a model can ignore or misread. Wanted: a mechanical
guard in the pi bash path that refuses such a command before it reaches the shell.

**Parked, not merged.** Branch and worktree `plat-guard-20261130_071834`, head
`78973ab952ce3849a8fd44e9c41a42330139a223`, base `49b9eec3086d6e6b8706c815629407382e04bf43`; clean, not pushed, and
not integrated with the later main (q451/q452). Lane `suite` PASS `rgw-suite-20261201T091230-v1001`, bound to that
head. The final delta re-check was DO-NOT-MERGE by reading only (nothing executed): 0 High, 1 Medium, 5 Low; main had
ruled that this was the final round, so there was no further run (14 of 15 runs had been used). H-A, H-B and M-A were
fixed for every reported string before that check.

**Open items.** D-1 to D-5 are blocking under main's three classes. `reviews/followups-guard.md` lists them; the traces
are in `reviews/plat-guard-sonnet.md`, "## Re-check at 78973ab95".

- **D-1** (Medium, false refusal) — `python3 < <(cat x.py)` is still refused (`script "python3 _"`): the redirect
  becomes a `duplication` item, so `redirect.process` is dead code. The two test rows cannot detect it, and CTL-97,
  the DESIGN-GUIDE and three rows of the run report's verdict table are wrong on the branch. Fix direction: consume
  the substitution as the redirect target.
- **D-2** (Low, false refusal, the same L-1 as at `0470990c7`) — L-1 remains whenever another backquote sits in the
  same command, e.g. ``out=`pwd`/run-`date +%s` `` or ``d=`pwd`/out # see `pwd` ``.
- **D-3** (Low, newly ALLOWED — a real hole) — ``docker`true` ps``, ``git push`true` ``, ``git fetch `pwd`/../other``
  and ``x=`true`/${v}`true` docker ps``: the join appends `_` and `lastWordEnd = -1` starts a new argv0.
- **D-4** (Low, newly allowed) — ``x=`docker ps`"${m:-can't}"`` ends in `guard-error`: the substitution must be
  recorded before the suffix is read.
- **D-5** (Low, both directions) — `[[` followed by a line continuation or `(` no longer opens a test.
- **D-6** (not blocking) — untrue documentation ON THE BRANCH: the docs state the suffix rule without the D-2
  exception, `CHANGES.md` says only `$( )` is judged inside `[[ ]]` (false), README's "refused conservatively" is not
  always true, and the run report's "only these differ" is untrue.

**CTL-97** is used on the parked branch (a table row there) for the guard's further gaps, among them L-2, L-3 and L-5
of the re-check at `0470990c7`; its sentence on `python3 < <(cat x.py)` is false (D-1). One further case, older than
the delta, is recorded only here and in `reviews/followups-guard.md`: `echo [[ ; docker ps` ends in `guard-error`,
allowed. CTL-99, CTL-100 and CTL-101 are also filed only on the parked branch and are not about the guard (an
implementer status marker that nothing requires or measures; ignored yield notes that are not escalated; no gate
helper for verdict, failing lines and rc, and no single-test run on a test host). CTL-96, CTL-97, CTL-99, CTL-100 and
CTL-101 must not be reused for anything else.

**What a resumption owes** (same file, last paragraph): integration on main — conflicts at `8d448768d` in
`CHANGES.md`, `docs/CONFIGURATION.md`, the backlog, `lib.sh` and `pi-impl.sh` — a gate on the integrated head, the
tracked lines that still tell a run to use a command the parked guard refuses (`gate-run.sh`, `run-gate`) corrected:
`rules.md:29-32,56,96-105` as numbered on the parked head (`28-31,55,95-104` on main) and
`backlog-burn-generic.md:18` (the same on both), and one live guarded pi run, which the parked branch has never had.
At integration the parked branch's own, longer CTL-96 table row collides with this entry: this section is the base, and
the branch's history is merged into it.

**Where:** parked branch only:
`scripts/controller/{pi-command-guard.js,pi-impl.sh,lib.sh,job-check.sh,implementer-run-and-selfcheck-block.md,rules.md,BRIEF-TEMPLATE.md,README.md,CHANGES.md,KNOWN_ISSUES_TODO_BACKLOG.md,docs/{CONFIGURATION,CONSUMERS,DESIGN-GUIDE}.md,tests/{run-suite.sh,test-job-check.sh,test-pi-guard.mjs,test-pi-impl.sh,test-pi-review.sh}}`;
controller state: `reviews/followups-guard.md`, `reviews/plat-guard-sonnet.md`.

## CTL-98 — pi RPC run control: remaining gaps

**Status:** OPEN 2026-12-01; severity: Low. The Lows that the series review and fix 1 left out of scope, the five
follow-ups (R1-R5) and the undocumented `finish` exit-1 rule from the re-check of `6843db395`, and one observation
from the live proof (`ps`); the `handle_abort` note below comes from that same re-check, its "Beyond the questions"
paragraph. None blocks a release, and none is fixed here; every file:line below was re-checked by reading this head
(`d6e1354fa`), except where a bullet says otherwise.

- **L1** — a run name over 64 characters passes `pi-impl.sh` and fails in the driver's `NAME_PATTERN` *after* the run
  name was claimed, so the launch refuses late.
- **L2** — non-UTF-8 stdin to a command gives a Python traceback and exit 1 instead of a refusal.
- **L3** — JSON escaping can push an allowed text over the 32 KiB file limit (the limit is measured before escaping),
  so a legal note is written and then rejected as a command file.
- **L7** — the `get_session_stats` whitelist is wider than the documented contract, so extra keys reach a result.
- **L9** — `pi-run-ctl.sh … --help` queues nothing and exits 0, so a caller cannot tell it did nothing.
- A possible `LC_CTYPE` question for pi under `python3 -I` in a C locale (unverified).
- `job-check.sh` shows the aborted settle of a compaction as the latest turn state, so a compacted run reads as
  aborted.

Filed from the re-check at `6843db395` (`reviews/plat-rpc-sonnet.md`, "## Re-check at 6843db395", section 2), confirmed
by reading the code and tests on this head:

- **R1** — two false sentences. `CHANGES.md:11` says exit `2` also means "a command the driver never executed", while
  `send_lost` returns 3 (`pi-rpc-driver.py:1251`, `EXIT_SEND_BAD_RESULT` at `:108`). `pi-run-ctl.sh:17-18`, its usage
  text (`:40-41`) and `README.md:864` still say a timed-out command STAYS QUEUED, although it may already be at pi and
  every end path removes a queued file (`pi-rpc-driver.py:985,995,1042` — `fail_start`, `fail_run`, `finish`; `:1053`
  is the sweep in `start()` and is not an end path); the driver's own message already says which of the two is true
  (`:1224-1228`). Filed, not fixed: correcting them is not this package's work.
- **R2** — weak tests (`tests/test-pi-rpc.sh`). The M3 case (`:862-881`) releases the abort answer one line after the
  `open` marker vanishes (`:873`), so nothing forces a `send` poll inside that window and the pre-fix driver would
  usually pass; the comment "a fact, not a race" (`:860`) is false, and holding the answer for a few seconds then
  asserting `send` has not exited makes it fail reliably. `ctl-reject-resume` (`:1360-1373`) asserts nothing the pre-fix
  driver would fail and checks no held command, while its comment "without losing the run's own records" is not asserted.
  One inbox pass is tested abort-first only (`ctl-one-pass`, `:975`) while the comment above the cycle loop (`:943`)
  claims either order for the answers AND the pass, and an abort during the compaction's internal abort has no fake
  behaviour. `wait_bg` (`:482-487`) is unbounded, so an H1 regression appears as a lane timeout rather than a named
  failure.
- **R3** — `send` reads the result at `pi-rpc-driver.py:1191` and only then asks for the lock (`:1202`); a driver that
  writes the result and exits between them is reported "was not executed" with exit 3 (`:1203`, `:1216`, `:1233-1251`)
  for a command that was answered. The same sentence is also printed for a command already sent to pi when the driver
  crashed. Re-read `result_path` before calling `send_lost`, and say "no result" rather than "not executed" when the
  inbox file was already taken.
- **R4** — audit gaps. A command file renamed in after `finish`'s last sweep (`pi-rpc-driver.py:1042`) and before the
  process exits gets no result and no journal line, and its sender is told only by the removal. The two `handle()`
  rejections (`:601`, `:640`) pass sender and action but no text, because `reject` defaults `text` to `""`
  (`:574-578`), and a parsed but invalid file is journalled with `from -`, `action -` (`:482` and `:945`; `:475-476` and
  `:939-940` are the "not a regular file" rejection).
- **R5** — after `finish` has answered a taken command `failed` (`pi-rpc-driver.py:1021`), `stop_child` (`:1039`) keeps
  reading, and the `consume` inside it (`:974`) can rewrite the same result file as ok, although the sender may already
  have exited 3.
- **`handle_abort`** (`pi-rpc-driver.py:735-741`, check the range): an abort that pi refuses after the compaction
  answer arrived ends the run without a resume, although pi says the agent was not stopped. Noted in the same
  re-check under "Beyond the questions"; no real path on which pi refuses an abort is known.
- **The `finish` exit-1 rule is in no doc** (same re-check, the paragraph after R5, "The kept rule"): `finish` exits 1
  when pi closed stdout with a taken command still unanswered (`pi-rpc-driver.py:1021-1026`), and that also replaces a
  non-zero child status with 1. With these extensions no ordinary path reaches it (there is no `ctx.shutdown`), so it
  turns a crash after the final answer into ERROR, which the reviewer judged correct enough. One README sentence is
  wanted; it is not written here.
- **`ps` fails inside the implementer's PID namespace** (`reports/plat-rpc-smoke.md`, "Observations"): `ps` dies with
  "fatal library error, lookup self" because `/proc` is not remounted in that namespace. Seen in the live proof of
  2026-12-01, and older than the RPC branch (the worker script has an empty diff against `835fc895d`, so print runs
  behave the same). The failure was observed once, in that live proof, and has not been reproduced since.

**Where:** `scripts/controller/{pi-rpc-driver.py,pi-run-ctl.sh,README.md,CHANGES.md,pi-impl.sh,job-check.sh,tests/test-pi-rpc.sh,pi-pidns-bash-worker.sh}`.

## CTL-102 — `codex-impl.sh` has none of the implementer scaffolding the pi wrappers have

**Status:** OPEN (filed 2026-12-05); severity: high (the operator moved implementers to Codex luna on
2026-12-05, so every implementer now runs without the discipline these features enforce).

**Problem.** Measured by grep against both wrappers, not assumed. `pi-impl.sh` appends the E-021 yield block
(with this run's priming-brief path, so a successor is primed from `<run>.prime.md`), enforces `--report`
/`PI_REPORT` and reports `NO-REPORT` in the `.done` class, runs a `<run>.live` sidecar (`pi-live.py`) giving
progress, call and token counters, exposes `.ctl/` steering through `pi-run-ctl.sh` (state, steer, abort,
compact), appends `implementer-prompt-rules.md` (the self-review and batching rules), and exports the context
metrics. `codex-impl.sh` has: run-name ownership, `.done`, `.thread`, resume by session id, and one thin
auto-resume that sends "you stopped after thinking without acting: continue". It has **none** of the above.

**Observed consequence.** L4's fix run 2 (`l4-fix2-20261205T0400`, Codex luna xhigh) completed subtask F1
with a correct red-then-green lane pair and then stopped: no report file, no `.prime.md`, so the continuation
had to be written by hand from the run's `.last.txt`. A pi run in the same position would have yielded with
a report and a priming brief.

**Wanted.** Parity in this order of value: (1) the yield block with `@E021_RUN@`/`@E021_PRIME@` substitution
and the "already carries the block" guard pi has; (2) `--report <abs>` with `NO-REPORT`; (3) a `.live` sidecar
(pi-live.py's Codex event shape already exists — `thread.started`, `turn.failed` are already parsed in
`codex-impl.sh`); (4) the prompt-rules append; (5) steering — last, because Codex exec has no input channel
comparable to pi's RPC and this may stay a documented limit rather than a feature.

**Where:** `scripts/controller/codex-impl.sh`, `scripts/controller/implementer-yield-block.md`,
`scripts/controller/implementer-prompt-rules.md`, `scripts/controller/pi-live.py`,
`scripts/controller/tests/test-wrappers.sh` (the pi yield-block assertions are the template),
`scripts/controller/CHANGES.md`.

**Appended 2026-12-05 (measured again, two consecutive runs).** CTL-102's item (1) has since LANDED
(`b8f437390`-era: the launch log now prints "implementer prompt carries the E-021 yield block … soft
120000, hard 250000"), so the block is in the prompt — but it does NOT stop the model from running to
context exhaustion before writing the report. Two consecutive L4 runs: `l4-fix5-20261205T0805` and
`l4-fix6-20261205T0835`, both `OUTCOME=NO-REPORT`, both with the CORRECT code committed and the tree
clean, both dying before the report. fix6 was *instructed in the brief itself* "write the report EARLY,
then run the lane" and still hit NO-REPORT. So the residual after (1) is: **the yield block warns but is
not enforced, and `--report` is the caller's path with no fallback emission** — a Codex run that ignores
the soft threshold and runs out writes no report, and the controller reconstructs it from the diff.
**Wanted (add to the list, high value given the operator runs every implementer on Codex now):** the
wrapper should (a) detect when a run is about to exhaust context (its own token/`.jsonl` signal, as
`pi-live.py` already can) and (b) emit a STUB report at `<report>` naming "run exhausted before writing
the report; code head <sha>; subtasks <n> committed; see the diff" so `NO-REPORT` never leaves the
controller with nothing to read, and (c) treat an implementer brief that says "write the report first"
as insufficient — the guarantee must be the wrapper's, not the prompt's. This is now the dominant
residual: with the code always correct and the tree always clean, the ONLY loss is the missing report,
and it recurs.

## CTL-103 — a review is fed the branch's fork point, not its series base

**State:** OPEN 2026-12-05 · **Severity:** high · **Found by:** the L4 series-end review
`l4-series-review-20261205T0550` (route `openai-volker`)

**Problem.** `pi-review.sh:411-412` chooses the base as `git merge-base HEAD origin/main`. On a long-lived
worktree branch whose `origin/main` is stale, that returns the point where the branch FORKED, not the head the
series started from. The L4 Secure Boot series branched at `cc4358f19`, but the merge base was `686f28d31`,
so the reviewer received **46 commits / 23 files** (including the whole merged L2 cloud-init package) instead
of **18 commits / 13 files**, and correctly-by-its-inputs reported out-of-scope changes as a finding.
The same mechanism can silently NARROW a review when origin/main is ahead.

**Wanted.** An explicit base: `pi-review.sh ... --base <sha>`, used verbatim and recorded in the review
material (`meta`/`commits.txt` already show the base). When the caller passes none, the default must be the
branch's own base — the head the worktree branch was created from, or the largest commit the caller declared —
never a merge base with a branch that may have moved. A refusal is better than a guess: if no base can be
established, ask for one rather than reviewing an unknown range.

## CTL-104 — `start_job` cannot dispatch from a controller launched inside a worktree

**State:** OPEN 2026-12-05 · **Severity:** high · **Found by:** `vbpub-agctl` (managed pi-ctl role), three
identical refusals on the P01 dispatch, in the period when `vbpub-rollback` was unreachable

**Problem.** `core.mjs:126-134` `findRepositoryRoot` walks up from the **controller's launch cwd** and returns
the first directory containing `.git`. A git worktree's `.git` is a **gitfile**
(`gitdir: …/.git/worktrees/<name>`), not a directory, so a controller launched with `PI_CTL_CWD` inside
`.worktrees/<branch>` resolves `repository` to that **worktree**. `startJob` (`core.mjs:1280`) then does
`realpathSync(path.join(repository, ".worktrees"))`, which does not exist, and every job is refused:

```
Job refused: ENOENT: no such file or directory, lstat '/workspaces/vbpub/.worktrees/agctl-agc6-rev5/.worktrees'
```

Measured, not inferred: (a) the refusal's path proves the failing call used the *worktree* as repository;
(b) a bash tool shell in the same session reported `cwd=/workspaces/vbpub`, and a direct `node` simulation of
`findRepositoryRoot` on that cwd returned `repository=/workspaces/vbpub` with `.worktrees` present — yet the
refusal was unchanged, so the value is the **launch** cwd, fixed before any tool call and reachable by no
`cd`; (c) no `PI_CTL_REPO`/`CONTROLLER_REPO` override exists.

**Why it matters.** A sub-controller that sits in its own worktree is the *normal* arrangement, not an edge
case: it must not edit the main checkout, so it is launched in a worktree — and that is precisely the launch
input that disables `start_job`, the only permitted dispatch path. The two failures compose: following the
isolation rule breaks the dispatch rule. The obvious "fix" (create `<worktree>/.worktrees`) is untraceable
because `.worktrees/` is gitignored (`.gitignore:342`), and a bash launch of the implementer is forbidden by
the brief and violates `start_job`-only dispatch.

**Wanted.** Resolve the repository from the git **common dir** / main root — `pi-ctl-launch.sh:66-67` already
computes `COMMON_GIT_DIR` and `MAIN_ROOT` — or accept an explicit repo override, and revert `PI_CTL_CWD`
to `$REPO_ROOT` for controllers that dispatch. Prefer a refusal naming the launch value over a silent
fallback: the honest alternative is "this controller cannot dispatch; relaunch it from the main checkout",
which is what the operator did in the end. Documentation landed 2026-12-05 (`README.md`, "Defaults" section,
where `PI_CTL_CWD` is described).

## CTL-105 — a project sub-controller has no restart read

**State:** FIXED 2026-12-05 · **Severity:** minor · **Found by:** `vbpub-agctl` after an estate self-compaction (hit twice)

**Problem.** The SessionStart hook tells a restarting session to run
`scripts/controller/resume-read.sh <role>`, but `resume-read.sh:35` fixes `TOPICS` to
`platform core assay hostobs edge rollback` (plus `main`). A per-project sub-controller role such as
`vbpub-agctl` is not in that set, so the hook's first command exits 2 with
`usage: resume-read.sh <main|platform|core|assay|hostobs|edge|rollback>` and prints **nothing**. The failure
is loud, so nothing is silently lost today, but it teaches the next agent that the hook's first
instruction is unreliable — which is the worst thing a recovery instruction can teach.

**Wanted.** Either accept a role whose project trove carries `PRIME-<role>.md`/`STATE.md` (slices: its
STATE, its PRIME, its successor handover, the section 1-3 headings and section 8), or have the hook emit the
role-appropriate command instead of a fixed one. The budget machinery (`fit_caps`, `RESUME_READ_TOTAL`)
already supports an arbitrary slice set; only the role table is fixed. **Resolution (2026-12-05).** The first option, done by DERIVING the role instead of extending the
fixed table: `project_role` accepts a role that names a state directory holding a `STATE.md`, and takes the
suffix from `PI_CTL_NAME` for a managed pane (`vbpub-<project>` -> `<project>`), so both
`resume-read.sh vbpub-agctl` and `resume-read.sh agctl` work and a new project needs no edit to the script.
A project's PRIME is read from `<project>/PRIME.md` when the programme directory has no
`PRIME-<project>.md`. The `STATE.md` requirement is deliberate: without it a mistyped role would return a
silent EMPTY read (exit 0) instead of a refusal -- the fail-open this estate treats as a hazard. Scored by
two mutants (`resume-read-project-role-unguarded`, `resume-read-project-role-nopidns`), both verified to die
for their OWN reason. A false certification found on the way: `test-resume-read.sh:230` asserted the usage
line against the literal `resume-read.sh`, but the script prints `${0##*/}`, so every mutant copy failed that
assertion whatever it mutated -- it certified a kill for a reason unrelated to the guarantee, and it masked
a genuine survivor. Now asserts the role list instead. Docs updated in the same change: `README.md`
"Restart read" (the limitation paragraph stated the gap as current fact), this entry, and the script header.

## CTL-106 — an explicit-empty `PI_EXTRA_ARGS` is honoured but nothing scored it

**State:** FIXED 2026-12-05 (`e21edd081`; `suite` lane printed `KILLED: pi-extra-args-not-restored`) ·
**Severity:** minor · **Found by:** `vbpub-agctl`, sweeping the class after the
`pi-mode-local-env-flip` mutant survived in the `suite` lane

**Problem.** `pi-impl.sh:275` re-applies a caller's `PI_EXTRA_ARGS` after `controller_load_config`, exactly
as `:281` does for `PI_RUN_MODE`. The loader preserves a **non-empty** caller value itself, so only the
**explicitly empty** case depends on that line: with it, `PI_EXTRA_ARGS=` stays empty; without it, a host
file's `PI_EXTRA_ARGS="--verbose"` leaks in (measured both ways, 2026-12-05). For a **review** launch that
is a widening — the thing the review seam exists to forbid — and it arrives from a file the caller never
consulted.

The behaviour is correct today, so this is not a shipped defect. The defect is that nothing can notice a
regression: no mutant targets `caller_pi_extra_args` (`grep` finds none), and no test pairs an explicit-empty
`PI_EXTRA_ARGS` with a `controller.local.env` that names one. The `PI_RUN_MODE` twin was in exactly this
state and a mutant survived it until a witness was added (`68713d1ce`).

**Wanted.** A focused case that sets `PI_EXTRA_ARGS=''` with a `CONTROLLER_HOME` whose `controller.local.env`
names `--verbose`, requiring the launch to refuse or to carry no extra args; plus a mutant on `:275` so the
check is scored. Same shape for any future `if (( caller_*_set == 1 ))` restore line: each needs a witness
that pairs the empty caller value with a host file, because the non-empty case passes without it.

## CTL-107 — RETRACTED: `check_retry_streams_into_run` is NOT red; I measured it in a pid namespace

**State:** RETRACTED 2026-12-05. Was filed OPEN as Major after what looked like two reproductions. Both were mine, not the code's.

**What I claimed.** That `check_retry_streams_into_run` (`test-pi-impl.sh:885-892`) fails on the committed
tree, that the probe's `readlink /proc/$$/fd/1` could never match the run path, and that the suite lane
could not see it because it only runs this file under `PI_TEST_FOCUS`.

**What is actually true.** The gate host runs `test-pi-impl.sh` UNMUTATED (no focus) as part of
`test-mutations.sh`'s baseline loop, and it PASSES -- confirmed in the lane logs of two separate green runs
(`rgw-suite-20261205T221046-v1001`, `rgw-suite-20261205T213504-v1001`, both printing `PASS unmutated
job-check, hardening, gate-slot, pi-impl, ...`). So the baseline guard I claimed was missing has existed all
along (`test-mutations.sh:37-44`), and the file is green on the code.

**Why my reproduction lied.** I ran `test-pi-impl.sh` from a controller tool shell, which runs inside
`bwrap --unshare-pid`. There `$$` is 2, while `/proc` is the HOST's proc (my shells list host pids up to
4181846, and `/proc/2/fd` does not exist). So `readlink /proc/$$/fd/1` cannot resolve FOR ANY CODE in that
environment; the probe prints `STDOUT=` empty and the assertion fails no matter what the wrapper does. I then
"verified" it a second time at a detached `b014a7de0` worktree -- inside the same namespace, so the second
measurement reproduced my own environment, not the defect. Two identical wrong numbers read as
confirmation.

**The real defect was in my method, and it is the estate's own recorded hazard.** A pid-namespace boundary
makes `/proc/<ns-local-pid>` meaningless, exactly like CIU-14/15 (validating a namespace-translated path with
a local filesystem call). I filed against `pi-impl.sh` a failure caused by asking the wrong proc. The gate
exists precisely so that "green here" and "green on the host" are different questions -- and I answered the
second by assuming it matched the first.

**What survives.** Nothing about `check_retry_streams_into_run`. Two follow-ons came out of this and DO stand,
each verified against its own evidence rather than mine:
- CTL-108 (`PI_CTL_PANE_SCRIPT` seam) -- proven by a mutant dying for its own message, and by clean code
  passing under the same harness in the same shell.
- CTL-106 (explicit-empty `PI_EXTRA_ARGS`) -- proven by the `suite` lane printing `KILLED:
  pi-extra-args-not-restored` at `e21edd081`.

**What I owe the next reader.** A controller shell is NOT a test host. A test that reads `/proc`, `/sys`,
`/dev`, or any namespace-translated path must be run through the registered lane before a result about it is
believed -- and a second run in the SAME shell is not a second opinion.


## CTL-108 — `PI_CTL_PIDNS` typo refusal was unscored because the harness derived the script path

**State:** FIXED 2026-12-05 · **Severity:** minor · **Found by:** `vbpub-agctl` sweeping the "correct but unscoreable" class

**Problem.** `pi-ctl-pane.sh:142` refuses a `PI_CTL_PIDNS` value that is neither `on` nor `off`
(`*) printf 'ERROR: ...'; exit 2`), and that is deliberately fail-closed: accepting a typo would move the
sandbox boundary silently, in whichever direction the typo happened to resemble. The guard was correct,
documented and tested (`test-pi-ctl.sh:283-293` requires a mistyped `=of` to be refused AND named), but no
mutant could score it, so a regression would have been invisible.

**Why it was unscoreable.** `mutate-sources.py` had zero targets on `pi-ctl-pane.sh`, and the reason was
mechanical rather than neglect: `test-pi-ctl.sh:10` derives `CONTROLLER_DIR` from `SCRIPT_DIR/..` and the four
call sites invoked `"$CONTROLLER_DIR/pi-ctl-pane.sh"` directly. Without a seam, a mutant copy cannot be
injected, so a "killed" result could only ever prove that the real script passes.

**Resolution.** Added `PANE_SCRIPT=${PI_CTL_PANE_SCRIPT:-$CONTROLLER_DIR/pi-ctl-pane.sh}` and routed all four
call sites through it -- the same override seam `test-pi-pidns.sh` already uses as `PI_PIDNS_WORKER_SCRIPT`.
The mutant `pi-ctl-pidns-typo-accepted` replaces the refusal with `:`; the harness now dies with "a mistyped
PI_CTL_PIDNS was accepted instead of refused". Verified both directions: clean `test-pi-ctl.sh` exit 0,
mutant exit 1.

**The general lesson, now seen three times in one day.** A guard can be correct, documented and tested and
still be unscoreable, and the usual cause is that the harness has no seam to inject a mutation through --
either it derives a path (here), or the guarded line is unreachable from the code under test (CTL-106), or a
table stands in for a fact (the `TOPICS_WITH_HANDOFF` defect). When adding a guard, add the seam that lets a
mutant reach it.

## CTL-109 -- the bwrap sandbox is unconditional on the implementer path

**State:** OPEN 2026-12-09 · **Severity:** high · **Found by:** operator directive, verified in the shipped code

**Problem.** `PI_CTL_PIDNS` is a real switch on two paths only. `pi-ctl-pane.sh:139` and
`pi-ctl-launch.sh:153` refuse anything but `on`/`off`, and `.env.controller:55` ships `PI_CTL_PIDNS=off`
(operator 2026-12-05: "bwrap should be off by default"). The **implementer path ignores the value
entirely**: `pi-impl.sh:1471` appends `--no-extensions -e "$pidns_extension"` for `run_mode == implementer`
unconditionally, and `pi-impl.sh:1176-1198` refuses the launch when the wrapper probe fails. So every
implementer's bash tool and every `!`/`!!` command runs in `pi-pidns-bash`'s bwrap no matter what is
configured, and a host without working user/PID namespaces cannot run an implementer at all. The pi-ctl
monitor path (`pi-ctl/core.mjs:378`, `PI_CTL_PIDNS_WRAPPER`) is the second site.

**Measured cost of the unconditional sandbox** (README "A controller's tool shells are a sandbox"): an
ephemeral tmpfs over the tmux socket directory (no tmux client reaches the server), a masked Docker socket,
and a private `/tmp` per tool call, so `setsid nohup` dies with the call. Those are the boundaries that
produced `relaunch-agctl.sh` (a workaround script whose entire rationale was needing the operator to stop a
predecessor by hand), and the CTL-107 false defect (a namespace-translated `/proc` read taken as evidence).

**Wanted.** One resolution of `PI_CTL_PIDNS` decides all model-facing shells, exactly as it already decides
the controller pane: `off` (the shipped default) runs implementer bash and user commands unsandboxed, `on`
opts in to the namespace wrapper, and an unrecognised value refuses the launch on every path, so a typo can
move the boundary in neither direction silently. Tests and mutants move with it in both directions (off: no
wrap, no probe, launch succeeds; on: wrap, probe, refusal on a probe failure), and the three user-facing
documents plus `docs/CONFIGURATION.md` state the one default. Scope question for the operator: whether the
monitor path joins this switch or keeps the wrapper as its own containment.

**Why this is high.** The operator's 2026-12-09 directive is explicit ("make the default dont use, just opt
in as needed"), and the gap is invisible from the configuration: `.env.controller` says `off` while every
implementer runs wrapped. A switch that two of four paths ignore is the masked-default shape AGENTS.md
forbids.
---

## CTL-110 — the harness umask is scoped to nothing: every tool-shell command writes 0600/0700, so every checkout it creates is unreadable to another uid

**State:** OPEN 2026-12-09 · **Severity:** Major (recurring, silent, and already paid for twice; it does not crash anything, it makes a checkout silently unusable after a copy) · **Found by:** `hostobs-umask-inv`, investigating a gate-image build that died on a `COPY`ed script

**Problem.** `scripts/controller/pi-pidns-bash-worker.sh:87` is a bare `umask 077`, on the line above
`scratch_dir=$(mktemp -d /tmp/pi-pidns-bash.XXXXXXXX)` (`:88`) and the `status_file=$scratch_dir/status.jsonl`
it creates (`:95-97`), and nothing restores it. The only reason the source states is private status
storage (`:89`, `cannot create private namespace status storage`); but `mktemp -d` already returns **0700 under
any umask** (measured: 700 at umask 022 and at 077), the status file is inside that 0700 directory, and it has
no explicit mode because this line supplies one. In return the umask applies to every single command the
worker starts -- the model-facing bash tool, `!`/`!!`, every monitor (`:33-39`), inherited through `bwrap`
into the two nested shells at `:105-106`. `umask 077` was introduced with the worker file itself in
`628472a61` (2026-11-27, "fix(controller): sanitize bash startup environment"); the commit message carries no
rationale and the region was touched only once after (`3a9e874be`, a shellcheck comment), so the intent above
is the whole of what the tree records.

The measured effect on a checkout a tool shell creates (`git worktree add`, `git clone`, and CIU's
`git reset --hard` at `ciu/src/ciu/worktree.py:6103`, which is what materialises a `ciu worktree create`
checkout after `libraries/worktree/src/worktree/core.py:935 --no-checkout`):

| | files | dirs | worktree root |
|---|---|---|---|
| `umask 077` + `git worktree add` (same commit) | 600 (5 of 5 sampled) | 700 (3 of 3 sampled) | 700 |
| `umask 022` + `git worktree add` (same commit) | 644 (5 of 5 sampled) | 755 (3 of 3 sampled) | 755 |
| a real worktree here (`hostobs-20261209_051406-p5b3-port`) | 9981 of 10391 are 0600 | all 0700 | 700 |
| this investigation's worktree | 9955 of 10366 are 0600, **0 are 0644** | 1489 of 1489 are 0700 | 700 |

Git records only the executable bit (`git ls-tree`: `100644` for the same blob in both worktrees), so the
mode is `0777 & ~umask` at checkout time, and it is re-applied by every later checkout/reset. The damage is
invisible at the same uid and appears only where the tree is copied and re-created under the reader's uid:

- **A `docker build` context (the 2026-12-09 gate image).** `COPY tools/verify-crate-cache.py` landed
  `root:root 0600` and the lane died with `Permission denied … /usr/local/lib/hostobs/verify-crate-cache.py`.
  The same file in the shared main checkout is `0644`.
- **The `mdt-cockpit` build, already paying for it.** `mdt-cockpit/Dockerfile:37-39` says "Release worktrees
  may be checked out under umask 077 … hence the chmod here" and `:48` pays with
  `RUN chmod -R a+rX /inputs`; `mdt-cockpit/scripts/local_dev.py:205-207` (docstring) and `:216` (`destination.chmod(0o644)`) with
  "an umask-077 checkout would leave the copy unreadable to the unprivileged build user" (witness:
  `mdt-cockpit/scripts/test_local_dev.py:227`).
- **Not broken:** a registered gate lane arrives through a bundle and is checked out on the host under `umask 022`
  (`scripts/netcup/runner/remote-gate.py:563`, bundle fetch at `:661-672`); `cmru` bundles normalise to 0644/0755
  (`cmru/src/cmru/bundle.py:274`); `pwmcp` writes exact modes (`pwmcp/get.py:1094`).

**What depends on 077: nothing.** Every security-relevant file in this kit sets its own mode, so the ambient
umask is never the protection: controller root/locks/sessions `umask 077` + `chmod 0700`
(`pi-ctl-launch.sh:196-197`), the lock file (`pi-ctl-pane.sh:75`), the session temp (`pi-ctl-launch.sh:237`
`chmod 0600`), the inbox and its temporaries (`pi-ctl-send.sh:154-166`), the state archive and its sidecar
(`ctl-state-backup.sh:117,136,138`); SSH keys are *checked* rather than assumed (`ctl-doctor.sh:214` FAILs a
key readable by group/others); `~/.env.ai` is only ever read; the host-access secret recipe carries its own
inline `umask 077` (`docs/runbooks/host-access-template.md:67`). `.controller-state/` is `0644` in a `0755`
directory today (measured), i.e. it does not depend on 077 either. The estate's two "must be readable"
precedents scope the umask the opposite way, around exactly the write that needs it
(`mdt-cockpit/host-setup/scripts/mdt-io-reassert-pause.sh:31`,
`mdt-cockpit/host-setup/tools/accept/accept-restore.sh:61`). What a widened default *would* expose is a
directory a tool shell creates (`git worktree add` makes its root 0755 under 022, measured) plus the same-uid
scratch under it (`logs/`, `evidence/`, `artifacts/`, `.assay/`) -- that is the trade to weigh in the fix, not
any current reader.

**Wanted.** Do not simply delete the line: scope it and keep the scratch private.

1. `( umask 077; scratch_dir=$(/usr/bin/mktemp -d /tmp/pi-pidns-bash.XXXXXXXX) )` for the scratch, then
   `umask 022` before the `bwrap` exec, and `chmod 0600 -- "$status_file"` next to `: > "$status_file"`
   instead of relying on an inherited umask -- the shape already used twice in the estate
   (`mdt-io-reassert-pause.sh:31`, `accept-restore.sh:61`). The scratch stays 0700 (`mktemp -d` guarantees it)
   and the status file stays 0600 by explicit mode, so nothing about the private storage changes.
2. A test that can go red: `scripts/controller/tests/test-pi-pidns.sh` already has both seams --
   `check_wrapper_argv_and_environment()` (line 111, which asserts the host tmux dir is `0700` at line 123) and
   the real-`bwrap` `check_live_isolation()` (line 298); add a `check_tool_shell_umask` there (dispatch case
   next to the `live`/`key-strip` arms at lines 391-393 and in the `all)` list at lines 402-404) that runs a
   real command printing `umask` and stat-ing a file it created: it must report `0644` **while** the private
   scratch dir is `0700`. Revert the fix and it reads `0600`, so the assertion witnesses the scope and not
   merely the existence of a umask. Add the matching mutant in `scripts/controller/tests/mutate-sources.py`
   next to the existing `pi-pidns-*` block (lines 1205-1257), e.g. `pi-pidns-wide-umask-leaks` restoring no
   `umask 022` after the scoped scratch.
3. Land the doc line in `scripts/controller/README.md` "The namespace does not confine file writes" paragraph
   (`:570-573`), which today names what the wrapper hides but not the mode it imposes.

**The lane a fix must pass:** the project's own `[lanes.suite]` in `scripts/controller/run-gate.toml`
(`environment = "tester-unified"`, `argv = ["bash", "-c", "cd {worktree}/scripts/controller && bash tests/run-suite.sh"]`,
budget 90m -- it is the mutation suite and `test-pi-pidns.sh` runs inside it at `tests/run-suite.sh:65,111`),
via `scripts/controller/remote-gate.sh v1001 scripts/controller suite <full-sha>`. Not run by this filing.

**See also.** `scripts/controller/reports/umask-scope-investigation-2026-12-09.md` (the full evidence: every
command, its output, the `stat` samples, the CIU verdict and the consumer table). Related: `MDT-118`
(`mdt-cockpit`, the daemonless build route the incident had to invent).

## CTL-111 — the codex review path is blind, dead or mis-scaffolded: four defects that each break a review on its own

**State:** OPEN 2026-12-09 · **Severity:** High (a review is the estate's only independent check before a merge; three of
these make it not happen, and the fourth makes a review that does happen silently uninformed) · **Found by:** the
P5b-3 port review, which took three dead launches and a by-hand invocation before it produced a verdict

**Problem.** A codex review runs through `codex-review.sh` → `codex-impl.sh` → `codex exec`, and every one of the four
defects below was measured on that path on 2026-12-09. They are independent: fixing one does not reveal the next.

**(1) The review prompt asserts a tool surface codex does not have.** `review-prompt-rules.md:1-2` opens with
"This run is a REVIEW: execute nothing. Run no command, no script … the launch carries no tool that could (`read`,
`grep`, `find` and `ls` …)". The launch is `codex exec -s danger-full-access`, which exposes **one** tool, `shell`:
codex has no separate read/grep/find/ls tools, and the sandbox is full access, not a read-only file surface. So the
sentence is false in both halves, and its consequence is the opposite of what it intends: a codex reviewer that obeys
"execute nothing" cannot open a file, and a review whose contract is "substantiate every finding at a file:line" is
therefore impossible. That is what the first P5b-3 review reported — it could not check the anchors — and it only
resumed reading after the brief was given an explicit "you may read, you may not modify" paragraph. Every codex review
in the estate is blind this way. `CTL-102` records the *restriction* gap for implementers; this records the false
claim, which is worse, because a reader trusts it.

**(2) The default review home is dead, and it overrides the caller's choice.** `codex-review.sh:12` sets
`CODEX_HOME_OVERRIDE=${CODEX_HOME_REVIEW:-"$HOME/.codex"}`, and `codex-impl.sh:255` prefers `CODEX_HOME_OVERRIDE` for
the `sol` route. `$HOME/.codex` holds a chatgpt session whose refresh token was already used (2026-11-26, dead);
`$HOME/.codex2` refreshes normally. A caller who exports the codex-native `CODEX_HOME=$HOME/.codex2` — which is what
the working invocation does — is silently overridden by the dead default, so the launch dies
`401 Unauthorized — refresh token was already used`. Measured: two review launches, 25 retries each, no verdict, no
codex record; the run only started after `CODEX_HOME_REVIEW=$HOME/.codex2` was passed explicitly. This is the
estate's shadowing-default shape exactly: a literal stands in for a fact (which home is live) that has an
authoritative source, and nothing fails loudly enough to say so — the 401 is retried, and a retry of a dying 401 looks
like throttling.

**(3) A review is scaffolded with implementer rules.** `codex-review.sh` exports the route, model and effort and then
`exec`s `codex-impl.sh`, but never `CODEX_RUN_MODE=review`. `codex-impl.sh:87` defaults to `implementer`, which loads
the implementer scaffolding: the E-021 yield block with a successor instruction, commit orientation, per-commit checks.
A read-only review brief and implementer rules contradict each other on the two things a review must never do —
commit, and yield — and the reviewer has to resolve that conflict itself.

**(4) `AGENTS.md` is 2.6x the codex prompt budget.** `AGENTS.md` is 84,823 B; codex loads 32,768 B and says so in one
`item.completed` line that scrolls past. Every codex agent in this repository therefore works from the first 38 % of the
project instructions, and the sections it never sees are the later ones (the gate, worktree, commit and review rules) —
the ones this file's own incidents are about. Claude and pi readers get the whole file, so a rule can be obeyed by one
harness and invisible to another.

**Proposed minimal solution.** (1) replace the false sentence with the true surface and the rule that actually applies:
"the only tool is `shell`; read freely, write and execute nothing that changes the tree", and, if a read-only sandbox
is wanted, pass one (`codex exec --sandbox read-only` — which is why `AGENTS.md` records that it cannot start in this
devcontainer; so the rule must name the working form, not an unreachable one). (2) Derive the home instead of
defaulting it: refuse to launch when no live home is identifiable, and never let a default outrank an exported
`CODEX_HOME` (`CODEX_HOME_OVERRIDE` should be the *override*, not the only path). A bad home must be a named refusal,
not a 401 retry. (3) `codex-review.sh` sets `CODEX_RUN_MODE=review` explicitly. (4) Split `AGENTS.md` so the part a
codex agent must have (contract, gates, commit rules) is inside 32 KiB, or state in one line at the top which sections
codex truncates — a size check that fails the build is the durable form, and it is the estate's own docs-test rule.

**Tests.** (1) a test that greps the rules file for claims about the tool surface and fails when the claim names tools
the invocation does not provide (a fixture invocation argv is the comparison, not the prose). (2) a launcher test with
a fake `CODEX_HOME` that holds no live token: the launch must refuse with a message naming the home, and an exported
`CODEX_HOME` must win over the default. (3) an assertion that a review launch passes `CODEX_RUN_MODE=review` into the
child argv (the existing wrapper tests already pin the argv, so this is one more element, not a new harness).
(4) a size test: `AGENTS.md` under codex's budget, or a declared truncation map checked against the budget.

**Where.** `scripts/controller/review-prompt-rules.md`; `scripts/controller/codex-review.sh`;
`scripts/controller/codex-impl.sh:249-255,349-353`; `AGENTS.md`; tests under `scripts/controller/tests/`.

**Not filed here:** the review that produced the P5b-3 verdict was run with the working invocation recorded in
`.controller-state/hostobs/STATE.md` (`CODEX_HOME=~/.codex2 codex exec … --json -` in a monitor, final
`agent_message` extracted). That invocation is a caller-side workaround, not a fix; this entry is the fix.

## CTL-113 — `test-pi-rpc.sh` gives a compaction command a fixed 12 s wall budget

**State:** OPEN 2026-12-10 · **Severity:** Medium (a lane goes red for host load, not for a defect in the code under
test, and the estate rule forbids exactly that) · **Found while gating** the P-plat-34a package

**Problem.** `wait_for_path` (`scripts/controller/tests/test-pi-rpc.sh:493`) waits `240` tries of `sleep 0.05`, so
every caller gets a fixed 12 s wall budget whatever the host is doing. Case `ctl-compact-abort-reverse`
(`test-pi-rpc.sh:960`) waits for `<run>.compact-replied`, and under the full `suite` lane on v1001 it spent that
budget: run `rgw-suite-20261210T060154-v1001` at commit `81ddf11bb` failed with

```
FAIL: timed out waiting for the compaction command of ctl-compact-abort-reverse to reach the fake pi
```

The same case passed in the suite runs immediately before it (`rgw-suite-20261210T055418-v1001`,
`rgw-suite-20261210T054502-v1001`, `...T053657-v1001`, `...T052931-v1001`, `...T052210-v1001`), on the same host and
with the same code for the pi RPC driver (this package touches neither `pi-rpc-driver.py` nor this test). So the bound
is wall-clock, not the event: the rule in `AGENTS.md` ("tests never depend on host load or speed") is violated.

**Wanted.** Wait on the EVENT with a generous, load-independent guard (a heartbeat or a driver-reported state), or a
bound derived from the driver's own timeout, and state in the test what it waits for instead of how long. One
occurrence is recorded; the cause is "a fixed sleep budget" (reading-only, no `/proc` or timing experiment was run).

## CTL-112 — `controller-policy.toml` is a second config system; the plat-27 branch stays parked

**State:** open (decision recorded) · **Branch:** `plat-27-policy-20261125_080842` @ `28542e26c`, clean, 7 commits, suite FAIL at its head (test-ctx-hooks fallback)

**Problem.** The branch adds `scripts/controller/controller-policy.toml` and `scripts/controller/policy.py` (301 lines), and wires "every knob" through them. But the estate's one committed config source is
`.env.controller` (operator 2026-12-05) and the in-flight config sweep is moving every literal default
into it behind a check that can go red. Two files that both claim to hold defaults means the next agent
cannot tell which wins — the "one setting split across several scripts" failure AGENTS.md records.

**Decision (2026-12-09, this role owns controller work).** Do not merge the policy file or `policy.py`
as a second source. Salvage candidates, each re-verified against main before porting:
(a) the bounded run-stream scans (review 1b, HIGH); (b) `ctx-hooks` per-session compaction file names and
the missing-pane hint (review N1/N5); (c) the `test-ctx-hooks` fail-open assertion fixes (N6) only if the
same defect still exists; (d) any genuinely policy-shaped knob becomes a `.env.controller` key that the
sweep's check can see. Everything else is superseded by the sweep and `tests/test-config-centralized.sh`.

**Neighbours.** CTL-96/CTL-97 (the parked pi command guard, branch `plat-guard-20261130_071834` @
`78973ab95`) are a separate line: the review's D-1..D-5 stand, runs are 14/15 used, and it stays parked
until a fix decision is taken; do not fold it into this entry.

## CTL-113 — compaction can end with "no context drop" and then send NOTHING: the session is left dead

Measured 2026-12-11 on pane `%87` (`/tmp/wps-compact.log`):

```
15:25:20Z start pane=%87 guidance=... prompt=...
15:25:49Z pane idle, editor empty; context before: 85.3% ...
15:29:42Z ERROR compaction finished without a context drop (85.3% -> ?%); resume prompt NOT sent
```

The guard that refuses to send a resume prompt when the footer did not shrink is correct in
itself, but it has no third outcome: the compaction attempt is abandoned, the resume prompt is
never delivered, and nothing re-arms — the operator has to notice and write the prompt by hand.
Required: (a) after `N` failed attempts, either retry with a harder compaction request or fall
back to sending the resume prompt WITH an explicit warning that context was not actually
compacted (state the measured before/after percentages), and (b) exit non-zero and print the
recovery command, so the caller can distinguish "compacted" from "gave up". The detection also
printed `?%` for the after value — the footer was unreadable, which is a THIRD case (neither
dropped nor unchanged) and must not share the "no drop" verdict.

## CTL-114 — generic `.controller-state/` helper paths collide between concurrent sessions

`compact-prompt.txt`, `compact-guidance.txt` and `<topic>-resume-detail.md` lived at the root of
the SHARED `.controller-state/` directory, so two controller sessions compacting at the same time
read/write one set of files (the 2026-12-11 wpsalvage session found them ambiguous). They are now
session-scoped under `.controller-state/sessions/<PI_SESSION_ID>/` (documented in README).
Remaining work: `resume-read.sh`'s fixed `.controller-state/HANDOFF.md` role path is the only
piece still shared; moving the handover itself to `<session>/HANDOFF.md` needs that verb updated
to resolve a session pointer first, with the current path kept as the fallback so existing
checkouts keep working.

## CTL-115 — background jobs die with a `/new` and have no registry to survive it

Operator decision 2026-12-11: a controller succession must never silently lose background work.
`/new` ends the session's background jobs; `/compact <guidance>` keeps them. The default succession
is therefore `/compact` with an explicit, generous trim guidance, and `/new` only when the work is
externalized or expendable (or the process must reload) — with a LOSSLESS handover prompt
(history, decisions, failing tests, open questions), not just state+plan.

Not implemented: a job registry where a job is registered by one session and any number of sessions
subscribe to its events (state change, output matching a trigger, completion), surviving the
producer session's exit. Proposed home: agctl (`agctl job register|subscribe|list`, events delivered
as an NDJSON stream plus a notification hook), because it already owns cross-session state and is
the merged Python surface; the bash launchers would only *emit* lifecycle events. Until it exists,
`/new` MUST be refused when the session has live background jobs (the helper can detect the pane's
running job count via pi-ctl's core module) or the operator must confirm the loss explicitly.

## CTL-116 — an agent cannot enumerate the other running agent sessions, and cannot send one text

Operator request 2026-12-12: *"add functionality so an agent can enumerate other running sessions and
directly send text via tmux (all our sessions should run in tmux) — should go to `scripts/controller`."*

The gap, measured in this session's own work: this controller dispatched three implementer runs, then
needed to know what other topics were doing on the shared hosts and could not ask them. `pi-ctl` owns
peer messaging (`send_message`/`pi-ctl-send.sh`) but **only for pi roles it launched**, through an inbox
directory; a Claude Code session, a hand-started Codex session, or a `pi-review` run has no address at
all. Everything else is inference: `ps` to guess a job's age, `cat` on a `.done` file to guess its class,
and the operator's own words carried across by hand. When a controller must be told "update main", and
there is no `main`, the message goes nowhere — that is the failure this item exists to remove.

Proposal (design sketch; the shape is the offer, not a commitment):
1. **A registry, not a scan.** One JSON record per agent session under `$CONTROLLER_HOME/agent-sessions/`,
   written by each launcher at start and refreshed on exit: session id, role, launching tool
   (`pi`/`claude`/`codex`, with its own run name), tmux socket + pane id, cwd/worktree, started epoch,
   last-seen epoch, and the run record or `.done` path it owns. A launcher that already writes a run
   record (`codex-impl.sh`, `pi-impl.sh`, `pi-review.sh`, `pi-ctl-launch.sh`) gains one more line; no
   new daemon is needed.
2. **`agent-sessions list`** prints one line per live session (role, tool, pane, age, worktree, last
   activity) and, with `--json`, the records. Alive means "the tmux pane exists and the process in it
   still matches the recorded tool", not "the record file exists" — a stale record is reported as
   STALE, never as live.
3. **`agent-say <session|role> <text>`** types the text into that pane's real tmux socket and submits it
   (send-keys then the tool's own submit key). It must resolve the pane from the registry, refuse an
   ambiguous role, refuse a non-tmux session with a sentence naming why, and never type into a pane
   whose foreground process is not the recorded tool. Reuse `pi_send_text`'s flattening rule from
   `pi-resume-lib.sh`: pi drops literal LF, so multi-line text becomes one line; that lesson is already
   paid for.
4. **`agent-sessions watch`** prints changes only, so a controller can arm one monitor instead of a
   `ps` loop (the `pgrep -f` trap and the "wait on a `.done`" trap both die with it).

Open questions for the implementer: the tmux **socket** must be recorded, not assumed (a session on the
default socket from another uid is unreachable); a Claude Code pane's submit key differs from pi's
(Enter vs `Insert newline`); and typing into a busy pane is the failure the two resume helpers already
guard against — reuse their idle+empty-input check rather than inventing a second one.
`KNOWN_ISSUES_TODO_BACKLOG` house rule applies: this ships with its tests or not at all.

## CTL-117 — `dev -p assay` cannot preflight: the cockpit and v1001 disagree on the tester image

Measured 2026-12-12 by the V5 implementer and confirmed in its report: `scripts/controller/dev -p assay
lint` exits 2 and says a **push-image grant** is required, because `v1001` advertises
`tester-unified:local` as `sha256:65ccb40a…` while this cockpit has `sha256:12982666…`. The consequence
is worse than the refusal: every codex brief in this programme mandates the `dev` check *before every
commit*, and that check silently cannot run for assay, so the shake-down that precedent says catches
mistakes early is simply absent, and a run can only discover it at a full lane (25 minutes, on a shared
host).

Two candidate resolutions, to be decided by the owner of `tester-unified` (not by an implementer):
1. make the two images the same build (rebuild and redeploy the host image, so the advertised digest is
   the cockpit's), or
2. teach `dev` to say precisely which side is stale and whether the check is being *skipped* rather than
   *refused* — a refusal a caller cannot act on reads like a broken tool, and one already did (the V5
   report records the pre-commit check as unrun for this reason).

Whatever is chosen, the canonical fact belongs in `docs/AGENT-INFRA-FACTS.md` beside the existing gate
instructions, because that is the document an agent opens before its first gate call. Filed here rather
than in `mdt-cockpit` because the verb that fails is the controller kit's `dev`.

## CTL-118 — a run's verdict is bound to its checkout by a grep over the job log, and the second reader ignores it

Emerging from the plat-34a review (2026-12-13). The binding that makes a PASS readable is
`remote-gate.sh:349`'s `grep -c "checkout .* at $sha" "$run_dir/job.log"`. It is **works-adjacent, not
artifact-based**: its strength comes from `run-job` refusing an existing job dir and writing the line only after
`git rev-parse HEAD == $SHA` (`remote-gate.py:833-836`), not from the grep itself. Three weaknesses, each measured:

1. the pattern is unanchored, and `remote-gate.py:896` echoes the caller's own argv into the same `job.log`, so a
   caller can place a matching string there (self-forgery — it cannot borrow another run's PASS, but it is a
   hygiene hole in the certificate);
2. `remote-gate.py:1405-1445` (`collect`) recomputes `verdict PASS; exit_code 0` from the host's `lane.log`/`rc`
   **without applying the binding**, so the same published record read through that verb disagrees with the
   wrapper — "every reader agrees" is the whole point of the unique-name work;
3. a shell lane produces no verdict JSON, so no lane artifact can carry the fact, which is exactly why the
   binding must be runner-written rather than lane-written.

Proposed (design; the plat-34a round takes only the anchor + `collect` parts): the runner writes
`<run_dir>/binding.json` = `{name, lane, project_dir, requested_sha, checkout_sha, argv_digest, job_started_utc}`
once, atomically (`mv -n`, never rewritten), and requires `checkout_sha == requested_sha` before any verdict is
reported; the wrapper **and** the netcup CLI read it; for assay lanes, every **copied** verdict artifact must also
name the requested commit in its `commit` field, so the artifact is self-identifying. The log line is then a
convenience, never the certificate. Cost: one file per run and one check in three places.
Close when a fake-runner test shows an unbound record refused by **both** readers, and one live probe shows a real
run whose `binding.json` matches its `job.log` line and its copied verdict artifact's `commit`.

**MEASURED LIVE 2026-12-14, and it is worse than "a second reader recomputes": the record cannot be bound at
all.** The suite lane `rgw-20261214T164536-p439884-suite-v1001` (`scripts/controller`, requested
`95ec7385b468`) finished and `collect` printed `lane suite verdict PASS; exit_code 0`. The collected
`result.json` this leaves behind is **three keys**:

```
{"exit_code": 0, "lane": "suite", "verdict": "PASS"}
```

**There is no `commit`, no `sha`, no binding of any kind in the published record.** The requested sha exists only
in `meta.json` (`sha: 95ec7385b468…`, the REQUEST), and the only evidence of what actually ran is the runner's own
`job.log` line `checkout … at 95ec7385b468…`. So every consumer of `result.json` — `job-check.sh`,
`agctl/sources.py`, any operator readout — is reading a PASS that does not say which tree it passed.

**MEASURED FURTHER 2026-12-14 — the binding IS applied and its result is then DISCARDED.** `collect()` at
`remote-gate.py:1449-1453` does refuse an unbound PASS: `if verdict == "PASS" and not job_binds_sha(job_log,
meta["sha"]): unlink result.json; raise GateError(..., 3)`. So the certificate is CHECKED — and then line 1460
writes `result = {"lane": …, "verdict": …, "exit_code": rc}` with no sha in it, because `result` was built
without one. The check is real; **its outcome is not recorded**, so a reader of the record cannot tell a binding
that passed from one that never ran. That is worse than "the reader forgets": the writer knows the answer at
line 1449 and writes the complement. `job_binds_sha` itself is correct and narrow (`remote-gate.py:1339`: the
job's own whole checkout line, `m.group(1) == sha`, so echoed argv cannot satisfy it). **The fix is exactly the
`binding.json` this entry already proposes, plus `"sha": meta["sha"]` in the result object** — the value is
already in scope at the write site.

**And the fix has to survive the case that already works.** The same run's `lane.log` ends
`SUMMARY: PASS checks=633 reported=633 killed=633 elapsed_seconds=2526` and `run-gate: lane 'suite' verdict PASS;
exit_code 0; log /tmp/run-gate/lanes/suite/eec229d3502ff01d5086c183cde93196.log` — the strong form (633 of 633
mutants killed, against the 100 % floor AGC-27 closed). So the verdict's CONTENT is trustworthy here; it is its
BINDING that is missing, and a fix that refused every existing unbound record without first re-writing the writer
would refuse this good run too.

## CTL-119 — the config parser's two pre-existing value widenings (trailing comment, quote concatenation)

**State:** open for the two widenings below; the **READ-ONLY half is FIXED** (`4b1807e34`, completed in
`77f5582f8`) · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `scripts/controller/lib.sh`,
`tests/test-controller-config.sh`, `tests/mutate-sources.py`, `tests/test-hardening-tools.sh`, CTL-125

**THE MUTATION HARNESS REFUSED THE FIRST SHAPE OF THE FIX — and that was the harness working.**
`tests/mutate-sources.py` addresses a mutation target by its EXACT TEXT and aborts with
`expected one mutation target, found N` if it appears more or fewer than once. The first fix wrote the
caller-precedence condition at TWO sites (before the expansion and at the assignment point), so the
registered lane FAILED on it rather than mutating the wrong one of the two. The condition is now the
function `controller_config_precedence_wins()` (rc 0 = the line applies, rc 1 = the caller's value wins),
called from both sites and reading its operands through bash's dynamic scoping, so there is one text and
two callers. **Lesson for the next change here: a condition that must hold at two points becomes a
function, or it breaks the mutation runner.**

**FIXED 2026-12-14 — a read-only inspection no longer executes discarded configuration.** The loader `eval`ed
every value and only THEN asked whether the caller's environment already wins, so a host line for a
caller-overridden key still ran its command substitution while being thrown away; `ctl-doctor.sh` calls the same
loader, which made a CHECK execute the host file's commands. The precedence test now runs before the expansion.
Witnessed both ways: a caller-owned key whose host line is `$( : > marker ; echo v )` leaves no marker and keeps
the caller's value, while the same shape for a key the caller does NOT own still expands and still writes the
marker (so the fix stops expansion only for discarded keys). Reverting the order fails the first; disabling
expansion fails the second. **Each mutant is judged by the test the suite names for it, not the nearest one:**
`controller-run-dir-override` is judged by `test-hardening-tools.sh` (`test-mutations.sh:475`), and I first
checked it against `test-controller-config.sh`, which reported a false "survives". Verified killed with its own
witness: `FAIL: environment run directory did not override the local configuration file`.
expansion fails the second. **The two widenings below remain open.**

Filed from the B658 review (2026-12-13) as deliberately out of that fix's scope, because both pre-date the
statement-refusal change and neither is the defaults-run hazard B658 was about:

- `KEY=value # comment` — the parser keeps `" # comment"` inside the value (the `#` is inside the `eval`'s double
  quotes) while `. file` stripped it. A host file whose author expected a comment gets a different setting, silently.
- `KEY='a'$(cmd)` and `KEY=abc'def'` — valid shell that parses as concatenation: `eval` yields `'a'<output>` /
  `abcdef` and never refuses. Sourcing executed them; the parser silently reinterprets.

The refusal (statements, stray `=`, `export` without `=`, `+=`, both ANSI-C shapes, failed expansion) is honest;
these two are the remaining silent reinterpretations. Close when each shape either refuses with the file/line/token
message (preferred) or is documented in `docs/CONFIGURATION.md` as a supported-but-different value form **with a
test that pins it**.

## CTL-120 — the route/account/model surface is not one decision, and `start_job` cannot start two of the routes that exist

**Filed 2026-12-13 from the hostobs sub-controller, after it spent four calls proving that a capability
already existed.** `pi-impl.sh` implements `PI_ROUTE=openai-codex-volker|openai-codex-github2`
(`pi-impl.sh:1287-1295`), `pi-review.sh` accepts `--account openai-volker|openai-github2` (`:158-163`), and
`README.md` documents the family well ("OpenAI subscription routes"). A controller asked for a gpt-6.2-sol
review anyway tried `codex exec` first, found a trust-directory refusal, then concluded from
`~/.pi/agent/models.json` (Open Design + Google only) that pi had no OpenAI provider at all. It had: the
provider lives per-agent-dir in `~/.pi-codex-<account>/`, which no top-level file mentions. The capability
was easy to implement and hard to find — that is a product defect, not a reading failure.

Three separate gaps, one entry because they are one problem:

1. **`start_job` (pi-ctl) cannot start the subscription routes.** The tool's route enum is
   `["luna", "sol", "deepseek-pi", "deepseek-pi-volker", "deepseek-pi-github2"]`
   (`pi-ctl/core.mjs:2131`, mirrored by the `pi-impl` route list at `:1303`), and its `account` enum for
   `pi-review` is `["volker", "github2"]` (Open Design). So a controller that must start pi implementer
   jobs with `start_job` — the documented rule — has **no supported way** to start a
   `openai-codex-github2` job; it must bypass the tool with a bare launcher call, losing the run record,
   the pane lock and the monitor integration. `pi-review.sh` already accepts the account, so the gap is
   the tool's enums plus their tests, not the wrappers.
   A second, measured witness (2026-12-13): `job-check.sh` refuses the same name — its route
   `case` at `:77-98` lists `luna`, `sol`, the five `deepseek*` names and `opencode`, so a review
   started on `openai-codex-github2` cannot be checked with its own route and the controller must
   pass `none` and lose the trailer verdict. Two tools, one vocabulary, two enums, one missing.
2. **`model-defaults.json` does not know the pi subscription accounts.** It is documented as "the ONE
   place model effort defaults and account entitlement live" (`README.md`, "Which launcher, which
   harness, which account") yet its `accounts` object lists `codex:github2`, `codex:volker` and the two
   Open Design homes — no `pi:openai-codex-*` entry, although per-account entitlement is exactly what
   those directories carry (`~/.pi-codex-github2/settings.json` names
   `openai-codex/gpt-6-luna: xhigh` and `openai-codex/gpt-6.2-sol: medium`). Anything that reads this
   registry to choose an effort therefore cannot see the provider at all.
3. **The `codex:github2` entitlement note is stale.** It records `gpt-6.2-sol` as `catalog_only_models`
   ("a catalog listing is not an entitlement"); measured 2026-12-13, `codex exec -m gpt-6.2-sol` under
   `CODEX_HOME=~/.codex2` answered. An entitlement record that is wrong in the safe direction still
   steers a controller away from the strongest route it has.

**The larger observation (operator, 2026-12-13):** the kit has several harnesses, providers, accounts,
models and efforts for different roles, grown one at a time, and a controller has to reverse-engineer
which combination to use. The direction to implement, not merely to document: **one resolver** a
controller calls with a role and a constraint — e.g. `ctl route --role review --tier strong
--host github2` or `ctl route --role implement --budget cheap` — that reads `model-defaults.json` (effort
defaults, entitlement, account state), the wrapper's own supported routes, `start_job`'s enum, and the
recorded limits/oracle state, then prints the launch line it would use, with refusals that name the
missing fact. Defaults live in that resolver and the registry; no launcher invents one. A README table
(`README.md`, "Every route in one table") is the interim map until the resolver exists — it is a
documentation fix, and documentation is what failed here.

**Close when:** a test starts `openai-codex-<account>` through `start_job` and reads the run record it
produced (RED first: the enum refuses today); `model-defaults.json` carries both pi subscription accounts
with their measured entitlement, and a test fails if a cited account is missing from it; the stale
`codex:github2` entry is corrected to the measurement; and the role→route resolver, if built, is the only
place a launcher's default comes from.

## CTL-120 — nothing applies the Docker credential generation to a non-interactive agent shell

> **ID collision (2026-12-13):** a second entry above also carries `CTL-120` (the route/account/model
> surface). Two sections, one id, so a reference to `CTL-120` does not resolve to one defect. This file's
> rule is that ids are allocated sequentially with no other allocator; whichever session owns the later
> section must renumber it, and the table row above names only one of the two.

Measured 2026-12-13, releasing `mdt-cockpit`: two `cmru release` attempts and one
`tester-unified/build-image.sh` attempt each died at *"Failed to pull base image"* with
`error getting credentials - err: exit status 255`. The cause is documented and the fix exists —
`mdt-cockpit/scripts/mdt-docker-auth.py` — but **nothing calls it from a non-interactive shell**.

The mechanism, measured: the Dev Containers extension writes `credsStore: dev-containers-<generation>`
into the persisted `~/.docker/config.json`, naming the generation of the window that connected last;
that helper forwards over `$REMOTE_CONTAINERS_IPC` to that window's server. Docker consults `credsStore`
before the config's own `auths` and the image's inferred entry, so a helper that cannot be reached
fails *every* lookup: a plain `docker pull`, every BuildKit base-image resolve, `docker login`'s
attempt to store a login. `profile.sh` runs `eval "$(mdt-docker-auth env)"` for **interactive** shells
only, so a pi/codex/tmux/gate shell inherits whatever socket started it. Measured here: config named
`3190035c-…`, the agent shell carried `f82955fd-…`; `eval "$(mdt-docker-auth env)"` made the pull and
the ghcr manifest inspect work instantly.

The gap is therefore not the tool but its **injection point**:
1. `scripts/controller/lib.sh`'s `controller_init` (or each launcher: `codex-impl.sh`, `pi-impl.sh`,
   `pi-review.sh`, `pi-ctl-launch.sh`, `h-*.sh`) should adopt the generation when `mdt-docker-auth.py`
   is reachable — the boundary is the cockpit's, the command is read-only and the alternative is a
   silently broken pull three layers away. A launcher that cannot apply it should print one INFO line
   naming `mdt-docker-auth check`, never fail the launch.
2. The failure text must be actionable somewhere: `ctl-doctor` should run `mdt-docker-auth check` and
   render `FAIL docker-credentials` with the exact `eval` line, the way it already renders config-file
   failures. `/usr/local/bin/mdt doctor` reports the state, but no *agent* runs `mdt doctor` before a
   build.
3. Image-build drivers (`cmru release`, `tester-unified/build-image.sh`, `mdt-cockpit/build-push.py`)
   should preflight it before the first pull, because their own error ("Failed to pull base image") is
   the one that hid this for three attempts. The cmru side is cmru's unit (asked in
   `.controller-state/.../reports/cmru-mail/`); the tester side is this repo's.

Close when a test plants a config with a non-resolving `credsStore` and proves `ctl-doctor` reports it
with the fix line, and one live probe shows a codex/pi shell launching a `docker pull` successfully
after the launcher applied the generation without a human typing the `eval`.

## CTL-121 — `cancel_wakeup` reports success, and the wake-up still arrives

**Filed 2026-12-13 from the hostobs sub-controller, which cancelled three wake-ups and had two of them fire
anyway.** The tool's reply is `Wake-up <id> cancelled.` (`pi-ctl/core.mjs:2115`), and a controller plans on
it — the whole point of cancelling is "I have decided this prompt should not arrive".

`cancelWakeup` (`core.mjs:1116-1128`) removes the entry from the persisted list and clears the in-process
timer. It does **not** distinguish the two states a wake-up can be in:

- **pending** — no injection has happened; removing the record really does cancel it;
- **claimed/queued** — `fireWakeup` (`core.mjs:1043-1047`) already ran `inject("pi-ctl-wakeup", …)` and
  marked `entry.queued = true`. The prompt is now a custom message inside pi's queue. The record can be
  deleted, the timer can be cleared, and the message **still arrives** when the session next takes a turn.

Measured in one session (2026-12-13): `wake-017583a4-c6e3-4111-bbbc-9fbb057790c6` was cancelled and fired at
06:51 with a 05:52 due time; `wake-e035e409-f4b1-40f1-b721-cb348f12e417` was cancelled at 08:53 and fired at
09:18 (it asked me to re-gate two jobs that had finished hours earlier and whose branches were merged — it
was replayed work, not work). The tool returning `true` is correct about what it did; the *message* it
prints is wider than that (the estate's "a check's message states a conclusion the code's comparison is
narrower than"): "cancelled" reads as "will not arrive", and the comparison is only "removed from the
pending list".

**Why it matters more than a stray prompt:** a controller keeps one wake-up armed as its monitoring
heartbeat, and it cancels and re-arms as jobs finish. If a cancel can silently fail to cancel, the
heartbeat duplicates, and a stale prompt re-runs a merge or a gate against a head that has moved — the
expensive version of this defect is a duplicated `--no-ff` merge or a lane run bound to the wrong sha.

**Fix (small, no retraction claim).**
1. `cancelWakeup` returns the entry's state: `cancelled`, `already-delivered` (claimed/queued and not yet
   confirmed), or `unknown-id`. The tool's text states the truth for the middle case — "the prompt was
   already accepted by the session and will still arrive once; nothing can retract it" — instead of
   "cancelled".
2. `list_wakeups` shows each entry's state (`pending` / `claimed`), so a controller can see which armed
   wake-ups are past the point of no return before it decides to cancel.
3. Tests: (a) cancel a pending wake-up ⇒ it never fires (exists today, keep it); (b) cancel a wake-up whose
   injection was accepted and left unconfirmed ⇒ the tool says `already-delivered` and the entry is
   removed, and a mutant that reports `cancelled` there is killed; (c) the reported state appears in
   `list_wakeups`.

**Close when:** the tool's own text distinguishes the three states, `list_wakeups` shows the claimed state,
and a test kills the mutant that reports success for a queued wake-up. The controller-side hygiene rule
("schedule one wake-up; treat a cancelled id as possibly still armed") is a workaround for this entry and
should be retired with it, not documented as policy.

## CTL-122 — the harness's own model id wins over the launcher's env, so the tier alias is deleted, not relabelled

**State:** implemented-in `4657ee26f` (launcher, shipped settings, docs, shape guards); live
cockpit settings + installed launcher updated 2026-12-14 · **Severity:** medium ·
**Owner:** vbpub-agctl (kit) + mdt-cockpit (shipped settings) ·
**Links:** `mdt-cockpit/customization/claude-od.d/settings.json`, `~/.claude/settings.json` `modelSettings`, AGC-24,
`docs/design/agctl/DECISION-model-identity-20261214.md`

**MEASURED BEFORE IMPLEMENTING (lab, 2026-12-14, clean env + scratch HOMEs).** The first probe
of this round LEAKED: `lab.sh run` inherits this cockpit's env, where the settings `env` block
is applied to every Bash call, so the alias trio and a token reached the probe and two
"unpinned" cases answered for the real id. A second probe then answered "no model anywhere"
for the real id because an EARLIER probe had mutated the lab's `~/.claude/settings.json` —
claude PERSISTS the resolved model into that file's top-level `model`. Both are corrections to
the record, not findings about the route. Re-measured with the COCKPIT's own shape
(`model: sonnet` in the user settings):

| case | user `model:` | aliases | `ANTHROPIC_MODEL` | result |
|---|---|---|---|---|
| A | `sonnet` | present | — | exit 0, served `deepseek-v4.1-flash-eco` |
| B | `sonnet` | deleted | real id | exit 0, served `deepseek-v4.1-flash-eco` |
| C | `sonnet` | deleted | — | exit 1, refused `claude-sonnet-5-5` |
| D | real id | deleted | — | exit 0, served `deepseek-v4.1-flash-eco` |

So **`ANTHROPIC_MODEL` outranks the user settings' `model: sonnet`** (B), and **deleting the
aliases ALONE is the half-applied state that fails on the route** (C) — which is why the
launcher refuses an unpinned session at launch rather than leaving the CLI to invent an
Anthropic id. Two conveniences the shipped file also lost are real: `deepseek-v4-pro` and
`deepseek-v4-flash` ARE served ids (measured), so `--model sonnet|opus|haiku` is now refused
BY NAME instead of mapping. The compaction window is **300000 globally**, not 328000: the route
budget is the CEILING, and a trigger AT it would let the summarising request be the one that
overflows. `[1m]` remains in the footer — the harness logs `unrecognized_model` and assumes
1000000 for an id it does not know (DEC-006: one explicit number, not the guess).

**Measured 2026-12-14.** The cmru controller pane (`claude-od --resume 1b51f133`) DISPLAYS `sonnet[1m]` while its own
transcript's last usage row names the model `deepseek-v4.1-flash-eco`. So the alias maps correctly at the wire, and the
displayed name is the tier alias plus the CLI's 1M guess for an id it does not know.

**The finding that changes the design.** `~/.claude/settings.json` carries `modelSettings.<id>.autoCompactWindow` for
`claude-sonnet-5`, `claude-fable-5`, `claude-opus-5-5`, … and for `deepseek-v4.1-flash-eco` (300000). Those rows are
harness settings keyed by the REAL model id, and in this pane they apply — so at least one resolution path uses the real
id, not the alias. If the session's model were resolved through the env alias, `deepseek-v4.1-flash-eco`'s 300000 row
could not be in force at all.

Conclusion: do **not** try to fix the display with `ANTHROPIC_DEFAULT_<TIER>_MODEL_NAME` /
`ANTHROPIC_CUSTOM_MODEL_OPTION` (AGC-24's first approach). Label the env ALIASES and the real model becomes a tier label
that can go stale against `modelSettings` and `autoCompactWindow`. **Delete the three aliases**; set the launcher's model
with **`ANTHROPIC_MODEL`** (a real model id; the same variable a user's `~/.claude/settings.json` uses), so the id the
session runs and the id it prints are the same one. If `ANTHROPIC_MODEL` is not honoured on the OD route, the launcher
refuses an unset/unknown model by name rather than silently re-introducing an alias.

**Also required with the deletion:** `claude-od` must refuse `--model sonnet|opus|haiku` when the tier vars are absent —
otherwise the CLI sends a literal Anthropic id to the Open Design gateway and the 404 surfaces as "model not found",
the exact failure the launcher's base-URL check already refuses to let through.

**Verify in `lab.sh`** (never in the cockpit): (a) `ANTHROPIC_MODEL=<id>` is honoured on the OD route; (b) the footer then
names the real id and drops `[1m]`; (c) `modelSettings.<that id>.autoCompactWindow` is the number in force. Only then
delete the aliases from the shipped settings too, and reconcile the shipped `200000` against the real `300000`.

This SUPERSEDES AGC-24's relabel approach; AGC-24 stays as the record of the drift and the denominator defect.

## CTL-123 — per-call hook records cannot be attributed to a session

**State:** open · **Severity:** medium · **Owner:** vbpub-agctl · **Links:** `scripts/controller/hooks/ctx-hooks.py`,
`.controller-state/hooks/hook-log.jsonl`, AGC-25, NL-97

**Measured 2026-12-14.** Every `PostToolUse` record carries `ctx`, `inform`, `urge`, `force`, `soft`, `kind`, `state` and
a `keys` list — and every per-call record's `keys` includes `session_id` and `transcript_path`, but the record itself stores
neither. Two controllers share this one state dir, so 2897 per-call rows cannot be separated into two sessions.

Consequence: the question "is session X's pressure note firing, and at what fill?" cannot be answered from the log; it
had to be answered by grepping `1b51f133` (36 hits, all `readback`/`SessionStart`) and then reading the transcript by hand.
`SessionStart` and `readback` DO carry the session (in `readback`'s path), so the gap is only the per-call band — the part
that actually shows the ladder in action.

**Wanted.** Add `session` (the id, or a short hash of it) and `model` to the per-call record. That is exactly the pair
NL-97's pressure verb needs to report `fill` against the denominator actually in force, and exactly what AGC-25 needs to
say WHICH session is at a boundary. It is a one-field change in `ctx-hooks.py`'s log call, not a new mechanism: the values
are already in the hook input (`keys` proves it).

**Why medium.** Without it, every future diagnosis costs a transcript read, and an operator question of the form "did my
session get told?" is unanswerable from the tool's own log — the state dir becomes write-only evidence.

## CTL-124 — a codex steer can sit unsent in the composer and the launcher calls it success

**State:** implemented 2026-12-14 — `codex-tmux.sh` receipt + `ctl steer -H codex <pane> <file>`;
guarded by `tests/test-codex-steer.sh` (six REAL lab frames). · **Severity:** high · **Owner:** vbpub-agctl ·
**Links:** `scripts/controller/codex-tmux.sh`,
`scripts/controller/pi-ctl-launch.sh`, peer vbpub-47 (measured 2026-12-14)

**Measured by a peer lane, not inferred.** A steer pasted into a BUSY codex pane (`load-buffer` + `paste-buffer` +
`send-keys Enter`) printed `STEERED` and then sat **unsent in the composer for ~20 minutes**. Codex accepts text
mid-turn only via `Tab` ("tab to queue message" in its footer, which moves it under `Queued follow-up inputs`).
The operator, not the tool, noticed.

**The same shape is in the launch path.** `codex-tmux.sh` ends by grepping the pane for the brief's first 25
characters and printing a WARN on a miss. A committed message and an unsent composer render identically to
`capture-pane`, so:
1. the check cannot distinguish "submitted" from "still in the composer";
2. a hit is not a receipt either (a peer's brief had landed AND the probe matched, so the probe proves nothing);
3. it exits 0 with a WARN, so the caller proceeds believing delivery succeeded.

**Wanted.** After paste + Enter, poll ~30 s for the SENT signature — an empty composer (`› Ask Codex to do
anything` with no user text under it) plus either a `Queued follow-up inputs` block or the text gone. If the
text is still in the composer (footer shows `tab to queue message`), send `Tab` and re-check. If it still is
not queued, **exit with a distinct non-zero code** (4 = accepted by the composer but not submitted) instead of
WARN + 0. Then a `--steer <pane> <file>` verb with the same check: steering now has a real contract, and the
peer hit it twice in one session.

**Not fixable by a longer sleep.** The failure is that "pasted" was treated as the receipt; the receipt has to
come from the composer's own state, the same way `ctl compact` preflight reads the pane instead of trusting its
own keystroke.

**MEASURED MYSELF IN THE LAB (codex 0.169.1) — and the peer's three tells are INCOMPLETE.**
The composer is the LAST row starting with `›` (a ONE-ROW prompt line, NOT a bordered `│` box; the first
extractor looked for `│`, found none, and called every state unsent). **After Enter the submitted text STAYS
in the composer for the WHOLE turn** — measured: it cleared only when the reply landed, ~35 s — so neither
"text present" nor "text gone" is a receipt. The real submission tell is `Waiting for startup  · esc cancel`;
a queued message shows `Queued follow-up inputs`; a running turn shows `esc to interrupt`. The implemented
receipt matches those, and `--steer` exits 4 when none is present (it never infers success from the paste).
**Peer's original three tells, kept for the record:** `tab to queue message` in the footer
= UNSENT; `Queued follow-up inputs` = QUEUED; both absent with an EMPTY composer = SENT. And the poll must treat
"the brief's text is still rendered under the composer" as unsent even when `capture-pane` also shows the same
text in scrollback: the transcript and the composer render identical text, which is why the current 25-character
probe cannot decide anything.

## CTL-125 — a brief's own scout clause licensed probing a CHECKOUT, and the run's report does not say so

**State:** open · **Severity:** low (process, not code) · **Owner:** the platform controller's brief template ·
**Links:** `.controller-state/platform/briefs/plat-readbackfix1.prompt.md` (`## HARD RULE`, line 182), the same file's
`## Where you work` section, `.controller-state/platform/logs/plat-readbackfix1.bash.txt` (lines 35-36, 39, 44-47, 84,
87-88), `.controller-state/platform/reports/plat-readback-fix1.md`, CTL-96, REVIEW-2026-12-14-foldin.md B4

**Filed 2026-12-14 from the fold-in review's B4, corrected against the delivered brief.** The review said the run
"records hook imports and probe shells despite the brief's cockpit ban". The probe shells are NOT the breach: the brief
itself licenses them, twice and in detail. The breach is narrower and the brief contradicts itself about it.

- **Two sections, each claiming to beat the other, and neither dated where it matters.** Line 109 opens
  `## Where you work and what you can use (binding; replaces older "git/grep/cat/sed only", "no tests, no gates" and
  "no tool probes" wording elsewhere in this brief)` — no date, and its own text says this brief's earlier "no tool probes"
  wording is replaced. Line 182 opens `## HARD RULE: no signals and no shell experiments in this devcontainer (added
  2026-11-26; overrides anything above)`. So "binding … replaces older" is followed by "overrides anything above"; a
  reader has to pick a winner from two identical claims of precedence, and the only date in either heading (11-26)
  is the one attached to the section that claims to be OLDER than the undated text it descends from. The permissive
  rule sits BETWEEN them, at lines 137-146, quoted below.

- **The probe shells are licensed, explicitly.** Line 144: "**Tool probes are allowed.** Before you read long manuals
  or guess, run the system tool: `--help`, `--version`, its man page, or a small experiment on scratch files that you
  create under `<worktree>/.probe/`". Line 128: "**Helper Python.** … you may run `python3 -c '...'`, a script on
  stdin, or your own script under `<worktree>/.probe/`". Lines 39/44-47/84-88 of the bash log are scratch-file probe
  shells and a `bash -x` of a fake extract; all of it is inside that licence. No signal was sent and PID 1 was not
  touched. **On this text the review's premise does not hold.**

- **The import IS forbidden, and the next line says so.** Line 129 continues the helper-Python sentence: it "must not
  import, execute or test project or application code (no `pytest`, no `unittest`, no script or module from a
  checkout)", and line 146 repeats the bound for tool probes: "never a script or program from a checkout". The log
  takes that bound apart in two ways:
  - **lines 35-36 import the checkout directly** — the only two `spec_from_file_location` calls in the whole log both
    target `"hooks/ctx-hooks.py"` and follow it with `exec_module`. That is a module from a checkout, executed.
  - **lines 84, 102 and 104 read `tests/test-ctx-hooks.sh` from a script**, and 84 lifts the fake extract out of the
    test's own heredoc into `.probe/fake-extract` so the probe can run it. (`104` *rewrites* the test file rather than
    probing it — that is ordinary editing and is not the breach; `105`/`107` touch only their own `.probe/` scratch
    files and are clean.) Executing a copy of a test body against a pre-gate head is the same prohibition by another
    route.

  Either way the probes exercised code from a HEAD TWO COMMITS BEFORE the one the gate judged, so what they observed
  is not what the lane passes.

**The contradiction inside ONE section is the real defect.** Line 113 tells the agent "helper and analysis Python is
fine here"; line 129, sixteen lines later in the same section, forbids importing "a script or module from a checkout".
A model complied with the first while breaking the second. `hooks/ctx-hooks.py` does not read as "application code" to
someone whose worktree is the thing it is editing, and no line says importing it is the boundary.

**And the precedence is unresolvable as shipped.** A reviewer, and the fold-in review itself, read the file and
concluded line 182's ban was in force; the run read the same file and concluded line 109's licence was. Both readings
are defensible, which is the finding: a brief whose governing section is decided by which heading's precedence claim
you believe cannot be audited from the run's report afterwards.

**Why it matters though nothing broke.** The gate is the only place tests run, and the run's own report
(`plat-readback-fix1.md`, `## Lane runs`) says six intermediate runs failed on its own new tests — i.e. the probes did
NOT substitute for the gate. But the report's `## Not claimed` closes with "Everything above is lane-tested against
fakes", which silently reads the pipeline that produced those fakes as sanctioned. A reader auditing process from
the report cannot see that a checkout-module import happened.

**Wanted, in the template (not this repo's code).**
1. One section only, and it should be the dated one. `## Where you work` currently declares "replaces older … 'no tool
   probes' wording" while `## HARD RULE` declares "overrides anything above" — the brief must not ship two headings
   that each claim the other gives way. Merge them, keep the 2026-11-26 date on the survivor, and drop the contested
   sentence from the other.
2. Say what "no script or module from a checkout" forbids in the `python3` line's own words: importing
   `hooks/*.py` or a `tests/*.sh` body with `spec_from_file_location` is importing — today a model reads "helper
   Python is fine here" and complies with the letter while breaking the rule.
3. Require the report's `## Not claimed` section to name every checkout import the run performed, or state
   "none"; the omission is the only thing that made this invisible.


## CTL-126 — a mutant that survives by EQUIVALENCE stops the whole lane, and the message reads like a defect

**State:** open (procedure lesson, not code) · **Severity:** medium · **Owner:** controller ·
**Links:** `tests/mutate-sources.py`, `tests/test-mutations.sh`, `scripts/controller/remote-gate.sh` (A10),
lane `rgw-20261214T200013-p1741466-suite-v1001`, CTL-118

**Measured 2026-12-14.** The suite lane on `a507c661c` returned `SUMMARY: FAIL checks=638 reported=452
killed=451` and its ONE real line was `remote-gate-budget-verdict: mutant survived`; the runner then
STOPPED, leaving 186 registered checks unstarted. The mutant had not found a defect. My A10 rewrite made
`lane_oom=1` require `$rg_verdict == ERROR`, so the `[[ $rg_verdict != BUDGET_EXCEEDED ]]` guard *inside*
that branch could never be false; mutating it to `true` changed nothing observable. **A survivor can be
EQUIVALENCE — dead code the mutation re-presents — not a hole.**

Three things follow:
1. **Read the FAIL's cause before believing the score.** `reported 452 of 638` is the SYMPTOM (the runner
   halts on the first survivor by design); the one line naming the mutant is the fact. A 452/638 figure
   looks like a mass failure and is not.
2. **When a rewrite makes a condition unreachable, delete the condition AND its mutant in the same change.**
   Leaving both is what made a green commit read red on mainline for a night: `a507c661c` had already been
   pushed by another session when its lane came back.
3. **A second survivor was a witness defect, not a mutant one.** `verdict-anchor` survived because its
   `not_contains` asserted the absence of `verdict:  BUDGET_EXCEEDED`, while the mutant prints
   `verdict:  note: run-gate: … verdict BUDGET_EXCEEDED` — which does not contain that substring. A witness
   that pins a NEAR value can be vacuous; pin the exact rendered form.

**Wanted.** No new machinery. The practice is: after any rewrite of a guarded branch, grep the mutant list
for targets inside it; run that project's full mutant sweep LOCALLY before launching a lane (the sweep here
takes ~20 min for 19 remote-gate mutants); and remove dead guards and their mutants together.

## CTL-127 — a Claude project controller launched by `ctl new` still carries no role, so its plan root is main's

**State:** FIXED 2026-12-16 in `6f187a4cc` · **Severity:** minor · **Owner:** controller ·
**Links:** `hooks/ctx-hooks.py` (`resolve_plan_role`, `plan_path`, `is_handover_call`), `ctl-new.py`
(the printed launch line), `claude-window.sh` (the pane env it forwards), `tests/test-resume-read.sh`
(the six AGC-43 witnesses), `tests/test-ctl-new.sh:135-172` (the launch-line assertions)

**Measured 2026-12-16 (AGC-43).** The forced-yield allow-list now builds the plan root from the
session's role: `CTX_ROLE`, else a managed pane's `PI_CTL_NAME` (`vbpub-<role>` alias), else `main`.
A pi-ctl pane exports `PI_CTL_NAME` (`pi-ctl-pane.sh:134`), so a pi project controller is covered.
A Claude window does not: `ctl new <project> --account <label>` prints
`RESUME_READ_STATE=<state> CTX_STATE_DIR=<state> ctl -H claude start --name vbpub-<project> ...`, and
`claude-window.sh` forwards only `RESUME_READ_STATE`/`CTX_STATE_DIR` into the pane (`pane_env`), so
the hook sees no role and treats the session as `main`.

**What that costs, and what it does not.** The READ half is unaffected: `resume-read.sh <role>` takes
the role on its own command line, and `resume-read.sh main` for a Claude *main* controller is right.
The WRITE half is the gap: at the forced yield such a session may write `<state>/../plan.yaml` (main's)
and not `<state>/<role>/plan.yaml`, i.e. exactly the collision AGC-43 removed for every session that
carries a role.

**Wanted.** The role is decided by the verb that launches the session, not inferred: `ctl new` adds
`CTX_ROLE=<project>` to its printed launch line, and `claude-window.sh` forwards it into the pane
alongside the two state values. Both tests already read that line, so the same change extends
`test-ctl-new.sh`'s assertion on the first argv elements and adds one forwarding assertion to
`test-claude-window.sh`. Do not "fix" this by widening the hook's roots back to the repo's
`plan.yaml`: a default that permits main's plan for every role is the defect AGC-43 removed.

## CTL-128 — two netcup mutants are recorded KILLED by a pytest COLLECTION error, not by their assertion

**State:** open, MEASURED 2026-12-16 (the AGC-54 fix round) · **Severity:** medium (a mutation score that
says KILLED when the killing test never ran is a false certification, not a missing check) · **Owner:**
controller · **Links:** `tests/test-mutations.sh:713-720` (the two `expect_killed` invocations),
`expect_killed` in `mutation-runner.sh`, `libraries/cli-extended`'s CLI-case guard
("for a focused (partial) run, pass --cli-case-partial"), AGC-54

**Measured.** The two netcup mutants are judged through pytest NODE-ID selections:

```
pytest -q -p no:cacheprovider tests/test_remote_gate.py::test_collect_refuses_an_unbound_pass_and_leaves_no_pass_result
pytest -q -p no:cacheprovider tests/test_remote_gate_repos.py::test_job_places_bundle_base_before_run_gate_pass_through
```

cli-extended's CLI-case guard refuses a PARTIAL collection unless `--cli-case-partial` is given, and it
refuses it at COLLECTION time, i.e. before the selected test runs: the run exits **4** with
`no tests ran in …` and hundreds of `CLI case … references uncollected test` lines. `expect_killed`
treats any non-zero status as KILLED, so both mutants score KILLED although no assertion evaluated them.
Control measurement for the same selection, 2026-12-16: with `--cli-case-partial` the mutant run exits
**1** with `1 failed` and the argv assertion that names the defect — the mutant is properly killed; the
unfixed *module* run of the same test also exits 1 for the intended reason.

**Why it matters here.** A mutant killed by a collection error cannot tell anyone when the behaviour it
guards regresses: `remote-gate-base-after-pass-through` and `remote-gate-collect-unbound-pass` are exactly
the two guards on remote-gate's argv and PASS binding, so the surface where a wrong argv would ship is the
one whose witness is not actually executed.

**Wanted.** Pass `--cli-case-partial` on both invocations (a focused run is what they are), and make
`expect_killed` prove the kill rather than infer it from an exit code: either assert the killer's log
carries at least one executed test (`1 failed` / a failed test id), or refuse a killer that reports
`no tests ran`. The second half is the general fix — any future killer with a broken selection would
inherit the same false KILLED.

## CTL-129 — `test-hardening-tools.sh` leaks its lock holders, so a later test file hangs forever

**State:** open, MEASURED 2026-12-16T16:56Z while an AGC-46 implementer ran its test sweep ·
**Severity:** medium (a HANG, not a failure — it burns a whole run's wall clock and looks like
"the change broke the suite") · **Owner:** controller · **Links:**
`tests/test-hardening-tools.sh:475-486` (`hold_lock`), `:398-404` (the resume-claim holder),
`:17` `ROOT=$(mktemp -d …)`, `:19` `trap cleanup EXIT`; `tests/run-suite.sh:82,150`

**Measured, three instances.** Every holder is a backgrounded subshell
`( exec 8>"$lock"; flock 8; printf 'locked\n' > "$ready"; IFS= read -r _ < "$release" ) &`.
The script's own reader is `IFS= read -r _ < "$ready" || fail …`. When the fixture directory is
removed while the script is between those two points, the reader's open fails → `fail` → `exit 1`.
**Bash does not run the EXIT trap while jobs are still alive**, so `cleanup` never deletes anything
(it was already deleted) and the two holders stay forever, blocked in `wait_for_partner` on a
`read` whose FIFO writer no longer exists. The live ones measured:

```
pid 1568224  bash tests/test-hardening-tools.sh   cwd .worktrees/agc46-compact  started 16:38Z
             wchan=wait_for_partner  fd8 -> /tmp/controller-hardening-test.nwlQi2/locks/gate-one.lock (deleted)
pid 1568227  same, gate-two.lock (deleted)
pid 3622965  same shape, cwd .worktrees/route-selection-20261213, etimes 267010 (THREE DAYS)
```

The third one proves it is not new. The visible symptom in the field was a pi implementer's
one-shot bash sweep sitting on `test-hardening-tools.sh` for 13+ minutes with zero CPU — the
implementer then cannot finish its report, and a controller reading `EXIT=0 OUTCOME=UNCOMMITTED`
cannot tell "wedged" from "still working" (the same ambiguity AGC-55 exists to remove).

**THE PART THAT MAKES IT A HANG AND NOT MERELY A LEAK (measured 17:10Z, 33 minutes in).** The
orphaned holders inherited the SCRIPT's stdout/stderr, which is the tool call's own output pipe
(`pipe:[675829314]`). The script has long since exited, so the tool call's reader (`tail -3`, pid
1566530, the only child left) waits for EOF on a pipe that TWO UNRELATED ORPHANS still hold open
by their fd 1/2. **A tool call whose child finished can therefore never return**, and nothing in
the harness bounds it — pi's bash tool has no timeout. That is the general shape: any backgrounded
job leak in a test file inherits the harness's pipe and turns a finished command into an
unbounded call.

**Wanted.**
1. Bound both helpers: `read -t` with a heartbeat, or read with `timeout`, so a vanished FIFO
   ends the holder instead of parking it; and/or `exec 8>&-` past the read.
1a. **The holders must not inherit the caller's pipe**: launch them with the fixture's own
   log/`</dev/null` and `exec 1>&- 2>&-` (or `&>/dev/null`), so even a leaked holder cannot make
   a finished tool call unreturnable. This is the part that turns a leak into an outage.
2. `cleanup` must reap what the script itself spawned: record the holder pids in a file under
   `$ROOT` and `kill` those EXACT pids (a pid the script started and recorded is permitted; a
   pattern kill is not).
3. A witness in the shape of the failure: remove the fifo mid-block in a bounded harness and assert
   the script exits AND no holder outlives it (compare a pre/post snapshot of the pids it recorded,
   never a `pgrep`).
4. `tests/mutate-sources.py` is unaffected (this file is not a mutation target), so no lane
   re-baseline is needed for the change itself.

**Not yet cleaned up:** the three live holders above are still parked. They are harmless at zero
CPU but they deny nothing, and killing them needs the operator's say-so under the pid-signal rule.

**What landed (2026-12-16, `6f187a4cc`).** `ctl new` prints `RESUME_READ_STATE=… CTX_STATE_DIR=… CTX_ROLE=<project>
ctl -H claude start …` and `claude-window.sh` forwards `CTX_ROLE` into the pane beside the two state values
(the pane is handed NO `CTX_ROLE` when the caller set none, so an unconfigured session still resolves to
main). The hook's permitted roots were NOT widened. Witnesses: `test-ctl-new.sh` asserts the exact printed
order (state, state, role, argv) and that the constructed pane command carries the role;
`test-claude-window.sh` asserts the role reaches the launched command and that a role-less launch passes none
(that file ran in NO lane before this change, so `tests/run-suite.sh` now runs it).

## CTL-130 — `ctl compact`'s multi-file apply is not crash-atomic, by design

**State.** A5's serialization clause landed 2026-12-18: one `O_CREAT|O_EXCL` claim file
(`.ctl-compact.claim`) is held across plan-and-apply and released in `finally`, so a second
`ctl compact` on the same state dir refuses loudly with the holder's pid instead of planning
against a tree the first is halfway through applying. A claim whose holder is gone (no `/proc`
entry, or a recycled start time) is reclaimed by the next caller rather than obeyed, so one kill
cannot make a state dir uncompactable.

**The limit, stated rather than engineered away.** The plan half is exact-once: every artefact is
computed and every refusal decided before the first byte changes, so a REFUSAL changes zero bytes
and frees the block number it would have consumed. The APPLY half is four `write_atomic` renames
(archive, STATE, guidance, prompt), each atomic on its own. A process killed BETWEEN two renames
leaves the later element unwritten while the earlier one landed. There is no journal, no pending
file and no replay: a rollback subsystem is 50 lines of machinery for a window that wall-clock
reasoning says is vanishingly small, and the operator's standing rule is "keep simple: known
issue / by design is fine". The recovery is the one this tool already documents: the files that
landed are the recovery, and a re-run is refused as ALREADY APPLIED only when the block is
byte-identical, so a half-applied run reports its own state rather than inviting a renumber.

**Not addressed here:** finding 5's OTHER clauses (compute-before-write at `2c60d1171`, minimal
rotation at `d372b35ba`) were already fixed; findings 6/7/8 (socket/pane/session binding,
receipts, path containment) belong to a different unit.

## CTL-131 — a test that must FREE a flock cannot hold it in the shell that forks the client, and the leak's real cost is an UNRETURNABLE tool call

**State:** open, MEASURED 2026-12-18 while writing CTL-62's ticket witness (fixed at `64dca4d45` only
by working around it) · **Severity:** medium (it produced a 90-second rc=124 TIMEOUT and then a hang
that outlived every kill I sent, and CTL-129 documents the same final shape in a different file) ·
**Owner:** controller · **Links:** `tests/test-remote-gate.sh:888-905` (the slot-4 sibling hold, the
workaround that landed), `tests/test-hardening-tools.sh:475-486` (CTL-129's holder),
`:398-404` (CTL-129's resume-claim holder), `scripts/controller/remote-gate.sh:727` (`exec {mfd}>…`)

**The rule, stated once.** A descriptor opened in a shell is inherited by every child it forks
AFTERWARDS, and an inherited COPY of a descriptor keeps the flock alive. So this fails:

```bash
exec {fd}>"$slot"; flock -n "$fd"          # the TEST shell holds the slot
"$RG" ... "$lane" &                        # the CLIENT being blocked — inherits fd, holds the slot
client_pid=$!
# ...assert the client is WAITING...
exec {fd}>&-                               # closes the TEST's copy; the CLIENT still holds it
wait "$client_pid"                         # the client can never be admitted: it blocks ITSELF
```
Measured: rc=124 after 90 s, and after `kill` the wrapper's own `wait` still did not return, because
the killed wrapper's child had inherited the same descriptors AND the harness's stdout pipe.

**The fix shape (what landed in test-remote-gate.sh).** Hold the lock in a SIBLING that shares nothing
with the client: `bash -c 'exec {fd}>"$1"; flock -n "$fd" || exit 1; exec sleep 300' _ "$slot" &` — it
forks before the client exists, so no descriptor is shared; `kill` that exact pid and the slot is
genuinely free. The test then `wait`s on the SIBLING and the CLIENT separately, and both return.

**What is NOT fixed and should be, on CTL-129's own reasoning (items 1a/2/3 there):**
- Every holder in this kit should be launched detached from the caller's pipe (`</dev/null`, `&>/dev/null`
  or `exec 1>&- 2>&-`), so even a leaked holder cannot make a FINISHED tool call unreturnable. My sibling
  above still inherits the tool call's stdout — I only survived because I always killed it.
- A fixture that spawns a holder should RECORD its pid under `$ROOT` and `cleanup` should kill those
  exact pids (permitted pids it started itself; never a pattern kill).
- The general witness: a test file that holds ANY lock across a fork must prove both that the client
  eventually returns and that no holder outlives the script — a snapshot of the pids the script recorded,
  never a `pgrep`.

**Why this is not merely a test-hygiene note.** The two observed symptoms are what a controller actually
sees: a lane-level `rc=124` that reads as "the change broke something", and a tool call that never
returns at all. Neither names the lock, so the diagnosis cost is a whole session's worth of probing — as
it was here. Worth a shared helper (`hold-lock-outside <file> <seconds>` printing the pid) that every
test file can use instead of re-deriving this rule.

## CTL-132 — nothing converts "idle AbOVE the compaction threshold" into a compaction for an INTERACTIVE Claude pane; `compact_at_tokens` has exactly ONE consumer and it is pi-only

**State:** open, MEASURED 2026-12-18 on the wp-aio controller's own stop at `[18:53Z ctx 242k]` ·
**Severity:** medium (a controller session ends a turn at 242k, sits idle, and is never compacted;
the next turn re-reads the whole 242k cold, and if the session is instead picked up later the cache is
gone and the operator pays both) · **Owner:** controller · **Links:**
`context-policy.json` `controller.compact_at_tokens = 150000`, `pi-ctl/core.mjs:47,394` (the ONLY
code consumer, `triggerSelfCompaction` at `:2044` called from `pi.on("agent_end")` at `:2300-2306`),
`hooks/ctx-hooks.py:1859-1865` (the `stop` mode — prints a note and returns 0, never blocks),
`ctl-keepalive.sh:206` (`ctx >= KEEPALIVE_CTX_MAX` → `skip … "compact instead"`, a SILENT skip),
`.claude/settings.local.json` (hooks `Stop`/`PostToolUse`/`PreCompact` ARE registered for this repo)

**What was measured, and the honest shape of the gap.** The operator asked: a session stopped at
242k — was that not a good moment to compact, does the harness offer idle compaction, and why did the
controller not self-compact? Answers, each checked rather than assumed:
1. **`compact_at_tokens=150000` is honoured by exactly one code path, and it is pi.** `grep` over the
   whole repo finds three files naming it: the policy file, a design doc, and `pi-ctl/core.mjs`. In
   `core.mjs` the trigger is `pi.on("agent_end")` → `triggerSelfCompaction` → `ctx.compact(...)`, i.e.
   the PI harness compacts ITSELF at `agent_end` when its own `getContextUsage` exceeds the threshold.
   That is a working mechanical implementation — but it belongs to `pi-ctl`, so it does not exist for
   an interactive Claude Code pane.
2. **The Claude-side `Stop` hook runs and does NOT act.** `ctx-hooks.py`'s `stop` mode emits
   `{"systemMessage": "[HH:MMZ ctx Nk]"}` and returns 0. It has the fill in hand at exactly the moment
   the session goes idle (`[18:53Z ctx 242k]` is that message) and can neither block nor compact.
   A `systemMessage` is not shown to a session that has stopped.
3. **The keepalive treats above-threshold as "leave it alone".** `ctl-keepalive.sh:206` does
   `skip "$name" "$sid" "context $ctx >= $KEEPALIVE_CTX_MAX: compact instead"` — it declines to keep a
   warm cache, which is correct (a ping near the ceiling is waste), but the "compact instead" is a log
   string. Nothing compacts.
4. **The harness DOES have idle compaction, and it is THRESHOLD-gated, not
   opportunity-gated — this is now MEASURED, not assumed (corrected 2026-12-18 after
   the research pass; the sentence filed an hour earlier said "not established").**
   Harness 2.1.347 carries an `idleCompaction` setting (defaults **true**, offset
   ~104027052: "stop Claude Code from compacting a long conversation while the session
   is idle, or before your first message when you resume one whose prompt cache has
   expired"), and it demos itself in our OWN transcripts: two auto compactions with NO
   new user turn between turn end and boundary, ~55 min after the last turn
   (3300.6 s and 3107.3 s), each followed by the continuation message
   (`~/.claude/projects/-workspaces-vbpub/8a5b6d1c-*.jsonl:101510`,
   `30cb3a5f-*.jsonl:2269`). So "the harness never idles-compacts" is FALSE.
   **But the measured trigger is the WINDOW, not the stop:** 580 boundaries scanned, every
   2.1.347 auto boundary sits at preTokens **266,691-267,825** (~300k minus a ~33k
   buffer), and **no idle compaction ever fired below its trigger**. At 242k of 300k
   nothing was due, which is why that session was not compacted and why no machinery
   could have made it — **the harness's idle compaction cannot be turned into an
   opportunity trigger, only a decision (or a forced turn) can.**
   The three numbers must not be collapsed: `compact_at_tokens` **150k** (policy, pi-only,
   `pi-ctl/core.mjs:47`), `inform_tokens` **200k** (where the CLAUDE ladder first says
   "plan a voluntary stop" — the Claude side has NO compaction threshold at all), and
   the harness's ~267k effective window trigger. **Policy says 150k, Claude hears 200k,
   the harness acts at 267k.**
   Also measured, and it sharpens the "was the agent at fault" half: the 200k URGE DID
   fire (`9bc98e6b-*.jsonl:16712`, 18:19Z) — 34 minutes before the stop — so the agent
   was told ONCE and continued. That part is agent adherence; the 150k-vs-200k split
   is the tooling gap.

**Wanted (mechanically, in the controller kit, not in a brief).** The missing link is a single one:
`Stop` → "is the fill over `compact_at_tokens`?" → cause a compaction (or an operator-visible alert)
instead of only printing a note. Concretely, in rough order of preference — the first two are the
decisions this entry wants, and they are the controller's call, not an implementer's:
1. **Extend the `Stop` hook to ACT** — and the MEASURED lever is `{"decision":"block","reason":…}`,
   not a bare `systemMessage`. A Stop block makes the harness append `Stop hook feedback:` and give
   the session ONE more turn (measured in this estate:
   `nyxloom/docs/design/ctlstat/EXPERIMENT-compaction-steering-2026-11.md:87`). At fill >= the idle
   hint, emit it ONCE, guarded twice: on the harness's own `stop_hook_active` (which `stop` does
   NOT currently read — grep: absent) and on a per-session flag file (the experiment used one).
   Below the hint, keep today's `systemMessage`.
   **Two costs that must be stated:** a block FORCES another model turn (the agent may spend 20k
   learning nothing), and an unguarded block loops. It must never compress or touch the pane
   itself. **Use a NEW key** (e.g. `idle_compact_hint_tokens`), never pi's `compact_at_tokens`:
   the two harnesses have different economics and one key for both is how a ladder drifts.
2. **Make the keepalive's `"compact instead"` a verb**: the script already decides the session should be
   compacted and already owns the pane-id/lock machinery. The blocking rule is absolute and already
   documented: never compact a pane holding unsent operator text (the reason `ctl compact` refuses at
   its PREFLIGHT). Any automated path must go through that same preflight, not around it.
3. **Cover the interactive Claude class in whatever owns the trigger**, so pi-ctl and Claude agree from
   ONE policy value rather than pi having a working path and Claude having none.
**Do not build** a fourth ladder or a second threshold file for this. The policy file is already
the owner; the defect is that ONE harness (pi) reads a compaction threshold and the other (Claude)
has none. And **do not build an idle-compaction daemon**: every route to it (`compact-resume.sh`,
`ctl compact`) either types into a live pane or writes a handover payload over the live session's
own state files, and both already refuse a draft/dialog for exactly that reason
(`ctl-compact.py:237-268`, `resume-lib.sh:202`). There is no verb that compacts a pane without a
payload, and inventing one over a live handover is worse than the gap. **The honest limit: idle
compaction is the operator's decision, or one forced turn via fix 1.**

**Interim rule (BINDING, and it is what actually cost this session):** a controller turn that ends while
`[stop] ctx >= 150k` is a turn that should have handed to `ctl compact`. An agent that ended without
compacting did not "forget an instruction" — there was no instruction and no mechanism; the `Stop` note
told it the number in a message it never sees. The mechanical fix is what removes the dependence on
agents remembering.

**Related, and deliberately not merged into this entry:** AGC-65 (the cache TTL is not persisted per
provider/model, so a keepalive cannot know how long warmth lasts) and CTL-62's remaining per-HOME
admission clauses. Three separate defects in the same "the mechanical owner is missing" family.

## CTL-133 — `ctl state prune` DELETES the sections it removes and never archives them, while `ctl compact` does: one verb preserves by default, the other destroys by default (FIXED 2026-12-23)

**State:** **FIXED 2026-12-23** (`95b8b9a13`) — the removed WHOLE SECTION TEXT is appended to
`STATE-archive.md` in the same apply, ARCHIVE FIRST so a failed archive write can never leave the
text deleted AND unarchived; the archive text is part of the plan id, so `--apply` cannot archive
one thing and delete another; the `--plan` receipt names the archive path and the section count.
Witness `test-ctl.sh` asserts both halves (marker ABSENT from STATE.md, PRESENT in
STATE-archive.md) and is proven to fail without the fix. The operator's rule of 2026-12-23 that
prompted the fix: *"prune must use explicit override, otherwise forbidden. the controller need to
actively decide which content to prune/update/archive/... we must not use mechanical stupid actions
on high level information!"* — the skill now forbids running it mechanically, plan-first, section
decisions made by the controller.
**Originally:** open, MEASURED 2026-12-18 on my own state file · **Severity:** medium (a verb whose name
says "prune" reads as housekeeping, and a caller who trusts it loses the exact text with no recovery
short of an unpruned copy) · **Owner:** controller · **Links:** `ctl-state-prune.py:1-8` (the docstring
names removal, atomicity, selectors — and never mentions an archive), `ctl-compact.py` (whose rotation
DOES write `STATE-archive.md` with the exact text, which is why two verbs with the same effect on a
state file behave differently)

**Measured.** Pruned four superseded sections from `.controller-state/agctl/STATE.md` to get under
the 15,000 B cap: `before 18307 B, 11 sections` → `after 11604 B, 8 sections`.
`grep -c '02:45Z' .controller-state/agctl/STATE-archive.md` → **0**. The four sections were gone
from the tree entirely. I recovered them only because I had made a `/tmp/STATE-before-prune.md`
copy first, then appended **5519 B** back into the archive by hand.

**Why this is a defect and not a design note.** The two users of this verb are the same caller: an
agent at a context boundary, under pressure, doing housekeeping. `ctl compact` rotates and PRESERVES
(the archive is the whole point of its A5 work — "the archive holds exactly what was rotated out" is
one of its own CHECK items). `ctl state prune` removes and DESTROYS. Nothing in its help text says
so, and the verb is *more* dangerous precisely because pruning feels like the safe, smaller action.

**Wanted.** Either (a) prune writes the removed sections to `STATE-archive.md` with the same exact-text
marker `ctl compact` uses, making both verbs preserve by default; or (b) if destroying really is the
intent for some caller, that must be an explicit FLAG (`--drop`, not the default) and the help text
must say "removes WITHOUT archiving" in the first line. (a) is the right boundary: a state file is the
durable record, and a tool that quietly narrows it is the one place in this kit where housekeeping and
data loss are the same keystroke. Whichever is chosen, the witness is a prune that leaves the removed
text recoverable from the archive alone, with the unpruned copy deleted first.

**THE PRUNING TEST (operator, 2026-12-18, and it is better than a size test).** *"prune at the right
time is more important, and always be careful that pruned things are really irrelevant now, that state
does not contain things to be remembered like a decision/design reasoning... that should be somewhere
else. ... old decisions that are now in project docs, e.g. design notes and code, also probably need
no more persistence there. it is a high-level forward-oriented controller decision."*

So the test before pruning any section is NOT its size: **has this fact been relocated to a durable
home** — a project doc, a SPEC, a design note, code, `DECISIONS.md`, or a HANDOFF block? If yes it
leaves STATE. If it is a decision or design reasoning that lives NOWHERE else, pruning DESTROYS it.
STATE is forward-oriented, not a history.

This is where CTL-133 stops being tidiness and becomes data loss: `ctl state prune` removes without
archiving, so the one prune that matters most — the section whose fact has NOT been relocated — is
the one it silently eats. **Check each section against a durable home BEFORE pruning, and copy the
file first regardless.** A role whose plan is not printed by `resume-read.sh` (as AGC-43 records for
ciu) is the sharpest case: STATE may be the ONLY copy of a forward decision.

**Interim rule:** before `ctl state prune --apply`, copy STATE.md somewhere, or check afterwards that
the archive grew by the reported byte count. The `replaced:` line printing "removed N B, kept pointer
M B" is a measurement, not a promise that N B still exists.

## CTL-134 — `ctl compact` refuses a DUPLICATE handover block byte-for-byte but appends a STATE section unconditionally, so a hand-written section that the compaction also writes lands TWICE

**State:** open, MEASURED 2026-12-18 on my own state file · **Severity:** low-medium (no data loss — worse, silent
DUPLICATION inside the file a successor reads first under a size cap, so the duplicate displaces real history via
rotation) · **Owner:** controller · **Links:** `ctl-compact.py:116` (`already_applied_message`, the guard that EXISTS for
handovers), `ctl-compact.py:529` (`append_state_section`, which has no equivalent)

**Measured.** Compacting at 04:55Z, `.controller-state/agctl/STATE.md` ended up with the heading
`## 2026-12-18T04:15Z — CTL-62 TICKET FIXED ...` at BOTH line 3 and line 170: `diff` of the two bodies is one
trailing blank line, i.e. **byte-identical content, 2604 B vs 2603 B**. The file was **14208 B over a 13125 B
read cap** as a result. Removing the second copy restored it to **11604 B** (`/tmp/STATE-before-dedupe-0458Z.md`).

**Cause — the asymmetry, not the caller.** I had written that 04:15Z section by hand earlier in the session (the
normal controller practice). The compaction then wrote the SAME text as its `--spec -` STATE element.
`prepend_handover_block` refuses this case explicitly and by name: *"this payload is ALREADY APPLIED: block #N is
in the file, byte for byte ... This is NOT a mis-numbered block and NOT a retryable input error"*. `append_state_section`
has no such check, so the identical text is merged onto the end of the file. The caller did nothing a documented
workflow forbids — it wrote the state it owns, then compacted; the tool is what duplicated it.

**Why it costs more than clutter.** STATE is read under a **cap**, and rotation is what enforces the cap. A
duplicate consumes cap space that rotation then reclaims by pushing REAL older sections into the archive — so
the second copy is not free, it evicts history from the file the next session actually reads. It also reintroduced,
in a new form, the exact failure class the memory entry "After ANY hand-written HANDOFF block insertion ... grep the
RESUME HERE sequence" exists to catch: last time I ate a block by anchoring wrong; this time the tool duplicated one.

**The fix (one place, mirror an existing guard).** `append_state_section` should refuse when the section body it
is about to append is already present byte-for-byte in the current file, naming the same three facts
`already_applied_message` names (it is already applied; the file's mtime/size as evidence; nothing was written).
A near-duplicate (a section that merely repeats a heading) must NOT refuse — controllers legitimately append a
later section with the same title and a new stamp. Byte-for-byte is the right predicate because it is the one the
handover guard already uses, and the same reasoning applies verbatim.

**Witness to write:** a fixture that (1) hand-writes a STATE section, (2) runs the compact with the identical
text as its STATE element, (3) asserts a REFUSAL naming "ALREADY APPLIED" and that the file's byte count is
unchanged; plus (4) a control that a DIFFERENT section with the SAME heading is accepted and appended once.

## CTL-136 — `remote-gate.sh` cannot gate a project whose checkout is NOT this repository, so a controller role governing an external tree has no lane

**State:** OPEN, MEASURED 2026-12-18 while bootstrapping the `rustdesk` controller role ·
**Severity:** high (a whole class of role — a project in another checkout — cannot have its work gated at all, and the
first thing a reader will try looks like it worked) ·
**Owner:** controller · **Links:** `remote-gate.sh:299` (`project dir must be relative to the repo root and stay inside
it`), `remote-gate.sh:326` (`$repo` = the kit checkout), `remote-gate.sh:877` (`git -C "$repo" worktree add --detach
"$wt" "$sha"`), AGC-69 (the role-bootstrap half of the same use case), CTL-135 (NOT this entry — `8027a867f` used
CTL-135 for a BRIEF-TEMPLATE rule without a backlog row; the next reader grepping CTL-135 finds two unrelated things)

**ID note.** This is CTL-136, not CTL-135: the last FILED row is CTL-134, and CTL-135 is already a label in the tree
(`scripts/controller/BRIEF-TEMPLATE.md:24`, "CHECK THE BASE CONTAINS EVERY FILE THE BRIEF NAMES (CTL-135)"), filed by
commit `8027a867f` as a rule rather than a backlog row. Do not reuse 135 for this.

**Measured.** The operator started a controller role whose governed tree is `/workspaces/vbpro/rustdesk-downloader`, a
separate repository (`volkb79-2/vbpro`). Nothing in that tree is a vbpub project and it has no `run-gate.toml`.
`remote-gate.sh <host> <project-dir> <lane> <sha>` refuses at line 299 for any `project-dir` that is absolute or contains
`..`, and line 326 resolves `$repo` to the KIT checkout, so line 877 creates the throwaway gate worktree in the kit's
repository, not the project's. There is therefore no argument shape today that gates an external checkout: the refusal
is in code, not convention.

**Wanted (the smallest honest shape; a design decision, not a one-line fix).** A separate `--project-root <abs>` that
names a repository the kit may create a worktree in and whose `run-gate.toml` supplies the lane, while every existing rule
stays intact:
1. **Absolute roots are REQUIRED for this path and still refused for the default relative path**, so nothing that works
   today changes behaviour.
2. The **claim key stays `(project_dir, lane)`** with `project_dir` recorded as the ABSOLUTE root, so two different
   projects (or a project and a same-named path elsewhere) cannot collide in admission.
3. The **repo lock and worktree add/remove rules apply to THAT repository**; `CONTROLLER_REPO` stays the kit checkout.
4. Do NOT key a lane by an absolute path while still gating the kit's tree — that looks like it gated the project and
   is worse than the current refusal.

**Interim (recorded so a successor does not re-invent it).** Until this verb exists, an external-tree unit is evidenced
by an ACCEPTANCE RUN in that tree's own worktree (the project's own suite and a live bring-up), not by a registered lane.
Vendoring the external tree into vbpub to get a lane today is REJECTED for this role (DEC-001: a mirror drifts from a
live deployment tree).

**Witness to write:** a fixture repo outside the kit checkout with its own `run-gate.toml`; assert `--project-root` gates
THAT head (the run's `.wt`/meta records the external sha and the external repo path), that a relative `project-dir` still
refuses an absolute root, and that two projects with the same lane name and different roots do not share an admission
slot.

## CTL-137 — `ctl compact` certifies a payload against the cap it READ, not the cap a successor's reader USES: its `within_cap` is a lie whenever `fit_caps` scaled the role down

`implemented-in:` `c2bdf1d82` (ONE cap authority; the receipt now certifies against the EFFECTIVE cap `fit_caps` produces, not the declared one it read.)

**State:** FIXED 2026-12-23 (state line corrected; the fix itself shipped in `c2bdf1d82`, verified an
ancestor of origin/main, and its witness is present at `test-ctl-compact.py:613` asserting
`within_cap is False and over_effective_cap is True`). It was left marked OPEN with an
`implemented-in` line beside it -- a stale state line, which is its own trap for the controllers
being resumed. · **Originally MEASURED 2026-12-18 on the controller's own compaction receipt · **Severity:** high (the verb whose
one job is to tell a controller "your persistence is inside its cap" reports `true` about a file the successor is
already reading cut) · **Owner:** controller · **Links:** `ctl-compact.py:183-197` (`read_caps`, three `RESUME_READ_CAP_*`
keys and no knowledge of scaling), `ctl-compact.py:524-525` and `:550` (the `cap`/`within_cap` receipts),
`resume-read.sh:102-112` (`fit_caps`), `.env.controller:391` (`RESUME_READ_TOTAL=28000`)

**Measured.** The 10:52Z compaction reported `state: {bytes: 11618, cap: 15000, within_cap: true}` and a handover block
`within_cap: true` at 2975 B under `cap: 3000`. Running the reader on the same files immediately after printed
`STATE.md (11618 B, cap 13125 B)` and `newest RESUME HERE #132 block, lines 1-36 (2975 B, cap 2625 B)` — so the block was
**350 B past the reader's cap while the verb certified it inside its own**. A role WITH a `DECISIONS.md` prints nine
slices whose declared caps sum to 32000; `fit_caps` computes `scale = 4000` against `RESUME_READ_TOTAL=28000` and yields
STATE 13125, PLAN 1312, DECISIONS 3500, BLOCK 2625, UPDATES 1050, SUCCESSOR 1312, PRIME 2625, HEADINGS 262, SECTION8 2187.

**Cause.** Two cap vocabularies, one of them wrong. `read_caps()` reads the CONFIGURED caps as written; the reader applies
`fit_caps` to them first. A tool that reports against the configured number is correct only for a role whose caps sum
inside the budget (the plain topic with no `DECISIONS.md`) and wrong for every role that has one — which is most.

**Why it matters more than a notice.** This is the tool that the operator's pre-compaction decision depends on. A
controller asks it whether its state is fine, is told yes, and compacts; the successor then reads a fraction. The
compaction receipt is the one place the truth belongs.

**Witness to write:** compact a payload on a role with a `DECISIONS.md` and assert the receipt's `cap` equals the number
`resume-read.sh` PRINTS for the same file; assert a 2975 B block under a configured 3000 is reported OUTSIDE its
effective 2625 cap; assert a role with no `DECISIONS.md` (no scaling) still reports the configured caps, so the fix
cannot be "always print the smaller number".

## CTL-138 — the persistence notifier speaks a different vocabulary than the reader: it reports `plan.yaml` ZERO times, uses a 24576 B whole-file threshold that is not a read cap, and resolves a role's STATE.md to a different FILE than `resume-read.sh`

`implemented-in:` `c2bdf1d82` (the notifier calls the SAME authority (`ctl-hygiene.sh`'s `effective_cap` delegates to it), so it speaks the reader's vocabulary and reports the role's plan.yaml instead of zero times.)

**State:** FIXED 2026-12-23 (state line corrected; fix shipped in `c2bdf1d82`, verified an ancestor of
origin/main). Verified in the tool itself, not from the note: `ctl-hygiene.sh` now reports `plan.yaml`
(`P1-P3` read-geometry rules), and the surviving `24576` literals are H2's DOCUMENTED
manual-maintenance threshold (`:344-345`), explicitly not a read cap -- so it is not this defect.
· **Originally MEASURED 2026-12-18 · **Severity:** high (the only notifier aimed at controller persistence is silent
about the worst instance and reports a file no successor reads) · **Owner:** controller · **Links:**
`ctl-hygiene.sh:156-158` (`handoff_rules` file list), `:170-171` (H2's `24576`), `:75-77` (D1's own rationale),
`resume-read.sh:133-145` (`session_dir`), `:282-300` (`read_topic`)

**Measured, three ways.**
1. `grep -c 'plan.yaml' ctl-hygiene.sh` = **0**. The reader truncates `plan.yaml` hardest: `agctl` 16,746 B under cap
   1312 (**92%** invisible), `ciu` 35,437 B (**96%**), `wp-aio` 15,380 B (**91%**), `truenas` 8,716 B (**84%**).
2. H2 fires at a literal **24576 B**. STATE is read at 13125 B, so a 13,000 B STATE passes H2 and is 900 B over its
   real cap; a 40 kB HANDOFF is reported while only 2625 B of it is ever read. D1's threshold was fixed to READ
   `RESUME_READ_CAP_DECISION_FILE` from `.env.controller` for exactly this reason; STATE and PLAN were not.
3. Hygiene and the reader name ONE path and read TWO files. For `cmru` (session row `1b51f133-...`), hygiene reports
   `.controller-state/cmru/STATE.md` at **144,558 B** (mtime 2026-12-10) while the reader prints
   `.controller-state/sessions/1b51f133-.../STATE.md` at **14,565 B** (2026-12-17). So the report describes a file no
   successor reads and says nothing about the one that is. H1/H2 enumerate `<state>/<role>/STATE.md` directly and never
   consult `session_dir()`.

**Why it matters.** D1's own comment (`:75-77`) says it reports a share against the reader's cap "because reporting a
file as fine when every successor read already truncates it is the defect D1 exists to catch". The rule that comment
describes was written, then scoped to `DECISIONS.md` only. The same defect sits unfixed in the two files the reader cuts
hardest.

**Fix shape (do not build a second reader).** One cap authority shared with the reader (see CTL-137), and the notifier
reports PLAN / STATE / newest-block geometry for every derived role under the reader's own resolution. H1/H2 stay —
they report different true facts (block count, whole-file size) — but their wording must not imply they are read caps.

**Witness to write:** a role with a `plan.yaml` over its effective cap produces a finding naming plan.yaml (today the
file is mentioned zero times); a role with a session row whose session STATE differs from its central STATE makes the
notifier and the reader name the SAME path; a STATE of 13,000 B under a 15000 configured cap on a role that scales to
13125 produces a finding, while the same file on an unscaled role stays quiet.

## CTL-139 — a handover block whose header does not BEGIN its line is silently invisible: `resume-read.sh` serves an OLDER block, and nothing warns

**State:** OPEN, MEASURED 2026-12-18 by the `rustdesk` project controller on its own handover · **Severity:** medium
(latent, but silent and self-reinforcing when hit: a controller resumes from SUPERSEDED state believing it resumed
from the newest, and unlike AGC-71 there is not even a truncation marker) · **Owner:** controller · **Links:**
`resume-read.sh:212` (the selector), `resume-read.sh:214-216` (number + block extent), `resume-read.sh:207-217`
(`resume_block`), `ctl-compact.py:54` (`RESUME_BLOCK_RE`), `ctl-compact.py:504-507` (the prepend anchor)

**Measured.** A `HANDOFF.md` written with the preamble sentence `Newest first. Each block: \`` immediately followed on
the SAME line by the `## RESUME HERE #3 (…)` header was served as `#2`: `resume-read.sh rustdesk` printed
`[newest RESUME HERE #2 block, lines 43-73]`. The `#3` block was 2,514 B of correct, newer state sitting 40 lines
above it, and the reader reported nothing about it.

**Cause.** `resume-read.sh:212` selects with `grep -nE '^## RESUME HERE #[0-9]+'` — anchored at the line start. A
header preceded by any text on its line is not a candidate, so the selector falls back to the highest N it CAN see.
The failure is silent by construction: `capped()`/`emit()` only report a CAP, and this block is never selected to be
capped in the first place. This is the same family as AGC-71 (a cut announces the cut) but strictly worse, because
AGC-71 at least prints `TRUNCATED`; here the wrong block looks entirely healthy.

**How it happens (the mechanism, traced).** Two components disagree about what the anchor string means.
`ctl-compact.py:504-507` prepends a new block with `anchor = "## RESUME HERE #"` and `current.find(anchor)` — a
PLAIN substring search with NO line anchor — while `resume-read.sh:212` requires the header to BEGIN the line with a
digit following. So if a preamble DESCRIBES the block format and puts the literal fragment `## RESUME HERE #N (<UTC>,
…)` in it, `ctl compact` positions every subsequent block ABOVE that blurby line forever. The reader then sees only the
line-anchored REAL blocks, and the newest one it can see is whichever block last preceded the preamble. Insertion
pushes the misleading line DOWN the file but never out of the zone, so the error is **self-reinforcing across
compactions** rather than a one-off authoring mistake. (Confirmed to be a latent estate trap, not an active incident:
a sweep of `.controller-state/*/HANDOFF.md` found `rustdesk` is the ONLY file whose preamble contains the anchor
string — `c5` and `debian-rollback` mention `'RESUME HERE #N'` but never the `## … #<digit>` form, so their substr
position is 0 or a real block and they are safe.)

**Why it matters.** The readback is the ONLY continuity mechanism for a controller. Serving the wrong block does not
degrade quality, it reverts the successor to older facts while presenting them as current — and `#N is newest` is
exactly what the selector is supposed to trust.

**Witness to write:** a `HANDOFF.md` whose `#3` header shares a line with preceding prose must make
`resume-read.sh` print `#3` (or refuse), never `#2`; a block preceded by a blank line must still work, so the fix
cannot be "anchor harder"; a preamble that quotes the fragment must not become `ctl compact`'s prepend point; and a
file with NO line-anchored header keeps today's explicit `missing … no '## RESUME HERE #N' heading` diagnostic
rather than silently printing an older one. **Guard the trap at the tool:** a reader's parse error is the fix, and a
refusal from `ctl compact` when the found anchor is not at a line start would surface it at WRITE time instead.

**SECOND INSTANCE, same session, measured 2026-12-18 ~13:00Z (the trap re-armed ITSELF while being documented).**
`ctl compact` had earlier prepended a `#5` block at the plain-substring anchor — which was the PREAMBLE line
`Newest first. Each block: \`## RESUME HERE #5 (2026-12-18T13:00Z, rustdesk)` — i.e. the prepend literally glued the
new header onto the preamble sentence. Result: the file held a REAL `#5` block whose header did not begin its line,
and `resume-read.sh rustdesk` served **`#4`** (`[newest RESUME HERE #4 block, lines 39-76]`) while `#5` sat 33 lines
above it. So this is not only an authoring error to be avoided: **`ctl compact` itself produces it** whenever the
preamble contains the anchor fragment, which strengthens the case that the guard belongs at WRITE time. Repair used:
reflow the preamble to its own line, put the header at column 0, and reword the template so no `## … #<digit>` form
survives in prose (never wrap a template line — a wrapped continuation can also become a header). After repair the
reader served `#5` and the numbering was contiguous `#5..#1`. Note the repair must also restore the block's
EXTENT: the glued header had swallowed the preamble's trailing paragraph INTO the block.

## CTL-140 — the forced-yield message reads as if the agent must CREATE the two "output" files, and an agent that believes it loses the compaction

**State:** OPEN (found 2026-12-18, operator-reported; I reproduced the mechanism and measured it)

**The operator's report, verbatim:** *"another antipattern, controller cannot compact as needed to due
hard limit when it needs a override - it found a workaround that should not have been necessary."* They
pasted a wp-aio controller's transcript: a session past 300k context, denied by the forced yield, that

1. tried to `Write(/tmp/wpa-prompt26.txt)` — **denied** (the forced yield permits only Write/Edit
   under the state dir, the role's own plan file, and the scratchpad dir);
2. tried `Write(.controller-state/wp-aio/compact-prompt.txt)` — succeeded only on the **second**
   attempt ("Couldn't write file", then a Read, then it worked);
3. read STATE again to build a payload, then `Write(/tmp/wpa-state-readback.md)` — **denied again**;
4. finally gave up on the verb and wrote the handover **by hand** ("Writes are restricted to the
   state dir. Writing my compact inputs there") plus a HANDOFF block via Update, and ended the turn
   **without ever running `ctl compact`** — no helper launched, no resume prompt written, so the
   successor's re-priming depended on a hand-written file.

**MEASURED 2026-12-18 — the message is the defect, NOT the verb.** I tested the deny predicate
directly (`ctx-hooks.py: is_handover_call` / `launch_ok`) against the two commands the message
actually prints:

| printed form | passes its own deny? |
|---|---|
| the FALLBACK `setsid nohup .../compact-resume.sh "$TMUX_PANE" …` | **True** |
| `ctl compact --pane … --guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC' …` | **True** |

and, decisively, **`ctl compact --spec` does NOT read those two files at all**: with an EMPTY state
dir it passed every file check and reached the pane preflight
(`ctl compact: pane %1 runs 'zsh', not a Claude Code session`). `ctl-compact.py:1076` **writes**
`prompt_path` from the payload; the names are OUTPUT targets, never inputs.

So an agent needs to run **one** command and create **zero** files. The message nevertheless:
- lists "`=== GUIDANCE ===`" and "`=== PROMPT ===`" as payload *sections* (correct) but then shows
  `--guidance compact-guidance.txt --prompt compact-prompt.txt` inline, which reads as "you must
  supply these two files";
- never says those two names are **written by the verb**, are relative to `--state-dir`, and need
  not exist beforehand;
- never says **where the scratchpad dir is**, while telling the agent "Write/Edit under your
  scratchpad dir" passes. An agent that does not know the path guesses `/tmp` — which is denied —
  and concludes it cannot build a payload at all.

**WHY IT MATTERS BEYOND ONE WASTED TURN:** the forced yield is the LAST safety valve before a hard
context limit. The session it fires in is by definition the one that cannot afford exploration. A
message that sends it hunting for file permissions it never needed turns the valve into the failure
it exists to prevent — and the observed outcome (a hand-written handover, no `ctl compact`, no
launched helper) is exactly the "half-written handover" the message's own sentence warns about.

**THE FIX (message and one dest line; no behaviour change):**
1. State plainly that `--guidance`/`--prompt` are **names the verb writes**, relative to
   `--state-dir`, and that **nothing needs to exist beforehand**; the payload on STDIN is the only
   input.
2. Print the **scratchpad dir** if the harness supplied one (`hook["scratchpad_dir"]`), or say that
   no payload file is needed at all — which is the normal case, since `--spec -` reads STDIN.
3. Make the SPEC line copy-pasteable **as printed** (it currently ends `<<'SPEC'` with the body to be
   appended by the agent, which is fine, but the paragraph must say "append these four sections,
   then the line SPEC — do not create any file").

**Witness to write:** drive `is_handover_call` with a `Bash` call carrying the message's OWN printed
`ctl compact --spec -` form and assert True; then a `Write` to `/tmp/x` and assert False; and a
`Write` into `hook["scratchpad_dir"]` and assert True. A message that recommends a command must be
shown to pass its own gate (`counterfactual-must-mirror-the-advice`).

**Related:** CTL-127 (the forced yield's plan-path derivation), CTL-131 (a test that must FREE a
flock), and AGC-71/T6 (docs). Not the same defect as any of them.

## CTL-141 — the controller recorded "fixed and pushed to main" for a series that exists on NO ref; the hotfix was one `git worktree prune` from garbage collection

status: open
2026-12-18 (controller self-report, measured 14:05Z)

**WHAT I CLAIMED.** STATE.md's 13:50Z section and HANDOFF's RESUME HERE #134 block both say, in the
operator's own framing, that **"TWO FIXES ARE PUSHED TO main: `c2bdf1d82` … and `f2aa2ded2`"**, and
STATE's own 12:45Z section says `c2bdf1d82` was "committed, pushed and laned". The operator asked
for the AGC-71 hotfix to be **on main** and I reported it was.

**WHAT IS TRUE (measured, four independent ways).**
| check | result |
|---|---|
| `git merge-base --is-ancestor c2bdf1d82 origin/main` | **NO** |
| `git branch -a --contains c2bdf1d82` | **EMPTY** (no local branch, no remote-tracking branch) |
| `git ls-remote origin \| grep c2bdf1d82` | **NONE** |
| `git show origin/main:scripts/controller/ctl-persistence.py` | **does not exist** on main |
| `grep -c 'read_geometry' <origin/main:ctl-compact.py>` | **0** |

The series `c4d43f67e → 663159281 → 337981ef7 → c2bdf1d82` diverges from origin/main at `d6b92b1ee`
and main has advanced **25 commits** past that point. What IS on main is my **other** commit
`f2aa2ded2` (CTL-140) and `27576f57a` (the CTL-140 ticket) — so the sentence naming both commits is
**half true**, which is exactly what made it survive review: the push helper ran, produced no error
worth reading, and the CTL-140 commit in the same breath made the claim look confirmed.

**HOW IT NEARLY BECAME LOSS, NOT JUST A LIE.** At 14:00Z the series was reachable **only** from
detached `HEAD` in two throwaway worktrees (`/tmp/wt-green2`, and `.worktrees/agc71-read-geometry`),
i.e. from **no ref at all**. `git worktree prune` (which `/tmp` cleanup triggers on its own) plus a
`gc` would have discarded the operator's hotfix entirely, with my STATE asserting it was safe on
main. **A detached worktree HEAD is not persistence.** This is CTL-134's family — a record asserting
a durable outcome that no measurement backs — applied to the one artefact the operator was waiting on.

**FIXED IMMEDIATELY (as the defect was found):** branch `agc71-read-geometry-20261218` created at
`c2bdf1d82` and pushed to origin (`git ls-remote origin refs/heads/agc71-read-geometry-20261218` =
`c2bdf1d822a…`, verified). The lane's own `job.sh` already carries `SHA=c2bdf1d821a5…` and
`MAIN_SHA=763a0c40d521…` with `BASE_SHA=''`, so the lane judges that exact tree — but that is a
**computed verdict on a tree, not a durable home for it**.

**THE DEFECT TO ENCODE (this is the generalisable part):** the controller must not record a commit as
*on main* from the fact that a `git push` was **typed**. The only evidence that binds is a
measurement after the fact: `git merge-base --is-ancestor <sha> origin/main` **and**
`git ls-remote origin` naming the ref. A push that prints "Create a pull request for '<branch>'" —
i.e. pushed a **branch**, not main — reads like success to a skimmer and to the shared-main
workflow's own helper.

**WHERE THE HOLE IS IN THE TOOLING.** The controller shares `main` with other sessions; the
shared-main rule (`git commit --only -- <paths>`) makes an upright commit easy, and nothing checks
that the **series** (not just the tip of the last commit) is reachable. A cheap guard is a `ctl`
receipt that, given a sha, reports its **ref reachability** (`refs/heads`, `refs/remotes/origin`,
`detached-only`) — detached-only being a **refusal**, not a note, because that is the state that
looked like success here.

**Witness to write:** on a throwaway clone, create a commit on a detached HEAD; assert the receipt
says `detached-only` and exits non-zero; then `git update-ref refs/heads/x <sha>` and assert it
reports the ref. And assert that a commit pushed as a **branch** (not main) is NOT reported as on
main by an ancestor check.

**Related:** CTL-134 (a record landing twice where no measurement confirms it), CTL-139 (a handover
header silently skipped), and the operator's ruling that **wrong persistence causes wrong behaviour**
— this is that ruling's failure mode realised in the controller's own records rather than in a
summary file. Not the same as AGC-71: AGC-71 is the transaction, this is that the product of it was
never durably landed.

### CTL-141 (second addendum, 2026-12-18T14:56Z) — a THIRD instance, and this one was two days of unlanded
work rather than a hotfix

**Same defect, different author.** The first instance was mine (a hotfix series). The second was an
implementer's (AGC-65). This one is a branch of **18 commits / 2,068 insertions across 16 files**
carrying all of AGC-52 — `watch.py`, `watch_cli.py`, 801 lines of new tests, and the digest delivery
in `ctx-hooks.py` — which measured, on the day I found it:

| check | result |
|---|---|
| `git merge-base --is-ancestor 4ed927dbb origin/main` | **NO** |
| `git branch -r --contains 4ed927dbb` | **EMPTY** |
| `git ls-remote origin \| grep 4ed927dbb` | **NONE** (0 matches) |

It survived only because two local checkouts held it (`.worktrees/agc52-monitor` at the branch tip
and `.worktrees/agc52-digest-20261217` at an older commit). Pushed and verified at
`refs/heads/agc52-monitor-20261216` = `4ed927dbb`.

**The generalisable point the first addendum did not make: the loss risk scales with the SIZE of the
unlanded work, and nothing about a long-lived branch makes it safer — it makes it bigger.** Three
instances in one session across three different authors is not three accidents; it is the absence of
the receipt this ticket proposes. The `ctl` reachability receipt with `detached-only` as a REFUSAL
would have caught all three at the moment each claimed completion.

**A measurement worth keeping from this instance:** reaching origin is NOT the same as being
mergeable. `git merge-tree --write-tree origin/main 4ed927dbb` exits 1 with **three conflicting paths**
— `scripts/controller/hooks/ctx-hooks.py` (main added 201 lines of AGC-41/46/140 work, the branch added
163 lines of digest delivery, both additive, neither side adoptable wholesale), plus the two
append-only docs `agctl/CHANGES.md` and `agctl/KNOWN_ISSUES_TODO_BACKLOG.md`. **So this one needs a
review-and-integrate, not a merge**, and AGC-52 cannot be called landed by a push.

## CTL-142 — `ctl persistence` REPORTS a `decisions` slice as over its effective cap and offers NO selector that can move it: the one slice whose overflow is a silent loss is not remediable THROUGH the verb that names it

**CORRECTION 2026-12-18 (this ticket's first draft was WRONG and is corrected here, not deleted).**
`ctl decisions archive <ID>` **DOES exist** (`ctl:33`, `:204` → `ctl-decisions.py`) and it moves one
entry whole and losslessly into `DECISIONS-archive.md`. My first draft said "there is no selector
that can move it" and "the controller has exactly two moves available and both are forbidden" —
**both statements are false.** The correct, narrower defect is below; the first draft is left
visible above this paragraph only as the reason the correction exists. **The lesson is the ticket's
own subject in a smaller form: I measured the slice and the selector I expected, and concluded the
absence of the verb from the absence of the SELECTOR in ONE tool.**

**The real defect, measured: `ctl persistence` and `ctl decisions` are two disjoint reports over the
SAME file, and neither knows the other's answer.** `ctl persistence` measures `decisions` in BYTES
(`5876 B / 3500 effective / 2376 omitted`) and lists it in `over_effective_cap`; `ctl decisions show`
measures the SAME file in ENTRIES and reports `counts: keep 7, fold-candidate 1, retire 0`. **So a
controller told "this slice is 2,376 B over" has no fold-candidate-vs-overflow join:** the byte
report says what does not FIT, the entry report says what the POLICY allows to move, and the
question a controller actually asks — *"which of the entries that must move are entries I may
move?"* — is answerable only by holding both outputs side by side. Today the honest answer for this
file is **nothing may move** (0 retire-class; the one fold-candidate is DEC-008, whose fold is "the
controller's call" and reduces an entry rather than rotating it), and **no single verb says so.**
Correction: have `ctl persistence` name, FOR the over-cap `decisions` slice, the disposition counts
from `ctl decisions` (or delegate the slice's report to it), so one call answers both halves. That
is the same "one derivation, one reader" rule the estate applies everywhere else.

**Why the byte count alone is dangerous here, and this part of the first draft STANDS:** `DECISIONS.md`
has no superseding vocabulary — the handover skill says an entry is removed ONLY with an
`implemented-in` artefact, a revocation or a superseding id, and **age is never a reason** (the verb's
own help repeats it: *"there is no bulk form and no --retired: a verb that picks which entries move is
a pruner"*). DEC-001 — *decisions outlive state; the tool triggers, the controller decides* — is the
doctrine every other rule here derives from, and it sits among the entries a tail cut would drop first.
**So the correct failure is not "unfixable", it is "the fix is a controller DECISION that no single
report supports."**

· **Severity:** medium · **Owner:** vbpub-ctl · **Links:** `scripts/controller/ctl-persistence.py`
(`--move` accepts `plan:<KEY>` and `state:<HEADING TEXT>` only — **by design, not by omission**),
`scripts/controller/ctl-decisions.py` (`show`/`archive`, the entry-class report),
`.controller-state/agctl/DECISIONS.md`, CTL-137 (the cap it READS vs the cap the reader USES), CTL-138
(the `plan.yaml` slice the notifier never reports)

**MEASURED, on the agctl role's own state dir, in ONE call:**
```
decisions      5876B declared=4000 effective=3500 omitted=2376 in_cap=False
handoff_block  2552B declared=3000 effective=2625 omitted=0    in_cap=True
plan          16746B declared=1500 effective=1312 omitted=15434 in_cap=False
state         11010B declared=15000 effective=13125 omitted=0  in_cap=True
```
`over_effective_cap: ["plan", "decisions"]`. The verb's own `--move` help reads:

> `--move SELECTOR` … `plan:<KEY>` (a top-level plan block) or `state:<HEADING TEXT>` (a `## ` state
> section). Repeatable; one call applies them all. The controller names, this tool executes

**There is no `decisions:<...>` selector.** So the tool (a) measures the decisions slice, (b) puts it
in the over-cap list, (c) names no archive for it, and (d) cannot act on it. **`decisions` is the
worst of the two overflows to leave standing**: `plan.yaml` has `merge_order`/`goal`/`in_flight` arms
and `ctl compact` appends to `STATE-archive.md`, but a `## DEC-NNN` entry has NO superseding
vocabulary in this repository — the handover skill says a decision is removed ONLY when it carries an
`implemented-in` artefact, a revocation or a superseding id, **age is never a reason**. A controller
who must get under 3,500 B therefore has exactly two moves available and BOTH are forbidden: shave
bytes by hand (the operator's explicit correction), or delete a binding decision (the skill's
explicit prohibition).

**Why this is not "the cap is advisory, so ignore it":** it IS advisory — nothing refuses a write —
and the steering that matters is *what the reader LOSES*. `DECISIONS.md` is read at 60% (3,500 of
5,876). On this repo's slice order the oldest entries are the ones cut, and `DEC-001` — *"decisions
outlive state; the tool triggers, the controller decides"* — is the doctrine every other rule here
derives from. **The read is dropping the FOUNDING decisions while keeping the newest, and the report
prints the byte count without ever naming which entries were cut.** `omitted_bytes: 2376` is two
full decisions, unnamed.

**Correction (two parts, and the first is the general one):** a slice a verb REPORTS must be a slice
it can MOVE. Either
1. add a selector class — `decisions:<DEC-ID>` and `decisions:status=implemented-in` — that moves a
   whole `## DEC-NNN` entry with its body into `DECISIONS-archive.md` and leaves a pointer naming the
   archive and warning that the reader does not read it (the `plan:` pointer already does exactly
   this, so the pattern and its warning text exist); or
2. if a decision is deemed unmovable by policy, the report must say so **for that slice** — a
   `movable: false` field with the reason — so an operator does not read a byte count as an
   outstanding action. The silent middle is the defect.

**Witness:** on a `DECISIONS.md` over its effective cap, a move of ONE entry via the new selector
leaves the file smaller, the entry present VERBATIM in the archive, and a pointer in place; and the
report's `over_effective_cap` no longer lists the slice. A fixture that only asserts the report
PRINTS the overflow passes on today's code — the report is already correct; it is the follow-through
that is missing. **The second witness is the one that bites: assert that EVERY slice named in
`over_effective_cap` is accepted by at least one `--move` selector, or explicitly marked unmovable.**
That is a property, so the next slice added is covered without a new ticket.

## CTL-143 — "raise the handover cap" CANNOT be done alone: the per-file caps are coupled to a BASH-INLINING budget, so the opt-in that solves it is a SIBLING knob, never a bigger cap

**State:** FIRST HALF FIXED on branch `agc-bothways-20261218` (`b86da9953`), witness MUTANT-PROVEN,
not yet merged · MEASURED 2026-12-18 against `d2bc0769e` · **Severity:** medium (a documented
recommendation that would make the overflow WORSE for every role if implemented literally) ·
**Owner:** vbpub-ctl · **Links:** `scripts/controller/.env.controller:391` (`RESUME_READ_TOTAL`),
`scripts/controller/resume-read.sh` (`fit_caps`), `scripts/controller/tests/test-resume-read.sh:544`
(`TOTAL <= 28500`), the operator's 2026-12-18 caps proposal, AGC-71

**The proposal was: handover 2,625 → ~5,000 B, STATE 13,125 → ~16,000 B, TOTAL 28,000 → ~34,000.** The
first half is measured as impossible AS WRITTEN, and the measurement is arithmetic on code that
exists rather than an opinion:
- The Bash tool persists output above roughly 30,000 characters, so ONE call must stay under it.
  `test-resume-read.sh:544` pins **`TOTAL <= 28500`** and 28,000 + ~1,500 B of markers measured on
  2026-12-16 = 29,500. **Available headroom is 500 B, not 6,000.**
- The plain-topic shape's caps sum to **exactly** `RESUME_READ_TOTAL` (3000+1500+3000+1200+2500+1500
  +300+15000 = 28,000). A DECISIONS.md adds 4,000 on top, so `fit_caps` scales by 4000/32000 → BLOCK
  **2625**, STATE **13125**. **That 2625/13125 is not a policy choice; it is the arithmetic of the
  coupling.**
- Therefore raising BLOCK to 5,000 with TOTAL held at 28,500 leaves 23,500 to share among every other
  slice: STATE falls to about **10,800**, so a role with DECISIONS.md overflows STATE *sooner* than
  it does today. Measured on real files 2026-12-18: agctl STATE 12,570, wp-aio 14,922, ciu 12,934.

**The shape that CAN be both ways, and it is now implemented** (uncommitted, see below): the DECLARED
cap keeps its value and stays IN `fit_caps`, so a default read is byte-identical; a sibling knob
`RESUME_READ_CAP_BLOCK_EXTRA` is deliberately NOT in `fit_caps` and is inert unless the caller sets
`RESUME_READ_BLOCK_EXTRA=1`, when the reader prints the tail the cap cut while the header still states
the declared cap. **Measured:** default 25,835 B / 0 extra lines; opt-in 27,066 B (+1,231 = the 1,100
knob plus two marker lines); knob set with no flag → byte-identical to default. The operator's own
batching point is why this is cheap: the opt-in is a SECOND `resume-read.sh` call that a successor can
BATCH with every other read, so it costs a read of a FILE, not another round trip.

**THE OPEN HALF — CLOSED 2026-12-18, and the first attempt's prescription was WRONG (mine).** The 200 B / 400 B
fixture cannot exercise the opt-in because **the fixture's handover block fits 200 B**, so the branch
that prints the tail never runs. A witness that SKIPS when the condition is absent was written first
and then rejected by this estate's own rule (an untested branch is the thing the witness exists to
stop), so the work is preserved as stash `5ccbdb3cae` with the reader change verified by direct
measurement and by `test-resume-read.sh` passing on the unchanged fixture.

**Correction needed, not a bigger fixture:** the existing assertion at `test-resume-read.sh:103`
pins the block header to **`lines 6-9`**, so growing the fixture block shifts that number and the
witness must be re-anchored on the block's SIZE rather than its line span. That is the one edit the
next attempt should make first; trying to grow the block without it turned an unrelated assertion red
(observed).

**Witness to add:** one role whose handover block is over its cap, asserting (a) the default read has
no extra and is byte-identical with the knob set or absent, (b) the opt-in prints a tail, (c) the extra
is bounded by the knob, and (d) with the block WITHIN its cap the opt-in prints nothing (the vacuous
direction).

**RESOLVED 2026-12-18, `b86da9953` — and the correction above was NOT the right correction.** The
witness never needed a bigger fixture: `rr main RESUME_READ_CAP_BLOCK=40` already existed at
`test-resume-read.sh:470` and truncates the EXISTING block by shrinking the CAP. Growing the file was
the wrong lever, so no re-anchoring of `:103` was needed at all — the test passes untouched. All four
assertions are in, plus a fifth: all ten failed in the mutant run (reader reverted → "the opt-in
prints the tail the cap cut (missing: BODY-LINE-TWO)") and all pass restored.
**The real-world payoff, measured on the actual tree rather than on a fixture:** `ciu`'s newest block
is **2,844 B against a 2,625 B cap**, so its successor was reading a truncated version; the opt-in
recovers the 219 B cut, which is a load-bearing sentence (`CIU-256 … is still NOT proven, said
plainly`). `agctl` and `platform`/`wp-aio`/`rustdesk` blocks fit their caps and correctly gain nothing,
which is the vacuous direction confirmed on production data. Default read byte-identical: agctl
23,091 B before and after.

## CTL-144 — `HANDOFF.md` has NO rotation at all: STATE sections rotate into an archive, handoff blocks never do, and the file grows without a ceiling in every role

**State:** OPEN, MEASURED 2026-12-18 by the `rustdesk` project controller · **Severity:** medium
(the newest block is capped and read correctly, so nothing is BROKEN today — but the persistence
file grows forever, and `ctl compact` prepends to it on every compaction) · **Owner:** vbpub-ctl ·
**Links:** `ctl-compact.py:13-19` (PERSIST: "the STATE section (appended, **rotating the oldest
sections into the archive**)" — the same paragraph has no rotation clause for the HANDOFF),
`ctl-state-prune.py:55-56` (the rotation marker regex is STATE-shaped only),
`resume-read.sh` (reads the NEWEST block only), CTL-133, CTL-143

**Measured.** Every role, `find .controller-state -name 'HANDOFF-archive*'` → **no such file
anywhere**; no verb has a handoff-rotate form:
- `.controller-state/HANDOFF.md` — **248,572 B, 22 blocks**
- `.controller-state/platform/HANDOFF.md` — **421,105 B, 66 blocks**
- `.controller-state/rustdesk/HANDOFF.md` — 29,646 B, 13 blocks
- `.controller-state/edge/HANDOVER.md` — 35,495 B

The asymmetry is in the code, not in the prose: `ctl compact`'s PERSIST step says STATE sections
rotate and says nothing about blocks; `ctl state prune`'s selectors and its
`# Sections above this line were rotated to …` marker are STATE-file concepts. So a controller
that compacts 66 times — as `platform` has — carries every block it ever wrote, in a file no
reader opens past the first one.

**Why it matters now rather than eventually.** The blocks are how a role proves what it decided and
when; they are the only place several binding decisions lived until they were relocated (this role's
DEC-004 was one). An unrotated file is therefore not merely large, it is the sole archive, and
`git`-free (`.controller-state` is gitignored) — so a `ctl state prune` fan-out, a `.git` clean or a
host loss takes the lot. A rotation that PRESERVES (the CTL-133 rule: archive, never delete) is the
fix.

**Fix shape (do not build a second reader).** Teach the PERSIST step the SAME rotation it already
performs for STATE, with the same guarantees: rotate blocks by WHOLE block beyond a retained
window, write the exact removed text in order into `HANDOFF-archive.md`, prepend a one-line
pointer naming it. The retained window should be chosen by the reader's own contract — `resume-
read.sh` serves the newest ONLY, so a window of the newest few plus a pointer is sufficient and a
"how many" is a knob, not a cap. `ctl persistence` should then REPORT the handoff slice the way it
already reports STATE (bytes, declared vs effective, omitted) so the growth is visible at the point
of use (CTL-137/138's rule). A witness: 5 blocks written, archive contains blocks 1-2 byte-identical,
live file has 3-5 contiguous, pointer names the archive.

**Interim:** nothing to do per role — the newest block is correct. Do not hand-edit a handoff file;
this needs the verb so the numbering stays contiguous (see the operator's 2026-12-18 pruning rule,
DEC-006 in `rustdesk/DECISIONS.md`: prune by DURABLE HOME — a rotated block's home must be an
archive, never deletion).

## CTL-145 — the controller PRIMER states the DECLARED STATE cap as if it were the one a reader applies, and carries no pruning doctrine at all: the two prompt sentences a controller acts on most are both incomplete

**State:** OPEN, MEASURED 2026-12-18 by the `rustdesk` project controller, against
`agctl/docs/CONTROLLER-PRIMER.md` and `scripts/controller/.env.controller` · **Severity:** medium
(the primer is the one document every controller reads first, so a wrong number here is re-learned
by every role independently — and this role proved it four times in one session) · **Owner:** the
primer's owner (agctl docs) with the cap value owned by vbpub-ctl · **Links:**
`CONTROLLER-PRIMER.md:75` ("**`STATE.md`** (cap 15,000 B)"), `.env.controller:403`
(`RESUME_READ_CAP_STATE=15000`), `resume-read.sh:78-87` (`fit_caps` scales DOWN per role shape),
CTL-137 (the same read-vs-use split inside `ctl compact`), CTL-138

**Measured.** The primer says `STATE.md`'s cap is 15,000 B. On this role the reader reported
**"STATE.md is 13934 B, cap 13125 B"** on a file the primer calls within cap. The 15,000 is the
DECLARED value in `.env.controller`; `fit_caps` scales it proportionally once a role prints
DECISIONS.md *and* a handoff block *and* update lines, which is the normal shape for every project
controller. So the number a controller budgets against is systematically ~12% lower than the number
the doctrine tells it to budget against, and the discovery always happens at the moment it is
already over.

**Second, and the more expensive half.** The primer's §3 covers what to WRITE and nothing about
what to REMOVE, so every role reinvents pruning. The operator's rule exists and is better than
anything in the primer (verbatim 2026-12-18: *"prune at the right time is more important, and
always be careful that pruned things are really irrelevant now, that state does not contain things
to be remembered like a decision/design reasoning... that should be somewhere else. ... it is a
high-level forward-oriented controller decision."*) It reached the kit only as a CTL-133 appendix
and one commit message, neither of which is on a controller's read path.

**Fix shape (both halves are prose, not code).** (1) Quote the cap the READER applies, or say
"15,000 B declared, scaled per role shape — `ctl persistence <role>` prints the one you will
actually get", and make that command the instruction rather than a footnote. (2) Add two sentences
of pruning doctrine to §3: *the test before removing a section is not its size but whether the fact
has been relocated to a durable home; `ctl state prune` deletes without archiving (CTL-133), so an
unrelocated decision is the one it eats.* A controller that reads only the primer should be able to
prune correctly.

**Witness for (1):** a test that reads `CONTROLLER-PRIMER.md`'s cap sentence and asserts it equals
either `RESUME_READ_CAP_STATE` or a documented scaling note. Today the two disagree by 1,875 B and
nothing compares them (the same class CTL-137 fixed for receipts and CTL-138 for the notifier — this
is the third reader of that one number).

## CTL-146 — a Codex review with a COMPLETE report in its stream is classified REVIEW-NO-REPORT and exits 6, because the adjudicator looks for the text in the one place the harness never writes it

**State: FIXED on `main` 2026-12-23 (`b9e2c00a0`, three mutants killed, `ls-remote`-verified).**
**The stated mechanism below was WRONG and is corrected in this ticket rather than left standing:
`codex_extract_last_text` DOES write the text to `<run>.last.txt` on both launch paths, and every
`agent_message` in every stored stream (76/76) is `item.completed`-wrapped -- exactly what that
extractor reads. The text was there; the adjudicator never looked.**

**What was actually broken (measured 2026-12-23 with a fixture before any edit).**
`review_adjudicate` listed `NO-REPORT` in the SETTLED-FAILURE list, so the class short-circuited
the `.last.txt` test entirely: `NO-REPORT` **with** a complete review on disk returned **6
REVIEW-NOT-SETTLED** and **wrote no verdict at all** -- a false failure that no reader could even
see. The defect is real; only the mechanism was mis-stated, and "the harness never writes it there"
would have led a successor to build a write path that already existed.

**The fix.** The text decides. `NO-REPORT` left the failure list, and the FILE question is settled
afterwards, by the caller that owns that path (`pi-review.sh`) or by a reader of the class.
It is NOT finalised as `REVIEW-NO-REPORT` when there is no text either: AGC-64 (binding) records
that a `NO-REPORT` run may still have its body in `<run>.prime.md` or the worktree's own commits, so
that case is UNSETTLED with the pointer printed. The class stays in the closed vocabulary (AGC-64:
the discriminator is ADDITIVE, never a rename -- `agctl/estate.py:111` reads it too).

**Witnesses, each failing before the fix, each killed by its own mutant:** with text -> 0; without
text -> 6 + AGC-64 pointer; an EMPTY `last.txt` is not text either. The last one is why the first
fixture was inadequate: it DELETED the file in every text-less case, so `-s` and `-e` were
indistinguishable and a mutant relaxing them **survived the whole suite**. pi writes empty text for
a message cut off by its context window, so that case is live. `review-adjudicate-s-is-not-e.sh`
now pins it.

**The existing mutation pin pointed the wrong way** -- it re-added `NO-REPORT` to the failure list,
i.e. it rewarded reintroducing this defect. Inverted. Both review-wrapper pairs (`codex-review.sh` /
`h-codex-review.sh` are BYTE-IDENTICAL) are unaffected by this change, but that duplication is its
own hazard, filed separately.

**The evidence (review `rev-design-holistic-20261218`).** `.done` = `EXIT=0 OUTCOME=NO-REPORT`;
`turn.completed` present with `output_tokens=14325`; the review text was **47,380 characters** in
`item.type == "agent_message"` at `item_43`. **The review succeeded completely and the adjudicator
said it failed.** The report was recovered by the controller and published as
`agctl/docs/reviews/REVIEW-2026-12-18-design-architecture.md`.

**Why the class was set (and why it is not the reviewer's fault).** The brief told the reviewer to
make no tree edits and return text in the stream. `codex-impl.sh` cannot see an `agent_message` as a
report — it looks for a `--report` file. So `NO-REPORT` is *honest about the file* and *wrong about
the run*: the name states a fact about one artefact while a consumer reads it as a verdict on the
work.

**Two independent defects, and the second is the one that costs a run:**
1. `.last.txt` is not where a Codex review's text goes, but `lib.sh:1978` treats it as the only
   place it can be. The container of the answer and the test for the answer disagree.
2. `NO-REPORT` is in the failure-class list *even when the harness settled successfully with text
   in its stream*, so a clean review exits 6 — a **false failure**, which is worse than a missed
   success because the operator sees "the review died".

**Fix shape.** The adjudicator must ask the ADAPTER where its final text lives, not assume
`.last.txt`: `codex-impl.sh` should record the last `agent_message` (it already parses the stream for
`CODE-EXIT`/`NO-REPORT`) into the `.last.txt` (or a `.final.txt`) it owns, and `review_adjudicate`
should read that one path via the same one implementation. A class name should also stop conflating
"no report FILE" with "no review TEXT": rename to `NO-TEXT`/`NO-FILE` or keep `NO-REPORT` but test
the text.

**Witness.** A fixture whose child writes a non-empty `agent_message` to its stream and no report
file must adjudicate **clean** (exit 0). Today that fixture returns 6. A mutant of the new read
survives against the old one and must be killed.

**Not to be confused with:** the two `github2` accounts (CTL-147, below). This ticket is the
adjudicator's report discovery; that one is the probe's provider/account conflation.

## CTL-147 — `--probe deepseek-github2` probes the OPENDESIGN account, and TWO accounts share the id `github2`, so a limit probe cannot say which service it tested

**State: OPEN — measured 2026-12-18; the operator raised it and was right on every point.**

**The naming defect.** `providers.defaults.toml` defines `github2` **twice**: `:32-33` as
`openai-codex` (`auth_home = ~/.pi-codex-github2`, the ChatGPT subscription) and `:49-52` as
`opendesign` (`key_var = OPENDESIGN_API_KEY_GITHUB2`, an API-key service). **One account id, two
providers.** `model-defaults.json` disambiguates them as `codex:github2` and `opendesign:github2`;
the shell route table has no such qualifier.

**What the route string actually selects.** `codex-impl.sh:309-310` maps
`deepseek-volker|deepseek-github2` to `od_account=${route#deepseek-}` and the OpenDesign arm —
so **`deepseek-github2` is the OPENDESIGN account**. The prefix names a *provider* (`deepseek`) and
the suffix names an *account id* that exists under **two different providers**, and the pair
selects a third thing: the opendesign one. Measured consequence: `ctl-limits.sh --probe
deepseek-github2` returned `insufficient_balance` (an OpenDesign API-key balance) and the controller
reported "the github2 subscription is blocked" — **while the subscription was at 90% of its 5h limit
and 98% of its weekly limit** (operator's TUI, pasted 2026-12-18). The block the probe reported was
real; the *subject* it was attributed to was wrong, and my own probe created that block.

**THE DECISIVE COMPARISON, measured 2026-12-18T21:03Z, one account, two routes:**
```
--probe deepseek-github2  -> OpenDesign API-key account -> refused: insufficient_balance
--probe luna              -> ~/.codex2 = codex:github2  -> ok  (EXIT=0, answer "ok")
```
The second probe touches **the same ChatGPT subscription** the operator's TUI showed at 90%/98%
remaining. So the "blocked" verdict was a statement about a DIFFERENT service than the one the
operator was looking at, and the route name is why: `deepseek-` names the provider that owns
`github2` in the *other* registry entry.

**Second, independent defect: the probe's subject is a MODEL, not an ACCOUNT.** `ctl-limits.sh:97`
writes a fixed "Reply with the single word ok" prompt and launches through a route; the route then
picks a **model** (`codex-impl.sh:283/289/308 default_model=...`) and an **effort**. A limit is a
property of (provider, account[, plan]); a model is merely the means of asking. Today the model is
implicit in the route, so the probe cannot test an account independently of the model it happens to
default to — and if that model is not in the account's entitled set the probe would report a
MODEL refusal as an ACCOUNT limit. (Operator's own framing: *"testing provider limits in
independent of the model, although you might need to chose a model for a test 'reply ok' call."*)

**Third: `sol` is ALSO github2, and only an untracked host file says so.** `h-codex-review.sh:64`
sets `CODEX_HOME_OVERRIDE=${CODEX_HOME_REVIEW:-$HOME/.codex}`. The script default `~/.codex` is
`codex:volker` (**free plan, Luna only**); `.env.controller.local:43` (host-owned, untracked)
overrides it to `~/.codex2` = `codex:github2` (**plus plan, full catalog**). So route `sol`'s
correctness **depends on a file that is not in the repo**, which is the AGC-73 class. A fresh host
with no override silently runs sol reviews on the free account and gets model refusals.

**Fix shape.** (1) Give every account a provider-qualified id in the shell layer too (`codex:github2`,
`opendesign:github2`) or refuse an ambiguous bare id — the resolver should error on a value that
names two providers. (2) `ctl-limits.sh --probe` should take the SUBJECT as
`<provider>[.<account>]` and choose a model only to satisfy the "reply ok" call, recording both the
subject and the model it used, so the receipt states what was tested. (3) Make the `sol` account a
tracked default (or ship an override that names `~/.codex2` explicitly) so correctness does not
depend on a host file.

**Witness.** A probe receipt for the opendesign subject must not be readable as a statement about
`codex:github2`; a registry carrying two `github2` accounts under different providers must either refuse the bare
route or resolve to a qualified id, and a test must assert the receipt names the provider AND the
account AND the model.

## CTL-148 — ctl compact APPENDS the STATE section and resume-read reads the HEAD, so the newest state can be UNREACHABLE; rotation tests a different cap than the reader applies

**State: FIXED (`43a17468f`, not yet lane-verified) — CONFIRMED LIVE 2026-12-18T21:05Z; found by an
external design review, reproduced by me. Both witnesses are MUTANT-PROVEN (the first attempt's
witness was vacuous: reverting the fix passed all 85 tests in the file).**

**Two mechanisms, one failure.** `ctl-compact.py:934` writes
`merged = current.rstrip("\n") + "\n\n" + section.rstrip("\n") + "\n"` — **the new section goes to the
END.** `resume-read.sh:378` calls `whole_file "$base/STATE.md" "STATE" "$CAP_STATE"`, and
`whole_file` (`:240`) calls `emit` with the default **`mode=head`**, which prints `head -c "$cap"`.
**Newest-written and newest-served are opposite ends of the file.**

**Why it is LIVE rather than theoretical: the two caps disagree.** `append_state_section` rotates
against `cap = read_caps_cache["state"]` — the **DECLARED** cap (**15000**, `.env.controller:419`).
The reader applies the **EFFECTIVE** cap (**13125**), because a 4000 B `DECISIONS.md` slice shares the
28000 B budget through `fit_caps`. `read_geometry` already computes BOTH and already says
`within_cap` is decided against the EFFECTIVE one (`ctl-compact.py:465-472`) — **`append_state_section`
does not use that value.** So between **13125 B and 15000 B** rotation does not fire, the file is
written in full, and the reader cuts the newest section off the bottom.

**Measured on the controller's own file** (`/workspaces/vbpub/.controller-state/agctl/STATE.md`):
14732 B against effective 13125; the newest section (`20:57Z`) sat at **line 142 of 159**, and the
reader's own omission line named it: `omitted below: "## 2026-12-18T20:57Z — COMPACT AT A CLEAN
BOU..."`. The controller had already written a section whose cause it misdiagnosed as "368 B over
cap" — the real mechanism was "what I just wrote landed at the bottom".

**Fix shape — two decisions, and the second is not symmetric.**
1. **Rotation must test the EFFECTIVE cap.** `append_state_section` already receives the geometry;
   it must rotate against `effective_cap`, not `read_caps_cache["state"]`.
2. **The newest section must be in the served region.** Two candidates, and they are NOT equivalent:
   (a) make `whole_file` accept a mode and read STATE with `tail` — but the file's TOP LINE is the
   rotation POINTER (`# Sections above this line were rotated to ...`, `ctl-compact.py:958-961`),
   which a tail read would DROP, losing the one line that tells a successor older history exists;
   (b) PREPEND new sections (as HANDOFF already does at `ctl-compact.py:929-982`), so head IS newest
   — but then the pointer line must move below the newest section or be emitted separately.
   **(b) is the recommendation: one ordering discipline for both files is worth more than preserving
   the append habit**, and the reader's head slice then always carries the newest state.
   Whichever is chosen, the pointer must still reach the successor.

**Also in this class, from the same review (S3): the opt-in tail is unguarded.** `RESUME_READ_CAP_BLOCK_EXTRA`
adds **1100 B AFTER `fit_caps`**, so the widest topic read reaches **29100 content bytes** against
`test-resume-read.sh:573`'s `TOTAL <= 28500`. Measured on real roles the delta is 1116 B (ciu), 0
(agctl), 0 (platform) — bounded in practice, **but no assertion runs a read WITH the flag**, so nothing
would notice if a future role's shape pushed it past the tool's ~30000 limit.

**Witness.** (a) Write STATE sections until the file crosses the effective cap but not the declared
one; the reader's output must contain the NEWEST section's marker. Today it does not. (b) One
assertion that runs the widest role WITH `RESUME_READ_BLOCK_EXTRA=1` and holds the output to
`TOTAL + 1500`. Both are mutants that must die.

## CTL-149 — the four identity axes (service/provider, account, model, harness) are CONFLATED in the registries, and a HARNESS NAME is used as a PROVIDER id; the labels read as accounts but encode a harness

**State: OPEN — the operator raised it 2026-12-18; every clause below is measured in the tree at
`88c047186`. This SUPERSEDES CTL-147's scope** (CTL-147 stays as the concrete probe symptom).

**The operator's formulation, which the tree confirms:** *"codex:github2 is also wrong because the
service/provider is openai, not codex. codex is a HARNESS! and volker vs github2 describes the ACCOUNT
at a service. needs thorough refactor to strict logic boundaries of service/provider vs account vs
model vs harness. we need unified declaration and usage."*

**MEASURED — the four axes exist, and the registries mix them:**

| Axis | Legal values today | Where declared |
|---|---|---|
| **harness** | `pi`, `claude`, `codex` | `capability.py:38` `HARNESS_DIALECTS` |
| **provider** (the service) | `openai-codex`, `opendesign` | `providers.defaults.toml:18,35` |
| **account** | `github2`, `volker`, `subscription`, `opendesign-*` | `accounts.defaults.toml:22,29,...` |
| **model** | `gpt-6-luna`, `gpt-6.2-sol`, `deepseek-v4.1-flash-eco` | `routes.defaults.toml` per route |
| **effort** | `minimal`…`max` | `capability.py` closed vocabulary |

1. **A HARNESS NAME IS A PROVIDER ID.** `providers.defaults.toml:18` declares
   `id = "openai-codex"`. `codex` is a **harness** (one of three). The service is OpenAI. So the id
   names the *client* where the *server* belongs — the operator's exact objection, in the file.
2. **ONE ACCOUNT ID UNDER TWO PROVIDERS.** `github2` is `openai-codex`'s account (`:31`) **and**
   `opendesign`'s (`:49`); likewise `volker` (`:26`, `:44`). An account id is only unique *within* a
   provider, but nothing in the registry or the route syntax says so.
3. **THE LABELS ENCODE A HARNESS, NOT AN ACCOUNT.** `accounts.defaults.toml` has **9** labels, and
   their prefixes are **4 different axes**: `codex`×4, `pi`×2, `opendesign`×2, `anthropic`×1.
   `codex:github2` (provider openai-codex, seen through the codex harness) and
   `pi:openai-codex-github2` (the SAME provider+account, through the pi harness) are **the same
   subscription counted twice**, but the labels read as two accounts. Meanwhile `opendesign:github2`
   uses the **provider** as the prefix — so the label prefix means harness in four rows and provider
   in two. **One field, three meanings.**
4. **`codex:opendesign-github2` is self-contradictory:** prefix `codex` (harness), suffix
   `opendesign-github2` (provider-qualified account) — the same fact stated on two axes at once.
5. **The route string does the same thing.** `deepseek-github2` = prefix `deepseek` (**not a
   provider** — the provider is `opendesign`), suffix `github2` (an account id that also exists under
   `openai-codex`). That is why `ctl-limits.sh --probe deepseek-github2` reported an **OpenDesign
   API-key balance** while the operator was reading a **ChatGPT subscription** at 90%/98% (CTL-147).

**Why this matters beyond tidiness:** every consumer that wants "the github2 subscription" has to
know which of two providers and which of two harnesses is meant, and today that knowledge lives in
**route strings, shell case arms, and an untracked host file.**
`codex-impl.sh:275-318` re-implements the route→home/model table in Bash; `h-codex-review.sh:60-64`
picks `sol` and then a home; `.env.controller.local:43` decides which account `sol` actually gets.
`agctl` reads registries that do not say what the shell case arms assume. **Four places, one fact.**

**FIX SHAPE (the operator asked for "unified declaration and usage", and this is the prerequisite for
the review's Step 1 "one resolver" — which must not land first):**
1. **Four separate vocabularies, never one field.** `harness`, `provider`, `account` (scoped to a
   provider), `model` (scoped to a provider), with `effort` a closed set on the model/route.
2. **Rename the provider** `openai-codex` → the SERVICE (`openai`, or `openai-chatgpt` to distinguish
   the subscription plane from the API-key plane), and **`opendesign` stays a provider**. The harness
   is `codex`. A provider id may never be a harness id, and a test should refuse one.
3. **Account ids are PROVIDER-SCOPED**: `provider + account` is the key (`openai/github2`,
   `opendesign/github2`). A bare `github2` in config must be a **REFUSAL** when two providers own it,
   not a silent pick — that is the CTL-147 witness.
4. **Labels become `provider/account`** (or `provider/account@harness` when a harness is genuinely
   part of the identity), never a harness prefix on an account fact. Migration: keep reading the old
   labels with a WARNING for one release, exactly as the registries already do for a legacy layer.
5. **One declaration consumed by every consumer.** The shell case arms in `codex-impl.sh`,
   `h-codex-*.sh`, `route-resolve.sh` must resolve through the registry (or a rendered projection of
   it) rather than re-deriving the table; a test asserts the Bash-resolved home/model/effort equals
   the registry's for every route.

**This is a real refactor with a migration, not a rename.** It is worth doing BECAUSE the operator
intends to replace the Bash with `agctl` (DEC-008): the axes are the vocabulary that replacement has
to be built on, and every day the shell arms and the registries disagree is a day a route can mean
two things. Recommended as the FIRST item after CTL-148, and as the gate for the review's Steps 1-3.

---

## CTL-149 ADDENDUM — THE OPERATOR ANSWERED THE OPEN DESIGN QUESTIONS, and the answers are BINDING

**State: IN PROGRESS — a 6-subtask implementer series is running (`ctl149-identity-axes`, worktree
`.worktrees/agc149-20261218`, brief `/tmp/ctl149-brief.md`). The operator's answers below REPLACE
every "proposal" in the FIX SHAPE above wherever they differ.**

**THE AUTHORITATIVE VOCABULARY (operator, 2026-12-18, verbatim):** *"for the providers we have:
anthropic / openai / opendesign / openrouter / for accounts (only useful in combination with a
provider): anthropic:none, openai:[volker,github2], opendesign:[volker,github2],
openrouter:[volker,github2] / harnesses: claude, pi, codex (while codex probably offers least
functionality so prefer other harness)"*

**Clarifications the operator gave when asked:**
- **`anthropic:none` is an EMPTY SET, not an account named "none":** anthropic is listed as a USABLE
  provider (we ship sample/default configs) but **currently no valid subscription exists**, so it has
  no accounts; once one exists it "would get a name like `volker`".
- **`volker`/`github2` are OPERATOR IDENTITIES, not global account ids** — *"i used names as
  identifiers relating to the email used in the account name. i just needed to differentiate accounts
  at a provider."* So a bare id is meaningless across providers and the REFUSAL in FIX SHAPE item 3
  is correct for a different reason than "ambiguity": it identifies an OPERATOR, never an account.
- **Credential home is PER HARNESS under one account key** — the chosen option: account key
  `provider/account` carrying `[[account.credential]]` blocks, one per harness. The measured reason
  is in the tree: one `openai/github2` subscription needs `~/.codex2` for the `codex` harness but
  `~/.pi-codex-github2` for the `pi` harness, because pi keys `auth.json` by provider id. **The
  harness is an axis of the CREDENTIAL, not of the identity.** 9 label rows collapse to 6 keys.
- **openrouter is DECLARED NOW, honestly unready** — it has ZERO credentials on this host
  (`~/.env.ai` carries only `GEMINI_API_KEY_DEFAULT`, `GEMINI_API_KEY_FREE`,
  `OPENDESIGN_API_KEY_VOLKER`), so its accounts report the credential-not-ready status, which is the
  designed separate labelled field, and no route uses it yet.
- **Sequencing: ONE series, and fold in the RENAMES of variables and scripts to what they actually
  name, plus CENTRALIZE the config** — *"maybe even have the bash scripts get based on the toml via
  adapter feeding it?"* That question is answered by precedent: `route-resolve.sh` ALREADY consumes
  `agctl routes --json` and translates a registry route id into a launcher tuple, so the adapter
  pattern exists and the other launchers must adopt it instead of re-deriving the table.

**MEASURED IN THE TREE while this series was being written (each one a finding, not a guess):**
1. **NO CROSS-REGISTRY CHECK EXISTS.** `accounts.defaults.toml` declares
   `anthropic:subscription` naming provider `anthropic`, which `providers.defaults.toml` **does not
   declare**, and BOTH files load cleanly. Nothing validates that an account's `provider` exists.
2. **`openai-codex` IS THREE THINGS AT ONCE:** an agctl provider id; an `api_dialect`
   (`capability.py:39`, `DIALECTS`); AND **pi's own NATIVE provider token** (`h-pi-job.sh:1435` runs
   `pi auth check --provider openai-codex`; `pi.py:60` `CODEX_PROVIDER`; every subscription
   `settings.json` carries `defaultProvider: "openai-codex"`). **The rename must keep that token at
   the ADAPTER BOUNDARY and must NOT turn it into a registry value** — it is the harness's vocabulary,
   not the service's.
3. **THREE LAUNCHER PAIRS ARE BYTE-IDENTICAL** (`cmp -s` verified): `pi-impl.sh` == `h-pi-job.sh`
   (2019 lines), `codex-impl.sh` == `h-codex-job.sh` (701), `pi-review.sh` == `h-pi-review.sh` (882).
   Both names are referenced by tests, so this is a rename with a blast radius, not a deletion.
4. **THE CTL-147 WITNESS IS REPRODUCIBLE IN ONE COMMAND PAIR** (measured 2026-12-18T21:54Z):
   `--probe deepseek-volker` → **ok**; `--probe deepseek-github2` → **`insufficient_balance`**
   (OpenDesign, blocked until 2026-12-19T03:54Z); `--probe luna` and `--probe sol`
   (= `openai/github2`, the ChatGPT subscription) → **ok**. **The SAME account id, on two providers,
   in OPPOSITE states, in one measurement** — which is the whole ticket in one line.
5. **`ctl-limits.sh` `normalize_route` (line 62) accepts exactly four literals**
   (`luna|sol|deepseek-volker|deepseek-github2`). That is WHY CTL-147 could happen: the probe names a
   ROUTE, never a provider+account+model, so it cannot say which service it asked.

---

## CTL-149 RECONCILIATION — 2026-12-22 — the branch is GREEN but **NOT independently mergeable**, and the reason is T4

**Measured after merging today's `main` into `agc149-identity-axes` (`39117214e`, two parents
`7b29fdd3f` + `ae1fc9d60`, clean).** `PYTHONPATH=<worktree>/agctl/src` verified first, then:

- `agctl` suite: **1088 passed, 0 failed** (`agctl.__file__` confirmed the worktree source, not the
  cockpit's editable install pointing at `agc44-fix`).
- `test-route-resolve.sh`: **PASS**. **But its PASS certifies nothing about the rename**, because every
  fixture in it declares the provider id as `openai-codex` — the RETIRED spelling. The test cannot see
  the change it is supposed to protect (see the defect below).

**THE DEFECT, measured on the real hot path, two forms of the SAME fact:**
`route-resolve.sh impl-github2-luna` now exits **5 (ILLEGAL)** for every `auth_home` (subscription)
route. Root cause, one line: `route-resolve.sh:158` sets `provider_token=$provider` — the REGISTRY
provider id — and the branch renamed that value `openai-codex` → `openai`. But **pi's harness answers
`set_model` to `openai-codex` and refuses `openai`**: measured directly,

| provider handed to `agctl preflight` | pi's verdict |
|---|---|
| `openai` (the branch's new registry id) | **illegal** — `Model not found: openai/gpt-6-luna` |
| `openai-codex` (pi's native token / the old id) | **legal**, effort `supported` |

**WHY IT WAS MISSED, and this is the transferable lesson:** T2 DID build the translation — `pi.py:73`
`PI_PROVIDER_TOKENS = {"openai": "openai-codex"}` with the contract *"the translation belongs HERE, at
the adapter boundary, and exactly once: no consumer grows its own `if provider == …`"*. It is applied
correctly at `cli.py:258` (whose comment literally says *"so `openai` becomes `openai-codex` here"*) and
at `pi.py:222` (readiness). **`preflight_view` (`cli.py:554`) calls the same `rpc.introspect` WITHOUT it**,
and `pi_rpc.introspect` (`:295`) passes the provider straight into `set_model`. One seam, two sibling
call sites, one of them bypassed — the CTL-149 class repeating inside its own fix.

**CONSEQUENCE FOR MERGING — the honest answer:** the branch is not a complete unit. The registries and
Python are self-consistent, but the ONE hot-path consumer that joins a registry provider to a pi token is
left re-deriving it in shell, and shell has no access to `pi.py`'s table. **The smallest unit that makes
`main` safe is: (i) `preflight_view` applies `pi.provider_token`, and (ii) a test that FAILS today —
asserting `preflight --provider openai` and `--provider openai-codex` produce the SAME legality verdict.**
(i)+(ii) is a small, high-value, fast fix and belongs to the hot path, not to AGC-84. The rest of T4
(one projection consumed by every launcher) is REFRAMED/SHRUNK by AGC-84 and can wait.

**What the shell boundary SHOULD receive, when T4 does happen:** not `provider` alone. `preflight` takes a
pi token and `route-resolve` derives it; the adapter's table is the only correct source. Either
`routes --json`/`providers --json` surfaces the pi token (per-harness, like the accounts projection's
`credentials[]`), or `route-resolve` stops deriving and calls `agctl pi-provider-token`. **Do not let shell
re-implement `PI_PROVIDER_TOKENS`** — that is the four-places-one-fact defect this ticket exists to end.

## CTL-150 — a FINISHED remote-gate run looks DEAD locally; the host is fine and nothing says so

**Measured 2026-12-22 on a real run, not reasoned from the code.** `rgw-20261219T001704-p3089244-ciu-gate-v1001`
was launched on v1001 at 00:17Z. Locally it looked dead within 30 seconds and stayed that way for three days:
`heartbeat` frozen at `2026-12-19T00:18:12Z reads=2 state=working worker=present` (mtime 00:18:12),
**no `lane.log`**, **no `result.json`**, **`job.log` empty (0 bytes)**, v1001's slots free. Reading
`remote-gate.py status <id>` on the host returned the truth:

```
finished exit=0
2026-12-19T00:44:53Z lane exited rc=0
2026-12-19T00:44:54Z done rc=0
```

and `collect` then wrote the verdict: **`lane ciu-gate verdict PASS; exit_code 0`**, artifact
`outcome: PASS` with all three rigor claims PASS (R0/R1/R3), `binding: verified`, 00:17:57→00:44:49.
**So the lane completed correctly and its result sat on the host, uncollected, while the local record
asserted WORKING forever.**

### WHY (the code, not a guess)

- `follow(ctx, host, meta, run_dir, poll)` (`remote-gate.py:1403-1409`) loops `poll_once` until
  `read_exit` says done, **and only then calls `collect`**. `collect` (`:1501`) is the sole writer of
  `run_dir/result.json` (`:1552`) and the only thing that copies `lane.log`/artifacts down.
- Therefore **the local verdict exists only if THIS client process survives to the end of the lane.**
  A controller that exits, is compacted away, or loses its shell leaves the run dir exactly as it was:
  a heartbeat that stops advancing and nothing else.
- `remote-gate.sh` documents the heartbeat states as "WORKING, STALLED, ABSENT or UNREACHABLE — ...
  and none of them is inferred from silence" (`remote-gate.sh:59-62`). That is true of the WRAPPER's
  reading DURING its lifetime; it is **not** true after the wrapper dies, when a frozen `state=working`
  record is the only thing left and it is indistinguishable from a live-but-quiet run.

### WHAT IT COST

A three-day stall on ciu's PLAN-5: PKG-18 was gate-green the whole time, but I re-launched the lane and
re-read a dead heartbeat as "the run died silently". I wrote that wrong conclusion into STATE
(`STATE.md` carried it as a binding rule before this entry). **A false "dead run" verdict is worse than
a missing one: it invites a restart that wastes a 27-minute lane and can overwrite evidence.**

### WHAT WOULD CLOSE IT

At minimum the run dir should carry the EXTERNAL truth the client cannot be trusted to deliver. Any ONE of:
1. **A sentinel written BY THE HOST when the lane exits** — the host job already writes
   `lane exited rc=N` into its own log and knows the exit; writing `result.json` there, on a
   best-effort basis, makes the local record self-sufficient and needs no client at all.
2. **`remote-gate status <id>` reachable from the frozen state** — it already answers correctly; the
   gap is that nothing tells the reader to PREFER it over a stale local heartbeat. A `STALE`/
   `UNCOLLECTED` marker computed from `heartbeat.mtime` vs now-plus-lane-budget would be enough, and
   the mtime is already available (00:18:12 vs a 00:44 finish is a 26-minute gap).
3. **An unattended collection path** (a controller-side sweep that runs `collect` for any run dir whose
   host reports finished and which has no `result.json`) — the durable fix for a controller that died.

**NOT the fix:** trusting the client to survive. That is exactly what failed, and it fails whenever the
controller is compacted, restarted or SIGKILLed mid-lane — i.e. the normal lifecycle here.

**Reproduction is cheap and needs no lane:** launch a lane on any host, kill the client after the
heartbeat's first read, then compare the local run dir with `status <id>` on the host. The state file
and this entry both name the shape.

## CTL-151 — `ctl compact`'s DRAFT_RE reads IDE chrome as a typed draft; a THIRD site for CTL-82's defect class

**Status:** OPEN 2026-12-22; filed by vbpub-truenas at the operator's direction (operator granted a one-off
exception for filing it). Severity: Medium — it disables a controller's own self-compaction.

**This is CTL-82's class in a third reader, not a new class.** CTL-82 (OPEN 2026-11-28) already records an
IDE selection chip being mistaken for typed input, at `pane_state_of` (the resume helpers). `ctl-compact.py`
carries its own copy of the same mistake, and neither ticket fixes the other site.

### The measured mechanism

`DRAFT_RE` (at `968ac42ff`; quote by identifier, not line — this region has drifted twice):

```python
DRAFT_RE = re.compile(r"^[│>❯]\s+[^\s?│❯].*$")
```

The harness renders an IDE linked-file marker on the prompt row when the operator has a file open
(`[⧉ In Untitled-2]`, `[⧉ 1 line selected]`). That row is `❯` + space + a non-space character, so it
**matches**, and the pattern is therefore testing "a non-space character follows the prompt glyph" rather
than "the operator typed something". Measured against the shipped regex on the real strings:

```
'❯ [⧉ 1 line selected]' -> draft: True    <-- harness chrome
'❯'                     -> draft: False
'❯ hello'               -> draft: True    <-- a real draft
```

`pane_state_from_text` (`ctl-compact.py`, at `968ac42ff`) then sets `draft=True`, `idle_clean = idle and
busy is None and not draft and not dialog` fails, and `ctl compact` **refuses to compact a controller's own
pane** — the exact case the verb exists for — while the input row is genuinely empty.

### The refusal MISDIRECTS, which is the half I would have missed

The message is `pane %69 is not ready for compaction: busy (esc to interrupt); refusing to type into a
running turn`. Nothing is generating. A refusal that names the TRUE reason (draft vs dialog vs busy) is
worth as much as the detection fix; a wrong reason invites the operator to look for an interrupt that does
not exist.

Operator's report, verbatim: *"the input area was idle, just the harness in VS Code auto-linked an open file
like `[⧉ In Untitled-2]` in the start. this might be a backlog for agctl (ignore/remove linked file)"*.

### A SEPARATE hypothesis — do NOT fold it into this change

`BUSY_MARKERS` (same file, `968ac42ff`) includes the bare phrase `"esc to interrupt"`, and the captured
footer also carried `← 10 agents`. A footer line that merely DISPLAYS an interrupt hint or an agent counter
may satisfy the busy test with no generating turn. That is a hypothesis about a DIFFERENT marker and
needs its own measurement — the marker may be correct on a correct line that merely co-occurs with the
counter. An agctl maintainer reviewing this entry declined to merge the two without measuring separately,
and that is the right call.

### WHAT WOULD CLOSE IT

Distinguish harness chrome from typed text (an explicit chrome pattern, not a tightened `DRAFT_RE`), make
the refusal name the reason it found, and cover all THREE sites (`pane_state_of`, `ctl-compact.py`, and
whatever CTL-82's fix does not touch) — a fix at one site leaves the other two.

**Witness a fix must satisfy:** with the input row genuinely EMPTY and an IDE linked-file marker present,
`ctl compact` must compact (or refuse naming `draft`, not `busy`); with real text typed it must still
refuse; and a footer carrying only `← 10 agents` and a displayed interrupt hint must not read as busy. A
test that only asserts "refuses when busy" is already satisfied by the defect and passes vacuously.

**Fixture the witness needs:** a captured footer line carrying `← 10 agents`. CTL-82 has a captured frame
at `.controller-state/platform/smoke/evidence-20261128-ctl80/frame-ide-chip.ansi` (Claude Code 2.1.332)
that is worth reusing rather than re-capturing.

## CTL-160 — `codex-review.sh` and `h-codex-review.sh` are BYTE-IDENTICAL, so a fix applied to one is silently absent from the entry point `ctl review -H codex` uses

**State: FIXED 2026-12-11 (A3 MIGRATION `daeabbb19`, already merged) — re-measured 2026-12-29 at 6a9b228d7: `codex-review.sh` is git mode 120000 symlink -> `h-codex-review.sh` (`readlink` prints `h-codex-review.sh`), so the duplicate no longer exists and both entry points share one implementation; `tests/test-entrypoints.sh` accepts SAFE-ALIAS `h-<harness>-<role>.sh` symlinks whose target is executable, and `tests/test-doctrine-manifest.py` dereferences `codex-review.sh` via `is_file()`/`read_text()`. The ticket text below is the 2026-12-23 measurement that predates the A3 fix.**

**The measurement.** `diff scripts/controller/codex-review.sh scripts/controller/h-codex-review.sh` exits
0 — the files are byte-identical, both carry the same AGC-10 docstring, and both call
`review_adjudicate` with the same six arguments. **Both are LIVE**: `ctl`'s `review` arm dispatches
`codex) run codex-review.sh` (`ctl:222`), while `h-codex-review.sh` is the `h-<harness>-<role>`
name the A3 migration introduced and is referenced by the wrappers' own documentation and by
`job-check`-adjacent paths. So there are two entry points, one implementation duplicated, with no
pointer between them saying which is canonical.

**Why it is a hazard and not tidiness.** This is the CTL-126 duplicate-definition class that already
halted a lane once: a caller fixes one file, the suite exercises the other (or neither), and the
fix looks shipped. The measured instance is sharp — while fixing CTL-146 I had to decide which file
to edit, and the answer was NEITHER (the fix belonged in `lib.sh`); a successor with a
wrapper-scoped defect will not be so lucky.

**Fix shape.** ONE of them must become the implementation and the other a two-line delegate
(`exec`-free, so it keeps the adjudication contract), with a test asserting they cannot drift AND
a comment naming which is canonical. Do NOT delete the second: it is a published entry-point name.

**Not a duplicate of:** CTL-111 (the codex review path's four defects) — that is behaviour, this is
two copies of the file the behaviour lives in.

## CTL-159 — `ctl compact`'s documented BARE guidance crashed, and the handoff-first ordering had no stated way out

**State: FIXED on `main` 2026-12-23 (`7acc4dcac`). Filed LATE — the fix and its CHANGES entry existed
first, which is the publishing rule inverted and is recorded here rather than hidden.**

**Defect 1 (fixed).** `--guidance-text` is documented OPTIONAL (AGC-39 and the verb's own help) and
the four-file form ran `read_element_text(args.guidance_text)` unconditionally: `Path(None)` ->
`TypeError`. `--spec` hid it, so only the DOCUMENTED path failed. `read_optional_element_text`:
`None` -> `""`, absent file -> `""`, but an existing-UNREADABLE file still REFUSES.

**Defect 2 (WITHDRAWN, not fixed).** `ctl handoff --block-file` prepends #N and `ctl compact` carries
that same block, so the natural next step dead-ends at `ALREADY APPLIED`. **A fix was built and
REVERTED**: AGC-62's witness requires a re-run of the same payload to launch nothing, and a
handoff-first compaction is INDISTINGUISHABLE from that re-run in the state dir. What ships is the
contract instead — the refusal NAMES the way out (#N+1 as new work, or `--spec`), documented and
test-pinned.

## CTL-158 — the estate venv carries an EDITABLE install pinned to a WORKTREE, and NOTHING deploys the dev build it should carry

**State (2026-12-29 12:16Z): CHECK shipped 2026-12-22 (four mutants killed); DEPLOY half MERGED on `main` (`a2c953806` `[project.auto_install]` for agctl/cmru/cli-extended, `fca1e5491` ctl-doctor deployed-wheel check, `e31d0e668` installer baked onto PATH) and LIVE: `agctl-v0.1.0` released 2026-12-29 11:58Z (`ef02bb437`) and installed into `/opt/mdt/venv` via `rollout._install_local` (`agctl 0.1.0`, `import agctl` resolves into site-packages), remote fanout v1001/r1002 `ok:released`; `agctl` IS in `mdt-cockpit/pip/wheels.list` (merged `3ff7b06d5`). REMAINING: a rebuilt `mdt-cockpit` image carrying the PATH-baked installer (cmru release mdt-cockpit not runnable yet: version strategy none, push needs `GITHUB_PUSH_PAT` outside the caller env, previously-failing `image-runtime-built` lane), and the deploy tree `/opt/mdt/controller/current` still `0.1.dev20021+g5ec86388c` (doctor WARN `agctl-deploy`, rebuild `build-deploy-tree.sh /opt/mdt/controller/0.1.0 0.1.0` after the next code merge).** What landed on that branch: cmru `rollout._install_local` + the shipped installer accept a PEP 440 dev/local tag (`0.1.dev19893+gd627d9315`), so `cmru build agctl` deploys the retained dev wheel into `/opt/mdt/venv` through the digest-verified staged installer; `[project.auto_install]` is declared in `agctl/cmru.toml` (`after_build` + `after_release` -> `venv:/opt/mdt/venv`), `cmru/cmru.toml` and `libraries/cli-extended/cmru.toml` (`after_build = []`, `after_release` only, KI-248 Decision A); the Dockerfile bakes `rollout-cockpit-tools.sh` onto `PATH`; `ctl-doctor` accepts a non-editable wheel in the estate venv as `OK agctl` (install KIND from `importlib.metadata`, so the out-of-tree editable install stays `WARN`) and adds `agctl-deploy` (`/opt/mdt/controller/current/VERSION` == installed agctl version). Witnessed end-to-end against a temp venv with the real staged installer (`local.status = "installed and verified"`). REMAINING at 2026-12-29 12:16Z: a rebuilt `mdt-cockpit` image carrying the PATH-baked installer (plus the released `agctl` wheel). DONE since: `agctl-v0.1.0` released + installed in `/opt/mdt/venv` (`0.1.0`) + v1001/r1002 fanout; `agctl` added to `mdt-cockpit/pip/wheels.list` (`3ff7b06d5`); earlier live rollout (`cmru build agctl` via auto_install; venv non-editable 0.1.dev20021+g5ec86388c), `/opt/mdt/controller/current` built with `scripts/controller/build-deploy-tree.sh` (0.1.dev20021+g5ec86388c), `ctl-doctor` `agctl-deploy` OK at that time. Original 2026-12-22 state: CHECK shipped (four mutants killed), DEPLOY half OPEN.**
**Measured 2026-12-22, reported by a fresh session, verbatim:** *"the PostToolUse hook fired an estate
collector that exited 2 — `agctl estate: unrecognized arguments: --digest` … an arg-parser/signature
mismatch, not a data problem."* **It was NOT an argparse defect.** `--digest` has been in
`main`'s `cli.py` for a long time; the session was running a DIFFERENT `agctl`.

**The mechanism, measured:**
- `/opt/mdt/venv/lib/python3.14/site-packages/__editable__.agctl-*.pth` contained the single line
  `/workspaces/vbpub/.worktrees/agc44-fix/agctl/src`, and the dist-info's `direct_url.json` recorded
  `file:///workspaces/vbpub/.worktrees/agc44-fix/agctl`.
- That worktree's `agctl/src` head `48cb9f80e` is an ancestor of `main` and **665 commits behind** it;
  its `cli.py` has **0** occurrences of `--digest` (main has 1).
- So `import agctl` resolved there **from every cwd** — `/tmp` included — and the PostToolUse collector
  the hook derives from PATH (`agctl estate --digest`) died for every session in the estate. Reproduced
  from `/tmp` before the fix; `estate --digest` works from `/tmp` after it.

**Also measured while reproducing, and worth knowing:** a **symlinked** `python3` (the shape the doctor's
own test fixture builds) ALREADY loses this venv's `site-packages` — `ModuleNotFoundError: No module
named 'agctl'` under a symlink-only PATH, while the real `/opt/mdt/venv/bin/python3` imports it fine.
That is why the doctor's new check reports `EGG` honestly under the fixture rather than assuming.

**WHAT IS NOW CHECKED (`ctl-doctor.sh`, four summons killed):** the check resolves the directory
`import agctl` returns and reports `OK` inside the repo tree, **`WARN` naming the worktree** when it
resolves into `.worktrees/<name>` (the measured failure — a frozen branch head whose surface drifts
from `main`), `WARN` outside the repo tree, and `WARN` when agctl cannot be imported at all (the
collector then degrades to `ESTATE FAILED`). `AGCTL_RESOLVE_CMD` is the test seam, the same convention
`KEEPALIVE_PROC` holds.

**WHAT IS STILL OPEN — the operator's actual requirement.** Verbatim: *"afaik we want to deploy the
latest (dev) build to our standard venv"* and *"usually cmru does our estate build, local deploy and
release. eventually agctl needs to use this as well. on every dev build we want to use, it needs to be
deployed. check that this is known and done."*
- **Known? PARTIALLY.** `pip install -e` IS the documented install for cmru (`README.md` §Install,
  developer checkout) and topos, and `AGENTS.md` names `/opt/mdt/venv` as the estate venv — but
  **nothing in the estate RUNS that step**: `grep -rn "pip install -e"` finds only prose. `cmru build`
  is the artifact builder (`cmru.release.console.log`), and `cmru versions --dev-build` is the regime
  a release RECORDS for internal targets — neither is "deploy this checkout into the venv".
- **Done? NO.** The install that pointed at `agc44-fix` was thus drifted with **no owner and no check**,
  and the fix this session was a manual `pip install -e /workspaces/vbpub/agctl` — a one-off, which is
  exactly the shape that regressses.
- **What should close it:** ONE verb that deploys the current dev build of each in-house package
  (`agctl`, `cmru`, `cli-extended`) into the estate venv, run after every build and checked by
  `ctl-doctor` — the natural home is cmru (it already owns estate build/release), with agctl as a
  CLIENT of it, matching the operator's "eventually agctl needs to use this as well".
- **The trap to encode:** the venv is in the container's writable layer, so a container recreate loses
  it; `AGENTS.md` says the durable form is the image wheel list (`mdt-cockpit/pip/wheels.list`), and
  **agctl is NOT in that list** (only `cli-extended`, `ciu`, `cmru`, `topos`, `run-gate`, `cgprofile`).

**Witness a fix must satisfy:** a fresh container reaches `ctl-doctor` `OK agctl` WITHOUT a manual
install step; `ctl-doctor` FAILS when the venv resolves into a worktree (already witness-tested, four
mutants killed); and the deploy verb is exercised at least once end to end, not just documented.

## CTL-153 — `ctl persistence --move` leaves a 175 B POINTER STUB that costs the new section its tail, and there is no verb to release it

**State: FIXED on `main` 2026-12-22 (seven mutants killed; applied to this role's own STATE, 11,909 -> 5,733 B).**
**Was OPEN 2026-22-12, filed by vbpub-agctl while troubleshooting something else. Severity: Low,
but it grows monotonically — every compaction adds a permanent stub.**

**THE FIX (`ctl persistence --release`).** It removes every pointer stub whose body is PROVABLY in
`STATE-archive.md` — matched on the heading TEXT the archive's own move header declares, which is the
positive control — and REFUSES, naming the section, when a stub's body the archive does not hold
(`docs/design/agctl/DECISION-2026-12-22-state-is-judgement-not-quota.md`, point 2: mechanical only
where obsolescence is provable). Plan-then-apply holds, so a refusal releases nothing. `--plan-only`
reports the state the call WOULD leave (the first version measured the pre-release file, so every
released stub read as "remaining").
**Applied live:** this role's STATE went **11,909 -> 5,733 B**, 21 stubs released, and an INDEPENDENT
check (not the tool's own receipt) confirmed all 21 headings still have archive bodies and all 3 live
sections survived byte-identically.
**Witness, mutation-proven (7 killed):** release-writes-nothing, release-skips-the-positive-control,
unprovable-stub-tolerated, preview-writes, release-eats-live-sections, preview-geometry-reads-the-old-file,
remaining-measured-on-unreleased-text.
**Found in passing:** the module's four pre-existing tests failed on clean `main` because they
hardcoded the caps 13,125/15,000 after the defaults moved to 12,250/14,000 — they now READ the cap
(`effective_state_cap()`), so a legitimate retune cannot break the suite again.

**The measurement:** after a series of legitimate `ctl persistence --move` calls, this role's STATE.md
carried **22 sections totalling 9,714 B, of which 21 were pointer stubs costing 3,669 B (38%)**. The
stubs said almost nothing:

> `Pointer: moved to STATE-archive.md by ctl persistence at <UTC> (<N> B, exact text there; resume-read.sh does not read that archive - open it for this section)`

**The consequence, and why it is not merely untidy:** the stub is PERMANENT, so the cost compounds. Each
`--move` makes the file smaller by the body and larger by 175 B forever, and a controller that compacts
often ends with an almost-fully-stubbed STATE whose real content is a handful of recent sections. In the
instance measured, the live file was 12,551 B against an effective cap of 12,250 B, so **301 B of the
OLDEST stubs — the least informative bytes in the file — were cut from the reader's view by the head
slice.** The newest section is at the head and stays served, so nothing important was lost THIS time;
the defect is that the file cannot keep up as moves accumulate.

**No verb releases a stub.** `ctl persistence` has `--move` and `--plan-only`; re-issuing the same
`--move` is a no-op (`already moved`), so the stub is not removed by repeating the call. A controller
therefore has exactly one way to shed a stub: hand-editing the file, which is the operation the tool
exists to replace.

**Fix shape (not implementation):**
1. A `--release`/`--drop` disposition that REMOVES an existing pointer stub (the body is already in the
   archive, so this is a pure delete of one line plus its heading).
2. Or, better, `--move` writing a ONE-LINE pointer without its own `## <UTC> — <long title>` heading
   (the heading duplicates the archive's own heading, which is the same text), which would cut the
   cost from ~175 B to a few bytes and cap the growth.
3. The archive already carries the exact text and the timestamp, so a stub need not restate either.

**Witness a fix must satisfy:** a state dir with three moved sections must, after releasing them,
(1) contain no pointer lines, (2) still have every body present in `STATE-archive.md`, and (3) leave a
`ctl persistence --plan-only` report that is CLEAN. A fix that only shrinks the stub text would pass a
byte count and still grow forever, so the witness must check the ABSENCE of stubs, not their size.

## CTL-152 — `pi-run-ctl state` returns `status: "done"` when the run is ALIVE; one word, two subjects

**Status:** OPEN 2026-12-22; filed by vbpub-truenas. Severity: Low-to-Medium — it is a defect in the CONSUMER'S
reading, not a missing signal, which makes the fix cheap and the severity low.

### The mechanism (verified in the driver and in real payloads, by identifier not line)

`pi-rpc-driver.py`'s `handle_state` ends with:

```python
ok = bool(record.get("success"))
self.write_result(identifier, {"id": identifier, "ok": ok,
                               "status": "done" if ok else "failed", ...})
```

**`ok` is whether the state QUERY succeeded, not whether the run finished.** `done` there means "I answered your
question". `pi-run-ctl.sh <run> state` then hands that object to a caller who reads `done` as "the run is over".

Measured in existing payloads (`artifacts/release-program-20261027/codex/runs/L1-live-r1002.ctl/results/*.json`),
no capture needed:

```
done   | streaming=True  | asstMsgs=34 | ok=True
queued | streaming=None  | asstMsgs=None | ok=True
queued | streaming=None  | asstMsgs=None | ok=True
done   | streaming=True  | asstMsgs=38 | ok=True
```

The object is **self-contradictory within one JSON**: `status: done` beside `data.isStreaming: true`.

### A THIRD meaning in the same field

`queued` also appears in `status`: a steer that has been accepted but not yet submitted (this is how a steer
sits behind a blocked tool call). So the field carries **at least three subjects** — "the query was answered",
"the run is over", "the steer is waiting" — and `handle_abort`/`handle_compact` write `"done"` in the same slot
with a fourth sense (the action completed).

### WHAT IT COST, two ways in one session

1. This controller read `status: done` for an agent that was **alive and 35 minutes into a single blocked tool
   call**, twice, and nearly reported it as finished.
2. A steer sent to that same run returned `{"status":"queued"}` and was **invisible** — the run had a tool call
   open, so the queued steer could not land. Reading `queued` as "delivered" would be the same error from the
   other side.

**Second-order note, and it LOWERS the severity:** the same object carries `updated_epoch` and
`assistantMessages`, which advance while the run is alive. A caller CAN detect the contradiction from the same
payload. So this is not "agent liveness is unobservable"; it is "the one field a caller reaches for first
answers a different question".

### WHAT WOULD CLOSE IT

A NAME, not a mechanism. The reply's own token should say what it means (`answered` / `queued` / `refused`), and
the caller's OUTCOME must come from the `.done` marker plus the report — the two must not share a field. If a
single field must keep `done`/`failed` for compatibility, then `state` must not also use it for "the query
worked".

**Witness a fix must satisfy:** a run that is streaming when `state` is asked must NOT report an outcome word at
all; and `status` must be tested for its own meaning rather than the caller's. **A test asserting
`status == 'done'` after a successful query PASSES on today's defect and certifies nothing** — that is the
vacuous form to avoid.

**Same family as AGC-82** ("which holdings survive a harness restart?"): both are "is this thing over / can I
trust this signal", and both were answered today by `/proc` inspection rather than by the tool saying so.

---

## CTL-154 — the generated resume prompt GLUES text: a separator is lost between two units of the prompt

**State: FIXED on `main` 2026-12-22 (witness mutation-proven; see ROOT CAUSE below). Was OPEN — operator
caught it 2026-12-22 ("i noticed a few times").**
**The operator's words, verbatim:** *"i noticed a few times that space/delimitation is missing the the resume
prompt, e.g. i see `FIRST ACTION, in ONE call: cd /workspaces/vbpub/scripts/controller && ./resume-read.sh
agctlIt prints STATE (newest section authoritative) and HANDOFF's #153 block.Then: ...` - maybe because you
removed new lines? but now things get glued together that shouldnt."*

**The symptom is precise: CONJOINED TEXT, not truncation.** `agctlIt` joins a command to the sentence
introducing the next paragraph; `block.Then:` joins the end of one statement to the start of the next.
Nothing is MISSING at those points — a SEPARATOR between two units is.

**MEASURED 2026-12-22 in `scripts/controller/hooks/ctx-hooks.py`. The obvious suspects are CLEARED so a
successor does not re-clear them:**
- The composer joins with NEWLINES, not glue: `session_start_text` ends `text = "\n".join(lines)` (`:1501`);
  `read_order` likewise (`:1442`, `:1457`). That path is sound.
- No destructive-join idiom exists in the tree: grepping `scripts/controller/*` and `agctl/src/agctl/*` for
  `tr -d` of newline, `paste -sd ''`, `join('')`, `s/\n//g` returns **nothing**.
- `bounded_line` (`:719`) DOES collapse whitespace (`" ".join(str(v or "").split())`) and is a genuine
  candidate wherever a multi-line value is funnelled through it — but it is NOT yet shown to be ON the
  resume path. Do not assume it is.
- **Separate defect found in passing, do not conflate:** `bounded_note` (`:725`) cuts at a literal
  `READ_ORDER_LIMIT = 9,000` while its own comment says *"hook stdout/additionalContext cap is 10,000
  chars"*. 1,000 characters of headroom are surrendered. This is only reachable in the BOUNDED
  (PostToolUse) mode; fixing CTL-154 will not necessarily fix it, and vice versa.

**NOT YET ESTABLISHED — this is the work, and it must not be guessed:**
1. **WHICH delivery path the operator saw.** Three exist and they are different code: (a) the SessionStart
   hook (`session_start_text`, unbounded); (b) the PostToolUse `additionalContext` (`bounded_note`, 9,000
   cap); (c) the controller's OWN hand-assembled prompt — which is where "FIRST ACTION, in ONE call" most
   plausibly originated, since that phrase is authored prose, not hook output. **A fix aimed at the wrong
   path certifies nothing.** First step: reproduce on the REAL path by capturing the exact emitted JSON (or
   the exact bytes the controller pasted), not by re-reading source.
2. **Whether the loss is at DELIVERY or at the CONSUMER'S RE-RENDERING.** The operator pasted a terminal
   rendering of what the model received. If the newline survives in the JSON and only the display collapses
   it, the ticket should be DOWNGRADED rather than "fixed". State which of the two it is before editing.

**Why it matters more than it looks:** a conjoined resume prompt reads as ONE run-on instruction at exactly
the moment a successor is least able to notice it. `resume-read` and `agctl` are the product's handover
surface, and "the successor obeyed a glued instruction" has no second chance.

**Witness a fix must satisfy:** a capture of the real delivery showing a separator preserved between the two
units named above, taken from the path actually in use — and a statement of whether the earlier sightings
were the same path or a different one.

### ROOT CAUSE AND FIX — both questions ANSWERED by measurement, 2026-12-22

**Path (c), the controller's own compact helper — and the loss is at DELIVERY, not the display.** Two
controls settle it, neither of them a re-read of source:

| artefact | newlines in it | what it shows |
|---|---|---|
| `/tmp/prompt-149.txt` (the controller AUTHORED, 2026-12-18) | **present** (`cat -A`) | the prompt was written multi-line |
| delivered message, raw session JSONL `f3ed8304…` L124974 (`agctlIt`) | **0** | the pane received it GLUED |
| the operator's OWN paste into this session (L6) | **43** | the JSONL keeps newlines when they are delivered |

So this is NOT the readback re-render and NOT `bounded_line` (the two suspects the first half of this
entry named): the stored message had **zero** newlines because the helper typed it as one literal line.

**The exact line.** `h-claude-compact.sh` (symlinked as `compact-resume.sh`) sent the prompt with
`send_text "$(cat -- "$prompt_file")"`. `send_text` → `send_chunks` types the text as ONE literal line
in ≤400-char chunks; a newline inside it is not a line break to the receiving composer. The GUIDANCE path
already knew this and flattens `\n`→space explicitly (`guidance=${guidance//$'\n'/ }`, AGC-39); the
PROMPT path was never given the equivalent, so its own breaks vanished. `$(cat)` also strips trailing
newlines, which is why the delivered tail read `…done).` with no reset.

**The fix (Track 1, on `main`, with the witness that FAILS before it).**
- `resume-lib.sh` gains `send_paste <FILE>`: ONE bracketed paste via `load-buffer` → `paste-buffer -p`
  → `delete-buffer` → Enter, the SAME idiom `ctl-pane.sh cmd_send_text` already uses for multi-line
  steers. It takes a FILE PATH, not text, because `send_paste "$(cat f)"` would re-introduce the
  command-substitution stripping (measured: 53 vs 54 bytes with one trailing newline). It still refuses
  invalid UTF-8 before staging, preserving the contract the chunker used to enforce (test: invalid-prompt
  exit 6).
- `h-claude-compact.sh` sends the prompt through `send_paste "$prompt_file"`, and the guidance comment now
  says the two sends are deliberately DIFFERENT.
- `test-compact-resume.sh` asserts the pane received the prompt **byte for byte** (`cmp` of the pasted
  bytes vs the file), and the stub records `load-buffer`/`paste-buffer` so a glue regression is visible.

**Witness, mutation-proven.** Reverting the one line to `send_text "$(cat …)"` makes the new test FAIL
(`happy path call sequence`); restoring it makes it PASS. The pi helper is deliberately NOT changed: pi's
editor DROPS a literal LF (measured), so `pi_send_text` keeps its flatten-to-one-line — the two harnesses
have different composers and must not share this fix.

## CTL-155 — an assay R2 lane cannot be SHARDED REMOTELY: run-gate's owned flags land AFTER its `--` marker

**State: DEMOTED 2026-12-22 — this is a DOC GAP plus a FEATURE GAP, not a defect to build. The
"build both surfaces" framing is WITHDRAWN.**
**The peer RETRACTED its generalisation and I RE-VERIFIED the retraction rather than accepting it** —
accepting a retraction on trust is the same N=1 error committed from the other direction.

### WHAT SURVIVES, after measuring BOTH claims in this tree
- **The refusal is a LANE-KIND property, and that is correct behaviour.** `run_gate.py:23712` gates the
  forward parser on `lane["kind"]`: a `command` lane takes `lane["_request_args"]` verbatim (no owned-flag
  check at all); only an `assay` lane reaches `parse_assay_forward`, where `ASSAY_FORWARD_OWNED` refuses.
  So `--shard` after `--` **works** for a command-kind lane and is **refused** for an assay lane. Measured
  in the declarations: `ciu/run-gate.toml` declares `kind = "assay"` for `ciu` and `ciu-gate`; topos and
  hostobs declare `kind = "command"`. **`remote-gate.py:942-944` is NOT wrong and `ASSAY_FORWARD_OWNED` is
  NOT a bug.** The `ciu` campaign genuinely cannot be sharded remotely; a command-kind lane genuinely can.
- **(a) THE ONLY DOC DEFECT, and it is a ONE-LINE ERRATUM.** `remote-gate.sh:10-14` says the
  pass-through "delivers `--shard` to the lane's command flags (**a lane must declare `accepts_args = true**)".
  That condition is true for a COMMAND lane and MISLEADING for an assay lane, where a Run-Gate-owned flag
  after `--` is refused (exit 2) no matter what the lane declares. The doc is silent on the split; one
  sentence naming it is the whole fix.
- **(b) A REAL FEATURE GAP, not a defect:** the renderer has no way to place a flag BEFORE its `--` marker,
  so a caller cannot say "this flag is for run-gate itself" through the `--` pass-through. That is a
  capability request, not a bug — and it is NOT needed to make a command lane work today.
- **The third/fourth surfaces filed with this ticket stand unchanged** (the silent-lane watchdog and the
  malformed profile verdict); they are cmru/assay's, and they were measured independently.

### The peer's own erratum, recorded because it is the SAME error this estate keeps making
It generalised N=1 (`ciu` refused) to N=all ("remote shards are impossible"), and then quoted
`run_gate.py:946` for a sentence that is not there — that line is `retained_record_problem`, about retained
containers. **The counter-case was in the code it was reading.** The generalisation in this ticket followed
it; both are now corrected here by measurement, not by trusting the correction.

### Measured, two surfaces of ONE fact
1. **The parser refuses the flags AFTER `--`** — `run-gate-project/run_gate.py:16053-16057`:
   `if flag in owned: … fail(f"{flag} is owned by Run-Gate: give it before '--' (or drop it)")`,
   with `ASSAY_FORWARD_OWNED = ("--jobs", "--shard", "--merge-shards")` (`:15966`). These ARE run-gate's
   own options — but ONLY before its end-of-options marker.
2. **The renderer puts them AFTER `--` unconditionally** — `scripts/netcup/runner/remote-gate.py:942-944`:
   `args=("$LANE"); [[ -n $BASE_SHA ]] && args+=(--base "$BASE_SHA"); if (( ${#EXTRA[@]} )); then args+=(-- "${EXTRA[@]}"); fi`.
   Any `--shard/--jobs/--merge-shards` a caller passes after `--` therefore lands in the refused position.

**Real run:** `rgw-20261222T182959-p2861036-ciu-v1001` → `verdict ERROR, exit_code 2, reason "--shard is owned
by Run-Gate: give it before '--' (or drop it)"`. Both hosts run 25.10.0, identical tuple.
**Control:** the SAME flags in run-gate's OWN position PASS locally (`R2 jobs: lane=ciu.shard1of8 N=1 mode=explicit`).

### The doc-vs-behaviour disagreement that hides it
`scripts/controller/remote-gate.sh:10-14` DOCUMENTS the opposite of the parser: *"the rendered host job puts
run-gate's end-of-options marker in front of it … so `... -- --shard 2/8` delivers `--shard` to the lane's
command flags (a lane must declare `accepts_args = true`)."* That is true for a lane's OWN flags, and FALSE
for the three run-gate OWNS. A reader follows the docstring and gets exit 2.

### Why it is not a one-file fix (do not certify a half)
The fix has TWO surfaces of the SAME repo (both mine), and a fix aimed at one certifies nothing:
- **Front door:** `remote-gate.sh:271-297` assembles the caller's argv. It must recognise
  `--shard/--jobs/--merge-shards` and route them to run-gate's OWN position (BEFORE its `--`), not into
  the `extra` lane array.
- **Renderer:** `remote-gate.py:942-944` emits `args+=(""$LANE"" … -- "${EXTRA[@]}")`; the owned flags it
  now receives must be appended BEFORE the `--`, alongside `--base`.
Both change together, and the front-door docstring (`remote-gate.sh:10-14`) must be corrected in the same
commit — it currently INSTRUCTS the broken spelling.

**A PEER'S RECOMMENDED SPLIT WAS CHECKED AND REFUTED (recorded so no successor re-files it):** the ciu
peer proposed filing the run-gate side as `RG-345`, on the claim that run-gate's help/skill advertises
`--shard` as a pass-through. **Measured false:** `run-gate-project/.claude/skills/run-gate-cli/SKILL.md:103`
shows `--shard 1/3` in run-gate's OWN position, `README.md:269` and `SPEC.md:3361` (`R-53a`) document it as
run-gate's own option, and `run_gate.py:23114` is a real `add_argument("--shard", …)` with matching help.
No run-gate doc claims `--shard` is forwardable. So there is NO run-gate defect and NO RG ticket: the
entire bug and its only misleading documentation are inside agctl's front door/renderer.

### Second surface, same remote path, worth its own line (do not let it hide behind the shard bug)
`WARNING profiling: daemon watch failed: watch returned a malformed verdict — no profile recorded`, with
the observer socket mounted and `RUN_GATE_PROFILE_SESSION` set. The daemon answered MALFORMED — a
cgprofile↔run-gate contract mismatch, not a missing mount. Needs a ticket of its own once the shard fix
gives a stable remote path to reproduce against (it was seen on the same broken runs).

### Third surface — a SILENT-FOR-MINUTES lane trips a watchdog that reads ITS OWN timeout as a failure
**Measured 2026-12-22 (the ciu peer hit it live on a HEALTHY lane; both halves verified in the tree):**
- `assay/src/assay/runner.py:451-452` captures the lane child with `stdout=subprocess.PIPE,
  stderr=subprocess.PIPE`, so a lane that prints nothing for minutes (a 22m05s shard baseline was the
  measured case) produces NO console output the supervisor can watch.
- `cmru/src/cmru/runner.py:24` `DEFAULT_NO_PROGRESS_TIMEOUT_SECONDS = 1800.0` — so any project step that
  runs such a lane dies at 30 min with `[cmru] 'run-gate' produced no output for 1800s` →
  `run-gate: interrupted before a closed result (exit status 143); verdict ERROR, exit 2`, on a PASSING
  lane. cmru's KI-253 raised the bound for ciu's OWN gate but left this DEFAULT at 1800 s.
- ciu fixed it in ITS config (`no_progress_timeout_seconds = 28800`, `73783c7ac`, CIU-259); the DEFAULT
  and the assay capture are unchanged, so every other consumer is exposed. **File separately** (it is
  cmru+assay's surface, not remote-gate's) once the shard path can reproduce it deterministically.
- **RE-CONFIRMED LIVE, reported by the ciu peer, NOT measured by me (kept separate on purpose):** its
  release attempt 1 died at 2026-12-20:47Z on this same 1800 s bound; attempt 2 runs with 28800. The
  **counterfactual to watch for** is same lane, same box, same image, ONLY the bound changed — if attempt
  2 passes, that converts this from a ciu anecdote into a proven estate defect. **This ticket should not
  claim that counterfactual as settled until the ciu peer reports the attempt-2 result; a green attempt
  2 with an unchanged default is the evidence, not the inference.**

### Repro the peer gave (dry run, no host work)
`CONTROLLER_REMOTE_DRYRUN=1 CONTROLLER_REMOTE_DRY_HOLD=1 scripts/controller/remote-gate.sh v1001 ciu ciu 06b5beecbd4d --base e7024877d -- --shard 2/8 --jobs 1`
Peer's full record: `.controller-state/ciu/reports/R2-remote-shard-delivery-20261222.md`.

### Witness a fix must satisfy
A DRY run whose rendered `args=` line shows `--shard` BEFORE run-gate's `--` (a string assertion on the
rendered job, not a live host), AND a real sharded run that reaches `R2 jobs: … mode=explicit` remotely
where it currently exits 2.

**Related:** RG-345 was REFUTED, not filed (no run-gate defect; see above). **Not** the same as CTL-150
(a finished remote run looking dead locally) — that is collection; this is delivery of the flag.

## CTL-156 — `resume-read.sh` serves the OLDEST end of STATE.md, but `ctl compact` writes the NEWEST at the END; the reader's advice "shorten it" is not the fix

**State: FIXED on `main` 2026-12-22 (five mutants killed, three fixtures).** Was OPEN, MEASURED 2026-12-22
in a scratch fixture AND on a real role (operator-reported).

**THE FIX (`state_slice` + `state_body_direction` in `resume-read.sh`).** Direction is DERIVED from the
file, never assumed: if the `## ` headings carry comparable timestamps, the end holding the maximum is
the newest; a standing undated block above the first dated heading marks a hand-curated file, which is
served from BOTH ends (header + newest log) with the middle omitted; otherwise the head is served.
Every branch STATES which end it served and names what it omitted, and the over-cap advice is now
the CONTROLLER-JUDGEMENT sentence naming `ctl persistence --release` as the ONE mechanical relief --
`state_oversize` was DELETED rather than left dead carrying the rejected "shorten it" instruction.
**THREE fixtures, all mutation-proven (five killed):** chronological newest-LAST serves the newest and
names the omitted oldest; hand-curated standing block served from both ends; newest-FIRST serves the
top. `blind-tail-slice` FAILS the standing fixture, `always-head` FAILS the chronological one — i.e.
neither hard-coded direction can pass, which is the whole point.
**Two test-quality notes worth keeping:** (1) mutation found an EQUIVALENT mutant — two branches both
printed `head`, so removing one changed no test; they are now one branch, and the single print is
mutant-killed. (2) `resume-read.sh` had no newest-first fixture at all, so that branch had NO witness.
(3) `state_slice` reads its OWN buffer rather than the shared `$TMP`, because a slice that depends on
what the previous slice left in a scratch file is a coupling that only shows up on a two-slice read.
**Severity: high** — a successor is handed the least important bytes and loses the newest, which is
exactly where the goal, the in-flight identifiers and the next action live.
**Owner:** vbpub-agctl (`scripts/controller/resume-read.sh`, `scripts/controller/ctl-compact.py`).
**The operator's framing, verbatim:** *"this seems insane. what may be pruned, compacted, updated, ...
is a controller / session decision, we cannot do this mechanical"* and *"resume-read should not
truncate but inform how to treat things the right way."*

### The measured defect — a DISAGREEMENT ABOUT DIRECTION, not just a size
- `ctl-compact.py` `append_state_section` merges `current.rstrip() + "\n\n" + section` (`:929`): **the
  newest section lands at the END.** Its own comment (`:936-948`) records the consequence and relies on
  the file being held under the cap instead.
- `resume-read.sh` prints STATE through `whole_file` -> `emit` with mode **head** (`:377`), so over cap it
  serves the **FIRST cap bytes — the OLDEST sections**, and cuts the newest.
- **Reproduced, 7 chronological sections, cap 4,000:** the served body was SECTION **1–5**, and the notice
  named SECTION **6–7** as omitted. The newest entries were precisely the ones dropped.
- Real instance reported by the operator: a role's STATE was **45,530 B against a 14,000 cap** (`31%`
  served), and its cleared GOAL sat at the TOP, so the successor would have received the oldest entries
  and missed the goal, the result and every measured rule.

### WHY THE OBVIOUS FIXES ARE WRONG (each fails a real case)
- **Just make the reader serve the TAIL.** Two authoring styles exist in the wild and the reader cannot
  tell them apart: `ctl compact` writes newest-LAST, but a hand-curated STATE (this estate has them) may
  put a standing `## GOAL STATUS` / `## OPEN OPERATOR DECISIONS` block at the TOP and the log below. A
  blind tail-slice would cut the standing block. **Direction must therefore be decided from the FILE's
  own structure, not assumed.**
- **Just tell the controller "shorten it"** (what `state_oversize` says today, `:319`). That is the
  mechanical instruction the operator explicitly rejected: which entries are obsolete is a CONTROLLER
  judgement, and the tool has no evidence of obsolescence.
- **Just raise the cap.** `RESUME_READ_TOTAL` (28,000) is a Bash-inlining budget; every cap is scaled to
  it through `fit_caps`, so a bigger STATE cap steals bytes from PLAN/BLOCK/DECISIONS.

### WHAT THE TOOL *CAN* MECHANICALLY KNOW, and therefore what it may say
The operator's own carve-out: *"except if agctl would own some state entries and can mechanically verify
it is obsolete and irrelevant now."* Three facts the tool CAN establish without judging:
1. **A pointer stub whose archive body exists** — the section was already moved; its live bytes are a
   pure duplicate pointer. `ctl persistence --move` writes exactly this (CTL-153). Releasing those is
   mechanical and verifiable (the archive is the positive control).
2. **A section whose ONLY content is superseded by a newer section** — not mechanically decidable; do
   NOT pretend otherwise.
3. **Which end is newest**, from the format itself (see fix shape).

### FIX SHAPE (not implementation)
- **(a) The reader must not pick an end blindly: detect the ordering.** If the file's headings carry
  timestamps, the newest is the maximum; otherwise use the
  ordering the file itself exhibits (first vs last heading) and SAY WHICH END IT SERVED and what it
  omitted — that is the "inform how to treat it" the operator asked for, not a silent cut.
- **(b) The reader's over-cap advice must stop prescribing the mechanical edit.** Replace
  "shorten it to what the next session needs" with a statement of WHAT is below and WHICH of the two
  mechanical facts above (if any) relieve bytes; leave the editorial decision to the controller, named
  as a controller decision.
- **(c) `ctl compact` should align its own write to what the reader serves** — or, better, the reader
  should serve by ordering so the two cannot disagree. One direction MUST be chosen and recorded;
  today the tool writes one way and reads the other.

### Witness a fix must satisfy
A 7-section chronological fixture (newest written last) over cap: the SERVED body must contain the NEWEST
section, and the notice must name the omitted OLDEST ones. A hand-curated fixture with a standing
`## GOAL STATUS` block at the top and a log below: the SERVED body must contain the standing block. Both
must state which end was served. A test that only checks "some sections appear" passes today and is
vacuous.

**Related:** CTL-153 (the pointer stubs, fact 1 above), CTL-148 (rotation against the effective cap —
same family: WRITE and READ disagreeing about a number), CTL-154 (this window's other "the reader was
told the wrong thing" defect).

## CTL-157 — there is NO verb to PREPEND a handoff block alone, so a mid-session handover is hand-assembled and loses a header

**State: FIXED on `main` 2026-12-22 (six mutants killed, eleven witnesses).** Was OPEN, MEASURED
2026-12-22 on a real role (the `ciu` peer lost a block header live).

**THE VERB: `ctl handoff --block-file <PATH>`** (`scripts/controller/ctl-handoff.py`, dispatched by
`ctl`). It reuses `prepend_handover_block` (`ctl-compact.py:836`) verbatim — that function already
inserts at the top preserving the file, refuses a skipped/repeated number, refuses an already-applied
payload with evidence, and writes atomically. The verb adds NOTHING to that logic; it only makes it
reachable WITHOUT compacting a pane, which is the gap the whole ticket is about. `--check` reports the
ENUMERATED sequence and refuses holes/duplicates; `--plan-only` previews.
**MEASURED AGAINST THIS ROLE'S OWN HANDOFF, which is why the verb found something:** the first run
refused with `missing [1..18, 28, 41, 42, 44, 46, 62]`. That exposed a real design flaw in my own
gate — **handoffs are ROTATED**, so a live file legitimately starts at #19 with nothing below it
(`ctl-hygiene` H1 reports exactly that). Counting 1..highest called archived history "damage" and
would have refused every healthy file in the estate. The window is now LOWEST-present..highest, and
the same run reports only the six REAL holes: **28, 41, 42, 44, 46, 62**.
**The baseline is reproduced as a FAILING test**, and the first draft of it was WRONG in a way worth
recording: a handoff WITH a `# handoff` preamble makes `tail -n +2` harmless (it drops the preamble,
not a header), so the test asserted damage that did not exist. The peer's file began with a BLOCK
HEADER; on that shape line 1 carries the header AND its marker, so `tail -n +2` deletes #N whole while
`grep -c` still says 3 — the silent shape. Both fixtures (`preamble=True`/`False`) exist for this.
**Mutants killed:** check-ignores-the-hole, preview-writes, contiguity-hard-coded (which needed its
OWN test added: hard-coding `contiguous: True` survived because the verb refuses to write a holed
file — a flag nothing can falsify is decoration; the falsifying path is a PRE-EXISTING hole whose
next number is still highest+1), plus the refusal-path mutants.
**THE SKILL still says "never append by hand" without naming this verb** — the rollout note below
applies.
**Severity:** high for the handover surface — the handoff has no second chance, and the failure is
SILENT (the file is valid markdown; only the numbering is wrong).
**Owner:** vbpub-agctl (`scripts/controller/ctl-compact.py`, and the `controller-handover` skill).

### The exact failure, verbatim from the session that hit it
```bash
H=.controller-state/ciu/HANDOFF.md && FIRST=$(head -1 $H) && { cat /tmp/ci-58-handover.txt; printf '\n'; tail -n +2 $H; } > /tmp/h.new && mv /tmp/h.new $H
```
Old `#57`'s header was chopped by `tail -n +2`; the `head -1` that captured it was a dead variable. Two
handoff-insertion failures in one session.

### WHY IT HAPPENED (the important part — it was not sloppiness)
`ctl compact --spec` is the ONLY atomic form and it does EVERYTHING: handover block + STATE rotation +
resume prompt + pane compaction. **When a controller wants to write a block and NOT compact, the tool
offers nothing**, so hand-assembly is the only path — and the skill says "you never append it by hand"
while giving no verb for the case that arises. That is a documented instruction a caller cannot obey.

**What the existing code already gets right** (so a fix should reuse it, not reimplement):
`prepend_handover_block` (`ctl-compact.py:836`) already
- inserts at the top preserving the whole old file: `current[:position] + block + current[position:]`;
- REFUSES a skipped/repeated number ("the next block must be #{highest + 1}");
- refuses an already-applied payload with evidence rather than inviting a renumber (AGC-62);
- writes atomically.
It is simply not reachable WITHOUT also compacting.

### FIX SHAPE
1. **A standalone `ctl handoff add`** (or `ctl compact --handoff-only`): prepend ONE block, number it
   from the file, write atomically, and **echo the resulting `## RESUME HERE #` sequence** so the caller
   sees the numbering it produced. No pane preflight, no STATE rotation, no compaction.
2. **THE GATE MUST ENUMERATE, NOT COUNT** (the session's own lesson, verbatim: *"`grep -c '^## RESUME
   HERE'` would have said 52 … only the ENUMERATION of the actual numbers exposed the gap"*). A count of
   headings is a proxy for truth; `## RESUME HERE #58 #56 #55` has the right count and a hole. The verb
   must refuse a sequence that is not contiguous-to-highest, and `ctl-hygiene.sh` should report it.
3. **The skill must name the verb for the "block only" case** — today it says never hand-append and
   offers no alternative, which is how a careful session still ends up with `tail -n +2`.
4. **The insertion idiom itself should not exist in any skill or memory as a shell one-liner.**
   A `tail -n +2` rewrite through `>` is non-atomic (a failed `mv` leaves half a file) and strips line 1
   unconditionally; both hazards vanish behind the verb.

### Witness a fix must satisfy
A three-block HANDOFF.md, add a fourth with the standalone verb: (1) all four headers present and
contiguous, (2) the pre-existing body byte-identical, (3) a second call with the SAME number refused
naming the obstacle, (4) a call that would skip a number refused, (5) the temp-file path used (assert
no `>` rewrite), (6) the echoed sequence matches a re-grep of the file. Plus: reproduce the `tail -n +2`
failure in a fixture as the test's FAILING baseline, so the test proves the verb prevents exactly it.

**Related:** CTL-137 (ctl compact reports the cap it READ), AGC-62 (already-applied payload refusal),
the skill's §1 (line emitting "you never append it by hand"). **Cross-repo:** found in `ciu`, filed here
because the verb and the skill are agctl's.

## CTL-161 — the pre-compact and STALE-STATE notes cite a HANDOVER they did not read, and name no path, so a CTX_ROLE-less pane is told main's frozen file is its own (FIXED 2026-12-23)

**State: FIXED on `main` 2026-12-23** — both halves. (a) the notes NAME the file and role
(`7ad17ac41`); (b) a pane with NO carrier is now MARKED as an assumption (CTL-161(c)). Witnesses:
`tests/test-ctx-hooks.sh` (the `pcn`/`stale-old` assertions, the `10d3a` role block, and the
`CTL-161(c)` unconfigured block), RED-first against the old hook and mutation-proven.

**Measured, in production, twice.** Session `5c5f14c4` (a `vbpub-agctl` controller) received at its
pre-compact: `HANDOFF.md was last written at 05:31Z (15391 min before this compaction)`, then
`(15519 min)`. `05:31Z` is `/workspaces/vbpub/.controller-state/HANDOFF.md`, mtime **2026-12-12
05:31:19Z** — MAIN's handover, frozen ten days. This session's own `.controller-state/agctl/HANDOFF.md`
was written `00:10Z`, **two minutes** before. The SAME auditor session then got
`STALE STATE: HANDOFF.md was last written at 05:31Z (16123 min ago)` while cwd'd in `agctl`. Arithmetic
confirms both: main's file → 15392/15520/16123 min.

**Cause.** `resolve_plan_role()` returns `("main","default")` whenever the pane carries no
`CTX_ROLE`/`PI_CTL_NAME`. `run()` then passes that role to `resolve_handoff`, so
`handoff_note()` and `pressure_note()`'s `STALE STATE` block both measure MAIN's file. The number was
*taken seriously* because the note said `HANDOFF.md` and named no path — the wrong file was invisible.

**Fix (this ticket).** Both notes now NAME the exact path they read (and the summariser note also
names the role): `This session's role is \`{role}\` and the HANDOVER IT READ is {path}…` and
`STALE STATE: the handover you would carry is {path}, last written at …`. A wrong role is now a
checkable fact, not a trusted number. The `STALE STATE` fallback branch was removed: `handoff` cannot
be `None` when the block runs (`handoff_age(None)` → `None` → `age` falsy).

**Witness a further fix must satisfy (the carrier half, NOT done here).** The real remedy is that the
pane carries `CTX_ROLE` on every launch path, `ctl compact` included, so the hook never falls back to
main. Assert: a controller launched WITHOUT a carrier cites its OWN `<state>/<role>/HANDOFF.md`, or
refuses naming the missing carrier — never silently main's. Until that lands, the path-naming above
turns a silent misreport into a visible one, which is the safety half.

**Related:** AGC-41 (role-specific handover), CTL-127 (the same carrier gap on the forced-yield plan
path, `6f187a4cc`), `hooks/ctx-hooks.py` (`resolve_plan_role`, `resolve_handoff`, `handoff_note`,
`pressure_note`).

## CTL-163 — a `main` controller has been dead since 2026-11-24, but the tooling still gives the `main` ROLE special persistence and an overseer status no other controller has

**PROGRESS 2026-12-23 (3 of ~7 slices shipped, each ancestor-verified on origin/main):**
- `1c1dcfa32` **plan family**: `plan_path`/`plan_file_for` give EVERY role `<state>/<role>/plan.yaml`;
  a plan-file WRITE is now admitted only for the role's OWN plan (AGC-43 re-armed: the old cross-role
  residual under the state dir was an accident of main's out-of-tree location and is now DENIED).
- `5a939c59a` **handover + role_base**: main's handoff is `<state>/main/HANDOFF.md`; ONE selection
  predicate (`STATE.md`) for every role; `read_main` fallback moved out of the state root.
- `36f0c75de` **decisions** (operator decision 2026-12-23): the root `operator-decisions.md` is
  FROZEN at `<state>/main/DECISIONS-FROZEN-ARCHIVE.md` (measured CONTAMINATED: 152,249 B, 123
  sections, ~14 projects); a NEW main writes its own `<state>/main/DECISIONS.md`. Per-project data
  extracted ADVISORY+byte-exact to `<state>/main/operator-log-extract/` (15 project files + a 51-section
  hand-review file). The contamination SOURCE was the packaged `controller-handover` skill telling every
  controller to append to the shared root log — corrected, installed (`agctl skills install`), and
  `skills check` shows both paths `current`. Hygiene's D1 exception is gone: `decision_roots` asks
  the authority whether a role's read carries a `decision_file` slice instead of naming `main`.

**PROGRESS 2026-12-23 (later same day) - item (a) DONE, and it uncovered a defect I had shipped myself.**
- **`derive_role` said "the state root IS main"** (`("main","state-root")`). That was safe only while
  main's files lived AT the root; step 2 moved them to `<root>/main`. It is not cosmetic:
  `refresh_allowlist` prints the forced-yield line as `ctl compact --state-dir {state}` with NO
  `--role`, and `{state}` is the root for EVERY controller, so `root == main` sent every role's
  compaction to `<root>/main/` -- main's home. **The exact cross-role contamination this ticket
  exists to end, reintroduced by my own slice.** MEASURED: 20 of 96 `test-ctl-compact.py` tests
  failed, and they failed at the step-3 head too, so it was shipped in steps 2/3 and went unnoticed
  because I never ran that file. FIXED: root now resolves to `("", "state-root-has-no-role")`;
  96/96 pass.
- `resolve_plan_role(hook, state)` now takes the two things that make a RECORDED role reachable:
  the hook JSON (which carries `session_id`, and unlike a session NAME a hook CAN read it) and the
  state dir (where the record lives). Absent now returns `("", "default")`, never `"main"`.
- `resolve_handoff` returns **None** for an empty role: `""` must never become
  `<state>//HANDOFF.md`, which realpaths to the STATE ROOT -- the old silent substitution.
- `plan-path` mode REFUSES (exit 2) and names the missing carrier instead of printing a path.
- Two more found in self-review: `read_order` resolved its role WITHOUT the hook while its caller
  resolved WITH it (a disagreement there is how an unconfigured pane reads main's list), now
  threaded; and `plan_path(state,"")` collapses to `<state>/plan.yaml`, so the plan single-writer
  branch would have granted a carrier-less session a write to the FROZEN pre-migration plan.
- Fixtures converted (the FACT kept, the "absent means main" premise removed): `stale_run`,
  `state-ro`, `state-ro2`, `walk.out`, `pcn.out` state `CTX_ROLE=main`. The unconfigured plan write
  is pinned BOTH WAYS: DENIED without a carrier, ALLOWED for a stated `main` (a deliberate contract
  change).
- Mutant-proven: restoring `return "main","default"` turns the new tests RED.

**PROGRESS 2026-12-23 (item (b) DONE, and the carrier path was found broken).**
- **The documented recovery path did not work.** Item (a) shipped a RECORDED-ROLE carrier and
  told controllers to get one by running `ctl-session-dir.sh <role>`. MEASURED: that script
  created directories and wrote NO role record, so a controller who followed the advice exactly
  still resolved NO role at the next compaction. Two halves, both fixed (`989cab296`): it now
  writes `<sessions>/<id>/role`, and its DEFAULT id is `CLAUDE_CODE_SESSION_ID` -- the id the hook
  actually receives in its JSON -- instead of a generated `<role>-<stamp>-<pid>` the hook never
  asks for. A path-shaped role writes no record (a refused record looks like a working one).
  Mutant-proven: both new assertions go RED on the pre-fix script.
- **(b) role enumerations no longer EXCLUDE `main` by name.** `ctx-hooks:derived_project_roles`,
  `ctl-hygiene:controller_roles`, `resume-read:role_names` and `ctl new`'s refusal all keyed on
  the NAME. All four now ask the FILE question (`STATE.md` readable, regular, non-symlink) that
  `project_role` already asked. `role_roots` dropped its `["main"] +` prepend, which was the
  same exception maintained in a second function. `--prime main` is allowed for the same reason:
  `read_prime` prints WHAT EXISTS vs WHAT IS MISSING and never a PRIME or handover's content.
  Witnesses: a `main` WITH `STATE.md` IS enumerated / scanned / creatable, and a `main` WITHOUT
  one is not -- asserted both ways so "unconditional" cannot pass. Mutant-proven in ctx-hooks and
  ctl-hygiene. NO estate behaviour changes today: main's directory has no STATE.md (measured).
- **A third defect, found while reading the suite's one FAIL: `test-ctl-doctor.sh` was ALREADY
  red at HEAD.** Two assertions pinned the pre-migration ROOT `state/HANDOFF.md`; hygiene stopped
  reporting that path when step 2 moved a role's handover beside its `STATE.md`, so the fixture
  was measuring a file no reader opens. Proven by running the test against a clean HEAD tree
  (`git archive HEAD | tar -x`), not assumed: it fails there too. Fixed to the ROLE's path
  (`state/main/{STATE,HANDOFF}.md`) and re-asserted. This is the same class as item (e) -- an
  assertion that outlived the layout it described -- and it means the suite9 "69 PASS / 1 FAIL"
  I reported had ALREADY lost a case, not merely tripped on contention.
- **(c) SCOPED, and it is NOT a one-line array swap.** Measured the two lineups: topic-only
  slices are `state`, `headings`, `successor`, `decision_file`; main-only are `decisions` (the
  frozen-archive tail) and `git` (git log + worktree count). So unifying means main GAINS a STATE
  slice, section 1-3 headings, a successor-handover read and a real `DECISIONS.md` slice, and
  LOSES the git log and the frozen-archive tail -- unless those are re-expressed, which is the
  actual work. Budget check: main's seven caps sum to 16,700 B against `RESUME_READ_TOTAL` 28,000
  (it under-runs, so nothing is scaled today and there IS room), but the unified shape must sum
  to <= ~28,500 and `test-resume-read.sh` PINS the ceiling (`TOTAL <= 28500`, Bash inline limit).
  A `read_main` that keeps its git/frozen slices ADDS them to a shape that already nearly fills
  the budget, so the caps would scale -- a visible change to every main read. Whoever takes this
  must decide, as a DESIGN choice, which slices a `main` prints; it is not a mechanical edit.
  The D1 payoff the ticket promises (hygiene starts measuring `main`'s own DECISIONS.md) follows
  automatically once main's lineup carries `decision_file` -- `decision_roots` already asks the
  authority rather than naming `main`.
- **Still open:** (c) `slice_lineup`/`read_main` unification, (d) the overseer prose and ~40
  sites, (e) the preserve-first migration of the root `HANDOFF.md` (248 KB) and `plan.yaml`.

**STILL OPEN (original list, item (a) now DONE per PROGRESS above):** (a) `resolve_plan_role` must stop defaulting a carrier-less session to `main` (A3,
CTL-161's carrier half; the recorded-role carrier lands with it); (b) role enumerations that EXCLUDE
`main` (`ctx-hooks:derived_project_roles`, `ctl-hygiene:controller_roles`, `resume-read:role_names`,
`ctl-new`'s `main` refusal); (c) `slice_lineup` still gives main the old MAIN_SLICES set and `read_main`
is still a distinct read shape — unify them, which ALSO makes D1 measure main's own DECISIONS with no
further edit; (d) the overseer prose (`ROLE_RULE`, `read_order`) and the ~40 prose sites (BRIEF-TEMPLATE,
AGENTS.md, DESIGN-GUIDE, CONSUMERs, CONTROLLER-PRIMER); (e) the root `HANDOFF.md` (248 KB) and
`plan.yaml` (85 KB) are still in place — migrate PRESERVE-FIRST; **DO NOT delete `PROGRAM-2026-11-24/`**
(wired for EVERY role via `.env.controller:384`).

**State: OPEN.** Raised by operator 2026-12-23: *"a `main` could exist, but it would be a controller
like every other, just having different tasks. no special deviating persistence,… from how other
controllers work."* Inventory + evidence: `.controller-state/agctl/reports/MAIN-ROLE-STALE-REFERENCES-2026-12-23.md`.

**Liveness, measured.** Sessions `2bd3b531` and `a94bc0e7` are the only ones ever titled
`vbpub-main-controller`; **both last wrote 2026-11-24** (29 days dead). No live `main` in the peer set.
`.controller-state/` has **12 derived project roles with a `STATE.md`** and **no `main/STATE.md`**.
So `main` persists via an OLD layout the per-role migration superseded but never removed.

**Special PERSISTENCE (the operator's target), all in `hooks/ctx-hooks.py` + `resume-read.sh`:**
- `plan_path()` `:510` — main's plan is `<state>/../plan.yaml` (repo-root `plan.yaml`, 85 KB,
  untracked); every project role's is `<state>/<role>/plan.yaml`.
- `resolve_handoff()` `:589` — main's handoff is `<state>/HANDOFF.md` (root, 248 KB, frozen
  2026-12-12); every project role's is `<state>/<role>/HANDOFF.md`.
- `resolve_plan_role()` `:536` — **an unconfigured session IS `main`** (`return "main","default"`).
  This is the root of CTL-161: a carrier-less project controller was handed main's frozen handoff.
- `derived_project_roles()` `:1392` — excludes `"main"` from the role enumeration.
- `resume-read.sh` `read_main()` `:455-470`, `role_names()` `:587`, `--prime` refusal `:655`, the
  main-is-coordinator read shape and its 16,700 B budget `:84-119`.
- `ctl-hygiene.sh:365-370` — main's decisions read prints root `operator-decisions.md` instead of a
  `<role>/DECISIONS.md`.

**Special DUTY (overseer text):** `ROLE_RULE` `:353-361` tells EVERY session "Your main controller is
{main} (SendMessage)" and prints a "MAIN CONTROLLER" slice list — a boss that no longer exists;
`read_order()` `:1461` prints "HANDOVER LIST OF THE MAIN CONTROLLER". Merge coordination itself is
NOT a special mechanism (every role merges `--no-ff` under a lane); it was a DUTY in main's PRIME.

**Stale on-disk artifacts:** root `.controller-state/HANDOFF.md` (2026-12-12), root `plan.yaml`
(2026-12-13, untracked), root `operator-decisions.md` (2026-12-18), `PROGRAM-2026-11-24/`
(PRIME-main-controller.md, PROGRAM.md, PLAN-*.md), an empty `.controller-state/main/` (only
accept19g/briefs/logs/reports, no STATE.md, no HANDOFF.md).

**Fix shape (NOT a string delete — plan_path/resolve_handoff are the ONE derivation shared by the
reader and the forced-yield allow-list, so read+write must move together):**
1. Give `main` the SAME persistence contract as any role: `<state>/main/plan.yaml` +
   `<state>/main/HANDOFF.md` + `<state>/main/STATE.md`. Drop the `role=="main"` branches in
   `plan_path`/`resolve_handoff`/`derived_project_roles`.
2. `resolve_plan_role()` must NOT fall back to `main`; a missing carrier should resolve to an
   explicit "unconfigured" (or refuse in the state-changing paths), so no unconfigured session is
   handed another role's material. (This also closes CTL-161's carrier half.)
3. Re-point `read_main` to the uniform `<state>/main/` slices; retire or relocate `PROGRAM-*/` and
   `operator-decisions.md` (decide: main's, or estate-wide reference?) — operator's call.
4. Migrate the on-disk files; do NOT delete the 248 KB root HANDOFF until its content is preserved
   (prune by DURABLE HOME, not by byte count).
5. Change the overseer text (B-category) to name `main` as "a controller that owns merge
   coordination", not an authority every session messages.

**Witness a fix must satisfy.** (a) `plan_path(main)` == `<state>/main/plan.yaml` and
`resolve_handoff(main)` == `<state>/main/HANDOFF.md`, identical in SHAPE to any project role — one
test drives both a project role and `main` and asserts the same derivation. (b) A carrier-less session
resolves to "unconfigured", NOT `main`, and the pre-compact note cites no other role's file (this is
CTL-161's witness, asserted with `main` as the specific failure). (c) No root `HANDOFF.md`/`plan.yaml`
is read once the migration lands; the archived copies are named. (d) The `ROLE_RULE` text no longer
instructs a session to message "your main controller" when no `main/STATE.md` exists.

**Cross-repo:** the agctl-facing half is **AGC-87**; this ticket owns `scripts/controller/**`.

## CTL-173 — `ctl handoff --block-file` refused a role with NO `HANDOFF.md`, and no verb could create the first one (FIXED 2026-12-23)

**Found by the `core` migration agent, against the brief it was given.** The migration brief
(`docs/design/controller-instrumentation/MIGRATION-AGENT-BRIEF.md:31`) instructs the agent to deliver
its finding with `ctl handoff --block-file`, and the work order notes "`core` has NO HANDOFF.md yet —
`ctl handoff` will create it; that is expected and wanted". **It does not.**

**Measured 2026-12-23** on `origin/main` = `a966219fe`, `NYXLOOM 0.13.1.dev7954`:

```
$ ctl handoff --handoff .controller-state/core/HANDOFF.md --block-file /tmp/core-migration-block.md
ctl handoff: the handoff file does not exist: .controller-state/core/HANDOFF.md   # exit 2
```

`ctl-handoff.py:138-139` refuses on `not handoff.is_file()` before doing anything else. The one
function that COULD create the file, `ctl-compact.prepend_handover_block` (`ctl-compact.py:894-920`),
already tolerates a missing file (`except FileNotFoundError: current = ""`) and would append the block
after an empty preamble — **but `ctl compact` needs a live `--pane`**, so a migration agent (which has
no pane) cannot reach it, and `ctl handoff` is the only verb that does not.

**Consequence for the migration itself, three roles wide.** The inventory lists `core`, `edge` and
`hostobs` with `HANDOFF` = `-`. For those roles the permitted verb is unusable and the block was
recorded instead at `.controller-state/core/MIGRATION-HANDOVER-BLOCK-core-20261223.md` (3968 B, under
the 4000 B block cap; it starts `## RESUME HERE #1` and is ready to prepend verbatim). The successor
must run `ctl handoff --handoff .controller-state/core/HANDOFF.md --block-file <that file>` once the
verb works, or the operator must authorise a first-file creation.

**Proposed minimal solution.** Widen the refusal to the ONE case where an empty file is correct: when
`--block-file` carries `## RESUME HERE #1` and the target is absent, create it (through
`write_atomic`) holding exactly that block, and report `created: true` in the receipt. A `--check` on
an absent file keeps refusing (there is no sequence to report). Do NOT make this a general "create on
prepend" rule: `prepend_handover_block`'s missing-file tolerance exists for `ctl compact`, and a
number > 1 onto nothing must stay a refusal.

**Witness.** A fixture role dir with no `HANDOFF.md`: `--block-file` of a `#1` block exits 0 and the
file holds that block verbatim; the same block numbered `#2` is refused naming the absence; `--check`
on the absent path is refused. A second case pins the migration shape: the created file then takes a
`#2` block with `--check` reporting `[1, 2]` contiguous.

**FIXED 2026-12-23 (this session).** The minimal solution above was implemented exactly as proposed:
creation ONLY for `#1` onto an absent file, `--check` on absent still refuses, a number > 1 onto
nothing still refuses, and a symlinked path is refused. Receipt gains `created: true`. Two witnesses
added to `test-ctl-handoff.py`, both PROVEN to fail against a `if False:` mutant of the guard.

## CTL-174 — `ctl prime` FUSED every owned path onto one line, rendering one broken path per role (FIXED 2026-12-23)

**Found by the `edge` migration agent, against the prime I had rendered an hour earlier.** `edge`'s
rendered prime held:

```
- `tls-edge/`- `.controller-state/edge/` <!-- your own state; git-ignored -->
```

That is **one line, two paths, no separator** — to any reader it is the single (nonexistent) path
`` `tls-edge/`- `.controller-state/edge/` ``. It was not only edge: **9 of the 12 primes I rendered at
21:41Z** were fused (`assay`, `ciu`, `core`, `edge`, `harness-audit`, `hostobs`, `platform`, `truenas`,
`wp-aio`). Every role with an `--owns` list was damaged, and the damage was invisible to the witness
I had just written for CTL-171.

**Cause — mine, in the CTL-171 correction.** `render()` did `text.replace("{{OWNED_PATHS}}\n", stated)`
where `stated = "\n".join(...)`: the marker **consumed the template's newline** and the substituted
string supplied none, so the caller's last line was glued to the next template line. This is the same
class as CTL-171 (a substitution that names a string the template does not contain in the shape it
assumes), which is why the CTL-171 witness could not see it: it counted OCCURRENCES, and a fused line
still contains the string once.

**Fix.** The marker names no newline; each stated line carries its own. `stated = "".join(f"- `{path}`\n")`,
`marker = "{{OWNED_PATHS}}"`.

**Witness.** `test-ctl-prime.sh` case 9 now asserts STRUCTURE, not a count: the block must not contain
`` `guess/`- ` `` and the state line must match a whole-line `grep -qxF`. PROVEN: restoring the fused
form exits 1 with `FAIL: the state line is not on its own line after the owned paths`.

**Repair.** The 9 damaged primes were re-rendered with each role's ORIGINAL `--owns` list (recovered
from the session record) and verified: 0 fused lines, every owned path on its own line, the state line
alone.

## CTL-171 — `ctl prime` SHIPS a guessed path: it always renders `docs/design/<role>/`, and for seven of thirteen roles that directory does not exist (FIXED 2026-12-23)

**Found while rendering the eight primes the migration needed — in my own output.** `ctl prime
core --owns 'cmru/' …` rendered a `Where you act` block that included ``- `docs/design/core/` ``
with the comment *"design docs, investigations, DECISION-*.md"*. `docs/design/core/` **does not
exist**. Measured across the roles I rendered: **core, edge, platform, assay, ciu, truenas, wp-aio
and harness-audit all rendered it, and in every one the directory is absent.**

**Cause.** The renderer only substitutes the `- \`{{PROJECT}}/\`` line from `--owns`; the template's
own `- \`docs/design/{{PROJECT}}/\`` line survives the `{{PROJECT}}` substitution and is emitted
regardless. So the verb's help — *"never invents paths: state them with --owns"* — is false for
exactly the line a successor would act on, and it hands that successor a write path it cannot use.
This is CTL-163's class (a plausible-looking artefact that misdirects) arriving through the verb
built to prevent it.

**Fix.** `render()` drops the template's `docs/design/{{PROJECT}}/` line unless the caller itself
stated that path in `--owns`. A path a role owns must be MEASURED, not templated.

**Witness.** `test-ctl-prime.sh` case 9 asserts BOTH arms: unstated ⇒ the guessed path is absent,
stated ⇒ it is preserved. Proven to fail without the fix (`FAIL: ctl prime INVENTED an owned path
the caller never stated`) and pass with it.

**Follow-up, not done here.** The same template always emits `.controller-state/{{PROJECT}}/` with
the note *"your own state; git-ignored"* — that one is correct for every role, so it is left alone.

## CTL-168 — starting a controller required knowing the kit: the SessionStart hook printed raw script commands and a 13-role list, and nothing derived which role a new session was (PREPARED 2026-12-23)

**The operator's bar (verbatim, 2026-12-23):** *"usually a operator would just start a harness of
his choice and start typing - the agctl/controller scripts skill should be used to do anything
needed / derived dynamically. the user should not need to know how to call scripts, all in the
skill. ideally the agent would even ask the user missing information. if there is previous state on
a role, the new session would resume from its files. or new directory and state files are created."*

**Measured, before this ticket.** A fresh pane was greeted by `ROLE_RULE` (`ctx-hooks.py:350`) with
a paragraph about a MAIN CONTROLLER, a SUB-CONTROLLER, the exact `resume-read.sh <topic>` call, the
state-directory layout and a comma-separated list of **13 derived role names**, then either
`HANDOVER FOR YOUR ROLE` or the CTL-163 fallback that told a role-less pane to run
`ctl-session-dir.sh <role>`. Every element presupposed an operator who already knew the kit. The
one verb that could CREATE a role (`ctl new`) refused without `--account` and printed a launch line
rather than doing anything; `ctl prime` rendered only a prime.

**What shipped (this ticket).**
- **`ctl session`** (`scripts/controller/ctl-session.py`, dispatcher arm + help in `ctl`) — the
  derive-and-ask engine. Resolves the role from the estate in one call: `--role`, `CTX_ROLE`,
  `PI_CTL_NAME`, `--session-name`, then the RECORDED role at `<sessions>/<id>/role`. It prints the
  geometry the READER will actually use (registered session dir vs role dir for STATE/HANDOFF/
  DECISIONS, `<role>/plan.yaml` always, own vs stale shared PRIME), and it writes **nothing**
  without `--apply`. `--apply` creates a new role's STATE from the shipped skeleton, renders its
  generic prime via `ctl prime`, and records the role for this session id — idempotent, and a
  record naming a DIFFERENT role is REFUSED unless `--replace-record` (moving a live controller's
  persistence is not a silent tool action). A session with no carrier is `UNCONFIGURED` and lists
  candidates; it NEVER guesses, which is CTL-163's whole defect class.
- **`controller-onboarding` skill** (`agctl/src/agctl/skills/controller-onboarding/SKILL.md`,
  installed to both skill roots, `agctl skills check` = `current`) — what a session does with that
  answer: derive, then resume from existing files (`resume-read.sh <role>`), or create a new
  role (`--apply`), or ASK the operator. It is ONBOARDING only and says so: it does not migrate
  legacy state.
- **The migration kit** (separate phase, per the operator's correction: *"the skill applies to the
new layout, it should not handle the migration itself ... the migration should be done before via
agents"*): `scripts/controller/migration-inventory.sh` GENERATES a measured per-role inventory
(`docs/design/controller-instrumentation/MIGRATION-INVENTORY-2026-12-23.md`), and
`MIGRATION-KIT-2026-12-23.md` + `MIGRATION-AGENT-BRIEF.md` define the ONE-role-per-agent contract.
  PREPARED, NOT RUN. `rollback` is LIVE and is never touched.

**Also fixed here (found by the estate's own guard).** `4aeda6050` shipped `test-ctl-prime.sh` but
never registered it in `run-suite.sh`, and `test-suite-coverage.sh` caught it on the next run:
**114 PASS / 2 FAIL**, both the orphan-test witness. That is the same class the suite has caught
five times before (a test on disk that no lane runs). Wired in, and the SC2016 findings against the
test's `grep -F` literals got a narrowed, reasoned `shellcheck disable` rather than an escaping
change that would have searched for a string the file does not contain.

**Witness.** `scripts/controller/tests/test-ctl-session.sh`, 16 cases, every one on a THROWAWAY
state root (a test that writes a live controller directory is how a green run damages real state):
UNCONFIGURED lists and never picks; the registered-session-dir base and the role-dir control case;
plan always from the role dir; stale-shared vs own prime; `--apply` creates and is idempotent; a
differing record is refused and `--replace-record` stated deliberately; no `--apply` writes nothing;
the recorded carrier resolves with NO env; `CTX_ROLE` beats the record.

**Still open (deliberate).** `ROLE_RULE` in `ctx-hooks.py` still prints the script-call paragraph and
the 13-role list — it is the SessionStart text a hook can produce with no LLM in the loop, so it can
POINT at the skill but cannot itself ask the operator. Changing it to "use the controller-onboarding
skill" is a follow-up that must keep the CTL-163 witnesses (an unconfigured pane is never shown
main's list) green.

**Cross-repo:** the skill is packaged in agctl (`agctl/src/agctl/skills/`); the engine is
`scripts/controller/**`.

## CTL-169 — the SessionStart hook and `resume-read.sh` answered DIFFERENTLY about which handover block is newest: the hook announced the OLDEST to a newest-first handover (FIXED 2026-12-23)

**Found while verifying CTL-168's SessionStart text — it was visible in this very session's own
greeting.** The hook printed `Newest handover: … ## RESUME HERE #2 — 2026-12-23T11:4xZ` while
`.controller-state/harness-audit/HANDOFF.md` holds **#10** newest-first and `resume-read.sh
harness-audit` served #10. A successor following the hook's read order starts from the OLDEST
handover it has — in this estate, a morning block instead of the current one.

**Cause.** `ctx-hooks.py:read_order` selected `heads[-1]`: the LAST `## RESUME HERE #N` in the
window, which is the newest only in a handover that APPENDS. `resume-read.sh:resume_block` selects
the HIGHEST `#N` and says why in its own comment — *"a handover that lists newest-first is as
legitimate as one that appends, and '#N is newest' is the block's own claim"*. The verb that the
nudge and forced-yield path both call now takes the same answer.

**Why no test caught it.** Every `test-ctx-hooks.sh` fixture APPENDED (`#1` then `#2`), so append and
prepend are indistinguishable to them; the existing assertion `contains 'RESUME HERE #2'` was
therefore satisfied by the bug. Added a NEWEST-FIRST fixture.

**Fix.** `read_order` parses each heading's number (`RESUME_BLOCK_RE`) and takes `max(...)`, falling
back to the old `heads[-1]` behaviour only when no heading carries a number. Mutant-proven: the HEAD
hook on a prepended fixture selects `#1`/`PREPEND-OLDEST-MARKER`; the fixed hook selects
`#9`/`PREPEND-NEWEST-MARKER`, and `resume-read.sh` serves the newest on the same file.

**Witness note (a defect found in my own first attempt).** The reader-agreement check first pointed
at `$ROOT/scripts/controller/resume-read.sh`, and the fixture `$ROOT` is a bare temp dir with no
`scripts/`, so the check could never have run — a vacuous assertion that would have "passed" as a
`grep -c 0` guard. It now names the REAL repository reader and asserts its presence first.

## CTL-164 — `ctl compact` and `ctl persistence` read DIFFERENT DECISIONS files for a topic invoked with a session dir (root-literal vs `base/`), so the same receipt reports two decision surfaces (FIXED 2026-12-23)

**State: FIXED 2026-12-23** (commit in this series; the measurement below is what the fix was
written against). Found 2026-12-23 during the `main`-role audit (CTL-163). This is a **correctness
defect for any NON-main role**, not merely a main special-case — the "main lives at the root" fault
line leaking into a verb that otherwise resolves topics.

**Measured.**
- `ctl-compact.py:1499` — `decisions_path = state_dir / "DECISIONS.md"` (a ROOT-LITERAL), and
  `:841-859` `decision_dispositions(state_dir, ...)` likewise `state_dir / "DECISIONS.md"`.
- `ctl-persistence.py:461` — reads `base / "DECISIONS.md"`, where `base` is the resolved role base
  (`role_base`).
For `main` both are the root file (correct — main IS the root). For a TOPIC invoked with a session
dir, `is_competent` resolves `base = <state>/<role>` but `ctl compact` still reads the ROOT
`DECISIONS.md`, while `ctl persistence` reads the topic's. **The same compact receipt then reports a
decision surface it never touched, and can mis-budget or mis-dispose a topic's decisions.**

**Fix shape.** One derivation, one spelling: both verbs must read `base / "DECISIONS.md"` (the resolved
role base), exactly as `ctl-persistence.py:461` already does. Do not special-case `main` to keep the
root literal — once CTL-163 puts main's files at `<state>/main/`, `base` IS `<state>/main`.

**Witness a fix must satisfy.** (a) A fixture with a root `DECISIONS.md` and a `<topic>/DECISIONS.md`
of different sizes: `ctl compact --state-dir <state>/<topic>` reports the TOPIC file's size, and
`ctl persistence` on the same base agrees to the byte. (b) For `main` (base = root) both still read the
root file. (c) A test asserts `ctl_compact` and `ctl_persistence` import ONE function for the path (so
they cannot drift again). Positive control today: they disagree for a topic session dir.

**Related:** CTL-163 (the `main`↔root equivalence this leaks from), CTL-137 (the cap a verb REPORTS vs
a reader USES — same "two readings of one number" family), `ctl-compact.py` `fit_caps`/`effective_cap`
(the arithmetic `resume-read.sh:53` mirrors).

**ADDENDUM (2026-12-23, after the exhaustive inventory — read before acting).** Two measured facts a
successor must not get wrong, both in the report's Appendix/A: (1) **`PROGRAM-2026-11-24/` is WIRED
IN for EVERY role**, not a main-only artifact — `.env.controller:384` `RESUME_READ_PROGRAM`, read by
`read_topic`/`read_main`; do NOT delete it as "main debris" (its content is stale, its WIRING is live).
(2) **a main SESSION is registered** in `sessions/index.tsv` → `sessions/01a264ab…/HANDOFF.md` (2026-12-12
copy), which `read_main()` prefers over the root — so "main's handoff" today is a stale session copy.
The full site inventory is **~35 sites across 13 files** (report Appendices) including `ctl-compact.py`,
`ctl-hygiene.sh`, `ctl-persistence.py`, `ctl-new.py`, `pi-ctl-send.sh`, `pi-ctl/core.mjs`,
`agctl/{estate,sources}.py` — the `main`→`<role>` change touches many verbs, so **enumerate, do not
find-and-replace**, and land it behind a witness that drives BOTH a project role and `main` through
the same derivation. A concrete NON-main bug this fault line already produced is **CTL-164**
(`ctl compact` vs `ctl persistence` DECISIONS path). Also fold in the misplaced root
`HANDOFF-a-truenas.md` (a project controller's file at the state root).

**ADDENDUM 2 (2026-12-23) — the DOCS/PROSE sweep, and the duty sites that are this ticket's.** Beyond
the code, the special main is TAUGHT in prose (report Appendix C, ~40 sites). The ones in THIS
ticket's tree that instruct sessions to obtain authority from a dead role:
- `BRIEF-TEMPLATE.md:458-461` "a VM guest, which needs a lease from the main controller"; `:466-467,478-479`
  "one final review before its hand-over to the main controller"; `:483-487` "tell main in one line …
  at most 2 main-wide; ask main first; Opus still needs main's GO".
- `dev:485,490,498` + `docs/DEV.md:38` "ask the main controller for a push grant"; `AGENTS.md:197,1214,1224,1230`.
**Read this as DUTY ≠ PERSISTENCE** (operator: a `main` may exist "just having different TASKS"): these
duties may remain main's TASKS, but must not be worded as authority a NON-existent session grants.
Re-point to the operator, or to whichever controller currently holds merge coordination, or state them
as duties of the role that holds them. The skill + primer half is AGC-87 (they are agctl-shipped).
Also: `DESIGN-GUIDE.md:75-77`, `CONSUMERS.md:42,52-53`, `README.md:148-150` document main's plan
location + the `ctl new main` refusal as the RULE — they change WITH the CTL-163 code, not before.

**THE FIX (2026-12-23).** `ctl compact` now resolves its write base through **`role_base()`** — the
same function `ctl persistence` and `ctl-hygiene.sh` already read — via a one-line name, `compact_write_base`,
so the write side and the read side cannot drift again. The receipt gained `write_base`,
`write_base_source` and `caller_state_dir` so a caller SEES the resolution instead of inferring it.

**The defect was WIDER than the ticket's DECISIONS half, and that is the finding.** The same
root-literal put EVERY element somewhere the successor never reads, not just the decision file:
`resolve_write_targets(state_dir, …)` resolved `HANDOFF.md`/`STATE.md`/the prompt against
`--state-dir` while `resume-read.sh` (`read_topic`/`read_main`) prints the registered SESSION
directory's files. Measured on this estate 2026-12-23:

| role | role-dir STATE | session STATE | who writes the live one |
|---|---|---|---|
| cmru | 144,558 B (2026-12-10) | 7,836 B (2026-12-22) | session |
| rollback | 46,895 B (2026-12-10) | 12,056 B (2026-12-23 10:48) | session |
| assay | 10,664 B | 11,155 B | session |

So a `ctl compact --state-dir .controller-state/<role>` persisted a handover into a FROZEN legacy
copy while the successor opened the session file — the exact "the summary must carry it" failure the
pre-compact note exists to prevent. **`--state-dir` still names the STATE (the root); the role's FILES
are the reader's** — and a caller who names the SESSION DIRECTORY itself keeps its choice
(`role_base`'s `state-dir` answer is honoured rather than re-derived).

**Witnesses (3, RED first, mutation-proven).** `test_the_write_base_is_the_readers_and_the_receipt_NAMES_it`
drives the WHOLE verb through `--spec` and asserts every element landed in the session dir, the caller
dir gained nothing, and the receipt names both halves; `test_a_role_dir_with_no_session_row_is_unchanged`
pins the INERT case (agctl/ciu have no index row) so the migration cannot move every role's write
targets; `test_compact_and_persistence_resolve_the_same_base_through_ONE_function` pins the
no-drift contract. Reverting `resolve_write_targets`/`claimed` to `state_dir` turns the first RED.

**Related:** CTL-163 (the `main`↔root equivalence this leaks from), CTL-137, AGC-71/T4 (the same
"two tools name one role's files" family this closes for the WRITE side).

## CTL-165 — `ctl compact`'s resume-prompt file check resolves every path against the CALLER's cwd, so a correct commit-relative path is refused from a subdirectory

**State: FIXED 2026-12-23.** Found 2026-12-23 while compacting this audit session (the refusal cost
one wasted run). `ctl-compact.py:1155` built
`missing = [ref for ref in referenced if not Path(ref).exists()]`
and `:1146` admitted in its own comment that a relative path is "tested from whichever cwd the caller
had". The helper (`ctl-compact.py:745`) already had a test that chdirs to make a relative path pass —
i.e. the suite KNOWS the check is cwd-sensitive and pins the cwd rather than the fact.

**THE FIX (2026-12-23, `447346b07`).** `referenced_path_bases(state_dir)` returns `(label, dir)`
pairs derived from the STATE DIR, never from `os.getcwd()`: the path as given (absolute/`~/`) first,
then the repository root owning the state root (nearest ancestor with `.git`), then the state root's
parent when the state is not in a repo. `check_texts` tries each reference against those bases and a
refusal now NAMES every base it tried. The production call site derives the bases from the
`state_dir` the caller named, so two cwds give one answer.

Witnesses: on the real tree, from `scripts/controller/`, the two-path prompt is ACCEPTED with bases
and REFUSED without (naming both real paths); three new tests plus the converted `chdir` test are
mutant-proven (removing the base lookup or the refusal turns them RED); 96/96 in
`test-ctl-compact.py`. The `chdir` test was rewritten to drive the production contract instead of
pinning the cwd.

**Measured.** The same `--spec` payload was REFUSED when `ctl compact` was run from
`scripts/controller/` — `the resume prompt names files that do not exist:
docs/design/agctl/…, scripts/controller/…, agctl/…` — and ACCEPTED from the repository root, with
every path identical and correct. The paths are commit-relative, which is the form every handover
and every brief in this estate uses; running a verb from the subdirectory that owns it is normal.

**Why it matters.** The verb fires at the LAST safety valve before a hard context limit, in the
session least able to explore. A refusal that says "these files do not exist" while they DO exist
sends the caller hunting for a missing file it must create — and the observed outcome is a
hand-written handover with no `ctl compact` and no helper launched, which is the failure the note
exists to prevent.

**Fix shape.** Resolve each referenced path against a NAMED base, in this order: the path as given
(absolute, `~/`), then the repository root (`git rev-parse --show-toplevel`, or the state dir's
parent when the state is under a repo), and only then refuse — naming which bases were tried. The
refusal must never claim a file "does not exist" without saying FROM WHERE it looked.

**Witness.** Drive `check_texts` from two cwds with the same commit-relative prompt: the repo root
and a subdirectory. Both must accept it; and a genuinely absent path must still refuse with the
bases named. Positive control today: the subdirectory refuses a prompt whose files all exist.

**Related:** CTL-164 (same call, same class: a path resolved from the wrong base), CTL-154 (the
resume prompt delivered as one paste), AGC-46/AGC-37 (the `--spec` one-call form).

**ADDENDUM (2026-12-23) — the "carrier half" is NOT an export-on-launch-path fix; MEASURED, the launch path does not exist.**
CTL-127 already shipped the export: `ctl new` prints `CTX_ROLE=<project>` and `claude-window.sh` forwards it into the pane (`pane_env`, `:147-154`). Measuring the LIVE estate, **7 of 7 Claude panes carry NO `CTX_ROLE`, NO `CTX_STATE_DIR`, NO `RESUME_READ_STATE`, and an EMPTY `pane_start_command`** — they were all started by hand, not through either launcher:

| pane | carrier | state vars | start command |
|---|---|---|---|
| %3, %53, %60, %63, %66, %68, %69 | NONE | 0 | empty |

So "export CTX_ROLE on every launch path" cannot fix this: there IS no launch path to export on for these sessions. What exists instead is `ROLE_RULE` (`ctx-hooks.py:351`), which TELLS the model "Find your role from your session name (`/rename`, `--name`)" — a MODEL action with no programmatic carrier behind it. A hook cannot read the Claude session name from its input.

**The fix that would actually work**, in preference order:
1. **A durable per-session role declaration.** `ctl compact` already accepts `--role`, and it is the verb every controller runs at a compaction boundary; let it PERSIST the role (a `role` file in the session dir, or a row in `sessions/index.tsv`) and have `resolve_plan_role()` read that as a final carrier after the two env vars. That survives across compactions — which is exactly the moment the wrong file is quoted — and needs no relaunch.
2. Until (1): `ctl compact --role <role>` documented as the CORRECTNESS lever for a hand-started pane, since it overrides the derived geometry at one site today.

**Not this ticket's fix:** widening `resolve_plan_role`'s env fallbacks. There is no third env var to read; the value was never set.

## CTL-166 — the `r1-vm-real-commit` remote lane FAILS on `main` for commits that never touch `debian-install-v2`, so a green CTL-163 series shows 20+ FAILs beside it

**State: MOVED to the owning project 2026-12-23 as `debian-rollback/DR-197`**, on operator
instruction ("sounds like a lane that belongs to another project? if so, move it to the owning
project's backlog"). The lane is declared in `scripts/debian-install-v2/run-gate.toml`
`[lanes.r1-vm-real-commit]`, i.e. this project's tree, so its regressions belong there — not in the
controller-instrumentation backlog, where 20 red records read as red against a controller series
that could not have caused them. This entry is KEPT as the MEASUREMENT of record (the zero-diff
check is controller-side evidence a DIV2 reader would not otherwise see); the live ticket, with
the "what is NOT known" and the first-diagnostic step, is DR-197. Original filing note follows.
**Filed 2026-12-23 by the harness-audit controller (CTL-163) so the observation stopped living only
in an untracked STATE.md.**

**What is measured.** Between 2026-12-23T12:24Z and 14:00Z the `r1-vm-real-commit` remote lane on
v1001 recorded **20 FAILs and 8 CANCELLED** against a long list of `main` heads, including
`5a939c59a` and `1a2b37f2f` — the first of which is CTL-163 step 2, a controller-only commit. Every
FAIL is in the same place:

`debian_install_v2/tests/test_data_area_vm.py::test_real_*_data_area_on_loop_disk`

failing at `systemctl enable --now vbpub-swap-activate.service` inside `_configure_swap_activation`.

**Why it is filed here rather than attributed to those commits.** `git show --name-only` on the
failing heads shows **ZERO** `debian-install-v2` lines changed (counted for `5a939c59a` and for
`1a2b37f2f`). The lane judges `scripts/debian-install-v2/`, i.e. the rollback/DIV2 domain, so its
verdict says nothing about a diff that never enters that tree. Reading it as "the commit broke the
lane" is the mistake this ticket exists to prevent: the failure is present on commits this session
did not author, and on heads far apart.

**What is NOT known.** Whether the failure is a genuine regression in the swap-activation path, a
stale host state on v1001 (the service from an earlier install), or a fixture problem — this session
did not investigate it, and must not claim otherwise. Note `debian-install-v2-swap-boot-activation-fix`
records a BOOT PROOF PASSED 2026-12-15 (all 4 swaps ACTIVE, installer-produced), so the last known
good state is proven, not assumed.

**Owner:** the rollback/DIV2 controller, not this audit. This session's contribution is the
MEASUREMENT and the zero-diff check, so the next reader can tell lane noise from a real break.

**Related:** CTL-163 (the series whose heads show the FAILs), the memory entry on a lane judging the
project dir it names rather than the tree a diff touched.


**WHY (1) IS CTL-163's, NOT THIS TICKET'S.** A `<session>/role` declaration has to be READ by
`resolve_plan_role()`, i.e. inside the hook's role derivation — and CTL-163 replaces the `main`
fallback in exactly that function (an unconfigured pane must stop silently BE main, and `main`'s
own files move to `<state>/main/`). Building the recorder against today's derivation would have to
be rewritten by the refactor one day later. So CTL-161 closes with DETECTION (the marked note,
`6620a97f3`); the recorder lands WITH CTL-163's derivation change, and the acceptance witness is
already named there: a session with a recorded role must resolve to it even when both env carriers
are absent.

---
## CTL-199 — pi cannot DERIVE a role; parity holds one way only (claude->pi is broken)
**status:** FIXED `3f45be02c` · **sev:** major · **area:** harness parity · **filed:** 2026-12-25 (harness-audit)

**FIXED 2026-12-25** — `createController` now derives the role through the SAME chain claude's
`resolve_plan_role` uses (CTX_ROLE -> PI_CTL_NAME (vbpub- stripped) -> recorded
`<state>/sessions/<id>/role` -> refuse), so a claude-started id resumes on pi identically. Witness
`test-core` (48/0): pi starts with `PI_CTL_NAME=''` + only a recorded role and derives it; CTX_ROLE
beats the record; no carrier throws; the arm was PROVEN to go red (47/1) when the recorded-role
branch is neutered. Parity now holds BOTH ways for role DERIVATION.

**Measured.** `scripts/controller/pi-ctl/core.mjs:364`:
`const name = requireName(overrides.name ?? env.PI_CTL_NAME, "PI_CTL_NAME")` — **throws** when
`PI_CTL_NAME` is absent. `core.mjs` never reads `CTX_ROLE` and never reads
`<state>/sessions/<CTL_SESSION_ID>/role`.

**Failing state.** A pi session started with no `PI_CTL_NAME` — the exact shape claude handles
through `resolve_plan_role`'s chain (`CTX_ROLE` -> `PI_CTL_NAME` -> recorded `<session>/role` ->
unconfigured) — **cannot start at all**. Parity part 5 (`165adbb67`) lets pi WRITE the carrier claude
reads; it does not let pi DERIVE from one. The goal's FIRST clause is "role derivation given
identically both directions"; it holds pi->claude and NOT claude->pi. No test pins pi's derivation
(test-core pins only that pi writes the file).

**Fix.** Read `CTX_ROLE` then `<state>/sessions/<CTL_SESSION_ID>/role` before requiring
`PI_CTL_NAME`, mirroring `resolve_plan_role`. Witness: a test-core arm that starts pi with ONLY a
recorded role and asserts it derives the same role claude would, and throws only when NO carrier
exists.

**Related:** CTL-163 (the carrier), parity part 5 (`165adbb67`).

---
## CTL-200 — the handover resolved through THREE gates; now ONE (role-keyed) -- FIXED, harness switch loses nothing
**status:** FIXED IN TWO PARTS (resolvers `694f8ad3e`; reader `bd6fb9149`, CTL-205) · **sev:** medium · **area:** harness parity · **filed:** 2026-12-25

**Measured (all three consumers, live tree 2026-12-25).** A role's session directory is chosen by a
DIFFERENT predicate in three places:
- claude `resolve_handoff` (`ctx-hooks.py`): session dir if a `index.tsv` row has `basename == session_id`
  AND that dir holds a `HANDOFF.md`; else `<state>/<role>/HANDOFF.md`.
- pi `handoverPointer` (`core.mjs:2000`): `sessions/<CTL_SESSION_ID>/HANDOFF.md` if it exists; else
  `<state>/<role>/HANDOFF.md`. It does NOT read `index.tsv` at all (grep: 0 hits) -> sid-naming only.
- reader `resume-read.sh`: **main** (line 528) uses the session dir iff it holds `HANDOFF.md`; **topic**
  roles (line 569) use it iff it holds `STATE.md` — and `base` then feeds STATE, DECISIONS and HANDOFF
  together.

Three predicates: {basename==sid & HANDOFF}, {sid-naming}, {STATE} (topics) / {HANDOFF} (main).

**Live state today.** For `main` (session dir has HANDOFF=Y, STATE=N) ALL THREE agree on
`sessions/01a264ab.../HANDOFF.md` (#95) — because main's reader branch is HANDOFF-gated like claude/pi.
Every real TOPIC session dir today has STATE=Y (gate holds). So nothing is broken TODAY, but:
- a TOPIC dir with HANDOFF=Y, STATE=N (the exact shape `main` already has) -> the reader falls to
  `<role>/HANDOFF.md` (a file nobody writes) while claude reads the sid-named dir and pi reads its
  sid-named dir; if the row's dir name != the session id, claude/pi ALSO split (see the index-shape case).

**Failing shapes (witnessable).** (1) index row `role<TAB>/abs/outside/SID` (absolute) or a relative
dir whose `.name` != session id -> claude resolves that dir, pi resolves a nonexistent sid path -> "NO
HANDOVER YET". (2) a topic session dir with HANDOFF and no STATE -> reader and claude/pi take different
files. Both are parity breaks: the SAME role+session resolves differently by harness.

**Fix (ONE rule for all consumers).** A registered session dir owns the handover iff its
`HANDOFF.md` exists — the predicate claude, pi, and reader-main already share. Make (a) the reader's
TOPIC HANDOVER slice select its dir by `HANDOFF.md` (keep STATE/DECISIONS `base` on STATE.md), and
(b) `handoverPointer` read `sessions/index.tsv` like claude (so a non-sid / absolute row resolves the
SAME dir), OR extract one shared resolver. Witness: ONE fixture with (relative sid row, absolute row,
basename!=sid row, HANDOFF-no-STATE dir) asserting claude `resolve_handoff`, pi `handoverPointer`, and
reader `session_dir` land on ONE path each.

**Why filed not patched now.** (b) touches pi's launch-time block and the reader's slice logic; both
need a single witness-first change (the goal demands the cross-harness test, not a byte patch), and the
reader's TOPIC gate interacts with STATE/DECISIONS migration (a judgement call). Filed with the exact
measurement so the operator/next session does it as ONE change with the three-consumer witness.

**RESOLVED IN TWO PARTS (and the fresh review caught the first commit's overclaim).** `694f8ad3e` aligned claude's `resolve_handoff` and pi's `handoverPointer` to each other and to the writer/reader KEY (ROLE row, `CTL_SESSION_DIR` first): claude's `candidate.name == session_id` gate removed, pi's sid-naming replaced by an index read. Witnesses that FAIL on the old code: pi test-core (role-row neutered -> RED 48/1), claude test-pi-prime-parity (sid-gate restored -> RED). BUT that was PREMATURE: the fresh review then MEASURED that the READER (`resume-read.sh`, the consumer a pi session actually runs) still honoured an EMPTY exported `CTL_SESSION_DIR` unconditionally -- the live pi-pane shape (`pi-ctl-launch.sh:342` exports `sessions/vbpub-<role>`, no HANDOFF) -- so a pi reader printed MISSING while a claude pane printed the real block. `bd6fb9149` (CTL-205) fixed the reader with the SAME HANDOFF predicate; the three-consumer witness (claude + pi + reader) now pins ONE path on one fixture. The earlier claim "a topic dir with STATE=Y HANDOFF=N does not exist today" was ALSO wrong -- it is `main`'s own live shape. Residual: CTL-206 (export has no ROLE check: a foreign export supplies another role's handover), CTL-207 (pi vs claude disagree when the registered HANDOFF has no RESUME block).

**Related:** CTL-188/F2 (`fe092d2ff` aligned the behaviour; this closes the structural three-gate gap),
CTL-201 (start-context asymmetry).

## CTL-201 — start-context asymmetry: claude and pi name DIFFERENT role-derivation and prose blocks
**status:** FIXED (2026-12-25) · **sev:** medium · **area:** harness parity · **filed:** 2026-12-25 (harness-audit)

**Measured** (`ctx-hooks.py:401-430` `ROLE_RULE` + `session_start_text` vs `core.mjs:initialContextBlock`):
- claude gives: "Find your role from your session name", the DERIVED PROJECT CONTROLLER roles list
  (`ctx-hooks.py:1612-1620`), "INVOKE THE `controller-onboarding` SKILL", "ANY OTHER SESSION …
  do not act as a controller", "If the command fails, read the files by ITS OWN ERROR TEXT", and
  the hop-off reminder after compaction (`hop_off_reminder`). pi's block has **none** of these.
- pi gives: the ORIGINAL GOAL verbatim **at start** and the `ctl resume-prose <role>` start step.
  claude's SessionStart names **neither** (the prose verb appears only in the onboarding SKILL text).

**Failing state.** Both name `resume-read.sh <role>`, the handover line, and `REALITY_CHECK`
verbatim (parts 1-5), so the CORE is aligned; the SURROUNDING block differs both ways, so a
controller's opening instruction set depends on the harness. The intent says the start context and
the prose leg must be "given identically, and the reverse".

**FIXED — the TWO CONTRACT directions are now identical, witness-pinned both ways.** The self-review
split the asymmetry into (A) controller-CONTRACT facts, which MUST be identical, and (B) harness-native
UI affordances, which cannot be:
- (A) fixed: claude's `ROLE_RULE` now names the PROSE LEG (`ctl resume-prose <role>`, "state wins,
  disagreement is the finding", "skip, never guess an id") -- pi already did; and pi's
  `initialContextBlock` now carries claude's "ANY OTHER SESSION (implementer/reviewer): … do not act
  as a controller" and "If the command fails, read the files named by ITS OWN ERROR TEXT". So no
  controller-contract fact is a function of the harness any more.
- (B) accepted, documented: claude's `/rename`/`--name` phrasing and "INVOKE THE <skill>" are harness UI
  (pi has no skills, claude has no `/rename`), and the ORIGINAL GOAL is pi-native at `before_agent_start`
  while claude's SessionStart fires BEFORE the first prompt -- on resume claude gets its last session's
  words via the prose leg / readback instead. These are mechanism differences, not contract differences,
  recorded here so a reader knows which half is parity.
- WITNESSES (clause iv, each PROVEN to go RED when the line is removed): pi -- `test-core.mjs` start-context
  test asserts `ANY OTHER SESSION … do not act as a controller` AND `read the files named by ITS OWN ERROR
  TEXT` (removing both -> 48/1 RED); claude -- `test-ctx-hooks.sh` asserts `resume-prose <role>` and
  `STATE files win` in the rendered `ro.out` (removing the ROLE_RULE prose line -> RED "missing:
  resume-prose <role>"). test-core 49/49, ctx-hooks PASS, parity PASS.

**SECOND GAP (found by the fresh review of the arc, 2026-12-25 — the first fix's own witnesses could
not catch it).** The first CTL-201 commit closed the VERB asymmetry (both now NAME the prose leg) but not
the CONSTRAINT-content asymmetry: claude's line said the prose is SUPPLEMENTARY — "the STATE files win,
and where prose and state DISAGREE that disagreement is the finding to report" — while pi's named the
verb and ONLY "if it REFUSES … skip it". A pi controller could therefore treat the prose as authoritative
where a claude one would not: the SAME contract, different guidance by harness, which is exactly clause
(i). **FIXED:** `core.mjs:initialContextBlock` now carries the identical constraints; `test-core.mjs` adds
three assertions (`supplementary to the slices, never a replacement` / `STATE files win` /
`DISAGREE…is the finding`) that go RED if any sentence is dropped. Lesson: asserting the VERB is named on
both sides does not assert both are told the SAME thing about it — pin the CONTENT, not just the token.
**fixed:** (this commit — hash cited in HANDOFF; the pi constraint witness is the authority).

**Related:** CTL-198's neighbour class; the F6 review finding.

---
## CTL-202 — compaction READBACK ARTIFACT is claude-only (requirements half is shared)
**status:** ACCEPTED / BY DESIGN (2026-12-25) · **sev:** low · **area:** harness parity · **filed:** 2026-12-25

**Measured.** claude `pre-compact` builds `<state>/readback-<sid>-N.md` (`nyxloom-harness extract`) and
`session-start` prints `NEWEST READBACK: …` or a manual build command. pi's
`compactionInstructions` (`core.mjs:2018-2043`) carries the SAME in-flight + original-goal
requirements (verified) but builds NO readback file and never names the extract command (0 hits).

**Failing state.** The REQUIREMENTS half of the "compaction readback" clause holds on both harnesses;
the ARTIFACT half (a prebuilt prose readback the successor reads) is claude-only. A pi controller
compacted and resumed gets the summary requirements but not the claude-style readback file.

**DECISION — apply the parity test by AUDIENCE, not by artifact (operator "keep simple" doctrine,
2026-08; and "the test: would a maintainer who never met this controller need this?").** The CLAUSE
("the compaction readback with its in-flight and original-goal requirements") is about what the model is
TOLD to preserve -- and that holds identically on both harnesses (both carry the verbatim original-goal
+ in-flight requirements). The ARTIFACT (a prebuilt markdown file on disk) is a CLAUDE MECHANISM: claude's
hook can intercept PreCompact and shell out; pi's compaction runs inside the agent loop and has no
hook to build a file from, only `customInstructions` text. **[CORRECTED 2026-12-25 by CTL-214: THIS
GROUND IS MEASURED FALSE -- `core.mjs:2582` IS `pi.on("session_before_compact", ...)` returning
`{ compaction }`, the pre-compaction intercept pi already uses, so the artifact IS buildable on pi. The
acceptance of the artifact half stands as a SCOPING choice, not as proof it cannot be built; CTL-214
closes the requirement half (same in-flight list + pi now names the readback) and leaves the full pi
artifact builder as a follow-up.]** Fabricating a pi-side artifact builder would
add machinery to close a gap that does not affect the controller CONTRACT. So the artifact is accepted
as harness-native, and this entry is the record of which half is parity (requirements: both) and which
is mechanism (file artifact: claude only). The PROSE LEG (`ctl resume-prose <role>`, CTL-193) is the
harness-NEUTRAL way a successor gets its own words on EITHER harness, and both start blocks now name it
(CTL-201) -- which is why the artifact asymmetry does not cost a pi successor its prose.

**Fix (or accept):** either pi builds the same readback artifact, or document it as a deliberate
which half is harness-native.

**Related:** CTL-193 (`ctl resume-prose`), F7 review finding.

---
## CTL-203 — a config default hid behind the lint gate: `CTL_EXTRACT_BIN` was inline and every suite certified a tree it never reached
**status:** FIXED · **sev:** medium · **area:** controller config / suite integrity · **filed:** 2026-12-25 (harness-audit) · **fixed:** cd065c876

**Measured.** The suite on `eea8a8905` exited 1 at the last-but-one check:
`FAIL config-centralized: 1 finding(s) … ctl-resume-prose.py:45: CTL_EXTRACT_BIN nyxloom-harness`.
That is `EXTRACT = os.environ.get("CTL_EXTRACT_BIN", "nyxloom-harness")` — an env-name default with
a literal fallback, which `test-config-centralized.sh` classifies as configuration that belongs in
`.env.controller`. It shipped WITH the verb in `2a3cde046` (CTL-193).

**Why it was silent for so long (the CTL-198 lesion, measured).** `run-suite.sh` listed
`ctl-resume-prose.py` in its SHELL `bash -n` array. `bash -n` on a `.py` dies "syntax error near
token `(`", and the array's `|| exit $?` ended the suite at the LINT GATE with ZERO tests. So
`test-config-centralized.sh` — which runs near the end — NEVER EXECUTED while that listing stood.
Every green suite before `4bbd8e2c8` (the CTL-198 fix that moved the file to the `ast.parse` loop)
certified a tree whose config check it never reached. This is the gate-green-does-not-transfer
class at the suite level: a lint exit is not a test verdict, and it hid a REAL finding behind it.

**Fix (cd065c876).** Move the default to `.env.controller` (`CTL_EXTRACT_BIN=nyxloom-harness`) and
read it in-code via `resolve_extract()`: a real environment variable WINS, else the committed file,
else a REFUSAL naming the file — never a literal. This is the operator's 2026-12-05 rule ("NO script
invents a default of its own") applied as the ctl-compact `read_caps` / ctl-decisions
`read_decision_cap` pattern. `ctl` execs `.py` backends without loading `.env.controller`, so the
verb reads the file itself.

**Witness** (`test-ctl-resume-prose.py`, three directions): `extract-from-config` (file supplies
`nyxloom-harness`), `extract-env-wins` (a real `CTL_EXTRACT_BIN` overrides it), `extract-missing-key-refuses`
(a keyless defaults file REFUSES, not guesses). PROVEN to discriminate: reverting to the inline
literal -> `-missing-key-refuses` RED; ignoring the env var -> `-env-wins` RED; a wrong file value ->
`-from-config` RED + 11 downstream serve arms.

**Related:** CTL-198 (the lint-gate exit that masked it), CTL-192 (a check that never runs is a check
that cannot fail).

---
## CTL-204 — a mutant that cannot fire is a permanent green: the shared-glob mutant globbed the wrong main name
**status:** FIXED · **sev:** medium · **area:** mutation testing · **filed:** 2026-12-25 (harness-audit) · **fixed:** 723f2d607

**Measured.** The clean suite on `cd065c876` reached the mutation stage (the first time past CTL-203)
and reported `SURVIVED: ctl-session-main-prime-shared-glob`, then `FAIL: 300 registered checks were not
started after a survivor was observed`.

**Mechanism.** The mutant reverts main's prime route to
`sorted(root.glob(f"PROGRAM-*/PRIME-{role}.md"))` — for `role=main` the glob is `PROGRAM-*/PRIME-main.md`.
But the REAL pre-CTL-188 name is `MAIN_PRIME = "PRIME-main-controller.md"` (`ctl-session.py:51`); only
the OTHER roles use `PRIME-{role}.md`. The fixture writes `PRIME-main-controller.md`, so the mutant's
glob matched NO file and returned `[]` — behaviourally identical to the correct empty own-prime. The
mutant could not change behaviour, so no arm could kill it.

**Reproduction.** Stage the mutants (`python3 tests/mutate-sources.py <ROOT>`), then run the mutant's
`expect_killed` command directly (`env CTL_SESSION_SCRIPT=…/ctl-session-main-prime-shared-glob/ctl-session.py
bash tests/test-ctl-session.sh`): it exits 0 (PASSES). Correcting the glob to
`PROGRAM-*/PRIME-main-controller.md` makes the same command exit 1 — killed on CTL-188(b), CTL-188(b2),
CTL-186(b).

**Why it was invisible.** PRE-EXISTING (wrong glob + fixture name both present at `4bbd8e2c8~1`), and
MASKED one layer deeper: the `eea8a8905` suite died at test-config-centralized (CTL-203) after 1096 lines
and never reached the mutation stage. One red suite was stacked behind another. A green `killed=669` was
never actually measured for this mutant; it survived every time the lane ran.

**Fix.** `ctl_session_after` globs the real main name. The rule: a mutant whose mutation cannot change a
byte of behaviour is a permanent green (like the CTL-192 dead-mutant class), NOT a witness. A survivor is
the runner telling you the mutant OR the arm is wrong — never assume the arm.

**Related:** CTL-192 (unjudged mutants), CTL-203 (the check this was stacked behind), CTL-203's rule (a
gate that never runs certifies nothing).

---
## CTL-205 — the READER honoured an empty exported CTL_SESSION_DIR and printed MISSING while claude showed the block
**status:** FIXED · **sev:** important · **area:** harness parity · **filed:** 2026-12-25 · **fixed:** bd6fb9149

**Measured (fresh review 2026-12-25).** A pi session RUNS the reader (`resume-read.sh`); the start block
only POINTS at the file. `pi-ctl-launch.sh:342` exports `CTL_SESSION_DIR=<repo>/.controller-state/
sessions/vbpub-<role>` for every pane, and that dir holds NO HANDOFF.md (only briefs/compact/reviews/
runs). `resume-read.sh:163` (`session_dir`) honoured the export UNCONDITIONALLY, so `base` stayed the
empty export and `resume_block` fell to `<role>/HANDOFF.md` -> `MISSING`. The two resolvers guarded the
export on `is_file(HANDOFF.md)` and fell through to the index row -> the real block. Result: a pi pane's
reader showed MISSING while a claude pane showed #101 -- the SAME role+state, resolved BY HARNESS.

**Fix.** New `handoff_base <role> <state>` in resume-read.sh: ONE predicate for the HANDOVER slice across
ALL consumers (a dir owns the handover iff it HOLDS a HANDOFF.md) -- export-if-holds -> role row
(resolved DIRECTLY, not via `session_dir`, which re-honours the export) -> role dir. HANDOFF and
HANDOVER slices use it; STATE/DECISIONS keep the STATE.md-gated `base`. Fixes the topic case too
(reader STATE.md vs hooks HANDOFF.md; main's live shape is HANDOFF=Y STATE=N).

**Witness:** test-pi-prime-parity.sh THIRD-consumer arm invokes resume-read.sh on a fixture with an
EMPTY exported CTL_SESSION_DIR, asserting the registered dir. PROVEN to discriminate (unconditional
export -> RED). With the pi test-core arm and the claude harness-switch arm, all THREE consumers pin
ONE path on one fixture (clause iv).

---
## CTL-206 — CTL_SESSION_DIR / index row carry NO ROLE CHECK, so a foreign export supplies another role's handover
**status:** FIXED (2026-12-25) · **sev:** important · **area:** harness parity / isolation · **filed:** 2026-12-25

**Measured (fresh review).** `ctx-hooks.py` resolve_handoff and `core.mjs` handoverPointer (and now the
reader's `handoff_base`) accept an exported `CTL_SESSION_DIR`/`RESUME_SESSION_DIR` (or an index row)
without checking it names THIS role. Measured: `resolve_handoff(role="cmru")` with assay's exported dir
-> the assay session's HANDOFF; `role="main"` likewise. This is the CTL-187 class (a foreign export
supplying another role's material) that `indexed_session_dir` closed for the PRIME slice, re-opened for
the HANDOVER slice.

**Failing state.** A controller pane whose env carried a stale or misdirected `CTL_SESSION_DIR` would
read another role's handover. Low likelihood (the launcher sets it per-pane) but it is a cross-role
leak, which the estate treats as a hazard.

**RESOLVED — ownership is REGISTRATION, and the marker branch had to go.** All three consumers
(`resolve_handoff`, `handoverPointer`, `handoff_base`) now honour an exported/index dir for the handover
ONLY when it IS one of that role's `sessions/index.tsv` rows (`_owns`/`dir_belongs_to_role`/`ownerOf`;
`RESUME_HANDOFF_DIR` stays an explicit UNCHECKED override -- a caller naming a file must not be
second-guessed). A `<dir>/role` marker is deliberately NOT sufficient: pi's `recordRoleForSession()`
stamps the marker into WHATEVER `CTL_SESSION_DIR` was exported, so a foreign/stale export gets this
role's marker written into it at session start and a marker-based check TRUSTS the very dir it must
refuse -- **MEASURED 2026-12-25** (the pi CTL-206 arm named `foreignh/HANDOFF.md` until the marker
branch was removed). Witnesses, each PROVEN to go RED on the old code: pi `test-core.mjs` arm (c)
(`CTL_SESSION_DIR=<foreign>` that holds a HANDOFF -> `ownerOf` neutered -> RED, names the foreign file);
claude + reader in `test-pi-prime-parity.sh` arm 6b (neuter `dir_belongs_to_role`/`_owns` -> both name
`foreignh/HANDOFF.md` #9; real code -> `regdir/HANDOFF.md` #7). test-core 49/49, parity PASS.

**FOURTH CONSUMER (found by the fresh review of the arc, 2026-12-25 — the CTL-206 commit fixed three).**
`ctl-session.py:resolve()` honoured `CTL_SESSION_DIR` UNCONDITIONALLY (the old CTL-170 rule), bolted
on top of `role_base` (which does NOT honour the export). MEASURED on a real fixture: an UNREGISTERED
`sessions/ext-1234` export made `resume-read.sh` open the role's REGISTERED `sessions/reg-5678/HANDOFF.md`
#3 while `ctl-session.py --json` reported `state_base=.../sessions/ext-1234` — the report named a
foreign base the reader refuses, i.e. the CTL-206 leak alive in the one consumer the commit missed.
Its own stale witness (`test-ctl-session.sh` test 13, "the reader honours it before the index") PINNED
the wrong behaviour and its rationale went false at CTL-205. **FIXED:** the override now honours the
export only when it IS the role's registered `sessions/index.tsv` row (the SAME predicate as `_owns`).
The witness is REWRITTEN into two arms — (a) registered export -> honoured; (b) UNREGISTERED export ->
refused, role dir wins — and arm (b) is PROVEN RED on the old unconditional code. ctl-session 28/28.

---
## CTL-207 — pi and claude disagree when the registered HANDOFF has NO '## RESUME HERE #N' block
**status:** FIXED (2026-12-25) · **sev:** medium · **area:** harness parity · **filed:** 2026-12-25

**Measured (fresh review).** `core.mjs:2029-2034` reads a candidate but `continue`s when
`numbers.length === 0` (no RESUME block), then names `<role>/HANDOFF.md`. `ctx-hooks.py:736` returns the
session-dir file on `is_file()` alone. One fixture, one role, a session HANDOFF with no RESUME block:
pi -> `<role>/HANDOFF.md`, claude -> `sessions/regdir/HANDOFF.md`. Two different files, one role+state.

**Failing state.** A role whose session HANDOFF exists but has not yet been given a `## RESUME HERE` block
(the first compaction writes it later) resolves differently by harness.

**RESOLVED — presence, not block-validity, selects the FILE.** pi's `numbers.length === 0 -> continue`
gate is removed: a registered HANDOFF is named whether or not it carries a block yet (the pointer says
"has no '## RESUME HERE #N' block yet -- read it whole, then write one"). claude and the reader already
selected by `is_file`; the reader still REPORTS a blockless handover as `no '## RESUME HERE #N' heading`
MISSING (its long-standing contract, pinned at `test-resume-read.sh:588`) -- but it now NAMES the role's
own session HANDOFF, so all three agree on WHICH file, which is the parity that matters. Witnesses, each
RED on the old gate: pi `test-core.mjs` arm (d) (restore `numbers.length===0 -> continue` -> RED, names
`<role>` instead of the registered dir); claude + reader in `test-pi-prime-parity.sh` arm 6c.

**Related:** CTL-200/205 (the same one-rule theme), CTL-206.

---
## CTL-208 — pi's ownership gate over-reached onto the ROLE-DIRECTORY fallback: 10 live roles got "NO HANDOVER YET" on pi, the block on claude/reader
**status:** FIXED (2026-12-25) · **sev:** BLOCKER · **area:** harness parity · **filed:** 2026-12-25 (fresh review of 2b7aa84c1) · **fixed:** (this commit)

**Measured (fresh review, on the live estate at 2b7aa84c1).** `core.mjs:handoverPointer` pushed the
`<state>/<role>` role-directory path as a candidate and then applied `if (!ownerOf(dir)) continue` to
EVERY candidate including it. `ownerOf` returns true only for `sessions/index.tsv` rows, and the role
directory is BY CONSTRUCTION never a row -- so pi refused its own fallback and printed `NO HANDOVER YET`
for every role whose handover lives in its role directory with no index row: MEASURED 10 live roles
(`core`, `ciu`, `platform`, `edge`, `agctl`, `wp-aio`, `truenas`, `c5`, `rustdesk`, `debian-rollback`)
plus `harness-audit` (role-dir HANDOFF #49, index row whose dir holds no HANDOFF). claude's
`resolve_handoff` (ctx-hooks.py:806) and the reader's `handoff_base` (resume-read.sh:233) both return the
role dir as an UNCONDITIONAL last resort; only pi gated it. Live: claude `## RESUME HERE #49`, reader
`#49 block printed`, pi `NO HANDOVER YET`. That is clause (ii) violated -- behaviour differs by which
harness runs the session -- BY the change set that exists to establish parity, and it was a REGRESSION
(pre-change pi named the role-dir file: core.mjs:2028 then pushed it ungated).

**Root cause.** The CTL-206 fix generalised "ownership guards the export" to "ownership guards every
candidate", conflating the EXPORT (foreign, must be gated) with the ROLE'S OWN DIRECTORY (never foreign,
must not be gated). Ownership is a property of a CANDIDATE YOU DID NOT CHOOSE; the role dir is the
caller's own home.

**FIXED.** The role-directory fallback is hoisted OUT of the gated loop and tested unconditionally, in
one block after the loop, matching claude:806 and reader:233 exactly. The stale comment that still
described the removed `<dir>/role` marker branch was corrected too. Witness: `test-core.mjs` CTL-200 test
arm (e) -- a role with ONLY a role-dir HANDOFF and no index row must be served; PROVEN RED on the gated
code (`got NO HANDOVER YET for this role`) and GREEN now. test-core 49/49.

**Related:** CTL-206 (the predicate this over-applied), CTL-205, CTL-200.

---
## CTL-209 — the reader scanned only the FIRST index row of a role; claude and pi scan ALL, so a 2nd-row handover read MISSING on the reader
**status:** FIXED (2026-12-25) · **sev:** should-fix · **area:** harness parity · **filed:** 2026-12-25 (fresh review) · **fixed:** (this commit)

**Measured (fresh review).** `resume-read.sh:227` used `awk ... '$1 == r { print $2; exit }'` -- the FIRST
row only -- while `ctx-hooks.py:registered_session_dirs` and `core.mjs:indexRows` iterate ALL of a role's
rows and name the first that HOLDS a HANDOFF.md. Fixture `multirole` with rows `multi1` (no HANDOFF) and
`multi2` (HANDOFF #5): claude -> `sessions/multi2/HANDOFF.md`, pi -> same, reader -> `multirole/HANDOFF.md
... MISSING`. Three consumers, three answers. No such shape exists in today's index (one row per role),
which is why this is should-fix, but nothing PINS one-row-per-role.

**FIXED.** The reader now iterates EVERY row of the role and names the first that holds a HANDOFF.md,
identical to the other two consumers. Witness: `test-pi-prime-parity.sh` arm 6d -- PROVEN RED on the
old first-row-only reader (`FAIL: the READER must scan ALL of a role's rows ... got: ...MISSING`) and
GREEN now. Parity PASS. (The writer `ctl-compact.session_dirs` takes last-wins and claude/pi take
any-row; the "any row holding the file" rule is now the reader's too -- the ONE rule for resolution.)

**Related:** CTL-208, CTL-206, CTL-164 (one rule, no drift).

---
## CTL-210 — RESUME_HANDOFF_DIR is honoured by claude+reader but had NO pi equivalent (clause-ii asymmetry)
**status:** FIXED (2026-12-25) · **sev:** should-fix · **area:** harness parity · **filed:** 2026-12-25 · **fixed:** (this commit)

**Measured (fresh review ae5c231).** `ctx-hooks.py:790` and `resume-read.sh:210` honour `RESUME_HANDOFF_DIR`
as an EXPLICIT, UNCHECKED override ("a caller naming a file it wants read must not be second-guessed");
`grep RESUME_HANDOFF_DIR scripts/controller/pi-ctl/` found NOTHING. So a caller who wants pi to read a
specific handover for a one-off inspection cannot do it on pi at all -- whether the override works depends
on which harness runs, which is exactly clause (ii). Unset anywhere in the estate today, so no live impact,
but it is an asymmetry a caller could hit.

**FIXED.** `core.mjs:handoverPointer` now honours `RESUME_HANDOFF_DIR` FIRST, before the gated candidate
list, returning that dir's `HANDOFF.md` unchecked -- the same contract as claude + reader. Witness:
`test-core.mjs` CTL-200 test arm (f) -- pi must name the explicit dir's HANDOFF (not an index row);
PROVEN RED with the override neutralised (`got YOUR HANDOVER: .../regdir/HANDOFF.md`). test-core 49/49.

**Related:** CTL-206 (what the export check guards), CTL-208.

---
## CTL-211 — NO cross-harness EQUIVALENCE witness: both sides asserted "the prose sentence is PRESENT", never "the same sentence"
**status:** FIXED (2026-12-25) · **sev:** should-fix · **area:** harness parity / witness quality · **filed:** 2026-12-25 · **fixed:** (this commit)

**Measured (fresh review ae5c231).** The CTL-201 fix asserted each harness's prose-leg sentence is PRESENT
(`test-core.mjs` on pi, `test-ctx-hooks.sh` on claude), but nothing asserted the two are the SAME sentence:
a later edit to claude's wording alone would leave every test green while pi said something different --
the exact failure mode the `2b7aa84c1` commit's own message names as the lesson ("asserting the VERB is
named on both sides does not assert both are told the same thing"), still not structurally enforced.

**FIXED.** `test-core.mjs` arm (g) RENDERS BOTH harnesses' start blocks -- pi via its own seams, claude by
shelling `ctx-hooks.py session-start` -- and asserts the SAME three consequential sentences appear in EACH
("supplementary to the slices, never a replacement" / "STATE files win" / "DISAGREE that disagreement is
the finding to report"). PROVEN to catch one-sided drift: renaming "STATE files win" -> "state files take
precedence" in claude ONLY -> RED `"...must be IDENTICAL on both harnesses (CTL-211): ... pi=true claude=false"`.
test-core 49/49. This is the structural equivalence pin the earlier presence-asserts lacked.

**Related:** CTL-201 (the sentences this pins), the memory lesson `parity-witness-pins-content-not-token`.

---
## CTL-213 — pi lacked PLAN_MAIN_NAMES: the `vbpub-main-controller` carrier derived `main` on claude, `main-controller` on pi
**status:** FIXED (2026-12-25) · **sev:** should-fix (latent) · **area:** harness parity · **filed:** 2026-12-25 (re-review a7759c9b) · **fixed:** (this commit)

**Measured.** `ctx-hooks.py:617` `resolve_plan_role` checks `PLAN_MAIN_NAMES` ("main",
"vbpub-main-controller") for BOTH CTX_ROLE and PI_CTL_NAME BEFORE stripping `vbpub-`. `core.mjs:392`
had no such check, so `PI_CTL_NAME=vbpub-main-controller` -> claude `role='main'` (serves main/HANDOFF),
pi `resume-read.sh main-controller` (role does not exist, NO HANDOVER). Same carrier, two roles, by
harness. LATENT: today's launchers cannot emit it (`pi-ctl-launch.sh:368` refuses a `vbpub-`-prefixed
role; `ctl new` exports plain CTX_ROLE), but claude's own table deliberately supports the alias.

**FIXED.** pi checks the same `MAIN_NAMES` set for CTX_ROLE and PI_CTL_NAME before the generic strip.
Witness: `test-core.mjs` derivation test arm (d) -- BOTH carriers "vbpub-main-controller" must derive
`main`; PROVEN RED on the neutered set (AssertionError naming the CTX_ROLE carrier). test-core 49/49.

---
## CTL-214 — compaction READBACK not given identically: different in-flight list, and pi never names the readback; CTL-202's rationale was FALSE
**status:** FIXED (2026-12-25) · **sev:** important · **area:** harness parity · **filed:** 2026-12-25 (re-review a7759c9b) · **fixed:** (this commit)

**Measured.** Requirement (i) names "the compaction readback with its in-flight and original-goal
requirements". The original-goal half is identical. The IN-FLIGHT half is not: claude `summariser_note`
(`ctx-hooks.py:1568`) says "every running job, worktree, host campaign and pending decision"; pi
`compactionInstructions` (`core.mjs:2213`) said "running dispatched work, pending wake-ups, active
monitors, open decisions". And claude's SessionStart prints `NEWEST READBACK: <path>`; pi's start block
had NO readback line (0 hits). So a controller compacted on claude was told to preserve worktrees and
host campaigns; resumed on pi it was told nothing about them, and never pointed at the readback that
already exists -- a concrete clause-(ii) "resumed on a different harness loses nothing" failure.
**CTL-202's stated ground -- "pi's compaction runs inside the agent loop and has no hook to build a
file from" -- is MEASURED FALSE:** `core.mjs:2582` is `pi.on("session_before_compact", ...)` returning
`{ compaction }` (the pre-compaction intercept pi already uses), so the artifact IS buildable on pi.

**FIXED (both halves).** (a) pi's in-flight enumeration now names the UNION of what either said -- every
running job, worktree, host campaign and pending decision, plus running dispatched work, pending
wake-ups and active monitors -- so neither harness loses a category. (b) pi's start block reads claude's
SAME marker `<state>/hooks/readback-state-<sid>.json` and prints `NEWEST READBACK: <path>` identically.
Witness: `test-core.mjs` arm (h) -- with a real marker, pi must name that readback path; PROVEN RED
(`NO READBACK LINE`). test-core 49/49. (The full pi-side artifact BUILDER remains a follow-up, now that
its stated impossibility is corrected.)

**Related:** CTL-202 (whose rationale this corrects), CTL-211 (the start-block equivalence witness).

## CTL-215 — `ctl compact` wrote a role's HANDOVER to the STATE base, which for `main` is NOT where the reader serves it (data loss)
**status:** FIXED (2026-12-25) · **sev:** BLOCKER (silent handover loss) · **area:** harness parity / persistence base · **filed:** 2026-12-25 (third re-review a02729b6, item 1) · **fixed:** (this commit)

**Measured (live estate, 2026-12-25).** `ctl-compact.role_base` is STATE.md-gated and returns ONE base for
every file. The reader resolves EACH slice by its own predicate: STATE/DECISIONS by the STATE.md-gated
`base` (`resume-read.sh:638`), the HANDOVER by the HANDOFF.md-gated `hbase` (`:667`), PRIME/plan by the
role dir. These COINCIDE for every role whose `sessions/index.tsv` row is `STATE=Y HANDOFF=Y` (12 of 13
roles) — but NOT for `main`, whose row `sessions/01a264ab` is `STATE=N HANDOFF=Y`. MEASURED:
`role_base(main)` -> `.controller-state/main` (HANDOFF.md ABSENT -> `newest_handoff_block` = None, so a
block would number from **#1**), while the reader serves `sessions/01a264ab/HANDOFF.md` **#95**.
`ctl compact --role main` therefore wrote a handover the successor — which the reader points at the
session's file — NEVER opens. This is the CTL-122/123 "the writer writes where the reader does not read"
class, in the one consumer four prior review rounds had not reached: the WRITE side.

**FIX (root cause, one rule).** New `ctl-compact.handoff_base(state_dir, role, *, honour_exports)` is the
reader's `handoff_base` predicate (HANDOFF.md-gated, ownership-by-registration export gate, index rows,
role-dir fallback). The WRITE side resolves the HANDOVER target from it (durable rows only, `honour_exports`
False — a write must never depend on what the PREVIOUS process exported, clause ii); STATE/archive/etc
stay on `role_base`. `ctl-session.geometry()` now IMPORTS this same function (goal clause iii: it replaces
`ctl-session`'s own `handoff_base_for`, so the read rule is ONE function, not a third copy) and thereby
also fixes its two override-arm gaps (CTL-216). `resolve_write_targets` gained an optional `bases=` map
(per-field base, contained within the state tree), backward-compatible.

**WITNESS (clause iv, PROVEN RED-on-neuter).** `test-ctl-compact.py::test_the_HANDOVER_is_written_where_
the_reader_serves_it_not_the_STATE_base` drives the WHOLE verb on the split shape; NEUTERING the wiring
(`handoff_dir = write_base`, no override) makes it RED: *"the block is numbered #96 but main/HANDOFF.md
already holds up to #0; the next block must be #1"* — the exact pre-fix failing state. `test_a_role_whose
bases_COINCIDE_is_unaffected` pins the no-regression half. test-ctl-compact 107/107, test-ctl-session 29/29.

**Related:** CTL-164 (the read/write base was first unified for the STATE-gated case), CTL-205 (the two
predicates were split), CTL-212 (report aligned to reader — the READ side of this), CTL-216 (the override
arms this import now also covers), CTL-208 (the role-dir fallback is unconditional).

## CTL-217 — pi's start block lacked THREE sentences claude's SessionStart gives (clause i)
**status:** FIXED (2026-12-25) · **sev:** important · **area:** harness parity · **filed:** 2026-12-25 (third re-review a02729b6, clause i) · **fixed:** (this commit)

**Measured.** `initialContextBlock` (core.mjs) vs claude's `ROLE_RULE` (ctx-hooks.py:401). claude carries,
pi did not: (1) `INVOKE THE controller-onboarding SKILL` (:412 — the maintained entry point that derives the
role and reads the slices in one call); (2) the peer/no-superior rule (:433-435 — "no controller is your
superior ... a `main` is a controller like every other ... message it as a peer, not as a boss"); (3) the
`DERIVED PROJECT CONTROLLER roles` list (:1735-1741) rendered from `derived_project_roles` (STATE.md presence).
Per-sentence grep: claude=1 pi=0 on each. So a controller started on pi was not told about the skill that
keeps onboarding correct, could read the handover list as a chain of command, and had to re-derive the role
list. (`ANY OTHER SESSION` / `do not act as a controller` were already on BOTH, from CTL-201.)

**FIX.** Ported all three: the skill sentence; the peer/no-superior sentence verbatim; a new
`derivedProjectRoles()` (the ctx-hooks predicate — readable regular non-symlink `<state>/<role>/STATE.md`,
main included, root never a candidate) + `derivedRolesHintLines()` rendering the same list.

**WITNESS (clause iv, each PROVEN RED-on-neuter).** test-core arm 27 asserts each sentence; deleting the
skill or peer sentence → RED (48/1); forcing `derivedRolesHintLines()` to `[]` → RED ("pi must list the
DERIVED PROJECT CONTROLLER roles ..."). Restored: test-core 49/49; ctx-hooks + pi-prime-parity PASS.

**Related:** CTL-201 (the earlier CTL-201 half — prose-leg constraints + ANY-OTHER-SESSION — already both ways).

## CTL-218 — a RECORDED `vbpub-main-controller` derived `main` on claude, the raw string on pi
**status:** FIXED (2026-12-25) · **sev:** low (latent) · **area:** harness parity (role derivation) · **filed:** 2026-12-25 (third re-review a02729b6, item 3) · **fixed:** (this commit)

**Measured.** claude's `resolve_plan_role` normalises a recorded role that is `PLAN_MAIN_NAMES` to `main`
(ctx-hooks.py:633 `if recorded in PLAN_MAIN_NAMES: return "main"`). pi's recorded-role arm returned the raw
string (core.mjs:424) — its comment CLAIMED a recorded role is always a plain name, but
`ctl-session-dir.sh vbpub-main-controller --id ...` writes that exact string into `<session>/role`. A session
resumed on pi then resolved main's files on claude and a NON-EXISTENT role on pi. Same class as CTL-213, on
the recorded carrier, which CTL-213's arm did not cover.

**FIX + WITNESS.** The recorded arm now maps `MAIN_NAMES.has(read) ? "main" : read`. test-core derivation arm
(e) writes `vbpub-main-controller` to a temp `<session>/role` and asserts pi derives `main`'s inbox;
PROVEN RED-on-neuter (reverting to the raw string → RED, 48/1). (CTL-216 — the ctl-session override arms —
is FOLDED into CTL-215, whose shared `handoff_base(... honour_exports=True)` import now gives the report the
reader's full predicate including `RESUME_HANDOFF_DIR` and the ownership-gated exports, so no separate entry.)

## CTL-219 — the reader's STATE/DECISIONS base was export-dependent (the CTL-205/206 class, unfixed for STATE)
**status:** FIXED (2026-12-25) · **sev:** BLOCKER · **area:** harness parity (reader) · **filed:** 2026-12-25 (fourth re-review a0e6a34a, blocker 1) · **fixed:** (this commit)

**Measured (live estate, 2026-12-25).** `read_topic` used export-blind `session_dir()` for its STATE `base`
(`resume-read.sh:637` -> `:164`), so a pi pane that exported an UNREGISTERED dir skipped the role's own
registered `sessions/index.tsv` row. MEASURED on `cmru`: the same role served `.controller-state/cmru/STATE.md`
(**144,558 B**) on a pi pane (empty export) and `sessions/1b51f133…/STATE.md` (**7,836 B**) on a claude pane --
two files for ONE role, by HARNESS. This is the exact CTL-205/206 defect that was fixed for the HANDOVER slice
but left open for STATE/DECISIONS.

**FIX.** `read_topic`'s STATE base now takes the SAME ownership-gated predicate as `handoff_base`: the
`CTL_SESSION_DIR`/`RESUME_SESSION_DIR` export honoured ONLY when `_owns` it AND it holds a STATE.md, else the
role's own registered row that holds a STATE.md, else the role directory.

**WITNESS (clause iv, PROVEN RED-on-neuter).** test-resume-read.sh arms: registered row served; an UNREGISTERED
export carrying its own STATE.md REFUSED; a REGISTERED export served. Neuter (bypass ownership -> blind
`session_dir`) -> RED *"an unregistered export does not shadow the registered row (missing: REGISTERED-CORE-STATE)"*.

## CTL-220 — `ctl-session`'s report dropped the `RESUME_HANDOFF_DIR` arm (a regression CTL-215 introduced)
**status:** FIXED (2026-12-25) · **sev:** important · **area:** harness parity (report) · **filed:** 2026-12-25 (fourth re-review a0e6a34a, item 3; regression) · **fixed:** (this commit)

**Measured.** CTL-215 made `ctl-session.geometry()` import the shared `ctl-compact.handoff_base(honour_exports=True)`,
but that function's override loop handled only `CTL_SESSION_DIR`/`RESUME_SESSION_DIR` and DROPPED `RESUME_HANDOFF_DIR`
(which the old `handoff_base_for` honoured before the rows). So the report regressed: the reader serves the override
(`resume-read.sh:210`) while the report named the row. FIXED: the shared function honours `RESUME_HANDOFF_DIR` FIRST
(existence-gated), so the reader and report agree. WITNESS test-ctl-session.sh: real report names `overdir`; neutered
(arm removed) -> the report does NOT name `overdir` (RED) -- proven by direct probe.

## CTL-221 — `RESUME_HANDOFF_DIR` with no HANDOFF.md: the reader served it blind, three other consumers skip it
**status:** FIXED (2026-12-25) · **sev:** important · **area:** harness parity (fourth-consumer) · **filed:** 2026-12-25 (fourth re-review a0e6a34a, item 2) · **fixed:** (this commit)

**Measured.** An `RESUME_HANDOFF_DIR` naming a dir with NO `HANDOFF.md`: the reader served it blindly
(`resume-read.sh:210` -> MISSING header), while claude (`ctx-hooks.py:791`), pi (`core.mjs:2076`) and the writer
(`ctl-compact.handoff_base`) all SKIP it and fall through to the role row. Four consumers, two rules. FIXED: the
reader now existence-gates the override too, so all four agree -- an override selects a handover only when one is
there. WITNESS test-resume-read.sh: override with no HANDOFF.md falls through to the role handover (not served as
MISSING); an override WITH a HANDOFF.md IS served. PROVEN RED-on-neuter (blind override -> *"missing: core/HANDOFF.md"*).

## CTL-222 — a STATE with MULTIPLE SAME-DATE sections served the HEAD, dropping `ctl compact`'s just-APPENDED section
**status:** FIXED (2026-12-25) · **sev:** important (a compaction's own output invisible) · **area:** reader direction heuristic · **filed:** 2026-12-25 (operator "fix obvious deficiencies") · **fixed:** (this commit)

**Measured (live, 2026-12-25).** `state_body_direction` (`resume-read.sh`) compared the DATE of the first
and last `## ` heading and, when they were EQUAL, fell through to `head` — its own comment said "all-equal
stamps (nothing to choose from) both land there". But equal stamps mean SEVERAL COMPACTIONS IN ONE DAY
(a normal cadence), and `ctl compact`'s `append_state_section` **APPENDS** the newest section at the END.
So on a day the controller compacted more than once, the reader served the OLDEST end and a compaction's
own just-written section sat in the OMITTED end — invisible to its successor. MEASURED on this role's
`STATE.md`: every heading carried `2026-12-25`, the reader served the head, and the 2nd reviewer's section
`ctl handoff` had just appended was not in the read. This is the CTL-156 direction class, in the one case
the three existing CTL-156 fixtures (all DISTINCT dates) never exercised.

**FIX.** `state_body_direction` now breaks the equal-stamp case toward the END (the automated writer's
append convention) when TWO OR MORE dated sections share the stamp; a SINGLE dated section still serves
`head` (served whole within cap either way), and the standing-block carve-out still wins first.

**WITNESS (clause iv, PROVEN RED-on-neuter).** test-resume-read.sh fixture 4 (`ctl222`): two `## 2026-12-25`
sections over cap, the appended one must be SERVED ("the NEWEST end (tail)"). Neuter (revert to `head`)
-> RED *"the NEWEST (appended) section must be SERVED"*. All three earlier CTL-156 fixtures stay green.

## CTL-224 — the compaction readback requirement was TWO hand-written sentences; claude said FOUR in-flight categories, pi SEVEN
**status:** FIXED (2026-12-25) · **sev:** BLOCKER (silent in-flight loss on a harness switch) · **area:** harness parity · **filed:** 2026-12-25 (5th fresh review a6920512, item B1; confirmed by reading both sources) · **fixed:** (this commit)

**Measured.** Goal clause (i): whatever a claude session is given at compaction, a pi session must be given
identically. The ORIGINAL-GOAL half was identical on both. The IN-FLIGHT half was not: claude's
`summariser_note` (`ctx-hooks.py:1570-1571`) named **four** categories -- "every running job, worktree, host
campaign and pending decision"; pi's `compactionInstructions` (`core.mjs:2333`) named **seven** (the same four
plus "running dispatched work, pending wake-ups and active monitors"). CTL-214 corrected pi's copy ONLY, so a
controller compacted on claude was never told to preserve dispatched work, wake-ups or monitors; resumed on pi,
the compaction summary had dropped them -- a concrete clause-(ii) loss in the claude->pi direction.

**WHY IT SURVIVED A GREEN WITNESS (the real defect).** The CTL-214(a) arm (`test-core.mjs:1160`) asserted five
SUBSTRINGS of pi's text. A partial copy satisfies a substring scan, so the arm stayed green while the two lists
diverged -- this is the recorded `parity-witness-pins-content-not-token` failure, its second instance. The
defect was never "a missing sentence"; it was **two hand-maintained copies of one requirement** (clause iii:
the rules come from ONE content source, never one file per harness).

**FIX (root cause: one source, both harnesses READ it).** `controller.compaction_readback_requirement` is now a
string key in `scripts/controller/context-policy.json` -- the file both harnesses already load (`ctx-hooks.py:232`
`_POLICY_PATH`, `core.mjs:14`). Claude reads it via `_controller_text()` (a sibling of `_controller_value`, and
like it REFUSES on absence rather than falling back to a stale literal); pi via `controllerText()` (sibling of
`controllerPolicyValue`, same refusal). Neither source restates a category. What stays claude-specific is
appended BELOW the shared clause -- `anchor` (the readback path + size) and `handoff_note` (which handover was
read, how stale) -- because unifying those would delete claude's readback pointer, the opposite of parity.

**Witness (clause iv, probe: negative).** `tests/test-pi-prime-parity.sh` arm 7 renders claude's REAL
`summariser_note` and pi's REAL `customInstructions` (through `createController` + the `agent_end` seam) and
asserts the shared clause appears **in both**; arm 7a asserts **neither source still carries a hand-written copy**
(the discrimination that forbids "shared policy + a stale sentence beside it"). PROVEN RED-on-neuter **both
ways**: neutering claude to a four-category copy fails naming claude's text; neutering pi fails naming pi's text.
Claude-side witnesses also green (`test-ctx-hooks.sh`), pi side `test-core.mjs` 49/49.

**Related:** CTL-214 (whose pi-only fix this corrects), CTL-202. Regression risk if either side re-inlines the
sentence: arm 7a goes RED.

## CTL-225 — `ctl compact`'s rotation swallows the STATE preamble; CTL-182 fixed this exact class on the SIBLING path and left it unfixed
**status:** FIXED + a BLOCKER follow-up FIXED (see F1 below); rotate verb fixed 2026-12-28 (Step 7F: `ctl-state-rotate.py` strips previous rotate/compact pointer lines from the preamble) · **sev:** BLOCKER · **area:** writer persistence · **filed:** 2026-12-25 (design agent a2bebaff, verified by reading) · **fixed:** 2026-12-25

**F1 — THE FIRST FIX SHIPPED A WORSE BUG, AND A FRESH REVIEW CAUGHT IT (2026-12-25).** The naive preamble
carry (`preamble = merged[:starts[0]]`, then `merged = preamble + pointer_text + kept`) treated the PREVIOUS
rotation's pointer line -- which sits ABOVE the first `## ` -- as preamble too, so every rotation STACKED one
more pointer (+145 B/pass) and, because the candidate size test charged the carried block to every candidate,
rotation eventually found nothing that fit, `rotated` flipped to 0 and the file grew without bound
(reviewer-measured: 61 stacked pointers, 101,995 B against a 14,000 B cap at pass 99). **A one-rotation witness
cannot see this** -- the pointer does not exist until AFTER the first rotation, which is exactly why CTL-225's
own witness passed with the bug in place (DEC-007). THE FIX: strip the replaceable pointer block
(`ROTATION_POINTER_RE.subn("")`, looping so a file already damaged recovers in one pass) before computing the
preamble; `removed` now starts at `starts[0]` so the pointer is never archived. **Measured after the fix, 99
rotations: exactly 1 pointer, rotation fires on every pass from the third, file pinned at 9,582 B.** The
candidate walk starts at `index 1` (a guard, not load-bearing -- neutering it back to 0 does NOT reproduce the
stall; the `subn` strip is the fix that does). Witness:
`test_a_second_rotation_does_not_STACK_a_second_pointer` -- 20 passes, asserts EXACTLY ONE pointer, that
rotation still fires late, and that the live file stays under cap at the END; NEUTERED (carry restored) ->
`found 18` pointers, RED.

**Mechanism (verified this turn).** `append_state_section` (`ctl-compact.py:1154`) does
`removed = merged[:keep_from]` then `merged = pointer_text + kept`. `keep_from` is a `## ` heading offset, so
**everything above the first `## ` heading** -- the file title and the `Role:` / authority paragraph -- lands in
`removed`. It is then written into the archive header, so it is *rotated*, not silently dropped -- unless a
earlier rotation already consumed it, in which case nothing carries it at all.

**MEASURED (my own reading of the live estate, 2026-12-25).** 10 of 13 live `STATE.md` files begin with a title
preamble (`# vbpub-assay STATE (…)`, `# vbpub-core STATE (…)`, `# vbpub-cmru STATE — living state, …`, …). The
**exactly 4 that do NOT** -- `agctl`, `ciu`, `harness-audit`, `wp-aio` -- are the 4 whose line 1 is ctl compact's
`# Sections above this line were rotated to STATE-archive.md …` pointer. The skeletons start with a title
(`agctl/src/agctl/templates/controller-state.md` = `# Controller role: {{PROJECT}}`), so a title existed.
`.controller-state/agctl/STATE.md` line 1 = the pointer line; `grep -c 'Controller role:'`
`.controller-state/agctl/STATE-archive.md` = **0**. So on that role the preamble is absent from the live file and
absent from the archive -- it survives, if at all, only in a timestamped backup.

**CTL-182 ALREADY FIXED THIS CLASS ON THE SIBLING PATH.** `ctl-state-rotate.py:207-225` carries the preamble
VERBATIM above the pointer line by default ("There is no third option: a rotation writes what it keeps or
archives what it does not"), and `--drop-preamble` ARCHIVES it. `ctl compact`'s own rotation path was never given
the same carve-out, which is the defect: one file, two rotation implementations, one of them correct.

**FIX (no judgement needed, so it does not wait for the format decision).** Carve the preamble out of `removed`
at `ctl-compact.py:1154` and carry it above the pointer line, exactly as `ctl-state-rotate.py:223` does. Witness:
a fixture with `# FRONT-MATTER` + `Role:` preamble forced through a real rotation must have the preamble in the
**live** file; neuter (remove the carve-out) -> `FRONT-MATTER in live? False` (measured today by the design
agent).

**Related:** CTL-223 (the format design must not be built on top of a preamble-eating writer), CTL-182 (the fix
to copy).

## CTL-223 — STATE ordering is INFERRED from heading dates; a file authored in mixed order fools the reader
**status:** FIXED (the `seq N` marker, 2026-12-25) · **sev:** medium · **area:** reader/writer contract · **filed:** 2026-12-25 (operator asked "can we fix this structurally? a DB?") · **fixed:** 2026-12-25

**SHIPPED: the writer STAMPS ` seq N` (monotonic, appended to the heading line) and the reader serves the
DECLARED order when it has one, falling back to the unchanged date heuristics when it does not.** This is the
"one rule, stated in the data" step from below -- no DB needed. The marker is one integer in the existing
heading (no new line, survives every markdown tool, greppable). Three findings from a fresh review, all FIXED:

- **F2 — the WRITER stamp had NO witness.** Deleting the whole stamping block in `append_state_section` left
  pytest 108 and `test-resume-read.sh` PASS, because the reader arms HAND-WROTE their own ` seq N` -- a reader
  honouring a marker no writer emits is a feature that never fires (DEC-007). Witness:
  `test_the_WRITER_stamps_a_monotonic_seq_on_every_section_it_writes` drives `append_state_section` ONLY and
  reads the file back: every section carries a marker, the numbers strictly ascend and CONTINUE past a
  hand-authored `seq 3`, and a re-stamp REPLACES rather than doubles. NEUTERED (stamp block deleted) -> RED.
- **F3 — ONE marker must NOT flip a hand-curated file.** `/compact` stamps one section per run; with one
  marker the ascending test was trivially true (no comparison ran), so ANY file compacted once answered
  `tail`, bypassing the date heuristics and cutting the standing GOAL block (measured: core/rollback/wp-aio
  `standing -> tail`, ciu/edge/platform/truenas `head -> tail` -- a parity clause-(ii) loss, since which end
  is served depended on whether a tool had stamped a line). A direction is a claim about order BETWEEN
  sections and ONE point cannot make it, so the marker now speaks only when `seq_count >= 2`; below that the
  date heuristics answer unchanged. Witness: `ctl223_single_marker` in `test-resume-read.sh` -- a standing
  fixture with EXACTLY ONE marker must still serve the standing block.
- **F3b -- THE `>= 2` THRESHOLD ONLY DEFERRED IT; the real fix is PRECEDENCE (found by my own self-review of
  F3).** `/compact` stamps one section per RUN, so after the SECOND compaction the markers ascend, the marker
  branch fires and the file flips to `tail` again -- dropping the same standing block with no threshold left
  to save it (measured on live text: `core`, `rollback`, `wp-aio` all `standing -> tail` at TWO markers). THE
  FIX: standing detection is computed and RETURNED before the marker is consulted at all. A standing block is
  the file stating its own shape, and the `standing` direction serves BOTH ends (head share + tail share),
  which is correct for an ascending log, a descending one and a same-date one alike -- so it outranks any
  declaration. Witness: `ctl223_single_marker_two_passes` (TWO ascending markers must still serve the
  standing block AND the newest log end); NEUTERED (standing return removed, marker-first restored) -> RED,
  and it ALSO reds the original CTL-156 standing arm, which is what proves the precedence is load-bearing.
  Live files with NO markers are byte-identical to before (`ciu`/`edge`/`platform`/`truenas`/`assay` still
  `head`, `harness-audit`/`agctl` still `tail`): the change is confined to files that carry markers.
- **F5 — the ` seq N` marker broke `--move state:<heading>`.** `ctl-persistence.py` matched the heading TEXT
  exactly, so an operator's `state:2026-11-01 old events` stopped resolving the moment a compaction stamped
  the section -- an unadvertised interface change to a hand-typed selector. The marker is tool bookkeeping,
  added after authoring, so it is stripped from BOTH sides before comparing (`STATE_SEQ_RE`, shared from
  `ctl-compact.py`). Witness: `test_a_seq_stamped_heading_is_still_selectable_by_its_bare_text`; NEUTERED ->
  `matched no '## ' section`, RED.
- **F7 (PRE-EXISTING, fixed):** a file over the cap with NO `## ` heading made `starts[-1]` raise IndexError
  -- the append crashed on a shape it was handed, when the cap is advisory and such a file must be written
  anyway. Now `newest = starts[-1] if starts else len(merged)`: nothing to rotate, append stands, `rotated: 0`.
  Witness: `test_a_sectionless_over_cap_state_is_written_NOT_a_crash`.

**Mechanism (measured this turn).** `state_body_direction` (resume-read.sh) infers "which end is newest" from
the DATE text of the first and last `## ` heading. That inference is fragile in exactly the ways a controller
actually writes: CTL-222 = same-date sections (fixed: tie-break to the writer's END convention); and now a MIXED
file -- a section PREPENDED newest-first above a newest-first log while the automated writer APPENDS -- makes the
heuristic see first-date > last-date and mislabel the file. The root cause is structural: the WRITER
(`ctl compact` append) and the READER (date heuristic) encode TWO IMPLICIT ORDERINGS of one text file, and
neither is declared IN the file.

**The operator's structural question, answered from the evidence.** A DB would remove this class outright: order
becomes a COLUMN (a monotonic sequence), not a heuristic over heading text, so no authoring choice can fool it.
The smaller step that gets most of it WITHOUT a DB: the writer emits a machine-readable ordering marker the
reader reads directly instead of inferring -- e.g. `ctl compact` stamps each section with a monotonic `seq:` line
and the reader serves the highest seq (ordering is stated, not guessed). Only the fallback (a hand-curated file
with no seq) needs the date heuristic. This is the "ONE rule, stated in the data" fix; file it before the next
mixed-order loss.

**Interim mitigation for a controller NOW:** author one direction and stick to it. `ctl compact` appends, so
`resume-read.sh` is correct for an append-only (chronological) file; if you PREPEND by hand you must keep the
whole file newest-first. Mixing the two is the one shape the current heuristic cannot resolve -- and CTL-223 is
the fix, not a doc note.

## CTL-226 — the `.codex2` naming migration left every codex ROUTE default pointed at a home with NO auth; roles' own state still carried the dead path as live recipes
**status:** FIXED · **sev:** HIGH · **area:** harness routing · **filed:** 2026-12-25 (found while reading the fail-loud pass) · **fixed:** 2026-12-25 (`9fadddef1`, `7a9440561`, `64c6d52a9`)

**Mechanism (measured on this box before the fix).** The naming migration moved subscription auth OUT of
`~/.codex` and `~/.codex2` into `~/.codex-volker` (accountId `b604c738`) and `~/.codex-github2`
(accountId `76282a03`); `~/.codex` became the LOG/DATA holder and carries **no `auth.json`**. Verified:
`auth.json` present in `.codex-volker`/`.codex-github2`, ABSENT in `.codex`/`.codex2`. But the ROUTE
defaults were not updated and still named the authless homes, so on this box there was no live value
anywhere that pointed a codex route at an authful home:

- `h-codex-job.sh:282` (luna) `route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_LUNA:-"$HOME/.codex2"}}`
- `h-codex-job.sh:288` (sol)  `route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_REVIEW:-"$HOME/.codex"}}`
- `~/controller/.env.controller.local:41,43` set BOTH to `"$HOME/.codex2"` -- also authless.
- `model-defaults.json` claimed entitlements (`gpt-6.2-sol` etc.) that no measured probe had confirmed.

**Why it was silent.** Nothing CHECKED that `$route_home` exists or carries auth before
`export CODEX_HOME=$route_home`. A launch into an authless home failed LATE and opaque (`not supported
when using Codex with a ChatGPT account` is an AUTH-TYPE refusal, not an entitlement verdict -- memory
`harness-home-encodes-provider-account`), so the operator saw a model "unavailable" rather than "this
home has no auth".

**FIX, as shipped (two parts, both landed).**
1. **FAIL LOUD, at the point of resolution** (`9fadddef1`, `h-codex-job.sh`): before `export CODEX_HOME`,
   a luna/sol route asserts the home is a directory AND carries `auth.json`, and refuses `rc=2` naming
   the variable and the home. Measured: both failure shapes refuse; a real home does not. The guard
   immediately EXPOSED five, then two more, fixtures that modelled homes they never created
   (`test-wrappers.sh`, `test-codex-parity.sh`, `test-hardening-tools.sh`, `test-ctl-limits.sh`,
   `test-ctl-new.sh`) -- all made realistic in `9fadddef1`/`7a9440561`.
2. **Point the defaults at the account homes**: luna and sol both -> `~/.codex-github2` (the github2
   subscription, which carries auth), `CODEX_HOME_LUNA`/`CODEX_HOME_REVIEW` in the live env repointed,
   `~/.codex2` deleted outright (operator's call; 2.7 GB, 95%/38 G free after). `CODEX_SQLITE_HOME`
   deliberately stays `~/.codex/sqlite-shared` for ALL routes -- session data is shared, only AUTH is
   per account. `model-defaults.json` entitlements corrected to the MEASURED matrix (`gpt-6.2-sol` and
   `gpt-6-sol` github2 ACCEPTED / volker REFUSED; `gpt-6-luna` both ACCEPTED).
3. **A SHIPPED DEFAULT THE GUARD THEN REFUSED (missed by `9fadddef1`, fixed 2026-12-25).**
   `scripts/controller/.env.controller.local.example:31` still shipped `CODEX_HOME_REVIEW="$HOME/.codex"`
   -- the AUTHLESS log/data home. That is now a hard `exit 2` for every sol launch, so the example
   every new host copies BROKE review mode. Repointed to `~/.codex-github2` with the reason inline.
   The same sweep fixed two current-behaviour sentences in `README.md` that still named `~/.codex2`
   (the luna table row and the interactive helper's forced `CODEX_HOME`). Found by a fresh review
   AFTER this entry was filed FIXED -- the lesson is that "the code is fixed" is not "the shipped
   defaults are"; grep the EXAMPLE files, not just the live ones.

**THE SECOND SURFACE, and why it is part of this entry.** The dead path was not only in code: 31
controller-state files carried `~/.codex2`. Graded by HOW each line is consumed (not by the string),
only the live *recipe* files were hazards -- `CODEX_HOME_REVIEW=`/`CODEX_HOME_LUNA=` are READ by the
wrapper and inherited as its input (a hard `exit 2`), and a direct `codex exec` bypasses the wrapper
altogether; a bare `CODEX_HOME=` fed TO the wrapper is inert because the wrapper overrides it. Repointed:
`cmru/STATE.md:143`, `hostobs/STATE.md:123`, `platform/HANDOFF.md:886,1038,1056,1142,1163` (5 edits, 3
files, token only). Everything else -- archives, frozen decision logs, dated successor snapshots
(verified OLDER than their role STATE, so not live), `edge/HANDOVER.md` (the reader calls it "legacy and
unread"), `c5/HANDOFF.md` (not a readable role) -- stays as history. Record:
`.controller-state/harness-audit/ROLE-STATE-MIGRATION.md`.

**Witness:** a fixture home with NO `auth.json` must make the route resolution REFUSE naming the variable;
a home WITH auth must launch. Both arms measured green under the guard; the guard itself proved its
value by refusing 7 fixtures that had modelled nonexistent homes.

**Related:** CTL-223 (the `seq` marker work landed on the same head), memory
`harness-home-encodes-provider-account` (a HOME encodes (provider, account); the provider is declared by
the registry, the home only supplies credentials), memory
`new-validation-grep-the-variable-not-the-old-value` (this change's own costliest lesson).

## CTL-227 — self-compact "did not work out of the box" for a `ctl -H claude start --new` session
**status:** OPEN · **sev:** HIGH · **area:** controller self-compaction · **filed:** 2026-12-25 (operator, live session)

**Report (operator, verbatim):** "i have started you with `scripts/controller/ctl -H claude start --account
opendesign:volker --new --name vbpub-harness-audit --cwd /workspaces/vbpub` , apparently self-compact didnt
work out of the box for you."

**Measured on that session (`bc079ddf-...`, pane `%74`):** the pane exported `CTX_ROLE=harness-audit`
(both carriers absent->derived), a new session dir `.controller-state/sessions/bc079ddf-.../` was created
with only `briefs/ compact/ reviews/ role runs/` (NO STATE.md, not in `index.tsv`, which still names the
PREVIOUS session `9dc103db-...` for `harness-audit`), and `$HOME/controller/compact-receipts/%74.json` DOES
NOT EXIST (never written). The context hook DID emit its advisory reminders at 200k and 250k (seen in the
transcript). Open question to measure: whether `ctl compact --self` actually refused here (no pane receipt,
role/base resolution via the role dir vs. unregistered session dir) or whether the "out of the box" gap is
that pressure reminders are advisory only until 300k and nothing auto-invokes the compact. CHECK: run the
verb on a fresh-start session fixture and record its receipt; a self-compact that needs hand-held setup is
the defect.

**Related:** CTL-181 (`ctl compact --self` exists), AGC-37 (atomic `--spec`), the 200k/250k advisory ladder.

## CTL-228 — the handover skill was loaded at 250k and 70 further tool calls ran before compacting
**status:** OPEN · **sev:** MEDIUM · **area:** controller discipline / hook · **filed:** 2026-12-25 (operator)

**Report (operator):** "and now you used (how many?) tool calls since you loaded the `controller-handover`
skill. both are things [for] the backlog. and then self-compact"

**Measured:** transcript tool_use index of the `Skill(controller-handover)` call = 191; total tool_use at
filing = 262, so **70 tool calls** after loading the skill before the compaction call (the skill itself is
counted at 191). The skill was loaded at the 250k reminder; the hook's next forced threshold is 300k, so
~60 calls remained advisory-only. This is a MEASURED behaviour gap, not just discipline: after the skill is
loaded the controller should compact AT ONCE -- either the hook should treat "handover skill loaded" as the
boundary and force the compact, or the skill text should say "the NEXT tool call is the compact call".
Witness: the 70-call count above.

## CTL-229 — no skill or hook teaches `ctl compact --self`, so a fresh controller session cannot discover self-compact
**status:** OPEN · **sev:** MEDIUM · **area:** controller handover / skills / hook · **filed:** 2026-12-25 (operator question, answered live)

**Operator wording (verbatim):** "is there a skill that teaches a claude session how to self-compact i can use safely now?
otherwise, what should i manually prompt in a session to teach self-compact and resume?"

**Measured (2026-12-25, session `bc079ddf` = pane `%74`, role `harness-audit`):** (1) No skill in
`~/.claude/skills` or `agctl/src/agctl/skills` documents the `--self` flow: `controller-handover` names
`ctl compact --spec` (the other-session form) and never `--self`; `controller-onboarding` has a single
`--self` bullet with no `--pane`/`--keep`/`--spec` recipe; (2) the 200k/250k advisory text emitted by
`ctx-hooks.py` names `--spec`, not `--self`; (3) the working form, proven end-to-end in the same session, is ONE
call: `ctl compact --self --pane "$TMUX_PANE" --state-dir .controller-state/<role> --role <role> --guidance
compact-guidance.txt --prompt compact-prompt.txt --keep 'marker-prefix:## <heading>' --spec - < payload`, then END
THE TURN -- the detached helper types `/compact`, waits for `$HOME/controller/compact-receipts/<pane>.json`
(SessionStart(compact)), then types the resume prompt. Receipts: 19:02:02Z start, 19:02:14Z bare `/compact`,
19:03:22Z receipt `%74.json`, 19:03:44Z resume prompt sent, resumed at 38k.

**Why it matters:** a controller at 250k that only knows `--spec` has to write the handover block by hand
(which CTL-157 forbids) or stall; the operator had to paste the recipe. **Fix:** add a forwarded
`ctl compact --self` section to `controller-handover` (the one-call form, `--keep` selectors, end-the-turn,
receipt wait) and have `ctx-hooks.py`'s advisory name `--self`; keep `--spec` for other-session restarts.

**Related:** CTL-227 (out-of-box self-compact), CTL-228 (skill load is the boundary), CTL-181 (`--self` exists),
`scripts/controller/h-claude-compact.sh`.

## CTL-230 — DEC-011 scoped mutation: per-build runs judge only mutants on CHANGED files; full 669 only at release; baseline is LOCAL main

**Status:** MERGED 2026-12-25 (`40e26ce07` merge of `mutation-scope-20261225`; anchor retarget `5de896a82`); suite verification on the merged head is OWED · **severity:** major (the 43–50 min suite blocks every build; unscoped runs hide when a change has no witness) · **area:** controller test suite / mutation runner

**Delivered (implementer K, 4 commits `fceb710ce`, `52b3033ce`, `1c9539c81`, `ad04e0c16` + sync `6af3d4727` + retarget `5de896a82`):** `mutate-sources.py` shared `source_in_scope()`/`claim_mutant()` in `mutant()` + all 17 direct stagers; `CONTROLLER_MUTATION_SCOPE=auto` diffs LOCAL main (worktree `merge-base HEAD main`), path lists select files/dirs, symlinks normalized via `.resolve()`, unknown values exit loud; `$root/mutation-manifest.tsv` 688 rows unscoped all in-scope; exact `SKIPPED (out of scope: <source>)` per skipped source; `mutation-runner.sh` skips manifest-skipped checks, `MUTATION_RUNNER_SKIPPED_COUNT`, SUMMARY `skipped=%s` (PASS and FAIL) not counted in `checks=`; `test-suite-coverage.sh` manifest completeness/resolution guard + under `auto` every changed production file must own ≥1 mutant (RED proofs in `test-mutation-runner.sh`); `run-suite.sh` default stays unscoped. Witnesses: skip line, auto, worktree merge-base, coverage RED. Caveats: variant-directory manifest rows end with `/`; hook mutant registrations fixed to staged `…/hooks/` paths; 2 pre-existing orphan registrations (`pi-review-tools-wide`, `review-adjudicate-any-outcome-clean`) have no staged mutant at HEAD (out of brief scope); 73 production files have no mutant yet, so auto scope on a branch touching one fails the guard by design.

**Operator wording (verbatim):** *"agreed, ` Run the mutant subset matching the files you changed on every build, and the full 669 only at release` - make that policy and change our setup so this works, what do we need to do?"* and on the baseline: *"scope is against local main, not origin. or when in worktree: local commit against what the worktree branched from main. / agreed on the output"*

**Contract (binding, DEC-011):**
- `CONTROLLER_MUTATION_SCOPE=<paths|auto>`; `auto` = `git diff --name-only` against **LOCAL `main`** (never `origin/main`); in a worktree the baseline is `merge-base HEAD main`.
- Run only mutants whose target matches changed files on every build; the full 669 only at release.
- Unselected mutants print exactly `SKIPPED (out of scope: <file>)` and are counted **SEPARATELY**; the SUMMARY carries the skip count so `checks=` never implies coverage it did not have. Suite PASSES with skips.
- `[lanes.suite]` in `scripts/controller/run-gate.toml` stays **UNSCOPED** (gate/release keeps all 669).
- A guard in `scripts/controller/tests/test-suite-coverage.sh` asserts every mutant target resolves AND every CHANGED production file has ≥1 mutant, or scope silently shrinks coverage.

**Scope (line-exact at 6e9dfe7ed; measured in `.controller-state/harness-audit/PREP-next-items-20261225.md` §3):**
- `scripts/controller/tests/mutate-sources.py`: only arg is root `sys.argv[1]`; no manifest/list mode. Central mutator `mutant()` :107-132, but 17 helpers stage directly via `repo / source` (account_helper_mutant :60, wrapper_mutant :79, pi_ctl_mutant :146, pi_ctl_bridge_mutant :160, mutation_runner_mutant :178, pi_review_mutant :231, pi_review_argv_mutant :278, pi_review_lib_mutant :298, remote_gate_with_lib_mutant :535, hx_with_lib_mutant :544, codex_wrapper_with_lib_mutant :705, gate_with_lib_mutant :1087, pi_wrapper_with_config_mutant :1412, pi_wrapper_with_lib_mutant :1442, queue_with_lib_variant :2359, resume_socket_variant :2416, doctor_with_lib_mutant :2541). Need ONE shared scope predicate + recorder called from `mutant()` AND every helper; emit a manifest (e.g. `$root/mutation-manifest.tsv`: staged path, source, status) so `test-mutations.sh`/the coverage guard can read it. **Symlink trap:** `mutant()` sources `codex-impl.sh`/`pi-impl.sh` (symlinks → `h-codex-job.sh`/`h-pi-job.sh`); `git diff --name-only` names the REAL file, so normalize with `.resolve()` when matching.
- `scripts/controller/tests/test-mutations.sh`: setup :21-30 (SCRIPT_DIR :21, REPO_ROOT :22, ROOT :23, mutation-runner.sh :28, `mutation_runner_init "$ROOT"` :29, `python3 mutate-sources.py "$ROOT"` :30); unmutated baselines :31-44; 669 `expect_killed`/`expect_assertion_killed_with_address_space_limit` registrations :47-853; existing skip precedent :796-799 (`SKIPPED: ctl-doctor-…` + continue); `mutation_runner_finish || exit $?` :854. :8-20 unsets ambient vars — do NOT unset `CONTROLLER_MUTATION_SCOPE`.
- `scripts/controller/tests/mutation-runner.sh`: choke point `mutation_runner_register_check` :592-657 (counters :602 :633 :650); `expect_killed` :659-668; `expect_assertion_killed_with_address_space_limit` :670-679; counter init :108-115 (add `MUTATION_RUNNER_SKIPPED_COUNT`); `mutation_runner_finish` :716-815; SUMMARY :804-813 (`checks=… reported=… killed=… elapsed_seconds=…`) — add `skipped=%s` and print the exact `SKIPPED (out of scope: <file>)` line.
- `scripts/controller/tests/run-suite.sh`: :250 test-mutation-runner.sh, :253 test-mutations.sh, :8-10 unsets ambient vars. Default UNSCOPED (so `[lanes.suite]`/release keep 669); scope comes only from the env var a per-build controller sets.
- `scripts/controller/tests/test-suite-coverage.sh` (:1-77): add section before PASS :77 asserting (a) every manifest mutant source resolves and matches `mutate-sources.py` staging, (b) every changed production file (same local-main/worktree baseline) has ≥1 mutant — fail naming the file. Runs unscoped from run-suite.sh:245.

**Witnesses this entry must ship:** `auto` picks changed files vs local main; worktree baseline `merge-base HEAD main`; exact `SKIPPED (out of scope: <file>)` text; skip's own SUMMARY count; unscoped mode still registers 669; coverage guard reds when a changed file has no mutant.

**Related:** DEC-011, DEC-007 (mutation coverage discipline), DEC-005 (honest counts); `PREP-next-items-20261225.md` §3.

## CTL-231 — model ids literal in SCRIPTS (operator rule: a model id lives in CONFIG, read it and never carry the literal)

**Status:** MERGED 2026-12-25 (`efc5081d0` merge of `ctl231-model-ids-20261225`, commits `69145f33e`, `a51449522`, `71400dd9c`) — docs follow-up in CTL-235 · **severity:** medium (silent drift when the id changes) · **area:** controller config / launcher scripts / agctl

**Delivered (implementer M):** `.env.controller` gains `CODEX_MODEL_LUNA=gpt-6-luna`, `CODEX_MODEL_SOL=gpt-6-sol`, `PI_SUB_MODEL=gpt-6-luna`; `h-codex-job.sh` luna/sol arms read `${CODEX_MODEL_LUNA:?}` / `${CODEX_MODEL_SOL:?}`; `h-pi-job.sh` subscription fallback `model=${PI_COROUTE_MODEL:-${pi_model:-${PI_SUB_MODEL:?…}}}`; witnesses `check_codex_model_config` (test-wrappers.sh: config value reaches argv, invented-value discrimination arms, mutilated-config refusal exit 1 naming the variable, codex never runs) and `check_subscription_route` (test-pi-impl.sh, `PI_TEST_FOCUS=subscription-route`: config fallback, discrimination, missing-key refusal, `PI_COROUTE_MODEL` override). Targeted tests PASS on merged head: test-codex-parity, test-wrappers, pi subscription focus. Not done: CONFIGURATION.md key table + README route rows still name gpt-6-luna/sol as script defaults (docs follow-up, CTL-235).

**Rule (operator 2026-12-25, verbatim):** a model id lives in CONFIG only — scripts must READ it, never carry the literal; a literal in a script is a second source that drifts silently when the id changes.

**Measured whole-token scan at HEAD (see `PREP-next-items-20261225.md` §2):** non-test production script hits for the DeepSeek id = 2 files:
- `scripts/controller/lib.sh:1187` — the `case` arm in `trailer_shape_from_model()`; this maps a RECORDED run's model name and the old ids (`deepseek-v4.1-flash`, `…-flash-eco`) are recorded-run history — KEEP those as historical literals (the live id is read from `${PI_MODEL:?}` / prefix match).
- `mdt-cockpit/customization/claude-od:41` (help), `:112`, `:196` (refusals), `:88` (comment) — **FIXED by HA-44** (reads settings.json `env.ANTHROPIC_MODEL`, commit `16a25a524`).
- Everything else is test fixtures, config (`scripts/controller/.env.controller`, `agctl/src/agctl/routes.defaults.toml`, `model-defaults.json`, `context-policy.json`), or docs.

**Remaining same defect class, DIFFERENT tokens (the work this entry tracks):**
- `scripts/controller/h-codex-job.sh:283` `default_model=gpt-6-luna`, `:289` `gpt-6-sol` — script defaults; config has no `CODEX_MODEL_LUNA`/`CODEX_MODEL_SOL` keys yet.
- `scripts/controller/h-pi-job.sh:1464` `model=${PI_COROUTE_MODEL:-${pi_model:-gpt-6-luna}}` — script default; no `PI_SUB_MODEL` key yet.
- `scripts/controller/lib.sh:1164,1165,1168,1181,1182`, `job-check.sh:135`, `h-claude-job.sh:168` — commit-trailer/audit vocabulary (identity, not a launch default; keep out of config READ scope).
- `agctl/src/agctl/cli.py:1092` (example), `agctl/src/agctl/pi_rpc.py:7` (docstring example) — examples, optional.

**Fix:** move the gpt-6 luna/sol defaults into `.env.controller` (or `agctl` config toml) and make the three launchers read them with `${VAR:?}` like the other routes already do (`h-codex-job.sh:306,314`, `h-pi-job.sh:1341`, `h-claude-job.sh:159`, `h-opencode-job.sh:33`, `pi-ctl-launch.sh:179`).

**Related:** DEC-014 (rename rule), HA-43, HA-44, memory `model-id-lives-in-config-not-scripts`.

## CTL-232 — claude-window.sh readiness probe false alarm: reports "did not show its prompt box within N s" for an opendesign pane that DID come up ready

**Status:** MERGED 2026-12-26 (`19ae76466` merge of `ctl232-window-readiness-20261226`, 3 commits) — readiness probe normalises the NBSP prompt row and timeout classifies busy/box-visible state; suite f6f3997d9 PASS 669/669 · **severity:** minor (false failure signal during worker launches) · **area:** controller launcher readiness probe

**Measured (2026-12-25, launching implementer panes on `opendesign:volker`):** `scripts/controller/claude-window.sh` printed `ERROR: the claude pane %NN did not show its prompt box within 30 s; the pane is left open and readable` for volker panes that did come up with the prompt box (capture showed the prompt box shortly after). The readiness loop (:184-205) looks for `❯` (or `>` / `│`) on a line with no text and a `────` rule directly below, and excludes frames containing `esc to interrupt`; on the volker account the startup banner/placeholders (e.g. `❯ Try …` or a tip line / login status) likely fail that structural check until the first redraw.

**Fix direction:** widen the structural probe (tolerate a placeholder/status line after the prompt glyph, or retry after a re-capture), or change the error wording to say the pane may still be settling. Captured evidence is in STATE-archive / WORKER-HARNESSES-HOWTO.md note.

**Related:** `scripts/controller/docs/WORKER-HARNESSES-HOWTO.md` §1 note; CTL-164 readiness probe history.

## CTL-233 — DEC-018 DECISIONS.md front-matter WRITER missing (reader half exists, nothing declares decisions-order)

**Status:** MERGED 2026-12-26 (`3aef36203` merge of `decisions-fm-layout-20261226`, commit `2d874a3a3`) — migration of the 8 live DECISIONS.md files DONE 2026-12-26 (all 13 roles incl. peer) · **severity:** major (the reader's declared decisions-order can never fire; live DECISIONS.md files stay order-inferred) · **area:** controller state verbs / resume-read

**Delivered (implementer O):** `ctl decisions declare --state-dir DIR [--decisions NAME] --order descending|ascending [--remove-front-matter]` in `ctl-decisions.py`: add block at offset 0 losslessly (block + one blank line + body; `--remove-front-matter` restores the exact pre-add bytes, sha-equal), re-declare rewrites ONLY the decisions-order line (same value = refusal nothing to do), malformed/wrong-title block refused, `--order`/`--remove-front-matter` rejected on `show`/`archive`. `plan_archive_entries` keeps the block as first bytes across rotations (entry matching and pointer operate on the body; archive never receives block bytes). Witnesses: test-ctl-decisions.py (+5 tests: add/remove sha, re-declare one-line, archive-with-block, refusals, reader end-to-end), test-resume-read.sh (+36 lines declare-written arms). Design doc §2/§5 names the verb. Merged-head PASS: test-ctl-decisions.py + test-ctl-state-edit.py (47), test-ctl-compact.py (166 total), test-resume-read.sh.
**Remaining (follow-up):** migrate the 8 live DECISIONS.md files with `ctl decisions declare --state-dir <served base> --order …` (measured orders: ciu, harness-audit/bc079ddf, truenas, wp-aio, bd4e7b45 descending; hostobs ascending; rustdesk ambiguous DEC-001,003,006 — controller judgement; role-dir vs session-dir base per `compact_write_base`).

**Measured at `ed805d732` (L's merge):** `ctl-compact.py` has `render_decisions_front_matter(order="descending")` and the resume-read.sh `decisions_slice` consumer reads `decisions-order`, but the renderer has NO CALLER and no verb accepts `--declare-order` for DECISIONS (only `ctl state edit --declare-order` for STATE writes a `state-order` block). Live DECISIONS.md files carry no front-matter block: ciu, harness-audit, rustdesk, truenas, wp-aio, sessions/bc079ddf, sessions/bd4e7b45, sessions/vbpub-hostobs (all measured newest-first). Peer `nginx-mariadb-cx` flagged the same gap.

**Fix direction:** add the writer side — a verb (extend `ctl state edit` with a decisions selector, or a `ctl decisions --declare-order`) that adds `# ── DECISIONS front-matter (written by ctl; do not edit) ──` with `decisions-order: descending|ascending` at the first bytes (≤2 KB, same block shape as STATE), then migrate the 8 live DECISIONS.md files. Do not hand-edit the files: the block must be written by a tool so `ctl` re-emits it.

**Related:** DEC-018 design `docs/design/agctl/DECISION-state-front-matter-20261225.md`; CTL-234 (state-layout gap); `resume-read.sh` `decisions_slice`.

## CTL-234 — `state-layout` declaration gap for blockless standing roles

**Status:** MERGED 2026-12-26 (`3aef36203` merge of `decisions-fm-layout-20261226`, commit `2d874a3a3`) — layout correction of the 3 blockless standing roles (core, rollback, wp-aio) DONE 2026-12-26 · **severity:** minor (advisory only; standing detection still serves both ends) · **area:** ctl-state-edit / DEC-018 migration

**Delivered (implementer O):** `ctl state edit --declare-layout log|flat|standing+log`: accepted alone on a block-present file (replaces only the layout value in the re-emitted block; same value = refusal "nothing to do"); with `--declare-order` on a blockless file it is the layout the added block carries; content ops keep the existing layout unless the flag is given; refused with `--remove-front-matter`; invalid block still refused by `state_front_matter`. Receipt names the layout. Witnesses in test-ctl-state-edit.py (+4 tests). Merged-head PASS: test-ctl-state-edit.py + test-ctl-decisions.py (47). Library change in `ctl-compact.py` `state_front_matter_for_result(order, seq, fm, layout=None)`.
**Remaining (follow-up):** `ctl state edit --state-dir .controller-state/<role> --plan --declare-layout standing+log` then `--apply <sha> --declare-layout standing+log` for core, rollback (note: rollback's served base is the session dir `sessions/bd4e7b45-…`), wp-aio.

## CTL-235 — CTL-231 docs follow-up: CONFIGURATION.md key table + README route rows still name gpt-6-luna/sol as script defaults

**Status:** MERGED 2026-12-26 (`ce110dab8` merge of `ctl227-py-config-20261225`, commits `e20e5ea88` fix + `833ceb36d` docs) · **severity:** minor (docs drift) · **area:** controller docs

**Delivered (implementer N):** `scripts/controller/docs/CONFIGURATION.md` key table lists `CODEX_MODEL_LUNA`, `CODEX_MODEL_SOL`, `PI_SUB_MODEL` (the `${VAR:?}` refusal, per-launch override note, precedence PI_COROUTE_MODEL > settings.json defaultModel > PI_SUB_MODEL); migration table CODEX_ROUTE row names the config keys instead of `CTL_MODEL_JOB_OPENAI=gpt-6-luna`; `scripts/controller/README.md` subscription paragraph + route table rows show the config key and its current shipped value; `AGENTS.md` route rows show `CODEX_MODEL_LUNA` (currently `gpt-6-luna`) / `CODEX_REVIEW_MODEL` (currently `gpt-6-sol`). Same branch fixes the pre-existing `test-config-centralized.sh` finding from CTL-227: `pi-ctl/core.mjs:2137` now `spawnSync("python3", …)` (literal, no `env.PYTHON ?? "python3"`). Merged-head PASS: test-config-centralized (0 findings, 0 exceptions, no dead config key), test-controller-config, test-codex-parity, test-ctl-limits, test-pi-prime-parity, pi-ctl core 51/51, test-wrappers. Suite verdict owed.

## CTL-236 — harness is coupled to the operational role: `ctl -H codex start` is the implementer `codex-tmux.sh` path, so no Codex controller can be started

**State:** FIXED (implementer U1, 2026-12-28; see Delivered below) · **Severity:** high (a harness cannot run a controller role; decoupling is an architecture requirement) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl:220-227` (`start` codex → `codex-tmux.sh`), `scripts/controller/ctl:238-240` (`resume` refuses codex), `scripts/controller/codex-tmux.sh` (implementer TUI path, takes `<window> <workdir> <brief> [model]`), `scripts/controller/claude-window.sh`, `scripts/controller/pi-ctl-launch.sh`, AGC-84 (handle placement), AGC-6 (harness adapters), CTL-196

**Operator wording (verbatim, 2026-12-28):** "`codex remains the codex-tmux implementer path, not a controller harness.` - choice of harness must be decoupled from the role, so using codex should also work for a controller."

**Problem.** `ctl -H codex start` dispatches to `codex-tmux.sh`, which takes positional implementer arguments (`<window-name> <workdir> <brief-file> [model]`) and never prepares a topic, PRIME, session or registration — so `starting a Codex controller is impossible through `ctl`, while Claude and Pi both have controller launchers (`claude-window.sh`, `pi-ctl-launch.sh`). The harness/role pairing is hardcoded in the `case $harness` dispatch instead of a capability table (harness × role × launch mode).

**Wanted.** Decouple harness from role: one resolved launch spec `(topic, operational role, harness, provider, account, model, effort, pane target)` with a Codex controller adapter that starts a Codex TUI session bound to a topic (`--topic`, `--new-window`/`--pane`, `--prose-from` as far as the Codex composer allows, registration after readiness) beside the existing Codex implementer/reviewer path; update `ctl harness` capability table and help text; tests with a fake codex binary. Part of AGC-84's placement work (or a Codex controller adapter modelled on `agctl.harnesses.pi`).

**Delivered (implementer U1, 2026-12-28):** New `scripts/controller/codex-window.sh` — a topic-bound Codex TUI controller launcher (reuses the codex-tmux composer/remain-on-exit geometry with NO brief paste): `ctl-start.py prepare` for STATE/PRIME/session dir, pane env `RESUME_READ_STATE`, `CTX_STATE_DIR`, `CTL_SESSION_DIR`, `CTL_SESSION_ID`, `CTX_TOPIC`, `CTL_REGISTER_DEFERRED=1`; `CODEX_HOME` from `account-home.py` (account from `--account`/`CTL_ACCOUNT_WINDOW_OPENAI`), model from `--model`/`CTL_MODEL_WINDOW_OPENAI`, optional `--effort`; waits for the composer (`›` row, busy/sign-in/exit-3 classes), commits registration AFTER readiness, pastes `--prose-from` seed UNSENT after commit; pane targeting is the claude-window contract (current pane with detached waiter, `--pane`, `--new-window`, `--ignore-tmux` with loud non-commit warning; live pane refused). `ctl` dispatch: `-H codex start` → `codex-window.sh`; `-H codex job/review` unchanged; `-H codex resume` refuses honestly naming `--prose-from` (the codex CLI accepts no launch-time session id); `ctl harness` table already showed codex `pane yes resume no job yes review yes` and its derivation test + help text updated. New config key `CTL_CODEX_WINDOW_READY_SECONDS` (`.env.controller`, `pane.codex_ready_seconds` in `agctl/src/agctl/controller.defaults.toml`, `controller-key-map.toml`, `controller_config.py` schema). New witness `scripts/controller/tests/test-codex-window.sh` (fake tmux+codex; no live generation) registered in `run-suite.sh` and shellcheck list; four mutants in `mutate-sources.py` + `test-mutations.sh` (busy-frame, commit-skipped, live-pane, ignore-tmux+prose). Docs: `docs/design/agctl/DESIGN.md` §13.6/§14.5, `agctl/docs/HARNESSES.md`, `scripts/controller/README.md`, `scripts/controller/docs/WORKER-HARNESSES-HOWTO.md`, `agctl/src/agctl/skills/controller-self-compact/SKILL.md` (codex uses `ctl compact --self --no-resume` save path + fresh `--prose-from` session), `DECISION-2026-12-27-ctl-start-resume-topic.md` superseded note.
**Role/harness matrix (CTL-236):** controller start supported on pi (`pi-ctl-launch.sh`), claude (`claude-window.sh`), codex (`codex-window.sh`); controller resume supported on pi and claude, NOT codex (fresh `--prose-from` session is the successor path); implementer/reviewer jobs supported on pi (`pi-impl.sh`/`pi-review.sh`), codex (`codex-impl.sh`/`codex-review.sh`), claude (`h-claude-job.sh`/`h-claude-review.sh`); opencode start/resume refused (job removed). agctl `harnesses/codex.py` stays `supported=False` (capability-only; the shell launcher owns codex controller placement, no agctl placement transport exists).
**Known limit:** a codex controller has no context-pressure notes (`ctx-hooks.py` are Claude Code hooks) and no in-harness `/compact`; self-compaction is the documented `ctl compact --self --no-resume` save path + fresh session.

## CTL-237 — `ctl -H claude start --new-window --prose-from <old>` starts with composer text `❯ harness-audit` instead of the fenced seed-prose block

**State:** open (operator 2026-12-28, live session `03075631-a9f7-4896-8d69-8737984f098a`) · **Severity:** high (a successor session is launched without its prose readback; the operator has to re-explain everything) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/claude-window.sh:424-451` (prose only reaches `ctl-start.py prepare` under `explicit_topic == 1`), `scripts/controller/ctl-start.py:448-472` (`prose_block`/`build_prose`), `scripts/controller/ctl-start.py:569-570`, `scripts/controller/claude-window.sh:308-313` (`carrier_topic`), `scripts/controller/ctl-start.py` (`prepare` requires a topic)

**Measured (2026-12-28).** The operator invoked `scripts/controller/ctl -H claude start --new-window --account opendesign:github2 --prose-from b0dacccd-8625-4619-9d3d-20b7a28b51be harness-audit`; receipt `process-started topic=- pane=%128 mode=fresh session_id=-`; the started Claude composer contained only `❯ harness-audit` — no prose block was pasted. The old session's seed prose existed (`seed-prose.md` 2,861 B in the launcher-provided session dir) but the new session's first user message was just the positional arg.

**Root cause (read at 21a9cb7d8..a98332849).** In `claude-window.sh`, `--prose-from` is consumed only inside the `if [[ $explicit_topic == 1 ]]` arm (`prep_args=(prepare --topic …)`); with no `--topic` and no `CTX_TOPIC` carrier, `carrier_topic` stays empty, `mode_label=fresh`, and `harness_args` receives the positional `harness-audit` (the topic was passed positionally; `claude-window.sh:134-135` forwards unknown args to the harness). `ctl-start.py prepare` also requires `--topic` (`ctl-start.py:568-570`), so `--prose-from` cannot be honoured without a topic. Net effect: a `start --new-window --prose-from ID <topic>` invocation silently drops the prose and types the bare topic name as the first prompt.

**Wanted.** Decide the contract: either `--prose-from` requires `--topic` (refuse loudly, exit 2, naming the missing `--topic`; never a silent drop), or a single positional `<topic>` word is accepted as the topic for `ctl start` (like `claude-window.sh`'s carrier shapes: `CTX_TOPIC` or `--name vbpub-<topic>`) and then prepare+commit+paste all run. Never forward the topic name into the harness as a positional arg when it is intended as the topic. Add a witness in `test-claude-window.sh` for `start --prose-from` without `--topic` (must refuse, or seed + paste). Also check whether the prose in `seed-prose.md` landed UNPASTED in the session dir but was never read back by the successor (the operator-facing fix is to re-paste the existing `seed-prose.md`).

## CTL-238 — provider/account/model/effort is chosen by launcher defaults, not by session limits: no limit-aware picker is wired into `ctl start` / `ctl job` (operator wants next-expiring fit, with overrides)

**State:** FIXED 2026-12-28 (slices 1, 2, 3, 4a, 4b, 5; commits `57d0de69c` slice 1, `c7fa0a75f` slice 2, `049f5d545` slice 3, `2e88f8035` slice 4a, `460d61046` slice 4b, docs in the same series) · **Severity:** medium (operator had to pass `--account opendesign:github2` after the default account hit API 402) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/ctl-limits.sh` (read-only limits reader, Codex routes only), `scripts/controller/opendesign-accounts.py` (`pick_available`, `ensure_catalog_safe`), `scripts/controller/account-home.py` (`model-defaults.json` labels), `scripts/controller/.env.controller` (`CTL_PICK=on`, `CTL_ACCOUNT_WINDOW_*` defaults), `agctl/src/agctl/selection.py` + `agctl select` (deterministic selector, AGC-12, read-only), `docs/design/agctl/DESIGN.md` §16 (the picker contract), `scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md` (P3/P5/P6/P7 plan), AGC-12, CTL-42, CTL-147

**Delivered.** (1) `agctl/src/agctl/selection.defaults.toml` (slice 1, `57d0de69c`) ships the `[[selection]]` policies a fresh install runs on when `agctl.toml` declares none — `controller` → `od-eco`/`od-eco-github2`, `implementer` → `impl-github2-luna`/`impl-volker-luna`, `reviewer`/`series-reviewer` → `review-sol`; `routes.defaults.toml` gained `od-eco-github2` and `impl-volker-luna`. (2) `agctl limits --from-shell <file> [--json]` (slice 2, `c7fa0a75f`) is the pure `ctl-limits.sh --json` → `agctl-limits/1` document join (`agctl/src/agctl/limits_shell.py`), attribution by `auth_home`, renewed windows carried honestly, never probes. (3) `scripts/controller/ctl-pick.py` + `ctl pick` (slice 3, `049f5d545`) is the deterministic, probe-free picker: `AGCTL_LIMITS_JSON` test seam, exit 0/2, JSON or `receipt: pick role=… route=… account=… model=… effort=… source=… reason=…`, explicit overrides honoured and explained. (4) Wiring: `pi-ctl-launch.sh` (`--fresh`) and `claude-window.sh` (controller `start`) pick on fresh starts with no caller route key (slice 4a, `2e88f8035`); `h-pi-job.sh`, `h-codex-job.sh` and `h-claude-job.sh` pick on fresh job/review launches through `lib.sh` `controller_pick_query` (slice 4b, `460d61046`): `CTL_PICK=on` required, `mode=new` only (a resume never re-picks), caller-origin keys via `agent_role_origin` skip (so the review wrappers' exported route values skip automatically), per-wrapper account→route mapping, one explanation line + static-default fallback on a picker refusal, `CTL_PICK=off` keeps the static defaults. (5) Docs: DESIGN §16, `agctl/README.md`, `agctl/docs/{DESIGN-GUIDE,CONSUMERS}.md`, `scripts/controller/README.md`, `scripts/controller/docs/CONFIGURATION.md` `CTL_PICK` key. Witnesses: `agctl/tests/test_cli_and_config.py`, `agctl/tests/test_limits_shell.py`, `scripts/controller/tests/test-ctl-pick.sh`, `test-ctl-pick-jobs.sh`, `test-claude-window.sh`, `test-pi-ctl.sh`.

**Intentionally out of scope / documented limits.** (a) The `review-sol` divergence (2026-12-28: `routes.defaults.toml` `gpt-6.2-sol`/`medium` vs `.env.controller` `CODEX_MODEL_SOL=gpt-6-sol`/`CODEX_REVIEW_EFFORT=xhigh`) was RESOLVED 2026-12-29 by `a410f9f59`/merge `612037945` (operator ruling): both configs now state `gpt-6.2-sol`/`medium`, `h-codex-job.sh` reads the sol effort from `CODEX_REVIEW_EFFORT`, and the codex job wrapper prints the divergence line only when a picked pair actually differs from the configured default. (b) `selection.Hint` (`blocked_until_epoch`) is not used in ranking (documented in DESIGN §16.2); Open Design local block state stays a hint, not a percentage. (c) `h-claude-job.sh` keeps its static default under the shipped policies because no shipped policy admits an anthropic route. (d) `codex-window.sh` (CTL-236 controller launcher) is not wired; controller starts through `ctl -H codex start` are CTL-236's scope.

**Operator wording (verbatim, 2026-12-28):** "how is provider/account/model/effort chosen? agctl should check session limits and chose the next expiring provider/account fit for the task (should work for a running session where a controller needs a implementer as well, allow overrides of course. probably already in backlog). i had to use `--account opendesign:github2` to make it work now."

**Problem.** The selector exists (`agctl select`, `selection.py`, `[[selection]]` policy; `agctl limits` is not implemented; Open Design `window_end_epoch`/`CONTROLLER_OD_PREFER_EXPIRING` is an optional hint), but the live `ctl` launchers do not call it: `claude-window.sh`/`pi-ctl-launch.sh` default to `CTL_ACCOUNT_WINDOW_CLAUDE=/OPENAI` config defaults, `h-*-job` pick their own routes, and the read-only limits reader only covers 4 Codex routes. Unknown/stale allowance classification (AGC-12 operator decision "hint/measured/unknown") is not applied at launch.

**Wanted.** Wire the deterministic selector into the launch path for controller and worker (implementer) launches: eligibility (enabled harness pair, effort floor, credential ready, account not authoritatively unavailable), rank by earliest usable reset inside the suitability class, `unknown` labelled (never a refusal), explicit override flags (`--account`, `--model`, `--effort`, `--hint`) honoured and explained, applied for a controller launching an implementer from a running session too; per P3/P5/P6/P7 of the route-selection plan. Operator policy "resets first" is within an accepted suitability class, and Open Design's local `blocked_until` stays an ordering hint with the provider 402 authoritative.

## CTL-239 — exiting the harness leaves the tmux pane dead instead of returning to the previous shell

**State:** FIXED 2026-12-28 (`c92abc81a`, merged `259cb7979`; `codex-window.sh` hook follow-up `4fbea29a5` merged) · **Severity:** medium (operator loses the shell; pane must be respawned by hand) · **Owner:** vbpub-agctl · **Links:** `scripts/controller/claude-window.sh:388, 508, 530, 541` (`tmux set-option -w remain-on-exit on`, `respawn-pane -k … claude`), `scripts/controller/pi-ctl-launch.sh:549, 768, 787, 799`, `scripts/controller/codex-tmux.sh`, AGC-22 (pane survives harness; closed 2026-12-14 with remain-on-exit only), `scripts/controller/tests/test-claude-window.sh:42-43` (`#{pane_dead}`)

**Operator wording (verbatim, 2026-12-28):** "the current pane is used (ok), but on exiting the harness, the pane/shell is dead, instead of just returning to the previous shell"

**Problem.** Every pane starter sets `remain-on-exit on` and replaces the pane's process with the harness (`respawn-pane -k … <harness>`); when the harness exits, tmux marks the pane `pane_dead=1` and keeps the corpse. AGC-22 accepted remain-on-exit as the "pane survives" answer, but the operator expects the pane to return to an interactive shell (a persistent shell wrapper that runs the harness as a child and exits back to the shell, or a pane-exit hook that respawns the shell). Also the launcher uses the *current* pane by default, so the operator's original shell is gone.

**Wanted.** A pane whose harness exits returns to a live shell (wrapper script `exec`-less launch: run harness, on exit print a note and exec `$SHELL`; or tmux `pane-exited`/`remain-on-exit` respawn hook), while keeping `pane_dead=1` observable for `ctl pane`/waiters during the transition; tests for a harness exiting and the pane being a usable shell again; document the contract (AGC-22 addendum) and keep the explicit `--pane %N` refusal rules. The `ctl` launcher should honour the operator's shell from `$SHELL` or configured shell command.

## CTL-240 — read-geometry helper `ctl-read-geometry.py` landed; bash bodies kept as fallback (AGC-84 R3)

**State:** DONE 2026-12-28 · **Severity:** info (architectural consolidation, no behaviour change) · **Area:** resume-read geometry / persistence

**Delivered.** `agctl/src/agctl/controller/persistence.py:state_base(state_dir, role, honour_exports=...)` (export-gated STATE-base predicate; write side stays `role_base`). `scripts/controller/ctl-read-geometry.py` (stdlib only, loads persistence by path): `state-dir <role> <state>`, `handoff <role> <state>`, `derive-topic <state>` print one path line (exit 0) or exit 2; `derive-topic` follows carriers (`AGCTL_TOPIC`, `CTX_TOPIC`, `PI_CTL_NAME`) -> `resolve_session` with `CTL_SESSION_ID`/`CLAUDE_CODE_SESSION_ID` (binding -> index row -> `topic` marker; `conflict` -> exit 2, never guessed; `absent` -> empty) -> cwd topic, and legacy `role` markers / `CTX_ROLE` stay ignored. `resume-read.sh` calls the helper where present and keeps its bash bodies byte-identical as the fallback when the helper is absent (deployed `flat/` copy) or exits nonzero. Witness: `tests/test-ctl-read-geometry.py` (wired in `run-suite.sh`, both ast list and invocation) + `test-resume-read.sh`; mutants `ctl-read-geometry-conflict-guessed` and `ctl-persistence-state-base-export-unowned` staged and killed; all 7 pre-existing `resume-read` mutants still killed. `test-resume-read.sh` does not change, main geometry unchanged (AGC-87 separate).

## CTL-241 — `ctl decisions` reports fold-candidates but no verb performs a fold (shrink the live entry to rule + pointer); `archive` refuses everything not retire-class

**State:** DONE 2026-12-29 (`236a1b66f`, merge `ea36f481d`) · **Severity:** minor (the file overflows its advisory cap; reader drops the oldest entries; nothing acts on a byte count) · **Area:** `scripts/controller/ctl-decisions.py` · **Owner:** vbpub-ctl

**Delivered (2026-12-29):** `ctl decisions fold <ID> --state-dir DIR --rule-file PATH` (or `-` stdin) — one named fold-candidate entry is replaced by its heading + status/date metadata + the controller-supplied rule + a `Pointer: folded to DECISIONS-archive.md by ctl decisions at <utc> (the exact original entry text is in DECISIONS-archive.md; resume-read.sh does not print the archive).` line; the full original entry text is appended to `DECISIONS-archive.md` first (same archive header convention as `archive`, archive first then live, no backup file); refusals leave both files byte-identical (unknown/duplicate id, keep entry, retire entry → archive, already folded, only entry, missing/empty rule file, rule carrying a heading or fold pointer); `classify()` gains `folded` (checked after retire) and `report()` counts gain `folded`; `archive` still refuses non-retire entries; witnesses in `tests/test-ctl-decisions.py` (11 new) and two mutants wired in `test-mutations.sh`. Controller-run on the harness-audit session DECISIONS.md 2026-12-29: DEC-015, DEC-018, DEC-011, DEC-010, DEC-001 folded (rule files `.controller-state/harness-audit/fold-rules-20261229/`); 28,368 B → 23,682 B; `show` counts: folded 5 / keep 17 / fold-candidate 0 / retire 0.

**Measured 2026-12-28 on the harness-audit session dir** (`.controller-state/sessions/03075631-a9f7-4896-8d69-8737984f098a/DECISIONS.md`, 28,368 B vs cap 4,000 / effective 3,835): `ctl decisions --state-dir <dir> show` reports `counts: keep 17, fold-candidate 5, retire 0` — DEC-015 (2131 B), DEC-018 (852 B), DEC-011 (2463 B), DEC-010 (2443 B), DEC-001 (1626 B). `ctl decisions --state-dir <dir> archive DEC-015` REFUSES: "DEC-015 is not retire-class (disposition: keep …)". Only an entry carrying `implemented-in:`/`revoked:`/`superseded-by:` or a retired `status:` rotates. The report's own fold-candidate reason says "folding is the controller's call (shrink the live entry to the rule plus a pointer); this report does not do it" — there is no verb to do the shrink, and the skill forbids hand-editing persistence files. So a reported fold-candidate cannot be acted on with any shipped verb.

**Wanted.** A fold operation for exactly ONE named entry: shrink the live `## DEC-NNN` entry to the rule + a pointer line to the canonical doc/artifact, preserving the full original text losslessly in `DECISIONS-archive.md` (or a fold archive) with the usual write order + refusal checks (unknown/ambiguous id, already-folded, leaves the file empty, name escapes the state dir). `ctl decisions` could accept `fold <ID>` (the controller supplies the shortened rule text by file, Ctl never authors content). Keep `archive`'s retire-class-only rule. Add witnesses + red-first cases in `scripts/controller/tests/test-ctl-decisions.py`; wire a mutant if a seam exists.

**Why it matters:** the research doc (`docs/design/agctl/RESEARCH-2026-12-26-resume-context-economics.md`) already names this class; without a verb the controller either hand-edits (forbidden) or carries a 28 KB file whose tail the reader silently omits.

## CTL-242 — `test-mutation-runner.sh` is RED at HEAD: scope fixtures do not copy `agctl/src`, which `mutate-sources.py` now unconditionally copies

**State:** FIXED 2026-12-28 (Step 7G `bf95fb899`, merged `15c01b286`) — re-measured 2026-12-29 at `13b3124a3`: `TMPDIR=/tmp/ha-ctl242-verify bash scripts/controller/tests/test-mutation-runner.sh` → `PASS mutation runner: ... and mutation scope` (rc 0). · **Severity:** major (the mutation scope witness cannot pass on main; a RED witness hides regressions in the scope guard) · **Area:** `scripts/controller/tests/test-mutation-runner.sh` · **Owner:** vbpub-ctl

**Measured 2026-12-28 at `0d3780076`:** `TMPDIR=/tmp/ha-tmp bash scripts/controller/tests/test-mutation-runner.sh` → `FAIL: auto scope staging failed`. Root cause: the scope fixtures (`for fixture in main-branch worktree-fixture` ~line 484, and `guard-fixture` / `guard-manifest-fixture` ~lines 541–590) copy only `scripts/controller` and `scripts/netcup/runner` into a temporary git repo; `scripts/controller/tests/mutate-sources.py` now unconditionally runs `shutil.copytree(repo / "agctl/src", root / "mutants/agctl/src")` (lines 211–213, 3064–3073 — added by `9d46e4f71`, merged `8a888f9b8` on 2026-12-28 03:12Z, AFTER the reviewed commit `0f6c16ab4` at 02:29Z). The fixture repo has no `agctl/src` → `FileNotFoundError`.

**Wanted.** Give each fixture repo a minimal honest `agctl/src` mirror (or copy the real `agctl/src` minus `__pycache__`), so the auto-scope / worktree / coverage-guard witnesses actually run. Fixed as part of Step 7G (`scripts/controller/tests/` finding-7 second-half brief) — verify `test-mutation-runner.sh` passes after merge.


## CTL-243 — `ctl compact --self` fold NO-OP path (`already_folded: true`) skips 7F's preamble pointer strip: a stacked STATE whose keep set equals the live sections never recovers through the compact verb

**State:** DONE 2026-12-29 (`598a906e8`, merge `2882361cb`) · **Severity:** minor (STATE carries stacked pointer lines; 7F's strip works but only when a real rotation occurs; a no-op fold leaves the stacking in place and the compact verb recommends nothing) · **Area:** `scripts/controller/ctl-compact.py` (`--self` fold bridge, both `_executor_self_fold` and the `--self` fold block) · **Owner:** vbpub-ctl

**Delivered (2026-12-29):** `ctl-compact.py` hoists one shared `PREAMBLE_POINTER_RE` (both wordings: `by ctl state rotate at` and `by ctl compact at`, anchored single line, no DOTALL) and strips unconditionally on the append path; `_strip_preamble_pointers` on a real rotation, `_collapse_preamble_pointers` on the `rotated == 0` path (the always-taken `ctl compact --self` `rotate=False` append) keeping the FIRST pointer verbatim (0/1-pointer files byte-identical); `ctl-state-rotate.py` imports the one regex and treats a keep-everything fold with ≥2 pointer lines as NOT `no_op`: collapses to the first pointer via a backup-first rewrite (`STATE-backup-…-before-rotate.md`), archive untouched unless `--drop-preamble`, receipt line `pointers collapsed: N -> 1`, `fold` receipt `pointers_collapsed`; clean files still `no_op: True`, `--apply` on a no-op still refuses (CTL-182 F3). 4 red-first witnesses (`test-ctl-compact.py`, `test-ctl-state-rotate.py`) + 3 mutants (`ctl-compact-pointer-strip-skipped`, `ctl-compact-pointer-collapse-skipped`, `ctl-state-rotate-noop-collapse-skipped`) wired in `test-mutations.sh`.

**Measured 2026-12-28 on the harness-audit session dir** (`.controller-state/sessions/03075631-a9f7-4896-8d69-8737984f098a/STATE.md`): after #123's `ctl compact --self` fold the STATE was 15,668 B with **57 stacked pointer lines** (each `# Sections above this line were rotated to …`), not the 1 pointer 7F's strip promises. The fold receipt said `already_folded: true` and `rotated_sections: []` — #123's `--keep` set equaled the live sections, so `ctl state rotate` was a NO-OP and the 7F strip never ran. Recovered manually with the standalone `ctl state rotate --topic harness-audit --keep 'marker-prefix:## …18:50Z' --keep … (drop 17:40Z) --plan` then `--apply` → 15,668 B / 57 pointers → 4,688 B / 1 pointer (archive 13,716 B, backup `STATE-backup-2026-12-28T2101Z-before-rotate.md`). Root: `plan_state_rotate` (`scripts/controller/ctl-state-rotate.py:275-278`) strips pointers into `preamble` and builds `after_text` from that stripped preamble, but `no_op = nothing_to_rotate or after_text == current` (`ctl-state-rotate.py:333`) is true when the keep set is the whole file, and `ctl compact --self`'s fold bridge (`ctl-compact.py:1910`, `2388`) takes the `no_op` preview unchanged (plan only, no write). The compact's append then writes STATE with `rotate=False` (line 2469; 1046 comment) AND its own pointer-strip block (`ctl-compact.py:1112-1116`, `ROTATION_POINTER_RE`) sits inside the `if rotate and len(merged.encode()) > rotation_cap:` (line 1055/1066) real-rotation branch — so with `rotate=False` a stacked preamble is never stripped by the append either. Both strips are gated on a real rotation.

**Wanted.** Strip accumulated pointer lines unconditionally in the compact write path (and/or in the `no_op` fold preview), independent of whether a rotation occurs — e.g. run the 1112-1116 strip outside the `rotate and len(...) > rotation_cap` branch, and have the `no_op` branch rewrite the file when the stripped preamble differs (recording it like a real rotation with a backup). Add red-first witnesses: fixture STATE with two stacked pointer lines whose sections == keep set, under cap: `ctl compact --self`-style append must leave exactly 1 pointer; and a real fold where keep set == live set with stacked pointers must collapse to 1. (Do not "fix" by re-emitting a fresh pointer atop old ones.)

**Note:** the `ctl state rotate` standalone verb still refuses `--apply` on a no-op (intended, CTL-182 F3); the gap is only the compact fold bridge's silent acceptance of the stacked preamble.

## CTL-244 — `test-suite-coverage.sh` auto-scope guard: `printf | grep -qxF` under `set -uo pipefail` is a SIGPIPE race (false `changed production file has no mutant`)

**State:** FIXED 2026-12-29 (here-strings replace the four `printf | grep -q` list checks in `tests/test-suite-coverage.sh`; structural witness in `tests/test-mutation-runner.sh`; measured 10/100 pipe false negatives vs 0/100 here-string) · **Severity:** minor (a flaky FALSE FAIL in the mutation-ownership guard; it never passes a real gap, it only mis-reports an owned changed production file — can fail a lane run and costs a rerun) · **Area:** `scripts/controller/tests/test-suite-coverage.sh` (lines 49, 148, 153-154; `set -uo pipefail` at line 14) · **Owner:** vbpub-ctl

**Measured 2026-12-29** while verifying Step 6 worktree (TMPDIR=/tmp/ha-step6-verify2): `CONTROLLER_MUTATION_SCOPE=auto bash scripts/controller/tests/test-suite-coverage.sh` failed with `FAIL: changed production file has no mutant: scripts/controller/lib.sh` although `/tmp/ha-step6-verify2/dbg-manifest/mutation-manifest.tsv` carries 49 `lib.sh` rows and a manual check of the same predicate passes. Reproduced 15/30 trials with the identical 777-row manifest (and once on `ctl-doctor.sh`). Root: under `set -uo pipefail`, `printf '%s\n' "${manifest_sources[@]}" | grep -qxF -- "$normalized"` — `grep -q` exits on the first match, `printf` receives SIGPIPE (exit 141), and `pipefail` makes the pipeline status 141 → the `if !` branch is taken. Pre-existing on main (file identical to `main`), not introduced by Step 6. `grep -qx --` on `invoked` (line 49) and the two `documented_exclusions` greps (lines 153-154) have the same shape.

**Wanted.** Remove the premature-exit pipe: use a here-string (`grep -qxF -- "$normalized" <<< "$joined"` with `joined=$(printf '%s\n' "${manifest_sources[@]}")`) or a `case`/associative-array membership test, in all four spots; add a witness that runs the guard over a manifest where the changed file's row is FIRST and LAST in the list (so a short-circuit race would show). Fix in a small controller commit or fold into the next guard change.

## CTL-245 — `scripts/controller` suite lane hits its 90m budget: the mutation phase grew past the 2026-11-24 calibration

**State:** FIXED 2026-12-29 (`run-gate.toml` `[lanes.suite]` budget/stall_timeout 90m -> 150m; CHANGES entry) · **Severity:** Medium (a green suite is cut off at the 90m hard cap and reads as `BUDGET_EXCEEDED` / exit 4, so a lane can never be PASS on a host as slow as v1001) · **Area:** `scripts/controller/run-gate.toml` `[lanes.suite]` (was budget 90m / stall_timeout 90m) · **Owner:** vbpub-ctl

**Measured 2026-12-29.** Lane 9 `rgw-20261229T094213-p1871733-suite-v1001` @`949abf24a`: PASS, exit 0, 09:42:59Z -> 11:10:14Z = 87m15s of the 90m budget (SUMMARY checks=763 killed=763 elapsed_seconds=3836). Lane 10 `rgw-20261229T111147-p2091593-suite-v1001` @`b066e6943`: killed at the 90m hard cap (11:12:30Z -> 12:42:32Z, exit 4 `BUDGET_EXCEEDED`) with 742/765 checks KILLED, 0 SURVIVED, 0 FAIL — a pure time cutoff, not a defect. 742 done in 90m projects ~92.8m for all 765. The mutation phase is the growth: `expect_killed` occurrences 152 at the 2026-11-24 budget calibration (`4f811596f`) -> 256 at `b066e6943` -> 262 at the B1 CTL-149 tip (a 5-case loop plus 4 single checks add 9 registered checks, ~774). A lane budget is the slowest measured time x 1.6 (`run-gate.toml` comment): 93.9m x 1.6 = 150m. `stall_timeout` is raised with it because the lane is silent by construction through the whole mutation phase (RG-320/RG-326).

**Wanted.** Keep the raise and re-measure: the next change that adds substantially to the mutation phase must re-check the budget rather than let the margin erode.
