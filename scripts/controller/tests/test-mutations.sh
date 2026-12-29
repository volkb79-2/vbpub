#!/usr/bin/env bash
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CODEX_ROUTE CODEX_HOME_OVERRIDE CODEX_HOME_LUNA CODEX_HOME_DEEPSEEK_VOLKER CODEX_HOME_DEEPSEEK_GITHUB2 CODEX_HOME_REVIEW CODEX_MODEL CODEX_EFFORT
unset CODEX_REVIEW_MODEL CODEX_REVIEW_EFFORT CODEX_SQLITE_HOME
unset PI_TEST_FOCUS
# Mutant runs pass this seam explicitly; it must not alter the unmutated baseline.
unset PI_CTL_CORE_MODULE
unset CONTROLLER_OD_STATE CONTROLLER_OD_PREFER_EXPIRING CONTROLLER_OD_UNKNOWN_BLOCK_SECONDS OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2
unset CONTROLLER_OD_ACCOUNTS_SCRIPT OPENCODE_COMMAND OPENCODE_MODEL OPENCODE_PROVIDER OPENCODE_IMPL_SCRIPT
unset PI_IMPL_SCRIPT PI_PIDNS_WORKER_SCRIPT PI_PIDNS_WRAPPER_SCRIPT CODEX_REVIEW_SCRIPT CLAUDE_JOB_SCRIPT CTL_TEMPLATES_SCRIPT
# The pi seams pi-review.sh exports for its own child, and the review budget: an
# ambient PI_EXTRA_ARGS (exactly what a review launcher exports) would refuse or
# widen every launch these mutants are judged through.
unset PI_EXTRA_ARGS PI_REVIEW_MAX_SECONDS PI_REVIEW_MAX_STREAM_BYTES PI_REVIEW_POLL_SECONDS PI_REVIEW_KILL_WAIT_SECONDS
# Test-side script seams (mutated copies are addressed explicitly, never inherited).
unset CTL_STATE_EDIT_SCRIPT CTL_STATE_ROTATE_SCRIPT CTL_PERSISTENCE_SCRIPT CTL_COMPACT_SCRIPT CTL_RESUME_PROSE_SCRIPT CTL_READ_GEOMETRY_SCRIPT CTL_DECISIONS_SCRIPT
unset CTL_START_SCRIPT CLAUDE_WINDOW_SCRIPT CTL_SCRIPT CW_SCRIPT CTL_SESSION_DIR_SCRIPT PI_CTL_WAIT_SCRIPT
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-mutation-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
# shellcheck source=mutation-runner.sh
# shellcheck disable=SC1091
source "$SCRIPT_DIR/mutation-runner.sh"
mutation_runner_init "$ROOT" || exit $?
python3 "$SCRIPT_DIR/mutate-sources.py" "$ROOT" || exit $?
if ! CONTROLLER_TEST_PARALLEL_OD_STARTS=0 bash "$SCRIPT_DIR/test-wrappers.sh" > "$ROOT/wrappers-unmutated.log" 2>&1; then
  cat "$ROOT/wrappers-unmutated.log" >&2
  echo 'FAIL: unmutated wrapper tests must pass before wrapper mutants are judged' >&2
  exit 1
fi
echo 'PASS unmutated wrapper tests before wrapper mutation checks'
for baseline in test-job-check.sh test-hardening-tools.sh test-controller-config.sh test-gate-slots.sh test-pi-impl.sh test-pi-pidns.sh test-pi-review.sh test-pi-ctl.sh test-pi-ctl-send.sh test-review-adjudication.sh; do
  if ! bash "$SCRIPT_DIR/$baseline" > "$ROOT/${baseline%.sh}-unmutated.log" 2>&1; then
    cat "$ROOT/${baseline%.sh}-unmutated.log" >&2
    echo "FAIL: unmutated $baseline must pass before its mutants are judged" >&2
    exit 1
  fi
done
echo 'PASS unmutated job-check, hardening, gate-slot, pi-impl, pi-pidns, pi-review, pi-ctl and pi-ctl-send tests before their mutation checks'
export CONTROLLER_TEST_PARALLEL_OD_STARTS=0

expect_killed mutation-runner-missing-result \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-missing-result.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-spawn-failure \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-spawn-failure.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-duplicate-label \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-duplicate-label.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-invalid-width \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-invalid-width.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-survivor-stop \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-survivor-stop.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-late-wait \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-late-wait.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"
expect_killed mutation-runner-override-error-killed \
  env CONTROLLER_MUTATION_RUNNER_SCRIPT="$ROOT/mutants/scripts/controller/mutation-runner-override-error-killed.sh" \
    bash "$SCRIPT_DIR/test-mutation-runner.sh"

expect_killed compact-resume-no-changed-receipt \
  env COMPACT_RESUME_SCRIPT="$ROOT/mutants/scripts/controller/compact-resume-no-changed-receipt" \
    bash "$SCRIPT_DIR/test-compact-resume.sh"
expect_killed compact-resume-no-session-id-check \
  env COMPACT_RESUME_SCRIPT="$ROOT/mutants/scripts/controller/compact-resume-no-session-id-check" \
    bash "$SCRIPT_DIR/test-compact-resume.sh"
# A6: the socket seam lives in resume-lib.sh, which the wrapper sources from its own
# directory, so this mutant is a VARIANT DIRECTORY addressed as its compact-resume.sh.
expect_killed resume-lib-socket-ignored \
  env COMPACT_RESUME_SCRIPT="$ROOT/mutants-resume-socket-ignored/scripts/controller/compact-resume.sh" \
    bash "$SCRIPT_DIR/test-compact-resume.sh"
expect_killed compact-receipt-any-source \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/compact-receipt-any-source" \
    bash "$SCRIPT_DIR/test-ctx-hooks.sh"

for pi_review_mutant in \
  pi-review-account-inverted pi-review-head-only pi-review-index-only \
  pi-review-exclude-only pi-review-untracked-content-only pi-review-diff-only \
  pi-review-status-no-uall \
  pi-review-tools-wide pi-review-budget-off pi-review-budget-bytes-off \
  pi-review-stale-report-overwrite pi-review-foreign-marker \
  pi-review-realpath-fallback pi-review-report-on-any-text \
  pi-review-material-overwrite pi-review-group-unverified \
  pi-review-report-write-failure-silent; do
  expect_killed "$pi_review_mutant" \
    env PI_REVIEW_SCRIPT="$ROOT/mutants/scripts/controller/$pi_review_mutant/pi-review.sh" \
      bash "$SCRIPT_DIR/test-pi-review.sh"
done
# Unit 4's A4: the SHARED adjudication helpers live in lib.sh, so their mutants
# are judged by the lib-level test that names the behaviour (test-pi-review.sh
# exercises them only through a wrapper, which would not kill a lib mutant that
# the wrapper never reaches).
for review_adjudication_mutant in \
  review-adjudication-foreign-any-trailer review-adjudication-verdict-overwrites \
  review-adjudicate-any-outcome-clean review-adjudicate-no-foreign review-trailer-drift; do
  expect_killed "$review_adjudication_mutant" \
    env LIB_SCRIPT="$ROOT/mutants/scripts/controller/$review_adjudication_mutant.sh" \
      bash "$SCRIPT_DIR/test-review-adjudication.sh"
done
# Step 5: REVIEW-FIXED-TREE must never join the red list.
expect_killed job-check-fixed-tree-red \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-fixed-tree-red.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed ctl-status-fixed-tree-red \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-fixed-tree-red.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
# ADJUDICATION-SKIPPED: the wrapper must SAY it, and each of the three readers
# must SHOW it. A silent wrapper leaves the launch unexplained; a silent reader
# leaves an unverified review reading as a clean run.
expect_killed review-adjudication-skip-silent \
  env CODEX_REVIEW_SCRIPT="$ROOT/mutants/scripts/controller/review-adjudication-skip-silent/review-adjudication-skip-silent.sh" \
    bash "$SCRIPT_DIR/test-ctl-limits.sh"
expect_killed job-check-adjudication-skip-silent \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-adjudication-skip-silent.sh" \
    bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed ctl-status-adjudication-skip-silent \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-adjudication-skip-silent.sh" \
    bash "$SCRIPT_DIR/test-ctl-status.sh"
expect_killed job-status-adjudication-skip-silent \
  env JOB_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/job-status-adjudication-skip-silent.sh" \
    bash "$SCRIPT_DIR/test-pi-review.sh"
expect_killed ctl-infra-attention-threshold \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-infra.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
expect_killed ctl-pause-newer-than-pass \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-flag.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
# AGC-31: the two defects the AGC-20 wiring shipped with. Judged through the test's
# CTL_RESTART_CHECK_SCRIPT seam, so the mutant is the SUBJECT rather than the real file.
expect_killed route-relaunch-hardcoded-quit \
  env ROUTE_RELAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/route-relaunch-hardcoded-quit.sh" bash "$SCRIPT_DIR/test-route-relaunch.sh"
expect_killed ctl-restart-check-drop-last-candidate \
  env CTL_RESTART_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/ctl-restart-check-drop-last-candidate.sh" bash "$SCRIPT_DIR/test-ctl-restart-check.sh"
expect_killed ctl-restart-check-apply-any-route \
  env CTL_RESTART_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/ctl-restart-check-apply-any-route.sh" bash "$SCRIPT_DIR/test-ctl-restart-check.sh"
# AGC-31: the resolver, and the join that must hand its tuple to the executor. Each mutant is
# judged through its test's OWN subject seam, so the mutant is what is measured.
expect_killed route-resolve-guess-provider \
  env ROUTE_RESOLVE_SCRIPT="$ROOT/mutants/scripts/controller/route-resolve-guess-provider.sh" bash "$SCRIPT_DIR/test-route-resolve.sh"
expect_killed ctl-restart-check-drop-resolved-tuple \
  env CTL_RESTART_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/ctl-restart-check-drop-resolved-tuple.sh" bash "$SCRIPT_DIR/test-ctl-restart-check.sh"
# AGC-26 want 2: the helper that CARRIES the request out. Judged through its own subject seam.
expect_killed ctl-relaunch-run-compact-idle-bar \
  env CTL_RELAUNCH_RUN_SCRIPT="$ROOT/mutants/scripts/controller/ctl-relaunch-run-compact-idle-bar.py" bash "$SCRIPT_DIR/test-ctl-relaunch-run.sh"
expect_killed ctl-relaunch-run-hardcoded-quit \
  env CTL_RELAUNCH_RUN_SCRIPT="$ROOT/mutants/scripts/controller/ctl-relaunch-run-hardcoded-quit.py" bash "$SCRIPT_DIR/test-ctl-relaunch-run.sh"
# AGC-32: the SUBSCRIPTION account's selector must survive all three links of the join --
# resolve (the guard), forward (route-relaunch.sh), hand over (ctl-restart-check.sh).
expect_killed ctl-restart-check-drops-agent-dir \
  env CTL_RESTART_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/ctl-restart-check-drops-agent-dir.sh" bash "$SCRIPT_DIR/test-ctl-restart-check.sh"
expect_killed route-relaunch-drops-agent-dir \
  env ROUTE_RELAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/route-relaunch-drops-agent-dir.sh" bash "$SCRIPT_DIR/test-route-relaunch.sh"
expect_killed route-resolve-relative-agent-home \
  env ROUTE_RESOLVE_SCRIPT="$ROOT/mutants/scripts/controller/route-resolve-relative-agent-home.sh" bash "$SCRIPT_DIR/test-route-resolve.sh"
# The pane must RUN the harness the marker names, and a pi request must be WRITABLE at all:
# both are measured defects of 2026-12-15, not hypotheticals.
expect_killed ctl-relaunch-run-any-harness-in-any-pane \
  env CTL_RELAUNCH_RUN_SCRIPT="$ROOT/mutants/scripts/controller/ctl-relaunch-run-any-harness-in-any-pane.py" bash "$SCRIPT_DIR/test-ctl-relaunch-run.sh"
expect_killed ctl-relaunch-claude-preflight-for-pi \
  env CTL_RELAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/ctl-relaunch-claude-preflight-for-pi.py" bash "$SCRIPT_DIR/test-ctl-relaunch.sh"
expect_killed ctl-relaunch-arm-not-detached \
  env CTL_RELAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/ctl-relaunch-arm-not-detached.py" bash "$SCRIPT_DIR/test-ctl-relaunch.sh"
# AGC-32: the launcher must PUT the agent directory in the PANE env, or the subscription
# account is silently not selected.
expect_killed pi-ctl-launch-drops-agent-dir \
  env PI_CTL_LAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/pi-ctl-launch-drops-agent-dir/pi-ctl-launch-drops-agent-dir.sh" \
      PI_CTL_REPO_ROOT="$REPO_ROOT" bash "$SCRIPT_DIR/test-pi-ctl.sh"
expect_killed job-empty-final-message-detector \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-empty-final.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-tool-call-case-detection \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-tool-call-case.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-absolute-report-path \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-report-path.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-gate-evidence-binding \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-gate-binding.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-gate-final-verdict \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-gate-final-verdict.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-gate-lane-binding \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-gate-lane-binding.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-gate-project-binding \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-gate-project-binding.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-report-head-binding \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-report-head.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-reasoning-end-classification \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-reasoning-end.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-usage-limit-classification \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-usage-limit.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-usage-retry-dated-binding \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-usage-retry-binding.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-killed-run-classification \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-killed-run.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-trailing-mid-wait-classification \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-mid-wait-trailing.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-mid-wait-resolution \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-mid-wait-resolution.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-run-name-traversal-guard \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-run-traversal.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-dead-owner-running \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-dead-owner-running.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-owner-pid-reuse \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-owner-pid-alive-only.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-owner-boot-id \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-owner-boot.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-owner-liveness \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-owner-liveness.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed codex-run-name-claim \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-run-name-claim.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-project-doc-budget \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-project-doc-budget.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-project-doc-guard \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-project-doc-guard.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-resume-stale-marker \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-resume-stale-marker.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-resume-stale-last-text \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-resume-stale-last-text.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-finish-stale-last-text \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-finish-stale-last-text.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-signal-exit-trap \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-term-trap.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-effort-vocabulary \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-effort-vocabulary.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-run-name-child-close \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-run-name-child-close/codex-impl.sh" \
    bash "$SCRIPT_DIR/test-wrappers.sh"
# CTL-22: one mutant per EXEC SITE, because the resume and the auto-resume
# lines are the routine paths and the shared-function mutant above cannot
# distinguish them from the new-launch line.
expect_killed codex-newlaunch-child-close \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-newlaunch-child-close.sh" \
    bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-resume-child-close \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-resume-child-close.sh" \
    bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-autoresume-child-close \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-autoresume-child-close.sh" \
    bash "$SCRIPT_DIR/test-wrappers.sh"
# CTL-23: the owner record is written only by a launch that is real, so each
# refusal after the claim has its own mutant that writes it just before that
# refusal, judged by the case that refuses there.
for codex_record_mutant in codex-record-owner-early codex-record-owner-before-count codex-record-owner-before-accounts \
  codex-force-retire-early; do
  expect_killed "$codex_record_mutant" \
    env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/$codex_record_mutant.sh" \
      bash "$SCRIPT_DIR/test-wrappers.sh"
done
for job_check_mutant in job-check-not-started-off job-check-not-started-held job-check-not-started-stream \
  job-check-not-started-content job-check-died-held-lock job-check-died-no-probe; do
  expect_killed "$job_check_mutant" \
    env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/$job_check_mutant.sh" bash "$SCRIPT_DIR/test-job-check.sh"
done
expect_killed job-prototype-missing-done-owner-record \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-missing-done-owner-record.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-report-litter-detector \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-report-litter.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-merge-trailer-audit \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-merge-trailer.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-any-claude-trailer-compatibility \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-any-claude-trailer.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-deepseek-pinned-routes \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-deepseek-pinned-routes.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-pi-route \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-pi-route.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-pi-message-end \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-pi-message-end.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-context-full-class \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-context-full-class.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-tool-call-no-text-class \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-tool-call-no-text-class.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-tool-call-part-detection \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-tool-call-part-detection.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-check-pi-402-error-code \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-pi-402-error-code.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed usage-retry-pi-error-message \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/usage-retry-pi-error-message.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed ctl-status-pi-route \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-pi-route.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
expect_killed ctl-status-pi-stall \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-pi-stall.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
expect_killed hx-provider-identity-guard \
  env HX_WRAPPER="$ROOT/mutants/scripts/controller/hx-identity.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
# The opt-in switch itself, judged through a variant directory that carries the mutated lib.sh
# shellcheck disable=SC2043 # a one-name list today; a second mutant needs no body change
for hx_lib_mutant in provider-switch-inverted; do
  expect_killed "hx-lib-$hx_lib_mutant" \
    env HX_WRAPPER="$ROOT/mutants/scripts/controller/hx-lib-$hx_lib_mutant/hx.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
done
for remote_gate_lib_mutant in provider-switch-inverted provider-switch-nonempty; do
  expect_killed "remote-gate-lib-$remote_gate_lib_mutant" \
    env REMOTE_GATE_SCRIPT="$ROOT/mutants/scripts/controller/remote-gate-lib-$remote_gate_lib_mutant/remote-gate.sh" bash "$SCRIPT_DIR/test-remote-gate.sh"
done
expect_killed release-evidence-archive \
  env RELEASE_SCRIPT="$ROOT/mutants/scripts/controller/release-archive.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed release-clean-worktree-guard \
  env RELEASE_SCRIPT="$ROOT/mutants/scripts/controller/release-clean.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed release-psi-input-validation \
  env RELEASE_SCRIPT="$ROOT/mutants/scripts/controller/release-psi-validation.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-deepseek-catalog-safety \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-deepseek-catalog-safety/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-pinned-route-no-fallback \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-pinned-route-fallback.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-route-sidecar-pinned-form \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-route-sidecar-unpinned.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed codex-unknown-route-refusal \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-unknown-route-fallback.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-pinned-route-maximum-effort \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-pinned-route-effort.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-manual-resume-account \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-manual-resume-account.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-bookkeeping-exit-overwrite \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-bookkeeping-exit-overwrite.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed docs-codex-home-override-route \
  env README_SOURCE="$ROOT/mutants/scripts/controller/README-home-override-route.md" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed docs-rules-stale-last-text \
  env RULES_SOURCE="$ROOT/mutants/scripts/controller/RULES-stale-last-text.md" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed opencode-default-provider \
  env OPENCODE_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/opencode-default-provider.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed opencode-name-unclaimed \
  env OPENCODE_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/opencode-name-unclaimed.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
for pi_case in \
  pi-prompt-absolute:prompt-absolute pi-worktree-exists:worktree-exists \
  pi-session-id-guard:session-id pi-mode-guard:mode pi-run-name-guard:run-name \
  pi-run-collision-guard:run-collision pi-auth-file-guard:auth-file \
  pi-auth-source-guard:auth-source pi-prompt-preserve-newlines:prompt-newline \
  pi-volker-key-guard:volker-key-missing pi-github2-key-guard:github2-key-missing \
  pi-unknown-route-guard:unknown-route pi-route-sidecar-pinned:pinned-route \
  pi-resume-recorded-account:resume-recorded pi-provider-account:provider-account \
  pi-source-auth-env:source-env pi-session-sidecar:session-sidecar \
  pi-stdin-closed:stdin-closed pi-402-outcome:quota-outcome \
  pi-account-block-run:quota-block pi-key-selected-export:github2-key-export \
  pi-key-volker-export:volker-key-export pi-key-unselected-unset:unselected-key-unset \
  pi-volker-key-xtrace:xtrace-key pi-github2-key-xtrace:xtrace-key \
  pi-error-outcome:outcome-error pi-nonzero-exit-outcome:outcome-rc \
  pi-success-stop-only:outcome-stop-other pi-context-full-missing:outcome-length \
  pi-context-full-order:outcome-length pi-context-full-continued:outcome-length \
  pi-tool-call-no-text-success:outcome-tool-call \
  pi-empty-completion-class:outcome-empty pi-thinking-only-class:outcome-empty \
  pi-uncommitted-class:outcome-uncommitted pi-no-report-class:outcome-no-report \
  pi-worktree-git-fact:repo-not-a-worktree \
  pi-status-fail-closed:git-unreadable pi-continue-live-stream:retry-stream \
  pi-continue-bound:retry-bound pi-continue-class:no-retry-classes \
  pi-continue-exhausted:outcome-empty pi-continue-prompt-file:prompt-file \
  pi-continue-bound-validation:retry-validation \
  pi-report-unset-skips:report-unset \
  pi-run-name-refusal-overwrites:refusal-own-record \
  pi-run-name-refusal-overwrites-records:refusal-keeps-records \
  pi-record-owner-before-accounts:refusal-keeps-records \
  pi-record-owner-before-credentials:refusal-keeps-records \
  pi-done-removed-before-credentials:refusal-keeps-records \
  pi-route-written-before-credentials:refusal-keeps-records \
  pi-force-retire-early:refusal-keeps-records \
  pi-force-retire-before-credentials:refusal-keeps-records \
  pi-resume-block-inverted:accepted-resume-records \
  pi-record-owner-new-only:accepted-resume-records \
  pi-mode-value-guard:mode-value pi-mode-argv-append-dropped:review-argv \
  pi-mode-jsonl-session-id-allowed:session-id \
  pi-mode-unknown-session-allowed:mode-resume-exact \
  pi-mode-stream-session-mismatch-allowed:mode-resume-mismatch \
  pi-mode-claimed-name-reread-dropped:mode-claimed-name-reread \
  pi-mode-argv-missing-guard:mode-no-argv-file \
  pi-mode-argv-empty-guard:mode-empty-argv \
  pi-mode-record-not-written:mode-record pi-mode-record-written-before-refusal:mode-not-written-on-refusal \
  pi-mode-sticky-refusal-dropped:mode-sticky \
  pi-mode-record-ignored:mode-sticky pi-mode-narrow-dropped:mode-sticky \
  pi-mode-invalid-record-guessed:mode-sticky pi-mode-evidence-dropped:mode-evidence \
  pi-mode-extra-args-allowed:mode-extra-args \
  pi-mode-extra-args-list-dropped:mode-extra-args \
  pi-mode-rules-file-refusal-dropped:mode-rules-file \
  pi-mode-prompt-dropped:mode-prompt pi-mode-local-env-flip:mode-local-env \
  pi-yield-block-append-dropped:yield-block-prompt \
  pi-yield-block-review-mode:yield-block-prompt \
  pi-yield-block-continuation-dropped:yield-block-prompt \
  pi-yield-block-file-refusal-dropped:yield-block-refused \
  pi-yield-block-threshold-guard-dropped:yield-block-refused \
  pi-yield-block-policy-ignored:yield-block-threshold \
  pi-yield-block-soft-hard-order-dropped:yield-block-refused \
  pi-yield-block-own-run-dedupe-dropped:yield-block-dedupe \
  pi-yield-block-own-run-dedupe-wrong-run:yield-block-dedupe \
  pi-yield-block-post-claim-mode-dropped:mode-claimed-name-reread \
  pi-mode-session-thread-ignored:mode-session-thread \
  pi-mode-thread-evidence-dropped:mode-session-thread \
  pi-mode-stream-review-ignored:mode-stream-review \
  pi-mode-review-material-unreadable-allowed:mode-review-material-unreadable \
  pi-mode-retired-session-not-preserved:mode-stream-review \
  pi-mode-session-write-dropped:mode-session-thread \
  pi-mode-session-implementer-refusal-dropped:mode-session-thread \
  pi-mode-session-thread-invalid-record-guessed:mode-session-thread \
  pi-mode-session-record-ignored:mode-session-record \
  pi-mode-session-monotonic-dropped:mode-session-record \
  pi-mode-session-invalid-record-guessed:mode-session-record \
  pi-mode-session-implementer-as-review:mode-session-implementer; do
  pi_mutant=${pi_case%%:*}
  pi_focus=${pi_case#*:}
  expect_killed "$pi_mutant" \
    env PI_TEST_FOCUS="$pi_focus" PI_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/$pi_mutant.sh" \
      bash "$SCRIPT_DIR/test-pi-impl.sh"
done
for pi_pidns_case in \
  pi-pidns-no-user-namespace:argv pi-pidns-no-pid-namespace:argv \
  pi-pidns-no-die-with-parent:argv pi-pidns-no-root-bind:argv \
  pi-pidns-tmux-perms-not-private:argv pi-pidns-no-tmux-tmpfs:argv \
  pi-pidns-no-docker-api-tmpfs:argv pi-pidns-keeps-docker-host:argv \
  pi-pidns-keeps-tmux:argv pi-pidns-keeps-tmux-pane:argv \
  pi-pidns-docker-socket-uncovered:docker-socket \
  pi-pidns-keeps-route-keys:key-strip pi-pidns-strips-one-key-name:key-strip \
  pi-pidns-fail-open:fail-closed pi-pidns-command-status-zero:command-status; do
  pi_pidns_mutant=${pi_pidns_case%%:*}
  pi_pidns_focus=${pi_pidns_case#*:}
  expect_killed "$pi_pidns_mutant" \
    env PI_PIDNS_TEST_FOCUS="$pi_pidns_focus" \
      PI_PIDNS_WORKER_SCRIPT="$ROOT/mutants/scripts/controller/$pi_pidns_mutant" \
      bash "$SCRIPT_DIR/test-pi-pidns.sh"
done
for pi_pidns_wrapper_case in \
  pi-pidns-signal-dispositions-dropped:signals \
  pi-pidns-python-startup-unisolated:startup-env; do
  pi_pidns_wrapper_mutant=${pi_pidns_wrapper_case%%:*}
  pi_pidns_wrapper_focus=${pi_pidns_wrapper_case#*:}
  expect_killed "$pi_pidns_wrapper_mutant" \
    env PI_PIDNS_TEST_FOCUS="$pi_pidns_wrapper_focus" \
      PI_PIDNS_WRAPPER_SCRIPT="$ROOT/mutants/scripts/controller/$pi_pidns_wrapper_mutant" \
      bash "$SCRIPT_DIR/test-pi-pidns.sh"
done
for pi_launch_case in \
  pi-pidns-args-dropped:pidns-argv \
  pi-pidns-project-extensions-enabled:pidns-argv \
  pi-pidns-preflight-dropped:pidns-preflight \
  pi-pidns-extension-check-dropped:pidns-preflight \
  pi-pidns-extension-args-allowed:pidns-extra-args \
  pi-session-scan-python-not-isolated:pidns-python-stdin \
  pi-run-inspection-python-not-isolated:pidns-python-stdin; do
  pi_launch_mutant=${pi_launch_case%%:*}
  pi_launch_focus=${pi_launch_case#*:}
  expect_killed "$pi_launch_mutant" \
    env PI_TEST_FOCUS="$pi_launch_focus" \
      PI_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/$pi_launch_mutant.sh" \
      bash "$SCRIPT_DIR/test-pi-impl.sh"
done
for pi_live_case in \
  pi-live-atomic:live-atomic pi-live-tool-in-flight:live-wrapper \
  pi-live-missing-fact:live-snapshot pi-live-usage-trend:live-usage-trend \
  pi-live-tokens-zero-as-measurement:live-usage-trend \
  pi-live-progress-stream-only:live-progress \
  pi-live-progress-counts-agent:live-progress \
  pi-live-progress-counts-sidecar:live-progress \
  pi-live-progress-any-change:live-progress \
  pi-live-progress-sum-delta:live-progress \
  pi-live-progress-churn-resets-baseline:live-progress \
  pi-live-progress-pid-recycle:live-progress \
  pi-live-progress-lift-unmeasured:live-progress \
  pi-live-progress-measured-kept:live-progress \
  pi-live-progress-null-clamped:live-progress \
  pi-live-progress-tool-start:live-progress \
  pi-live-progress-silent-cap:live-progress \
  pi-live-tool-output-progress:live-snapshot \
  pi-live-steering-includes-wrapper:live-progress \
  job-status-stall-threshold:status-states job-status-hung-tool:status-states \
  job-status-hung-without-progress:status-states \
  job-status-progress-unknown-as-hung:status-states \
  job-status-progress-unmeasured-as-measured:status-states \
  job-status-progress-absent-flag-as-measured:status-states \
  job-status-hung-tool-command:status-states job-status-steer-target:status-states \
  job-status-since-commit-unqualified:status-states \
  job-status-tokens-last-report:status-states \
  job-status-default-stall:status-defaults job-status-default-hung:status-defaults \
  job-status-wrapper-dead:status-states job-status-finished:status-states \
  job-status-verdict-scan-line1:status-states \
  job-status-no-live:status-states; do
  pi_live_mutant=${pi_live_case%%:*}
  pi_live_focus=${pi_live_case#*:}
  if [[ $pi_live_mutant == job-status* ]]; then
    expect_killed "$pi_live_mutant" \
      env PI_TEST_FOCUS="$pi_live_focus" \
        JOB_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/$pi_live_mutant.sh" \
        bash "$SCRIPT_DIR/test-pi-impl.sh"
  else
    expect_killed "$pi_live_mutant" \
      env PI_TEST_FOCUS="$pi_live_focus" \
        PI_LIVE_SCRIPT="$ROOT/mutants/scripts/controller/$pi_live_mutant.py" \
        bash "$SCRIPT_DIR/test-pi-impl.sh"
  fi
done
for pi_doc_mutant in README-pi-route-table DESIGN-pi-402-classification CONSUMER-pi-launch-route \
                     README-long-tool-state README-steering-action README-died-state \
                     DESIGN-long-tool-rationale CONSUMER-steering-target CONSUMER-codex-marker-shape \
                     CONSUMER-pi-thinking-not-recorded; do
  case $pi_doc_mutant in
    README-pi-route-table|README-long-tool-state|README-steering-action|README-died-state) doc_env=README_SOURCE ;;
    DESIGN-pi-402-classification|DESIGN-long-tool-rationale) doc_env=DESIGN_SOURCE ;;
    CONSUMER-*) doc_env=CONSUMER_SOURCE ;;
  esac
  doc_path="$ROOT/mutants/scripts/controller/$pi_doc_mutant.md"
  expect_killed "$pi_doc_mutant" env PI_TEST_FOCUS=docs "$doc_env=$doc_path" bash "$SCRIPT_DIR/test-pi-impl.sh"
done
for od_pi_case in \
  od-pi-402-reset-detection:quota-block od-pi-session-event-id:session-event-id \
  od-pi-route-thread-map:session-event-id od-pi-blocked-account-selection:blocked-skip \
  od-pi-resume-blocked-fallback:resume-fallback \
  od-pi-resume-both-blocked-exit:both-blocked-resume od-pi-unknown-reset-default:quota-reset; do
  od_pi_mutant=${od_pi_case%%:*}
  od_pi_focus=${od_pi_case#*:}
  expect_killed "$od_pi_mutant" \
    env PI_TEST_FOCUS="$od_pi_focus" \
      PI_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/$od_pi_mutant/pi-impl.sh" \
      bash "$SCRIPT_DIR/test-pi-impl.sh"
done
expect_killed od-blocked-account-selection \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-blocked-account-selection/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-prefer-expiring-window \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-prefer-expiring-window/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-preference-value-guard \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-preference-value-guard/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-insufficient-balance-detection \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-insufficient-balance-detection/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-unknown-reset-default-block \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-unknown-reset-default-block/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-unknown-reset-knob \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-unknown-reset-knob/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-unknown-block-invalid-value-fallback \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-unknown-block-invalid-value-fallback/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-preserve-later-block \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-preserve-later-block/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-catalog-guard-before-start-record \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-catalog-guard-before-start-record/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-manual-resume-blocked-fallback \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-manual-resume-blocked-fallback/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
for gateway_mutant in od-gateway-text-detection od-gateway-text-anchor od-gateway-text-event-type; do
  expect_killed "$gateway_mutant" \
    env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/$gateway_mutant/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
done
for gateway_mutant in usage-retry-gateway-text usage-retry-gateway-anchor usage-retry-gateway-event-type; do
  expect_killed "$gateway_mutant" \
    env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/$gateway_mutant.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
done
expect_killed od-reject-unknown-state-fields \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-reject-unknown-state-fields/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-numeric-state-fields \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-numeric-state-fields/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-both-blocked-exit-code \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-both-blocked-exit-code/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-state-path-absolute-guard \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/od-state-path-absolute-guard/codex-impl.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed od-exclusive-state-flock \
  env CONTROLLER_OD_ACCOUNTS_SCRIPT="$ROOT/mutants/scripts/controller/od-exclusive-state-flock/opendesign-accounts.py" \
    bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed od-resume-blocked-fallback \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/od-resume-blocked-fallback/resume-usage-limited.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed codex-autoresume-bound \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-autoresume-bound.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed codex-autoresume-invocation-stream \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-autoresume-attempt-stream.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
expect_killed codex-autoresume-limit-validation \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-autoresume-limit-validation.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed controller-runs-dir-environment-override \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-run-dir-override.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed controller-config-skip-statement-lines \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-skip-statement-lines.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
expect_killed controller-config-keep-bad-expansion \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-keep-bad-expansion.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
expect_killed controller-config-literal-ansi-c \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-literal-ansi-c.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
expect_killed controller-config-swallow-host-refusal \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-swallow-host-refusal.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
# Step 6 (2026-12-29): the default configuration source is `toml`, with the
# AGCTL_CONTROLLER_CONFIG_LEGACY=1 rollback. Each mutant restores one measured defect.
expect_killed controller-config-source-default-legacy \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-source-default-legacy.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
expect_killed controller-config-source-drop-legacy-override \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/controller-config-source-drop-legacy-override.sh" \
    bash "$SCRIPT_DIR/test-controller-config.sh"
# The thinking default lives in the centralised config set now, so this mutant is a
# VARIANT DIRECTORY (wrapper + lib.sh + .env.controller), addressed as <dir>/pi-impl.sh
# like the lib-wrapper mutants above -- not a single .sh beside the others.
expect_killed pi-default-high-thinking \
  env PI_TEST_FOCUS=default-thinking PI_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/pi-default-thinking/pi-impl.sh" \
    bash "$SCRIPT_DIR/test-pi-impl.sh"
expect_killed resume-usage-limit-detection \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-usage-detection.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed usage-retry-insufficient-balance \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/usage-retry-insufficient-balance.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-future-dated-retry \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-future-retry.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-skip-list-guard \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-skip-list.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-route-sidecar-guard \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-route-sidecar.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-route-value-guard \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-route-value.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-sol-route-guard \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-sol-route.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-max-age-validation \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-max-age-validation.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-excluded-prefixes \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-excluded-prefixes.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-worktree-map \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-worktree-map.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-live-wrapper \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-live-wrapper.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed resume-claim-lock \
  env RESUME_USAGE_LIMITED_SCRIPT="$ROOT/mutants/scripts/controller/resume-claim-lock.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed start-after-time-guard \
  env START_AFTER_SCRIPT="$ROOT/mutants/scripts/controller/start-after-time-guard.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed start-after-target-validation \
  env START_AFTER_SCRIPT="$ROOT/mutants/scripts/controller/start-after-target-validation.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed gate-run-distinct-lock-guard \
  env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-distinct-locks.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed gate-run-absolute-lock-guard \
  env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-absolute-locks.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed gate-run-poll-both-final-wait-locks \
  env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-poll-second-slot.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed gate-run-refusal-names-example \
  env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-refusal-example.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
for gate_slots_mutant in slots-range slots-default one-slot-needs-gate2 one-slot-message lock-dir-absolute lock-dir-unused-below-three \
                         distinct-detail two-slot-distinct-oneline first-pass-last-slot poll-last-slot poll-open-last-slot fd-shared fd-first-slots \
                         slot-label lock-held-while-running wait-two wait-many wait-one progress-many progress-two progress-one labels-join exit-code \
                         psi-threshold psi-window psi-unreadable-quiet psi-unreadable-waits psi-unreadable-in-wait psi-timeout-rc psi-bound psi-log-rate psi-first-pass-skip psi-poll-skip; do
  expect_killed "gate-run-$gate_slots_mutant" \
    env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-$gate_slots_mutant.sh" bash "$SCRIPT_DIR/test-gate-slots.sh"
done
for gate_lib_mutant in derive-default-dir derive-dir-slash derive-name derive-range; do
  expect_killed "gate-run-lib-$gate_lib_mutant" \
    env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-lib-$gate_lib_mutant/gate-run.sh" bash "$SCRIPT_DIR/test-gate-slots.sh"
done
expect_killed job-any-sol-trailer \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-any-sol-trailer.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-sol-route-exact-trailer \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-sol-route-trailer.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-any-multi-trailer-allowed-set \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-any-multi-trailer.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-usage-limit-dominates-message-flags \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-usage-limit-message-flags.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed job-reattach-container-evidence \
  env JOB_CHECK_SCRIPT="$ROOT/mutants/scripts/controller/job-check-reattach-evidence.sh" bash "$SCRIPT_DIR/test-job-check.sh"
expect_killed codex-stale-run-marker-guard \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-stale-run-markers.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed codex-stale-run-resume-mode \
  env CODEX_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/codex-stale-run-resume-mode.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed usage-retry-dated-parser \
  env CONTROLLER_LIB_SCRIPT="$ROOT/mutants/scripts/controller/usage-retry-time-only-lib.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed build-readback-budget-minimum \
  env BUILD_READBACK_SCRIPT="$ROOT/mutants/scripts/controller/build-readback-budget-minimum.py" bash "$SCRIPT_DIR/test-hardening-tools.sh"
expect_killed ctx-hooks-readback-budget-literal \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-readback-budget-literal.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-unknown-tail-option \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-unknown-tail-option.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-error-uses-help-tail \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-error-uses-help-tail.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-since-marker \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-since-marker.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-number-next \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-number-next.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-subagent-own \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-subagent-own.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-failure-record \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-failure-record.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-pressure-rearm \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-pressure-rearm.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-hard-timeout \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-hard-timeout.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-kind-wording \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-kind-wording.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-pattern-leak \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-pattern-leak.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-spawned-goal \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-spawned-goal.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-subagent-skip \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-subagent-skip.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed ctx-hooks-crash-log \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-crash-log.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
for ctx_mutant in subagent-path stale-check stale-age urge-wording agent-soft \
                  role-env read-order-newest merges-window state-walkup role-env-skip sid-state \
                  pressure-dir state-fallback force-at force-grace force-below force-agent allow-chain allow-root \
                  prune-keep prune-age first-action legacy-state handover-read allow-skill allow-scratch \
                  amp-chain script-path compact-boundary synthetic-fill force-drop grace-left limits-order \
                  precompact-force-drop; do
  expect_killed "ctx-hooks-$ctx_mutant" \
    env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-$ctx_mutant.py" bash "$SCRIPT_DIR/test-ctx-hooks.sh"
done
expect_killed resume-read-no-budget \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-no-budget.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
# CTL-105: both halves of the project-role derivation are scored -- the STATE.md
# requirement (drop it and a typo becomes a silent empty read) and the PI_CTL_NAME
# suffix (drop it and a managed pane cannot name its own role).
expect_killed resume-read-project-role-unguarded \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-project-role-unguarded.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
expect_killed resume-read-project-role-nopidns \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-project-role-nopidns.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
expect_killed resume-read-block-last-line \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-block-last-line.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
# CTL-186: `main` reads its OWN prime and NOT a shared programme copy. The old pair split PREFERENCE
# from FALLBACK; PROGRAM retirement removed the fallback, so the "no-fallback" mutant's defect class
# no longer exists and it is RETIRED (see the mutate-sources.py note). The surviving single mutant
# replaces main's own read with a glob of the shared copy, and the CTL-186 `not_contains
# PRIME-MAIN-MARKER` arm -- whose fixture still carries that marker as a POSITIVE CONTROL -- kills it.
expect_killed resume-read-main-prime-shared-only \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-main-prime-shared-only.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
# CTL-187: an EXPORTED session dir that is not main's must never supply main's rules.
expect_killed resume-read-main-prime-exported-dir \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-main-prime-exported-dir.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
# CTL-188: a session directory must not supply main's PRIME AT ALL -- not merely when the export names
# a FOREIGN role. This mutant takes the session dir wholesale (`session_dir main` then its PRIME.md),
# which the CTL-187/CTL-188 arms catch. It was STAGED and UNSCOPED at origin/main -- a mutant nobody
# scores is not a witness (CTL-190/CTL-192); wiring it here closes that orphan now that it stages.
expect_killed resume-read-main-prime-sessiondir \
  env RESUME_READ_SCRIPT="$ROOT/mutants/scripts/controller/resume-read-main-prime-sessiondir.sh" bash "$SCRIPT_DIR/test-resume-read.sh"
# CTL-190's two PROGRAM-slice mutants are RETIRED WITH THE PROGRAM RETIREMENT (2026-12-24): the slice
# they restored is gone, `$PROGRAM` no longer exists, and a mutant that reintroduces it dies on a
# `set -u` crash rather than on the `not_contains` witness (a FALSE kill). The `not_contains` arms
# themselves STAY in test-resume-read.sh as the live witness that no PROGRAM.md slice is served.
expect_killed ctl-session-main-prime-shared-glob \
  env CTL_SESSION_SCRIPT="$ROOT/mutants/scripts/controller/ctl-session-main-prime-shared-glob/ctl-session.py" bash "$SCRIPT_DIR/test-ctl-session.sh"
expect_killed pi-extra-args-not-restored \
  env PI_TEST_FOCUS=extra-args-empty PI_IMPL_SCRIPT="$ROOT/mutants/scripts/controller/pi-extra-args-not-restored.sh" bash "$SCRIPT_DIR/test-pi-impl.sh"
# A mistyped PI_CTL_PIDNS must refuse the launch; accepting it would move the
# sandbox boundary silently in whichever direction the typo resembled.
# The kill comes from the shell `fail()` on the legacy-source arm (not a TAP
# assertion), so the policy stays any-nonzero; the 2 TiB address-space ceiling
# + heap option are needed because test-pi-ctl.sh ends with `node --test`.
expect_killed_with_address_space_limit pi-ctl-pidns-typo-accepted 2147483648 \
  env NODE_OPTIONS=--max-old-space-size=256 \
    PI_CTL_PANE_SCRIPT="$ROOT/mutants/scripts/controller/pi-ctl-pidns-typo-accepted.sh" \
    bash "$SCRIPT_DIR/test-pi-ctl.sh"
expect_killed push-pipeline-exit-propagation \
  env PUSH_IMAGE_SCRIPT="$ROOT/mutants/scripts/controller/push-image-status.sh" bash "$SCRIPT_DIR/test-wrappers.sh"
for skills_mutant in skills-stamp-ownership skills-modified-clobber skills-stale-detection \
                     skills-dangling-symlink skills-check-exit skills-usage-range \
                     skills-dest-arity skills-install-failure skills-synced-guard skills-dry-run-writes; do
  expect_killed "$skills_mutant" \
    env SKILLS_SYNC_SCRIPT="$ROOT/mutants/scripts/controller/$skills_mutant.sh" bash "$SCRIPT_DIR/test-skills-sync.sh"
done
for cache_mutant in remote-gate-cache-inplace-publish remote-gate-cache-name-only-validity \
                    remote-gate-cache-lock-ignored remote-gate-cache-absent-as-refresh \
                    remote-gate-cache-identity-missing remote-gate-cache-stray-repo; do
  expect_killed "$cache_mutant" \
    env REMOTE_GATE_CACHE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/$cache_mutant.sh" \
      bash "$REPO_ROOT/scripts/netcup/runner/tests/test_remote_gate_cache.sh"
done
# shellcheck disable=SC2016 # $1 and $TESTER_VENV belong to the child bash
expect_killed remote-gate-collect-unbound-pass \
  env NETCUP_REMOTE_GATE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/remote-gate-collect-unbound-pass.py" \
    bash -c 'cd "$1/scripts/netcup" && "$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider \
      tests/test_remote_gate.py::test_collect_refuses_an_unbound_pass_and_leaves_no_pass_result' sh "$REPO_ROOT"
# shellcheck disable=SC2016 # $1 and $TESTER_VENV belong to the child bash
expect_killed remote-gate-base-after-pass-through \
  env NETCUP_REMOTE_GATE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/remote-gate-base-after-pass-through.py" \
    bash -c 'cd "$1/scripts/netcup" && "$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider \
      tests/test_remote_gate_repos.py::test_job_places_bundle_base_before_run_gate_pass_through' sh "$REPO_ROOT"
expect_killed queue-auto-pause-threshold \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-threshold.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-pause-write-failure-fallback \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-fallback.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-incomplete-resource-probe \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-probe.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-numeric-probe-validation \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-numeric-probe.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-pause-host-alias-validation \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-pause-alias.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-resume-host-alias-validation \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-resume-alias.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-results-section-guard \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-status-results.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-provider-identity-before-launch \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-run-identity.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-host-alias-validation \
  env QUEUE_SCRIPT="$ROOT/mutants-host-alias/scripts/netcup/runner/host-sat-queue.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-lane-shape-validation \
  env QUEUE_SCRIPT="$ROOT/mutants-queue-lane-shape/scripts/netcup/runner/host-sat-queue.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-stop-host-alias-guard \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-stop-alias.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-start-host-table-error \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-start-config.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-stop-host-table-error \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-stop-config.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed queue-controller-library-selection \
  env QUEUE_SCRIPT="$ROOT/mutants/scripts/netcup/runner/queue-controller-lib.sh" bash "$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh"
expect_killed ctl-status-fresh-results-guard \
  env CTL_STATUS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-status-fresh-results.sh" bash "$SCRIPT_DIR/test-ctl-status.sh"
for gate_run_profile_mutant in default override; do
  expect_killed "gate-run-profile-$gate_run_profile_mutant" \
    env GATE_RUN_SCRIPT="$ROOT/mutants/scripts/controller/gate-run-profile-$gate_run_profile_mutant.sh" bash "$SCRIPT_DIR/test-hardening-tools.sh"
done
for remote_gate_mutant in identity allow-list project-dir-guard slot-roundup weight-min oom-delta oom-slice-attribution oom-lane-local-ignored oom-any-cgroup-event verdict-anchor verdict-shard commit-binding commit-binding-unanchored slot-descriptors base-forward api-override runner-ref base-passthrough base-twice \
                          name-truncates-pid private-out-dir \
                          api-switch-ignored api-switch-lax \
                          old-env-silent old-env-one-dropped old-env-py-name old-env-dry-hold weights-unreadable-silent weights-missing-warns repo-name-default snapshot-fixed-name snapshot-leftover; do
  expect_killed "remote-gate-$remote_gate_mutant" \
    env REMOTE_GATE_SCRIPT="$ROOT/mutants/scripts/controller/remote-gate-$remote_gate_mutant.sh" bash "$SCRIPT_DIR/test-remote-gate.sh"
done
for chain_run_mutant in log-name remote-log-name marker-text stale-marker head-pin dirty-tree stop-on-fail stop-without-flag \
                        remote-base remote-commit remote-head-lookup remote-host-ambiguity launcher-check subdir-guard \
                        lane-name-guard lane-cwd default-launcher export-image export-socket profile-default unset-env unset-env-name; do
  expect_killed "chain-run-$chain_run_mutant" \
    env CHAIN_RUN_SCRIPT="$ROOT/mutants/scripts/controller/chain-run-$chain_run_mutant.sh" bash "$SCRIPT_DIR/test-chain-run.sh"
done
for doctor_mutant in tool-flock-severity tool-docker-severity home-missing env-missing env-syntax env-stray hosts-missing hosts-ssh-shape \
                     hosts-guard hosts-lanes-shape hosts-lanes-warn hosts-api-exec hosts-key-missing hosts-key-mode hosts-pin hosts-pin-devnull hosts-pin-devnull-ok hosts-strict \
                     hosts-nopin hosts-leak allow-unknown allow-unset remote-file-split image-absent image-exact-name image-unreachable \
                     image-no-docker image-toml pinned-warn pinned-logs pinned-scan pinned-home profile-default gate-lock-unset gate-lock-absolute gate-lock-parent gate-lock-distinct gate-slots-invalid gate-slots-print gate-slots-default-print gate-slots-leak gate-slots-fallback gate-slot2-one-slot gate-derived-check gate-derived-range gate-lock-dir-absolute gate-lock-dir-unused gate-collide-pair-text gate-derived-fix dir-missing dir-writable \
                     symlink-detect residency-ignore residency-outside residency-runs json exit-code usage-exit hygiene-default; do
  # Only the non-root block of the doctor test can kill this one: as root it is reported skipped, never killed.
  if [[ $doctor_mutant == dir-writable && $(id -u) == 0 ]]; then
    echo "SKIPPED: ctl-doctor-$doctor_mutant (its test block needs a non-root uid)"
    continue
  fi
  expect_killed "ctl-doctor-$doctor_mutant" \
    env CTL_DOCTOR_SCRIPT="$ROOT/mutants/scripts/controller/ctl-doctor-$doctor_mutant.sh" bash "$SCRIPT_DIR/test-ctl-doctor.sh"
done
for doctor_lib_mutant in readonly-mkdir readonly-resolve configured-home configured-runs; do
  expect_killed "ctl-doctor-lib-$doctor_lib_mutant" \
    env CTL_DOCTOR_SCRIPT="$ROOT/mutants/scripts/controller/doctor-lib-$doctor_lib_mutant/ctl-doctor.sh" bash "$SCRIPT_DIR/test-ctl-doctor.sh"
done
for hygiene_mutant in state-default heading-paren d3-declares-anywhere; do
  expect_killed "ctl-hygiene-$hygiene_mutant" \
    env CTL_HYGIENE_SCRIPT="$ROOT/mutants/scripts/controller/ctl-hygiene-$hygiene_mutant.sh" bash "$SCRIPT_DIR/test-ctl-hygiene.sh"
done
for backup_mutant in cap jsonl git-dir work-tree unset relative list-only mode follow-links sidecar verify-compare runs-state \
                     remote-summaries empty overwrite link-targets hardlink-targets chmod-existing chmod-never verify-empty verify-no-sidecar linked-detect linked-members; do
  expect_killed "ctl-state-backup-$backup_mutant" \
    env CTL_STATE_BACKUP_SCRIPT="$ROOT/mutants/scripts/controller/ctl-state-backup-$backup_mutant.sh" bash "$SCRIPT_DIR/test-ctl-state-backup.sh"
done
for dev_mutant in ticket-hold psi-threshold psi-file psi-full-line image-id quoting cleanup-by-cid banner-dirty git-ro tty-env; do
  expect_killed "dev-$dev_mutant" \
    env DEV_SCRIPT="$ROOT/mutants/scripts/controller/dev-$dev_mutant" "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test_dev.py"
done
for profile_mutant in image-regex work-mount; do
  expect_killed "dev-profile-$profile_mutant" \
    env DEV_PROFILE_SCRIPT="$ROOT/mutants/scripts/controller/dev-profile-$profile_mutant" "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test_dev.py"
done
# Node 26's process-isolated test runner starts a child process per test file
# and inherits NODE_OPTIONS into that child. A finite 2 TiB address-space cap
# leaves about 0.7 TiB beyond V8's optional 1 TiB sandbox region plus roughly
# 320 GiB of guards, and also covers the pointer-compression cage, code range,
# external/trusted pointer tables and Wasm guard mappings. NODE_OPTIONS caps
# each Node process's old space at 256 MiB; the lane's existing cgroup memory
# ceiling remains the real-memory cap. Node-invoking checks get the larger cap
# (the pi-ctl mutants below, pi-ctl-pidns-typo-accepted above, and
# context-policy-grace-one-short below).
# See Node's test isolation and CLI docs, and V8's sandbox layout:
# https://nodejs.org/api/test.html#child-process-option-inheritance
# https://nodejs.org/api/cli.html#--max-old-space-size-size-in-mib
# https://github.com/v8/v8/blob/main/src/sandbox/sandbox.h
# https://github.com/nodejs/node/blob/main/deps/v8/include/v8-internal.h
for pi_ctl_mutant in claim-before-inject name-validation agent-end-only wrapper-required root-symlink-components inherited-flock-required \
                     queued-claim-reinjected queued-wakeup-reinjected async-rejection-report-too-late queued-reset-skipped claimed-notice-suppressed prime-context-omitted original-goal-not-persisted monitor-notice-captured-as-goal prime-repeats-on-resume original-goal-cache-not-reset reload-treated-as-fresh monitor-keeps-route-keys; do
  expect_assertion_killed_with_address_space_limit "pi-ctl-$pi_ctl_mutant" 2147483648 \
    env NODE_OPTIONS=--max-old-space-size=256 \
      PI_CTL_CORE_MODULE="$ROOT/mutants/scripts/controller/pi-ctl-$pi_ctl_mutant/core.mjs" \
      bash "$SCRIPT_DIR/test-pi-ctl.sh"
done
for pi_ctl_send_mutant in pi-ctl-send-symlink-ignored pi-ctl-send-not-atomic pi-ctl-send-size-ignored pi-ctl-send-root-check-dropped; do
  expect_killed "pi-ctl-send-$pi_ctl_send_mutant" \
    env PI_CTL_SEND_SCRIPT="$ROOT/mutants/scripts/controller/$pi_ctl_send_mutant.sh" \
      bash "$SCRIPT_DIR/test-pi-ctl-send.sh"
done
for pi_ctl_bridge_mutant in bridge-prints-repeatedly bridge-ack-report-not-persisted bridge-ack-timeout-ignored; do
  expect_assertion_killed_with_address_space_limit "pi-ctl-$pi_ctl_bridge_mutant" 2147483648 \
    env NODE_OPTIONS=--max-old-space-size=256 \
      PI_CTL_BRIDGE_MODULE="$ROOT/mutants/scripts/controller/pi-ctl-$pi_ctl_bridge_mutant/bridge.mjs" \
      bash "$SCRIPT_DIR/test-pi-ctl.sh"
done

# Brief C2 (2026-12-28): mutants for the ten production files the ctl start/resume topic contract
# changed. Each test takes its subject from a test-side seam (see the files' `*_SCRIPT` vars).
for ctl_start_mutant in ctl-start-fence-short ctl-start-state-overwrite ctl-start-commit-no-register; do
  expect_killed "$ctl_start_mutant" \
    env CTL_START_SCRIPT="$ROOT/mutants/scripts/controller/$ctl_start_mutant.py" \
      bash "$SCRIPT_DIR/test-ctl-start.sh"
done
expect_killed topic-claude-window-busy-frame-ready \
  env CW_SCRIPT="$ROOT/mutants/scripts/controller/topic-claude-window-busy-frame-ready/claude-window.sh" \
    bash "$SCRIPT_DIR/test-claude-window.sh"
for claude_window_mutant in live-pane-replaced ignore-tmux-prose-ok commit-skipped; do
  expect_killed "topic-claude-window-$claude_window_mutant" \
    env CLAUDE_WINDOW_SCRIPT="$ROOT/mutants/scripts/controller/topic-claude-window-$claude_window_mutant/claude-window.sh" \
      bash "$SCRIPT_DIR/test-ctl-start.sh"
done
expect_killed "topic-codex-window-busy-frame-ready" \
  env CW_SCRIPT="$ROOT/mutants/scripts/controller/topic-codex-window-busy-frame-ready/codex-window.sh" \
    bash "$SCRIPT_DIR/test-codex-window.sh"
for codex_window_mutant in commit-skipped live-pane-replaced ignore-tmux-prose-ok exit-hook-dropped exit-marker-ignored; do
  expect_killed "topic-codex-window-$codex_window_mutant" \
    env CW_SCRIPT="$ROOT/mutants/scripts/controller/topic-codex-window-$codex_window_mutant/codex-window.sh" \
      bash "$SCRIPT_DIR/test-codex-window.sh"
done
for ctl_mutant in review-not-canonical py-backend-via-bash harness-row-codex-resume role-vocab-drops-series; do
  expect_killed "topic-ctl-$ctl_mutant" \
    env CTL_SCRIPT="$ROOT/mutants/scripts/controller/topic-ctl-$ctl_mutant/ctl" bash "$SCRIPT_DIR/test-ctl.sh"
done
for compact_mutant in seq-restarts rotates-newest rotates-descending decision-heading-anywhere pointer-strip-skipped pointer-collapse-skipped; do
  expect_killed "ctl-compact-$compact_mutant" \
    env CTL_COMPACT_SCRIPT="$ROOT/mutants/scripts/controller/ctl-compact-$compact_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py"
done
# AGC-84: register-keeps-old-row moved with register_session into agctl/controller/persistence.py
# (staged as mutants-persist-<name>/ with its own mutated agctl/src beside the controller set).
expect_killed "ctl-compact-register-keeps-old-row" \
  env CTL_COMPACT_SCRIPT="$ROOT/mutants-persist-ctl-compact-register-keeps-old-row/scripts/controller/ctl-compact.py" \
    "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py"
for persistence_mutant in plan-pointer-dropped state-pointer-dropped release-unprovable state-fm-dropped; do
  expect_killed "ctl-persistence-$persistence_mutant" \
    env CTL_PERSISTENCE_SCRIPT="$ROOT/mutants/scripts/controller/ctl-persistence-$persistence_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-persistence.py"
done
for resume_prose_mutant in extract-key-invented format-mismatch-allowed; do
  expect_killed "ctl-resume-prose-$resume_prose_mutant" \
    env CTL_RESUME_PROSE_SCRIPT="$ROOT/mutants/scripts/controller/ctl-resume-prose-$resume_prose_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -I "$SCRIPT_DIR/test-ctl-resume-prose.py"
done
# AGC-84: oldest-wins and pi-fallback-empty moved with their functions into
# agctl/src/agctl/controller/transcripts.py (staged as mutants-transcripts-<name>/ with its own
# mutated agctl/src beside the controller set; the verb still loads it from SCRIPT_DIR.parents[1]).
for transcripts_mutant in oldest-wins pi-fallback-empty; do
  expect_killed "ctl-resume-prose-$transcripts_mutant" \
    env CTL_RESUME_PROSE_SCRIPT="$ROOT/mutants-transcripts-ctl-resume-prose-$transcripts_mutant/scripts/controller/ctl-resume-prose.py" \
      "${TESTER_VENV:?}/bin/python" -I "$SCRIPT_DIR/test-ctl-resume-prose.py"
done
for state_edit_mutant in stale-plan-applied removes-newest archive-skipped ambiguous-first-wins seq-not-bumped; do
  expect_killed "ctl-state-edit-$state_edit_mutant" \
    env CTL_STATE_EDIT_SCRIPT="$ROOT/mutants/scripts/controller/ctl-state-edit-$state_edit_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-state-edit.py"
done
for state_rotate_mutant in resorts-order empty-allowed no-preamble pointer-stack noop-collapse-skipped; do
  expect_killed "ctl-state-rotate-$state_rotate_mutant" \
    env CTL_STATE_ROTATE_SCRIPT="$ROOT/mutants/scripts/controller/ctl-state-rotate-$state_rotate_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-state-rotate.py"
done
for decisions_mutant in fold-archive-skipped fold-pointer-unrecognised; do
  expect_killed "ctl-decisions-$decisions_mutant" \
    env CTL_DECISIONS_SCRIPT="$ROOT/mutants/scripts/controller/ctl-decisions-$decisions_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-decisions.py"
done
for session_dir_mutant in containment-dropped slash-id-accepted old-row-kept no-seed; do
  expect_killed "ctl-session-dir-$session_dir_mutant" \
    env CTL_SESSION_DIR_SCRIPT="$ROOT/mutants/scripts/controller/ctl-session-dir-$session_dir_mutant.sh" \
      bash "$SCRIPT_DIR/test-ctl-session-dir.sh"
done
for wait_mutant in any-token dead-pane-alive session-not-moved paste-success-before-check commit-skipped; do
  expect_killed "pi-ctl-wait-$wait_mutant" \
    env PI_CTL_WAIT_SCRIPT="$ROOT/mutants/scripts/controller/pi-ctl-wait-$wait_mutant.sh" \
      bash "$SCRIPT_DIR/test-pi-ctl-wait.sh"
done

# Brief I (Step 0/1 follow-ups): register_session guards, prepared publication receipt, pi-ctl
# validation/confirmation/emergency/derivation, CTL_REGISTER_DEFERRED guard and launcher exports,
# and the waiter's composer probe / receipt file.
for compact_mutant in prepared-receipt-schema prepared-receipt-no-opid; do
  expect_killed "ctl-compact-$compact_mutant" \
    env CTL_COMPACT_SCRIPT="$ROOT/mutants/scripts/controller/ctl-compact-$compact_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py"
done
# Step 7B: the compaction executor gate, the deterministic operation id and the detached launch.
for compact_mutant in executor-gate-ignored operation-id-not-derived detached-not-set; do
  expect_killed "ctl-compact-$compact_mutant" \
    env CTL_COMPACT_SCRIPT="$ROOT/mutants/scripts/controller/ctl-compact-$compact_mutant.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py"
done
# AGC-84: moved into agctl/controller/persistence.py -> variant tree with mutated agctl/src.
for compact_mutant in expected-prior-ignored unreadable-index-as-empty prior-bases-pre-lock; do
  expect_killed "ctl-compact-$compact_mutant" \
    env CTL_COMPACT_SCRIPT="$ROOT/mutants-persist-ctl-compact-$compact_mutant/scripts/controller/ctl-compact.py" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py"
done
# AGC-84: persistence.py's own mutants, judged through the agctl suite (test_persistence.py) with
# PYTHONPATH pointing the import of `agctl.controller.persistence` at the mutated copied package.
for persistence_mutant in write-binding-symlink-allowed binding-schema-drift contiguity-duplicates-ignored resolve-conflict-not-reported; do
  expect_killed "ctl-persistence-$persistence_mutant" \
    env PYTHONPATH="$ROOT/mutants-persist-ctl-persistence-$persistence_mutant/agctl/src:$REPO_ROOT/libraries/cli-extended/src" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$REPO_ROOT/agctl/tests/test_persistence.py"
done
# AGC-84 read-side helper (scripts/controller/ctl-read-geometry.py): the persistence export gate
# (a raised one) and the helper's own conflict refusal, judged by test-ctl-read-geometry.py.
expect_killed ctl-persistence-state-base-export-unowned \
  env CTL_READ_GEOMETRY_SCRIPT="$ROOT/mutants-persist-ctl-persistence-state-base-export-unowned/scripts/controller/ctl-read-geometry.py" \
    python3 -I "$SCRIPT_DIR/test-ctl-read-geometry.py"
expect_killed ctl-read-geometry-conflict-guessed \
  env CTL_READ_GEOMETRY_SCRIPT="$ROOT/mutants/scripts/controller/ctl-read-geometry-conflict-guessed.py" \
    python3 -I "$SCRIPT_DIR/test-ctl-read-geometry.py"
for pi_ctl_mutant in no-receipt-compaction-allowed prepared-session-bind-ignored emergency-flag-ignored confirmation-without-threshold force-line-ignores-override; do
  expect_assertion_killed_with_address_space_limit "pi-ctl-$pi_ctl_mutant" 2147483648 \
    env NODE_OPTIONS=--max-old-space-size=256 \
      PI_CTL_CORE_MODULE="$ROOT/mutants/scripts/controller/pi-ctl-$pi_ctl_mutant/core.mjs" \
      bash "$SCRIPT_DIR/test-pi-ctl.sh"
done
expect_killed ctx-hooks-deferred-guard-ignored \
  env CTX_HOOKS_SCRIPT="$ROOT/mutants/scripts/controller/hooks/ctx-hooks-deferred-guard-ignored.py" \
    bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed topic-claude-window-deferred-export-dropped \
  env CW_SCRIPT="$ROOT/mutants/scripts/controller/topic-claude-window-deferred-export-dropped/claude-window.sh" \
    bash "$SCRIPT_DIR/test-claude-window.sh"
expect_killed topic-claude-window-empty-row-gate-dropped \
  env CW_SCRIPT="$ROOT/mutants/scripts/controller/topic-claude-window-empty-row-gate-dropped/claude-window.sh" \
    bash "$SCRIPT_DIR/test-claude-window.sh"
expect_killed topic-pi-ctl-launch-deferred-export-dropped \
  env PI_CTL_LAUNCH_SCRIPT="$ROOT/mutants/scripts/controller/topic-pi-ctl-launch-deferred-export-dropped/pi-ctl-launch.sh" \
    PI_CTL_REPO_ROOT="$REPO_ROOT" bash "$SCRIPT_DIR/test-pi-ctl.sh"
for wait_mutant in composer-probe-skipped receipt-not-published failed-final-ok; do
  expect_killed "pi-ctl-wait-$wait_mutant" \
    env PI_CTL_WAIT_SCRIPT="$ROOT/mutants/scripts/controller/pi-ctl-wait-$wait_mutant.sh" \
      bash "$SCRIPT_DIR/test-pi-ctl-wait.sh"
done

# Step 6 slice 3b: the Node mirror of the shared context policy (scripts/controller/context-policy.mjs).
# It is a TAP/assert check (node --test) and needs the 2 TiB address-space
# ceiling + heap option: the default 1 GiB cap dies at V8 startup (status 133).
expect_assertion_killed_with_address_space_limit context-policy-grace-one-short 2147483648 \
  env NODE_OPTIONS=--max-old-space-size=256 \
    CONTEXT_POLICY_MODULE="$ROOT/mutants/scripts/controller/context-policy-grace-one-short.mjs" \
    node --test --test-timeout=60000 --test-reporter=tap "$SCRIPT_DIR/test-context-adapter-parity.mjs"
# CTL-239 (S3): the pane-died exit hook and harness-exited predicate in lib.sh, judged through
# the real-tmux scratch-socket witness with the mutated lib beside ctl-pane.sh.
for pane_exit_mutant in pane-exit-hook-respawn-dropped pane-exit-hook-marker-dropped pane-exit-harness-exited-marker-ignored; do
  expect_killed "pane-exit-shell-$pane_exit_mutant" \
    env CTL_PANE_SCRIPT="$ROOT/mutants/scripts/controller/pane-exit-shell-$pane_exit_mutant/ctl-pane.sh" \
      bash "$SCRIPT_DIR/test-pane-exit-shell.sh"
done

# Step 7A: the wrapper template bridge (ctl-templates.py) and the lib.sh flat fallback.
expect_killed ctl-templates-rules-wrong-role \
  env CTL_TEMPLATES_SCRIPT="$ROOT/mutants/scripts/controller/ctl-templates-rules-wrong-role.py" \
    python3 -I "$SCRIPT_DIR/test-ctl-templates.py"
for template_lib_mutant in ctl-templates-rules-fallback-wrong ctl-templates-yield-prime-dropped; do
  expect_killed "$template_lib_mutant" \
    env LIB_SCRIPT="$ROOT/mutants/scripts/controller/$template_lib_mutant.sh" \
      python3 -I "$SCRIPT_DIR/test-ctl-templates.py"
done
expect_killed claude-job-rules-text-dropped \
  env CLAUDE_JOB_SCRIPT="$ROOT/mutants/scripts/controller/claude-job-rules-text-dropped.sh" \
    bash "$SCRIPT_DIR/test-claude-job.sh"

# Step 7G: the agctl controller modules wired into controller verbs (mutated agctl/src variants).
expect_killed templates-mismatched-pair-allowed \
  env CTL_TEMPLATES_SCRIPT="$ROOT/mutants-agctl-templates-mismatched-pair-allowed/scripts/controller/ctl-templates.py" \
    python3 -I "$SCRIPT_DIR/test-ctl-templates.py"
expect_killed compaction-duplicate-decision-allowed \
  env PYTHONPATH="$ROOT/mutants-agctl-compaction-duplicate-decision-allowed/agctl/src:$REPO_ROOT/libraries/cli-extended/src" \
    "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$REPO_ROOT/agctl/tests/test_compaction.py"
for policy_mutant in context-policy-urge-boundary-off-by-one context-policy-grace-off-by-one; do
  expect_killed "$policy_mutant" \
    env PYTHONPATH="$ROOT/mutants-agctl-$policy_mutant/agctl/src:$REPO_ROOT/libraries/cli-extended/src" \
      "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$REPO_ROOT/agctl/tests/test_context_policy.py"
done
expect_killed orientation-growth-marker-dropped \
  env AGCTL_SRC="$ROOT/mutants-agctl-orientation-growth-marker-dropped/agctl/src" \
    bash "$SCRIPT_DIR/test-ctx-hooks.sh"
expect_killed controller-config-host-layer-dropped \
  env PYTHONPATH="$ROOT/mutants-agctl-controller-config-host-layer-dropped/agctl/src:$REPO_ROOT/libraries/cli-extended/src" \
    "${TESTER_VENV:?}/bin/python" -m pytest -x -q -p no:cacheprovider "$REPO_ROOT/agctl/tests/test_controller_config.py"

mutation_runner_finish || exit $?
