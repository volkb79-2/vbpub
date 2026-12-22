# Changelog — Run-Gate

Changes to the Run-Gate wheel and its estate adoption are recorded here.
Release SemVer from the installed wheel is the public tool identity. Historical
`__revision__` values and persisted `revision` fields are provenance only; they
do not track consumer copies or define upgrade floors. Normative behavior
lives in SPEC.md; entry-by-entry rationale lives in
KNOWN_ISSUES_TODO_BACKLOG.md and git history.

## [Unreleased]

<!-- cmru: release history -->

## [25.10.1] - 2026-12-17
<!-- cmru: generated -->
<!-- cmru: source-end=7091cf10a8fd4dad762da6cdc0db92d74c80b730 -->

### Fixed
- fix(run-gate): name both temp source paths (c82aa2138)
- fix(run-gate): protect configured scratch ancestors from prune (d434b7566)
- fix(run-gate): validate translated scratch mount source (10d9c564a)
- fix(run-gate): refuse container-local mount roots (a5f312ba0)
- fix(run-gate, tester-unified): the review's three findings (af7286dcd)
- fix(run-gate): remove all pragmas -- this project forbids them (05a902d23)
- fix(run-gate): a pragma'd arm must not carry a comment block (ca8c75673)
- fix(gates): document and verify host worker cap forwarding (2c8b9a217)
- fix(assay): mark infrastructure identity opt-outs (6d27a8550)
- fix(run-gate): close event file review r2 lows (RG-329, RG-331) (447afdb08)
- fix(run-gate): close event-file review follow-ups (d912c660a)
- fix(run-gate): harden job event write and mount contracts (d4f511206)
- fix(run-gate): validate event container identities (dbbdb48d4)
- fix(run-gate): harden event identity and sink checks (9fcdbebdd)

### Changed
- run-gate: test current tester image preflight behavior (a81f59bd5)
- run-gate: protect configured scratch base during prune (ade4d51db)
- run-gate: clarify temp root documentation (40e5dbd7b)
- run-gate: allow explicit private scratch temp root (f573761be)
- run-gate: a promoted follower carries the record it decided from (RG-s2) (b439652d8)
- run-gate: file RG-340 and RG-341 (RG-s2 review lows) (b1c13ea5a)
- run-gate: fix the unverified adopt shape and pin the recheck and follower decisions (RG-s2) (5ee2ad7e9)
- run-gate: decide the skipped recheck from the run record, tolerate a missing retain attribute (RG-s2) (f5eac916d)
- run-gate: changelog, help and backlog for RG-s2 (080252450)
- run-gate: document retain on every emitter (RG-s2) (63ab12614)
- run-gate: pin the skipped recheck and the retaining sequence member (RG-s2 T6) (9f1791890)
- run-gate: tests for retain on every emitter -- sequence and bare-host (RG-s2 T5) (dccc6d7a8)
- run-gate: tests for retain on every emitter -- exec and adopted (RG-s2 T5) (e51819b5c)
- run-gate: tests for retain on every emitter (RG-s2 T5) (aed04c375)
- run-gate: make the dry-run removal assertion able to fail (RG-s1 L2) (a30257585)
- run-gate: amend the two RG-s1 pins to what T5 requires (RG-s2) (d7e88b9eb)
- run-gate: fix the exec retain forwarding syntax (RG-s2) (1cbc60805)
- run-gate: follower words the keep line from the promotion's own decision (RG-s1 L1, L3) (748d76a00)
- run-gate: forward the retain request to sequence members; skip the recheck of a retained run (RG-s2) (912bd1966)
- run-gate: write retain on every lane-started emitter (RG-s2) (9e06f4f00)
- run-gate: mark the exhaustive absent-container branch (RG-s1 coverage) (a025bd0cc)
- run-gate: the retained follower test marks the record on disk (RG-s1 r6) (bc579c307)
- run-gate: direct tests for the --fresh retained refusal and owner reading (RG-s1 r5) (bee726f54)
- run-gate: case-4 dry-run test and the one-call-site docstring (RG-s1 r2) (31669c3a0)
- run-gate: a retained follower failure no longer claims a removal (RG-s1 r2) (5212bfba0)
- run-gate: file RG-337 (723f839ea)
- run-gate: fix five RG-s1 tests found by the gate (c4bda3a21)
- run-gate: docs for the RG-s1 review fixes (ecc933958)
- run-gate: docs for the RG-s1 review fixes (16fbcb5f2)
- run-gate: the escape shim's identity inspect answers its own exit code (RG-s1 fix tests) (cd19642a9)
- run-gate: tests for the unreadable retained marker (RG-s1 fix tests) (df7484115)
- run-gate: tests for the unknown-schema retained refusal (RG-s1 fix tests) (bce57c457)
- run-gate: tests for the escape ordering and identity probe (RG-s1 fix tests) (2adf71f72)
- run-gate: an unreadable retained marker keeps the container (RG-s1 fix) (381246626)
- run-gate: refuse an unknown-schema retained record (RG-s1 fix) (c6f8d6d63)
- run-gate: --dry-run never removes a retained container; the escape runs only under --fresh (RG-s1 fix) (9fae617db)
- fleetd: FD-s1 review lows filed; FD-067 note --fresh row (RG-s1 run 5) (5e4796ce8)
- run-gate: document lane container retention (RG-s1 run 5 docs) (c60bd5935)
- run-gate: assert the refused rewrite still carried the flag (RG-s1 run 4 tests) (4ba5e1da4)
- run-gate: tests for retention leftovers (RG-s1 run 4 tests) (d3449339b)
- run-gate: tests for the retained --fresh escape (RG-s1 run 4 tests) (5a7f64a9b)
- run-gate: --fresh removes a retained container only when ownership and state are proven (RG-s1 run 4 code) (6ae15c5c4)
- run-gate: tests for retained record reconcile, second group (RG-s1 run 3 tests) (d7d065404)
- run-gate: tests for retained record reconcile, first group (RG-s1 run 3 tests) (c0c73a0df)
- run-gate: reconcile a retained lane record, recorded flag (RG-s1 run 3 code) (e49039886)
- run-gate: tests for lane container retention, second group (RG-s1 run 2 tests) (39b13856a)
- run-gate: promote_follower says it removes only when it does (RG-s1 run 2) (ecd3f5371)
- run-gate: tests for lane container retention, first group (RG-s1 run 2 tests) (9dad71c20)
- run-gate: keep the lane container and a retained record when retention applies (RG-s1 run 2 code) (9708d47d5)
- run-gate: add --retain-lane-container, parsed and refused only (RG-s1 run 1) (debaab4a9)
- Test run-gate event flags ignore environment (44f8913e0)
- Guard nested run-gate event file mounts (e63610db4)
- Document Run-Gate job event contract (885b438a1)
- Forward nested lane starts through the parent event stream (f88fe6971)
- Record run-gate verdicts and isolate nested events (9cc403fb9)
- Emit run-gate lane start events (acfff9cb6)
- Add run-gate job event options and writer (add430a52)

### Documentation
- docs(run-gate): document temp root mount restrictions (81ae31a2d)
- docs(run-gate): document temp root mount restrictions (cdbfad518)
- docs(run-gate): clarify temp root disclosure defaults (7610bdee3)
- docs(gates): clarify empty xdist host cap handling (31799f4b1)
- docs(run-gate): --fresh retained-record escape in help and CHANGES (RG-s1 run 4 text) (07d6277e5)

### Testing
- test(run-gate): cover sequence temp root admission ordering (d29052bf0)
- test(run-gate): cover live temp root lane placement (46d9ab9d3)
- test(run-gate): cover prune refusal for invalid temp root (adda4a877)
- test(run-gate): cover configured prune entry types (e3259c1ad)
- test(run-gate): create roots for mount mapping cases (04b59df6c)
- test(run-gate): cover central temp root end to end (de1e26196)
- test(run-gate): pin the two no-scratch-run dispatch arms (b9f878376)
- test(run-gate): cover the temp-root doctor arms and the dispatch hand-off (46e1e0bde)
- test(run-gate): call the entry point in-process so the refusal arms are covered (2a72ff299)
- test(run-gate): pin builder prerequisite refusal text (16ec4b4cc)
- test(run-gate): close job event coverage gaps (dbc1b0c4e)

<!-- cmru: pending release notes begin -->
### Added
- run-gate: optional project or central `[defaults].temp_root` places its
  private scratch in an explicitly chosen host-visible directory, so callers
  can deviate from `/tmp` without changing the existing default or fallback
  (RG-258 partial).
- run-gate: paired `--event-file` and `--job-id` flags emit host-owned
  `lane-started` and `lane-verdict` JSONL events for fleet runners (RG-329,
  rev 78).
- run-gate: `--retain-lane-container` keeps the lane's container when all
  three of the flag, a full 64-hex container id and a nonempty
  `run-gate.job` label (RUN_GATE_JOB) hold: the in-flight record (schema 2
  unchanged) keeps a `retained` marker instead of being cleared, `docker rm
  -f` is skipped, and one line discloses the name, the full id, the owning
  job and the record path. A retained stalled or budget-expired lane says the
  container was kept instead of claiming a removal, and a promoted follower
  of a marked record keeps it too. Without those three facts the container is
  removed as today and one line names the missing half (no recognised id, or
  no job label). A failed `docker run` still removes, and its `lane-started`
  events say `retain: false`; exec, host and bare-host lanes never retain;
  `--fresh` against a marked record and an adopt of one are refused (exit 2)
  until the reconciliation of RG-s1 run 3, below (RG-s1).
- run-gate: a RETAINED in-flight record is reconciled from the RECORD, never
  from the current invocation's flag (RG-s1 run 3). A live owner is followed
  as before and nothing is removed. A container present under the recorded
  name with the recorded full id and no live owner is the job consumer's: the
  lane refuses (exit 2), names the container, the id, the job and the record
  path, and starts no second container. A container present under that name
  wearing another id, or an id docker cannot read, is not proven absent and
  also refuses. A container that is GONE clears the record silently and runs
  fresh only when the marker's `recorded` is exactly `true`; otherwise the
  ordinary gone-container path records the run `aborted` and runs fresh. A
  marker whose name, id or job is unreadable, or which disagrees with the
  record's own `container`/`container_id`, refuses rather than acting on half
  a pair. `recorded: true` is stamped only AFTER this run's history entry was
  written, so a flag can never claim a result nothing recorded (RG-s1 run 3).
- run-gate: `--fresh` on a record marked RETAINED now removes the container
  only when three conditions are proven, in order: the marker is well formed; the
  record's owner liveness reads exactly `dead` (`unknown`, a foreign pid namespace,
  another boot or a missing field all refuse); and one inspect BY THE RECORDED FULL
  ID returns that same id, the recorded name and `State.Running` exactly false.
  The removal is `docker rm <full id>` — never by name, never `-f`, never
  `stop`/`kill` — and it names the container, its id, the job and the record path;
  every unproven condition refuses with exit 2 and keeps the record, and a running
  container additionally prints `docker stop <id>` and `run-gate <lane> --fresh`.
  `--dry-run --fresh` runs the same checks and removes and clears nothing; without
  `--fresh`, and for records without a `retained` key, behaviour is unchanged (RG-s1
  run 4).
- run-gate docs: the retained-container contract is stated where a consumer
  reads it — SPEC `R-04d` (the flag belongs to the event pair and is a
  request, not a fact) and `R-39c` (when a container is kept, the `retained`
  marker and `recorded`, the failed-run `retain: false`, every reconcile
  case, and the `--fresh` escape with its three proven conditions),
  CONSUMERS (the consumer removes the container by its exact id after
  reading its facts) and this changelog (RG-s1 run 5).
- run-gate: RG-s1 review fixes. The retained-container escape is evaluated
  ONLY under `--fresh`: without it a container present under the recorded name
  with no live owner is refused (exit 2), and `--fresh`'s three proven
  conditions are never asked — so an invocation that requested no escape can
  reach no removal. `--dry-run` removes and clears nothing with or without
  `--fresh`; its disclosure now sits inside the `--fresh` decision it describes,
  so it can no longer announce a removal the live run would refuse. A record of
  an unknown schema that carries a `retained` key is refused with and without
  `--fresh`: the marker under an unread grammar is unreadable, not absent, and
  that record never reaches the `--fresh` degradation to its container name —
  the removal by a name other containers can wear — for any runner; nothing is
  removed, attached to, collected or cleared for any `fresh` value or runner. And a
  `retained` value that is not a JSON object is still a retention: the record's
  KEY, never the parsed marker, now decides in `await_container` and
  `promote_follower`, so a client finishing or promoting such a run keeps the
  container and the record, removes and clears nothing, and says the marker is
  unreadable rather than naming a `None` id or job (RG-s1).
- run-gate: `retain` on every `lane-started` emitter (RG-s2). With
  `--retain-lane-container` the event carries the boolean — `true` only on a
  fresh ephemeral start whose container is kept, `false` on a fresh start that
  cannot retain, the failed-`docker run` shapes, an adopted in-flight container,
  every exec-lane shape, a sequence's own start and a host or bare-host lane —
  and the key is absent without the flag. A native sequence forwards the flag to
  each member's argv (the member needs no `--event-file`/`--job-id` of its own),
  the xdist serial recheck is skipped with one line when this run's container is
  retained, and the follower keep line now follows the promotion's own decision
  rather than the invocation's flag.

### Fixed
- fix(run-gate): validate event container identities, protect event files,
  bind consumer acceptance to lane mode, and close the RG-329 review findings
  (rev 78).
- fix(run-gate): keep an unrecognised start line in the re-attach record so the
  same-name identity check still applies, and publish no image id without a
  container id (RG-329, rev 78).

### Documentation
- docs(run-gate): document RG-329's event-file contract and verdict acceptance
  rule (rev 78).
<!-- cmru: pending release notes end -->

## [25.10.0] - 2026-11-26
<!-- cmru: generated -->
<!-- cmru: source-end=be24e4ecca48cccf29b71c6ebd6a117d5afb154d -->

### Added
- feat(run-gate): a stall watch on every watchable lane kind (RG-320, no-time-budgets P1) (b81c6c2ab)

### Fixed
- fix(run-gate): close the RG-320 delta review findings (controller fix-forward) (5ea5145d6)
- fix(run-gate): bound silent command lanes across estate (18b12369d)
- fix(run-gate): close RG-320 P1 review findings (3b2076056)
- fix(run-gate): arm container stall watch by runner (2e84cedaf)
- fix(run-gate): H1 second pass: the seven canary-runner lanes are silent by construction (RG-326, RG-328) (7d2b98142)
- fix(run-gate): M6/L1-L4/FOLLOW-UP 1 of the RG-320 fix round — correct the toml comment, the STALLED survivor sentence and the docs (cbe231d91)
- fix(run-gate): M4/M5/L5 of the RG-320 fix round — observe the pressure-pause cap, judge a chatty lane on arrivals, bound the output drain (973d17e60)
- fix(run-gate): M1/M2/M3 of the RG-320 fix round — one bound per lane, an honest unknown signal, an explicit derived-key set (3cfc12352)
- fix(run-gate): H1 — declare an explicit silence bound on lanes that are silent by construction (RG-320 fix round 1) (ed9a28248)
- fix(run-gate): keep run -d --name at the head of the lane argv (ff706061b)
- fix(run-gate): prefer lane OOM victims and close RG-297 lows (6319d0388)

### Changed
- docs+test(run-gate): close rg-oom review r1: wall-stop and inventory filings match Assay's decided contract, SPEC argv and refusal quotes complete, tests read the container name by flag (RG-321, RG-322, RG-324, RG-325) (5cb80ae2f)
- wip(run-gate): no-time-budgets P1, interrupted (ntb-p1-y2) (35d42d535)
- wip(run-gate): RG-297 fix round 2, interrupted (rg297fix2) (0ecc29f65)
- run-gate: fix RG-297 review r1 (relative path base, duplicate flags, assay 12.3.0 floor) (1a8217fe9)
- run-gate: let Assay own carry-over pairing, candidate files and rejudge-outcome (RG-297) (5ae3954f8)
- run-gate: forward assay lane flags after -- (RG-297) (d42cb0c4a)

### Documentation
- docs(run-gate): point the RG-320 revision comments at the merged rev 77 (4243f179b)
- docs(run-gate): RG-297 fix round 2 -- backlog names the duplicate-flag remedy (d81147163)
- docs(run-gate): RG-297 review r1 docs, RG-317/318 status, RG-319 filed (be4edd980)
- docs(run-gate): assay flag forwarding (RG-297) and RG-315..318 (b732b8370)
- docs(run-gate-project): file RG-314 (a {worktree} env value also passed through to Assay breaks seeded resumes; lanes --check lint wanted) (da4e6e616)
- docs(run-gate): RG-263 addendum, docs-only diff reports FAIL NO_MUTANTS (P-plat-docs2) (d83a34e31)

### Testing
- test(run-gate): assert exec stream disclosure reliably (8b9f69c55)
- test(run-gate): accept command_signal in the dry-run print_lane_bounds stub (e2101e00a)
- test(run-gate): cover the exec lane's output-stream watch arm and the bare-host no-watch wait (92f3f4391)
- test(run-gate): cover LogStreamWatch's pressure pause and print_lane_bounds' inert/unknown-signal lines (8161238b9)
- test(run-gate): cover the retained inert-reason helper, the environment stamp guard and OutputTee's on_chunk/join timeout (77a9a1654)
- test(run-gate): let the print_lane_bounds stubs accept command_signal (RG-320 controller fix-forward) (9fd8c5d0d)

<!-- cmru: pending release notes begin -->
### Added
- run-gate: a stall watch on every watchable lane kind (RG-320, P1 of
  `docs/design/no-time-budgets/DESIGN.md`) — a COMMAND lane declaring no
  `stall_timeout` is armed with a 300 s bound, and the exec/bare-host command
  runners get their first liveness signal (`StreamWatch` over their own output
  stream). An ASSAY lane keeps the auto bound it has had since RG-7
  (`max(300s, 3x its published cadence)`, 600 s post-command); for it P1 changed
  what is disclosed and recorded, not the number enforced. The bound, its source
  (`declared`/`auto`/`auto-derived`) and the signal it judges are disclosed on
  the line and recorded as `stall_bound`; an AUTO bound (only) pauses when host
  memory `full avg10` PSI exceeds 5; CPU contention and IO PSI alone never pause
  the clock. No cap is removed and `budget = "unbounded"` is still
  refused (that is P2).

### Changed
- run-gate: a container command lane is watched by `LogStreamWatch` whether or
  not it declares `stall_timeout` (RG-320); the container runner arms from its
  known `docker logs -f` path and explicitly discloses and records that signal
  on start and re-attach, and discloses it to followers, even when
  environment-mode stamping is absent.
- run-gate: annotate five additional silent-by-construction command lanes with
  `stall_timeout` equal to their own budget (`assay` Rust R1/R2 and replay-pilot;
  `cmru` installed-wheel and installed-wheel-live), following RG-326 pending a
  real progress signal.
- run-gate: `cmru` `release-gate` and seven `assay` wrapper lanes now declare
  budget-length `stall_timeout` values because their nested/captured `assay run`
  or `installed-wheel-live` steps can be silent; no silence bound is measured
  yet (RG-320/H1, tracked by RG-326).
- estate: every `kind = "command"` lane that had no demonstrated output now declares a `stall_timeout` (as a rule its own
  `budget`) across the estate's `run-gate.toml` files; a new estate-lint check
  (`estate-lint/tests/test_command_liveness_inventory.py`) fails a command lane that has neither a bound nor progress
  evidence in `estate-lint/stall-progress-inventory.toml`, a stale evidence entry, a wrapper whose bound is shorter
  than a member's, and a wrapper whose members cannot be derived or named (RG-320/RG-326; limits: RG-330).
- run-gate: `OutputTee.join()` now waits at most `OUTPUT_DRAIN_TIMEOUT_SECONDS`
  (5 s) and DISCLOSES an incomplete drain, instead of blocking until EOF on a
  lane's output pipe — a grandchild that outlived the terminated process group
  could hold that pipe open and hang the lane past both its budget and its stall
  stop (RG-320 fix round 1, L5).
- run-gate: a `stall_timeout` on a NON-sequence lane can no longer be spelled
  with an `_`-prefixed key: derived keys are an explicit set
  (`DERIVED_LANE_KEYS`), accepted only on a lane Run-Gate itself has stamped, so
  `_stall_timeout` / `_budget` / `_x` in a config are refused BY NAME again
  (RG-320 fix round 1, M3) — the accepted-and-inert shape RG-32 exists to stop.
- run-gate: an exec lane's STALLED message now says the in-container command may
  still be running after the client is stopped (RG-327 tracks ending it); a
  lane whose liveness signal cannot be resolved is disclosed as UNKNOWN rather
  than named (`signal not resolvable for this lane`, RG-320 fix round 1, M2).
- run-gate: RG-58's bare-host "`stall_timeout` is inert" load-time WARN and its
  matching `doctor` 2d line are RETIRED, not reworded — the bare-host runner has
  a watch now, so the message had outlived the fact it asserted.
- run-gate: ephemeral gate lane containers use `--oom-score-adj 500` so host
  OOM selection favors disposable gate work over the interactive controller
  (RG-321, rev 76).
- run-gate: unreadable Assay inventory refusals for forwarded flags give the
  RG-318 reason and remedy before selective-R2 refusals (RG-322, rev 76).

### Documentation
- docs(run-gate): README/SPEC/CONSUMERS/LANE-AUTHORING describe the per-kind
  signal table, the 300 s auto bound with its disclosed source, and the
  buffered-child caveat (RG-320, rev 77: new `R-40i`, `R-40f` extended).
- docs(run-gate): reconcile RG-320/RG-326 lane counts, cite stable stall-watch
  symbols in the no-time-budgets design, and distinguish `auto` from
  `auto-derived` by lane kind.
- docs(run-gate): correct the RG-318 refusal quote and file RG-323–RG-325
  follow-ups for effective CPU-time support.
<!-- cmru: pending release notes end -->

## [25.9.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=b31dc08c84a7766bd032b025ac4a55b40117d519 -->

### Fixed
- fix(run-gate): P-core-RG307 r1 fix-forward: raise the two enclosing command lanes (gate-full 75m, vm-lab gate 280m), correct the RG-311 docstring, file RG-312 (1193575c2)

### Changed
- run-gate: the run-time Assay-budget warning follows R-59 (RG-308a) (80e886952)
- run-gate: raise the 14 estate assay-wrapper budgets to inner + 5m (RG-307) (892d86ffa)

### Documentation
- docs(run-gate): file RG-313, SIGTERM client test races the fake docker logs shell exit (5f8dc5b56)
- docs(run-gate): record RG-307 and RG-308(a) (rev 74) (456002611)


## [25.8.0] - 2026-11-24
<!-- cmru: generated -->
<!-- cmru: source-end=0b374018822e6b898dc85963afabc16e3721e122 -->

### Added
- feat(run-gate): add offline lanes check (RG-296) (ef65a6048)
- feat(run-gate): run the R3 canary in the release receipt image (e8c5b856f)

### Fixed
- fix(run-gate): complete RG-296 review round 1 (16518b395)
- fix(run-gate): close RG-296 selftest failures (e026c44c9)
- fix(run-gate): align release gate contracts after P10c review (48e97d929)

### Changed
- RG-294/RG-295: complete private allocation branch coverage (21396f412)
- RG-294/RG-295: cover scratch error boundaries (b282b26fd)
- RG-294/RG-295: prove review fixes and guard mutations (5dc67f6fa)
- RG-294/RG-295: harden scratch ownership and prune (77d53b482)
- RG-294/RG-295: own scratch lifetime and add prune (896f9e23f)

### Documentation
- docs(run-gate): file RG-309..311 (P-core-08 review round 2 follow-ups) (9dbbffd1c)
- docs(run-gate): file RG-301..306 (P-core-01 r2 NITs, .run-gate producer lifetimes) (4035ca187)
- docs(tester-unified): rebuild the image after every Run-Gate release (checklist) (6d6212754)

### Testing
- test(run-gate): define the receipt-image release canary (13fdfd51c)
- test(run-gate): the exec-mode refusal oracle judges instruction text, not the checkout path (RG-290) (5f64e8b5a)

<!-- cmru: pending release notes begin -->
### Added
- run-gate: `lanes --check [--project DIR | --all] [--strict] [--json]` applies Run-Gate's budget-margin, canary, Assay-lane and native-R2 shard rules offline (RG-296); the estate's 16 zero-margin wrappers were raised to `inner + 5m` in this rev (RG-307), so `--strict` is now clean estate-wide.

### Fixed
- run-gate: the run-time Assay-budget warning follows R-59 (RG-308a). It used to fire whenever the inner Assay budget was BELOW the outer wrapper budget — the state R-59 requires — so every fixed lane warned on every run. It now warns only when the wrapper budget is below `inner + LANES_CHECK_BUDGET_MARGIN_SECONDS` (5m): the margin wording names both budgets and the margin, and a wrapper below the inner budget gets the stronger "killed before Assay can close its verdict" wording. From inner + 5m up the run is silent, and the "effective per-attempt bound" line is unchanged.
- run-gate: `main()` owns one scratch root per invocation; `doctor --prune` uses owner identity to reclaim SIGKILL/OOM and legacy orphans across projects without containers, reporting partial removals as exit 1 (RG-294/RG-295).

### Changed
- the release gate now also runs the R3 canary in the receipt image; no action needed for consumers
- run-gate: `--check` now names the new `lanes --check` mode, so the former abbreviation of `--check-env` is no longer accepted; spell `--check-env` in full.

### Testing
- no action needed: tests and documentation only (RG-290 and the image rebuild rule)
<!-- cmru: pending release notes end -->

## [25.7.0] - 2026-11-18
<!-- cmru: generated -->
<!-- cmru: source-end=532e81db0fc29b84452e8b7f7279ac5da17353d6 -->

**Release verification (recorded after publication, by hand):** the release step ran `run-gate selftest` (pytest with branch coverage and the 100% diff-coverage floor since `run-gate-v25.6.0`); it did not run the R3 canary and did not enforce a full-source coverage floor. Separately, `run-gate gate-full --base run-gate-v25.6.0` (R0, R1 and R3, no R2 mutation) was run by hand on the release's source-end commit `532e81db0` (the tag differs from it only in this changelog) and passed. R2 mutation is owed asynchronously.

### Added
- feat(run-gate): Run-Gate provides the Assay judge to a language lane (RG-285) (a93ea300d)
- feat(run-gate): refuse an ephemeral lane before it starts when one uid does not own checkout, CoW root and lane user (RG-150) (bcc22f401)
- feat(fleetd): add deterministic RAM-first planner (4dabc733e)

### Fixed
- fix(run-gate): RG-283 warnings name the remedy that applies where they are printed (cd41fa12d)
- fix(run-gate): pin the judge record where it is written, and keep ordinary lanes' records unchanged (RG-285) (b3c431a04)
- fix(run-gate): decide judge dirt from paths, excluding regenerated bytecode (RG-285) (6ac2ef060)
- fix(run-gate): read every documented --mount destination spelling, and test the child check as a child (RG-285) (984efc51a)
- fix(run-gate): name the module and where it resolved in the judge guard's refusal (RG-285) (c4328b85c)
- fix(run-gate): pin the judge disclosure's flush and read git as bytes (RG-285) (2d531db72)
- fix(run-gate): the judge provider's refusals, mounts and identity (RG-285) (f4120326a)
- fix(run-gate): review round 2 — the two And->Or survivors pinned by oracles (b88a7fde7)
- fix(run-gate): review round 1 — root lanes, the ephemeral guard, help-line joins, LANE-AUTHORING releases (5e73ea11d)
- fix(run-gate): explain observer preflight requirements (RG-250) (9d4b17c3b)
- fix(fleetd): track ignored fixtures, refuse oversized input, correct demand docs (9abd51d66)

### Changed
- run-gate backlog RG-284 fix round 1: name the real template constant (f61ed34fe)
- run-gate backlog: file RG-283, RG-284 (host-blindness remedies that cannot be followed; a remote run cannot keep its checkout) (6721222b3)
- review(run-gate): pin the RG-250 explanation on every observer capability refusal, correct backlog evidence and changelog (1e83fc0f3)
- assay: declare the Cowtree source on rust-r1-qualification's PYTHONPATH; pin it in the run-gate-project estate guard; file RG-282 (lane-declaration gate-coverage gap, cross-ref cmru KI-174) (ef2bad75c)
- skills: refresh agent skills, drop fleetd-cli (fleetd ships its own), add skills-sync.sh with tests and mutants (squash of pi-skills-refresh-20261115 at b7354f626, rebuilt on current main because the branch carried an untrailered merge commit; content equals the reviewed three-dot diff) (6eeceb398)
- fleetd: retire parent slice memory min probe (415166445)
- fleetd: derive control-plane reserve from facts (e04ba2d86)
- Persist cited controller evidence slice (e89045795)
- Complete persistence fix round 2 (b217175db)
- backlog: correct filing9 review facts (5f877bd88)
- backlog: fix filing9 review and file follow-ups (cd933d7ba)
- backlog: add explicit close criterion to RG-272 (184766e92)
- backlog: file KSM and R2 runner follow-ups (bbdb2f9ad)

### Documentation
- docs(run-gate): RG-288 names exactly the four host git calls without the hardened environment (c351ae9bd)
- docs(run-gate): RG-288/RG-289 wording: hardened host git env scope, scratch-test attribution (79076ae6e)
- docs(run-gate): hedge RG-288 exposure and correct RG-288/RG-289 wording (mitigation, provenance, ciu limits, sanitizer reach) (73328fa46)
- docs(run-gate): file RG-288 (submodule hooks/info overlay) and RG-289 (symlink-following host git config reads), filed not fixed (c197c7ca7)
- docs(run-gate): RG-272 closed as fixed by assay B552 (merge-commit HEAD, delegated base) (8997affaf)
- docs: CHANGES lines for the Cowtree lane route and the RG-282 second-instance note (P3b) (08aa3973c)
- docs(run-gate): RG-272 diagnosed, a merge-commit HEAD resolves to its first parent in assay resolve_base (0cfcafdf8)
- docs(run-gate): state the refusal shapes and the bytecode exclusion, and pin them (RG-285) (af3704600)
- docs(run-gate): say what the end-to-end oracles prove, and what they do not (RG-285) (c00ff7ced)
- docs(run-gate): state the judge disclosure's flush and decode contracts (RG-285) (29be2dec3)
- docs(run-gate): retract the mount-order claim, state the round-1 contract (RG-285) (7b0023176)
- docs(run-gate): close the 2026-10-28 docs-vs-code drift remainder (RG-119) (e3d4822dd)
- docs(backlog): reconcile measured relaxed I/O adoption (RG-257) (576868d27)
- docs(backlog): reconcile Cowtree route issue (RG-251) (aca3f0abb)
- docs(backlog): close foreign fstat fake issue (RG-268) (10459f4ab)
- docs(run-gate): explain source-backed judge upgrades (RG-270) (5e7a08293)
- docs(backlog): file the native-R2 supervisor and --instances notes under netcup NC-36/NC-49, drop duplicate RG-279/RG-280 (6793402f8)
- docs(fleetd): document campaign workflow and MVP-C backlog (ffd55cd4c)
- docs: sync KSM rollout status and file NC-53 (044529b2a)
- docs: preserve RG-273 backlog heading contract (f3dacf959)
- docs: refresh KSM backlog status after Run-Gate release (333802857)

### Testing
- test(run-gate): cover the round-3 branches assaying the changed lines found (RG-285) (20d6a7d60)
- test(run-gate): vary version and dirty, not only the commit, in the refresh oracle (RG-285) (d44b97362)
- test(run-gate): kill the guard mutant RG-285's hand-mutation probe left alive (07664bd6f)
- test(run-gate): cover the judge-provider derivation corners RG-285's selftest found (fe5210ba2)
- test(run-gate): cover the agreeing and unreadable CoW-root branch of the RG-150 preflight (908f66534)
- test(run-gate): pin unrelated fstat delegation (RG-269) (70ea9d466)
- test(run-gate): guard exec-only sequence history (b03927ebe)
- test(run-gate): isolate KSM survivor oracles (cff98cd76)
- test(run-gate): close KSM R2 survivor debt (79811de07)

<!-- cmru: pending release notes begin -->
### Added
- run-gate: a `kind = "command"` lane can declare `judge = "assay"` and Run-Gate
  provides the judge itself (RG-285, SPEC `R-08f`/`R-57`). The judged
  worktree's `assay/` and `libraries/cowtree` are mounted READ-ONLY at their
  own paths (dual-mounted; what wins is the DESTINATION DEPTH Docker orders by,
  so any other mount at or under a judge tree is refused before `docker run`),
  the lane's own shell
  exports `PYTHONPATH` (provided roots PREPENDED) with
  `RUN_GATE_JUDGE_PYTHON`, `PYTHONNOUSERSITE=1` and
  `PYTHONDONTWRITEBYTECODE=1`, and an in-lane `find_spec` guard refuses an
  `assay`/`assay_analysis`/`cowtree` that is not the provided one. No pip, no
  wheel, no install and nothing fetched: a no-pip language image
  (`tester-unified-rust`) can run Assay under `network = "none"`, which the
  interim `PYTHONPATH=<w>/assay/src:...` command lane had to spell out
  itself. The judge's identity — commit, `assay-v*` version (or `null` with
  the reason stated), and `dirty` scoped to the judge trees — is recorded in
  the run record and history and disclosed before the lane starts. A judged
  checkout without the judge trees is NOT_RUN 3 `external-missing` BEFORE
  admission/locks/container; an unknown value, `kind = "assay"`/sequence,
  a non-ephemeral environment, or a project inside the judge trees is ERROR
  at load. `kind = "assay"` lanes are byte-identical.

### Fixed
- run-gate: the two host-blindness warnings name the remedy that applies where
  they are printed (RG-283). The admission WARNING for "no derivable memory
  ceiling" used to tell the reader to `export $RUN_GATE_CGROUPFS_ROOT` and,
  in the same sentence under a private cgroup namespace, that only the
  profiler daemon can answer; it now names the daemon and `run-gate doctor`
  alone under a private namespace, the export alone when the cgroupfs path may
  simply be wrong, and nothing when `memory.max` is readable but not a number.
  The Docker-GID message no longer asks a cockpit operator to "set" a value
  that nothing in the cockpit can read: it states that the host launcher
  publishes `$MDT_HOST_DOCKER_GID` (the other variable is an explicit
  override), that it cannot be derived inside the container, and the profiling
  warning still says what degrades. Both stay warnings (no verdict change).
- run-gate: the in-lane judge refusal no longer prints a bare `None` where a
  location belongs. It printed `spec.origin` alone, and in a REAL lane
  `find_spec('assay')` can answer `origin is None` (a directory named `assay`
  with no `__init__.py` on `sys.path` is a namespace portion), so the message
  said `None` instead of where the module came from — the R0 failure of
  `selftest`/`assay-r1` on 29be2dec3. It now names the MODULE plus its origin
  file, the namespace locations that shadowed the tree, or that nothing of that
  name is on `sys.path`; acceptance stays file-origin (a namespace portion is
  not a judge). The oracle is hermetic (`-S`, scrubbed environment, neutral
  cwd, two fixture trees) instead of reading the running interpreter's own
  assay (RG-285 round 3).
- run-gate: a lane without `judge` keeps the exact records it always wrote.
  The inflight record carried `"judge": null` for every ordinary lane; it now
  carries the key only for a judge lane (absent, not `null`), as the run record
  already did. The record write is pinned where it happens (a judge lane
  refused before its container starts still records the judge; an ordinary
  lane's record differs from a judge lane's by exactly that key), and the
  refresh's `None` answer for a lane without the key is asserted as `None`,
  not as any falsy value (RG-285 round 4, the two assay-r2 survivors on
  20d6a7d60).
- run-gate: `refuse_mounts_over_the_judge`'s child test now has both
  directions pinned — a SIBLING that merely shares the prefix (`assay2`,
  `assay-extra`, `libraries/cowtree2`) must be accepted, the exact path and a
  real child refused — so dropping the trailing `/` no longer survives.
  `mount_flag_destinations` reads every documented destination spelling
  (`target=`, `dst=`, `destination=`), so a mount written with an alias can no
  longer land on a judge tree unseen (RG-285 round 3).
- run-gate: the judge's recorded `dirty` state is decided from PATHS
  (`--ignored=traditional`) with regenerated bytecode EXCLUDED
  (`**/__pycache__/**`, `**/*.pyc`). `--ignored=matching` answers an ignored
  directory as one `!! <dir>/` entry that no pathspec exclude can remove
  (measured), so a developer worktree where assay or pytest once ran on the
  host reported DIRTY on every judge lane; every other ignored file still
  counts (RG-285 round 3).
- run-gate: the judge provider's `git status`-based dirt question now reads
  `git status`'s BYTES instead of its decoded text: with `text=True` a
  `core.quotepath=false` repository containing a non-UTF-8 path inside a judge
  tree raised `UnicodeDecodeError` (a `ValueError`, so not caught by the
  `except OSError` there) and crashed the whole identity derivation, where the
  only question asked is "did git report anything". `git describe` keeps a
  STRICT decode and states its failure — `version: null` with "a release tag
  whose name is not valid UTF-8" — because a `replace`d character could
  otherwise satisfy the release grammar and record a version whose bytes are
  not the tag's (RG-285 round 2).
- run-gate: every judge-identity disclosure line — the judge line, its DIRTY
  and UNKNOWN warnings, the re-derivation warning, and the sequence's
  per-member line — is flushed as it is written, and that is now PINNED by
  oracles that record `write`/`flush` ORDER on a stream (the three `flush=
  True -> False` mutants an R2 campaign found alive survived because every
  oracle compared TEXT, which is identical either way). Run-Gate's stdout is a
  pipe whenever a caller consumes it live, and a pipe is block buffered, so an
  unflushed line can arrive after the container output it precedes (RG-285
  round 2).
- run-gate: the judge provider's in-lane refusals (no `python3` in the image,
  or an `assay` that resolves elsewhere) now end on a code Run-Gate RESERVES and
  maps to ERROR (`judge-not-provided`) BEFORE it reads the lane's `exit_map`,
  instead of an ordinary exit 2 that an unmapped lane reported as a failed LANE
  and `2 = "PASS"` reported as a green one. A judge lane that declares an
  `exit_map` entry for the reserved code is refused at load, because Run-Gate
  answers that code first and the entry would be inert (the RG-32 shape)
  (RG-285 round 1).
- run-gate: the judge provider refuses — before `docker run` — any OTHER mount
  whose destination is at or under a judge tree (the lane's own mounts,
  `RUN_GATE_EXTRA_MOUNTS`, the CoW root, the KSM preload, the observer socket).
  The first cut claimed "a later bind mount wins for its subtree" and pinned
  argv ORDER; measured on a real daemon that is false (binds are ordered by
  destination DEPTH, and two mounts at one destination are refused with
  `Duplicate mount point`), so a deeper mount inside a judge tree would have
  escaped the read-only overlay while an argv-order oracle stayed green
  (RG-285 round 1).
- run-gate: `judge` lanes are refused at LOAD by the same
  `resolve_environment` a run uses, so an environment INHERITED from
  `run-gate.root.toml`, an undeclared (typo'd) name, and a legacy `host` /
  `bare-host` name are each refused with the resolver's own source-specific
  message instead of passing a load-only reader and failing at run time
  (RG-285 round 1).
- run-gate: the judge's recorded `dirty` state shows IGNORED build
  artifacts and still shows untracked files when a repository sets
  `status.showUntrackedFiles=no`, by forcing
  `status.showUntrackedFiles=all` and asking for ignored files; a `git status`
  that answers nonzero is `null` with
  `dirty_source` stating the failure instead of being read as clean
  (RG-285 round 1; the ignored-file mode and the bytecode exclusion are
  round 3's refinement above).
- run-gate: the judge identity is re-derived at the container's own start
  (disclosing any change since the preflight) and carried in the inflight
  record, so a re-attached or collected run reports the judge it was STARTED
  with rather than today's worktree (RG-285 round 1).
- run-gate: a native `kind = "sequence"` preflights its judge members at its own
  start, so a missing judge source is NOT_RUN 3 `external-missing` before the
  FIRST member runs instead of after the members ahead of it spent their
  budgets (RG-285 round 1).
- run-gate: observer preflight refusals explain required endpoints and profiling opt-out behavior (RG-250).
- run-gate: an ephemeral lane is refused BEFORE it starts when the lane user,
  the checkout owner and the `MDT_COW_ROOT` owner are not one uid — NOT_RUN 3
  with `environment-mismatch` and one line naming every disagreeing owner and
  the uid the lane would run as, replacing the three unrelated errors (an
  in-lane git `dubious ownership` inside the editable Assay install, a
  host-side `Permission denied` on `.run-gate`, Assay's own CoW-root refusal)
  a mismatch used to surface as. The lane uid is read (a declared `user`, else
  the image's `Config.User`) and the check stays silent when it cannot be
  established. A uid of 0 — declared (`user = "0"`, `"0:0"`, or an `invoker`
  that resolves to root) or read from the image — is never compared: a
  CI-as-root / rootless-userns lane runs as container root, which maps onto
  the HOST owner, so that is not a mismatch (RG-150, SPEC `R-56`).
- run-gate: `--help` renders one line per entry again. Five usage entries had
  lost their trailing comma, so Python joined adjacent literals and printed
  single 185-296 character lines with runs of spaces where the newline
  belonged; the source still read line by line, which is why review did not
  catch it. A new oracle asserts the RENDERED output instead (none of these
  can go red on a missing comma otherwise) (RG-119).
- run-gate: a ciu worktree record whose `schema_version` key is present but
  `null` is refused by name with the explicit-`--base` remedy instead of being
  read under the v1-v5 legacy grammar; an ABSENT key keeps the legacy reading
  (RG-119 item 9).

### Changed
- run-gate: `--help` now documents every verb and fact it accepts or refuses —
  `--version`, `migrate-modes`, `--lock-wait` (waits, never holds) — and the
  environment contract names the `RUN_GATE_HOST_IMAGE` override and the
  removed `RUN_GATE_PROFILE_TRANSPORT` refused by name (RG-119 item 5).
- run-gate: `load_config` is labelled a TEST-ONLY compatibility wrapper; every
  production path uses `load_config_snapshot` so a run records the digests it
  parsed (RG-119 item 8).

### Documentation
- run-gate: document the source-backed Assay upgrade and carry-over procedure for old campaign checkouts (RG-270).
- backlog: close RG-251, RG-257, RG-268 and RG-269 against fixes already released in 25.4.1, 25.5.0 and 25.6.0.
- docs: reconcile the backlog index rows and section statuses for RG-95..RG-98,
  RG-100, RG-101, RG-106 and RG-109 to the releases they shipped in, and pin the
  reconciliation with two doc oracles that fail on a stale row (RG-119 items 1-2).
- docs: correct `LANE-AUTHORING.md` §7's two swapped item ids (the stall item is
  RG-41, the coverage-offset item RG-40) and mark the shipped rows SHIPPED (RG-119 item 2).
- docs: regenerate CONSUMERS' history `--json` example from a real history
  schema-2 run (with `closeout`, `resources`, `profile_*`, `watch`, `placement`
  and placeholder paths), refresh both install lines to the released
  `run-gate-v25.6.0` wheel, and name Assay 8.0.0 as the floor for the automatic
  campaign closeout (RG-119 items 4 and 10).
- docs: put `exit_map` into the CONSUMERS lane schema, `--list --json`'s `members`
  where consumers read it, the RG-109 interruption exception into SPEC `R-36e`,
  `closeout` into the `R-36j`/`R-36` record field list, and a Rev 24 log line for
  this wave; correct `DEFAULT_HOST_IMAGE`'s own comment to say it is a
  `migrate-modes` seed, never a runtime fallback; fix `cmru.toml`'s stale
  "next release is 24.0.0" header (RG-119 items 6, 7, 10).
- docs: RG-119 item 3's GitHub-rendered em-dash anchor form is recorded as an
  UNVERIFIED open question rather than "fixed": the anchors agree with the
  repository's own slug oracle, and no offline renderer can settle GitHub's.

### Testing
- run-gate: assert scoped `fstat` fakes delegate unrelated descriptors (RG-269).
- run-gate: `TestUsageEnvironmentContract` asserts `--help` names `--version`,
  `migrate-modes`, `--lock-wait`, `RUN_GATE_HOST_IMAGE` and the refused
  `RUN_GATE_PROFILE_TRANSPORT` (RG-119 item 5).
- run-gate: two doc oracles fail on a stale backlog index row or an
  LANE-AUTHORING §7 row that still says OPEN for a shipped id (RG-119 items 1-2).
- run-gate: `test_a_written_null_schema_version_is_refused_not_read_as_legacy`
  pins the new refusal (RG-119 item 9).
- run-gate: the two `And->Or` survivors R2 reported in the RG-150 code are
  pinned. A non-string truthy or empty declared `user` must fall through to the
  image rather than reach `declared.split` or be read as a named user, and the
  dispatch guard's mutant is caught by spying on the CALL — the `exec` face is
  the only environment shape that witnesses it (`mode = "host"` resolves to `{}`,
  which answers the same on both sides of the mutant) (RG-150).
<!-- cmru: pending release notes end -->

## [25.6.0] - 2026-11-12
<!-- cmru: generated -->
<!-- cmru: source-end=f8774ccda8343d0a0fa7bbea55bb22e5a94be7dd -->

### Fixed
- fix(ksm): silence shim and tolerate missing images (e1c07d03c)
- fix(docs): complete host and key scrub in persisted evidence (35a98f69a)
- fix(docs): complete evidence scrub headers (d52fb6bf8)
- fix(docs): note remaining evidence scrubs (e16c4acc4)
- fix(docs): scrub evidence paths and reconcile persistence inventory (6cb74ce43)

### Changed
- Cover remaining KSM Run-Gate branches (f3c8db1fe)
- Correct follower KSM polling oracle (7124f716b)
- Cover Run-Gate KSM failure and resume paths (b7e4378fd)
- Make the KSM consumer example executable (b00210d58)
- Version the KSM Run-Gate example (7853a4f2d)
- Fix KSM dry-run and sequence regression oracles (9aa89f82d)
- Add CIU KSM preload to ephemeral Run-Gate lanes (fe428ce6e)
- Reconcile audit backlogs with fresh main (1588a61ec)
- Match scoped test fakes to actual temp paths and descriptors (a7a96b639)
- Place audit backlog entries outside upstream append points (ea6b8f682)
- Reconcile pytest audit backlogs with fresh main (c33b66a87)
- Reconcile pytest audit backlog entries with current main (b8cced42f)
- backlog: file R2 restart and cockpit follow-ups (6e972a588)
- Scope pytest 9.2 filesystem syscall fakes (0d9de342f)
- chore(docs): remove superseded host-labelled evidence paths (4185f34f4)

### Documentation
- docs(run-gate): keep KSM notice phrase together (d24499d41)
- docs(run-gate): compute-hosts design rev 5 answers the rev 4 review (RG-275, NC-52) (5bea84a3f)
- docs(run-gate): compute-hosts design rev 4 from operator interview 3 (RG-275, NC-52) (67cb368cd)
- docs(run-gate): compute-hosts design rev 3 answers the independent review (RG-275, NC-52) (5afc9d5db)
- docs(run-gate): compute-hosts design rev 2 from operator interview (RG-272, NC-49) (2691b4d80)
- docs(run-gate): design compute hosts and distributed lane campaigns (RG-272, NC-49) (b22c69ab7)
- docs(backlog): resolve index collision without merge (9882b7290)
- docs: file 2026-11-12 backlog findings (5f46ef553)
- docs: bind copied evidence links to retained files (5a7d2f6c6)
- docs: persist release designs and cited evidence (e1d5fb29c)

<!-- cmru: pending release notes begin -->
### Added
- run-gate: ephemeral lane containers opt in to the tester-base amd64 image's advertised CIU KSM shim by default, with per-lane and one-run opt-outs plus merge-page telemetry; ARM64 images without the label continue with one notice, and measured pytest workers gained little.

### Fixed
- run-gate: keep the CIU preload shim silent on stdout and stderr for both accepted and rejected `PR_SET_MEMORY_MERGE` calls; treat Docker's `No such image` as an unavailable KSM label so the normal pull-on-run path continues, while other inspect failures remain infrastructure errors.
<!-- cmru: pending release notes end -->

## [25.5.0] - 2026-11-12
<!-- cmru: generated -->
<!-- cmru: source-end=3c9e9840fd25bbe8c719d5305af4526908881528 -->

### Added
- feat(run-gate): add per-lane network policy (24ed15cb2)
- feat(netcup): make persistent R2 supervision usable (10c215e0e)
- feat(run-gate): enable relaxed io_sync on measured environments (aed77bf92)

### Fixed
- fix(run-gate): document monorepo config test exception (5f4f4a9cb)
- fix(run-gate): align io_sync regression expectations (703c8d510)
- fix(run-gate): qualify T3 R2 base and surface tier contract (4110e93de)
- fix(run-gate): keep log-stream shim polling child owned (RG-254) (b455c4a0c)

### Changed
- backlog(RG-268): describe the real mechanism (incomplete os.fstat fake hit in contextlib teardown), production guard unchanged (5c1ade4d8)
- backlog: file r1002 reinstall and CIU R2 follow-ups (24669fd94)
- run-gate docs: DESIGN-GUIDE publishes the RG-266 auto formula, RG-265 backlog entry uses the per-lane shard paths, no blank line at EOF; doc-contract tests pin both (re-review R2R-1/R2R-2) (d398ebc53)
- run-gate tests: resolve CMRU's whole_target R1 lane assay-r0-r1 instead of the coverage lane wp-cmru removed (origin/main 4ddeb43f6 selftest regression) (6db8e12ad)
- run-gate tests: resolve CMRU's whole_target R1 lane assay-r0-r1 instead of the coverage lane wp-cmru removed (origin/main 4ddeb43f6 selftest regression) (e359211eb)
- run-gate: list the RG-265 flags in --help (strict --merge-shards wording), pinned by a test (1ee03b8d3)
- run-gate: strict --merge-shards (missing stores refused, Assay --merge-shard-store), Assay 12.2.0 floor from the inventory version, --shard refuses exec/resources.shared lanes and an absent image, shard artifacts keyed by the run-gate lane, r2_oversubscribe default 1.0, docs synchronized with doc-contract tests (independent review B1-B4) (51c350db8)
- run-gate: shard/merge/carry-over/targeted native R2 instances (RG-265), auto oversubscription (RG-266) (0a679658b)
- run-gate: document the T3 R2 worker ceiling contract (c0738a1fe)
- File host-parallel R2 findings (67cb01f00)
- Restore Assay effective-base documentation and guards (04ce3b6d5)
- backlog: file naf-reported gaps (ciu selection under --dir, host-wide secrets, run-gate per-lane secret mounts) (b6debd54e)
- backlog: file host-campaign findings H1-H7 and cross-host campaign constraints (0c6ea9de4)
- backlog: file naf-reported gaps (assay R2 test selection, run-gate stack prerequisites, cmru floating image tags) (1300ae206)

### Documentation
- docs: scope R2 identity by Assay version (33842800f)
- docs(r2): version identity rules for Assay B529 (969705099)
- docs(run-gate): preserve T3 state guard wording (a9353867d)
- docs(run-gate): retain judged-state guard phrase (55be02bab)
- docs(r2): scope judge identity to Assay 12.1.1 (d6664f53d)
- docs(run-gate): clarify judged-tree identity wording (f0df717f4)
- docs(run-gate): mark network config example schema (40ef77c5d)
- docs(backlog): fix review findings for backlog filing (54fead686)
- docs(run-gate): make T0-T3 tiers normative (b15962086)
- docs(run-gate): remove controller-local RG-255 evidence paths (fef35154d)
- docs(backlog): file backlog-filing2 items (f59972d13)
- docs(test-tiers): rev 4 after re-review 3 (N7, N8, S11-S15, nits) (ae5c6691a)
- docs(backlog): file NL-57..59, KI-146..147, RG-256..259, NC-29..30, B523 (ea774a73d)
- docs(test-tiers): rev 3 after re-review 2 (N1-N6, S1-S10, nits) and operator round 3 (99cfc29e2)
- docs(testing): add eatmydata and page-cache sharing to the cheap wins (866b6f376)
- docs(testing): revise tier methodology and lane rework after review (1db3b353b)
- docs(testing): add T0-T3 test tiers and the lane rework design (0a606b192)
- docs(run-gate): close verdict reuse design review (6bba32b59)
- docs(run-gate): close verdict reuse review findings (355203bba)
- docs(run-gate): design exact verdict reuse (77318d8f2)

### Testing
- test(run-gate): assert complete foreign stat shape (70d99e1e4)
- test(run-gate): fix release gate selftest regressions (06e3689e7)
- test: normalize commented identity passages (1921dcfab)
- test(run-gate): follow CMRU T1 lane identity (e10fb3948)
- test(run-gate): protect probe and docs network contracts (ed1aca61d)
- test(run-gate): remove wall-clock oracle from isolated-container test (b9af36dc0)
- test(run-gate): keep tier docs sync within skip policy (18f88c9ba)
- test(run-gate): make stdout-holder regression deterministic (RG-255) (943fc94c8)
- test(run-gate): decouple RG-109 client completion from stdout EOF (RG-255) (1e3fbcba7)
- test(run-gate): close RG-254 deterministic review gate (ec75e082e)
- test(run-gate): add temporary RG-254 focused gate lane (93fb98fb9)
- test(run-gate): defer forced-window cleanup until PID registration (acfe8bb39)
- test(run-gate): force RG-254 child registration window (46f7b4a0e)

<!-- cmru: pending release notes begin -->
### Added
- RG-265: flexible native-R2 campaigns. `--shard K/N` runs one shard of an
  Assay lane as its own instance (`<lane>.shard<K>of<N>`: own in-flight
  record, container name/labels, history key, `.assay/` verdict/progress
  files `<assay_lane>.<lane>.shard<K>of<N>` and Assay store under
  `.run-gate/assay-shards/<project>/<lane>/<assay_lane>/`), so N shards of
  one lane run concurrently; each reuses the main store's finished records.
  `--merge-shards N` is a STRICT merge: every shard store must exist (it is
  never created) and Assay's `--merge-shard-store` refuses absent,
  duplicate, foreign-judge, changed-plan, incomplete or polluted stores.
  `--carry-over DIR --carry-over-reason TEXT`, `--merge-state DIR`,
  `--only-candidates FILE` and `--exclude-candidates FILE` pass through.
  The judge floor is Assay 12.2.0, checked from the inventory version
  before admission (plus an in-container help check). `--shard` refuses
  exec-mode and `resources.shared` lanes (they would serialize) and an
  ephemeral image absent from the host. Every path must lie under the
  checkout or the judged worktree. Such runs are recorded `selective` with
  an `r2_flex` block and never count as a plain lane result.
- RG-266: `[resources] r2_oversubscribe` (`"1.0"`..`"4.0"`, any resources
  scope) lets `jobs = "auto"` place more workers than enforced CPUs, so a
  candidate's I/O phases need not leave a CPU idle; memory, `jobs_max` and
  remaining candidates still bound the count. The default stays `"1.0"`;
  `"1.5"` is the recommended opt-in.

### Documentation
- Explain the Assay-versioned T3 native R2 identity rule: Assay 12.1.1 includes
  `jobs_max` in judge identity, while the B529 flexible-R2 generation projects
  execution-resource settings out; size the ceiling from reserved host CPU plus
  measured per-candidate memory.
- Document the normative T0-T3 tier contract, lane presets, release-prep-only
  paths, accepted deviations, canary obligations and the T3 queue/ledger
  interface; surface it in the README with adoption and design links, qualify
  the T3 R2 base by lane, align the Buildkite scale-out note and apply the
  review-4 corrections.
- File the T3 re-supervision, host symlink and command-evidence defects as
  netcup NC-32 through NC-34.

### Changed
- Add the closed `network = "none" | "default"` policy at environment and
  lane scope, with lane precedence. `network = "none"` adds `--network none`
  to disposable lane containers; `network = "default"` retains Docker's
  default network. Explicit network settings now refuse non-ephemeral modes.
- Set `io_sync = "relaxed"` on the shared `tester-unified` environment and
  CMRU's separate `cmru-mutation` environment after the W0 host A/B. Durable
  lanes keep their lane-level policy; the built-in default remains `strict`.

### Testing
- Cover RG-256 network policy validation, precedence, ephemeral argv, dry-run
  disclosure, cgprofile socket mounts, and synchronized user documentation.
- Keep the fake Docker log-stream shim's polling child in its wait scope during stall cleanup (RG-254).
- Hold the parent in the `$!` registration window until stall cleanup sends TERM (RG-254).
- Replace the RG-109 interruption test's stdout-pipe completion oracle and
  fixed deadline with file-backed output plus process-event waits. The
  stdout-holder regression uses ready/release pipes and verifies the child is
  live after its parent exits; apply the same synchronization to the immediate
  re-attach/follower tests (RG-255).
<!-- cmru: pending release notes end -->

## [25.4.1] - 2026-11-09
<!-- cmru: generated -->
<!-- cmru: source-end=25f571124237a82de3dff3029d9c4be65e474f77 -->

### Fixed
- fix(run-gate): scope Cowtree probe route to lane (RG-251) (26a203e2b)
- fix(run-gate): guard Cowtree importer routes (RG-251) (fb221e05a)
- fix(run-gate): put cowtree source on source-run Assay lanes (RG-251) (2e443acf9)
- fix(run-gate): harden selftest stall evidence path (RG-246/247/248) (081b2e9f6)

### Documentation
- docs(run-gate): correct the CGProfile observer and control GIDs (fa323e685)
- docs(run-gate): file RG-251, RG-252 (cowtree PYTHONPATH in three r2 lanes, host Docker GID publisher) (2c2ea7099)
- docs(run-gate): file RG-246..RG-250 (selftest fake-docker -f match, evidence-capture timeout, stall-test timeout, stale cross-namespace inflight record, observer preflight vs RUN_GATE_PROFILE=off) (f15e5647a)

### Testing
- test(run-gate): widen the RG-246 evidence-capture failsafe alarm to 60 s (host-load independence, re-review nit) (b86efa8c3)
- test: harden run-gate selftest oracles (8f60932ae)

<!-- cmru: pending release notes begin -->
### Fixed
- Harden the selftest stall path and evidence cleanup: match fake-docker
  streaming flags on argv boundaries (RG-246), bound `docker logs` evidence
  capture so `rm -f` still runs (RG-247), and bound the end-to-end stall tests
  with the existing alarm guard (RG-248).

### Testing
- Disable Git auto-maintenance in test repositories so its detached helper is
  not mistaken for a leaked lane child by `TestStallEndToEnd`.
<!-- cmru: pending release notes end -->

## [25.4.0] - 2026-11-08
<!-- cmru: generated -->
<!-- cmru: source-end=d6b9b182e7400150f79675533829723016dc584a -->

### Fixed
- fix(run-gate,cgprofile): estate pairing sweep excludes helper-gate troves with a guard; cgpd doctor -> cgprofiled doctor in run-gate E3 text (1d6c89c86)
- fix(cgprofile): harden liveness kill confirmation (d4507aba8)
- fix(cgprofile): fail safe across liveness monitor gaps (877f80438)
- fix(run-gate): validate cgprofile endpoint values, recorded recovery endpoint, doctor WARN (WP-E3 fix round) (6ba7e05d4)

### Changed
- Merge origin/main into cgprofile-3-20261107 (cgp-fs fix rounds land on the renamed tree) (95439b3d6)
- Merge remote-tracking branch 'origin/main' into cgp-fs-20261107 (2e372a220)
- refactor: point the estate at cgprofile (cmru, tester-unified, run-gate, mdt-cockpit, rigor-record, assay, ciu, root files) (246b30136)
- run-gate: resolve cgprofile endpoints from environment (7447b997e)

### Testing
- test(run-gate): pin container-lane recorded endpoint, root observer rule, alphabet rules, source literals (WP-E3 round 2) (9bf396704)
- test(run-gate): cover observer directory colon refusal (diff coverage) (e1fb0ffc1)

<!-- cmru: pending release notes begin -->
### Fixed
- Accept cgprofile's additive `unknown` watch state and continue consuming later verdicts without reporting an unknown lane as stalled (RG-245).

### Changed
- Run-Gate now resolves cgprofile control and observer endpoints only from
  `CGPROFILE_CONTROL_SOCKET` and `CGPROFILE_OBSERVER_SOCKET` in its process
  environment. `[profile].socket_path` is refused; observer mounts use an
  identity read-only bind and pass the same path through
  `ASSAY_RESOURCE_OBSERVER_SOCKET`. Missing required variables name
  `cgprofiled doctor` and the host endpoints record as the remedy. `RUN_GATE_PROFILE=off`
  explicitly opts out of profiling; observer lanes still require both endpoints.
  Endpoint values are shape-validated (absolute path over `[A-Za-z0-9_./:@+-]`,
  no `..`/empty/`.` components, no trailing `/`, observer directory never `/`)
  before they reach any Docker argument. `run-gate doctor` reports an unusable
  control endpoint as a WARN and continues. Recovery (re-attach, promoted
  follower) stops a profiler session on the control endpoint recorded in the
  run record (`profile_control_socket`) and reports a record without one.
<!-- cmru: pending release notes end -->

## [25.3.0] - 2026-11-07
<!-- cmru: generated -->
<!-- cmru: source-end=a620a668945454a24cef2343bf3e3fd7c4957951 -->

### Added
- feat(run-gate): per-level cgprofile socket layout, new-only preflight, host Docker GID from override or docker.sock (RG-243) (4f049b8df)

### Fixed
- fix(run-gate): close host socket review findings (0f84d4243)
- fix(run-gate): strict Docker GID source (override rules shared with Assay, non-unix DOCKER_HOST and root-group socket refused), GID-bearing collision messages, cockpit-mapping test, cutover wording, RG-152/RG-243 reconciliation (b6a21beb3)

### Changed
- run-gate: drop the out-of-scope docker-logs process-group change (broke 10 fake-Process tests); effective GID wording in preflight docstring (a6e513f2e)
- run-gate: apply host service socket amendment (f9d34a449)
- Merge origin/main into sockets-rg-20261105 (CHANGES.md: keep both Changed bullets) (0807db258)

### Documentation
- docs: reconcile RG55 socket contract text (98c0a860c)
- docs: reconcile RG55 socket contract mirrors (651d0c39f)

## [25.2.1] - 2026-11-06
<!-- cmru: generated -->
<!-- cmru: source-end=9e802ce2b0bebd09ee88805e49b7ddb51bab269c -->

### Changed
- chore: retire modern-debian-tools-python-debug; mdt-cockpit is its successor (2015c4e00)

<!-- cmru: pending release notes begin -->
### Changed
- The per-level cgprofile socket layout and its observer GID preflights were
  introduced under RG-243. WP-E3 / RG-244 supersedes that interim endpoint
  selection: Run-Gate reads the host-published values from its process
  environment, and the observer lane mounts the observer directory at the
  same host and lane path. The strict Docker GID source order and socket GID
  checks remain as described in the RG-243 release entry.
- `DEFAULT_HOST_IMAGE` (the host image when `RUN_GATE_HOST_IMAGE` is unset) is now
  `ghcr.io/volkb79-2/mdt-cockpit-devcontainer:trixie-py3.14-php8.5-latest`. The previous
  default, `modern-debian-tools-python-debug-vsc-devcontainer`, belongs to the retired
  predecessor project and is no longer built; `mdt-cockpit` is its successor.
<!-- cmru: pending release notes end -->

## [25.2.0] - 2026-11-05
<!-- cmru: generated -->
<!-- cmru: source-end=ba215f35b624e16a35d2ca1ea0c7d80e4bad03c1 -->

### Added
- feat(run-gate): self-explaining lane container names + run-gate.* labels (RG-242) (5da36a9c2)

### Fixed
- fix(run-gate): selftest lane memory 1g -> 2g (measured peak 1021 MiB; oom_kill forced ERROR in the 25.2.0 release gate) (c1b8a0190)

### Testing
- test(run-gate): pin selftest memory 2g; clarify the capped footprint comment (23ab7c6ac)
- test(run-gate): dry-run/live argv equality ignores the volatile run-gate.started label (RG-242) (fb6e84e8c)
- test(run-gate): adapt fake-docker helpers and label assertions to RG-242 names (10ade8025)
- test(run-gate): kill R2 survivors in --list --json (RG-169) (327d84744)

<!-- cmru: pending release notes begin -->
### Changed
- feat(run-gate): lane containers are named `<repo>-run-gate-<project>-<lane>-<sha8>-<yymmdd-HHMM>-<ns9>` (was `run-gate-<repo>-<lane>-<pid>-<epoch>`, which read as `run-gate-<40-hex>-...` for release checkouts) and carry labels `run-gate.repo/project/lane/commit/started/name-schema` (+ `job`/`campaign` from `RUN_GATE_JOB`/`RUN_GATE_CAMPAIGN`). Tools should filter by label; the old `^run-gate-` name match stays valid for containers started before this change. remote-gate cleanup and run-jobs-window match both generations (RG-242)

### Testing
- test(run-gate): kill the three R2 survivors in `--list --json` (host env without docker, container env with docker, key-sorted flushed output) (RG-169)
<!-- cmru: pending release notes end -->

## [25.1.2] - 2026-11-05
<!-- cmru: generated -->
<!-- cmru: source-end=f4039e883df073d66ea87014112bb13d3c44d209 -->

### Fixed
- fix(run-gate): sanitise quoted untrusted text, normalise CoW mount check, e2e wiring test (review of RG-167/168) (5de1ced80)
- fix(run-gate): placement handshake ignores runner preamble (RG-167); exec CoW root forwarded only when mounted (RG-168) (955c3dcee)
- fix(run-gate): exec-mode docs and refusals (RG-165, RG-166); cmru KI-126 triage plan (d2a7ff436)

### Changed
- Merge main into rg-167-168-20261105 (3399c6dcc)
- backlog: ciu CIU-191 worktree rm hit main stacks; run-gate RG-167/168; pwmcp PWMCP-34 (found in netcup-api-filter@3786024) (452149954)
- backlog: cmru KI-126 per-interpreter bundle builder; run-gate RG-165/RG-166 exec-mode docs (c70641b6f)

### Testing
- test(run-gate): in-process cover for last_output, dry-run CoW note, container_mode_hint (diff-coverage floor) (f4039e883)

<!-- cmru: pending release notes begin -->
### Fixed
- fix(run-gate): the placement handshake ignores unrelated lines the runner prints before its readiness marker (e.g. the `[ksm-optin]` LD_PRELOAD line), bounded to 64 KiB; only the exact marker with the placement nonce is accepted, a wrong-nonce marker or a missing marker is still an error (RG-167)
- fix(run-gate): an exec lane forwards `COWTREE_MODE=auto`/`MDT_COW_ROOT` only when the runner container mounts that path; otherwise they are dropped and the plan line reads `not forwarded (no mount): ...`, so assay no longer refuses with `MDT_COW_ROOT does not exist` (RG-168)
- fix(run-gate): untrusted text quoted on verdict/error lines (`last_output`, placement-handshake preamble) is sanitised (printable ASCII, `;` replaced, secret-looking values redacted, capped at 160) and `last_output` is a JSON-quoted field; the exec CoW mount check uses `docker inspect --type container` and a normalised path comparison (rejects `..`)
- fix(run-gate): the exec-mode "no ciu.global.toml" refusal states that the file exists only in a ciu-managed worktree (`ciu worktree create|adopt`) or the main checkout, and names the project's declared `mode = "ephemeral"` environments as alternatives (RG-166, RG-165a)
- fix(run-gate): a `command-exit-map` ERROR verdict line echoes the last non-empty line of the lane's combined output as `last_output` (RG-165b)

### Documentation
- docs(run-gate): CONSUMERS.md states the exec-mode container-name derivation rule (`<project_name>-<environment_tag>-<environment name>`, environment name = ciu service name, several runners) and the plain-`git worktree add` limitation; DESIGN-GUIDE cross-reference (RG-165, RG-166)
<!-- cmru: pending release notes end -->

## [25.1.1] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=35fab5ce40b5e7860fab4deebc0d6adc0030f777 -->

### Fixed
- fix(run-gate): run_gate_profile xdist hook optional; no INTERNALERROR without xdist (RG-164) (35fab5ce4)

## [25.1.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=436c6b69f5aa030dc9d1173edfc741903002715f -->

### Added
- feat(assay): isolation.materialize = tmpfs-worker, one restored-in-place tmpfs tree per mutation worker (B223) (14930488a)
- feat(assay): R2 lanes declare jobs_max and run-gate jobs=auto (assay-jobs audit) (fe53428a8)
- feat(run-gate): RG-161 --list --json, the lane inventory with derived rigor (rigor-evidence RG-d) (1d9739420)
- feat(cgprofile): machine/1 facts, persisted host CPU benchmark reader, score table fallback, steal time (rigor CP-1, CP-58) (8fb865420)

### Fixed
- fix(run-gate): RG-161 tolerate arg namespaces without json; list --json tests (385d14eab)

### Changed
- Merge branch 'assay-jobs-audit-20261105' (5cda69dc0)
- Merge branch 'fix-assay-mat-20261105' into assay-tmpfs-20261105 (5a9bb98e3)
- Merge branch 'rigor-cp1-20261105' (40941fb2f)

### Documentation
- docs: replace stale one-candidate-at-a-time comments (review LOW-1) (a44e2da85)
- docs(run-gate): RG-162 update with remote-run findings (582522c68)
- docs(run-gate): RG-162 backlog entry for load-sensitive flaky selftest tests (24958e04a)

### Testing
- test(run-gate): fix fake cgprofile daemon accept-thread fd-reuse race and lock-wait budget jitter (RG-162) (8bbc11d4d)

<!-- cmru: pending release notes begin -->
### Added
- `run-gate --list --json` (RG-161, SPEC R-55, rigor-evidence package RG-d): the lane inventory as one JSON document (`run-gate-list/1`) with `kind`, `environments`, `assay_lane`, a sequence's `members` and each lane's derived `rigor` (assay lanes from `assay lanes --json`; command lanes `["R0"]`, `declared-not-judged`; sequences `["R0"]`). A judge that cannot answer gives `rigor: null` and a reason. Plain `--list` is unchanged (three columns); `--json` with any other verb is still refused.
<!-- cmru: pending release notes end -->

## [25.0.2] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=892dcba8c98dcaac0e5b063c6281fc8c28ea9dfa -->

### Changed
- run-gate: backlog RG-160, CHANGES (14fbef874)
- run-gate: the unparsable cgprofile response warning names the response length and start (cf3e8af1a)
- run-gate: released-reader test skips only in a tagless snapshot (third documented structural exception), backlog RG-158/159, CHANGES (53fb00964)
- run-gate tests: hermetic bare-interpreter cowtree oracle, derive released tag (RG-158, RG-159) (f6ac2d38b)
- run-gate-project: map RUN_GATE_TMPDIR onto the assay lanes' TMPDIR (RG-157) (ed5658be2)

## [25.0.1] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=7ef33e037c7aee0b70636b64452cf408cb5ee8c6 -->

### Fixed
- fix(run-gate): RG-154 probe cowtree from the pinned pyz, name cheap_clone_reason; RG-155 assay lane budget in header; CP-56 canary tar race (vbpub canary-run.sh) (fc0ac39c9)

### Testing
- test(run-gate): cover the RG-155 budget helper (diff-coverage floor) (0af5fb3b2)

<!-- cmru: pending release notes begin -->
### Fixed
- RG-157: run-gate-project's `assay-r1`/`assay-r2` lanes map the state-root path onto the test command's `TMPDIR` with
  `[lanes.<n>.infrastructure] TMPDIR = "required-env:RUN_GATE_TMPDIR"` (the `env_passthrough` of `TMPDIR` carried nothing since RG-98), so in-process
  `doctor` tests no longer fail the mountinfo check on the container's `/tmp` overlay and R0 of the R2 baseline passes.
- RG-158: the RG-154 pinned-pyz oracle no longer assumes the interpreter lacks `cowtree` (its "without the artifact" half uses a `-S` interpreter), so it passes in
  the `tester-unified` lane image.
- RG-159: the released-reader compatibility test derives the older release tag from the `run-gate-v24.*` tags that exist and skips with a stated reason only in a
  tagless snapshot, instead of failing the assay lane R0.
- RG-160: the `cgprofile ctl <verb> produced an unparsable response` warning now names the response length and its first 60 characters (diagnostic for an
  intermittent lane-only failure of the reattach profiling test).
- RG-154: the `--jobs N>1`/`auto` cheap-clone capacity probe resolves `cowtree` from the pinned Assay zipapp (`python3 x.pyz` assay commands) instead of
  the lane image, and the refusal now names `cheap_clone_reason`; CONSUMERS documents the image requirements.
- RG-155: the lane header prints the Assay lane `budget` from `assay.toml` (it ends each attempt with LANE_TIMEOUT) next to the run-gate wrapper budget
  and warns when it is the smaller one. The plan-estimate comparison needs `assay plan --json` data and is left open.
<!-- cmru: pending release notes end -->

## [25.0.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=2cb72acb1e6ec650d2c9ffa852ee818091edbc55 -->

### Added
- feat(run-gate)!: reach the cgprofile daemon over the control socket only (RG-154) (c14b897f9)

### Changed
- Merge main into feat-rg-socket-only-20261104; renumber RG-154 to RG-156 (main's RG-154/155 are the dstdns pilot findings); move CHANGES entry to Unreleased (088c923db)
- Merge branch 'ops-dstdns-r2-20261104' (1e05860ad)

### Documentation
- docs(backlog): file RG-154, RG-155 and B213, B214 from the first dstdns native R2 pilot (fd834b932)

### Testing
- test(run-gate): drop the root-skipping real-socket permission test (the errno mapping is pinned by the parametrized case) (aaa8a02d1)

<!-- cmru: pending release notes begin -->
### Changed
- **BREAKING (RG-156): run-gate reaches the cgprofile daemon over its control socket only.** The
  `docker exec cgprofile-host-daemon cgprofile ctl ...` fallback is removed with its settings: the `[profile] transport`
  and `[profile] daemon` keys, the `RUN_GATE_PROFILE_TRANSPORT` variable and the `docker ps` check in `doctor`. Each is
  refused by name (exit 2), with no alias; delete the key or unset the variable. At that interim
  revision, `[profile] socket_path` (default `/run/cgprofile/ctl.sock`) supplied the endpoint;
  WP-E3 / RG-244 removes that key and reads `CGPROFILE_CONTROL_SOCKET` from the process
  environment only. The control protocol works against the current 1.x daemon (the operations
  run-gate uses, `version`, `host`, `status`, `start`, `stop` and `watch`, are unchanged; run-gate never sends `report` or
  `gc`). An unreachable socket degrades exactly as an absent profiler did (basic or rusage profile, one warning) and the
  warning now carries the CP-31 cause tag (`socket-not-mounted`, `socket-missing`, `daemon-refusing`,
  `socket-permission`). `doctor`'s "profile config" line shows `socket=` instead of `daemon=`; `--dry-run` prints the
  socket instead of the daemon name and transport; inflight records drop `profile_daemon`/`profile_transport` and
  `profile_ref` carries `socket_path` instead of `daemon`. Lanes need the `/run/cgprofile` directory mounted and the
  socket's group; a lane without access sets `RUN_GATE_PROFILE=off` as before.
<!-- cmru: pending release notes end -->

## [24.4.0] - 2026-11-04
<!-- cmru: generated -->
<!-- cmru: source-end=281c64123250d27c8abb9d9aee912846241556bd -->

### Fixed
- fix(run-gate): delta review H1-H3, M1-M3 (profile writes never fail a lane, selftest judges run_gate_profile, INCONCLUSIVE prints, resource env off argv) (f37283c6e)
- fix(run-gate): exec-cleanup SIGTERM deferral, secrets off argv, safe log creation, slice nesting, ERROR on uncaught exception, passwd guard (RG-114, RG-117a-e, RG-118) (4568a5340)
- fix(run-gate): admission resume binds the persisted owner; tombstones, collision wording, pid_ns grammar (RG-117e) (bdc80a4d2)
- fix(cgprofile): control socket safety and concurrency (CP-34, CP-31, CP-33) and finalize failure handling (CP-27 N9-N11) (05ea66bda)
- fix: footprint display, doctor and manifest read one I/O mode (RG-136) (270a15d83)
- fix(run-gate): R2 closeout forwards --coverage (RG-139); follower skips closeout (RG-115) (1b5ecf768)
- fix: judge both shipped modules, hunk-counted diff parsing, continuation lines (RG-116 items 3/4/6) and a precision-2 coverage floor (RG-122) (3fea77a5b)

### Changed
- Merge branch 'fix-cgp-1-20261104' (c82b11bd3)
- Merge branch 'fix-rg-2-20261104' (855007054)
- Merge branch 'fix-rg-4-20261104' (089f30791)
- Merge branch 'backlog-platform-20261104' (e69a27940)
- Merge branch 'fix-r1002-gate-ownership-20261104' (a1642a1e9)
- Merge branch 'finish-assay-rg-iob-1-20261104' (475d6e8c7)
- run-gate backlog: lane user owner with passwd overlay, socket-derived gids, default flip (RG-151..153) (ba48281ee)
- Merge branch 'rg-int-20261103' (773375d05)
- run-gate: resolve profile/xdist merge collisions (worker_nearest_rank/worker_distribution), harden observer argv test against ambient MDT_COW_ROOT (1dcd81881)
- run-gate backlog: RG-149 relaxed io_sync as the default for ephemeral lanes (eeb4a66d5)
- Merge branch 'fan-rg-xdist-20261103' into rg-int-20261103 (197e307ac)
- run-gate: contamination flag and per-lane resource profiles (RG-144, RG-145) (6b9972007)
- run-gate: xdist workers for command lanes, --scaling and --xdist-parity (RG-146, RG-147) (7273126b6)

### Documentation
- docs(run-gate): close RG-114, RG-117, RG-118 in the backlog with evidence (4bf1bc8c6)
- docs: RG-136 changelog, spec and backlog status (fa90b9357)
- docs(run-gate): RG-139 and RG-115 FIXED in backlog (1b5ecf768) (e7e415ef0)
- docs: point B103 and RG-56 at their archive tags after worktree close-out (94f3ee478)
- docs(run-gate): RG-150 runner-uid recipe for the worktree lane ownership failure (d85f61893)
- docs: close RG-116 items 3/4/6 and RG-122 in the backlog (e43bf0278)
- docs(run-gate): xdist workers and --scaling (README, SPEC R-54, CHANGES, backlog RG-146/RG-147) (c0596a172)
- docs(run-gate): file RG-144..148 (contamination flag, worker sizing for plain lanes, history record) (f19efb7d5)

### Testing
- test: execute run_gate_profile module-level code under coverage via a fresh module copy (b30b69e17)
- test(run-gate): cover the profile-dir chmod fallback and 0777 mode (143658faf)
- test(run-gate): conflict-marker git-failure test stops Git's upward search so a basetemp inside a checkout is not a git tree (9a6deaf40)
- test(run-gate): cover save_container_logs foreign-owner refusal and partial writes (RG-117b) (f99cf22e0)
- test: cover footprint io_sync fallback when lane settings do not resolve (RG-136) (ea5feeb30)
- test(run-gate): cover RG-139 coverage retention and disclosure branches (740d936fe)
- test(run-gate): closed-result and wheel-layout pins cover the workers runner and plugin module (64839d9df)

<!-- cmru: pending release notes begin -->
### Added
- RG-150: documented the runner-uid recipe (CONSUMERS.md "Runner uid: one owner for checkout, cockpit and lane") and filed the
  open preflight: checkout, cockpit user and lane user must share uid 1003, otherwise the `worktree` lane fails as
  `editable assay install failed` / `dubious ownership` / `MDT_COW_ROOT must be owned by ...`.
- RG-144: "time stalled on memory" is a contamination flag. One run-gate rule
  separates `self_limited` (the lane's own limit; printed as `memory limit
  reached N times`) from `contaminated` (ancestor reclaim, MDT PSI-guard
  overlap, or a stall of at least max(2 s, 0.5% of wall) the lane's own limit
  does not explain). Contaminated runs and subjects are stored with
  `contamination: {flagged, reasons}`, printed as `measurement contaminated
  (...); excluded from sizing`, and excluded from the history medians,
  `candidate_ram_from_history` and the R2 `jobs=auto` input. The R2 closeout
  lists contaminated `budget_exceeded` candidates with exact serial rejudge
  lines; new `--rejudge-contaminated` runs them.
- RG-145: per-lane resource profiles. `resource-profile/1` ingestion from assay
  12 progress `profile` objects and, in the compatibility window, assay <= 11
  numeric keys (`NO_MEASUREMENT` when neither exists); a bounded
  `.run-gate/profiles/<lane>.jsonl` sidecar of `lane-profile/1` records (200
  runs / 20,000 subjects, oldest-first, atomic); an optional `profile_summary`
  on history entries (history stays schema 2 and older versions still read
  it); cross-run percentiles recomputed from raw subjects; `run-gate history`
  prints the distributions and the status and contamination counts.

- RG-146: lane keys `workers` (int or `"auto"`), `workers_max` and
  `xdist_safe` for pytest-xdist command lanes, with the `{workers}` argv token
  and `RUN_GATE_WORKERS`; enforced cpu and memory caps (or cgprofile placement)
  required for `workers != 1`; `auto` sized from clean per-worker history
  (latest scaling run or the last two or more runs) with a declared
  `resources.worker_ram` or 1 GiB fallback; per-worker numbers and the
  selection stored in history entries; a serial recheck that reports a failure
  that only occurs at N > 1 as `XDIST_ISOLATION` (verdict FAIL, history outcome
  `inconclusive`); `--workers N|auto`; `--xdist-parity` with a stored proof;
  the `run_gate_profile` pytest plugin shipped in the wheel (pytest11 entry
  point).
- RG-147: `--scaling N,N,.. [--repeat N:R,*:R]` measurement mode that runs
  the baseline first, repeats a contaminated step once, and prints the
  speedup/efficiency/per-worker-memory table.

### Changed
- `r2_candidate_ram_p95_bytes` / `r2_candidate_ram_samples` and the history
  duration and resource medians are computed from clean profiles only.
- History keeps one entry per commit, io_sync and xdist worker count (was per
  commit and io_sync), so scaling steps do not overwrite each other; older
  versions still read the entries.
- `--scaling` and `--xdist-parity` end FAIL (exit 1, the closed table) with an
  INCONCLUSIVE-class reason (`XDIST_ISOLATION`, `scaling-contaminated`,
  `no-parity-evidence`) when the evidence is contaminated or missing; the run
  prints `INCONCLUSIVE/<reason>` and its history outcome is `inconclusive`. Only
  a real per-test outcome mismatch is a product FAIL.
- `DockerAdmission.resume` never adopts an admission record that has no
  `owner`, so a lane in flight across the upgrade acquires a fresh ticket.
- `workers_entry_is_clean` and `record_contaminated` read the `contamination`
  object on history entries.

### Fixed
- Fix (delta review H1): the `run_gate_profile` plugin never changes a lane verdict: a failed profile write
  (unwritable directory) or observer error is a stderr warning and `NO_MEASUREMENT`; the run's profile
  directory is made 0777 so a container user with another uid can write it.
- Fix (delta review H2): the selftest lane diff-judges `run_gate_profile.py` too (`--source`).
- Fix (delta review M1): all resource facts including `PYTEST_ADDOPTS` now ride in the docker client's
  environment (`-e KEY`), not on `docker run`/`docker exec` argv. (The env probe still carries only the
  non-free-text facts as `-e KEY=value`.)
- Fix (delta review M2): `save_container_logs` tightens an existing evidence directory to 0700.
- Fix (RG-139): the R2 campaign closeout forwards the lane's declared coverage
  artifact (`--coverage`, from the Assay inventory; only when the verdict and
  the artifact exist and the judge's `analyze campaign` knows the flag), retains
  it as `<run-id>.coverage.json` evidence when the analysis re-verified it, and
  names the analysis's `coverage.artifact_status` in the closeout line.
- Fix (RG-115): a follower (disowned record) no longer collects the Assay
  closeout; it prints `assay closeout: the owning client records it` and keeps
  no second evidence copy or spurious `unavailable` WARNING.
- Fix (RG-136): footprint display, `doctor` drift and `footprint --write` no
  longer mix strict and relaxed I/O-mode statistics. Manifest lane entries
  carry `io_sync`; the live footprint line and `doctor` compare against the
  same mode's history; a manifest without a mode is treated as strict and
  `doctor` names the migration (re-run `footprint --write`).
- Fix (RG-116 item 3, `tools/coverage_gate.py`): `--source` is repeatable and
  the selftest lane passes `run_gate.py`, `run_gate_admission.py` and
  `run_gate_profile.py`, so the modules shipped in the wheel are diff-judged too.
- Fix (RG-116 item 4): a hunk body is delimited by its header line counts; an
  added line reading `++ x` is no longer taken for a `+++` file header.
- Fix (RG-116 item 6): a changed continuation line of a multi-line statement
  (or the wrapped header of a `def`/`if`) is judged as the statement's first
  line through the AST `end_lineno`, so it no longer leaves the denominator.
- Fix (RG-122): the project sets `[tool.coverage.report] precision = 2` so a
  96.97% total fails `--cov-fail-under=97` instead of exiting 0;
  `tests/test_coverage_precision.py` pins it against real pytest-cov and
  CONSUMERS.md tells command-lane consumers to do the same.
- Fix (RG-114): the exec lane's cleanup `finally` runs under `deferred_sigterm()`, so a second SIGTERM
  during the profiling stop no longer skips the in-flight record clear.
- Fix (RG-117a): forwarded secret values (`forward_env`, the profile token) travel in the docker client's
  environment as `-e KEY`; `docker run`/`docker exec` argv, `/proc/<pid>/cmdline` and the printed argv
  carry names only. (Resource facts followed in the delta review M1 fix below.)
- Fix (RG-117b): `save_container_logs` creates the file mode 0600 at creation (`O_NOFOLLOW`, no
  chmod-after-write window), creates its directory 0700 and refuses a planted symlink or a foreign-owned
  file or directory.
- Fix (RG-117c): `slice_cgroupfs_dir` nests `a-b-c.slice` under `a.slice/a-b.slice/`, so `memory.max` of a
  three-part slice is read instead of admitting with a warning; the test that pinned the wrong value is
  corrected.
- Fix (RG-117d): an exception escaping `main()` prints its traceback and ends as ERROR (exit 2), not as
  Python's status 1 (a lane FAIL).
- Fix (RG-117e): `DockerAdmission.resume` binds the ticket to the owner JSON the lane persisted (a ticket
  name alone could be another gate's after an allocator reset); an exited ticket with malformed labels is
  a tombstone, not a live slot; only Docker's name-collision wording is a collision; `pid_ns` must be a
  canonical ASCII decimal; an empty or garbled `memory.max` means "no ceiling" instead of ValueError;
  `effective_image` is recorded after the `RUN_GATE_HOST_IMAGE` override; the host-PSI stall pause credits
  at most `PRESSURE_PAUSE_MAX_SECONDS` (30 min).
- Fix (RG-118): a lane that runs as an explicit `user` first checks `getent passwd "$(id -u)"` and refuses
  with exit 2 and a named line when the image has no entry for that uid.
<!-- cmru: pending release notes end -->

## [24.3.0] - 2026-11-02
<!-- cmru: generated -->
<!-- cmru: source-end=b0516afeb5ee33fd095fe827d0c8429d6a02432f -->

### Added
- feat(run-gate): enable native R2 jobs (36d7b97b5)

### Fixed
- fix(run-gate): address PR3 capacity review (5e1a2aae2)

### Changed
- Merge assay WP8 (verdict v17; gates green, Opus reviewed) (00b33b586)
- assay: add verdict schema v17 for 11.0.0 (755b0502f)

### Documentation
- docs(assay,run-gate): known issue for flaky-kill credit (B204, B205); RG-142 (6204dd4d7)
- docs(run-gate): file RG-140 (stall test leaked child) and RG-141 (idle exec-lock status on bind-mounted scratch) (ec555c502)
- docs(run-gate): file RG-139 (R2 closeout omits --coverage) (e03ef432d)

### Testing
- test(run-gate): specify native R2 jobs selection (03b5bd194)
- test(run-gate): tester-unified base package set includes tmux (5fd78a8e4)

<!-- cmru: pending release notes begin -->
### Added
- Opt native R2 Assay lanes into `jobs = N|"auto"` or `run-gate --jobs N|auto`; auto uses only enforced lane CPU/memory caps, candidate RAM declared or measured at p95, remaining candidates, Assay `jobs_max`, and Assay's cheap-clone requirement. Run-Gate records the selected count, candidate RAM source, and p95 samples in evidence/history. `--jobs` is sent only to Assay 11.0.0 or newer; an older or unknown judge remains serial unless an explicit parallel request is refused.

### Changed
- Convert IOBench's registered R2 lane to native Assay dispatch with `jobs = "auto"`; replace the legacy `assay.toml` `jobs = 1` alias with `jobs_max = 4`. This changes the campaign state directory and progress filename; an in-progress campaign using the former command-lane paths does not carry over.
<!-- cmru: pending release notes end -->

## [24.2.0] - 2026-10-31
<!-- cmru: generated -->
<!-- cmru: source-end=4d165498d46077dc72619d79b0175dc8b2ec08cb -->

### Fixed
- fix(run-gate): review fixes for CoW/io_sync delta (root alias guard, preload validation, history modes) (0a91bb36d)
- fix(run-gate): validate bind paths and resource overrides (a2141addf)

### Changed
- Cover resource validation and preload cleanup (f8693ddea)
- Fix resource gate selftest regressions (2ca6fc287)
- Add combined resource settings and IO sync delivery (da11e76b7)

### Documentation
- docs(backlog): file PWMCP and Run-Gate review findings (7b71b7748)

### Testing
- test(run-gate): cover non-text and empty mount path refusal (4d165498d)

<!-- cmru: pending release notes begin -->
- **CW4/IO1:** add combined `[resources]` settings with closed consumer
  subtables, CoW root pass-through, strict/durable/relaxed `io_sync`, and
  history separated by I/O mode. The bounded history count applies across
  modes. Relaxed ephemeral lanes receive a generated,
  read-only `/etc/ld.so.preload` from the tester image's eatmydata label;
  durable lanes refuse every `--io-sync` override, including `strict`; CLI
  I/O and CoW overrides are recorded and excluded from history.
  `ram_target` and `candidate_ram` are parsed and recorded as metadata only;
  `ram_target` has no command-line override.
- **CW4:** switch `RUN_GATE_EXTRA_MOUNTS` to Docker `--mount type=bind`, which
  refuses missing host sources instead of creating empty directories; reject
  mount delimiters in CoW, repository, and extra-mount paths before Docker.
- **IO1:** install `libeatmydata1` in tester-unified and publish its
  architecture-specific library path as an image label; mark IOBench R0–R1
  and R2 lanes `io_sync = "durable"`.
<!-- cmru: pending release notes end -->

## [24.1.3] - 2026-10-30
<!-- cmru: generated -->
<!-- cmru: source-end=fbb3a83752d74631651454033eec82825c3456da -->

### Fixed
- fix(nyxloom): harden usage CSV and source-version floors (2760e2723)
- fix: accept source Assay versions for selective runs (829f30db7)
- fix(tnt): close bounded review findings (725313854)

### Changed
- Merge nyxloom usage report feature (loader, pricing, windows, charts, HTML/PDF, CSV neutralization), run-gate version-floor fix, R2 inventory (luna-reviewed, whole-source gate green 100%) (f6dc2b950)
- Merge tnt 0.1.0 candidate: TrueNAS v27 TUI+CLI and cmru registration (luna-reviewed x3, r0-r1 943 passed 98.30%); pytest-cov backlog entry renumbered RG-110 -> RG-122 against the dev-wheel entry (c0421e29c)

### Documentation
- docs(run-gate): RG-121 section status matches its closure (c53dee982)
- docs: record RG-120/RG-121 rejudge outcomes (440ba36ed)

### Testing
- test: pin rejudge survivor oracles (f84b1a9b4)

## [24.1.2] - 2026-10-29
<!-- cmru: generated -->
<!-- cmru: source-end=4b69df9deb100f9a3f64b72c221d6e8bf9ca0fa3 -->

### Fixed
- fix(run-gate): reap helpers on exceptional exits (e55e1e9d5)

### Documentation
- docs(run-gate): reconcile final selftest evidence (b40c5f137)

### Testing
- test(run-gate): fix R2 survivor triage (a74394da0)
- test(run-gate): kill R2 mutation survivors (1e065b152)

## [24.1.1] - 2026-10-29
<!-- cmru: generated -->
<!-- cmru: source-end=2e62261a1d3450dd0cbbbaa5349fb8d7fe22ffbb -->

### Fixed
- fix(assay): keep unjudged native R2 incomplete (e6c864502)

### Changed
- Fix fake Docker child leak in killed-client test (4a6885c5c)

### Testing
- test(run-gate): scope daemon floor profiling child (08c8330e2)
- test(run-gate): keep fake child processes in test scope (6bf4566ea)
- test(run-gate): reap fake docker polling children (02844d364)
- test(run-gate): reap SIGTERM fake docker sleeper (886452561)
- test(run-gate): reap killed-client fake docker tree (9119d12ce)

## [24.1.0] - 2026-10-28
<!-- cmru: generated -->
<!-- cmru: source-end=39e502f03145e77dbc2cb07c85997d66c67e378b -->

### Added
- feat(run-gate): cgprofile 1.1.0 stop-incomplete retry; stop_forced and unconfirmed damon_cleanup disclosed (0f3e60667)

### Fixed
- fix(run-gate): deferred_sigterm restores a C-installed (None) handler as SIG_DFL; DESIGN-GUIDE drops the stale first-release SKIPPED claim (7629f095e)
- fix(run-gate): review round on 0e17e62b3 — stop-retry code reset per call, SIGINT deferred too, lane drops --allow-first-release, admission inspect race tolerated (77f13ba22)
- fix(run-gate): diff-coverage parser skips the no-newline marker and asks git for plain text; docs drift from the audit (0e17e62b3)
- fix(run-gate): RG-109 — SIGTERM during a lane's cleanup is deferred, the pre-wait window is disclosed, an interrupted run says so (14e8ab9ca)
- fix(run-gate): the Assay closeout's two analysis calls share half the remaining budget (review round 3) (81a7d3ee5)
- fix(run-gate): the campaign closeout never spends the lane's own budget (review round 2); CHANGES headings; stronger fetch test (076c381f5)
- fix(run-gate): 600 s R2 window before the plan; disclose unproven rigor (review RG55-FIN r2) (4eb554a4e)
- fix(cgprofile): CGP-110 review fixes: own-cgroup slice proof, wedged-worker escalation, shutdown force (ac7e17e7b)
- fix(cgprofile): report an unconfirmed DAMON teardown to the consumer (Sol B3) (c201d69b6)
- fix(run-gate): arm the post-command liveness bound only for R2; review RG55-FIN fixes (071742f7c)
- fix(run-gate): bound R2 baseline liveness without changing verdicts (0d6c8c2f5)

### Changed
- Merge remote-tracking branch 'origin/main' into fable-run-gate-20261027 (a9c28b683)
- Merge origin/main into fable-run-gate-20261027: reconcile RG-110 to the reviewed tester-unified --run-gate-published mechanism (drop the duplicate --run-gate-release flag, fetch-run-gate-release.py and its test) (c589a5d9a)
- run-gate: review round 1 fixes (config-example marker, head_commit test fakes, user only for ephemeral, v6 reader note) (08bf08055)
- run-gate: land parked B108 phase 2 closeout + ciu worktree record v6 reader, RG-106 environment user, RG-110 published-wheel tester image (3b1ea94dd)
- Merge cgp-110-20261021 (6ea5ef2fb): CGP-110 / Sol blockers B1-B6 for cgprofile 1.1.0 (keep CIU-150 and CIU-151) (68762c9ca)
- run-gate: drop unreachable fallback_announced guard in bare-host watch (8ffd52068)
- Merge origin/main into rg55-fin-20261021 (gate the integrated tree) (1bbeda5a8)
- Merge origin/main into int-02-20261021 (gate the integrated tree) (62497cb0a)
- BL-01: review fixes - label facts vs hypotheses, drop out-of-repo citations (e79dd01aa)
- BL-01: renumber filed entries to free IDs (RG-108->RG-109, CIU-150->CIU-151, CP-24->CP-27) (4d384174c)
- BL-01: file backlog entries RG-108, CIU-150 (+ CIU-134 third reproduction), CP-24 (d5761487d)
- docs/test: INT-02 review fixes I-01..I-07 (f4267688a)
- backlog(run-gate): file RG-107 (a test reads local release tags, so assay-r1 fails in R0 on a tag-less snapshot) (d575647c1)
- tester-unified: Docker's pinned docker-compose-plugin instead of Debian's docker-compose (INT-01 D-006 decided) (2f33410e2)
- INT-01 fix round 2: base pull, marker guard, tester-base identity (reviews A-13..A-17, B-08, B-09) (792bcadc9)
- mdt-cockpit README: resolve committed conflict markers; add a repo-wide marker guard (review A-01) (236cd57fe)
- INT-01 gate fixes: overlap tests, bootstrap oracle, topos lane, mattermost drift (fbe8720e5)
- Merge mdt-home-persistence-20261018 (daf47a2e9) (INT-01 step 4) (5e2dff706)
- cmru image tests: parse every run-gate.toml for host users incl. [assay] defaults and central lanes (V5); RG-106 filed (D-007) (c461f1086)
- tester-base: minimal gate base image; tester-unified, wheel-builder and run-gate host move onto it (MDTC-02 T1-T5, T9) (d8f5fda2f)

### Documentation
- docs(rg55): record the R2 budget decision (keep 4h) in the final report (ffdd33223)
- docs(rg55): final wave report, backlog reconciliation, RG-105 duplicate -> RG-108 (295bbbd88)
- docs(run-gate): INT-02 round 2: correct __revision__ and RG-82 D3/Q9 statements (R2-01..R2-03) (3a4e9329a)
- docs(run-gate): RG-62 FIXED status + RG-SMALL report (historical, annotated) (04ea71c41)
- docs(run-gate): mark RG-82 design as historical record (24.0.0/24.0.1 shipped) (d09391f09)
- docs(run-gate): RG-82 design - record operator resolutions Q1-Q9, D7 cockpit-provided wheels, package M (mdt image) (9546e8801)
- docs(run-gate): RG-82 design for run-gate 24.0.0 on cli-extended (48f6e8131)

### Testing
- test(run-gate): the interrupted-run line is pinned for SystemExit and KeyboardInterrupt (RG-109) (b02e6f10b)
- test(run-gate): missing optional test dependencies FAIL by default; the gate names every skip (9f3e4f56d)
- test(run-gate): cover the closeout reader's grown-file and read-failure paths and the unknown expected exit (03fc816b0)
- test(run-gate): cover the closeout artifact reader and stderr hint (diff-coverage floor) (385a15593)
- test(run-gate): closeout-aware fakes (head_commit, assay analyze) for ten lane tests (c4c31c6c0)
- test(run-gate): RG-107 make release-body changelog test independent of ambient tags (ca4be1bac)
- test(run-gate): cover bare-host double-idle in-process watch announcement (d48940530)
- test(run-gate): RG-62 make the two order/timing-sensitive selftests deterministic (a2f7152b1)

<!-- cmru: pending release notes begin -->
### Added
- A live `kind = "assay"` lane now runs Assay's `analyze campaign` over its own
  verdict, progress, state directory, judged commit and actual exit, and
  retains the JSON and text closeouts as
  `<evidence dir>/lanes/<lane>/<run id>.campaign.{json,txt}` with a `closeout`
  entry in the run record. The lane's verdict, exit and reason are never
  inputs to or outputs of the closeout; its own outcome is one of `complete`,
  `incomplete`, `evidence_error`, `unavailable`, `invalid`, `retention_error`
  or `not_applicable` (only for claims that are all computed, verified by
  Assay, with valid unique rigors/statuses and reason codes, none R2; malformed
  or unverified claims are analyzed instead). A `kind = "command"` lane is
  never analyzed and has no opt-in (B108 phase 2, SPEC R-38, Assay A-497). The analysis only uses budget
  the lane did not need: the analysis runs twice (json, then text) and each
  call gets at most a quarter of what remains of the lane's `budget` (the pair
  never more than half; capped at 900 s per call); the closeout is skipped
  when under 40 s remain, a json call that times out skips the text call, and
  a skip or timeout is named in the closeout's "unavailable" reason. So it can
  never turn a lane that finished in budget into BUDGET_EXCEEDED. (Review
  round 3: the round-2 cap was half PER CALL, so the pair could spend nearly
  the whole remainder.)
- Note (RG-110): a tester-unified image for ANOTHER tool's release gate is built
  from the PUBLISHED Run-Gate wheel with `tester-unified/build-image.sh
  --run-gate-published latest|X.Y.Z` (staged, digest-verified, by
  `tester-unified/fetch-run-gate-wheel.py`; runbook in
  `tester-unified/docs/CONSUMERS.md`). That mechanism shipped from the
  tester-image stream; this wave's duplicate (`--run-gate-release`,
  `fetch-run-gate-release.py`) was dropped at merge. The default stays the
  source-tree wheel for Run-Gate's own candidate gate.
- Change (cgprofile 1.1.0): `ctl stop` is retried while the daemon answers
  the error code `stop-incomplete` (the sampling worker is still running and
  the session keeps its resources) — four attempts 2 s apart; the daemon
  finalizes anyway after the third consecutive incomplete attempt. 24.0.1 gave
  up on the first refusal and lost the whole summary (`resources: null`). A
  summary that carries `stop_forced` (finalized while the sampler ran;
  resources may be incomplete) or `damon_cleanup.confirmed == false` (DAMON
  teardown unverified, which is not "DAMON off") is recorded verbatim in
  `resources` and disclosed as the lane's one profiling WARNING line, suffixed
  "profile recorded with this caveat"; the verdict is untouched (R-36h).
- Fix (RG-109): interrupting run-gate (SIGTERM / Ctrl-C) during the wait on
  an ephemeral lane always removes the container and clears the in-flight
  record: a second SIGTERM arriving while that cleanup runs (daemon `stop`,
  up to 30 s) is now deferred until the cleanup is done instead of raised in
  the middle of it, which is what left the orphan RG-109 was filed for. An
  interruption between a successful `docker run -d` and the wait keeps the
  container and record (adoptable by the next invocation, as before) and
  now says so, with the exact `docker rm -f <name>` and the note that the
  budget is not enforced unattended. Every interrupted run prints one
  `interrupted before a closed result` line (it printed nothing and exited 2).
  README "Interrupting a run"; remainder RG-114. Backlog: RG-112..RG-118
  filed (RG-116/117 are the 2026-10-27 audit's unverified candidates),
  ciu CIU-152 (the schema-v6 producer contract the v6 reader expects).
- Fix (RG-116 item 2): the selftest lane no longer passes
  `--allow-first-release` to the diff-coverage gate: stable tags exist, so a
  checkout that cannot see one (a `--no-tags` clone) is an ERROR instead of a
  `SKIPPED` exit 0 that read as green. Only `tools/release_candidate.py`'s
  prepare step may accept a first release, after checking origin's tags.
- Fix (RG-117, admission): a container removed between `docker ps` and
  `docker inspect` (another gate's tombstone reap or ticket release) made
  `inspect` exit 1 and the whole admission ERROR; the surviving objects are
  kept when stderr says only `No such object`; any other failure still refuses.
- Fix (review of the cgprofile retry): `ProfilerClient._ctl` clears the
  refusal code before every call, so a `stop-incomplete` followed by a carrier
  timeout or an unreachable daemon is not retried four times (~2 minutes).
- Fix (review of RG-109): `deferred_sigterm` defers SIGINT as well as SIGTERM
  (README said "SIGTERM / Ctrl-C"); a deferred Ctrl-C comes back as the
  KeyboardInterrupt Python would have raised, a SIGTERM wins. README names the
  two limits: the handlers are installed a few statements into the cleanup,
  and a supervisor's SIGKILL timer cannot be outlasted.
- Fix (RG-116 items 1 and 5, `tools/coverage_gate.py`): a `\ No newline at
  end of file` marker was counted as a context line, so every `+` line after
  an old side without a trailing newline was attributed one line too far and
  a changed last line could leave the diff-coverage denominator; and the
  `git diff` the gate parses is now requested as plain text (`--no-color
  --no-ext-diff --no-textconv`), so a colouring or external-diff user config
  can no longer turn the gate into "0 changed lines, SKIPPED".
- Docs: every "exit 3" that the code answers with ERROR 2 (stall, not a git
  work tree, ambiguous inspect — SPEC, CONSUMERS, `--help`); SPEC's flat
  `timeout 900` closeout claim; SPEC R-33 calling the selftest lane
  `bare-host`; the `user` key in CONSUMERS; the README status header; the
  backlog index (RG-106/RG-109 statuses, RG-110..RG-119 rows). Remainder
  RG-119.
- Fix (tests): missing optional test dependencies FAIL by default
  (`tests/_testdeps.py`, opt out with `RUN_GATE_ALLOW_MISSING_TEST_DEPS=1`);
  the selftest lane runs pytest with `-rs`. The pre-24.1.0 candidate gate's two
  unexplained skips were a not-applicable parametrization (ciu8 has no
  run-gate.toml; now filtered at collection) and the real-container smoke
  test, the one documented structural exception (no Docker socket inside the
  lane container; `RUN_GATE_REQUIRE_CONTAINER_SMOKE=1` makes it fail). That
  smoke test had never run end to end and is fixed (RG-112: `git gc` cannot
  lock a sibling worktree's read-only admin dir on git >= 2.4x; the lane keeps
  `repack`/`prune`).
- Add (RG-106): an environment may declare `user = "invoker"` (the invoking
  process's `uid:gid`, derived at resolve time) or a numeric `uid[:gid]` for an
  `ephemeral` environment; it is passed as `--user` to the lane and probe containers, so
  files written into the bind-mounted worktree are owned by the worktree's
  owner even on an image that runs as root. A malformed value, or `user` on a
  non-`ephemeral` environment, is refused at load. A declared `user` wins over
  the `RUN_GATE_HOST_IMAGE` default. The check that the image has a passwd
  entry for the resolved uid is not implemented (RG-106 oracle 5 stays open).

### Changed
- Fix: a ciu worktree record whose schema is newer than the reader (v7+) is
  refused with the explicit-`--base` remedy instead of being read as v1-v5
  (v6 already changed the meaning of `base_ref`). Supersedes the pre-v6
  "unknown schema still reads" test.
- Fix: read ciu worktree record schema v6 (reader only: no ciu on this tree emits v6 yet; until it does, every record is v1-v5 and reads as before). `base_ref` is now a pinned fork SHA
  there, so Run-Gate takes the moving base from the new `base_branch_ref` (a
  canonical local branch name) for its absorption/freshness checks and returns
  the validated `fork_point_sha`; a null, missing, malformed or unsafe branch,
  or missing/inconsistent SHA evidence, is refused with a reason and an
  explicit-`--base` remedy. v1-v5 keep the symbolic `base_ref` reading, and a
  frozen-SHA `base_ref` there is refused with the same remedy. The branch is
  never inferred from a SHA, tag, remote-tracking ref or default.
- Fix (RG-55, baseline liveness): the in-process assay progress fallback now
  bounds the R2 baseline. It follows Assay's `command_started` /
  `command_running` heartbeat (300 s minimum idle bound, reset by each tick)
  and keeps that bound from `command_finished` until the `plan` arrives
  for a lane whose judge inventory PROVES it declares R2 (a `plan` will
  follow), as a 600 s bound because Assay runs its R1 judge unheartbeated in
  that window (253 s measured); an unprovable lane gets none and prints one
  disclosure line; an R0/R1 lane gets only the command-phase heartbeat bound, because
  its judge phase after `command_finished` (coverage, changed-line coverage)
  legitimately writes nothing for minutes (measured up to 253 s). The
  post-plan bound is unchanged. A stream holding only the `run` header remains
  disclosure-only. Run-gate now requests the Assay heartbeat explicitly
  (`--progress-heartbeat 60`) and refuses, at load, an assay lane whose
  `stall_timeout` is below 120 s (twice the heartbeat), which would otherwise
  stall a healthy baseline. The watch is armed for
  an assay lane even when profiling is disabled (exec, bare-host and
  container lanes). Bare-host fallback polling uses `wait4(WNOHANG)` at the
  progress cadence and still reaps the exact child, so rusage accounting is
  kept. A progress watch that raises, or a daemon watch that cannot be
  re-attached, is disclosed and degrades to ordinary waiting instead of
  affecting the lane's exit. A stall remains an infrastructure outcome.
  Ported as a third version of the unmerged `a612d8460` against current main.
<!-- cmru: pending release notes end -->

## [24.0.1] - 2026-10-18
<!-- cmru: generated -->
<!-- cmru: source-end=cc20c5be371fd1271be8acce1ec22d4c9b78f9df -->

### Fixed
- fix(run-gate): prove a first release against origin's tags (cc20c5be3)
- fix(run-gate): restore 24.0.0 history and bind tester base before build (5d5800bce)
- fix(run-gate): bind bootstrap image inputs to verified wheel bytes (eeb4e461b)

<!-- cmru: pending release notes begin -->
### Changed
- Fix: the release preparation now consumes the documented tester-image
  overrides. `RUN_GATE_TESTER_UNIFIED_BASE_IMAGE` selects the base,
  `RUN_GATE_TESTER_CLI_EXTENDED_RESOLVE` accepts only `source`, `pinned` or
  `latest`, and `latest` requires `RUN_GATE_TESTER_CLI_EXTENDED_SHA256`, the
  published wheel's digest; that digest is refused with any other mode. Invalid
  overrides refuse before any wheel or image build. The built image must label
  the expected cli-extended digest and the requested base
  (`org.vbpub.tester-unified.base-image`, new) before the gate may use it.
- Fix: release preparation no longer treats an empty local tag listing as a
  first release. It reads origin's `run-gate-v*` tags and accepts a first
  release only when origin shows no stable tag. It refuses when origin cannot
  be read, when its listing is malformed, or when origin has a newer stable
  release than the checkout. The version-newer refusal is unchanged.
- Fix (behavior change): the Assay judge no longer inherits the state-root
  path as `TMPDIR` when that root is inside the judged worktree, so the default
  in-repo `.run-gate` root works for snapshot-isolated R1-R3 lanes instead of
  ERRORing before R0 on Assay's scratch rule (RG-98). The path is exported as
  `RUN_GATE_TMPDIR` (always) and as `TMPDIR` only for a root outside the judged
  worktree. A lane whose test command relied on `TMPDIR` from `env_passthrough`
  with an in-worktree root now maps `RUN_GATE_TMPDIR` in `assay.toml`
  (`TMPDIR = "required-env:RUN_GATE_TMPDIR"` under `[lanes.<n>.infrastructure]`;
  CONSUMERS). The interim preflight refusal and its judge-inventory probe are
  removed.
- Fix: inject Git `safe.directory` only through `GIT_CONFIG_COUNT`, appended at
  the count the lane's environment already carries instead of overwriting index
  0, with no global config file, lock file, or mutual-exclusion mechanism
  (RG-99). Supported Git floor 2.38: an older `git` is refused at lane start-up
  with exit 2 naming the floor, and a non-integer `GIT_CONFIG_COUNT` is
  refused rather than clobbered. Lanes no longer pin `GIT_CONFIG_GLOBAL`. Live
  concurrent exec-mode acceptance remains open.
- Fix: help, `--list` and an omitted lane never resolve imported Assay
  inventory; `doctor`, `--check-env`, and `history` / `footprint` over every
  lane (including `footprint --write`) do, and refuse with the runner remedy
  when the judge is unavailable instead of reporting a clean result or writing
  a manifest without the imported lanes (RG-100).
- Docs/fix: correct the `bare-host` mode contract; the undefined-environment
  refusal now names the exact declaration for `bare-host` and for `host`, and a
  `migrate-modes` command that the loader accepts (the central config for an
  inherited lane); `migrate-modes` also materializes names referenced only by
  `[assay]` / `[assay.import]` (RG-101).
- Fix: `doctor` no longer crashes with `KeyError: 'environment'` on a
  `kind = "sequence"` lane; it reports each member with its environment facts
  and names malformed members, and `--check-env` skips the sequence itself
  (RG-103).
- Fix: the tester image installs Debian `docker-cli` / `docker-compose` only
  when the base lacks a Docker client or compose plugin, so the MDT base's
  `docker-ce-cli` / `docker-compose-plugin` are no longer overwritten or
  rejected by dpkg; both bases are covered by an executable oracle.
- Docs: fix the doubled backslash in the CONSUMERS zero-release bootstrap
  example.
<!-- cmru: pending release notes end -->

## [24.0.0] - 2026-10-17
<!-- cmru: generated -->
<!-- cmru: source-end=7a9717e9d04bb50ab5159081abf1dd1c1305c7dc -->

### Added
- feat(assay,ciu,cmru,cgroup-profiler,nyxloom,run-gate): complete integrated release wave (1fa737782)
- feat(run-gate): make wheel SemVer the only supported interface (9a0e192ab)
- feat(run-gate-project): map contract-2 observation outcomes (5c90457f7)
- feat: add contract-2 resource event attribution (90dc9078d)
- feat(rg55): adopt observer contract 2 and local events (2b1bd7f39)
- feat(cgprofile): expose local and hierarchical event evidence (135bcb4da)
- feat(rg-89): observe native mutation resource limits (219997c93)

### Fixed
- fix: close remaining release wave review findings (edac3e69c)
- fix: bind release gates to exact tool candidates (cd673fecd)
- fix: bound memory for ephemeral gate lanes (731be2b4e)
- fix: close release-wave followup findings (08632f747)
- fix: close release-wave review findings (49e4be092)
- fix(run-gate): report incomplete env scans and close R1 coverage (a0dbfca41)
- fix(run-gate): make diff coverage rename aware (e87bb48d0)
- fix(run-gate): verify assay runner verdict agreement (e37da4267)
- fix: bound Assay refusals and harden observer setup (ad173675f)
- fix(run-gate): match assay runner and verdict exit codes (f79055e21)
- fix(run-gate): bind placement readback to lane token leaf (3b6a4ab41)
- fix(run-gate): reject failed profiler responses and foreign watch verdicts (8e6af75f9)
- fix(run-gate): block lane body until requested placement is verified (aee194b7e)
- fix(run-gate): reconcile daemon watch verdict authority (34497084a)
- fix(cgprofile): refuse placement that empties origin scope (465f67d06)
- fix(run-gate): default tester gates to three CPUs (3ccb75280)
- fix(run-gate): keep socket fixtures short and isolate host daemon (0cef72e26)
- fix(run-gate): repair P5 dry-run and selftest preflights (96239fe64)
- fix(run-gate): make restored P5 selftests portable (3cc1ef2de)
- fix(run-gate): use resolved slice variables in lane banner (baee9f92e)
- fix(rg89): align leaf-counter oracle and close RG-45 index (7f2340729)
- fix(rg89): serialize shared-leaf R2 and verify peer capability state (cb155eab1)
- fix(run-gate): require current-run remainder for ETA (6d7e3ef15)
- fix(run-gate): scope progress and ETA to active Assay run\n\nFence append-only progress at each Assay run header. Calculate resumed\ncampaign rates from run-local candidate events and use pending_total for\nremaining-work estimates.\n\nRecord RG-90 and the progress-stream contract, rationale, consumer guidance,\nand regression oracles.\n\nCo-Authored-By: Codex <noreply@openai.com> (bfa975adc)
- fix(cgprofile): retry transient peer snapshot ESRCH (ace790e94)
- fix(cgprofile): consolidate DAMON guidance and harden NSpid guard (aa5edcde6)
- fix(cgprofile): align observer oracle and DAMON guidance (178552d0b)
- fix(cgprofile): close resource-observer mutation gaps (75d286dab)
- fix(assay): keep nested gate namespaces private (80254340b)
- fix(rg89): qualify nested R2 observer and bound JSON parsing (b7a32f149)
- fix(run-gate): support observer-backed command lanes (c9d488fc1)
- fix(cgprofile): wire observer into native R2 lane (cd0e947e5)
- fix(run-gate): derive assay temp paths from state mount (9fa81a04c)
- fix(run-gate): set tester lanes project cwd explicitly (763d3e69b)
- fix(run-gate): let registered lanes own tester isolation (6ea236d89)
- fix(rg55): align daemon PID mode and preserve profile summaries (3c77a9314)
- fix(cgprofile): use host PID namespace for the daemon (50372b71f)
- fix(run-gate): handle ended bare-host profiler watches (8dcb30106)
- fix(run-gate): retry ended exec profiler watches The exec-carrier watch must be reattached when its reader thread ends, not only when it goes idle. Add regression coverage for ended, retry, fallback, final drain, and verdict paths. (26e6f3440)

### Changed
- merge Assay analysis pilot and Run-Gate verdict fix (4d2495194)
- wip: checkpoint integrated release candidate (91a4ab26a)
- chore: integrate contract-2 release wave (336336d81)
- review(run-gate): reject P5 placement launch ordering (e771985e0)
- merge: restore RG-55 P5 profiler transport and watch (ae0ff0979)
- Record final short-gate receipts before R2 (e04a58837)
- Record integrated R0-R1 and R3 results (9787211a9)
- Record registered R0-R1 result (76b200dfd)
- Add oracles for RG-89 input-boundary survivors (42a76af89)
- Record failed R2 and procfs race repair (8cad0e3ad)
- Remove dead resource observer test fixture assignment (60303e0db)
- Record RG-89 survivor-oracle progress (eb2434860)
- Forward resource observer into Assay analysis lane (5c43550b1)
- Preserve specific cgroup slice refusal diagnostics (dc1ffcd59)
- Avoid cgroup probe ID fixture variable collision (456540b53)
- Report bounded diagnostics for malformed cgroup probe IDs (fe3ab85d9)
- Assay: accept observer in qualified lane policy (1266057b3)
- Assay: repair observer qualification fixtures (9a89b5685)
- assay: keep probe diagnostic off slice output (c94388ab2)
- assay: query host slice over unprivileged system bus (8655daf71)
- Merge main into rg89-resource-observer (3cd1b1444)
- run-gate: cover state-root refusal branches (614534480)
- run-gate: normalize docs contract oracle (37bcfe3d6)
- run-gate: align state-root probe oracle and docs (ac737e21a)
- rg55: record Sol round-8 disposition (819cbda18)
- run-gate: align Assay state preflight and adoption docs (10d57876f)
- controller(rg55): record r3 and baseline DAMON status (2ecb3b9a2)
- controller(rg55): record CIU singleton deployment refusal (ddfd693a9)
- merge mainline into RG-55 P5 candidate (bb7e21b73)
- Merge Assay 6.3.0 release into P5 run-gate candidate (8a879c52c)
- chore(run-gate): remove obsolete vendored assay artifact (37fe63aa9)
- refactor(run-gate): stage source-backed assay integration (f80608b92)
- controller(rg55): disclose the assay 6.3 sequencing dependency (883cdc0be)
- run-gate(P5): make ended-watch oracle deterministic (f4e30481b)
- controller(rg55): clarify P5 review tree identity (99534cbf3)
- controller(rg55): make the Sol packet target P5 revision 43 (05f9e8428)
- run-gate(P5): close v1.1 transport watch and admission seams (4d12c430b)
- run-gate(P5): make fallback liveness cadence-aware (043f3cadd)
- run-gate(P5): place ephemeral lanes in the gates slice (ad85e0e68)
- run-gate(P5): add v1.1 profiler transport seam (5d7dd852f)
- run-gate(P5): file RG-63 admission and transport backlog row (82fab5658)

### Documentation
- docs(run-gate-project)!: document 24.0.0 wheel migration (f6b23dcdc)
- docs(rg55): align consumer identity with Run-Gate SemVer (39754e0b0)
- docs: track release notes and adoption blockers (3af2bc238)
- docs(run-gate): explain resource observer capacity (1ad026d58)
- docs(rg55): correct mutation progress accounting (d8f8dae31)
- docs(rg55): record repeated shared-ancestor R2 error (230991364)
- docs(rg55): refresh interim wave status (e15c49c26)
- docs(rg55): record serialized cgprofile mutation resume (1ad041976)
- docs(rg55): record shared-ancestor mutation failures (80893a71b)
- docs(rg55): record resumed campaign and release authority (3d8b662ca)
- docs(rg55): correct recorded main-ahead snapshot (36c9b404e)
- docs(rg55): record interim live acceptance report (3105a6f36)
- docs(controller): record provisional cap merge and R2 status (79f436f48)
- docs(rg55): record provisional P5 integration (05e7b6cd5)
- docs(controller): record P5 review acceptance (257d9cc23)
- docs(run-gate): record P5 final review acceptance (f05464eb9)
- docs(run-gate): record green P5 selftest and refresh review packet (4bb006a9f)
- docs(run-gate): refresh P5 packet for deterministic coverage retry (4ba9bd80a)
- docs(run-gate): freeze P5 review packet after coverage repair (0ca078342)
- docs(review): freeze P5 packet at stdlib oracle repair (992cce229)
- docs(review): freeze P5 Sol packet at B3 repair (adcfc4958)
- docs(review): clarify scoped Nyxloom lint (27b51ad42)
- docs(rg55): scope Nyxloom lint evidence (43168068a)
- docs(review): point Sol packet at RW-553 evidence (febd9a6ee)
- docs(rg55): record resumed P5 gate checkpoint (e26bfb469)
- docs(review): refresh RG-55 P5 Sol packet (db6d5b736)
- docs(rg55): record candidate acceptance and DAMON evidence (e72dd6f09)
- docs(run-gate): clarify R-45 lane scope (df380f235)
- docs(run-gate): settle footprint baseline against latest history (b82bd8da3)
- docs(run-gate): align footprint with current gate history (5b2d169ca)
- docs(run-gate): refresh measured lane footprint baseline (8b8d1480f)
- docs(rg55): record current-main reconciliation and gate state (c4f0f8375)
- docs(rg55): record corrected coverage and DAMON live evidence (94a6618ea)
- docs(cgprofile): explain DAMON exclusivity and test EOF edge (b5804ee6d)
- docs(cgprofile): fix DAMON_STAT troubleshooting anchors (868ff7c64)
- docs(cgprofile): document DAMON_STAT availability boundary (a56fe0c3a)
- docs(rg55): record bind and observer trust boundaries (ae11d4240)
- docs(rg55): reconcile preserved mutation evidence (8c379fbff)
- docs(rg55): record reconciled RG-89 candidate (2d2daf98f)
- docs(rg55): record current-main RG-89 reconciliation (130c8d6e5)
- docs(rg55): clarify D-15 and D-25 history (d12208dbb)
- docs(rg55): record RW-467 design reconciliation (4cd036725)
- docs(rg55): clarify daemon host-pid exception (58ded2674)
- docs(rg55): record first-parent coverage ruling (47e064fc0)
- docs(rg55): record exact-tree selftest result (ac8bac78e)
- docs(rg55): record current release versions (ce0693915)
- docs(run-gate): keep RG-88 status current (18081594f)
- docs(run-gate): track Assay R2 ancestor visibility gap (b49055886)
- docs(cgprofile): correct host PID namespace claims (e89aeff89)
- docs(run-gate): disambiguate P5 backlog identifier (bffa9747d)
- docs(rg55): align P5 gate commands with provisional workflow (067fe35b7)
- docs(rg55): reconcile P5 with current gate placement contract (a79924ce9)
- docs(rg55): remove reviewer route self-check (2fb26838f)
- docs(rg55): make Sol route evidence caller-owned (356089e77)

### Testing
- test(run-gate): check the release note in the section CMRU publishes (7a9717e9d)
- test(run-gate): cover image selection evidence branches (84ed88565)
- test(run-gate): capture isolated subprocess output (861bf6784)
- test(run-gate): fix selftest follow-up failures (2d299fdfb)
- test: cover candidate release failure paths (b74548a1b)
- test: align candidate gate assertions (8055b98bf)
- test(run-gate): match digest error message (af537c9ac)
- test(run-gate): cover release handshake helper (149af9005)
- test(run-gate): pin R3 memory budget (05affd931)
- test(run-gate): isolate orphan config fixture (ea5e88e9e)
- test(run-gate): assert wheel digest mismatch precisely (671a852ff)
- test(run-gate): align release gate contracts (4c2661009)
- test(run-gate): fix R1 coverage edge fixtures (135ecacf0)
- test(run-gate): cover ignored file read race and migration branches (a34e8c597)
- test(run-gate): cover final selftest branches (2617d5a24)
- test(run-gate): assert normalized systemd slice path (36d178af8)
- test(run-gate): align coverage assertions with diagnostics (dda20076b)
- test(run-gate): close release coverage gaps (16b992b81)
- test(run-gate): model assay verdict exit codes (9626c1e58)
- test(run-gate): align release selftest with wheel SemVer (9832bfa92)
- test(run-gate): synchronize forwarder shutdown oracle (b1293e902)
- test(run-gate): cover placement barrier failure paths (f1beb8e2a)
- test(run-gate): allow the placement barrier selector import (80a8cf90d)
- test(run-gate): cover profiler watch kill and budget paths (e11ef15de)
- test(cgprofile): cover unterminated observer overflow (cedfc4598)
- test(run-gate): align active changelog revision oracle (3a9553f64)
- test(run-gate): cover explicit assay state root (4eb4d4c78)
- test(run-gate): create valid state probe fixtures (812a588f9)
- test(run-gate): align release lane cwd assertions (3dad73928)
- test(cgprofile): match the documented helper cgroup wording (25deff6ce)
- test(run-gate): cover exhausted profiler fallback (8823dca82)
- test(run-gate): cover live profiler watch branches (984985aec)
- test(run-gate): cover profiler reader shutdown branches (c3dba5313)
- test(run-gate): keep defensive branch class boundaries intact (92cc80136)
- test(run-gate): cover daemon watch state transitions (aa9d4a205)
- test(run-gate): cover P5 defensive profiling branches (0f40eca78)

<!-- cmru: pending release notes begin -->
### Breaking Changes
- **24.0.0:** consumer scripts and symlinks are retired. Install the `run-gate`
  wheel and invoke its console command from the project directory containing
  `run-gate.toml`; `run-gate --version` is the public compatibility identity.
  Integer revisions and persisted revision fields remain only as provenance.

### Changed
- Documentation: state that the installed SemVer wheel is the only supported
  Run-Gate consumer; copied `run-gate.py` scripts are retired.
- Fix: require Assay's verdict exit code to be a non-boolean integer matching
  both the runner status and the closed outcome table, preventing a stale or
  inconsistent PASS artifact from certifying a failed process (RG-95).
- Fix: detect source renames before filtering the selftest diff-coverage scope,
  so replacing the retired compatibility symlink measures changed content
  instead of treating the whole wheel module as new (RG-96).
- Fix: name unreadable or undecodable Python files in `--check-env` and mark
  the scan `INCOMPLETE`, so skipped source cannot appear as a clean sweep
  (RG-97).
- Fix: include unreadable source directories and environment-resolution
  failures in the incomplete scan result, rather than silently reporting a
  clean environment check.
- Fix: recognize retired `run-gate.py` invocations when they use relative,
  worktree-prefixed, or absolute paths, so pointer validation cannot certify a
  call to a removed script.
- Fix: anchor the release coverage floor to the newest reachable stable
  Run-Gate release tag, so merging a candidate to `main` cannot collapse the
  judged source diff to zero.
- Fix: build and receipt the exact candidate wheel before the release gate,
  verify the running tester image contains those bytes, and refuse publication
  if CMRU's post-tag wheel build differs.
- Fix: refuse a release gate when its dated changelog version is not newer than
  the latest Run-Gate release tag, so a prior release cannot be rebuilt under
  its old version outside the release transaction.
- Add: allow container environments to select a per-invocation image through
  `image_env`; the Run-Gate release test uses a candidate-specific image tag
  and checks that the installed wheel modules and CLI match the candidate.
- Fix: give the R1 and R3 tester containers explicit memory and swap ceilings,
  so gate admission accounts for their use and Docker applies per-container bounds.
<!-- cmru: pending release notes end -->
## [23.10.0] - 2026-10-07
<!-- cmru: generated -->
<!-- cmru: source-end=433393cb88fed967e716fc8fb05556162b786a99 -->
<!-- This section describes released source rev 55. The release generator keeps it verbatim ONLY while no run-gate-project commit lands after source-end (cmru REL-02 regenerates a stale generated section from commit subjects, dropping hand edits), so the entries below were extended by hand and source-end was advanced with them; tests/test_run_gate.py asserts this historical marker remains truthful. -->

### Added
- feat(run-gate): integrate occupancy and source recovery (6c1563b53)
- feat(run-gate): add occupancy status and admission doctor checks (d0cd569d6)
- feat(run-gate): implement v8-aligned backlog wave (1378407aa)
- feat: add estate cli version compatibility (05f373a40)

### Fixed
- fix(run-gate-tests): RG-87 (also closes RG-83) test shims never land in a pre-existing PATH directory: `shim_dir_of` used the first writable `$PATH` entry, so a run outside tester-unified replaced the developer's real `~/.local/bin/assay` with a PASS-fabricating fake; shims now go to a private per-test dir prepended to PATH, and a `tests/conftest.py` session guard fails the session on any write into a real PATH dir, `~/.local/bin` or `~/.venv/bin` (tests only, no `__revision__` change)
- fix(run-gate): repair stdlib allowlist, guard selftest scratch mkdir, document cmru 6.0 dependency (5e19e9ac9)
- fix(run-gate): launch release selftest in tester-unified (a496d2d4e); the `cmru.toml` release step runs `cmru tester-gate -- ./run-gate.py selftest` and requires cmru >= 6.0.0 (`--init`, cmru KI-52)
- fix(run-gate): create selftest scratch root (623332171)
- fix(cgprofile): report cleanup quarantine truthfully (a8a53fb43)
- fix(cgprofile): tolerate unavailable optional DAMON lock (d8056454e)
- fix(cgprofile): serialize DAMON registry ownership safely (c5d89652f)
- fix(run-gate): preserve lane status on cgroup read errors (3e57fa298)
- fix(cgprofile): keep DAMON startup optional for one-shot runs (591c258d8)
- fix(run-gate): reject PID 1 and resource-starved lanes (ff5786d66)
- fix(cgprofile): reserve DAMON capacity and quarantine uncertain stops (c8f7c70e9)
- fix(run-gate): keep assay pytest temp on mounted source (a080afcaf)
- fix(run-gate): use tester venv for assay lanes (ec298e24d)
- fix(run-gate): use tester venv for selftest (f71938e24)
- fix(run-gate): distinguish absent from unreadable inflight state (3585b57d6)
- fix(run-gate): report unreadable status directories (033f0d0ca)
- fix(run-gate): keep malformed admission labels readable (21e0734db)
- fix(run-gate): preflight durable assay state mounts (b118b3d72)
- fix(cgprofile): stream P1 summary accumulation (2e130da3e)
- fix(cgprofile): place and recover lanes under delegated scopes (831a789e1)
- fix(cgprofile): address P6 round-5 blockers (da0662877)
- fix(cgprofile): restore placed survivors across private PID namespaces (738bf1f5c)
- fix(cgprofile): preserve host observation with private namespaces (d794c2362)
- fix: preserve nested gate stack governance (eb9a0a594)

### Changed
- feat(run-gate): narrow container mounts and credential-free git config (RG-86, package RG-NARROW); behavior change: ephemeral lanes on a plain checkout are refused without `--allow-main-checkout`; detail under Detailed Changes
- Merge main into run-gate-2310-adopt (f955b0fce)
- controller(rg55): record current Assay and gate admission state (b2c7522b6)
- Merge branch 'main' into rg55-p1-review-repairs-20261005 (99cffbe09)
- controller(rg55): record cgprofile deployment preflight (67c4c2732)
- controller(rg55): resume P1 and launch combined P6 R2 (a4b6fd7ba)
- Merge branch 'main' into rg55-damon-start-commit-fix-main-20261005 (afc32966b)
- Merge branch 'main' into rg55-damon-start-commit-fix-main-20261005 (f0cf27517)
- Merge main into RG-84 implementation branch (d4f3309dd)
- Merge main into cli-extended-unified before release (ce1696562)
- Merge current main before P1 final gates (4e4df5a86)
- Merge branch 'run-gate-rg81-review-integration-20261005' (908f8dce0)
- Merge branch 'run-gate-rg78' (eadafa38c)
- backlog(run-gate): RG-49 amendment — worktree-owned runners are the default (dstdns D-666), fourth hit (P239), exit-1 misreport, preflight refusal + declarable state_root; container-layer mkdir rejected (loses RG-38 durability); status row added (8ef923b74)
- Merge run-gate worktree policy package (f516d7e52)
- run-gate: scope config and runner to worktree (386381994)
- controller: record P1 mutation campaign result (a24da3585)
- backlog(run-gate): RG-80 fixed label grammar, waiters stop and release, cross-tool oracle, ticket image for the object; RG-67 (a) withdrawn (dstdns D-667) (8fe1cf98d)
- backlog(run-gate): RG-80 daemon-wide gate count cap (Docker-name tickets); RG-79 reframed (refuse, never fall back to main's runner); RG-67/73/76/78 amended against SPEC-V8 draft.11 (dstdns D-666) (ab33c3cd3)
- controller: record P1 mutation progress and main movement (79fb353c4)
- backlog(run-gate): RG-79 note: refusal exit stays 2, RG-24 Mode-B is the regression oracle (dstdns P240) (2c1c1f573)
- backlog(run-gate): RG-79 stray rendered ciu.global.toml in a judged worktree breaks exec-lane resolution (dstdns P240) (dc73867d7)
- backlog(run-gate): RG-67 and RG-78 Amendment 3 — the daemon-wide gate cap and no-headroom are 8.0, per D-661 (dstdns D-661) (52b688c78)
- backlog(run-gate): re-amend RG-67/75/78 for the v8.0/v8.1 split (dstdns D-658) (05138a08c)
- controller: record RG-55 survivor triage progress (565f3ba8a)
- rg55: prepare isolated P6 mutation tree (80627220d)
- rg55: record P1 R2 scope correction and rerun (9e62ea661)
- backlog(run-gate): amend RG-73/74/75/76/78 against SPEC-V8 draft.9 before they are built (dstdns D-658) (475de1c31)
- backlog(run-gate): RG-78 backport v8 closed exit table + explicit environment modes (D-654) (c6bfcd9f7)
- backlog(run-gate): RG-77 assay-lane --state-dir contract (RG-38/RG-49) documented nowhere a consumer reads (4de6651f8)
- backlog(run-gate): RG-49 recurred in a Mode-B worktree runner (dstdns-P234) (c5fb4113b)
- backlog(run-gate): RG-76 lane boilerplate for external-assay consumers (7c183aada)
- backlog(run-gate): RG-73..RG-75 + dstdns evidence notes on RG-67/RG-70 (186124279)
- run-gate backlog RG-72: failed assay lane leaves no failing-test evidence; rerun overwrites the verdict (found dstdns@10f9df30) (f94a5d8c9)
- merge(cgprofile): reconcile P6 with current main (3f8d119ba)
- controller: reconcile P1 release candidate (080936f18)
- controller: record P1 Sol review interruption (354360c6a)
- Refresh P1 checkpoint for latest Nyxloom main update (1063fc5f5)
- Refresh P1 checkpoint for latest main (bd915d7f9)
- Refresh P1 reconciliation and review checkpoint (a617f8763)
- Record current P1 base and gate deferral (bd4cb3453)
- Record P1 mutation survivor oracle backport (902a6f5f6)
- Normalize parallel RG-55 controller rulings (6e8178e75)
- Record RG-55 host unit preflight evidence (fb1f1d154)
- merge: reconcile P1 review candidate with latest main (56c617d8c)
- backlog: RG-67 consumer evidence from dstdns D-619/D-620 (two gate slots via RUN_GATE_LOCK_DIR) (126ccc39e)
- Merge branch 'rg55-p1-release-review-20260930' into rg55-followups-cgprofile-final (80e6d8d2b)
- merge: reconcile current main before P6 review (66d33e05a)
- backlog: file B141, NL-26..28, RG-69..71 from dstdns pipeline 2026-09-30 (8730098d0)
- Merge branch 'main' into rg55-followups-cgprofile-final (633ae3e53)
- backlog: file dstdns 2026-09-30 tool findings (assay B136-B140, run-gate RG-66..68, nyxloom NL-23/24) (27d688219)
- merge: reconcile RG-55 P6 with current main and D-31/D-32 (a057449f7)
- merge main into P6 round-5 repairs (9a472dec9)
- Merge latest controller coverage ruling into P6 candidate (d7603b529)
- Merge latest P1 campaign ruling into P6 candidate (4af3d3c0a)
- Merge latest controller ruling into P6 candidate (e4241e394)
- Merge latest controller record into P6 candidate (c47585f75)
- Merge branch 'main' into rg55-followups-cgprofile-final (55cee1cc2)
- Merge current main after provisional B107 integration into P6 (b53c5ffa1)
- controller(rg55): correct mutation slot occupancy (87c13eff5)
- controller(rg55): record B107 Sol acceptance (a1f88cb52)
- controller(rg55): record terminal P1/P6 campaign results (c57cac82c)
- controller(rg55): record P6 contract mirror sync (614e4dbe2)
- controller(rg55): record P1 R2 progress and ETA (7bbb6167a)
- controller(rg55): qualify P6 witness reuse source (80ce4d1de)
- controller(rg55): record B106 reuse and P3 carrier state (d2f201952)
- controller(rg55): launch P1 R2 and integrate current-main B107 (062300bf7)
- controller(rg55): resume wave and qualify current evidence (9394b460a)
- controller: record P1 exact-tree mutation survivor (34d991830)
- controller(rg55): select namespace-safe placement bridge (19533b774)
- controller(rg55): record P1 liveness failure and P6 placement blockers (aaf720a0d)
- controller(rg55): record P1 R2 interruption and resumable restart (221cca53d)
- Merge branch 'main' into rg55-followups-cgprofile-final (1c2ca22ba)
- Merge branch 'main' into rg55-followups-cgprofile-final (41c6fba6d)
- rg55: cap P1 container lanes before execution (285ffa8cb)
- merge main for RG-55 P1 current-tree reconciliation (ea6c90f16)
- merge: reconcile P6 with latest main (dce2b91a0)
- merge: reconcile P6 with private-namespace P1 fixes (d14b90707)
- cgprofile: constrain profiler PID attribution to target cgroup (bc5566b23)
- cgprofile: preserve private-namespace host PID attribution (0f478314e)
- merge: reconcile P6 with current main (ae923b88b)
- Merge current main for P6 source-backed assay (cc9d13b60)
- Merge current P1 daemon fixes into P6 follow-ups (bb1042a67)
- controller(rg55): record P1 short gates and mutation launch (3b7c54d43)
- controller(rg55): record P1 coverage oracle repair (0d39bc25f)
- controller(rg55): use persistent PTY gate carrier (7bcf9f91f)
- controller(rg55): record recovered P1 gate launch (b8bbef5e5)
- controller(rg55): preserve profiler backlog identities during reconcile (043deea8b)
- controller(rg55): adopt B101 main and launch fresh P1 short gate (94276eb92)
- harden workspace lifecycle and gate oracles (8d634211a)
- Merge branch 'main' into feat/ciu-cmru-workspace-instance (15e1a3468)
- reap gate descendants before PID exhaustion (b552e0e28)
- Merge branch 'feat/estate-cli-version-20260919' (0795ebb9a)
- cli: universalize vbpub parser diagnostics (aa0e69fad)
- chore: land run-gate root and dev-gates migration (41c1cafb3)

### Documentation
- docs(rg55): record P6 R2 result and selective plan (607d220a4)
- docs(rg55): record P1 fix verification and campaign evidence (7da5f0eb5)
- docs(rg55): record exact combined mutation plan (ac335808f)
- docs(rg55): record provisional P1 integration and gates (bec813081)
- docs(cgprofile): record P1 survivor review (ca352d8cd)
- docs(run-gate): RG-83 leaked assay shims removed, real assay restored (faa812f16)
- docs(rg55): record P1 round-5 acceptance and gate recovery (324eac950)
- docs(rg55): record P1 round-5 provisional acceptance (5becf9893)
- docs(rg55): record exact P1 short-gate passes (ceb56b769)
- docs(rg55): record P1 lock-fix gate result (332aeec19)
- docs(run-gate): document CIU floor for worktree runner remedy (51e8ecb14)
- docs(run-gate): record RG-84 live acceptance (64b4a5e5a)
- docs: discard contaminated Assay R2 outcomes (6882167d0)
- docs(run-gate): track RG-83 acceptance pending (03f98e1bb)
- docs(backlogs): file host zombie incident — cmru KI-52, assay B145, run-gate RG-83 (82957e8df)
- docs(backlogs): file host zombie incident — cmru KI-52, assay B145, run-gate RG-83 (2d1db004f)
- docs(cli-extended): file planned adoptions in each tool's backlog (W10) (c8a56ad8f)
- docs(rg55): record operator PSI override scope (d267e1a84)
- docs(rg55): record held startup-fix gates (d29d91347)
- docs(rg55): record PSI launch deferral (2a5643352)
- docs(rg55): record DRY merge and live probe readiness (c309046b4)
- docs(run-gate): normalize assay adoption anchor (2cb8af0eb)
- docs(rg55): record DAMON startup commit finding (6f1a75580)
- docs(run-gate): scope combined cgprofile mutation evidence (f0439f3b7)
- docs(run-gate): record RG-55 release boundary (9ee2d324c)
- docs: record CIU-128 focused validation (caadf8a7b)
- docs: record RG-55 resume and CIU locking evidence (74d71a907)
- docs(rg55): record refreshed P1 short gates (cedf363bc)
- docs(rg55): disposition P1 supplemental Sol review (8bd5d0a8e)
- docs(rg55): record P1 R3 and doctor results (4c44d0775)
- docs(rg55): record P1 survivor fix gate evidence (0aa294334)
- docs(ciu): fold the three r6 LOW residues — default_bundles for linked worktrees only, pinned owner-label string forms, v8.2-only host keys INFO-inert in 8.0 (dstdns D-667) (a8ee4510e)
- docs(rg55): record P1 supplemental Sol acceptance (bf7dc95fb)
- docs(rg55): record P6 exact-gate failure and repair (175ed5d84)
- docs(rg55): record P6 socket EOF oracle (95fcbe9d0)
- docs(rg55): record controller resume and P1 provisional merge (a63d8cc7c)
- docs(cgprofile): document pinned GHCR deployment (e32cb6179)
- docs(rg55): checkpoint current P1 review blockers (db044d4d3)
- docs(rg55): refresh P1 review checkpoint and attached-tree policy (148481e4a)
- docs(cgprofile): record P6 round-seven blocker repairs (415bbc798)
- docs(rg55): record delegated-scope and no-broker rulings (63fa9eb3e)
- docs: record RG-55 P1 resume checkpoint (094f57a7d)
- docs: close resolved RG-45 and RG-54 backlog entries (6e1d69847)
- docs(rg55): freeze refreshed P55 review packet (5086c0d9c)
- docs(cgprofile): refresh P6 review contract (477a8e7a8)
- docs(rg55): preserve placement neutrality for stall policy (8b41f5bd3)
- docs(rg55): rule safe liveness enforcement boundary (e845d63f2)
- docs(cgprofile): record P6 exact-tip short-gate results (0eb2686c9)
- docs(rg55): record P6 coverage gate failure (02b9ac648)
- docs(rg55): record correct P1 R2 launch (f6966970d)
- docs(rg55): record P6 migration refusal fix (f26f93ccd)
- docs(rg55): record P1 zero-mutant launch refusal (9e7358f50)
- docs(rg55): record P1 R2 source-closure refusal (70b9657c1)
- docs(rg55): record B107 exact-tree gate pass (50c250ad5)
- docs(rg55): preserve unresolved P1 hung receipt (6dcdc70ca)
- docs(rg55): record B107 Sol review acceptance (7dd3a8cee)
- docs(rg55): relaunch B107 Sol review (7ee9a8ad3)
- docs(rg55): record Sol review sandbox retry (0a6f74f3b)
- docs(rg55): record B107 Sol review session (6831b8f81)
- docs(rg55): defer gate behind active Assay run (ed2c4cfb4)
- docs(rg55): record managed gate session (6725bdaa6)
- docs(rg55): record B107 gate launch retry (5afedad0e)
- docs(cgprofile): checkpoint P6 after B107 merge (cc25b517d)
- docs(rg55): verify B107 changed-source coverage (33c349c25)
- docs(cgprofile): checkpoint P6 survivor restoration work (a65d2f37a)
- docs(rg55): record B107 review and P6 continuation state (0b1684f2f)
- docs(rg55): record RW-357 CPU-idle grace requirement (9bc12174a)
- docs(rg55): record resumed gate status and ruling RW-356 (3474585a0)
- docs(cgprofile): sync placement bridge contract mirror (5d81dcbd6)
- docs(rg55): record P1 baseline drift and corrected plan (790e31d38)
- docs(rg55): record B107 gate correction and P1 review (e040e1f33)
- docs: record RG-55 P1 gate restart and blockers (f0bebc82e)
- docs(rg55): record host cgroup preflight (73cf79787)
- docs(rg55): record review and P6 evidence state (456dc99d9)
- docs(rg55): record P1 R3 gate outcome (ab362ff93)
- docs(rg55): record P1 and P6 gate state (e58e92eff)
- docs(rg55): record P6 replacement R2 launch (bcaa2c378)
- docs(rg55): record P6 mutation triage (e8e6002c7)
- docs(rg55): record daemon slice deployment prerequisite (6eabf25e7)
- docs(cgprofile): prepare P6 provisional review (6859bc3e9)
- docs(rg55): record P6 gates and P1 mutation start (4d32bcfea)
- docs(rg55): record isolated campaign preparation (450fe53d0)
- docs(rg55): record P1 provisional merge and next gates (f0fccaf63)
- docs(rg55): reconcile P1 review state to current main (3f3777662)
- docs(rg55): record fresh P1 short gates (b871cd644)
- docs(rg55): record P1 coverage and CIU findings (43daf53e0)
- docs(rg55): record P1 coverage failure (ddfe3df82)
- docs(rg55): record P1 Sol review interruption (f010469f4)
- docs(rg55): record P1 terminal mutation evidence (d94c58b9e)
- docs(rg55): record P1 main reconciliation (1908316b2)
- docs(rg55): record corrected daemon gate evidence (51198f2e4)
- docs(rg55): refresh private-daemon review policy (0daa66e26)
- docs(rg55): resolve cgprofile release identity source (b52dc9f86)
- docs(rg55): record current devcontainer source and BuildKit socket fix (5b026dfda)
- docs(rg55): record private namespace cgroup mapping RW-309 (db29266f8)
- docs(rg55): record namespace safety ruling RW-308 (a051cffc0)
- docs(rg55): record P6 r3 and version-identity review (1a7f6bdc8)
- docs(rg55): record P1 mutation and P6 coverage results (3d97ce3c1)
- docs(rg55): record reconciled P6 review (699d6ece7)
- docs(rg55): require current assay source for P6 (0b8d54ce7)
- docs(rg55): record quiet gate slot after takeover review (2b6017493)
- docs(rg55): record P6 review and gate-slot wait (e3eead5bc)
- docs(rg55): record P6 P1 reconciliation checkpoint (c3b731441)
- docs(rg55): record provisional P1 integration decision (86763fa9e)
- docs(rg55): record controller P1 review round 2 (af1e0605e)
- docs(rg55): mirror P1 mutation disposition into CIU tree (edb4041a2)
- docs(rg55): queue P1 parallel CIU mutation worktree (b295d0655)
- docs(rg55): record P1 R2 outcome and provisional workflow (35bcf4881)
- docs(run-gate): RG-63 -- sixth data point corroborating queue-wait-in-budget hypothesis (a42c14700)
- docs(run-gate): distinguish release and whole-project coverage (98fde8296)

### Testing
- test(run-gate): cover foreign identity reaping guard (aa7a30112)
- test(run-gate): verify v8 ticket reaping interoperability (6e2836942)
- test(run-gate): selftest lane argv must create the scratch root before pytest and GIT_CEILING_DIRECTORIES; stdlib allowlist gains `collections` (5e19e9ac9)
- test(cgprofile): close P1 R2 survivor oracles (c24b0d2b8)
- test(cgprofile): cover DAMON quarantine and restore failures (b9ea60801)
- test(cgprofile): align pool counter fixtures with reconciliation (b30eca821)
- test(run-gate): close RG-81 R2 survivor oracles (4f31fea29)
- test(run-gate): keep launcher fixture on workspace mount (a15167cf8)
- test(run-gate): bound assay temp git discovery (45f6888f1)
- test(run-gate): keep assay temp repos on host mount (2d825ff2b)
- test(run-gate): isolate stale-lock doctor fixture (bf6aff119)
- test(run-gate): cover RG-81 recovery and status edges (d16869e15)
- test(run-gate): complete promoted follower fixtures (475ac58d1)
- test(run-gate): fix RG-81 gate fixtures (2fd1ddf28)
- test(run-gate): align RG-81 recovery oracles (06f79aefb)
- test(run-gate): cover empty and hidden status sources (abfc57e32)
- test(run-gate): exercise admission doctor failure paths (f64b7ceb8)
- test(run-gate): cover status diagnostics and partial reads (1de189afb)
- test(cgroup-profiler): cover orphan placement recovery paths (bb106d724)
- test(cgroup-profiler): cover placement ownership and recovery paths (1e0d5a2cb)
- test(cgprofile): align D-31 fixtures and documentation oracles (d5b524eff)
- test(cgprofile): cover incomplete kill without logger (f48726036)
- test(cgprofile): close P6 coverage gaps (d5fd17eb5)
- test(assay): remove timing-dependent liveness assertions (35adca38e)
- test(cgprofile): close P1 mutation survivors (3e6e657e0)
- test(cgprofile): align private-proc placement oracles (aae66356b)
- test(run-gate): assert declared slice source detail (e72b666af)
- test(run-gate): cover declared slice env success path (42f085418)
- test(run-gate): assert unset declared slice disclosure (5841c537a)
- test(run-gate): cover cgroup and CLI diagnostic branches (0ce0b7344)
- test(run-gate): make history duration fixtures deterministic (686251677)

### Detailed Changes

- **Narrow container mounts and credential-free git config (RG-86).** An
  ephemeral container lane or probe now mounts only the judged worktree
  (all of its own files, git-ignored ones included) and the git common dir
  (read-write, ciu v8 SPEC S16.4.9), each at its physical and namespace
  path, instead of the whole main checkout: other worktrees and the main
  checkout's ignored files are no longer visible. `<common>/config` is
  overlaid read-only with a per-run copy minus credentials (URL userinfo,
  `credential.*`, `*.extraheader`, whole `sendemail.*`/`imap.*` sections, keys
  ending in pass/password/token/secret/apikey, `git+https://` userinfo,
  credential-bearing `url.*.insteadOf`; every `config`/`config.worktree` at
  any depth under `modules/`, nested submodules included). Because the
  common dir is read-write, `<common>/worktrees` is mounted read-only with
  its real contents and the judged worktree's own admin dir read-write on
  top: `git worktree prune` inside a container fails (EROFS) instead of
  deleting other worktrees' admin dirs on the host, `git gc` still sees every
  sibling's HEAD and index (it keeps their objects), and `git branch -D` of a
  sibling's branch is refused. `git worktree add` inside the container cannot
  create a new admin dir; assay's snapshot (`clone --no-local`) is unaffected. Ephemeral lanes on a plain (main) checkout are
  REFUSED unless `--allow-main-checkout` / `RUN_GATE_ALLOW_MAIN_CHECKOUT=1`,
  which WARNs. `mode = "exec"` lanes are unchanged. Breaking for callers that
  ran ephemeral lanes from a main checkout: use a worktree or opt in.

- **Init and cgroup resource-event guard (RG-84, filed as RG-83, rev 55).** run-gate refuses
  to start as PID 1 without an init reaper. Each real lane compares the
  current cgroup's `pids.events:max` and `memory.events:oom_kill` counters;
  an increase forces ERROR while retaining the raw lane status. Missing or
  inconsistent event data is an infrastructure error.

- **Runner occupancy and admission preflight (RG-64/RG-80, rev 51).**
  `run-gate status [--worktree PATH] [--json]` joins selected-tree inflight
  records, host-wide exec-lock holders/waiters, and read-only Docker
  admission tickets and tombstones. An unreadable source returns partial
  output with ERROR/2. `doctor` checks an enabled admission image, published
  object, and readable positive cap without running the ticket image.

- **Durable Assay state mount preflight (RG-49, rev 50).** Every assay lane
  checks that its durable state root and deepest existing state directory
  are writable as the lane user before starting Assay. An unavailable or
  unwritable state area is NOT_RUN/`state-mount`;
  `[environments.<name>].state_root` names a different container mount point,
  `doctor` checks once per assay environment, and `--dry-run` prints the probe.
  run-gate leaves durable-root creation and mounting to the environment owner.

- **RG-81 recovery and inventory follow-up (rev 53).** Container-runner
  records left after a lane changes to host or exec mode refuse before
  imported inventory, admission, or execution. Ephemeral inventory probes use
  the lane's configured user and extra mounts. Malformed sequence identity
  values produce a recovery-safe refusal.

- **Collision-resistant Assay state keys (RG-49, rev 54).** In-repository
  project paths keep their existing relative state layout. External worktree
  project paths use a SHA-256 key so distinct resolved paths cannot collapse
  to the same directory after slash replacement.

- **Source-backed Assay identity and recovery (RG-81, rev 54; introduced in rev 50 and corrected in rev 53).** Internal editable installs use isolated Python to verify the selected worktree package and bind the verdict to its commit. Inflight schema 2 preserves source/artifact mode and exact verdict/progress paths across re-attachment. Older schemas refuse rather than being guessed or overwritten; recover with `--fresh` only for an ephemeral-container lane after confirming the run is no longer live. Host and exec records require the lifecycle owner's confirmation before removal. Recovery checks sequence records, members, and foreign runners before imported inventory or admission. External artifact lanes continue to require `judge_provenance`.

- **Closed results and explicit environment modes (RG-78, rev 49).** All
  normal CLI outcomes now pass through `finish(LaneResult)` and the closed
  PASS/FAIL/ERROR/NOT_RUN/BUDGET_EXCEEDED table. `ephemeral`, `exec`, and
  `host` are explicit mode values; `bare-host` is only a name and must be
  declared with `mode = "host"`. No raw lane exit code can collide
  with a run-gate refusal status.
- **Selftest in tester-unified.** The registered selftest keeps pytest's
  temporary repositories under the bind-mounted checkout so its real
  `/proc/self/mountinfo` assertions work in the dedicated gate container.
- **Native sequence and worktree policy (RG-47/65/74, rev 47/49).**
  `--worktree` resolves project and inherited config from the selected tree,
  including monorepo-relative project paths, and records config provenance.
  `[project].trunk` and `kind = "sequence"` replace consumer shell
  conjunctions, resolving a merge's first-parent base once and passing it
  only to members that request it. RG-65 is merged into RG-47.
- **Admission and lane budgets (RG-63/RG-80, rev 49).** Optional daemon-wide
  count admission uses Docker-name tickets, tombstones and the published
  `ciu-admission-<generation>` object, compatible with CIU v8 count mode.
  The switch is off by default and requires an explicit local ticket image.
  Lane budgets begin after admission and runner locks, excluding queue time.
- **Assay requests and evidence (RG-66/RG-72/RG-76/RG-77, rev 49).**
  Assay-only `--reuse-from`, repeatable `--rejudge`, and
  `--rejudge-outcome` reach the judge; external lanes can be imported from
  `assay lanes --json` with the CIU v8 `{ environment, lanes }` shape.
  Non-PASS assay runs print a bounded failure digest and retain ignored
  verdict/progress artifacts. The `--resume`, `--progress`, and durable
  `--state-dir` contract, including the Assay 5.2.0 floor, is documented.
- **Selective footprint updates and command arguments (RG-68/RG-69/RG-71,
  rev 49).** Completed profiled FAIL runs are opt-in for calibration with
  `--include-failed`; repeatable `footprint --write --lane NAME` merges only
  selected lanes; `accepts_args = true` permits arguments after `--` on one
  command lane.
- **Remaining compatibility boundary.** RG-70 is absorbed into ciu CIU-118's
  `ciu exec` work and is not a separate run-gate v7 implementation.
- **Source-backed Assay consumers.** Internal lanes may omit
  `assay_command` and `pins`; run-gate installs `assay/` from the selected
  worktree and leaves the runtime Assay version in the verdict. Explicit
  command + pin mode remains for external consumers.

- **Worktree-owned policy and runner (RG-47/RG-65/RG-79, rev 47).** With
  `--worktree`, lane config is loaded from the selected tree's project path
  relative to the Git toplevel, including its nearest `run-gate.root.toml`.
  A missing target `run-gate.toml` refuses instead of using the invoking
  checkout's lane table. The run header prints the selected config path and
  history records its path and SHA-256, plus inherited central-config
  provenance when present. CIU-derived exec runner names now come only from
  the judged worktree's `ciu.global.toml`; missing config or a stopped runner
  names the worktree-local
  `ciu up --dir <test-runner stack> --deploy --healthcheck` remedy, which
  requires CIU 7.15.2 or newer (CIU-124).

- **Dedicated gate placement.** Container lanes now require and forward
  `CGROUP_PARENT_DEV_GATES`; the background tier is reserved for a stack a
  gate starts deliberately.

- **Central slice binding.** The repository-root tester environment now uses
  `cgroup_slice_env = "CGROUP_PARENT_DEV_GATES"`, so inherited projects share
  one placement policy while the host remains the source of the actual slice
  value.

- **Root config naming.** The shared ancestor configuration is now
  `run-gate.root.toml`. Project-local lane files remain `run-gate.toml`; only
  the root-named file is considered during ancestor lookup, so a nested
  project's local config cannot accidentally become shared configuration.

- **tester-unified source install.** The gate image now carries Assay's
  declared build backend closure and gives its run user a writable venv, so
  source-backed lanes work from the selected worktree rather than relying on
  an accidentally preinstalled judge.

- fix(run-gate): make `gate-full` propagate an explicit comparison base to
  its delegating `assay-r1` sub-lane, so linked worktrees can run the complete
  gate with `--base REF`.
- **P4 final-review hardening (2026-09-15).** A foreign-runner inflight
  record is now a terminal exit-2 refusal (including `--fresh`), so the
  container runner cannot start a replacement and overwrite the protected
  record. Bare-host self targeting now treats `/etc/hostname` as candidate
  discovery only and proves the full Docker object by mount-namespace
  equality before starting a session. Daemon absence now requires specific
  Docker-owned absent/stopped text: exit 125, permission failures, and a
  failed `docker ps` remain explicitly indeterminate. Rusage duration comes
  from a monotonic interval rather than whole-second display stamps, and a
  `wait4()` failure appends to (rather than masks) an earlier degradation
  reason before reporting no profile. Finally, successful daemon responses
  validate usable `session`/object `summary` values, while an optional
  non-object `target` is accepted without leaking the valid session; parser
  failures and non-object refusal `error` values also honor the client's
  never-raises degradation contract.

### Added
- **RG-57 — bare-host lanes are profiled (RW-27b).** Bare-host lanes used
  to be categorically UNPROFILED (no container/cgroup of run-gate's own
  to sample); now every lane kind is profiled once `[profile]` is
  enabled. Daemon path: the target is run-gate's OWN process (self
  container id resolved from `/etc/hostname` + a direct `docker
  inspect` and proved against this process's mount namespace), scope ALWAYS
  `container-shared` (a bare-host invocation
  shares its devcontainer's cgroup with everything else in it),
  disclosed as DEVCONTAINER-WIDE. Daemon-absent path: `os.wait4(pid, 0)`
  on the LANE'S OWN child (`Popen` + `wait4`) — `method: "rusage"`,
  `memory.peak_bytes = ru.ru_maxrss * 1024` is that child's own peak RSS
  (`memory.source: "rusage-maxrss"`, never a sum, never borrowed from
  another child), `scope: null` (rusage measures via `wait4()`, not a
  cgroup read — no contract `scope` value is honest), everything else
  `wait4()` cannot supply left `null`. NEVER a `BasicSampler` fallback on
  this path (RW-27b, deliberate: no cgroup here is safely attributable to
  just one lane's own child). `run-gate.footprint.json`/`doctor` disclose
  the `rusage-maxrss` caveat next to the median it qualifies. SPEC
  `R-43i`. **Round-1 review (RW-43/B1):** the first cut of this path used
  `resource.getrusage(RUSAGE_CHILDREN)` deltas instead, which is a
  monotone high-water mark over EVERY child this process has ever reaped
  — a `["true"]` lane was credited with run-gate's own already-reaped
  docker/git subprocess RSS (~36 MiB) rather than its own; repaired to
  `os.wait4()` on the specific child pid, which cannot mix in another
  child's number by construction. **Consequence:** this project's own
  five lanes are all bare-host, so
  `./run-gate.py selftest` now itself records a profile and `footprint
  --write` stops refusing for this project (see "The footprint manifest"
  in `CONSUMERS.md` for a real transcript). **Round-2 review (RW-46b):**
  `os.wait4()`'s `ru_maxrss` is still an honest fix (nothing left to
  correct in the arithmetic itself), but fork+exec's COW page-table
  inheritance means a short-lived child's own high-water RSS can never
  fall below run-gate's OWN resident size at the moment it forked the
  child — proven directly against `Popen`/`posix_spawn`/raw
  `fork()+exec()`. `memory.floor_bytes` (run-gate's own RSS,
  `/proc/self/statm`, read immediately before spawning) and
  `memory.peak_at_floor` (`true` when `peak_bytes <= floor_bytes` —
  unmeasurable beyond that floor, not necessarily the lane's true peak)
  now ride alongside `peak_bytes`; `footprint`/`history`/`doctor` print
  "(peak <= floor)" for such a run, and the footprint manifest's per-lane
  entry carries `peak_at_floor` from its most-recently-profiled run. SPEC
  `R-43i`/`R-44a` amended, LANE-AUTHORING.md's own footprint-budgeting
  guidance updated. **Round-2 review (RW-51/B5):** contract Sec 3a
  requires `meta.expected` (the object `--meta`'s `start` carries) to
  name `source` — the manifest lane's own, so admission (RG-56) knows a
  rusage-derived expectation from a cgroup-measured one — and the shipped
  `footprint_manifest_lane_expected()` still returned the four-key object
  contract Sec 2.2 originally specified. Now a five-key object; a
  manifest entry written before this fix (no `source` key of its own)
  derives it from that entry's own `method`/`scope` pair instead of
  falling back to `null` outright. SPEC `R-44d` amended. **S10 (round-2
  review, RW-51):** the rusage path's `os.wait4()` reaps the lane's child
  directly, which never set `Popen.returncode` on the `proc` object
  itself (only `Popen.wait()` does that) — harmless in practice, but a
  spurious `ResourceWarning: subprocess <pid> is still running` under
  `python3 -W error::ResourceWarning`. `proc.returncode` is now set from
  `os.waitstatus_to_exitcode()`'s own result right after computing it.
- **RG-60 — exec-lane inflight record.** `run_exec_lane` now writes the
  same inflight record `run_container_lane` writes (after the profiling
  session, if any, is established and before the exec begins; cleared in
  the same `finally` that finishes profiling), so a client that dies
  mid-run leaves a recovery record naming the profiling session, exactly
  as a container lane's client would. Written unconditionally, profiled
  or not. Not wired into a re-attach of its own — RG-60's own scope is the
  record existing to be FOUND, not a new re-attach design. SPEC
  `R-43a`/`R-43f` amended (dropped the "an exec lane writes no inflight
  record" caveat). **Round-1 review (RW-43/B3):** both writers now stamp
  `runner` (`"container"`/`"exec"`) into the record, and the container
  path's `resolve_inflight` refuses to attach, follow, collect, or
  `docker rm -f` a record some OTHER runner wrote, and refuses to start a
  replacement that would overwrite it (SPEC `R-39f`) — the
  gap RG-60 opened: an exec-written record sitting at the SAME path a
  container lane reads, indistinguishable from one of its own, so a
  lane's `environment` flipping from exec to an ephemeral-container one
  between a crashed run and the next could otherwise re-attach to, or
  `--fresh`-remove, a persistent CIU runner this project never created
  (the CIU-104 incident class).
- **RG-55 — per-lane resource profiling, against the cgroup-profiler daemon
  contract (`RG55-INTERFACE-CONTRACT.md`).** Every lane invocation gets a
  resource profile — peak memory (+baseline, p90, DAMON hot-set), CPU
  cores, memory-full stall — from the daemon (`cgprofile-host-daemon`,
  `docker exec ... cgprofile ctl ...`) when reachable, or a coarser
  in-lane cgroup sample (`method: "basic"`) when it is not; never nothing,
  unless profiling is disabled outright (`RUN_GATE_PROFILE=off`,
  `[profile] enabled = false`, or a lane's own `profile = false`). Live
  acceptance, real docker, no daemon present (basic-path fallback): an
  ephemeral lane allocating ≥ 100 MiB measured a peak of **115523584 bytes
  (110.17 MiB)**; an exec-mode (`container-shared`) lane allocating 80 MiB
  on a persistent runner measured `peak_over_baseline_bytes` of
  **88612864 bytes (84.51 MiB)** over a 90.14 MiB baseline, with ≥ 2
  samples taken mid-run — both against this package's own numeric
  acceptance criteria (≥ 100 MiB / ≥ 70 MiB respectively). History schema
  2 (SPEC `R-36j`) carries the new `resources`/`profile_error`/
  `profile_ref` fields and five new series (median peak, +baseline,
  hot-set p90, CPU cores, memory-full stall) alongside the existing
  duration series. The three byte-valued series (peak, +baseline, hot-set
  p90) report the NEAREST-RANK p50 — an actual sample, never an averaged
  `.5` value on an even count (SPEC `R-36k`, RW-24, review round 2 S11);
  the CPU-cores and memory-stall series are not bytes and still average.
  New ambient override `RUN_GATE_PROFILE` (`"on"|"off"`,
  SPEC `R-43g`) for a runner without `docker exec` rights to a daemon it
  will never have. SPEC `R-43`.
- **`footprint` verb (RG-55/C5) — a committed resource budget,
  `run-gate.footprint.json`.** `./run-gate.py footprint [LANE] [--json]
  [--write]` distills history into a manifest TRACKED next to
  `run-gate.toml` (unlike `.run-gate/`, still gitignored); `--write`
  REFUSES (exit 2, naming why) when no lane has a completed, profiled run
  yet. `doctor` warns on drift (`[footprint] tolerance_pct`, default 25%)
  or staleness (`max_age_days`, default 30) against the live history; the
  run path reads it to fill the daemon's `expected` meta field and the
  footprint disclosure line's `| manifest <n> MiB` tail. **BREAKING
  (load-time):** `footprint` joins `doctor`/`validate-pointers`/`history`
  as a RESERVED lane name — a copied-script repo with a lane by that name
  must rename it. SPEC `R-44`.
- **RG-48 — `resources.cpus` → `docker run --cpus`.** Lane
  `[lanes.<n>.resources].cpus` or an environment-level fallback
  `[environments.<e>.resources].cpus` (lane wins), a decimal string
  matching docker's own grammar (`^\d+(\.\d+)?$`, > 0). Exec lanes get the
  pre-existing naming-only WARNING (docker exec can neither place nor cap
  work) rather than a refusal. `doctor` warns when a container lane's
  argv spawns workers by name (`-n auto`/`--workers auto`) and neither the
  lane nor its environment declares `cpus`. SPEC `R-29` amended.
- **`doctor`'s "profiler" check (RG-55/C7).** Daemon container
  present/running (`docker ps`), `ctl version` (contract/cgprofile
  version/DAMON state), the effective `[profile]` settings incl. whether
  `RUN_GATE_PROFILE` is overriding them, and — once the daemon answers —
  host and per-slice pressure via `ctl host`. Every finding is
  INFO/WARN/OK/SKIP, never FAIL: profiling is optional infrastructure.
  The pre-existing R-29 "no derivable memory ceiling" WARNING now names
  WHY when the cause is a PRIVATE cgroup namespace (the devcontainer/CI
  default: `/proc/self/cgroup` reads exactly `0::/`) rather than a
  misconfigured `$RUN_GATE_CGROUPFS_ROOT` — host-side slice truth is then
  reachable only through this same "profiler" check. SPEC `R-30c` (RG-61:
  this check had no rule id of its own until now).

### Fixed (detail)
- **RW-46a — the test suite no longer writes its RG-20/R-41 coordination
  locks into host `/tmp`.** `SHARED_LOCK_DIR` stays `/tmp` in production
  (both mutexes coordinate SEPARATE run-gate invocations on one host, by
  design); a new `RUN_GATE_LOCK_DIR` override (re-read on every call, same
  shape as `RUN_GATE_CGROUPFS_ROOT`/`RUN_GATE_PROC_ROOT`) plus an autouse
  `tests/conftest.py` fixture now points every test at a throwaway
  per-test directory. Root cause of 493 stale
  `run-gate-exec-*-runner.lock` DIRECTORIES found accumulated under
  production `/tmp` (never a legitimate shape — the code only ever
  `os.open()`s a plain FILE at that path): two existing tests deliberately
  `mkdir()`ed a directory there, with no cleanup, to prove the
  OSError-not-traceback path; fixed at both call sites plus a permanent,
  suite-wide teardown assertion against the defect class recurring
  anywhere. `doctor` gains an INFO check counting stale lock entries older
  than 1 day (naming how many are directories) — report only, never
  deletes.
- **RG-59 — live-run daemon-absent warning names the real cause.**
  `ProfilerClient._ctl`'s `json.JSONDecodeError` branch used to report
  "produced unparsable stdout" for two structurally different causes: a
  daemon container absent/stopped (`docker exec` itself fails before
  `cgprofile` ever runs, stdout is empty) and a RUNNING daemon returning
  genuinely malformed stdout. Matches docker's own exec failure via
  `daemon_not_running_reason()` — the ONE place both `doctor`'s "profiler
  daemon" WARN and this live-run reason get their text from, so the two
  surfaces cannot drift apart again. The genuinely-malformed-response case
  keeps "produced unparsable stdout". **Round-1 review (S2):** the first
  cut matched any stderr line CONTAINING "no such container"/"is not
  running" (case-folded) — which also matched a RUNNING, reachable daemon
  whose own `cgprofile` process crashed with an application-level
  exception mentioning those same words
  (`cgprofile.errors.TargetError: ... is not running`), misreporting a
  crashing daemon as "not deployed at all". Narrowed to docker's own exec
  failure signature specifically: a stderr line PREFIXED (not merely
  containing) with `docker:`/`Error response from daemon:` that also names
  a missing/stopped container — never a bare substring match against text a
  daemon's own application code might have produced, and never an exit code
  alone.
  **Round-2 review (S11):** those three exit codes are not one condition.
  125 says only that Docker itself could not complete the request; permission,
  transport, and argument failures collapse into it too, so it is explicitly
  indeterminate unless stderr positively names absence. 126 (command not
  executable) and 127 (not found) mean `docker exec` REACHED a live
  container and `cgprofile` itself could not be started inside it — a
  broken image or PATH, reproduced live on this host. Folding all three
  into "not running ... ciu up" told the operator to start a container
  that was already up. 126/127 now get their own `daemon_broken_reason()`
  wording naming the real condition.
- **RG-58 — bare-host `stall_timeout` gets a load-time WARNING + a
  matching `doctor` WARN, never a refusal (RW-27a).** A `stall_timeout`
  declared on a `bare-host` lane was silently inert (`run_bare_host_lane`
  is a plain `subprocess.run` — no `ProgressWatch`/`LogStreamWatch`/timer
  of any kind watches it). Now: ONE load-time `run-gate: WARNING lane
  <name>: stall_timeout is inert on a bare-host lane` at config load
  (`_validate_lane`) and a matching `doctor` WARN, both from the SAME
  shared `bare_host_stall_timeout_inert_reason()` so the two surfaces
  cannot drift apart. Config still loads; exit code unchanged;
  container/exec lanes untouched. SPEC `R-30c`.
- **RG-61 — SPEC/CONSUMERS/LANE-AUTHORING/backlog/`usage()` documentation
  drift, eight items (S14 remainder).** New `R-30c` (the doctor profiler
  check's own rule id); `R-30`'s status-line count corrected (`INFO` is a
  fifth class, not a fourth); the RG-51 narrative's stale `0/0 -> 100%`
  wording corrected to describe RW-5's actual SKIPPED-verdict design;
  `CONSUMERS.md` gains full `[profile]`/`[footprint]` schema blocks and
  the `RUN_GATE_PROFILE` `on`-override + by-name-refusal behavior, plus a
  REAL `footprint --write` transcript replacing a fabricated one;
  `usage()` gains `RUN_GATE_PROC_ROOT`; a stale `R-43g`/`R-43h`
  cross-reference and an inaccurate "both had shipped in code" claim
  (`resources.cpus` is new this rev, not a backfill) both corrected.
- **RW-28 — every R2 (mutation) lane sets `judge.mutation.
  budget_per_candidate` (mandatory, not advisory).** A hung mutation
  candidate (a mutant flipping a `threading.Thread(daemon=True)` to
  non-daemon, blocking the process at interpreter exit) blocks the WHOLE
  R2 run when this key is unset — `stall_timeout`/`budget` bound the
  LANE, never one candidate. `assay.toml`'s `r2` lane now sets
  `budget_per_candidate = "900s"`.
- **The R3 `median-not-mean-series-stats` canary tracked the pre-RG-55
  `series_stats` block and became a false "broken canary" after byte-valued
  series moved to nearest-rank p50 (R-36k).** Its target now anchors the
  non-byte branch, which the existing CPU/stall outlier assertions exercise;
  the canary again rejects the arithmetic-mean mutant.

- **RG-53 — BREAKING: `tools/coverage_gate.py` now reads `missing_branches`
  and refuses a 0/0 diff.** Two independent semantic changes to the vendored
  diff-coverage gate the `selftest` lane's floor rests on:
  1. A changed line that executed but left an `if`/`for`/etc. arm untaken
     (present in the coverage JSON's `missing_branches`, absent from
     `missing_lines`) now counts as uncovered. `--cov-branch` (already
     passed by this project's own `selftest` argv) was previously
     decorative for the diff judge — only whole-file branch totals were
     ever measured, never intersected with the changed-line set. `Verdict`
     gains `branches_total`/`branches_missed`/`branch_partial_lines`,
     reported beside the line counts in both the OK and FAIL CLI lines.
  2. `total_changed_exec == 0` is now reported as **SKIPPED** — exit 0,
     `Verdict.verdict == "skipped"` (never `"ok"`, never a bare `100.0%`
     line) — naming the resolved base and how HEAD relates to it (`HEAD is
     on the base` or `HEAD is N commits ahead of the base; the diff
     touches no executable source line`), closing the `0/0 -> 100%`
     SILENT-pass trap RG-53/RG-51 found without turning every gate run
     that happens not to touch the judged file (e.g. this project's own
     `selftest` on `main` itself) into a hard failure. `evaluate()` itself
     stays a pure 0/0-is-100% classifier (existing direct callers/tests of
     `evaluate()` see identical `pct`/`passed` numbers; only the new
     `Verdict.skipped`/`.verdict` fields distinguish the case) — the
     SKIPPED reporting is CLI-level, in `main()`. Hard refusal (exit 2,
     naming the three known routes to a false 0/0) is now OPT-IN via the
     new `--refuse-empty-diff` flag; `--allow-empty-diff` no longer exists.
     **Reworked 2026-09-12 by RG-55 wave controller ruling RW-5** — this
     package's first landing of RG-53 made the 0/0 case a hard refusal by
     default, which put this project's own `selftest` lane permanently red
     on `main`; RW-5 corrected it to the SKIPPED design above.
  **BREAKING for every consumer of the vendored judge (topos pattern):
  re-copying `tools/coverage_gate.py` picks up BOTH stricter semantics —
  a lane that was previously green on an uncovered branch now fails, and
  one that was silently `0/0 -> 100% OK` now prints a loud, distinct
  SKIPPED notice (still exit 0) instead — plus `--allow-empty-diff` is
  gone (`--refuse-empty-diff` is its opt-in replacement, inverted
  default). Consumers re-copy on their own; this file does not push the
  change.** `run-gate.toml`'s own `selftest` argv is UNCHANGED — on `main`
  it now prints SKIPPED and exits 0; on a branch whose diff touches
  `run-gate.py` it judges those lines normally, same as every other
  consumer. `tools/coverage_gate.py`'s docstring records all three
  changes; `tests/test_coverage_gate.py` covers them (branch-partial lines
  staying/leaving covered, branch totals scoped to changed lines only,
  malformed branch-arc shape rejection, `Verdict.verdict` tri-state for
  both the 0/0 and nonzero cases, the base/HEAD relation text for both
  shapes, the `_empty_diff_notice` pure formatter for both the default and
  `--refuse-empty-diff` outcomes, and an end-to-end `main()` pair proving
  the default SKIPPED exit-0/stdout behavior and the opt-in refusal).

### Adoption / Migration Notes

- Declare an explicit environment `mode`: `ephemeral`, `exec`, or `host`.
  The name `bare-host` is still only a name; declare `mode = "host"` for it.
- With `--worktree PATH`, put `run-gate.toml` at the project path inside the
  selected worktree and keep shared settings in its nearest
  `run-gate.root.toml`. A missing selected config is a refusal.
- Container environments must resolve `cgroup_slice_env` to
  `CGROUP_PARENT_DEV_GATES`; the host must provide the loaded gates slice.
- Admission remains off unless `[admission] enabled = true`. Enabled projects
  must set `max_concurrent` and a locally available `ticket_image`.
- Replace shell conjunctions with `kind = "sequence"`; declare
  `[project].trunk` for first-parent merge-base behavior.
- To import external Assay lanes, keep `[assay].command` and `[assay].pins`
  and add `import = { environment = "...", lanes = [...] }`.
- Container environments that run Assay must mount a writable durable
  `state_root`; run-gate checks the mount before starting Assay.
- `run-gate status [--worktree PATH] [--json]` provides a read-only view of
  runner occupancy, inflight runs, and admission tickets.

## [23.9.1] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=084dfdfa2084652a937505ca2fc4535d33aff657 -->

### Changed
- controller: prepare linear P6 mutation tree (ce9cfc43)
- controller: correct P1 mutation base and PSI gate (2700c2b3)
- controller: launch final P1 mutation gate (ce777043)

### Documentation
- docs(RG-63): correction -- the 533s figure was contention-inflated, quiet-host re-measurement is 70s (ed64080f)
- docs(RG-65): independently reproduced by P194 -- explains why a green shared-lane gate can hide the bug (6dcb2190)
- docs(RG-63,RG-65): likely root cause for the BUDGET_EXCEEDED saga; new false-green CWD-resolution defect (42ff7e51)
- docs(RG-64): caller-side instance flock convention doesn't compose with run-gate's own internal exec lock (38048584)
- docs(RG-63): fourth data point -- raising assay-level lane budget had zero effect (cd675880)
- docs(run-gate): update RG-63 -- a third quiet-host attempt also timed out, likely a stale budget vs. a grown suite (631670b1)
- docs(run-gate): file RG-63 -- LANE_TIMEOUT may bundle exec-lock queue-wait under multi-package contention (a90728a1)

## [23.9.0] - 2026-09-18
<!-- cmru: generated -->
<!-- cmru: source-end=e49ec776fdf8f487b01d83237161dacbd2dfde17 -->

### Added
- feat(skills): add canonical single-tool skills for ciu, run-gate, assay, cmru, cgprofile (33c0b0c2)
- feat(assay): share review evidence capture and analysis (fde9527a)

### Fixed
- fix(assay): preserve verdicts for resume decoder resource errors (a84581fc)
- fix(assay): refuse deeply nested analysis JSON and expose captured failures (b48e873d)

### Changed
- controller: record Assay release PSI deferral (d7e83030)
- Merge accepted Assay RG-49 B9 provider repair (fb24a852)
- Merge current main before review evidence qualification (5a212412)
- controller: record RG-49 B9 repair handoff (54dfca2f)
- Merge latest main before release gate (aa27e79f)
- Merge latest main before release gate (ea72f244)
- Merge current main before Assay source-backed release (05efe06a)
- controller(rg55): record authoritative mutation observation (f3c1490b)
- controller(rg55): record P3 scope wording correction (c75443a3)
- controller(rg55): record P3 checkpoint evidence (b4c0df76)
- controller(rg55): record source-backed dry-run evidence (078dc8d8)
- controller(rg55): classify release log evidence (73b67271)
- controller(rg55): record P5 assay-source reconciliation checkpoint (23c57ba8)
- controller(rg55): record interim assay closeout status (f82e9b43)
- controller(rg55): record P4 closeout evidence refresh (3f234652)
- controller(rg55): point P5 review packet at RW-250 (b0d0c054)
- controller(rg55): record P1 survivor repair and R2 relaunch (c6245c19)
- controller(rg55): record P5 handoff contract correction (96720b29)
- controller(rg55): synchronize P5 review packet with RW-248 (bf5217bc)
- controller(rg55): record asynchronous P5 mutation launch (c73ba05f)
- controller(rg55): record P5 gate-full green (f8f2c8c3)
- controller(rg55): record P5 r1 r3 and doctor gates (ee60418d)
- controller(rg55): record P5 final selftest checkpoint (bf2108db)
- controller(rg55): record P5 review packet refresh (4534bb43)
- controller(rg55): refresh P5 Sol review packet (52e7f6ec)
- controller(rg55): record source integration preview (f8d78921)
- controller(rg55): record P6 resume3 launch (34fa9420)
- controller(rg55): record P6 second budget boundary (ee8de92a)
- controller(rg55): record P5 ended-watch repair (4962cc81)
- controller(rg55): record fresh P5 selftest launch (0abbe42d)
- controller(rg55): record P6 mutation resume (44e0e154)
- controller(rg55): record P5 coverage checkpoint (3878c4dc)
- controller(rg55): land SPEC-V8 Appendix D.6 (88d734d7)
- controller(rg55): sequence P5 after source-backed assay (8ca0096b)
- controller(rg55): disclose the assay 6.3 sequencing dependency (9264bd92)
- controller(rg55): record mutation lane wakeup state (4f5fa2c7)
- controller(rg55): checkpoint P5 and refresh Sol review packet (e9b21397)
- Merge branch 'main' into assay-source-backed-20260916 (afb36cd3)
- controller(rg55): record clean P1 mutation relaunch (0c0d55e4)
- controller(rg55): record temporary gate resource envelope (6109bafa)
- refactor(gates): consume assay from selected worktree source (cd4d19b0)
- controller(rg55): relaunch exact-tree P1 and P6 mutation gates (3933fdfd)
- controller(rg55): record run-gate 23.8.0 release and install (a11e4b14)

### Documentation
- docs(rg55): audit follow-up backlog scope (04abc3b7)
- docs(rg55): record gate-full relaunch (530955b0)
- docs(rg55): record cockpit carrier limitation (974c3ce4)
- docs(rg55): record P6 same-tree rejudge launch (6fc6529d)
- docs(rg55): record obsolete gate cleanup (da6d912e)
- docs(rg55): record close-out branch refresh (ee9a1fe1)
- docs(rg55): record resumed gate observation (e98bfed8)
- docs(rg55): record Assay 6.3 release reconciliation (460b4690)
- docs(rg55): record CMRU source integration (d62dd98f)
- docs(rg55): record P6 same-tree resume (0e2c6dd9)
- docs(rg55): correct takeover ruling sequence (da431d6a)
- docs(rg55): record Luna controller takeover (abc30b94)
- docs(rg55): defer cmru release fix to assay source integration (8ce7d8dd)
- docs(rg55): record assay release branch checkpoint (842ef1d9)
- docs(rg55): resume P6 mutation lane after budget exhaustion (7dd928af)
- docs(rg55): record live lane observation and watcher rearm (00bbfc3c)
- docs(rg55): record assay release preparation merge (1e2f55b9)
- docs(rg55): refresh final review packet references (28c8688a)
- docs(rg55): validate latest assay source against P5 (c0a694a5)
- docs(rg55): record assay source checkpoint and lane preservation (a1bc6ad9)
- docs(rg55): record latest assay source checkpoint (381d7838)
- docs(rg55): record assay source checkpoint (591d6b4e)
- docs(rg55): record detached observer re-arm (102247b6)
- docs(rg55): record scheduled live-lane observation (da232818)
- docs(rg55): correct asynchronous observer deadline (b862a73f)
- docs(rg55): preserve P5 backlog status during assay reconciliation (edc79150)
- docs(rg55): record P5 source-backed artifact cleanup (c7a00461)
- docs(rg55): align P5 handoff with fail-closed admission contract (9c6a044c)
- docs(run-gate): record source judge revision (e18102bc)
- docs(gates): close stale assay pin guidance (a8f04686)

### Testing
- test(assay): retire guarded resume decoder exemption (e6ac4730)
- test(gates): make source-backed assay runnable in tester (ed7884d7)

## [23.8.0] - 2026-09-16
<!-- cmru: generated -->
<!-- cmru: source-end=dee4226bf570cc9f32b3ea9c3a3f0da404fde90d -->

### Added
- feat(tester-unified): codify cockpit gate launcher (411150b1)
- feat(rg55-p4): RG-57 -- bare-host lanes are profiled (C4) (c37b6e94)
- feat(rg55-p4): RG-58 -- bare-host stall_timeout load-time + doctor WARN (C3) (e698835f)
- feat(rg55-p4): RG-59 -- live-run daemon-absent warning names the real cause (C2) (b5e4a9c6)
- feat(rg55-p4): RG-60 -- exec-lane inflight record (C1) (a6716422)

### Fixed
- fix(tester-unified): preserve host-visible tmp for judges (b3f3d5c3)
- fix(tester-unified): keep temp outside git namespace (f336dbff)
- fix(tester-unified): isolate temp without mount collisions (3d6c050d)
- fix(run-gate): keep empty identity response indeterminate (bc1a64f5)
- fix(run-gate): harden P4 recovery and profiling boundaries (a4786545)
- fix(run-gate): propagate base through gate-full conjunction (84fab73e)
- fix(run-gate): close exec inflight spawn window (28bc3feb)
- fix(rg55-p4): S11 -- split RG-59's daemon-not-running matcher, 125 vs 126/127 (89eb7e38)
- fix(rg55-p4): S10 -- set Popen.returncode after os.wait4 reaps the child (cf043dda)
- fix(rg55-p4): B5 -- meta.expected carries source (contract Sec 3a, RW-51) (07ae3a47)
- fix(rg55-p4): S2-S5 -- RG-59 false-positive fix, un-circular the killed-client exec test, stale comment, test-count recount (c49a5d58)
- fix(rg55-p4): RW-46b -- rusage memory.floor_bytes/peak_at_floor, honest disclosure of the fork/COW floor (2f10be9a)
- fix(rg55-p4): RW-46a -- isolate the test suite's exec/shared lock dir, root-cause the stale-lock-directory leak (c199fbdc)
- fix(rg55-p4): B4 -- doctor's profiler-daemon WARN names both fallbacks (RW-43) (9489bb6d)
- fix(rg55-p4): B3 -- container path refuses a foreign (exec-written) inflight record (RW-43) (05193f44)
- fix(rg55-p4): B1 -- rusage path takes numbers from the LANE's own child (RW-43) (a1cebacf)
- fix(rg55-p4): assay-r3 RED -- canary-run.sh's series_stats target went stale (7539a44e)
- fix(rg55-p4): selftest RED -- test_no_stdlib_violations missing 'resource' (session 3) (af654ede)

### Changed
- controller(rg55): land reviewed P4 and preserve operator backlog (dee4226b)
- Merge run-gate 23.8.0 P4 follow-ups (RG-55) (3baffc74)
- review(run-gate): accept RG-55 P4 (d8434fe5)
- review(run-gate): record timing-dependent stall oracle (4d69f197)
- review(run-gate): record tester gate launcher blocker (989065fc)
- review(run-gate): record P4 final review blockers (732c6b4d)
- review(run-gate): record blocked P4 Sol review (6b8e3252)
- ops(rg55): restore detached mutation completion watcher (7dd712c2)
- controller(rg55): record P6 oracle repair relaunch (8247d917)
- controller(rg55): record P6 retry and async development rule (3f0873a6)
- controller(rg55): record P4 mutation closure (90112d71)
- controller(rg55): record crash-revert witness (c477a4b4)
- controller(rg55): record crash-revert witness (d12ca4b3)
- controller(rg55): record promotion recovery checkpoint (3f4ab420)
- controller(rg55): record promotion recovery checkpoint (8429af19)
- controller(rg55): record P35 residual review blockers (ffd07276)
- controller(rg55): record CMRU review blocker (b95f0841)
- controller(rg55): record residual design blockers (4708ce23)
- controller(rg55): record CMRU BuildKit repair review (d642d23d)
- controller(rg55): send RG56 repair for verification (e2fc6b71)
- controller(rg55): record P1 incomplete mutation resume (5a7a846e)
- controller(rg55): record P35 review and repair dispatch (5955a050)
- controller(rg55): record RG-56 design blockers and repair (3616e467)
- merge main after run-gate 23.7.0 for RG-55 P4 (c8f1654c)
- controller(rg55): dispatch RG-56 design review (3df192a3)
- controller(rg55): persist contention-agnostic progress rule (9ed3cebe)
- controller(rg55): dispatch structural follow-up sidecars (7b60431c)
- controller(rg55): set structural contention direction (a1050e58)
- controller(rg55): resume P6 mutation evidence (2a853cf1)
- controller(rg55): distinguish P6 stopped from complete (f576084b)
- controller(rg55): record merged-assay review acceptance (b8c3580c)
- controller(rg55): record SPEC-V8 D.6 presence (5fc73b1d)
- controller(rg55): triage operator RG-45 addendum (690e89c0)
- controller(rg55): record merged-assay review dispatch (7e7b0363)
- controller(rg55): record p1 mutation resume (b032c268)
- controller(rg55): record assay merge and p1 resume (4840ef18)
- controller(rg55): record assay sidecar gate (eea6df52)
- controller(rg55): record subprocess timeout control probe (2851a88d)
- controller(rg55): record CMRU build-stall diagnosis (0bdf0b96)
- controller(rg55): stage isolated P3 report skeleton (d6ebe1bd)
- controller(rg55): record bounded P3 preflight dispatch (028e533a)
- controller(rg55): retire silent closeout audit (c2911162)
- controller(rg55): queue combined assay gate (4968cf38)
- controller(rg55): retire silent P4 reviewer (3fe2f342)
- controller(rg55): record P5 backlog identifier correction (04ea5f00)
- controller(rg55): detach P6 rejudge supervisor (81e1de6e)
- controller(rg55): record P6 rejudge requirement (0d5754ad)
- controller(rg55): dispatch P4 round-3 repair (86cf988e)
- Merge RG-26 gate-full base propagation proof (6f595186)
- controller(rg55): record focused cmru gate (be2a44f8)
- controller(rg55): record release-log and backlog triage (64fcd96e)
- controller(rg55): record CMRU Git fixture review blocker (4ef903f7)
- controller(rg55): record CMRU evidence repair and review dispatch (736ec931)
- controller(rg55): record CMRU evidence review rejection (ead7c996)
- controller(rg55): record takeover and PSI-aborted gate (acb2f717)
- controller(rg55): record P6 identity-preserving budget retry (bcf0d236)
- Merge main into RG-55 P4 repair (b4fb7b1b)
- controller(rg55): launch explicit P6 budget rejudge (6d49c72c)
- controller(rg55): record repair results and P6 rejudge deferral (30c00e18)
- controller(rg55): record mutation survivor gate failure (13a98cb2)
- controller(rg55): record resumed wave snapshot and P6 relaunch (786cb088)
- controller(rg55): correct P4 review round assignment (1d868bb6)
- controller(rg55): supersede stale P2 finalization dispatch (d8e33486)
- controller(rg55): supersede stale P2 finalization dispatch (d5db1118)
- controller(rg55): launch clean B096 gate retry (440d4278)
- controller(rg55): record P2 retry launch (a6e7e88a)
- controller(rg55): dispatch P2 finalization (1064ff27)
- controller(rg55): record B097 review acceptance (e9adbd67)
- controller(rg55): resume B097 review verification (1afba3b2)
- controller(rg55): disclose gate retry PSI race (db55c088)
- controller(rg55): record B096 gate failure (c3ac430e)
- controller(rg55): dispatch B097 final review (8f9f13c4)
- controller(rg55): defer launches under memory PSI (1315501e)
- controller(rg55): record B096 acceptance and gate (6f3709a2)
- controller(rg55): cap discovered mutation lane (72b1c825)
- controller(rg55): triage operator backlog addendum (81835dbc)
- controller(rg55): dispatch assay B097 (95e1159c)
- controller(rg55): approve P6 fresh R2 (fac9bc3b)
- controller(rg55): narrow P6 successor task (3f727b6e)
- controller(rg55): clear stale orphaned pytest (21288d4a)
- controller(rg55): dispatch fresh P6 Luna successor (53d304c3)
- controller(rg55): record unavailable P4 Sol review (de0d960d)
- controller(rg55): record green P4 mutation judgment (99620a0c)
- controller(rg55): record deterministic P6 timeout mutants (4a3b4426)
- controller(rg55): record P6 exact-tree resume (05b47e94)
- controller(rg55): record P6 resume progress (a4ee6290)
- controller(rg55): record unavailable Sol review runtime (4fd8afda)
- Merge branch 'main' into rg55-followups-run-gate (d4c57c1a)
- Merge branch 'main' into rg55-followups-run-gate (b72cba31)
- Merge branch 'main' into rg55-followups-run-gate (874ac05c)
- merge(run-gate): integrate P2 release tip for RG-55 P4 (f92241bb)
- log(rg55-p4): LOG entry for BRIEF-5 -- session 6 wind-down, third ade7916e85220fbb9 message (retraction + lock-cleanup disclosure) relayed (2ca41a02)
- log(rg55-p4): BRIEF-5 -- continuation brief for a fresh successor (operator wind-down; round-2 repairs done, parked on P2's 23.7.0 release) (23e91ce4)
- log(rg55-p4): correct r2-termination attribution (ade7916e85220fbb9 has no authority, per controller); re-verified clean; second unauthorized contact noted, not acted on (1f8d9ca3)
- log(rg55-p4): assay-r2 launched then killed mid-session (RW-52 superseded by RW-54) -- no survivor table, package stops here pending P2's release (e795c8f5)
- log+records(rg55-p4): session 6 LOG/REPORT -- B5 + S6-S11 repairs, regenerated transcript, three gate verdicts (round-2 review closeout) (f3b983ec)
- log(rg55-p4): session 5 REPORT -- RW-46a/b evidence, S1-S5 table, footprint transcript, doctor output, gate verdicts (4fa46b03)
- log(rg55-p4): all three gates GREEN (selftest, assay-r1, assay-r3); RG-62 filed for two pre-existing flakes found live (d444b246)
- log(rg55-p4): session 4 -- B1-B4 round-1 repairs done+verified, gates blocked by host-wide /tmp contention, BRIEF-4 (checkpoint cut) (00a79de4)
- log(rg55-p4): session 3 -- r1/r3 verdicts, r2 occupied, REPORT + BRIEF-3 (checkpoint cut) (0bb3bbeb)
- log(rg55-p4): session 3 -- Commits 5-8, selftest RED->RED->GREEN, footprint (5bdd7a2f)
- plan(rg55-p4): checkpoint -- BRIEF-2 (E-008 cut after C4/merge/C5, coordinator-issued) (b695db00)
- merge(rg55-p4): rg55-run-gate-client -- pick up P2's ongoing close-out work before C5's gates (0c782601)
- plan(rg55-p4): checkpoint -- BRIEF-1 (E-008 cut after C1-C3) (7ff1a819)

### Documentation
- docs(rg55): clarify path-based Sol handoff invocation (b48a68a5)
- docs(rg55): make Sol review launch selection explicit (e314719b)
- docs(rg55): record semantic pause checkpoint (fe4d9614)
- docs(rg55): reserve RG-63 for future P5 follow-ups (7e154817)
- docs(rg55): add manual Sol final-review packet (aff48e01)
- docs(controller): record P1 final gates (aa8d4649)
- docs(controller): record P1 rejudge and P4 gate (34140cd8)
- docs(controller): record P1 mutation resume (76401e1e)
- docs(controller): record CMRU candidate gates (de2e36d3)
- docs(rg55): record stale-process audit (65036b41)
- docs(rg55): record host saturation at P1 boundary (43f96368)
- docs(rg55): record P1 host-PSI observation (ce7f63c0)
- docs(run-gate): record RG-55 P4 round-3 repair evidence (b7d72b2f)
- docs(rg55): triage operator backlog addendum (fe903c10)
- docs(rg55): record B096 Topos qualification failure (4d80df50)
- docs(rg55): record B096 tester-unified reproduction ruling (b7ba999d)
- docs(rg55): record final narrow B096 dispatch (dadb39ca)
- docs(rg55): record B096 worker replacement (6ba7960a)
- docs(rg55): record B096 P25 repair gate failure (6ac5efc5)
- docs(rg55): record installed cmru repair (8ae1a185)
- docs(rg55): record deferred P4 watcher correction (8df7b01d)
- docs(rg55): record P1 coverage gate stop (37c2ad95)
- docs(rg55): record P1 mutation triage and RG-26 merge (f6fa81e6)
- docs(rg26): record final sidecar review (adfa3a5d)
- docs(rg55): record duplicate gate wrapper outcome (b971b4a1)
- docs(rg55): record duplicate gate wrapper outcome (ae93a7f5)
- docs(rg55): record B096 authoritative gate failure (d5dd7962)
- docs(rg55): record RG-26 review blocker (1a07b541)
- docs(rg55): record RG-26 review and repair brief (63fcd32f)
- docs(rg55): clear stale shared edit ask (8487e515)
- docs(rg55): clarify assay gate evidence (95f18931)
- docs(rg55): record B097 final gates (f841c7fa)
- docs(rg55): record assay recovery compatibility ruling (48019ab9)
- docs(rg55): record gate invocation correction (1f5474b6)
- docs(rg55): supervise mutation budget resumes (dde48b12)
- docs(rg55): queue B097 and P4 follow-up gates (9a61b9c9)
- docs(rg55): record resumed controller state (347e71ae)
- docs(rg55): record resumed controller state (e89e27de)
- docs(rg55): record resumed controller state (5be1e8de)
- docs(rg55): record resumed controller state (3af7556d)
- docs(rg55): record resumed controller state (9cc8becd)
- docs(rg55): record resumed controller state (2922434f)
- docs(rg55): record resumed controller state (d40aa8a2)
- docs(rg55): record resumed controller state (c32a8782)
- docs(rg55): record resumed controller state (457b79b3)
- docs(rg55): record resumed controller state (56634748)
- docs(rg55): record resumed controller state (dc097b81)
- docs(rg55): record resumed controller state (65e45a40)
- docs(rg55): record resumed controller state (abb993a8)
- docs(rg55): record p6 mutation launch (8dfae740)
- docs(rg55): record cmru coverage blocker (b3476ae4)
- docs(rg55): queue p6 mutation rerun (ec56b276)
- docs(rg55): record cmru coverage launch (2de4ef0d)
- docs(rg55): record p1 and cmru gate launches (f7a211b4)
- docs(rg55): record mdt release outcome (cc4b3c70)
- docs(rg55): queue fresh p1 mutation run (be1e8139)
- docs(rg55): record capped p6 full verification (6f4853ba)
- docs(rg55): record p4 selftest and queue r1 (4e1544ba)
- docs(rg55): queue cmru gate behind psi (c45e0314)
- docs(rg55): record capped p6 verification (84777d58)
- docs(rg55): restore controller log wrapping (196f192c)
- docs(rg55): record controller resume state (26e1160b)
- docs(run-gate): record P4 repair review verification (74464fed)
- docs(rg55): record independent assay B096 dispatch (9cdc94a2)
- docs(rg55): record asynchronous P6 resume (79830282)
- docs(rg55): record discarded assay review session (8f6d3759)
- docs(rg55): record assay B092 and B098 dispatch (876b8735)
- docs(rg55): record unavailable P4 reviewer runtime (1258506b)
- docs(rg55): record unavailable P1 reviewer runtime (16bf89b7)
- docs(rg55): record approved P6 mutation launch (22cecc6a)
- docs(run-gate): record P4 final gates (068c1dd0)
- docs(run-gate): record P4 final mutation verdict (97d294c0)
- docs(run-gate-project): record P4 survivor disposition state (e5072260)
- docs(run-gate-project): record P6 remaining mutation placeholders (1344dd55)
- docs(run-gate-project): record P4 survivor-oracle repair (3aea5a6e)
- docs(run-gate-project): record unhonored Sol review dispatches (7bc7119b)
- docs(run-gate-project): record P1 closeout receipt (addf20d5)
- docs(run-gate-project): record completed mutation campaign triage state (7949aa65)
- docs(rg55): record exact-tree mutation judgment (05663d7b)
- docs(rg55): rule merge-tip no-mutants invalid (fccba080)
- docs(rg55): record run-gate 23.7.0 release (8d8a66a8)
- docs(rg55-p4): S6 -- regenerate footprint manifest + CONSUMERS transcript from a fresh clean-tree selftest PASS (round-2 review, one generation stale) (864f60f3)
- docs(rg55-p4): regenerate run-gate.footprint.json + CONSUMERS transcript from a clean selftest PASS (9159c58d)
- docs(rg55-p4): RG-61 item 5 -- real footprint transcript, captured on e0e02dce (02707e30)
- docs(rg55-p4): RG-61 -- eight-item documentation sweep + RW-28 config + rev 42 (C5) (5b80c024)

### Testing
- test(run-gate): observe foreign refusal boundaries (b2eb633e)
- test(run-gate): pin textual Docker diagnostics (1dda3bb0)
- test(run-gate): terminate killed mutants promptly (e4888a7f)
- test(run-gate): synchronize moving progress oracle (eae1accf)
- test(tester-unified): derive worktree temp topology (5295df88)
- test(run-gate): isolate profiler doctor mount topology (0a875494)
- test(run-gate): pin empty identity fallback status (4a27eb42)
- test(run-gate): expose empty identity response collapse (dc936cc1)
- test(run-gate): cover P4 negative identity states (095f763d)
- test(run-gate): pin P4 identity and duration wiring (8f664a5b)
- test(run-gate): expose P4 final-review failures (8d6f38d1)
- test(run-gate): pin shipped gate-full base propagation (e766b75a)
- test(run-gate): close P4 page-size survivor (cd7596e9)
- test(run-gate): pin P4 R2 survivor oracles (12e4e150)
- test(rg55-p4): S9 -- scope host-/tmp assertion to this test's own container name, not the whole host (round-2 review flake) (0680d6d8)
- test(rg55-p4): S7/S8 -- pin exec/container runner stamp values, footprint source note, history any-vs-all caveat flags (round-2 review mutants) (459d07a5)
- test(rg55-p4): close the second selftest diff-coverage gap (doctor's peak-at-floor INFO block) (ec6cdc07)
- test(rg55-p4): close this session's own selftest diff-coverage gap (RW-46a/b new-code branches) (3f38dbaa)
- test(rg55-p4): close B1's own wave-diff coverage gap (KeyboardInterrupt/wait4) (50684f2c)
- test(rg55-p4): B2 -- oracles pinning the rusage arithmetic, mutant table (8c5af489)
- test(rg55-p4): selftest RED -- close the wave-diff coverage gap (session 3) (e0e02dce)

## [23.7.0] - 2026-09-13
<!-- cmru: generated -->
<!-- cmru: source-end=3ac2fd29bcb8d63151c9d2c015cad2e68550c98e -->

### Added
- feat(mdt-host-setup): round-1 repairs C9 -- devcontainer.json /run/cgprofile mount (RW-31/A2, D-30, M5) (d3aa5e6a)
- feat(mdt-host-setup): export CGROUP_PARENT_DEV_INFRA/_GATES to devcontainers (M3) (1de4c93c)
- feat(mdt-host-setup): render/install dev-infra+dev-gates, placement report, checks (M2) (22049949)
- feat(mdt-host-setup): add dev-infra.slice and dev-gates.slice units (M1) (16f3a476)
- feat(rg55-p2): C7 -- doctor's "profiler" check (daemon presence, ctl version/host) + the R-29 private-namespace WHY (e14615b3)
- feat(rg55-p2): C5 -- footprint verb (R-44): manifest build/write/read, doctor drift+staleness, meta.expected, disclosure line (6b9f2f0b)
- feat(rg55-p2): C6 -- resources.cpus (RG-48): --cpus cap, exec-lane naming-only WARNING, doctor worker-count check (f853fb52)
- feat(rg55-p2): C4 -- history schema 2, series_stats, resource columns (R-36) (d17f9899)
- feat(rg55-p2): C3 wiring -- token, daemon/basic orchestration, ephemeral+exec flows, re-attach/promote profiling rules (d8003d36)
- feat(rg55-p2): C3 (partial) -- profiling config + client + accumulator + sampler (4d684920)
- feat(rg55-p2): C2 -- assay-r1/r2/r3 + gate-full lanes for run-gate-project (42fc2d71)

### Fixed
- fix(run-gate): keep R3 canary aligned with byte median split (050c6417)
- fix(mdt-host-setup): round-2 repairs RC1 -- B7 byte-size parser, mdt-cgprofile.conf rename, S20(a)/(b) vacuous-assertion fixes (2922928c)
- fix(assay): B091 RW-36 -- liveness via argv_appended + judge.mutation.liveness gate (e27b107b)
- fix(mdt-host-setup): round-1 repairs C10 -- wizard earmark-sum fourth tier (S2) (e6af30df)
- fix(mdt-host-setup): round-1 repairs C6 -- check.sh B3 fail mechanism + M5 (S9, S5 leftover) (6d9da520)
- fix(mdt-host-setup): round-1 repairs C5 -- install.sh B3 WARN + M5 tmpfiles (83521c56)
- fix(mdt-host-setup): round-1 repairs C4 -- D2 gates ManagedOOMSwap, S5/S12 stale phrasing (21ca5e3f)
- fix(mdt-host-setup): round-1 repairs C3 -- cap-watcher covers dev-gates.slice (B1/D1) (b1ec4f2e)
- fix(mdt-host-setup): round-1 repairs C2 -- env.example B5 + D1 cap knob (f0601a17)
- fix(rg55-p2): RW-24 -- byte-valued series/manifest report nearest-rank p50, not an averaged .5 (026663c1)
- fix(rg55-p2): round-1 review fix -- B1-B5, RW-21 adoption, RW-23 items (5f91f308)
- fix(rg55-p2): RW-17 -- replace the test-only profiling kill switch with an operator-facing RUN_GATE_PROFILE override (b7771be1)
- fix(rg55-p2): basic-path final sample must not record a total docker-exec failure as data (38089fe6)
- fix(rg55-p2): close tools/coverage_gate.py's own diff-coverage gaps found by assay-r1 (45f2aa5a)
- fix(rw5): coverage_gate.py 0/0 diff reports SKIPPED, not refused or silently OK (8c76ba3e)
- fix(rg53): coverage_gate.py reads missing_branches, refuses a 0/0 diff (607950fd)

### Changed
- Merge run-gate P2 client (RG-55) (b54aa1f2)
- Merge assay P7 liveness repair (RG-55) (9d87c523)
- handoff(rg55): P2 BRIEF-7 (c1f70000) recorded; all tracks checkpointed -- controller session closed (f4b5ba5d)
- log+handoff(rg55): RW-58 -- P2's RW-56 remedy is green by hand but not through assay; successor relaunch rule (3 tries, then accept run 2 with disclosure) (68838d05)
- log+handoff(rg55): RW-57 -- P7 round 2 REJECT on B6 (false hung under xdist), gate green on 6f3aefad, rulings for the repair; wind-down state (P1/P4/P6 briefs, gate exit) in the handoff (e4bf71dd)
- records(rg55): P7 review round 2 -- REJECT on B6 (false-hung under xdist multi-process events file); B1-B5 verified; gate green on 6f3aefad (792fc1ba)
- handoff(rg55): controller handoff 2026-09-12 -- session wound down on operator instruction; open asks, running mutation containers, resume order, retention prompt (3184f57e)
- log(rg55): RW-56 -- P2 baseline failure root-caused (order-dependent lock-directory plant, pytest-randomly); final pass with PYTEST_ADDOPTS=-p no:randomly, tree unchanged; P4 parked at 1f8d9ca3 (af151007)
- log(rg55): RW-55 -- a closed P4 session re-woke via its own watcher and acted as a controller; stopped; P4 session 6's early r2 terminated (46e0ec5c)
- log(rg55): RW-54 -- P2's final pass FAIL/COMMAND_FAILED at the R0 baseline under contention; by-hand diagnosis first; P4's r2 moves behind the 23.7.0 release (12ea29ab)
- log(rg55): RW-53 -- P7 session 10 gate-unverified at the container cap; controller runs tester-unified on 6f3aefad (RW-39); round 2 dispatched (2214b12e)
- log+report(run-gate-project): P7 session 10 -- gate BLOCKED at the estate container cap (6f3aefad)
- log+report(run-gate-project): P7 session 10 -- B2-B5 + S-item records, mutant table, deferred S-items (03f42bb9)
- log(rg55): RW-52 -- bare niced mutation runs are PSI-gated, not slot-counted; P2 final pass + P6 r2 recorded (3125c389)
- log+records(rg55): RW-51 -- P4 round 2 ACCEPT-conditional (B5 meta.expected source); round-2 file committed (6ca6104d)
- log(rg55): dispatch table -- P7 session 9 (B1), session 10 dispatched for B2-B5 + gate (fe36d497)
- log(rg55): dispatch table -- P1 RW-48 fix landed + full r2 running; P6 session 10 dispatched (merge P1, r2 on slot) (93b5c368)
- log(rg55): RW-50 -- controller terminated P2's runaway candidate 105 (no per-candidate budget in the 186461de tree); disclosed (4b0073c0)
- log+records(rg55): RW-49 -- P7 round 1 REJECT (false survivor, idle-bound calibration, tests_completed path, schema disclosure, CHANGES); round file committed (ce782cca)
- log(rg55): RW-48 -- P1's BUDGET_EXCEEDED is the hang-at-exit mutant (assay 6.1.1 bucket semantics); root fix + one full r2; P6 r2 held (364945dd)
- log(rg55): dispatch table -- P4 session 5 green at 4fa46b03, review round 2 dispatched; RG-62 taken by flaky-test row (P5 row -> RG-63) (07064fde)
- log(rg55): RW-47 -- controller incident: image-filtered container sweep destroyed P1's relaunch; exact-name rule recorded (950b0093)
- log(rg55): dispatch table -- P7 gate GREEN on 8f972def (after a HEAD_CHANGED void), review round 1 dispatched (754515fb)
- log(rg55): dispatch table -- P1 r2 hit the lane budget at ~201/208; relaunch at the same tree (RW-41) (3a0a1ac5)
- log(rg55): dispatch table -- P6 live probes done, CP-12 (kill never finalized the session) fixed, r2 pending a slot (c3449e86)
- log(rg55): dispatch table -- P7 gate failures root-caused (8f972def), gate re-run in flight (d8fdf4fe)
- log(rg55): RW-46 -- run-gate test suite must isolate the host-wide exec lock dir; rusage floor_bytes; P4 session 5 dispatched (bd68672d)
- log(run-gate-project): P7 LOG self-hash for 95d02f50/ee24ced6 + REPORT "Gate repairs" section (session 8, 2 of 5 gate findings fixed so far) (33a30e11)
- log(rg55): dispatch table -- P6 session 8 dispatched (live probes, r2 when a slot frees) (5ff1b04c)
- plan+log(rg55): P6 review handoff; RW-45 -- builds under PSI, frozen-golden version string, CP-10 root cause (7d729852)
- log(rg55): dispatch table -- P7 gate RED (5 failures through the wheel), session 8 dispatched for root-cause fixes (d4af7995)
- plan(rg55): P7 review handoff (assay B091 liveness: plugin, injection rule, LivenessRunner, hung bucket, progress stream, rejudge) (35cd0ad8)
- log(rg55): RW-44 -- P6 C8 placement landed, session-6 decisions accepted, CP-10/CP-11, session 7 dispatched for close-out (baee1e28)
- log(run-gate-project): P7 LOG self-hash for afda58fd + deferred regression sweep result (8bf77745)
- contract+log(rg55): RW-43 -- P4 round 1 rulings (rusage via os.wait4, exec inflight stamp), contract §4.3a bare-host lanes, round file committed (2ec076e1)
- log(rg55): dispatch table -- P7 session 6 (A4, A5 done), session 7 dispatched for A6 close-out + gate (cafbc664)
- log(rg55): dispatch table -- P6 session 5 (C7 watch role, r0/r1 green), session 6 dispatched for C8 placement (a2e8741b)
- log(rg55): RW-42 -- two PSI-gated mutation runs estate-wide; P4 review round 1 dispatched on 0bb3bbeb, r2 pending a slot (c8b8bcd3)
- log(rg55): RW-41 -- assay per-tree resume identity rejected P2's 174 records after a LOG commit; re-run at 186461de; B092 filed via P7 (a6421295)
- log(rg55): dispatch table -- P7 session 5 (A3 complete, plugin JSON bug fixed), session 6 dispatched for A4-A6 (0a27778f)
- records(rg55): reviewer round files P2 r1-r2, P8 r1-r3 (written by the reviewers, committed by the controller) (d14d6523)
- log(rg55): dispatch table -- P4 session 2 checkpoint (C5 landed), session 3 dispatched for gates (41a7112b)
- log(rg55): RW-40 -- P2 assay-r2 lane timeout at 4 h, resumed; P4 woken under RW-39; P7 session 5 dispatched (db687aad)
- log(rg55): RW-39 -- non-mutation lanes may run under PSI while mutation runs live; P6 session 5 dispatched (C7 watch) (f7f3052c)
- log(rg55): RW-38 -- P8 merged (a71c46b0); operator host-install sequence is the gating step before any devcontainer rebuild (083ca0a8)
- merge(rg55): P8 -- mdt host-setup dev-gates.slice, cap-watcher gates knob, /run/cgprofile template mount + mdt-cgprofile.conf (review ACCEPT round 3) (a71c46b0)
- log(rg55): dispatch table -- P1 orphan verdict captured, budget key fixed (5ce232d1), r2 resume running under run-gate (1ce86520)
- log(rg55): dispatch table -- P6 session 3 checkpoint (C5), session 4 (Opus) dispatched for C6 (90a3f19a)
- log(rg55): dispatch table -- P8 round-2 repairs at e326cc9b, review round 3 dispatched (c7bf1f3a)
- log(rg55): dispatch table -- P7 session 3 checkpoint (RW-36 shipped, verify.py fix), session 4 dispatched for A3 (a11c1b21)
- log(rg55): dispatch table -- P6 session 2 checkpoint (C3, C4), session 3 dispatched (c95183d0)
- log(rg55): RW-37 -- P8 round 2 (B7 size parser, B8 fail-open wording, mdt-cgprofile.conf, merge-ordering constraint) (799181c2)
- log(rg55): dispatch table -- correct three dispatch timestamps (clock read after the fact) (0d3c9c6b)
- log(rg55): dispatch table -- P8 repair set + M5 at ae38d55a, review round 2 dispatched (ff229505)
- log(rg55): RW-36 -- liveness injection via argv_appended, gated by judge.mutation.liveness; P7 session 3 dispatched (33355aaf)
- log(rg55): dispatch table -- P6 session 1 checkpoint (C1, C2), session 2 dispatched (dd3e324b)
- plan(rg55): P5 handoff (run-gate client v1.1: transport seam, gates slice default, policy author, watch consumer, placement requests, RG-56 admission) (114befed)
- plan(rg55): P6 handoff (cgprofile follow-ups: CP-2 socket, CP-4..CP-7, cgprofile.slice, CP-8 watch, CP-9 placement) + RW-35 (7c8e5573)
- contract(rg55): v1.1 amendment (RW-34) -- two carriers, watch streaming, placement, liveness policy, gates slice (6b719d22)
- log(rg55): RW-33 -- P7 liveness mechanism decided (materialized pytest plugin + LivenessRunner), successor dispatched (85096342)
- log(rg55): RW-32 -- P8 round-1 rulings (D1-D5), M5 template mount folded into round 2 (8e54094b)
- design(rg55): amendment A2 / RW-31 -- exec and socket as interchangeable carriers (D-30) (dfaaae09)
- plan(rg55): P8 review handoff (mdt dev-gates.slice) (913385eb)
- revert(mdt-host-setup): withdraw dev-infra.slice (RW-30) -- the daemon ships its own cgprofile.slice (b9e628f5)
- design(rg55): amendment A1 / RW-30 -- daemon is the singleton watcher in its own cgprofile.slice; dev-infra withdrawn; dev-gates stays in mdt (5edec58c)
- design(rg55): liveness/placement/admission design of record (D-17..D-26) + RW-29 -- P7 assay B091, P8 mdt slices handoffs, SPEC-V8 D.7 (11ac5d67)
- plan(rg55): controller log -- RW-28 (hung mutant unblocked; budget_per_candidate mandatory for r2 lanes; B088 re-judge rule) (a9c6d72a)
- plan(rg55): RW-27 third track -- P4 run-gate follow-ups (RG-57..61) handoffs, P5/P6 scheduled (808560d3)
- plan(rg55): controller log -- RW-26 (orphaned P1 r2 container after the low-memory guard; untracked long lanes) (ec64d1fa)
- build(rg55-p2): RW-25 -- assay-r2 jobs=2 for the final close-out mutation run (186461de)
- plan(rg55): controller log -- RW-25 (stale P2 r2 run stopped; final r2 with jobs=2 on the close-out tip), P1 status (cf574f8f)
- plan(rg55): controller log -- P2 review round 2 ACCEPT (two records-only conditions), RW-24 byte medians, close-out plan (14094086)
- Merge branch 'main' into rg55-run-gate-client (a55e4d3e)
- contract(rg55): RW-21 scope-container absolute counters + RW-11 file list -- goldens regenerated (3b75e1df)
- plan(rg55): controller log -- P2 review round 1 REJECT, RW-21 (scope-container absolute counters), RW-22 (r2 fix-round policy), RW-23 (reviewer asks ruled) (8452914d)
- plan(rg55): controller log -- RW-19/RW-20 (mutation-lane budgets and resumes) + dispatch state (P2 review round 1 started) (70b0bba3)
- plan(rg55): adversarial review handoffs for P1 (daemon) and P2 (run-gate client) (ead72a73)
- plan(rg55): controller log -- RW-17/RW-18 (RUN_GATE_PROFILE override, inspect reuse) + the live-probe-only final-sample bug note (e3663418)
- plan(rg55): controller log -- RW-13..RW-16 (status on finished sessions, real report, no-token recommit, write guard) + CP-5 deferral (29ecb7f2)
- plan(rg55): controller log -- RW-10..RW-12 (canary shape, basic-path file list amendment, await_container tick shape) (ca2e8c1d)
- plan(rg55): controller log -- RW-5..RW-9 (0/0 SKIPPED semantics, judge scope, process) + dispatch state (02a15202)
- chore(rg55-p2): vendor assay-6.1.1.pyz for run-gate-project's assay lanes (f687a4ed)
- plan(rg55): P1/P2 implementer handoffs (dispatched 2026-09-12 in parallel per RW-1) (6f827c29)
- plan(rg55): controller log -- record the P0 freeze commit (e499a168)
- plan(rg55): P0 -- interface contract frozen, golden fixtures, RG-56/RG-57 + CP-1..3 filed, SPEC-V8 D.6, controller log (63b928da)
- plan(run-gate): RG-55 lane resource profiling -- wave plan of record from the 2026-09-12 operator interview (90cfcd42)

### Documentation
- docs(rg55): record release dirty-file escape hatch (3ac2fd29)
- docs(rg55): record assay deployment verification (4da28687)
- docs(rg55): record assay release (5bd55394)
- docs(rg55): record scoped backlog preservation ruling (519a0b40)
- docs(rg55): record P2 final adversarial review (581e7e99)
- docs(rg55): record concurrent origin merge (18d49d87)
- docs(rg55): record cmru pushed-snapshot release rule (72905500)
- docs(rg55): record P7 final review and merge (7d5915d2)
- docs(rg55-p7): record final adversarial review (bbd76a92)
- docs(rg55-p7): record final registered gate (90ad8c90)
- docs(rg55-p2): record RW-58 mutation evidence and triage (83094759)
- docs(rg55): record PSI-gated P2 gate interruption (d772fa03)
- docs(rg55): record controller takeover and backlog triage (13ecbc71)
- docs(rg55-p2): BRIEF-7 -- successor handoff for T6 (RW-56/RW-58 findings, 18 verified survivors, candidate 105) (c1f70000)
- docs(run-gate-project): P7 checkpoint BRIEF-9 (B1 done+committed; B2-B5+S-items+gate deferred to a fresh successor) (2c967cae)
- docs(run-gate-project): P7 checkpoint BRIEF-8 (all 5 gate findings fixed; second gate run launched + parked, watcher armed) (8f972def)
- docs(run-gate-project): P7 LOG self-hash for b3f31506 + REPORT A6 section + checkpoint BRIEF-7 (edb995f4)
- docs(run-gate-project): P7 checkpoint BRIEF-6 (A4+A5 shipped; A6 open) (a51b2d23)
- docs(run-gate-project): P7 LOG/REPORT for A5 (c15f6040) (1eaf5683)
- docs(run-gate-project): P7 LOG/REPORT for A4 (5baf2670) (e6a35ff0)
- docs(run-gate-project): P7 LOG/REPORT for 99463ae5+d1540eda + checkpoint BRIEF-5 (72baf838)
- docs(rg55-p2): record T6's first assay-r2 run -- BUDGET_EXCEEDED at 172/283 (RW-40) (647a2cc6)
- docs(run-gate-project): P7 LOG/REPORT for A3 (44dd12ca) + checkpoint BRIEF-4 (4ace234f)
- docs(rg55): P8 REPORT round-2 final -- Gates section refresh (9 assertions), Tip self-reference fix (e326cc9b)
- docs(rg55): P8 REPORT round-2 repairs table + B8/S17/S18/S19 REPORT-side fixes (96a737d1)
- docs(mdt-host-setup): round-2 repairs RC2 -- B8 docker-fail-open correction, S16 worst-case share, S19 ordering sentence (f3ef7b80)
- docs(run-gate-project): P7 checkpoint BRIEF-3 (RW-36 shipped; A3 design decided) (d2b7c76d)
- docs(run-gate-project): P7 LOG self-hash for RW-36 commit (e27b107b) (c8200271)
- docs(rg55): P8 REPORT rewrite for round-1 repairs -- refreshed tip, repairs table, M5, gate verdict (ae38d55a)
- docs(mdt-host-setup): round-1 repairs C8 -- declare CGROUP_PARENT_DEV_GATES in AGENTS.md (D4/S3) (3cd5a91c)
- docs(mdt-host-setup): round-1 repairs C7 -- README B4 sequence rewrite, D1/D2/D3/S1/S4/S10/S11 docs, D5 Changes (20d52736)
- docs(run-gate-project): P7 LOG/REPORT for A2 (f4fa1788) + checkpoint BRIEF-2 (ef5088f6)
- docs(run-gate-project): P7 checkpoint BRIEF-1 (A1 done, A2-A6 open) (723c431d)
- docs(run-gate-project): P7 LOG entry for f649a249 (afac6fcb)
- docs(run-gate-project): P7 LOG/REPORT records for A1 (de32bb91) (5a25655f)
- docs(rg55): P8 REPORT -- final tip, operator command sequence, gate verdict (7bd2f03c)
- docs(mdt-host-setup): dev-gates docs, operator upgrade sequence (M4) (4ec6dcfa)
- docs(rg55): dstdns adoption brief -- DRAFT, not dispatched (P3 fills versions + DAMON overhead) (cc7489c6)
- docs(rg55-p2): SPEC R-43f/R-43a -- profile_token is not recorded on the exec-lane path (69d46544)
- docs(rg55-p2): B3/M5 correction -- M5 is an equivalent mutant, not a closed oracle gap (ACCEPT condition 2) (82094849)
- docs(rg55-p2): file review round-1 deferred residues as backlog RG-58..RG-61 (cc19e1f0)
- docs(rg55-p2): session 7 close -- RW-25 stale r2 run stopped, partial verdict recorded (f08080e7)
- docs(rg55-p2): fix round 1 -- LOG/REPORT records (per-blocker, per-S-item, live probe) (a7a84e09)
- docs(rg55-p2): LOG -- RW-20 ruling, survivor triage items 4-6, shared-worktree concurrency note (d57c3634)
- docs(rg55-p2): session 7 records -- C6/C5/C7/C8 LOG+REPORT, final gate sweep, live footprint probe (62d9a66a)
- docs(rg55-p2): C8 -- SPEC R-43/R-44/amendments, README/CONSUMERS/LANE-AUTHORING, CHANGES, backlog FIXED, revision 41 (ac885ed4)
- docs(rg55-p2): checkpoint after RW-17 + C4 fully done -- LOG, REPORT, BRIEF-6 (38dc9576)
- docs(rg55-p2): checkpoint after C3 fully done + live-probed -- LOG, REPORT, BRIEF-5 (a5a3023b)
- docs(rg55-p2): checkpoint after C3 (partial) -- LOG, REPORT, BRIEF-4 (40c1aa65)
- docs(rg55-p2): checkpoint after C2 fully done + verified -- LOG, REPORT, BRIEF-3 (62f8a18f)
- docs(rg55-p2): checkpoint after C1-rework + C2 vendoring -- LOG, REPORT, BRIEF-2 (554d1a1a)
- docs(rg55-p2): checkpoint after C1 -- LOG, REPORT, BRIEF-1 for successor (1dc201ab)
- docs(run-gate): RG-55 -- file lane resource-usage profiling as a backlog item (15322d20)

### Testing
- test(mdt-host-setup): round-1 repairs C1 -- test-render.sh B2/B6/S7/S8/S14 (244728c0)
- test(mdt-host-setup): add renderer test, wire into the registered gate (62927f1f)
- test(rg55-p2): assay-r2 survivor 9 -- ResourceAccumulator._cores_max one-sided-None pair (098cf24c)
- test(rg55-p2): assay-r2 survivor 8 -- ProfilerClient.start's --meta content (9bcbcd6c)
- test(rg55-p2): assay-r2 survivor 7 -- ProfilerClient._ctl's missing-"ok"-key default (a0edc4ae)
- test(rg55-p2): cover footprint_manifest_lane_peak_median directly (assay-r1 finding) (8faaf969)

## [23.6.2] - 2026-09-11
<!-- cmru: generated -->
<!-- cmru: source-end=5c879d3fa9a67a59ae83a6c3869781ed0329f3ef -->

### Fixed (detail)
- **RG-52 — a comparison base reached a conjunction lane's inner `bash -c` as
  unquoted shell text.** A `kind = "command"` lane propagates its base with a
  `{base}` token in its own argv; `shlex.join` quotes the argv ELEMENT, but
  that element *is* the script the inner `bash -c` re-parses, so
  `--base 'main;touch /tmp/PWNED'` ran `touch` — on a `bare-host` lane, on the
  real host. Git's own ref grammar permits `;`, backticks, `$`, `|`, `&` and
  quotes, so this was reachable from a genuine branch name too.

  `check_base_charset` now refuses any base outside `GATE_SAFE_BASE_RE`
  before it can reach substitution, `--request-base`, or any shell — the
  exact counterpart of `check_worktree_charset` (`R-5`) for the other value
  consumer pointers embed into shell strings. A leading `-` is refused
  separately, on position grounds, because a sub-invoked
  `./run-gate.py --base -weird` would parse it as an option. `--base`
  refuses (exit 2); a `ciu.worktree-instance.json` `base_ref` degrades to
  the `@{upstream}` fallback instead, since a file must never abort a gate
  run — both share the one regex. No real base shape is affected: branch
  names, remote-tracking refs, tags, slashed/dotted names and raw SHAs all
  pass. Found by adversarial review of RG-51; folded in here on an operator
  size call. (RG-53, from the same review, stays OPEN — it changes
  `coverage_gate.py`'s pass/fail semantics estate-wide and needs its own
  cycle.)

- **RG-51 — a delegating lane's DEFAULT comparison base was a REMOTE-tracking
  ref** (`__revision__` 39 → 40). A lane that delegates its base
  (`judge.base_source = "request"`, or a `{base}` token in a command lane's
  argv) invoked without `--base` fell straight through to `merge-base HEAD
  @{upstream}`. Under a "batch commits locally, push later" policy that ref
  drifts behind local work with nobody touching config (measured at 85 and 88
  commits behind in two different projects' lanes in one week), so the default
  silently reproduced the `judge.base = "origin/main"` staleness hazard
  `base_source = "request"` exists to escape — just relocated from a project's
  `assay.toml` into run-gate's own fallback.

  `resolve_comparison_base` now consults, BETWEEN the winning `--base` flag
  and that unchanged `@{upstream}` fallback, the `base_ref` string `ciu
  worktree create|add|adopt` records in `ciu.worktree-instance.json` at a
  managed worktree's CIU root — the ref the tree actually forked from,
  normally a LOCAL branch. Read as a FILE FORMAT (stdlib `json`, well-known
  filename), never a Python import from `ciu`: separate projects, and this
  launcher must run on a fresh clone with zero installs. Both the worktree
  root and the effective project dir inside it are checked, in that order,
  because ciu writes the record at the CIU root, which sits below the git
  worktree root in a monorepo.

  **A recorded ref is used only when it is gate-safe ref text, the record's
  `branch` still matches the tree, git resolves it to a LOCAL branch there,
  `merge-base(base_ref, HEAD)` still EQUALS the `fork_point_sha` ciu recorded
  at creation (ciu CIU-106), and that branch does not already contain the
  tree's HEAD.** These are the safety property, not formalities — THREE
  successive adversarial review rounds each found a FALSE GREEN in the
  preceding cut of this change, every one of them narrowing the judged diff:
  - `ciu worktree adopt` records the adopted checkout's HEAD, and
    `merge-base` against an ancestor of HEAD collapses to that commit — run
    the gate right after an adopt and it would judge zero changed lines.
  - A merged-but-not-torn-down worktree has a real, live `base_ref = "main"`
    that `main` has since absorbed: same collapse, and it was true of 4 of
    the 7 real ciu worktrees in this estate. `git merge-base --is-ancestor
    HEAD <base>` now refuses it, fail-closed, and also covers the
    own-branch and literal-`HEAD` cases (the frozen-id `adopt` case is
    caught by the must-be-a-local-branch clause instead).
  - That same worktree with ONE more commit passes every check above:
    containment stops firing while `merge-base` has quietly moved to the
    pre-merge branch tip, and in the fast-forward variant nothing derivable
    from `base_ref` distinguishes it from a healthy fork. **ciu now records
    the fork commit** (CIU-106) and run-gate requires `merge-base` to still
    equal it. Equality, not an ordering test: a base gaining UNRELATED
    commits leaves `merge-base` unmoved and so already passes. Fail-closed
    on a missing or malformed fork point, so a worktree created by an older
    ciu — or by `adopt` — keeps its previous `@{upstream}` behaviour, and
    says so, until it is recreated. The two guards do NOT subsume each other,
    verified against the real function: a worktree with no commits of its own
    has `fork == merge-base == HEAD`, passes equality, and is caught only by
    containment.
  - A fifth round added one more, found by asking a different question: every
    clause above is about the commit GRAPH, and a branch that committed work
    and then REVERTED it satisfies all of them while producing an EMPTY diff
    — `0/0 = 100%` again. Nothing escapes the judge there (there is no work),
    so it is not the same class; it is another inlet into RG-53, and
    `git diff --quiet <fork> HEAD` closes it for the cost of falling back to
    a base that has something to judge.

  What run-gate hands the judge is now that verified fork COMMIT rather than
  the branch name, so nothing can move it between run-gate's check and the
  judge's own `merge-base` minutes later.

  A tag and a `refs/remotes/…` ref are refused too — the latter because a
  remote-tracking ref is the very thing RG-51 exists to stop defaulting to.
  The allow-list on the recorded ref exists so that RG-51 does not widen the
  pre-existing inner-shell substitution hole from an operator's own command
  line to a git-excluded JSON file; that hole itself is closed separately, on
  the `--base`/`{base}` path, by RG-52 above — one regex, two consumers.

  Every failure mode — absent, unreadable, permission-denied, a FIFO or
  device that would block or explode on read, not JSON, not an object,
  `RecursionError` from deeply nested JSON (a `RuntimeError`, not a
  `ValueError`), missing/non-string/blank `base_ref`, and every rejection
  above — degrades to the pre-existing `@{upstream}` path. `--base` still
  wins outright and a plain checkout is unaffected. Disclosure runs both
  ways, because half of RG-51 was that staleness must be visible: a winning
  record is printed together with the `@{upstream}` ref it displaced, and a
  record that is found and rejected prints `run-gate: ignoring <record>:
  <why>` (the refusal names it too). One deliberate widening — a tree with a
  usable record but no upstream now resolves instead of refusing.

  Two limits worth knowing before relying on this. **It goes inert when the
  worktree is kept current:** merging the base INTO the branch, or rebasing
  onto it, moves the merge-base as surely as merging the other way, spends
  the record, and drops back to `@{upstream}` — a loss of benefit, not a new
  hazard, since the fallback errs WIDE. And **it is sound at run-gate's own
  boundary only:** only the base STRING changes here, and what the judge does
  with it is the judge's contract — assay's `resolve_base` returns HEAD's
  FIRST PARENT and discards the supplied base entirely when HEAD is a merge
  commit (assay B008), which predates this change and behaves identically
  under `--base`. Filed as RG-54. SPEC.md `R-35a`.

  **Consumer note:** the new default is inert until worktrees are recreated.
  Every worktree record that exists today predates `fork_point_sha`, so all
  of them fail closed and keep the old `@{upstream}` behaviour (saying so on
  stdout). Requires ciu with CIU-106; older ciu is fine, it just never
  arms the new path.

<!-- cleared 2026-09-09: the RG-41 write-up that was here (log-stream
     command-lane liveness, LogStreamWatch, three review-round fixes) is
     already shipped -- see [23.6.0]/[23.6.1] below and
     KNOWN_ISSUES_TODO_BACKLOG.md's RG-41 entry for the full detail. Found
     stale (still describing already-released work) while auditing for
     unreleased ciu/cmru work on 2026-09-09 -- this project's standing
     housekeeping rule (clear this block by hand after every release,
     cmru's generator never does it) had been written down here before but
     not actually carried out. -->

### Changed
- backlog(run-gate): RG-54/RG-53 -- record the first-parent 0/0 seen in a real artifact (743869fe)
- RG-51/CIU-106 round-5: a graph clause is not "is there anything to judge" (d8b6f70a)
- RG-51/CIU-106 round-4: capture the fork point at CHECKOUT, not at worktree add (3f5e8912)
- ciu CIU-106 + run-gate RG-51: record the FORK COMMIT, and require it to still hold (d683f608)
- Merge branch 'main' into rg51-worktree-base-fallback (0e339770)
- run-gate: RG-52 gate-safe comparison base; RG-51 held OPEN on a third false-green (3e146571)
- run-gate: RG-51 review round 2 -- a live branch is necessary, not sufficient (f69bda14)
- run-gate: RG-51 review round 1 -- only a live branch may displace @{upstream} (1bcdc8a8)
- run-gate: RG-51 -- default the comparison base to the worktree's recorded fork point (3a4d33cb)
- backlog: RG-51 -- a delegating lane's default base falls back to stale @{upstream} (a1f3744d)
- run-gate: correct RG-50's vendored-copies claim -- in-monorepo consumers are symlinks (977a4d70)
- run-gate: RG-50 -- ProgressWatch's B065 own-clock branch divides by an index of 0 for the first real mutation candidate, crashing the gate (74b964d9)
- Merge nyxloom-P109 -- B9 feature-intake chat bridge over Mattermost (f26aec22)
- backlog(run-gate): file RG-47 -- run-gate.toml resolves relative to invoking CWD, not --worktree (94fe6d06)

### Documentation
- docs(run-gate): RG-49 corroborated by a second independent hit (dstdns-P93) (c4c75211)
- docs(run-gate-project): RG-49 -- RG-38's --state-dir mkdir fails on a root-owned synthetic parent in Mode-B partial-bind-mount worktrees (04cfaac2)
- docs(nyxloom): record the tip's gate PASS; add run-5 evidence to RG-48 (45cb78fc)
- docs(nyxloom): record P109's gate verdict; file run-gate RG-48 (74cd60b2)

## [23.6.1] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=ec0bc47fc05f487c5518ed57ff9393745d83383b -->

### Fixed
- fix(run-gate): RG-41 round-3 review -- thread lifecycle on stall, non-UTF-8 byte resilience (c1735aa4)
- fix(run-gate): RG-41 round-2 review -- join() fired on every stall, not just contention (085eff02)
- fix(run-gate): RG-41 round-1 review -- log-stream re-attach staleness, join disclosure, RG-46 filed (db8e46a6)
- fix(run-gate): RG-41 -- container command-lane liveness from log-stream silence (8055e4e6)

### Testing
- test(run-gate): RG-41 round-4 review -- pin errors=replace at the real call site (238edccf)

## [23.6.0] - 2026-09-08
<!-- cmru: generated -->
<!-- cmru: source-end=36eddc76a590c167655de44faa05ba1e06a810ec -->

### Added
- feat(run-gate): 'host' becomes a container default, 'bare-host' is the literal old behavior (rev 24, R-38*) (e7d5cd7c)

### Fixed
- fix(run-gate): round-2 adversarial review -- ASSAY_FLAG_FLOOR, state-dir keying, disclosure (06ba982f)
- fix(run-gate): RG-44/RG-38/RG-40, plus an RG-43 sweep gap found closing the gate (6075a645)
- fix(debian-install-v2): adversarial review batch 2 -- SystemExit boundary, real-dump parsing, RG-43 docs cleanup (d0bb64ea)
- fix(run-gate): fix 10 of main's own tests that assumed host=bare execution, post-merge (01e58c4c)

### Changed
- Merge remote-tracking branch 'origin/main' into debian-install-update (2161b7d3)
- Merge remote-tracking branch 'origin/main' into debian-install-update (6aa14599)

### Documentation
- docs(assay,run-gate): design R0 structured-report tiebreak, file B078, move RG-45's disposition (10a413c1)
- docs(run-gate): RG-38 -- note assay B066's shipped, blocker cleared (555cc95c)
- docs(run-gate): RG-45 -- note 5th reproduction, now under quiet host load too (ab946258)
- docs(run-gate): RG-45 -- vitest RPC heartbeat can spuriously fail a lane under host-wide multi-tenant CPU contention (897df443)
- docs(run-gate): RG-44 -- GONE_SIGNALS case-sensitivity vs this docker version's lowercase stderr (dd8beda6)
- docs(run-gate): renumber the host/bare-host flip -- real collision with main's RG-39/R-39, filed as RG-43/R-42 (eb759ba5)

## [23.5.0] - 2026-09-03
<!-- cmru: generated -->
<!-- cmru: source-end=7cd835a06bf1bc66c2d0d0e612c56df178fc970b -->

### Fixed
- fix(run-gate): RG-39 review report -- strip stray NUL bytes from prior commit (ad2b0e2d)
- fix(run-gate): RG-39 -- cover acquire_exec_lock's OSError branch (diff-coverage floor) (fefc6c19)
- fix(run-gate): RG-39 -- internal exec-mode mutex, no caller flock required (rev 34, R-39) (2c6b2bbc)

### Changed
- merge(run-gate): RG-39 -- internal exec-mode mutual exclusion (rev 35) (609dfb67)

### Documentation
- docs(run-gate): RG-39 exec-mutex merged (609dfb67, rev 35); RG-42 filed for an unrelated pre-existing ciu8 gate-linkage gap (ff1f9a63)
- docs(run-gate): resumable-gate wave SHIPPED -- 23.4.0 merged, released, deployed (471703ee)
- docs(run-gate): RG-39 exec-mutex review round 1 -- ACCEPT (467b2358)

## [23.4.0] - 2026-09-03
<!-- cmru: generated -->
<!-- cmru: source-end=b7b5f38dd7655cc44049d1bb3667ad705c1cd4f0 -->

### Added
- feat(run-gate): bk-lane.sh BK_QUEUE overrides the pipeline queue per build (E5-R6) (17077426)
- feat(run-gate): bk-lane.sh trigger + collector (REMOTE-LANES seam 4) (8fcf3dd9)
- feat(run-gate): Buildkite pipeline generator (REMOTE-LANES seam 2) (c07ae6af)
- feat(run-gate): RG-36 -- liveness judged from the progress file, with an optional stall_timeout (rev 34, R-40) (10aa59e2)
- feat(run-gate): RG-34 -- doctor names an unprefixed script path in a container command lane (rev 34, R-30b) (1e41069f)

### Fixed
- fix(run-gate): RW-37 follow-up -- restore line 1259's coverage after the fix stole it (d274bc73)
- fix(run-gate): RW-37 -- an absent schema key in an inflight record is corrupt, not a mismatch fall-through (0f866432)
- fix(run-gate): review round 2 nits N-a and N-b -- both one-liners, both taken (713887fc)
- fix(run-gate): RW-25 -- an inflight record of another schema is REFUSED, not disclosed-and-overwritten (3af55353)
- fix(run-gate): RW-28 -- a follower that outlives its owner is promoted, not left with an orphan (G2) (7fd45793)
- fix(run-gate): RW-29 -- the owner's identity is namespace-safe, and unknown means ALIVE (G3) (d16d9380)
- fix(run-gate): RW-27 -- silence is measured from the FILE, not from this client (G1) (43d66ba8)
- fix(run-gate): close collect's two uncontracted exits; round-2 nits (E5-R17/R18/R19) (c2105cf7)
- fix(run-gate): bound artifact downloads by stall, API calls by total time (E5-R16) (ef8396df)
- fix(run-gate): bound every request; point §3 at the LANE-AUTHORING rule (E5-R14/R15) (d58f122b)
- fix(run-gate): review round 1 — traversal, swallowed --dry-run, unbounded poll, exit codes (a777f109)
- fix(run-gate): RW-19 -- S7 + N1..N5 + hollow tests 2-6, and one real flake in the wave's own fixture (d7e280ce)
- fix(run-gate): RW-18 -- the dry run names the real outcome, and every path discloses the lane's bounds (S5+S6, R-39b/d) (ffc64903)
- fix(run-gate): RW-17 -- a COLLECTED run's duration is the container's own FinishedAt - StartedAt (S4, R-39c) (86f7f7b4)
- fix(run-gate): RW-20 -- a live owner whose container is already gone is re-polled before the refusal (R-39e) (cb6104a4)
- fix(run-gate): RW-15 -- drop `--since`; plain `docker logs -f` already replays from the first line (S1, R-39b) (a8dc5ebc)
- fix(run-gate): RW-16 -- "gone" is only "No such object", and the name is not the identity (S2+S3, R-39b) (3f157a3e)
- fix(run-gate): RW-13 -- a misplaced LANE key says "move it", and RG-32's impact is the parsed 13 (B1, R-08a) (074ae074)
- fix(run-gate): RW-14 -- a live owner's container is FOLLOWED, never hijacked (B2, R-39e) (73f2bb14)
- fix(run-gate)!: RG-32 -- `pins.*.budget` refused at load; pin tables validate their keys (rev 34, R-08a) (8db781e6)
- fix(run-gate): RG-35 -- a lane's container is found again after its client dies (rev 34, R-39) (6fe633f5)

### Changed
- merge(run-gate): resumable-gate wave (E-1) -- 23.4.0, rev 34 (2dfc45df)
- merge(run-gate): E-5 Buildkite seams 2+4 -- pipeline generator from --list, bk-lane.sh trigger/collector, 72 network-free tests, REMOTE-LANES manual updated (c79d374b)
- backlog(run-gate,assay): the progress/re-attach/unbounded-budget pattern as estate default -- RG-35..RG-37, B065..B067 (b57b2d12)

### Documentation
- docs(run-gate): renumber the wave's own RG-39/RG-40 -- real collision with main's RG-39 (f239001a)
- docs(run-gate): RW-38 -- RW-37's fix shipped an incomplete diff, caught by re-verifying the gate myself (5857045c)
- docs(run-gate): RG-39 exec-mutex review round 1 ACCEPT -- merge-ready, waiting on the wave to land first (62cd09ad)
- docs(run-gate): RG-39 exec-mutex implementer verified, gate GREEN -- merge sequencing decided, review round dispatched (1f601fdd)
- docs(run-gate): new backlog RG-39 (exec mutex) dispatched -- separate branch, plus a real ID-collision note for the wave's own merge (118f79a0)
- docs(ciu): v8 design set rev 3.2 / SPEC-V8 draft.5 -- round-2 delta audit folded (T2-01..T2-10 + every incomplete/broke audit row), canonical lock keys + ciu lease, [ciu] inherit, ciu8 decision recorded; demo ciu.toml files re-included in git (v7 **/ciu.toml rule hid them); RG-39 annotated as buildable; nyxloom NL-6 filed (ccbc02bf)
- docs(run-gate): round 3 NOT ACCEPT -- RW-37, RW-35 was wrong, fix-and-reverify (5c07b5c5)
- docs(run-gate): resumable-gate wave -- review round 3 (verification-only): NOT ACCEPT, RW-35's ruling not implemented (a5b2834a)
- docs(run-gate): correct RW-32 -- already implemented at 7fd45793, no addendum (5c2a77a0)
- docs(run-gate): fix package 2 landed at 661fde05, gate GREEN -- RW-32..RW-36 ruled (718070ee)
- docs(run-gate): fix round 2 -- gate verdicts and what was deliberately not done (661fde05)
- docs(run-gate): RW-30, RW-31, RW-26 -- a dated measurement with its command, the N5 path, and RG-34 closed (2cb91b4e)
- docs(run-gate): RG-39 -- no internal mutual exclusion around the container exec (1f312ab1)
- docs(run-gate): E-5 merged (c79d374b); run-gate review round 2 NOT ACCEPT -- RW-27..RW-31 ruled, fresh fix implementer for package 2, round 3 verification-only (7fb0adde)
- docs(run-gate): adversarial review round 2 -- NOT ACCEPT, 1 new blocker (4a7a490b)
- docs(run-gate): E-5 review round 2 ACCEPT -- E5-R17..R19 (fold SF1 + nits before the merge); LANE-AUTHORING §5 quotes the generator's exact glob (477f80f9)
- docs(run-gate): E-5 Buildkite seams 2+4 -- adversarial review round 2, ACCEPT (10dced36)
- docs(run-gate): fix successor returned green at 21e6bbea, RW-23..RW-26, reviewer round 2 dispatched; E-5 E5-R16 landed at ef8396df, round 2 dispatched (740f43b4)
- docs(run-gate): E-5 controller log -- E5-R14/R15 landed at d58f122b; E5-R16 bounds downloads by stall (59a2120f)
- docs(run-gate): fix round 1 part 2 -- LOG + REPORT, the live two-client probe, RW-20..RW-22 as ruled (21e6bbea)
- docs(run-gate): E-5 controller log -- round-1 fix package at 6dceaaf0 (65 tests); E5-R13..R15; curl timeouts follow-up then round 2 (4f23919d)
- docs(run-gate): REMOTE-LANES §3/§4/§6 corrected after review round 1 (6dceaaf0)
- docs(run-gate): E-5 review round 1 NOT ACCEPT -- E5-R7..R12 ruled; LANE-AUTHORING §5: remote-capable lanes keep artifacts under .assay/ (3f148522)
- docs(run-gate): E-5 Buildkite seams 2+4 -- adversarial review round 1, NOT ACCEPT (31efccca)
- docs(run-gate): E-5 controller log -- BK_QUEUE follow-up landed at 17077426, reviewer round 1 dispatched (7eb3beea)
- docs(run-gate): E-5 controller log -- Buildkite seams 2 and 4 landed on feature/run-gate-buildkite-seams; E5-R1..R6; BK_QUEUE follow-up then review (1dfc07ae)
- docs(run-gate): REMOTE-LANES §3/§4/§6 point at the real Buildkite tools (81ff037f)
- docs(assay,run-gate): limits reset -- three implementers dispatched in parallel (assay gen 11, run-gate fix successor, E-5 Buildkite seams) (c4cdd5e9)
- docs(run-gate): controller log -- the fix implementer's selftest verdict is quoted, not read; successor re-gates first (b30a900d)
- docs(run-gate): resumable-gate wave -- fix implementer checkpointed at e87007cc (RW-13/14/16 landed, gate green); RW-20..RW-22; no successor dispatched (session limit) (d615cc2e)
- docs(run-gate): fix round 1 -- LOG entry and continuation BRIEF 1 (E-008 cut) (e87007cc)
- docs(run-gate): LANE-AUTHORING.md + REMOTE-LANES-BUILDKITE.md -- sibling guides to CONSUMERS; E-5 (remote/async lanes) recorded in the post-v10 wave plan (780f9a98)
- docs(run-gate): resumable-gate wave -- reviewer round 1 NOT ACCEPT (2 blockers); RW-13..RW-19 ruled, fresh fix implementer dispatched (bdad6768)
- docs(run-gate): adversarial review round 1 -- NOT ACCEPT, 2 blockers (be7d94b3)
- docs(run-gate): resumable-gate wave -- follow-up package verified at 73e6b061, reviewer round 1 dispatched (70f676c4)
- docs(run-gate): RG-40 filed (RW-9) and --fresh's conjunction shape documented (RW-10) (73e6b061)
- docs(run-gate): resumable-gate wave -- implementer returned gate-green; controller log with RW-9..RW-12 (061fd861)
- docs(run-gate): wave records for rev 34 + RG-39 (coverage_gate dirty-tree line numbers) (d4e8e137)
- docs(run-gate): RG-34 addendum — second independent repro, broader scope (ff922ddd)
- docs(run-gate,assay): run-gate resumable-gate wave dispatched (E-1: RG-35/36/32/34 -> 23.4.0); operator rulings D1-D7 accepted, F015 leaves Wave D (DA-R21) (dc6e88c4)
- docs(run-gate,assay): RG-37/RG-38 id swap -- resume-state durability is RG-38, RG-37 is the ciu v8 session's container-derivation row (05e123d3)

### Testing
- test(run-gate): RW-29 -- cover the kernel that will not name the namespace (f4a46459)
- test(run-gate): cover the owner-liveness and follow-path edges (diff-coverage floor) (450b3e22)

## [23.3.0] - 2026-09-02
<!-- cmru: generated -->
<!-- cmru: source-end=b36c6925d1d8ff8bf6fd4b74de8a5bd9f3855dbe -->

### Fixed
- fix(run-gate): RG-33 -- every assay lane runs with --resume and --progress, judge floor refused by name (rev 33, R-38) (0a4862db)
  - Hand-authored detail (folded in post-release, the standing rule): every
    `kind = "assay"` lane is now invoked with `--resume --progress
    .assay/progress-<assay_lane>.jsonl`, unconditionally, on every runner.
    Measured cause: dstdns's `sql-mutation` lane re-tested the first of four
    target files from mutant #1 on three budget-capped retries because the
    argv never carried `--resume`. Both flags are no-ops on a lane without R2
    (assay's own contract), so R0/R1 lanes are unchanged; an R2 lane resumes
    from `.assay/mutation-state/` on retry and streams progress beside its
    verdict under the git-ignored `.assay/`.
  - **Consumer note (breaking for very old pins):** the flags need a judge
    that knows them — assay **>= 2.4.1**. A pin declaring an older `version`
    is refused at argv construction by name (lane, pin, version, floor,
    remedy); a pin without a declared version reaches the judge and fails
    loudly there. Re-pin before adopting rev 33 (in this estate only `cmru`
    was below the floor, at 2.3.0; re-pinned to 4.1.0 in `b36c6925`).

### Documentation
- docs(run-gate): RG-34 — schema lane argv doesn't template {worktree} into its own script path (eeda67ce)
- docs(run-gate): RG-33 — assay mutation lanes never pass --resume, retries restart from scratch (a04c95c2)
- docs(run-gate): RG-32 — pins.assay.budget is silently inert, real value lives in the consumer's assay.toml (8be4c6b9)

## [23.2.2] - 2026-09-01
<!-- cmru: generated -->
<!-- cmru: source-end=fad40555fb0f8125315f3811a8dcd95bea6db9c3 -->

### Fixed
- fix(run-gate): RG-31 -- assay_toolchain_findings routes --worktree through resolve_worktree_scope (rev 32) (0efd062e)

## [23.2.1] - 2026-08-31
<!-- cmru: generated -->
<!-- cmru: source-end=fe09688572dc7d744ba81b6b471eb4908599ffa6 -->

### Fixed
- fix(run-gate): RG-30 -- doctor/--check-env honor --worktree (rev 31) (89ca96ba)

### Changed
- backlog(run-gate): file RG-31 -- assay_toolchain_findings bypasses RG-30's validated worktree resolution (da535655)

### Documentation
- docs(run-gate): RG-30 FIXED + run-gate-P04 LOG/REPORT (60512539)

## [23.2.0] - 2026-08-31
<!-- cmru: generated -->
<!-- cmru: source-end=7c47a70710eac58697641d9ee2444a1ea0db8af3 -->

### Added
- feat(run-gate): RG-27 -- lane invocation history + the `history` query verb (rev 30) (1687b60d)

### Fixed
- fix(run-gate): RG-27 round-2 review -- B1 history read scope, B2 at-most-once flush, S1/S2 (0e6d0ea4)
- fix(run-gate): RG-27 -- record inline in main(), and cover the wiring in-process (afcdb39f)

### Changed
- backlog(run-gate): file RG-30 -- doctor/--check-env ignore --worktree, same pattern RG-27 just closed for history (5df35ce4)

### Documentation
- docs(run-gate): RG-27 -- P03 LOG/REPORT carry the real round-2 gate verdict (56d98572)
- docs(run-gate): RG-27 FIXED + run-gate-P03 LOG/REPORT (dbaccfe1)

### Testing
- test(run-gate): RG-27 -- in-process cover for the B1/S1 main() dispatch branches (dc3b1490)

## [23.1.0] - 2026-08-31
<!-- cmru: generated -->
<!-- cmru: source-end=1f47601c1b69a3503c4d94caca3ca90c373f8e0b -->

### Added
- feat(run-gate): RG-26 -- --base REF reaches a delegating assay lane as --request-base (7b30bc49)
- feat(run-gate): RG-25 -- doctor/--check-env preflight assay-lane toolchain fitness (9a403da3)
- feat(run-gate): RG-21 -- doctor names the linked-worktree host-lane git view (9adf11fc)

### Fixed
- fix(cmru,run-gate): RG-29 -- cmru/run-gate.toml's assay pin still named the vanished 2.2.0 sidecar (0ad5372d)
- fix(run-gate): P02 review round -- batch the fitness probe (B2), tell the truth about what dry-run and doctor start (B1/B3) (2f266885)
- fix(run-gate): RG-23 -- declare the env-forward breaking change and widen the drift sweep (c55f5748)
- fix(run-gate): RG-24 -- exec-mode container names resolve from the judged worktree (bd1a3f85)

### Changed
- backlog(ciu,run-gate): file CIU-75 -- backport v8 F2 identity source (breaking, ciu 7.6); retriage CIU-55 -> RG-27 -- gate invocation history + query verb (a78a0046)
- backlog(run-gate,ciu,assay): RG-25/RG-26 -- backport ciu CIU-72 (b)/(c) to the current gate; CIU-73 needs no code (b2884e76)
- backlog(ciu,run-gate): file CIU-71 -- build-context project-directory gap; RG-24 -- exec-mode container resolution is repo-scoped not worktree-scoped (92ae1917)

### Documentation
- docs(run-gate): usage() names the doctor/--check-env checks this bundle added (08783d09)
- docs(run-gate): P02 bundle LOG + REPORT (RG-21/23/24/25/26) (e8a6a34b)
- docs(assay): file the 2.1.0->2.3.0 review-gap audit and its backlog (B030-B034, RG-23) (142143a4)

## [23.0.0] - 2026-08-24
<!-- cmru: generated -->
<!-- cmru: source-end=f8178d9b0b821405f4f0fb8831d710056352193f -->

### Added
- feat(run-gate): adopt estate release orchestration with a diff-coverage floor (b6ec5d6a)

### Fixed
- fix(run-gate): resolve adversarial-review findings on the release-adoption program (db173082)
- fix(run-gate): run the selftest lane in host mode, not tester-unified (ca023b78)
- fix(run-gate): scope the selftest diff-coverage floor to run-gate.py alone (1c1d2fda)
- fix(run-gate): RG-22 — safe.directory global-config write survives pre-existing entries (9ad6388f)

### Changed
- backlog(run-gate): RG-22 — safe.directory overwrite fails when global config has multiple entries (2174d22e)

## [22] - 2026-08-24 — RG-sweep program complete

Backlog entries RG-1..RG-20 implemented (RG-18 excepted — dstdns-side scope,
see its backlog body), adversarially reviewed by two independent fresh
reviewers (findings fixed in rev 21–22 commits), then verified end-to-end.
Merged to main as `vbpub@91df32ee` (--no-ff, no conflicts).

### Rev map (one backlog item each unless noted)
- rev 4 RG-15 — assay lanes execute in the selected worktree
- rev 5 RG-11 — reserved exit codes: 2 config/refusal, 3 infrastructure
- rev 6 RG-4 — pins.version actually checked (whole-token grammar)
- rev 7 RG-16 — central configs may define shared lanes
- rev 8 RG-3 — dual-mount degeneracy fix
- rev 9 RG-5 — `{worktree}` substitution hardened (quoting/injection)
- rev 10 RG-6 — exec-mode refusal names the project-agnostic remedy
- rev 11 RG-17/RG-19 — required_env preflight + forwarding log + --check-env
- rev 12 RG-1 — conjunction override guard (`--worktree`/`--allow-dirty`)
- rev 13 RG-12 — failing-container evidence preserved (mode 0600)
- rev 14 RG-10 — artifacts key + unconditional verdict/evidence disclosure
- rev 15 RG-2 — `validate-pointers` verb + estate linkage meta-tests
- rev 16 RG-8 — `--dry-run` plan rehearsal on all three runners
- rev 17 RG-20 — resource-aware admission (slice budget from cgroupfs,
  shared-infra locks, lane `resources` key)
- rev 18 RG-9 — `doctor` preflight verb
- rev 19 RG-14 — wheel as second artifact (version derived from __revision__)
- rev 20 RG-13 — docs sweep + estate adoption retro ×9 projects
- rev 21–22 — adversarial-review hardening (SPEC header Rev 5 lists the
  rule-level deltas R-02..R-32)

### Verification ledger (2026-08-24, phase B/C)
- Suite: `pytest tests -q` → **205 passed** on the branch pre-merge and again
  on shared main post-merge.
- `--list`: all 9 consuming projects, rc=0.
- Every declared lane executed end-to-end (16 total): mdt/smoke, plesk/smoke,
  topos/py-compile, topos/topos-suite (2922 passed, diff-coverage 100% floor),
  pwmcp/tests (8 passed), nyxloom/tester-unified (diff-coverage 100% floor),
  srdm/unit, srdm/e2e (full systemd suite), ciu/ciu, cmru/{assay, coverage
  (1675 passed, 100%), canary, mutation, gate}.
- Assay judgment read SEPARATELY from each verdict artifact (LESSONS L4):
  assay claims R0–R3 PASS; ciu claims R0–R1 PASS (its declared rigor);
  cmru claim R0 PASS.
- cmru/gate conjunction rc=0 with every sub-invocation carrying explicit
  `--worktree {worktree}` — RG-1's guard exercised against a real daemon.
- cmru/mutation took its honest self-skip path (no changed src since
  cmru-v5.0.0), proving the KI-18 base-resolution contract.
- srdm/coverage **fails from a linked worktree** (covergate git plumbing hits
  the main checkout's gitdir, which gate.sh's single-subtree mount does not
  carry) and **passes on main** — environment topology, not a run-gate defect;
  run-gate's own exit-status passthrough and clean-tree refusal behaved
  correctly throughout. Filed as RG-21 with candidate directions.
- Merge held one foreign uncommitted edit (ciu/docs CIU-V7 proposal notes)
  via tagged stash round-trip; restored untouched afterwards.

### Re-copy obligation (drift marker = 22)
All nine in-repo consumers invoke `../run-gate-project/run-gate.py` through a
SYMLINK — zero re-copies owed inside vbpub. Any out-of-repo COPY of an older
revision (none known today) must re-copy before its next gate run.
