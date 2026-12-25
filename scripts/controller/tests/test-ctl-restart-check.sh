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

# A fake RESOLVER: prints the launcher tuple for the route id it was given, or refuses.
cat > "$BIN/route-resolve.sh" <<'SH'
#!/usr/bin/env bash
printf 'RESOLVE %s\n' "$*" >> "$CALLS"
[[ ${1-} == "$FAKE_RESOLVE_ROUTE" ]] || { printf 'route-resolve: the registry refused %s\n' "${1-}" >&2; exit 2; }
printf '%s\n' "${FAKE_RESOLVE_JSON:-{\}}"
exit "${FAKE_RESOLVE_RC:-4}"
SH
chmod +x "$BIN/route-resolve.sh"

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
    CTL_RESTART_RESOLVER="$BIN/route-resolve.sh" \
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

# 4. DUE, WITH --apply, and the resolver REFUSES: the applied path fails closed with 4 and
#    reaches NO executor. The decided route is a REGISTRY id and the executor takes the
#    launcher tuple; when that translation is unavailable, relaunching would land on the
#    env DEFAULT -- which can be the exhausted account the decision exists to escape
#    (measured 2026-12-15: a due-onto-routeB decision produced `RELAUNCH %9 assay`).
rc=0; FAKE_RESOLVE_ROUTE=NOMATCH FAKE_RESOLVE_RC=4 run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "a refusal from the resolver must fail closed with 4, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it relaunched onto an unmapped route (the AGC-31 defect)'; }
grep -qF "route 'routeB'" "$ROOT/stderr" || fail 'the refusal did not name the route it could not map'

# 4b. DUE, WITH --apply, and the resolver ANSWERS: the tuple it returned is what the
#     executor is given, including the harness's OWN exit verb -- never the env default and
#     never pi's /quit for a harness that uses /exit.
DUE_TUPLE='{"route":"routeB","provider":"opendesign_volker","model":"deepseek-v4.1-flash-eco-1214","effort":"high","thinking":"high","account":"volker","agent_dir":null,"harness":"pi","quit_verb":"/exit"}'
rc=0; FAKE_RESOLVE_ROUTE=routeB FAKE_RESOLVE_RC=0 FAKE_RESOLVE_JSON="$DUE_TUPLE" \
  CTL_RESTART_PANE='%9' run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 3 )) || { cat "$ROOT/stderr" >&2; fail "an applied restart must exit 3, got $rc"; }
grep -qF -- 'RESOLVE routeB' "$CALLS" || { cat "$CALLS" >&2; fail 'the decided route id was not resolved'; }
grep -qF -- 'RELAUNCH %9 --provider opendesign_volker --model deepseek-v4.1-flash-eco-1214 --thinking high --quit /exit assay' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'the executor was not given the RESUMED tuple, its exit verb and the pane'; }
# AGC-32: an API-key tuple carries NO agent dir, so the flag must not be sent at all — an
# absent selector is a fact, and a launcher given one on a key route refuses the launch.
! grep -qF -- '--agent-dir' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'an API-key route sent --agent-dir, which the launcher refuses'; }

# 4b2. A SUBSCRIPTION tuple carries the agent dir, and the executor must be handed it: the dir,
#      not the provider, is what names that account.
SUB_TUPLE='{"route":"impl-github2-luna","provider":"openai-codex","model":"gpt-6-luna","effort":"xhigh","thinking":"xhigh","account":"github2","agent_dir":"/home/x/.pi-codex-github2","harness":"pi","quit_verb":"/quit"}'
rc=0; FAKE_RESOLVE_ROUTE=impl-github2-luna FAKE_RESOLVE_RC=0 FAKE_RESOLVE_JSON="$SUB_TUPLE" \
  CTL_RESTART_PANE='%9' run_check 0 '{"outcome":"restart","route":"impl-github2-luna"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 3 )) || { cat "$ROOT/stderr" >&2; fail "an applied SUBSCRIPTION restart must exit 3, got $rc"; }
grep -qF -- 'RELAUNCH %9 --provider openai-codex --model gpt-6-luna --thinking xhigh --agent-dir /home/x/.pi-codex-github2 --quit /quit assay' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'a SUBSCRIPTION restart did not hand the AGENT DIRECTORY to the executor (it would relaunch onto another account)'; }

# 4c. An applied restart with NO pane refuses by name instead of planning a relaunch it
#     cannot perform.
rc=0; FAKE_RESOLVE_ROUTE=routeB FAKE_RESOLVE_RC=0 FAKE_RESOLVE_JSON="$DUE_TUPLE" \
  run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an applied restart without a pane must refuse with 2, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it relaunched with no pane'; }
grep -qi 'needs the pane' "$ROOT/stderr" || { cat "$ROOT/stderr" >&2; fail 'the missing pane was not named'; }

# 4d. A resolver payload this join cannot read is a refusal, not a launch on a guess.
rc=0; FAKE_RESOLVE_ROUTE=routeB FAKE_RESOLVE_RC=0 FAKE_RESOLVE_JSON='not json' \
  CTL_RESTART_PANE='%9' run_check 0 '{"outcome":"restart","route":"routeB"}' --allowance-json "$ROOT/allowance.json" --apply assay || rc=$?
(( rc == 4 )) || { cat "$ROOT/stderr" >&2; fail "an unreadable resolver payload must refuse with 4, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || fail 'it relaunched on an unreadable payload'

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

echo 'PASS ctl restart check: a not-due or unknown allowance never reaches the executor; EVERY candidate reaches restart-due; the plan names the decided route; a nameless route refuses; --apply fails CLOSED on an unmapped route (AGC-31); --apply hands a SUBSCRIPTION route its AGENT DIRECTORY and an API-key route none (AGC-32); a refused destination passes exit 4 through; a malformed decision is an error; arguments are refused before any program runs'
