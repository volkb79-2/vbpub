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
# The SUBJECT is a seam, defaulting to the real script. Without it a mutation run
# (tests/mutate-sources.py stages a variant and points the test at it) would judge
# the REAL file: the mutant would "survive" while the test passed for the wrong
# reason. Measured 2026-12-15: a trailing-newline mutation of the candidate loop
# still PASSED, because this path was hard-coded and the mutant was never read.
TARGET=${CTL_RESTART_CHECK_SCRIPT:-$SCRIPT_DIR/../ctl-restart-check.sh}
[[ -x $TARGET ]] || { echo "FAIL: $TARGET is not executable (the lane's ctl-hygiene check wants 100755)" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-restart-check.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

CALLS=$ROOT/calls.log
BIN=$ROOT/bin
mkdir -p "$BIN"

# A fake agctl whose answer is chosen per scenario by $FAKE_DUE_RC, and which records its argv.
# It answers the JSON payload the REAL `restart-due --json` prints -- the join reads the ROUTE
# from a parsed field, so a prose fake would prove nothing about the fix below.
cat > "$BIN/agctl" <<'SH'
#!/usr/bin/env bash
printf 'AGCTL %s\n' "$*" >> "$CALLS"
if [[ ${1-} == restart-due ]]; then
  printf '%s\n' "${FAKE_DUE_JSON:-{\"outcome\":\"not-yet\",\"route\":\"\"\}}"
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

run_check() { # $1 = due rc, $2 = due JSON, rest = launcher args
  local rc=$1 verdict=$2; shift 2
  : > "$CALLS"
  FAKE_DUE_RC=$rc FAKE_DUE_JSON=$verdict CALLS=$CALLS \
    CTL_RESTART_AGCTL="$BIN/agctl" CTL_RESTART_RELAUNCH="$BIN/route-relaunch.sh" \
    CTL_RESTART_AT_OR_ABOVE=90 CTL_RESTART_CLEAR_AT_OR_BELOW=70 CTL_RESTART_MAX_AGE_SECONDS=600 \
    CTL_RESTART_CANDIDATES="${FAKE_CANDIDATES:-deepseek-volker,eligible}" \
    bash "$TARGET" "$@" 2>"$ROOT/stderr"
}

# 1. not due -> nothing reaches the executor.
write_allowance live 30
rc=0; run_check 1 '{"outcome":"not-yet","route":""}' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 0 )) || { cat "$ROOT/stderr" >&2; fail "a not-due check must exit 0, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'a not-due check reached the executor'; }
grep -q 'not due a restart' "$ROOT/stderr" || fail 'it did not say the account was not due'

# 2. an UNKNOWN allowance never fires, even though the fake would say due.
#    (restart-due is the authority; this pins that the join does not act on its own reading.)
write_allowance unknown ''
rc=0; run_check 1 '{"outcome":"not-yet","route":""}' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 0 )) || fail "an unknown allowance must be a no-op, got $rc"
! grep -q 'RELAUNCH' "$CALLS" || fail 'an unknown allowance reached the executor'
# The class must be PASSED THROUGH, not defaulted: an empty class would make restart-due refuse
# or default, either of which is this script inventing a measurement.
grep -q -- '--klass unknown' "$CALLS" || { cat "$CALLS" >&2; fail 'the class was not passed through to restart-due'; }

# 2b. EVERY candidate reaches restart-due. Measured 2026-12-15: `while read` without a trailing
#     newline DROPS the last line, so the only eligible route vanished from the argv and
#     restart-due judged a list one shorter than the caller gave it. The candidate list is what
#     a due decision is made ON, so the last entry is checked by name.
write_allowance live 95
rc=0; FAKE_CANDIDATES='routeA,no,exhausted routeB,eligible' \
  run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" assay || rc=$?
grep -qF -- '--candidate routeA,no,exhausted' "$CALLS" || { cat "$CALLS" >&2; fail 'the first candidate was not passed'; }
grep -qF -- '--candidate routeB,eligible' "$CALLS" || { cat "$CALLS" >&2; fail 'the LAST candidate was dropped (a trailing-newline read bug)'; }

# 3. DUE, without --apply: the plan NAMES the route decided, and NOTHING is applied.
rc=0; run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" assay || rc=$?
(( rc == 1 )) || { cat "$ROOT/stderr" >&2; fail "a due-but-not-applied check must exit 1, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it applied a restart without --apply'; }
grep -qF "onto 'routeB'" "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the plan did not name the route the decision chose'; }

# 3b. A due decision that names NO route must REFUSE rather than fall back to the configured
#     default -- an absent destination is exactly where a default would relaunch onto the
#     exhausted account the decision exists to escape.
rc=0; run_check 0 '{"outcome":"restart","route":""}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "a due decision with no route must refuse, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || fail 'it relaunched although the decision named no route'
grep -qi 'names no route' "$ROOT/stderr" || fail 'the nameless route was not called out'

# 4. DUE, WITH --apply: FAILS CLOSED (AGC-31). The decided route is a REGISTRY id and the
#    executor takes the launcher tuple; until a resolver joins them, applying would relaunch
#    onto the env DEFAULT. Measured 2026-12-15: it did exactly that (RELAUNCH %9 assay, no
#    route argument). So the applied path refuses with 4 and reaches NO executor.
rc=0; run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "an applied restart must fail closed with 4, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it relaunched onto an unmapped route (the AGC-31 defect)'; }
grep -qF "route 'routeB'" "$ROOT/stderr" || fail 'the refusal did not name the route it could not map'

# 5. DUE but refused (no eligible route): exit 4 passes through, nothing applied.
rc=0; run_check 4 '{"outcome":"refuse","route":""}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "a refused destination must pass exit 4 through, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || fail 'it relaunched after a refusal'

# 6. a malformed payload (not JSON) is an ERROR, never a guessed route.
rc=0; run_check 0 'not json at all' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an unparseable decision must be an error, got $rc"; }

# 7. arguments are refused by name before any program runs.
rc=0; bash "$TARGET" 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing role must refuse with exit 2, got $rc"
grep -q 'usage:' "$ROOT/stderr" || fail 'the usage line was not printed'
rc=0; bash "$TARGET" assay 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing allowance must refuse with exit 2, got $rc"
grep -qF -- '--allowance-json file is required' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the missing allowance was not named'; }
rc=0; bash "$TARGET" assay --allowance-json "$ROOT/nope.json" 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "an unreadable allowance must refuse with exit 2, got $rc"

echo 'PASS ctl restart check: a not-due or unknown allowance never reaches the executor; EVERY candidate reaches restart-due; the plan names the decided route; a nameless route refuses; --apply fails CLOSED on an unmapped route (AGC-31); a refused destination passes exit 4 through; a malformed decision is an error; arguments are refused before any program runs'
