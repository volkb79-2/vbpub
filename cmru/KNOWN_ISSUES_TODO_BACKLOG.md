<!-- Evidence scrub 2026-11-10: environment-specific host identities, host addresses, controller paths, SSH key material and fingerprints were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
<!-- Evidence scrub 2026-11-10: environment-specific home, checkout, worktree, and per-run temporary paths were normalized to neutral placeholders; command output and verdict text are otherwise unchanged. -->
# CMRU — Known Issues, TODO & Backlog

> **This is the canonical CMRU issue tracker.** File CMRU bugs and enhancements **here**, in
> the CMRU product repo — not in consumer repos. Consumers (e.g. dstdns) that discover a CMRU
> gap while building/operating a stack should report it here and keep only a pointer on their
> side. Each issue is fixed in this repo with **code + tests + spec + docs** in lockstep.
>
> Normative behaviour is defined in [`docs/SPEC.md`](docs/SPEC.md) (`S-xx` IDs). When an issue
> changes behaviour, the SPEC change is part of the fix, and the SPEC ID is cited below.

## Latest closeout status

| ID | Status | Fix commit |
| --- | --- | --- |
| KI-249 | **MERGED (2026-12-31, merge `75e40c61c` of gated head `7a79d0b26`)**: `[[project.vendored]]` declaration (`972747783`), build-time bundle-manifest `vendored` record, plan-time probe with the `[INFO] Vendored provider moved:` line (`a1b1538a9`); series commits `972747783`, `a1b1538a9`, `f13a91374`, `246ed84b2`, `7a79d0b26`; witnesses in `cmru/tests/test_ki249_vendored_signal.py` (57 tests) and docs updated; full-suite gate PASS 7065 passed / 6 skipped at `7a79d0b26`; narrow re-review PASS WITH NITS, follow-up round 2026-12-31 folded the nits. | `972747783`, `a1b1538a9`, `f13a91374`, `246ed84b2`, `7a79d0b26` |
| KI-256 | **FIXED IN THIS BRANCH** (filed 2026-12-22 by the cmru250 successor; reached the
controller, which chose KI-256's option A): `label` is now OPTIONAL on a `github-release`
source, so a venv-only wheel is declarable and `cmru versions drift`'s no-label SKIPPED
branch is reachable; a label that IS given is still validated as an image label name | `cmru250-resolver` |
target MUST name an image `label`, so a wheel that no image installs cannot be declared at all —
and `cmru versions drift`'s own "declares no `label`, so there is no image label to compare" SKIPPED
branch is therefore unreachable. Either `label` becomes optional (the verb already tolerates its
absence) or that branch is deleted; `cmru/src` + schema, owes an R2 | — |
| KI-255 | **FIXED at `28c0655fa`**: `cmru versions drift --target ID` now narrows the comparison to the requested union — unselected `github-release` targets are skipped instead of reporting a false DRIFT. Witnesses in `cmru/tests/test_versions_github_release.py`: `test_drift_target_selection_checks_only_the_requested_matching_target`, `test_drift_target_selection_refuses_only_the_requested_drifted_target`, `test_drift_target_selection_checks_the_union_and_leaves_others_unchecked`; `docs/cli-review.toml` rationale rewritten and `cli-extended surface sync` run (KI-255) | `28c0655fa` |
| KI-258 | **FIXED at `b18e1e770`** (fix round `f76f7c81b`, docs `3282bb8ac`): `cmru versions preview`/`resolve` emit an INFO note on stderr (and `preview --json` carries `newer_line` when present) when an OCI major-line range constraint is outrun by a newer stable version outside it, and report an in-constraint newer version declined by the age window as `visible, not yet eligible`; when an age-ineligible in-constraint version and an out-of-constraint stable version coexist, the newest stable version wins; resolved versions, exit codes and committed `resolved` records are unchanged, `--quiet` mutes the console note, and no manifest is fetched for versions outside the constraint. Witnesses in `cmru/tests/test_versions.py`: `test_newer_line_note_outside_constraint_is_an_info_nudge_not_a_refusal`, `test_newer_line_note_reports_an_age_ineligible_version_as_visible_not_yet_eligible`, `test_newer_line_note_absent_on_newest_line_and_non_line_constraints`, `test_quiet_suppresses_the_newer_line_console_note_but_the_json_report_keeps_it`, `test_newer_line_note_ignores_a_pure_prerelease_listing`, `test_newer_line_note_sees_newest_stable_on_a_later_listing_page`, `test_newer_line_note_covers_expanded_caret_and_tilde_constraints`, `test_resolve_emits_the_newer_line_note_for_an_age_ineligible_version`, `test_preview_json_omits_newer_line_key_for_a_target_without_a_note`, `test_newer_line_note_survives_an_interrupted_resolve_and_resume` | `b18e1e770`, `f76f7c81b`, `3282bb8ac` |
| KI-254 | **FIXED at `f8e134cd7`**: a READ-ONLY `cmru release --dry-run` no longer takes the exclusive release lock (the launcher uses `contextlib.nullcontext()` for dry-run and keeps `release_lock` for mutating releases, which still refuses exit 4). Witnesses in `cmru/tests/test_cli_release_dry_run_lock.py`: `test_release_dry_run_plans_while_the_exclusive_release_lock_is_held`, `test_real_release_still_refuses_while_the_exclusive_lock_is_held` (KI-254) | `f8e134cd7` |
| KI-253 | **FIXED at `3acd58da3`** (config half at `ae320a297`). `StepConfig.progress_paths` (validated list of non-empty strings, relative to command cwd) reaches `procio.run_streaming`, and `run_release_gate.py` forwards real nested-lane progress growth to `.assay/progress-release-gate.jsonl` (no timer heartbeat); `[steps.run-tests]` declares that path. Witnesses: `cmru/tests/test_runner_progress_paths.py::test_declared_progress_path_growth_keeps_a_silent_step_alive`, `::test_hung_step_with_a_static_declared_progress_path_is_still_killed`, `::test_step_progress_paths_refuse_invalid_values`; `cmru/tests/test_release_gate.py::test_lane_progress_forwarder_writes_only_when_the_nested_file_grows`, `::test_invoke_lane_forwards_real_nested_progress_growth_to_the_source_project`, `::test_cmru_run_tests_declares_the_release_gate_progress_file` | `ae320a297`, `3acd58da3` |
| KI-245 | FIXED IN THIS BRANCH (filed 2026-12-16 from the same campaign's attempt 3: both local shards ended `shard_outcome=failed` with FOUR surviving mutants, all in `cmru/src/cmru/rollout.py` — `:71 boolop-swap And->Or`, `:124 boolop-swap Or->And`, `:158 compare-swap NotEq->Eq`, `:257 boolop-swap Or->And`. Each escaped for a structural reason a naive replacement test would repeat: a precedence flip `(A and B) or C` whose existing negative controls all falsify the third term; a `or`->`and` chain that only refuses when all three faults coincide AND whose only passing test is satisfied by a downstream guard; an inverted skip whose existing assertion is identical down both branches; and an f-string swap where only the message's second line was ever matched. `cmru/tests/test_rollout_operator_pins.py` pins all nine cases by calling the seam directly, and every mutant was applied in place and measured to fail its pins. Detail section has the per-site escape analysis) | `fcfa409e8` |
| KI-244 | FIXED IN THIS BRANCH (filed 2026-12-16: a fixture-shape defect is INVISIBLE to the full-tests gate, because the gate judges a real git checkout while the mutation campaign judges a `git ls-files` copy with no `.git`. `cmru/tools/r2_preflight.py` is now the documented, scripted campaign-shaped pre-flight in `docs/CONTRIBUTING.md` §1 (copies with `project_fixture.copy_project_fixture`, runs the copied suite fail-fast with `-x`, exits 0 only when the control passes), and `tests/test_r2_preflight_canary.py` fails when a real-root test needing Git has no runtime `.git` guard or skip marker; the one unguarded existing real-root Git test (`test_w2_integ.py::test_estate_python_callers_import_only_what_cmru_exports`) gained its `.git` guard. Witnesses: `tests/test_r2_preflight_canary.py::test_every_real_root_git_test_is_guarded_or_skipped`, `::test_unguarded_parents_two_git_test_is_flagged`, `::test_repository_sweep_fails_on_unguarded_module_and_passes_with_guard`, `tests/test_r2_preflight.py`; measured 4 flagged functions. Fix round `6aba4a151`, `21220282e` (code), `a6298ba89`, `2195278d9` (docs/record) and `a91696e56` (witnesses): canary dominance/skipif/spelling holes closed (witnesses `test_guards_must_dominate_on_the_git_absent_or_present_path`, `test_module_root_git_guard_classification`, `test_fixture_helpers_and_non_git_or_tmp_commands`); pre-flight drops `--cli-case-partial`, cleans its default workspace, validates `--workspace`, loads closure from `--repo-root`, checks the interpreter (witnesses `test_main_removes_the_default_workspace_on_pass_and_on_failure`, `test_main_refuses_a_workspace_that_is_a_regular_file`, `test_main_loads_copy_project_fixture_from_the_selected_repo_root`, `test_main_checks_the_interpreter_before_copying`, `test_main_refuses_an_unreadable_workspace`, `test_interpreter_check_names_a_missing_module`); fix round 2 `9004dce4d` closes canary dominance/exit/skipif-polarity holes and accepts legitimate guard spellings (witnesses `test_guards_must_dominate_on_the_git_absent_or_present_path`, `test_module_root_git_guard_classification`, `test_legitimate_git_guards_are_accepted`, `test_recognized_exit_forms_guard_the_git_call`)) | `45c8a5fab`, `8939bbeaa`, `6aba4a151`, `21220282e`, `a6298ba89`, `2195278d9`, `a91696e56`, `9004dce4d` |
| KI-243 | FIXED IN THIS BRANCH (filed 2026-12-15 after the cmru-v8.2.0 R2 campaign produced 8 shards / 8 FAIL / 0 outcomes: the mutation fixture omitted the two exact rollout-hook source files. `ROOT_CMRU_ARTIFACTS` now carries them; the positive copied-suite guard runs with `HOOK_ROLLOUT_SOURCE_ROOT` unset; the negative control omits one file and asserts the hook's setup refusal; and the fixture-closure scan parses the hook so a new source dependency is caught before R2. The copied-tree guards skip only when `.git` is absent, because that fixture cannot rebuild itself. The 8-shard R2 rerun remains campaign-level confirmation. Fixture/tooling only; no product source change or release is needed) | `f4b2203c2`, `34dee1b2b`, `177361a29`, `c75e4bd8b`, `2eec8a570` |
| KI-239 | CLOSED/FIXED at `da1bbca49` (operator decision: option (b)). Current-main cleanup now fast-forwards only when local `main` is strictly behind; ahead or diverged local `main` is refused before any Git mutation with exact counts and remedies, and the unreachable rebase conflict cleanup is removed. Remote `assay-r0-r1` PASS is bound to `da1bbca49d8637caf31561de47c3e312e704564a` with R1 100.0% and empty missing line/branch lists. | `3dc5f5d5c`, `da1bbca49` |
| KI-238 | FIXED IN THIS BRANCH (filed and fixed 2026-12-10 after the 8.1.0 release refused for a SHARED-checkout reason: `assert_local_main_not_ahead` refused whenever `refs/heads/main` was ahead of `origin/main`, but that ref is one object-store-wide ref any concurrent session advances, and the release never reads it — its worktree is reset to a fetched `origin/main` and `--ahead-check-ref` was the only escape. Ahead is now an advisory `MainDivergence` report that names the ahead files when they touch a released project's paths, and the check is fail-open; `--ahead-check-ref` is kept unchanged) | — |
| KI-229 | FIXED IN THIS BRANCH (filed 2026-12-04, operator decision: the age window is per target, `0` = record the digest with no minimum age; own published images opt out explicitly; commit `4ac345491`, tests `7b0111124`/`80708bc27`/`4c77247b3`; cmru lane `r0-r1` PASS bound to `4c77247b3`) | `4ac345491` |
| KI-230 | FIXED IN THIS BRANCH (filed 2026-12-04, an age-window refusal names no way out; the rolling form also refuses the override escape hatch; commit `8ff5ad8fb`, tests `0f95b96e1`; cmru lane `r0-r1` PASS bound to `8ff5ad8fb`, docs `98e3ad839`) | `8ff5ad8fb` |
| KI-232 | FIXED IN THIS BRANCH (filed 2026-12-04: a policy refusal exited 2 `CONFIG_ERROR` although `REFUSED=4` exists — `D-180`: an age-window refusal exits 4 (`33213d1b8`), and one `resolve` now reports every blocker it collected instead of stopping at the first (`03a2ffb40`, witness fixed in `c85cbdbde`); witnesses in `tests/test_versions.py`, docs updated; cmru lane `r0-r1` PASS bound to `bb6ae48e7`) | `33213d1b8`, `03a2ffb40` |
| KI-233 | FIXED in 8.1.0 (2026-12-09). `versions preview` now gives a record-age verdict: a record whose own `resolved_at` is older than `RECORD_MAX_AGE_DAYS` (28 = 2 x the 14-day default window) is reported `STALE` with the exact `cmru versions resolve --config FILE --target ID`, and `preview` exits 4. Judged on the RECORD, not the target's window, so `age_window_days = 0` targets get it too. `--json` carries `recorded_at` / `stale_record` / `refresh_record`. The estate's fourth hand-kept copy (mdt-cockpit's `RECORD_MAX_AGE_DAYS = 28`) can now defer to this | — |
| KI-123 | FIXED IN THIS BRANCH (2026-12-04 operator decision: filter pages against the target template and count only matches, so a 9357-tag repository resolves and the newest-first scan can stop early; commit `bb38ecaeb`, docs `98e3ad839`; cmru lane `r0-r1` PASS bound to `4c77247b3`) | `bb38ecaeb` |
| KI-224 | CLOSED/FIXED (all 30 final-probe candidates dispositioned: 24 KILLED, two equivalence-proven, and four directory-removal cases fixed under KI-225) | `aaa91ea7a`, `1d03467b5` |
| KI-225 | CLOSED/FIXED at `412277871` (recursive transaction mkdir can no longer recreate a removed Git common directory or project root; the final evidence-rollback survivor now has a root-preservation witness and an explicit boundary refusal) | `bc92892b0`, `412277871` |
| KI-220 | CLOSED BY DESIGN (2026-11-27; controller ruling clarified the timeout contract, and the test now checks group disappearance with bounded polling) | branch |
| KI-215 | CLOSED BY DESIGN (prose claims are checked by review; the structural test pins each CMRU Assay lane's mode and absence of `judge.base_source`) | — |
| KI-214 | FIXED IN THIS BRANCH (the campaign test docstring names the repository root `.gitignore` as the source of the output-ignore patterns) | branch |
| KI-213 | OPEN IN PART (2026-11-26: no child elapsed limits; output-growth heartbeat and bounded silence handling; sharding, resume, and merge; per-test control timing and a Run-Gate progress/admission bound remain) | `7b6090bcb`, `b3334b56b` |
| KI-212 | FIXED in 8.1.0 (2026-12-09). The `SUITE_COLLECTION_INPUTS` entries `nyxloom/pyproject.toml` and `nyxloom/src` and their comment are gone; `_nyxloom_wheel_inputs()` lives in `tester-unified/tests/` and cmru never collects it. Closing this also exposed that two guards had no subject left: the manifest drift assertion targeted a path that is no longer in the fixture, and the untracked-state negatives had no positive control; both now name carried paths. Verified by the KI-88 closure scan, not by inspection | — |
| KI-211 | FIXED IN THIS BRANCH (filed 2026-11-25, cmru lane r2 `rgw-r2-20261125T202359-r1002`: the baseline checker refused a merge HEAD because Assay's effective base was the first parent, not the selected release tag; with no sound reason for the refusal, cmru's two R2 tools now pass `delegated=True` to Assay's base resolution because the lane supplies the comparison base itself, so a merge HEAD is judged against the selected tag) | branch |
| KI-210 | FIXED IN THIS BRANCH (filed 2026-11-25, cmru lane r2: the publish-refusal contract test reached api.github.com because only `get_release_by_tag` was stubbed, not the transport; the gate host has no network) | branch |
| KI-209 | FIXED IN THIS BRANCH (filed 2026-11-25, cmru lane r2 `rgw-r2-20261125T202614-r1002`: the mutation fixture carried `libraries/worktree` only, so the copied suite's conftest could not locate `libraries/test-policy/src` and the known-good control exited 4 before a mutant was judged) | branch |
| KI-208 | FIXED IN THIS BRANCH (bundle-build writes Seam-3 per-distribution manifest entries for declared `[[project.installer.wheels]]`; pending merge + gate + review) | this branch |
| KI-207 | OPEN (filed 2026-11-24, KI-141 parts 6+7 review: three stale "first release" / "asynchronous R2" comments) | — |
| KI-206 | BY DESIGN (filed 2026-11-24, the `release-gate` lane needs GitHub auth: local or release transaction only, never a remote-gate lane) | — |
| KI-205 | OPEN (filed 2026-11-24, P-core-06 review follow-ups: watchdog escaped PIDs unprinted, SystemExit(143) swallowed by refusal handlers, test gaps, stale 0.3.0 prose) | — |
| KI-204 | CLOSED/FIXED at `17545cf91` (filed 2026-11-24, tester-unified/build-image.sh by hand: undeclared env and builder assumptions; `c36bc5a6e` implemented the documented inputs, builder selection and fake-boundary tests, and `17545cf91` fixed the refusal ordering found by the post-merge gate) | `c36bc5a6e`, `17545cf91` |
| KI-203 | FIXED IN THIS BRANCH (reports main's project-path advances and promotes a clean merge; conflict and merge failure still refuse) | promotion-20261213 |
| KI-202 | WON'T FIX by operator decision 2026-12-10 (documented as meaningless: the badge names whichever product released last and cannot be cleared — `false` is a no-op, only `true` moves it; prerelease/draft publishing was rejected because the installer's own resolver skips prereleases). The README now says so explicitly. Its installer single-page half is FIXED in this branch | — |
| KI-201 | FIXED IN THIS BRANCH (the publish default comes from the built distribution; release preflight rejects a mismatched explicit glob before dispatch) | this branch |
| KI-200 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-199 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-198 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-197 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-196 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-195 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-194 | FIXED IN THIS BRANCH (P-core-12: image suite moved to `tester-unified/tests`, estate checks to `estate-lint/`, budget tests slimmed to what `lanes --check` does not decide) | P-core-12 |
| KI-193 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-192 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-191 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-190 | OPEN (filed 2026-11-24, Opus design review) | — |
| KI-189 | FIXED IN THIS BRANCH (P-core-06; routing part: `run_process(capture=True)` delegates to `procio.run_capture` with `stdin`; private `_git` folding remains on touch) | P-core-06 |
| KI-188 | FIXED IN THIS BRANCH (P-core-06; one-package procio adoption) | P-core-06 |
| KI-187 | FIXED 2026-11-24 (deterministic synthetic `/proc` observation replaces the load-sensitive pipe-holder permission-skip test; closure evidence = P6b `7d8418727` passed the registered cmru `r0-r1` lane, controller HANDOFF #38, 2026-11-22 16:31Z) | `afd992c6d` |
| KI-186 | FIXED IN THIS BRANCH (P-core-06; re-scoped close condition, `run_process(capture=True)` adopts procio; remaining sites migrate on touch) | P-core-06 |
| KI-185 | OPEN (adopt the [cli-extended line-stream renderer proposal](../libraries/cli-extended/docs/DESIGN-LINE-STREAM-RENDERER.md) through CLI-EXT-35/38/39; CLI-EXT-36/37 deferred, CLI-EXT-40 a rule) | — |
| KI-184 | FIXED 2026-11-18 (every line in one multi-line write is processed at a severity boundary) | `54b9d3b75` |
| KI-183 | PARTIALLY FIXED IN THIS BRANCH (the wheel-builder and probe image rows are per-project and keyed on cmru's own verbs; the broader declared-preflight system and Run-Gate/bootstrap rows remain KI-190) | this branch |
| KI-182 | FIXED 2026-11-18 (the release preflight checks the DinD sidecar image of every project in the scope that has an `--enable-docker` step) | see KI-182 entry |
| KI-181 | FIXED IN THIS BRANCH (Git-derived staging-path ownership, symlink, and tracked-content refusals; code `23ee9e3f6`, follow-up `2a5d66331`) | `23ee9e3f6`, `2a5d66331` |
| KI-180 | FIXED IN THIS BRANCH (P-core-06; procio defers signals across spawn and closes pipes in `finally`) | P-core-06 |
| KI-179 | FIXED IN THIS BRANCH (`cmru abandon` retires an unreachable, untagged candidate despite a changed retry tag, with evidence and a recheck; tagged/reachable/indeterminate candidates stay withheld) | this branch |
| KI-178 | FIXED IN THIS BRANCH (P-core-06; items 3-4 added to the earlier 2026-11-18 bounded-drain/group-reaping implementation) | P-core-06 (items 3-4; earlier `4d9ecf912`, `4b59e8740`, `d21e1921b`) |
| KI-175 | FIXED 2026-11-18 (`dist_dir` must be a strict descendant of `project_root` at parse time and is rechecked before every recursive removal) | `f582481c4` |
| KI-173 | FIXED 2026-11-16 (estate argv failures explain shell-expanded values for typed options and their environment fallback) | `f20d3ae566e60f591638f9bc5e66e9bfd7e38a39` |
| KI-171 | FIXED IN THIS BRANCH for coverage (the skill now covers every registered leaf verb and public parser option; generation from `docs/cli-surface.json` remains open under P-core-15) | this branch; P-core-15 remains open |
| KI-170 | OPEN (bundle validator outcomes pinned; SPEC wording and R2 lane-cost policy remain) | — |
| KI-169 | FIXED 2026-11-16 (bundle/client staging paths are resolved, disjoint descendants of `dist_dir`, and rechecked before cleanup) | `493ecc6a2ba9a885d748de350210ee06a85af66b` |
| KI-168 | FIXED 2026-11-16 (configured wheel-builder and cgroup-probe images are checked before release dispatch) | `953e3668e` |
| KI-167 | FIXED IN THIS BRANCH (case-insensitive protected suffixes, `.env` / `.env.*` prefix matching, expanded exact names, and configurable additive names; code `750fc8f75`, follow-up `2a5d66331`) | `750fc8f75`, `2a5d66331` |
| KI-166 | FIXED (included bundle source symlinks could dereference and ship their targets) | `f2b56b12743f6a764bbadefa8b937c1bd642b32f` |
| KI-165 | FIXED IN THIS BRANCH (items 1 and 6 fixed with tests; items 3, 4 and 5 recorded as documented contracts in SPEC S9.4a/S9.4 and DESIGN-GUIDE; item 2 fixed earlier; no items remain open) | `cmru-ki165-bundle-20270101` |
| KI-164 | FIXED (`bundle-build` removes bundle and wheel staging trees after a successful archive by default) | `d6cd7fb54aff97dfb47fb7a537e0d31b0d7af3e0` |
| KI-163 | FIXED (`bundle-build` derives a non-release version when its configured variable is absent) | `f2b56b12743f6a764bbadefa8b937c1bd642b32f` |
| KI-162 | FIXED (released in cmru 7.3.1; the naf equivalence build on 2026-11-14 was EQUIVALENT, which also closes KI-126) | `f2b56b12743f6a764bbadefa8b937c1bd642b32f` |
| KI-161 | FIXED 2026-11-18 (`cmru versions resolve` and `init` edit only the values and tables they own; comments, blank-line runs and multi-line values stay byte-identical; unsupported shapes are refused with the hand edit named) | `7b3364a7b` (merged into main by `5f862034b`) |
| KI-176 | FIXED 2026-11-18 (every manifest-contradicting target is reported in one run with the exact `package.json` edit; nothing is written) | `7b3364a7b` (merged into main by `5f862034b`) |
| KI-177 | FIXED 2026-11-18 (same mechanism as KI-161; the mdt-cockpit ADVISORY comment shape is a regression test) | `7b3364a7b` (merged into main by `5f862034b`) |
| KI-160 | FIXED IN THIS BRANCH (missing declared evidence degrades to exit 6 while retaining every available log, artifact, and evidence path) | promotion-20261213 |
| KI-159 | FIXED 2026-11-18 (the per-minor KI-79 window is removed; standing release rule, operator decision 2026-11-18) | `0e6e28f8b` |
| KI-141 | OPEN (pointer since 2026-11-24: R2 owed on the latest release at all times, tracked in the T3 ledger via KI-199 and assay B562; no version upper bound after KI-159) | — |
| KI-79 | FIXED 2026-11-18 (`gate-provisional` renamed `release-gate`; no version window; R2 owed asynchronously, recorded by marker, manifest and KI-141) | `0e6e28f8b` |
| KI-158 | FIXED 2026-12-13 (explicit durable drain root; preflight validation before dispatch/workspace creation; dry-run and resume handling; retained-path warning) | `55ab0377e`, `dd62bff05`, `7be38b0b8`, `869d867b4`, `ecc0e35f9`, `2661dfd73`, `561a2f192`; docs `c8c1ef055` |
| KI-157 | FIXED 2026-11-16 (checked-out main worktree is derived and given its owner-scoped remedy) | `4d36980b8d6f3ed7533da2f900b955c06075cb1f` |
| KI-155 | FIXED (2026-11-12; tuple resource evidence) | `152ba5c9a5181b128ebf1364a9d57d2524ce4415` |
| KI-154 | FIXED (2026-11-12; sibling Assay package roots) | `a25c265373e2d010033203ea10dedfb8915aba4c` |
| KI-153 | FIXED (2026-11-12; process-tree fixture schema) | `152ba5c9a5181b128ebf1364a9d57d2524ce4415` |
| KI-152 | CLOSED/FIXED at `527bc158a` (R2 resume now reuses only fingerprint-matched clean survivors; a >40-survivor witness proves later candidates advance and changed or eventful results rerun) | `a8d72a678`, `527bc158a` |
| KI-151 | OPEN (filed; T3 tag bundle authenticity) | — |
| KI-149 | OPEN (filed; stack-image scope and floating-tag checks) | — |
| KI-145 | OPEN (planned; assay Rust R-5) | — |
| KI-142 | FIXED (2026-11-09) | `d4654148c977199cceb2d917fa042e6196678a12` |
| KI-143 | DOCUMENTED (2026-11-09) | `6a27f3e021d6c1eed08d406cade76b1b581ff2f8` |
| KI-144 | FIXED (2026-11-09) | `6a27f3e021d6c1eed08d406cade76b1b581ff2f8` |

---

## Landed

### FIX-01 — Containerized wheel build lost git history in a release worktree — *shipped*
**Status:** landed (code + tests + spec in lockstep). **Root cause of the original
`ciu-v2.0.0`/`cmru-v0.2.0` orphan-tag mystery** (see git history around 2026-07-28/29) —
superseding the earlier "concurrent stale process" theory, which was wrong.
**SPEC:** `S9.3a`.
**Why:** `cmd_wheel_build` (`cmru/src/cmru/handlers.py`), when `CMRU_WHEEL_BUILDER_IMAGE`
is set, bind-mounted only the project's worktree subtree into the builder container. A
release worktree's `.git` is a *file* pointing to an absolute path OUTSIDE that subtree
(`gitdir: <repo_root>/.git/worktrees/<name>`) — reproduced directly:
`git rev-parse --show-toplevel` inside such a container fails with `fatal: not a git
repository ... Stopping at filesystem boundary`. `setuptools_scm` does not error on
this — it silently falls back to `pyproject.toml`'s `fallback_version` (`"2.0.0"` for
ciu, `"0.2.0"` for cmru — exactly the orphan tag versions found earlier), and that wrong,
static version gets baked into the wheel and published as if it were real.
**Fix:** `_wheel_builder_git_mount_args()` additionally bind-mounts the checkout's real
git common directory (`git rev-parse --git-common-dir`, translated to its host path the
same way the existing subtree mount already is) at its own absolute path inside the
container — a no-op for an ordinary non-worktree checkout, where that directory is
already covered by the existing mount. Verified empirically: `git describe --tags`
inside the container went from failing closed-ish (silent `fallback_version`) to
correctly reporting `ciu-v4.9.0-156-gb57a4fc1`.

### FEAT-02 — mdt `load` flow: single-build, digest-verified OCI publish — *shipped*
**Status:** landed (code + tests + spec doc in lockstep). This is a project-owned
MDT release command, not an implicit CMRU OCI profile; see `KI-02`.
**Why:** `RELEASE_IMAGE_FLOW=load` (mdt's default) built the image privately once
(`--load`) to extract the manifest, then built it **again, independently**
(`registry_bake()`, `type=registry`) at push time. Nothing compared the two, so the
manifest committed to `package-manifests-versioned/` documented a different build
than what actually reached GHCR — a silent build-on-push fallback. The correction
is project-owned and establishes the evidence an eventual generic command would need.
**Fix:** `oci_layout_bake()` (`modern-debian-tools-python-debug/scripts/release-bake.sh`)
builds once to a local OCI layout (`type=oci,dest=...`) per bake target.
`extract_manifests()` reads the manifest straight out of that layout via
`regctl image get-file ocidir://<dir>:<tag> <path>` — no daemon load, no second
build. `_push_oci_layouts()` (`build-push.py`) pushes each target's layout directly
via `crane push <dir> <tag>` and asserts the registry-reported digest
(`crane digest`) equals the pre-push local digest (`regctl manifest digest
ocidir://...`); a mismatch fails the release closed instead of publishing silently.
Validated end-to-end against a real local `registry:2` container (not mocked) in
`modern-debian-tools-python-debug/scripts/test_oci_layout_push.py`. The download-level
artifact cache (`stage_tool_artifacts.py`) is unaffected — it already never caches a
`/latest` URL and always re-resolves "latest" live before deciding whether to reuse a
version-pinned download; this change only removes the redundant *second BuildKit
invocation*, it doesn't touch that cache.
**Resolved gap:** `test_oci_layout_push.py` is now wired into mdt's `run-tests` gate
(`cmru.toml`) and runs for real there. `cmru/src/cmru/tester_gate.py`'s
`tester-gate --enable-docker` gives that gate container its own ephemeral, fully
isolated nested Docker daemon (`dind_sidecar()` — a `docker:dind` sidecar,
`--privileged`, polled for readiness via `docker exec <sidecar> docker version`
before use) rather than the HOST's real daemon: the gate container attaches to the
sidecar's network namespace (`--network container:<sidecar>`) and points its Docker
CLI at it (`DOCKER_HOST=tcp://localhost:2375`). Chosen over the simpler host-socket
bind-mount alternative specifically to avoid giving a sandboxed test gate
root-equivalent host access — everything the gate does lives inside the disposable
sidecar and disappears when it stops (`docker stop`, `--rm`). Deliberately opt-in per
project step, not a default: only mdt's `run-tests` step passes it — every other
project's gate is unaffected. `tester-unified`'s image ships
`docker`/`buildx`/`crane`/`regctl`/`jq` (inherited from its
`modern-debian-tools-python-debug-vsc-devcontainer` base image); the sidecar image
(`docker:dind`) supplies `dockerd`/`containerd`/`runc` itself — none of that is in
`tester-unified`'s own image, nor needs to be.

Validated end-to-end, including registry networking (the nested daemon's own bridge
network — `test_oci_layout_push.py`'s `registry:2` fixture is reachable at plain
`<host-address>:<published-port>` from the gate container, no gateway-IP fallback needed,
since it shares netns with the sidecar) and `docker buildx create --driver
docker-container` + `--output type=oci` working inside the nested daemon. Also
rebuilt `tester-unified:local` (a stale local cache — built before crane/regctl
landed in the base image — had neither; `docker build -f tester-unified/Dockerfile
-t tester-unified:local .` from repo root picks up the current base), then ran all
30 mdt gate tests for real, in-container, through the sidecar.

### FEAT-01 — Multi-variant `bundle`/`tarball` publish + variant-selecting installer — *shipped*
**Status:** landed (code + tests + spec in lockstep).
**SPEC:** `S-REL.6`, `S1.6`, `S2` (`[[project.<name>.variants]]`), `S5.3` (latest.json
`variants`), `S6.12` (installer `--variant`), `V22`.
**Why:** an artifact that carries version-locked C-extension wheels can't serve two host
interpreters from one archive (e.g. netcup-api-filter's `py39` vs `py311`). One release tag
now publishes one asset per named variant (`<tag>-<variant>.tar.xz` + `.sha256`, and for
`bundle` a per-variant `manifest.json` + `.minisig`), recorded in `latest.json`. The operator
selects one explicitly at install time (`get.py --variant NAME`) — the webhoster has no
interpreter to auto-detect, so there is no silent default; the choice is remembered for
`update`. Zero declared variants ⇒ the single-asset path is unchanged (a separate keystone,
`publish_versioned_variants`, leaves `publish_versioned` byte-for-byte intact).
**Resolution** is by `(tag, variant)`: `find_artifact(..., variant=, suffix=)` narrows a
multi-variant `dist/` to one file, so the old ">1 match" guard no longer fires spuriously.

---


### FEAT-03 — `cmru versions`: multi-source dependency resolution with an age window — *implemented*
**Status:** the core resolver and estate-wide age-window tracking shipped in `cmru-v5.5.0`. Follow-on coverage—configurable shipped/all dependency discovery, selected Python extras, project-local requirements manifests, rolling OCI digest checks, and the nine-project adoption—is in `main` and listed under `[Unreleased]` in `CHANGES.md`. Rerun the CMRU tester-unified coverage lane on the release candidate before release.
**SPEC:** `S-CLI.6`, `S2.7`, `V29`.

`cmru versions init` derives supported targets from Python, npm, and Go manifests;
`resolve` queries registries and writes resolved records plus Python constraints, npm package
and lock state, Go module state, OCI JSON, and optional strict Jinja2 outputs; `check` is a
read-only fresh comparison. Sources are `.pypi`, `.npm`, `.go`, and `.oci`, with a 14-day default
window, single-source or aligned selection, and exact overrides requiring a reason and (when
newer than cutoff) a future expiry. Shared target state is stored centrally; project declarations
and their effective policy/state are stored in each project's `cmru.toml`. Refresh stays explicit
and is never coupled to build, release, gates, or schedules.

Timestamp evidence is recorded in resolved state. Go proxy `.info` time is VCS commit time and
emits a warning. OCI prefers registry `Last-Modified`, with a warned image-created annotation/config
fallback. Missing timestamp evidence and unavailable registry metadata fail closed. `init` reports
manifest syntax/source forms outside its supported registry subset.

## Known Issues

### KI-224 — batch 2 transaction R2 survivors

**Status:** CLOSED/FIXED. The final all-30 probe measured 24 KILLED, two equivalent, and four
directory-removal survivors. Those four were fixed and regressed under KI-225.
`ddc55befcd6f` is killed by
`test_origin_branch_error_prefers_stdout_when_git_has_no_stderr`. `45f04d579d01` is witnessed
by `test_retention_rollback_preserves_original_artifact_error_after_new_logs_writer`: the
caller receives the original artifact-publication error, while the concurrent logs sentinel
survives under either flag value. The four directory-removal cases fixed under KI-225 are:
`d25580fc963e`, `70c7796b6763`, `c2e3338fe004`, and `01735170cf8a`.

Two equivalence proofs remain:

- `9dd13b6f41a9` relaxes the early absence-record ref-name check. Any invalid string ref still
  fails the later comparison with `read_release_tag_attempts()`, which only returns valid refs;
  valid refs pass both forms. JSON object keys are strings. Return value, exception type/message,
  files and modes are unchanged; the reader emits no caller stderr under `GIT_TRACE=1` and does
  not decode subprocess output.
- `4a724fcc7a5b` changes the parent-descriptor assertion from `and` to `or`. Successful
  `os.open()` calls assign both descriptors before the assertion; a partial-open error exits in
  the preceding handler. Reachable return/yield and exception behavior, files and modes are
  unchanged; no caller stderr or undecodable subprocess output is involved.

The final accounting is 24 KILLED, two equivalence-proven, and four fixed by the root-safety
changes under KI-225 (`aaa91ea7a`, `1d03467b5`). `9dd13b6f41a9` and `4a724fcc7a5b` remain
equivalent only for the specific cases proved above.
The earlier attribution for `14a2f1be5a86` is corrected: its witness is the
`[trailing-dot]` case. `[trailing-slash]` is still rejected by the later component check.

The original batch probe ran all 30 candidates against the two existing test files. The final
probe covered all 30 against those files and `tests/test_transaction_r2_survivors_b2.py`:
24 KILLED, two equivalent, and four resolved by the later product root guards. No product source
was changed by the survivor-test batch itself.

### KI-225 — transaction directory creation can resurrect removed roots

**Status:** CLOSED/FIXED at `412277871`. The four directory-recreation windows and all audited directory-creation sites are fixed. One private helper validates an existing real root with `lstat` and creates missing descendants one level at a time. Retention's root is the resolved caller checkout (`workspace.repo_root`); a missing project directory below it is created as needed, and an in-checkout project symlink is resolved to its target. The 2026-11-28 retention ruling leaves the result-record test's added common-root mkdir in place and replaces the old release-lock assertion that the lock was created under missing parents with missing-root refusal and existing-common-directory behavior. `_release_retention_fixture` is restored to origin/main; its outputs succeed with the now-created project directory. No other existing test changed.

Source windows and effects:

- `d25580fc963e` — **fixed**: after `clear_release_tag_absence()` returns and before the attempt
  sidecar directory creation, removing the Git common directory raises
  `TransactionDirectoryRootError`; the common directory remains absent.
- `70c7796b6763` — **fixed**: removing the Git common directory after the absence-record read raises
  `TransactionDirectoryRootError`; the common directory remains absent.
- `c2e3338fe004` — **fixed**: build-retention copy calls check the resolved caller checkout
  immediately before copying. The witness removes that root just before the logs copy, with the
  source outside it; the named error leaves the root absent.
- `01735170cf8a` — **fixed**: removal of the caller checkout between retained log-parent and
  artifact-parent creation raises `TransactionDirectoryRootError`; the checkout remains absent.
- `e2fcfc263ad8` — **fixed**: release-output rollback now walks empty evidence parents in a
  dedicated helper that refuses explicitly if the walk reaches the project root or the
  filesystem root. The production rollback witness starts with an empty project root, forces
  the evidence-manifest failure, and proves the root survives while the original error is
  re-raised. Applying the harmful `and` → `or` mutation makes that witness fail with
  `TransactionDirectoryRootError` instead, so the candidate is KILLED. A direct boundary
  witness also exercises the defensive refusal on the correct code.

All five KI-225 candidates are dispositioned: the four windows above are fixed and
`e2fcfc263ad8` is KILLED. The release-lock, release-result, build-retention, release-retention,
sidecar, worktree-parent and fd-relative staging directory creation sites are covered by the
same root contract. All retention paths create directories beneath the resolved caller
checkout, including a missing project directory. An in-checkout project symlink continues to
retain to its resolved target.

**Known limit (controller ruling 2026-11-28):** a caller checkout root removed during an already
running `shutil.copytree` or `shutil.move` may be recreated by that library call. Each call now
checks the root immediately beforehand. In real CMRU layouts the sources are under the same
checkout's `.worktrees/`, so removing the checkout removes the source too; a call that starts
after removal fails the root check and creates nothing. The adversarial tests place sources
outside the removed root so the pre-call guard is what stops them.


### KI-226 — batch 3 transaction R2 equivalence proof

**Status:** OPEN; one narrowly equivalent mutation outcome, pending the complete batch 3 probe.

The new `test_noreplace_collision_returns_false_and_preserves_both_records` exercises the
Linux `renameat2` errno channel because `use_errno=True` is the behavior under test; it clears
ctypes' private errno first, checks that an occupied destination remains unchanged and the
staged record stays available. It needs a Linux kernel and filesystem with `renameat2`
(`RENAME_NOREPLACE`). This is a kernel API behavior test, not a timing test.

- `64756fcf5c5a` changes the successful descriptor assertion from `artifact_fd is not None
  and logs_fd is not None` to `or`. Each descriptor is assigned only by a successful
  `os.open()`, which returns a valid integer descriptor; on failure control leaves through
  the preceding exception handlers. The assertion cannot see exactly one missing descriptor
  in reachable execution. Return values, exceptions, files and caller stderr are unchanged;
  there is no subprocess output to decode.

Two candidates first recorded here are NOT equivalent (batch 3 review) and are open:

- `9321dbe65f96` (follow symlinks while checking that the public output name is vacant): a
  dangling link behaves the same, but a looping link (`output-1 -> output-1`) returns `False`
  originally and raises an uncaught `ELOOP` `OSError` when flipped. A looping-link witness is the
  likely kill; none was written or measured.
- `12657b6dd362` (`text=True` to `False` on the captured `git merge-base --is-ancestor`): the
  process runner decodes both captured streams strictly with `text=True`, so undecodable Git
  output (diagnostics or `GIT_TRACE`) raises originally and not when flipped. No witness yet.

### KI-227 — batch 3 abandon-workspace mutations remain open

**Status:** OPEN. Candidates in `transaction.py` source window 3363–3458:
`89a2ee0c767d`, `dc6245529c30`, `1e7f27130c22`, `8ae2f59eea5a`, `4c7aaaa5d6a3`,
`7e3c34b77cab`, `1e61bad9c004`, `febb3a206762`, `f05bd3dda1fd`, and
`fc7293486dc2`.

The local-bare-remote witness teardown was caused by Git's receiver-side automatic maintenance, not
captured-pipe holders. In the process-observation probe, every `run_remote_git` push and lease-delete
reported `abandoned_holders=()` and `warning=None`. `GIT_TRACE` showed local transport explicitly
unsetting `GIT_CONFIG_COUNT` before starting `git-receive-pack`; the receiver therefore did not get
the test's command-scope maintenance overrides. The test environment's `GIT_CONFIG_NOSYSTEM=1`
did reach it, hiding tester-unified's `/etc/gitconfig` `maintenance.autoDetach=false` and
`gc.autoDetach=false`. The receiver then started `git maintenance run --auto --quiet --detach`
after each push/delete (`--no-detach` with system config visible). The guard observed Git zombies
(`state=Z`, PPID 8); their `/proc/<pid>/cmdline` was already empty, while the trace recorded the
exact detached command. Receiver `receive.autogc` was unset, so Git's default enabled it.

The control with bare-repository `receive.autogc=false` reported no descendants and passed its own
guard boundary. **Fixed for tests that use `tests/_git_isolation.py`:** `isolate_git` writes
`receive.autogc=false` into the isolated global config file, which the local receiving side reads
(an entry in `GIT_CONFIG_COUNT` does not reach it). `tests/test_git_isolation_ki227.py` checks that a
push and a lease delete run the receiving side and start no maintenance. Tests that push into a local
bare repository without that helper while system config is hidden still need the setting themselves.
In product use, the same local-process behavior is possible for a local path/file remote when the
caller sets `GIT_CONFIG_NOSYSTEM=1` and the bare remote leaves `receive.autogc` enabled; a network
remote runs receive-side maintenance on the remote host, outside the client process tree. No
product-code defect was identified. The probe evidence is recorded in
`/home/vscode/core-runs/cmru-ki227-report.md`.
`12657b6dd362` (above) is in the same window.

**Open, parked (main controller, 2026-11-28):** the 24 batch-3 mutation ids stay open until the
volker route is available again or a cheaper route exists. A further attempt that day resolved no
id: one probe run over all 24 reported every one as surviving the transaction survivor tests of
that time (run record `/home/vscode/core-runs/cmru-r2-bf3b-r2.jsonl`). Its later, unprobed tests
(one fails on a wrong call signature) are on the local branch `core-cmru-ki227-b3b-wip`. No id has
a proven obstacle, so none is filed as unkillable.

Source window 3467–3590 was not reached in batch 3: no witness or equivalence proof was attempted for
`7a35e32b950c`, `0b184cf5f680`, `e69a3326b517`, `7a4e19814420`, `661d77d8a79d`, `f9a0fdd5dad2`,
`5b47a8c147b2`, `431ccdcefc9e`, `40774a450dc5`, `fc580689f1a5` and `4dc4a4bed151`. They are open.

Batch 3 totals over its 30 candidates: 6 killed (`e2fcfc263ad8` under KI-225 is now the sixth),
1 equivalent (`64756fcf5c5a` in KI-226), and 23 open (`9321dbe65f96` and `12657b6dd362` in
KI-226; 10 listed above for window 3363–3458 and 11 for window 3467–3590). Each kill was
measured in the probe run that followed its witness (`9b5abf12b48e` in the initial probe; the
later `ctypes.set_errno(0)` line of the `a6c9e60614e5` witness was not re-probed); no single
final probe over all 30 was run.

### KI-228 — a failed retained-output deletion can keep artifacts without their logs

**Status:** OPEN; needs a product decision. `delete_retained_build_output` removes the logs record
before the artifact record; if the second removal fails, the artifact record stays and its paired logs
are gone, and the cleanup facts require both. No test may require the lost logs.

> **KI-12 … KI-16 shipped together** in `merge(cmru): KI-12..KI-17 and S15 tool
> dependencies`, with the new S15 tool-dependency feature. SPEC: `S-CLI.5b/5c/5d`,
> `S12.2a`–`S12.2e`, `S2.6`, `S15`. Mutation campaign green (115 candidates, 115
> killed) at 1623 tests and 100% statement and branch coverage; two adversarial
> reviews are recorded in `docs/reviews/`.
>
> **KI-17 shipped 2026-08-19** in a follow-up that also re-aligned KI-16's transaction naming
> to ciu's flat `<prefix>-<YYYYMMDD_HHMMSS>-<feature>` scheme (exact 1:1 branch/directory, no
> nested paths — see the FOLLOW-UP note under KI-16 and SPEC `S-CLI.5b`/`S2.6a`).
>
> Worth reading before filing the next issue here: six defects were found across
> that work and **two were in the issue text rather than the code** — KI-12(b) as
> originally filed made cmru abort on the ordinary just-released state and advise
> `git tag -d` on a real release tag. Its CORRECTION blockquote below is kept in
> place rather than rewritten, because what the entry got wrong is worth more
> than a tidy record.

### KI-03 — S2's single strict configuration contract was not used by `release` — *shipped*
**Status:** resolved as an intentional breaking configuration change. `cli.load_config()` and
the raw step runner invoke `config.load_forge_config()` before mapping any values; all CMRU
verbs therefore use one grammar. A project owns exactly `cmru.toml`; the estate owns exactly
`cmru.orchestration.toml`. Retired central `[projects]`, `github.username`, `[registry]`,
singular `artifact`, `[project.oci]`, delegated strategy/table, old config filenames,
environment-selected config paths, shell sourcing, and aliases are rejected or removed.
Unknown fields and omitted required release/runner fields exit 2. A committed
`[github].token` and inert `[project.publish]`/`[project.resolve]` tables are rejected too.
The checked-in estate and
the standalone empyrion declaration pass `cmru standards`; tests lock failures down.

### KI-04 — S7 delegated-tool configuration is unreachable and has incompatible shapes — *open*
**Status:** S2/S7 now deliberately reject the unimplemented config surface; no release can
claim it performed an optional tool step. This remains a product-design backlog, not a silent
fallback. A future tool must be an explicit release phase with an artifact/digest input,
published output, prerequisite policy, provenance binding, and end-to-end release oracle.

**High-value candidates, in priority order:**

1. **MDT OCI SBOM + vulnerability policy** (`syft` + `grype`) is the clearest near-term value:
   MDT already has a digest-verified local OCI layout, so an SPDX SBOM can be generated from
   the exact layout and attached/published alongside that digest. It is *not* ready to enable
   until we define severity threshold, allowlist expiry, database freshness, scan output
   retention, and whether a transient scanner/database outage blocks a release. Without those,
   a `required = false` scan would only produce security theatre.
2. **TLS-edge bundle minisign** is high value when its public key is distributed as a trusted
   deployment/enrollment input and the installer requires verification. The contract must bind
   the signature to the release manifest hash, name the key rotation path, and require the
   secret signing key at release time. It is not safe to let a missing key/tool silently omit a
   signature.
3. **OCI cosign** is valuable after identity is decided. Keyless signing wants CI OIDC; the
   current local interactive release workflow has no stable OIDC issuer. Key-based signing
   instead needs protected key storage, passphrase handling, verification policy, and registry
   referrer/digest support. Do not add it merely because `cosign` exists.
4. **git-cliff** has low value here: it duplicates the source-first, gated `CHANGES.md` and
   risks two disagreeing histories. **nfpm** has no present consumer; none of the estate ships
   a deb/rpm contract. Do not adopt either now.

**Recommendation:** design the MDT SBOM phase first, but do not implement it in the release
path until its security policy is a concrete reviewed project contract. Then evaluate TLS-edge
minisign as a separate artifact/installer change; do not bundle both into one generic switch.

### KI-05 — S-CLI.4 legacy configuration support remained in the runtime — *shipped*
**Status:** resolved as part of KI-03. CMRU accepts only a current-directory `cmru.toml` or
an explicit `--config` path to `cmru.toml` / `cmru.orchestration.toml`. Every project migrated
from `cmru.build.toml` to `cmru.toml`; there is no alternate parser, sourceable configuration,
environment config override, or compatibility alias in the release path.

### KI-06 — Durable post-tag publication resume — *open; scoped deliberately*
**Status:** the CLI adoption review closes the pre-tag correction gap. If a prepare step or
required gate fails and CMRU retains the release worktree, an operator may fix the candidate,
commit those fixes on its release branch, and rerun `cmru release --resume <worktree>`. Resume
refuses a dirty candidate; after the fixes are committed, prepare and the required gate run
again against that branch tip. The resulting candidate commit is the one CMRU tags, builds,
publishes, and promotes. The worktree remains the forensic location for logs and generated
provenance; fixes should not be copied into the caller checkout and silently left out.

**Still open:** this does not resume after a tag or publication phase has begun. There is no
durable phase record or remote reconciliation protocol for post-tag retry; do not infer that
`--resume` will republish an existing tag or artifact.

**Why this matters for MDT:** its `prepare` phase can spend substantial time downloading/staging
tools and producing exact OCI layouts before it extracts and commits manifest provenance. A
retry that simply repeats prepare is safe but expensive. A real resume could reuse that work
only after proving that the retained layout digest, prepared source commit, build arguments,
tool downloads, and target list still match the pending publication.

**What a safe implementation requires:** a durable per-project phase record outside the source
tree (`prepared`, `gated`, `promoted`, `tagged`, `built`, `published`, `validated`), exact
source and artifact/digest identities, remote tag/release/registry reconciliation, and explicit
invalidation when an operator edits the worktree. Tagged GitHub assets need idempotent
existence/checksum checks; OCI pushes need local-versus-registry digest checks; a pruned local
layout must force a rebuild rather than invent success. A parent failure/revert also means a
resume has to prove the prepared commit can be promoted again, not merely replay a push.

**Incompatibilities/complexity:** generic source preparation, wheel assets, GitHub uploads,
bundle manifests, and no-tag OCI flows do not share one meaningful “done” bit. Preserving
private image layouts consumes disk and crosses retention/cleanup policy; reusing a worktree
after debugging invalidates previous gate evidence. A simplistic `--resume` would therefore
be more dangerous than a fresh release.

**Recommendation:** retain the current pre-tag correction flow and add a separately designed
`resume-publish` state machine only when MDT’s elapsed prepare time justifies it. Start with
MDT’s OCI layout/digest contract; do not promise a universal resume mechanism first.

### KI-07 — Runner log location conflicted with S3.4 — *shipped*
**Status:** resolved. Every runner step writes a line-flushed project-local
`<project>/logs/cmru/<step>.log`, overwriting by default and inserting `\n---\n` with
`--log-append`. In a transaction that path is inside the retained worktree, so a failed
release or build is self-contained for debugging. A successful release moves it project-side
before the worktree is removed, unless `--discard-logs-on-release` is given (an earlier version
of this entry named a nonexistent `--retain-logs-on-release`; corrected by CLI-D5). A successful normal
`cmru build` instead copies it into its commit-addressed local output record before removing its
worktree; a failed build retains the worktree and prints the exact path. The root wrapper also
creates/overwrites the full `cmru.release.log`; `--show-run-details` restores raw console flow
without duplicating that transcript.

### KI-08 — S4 overstates what the `cmru publish` verb implements — *shipped*
**Status:** SPEC S4 now matches the intentional implementation. `cmru publish` fail-fast
checks the publication credential and runs the declared project `push` step. It does not
guess artifact paths or invent a host operation. CMRU's explicit wheel/tarball command
library implements the GitHub Release + checksum convention; another project-owned publisher
must provide equivalent consumer-verifiable evidence itself.

### KI-09 — S3.2's runner-config example did not match the implemented grammar — *shipped*
**Status:** SPEC S3.2 now documents only the validated grammar: `bake_set_prefix`,
`bake_set_vars`, `no_cache_env`, and argv-valued `env_command`. There is no shell-string
environment loader and no alias for the removed names. `quiet` is mandatory on every step.

### KI-10 — publish retained build output by ID — *shipped*

**Decision:** the operator may publish the exact bytes produced by `cmru build`.
`cmru publish PROJECT --build-output ID` selects the retained build record,
revalidates its manifest and complete artifact inventory, then runs the project's
declared `push` step with protected `CMRU_BUILD_OUTPUT_ROOT`,
`CMRU_BUILD_OUTPUT_ID`, and source identity environment. It does not rebuild.
Built-in wheel and tarball handlers select files from the retained inventory;
a custom publisher must read from `CMRU_BUILD_OUTPUT_ROOT` and must not rebuild
from the caller checkout. The user supplies publication credentials as usual.

This publishes retained artifact bytes without promoting a source branch. The
built-in wheel and tarball handlers require the versioned GitHub Release and
its Git tag to exist already; for a versioned artifact the tag must resolve to
the record's exact source commit. They also require the project's existing
`<prefix>-latest` release and tag, then update its release assets without
deleting or recreating the tag. The command creates no Git refs or GitHub
Release records. `cmru release` remains the source-first tag/build/publish/
promote workflow. A custom publisher must consume the retained record and must
not create or move Git refs or promote a source branch. `release --from-candidate`
and durable post-tag retry remain separate, unimplemented workflows;
`--build-output` does not claim their source promotion or recovery semantics.

Built-in handlers copy selected inventoried files to a temporary publish area
before generating checksum sidecars or `latest.json`; the immutable retained
record remains valid and can be published again. Dry-run validates local
evidence but does not query remote release or tag availability.

The build record must refuse publication if any inventoried path is unsafe,
missing, changed, has a different size/digest, or if the record contains an
unexpected file. It must also refuse publication when `source_tree_changes` is
non-empty; projects should ignore expected untracked build outputs so they are
not mistaken for source edits. Ignore rules do not hide modifications to tracked
files. `--dry-run` validates the selected record, shows its exact
source and artifact digests, and displays the declared push commands without
requiring credentials or executing them. `cmru cleanup --delete-build-output`
continues to remove a retained record explicitly.

**Files:** `src/cmru/transaction.py`, `src/cmru/handlers.py`,
`src/cmru/release.py`, `src/cmru/cli.py`, `src/cmru/runner.py`, tests,
`README.md`, `docs/SPEC.md`, `docs/RELEASE-TRANSACTIONS.md`,
`docs/DESIGN-GUIDE.md`, and `docs/CONSUMERS.md`.

### KI-11 — project commands can invoke a different CMRU than the transaction engine — *shipped*

**Evidence:** an estate checkout can run a source-tree CMRU engine, including
inside its isolated release/build worktree. Portable project contracts often
use an argv beginning `cmru tester-gate`; ambient `PATH` could resolve an older
installed wheel. In the 2026-08-12 incident the source engine was
`3.0.1.dev4+g128a3da5` while `<home>/.local/bin/cmru` was `2.0.1` and did
not expose the current `cmru version` verb.

**Resolution:** before running project commands, CMRU creates a launcher bound
to the exact Python executable and installed/source module root that started
the current transaction. It prepends the launcher directory to project `PATH`,
sets protected `CMRU_BIN`, and reapplies both after project environment setup
and `env_command`. The launcher is resolved and its `version` output compared
to the active runtime identity. Missing or mismatched identity fails before the
project command starts; CMRU does not fall back to ambient `PATH`. The same
binding is used by direct `cmru run-step`.

This keeps portable project contracts independent of the CMRU source checkout
while making nested CMRU calls part of the transaction's runtime boundary.
Behavioral tests cover an ambient fake executable and attempts by step
configuration to replace the protected binding.

### KI-02 — CMRU OCI repack is disabled pending production equivalence — *fail-closed*
**Status:** guarded; do not enable for production releases.
**SPEC:** `S14`.
**Symptom:** the prototype used shared `<temp-path>` and `<temp-path>` paths, blurred
OCI layout-directory and archive/build-context semantics, and its push branch could
fall back to a second bake rather than proving that the validated repacked artifact
was the object published.
**Guard:** direct CMRU command-library `--repack` invocations fail with exit 2 before
authentication, Docker execution, or scratch mutation. `[project.oci]` was removed because
it did not drive execution. Normal explicit OCI build and push commands are unaffected.
**Enablement gate:** unique scratch lifecycle; explicit OCI tar/layout handling;
governed builder resources and concurrency; structural plus runtime validation; final
registry digest verification; and ideally a single-build flow. See `S14` for the
current command-library boundary.
**Related:** `FEAT-02` validates the single-build + digest-verification mechanism
(`type=oci` layout build → `crane push` the layout directly → `crane digest`/`regctl
manifest digest` equality check) end-to-end against a real registry, for MDT's
project-owned script. The same mechanism is a candidate building block for an eventual
evidence-complete CMRU command; it is not itself that closure.

### KI-01 — GHCR package visibility cannot be set via API (platform limitation) — *worked around*
**Status:** worked around (cmru no longer fails the release); full automation is upstream-blocked.
**SPEC:** `S4.7` (amended MUST → best-effort).
**Symptom:** `cmru release` for an OCI project (mdt, pwmcp) pushed the image fine but then aborted with
`[ERROR] set GHCR package visibility … HTTP 404`, failing the whole release after a successful push.
**Root cause (verified 2026-06-21):** GitHub exposes **no REST or GraphQL API** to change a container
package's visibility. `PATCH …/users/<owner>/packages/container/<name>` **and** `…/user/packages/
container/<name>` both return `404` — the route does not exist (not a permission mask). Classic PATs have
**no `admin:packages`** scope (only `read:`/`write:`/`delete:packages`); **fine-grained PATs cannot use
the Packages API at all** ([github/roadmap#558](https://github.com/github/roadmap/issues/558)). So **no
token of any kind** can do this programmatically.
**Fix shipped:** `cmru/src/cmru/ghcr.py` now raises a typed `PackageVisibilityApiUnsupported`;
`mirror_package_visibility` catches it and logs a **non-fatal `[WARN]`** with the one-time UI remediation,
then returns the current visibility. A successful image push no longer fails the release on visibility.
**Operator action (one-time per package):** *Your packages → `<pkg>` → Package settings → Danger Zone →
Change visibility → Public*. Visibility **persists across all future pushes**, so it is never repeated.
**Re-check upstream:** if fine-grained PATs gain Packages API support (roadmap#558), or GitHub adds a
visibility endpoint, restore fully-automatic sync and re-tighten `S4.7` to MUST.

---

### KI-12 — the release plan depends on UNPUSHED local tags, and a tag on the snapshot commit silently disables a project — *shipped*
**Reported by:** assay's wave-3 release, 2026-08-18. **Priority: high** — the only one of
KI-12…KI-16 that produces a *wrong answer* rather than a confusing message.

**What happened.** `./cmru.release.sh --project assay` reported `Release plan: no changed
projects detected; nothing to release` and listed `assay` under `Unchanged, skipping:` —
immediately after ~3,000 lines landed under `assay/`. Cause: a hand-made annotated tag
`assay-v2.1.0` existed **only in the local repository, never pushed**, and pointed at the
snapshot commit itself. `version._latest_tag_for_prefix()` runs `git tag --list "<prefix>*"`
and takes the highest semver; `detect_changed_projects()` then calls `_git_log(repo_root,
last_tag, *paths)`, gets an empty list because the tag *is* HEAD, and `continue`s.

**Two distinct defects.**

1. **The plan is not a function of the pushed repository state.** `git tag --list` returns
   local-only refs. The baseline that decided this release existed on exactly one machine, so
   another operator running the identical command on the identical commit would have computed a
   different plan. For a tool whose premise (`S-CLI.5`) is that a release is an isolated
   transaction against the *exact remote snapshot*, reading the baseline from local scratch refs
   contradicts the isolation it just established.
   **Fix:** derive the baseline from `git ls-remote --tags origin`, or keep the local read and
   **refuse** when the selected baseline tag is absent from the remote.

2. **A tag at or ahead of the snapshot is degenerate and must not be silent.** If a project's
   newest tag points at the commit being released, nothing can *ever* be released for that
   project until a new commit lands. That is almost always operator error — a stray local tag,
   or a half-finished previous release — and the current behaviour folds it into a skip list
   indistinguishable from "genuinely unchanged".
   **Fix — detect, warn, abort.** Abort is the right default because continuing produces a
   silently empty release:

   ```
   [ERROR] assay: latest tag assay-v2.1.0 points AT the snapshot commit 52534ef7.
           Nothing can be released for this project until a new commit lands.
           This usually means a tag was created by hand (cmru owns tag creation) or a
           previous release half-completed. Inspect:  git tag --list 'assay-v*'
           If hand-made and unpushed:                git tag -d assay-v2.1.0
           Re-run, or pass --allow-tag-ahead-of-head to skip this project deliberately.
   ```

   > **CORRECTION, 2026-08-18, measured against the first implementation — the
   > two-state rule above is WRONG and must not be built as written.** Driving
   > the implemented functions against real repositories with a real bare origin
   > showed that "tag at or ahead of the snapshot" covers a *benign* state and an
   > anomalous one, and that the benign state is the common one:
   >
   > 1. **baseline tag not pushed** → refuse. Defect (1) above already catches
   >    this correctly, and it is the state the assay incident was actually in.
   > 2. **tag pushed AND equal to the snapshot commit** → **benign.** This is the
   >    normal state after *any* successful release. The rule as written aborts
   >    here, telling the operator a tag "was created by hand" and advising
   >    `git tag -d <tag>` — advice which, followed, **deletes a legitimate
   >    pushed release tag**. It must be an informative skip instead:
   >    `Unchanged, skipping: proj (already released as proj-v1.0.0 at the
   >    snapshot commit; nothing new since)`.
   > 3. **tag pushed AND strictly ahead of the snapshot commit** → genuine
   >    anomaly: a tag exists on a commit absent from the snapshot's history,
   >    i.e. a previous release tagged and pushed but failed before promoting
   >    `main`. Abort here, worded for *that* cause, with `--allow-tag-ahead-of-head`
   >    as the override.
   >
   > `git merge-base --is-ancestor` cannot separate 2 from 3; compare the
   > resolved commit objects. Measurement that settled it: with an unpushed
   > hand-made tag at HEAD, `require_pushed_baseline` alone already refuses with
   > the correct message, so as originally specified the tag-at-head abort
   > contributed **only** the false positive.

   The *root cause* was hand-tagging a cmru-managed project. cmru owns `tag` in its own
   pipeline (`snapshot → gate → tag → build → publish`), so a manual tag is indistinguishable
   from a completed release. Detection is the guard; `SPEC.md` should also state the rule
   plainly: **never hand-tag a cmru-managed project.**

### KI-13 — the "unchanged" path hides the comparison baseline it just used — *shipped*
**Reported by:** assay's wave-3 release, 2026-08-18.

**Status:** cmru prints the baseline tag *only when it finds changes* — the case where you do
not need it — and withholds it when it finds none, the only confusing case:

```
changed:    [INFO] assay: assay-v2.0.0 → assay-v2.1.0 (minor)      ← baseline shown
unchanged:  [INFO] Unchanged, skipping: ciu, cmru, assay, topos…   ← baseline hidden
```

Faced with `Unchanged, skipping: assay` right after committing to `assay/`, an operator cannot
distinguish wrong `paths` globs, a misplaced tag, commits that missed the configured paths, or
a genuinely unchanged project. Diagnosing KI-12 required two git commands the output never
suggested. **Fix:** name the baseline and the reason on the unchanged path, e.g.
`Unchanged, skipping: assay (no commits under assay/ since assay-v2.1.0 @ 52534ef7)`. That one
line makes KI-12 self-diagnosing without any of KI-12's deeper changes.

### KI-14 — `--dry-run` surfaces diagnostics a real run withholds — *shipped*
**Reported by:** assay's wave-3 release, 2026-08-18.

**Status:** `--dry-run` prints `[DRY] Would tag: assay-v2.1.0` plus the full per-project plan;
the real run prints the plan and then goes quiet through the phases until `[INFO] Released: …`.
The principle: **a dry run must not be the only way to learn something about a real run.** Both
should emit the same decision-level diagnostics — plan, baseline, derived version, per-project
reason — differing only in the `[DRY] Would …` prefix and the absence of effects. Anything
worth telling an operator *before* acting is worth telling them *while* acting; otherwise
operators run everything twice, doubling the wall-clock cost of a gated release to obtain
information the tool already had. Fixing KI-13 on both paths satisfies most of this.

### KI-15 — cleanup prints `error:` and `failed to push` on a SUCCESSFUL run — *shipped*
**Reported by:** assay's wave-3 release, 2026-08-18.

**Status:** every observed run — including a **successful dry run that exited 0** — ends with:

```
error: unable to delete 'cmru/release/a38b64658b35': remote ref does not exist
error: failed to push some refs to 'https://github.com/volkb79-2/vbpub.git'
```

Cleanup tries to delete the origin backup branch on paths where it was never pushed (dry run,
and nothing-to-release). Two harms: it made a genuine no-op look like a failure while
diagnosing KI-12, and — worse for a release tool — it trains operators to read `error:` and
`failed to push` as background noise. **Fix:** delete the origin backup only when this
transaction actually pushed it, tracked as transaction state rather than attempted
unconditionally. Any remaining best-effort delete must not print at `error:` level.

### KI-16 — release branch/worktree names are opaque, unsortable, and accumulate — *shipped*
**Reported by:** assay's wave-3 release, 2026-08-18.

**Status:** the transaction name is `cmru/release/<12 hex>` from `uuid.uuid4().hex[:12]`
(`transaction.py:129`), with worktrees `.worktrees/cmru-release-<id>-<suffix>`. Ten retained
release worktrees exist in this checkout right now. Nothing in a name says *when* it ran, *what*
it was releasing, or whether it is safe to remove — so triage means opening each one.

**The constraint any rename must preserve.** The uuid is not decoration: `transaction.py`
calls it the "uuid-scoped name this ONE transaction created and exclusively owns", and cleanup
depends on that exclusivity — a transaction may delete only a ref it certainly created. A
scheme that can collide (two runs in the same second for the same scope) risks one transaction
deleting another's branch. Collision-freedom is non-negotiable.

**On the proposed `cmru-release-<YYYYMMDD_HHMMSS>-<project-with-version>`:** the timestamp and
readability are right and should be adopted. Two parts cannot work as literally stated:

* **The version is not known when the branch is created.** Ordering is: create the worktree and
  branch at the remote snapshot → *then* detect changed projects → *then* derive versions
  (visible in the log: `Preparing worktree (new branch …)` precedes `assay: assay-v2.0.0 →
  assay-v2.1.0`). Naming the branch after the plan would invert the transaction's own ordering.
* **A run is not always one project.** `release` with no `--project` iterates every changed
  project on a single branch (`S-CLI.5a`), so `<project>` has no single value in general;
  `--project assay` is the scoped special case.

**Proposed instead**, preserving the `cmru/release/` namespace (code and refspecs glob on
`branch.startswith("cmru/release/")`) and collision-freedom:

```
cmru/release/<YYYYMMDD-HHMMSS>-<scope>-<uuid8>
  e.g.  cmru/release/20260818-195012-assay-a3ae580d
        cmru/release/20260818-195012-all-7f2c1b04
```

`<scope>` is the `--project` value when scoped, `all` otherwise. Chronologically sortable,
readable at a glance, still exclusively owned; the worktree directory should mirror it.
**Pair it with a retention policy** — `cmru gc`, or a documented sweep — since readability aids
triage but does not stop accumulation. A timestamped name makes "remove retained transactions
older than N days" expressible for the first time.

> **FOLLOW-UP, 2026-08-19 — re-aligned to ciu; the branch was flattened.** The shipped
> scheme above kept the *nested* `cmru/release/` ref namespace, so the branch string and its
> worktree directory (`cmru-release-…`, slashes→dashes) were 1:1 *derivable* but not
> *identical*. ciu's next version adopts flat `<prefix>-<YYYYMMDD_HHMMSS>-<feature>` names with
> exact 1:1 branch/directory naming and no nested paths, and cmru now matches it (SPEC
> `S2.6a`'s sibling, `S-CLI.5b`):
>
> ```
> cmru-release-<YYYYMMDD_HHMMSS>-<scope>
>   e.g.  cmru-release-20260819_143022-assay   (branch string == worktree dir string)
> ```
>
> The shared allocator derives a six-character lower-case base-36 identity from the canonical
> physical worktree path and records it with the transaction context; a same-second/same-scope
> allocation receives a numeric suffix, while a short-identity collision refuses with both
> paths. The date/time separator is **`_`** to match ciu exactly. The nested `cmru/release/` and
> `cmru/build/` prefixes are **still recognised** for discovery/resume/cleanup (predicates
> `_is_release_branch`/`_is_build_branch`), so the ~50 worktrees retained under the old naming
> in this checkout are not stranded. The retention-policy point above is still open.

### KI-17 — a gate step copied from `cmru.toml` cannot be reproduced standalone — *shipped*
**Reported by:** cmru's own KI-12…KI-16 work, 2026-08-19.
**Shipped:** 2026-08-19, alongside the KI-16 ciu-alignment rename (SPEC `S2.6a`). Both fixes
recommended below were taken.

**Fix landed (both (a) and (b)).** `tester-gate` now runs an up-front preflight
(`_missing_orchestration_env`) before any resolver with a side effect — the slice-existence
probe or the container launch — that resolves every required value at `explicit flag > env`
precedence and, if anything is missing, aborts **once, naming every missing variable together**
(a): image, memory, memory/swap, CPU, probe image, plus the nested-Docker image under
`--enable-docker`. The aggregate report and each individual resolver message now name
`cmru.orchestration.toml [env]` (inherited through `cmru release`) as the real source, and say
it is NOT usually the project's own `cmru.toml [env]` (b). The required set is one shared
constant, `REQUIRED_TESTER_ENV`, that `cmru standards` imports for its static config check — so
the runtime preflight and the static validator can never drift. `cgroup_parent` is required as
`CMRU_TESTER_CGROUP_PARENT`, normally bound to `$CGROUP_PARENT_DEV_GATES`; there is no ambient
fallback. The workaround formerly
in `docs/CONTRIBUTING.md §3` now records the fix.

**Original report (kept for the record).** The `argv` entries in a project's `[steps.*]` depend on environment injected by the
**orchestration** layer from `cmru.orchestration.toml`'s `[env]` — `CMRU_TESTER_UNIFIED_IMAGE`,
`CMRU_WHEEL_BUILDER_IMAGE`, `CMRU_TESTER_MEMORY`, `CMRU_TESTER_MEMORY_SWAP`, `CMRU_TESTER_CPUS`,
`CMRU_TESTER_CGROUP_PROBE_IMAGE`. Nothing in the step says so.

Copying a step out of `cmru.toml` and running it by hand — which is exactly what an operator
does when a release goes red — fails **one missing variable at a time**, and each cycle costs a
container spin-up. Measured while running cmru's own mutation campaign: two failed attempts,
each surfacing precisely one more missing variable, before the third ran.

The individual messages are clear (`no test image configured — pass --image explicitly or set
CMRU_TESTER_UNIFIED_IMAGE`) but they are wrong about *where* the value normally comes from: it
is not usually set in the project's `cmru.toml [env]` at all, it is inherited from the estate
document above it. So the message sends the reader to the wrong file.

**Fix, either or both:** (a) validate the full required-environment set up front and report
**every** missing variable at once, rather than failing on the first; (b) name the real source
in the message — *"normally supplied by `cmru.orchestration.toml [env]`; run through `cmru
release`, or export it"*. Documented as a workaround in `docs/CONTRIBUTING.md` §3 meanwhile.

### KI-18 — cmru's own mutation gate diffs `origin/main`, finding zero candidates at release time — *shipped*
**Reported by:** cmru's first self-release attempt after the KI-12…KI-17 batch, 2026-08-19.

**What happened.** `cmru release --project cmru` ran the full gate — tests, 100% coverage, and
the Assay R0 lane all passed — then failed the `run-tests` mutation step with `RuntimeError:
the declared source diff produced no mutation candidates`. Nothing was tagged, built, or
published (fail-closed; the transaction worktree was retained).

**Root cause.** `cmru/cmru.toml`'s mutation step ran `tools/mutation_campaign.py --base
origin/main --require-candidates`. A release is an isolated transaction that **snapshots
`origin/main`** (`S-CLI.5`) and requires the change to already be pushed there, so inside the
transaction `git diff origin/main HEAD` contains only the generated `CHANGES.md` — **zero
`src/cmru` candidates** — and `--require-candidates` correctly refuses an empty sample. The
`--base origin/main` value only ever makes sense for a *pre-push CI* run (where `origin/main`
is the prior state); it is degenerate for the release gate, which is the one context that must
pass to publish. Latent since the S15/mutation gate landed in the unreleased KI-12…KI-16 batch;
this was simply the first self-release to exercise it. cmru is the only project with a mutation
gate, so the bug is cmru-local.

**Fix.** The base is now the **previous cmru release tag**, resolved at gate time:
`--base $(git describe --tags --abbrev=0 --match 'cmru-v*' 2>/dev/null || echo origin/main)`.
That returns the nearest ancestor release tag (`cmru-v4.0.1` today), so the campaign mutates
every source line changed **since the last release** — exactly the surface a release must
verify — and always finds candidates for a real change. It is future-proof (each release's
`git describe` picks up the newly-created tag as the next baseline) and falls back to
`origin/main` only when no `cmru-v*` tag exists yet (first-ever/bootstrap release). The
tester-gate container already mounts the checkout's real git common dir (`FIX-01`), so the
release tags are visible to `git describe` in-container. Consequence: the release-gate campaign
now covers the whole since-last-release diff, so it runs longer than a single-change campaign.

**Note on the release engine (KI-11, observed here too).** The installed `cmru 4.0.1` could not
even parse the current config (it predates S15's `[[project.tool_dependencies]]`), so this
release had to run through the source engine. The clean resolution is to bootstrap the current
wheel first — `cmru/build-initial-standalone.sh` builds it without a pre-installed cmru — then
`pip install` it so the installed command matches the source before running `cmru.release.sh`.

### KI-19 — the mutation lane's skip path emits no evidence artifact — *FIXED 2026-09-08*
**Status:** FIXED 2026-09-08 (filed 2026-08-22, adversarial review of the
run-gate adoption wave `vbpub@4c6eb2b6..91959b3a`; finding 4 of the
correctness review). The skip path now writes `.assay/mutation-cmru.json`
with `{"status": "skipped", "reason": "no-changed-source", "base": "<ref>"}`
before exiting 0 (the proposed contract, as-is), verified in isolation
(the real lane could not be exercised without exercising the full mutation
campaign, since this same session's other changes touch `src/`).
**Mechanism.** Since KI-18's fix moved into `cmru/run-gate.toml`
`[lanes.mutation]`, the lane short-circuits when the source diff against the
resolved base tag is empty:

```bash
if git diff --quiet "$BASE"..HEAD -- src; then
    echo "mutation: no changed source since $BASE — nothing to mutate, skipping"
    exit 0
fi
```

On that path the lane exits 0 **without writing
`.assay/mutation-cmru.json`** — the file the `--evidence` flag names as this
lane's recorded output. Pre-adoption, the same situation failed loudly via
`--require-candidates` (ugly, but the failure and its reason existed in a
log). The ancestry argument for the skip itself is sound (`git describe
--match 'cmru-v*'` can only return an ancestor, so an empty diff is a true
"nothing to mutate", never a misresolved base) — the gap is purely the
missing record.

**Reproduction.**

```bash
cd cmru && ./run-gate.py mutation      # on any tree with no src/ delta since the last cmru-v* tag
# → "mutation: no changed source since cmru-v4.1.1 — nothing to mutate, skipping"; exit 0
ls .assay/mutation-cmru.json           # → No such file or directory
```

(First reproducible on a tree at/after cmru-v4.1.1 with no subsequent
`src/cmru` change; before that tag the campaign ran.)

**Why it matters.** Any consumer assembling release evidence from the
declared artifact paths (the release transaction's log archive, an auditor,
a future verdict collector) sees the file MISSING exactly when "we checked
and there was nothing to mutate" is the claim being made. Absence is
indistinguishable from "never ran".

**Proposed contract.** The skip path writes a machine-readable skipped
record at the same declared path before exiting 0 — closed vocabulary, e.g.
`{"status": "skipped", "reason": "no-changed-source", "base": "<tag>"}` — so
absence keeps meaning "never ran" and presence always means "ran or
consciously skipped, with the reason recorded". Alternatively verify no
consumer will ever collect these artifacts and document the absence in the
lane comment; the stub is preferred because the file already advertises
itself as evidence via `--evidence`.

**Oracles.**
- Skip-condition run → `.assay/mutation-cmru.json` exists with the closed
  skip shape naming the resolved base.
- Non-skip run → real campaign payload, unchanged shape.
- Controlled wrong implementation: today's bare `exit 0` fails oracle 1.

### KI-20 — `status`/`release`'s "ahead of origin" check reads the shared local `main` ref, with no way to target a different one — *FIXED 2026-09-08*
**Status:** FIXED (filed 2026-08-25, live-hit operating vbpub's own shared
`.git` from the controller session running the ciu-P30/P31/P32 release).
`status`/`release` accept `--ref REF` (default `HEAD`/`main` respectively,
preserving today's exact behavior when omitted): `release` threads it into
`assert_local_main_not_ahead`'s comparison, `status` threads it into
`detect_changed_projects`' changed-since-last-tag preview via a new
`end_ref` parameter on `_git_log`. The release snapshot commit itself was
already `origin/main` unconditionally (`fetch_origin_main`), never the
local `main` ref, so it needed no change.

**Mechanism.** `cmru status --project ciu` / `cmru release --project ciu`
silently compute their diff-since-last-tag and ahead-of-origin refusal
against the repository's **local branch literally named `main`** —
regardless of which worktree or ref the invoking shell is actually sitting
on. Reproduced directly: with `vbpub`'s shared checkout's local `main`
legitimately 2 commits ahead of `origin/main` (an unrelated, unpushed
`fix/assay-stabilization-wave` commit sequence from a concurrent session,
touching nothing under `ciu/`), `cmru release --project ciu` was invoked
from a **separate, freshly created worktree checked out at a detached HEAD
exactly equal to `origin/main`** (no divergence at all in that worktree) —
and still refused: `[ERROR] Local main is 2 commit(s) ahead of origin/main.`
The check consults the shared repo's `refs/heads/main`, not the worktree's
own HEAD, not a caller-specified ref. `status`'s "no changes since last
release" for a project with real, pushed, unreleased commits under its own
path is the same root cause — the local diff-preview path also reads local
`main` rather than `origin/main`.

**Why it matters.** This estate's actual daily shape is many concurrent
sessions sharing one `.git` across dozens of worktrees (`git worktree list`
in vbpub routinely shows 60+ entries). Any one of them can legitimately
advance the shared local `main` branch pointer for work on a completely
different project, without ever intending to affect a `cmru status`/
`release` run for another project that never touched those commits. Today
there is no way to tell cmru "evaluate against this exact ref" — the only
workarounds are waiting for the other session to push, or moving the
shared `main` ref yourself (itself a shared, blast-radius-y operation
affecting every other worktree of the repo, since `refs/heads/main` is one
object-store-wide ref) just to run a release for a project the divergence
never touched. `ciu worktree add`/`ensure` already has the right shape for
this — `--base REF` (`src/ciu/cli.py`, `default="main", metavar="REF"`)
accepts any git-resolvable ref, not only a local branch name — cmru has no
equivalent.

**Proposed contract.** Add an explicit override — e.g. `--ref REF` on both
`status` and `release` — that cmru consults INSTEAD OF `refs/heads/main`
for the ahead-of-origin refusal, the diff-since-last-tag preview, and the
release snapshot commit. Default stays today's local `main` unchanged (no
behavior change for the common single-session case). Accepting the literal
`HEAD` as a value covers "whatever ref this invocation's cwd/worktree
actually has checked out", which a caller running from an isolated worktree
cannot express today.

**Oracles.**
- Shared checkout with local `main` diverged from `origin/main` by a commit
  that does NOT touch the target project's path, `--ref origin/main`
  passed → `status`/`release` proceed against `origin/main`'s tip, no false
  refusal, no false "no changes".
- Same setup, `--ref` omitted → today's refusal/preview behavior unchanged
  (regression guard on the default).
- `--ref` naming something genuinely behind `origin/main` AND touching the
  target project's path → the refusal still fires, now against the
  caller-named target instead of the implicit local `main`.

### KI-21 — `cmru worktrees` crashes on a retained release worktree whose branch has no `/` — *FIXED 2026-09-08*

**Status:** FIXED (filed 2026-08-31, live-hit operating vbpub's own shared `.git` from the
controller session running the ciu+run-gate backlog wave, while recovering a run-gate-project
release from a build-step failure — see KI-22, filed alongside this from the same incident).
New `transaction.workspace_purpose()` recognizes both naming schemes (flat
`cmru-<purpose>-...`, no `/` at all, and legacy nested `cmru/<purpose>/...`)
without index-splitting; an unrecognized legacy-nested branch still extracts
its middle segment (old behavior, preserved), an unrecognized flat branch
falls back to the raw name instead of raising.

**Mechanism.** `cmru worktrees` and `cmru worktrees --json` both crash:

```
Traceback (most recent call last):
  ...
  File "cmru/cli.py", line 1943, in main
    purpose = workspace.branch.split("/", 2)[1]
              ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^
IndexError: list index out of range
```

A retained release worktree's branch is named
`cmru-release-<timestamp>-<project>-<hash>` — zero `/` characters. `split("/", 2)[1]`
unconditionally assumes at least two segments (a `<kind>/<purpose>` shape) and indexes
element `[1]` with no length check. Reproduced directly: a release of `run-gate-project`
failed at the build/publish step (missing `wheel-builder:local` image, unrelated
environment gap, not a cmru defect) and retained its worktree/branch for inspection per
S-CLI.1; `cmru worktrees` on that same checkout crashed instead of listing it.

**Why it matters.** `worktrees` is the documented way to discover what a `--resume` or
`cmru abandon` should target after exactly this kind of failure — the one command an operator reaches for
immediately after a failed release is the one that crashes, forcing a manual
`ls .worktrees/` + branch-name guess instead (which is how the resume in this incident
actually proceeded).

**Proposed fix.** Guard the split: if `branch.split("/", 2)` has fewer than 2 elements,
report the raw branch name as `purpose` (or a fixed placeholder) rather than indexing
blind. Add a regression fixture: a retained worktree whose branch is a bare
`cmru-release-...-<hash>` name (today's actual release-branch shape) must list without
crashing, in both plain and `--json` output.

### KI-22 — a failed publication could revert `origin/main` while leaving a misleading tag — *resolved 2026-09-19*

**Status:** resolved by `1a7b5941` (`cmru: promote release candidates after publication`).
That release-order change moved promotion after tag, build, and publication. A build or
publication failure therefore leaves `origin/main` at its last completed project and retains
the unpromoted candidate branch; it no longer auto-reverts an already-promoted commit while
leaving a tag behind. The release transaction contract and failure-path tests record this
ordering (`docs/RELEASE-TRANSACTIONS.md`; `tests/test_cli_release_revert_outcomes_adversarial.py`).

The original silent-skip scenario is also guarded by S12.2b: a tag strictly ahead of
`origin/main` is refused by default, and the override is explicit. The candidate can be
inspected and resumed under KI-06. Durable retry after tagging/publication has begun remains
open under KI-06; this resolution does not claim that a failed post-tag publication can
always resume automatically.

### KI-23 — a hand-authored pre-release CHANGES.md draft (`## [X.Y.Z] - UNRELEASED`) is silently duplicated, never folded, by `generate_release_changelog` — *FIXED 2026-09-08 (minimal fix a)*

**Status:** FIXED via proposed fix (a) (filed 2026-09-02, from `vbpub`'s own `ciu` project — 6 recurrences found and hand-fixed this session; no consumer repo involved, this is CMRU misbehaving against its own estate sibling). `generate_release_changelog` now raises the same `RuntimeError` class as the existing dated-collision guard when `CHANGES.md` already has a hand-authored `## [<pending-version>] - UNRELEASED` section, refusing the release until it is folded by hand. Fix (b) (auto-splice + rename the heading) remains undone -- deliberately the smaller, existing-precedent-matching fix, per the entry's own recommendation.

**Mechanism.** `generate_release_changelog` (`src/cmru/changelog.py:215-284`) inserts its
freshly-generated `## [<heading>] - <date>` section immediately after the
`<!-- cmru: release history -->` marker (line 273-281), pushing whatever
content was already there — including a hand-authored pre-release draft
section for the SAME upcoming version — further down in the file, unmerged.
The function DOES have a collision guard for this (lines 250-261): if
`heading` (the bare version string, e.g. `"7.11.0"`) is already present in
`existing_versions`, it locates that section and refuses (`RuntimeError`,
"already has a hand-authored section") unless the section already carries
`_GENERATED_MARKER`. But `existing_versions` is populated by `_HEADING_RE`
(line 30):

```python
_HEADING_RE = re.compile(r"^## \[([^\]]+)\] - \d{4}-\d{2}-\d{2}$", re.MULTILINE)
```

— which requires an actual `YYYY-MM-DD` date after the bracket. This
estate's own documented convention (`ciu/CHANGES.md`'s process note,
established 2026-08-25, "every package's own detailed prose must be folded
into the SAME version section... not left under a separate `## [Unreleased]`
header") is for an implementer to draft that section as `## [<version>] -
UNRELEASED`, to be renamed + folded at release time. `_HEADING_RE` never
matches that heading shape at all (`UNRELEASED` is not a date), so the
collision guard never fires, `generate_release_changelog` proceeds
obliviously, and the two sections — CMRU's terse auto-generated digest and
the implementer's rich hand-authored prose (including the release's own
"Adoption / Migration Notes", which the process note requires) — end up as
two adjacent, un-merged `## [<version>]` headers, one dated, one not,
forever, unless a human notices and manually folds them.

**This is not a one-off.** Verified directly in `ciu/CHANGES.md`'s own git
history: it recurred on **six consecutive releases** across two different
work sessions weeks apart — `[Unreleased]` (ciu 7.5.0, 2026-08-26), then
`[7.8.0]`, `[7.9.0]`, `[7.10.0]`, `[7.10.1]`, and `[7.11.0]` (2026-08-31
through 2026-09-02) — despite `ciu/CHANGES.md`'s own process note
explicitly documenting the required manual fold-in step since the very
first recurrence. A "standing operational rule" written into a controller's
own memory after the first two instances (ciu 7.7.0/7.7.1, per
`vbpub/nyxloom-trove` release notes) did not stop it recurring four more
times — the rule requires a human/agent to actively remember and check at
release time, and across enough independent sessions, someone always
forgets. All six were found and hand-folded in this session
(`vbpub@dcf9c818`, `ciu` repo).

**Why CMRU, not the consumer project.** `ciu/CHANGES.md`'s own file
enforces the "fold before release" convention in prose only, because the
folding step happens inside CMRU's own release transaction, on CMRU's own
generated output, using CMRU's own collision-detection code — the consumer
project has no hook into that step at all. A prose reminder in a file CMRU
itself writes into is not a mechanism; the tool that owns the insertion
point is the only place a real fix can live.

**Proposed fix.** Either:
(a) **Minimal, matches existing precedent**: extend the collision-check
regex (or add a second one) to also match `## [<heading>] - UNRELEASED`
(and arguably any non-`_GENERATED_MARKER` section under that exact bracket
heading, regardless of suffix) and raise the SAME "already has a
hand-authored section, CMRU refuses to overwrite it" error `generate_release_changelog`
already raises for the dated-collision case — forcing the releaser to fold
manually before the release can proceed, rather than silently duplicating.
(b) **More complete, matches the estate's actual desired behavior**:
when such a section is found, splice the generated digest directly into it
(insert right after its own header, ahead of the hand-authored prose) and
rewrite the header from `- UNRELEASED` to the real `- <date>`, instead of
creating a sibling section — this is exactly the manual step every
releaser has had to perform six times now.

**Oracles.** A project's `CHANGES.md` containing a `## [<next-version>] -
UNRELEASED` section (with real body content, no `_GENERATED_MARKER`) before
`cmru release` runs: today, `generate_release_changelog` returns `True`
having inserted a NEW `## [<next-version>] - <date>` section, leaving the
`UNRELEASED` section body untouched immediately below it, split into two
un-merged headers under one version number. Fix (a) must instead raise the
existing `RuntimeError` (same message class as the dated-collision case),
refusing the release until the human/agent folds the sections themselves —
verify by asserting the exception and that the file is byte-unchanged after
the raise. Fix (b) must instead produce a single `## [<next-version>] -
<date>` section containing BOTH the generated digest and the hand-authored
prose, and zero remaining `- UNRELEASED` headers anywhere in the file —
verify with a real project fixture carrying such a section, asserting the
post-release file has exactly one header for that version.

### KI-24 — `get.py` needs an `enroll` subcommand (install + authorized key + host-key fingerprint) so ciu can enroll a bare host without a token, a callback or a self-hosted backend

**Status:** FIXED 2026-09-08 on `cmru-ki24-get-py-enroll` (filed 2026-09-03 from
the ciu v8 design session; operator direction of the same day, ciu CIU-93
revision 2, `vbpub/ciu/docs/CIU-HOST-ENROLLMENT-PROPOSAL.md` §4 and oracles
O2/O3/O6).

**Fix.** `templates/get.py.tmpl`: helper section
`# ─── Host enrollment helpers` at L824 — `_parse_authorized_key` (L849,
EXIT_CONFIG on anything that is not `<type> <base64>[ <comment>]`),
`_ak_split_line` (L895, quote-aware options/key split), `_build_key_line`
(L950), `_find_sshd` (L970), `_enroll_check_prerequisites` (L979, root + sshd +
key parse, EXIT_PREREQ naming `openssh-server`), `_enroll_ensure_user` (L1004,
`useradd --create-home --shell /bin/bash` only when absent; docker-group
existence refused with EXIT_PREREQ *before* any user is created),
`_enroll_install_key` (L1061, 0700/0600 + ownership, appended once, EXIT_CONFIG
on same-key-different-options), `_host_key_fingerprints` (L1125, shells out to
`ssh-keygen -lf`), `_host_addresses` (L1148, `hostname -I`, labelled
UNCONFIRMED); `do_enroll` at L1373; parser at L1540; dispatch at L1572. Tests:
`tests/test_installer.py` L1336-2290 (`TestEnrollCLIShape`,
`TestEnrollKeyParsing`, `TestEnrollAuthorizedKeysLine`, `TestEnrollOrdering`,
`TestEnrollInstallStep`, `TestEnrollReport`, `TestEnrollHostProbes`, and
`TestEnrollAgainstRealSystem` at L2097 — the repo's first container-backed
"run the installer for real and assert on real system state" oracle; its fixture
image is built and torn down by the test file itself and the group SKIPS where
docker or `$CGROUP_PARENT_DEV_GATES` is absent, which is the case inside
the gate's own tester-unified container). `src/cmru/getpy.py` needed no change:
the template is placeholder-substituted, not parsed.

**Contract correction (one deviation, measured).** The clause above spells the
restricted line `from="PATTERN",<type> <base64> <comment>`. That form is
REJECTED by OpenSSH: sshd advances past the options field to the first unquoted
whitespace, so a comma-joined line puts the key type inside the options and the
key is never read. Measured on a real sshd in the fixture container — with
`from="*",<key>` the client got `Permission denied (publickey)`; with
`from="*" <key>` the same key authenticated. The installer therefore writes
`from="PATTERN" <type> <base64> <comment>` (whitespace, not comma), and
`_ak_split_line` still RECOGNISES the comma form on read so a pre-existing
malformed entry is seen as a conflict rather than silently duplicated. Any
consumer quoting KI-24's line — ciu CIU-93 / `SPEC.md` S14.7 included — should
be corrected the same way.

**Mechanism.** `templates/get.py.tmpl` renders a transactional installer with
`install|update|status|rollback` subcommands and a `bootstrap|apply|health|
rollback` adapter seam (`ENTRYPOINT`). ciu's remote-host enrollment (v7
`SPEC.md` S14.7, v8 `SPEC-V8.md` S7.2.4) needs the target's admin to run ONE
command on a bare host that (a) installs the project exactly as `install
--scope system` does, (b) creates or confirms a deploy user, (c) appends a
control-generated SSH public key once to that user's `authorized_keys`, and
(d) prints the host's SSH host-key fingerprints so the control host can pin
`known_host` after the operator confirms them. None of that exists in the
template; the previously discussed alternative — a token-authenticated
self-hosted download backend (dstdns D-097) — was withdrawn by the operator
as infrastructure that carried nothing the operator did not have to confirm
anyway.

**Proposed contract** (one new subcommand, available to every project that
renders `get.py`; nothing else in the template changes):

```
get.py [--manifest-pubkey …] enroll --authorized-key 'KEY' --controller FQDN
       [--user USER] [--name NAME] [--from PATTERN] [--docker] [--no-install] [--scope system]
```

In order, fail-fast, idempotent on re-run: (1) prerequisites BEFORE any
network I/O — Linux, root/sudo, an SSH server (`sshd` on `PATH` or
`/usr/sbin/sshd`; absent → `EXIT_PREREQ` naming `openssh-server`), the key
line parses as `<type> <base64>[ <comment>]` with recognized OpenSSH key
types (Ed25519, ECDSA, and RSA; else `EXIT_CONFIG`); the installer never
installs system packages. (2) `install --scope system` verbatim (transaction,
manifest verification, `current` switch); `--no-install` skips it. (3)
`--user` (default `ciu`) created with `useradd --create-home --shell
/bin/bash` when absent, untouched when present; `--docker` adds it to the
`docker` group, refused with `EXIT_PREREQ` when the group is absent. (4)
`~USER/.ssh` 0700 and `authorized_keys` 0600 owned by USER; the key line
(with `from="PATTERN",` prefixed when `--from` was given) appended ONCE — an
identical line is reported not duplicated, a same-key-different-options line
is refused with `EXIT_CONFIG`. (5) Print: the SHA256 fingerprint of every
`/etc/ssh/ssh_host_*_key.pub` (`ssh-keygen -lf`), the addresses from
`hostname -I` labelled unconfirmed, the user, the installed version, and the
exact completion command `ciu host enroll <NAME> --ssh-host <address>
--fingerprint <fingerprint>` (`<NAME>` from `--name`, else a
placeholder). It never generates keys, calls anything back, opens a
listener, edits `sshd_config` or runs the adapter verbs.

**Oracles.** O2: in a fixture container with `openssh-server`, `enroll`
creates the user, appends the key once (a re-run leaves one line and reports
it), sets modes/ownership, and prints a fingerprint equal to `ssh-keygen -lf
/etc/ssh/ssh_host_ed25519_key.pub`. O3: without an SSH server it exits
`EXIT_PREREQ` naming `openssh-server` and performs no network I/O. O6: `cmru
get-py --project ciu` renders a script whose `enroll --help` lists exactly
the flags above, byte-identical to the `ciu/get.py` ciu commits and ships as
a release asset. Controlled wrong implementation: one that appends the key
before the prerequisite checks must fail O3; one that duplicates the line on
re-run must fail O2.

**Cross-references.** ciu CIU-93 (the verb, both lines), `vbpub/ciu/docs/
CIU-HOST-ENROLLMENT-PROPOSAL.md` rev 2 (the full design), dstdns D-097/D-358
(origin). The self-hosted *wheel* download backend D-097 wished for stays a
separate, optional item (ciu proposal §4.10 item 27) — not required here.

### KI-25 — `get.py enroll`'s security-critical container oracles (O2/O3) are structurally invisible to the automated gate — *FIXED 2026-09-08*

**Status:** FIXED (filed 2026-09-08 by KI-24's own adversarial reviewer). A
new bare-host `[lanes.enroll]` runs `TestEnrollAgainstRealSystem` directly
(real docker access, no `/opt/tester-venv/` -- that venv exists only inside
the tester-unified image) and is now part of `[lanes.gate]`'s own
conjunction. Verified live: all 8 O2/O3 tests pass for real against live
docker containers, no leftovers.

KI-24 shipped `enroll` — a subcommand that creates a real Linux user,
writes to `authorized_keys`, and sets file permissions. Its behavioral
proof (`tests/test_installer.py`'s `TestEnrollAgainstRealSystem`, O2/O3)
spins up a real container with `openssh-server` and asserts on real
system state. `./run-gate.py gate`'s `coverage` lane runs in
`tester-unified`, which has no docker socket (confirmed by reading
`run-gate.toml`'s `[environments.tester-unified]` — no socket/mount
declared, same RG-43-class gap already fixed elsewhere in the estate for
other projects) — so those tests SKIP in the one place whose PASS is
actually trusted as "the gate said so." KI-24's own merge evidence is a
manual, independently-reproduced run outside the gate, not gate output —
correct for THAT package's own dispatch (Touch list correctly excluded
`run-gate.toml`), but it means this repo's real, standing gate currently
certifies nothing about the most security-sensitive code it ships.

Proposed fix: a new `run-gate.toml` lane (or an environment variant of the
existing `coverage`/`assay` lane) that runs with real docker access —
mirroring whatever pattern the estate's own RG-43 sweep already
established for other docker-launching orchestrator lanes (`bare-host`,
per that sweep's own resolution — see the memory/decision record for the
2026-09-03 debian-install-v2/RG-43 pass across the estate) rather than
`tester-unified`. Scope: get `TestEnrollAgainstRealSystem`'s O2/O3 classes
actually running and asserted-on inside `./run-gate.py gate`'s own
conjunction, not just locally reproducible by a human/agent with direct
docker access.

### KI-26 — `cmru get-py` cannot render ANY project's `get.py` from an installed `cmru` — only from a source checkout

**Status:** SHIPPED 2026-09-24 (code, installed-wheel acceptance, SPEC, and adopter docs).
The template now lives under `src/cmru/templates/`, renders through
`importlib.resources`, and is included as `cmru/templates/*.tmpl` in the wheel.
`./run-gate.py gate` includes `installed-wheel`, which builds CMRU, installs it
into an isolated venv without system packages, runs the installed `cmru get-py`
from outside the source tree, and compiles the emitted installer.

**Historical status:** open (found 2026-09-08 by ciu-P52's adversarial reviewer while
verifying a related claim; independently confirmed by the controller with
a live check against the actual installed `cmru-5.1.0`).

**Historical mechanism.** `src/cmru/getpy.py:23`:
```python
_TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "templates" / "get.py.tmpl"
```
This assumes a SOURCE-CHECKOUT layout (`cmru/src/cmru/getpy.py` →
`parents[2]` → `cmru/`, where `templates/get.py.tmpl` genuinely sits two
directories up). Once installed as a real wheel, `__file__` resolves to
something like `.../site-packages/cmru/getpy.py`, and `parents[2]` lands
outside the package entirely (verified live: `.venv/lib/python3.14/`, a
directory that trivially has no `templates/` of its own) — `cmru get-py`
fails outright from any installed `cmru`, not just with a stale template,
confirmed by a live traceback during ciu-P52's own work (they had to
render via `PYTHONPATH` pointed at the cmru SOURCE checkout as a
workaround, not `cmru get-py` itself).

**Compounding, independent bug**: even fixing the path would not help —
`pyproject.toml:42`'s `[tool.setuptools.package-data]` is
`cmru = ["templates/*.toml"]`, a glob that matches ONLY `.toml` files.
`templates/get.py.tmpl` is never included in the built wheel at all;
`find` over the installed package's `site-packages/cmru/` confirms zero
`.tmpl` files present.

**Consequence:** `cmru get-py --project <any>` — the estate's own
documented installer-generation path (`docs/CONSUMERS.md`, the same
command ciu-P52's own `[project.installer]` work depends on) — has never
actually worked from a `pip install cmru`; it only ever worked by
coincidence for whoever ran it from inside this monorepo's own `cmru/`
source checkout, where `parents[2]` happens to still resolve correctly
AND the template file is present on disk regardless of what the wheel
ships. This is exactly the kind of "masked default" `vbpub/AGENTS.md`
warns about (§ "Defaults and fallbacks are hazards") — the failure is
invisible in every context anyone has actually exercised the command
from, and only surfaces the first time someone runs it against a real
installed release.

**Fix implemented** (per the finding's own suggestion, mirroring
`src/cmru/scaffold.py:18-26`'s existing pattern for a similar problem):
resolve the template via `importlib.resources` (package-relative, works
identically whether running from source or an installed wheel) instead of
a `parents[N]`-from-`__file__` filesystem walk, AND move/duplicate
`get.py.tmpl` into `src/cmru/templates/` (inside the actual package
directory `importlib.resources` can address) rather than the former
repo-root-relative `cmru/templates/`, AND widen `package-data` to include
`templates/*.tmpl` (widening the glob alone, without also fixing
`_TEMPLATE_PATH`'s resolution logic and the file's location relative to
the package, does nothing — both parts of this bug must be fixed
together).

**Cross-references.** ciu CIU-93/ciu-P52 (`vbpub/ciu/nyxloom-trove/
reports/ciu-P52-REPORT.md`), which worked around this by rendering
`ciu/get.py` from the cmru SOURCE checkout via `PYTHONPATH` rather than
`cmru get-py` itself — a one-time workaround, not a fix, and every OTHER
project relying on `cmru get-py` against an installed `cmru` (not this
monorepo's own dev environment) is equally broken today.

### KI-27 — `cmru tool-deps --refresh` re-vendors a declaring project's pin but never touches that project's OWN `run-gate.toml`, which pins the same artifact a second time

**Status:** FIXED 2026-09-16 by the source-backed internal-consumer migration.
The original live hit re-pinning `cmru`'s own assay dependency 5.1.0 -> 5.2.0
showed that `--refresh` deleted the vendored
`tools/assay/assay-5.1.0.pyz` and rewrote `cmru/cmru.toml`'s declaration,
but `cmru/run-gate.toml` — which independently names the exact same
version three times, in `[lanes.assay].assay_command`, `[lanes.assay.
pins.assay]`, and the mutation lane's inline `--assay-zipapp` argv — kept
pointing at the now-deleted file. cmru's own release gate would have
failed the next time it ran, until fixed by hand in this same session).
This is a recurrence, not a new class of bug: the exact same gap was
hit and hand-fixed during the 5.0.0 -> 5.1.0 re-pin (`fix(cmru): run-
gate.toml's own assay pin was missed by tool-deps --refresh`,
`6121eec9`), but no backlog entry was filed at the time, so nothing
stopped it from recurring identically on the very next refresh.

**Historical mechanism:** `tool_deps.py`'s `--refresh` (S15) rewrote exactly one
thing: the declaring project's own `cmru.toml` tool-dep table (version +
sha256 + vendored file path) and re-vendors the artifact. It has no model
of a SEPARATE consumer of that same declaration — `run-gate.toml`'s own
`pins.assay`/`assay_command`/inline zipapp-path fields are a second,
independent place the exact same fact is spelled out, and `--refresh`
never looks at that file at all.

**Historical consequence:** every `cmru tool-deps --refresh assay` against a project
that ALSO runs its release gate via a pinned assay zipapp in its own
`run-gate.toml` (today: `cmru` itself — `ciu` and `nyxloom` pin a zipapp
in `run-gate.toml` too but do not yet declare a `cmru.toml` tool-dep at
all, so `--refresh` cannot even target them, a related but distinct gap)
silently breaks that project's own gate until someone notices and
hand-fixes `run-gate.toml` to match — exactly the "masked default"
pattern `AGENTS.md` warns about: correct in every case anyone has
actually re-run the gate right after a refresh, wrong the moment they
don't.

**Resolution:** internal vbpub consumers no longer declare an Assay
`assay_command`, `pins.assay`, vendored zipapp, or S15 tool edge. Their
`run-gate.toml` lane omits both fields, and run-gate installs Assay from the
selected worktree, recording the runtime version and source commit in the
verdict. The mutation campaign receives the same source tree directly. The
explicit `--refresh` path remains for external/copy consumers, where it is
still the correct operation. This removes the duplicated internal fact rather
than teaching one update command to rewrite multiple independent copies.

The previously proposed alternatives were either (a) teach `--refresh` to also rewrite a
`[lanes.*.pins.assay]` table + the matching `assay_command`/inline
zipapp-path occurrences in the declaring project's own `run-gate.toml`
when one exists (mirroring what it already does for `cmru.toml`), or (b)
make `run-gate.toml`'s assay pin DERIVE from the `cmru.toml` declaration
at gate-run time instead of duplicating the version/path literally, so
there is only one place to update. (a) is the smaller change; (b) removes
the duplication that makes the drift possible in the first place.

### KI-28 — release cleanup attempted to rebase a dirty caller `main` after `--allow-uncommitted`

**Status:** FIXED 2026-09-14 (code, behavioral tests, SPEC, and operational
guidance landed together).

**Incident:** On 2026-09-13, `./cmru.release.sh --allow-uncommitted` correctly
kept caller edits out of the isolated release snapshot. The child then failed
its required gate. During parent cleanup, the caller `main` still had unstaged
changes, so cleanup printed Git's `cannot rebase: You have unstaged changes`,
followed by the misleading `fatal: no rebase in progress`, and the useful child
failure was accompanied by noise that looked like a second release failure.

**Root cause:** `transaction.sync_local_main` fetched `origin/main` and invoked
`git rebase origin/main` whenever the caller was currently on `main`, without
first checking for tracked, untracked, or ignored changes. It then unconditionally
tried `git rebase --abort` for every non-zero rebase result, even when Git had
refused to start a rebase because the worktree was dirty. The parent also ignored
the boolean result on the plan-refusal and child-failure cleanup paths and
described the success-path false result as a conflict without checking the actual
state.

**Shipped behavior:** The boolean `sync_local_main` API is preserved. After the
fetch, a dirty current `main`—including ignored files and directories—returns
false before either rebase command runs; the dirty files and local `main` ref
remain untouched. A private per-call result records whether a clean rebase
established an actual unmerged conflict, or instead failed for an undetermined
other reason, and all three parent cleanup branches report that captured reason.
`--allow-uncommitted` remains only a release preflight override and never imports
caller dirt into the immutable remote snapshot. Clean current-main rebases, clean
non-current fast-forwards, and diverged non-current-main refusal retain their
prior behavior.

**Evidence:** `cmru/tests/test_release_transaction.py` constructs tracked,
ordinary untracked, and ignored dirt on current `main`, advances `origin/main`,
including by making an ignored local path remotely tracked, proves no rebase or
rebase-abort runs, and proves content/ref preservation. It also proves a failed
pre-rebase hook is reported as an undetermined non-conflict. The parent
child-failure and plan-refusal tests prove false cleanup results are reported
without calling them conflicts. The normative contract is `docs/SPEC.md`
S-CLI.5/S-CLI.5a; operator steps are in `docs/RELEASE-TRANSACTIONS.md` under
Caller-main cleanup.

### KI-29 — Release abandonment needs a first-class, dry-run-safe operation

**Status:** SHIPPED 2026-09-24 (code, safety tests, SPEC, and adopter docs).

`cmru abandon [BRANCH] [--dry-run] [--yes]` now handles retained release transactions
as a separate top-level operation. It selects an exact branch or the complete retained
release set, displays scope/worktree/known remote refs, requires confirmation, and fails
closed on publication, promotion, untagged publication, or unclear metadata/origin state.
Dry-run is read-only. Remote candidate deletion is verified before the local worktree and
transaction sidecars are removed; if deletion fails, local evidence remains. The old
`release --abandon` parser option and its "abandon and then proceed with a new release"
behavior have been removed. `cleanup` docs now name the GitHub Release/assets, matching Git
tags, and GHCR version classes covered by configured remote cleanup policy.

**Historical status:** OPEN 2026-09-22.

The former release surface hid a whole cleanup operation behind
`release --abandon`; that switch is removed. The shipped top-level
`cmru abandon` verb has this contract:

* With no branch argument, discover the retained release candidates, show the
  exact branch, worktree, transaction/scope, and any remote refs or release
  assets involved, then ask for explicit interactive confirmation. `--yes`
  may pre-confirm that complete candidate set.
* With a branch-name argument, resolve exactly that managed release branch,
  verify its worktree and transaction metadata, and abandon/clean only that
  candidate. Do not infer a different branch from a prefix or silently widen
  the selection.
* The operation fails closed for a promoted/published transaction or for
  ambiguous/stale metadata. Its help and confirmation state what is removed.
  In-worktree logs and artifacts are removed with the candidate checkout;
  `origin/main` is not changed.
* `--dry-run` is a strict no-mutation mode. Candidate discovery, confirmation
  rendering, branch/worktree inspection, and remote-state inspection may run,
  but no abandon, worktree removal, branch deletion, sidecar deletion, or
  remote cleanup may execute. The regression oracle fails if abandonment,
  worktree/ref removal, sidecar deletion, or remote cleanup runs.
* Clarify `cleanup` in help and consumer documentation: it cleans the remote
  release assets on the configured `origin` (for example the origin release,
  tag, and GHCR assets covered by the selected cleanup policy); it is not a
  synonym for abandoning a retained local release transaction or its worktree.
  The docs must say which remote asset classes are actually in scope rather
  than implying that every origin ref is removed.

Evidence is in `tests/test_cli_abandon.py` and the existing shared-worktree
transaction tests. The former covers exact selection, full-set `--yes`
confirmation, publication refusal, and the dry-run mutation oracle. User-facing
surface and normative details are synced in `README.md`, `docs/DESIGN-GUIDE.md`,
`docs/CONSUMERS.md`, `docs/RELEASE-TRANSACTIONS.md`, and `docs/SPEC.md`.

### KI-30 — release leaves the hand-written `## [Unreleased]` section orphaned

**Status:** FIXED 2026-10-05 (program 2026-10 W0-REL); **superseded 2026-10-14 by KI-78:** CMRU folds non-empty `[Unreleased]` notes into every tagged candidate's dated section before the gate and tag. CMRU GitHub Release-body handlers publish that section; `--no-build` and image-only releases keep the notes in the tagged changelog without publishing a GitHub Release body. The original KI-30 refusal is gone. Originally: a tagged release refused while a plain `## [Unreleased]` has a non-empty body (HTML comments and whitespace do not count), in the KI-23 guard's style (`changelog.py::_unreleased_body`). Tests: `tests/test_changelog.py::test_rel10_tagged_release_refuses_a_nonempty_plain_unreleased_section`, `::test_rel10_cleared_unreleased_section_with_a_comment_is_accepted`. Originally OPEN 2026-09-23; filed from assay Wave C P0.

The assay changelog's hand-written `## [Unreleased]` block was left in place
through releases 6.4.0, 6.5.0 and 7.0.0. Its `assay analyze` entry had already
shipped in 6.4.0, while the B101/B102/B093/B079 entries described features
released in 7.0.0. CMRU's changelog generator inserts a generated section after
`<!-- cmru: release history -->` but does not fold the plain `## [Unreleased]`
heading. KI-23 guards the distinct `## [X.Y.Z] - UNRELEASED` form, so that
guard does not detect this recurrence. This is filed as a question for a
separate design decision: should CMRU fold the canonical plain heading, and if
so under what rules? No CMRU implementation change is part of the assay wave.

### KI-31 — transaction child nests a relative project config path twice

**Status:** FIXED 2026-09-25 by `0e96f960` (`fix(cmru): resolve child worktree project configs correctly`).
The child loader now uses project paths already loaded from the execution worktree rather
than remapping them a second time. The regression oracle
`tests/test_workspace_adversarial_review.py::test_load_config_uses_project_paths_already_loaded_from_child`
proves the project config resolves once from the child worktree. The following report is the
historical reproduction against the earlier code.

Exact commands, full stdout/stderr, exit markers and cleanup results for a
fresh reproduction are in
[`assay-WAVE-C-CMRU-probes-2026-09-23.md`](../assay/nyxloom-trove/reports/assay-WAVE-C-CMRU-probes-2026-09-23.md).
The default relative-config route reproduced the doubled child path again.
Passing the central absolute `--config` directly did not correct it. At the time,
the now-removed `release --abandon` flag also continued into a new release attempt
unless it encountered a preflight failure (KI-29 replaced that behavior with the
standalone `cmru abandon` command); the evidence report records the additional
attempts and the exact root-level path needed to clean the last one.

From `<worktree>`, the exact command
`cmru release assay --dry-run` created a transaction snapshot at
`<worktree>/.worktrees/cmru-release-20260923_213534-assay-0uror9`
and the child failed with:

```
ValueError: assay: transaction project config is missing from the isolated worktree: <worktree>/.worktrees/cmru-release-20260923_213534-assay-0uror9/.worktrees/cmru-release-20260923_213534-assay-0uror9/assay/cmru.toml
```

The project path is prefixed by the transaction worktree twice. A second
attempt passing `--config <checkout>/cmru.orchestration.toml` directly
from that worktree also failed with the same doubled-path shape, because the
parent rebuilds the child argv in `_child_release_args`. The prior B101
controller log reports a temporary `CMRU_BIN` wrapper that rewrote the child
`--config` argument to that absolute central path and allowed the v7.0.0 dry
run/release to complete; the wrapper itself is no longer present. The retained
`<temp-path>` records the argv rewrite, but the direct
absolute `--config` retry here did not prove that workaround. Treat the wrapper
as a reported workaround until its exact implementation is recovered and
verified. The failed probe transactions were not promoted and were removed by
targeted CMRU abandonment; no older retained release worktree was touched.

The old reproduction and failed workaround attempts above are retained as
historical evidence; they describe the pre-fix code and do not represent current
behavior.

### KI-32 — controller rollback tag can disagree with its manifest identity — *resolved; obsolete (retired 2026-10-05)*

> `cmru-controller` was retired and deleted on 2026-10-05 (operator decision O5); kept as history only.

**Decision:** keep controller rollback and remove `--to`. Rollback always uses
the first wave's complete release coordinate from the plan: tag, manifest URL,
and SHA-256 digest. A tag-only override could select a different artifact while
keeping the plan's URL and digest. `--generation` remains available to choose a
positive generation number. The canonical grammar and semantic result are in
[`docs/SPEC.md` S-CLI.9](docs/SPEC.md#s-cli9-canonical-cli-grammar-and-semantic-audit).

### KI-33 — bundle config silently accepts unknown keys and coerces values — *resolved*

`cmru.bundle.run_bundle()` now rejects unknown keys at the root and in
`[wheel]`, `[archive]`, and `[copy]`. It checks booleans, strings, and arrays
against their declared TOML types rather than coercing values. Invalid
configuration fails before planning or mutating output. Tests cover unknown
keys, malformed values, and valid omitted defaults. The full contract is in
[`docs/SPEC.md` S9.4a](docs/SPEC.md#s9--reproducibility).

### KI-34 — bundle help overstates determinism for non-xztar formats — *superseded*

The `python -m cmru.bundle` CLI was removed because it had no distinct operator
workflow; `cmru.bundle` remains a library. The public bundle contract states
that the normalized deterministic writer is guaranteed for `xztar`, while the
other accepted archive formats use the platform archive writer. There is no
bundle CLI help surface left to overstate this guarantee.

### KI-35 — retained worktrees of published or ambiguous releases have no supported cleanup path — *open (partly fixed in source by W3-PREP, 2026-10-06)*

**W3-PREP status.** Wanted item 1 is now covered for the origin-only case that remains in practice: `cmru abandon BRANCH` retires an
origin-only `cmru-release-*` branch whose commits are all on `origin/main` (lease delete, sidecars removed, tags and assets untouched);
a branch with other commits is withheld with the exact `git log` and manual delete command (exit 4). Still open: a retained LOCAL
worktree of a published/ambiguous transaction (items 2 and 3), and orphan sidecars with no branch (no command; see the sweep plan
`nyxloom-trove/reports/PROGRAM-2026-10-W3-SWEEP-PLAN.md`). At planning time all 16 remaining origin branches were origin-only.

**Reported by:** an estate worktree cleanup, 2026-09-28 (vbpub `main` at `c57cac82`).

**Observed.** `cmru abandon --dry-run`, run from current source, classified the 24 retained
`cmru-release-*` worktrees in the vbpub checkout at cleanup time as follows:
- 5 abandonable candidates, abandoned in that cleanup: `20260925_131953-ciu`,
  `20260925_133944-cmru`, `20260925_140101-cmru`, `20260925_141239-cmru`,
  `20260925_211129-cmru`;
- 19 withheld, the oldest dating from 2026-09-13.

The withheld reasons (current tally of the 19):
- 9: "original snapshot commit is unavailable; promotion state is ambiguous";
- 5: "release scope metadata is missing, malformed, or ambiguous" (`20260925_130716-ciu`,
  `cmru-release-dirty-sync`);
- 3: "release result metadata records a published project" (for example
  `20260919_170629-…`, which published assay-v6.5.0, and `20260925_203056-assay`, which published
  assay-v7.1.0);
- 1: release progress metadata is missing (`20260917_041022-all-891e9fce`);
- 1: the untagged-publisher rule (`modern-debian-tools-python-debug`).

Eight of the withheld worktrees also hold uncommitted generated package manifests. One more
(`20260917_043157-all-d5847937`) has an empty index (4,644 staged deletions while the files remain
on disk). Several branches still exist on `origin`.

**Why it matters.** KI-29 correctly makes `abandon` fail closed on publication or ambiguity. That
leaves no supported operation for a transaction that *succeeded* (published) yet kept its
worktree, or whose metadata can no longer be proven. So these worktrees only accumulate: an
operator must remove them with raw git, bypassing the sidecar and remote-ref bookkeeping that
`abandon` exists to keep consistent. Together with KI-16, this is why a busy checkout collects
dozens of release worktrees.

**Also observed:** the devcontainer's installed `cmru` (`5.4.2.dev365+ge5e9b95c`) predates
KI-29, so `cmru abandon` is unavailable from the installed CLI. There, only the removed
`release --abandon` exists, and it still starts a fresh release after abandoning. The dry run
above used the source tree. No released cmru (latest `cmru-v5.5.0`) contains `cmru abandon`:
KI-29 is shipped in source only, and `CHANGES.md` `[Unreleased]` does not list it.

**Wanted:**
1. A distinct, dry-run-safe operation for **completed** transactions ("retire"): verify that the
   published tag or release matches the transaction's recorded result, then remove the local
   worktree, local branch, sidecars and the origin candidate ref, never the published tag or
   assets.
2. For **ambiguous** transactions: a report that says exactly which fact is missing and the
   manual command that would resolve it, instead of a bare "withheld". This includes the
empty-index worktree (`20260917_043157-all-d5847937`), where a raw-git removal is the most
hazardous.
3. Decide whether a successful release should remove its own worktree at the end, and if a
   worktree is intentionally kept, why the release keeps it.

### KI-36 — CMRU's resolved secret did not authenticate its Git transport — *fixed in source, pending release*

**Reported:** 2026-10-01, during the `cmru release cmru` bootstrap.

**Observed.** CMRU resolved the root `[github].token` for GitHub API publishing, but its own
fetch, candidate-branch push, tag push, promotion, and cleanup still invoked Git without that
credential. An HTTPS remote therefore fell through to an unrelated interactive Git helper even
when `cmru.secret.toml` was present.

**Wanted.** CMRU-owned Git operations should use the repository-root token only for the exact
configured GitHub HTTPS origin, without putting it in a URL, argv, or persistent config. SSH and
other-host remotes must retain their own authentication; project-local publisher overrides must
not become repository-wide Git credentials.

**Resolution.** CMRU now supplies the resolved repository credential through a temporary askpass
helper, refuses prompts for other hosts, and disables local Git hooks for credential-bearing
calls so the token cannot be inherited by a hook. The first release bootstrap caught invalid
quoting in the generated helper; its test now compiles the generated Python before invoking it.
Behavioral coverage is in `tests/test_git_auth.py`; README, DESIGN-GUIDE, CONSUMERS, and SPEC
document the transport boundary. Included in the pending CMRU release.

### KI-37 — Cleanup could widen beyond the confirmed target list — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh review of the unreleased CMRU changes.

**Observed.** `cmru cleanup` previewed remote assets, asked for confirmation, then repeated the
discovery pass before deletion. An asset appearing or becoming age-eligible while the prompt was
open could be deleted without appearing in the confirmed preview.

**Resolution.** Cleanup now captures an action plan before confirmation and applies those exact
release IDs, package version IDs, tags, build records, and worktree identities. Age selection is
computed once. Build-worktree discard rechecks the previewed branch, commit, and managed identity
before removal. Regression coverage is in `tests/test_cleanup_deep_adversarial.py` and
`tests/test_cli_extended_semantics.py`; the confirmation contract is in README, DESIGN-GUIDE,
CONSUMERS, and SPEC. Included in the pending CMRU release.

### KI-38 — `cmru abandon` could not load external multi-project policy — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh review of the unreleased CMRU changes.

**Observed.** Abandonment reloaded only the config discovered from the current directory. When a
retained transaction's scope came from an external orchestration file, valid projects were
treated as unknown and CMRU refused the otherwise safe abandonment.

**Resolution.** `cmru abandon --config PATH` now validates the recorded scope against the same
external policy, while an empty candidate set returns without loading policy. Coverage is in
`tests/test_cli_abandon.py`, and README, DESIGN-GUIDE, CONSUMERS, and SPEC document the option.
Included in the pending CMRU release.

### KI-39 — CMRU's Assay R1 baseline lagged its latest release — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh review of the unreleased CMRU changes.

**Observed.** R1 used `cmru-v5.4.1` while the latest ancestor release tag was `cmru-v5.5.0`, so
the changed-line gate included already-released source. The test checked only that the pin looked
like a CMRU tag and matched the docs.

**Resolution.** The baseline is now `cmru-v5.5.0`; the config test derives the latest prior tag
from Git and requires the pin to match. DESIGN-GUIDE and SPEC document the current baseline.
Included in the pending CMRU release.

### KI-40 — Cleanup could commit caller edits with generated files — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** After a confirmed `steps.clean`, `cleanup_commit_deletions` staged the entire caller
checkout. An unrelated file edited before confirmation could therefore be included in CMRU's
cleanup commit. The same helper also skipped the clean-step commit when no release tags were
selected, despite the confirmed plan promising generated-file cleanup.

**Resolution.** CMRU snapshots dirty paths immediately before the clean step, stages only new
literal pathspecs, and commits only those paths. Existing dirty paths remain outside the cleanup
commit, and generated paths are committed even when no release tags were selected. Adversarial
coverage and README, DESIGN-GUIDE, CONSUMERS, and SPEC updates accompany the fix. Included in the
pending CMRU release.

### KI-41 — Resuming a retained release could widen to the default project set — *fixed in source, pending release*

**Reported:** 2026-10-01, while resuming the retained `cmru` release candidate.

**Observed.** The failed candidate recorded scope `cmru`, but `cmru worktrees` printed a
targetless `cmru release --resume PATH` command. A targetless release selects the configured
default project set, so that command planned nine projects after unrelated mainline changes.
The first selected project's gate then failed before CMRU could rewrite the transaction scope.

**Resolution.** Resume now reads the exact scope from the candidate's shared sidecar before
project-family selection, uses it when no target is given, and refuses an explicit target that
widens or narrows the saved scope. It rechecks the metadata after acquiring the release lock.
`cmru worktrees` shows the recorded scope and prints a matching command only when the scope is
readable; JSON exposes that scope with `project_scope_state` (`recorded`, `missing`, or
`unreadable`) so automation can make the same decision. Legacy candidates without metadata
require an explicit target. Regression coverage and README, DESIGN-GUIDE, CONSUMERS, and SPEC
updates accompany the fix.

### KI-42 — `tester-gate` combined mutually exclusive Docker CPU controls — *fixed in source, pending release*

**Reported:** 2026-10-01, when the CMRU resume gate launched CIU's required `tester-gate` step.

**Observed.** The generated Docker argv included both `--cpus` and `--cpu-period`. Docker maps
`--cpus` to `NanoCPUs` and rejects a HostConfig that also sets `CpuPeriod`, so the gate exited
125 before starting its test container.

**Resolution.** `tester-gate` now applies the validated CPU ceiling with `--cpus` alone. The
minimum supported value remains `0.00001`; docs explain why CMRU does not send `--cpu-period`.
The argv regression test asserts the accepted command shape. A live tester-gate acceptance
probe is required before the release is considered complete.

**What the live probe must show (BG review, 2026-10-05; the controller runs it in Wave 3).** Run
the real ciu tester-gate step through `cmru run-step` with the candidate's bound launcher, plus
one synthetic gate whose command prints its own limits:
`cmru tester-gate --cwd . -- sh -c 'cat /sys/fs/cgroup/{cpu.max,memory.max,memory.swap.max,pids.max}; cat /proc/1/comm; exit 7'`.
It must show: (1) no exit 125, and cmru's exit code is 7 (the command's own code survives the
events wrapper; the counters are clean); (2) `cpu.max` = `250000 100000` for 2.5 CPUs, and a
`docker inspect` taken while it runs (the container is now named `cmru-tester-<uuid8>`) shows
`NanoCpus=2500000000`, `CpuPeriod=0`, `CpuQuota=0`; (3) `memory.max` = 1 GiB,
`memory.swap.max` = 15 GiB, and the cgroup parent is `dev-gates.slice`; (4) the slice probe really
ran (`FragmentPath` reported, probe image digest-pinned and present locally because of
`--pull=never`); (5) PID 1 is `docker-init`, `pids.max` equals the declared
`CMRU_TESTER_PIDS_LIMIT`, a 200-commit loop leaves 0 zombies, and a command that exhausts a low
pids limit ends exit 3 naming `pids.events max`. Also verify once that `--init` is accepted by
the DinD sidecar with the cgroup-v2 nesting script (`--enable-docker` step).

### KI-43 — Read-only handler validation crashed without `--dry-run` — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** `wheel-validate` and `tarball-validate` correctly omit the mutation-only
`--dry-run` option, but their shared dispatcher read `args.dry_run` unconditionally. Both verbs
raised `AttributeError` before reaching their read-only validation handler.

**Resolution.** The dispatcher now treats an absent `dry_run` field as false. Regression coverage
invokes both registered validation verbs without adding a meaningless dry-run option.

### KI-44 — Plan status crashed because the read-only parser has no `dry_run` field — *obsolete (retired 2026-10-05)*

> `cmru-controller` and its `status --plan` verb were deleted on 2026-10-05 (operator decision O5); kept as history only.

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** `cmru-controller status --plan PATH` is read-only and intentionally has no
`--dry-run`, but `_build_engine` accessed `args.dry_run` directly. The parsed status command
therefore crashed before querying the plan.

**Resolution.** Engine construction now defaults an absent `dry_run` field to false. A parser-level
regression test runs plan status with the actual read-only argument shape.

### KI-45 — Local Git hooks could inherit publisher credentials — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** Release environment setup exports the project publisher credential. Raw local
`git commit`, `git rebase`, and `git revert` processes inherited that environment, and any local
hook they invoked received the same publisher credential.

**Resolution.** CMRU routes hook-capable local Git operations through a helper that removes
`GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, and `CMRU_GIT_AUTH_TOKEN` from the child environment while
preserving other environment values. Credential-bearing remote Git calls continue to disable
hooks. The helper has direct environment regression coverage; README, DESIGN-GUIDE, CONSUMERS,
and SPEC describe the distinction.

### KI-46 — Worktree scope listing depended on path visibility and omitted JSON scope — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** `cmru worktrees` read release scope by statting each inventory path. A Git-reported
worktree outside the current bind-mount namespace could therefore lose its readable scope. JSON
records also omitted scope entirely, leaving automation unable to construct a safe resume.

**Resolution.** Scope lookup now derives the sidecar from the shared Git directory and inventory
branch without touching the listed path. Release JSON rows include `project_scope` and the closed
`project_scope_state` values `recorded`, `missing`, and `unreadable`; non-recorded scopes are null.
Text and JSON tests cover recorded, missing, unreadable, and invisible-path cases. README,
DESIGN-GUIDE, CONSUMERS, and SPEC document the interface.

### KI-47 — Legacy resume guidance omitted the original external config — *fixed in source, pending release*

**Reported:** 2026-10-01, Sol xhigh follow-up review of the unreleased CMRU changes.

**Observed.** When a retained candidate had no scope sidecar, `cmru worktrees` required an
explicit target but did not tell the operator to repeat the external `--config PATH` used for the
original release. The command could consequently load a different policy file.

**Resolution.** Missing-scope guidance now requires candidate inspection, the explicit target,
and the same original external config when one was used. The transaction does not claim to
remember that path. README, DESIGN-GUIDE, CONSUMERS, and SPEC carry the same recovery rule.

### KI-48 — Abandon ancestry probes inherited publisher credentials — *fixed in source, pending release*

**Reported:** 2026-10-03, when the CMRU release gate exercised `cmru abandon` with publisher
credentials present in the inherited process environment.

**Observed.** Four local `git merge-base --is-ancestor` probes used `subprocess.run` directly,
bypassing `run_local_git` and passing `GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, and
`CMRU_GIT_AUTH_TOKEN` to the Git child process.

**Resolution.** All four ancestry probes now use `run_local_git`, preserving their return-code
handling while removing publisher credential variables from the Git environment. The registered
gate exercises the regression; README, DESIGN-GUIDE, CONSUMERS, and SPEC document the behavior.

### KI-49 — `get.py enroll` runs unauthenticated as root: the installer is not verified before it executes, minisign is skipped without a key, and the install is not pinned to the requested release

**Status: moved to ciu CIU-123 (2026-10, cmru program O4, W1-CIU-ENROLL).** `get.py enroll` is ciu-owned code now (`ciu/installer/enroll.py`, inlined by the installer `extensions` mechanism); the full finding, evidence, contract and oracles are preserved in `ciu/KNOWN_ISSUES_TODO_BACKLOG.md` CIU-123. The generic installer's verification/pinning half is cmru's installer-hardening package (GETPY-REDESIGN R1-R4), not this entry.

### KI-50 — `get.py enroll` mutates root-trusted `authorized_keys` through attacker-controllable paths and an unvalidated `--from` pattern

**Status: moved to ciu CIU-122 (2026-10, cmru program O4, W1-CIU-ENROLL).** The code moved to `ciu/installer/enroll.py`; the full finding, evidence, contract and oracles are preserved in `ciu/KNOWN_ISSUES_TODO_BACKLOG.md` CIU-122.

### KI-51 — Adopt cli-extended (unified adoption, order 2 of 8) — *SHIPPED in cmru-v6.1.0*

**Filed:** 2026-10-05 by the cli-extended unified-adoption program (W10).
**Resolved:** 2026-10-07 in the released `cmru-v6.1.0`. The tagged project
declares `cli-extended>=0.3.0` as a real wheel dependency, removes the
vendored library, and documents verified offline installation and installer
ordering. The current cockpit reports `cmru 6.1.0`; the prior “planned” label
and unchecked implementation list were stale.

**Acceptance evidence:** the release tag contains the dependency floor and
the adoption/release notes; the installed command reports 6.1.0. The shared
library's follow-up floor/surface fixes are tracked separately (for example,
KI-61 was resolved by cli-extended 0.3.0). No open CMRU worktree is needed to
complete KI-51.

### KI-52 — `cmru tester-gate` starts tester-unified without `--init`: the gate command becomes PID 1, never reaps orphans, and git's detached auto-maintenance fills the container's `pids.max` with zombies until every fork fails — *shipped in cmru-v6.0.0 (a, a', c', b); Assay's independent hermetic Git defense shipped as B147 in assay-v8.0.0; severity was critical (silent false kills)*

**Status:** fixed in source 2026-10-05 by program 2026-10 package W0-TESTER (filed 2026-10-05, investigated on the host with `host-escape`, read-only).

**Resolution (W0-TESTER).**
- (a) `--init` on the gate workload and on the privileged DinD sidecar (`tester_gate.build_docker_command`, `_dind_start_argv`); `tests/test_w0_tester_hardening.py::test_every_container_cmru_starts_has_the_declared_argv_policy` drives a real `main()` against a recording fake `docker` and asserts the argv of every container it starts.
- (a') `CMRU_TESTER_PIDS_LIMIT` is a required `REQUIRED_TESTER_ENV` member passed as `--pids-limit` (positive integer, no default; the 19,117 ceiling was systemd's DefaultTasksMax, not a declared limit). Declared as `4096` in `cmru.orchestration.toml`, both templates and both samples.
- (c') the gate command runs inside an in-container wrapper that, after the command exits, copies the container's own `pids.events` and `memory.events` into `.cmru/tester-gate-events-<uuid>.txt` on the mounted worktree (`--rm` deletes the cgroup, so nothing outside could read it afterwards). cmru reads and removes it: a missing/incomplete file, a non-zero `pids.events max`, or a non-zero `memory.events oom_kill` is an infrastructure failure (exit 3, naming the counter) even when the command exited 0; otherwise the command's own exit status is preserved.
- (b) `tester-unified/Dockerfile` sets `maintenance.autoDetach false` and `gc.autoDetach false` system-wide (asserted at build time; README documents it). Assay's hermetic Git environment sets `GIT_CONFIG_NOSYSTEM=1`, so Assay also disables maintenance in its own environment; that independent defense shipped as B147 in assay-v8.0.0.
- The image build and the `docker run` behaviour were NOT exercised live in W0-TESTER (no docker builds, no real containers); the KI-42 live probe below covers (a)/(a').

**Observed (2026-10-05, host-wide 19,109 zombies):**
- 19,108 zombies had one parent: PID 1414479, `python3 ./run-gate.py --base main assay-r2`, which is PID 1 of container `pedantic_antonelli` (`tester-unified:local`, cgroup `dev.slice/dev-gates.slice/docker-df361f8a….scope`). 19,057 of them are `git`, 42 `sleep`, 9 `docker`.
- The container matches `cmru tester-gate`'s argv exactly: `--rm`, worktree bind-mounted at `/worktree`, a relative `--workdir`, `--memory 1g`, `--cpus 2.5`, `CGROUP_PARENT_*` env, the command as the image CMD. `docker inspect` shows `HostConfig.Init = <nil>`.
- Zombies accrued from 02:40:55Z to 03:11:18Z (~10/s). At 03:11Z the container's `pids.current` reached **19,115 of `pids.max` 19,117** and zombie growth stopped — because nothing could fork any more. `docker exec pedantic_antonelli sh -c true` then failed with `OCI runtime exec failed: … procReady not received`.
- **Consequence (filed separately as assay B145):** the operator discarded the campaign's Assay state and progress and invalidated all post-03:11Z candidate outcomes and its final verdict. None of those results are used as evidence here.

**Root cause (reproduced):**
1. `src/cmru/tester_gate.py:150` `_docker_run_argv` builds `docker run --cgroup-parent=… --rm --mount … <image> <command>` with no `--init` (the tester-gate call at `:577`; the dind sidecar at `:472` and the probes at `:233`/`:297` are separate). The image has no init in its ENTRYPOINT, so the gate command is PID 1, and an ordinary program as PID 1 never `wait()`s for orphans it did not spawn.
2. git 2.55 (the image's git) runs auto-maintenance **detached** after `commit`/`merge`/`fetch`: the foreground git spawns `git maintenance run --auto --detach`, which daemonizes and is orphaned to PID 1. Reproduced in a disposable no-init `tester-unified:local` container: 20 `git commit`s → **20 new zombies**; with `-c maintenance.autoDetach=false -c gc.autoDetach=false` → 0; with `-c maintenance.auto=false` → 0. A test suite or mutation campaign that makes thousands of commits in scratch repos therefore leaks one zombie per commit.
3. The same mechanism caused dstdns's 2026-10-04 incident (755 zombies, mostly git, under a `sleep infinity` runner PID 1; dstdns D-670 "TEST-RUNNER-INIT"). That one was a dstdns runner without `init: true`; this one is cmru's own launcher. run-gate's own container launches already pass `--init` (`run-gate.py:5873`, `:9856`).

**Fix:**
- (a) `_docker_run_argv` (or the tester-gate call site) always passes `--init`; pin it with a test that asserts `--init` is in the argv of every container cmru starts for a command it does not control. Decide explicitly for the dind sidecar (its entrypoint runs `dockerd`; `--init` is harmless there and reaps dind's own orphans).
- (b) Defence in depth in the image: `tester-unified/Dockerfile` sets `git config --system maintenance.autoDetach false` and `git config --system gc.autoDetach false` (verified to stop the leak). This also stops background maintenance from mutating a test or snapshot repository mid-run, which is a determinism win on its own. Document it in `tester-unified/README.md`.
- (c) `cmru tester-gate` checks the container's `pids.events` `max` counter after the command: non-zero means at least one fork was refused at the pid limit, and the step must fail as an infrastructure error (never pass), naming the counter. (This is the generic guard; B145 is assay's own.)

**Oracles:** the tester-gate argv contains `--init` (a controlled wrong implementation without it fails); in a scratch tester-gate run whose command makes 200 `git commit`s in a temp repo and then exits, the container ends with zero zombies (`ps -eo stat` inside, before exit); with (b) and no `--init`, the same run also leaves zero; a command that exhausts a low `--pids-limit` makes the step fail infrastructure-red via `pids.events`.

**Immediate operator action (completed 2026-10-05):** the operator confirmed the campaign container is gone and no zombies remain, discarded its Assay state and progress, and invalidated all post-03:11Z candidate outcomes and the final verdict. None of that campaign's post-event results are evidence.

**Related:** assay B145 (false kills under fork exhaustion), run-gate RG-84 (refuse to run as an unreaping PID 1), dstdns D-670 TEST-RUNNER-INIT.

### KI-53 — `cmru wheel-build` mounts only `cwd.parent` and forwards no build env: a project nested two levels deep (`libraries/cli-extended`) cannot resolve its git version in the wheel-builder, and `SOURCE_DATE_EPOCH` / `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_<DIST>` never reach the container — *shipped in cmru-v6.0.0, severity: high (blocks a release after the tag is pushed)*

**Status:** fixed (2026-10-05, branch `cmru-ki53-nested-wheel`).

**Observed (2026-10-05):** `cmru release cli-extended --set-version 0.2.0` (transaction `cmru-release-20261005_084103-cli-extended-bmluh2`) tagged and pushed `cli-extended-v0.2.0`, then failed in `cmru.handlers wheel-build`: setuptools-scm could not detect a version. Nothing was published; the tag was already pushed.

**Defect (a) — mount root.** `cmd_wheel_build` bind-mounted only `cwd.parent` (plus the git common dir). cli-extended is the estate's first wheel project nested two levels deep (`libraries/cli-extended`, `[tool.setuptools_scm] root = "../.."`). For every top-level project `cwd.parent` is the worktree root; here the linked worktree's root and its `.git` gitfile were outside the mount, so git discovery failed inside `wheel-builder:local`. Mounting the worktree root makes `git describe` resolve `cli-extended-v0.2.0` there (controller-verified).

**Defect (b) — environment not forwarded.** `resolve_versions_from_git` exports `SOURCE_DATE_EPOCH` and `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_<DIST>` into cmru's own environment for reproducible timestamps and the exact tag version. Since the build moved into the `wheel-builder` container, the `docker run` passed no `-e`, so neither reached the build (a regression from the retired local build path, which inherited the environment).

**Fix:**
- `handlers._wheel_builder_mount_root(cwd)`: the git top-level (`discover_git_root`) when it contains `cwd.parent`, else `cwd.parent` (copied one-project repo where top-level is `cwd` itself, or no top-level). Mounted at its host bind source; passed as `mount_root` to `_wheel_builder_git_mount_args`. `-w cwd.parent` and the positional source are unchanged, so top-level projects get an identical command.
- `handlers._wheel_builder_env_args()`: name-only `-e NAME` for `SOURCE_DATE_EPOCH` and every `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_*` present, sorted (the bare `SETUPTOOLS_SCM_PRETEND_VERSION` is deliberately NOT forwarded: cmru exports only the `_FOR_<DIST>` form and a bare value would apply to every project); nothing for absent names, never `NAME=value` on argv.
- Audit: no other cmru container launch uses the `cwd.parent` mount (`docker buildx bake` image builds, `docker login`, `tester_gate` docker runs).

**Oracles:** `tests/test_builtin_handlers.py::test_wheel_build_nested_project_mounts_the_worktree_root` (real linked worktree, `libraries/pkg`: mount is the worktree root, none of only `libraries`), `..._top_level_project_argv_is_unchanged`, `..._copied_one_project_repo_mounts_the_parent`, `..._forwards_build_env_by_name_only`, `..._forwards_no_env_when_unset`; each fix was reverted by hand and a test failed.

### KI-54 — `release --dry-run` with an internal snapshot handoff escapes as an uncaught `RuntimeError` instead of exit 1, and its test has been red on main since 2026-10-04 — *FIXED 2026-10-05 (program 2026-10 W0-REL, REL-01), severity: major*

**Fixed:** BOTH handoff guards in `_release_or_status` (`cli.py`: "valid only for a new family release launcher" and "cannot span Git families") now `log_error(msg); sys.exit(exit_codes.FAILURE)` instead of raising `RuntimeError`. The review found the sibling guard had the identical defect (its test was also red). Tests: `tests/test_cli_release_snapshot_boundaries.py::test_release_rejects_internal_handoff_on_dry_run` and `::test_release_rejects_an_internal_snapshot_spanning_multiple_git_families`.

**Status (historical):** was open (filed 2026-10-05 by the cli-extended program while gating KI-53; not caused by that program — reproduced identically at main `c0d1f4410`, before the cli-extended merge).

**Observed:** `tests/test_cli_release_snapshot_boundaries.py::test_release_rejects_internal_handoff_on_dry_run` (`:137`) expects `cli.main(["release", "demo", "--dry-run", "--config", "cmru.orchestration.toml"]) == 1` and the message "valid only for a new family release launcher" on stderr. `cli.py` (around `:4581`) raises `RuntimeError("the internal origin/main snapshot handoff is valid only for a new family release launcher")` when `_ACTIVE_RELEASE_PREFLIGHT_SNAPSHOT` is set and `transaction_child or vargs.dry_run or vargs.resume`; the exception propagates out of `cli.main` uncaught, so the test fails. The guard and test arrived with the 2026-10-04 snapshot-boundary work (`071046398`, `fccd44be3`, `0f96d124f`).

**Fix direction:** either convert the refusal to the CLI's failure type (exit 1 with the message on stderr, matching the sibling multi-family refusal at the next guard) or, if escaping is intended for an internal-only path, correct the test; whichever the snapshot-boundary owner intended. Then re-run the `coverage` and `canary` lanes on main.

**Oracle:** the test passes; a controlled wrong implementation that lets the `RuntimeError` escape fails it; the `coverage` lane on main is green.

### KI-55 — The durable candidate backup branch is not re-pushed after a merge-promote (REL-04 follow-up) — *FIXED 2026-11-04 (3e8b4712f), severity: minor*

**FIXED 2026-11-04 (3e8b4712f):** `promote_workspace` calls `push_backup_branch` after each successful merge, before the retry push. Test: `tests/test_release_end_to_end_real_git.py::test_ki55_backup_branch_follows_the_candidate_through_merge_retries` (fails on the old code: the origin branch lacks the merge).

**Observed:** `transaction.promote_workspace` now merges `origin/main` into the candidate when main advanced (`_merge_origin_main_into_candidate`), then pushes `HEAD` to `main`. The origin backup branch `cmru-release-...` (refreshed by `push_backup_branch` before the gate and after each tag commit) still points at the pre-merge tip until the transaction is cleaned up. If promotion then stops (a later retry fails, or the process dies between merge and push), the durable copy on origin lacks the merge commit that exists only in the local retained worktree.

**Fix direction:** call `push_backup_branch` after each successful merge inside the promote loop, before the retry push.

**Oracle:** an end-to-end case where main advances twice and the second promotion attempt fails: the origin candidate branch equals the local worktree tip. Fails on the current code.

### KI-56 — Nothing prevents a publishing step inside the REL-05 tag-rollback window (`build_step = "push"`) — *FIXED 2026-11-04 (3e8b4712f), severity: minor*

**FIXED 2026-11-04 (3e8b4712f):** `config.py` refuses `project.release.build_step = "push"` at load (exit 2, message names the tag-rollback guarantee). Only the `push` step name is refused: it is the one publishing phase cmru defines. Test: `tests/test_cli_config_100_adversarial.py::test_project_document_rejects_invalid_contracts` (new `push` case).

**Observed:** the REL-05 rollback treats the `build_step` phase as non-publishing and deletes the freshly pushed tag when it fails. A project that sets `build_step = "push"` (or whose build step publishes) would have already published when the rollback runs, so the rollback could delete a tag whose artifacts are public. Config validation accepts it today.

**Fix direction:** refuse `build_step = "push"` (and any step the project declares as publishing) at config validation, with a message naming the rollback guarantee.

**Oracle:** a config with `build_step = "push"` is rejected at load; a normal `build` step is accepted.

### KI-57 — No multi-project or nested-project end-to-end case for merge-promote (REL-15 follow-up) — *FIXED 2026-11-04 (3633db417), severity: minor*

`test_ki57_promote_checks_every_released_project_path_including_nested_ones` drives real-git `promote_workspace` with two
projects and a project nested two levels deep (siblings, parent, name-prefix directory allowed; own subtree refused). The
per-project promotion order and checkpointing of a multi-project transaction through the CLI remain unexercised.

**Observed:** `tests/test_release_end_to_end_real_git.py` drives a single project under `demo/`. Merge-promote's project-path check (`project_paths`), the per-project promotion order and the checkpointing are never exercised with two projects in one transaction or a project nested more than one level deep.

**Fix direction:** add an end-to-end case with two projects (one gated while main advances touching only the other project's path) and one nested project.

**Oracle:** the new tests pass; planting the path check as always-true or always-false fails one of them.

### KI-58 — Non-empty `## [Unreleased]` bodies in three estate changelogs will make their next tagged releases fail (KI-30 follow-up, estate) — *FIXED (closed 2026-11-04; released in cmru-v6.2.0, CHANGES `[6.2.0]` "KI-78 stages pending notes ..."; KI-78 superseded the parking requirement), severity: major*

**Observed:** since W0-REL (REL-10 / KI-30) a tagged release is refused while a plain `## [Unreleased]` section has a non-empty body. The candidate had emptied Run-Gate and cgprofile sections, but the removed release notes must still ship with their releases.

**Current disposition:** the sections remain empty for CMRU's preflight. The removed Run-Gate and cgprofile notes are preserved in `run-gate-project/nyxloom-trove/reports/CMRU-KI58-unreleased-notes-carry-forward-2026-10-13.md` and must be placed in the matching versioned release sections before tagging. Do not call this complete until the notes appear in the tagged changelogs and the dry-runs pass.

**KI-78 (same branch) supersedes the parking requirement:** pending entries may stay under `## [Unreleased]` in `CHANGES.md`; CMRU folds them into every tagged candidate's dated section before its gate and tag. A GitHub body handler reads that same tagged section. `--no-build` and image-only releases carry notes in the tagged changelog without a GitHub Release body. The carry-forward below remains valid for notes that were already parked and is still a way to review them as part of the version history.

**KI-75 now makes this a verifiable data move (CMRU branch `cmru-release-fixes-20261013`).** That report is the single source: it is a superset of the older draft `scripts/cgroup-profiler/docs/release-notes-next-draft.md` on the unmerged `cmru-bugs62` (retire the draft once carried; never merge that branch). The downstream edit is deliberately NOT made from CMRU. The exact safe carry-forward, after a CMRU containing KI-75 is released: for each project, in ONE commit on `main`, author the pending version's section (`## [X.Y.Z] - <date>`, `<!-- cmru: generated -->`, `<!-- cmru: source-end=<full SHA of the final project commit, excluding the changelog> -->`) holding the parked entries under their `### Added/Changed/Fixed/Documentation` groups, leave `[Unreleased]` empty, pin `--set-version X.Y.Z`, and run `cmru release <name> --dry-run` from the pushed `main`: the printed body must end with exactly those entries. KI-68's refusal (below) now stops a later project commit from silently dropping them. Run-Gate has a handler publisher, so its GitHub Release body carries the notes; cgroup-profiler's push is an image push (`build-push.py --push`) with no release body, so its notes stay in its changelog (its `CHANGES.md` also has no versioned section yet).

**Oracle:** run `cmru release --dry-run` for each selected project from the pushed integration snapshot and confirm each passes the changelog check and prints a body ending with the carried notes.

### KI-59 — The `file:` resume bump-commit skip matches any subject starting with `chore: bump <prefix> to ` (W0-REL review nit) — *FIXED (closed 2026-11-04; `changelog.py:377` `_is_own_bump_commit`, released in cmru-v6.2.0, CHANGES `[6.2.0]` "KI-68 ... KI-59"), severity: minor*

**Fixed in source:** `changelog._is_own_bump_commit` skips only a commit whose subject equals `chore: bump <prefix> to <pending version>` exactly AND whose diff touches only the declared `file:` version file and the generated changelog outputs; an unlistable commit is not skipped. Covered by `tests/test_changelog_hand_edits.py` (the reviewer's look-alike probe, wrong file, wrong version, other prefix, non-`file:` strategy, unlistable commit).

**Observed:** `changelog._project_commits_after_cursor` ignores cmru's own version-bump commit so a resumed `file:` release re-tags the gated commit. The match is a subject prefix only. The W0-REL reviewer committed a real code change to `demo/core.py` with subject `chore: bump demo-v to 9.9.9 and rewrite core`; `generate_release_changelog` then returned False, so that work was missed by the changelog and by the resume decision.

**Fix direction:** skip only a commit whose subject equals `chore: bump <prefix> to <pending_version>` exactly AND whose diff touches only the declared version file (plus the generated changelog cmru wrote).

**Oracle:** the reviewer's probe (a real change with a look-alike subject) is counted as project work; the existing `file:VERSION` resume e2e case stays green.

### KI-60 — Digest pins of locally present helper images age and have no refresh policy (W0-TESTER review) — *refresh procedure DOCUMENTED 2026-11-04 (option b); the `cmru standards` age warning (option a) remains open, severity: minor*

**Documented 2026-11-04 (fix-cmru-h):** `docs/CONSUMERS.md` ("Refreshing a digest pin (KI-60)", in the gate-environment section) gives the
reproducible procedure: choose the tag under the 14-day rule, pull, read `RepoDigests`, replace the pin with a dated comment, verify with
`cmru standards` and one `tester-gate` run. Option (a), an automatic warning, needs a pin-date record and stays open.

**Observed:** since W0-TESTER the privileged probe and DinD images must be `@sha256:` pinned and are started `--pull=never`, so the pin must name an image already on the host. `cmru.orchestration.toml` (`debian@sha256:d7e1...`) and mdt's `cmru.toml` (`docker@sha256:5efe...`) were pinned on 2026-10-05 from the local `RepoDigests`. Nothing records when, nothing warns when a pin gets old (base-image CVEs), and nothing says how to refresh one; a refresh is also the only moment a pull happens, so it is easy to forget.

**Fix direction:** either (a) `cmru standards` warns when a pinned helper-image digest is older than N days (needs a pin-date record next to the pin, e.g. a `CMRU_TESTER_PIN_DATE_<VAR>` or a `[pins]` table, and the freshness rule's 14-day vetting buffer in the other direction), or (b) a documented refresh procedure in `docs/CONSUMERS.md` (pull the new tag deliberately, read `docker image inspect --format '{{index .RepoDigests 0}}'`, update every estate pin in one change, run the KI-42 probe). (b) is the minimum; (a) is the guard.

**Oracle:** for (a), a project whose recorded pin date is older than the threshold gets a standards warning naming the variable; for (b), the procedure is reproducible by someone who has never done it.

### KI-61 — `cmru skills` lacks `--log-prefix-time-short`: the cli-extended surface check carries a one-message tolerance (W2-PKG5; library defect CLI-EXT-26) — *resolved 2026-10-06 (cli-extended-v0.3.0), severity: minor*

**Resolved 2026-10-06:** cli-extended `cli-extended-v0.3.0` ships CLI-EXT-26. cmru's floor is now `cli-extended>=0.3.0`; the tolerance test `test_surface_check_reports_nothing_beyond_the_known_library_gap` is deleted and `tests/test_cli_spec_inventory.py::test_surface_check_reports_no_findings` requires an empty finding list; finding `adoption-skills-global-option` is `fixed`. (Package CMRU-FLOOR, report `nyxloom-trove/reports/cmru-FLOOR-2026-10-REPORT.md`.)

**Observed:** `cli-extended surface check` (and audit AC-17/AC-18) report `cmru skills: delegated parser does not register inherited global option(s): --log-prefix-time-short`. The cause is cli-extended 0.2.0 `register_skills_verbs`, which builds its child registry without the parent's `global_options` (filed in `libraries/cli-extended/BACKLOG.md` as CLI-EXT-26). The controller ruled (2026-10-06) to accept the gap for cmru 6.0.0 rather than re-implement the skills group with private library helpers. `tests/test_cli_spec_inventory.py::test_surface_check_reports_nothing_beyond_the_known_library_gap` asserts the findings EQUAL exactly that one message, so a library fix makes the test fail and forces this item.

**Fix direction:** when cli-extended ships the CLI-EXT-26 fix, bump the `cli-extended>=` floor in `pyproject.toml` (and `CLI_EXTENDED_REQUIREMENT` / the doctor floor check) to that release, delete the tolerance and the exact-message assertion so the test requires an empty finding list, run `cli-extended surface sync`, and close finding `adoption-skills-global-option` in `docs/cli-review-findings.toml`.

**Oracle:** `cli-extended surface check` and `cli-extended audit --cli cmru` both exit 0 with no tolerance in the test.

### KI-62 — R2 mutation campaign for 6.0.0 postponed by operator decision 2026-10-06 — *historical deferral*

**Observed:** the operator decided to merge and release cmru 6.0.0 with the R2 mutation campaign postponed. The release step (`cmru.toml` `[steps.run-tests]`) therefore runs `./run-gate.py gate-provisional`, which is `tools/run_release_gate.py --postpone-mutation KI-62`: every lane except `mutation` runs as in `gate`, and `.assay/mutation-postponed-cmru.json` (tracking id, timestamp, reason) is retained with the gate evidence next to one WARN line. The 6.0.0 release therefore has NO mutation evidence.

**Disposition:** this records only the 6.0.0 deferral. The current release wave has a separate, explicit provisional gate under KI-79; KI-62 is not a standing instruction to block every later release on R2.

**Historical oracle:** the exact 6.0.0 release source has no mutation evidence. No retroactive rerun is planned.

**2026-10-13:** the `--postpone-mutation` option remained available with a WARN and retained marker; the 2026-10-13 candidate used the full gate. **2026-10-17:** the option now accepts only a tracking id bound to one release version (`KI-79` → CMRU 6.2.0; `FIRST-RELEASE-R2` for a first release); `KI-62` itself is no longer accepted. The 2026-10-14 release wave's separate deferral is recorded in KI-79.

### KI-63 — release-gate secret-overlay inventory aborted on a foreign-owned unreadable directory (blocked the 6.0.0 release gate) — *superseded by KI-74; retained as incident history*

**Observed:** `cmru release cmru --set-version 6.0.0` failed in `gate-provisional` with `cmru-release-gate: cannot inventory CMRU secret overlays: [Errno 13] Permission denied: '<checkout>/nyxloom/mattermost/vol-postgres-data'`. `_secret_overlay_paths` in `tools/run_release_gate.py` walks the whole mount root and its `onerror` raised on any error; that directory is the live production Postgres data dir (`drwx------`, uid 70).

**Fix:** CMRU derives the tester UID from the final `USER` in the shipped `tester-unified/Dockerfile`, rather than comparing directory ownership with the host CMRU process. A `PermissionError` is skipped with a one-line stderr WARN only when the directory's mode proves that UID cannot traverse it; possible group/other traversal remains an error because a mutation lane may add supplementary groups. A vanished path is skipped only after an `lstat` confirms it is absent. Other errors, ambiguous ownership, and unreadable paths the tester may traverse fail closed.

**Oracle (historical; the inventory and these tests were removed with KI-74):** `tests/test_release_gate.py::test_overlay_inventory_*`, and `_secret_overlay_paths` on the real `<checkout>` returns and WARNs for `vol-postgres-data`.

### KI-65 — release-gate secret masker walks nested sibling worktrees and can fail restore during a concurrent change (related: KI-63, run-gate RG-86) — *superseded by KI-74; retained as incident history*

**Observed:** `tools/run_release_gate.py` pruned `.worktrees/` while inventorying a main checkout. Run-Gate then mounted the whole main path, so publisher secrets in nested sibling worktrees remained visible inside the tester. A concurrent sibling-worktree removal during a long gate could also make restoration fail after all lanes passed (seen 2026-10-07 in a review run). KI-63 already had to teach the walk to tolerate foreign-owned and vanished paths; main-checkout mounting is the exposure, while traversing outside a selected linked worktree is the restoration hazard.

**Historical expected behavior (superseded):** CMRU's registered release gate required a linked Git worktree and refused a main checkout before masking or lane launch. Inventory and masking were scoped to that selected tree, with identity-bound restoration. KI-74 replaces this behavior with an exact-HEAD sidecar and no caller-tree mount.

**Historical oracle:** the prior tests covered main-checkout refusal, nested secrets, and safe restoration across worktree replacement. KI-74 now tests caller-tree exclusion and the live canary.

**Disposition:** the in-place masking approach is no longer used. KI-74 replaces inventory and restoration with an attached exact-HEAD sidecar that is the only checkout mounted into tester lanes.

### KI-66 — `installed_wheel_smoke` cleanup removes only what its own build created (regression test missing) — *fixed 2026-10-07 (`cmru-post6`), severity: minor*

**Observed:** `_build_wheel` in `tools/installed_wheel_smoke.py` runs an in-tree `pip wheel` that leaves `<name>.egg-info/` and `build/` in the source directory; the cleanup (commit 5f6d855ba) must delete only those it created, never a pre-existing `build/`. No test pinned that, so a cleanup that deleted a pre-existing `build/` would have passed the gate.

**Expected:** a pre-existing `build/` (and its contents) survives both a failing and a succeeding build; the egg-info and a `build/` the build itself created are removed in both cases. Limit: a file the build adds INSIDE a pre-existing `build/` is not removed (the unit of ownership is the directory).

**Oracle:** `tests/test_packaging_cli_extended.py::test_wheel_build_cleanup_keeps_a_preexisting_build_dir_and_removes_its_own_egg_info` and `::test_wheel_build_cleanup_removes_the_build_dir_and_egg_info_it_created` (both parametrised over a raising and a succeeding build via a monkeypatched `_run`). Planted mutation (cleanup ignoring `preexisting`) fails the first.

### KI-67 — bound launcher puts `cmru/src` first on `sys.path`, so a stale `cmru/src/cmru.egg-info` shadows the installed metadata and the refusal hides the cause — *FIXED 2026-11-04 (3e8b4712f) for the launcher sys.path ordering (message part fixed 2026-10-07 `cmru-post6`); the out-of-tree `wheel-build` / lane-ignores-egg-info ask of the second instance remains open, severity: minor*

**FIXED 2026-11-04 (3e8b4712f):** `_bound_launcher_program` appends an import root that carries a `*.egg-info` instead of prepending it, so installed metadata wins the identity lookup (a genuinely different copy is still refused). Tests: `tests/test_cmru1_bugfixes.py::test_ki67_*` (planted prepend control resolves the stale metadata). Still open: the second-instance ask (`wheel-build` building out of tree or cleaning its own `build/` and `*.egg-info`; lanes ignoring package metadata in the judged tree).

**Observed:** `_create_bound_cmru_launcher` (`src/cmru/cli.py`) prepends the source root to `sys.path`. A stale, git-ignored `cmru/src/cmru.egg-info` (a September dev build reporting 5.3.2.dev36) then shadowed the installed 6.0.0 metadata, and the identity check refused every project command ("expected 'cmru 6.0.0', got 'cmru 5.3.2.dev36...'"). Failing closed is right, but nothing in the message pointed at the cause.

**Fixed:** the refusal now appends `cmru metadata resolved from <path>` (the interpreter's `importlib.metadata.distribution('cmru')._path`, probed with the launcher's own `sys.path` prefix) and a hint that a stale egg-info next to the source shadows the installed metadata.

**Remaining ask:** make the launcher append rather than prepend the source root, or ignore `*.egg-info` under it, so the stale file cannot win at all (not done: changing import order of the bound launcher is not trivially safe without a full gate against an editable and a non-editable install).

**Oracle:** `tests/test_cli_build_output_semantics.py::test_bound_cmru_launcher_identity_refusal_names_the_shadowing_metadata_location` (planted: hint text removed, fails). For the remaining ask: a launcher run with a stale egg-info under the source root reports the installed version.

**Second instance (2026-10-17, exact-tip review of the 6.2.0 candidate):** an in-place `cmru handler wheel-build --cwd cmru` leaves git-ignored `cmru/cmru.egg-info` and `cmru/build/` in the checkout. The registered `coverage` lane mounts that live worktree, and with pytest's working directory at `cmru/` three tests then read the stale `6.1.1.dev428+gd8d5e9250` metadata in process while subprocesses saw `0.0.0+tester.unified`, so they failed (`test_step_one_reaches_a_working_first_cmru_from_the_artifacts_it_built`, `test_real_executable_obeys_help_version_and_parse_contract`, `test_python_dash_m_handlers_and_cmru_handler_share_one_builder`); they passed once the two directories were moved aside. The same leftover `build/lib` can also carry a module deleted from source into a later in-place wheel (setuptools reuses it); the tester-unified image context now excludes `**/build`, `**/dist` and `**/*.egg-info`, and release transactions build in a fresh worktree, but a bootstrap or manual wheel build from a reused checkout is still exposed. **Ask:** have `wheel-build` build out of tree (or clean its own `build/` and `*.egg-info` first), and have the coverage/gate lanes refuse or ignore ignored package metadata in the judged tree. Report: `nyxloom-trove/reports/cmru-opus-high-review-and-release-wave-inventory-20261017.md` §6.

### KI-68 — REL-02: regenerating a stale generated changelog section silently drops hand edits — *FIXED (closed 2026-11-04; refusal at `changelog.py:607`, released in cmru-v6.2.0, CHANGES `[6.2.0]` "KI-68"), severity: minor (raised in practice by KI-75: curated release notes live in that section)*

**Fixed in source (2026-10-13):** `generate_release_changelog` now compares a stale generated section's body with its own generator's output for the old range (`_dropped_hand_edits`) and refuses with exit 4, listing at most 20 dropped lines, instead of regenerating over them. A current section (cursor at the final project commit) stays byte-identical. Unlike the `cmru-bugs62` version there is NO override flag (`--allow-changelog-regeneration` was not ported: it needs new CLI surface and a silent-drop escape hatch protects nothing); the remedy is to advance `source-end` in the same commit as the edit. Tests: `tests/test_changelog_hand_edits.py`.

**Observed:** when project commits land after a generated section's `source-end`, cmru regenerates the section from commit subjects and discards any hand-written lines in it without a word. run-gate 23.10.0's release lost hand-curated text that two of its tests pin.

**Fixed (docs):** `docs/RELEASE-TRANSACTIONS.md` (REL-02 section) and `docs/CONSUMERS.md` now say: hand-curate a pending generated section only by also advancing its `source-end` in the same final commit, or curate after the release (keeping the markers intact).

**Remaining ask:** when regeneration replaces a section whose body contains non-generated lines (anything not matching the generator's own output for the old range), print a WARN naming the section and the dropped lines, or refuse unless an explicit flag is given.

**Oracle:** a release test with a hand-edited stale generated section asserts the WARN (or refusal) names the dropped line; a current section stays byte-identical with no WARN.

### KI-64 — Scope gate-side secret masking to the selected worktree (CMRU-CREDPASS; RG-NARROW shipped in run-gate 23.10.0) — *superseded by KI-74; retained as design history*

**Observed:** CMRU-CREDPASS (cmru 6.1) stopped copying `cmru.secret.toml` into release worktrees: the parent resolves the credential on the host and hands it to the transaction child over a private inherited pipe, and a child never reads a credential file from its own root. Run-Gate RG-NARROW mounts only a linked lane's judged worktree plus sanitized Git metadata. The masker handles overlays inside the selected linked worktree; it must not inventory shared Git metadata or external sibling checkouts.

**Historical behavior (superseded):** run-gate 23.10.0 shipped RG-NARROW (ephemeral lanes mount only the worktree under test plus sanitized Git metadata; general main-checkout ephemeral lanes require explicit `--allow-main-checkout`). CMRU's publisher-secret release gate required a linked worktree because a main-checkout mount could expose sibling secrets, then inventoried only that selected tree.

**Disposition:** KI-74 replaces this masking scope with a separate exact-HEAD sidecar and no mount of the caller's checkout.

**Historical oracle (superseded):** earlier tests covered main-checkout refusal, selected-tree masking, and external sibling isolation. KI-74's exact-snapshot tests replace the masking assertions.

### KI-69 — Tagged artifact steps do not receive CMRU's exact release source identity — *fixed in source, pending registered gate; severity: high*

**Observed (Sol xhigh release reviews, 2026-10-12):** CMRU knew the exact `candidate_sha` and release `tag`, but project `build` and `push` steps received neither as protected runner context. A consumer could accept a moved local tag name at a clean but different commit, or read its version and revision in separate Git operations. A Git failure could be converted to the image revision `unknown` and still reach publication. Follow-up review found that ambient `CMRU_RELEASE_*` values also need clearing from ordinary steps, including the direct `[steps.clean]` dispatch; the pair binds Git source consistency but is not authentication of the invoking process.

**Expected:** CMRU passes `CMRU_RELEASE_COMMIT` and `CMRU_RELEASE_TAG` as protected values to tagged release artifact phases and clears ambient values from all other project steps, including cleanup. Project configuration cannot declare or replace them. A Git-derived publisher verifies `HEAD`, the peeled local tag, and its clean source against this pair; it builds the artifact from the exact commit. Missing, partial, or mismatched identity fails before authentication or publication. Documentation states the pair is source-consistency metadata, not proof of CMRU provenance; publication uses `cmru release`.

**Fix direction:** extend `_run_project_steps` to carry protected release context from `_run_tagged_build_and_publish`; reserve the two names; document the behavior in README, DESIGN-GUIDE, CONSUMERS, and SPEC. The cgroup-profiler consumer is the first adopter and uses an exact temporary full-repository worktree for its Docker build context.

**Oracles:** CMRU release-flow tests assert the same commit/tag reach both build and push and cannot be declared in project env; ordinary and cleanup steps clear inherited values after helpers; cgroup-profiler tests reject absent, partial, moved-tag, changed-HEAD, and dirty identities, and assert its build context is the exact temporary worktree; public docs state the pair is not authentication; both registered gates pass.

### KI-70 — Custom mutation campaign counts timeouts and resource-limited test failures as killed — *fixed in source, pending registered gate*

**Observed:** `tools/mutation_campaign.py` classified a test timeout as `killed`, and treated every exit code 1 as a kill without observing the tester cgroup. A timeout, OOM, or process-limit event can therefore be reported as a successful mutation kill. Schema-1 resume records can also reuse these unsupported claims.

**Fixed in source:** the campaign now requires Assay's contract-2 resource counters, captures exact event deltas around each mutant, and treats any cgroup event or timeout as inconclusive. Cgroup events stop the campaign as infrastructure errors. The campaign process acts as a Linux child subreaper, captures output in a temporary file with a 1 MiB returned tail, and kills/reaps adopted descendants even when they changed session. A normal leader exit with descendants is recorded as `crashed` after cleanup and cannot count as a kill; the campaign can continue. It signals and waits only for known direct child PIDs, never `waitpid(-1)`. Resume evidence uses schema 5 with `candidate_isolation = "process-tree/1"`, refusing older evidence and naming the evidence path so operators can archive it and start a fresh campaign. Only an exit-1 result with valid zero-event evidence, a normal leader exit, and no outliving descendants can be reused as killed. The evidence distinguishes package metadata (`assay_distribution_version`) from exact source identity (`assay_source_commit`). The registered mutation lane opts into cgprofile's observer-only socket.

**Oracle:** focused campaign tests prove timeouts are not kills, a changed timeout refuses resume, both timeout and normal-exit paths reap `setsid` descendants, a normal-exit leak is recorded as crashed, resource events override exit-1 kill claims, legacy resume evidence is refused with the evidence path, and only zero-event exit-1 results with clean tree evidence are reusable; the exact candidate's registered `mutation` lane passes with schema-5 evidence.

### KI-71 — A scoped breaking subject can promote every project touched by a cross-project commit — *fixed in source, pending registered gate; severity: high*

**Observed:** CMRU filters commits by changed project paths, but breaking severity is read from the subject independently of its scope. A shared commit titled `feat(assay)!: ...` that also changes Run-Gate, CMRU, or other project trees can therefore request major bumps for each touched project. This is easy to miss in a release wave that has one integration commit.

**Expected:** a breaking or feature subject scoped to a known project affects only the matching project's bump. Ordinary unscoped breaking subjects retain their documented behavior. Unknown scopes retain path-based behavior so a typo cannot silently downgrade a breaking change.

**Fixed in source:** CMRU derives recognized scope aliases from configured project identity, distribution name, project directory, and tag prefix. A recognized scope limits the subject's feature/breaking effect to projects matching that alias. Unknown scopes and unscoped subjects retain path-based behavior. The latter is deliberate fail-safe behavior: only a fact CMRU can derive from configured project metadata narrows the impact.

**Oracle:** a commit with `feat(assay)!` touching Assay and Run-Gate requests only the Assay major; a known matching scope affects that project; an unknown scoped breaking subject and an unscoped breaking subject retain their effect on all changed projects. These cases are covered by version-detection tests and the registered CMRU gate.

### KI-72 — Mutation resume identity omits Assay's secondary package root — *fixed in source, pending registered gate; severity: high*

**Observed:** CMRU's mutation campaign installs the selected Assay source tree as an editable distribution. Assay's `pyproject.toml` packages both `src/` and `analysis/src/`, but CMRU's resume checks only inspected `src/` and the root project file. Dirty or newly committed changes under `analysis/src/` could therefore leave the recorded Assay source identity apparently unchanged and reuse prior mutation kills while running different Assay code.

**Expected:** mutation startup and resume inspect every package source root declared by the selected Assay `pyproject.toml`, plus that configuration file. Dirty tracked, untracked, or non-generated ignored files refuse the campaign; only known bytecode, pytest and Hypothesis caches, coverage outputs, and editable-install metadata are ignored. Index entries marked assume-unchanged or skip-worktree also refuse. A sanitized Git subprocess checks cleanliness before Assay import, then verifies that the imported package comes from a declared root. Historical comparisons use Assay's own Git worktree, so `--repo-root` in one checkout and `--assay-source` in a linked worktree cannot compare a nonexistent path and reuse old kills. Root-level `package-dir` mappings are bound; named package mappings, unsupported `py-modules`, and external `data-files` mappings refuse closed until imports can be tied precisely to their checked roots. Symlink entries anywhere in configured package roots refuse. A committed change to any package root refuses reuse. Resume refusals happen before the baseline; after the baseline, source cleanliness and both HEADs are checked again. If CMRU cannot derive or validate the packaged roots, it refuses rather than assuming a partial source closure.

**Fixed in source:** CMRU reads setuptools' declared package-discovery roots and root-level package-directory mapping, validates them, and uses the full set both for dirty-tree checks and historical source comparison. A separate sanitized Git subprocess checks the source before import; import binding is checked after loading; and source status plus Assay HEAD are rechecked after the baseline and each candidate. Resume evidence validation now occurs before the baseline, requires its exact test/fixture manifest, and rejects a non-ancestor source history with a specific message. Before editable installation, the registered mutation, coverage, and canary lanes check the whole Assay checkout, refusing uncommitted or ignored build inputs while excluding declared state directories and regular generated caches. CMRU rejects unsupported named `package-dir` mappings, `py-modules`, and external data-file mappings, symlink entries, and non-literal path roots; it permits only known generated bytecode, pytest and Hypothesis caches, coverage outputs, and egg-info under declared roots. The mutation campaign copies only tracked inputs into one fixture template, verifies that template against the test manifest, and uses independent copies for its control and each candidate. It checks the template again around runs, checks Assay before and after candidates, and directs controller and candidate bytecode to private temporary caches. Run-Gate state, Assay state, and coverage outputs do not enter candidate fixtures. It also rejects ignored test/source files and assume-unchanged/skip-worktree entries in the mutation test closure. Evidence schema 5 labels the package metadata separately from the exact source commit. The current Assay layout binds `src/`, `analysis/src/`, and `pyproject.toml`.

**Oracle:** a resume with a dirty untracked file under `analysis/src/` refuses; so does an ignored Python file under a package `core/` directory even when Assay's own Git helper is patched to report clean. An ignored test file and assume-unchanged or skip-worktree index entries also refuse, while generated pytest, bytecode and Hypothesis caches and coverage outputs are allowed. A committed `analysis/src/` change in a linked Assay worktree refuses prior evidence even when CMRU's `--repo-root` points to another checkout. Unchanged Assay packages permit reuse across unrelated monorepo documentation commits. Malformed, missing, duplicate, unsafe, symlinked, non-literal, or unsupported package-root metadata refuses closed; a real import from a declared root succeeds; and campaign startup refuses dirty analysis source before it runs the baseline. Evidence schema 5 records the distribution metadata under an accurately named field.

### KI-73 — CMRU secret inventory skips tester-visible virtual environments and caches — *superseded by KI-74; retained as incident history*

**Observed:** the release-gate secret inventory pruned `.venv`, `venv`, `node_modules`, Python caches, and other generated directories even though Run-Gate mounts the selected worktree as a whole. A readable `cmru.secret.toml` in one of those paths therefore remained visible to tester code.

**Disposition:** exhaustive in-place inventory is no longer the chosen control. The aggregate gate mounts a separate committed snapshot, so ignored files in the caller's tree are excluded by construction; see KI-74.

**Historical oracle:** earlier masking tests covered secrets under `.venv`, `node_modules`, `__pycache__`, `.pytest_cache`, and `.mypy_cache`. KI-74 adds snapshot exclusion and live-container canary oracles.

### KI-74 — aggregate release lanes must never mount the mutable caller checkout — *FIXED (closed 2026-11-04; released in cmru-v6.2.0, CHANGES `[6.2.0]` "Bind release gates to the exact candidate commit ..."); severity: critical (publisher-secret and evidence integrity)*

**Review follow-up (2026-10-13, branch `cmru-release-fixes-20261013`; findings C-1..C-7 of `nyxloom-trove/reports/cmru-release-readiness-claude-opus-5-high-2026-10-13.md`):** C-1: the host runner now binds every helper under each `sys.path` root to `git ls-tree HEAD` by blob hash (untracked, ignored, symlinked or edited-away-from-HEAD refuse before any lane). C-2: a live `ref-probe` proves the gate-owned ref detector inside the real container; the snapshot also records existing tags and `main`, refuses moved/deleted tags or non-fast-forward `main`, and permits new refs and fast-forward `main`. The common Git directory remains writable, so unrelated existing branch refs are not guarded (KI-77). C-3: the dead untested cleanup is replaced by the tested `cmru gate-snapshots` verb (C-6). C-4: namespace-aware lease liveness (`gate_snapshot.gate_lease_state`: dead only on positive same-namespace evidence; foreign/legacy holders are live until the TTL and indeterminate after it) and `worktree.remove_orphan_workspace` refuses a source Git still registers as live. C-5: `installed-wheel` is a plain component lane again; `installed-wheel-live` (gate-only) requires a fresh manifest bound to its own snapshot. C-7: the canary is gitignored (already in the checkpoint) and tested clean after a passing and a SIGTERM-interrupted gate. C-8: KI-52's status text was already corrected in the checkpoint (B147 shipped in assay-v8.0.0). The CMRU-side Run-Gate floor is implemented in the current candidate; container-level event evidence for non-mutation lanes remains open in KI-77.

**Observed:** the aggregate gate inventoried secret paths once and mounted the selected linked worktree read-write into several tester lanes. A publisher secret created after inventory, or in a directory the walk skipped, could therefore be read by tester code. In-place masking also temporarily changed the caller's tree and made safe restoration part of the gate's success claim. Run-Gate's shared Git metadata mount separately allowed a tester to write a common `post-commit` hook that host Git could later execute.

**Chosen behavior:** CMRU requires a linked source worktree with no tracked changes, then creates a stable attached sidecar worktree at the exact source commit through the shared worktree lifecycle. Only the sidecar is mounted into lanes. A host-only canary is checked from inside the actual installed-wheel tester lane. Tracked publisher secrets, configured Git filters, and tracked gate-evidence paths refuse before lanes start. After each lane CMRU validates tracked state, unapproved ignored/untracked files and Run-Gate state; it retains only `.run-gate/` and a fixed evidence allowlist between lanes. Only that allowlist is copied back. Snapshot branches remain attached for resume and are removed with successful release-candidate cleanup. Run-Gate overlays shared `hooks/` with a private empty read-only directory and mounts common `info/` read-only; CMRU disables host hooks while preparing mutation facts. **The gate's own executable code and every helper it imports must also be bound to tracked files at the claimed source HEAD:** a helper imported from an untracked caller-side file is outside the exact snapshot and cannot participate in a gate that claims to judge that commit.

**Oracles:** focused tests prove late ignored secrets in the source stay outside the exact snapshot, tracked secrets/filters/evidence paths refuse, lanes receive only allowlisted prior state, invalid output cannot copy a plausible verdict back, interrupted snapshots are validated before retry cleanup, and release-candidate cleanup removes its snapshot. Before preflight or importing CMRU/Assay helpers, the host runner inventories the import roots (including ignored entries) and refuses untracked Python modules or symlinks; it uses a private bytecode cache so ignored checkout-local `.pyc` files cannot shadow tracked code. An adversarial untracked helper that writes a marker on import must be refused before the marker appears, both when normally untracked and when ignored. A real registered CMRU tester lane checks the host canary; Run-Gate's real-container acceptance test proves an in-container commit cannot run or replace a host hook or alter `info/exclude`, and a later host commit still runs the original hook unchanged. Exact-tree registered gates and the aggregate release gate remain required before release.

### KI-75 — GitHub release bodies omit curated version notes and migration guidance — *FIXED (closed 2026-11-04; released in cmru-v6.2.0, CHANGES `[6.2.0]` "KI-75: `wheel-publish` and `tarball-publish` ..."), severity: major (release usability and upgrade risk)*

**Implemented (2026-10-13).** `release_notes.py` extracts the exact `## [X.Y.Z] - YYYY-MM-DD` section; `release.build_release_body` / `build_variants_release_body` are the ONE builder used by `publish_versioned*` and by `cmru release --dry-run` (which prints the complete body between `----- begin release body -----` markers, with only the artifact name and SHA256 as marked placeholders). Handlers (`wheel-publish`, `tarball-publish`) read the text from the tagged commit (`CMRU_RELEASE_COMMIT`, or a retained build's source commit) via the protected `CMRU_RELEASE_NOTES_SOURCE=changelog:<path>|none` that the runner gives every step (reserved name; an undeclared publisher refuses). The prepare phase refuses before the gate/tag/upload when the pending section is missing, undated, duplicated, empty or wrong-version. `--notes-env` remains and replaces only the opening line. Decision recorded: a project WITH a changelog and no section refuses (it never gets a notes-less body); `changelog = false` publishes the generated body alone. Image-only pushes (no handler) have no GitHub Release body. Tests: `tests/test_release_notes.py`; docs: README / DESIGN-GUIDE / CONSUMERS.

**Observed:** CMRU publishes generic product/use/install text in GitHub Release
bodies, while project `CHANGES.md` files contain the version-specific feature,
fix, and migration notes. For example, [`assay-v9.0.0`](https://github.com/volkb79-2/vbpub/releases/tag/assay-v9.0.0)
describes the product and installation but does not include the release's
detailed change list. Readers must discover a separate source to learn what
changed or how to migrate.

**Expected behavior:** the body for a CMRU-managed GitHub release keeps its
generated artifact and installation instructions, then appends the curated
notes for the exact released version from the configured project changelog.
The release must not silently omit notes, duplicate them, or pull text from
another version, and `[Unreleased]` can never substitute for the version section
(KI-78 folds pending `[Unreleased]` entries into the dated section in the candidate before
the gate and tag). Projects with no curated notes retain the
generated body. This works for each CMRU-managed artifact type and custom
changelog paths.

**Dry-run contract:** `cmru release --dry-run` shows the complete composed
body and the exact version section it used. A malformed or missing version
section when curated notes are declared is a clear refusal before tag or
publication side effects.

**Oracles:** a fixture with Added, Fixed, and migration notes proves their
order after the generated installation block and exact preservation of
Markdown; a second version proves no cross-version mixing and an `[Unreleased]`
section is never substituted for a missing version section (KI-78 owns appending it); empty-note and missing-section cases distinguish “no notes” from
“could not read the requested notes”; tests bind the dry-run preview to the
body passed to the publisher. README, DESIGN-GUIDE, and CONSUMERS explain the
note source, ordering, preview, and failure behavior before the feature ships.

### KI-76 — a streamed `get.py` bootstrap has no integrity check before execution — *open, severity: major for privileged installs*

**Observed:** `cmru/docs/CONSUMERS.md` documents `curl ... | sudo python3 -`
as an unverified pipe and limits it to throwaway hosts. The generated
installer verifies the downloaded bundle after it starts, but the pipe's
Python process executes the `get.py` bytes before any digest or signature has
been checked. A missing download can also become an apparently successful
empty Python program unless the shell checks the pipeline correctly. This is
material for projects such as MDT whose bundle ultimately installs and
restarts privileged host services.

**Expected behavior:** CMRU provides a short supported installation flow that
verifies the bootstrap before execution and preserves the normal
`install`/`update`/`status`/`rollback` contract. A convenience pipe may be
documented only with its trust boundary stated plainly; it must not be called
verified merely because the later bundle is signed. Select a design that
either publishes an independently trusted digest/signature and verifies a
downloaded `get.py` before running it, or deliberately records that direct
stream execution relies on HTTPS/release-host trust and is not suitable for a
privileged install.

**Oracles:** a corrupted or missing bootstrap is rejected before any installer
code runs; the supported copyable command propagates downloader and verifier
failures; the generated installer can still install and update the signed
bundle; README, DESIGN-GUIDE, and CONSUMERS distinguish bootstrap integrity
from bundle integrity. Consider whether the workflow can retain the desired
one-command UX without shell-specific pipe-status traps.

### KI-77 — the release gate lacks container resource-event evidence on non-mutation lanes and cannot confine every shared Git ref

**Status:** partly implemented in the CMRU candidate; gate evidence pending; severity: major.

**Observed (review D-2, D-3, plus C-2 follow-up):** Run-Gate's common Git directory remains read-write; only hooks and `info/` receive the documented mounts. CMRU checks `run-gate --version` against installed wheel metadata, requires SemVer `24.0.0` or later, records the wheel version in the gate manifest, and protects existing tags plus monotonic `main` during each lane. New refs and unrelated existing branch refs remain writable and unguarded; fully confining those needs Run-Gate mount changes. Only the native-R2 `mutation` lane currently opts into `resource_observer = "cgprofile"`; the other ephemeral lanes have memory/PID limits but no event client. The mutation lane's registered gate still needs exact-tree evidence, and the command lanes need actual observer clients before they declare event observation.

**Expected:** the CMRU-side stable Run-Gate floor and identity check remain in the release gate. A lane declares `resource_observer` only when its command consumes contract-2 evidence; docs name the actual coverage and keep other resource limits separate from event measurement. In a Run-Gate follow-up, make shared Git refs read-only except for exact worktree refs a lane must create; CMRU's current `main`/tag checks are detection, not mount-level prevention.

**Oracle:** a gate run against Run-Gate below SemVer `24.0.0`, a development/local package, or a CLI/package version mismatch refuses before any CMRU sub-lane; the manifest records the stable wheel version. The mutation lane demonstrates contract-2 event evidence; other lanes do not claim event evidence until they consume it. Tests also prove a lane cannot rewrite/delete a release tag or move `main` non-fast-forward.

### KI-79 — CMRU provisional releases defer the long R2 campaign

**Status:** FIXED 2026-11-18 in `0e6e28f8b` (the mechanism is now the standing release rule, with no version window); R2 remains owed on the latest release (ledger KI-141); severity: major (mutation evidence gap). **Operator decision 2026-11-18 (verbatim):** "change/remove rule. like we agreed for any release: need R1,R3 (full branch coverage and canary) and review for no hollow tests and no issues, then release. R2 runs async." The release gate is R0/R1 (full branch coverage) plus R3 (canary) as the `run-tests` step; the independent review is a hand-off requirement of the release controller, not code; R2 mutation is owed asynchronously on the latest release. `POSTPONEMENT_RELEASE_VERSIONS`, the `KI-79 waiver window` dry-run precondition and `run_tests_uses_provisional_gate` are removed, the lane `gate-provisional` is renamed `release-gate` with no alias, and the tracking id value `KI-79` and the marker and manifest shapes are kept so retained evidence stays readable. The text below is the history of the window mechanism; where it names a window, an upper bound or `gate-provisional`, read `release-gate` and "no window". Moving the window once per minor had blocked the cmru 7.4.0 release on 2026-11-18.

**Reason:** the full CMRU mutation lane is a multi-hour R2 campaign. The operator's release objective explicitly permits long R2 to run asynchronously or be postponed so short correctness, coverage, and integration gates can unblock the tool release wave.

**Chosen behavior:** the 6.2.x release step invokes `gate-provisional`. It runs every lane in the full `gate` conjunction except `mutation`, including ref-probe, installed-wheel/live, Assay R0/R1/R3, coverage, and canary. `tools/run_release_gate.py --postpone-mutation KI-79` writes a timestamped marker bound to the candidate commit under `.assay/mutation-postponed-cmru.json` and emits a WARN; that marker is deferral evidence, not an R2 pass. The full `gate` remains available for the exact tagged source after release.

**Extension to the whole 6.2 line (operator decisions 2026-10-21):** first "extend the mutation postponement to 6.2.1" (the cmru 6.2.1 release refused in its gate: `mutation postponement KI-79 is authorized only for CMRU 6.2.0; prepared changelog identifies 6.2.1`), then, the same day, "release more cmru also without prior R2; revisit R2 when we are confident we have a release worth testing". `POSTPONEMENT_RELEASE_VERSIONS` in `tools/run_release_gate.py` now binds KI-79 to the window `>= 6.2.0` and `< 6.3.0`; versions outside the windows (6.3.x through 6.9.x, 7.2.0 and later; 7.0.x was added by the 2026-10-23 decision and 7.1.x by the 2026-10-27 one) refuse before a lane runs (`tests/test_release_gate_provisional.py`: 6.2.0, 6.2.1, 6.2.9 and 6.2.10 allowed; 6.3.0, 7.2.0 and below-6.2 refused; 7.0.x was added on 2026-10-23). Every 6.2.x release shipped this way is a provisional release without an R2 pass (6.2.1 is the second). **R2 obligation:** one full-`gate` R2 run (a branch at the chosen release tag, the same prerequisites) before the first release judged worth R2, and at the latest before 6.3.0 or 7.2.0 (whichever is first), which the guard refuses to defer; it judges the accumulated 6.2.x source, not each patch. **7.1 line (operator decision 2026-10-27):** the R2 mutation campaign is waived for EVERY release in the current release wave (`cmru release cmru --set-version 7.1.0` refused with `authorized only for CMRU >= 6.2.0 and < 6.3.0 ... or >= 7.0.0 and < 7.1.0 ...; prepared changelog identifies 7.1.0`). The constant now also lists `>= 7.1.0`, `< 7.2.0` (bounded, explicit; 7.2.0 and later refuse; `tests/test_release_gate_provisional.py`: 7.1.0, 7.1.1, 7.1.9 allowed, 7.2.0, 7.2.1 refused). Only `mutation` is waived; every other lane stays mandatory and `--skip-gates` is not used. **The R2 debt is deferred, not closed:** the full-`gate` run owed above now falls due before 7.2.0 (or the first release judged worth R2). **7.2 line (operator decision 2026-11-04):** the constant now also lists `>= 7.2.0`, `< 7.3.0` (7.3.0 and later refuse); the R2 debt falls due as one full R2 (`--jobs auto` on <host>) over the 7.2 content, at the latest before 7.3.0. A wider window needs a new operator decision and a reviewed change to that constant.

**Provisional representation (2026-10-15 hardening):** a deferred gate still exits 0, but its retained snapshot manifest (`cmru/.assay/release-gate-snapshot.json`, schema 4) records `state: "provisional"` (never `"passed"`) and a `deferred_lanes` entry `{lane: "mutation", tracking_id, reason, follow_up_lane, follow_up_prerequisites}`; the marker carries `result: "provisional"`. Both are written only after every required non-mutation lane and the final canary succeeded, a gate start deletes any earlier marker, a failed lane or canary leaves no success-shaped record, and a full `gate` records `state: "passed"` with `deferred_lanes: []`. The report line is `WARN: PROVISIONAL PASS ... NOT an R2 pass`. Follow-up hardening (2026-10-15, review `release-hardening-followup-claude-opus-high-2026-10-15.md` M-1/L-1/L-2): success is decided only after snapshot cleanup, so a canary-removal or snapshot-close failure after all lanes passed exits non-zero, removes the marker and records `state: "failed"` with empty `deferred_lanes`; the recorded `follow_up_lane` is `gate` (the standalone `mutation` lane needs gate-prepared baseline facts), or `assay-first-release-r2` for a first release; input validation runs before any evidence is touched so a refused invocation preserves the previous run's evidence, and a valid new gate clears stale success-shaped state before its first lane (`tests/test_release_gate_provisional.py`). No survivor or mutation-quality claim is made until that campaign completes and survivors are triaged.

**7.3 line (operator decision 2026-11-12):** the cmru 7.3.0 release was refused by `gate-provisional` because the prior upper bound was `< 7.3.0`. Under the standing rule that R2 runs asynchronously at T3 on the latest release, 7.3.0 ships with the provisional gate and its whole-source R2 remains owed after release. `POSTPONEMENT_RELEASE_VERSIONS["KI-79"]` now includes `>= 7.3.0`, `< 7.4.0` (7.4.0 and later refuse); the release uses the same dry-run validator and behavioral coverage in `tests/test_release_gate_provisional.py` and `tests/test_release_gate_preconditions.py`. The T3 follow-up uses the persistent checkout command `run-gate --base cmru-v6.1.0 r2` when that remains the controller-selected base; T3 verifies the bundled tags before launch. Run one whole-source campaign on the latest 7.3.x release and triage its survivors. KI-159 tracks a future policy to stop editing the allowlist for every new minor; it does not change this window.

**Release command:** a 6.2.x release is an ordinary patch release (`cmru release cmru`). `--minor` or `--major` that computes a version in the gap `>= 6.3.0`, `< 7.0.0`, or `>= 7.4.0`, is refused by the gate AFTER the candidate has been prepared and backed up, because KI-79 covers only `>= 6.2.0`, `< 6.3.0`; `>= 7.0.0`, `< 7.1.0`; `>= 7.1.0`, `< 7.2.0`; `>= 7.2.0`, `< 7.3.0`; and `>= 7.3.0`, `< 7.4.0`; for that release the step returns to full `gate`.

**Follow-up prerequisites (exact):** (1) judge the complete source tree at the latest provisional CMRU release with the whole-source T3 `r2` lane, not the 7.1.0 diff-scoped `r2-debt` run; (2) deploy and reach the CGProfile host observer through the declared CIU workflow (the lane declares `resource_observer = "cgprofile"`); (3) provide the D-4 capacity evidence the Run-Gate follow-up lane requires for a multi-hour R2 run. Item 3's artifact is defined by the Run-Gate RG-55 program, not by CMRU (see the work-log note in `nyxloom-trove/reports/`); CMRU records it as a named prerequisite and never fabricates it.

**Follow-up:** after the latest provisional release, complete one whole-source R2 judgment through the T3 `r2` lane, using the persistent checkout and the controller-selected base; the current fallback command is `run-gate --base cmru-v6.1.0 r2`. Complete it asynchronously before the current KI-79 upper bound 7.4.0. The 2026-10-29 diff-scoped run below only judges 7.1.0-era to 7.1.2 changed lines and does not satisfy this obligation. The registered R2 control ceiling is now 1800 seconds (KI-141), and candidate timeouts retain the existing twice-control scaling. A plan-only inventory found 4,465 whole-source candidates across 35 files; the risk-first per-file shard order is recorded in `nyxloom-trove/reports/cmru-R2-diff-triage-20261029.md`. Triage and fix or disposition any survivors, then retain the report. KI-99's exact `cmru-v7.0.0` obligation remains open until a decision says whether a later whole-source result supersedes that exact-tag requirement. This does not retroactively qualify earlier releases or close KI-62's historical 6.0.0 evidence gap.

**Oracles:** the release step selects `gate-provisional`; the marker records KI-79 and the judged commit; every non-mutation lane runs and passes; the gate summary makes the R2 deferral visible; full `gate` still includes `mutation`; docs and changelog distinguish provisional release evidence from a mutation pass; a finished deferred gate has a machine-readable `provisional` manifest state with `mutation` deferred, a failed canary or other lane has no provisional marker, and a full gate clears stale deferral state (`tests/test_release_gate_provisional.py`).

**2026-10-29 diff-scoped evidence:** the `r2-debt` campaign from base `3458fa588f87ef8fa7f63a27ce77fa89809ad1f8` (`cmru-v7.1.0` era) to head `2e62261a1d3450dd0cbbbaa5349fb8d7fe22ffbb` (`cmru-v7.1.2`) judged 48 candidates: 28 killed and 20 survived; `failed` is the expected campaign verdict while survivors remain. Triage found 16 `UNTESTED-BEHAVIOUR` gaps and four `EQUIVALENT` mutants. New behavioral tests for the 16 gaps pass on real code and each fails its mapped mutant in a disposable scratch copy. The four equivalent cases and their input-domain/unused-result justifications, all 20 source mutations, test names, and evidence locations are recorded in `nyxloom-trove/reports/cmru-R2-diff-triage-20261029.md`. This partial run does not close KI-79 or KI-99.

**Equivalent survivors:** `process_guard.py:141` (`close_paren >= 0` → `> 0`) differs only when `)` is at index zero, impossible for valid `/proc/<pid>/stat`; `process_guard.py:142` (`open_paren < 0` → `<= 0`) differs only when `(` is at index zero, also impossible for valid proc-stat input; the other `process_guard.py:142` `<=` → `<` changes the malformed-parenthesis check only when the distinct `(` and `)` positions are equal, or both absent (where the empty-fields guard already refuses); `process_guard.py:265` (`return None` → `return []`) changes only the ignored SET result of private `_prctl`, not the GET result consumed by callers.

### KI-78 — `[Unreleased]` entries (migration notes included) do not reach the immutable release notes — *FIXED (closed 2026-11-04; released in cmru-v6.2.0, CHANGES `[6.2.0]` "KI-78 stages pending notes ..."; history: implemented in branch `cmru-release-fixes-20261013`; independent GPT-6-Sol xhigh review (`nyxloom-trove/reports/cmru-KI78-codex-sol-xhigh-2026-10-15.md`) raised six findings, all addressed below and awaiting re-review and the registered gates; severity: major (upgrade guidance can be lost or duplicated))*

**Observed:** KI-30 used to refuse a tagged release while `## [Unreleased]` had content. The first KI-78 implementation appended those notes to the release body, then changed the changelog after publication. Review found that a post-publish commit could fail after the release was public, direct `cmru publish --from-checkout` could read later mutable text, and image-only publishers could mark notes published without a GitHub body.

**Operator requirement:** include pending changes and migration guidance below the generated install information in a published GitHub Release. The body and tag must use the same changelog bytes. Every tagged release, including `--no-build` and image-only releases, carries pending notes in the tagged changelog; only a CMRU GitHub Release-body handler publishes them in a GitHub Release body. Dry runs and failed transactions keep the source branch unchanged.

**Current implementation:**
- `changelog.fold_unreleased_notes` moves pending notes into the generated dated section in the disposable candidate before the gate and tag. A private marker block preserves those notes if the generated section must be refreshed; KI-68 still refuses unrelated hand edits.
- `compose_release_body` uses the exact section from the tag or retained build source. A direct `cmru publish --from-checkout` resolves the matching local release tag and does not read mutable working-tree changelog text.
- The release transaction has no post-publish changelog commit. Promotion carries the candidate to `main` only after the publish succeeds. Dry-run temporarily stages the same candidate section and restores original bytes.
- Notes fold into every tagged candidate. A CMRU `wheel-publish`, `tarball-publish` or `oci-image-release` handler also publishes that section in the GitHub Release body; `--no-build` and other publisher commands (a bare image push included) do not create a body. Custom changelog paths remain excluded from project change detection.
- **Image-only body (follow-up, this change):** `cmru handler oci-image-release --prefix <prefix> --image <registry/repository> --cwd <dir>` closes the remaining gap for image-only projects. It runs after the project's own image push, publishes release metadata only, and derives `:<version>` from the protected `CMRU_RELEASE_TAG`. The body (`release.build_oci_image_release_body`, shared with `cmru release --dry-run`) opens with the exact `**Image:**` coordinate and a `docker pull` line, then appends the exact tagged changelog section read from `CMRU_RELEASE_COMMIT`; it has no artifact-name or SHA256 field. Before any write it verifies against GitHub that the remote tag exists at exactly the protected commit and that an existing release is for that tag and does not target another commit; it never creates or moves a Git ref (`cmru release` pushes the tag before the `push` step), and it only creates a missing release or rewrites an existing release's title and body (no asset call at all, so a retry cannot disturb an asset). For an existing release it re-fetches and re-verifies the exact release ID, tag identity and tag target immediately before the PATCH (a change sends nothing); the tag, and for an update the release, are read back after the write, and a change found only there is reported as `was written` and NOT rolled back (GitHub cannot make the tag check atomic with a create or edit; the release must be inspected before any retry). The configured command is validated by one function (`_validated_oci_release_image`, also used by `cmru release --dry-run`) for every shipped project before any prepare step, gate, tag or image push: exactly one `--prefix` (the project prefix without `-v`), `--image` (no tag or digest) and relative `--cwd` (the project root holding the changelog, resolved from the command's declared `cwd`), no other arguments, last command of the push step, a tagged project, no runner-appended arguments (`bake_set_*`/`no_cache_env`), and no other body handler in the step (the later body would overwrite the earlier one). Documented in README, DESIGN-GUIDE, CONSUMERS, SPEC S4.7/S14 and RELEASE-TRANSACTIONS.
- **Independent-review disposition (2026-10-15, all six findings):** (1) the release is read back after EVERY write, create included, and must carry the positive ID the write returned, the exact tag and a body equal to the intended body, with the remote tag still at the protected commit; (2) the pre-PATCH re-fetch repeats the `target_commitish` full-SHA comparison (`_verified_existing_release(expected_target_commit=...)`, opt-in so asset publishers are unchanged); (3) any read-back failure, including `URLError` and undecodable or wrong-shaped JSON, is reported as "WAS WRITTEN … NOT rolled back", and a write that fails in transit as "may or may not have been written" (no rollback is ever attempted); (4) `_validate_release_body_handlers` now runs for every selected project at the very start of `_release_child`, before a dry run's `external:`-version `prepare` step; (5) `--image` must have an explicit registry by Docker's rule (`.` or `:port` in the first component, or `localhost`), so `registry/team` is refused; (6) the CMRU README, design guide and consumer guide document the body, its position after the image push and the `--dry-run` preview, pinned by `tests/test_docs_config_examples.py::test_release_body_contract_is_documented_in_all_user_guides`.
- Project wiring is the controller's/consumer's: the handler is not yet placed in any project's `push` step, so no image project publishes a body until its `cmru.toml` adds the command after its image push.
- Release H2 and comment parsing treat fenced code and inline code spans as text (a quoted `<!-- ... -->` in a note is neither hoisted nor blanked; 2026-10-17 review), refuses duplicate or misspelled `[Unreleased]` headings, and does not let example headings truncate the released section.
- README, DESIGN-GUIDE, CONSUMERS, RELEASE-TRANSACTIONS, and the CMRU changelog describe the same behavior.

**Known limit:** if publication succeeds but promotion fails, the public tag and body still match the retained candidate; source `main` keeps its pending notes until the candidate is recovered and promoted. The existing post-publication recovery path remains the authority for that transaction state.

**Acceptance oracles (`tests/test_unreleased_notes.py`, `tests/test_release_notes.py`):**
1. A candidate with migration notes folds them into the exact dated section; the generated install block precedes that section, Markdown fences survive, and the body contains each note once.
2. The registered dry-run preview uses the same staged section and restores the source bytes.
3. Release preparation commits the folded notes before the candidate gate for every tagged release; a CMRU GitHub Release-body handler publishes them, while `--no-build` and other publishers retain them in the tag's changelog without a GitHub Release body.
4. A failed publish creates no post-publish changelog commit; a promotion failure leaves source `main` untouched.
5. Direct publish uses the matching tag despite later working-tree edits and refuses when it cannot resolve that tag; retained-build publication uses its manifest source commit.
6. Fenced-code and HTML-comment examples do not truncate H2 sections; duplicate and near-miss `[Unreleased]` headings refuse.
7. Regenerating a stale generated section preserves CMRU's marked folded-note block and still refuses unrelated hand edits.
8. A custom changelog path folds correctly, and changelog-only commits remain excluded from project change detection.

**Image-only body oracles (`tests/test_oci_image_release.py`):**
9. A valid image release publishes the exact versioned pull coordinate followed by the exact tagged section once, ignoring a dirty working tree and a later commit (`test_a_valid_image_release_publishes_the_pull_coordinate_then_the_tagged_section_once`); a project without a changelog publishes the coordinate alone (`test_a_project_without_a_changelog_publishes_only_the_image_coordinate`); an undeclared notes source or an unusable section refuses before any GitHub call.
10. Dry-run and publisher share one builder, the dry-run prints the complete body with no artifact or SHA256 placeholder and leaves the changelog bytes unchanged, and `--no-build` previews the section only (`test_the_publisher_and_the_dry_run_share_one_body_builder`, `test_the_image_dry_run_prints_the_publishers_body_without_artifact_placeholders`, `test_an_image_project_with_no_build_previews_the_section_without_a_release_body`, `test_the_dry_run_gives_the_same_refusal_and_leaves_the_changelog_bytes`).
11. A retry updates the body in place and never lists, deletes or uploads an asset, including same-named and unrelated ones (`test_a_retry_updates_the_body_and_preserves_every_existing_asset`).
12. A remote tag at another commit, a protected commit that is not the tag's, an absent remote tag, and an existing release targeting another commit all refuse before any mutation; a tag that moves during the write is reported (`test_a_remote_tag_at_another_commit_refuses_before_any_mutation`, `test_a_protected_commit_that_is_not_the_remote_tags_commit_refuses_before_any_mutation`, `test_a_tag_the_remote_does_not_have_is_never_created_by_the_handler`, `test_an_existing_release_that_targets_another_commit_refuses_before_any_mutation`, `test_a_release_id_change_before_the_patch_sends_no_mutation`, `test_a_tag_target_change_before_the_patch_sends_no_mutation`); a tag or release change detected only after a create or PATCH is reported as written and not rolled back (`test_a_tag_that_moves_during_create_is_reported_as_written_and_not_rolled_back`, `test_a_release_id_change_after_the_patch_is_reported_as_written`, `test_a_tag_move_after_the_patch_is_reported_as_written`).
13. Absent or malformed release identity, an unavailable commit, and a tagged/digested/malformed `--image` refuse with an actionable message before any GitHub request (`test_absent_or_malformed_release_identity_refuses_before_any_github_call`, `test_a_commit_the_checkout_does_not_have_refuses_before_any_github_call`, `test_an_image_reference_with_a_tag_digest_or_bad_shape_refuses_before_github`).
14. A missing release is created exactly once under the protected tag and commit, in the order tag check, release lookup, create, tag re-check (first test above).
15. `oci-image-release` is a recognised release-body handler, a bare `oci-image-push` is not, and a push step cannot combine body handlers (`test_the_push_step_handler_is_recognised_as_a_release_body`, `test_an_image_release_cannot_share_a_push_step_with_another_body_handler`, `tests/test_unreleased_notes.py::test_only_declared_cmru_release_body_handlers_qualify`).
16. Invalid handler configuration (missing, duplicate, unexpected, mismatched or non-root options; a command after the handler, including an image push; conflicting body handlers) is refused by the one validator before the `prepare` step, identically by the dry-run with the changelog bytes unchanged, and for every shipped project before any cycle starts (`test_the_validator_refuses_invalid_handler_config`, `test_a_valid_push_step_puts_the_release_handler_last_and_resolves_its_root`, `test_an_untagged_project_or_a_step_that_appends_arguments_is_refused`, `test_prepare_refuses_invalid_handler_config_before_the_prepare_step_runs`, `test_the_dry_run_gives_the_same_refusal_and_leaves_the_changelog_bytes`, `test_the_dry_run_and_the_release_plan_validate_with_the_same_function`, `test_the_release_plan_validates_every_shipped_project_before_any_cycle`).
17. Write verification and registry identity (review findings 1-5): `test_a_release_replaced_after_the_write_with_the_tag_unchanged_is_reported_as_written`, `test_a_body_overwritten_after_the_write_is_reported_even_with_id_and_tag_intact`, `test_a_post_write_transport_failure_says_the_release_was_written`, `test_a_missing_or_malformed_read_back_is_never_reported_as_success`, `test_a_write_that_fails_in_transit_is_reported_as_unknown_not_as_refused`, `test_a_commit_target_that_changes_between_the_two_release_reads_sends_no_patch`, `test_an_explicit_registry_reference_is_accepted`, `test_a_first_component_docker_would_read_as_a_hub_namespace_is_refused`, and `test_an_invalid_handler_is_refused_before_the_dry_run_prepare_step_writes_anything` (a marker-writing `prepare` fixture with a valid-handler control).

**Verification:** the registered coverage lane passed at `187366468` before this KI-78 correction. Run the registered coverage lane and aggregate `gate` on the final reviewed commit; do not use `./run-gate.py` (CMRU now invokes the installed `run-gate` CLI).

### KI-80 — changelog version planning must use the same project-scope registry as the release tag

**Status:** FIXED, closed 2026-11-04: released in cmru-v6.2.0 (CHANGES `[6.2.0]` "Use the full configured project-scope registry consistently ..."). History: implementation and behavioral test in the 2026-10-14 candidate; severity: medium (release metadata mismatch).

**Observed:** the release planner knows every configured project when it filters scoped Conventional Commits, but changelog planning and `cmru status` previously received only the selected project set. A commit such as `feat(other)!: change demo API` that touches `demo/` is recognized as scope `other` by the release tag planner but can be treated as an unknown scope by the changelog planner. The tag can then use a patch bump while the generated heading and published notes use a major bump.

**Chosen behavior:** pass the full project registry for the selected Git family through status and changelog planning. Status, release tags, generated changelog headings, and release notes must interpret the same commit with the same recognized scope names.

**Oracles:** a real-Git test with two configured projects proves that a scoped breaking commit touching the other project's path gives the same bump in `cmru status`, `pending_release_tag`, and the generated dated changelog heading. A registered CMRU gate exercises the updated release preparation and dry-run path.

### KI-81 — the bare-host release-gate controller ran under a Python that lacks CMRU's declared dependencies

**Status:** FIXED, closed 2026-11-04: released in cmru-v6.2.0 (CHANGES `[6.2.0]` "KI-81" and "KI-81 follow-up"). History: implementation and behavioral tests in the 2026-10-15 candidate; severity: major (the registered `gate`/`gate-provisional` lanes could not start on a supported host).

**Observed:** the exact-tip gate passed its commit-binding preflight and then failed before any lane with `cmru-release-gate: No module named cli_extended`. `gate` and `gate-provisional` are `bare-host` lanes that run `python3 -I -B {worktree}/cmru/tools/run_release_gate.py`; `python3` there is whatever the host PATH names (`/usr/local/bin/python3` in the devcontainer), not the environment the CMRU wheel and its declared `cli-extended` dependency were installed into (the estate venv, where `cmru` and `run-gate` themselves live). The controller imports CMRU from the exact worktree source and needs only the declared third-party wheel from an installed environment (CX-D1: never vendored, never a source root).

**Chosen behavior:** the controller starts with a stdlib-only step, `_ensure_gate_environment`, before anything from the worktree is imported (so the `-I -B` source-integrity ordering is unchanged). It derives the dependency names from CMRU's own `pyproject.toml` `[project].dependencies` and, only when this interpreter cannot import one of them, takes the CMRU environment's interpreter (inside `cmru release`: the protected `CMRU_INTERNAL_PYTHON`, the running cmru's own `sys.executable`, honoured only together with the protected `CMRU_RELEASE_GATE_COMMIT`; for a manual run: the shebang of the installed `cmru` console script on PATH), probes that it imports the dependencies, announces the switch on stderr, and starts the SAME script once more under it with `-I -B` and the original arguments. No path is hardcoded, nothing is vendored, and there is no degraded run: a missing `cmru` launcher, an interpreter that also lacks the dependency, an unreadable declaration, or a second failure after the switch exits 1 naming the interpreter, the launcher and the remedy (install the released cmru wheel with its dependencies into the estate environment and put its bin directory on PATH). A one-shot environment marker prevents a loop and is removed before any lane starts. Follow-up (same candidate): importability alone is not enough — each declared dependency's INSTALLED distribution version must satisfy the full declared requirement (`cli-extended>=0.3.0`); a below-floor start interpreter switches, and a below-floor authoritative interpreter refuses naming the installed version and the remedy. Test lanes are untouched: every actual test still runs in tester-unified through `run-gate <lane>`.

**Integration finding (why the runtime fact exists):** during a real `cmru release`, `execute_step` puts CMRU's temporary bound launcher directory first on PATH, and that `cmru` is a `#!/bin/sh` wrapper that execs `sys.executable -c <bootstrap>` (`_create_bound_cmru_launcher`). A console-script shebang lookup there resolves the shell, not an environment, so the registered gate would fail inside the very workflow it exists for while a direct `run-gate gate-provisional` worked. Parsing that wrapper's second line was rejected (it is CMRU's private format). CMRU therefore states the fact itself: `run_project_step` adds `CMRU_INTERNAL_PYTHON` (`transaction.INTERNAL_PYTHON_ENV`) = `sys.executable` to every step's protected environment. It lives in the already-reserved `CMRU_INTERNAL_` namespace (refused in project `[env]`, applied after project/step env). The controller honours it only when the protected `CMRU_RELEASE_GATE_COMMIT` is also present, so a stale value in an operator's shell cannot choose a manual run's interpreter; an unusable protected value is refused rather than replaced by a PATH lookup, and a PATH `cmru` whose shebang is not Python is refused with an explanation that names this variable.

**Decision note (not taken):** a Run-Gate feature that lets a `bare-host` lane name its interpreter (a `{python}` token or an `interpreter =` key) would move this into the lane contract. It is a public Run-Gate interface change with its own versioning and review, so it is not made here; the controller derives the interpreter itself and Run-Gate is unchanged.

**Oracles (`tests/test_release_gate_interpreter.py`):** the real script is run as a subprocess from an interpreter that genuinely cannot import `cli_extended` (`-I -S`), with a logging wrapper standing in for the installed environment's interpreter: the log shows exactly the dependency probe and then `-I -B <script> <original args>`, the switch is announced, and arguments reach the controller unchanged; with CMRU's real bound launcher (a `/bin/sh` wrapper, built by `_create_bound_cmru_launcher`) as the only PATH entry, a manual run is refused with the explanation while a run carrying the protected `CMRU_INTERNAL_PYTHON` and `CMRU_RELEASE_GATE_COMMIT` starts under the reported interpreter, and an end-to-end case runs the controller with exactly the environment and PATH that `run_project_step` builds; a stale ambient value is ignored without the protected gate commit, and an unusable protected value is refused without a PATH fallback; no switch happens when the start interpreter already has the dependency; an installed environment lacking it, a missing `cmru` launcher, and a post-switch failure each exit 1 with the remedy and without running the controller; the exact exec argv, the one-shot marker, the env-shebang and unusable-launcher cases, the declaration-derived dependency set, and that the registered lanes name no host-specific interpreter are pinned in-process.

**Verification:** run the registered coverage lane, then `run-gate gate-provisional` from a host whose PATH has the estate venv's `cmru` but whose `python3` is the system interpreter.
### KI-82 — release from an origin-backed feature worktree without promoting or syncing `main`

**Status:** FIXED, closed 2026-11-04: released in cmru-v6.2.0 (CHANGES `[6.2.0]` "KI-82 candidate: `cmru release --from-worktree` ..."). History: implementation in candidate.
Severity: major (blocks releases from isolated feature worktrees while local and remote
`main` are unreconciled).

**Operator requirement:** release an already-pushed commit from a feature worktree without
requiring the feature branch to be based on, equal to, or merged with local `main`, and without
updating `origin/main` or local `main`. The exact tagged commit must remain available on a
remote PR branch so the operator can later merge that same commit into `main`.

**Chosen branch model:**

- The caller must be on a named local branch such as `feature/foo`. The matching
  `origin/feature/foo` must already exist and its fetched tip must equal the selected local
  `HEAD`; that exact commit is the release source. Local-only commits must be pushed to that
  same-named origin branch before release. The caller worktree must be clean (tracked and
  non-ignored untracked paths); `--allow-uncommitted` and `--ahead-check-ref` are invalid in
  this mode. The first implementation is limited to one Git family per release. A branch may
  be arbitrarily ahead of or diverged from local `main`; this mode does not fetch or compare
  against `origin/main` and does not move local `main`.
- Preserve the two distinct branch pairs. The caller's source branch remains
  `feature/foo` ↔ `origin/feature/foo`. CMRU's isolated transaction worktree keeps its
  allocated branch name and its same-named `origin/cmru-release-…` durability branch, as
  specified in S-CLI.5b. The latter is retained after a successful feature-source release and
  is the PR branch containing the tagged candidate SHA. CMRU does not advance the caller's
  source branch as a post-publication step.
- Before creating a transaction worktree, tag, or public artifact, CMRU must verify that the
  allocated candidate ref is unused on `origin`. A collision or a mismatched pre-existing ref
  refuses with the exact ref and recovery guidance; it must never overwrite an unrelated branch.
  Resume may update only the exact candidate branch already bound to that transaction, using
  an expected-old-value guard. Do not force-push an operator-owned feature branch.
- This mode does not push `origin/main`, move local `main`, or run local-main synchronization.
  Publication still happens before the PR is merged. The tagged commit is public while its PR
  may be open or blocked; this is an accepted release tradeoff, not a recoverable unpublished
  state. Later integration must preserve the exact tagged commit in `main`'s ancestry: a
  fast-forward or merge commit is supported; squash or rebase integration changes the commit
  identity and is not supported for this flow.
- A failed or blocked post-publication PR keeps the candidate branch and release evidence.
  `abandon`/retirement must not treat “not yet on `origin/main`” as proof that a published
  candidate is safe to delete. Coordinate with KI-35's completed/ambiguous transaction cleanup
  model; preserve tags and public assets. `origin/main` changes only when the operator merges
  the PR.

**Credential discovery for worktree callers:** credentials are still resolved on the host and
passed to the transaction child through the existing private credential handoff; no secret
file enters a release worktree, argument vector, child environment, or log. If the selected
config root has no credential file, CMRU uses Git's registered worktree inventory to locate an
unambiguous `main` checkout and checks only whether its corresponding CMRU-root
`cmru.secret.toml` is present. It may print the canonical path and an actionable rerun command,
but it must not read that file automatically. The release-only `--secret-file PATH` option is
the explicit opt-in for a caller-selected root credential document; environment-token
precedence and the selected project's explicit secret overlay continue to follow S2.4. If the
main checkout or file cannot be identified unambiguously, say so and give the operator the
explicit option and environment-variable alternatives. Diagnostics may reveal paths, never
credential values.

**Spec and adopter-doc state in the implementation candidate:**

- `cmru release --from-worktree`, its branch-tip pinning, no-main-promotion rule, retained PR
  branch lifecycle, collision checks, resume, and retirement are specified in S-CLI.5/.5a,
  S-CLI.5b, S-CLI.5e, and S-CLI.8. Secret-file selection, precedence, advice, and the
  no-implicit-read rule are specified in S2.4.
- README, DESIGN-GUIDE, CONSUMERS, RELEASE-TRANSACTIONS, CONTRIBUTING, and CHANGES now describe
  the same mode. The consumer example shows the exact source and candidate branch roles,
  public-before-PR tradeoff, and explicit secret selection. Cross-document anchor and
  config-example checks remain part of the final registered gate.
- `cli-extended surface sync` regenerated `docs/cli-surface.json` and the S-CLI.9 grammar for
  both new flags. The reviewed `--from-worktree` and `--secret-file` option cases and the
  changed `release` minimum signature were accepted in `docs/cli-review.toml` (`894a06741`);
  their behavior past configuration discovery is pinned by
  `tests/test_feature_worktree_preflight_contracts.py` and the real-Git release test. What
  remains open is registered-gate evidence on the final candidate.

**Implementation note:** source selection, launcher, resume, candidate-branch, credential
selection, and retirement paths are implemented in the current CMRU candidate. The child source
mode and every candidate push now fail closed if the feature identity record is missing or
invalid; a durable shared-worktree marker prevents a missing source sidecar from becoming
default mode. Source-record creation failure attempts to remove the new local transaction. The
first-push crash window is recoverable only when origin's candidate tip exactly matches the
retained local candidate. Do not mark this item shipped until the reviewed CLI cases, registered
CMRU release gate, cross-document checks, and real-Git/publication-state oracles below have
evidence.

**Worktree reconciliation (2026-10-17):** the readiness worktree contains an older uncommitted
design for this same feature, originally numbered KI-81; its branch and credential decisions
are carried here on the newer CMRU base as KI-82. The Run-Gate worktree’s separate KI-81
bare-host interpreter fix and KI-78 review follow-ups are also folded into this candidate,
but remain separate from the feature-release behavior. The nested-wheel dependency finding
transferred from PWMCP-02 remains tracked as KI-83.

**Acceptance oracles:**

1. A linked worktree on `feature/foo`, whose exact `HEAD` equals fetched `origin/feature/foo`
   and which is ahead of or diverged from both local and remote `main`, can complete a release.
   A real-Git oracle proves `origin/main`, local `main`, and the caller's `feature/foo` ref are
   unchanged; the release tag and public artifact bind to the exact gated candidate commit.
2. Detached `HEAD`, missing `origin/<branch>`, remote-tip mismatch, local-only source commits,
   or a candidate-ref collision refuse before tag creation or publication. The refusal names
   the actual condition and a valid remedy. A candidate collision never gets overwritten.
3. A crash or failed transaction leaves the candidate worktree, transaction record, and
   same-named origin candidate at the exact recorded candidate tip. Resume cannot adopt a
   same-name branch with a different transaction identity. The shared worktree record marks
   feature-source mode; a missing or malformed source sidecar refuses before a child action or
   candidate push and never falls back to main promotion.
4. After successful publication, the candidate branch remains usable as the PR branch and
   local `main`/`origin/main` remain unchanged. A merge-commit or fast-forward integration
   preserves the tagged SHA as an ancestor; docs explain that squash/rebase does not.
5. A public release whose PR remains open or blocked is reported as published with its exact
   tag/SHA and retained candidate ref. Cleanup refuses to erase that public release state
   based only on absence from `origin/main`; retirement requires the exact final candidate tip
   in `origin/main`. If the host has already deleted the PR head after merge, CMRU can retire the
   local transaction only after that ancestry and the recorded release tags are verified again;
   an absent unmerged branch is withheld.
6. From a linked worktree with no selected-root secret, a real-Git fixture detects an
   unambiguous main checkout and emits the correct canonical `--secret-file` advice without
   reading the file, including on a feature-source remote lookup failure during dry-run.
   Explicit selection resolves credentials in the parent and preserves the current private
   handoff; tests prove no secret bytes appear in argv, environment, logs, or transaction
   worktree. Missing/ambiguous main paths produce truthful advice, not a guessed path.
7. README, DESIGN-GUIDE, CONSUMERS, SPEC, and CHANGES all describe the same branch and
   credential behavior; the supported consumer example is copyable and its config examples
   parse with the shipped loader.

**Gate:** run the registered CMRU release gate on the exact implementation candidate. The
branch/ref and credential oracles must use real Git worktrees/remotes where they assert Git
behavior; mocked Git output alone is insufficient. No release is implied by this backlog
entry.

### KI-83 — dependency preflight misses first-party requirements in nested wheel projects

**Status:** FIXED 2026-11-04 (4906ed249): `[project] wheel_pyprojects = ["client/pyproject.toml"]` (SPEC S2.5a); `cmru dependencies`
runs the same first-party requirement check over each declared file and names consumer, provider and nested file. pwmcp's own
`cmru.toml` does not yet declare `client/pyproject.toml`; that is a pwmcp-side follow-up. Severity: minor. Transferred from PWMCP-02's CMRU note; that branch used
KI-70, which is already assigned to the mutation-campaign issue in this candidate.

**Observed:** `cmru/src/cmru/dependencies.py` checks first-party requirements only in the
orchestrated project's root `pyproject.toml`. A project whose wheel lives below the root, such
as `pwmcp/client/pyproject.toml`, can declare a first-party runtime dependency without CMRU
requiring the matching `orchestration.project.<consumer>.depends_on` edge. In the PWMCP-02
worktree, removing the manual edge for `cli-extended` still left `cmru dependencies` reporting
`PREFLIGHT: PASS`.

**Fix direction:** let a project declare the relevant wheel `pyproject.toml` paths in its
`cmru.toml` (for example `[project] wheel_pyprojects = ["client/pyproject.toml"]`) and run the
same first-party requirement check over each declared file, or explicitly document that
nested-wheel dependencies must be declared manually.

**Oracle:** a fixture with a nested `client/pyproject.toml` that requires a first-party wheel
absent from `depends_on` fails preflight and names the consumer, provider, and nested file.

### KI-84 — OCI release-body publication used an invalid GitHub tag lookup and had no safe retry

**Status:** FIXED, closed 2026-11-04: released in cmru-v6.2.0 (CHANGES `[6.2.0]` "OCI release-body publishing now resolves tags with
GitHub's commit-by-ref API route" and the `cmru publish --from-checkout --release-tag` retry). History: code and focused oracles added
in that candidate. Severity: major (a completed image push could leave a public tag and image with
no GitHub Release body).

**Observed:** `GitHubReleases.get_tag_commit` requested `/commits/tags/<tag>`, which GitHub's REST
API rejects. The in-memory API fake modeled the same invalid route, so release-body tests passed
without exercising the real route. A CMRU release could therefore pass its gates, push its tag
and OCI image, then fail at the final metadata step. The durable `--resume` path correctly
refused after publication began, but there was no supported metadata-only retry.

**Chosen behavior:** resolve a tag with GitHub's `/commits/<url-encoded-ref>` endpoint. Add
`cmru publish --from-checkout --release-tag TAG` for a post-tag OCI body retry. It requires one
configured OCI-body project, a clean checkout whose `HEAD` is the explicit local tag, and the
same peeled commit at origin. It supplies the protected tag and commit and executes only the
validated final body handler; it never rebuilds or pushes the image. A dry run verifies local
identity and displays that command, while a real run also checks origin before invoking it.

**Oracles:** the handler fake accepts only `/commits/<tag>`; a real Git/bare-origin fixture proves
the retry receives only the metadata command and protected identity; a moved origin tag refuses
before the command runs. CLI review cases pin `--release-tag`, `--secret-file`, and the
`--from-checkout` requirement. README, DESIGN-GUIDE, CONSUMERS, SPEC, and CHANGES describe the
same behavior. Run the registered CMRU coverage gate and `gate-provisional` on the exact tip, then
obtain an independent review before release.

**Independent review (2026-10-17) — fixed in the candidate:**
- The retry rebuilt its command from the parsed `steps` list through `_build_step_config`, not
  from the validated `runner_steps` command, and so dropped the push step's declared `env`,
  `env_command` and `required_env`: a step-level `GITHUB_REPO` (or proxy) override that the
  original release applied to the body handler was silently absent on retry. The retry now
  runs the exact validated final command in the declared step environment, removing only the
  image-push registry login and `clean_dirs`.
- `get_release_by_tag` sent the tag unencoded in `/releases/tags/<tag>` while `get_tag_commit`
  encoded it; a prefix containing `#` or `%` addressed a different (or no) release. Both
  routes now send the tag as one percent-encoded path segment, and the API fake decodes and
  rejects any segment that is not fully encoded.
- `tests/test_cli_build_output_semantics.py` still asserted the invalid `/commits/tags/` route.
- The consumer example used a relative `--secret-file ./cmru.secret.toml`, which resolves from
  the invoking directory and fails from a retained worktree; it now shows the main checkout's
  absolute root-secret path. DESIGN-GUIDE/CONSUMERS no longer call `--secret-file` release-only.

Added oracles: real local repository plus bare origin for an annotated tag with URL-reserved
prefix characters, untracked files at the matching tag, `HEAD` ahead of the tag, an absent
local tag, a moved or absent origin tag, an unreachable origin (failure, not absence),
malformed origin advertisements, and a `--dry-run` with origin unreachable that makes no
origin query and shows only the body command.

### KI-85 — a non-OCI tester pin (the docker-compose-plugin .deb) has no `cmru versions` target, so nothing recomputes its age

**Status:** open; severity: minor. Filed 2026-10-19 from the INT-01 review (A-22).

**Observed:** `tester-unified/Dockerfile` pins Docker's `docker-compose-plugin` 5.6.0-1~debian.13~trixie by version
and per-architecture sha256. The 14-day freshness rule is satisfied at adoption (docker/compose v5.6.0 published
2026-10-02, pinned 2026-10-19) but the claim lives in a comment, measured on the GitHub release date, not on the
availability of the Debian package in Docker's pool. Unlike the node image (`oci.node.26.trixie`, asserted equal by
`tester-base/tests/test_pins.py`), nothing registers the compose pin as a `cmru versions` target, so no command
recomputes its age or reports a newer eligible version.

**Fix direction:** support a non-OCI, per-architecture package target in `cmru versions` (or an HTTP/apt-pool source),
register the compose pin, and add its version to the pin test. Related: tester-base TB-05 (verify the sums against
Docker's signed `Packages` index). Check CHANGES.md and the versions design before choosing the source type.

### KI-86 — `cmru abandon` withholds failed feature-source (`--from-worktree`) transactions: "release source record is malformed or does not match"

**Status:** FIXED 2026-10-27 (branch `fable-cmru-20261027`, unreleased). Root cause confirmed by reading: `read_release_source`
compared `source_commit` with `workspace.base`, and `list_cmru_workspaces` (what `abandon` iterates) fills `base` with the
worktree's CURRENT HEAD (`entry.head`), which leaves the base with the first `prepare release inputs` commit; `create_workspace`
and `resume_workspace` fill it with the recorded base, which is why the launcher never saw the mismatch. The reader now compares
with the shared record's `base_commit` (falling back to `base` when there is no record). Test:
`tests/test_feature_worktree_preflight_contracts.py::test_ki86_release_source_reader_compares_the_recorded_base_not_the_worktree_head`
(controlled wrong: a record bound to another base is still refused). Not re-verified against the two 2026-10-18 candidates named
below (they are no longer retained).

Originally: open; severity: minor (retained worktrees and origin branches accumulate; nothing is blocked). Filed
2026-10-20 from CMRU-REL-01.

**Observed:** with the bootstrap wheel 6.1.1.dev810+g59ff3e30f (current main), `cmru abandon --dry-run` and
`cmru abandon cmru-release-20261018_020837-cmru-fvsibz --yes` (and `...042508-cmru-6ddr11`) exit 4 with
"one or more selected release transactions are ambiguous or published; nothing was abandoned". Both are failed,
unpublished 6.2.0 attempts (scope cmru, origin branch only, no tag or release evidence). Their
`.git/cmru-release-scopes/<token>.source.json` is well-formed (schema 1, mode worktree, source_ref
`refs/heads/cmru-candidate-integrated-20261017`, source_commit `3266b10fa1bb...`), so the refusal comes from
`read_release_source` (`transaction.py`) comparing `source_commit` with `workspace.base` (the transaction's recorded
base) and treating any mismatch as malformed. The same message withholds the published run-gate-project
transactions of 2026-10-17/18, so it is a general condition of feature-source transactions, not specific to cmru.

**Impact:** the supported verb cannot retire these transactions and the only alternative is hand-deleting worktrees,
branches and sidecars, which AGENTS.md forbids. A new `cmru release` is NOT blocked by them (verified with
`cmru release cmru --minor --dry-run`).

**Fix direction:** establish which value `workspace.base` carries for a feature-source transaction after a failed gate
(it differs from the recorded `source_commit`), and either compare the right field or make `abandon` distinguish
"source record does not match" (still abandonable when no publication/promotion evidence exists) from "record absent
or unreadable". Split the single error message so it names which comparison failed. Test with a retained
`--from-worktree` transaction whose gate failed.

### KI-87 — the mutation campaign's known-good control keeps no log and only a bounded output tail

**Status:** FIXED 2026-11-04 (60eb2bc13): `_run(full_output_log=...)` keeps the complete control output and a red or timed-out
control streams all of it to stderr (the retained lane log, as KI-110 chose for the canary) instead of a file beside the
evidence; the error names it. Filed 2026-10-20 from review CMRU-FIX-01 (F-03); severity: minor.

**Observed:** `mutation_campaign.py` reads the control's output through `_read_output_tail` (the last 1 MiB), so for a very
large output the FAILURES section may already be cut off, and `failure_excerpt` then returns a labelled tail. Unlike the
coverage canary (which writes `<evidence stem>.control.log`), the mutation control persists nothing, so a failing control
cannot be inspected after the run.

**Fix direction:** persist the baseline output beside the mutation evidence with the same unlink-on-success rule and name
the file in the error message; stream to the file instead of keeping only the tail in memory.

### KI-88 — the fixture-closure scan test only sees literal `REPO_ROOT / "..."` reads and exempts whole modules

**Status:** FIXED 2026-11-04 (1c679ba40): `tests/_repo_root_scan.py` resolves aliases, `parents[N]`, `.parent`, `joinpath` and
flags non-literal tails; exemptions are per function (skipif) or declared per module with a verified guard; the pathspec
function and tracked-ness are used (KI-107 had already shared the pathspec). F-06 read counts not pinned. Filed 2026-10-20 from review CMRU-FIX-01 (F-05); severity: minor.

**Observed:** `test_fixture_carries_every_repo_root_file_the_suite_reads` (tests/test_project_fixture.py) matches only the
identifier `REPO_ROOT` followed by string literals. Reads spelled `REPO / ...`, `Path(__file__).resolve().parents[N] / ...`,
`REPO_ROOT.joinpath(...)` or `REPO_ROOT / variable` are invisible (all carried or guarded today, checked by hand). Modules in
`SKIP_GUARDED_MODULES` are excluded entirely, so a new unguarded test in one of them that reads an uncarried file passes the
scan and fails only in the real canary; `UNCARRIED_PATHS` applies to every scanned module; the pathspec list is re-derived in
the test instead of imported from the fixture, and "under `cmru/`" counts as carried without checking it is tracked.

**Fix direction:** an AST walk resolving `Name / "lit"` chains for every repository-root spelling; exclusions per test
function or per skipif marker (assert the marker is still present); expose the fixture's pathspec list as a function and use
it in both places; check tracked-ness. Optional: pin the read counts per module (F-06).

### KI-89 — nothing compares a project's bundle producer with the asset name its rendered `get.py` downloads

**Status:** FIXED on main (merged 2026-10-21), not released. Filed 2026-10-20 from pwmcp PWMCP-07 (every pwmcp release ships
`pwmcp-<ver>.tar.xz`; get.py requests `pwmcp-v<ver>.tar.xz` -> HTTP 404); same class as CIU-99.

**Mechanism.** The contract is `<tag><asset_suffix>` (`docs/CONSUMERS.md:319`, SPEC S6.3). The primary
asset keeps the file name the project's build produced (`release.py:745 publish_versioned`, used by
`wheel-publish`, `tarball-publish` and pwmcp's own script), while `templates/get.py.tmpl:614` and
`hosts/github.py:101` recompute `<tag><suffix>` independently; only the variants path
(`release.py:940`) derives the name. `resolve_latest` falls back to the lone matching asset, masking a
mismatch in cmru's own tooling. `tests/installer_fakes.py:138` types the template's formula out in the
fake release, so template-vs-template passes.

**Fix (scoped).** One name function (`asset_name_for_tag` / `bundle_asset_name`) used by the variants
publisher and the host resolver, equality-tested against the rendered get.py's `expected_asset_name`; an
integration test (render get.py, publish through the real `publish_versioned` into a fake host, run get.py's
download against it); and a repo-reading oracle (`tests/test_installer_asset_names.py`) that, for every
project with `[project.installer]` + `asset_suffix`, compares the producer's name (`bundle.toml` template
or `tarball-publish --glob`) with the contract name, with a controlled wrong implementation that must go
red and a self-checking exemption list (ciu, CIU-99). `publish_versioned` must not rename or refuse
unconditionally (wheels). The get.py fallback for already-published releases (PWMCP-07 fix C) was
REMOVED on 2026-10-21 (PWMCP-08, operator: "just leave it be, we clean up eventually"): get.py requests
exactly the contract name and a 404 is a loud refusal naming it; releases published under another name
(pwmcp <= v1.64.0-r2) stay undownloadable by get.py.

**Follow-up (review round 3): a committed `get.py` must equal a fresh render.** A template change
left `ciu/get.py`, `tls-edge/get.py` and `pwmcp/get.py` stale, and only ciu has a byte-identity test
(`ciu/tests/tests/test_ciu_host_enroll.py::TestRenderedInstaller`), so tls-edge and pwmcp would have
drifted silently. Add a cmru check that, for EVERY project with `[project.installer]`, renders its
`get.py` from the checkout's own `cmru/src` template (`cmru get-py <project> --output-dir`, in-process)
and asserts it equals the committed file, with a controlled stale file that must go red. Until then the
re-render in this change is the only guard; `pwmcp/get.py` is additionally pinned by sha256 in
mdt-cockpit.

### KI-90 — `_estate_complete()` skips the real-estate dependency-graph tests when a project is dropped from a FULL checkout

**Status:** FIXED 2026-10-21 (branch `cmru-ki79-ext-20261021`): the real-estate checks skip only in a tree without `.git`; a git checkout missing a project fails via the unskipped `test_a_full_checkout_carries_the_orchestrated_estate`, with synthetic tests for both polarities. The other "isolated canary tree" skips in `SKIP_GUARDED_MODULES` still deserve the same review. Found 2026-10-20 in review round 4 of PWMCP-07 / KI-89.

**Mechanism.** `tests/test_dependency_levels_pyproject.py:152` `_estate_complete()` returns False when
ANY project config named by `cmru.orchestration.toml` is missing from the working tree, and
`TestRealEstate` plus the bootstrap-doc test then skip as "estate projects absent (isolated canary
tree)". A project renamed, moved or deleted in a real checkout is thereby reported as "skipped", not
failed: one status stands for two conditions (the intended isolated canary copy, and a real checkout
that lost a project), so the graph oracle is switched off exactly when it should fire.

**Fix.** Skip only when the tree is not a git checkout (`(REPO_ROOT / ".git").exists()` is False; the
canary fixture copies `git ls-files` output, no `.git`) and FAIL otherwise, with an unskipped guard test
and a synthetic test for both polarities, as `tests/test_installer_asset_names.py` now does for its own
estate reads (KI-89). The same review applies to the other "isolated canary tree" skips (listed in
`SKIP_GUARDED_MODULES`, `tests/test_project_fixture.py`).

### KI-91 — a failed `cmru release --dry-run` leaves a durable candidate branch and worktree that `cmru abandon` withholds

**Status:** FIXED 2026-10-27 (branch `fable-cmru-20261027`, unreleased), option (1) of the fix direction: a failed NEW
`--dry-run` discards its own worktree, branch and sidecars from the launcher (`_release_launcher`), guarded by "backup never
pushed AND no recorded result" so a candidate with remote or publication evidence keeps the retained path; a dry run of a
`--resume`d candidate still leaves that candidate in place. The run prints `Release dry run failed ...; its disposable worktree
... were discarded`. No local-main sync is attempted on that path. Tests:
`tests/test_cli_release_revert_outcomes_adversarial.py::test_ki91_*` (discard, the two guards, and the real-release path
unchanged). Documented in `docs/RELEASE-TRANSACTIONS.md` "Failure and retained candidate".

Originally: OPEN. Filed 2026-10-21 from PWMCP-09. Related to, but not the same condition as, KI-86 (that one is a
`--from-worktree` transaction whose recorded `source_commit` differs from `workspace.base`).

**Observed (2026-10-21, cmru 6.2.0, source checkout).** `cmru release pwmcp --dry-run` (default mode, snapshot of
origin/main `716ceb51485c`) stopped at the changelog check with exit 4 (`pwmcp: .../pwmcp/CHANGES.md section
[1.64.0-r2] was generated before later project commits landed ... hand edits`) and printed "Release candidate was not
promoted ... The durable candidate branch cmru-release-20261021_012919-pwmcp-oes4gj was retained for inspection" plus
"Release transaction failed; retained <worktree> on branch ...". A DRY RUN therefore created a local branch and a
worktree (with a `chore(pwmcp): prepare release inputs` commit in it) that outlive the command. The cmru, ciu and
tls-edge dry-runs that succeeded removed their worktrees ("Release transaction complete; isolated worktree removed").
`cmru abandon cmru-release-20261021_012919-pwmcp-oes4gj --dry-run` and `--yes` both answered
`Withheld ... transaction scope: unavailable; refs/assets involved: unknown; reason: release scope metadata is missing,
malformed, or ambiguous`, so the supported verb cannot retire it (a dry run writes no scope record, and abandon treats
the absence as ambiguity). The branch was local only (no origin branch, no tag). The controller removed it afterwards
by hand, after bundling it to `.worktrees/_archive/cleanup-20261020/cmru-release-20261021_012919-pwmcp-oes4gj.bundle`
(its parent worktree's `git worktree remove` had already deleted the nested directory). Compare KI-86: there the scope
record exists but its `source_commit` does not match `workspace.base`; here no scope record is written at all.

**Impact:** a dry run is advertised as non-mutating ("No tags pushed, nothing built/published") but leaves retained
local state whose supported cleanup refuses; the alternative is hand-deleting worktrees and branches, which AGENTS.md
forbids. Running dry-runs to check a release plan therefore accumulates unremovable candidates whenever the plan stops
early.

**Fix direction:** (1) a `--dry-run` failure must discard its own disposable worktree and branch, or (2) record a scope
file for the dry-run candidate so `abandon` can classify it, and (3) make `abandon` distinguish "scope record absent
for a dry-run candidate with no tag/release/origin evidence" (abandonable) from "ambiguous". Test: a dry-run that fails
the changelog check leaves no branch or worktree (or leaves one that `abandon --yes` removes).

### KI-92 — `cmru gate-snapshots` lists a snapshot as "retained" after its directory and Git registration are gone

**Status:** FIXED 2026-10-21 (branch `cmru-ki79-ext-20261021`, 6.2.1 batch). Found 2026-10-21: `cmru-gate-ad61a1146ae971f80547`.

**Observed.** After the 2026-10-20 cleanup removed the snapshot with `git worktree remove`, its workspace record remained and
`cmru gate-snapshots` kept listing it as `retained`, reason `cannot inspect CMRU gate snapshot <path>: [Errno 2] ...`.

**Mechanism.** `_judge_snapshot` ran `_validate_gate_snapshot_record`, whose first filesystem fact is `lstat(worktree_path)`; any
`OSError` (a missing directory included) became `retained`. One status therefore stood for four different conditions, so a
fully gone snapshot was reported as if something were still being kept. A check-is-only-as-strong-as-its-comparison defect.

**Fix.** `_worktree_presence` combines two independent facts, the directory (`lstat`) and Git's worktree registry
(including the record's branch, so a checkout seen under another mount namespace's path spelling is never called gone):

| condition | directory | Git registry | status |
|---|---|---|---|
| present | exists | registers the path | judged as before (lease, source, validation): `removable` / `retained` |
| stale | missing | no entry at the path and none on the branch | **`stale-record`** (removable: record, derived Assay state, leftover branch only if still at the recorded commit) |
| registered-missing | missing | registers the path (prunable) | `retained`: run `git worktree prune` after confirming |
| branch-elsewhere | not visible | lists the branch at another path | `retained`: possibly another namespace |
| unregistered | exists | does not register it | `retained`: inspect it |
| unreadable | cannot be inspected (not ENOENT) | any | `retained` with the OS error |

A stale record whose lease is live or unprovable is still `retained`. `cmru gate-snapshots --remove` (after `--dry-run`)
drops `stale-record` entries; it touches no worktree. Tests (`tests/test_gate_snapshots_cli.py`): the stale case is not
`retained` (controlled wrong: the old code fails all six new tests), dry-run changes nothing, remove is repeatable, a moved
leftover branch is kept, and each lookalike condition stays `retained` with its own reason. An existing assertion in
`tests/test_release_gate.py` now expects the more precise reason for the registered-but-missing case.



### KI-93 - `cmru build` of a project with a release gate fails `dirty-tree` on its own generated outputs

**Status:** OPEN. Found 2026-10-23 with `cmru build mdt-cockpit`.

**Observed.** The `prepare` step succeeded (the image built), then the `run-tests` step failed: `run-gate: refusing to judge a dirty tree ... has 6
uncommitted change(s)` (first: `mdt-cockpit/package-manifests-versioned/...`), lane `release` verdict `NOT_RUN`, exit 3. The 6 files are the
project's declared `commit_generated` outputs that `prepare` writes.

**Mechanism (suspected).** `cmru release` commits the prepared generated inputs before the gate (`prepare release inputs` commit,
`_commit_prepared_generated`); the isolated `cmru build` runs the same gate without that commit, so a gate lane with `clean_tree = true` always
sees a dirty tree for any project that generates committed files.

**Fix direction.** Make the build transaction commit the declared generated outputs in its worktree before judging (as release does), or run the
build's tests with the gate's clean-tree check scoped to the declared `commit_generated` paths; add a test with a project that generates a
committed file.


### KI-94 - cmru credentials: read the user's `gh` login instead of a second token in `cmru.secret.toml`

**Status:** FIXED 2026-10-23 (unreleased; breaking, ships as cmru 7.0.0). Operator decision superseding the `token_from` idea below:
a MANDATORY key `[github] token_source`, exactly `"gh"` or `"cmru"`, in the committed `[github]` table of `cmru.orchestration.toml` (or a
portable `cmru.toml`) - not in the secret file, because `gh` mode exists so that a worktree needs no secret file.
`"cmru"` = unchanged resolution (`GITHUB_PUSH_PAT`, `GITHUB_TOKEN`, then `cmru.secret.toml` + project overlay).
`"gh"` = stdout of `gh auth token --hostname github.com` run with a minimal environment (PATH, HOME, XDG/GH config and runtime dirs, locale;
never `GH_TOKEN`/`GITHUB_TOKEN`); no secret file is read and the environment PAT does not shadow the login. Missing/invalid `token_source`,
a missing `gh`, a non-zero exit, a timeout or an empty token are exit-2 configuration errors (the last ones with `gh auth login`, plus
`gh auth refresh -h github.com -s read:packages,write:packages,delete:packages` for GHCR); a `token_source` inside `cmru.secret.toml` is refused with a
pointer. The token flows through the unchanged reserved-credential path (`forge.github.token` -> protected runner env / private release
handoff; the transaction child never runs `gh`) and is never logged. The token is resolved LAZILY (first credential use, one cached lookup per process, failures cached too), so config-only commands need no login, and under `gh` it is NOT placed in the process environment (`run_project_step` injects it per step, best-effort). `cmru doctor` reports the active source without the value. No
scope pre-check via `gh api -i /user` was implemented (the 403 warnings on GHCR delete now carry the refresh hint instead).
`cmru init` scaffolds `token_source = "gh"`. Migration: add `token_source = "cmru"` to every `[github]` table (`docs/UPGRADING-7.0.md`).
Code: `config.py` (`_github`, `_gh_token`, `_load_repository_secrets`), `doctor.py`, `scaffold.py`; tests `tests/test_token_source.py`.

Original design note (superseded), raised 2026-10-23.

**Today.** `cmru.secret.toml` (root, gitignored) or `GITHUB_PUSH_PAT`/`GITHUB_TOKEN` in the environment carry a PAT used for git push, Releases and GHCR.
The same user already has `gh` logged in (`~/.config/gh/hosts.yml`, account `volkb79-2`), a different token with scopes `gist read:org repo workflow`: no
`read:packages`/`write:packages`, so `gh api` cannot read or manage GHCR packages (for example the package's linked repository). In a release worktree the
secret file has to be passed with `--secret-file` because the inferred path is advice only.

**Direction.** Resolve the credential in this order: `GITHUB_PUSH_PAT`/`GITHUB_TOKEN` env, then `cmru.secret.toml`, then `gh auth token --hostname github.com`
(per-user, so it works in every worktree without `--secret-file`). In `cmru.secret.toml` allow a pointer instead of a value, `[github] token_from = "gh"`.
The operator grants the packages scopes once with `gh auth refresh -h github.com -s read:packages,write:packages`; cmru checks the scopes it needs
(`gh api -i /user` -> `X-OAuth-Scopes`) and refuses with the exact refresh command when one is missing. The token stays inside the existing
reserved-credential handling (never in step env, logs or manifests). Trade-off to decide: the `gh` OAuth token carries the account's full `repo` scope, which a
fine-grained PAT limited to this repository would not.

### KI-95 - `cmru build` snapshotted `origin/main`, so branch and worktree builds silently built something else

**Status:** FIXED 2026-10-23 (unreleased). `cmru build` now builds the commit the invoking checkout or worktree is on (`git rev-parse HEAD`), pushed or not: a build never publishes, so it needs no remote-visible source, and a feature branch or release-candidate worktree builds as itself. `--from-origin-main` restores the old fetched-snapshot behaviour (with the ahead/behind checks). Uncommitted edits to the selected projects are still refused, and the refusal now names the escape hatch: `--allow-uncommitted` builds the committed state without them. Tests: `tests/test_cli_build_failure_boundaries_adversarial.py` (default source, no fetch, no ahead check; `--allow-uncommitted`; refusal text).


### KI-96 - the resolved GitHub token reaches every project step (both `token_source` modes)

**Status:** OPEN, optional hardening (filed 2026-10-23 from the review of KI-94/KI-95). Moving the token's ORIGIN to `gh` (KI-94) deliberately
did not change who sees it: `run_project_step` injects it into every step's protected environment, and release/build children get it over the
credential pipe, exactly as with a secret-file token. This is hygiene, not a boundary: any step can still run `gh` or `cmru` and read
`~/.config/gh/hosts.yml`.
**Proposed design (both modes).** Inject the token only into steps that declare they need it (`push`, steps with a registry `login`, steps listing
`GITHUB_PUSH_PAT` in `required_env`); projects whose other steps read it (for example `mdt-cockpit` and `modern-debian-tools-python-debug`
`prepare`, whose resolver/stager use the paginated Releases API) must declare `required_env` first; stop handing credentials to `build` children
unless a step needs them.


### KI-97 - `mirror_package_visibility` hard-fails the release for a brand-new GHCR package that is not visible yet

**Status:** FIXED 2026-10-27 (branch `fable-cmru-20261027`, unreleased). Design decision: the sync runs AFTER the image push
succeeded, so a hard failure there protects nothing and creates the dangerous recovery; it now degrades to the same non-fatal
`[WARN]` as the unsupported-API case (KI-01). `mirror_package_visibility(..., missing="warn")` (default) returns `None` and warns
with the cause and the one-time UI remediation (set visibility once, link the package to its repository) when the package is
still 404 after the retries, OR when the lookup is 401/403 (new typed `PackageLookupUnauthorized`; a brand-new package is
private and a token without `read:packages` cannot read it; the warning carries the `gh auth refresh` / PAT scope hint and the
retry loop stops at once). `missing="fail"` keeps the old hard failure for a project that requires the package to pre-exist.
Other lookup errors (5xx) still fail. `retries`/`delay` were already parameters; no environment knob was added. Every caller
in the estate (pwmcp, nyxloom, mdt-cockpit, modern-debian-tools-python-debug `build-push.py`) uses the defaults, so the pwmcp-ocr
first publish gets the tolerant path without a change on its side; pwmcp's documented manual recovery remains valid but should no
longer be needed. Tests: `tests/test_ghcr.py` (missing -> warn/None; `missing="fail"`; 403 -> warn + scope hint, no retries;
5xx still fails). Not addressed (KI-103): `repo_visibility()` and an unsupported `owner_type` still hard-fail at the same
post-push point.

Originally: OPEN (filed 2026-10-27 from the pwmcp OCR-sidecar release wiring review; nothing was run, this is read from `src/cmru/ghcr.py`).
`GitHubPackages.mirror_package_visibility` retries the package lookup `retries=6` times, `delay=5` s apart (about 25 s), and then calls `_fail(...)`
(`GHCR package <name> is not visible yet; cannot sync visibility`), which aborts the step. That is a HARD failure, unlike the non-fatal `[WARN]`
the same function logs when the visibility API is unsupported (KI-01). It bites the FIRST push of a package that did not exist before: pwmcp
now pushes a second image, `pwmcp-ocr`, in the same `build-push.py --push` step that syncs visibility for `GHCR_PACKAGE_NAMES=pwmcp,pwmcp-ocr`. A brand-new
package can be absent from the packages API for longer than 25 s, or can be created private so the lookup is not authorised for the token, and the
failure arrives AFTER both images were pushed and while the release transaction is mid-flight, where the only tempting recovery
(`cmru release --resume` without `--set-version`) is the one that caused the mistaken v1.0.0 release of 2026-09-08.
**Direction.** A package that cannot be found after the retries on a FIRST push should degrade to the same non-fatal `[WARN]` with the one-time UI
remediation (set the package public once, link it to the repository), because the image push itself succeeded; make `retries`/`delay`
configurable; and let a project distinguish "package must already exist" (hard) from "may be new" (warn). Until then pwmcp documents the manual
recovery (re-run ONLY the visibility sync; see pwmcp/README.md "First release of the OCR image").

### KI-98 - `cmru abandon` hard-refuses a release scope with no `git_tag` project (mdt-cockpit)

**Status:** FIXED 2026-10-27 (unreleased; tests in `tests/test_cli_abandon.py` `test_ki98_*`). Observed 2026-10-27 on mdt-cockpit candidate
`cmru-release-20261027_103450-mdt-cockpit-8b3px3` (worktree retained after a failed release): `Withheld ... reason: release scope has no usable Git tag prefix`.
**Mechanism.** `mdt-cockpit/cmru.toml` sets `git_tag=false`, so `_release_tag_prefixes_for_scope` returns `()`; `_abandon_locked` read that as "unusable"
(`if not tag_prefixes: raise`) although an empty set only means there are no tag refs to check. Further empty-prefix traps sat behind it:
(1) `transaction._tag_refs_for_prefixes(refs, ())` means ALL tags, so `abandon_workspace`'s post-confirmation recheck compared an empty expected snapshot with
every tag on origin and would have refused "origin release tags changed"; (2) the "untagged project can publish without a Git tag" guard refused every
scope containing an untagged project unconditionally, because nothing recorded whether an untagged publication had started (`write_release_result` runs only
AFTER `_run_untagged_project`); (3) the `outside_scope` tag-attempt check flags every attempt when the prefix set is empty, which is correct (a scope with no
tagged project must have no tag attempts) and is kept and pinned by a test.
**Fix.** The prefix refusal fires only when the scope contains a `git_tag=true` project that lacks a prefix. `abandon_workspace(release_tag_prefixes=...)`
now distinguishes `None` (all tags, legacy callers) from an empty sequence (none). Each transaction writes `<token>.untagged-publish.json` at start
(`start_untagged_publication_record`) and marks a project in it BEFORE `_run_untagged_project` (`mark_untagged_publication_started`); `abandon` treats an
untagged project as provably unpublished only when that record exists and names neither it nor a result for it. The record is written atomically and durably
(temp file, fsync, `os.replace`, directory fsync), is re-read after the confirmation and the abandon is refused if it changed, and is removed with the other
sidecars (`forget_release_scope`).
**Legacy transactions stay withheld.** `start_untagged_publication_record` runs BEFORE the progress seed and creates the record only for a brand-new branch
token: when a progress, result or tag-attempt/absence record already exists (an older cmru run, possibly resumed by this one, may have published an untagged
project without a trace) no record is created and `mark_untagged_publication_started` never creates one either. Pinned by the resume scenario test. A
`--no-build` untagged project promotes the source without any mark, so abandon also withholds when the candidate tip (when it differs from the base) is an
ancestor of origin/main or that cannot be ruled out; this makes the printed "origin/main is unchanged" true for every candidate an untagged scope can reach.
`or name in results` in the plan is kept as defence in depth: a result implies a mark in new code but not in a hand-edited or mixed-version record.
**Origin-only candidates.** `cmru-release-20261027_110937-mdt-cockpit-zn0uvi` needed no code change: the KI-35 path (`_abandon_remote_candidate`) never touches tag
prefixes and retires an origin-only branch whose commits are all in origin/main. "no exact managed CMRU build or release branch or worktree path named ..." is
what it prints when `git ls-remote` finds the branch absent from origin (already deleted or never pushed); pinned by `test_ki98_origin_only_candidate_branch_is_retired`.
**Not fixed here.** KI-91 (a failed `--dry-run` leaves a candidate with no scope record) is unchanged.

### KI-99 - R2 mutation campaign owed for the cmru 7.0.0 provisional release (operator waiver 2026-10-27)

**Status:** OPEN. The operator waived R2 for the cmru 7.0.0 release on 2026-10-27 ("release and deploy new cmru now without r2"), using the existing KI-79 mechanism (`gate-provisional`, window `>= 7.0.0`, `< 7.1.0`). Only the `mutation` lane is waived; every other gate must pass for the release to proceed. 7.0.0 therefore has no mutation evidence (marker `.assay/mutation-postponed-cmru.json` in the release gate evidence, release notes state it). KI-79 carries the mechanism and window.

**2026-10-29 evidence:** the 48-candidate diff-scoped `cmru-v7.1.0`-era to `cmru-v7.1.2` run is not a run against the exact `cmru-v7.0.0` tag and does not judge the whole 6.1.0-to-7.1.2 source. It cannot close this item. The whole-source plan and per-file risk order are recorded in `nyxloom-trove/reports/cmru-R2-diff-triage-20261029.md`; keep this item open until a decision determines whether a current-tip whole-source result supersedes the exact 7.0.0-tag obligation.
**Close when:** either one full-`gate` R2 run against the exact `cmru-v7.0.0` tag (prerequisites as in KI-79 Follow-up) is done and survivors are triaged, or an operator records that a later whole-source run supersedes the exact-tag obligation. The current 7.1.0-era to 7.1.2 diff run does neither. Deadline: before 7.2.0 (the guard refuses to defer it; 7.1.x was also waived by the operator on 2026-10-27, see KI-79) or the first release judged worth R2, whichever is first. Retain the chosen run's report.

### KI-100 - the 7.0.0 release's controller identity does not match the code that ran, and every attempt left orphan sidecars

**Status:** OPEN; severity: major (release evidence integrity), filed 2026-10-27 from the post-release review (`fable-cmru-20261027`).
**Observed.** All five 7.0.0 attempts (`cmru/logs/release-7.0.0*-2026-10-27_*.log`) print `CMRU release controller: version=6.2.2.dev100+gef92c96f6`
for BOTH the launcher and the transaction child; `ef92c96f6` is ~40 first-parent commits before the KI-98 merge (`02a8faaa3`). Yet the
successful r5 child wrote `.git/cmru-release-scopes/20261027_162346-cmru-ko6hmt.untagged-publish.json` at 16:24, a sidecar only KI-98 code
writes, and that file is the ONLY r5 sidecar left: the launcher's `forget_release_scope` removed every name it knew and not that one, i.e.
the launcher ran code that predates `d4d0feb00`. The installed venv `cmru` is a plain (non-editable) wheel and no `cmru.egg-info` exists in
the checkout, so the KI-67 shadowing explanation does not apply as filed. Either the bootstrap wheel's version metadata was stale relative
to its code (built with a wrong `git describe` input), or the child ran different code than the launcher while reporting the same identity.
Both break the claim the identity line makes (KI-11/KI-69). The retained failed attempts r3 (`...144853-cmru-ko4six`, no `.backup-pushed`)
and r4 (`...151917-cmru-z5jy98`) also kept full sidecar sets although their worktrees and branches are gone (removed outside `abandon`),
plus eight legacy `<12-hex>.{json,progress}` pairs from 2026-08-04/18.
**Direction.** (1) Have the operator keep the bootstrap wheel used for a self-release and compare its `RECORD`/`METADATA` with the
`wheel-sha256` printed (`0ca3790bc288...`); (2) make the identity line also print the sha256 of the IMPORTED `cmru` package directory at
run time (not only the wheel on disk), so a mismatch between metadata and code is visible; (3) `cmru worktrees` should list orphan sidecar
tokens (now retirable with `cmru abandon <branch>`, this branch) so they stop accumulating silently.

### KI-101 - `cmru cleanup` takes no release lock, so `--policy` can delete a tag the in-flight release just pushed

**Status:** OPEN; severity: major (only with concurrent use; nothing observed). Filed 2026-10-27.
**Mechanism.** `release`, `build` and `abandon` serialize on `transaction.release_lock`; the `cleanup` verb does not (`_dispatch` "cleanup").
`cleanup_project_releases_and_tags` deletes every `<prefix>-v*` tag "without a matching Release" (tag-only), and a release transaction pushes
its tag BEFORE the publish step creates the GitHub Release, so a `--policy` run in that window selects the brand-new tag. `--yes` or a
pre-captured plan then deletes it (the tag deletion is pinned to the previewed oid, which is the new tag's oid).
**Fix direction.** Take the release lock for the whole cleanup verb (preview through apply), and treat a versioned tag with no Release as
"unknown age, keep" when `max_age_days` is set. Until then the precondition "no `cmru release` in flight on the estate" is stated in
README.md ("cleanup"), docs/RELEASE-TRANSACTIONS.md ("Failure and retained candidate") and the packaged skill (2026-10-27).

### KI-102 - a `--dry-run --resume` commits prepared external-version inputs into the retained candidate it then calls "retained unchanged"

**Status:** FIXED 2026-11-04 (3e8b4712f): the production call of `_release_child` runs inside `_resumed_dry_run_leaves_candidate_tip_unchanged`, which restores the candidate tip (`git reset --hard` to the pre-run HEAD, on every exit path) after a `--dry-run --resume`; tests `tests/test_cmru1_bugfixes.py::test_ki102_*`. Filed 2026-10-27 from reading `_release_child` / `_prepare_dry_run_external_versions`; severity: minor.
A dry run of a project with an `external:` version strategy runs its `prepare` step and `_commit_prepared_generated` in the transaction
worktree. For a new candidate that worktree is disposable (and since KI-91 it is discarded on failure too), but with `--resume` it is the
retained candidate, whose tip then moves; the launcher afterwards prints `[DRY RUN] Existing release candidate ... was retained unchanged`.
A later real `--resume` replays that commit (the prepare output is deterministic, so this is cosmetic today).
**Fix direction.** Skip the commit on a resumed dry run (leave the prepared files uncommitted and restore them after the plan), or say
"retained with its prepared inputs committed" when it happened.

### KI-103 - the rest of the post-push GHCR visibility sync still hard-fails the release

**Status:** FIXED 2026-11-04 (3e8b4712f): in `missing="warn"` mode (the default) every API failure inside `mirror_package_visibility` (repository lookup, unsupported `owner_type`, 5xx package lookup, mismatching sync response) is caught as the new `GhcrApiError` and degraded to the KI-97 `[WARN]` plus UI remediation, returning `None`; `missing="fail"` and the direct accessors keep the hard failure. Tests: `tests/test_ghcr.py` (5xx, repo lookup, owner type). Original text: severity: minor, follow-up of KI-97. `GitHubPackages.repo_visibility()` (`_fail` on any HTTP >= 400, or a missing field)
and `_package_url` (unsupported `owner_type`) exit 1 from the same post-push position KI-97 fixed, and `mirror_package_visibility` still
fails on a 5xx lookup. Degrade `repo_visibility` failures to the same warning (the push succeeded; visibility can be set once in the UI),
or move the repository lookup BEFORE the push so a credential/config problem stops the step while nothing has happened.

### KI-104 - `cmru gate-snapshots` cannot select one snapshot by name

**Status:** OPEN; severity: minor. `cmru gate-snapshots --remove` acts on every snapshot judged removable; there is no `NAME` argument,
so the operator cannot retire one `cmru-gate-<id>` (three are retained in the estate checkout today) without accepting the whole
removable set. `cmru abandon <cmru-gate-...>` now refuses with a pointer at this verb (this branch). Add an optional exact `BRANCH|PATH`
argument with the same proofs as the bulk path.

### KI-105 - `cleanup --policy` and `cleanup --remove-assets` select releases with two different grammars

**Status:** DOCUMENTED 2026-11-04 (fix-cmru-h): `docs/CONSUMERS.md` ("Running configured steps and previewing cleanup") has a table that
contrasts the two grammars and states that `max_age_days` is `--policy`-only, and the README cleanup paragraph says the same. Behaviour
is unchanged: honouring `max_age_days` as the default `AGE` for `--remove-assets` stays a design option, not a defect.
Original: OPEN; severity: minor, documentation/design. `--policy` selects per PROJECT by `<prefix>-v*` and keeps `keep_release_tags`,
`<prefix>-latest` and (since this branch) Releases inside `[cleanup] max_age_days`; `--remove-assets AGE` selects estate-wide by
`release_tag_prefixes` (where `"*"` means all) and the CLI age, ignoring `max_age_days`. Before this branch `max_age_days` was parsed
(positive-integer validation in `config.py`) and used by NOTHING: the estate `[cleanup]` table has no such key, so `cmru cleanup --policy
--yes` would have deleted every versioned Release of every project except the three `-latest` pointers. The key now protects `--policy`;
`--remove-assets` should either honour it as the default `AGE` or the SPEC should say it is `--policy`-only. Tag-only refs (a versioned tag
with no Release) have no publication time and are still deleted by `--policy` regardless of the window (see KI-101).

### KI-106 - the fixed 600 s mutation candidate timeout can record a false kill under host load

**Status:** FIXED 2026-11-04 (60eb2bc13): candidates run under `max(configured, 2 x measured control seconds)`
(`candidate_timeout_seconds`, recorded in the evidence). The "false kill" half was already stale: a timed-out candidate is
`crashed`/`timeout` (`_candidate_result`), never `killed`, pinned by `test_timeout_is_inconclusive_and_cannot_count_as_a_kill`.
Original report: severity: minor, correctness under contention. The mutation lane gives the known-good control and every candidate
the same fixed `--timeout-seconds 600`. A slow control fails loudly, but a SURVIVING mutant runs the whole suite and, if host
contention stretches it past the cap, is recorded as a killed mutant: a false kill. **Fix:** derive each candidate's timeout from the
control duration measured in the same run (for example `max(600, 2 x control)`), and record a candidate timeout that coincides with
measured pressure as inconclusive rather than killed.

### KI-107 — the coverage canary's control fixture omits an import-time test input

**Status:** FIXED 2026-11-03 (this branch); severity: minor, release-gate correctness. `cmru release cmru --set-version 7.1.3`
reported that the known-good control failed while collecting `test_tester_image_cli_extended_identity.py`: its module-level
`STACK` assignment reads `wings-patchstack/stack.conf` before pytest applies the module skip marker. The canary copied only a
sparse tracked fixture and omitted that file, so the control did not test the known-good suite. The failed run also left
`.assay/coverage-canary-cmru.control.log` beside the declared evidence, producing a second snapshot refusal.

**Fix.** Add the stack configuration to the declared suite-collection inputs, use the fixture's shared pathspec function in both
copying and closure checks, and check module-level root reads even in skip-guarded test modules. Failed-control output is streamed
in full to stderr and retained in the lane log; no temporary control-log copy is written. A new run removes any legacy adjacent log before starting. Tests pin both the
missing-input refusal and the absence of a stray `.assay` log (`tests/test_project_fixture.py`).

### KI-108 — the coverage-canary control log disappears with disposable gate containers

**Status:** FIXED 2026-11-03 (this branch); severity: minor, release-gate diagnostics. A red known-good control wrote its full output to a
temporary file and named that path in the error. In a tester-unified command lane the file is under the container's `/tmp`, which is
removed when the lane exits; the retained lane log contained only the bounded failure excerpt, losing the control's full collection or
test output.

**Fix.** Initially stream the complete output to stderr as well as keeping the temporary copy. KI-110 removed that unnamed copy; the
refusal now points only to the complete output above in the lane log. The focused test asserts complete stderr and the absence of any
`cmru-coverage-canary-*.control.log` (`tests/test_project_fixture.py`).

## KI-109 — a cmru minor release cannot pass its own release gate while KI-79 (R2 postponement) is the only mutation evidence

**Status:** FIXED 2026-11-03. The release gate authorizes the R2 postponement only for patch lines below 7.2.0, so `cmru release cmru`
with a minor bump (cmru proposed 7.2.0 from the commit types) is refused in `gate-provisional`. 7.1.3 was released as a patch instead.
`cmru release --dry-run` now calls the gate's own KI-79 validator for the planned version before creating a candidate worktree and exits 4 with a remedy if the gate would refuse it, but only when `cmru.toml`'s run-tests step runs `gate-provisional`; with the full `gate` configured the row is `SKIPPED`. The KI-79 window is unchanged: run the full `gate` lane for a version outside it, or widen the window only through a recorded operator decision.

**2026-11-04 operator decision (window widened for 7.2.x):** R2 mutation campaigns stay waived for releases and run later with `--jobs` on the scratch host (standing since 2026-10-27; extended to assay by decision D1 on 2026-11-04). cmru 7.2.0 (minor, from the `feat` KI-108 content) could not pass `gate-provisional`, so `POSTPONEMENT_RELEASE_VERSIONS["KI-79"]` gained `>= 7.2.0`, `< 7.3.0`; 7.3.0, 8.0.0 and everything else still refuse (tests in `tests/test_release_gate_provisional.py`). The dry-run precondition reads the same table through the gate's validator; `tests/test_release_gate_preconditions.py` fails if the two diverge. **Closes when:** one full R2 (`--jobs auto` on <host>) over the 7.2 content is done and survivors triaged; at the latest before 7.3.0.

## KI-110 — the canary leaves an unnamed temporary copy of a red control log

**Status:** FIXED 2026-11-03 (filed during KI-108 review; severity P3). `tools/coverage_canary.py` no longer writes a temporary copy of the
red control's full output. It already streams that output to stderr, so the lane log is the retained record; the focused test verifies no
`cmru-coverage-canary-*.control.log` is left behind.

## KI-111 — the release dry-run does not exercise the gate preconditions that failed the first three cmru release attempts

**Status:** FIXED 2026-11-03. Before any release worktree is created, `cmru release --dry-run` checks the planned version with the gate's
KI-79 validator (only when `cmru.toml`'s run-tests step runs `gate-provisional`; otherwise that row is `SKIPPED`), verifies the selected
tester image's Run-Gate version and wheel digest through the release gate's own identity preflight (it inspects the image and downloads the
published Run-Gate release sidecar and wheel from GitHub to compare digests, so it needs network access; Docker-unavailable is explicitly
`SKIPPED`, a GitHub outage is a `FAIL` with a restore-access remedy), and compares the bootstrap guide with the latest stable Run-Gate
changelog version. The bootstrap check shares its parser with the zero-release sequence test. Any failed check prints a remedy and exits 4
without creating a workspace; widening the waiver window remains an operator decision, not part of this fix.

## KI-112 — installer features for pinned-wheel stacks: `installer render|check`, `stable_dir`, `stub_launchers`, installer self-copy, wizard questions (CMRU-INST62)

**Status:** FIXED on branch `finish-cmru-1-20261104` (rebased from `cmru-inst62`, 2026-10-07 work; PENDING merge and release; a `feat`, so it needs a minor release and therefore the full `gate`, not `gate-provisional`: the KI-79 R2 waiver covers patch lines below 7.2.0 only, see KI-109).
The first stack consumer of the generated `get.py` (a pinned-ciu wheel stack) needs what the generic installer lacked: (1) a verb named `installer` with a drift check (`get-py` stays as a deprecated alias that prints one `[WARN]`); (2) a stable stack folder, because ciu derives INSTANCE_ID from the physical path and a `releases/<ver>/` folder would orphan data and secrets on every update (`[project.installer] stable_dir`, synced from the active release's manifest after every install/update/rollback with a local-modification guard and full undo); (3) `stub_launchers`; (4) installer self-copy to `<root>/bin/<project>-installer`; (5) `[[project.installer.questions]]` prompts with `--unattended [--answers FILE]`. Contract: SPEC S6.18-S6.21; oracle `tests/test_installer_inst62.py`; per-feature plants in `nyxloom-trove/reports/CMRU-INST62-REPORT.md`. (This entry replaces the original draft's KI-69 id, which main later assigned to the release-identity fix.)
<!-- Id note (2026-11-04): KI-112 exists on branch finish-cmru-1-20261104 (not on main). The ids below start at KI-113. -->

## KI-113 — build handler option `build_contexts`: named OCI-layout or digest-pinned image contexts for local bases

**Status:** OPEN. Filed 2026-11-04. Fix-level change, can ride a patch release.

**Problem.** `cmru/build-initial-standalone.sh:312,320` builds tester-base and wheel-builder through the docker driver, bypassing the governed
`mdt-managed` builder, because a remote builder cannot see dockerd's image store and a local base is a mutable tag (mdt-cockpit MDT-056,
tester-base TB-11/TB-14).

**Decision record (operator, 2026-11-04).** `mdt-managed` is the only builder; local bases are passed as OCI-layout build contexts pinned by
digest. The bypass stays only for the fresh-host bootstrap, written as `--builder default`, never selected by an environment variable.

**Design.** An optional `build_contexts` table in a build step of `cmru.toml`/orchestration: `name = "oci-layout://<repo-relative-dir>@sha256:<digest>"`
or `"docker-image://<registry>@sha256:<digest>"`. Nothing else is accepted (no tags, no absolute paths, no `..`; the digest is mandatory). The
build handler emits `--build-context <name>=<value>` after resolving the layout directory relative to the project root and verifying that its
index digest equals the pinned one before the build starts. The digest enters the build identity recorded for the step. The bootstrap script keeps its
documented bypass, spelled `--builder default`.

**Acceptance criteria.**

- Handler tests: accepted forms produce the exact flags; a tag, an absolute path, `..` or a missing digest is refused with a message naming the
  field; a layout whose digest differs is refused before any build.
- The release dry-run shows the contexts in the plan; the recorded identity includes the digests.
- **Non-mdt path (operator criterion, 2026-11-04).** The option works with any buildx builder accepting named contexts and with no mdt tooling;
  a test checks the argument construction without `mdt-managed`.

**Test plan.** Unit tests of the handler; a dry-run test; one live build on the tester chain through MDT-056's pilot.

**Dependencies and order.** Package 4 of MDT-056 (after tester-chain pilot TB-14, wheel-builder and srdm).

## KI-114 — tester-gate launches the lane as the checkout owner with a generated passwd/group overlay (lane-uid phase 3)

**Status:** OPEN. Filed 2026-11-04.

**Problem.** `tester_gate.py` relies on the uid baked into tester-unified (uid 1003; `tester_gate.py:855-859` and the launch verification), so
a cmru tester gate on a host whose checkout owner is another uid hits the RG-150 failure class (git "dubious ownership", `.run-gate/`
permission denied, cowtree owner check).

**Decision record (operator, 2026-11-04, binding).** Lanes run as the checkout owner with a generated read-only passwd/group overlay, a per-lane HOME and
a read-only tester venv; the baked uid 1003 rule retires. This is phase 3; phase 1 is run-gate RG-151, phase 2 tester-base TB-13.

**Design.** `tester-gate` resolves uid:gid by `stat` of the worktree root, refuses uid 0, writes the same overlay as run-gate RG-151 (the
contract is documented once in `tester-unified/docs/CONSUMERS.md`; cmru carries its own small helper, not an import of run-gate internals),
passes `--user` and a per-lane HOME/XDG, and keeps its other launch guards (cgroup parent, digest-pinned image). Docker lanes derive the socket gid
by `stat` of the mounted socket.

**Acceptance criteria.**

- Helper and command-construction tests with a fake `stat`; the launch-verification no longer expects 1003 but the resolved owner.
- Live on a scratch host with a non-1003 owner: the cmru release gate's tester-gate steps pass.
- **Non-mdt path.** On a plain host or non-mdt devcontainer the uid is the user's own, the docker gid comes from the mounted socket, and no mdt group
  or path is required (test with fakes).

## KI-115 — `tarball-publish` cannot publish a multi-variant release; `publish_versioned_variants` has no handler

**Status:** FIXED 2026-11-04 on branch `fix-cmruki115-20261104c` (pending merge and cmru 7.2.0). Filed 2026-11-04 (found packaging tls-edge with per-interpreter wheels).

**Implemented.** `cmru handler tarball-publish --variant NAME[=LABEL]` (repeatable; `--asset-suffix`, default `.tar.xz`; release-level `--extra-asset`).
`--glob` selects the candidate pool (retained record or `<cwd>/dist`); every declared variant must be exactly one file named
`<prefix>-v<version>-<NAME><suffix>` and no other match is allowed, so a missing, stale (another version), undeclared or duplicate file refuses the
whole publish before any upload. `publish_versioned_variants` gained `extra_assets`, the retained-record guards of `publish_versioned`
(`require_existing_targets`, `latest_pointer_recreate`, `expected_tag_commit`), up-front refusal of duplicate/missing/colliding inputs, and
`verify_assets` (the versioned release's assets are re-read before `<prefix>-latest` moves). GitHub cannot write a release atomically; a failed
upload leaves an incomplete versioned release but never a moved pointer, and the idempotent re-run completes it. tls-edge now publishes through
the handler (`scripts/publish-variants.py` removed; `dist/get.py` is a release asset). Tests: `tests/test_tarball_variants_publish.py` (handler with
a fake GitHub client, keystone guards, and a real-git `cmru release` end to end), tls-edge `tests/test_release_config.py`.

**Problem.** `[[project.variants]]` (S-REL.6) and `publish_versioned_variants` exist, `get.py --variant` selects an asset, but
`cmd_tarball_publish` accepts exactly one retained tarball and no handler calls the variants keystone. A project with platform wheels in its
bundle (tls-edge: MarkupSafe and PyYAML for cp313 and cp314) has to carry a project script that calls the keystone directly, and that script
cannot honour a retained build-output record (`CMRU_BUILD_OUTPUT_ROOT`).

**Design.** `cmru handler tarball-publish --variants` (glob per variant resolved by `find_artifact(..., variant=...)`): validates every
variant file against the retained build-output record exactly as the single-asset path does, stages copies, and calls
`publish_versioned_variants` with the curated release notes.

**Acceptance criteria.**

- End-to-end test with a fake GitHub host: two variants publish under one tag with sidecars and a `latest.json` listing both; a missing
  variant file or one outside the retained record is refused before any upload.
- tls-edge replaces `scripts/publish-variants.py` with the handler and its retained-output path works.
- **Non-mdt path.** Pure fakes, no devcontainer.

**Dependencies and order.** After RG-151 and TB-13; parallel with assay B211. Then run-gate RG-153.

## KI-116 - the release log tee scope's unguarded `sys.stdout.flush()` could skip the descriptor restore and mask the in-flight exception

**Status:** FIXED 2026-11-04 (3e8b4712f); severity: minor. (The bug-fix program called this "KI-112"; that id is the installer-features entry, so it is filed as KI-115.)
`_native_release_logging_scope` flushed `sys.stdout`/`sys.stderr` before `os.dup2` restored fd 1/2. A `BrokenPipeError` from the flush skipped the
restore (leaving the tee attached) and replaced the exception already in flight. The flush is now guarded: both descriptors are always restored,
the flush failure is attached as a note to the in-flight exception, or raised after the restore when nothing else is in flight.
Tests: `tests/test_cmru1_bugfixes.py::test_tee_flush_broken_pipe_*` (subprocess with a stdout whose flush raises `BrokenPipeError`).

## KI-117 - `cleanup.ghcr_packages = ["*"]` selected every GHCR package of the account and deleted old versions of all of them

**Status:** FIXED 2026-11-05 (cmru-4 package; commit hash in the report); severity: high (cross-repository data loss). Origin: dstdns adoption memo V1.
`cleanup_ghcr` expanded `"*"` through `list_container_packages`, which is owner-wide, so a second repository publishing images under the
same account (dstdns) would have lost old versions of its images to vbpub's cleanup. Fix (operator decision 2026-11-05): `"*"` now resolves via `resolve_ghcr_wildcard_packages` to the packages GitHub links to the configured
`github.owner/github.repo` (package record `repository.full_name`), and only when a configured project declares an `oci-image` artifact. Foreign
packages and packages without a repository link are never selected (unlinked ones are skipped with a warning; name them explicitly). When cmru has no
resolvable publishing project (not started inside the repository) the wildcard is refused with an actionable `ValueError`, before any request, in dry-run
and real mode. Explicit names are unchanged and may be mixed with `"*"`. `remove_assets` passes the loaded project configs and repo to `cleanup_ghcr`.
SPEC S2.5, CONSUMERS and README updated; vbpub's root config keeps `"*"`.
Tests: `tests/test_cleanup_ghcr_scope.py` (fake listing with a foreign package and an unlinked one; dry-run and real mode never touch them; refusal without publishing projects or repo).
Residual: packages not linked to the repository on GitHub are not covered by the wildcard.

## KI-118 - `project.version.exclude_paths`: let doc-only / evidence-only commits not count as project changes

**Status:** FIXED 2026-11-05 on branch `rigor-c13-20261105` (rigor package C-3; commit hash in [rigor-c13-REPORT.md](docs/evidence/rigor-c13-REPORT.md); unreleased). **Re-scoped** by the rigor-evidence design memo (`RIGOR-EVIDENCE-DESIGN-MEMO-2026-11-05.md` sections 5.4, 7.5, 8): in addition to `project.version.exclude_paths`, the project's own `rigor/` directory and `RIGOR.md` are ALWAYS ignored by change detection and generated-note collection (anchored to the project directory, so a source package that happens to be called `rigor` deeper in the tree still counts), so `chore(rigor): ...` record commits never make a project changed. Implemented in `version.project_change_excludes` (used by `detect_changed_projects` and `changelog._generated_exclusions`); config validation in `config._version_exclude_paths`; tests `tests/test_exclude_paths_rigor_ki118.py`. Original severity: minor (quality of `cmru status`). Origin: dstdns adoption memo V2.
A repository-root project (dstdns) watches the whole tree (`watch_paths = [cwd] + project.version.paths`, `cli.py` ~811-815), so a commit touching only
`docs/`, `nyxloom-trove/` or `rigor/` makes `cmru status` report the project changed and a release due.
Implement: new optional `project.version.exclude_paths = [..]` (project-relative; same validation as `paths`: no `..`, no absolute paths; globs via the
existing path-match helper, `docs/` means the subtree). Change detection (S12.2 `status`, release-needed, version-bump classification, commit-subject
collection for CHANGES) drops files under any excluded path before deciding "changed"; a commit touching only excluded paths is "unchanged" and is not listed
in generated notes. Excludes never remove a path that is also in `paths` explicitly (config error: ambiguous). Always-ignored release-control files (CHANGES.md,
`rigor/`) stay ignored without configuration. Schema: `config.py` project-version parser (~578-608), `docs/SPEC.md` S12.2, CONSUMERS.md reference.
Oracle tests: (1) docs-only commit since last tag -> status "unchanged"; (2) docs + src commit -> changed; (3) exclude overlapping an explicit watch path -> config error;
(4) `..`/absolute -> config error; (5) release range notes omit docs-only commits.

## KI-119 - version checks for files pinned from the vbpub repository (cross-repository providers, S15)

**Status:** OPEN; severity: enhancement. Origin: dstdns adoption memo V3.
A consumer repository vendors artifacts released by vbpub (dstdns: assay pyz, bundled ciu wheel) and today only hand-written tests
(`test_assay_pin_integrity.py`, `.assay-inbox`) check them. Implement S15-style cross-repository providers in `cmru versions`/`cmru.orchestration.toml`:
`provider = {github = "volkb79-2/vbpub", prefix = "assay-v"}` plus a pinned file declaration (`path`, expected version, expected sha256 or asset name).
`cmru versions check` then verifies (a) integrity: the pinned file's sha256 equals the provider release asset's recorded digest; (b) authenticity: the release
exists on the provider, its tag is reachable, signature/manifest checked when the provider publishes one; (c) freshness: report the newest provider release and
flag the pin as stale beyond a configurable `max_behind` (releases) with the existing age-window semantic (no age window for first-party tools, D-672).
Resolution reads only the provider's public Releases API (token optional); offline mode uses the recorded `versions/` snapshot. Oracle tests: fake provider
listing; tampered file fails integrity; unknown tag fails authenticity; newer release reports stale; offline snapshot path never touches the network.
`depends_on = []` in the consumer stays valid (providers are not orchestration dependencies).

## KI-120 - generic `cmru rigor` verb: per-release rigor evidence records

**Status:** SUPERSEDED 2026-11-05 by the rigor-evidence design (`RIGOR-EVIDENCE-DESIGN-MEMO-2026-11-05.md`, sections 2.4 and 8): the record is owned by a new `libraries/rigor-record` tool (URN `urn:vbpub:rigor-record:1`), written by `rigor-record sync` from a release asset, not by a cmru verb and not by a commit appended to the promote push. cmru keeps only the optional `[project.release].record_step` (rigor C-1, implemented on branch `rigor-c13-20261105`: S-REL.4c, no `cmru rigor` verb, no schema knowledge), the body-handler appendix and asset upload (C-2, implemented 2026-11-05 on branch `rigor-c2-20261105`, stacked on `rigor-c13-20261105`: `cmru/rigor_publish.py`, S-REL.4c, tests `tests/test_rigor_publish_c2.py`; unreleased) and the always-ignored `rigor/` + `RIGOR.md` paths (C-3, in KI-118). Kept from this entry: per-tag file plus index, digests instead of evidence bytes, an offline `check`, change-detection ignore. The text below is the historical proposal; do not implement it. Original: enhancement (blocks dstdns P12). Origin: dstdns adoption memo V4 and section 5 (`DSTDNS-CMRU-ADOPTION-MEMO-2026-11-05.md`).
Goal: for any release and for `main` at any moment, show which rigor levels completed, on which commit, with which tool versions/gate configuration, and what is
waived or pending, without reconstructing it from logs or the 10-run-capped `.run-gate/history.json`. Serves every vbpub tool and dstdns.
Verbs: `cmru rigor record <project> --tag <tag> --level R0|R1|R3|R2|staging|promotion --from <evidence-json>` writes/updates `<project-dir>/rigor/<tag>.json`
and regenerates `<project-dir>/rigor/index.json`; `cmru rigor show [<project>] [--json]` prints current guarantees; `cmru rigor check` (offline, usable in tests)
verifies: schema validity, every local `<prefix>*` tag has a record, the index matches the newest tag, no record claims a level whose verdict hash is missing.
Schema `urn:cmru:rigor-record:1`: `project`, `release{tag,version,commit,published_at,artifacts{name:sha256}}`, `tools{cmru,run-gate,ciu,cgprofile_daemon,assay{version,pyz_sha256,verdict_schema},test_runner_image}`,
`config{file:sha256}`, `levels{R0,R1,R3,R2,...}` each `status` (pass | pass-with-waivers | waived | pending | running | survivors | superseded | partial) plus level specifics
(lanes/verdict hashes, components, waivers with `expires_before`, canaries, R2 host/base_watermark/lanes_run/survivors/fixed_in/evidence_asset), `review{path,verdict}`,
`staging{host:{...}}`, `promotion{stable,at,commit}`. `rigor/index.json`: `latest`, `stable`, per-release one-line summary (highest completed level per component, R2 status).
Evidence bytes are never committed; verdicts ship as release assets (`rigor.json`, later `...-r2-evidence.tar.xz`) and the record holds only their sha256.
Placement: `rigor/` joins the release-control files ignored by S12.2 change detection (recording never marks a project changed). R0/R1/R3 run after the tagged commit,
so cmru writes the record as a release asset bound to the tag and appends it as a commit to the promote push; later levels (R2, staging, promotion) are ordinary
`chore(rigor):` commits made by the same verb. Oracle tests: schema validation, record/index regeneration idempotent, `check` fails on missing record, missing tag
record, stale index, and a claimed level without verdict hash; `record` never commits evidence bytes. Docs: SPEC section, CONSUMERS reference, the cmru-cli skill.

## KI-121 - Docker Hub request economy for `cmru versions resolve` (OCI): newest-first scan, 429 handling, resume

**Status:** PARTIALLY FIXED 2026-11-05 (branch `cmru-hub-economy-20261105`); the remaining parts are KI-122..KI-124. Origin: dstdns P3 resolved 21 docker.io targets and
exhausted Hub's budget (anonymous 100 manifest GETs per 3600 s per IP, authenticated 200) after about 4 targets: cmru fetched the index and every per-platform child
manifest of every matching tag, and the first HTTP 429 aborted the whole resolve with nothing saved.

**Design (decided).**
1. Candidate filtering before manifest fetches: for a target with exactly one source, an OCI source and `mode = "single"`, `candidates()` receives the age cutoff;
   matching tags (template, constraint) are sorted newest-first by SemVer key, grouped by equal key, and examined one group at a time until a group has a tag at or
   older than the cutoff. Selection (`max` by version key over the eligible pool) is unchanged, so the result equals the full scan's. Aligned multi-source targets and
   exact overrides keep the full scan (an aligned target needs the intersection; overrides fetch one version).
2. HEAD: NOT implemented. Docker Hub's manifest responses carry no `Last-Modified`, so age comes from child manifests/config blobs that need GET; HEAD would only
   save the digest. Verification attempt 2026-11-05: all HEADs from the controller IP returned 429 with `ratelimit-remaining: 0;w=3600` while the IP was exhausted
   (a HEAD cannot be told apart from a GET in that state, so "HEAD is not counted" stays unverified here); `tags/list` returned 200 in the same state (consistent with
   being unmetered); no `Retry-After` header was sent, only `ratelimit-limit`/`ratelimit-remaining` (with `;w=3600`) and `x-ratelimit-*`. See KI-124.
3. 429: `RegistryRateLimitedError` (carries `retry_after`, `window`) from both request paths. `_OCIClient._authorized_request` retries up to 3 times when `Retry-After`
   is at most 60 s; otherwise it is raised at once (sleeping a pull window inside a command looks like a hang). `versions` maps it to `VersionsRateLimitedError`, CLI exit
   code **5** (`exit_codes.RATE_LIMITED`; 3 remains "registry unavailable"). `resolve` writes each finished target to a resume file
   (`$XDG_CACHE_HOME/cmru/versions-resume-<sha256(config path)[:16]>.json`, outside the repository; keyed by owner + target id; fingerprint = declaration without its
   `resolved` block + age window + owner; 24 h TTL; best-effort writes) and the rerun reuses valid entries; a completed non-dry-run resolve deletes the file; `check` never reads it.
Tests: `tests/test_versions_rate_limit.py` (100% line+branch on the changed code). Docs: `docs/CONSUMERS.md` versions section.

## KI-122 - `cmru versions resolve`: resolve a subset of targets (`--target ID`, repeatable) and an optional per-run request budget

**Status:** FIXED in this wave (2026-12-05). `versions_cli()` accepts repeatable `--target ID` options that filter TARGET IDs inside the positional project selection and rejects unknown IDs with the selected projects' valid IDs. `--request-budget N` counts both registry request chokepoints; when the ceiling interrupts resolution, the command exits 5, prints per-target request/reuse progress, and preserves resumable entries at the per-config cache path. The module-level budget is explicitly one process and one resolve; `reset_request_state()` and the CLI `finally` block clear it between resolves, while the autouse `_reset_registry_request_state` fixture isolates tests. Code: `src/cmru/versions.py` and `src/cmru/version_registry.py`. Tests: `tests/test_versions.py::test_versions_resolve_target_option_selects_only_named_target`, `::test_versions_resolve_repeated_target_options_select_the_union`, `::test_versions_resolve_unknown_target_lists_valid_ids_and_exits_two`, `::test_versions_request_budget_stops_keeps_resume_and_rerun_reuses_entries`, `::test_versions_request_budget_reports_progress_for_each_target_started`; `tests/test_versions_rate_limit.py::test_request_budget_counts_plain_and_authorized_request_chokepoints`.

## KI-123 - OCI tag listing aborts at `MAX_REGISTRY_ITEMS` (5000) tags

**Status:** FIXED IN THIS BRANCH (filed as OPEN, severity minor; raised to **blocking for the operator decision of 2026-12-04**, see below). `otel/opentelemetry-collector-contrib` lists more than 5000 tags and the whole resolve aborts. The cap on the resolve path is now a documented hard ceiling on the target template's MATCHES, not on raw tags: `_OCIClient.iter_pages()` yields raw pages and the OCI scan (`_collect_oci_matches`) filters each page against the template and constraint as it arrives, so the raw list is never accumulated. `version_registry.MAX_OCI_TAG_MATCHES` is that one ceiling; the duplicate "too many matching tags" check in the old `oci_candidates` is gone. `oci_matching_tag_count()` exposes the same count without fetching manifests, so the age-window refusal (KI-230) can decide whether recommending SemVer is honest. Paging safety is unchanged (100-page limit, `last=`/origin/path comparison, redirect-origin refusal, empty-list error). `_OCIClient.tag_list()` still exists for an unfiltered caller and keeps its own `MAX_REGISTRY_ITEMS` guard on raw tags; it is not on the resolve path. Commit `bb38ecaeb`, tests in `tests/test_versions.py` and `tests/test_versions_rate_limit.py`, cmru lane `r0-r1` PASS bound to `4c77247b3`.

**Operator decision 2026-12-04 (implemented in `bb38ecaeb`).** The chosen fix is the page-time filter: filter each
page against the target's template and constraint, count only matches, keep a documented hard
ceiling on matches. Measured for the motivating case: `docker.io/library/node` lists **9357** tags
(10 pages at `n=1000`), while its `{version}-slim` / `>=26,<27` match set is a few dozen, so the
ceiling never trips. Two supporting facts, both measured 2026-12-04:

- The OCI `tags/list` spec has no ordering, only a `last=` cursor, so a template-filtered page
  cannot be assumed newest-first.
- Docker Hub's v1 API *does* sort: `?ordering=last_updated` returns newest first, `?ordering=-last_updated`
  oldest first, and `?name=<substr>` narrows the set (2898 of 9357 for `name=slim`). That makes an
  optional Hub-only newest-first scan possible, after which an age-eligible match can stop the scan
  after the first page instead of paging all 9357. This is an optimisation, not part of the unblock.

Why it blocks: `nyxloom/cmru.toml` must move `oci.node-agent` off the forever-moving `26-slim`
literal onto SemVer selection (`tag = "{version}-slim"`, `constraint = ">=26,<27"`) so it tracks
the moving 26 line with vetted releases — the operator's decision D1 of 2026-12-04
(`.controller-state/PROGRAM-2026-11-24/DECISIONS-versions-age-window-2026-12-04.md`). Today that
declaration refuses with `OCI registry listed more than 5000 tags for library/node` (reproduced
2026-12-04 with cmru 7.5.0 through `cmru.version_registry.oci_candidates`).

## KI-124 - OCI scan follow-ups: HEAD evidence, aligned targets, per-tag evidence cache

**Status:** OPEN; severity: enhancement. (a) DISPROVED by 2026-12-05 measurements: HEAD and GET manifest requests both decrement Docker Hub's same 100/hour bucket, so HEAD does not save pull-metered requests and is not a replacement for the existing GET evidence path. (b) Aligned (multi-source) targets still examine every matching tag; stop early when
the other sources' pools bound the candidates. (c) Cache per-tag age evidence (immutable once published) across runs, keyed by image + digest, so a rerun never refetches a settled tag.
(d) Skip platform children when the index annotations already carry `org.opencontainers.image.created`.

## KI-125 - a pre-release-only PyPI package aborts the whole resolve instead of skipping/allowing the target

**Status:** OPEN; severity: minor. `opentelemetry-instrumentation-*` publish only `0.NNbN` pre-releases, which cmru excludes, so the target fails with "no age-eligible version"
and stops the project's resolve. Wanted: per-target `allow_prerelease = true`, or a documented skip that leaves the package unconstrained. Also check (dstdns P3 finding B) whether
`versions init` ignores extras (`sqlalchemy[asyncio]` -> greenlet not guaranteed in constraints.txt) and (finding D) the ~865-line `[...resolved]` diff noise written into a hand-maintained `cmru.toml`.

## KI-126 - `bundle.toml` cannot build a per-interpreter bundle, so every variant consumer hand-rolls its tarball builder

**Status:** CLOSED 2026-11-14 (implemented 2026-11-05 on branch `cmru-ki126-20261105`, released in cmru 7.3.1; the netcup-api-filter canary build with cmru 7.3.1 was EQUIVALENT to its old builder, see **Acceptance evidence** under KI-162). That evidence covers naf only. Original status: implemented, acceptance (naf/tls-edge deleting their builders) open until the canary. Decisions where the plan was open: (1) `run_bundle(..., variant=)` takes the declared `VariantConfig` object, `build_arg` is the interpreter version (no new `python_version` key); (2) `[exec].env` is a TABLE mapping `root`/`container` to env-var NAMES (the plan said "a list"); (3) a `[manifest]` table (name, default `manifest.json`) opts the manifest in, because writing it unconditionally would change the legacy archive; project and tag come from the handler (`project` name, `version_to_tag(prefix, $version_env)`); (4) cleanup has two modes: a no-variant legacy build removes the whole `dist_dir`, while each variant build removes only `bundle_dir`, `client_dir` and its own archive, preserving sibling variant archives (including during a named rebuild); (5) with an exec prefix, paths are project-root-relative and the stage command runs from `{root}` (otherwise from the bundle dir); a path outside `project_root` is refused before cleanup; (6) vendor destinations and manifest names matching archive hard-excludes are refused, and the manifest also refuses a tree holding excluded files (else the manifest would list files the tarball lacks); (7) runner inputs, interpreter arguments, archive name, and manifest tag are preflighted before cleanup; (8) handler `--variant` defaults to `all` (declared in help, no hidden default). Original triage follows. a FEATURE (not a bug; nothing regressed) and not small: new config schema + cross-ABI vendoring + runner prefix + stage hook + docs + tests, estimate one Sonnet package of roughly 450 LOC plus 25-30 tests, plan below. Severity: enhancement (adoption friction; found adopting cmru in netcup-api-filter, `netcup-api-filter@38f8731`). CHANGES checked: nothing in `[Unreleased]` or 7.x covers it.

**Implementation plan (triage).** Today `cmru.bundle.run_bundle(config_path)` (`bundle.py`, a Python library with no CLI; `BundleConfig` is a frozen dataclass; `parse_config` rejects unknown top-level keys) does: rmtree `dist_dir`, optional `pip wheel .` into `client_dir`, `copy_sources`, `create_archive` (one archive named by `[archive].name_template` with a single `{version}` field, from env `archive.version_env`). Variants exist only on the publish side (`config.VariantConfig{name,build_arg,label}`, `release.publish_versioned_variants`, `handlers.py:849` takes already-built `VariantArtifact` paths). Nothing connects them. Minimal correct design, additive and inert when absent:
1. `bundle.toml` gains optional `[vendor]` (`requirements = ["requirements-runtime.txt"]`, `dest = "vendor"`, `platforms = ["manylinux2014_x86_64"]`, `only_binary = true` fixed, `find_links` reuses `[wheel].find_links` with `--no-index` semantics for estate-internal names, BG-05) and `[stage]` (`argv = [...]`, run with cwd = the staged bundle dir after copy, before archive; tokens `{bundle_dir}`, `{variant}`, `{python_version}` only). No secrets or host limits in the file (`_reject_unknown_keys` keeps it closed).
2. New `[[variants]]`-free design on purpose: the variant list stays single-sourced in `cmru.toml [[project.X.variants]]`. Add `run_bundle(config_path, *, variant=None)`: when `variant` is given the vendor/stage commands receive `--python-version` from `VariantConfig.build_arg` (document that `build_arg` carries the interpreter version, e.g. `3.11`; add an optional `python_version` key to `VariantConfig` only if `build_arg` cannot be reused), and `{variant}` is substituted into `archive.name_template` as a SECOND allowed plain field (extend `_validate_archive_template`: fields must be `{version}` exactly once and optionally `{variant}` once; names still single-filename).
3. Runner prefix: `[exec] prefix = ["docker","exec","-w","{root}","{container}"]` applied to the pip-download and stage argv only (cmru keeps copy, manifest, archive, publish on the controller); tokens `{root}`, `{container}` resolved from env names listed in `[exec].env` so no container name is stored in the file. Refuse (`ValueError`) an unknown token.
4. Order inside `run_bundle`: clean -> wheel -> copy -> vendor -> stage -> write `bundle-manifest` (call `manifest.build_bundle_manifest`/`write_manifest`, same code as `handlers.cmd_bundle_manifest`) -> deterministic archive. Manifest is written LAST so it covers vendored and staged files.
5. Orchestration: new handler `bundle-build` (`--config`, `--variant NAME|all`, `--out`) in `handlers.py` that loops `project.variants`, calls `run_bundle(..., variant=v.name)`, and returns the `VariantArtifact` list consumed by the existing publish path; `all` is the default when the project declares variants.
6. Tests (`tests/test_bundle_variants.py`): schema accept/reject (unknown keys, bad tokens, double `{variant}`), argv construction with and without `[exec].prefix` (inject a recording runner, no docker), stage hook order and failure -> nonzero with no archive, manifest covers vendored files, byte-identical archive across two builds (SOURCE_DATE_EPOCH), variant name in asset filename equals what `publish_versioned_variants` expects, `bundle.toml` without the new tables produces the byte-identical legacy archive (pwmcp regression). Docs: `docs/CONSUMERS.md` section for bundle.toml (line ~331-342, 525), `docs/SPEC.md` S9.4a, README table row, CHANGES `[Unreleased]`.
7. Acceptance (from the entry): netcup-api-filter `scripts/build_webhosting_tarball.py` and tls-edge `scripts/build-artifact.sh` deleted in favour of `bundle.toml`; the stage step needs a real runner, so the final proof is a netcup-api-filter canary, not a unit test. Sequence after the in-flight cmru release; not a release blocker.

**Observed.** `bundle.toml` (`bundle.py`) copies files/dirs, optionally builds the project wheel, and writes one deterministic archive. FEAT-01 publishes N variant assets and `get.py --variant` installs one, but nothing builds them. The two variant consumers each wrote their own builder for the same four steps: netcup-api-filter `scripts/build_webhosting_tarball.py` (py311; before that py39/py311) and tls-edge `scripts/build-artifact.sh` (py313/py314). pwmcp uses `bundle.toml` but has no variants.

**The shared shape (what a default should cover).**
1. For each declared variant, run the build under that interpreter's ABI (the runner for the variant: a container, not the controller's Python).
2. Vendor the dependency closure for that ABI: `pip download --only-binary=:all: --python-version V --platform ... -r <manifest>` into a declared dir, extracting or keeping wheels (installer `[[wheels]]` already consumes wheels).
3. An optional project stage step between copy and archive (naf seeds a SQLite database while the ABI's C extensions import; tls-edge stages a ciu stack).
4. Write the manifest (`bundle-manifest`), then the deterministic archive named `<prefix>-v<version>-<variant>.tar.xz`.

**Wanted.** A `[[variants]]`-aware bundle build: `cmru handler bundle-build` (or `bundle.toml` keys) with `vendor_requirements = ["requirements-runtime.txt"]`, `platforms = [...]`, `stage = [argv]`, and a per-variant `exec_prefix` argv (for example `["docker","exec","-w","{root}","{container}"]`) so the step runs in the project's runner while cmru keeps the archive, manifest, naming and publish. Per-variant interpreter versions come from the existing `[[project.X.variants]] build_arg`. Acceptance: naf and tls-edge delete their builders, and a new project with one `bundle.toml` plus a requirements manifest releases a vendored per-interpreter tarball. Do not add secrets or host-specific limits to the config.

## KI-127 — `cmru get-py` has no `--client-only` mode for projects whose bundle carries a consumer client wheel

**Status:** OPEN 2026-11-05; severity: enhancement (found shipping the pwmcp client, `vbpub` pwmcp PWMCP-38). CHANGES checked: nothing in `[Unreleased]` covers it.

**Observed.** The generated `get.py` only installs the whole release (stable tree, adapter, wheels, launchers). pwmcp's consumers often need only the client wheel plus its pinned dependencies to talk to a server running elsewhere, with no adapter/ciu links; pwmcp therefore ships a hand-written `pwmcp-client-install.py` (SHA-256 of the bundle, manifest check of every wheel, `pip install --no-index --require-hashes` into a private venv, atomic `current`/launcher links).

**Wanted.** A generated `get.py install --client-only` (declared by e.g. `[project.installer] client_only_wheels = [...]`) that verifies the bundle and manifest exactly as today, installs only the declared wheels into the release venv and skips the adapter and tree activation, so projects need no bespoke installer. Reuse the same verified wheelhouse/lock code path.

## KI-128 - `cmru versions resolve` cannot use the operator's Docker credential store, so a shared-IP host stays stuck on the anonymous Docker Hub limit

**Status:** OPEN; severity: enhancement. Found in netcup-api-filter (`netcup-api-filter@68ea380`, cmru 7.2.1). `resolve` for three Docker Hub targets (mailpit, pdns-auth, python) fails with HTTP 429 `TOOMANYREQUESTS ... unauthenticated pull rate limit` (exit 3 here, exit 5 for a bare 429 per the docs) on a host whose IP is shared by many consumers; retrying every 15 minutes did not clear it. Credentials can only be supplied as `username_env`/`password_env` source keys, so an operator who is logged in through the Docker credential store (`~/.docker/config.json` `auths` or `credsStore`/`credHelpers`) must also export a second copy of the secret into the environment. Wanted: an opt-in per-source (or per-run) `auth = "docker-config"` that asks the Docker credential helper for the registry host, without ever printing the secret, plus the exit code being 5 for every rate-limit refusal (this run exited 3 although the message is a pull-limit 429).

## KI-129 - R2 shard s1 survivors in CMRU 7.2.2

**Status:** FIXED 2026-11-06 on branch `cmru-surv1-20261106` (unreleased); severity: test strength plus fail-closed precondition defects. Campaign `cmru-r2c-s1` judged 304 candidates from CMRU 7.2.2 sources: 248 killed, 56 survived. Evidence: [cmru-r2c-s1](docs/evidence/r2-cmru-r2c-s1.md) and section 12 of [r2-board-20261105b-REPORT.md](docs/evidence/r2-board-20261105b-REPORT.md); source line numbers below refer to the 7.2.2 source and map to the same code on the closeout branch. Root-cause classes: (a) ordinary behavioral gaps (input validation, immutable records, subprocess flags/output handling, serialization, and preflight failure reporting); (b) three equivalent/dead-code survivors, removed or simplified at source; and (c) the Run-Gate image preflight accepted a missing version by substituting `unknown`, now refused as FAIL. Review also found the adjacent missing-wheel-digest fallback could print `unknown` on PASS; the preflight now requires a valid 64-character lowercase SHA-256 and fails closed when it is absent or malformed. Each new behavioral oracle was checked with its individual mutation or controlled wrong implementation hand-applied in a scratch copy. `test_assay_lane_inventory.py` also checks that both whole-target lanes list exactly executable modules; `src/cmru/__init__.py` was removed because it contains only a docstring and Assay reports `TARGET_NOT_MEASURED` for that target.

| Survivor (7.2.2 line) | Mutation | Class | Test / change |
| --- | --- | --- | --- |
| `config.py:92` | `frozen=True`->False (`GitHubS2Config`) | gap | `test_config_and_precondition_records_reject_field_mutation[GitHubS2Config]` |
| `config.py:97` | `compare=False`->True (secret token) | gap | `test_github_config_equality_does_not_depend_on_its_secret_token` |
| `config.py:101` | `frozen=True`->False (`TargetsConfig`) | gap | `test_config_and_precondition_records_reject_field_mutation[TargetsConfig]` |
| `config.py:107` | `frozen=True`->False (`VersionConfig`) | gap | `test_config_and_precondition_records_reject_field_mutation[VersionConfig]` |
| `config.py:115` | `frozen=True`->False (`InstallerWheel`) | gap | `test_config_and_precondition_records_reject_field_mutation[InstallerWheel]` |
| `config.py:122` | `frozen=True`->False (`InstallerConfig`) | gap | `test_config_and_precondition_records_reject_field_mutation[InstallerConfig]` |
| `config.py:157` | `frozen=True`->False (`InstallerQuestion`) | gap | `test_config_and_precondition_records_reject_field_mutation[InstallerQuestion]` |
| `config.py:165` | `required=True`->False | gap | `test_installer_question_model_defaults_to_required` |
| `config.py:211` | default `True`->False for a local bool type check | equivalent/dead | Removed the unused local default; type-check only an explicitly present `required` value. |
| `config.py:225` | `Eq`->`NotEq` (choice-only diagnostic) | gap | `test_question_type_error_lists_choices_only_for_choice_questions` |
| `config.py:238` | `None`->`[]` for valid relative path | gap | `test_relative_path_validator_returns_none_for_valid_paths` |
| `config.py:304` | `Or`->`And` (absolute installer path/control character) | gap | `test_installer_system_path_rejects_control_characters_even_when_absolute` |
| `config.py:364` | `frozen=True`->False (`VariantConfig`) | gap | `test_config_and_precondition_records_reject_field_mutation[VariantConfig]` |
| `config.py:393` | `frozen=True`->False (`ToolDependency`) | gap | `test_config_and_precondition_records_reject_field_mutation[ToolDependency]` |
| `config.py:425` | `frozen=True`->False (`ProjectS2Config`) | gap | `test_config_and_precondition_records_reject_field_mutation[ProjectS2Config]` |
| `config.py:434` | `frozen=True`->False (`CleanupS2Config`) | gap | `test_config_and_precondition_records_reject_field_mutation[CleanupS2Config]` |
| `config.py:443` | `frozen=True`->False (`ForgeConfig`) | gap | `test_config_and_precondition_records_reject_field_mutation[ForgeConfig]` |
| `config.py:621` | `And`->`Or` (empty `file:` strategy suffix) | gap | `test_version_strategy_requires_a_supported_value_and_nonempty_suffix` |
| `config.py:621` | `Gt`->`GtE` (empty `file:` strategy suffix) | gap | same test |
| `config.py:622` | `And`->`Or` (empty `external:` strategy suffix) | gap | same test |
| `config.py:622` | `Gt`->`GtE` (empty `external:` strategy suffix) | gap | same test |
| `config.py:629` | `Or`->`And` (version bump type) | gap | `test_version_bump_must_be_a_nonempty_string` |
| `config.py:828` | empty-list default `[]`->`None` | gap | `test_installer_extensions_default_to_an_empty_list` |
| `config.py:837` | `Or`->`And` (Windows-rooted extension path) | gap | `test_installer_extensions_refuse_windows_rooted_and_traversal_paths` |
| `config.py:839` | `Or`->`And` (extension traversal) | gap | same test |
| `config.py:963` | `Or`->`And` (tool dependency path type) | gap | `test_tool_dependency_path_must_be_a_nonempty_string` |
| `config.py:1100` | default `reject_credentials=False`->True | gap/default hazard | Removed the default; `_scalar_env` now requires each call site to choose its credential policy. `test_scalar_env_requires_the_call_site_to_choose_credential_policy` |
| `config.py:1108` | `Or`->`And` (environment key validation) | gap | `test_scalar_env_rejects_non_string_keys` |
| `config.py:1132` | `Or`->`And` (empty GitHub owner; token column 34, 0-based) | gap | `test_github_config_rejects_an_empty_owner` |
| `config.py:1132` | second `Or`->`And` (owner/repo grouping; token column 55, 0-based) | gap | same test |
| `config.py:1138` | `Is`->`IsNot` (missing token source diagnostic) | gap | `test_missing_github_token_source_is_reported_as_missing` |
| `config.py:1214` | `text=True`->False (`gh auth token`) | gap | `test_gh_token_reads_text_output_without_echoing_the_secret` |
| `config.py:1215` | `check=False`->True (`gh auth token`) | gap | `test_gh_token_reports_the_nonzero_exit_code` |
| `config.py:1228` | `Eq`->`NotEq` (non-zero `gh` diagnostic) | gap | same test |
| `config.py:1288` | `And`->`Or` (deep-merge shape collision) | gap | `test_deep_merge_replaces_values_when_the_shapes_do_not_both_match` |
| `config.py:1297` | empty token `''`->`None` | gap | `test_empty_resolved_secret_token_is_an_empty_string` |
| `config.py:1377` | `Or`->`And` (runner steps must be non-empty) | gap | `test_runner_steps_must_be_a_nonempty_table` |
| `config.py:1386` | `Or`->`And` (runner step name type; token column 42, 0-based) | gap | `test_runner_step_names_must_be_strings` |
| `config.py:1386` | second `Or`->`And` (runner step name non-empty; token column 59, 0-based) | gap | `test_runner_step_names_must_not_be_empty` |
| `config.py:1399` | `Or`->`And` (runner cwd type) | gap | `test_runner_command_cwd_must_be_a_nonempty_string` |
| `config.py:1490` | `Lt`->`LtE` (template revision one) | gap | `test_template_revision_one_is_valid` |
| `config.py:1512` | `Or`->`And` (release build-step type) | gap | `test_project_release_build_step_type_errors_are_configuration_refusals` |
| `config.py:1686` | `Or`->`And` (empty orchestration project table) | gap | `test_orchestration_project_table_cannot_be_empty` |
| `config.py:1773` | `GtE`->`Gt` (dependency order) | equivalent | Replaced `>=` with `>`; self-dependencies are rejected earlier and unique positions cannot be equal for distinct project ids. |
| `config.py:1913` | `require_orchestration=True`->False | equivalent | Removed the redundant argument; this branch already selects only `cmru.orchestration.toml`, whose filename selects the orchestration grammar. |
| `record_step.py:63` | JSON indentation `2`->`1` | gap | `test_record_inventory_keeps_two_space_json_indentation` |
| `release_preconditions.py:33` | `frozen=True`->False (`GatePrecondition`) | gap | `test_config_and_precondition_records_reject_field_mutation[GatePrecondition]` |
| `release_preconditions.py:48` | `text=True`->False (`git show`) | gap | `test_git_blob_reader_returns_text_and_handles_git_failure_as_a_runtime_error` |
| `release_preconditions.py:49` | `check=False`->True (`git show`) | gap | same test |
| `release_preconditions.py:52` | `Or`->`And` (stderr/stdout error detail) | gap | `test_git_blob_reader_uses_stdout_when_git_has_no_stderr` |
| `release_preconditions.py:121` | `Or`->`And` (empty project table) | gap | `test_gate_identity_config_refuses_an_empty_project_table` |
| `release_preconditions.py:124` | `exist_ok=True`->False (destination directory) | gap | `test_gate_identity_config_materialization_creates_nested_parents_and_is_repeatable` |
| `release_preconditions.py:143` | `parents=True`->False (nested config parent; `True` token column 36, 0-based) | gap | same test |
| `release_preconditions.py:143` | `exist_ok=True`->False (repeat materialization; `True` token column 51, 0-based) | gap | same test |
| `release_preconditions.py:169` | `Is`->`IsNot` (image error extraction) | gap | `test_gate_identity_preflight_extracts_the_selected_image_from_its_error` |
| `release_preconditions.py:210` | `Or`->`And` (missing version fallback) | gap/fail-closed defect | Reject a missing, empty, or non-string version in the check result; `test_gate_identity_preflight_fails_when_the_check_returns_an_invalid_version` |

**Additional fixes.** `assay-first-release` and `assay-first-release-r2` included the docstring-only `src/cmru/__init__.py`, so Assay refused to measure the baseline. Both target lists now omit it. `test_assay_lane_inventory.py` derives executable modules from AST and requires exact equality with both target lists; its controlled wrong-target case was verified red after adding the initializer back. The same Run-Gate preflight now rejects a missing or malformed published-wheel digest instead of reporting `sha256 unknown` in a PASS row; its controlled wrong-digest oracle was also verified red. The one full-suite run exposed that `test_estate_python_callers_import_only_what_cmru_exports` read `mdt-cockpit/build-push.py` from a shared COW overlay; its asserted contract is the checked commit. The oracle now reads that tracked blob with `git show HEAD:<path>` and checks its import with AST, so harmless import formatting does not cause a false failure. Assay runs the baseline command for an R1+ lane inside a private Git snapshot; R0-only lanes use the direct path. The snapshot has `.git`, `HEAD` points at the judged commit, and its shallow boundary retains that commit's complete tree, so `git show HEAD:<path>` needs no history or refs. The final-lane attempt confirmed this oracle passes in the snapshot. The same run exposed three `TYPE_CHECKING`-excluded lines in `tool_deps.py`, which violate the lane's strict whole-target exclusion policy. `ToolDependency` is now imported at runtime so the type reference is measurable. The original closeout's full lane failed before these follow-up corrections; the fix-round report records the final-commit rerun.

The reusable closeout oracles live in `tests/test_r2_survivors_s1.py`; the inventory oracle is in `tests/test_assay_lane_inventory.py`. The source/test changes and focused tester-unified gate are recorded in [cmru-surv1-REPORT.md](docs/evidence/cmru-surv1-REPORT.md).

## KI-130 - `cmru release` regenerates a changelog for a target version that is already tagged

**Status:** FIXED 2026-11-08 on branch `cmru-changes-20261108` (unreleased); severity: moderate
(misleading refusal and avoidable release work). Found while reproducing the pwmcp `1.64.1-r5`
dry-run failure: the project's committed release coordinate had not advanced to `-r6`, so CMRU
planned the already-published `pwmcp-v1.64.1-r5` tag and entered changelog regeneration instead
of naming the actual input defect.

**Observed:** The release plan accepts an explicit or derived version whose exact release tag
already exists locally or on origin. The changelog step then reports a misleading KI-68
"hand edits" refusal. The operator is sent to repair `CHANGES.md` even though the correct action
is to advance the project-owned release coordinate.

**Fix:** Immediately after resolving the transaction's version plan and before the gate plan,
any `prepare` step, changelog generation, candidate scope/backup write, or publication attempt,
CMRU checks each tagged project's exact pending tag. A local or origin match refuses with exit 4
and a plain message naming the tag and the release coordinate. There is no override flag and no
automatic version repair.

**Tests:** `tests/test_release_version_plan.py::test_the_child_refuses_an_already_tagged_target_before_any_release_side_effect`
proves the refusal happens before scope, backup, prepare, or sequential release. The guard was
hand-mutated to a constant false and that oracle failed before restoration.

## KI-131 - the hand-edit guard uses an empty range for an already-tagged generated section

**Status:** FIXED 2026-11-08 on branch `cmru-changes-20261108` (unreleased); severity: moderate
(false hand-edit refusal). Found with pwmcp `1.64.1-r5`: its generated section contained four
group headings and 28 commit lines, 15 pwmcp commits followed its `source-end`, and
`pwmcp-v1.64.1-r5` already existed. The regeneration comparison used the target tag itself as
the old range's start, making that range empty. Every generated body line therefore looked
hand-written.

**Observed:** `_dropped_hand_edits` rendered the old section from `previous_ref..source-end`.
When `previous_ref` was the section's own release tag, the range was empty and the refusal
reported all 32 generated lines as hand edits. Its remedy also told the operator to advance
`source-end`, which would make a released section claim commits that it never shipped.

**Fix:** If the section's version already names a local release tag, the old comparison starts
from the nearest preceding project tag instead of the target tag. A genuine hand edit in that
released section remains refused, and the remedy says not to advance `source-end`; it directs
the operator to remove the edit or advance the project's release coordinate.

**Tests:** `tests/test_changelog_hand_edits.py::test_ki131_a_tagged_sections_generated_lines_are_not_reported_as_hand_edits`
uses the pwmcp-r5 shape and proves clean regeneration. `::test_ki131_only_a_genuine_hand_edit_in_a_tagged_section_is_reported`
proves the refusal lists the hand note rather than generator-produced lines and omits the
harmful source-end remedy. The range correction was hand-mutated back to `previous_ref`; the
clean-section oracle failed before restoration.

## KI-132 - no read-only `cmru changelog check` structural lint for project docs tests

**Status:** OPEN (deferred from the 2026-11-08 CHANGES.md friction patch); severity: low
(format slips surface at release time); effort: medium.

**Observed:** CMRU validates changelog structure only while generating a release section. Project
docs tests cannot cheaply assert that the history marker occurs exactly once, that exactly one
canonical `## [Unreleased]` heading appears above it, that release sections are not duplicated,
and that pending notes stay above the marker. The friction analysis classified this lint as
medium effort because it requires a new read-only CLI surface, project selection/output
semantics, and adoption in each project's docs lane.

**Required:** Add `cmru changelog check <project>` as a read-only command. It must report every
structural violation without modifying the document, exit non-zero on findings, and be small
enough to call from a project's existing R0 docs test. It must not fold notes, regenerate
sections, repair structure, or replace the release-time KI-68 refusal.

**Why deferred:** This patch keeps the focused correctness fixes small; the optional lint was
not implementable as the brief's "small" follow-on.

## KI-148 - the promised cross-tool CHANGES authoring rule is not durable outside CMRU's own docs

**Status:** OPEN (filed 2026-11-10); severity: minor documentation-process gap; no implementation in this documentation-only filing.

**Problem.** CMRU's README, consumer guide and design guide correctly describe the canonical `## [Unreleased]` section and the release-history marker, but a handoff can touch a project changelog without reading any of them. The promised authoring rule therefore remains a task in a session handoff rather than a durable cross-tool instruction. KI-132 owns the read-only structural lint; this item owns the authoring rule itself and does not duplicate that lint.

**Evidence.** `cmru/README.md` requires exactly one canonical `## [Unreleased]` heading, pending notes above the release-history marker, and `changelog = false` as the explicit opt-out. `cmru/docs/CONSUMERS.md` and `cmru/docs/DESIGN-GUIDE.md` carry the same contract. The 2026-11-10 session audit records that recommendation 7 exists only in a handoff and asks for it to be persisted.

**Minimal solution.** Add one canonical authoring rule to the cross-tool handoff doctrine (`nyxloom/reference/AUTHORING.md` or the repository AGENTS instructions if that is the established location): read the target project's changelog before an edit; preserve exactly one canonical `## [Unreleased]`; put pending notes above the release-history marker; never invent a release section; link the structural lint owner KI-132. Update CMRU's docs with backlinks to that canonical rule. Do not add a second implementation of KI-132's checker.

**Where.**

- Canonical handoff guidance: `nyxloom/reference/AUTHORING.md` and/or root `AGENTS.md`.
- `cmru/README.md`, `cmru/docs/CONSUMERS.md`, and `cmru/docs/DESIGN-GUIDE.md` backlinks.
- KI-132 remains the owner of `cmru changelog check <project>`.

**Acceptance idea.** A docs test reads the canonical handoff rule and asserts it names the exact `## [Unreleased]` contract and links KI-132. A fixture describes a changelog missing the heading or with a noncanonical heading and the rule names the correct repair without prescribing a release edit.

**Priority.** Low. A one-line cross-tool instruction prevents avoidable release-time changelog failures.

**Close when.** The canonical authoring rule is present and reviewable outside release-program handoffs, CMRU's three user documents link to it, and KI-132 remains the sole structural-check owner.

## KI-133 - R2 shard s4 survivors in the CMRU sources at `37ea9ad87`

**Status:** OPEN (filed 2026-11-08); severity: test strength. Campaign `cmru-r2-s4` judged all 305 candidates of the CMRU sources at `37ea9ad87` (2026-11-05, after `cmru-v7.2.2`; assay `12.0.1.dev257`, run-gate 25.0.2): 283 killed, 21 survived, 1 `budget_exceeded` (KI-134), 0 crashed/hung/equivalent. Survivors by file: `git_auth.py` 11, `versions.py` 8, `hosts/__init__.py` 2. Evidence: [final](docs/evidence/r2-shard-s4.md) (`survivors.json`, `progress-cmru-r2-s4-final.jsonl`, campaign analysis `0ccc8e7af8cb2741df0fcc04f3d68b41.campaign.{json,txt}`); report [shard-s4-FINAL-REPORT.md](docs/evidence/shard-s4-FINAL-REPORT.md). The survivors json carries no line numbers; resolve them against the `37ea9ad87` tree.

| Source (`cmru/src/cmru/`) | Operator | Mutation | Candidate id |
| --- | --- | --- | --- |
| `git_auth.py` | `bool-const-flip` | True->False | `5baec7394dbb8a1f24904527be4c971479f8726f0708469cac7628f815f62966` |
| `git_auth.py` | `bool-const-flip` | False->True | `5d113863953ee85b73ce7b2009dda620116d1a790890ce1dbf8ca585e0230fa2` |
| `hosts/__init__.py` | `bool-const-flip` | False->True | `1927756fc8f9de4da629ed1c78eae888895fae526107ae32f7bbc16109aaafbc` |
| `hosts/__init__.py` | `bool-const-flip` | False->True | `f0be9f9a16d7fcd333d87fb1e4e8ce1743499917e632b03851e11383ceda5a7d` |
| `versions.py` | `boolop-swap` | And->Or | `e91261db728fc54908303f085217b5b88a87cfb3925f8899804c2502681ab6ce` |
| `versions.py` | `boolop-swap` | And->Or | `9e6d02b8c109995aaeffe4c00c19e74cd81fcc1d01524494568fc12fbd75af71` |
| `versions.py` | `boolop-swap` | And->Or | `8c5119872816cd76bf8907faa3a6a09703ec619a7eda61642f91fe3f4172dbb2` |
| `versions.py` | `bool-const-flip` | True->False | `d187f65f55e97860c2817ab244c3b4985bc856e181af1d5cdbe617d101cc06cd` |
| `versions.py` | `compare-swap` | LtE->Lt | `0b57588b934bae064298b29a9336eca4f9c21369a1a217a989466baf5a70098b` |
| `versions.py` | `boolop-swap` | Or->And | `61be7a02393a98bf30d2079f6067465ac1b55f00cac2fc490cd834d64f5c776f` |
| `git_auth.py` | `boolop-swap` | Or->And | `b3004229ec1cb4a0b27102e883284cf17ac7d7dee8d72e0e5c42dd3bd3ca90db` |
| `git_auth.py` | `boolop-swap` | Or->And | `4cafcd35e0f348a41d4e1a15cb0f2f3c300a3c406be1a0d0e9946b121e88efc7` |
| `git_auth.py` | `boolop-swap` | Or->And | `f5fad9f2f8fc013884230e48d71d7210aa3244c14e719411824b7b333c30a57b` |
| `git_auth.py` | `boolop-swap` | Or->And | `7658d95183a175b09b8b9e1ab41c952557c323595d85306f5cc5654b49540489` |
| `git_auth.py` | `boolop-swap` | Or->And | `ea1aa6ab8360bb69d68b3286011b4d9029f3cb00a57ec2ac80adcf6b306ef39b` |
| `git_auth.py` | `boolop-swap` | Or->And | `07f7ada3a1f0d236953093b27d6cd0fc465aba76c9dc352c86f6090fd8e798ee` |
| `git_auth.py` | `boolop-swap` | Or->And | `6e9e92c5c45bf10639200d943637d0f81faf47accfc8a405781bf26dd84b8019` |
| `git_auth.py` | `bool-const-flip` | True->False | `b923019adf3c8285e4b49eb2fd611d3eac329f08b85516c23c503e68dd30bd3c` |
| `git_auth.py` | `bool-const-flip` | False->True | `9a544be6ef014150be86cd119b905e87b04aad20002db8d130df20da2d4c1128` |
| `versions.py` | `boolop-swap` | Or->And | `3dbf136327a6b501095445be846a957818a5ac8eaa90818b92227b73adff142e` |
| `versions.py` | `compare-swap` | IsNot->Is | `bd083d8be0ed557126844e2540ad3c8d91425f1d966dd14ade8b1d5a265cc264` |

**Fix.** Triage each as in KI-129: a test that kills it, a fail-closed code change, or an `equivalent` justification (for the ledger), with the closeout oracles beside `tests/test_r2_survivors_s1.py`.
**Close when.** A rejudge of these 21 ids (assay `--rejudge`, forwarded by run-gate per RG-66) reports each killed or equivalent.

## KI-134 - R2 shard s4: one `budget_exceeded` candidate keeps every campaign verdict at `BUDGET_EXCEEDED/LANE_TIMEOUT`

**Status:** OPEN (filed 2026-11-08); severity: minor (blocks a clean lane verdict, not a product defect). Candidate `30580dc1d4ef3134956c9aa4609d2193caa58f61d7f7a16137543d9246e6ba98` (`cmru/src/cmru/versions.py`, `python:boolop-swap` And->Or) was recorded `budget_exceeded` on <host> on 2026-11-07 (1861 s wall against a per-candidate budget of about 1714 s).

**Finding.** `--resume` does not re-run a recorded `budget_exceeded` candidate: the 13:25Z controller attempt printed `resumed_total 305, pending_total 0`. Every further attempt runs only the roughly 20 minute baseline (about 10 minutes per pass) and writes the same verdict, exit 4 `BUDGET_EXCEEDED/LANE_TIMEOUT` ("campaign incomplete, planned 305, completed 304, pending 1"; blockers `coverage_not_reverified`, `lane_timeout_or_unstarted`). A killed attempt deletes the previous verdict file, so none is preserved for the judged state; the campaign analysis is kept in `shard-move-s4/final/`. The controller stopped the supervisor after two such loops.

**Decide.** Assay owns the resume contract (B091 `--rejudge` / `--rejudge-outcome` exist; RG-66 forwards them through `run-gate <lane>`). Check whether `--resume --rejudge <id>` (or `--rejudge-outcome budget_exceeded`) on this lane re-runs just this candidate without changing the resume identity; if yes, run it once with an adequate budget and record the result. If it does not (resume identity or lane budget forbids it), file the gap in `assay/nyxloom-trove/4-backlog.md` (a one-candidate rejudge verb) and meanwhile accept the candidate as a known `budget_exceeded` with a note in the closeout.

**Close when.** The candidate is judged (killed, survived, equivalent) in a verdict, or the acceptance note exists and the assay entry is filed.

**Selected-subset evidence, 2026-11-14.** The CMRU 7.3.1 changed-line campaign completed all 23/23 and 22/22 selected candidates in about 2 h 0 min and 2 h 7 min, respectively, but each attempt still ended `BUDGET_EXCEEDED/LANE_TIMEOUT` (exit 4) despite the lane's 7 h budget. No candidate timed out; the selected sets had reached zero pending. This is a second cause of the same misleading terminal verdict: a finished `--only-candidates` selection is reported like a lane timeout. The result should identify selection completion as a partial campaign, not a timeout. See also the Run-Gate/Assay consumer follow-up; this entry records the CMRU evidence.

**Source.** [shard-s4-FINAL-REPORT.md](docs/evidence/shard-s4-FINAL-REPORT.md) (Result).

## KI-135 - R2 shard s12 result: 136 survivors and 1 crashed candidate in `cmru/src/cmru/cli.py`

**Status:** OPEN (filed 2026-11-08); severity: test strength. Campaign `cmru-r2-s12` (lane `assay-r2-s12`, sources at `c7d07240825e5ca28c45194556444d17e910ba92`, assay `12.0.1.dev258`, run-gate 25.0.2, run on <host>) judged all 421 candidates, all in `cmru/src/cmru/cli.py`: 284 killed, 136 survived, 1 crashed, 0 hung, 0 equivalent, 0 `budget_exceeded`. The lane verdict is `ERROR` / `EXEC_FAILED` (exit 2; blocker `coverage_not_reverified`), started 11:45Z and ended 12:39Z on 2026-11-08; the report lists 136 survivors by aggregate only.

**Where.** [.assay](docs/evidence/r2-cmru-s12.md): `campaign-cmru-r2-s12.txt` and `.json` (analysis), `verdict-cmru-r2-s12.json`, `progress-cmru-r2-s12.jsonl`. Context: [host-reinstall-PREP-REPORT.md](../scripts/debian-install-v2/docs/evidence/host-reinstall-PREP-REPORT.md) (shard table).

**Fix.** Triage the 136 survivors per KI-129/KI-133 (CLI tests are the likely home; check against `tests/test_cli_*adversarial*.py`), identify the crashed candidate from the progress file and decide whether it is a harness crash or a product defect, and find why the verdict is `EXEC_FAILED` rather than a judged `FAIL` with survivors (the candidate work finished: planned 421, completed 421, pending 0).

**Close when.** The crashed candidate is explained, the verdict class is understood, and the survivors are killed, justified as equivalent, or filed as separate entries.

## KI-136 - no supported verbs to export and import an R2 shard between hosts

**Status:** OPEN (filed 2026-11-08); severity: enhancement. The manual recipe works but is a sequence of hand steps, proven twice (s4 and s13 moved from <host> to the controller, [shard-move-s4-REPORT.md](docs/evidence/shard-move-s4-REPORT.md), [shard-s13-REPORT.md](docs/evidence/shard-s13-REPORT.md)): (1) stop the supervisor, then the campaign wrapper, then the lane container (`docker stop -t 90`, graceful, so no stale inflight record remains); (2) `tar` the checkout (with `.git`, `cmru/.assay`, `.run-gate/assay-state`), the campaign directory and the job directory, with a `SHA256SUMS` manifest and `sha256sum -c` on the target; (3) `docker save | gzip` of the exact tester image tag and `docker load` on the target, then compare the image ID; (4) restore the tree to a path the Docker daemon can translate, point the lane at the image with `RUN_GATE_TESTER_UNIFIED_IMAGE`, pin the same run-gate release in a private venv; (5) if a dead client's inflight record names another PID namespace, move it aside (RG-249); (6) re-run and check the `resume` event: `resumed_total` equal to the judged count, `rejected_total 0`, `rejudged_total 0`, and the `judge_sha256` byte-identical to the previous attempt's. The resume identity survives a changed host and checkout path only with an identical image ID, run-gate and assay versions and the same tree; a different image would silently become a fresh run (up to about 34 compute-hours lost, [host-reinstall-PREP-REPORT.md](../scripts/debian-install-v2/docs/evidence/host-reinstall-PREP-REPORT.md) section 3.3).

**Fix.** Add `cmru r2 export <campaign>` and `cmru r2 import <archive>` (or the equivalent in run-gate or assay if the ownership analysis says so) that perform steps 2-3 and 6, refuse a mismatched image ID or version pin before touching state, and print the resume-identity comparison. Stopping (step 1) stays the operator's, because it is host-specific.

**Close when.** An export/import round trip between two hosts resumes a shard with `rejudged_total 0` and an identical `judge_sha256`, and a mismatched image is refused with a named reason.

## KI-137 - SIGPIPE race in the source-binding refusal of `build-initial-standalone.sh` fails a lane baseline at random

**Status:** FIXED 2026-11-16; severity: minor (flaky test, no product effect). The refusal now uses `sed -n` to print at most twenty paths while consuming the complete input, so `pipefail` preserves the intended exit 2. The regression emits 4096 paths (well beyond a pipe buffer): it failed before the fix with exit 141 and passes on this branch with exit 2.
**Fix.** Make the listing independent of pipe timing: `printf '%s\n' "$2" | sed -n '1,20p'` (sed reads all input) or build the list with `mapfile` and a bounded loop, and keep the exit code 2 explicit. Add a test with a path list large enough to make `head` close early.
**Close when.** The new large-list test passes repeatedly, and the old pipeline re-applied fails it.
**Source.** [shard-s13-REPORT.md](docs/evidence/shard-s13-REPORT.md) (Anomaly).

## KI-138 - R2 shard s13 survivors: three `compare-swap` mutants in `cmru/src/cmru/transaction.py`

**Status:** FIXED 2026-11-09 (`c29fd5cfbd612744e62c104c5a3fbc04031cf62e`; `tests/test_r2_survivors_s13.py`); severity: test strength. The three focused hand-mutants were each killed by the new behavioral oracle. The formal close-when remains a three-id `assay --rejudge`. Campaign `cmru-r2-s13` (lane `assay-r2-s13`, run `cmru-r2-s13-move-20261108`, sources at `c7d07240825e5ca28c45194556444d17e910ba92`, assay `12.0.1.dev258`, run-gate 25.0.2) judged all 277 candidates on 2026-11-08 (150 on <host>, 127 on the controller after the shard move, KI-136): 274 killed, 3 survived, 0 budget_exceeded, 0 crashed, 0 hung, 0 equivalent. Lane verdict `FAIL / MUTANTS_SURVIVED` (exit 1).

| Source (`cmru/src/cmru/`) | Line at `c7d07240` | Operator | Mutation | Code | Candidate id |
| --- | --- | --- | --- | --- | --- |
| `transaction.py` | 2873 | `python:compare-swap` | Eq->NotEq | `and workspace.workspace_id == expected_workspace.workspace_id` | `efbfc63cae3dac2e4192c77d046f6fe4f59588c98177e81e5570d6f0573fe4e0` |
| `transaction.py` | 3660 | `python:compare-swap` | Gt->GtE | `... if len(touched.splitlines()) > 5 else ''` (touched-files summary truncation) | `39e93a251ee6f4b14fa64b418a71a060d741b56dc0d1d0c55588b745a9fb7327` |
| `transaction.py` | 4044 | `python:compare-swap` | IsNot->Is | `if abort_result is not None and abort_result.returncode == 0:` | `a6a3ec8dd2991269d4ddcd6fe2d401abd2cc29e2e0c0893f0d46b360a71b9dd2` |

**Where.** [final](docs/evidence/r2-shard-s13.md): `survivors.json` (full candidate records), `verdict-cmru-r2-s13.json`, `progress-cmru-r2-s13.jsonl`, the campaign analysis `232986a4ca103fe5c033250e1fca1724.campaign.{json,txt}`. `c7d07240825e5ca28c45194556444d17e910ba92` is not in the repo; it and the candidate ids below come from the non-repo export. The line numbers also hold at origin/main `2f7f386cc` (verified), and `main` may move them again.

**Fix.** Triage each as in KI-129/KI-133: (1) a test whose workspace id differs between the loaded and the expected workspace (the swapped `==` must change the outcome); (2) a boundary test with exactly 5 and exactly 6 touched files asserting the `...` suffix appears only for 6; (3) a test for the abort path where `abort_result` is `None` (no abort attempted) versus a returncode-0 result, asserting the branch taken. Or justify any one as `equivalent` for the ledger with the input-domain argument.

**Close when.** A rejudge of these three ids (assay `--rejudge`, forwarded by run-gate per RG-66) reports each killed or equivalent.

**Source.** [shard-s13-REPORT.md](docs/evidence/shard-s13-REPORT.md) (Verdict), `shard-move-s13/final/survivors.json`.

## KI-139 - the assay closeout on a resumed R2 shard says `blocker coverage_not_reverified` although the lane verdict is final

**Status:** OPEN, TRIAGED 2026-11-09 (no cmru commit; cmru patch scope and behavior unchanged); severity: minor (confusing wording, no verdict effect). This is not a small cmru-local change: the disclosure and status are assembled by run-gate (RG-139 closeout in `run-gate-project/run_gate.py`, `report_assay_closeout` near line 13033 and the campaign closeout call near line 13976) and the blocker/status vocabulary belongs to assay (`analysis-campaign.schema.json` and `assay_analysis/campaign.py`). A correct fix therefore requires run-gate/assay tests in those owning projects; changing it from this cmru patch would cross the KI-79 patch boundary. Filed here because the cmru R2 shard campaigns are where it shows.

**Finding.** After shard s13 finished (planned 277, completed 277, pending 0, verdict file present, lane verdict `FAIL / MUTANTS_SURVIVED`) the closeout still printed `incomplete outcome=FAIL planned=277 completed=277 pending=0` with `blockers: coverage_not_reverified` (`campaign.txt`; the same wording appeared on s4). The campaign analyzer marks a campaign `complete` only if it re-verified R1 from the lane's coverage artifact; run-gate forwards that artifact only when the file exists and the verdict exists (`run_gate.py` near line 13976, "without it: `coverage_not_reverified`, never `complete`"). On the resumed shards no coverage artifact reached the analyzer: the campaign JSON records `coverage.artifact_status: "not_supplied"` and `coverage.branch_arc_detail_status: "unavailable_without_artifact"`. This is direct evidence for decide option (a). The blocker is therefore always present, and the word `incomplete` reads as "candidates missing" when none are. The line already states "analysis only; lane verdict ... unchanged", but not what the blocker means.

**Decide.** Either (a) name the meaning in the disclosure line ("R1 coverage was not re-verified by this campaign analysis; resumed shards do not re-run the coverage baseline; every candidate was judged") when `completed == planned` and `pending == 0`, or (b) suppress `coverage_not_reverified` as a blocker when the lane verdict file is final and the candidate inventory is exhausted, keeping it only for a campaign with no verdict. Prefer (a): it keeps the anti-vacuity signal and needs only wording in `run_gate.py` plus the `.txt` renderer. File the assay half (status word `incomplete` versus `judged, R1 not re-verified`) in `assay/nyxloom-trove/4-backlog.md` if the choice is (b).

**Close when.** The closeout of a resumed, fully judged shard states what the blocker means (or does not raise it), with a test on the disclosure text.

**Source.** [shard-s13-REPORT.md](docs/evidence/shard-s13-REPORT.md) (Verdict), [campaign analysis](docs/evidence/r2-shard-s13/232986a4ca103fe5c033250e1fca1724.campaign.txt).

## KI-140 - the cmru self-release recipe is undocumented: a first release after a bootstrap-check change needs the NEW engine, built as a non-editable wheel with a recorded sha256

**Status:** FIXED 2026-11-09 (`c29fd5cfbd612744e62c104c5a3fbc04031cf62e`; `docs/RELEASE-TRANSACTIONS.md`, `docs/BOOTSTRAP-FROM-ZERO.md`, and the docs-sync oracle in `tests/test_docs_config_examples.py`); severity: minor (docs). The operator acceptance in close-when still requires a fresh-agent first-attempt self-release, but the recipe, all three traps, and the required flags are now documented and tested. Cutting `cmru-v7.2.4` on 2026-11-08 hit the traps below.

**Finding.** (1) `cmru release` refuses an editable or source-tree controller and a wheel without a recorded SHA-256 (`cmru/src/cmru/release_controller.py:59-68`: "CMRU release requires a non-editable wheel install with a recorded SHA-256"), so `PYTHONPATH=cmru/src` or `pip install -e` cannot release cmru. (2) The first cmru release after a change to its own bootstrap-doc check needs the new engine: the installed 7.2.2 failed the `Bootstrap Run-Gate version` precondition (`release_preconditions.py:294-299`) on the new `$RUN_GATE_VERSION` derivation in `docs/BOOTSTRAP-FROM-ZERO.md` (KI-130..KI-132 wave), because the old engine compares the doc against its own, older `_BOOTSTRAP_RUN_GATE_VERSION_SEQUENCE`. (3) After the plan leaves the KI-79 R2-postponement window the auto-computed version needs an explicit `--set-version`. `cmru/docs/RELEASE-TRANSACTIONS.md` lines 52-70 describe the bootstrap wheel in prose but give no recipe and none of these three traps.

**Fix.** Add a "Releasing cmru itself" subsection to `cmru/docs/RELEASE-TRANSACTIONS.md` after the bootstrap paragraph (line 70), with a pointer from `docs/BOOTSTRAP-FROM-ZERO.md` "Bootstrap boundaries". For a self-release, that subsection replaces the bootstrap paragraph's estate-venv destination with a FRESH venv: (a) build the wheel from the merge head with `cmru/build-initial-standalone.sh` (needs `CGROUP_PARENT_DEV_BACKGROUND`); (b) install into that fresh venv with `pip install "cmru @ file://<whl>#sha256=<hash>"`, so the sha256 is recorded in the direct-url metadata and the install is non-editable; (c) verify `cmru --version`, the launcher path and the recorded digest, and put the commit and sha256 in the release log; (d) run `cmru release cmru` with `--set-version X.Y.Z` whenever the automatic plan would leave the window of KI-79, and say which precondition messages mean "engine too old, rebuild" versus a real failure; (e) never from a background Bash task (memory `cmru-self-release-workflow`). Add a docs test that the subsection names the three flags it relies on.

**Close when.** The recipe exists with the three traps, and a fresh agent can complete a cmru self-release from it on the first attempt.

**Source.** cmru-v7.2.4 release session (2026-11-08); `cmru/docs/RELEASE-TRANSACTIONS.md` 52-70.

## KI-141 - record a full R2 run on the latest provisional CMRU release (KI-79)

**Pointer (2026-11-24):** the R2 debt of cmru is tracked in ONE place, the T3 ledger: KI-199 (one R2 path: native `assay-first-release-r2` with `--carry-forward` from the store of record `cmru/.assay/r2-store/cmru-first-release-r2/`, `assay/docs/DESIGN-R2-STORE-OF-RECORD.md`) and assay B562 (whole-source backfill). This entry keeps only the history below and the part-6/7 amendment. The Constraint, Fix and Close-when paragraphs below are superseded history; the ledger of what is owed is the T3 ledger, not this entry. The owed whole-source R2 runs as `assay-first-release-r2` (whole-target, no diff base), not as the retiring `r2` lane or `run-gate --base cmru-v6.1.0 r2`. KI-141 closes when a T3 ledger PASS row records `assay-first-release-r2` at the latest release tag with every candidate killed and no survivors (the original Close-when bar, on the surviving lane), that is, when the B562 backfill is complete in the store of record. Interim measure on the way to the backfill: the P2 heavy-last test order (`CMRU_TEST_ORDER=heavy-last`, `cmru/tests/conftest.py`), to be replaced by assay's generic `judge.mutation.test_order = "fast-first"` (assay B568).

**P2 measurement (2026-11-24, v1001, 2 workers, shard 1/64 of `assay-first-release-r2` at `546373a81`, first 18 of 75 candidates, run `rgw-assay-first-release-r2-20261124T062801-v1001`):** kills (n=15) mean 69 s, median 50 s (P1 n=15: 182 s / 76 s); survivors (n=3) mean 678 s (P1 n=6: 608 s). The overall mean fell from 304 s (P1, fail-fast only, 21 candidates) to 170 s (18 candidates), but the two samples have different survivor shares (6/21 against 3/18); at P1's mix the P2 rates give about 243 s. The saving is all on kills, as designed; survivors still run the whole suite. Raw stream: `.controller-state/assay/p2-measure-20261124/` (controller state, not in git).

**Status:** OPEN (filed 2026-11-09); severity: major (mutation evidence gap, tracking entry). `cmru-v7.2.4` shipped on 2026-11-08 through `gate-provisional` under the KI-79 window `>= 7.2.0`, `< 7.3.0` (operator decision 2026-11-04, R2 waived for releases). The mutation lane did not run for it; the retained marker `.assay/mutation-postponed-cmru.json` is deferral evidence, not a pass. By the 2026-11-12 decision, the 7.3.x line also ships provisionally and its T3 R2 campaign is owed after the latest release.

**State of the owed R2.** The whole-source campaign is sharded; recorded so far: s4 (KI-133: 21 survivors, KI-134: 1 `budget_exceeded`), s12 (KI-135: 136 survivors, 1 crashed, `EXEC_FAILED`), s13 (KI-138: 3 survivors) and the earlier s1 (KI-129). Shards not named here, and one aggregate judgment over the current whole-source tree, have no recorded result in this file.

The 2026-11-12 T3 rehearsal of `r2` remained PARTIAL: its preflight had six failing process-tree fixture tests, Assay's declared `../libraries/cowtree/src` package root was rejected, and the campaign crashed when `ResourceLimitEvidence.between` returned its current tuple contract. KI-153 through KI-155 fix these lane blockers in source and tests; the rehearsal is not an R2 campaign result and this entry remains open. The measured controls took 368, 752, and 825 seconds with other lanes running. The registered control ceiling is now 1800 seconds (2.18 times the longest measurement), and candidate timeouts retain the existing twice-control scaling.

**Constraint.** Under the standing release rule (operator decision 2026-11-18: a release needs R1 full branch coverage, R3 canary and an independent review, and R2 runs asynchronously), R2 is owed on the latest release at all times; no version window or upper bound exists any more. The release step runs `release-gate`, whose retained marker `.assay/mutation-postponed-cmru.json` and snapshot `deferred_lanes` entry are the record that R2 is owed for that release; this entry is the ledger of what is owed.

**Fix.** Finish the owed whole-source R2 as the T3 lane `r2` on the latest release tag, using the controller-selected base (currently `cmru-v6.1.0` when no newer R2 PASS row exists); the copyable lane command is `run-gate --base cmru-v6.1.0 r2` when that base is selected. Kill the survivors of KI-129/133/134/135/138; an unkillable (equivalent) survivor leaves the existing operator-decision branch of Close when.

**Close when.** A T3 ledger PASS row records cmru `r2` at the latest release tag, with a base at or before the last R2-covered tag (`cmru-v6.1.0`) and every candidate killed with no survivors; the campaign judges the latest released source and closes the accumulated R2 debt of every provisional release up to it.

**Remaining WP-CMRU parts 6, 7, and 9.** Part 6 (DONE 2026-11-24, this package) makes CMRU's `gate` write the R2-owed marker with `follow_up_lane = "assay-first-release-r2"` for every release, tagged or not (AMENDED 2026-11-24, agreed T2/T3: the native whole-target lane is the one surviving R2 path; the `r2`/`mutation` command lanes retire with KI-199). Part 7 (DONE 2026-11-24, this package) retired `cmru-first-release`, `assay-first-release`, the `FIRST-RELEASE-R2` tracking id and the `_plan_gate` first-release branch, together with its protected-commit guard; `assay-first-release-r2` stays. Part 9 still needs the `TMPDIR`/`PYTHONPYCACHEPREFIX` A/B and a duration survey on a quiet host, including an explanation of the control variance in an isolated run; the current `io_sync = "relaxed"` setting remains in place.

**Window policy.** KI-159 (FIXED 2026-11-18) removed the per-minor window allowlist: the standing release rule above replaced KI-79's bounded windows, so this entry no longer waits on any window design.

**Claim shape (operator decision 2026-11-18).** The R2 claim is the WHOLE source, assembled from carried and re-verified results: an earlier tested candidate whose tested code locus and tests are unchanged stays the same candidate (identity-valid), so earlier work is reused instead of repeated; it is not a delta-only claim, and a delta run alone never closes this entry. What may be reused is bounded by `assay/docs/DESIGN-SUBFILE-CANDIDATE-IDENTITY.md` (section 2.2): a carried SURVIVOR may be carried pessimistically, with disclosure; a carried KILL is only a lookup hit and is re-proved by the current judge before it counts (strict mode, mandatory for release claims). Unchanged tests never authorize carrying a kill without that re-proof.

**Source.** [shard-s13-REPORT.md](docs/evidence/shard-s13-REPORT.md); KI-79 above; cmru-v7.2.4 release (2026-11-08).

## KI-142 - real releases read an external version before prepare under 7.2.4

**Status:** FIXED 2026-11-09 (`d4654148c977199cceb2d917fa042e6196678a12`; `src/cmru/cli.py`, `tests/test_release_end_to_end_real_git.py`, and release-order docs); severity: major (a real release of an external-version project fails before its first prepare step).

**Finding.** PWMCP's `cmru-v7.2.4` attempt recorded `Release version plan recorded: pwmcp (not CMRU-derived)` and then failed because `<candidate>/pwmcp/cmru.vars` did not exist. `_release_child` called KI-130's `_refuse_existing_release_targets` for every changed project before preparation; that check computed the external project's target version through `_project_release_plan` and `_external_version` (`src/cmru/version.py`) and refused the missing transaction-local file. KI-130 (`84a837fc0`) added this pre-prepare read; KI-131 (`8ee8776b6`) changes only changelog comparison and is not causal. The same release succeeds under 7.2.2 after prepare, and dry-run already prepared external inputs before reading them.

**Fix.** Preserve the early KI-130 target check for CMRU-derived versions. For a real tagged `external:VAR` project, run its selected `prepare` step in the candidate after D-001 records the null external plan, read the resulting `cmru.vars`, and refuse an existing exact target before scope metadata, candidate backup push, gate planning, build, or publication. The normal preparation phase skips the already-run step and still validates and commits declared generated outputs after the tag check. The regression uses a real `cmru release` launcher, child, and local bare Git origin; a second oracle checks that an existing external target runs no gate, build, candidate push, or publisher. Reapplying the ordering mutation makes the real-path test fail with the missing-`cmru.vars` error.

**Close when.** The focused tester-unified real-path tests pass, the order mutation fails the real release oracle for the original missing-input reason, and an already-tagged external target still refuses before gate/build/push/publish.

## KI-143 - `cmru abandon --yes` cannot classify a candidate with no scope metadata

**Status:** DOCUMENTED 2026-11-09 (initial procedure `d4654148c977199cceb2d917fa042e6196678a12`; safety follow-up `6a27f3e021d6c1eed08d406cade76b1b581ff2f8` in the recovery docs and `tests/test_docs_config_examples.py`); severity: minor (recovery friction after a failure before scope recording).

**Finding.** If a real release dies before the transaction scope sidecar is written, `cmru abandon <candidate> --yes` refuses with `release scope metadata is missing, malformed, or ambiguous`. Scope is required to identify the candidate's tag namespaces and publishers; `--yes` confirms a plan but cannot supply those facts. The original manual recipe printed status and ref queries, then ran destructive commands unconditionally; it could remove a different clean worktree or branch even when origin had the candidate branch. Its substring-only oracle also accepted inverted safety guidance.

**Fix.** Keep the fail-closed abandon behavior because bypassing absent scope would make tag and publisher cleanup unsafe. The manual pre-scope recipe now requires the canonical candidate path under the owning checkout's `.worktrees/cmru-release-*`, registration as a worktree, a CMRU release branch whose name equals `git -C <candidate> rev-parse --abbrev-ref HEAD`, a clean tree, and successful empty exact origin branch and attempt-tag queries before removal. Any failed check or query stops before the destructive commands. If scope is recorded, use `cmru abandon --dry-run`; after its checks and confirmation, CMRU removes the transaction's origin candidate branch under a lease when that branch was pushed, plus its local worktree, branch, and sidecars.

**Close when.** The recovery procedure is findable and the docs oracle executes it against a local bare origin, proving the safe candidate is removed and an outside path, branch mismatch, dirty tree, present origin branch/tag, or query error is left intact. Hand mutations that invert the safety guidance or remove path, branch-identity, clean-tree, remote-branch, or remote-tag guards fail the oracle. The real-path refusal test still confirms `--yes` cannot bypass missing scope metadata.

## KI-144 - transient GitHub checksum-sidecar failures abort release preparation without retry

**Status:** FIXED 2026-11-09 (`6a27f3e021d6c1eed08d406cade76b1b581ff2f8`; `src/cmru/hosts/github.py`, `tests/test_github_checksum_retries.py`, and resolver docs); severity: moderate (a transient sidecar outage can abort a release after its R1 gate and force the gate to run again).

**Finding.** `GitHubReleaseHost.resolve_latest` read the selected release's `.sha256` sidecar with `urlopen(..., timeout=10)` and no retry. On 2026-11-09, repeated GitHub release-asset 504 responses and 10-second read timeouts caused a `pwmcp` release build to fail after its R1 gate had passed; retrying the attempt incurred another full gate run.

**Fix.** The sidecar reader now makes at most three attempts with 2-second and 5-second delays, retrying only `URLError`, timeouts, HTTP 429, and HTTP 5xx. Other HTTP 4xx responses and invalid digest content fail immediately. The final network error retains the existing `cannot read the checksum sidecar ...: <error>` message. The opener and sleep function are injectable for tests; no CLI surface was added.

**Regression follow-up.** The 7.2.5 release gate found that existing GitHub host tests no longer intercepted checksum reads because the retry path captured `urlopen` at import time; fixed in `b855c61af` by resolving `urllib.request.urlopen` at read time.

**Fetch inventory.** The checksum sidecar was the only direct `urlopen` in `src/cmru/hosts/` with a hard-coded timeout. `GitHubReleaseHost.list_releases` and the metadata listing used by `resolve_latest` delegate to `GitHubReleases.list_releases`; `upload_asset` first reads release metadata through `GitHubReleases._request`, then uploads the asset; `download_url` only constructs a URL. Those API requests have no hard-coded timeout in the host package, and asset upload is a write. No other fetch matches this hard-coded-timeout/no-retry pattern.

**Tests.** `tests/test_github_checksum_retries.py` uses a fake opener and injected sleep to cover 504 then success, three 504s preserving the final original error, immediate 404 failure, 429/`URLError`/timeout retries, and invalid digest content without retry.

**Close when.** The focused tester-unified test file and `release-preconditions` lane pass on a clean final commit. Hand mutations that remove retry behavior and make 404 retry both fail the focused test file.

## KI-145 - CMRU-NATIVE Rust dependency lifecycle: crates source, lock writer, image cache, and advisories

**Status:** OPEN — planned, no implementation in this documentation change; severity: feature gap for Rust adoption. This is the cmru side of work package R-5 in `assay/nyxloom-trove/4-backlog.md` B247. Design authority: `reports/assay-RUST-ADAPTER-DESIGN.md` §F and §G, amended by the 2026-11-08 no-vendoring decision in `reports/hostobs-DECISIONS-20261107.md`.

**Decision.** Rust runtime dependencies, dev-dependencies, cargo tools, and the stable toolchain move together in one cmru-driven reviewed update under the 14-day freshness rule, with compatibility and fast-CVE exceptions represented as explicit reasoned overrides. The binding state is `Cargo.lock` plus cmru's resolved record and the `tester-unified-rust` image build inputs; dependencies are not vendored in Git.

**Required work.**

- Add a `.crates` version source backed by the crates.io version API, using `created_at` and `yanked` and sending the User-Agent required by crates.io policy. It covers direct dependencies and the cargo tools used by the Rust image.
- Add a cargo lock writer: run `cargo update`, then for each locked crates.io package newer than the cutoff apply `cargo update -p <name>@<version> --precise <newest-eligible>` to a fixed point. No eligible version satisfying the declared constraints is a refusal naming the crate; resolve it only through an explicit override with reason and expiry when inside the freshness window.
- Build `tester-unified-rust` with network and `cargo fetch --locked`; record the toolchain and every cargo-tool version as image build args. Any `Cargo.lock` or dependency-tool change requires an image rebuild.
- Keep the tripwire at gate time: the image cache and `Cargo.lock` must agree, or the offline locked precheck fails loudly naming the missing crate. There is no `cargo vendor`, vendor-size tripwire, or re-vendor diff under the amended decision. Finish with `cargo metadata --offline --locked` as the image/lock smoke test.
- Extend `cmru versions check` with `cargo deny check advisories` against a fetched advisory database. An advisory against a locked version prints the exact override to add, using cmru's existing version/reason/expiry exception shape.
- A cargo-mutants or cargo-llvm-cov update must rerun assay's Rust qualification in the Rust image. A report-format change is a loud failure for a fixture refresh, never a silently accepted parser change.

**Acceptance.** A dry resolve against the hostobs workspace produces one reviewed update record and a rebuildable image input set with no vendored tree. Offline locked metadata succeeds from the rebuilt image; a deliberately missing cached crate names that crate and fails; an unyanked eligible package moves at the 14-day boundary; an in-window package stays pinned unless an explicit reasoned override is recorded; an advisory produces the exact override; and malformed or stale image inputs fail closed.

## KI-146 - abandon cannot retire a release candidate after the same scope was released under another transaction

**Status:** OPEN (filed 2026-11-10); severity: should-fix (a stale, already-pushed candidate cannot be retired through the supported lifecycle); no implementation in this documentation-only filing.

**Problem.** `cmru abandon` classifies origin release-tag refs against the pre-attempt snapshot and refuses when any selected-scope tag changed during the candidate's transaction. That rule is necessary while the candidate could still be the transaction that published those tags, but it has no legitimate path for a candidate made obsolete by a later transaction. A candidate for `ciu-v7.24.0` was withheld after `ciu-v7.24.0` and `ciu-v7.24.1` had already been released under another transaction, with the refusal:

`origin contains selected-scope release tag refs that changed during this transaction`

The operator was left with a clean retained worktree and its sidecars, an origin candidate branch, and no supported way to prove it safe to remove. There are also four remote-only stale `cmru-release-*` branches that need one repeatable read-only audit.

This is distinct from KI-29, KI-35, KI-98, and KI-143: those concern remote-only/sidecar classification, later release refs, and missing scope metadata respectively; none supplies a proof that another transaction already superseded this candidate's intended release.

**Evidence.** The controller session record 2026-11-10 records the stale ciu 7.24.0 candidate, the later 7.24.0/7.24.1 publications, the exact refusal quoted above, and four remote-only stale branches. The record identifies both the stale local candidate and the remote-only branches as cleanup work that could not use the existing abandon verb.

**Proposed minimal solution.** Add an explicit already-released mode rather than weakening the current unchanged-during-transaction check:

1. `cmru abandon BRANCH --superseded-by TAG --dry-run` reads the branch's release scope and intended target, requires an exact same-scope published `TAG` on origin, and verifies its release/source record belongs to a different transaction. It prints both the candidate identity and the superseding release identity.
2. With `--yes`, the mode may remove only the named candidate worktree/branch and sidecars, deleting the origin candidate branch under an exact force-with-lease check. It must not remove tags, Releases, assets, or `origin/main`; a local attempt tag belongs to the old transaction and remains outside this cleanup unless an existing proved orphan-tag path already owns its removal.
3. Record the one-time audit of the four known origin-only `cmru-release-*` branches using read-only supported inspection: branch OID, scope, intended target if recorded, whether the target is published, superseding tag/release, local availability, sidecars, and classification (`retirable`, `needs-fetch`, `unique-commits`, `unscoped`). Use the supported retire path for every branch classified safe; classify the rest with named blockers instead of deleting them.
4. Add a permanent `cmru abandon --audit-remote` interface only if this audit establishes a recurring operator workflow. The four-branch inventory alone can be retained as one-time evidence and does not justify a second lifecycle surface.

**Where.**

- `cmru/src/cmru/cli.py`: `_abandon_locked`, `_abandon_remote_candidate`, and the selected-scope tag-change refusal.
- `cmru/src/cmru/transaction.py`: `abandon_workspace` and `retire_remote_candidate`.
- `cmru/docs/SPEC.md` and `cmru/docs/RELEASING.md`: abandon classification and exact retained-state contract.
- `cmru/tests/test_release_transaction*.py` and the focused abandon CLI tests.

**Acceptance test idea.** Against a local bare origin plus an expired transaction fixture, prove that the current default still refuses a candidate when a same-scope tag appeared out of order. Then prove `--superseded-by ciu-v7.24.1 --yes` removes only the stale candidate worktree/branch and sidecars after verifying the exact tag/OID and a different release transaction. A tag from another scope, a missing tag, a moved remote branch, unique unmerged commits, or a missing sidecar proof must refuse before mutation. The retained four-branch audit must classify every fixture without changing a ref; if a recurring `--audit-remote` workflow is added, its focused tests must prove the same read-only result. Hand-removing the exact-lease or same-scope check must fail the corresponding focused test.

**Close when.** The stale candidate is retired through the exact same-scope/different-transaction proof, every unsafe case refuses before mutation, and the four-branch audit records a supported classification and disposition for each ref, with focused tests and the abandon documentation updated. A recorded operator decision to keep the remaining refs as named manual-only known exceptions also closes the cleanup item when it records each ref, why removal is unsafe, and the supported recovery procedure.

**Priority.** Should-fix. Leaving stale pushed candidates is an operational and audit hazard, while the explicit proof keeps the existing fail-closed default intact.

## KI-147 - `tester-gate --enable-docker` checks the DinD image only when the long gate reaches the sidecar launch

**Status:** OPEN (filed 2026-11-10); severity: should-fix (a known missing prerequisite discards an already-completed long unit gate before a one-line actionable error); no implementation in this documentation-only filing.

**Problem.** `--enable-docker` resolves a digest-pinned `docker@sha256:<digest>` image and `_dind_start_argv` sets `--pull=never`. If that image is absent from the local Docker store, the failure appears only when `dind_sidecar()` runs after the project's unit phase. Docker exits 125, which is reported as an infrastructure failure even though the exact missing prerequisite and the exact pull command were knowable before the lane started.

**Evidence.** The controller session record 2026-11-10 records ciu 7.24.1 gate attempt 1 losing a six-minute unit run when `--enable-docker` reached `docker run --pull=never docker@sha256:<digest>` and Docker exited 125 because the pinned image was not present locally.

Cross-reference KI-44: that hardening already requires and validates digest pins; KI-147 is the missing local-presence and actionable-preflight half at the sidecar boundary.

**Proposed minimal solution.** Add one shared DinD local-image preflight that captures `docker image inspect <resolved-image>` and use it at both boundaries:

1. CMRU's release preflight runs it after the changed `release_names` are known and before `_prepare_release_projects`, `_run_release_gates_on_exact_head`, or any `[steps.run-tests]` command. For every selected project's release command containing `cmru tester-gate --enable-docker`, resolve the same injected DinD image and options that `run_project_step` will give that command.
2. The existing tester-gate preflight keeps the same check at its own sidecar boundary as defense in depth for direct invocations. It resolves the pinned image immediately after configuration resolution and before launching the workload container.

An absent image at either boundary refuses with `PREREQ_MISSING` (or the established infrastructure prerequisite exit code), names the pinned image, and prints the literal remedy `docker pull <resolved-image>`. A present image continues with the resolved image ID disclosed; `docker image inspect` transport failure is an infrastructure refusal, never "image absent". `--dry-run` reports the same absent/present fact and remedy without launching the sidecar or workload. Never pull implicitly. Do not change `--pull=never`: explicit presence checking preserves the hermetic boundary.

**Where.**

- `cmru/src/cmru/cli.py`: `_release_child` and a release-start preflight that inspects every selected Docker-enabled `run-tests` command before the per-project prepare/gate loop.
- `cmru/src/cmru/tester_gate.py`: `resolve_dind_image`, the shared image-presence probe, `_dind_start_argv`, `dind_sidecar`, and the main `preflight` block.
- `cmru/tests/test_tester_unified_image.py` and the release transaction/precondition tests: fake-Docker boundary and release-ordering cases.
- `cmru/docs/CONSUMERS.md` and `cmru/docs/SPEC.md`: the `--enable-docker` prerequisite and remedy.

**Acceptance test idea.** With a fake Docker that reports an absent image, assert tester-gate refuses before its workload command, names the digest pin, and prints `docker pull <image>`. More importantly, use a release fixture whose CIU-ordered `run-tests` step has a Docker-disabled unit/coverage command first and an `--enable-docker` enrollment command second; an absent-image release preflight must stop before the first command records any invocation. With a present image, assert the image ID is disclosed and both commands proceed in order. A fake Docker inspect transport failure is an infrastructure refusal, never "image absent". Hand-removing the release-start preflight, checking only at the second command, or reversing the absent/present branch must fail the ordering oracle.

**Close when.** The standalone and release-order absent/present/transport cases pass on a clean final commit, a missing image prevents every declared `run-tests` command from starting and prints the pinned image plus `docker pull` remedy, and the release/tester-gate prerequisite documentation describes the early refusal. `--pull=never` remains unchanged and covered.

**Priority.** Should-fix. The check is small and deterministic, and it prevents repeated loss of multi-minute unit work under a known, easily fixed host condition.

## KI-149 - stack image pins are hand-copied and floating tags are outside `cmru versions`

**Status:** OPEN (filed 2026-11-11); severity: should-fix (supply-chain freshness and drift gap); reporter: the netcup-api-filter (naf) controller session; no implementation in this documentation-only filing.

**Problem.** `cmru versions` resolves declared targets under the age window, while the ciu stack files that actually pull images carry hand-copied tags marked "pinned from versions/oci-images.json". Only a consumer-written drift test guards the copy. Images with floating tags are not version targets at all, so no command flags them even though the operator rule requires every container image to stay current within the 7-day age window.

**Evidence.** naf's `cmru.toml [versions.targets]` declares only `oci.mailpit` and `oci.powerdns-auth`. `tooling/backend-powerdns/ciu.compose.yml.j2` line 38 still uses `image: alpine:latest`; `tooling/geoip-mock/ciu.defaults.toml.j2` and `tooling/netcup-api-mock/ciu.defaults.toml.j2` pull a moving `python:3.11-slim` tag. naf's `tests/test_version_pins.py` is the only guard. This is distinct from KI-85 (a non-OCI package pin with no target), KI-119 (cross-repository pinned files), and KI-124 (OPEN, proposing an OCI HEAD/digest scan design): those improve declared targets or other artifacts, not undeclared/floating stack images.

**Proposed minimal solution.** (1) Add an explicit stack-image file scope to versions configuration and make `cmru versions check` fail when any image in that scope is `latest`, a bare minor/moving tag without a recorded digest resolution, or a tag not represented by a declared/managed resolution. Invoke the same check in the CMRU release gate. Refuse an empty or missing scope rather than silently scanning the estate. (2) Provide one supported way for resolved pins to reach the consumer file without hand copying: a narrow `cmru versions apply` that writes only those managed tags with dry-run, atomic update, and rollback, or a generated include consumed by the templates. The check compares the recorded resolution and the effective consumer value and refuses drift. Reuse KI-121's registry economy and, once implemented, KI-124's proposed HEAD/digest scan design rather than adding a second resolver.

**Where.**

- `cmru/src/cmru/versions.py`: `check` dispatch, `_resolve_all_for_command`, `_run_resolve`, recorded OCI output, and the new stack-file scope/scan.
- `cmru/src/cmru/version_config.py`: validation for the stack-image file scope and managed placeholder/tag grammar.
- `cmru/tools/run_release_gate.py` and `cmru/run-gate.toml`: the release-gate invocation of the checked versions surface.
- `cmru/tests/test_versions.py` plus focused stack-file and apply/drift fixtures.
- `cmru/README.md`, `cmru/docs/DESIGN-GUIDE.md`, and `cmru/docs/CONSUMERS.md`: scope, floating-tag refusal, and apply/generated-include workflow.

**Acceptance test idea.** Fixture stack files contain `latest`, a moving minor tag, an exact tag without a resolution record, and a resolved exact tag plus digest. `cmru versions check` refuses each of the first three by file/image and passes the fourth; the release-gate fixture blocks on the same finding. `apply` or its generated include updates only managed values, `--dry-run` leaves bytes unchanged, and a hand edit or stale resolution makes `check` fail. Removing the floating-tag rule, digest/source binding, or consumer-file comparison makes the matching oracle fail.

**Priority.** Should-fix. Floating images bypass the estate freshness policy entirely, and hand-copied pins make drift detection a consumer-only convention.

**Close when.** Declared stack-image scopes reject floating/unresolved tags in `check` and the release gate, resolved values reach consumer files through the one documented mechanism, drift is refused with a focused oracle, and all three user documents pass on a clean final commit. If implementation review shows the file-update mechanism is separable from the scan contract, it may be carved into its own entry; the scan and fail-closed gate behavior remain here.

## KI-156 — tests must scope process-wide `os.*` syscall fakes to the descriptor or path under test

**Status:** OPEN (filed 2026-11-12); the observed CMRU hazards are fixed in the
pytest 9.2 audit branch. Pytest 9.2 calls `os.fstat` during capture and
teardown. The release-snapshot, credential-pipe, release-writer, retained-
output, and snapshot-reader tests originally replaced shared `os.write`,
`os.fdopen`, `os.open`, `os.close`, `os.read`, or `os.lstat` with incomplete
or raising fakes for every caller. They now match the synthetic descriptor or
fixture path under test and delegate every unrelated call to the saved real
function.

**Contract.** A process-wide `os.*` patch must prove the fd/path is the one
under test. It may affect only that call and must delegate unrelated calls to
the real function. The original short-write, partial-file cleanup,
descriptor-close, and filesystem-indeterminacy oracles remain mandatory.

**Close when.** No non-delegating exact-symbol test patch remains in CMRU,
the registered CMRU unit lane passes on a clean final commit, and a deliberate
removal of an unrelated-call fallback is shown to fail the owning focused
test.

## KI-150 - temporary Git repository creation in the full suite is not the bottleneck

**Status:** CLOSED BY DESIGN 2026-11-16; severity: low. The measured suite used 40,571 Git processes (56.8 s wall / 12.6% of the lane; 21.9 s CPU / 4.9%), of which repository setup was 21.4 s wall / 4.8%. A template is estimated to save only 15–20 s, while 30 of the 40 slowest tests do not use repositories. Keep the current isolated per-test repositories; let the W3 duration survey select the next optimization target, and reopen only if new measurements show repository setup is material. No implementation is justified by this evidence.

**Finding.** CMRU's full suite creates many temporary Git repositories, but repository setup is not the main cause of the roughly 450-second coverage lane. A host study measured 40,571 Git executables in the lane. They consumed 56.8 seconds of wall time (12.6% of the lane) and 21.9 seconds of CPU (4.9%). The repository-setup subset alone was 21.4 seconds wall (4.8%): 1,200 `init`, 397 `clone`, 835 `worktree`, 1,709 `add`, 1,708 `commit`, and 2,055 `config` invocations. The suite also created 221,512 files, about 34 per test.

A session-scoped template repository cloned per test with local hardlinks or btrfs reflinks could save an estimated 15-20 seconds, about 4%, and its absolute ceiling is the 12.6% spent in all Git execution. The benefit is therefore bounded and modest before considering template invalidation, cleanup, cache-location, and reflink-fallback complexity. A btrfs-reflink variant additionally requires the lane temporary root to be on the `/srv/cow` filesystem through `RUN_GATE_TMPDIR`, which is tracked by run-gate RG-258.

Only 10 of the 40 slowest tests use repositories (`test_release_end_to_end_real_git` and `test_bootstrap_from_zero_sequence` are named examples). The other 30 are Docker-context, pip/virtual-environment, and installer tests. The W3 durations survey should direct optimisation work to those tests rather than to repository setup.

**Decision.** Keep temporary repository creation as a low-priority known issue / by design until the duration survey contradicts this measurement. Do not add a template-repository abstraction solely from the initial assumption that Git setup was the bottleneck.

**Proposed minimal solution.** First record this measured disposition. When W3 ranks the slow tests, inspect the Docker-context, pip/virtual-environment, and installer fixtures at the top of the list. If a repository optimisation is still justified then, prototype one session-scoped bare template and clone each test from it with `git clone --local` hardlinks, or use a btrfs reflink only when the resolved lane temporary root is on `/srv/cow`. Preserve per-test isolation: every test must receive a writable repository independent of its siblings, and a failed or interrupted clone must not contaminate the template.

**Where.**

- CMRU test fixtures that create temporary repositories, beginning with the two named slow tests.
- The session/lane temporary-root resolution used by the `coverage` lane and the `RUN_GATE_TMPDIR` placement decision owned by run-gate RG-258.
- The W3 durations survey/report, which owns selection of the actual next optimisation target.
- No production release-path code is changed by the known-issue disposition.

**Acceptance test idea.** For the disposition, a report or decision records the 450-second lane, 40,571 Git executions, 56.8-second wall / 12.6% total, 21.9-second CPU / 4.9%, 21.4-second setup wall / 4.8%, and the 10-of-40 repository-use split, then names the W3 duration survey as the next selector. If a prototype is attempted, run it only after showing that the selected top tests justify it; prove independent repositories under parallel tests, clean template reuse after success and failure, and a measured reduction of at least 10% in total lane wall against the current implementation while preserving every test verdict. A hardlink or reflink case must refuse or clone normally when the resolved temporary root is not on a compatible filesystem; it must never silently claim copy-on-write reuse.

**Close when.** Either a recorded decision retains the current setup by design after naming the W3 follow-up target, or an implemented and documented prototype measures at least a 10% reduction in total coverage-lane wall with unchanged or improved test results, complete cleanup, and no cross-test repository aliasing. A later W3 survey showing repository setup has become material reopens the item with the new exact measurement rather than relying on this snapshot.

**Priority.** Low. The measured saving is around 4% in the optimistic template case and cannot exceed 12.6%; the 30 non-repository tests among the 40 slowest are the stronger optimisation lead.

## KI-151 - the T3 `r2` lane treats bundled local CMRU tags as published

**Status:** OPEN, added with the T3 lane declaration; severity: minor (baseline authenticity depends on the controller). The explicit `r2` lane builds `CMRU_ASSAY_BASELINE_FACTS` from local tags because its tester container has no publisher credentials or origin query.

**Finding.** `tools/local_baseline_facts.py` can prove that the selected base exists locally and is in HEAD's ancestry, but local refs alone do not prove that origin published them. The T3 controller must verify the bundled CMRU release tags against origin before this lane runs. A direct invocation against an arbitrary checkout could otherwise use a fabricated local tag as its R2 base.

**Fix direction.** Complete the host rehearsal through the T3 controller and verify that it bundles the published release tags used by the explicit base check. If the controller cannot prove that boundary, add an origin-authenticated preflight before allowing the lane to run outside its managed checkout.

**Close when.** The controller rehearsal proves the selected published tag is bundled, accepted as the explicit base, and the campaign resumes from the last completed candidate after a budget exit; otherwise keep this issue open and record the missing guarantee.

## KI-152 - R2 resume reruns survivors and timeouts without advancing

**Status:** CLOSED/FIXED 2026-12-13 at `527bc158a`; severity: should-fix (repeated full-suite
execution could consume the host window without advancing the campaign).

**Finding.** Before this fix, resume reused only validated `killed` candidate outcomes. Every
`survived` or `crashed` candidate, including a timed-out candidate, was run again. At the
shared 600-second candidate timeout, about 40 early non-killed candidates could fill a
seven-hour attempt before later candidate indexes were reached. Shard s12 had already recorded
136 survivors. Repeated attempts could spend their available time re-running the same early
candidates without completing new work.

**Proposed minimal solution.** Reuse a prior `survived` result only when the campaign, source, test, and fixture fingerprints match and its evidence proves a complete normal run with no resource or process-tree events. Continue rerunning timed-out, crashed, incomplete, eventful, and unknown outcomes.

**Where.** `tools/mutation_campaign.py` resume validation and candidate dispatch; the campaign evidence schema and focused resume tests.

**Acceptance test idea.** Seed a campaign with more than 40 leading survivors that have matching fingerprints and complete clean evidence, plus a timeout candidate. On resume, assert the clean survivors are reused, the timeout is run again, and a higher new candidate index completes. Change a fingerprint or add an event to one survivor and assert it is rerun.

**Priority.** Should-fix. Repeating many expensive survivors can prevent an otherwise resumable full R2 campaign from reaching later candidates.

**Fix and oracle.** `_clean_survivor_evidence()` now requires a `survived` outcome, a normal
zero-exit termination, no descendants or advisories, zero deltas for every cgroup resource
event counter, and a complete clean process-tree proof with no signal or descendants. `_resume_results()`
reuses such survivors only after the campaign identity, product source, Assay source, test
suite, fixture closure, silence policy and candidate identity all match. Missing or mismatched
fingerprints, timeouts, crashes, malformed or incomplete evidence, and eventful results select
the candidate for a fresh run.

`test_resume_reuses_41_survivors_and_advances_past_a_timeout` seeds 41 clean leading survivors,
a timeout, and an unjudged later candidate. Resume reuses indexes 0–40, dispatches only indexes
41 and 42, and completes both without changing mutation verdict semantics. Separate witnesses
prove campaign, Assay-source, test, and fixture fingerprint changes rerun the survivor, as do
resource and process-tree events.

**Close when.** Resume reuses only fingerprint-matched survivors with complete clean evidence, reruns every timeout and incomplete or eventful outcome, and a focused bounded campaign proves progress beyond more than 40 earlier survivors without changing mutation verdict semantics. Closed at `527bc158a`; the clean final code head passed the registered `r0-r1` lane.

## KI-157 — automatic local-main synchronization reports a non-current ref failure when `main` is checked out elsewhere

**Status:** FIXED 2026-11-16; severity: minor. Focused real-Git coverage verifies the linked-worktree refusal, derived path, exact fast-forward remedy, no `branch -f`, and unchanged local main ref. The full R0/R1 suite exposed three existing `subprocess.run` test doubles that also intercepted the new shared-worktree inventory call without captured output; those tests now stub the inventory boundary directly. Additional registered coverage exercises inventory errors, duplicate `main` worktrees, and prunable entries; the focused selectors passed 407 tests with `run-gate survivor-regressions --allow-dirty -- tests/test_noncli_final_branches.py tests/test_remaining_core_adversarial.py tests/test_version_transaction_remaining.py`. No real remote was contacted.

**Problem.** After a successful non-feature-source release, `_sync_local_main_result` tries `git branch -f main origin/main` when local main is not checked out in the transaction checkout. When local `main` is checked out in the shared main worktree, Git refuses to update that checked-out ref. CMRU currently reports `Could not sync local main automatically: updating the non-current local main ref failed; local main was left untouched. Inspect the ref and synchronize it manually.` The "non-current" wording is false in the reported case, and "inspect the ref" does not tell the operator the safe remedy: fast-forward the main worktree from the controller command line.

**Reproduced 2026-11-14 while releasing cmru 7.3.1 (driven by the installed 7.2.5.dev149 controller):** after the release completed (and also after the rolled-back first attempt, see KI-168) the log shows `fatal: cannot force update the branch 'main' used by worktree ...`, then "Could not sync local main automatically: updating the non-current local main ref failed". The successful release needed only `git pull --ff-only` in the main worktree to synchronize it.

**Proposed minimal solution.** Derive whether any worktree currently has `refs/heads/main` checked out using `git worktree list --porcelain`. If so, do not attempt `git branch -f`; return a refusal that names the derived main worktree and the exact non-destructive remedy `git -C <main-worktree> pull --ff-only` so CMRU's message prescribes a fact read from the repository. Document that CMRU leaves shared `main` checkout synchronization to its owner and never force-updates a checked-out branch. If a safe transactional fast-forward is implemented later, preserve the same ownership/concurrency refusal.

**Where.** `cmru/src/cmru/transaction.py` `_sync_local_main_result` and its local-main comparison branch; `cmru/tests/test_release_transaction.py` near the existing non-current-main failure test; `cmru/README.md` and `cmru/docs/RELEASE-TRANSACTIONS.md` successful-release cleanup guidance.

**Acceptance test idea.** With `main` checked out in a second linked worktree while the release checkout is on another branch, a successful release emits the main worktree's derived path and `git pull --ff-only` remedy, performs no `git branch -f`, and leaves both refs untouched. With no worktree holding `main`, the existing safe update path still succeeds. A failed fast-forward in the consuming main worktree names that exact operation and preserves its diagnostics without claiming the branch was non-current.

**Priority.** Minor and cosmetic, but the command currently tells an operator to inspect when the correct fast-forward remedy is already derivable.

**Close when.** A checked-out local-main worktree is detected and named, the final diagnostic gives the correct owner-scoped `git pull --ff-only` remedy, no force-update is attempted against a checked-out branch, and focused real-Git tests plus synchronized release documentation pass on a clean final commit. Closed by the linked-worktree inventory guard and documentation updates in `4d36980b8d6f3ed7533da2f900b955c06075cb1f`.

## KI-158 — release outputs retained inside their caller's `rel-*` worktree disappear when that outer worktree is removed

**Status:** FIXED 2026-12-13; filed 2026-11-12 from the nyxloom 0.13.0 release incident; severity was should-fix (successful release evidence could be silently destroyed during routine worktree cleanup). Implementation and regressions landed in `55ab0377e`, `dd62bff05`, `7be38b0b8`, and `869d867b4`. The review's preflight-ordering defect is fixed in `ecc0e35f9` and `2661dfd73`; the whole-diff self-review added direct resolved-retention witnesses in `561a2f192`, and the synchronized user documentation landed in `c8c1ef055`.

**Problem.** `retain_success_outputs` correctly moves logs, declared artifact directories, and declared gate evidence out of CMRU's internal transaction worktree before removing it. Its destination is relative to the caller's `repo_root`, however. When the whole release is driven from a `rel-*` worktree, successful output is retained under that outer worktree, for example `nyxloom/artifacts/nyxloom-v0.13.0` and project release logs under `logs/cmru-release`. Those paths are Git-ignored, so a later `git worktree remove` sees a clean checkout, removes the directory, and deletes the retained evidence. The nyxloom 0.13.0 incident lost both paths this way.

**Proposed minimal solution.** Make retention durable independently of the caller checkout. The preferred route is an explicitly configured drain root supplied to `cmru release`; copy each already-validated retention coordinate there with the same immutable-ID and hash-manifest contract, and fail closed if the destination is absent, unchecked, or already occupied. Do not invent a machine-specific archive default. When no durable destination is configured, print one prominent completion warning before returning success that names the retained paths and states they live in a removable worktree, with the exact supported remedy. Advise the existing controller `release-from-wt.sh` workflow to provide/configure the drain root and to verify it after release rather than relying on its current pre-release-only archive.

**Where.** `cmru/src/cmru/transaction.py` `retain_success_outputs`; `cmru/src/cmru/cli.py` successful-release retention and final completion report; release configuration/docs (`cmru/README.md`, `cmru/docs/RELEASE-TRANSACTIONS.md`, `cmru/docs/CONSUMERS.md`); `scripts/controller/release-from-wt.sh` and its documentation for an explicitly configured durable destination; retention tests including a linked `rel-*` caller checkout.

**Acceptance test idea.** Run a successful release from a linked `rel-*` worktree. With an explicit durable destination, the exact logs/artifacts/evidence coordinates and manifests exist there after the outer worktree is removed and no source coordinate is left mutable. Without a destination, completion emits the warning naming every retained path and the supported transfer/configuration remedy. An absent, escaping, symlinked, or already-populated destination refuses before worktree cleanup and preserves the internal transaction for inspection. Removing the post-success durability operation or omitting the warning makes the focused oracle fail.

**Priority.** Should-fix. Release evidence must not depend on whether an operator later removes the checkout that happened to launch the release.

**Close when.** Every successful release either drains its validated retained outputs to an explicitly configured durable location with integrity manifests or emits an actionable no-destination warning naming them; a linked-worktree removal cannot silently erase the only retained copy; focused retention/caller-worktree tests and all three user documents agree on a clean final commit.
## KI-153 - R2 preflight fixture uses the retired Assay process-tree evidence shape

**Status:** FIXED 2026-11-12 in this work item; implementation commit is recorded in the latest closeout table. Severity: major (the R2 lane fails before campaign startup).

**Finding.** `tools/test_mutation_campaign.py` supplied process-tree evidence from the old wire format. Assay's current `ProcessTreeEvidence` requires `assay-process-tree/2`, including `signal` and `descendants`; the obsolete fixture caused six resume tests to fail on the lane's first preflight step.

**Fix and oracle.** The shared fixture now matches Assay's current wire schema and a regression parses it through Assay's `ProcessTreeEvidence.from_dict`. The legacy resume cases include schema 5 and continue to refuse old campaign evidence. The original six failures were reproduced by the registered `r2` lane on origin/main at `140d3f3e93f5c1c0e6905114afa3341f1a63e1a1`.

**Close when.** The `release-preconditions`, `r0-r1`, `survivor-regressions`, and `r2` preflight pass on a clean final head; the T3 campaign result remains tracked by KI-141.

## KI-154 - R2 cannot bind Assay's declared sibling package roots

**Status:** FIXED 2026-11-12 in this work item; implementation commit is recorded in the latest closeout table. Severity: major (the current Assay source layout is refused before campaign startup).

**Finding.** Assay declares `../libraries/cowtree/src` and a named `package-dir` root in its `pyproject.toml`. CMRU rejected every parent-relative root, and its pre-install dirty-source check covered only the `assay/` subtree. That prevented the R2 campaign from starting with the current in-repo Assay layout and could omit edits to a declared sibling package from source identity checks.

**Fix and oracle.** CMRU now accepts declared roots only when their resolved paths remain within Assay's Git worktree, supports valid named `package-dir` keys, and refuses symlink components, symlink entries, and roots outside that worktree. Git cleanliness, install-preflight, and resume history comparisons use worktree-relative pathspecs for every declared root. Regressions exercise the current sibling layout, modified sibling source before editable install, outside-worktree refusal, and symlink-component refusal. The host rehearsal's origin/main run reproduced the original parser refusal; its exact rejection and patch are retained with the rehearsal evidence.

**Close when.** The focused CMRU tests pass and hand mutations that omit sibling roots from the install/status and resume-history checks fail their respective oracles.

## KI-155 - R2 crashes on Assay's tuple resource-limit evidence contract

**Status:** FIXED 2026-11-12 in this work item; implementation commit is recorded in the latest closeout table. Severity: major (the campaign crashes after the baseline control).

**Finding.** CMRU treated `ResourceLimitEvidence.between(before, after)` as one evidence object and accessed `.limit_hit`. Current Assay returns `(ResourceLimitEvidence, advisory_details)`, so the control run raised `AttributeError: 'tuple' object has no attribute 'limit_hit'`.

**Fix and oracle.** The campaign now unpacks the evidence and advisories, uses the evidence object for the event verdict, and retains advisory details for baseline and candidate results in resume-compatible evidence schema 6. A regression changes configured cgroup limits without an event and checks that the `limit_hit` verdict stays false while advisory details are serialized. The host rehearsal reproduced the tuple-return crash after its control run.

**Close when.** The resource-advisory regression and registered R2 preflight pass; hand mutations that treat the tuple as an evidence object or drop recorded advisories fail the oracle. KI-141 remains open until the actual T3 campaign is recorded.

## KI-159 - KI-79 release windows need a policy that does not require a new edit for each minor

**Status:** FIXED 2026-11-18 in `0e6e28f8b`; severity: minor (release-window maintenance). Operator decision 2026-11-18 (verbatim): "change/remove rule. like we agreed for any release: need R1,R3 (full branch coverage and canary) and review for no hollow tests and no issues, then release. R2 runs async." The window allowlist was removed instead of rolled or declared: a release of any version passes the gate path identically (`tools/run_release_gate.py` `_validate_postponement`; tests `tests/test_release_gate.py`, `tests/test_release_gate_provisional.py`, `tests/test_release_gate_preconditions.py`).

**Problem (resolved; kept as history).** KI-79's explicit bounded windows were extended one minor line at a time. Each extension needed synchronized gate, test, changelog, and user-documentation edits; a missed bound could refuse the next release before its gates ran (it blocked cmru 7.4.0 on 2026-11-18).

**Resolution.** The operator removed the window instead of choosing a rolling policy: the release gate is R0/R1 plus R3 for every version, the independent review is a controller hand-off requirement, and R2 is owed asynchronously on the latest release (see Status; the owed R2 stays tracked in KI-141).

**Close when (met).** The version-window allowlist, its precondition and its tests are removed and the lane is named `release-gate`.

## KI-160 - successful promotion can exit 1 before retaining artifacts when declared gate evidence is missing

**Status:** FIXED IN THIS BRANCH `promotion-20261213`; formerly OPEN (filed 2026-11-12); severity: major (post-promotion reporting and release evidence).

**Finding.** The `cmru-v7.3.0` release completed its tag, wheel publication, push, and promotion, then exited 1 while retaining outputs because `cmru/cmru.toml` declared `coverage.json` even though Assay produced it only inside its isolated lane snapshot. The missing path caused the all-or-nothing retention pass to stop before collecting either gate evidence or built artifacts. Correcting CMRU's declaration to `.assay` removes this trigger, but a different missing declared path can still make a publicly promoted release appear to have failed and leave no retained artifact directory.

**Trade-off.** Warning and retaining available artifacts would avoid reporting a promoted release as failed, but could present incomplete audit evidence as a successful retention result and weaken the all-or-nothing contract. Keeping exit 1 is honest about the retention failure but obscures that publication and promotion already succeeded. Design a distinct post-promotion degraded outcome before changing this behavior; a warning must not imply rollback or complete evidence.

**Close when.** A regression reproduces a missing evidence path after successful publication and promotion, and a separately reviewed outcome reports publication state accurately while retaining valid artifacts and clearly identifying incomplete evidence.

## KI-161 - `cmru versions resolve` and `cmru versions init` rewrite `cmru.toml` and drop comments (and can change multi-line string values)

**Status:** FIXED 2026-11-18 in `7b3364a7b` (merged into main by `5f862034b`; option a, surgical text edits: `versions.py` `_edit_versions_text`; tests `tests/test_versions_surgical_edit.py` and `tests/test_versions_surgical_refusals.py` cover the Close-when fixture for `resolve` and `init`, SPEC section on the versions commands); formerly OPEN (filed 2026-11-13); severity: minor (silent loss of hand-written documentation; no functional effect). Found in netcup-api-filter with cmru 7.3.0. CHANGES `[Unreleased]` documents the fix (`fix(cmru): make cmru versions resolve and cmru versions init edit cmru.toml as text ...`).

**Evidence.** In netcup-api-filter, branch `pdns51`, the commit that ran one `cmru versions resolve` (`netcup-api-filter@9847b7b`, "chore(versions): record the PowerDNS 5.1.5 resolution") removed two hand-written comments from `cmru.toml`: a comment on the python314 target and a multi-line "partial migration" marker the previous commit had put directly above the `[versions.targets."oci.powerdns-auth"]` table. The resolved values were rewritten correctly; only the comments disappeared, so the marker that made a half-migrated state detectable was erased by the very command meant to complete it.

**Cause (read from source).** `cmru/src/cmru/versions.py` `_update_versions_file` parses the document, mutates a copy of the `[versions]` table and calls `_replace_versions_region`. That function deletes the line range of EVERY `[versions...]` block (each block runs from its header to the next `[` header, so comments between two versions tables belong to the preceding block and are removed too) and inserts a fresh rendering from `_render_versions_toml`, which writes only key/value pairs. A document-wide `re.sub(r"\n{3,}", "\n\n", ...)` at `versions.py:221` also collapses runs of blank lines everywhere in `cmru.toml`, including inside multi-line string values (reproduced by the reviewer: a value with two consecutive blank lines loses one), so this is value-changing data loss, not only formatting; the fix must scope or drop that substitution. Comments before the first versions table survive, and so do comments after the first non-versions header that follows the last versions block; a comment directly above that following non-versions table belongs to the preceding versions block and is deleted too. When a non-versions table sits between two versions tables, its leading comment is deleted and the versions content is hoisted to the first versions position. Any rewrite drops the comments even when no value changes (only the `rendered != original` guard protects files that have none).

**Other commands.** The tool-dependency pin rewrite (`cmru/src/cmru/tool_deps.py` `_rewrite_tool_dependency_toml`) and `standards._update_project_revision` document and implement surgical text edits of one marked region (rest of the file byte-for-byte unchanged), so they do not show this defect. `cmru versions init` writes through the same `_replace_versions_region` (`versions.py:1229`) and drops comments the same way (reproduced by the reviewer); `resolve` and `init` are the only two writers with the defect. `cmru versions check` is read-only; the tool-dependency pin rewrite (`tool_deps.py` `_rewrite_tool_dependency_toml`), `standards._update_project_revision` and `cmru dependencies --write` (marked comment block only) are surgical edits and lose nothing; `cmru init` refuses to overwrite an existing file; release version bumps never write `cmru.toml`.

**Expected.** Either (a) a round-trip edit that preserves comments and ordering of the region (surgical per-key text edits in the style of `_rewrite_tool_dependency_toml`, or a comment-preserving TOML library), or (b) an explicit documented contract that the `[versions]` region is machine-owned, with a supported place for hand-written notes (for example a reserved comment block that is never rewritten) and a `--dry-run` diff that shows what would be lost.

**Close when.** A regression test runs `cmru versions resolve` AND `cmru versions init` on a `cmru.toml` with per-target comments, a hand-written marker comment above a target (between two versions tables), a comment directly above a non-versions table that follows the region, and a multi-line string value containing consecutive blank lines, and asserts every comment and every value is byte-identical afterwards (option a); or the documented contract plus a test that the tool refuses or warns before discarding comments (option b; note `resolve --dry-run` currently prints a report only, not a file diff, so a dry-run diff is new behaviour); and the writers of `cmru.toml` are listed with the same guarantee.

## KI-162 - `cmru handler bundle-build` silently drops, or refuses with an error, files whose names end in `.env` or `.pem` (a runtime catalog `app-defaults.env`, the vendored `certifi/cacert.pem`)

**Status:** FIXED (CMRU implementation and regressions in `f2b56b12743f6a764bbadefa8b937c1bd642b32f`, released in cmru 7.3.1; the naf equivalence build ran on 2026-11-14 and was EQUIVALENT, see **Acceptance evidence** below); severity: HIGH. Found by the netcup-api-filter canary (naf branch `bundle1`, commit `netcup-api-filter@b55cd10`, not merged).

**Observed (run).** In the scratch project below the copy-only config exits 0 and the archive holds only `app/manifest.json` and `app/src/app.py`: `src/app-defaults.env` and `src/cacert.pem` are missing from the archive AND from the staged tree, with no log line. When a stage step creates `app-defaults.env` inside the bundle dir (`[stage] argv = ["sh", "-c", "printf 'KEY=value\\n' > \"$1/app-defaults.env\"", "stage", "{bundle_dir}"]`) the build exits 2 with `[ERROR] bundle-build: the archive hard-excludes files the bundle tree holds, so the manifest would list files the tarball lacks: app-defaults.env` after `Running stage step`. `cmru.bundle._is_excluded` returned `True` for `app-defaults.env`, `src/app-defaults.env` and `vendor/certifi/cacert.pem`, and `False` for `.env.defaults` and `netcup_filter.db` (run).

**Code relied on (origin/main, quoted).** `cmru/src/cmru/bundle.py`: `_HARD_EXCLUDE_SUFFIXES = (".toml", ".env", ".pem", ".crt", ".key", ".p12", ".pfx", ".log", ".pyc")` (lines 49-60) and `_is_excluded` (line 68) whose only exemption is `if name == "pyproject.toml": return False`; the filter sites include `filtered = [m for m in members if not _is_excluded(m.archive_path)]` in `write_deterministic_tar` (line 195) and the same predicate at five more sites: the copy step (`copy_sources`, bundle.py:543 relative to `project_root`, and :551), the archive collection (`collect_allowlist_members`, :249 and :257, which run for `format = "xztar"` only; the other formats use `shutil.make_archive` and are not filtered at archive time but still hit the manifest check), and the config validation of `vendor.dest` (:380) and `manifest.name` (:489); `write_bundle_manifest` (line 725) raises `ValueError("the archive hard-excludes files the bundle tree holds, so the manifest would list files the tarball lacks: ...")` after listing files for which `_is_excluded(...)` is true in the FINAL bundle tree (after vendor and stage). The `[vendor]` step itself only runs `pip download`, which writes `.whl` files into `vendor.dest` (`vendor_dependencies`, bundle.py:671-704) and unpacks nothing, so `certifi/cacert.pem` reaches the bundle tree only when a stage step unpacks or installs the wheels (for example `pip install --target`) or the project copies it; in those cases `write_bundle_manifest` refuses it (read, not run: needs pip and network).

**Consequence.** The copy path loses the files silently; the stage path (a stage step that writes or unpacks such a file) fails the whole build; a vendored `.whl` file itself is not affected. A shipped runtime that needs a `.env`-suffixed catalog or a CA bundle cannot use `bundle-build`, and a project that works around the manifest error would ship an archive without its CA bundle (every HTTPS call fails at runtime).

**Wanted (the vbpub controller's preference).** One predicate, fail-closed. (1) The suffix hard excludes (`.toml .env .pem .crt .key .p12 .pfx .log`) stay on for every file of the final bundle tree; a file of that class that is not allowed makes the build fail naming the file and `[archive] keep`; the copy step may still skip such a source file but logs it at WARN with its path. (2) `[archive] keep = [...]` is the only override: PATH-EXACT bundle-relative posix paths (no glob characters, rejected at parse time), applied identically by the copy filter (translated to bundle-relative paths for nested `copy.dirs`), the archive filter and the manifest check, so tarball and manifest cannot diverge; the name-class excludes (`.git`, `.ciu`, `ciu.env`, `minisign.key`, `node_modules`, caches) and `.pyc`/`__pycache__` are not keepable and stay excluded from archive and manifest alike. (3) A stage step that writes a secret-class file the project did not list in `keep` therefore still fails closed.

**Fix and evidence.** Commit `f2b56b12743f6a764bbadefa8b937c1bd642b32f` uses `_is_excluded(rel_path, keep_paths)` for copy, all archive formats, and manifest enumeration. It warns for copied paths it skips, validates exact keep paths after stage, rejects unkept suffix-class files left by stage, and leaves hard-name exclusions and `.pyc` unkeepable. This round also traverses suffix-named directories and emits one WARN per skipped path per build. Regression coverage is in `cmru/tests/test_bundle_ki162_165.py`; the registered red gate failed on the copy/keep reproduction at `74a58f3cf2680e9a7318fcd222d26a2950d47091`. The naf old-builder equivalence build was not run in this cmru-only work item; it was the KI-126 acceptance step after the cmru patch release and is recorded below.

**Acceptance evidence (2026-11-14).** The naf controller ran the real old and new builds with cmru 7.3.1 and reported EQUIVALENT: 1515 files in both archives, the only file only in the old archive is the old builder script, the only file only in the new archive is `manifest.json`, no content differences, and the seeded database is identical. The keep list was `app-defaults.env` and `vendor/certifi/cacert.pem`. KI-163 (version fallback without a tag), KI-164 (staging trees removed after success) and KI-165 item 2 (manifest tag) were verified live in the same build, and the run produced no new cmru findings. naf merges the change to its own main without a release tag. KI-126 is closed by this evidence.

**Close when.** Regression tests run (a) the copy-only scratch project with `keep = ["src/app-defaults.env", "src/cacert.pem"]` and assert both are in the archive and the manifest; (b) the same project WITHOUT `keep` and assert a WARN naming each skipped file; (c) a stage step creating `app-defaults.env` and a vendored `certifi/cacert.pem` and assert the build succeeds with both in the archive and the manifest; and the naf canary (`bundle1`) builds its Passenger tarball byte-equivalent (file list, sha256, database table counts) to the old builder; (d) a stage step writing `minisign.key`, and one writing an unlisted `.key`, still fail the build with the file named; (e) `keep` with a glob character is a config error; (f) `keep = ["b/app-defaults.env"]` works for `copy.dirs = ["a/b"]` (bundle-relative basis).

**Reproduction (offline, run 2026-11-13 with cmru 7.3.0; no network, no docker).** Scratch project `proj/` with `src/app.py`, `src/app-defaults.env` (`KEY=value`), `src/cacert.pem`, and:

```toml
# cmru.toml (minimal accepted by bundle-build: the loader demands every table below)
schema_version = 1
[runtime]
kind = "none"
[github]
owner = "example-owner"
repo = "demo"
owner_type = "user"
token_source = "gh"
[targets]
host = "github"
registry = ["ghcr.io"]
[project]
id = "demo"
description = "offline reproduction"
template_revision = 5
prefix = "demo-v"
artifacts = ["tarball"]
[project.version]
strategy = "scm"
bump = "conventional"
[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]
[[project.variants]]
name = "py311"
build_arg = "PYTHON_VERSION=3.11"
label = "Demo Python 3.11"
[steps.build]
quiet = true
commands = [{ label = "noop", argv = ["true"], cwd = "." }]
[steps.run-tests]
quiet = true
commands = [{ label = "noop", argv = ["true"], cwd = "." }]
[steps.push]
quiet = true
commands = [{ label = "noop", argv = ["true"], cwd = "." }]
```

```toml
# bundle.toml (copy-only variant)
project_root = "."
dist_dir = "dist"
bundle_dir = "app"
[archive]
name_template = "demo-v{version}-{variant}.tar.xz"
version_env = "DEMO_VERSION"
format = "xztar"
[copy]
dirs = ["src"]
[manifest]
name = "manifest.json"
```

Call: `SOURCE_DATE_EPOCH=1700000000 DEMO_VERSION=1.0.0 cmru handler bundle-build --bundle-config bundle.toml --cmru-config cmru.toml --name demo`.

## KI-163 - `cmru handler bundle-build` needs a version before any tag exists, so it cannot build for `cmru build` or `cmru publish --build-output`

**Status:** FIXED in `f2b56b12743f6a764bbadefa8b937c1bd642b32f`; severity: medium. Found by the naf canary (`netcup-api-filter@b55cd10`).

**Observed (run).** Unsetting the version variable of the scratch project below makes the build fail with `[ERROR] bundle-build: DEMO_VERSION must be set for archive naming` (exit 3). The archive name embeds `{version}` and the only version source is the environment variable named by `[archive] version_env`. Code (read): `cmru/src/cmru/handlers.py` around line 1033-1036: `version = os.environ.get(parsed.archive_version_env, "")`, `if not version: raise RuntimeError(f"{parsed.archive_version_env} must be set for archive naming")`. `cmru release` injects the release tag into artifact steps, so only the release path works; `cmru build` (untagged, retained build) and a later `cmru publish --build-output` cannot produce the bundle, while a hand-written builder that wrote a version-agnostic `dist/<prefix>-<variant>.tar.xz` worked for build-then-publish-later (read from the old naf builder).

**Wanted (acceptance criterion).** A version FALLBACK when `version_env` is unset, so untagged builds work and the archive name stays versioned (one source of truth). The fallback is passed through `run_bundle` to `archive_path`, not resolved only in the handler. CMRU resolves the selected project's next release version from its own version plan (or the last tag version when the project has no pending release), then composes `<resolved version>.dev<commits since tag>+g<short hash>`. Such a name makes `is_release_version` (release.py:57-59) false, which keeps immutable release publication from accepting it; the regression asserts that. Rejected alternative: an unversioned name template renamed later by `tarball-publish` (it hides which commit a retained archive came from).

**Fix and evidence.** `bundle-build` now uses `cmru.version.status_records` for the configured project's release plan, appends the Git commit count and short hash, and passes the fallback through `run_bundle`/`archive_path`; an explicit environment version still wins. The regression runs an untagged SCM scratch project, checks the archive and manifest development version, and asserts `is_release_version` is false. A tagged environment value is covered by the prefix/tag regression for KI-165 item 2.

**Close when.** A test runs `bundle-build` without the variable on a repository with the `scm` strategy and asserts a `.dev` version in the archive name and manifest tag, and a tagged `cmru release` run still uses the release tag; `cmru build` + `cmru publish --build-output` works for a bundle project.

**Reproduction setup.**

**Scratch project:** the one defined under KI-162 (same `cmru.toml` and copy-only `bundle.toml`); call as shown there.

## KI-164 - `cmru handler bundle-build` leaves staged bundle and wheel trees in `dist_dir` after a successful build

**Status:** FIXED in `d6cd7fb54aff97dfb47fb7a537e0d31b0d7af3e0`; severity: medium (release retention copies staging trees, thin deploys may ship them). Found by the naf canary (`netcup-api-filter@b55cd10`).

**Observed (run).** With the default `keep_tree = false`, an ordinary build leaves `dist/app/` next to the archive. When `[wheel].enabled = true`, it also leaves `dist/client/` (verified by the independent review). `release.artifact_dirs = ["dist"]` retention copies these trees next to the archive and a thin deploy that does not exclude `dist` may ship them.

**Wanted (acceptance criterion).** `[archive] keep_tree = false` as the DEFAULT: after archive and manifest success remove both `bundle_dir` and the wheel output `client_dir`; failures after staging starts retain both for debugging; `keep_tree = true` opts in to retaining both. The manifest file is in the bundle tree before archiving, so nothing is lost from the archive.

**Fix and evidence.** `archive.keep_tree` defaults to false; `run_bundle` removes both `bundle_dir` and `client_dir` only after manifest and archive creation succeed. Tests cover builds with and without a variant, wheel-enabled cleanup, explicit retention, and wheel, stage, and archive failure retention. A stage-written protected-suffix file that causes failure remains in the staged tree on disk for diagnosis and does not enter an archive.

**Close when.** Tests assert that after successful builds with and without a wheel build only the archive (and any declared extra outputs) remain in `dist_dir`; wheel, stage, and archive failures retain both existing staging trees; and `keep_tree = true` retains both trees.

**Reproduction setup.**

**Scratch project:** the one defined under KI-162 (same `cmru.toml` and copy-only `bundle.toml`); call as shown there.

## KI-165 - `bundle-build` smaller gaps found by the naf canary (one list)

**Status:** FIXED IN THIS BRANCH (items 1 and 6 fixed with tests; items 3, 4, and 5 recorded as documented contracts in `cmru/docs/SPEC.md` S9.4a/S9.4 and `cmru/docs/DESIGN-GUIDE.md`; item 2 fixed earlier in `f2b56b12743f6a764bbadefa8b937c1bd642b32f`; no items remain open); severity: low for the remaining items. Source: the naf canary and its independent review (`netcup-api-filter@b55cd10`). Each item says whether it was RUN or only READ in the cmru source.

1. **Stale sibling archives accumulate (run).** Building version `1.0.0` and then `1.1.0` with the scratch project below leaves BOTH `demo-v1.0.0-py311.tar.xz` and `demo-v1.1.0-py311.tar.xz` in `dist/`; a following `tarball-publish --glob` or an activation script that globs the archive sees two. Code (read): for a variant build `run_bundle` only unlinks `own_archive`, the archive of the same version (bundle.py ~lines 827-834). **FIXED IN THIS BRANCH:** variant cleanup now also removes regular files in `dist_dir` matching this variant's archive family for any version (the template is parsed, literal parts and the variant name are escaped, and `{version}` is a wildcard), preserving sibling variants, non-regular entries, and unrelated files. Sibling-variant survival is guaranteed only when rendered archive names are unambiguous: no sibling variant name is a prefix or suffix of another variant name in the same field position, and no version contains the literal separators or parts of a sibling variant name. Regression tests `test_variant_rebuild_removes_only_same_variant_stale_archives` and `test_variant_cleanup_escapes_template_literals_and_keeps_non_regular_entries` in `cmru/tests/test_bundle_ki165_remaining.py`.
2. **FIXED: manifest tag carried the prefix twice (run).** With `prefix = "demo-v"` the old scratch build wrote `"tag": "demo-v-v1.0.0"` into `manifest.json`; the installer refuses a manifest whose tag differs from the requested tag (`templates/get.py.tmpl:741-742`). Commit `f2b56b12743f6a764bbadefa8b937c1bd642b32f` uses `_project_release_prefix(project)` before `version_to_tag`; regression cases for `prefix = "demo"` and `prefix = "demo-v"` assert the manifest tag equals `cmru release`'s tag.
3. **One `[exec].prefix` for all variants (read, not run).** `ExecConfig` holds a single prefix, so variants with different runner containers cannot be expressed in one `bundle.toml`. **DOCUMENTED CONTRACT:** `SPEC.md` S9.4a (`[exec].prefix` row) and `DESIGN-GUIDE.md` (KI-165 contract list) state that one `[exec].prefix` applies to all variants; variants needing different runner prefixes/containers must be split into separate bundles/projects.
4. **`[vendor]` cannot pass extra pip flags (read, not run).** `vendor_dependencies` builds a fixed command (no hook for `--index-url`, `--no-deps`, `--prefer-binary` variants). **DOCUMENTED CONTRACT:** `SPEC.md` S9.4a (`[vendor].requirements`/`.platforms` row) and `DESIGN-GUIDE.md` (KI-165 contract list) state the fixed `pip download --only-binary=:all: ...` argv with no extra-pip-flags hook and that `[wheel].find_links` is the only `bundle.toml` control for the local-wheelhouse/`--no-index` behavior (pip can still be influenced by `PIP_*` environment/config or a `[stage]` command).
5. **Fixed archive layout and metadata (read, not run).** Root directory always `bundle_dir/`, no flat-archive option. Modes 0644/0755, mtime normalisation, uid/gid and sorted order exist only for `format = "xztar"` (`write_deterministic_tar`); the DEFAULT format is `gztar` (bundle.py, `_string_value(archive, "format", ..., default="gztar")`), built by `shutil.make_archive` with none of that. **DOCUMENTED CONTRACT:** `SPEC.md` S9.4a/S9.4 and `DESIGN-GUIDE.md` (KI-165 contract list) state the fixed `<bundle_dir>/` archive root with no flat-archive option and that deterministic normalized metadata (`xztar`) is guaranteed only for `xztar`; other formats (including default `gztar`) use the standard archive writer over a filtered temporary copy with no deterministic-metadata guarantee.
6. **`SOURCE_DATE_EPOCH` is required with no fallback (read, not run).** `_read_source_date_epoch`; a fallback to the commit time of the built checkout would make local canaries easier. It is read in `write_deterministic_tar` only, i.e. after `run_bundle` has already removed the previous staged tree and (for a no-variant build) the whole `dist_dir`, so a missing variable destroys the previous output before failing (run: `dist/app` was gone); the check belongs in the preflight (`_preflight_bundle_steps`). **FIXED IN THIS BRANCH:** `run_bundle` preflight validates `SOURCE_DATE_EPOCH` from `os.environ` before any removal whenever `archive_format == "xztar"` or a manifest is configured; missing/empty raises the existing `RuntimeError` (exit 3), non-integer raises `ValueError` (exit 2), and prior `dist_dir`/staging/sibling output survives; manifest-free `gztar` still builds without the variable. Tests in `cmru/tests/test_bundle_ki165_remaining.py` cover legacy and variant preservation, empty value, non-integer refusal, gztar allowance, manifest requirement, and handler exit mapping.

**Close when.** Each item is either fixed with a test, or recorded as a documented contract in the cmru docs, or closed as not wanted with a reason; item 1 has a regression test with two consecutive builds.

**Reproduction setup (for item 1).**

**Scratch project:** the one defined under KI-162 (same `cmru.toml` and copy-only `bundle.toml`); call as shown there.

## KI-166 - bundle-build could dereference an included source symlink and ship its target

**Status:** FIXED in `f2b56b12743f6a764bbadefa8b937c1bd642b32f`; severity: high for secret-bearing targets. Found while reviewing KI-162's suffix-filter safety boundary.

**Observed (run).** A source tree with `src/public.txt` symlinked to `private.key` passes the old copy filter because it checks the destination name, then `shutil.copytree` dereferences the link. The key contents are staged and archived under the ordinary name `src/public.txt`, bypassing the suffix exclusion.

**Fix and evidence.** Copy paths remain lexical until symlink components are checked. Included source symlinks and symlinks created by stage are refused before archive creation; excluded source paths still follow the normal exclusion and warning policy. The regression `test_copy_rejects_source_symlink_instead_of_bundling_its_target` failed on the clean pre-fix revision `b082ac25354abdc4b60492ad6a9cd42a51999cdd` and is covered on the final head.

**Security boundary.** This prevents symlink dereferencing by the builder. It does not inspect file contents or sandbox stage code: a stage command can still write secret data under an ordinary filename, and that content is eligible for the archive.

**Close when.** The source-symlink regression and registered final CMRU `r0-r1` gate pass; no archive is produced from a tree containing an included symlink.

## KI-167 - bundle-build can ship case-variant suffixes and secret-class names outside its exclusion list

**Status:** OPEN (pre-existing on `origin/main`; filed during the cmru-bundle-fix round 2 and out of scope for that fix); severity: medium for bundles that contain private key or credential material. The identifier was checked against origin refs and registered worktree backlog files before filing.

**Observed (run/review).** The suffix predicate compares names case-sensitively, so files such as `SERVER.PEM`, `prod.ENV`, `.ENV`, and `a.Key` do not match the lowercase suffixes and remain eligible for the archive. The `.env` rule is a suffix rule only (`name.endswith(".env")`), so the dotenv PREFIX class is not excluded at all: `.env.local`, `.env.production`, `.env.defaults`, `.env.example` and `app.env.bak` do not end in `.env` and ship silently from source and from stage output (run: `.env.local` was in the archive and the manifest on the review head; KI-162 recorded `.env.defaults` as not excluded). The current name exclusions also do not include common credential names such as `id_rsa`, `id_ed25519`, `.netrc` or `credentials.json`; these ordinary names remain eligible. This behavior predates the cmru-bundle-fix changes.

**Wanted.** Make protected suffix matching case-insensitive while keeping `[archive].keep` paths exact and case-sensitive. Add the dotenv prefix class (`.env` and `.env.*`, case-insensitive) as a protected name class that follows the same keep rules as the suffix class (an exact `[archive].keep` path may allow a deliberate public file such as `.env.defaults`; a stage-written one without keep fails closed). Add a configurable extension to the exact secret-class name exclusions, with a documented default set including common private-key and credential filenames. Keep one predicate governing source copy, archive membership, and manifest inventory; do not infer safety from the producer or content type.

**Close when.** Tests show `.env.local`, `.env.defaults` and `.ENV.Local` are skipped with a WARN at copy, fail closed at stage and are absent from every supported archive format and manifest unless the exact path is kept; upper-case and mixed-case protected suffixes are skipped or fail closed at copy and stage, remain absent from every supported archive format and manifest unless the exact path is kept, and configured secret-class names are rejected consistently by copy, stage, archive, and manifest checks. Tests also show ordinary paths outside the configured suffix and name policy remain unaffected. Document the limits of filename-based filtering and the configuration migration.

## KI-168 - `cmru release` fails late when the digest-pinned cgroup probe image is missing on the Docker host

**Status:** FIXED 2026-11-16; severity: medium (a full provisional gate of about 27 minutes was spent before the failure, and the rollback had to be repeated).

**Observed (run).** The first cmru 7.3.1 release attempt passed its provisional gate (1648.7 s) and then failed in `cmru handler wheel-build`: `wheel-build refuses to launch: CMRU_TESTER_CGROUP_PARENT=... is not a verified host slice ... (probe stderr: docker: Error response from daemon: No such image: debian@sha256:...)`. The digest-pinned `CMRU_TESTER_CGROUP_PROBE_IMAGE` was not present on the Docker host; the cause of its absence is unknown. The release rolled back the local and remote tag, so nothing was published. `docker pull` of the same digest and a restart of the release fixed it.

**Problem.** The probe image runs with `--pull=never` (`tester_gate._run_probe`), so a missing image surfaces only at the first probe, which for a release is the slice check in `handlers.py` before the wheel-builder `docker run`, after the gate. Existing image checks do not cover it: `cmru doctor`'s `images` check (`doctor.IMAGE_VARIABLES`) inspects only `CMRU_TESTER_UNIFIED_IMAGE` and `CMRU_WHEEL_BUILDER_IMAGE`, and is operator-invoked, not part of `cmru release`; the release precondition "Run-Gate image identity" (`release_preconditions.py`, dry-run) inspects only the selected tester-unified image and is SKIPPED without Docker. Neither names `CMRU_TESTER_CGROUP_PROBE_IMAGE` (or the nested-Docker image).

**Wanted.** Before dispatch or worktree allocation, `cmru release` resolves each image with the same shared resolver as the handlers, using release context: the effective configured value from the exact source revision wins when the key is present and not `None`, including an empty string; only an absent or `None` config value falls back to the captured caller environment. A direct handler call uses direct-handler context, where the process environment wins and the enclosing config is the fallback. The preflight must check the exact value the build step will receive. It checks the cgroup probe locally because `tester-gate` starts it with `--pull=never`. The wheel-builder `docker run` has no `--pull=never`, so the actual-release preflight pulls a missing builder with a bounded timeout and passes only if that succeeds; a dry-run reports pullability as `SKIPPED` without pulling.

**Close when.** Fake-Docker tests show each context's precedence with different config and process values, the release preflight checks the source-snapshot value the build step will receive, empty config masks ambient values, missing/`None` config falls back to the caller snapshot, a missing pullable builder passes after a successful bounded preflight pull, a failed or timed-out builder pull fails, a dry-run reports unverified pullability without pulling, and a missing local probe fails before dispatch; SPEC and user docs describe the resolution and image pull rules.

**Resolution/evidence (2026-11-16, review round 1).** `build_images.resolve_environment_value` is shared by handlers and release preflight; the launcher supplies the original invocation image variables plus project and orchestration values read from the exact release-source revision, with project values over estate defaults. A real release preflight pulls a missing builder because the handler's Docker run uses default pull-if-missing behavior; dry-run reports `SKIPPED` and says registry availability was not checked. The cgroup probe remains local-only because its handler command uses `--pull=never`. Regressions include `test_release_build_image_precondition_uses_process_environment_over_config`, `test_release_precondition_uses_source_snapshot_image_not_stale_caller_config`, `test_release_build_image_precondition_pulls_a_missing_builder_but_keeps_probe_local`, `test_release_build_image_precondition_fails_when_missing_builder_cannot_be_pulled`, `test_release_build_image_precondition_dry_run_reports_unverified_builder_pullability`, and `test_actual_release_stops_before_dispatch_when_probe_image_is_missing`. The registered focused command `run-gate survivor-regressions --allow-dirty -- tests/test_release_gate_preconditions.py tests/test_wheel_build_placement.py` passed 123 tests. The hand-mutant that made config win over the process environment was killed by `test_release_build_image_precondition_uses_process_environment_over_config`. No real release, publish, Docker image, or remote operation was used.

**Review round 2 correction (2026-11-16).** The round 1 precedence statement was wrong for actual releases. `cli.apply_release_env` skips only `None` and writes declared empty strings into `os.environ`; `runner.execute_step` applies project `extra_env` before calling a handler and also writes empty strings. Therefore actual release build steps see the effective source-config value when present and not `None`, with the snapshotted caller environment as fallback. Direct handler calls still see process environment before config. `EnvironmentResolutionContext` makes callers select the shared resolver's context explicitly; build handlers use direct-handler context and release preflight uses release context. The updated `test_release_build_image_precondition_uses_config_over_snapshotted_process_environment`, `test_release_build_image_precondition_falls_back_to_snapshotted_environment`, `test_release_build_image_precondition_empty_config_masks_snapshotted_environment`, `test_release_precondition_uses_source_snapshot_image_not_stale_caller_config`, and `test_direct_wheel_build_uses_process_image_over_enclosing_config` distinguish these paths. The release pulls a missing builder with a 600-second timeout; `test_release_builder_pull_times_out_with_a_clear_refusal` verifies timeout refusal through fake Docker. Hand-mutants that made release context process-first and direct-handler context config-first were each killed by their differing-value oracles. The registered focused selector passed on the final head; see the round 2 report for the command, counts, and gate transcripts. No real release, publish, Docker image, or remote operation was used.

**Coverage follow-up.** The first final R1 verdict on `779df3d9a99457b76099188e38242fae68edc337` reported the invalid-context refusal line and its branch uncovered in `build_images.resolve_environment_value`. `test_shared_build_image_resolver_rejects_an_unknown_context` now verifies the resolver fails closed for an unsupported context; the coverage-only test was added without changing the 100% line/branch floor.

## KI-169 - `bundle_dir` set to `"."` makes the success cleanup delete the whole `dist_dir`

**Status:** FIXED 2026-11-16 (filed 2026-11-14, found in the 2026-11 bundle-fix review); severity: medium (data loss inside `dist_dir` after an otherwise successful build; trusted-configuration misuse).

**Problem.** `bundle_dir` and `client_dir` are resolved by `parse_config` with `resolve_path(dist_dir, raw)` in `cmru/src/cmru/bundle.py`, with no check that the result is a strict descendant of `dist_dir` (an absolute value is accepted unchanged). `"."` resolves to `dist_dir` itself. At the end of `run_bundle`, `[archive].keep_tree = false` runs `shutil.rmtree` on `bundle_dir` and `client_dir` after the archive and manifest succeed, and the archive is written inside `dist_dir`. Measured on this head with a scratch project: `bundle_dir = "."` with `format = "xztar"` returns the archive path with exit 0, but `dist_dir` no longer exists, so the archive and any sibling files are gone. With `format = "gztar"` the archive step instead fails (`shutil.Error`, recursive copy into its own temporary directory) and the trees are kept. `client_dir = "."` fails earlier in the client copy with `RecursionError`, so it does not reach the cleanup today; it is guarded only by that crash. In a variant build the pre-build cleanup of `bundle_dir` and `client_dir` removes `dist_dir` the same way, including sibling variant archives.

**Wanted.** Configuration validation rejects `bundle_dir` and `client_dir` values that resolve to `dist_dir` itself, to its parent, or outside it, and rejects the two being equal or nested in each other. The pre-build and success cleanups refuse to remove any path that is not a strict descendant of `dist_dir`.

**Close when.** Tests show `"."`, `".."`, an absolute path outside `dist_dir`, equal and nested values are rejected with a named error before any file is touched (for `gztar`, `xztar` and a variant build), and a normal configuration still cleans only its own trees; SPEC documents the rule (it currently says only "relative to `dist_dir`").

**Adjacent gap.** `dist_dir` itself can point outside the project and the legacy cleanup removes it recursively; [KI-175](#ki-175-dist-dir-escape-can-delete-the-project-or-its-parent) records that separate deletion risk.

**Resolution/evidence (2026-11-16).** `parse_config` resolves both staging paths and rejects either path unless it is a strict descendant of `dist_dir`; it also rejects equal or nested bundle/client trees. Variant pre-build cleanup and successful-build cleanup recheck resolved containment and refuse a path changed to a symlink. `test_bundle_dir_equal_to_dist_is_rejected_before_cleanup` reproduces the former deletion of a sentinel during an `xztar` success cleanup. The registered selector `run-gate survivor-regressions --allow-dirty -- tests/test_bundle_variants.py` covers `.`, `..`, outside absolute paths, equal/nested paths, both archive formats, legacy/variant builds, no-touch sentinels, ordinary cleanup, and injected resolution failures. The hand-mutant that removes strict-descendant checks is killed by the outside-path cases. README, DESIGN-GUIDE, CONSUMERS, SPEC, and CHANGES were updated in the item commit.

## KI-170 — cmru-v7.3.1 R2 bundle-survivor closeout and lane cost

**Status:** OPEN (filed 2026-11-14); no product defect was found in the three validator survivors. The tests added for this closeout pin the current outcomes and exact validation message.

**Equivalent survivors.** The R2 campaign's other three survivors are equivalent: (1) the redundant `not raw`/leading-slash reject clause is subsumed by rejecting empty path segments (`""` and a leading slash both produce one); (2) staged-dir removal order has no effect because each path is removed only if it still exists; (3) `BundleConfig.keep_tree`'s dataclass default is unreachable from production config loading because `parse_config` always supplies `archive.get("keep_tree", False)` explicitly.

**Keep-entry grammar.** SPEC S9.4 requires an exact bundle-relative POSIX file path and explicitly rejects glob syntax, absolute paths, and traversal, but it does not spell out backslashes, drive-style prefixes, control characters, empty values, or trailing separators. The public config path rejects those forms and accepts spaces (the list reader rejects empty strings before the validator sees them); the regression table pins those current results and exact error text. Clarify the remaining grammar explicitly in S9.4 when the next SPEC edit is made.

**Assay lane cost.** Before 2026-11-18 the `assay-first-release-r2` Run-Gate lane did not set `candidate_fail_fast`; each candidate ran the full 6,678-test suite, measured at about 500 seconds on one host flavor and 575 seconds on the other, so the measured 4,890-candidate target projected to about 202 hours across two hosts. The lane now sets `candidate_fail_fast = true` (comment in `assay.toml` corrected). Measured 2026-11-18 on the v1001 host (one shard of the lane, two workers, 21 candidates, all `full` execution mode): mean 304 s per candidate (15 kills: mean 182 s, median 76 s; 6 survivors: mean 608 s, which is 57% of the total time), peak container memory 1.24 GiB of 4 GiB, peak CPU 201%. The eight known heavy files now run last in both the baseline and candidate runs; the post-ordering measurement (2026-11-24, kills mean 69 s, median 50 s) is recorded in KI-141. A whole-source run of about 5,000 candidates at this rate still needs about 9 days of two-worker wall time; the remaining reductions are reusing earlier results for unchanged code (assay B561) and the delta lane.

**Close when.** S9.4 explicitly defines the tested keep-entry grammar, and the lane's fail-fast policy is either enabled with its comment and acceptance evidence updated or recorded as an intentional cost with a reason. The selected-subset verdict follow-up is tracked in KI-134; the missing-tag sync failure is tracked by netcup NC-56.

## KI-171 — the packaged skill is grammar-checked, never coverage-checked

**Status:** OPEN (filed 2026-11-15 during the estate-wide skills refresh); severity: minor (documentation drift, no product behaviour).

**Amended 2026-11-24 (Opus design review):** To be generated from docs/cli-surface.json (SPEC rewrite package P-core-15).

**Problem.** `cmru skills install`/`check` bind the INSTALLED copy to the packaged source, and `tests/test_w2_pkg5_skills_doctor.py` parses every `cmru ...` line in the SKILL against the real registry, so a flag the CLI never had cannot appear. Nothing asserts the other direction: a verb or a public option that a release ADDS can be absent from the skill while every existing test stays green. The 7.1.3 → 7.3.1 drift measured in the 2026-11-15 refresh is exactly that shape — `handler` (including `bundle-build` and its variant grammar), `installer check`, `--allow-tag-ahead-of-head`, `--allow-stale-tool-deps`, `--discard evidence`, `versions` exit 5 (`RATE_LIMITED`), and the fail-closed `[archive].keep` rule were all shipped and all undocumented in the skill.

**Wanted.** A coverage oracle next to the existing grammar guard: every registered leaf verb appears in the SKILL at least once, and every verb-level option the CLPC grammar catalog (SPEC S-CLI.9) marks as public appears in the SKILL or in a declared exception list with a reason. The exception list must itself be checked, so it cannot silently absorb a later capability.

**Close when.** The oracle goes red when a newly registered verb (or a newly public verb-level option) is added without a SKILL mention, the two `cmru skills` install/check tests still pass, and the refreshed 7.3.1 text passes unchanged.

## KI-172 - the estate scan in `tests/test_w2_integ.py` walked the whole disk, so it hung and failed in a shared checkout

**Status:** FIXED in this branch (filed 2026-11-15); severity: high for developer and controller runs (a 400 s timeout and three spurious failures in the shared `main` checkout; no effect on a clean gate worktree, which is why no gate saw it).

**Observed (run).** `python3 -m pytest tests/test_w2_integ.py tests/test_cli_review_cases.py` took 33 s in a clean worktree but ran for minutes at 100% CPU in the shared checkout, and `test_the_estate_scan_actually_finds_the_project_contracts`, `test_no_estate_contract_uses_a_removed_cmru_spelling` and `test_every_estate_cmru_argv_parses_against_the_registry` failed with `TOMLDecodeError`. Nothing waits on a network, daemon or lock: the process is CPU-bound.

**Root cause.** The estate helpers used `REPO_ROOT.rglob("*.toml" / "*.sh" / "*.py")` and filtered `_SKIP_PARTS` afterwards. `rglob` descends into every nested tree first: all `.worktrees/*` copies (about 9,000 files each), the gitignored `.run-gate/` leftovers of earlier gate runs (whole pytest tmp trees, including deliberately malformed `cmru.secret.toml` and `run-gate.toml` fixtures), and untracked scratch such as `scripts/cgroup-profiler/`. `.run-gate` was not in `_SKIP_PARTS`, so those fixtures were parsed as estate contracts (the `TOMLDecodeError`), and about 70,000 Python files were read and AST-parsed (the apparent hang: `rglob` alone costs 44 s there).

**Fix.** The estate is the committed tree. `_estate_files` lists `git ls-files` when `REPO_ROOT` is itself a work-tree root and otherwise (the sparse mutation fixture, a plain copy, a fixture inside another repository) walks with `os.walk` and prunes `_SKIP_PARTS` (now including `.run-gate`) instead of filtering afterwards. The scan of the shared checkout takes 0.2 s. Tests cover tracked-only listing, a dangling tracked symlink, a skipped directory name, pruning without descending, a tree inside another repository, and missing git; the hand-mutants (no top-level check, filter instead of prune, no `is_file`, `--others` listing, `.run-gate` removed from the skip set) are each killed.

**Still open (same class).** `tests/test_bootstrap_from_zero_sequence.py` reads `(REPO_ROOT / "run-gate-project").rglob("*.py")`, which also descends into `run-gate-project/.run-gate/` (224 MB in the shared checkout) and can match a stale copy; `tests/test_credential_handoff.py` globs `cmru.secret.toml` under the child's cwd. Move the first onto `_estate_files` (extract it to a shared test helper) when next touched.

**Close when.** The remaining `rglob` over `REPO_ROOT` subtrees is replaced by the shared helper, and a run in the shared checkout finishes in the time of a clean worktree.

## KI-173 - `tester-unified-rust/build-image.sh` passed typed `cmru tester-gate` options as unexpanded shell words, so the estate argv check could not parse it

**Status:** FIXED 2026-11-16 (filed 2026-11-15); severity: medium (the cmru lane `assay-r0-r1` failed on `main` because the Rust R-1 package, merged without that lane, added the script).

**Observed (run).** `test_every_estate_cmru_argv_parses_against_the_registry` reported `tester-unified-rust/build-image.sh: cmru tester-gate --cwd run-gate-project --image ${tester_gate_values[0]} ... -> argument --cpus: CPU limit must be a finite decimal Docker can enforce`.

**Root cause.** The estate check tokenizes shell text and parses each `cmru` argv with the real registry, so a typed option (`--cpus`) given a `${...}` word fails its type validator. The script resolved the six bounds from `cmru.orchestration.toml` in a Python helper and passed them as `--image/--memory/--memory-swap/--cpus/--pids-limit/--cgroup-probe-image "${tester_gate_values[n]}"`.

**Fix.** Not a checker change: a value that exists only at run time cannot be validated statically, and skipping or opaque-ing it would silently stop checking exactly the options a script computes. The helper now emits `CMRU_TESTER_*=value` lines and the script exports them; `cmru tester-gate` resolves every bound from those variables when the option is absent (its documented explicit-then-environment precedence, the same path `cmru release` uses), so the literal invocation is `cmru tester-gate --cwd run-gate-project --cgroup-parent "$cgroup_parent" /bin/true`, which the registry parses, and `tester-gate` validates the real values at run time. `tester-unified-rust/tests/test_image_contract.py` pins the contract (no typed option and no `$` word other than the cgroup parent inside the invocation); restoring the old script fails it.

**Wanted (open).** The checker's failure for a shell-expanded value of a typed option names only the type error; a message that says "shell-expanded value for a typed option, pass it through the environment" would save the next author a diagnosis.

**Close when.** The wanted message exists with a test, or is recorded as intentionally not built.

**Resolution/evidence (2026-11-16).** The CMRU estate argv checker now appends targeted advice when a parser rejects a shell-expanded value for a typed option: the static scan cannot validate the runtime value, so the script author should pass it through that option's documented environment variable. Literal typed-value errors and unrelated parser errors retain their existing diagnostic. `test_shell_expanded_value_for_typed_option_names_the_environment_fallback` is the regression; the registered command `run-gate survivor-regressions --allow-dirty -- tests/test_w2_integ.py` passed the complete file. Disabling shell-expansion detection is killed by the same oracle. The fix is limited to CMRU's test helper; no other project was edited.

## KI-174 - packages that add `cmru` invocations or touch estate files merge without the cmru lane (gate-coverage gap)

**Status:** OPEN (filed 2026-11-15); severity: high (two packages merged green and left `main` failing the cmru `assay-r0-r1` lane; the failure was found only by a later run).

**Observed (run).** `main` at b9e2b7d66 fails the cmru lane because of KI-173 (new `cmru` call in `tester-unified-rust/build-image.sh`) and the estate-scan fragility in KI-172 shows only outside a clean worktree; the merged packages' own gates (assay, hostobs, tester-unified-rust, debian-install-v2) did not include the cmru lane.

**Root cause.** The cmru test suite contains estate-wide guards (`test_w2_integ.py` argv, removed-spelling and import checks; the project-contract scans; the fixture-closure test) that read every project's `cmru.toml`, `cmru.orchestration.toml`, shell scripts and Python callers, but no lane selection ties a change to those files to the cmru lane. Each project's gate judges only its own tree.

**Wanted.** A rule, enforced mechanically rather than by reviewer memory, that a change which adds or edits a `cmru ...` invocation in any tracked `*.sh`/`*.toml`/`*.py`, or edits `cmru.orchestration.toml`, `cmru.toml`, `run-gate.root.toml` or any `LEVELS` block, includes the cmru `assay-r0-r1` lane in its gate set. The cheapest form is a path-triggered lane requirement in the package-gate selection (run-gate or the nyxloom merge step), with the trigger list generated from what `test_w2_integ.py` scans so the two cannot drift; the fallback is a documented checklist line in the package brief template. Coordinate the selection mechanism with the run-gate backlog.

**Close when.** A change that adds a `cmru` call to a shell script is refused or auto-extended with the cmru lane, shown by a test of the selection rule, and the trigger list is derived from the scanner's own file selection.

## KI-182 `cmru release` fails minutes into the gate when the digest-pinned DinD sidecar image is missing on the Docker host

**Status:** FIXED 2026-11-18; severity: medium (a multi-minute test step was spent before the failure, and the failed candidate had to be retired by hand, see KI-179).

**Amended 2026-11-24 (Opus design review):** Removed together with cmru tester-gate in the next major (KI-191).

**Observed.** A ciu 7.26.0 release attempt (attempt 2) pinned `CMRU_TESTER_DIND_IMAGE = "docker@sha256:..."` in `ciu/cmru.toml` for its `--enable-docker` enrollment gate. The image was absent from the Docker host, and `cmru tester-gate` failed with a bare `CalledProcessError ... exit status 125` four minutes into the release, after the 6681-test step.

**Cause.** The sidecar is started with `--pull=never`, so an absent reference surfaces only when the gate step starts it. KI-168's preflight (`check_release_build_images_precondition`) covered the wheel-builder image and the cgroup probe image but not `CMRU_TESTER_DIND_IMAGE`, which has the probe's contract.

**Fix.** A per-project preflight, independent of the cmru-only rows (`cli._release_dind_image_preconditions`). It runs for EVERY project in the release scope (not on `--resume`, and not only when `cmru` is in the scope): it reads that project's own release-source config (`_project_snapshot_config_text`, the generalization of the cmru-only helper), and `release_config_enables_docker` looks for an exact `--enable-docker` element in the argv of any `[steps.*]` command (a TOML read; any other shape is ignored, never raised). A project with such a step gets a `DinD sidecar image` row (label suffix ` (<project>)` when the scope has several projects or the project is not cmru), resolved in release context from that project's own `[env]` over the orchestration defaults, with the caller's process value as fallback (`CMRU_TESTER_DIND_IMAGE` is in `BUILD_IMAGE_ENV_NAMES`), and checked with `pull_if_missing=False`: empty value fails, absent image fails with the exact `docker pull <ref>` remedy, Docker unavailable is `SKIPPED` on a dry-run and a failure on a release. A FAIL refuses with exit 4 before dispatch or workspace creation. A project without such a step gets no row and no docker call. An unreadable or invalid project config surfaces as the same domain error the cmru path surfaces (exit 1). The existing wheel-builder and probe rows and the Run-Gate identity and bootstrap rows are unchanged and stay cmru-release-only (KI-183). SPEC S-REL.7, README and CONSUMERS describe it. Tests: `tests/test_release_gate_preconditions.py` (`test_dind_*`, `test_release_config_enable_docker_detection_reads_the_toml_argv`, `test_release_launcher_*dind*`).

**Close when.** Closed by this fix: fake-Docker tests show that a release scoped to `ciu` alone refuses a dry-run and a release with the row before any dispatch, a `cmru` + `ciu` scope adds the ciu row beside unchanged cmru rows, a scope without the flag has no rows and no docker call, a present image passes, and the row FAILs on an empty value and SKIPs or FAILs without Docker.

## KI-183 the existing image rows of the release preflight do not run for non-cmru releases

**Status:** PARTIALLY FIXED IN THIS BRANCH (filed 2026-11-18); severity: low.

**Amended 2026-11-24 (Opus design review):** Solved by KI-190 (declared preflight), not by widening the cmru-only rows.

**Amended 2026-11-24 (P-core-13 design):** `docs/DESIGN-DECLARED-PREFLIGHT.md` D3 and D13. The preflight runs for every project in scope. The wheel-builder, probe and DinD rows become built-in rows keyed on cmru's own verbs, each evaluated against that project's own config: wheel-builder on `cmru handler wheel-build`; probe on `cmru handler wheel-build` or `cmru tester-gate`, because wheel-build starts the probe with `--pull=never`; DinD on `--enable-docker`.

**Observed.** `_release_gate_preconditions_before_dispatch` and its rows (Run-Gate image identity, Bootstrap, `Wheel-builder image`, `Cgroup probe image`) run only when `cmru` is in the release scope. A release of any other project (`cmru release ciu`) skips them, although its gate and wheel build use the same `--pull=never` probe image and the wheel builder. The DinD row (KI-182) is the only image row that already runs per project.

**Wanted.** Evaluate the wheel-builder and probe rows for every project in the release scope against that project's own config, as KI-182 does for the DinD row.

**Close when.** A release scoped to a project other than cmru refuses before dispatch when its probe image is absent, shown by a test.

**Proved (2026-12-13).** The built-in `Wheel-builder image` and `Cgroup probe image` rows now
run for every project in the release scope and are keyed on the exact argv verbs
`cmru handler wheel-build` and `cmru tester-gate`; each row uses that project's release-source
env. `tests/test_release_gate_preconditions.py` proves a non-cmru wheel-build release with an
absent probe image exits 4 before dispatch and before a workspace exists, and the wheel-build
case shows both image rows. The per-verb table also proves a wheel-build project gets both
the wheel-builder and probe rows, a tester-gate project gets only the probe row, and a project
with neither verb gets no row and no Docker call. A PASS report de-duplicates a project that
contributes more than one row.

**Remaining.** This bounded fix satisfies KI-183's close condition only. The general
declared-preflight system, the Run-Gate image-identity row, and the bootstrap-version row
remain unplanned under KI-190 and were not widened or changed here.

## KI-185 adopt the cli-extended line-stream renderer in the cmru output layer

**Status:** OPEN; severity: medium.

**Amended 2026-11-24 (Opus design review):** Scope becomes CLI-EXT-35/38/39; CLI-EXT-36/37 are deferred (no consumer); CLI-EXT-40 is a rule (touched call sites use the renderer).

**Observed.** `cmru/src/cmru/output.py` owns a separate `SeverityStream` for
severity parsing and terminal colour. CMRU output therefore does not share the
line-oriented renderer proposed for `cli-extended`.

**Wanted.** Adopt the shared engine as a thin CMRU output adapter, then migrate
new and intentionally changed output call sites in small packages. Leave
untouched call sites alone until their own migration package. The current
multi-line `SeverityStream` defect is handled separately by P14.

**Design and implementation packages.** See the
[cli-extended line-stream renderer proposal](../libraries/cli-extended/docs/DESIGN-LINE-STREAM-RENDERER.md)
and CLI-EXT-35–CLI-EXT-40. Preserve CMRU's output contract; decide the existing
optional short timestamp behavior before removing its implementation.

**Close when.** The CMRU adapter delegates rendering to the shared engine,
output tests preserve plain and terminal behavior, and call sites have moved
incrementally with no independent CMRU severity parser or ANSI renderer left.

## KI-181 `dist_dir` containment accepts project-owned directories (`src`, `.git`, a symlink to another project directory)

**Status:** OPEN (filed 2026-11-18, residual of KI-175); severity: medium.

**Observed.** KI-175 requires only that the resolved `dist_dir` is a strict descendant of `project_root`. `dist_dir = "src"`, `".git"` or a symlink inside the project that points at another project's directory passes that rule, and the bundle build then removes it recursively before staging.

**Wanted.** A deny-list of directories the build must never remove (for example `.git`, the source directories declared by the bundle, and any path that is another project's root), or an explicit-ownership marker that a removable output directory must carry (created by the build on first use, required before any recursive removal).

**Close when.** Tests show `dist_dir` set to `src`, `.git` and a symlink to a sibling project directory is refused before any file is touched, while an ordinary `dist` (new or previously built by cmru) still works.

## KI-180 residuals of the KI-178 runner fix: signal between fork and `Popen` return, and a skipped pipe close when the group reap raises

**Status:** FIXED IN THIS BRANCH (P-core-06); filed 2026-11-18 as residuals of KI-178 items 1 and 2; severity: low.

**Amended 2026-11-24 (Opus design review):** Delivered by KI-188 (review L1): procio's `_SignalScope.spawn` defers a signal across fork/Popen and its `finally` closes the pipes; closes when P7 merges.

**Observed.** (1) A SIGTERM or SIGHUP that arrives in the microseconds between the fork and the return of `Popen` can leave the child unreaped, because the handler that turns the signal into `SystemExit` runs before the child handle exists. (2) If the whole-group reap itself raises, the explicit close of the output pipe is skipped; garbage collection closes it later.

**Code (checked against main at `5f862034b`).** `cmru/src/cmru/runner.py`: `_terminate_as_exit` installs a handler that raises `SystemExit(128 + signum)` and blocks nothing around the fork; `_run_command` sets `process = None` and assigns it only when `subprocess.Popen` returns, so a `SystemExit` raised before that assignment finds `process is None` and reaps nothing. The `except BaseException` branch calls `_reap_process_group(process)` and only then `process.stdout.close()`, so a raising reap skips the close.

**Wanted.** Block SIGTERM and SIGHUP with `pthread_sigmask` around `Popen` and unblock once the child handle is recorded; close the pipe in a `finally` that cannot be skipped by a failing reap.

**Close when.** A test delivers the signal inside the fork window (a patched `Popen` that signals the process before returning) and shows the child is reaped; a test makes the group reap raise and shows the pipe is closed.

## KI-179 `cmru abandon` withholds a superseded release candidate and offers no operator path

**Status:** OPEN (filed 2026-11-18); severity: medium (a stale candidate branch and its worktree stay behind with no supported way to retire them).

**Observed.** The branch `cmru-release-20261106_123441-ciu-yh40ow` carries one commit (`cf063357a`, `chore(ciu): prepare release inputs`, 32 added lines in `ciu/CHANGES.md`) whose CHANGES content equals main's `62d8b67c6` (the same subject, 33 added lines) except for two differences: the `source-end` marker (`ae894f93b0083af9c13a47e8962785ca02cd2e2d` on the candidate, `13cff77c1c7f5a3de59a74af8791a01a8723cd6b` on main) and one extra bullet on main under `### Testing`, `test(ciu): close the 100% coverage gap on the CIU-141/138/202 refusal paths ... (4bbf8d49a)`. So the content is a strict subset of main's, not identical. `cmru abandon` withholds it with "origin contains selected-scope release tag refs that changed during this transaction" (the ciu-v7.24.0, ciu-v7.24.1, ciu-v7.25.0 and ciu-v7.25.1 tags), and the message offers no operator path; the only way out is raw git.

**Second instance (2026-11-18, cli-extended 0.7.0).** A release attempt failed in its gate before any promotion and left the candidate `cmru-release-20261118_070201-cli-extended-h1uxqk` (head `50ae0429d`, not an ancestor of main, no tag pointing at it). The fresh retry then released `cli-extended-v0.7.0`; `cmru abandon --dry-run` on the failed candidate answered `Withheld ... origin contains selected-scope release tag refs that changed during this transaction: cli-extended-v0.7.0`. So a clean failed-attempt candidate becomes unretirable the moment its own retry succeeds. The operator retired it by hand after checking that the head is not an ancestor of main and no tag points at it (worktree removal, local branch delete, remote branch delete of that exact name). Wanted for this case: retire a candidate whose head is not reachable from main and not tagged, when the only changed tag ref is the one the superseding successful release created, printing those two checks as evidence.

**Third and fourth instances (2026-11-18, ciu 7.26.0).** Two failed attempts of one release each left a candidate: `cmru-release-20261118_143909-ciu-jskygu` (attempt 1; the gate refused because the tester image carried an older run-gate wheel; head `e8c45461f`, not an ancestor of main, no tag points at it) and `cmru-release-20261118_144606-ciu-agfllr` (attempt 2; the DinD sidecar image was absent, see KI-182; head `7370f13ba`, same facts). Both were retired by hand after the checks `not an ancestor of main` and `no tag points at it`. So `cmru abandon` still withholds a failed-attempt candidate once a later attempt has created the tag; the wanted behaviour is the one stated under the second instance above.

**Wanted.** An explicit, evidence-checked way to retire a candidate whose content is already on main (patch or content equivalence of every changed path) or whose version has since been released, without raw git: the command prints the evidence it checked (equivalent commit on main, or the released tag that carries the version) and refuses when it cannot show either.

**Close when.** Tests cover a candidate whose content equals a commit on main, a candidate whose version has a released tag, and a candidate with neither (still withheld, with the reason named), each without the operator running git.

## KI-178 a step hangs forever when its child exits but a grandchild keeps the output pipe open (estate-wide pattern)

**Status:** FIXED IN THIS BRANCH (P-core-06). Items 1 and 2 were fixed 2026-11-18; P-core-06 supplies items 3 and 4 through `cli-extended.procio`. Filed 2026-11-17 during the mdt-cockpit release; severity: high.

**Resolution/evidence, items 1 and 2 (2026-11-18).** `cmru/src/cmru/runner.py` `run_command` reads the child's pipe by descriptor with the same decoding as a text pipe, stops `OUTPUT_DRAIN_SECONDS` (2 s) after the child has exited, closes the reader, keeps the child's exit code and logs one WARN naming the holder pids from `/proc/<pid>/fd` (without pids when the scan fails). Children start with `start_new_session=True`; Ctrl-C, SIGTERM and SIGHUP (the last two turned into `SystemExit` for the duration of `run_command`, main thread only, previous handlers restored; a signal ignored at start, such as `nohup`'s SIGHUP, stays ignored and is inherited by the step) send SIGTERM to the group, SIGKILL after `GROUP_TERM_GRACE_SECONDS`, and reap it (cmru has no per-step timeout, so these are the only reaping triggers; SIGKILL of cmru itself still orphans the step). The output wait uses `selectors.DefaultSelector`, so pipe descriptors >= 1024 work. A child in its own session has no controlling terminal: reads on inherited fd 0 work, `/dev/tty` opens (sudo, ssh, git prompts) fail with ENXIO. Review fixes (2026-11-18): the fd-limit, signal-orphaning and terminal-wording corrections. Tests: `tests/test_runner_pipe_holders.py` (a `sleep 600` holder with exit 3 and exit 0, scan failure, unchanged ordinary output and exit code, split multibyte output, own session and group, whole-group interrupt by pid, SIGTERM-ignoring child, descriptor above 1024, SIGTERM and SIGHUP delivered to a driver process, handler install and restore, off-main-thread). SPEC S3.4a records the rule. **Still open:** item 3 (the no-progress watchdog, with its `cmru.toml` period) and item 4 (the shared helper; the same read-to-EOF shape remains in `build-push.py` and `ciu/src/ciu/engine.py`, tracked as CIU-220, MDT-104 and NL-83). Do not close KI-178 until both land.

**Amended 2026-11-24 (Opus design review):** Items 3-4 are delivered by KI-188 (P7 single package).

**Observed.** The shared buildkitd was restarted mid-build (host `apt upgrade`, 16:44:34Z). `docker buildx bake` failed, its `release-bake.sh` bash exited (`<defunct>`), but an orphaned VS Code dev-containers credential helper (`docker-credential-dev-containers-*`, parent 1) that docker had spawned kept the inherited stdout pipe open. `build-push.py` sat in `anon_pipe_read` and `cmru release` behind it for 11 minutes; killing only that helper made both exit at once.

**Cause.** `cmru/src/cmru/runner.py` (`for line in process.stdout:` then `process.wait()`) and the same shape in `build-push.py` and `ciu/src/ciu/engine.py:1605` read to EOF, and EOF means "every holder of the write end closed it", not "the child exited". Nothing bounds the time between the two, and nothing watches for output silence.

**Wanted.**
1. Read loop ends on child exit plus a short bounded drain (poll `process.poll()`; after exit, read what is available for N seconds, then stop), and logs a WARN that names the pids still holding the pipe (`/proc/<pid>/fd` scan) while the result keeps the child's own exit code.
2. Children start in their own session/process group so a timeout or Ctrl-C reaps the whole group, not just the direct child.
3. An optional no-progress watchdog per step (no output and no growth of the step's log for a declared period) that fails the step with the last output line and the live process tree. The operator names the period in `cmru.toml`; the default is generous, never infinite.
4. The shared helper lives in one place (cli-extended or cmru's runner) and the other tools reuse it: CIU-220, MDT-104 and NL-83 track the call sites.

Closed implementation plan for items 3 and 4: [cmru/docs/DESIGN-RUNNER-PROCIO-ADOPTION.md](docs/DESIGN-RUNNER-PROCIO-ADOPTION.md).

**Acceptance.** A test child spawns `sleep 600` with inherited stdout, then exits 3: the runner returns exit 3 within the drain period and logs the holder pid; a second test with a silent live child fails at the watchdog period with the process tree; a SIGINT test shows the whole group gone.

## KI-177 `cmru versions resolve` rewrites cmru.toml and silently drops its comments

**Status:** FIXED 2026-11-18 in `7b3364a7b` (merged into main by `5f862034b`; see KI-161); filed 2026-11-17 while releasing mdt-cockpit; severity: medium (a refresh deletes human-owned labels; here it removed the eight `ADVISORY ... MDT-013` comments that mdt-cockpit's `test_every_oci_target_is_labelled_advisory_and_points_at_mdt_009` requires, and the loss surfaced only as a release-gate failure).

**Problem.** After `cmru versions resolve` in `mdt-cockpit/`, the committed `cmru.toml` had 6 comment lines instead of 15; only the `resolved` values should have changed.

**Wanted.** `resolve` edits only the `resolved` tables it owns and preserves every other line and comment of `cmru.toml` (or refuses to write when it cannot).

**Close when.** An acceptance test with comments above and between version targets shows a resolve run leaves them byte-identical.

## KI-176 `cmru versions resolve` cannot refresh a project whose npm targets use `constraint = "*"`: it demands a hand-edited `package.json`

**Status:** FIXED 2026-11-18 in `7b3364a7b` (merged into main by `5f862034b`) for the cmru side: `resolve`, `resolve --dry-run` and `check` report every target whose resolved version the committed manifest does not allow in one run (target, resolved version, manifest requirement, exact `package.json` edit) and exit non-zero without writing; cmru does not rewrite `package.json` to get past this refusal (once the compatibility check passes, `_run_npm` does update `overrides` and the dependency fields of `package.json` for the resolved packages). **Still open outside cmru:** the stale-record message that tells a consumer to run `cmru versions resolve` is written by the consumer (mdt-cockpit `scripts/stage_tool_artifacts.py`, around the 28-day check) and should also name the manifest edit. Filed 2026-11-17 while releasing mdt-cockpit; severity: medium (a release stalls once the record passes its 28-day limit, with a message that names `resolve` as the fix and then `resolve` itself refuses).

**Problem.** mdt-cockpit declares `npm.copilot`, `npm.openclaw` and `npm.claudelink` with `constraint = "*"`, and the committed `package.json` pins exact versions. When the registry moves, `cmru versions resolve` stops at the first target with `target 'npm.X' resolves A, but <project> manifest requires 'B'`, one target per run, so three stale pins took three failed runs and hand edits of `package.json` (dependencies and overrides). The stale-record error ("run `cmru versions resolve` ... and commit the result") does not mention the manifest edit.

**Wanted.** Either `resolve` rewrites the manifest pins for `*` targets (it already writes `package-lock.json`), or every mismatching target is reported in one run with the edit to make, and the stale-record message names the manifest.

**Close when.** An acceptance test with two stale `*` npm targets shows one `resolve` run either refreshes both or lists both with the exact `package.json` change.

## KI-175 dist-dir escape can delete the project or its parent

**Status:** FIXED 2026-11-18 (filed 2026-11-16 during review round 1); severity: high (configuration can recursively delete the project checkout or another writable directory before a build).

**Resolution/evidence (2026-11-18).** `parse_config` now refuses a resolved `dist_dir` that is not a strict descendant of the resolved `project_root` (equal, parent, outside absolute path, or symlink that leaves the project), with an error naming `dist_dir`, the resolved path and `project_root`. Every recursive removal in `run_bundle` (legacy `dist_dir`, variant and success-cleanup staging trees) goes through `_remove_staging_tree`, which re-runs the containment and canonical-path check on freshly resolved paths immediately before `shutil.rmtree`. The rule is in SPEC S9.4 and the bundle table. `tests/test_bundle_dist_dir_containment.py` covers `"."`, `".."`, `"../.."`, an outside relative path, absolute outside/project/parent paths, a `dist` symlink to an outside directory, a variant build, a path component swapped to an outside symlink between parse and removal, and an ordinary `dist` build that still cleans only its own output; sentinels in the project, its parent and a sibling survive every refusal.

**Problem.** `parse_config` resolves `project_root` and `dist_dir` but does not require the resolved `dist_dir` to be a strict descendant of `project_root` (`cmru/src/cmru/bundle.py`, `parse_config`). In the legacy non-variant `run_bundle` path, `shutil.rmtree(config.dist_dir)` runs before staging begins (`bundle.py`, legacy cleanup near line 1122). `dist_dir = "."` can therefore remove the whole project root; `dist_dir = ".."` can remove its parent; an absolute `dist_dir` can target any directory writable by the process.

**Failure scenario.** An otherwise valid legacy `bundle.toml` sets `project_root` to the checkout and `dist_dir = ".."`. Running `cmru handler bundle-build` reaches the no-variant cleanup, recursively deletes the parent of the checkout, and then fails or continues against a missing tree. With `dist_dir = "."`, the checkout itself is removed before the build starts.

**Wanted.** Configuration validation must reject `dist_dir` unless its resolved path is a strict descendant of `project_root`. Cleanup must recheck that containment before recursive removal so a changed or redirected path cannot escape the project.

**Proposed acceptance test.** Use a scratch project with sentinels in `project_root`, its parent, and an absolute sibling directory. For the legacy non-variant build, try `dist_dir = "."`, `".."`, and an absolute path outside `project_root`; each must fail before cleanup and preserve every sentinel. A normal `dist_dir = "dist"` must still build and clean only its own output. Add a symlink or path-swap case if the cleanup recheck is implemented separately from parse-time validation.

**Close when.** The path constraints and cleanup recheck are documented in SPEC; the acceptance cases prove every escaping path fails before any file is touched and the ordinary in-project path remains supported.

**Remaining note (2026-11-18).** The rule is containment only: a `dist_dir` such as `src`, `.git`, or a symlink to another project's directory inside the project is a strict descendant and is accepted. The rule was deliberately not widened.

## KI-184 - `SeverityStream` decorates only the first line of a multi-line write

**Status:** FIXED 2026-11-18; severity: low (subsequent severity prefixes in a single write lose their terminal colour and prefix decoration).

**Problem.** `SeverityStream._write_normal` previously consumed every newline in the current text in one loop. Although it reset `_line_start`, `write` did not revisit the severity matcher for the remainder of that same write, so lines after the first were emitted raw.

**Resolution/evidence (2026-11-18).** `_write_normal` now writes one ordinary line and returns the text after its newline. `write` loops over that remainder from line-start state, preserving the existing candidate carry-over and return length. Tests compare multiline writes with newline-separated and mid-token chunks, exhaustively check all chunkings of a small multiline sample, cover a plain line followed by a severity prefix, and pin the original input length when a held candidate precedes multiline text. Against the pre-fix code, the focused suite failed 6 tests (4 passed). Four hand mutations were killed: omitting the line-start reset (6 failures), stopping after the first newline (5), dropping the held candidate (3), and counting the held candidate in the return value (1). The focused suite passes 10 tests on the fix.

**Close when.** Closed by the multiline severity boundary fix and its chunking, candidate and return-length regressions.

## KI-186 - migrate the remaining `subprocess.run` sites to `run_process`

**Status:** FIXED IN THIS BRANCH (P-core-06), as re-scoped on 2026-11-24. Its close condition is KI-189's routing part: captured `run_process` calls adopt `procio.run_capture`; the remaining ordinary `subprocess.run` sites migrate on touch. Filed 2026-11-18; severity: low.

**Amended 2026-11-24 (Opus design review):** The close condition becomes KI-189's: `run_process(capture=True)` delegates to `cli_extended.procio.run_capture` (+`stdin`); the private `_git` helpers fold into `git_auth.run_local_git`; the P6c/P6d slices are retired (remaining sites migrate on touch); `tester_gate.py` is frozen.

**Remaining sites.** `grep -c 'subprocess.run'` after P6b, excluding templates and the `process_run.py` wrapper:

| Module | Count |
| --- | ---: |
| `bundle.py` | 2 |
| `cli.py` | 8 |
| `config.py` | 1 |
| `delegated.py` | 1 |
| `gate_snapshot.py` | 3 |
| `git_auth.py` | 1 |
| `handlers.py` | 6 |
| `release_preconditions.py` | 3 |
| `runner.py` | 3 |
| `scaffold.py` | 1 |
| `tester_gate.py` | 7 |
| `transaction.py` | 4 |

**Candidate effect.** Not measured from existing campaign evidence.

**P6b slice (2026-11-19).** Migrated 19 of the 20 sites in `version.py` (8), `versions.py` (5), `changelog.py` (3), `release_notes.py` (2), and `config.py` (1). The remaining `config.py` GitHub token lookup passes `stdin=subprocess.DEVNULL`; `run_process` does not accept `stdin`, and this slice does not widen the wrapper.

**Wanted.** Migrate the remaining production `subprocess.run` sites to the shared `run_process` wrapper without changing command behavior.

**Close when.** The remaining modules use `run_process`, their behavior contracts pass, and the wrapper owns the shared subprocess keyword semantics.

## KI-187 - pipe-holder permission-skip test depends on real process scheduling

**Status:** FIXED 2026-11-24: closure evidence = P6b `7d8418727` passed the registered cmru `r0-r1` lane (controller HANDOFF #38, 2026-11-22 16:31Z). (Filed 2026-11-22; code fixed 2026-11-22; fix commit
`afd992c6db63635fb88a05655bd5586db47dd69d`); severity: test strength. The P6a r0-r1 gate at `9cf2a0733` failed once on
`tests/test_runner_pipe_holders.py::test_pipe_holder_scan_skips_processes_it_cannot_inspect` while another
gate ran, then passed on an identical-head rerun. The P6b r0-r1 gate at `015bdb7bb` failed on the same test
while gates again ran concurrently. The test started two real `sleep 600` processes and relied on their
descriptors becoming visible before it injected an inspection failure, making its verdict depend on
scheduling and host load.

**Wanted.** Replace the real processes, pipe descriptors, fixed waits, and signal cleanup with a deterministic
synthetic `/proc` observation. Monkeypatch the scanner's `os.listdir`, `os.readlink`, and `getpid` boundaries
through pytest's `monkeypatch` fixture, and assert in one scan that a visible matching holder is returned, an
inaccessible PID is skipped, the current PID is excluded, and non-PID `/proc` entries are ignored. That
deterministic synthetic oracle is present in the test fix.

**Interim gate evidence.** The `cmru-r0-r1` result at
`b779f2b6a46b1df5e8963f46797df5f0c25f5584` (R0 `PASS`, R1 `PASS`; outcome `PASS`, exit code `0`) is
historical/interim evidence from the pre-integration commit, not final evidence for the integrated P6b head.

**Final closure evidence.** Final P6b closure requires the integrated final head to pass the registered
`cmru-r0-r1` lane. After that gate, the controller will record the final-head receipt in
`artifacts/release-program-20261027/reports/p6b-cmru-finalization.json`.

**Closed 2026-11-24.** The integrated final P6b head `7d8418727` passed the registered `cmru-r0-r1` lane
(release-preconditions 449/449, R0/R1 PASS); receipt
`artifacts/release-program-20261027/reports/p6b-cmru-finalization.json`; controller HANDOFF #38 UPDATE
2026-11-22 16:31Z.

**Close condition.** The focused oracle has no real child process, pipe, fixed wait, signal, or scheduler
dependency; a scanner that reports the inaccessible PID, drops the visible holder, includes the current PID,
or treats a non-PID entry as a process fails it; and the integrated final P6b head passes the registered
`cmru-r0-r1` lane with green controller evidence.

## KI-188 - P7 prerequisite chain costs more than the change

**Status:** FIXED IN THIS BRANCH (P-core-06). Filed 2026-11-24; severity: low.

The P7 code change is small: it deletes about 150 lines of `runner.py` that duplicate procio, calls `run_streaming`, and adds one config key. The planned prerequisites (the P7.0a `RUN_GATE_LANE_CAPS_V1` fact and cmru-side allowlist, the P7.0b image-evidence chain) cost more than that change and couple cmru's tests to Run-Gate lane names, Assay declarations and the tester image path.
**Wanted.** P7 is ONE package (one merge), ordered after KI-141 part 7. Order: cli-extended 0.8.0 release, then the tester-unified image, then P7.
- TP-13 replaces P7.0a and the allowlist. P7 does not edit `cmru/assay.toml`; the TP-13 predicate is per `libraries/test-policy/docs/DESIGN-CONTAINMENT-MARKER.md` (finite effective `memory.max` and `pids.max` AND a private PID namespace).
- P7.0b becomes a pin bump plus an import smoke (`python -c 'import cli_extended.procio'` in the selected image).
- Pass `progress_paths=()`: the log is written only from pipe bytes, which already count as progress.
- The design note keeps decisions only (D-178, D-179, the 1,800 s finite default with no off value, precedence, source diagnostics); the mutation and presentation tables go.

Closes KI-180 and KI-178 items 3-4.
Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md H2

## KI-189 - run_process adds no policy

**Status:** FIXED IN THIS BRANCH (P-core-06), routing part. Captured `run_process` calls now delegate to `procio.run_capture` with bounded draining, a group-reaping timeout, strict decoding and the `stdin` guard. The remaining private `_git` helper folding and ordinary process sites remain on-touch work under KI-186's re-scoped close condition. Filed 2026-11-24; severity: low.

`cmru/src/cmru/process_run.py` `run_process` is `subprocess.run` with renamed keywords. It gives captured probes none of KI-178's protection (a `git` credential helper or a `docker` call that leaves a grandchild holding the pipe still hangs) and cannot express `stdin=DEVNULL`. About 13 private `_git` helpers coexist with `git_auth.run_local_git` (95 uses).
**Wanted.** In the P7 package (KI-188), `run_process(capture=True)` delegates to `cli_extended.procio.run_capture` (bounded drain, timeout that reaps the group, strict decoding) with a new `stdin` parameter. The private `_git` helpers fold into `git_auth.run_local_git` (one error shape), on touch. The P6c/P6d slices are retired; remaining `subprocess.run` sites migrate on touch. `tester_gate.py` is frozen (KI-191).

KI-186's close condition becomes this one.
Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md H3

## KI-190 - estate gate knowledge lives in the generic release engine

**Status:** OPEN (filed 2026-11-24); severity: medium.

**Amended 2026-11-24 (P-core-13 design):** Decisions in `docs/DESIGN-DECLARED-PREFLIGHT.md`: `[steps.preflight]` is a reserved one-command step, run before dispatch in a `git archive` export of the release revision; stdout is one JSON document (`format` 1, statuses `PASS`/`FAIL`/`SKIPPED`), and malformed output fails closed with exit 4; the bootstrap literal check moves to `estate-lint` (see KI-194); the closeout lanes come from `run-gate --list --json`, and a missing lane refuses; implementation follows P-core-06 and P-core-12 M0.

`release_preconditions.py` runs `exec()` on `cmru/tools/run_release_gate.py` read from a git blob, calls its private `_current_run_gate_identity`, hard-codes project `cmru`, `tester-unified` and `run-gate.root.toml`, and derives remedies by regex over error prose. A shell snippet must match a block in `docs/BOOTSTRAP-FROM-ZERO.md` (a documentation drift check that blocks releases). `gate_snapshot.py` now has `_ASSAY_CLOSEOUT_LANES = ("cmru",)` (KI-141 part 7 retired the first-release closeout set). KI-183 is a direct symptom.
**Wanted.** An optional declared `[steps.preflight]` in the project grammar, run by the generic runner for every project in scope before dispatch, printing JSON rows `{check, status, detail, remedy}` (cmru's own `cmru.toml` declares `python tools/run_release_gate.py --preflight --json`). Remove the exec/regex identity check. The bootstrap-literal check moves to the owning project's own lane, or to `estate-lint` (the top-level estate checks) if it is genuinely estate-wide (see KI-194; P-core-13 moves it). `gate_snapshot` takes its lanes from config. The release path needs one real dry-run to prove it.

Closes KI-183.
Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md H4

## KI-191 - tester-gate is a second gate runner

**Status:** OPEN (filed 2026-11-24); severity: medium.

**Amended 2026-11-24 (P-core-13 design):** `cmru handler wheel-build` also starts the cgroup probe (`handlers.py:651` → `tester_gate.check_slice_unit` → `_run_probe`, `--pull=never`). Removing tester-gate must keep `check_slice_unit` and the probe preflight row for wheel-build; only the DinD row goes with it (`docs/DESIGN-DECLARED-PREFLIGHT.md` D13).

`cmru tester-gate` (`tester_gate.py`, 1,120 lines: DinD sidecar, cgroup probe, device throttles) duplicates Run-Gate's job of container placement, caps and DinD. Only `ciu/cmru.toml` (two lanes, one with `--enable-docker`) and `topos/cmru.toml` (one command lane) still use it.
**Wanted.** Migrate ciu (CIU-225; the DinD lane is the real work) and topos to run-gate lanes. Deprecate `tester-gate` in the next minor and remove it in the next major, together with the DinD preflight (KI-182). Until then it is frozen: no P6c slice and no P7.2 changes beyond keeping it importable.

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md H6

## KI-192 - six GitHub HTTP clients inside cmru

**Status:** OPEN (filed 2026-11-24); severity: low.

`cli.py`, `release.py` `GitHubReleases`, `hosts/github.py` `GitHubReleaseHost`, `ghcr.py` `GitHubPackages`, `tool_deps.py` and `resolve.py` each carry their own client; timeout, retry (KI-144) and error mapping are per-client because tests monkeypatch a bare `urlopen`.
**Wanted.** `hosts/github.py` becomes the one transport with one timeout and retry policy; the other modules become thin typed wrappers on it, and tests fake the transport object, not `urlopen`. Migrate on touch, starting with `cli.py`'s GHCR and cleanup functions extracted into `cleanup.py` (KI-200).

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md M1

## KI-193 - tests pin call shape; round-named files

**Status:** OPEN (filed 2026-11-24); severity: low.

Keyword-shape oracles (`test_process_run.py`, the `urlopen` monkeypatching) turn every refactor into test churn, and about 105 round-named files (`*adversarial*`, `*final*`, `*residual*`, `*gaps*`, ...) hide where a behaviour's oracle lives and grow R0 and R2 time.
**Wanted.** Oracle rule: assert observable behaviour at a fake boundary (a temporary git repo, a fake transport, a fake `/proc` root), never the keyword arguments of a call. New tests go into module-named files; round-named files are folded in when touched. A mutant that only a kwargs oracle can kill is paired with the behaviour it changes; if it changes none, it is equivalent and is recorded as such.

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md M2

## KI-194 - cmru suite judges other projects

**Status:** FIXED IN THIS BRANCH (P-core-12) for the image suite, the estate checks and the budget groups; residual files listed in the amendment below; filed 2026-11-24, severity: medium.

Originally: `tests/test_tester_unified_image.py` (5,441 lines, the tester-unified Dockerfile and `gen-requirements.py`), `test_dependency_levels_pyproject.py::TestRealEstate` and the bootstrap-order tests judge other projects; the P6b final gate failed on 13 such tests when tls-edge was added to the tester PROJECTS list. `tests/test_gate_budgets.py` restates Run-Gate's budget rule.
**Wanted.** Cross-project checks move to the project they check (the tester-unified checks to tester-unified's own lanes); anything genuinely estate-wide becomes a lane of `libraries/test-policy` (`estate_test_policy`). There is no new top-level estate-lint directory. `test_gate_budgets.py` is deleted after RG-296. cmru's gate then judges cmru.

**Amended 2026-11-24 (P-core-12; supersedes the "Estate-wide" and "There is no new top-level estate-lint directory" sentences in the `Wanted` paragraph above, kept for the record).** The layout is a new top-level **`estate-lint/`** with its own `run-gate.toml`; a `libraries/test-policy` estate lane was rejected because test-policy owns the test *policy* plugin, not estate facts. What moved:

- `tests/test_tester_unified_image.py` -> `tester-unified/tests/` (pure move, no body edit), judged by the new `tester-unified/suite` command lane; cmru no longer reads `gen-requirements.py` `PROJECTS`, so adding a project turns only `tester-unified/suite` red.
- `test_dependency_levels_pyproject.py::TestRealEstate` and the bootstrap-doc order tests -> `estate-lint/tests/test_estate_dependency_levels.py`; the `estate-lint/suite` lane runs that suite AND `run-gate lanes --check --all --strict` over the estate.
- `tests/test_gate_budgets.py` keeps only what `lanes --check` does not decide (exact lane pairing, cmru's canary policy, the mutation lane's `--timeout-seconds` floor); the margin and canary-budget groups are gone. The file is not deleted: RG-296's check does not cover those three groups, so deleting it would drop them silently.

No enforcing project registry exists (no guard test fails for an unregistered directory), so `estate-lint/` is a directory plus a lane plus a README, not a registry entry. Out of scope here: `run-gate-project/tests/test_lanes_check.py::test_real_repository_all_has_no_findings` duplicates the new estate-lint step.

Residual, not moved here: four cmru test files still read other projects (`test_bootstrap_from_zero_sequence.py`, `test_tester_image_cli_extended_identity.py`, `test_installed_wheel_subprocess.py`, `test_w2_integ.py`; the bootstrap-literal check is P-core-13). Two consequences of the new layout: (1) `cmru r0-r1` no longer checks the outer >= inner + 5m and canary-budget rules, so a merge that edits only `run-gate.toml` or `assay.toml` should also run `estate-lint/suite`; (2) `estate-lint/suite` runs the image's installed `run-gate`, not `{worktree}/run-gate-project/run_gate.py`, so a change to `_check_lanes_project` is judged by the previous checker.

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md M5/M6

## KI-195 - test guard ships in the runtime wheel

**Status:** OPEN (filed 2026-11-24); severity: low.

`cmru/src/cmru/process_guard.py` (278 lines of test-only code) ships in the production wheel and is used only by `cmru/tests/conftest.py`; it is one of three differently-specified test-descendant guards.
**Wanted.** After TP-12 (the leftover-children guard in `estate_test_policy`) is adopted in cmru, delete `process_guard.py`.

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md H5

## KI-196 - installer wheel set baked into get.py

**Status:** OPEN (filed 2026-11-24); severity: medium.

`cmru.toml` of tls-edge lists 11 `[[project.installer.wheels]]` entries that `get.py` `WHEEL_SPECS` freezes at render time. When ciu gains a dependency the release build fails until someone edits the list; an older self-copied installer cannot install a newer bundle with a different closure.
**Wanted.** The installer derives the wheel set from the verified bundle manifest (`manifest[distribution] = {wheel, sha256, size}`), keeping only the ordering rules (cli-extended first); drop `[[project.installer.wheels]]`. The fail-closed unlisted-wheel check in the manifest writer stays.
Consumer: T5 (tls-edge).

Source: .controller-state/design-review-2026-11-24/tls-edge.md M1

## KI-197 - release surface follow-ups

**Status:** OPEN (filed 2026-11-24); severity: low.

Five small cmru release-surface items raised by tls-edge:
- `tarball-publish` reads the declared `[[project.variants]]` by default (as `bundle-build` does), so the repeated `--variant` argv and the test guarding it go (M3);
- released CHANGES sections keep no pending-notes markers; cmru folds pending notes without leaving the markers in history (M2);
- bundled first-party versions and sha256 come from the manifest into the release notes automatically (M2);
- the instance root is passed explicitly (adapter argument and launcher env) instead of walking from `sys.prefix` to `current` (L2);
- no wizard text in `get.py`'s header when no questions are declared (L3).

Consumer: T5 (tls-edge).
Source: .controller-state/design-review-2026-11-24/tls-edge.md M2, M3, L2, L3

## KI-198 - freshness rule implemented five times

**Status:** OPEN (filed 2026-11-24); severity: low.

The 14-day freshness rule is implemented separately in tls-edge `stage-wheels.py`, topos `build_daemon_lock.py`, pwmcp `resolve-playwright-version.py` and two mdt-cockpit scripts, although cmru's `versions`/`tool_deps` already own freshness.
**Wanted.** One freshness implementation in `tool_deps` for tls-edge, topos, pwmcp and mdt, keeping the semantics (pip `--uploaded-prior-to` with a PyPI timestamp cross-check).

Source: .controller-state/design-review-2026-11-24/tls-edge.md H6

## KI-199 - two R2 paths

**Status:** OPEN (filed 2026-11-24); severity: medium.

cmru runs R2 two ways: lanes `mutation` and `r2` run `tools/mutation_campaign.py` (1,502 lines, own `--resume` and evidence format; `gate_snapshot.py` seeds its resume files), and the native lane `assay-first-release-r2`. R2 debt is recorded in four places (the `.assay/mutation-postponed-cmru.json` marker, the snapshot's `deferred_lanes`, KI-141's prose, the T3 ledger).
**Wanted.** After assay B564 (and the B561 native whole-target R2 with `--carry-forward` in production), retire `tools/mutation_campaign.py`, the `mutation`/`r2` command lanes, their test and the snapshot seeding. The T3 ledger is the only record of what is owed; KI-141 becomes a pointer (not edited here).
Owner: T3 (vbpub-assay); filed here, worked there. The surviving follow-up lane is the native run-gate lane `assay-first-release-r2` (assay lane `cmru-first-release-r2`).

Source: .controller-state/design-review-2026-11-24/assay.md H6; cmru-cli-extended.md L2

## KI-200 - structure on touch

**Status:** OPEN (filed 2026-11-24); severity: low.

On-touch structure work, no big-bang rewrite:
- split `cli.py` (9,399 lines, 205 top-level functions) into `cleanup.py` (on KI-192's transport), `tags.py`, `config.py` (`load_config`) and `release_controller.py`; `transaction.py` is 4,252 lines;
- the runner stops mutating the process-global `os.environ`: after P7 (KI-188), build an explicit env mapping and pass it to `apply_env_command`, `maybe_login` and `run_streaming`;
- SPEC links the generated `docs/cli-surface.json` instead of embedding about 900 lines of CLI tables, and KI-171 is generated from it;
- closed KIs move to a `KNOWN_ISSUES_CLOSED.md` archive; design notes carry decisions and contracts only.

Source: .controller-state/design-review-2026-11-24/cmru-cli-extended.md M7, M8, M9

## KI-201 - wheel-publish glob is derived from the tag prefix and the dry run never checks it

**Status:** FIXED IN THIS BRANCH (filed 2026-11-24); severity: medium.

`cmru handler wheel-publish` without `--glob` matches `<prefix with - as _>-*.whl` (`handlers._wheel_glob`), taken from the tag prefix rather than from the distribution the build produced. For test-policy (prefix `test-policy`, distribution `estate-test-policy`), the first release `test-policy-v0.1.0` built `estate_test_policy-0.1.0-py3-none-any.whl`. It then failed at the push step with `No artifact in .../libraries/test-policy/dist (glob: test_policy-*.whl)`, after the tag was already on origin. The preceding `--dry-run` passed, because it never resolves the publish glob against the build's output. Recovery was post-publication: delete the tag by exact object, abandon, and re-release.

**Wanted.**
- `wheel-publish` defaults its glob to the built distribution's escaped name, from the build-output record or `[project] scm_dist`. The prefix is never used.
- `cmru release --dry-run` (or the config validation) refuses when a `wheel-publish` glob cannot match the wheel name the build will produce.
- Tests: a project whose prefix differs from its distribution publishes with no `--glob`, and a mismatched explicit `--glob` fails before the tag is pushed.

The immediate fix is the explicit `--glob` in `libraries/test-policy/cmru.toml`, with `libraries/test-policy/tests/test_release_contract.py` as its guard. Every other wheel project's prefix matches its distribution name (checked 2026-11-24).

Review notes for the implementation (2026-11-24):
- The `--glob` help text at `handlers.py:1247` says `default: <prefix>-*.whl`, but the real default turns `-` into `_`.
- The `_wheel_glob` docstring calls this "PEP 503 dist-name normalisation", which is wrong; it is the wheel-spec escaping.
- `scm_dist` is optional (`truenas/tnt/cmru.toml` has none), so a derived default needs a fallback.
- `libraries/test-policy/tests/test_release_contract.py` pairs argv items by position; walk the argv instead.

**Fix (2026-12-13).** `wheel-publish` now derives its default from the retained build record's
wheel filename, then `[project] scm_dist`, then the single wheel in `dist`; the tag prefix is
not an input. Its help text and escaping docstring match that contract. Release preflight
reads each project's `wheel-publish` argv, obtains the project's `scm_dist` and planned
release version, and refuses an explicit selector that cannot match the resulting wheel with
exit 4 before dispatch and before any tag exists. The test-policy contract now requires its
explicit `estate_test_policy-*.whl` selector and walks argv by option name. Witnesses:
`tests/test_wheel_publish_distribution_glob.py` proves a `test-policy` prefix publishes an
`estate-test-policy` distribution with no `--glob`; the same file and
`tests/test_release_gate_preconditions.py` prove a wrong selector stops a dry-run before
dispatch/workspace creation.

## KI-202 - every cmru release becomes the repository-wide GitHub "Latest"

**Status:** PARTIALLY FIXED in 8.1.0, and its stated FIX IS MEASURED WRONG (2026-12-10); severity
STILL OPEN. `create_release` now sends `"make_latest": "false"` (commit `71d44e74f`), but that
does **not** prevent the badge: measured on v8.1.0's own release minutes after publishing,
`releases/latest` returned `cmru-v8.1.0`, and direct API experiments on 2026-12-10 established:

| request | effect on `releases/latest` |
|---|---|
| `{"make_latest": true}` (either JSON boolean or the string `"true"`) | moves the badge to that release |
| `{"make_latest": false}` (JSON boolean) | **ignored** — badge unchanged |
| `{"make_latest": "false"}` (string, what cmru sends) | **ignored** — badge unchanged |

So `false` is not an instruction to release the badge; it is a no-op. The badge is assigned to
the newest non-draft, non-prerelease release and can only be MOVED, never cleared. The only
routes that actually keep a monorepo badge off a tool's release are therefore: (a) publish that
tool's releases as **prerelease** or **draft** (they are then never candidates), or (b) accept the
badge and document that `releases/latest` is meaningless in a monorepo, or (c) an operator
PATCHing the badge to a chosen release after each publish — which is the same manual step KI-202
was filed to remove. The `"make_latest": "false"` field is harmless and stays (it does state the
intent), but it must not be recorded as the fix.

**Operator decision 2026-12-10: WON'T FIX — document it instead.** Publishing as
prerelease/draft was rejected because the installer's own `resolve_latest_tag` skips both, so it
would break the `curl | sh` one-liner; an automatic re-PATCH to a designated owner was rejected as
racing machinery. The rule is now stated where a consumer will meet it: the README's opening
paragraph carries a blockquote saying the repository-wide `releases/latest` badge names whichever
product released last, can only be moved and never cleared, and must never be linked in place of
the per-product `<prefix>-latest` pointer or cmru's own resolver.

**What the item originally said, kept for the record.** `release.GitHubAPI.create_release`
(`release.py:219`) posted `{tag_name, name, body[, target_commitish]}` with no `make_latest`
field, so every cmru release, including the thin `<prefix>-latest` pointer releases, took over
the repo-global Latest badge. On 2026-11-24 `releases/latest` returned `test-policy-latest`. In a
monorepo with per-tool tag prefixes, "Latest" is meaningless and misleads anything that follows
it: docs links, install one-liners, and third-party tooling that defaults to `releases/latest`.
cmru's own resolution is not affected: `resolve_latest` scans `<prefix>-v*` across pages. The
second half (the installer `resolve_latest_tag` single-page limit) remains unfixed.

A second, related limit is in the generated installer `templates/get.py.tmpl` (rendered into `ciu/get.py`, `pwmcp/get.py` and `tls-edge/get.py`). `resolve_latest_tag` reads ONE page (`?per_page=100`) and filters by prefix. Once more than 100 newer releases of other tools exist, a tool's newest release falls off that page: the installer then picks an older version, or fails with "No ... releases found".

**FIXED 2026-12-10 (installer half only).** `resolve_latest_tag` now walks the listing page by page and stops at the first page that yields a prefix match (pages are creation-date descending, so later pages cannot hold a higher SemVer; a short/empty page is GitHub's end marker and ends a no-match walk). Four tests in `cmru/tests/test_installer_w1.py::TestReleaseListingPages` cover page-2 resolution, stop-at-first-match, the short-page end, and drafts/prereleases on later pages; the single-page form fails the first two (negative control run). The page-size constant `_RELEASES_PER_PAGE` is asserted against the URL so the short-page end marker cannot silently drift. `ciu/get.py` and `tls-edge/get.py` were regenerated (`cmru installer` render produces byte-identical output; `TestRealProjects` pins both).

**Wanted.**
- `create_release` sends `"make_latest": "false"` for every release, or an explicit config names the single project that may hold "Latest" and only its versioned release sets it. The pointer releases never set it. Existing releases need one manual PATCH to clear the badge, given as a documented command.
- The installer template pages through releases (like `resolve_latest`), or reads the project's own `<prefix>-latest/latest.json` pointer, which cmru already publishes.
- Tests at the fake HTTP boundary: the create payload carries `make_latest: "false"`; an installer listing whose matching tag sits only on page 2 still resolves it.

Source: vbpub-edge, via the main controller (get.py investigation), 2026-11-24.

## KI-203 - promotion refuses a clean merge when origin/main changed the released project's paths

**Status:** FIXED IN THIS BRANCH `promotion-20261213`; formerly OPEN (filed 2026-11-24, operator challenge); severity: medium.

`transaction._merge_origin_main_into_candidate` (`transaction.py:3609`, the refusal at about :3655-3662) refuses to promote a published release when origin/main advanced AND `git diff merge-base..origin/main -- <project paths>` is non-empty, even when the merge itself is clean. The stated reason is that "merging would land content that differs from what was gated and published". On 2026-11-24 the mdt-cockpit release published, then refused promotion because main had touched `mdt-cockpit/CHANGES.md`, its backlog and `host-setup/*`. The main controller landed it by hand with a clean merge, and the `[Unreleased]` entries from main stayed unreleased.

The operator's point: the release is isolated by design. It is built and published from a snapshot commit, and the tag points at the candidate commit, not at main's tip. Promotion only records release metadata on main (the version record, the CHANGES section, release docs). A post-snapshot change to the project's paths on main does not change what was released, and main containing newer project commits than the tag is the normal state of a busy project. The refusal adds a manual step to every release of an active project and protects nothing that a clean merge breaks.

What promotion lands on main: the candidate's `chore(<proj>): prepare release inputs` commit (`cli.py:5460`, `_commit_prepared_generated`), which holds the prepare step's declared `commit_generated` outputs plus the changelog, and, for the `file:` version strategy only, a `chore: bump ...` VERSION commit (`version.py:469`). `scm` and `counter` versions live only in the tag. There is no separate release-history file: the configured `changelog` is the history.

How the changelog changes: `changelog.py:740-792` inserts a new generated `## [X.Y.Z] - date` section after the `<!-- cmru: release history -->` marker. It leaves the `## [Unreleased]` heading in place. `fold_unreleased_notes` (`changelog.py:90`) moves the `[Unreleased]` body into that section's `PENDING_NOTES` block and leaves only HTML comments under `[Unreleased]`. Measured with a scratch git repo (review, 2026-11-24):
- `[Unreleased]` empty at snapshot time, main adds a bullet: the merge is clean, and the bullet correctly stays under `[Unreleased]`.
- Notes folded at snapshot time, main adds a bullet under `[Unreleased]`: the merge CONFLICTS, because the candidate rewrote that body. It is never a silent mis-attribution, but it is the same manual step the operator objects to.

The real hazard for an automatic clean-merge promotion is the `commit_generated` outputs. They are inside the project's paths (generated source, lockfiles), so today's refusal protects them. A clean merge in which main ALSO edited such a file can land a generated file that neither side produced. A generated file that is stale against main's newer inputs is main's existing state before the merge, not something the merge creates; the next prepare regenerates it. cmru declares no inputs for `release.commit_generated` (`cli.py:644-653`: output paths only).

**Wanted.**
- Promote automatically when the merge is clean. Refuse on a real conflict or on a failed post-merge check. Print the overlapping project paths as INFO.
- A CHANGES-aware resolution of the folded-notes conflict. The folded notes are known: the merge-base's `[Unreleased]` body, also held in the released section's `PENDING_NOTES` block. Resolve ONLY when main's `[Unreleased]` body is the merge-base body plus added lines. The result's `[Unreleased]` body is exactly those added lines, and the released section stays the candidate's. Refuse when main edited or deleted a folded line, which would otherwise be released twice or lost.
- Post-merge checks before pushing main. On failure, abort the merge and keep today's refusal and recovery text. Each of these is byte-identical to the candidate's:
  - the configured changelog's released section;
  - the `file:` VERSION file (when used);
  - every `commit_generated` path (that is, refuse when main changed one since the merge-base).
  State, with no test needed: the tag points at the candidate commit, which is always an ancestor of the `--no-ff` merge.
- Update the merge commit message and the docstrings. `transaction.py:3668` hard-codes "none of the released project's paths changed".
- Multi-project runs: `_release_projects_sequentially` (`cli.py:3951`) continues the next project on the merged candidate, so main's changes to project A reach later projects in the same run. Each is still gated on that tree, so this is safe; say so in SPEC.
- Cases that already fail safe (one line each in SPEC):
  - a main revert or deletion of the changelog is a modify/delete conflict, so refused;
  - two releases of one project both insert after the marker, so a conflict;
  - the next release's range and source-end cursor handle post-snapshot commits (`changelog.py:719`).
- Tests with real git repositories in tmp_path:
  - main edits an unrelated project file: promoted;
  - an empty `[Unreleased]` and main adds a bullet: promoted, and the bullet stays unreleased;
  - folded notes and main adds a bullet: promoted by the CHANGES-aware resolution, with main's bullet under `[Unreleased]` and the released section unchanged;
  - main edits a `commit_generated` path: refused;
  - a real conflict elsewhere: refused, with the candidate unchanged.
- SPEC: S-REL promotion text (`docs/SPEC.md` about :1503) and RELEASE-TRANSACTIONS.md "Failure and retained candidate" (about :556).

Design home: P-core-14 (release-surface items) or the P7 package, whichever reaches transaction.py first.

Source: the operator via the main controller, 2026-11-24 (mdt-cockpit release).

## KI-204 - tester-unified/build-image.sh run by hand has undeclared env and builder assumptions

**Status:** CLOSED/FIXED at `17545cf91`; severity: low. `c36bc5a6e` implemented the wanted contract, and the post-merge gate found that the new prerequisite sweep pre-empted specific argument refusals; `17545cf91` moved it below argument validation while retaining one combined report for all remaining missing inputs.

Building `tester-unified:wave-20261124b` by hand on the cockpit (P-core-05) failed twice before it worked:
- `build-image.sh` calls `cmru tester-gate` as a host-slice preflight. That needs six values (`CMRU_TESTER_UNIFIED_IMAGE`, `CMRU_TESTER_MEMORY`, `CMRU_TESTER_MEMORY_SWAP`, `CMRU_TESTER_CPUS`, `CMRU_TESTER_PIDS_LIMIT`, `CMRU_TESTER_CGROUP_PROBE_IMAGE`), which normally come from `cmru.orchestration.toml` through `cmru release`. The script neither sets them nor names them in its usage text.
- The cockpit environment sets `BUILDX_BUILDER=mdt-managed`, a remote BuildKit that cannot see local daemon images. The build then fails with "pull access denied ... tester-base:local". It works with `BUILDX_BUILDER=default`, which `tester-unified-rust/build-image.sh` already exposes as `--builder` (its own default is `mdt-managed`).

**Wanted.**
- The six values live in `cmru.orchestration.toml` `[orchestration.defaults.env]`, some with `${...}` expansion, so a plain shell read is not enough. `tester-unified-rust/build-image.sh:88-151` already reads the six values (inline `tomllib`, `${X:-y}` expansion, the caller's environment winning) and passes them to `tester-gate`; share that loader, or have `cmru tester-gate` load the orchestration defaults itself, rather than adding a third loader. Otherwise refuse naming them.
- It takes `--builder NAME` (default `default`; note that `tester-unified-rust/build-image.sh` defaults to `mdt-managed` and only its `build-dev-image.sh` defaults to `default`) and refuses a builder whose driver cannot see the local base image, with a clear message.
- The README documents a hand build.
- Tests at a fake docker/cmru boundary.

Source: vbpub-core, P-core-05 image build, 2026-11-24.

**Outcome (2026-12-13).** The six tester-gate inputs are named in `--help`, and a direct build reports every remaining missing input together before downloading or building. `--builder NAME` selects the Buildx builder with `TESTER_UNIFIED_BUILDER`/`mdt-managed` as the default; the usage explains why a local-only base needs `default`, and invalid names are refused. The README documents the hand build, while `cmru/tests/test_tester_image_cli_extended_identity.py` exercises the docker/cmru boundary. The 2026-12-13 post-merge gate exposed a usability regression in the order of those refusals: environment prerequisites ran before argument validation, so a malformed cli-extended request was answered with an unrelated list of missing environment values. The same change moves that complete prerequisite sweep below all typed-argument checks.

## KI-205 - P-core-06 (procio adoption) review follow-ups

**Status:** OPEN (filed 2026-11-24); severity: low. Source: the Opus r1 review of P-core-06 (MERGE-WITH-FOLLOWUP, merged as q243, cb1cbf66f). Items L1 and L2 are behaviour; the rest are tests and prose.

**Wanted.**
1. **Escaped PIDs are never shown** (`src/cmru/runner.py:500-512`). The watchdog report prints `render(source)` and `tree_lines`; `ProcessEntry.line` has no pgid and `WatchdogReport.escaped_pids` is dropped, so a `setsid`-escaped descendant that survives cannot be told apart from the killed tree. Print and log one line `not killed (escaped the step's process group): <pids>` when `escaped_pids` is set. Test with a `setsid` grandchild and a handshake.
2. **SIGTERM converted to `SystemExit(143)` is swallowed by refusal handlers.** Every captured probe now runs inside procio's signal scope, so a SIGTERM during one raises `SystemExit`. `doctor.py:149` turns it into `ValueError("the configuration is invalid")` (`load_forge_config` -> `config.py:491` `git rev-parse` is a captured probe) and carries on; `versions.py:855` and `versions.py:1463` turn it into `VersionsError`. Before P7 SIGTERM killed cmru there. Re-raise a caught `SystemExit` whose code is >= 128 unchanged. Related: CLI-EXT-51 (`_SignalScope` replaces a caller's own handler).
3. **The drain bound is pinned only to <= 60 s** (`tests/test_runner_procio_adoption.py:354-397`). A mutant to 30 s survives. Also assert that the WARN body contains `stopped reading after 2s` (procio renders `drain_seconds` into it).
4. **Assertions dropped when `tests/test_process_run.py` was rewritten:** the `[INFO] external-tool: tool argument` echo of `delegated._run` (re-add the `capsys` assertion), doctor's `timeout` forwarding, and a captured missing-executable test (`pytest.raises(FileNotFoundError)`; the design lists "a missing executable still raises the plain spawn error").
5. **`stdin=DEVNULL` oracle depends on the environment** (`test_run_process_stdin_devnull_is_expressed_as_immediate_eof`, :627). If the lane's fd 0 is already `/dev/null`, a mutant that drops the forwarding survives. Run the call from a driver subprocess whose stdin is a test-held open pipe with pending data and have the child report `os.readlink("/proc/self/fd/0")`.
6. **The whole-module marker `requires_contained_cgroup`** covers pure config/refusal/revision-5 tests in `test_runner_procio_adoption.py` and `test_process_run.py`, which start no processes; under `estate_policy = "warn"` a non-contained runner skips them silently. Mark only the process-signalling tests.
7. **Test nits:** `holder` in `test_holder_warning_is_once_...` is assigned after the join (read the pidfile right after `_wait_file`); the adapter in `test_cli_abandon.py:40-64` duplicates the conftest `process_run_seam` fixture; the uncaptured `git tag` fakes (`test_config_version_residual_contracts.py:202`, `test_residual_config_transaction_version_contracts.py:159`) return `stdout=""` where a real call has `stdout=None`; KI-189's index row says `FIXED IN THIS BRANCH` but only the routing part is fixed (the `_git` folding remains); a watchdog failure in quiet mode raises before the error-line excerpt and tail are printed.
8. **Stale `0.3.0` cli-extended floor prose** (the code and test pins moved to 0.8.0 in P-core-06): `docs/SPEC.md:1293`, `tools/run_release_gate.py:294` (docstring), `docs/UPGRADING-6.0.md:78,118`, `docs/cli-review-findings.toml:6,96`, and outside cmru `tester-unified/README.md:196`, `tester-unified/gen-requirements.py:60`.
10. **A project's `cmru.toml` may only use keys known to the DEPLOYED cmru.** P-core-06 put a `[runner]` table into `cmru/cmru.toml`; the installed cmru 7.4.0 then refused every command with `[ERROR] cmru.toml: unknown keys ['runner']`, blocking the fleetd 0.1.0 release (the hazard recorded in `docs/DESIGN-DECLARED-PREFLIGHT.md:10-11`: an older installed engine parses the same `cmru.toml` during a self-release). Fixed forward by deleting the table (1800 is the code default, `DESIGN-RUNNER-PROCIO-ADOPTION.md:22`); the table may return only after a cmru release that knows `[runner]` has been deployed everywhere. Wanted: a test or release-gate check that every in-repo `cmru.toml` parses under the previous release's schema (or a documented "new keys only after deploy" rule in `docs/SPEC.md`).
9. **Size note:** P-core-06 added +1425 lines against the brief's +1400 stop; the controller accepted it at merge. No code change.

**Close when:** items 1 and 2 are fixed with tests; items 3-8 are done or dispositioned here; the `0.3.0` grep over `cmru/` and `tester-unified/` finds only intentional history.

## KI-206 - the `release-gate` lane needs GitHub auth: local or release-only

**Status:** BY DESIGN (filed 2026-11-24); severity: low. The `release-gate` lane (`run-gate release-gate`, also the release transaction's gate step in `cmru.toml`) queries the GitHub origin, which needs `gh` auth. The test hosts (v1001, r1002) carry no GitHub credentials by design. So `remote-gate.sh <host> cmru release-gate <sha>` always fails there: rgw-release-gate-20261124T151645-v1001 failed with exit 2 on KI-141's head, whose r0-r1 passed. That FAIL says nothing about the code.

**Rule.** The `release-gate` verdict for a cmru change comes from the devcontainer: from `cmru release`'s own transaction, or from a local `run-gate release-gate`. Remote gates for cmru are `r0-r1` and the R2 lanes. No credentials go onto test hosts for this.

**Close when:** never as a code fix. Close it if a later change gives the lane an offline mode.

## KI-207 - stale "first release" / "asynchronous R2" comments after KI-141 parts 6+7

**Status:** OPEN (filed 2026-11-24); severity: low. Source: the Opus review of KI-141 parts 6+7, item 5 (merged as q253, 0f9489ac5). Parts 6+7 retired the first-release lanes and fixed `follow_up_lane` to `assay-first-release-r2`, but three comments still describe the old model:
1. `cmru.toml:47-48` says the full gate lane "remains available for the asynchronous R2 run".
2. `run-gate.toml:55-58` is the comment above `[lanes.assay-first-release-r2]`. It says "for the first release" and "changed-source baseline cannot exist until after the first release".
3. `assay.toml:199-200` is the comment above `[lanes.cmru-first-release-r2]`. It says "Run after the first stable CMRU tag has been published".

The lanes under items 2 and 3 must stay byte-identical, because the whole-source backfill (PLAN-assay P-assay-08) runs at one fixed commit. Before editing either comment, check whether the assay judge identity or a run-gate lane digest hashes the config file's bytes; if it does, the edit waits for the next intended lane change (P-assay-18).

**Close when:** the three comments describe the whole-source R2 lane as it is now, with the judge identity unchanged.

## KI-208 - `cmru handler bundle-build` writes no Seam-3 per-distribution manifest entries

**Status:** FIXED IN THIS BRANCH (filed 2026-11-24; pending merge + gate + review); severity: medium. Source: the edge controller's P-edge-08 review r1, M1 and S1 (`.controller-state/edge/reports/P-edge-08-review-r1.md`). Related: KI-196 (the installer wheel set baked into `get.py`).

- **Gap.** `cmru handler bundle-build` (7.4.0 and 7.5.0) writes only the generic manifest. It writes no Seam-3 per-distribution `manifest[distribution]` entries for the declared `[[project.installer.wheels]]`. Only tls-edge's deleted `write-bundle-manifest.py` wrote them.
- **Consequence.** A tls-edge 3.2.0 `get.py` update against a bundle built by `bundle-build` fails closed: `manifest.json has no entry for distribution 'cli-extended'`.
- **Edge's workaround (4.0).** `tools/bundle_contract.py`, an installer extension that swaps `get.py` internals (`_install_wheels`, `_verify_wheel_sha256`, `_wheel_listed`) through `globals()` and verifies the wheels from the bundle's `files` list instead (P-edge-08 review S1: it evades the EXTENSION_API contract). The tls-edge docs also describe a one-time 3.x -> 4.0 update with the fresh `get.py`.
- **Fix options.** (a) `bundle-build` writes the per-distribution entries for every declared `[[project.installer.wheels]]`, so old installers can read new bundles and the workaround, S1 and the one-time update path all go away; or (b) an EXTENSION_API wheel-verification hook, so an extension can supply wheel verification without touching template internals.
- **Close when:** a bundle built by `cmru handler bundle-build` is readable by a 3.2.0-era `get.py` (a test installs from such a bundle), or the extension hook exists and tls-edge's `tools/bundle_contract.py` uses it instead of `globals()`.

## KI-209 - the mutation fixture omitted `libraries/test-policy`, so the R2 known-good control failed before any mutant was judged

**Status:** FIXED IN THIS BRANCH (filed 2026-11-25); severity: high (it blocks the whole R2 lane). Source: remote run `rgw-r2-20261125T202614-r1002`, lane `r2`, base `cmru-v7.4.0`.

- **Symptom.** The campaign's known-good mutation control exited 4 before a single mutant was judged:
  `ImportError while loading conftest .../fixture/cmru/tests/conftest.py` ->
  `RuntimeError: cannot locate libraries/test-policy/src from cmru tests`.
- **Cause.** `cmru/tests/conftest.py` derives the estate test-policy source tree (`_policy_source()`) and puts it on `sys.path` before importing `estate_test_policy`; its docstring already says this must also work "including tests run from a copy". The disposable fixture, however, carried only `SHARED_LIBRARIES = (libraries/worktree,)`, so the copied suite had no `libraries/test-policy/src` to locate. `cmru/tools/project_fixture.py:33` now carries `Path("libraries/test-policy/src")` beside `libraries/worktree` — the library's IMPORT tree, which is the only part conftest reads.
- **Why only `src` (L3 review).** `_policy_source()` needs the `estate_test_policy` package (five modules) under `libraries/test-policy/src`, and nothing else from that library. A whole-project pathspec would also put the library's released outputs (`artifacts/`, `evidence/`, `logs/`, all ignored) inside `_campaign_tree_status`'s pathspecs, whose generated-path excuse covers caches only (`mutation_campaign._is_generated_ignored_path`: egg-info, `__pycache__/*.pyc`, `.pytest_cache`, `.hypothesis`, coverage files) — the excuse list is deliberately not widened. A checkout where test-policy was ever released (the estate does release it: `libraries/test-policy/artifacts/test-policy-v0.1.0/dist`, `evidence/`, `logs/`) would then refuse a tree that is committed and clean, the same "control dies before a mutant" class as KI-209. Oracle: `cmru/tools/test_mutation_campaign.py::test_campaign_status_ignores_a_shared_library_released_artifact_tree` builds a real repository with that released tree and asserts the status is empty, then that a changed tracked source under `src` is still reported.
- **Fingerprint half of the fix.** Every consumer iterates that one constant, so the copy, the required-tracked check, `mutation_campaign._campaign_tree_status` (`cmru/tools/mutation_campaign.py:356,360`) and `_test_manifest` (`:758`) all now fingerprint the policy import tree too. A changed policy source therefore invalidates resume evidence instead of silently reusing kills from a different fixture.
- **Oracle (behaviour, not the constant).** `cmru/tests/test_project_fixture.py::test_the_copied_suite_locates_the_estate_test_policy_it_imports` copies the real `cmru/tests/conftest.py` into the fixture estate, execs its module from a `cwd` OUTSIDE the copy, asserts the locator resolved the copied `libraries/test-policy/src`, and imports `estate_test_policy` to prove the module file lies under the copy. Negative control measured: with `Path("libraries/test-policy/src")` removed from the constant, the test fails with the production error verbatim.
- **Guard widened (M3 review).** The fixture-closure scan (`test_project_fixture._scanned_modules`) now also parses `tests/conftest.py` and the `tests/_*.py` helpers, which is where this read lived and why the old guard stayed green. `tests/_repo_root_scan.py` treats a `for ... in (*path.parents, ...)` ancestor walk as an unknown root, so conftest's read is reported as `<non-literal>/libraries/test-policy/src` and declared in `NONLITERAL_READS` as carried. Negative control measured: injecting an undeclared read of `libraries/test-policy/docs/FORMATS.md` into `cmru/tests/conftest.py::_policy_source()` makes the fixture-closure test fail; that path is outside carried `libraries/test-policy/src`.
- **`cmru/tests/conftest.py` is unchanged**, by design: the fixture carries the tree rather than making the locator tolerate its absence (`_policy_source` refuses rather than inventing a path).
- **Note.** `cmru/tools/test_mutation_campaign.py:73` now stages `git add cmru libraries ...` so the synthetic library tree includes the new constant member; without it the fixture copy correctly refuses ("required shared CMRU library has no tracked files").
- **Close when:** (done) a fixture copy contains `libraries/test-policy/src/estate_test_policy/plugin.py` and the copied conftest's locator succeeds from the copied suite.

## KI-210 - the upload-coordinate refusal test needed the network to reach its assertion

**Status:** FIXED IN THIS BRANCH (filed 2026-11-25); severity: medium (it is a test defect that would fail on any network-less gate host). Source: the cmru r2 PR that repaired KI-209.

- **Cause.** `cmru/tests/test_release_final_contracts.py::test_release_publish_rejects_response_without_upload_coordinate` replaced only `get_release_by_tag`, so `publish`'s real `update_release` PATCH went out through `cmru.release.urlopen` to `api.github.com`. On a gate host without network the test failed with `urllib.error.URLError: <urlopen error [Errno -3] Temporary failure in name resolution>` and never reached its assertion about the missing upload coordinate.
- **Fix.** The test now stubs the transport boundary (`cmru.release.urlopen`) and keeps the real `_request`, so the request is built (method, headers, URL) and asserted while nothing leaves the process; it also asserts every URL is on `release.API_BASE`.
- **Negative control measured.** Remove the `urlopen` stub line and the test fails with the transport error above on a network-less host.
- **Close when:** (done) the refusal test passes with no network access.

## KI-212 - P-core-12 follow-up: the fixture still lists a `nyxloom` collection input for a test module that moved out of cmru

**Status:** OPEN (filed 2026-11-25); severity: low. Source: the P-core-12 review's stale-input sweep, re-verified here rather than trusted.

- **True claim.** The comment beside `SUITE_COLLECTION_INPUTS` in `cmru/tools/project_fixture.py` associates `nyxloom/pyproject.toml` and `nyxloom/src` with `test_tester_unified_image`'s `_nyxloom_wheel_inputs()` parametrization, and `SUITE_COLLECTION_INPUTS` still contains both entries. That test now lives at `tester-unified/tests/test_tester_unified_image.py::_nyxloom_wheel_inputs`, and cmru no longer collects it (KI-194 moved the image suite). The fixture therefore copies and fingerprints inputs no collected cmru test reads.
- **False claim, dropped.** The same report said the `HEAVY_LAST_FILES` comment in `cmru/tests/conftest.py` is stale. It is not: `cmru/tests/test_r2_heavy_last_order.py::test_heavy_last_files_all_exist` verifies those entries. No work is owed for that part.
- **Why it is not folded into KI-209.** Dropping the two pathspecs changes which tracked files the fixture copies and fingerprints, so it needs its own negative control. `cmru/tests/test_project_fixture.py` stages the nyxloom support files through `SUPPORT_FILES` and checks the fixture's copied and excluded paths.
- **Wanted.** Either delete the two `SUITE_COLLECTION_INPUTS` entries plus their comment lines (and move the corresponding `SUPPORT_FILES`, fixture-estate and manifest assertions in `cmru/tests/test_project_fixture.py`), or restate the comment as "carried for the estate's other consumers" if a real reader is found. Verify with the fixture closure scan, not by inspection alone.
- **Close when:** every `SUITE_COLLECTION_INPUTS` entry has a named in-fixture reader that the closure scan confirms, or no `nyxloom` entry remains.

## KI-211 - the R2 base check refused a merge HEAD: Assay's effective base was the first parent, not the selected release tag

**Status:** FIXED IN THIS BRANCH (filed 2026-11-25, then REPLACED by the operator's addendum of the same day: *"keep only if there is a sound reason; otherwise it should accept it"*). Source: remote run `rgw-r2-20261125T202359-r1002`, lane `r2`, base `cmru-v7.4.0`, HEAD `95aa79347c6a` (a merge of `origin/main`).

- **What happened.** The lane failed before any mutant was judged:
  `check-assay-baseline: Assay's effective base is '1acc46a42f...' (first-parent), not selected published release tag 'cmru-v7.4.0' at '9fce24124685...'; source paths differ, so the R1 and mutation ranges would differ`.
  The workaround used at the time was a synthetic non-merge commit with the same tree.
- **Where it came from.** `assay/src/assay/git.py:832-867` `resolve_base` answers *any* merge HEAD with its FIRST PARENT unless the caller passes `delegated=True`. Inside Assay that flag is set for a lane declaring `judge.base_source` (`assay/src/assay/runner.py:4773,4809`), but cmru does not go through a lane: its own Assay lanes are all `whole_target` and declare no base (the loader refuses `judge.base_source` under `whole_target`). The real mechanism at cmru's side is the two R2 tools' own keyword argument, so each tool must pass `delegated=True` itself. Before the fix neither did: `cmru/tools/check_assay_baseline.py` called it undeligated, so on a merge HEAD it computed an effective base that was by construction never the selected tag whenever the first parent had moved past it, and then refused. `cmru/tools/mutation_campaign.py` called it undeligated too (`:1094`), so even a checker that passed would have had the campaign judge only the merge's own payload.
- **Was the refusal sound?** No, for this lane. Its only purpose is to make sure the campaign mutates the range against the SELECTED release tag. A merge HEAD does not make that range unknowable — the tag is already proven to be in HEAD's ancestry a few lines above (`check_assay_baseline.py:429-449`), so `merge-base(tag, HEAD)` IS the tag. The old "first parent must not differ" rule therefore refused an ordinary, legitimate state (`HEAD` = a clean `--no-ff` merge of a release tag into a branch that has since moved), which is anti-pattern 4 in the repo's own doctrine (a superset refusal). Keeping it would have meant no R2 run is ever possible on a merge HEAD.
- **Fix (both halves, because fixing only one would judge the wrong diff).** The lane's base is the caller's comparison, which is exactly Assay's delegated case (B552, assay 12.3.0), and cmru's tools say so themselves because no cmru lane declares a base:
  - `cmru/tools/check_assay_baseline.py:493-497` resolves `delegated=True` and reports the mode the same way. The refusal now fires when the effective base is not the selected tag commit at all (that is now a real inconsistency, not the ordinary merge shape), naming the resolved commit, the mode and the tag.
  - `cmru/tools/mutation_campaign.py:1041-1054` `_judged_base()` resolves `delegated=True`, so the diff it passes to Assay's mutation discovery is `tag..HEAD` — every changed source, including what a merged-in parent brought in.
- **Which base is judged, shown by test.**
  - `cmru/tests/test_assay_baseline_gate.py::test_assay_baseline_checker_accepts_a_merge_head_and_judges_the_selected_tag` builds a merge HEAD whose first parent carries source changes after the tag, asserts `resolve_base(tag)` is the first parent and `resolve_base(tag, delegated=True)` is the tag, asserts both resolution-mode values, and that the checker accepts it and prints the tag.
  - `cmru/tools/test_mutation_campaign.py::test_campaign_judges_a_merge_head_against_the_selected_tag_not_the_first_parent` asserts `_judged_base()` returns the tag, that the judged diff contains BOTH parents' source files, and that the first-parent diff contains only one of them — so an undeligated resolution is measurably narrower.
  - `cmru/tests/test_assay_baseline_gate.py::test_assay_baseline_checker_refuses_an_effective_base_that_is_not_the_selected_tag` pins the delegated flag on both calls and the remaining refusal.
  - Negative control measured: with `delegated=True` removed from either file, its test fails (checker: `(first-parent) ... source paths differ`; campaign: `_judged_base` returns the first parent).
- **Named limit.** This relies on Assay's B552 (assay >= 12.3.0, released): `resolve_base(..., delegated=True)` and `base_resolution_mode(..., delegated=True)`. An Assay that predates B552 does not ignore the flag — `resolve_base` has no `delegated` parameter, so the call raises `TypeError: resolve_base() got an unexpected keyword argument 'delegated'`, which `check_assay_baseline.py` does not catch (it catches `assay.AssayError` only), so the lane dies with a traceback instead of the documented refusal. It fails closed either way; the cost is that the failure shape an operator sees is not the documented one. cmru installs Assay from the selected worktree's own `assay/` source in every mutation path (`run-gate.toml` lanes), so this is a same-repo boundary, not a version pin.
- **Close when:** (done) a merge HEAD with a moved first parent is accepted and the judged range is `selected-tag..HEAD`.

## KI-213 - the R2 lane's 7-hour wall budget can end a progressing campaign

**Status:** OPEN IN PART (filed 2026-11-26; wall budget removed the same day); severity: medium.

- **Observed.** `[lanes.r2].budget` in `cmru/run-gate.toml` was `7h`. The stopped run `rgw-r2-20261126T082842-r1002` hit that hard budget after 30 of 101 candidates (28 killed, two survived). An earlier 2026-11-26 stream at `.worktrees/core-cmru-r2fix/cmru/.assay/progress-mutation-cmru.jsonl` declares 101 candidates and records 17 judged by campaign elapsed time 7,601 seconds. The stream is not in repository evidence: `.assay/` is gitignored and the sibling worktree has been removed. Its ignored files, including this stream, are archived on the controller host at `.worktrees/_archive/cleanup-20261126/core-cmru-r2fix-ignored.tar.gz` (also gitignored). Candidate `elapsed_seconds` ranged from 533 to 806 seconds for the candidates that reached the full-suite portion; the three survivors took 776 to 806 seconds. The first candidate completed at 773 seconds of campaign time after taking 14 seconds itself, so about 759 seconds had already elapsed. At the observed average of 17 candidates per 7,601 seconds, 101 candidates project to about 12.5 hours; the 7h wall bound risks truncating an advancing campaign. The stream does not identify a host or core count. This is separate from KI-134's completed-subset verdict and KI-152's replay of unfinished outcomes.
- **Resolution (partial).** Neither the known-good control nor any candidate has an elapsed-time limit. `mutation_campaign._run` polls child output with `os.fstat` at most every 30 seconds and emits a still-running line only after output size grows; children run with `PYTHONUNBUFFERED=1`. A silent control has a 600-second active window. Candidate windows are `min(600, max(420, 2 * control_longest_output_gap_upper_bound))` seconds, with the measured upper bound including the 30-second sampling resolution. The 420-second floor is the longest silent subprocess timeout the tracked suite declares, 300 seconds (`cmru/tests/test_release_end_to_end_real_git.py:212`, held by a test), plus a 120-second margin; a control gap bound above 480 seconds leaves no margin under the cap and makes the run INCONCLUSIVE (exit 2, no candidate judged, existing evidence untouched). A resumed kill keeps the policy-derived window it was judged under. The 2026-11-26 campaign logs (run `rgw-r2-20261126T195900-v1001` and its sibling shard) reported control wall times of 1684 and 1794 seconds and candidates up to 1855 seconds, but did not record output gaps. Under memory PSI `full avg10 > 5`, silence credit follows the Run-Gate RG-320 pattern and is capped by the lesser of 1800 seconds or the remaining allowance under the 780-second effective silence bound. The largest effective idle bound is 780 seconds; polling plus process cleanup adds at most 40 seconds, below R2's 900-second `stall_timeout`. A control ended for silence writes `status: inconclusive`, `baseline_exit_code: 124`, and `baseline_termination: no-output`, with no candidate results; the tool exits 2 and Run-Gate maps it to `ERROR`. A candidate ended for silence has its own `outcome: timeout` bucket and makes its shard and any merge fail; it is never counted as killed or survived. A child that continues printing is unbounded by the tool. The `r2` lane has no total wall budget; `[lanes.mutation]` retains its separate 7-hour budget. Run-Gate's general admission/progress bound and per-test control timing remain separate open work.
- **Sharding and resume.** `--shard K/N` partitions the ordered Assay candidate list round-robin and records the full manifest, assigned indexes, HEAD, base, and explicit `scope: shard` / `status: partial` evidence. Resume requires the same shard identity and reuses only that shard's completed kills. `--merge-shards N` accepts exactly one complete file for each shard, validates shared HEAD, base, manifest and campaign identity, and writes whole-campaign evidence only after every candidate is covered.
- **Evidence transport.** `scripts/netcup/runner/remote-gate.py`'s generic artifact filename filter admits `*progress*.jsonl` but not `mutation-cmru.json`. Remote runs use `--collect-store cmru/.assay`, and a resumed run restores that store with `--seed-store`. A cancelled remote run stops before collection.
- **Remaining.** The known-good control does not record per-test duration, only its largest observed output-gap upper bound. A Run-Gate bound for `kind = "command"` lanes that follows real progress while keeping an admission figure does not exist and has no RG item yet.
- **Close when:** the known-good evidence reports per-test timing, and the Run-Gate item is filed and either delivered or declined.

## KI-214 - the R2 campaign test docstring cited a library ignore file that did not exist

**Status:** FIXED IN THIS BRANCH (filed 2026-11-26, cmrur2-review-r2 L4); severity: low.

- **Observed.** The docstring of `cmru/tools/test_mutation_campaign.py::test_campaign_status_ignores_a_shared_library_released_artifact_tree` attributed `artifacts/`, `evidence/` and `logs/` to a nonexistent `libraries/test-policy/.gitignore`. The patterns are in the repository root `.gitignore`.
- **Fix.** The docstring now names the repository root `.gitignore` and its `**/artifacts/`, `**/evidence/` and `**/logs/` patterns.
- **Close when:** (done) the test docstring attributes the ignore patterns to the root `.gitignore`.

## KI-215 - a text matcher cannot determine whether a docs claim about Assay lanes is true

**Status:** CLOSED BY DESIGN (filed 2026-11-26, cmrur2-review-r2 L6); severity: low.

- **Observed.** A text pattern cannot determine whether a sentence about `judge.base_source = "request"` asserts a false CMRU lane configuration, gives a general Assay explanation, or states the true negative. Such prose claims are checked by review.
- **Pinned structurally.** `cmru/tests/test_docs_config_examples.py::test_assay_and_release_gate_split_rigor_without_empty_release_mutation` reads `cmru/assay.toml` and pins the three declared CMRU lanes: none has `judge.base_source`, and each declares `mode = "whole_target"`. It also pins that no lane declares `judge.base`. The sibling test `test_cmru_assay_lane_contract_rejects_an_injected_base_source` adds `judge.base_source` to the parsed configuration only and confirms that this violates the structural contract.
- **Close when:** (closed by design) prose claims remain subject to review, and the structural check pins the declared lane modes and absence of `judge.base_source`.

## KI-216 - no campaign-level test drives a candidate that goes silent

**Status:** OPEN (filed 2026-11-27, cmru-r2lane review r2 L2); severity: low.

- **Observed.** The idle-candidate branch of `mutation_campaign._run_campaign` is covered only by the `_candidate_result` unit test and by synthetic merge documents. No test lets the candidate `_run` raise `NoOutputGrowthExpired` and then asserts the recorded `timeout`, `shard_outcome: failed` and the non-zero exit.
- **Close when:** such a campaign-level test exists.

## KI-217 - the r2 lane argument guard's shell glue is not executed by a test

**Status:** OPEN (filed 2026-11-27, cmru-r2lane review r2 L3); severity: low.

- **Observed.** Tests call `validate_r2_lane_args` and check the order of strings in `[lanes.r2].argv`; nothing runs the `if ! python - "$@" <<'PY'` block that turns a refusal into exit 2.
- **Close when:** a test executes the lane's guard block with refused and accepted argument lists.

## KI-218 - shard merge accepts any head and deletes the named output before refusing

**Status:** OPEN (filed 2026-11-27, cmru-r2lane review r2 L7); severity: low.

- **Observed.** A merge of three matching shards of an old HEAD passes (success now prints head and base, nothing checks them against an expectation). `--merge-output` removes an existing file at that path even when the merge is then refused, so a typo naming a live `mutation-cmru.json` deletes that resume record.
- **Close when:** the merge can be told which head it expects, and it refuses to replace a campaign resume record.

## KI-219 - an inconclusive silent control discards resumed kills

**Status:** OPEN (filed 2026-11-27, controller fix-forward); severity: low.

- **Observed.** When the known-good control is stopped for silence during `--resume`, the tool writes inconclusive evidence with empty results over the file it resumed from, so the earlier kills must be judged again. It fails closed. The control-gap-too-wide path writes no evidence and does not have this effect.
- **Close when:** a silent control leaves an existing resumable file in place and a test shows the kills survive a retry.

## KI-220 - captured-probe timeout test expected synchronous descendant reaping

**Status:** CLOSED BY DESIGN (2026-11-27, controller ruling); severity: low.

- **Evidence.** The known-good control `rgw-r2-20261127T011500-v1001` failed
  `test_captured_probe_timeout_reaps_its_lingering_grandchild` (1 of 5024). The
  test required immediate disappearance of every group member after
  `run_capture` returned. `reap_process_group` sends SIGTERM, then SIGKILL to
  the child's whole group after the grace period if needed, and reaps its
  leader. Before the final SIGKILL it returns early only once the leader has
  exited and the group is empty; after that SIGKILL it waits for the leader
  only, while other members exit and their parent reaps them asynchronously.
- **Resolution.** The test uses bounded polling until the shell and holder are
  gone and `os.killpg(shell, 0)` raises `ProcessLookupError`, and still asserts
  both facts. It therefore fails if the group is never killed. In this harness
  pytest is a child subreaper, so the orphaned holder's "parent" is pytest: the
  poll reaps that one pid without blocking, and asserts before polling that the
  leader is already reaped. The SPEC states this contract; CMRU and
  `libraries/cli-extended` product code are unchanged.

## KI-221 - the cmru r2 lane has no `--only` selector (it accepts `--shard K/N` only)

**Status:** OPEN; severity: low.

## KI-222 - `cmru/src/cmru/process_run.py` docstring says a timeout "reaps the child's process group"

**Status:** OPEN; severity: low. It overstates the KI-220 contract (the group is signalled, the leader reaped);
`cli_extended.procio` has the same wording.

## KI-223 - two transaction.py text-mode flips are equivalent for decoded Git output

**Status:** CLOSED BY EQUIVALENCE; severity: low.

- **Evidence.** In `assert_build_source_publishable` and
  `_valid_local_branch_name`, product code reads only `CompletedProcess.returncode`.
  The `text=True` flips `079230d990d2` and `6c33be21bf85` only change the type of
  unused `stdout`/`stderr` when the command succeeds and both streams decode
  successfully. This equivalence is limited to that case: no test or proof
  establishes behavior for undecodable Git output, where text decoding could
  raise before the return code is read.
- **Resolution.** The fake keyword-dictionary witness was removed. A real
  repository behavior test sets `GIT_TRACE=1` only around the local-ref product
  call and requires empty caller streams; Git's trace makes capture removal
  observable, so `4c87eca3075d` is behaviorally killed. The all-30 probe
  confirmed 28 killed mutations and the two text-mode equivalents above.

## KI-229 - the age window is project-wide only, so a project cannot keep its own published image current

**Status:** FIXED IN THIS BRANCH (filed 2026-12-04; **operator decision made**). Severity: should-fix.
Operator ruling: "own tools/releases are supposed to be the latest. the 14 day window only shall apply to external tools by default."

Implemented per the decision: `version_config.py` accepts a target-level `age_window_days` as an
integer `>= 0` (booleans and negatives refused) while `[versions].age_window_days` stays
`> 0`; `_target_age_window` resolves the target's own value else the inherited one and
`_resolve_all_targets` passes the effective window per target; `0` skips the cutoff comparison
in the SemVer, rolling and override paths; `_ResumeStore.fingerprint` includes the effective
window; the resolve report's `AGE WINDOW` column and `check --json` show the applied window.
Commits `4ac345491` (code), `7b0111124`/`80708bc27`/`4c77247b3` (tests, red first), `98e3ad839`
(docs); cmru lane `r0-r1` PASS bound to `4c77247b3`. The project-level `0` decision is recorded
in SPEC S2.7: refused.

**Problem.** `age_window_days` is a project-level value (`version_config.py:246-252`,
`versions.py:1296-1300`) applied to every target of that project (`_resolve_all_targets`,
`versions.py:2254` and `:2267`). A project that mixes external and own targets therefore cannot
express the operator's rule. Reproduced 2026-12-04 in `nyxloom/cmru.toml`: `oci.node-agent`
(external, `docker.io/library/node`) is 11 days too young, and `oci.mdt-base`
(`ghcr.io/volkb79-2/mdt-cockpit-devcontainer:trixie-py3.14-php8.5-latest` — our OWN published
image) is 4 days too young. Raising `nyxloom`'s window would exempt the external node target too;
keeping 14 leaves a fresh own-image release refused for its first weeks, which is backwards: a
self-published image is *supposed* to be adopted at its release.

**Decision (2026-12-04).** Add a per-target `age_window_days`, with **`0` meaning "no minimum
age — record the digest only"**. Resolution order: the target's own value, else the project's,
else the root default (14). `0` must be legal for a target and must not weaken a project or root
setting for any other target. `oci.mdt-base` then declares `age_window_days = 0`; every other
target keeps the estate default. The rule is reviewable in the config, which is the control the
DESIGN-GUIDE already names.

**Accept.** (a) Grammar: `version_config.py` `_keys` for a target gains `age_window_days`; a target
value must be an integer >= 0 (a project value stays >= 1, or also accepts 0 — state which).
(b) `_resolve_target` takes an effective window rather than always the project's, and a `0`
window skips the cutoff comparison entirely (rolling, semver and override paths alike).
(c) The `_ResumeStore` fingerprint (`versions.py:743-745`) includes the target's effective
window, so an interrupted resolve resumes on the same policy.
(d) Report/`--json` rows show the window actually applied, so a `0` is visible.
(e) Docs: SPEC (the `[versions]` grammar and the cutoff rule), DESIGN-GUIDE (the
external-versus-own distinction with the operator's wording), CONSUMERS (a worked example).
(f) Tests: a project with one default and one `age_window_days = 0` target resolves when one
target is freshly published; the default target in the same project still refuses; `0` on a
project-level key behaves as decided; the fingerprint differs when the target window changes.

**Related:** KI-124(c) (per-tag evidence cache) and KI-123 (the tag cap) are the other two
parts of this resolve.

## KI-230 - an age-window refusal names no way out, and the rolling form refuses the override escape hatch

**Status:** FIXED IN THIS BRANCH (filed 2026-12-04). Severity: should-fix (operator: "error message is only half
understood and it does not give constructive advice how to proceed").

Implemented: `versions.py` has ONE refusal builder, `_too_young_error`, extending the shared
`_age_window_remedies` list. Every age-window refusal states the cutoff, `eligible from <timestamp>
(<n> days remaining)`, then only remedies the tool honours, each with the value to write: a literal
versioned tag (naming the newest age-eligible one when cheaply known), SemVer selection with the
exact template and its measured match count — gated on `_oci_match_cap_status`, so above the tag
ceiling the message states that a SemVer target would be refused and prints the count instead —
the target's own `age_window_days` including `0` with the own-versus-external rule from KI-229, and
the rolling-versus-SemVer override statement. The weak-evidence warning stays the message's tail.
Commits `8ff5ad8fb` (code), `0f95b96e1` (tests, red first: 5 failed / 6455 passed), `98e3ad839`
(docs: SPEC S2.7 required-content list); cmru lane `r0-r1` PASS bound to `8ff5ad8fb` (R0 PASS,
R1 100.0 %, 17824/17824 lines, 7466/7466 branches).

**Problem.** The shipped refusal is:

```
CMRU versions: target 'oci.node-agent' rolling OCI tag '26-slim' is newer than the 14-day age
cutoff (2026-12-01T01:31:39Z > 2026-11-20T02:15:17Z); CMRU versions: warning: nyxloom:oci.node-agent
uses publisher-supplied OCI image-created time because the registry has no Last-Modified timestamp
```

It states the fact and the weak-evidence warning, and nothing about what to do. Worse, the
obvious remedy — an exact `version` + `reason` override with an `expires` date — is hard-refused
for rolling targets (`versions.py:541-542`, "rolling OCI selection does not support exact
overrides"), and the other obvious remedy, `selection = "semver"`, dead-ends on repositories
above the tag cap (KI-123) unless the message checks the cap first. The message cannot be acted
on by the operator who reads it.

**Wanted.** Every age-window refusal states, in the same message: the cutoff date, how many days
remain for the failed candidate ("eligible from <date>"), and the concrete alternatives with the
numbers to write:
- "pin a literal versioned tag (age-eligible now: <newest eligible tag>)";
- "switch to SemVer selection (`tag = \"{version}-slim\"`) — only if the repository lists fewer
  than the tag cap; today it lists <n>, so this fails until KI-123 is fixed";
- "raise `age_window_days` for this target (per-target, KI-229; `0` = no minimum age)" — naming
  the own-versus-external rule;
- "an exact `version` + `reason` override is not supported for rolling selection; it is for
  SemVer selection".
Never print advice the tool would then refuse: compute the tag count or the cap status before
recommending semver.

**Accept.** A test per refusal shape (rolling too young, semver source with no eligible version)
asserts the message contains each applicable remedy and the zero-day value, and asserts the semver
advice is omitted (or qualified) when the repository exceeds the cap. SPEC's age-window refusal
clause gains the required-content list.

## KI-232 - a policy refusal exits 2 (CONFIG_ERROR) and aborts the whole sweep at the first target

**Status:** FIXED IN THIS BRANCH (filed 2026-12-04; the exit-code half is `D-180`, the sweep half
is `D-180`'s multi-blocker line in `nyxloom-trove/decisions.md`). Severity: minor. Two behaviours
observed in one run; both are shipped (`33213d1b8` for the exit code, `03a2ffb40` for the sweep,
witness fixed in `c85cbdbde`; cmru lane `r0-r1` PASS bound to `bb6ae48e7`).

0. **Exit code — DECIDED AND IMPLEMENTED (D-180).** An age-window refusal now exits `4`
   (`REFUSED`) through one exception type (`versions.VersionsRefusedError`, a
   `RefusedBeforeChange`) raised at every age-window refusal site and translated after the
   rate-limit and prerequisite arms in `_run_versions`. Two shapes keep `2` on purpose: no
   candidate satisfies the `constraint` at all, and an aligned target whose sources share no
   version (also reachable when one source's version is merely too young, so the run cannot
   promise that waiting helps). A 429 still exits `5`. SPEC S8, CONSUMERS, the README, the design
   guide and the changelog carry the rule; `tests/test_versions.py` pins exit 4 against exit 2 and
   the rate limit winning. Witnesses:
   `test_age_window_refusal_is_one_refused_error_at_every_refusal_site`,
   `test_a_policy_refusal_exits_four_and_an_unsatisfiable_constraint_still_exits_two`,
   `test_a_rate_limit_still_wins_over_a_policy_refusal`.
   **Remaining for this KI:** nothing; item 2 is the sweep half, shipped with this branch.

1. **Exit code (the observed symptom, now historical).** `cmru versions resolve` for `nyxloom`
   exited **2** (`CONFIG_ERROR`, `exit_codes.py`) although nothing in the declaration is invalid —
   the tag is too young, a policy condition, and `REFUSED = 4` is documented as "refused or
   blocked by policy/verification; nothing changed". See item 0 for the decision and the shipped
   change.
2. **First-failure abort — FIXED (item 2 of D-180).** The sweep used to stop at the first failing
   target and print no report, so the operator learned about one blocker per run. Reproduced
   2026-12-04: with `oci.node-agent` blocking, `oci.mdt-base` (also too young) was invisible until
   a second run. `_resolve_targets` now collects a per-target blocker instead of raising it,
   `_resolve_all_targets` sweeps every selected project (a manifest contradiction is collected too,
   with the project as its owner), and `_report_sweep_failures` raises one report naming every
   blocker in declaration order with that target's own reason. A single blocker is
   re-raised unchanged. A prerequisite or registry failure is never collected: a 429 or an
   unreadable source still stops the sweep with its own code (3/5). A multi-blocker report exits
   `4` only when every blocker is an age-window refusal and `2` as soon as one is a declaration
   problem — the single-target rule taken over the whole report, so `4` keeps meaning "a rerun
   after the window resolves this". Witnesses in `tests/test_versions.py`:
   `test_one_sweep_reports_every_too_young_target_and_writes_nothing`,
   `test_a_sweep_with_a_declaration_blocker_and_a_refusal_exits_two`.

**Close when.** The exit-code classification is decided and implemented (SPEC S8), and one
`resolve` of a project with two too-young targets reports both in a single run with per-target
reasons, writing nothing. **Both hold**; see item 0 and item 2.

## KI-233 - a committed `resolved` record has no staleness signal for consumers

**Status:** FIXED (implemented earlier; the entry was left OPEN and is corrected 2026-12-15
while preparing the 8.2.0 release). Filed 2026-12-04 while auditing base-image pins estate-wide.

**Problem.** A consumer that compares its Dockerfile pin against the committed record compares
`released_at` against the cutoff derived from the record's own `resolved_at` — both historical
values. `tester-base/tests/test_pins.py` (`check_entry(entry, record["resolved_at"], …)`) does
exactly this, so a record from any date passes forever as long as it was correct when written;
the pin never has to move. found while auditing: the record there is from 2026-10-19 and nothing
requires it to be refreshed. mdt-cockpit owns the only staleness check in the estate
(`scripts/stage_tool_artifacts.py`, `RECORD_MAX_AGE_DAYS = 28`) and had to implement it itself
(KI-198 lists five independent implementations of the freshness rule; this is a sixth shape).

**Wanted.** Either `cmru versions check` gains a record-age verdict (a record older than N days —
the estate's 28 = 2 × the window — is reported as stale with the resolve command), or the docs
and every consumer state that a pin check must compare `resolved_at` against *build time*, not
against itself. Prefer the first: one tool owns the rule instead of per-project script copies.
Reference the same mechanism when the per-target window lands (KI-229): a `age_window_days = 0`
target still needs a record-age signal.

**Close when.** A test drives a record aged past the limit and gets a non-zero `check` (or a
documented stale status in `--json`), and the estate's pin tests either use that verdict or the
docs name it as their contract.

**Verified against the code, 2026-12-15.** Met as the first option: `versions.RECORD_MAX_AGE_DAYS`
is `2 * DEFAULT_AGE_WINDOW_DAYS`; `preview` halves report `stale_record` and `refresh_record`; a
record aged `RECORD_MAX_AGE_DAYS + 1` drives exit 4 with a `STALE` line and the exact resolve command
(`tests/test_versions.py`, `_stale_record_estate`). Staleness deliberately does not move the
published `status` spelling, which the same test pins.

## KI-234 - a Docker Hub 429 can be reported with no window detail (`x-ratelimit-*` is not read)

**Status:** FIXED in this wave (2026-12-05). `src/cmru/version_registry.py::_rate_limited()` now reads either spelling, prefers `x-ratelimit-*`, and derives the message and `window` from the selected value. Tests: `tests/test_versions_rate_limit.py::test_rate_limited_error_reads_hub_and_retry_after_headers` (unprefixed positive control), `::test_rate_limited_error_reads_x_header_only`, and `::test_rate_limited_error_prefers_x_spelling_when_both_exist`.

**Problem.** `cmru/src/cmru/version_registry.py` `_rate_limited()` builds its operator-facing
message and its `window` attribute from the **unprefixed** headers only (`ratelimit-limit`,
`ratelimit-remaining`, `Retry-After`). Docker Hub sends **both** spellings
(`ratelimit-remaining: 0;w=3600` *and* `x-ratelimit-remaining: 0;w=3600`, measured 2026-12-05 from
`docker-ratelimit-source: 152.53.179.117`). When only the `x-` spelling is present — or the
unprefixed one is absent from the 429 response — `window` is `None` and the parenthetical detail is
dropped, so the whole operator-facing message degrades to:

    registry rate limit (HTTP 429) for https://...

Measured on the real path: `cmru versions resolve nyxloom` exited 5 at `oci.ntfy` during
`p3-base-pins-20261205T0730` and the run log contains exactly `rate limit (HTTP 429)` with no
`ratelimit-*` detail (the same log contains the `ratelimit-limit` string only from unrelated
config text, not from the exception). The operator therefore cannot tell how long to wait, and
had to reason about it from the outside — which is the exact question this message exists to answer.

At filing, `x-ratelimit-*` was not read anywhere in cmru, and the existing
`tests/test_versions_rate_limit.py::test_rate_limited_error_reads_hub_and_retry_after_headers`
covered only the unprefixed spelling, so the gap was locked in by the positive control that
should have caught it.

**Done.** Both spellings are read per header; the `x-` spelling wins if both occur. The `window`
and message parenthetical use the chosen value, and the original unprefixed-header witness remains
unchanged as the positive control.

**Closed by this change.** A 429 carrying only the `x-` spelling produces a message that names the
window and sets `exception.window`; the only-`x-` case and precedence case are covered by the tests
listed in the status line above.

## KI-235 - a SemVer OCI target cannot record a digest, so a pinned base has no enforced record

**Status:** OPEN (filed 2026-12-05, found by the P3 estate-base-pins series review).

**Problem.** `versions.py` writes a per-source `digest` into the committed record only when
the candidate carries one:

```python
**({"digest": candidate.digest} if candidate.digest else {}),
```

`Candidate.digest` is set in exactly ONE place, `oci_rolling_candidate()`. The function
`oci_candidates()`, which serves every `selection = "semver"` target, contains no `digest`
at all — verified 2026-12-05 by reading `version_registry.py` (`grep -n digest` inside the
function body returns nothing). The semver scan fetches each candidate tag's manifest via
`tag_timestamp()` (which calls `tag_evidence()`), and `tag_evidence()` DOES return a
`docker-content-digest`; the value is simply discarded.

**Consequence.** Every semver OCI target in the estate has `digest: null` in
`versions/oci-images*.json`: `nyxloom` (`oci.node-agent`, `oci.ntfy`, `oci.pwmcp`,
`oci.python-wheelbuild`), `pwmcp` (`oci.playwright`), `cgprofile` (`oci.python.314`),
`vm-lab` (`oci.debian.trixie`). A Dockerfile can therefore hold a hand-typed digest that no
CMRU record certifies, and no test can compare the two — which is exactly what the estate
base-pin doctrine asks for. The P3 series pinned the Dockerfiles by resolving digests by
hand (`crane digest`) and recording the constant in a comment, because there was no record
to point at.

**Wanted.** A semver OCI candidate carries the digest of the manifest it was resolved from,
so the record can pin it. The value is already fetched; the change is to keep it. Then a
drift test can assert "Dockerfile digest == record digest" for a semver target the same way
it already does for a rolling one (see `nyxloom/nyxloomd/Dockerfile` + `oci.mdt-base`, the
one existing digested pair).

**Open questions for the operator.** (a) Should `digest` appear for semver targets always,
or only when the target opts in (a digest is per-tag and moves if a publisher re-tags, so a
recorded digest could go stale in a way a version does not)? (b) The repo deliberately
decided to keep `NODE_DIGEST` absent in `nyxloom/infra/agent-cli/images.env:16-18`
("would drift"), so implementing this must reconcile with that decision, not silently
reverse it.

**Close when.** A semver OCI target's record carries the manifest digest it was resolved
from, and at least one project's drift test compares a Dockerfile digest against it.

## KI-236 - `versions resolve --target` shrinks `constraints/constraints.txt` (the PyPI twin of the OCI record drop)

**Status:** FIXED in this wave (2026-12-05). `_compile_python_constraints()` refuses a narrowed resolve when it would regenerate the project's shared constraints from a strict subset of the applicable PyPI targets. It refuses before `uv pip compile` or the file transaction, and names the omitted IDs. Test: `tests/test_versions.py::test_narrow_python_constraints_refuse_unselected_pypi_targets`.

**Problem.** `_native_output_files` now merges prior OCI record entries for unselected targets
(`33a436b04`), so `versions/oci-images.json` no longer loses targets. `_compile_python_constraints`
(`versions.py:1750`) was NOT given the same treatment: its `selected` map is built from
`native_results_by_project[name].get("pypi", {})`, which after `--target` holds only the selected
pypi targets. So `cmru versions resolve <project> --target pypi.one` rewrites
`constraints/constraints.txt` through `uv pip compile` with only `pypi.one` pinned — every other
pypi target's pin disappears from the file.

**Consequence.** The OCI half of the same bug is caught by every project's drift test
(`record["targets"][id]` -> KeyError). The `constraints.txt` half has NO such witness: a project
whose Dockerfile or CI installs from `constraints.txt` would silently lose pins and resolve
whatever the index offers. `mdt-cockpit` is the estate's largest `constraints.txt` consumer and
has no test that counts its lines.

**Chosen.** Refuse a narrowed resolve whose project has PyPI targets outside the selection. This
is safer than rebuilding the constraints input from retained `resolved` states: `uv pip compile`
is a network + 15-minute operation, and a merge would have to reproduce every retained target's
`--exclude-newer` argument from its stored `age_cutoff`.

**Closed by this change.** A test drives `versions resolve --target` over a two-PyPI-target
project and asserts that the run refuses naming the unselected target before invoking uv or
changing the project config.

## KI-237 - the `check` → `preview` rename breaks two live consumer release gates in other repos

**Status:** OPEN (filed 2026-12-09, found by the U4 consumer survey; dstdns found at 13:36Z after the
first sweep missed it). Blocking for the release that ships the rename.

**Problem.** Two other repos run the OLD verb from their own release gate, as an executing `argv`,
not as prose:

```toml
# /workspaces/netcup-api-filter/cmru.toml:63
{ label = "naf: resolved third-party versions still hold",  argv = ["cmru", "versions", "check", "naf"],    cwd = "." }

# /workspaces/dstdns/cmru.toml:144
{ label = "dstdns: resolved third-party versions still hold", argv = ["cmru", "versions", "check", "dstdns"], cwd = "." }
```

U3 renames `versions check` → `preview` as a hard rename (the old spelling has no surviving route in
`cli-surface.json`), so **both** projects' release gates fail at their second command the moment the
new cmru reaches them. My first sweep grepped only `*/cmru.toml` in vbpub and found netcup; a second
sweep across `/workspaces/{vbpub,dstdns,netcup-api-filter}` found dstdns too. There may be more in
repos outside those three; the survey records only what it measured.

**Third candidate, checked and NOT a defect.** I expected `src/cmru/versions.py` to still tell the
operator to run `versions init` in its "no targets configured" refusal. It does not: U3's rename
commit `084cc9242` already changed it to `adopt` (now at `versions.py:2101`), found via
`git log -S "Run cmru versions adopt"`. Recording the negative result so a later reader does not
re-file it; the rename's sweep DID cover message strings, contrary to my first guess.

**Why cmru cannot fix the first two.** They are different repos with their own controllers and gates.
What cmru CAN do is stop shipping a hard rename with no way for a consumer to learn about it before
its gate breaks — which is the real defect this exposes.

**Options considered.** (a) Keep `check`/`init` as hidden aliases that print a deprecation warning —
rejected as scope creep for a release already carrying a breaking surface change, and it contradicts
the "no surviving route" verification U3 was built on. (b) A `--legacy-check` shim — same objection.
(c) Ship the hard rename, fix the in-repo message, and migrate the two live consumers as part of the
same programme — **chosen**: two files in repos whose owners are already in this programme, and the
honest boundary.

**Done when.** (1) The rename's upgrade note names `dstdns/cmru.toml:144` and
`netcup-api-filter/cmru.toml:63` explicitly. (2) Both `argv`s read `versions preview` before the
release reaches those checkouts. The U4 survey (`docs/SURVEY-consumer-regimes.md`) records both
call sites.


## KI-238 - the release's ahead-of-origin guard refuses for a reason unrelated to the release

**Status:** FIXED (filed and fixed 2026-12-10, from the 8.1.0 release attempt itself).

**What happened.** `cmru release cmru` refused with `Local main is 4 commit(s) ahead of
origin/main`. The four commits were another session's unpushed `agctl` work in the shared
`/workspaces/vbpub` checkout; they touch nothing under `cmru/`. Nothing about them could affect
the release, yet the release could not start. `--ahead-check-ref origin/main` worked around it.

**Why the guard is wrong at that boundary.** Written on 2026-07-28 (`31dbe314b`) in a
single-session world, it treats `refs/heads/main` as "the caller's work". In this estate one
`.git` is shared by dozens of worktrees, so `refs/heads/main` is an object-store-wide ref that any
concurrent session may advance with unrelated work (KI-20 already recorded the same hazard). The
release never reads it either: `create_workspace` fetches `origin/main` and resets the worktree to
it, and `land_on_origin_main` pushes the candidate `HEAD:refs/heads/main`. Ahead commits are
therefore not a safety problem at all — at most they are the caller's own intended-but-unpushed
work being silently omitted, which the already-existing `_uncommitted_release_paths` catches for
work that is not committed.

**Fix.** Ahead is now an advisory report, never a refusal (`transaction.MainDivergence` /
`local_main_divergence_report`):

- The report carries `ahead`, `behind`, `touched` and `error`; it is fail-open, because nothing
  about the comparison can make a release unsafe now that it does not gate one.
- `ahead_paths` runs `git log --name-only origin/main..<ref> -- <project roots>` so the warning
  can name the ahead files when they touch a project being released — the case where the caller
  probably meant to include them — and say `those commits touch no released project` otherwise.
- The building equivalent (`cmru build --from-origin-main`) reports the same way.
- `assert_local_main_not_ahead` is removed; `--ahead-check-ref` and the deprecated `--ref` alias
  are unchanged, since callers may still want the report compared against another ref.

**Not changed.** The project-scoped uncommitted-work refusal (`--allow-uncommitted`) is untouched:
it is the check that actually protects against silently omitted input, and it is scoped to the
released projects' own paths.

**Verified.** `tests/test_release_transaction.py::test_local_main_ahead_does_not_abort_but_names_the_touched_project_paths`,
`tests/test_w2_pkg5_domain_errors.py::test_a_local_main_ahead_of_origin_is_an_advisory_not_a_refusal`,
`tests/test_config_transaction_contracts_final.py::test_transaction_fetch_and_divergence_fail_closed`
(now asserting the report's fail-open error), and the release/build launcher tests that exercise
the warning text.


## KI-239 - the failed-release cleanup rebases an ahead shared checkout

**Status:** CLOSED/FIXED at `da1bbca49d8637caf31561de47c3e312e704564a`
(2026-12-13). Filed from a measured attempt, not from inspection alone; the two
message/log-quality sub-findings below remain OPEN and out of this fix.

**Incident:** A `cmru release` for a non-cmru project failed in `run-tests`.
After the failure, caller-main cleanup reached the current-main rebase at
`cmru/src/cmru/transaction.py:4162`. The measured transcript was:

```
Rebasing (1/168)… (29/168)
fatal: Unable to create '<repo>/.git/index.lock': File exists.
[WARN] Could not sync local main automatically: the rebase failed without an established content
       conflict, and its in-progress state was aborted successfully. …
```

The checkout was the SHARED developer checkout: local `main` was 168 commits
ahead of `origin/main`,
carrying OTHER topics' unpushed merges, with another agent committing
concurrently. The rebase replayed 29 of 168 commits before a concurrent
`git add`'s `index.lock` stopped it. Had no agent been committing at that
second, 168 commits owned by other sessions would have been replayed onto
`origin/main`.

**Root cause:** `_sync_local_main_result` in
`cmru/src/cmru/transaction.py` has two arms that disagree:

| arm | lines | ahead guard? | action |
|---|---|---|---|
| current `main` | `cmru/src/cmru/transaction.py:4137` (dirty/ignored checks), `:4162` rebase | **NO** | `git rebase origin/main` |
| `main` not checked out | `cmru/src/cmru/transaction.py:4272` (refuse when `merge_base != local_main`), `:4279` fast-forward | **YES** | `git branch -f main origin/main` only when it would be a fast-forward |

The guard therefore exists in the non-current arm and is MISSING in the
current arm. The rebase itself is the current arm's action at
`cmru/src/cmru/transaction.py:4162`; the non-current arm refuses non-fast-forward
updates at `:4272` before its fast-forward at `:4279`.

**Why it was not fixed on sight:** The pinned test
`test_sync_local_main_rebases_local_only_commits_instead_of_failing` begins at
`cmru/tests/test_release_transaction.py:2582` and deliberately requires a clean
current-main sync to rewrite a local commit. It asserts that the old hash is
gone (`:2604`), the surviving content remains (`:2599-2600`), and history stays
linear with `len(parents) == 1` (`:2607`). Its docstring rationale is that a
release commits only declared, mechanical generated paths, so local commits
made while it built should replay cleanly rather than refuse (`:2583-2585`).
KI-28 also records "Clean current-main rebases … retain their prior behavior"
(`cmru/KNOWN_ISSUES_TODO_BACKLOG.md:1403-1405`). The rationale is right for one
developer's own WIP and wrong for a shared checkout, and `sync_local_main`
cannot distinguish them; it sees only "clean, on main, ahead". Choosing what
"ahead" means is therefore a product decision for the operator, not a flaw to
fix on sight.

**Candidate resolutions - operator decision required:** The filing
controller recommends (b).

- **(a) refuse whenever ahead** (the peer's request 1). Safest. Requires
  INVERTING test 2582 (assert refusal + ref preservation) and updating SPEC
  S-CLI.5/5a + `docs/RELEASE-TRANSACTIONS.md` "Caller-main cleanup" in the same
  change.
- **(b) fast-forward when behind; refuse when ahead/diverged; leave the ref;
  print the exact remedy.** This is the filing controller's recommendation —
  it is the honest shape and keeps the useful clean case.
- **(c) rebase only when the ahead commits are provably this session's.** No
  reliable ownership signal exists; more machinery than the problem warrants.
- **(d) never touch the ref on the failure path at all.** Narrowest blast
  radius; loses the safe FF.

**Resolution:** The operator selected option (b). The behavior-changing commit
is `3dc5f5d5c`; the code head that closes all new terminal branches is
`da1bbca49`. The current-main arm now compares local `main` with the fetched
`origin/main` after its clean/ignored-path refusals. It refuses when
`ahead > 0`, leaves the ref untouched, and reports the exact counts plus
`git push origin main` / `git rebase origin/main`. It runs
`git merge --ff-only origin/main` only when strictly behind, returns without a
mutation when already up to date, and reports Git's output when the
fast-forward command itself fails. The obsolete rebase conflict classifier and
its tests were removed. Remote `assay-r0-r1` PASS is bound to
`da1bbca49d8637caf31561de47c3e312e704564a` with R0/R1 PASS, R1 100.0%, and
empty `missing_lines` / `missing_branch_lines`.

**Open sub-findings - message/log quality, OUT of the safety fix's scope:**

1. **KI-239a (OPEN).** The `[WARN]` says "the cause is undetermined" when the cause was
   determinable: a held `.git/index.lock`. cmru never creates that lock, so the
   one in the measured attempt was another session's `git add`; the rebase
   stopped by luck. The abort branch should test for the lock and say so.
2. **KI-239b (OPEN).** `--show-run-details` interleaves Dockerfile `RUN` bodies into the release log,
   so a failure tail contains `pip` resolver noise from inside the build. A
   per-step verdict line
   (`prepare PASS, run-tests FAIL (1 failed of 1788), build NOT RUN, push NOT RUN`)
   is the proposed message-quality fix.

**Estate-wide relevance:** Every release from the shared checkout runs the
current-main sync path, and a shared checkout with an ahead object-store-wide
`refs/heads/main` is the normal mode in this estate. KI-238 already made
preflight tolerant of an
ahead shared `main`: one `.git` is shared by dozens of worktrees, and
`refs/heads/main` can be advanced by any concurrent session
(`cmru/KNOWN_ISSUES_TODO_BACKLOG.md:5051-5053`), so ahead is now an advisory
rather than a refusal (`:5060-5064`). KI-239 is the same shared-checkout hazard
one step later, with a WRITE instead of a refusal; the two should be reasoned
about together.


## KI-240 - an unscoped `cmru release`/`cmru build` cannot create its worktree — the scope token is the whole project list

**Status:** FIXED in the 8.2.0 candidate (found 2026-12-14 while releasing `cmru-v8.1.1`).

**What happened.** An unscoped `cmru release` (no project argument) builds the
worktree scope token from the WHOLE project list. The measured scope token was
**326 bytes** against the filesystem's **255-byte** component limit, so worktree
creation failed with `[Errno 36] File name too long`. The same branch/worktree
naming path serves `cmru build`.

**Where it happens.** The externally visible project scope is joined at
`cmru/src/cmru/cli.py:8072` (`scope=','.join(release_scope)`) and passed to
`create_workspace`. `_sanitize_scope` sanitises it at
`cmru/src/cmru/transaction.py:640-650`, but does not bound its length, and
`_worktree_dirname` at `cmru/src/cmru/transaction.py:725` uses the resulting
flat branch string as the worktree directory basename. A project list longer
than the filesystem component limit therefore makes the transaction impossible
to create.

**Proposed fix.** Keep the literal project list in the token while it is short;
otherwise use a bounded token of the form `<N>-projects-<short-hash>`. Normal
short scopes keep their current readable names.

**Why shortening the directory name is safe.** The authoritative full scope is
ALREADY persisted in a sidecar directory and re-read:
`cmru/src/cmru/transaction.py:1013-1019`, used when resuming at
`cmru/src/cmru/cli.py:2763` and when inspecting/reporting retained releases at
`cmru/src/cmru/cli.py:6325`. The worktree basename is only an address. A shorter
name therefore cannot lose project scope, and cannot weaken scope validation
or cleanup.

**Tests required.** (1) A many-project scope produces a worktree basename
within the filesystem component limit while short scopes remain readable. (2)
Resume and cleanup recover the FULL project scope from the sidecar, not from the
bounded directory name.

**Fix and verification.** The branch constructor bounds the sanitized scope against both the
255-byte worktree component and the longest current release sidecar filename. Oversized scopes
use `<N>-projects-<12-hex SHA-256 prefix>`; short scopes keep the literal token. A real Git
transaction test covers both `release` and `build`, and a retained release round-trips the full
40-project scope through resume, cleanup-side scope readers, and sidecar removal
(`tests/test_ki240_scope_token.py`).


## KI-241 - a project can auto-install its own artifact after a successful build and/or release (opt-in, per project)

**Status:** IMPLEMENTED (`0819b8c62`); tracked to completion as **KI-248**. The status line below
was written 2026-12-14 and is retained only as the design record — as of 2026-12-16 the feature
exists in `rollout.py`, is wired into `cli.py:6666`/`:8173`, is documented at
`docs/CONSUMERS.md:2580`, and is simply not yet DECLARED by any project.

**Requirement.** Do not make installation automatic for every project. Add an
opt-in, per-project configuration option, separate for build and for release;
when enabled, the project's artifact is live after a successful build and/or
successful release.

**Finding.** The artifact is retained locally, but nothing makes it live. Today
the operator must perform a manual rollout and find the retained file first. The
retained artifact lives at `cmru/artifacts/<tag>/dist/…` in the CALLER's repo.
For `cmru-v8.1.1`, the retained wheel's sha256 (`dbe9cfacc4dc8a18…`) is
byte-identical to the published GitHub asset. That same-sha basis is what lets
the local install consume the retained bytes without rebuilding or downloading.

**Proposed configuration and destinations.** Add
`[project.<name>.auto_install]`, with separate `after_build` and
`after_release`
destination lists. Either key may be absent; both absent means disabled and
byte-for-byte today's behaviour. Destinations are typed so an artifact/destination
mismatch is a PARSE error: `venv:` for `wheel`, `docker:` for `oci-image`, and
`path:` for `tarball`. The allowed artifact kinds are exactly
`_VALID_ARTIFACTS = {"wheel", "tarball", "oci-image", "bundle"}` at
`cmru/src/cmru/config.py:690`; `bundle` is refused rather than guessed.

**Ordering and failure semantics.** Install only after the build or release
transaction has finished. The install consumes the in-process retained artifact
path, so it does not rebuild, re-download, or search for the file afterwards.
An install failure is DEGRADED, never a failed release: a published, tagged
release is never rolled back because one local install failed. Digest
verification and `.cockpit-tool-rollouts.json` recording are reused from
`mdt-cockpit/scripts/rollout-cockpit-tools.sh` rather than inventing a second
transport.

**Existing installer reused.** `mdt-cockpit/scripts/rollout-cockpit-tools.sh`
accepts `--tag <name>-v<semver>`, verifies a `.whl.sha256` sidecar, installs
`--no-index --no-deps` into `/opt/mdt/venv`, records
`.cockpit-tool-rollouts.json`, and is idempotent and reversible by container
recreate.

**Design reference.**
`.controller-state/sessions/1b51f133-6891-457d-a531-323b611404ef/reports/DESIGN-auto-install-and-artifact-channels-2026-12-14.md`,
sections 2, 3, 4 and 8.

**Close when.** The six tests in sections 8.1-8.6 of the design document exist,
and one release with the option enabled installs a verified, recorded artifact.


## KI-244 - a fixture-shape defect is invisible to the full-tests gate, so two R2 attempts died at a green head

**Status:** FIXED IN THIS BRANCH (filed 2026-12-16). Severity: high for R2 scheduling cost (not for the shipped product).
The campaign-shaped pre-flight is now the documented script `cmru/tools/r2_preflight.py`
(see `cmru/docs/CONTRIBUTING.md` §1 "Campaign-shaped pre-flight before every R2 launch"),
and the canary `cmru/tests/test_r2_preflight_canary.py` fails when a real-root test
needing Git lacks a `.git` guard or skip marker. It scanned 4 existing real-root Git
functions: the two KI-243 guards and the fixture-closure check use runtime `.git`
guards, and `tests/test_w2_integ.py::test_estate_python_callers_import_only_what_cmru_exports`
now skips when `.git` is absent. Witnesses: `tests/test_r2_preflight_canary.py::test_every_real_root_git_test_is_guarded_or_skipped`,
`::test_unguarded_parents_two_git_test_is_flagged`, `::test_repository_sweep_fails_on_unguarded_module_and_passes_with_guard`,
and `tests/test_r2_preflight.py`.

Fix round `6aba4a151`, `21220282e` (code), `a6298ba89`, `2195278d9` (docs/record) and `a91696e56` (witnesses): the canary requires a dominating `.git`
guard (an enclosing `.git` `if` on the right branch, or an earlier block-local
`if not .git` with an unconditional exit) with the existence predicate applied to
`.git` itself, requires `.git`-conditioned `skipif`/`pytestmark` markers, and
recognises `os.chdir(root)`, imported `subprocess` aliases, string/list-alias Git
commands and helper indirection. The pre-flight drops `--cli-case-partial` (strict
cli-case collection matching the campaign control), removes its default temporary
workspace on every exit, refuses a non-directory `--workspace`, loads the closure
from `--repo-root`'s own `project_fixture.py`, and checks that the interpreter can
import `pytest` and `cli_extended` before copying. New witnesses include
`tests/test_r2_preflight_canary.py::test_guards_must_dominate_on_the_git_absent_or_present_path`,
`::test_module_root_git_guard_classification`,
`::test_fixture_helpers_and_non_git_or_tmp_commands`, and
`tests/test_r2_preflight.py::test_main_removes_the_default_workspace_on_pass_and_on_failure`,
`::test_main_refuses_a_workspace_that_is_a_regular_file`,
`::test_main_loads_copy_project_fixture_from_the_selected_repo_root`,
`::test_main_checks_the_interpreter_before_copying`,
`::test_main_refuses_an_unreadable_workspace`,
`::test_interpreter_check_names_a_missing_module`.
Fix round 2 `9004dce4d`: the canary now excludes any guard `if` that is an ancestor
of the Git call (so a skip or raise after the call inside the absent branch does
not guard it), accepts only recognized `pytest.skip`/`fail`/`exit` and `sys.exit`
(or imported aliases) as guard exits, requires skipif/`pytestmark` conditions to be
true when `.git` is absent, accepts `os.path.exists`/`isdir`/`isfile(<.git>)`,
two-argument `Path(root, ".git")`, and a presence guard whose `else` branch exits.
Its witnesses are
`tests/test_r2_preflight_canary.py::test_guards_must_dominate_on_the_git_absent_or_present_path`,
`::test_module_root_git_guard_classification`,
`::test_legitimate_git_guards_are_accepted`,
`::test_recognized_exit_forms_guard_the_git_call`. The historical analysis and
original close condition follow.
Found while running the `cmru-v8.2.0` distribution campaign, after three attempts and ~40 minutes of
mutation time that produced **zero outcomes**.

**The asymmetry.** The mutation campaign copies its fixture with `git ls-files`, so the carried tree
has **no `.git`**. `full-tests` runs in a real checkout. Any test that resolves
`Path(__file__).resolve().parents[2]` and then needs Git passes under the gate and fails under the
control.

**Measured, both sides of the same commit `06c55cd32`:**
- Gate (real checkout): `6857 passed, 6 skipped, 39 warnings in 687.83s`, verdict PASS.
- Campaign control (fixture, no `.git`): `1 failed, 3683 passed, 47 skipped in 390.95s`,
  `RuntimeError: could not resolve the fixture Git worktree: fatal: not a git repository`,
  `FAILED tests/test_project_fixture.py::test_copied_suite_rollout_hook_test_succeeds_without_source_override`.

**Attempt ledger (candidate, what killed it, time lost):**
1. `42378c047` (the published tag): KI-243's missing hook sources, `exit 2` in ~30 s, no mutant judged.
2. `3d9cb9ce9`: **KI-243 fixed** (the control got past it and ran a full suite), then the `.git`
   requirement above, at 390.95 s. The gate had passed this head.
3. `7eb486d03`: guards skip in a non-checkout. First attempt to judge mutants.

**Why the close condition of KI-243 was not enough.** KI-243 asked for "a fixture copy carries both
files and the copied suite's rollout test passes without `HOOK_ROLLOUT_SOURCE_ROOT`". That test was
true at `06c55cd32` and the campaign still failed, because the *guard added to prove it* had its own
`.git` dependency. A guard that cannot run under the control is not a guard for the control.

**The original close condition (the remedy is now scripted, documented and pinned).** Before every
R2 launch, run the campaign-shaped pre-flight — it runs the whole copied suite, taking several
minutes and up to ~15 min on a loaded host (a measured run was ~903 s; campaign full-suite
controls have run ~390–690 s), and would have prevented both losses. The script wraps this exact
fixture copy and fail-fast pytest call:
```
python3 -I -c "import sys; sys.path.insert(0,'cmru/tools'); from pathlib import Path; import \
  project_fixture as pf; pf.copy_project_fixture(repo_root=Path('.').resolve(), \
  project_root=Path('.').resolve()/'cmru', workspace=Path('/tmp/preflight/ws'))"
cd /tmp/preflight/ws/cmru && env -u HOOK_ROLLOUT_SOURCE_ROOT \
  PYTHONPATH="src:../libraries/worktree/src" PYTHONDONTWRITEBYTECODE=1 \
  /opt/mdt/venv/bin/python -m pytest tests/ -q -x -p no:estate_test_policy
```
The control runs with `-x`, so one failure is fatal: the pre-flight must use `-x` too.
Every existing real-root test in `tests/test_project_fixture.py` already handled this
(`tracked = ... if (repo_root / ".git").exists() else None`); only the two new guards did not.
The durable form of the rule is a canary asserting that every test which resolves
`parents[2]` either guards on `.git` or skips, so a future guard cannot reintroduce the gap silently.

**Close when:** the campaign-shaped pre-flight is a documented, scripted step of the R2 launch
procedure (not a paragraph in a backlog), and the canary above fails when a real-root test needing
Git is added without its `.git` guard. A gate green alone must never be accepted as evidence for a
fixture/tooling change.

**Closed here:** `cmru/tools/r2_preflight.py` (run as `python3 cmru/tools/r2_preflight.py`, exit 0
only when the copied suite's control passes) is documented in `cmru/docs/CONTRIBUTING.md` §1, and
`cmru/tests/test_r2_preflight_canary.py` scans every `cmru/tests/test_*.py` and
`cmru/tools/test_*.py` function using the same `_repo_root_scan` path resolution. No CLI surface
or `src/cmru` behaviour changes.

## KI-245 - twenty `rollout.py`/`transaction.py` acceptance predicates are unpinned: R2 swapped each operator and the 6857-test suite noticed nothing

**Status:** FIXED — pins MERGED to main at `27ade5f9c` (`fcfa409e8`, `4757911ec`, `97e596d6b`,
`eaa74add9`, `359770140`); the pins are no longer pending merge, only the clean campaign re-run
that proves the survivors are dead. **FINAL COUNT IS 20 survivors, not the four first reported** — that first
number covered only the two LOCAL shards; the six remote shards added 14 more, and the last one
(shard 5) only returned at 03:56Z. 15 of the 20 are in `cmru/src/cmru/rollout.py`, 2 in
`cmru/src/cmru/transaction.py`, and the rest are the same sites reached from different shards.
Severity: medium — a wrong acceptance predicate in `_retained_artifact` decides which retained
directory is treated as a verified artifact root, and a wrong one in `_install_local` decides what
the refusal message reports. Neither ships a corrupt artifact today, because a second guard
downstream usually catches the resulting state; what they cost is that a rewrite of those guards
would go unnoticed.

**These are unpinned predicates, NOT shipped defects.** A survivor means the MUTATED copy left
the suite green; the original is what ships, and every pin asserts the ORIGINAL's behaviour. The
`>` vs `>=` question at `transaction.py:732`/`:738` was checked against the fact that a 255-byte
filesystem component is a legal filename — the original is correct and `>=` would be the bug.

**The load-bearing trap for whoever extends this: ONE `file:line` can carry SEVERAL distinct
mutants.** Shards 4 and 5 both reported `rollout.py:112`, with `compare-swap Eq->NotEq` and
`boolop-swap And->Or` respectively. Always take the `operator` from the shard's own
`mutation-cmru.json`, never from a transcribed table.

**Found by:** the `cmru-v8.2.0` distribution campaign, attempt 3, candidate `7eb486d03`, base
`cmru-v8.1.1`. Shard 0 (`13 killed / 1 survived`) and shard 1 (`10 killed / 3 survived`), both
`shard_outcome=failed`.

| site | operator | mutation |
| --- | --- | --- |
| `cmru/src/cmru/rollout.py:71` | `python:boolop-swap` | `And->Or` |
| `cmru/src/cmru/rollout.py:124` | `python:boolop-swap` | `Or->And` |
| `cmru/src/cmru/rollout.py:158` | `python:compare-swap` | `NotEq->Eq` |
| `cmru/src/cmru/rollout.py:257` | `python:boolop-swap` | `Or->And` |

**Each escaped for a structural reason, not for want of a test.** This is the part worth keeping,
because a replacement test that ignores it will survive the re-run too:

- **`:71`** the mutated `and` opens the third filter line, so `A and B and C` becomes
  `(A and B) or C`. Every existing negative control (`[tmp_path]`, `[root, root]`) falsifies `C`,
  so the mutant refuses identically there. Only a path matching `C` **alone** (`parent.parent.name
  == project name`, while `name != coordinate` and `parent.name != "artifacts"`) separates them.
- **`:124`** `not isinstance(r, str) or not _DIGEST.fullmatch(r) or actual != r` becomes
  `and`/`and`, which refuses only when **all three** faults coincide, so any single-fault case
  stops raising. No test exercised this seam directly at all. Line 242's `"digest mismatch"` is in
  the **remote** module, a different code path, and
  `test_tampered_retained_wheel_never_reaches_hook` is satisfied by a second downstream guard even
  under the mutant — so a wrapper-level test cannot pin it.
- **`:158`** `if candidate.name != coordinate: continue` inverts. The existing test passes
  `demo/artifacts/other` with coordinate `demo-v1` — exactly the shape the mutant wrongly accepts —
  but asserts only `.parent`, and both branches yield the same project root there. The test
  **cannot** see the difference.
- **`:257`** the swap lands in the f-string `{actual or '<absent>'}`. On the failing path `actual`
  is a truthy non-matching version, so the mutant prints `<absent>` where the original prints the
  real version; the existing test matches only the second line ("does not equal 1.2.3") and never
  looks at the first.

**Fix:** `cmru/tests/test_rollout_operator_pins.py` — nine tests, each calling the mutated function
**directly**. Routing through `run_post_transaction` would let a downstream guard satisfy the
assertion and the mutant would survive exactly as it did before. Every term is independently
load-bearing: three separate digest tests (non-str, non-hex, mismatch), both fallback polarities
with `project_root` deliberately outside the retained tree, and both arms of the version message
(a truthy wrong version and the falsy `<absent>` arm).

**Proven, not asserted:** each mutant was applied in place with the replacement ASSERTED to have
landed, run, seen to fail, and reverted. The final harness (`runs/measure3.py` in the
`vbpub-cmru` controller session state) reported **7/7 KILLED** for the second wave, and the
earlier waves were re-measured in one consolidated pass (11/11).

**The caveat above came true, and it is why the count moved.** This section was first written
while shards 2-7 were still running, listing four sites. When all eight returned the true figure
was 20. The pin file grew from 9 tests to 25. **Do not treat any intermediate survivor count in
this file as the final one — read `reports/R2-SURVIVORS-8.2.0-FULL-2026-12-16.md`, which is
store-derived, per-shard, and says which count is authoritative.**

**Close when:** the pins are merged, the campaign re-runs over all eight shards, and NO survivor
is reported at ANY site — not merely at the four first filed. Merging the pins alone does not
discharge R2.

**MEASURED 2026-12-16 08:45Z, ATTEMPT 4: the re-run was NOT clean.** Shard 4 returned FAIL with
one survivor at `cmru/src/cmru/rollout.py:39` (`bool-const-flip True->False`, `@dataclass
(frozen=True)` -> `frozen=False` on `RetainedArtifact`). It is now pinned and killed, but note
what it disproves: **19 of the 20 attempt-3 sites were killed by this run, and the surviving
site was one attempt 3 never generated.** A shard mutates only what its inventory produces, so a
clean shard says nothing about a site it did not reach, and "20 survivors" was never a closed
list. Treat the survivor count as open-ended until a re-run is clean at EVERY site it generates.

**FINAL attempt-4 tally, all eight shards read from their own stores:** 102 candidates, every
expected index present, **101 killed / 1 survived**, wall time 4 h 51 m. Shard 5 is the cleanest
proof the pins are real: it produced FOUR survivors in attempt 3 (`rollout.py:112/:162/:327`,
`transaction.py:738`) and returns **13/13 killed, 0 survivors** here — same host, same inventory,
only the pins changed.

## KI-246 - the commit-scope bump rule is unexercised: no test on main ever passes `project_names`, so a commit scoped to one project cannot be shown NOT to bump another

**Status:** FIXED IN THIS BRANCH (filed 2026-12-16, pinned the same day). The pin is
`cmru/tests/test_commit_scope_pin.py`, **22 tests, 8/8 bump-scope mutants KILLED** by in-place
mutation. It also carries one site outside this finding: `rollout.py:39`'s
`@dataclass(frozen=True)` (see KI-245's attempt-4 note), killed by the same file
(`frozen=False` -> 2 tests fail).

**Finding.** `version._bump_from_commits` (`cmru/src/cmru/version.py:349-384`) takes a
keyword-only `project_names` / `known_project_names` pair that filters out commits whose scope
names a KNOWN project other than the one being bumped, so CIU's breaking change is not CMRU's.
The rule is load-bearing and has a deliberate fail-safe — an UNKNOWN scope is retained, so a
typo'd or local scope cannot silently downgrade a breaking change. **No test on main exercises
that branch:** every call site on main passes messages only. The ~190 test names on main
containing "scope" are RELEASE scope — a different sense of the word — which is exactly how the
gap hides from a grep.

**Not an R2 finding, and R2 correctly does not cover it.** The `r2` lane's `--base` is the
published tag, so it mutates only CHANGED source. For candidate `27ade5f9c` that set is exactly
`cli.py`, `config.py`, `rollout.py` and `transaction.py`; `version.py` is unchanged since
`cmru-v8.1.1`, so it is correctly out of the campaign inventory rather than missed by it.

**Measured behaviour (8/8, after correcting two of MY OWN wrong expectations):** a break scoped
to another known project yields `patch`; to this project or its alias, `major`; a multi-scope
commit is retained on ANY overlap; an unknown scope is retained; matching is lowercased and
parts are trimmed. Two traps worth keeping: a subject needs the COLON (`feat!` matches nothing),
and both regexes require a NON-EMPTY scope, so `feat()!:` is `patch` by design.

**Why this surfaced.** Branch `cmru-bugs62` (tip `70dff0adf`, 2026-10-07) had aimed at exactly
this rule and was judged, not deleted: it is 10743 commits behind, its calls
`_bump_from_commits(msgs, <positional>)` against a now keyword-only signature (TypeError on
every call), and its witnesses encode the OPPOSITE rule — it expects `feat(bogus)!:` to yield
`patch`, where main deliberately retains an unknown scope. Its instinct was right; its
expectations were overtaken by `c75e4bd8b`'s fail-safe.

**A pin of my own passed for the wrong reason, and the measurement caught it.** The first
`_project_scope_names` cwd test asserted only `"demo" in names`; the project id already supplies
`"demo"`, so the mutant replacing the cwd BASENAME with the whole path **SURVIVED**. An exact
assertion was not enough either — with `cwd="tools/demo"` the basename IS `"demo"`. Only a cwd
whose leaf differs from the id (`tools/otherdir` -> `otherdir`) witnesses that clause at all.
Two lessons: a containment assertion cannot pin a set builder, and the measurement must be
re-run after ADDING assertions, not only after changing code.

**Close when:** the pin is merged, and `grep '_bump_from_commits' cmru/tests/*.py | grep
project_names` is non-empty.

## KI-247 - two R2 shards sharing one worktree clobber each other's evidence file, so a per-shard store does not survive the local half

**Status:** OPEN (filed 2026-12-16, from attempt-4's local half); documented limit, not fixed —
the workaround below is sufficient, so this is a record rather than a scheduled fix.

**Finding.** `cmru/run-gate.toml:303` and `:369` pass a FIXED
`--evidence .assay/mutation-cmru.json` and `--progress .assay/progress-mutation-cmru.jsonl`,
**with no shard component**. Two shards launched in the SAME worktree therefore write the SAME
two paths: last writer wins the store. In attempt 4 the surviving store says `shard.index=1`,
and shard 0's store is gone.

**Why it is not a data loss.** The progress journal records EVERY candidate with its index and
outcome, and each shard's log carries its own `shard_outcome=`. Attempt 4's local half is
therefore fully proven from the journal: 26 distinct candidate indices, exactly the declared
even set `[0,8,…,96]` and odd set `[1,9,…,97]`, 13 each, all `killed`. The remote shards are
unaffected — each gets its own worktree, so each `assay-store.tgz` is intact and per-shard.

**Trap this creates for a reader.** That shared journal accumulates ACROSS attempts: attempt 4's
file held 4 `start` and 4 `complete` events, and 4 `survived` records that belong to ATTEMPT 3
and not to attempt 4. Separate attempts by the `start` events before counting anything.

**Workaround in use.** Count from the journal per attempt; read remote survivors only from each
shard's own `assay-store.tgz`; never treat an absent store as a clean sweep.

**Close when** (or not): this is a documented limit. Close it only if a real per-shard store
becomes a requirement; adding a shard-qualified evidence filename to the lane would fix it.

## KI-243 - the mutation fixture omits the rollout hook's TWO source files, so the R2 known-good control fails before any mutant is judged

**Status:** FIXED IN THIS BRANCH (filed and fixed 2026-12-15). Severity: high (it blocked the whole R2 lane, exactly as KI-209 did).
Found by the `cmru-v8.2.0` distribution campaign: **8 shards, 8 FAIL, 0 recorded outcomes.**

- **Symptom, verbatim from a shard.** The control command exits 1 after ~800 s of otherwise healthy
  work, and the underlying test is:
  ```
  tests/test_rollout.py:405: AssertionError
  E       AssertionError: assert 2 == 0
  E        +  where 2 = CompletedProcess(args=['/tmp/cmru-mutation-baseline-…/fixture/scripts/hooks/hook-install-artifact.sh', …])
  RuntimeError: the known-good mutation control failed with exit 1; its complete output is above in the lane log
  ```
  Identical on this host AND on `r1002` (collected `lane.log` at
  `/home/vscode/controller/remote-gates/rgw-20261215T223754-p4157454-r2-r1002/lane.log`). Not a flake.
- **Cause.** `tests/test_rollout.py::test_reference_hook_dry_run_never_contacts_host` runs the REAL
  `scripts/hooks/hook-install-artifact.sh`, and that hook resolves its source root by requiring **BOTH**
  of these to be files (`scripts/hooks/hook-install-artifact.py:31-32`):
  - `scripts/controller/hx.sh`
  - `mdt-cockpit/scripts/rollout-cockpit-tools.sh`
  The mutation fixture (`cmru/tools/project_fixture.py`) carries neither. Its
  `ROOT_CMRU_ARTIFACTS` already lists the three `scripts/hooks/` members but not these two run-time
  dependencies, so the copied fixture has no source root and the hook exits 2:
  `hook setup failed: cannot find hx.sh and rollout-cockpit-tools.sh from <fixture>; set
  HOOK_ROLLOUT_SOURCE_ROOT to the vbpub checkout`.
- **The product code is NOT at fault — measured.** Running the same hook against the real checkout:
  ```
  HOOK_ROLLOUT_SOURCE_ROOT=<worktree> HOOK_ROLLOUT_HOSTS="test-one test-two" \
    bash scripts/hooks/hook-install-artifact.sh --artifact … --sha256 … --name demo --version 1.2.3 \
         --channel internal --evidence … --dry-run
  -> DRY-RUN: host=test-one channel=internal transport=hx.sh cockpit=mdt-cockpit-runner
  -> DRY-RUN: host=test-two channel=internal transport=hx.sh cockpit=mdt-cockpit-runner
     EXIT=0
  ```
  So the fixture is the defect, and `cmru-v8.2.0` itself needs no product change.
- **Why the release gate stayed green.** The gate does not run this test under the fixture's conditions;
  the default pytest `addopts` is `-v -p no:estate_test_policy`, while the campaign's control runs the
  copied suite. The gate and the campaign exercise different source roots — the same conclusion KI-209
  forced: they are not redundant.
- **Fix.** Add the two paths to `ROOT_CMRU_ARTIFACTS` (they are tracked files at the release tag), so
  the mutation fixture carries the hook's run-time source root. Widen the fixture-closure guard
  (`test_project_fixture._scanned_modules`) if it does not already parse
  `scripts/hooks/hook-install-artifact.py`, so a third resolution path fails the guard instead of an
  R2 run. `mdt-cockpit/**` is a PEER path: copy it into the fixture by reading it, never edit it.
- **Fixed by** `f4b2203c2` (adds the two exact file pathspecs to `ROOT_CMRU_ARTIFACTS`; each consumer
  normalizes `Path` values with `as_posix()`), `34dee1b2b` (positive guard:
  `test_copied_suite_rollout_hook_test_succeeds_without_source_override`), `177361a29` (negative
  control: `test_copied_suite_rollout_test_fails_when_fixture_omits_a_hook_source`), `c75e4bd8b`
  (the two guards skip in a copied tree without `.git`, where `git ls-files` cannot build another
  fixture), and `2eec8a570` (the closure scan now parses
  `scripts/hooks/hook-install-artifact.py`, maps both dynamic `.is_file()` predicates to their exact
  required files, and resolves its adjacent `.toml`).
- **Closure guard.** `test_scan_carries_reference_hook_source_discovery_and_adjacent_config` pins the
  scanner's result. `test_fixture_carries_every_repo_root_file_the_suite_reads` requires every
  discovered source path to be tracked and carried, so an added third lookup without a matching
  fixture path fails the guard before an R2 campaign.
- **Close when:** the exact two files are tracked and carried; the copied suite's
  `test_reference_hook_dry_run_never_contacts_host` passes with `HOOK_ROLLOUT_SOURCE_ROOT` unset;
  the measured omission negative control fails with the hook's production setup error; and the
  fixture-closure scan covers the hook's current source-root reads. The copied positive and negative
  guards run in a real checkout and skip in the mutation copy only because it has no `.git`.
  **Measured 2026-12-15/16:** the pre-fix campaign log shows the hook process exiting 2; the full
  suite on `2eec8a570dc8430289c179620d401d24930dc50d` passed, including the copied positive guard and
  the omission negative control. The original 8-shard R2 campaign remains the campaign-level
  confirmation to run separately.

## KI-242 - dev builds have no distribution channel, so a dev host cannot follow "internal" even though a release is the same bytes

**Status:** PARTIALLY DELIVERED (updated 2026-12-28, CTL-158 deploy half) — see **KI-248**.
(2027-01-01) `cmru/cmru.toml` now also declares `[project.remote_rollout]`; the original
Finding below is the 2026-12-16 record. The
`--channel released|internal` selector and the `internal` install path (retained bytes through a
private `file://` installer copy) ARE implemented: `rollout.py:207-260` installs unreleased retained
wheels and the reference hook carries a `REMOTE_INTERNAL` script
(`scripts/hooks/hook-install-artifact.py:40`). `rollout-cockpit-tools.sh` on its own now accepts a
PEP 440 dev/local tag (`0.1.dev19893+gd627d9315`) as well as `X.Y.Z`, so a locally retained dev
wheel rolls out through the same digest-checked installer (no publication needed for the local
venv path; `agctl/cmru.toml` declares `after_build` into `/opt/mdt/venv`). What remains NOT built is
the publication of dev builds to a dist channel and a per-host pull timer, which is the "Proposed
change" below.

**Finding.** `mdt-cockpit/scripts/rollout-cockpit-tools.sh` accepts only
`<name>-v<semver>` tags, and nothing publishes an unreleased build anywhere.
A dev build can therefore reach `v1001`/`r1002` only by being rebuilt there.

**Operator direction and measured basis.** A public release should also be an
internal build at the same sha. This is measured true for `cmru-v8.1.1`: its
retained wheel and published asset share the digest `dbe9cfac…`. The released
and internal channels therefore differ ONLY in what they admit; no second build
and no second artifact store are needed.

**Proposed change.** Publish dev builds as `<name>-dev-<shortsha>` prereleases
for wheels and as `:dev-<shortsha>` image tags. Teach
`rollout-cockpit-tools.sh` the `--channel released|internal` selector, with an
exact `--tag` still winning. Add a per-host timer that runs the already-idempotent
pull; a released-only host admits released tags, while an internal host admits
both released and dev tags.

**Deliberately not built.** Do not add a `cmru roll` that ssh's to hosts. That
would be a deployment system requiring authentication, rollback, health checks
and secrets, and would create a third parallel mechanism. cmru publishes; hosts
pull.

**Close when.** A dev build published here is installable on `v1001` through
the internal channel, and a released-only host cannot see it.

## KI-248 - KI-241/242 are BUILT and every project leaves them off, so a release never reaches a cockpit

**Status:** PARTIALLY DELIVERED (2026-12-28 + 2027-01-01 header round; CTL-158 deploy half; branch `step2-deploy-ownership-20261228`, base `d627d9315`). Steps (1) and (2) are DONE: the first real `after_release` was verified 2026-12-31 (`cmru-v8.4.0` rollout evidence `local.status = "installed and verified"`, `/opt/mdt/venv/bin/cmru` reports 8.4.0), and `[project.remote_rollout]` is declared in `cmru/cmru.toml`. That declaration only enables remote rollout; the first remote rollout is not yet exercised (`remote: null` in `evidence/cmru-rollout/cmru-v8.4.0.json`; the next cmru release will fan out). Still OPEN: (3) the container must be rebuilt from the Dockerfile before the PATH-baked installer exists on the live image (the one-time `install -m 0755` in `docs/CONSUMERS.md` bridges it), an operator/infra step; `ciu/cmru.toml` already declares `[project.remote_rollout]` `after_release = ["dc-rollout:/home/vscode/controller/bin/hook-install-artifact.sh"]`, and only `cli-extended` lacks the declaration among the tools named here (not touched here). What LANDED on the deploy branch: `[project.auto_install]` now declares `after_release = ["venv:/opt/mdt/venv"]` in `cmru/cmru.toml` and `libraries/cli-extended/cmru.toml` (`after_build = []` per Decision A); `agctl/cmru.toml` declares `after_build = ["venv:/opt/mdt/venv"]` and `after_release = ["venv:/opt/mdt/venv"]` (the operator's "on every dev build we want to use, it needs to be deployed": agctl is the cockpit hook's tool, not gate tooling); the installer accepts PEP 440 dev/local tags (`mdt-cockpit/scripts/rollout-cockpit-tools.sh`, so `agctl-v0.1.dev19893+gd627d9315` rolls out through the same digest-checked path) and the image bakes `rollout-cockpit-tools.sh` onto `PATH` (`mdt-cockpit/Dockerfile`). Witnessed end-to-end against a temp venv with the REAL staged installer (dev-version wheel, `local.status = "installed and verified"`). Step (4) is likewise met for `cmru`: `evidence/cmru-rollout/cmru-v8.4.0.json` records the first release's `local.status = "installed and verified"`, and the KI-241/KI-242 status-line corrections are recorded above. The `cli-extended` release and its remote_rollout declaration remain with its owner (not touched here). The original CONF-FILE finding (2026-12-16) follows as the design record:

**Status (2026-12-16, original):** CONF-FILE (2026-12-16). The FEATURE is implemented and documented; what is
missing is per-project CONFIGURATION and DEPLOYMENT. No code change is required to close the
main gap. This closes the question the OPERATOR asked through `vbpub-ciu` (their words:
"cmru should provide a setting/hook for auto-install into our venv and deploy to our dev
containers on r1002/v1001"), and it CORRECTS the stale status lines of KI-241 and KI-242
above: both still say "PROPOSAL. Not implemented", and both are false as of `0819b8c62`.

**The feature exists — measured, not recalled.**
- `cmru/src/cmru/rollout.py` (379 lines) implements `run_post_transaction`; `cli.py:6666`
  invokes it after a successful `build`, `cli.py:8173` after a successful `release`.
- `config.py:713` `_parse_rollout_destinations` parses `[project.<name>.auto_install]` and
  `[project.<name>.remote_rollout]`, each with `after_build` / `after_release`, each accepting
  at most ONE absolute destination, a scheme/artifact mismatch being a PARSE error (exit 2).
- Local install (`rollout.py:207` `_install_local`) stages the retained wheel + `.sha256`
  into a temp dir, points a private copy of `rollout-cockpit-tools.sh` at `file://` bytes,
  runs it, then re-reads `importlib.metadata.version` and REFUSES unless the installed
  version equals the requested one (`:254-259`). A dev build therefore works through the same
  verified path as a released one — **hazard 1 is already answered in code.**
- Remote rollout (`rollout.py:263` `_invoke_hook`) calls ONE executable with
  `--artifact --sha256 --name --version --channel [--tag] --evidence`, and requires the hook's
  last stdout line to be `ROLLOUT-TARGETS: name=ok:released…`, failing closed to DEGRADED
  otherwise (`:281-290`).
- The reference hook ships in-tree: `scripts/hooks/hook-install-artifact.sh` →
  `hook-install-artifact.py`, which fans out **through `scripts/controller/hx.sh`** into
  `mdt-cockpit-runner` and reads its fleet from `scripts/hooks/hook-install-artifact.toml`
  (`hosts = ["v1001","r1002"]`, overridable with `HOOK_ROLLOUT_HOSTS`). That is the operator's
  "hook into `hx.sh` or so", already built.
- Documented for consumers at `docs/CONSUMERS.md:2580-2650` (pasteable `cmru.toml`) and
  `docs/DESIGN-GUIDE.md:267-280`.

**Two facts that prove the gap is live, measured 2026-12-16:**
1. **No project anywhere declares either table.** `grep -rn
   'auto_install\|remote_rollout' --include='*.toml'` over the whole estate returns ZERO hits;
   `cmru.toml` declares only `[steps.run-tests|build|push]`. Every project is therefore
   disabled, which per `rollout.py:312` means `run_post_transaction` skips it entirely.
2. **The local venv does NOT hold the release I just published.** `/opt/mdt/venv/bin/cmru`
   reports `8.1.1.dev1021+g6a772a8e1` — an UNRELEASED dev commit (`git describe
   --exact-match 6a772a8e1` finds no tag) — while `cmru-v8.2.1` is tagged, published and
   digest-verified. `/opt/mdt/venv/.cockpit-tool-rollouts.json` records only
   `cmru-8.1.1-py3-none-any.whl`. R2's evidence therefore proves a release the machine the
   release was cut from is not itself running.

**Deployment is also missing, and is a separate gap.** `rollout-cockpit-tools.sh` is **NOT on
PATH** here (`command -v` fails), and `CMRU_ROLLOUT_INSTALLER` is unset, so `auto_install`
would DEGRADE on this host even once declared. The reference hook is likewise absent from
`/home/vscode/controller/bin/` (which exists and holds only `inotify-by-dir.py`,
`memwatch.py`, `psi-note.sh`). A dry-run of the installer for the released tag SUCCEEDS
(`install -m 0755 …` then `rollout-cockpit-tools.sh --dry-run --tag cmru-v8.2.1` →
`installed: 8.1.1 -> 8.2.1`, sha256 `6dfdd57a…`, rc=0), so both gaps are one-time setup, not
unknowns.

**Hazard 2 (PATH shadowing) — measured, and the operator's premise is currently FALSE here.**
The brief warns that `mdt-cockpit`'s `~/.local/bin` shadows `/opt/mdt/venv/bin`. On THIS host
it does not: PATH puts `/opt/mdt/venv/bin` at position 2 and `/home/vscode/.local/bin` at
position 19, and `command -v cmru`/`ciu` both resolve to `/opt/mdt/venv/bin/`. **An install
that "succeeds" is still not proof of deployment, because the shadowing risk is real in
degree even though it is absent in fact on this host** — a step must assert WHICH binary
resolves, not merely that pip exited 0. `_install_local` already asserts the installed
METADATA version (`rollout.py:254`), which is stronger than a `command -v` string; the
remaining assertion belongs to the operator-facing report, not to the installer.

**DECISION.**
- **A. MISSING — the per-project declaration.** A tool that shipped a setting, documented it,
  tested it, wired it into both boundaries, and then left it off everywhere is a missing default,
  not a design. A release must be able to reach a cockpit without an operator remembering a
  separate script. **Action: add `[project.cmru.auto_install]` with
  `after_release = ["venv:/opt/mdt/venv"]` to `cmru/cmru.toml`, and
  `[project.cmru.remote_rollout] after_release = ["dc-rollout:<abs>/hook-install-artifact.sh"]`
  once the hook is deployed.** Not done here: a sub-controller does not edit code or shipped
  config; this is a job for the next implementer. Deliberately declare `after_build = []` —
  a dev build landing in the shared cockpit venv would make a gate's own tooling drift under it.
- **B. DELIBERATE — deployment is one-time operator setup, not a release step.** cmru must not
  ssh into hosts to install things: that is a deployment system with rollback, health checks
  and secrets (KI-242's "Deliberately not built", still correct). The DEPLOYMENT of the
  installer and hook is a documented `install -m 0755` (`docs/CONSUMERS.md:2596`), and once
  done it persists. What was missing was not a release step but the fact that nobody ran it.
- **C. DELIBERATE — unreleased installs stay on the per-host internal path (KI-242), unchanged.**
  Code already refuses a mismatched installed version, so a dev build cannot be confused with a
  release. ciu's controller using-unreleased-wheels need is served by that, not by cmru.toml.

**Close when.** (1) `cmru/cmru.toml` declares `after_release` and a release leaves
`/opt/mdt/venv/bin/cmru` at the tagged version; (2) `command -v cmru` from a clean login shell
resolves to `/opt/mdt/venv/bin/cmru` and that binary reports the tagged version; (3) the
`evidence/cmru-rollout/<coordinate>.json` for that release records `local.status = "installed
and verified"`; (4) KI-241 and KI-242's status lines are corrected to IMPLEMENTED.
**Residual risk, stated plainly:** this is not a defect in the feature, and closing it needs no
mutation run — R2's mutants over `rollout.py` were judged against the implemented predicates,
which do not change. But the first declaration will exercise `_install_local` against the REAL
`/opt/mdt/venv` for the first time on this host, and a DEGRADED outcome there is a setup error
to read, never a reason to re-run the campaign.

## KI-249 - a release is SKIPPED when only a VENDORED dependency moved, so a published fix cannot reach the bundle

**Status:** MERGED (2026-12-31, merge `75e40c61c` of gated head `7a79d0b26`; series commits
`972747783`, `a1b1538a9`, `f13a91374`, `246ed84b2`, `7a79d0b26`); full-suite gate PASS 7065
passed / 6 skipped at `7a79d0b26`; narrow re-review PASS WITH NITS; follow-up nits folded in
2026-12-31. Originated 2026-12-18 from an operator observation, mechanism confirmed at source and not
merely reported. Reported by the `wp-aio` controller; filed here so the owner is unambiguous.

**What was implemented (close-when 1-4 met).** `[[project.vendored]]` (`project`,
`distribution`) is parsed strictly in `config.py` (`972747783`). `handler bundle-build` passes
the declarations through `bundle.run_bundle` / `write_bundle_manifest`; after copy/vendor/stage,
`_bundled_vendored_versions` reads the staged `*.whl` filenames (normalised `-`/`_`/case),
refuses a missing or ambiguous wheel, and writes the opt-in top-level
`{"vendored": {"<provider-project>": "<version>"}}` map into the bundle manifest only when
declared (`manifest.py`). `version.detect_changed_projects`
probes only projects with no commits under their own paths since their last tag and with
vendored declarations: it resolves each provider's newest non-draft/non-prerelease release via
`tool_deps.resolve_latest_release` (timeout through `tool_deps.urlopen`), fetches the previous
project release's bundle manifest from GitHub by tag (lexicographically smallest
`<tag>*<installer.asset_suffix>` asset, parsed from its `installer.manifest_name` member), reads
`manifest["vendored"][provider]` or falls back to the older manifest's `files` map wheel filename,
and on `recorded < newest` (semver via `release._semver_key`) INCLUDES the project and prints
`[INFO] Vendored provider moved: <name> (vendored <provider> <old> -> <new> since <last_tag>)`
instead of the unchanged skip line. Equal/newer recorded versions print nothing and keep the
unchanged behaviour; every probe failure is advisory (returns None, fallback to unchanged).
Witnesses in `cmru/tests/test_ki249_vendored_signal.py` cover the 7.29.0 -> 7.30.0 fixture with
`wp-aio/` untouched, silence on match/newer, undeclared behaviour, all `_parse_vendored` errors,
build-time record and manifest read-back, and every probe failure branch; the targeted and
full-suite coverage runs leave no new missing lines/branches in the changed files.

**Fix round 2026-12-31 (review CHANGES REQUIRED).** The blocking defect was that a targeted
release child loads only the selected consumer, so the provider was absent from the scoped
`configs` passed as `known_projects` and the probe silently skipped it (`cmru release wp-aio
--dry-run` still skipped while `cmru status wp-aio` saw the move). `load_config` now retains the
full-estate parsed project facts on every `ProjectConfig` (`known_project_facts`), and
`_vendored_provider_moves` falls back to those facts when the scoped mapping lacks the provider
(an explicit `known_projects` entry still wins, and lighter records with `.prefix` are accepted).
The new witness `test_scoped_release_child_plan_includes_project_for_moved_provider` drives the
real child `load_config` with `CMRU_TRANSACTION_PROJECTS=wp-aio` and the release child's
`detect_changed_projects` call; it fails at `246ed84b2` and passes with the fix. This round also
fixed the SPEC table row, corrected this record's manifest-map typo, and documented the silent
prerequisites and advisory preview latency.

**Follow-up round 2026-12-31 (narrow re-review PASS WITH NITS).** Folded the review's non-blocking
nits: the release-gate snapshot config now carries full-estate `known_project_facts` from the
loaded configs, so parent preflight resolves a vendored provider outside the snapshot's Git
family (witness `test_snapshot_preflight_config_resolves_provider_outside_known_projects`);
`_vendored_provider_moves` now falls back to those facts when an explicit `known_projects` entry
lacks a usable prefix (witness `test_no_prefix_explicit_known_project_entry_falls_back_to_facts`);
and the shared `known_project_facts` mapping is immutable (`MappingProxyType`). The
preview-latency bound was corrected to "up to three sequential GitHub requests per provider plus
one request per additional 100 releases listed" in SPEC, CONSUMERS and CHANGES, and the SPEC table
wording now says "the declaring project". Nothing from the review remains deliberately unfixed.

**Operator's words (verbatim):** *"cmru should have derived a newer ciu version being available and
used it — even though code in wp-aio did not change. We vendor ciu and it got a new version!"*

**The observation.** `cmru release wp-aio --dry-run` refused with
`[INFO] Unchanged, skipping: wp-aio (no commits under wp-aio/ since wp-aio-v0.1.0 @ 2eba5b7f)` at a
moment when **ciu had just published 7.30.0** (gh: `publishedAt 2026-12-18T11:25:11Z`) and wp-aio
**vendors the ciu wheel inside its bundle** — so the SHIPPED ARTIFACT had materially changed while
the project's own paths had not.

**Consequence, and it was severe.** `wp-aio-v0.1.0` shipped ciu 7.29.0. CIU-254 (a vendored ciu
could not resolve its own project root) made the documented `bin/wp-aio init` fail with
`[no-ciu-root]`. CIU-254 was **fixed in 7.30.0** and wp-aio could not ship the fix, because nothing
under `wp-aio/` had changed. The only ways to force the release were to make a meaningless edit, or
to raise a declaration. Here the floor genuinely needed raising (7.29.0 → 7.30.0), so the commit
`d97cf207f` was honest — but had the floor already been correct there would have been **no honest
change to make at all**.

**The mechanism, read at source (do not re-derive).**
- `version.py:708` — `paths = getattr(proj, "paths", None) or [getattr(proj, "cwd", None) or name]`.
  When a project declares no `paths`, its INCLUSION set is a path prefix. It is therefore structurally
  incapable of seeing a boundary that lies outside that prefix.
- `version.py:644` `detect_changed_projects` decides inclusion solely by commits touching those paths.
- `version.py:624` `_unchanged_reason`'s own docstring names this exact case: "some OTHER project's
  commits moved HEAD, this one's own paths didn't change".
- **`depends_on` is never consulted as a change signal at release-plan time.** The graph is validated
  for topological order (`config.py:1829-1851`) and level assignment only; `grep depends_on` over
  `version.py`, `transaction.py` and `cli.py` returns NOTHING. So an edge cmru already KNOWS about
  never enters the skip decision.

**My judgement on the shape — TWO changes to the proposal as reported.**

1. **The signal must be the RECORDED pin, not "the latest published version".** The reported shape
   compares against "the dependency's latest published version", and separately worries that a
   frequently-publishing provider must not force every consumer to release each run. Both concerns
   dissolve under a better rule, because `cmru` **already has the concept this needs and nobody
   declares it**: `[project.tool_dependencies]` (`config.py:380` `ToolDependency`, parsed at `:960`),
   which records `project`, `version`, `path` AND `sha256` for a first-party artifact the project's
   own tooling consumes, and is **deliberately excluded from `project_order` validation** (S15.2,
   `dependencies.py`) precisely so pinning cannot create an ordering cycle. Today **no project
   anywhere declares one** (grep over every `*.toml`: zero).
   The correct predicate is therefore: **"the declared pin no longer matches the provider's newest
   release"** — not "newest is greater than newest". Under that predicate a stable provider is
   silent and a moved one is loud. A `>=` floor compares against a FLOOR, which never moves on
   publish, so it would stay silent through exactly the incident this item exists to prevent. Floor
   tells you the release is ALLOWED to build; the pin is what it PRESCRIBES, and only the second
   can detect a change. The anti-stampede guard falls out for free: probing `ciu` publishes once a
   release, not hourly; if a provider did publish hourly the correct behaviour is one line naming
   the drift, not a fleet-wide re-release.
2. **Do NOT route existing pins through this.** A deliberate pin must keep meaning "release even if
   the provider moved". The new fact is a distinct concept — the vendored wheel that is FETCHED AT
   BUILD TIME and is not pinned at all (`wp-aio/tools/bundle_wheels.py` `stage` fetches the newest
   matching `ciu-v*` by `tag_prefix` with only a `floor`). Declaring that as a tool_dependency would
   INVARIANTLY break `cmru tool-deps`. The declaration therefore needs its own shape: a vendored,
   unpinned provider naming the distribution whose version to compare (e.g. via the existing
   `installer.wheels` entry or a small `vendored` table). This is also the largest cost, and it is
   honest to say so: recording "what the last bundle vendored so a local probe can compare it"
   almost certainly needs a small mutation of `VERSION`/`bundle.toml` at build time — an artifact
   that records which provider version it vendored. That is a REAL change to how vendoring works,
   not a plan-time hook. Say so in the estimate rather than selling this as a message tweak.

**What is cheap and already present.** `tool-deps` verification and `--refresh` exist
(`tool_deps.py:481` `refresh_tool_dependency`, "verification never refreshes implicitly").
`_unchanged_reason` gains a sibling line, e.g. *"vendored ciu moved 7.29.0 -> 7.30.0 since <tag>"*,
which is a far better operator message than "no commits under X/".

**A gap in the estimate, stated plainly.** The reported premise is that "the released bundle already
carries `manifest.json`, so the recorded version exists in the artifact". **Measured: it exists only
IMPLICITLY, in the wheel FILENAME.** `manifest.json` is a files map keyed by path
(`tools/bundle_contract.py:28-41` requires `wheels/<filename>.whl` with a sha256 and size) — there is
no provider→version field. So the comparison has a source only by parsing a filename, which is why
change (2) above costs what it costs.

**Close when.** (1) A project can declare the vendored-unpinned provider it consumes; (2) a moved
provider produces a plan-time INCLUDE with a line naming old → new and the baseline tag, instead of
"no commits under X/"; (3) a project whose declared pin still matches stays SILENT (the rider's
cost this item must not impose); (4) the bug this item came from is reproducible as a fixture: a
bundle that vendored 7.29.0 plans a release when the provider publishes 7.30.0, with `wp-aio/`
untouched.
**Relation to KI-248:** both are "declared machinery nobody declared". KI-248 is a feature switched
off; KI-249 is a signal that cannot see a boundary. Neither needs a new release mechanism.

## KI-250 - the tester-* images hand-pin their own tools by Dockerfile URL, and cmru can resolve only OCI tags, not wheels

**Status:** IMPLEMENTED, NOT YET DEPLOYED (2026-12-22, branch `cmru250-resolver`). The missing seam
is built: the resolver has a `.github-release` wheel source kind, `tester-unified` declares
`github-release.cli-extended` with a committed `resolved` record, the build consumes that record by
default, and `cmru versions drift` compares an image's label with the record and exits `4` on a
disagreement. No tester-* image was rebuilt in this change: moving the substrate every lane runs on
is a deliberate, separate step (below). The dev-build half of the operator's intent still waits on
KI-242.

**What the wave changed, against the "Close when" list at the end of this item.** (1) MET:
`[versions.targets]` can name a published wheel release and stores `version`, `release_tag`, `asset`,
`url` and the sidecar-verified `sha256`. (2) MET: `build-image.sh` passes the resolved URL + digest
as the Dockerfile build args, and the ARG is only the fallback; no hand edit of the Dockerfile URL
reaches a build that has a record. (3) UNCHANGED and already true for release builds (a
`dev-build`-regime record is refused by `cmru release` unless `--allow-dev-versions`); the dev half
still needs KI-242. (4) MET: the build labels the installed wheel digest
(`org.vbpub.cli-extended.wheel-sha256`) and `cmru versions drift --image REF` compares it with the
committed record, reporting both values and exiting 4 on a mismatch.

**Re-stated for the next reader: what is automatic and what is not.** Automatic: a plain rebuild
takes whatever the committed record resolved -- no Dockerfile edit. NOT automatic: nothing
self-updates the record. A newer release reaches the image only after an explicit
`cmru versions resolve <project> --target github-release.cli-extended` plus a commit, and the drift
verb compares against the record as committed. That is the intended contract: cmru resolves and
records, ciu/run-gate consume.

**Known defect in this wave (KI-255).** `cmru versions drift --target ID` validates an id but does
not narrow the comparison: every `github-release` target of the selected projects is checked, so an
excluded target can report DRIFT and exit 4. Filed, not fixed here, because the fix is a `cmru/src`
change and this item already ends 8.2.2's "no new R2" exemption.

**Operator's words (verbatim):** *"all our `tester-*` images should move to cmru managed images. as
they are our own tools, no 14 day window. so a dev build of a container would take the latest
cli-extended (release or dev build), a release build (which gets pushed to github) takes the latest
released cli-extended. so no manual pinning of versions, cmru resovles all. might be better to hand
off / coordinate with `vbpub-cmru`. of course our test containers should always use our latest
tools. special rules could be confoigured in project-spoeicifc cmru config."*

**The live symptom.** `tester-unified/Dockerfile:274` pins
`ARG CLI_EXTENDED_WHEEL_URL=…/cli-extended-v0.8.0/cli_extended-0.8.0-py3-none-any.whl`. cli-extended
**0.8.1** is released (digest `47ee68abf26ba418…`, verified against its `release.json`), and 0.8.1
carries CLI-EXT-51 (`procio._SignalScope` now takes over only a DEFAULT disposition, so a caller's
own SIGTERM/SIGHUP handler survives a captured read). Every lane therefore tests the OLD signal
behaviour and CLI-EXT-51 is **untestable in lanes** until the image moves. `tester-unified:local` on
this host is 33 h old, i.e. built before 0.8.1 existed — measured, not inferred from the tag name.

**WHAT ALREADY EXISTS — do not rebuild this (three of the four requirements are largely built).**
1. **Zero 14-day window for our own tools: BUILT.** `[versions.targets."oci.<x>".oci] internal = true`
   derives a zero age window from the internal fact (`versions.py:641`, and the `internal` field at
   `:151`). `tester-unified/cmru.toml:63-88` already uses it for `oci.tester-base`, with a committed
   `resolved` block carrying tag + digest, `age_window_days = 0`.
2. **"Release takes released only, dev may take released OR dev": ALREADY ENFORCED.**
   `resolved_regime ∈ {"dev-build", "released"}` (`versions.py:855-858`), and `cli.py:8573-8600`
   refuses an internal pin selected under the `dev-build` regime for a release build, naming the
   exception precisely: "the internal pin was selected in the dev-build regime and does not prove a
   released artifact". The operator's escape hatch exists as `--allow-dev-versions`
   (`cli.py:10092`), which prints each exception rather than silently accepting it.
3. **Per-project special rules: BUILT** — `[versions.targets]` is per project, and each tester
   project has its own `cmru.toml` (verified: all four carry `cmru.toml` AND `Dockerfile`).
4. `tester-unified/build-image.sh` already has `pinned | latest | local` resolve modes for
   cli-extended, with `latest`/`local` requiring the wheel's 64-hex digest, verified against the
   image label `org.vbpub.cli-extended.wheel-sha256` and re-read after the build.

**WHAT IS GENUINELY MISSING — the one seam, and it is not a config flip.**
- **The resolver resolves OCI tag+digest, and NOTHING ELSE.** `resolved.sources.oci` carries
  `tag`/`digest`/`released_at`; there is no wheel-release source kind, and
  `grep -rn 'cli_extended' tester-unified/scripts/*.py` returns NOTHING. So no path exists from a
  resolved *wheel version* to the Dockerfile's `CLI_EXTENDED_WHEEL_URL` / `_SHA256` build args.
  A `[versions.targets]` entry for the cli-extended WHEEL (GitHub-Release source) plus a
  `release_image.py` hand-off is new work — the same class as KI-242's "dev builds have no
  distribution channel", which is its dependency.
- **`pinned` is the DEFAULT** (`build-image.sh:122`), so the hand-edited URL is the path of least
  resistance. The fix is to make a resolved source the default and keep `pinned` as the explicit
  escape, not the other way round.
- **The image build must RECORD what it installed** so a later release build can compare. The
  wheel-sha256 image label already exists for `latest`/`local`; the same label should be set for a
  resolved-source build, and that label is the comparison point.

**Related, and blocking the operator's full intent:** KI-242 (dev builds have no distribution
channel — nothing publishes a `-dev-<sha>` wheel for an internal host to pull). Requirement "a dev
build of a container would take the latest cli-extended (release or dev build)" cannot be satisfied
for the *dev* half until KI-242 lands; the *release* half can.

**Close when.** (1) `[versions.targets]` can name a published WHEEL release as a source and store a
digest-resolved `resolved` block; (2) `release_image.py` passes the resolved URL+digest to the
Dockerfile's build args with no hand-edited URL in the Dockerfile; (3) a release build refuses a
`dev-build`-regime pin (already true) and a dev build may take either (needs KI-242); (4) the built
image records the installed wheel digest in a label a later resolve can read.

**Interim, and it is DELIBERATE not to take it now.** A local re-tag is possible today:
`tester-unified/build-image.sh --cli-extended-resolve local --cli-extended-wheel-sha256
47ee68abf26ba418dde8122db9a87dc1ed1a3e318128c27b75de903f6b51353f`. It is NOT taken yet because
`tester-*` is the SUBSTRATE every project's lanes run on: moving it changes what the whole estate
tests against, simultaneously, and the peer confirmed nothing stalls on it. That is a deliberate
step, not a drive-by — and it is not a reason to hand-pin again.

## KI-251 - tester-unified's suite has TWO environment-dependent reds that reproduce on an unmodified HEAD

**Status:** FIXED (2026-12-22; commits `8e45ae1c5`, `508615b26`, `9a2b2851b`). Both found while bumping the cli-extended pin; **neither is caused by
that change** — proven by running both tests against the unmodified `HEAD` checkout, where they fail
identically. Filed because a substrate tree's suite must be trusted before it is used to judge a
substrate change, and at 2 failed / 579 passed it cannot be read as "the pin is bad".

**How the false attribution was avoided.** The full suite reported `2 failed, 579 passed`, exited
through `| tail` (which masked pytest's status as exit 0), and the pin's own assertions passed when
run directly. Re-running the two failures with `git show HEAD:...` restored over my working copies
produced **the same two failures** (101.30s, both deselected the rest). That is the control, and
without it the honest reading would have been "my pin broke the image".

**Defect 1 — `test_run_gate_host_environment_names_tester_base_and_no_lane_runs_there`.**
The test globs every `**/run-gate.toml` in the checkout (excluding `.worktrees`, `node_modules`,
`fixtures`, `.run-gate`) and `tomllib.loads` each one. One archived scratch tree is not valid TOML:
`artifacts/worktree-archive-20261104/r2-rejudge-source-20261029/run-gate-project/.assay/r2-rejudge-pilot-tmp/test_pipeline_delegates_lane_p0/proj/run-gate.toml`
raises `TOMLDecodeError: Expected '=' after a key in a key/value pair (at line 1, column 5)`.
A repository-wide scan walks `artifacts/`, which the exclusion set does not name, so any archived
fixture left in the checkout turns the lane red for everyone. **The scan is correct in intent and
under-bounded in scope:** either add `artifacts` to the exclusion set (it holds archived
worktrees and never a live config) or make the scan report a PARSE failure as its own error
naming the file, rather than a bare `TOMLDecodeError`. The second is better: a vacuous-pass guard
exists already, but an unparseable file currently reads as "the config is bad" when the truth is
"the scan crossed into a scratch tree".

**Defect 2 — `test_dockerfile_copies_every_cmru_wheel_input_before_build`.**
`ValueError: unaccounted COPY output /src/cmru/ciu.env enters a wheel package tree`. The
`COPY cmru/ /src/cmru/` instruction (`Dockerfile:366`) copies the whole tree, and `cmru/ciu.env`
present in the checkout is an **untracked, gitignored** file (`.gitignore:216` `ciu.env`) dated
2026-06-16. The check enumerates COMMITTED context files, so an ordinary local `ciu.env` — a
working artifact no one commits — makes the check see an unaccounted output. **This is the real
defect of the two:** the tree must be judgeable from a working checkout, and a gitignored file
that exists locally is normal. Either the COPY should be narrowed to the tracked inputs, or the
accounting must ignore gitignored paths the way it already ignores untracked ones. Right now the
result depends on whether the developer has run `ciu` in that directory — the worst kind of
environment dependence, because it is invisible in CI and red locally.

**Close when.** Both tests pass in a working checkout that has (a) an archived worktree under
`artifacts/` and (b) a local, gitignored `cmru/ciu.env` present — i.e. the two conditions that
make them fail today.

**Resolution (2026-12-22).** Defect 2 **is** KI-252: the accounting test was right about Docker and
wrong about nothing, so it was left untouched and the BUILD CONTEXT was fixed (see KI-252). Defect 1
is fixed in two parts: the scan no longer enters the trees that hold output rather than policy
(`artifacts/` joins `.worktrees`, `.run-gate`, `fixtures`, `node_modules` in
`_RUN_GATE_CONFIG_SCAN_EXCLUDED_PARTS`), and `_run_gate_config_host_environment_users` turns a read or
parse failure into a `ValueError` that NAMES the file. Both are needed: the exclusion alone leaves the
next genuinely broken live config path-less, the naming alone leaves the scan parsing an archive.

**Witnesses.** New `test_run_gate_config_scan_excludes_archived_output_trees_but_keeps_real_configs`
and `test_run_gate_config_parse_failure_names_the_file`; mutants run against them — dropping
`"artifacts"` from the exclusion set → 1 failed, replacing the named `ValueError` with the bare
`tomllib` pass-through → 1 failed. Removing the KI-252 `.dockerignore` rules with a local
`cmru/ciu.env` present → 8 failed, which is defect 2 red again.

**Close condition, measured.** With an archived invalid `run-gate.toml` under `artifacts/` (19 bytes of
`not valid TOML = =`) AND a local gitignored `cmru/ciu.env` (plus `cmru/logs/` and `cmru/evidence/`
files) created in the checkout: `590 passed in 116.51s`, `PYTEST_RC=0`. With those scratch conditions
removed: `590 passed in 107.70s`, `PYTEST_RC=0`. Both runs captured to a file, never read through a
pipe. The scratch files were deleted afterwards; they were created only to prove the close condition.

---

## KI-252 - the tester-unified image SHIPS the checkout's gitignored local files (4 `ciu.env`, 87 release logs, 20 evidence files)

**Status:** FIXED (2026-12-22; commits `8e45ae1c5`, `9a2b2851b`). Found while checking whether KI-251's defect 2 was a test artefact.
**It is not.** Measured inside a real built image, not inferred from the Dockerfile text.

**CORRECTION TO KI-251 DEFECT 2.** KI-251 called it "the worst kind of environment dependence …
invisible in CI and red locally", which framed it as a TEST defect. The test is **right about
Docker**: `_copy_source_context_entries` (`tests/test_tester_unified_image.py:2530`) expands a COPY
source "over entries surviving .dockerignore" and walks the REAL filesystem, which is exactly what
`docker build` does. What is wrong is the other half — `_expected_context_copy_destinations`
(`:2367`) filters expected outputs to `_git_tree_context_paths()` (`:2380`, `git ls-tree -r HEAD`),
i.e. the COMMITTED set. So the check compares "what Docker will copy" against "what git tracks",
and the gap it reports is a genuine contracted-file-name leak, not a modelling artefact. A
gitignore-aware expectation would make it green and leave the image leaking. KI-251's defect 2
should be re-read as a symptom of this ticket, not solved on its own.

**ROOT CAUSE — a whitelist admits a directory WHOLESALE, and `.dockerignore` never consults
`.gitignore`.** Root `.dockerignore:7-9` is `*` then `!ciu`, `!cmru`, `!assay`, `!topos`,
`!nyxloom`. `grep -n 'ciu.env' .dockerignore` → **no rule at all**. `Dockerfile:365-369` then does
`COPY ciu/ cmru/ assay/ topos/ nyxloom/ /src/<name>/`. `Dockerfile:346` removes those trees before
the COPY, and **nothing removes them afterwards** — so whatever the COPY took stays in the final
layer.

**MEASURED in `tester-unified:local`** (`docker run --rm --entrypoint=/bin/sh …`), not by reading
the Dockerfile:
- `/src/cmru/ciu.env` **PRESENT, 2,125 B** — as are `/src/ciu/ciu.env` 2,310 B, `/src/topos/ciu.env`
  2,485 B, `/src/nyxloom/ciu.env` 2,574 B. All four are gitignored (`.gitignore:216` `ciu.env`) and
  generated per host by `ciu env generate`. `assay/ciu.env` is absent only because that checkout
  happens to have none.
- `/src/cmru/logs` **87 files** and `/src/cmru/evidence` **20 files** — gitignored by
  `.gitignore:383` (`**/logs/`) and `:385` (`**/evidence/`), and `.dockerignore` has no rule for
  either. Their mtimes are the HOST's (logs Oct 27, evidence Sep 26), which proves they were copied
  rather than produced in-image.
- **Not** copied, and correctly so: `/src/cmru/build` (50 files) and `/src/cmru/cmru.egg-info`
  (6 files) carry mtime `Dec 17 12:19` = the image build time. They are `pip wheel` byproducts
  created inside the image, and `.dockerignore:121` `**/build` + `:123` `**/*.egg-info` already
  exclude the host copies. Do not "fix" these; check the mtime before calling a directory copied.

**SECRET EXPOSURE — nil today, latent by design.** `cmru/ciu.env` carries the key names
`PUBLIC_TLS_KEY_PEM` and `PUBLIC_TLS_CRT_PEM`. On this host both values are **empty** (`value_bytes=2`,
i.e. `""`), and `grep -c -- '-----BEGIN'` is 0 in all four files, so **no key material is in the
image now**. But `ciu.env` is generated per host, so any machine where those keys are populated
would bake them into a **published** image. `PUBLIC_IP` (16 B) and `PUBLIC_FQDN` (23 B) are real
values and are already in it.

**BLAST RADIUS — published clean TODAY, but the NEXT release build would ship it.**
`tester-unified/cmru.toml` declares `artifacts = ["oci-image"]` and a `[steps.push]`, and
`scripts/release_image.py:28` targets `ghcr.io/volkb79-2/tester-unified`. I verified the PUBLISHED
image directly (`docker pull`, then `docker run --rm --entrypoint=/bin/sh`): at
`ghcr.io/volkb79-2/tester-unified:latest` **all four `ciu.env` are ABSENT and `cmru/logs` +
`cmru/evidence` are 0 files** — it is clean. The reason is its age, not a guarantee:
`docker image inspect` says that image was created **2026-12-14T06:48:54Z**, while
`tester-unified:local` was created **2026-12-17T13:20:04Z**, and `/src/cmru` holds **201 files
published vs 311 local**. The 110-file difference is precisely the gitignored classes
(87 logs + 20 evidence + 1 `ciu.env` + 2 more). So the published image simply predates those local
files: it was built from a checkout where they did not exist. **A release build run from THIS
checkout today would push them to GHCR.** `build-image.sh:303-309` builds with `"$repo_root"` as
the context and `release_image.py:113 build()` shells out to exactly that script, so there is no
second context path that would save it.

The **wheel is clean** — `cmru/pyproject.toml` packages `where = ["src",
"../libraries/worktree/src"]`, so `/src/cmru/ciu.env` is outside the package tree. This is an
IMAGE-layer leak only, and it is one release build away from being published.
`grep -rn 'COPY ciu/ |COPY cmru/ |COPY topos/ |COPY nyxloom/ |COPY assay/ ' --include=Dockerfile`
finds these five lines and **no other root-context builder**, so the fix is confined to
`tester-unified/`.

**Fix direction (implementer's choice, both are defensible).** Either exclude the classes in
`.dockerignore` (`ciu.env`, `**/ciu.env`, `**/logs`, `**/evidence` — note `**/logs` must not be
global if another root-context build ever needs one), or narrow the five COPYs to what cmru's wheel
truly needs. Whichever lands, the accounting must become `.dockerignore`-aware on BOTH sides: a
check that pairs "what survives .dockerignore" with "what is committed" will keep reporting this
class forever, and one that pairs it with itself will go green while the image still leaks.

**Close when.** `find /src -name ciu.env` is empty alongside `find /src -path '*logs*' -o -path
'*evidence*'` in a freshly built image, AND the accounting test agrees with a real COPY over the
same ignore rules — verified by building, not by reading the Dockerfile.

**Not mine to fix:** I am the cmru project controller; `tester-unified/Dockerfile` and
`.dockerignore` are shipped substrate and go to a job.

**Resolution (2026-12-22).** The fix is the `.dockerignore` one (option a): the class rules
`**/ciu.env`, `**/logs`, `**/evidence`, beside the existing `**/artifacts` precedent. The five
whole-tree COPYs were NOT narrowed — the rule is the class, not a per-file list, so a file that does
not exist yet is excluded too.

**Proven by building, not by reading the Dockerfile.** `tester-unified:ki252-proof` was built
2026-12-22T15:12Z (`--no-cache`, `--base-image tester-base:local`, `--run-gate-published latest`)
with a scratch copy of exactly the leaked classes present in the checkout (`cmru/ciu.env`,
`cmru/logs/scratch.log`, `cmru/evidence/scratch.md`):

```
docker run --rm --entrypoint=/bin/sh tester-unified:ki252-proof -c \
  'find /src -name ciu.env; echo "---"; for d in logs evidence; do echo "/src/cmru/$d files=$(find /src/cmru/$d -type f 2>/dev/null | wc -l)"; done'
---
/src/cmru/logs files=0
/src/cmru/evidence files=0
```

`find /src -path '*evidence*'` finds only three committed modules (`nyxloom/product_evidence.py`,
`assay/tools/pilot_r2_evidence.py`, `assay_analysis/evidence.py`), and `/src/cmru` holds 152 files
against 311 in the leaking `local` image — the 110-file difference was the gitignored classes. The
in-image byproducts named above are untouched and still carry the build's mtime.

**Committed files the rules also hide, and why that is safe (corrected 2026-12-22).** The first
comment claimed "none is a wheel or gate input" without measuring the committed side. Measured
against `git ls-tree -r HEAD` as the delta the three rules add beside the whitelist: `**/ciu.env` →
0 committed paths, `**/logs` → 0, `**/evidence` → **190** (139 under `assay/docs/` — its
`docs/evidence` plus the `docs/rust-r0` and `docs/rust-r3a` evidence trees — and 51 under
`cmru/docs/evidence`). Those are `docs/` records, not package data
(`assay/pyproject.toml:54` packages `src`, `analysis/src`, `../libraries/cowtree/src`; cmru packages
`src` plus `../libraries/worktree/src`), and `assay/tools/replay_pilot.py:310` reads
`<worktree>/cmru/docs/evidence` from the BOUND worktree via `PYTHONPATH`, never from `/src`. So the
exclusion cannot change a wheel or a gate input. Checked for other root-context consumers:
`grep --include=Dockerfile` finds the whole-tree roots only in `tester-unified/Dockerfile:365-369`
(`nyxloomd` copies its pyproject and `src` only), and `cgprofile/Dockerfile:82`'s `COPY docs/` runs
from cgprofile's own subdirectory context, which this file does not govern.

**The accounting was already `.dockerignore`-aware on both sides** (measured, not assumed):
`_expected_context_copy_destinations` (`tests/test_tester_unified_image.py:2380`, whose
`_copy_source_context_entries` call is at `:2393`) and `_copy_spec_outputs` (`:2514`, through
`_cached_default_copy_source_context_entries` at `:2532`), so one context fix reconciles the pair and
no test change was needed. The published image stays clean for the same reason plus the new rule.

## KI-253 - the release gate's watchdog kills a HEALTHY assay lane at 1800 s, while the lane's own budget says it normally needs ~1930 s and its output never reaches the console

**Status:** **FIXED at `3acd58da3`** (2026-12-31, `cmru250-gate`), with the config half from
2026-12-22 at `ae320a297` (attempt 6: `5/5` lanes PASS, tag `cmru-v8.2.2` -> `f608a81b7`). The structural
half is now implemented: a step's optional `progress_paths` reaches `procio.run_streaming`, and
`run_release_gate.py` appends only observed nested-lane progress growth (plus lane start/end) to the
declared `.assay/progress-release-gate.jsonl`; no timer heartbeat is written. Witnesses:
`cmru/tests/test_runner_progress_paths.py::test_declared_progress_path_growth_keeps_a_silent_step_alive`,
`::test_hung_step_with_a_static_declared_progress_path_is_still_killed`,
`::test_step_progress_paths_refuse_invalid_values`;
`cmru/tests/test_release_gate.py::test_lane_progress_forwarder_writes_only_when_the_nested_file_grows`,
`::test_invoke_lane_forwards_real_nested_progress_growth_to_the_source_project`,
`::test_cmru_run_tests_declares_the_release_gate_progress_file`.
Filed 2026-12-22 from attempt 5 (`cmru-release-20261222_170558-cmru-6dzwgf`, snapshot `5b29875b33c4`,
candidate `4e4cbfbc0`); that attempt created no tag and its candidate is retained for retirement.

**PROOF THE DIAGNOSIS WAS RIGHT, measured on the fix (attempt 6):** the baseline emitted
`command_finished` at **1187 s**, `coverage_parsed` at **1187.8 s**, then `canary_attempt` -> lane PASS.
Attempt 5 died at 1800 s still inside `command_running`. So the healthy baseline is ~19.8 min and the old
1800 s silence bound sat **under** it: the lane was being killed for being slow, not for failing. The
config half is what carried 8.2.2 to completion.

**SYMPTOM.** `cmru release` ends with:

```
[ERROR] 'run-gate' produced no output for 1800s (default runner.no_progress_timeout_seconds = 1800);
        last output line: assay: no judge_provenance recorded -- ...
```

That last line is emitted at **17:12:36**, before the lane's baseline command started. The kill is a
watchdog firing on **console silence**, and it fired while the lane container was at **86-92% CPU**
changing nothing about the console. `RELEASE_RC=1`, `coverage.json` was never written, so pytest never
finished. The three preceding lanes passed (`release-preconditions` 556 passed in 199.55s, `ref-probe`,
`installed-wheel-live`).

**ROOT CAUSE — the watchdog's information source DOES NOT CARRY THE LANE'S OUTPUT.**
1. **assay captures the lane command's output and never forwards it:** `assay/src/assay/runner.py:451-452`
   spawns every lane command with `stdout=subprocess.PIPE, stderr=subprocess.PIPE`, read to completion.
   Nothing the lane's pytest writes reaches run-gate's stdout, which is what cmru's watchdog watches.
2. **assay's own progress stream is a PURE TIME TICK.** `assay/src/assay/cli.py:721` documents
   `--progress-heartbeat` as "a pure time-based tick: it never reads the child's output, counts bytes,
   or knows anything about the tool being run". So the 60 s heartbeat file WAS fresh during the run
   (`command_running phase:baseline elapsed_s=1380` at 17:36:32) — and would have looked exactly as
   fresh over a **dead** child. It is not evidence of liveness, and it is not consumable by cmru
   anyway: `cmru/run-tests.log` shows `run-gate: effective per-attempt bound ... no stall_timeout is
   declared, so its progress file is watched` — a DIFFERENT watchdog, which is why run-gate did not
   fire.
3. **cmru's watchdog has a `progress_paths` seam and passes it EMPTY:** `cmru/src/cmru/runner.py:493`
   `progress_paths=()`. Every step therefore progresses only on stdout lines.

**THE DECISIVE COMPARISON — the watchdog is below the lane's documented normal runtime.**
`cmru/assay.toml:44-47` states the budget's own rationale: the baseline measured **lane-elapsed 901 s**
(pytest 842 s + 59 s snapshot), one canary attempt is `~1020 s`, "so the lane needs **~1930 s** (~32 min)
at the observed load", and `budget = "50m"`. cmru's watchdog fires at **1800 s** of console silence —
**130 s SHORTER than the documented normal**, and far shorter than the 50 m the lane declares it needs.
A watchdog set below the normal runtime of the thing it watches is a guaranteed false kill, not a
contention-sensitive one. It did not fire in earlier attempts only because those failed earlier for a
different reason.

**WHY THIS IS THE SAME FAMILY AS THE `EXEC_FAILED` ATTEMPT.** Attempt 4 (`...163730-cmru-eeb4ar`) ended
`assay: ERROR/EXEC_FAILED (exit 2)` naming **no test**; the exact argv re-run in that same snapshot did
not reproduce. Both are "the reviewer tried to judge a lane and could not say WHAT it saw", because both
share cause 1: the lane's output does not cross this boundary. The operator's instruction (2026-12-22)
is to file this rather than retry it — a release gate that fails without naming an assertion is a defect
in its own right.

**FALSIFIED ALONG THE WAY (do not repeat).** "pytest buffers its progress dots under a non-TTY pipe" is
**FALSE** and was measured: a 2 s test captured to a plain file wrote **679 B at 1.0 s, mid-run**, and
777 B at the end. pytest flushes incrementally. The silence is created by assay's PIPE capture, not by
pytest's buffering.

**REMEDY (needs a decision, because the cheap half is in `cmru/src`, which carries an R2 obligation).**
- **cmru-side (no released-source change):** declare the step's period to fit the declared lane budget.
  `no_progress_timeout_seconds` is read from `steps.<step>.no_progress_timeout_seconds`, else
  `[runner] no_progress_timeout_seconds`, else the 1800 s default (`runner.py:223-235`); both are
  VALIDATED config keys (`config.py:1437-1440`, `:1518-1522`). The `run-tests` step declares none
  (`cmru/cmru.toml:40-47`), so it silently takes the default. **This is the half that unblocks the
  release**, and it is config, not `cmru/src`.
- **structural (needs `cmru/src`, therefore an R2):** pass the lane's `--progress` file (or run-gate's
  own) through `progress_paths` so a step progresses on real work rather than console lines;
  alternatively have run-gate stream the lane's tail. Either makes the watchdog able to tell "working"
  from "hung".

**ACCEPTANCE.** A test that runs a step which is silent on stdout but demonstrably alive (a declared
progress path that grows, or a lane at CPU) must NOT be killed at the period; and a genuinely hung step
must still be killed, with the tree, at the declared period. The period must be >= the lane budget it
encloses, enforced by `tests/test_gate_budgets.py`, which already keeps the exact lane pairing.

## KI-254 - a READ-ONLY `cmru release --dry-run` takes the EXCLUSIVE release lock, so a precondition probe cannot run while any release is live

**Status:** **FIXED at `f8e134cd7`** (2026-12-31, `cmru250-tests`). Shape 1 could not be applied as a
literal move: there is no separate dry-run planning path above `release_lock` -- the launch,
workspace creation/removal and child run are one interleaved block, and dry-run is a mode of that
same transaction lifecycle. The launcher now uses `contextlib.nullcontext()` as the lock scope
when `vargs.dry_run` is true and `transaction.release_lock(transaction_root)` otherwise, so
dry-run never acquires the lock while a real release still fails closed with exit 4. Witnesses:
`cmru/tests/test_cli_release_dry_run_lock.py::test_release_dry_run_plans_while_the_exclusive_release_lock_is_held`
and `::test_real_release_still_refuses_while_the_exclusive_lock_is_held`; existing lock-refusal
coverage is unchanged.

**SYMPTOM.** With one release running, a read-only probe refused:

```
[INFO] Release handler preconditions: PASS (ciu).
[ERROR] Another cmru release transaction is already running.
```

`--dry-run` writes nothing, allocates no candidate and creates no tag, yet it refuses with the exit-4
lock refusal. The caller cannot re-check preconditions while anyone else releases, which is precisely
the window in which a precondition probe is wanted.

**ROOT CAUSE — the lock is taken BEFORE the dry-run branch.** `cmru/src/cmru/cli.py:7871` opens
`with transaction.release_lock(transaction_root):` unconditionally; the `if not vargs.dry_run:` guard is
at line ~7845, i.e. INSIDE that block. `transaction.release_lock` (`transaction.py:449-465`) takes
`fcntl.LOCK_EX | fcntl.LOCK_NB` on `<common-dir>/cmru-release.lock` and raises `ReleaseLockHeld`
(exit 4) on `BlockingIOError`. So the exclusive lock is held by a planning-only invocation.

**WHY IT IS A DEFECT AND NOT CONSERVATISM.** The lock exists to serialize MUTATING transactions
("Serialize local release transactions", `:449`). A `--dry-run` cannot race a real transaction for
anything the lock protects: it reads config, resolves a version, and prints a plan. The one thing it
could observe mid-release is a moving `origin/main`, and the code already handles a moved main on its
own terms (`gate_snapshot.py:504` "main may advance normally, but must remain a fast-forward"), so
that is not a reason to exclude it.

**REMEDY (two shapes; the second is the better one).**
1. Move the `dry_run` planning path ABOVE `release_lock`, so a dry-run never acquires it. This is the
   minimal fix and matches "read-only verbs are safe to run any time" in the CLI skill.
2. If a shared lock is preferred (to observe a consistent lock state), use `LOCK_SH` for `dry_run` and
   keep `LOCK_EX` for real transactions. Note `LOCK_SH` still blocks against a live `LOCK_EX`, so this
   shape only helps two concurrent dry-runs — worth stating so a later reader does not mistake it for
   fix 1.

**ACCEPTANCE.** A test that holds `release_lock` in one process must still let `release --dry-run`
return its plan (exit 0) in another, and must still refuse a real `release` with exit 4. Existing
coverage of the lock refusal (`test_cli_release_*`, `ReleaseLockHeld`) should be unchanged for the
mutating path — this ticket must not weaken it.

**NOT FIXED HERE.** 8.2.2 attempt 6 was in flight and the operator's route is a release, not a
refactor; the fix belongs with KI-253's structural follow-up because both touch the same release
control path and both owe an R2 (`cmru/src`).

## KI-255 - `cmru versions drift --target ID` validates the id but never narrows the check

**Status:** **FIXED at `28c0655fa`** (2026-12-31, `cmru250-tests`). The loop in
`cmru/src/cmru/versions.py:_versions_drift` skips an unselected target id after the
`isinstance(declaration, dict)` guard. Witness tests are in
`cmru/tests/test_versions_github_release.py`:
`test_drift_target_selection_checks_only_the_requested_matching_target`,
`test_drift_target_selection_refuses_only_the_requested_drifted_target` and
`test_drift_target_selection_checks_the_union_and_leaves_others_unchecked` (each fails when the
`continue` is deleted). The `docs/cli-review.toml` row rationale is rewritten to the narrowing
contract and `cli-extended surface sync` was run (`docs/SPEC.md` regenerated).

**What is wrong.** `cmru versions drift` declares one option, `--target ID` ("TARGET ID to check
(not a project; projects are selected positionally); repeat to select the union",
`cmru/src/cmru/versions.py:3776`). The dispatcher computes the validated selection
(`versions.py:3847` `_selected_version_target_ids`) and passes it into `_versions_drift`
(`versions.py:3628`), whose signature accepts `target_ids` — and whose body never reads it: the
loop `for target_id, declaration in sorted(_project_local_versions(forge, name).items())`
(`versions.py:3641`) walks EVERY declared `github-release` target of the selected projects. So
`--target` does exactly one thing: refuse an unknown id (exit 2). It never restricts the
comparison.

**Why it matters (the "superset refusal" shape).** A caller who checks one pin, `--target
github-release.cli-extended`, still gets an exit-4 DRIFT for a sibling target they consciously
excluded — a false failure, and the refusal cannot be worked around except by fixing that other
target or dropping the flag. It also means the flag's own help text promises behaviour the code
does not have.

**Measured (2026-12-22, worktree `cmru250-20261222`, fake `docker` printing one label):** a
project config declaring `github-release.one` (label matches) and `github-release.two` (no label
in the image):
`cmru versions drift --image tester-unified:local --target github-release.one` printed
`MATCH demo/github-release.one` AND `DRIFT demo/github-release.two`, and exited 4. Without
`--target` the same two lines appear. `--target github-release.unknown` exited 2 with the
unknown-id refusal, which is the only effect the flag currently has.

**Fix.** Skip unselected ids in the loop, after the `isinstance(declaration, dict)` guard:

```python
        for target_id, declaration in sorted(_project_local_versions(forge, name).items()):
            if target_ids is not None and target_id not in target_ids:
                continue
```

Then the three "nothing was checked" paths keep their meaning: an EMPTY selection (every
selected id turned out to declare no `github-release` table, no `label`, or no resolved
`sha256`) must still exit 2, never 0.

**Tests owed with it.** In `cmru/tests/test_versions_github_release.py` (the module that carries
KI-250's witnesses — it has no `--target` case today): (1) with two declared targets and an image
carrying only the first label, `--target <first>` exits 0 and prints no `DRIFT` line for the
second; (2) `--target <second>` exits 4 and prints no line for the first; (3) both ids together
check both. Each must FAIL if the `continue` is deleted.

**ACCEPTANCE.** `cmru/full-tests` green at the fixed head, the three tests above present, and the
`docs/cli-review.toml` row for
`case:route:entrypoint:cmru/versions/drift/option-spelling/option:route:entrypoint:cmru/versions/drift/--target/--target`
rewritten from its KI-255 interim wording ("validated, not applied") to the narrowing contract —
`cli-extended surface check` green after `surface sync`.

## KI-256 - a `github-release` target cannot be declared without an image `label`, which makes one drift branch unreachable

**Status:** **FIXED IN THIS BRANCH** (`cmru250-resolver`), 2026-12-22. Found by the cmru250 successor's
fixture check (the shipped loader, not a test). The cmru250 controller chose option A below
(make `label` optional) explicitly, which is the `cmru/src` decision this item deferred to it.

**What is wrong.** `version_config._source` requires `label` whenever a `github-release` source table
is declared (`cmru/src/cmru/version_config.py:255` `_nonempty(raw.get("label"), …)` reached for
`allow_partial=False`, the ordinary config load). Measured with the shipped loader:
a target table without `label` raises
`effective [versions].targets.<id>.github-release.label must be a non-empty string`. So the source
kind can only describe a wheel that SOME image installs. A wheel meant for a venv-only consumer
(`auto_install`/`remote_rollout` without an image) has no label to give and cannot be declared.

**Why the two halves disagreed (before the fix).** `_versions_drift` (`cmru/src/cmru/versions.py:3636-3644`) explicitly
SKIPS a table with no `label` and prints "its github-release table declares no `label`, so there
is no image label to compare" — a branch that no configuration can ever reach, which is dead
evidence: a reader believes the verb tolerates the shape the schema forbids.

**Fix (either, and they are exclusive).** Make `label` optional on a `github-release` source (then
the SKIPPED branch is live and a venv-only wheel is declarable), or delete the branch and say in
`docs/SPEC.md` that an image label is part of what this source kind means. The first is the
smaller contract: `_versions_drift` was written expecting it.

**Tests owed with it.** With `label` optional: a declared target without `label` must load, and
`cmru versions drift` must print the SKIPPED line for it and still exit 2 when nothing else is
checkable (that is `tests/test_versions_github_release.py::test_drift_refuses_an_empty_check_rather_than_passing_it`,
which today can only construct the no-record shape). With the branch deleted: the same test loses
its SKIPPED-line half and the SPEC row records the label as required.

## KI-257 - an r2 SHARD cannot name its own evidence or state path, so two shards in one checkout (and every remote shard) overwrite it

**Status:** **FIXED at `91b0f66fa`** (2026-12-31, `cmru250-gate`). The r2 lane prelude derives each shard's own
paths through `mutation_campaign.shard_evidence_paths` and declares the whole-campaign and K=0..7 of 8
evidence/progress paths in `artifacts`. Witnesses in `cmru/tools/test_mutation_campaign.py`:
`test_shard_evidence_paths_name_each_shard_and_keep_whole_campaign_names`,
`test_r2_lane_guard_runs_before_expensive_steps_and_forwards_only_a_shard`,
`test_r2_lane_prelude_derives_whole_and_shard_paths_from_the_real_helper`,
`test_r2_lane_declares_whole_and_every_shard_artifact_without_globbing`,
`test_two_local_shards_in_one_checkout_keep_distinct_complete_evidence`. Remote collection still
requires `--collect-store cmru/.assay` on every shard: `scripts/netcup/runner/remote-gate.py`'s
generic artifact filter is outside this change. Original record: measured 2026-12-22 by the cmru controller on a real 2+3+3 R2 campaign for
`1d0003a89`. **The campaign was cancelled after 16 minutes because of it** — the shards run correctly
and report PASS, but their evidence cannot be recombined, so the hours spent buy nothing.

**SYMPTOM.** Two distinct failures with one root cause.

1. *Two local shards in one worktree destroy each other's evidence.* `run-gate r2 --worktree W -- --
   shard 0/8` and `--shard 1/8` both write `.assay/mutation-cmru.json`, because the lane hardcodes
   `--evidence .assay/mutation-cmru.json` (`cmru/run-gate.toml`, `[lanes.r2] argv`). The last shard to
   finish wins; the first shard's results are gone. `mutation_campaign.py:1867-1868` then REJECTS the
   survivor as resume state for the other shard (`previous.get("shard") != shard_document`), so a
   re-run re-executes every candidate instead of reusing anything.
2. *Every remote shard discards its evidence.* `remote-gate.sh`/`remote-gate.py` run the lane inside a
   throwaway checkout that `job.sh:180-183` removes (`rm -rf "$CKDIR"`) on exit. Only the lane's
   declared `artifacts` are packed first, and `job.sh:874` filters them by
   `-name 'verdict*.json' -o -name '*progress*.jsonl' -o -name 'coverage*.json' -o -name '*.log' -o
   -name '*.xml'` — which **never matches `mutation-cmru.json`**. Measured: 0 of 40 historical r2 run
   directories carry it in `artifacts.tgz`.

**WHY IT IS SILENT.** Both shards report `PARTIAL shard K/8 complete; shard_outcome=passed` and the
lane verdict `PASS`. The campaign looks healthy right up to the merge, which then fails with
`--merge-shards 8 is missing shard(s): ...`. The single artifact that DOES survive,
`.assay/progress-mutation-cmru.jsonl`, carries per-candidate outcomes but is **not** what
`--merge-shards` consumes — so its presence is a decoy that makes a broken run look recoverable.

**REMEDY.** The lane must derive per-shard paths from the shard it was handed. `accepts_args = true`
means the lane OWNS its argv, so the fix is inside `cmru/run-gate.toml`'s r2 argv: parse
`--shard K/N` (it already runs `validate_r2_lane_args` for exactly this) and substitute
`--evidence .assay/mutation-cmru-shardKofN.json` and
`--progress .assay/progress-mutation-cmru-shardKofN.jsonl`; declare BOTH in the lane's `artifacts`
list so run-gate discloses them and remote-gate can pack them. When there is no `--shard`, keep today's
whole-campaign names unchanged.

**OPERATOR-FACING CONSEQUENCE (measured, not inferred).** A remote R2 needs
`--collect-store cmru/.assay` on EVERY shard, because that store is what preserves the evidence
before the checkout dies. Positive control: the 2026-12-16 campaign rendered `STORES=(cmru/.assay)`
and its six runs each produced a `assay-store.tgz` carrying `cmru/.assay/mutation-cmru.json`; my
first relaunch omitted the flag, rendered `STORES=()`, and `collect_stores()` returned immediately
(`job.sh:304`, `(( ${#STORES[@]} )) || return 0`). This is NOT documented as required anywhere a
caller would look, so the default spelling loses the campaign silently.

**ACCEPTANCE.** (1) Two `--shard K/8` lanes in ONE worktree produce two distinct, complete evidence
files. (2) A remote `--shard K/8` run packs its evidence without `--collect-store` being spelled, or
the requirement is refused loudly at launch instead of at merge. (3) A regression test drives both
local shards against one checkout and asserts both files exist with the correct `shard` document.

**NOT FIXED HERE.** `cmru/src` is untouched by this ticket (it is `run-gate.toml` + a test), but the
campaign in flight is the operator's R2 and the controller does not edit code; the fix belongs to an
implementer with the next R2.

## CMRU-7 — `cmru build` cannot complete for any project whose `run-tests` step calls a run-gate lane that REQUIRES a comparison base: the isolated snapshot worktree has no upstream, so the lane returns `NOT_RUN / reason no-base` and the build step exits 3

**State: FIX ROUND PENDING controller integration (head `68ba30d24` + docs update; earlier code fix `bb78946e0`; the earlier `dba686c14`/`4af402d9f` change did NOT meet acceptance and was BLOCKED in review). Follow-up nit round 2026-12-31 (`68ba30d24`): a dangling configured upstream warns and leaves the snapshot untracked instead of aborting the build, and the acceptance wording now separates the merely-not-ahead case from the no-usable-upstream cases.** Measured 2026-12-23 while producing a dev wheel for `nyxloom` (audit of session
`5c5f14c4`). Filed in cmru because the DEFECT is the build transaction's snapshot, not the lane and not
the project (operator-confirmed: not agctl/controller territory).

**Reproduced.**
```
$ cd nyxloom && cmru build
[INFO] Build source: checked-out commit 61e67476f199
[INFO] Build transaction … snapshot 61e67476f199 at .worktrees/cmru-build-…/nyxloom
[INFO] nyxloom: run-gate tester-unified
run-gate: lane 'tester-unified' delegates its comparison base; pass --base REF (worktree has no upstream)
run-gate: lane 'tester-unified' verdict NOT_RUN; reason no-base
[ERROR] step 'run-tests' of project 'nyxloom' failed (exit 3)
```
`nyxloom/cmru.toml [steps.run-tests]` runs `run-gate tester-unified` with no `--base`, which is correct
for an ordinary checkout (the worktree has an upstream). But the transaction builds inside a fresh
worktree with **no upstream tracking ref**, so run-gate has nothing to diff against and refuses. Every
project using the same `run-tests` idiom is affected; `cmru handler wheel-build` (the build step alone)
works, which is what let the audit proceed — but the DOCUMENTED command (`cmru build`, then deploy)
cannot produce an artifact.

**Fix shape.** In the build transaction, hand the lane its base explicitly. Options: (a) cmru gives
the snapshot worktree the source branch's **configured upstream ref** (what `@{upstream}` resolves to
in the ordinary checkout, for example `origin/main` while local `main` is ahead of it) via
`git branch --set-upstream-to` before running project steps — NOT the source branch itself, because
the snapshot's HEAD is that branch's tip, so tracking it makes `merge-base HEAD @{upstream}` equal
HEAD and assay refuses `NO_MEASUREMENT / BASE_IS_HEAD`; or (b) cmru passes `--base <snapshot-commit^>`
(or the declared project base) to any `run-tests` argv that invokes `run-gate`, so the lane judges
the built tree against its own parent. (a) is preferred: it fixes every step uniformly, not just
run-gate, and the lane's own `--base` semantics stay the caller's to spell.

**Acceptance.** `cmru build` completes for a project whose source branch tracks an upstream ahead of
which it is (e.g. nyxloom's branch tracking `origin/main` and ahead of it) from a clean snapshot,
producing a wheel in `dist/` and a lane verdict that is neither `NOT_RUN / no-base` nor
`NO_MEASUREMENT / BASE_IS_HEAD`. A source branch that is NOT ahead of its upstream legitimately has
no changed-line delta and needs an explicit `--base` (no warning is emitted for that case alone). A
detached HEAD, a source branch with no configured upstream or whose configured upstream ref does not
resolve to a commit, and `--from-origin-main` (whose snapshot equals fetched `origin/main`) have no
usable upstream and no changed-line delta; `cmru build` warns in those cases and they need an
explicit `--base`. A regression test drives the build over a real Git repo whose source branch is ahead of its
configured upstream and asserts the snapshot's `@{upstream}` and fork point match the source checkout's.
Positive control: at base `ede98b0b5` the snapshot has no upstream and fails with exit 3 at `run-tests`;
at `4af402d9f` it tracks the source branch itself and fails with `BASE_IS_HEAD` (exit 3).

**Operator-facing consequence.** Until this lands, "build a dev wheel and deploy it" — the operator's
own ask that CTL-158 targets — has no documented command that completes; the wheel must be built with
`cmru handler wheel-build` by hand.

**Resolution.** For a default HEAD build, `cmru build` now resolves the checked-out branch
(`local_head_branch`, which raises on Git failure rather than treating it as detached) and its
configured upstream ref (`local_branch_upstream_ref` via `git for-each-ref`), verifies that ref
resolves to a commit (`git rev-parse --verify --quiet <ref>^{commit}`; non-resolution is no usable
upstream, while another Git failure raises), and passes that ref to
`create_workspace(..., upstream_ref=...)`, which sets `git branch --set-upstream-to=<ref>` and rolls
the workspace back (including the `cmru-build-*` branch) if setting it fails. A detached HEAD source,
a branch with no configured upstream, or a branch whose configured upstream ref does not resolve to
a commit (for example a pruned remote-tracking ref whose branch config remains) warns that the
snapshot has no usable upstream and leaves it untracked instead of aborting the build; so does
`--from-origin-main`, which leaves the snapshot without an upstream because the snapshot is the
fetched `origin/main` itself and self-tracking would be `BASE_IS_HEAD`. In those cases lanes deriving
a comparison base from `@{upstream}` or a delta to `origin/main` need an explicit `--base`. Witnesses
in `cmru/tests/test_cmru7_build_upstream.py`:
`test_build_snapshot_inherits_source_upstream_and_fork_point`,
`test_build_snapshot_from_origin_main_warns_and_has_no_upstream`,
`test_build_source_branch_without_upstream_warns_and_sets_none`,
`test_build_detached_source_has_no_upstream_and_warns`,
`test_build_dangling_configured_upstream_warns_and_has_no_upstream`,
`test_local_head_branch_raises_on_git_failure`,
`test_local_branch_upstream_ref_raises_on_rev_parse_failure`,
`test_create_workspace_rolls_back_when_setting_upstream_fails`. Documented in `cmru/docs/SPEC.md`
(S3.5), `cmru/docs/CONSUMERS.md` and `cmru/CHANGES.md`. Follow-up nit round 2026-12-31
(`68ba30d24`): `local_branch_upstream_ref` verifies the configured ref resolves to a commit
(`rev-parse --verify --quiet <ref>^{commit}`), so a dangling configured upstream warns and leaves
the snapshot untracked rather than aborting the build (`test_build_dangling_configured_upstream_warns_and_has_no_upstream`),
while a Git failure raises (`test_local_branch_upstream_ref_raises_on_rev_parse_failure`).

## KI-258 - a major-line `versions.targets."oci.*"` constraint hides newer upstream major lines

**Status:** FIXED at `b18e1e770`; fix round at `f76f7c81b` (code + witnesses) and `3282bb8ac`
(docs). Filed 2026-12-25 by the nginx-mariadb consumer while declaring
the current major line as a cmru constraint. Witnesses in `cmru/tests/test_versions.py`:
`test_newer_line_note_outside_constraint_is_an_info_nudge_not_a_refusal`,
`test_newer_line_note_reports_an_age_ineligible_version_as_visible_not_yet_eligible`,
`test_newer_line_note_absent_on_newest_line_and_non_line_constraints`,
`test_quiet_suppresses_the_newer_line_console_note_but_the_json_report_keeps_it`,
`test_newer_line_note_ignores_a_pure_prerelease_listing`,
`test_newer_line_note_sees_newest_stable_on_a_later_listing_page`,
`test_newer_line_note_covers_expanded_caret_and_tilde_constraints`,
`test_resolve_emits_the_newer_line_note_for_an_age_ineligible_version`,
`test_preview_json_omits_newer_line_key_for_a_target_without_a_note`,
`test_newer_line_note_survives_an_interrupted_resolve_and_resume`. The fix round carries
`newer_line` through the resume-only cache (not `state()`), documents the one-note newest-wins
rule and the when-present JSON key, and adds those six witnesses. OCI is the
covered source. Note: `>=8.5.0,<9.0.0-0` includes `8.6.x` in SemVer, so an age-eligible `8.6.x`
selects `8.6.x` (pinned by the newest-line witness); the outside-constraint nudge is therefore
witnessed with a higher major (`9.0.0` under `<9.0.0-0`) and a higher minor past a declared
ceiling (`8.6.0` under `<8.6.0-0`).

**SYMPTOM.** A constraint naming the current major line (`>=8.5.0,<9.0.0-0`) tracks that line
forever. `cmru versions preview`/`resolve` picks the highest age-eligible version WITHIN the
constraint and emits nothing about a newer upstream major outside it. On 2026-12-25 the PHP target
`oci.php-fpm` (`>=8.5.0,<9.0.0-0`, image `docker.io/library/php`, tag `{version}-fpm-alpine`)
resolved `8.5.12`; the registry listing cmru itself scanned carried 8.6.0/8.6.1 as well (inside the
14-day age window that day, so not eligible yet, but a future 8.6.x would never be selected either).
The consumer who wrote the constraint to mean "the current major line" is never told the line moved.

**WHY IT MATTERS.** The operator rule (2026-12-25) is: declare the major line, let cmru choose the
version, do not hand-search Docker Hub. With no upstream-major report a line declared once stays
silent on later lines — a project can sit a major behind without any signal from the tool that owns
version selection.

**REQUESTED BEHAVIOUR.** When a target's constraint is a range on a major line and the registry
listing shows a newer stable version outside the constraint (a higher major, or a higher minor past
the declared ceiling), `cmru versions preview` and `resolve` emit an INFO-level note naming that
version and the declared constraint — alongside the existing age-window warnings, on stderr/console
and in the JSON report. It is a NUDGE, not a failure: the resolved version and exit status stay as
they are (the declaration is a constraint; the report only says a newer line exists).
`--quiet` suppresses it like other INFO; an age-ineligible newer version is reported as
"visible, not yet eligible" so the operator race against the 14-day window is visible rather than
silent.

**ACCEPTANCE.** A target constrained `>=8.5.0,<9.0.0-0` whose registry listing carries an eligible
8.6.x resolves 8.5.x unchanged AND prints/exposes the 8.6.x note with the constraint; the same with
an age-ineligible 8.6.x says so; a target already on the newest major emits no note; no existing
exit code changes.

**NOT FIXED HERE.** `cmru/src` is untouched by the nginx-mariadb consumer (the product change is
cmru's own, with code + tests + spec/docs in lockstep).
||||||| parent of 3ef710519 (docs(cmru): KI-255 -- `versions drift --target` is validated, not applied, and the docs say so (KI-250))

||||||| parent of 3f9f67f81 (test(cmru): wire the mismatched-sidecar case, and drop the fixture that cannot load (KI-250))

