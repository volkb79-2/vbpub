# CMRU decisions

Product decisions for CMRU, numbered `D-<NNN>`. Each records what was decided, who decided it,
why, and what it binds. The user-facing rationale lives in `docs/DESIGN-GUIDE.md` and links back
here.

## D-001 — A release retry keeps its exact version plan

- **Date / decided by:** 2026-10-18, the release controller, resolving the BLOCKED version-intent
  finding of `reports/cmru-6.2.0-independent-final-review-claude-opus-20261018.md`.
- **Decision:** A release retry must preserve the exact version plan chosen by the original
  invocation.
  - Record the resolved per-project version plan durably before any release side effect.
  - A resume with no version override reuses that recorded plan.
  - A caller-supplied conflicting override refuses before the candidate, a tag, or publication
    state changes.
  - A legacy transaction without trustworthy version intent may resume only if its exact plan
    can be proven from committed candidate evidence; otherwise it refuses before side effects.
  - CMRU never silently recomputes a later version.
- **Why:** Preserving the operator's release intent is the safe behavior for a resumable
  transaction. Recomputation from whatever flags a retry carries shipped wrong versions, and it
  stranded curated notes under a never-released section.
- **Binds this release:** a transaction started with `cmru release cmru --minor --from-worktree`
  resumes as exactly CMRU 6.2.0 even when `--minor` is omitted on the resume command.
- **Implementation:**
  - The plan is recorded in `<token>.version-plan.json` in the shared transaction metadata,
    bound to the transaction branch and base commit. `null` marks an external-version or
    no-tag project.
  - The plan is written once by the release child, after planning and before the scope record
    and first candidate push. It is validated on every read.
  - An override selecting the same version is accepted.
  - The legacy proof is exactly one new dated changelog section since the transaction base.
  - Rationale: `docs/DESIGN-GUIDE.md` § "A retry keeps its recorded version plan (D-001)".
  - Normative text: `docs/SPEC.md`, release-transaction version intent.

## D-178 — Cleanup keeps its cleanup-specific step contract

- **Date / decided by:** 2026-11-22, Codex Sol xhigh design review at operator request.
- **Decision:** `steps.clean` gains the shared finite no-progress watchdog, but preserves its
  existing cleanup-specific environment, quiet-output policy, command/cwd mapping, and
  `repo_root/logs` behavior. Parse `steps.clean` with the project `[runner]` default
  and step override, then start from the existing
  `_build_step_config("clean", project.steps["clean"])` and copy only the resolved finite
  timeout and its winning source key from `project.runner_steps["clean"]`.
- **Why:** Cleanup historically ignores ordinary step controls. Passing its full parsed step
  would newly activate ignored controls and change existing projects; copying only the two
  watchdog fields preserves the cleanup contract by construction.
- **Binds:** the single P7 package (one merge; the former P7.1/P7.2/P7.3 split is gone): its
  cleanup construction and stub oracle, its live cleanup watchdog oracle, and its cleanup user
  documentation.
- **Preserved cleanup fields:** the command list and original absolute command cwd from
  `project.steps["clean"]`; `bake_set_prefix=None`, `bake_set_vars=[]`,
  `no_cache_env=None`, `clean_dirs=[]`, `required_env=[]`, `login=None`, `step_env={}`,
  `env_command=None`, `registries=None`, and `quiet=True`; plus `CMRU_VERSION`, the selected
  publisher token, the project environment, the protected cleanup environment, the original
  absolute command cwd, and `repo_root/logs` as the log root. `env_command` and login are not
  run.
- **Behavior oracles:**
  - A stub of `execute_step` proves the parsed project default/step override reaches the
    cleanup config with the winning source key and all cleanup fields above remain unchanged.
  - A test marked `requires_contained_cgroup` (TP-13), with stubbed remote cleanup inputs, invokes
    `cmru cleanup --policy`; the override reaches the watchdog, its diagnostic names
    `steps.clean.no_progress_timeout_seconds`, the cleanup environment/cwd/log root/quiet
    behavior above survives, and ignored controls stay inert.
  - Rationale: `docs/DESIGN-RUNNER-PROCIO-ADOPTION.md` § "D-178: preserve cleanup's existing
    behavior".

## D-179 — Malformed streamed step output does not fail a completed child

- **Date / decided by:** 2026-11-22, Codex Sol xhigh design review at operator request.
- **Decision:** CMRU adopts `cli_extended.procio.run_streaming`'s locale-based,
  universal-newline decoding with replacement characters for undecodable output. Malformed
  streamed bytes do not themselves fail a step. Ordinary success or failure follows the
  child's exit status; watchdog expiry remains a runtime failure with exit 1. Captured probes
  stay outside this migration and keep strict text decoding.
- **Why:** Streamed output is diagnostic, and failing a completed build because its output
  contains malformed text is less reliable than preserving the child result. This
  intentionally changes CMRU's current strict-decoder behavior.
- **Binds:** the single P7 package (one merge; the former P7.1/P7.2/P7.3 split is gone): its
  streamed adapter and malformed-output oracle, and its SPEC S3.4a and user documentation.
  It requires `cli-extended>=0.8.0`, the floor P7 raises once the tester image carries 0.8.0.
- **Behavior oracle:** In a test marked `requires_contained_cgroup` (TP-13) with UTF-8
  selected, run a step child that writes `b"ok \xff end\n"` and exits 0. CMRU succeeds, the step log and aggregate
  mirror contain `ok \ufffd end\n`, and no `UnicodeDecodeError` escapes. A nonzero child exit
  still produces the existing step failure.
- **Rationale:** `docs/DESIGN-RUNNER-PROCIO-ADOPTION.md` §§ "Required behavior comparison"
  and "D-179: replacement decoding for streamed output".

## D-180 — An age-window refusal exits 4 (REFUSED), not 2 (CONFIG_ERROR)

- **Date / decided by:** 2026-12-04, the operator filing KI-232 ("DECISION PENDING"); implemented
  in the KI-232 follow-up package.
- **Decision:** `cmru versions` reports an age-window refusal as `REFUSED` (4). The refusal keeps
  one exception type at every site — `versions.VersionsRefusedError`, which is both a
  `versions.VersionsError` (so the existing callers and tests still catch it) and a
  `errors.RefusedBeforeChange` (so its `default_exit_code` is 4) — and `_run_versions` gains a
  translation arm for it, placed AFTER the rate-limit and prerequisite arms.
  - Two refusal shapes stay at 2: a source that publishes no candidate satisfying the `constraint`
    at all, and an aligned target whose sources share no version.
  - A registry rate limit still wins: a 429 reached while measuring the OCI match ceiling raises
    `RegistryRateLimitedError`, which the earlier arm already maps to 5.
- **Why:** SPEC S8 defines `4` as "refused by policy or verification; nothing was changed", which
  is exactly this case: the release exists, is merely newer than the cutoff, and a rerun after the
  window succeeds. Reporting it as a configuration error left a CI consumer no way to tell "wait
  two weeks" from "your declaration is broken" other than by matching message text, which any
  reworded refusal silently breaks. The exhaustiveness argument is the same one REV-C2 used for
  the override path: if every age-window refusal is one shape, it also has one exit code.
- **Alternatives rejected.** (1) Keep 2 and explain the semantics in prose — the branch would
  still have to be text-based. (2) Report the aligned no-shared-version case as 4 as well —
  that state is also reachable when the sources publish disjoint version sets, which waiting
  never fixes, so it would be a false promise; the run cannot distinguish the two, so it keeps
  the conservative 2. (3) Introduce a seventh exit code — the taxonomy already has the value.
- **Binds:** `versions._too_young_error` and its three call sites, `_run_versions`'s arm order,
  SPEC S8's `4` list and the one-refusal-type sentence, CONSUMERS' exit-5 paragraph, the README
  age-window section, DESIGN-GUIDE § "Supply-chain age-windowed version determination", CHANGES,
  and `tests/test_versions.py`'s KI-232 witnesses (the exit-4 policy refusal versus the exit-2
  unsatisfiable constraint, and the rate limit still winning).
- **Follow-up line (KI-232 item 2, the collect-and-continue half).** One `resolve` sweeps every
  selected target and reports every blocker it collected in a single report (KI-176's shape),
  instead of aborting at the first one. A prerequisite or registry failure is never collected —
  a 429 or an unreadable source stops the sweep with its own code, so the retry answer is never
  displaced by a partial report. The multi-blocker report takes this decision's rule over the
  whole report: `4` only when every collected blocker is an age-window refusal, `2` as soon as
  one of them is a declaration problem, because `4` is the claim "a rerun after the window
  resolves this" and one never-fixable blocker makes that claim false. Rejected: reproduce the
  first blocker's own code (the report's code would then describe one line of it rather than the
  run), and collect `VersionsRateLimitedError`/`VersionsPrerequisiteError` too (it would turn
  exit 5 into a mixed report exiting 2 or 4, undoing KI-121). A rejected sweep still writes no
  configuration file or native output; the targets it did resolve stay in the
  `$XDG_CACHE_HOME` resume cache, which is a retry aid outside the repository and not a write
  this decision forbids. Witnesses:
  `test_one_sweep_reports_every_too_young_target_and_writes_nothing`,
  `test_a_sweep_with_a_declaration_blocker_and_a_refusal_exits_two`.
