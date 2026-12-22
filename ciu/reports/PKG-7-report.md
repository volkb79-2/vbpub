# PKG-7 — the Docker group id is a property of the ENDPOINT (CIU-160, CIU-239)

Worktree `.worktrees/ciu-pkg7-docker-endpoint-20261217`, branch
`ciu-pkg7-docker-endpoint-20261217`, scope `ciu/` only.
Base `cbe341363c27680deb13889a956174bae57a6bdc` (plain merge-base, this package is NOT stacked).
Final head **`9d090d59f47c8037d2ce7ef0e7358b58c14130f1`** (`git rev-parse HEAD^{commit}` verified).
Gate: `scripts/controller/remote-gate.sh v1001 ciu ciu-gate 9d090d59f47c8037d2ce7ef0e7358b58c14130f1
--base cbe341363c27680deb13889a956174bae57a6bdc` → run
`rgw-20261218T013645-p2281997-ciu-gate-v1001`, **verdict PASS, exit 0**, `argv_modified=false`.

## 1. Disposition per ticket

### CIU-160 — the gid is DERIVED, never an exported input

- `ciu/src/ciu/workspace_env.py:629` `_docker_socket_candidates()` — order is now the endpoint
  this client would actually use: `DOCKER_HOST`-`unix://`, then `/var/run/docker.sock` (the
  client's own default), then `/var/run/docker-host.sock`. The pre-change code had the relay
  first; design and brief both say client default first, so the relay is now the last fallback.
- `ciu/src/ciu/workspace_env.py:660` `_detect_docker_gid()` — `stat` of the effective socket and
  nothing else. There is no `DOCKER_GID` input any more: an exported value is ignored and named
  once on **stderr** when it disagrees with the derived one (`_log_warn` at `:688`, whose
  `stream=` kwarg exists at `:216`), and the `getgrnam("docker")` fallback is gone (inside an
  image that name can mean another gid).
- `ciu/src/ciu/workspace_env.py:646` `_docker_gid_remedy()` — the two escapes, stated once and
  reused by every refusal: `DOCKER_HOST=unix://…`, or `offline = true` in the root's own
  `ciu.global.defaults.toml.j2` (CIU-248).
- `ciu/src/ciu/workspace_env.py:700` refusal with no endpoint: names **every** candidate path and
  the endpoint-first rule.
- `ciu/src/ciu/workspace_env.py:681` an existing-but-unstatable socket: names the path and the OS
  error, not just "not found" (absence-for-emptiness: a stat failure is not "no endpoint").
- `ciu/src/ciu/workspace_env.py:2376` the `DOCKER_GID` entry is gone from the `ciu.env` writer; the
  derived value still reaches the generated machine-facts record (`:136` mapping, `:2276` seed), so
  a child environment still receives it.
- `ciu/src/ciu/workspace_env.py:83` `REQUIRED_KEYS_CORE` keeps `DOCKER_GID`: that is the runtime
  *environment* requirement, not a `ciu.env` key; only the WRITE was removed.
- `ciu/src/ciu/engine.py:299` / `:924` — the two "missing shared values" messages no longer advise
  an exported `DOCKER_GID`; they name the derivation and `ciu env generate`.
- `ciu/src/ciu/templates/global.defaults.toml.j2:39` — the comment now says the values expand from
  the facts CIU seeds, not from `ciu.env`.

### CIU-239 — the endpoint fact is reported BEFORE the Git family, never as an export

- `ciu/src/ciu/worktree.py:6476` `_report_docker_endpoint_for_preparation()` — reads
  `offline_declared(root)` at `:6501` first (an offline root gets no line at all), else derives at
  `:6504`; on
  `DockerGidUnavailableError` prints ONE `[INFO]` naming the path tried and the refusal's own
  escapes. It **reports**, it never refuses: refusing would reverse CIU-161's shipped decision
  ("preparing a worktree must not require the Docker socket").
- `ciu/src/ciu/worktree.py:6597` its call site in `create()`: after `require_current_primary_facts`,
  before the allocation lock and every Git side effect.
- `ciu/src/ciu/worktree.py:2205` CIU-161's optional marker for the child generate is unchanged.

### Docs (the human-facing sync, in the same wave)

`ciu/docs/SPEC.md` (S2.7 table row, S2.9 item 1, S3.1c clause 2), `ciu/docs/CIU.md` key table,
`ciu/docs/DESIGN-GUIDE.md` ("Why the Docker group id is DERIVED from the endpoint"),
`ciu/docs/CONSUMERS.md` §11c (offline escape + refusal table), `ciu/CHANGES.md` `[Unreleased]`
Removed/Fixed + the adoption digest, `ciu/KNOWN_ISSUES_TODO_BACKLOG.md` rows `:673` (CIU-160) and
`:747` (CIU-239) with both entry statuses.

## 2. Witnesses, each with its negative half

`ciu/tests/tests/test_ciu_pkg7_docker_endpoint.py` (12 tests, added by this package). Every
derivation witness pairs with a half that a hard-coded number would fail:

| witness | its negative / opposite half |
|---|---|
| `test_a_real_socket_yields_its_own_group` (`:89`) — a real `AF_UNIX` socket with a chosen group | the same socket at a different group yields that number, so a constant fails (`test_the_socket_number_is_used_verbatim_not_a_constant`, `:105`) |
| `test_the_socket_number_is_used_verbatim_not_a_constant` (`:105`) | the constant 2751 is not returned for a socket owned by another group |
| `test_docker_host_wins_then_the_client_default_then_the_relay` (`:127`) | each earlier candidate ABSENT before the next one wins, so precedence is order-driven, not presence-driven |
| `test_an_ignored_export_is_named_once_when_it_disagrees` (`:134`) | **the derivation is the negative half**: socket ABSENT ⇒ `DockerGidUnavailableError` naming every path tried (`:163`), which a hard-coded 2751 would also pass — so the refusal is what pins "derived, not defaulted" |
| `test_an_agreeing_export_adds_no_noise` (`:153`) | an agreeing export prints nothing: the warning is a disagreement signal, not a fixture echo |
| `test_refusal_names_every_path_and_both_escapes` (`:163`) | every candidate path appears, both escapes appear, and `export DOCKER_GID=` does NOT |
| `test_an_unstatable_socket_names_the_path_and_the_os_error` (`:187`) | existing-but-unstatable is not folded into "no socket" ("absence for emptiness") |
| `test_env_generate_writes_no_key_and_the_fact_still_reaches_the_environment` (`:218`) | `grep -c '^export DOCKER_GID' ciu.env == 0` **and** the machine record still carries the derived `docker_gid` |
| `test_create_completes_without_a_gid_and_reports_it_first` (`:253`) | completes (`state == "ready"`), line names the path and the `offline` escape, and `export DOCKER_GID=`/`partial allocation` do NOT appear |
| `test_the_endpoint_check_runs_before_the_git_family_touches_anything` (`:284`) | at the moment of the check: no `.worktrees`, branches == `["main"]`, no instance record — fails if the call site moves below any creation step |
| `test_an_offline_root_gets_no_endpoint_report_at_all` (`:316`) | an offline root never derives at all: zero lines, so an offline lane is not told to find a socket |
| `test_the_endpoint_check_runs_before_the_git_family_touches_anything_NEGATIVE` (`:340`) | a refusal at that same point leaves no worktree dir, no branch, no CIU record, no shared allocation entry |

Update-side witnesses in the existing modules (the contract they already asserted, re-pointed at
the new owner of the fact): `test_ciu_workspace_env.py:561` (`env print` stays "the file and
nothing else"), `test_ciu_identity_cutover_ciu75.py:303` (the `ciu.env` key set minus
`DOCKER_GID`), `test_ciu_workspace_env_deeper8.py`, `test_ciu_workspace_env_luna_medium42.py`,
`test_ciu_workspace_env_luna_medium53.py`, `test_ciu_worktree_create_without_docker_gid.py`,
`test_ciu_248_offline_root.py`.

## 3. Commands and results (all measured on this head unless stated)

### 3.1 Test hygiene — CIU-205 `--dir` suite (commit `04b6511ba`)

Five tests walked far enough into the engine to reach the S1.5 DooD preflight
(`ciu/src/ciu/engine.py:1643`, refusals at `:1664`/`:1666`), which needs the `docker` CLI and a daemon
that can reach `PHYSICAL_REPO_ROOT`. Nothing in that module is about the preflight. The module's own
`repo` fixture now pins it, per-test, with `monkeypatch` (`ciu/tests/tests/test_ciu_205_dir_selection_record.py:71-81`),
exactly as `ciu/tests/tests/test_ciu_test_repo.py:80` already did.

```
cd ciu && env -u DOCKER_HOST PYTHONPATH=src:../cmru/src:../libraries/worktree/src \
  /opt/mdt/venv/bin/python -m pytest -q --cli-case-partial -p no:cacheprovider \
  tests/tests/test_ciu_205_dir_selection_record.py          → 52 passed
# same file, with the cockpit's DOCKER_HOST present (socket available) → 52 passed
# NEGATIVE HALF: the pre-fix file (git show 0b494bfaab:…) run with env -u DOCKER_HOST
  → 5 failed, 47 passed — exactly the controller's five names, no others
```
No product change; nothing in the module asserts on the preflight, so no assertion was weakened.

### 3.2 The gate's 27 — reproduced, root-caused, fixed (commit `9d090d59f`)

Two reds preceded the PASS, and the lane's own argv never prints failure names
(`-rs`, not `-rf`; the verdict keeps only the last 65 536 B), so the names were recovered by
reproducing the **exact declared argv** inside `tester-unified:local` (dual-mount + gate slice +
`safe.directory`, `PYTHONPATH` in the lane's relative form):

```
docker run … tester-unified:local bash -c "cd <worktree>/ciu && \
  /opt/tester-venv/bin/python -m pytest tests --cov=ciu -n 0 --dist loadfile --cov-branch \
  --cov-report=term-missing --cov-fail-under=100 -rf --tb=line -p no:cacheprovider"
```

- run 2 (`04b6511ba`, gate `rgw-20261218T005456-p1837430-ciu-gate-v1001`): `27 failed, 7087
  passed, 14 skipped`; R1 **PASS** (changed lines 91/91, branches 6/6, 100 %), R3
  **INCONCLUSIVE** only because the baseline was red. Local reproduction: `27 failed, 7086
  passed, 15 skipped` — the same 27 names.
- the 27 names: 24 in `test_spec_contracts.py`, plus
  `test_ciu_ambient_cgroup_ciu194.py::test_governance_tests_pass_without_ambient_cgroup_parent`,
  `test_ciu_engine_execution_boundaries.py::test_prepare_stack_creates_declared_hostdirs_by_default`,
  `test_ciu_test_repo.py::test_app_config_full_pipeline_runs_under_dry_run`.
- root cause: they reach `engine.py:508 RuntimeError: CGROUP_PARENT_DEV_INTERACTIVE is required for
  the S6.5 root helper` (CIU-230, deliberately no fallback; `run-gate.root.toml`
  `[environments.tester-unified]` `forward_env` carries only `CGROUP_PARENT_DEV_BACKGROUND`).
- why they reach it: the predecessor's gate fix pinned the derivation to `"999"`, and 999 is a
  group no test process can `chown` to, so `_hostdir_needs_privileged_ownership`
  (`ciu/src/ciu/engine.py:451`) sent every ordinary hostdir/secret step to `privileged_fs_op`
  (`:467`), the one-shot `alpine` root helper — which then needed that slice AND a reachable
  daemon. **Measured at base `cbe341363`**: the same three modules, no variable, `91 passed`, no
  privileged chown, `[INFO] Scanning for volume directories (UID:1003, GID:1003)`. At HEAD before
  this commit: `GID:999` and the refusal. Supplying the slice by hand took the same set to
  `1 failed, 90 passed` (the survivor is the real `alpine` chown, which no gate image can perform).
- fix (`ciu/tests/conftest.py:619-651`, fixture `_default_docker_gid`): it now pins **both**
  consumers to `os.getgid()`, the process's own group, so the chown is a no-op on every host and the
  suite needs neither the slice variable nor a daemon. Comment states that ownership is not a string
  and why a foreign gid turns an ordinary pipeline test into a privileged test. No assertion
  weakened; the derivation-contract modules still put the real function back themselves.
- after the fix, full suite in the gate image, exact argv, no socket: **7113 passed, 15 skipped,
  0 failed, coverage 100.00 %, exit 0**.

### 3.3 The gate (verdict read from the ARTIFACT, not the log)

`/home/vscode/controller/remote-gates/rgw-20261218T013645-p2281997-ciu-gate-v1001/artifacts/.assay/verdict-ciu-gate.json`

- `outcome=PASS`, `exit_code=0`, `commit=9d090d59f47c8037d2ce7ef0e7358b58c14130f1`, lane `ciu-gate`,
  `declared_rigor=[R0,R1,R3]`, `argv_modified=false`, no `reason_code` key at all.
- R0 **PASS** (`python -m pytest tests --cov=ciu … --cov-fail-under=100`), R1 **PASS** (`pct 100.0`,
  `covered 91 / executable 91`, `branches_covered 6 / branches_total 6`, changed-lines mode), R3
  **PASS** (`import-break` on `src/ciu/worktree.py`: "inserted an import-break receipt and failure at
  line 37; receipt matched", `expected_reason_code=COMMAND_FAILED`, `observed_reason_code=COMMAND_FAILED`,
  `transformed_outcome=FAIL`).
- earlier reds for the record: `rgw-20261218T003419-p1607097-ciu-gate-v1001` @ `e58434d03`
  (`59 failed / 7055 passed`, coverage 99.84 %) and `rgw-20261218T005456-p1837430-ciu-gate-v1001`
  @ `04b6511ba` (27, above).

## 4. Changes in this run (commits after the predecessor's four)

| commit | what |
|---|---|
| `04b6511ba` | `test(ciu)`: CIU-205 `--dir` suite skips the S1.5 DooD preflight (the fixture, above) |
| `9d090d59f` | `test(ciu)`: the autouse gid fixture pins the derivation to the process's own group |

## 5. Self-review of the whole diff (`cbe341363..HEAD`)

Read as one diff, not per commit; findings fixed before the gate:

1. **This run's own gate fix was incomplete** (the finding that cost one lane): pinning the
   derivation's VALUE at `999` preserved the string but not the behaviour — a gid the process
   cannot chown to is a privileged operation, not a value. Fixed in `9d090d59f`; the base
   measurement (GID 1003 vs 999) is the evidence in §3.2.
2. **`engine.py` messages only** — the two hunks (`:299`, `:924`) change text, no control flow; they
   are reachable (the CIU-248 offline tests and the missing-values tests hit both) and their new
   wording names the derivation instead of the removed input.
3. **`_report_docker_endpoint_for_preparation` cannot be unused**: it is called unconditionally by
   `create()` (`:6597`), and the ordering witness fails if that call moves.
4. **`_detect_docker_gid()`'s return value is discarded at the preflight** (`worktree.py:6504`) — deliberate,
   its purpose there is the refusal message; commented as such.
5. **The one-line `offline_declared(primary)` noise case** is left OPEN on purpose (see §6.1), not
   silently closed; the code comment and the ticket both say so.
6. **No name/path/symbol left dangling**: `_docker_gid_remedy` is used by all three refusals
   (`:660` docstring, `:681` stat-error, `:700` no-endpoint; `worktree.py:6504` gets the text via
   `exc`), `offline_declared` and `DockerGidUnavailableError` exist at HEAD, and
   `_log_warn(..., stream=sys.stderr)` is a real kwarg (`:216`; the JSON-stdout witness would fail
   otherwise).
7. **Unintended touches**: none outside `ciu/` (`git diff --stat` lists 20 files, all under `ciu/`,
   and `git status --short` is empty).
8. **`tests/os_integration/test_ciu_run_real_docker.py`** cannot be collected with an ABSOLUTE
   `PYTHONPATH` (it imports `ciu` at module level and the suite installs a relative path); the lane
   declares the relative form, so this is a reproduction trap only — recorded here so the next
   person re-deriving a gate locally does not read it as a product error.

## 6. Residual risk — stated, NOT fixed (carried from the package's own analysis)

1. **`offline_declared(primary)` reads the working tree, not the child's base commit.** A worktree cut
   from a `base` whose tree declares `offline = true` while the primary's working tree does not would
   print the one-line `[INFO]` the child did not need. Noise only; the create still succeeds. Open.
2. **`${DOCKER_GID}` shell break with no loud failure.** A user script that typed `${DOCKER_GID}` into
   a sourced `ciu.env` now gets an empty value; `CONSUMERS.md` §11c and `CHANGES.md` carry the
   migration digest (`stat` the socket, or `eval "$(ciu env print)"`), but nothing can fail loudly for
   a shell. Open, consumer-visible by design (the brief's "either arm" allows it).
3. **The gate environment does not forward `CGROUP_PARENT_DEV_INTERACTIVE`**
   (`run-gate.root.toml` `[environments.tester-unified]` `forward_env`). Any future test that pins a
   foreign gid — or legitimately exercises `privileged_fs_op` — reds the lane with a CIU-230 refusal
   that reads as a product bug. Recommendation (out of this package's scope, root-owned file):
   declare the interactive tier in `forward_env`, or make such a test declare
   `requires_privileged_chown`. Filed here, not fixed.

### CIU-167 — correction, not rebuilt

DEC-005 said CIU-167 rides this package; **it was already delivered by PKG-6**:
`ciu/src/ciu/worktree.py:10323` cites that decision, and `_primary_worktree_table` returns `None`
for a no-git root and for an absent derived primary, raising loudly for indeterminate git context.
Nothing was rebuilt here and nothing is claimed for it in this package.

## 7. Verdict hygiene

The gate ran on `9d090d59f`, which is the code tree of the final head. This report is the only file
added after that commit (`ciu/reports/PKG-7-report.md`, plus the copy at the absolute controller
path) and it touches no judged path (`tests/`, `src/ciu/`), which is why it cannot change the
verdict the lane returned for the tree it gated.

OUTCOME=SUCCESS
