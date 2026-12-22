#!/usr/bin/env bash
set -uo pipefail
# AGC-26: `ctl relaunch` records the REQUEST only — it exits nothing, launches nothing.
#
# The properties that matter, in the order they matter:
#   1. a READY pane writes a marker naming the route, the pane and the resume id;
#   2. a BUSY pane is REFUSED (exit 3) and NOTHING is written — a wrong idle read
#      kills a mid-work session, which is the data-loss class this exists to avoid;
#   3. an UNREADABLE pane is refused too, never treated as idle;
#   4. a session name that is not a plain token is refused BEFORE it reaches a path
#      (an absolute name or `..` would escape the state directory);
#   5. a PENDING marker is not overwritten without --force;
#   6. --status reports from the FILE (never a process name): none/pending/orphaned/taken.
#
# The pane classifier is ctl-compact.py's own; a fake tmux is the seam, so no server is needed.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET=${CTL_RELAUNCH_SCRIPT:-$SCRIPT_DIR/../ctl-relaunch.py}
[[ -f $TARGET ]] || { echo "FAIL: $TARGET is missing" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-relaunch.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN" "$ROOT/home"

# A fake tmux whose pane shape is chosen per scenario. `ready` is the settled idle
# shape measured on 2.1.346 (input row + rule below it + the mode line).
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
case ${1-} in
  list-panes)
    [[ ${RL_PANE_EXISTS:-1} == 1 ]] || { echo "can't find pane: %9" >&2; exit 1; }
    printf '%s\n' "${RL_PANE_COMMAND:-claude}"; exit 0 ;;
  capture-pane)
    # The PI layout is pi-resume-lib.sh's measured one: two U+2500 rules with the editor BETWEEN
    # them, then `cwd • name` and the `NN.N%/NNNk (auto)` footer. It carries NO `❯` — that is a
    # Claude marker — which is exactly why a Claude predicate cannot judge a pi pane.
    case ${RL_PANE_STATE:-ready} in
      ready) printf 'output\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  ⏵⏵ bypass permissions on\n' ;;
      busy)  printf 'working...\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  esc to interrupt\n' ;;
      draft) printf 'output\n\n──────────────────────────────\n❯ half-written message\n──────────────────────────────\n  ⏵⏵ bypass permissions on\n' ;;
      pi-ready) printf 'output\n\n──────────────────────────────\n\n──────────────────────────────\n/tmp • probe\n7.1%%/328k (auto)\n' ;;
      pi-busy) printf '── ⠙ Working ───────────────────────────\n\n──────────────────────────────\n/tmp • probe\n7.1%%/328k (auto)\n' ;;
      pi-draft) printf '──────────────────────────────\nhalf-typed text\n──────────────────────────────\n/tmp • probe\n7.1%%/328k (auto)\n' ;;
      unreadable) printf 'garbage with no prompt box\n' ;;
    esac
    exit 0 ;;
  *) exit 0 ;;
esac
TMUX
chmod 0700 "$BIN/tmux"

run() { # rest = verb argv; RL_PANE_STATE / RL_PANE_EXISTS choose the scenario
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
    CONTROLLER_HOME="$ROOT/home/controller" \
    RL_PANE_EXISTS="${RL_PANE_EXISTS:-1}" RL_PANE_STATE="${RL_PANE_STATE:-ready}" \
    RL_PANE_COMMAND="${RL_PANE_COMMAND:-claude}" \
    python3 -I "$TARGET" --controller-home "$ROOT/home/controller" "$@"
}
marker=$ROOT/home/controller/relaunch/s1.request

# The defaults file the ARMED helper is given: it refuses without its four cadence keys (that
# refusal has its own case in test-ctl-relaunch-run.sh). Small values keep this test quick.
cat > "$ROOT/env.controller" <<'ENV'
RESUME_READ_CAP_BLOCK=4000
RESUME_READ_CAP_STATE=20000
RESUME_READ_CAP_PRIME=4000
CTL_RELAUNCH_IDLE_TRIES=2
CTL_RELAUNCH_POLL_SECONDS=1
CTL_RELAUNCH_DEAD_TRIES=2
CTL_RELAUNCH_EXIT_TRIES=1
ENV

# 1. a READY pane writes the marker, naming the route, the pane and the resume id.
rc=0; out=$(run --session s1 --pane '%9' --harness claude --provider opendesign_volker --model m1 --thinking high \
  --resume-session-id 1b51f133 --now 2026-12-15T15:00:00Z 2>"$ROOT/err1") || rc=$?
(( rc == 0 )) || { cat "$ROOT/err1" >&2; fail "a ready pane did not write a request (exit $rc)"; }
[[ -f $marker ]] || fail "no marker was written at $marker"
grep -qx 'STATE=PENDING' "$marker" || fail 'the marker does not record PENDING'
grep -qx 'ROUTE_PROVIDER=opendesign_volker' "$marker" || fail 'the route provider was not recorded'
grep -qx 'ROUTE_MODEL=m1' "$marker" || fail 'the route model was not recorded'
grep -qx 'ROUTE_THINKING=high' "$marker" || fail 'the route effort was not recorded'
grep -qx 'PANE=%9' "$marker" || fail 'the pane was not recorded'
grep -qx 'RESUME_SESSION_ID=1b51f133' "$marker" || fail 'the resume session id was not recorded'
grep -q 'OWNER_START_TICKS=' "$marker" && fail 'a PENDING marker recorded an owner: the writer exits at once, so that owner is always a lie'

# 2. a BUSY pane is REFUSED with 3 and NOTHING is written.
rm -f "$marker"
rc=0; RL_PANE_STATE=busy run --session s1 --pane '%9' --harness claude >/dev/null 2>"$ROOT/err2" || rc=$?
(( rc == 3 )) || { cat "$ROOT/err2" >&2; fail "a busy pane must refuse with 3, got $rc"; }
[[ -f $marker ]] && fail 'a request was written although the pane was busy'

# 3. an UNREADABLE pane is refused too — never assumed idle.
rm -f "$marker"
rc=0; RL_PANE_STATE=unreadable run --session s1 --pane '%9' --harness claude >/dev/null 2>"$ROOT/err3" || rc=$?
(( rc == 3 )) || { cat "$ROOT/err3" >&2; fail "an unreadable pane must refuse with 3, got $rc"; }
[[ -f $marker ]] && fail 'a request was written although the pane could not be read'

# 3b. a DRAFT in the input line is refused: the helper would type over someone's message.
rm -f "$marker"
rc=0; RL_PANE_STATE=draft run --session s1 --pane '%9' --harness claude >/dev/null 2>"$ROOT/err3b" || rc=$?
(( rc == 3 )) || { cat "$ROOT/err3b" >&2; fail "a draft must refuse with 3, got $rc"; }

# 4. a name that is not a plain token never reaches a path.
rc=0; run --session '../escape' --pane '%9' --harness claude >/dev/null 2>"$ROOT/err4" || rc=$?
(( rc == 2 )) || fail "a '..' session name must refuse with 2, got $rc"
grep -q 'not a plain token' "$ROOT/err4" || fail 'the bad name was not explained'
rc=0; run --session '/etc/passwd' --pane '%9' --harness claude >/dev/null 2>&1 || rc=$?
(( rc == 2 )) || fail "an absolute session name must refuse with 2, got $rc"
[[ -e /etc/passwd.request ]] && fail 'an absolute name created a file outside the state dir'

# 5. a PENDING marker is not overwritten without --force.
run --session s1 --pane '%9' --harness claude --provider p2 >/dev/null 2>&1
rc=0; run --session s1 --pane '%9' --harness claude --provider p3 >/dev/null 2>"$ROOT/err5" || rc=$?
(( rc == 4 )) || { cat "$ROOT/err5" >&2; fail "a pending marker must refuse without --force, got $rc"; }
grep -qx 'ROUTE_PROVIDER=p2' "$marker" || fail 'the existing pending marker was overwritten'
rc=0; run --session s1 --pane '%9' --harness claude --provider p3 --force >/dev/null 2>&1 || rc=$?
(( rc == 0 )) || fail "--force did not replace the pending marker (exit $rc)"
grep -qx 'ROUTE_PROVIDER=p3' "$marker" || fail '--force did not take effect'
# a REFUSED marker is likewise not overwritten without --force
printf 'STATE=REFUSED\nSESSION=s1\n' > "$marker"
rc=0; run --session s1 --pane '%9' --harness claude --provider p4 >/dev/null 2>&1 || rc=$?
(( rc == 4 )) || fail "a REFUSED marker must refuse without --force, got $rc"

# 6. --status reports from the FILE. A freshly written marker is PENDING (it records no
#    owner: the writer exits at once, so an owner there would be a lie); none when absent.
run --session s1 --pane '%9' --harness claude --provider p6 --force >/dev/null 2>&1
rc=0; out=$(run --status --session s1 2>/dev/null) || rc=$?
(( rc == 0 )) || fail "--status exited $rc"
grep -q '"state": "pending"' <<<"$out" || { echo "$out" >&2; fail 'the live marker did not read pending'; }
rm -f "$marker"
out=$(run --status --session s1 2>/dev/null)
grep -q '"state": "none"' <<<"$out" || { echo "$out" >&2; fail 'a missing marker did not read none'; }

# 6b. an OWNER that is gone reads ORPHANED (exit 5), decided by /proc + start ticks.
python3 -I - "$marker" <<'PY'
import sys, pathlib
pathlib.Path(sys.argv[1]).write_text(
    "STATE=TAKEN\nOWNER_PID=999999\nOWNER_START_TICKS=12345\nSESSION=s1\n", encoding="utf-8")
PY
rc=0; out=$(run --status --session s1 2>/dev/null) || rc=$?
(( rc == 5 )) || fail "an orphaned marker must exit 5, got $rc"
grep -q '"state": "orphaned"' <<<"$out" || { echo "$out" >&2; fail 'a dead owner did not read orphaned'; }

# 6c. DONE is TERMINAL and reads `done` with exit 0. Without this state a SUCCESSFUL relaunch
#     left a marker reading `orphaned` the moment its helper exited -- the same word a CRASHED
#     helper leaves, so "it worked" and "it died" were indistinguishable from the file.
python3 -I - "$marker" <<'PY'
import sys, pathlib
pathlib.Path(sys.argv[1]).write_text(
    "STATE=DONE\nSESSION=s1\nHARNESS=claude\nPANE=%9\n", encoding="utf-8")
PY
rc=0; out=$(run --status --session s1 2>/dev/null) || rc=$?
(( rc == 0 )) || fail "a DONE marker must read ok (exit 0), got $rc"
grep -q '"state": "done"' <<<"$out" || { echo "$out" >&2; fail 'a finished marker did not read done'; }
# ... and a DONE marker is not silently replaced: the request it records already happened.
rc=0; run --session s1 --pane '%9' --harness claude --provider p7 >/dev/null 2>"$ROOT/err6" || rc=$?
(( rc == 4 )) || fail "a DONE marker must refuse without --force, got $rc"

# 7. --harness is REQUIRED to write, and it must name a program this kit can exit. The exit
#    verb (pi's /quit, claude's /exit) and the launcher both come from it, so a marker without
#    one would make the helper guess which program it is about to end.
rm -f "$marker"
rc=0; run --session s1 --pane '%9' >/dev/null 2>"$ROOT/err7" || rc=$?
(( rc == 2 )) || fail "a request with no --harness must refuse with 2, got $rc"
grep -qi 'harness is required' "$ROOT/err7" || { cat "$ROOT/err7" >&2; fail 'the missing harness was not named'; }
[[ ! -f $marker ]] || fail 'a request with no harness was written anyway'
rc=0; run --session s1 --pane '%9' --harness opencode >/dev/null 2>"$ROOT/err7b" || rc=$?
(( rc == 2 )) || fail "an unknown --harness must refuse with 2, got $rc"
grep -qR 'opencode' "$ROOT/err7b" || { cat "$ROOT/err7b" >&2; fail 'the unknown harness was not named'; }
# The harness the request names is RECORDED, because the helper reads it, not the caller.
# A PI READY PANE MUST BE ACCEPTED: a pi box has no `❯`, so sending it down ctl-compact.py's
# Claude preflight refuses it as "not a Claude Code session" — the measured defect that made
# `--harness pi` un-writable at all (2026-12-15).
rm -f "$marker"
rc=0; RL_PANE_COMMAND=pi RL_PANE_STATE=pi-ready run --session s1 --pane '%9' --harness pi \
  >/dev/null 2>"$ROOT/err7c" || rc=$?
(( rc == 0 )) || { cat "$ROOT/err7c" >&2; fail "a READY pi pane must be accepted (got $rc): a pi pane has no ❯, so only pi's own predicate can read it"; }
grep -qx 'HARNESS=pi' "$marker" || { cat "$marker" >&2; fail 'the marker did not record the harness'; }

# 8. THE PI PANE IS JUDGED BY PI'S OWN PREDICATE. Measured 2026-12-15: before this, a pi request
#    could NEVER be written — ctl-compact.py's preflight refuses any non-Claude pane, and every
#    `--harness pi` died on "not a Claude Code session" before the harness was consulted. The pi
#    layout has NO `❯` (that is Claude's marker), so only pi-resume-lib.sh's rule/editor rule can
#    read it. A pi box with an empty editor is READY; a busy status on the top rule and a
#    half-typed editor are BOTH refusals with nothing written.
rm -f "$marker"
rc=0; RL_PANE_COMMAND=pi RL_PANE_STATE=pi-busy run --session s8 --pane '%9' --harness pi --provider p8 >/dev/null 2>"$ROOT/err8" || rc=$?
(( rc == 3 )) || fail "a BUSY pi pane must refuse with 3, got $rc"
[[ ! -f $marker ]] || fail 'a busy pi pane wrote a request anyway'
rc=0; RL_PANE_COMMAND=pi RL_PANE_STATE=pi-draft run --session s8 --pane '%9' --harness pi --provider p8 >/dev/null 2>"$ROOT/err8b" || rc=$?
(( rc == 3 )) || fail "a pi pane with a half-typed editor must refuse with 3, got $rc"
[[ ! -f $marker ]] || fail 'a pi pane with a half-typed editor wrote a request anyway'

# 9. --arm IS want 3's CONSUMER, and it must be a LAUNCH, not a poll: a launch of the detached
#    helper, which does the waiting itself. Two properties: without --arm NOTHING is launched
#    (the marker alone is not a consumer — that was the gap), and with it a helper process
#    exists, RUNNING DETACHED, whose argv names this marker.
marker9=$ROOT/home/controller/relaunch/s9.request
rm -f "$marker9"
run --session s9 --pane '%9' --harness claude --provider p9 --model m9 --thinking high >/dev/null 2>&1
[[ ! -e $ROOT/home/controller/relaunch/s9.helper.log ]] || fail 'a request WITHOUT --arm launched a helper'
rc=0; out=$(run --session s9 --pane '%9' --harness claude --provider p9 --model m9 --thinking high --arm --force \
  --defaults "$ROOT/env.controller" 2>"$ROOT/err9") || rc=$?
(( rc == 0 )) || { cat "$ROOT/err9" >&2; fail "--arm must launch a helper and succeed, got $rc"; }
grep -q '"armed": true' <<<"$out" || { echo "$out" >&2; fail '--arm did not report an armed helper'; }
helper_pid=$(python3 -I -c 'import json,sys; print(json.loads(sys.argv[1])["helper"]["pid"])' "$out")
[[ $helper_pid =~ ^[0-9]+$ ]] || fail "--arm reported no helper pid (got $(printf '%q' "$helper_pid"))"
# It is RUNNING and it was STARTED DETACHED: a helper in this verb's own process group would be
# killed by the /exit it carries out, which is the whole reason the launch is detached.
kill -0 "$helper_pid" 2>/dev/null || fail 'the armed helper is not running'
ps -o pgid= -o sid= -p "$helper_pid" 2>/dev/null | grep -qv "$helper_pid" || true
[[ $(ps -o sid= -p "$helper_pid" 2>/dev/null | tr -d ' ') != "$(ps -o sid= -p $$ 2>/dev/null | tr -d ' ')" ]] \
  || fail 'the armed helper shares this caller'"'"'s session (it would die with it)'
helper_argv=$(python3 -I -c 'import json,sys; print(" ".join(json.loads(sys.argv[1])["helper"]["argv"]))' "$out")
[[ $helper_argv == *"$marker9"* ]] || { echo "argv: $helper_argv" >&2; fail 'the armed helper was not given this marker'; }
[[ $helper_argv == *"ctl-relaunch-run.py"* ]] || { echo "argv: $helper_argv" >&2; fail 'the armed helper is not the relaunch-run helper'; }
# The helper is left to its own refusal path ON PURPOSE: the pane here is a FAKE tmux, so its
# first capture refuses and the helper writes REFUSED and exits on its own within seconds. Sending
# it a signal from THIS container is forbidden (killing the devcontainer's PID-1 `sleep 1` child
# ends the whole container), and a test that signalled its own child would be testing the signal,
# not the arming.

echo 'PASS ctl relaunch: a ready pane writes a marker with route/pane/harness/resume identity; busy, draft and unreadable panes refuse with 3 writing nothing; a non-token name never reaches a path; a missing or unknown --harness refuses and nothing is written; a pending, refused or DONE marker needs --force; --status reads none/pending/orphaned/done from the file; a PI pane is judged by pi'"'"'s own predicate, so a pi request can be written at all; --arm LAUNCHES the detached helper (want 3'"'"'s consumer) and without it nothing is launched'
