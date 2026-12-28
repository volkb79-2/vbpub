#!/usr/bin/env bash
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
# PI_CTL_CORE_MODULE and PI_CTL_BRIDGE_MODULE are mutation-test seams, never
# suite-wide configuration.
unset PI_CTL_CORE_MODULE PI_CTL_BRIDGE_MODULE
# DEC-011: the suite default is UNSCOPED -- CONTROLLER_MUTATION_SCOPE is deliberately
# NOT unset here; a per-build controller sets it, the gate must always keep the full set.
# Do not add it to the unset list above.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)
command -v flock >/dev/null 2>&1 || {
  echo 'FAIL: tester-unified image must provide util-linux flock for pi controller session locks' >&2
  exit 2
}
queue_test=$REPO_ROOT/scripts/netcup/runner/tests/test-queue.sh
files=(
  "$SCRIPT_DIR/../ctl-status.sh"
  "$SCRIPT_DIR/../ctl-limits.sh"
  "$SCRIPT_DIR/../job-check.sh"
  "$SCRIPT_DIR/../lib.sh"
  "$SCRIPT_DIR/../hx.sh"
  "$SCRIPT_DIR/../h-codex-job.sh"
  "$SCRIPT_DIR/../h-pi-job.sh"
  "$SCRIPT_DIR/../pi-ctl-launch.sh"
  "$SCRIPT_DIR/../pi-ctl-wait.sh"
  "$SCRIPT_DIR/../pi-ctl-pane.sh"
  "$SCRIPT_DIR/../pi-ctl-send.sh"
  "$SCRIPT_DIR/../pi-pidns-bash-worker.sh"
  "$SCRIPT_DIR/../h-codex-review.sh"
  "$SCRIPT_DIR/../h-pi-review.sh"
  "$SCRIPT_DIR/../pi-run-ctl.sh"
  "$SCRIPT_DIR/../h-opencode-job.sh"
  "$SCRIPT_DIR/../resume-usage-limited.sh"
  "$SCRIPT_DIR/../start-after.sh"
  "$SCRIPT_DIR/../gate-run.sh"
  "$SCRIPT_DIR/../remote-gate.sh"
  "$SCRIPT_DIR/../chain-run.sh"
  "$SCRIPT_DIR/../ctl-doctor.sh"
  "$SCRIPT_DIR/../ctl-hygiene.sh"
  "$SCRIPT_DIR/../ctl-state-backup.sh"
  "$SCRIPT_DIR/../release-from-wt.sh"
  "$SCRIPT_DIR/../push-image.sh"
  "$SCRIPT_DIR/../dev"
  "$REPO_ROOT/hostobs/tools/dev"
  "$SCRIPT_DIR/../skills-sync.sh"
  "$SCRIPT_DIR/../h-claude-new.sh"
  "$SCRIPT_DIR/../h-claude-compact.sh"
  "$SCRIPT_DIR/../h-claude-job.sh"
  "$SCRIPT_DIR/../h-claude-review.sh"
  "$SCRIPT_DIR/../pi-compact-resume.sh"
  "$SCRIPT_DIR/../pi-new-resume.sh"
  "$SCRIPT_DIR/../resume-lib.sh"
  "$SCRIPT_DIR/../pi-resume-lib.sh"
  "$SCRIPT_DIR/../resume-read.sh"
  "$SCRIPT_DIR/../ctl-keepalive.sh"
  "$SCRIPT_DIR/pane-frame-lib.sh"
  "$SCRIPT_DIR/mutation-runner.sh"
  "$SCRIPT_DIR/test-mutation-runner.sh"
  "$REPO_ROOT/scripts/netcup/runner/host-sat-queue.sh"
  "$REPO_ROOT/scripts/netcup/runner/remote-gate-cache.sh"
  "$REPO_ROOT/scripts/netcup/runner/tests/test_remote_gate_cache.sh"
  "$SCRIPT_DIR/test-ctl-status.sh"
  "$SCRIPT_DIR/test-ctl-limits.sh"
  "$SCRIPT_DIR/test-ctl-pick.sh"
  "$SCRIPT_DIR/test-ctl-pick-jobs.sh"
  "$SCRIPT_DIR/test-job-check.sh"
  "$SCRIPT_DIR/test-claude-job.sh"
  "$SCRIPT_DIR/test-wrappers.sh"
  "$SCRIPT_DIR/test-pi-impl.sh"
  "$SCRIPT_DIR/test-pi-rpc.sh"
  "$SCRIPT_DIR/test-pi-ctl.sh"
  "$SCRIPT_DIR/test-pi-ctl-wait.sh"
  "$SCRIPT_DIR/test-pi-route-override.sh"
  "$SCRIPT_DIR/test-route-relaunch.sh"
  "$SCRIPT_DIR/test-ctl-restart-check.sh"
  "$SCRIPT_DIR/test-route-resolve.sh"
  "$SCRIPT_DIR/test-ctl-relaunch.sh"
  "$SCRIPT_DIR/test-ctl-relaunch-run.sh"
  "$SCRIPT_DIR/test-pi-ctl-send.sh"
  "$SCRIPT_DIR/test-pi-pidns.sh"
  "$SCRIPT_DIR/test-pi-review.sh"
  "$SCRIPT_DIR/test-review-adjudication.sh"
  "$SCRIPT_DIR/test-hardening-tools.sh"
  "$SCRIPT_DIR/test-gate-slots.sh"
  "$SCRIPT_DIR/test-gate-occupancy.sh"
  "$SCRIPT_DIR/test-ctx-hooks.sh"
  "$SCRIPT_DIR/test-mutations.sh"
  "$SCRIPT_DIR/test-skills-sync.sh"
  "$SCRIPT_DIR/test-remote-gate.sh"
  "$SCRIPT_DIR/test-chain-run.sh"
  "$SCRIPT_DIR/test-ctl-doctor.sh"
  "$SCRIPT_DIR/test-ctl-hygiene.sh"
  "$SCRIPT_DIR/test-entrypoints.sh"
  "$SCRIPT_DIR/test-ctl-state-backup.sh"
  "$SCRIPT_DIR/test-clear-resume.sh"
  "$SCRIPT_DIR/test-compact-resume.sh"
  "$SCRIPT_DIR/test-pi-resume-helpers.sh"
  "$SCRIPT_DIR/test-resume-read.sh"
  "$SCRIPT_DIR/test-ctl-keepalive.sh"
  "$SCRIPT_DIR/test-pi-prime-parity.sh"
  "$SCRIPT_DIR/test-ctl.sh"
  "$SCRIPT_DIR/test-ctl-pane.sh"
  "$SCRIPT_DIR/test-pane-exit-shell.sh"
  "$SCRIPT_DIR/test-ctl-session-dir.sh"
  "$SCRIPT_DIR/test-ctl-prime.sh"
  "$SCRIPT_DIR/test-ctl-session.sh"
  "$SCRIPT_DIR/../ctl"
  # The migration kit's inventory generator was written for the migration and left OUT of this
  # list, so the lane linted neither it nor any future edit to it (CTL-173).
  "$SCRIPT_DIR/../migration-inventory.sh"
  "$SCRIPT_DIR/../claude-window.sh"
  "$SCRIPT_DIR/../codex-window.sh"
  "$SCRIPT_DIR/../build-deploy-tree.sh"
  "$SCRIPT_DIR/test-config-centralized.sh"
  "$SCRIPT_DIR/test-build-deploy-tree.sh"
  "$SCRIPT_DIR/run-suite.sh"
  "$queue_test"
)
for file in "${files[@]}"; do bash -n "$file" || exit $?; done
# CTL-198 (measured 2026-12-25): `ctl-resume-prose.py` sat in the SHELL array above, so `bash -n`
# parsed a PYTHON file as shell and died "syntax error near unexpected token `(`" at its line 11
# (docstring prose) -- `|| exit $?`, so run-suite.sh exited at the LINT gate with ZERO tests run.
# A `.py` belongs in THIS loop (ast.parse), never in the bash -n array. This is the CTL-192 class
# ("a red suite is not a suite verdict"): the failure was mechanical in the LINT, not any test.
for file in "$SCRIPT_DIR/../ctl-resume-prose.py" "$SCRIPT_DIR/../ctl-read-geometry.py" "$SCRIPT_DIR/../dev_profile.py" "$SCRIPT_DIR/../pi-pidns-bash" "$SCRIPT_DIR/../pi-rpc-driver.py" "$SCRIPT_DIR/../pi-auth-reseed.py" "$SCRIPT_DIR/test_dev.py" "$SCRIPT_DIR/../ctl-compact.py" "$SCRIPT_DIR/../ctl-decisions.py" "$SCRIPT_DIR/../ctl-state-prune.py" "$SCRIPT_DIR/../ctl-persistence.py" "$SCRIPT_DIR/../ctl-session.py" "$SCRIPT_DIR/../ctl-prime.py" "$SCRIPT_DIR/../ctl-handoff.py" "$SCRIPT_DIR/../ctl-state-edit.py" "$SCRIPT_DIR/../ctl-state-rotate.py" "$SCRIPT_DIR/../ctl-hop-off.py" "$SCRIPT_DIR/../ctl-pick.py" "$SCRIPT_DIR/../ctl-templates.py" "$SCRIPT_DIR/mutate-sources.py"; do
  python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$file" || exit $?
done
for file in "$SCRIPT_DIR/../pi-ctl/core.mjs" "$SCRIPT_DIR/../pi-ctl/extension.mjs" "$SCRIPT_DIR/../pi-ctl/bridge.mjs" "$SCRIPT_DIR/../pi-ctl/test-core.mjs" "$SCRIPT_DIR/../pi-ctl/test-controller-config-diff.mjs" "$SCRIPT_DIR/../controller-config-projection.mjs" "$SCRIPT_DIR/../context-policy.mjs" "$SCRIPT_DIR/../pi-ctx-extension.js" "$SCRIPT_DIR/../pi-ctx-note-extension.js" "$SCRIPT_DIR/test-pi-ctx.mjs" "$SCRIPT_DIR/test-pi-ctx-note.mjs" "$SCRIPT_DIR/test-context-adapter-parity.mjs"; do
  node --check "$file" || exit $?
done
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck "${files[@]}" || exit $?
else
  echo 'INFO: shellcheck is not installed in this tester image'
fi
# the generic remote dev tool: fakes only (no host, docker or ssh); first so a break shows in a minute, not after the long suites
: "${TESTER_VENV:?run-suite.sh runs in the tester-unified gate container, which sets TESTER_VENV}"
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test_dev.py" || exit $?
# `ctl compact` is the one verb that writes a successor's history, so its mechanical half is
# judged on every run, next to the other pure-reader checks.
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-compact.py" || exit $?
# CTL-176: `test-ctl-handoff.py` has been on disk with 13 passing tests and NO lane running it --
# found the moment `test-suite-coverage.sh` was widened to see `.py` files. The estate has caught an
# on-disk-but-unwired test seven times now; this was the eighth.
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-handoff.py" || exit $?
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-state-edit.py" || exit $?
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-state-rotate.py" || exit $?
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-hop-off.py" || exit $?
# CTL-179/CTL-180: the python witnesses can only prove the marker matches the anchor the verb
# COMPUTED. The OUTCOME the operator bought -- the watcher actually skipping the session -- is only
# provable against the watcher's own source, and that file caught a real defect the python ones
# could not see (the anchor's UNIT: epoch seconds, not an ISO timestamp, which made every marker
# inert). Both halves run, because either alone passes on a broken verb.
bash "$SCRIPT_DIR/test-ctl-hop-off-watcher.sh" || exit $?
# `ctl persistence` is the operator's own ask (AGC-71/T2): a named block moves WHOLE into an archive
# in ONE call, and nothing refuses on a byte count. Registered beside ctl-compact's because the two
# surfaces judge the same cap from opposite sides (the receipt reports it, the verb disposes by it).
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-persistence.py" || exit $?
# ctl decisions' own half: the disposition report, the one-entry rotation and the refusals that
# leave both files byte-identical. Registered beside ctl compact's, because the two surfaces judge
# the same guarantee from opposite sides (the report must not act, the verb must not guess).
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-ctl-decisions.py" || exit $?
# The doctrine manifest (AGC-42): "which prompt file is authoritative" must be a lookup, not a
# reading. It is a pure file-consistency check over the wrappers, so it costs almost nothing and
# catches a wrapper that starts appending a file nobody declared -- the drift README prose had.
"$TESTER_VENV/bin/python" -m pytest -q -p no:cacheprovider "$SCRIPT_DIR/test-doctrine-manifest.py" || exit $?
# The RPC transport runs right after the generic dev tool: it is the newest pi
# start path, and a broken driver would otherwise show up only after the long
# suites of the other tools have already run.
bash "$SCRIPT_DIR/test-pi-rpc.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-status.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-limits.sh" || exit $?
# CTL-238: `ctl pick` — the deterministic, probe-free picker (fixtures via AGCTL_LIMITS_JSON).
bash "$SCRIPT_DIR/test-ctl-pick.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-pick-jobs.sh" || exit $?
bash "$SCRIPT_DIR/test-job-check.sh" || exit $?
bash "$SCRIPT_DIR/test-claude-job.sh" || exit $?
bash "$SCRIPT_DIR/test-codex-parity.sh" || exit $?
bash "$SCRIPT_DIR/test-wrappers.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-impl.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-ctl.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-ctl-wait.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-route-override.sh" || exit $?
bash "$SCRIPT_DIR/test-route-relaunch.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-restart-check.sh" || exit $?
bash "$SCRIPT_DIR/test-route-resolve.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-relaunch.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-relaunch-run.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-ctl-send.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-pidns.sh" || exit $?
node --test --test-timeout=60000 --test-reporter=tap "$SCRIPT_DIR/test-pi-ctx.mjs" "$SCRIPT_DIR/test-pi-ctx-note.mjs" "$SCRIPT_DIR/../pi-ctl/test-controller-config-diff.mjs" "$SCRIPT_DIR/test-context-adapter-parity.mjs" || exit $?
bash "$SCRIPT_DIR/test-pi-review.sh" || exit $?
bash "$SCRIPT_DIR/test-controller-config.sh" || exit $?
bash "$SCRIPT_DIR/test-hardening-tools.sh" || exit $?
bash "$SCRIPT_DIR/test-gate-slots.sh" || exit $?
# AGC-56: remote-gate admission occupancy is read from the flock plus the holder record, never from an
# mtime; `ctl gate-slots` forwards that read. Registered here so it cannot regress silently.
bash "$SCRIPT_DIR/test-gate-occupancy.sh" || exit $?
bash "$SCRIPT_DIR/test-ctx-hooks.sh" || exit $?
bash "$SCRIPT_DIR/test-skills-sync.sh" || exit $?
# The DEPLOY half (PLAN-2026-12-PRODUCT.md §4b/§5): it builds a tree and holds it to
# the five path resolvers a flattened or split layout would break. Registered here for
# the same reason test-ctl-pane.sh is -- a deployment script with no lane is a script
# whose next edit can stage an unusable tree and nothing says so.
bash "$SCRIPT_DIR/test-build-deploy-tree.sh" || exit $?
bash "$SCRIPT_DIR/test-remote-gate.sh" || exit $?
bash "$SCRIPT_DIR/test-chain-run.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-doctor.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-hygiene.sh" || exit $?
bash "$SCRIPT_DIR/test-entrypoints.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-state-backup.sh" || exit $?
bash "$SCRIPT_DIR/test-clear-resume.sh" || exit $?
bash "$SCRIPT_DIR/test-compact-resume.sh" || exit $?
bash "$SCRIPT_DIR/test-pi-resume-helpers.sh" || exit $?
bash "$SCRIPT_DIR/test-resume-read.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-keepalive.sh" || exit $?
# CTL-193's verb shipped on main with NO test and no list entry: its header raised on the common
# successor case (a generous budget over a short session) and a namespaced pi id never resolved.
# Both were found by the 2026-12-24 migration agents, not by a lane. Registered here for CTL-192's
# reason: a test the lane never runs is a test that can regress silently.
python3 -I "$SCRIPT_DIR/test-ctl-resume-prose.py" || exit $?
# AGC-84 read-side helper: the state-dir/handoff/derive-topic geometry resume-read.sh calls, with
# the bash bodies kept as fallback when the helper is absent (the flat/ copy).
python3 -I "$SCRIPT_DIR/test-ctl-read-geometry.py" || exit $?
# Step 7A: the wrapper template bridge (ctl-templates.py) and the lib.sh flat fallback.
python3 -I "$SCRIPT_DIR/test-ctl-templates.py" || exit $?
bash "$SCRIPT_DIR/test-pi-prime-parity.sh" || exit $?
# AGC-19's pane contract and AGC-30's session-directory containment. BOTH were
# written and never registered here until 2026-12-15: `test-ctl-pane.sh` shipped in
# 96d9cd1e2 and ran in NO lane (its only PASS line before this came from running it
# by hand), and `test-ctl-session-dir.sh` did not exist. A test the lane never runs
# is a test that can regress silently -- which is exactly how `ctl-pane.sh`'s inline
# config defaults reached a lane that failed on them months of edits later.
bash "$SCRIPT_DIR/test-ctl-pane.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-session-dir.sh" || exit $?
# For the same reason: `test-claude-window.sh` ran in NO lane until 2026-12-16 (its only PASS
# lines came from running it by hand), and CTL-127's pane-forwarding witness lives there. A
# witness the lane never runs is a witness that can regress silently.
bash "$SCRIPT_DIR/test-claude-window.sh" || exit $?
# CTL-239: the REAL-tmux witness of the pane-died exit hook (private scratch socket only).
bash "$SCRIPT_DIR/test-pane-exit-shell.sh" || exit $?
# CTL-236: codex-window.sh is the codex CONTROLLER launcher; `ctl -H codex start` reaches it.
bash "$SCRIPT_DIR/test-codex-window.sh" || exit $?
# AGC-76: the SAME class, one file over. `test-codex-steer.sh` measured four real pane frames
# (codex 0.169.1, 2026-12-14) against a FAKE tmux -- no server, no codex, no network -- and has
# been on disk ever since, run by NOTHING. Its PASS line was therefore a line nobody executed.
bash "$SCRIPT_DIR/test-codex-steer.sh" || exit $?
# AGC-76 third instance, found by the SET witness below rather than by the review: this test passes
# and has no exclusion reason, and was also run by nothing.
# CTL-167: `ctl prime` shipped WITH its witness in the same commit and the set witness below still
# caught it unregistered on the NEXT run -- a test on disk that no lane executes is a test nobody
# has run, and its PASS line is a line nobody executed. Wiring it here is the fix the guard asks for.
bash "$SCRIPT_DIR/test-ctl-prime.sh" || exit $?
# CTL-168: and I made the SAME omission twice in one session -- added the file to the shellcheck
# list above but not to EXECUTION, so the set witness failed this suite the way it failed the last
# one. A file the lane LISTS is not a file the lane RUNS. Both lists, every time.
bash "$SCRIPT_DIR/test-ctl-session.sh" || exit $?
bash "$SCRIPT_DIR/test-ctl-start.sh" || exit $?
# And the SET witness, LAST of this group: it asserts every test file above is executed by this
# suite or carries a documented exclusion, so the class cannot recur silently.
bash "$SCRIPT_DIR/test-suite-coverage.sh" || exit $?
# last, because it scans every file above: a config default this change swept out
# cannot be reported by a check that ran before the sweep.
bash "$SCRIPT_DIR/test-ctl.sh" || exit $?
bash "$SCRIPT_DIR/test-config-centralized.sh" || exit $?
bash "$SCRIPT_DIR/test-mutation-runner.sh" || exit $?
bash "$queue_test" || exit $?
bash "$REPO_ROOT/scripts/netcup/runner/tests/test_remote_gate_cache.sh" || exit $?
bash "$SCRIPT_DIR/test-mutations.sh" || exit $?
echo 'PASS controller suite'
