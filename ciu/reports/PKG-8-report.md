# PKG-8 — CIU-249 carve (b)/(c): a stack's mode is a lifecycle fact, and a transition owns its residue

Package: `pkg8-mode-lifecycle-20261217` (implementer run) + `pkg8-successor-b-20261217`
(last mile: name and fix the ten red tests, gate, report). Stacked on PKG-6's tip
`40598434b`, no rebase and no merge of `main` (DEC-005). Scope: `ciu/` only.

Branch `ciu-pkg8-mode-lifecycle-20261217`, base `40598434b8e3af8dbd1ee4ef7a990bb9cd926c9c`:

| commit | what |
|---|---|
| `e3e4e75db` | feat(ciu): carve (b)/(c) — `src/ciu/mode_record.py` NEW, `src/ciu/engine.py`, `src/ciu/config_model.py`, 3 new test files |
| `2582eb6c2` | docs(ciu): the rule, the four-flow table, the reasoning |
| `6a568b827` | test(ciu): widen the shared pipeline double to accept keyword arguments |
| `ee0561e44` | test(ciu): script the failed-container-listing fake on stderr |
| `ee216ec68` | test(ciu): correct the ownership-warning needles to the product's words |
| `09c60ac2e` | test(ciu): make the ownership-count pin able to fail |
| `d29d85790` | test(ciu): read the scripted volume on every docker call |
| `dc90ffb056a` | test(ciu): self-review — correct the file:line pointers in the new test docstrings |

Every commit carries exactly one trailer, `Co-Authored-By: Codex deepseek-v4.1-flash
<noreply@openai.com>`, which is what `scripts/controller/lib.sh` `review_trailer` maps
the launch route (`deepseek-pi-volker`) to.

---

## 1 What the carve actually adds

Carve (a) made a mode *which files get rendered*. This carve makes the mode a lifecycle
fact. All product lines below are pre-existing-PKG-8 additions; none of them changed in
the last-mile work (the ten failures were all test-side, §2).

- **The record, per STACK** — `src/ciu/mode_record.py` (`RECORD_RELPATH =
  .ciu/mode-record.json`, `mode_record.py:56`): `last` + `completed`, and **only successes
  are ever written** (`record_success`, `mode_record.py:157`). A failed run records
  nothing and never erases an earlier completion. Scope is one stack, not the CIU root:
  two stacks of one root never share a file to race over.
- **Absence is not emptiness** — `_read` (`mode_record.py:79`) returns `None` only when
  the file does not exist; a present-but-unreadable record raises `ValueError` ("cannot
  read this stack's mode record"). Folding "I cannot read it" into "nothing completed"
  would silently re-enable a one-time install.
- **The refusal is a conjunction, not stored policy** — `repeat_refusal`
  (`mode_record.py:127`) fires only on `repeat == MODE_REFUSE`
  **and** a `completed` entry. The consumer's config holds policy
  (`config_model.py:1743-1744` `MODE_ALLOW`/`MODE_REFUSE`), the record holds facts, so
  relaxing `repeat` to `allow` stops the refusal immediately.
- **Where it refuses** — `engine.py:2933-2938`: resolved before the selection record,
  `ensure_workspace_network` and every Docker mutation, and exempt only for
  `--render-toml`/`--print-context` (inspection). `--dry-run` refuses: the command
  itself is the repeat.
- **A bare `ciu up` reports, never reselects** — `engine.py:2960-2968` reads the record
  through `_last_completed_mode` (`engine.py:4139`) and prints what last completed.
  Reselecting a completed `refuse` mode would re-run the install the refusal forbids.
- **The write happens after Compose SUCCESS and after the sweep** — `engine.py:3579-3610`
  (`record_success`; `ValueError` ⇒ WARNING only, so a corrupt record never breaks an
  `up` whose containers are already running, and the file is left intact so the next
  `refuse` attempt still refuses loudly).
- **Carve (c): a transition owns its residue** — `reconcile_mode_residue`
  (`engine.py:1288`), keyed on the compose PROJECT, called only on a real mode CHANGE
  (`engine.py:3582`); a stack with no record counts as a change, once. It skips
  `oneoff=True` (`ciu run`), skips services the new render still selects, leaves a
  foreign container RUNNING with a WARNING (`engine.py:1383-1391`, CIU-193 — shared
  deploy tags make that ordinary, CIU-104), and refuses everything indeterminate
  (listing `engine.py:1353-1357`, inspect, removal). One ownership rule, shared: `_labels_prove_ownership`
  (`engine.py:1158`) with the CIU-141 inspect-by-exact-full-ID helper
  `_inspect_exact_container` (`engine.py:1185`).
- **Lifetime** — `down` keeps the fact (it stops containers, it does not uninstall);
  `clean` and `up --reset` remove it via `reset_service`'s targets
  (`engine.py:1553`), one site for both.
- **Docs** — `docs/SPEC.md` (S7.12, S8.1), `docs/CONSUMERS.md` §29,
  `docs/DESIGN-GUIDE.md` (new section: why the record is not the policy),
  `README.md`, `CHANGES.md`; backlog `CIU-249` + `CIU-252` FIXED, `CIU-255` filed
  (multi-stack preflight collection).

---

## 2 The ten red tests — three causes, all test-side

The gate's first run was RED with `10 failed, 7092 passed` but its verdict JSON keeps only
the last 65 536 B of stdout, so it did not carry the failing NAMES. They were reproduced
locally in 4 s (§4), and the count matched exactly. The controller's earlier diagnosis
(one shared cause for all ten) was wrong; there are **three**, and two of them are three
separate defects inside one new test file.

### Cause 1 — a shared test double could not accept a keyword it is now passed (6 tests)

`test_ciu_249_mode_record.py`: `test_the_same_mode_runs_when_no_completion_fact_exists`,
`test_a_repeat_allow_mode_runs_even_after_it_completed`,
`test_a_mode_change_sweeps_the_previous_renders_residue`,
`test_re_running_the_same_mode_does_not_sweep`,
`test_a_failed_transition_is_never_recorded_as_completed`,
`test_a_corrupt_record_does_not_fail_an_up_that_already_started`.

One traceback line for all six: `TypeError:
_stub_native_pipeline.<locals>.<lambda>() got an unexpected keyword argument
'ciu_context'` at `src/ciu/engine.py:3299`.

What was wrong: step 12 calls `composefile.render_configfiles` with
`ciu_context=ciu_context` on one arm and without it on the other
(`engine.py:3298-3306`) — **both arms pre-existing in the base**, verified with
`git show 40598434b:ciu/src/ciu/engine.py | sed -n '3100,3125p'`. The arm chosen depends
on whether a mode was selected (`engine.py:2949-2950` sets `ciu_context["mode"]`). No
single-stack test had ever selected a mode, so `_stub_native_pipeline`'s positional-only
double (`test_ciu_engine_branch101.py:176`) had only ever seen the no-keyword arm —
CIU-249's mode-record tests are the first callers to reach the other one. **The product is
correct; the double was stale.** Fixed to `lambda *_args, **_kwargs: []` (`6a568b827`).

Measurement of the other positional doubles (the brief said "at least these two"; there
are **five**): `test_ciu_engine_direct99.py:73`, `test_ciu_engine_direct91.py:37` (throws
on purpose to stop at step 12), `test_ciu_engine_deeper18.py:58`,
`test_ciu_engine_luna_medium97.py:36`, `test_ciu_engine_up_dry_run_pin.py:45`. None of
those files selects a mode (no `mode=` anywhere in them) and each enters through
`main_execution` with no `ciu_context`, so every one of them can only reach the
no-keyword arm. **Left positional, deliberately** — widening them would be a change with
no reachable behaviour behind it.

### Cause 2 — the product and the test disagreed, and one pin was vacuous (3 tests)

All three in `test_ciu_249_mode_transition.py`, three separate defects.

**2a — the fake dropped its own third element** (`test_a_failed_container_listing_refuses`).
The test scripts `ps=(1, "", "daemon unreachable\n")`, the product formats the refusal
tail from `listed.stderr` (`engine.py:1353-1357`), but the double built
`CompletedProcess(argv, ps[0], ps[1], "")` — scripted text landed on **stdout**, stderr
was always empty, and `ps[2]` was never read at all. The product emitted
`... for a mode transition: ` with nothing after it and the regex could not match.
Fixed the fake to report the scripted text on stderr, where a failed `docker ps` really
writes it, and to consume `ps[2]` (`ee0561e44`); the assertion is unchanged — it was
testing the product correctly.

**2b — two assertions used the wrong verb.** The product says `its Docker labels do not
prove it belongs to this checkout (CIU-193)` (`engine.py:1386`); the tests at `:275` and
`:298` searched for `does not prove`, which `do not` can never match. The product text is
CIU-249's own (absent in `40598434b`) and its English is right, so the **needles** were
corrected, not the product (`ee216ec68`).

**2c — the pin that mattered: a vacuous negative.** `:316` asserted
`capsys.readouterr().out.count("does not prove it belongs") == 0` in the POSITIVE test.
Being unable to match the product's words, that count is 0 whatever the sweep does, so the
assertion could not fail and proved nothing — the §6 anti-pattern inside this package's
own tests. Corrected to the product's needle and proven able to fail (`09c60ac2e`, both
runs in §5).

### Cause 3 — the fake's re-list could never empty (1 test)

`test_ciu_249_mode_clean_backstop.py::test_clean_alone_removes_a_modes_volumes_with_no_transition_run`,
failing `assert survivors == []` at `:118` with the survivor being the volume it had just
"removed".

Which side is wrong, and how I know it is the fake: `_remove_project_volumes`
(`deploy.py:6574`) LISTS, removes, then **RE-LISTS** (`deploy.py:6602-6604`) and returns
the survivors; `_project_volumes_to_remove` (`deploy.py:6557`) runs both passes again on
that second listing; both passes query docker fresh on every invocation
(`_list_project_volumes` `deploy.py:6472`, `_list_stack_project_volumes`
`deploy.py:6509`) — there is no product-side caching, so a correct removal genuinely
empties the re-list. The fake captured `volume = states["volume"]` **once at closure
creation**, so the `rm` that mutated `states["volume"]` never reached its own binding and
the re-list answered with the volume it had already deleted. First label listing reported
the volume ✓, simulated removal succeeded ✓, only the closure was stale ⇒ **fake bug, not a
CIU-43-class product defect** (which is why I did not widen anything). Fixed by reading
`states["volume"]` on every call (`d29d85790`).

---

## 3 Witnesses, each with its negative half

`test_ciu_249_mode_record.py` (19 tests; the record/refusal/report/write contracts):

| positive | negative half |
|---|---|
| `test_a_completed_refuse_mode_refuses_naming_the_mode_and_ciu_down` | `test_no_completion_fact_or_an_allow_declaration_is_not_refused` (the conjunction: fact ∧ `refuse`) |
| `test_a_completed_refuse_mode_refuses_before_any_compose_start` | `test_render_only_paths_do_not_refuse_a_completed_mode` (`--render-toml`/`--print-context` exempt) |
| `test_the_same_mode_runs_when_no_completion_fact_exists` | `test_a_repeat_allow_mode_runs_even_after_it_completed` |
| `test_a_mode_change_sweeps_the_previous_renders_residue` | `test_re_running_the_same_mode_does_not_sweep` |
| `test_a_bare_up_reports_the_recorded_mode_without_selecting_it` | `test_a_corrupt_record_only_warns_on_a_bare_up` (report warns, does not fail) |
| `test_a_failed_transition_is_never_recorded_as_completed` | `test_a_corrupt_record_does_not_fail_an_up_that_already_started` |
| `test_a_reset_uninstalls_the_mode_fact` | `test_clear_reports_whether_a_record_was_removed` |
| `test_the_record_keeps_an_earlier_completion_when_a_later_mode_completes` | `test_a_malformed_record_is_indeterminate_not_absent` / `test_a_record_that_cannot_be_read_at_all_is_indeterminate` (absence ≠ indeterminacy) |
| `test_recording_over_a_malformed_record_refuses_instead_of_erasing_it` | `test_the_record_is_per_stack_not_per_root` |

`test_ciu_249_mode_transition.py` (20 tests; the sweep). Every refusal has its
"does nothing" sibling, and every positive has its negative:

| positive | negative half |
|---|---|
| `test_this_checkouts_service_the_new_render_dropped_is_removed` (by exact full ID) | `test_another_checkouts_container_is_reported_and_left_running`, `test_a_managed_checkout_refuses_a_container_of_another_instance` (same project + same service, other checkout ⇒ reported, left running, no `rm`) |
| `test_a_managed_checkout_owns_a_container_carrying_its_ownership_labels` | the same two, via the labelled (managed-worktree) rule |
| — | `test_a_ciu_run_one_shot_is_never_touched` (`oneoff=True` skipped) |
| — | `test_a_service_the_new_render_still_selects_is_left_running`, `test_a_declared_but_profile_inactive_service_is_still_selected`, `test_a_container_with_no_service_label_is_left_alone`, `test_an_empty_listing_removes_nothing` |
| — | refusals before any mutation: `test_a_stack_outside_the_root_is_refused_before_docker`, `test_unprovable_checkout_ownership_is_refused_before_docker` (OSError / ValueError / WorktreeError), `test_a_failed_container_listing_refuses` (2a), `test_a_listing_without_full_ids_refuses_before_any_inspect`, `test_an_inspect_failure_refuses`, `test_unparseable_inspect_output_refuses`, `test_an_inspect_document_that_is_not_exactly_one_container_refuses`, `test_an_inspect_answer_for_a_different_container_refuses` (CIU-141 exact-ID discipline), `test_a_container_without_a_label_map_refuses`, `test_a_container_that_left_the_compose_project_refuses`, `test_a_failed_removal_refuses` |

`test_ciu_249_mode_clean_backstop.py` (1 witness):
`test_clean_alone_removes_a_modes_volumes_with_no_transition_run` — no transition, no
record, and clean's own compose-label pass still removes the mode's named volume, with
`label=com.docker.compose.project=` present in the calls and
`mode_record.record_path(stack).exists()` false at the end.

---

## 4 Commands and their results

Reproduction (4 s, the reason no 9-minute lane run was spent guessing):

```
cd .worktrees/ciu-pkg8-mode-lifecycle-20261217/ciu
PYTHONPATH=src:../cmru/src:../libraries/worktree/src python3 -m pytest \
  tests/tests/test_ciu_249_mode_record.py tests/tests/test_ciu_249_mode_transition.py \
  tests/tests/test_ciu_249_mode_clean_backstop.py tests/tests/test_ciu_engine_branch101.py \
  tests/tests/test_ciu_engine_direct99.py --cli-case-partial -q
=> 10 failed, 57 passed in 3.72s
```

Per-file after the fixes: `test_ciu_engine_branch101.py` + `test_ciu_249_mode_record.py`
=> `37 passed`; `test_ciu_249_mode_transition.py` => `27 passed`;
`test_ciu_249_mode_clean_backstop.py` => `1 passed`; the five double-sweep files =>
`12 passed`; the original failure set together => `67 passed`.

**Whole suite in the gate's own environment** (`tester-unified:local`, the lane's exact
argv and the 100 % line+branch floor — the cockpit venv has no `hypothesis`, so the
cockpit could not be used):

```
docker run --rm --cgroup-parent="$CGROUP_PARENT_DEV_GATES" -v /workspaces/vbpub:/workspaces/vbpub \
  tester-unified:local bash -c 'cd .../ciu; PYTHONPATH=src:../cmru/src:../libraries/worktree/src \
  /opt/tester-venv/bin/python -m pytest tests --cov=ciu -n 0 --dist loadfile --cov-branch \
  --cov-report=term-missing --cov-fail-under=100 -rs -q'
=> 7101 passed, 15 skipped, 113 warnings in 564.86s ; TOTAL 18961 0 7710 0 100% ;
   "Required test coverage of 100% reached. Total coverage: 100.00%" ; SUITE_EXIT=0
```

7116 test items now versus 7116 before (7092 passed + 10 failed + 14 skipped) — the
ten moved from failed to passed and nothing else moved; the extra skip is
`test_ciu_host_enroll.py:2115` ("docker is not available in this environment"), an
environment difference of a container without the daemon socket, not a product change.

---

## 5 The vacuous pin (2c) — both runs

A green witness that cannot FAIL on the condition's absence is not a witness. The
corrected pin is `out.count("do not prove it belongs to this checkout") == 0` on the
positive (removal) path. To show it can fail, a throwaway probe (deleted after the run)
ran the same expression over output where the warning **was** emitted (a foreign
working_dir, so the sweep refuses and warns):

```
python3 -m pytest tests/tests/test_zz_pkg8_pin_probe_tmp.py -q
=> 1 failed, 1 passed
   FAILED test_pin_with_corrected_needle_can_fail   E assert 1 == 0
   PASSED test_pin_with_old_needle_was_vacuous
```

- **with the corrected needle**: the count reads 1 and the assertion FAILS
  (`assert 1 == 0`) — the pin observes the warning, so its absence is meaningful.
- **with the old needle** (`"does not prove it belongs"`) on that SAME output: it passes.
  That is the hole: it was 0 no matter what the product did.

The real test then passes on the removal path (`27 passed` for the file); its negative
half is the two foreign-container tests, which assert both that no `docker rm` ran and
that the warning IS printed.

---

## 6 Residue — measured read-only, consumer untouched

`docker ps -a --filter name=wp-aio` (labels read straight off the container list, one
`docker inspect` for the working_dir):

| container | status | service | oneoff | `ciu.instance` / `ciu.repo-root` |
|---|---|---|---|---|
| `wp-aio-cgt2xh-cli-init` | Exited (0), 11 h | `wp-cli-init` | `False` | absent / absent |
| `wp-aio-cgt2xh-wordpress`, `-db`, `wp-aio-nazleb-wordpress`, `-db` | Up (healthy) | — | `False` | absent |

`com.docker.compose.project.working_dir` = `.worktrees/wpa-restore-verify-20261217/wp-aio`
for the init container; compose project `wp-aio-cgt2xh-wp-aio`.

**The package brief's "TWO exited one-shot containers" is stale** — it is ONE, and it is
`oneoff=False`, so it is not the `ciu run` shape the sweep skips; it predates CIU-252, so
`down`'s label proof could not have seen it, and it carries no `ciu.instance`/
`ciu.repo-root` label. No consumer was contacted or modified.

**Correction to the brief's residue note**: it also says "while NEW mode services DO
carry the labels". As an *estate observation* that half is not available today —
`docker ps -a` over every container on the host reports **zero** with either
`ciu.instance` or `ciu.repo-root` set, because no ciu-managed stack with instance
ownership labels is running right now. The label-carrying behaviour is a **code-path
property** (`workspace_ownership_labels` `engine.py:2029`, merged into deploy labels at
`engine.py:3426`), witnessed by the unit tests
(`test_a_managed_checkout_owns_a_container_carrying_its_ownership_labels` plus the S16
identity tests), not by a live container. Stated as measured, not as claimed.

---

## 7 Corrections to the brief and the predecessor's brief

1. The ten failures are **three causes with four distinct defects**, not one shared
   cause (the controller's earlier reading). Two of the four are inside the new
   transition test file (2a, 2b, 2c are three separate defects in one file).
2. The predecessor's `<run>.prime.md` §6.1 hypothesis ("all 10 are the pipeline tests in
   `test_ciu_249_mode_record.py`") was wrong: 6 are, 3 are in
   `test_ciu_249_mode_transition.py`, 1 in `test_ciu_249_mode_clean_backstop.py`.
3. The brief's "at least these two" positional doubles: there are **five**
   (`direct99:73`, `direct91:37`, `deeper18:58`, `luna_medium97:36`,
   `up_dry_run_pin:45`); none needed widening (§2 Cause 1).
4. Residue: "TWO exited one-shot containers" ⇒ ONE; and the "NEW mode services carry the
   labels" half is a code-path claim, not an estate observation (§6).
5. Everything else in the brief checked out, verbatim: the double's line and text
   (`branch101:176`), the pre-existing call site (`40598434b:engine.py:3112` ≡
   `engine.py:3299`), the 2b lines (`:275`, `:298`), the 2c line (`:316`), and the
   re-list (`deploy.py:6602`).

---

## 8 Self-review (before the gate, on the diff as a whole)

Read `git diff 40598434b..HEAD` as one change, not as the pieces written. Findings:

- **The vacuous pin (2c)** — found and fixed here, and it is the one finding that changes
  behaviour of the test suite rather than its message (§5).
- **Dead widening**: I checked whether any hunk widened a double that never sees the new
  keyword; the five files I left positional are enforced by measurement, not by prose
  (§2 Cause 1). No widened double is unreachable.
- **A message that outran what it did**: the `_run_cmd` docstring did not previously say
  `ps` is `(returncode, stdout, stderr)`; it now does, and the pointer to the product line
  it serves (`engine.py:1353-1357`) is there — the previous shape is exactly what let the
  third element be dropped unnoticed.
- **A name/symbol a test or doc mentions**: `_stub_native_pipeline` is used by two files
  (`test_ciu_engine_branch101.py` itself and `test_ciu_249_mode_record.py:37`); widening it
  was re-verified in that file's own tests (`37 passed` together with the record tests,
  and the branch101 file alone).
- **Stale pointers in my own docstrings** — the docstrings I added cited
  `deploy.py:6591`/`6601` and `engine.py:1354-1356`, while the sites they describe are
  `deploy.py:6574`/`6602` and `engine.py:1353-1357`. Fixed in `dc90ffb056a`, then the lane
  was run again on that head (§10). A pointer naming a line that does not hold the thing is
  the exact defect the base commit `40598434b` was written to correct.
- **What I touched that I did not intend to**: nothing outside `ciu/`; the one file outside
  PKG-8's own diff is `tests/tests/test_ciu_engine_branch101.py` (test code, a shared
  helper) — named explicitly here and in the commit.
- **Consciously left**: the five positional doubles (§2), the product text at
  `engine.py:1386` (correct; the needles were fixed instead), and the CIU-255 gap
  (multi-stack preflight collection — filed, not expanded).
- No product code changed for any of the ten; if any needed a product change the brief
  said to STOP, and none did.

---

## 9 What I did NOT do, and why

- **No product change** for any of the ten failures — all four defects are test-side (§2),
  verified against the product lines that produce each message.
- **No rebase onto `main`, no merge of `main`** (DEC-005); the package stays stacked on
  `40598434b`, and the gate was given that exact `--base`.
- **No assertion deleted or weakened**: 2a kept its assertion and fixed the fake; 2b's
  needles were corrected to the product; 2c's pin was strengthened (it can now fail).
- **No `git remote`/`fetch`/`config` writes** from the worktree; the only `git config` run
  was `safe.directory` inside the throwaway gate container, which the manual-run recipe
  requires.
- **No contact with wp-aio**; consumer acceptance is the controller's.
- **Not done at all** (by design, filed): multi-stack preflight collection of mode
  refusals (CIU-255 — profile mode can deploy stack 1 then refuse on stack 2;
  per-stack is correct for the single-stack path), per-mode hooks and per-mode
  postconditions (no package item asked for them).
- **One mistyped id, recorded because it is a hazard**: I passed
  `dc90ffb05914...` (a fabricated 40-character tail) as the gate commit. `git rev-parse`
  echoes any full-length id unchanged, so it looked resolved; only `rev-parse --verify
  <id>^{commit}` (and the gate wrapper itself) reported "no object carries that prefix". The
  run was refused before launch. Read the id from `git rev-parse HEAD` in the worktree, and
  verify with `^{commit}` before handing an id to any tool — a full-length id is not a
  check.
- **Not a DIY infrastructure repair**: I ran the whole suite in `tester-unified:local`
  rather than installing `hypothesis` into the cockpit venv, per the estate rule that the
  cockpit is not the gate. The first attempt mounted `/workspaces/vbpub` as the bind
  source, which on the host is the wrong namespace — Docker invented an empty directory
  (the "silent bind source" trap) and pytest reported "file or directory not found: tests"
  — so I resolved the physical host path and dual-mounted it as the recipe requires
  (§4).

---

## 10 Gate

**PASS** on the fixed head, armed R0/R1/R3, `--base 40598434b` (PKG-6's tip, this
package's stack base — not a merge-base with a moved `main`):

```
scripts/controller/remote-gate.sh v1001 ciu ciu-gate d29d85790c808cefee7060c2ecbc12db4bbae54a \
  --base 40598434b8e3af8dbd1ee4ef7a990bb9cd926c9c
=> lane ciu-gate verdict PASS; exit_code 0; GATE_EXIT=0
   run record /home/vscode/controller/remote-gates/rgw-20261217T222237-p167750-ciu-gate-v1001
   verdict artifact artifacts/release-program-20261027/logs/rgw-...-verdict-1.json
   commit run-gate.commit=d29d85790c808cefee7060c2ecbc12db4bbae54a (checkout verified on host)
   22:23:32Z -> 22:42:44Z (19m 12s incl. both canary runs)
```

Verdict JSON, read from the artifact (not from the log):

| claim | status | observed |
|---|---|---|
| R0 | PASS | computed |
| R1 | PASS | `mode: changed_lines`, `base 40598434b`, fail_under 100, require_branch — `295/295 executable changed lines`, `54/54 branches`, `files_with_missing_coverage: []`, `missing_lines: {}`, `missing_branch_lines: {}` |
| R3 | PASS | import-break canary on `src/ciu/worktree.py`, 1 attempt: control `PASS`, transformed `FAIL`, reason codes `COMMAND_FAILED` = `COMMAND_FAILED`, receipt matched |

**Re-run on the self-review head** (`dc90ffb056a` — the docstring-pointer fix), because a
verdict binds to ONE commit and self-review changed the tree after the first PASS:

```
scripts/controller/remote-gate.sh v1001 ciu ciu-gate dc90ffb056abeecf039a13df4c635961aca8c277 \
  --base 40598434b8e3af8dbd1ee4ef7a990bb9cd926c9c
=> lane ciu-gate verdict PASS; exit_code 0; GATE_EXIT=0
   run record /home/vscode/controller/remote-gates/rgw-20261217T225608-p494418-ciu-gate-v1001
   commit run-gate.commit=dc90ffb056abeecf039a13df4c635961aca8c277 (checkout verified on host)
   22:56:57Z -> 23:18:45Z (21m 48s)
```

Same claim set, same coverage figures — `R0 PASS`, `R1 PASS` (`295/295` executable changed
lines, `54/54` branches, `missing_lines: {}`, `missing_branch_lines: {}`,
`mode: changed_lines`, `fail_under 100`, `require_branch`), `R3 PASS` (import-break canary
on `src/ciu/worktree.py`: control `PASS`, transformed `FAIL`, `COMMAND_FAILED` =
`COMMAND_FAILED`). Identical numbers to the first run are the expected result: the
self-review commit touched only test docstrings, and this lane judges changed lines in
`source_roots = ["src"]`.

This report's own commit is docs-only (`ciu/reports/`), touching neither `tests/` nor
`src/`, so it cannot invalidate either verdict.

`argv_modified: false`, `argv_appended: []` — the lane ran its declared argv exactly
(`allow_argv_append = false`), so no diagnostic flag was smuggled in and the verdict is
the lane's own. The first (pre-fix) run's coverage holes were exactly the new block
(`engine.py:3580-3608`); with the tests reaching it again they are closed, and the changed
-lines judgment now has nothing missing.

Notes on how the run was driven: my first foreground invocation was killed by the tool
timeout at 15 min (the run record went stale and its slot freed — `status --occupancy`
reported `STALE-RECORD ... pid-state=absent`), so the gate was relaunched DETACHED
(`setsid nohup ... &` with an `echo GATE_EXIT=$?` marker in its log) and read from the
record. A yield is not a gate trigger, and a killed wrapper is not a verdict.

OUTCOME=SUCCESS
