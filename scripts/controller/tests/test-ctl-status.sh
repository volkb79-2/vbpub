#!/usr/bin/env bash
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SRC=${CTL_STATUS_SCRIPT:-$SCRIPT_DIR/../ctl-status.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/ctl-status-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

HOME_ROOT=$ROOT/controller
REPO=$ROOT/repo
mkdir -p "$HOME_ROOT/logs/host-sat-queue" "$HOME_ROOT/runs" "$REPO"
git -C "$REPO" init -q
git -C "$REPO" config user.name test
git -C "$REPO" config user.email test@example.invalid
printf 'fixture\n' > "$REPO/README.md"
git -C "$REPO" add README.md && git -C "$REPO" commit -qm baseline
printf '{"hosts":{"runner-a":{"queue_lanes":["fake/project|suite"]}}}\n' > "$HOME_ROOT/hosts.local.json"

now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
printf 'utc\thost\tlane\tcommit\trun_name\tverdict\tseconds\tlog\texit_code\n' > "$HOME_ROOT/logs/host-sat-results.tsv"
for n in 1 2; do printf '%s\trunner-a\tfake/project|suite\tdeadbeef\tsat-infra-%s\tINFRA:NO_FINISH\t1\tfake.log\t-\n' "$now" "$n" >> "$HOME_ROOT/logs/host-sat-results.tsv"; done
echo "$$" > "$HOME_ROOT/logs/host-sat-queue/runner-a.pid"
printf 'sat-fake runner-a\n' > "$HOME_ROOT/logs/host-sat-queue/runner-a.current"
printf 'host-sat queue self-pause\nby=queue-auto\nhost=runner-a\nlast_result=INFRA:NO_FINISH\n' > "$HOME_ROOT/host-sat-queue.disabled.runner-a"

CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status.out" 2>&1
contains "$ROOT/status.out" 'runner-a: loop alive pid=' 'status reports configured queue liveness'
contains "$ROOT/status.out" 'INFRA streak=2' 'status derives consecutive infrastructure failures'
contains "$ROOT/status.out" 'in flight: sat-fake runner-a' 'status shows current lane'
contains "$ROOT/status.out" 'by=queue-auto' 'status prints pause metadata'
contains "$ROOT/status.out" 'ATTENTION runner-a: INFRA streak=2' 'two INFRA results trigger attention'

# Without a pause flag, attention must come from the streak threshold itself.
rm -f -- "$HOME_ROOT/host-sat-queue.disabled.runner-a"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-streak-only.out" 2>&1
contains "$ROOT/status-streak-only.out" 'ATTENTION runner-a: INFRA streak=2' 'two INFRA results trigger attention without a pause flag'

# A later PASS resets the streak, while a newer pause flag remains actionable.
printf '%s\trunner-a\tfake/project|suite\tdeadbeef\tsat-pass\tPASS\t1\tfake.log\t0\n' "$now" >> "$HOME_ROOT/logs/host-sat-results.tsv"
touch -d "@$(( $(date +%s) + 5 ))" "$HOME_ROOT/host-sat-queue.disabled.runner-a"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-after-pass.out" 2>&1
contains "$ROOT/status-after-pass.out" 'INFRA streak=0' 'PASS resets the INFRA streak'
contains "$ROOT/status-after-pass.out" 'pause flag is newer than the last PASS' 'newer pause flag raises attention'

rm -f -- "$HOME_ROOT/host-sat-queue.disabled.runner-a"
touch "$HOME_ROOT/host-sat-queue.disabled"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-global.out" 2>&1
contains "$ROOT/status-global.out" 'host flag: none' 'status shows missing host flag'
contains "$ROOT/status-global.out" 'global flag present' 'status shows global pause flag'
not_contains "$ROOT/status-global.out" 'ATTENTION runner-a:' 'global flag after PASS does not invent a host-specific alert'

NO_HOST_HOME=$ROOT/no-host-config
CONTROLLER_HOME=$NO_HOST_HOME CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-no-host-config.out" 2>&1
contains "$ROOT/status-no-host-config.out" 'configure ' 'missing local host config is explained'

FRESH_HOME=$ROOT/fresh-controller
mkdir -p "$FRESH_HOME"
printf '{"hosts":{"runner-a":{"queue_lanes":["fake/project|suite"]}}}\n' > "$FRESH_HOME/hosts.local.json"
if CONTROLLER_HOME=$FRESH_HOME CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-fresh.out" 2>&1; then
  :
else
  cat "$ROOT/status-fresh.out" >&2
  fail 'fresh controller status must succeed without logs or results TSV'
fi
not_contains "$ROOT/status-fresh.out" '--- recent host queue results' 'fresh status omits the absent results section'

printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-stalled.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-stalled.route"
touch -d '@0' "$HOME_ROOT/runs/pi-stalled.jsonl"
# pi-review.sh APPENDS REVIEW-MODIFIED-TREE after pi-impl.sh's own line 1, which
# can read `EXIT=0 OUTCOME=SUCCESS` for a reviewer commit: the run row must
# carry the flag, or ctl-status shows a tampered review as green.
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-flagged.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-flagged.route"
printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-MODIFIED-TREE\n' > "$HOME_ROOT/runs/pi-review-flagged.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-clean.jsonl"
printf 'deepseek-pi-volker\n' > "$HOME_ROOT/runs/pi-review-clean.route"
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$HOME_ROOT/runs/pi-review-clean.done"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-pi.out" 2>&1
contains "$ROOT/status-pi.out" 'pi-stalled route=deepseek-pi-github2 RUNNING' 'status lists a pi run and its selected route'
contains "$ROOT/status-pi.out" 'STALLED?' 'a pi stream with an old last event receives the normal stall warning'
contains "$ROOT/status-pi.out" 'REVIEW-MODIFIED-TREE EXIT=0 OUTCOME=SUCCESS' \
  'status prints the modified-tree flag beside the pi-impl line instead of hiding it'
contains "$ROOT/status-pi.out" 'pi-review-clean route=deepseek-pi-volker EXIT=0 OUTCOME=SUCCESS' \
  'status keeps an unflagged review row unmarked'

printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-BUDGET\n' > "$HOME_ROOT/runs/pi-review-budget.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-budget.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-budget.route"
printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-NO-REPORT\n' > "$HOME_ROOT/runs/pi-review-notext.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-notext.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-notext.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-pi-verdicts.out" 2>&1
contains "$ROOT/status-pi-verdicts.out" 'REVIEW-BUDGET EXIT=0 OUTCOME=SUCCESS' \
  'status prints a budget-stopped review as stopped'
contains "$ROOT/status-pi-verdicts.out" 'REVIEW-NO-REPORT EXIT=0 OUTCOME=SUCCESS' \
  'status prints a text-less review beside its pi-impl line'
# REVIEW-FIXED-TREE is a NOTE, not a red verdict: the reviewer made an easy fix
# under its own trailer, which the operator allows (2026-12-13). The row must
# show the fix (so it is not hidden) without reading as a failure (unit 4 step 5).
printf 'EXIT=0 OUTCOME=SUCCESS\nREVIEW-FIXED-TREE\n' > "$HOME_ROOT/runs/pi-review-fixed.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-fixed.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-fixed.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-pi-fixed.out" 2>&1
contains "$ROOT/status-pi-fixed.out" 'REVIEW-FIXED-TREE' \
  'status shows the allowed fix rather than hiding it'
if grep -qF 'REVIEW-FIXED-TREE EXIT=' "$ROOT/status-pi-fixed.out"; then
  fail 'an allowed reviewer fix was printed as a RED verdict beside the marker line'
fi
# ADJUDICATION-SKIPPED must be visible: an unverified review must not look clear.
printf 'EXIT=0 OUTCOME=SUCCESS\nADJUDICATION-SKIPPED\n' > "$HOME_ROOT/runs/pi-review-skip.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-skip.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-skip.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-pi-skip.out" 2>&1
contains "$ROOT/status-pi-skip.out" 'ADJUDICATION-SKIPPED' \
  'status shows that a review could not be adjudicated'

# The fourth verdict, and the no-marker fallback shape: pi-review.sh writes
# `EXIT=5 OUTCOME=REVIEW-BUDGET` as line 1 when the launch left no marker. The
# verdict is then already IN line 1, and the row must not print it twice.
printf 'EXIT=5 OUTCOME=REVIEW-BUDGET\nREVIEW-NOT-SETTLED\n' > "$HOME_ROOT/runs/pi-review-notsettled.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-notsettled.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-notsettled.route"
printf 'EXIT=5 OUTCOME=REVIEW-BUDGET\n' > "$HOME_ROOT/runs/pi-review-line1-verdict.done"
printf '{"type":"session","id":"pi-session-fixture"}\n' > "$HOME_ROOT/runs/pi-review-line1-verdict.jsonl"
printf 'deepseek-pi-github2\n' > "$HOME_ROOT/runs/pi-review-line1-verdict.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-pi-more.out" 2>&1
contains "$ROOT/status-pi-more.out" 'REVIEW-NOT-SETTLED EXIT=5 OUTCOME=REVIEW-BUDGET' \
  'status prints the not-settled verdict beside its pi-impl line'
contains "$ROOT/status-pi-more.out" 'pi-review-line1-verdict route=deepseek-pi-github2 EXIT=5 OUTCOME=REVIEW-BUDGET' \
  'status does not print a verdict twice when the marker line 1 already carries it'
! grep -qF 'REVIEW-BUDGET REVIEW-BUDGET' "$ROOT/status-pi-more.out" \
  || fail 'status printed the same verdict twice for one run'
rm -f -- "$HOME_ROOT/runs/pi-review-notsettled."* "$HOME_ROOT/runs/pi-review-line1-verdict."*

rm -f -- "$HOME_ROOT/runs/pi-review-flagged."* "$HOME_ROOT/runs/pi-review-clean."* \
  "$HOME_ROOT/runs/pi-review-budget."* "$HOME_ROOT/runs/pi-review-notext."*

# Queue liveness must survive a pid namespace. The check above wrote `$$` as the
# queue pid, which is in the CALLER's namespace, so `kill -0` answered it and the
# namespace blindness stayed invisible for the whole life of this test. The real
# shape is a host pid seen from inside a sandbox: a procfs entry exists (the
# procfs is the host's) while `kill(2)`, which resolves in the CALLER's namespace,
# answers ESRCH. "I could not signal it" must not be reported as "it is gone".
#
# This is checked on the helper directly, with a constructed seam, rather than by
# hunting for a real un-signalable host pid: the gate container has no pid
# namespace at all, so a host-dependent witness would pass for the wrong reason
# there -- which is exactly how the defect survived. lib.sh is unit-checked the
# same way the rest of the controller kit is (test-lib.sh).
CTL_LIB=$SCRIPT_DIR/../lib.sh
[[ -r $CTL_LIB ]] || fail 'lib.sh is missing; cannot check the liveness helper'
(
  # shellcheck source=/dev/null
  . "$CTL_LIB" || exit 1
  seam=$ROOT/proc-seam
  mkdir -p "$seam"

  # (a) procfs lists it, kill cannot reach it -> ALIVE (the namespace case).
  mkdir -p "$seam/924001"
  printf '%s (%s) S 1 2 3 4 5
' 924001 fake > "$seam/924001/stat"
  CONTROLLER_PROC_ROOT=$seam controller_pid_alive 924001 \
    || { echo 'FAIL: a pid procfs lists was reported DEAD when kill could not reach it'; exit 1; }

  # (b) neither procfs nor kill knows it -> DEAD (must not always say alive).
  CONTROLLER_PROC_ROOT=$seam controller_pid_alive 924002 \
    && { echo 'FAIL: an absent pid was reported alive'; exit 1; }

  # (c) a zombie has ended -> DEAD, even though its procfs entry exists.
  mkdir -p "$seam/924003"
  printf '%s (%s) Z 1 2 3 4 5
' 924003 fake > "$seam/924003/stat"
  CONTROLLER_PROC_ROOT=$seam controller_pid_alive 924003 \
    && { echo 'FAIL: a zombie was reported alive'; exit 1; }

  # (d) a live pid in the caller's own namespace -> ALIVE (the ordinary case).
  controller_pid_alive $$ \
    || { echo 'FAIL: a live same-namespace pid was reported DEAD'; exit 1; }
) || fail 'the liveness helper does not answer the four states correctly'

# The integration point: the status report must route through that helper, so a
# queue pid the caller cannot signal still reads alive. The seam is how that is
# made observable here.
printf '%s\n' 924001 > "$HOME_ROOT/logs/host-sat-queue/runner-a.pid"
mkdir -p "$ROOT/proc-seam-integration/924001"
printf '%s (%s) S 1 2 3 4 5\n' 924001 fake > "$ROOT/proc-seam-integration/924001/stat"
CONTROLLER_PROC_ROOT=$ROOT/proc-seam-integration CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO \
  "$SRC" > "$ROOT/status-unsignalable.out" 2>&1
contains "$ROOT/status-unsignalable.out" 'runner-a: loop alive pid=924001' \
  'status reports a queue pid alive from procfs even when kill cannot reach it'

# And an absent pid is still DEAD through the same path.
printf '%s\n' 924002 > "$HOME_ROOT/logs/host-sat-queue/runner-a.pid"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_REPO=$REPO "$SRC" > "$ROOT/status-absent.out" 2>&1
contains "$ROOT/status-absent.out" 'runner-a: loop DEAD' \
  'an absent queue pid is still reported DEAD'

# Restore a live queue pid for any later section.
printf '%s\n' "$$" > "$HOME_ROOT/logs/host-sat-queue/runner-a.pid"

# AGC-48: the runs live where CONTROLLER_RUNS_DIR says, not at $CONTROLLER_HOME/runs. This estate
# configures it elsewhere, and this section used to print 108-hour-old rows from the home-default
# while 1,972 current runs sat unread. Each directory gets ONE distinct run, so the listing proves
# which one was read rather than merely that a row appeared.
CONFIGURED_RUNS=$ROOT/elsewhere/runs
mkdir -p "$CONFIGURED_RUNS"
printf '{"type":"session","id":"configured"}\n' > "$CONFIGURED_RUNS/configured-run.jsonl"
printf 'deepseek-pi-github2\n' > "$CONFIGURED_RUNS/configured-run.route"
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$CONFIGURED_RUNS/configured-run.done"
printf '{"type":"session","id":"decoy"}\n' > "$HOME_ROOT/runs/decoy-only.jsonl"
printf 'decoy-route\n' > "$HOME_ROOT/runs/decoy-only.route"
CONTROLLER_HOME=$HOME_ROOT CONTROLLER_RUNS_DIR=$CONFIGURED_RUNS CONTROLLER_REPO=$REPO \
  "$SRC" > "$ROOT/status-configured.out" 2>&1
contains "$ROOT/status-configured.out" 'configured-run' \
  'a configured CONTROLLER_RUNS_DIR is the one read'
contains "$ROOT/status-configured.out" 'route=deepseek-pi-github2 EXIT=0 OUTCOME=SUCCESS' \
  'the configured run keeps its route and settled outcome'
not_contains "$ROOT/status-configured.out" 'decoy-only' \
  'the home-default runs dir is NOT read when CONTROLLER_RUNS_DIR is configured'

echo 'PASS ctl-status: repo snapshot, queue liveness, streak, pause metadata, attention, pi run stalls, review verdicts, missing config, configured runs dir'
