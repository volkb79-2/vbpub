#!/usr/bin/env bash
set -uo pipefail
# AGC-20's WIRING: the join between `agctl restart-due` (the decision) and `route-relaunch.sh`
# (the executor), with a PLAN/APPLY split.
#
# The properties that matter, in the order they matter:
#   1. nothing non-due ever reaches the relaunch -- the executor ends a live session;
#   2. an UNKNOWN or malformed allowance never fires (delegated to restart-due, pinned here too,
#      because a join that re-decided would be a second authority);
#   3. the DEFAULT is plan-only: a due restart does not apply itself without --apply;
#   4. a refused destination (exit 4) is passed through, not papered over.
#
# Both joined programs are seams, so this proves the JOIN without agctl, a harness, a pane,
# a credential or a healthy window.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET=$SCRIPT_DIR/../ctl-restart-check.sh
[[ -x $TARGET ]] || { echo "FAIL: $TARGET is not executable (the lane's ctl-hygiene check wants 100755)" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-restart-check.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

CALLS=$ROOT/calls.log
BIN=$ROOT/bin
mkdir -p "$BIN"

# A fake agctl whose answer is chosen per scenario by $FAKE_DUE_RC, and which records its argv.
cat > "$BIN/agctl" <<'SH'
#!/usr/bin/env bash
printf 'AGCTL %s\n' "$*" >> "$CALLS"
if [[ ${1-} == restart-due ]]; then
  printf 'restart: %s\n' "${FAKE_DUE_TEXT:-not-yet}"
  exit "${FAKE_DUE_RC:-1}"
fi
exit 2
SH
chmod +x "$BIN/agctl"

# A fake executor: records the call. Refuses an empty pane unless the scenario asks for it.
cat > "$BIN/route-relaunch.sh" <<'SH'
#!/usr/bin/env bash
printf 'RELAUNCH %s\n' "$*" >> "$CALLS"
exit "${FAKE_RELAUNCH_RC:-0}"
SH
chmod +x "$BIN/route-relaunch.sh"

write_allowance() { # $1 = class, $2 = used_percent (empty for none)
  python3 - "$ROOT/allowance.json" "$1" "$2" <<'PY'
import json, sys, time
path, klass, pct = sys.argv[1], sys.argv[2], sys.argv[3]
doc = {"account": "github2", "class": klass, "observed_at": time.time() - 5}
if pct != "":
    doc["used_percent"] = float(pct)
open(path, "w", encoding="utf-8").write(json.dumps(doc))
PY
}

run_check() { # $1 = due rc, $2 = due text, rest = launcher args
  local rc=$1 text=$2; shift 2
  : > "$CALLS"
  FAKE_DUE_RC=$rc FAKE_DUE_TEXT=$text CALLS=$CALLS \
    CTL_RESTART_AGCTL="$BIN/agctl" CTL_RESTART_RELAUNCH="$BIN/route-relaunch.sh" \
    CTL_RESTART_AT_OR_ABOVE=90 CTL_RESTART_CLEAR_AT_OR_BELOW=70 CTL_RESTART_MAX_AGE_SECONDS=600 \
    CTL_RESTART_CANDIDATES='deepseek-volker,eligible' \
    bash "$TARGET" "$@" 2>"$ROOT/stderr"
}

# 1. not due -> nothing reaches the executor.
write_allowance live 30
rc=0; run_check 1 'restart: not-yet' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 0 )) || { cat "$ROOT/stderr" >&2; fail "a not-due check must exit 0, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'a not-due check reached the executor'; }
grep -q 'not due a restart' "$ROOT/stderr" || fail 'it did not say the account was not due'

# 2. an UNKNOWN allowance never fires, even though the fake would say due.
#    (restart-due is the authority; this pins that the join does not act on its own reading.)
write_allowance unknown ''
rc=0; run_check 1 'restart: not-yet' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 0 )) || fail "an unknown allowance must be a no-op, got $rc"
! grep -q 'RELAUNCH' "$CALLS" || fail 'an unknown allowance reached the executor'
# The class must be PASSED THROUGH, not defaulted: an empty class would make restart-due refuse
# or default, either of which is this script inventing a measurement.
grep -q -- '--klass unknown' "$CALLS" || { cat "$CALLS" >&2; fail 'the class was not passed through to restart-due'; }

# 3. DUE, without --apply: the plan is reported and NOTHING is applied.
write_allowance live 95
rc=0; run_check 0 'restart: DUE onto deepseek-volker' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 1 )) || { cat "$ROOT/stderr" >&2; fail "a due-but-not-applied check must exit 1, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it applied a restart without --apply'; }
grep -q 'DUE a restart; --apply was not given' "$ROOT/stderr" || fail 'it did not say a restart is due'

# 4. DUE, WITH --apply: the executor runs, and it carries the ROLE.
rc=0; run_check 0 'restart: DUE onto deepseek-volker' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 3 )) || { cat "$ROOT/stderr" >&2; fail "an applied restart must exit 3, got $rc"; }
grep -qF 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail '--apply did not reach the executor'; }
grep -qF 'assay' "$CALLS" || fail 'the executor was not given the role'

# 5. DUE but refused (no eligible route): exit 4 passes through, nothing applied.
rc=0; run_check 4 'restart: REFUSED' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "a refused destination must pass exit 4 through, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || fail 'it relaunched after a refusal'

# 6. a failing executor is an ERROR, not a silent success.
rc=0; FAKE_RELAUNCH_RC=9 run_check 0 'restart: DUE' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "a failed relaunch must be an error, got $rc"; }

# 7. arguments are refused by name before any program runs.
rc=0; bash "$TARGET" 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing role must refuse with exit 2, got $rc"
grep -q 'usage:' "$ROOT/stderr" || fail 'the usage line was not printed'
rc=0; bash "$TARGET" assay 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing allowance must refuse with exit 2, got $rc"
grep -qF -- '--allowance-json file is required' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the missing allowance was not named'; }
rc=0; bash "$TARGET" assay --allowance-json "$ROOT/nope.json" 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "an unreadable allowance must refuse with exit 2, got $rc"

echo 'PASS ctl restart check: a not-due or unknown allowance never reaches the executor; --apply is required to restart; a refused destination passes exit 4 through; a failed relaunch is an error; arguments are refused before any program runs'
