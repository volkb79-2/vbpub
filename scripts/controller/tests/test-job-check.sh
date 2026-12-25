#!/usr/bin/env bash
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SRC=${JOB_CHECK_SCRIPT:-$SCRIPT_DIR/../job-check.sh}
# Sanitized event envelope from codex/runs/assay-wp3.jsonl; the original message is replaced.
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/job-check-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

HOME_ROOT=$ROOT/controller
REPO=$ROOT/repo
CONTROLLER_LOGS_DIR=$ROOT/configured-logs
CONTROLLER_RUNS_DIR=$HOME_ROOT/runs
export CONTROLLER_LOGS_DIR CONTROLLER_RUNS_DIR
mkdir -p "$HOME_ROOT/runs" "$CONTROLLER_LOGS_DIR" "$REPO"
git -C "$REPO" init -q
git -C "$REPO" config user.name test
git -C "$REPO" config user.email test@example.invalid
mkdir -p "$REPO/reports" "$REPO/scripts/controller"
printf 'tracked report directory\n' > "$REPO/reports/README.md"
printf 'tracked nested report directory\n' > "$REPO/scripts/controller/README.md"
printf 'baseline\n' > "$REPO/base.txt"
git -C "$REPO" add base.txt reports scripts && git -C "$REPO" commit -qm baseline
BASE=$(git -C "$REPO" rev-parse HEAD)
git -C "$REPO" update-ref refs/remotes/origin/main "$BASE"
git -C "$REPO" switch -qc task
printf 'implementation\n' > "$REPO/impl.txt"
git -C "$REPO" add impl.txt
git -C "$REPO" commit -qm 'implementation' -m 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>'
git -C "$REPO" branch side
printf 'review-fix\n' > "$REPO/fix.txt"
git -C "$REPO" add fix.txt
git -C "$REPO" commit -qm 'review fix' -m 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>'
git -C "$REPO" switch -q side
printf 'side\n' > "$REPO/side.txt"
git -C "$REPO" add side.txt
git -C "$REPO" commit -qm 'side change' -m 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>'
git -C "$REPO" switch -q task
git -C "$REPO" merge --no-ff side -qm 'merge side' -m 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>'

write_gate_log() {
  local head
  head=$(git -C "$REPO" rev-parse HEAD)
  printf "run-gate.commit=%s\nPASS ctl-status\nrun-gate: lane 'suite' verdict PASS; exit_code 0\n" \
    "$head" > "$CONTROLLER_LOGS_DIR/suite.log"
}
write_report() {
  local head
  head=$(git -C "$REPO" rev-parse HEAD)
  python3 - "$ROOT/report.md" "$head" <<'PY'
import pathlib, sys
pathlib.Path(sys.argv[1]).write_text("Reviewed head: " + sys.argv[2] + "\n" + "Review evidence.\n" * 100)
PY
}
write_reattach_evidence() {
  local head short container
  head=$(git -C "$REPO" rev-parse HEAD)
  short=${head:0:8}
  container="vbpub-run-gate-controller-suite-$short-261112-0101-123456789"
  rm -f -- "$CONTROLLER_LOGS_DIR"/*.log
  printf "run-gate: collected %s (exited 0 at 2026-11-12T01:01:01Z)\nPASS controller suite\nrun-gate: lane 'suite' verdict PASS; exit_code 0\n" \
    "$container" > "$CONTROLLER_LOGS_DIR/reattached.log"
  printf "run-gate: docker argv: docker run -d --name %s --label run-gate.commit=%s tester-unified:local bash -c suite\n" \
    "$container" "$head" > "$CONTROLLER_LOGS_DIR/original.log"
  python3 - "$ROOT/report.md" "$head" "$container" <<'PY'
import pathlib
import sys

pathlib.Path(sys.argv[1]).write_text(
    "Reviewed head: " + sys.argv[2] + "\n"
    + "Re-attached container: " + sys.argv[3] + "\n"
    + "Review evidence.\n" * 100
)
PY
}
write_gate_log
write_report

printf '{"type":"item.completed","item":{"type":"agent_message","text":"Implementation complete. Report: %s"}}\n{"type":"turn.completed"}\n' \
  "$ROOT/report.md" > "$HOME_ROOT/runs/healthy.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/healthy.done"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna "$ROOT/report.md" > "$ROOT/healthy.out" 2>&1 || {
    cat "$ROOT/healthy.out" >&2
    fail 'clean run with trailers on merge and regular commits should pass'
  }
contains "$ROOT/healthy.out" 'trailers OK (all commits incl. merges: luna)' 'trailer audit includes merge commits'
contains "$ROOT/healthy.out" 'JOB-CHECK: green' 'healthy job is green'
contains "$ROOT/healthy.out" 'last: Implementation complete. Report:' 'prototype final-message preview remains available'
contains "$ROOT/healthy.out" 'gate evidence:' 'gate evidence is bound to the branch head'
git -C "$REPO" switch -qc deepseek-task "$BASE"
printf 'deepseek implementation\n' > "$REPO/deepseek.txt"
git -C "$REPO" add deepseek.txt
git -C "$REPO" commit -qm 'DeepSeek route commit' -m 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>'
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" deepseek > "$ROOT/route-deepseek.out" 2>&1 || {
    cat "$ROOT/route-deepseek.out" >&2
    fail 'deepseek route should require its own exact trailer'
  }
contains "$ROOT/route-deepseek.out" 'trailers OK (all commits incl. merges: deepseek)' 'deepseek route remains available'
for pinned_route in deepseek-volker deepseek-github2; do
  git -C "$REPO" switch -qc "$pinned_route-task" "$BASE"
  printf '%s implementation\n' "$pinned_route" > "$REPO/$pinned_route.txt"
  git -C "$REPO" add "$pinned_route.txt"
  git -C "$REPO" commit -qm "$pinned_route route commit" -m 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>'
  write_gate_log
  CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
    "$SRC" healthy "$REPO" "$pinned_route" > "$ROOT/route-$pinned_route.out" 2>&1 || {
      cat "$ROOT/route-$pinned_route.out" >&2
      fail "$pinned_route route should accept the DeepSeek trailer"
    }
  contains "$ROOT/route-$pinned_route.out" "trailers OK (all commits incl. merges: $pinned_route)" \
    "$pinned_route route remains available"
done
git -C "$REPO" switch -qc pi-task "$BASE"
printf 'pi implementation\n' > "$REPO/pi.txt"
git -C "$REPO" add pi.txt
git -C "$REPO" commit -qm 'Pi route commit' -m 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>'
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-success.jsonl"
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$HOME_ROOT/runs/pi-success.done"
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-success "$REPO" deepseek-pi-volker > "$ROOT/route-pi.out" 2>&1 || {
    cat "$ROOT/route-pi.out" >&2
    fail 'pi route should accept its DeepSeek trailer and event stream'
  }
contains "$ROOT/route-pi.out" 'trailers OK (all commits incl. merges: deepseek-pi-volker)' 'pi route is accepted by job-check'
contains "$ROOT/route-pi.out" 'last: Completed the fixture task.' 'pi assistant message is included in the run summary'
contains "$ROOT/route-pi.out" 'JOB-CHECK: green' 'completed pi run is recognized as complete'
cp "$SCRIPT_DIR/fixtures/pi-length.jsonl" "$HOME_ROOT/runs/pi-length.jsonl"
printf 'EXIT=0 OUTCOME=CONTEXT-FULL\n' > "$HOME_ROOT/runs/pi-length.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-length "$REPO" deepseek-pi-volker > "$ROOT/pi-length-check.out" 2>&1; then
  fail 'a context-full pi run was accepted as a finished job'
fi
contains "$ROOT/pi-length-check.out" 'CONTEXT-FULL (assistant stopReason=length' \
  'job-check names the context-full class'
contains "$ROOT/pi-length-check.out" 'OUTCOME=CONTEXT-FULL' 'job-check echoes the recorded class'
cp "$SCRIPT_DIR/fixtures/pi-stop-tool-call-no-text.jsonl" "$HOME_ROOT/runs/pi-tool-call.jsonl"
printf 'EXIT=0 OUTCOME=TOOL-CALL-NO-TEXT\n' > "$HOME_ROOT/runs/pi-tool-call.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-tool-call "$REPO" deepseek-pi-volker > "$ROOT/pi-tool-call-check.out" 2>&1; then
  fail 'a tool-call-with-no-text pi run was accepted as a finished job'
fi
contains "$ROOT/pi-tool-call-check.out" 'TOOL-CALL-NO-TEXT (final assistant message is a tool call' \
  'job-check names the tool-call-no-text class'
if grep -qF 'EMPTY-RUN' "$ROOT/pi-tool-call-check.out"; then
  fail 'a tool-call-no-text run was reported as an empty run'
fi
# A stream that reads as finished: only the marker says the guard ended the run.
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-ctx-blocked.jsonl"
printf 'EXIT=0 OUTCOME=CONTEXT-BLOCKED\n' > "$HOME_ROOT/runs/pi-ctx-blocked.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-ctx-blocked "$REPO" deepseek-pi-volker > "$ROOT/pi-ctx-blocked-check.out" 2>&1; then
  fail 'a run the context guard ended was accepted as a finished job'
fi
contains "$ROOT/pi-ctx-blocked-check.out" 'CONTEXT-BLOCKED (the context guard ended the run' \
  'job-check names the context-blocked class'
cp "$SCRIPT_DIR/fixtures/pi-402.jsonl" "$HOME_ROOT/runs/pi-402.jsonl"
printf 'EXIT=0 OUTCOME=USAGE-LIMIT\n' > "$HOME_ROOT/runs/pi-402.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-402 "$REPO" deepseek-pi-volker > "$ROOT/pi-402-check.out" 2>&1; then
  fail 'pi 402 stream was accepted as a successful job'
fi
contains "$ROOT/pi-402-check.out" 'USAGE-LIMIT (reset 2099-11-17T11:44:44Z)' 'job-check extracts the pi 402 reset time'
if grep -qF 'EMPTY-RUN' "$ROOT/pi-402-check.out" || grep -qF 'KILLED' "$ROOT/pi-402-check.out"; then
  fail 'pi 402 outcome was obscured by empty-run or killed classification'
fi
cp "$SCRIPT_DIR/fixtures/pi-402-unknown.jsonl" "$HOME_ROOT/runs/pi-402-unknown.jsonl"
printf 'EXIT=0 OUTCOME=USAGE-LIMIT\n' > "$HOME_ROOT/runs/pi-402-unknown.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-402-unknown "$REPO" deepseek-pi-volker > "$ROOT/pi-402-unknown-check.out" 2>&1; then
  fail 'pi 402 without reset_at was accepted as a successful job'
fi
contains "$ROOT/pi-402-unknown-check.out" 'USAGE-LIMIT (reset unknown)' 'job-check identifies a pi 402 with an unknown reset'
if grep -qF 'EMPTY-RUN' "$ROOT/pi-402-unknown-check.out" || grep -qF 'PI-ERROR' "$ROOT/pi-402-unknown-check.out"; then
  fail 'unknown-reset 402 was obscured by generic error classification'
fi
# pi-review.sh APPENDS REVIEW-MODIFIED-TREE after pi-impl.sh's own marker, and a
# reviewer COMMIT leaves a clean tree plus a present report, so line 1 reads
# `EXIT=0 OUTCOME=SUCCESS`. The flag must still make the run red, or a tampered
# review shows as green to every controller that reads job-check.
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-review-flag.jsonl"
printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-MODIFIED-TREE\n' > "$HOME_ROOT/runs/pi-review-flag.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-review-flag "$REPO" deepseek-pi-volker > "$ROOT/pi-review-flag.out" 2>&1; then
  fail 'a REVIEW-MODIFIED-TREE run was accepted as a successful job'
fi
contains "$ROOT/pi-review-flag.out" 'REVIEW-MODIFIED-TREE: the review did not complete cleanly' \
  'job-check names the modified-tree flag as the reason the run is red'
contains "$ROOT/pi-review-flag.out" 'done: EXIT=0 OUTCOME=SUCCESS' 'the pi-impl line is still printed beside the flag'
if grep -qF 'JOB-CHECK: green' "$ROOT/pi-review-flag.out"; then fail 'a flagged review printed JOB-CHECK: green'; fi
# The same marker without the flag stays green, so the reader reports the flag
# rather than turning every review red.
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$HOME_ROOT/runs/pi-review-clean.done"
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-review-clean.jsonl"
if ! CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-review-clean "$REPO" deepseek-pi-volker > "$ROOT/pi-review-clean.out" 2>&1; then
  cat "$ROOT/pi-review-clean.out" >&2
  fail 'an unflagged review with a clean tree was rejected'
fi
contains "$ROOT/pi-review-clean.out" 'JOB-CHECK: green' 'an unflagged review still reads green'
if grep -qF 'REVIEW-MODIFIED-TREE' "$ROOT/pi-review-clean.out"; then
  fail 'an unflagged review was reported as a modified tree'
fi
# REVIEW-FIXED-TREE is the OPPOSITE of the red words: the reviewer made an easy
# fix under its own trailer, which the operator allows (2026-12-13). A run
# carrying it must still read GREEN, and it must be reported so the fix is
# visible rather than silently dropped (unit 4's step 5).
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-review-fixed.jsonl"
printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-FIXED-TREE\n' > "$HOME_ROOT/runs/pi-review-fixed.done"
if ! CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-review-fixed "$REPO" deepseek-pi-volker > "$ROOT/pi-review-fixed.out" 2>&1; then
  cat "$ROOT/pi-review-fixed.out" >&2
  fail 'a review that fixed the tree under its own trailer was rejected'
fi
contains "$ROOT/pi-review-fixed.out" 'JOB-CHECK: green' 'a REVIEW-FIXED-TREE run still reads green'
contains "$ROOT/pi-review-fixed.out" 'REVIEW-FIXED-TREE: the review fixed the tree under its own trailer' \
  'the allowed fix is reported, not silently dropped'
if grep -qF 'did not complete cleanly' "$ROOT/pi-review-fixed.out"; then
  fail 'an allowed reviewer fix was reported as a review that did not complete cleanly'
fi
# ADJUDICATION-SKIPPED: no tree comparison was possible (the path is not a
# checkout). It must be REPORTED -- an unverified review that reads like a clean
# one is the failure mode the whole unit exists to close.
cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-review-skip.jsonl"
printf 'EXIT=0 OUTCOME=SUCCESS\nADJUDICATION-SKIPPED\n' > "$HOME_ROOT/runs/pi-review-skip.done"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" pi-review-skip "$REPO" deepseek-pi-volker > "$ROOT/pi-review-skip.out" 2>&1 || true
contains "$ROOT/pi-review-skip.out" 'ADJUDICATION-SKIPPED: the review could not be adjudicated' \
  'an unadjudicated review is reported rather than reading as clean'
# The other two review verdicts are read the same way: a budget stop and a
# settled run that produced no review text can BOTH stand beside `EXIT=0`.
for verdict in REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED; do
  cp "$SCRIPT_DIR/fixtures/pi-success.jsonl" "$HOME_ROOT/runs/pi-review-verdict.jsonl"
  printf 'EXIT=0 OUTCOME=SUCCESS\n%s\n' "$verdict" > "$HOME_ROOT/runs/pi-review-verdict.done"
  if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
    "$SRC" pi-review-verdict "$REPO" deepseek-pi-volker > "$ROOT/pi-review-verdict.out" 2>&1; then
    fail "a $verdict run was accepted as a successful job"
  fi
  contains "$ROOT/pi-review-verdict.out" "$verdict: the review did not complete cleanly" \
    "job-check names $verdict as the reason the run is red"
done
rm -f -- "$HOME_ROOT/runs/pi-review-flag."* "$HOME_ROOT/runs/pi-review-clean."* "$HOME_ROOT/runs/pi-review-verdict."*
git -C "$REPO" switch -qc sol-task "$BASE"
printf 'sol review fix\n' > "$REPO/sol.txt"
git -C "$REPO" add sol.txt
git -C "$REPO" commit -qm 'Sol route commit' -m 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>'
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" sol > "$ROOT/route-sol.out" 2>&1 || {
    cat "$ROOT/route-sol.out" >&2
    fail 'sol route should accept its own exact trailer'
  }
contains "$ROOT/route-sol.out" 'trailers OK (all commits incl. merges: sol)' 'sol route is available'
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" any > "$ROOT/route-sol-any.out" 2>&1 || {
    cat "$ROOT/route-sol-any.out" >&2
    fail 'route any should accept the sol trailer'
  }
contains "$ROOT/route-sol-any.out" 'trailers OK (all commits incl. merges: any)' 'any route accepts the sol trailer'
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/route-sol-as-luna.out" 2>&1; then fail 'luna route accepted a sol trailer'; fi
contains "$ROOT/route-sol-as-luna.out" 'NO/WRONG TRAILER' 'luna route reports the sol trailer as wrong'
git -C "$REPO" switch -qc sol-double "$BASE"
printf 'sol double\n' > "$REPO/sol-double.txt"
git -C "$REPO" add sol-double.txt
git -C "$REPO" commit -qm 'Sol double trailer' -m 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>
Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>'
write_gate_log
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" sol > "$ROOT/route-sol-double.out" 2>&1; then fail 'sol route accepted two sol trailers on one commit'; fi
contains "$ROOT/route-sol-double.out" 'NO/WRONG TRAILER' 'sol route requires exactly one trailer'
git -C "$REPO" switch -q task
write_gate_log
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" sol > "$ROOT/route-luna-as-sol.out" 2>&1; then fail 'sol route accepted luna trailers'; fi
contains "$ROOT/route-luna-as-sol.out" 'NO/WRONG TRAILER' 'sol route reports luna trailers as wrong'
# AGC-53: the RUN's own record decides the trailer, not the caller's claim. `sub-written` is
# `healthy`'s history (luna trailers) presented as a run that recorded model gpt-6-luna and route
# openai-codex-github2 -- the route whose model comes from the agent dir, which is exactly the case
# that used to exit 2 `unknown route`. Both directions are asserted, plus the fail-closed refusal.
cp "$HOME_ROOT/runs/healthy.jsonl" "$HOME_ROOT/runs/sub-written.jsonl"
cp "$HOME_ROOT/runs/healthy.done" "$HOME_ROOT/runs/sub-written.done"
printf 'gpt-6-luna\n' > "$HOME_ROOT/runs/sub-written.model"
printf 'openai-codex-github2\n' > "$HOME_ROOT/runs/sub-written.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-written "$REPO" openai-codex-github2 > "$ROOT/agc53-luna.out" 2>&1 || {
    cat "$ROOT/agc53-luna.out" >&2
    fail 'a subscription route whose run recorded model gpt-6-luna must accept the luna trailer'
  }
contains "$ROOT/agc53-luna.out" 'trailers OK (all commits incl. merges: openai-codex-github2)' 'the recorded model carries the trailer audit'
contains "$ROOT/agc53-luna.out" "trailer evidence: run's recorded model 'gpt-6-luna'" 'the audit names the RECORDED model as its evidence'
not_contains "$ROOT/agc53-luna.out" 'unknown route' 'a subscription route is not an unknown route'
# AGC-53 residue, measured 2026-12-17 on a REAL run (`agc44-residue-20261217`, `.model`
# `gpt-6-luna`, `.route` `openai-codex-github2`): with the caller passing `any`, the recorded
# model was read and mapped correctly and then THROWN AWAY -- the route case ran instead and
# REFUSED, claiming that model was "not recorded for this run" when it was. `any` asks for a
# SET, not for the model to be forgotten.
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-written "$REPO" any > "$ROOT/agc53-any.out" 2>&1 || {
    cat "$ROOT/agc53-any.out" >&2
    fail 'a run with a RECORDED model must not be refused when the caller asks for the any set'
  }
contains "$ROOT/agc53-any.out" 'trailers OK (all commits incl. merges: any)' 'the any set still accepts a recorded model with luna trailers'
contains "$ROOT/agc53-any.out" "trailer evidence: run's recorded model 'gpt-6-luna'" 'the any set still names the RECORDED model as its evidence'
not_contains "$ROOT/agc53-any.out" 'is not recorded for this run' 'a run that recorded its model is never told it did not'
# THE MODEL THE ESTATE ACTUALLY RUNS: `deepseek-v4.1-flash-eco-1214` is the registry's declared model
# (`agctl/src/agctl/routes.defaults.toml:42`) and PI_MODEL's value, so a map that refuses it fails
# closed on the COMMONEST run rather than on an unknown one. It is a tier of the same model, so it
# shares the deepseek trailer -- asserted by rendering the shape, not by restating the literal.
eco_shape=$(bash -c '. "$1"; trailer_shape_from_model "$2"' _ "$SCRIPT_DIR/../lib.sh" deepseek-v4.1-flash-eco-1214 2>/dev/null) || eco_shape=''
[[ $eco_shape == deepseek ]] || fail "trailer_shape_from_model refuses the estate's own model deepseek-v4.1-flash-eco-1214 (got '$eco_shape')"
cp "$HOME_ROOT/runs/healthy.jsonl" "$HOME_ROOT/runs/sub-eco.jsonl"
cp "$HOME_ROOT/runs/healthy.done" "$HOME_ROOT/runs/sub-eco.done"
printf 'deepseek-v4.1-flash-eco-1214\n' > "$HOME_ROOT/runs/sub-eco.model"
printf 'openai-codex-github2\n' > "$HOME_ROOT/runs/sub-eco.route"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-eco "$REPO" openai-codex-github2 > "$ROOT/agc53-eco.out" 2>&1; then
  cat "$ROOT/agc53-eco.out" >&2
  fail 'the -eco model must be MAPPED (deepseek) and so reject luna trailers, not pass them'
fi
contains "$ROOT/agc53-eco.out" 'NO/WRONG TRAILER' 'the -eco tier maps to deepseek and rejects luna trailers'
not_contains "$ROOT/agc53-eco.out" "no trailer shape is known" 'the -eco tier is MAPPED, not refused as unknown'
# A run that recorded the DEEPSEEK model while its commits carry luna trailers must FAIL, the
# inverse of the peer's false pass: the audit compares recorded model against the commit trailer.
cp "$HOME_ROOT/runs/healthy.jsonl" "$HOME_ROOT/runs/sub-deepseek.jsonl"
cp "$HOME_ROOT/runs/healthy.done" "$HOME_ROOT/runs/sub-deepseek.done"
printf 'deepseek-v4.1-flash\n' > "$HOME_ROOT/runs/sub-deepseek.model"
printf 'openai-codex-github2\n' > "$HOME_ROOT/runs/sub-deepseek.route"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-deepseek "$REPO" openai-codex-github2 > "$ROOT/agc53-deepseek.out" 2>&1; then
  cat "$ROOT/agc53-deepseek.out" >&2
  fail 'a run that recorded the deepseek model must not pass on luna trailers'
fi
contains "$ROOT/agc53-deepseek.out" 'NO/WRONG TRAILER' 'the recorded model rejects the wrong trailer'
# An UNKNOWN recorded model is a NAMED refusal, never a silent pass and never a guess.
cp "$HOME_ROOT/runs/healthy.jsonl" "$HOME_ROOT/runs/sub-unknown.jsonl"
cp "$HOME_ROOT/runs/healthy.done" "$HOME_ROOT/runs/sub-unknown.done"
printf 'unknown\n' > "$HOME_ROOT/runs/sub-unknown.model"
printf 'openai-codex-github2\n' > "$HOME_ROOT/runs/sub-unknown.route"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-unknown "$REPO" openai-codex-github2 > "$ROOT/agc53-unknown.out" 2>&1; then
  cat "$ROOT/agc53-unknown.out" >&2
  fail 'an unknown recorded model must refuse rather than pass'
fi
contains "$ROOT/agc53-unknown.out" "trailer audit REFUSED: run sub-unknown recorded model 'unknown'" 'an unknown model is a named refusal'
contains "$ROOT/agc53-unknown.out" 'trailer audit skipped for sub-unknown' 'the skipped audit says why'
# A run with NO model record on a subscription route refuses, naming the route, instead of
# blaming the caller with `unknown route` / exiting 2.
cp "$HOME_ROOT/runs/healthy.jsonl" "$HOME_ROOT/runs/sub-nomodel.jsonl"
cp "$HOME_ROOT/runs/healthy.done" "$HOME_ROOT/runs/sub-nomodel.done"
printf 'openai-codex-github2\n' > "$HOME_ROOT/runs/sub-nomodel.route"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" sub-nomodel "$REPO" openai-codex-github2 > "$ROOT/agc53-nomodel.out" 2>&1; then
  cat "$ROOT/agc53-nomodel.out" >&2
  fail 'a subscription route with no model record must refuse rather than pass'
fi
contains "$ROOT/agc53-nomodel.out" "trailer audit REFUSED: run sub-nomodel is on subscription route 'openai-codex-github2'" 'the refusal names the route and the missing record'

printf "run-gate.commit=%s\nPASS ctl-status\nrun-gate: lane 'suite' verdict PASS; exit_code 0\n" \
  "$(git -C "$REPO" rev-parse HEAD)" > "$CONTROLLER_LOGS_DIR/suite.log"
printf "run-gate.commit=%s\nPASS ctl-status\nrun-gate: lane 'suite' verdict PASS; exit_code 0\n" \
  "$BASE" > "$CONTROLLER_LOGS_DIR/stale.log"
rm -f -- "$CONTROLLER_LOGS_DIR/suite.log"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none > "$ROOT/stale-gate.out" 2>&1; then fail 'stale gate evidence was accepted'; fi
contains "$ROOT/stale-gate.out" 'GATE EVIDENCE MISSING' 'gate log must name the exact current head'
write_gate_log
printf "run-gate.commit=%s\nPASS ctl-status\nFAIL hardening\nrun-gate: lane 'suite' verdict FAIL; exit_code 1\n" \
  "$(git -C "$REPO" rev-parse HEAD)" > "$CONTROLLER_LOGS_DIR/failing.log"
rm -f -- "$CONTROLLER_LOGS_DIR/suite.log"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none > "$ROOT/no-pass-gate.out" 2>&1; then fail 'gate evidence without a PASS line was accepted'; fi
contains "$ROOT/no-pass-gate.out" 'GATE EVIDENCE MISSING' 'a final FAIL verdict cannot be rescued by earlier PASS lines'
if grep -qF 'JOB-CHECK: green' "$ROOT/no-pass-gate.out"; then fail 'mixed PASS and final FAIL gate evidence printed green'; fi
write_gate_log
rm -f -- "$CONTROLLER_LOGS_DIR/failing.log"
python3 - "$ROOT/report.md" <<'PY'
import pathlib, sys
pathlib.Path(sys.argv[1]).write_text("Review evidence.\n" * 100)
PY
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna "$ROOT/report.md" > "$ROOT/stale-report.out" 2>&1; then
  fail 'report without the current head was accepted'
fi
contains "$ROOT/stale-report.out" 'REPORT DOES NOT NAME HEAD' 'report must name the current full or short head'
write_report
printf 'EXIT=0 AUTORESUME=2\n' > "$HOME_ROOT/runs/healthy.done"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/autoresume-done.out" 2>&1 || fail 'successful auto-resumed run marker was rejected'
contains "$ROOT/autoresume-done.out" 'JOB-CHECK: green' 'EXIT and AUTORESUME done markers are accepted'
printf 'EXIT=0\n' > "$HOME_ROOT/runs/healthy.done"
python3 - "$ROOT/report.md" "$(git -C "$REPO" rev-parse --short HEAD)" <<'PY'
import pathlib, sys
pathlib.Path(sys.argv[1]).write_text("Reviewed head: " + sys.argv[2] + "\n" + "Review evidence.\n" * 100)
PY
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none "$ROOT/report.md" > "$ROOT/short-report-head.out" 2>&1 \
  || fail 'report naming the short current head was rejected'
contains "$ROOT/short-report-head.out" 'JOB-CHECK: green' 'short HEAD report binding is accepted'
write_report
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" any > "$ROOT/route-any.out" 2>&1 || {
    cat "$ROOT/route-any.out" >&2
    fail 'route any should accept a supported Codex trailer on every commit'
  }
contains "$ROOT/route-any.out" 'trailers OK (all commits incl. merges: any)' 'prototype any route remains available'

git -C "$REPO" switch -qc claude-task "$BASE"
printf 'claude implementation\n' > "$REPO/claude.txt"
git -C "$REPO" add claude.txt
git -C "$REPO" commit -qm 'Claude route commit' -m 'Co-Authored-By: Claude Opus 4 <noreply@anthropic.com>'
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" any > "$ROOT/route-any-claude.out" 2>&1 || {
    cat "$ROOT/route-any-claude.out" >&2
    fail 'route any should accept the prototype Claude trailer form'
  }
contains "$ROOT/route-any-claude.out" 'trailers OK (all commits incl. merges: any)' 'prototype any route accepts Claude trailers'
git -C "$REPO" switch -q task
write_gate_log

git -C "$REPO" switch -qc any-multi-trailer "$BASE"
printf 'multi-trailer implementation\n' > "$REPO/multi-trailer.txt"
git -C "$REPO" add multi-trailer.txt
git -C "$REPO" commit -qm 'Claude and Codex multi-trailer commit' \
  -m 'Co-Authored-By: Claude Opus 4 <noreply@anthropic.com>' \
  -m 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>'
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" any > "$ROOT/route-any-multi.out" 2>&1 || {
    cat "$ROOT/route-any-multi.out" >&2
    fail 'route any should accept a commit with multiple known agent trailers'
  }
contains "$ROOT/route-any-multi.out" 'INFO: multiple agent trailers' 'multiple known agent trailers are informational'
contains "$ROOT/route-any-multi.out" 'trailers OK (all commits incl. merges: any)' 'allowed-set trailer mode accepts multiple known agents'
git -C "$REPO" switch -q task
write_gate_log

GOOD_HEAD=$(git -C "$REPO" rev-parse HEAD)
git -C "$REPO" commit --amend -m 'merge side without route trailer' -q
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" any > "$ROOT/merge-trailer.out" 2>&1; then
  fail 'merge commit without a trailer was accepted'
fi
contains "$ROOT/merge-trailer.out" 'NO/WRONG TRAILER' 'merge trailer is audited'
contains "$ROOT/merge-trailer.out" 'merge side without route trailer' 'merge failure identifies the merge commit'
git -C "$REPO" reset --hard -q "$GOOD_HEAD"
write_gate_log

write_reattach_evidence
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none "$ROOT/report.md" > "$ROOT/reattach-gate.out" 2>&1 \
  || {
    cat "$ROOT/reattach-gate.out" >&2
    fail 're-attached gate evidence with a bound container label was rejected'
  }
contains "$ROOT/reattach-gate.out" 're-attach gate evidence:' 're-attached evidence is accepted explicitly'
contains "$ROOT/reattach-gate.out" 'run-gate.commit=' 're-attach output names the resolved commit label'
write_report
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none "$ROOT/report.md" > "$ROOT/reattach-report-missing.out" 2>&1; then
  fail 're-attached evidence was accepted without a report naming its container'
fi
contains "$ROOT/reattach-report-missing.out" 'GATE EVIDENCE MISSING' 're-attach requires the report to name the collected container'
write_reattach_evidence
python3 - "$CONTROLLER_LOGS_DIR/original.log" "$(git -C "$REPO" rev-parse HEAD)" "$BASE" <<'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
path.write_text(path.read_text().replace(sys.argv[2], sys.argv[3]))
PY
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" none "$ROOT/report.md" > "$ROOT/reattach-wrong-label.out" 2>&1; then
  fail 're-attached evidence with a label for another commit was accepted'
fi
contains "$ROOT/reattach-wrong-label.out" 'GATE EVIDENCE MISSING' 're-attach label must bind the full current head'
write_gate_log
write_report

if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" ../escape "$REPO" luna > "$ROOT/traversal.out" 2>&1; then
  fail 'run-name traversal was accepted'
else rc=$?; [[ $rc == 2 ]] || fail "run-name traversal exit was $rc, expected 2"; fi
contains "$ROOT/traversal.out" 'invalid run name' 'run-name traversal guard fires before path checks'
if grep -qF 'RUN FILE MISSING:' "$ROOT/traversal.out"; then fail 'run path was built before rejecting traversal'; fi

mkdir -p "$REPO/reports" "$REPO/scripts/controller/reports"
printf 'stray report\n' > "$REPO/reports/stray.md"
printf 'nested stray report\n' > "$REPO/scripts/controller/reports/stray.md"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/stray-report.out" 2>&1; then
  fail 'untracked report litter was accepted'
fi
contains "$ROOT/stray-report.out" 'STRAY REPORT FILES IN WORKTREE (relative-path litter)' 'prototype report-litter detector is preserved'
contains "$ROOT/stray-report.out" '?? reports/' 'root report litter is listed'
contains "$ROOT/stray-report.out" '?? scripts/controller/reports/' 'nested project report litter is listed'
rm -f -- "$REPO/reports/stray.md" "$REPO/scripts/controller/reports/stray.md"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/healthy-after-stray.out" 2>&1 \
  || fail 'clean worktree did not recover after report-litter fixture removal'

# --- A1: the gate log must name the LANE and the PROJECT DIR it judged -------------
# One controller logs every project dir's gate into one directory, so a same-commit
# PASS in another lane or another project is not evidence for this one.
write_scoped_gate_log() {
  # $1 lane, $2 project dir (for the wrapper header), $3 optional extra docker label line
  local head
  head=$(git -C "$REPO" rev-parse HEAD)
  rm -f -- "$CONTROLLER_LOGS_DIR"/*.log
  {
    printf 'remote-gate.sh: host=v1001 run=rgw-scoped lane=%s:%s requested=%s\n' "$2" "$1" "$head"
    printf 'run-gate: docker argv: docker run -d --label run-gate.commit=%s\n' "$head"
    [[ -z ${3:-} ]] || printf 'run-gate: docker argv: docker run -d %s\n' "$3"
    printf "run-gate: lane '%s' verdict PASS; exit_code 0\n" "$1"
  } > "$CONTROLLER_LOGS_DIR/scoped.log"
}
write_report
write_scoped_gate_log suite scripts/controller
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna --lane suite --project-dir scripts/controller > "$ROOT/scoped-match.out" 2>&1 \
  || { cat "$ROOT/scoped-match.out" >&2; fail 'a gate bound to the requested lane and project dir was rejected'; }
contains "$ROOT/scoped-match.out" 'gate evidence:' 'a lane- and project-bound gate log is accepted'

# Another lane PASSing at this commit is NOT this lane's evidence.
write_scoped_gate_log suite-other scripts/controller
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna --lane suite --project-dir scripts/controller > "$ROOT/scoped-lane-mismatch.out" 2>&1; then
  fail 'a same-commit PASS in a DIFFERENT lane was accepted as this lane evidence'
fi
contains "$ROOT/scoped-lane-mismatch.out" 'GATE EVIDENCE MISSING' 'a different lane verdict line does not bind this lane'

# The same lane in a DIFFERENT project dir is not evidence either.
write_scoped_gate_log suite cmru
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna --lane suite --project-dir scripts/controller > "$ROOT/scoped-project-mismatch.out" 2>&1; then
  fail 'a same-commit PASS in a DIFFERENT project dir was accepted as this project evidence'
fi
contains "$ROOT/scoped-project-mismatch.out" 'GATE EVIDENCE PROJECT MISMATCH' 'the header project dir must match the requested one'

# A SHARD is NOT the requested lane's verdict (REVIEW-2026-12-14 holistic, BLOCKING 1).
# The product marks it itself -- `remote-gate.sh:1038` prints `SHARD PASS (not a full-run
# PASS)` -- so a one-shard PASS must not certify a deliverable that requires the whole lane.
# The previous version of this block asserted the OPPOSITE and called it acceptable, which
# is the defect the review names. It is inverted here, and the refusal is asserted by its
# OWN message so a silent filter (which would read as "no verdict") cannot pass.
write_scoped_gate_log 'suite.shard1of2' scripts/controller
printf "run-gate: lane 'suite.shard2of2' verdict PASS; exit_code 0\n" >> "$CONTROLLER_LOGS_DIR/scoped.log"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna --lane suite --project-dir scripts/controller > "$ROOT/scoped-shard.out" 2>&1; then
  cat "$ROOT/scoped-shard.out" >&2
  fail 'a shard PASS was accepted as the requested full lane verdict'
fi
contains "$ROOT/scoped-shard.out" 'GATE EVIDENCE SHARD ONLY' 'a shard-only PASS is refused by name, not filtered to silence'
contains "$ROOT/scoped-shard.out" 'suite.shard2of2' 'the refusal names WHICH shard was the only evidence'
not_contains "$ROOT/scoped-shard.out" 'GATE EVIDENCE PROJECT MISMATCH' 'shard lane naming is not a project mismatch'
# And a FULL-lane verdict beside a shard still wins: the rejection is of a shard as the ONLY
# evidence, not of shards existing.
write_scoped_gate_log suite scripts/controller
printf "run-gate: lane 'suite.shard1of2' verdict PASS; exit_code 0\n" >> "$CONTROLLER_LOGS_DIR/scoped.log"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna --lane suite --project-dir scripts/controller > "$ROOT/scoped-fullwins.out" 2>&1 \
  || { cat "$ROOT/scoped-fullwins.out" >&2; fail 'a full-lane PASS was rejected because a shard line was also present'; }
contains "$ROOT/scoped-fullwins.out" 'gate evidence:' 'a full-lane PASS with a shard beside it still lands'
not_contains "$ROOT/scoped-fullwins.out" 'GATE EVIDENCE SHARD ONLY' 'a full-lane PASS is not refused for a shard sharing the log'

# Without --lane/--project-dir the check stays permissive (prototype behaviour).
write_scoped_gate_log suite scripts/controller
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/scoped-unscoped.out" 2>&1 \
  || { cat "$ROOT/scoped-unscoped.out" >&2; fail 'a gate log without a --lane request was rejected'; }
write_gate_log

cp "$SCRIPT_DIR/fixtures/stalled-run.jsonl" "$HOME_ROOT/runs/stalled.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/stalled.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" stalled "$REPO" luna > "$ROOT/stalled.out" 2>&1; then fail 'stalled real-run fixture was accepted'; fi
contains "$ROOT/stalled.out" 'MID-WAIT ending' 'trimmed real-run fixture detects a mid-wait ending'

for fixture in reasoning-end intent-only usage-limit usage-limit-mid-wait usage-limit-dated clean-run reviewer-wait-mention killed-run; do
  cp "$SCRIPT_DIR/fixtures/$fixture.jsonl" "$HOME_ROOT/runs/$fixture.jsonl"
  printf 'EXIT=0\n' > "$HOME_ROOT/runs/$fixture.done"
done
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" reasoning-end "$REPO" none > "$ROOT/reasoning-end.out" 2>&1; then fail 'reasoning-end stream was accepted'; fi
contains "$ROOT/reasoning-end.out" 'REASONING-END' 'completed reasoning-only final item is classified'
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" intent-only "$REPO" none > "$ROOT/intent-fixture.out" 2>&1; then fail 'real intent-only ending was accepted'; fi
contains "$ROOT/intent-fixture.out" 'INTENT-ONLY ending' 'real intent-only fixture is classified'
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" usage-limit "$REPO" none > "$ROOT/usage-limit.out" 2>&1; then fail 'usage-limited stream was accepted'; fi
contains "$ROOT/usage-limit.out" 'USAGE-LIMIT (reset 3:46 PM)' 'usage-limit classification prints the reset time'
if grep -qF 'KILLED' "$ROOT/usage-limit.out"; then fail 'usage-limit classification was obscured by the generic killed class'; fi
if grep -qF 'EMPTY-RUN' "$ROOT/usage-limit.out"; then fail 'usage-limit classification was obscured by the empty-message class'; fi
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" usage-limit-mid-wait "$REPO" none > "$ROOT/usage-limit-mid-wait.out" 2>&1; then
  fail 'usage-limit ending after a pending-wait message was accepted'
fi
contains "$ROOT/usage-limit-mid-wait.out" 'USAGE-LIMIT (reset 3:46 PM)' 'usage-limit dominates a prior pending-wait message'
if grep -qF 'MID-WAIT ending' "$ROOT/usage-limit-mid-wait.out"; then
  fail 'pending-wait text obscured the usage-limit classification order'
fi
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" usage-limit-dated "$REPO" none > "$ROOT/usage-limit-dated.out" 2>&1; then
  fail 'dated usage-limit stream was accepted'
fi
contains "$ROOT/usage-limit-dated.out" 'USAGE-LIMIT (reset Nov 17th, 2026 12:59 AM)' 'dated usage-limit classification prints the retry text verbatim'
if grep -qF 'KILLED' "$ROOT/usage-limit-dated.out"; then
  fail 'dated usage-limit classification was obscured by the generic killed class'
fi
if grep -qF 'MID-WAIT ending' "$ROOT/usage-limit-dated.out"; then
  fail 'dated usage-limit classification was obscured by a wait detector'
fi
rm -f -- "$CONTROLLER_LOGS_DIR"/*.log
printf "run-gate.commit=%s\nPASS ctl-status\nrun-gate: lane 'suite' verdict PASS; exit_code 0\n" \
  "$BASE" > "$CONTROLLER_LOGS_DIR/old-head-pass.log"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" usage-limit "$REPO" none > "$ROOT/usage-old-gate.out" 2>&1; then
  fail 'usage-limited stream with an old green gate log was accepted'
fi
contains "$ROOT/usage-old-gate.out" 'USAGE-LIMIT (reset 3:46 PM)' 'usage-limit remains red with only old-head gate evidence'
contains "$ROOT/usage-old-gate.out" 'GATE EVIDENCE MISSING' 'old-head PASS is not current-head gate evidence'
if grep -qF 'JOB-CHECK: green' "$ROOT/usage-old-gate.out"; then fail 'usage-limited run printed green with an old-head gate'; fi
write_gate_log
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" clean-run "$REPO" none > "$ROOT/clean-run.out" 2>&1 || fail 'clean completed run was rejected'
contains "$ROOT/clean-run.out" 'JOB-CHECK: green' 'real clean-run fixture remains green'
printf '%s\n' \
  '{"type":"item.completed","item":{"type":"reasoning","text":"Thinking."}}' \
  '{"type":"item.completed","item":{"type":"command_execution","command":"true"}}' \
  '{"type":"item.completed","item":{"type":"agent_message","text":"Complete."}}' \
  '{"type":"turn.completed"}' > "$HOME_ROOT/runs/reasoning-followed-by-action.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/reasoning-followed-by-action.done"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" reasoning-followed-by-action "$REPO" none > "$ROOT/reasoning-followed.out" 2>&1 \
  || fail 'reasoning followed by a tool call and final message was treated as reasoning-end'
if grep -qF 'REASONING-END' "$ROOT/reasoning-followed.out"; then
  fail 'reasoning-end classification ignored a later tool call or message'
fi
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" reviewer-wait-mention "$REPO" none > "$ROOT/reviewer-wait.out" 2>&1 || fail 'reviewer closing message that discusses a wait was rejected'
if grep -qF 'MID-WAIT ending' "$ROOT/reviewer-wait.out"; then fail 'reviewer closing message mentioning a wait tripped MID-WAIT'; fi

write_wait_case() {
  local name=$1 expected=$2 message=$3
  python3 - "$HOME_ROOT/runs/$name.jsonl" "$message" <<'PY'
import json
import pathlib
import sys

events = [
    {"type": "turn.started"},
    {"type": "item.completed", "item": {"type": "agent_message", "text": sys.argv[2]}},
    {"type": "turn.completed"},
]
pathlib.Path(sys.argv[1]).write_text("\n".join(map(json.dumps, events)) + "\n")
PY
  printf 'EXIT=0\n' > "$HOME_ROOT/runs/$name.done"
  if [[ $expected == wait ]]; then
    if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
      "$SRC" "$name" "$REPO" none > "$ROOT/$name.out" 2>&1; then
      fail "pending wait ending was accepted: $message"
    fi
    contains "$ROOT/$name.out" 'MID-WAIT ending' "pending wait ending is classified: $name"
  else
    CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
      "$SRC" "$name" "$REPO" none > "$ROOT/$name.out" 2>&1 \
      || fail "completed closing message was rejected: $message"
    if grep -qF 'MID-WAIT ending' "$ROOT/$name.out"; then
      fail "non-pending closing message tripped MID-WAIT: $message"
    fi
  fi
}
wait_cases=(
  'wait-still-on-gate|wait|I am still waiting on the gate.'
  'wait-bare-on-gate|wait|Still waiting on the gate.'
  'wait-open-gate|wait|I am waiting for the gate to open.'
  'wait-continuing|wait|I am continuing to wait.'
  'wait-no-slot|wait|No slot release yet ... continuing to wait.'
  'wait-completed|clean|I was still waiting on the gate, but it opened and the check passed.'
  'wait-resolved-after-pending|clean|I am still waiting on the gate, but it opened and the check passed.'
  'wait-quoted|clean|The reviewer quoted “I am continuing to wait” as an example; the gate passed and the review is complete.'
  'wait-no-longer|clean|I am no longer waiting on the gate; the gate passed.'
)
for wait_case in "${wait_cases[@]}"; do
  IFS='|' read -r name expected message <<< "$wait_case"
  write_wait_case "$name" "$expected" "$message"
done

if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" killed-run "$REPO" none > "$ROOT/killed-run.out" 2>&1; then fail 'run without turn.completed was accepted'; fi
contains "$ROOT/killed-run.out" 'KILLED (no turn.completed)' 'unfinished stream is classified as killed'

if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna relative-report.md > "$ROOT/relative.out" 2>&1; then fail 'relative report path was accepted'; fi
contains "$ROOT/relative.out" 'REPORT PATH NOT ABSOLUTE' 'report path guard requires an absolute path'

printf 'short\n' > "$ROOT/short-report.md"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna "$ROOT/short-report.md" > "$ROOT/skeleton.out" 2>&1; then
  fail 'short report skeleton was accepted'
fi
contains "$ROOT/skeleton.out" 'REPORT LOOKS LIKE A SKELETON' 'report completeness guard fires'

printf '{"type":"item.completed","item":{"type":"agent_message","text":"I will inspect the gate output next."}}\n' \
  > "$HOME_ROOT/runs/intent.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/intent.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" intent "$REPO" luna > "$ROOT/intent.out" 2>&1; then fail 'intent-only ending was accepted'; fi
contains "$ROOT/intent.out" 'INTENT-ONLY ending' 'intent-only ending detector fires'

printf '{"type":"item.completed","item":{"type":"agent_message","text":"*** Begin Patch"}}\n' \
  > "$HOME_ROOT/runs/tooltext.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/tooltext.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" tooltext "$REPO" luna > "$ROOT/tooltext.out" 2>&1; then fail 'tool-call text was accepted'; fi
contains "$ROOT/tooltext.out" 'TOOL-CALL-AS-TEXT' 'tool-call text detector fires'

printf '{"type":"item.completed","item":{"type":"agent_message","text":""}}\n' \
  > "$HOME_ROOT/runs/empty-final.jsonl"
printf 'EXIT=0\n' > "$HOME_ROOT/runs/empty-final.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" empty-final "$REPO" luna > "$ROOT/empty-final.out" 2>&1; then
  fail 'empty final message was accepted'
fi
contains "$ROOT/empty-final.out" 'EMPTY-RUN (no final agent message)' 'empty final-message detector fires'

printf '{"type":"item.completed","item":{"type":"agent_message","text":"Complete."}}\n' \
  > "$HOME_ROOT/runs/child-fail.jsonl"
printf 'EXIT=7\n' > "$HOME_ROOT/runs/child-fail.done"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" child-fail "$REPO" luna > "$ROOT/child-fail.out" 2>&1; then fail 'nonzero child exit was accepted'; fi
contains "$ROOT/child-fail.out" 'CHILD EXIT IS NOT ZERO: EXIT=7' 'child exit marker is checked'

printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/running.jsonl"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" running "$REPO" luna > "$ROOT/running.out" 2>&1 || fail 'unfinished run did not retain the prototype active status'
contains "$ROOT/running.out" 'RUNNING (no .done)' 'prototype unfinished-run status is preserved'

if ! CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" missing-stream "$REPO" luna > "$ROOT/missing-stream.out" 2>&1; then
  cat "$ROOT/missing-stream.out" >&2
  fail 'prototype missing-.done behavior should report RUNNING with exit 0'
fi
contains "$ROOT/missing-stream.out" 'RUNNING (no .done)' 'missing stream does not change prototype status'
contains "$ROOT/missing-stream.out" 'owner record: none' \
  'a run with no owner record says that a live and a dead wrapper cannot be told apart here'

# A name with no .done is three different real states, and the reader must tell
# them apart from the owner record every wrapper writes on a claim:
#   live owner   -> RUNNING (exit 0)
#   dead owner   -> DIED (red flag; the controller may relaunch)
#   no record    -> RUNNING (no .done) + "owner record: none" (exit 0)
pid_start_ticks() {
  local rest index=0 field
  rest=$(sed 's/^[^)]*) //' "/proc/$1/stat") || return 1
  for field in $rest; do
    index=$((index + 1))
    if (( index == 20 )); then printf '%s' "$field"; return 0; fi
  done
  return 1
}
boot_id=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null || printf '%s' '-')
printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/live-owner.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=%s boot_id=%s\n' \
  "$$" "$(date -u +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(pid_start_ticks $$)" "$boot_id" \
  > "$HOME_ROOT/runs/live-owner.lock"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" live-owner "$REPO" luna > "$ROOT/live-owner.out" 2>&1 \
  || { cat "$ROOT/live-owner.out" >&2; fail 'a live owner was reported as dead'; }
contains "$ROOT/live-owner.out" "owner record: pid $$ alive" 'a live owner is named as the run owner'

# A pi PID namespace cannot signal a PID from the outer namespace, even though
# the shared procfs still exposes its /proc entry. Procfs presence therefore
# keeps this owner live when kill -0 cannot reach it.
printf 'kill() { return 1; }\n' > "$ROOT/kill-hidden.sh"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO BASH_ENV="$ROOT/kill-hidden.sh" \
  "$SRC" live-owner "$REPO" luna > "$ROOT/live-owner-proc.out" 2>&1 \
  || { cat "$ROOT/live-owner-proc.out" >&2; fail 'an owner visible in procfs was reported dead when kill -0 could not reach it'; }
contains "$ROOT/live-owner-proc.out" 'RUNNING (no .done)' \
  'procfs presence keeps an owner live when kill -0 cannot reach the outer pid'

printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/dead-owner.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=%s boot_id=%s\n' \
  2147483646 1700000000 2023-11-14T22:13:20Z 12345 "$boot_id" \
  > "$HOME_ROOT/runs/dead-owner.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" dead-owner "$REPO" luna > "$ROOT/dead-owner.out" 2>&1; then
  cat "$ROOT/dead-owner.out" >&2
  fail 'a dead owner without .done was accepted as a running job'
fi
contains "$ROOT/dead-owner.out" 'DIED (wrapper pid 2147483646 gone, no .done)' \
  'a dead owner without .done is DIED, not RUNNING'

# A killed wrapper often leaves no `.thread`, and a controller with no thread id
# can only start over. The id is already in the run's own stream, so it is
# recovered from there, reported as a fact, and the EXACT resume command printed.
printf '{"type":"session","id":"recovered-thread-abc"}\n' \
  > "$HOME_ROOT/runs/dead-no-thread.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=12345 boot_id=%s\n' \
  2147483646 1700000000 2023-11-14T22:13:20Z "$boot_id" \
  > "$HOME_ROOT/runs/dead-no-thread.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" dead-no-thread "$REPO" deepseek-pi > "$ROOT/dead-no-thread.out" 2>&1; then
  cat "$ROOT/dead-no-thread.out" >&2
  fail 'a dead owner whose thread was missing was accepted as running'
fi
contains "$ROOT/dead-no-thread.out" 'thread: recovered-thread-abc' \
  'a missing .thread is recovered from the run stream as a stated fact'
contains "$ROOT/dead-no-thread.out" 'resume: ' \
  'a dead owner with a recovered thread prints the exact resume command'
contains "$ROOT/dead-no-thread.out" 'pi-impl.sh' \
  'the resume command names the wrapper for this route'
contains "$ROOT/dead-no-thread.out" 'resume recovered-thread-abc' \
  'the resume command carries the recovered thread id'
# The recovery is from the STREAM, not from a file the controller invented: no
# `.thread` is written by this read-only check.
[[ ! -e $HOME_ROOT/runs/dead-no-thread.thread ]] \
  || fail 'job-check wrote a .thread file instead of reporting the recovered id'
# A dead run whose stream carries no id says so instead of guessing one.
printf '{"type":"agent_start"}\n' > "$HOME_ROOT/runs/dead-no-id.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=12345 boot_id=%s\n' \
  2147483646 1700000000 2023-11-14T22:13:20Z "$boot_id" \
  > "$HOME_ROOT/runs/dead-no-id.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" dead-no-id "$REPO" deepseek-pi > "$ROOT/dead-no-id.out" 2>&1; then
  fail 'a dead owner with no recoverable id was accepted as running'
fi
contains "$ROOT/dead-no-id.out" 'thread: none' \
  'a run with no recoverable thread id says none instead of inventing one'
not_contains "$ROOT/dead-no-id.out" 'resume: ' \
  'no resume command is printed without a thread id'

# CTL-23: a name that was CLAIMED but never started. A launch that refuses after
# the claim leaves only the empty lock file the claim created (the owner record is
# written once the launch is real), and that is neither a dead wrapper (DIED) nor
# a running one. The kernel lock tells a refused or killed launch (free) from a
# wrapper that is still preflighting (held).
: > "$HOME_ROOT/runs/refused-only.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" refused-only "$REPO" luna > "$ROOT/refused-only.out" 2>&1; then
  cat "$ROOT/refused-only.out" >&2
  fail 'a name that was claimed and never started was accepted as running'
fi
contains "$ROOT/refused-only.out" 'NOT-STARTED' 'a claimed-but-never-started name says it never started'
not_contains "$ROOT/refused-only.out" 'DIED' 'a name that never started is not reported as a dead wrapper'
not_contains "$ROOT/refused-only.out" 'RUNNING' 'a name that never started is not reported as running'
# The same empty lock while a wrapper HOLDS it: the wrapper is preflighting.
: > "$HOME_ROOT/runs/preflighting.lock"
exec {preflight_fd}>>"$HOME_ROOT/runs/preflighting.lock"
flock -n "$preflight_fd" || fail 'the check could not take the lock it simulates a wrapper with'
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" preflighting "$REPO" luna > "$ROOT/preflighting.out" 2>&1 \
  || { cat "$ROOT/preflighting.out" >&2; exec {preflight_fd}>&-; fail 'a name held by a preflighting wrapper was reported as not started'; }
exec {preflight_fd}>&-
contains "$ROOT/preflighting.out" 'RUNNING (no .done)' 'a held empty lock is a wrapper that is still starting'
contains "$ROOT/preflighting.out" 'still preflighting' 'the preflighting wrapper is named as such'
not_contains "$ROOT/preflighting.out" 'NOT-STARTED' 'a held lock is not a name that never started'
# A DIED name that is being RESUMED: the record still names the previous (dead)
# owner because the resuming wrapper has not reached its own record yet, and the
# kernel lock says a wrapper holds the name. That is preflighting, not DIED; the
# same record with nobody holding the lock stays DIED (the dead-owner case above).
printf '{"type":"session","id":"resumed-thread"}\n' > "$HOME_ROOT/runs/resumed-preflight.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=12345 boot_id=%s\n' \
  2147483646 1700000000 2023-11-14T22:13:20Z "$boot_id" > "$HOME_ROOT/runs/resumed-preflight.lock"
exec {resume_fd}>>"$HOME_ROOT/runs/resumed-preflight.lock"
flock -n "$resume_fd" || fail 'the check could not take the lock it simulates a resuming wrapper with'
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" resumed-preflight "$REPO" deepseek-pi > "$ROOT/resumed-preflight.out" 2>&1 \
  || { cat "$ROOT/resumed-preflight.out" >&2; exec {resume_fd}>&-; fail 'a held lock with a dead previous owner was reported as DIED'; }
exec {resume_fd}>&-
contains "$ROOT/resumed-preflight.out" 'RUNNING (preflighting, previous owner gone)' \
  'a held lock with a dead previous owner is a resume that is still preflighting'
not_contains "$ROOT/resumed-preflight.out" 'DIED' 'a resuming wrapper is not reported as a dead one'
# The same record once the resuming wrapper is gone (the lock is free) is DIED.
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" resumed-preflight "$REPO" deepseek-pi > "$ROOT/resumed-gone.out" 2>&1; then
  fail 'a dead previous owner with a free lock was accepted as running'
fi
contains "$ROOT/resumed-gone.out" 'DIED (wrapper pid 2147483646 gone, no .done)' \
  'the same record with a free lock is DIED'
# A lock that holds something unparsable is not the claim's empty file: no claim
# is inferred from it, and the prototype wording is kept.
printf 'not an owner record\n' > "$HOME_ROOT/runs/garbage-lock.lock"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" garbage-lock "$REPO" luna > "$ROOT/garbage-lock.out" 2>&1 \
  || { cat "$ROOT/garbage-lock.out" >&2; fail 'an unparsable lock was reported as not started'; }
contains "$ROOT/garbage-lock.out" 'owner record: none' 'an unparsable lock keeps the no-record wording'
not_contains "$ROOT/garbage-lock.out" 'NOT-STARTED' 'an unparsable lock is not a claimed-but-never-started name'
# An empty lock beside a stream is a run something else started: the prototype
# wording (no record, a live and a dead wrapper cannot be told apart) is kept.
: > "$HOME_ROOT/runs/empty-lock-stream.lock"
printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/empty-lock-stream.jsonl"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" empty-lock-stream "$REPO" luna > "$ROOT/empty-lock-stream.out" 2>&1 \
  || { cat "$ROOT/empty-lock-stream.out" >&2; fail 'an empty lock beside a stream was reported as not started'; }
contains "$ROOT/empty-lock-stream.out" 'owner record: none' 'an empty lock beside a stream keeps the no-record wording'
not_contains "$ROOT/empty-lock-stream.out" 'NOT-STARTED' 'a name with a stream has started'

# A recycled pid: the recorded pid exists NOW but its kernel start time differs,
# so it is not the owner this record describes.
printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/recycled-owner.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=1 boot_id=%s\n' \
  "$$" "$(date -u +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$boot_id" \
  > "$HOME_ROOT/runs/recycled-owner.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" recycled-owner "$REPO" luna > "$ROOT/recycled-owner.out" 2>&1; then
  cat "$ROOT/recycled-owner.out" >&2
  fail 'a recycled pid was accepted as the run owner'
fi
contains "$ROOT/recycled-owner.out" 'DIED (wrapper pid' 'a recycled owner pid is DIED'
contains "$ROOT/recycled-owner.out" 'recycled' 'the recycled pid is named as recycled'

# A dead owner from a previous boot is dead even when its pid number is in use.
printf '{"type":"item.completed","item":{"type":"agent_message","text":"working"}}\n' \
  > "$HOME_ROOT/runs/old-boot-owner.jsonl"
printf 'pid=%s started_epoch=%s started_utc=%s pid_start_ticks=%s boot_id=00000000-0000-0000-0000-000000000000\n' \
  "$$" "$(date -u +%s)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(pid_start_ticks $$)" \
  > "$HOME_ROOT/runs/old-boot-owner.lock"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" old-boot-owner "$REPO" luna > "$ROOT/old-boot-owner.out" 2>&1; then
  cat "$ROOT/old-boot-owner.out" >&2
  fail 'an owner recorded under a previous boot was accepted as live'
fi
contains "$ROOT/old-boot-owner.out" 'previous boot' 'an owner from a previous boot is DIED'

printf 'dirty\n' > "$REPO/dirty.txt"
if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=origin/main \
  "$SRC" healthy "$REPO" luna > "$ROOT/dirty.out" 2>&1; then fail 'dirty worktree was accepted'; fi
contains "$ROOT/dirty.out" 'DIRTY WORKTREE' 'dirty worktree guard fires'

if CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO CONTROLLER_BASE_REF=missing-ref \
  "$SRC" healthy "$REPO" luna > "$ROOT/missing-base.out" 2>&1; then fail 'missing base ref was accepted'; fi
contains "$ROOT/missing-base.out" 'BASE REF MISSING OR HEAD UNREADABLE: missing-ref' 'missing trailer audit base fails loudly'

echo 'PASS job-check: real-run fixtures, dated usage-limit, completion, absolute report, clean tree, all commit trailers including merge'
