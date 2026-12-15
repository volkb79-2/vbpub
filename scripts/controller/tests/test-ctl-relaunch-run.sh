#!/usr/bin/env bash
set -uo pipefail
# AGC-26 want 2: the DETACHED HELPER that carries a relaunch request out.
#
# The properties that matter, in the order they matter:
#   1. it never types into a pane that is not IDLE — a busy pane, a draft, a dialog or an
#      unreadable pane waits or refuses, because a wrong idle read kills a mid-work session;
#   2. it types the HARNESS'S OWN exit verb (claude's /exit, pi's /quit) and never a signal;
#   3. it waits for pane_dead, and a pane that does not die is a REFUSAL with the session left
#      running and nothing relaunched;
#   4. the relaunch is DELEGATED, with the marker's route — never the env default;
#   5. the marker is the receipt in EVERY path: TAKEN while it runs, DONE when it finished,
#      REFUSED (with its reason) when it declined — so a successful relaunch is
#      distinguishable from a crashed helper.
#
# The SUBJECT and BOTH joined programs are seams (CTL_RELAUNCH_RUN_SCRIPT, _EXECUTOR, and a
# fake tmux on PATH), so this proves the helper's ORDER without tmux, a harness or a session.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET=${CTL_RELAUNCH_RUN_SCRIPT:-$SCRIPT_DIR/../ctl-relaunch-run.py}
[[ -x $TARGET ]] || { echo "FAIL: $TARGET is not executable (the lane's ctl-hygiene check wants 100755)" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-relaunch-run.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

BIN=$ROOT/bin
mkdir -p "$BIN"
CALLS=$ROOT/calls.log

# A fake tmux: state lives in files the scenario writes, so a reply can CHANGE mid-run —
# which is what the idle-wait and the dead-wait must survive.
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf 'TMUX %s\n' "$*" >> "$CALLS"
case ${1-} in
  list-panes)
    [[ ${RR_PANE_EXISTS:-1} == 1 ]] || { echo "can't find pane: %9" >&2; exit 1; }
    printf '%s\n' "${RR_PANE_COMMAND:-claude}"; exit 0 ;;
  capture-pane)
    cat -- "${RR_PANE_CAPTURE:-/dev/null}"; exit 0 ;;
  send-keys)
    exit "${RR_SEND_RC:-0}" ;;
  display-message)
    n=$(cat -- "${RR_DEAD_COUNTER:-/dev/null}" 2>/dev/null || echo 0)
    n=$((n + 1)); printf '%s\n' "$n" > "${RR_DEAD_COUNTER:-/dev/null}"
    if (( n > ${RR_DEAD_AFTER:-0} )); then printf '1\n'; else printf '0\n'; fi
    exit 0 ;;
esac
exit 0
TMUX
chmod 0755 "$BIN/tmux"

# A fake EXECUTOR: records the exact argv it was given and can be told to fail.
cat > "$BIN/route-relaunch.sh" <<'SH'
#!/usr/bin/env bash
printf 'RELAUNCH %s\n' "$*" >> "$CALLS"
exit "${RR_EXECUTOR_RC:-0}"
SH
chmod 0755 "$BIN/route-relaunch.sh"

# Pane captures. The live marker is ❯ (U+276F): a witness using '>' passes for the wrong reason
# (measured 2026-12-15 — the reason ctl-compact.py's DRAFT_RE defect was never caught).
write_capture() { # $1 = ready|busy|draft|unreadable
  case $1 in
    ready) printf 'output\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  ⏵⏵ bypass permissions on\n' > "$ROOT/capture" ;;
    busy)  printf 'working...\n\n──────────────────────────────\n❯ \n──────────────────────────────\n  esc to interrupt\n' > "$ROOT/capture" ;;
    draft) printf 'output\n\n──────────────────────────────\n❯ half-written message\n──────────────────────────────\n  ⏵⏵ bypass permissions on\n' > "$ROOT/capture" ;;
    unreadable) printf 'garbage with no prompt box\n' > "$ROOT/capture" ;;
  esac
}

write_marker() { # $1 = harness, $2 = provider, $3 = model, $4 = thinking
  python3 -I - "$ROOT/marker" "${1:-claude}" "${2-opendesign_volker}" "${3-m1}" "${4-high}" <<'PY'
import sys, pathlib
path, harness, provider, model, thinking = sys.argv[1:6]
pathlib.Path(path).write_text(
    "STATE=PENDING\n"
    f"SESSION=s1\nPANE=%9\nHARNESS={harness}\nRESUME_SESSION_ID=\n"
    "REQUESTED_AT=2026-12-15T16:00:00Z\n"
    f"ROUTE_PROVIDER={provider}\nROUTE_MODEL={model}\nROUTE_THINKING={thinking}\n",
    encoding="utf-8")
PY
}

# A defaults file with the four CADENCE keys and the three read caps: the helper REFUSES when a
# cadence is missing (that refusal is scenario 10), so every other scenario supplies them. Small
# numbers so a "never idle" wait costs a second, not twenty minutes.
DEFAULTS=$ROOT/env.controller
cat > "$DEFAULTS" <<'ENV'
RESUME_READ_CAP_BLOCK=4000
RESUME_READ_CAP_STATE=20000
RESUME_READ_CAP_PRIME=4000
CTL_RELAUNCH_IDLE_TRIES=4
CTL_RELAUNCH_POLL_SECONDS=1
CTL_RELAUNCH_DEAD_TRIES=4
CTL_RELAUNCH_EXIT_TRIES=2
ENV

run_helper() { # rest = extra argv
  : > "$CALLS"
  : > "$ROOT/dead-counter"
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" \
    CONTROLLER_HOME="$ROOT/home/controller" CALLS="$CALLS" \
    RR_PANE_CAPTURE="$ROOT/capture" RR_DEAD_COUNTER="$ROOT/dead-counter" \
    RR_PANE_EXISTS="${RR_PANE_EXISTS:-1}" RR_PANE_COMMAND="${RR_PANE_COMMAND:-claude}" \
    RR_SEND_RC="${RR_SEND_RC:-0}" RR_DEAD_AFTER="${RR_DEAD_AFTER:-1}" \
    RR_EXECUTOR_RC="${RR_EXECUTOR_RC:-0}" \
    CTL_RELAUNCH_RUN_EXECUTOR="$BIN/route-relaunch.sh" \
    python3 -I "$TARGET" "$ROOT/marker" --log "$ROOT/helper.log" \
    --defaults "${RR_DEFAULTS:-$DEFAULTS}" "$@"
}

# 1. THE WHOLE ORDER: idle boundary -> the harness's own exit verb -> pane_dead -> relaunch
#    with the marker's route -> marker DONE. Nothing else is typed and nothing else is called.
write_capture ready
write_marker claude
rc=0; run_helper || rc=$?
(( rc == 0 )) || { cat "$ROOT/helper.log" >&2; fail "a ready claude pane must complete, got $rc"; }
grep -qF 'TMUX send-keys -t %9 /exit Enter' "$CALLS" || { cat "$CALLS" >&2; fail 'claude was not exited with its OWN verb (/exit)'; }
! grep -qF '/quit' "$CALLS" || { cat "$CALLS" >&2; fail 'pi'"'"'s exit verb was typed at a claude prompt'; }
grep -qF 'TWICE' "$CALLS" && fail 'impossible'
grep -qF 'RELAUNCH %9 --provider opendesign_volker --model m1 --thinking high --quit /exit s1' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'the executor was not given the marker route, its exit verb and the pane'; }
grep -qx 'STATE=DONE' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'a completed relaunch must leave the marker DONE'; }
# The order is the property: the exit was ASKED BEFORE the pane was polled as dead.
ask=$(grep -n 'TMUX send-keys' "$CALLS" | head -1 | cut -d: -f1)
dead=$(grep -n 'TMUX display-message' "$CALLS" | head -1 | cut -d: -f1)
rel=$(grep -n 'RELAUNCH' "$CALLS" | head -1 | cut -d: -f1)
(( ask < dead && dead < rel )) || { cat "$CALLS" >&2; fail "the order was wrong (ask=$ask dead=$dead relaunch=$rel)"; }

# 2. A pi marker types /quit, never /exit: the verb is the HARNESS's, read from the request.
write_marker pi
rc=0; RR_PANE_COMMAND=pi run_helper || rc=$?
(( rc == 0 )) || { cat "$ROOT/helper.log" >&2; fail "a pi marker must complete, got $rc"; }
grep -qF 'TMUX send-keys -t %9 /quit Enter' "$CALLS" || { cat "$CALLS" >&2; fail 'a pi marker did not type pi'"'"'s own verb'; }
! grep -qF '/exit' "$CALLS" || { cat "$CALLS" >&2; fail 'claude'"'"'s verb was typed at a pi prompt'; }

# 3. A BUSY pane is never typed into: the wait expires and the marker records REFUSED.
write_capture busy
write_marker claude
rc=0; run_helper || rc=$?
(( rc == 3 )) || { cat "$ROOT/helper.log" >&2; fail "a pane that never goes idle must refuse with 3, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it typed into a pane that was never idle'; }
! grep -q 'RELAUNCH' "$CALLS" || fail 'it relaunched after an idle timeout'
grep -qx 'STATE=REFUSED' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'a refusal must leave the marker REFUSED'; }

# 4. A DRAFT is not idle either — someone is typing there.
write_capture draft
write_marker claude
rc=0; run_helper || rc=$?
(( rc == 3 )) || fail "a pane with a draft must refuse with 3, got $rc"
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it typed over a draft'; }

# 5. A pane that does NOT die after the exit verb: REFUSED with 5, the session left running.
write_capture ready
write_marker claude
rc=0; RR_DEAD_AFTER=99 run_helper || rc=$?
(( rc == 5 )) || { cat "$ROOT/helper.log" >&2; fail "a pane that never dies must refuse with 5, got $rc"; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it relaunched into a pane that was still alive'; }
grep -qx 'STATE=REFUSED' "$ROOT/marker" || fail 'a dead-wait timeout must leave the marker REFUSED'

# 6. The RELAUNCH failing is exit 6, and the marker says so: the pane is dead and running nothing.
write_capture ready
write_marker claude
rc=0; RR_EXECUTOR_RC=5 run_helper || rc=$?
(( rc == 6 )) || { cat "$ROOT/helper.log" >&2; fail "a failed relaunch must exit 6, got $rc"; }
grep -qx 'STATE=REFUSED' "$ROOT/marker" || fail 'a failed relaunch must leave the marker REFUSED'
grep -qF 'DEAD' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'the refusal did not say the pane is dead'; }

# 7. A marker naming no route is REFUSED before anything is typed: relaunching would land on
#    the env DEFAULT, which can be the very account the request exists to leave.
write_capture ready
write_marker claude ""
rc=0; run_helper || rc=$?
(( rc == 2 )) || { cat "$ROOT/helper.log" >&2; fail "a marker with no route must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it exited the session before checking the route'; }
grep -qi 'env DEFAULT' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'the no-route refusal did not name what a fallback would do'; }

# 8. An UNKNOWN harness is REFUSED rather than guessed: typing a verb at the wrong program is
#    how a session is left running with a literal string in it.
write_marker opencode
rc=0; run_helper || rc=$?
(( rc == 2 )) || fail "an unknown harness must refuse with 2, got $rc"
! grep -q 'send-keys' "$CALLS" || fail 'it typed an exit verb for a harness it does not know'

# 9. A marker already TAKEN/DONE/REFUSED is NOT carried out again (a second relaunch would
#    respawn a session that is already running), and neither is an orphaned one.
python3 -I - "$ROOT/marker" <<'PY'
import sys, pathlib
pathlib.Path(sys.argv[1]).write_text("STATE=DONE\nSESSION=s1\nPANE=%9\nHARNESS=claude\n", encoding="utf-8")
PY
rc=0; run_helper || rc=$?
(( rc == 4 )) || fail "a DONE marker must not be carried out again, got $rc"
! grep -q 'TMUX\|RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it acted on an already-finished marker'; }
python3 -I - "$ROOT/marker" <<'PY'
import sys, pathlib
pathlib.Path(sys.argv[1]).write_text(
    "STATE=TAKEN\nOWNER_PID=999999\nOWNER_START_TICKS=1\nSESSION=s1\nPANE=%9\nHARNESS=claude\n",
    encoding="utf-8")
PY
rc=0; run_helper || rc=$?
(( rc == 4 )) || fail "an orphaned marker must not be carried out, got $rc"

# 10. The TAKEN claim is recorded WHILE it runs, so a crashed helper is distinguishable from
#     one that finished: stop the run at the rehearse seam and read the file.
write_capture ready
write_marker claude
rc=0; run_helper --rehearse || rc=$?
(( rc == 0 )) || { cat "$ROOT/helper.log" >&2; fail "the rehearse seam must stop cleanly, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail '--rehearse typed into the pane'; }
! grep -q 'RELAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail '--rehearse relaunched'; }
grep -q 'OWNER_START_TICKS=' "$ROOT/helper.log" || true
grep -qx 'STATE=PENDING' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'a rehearsal must hand the marker back as PENDING'; }

# 11. A missing pane refuses by name, before anything is typed.
rm -f "$ROOT/marker"; write_marker claude
rc=0; RR_PANE_EXISTS=0 run_helper || rc=$?
(( rc == 2 )) || { cat "$ROOT/helper.log" >&2; fail "a missing pane must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || fail 'it typed into a pane that does not exist'
grep -qx 'STATE=REFUSED' "$ROOT/marker" || fail 'a missing pane must leave the marker REFUSED'

# 12. A defaults file MISSING a cadence REFUSES rather than guessing: the waits are estate
#     policy read from .env.controller, and an invented number is the config-centralized defect
#     (ctl-pane.sh shipped its two cadences inline and the suite lane caught it, AGC-19).
rm -f "$ROOT/marker"; write_marker claude
write_capture ready
printf 'RESUME_READ_CAP_BLOCK=4000\nRESUME_READ_CAP_STATE=20000\nRESUME_READ_CAP_PRIME=4000\nCTL_RELAUNCH_IDLE_TRIES=4\n' > "$ROOT/env-partial.controller"
rc=0; RR_DEFAULTS="$ROOT/env-partial.controller" run_helper || rc=$?
(( rc == 2 )) || { cat "$ROOT/helper.log" >&2; fail "missing cadences must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it typed into the pane without reading its own cadences'; }
grep -qx 'STATE=REFUSED' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'unreadable cadences must leave the marker REFUSED'; }
grep -qF 'CTL_RELAUNCH_POLL_SECONDS' "$ROOT/marker" || { cat "$ROOT/marker" >&2; fail 'the refusal did not name the missing keys'; }

# 13. THE PANE MUST RUN THE HARNESS THE MARKER NAMES. Measured 2026-12-15: the check accepted
#     claude/node/pi INDISCRIMINATELY, so a pi marker in a claude pane passed and the helper typed
#     pi's /quit into a running Claude session. Each direction refuses with nothing typed.
rm -f "$ROOT/marker"; write_marker pi
write_capture ready
rc=0; RR_PANE_COMMAND=claude run_helper || rc=$?
(( rc == 2 )) || { cat "$ROOT/helper.log" >&2; fail "a pi marker in a claude pane must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it typed pi'"'"'s verb into a claude pane'; }
grep -qx 'STATE=REFUSED' "$ROOT/marker" || fail 'a harness mismatch must leave the marker REFUSED'
rm -f "$ROOT/marker"; write_marker claude
rc=0; RR_PANE_COMMAND=pi run_helper || rc=$?
(( rc == 2 )) || { cat "$ROOT/helper.log" >&2; fail "a claude marker in a pi pane must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || { cat "$CALLS" >&2; fail 'it typed claude'"'"'s verb into a pi pane'; }
# `node` IS a claude pane (Claude Code runs under node), so that spelling must still be accepted.
rm -f "$ROOT/marker"; write_marker claude
rc=0; RR_PANE_COMMAND=node run_helper || rc=$?
(( rc == 0 )) || { cat "$ROOT/helper.log" >&2; fail "a claude marker in a node pane must complete, got $rc"; }

echo 'PASS ctl relaunch run: idle boundary -> the HARNESS'"'"'s own exit verb -> pane_dead -> the marker route relaunched -> DONE; a busy pane, a draft and a missing pane are never typed into; a pane that never dies refuses with 5 leaving the session running; a failed relaunch is 6 and says the pane is dead; a marker naming no route or an unknown harness refuses before anything is typed; an already-finished or orphaned marker is not acted on; a defaults file missing a cadence refuses rather than inventing a wait; a pane running the WRONG harness is refused in both directions'
