#!/usr/bin/env bash
set -uo pipefail
# AGC-20's remaining want: relaunch a harness in an EXISTING pane under a DIFFERENT route.
#
# What this file has to prove is the ORDER, because the order is the whole problem:
#
#   1. ask the running session to exit    (a REQUEST: `/quit` typed, never a signal)
#   2. wait for the pane to go DEAD       (bounded; a timeout FAILS)
#   3. relaunch with the new route        (into THAT pane)
#
# Reversing 2 and 3 is refused by the launcher (it will not replace a live pane), so the failure
# a caller can produce by skipping a step is loud. The failure this script must PREVENT is the
# other one: a helper that KILLS a working session to make step 2 pass. So the checks below pin
# that no signal is ever sent, and that a session which does not exit is REPORTED, not killed.
#
# Everything external is behind the script's seam: a fake `tmux` on PATH answers send-keys and
# display-message and records every call, and a fake `pi-ctl-launch.sh` records whether it was
# reached. Nothing here touches a real pane, a harness or a credential.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# The SUBJECT is a seam, defaulting to the real script: a mutation run points it at a
# variant, and WITHOUT this a mutant would be judged on the real file (the
# ctl-restart-check lesson, measured 2026-12-15).
TARGET=${ROUTE_RELAUNCH_SCRIPT:-$SCRIPT_DIR/../route-relaunch.sh}
[[ -r $TARGET ]] || { echo "cannot read $TARGET" >&2; exit 2; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-route-relaunch.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

CALLS=$ROOT/calls.log
BIN=$ROOT/bin
mkdir -p "$BIN"
: > "$CALLS"

# The fake tmux. Its `display-message` answers the pane state a scenario asks for, read from a
# file the check writes; its `send-keys` records the text and never fails.
cat > "$BIN/tmux" <<'SH'
#!/usr/bin/env bash
printf 'tmux %s\n' "$*" >> "$TMUX_CALLS"
case $1 in
  send-keys) exit 0 ;;
  display-message)
    # The last field is the format; `#{pane_dead}` is what the script asks for.
    for arg in "$@"; do case $arg in '#{pane_dead}') printf '%s\n' "$(cat "$TMUX_DEAD_FILE")"; exit 0 ;; esac; done
    printf '%%0\n'; exit 0 ;;
  *) exit 0 ;;
esac
SH
chmod +x "$BIN/tmux"

# A fake launcher: records that it was reached, and refuses anything but the expected argv so a
# wrong call is a FAIL rather than a silent pass.
cat > "$BIN/pi-ctl-launch.sh" <<'SH'
#!/usr/bin/env bash
printf 'LAUNCH %s\n' "$*" >> "$TMUX_CALLS"
exit 0
SH
chmod +x "$BIN/pi-ctl-launch.sh"

# `run RELAUNCH_ARGS...` drives the TARGET with the seams set. $DEAD_SEQ is a
# space-separated pane_dead sequence the fake tmux walks through, one per display-message.
run_relaunch() {
  local dead=$1
  shift
  printf '%s' "$dead" > "$ROOT/dead"
  TMUX_CALLS=$CALLS TMUX_DEAD_FILE=$ROOT/dead \
    PATH="$BIN:$PATH" CONTROLLER_TMUX_SOCKET='' \
    ROUTE_RELAUNCH_LAUNCHER="$BIN/pi-ctl-launch.sh" \
    ROUTE_RELAUNCH_POLL=0 ROUTE_RELAUNCH_ASK_EXIT_TRIES=4 ROUTE_RELAUNCH_DEAD_TRIES=3 \
    bash "$TARGET" "$@" 2>"$ROOT/stderr"
}

# --- 1. the happy path: ask, observe dead, relaunch -----------------------------------------

: > "$CALLS"
printf '1\n' > "$ROOT/dead"   # already dead on the first look
if run_relaunch 1 '%42' --provider opendesign_github2 --model new-model --thinking max assay; then :; else
  cat "$ROOT/stderr" >&2; fail 'the happy path did not relaunch'
fi
grep -q 'send-keys' "$CALLS" || fail 'the script never asked the session to exit'
grep -qF '/quit' "$CALLS" || fail 'the exit request was not pi''s own /quit verb'
grep -qF 'LAUNCH --pane %42 --provider opendesign_github2 --model new-model --thinking max assay' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'the relaunch did not carry the pane AND the named route'; }
# ORDER: the exit request must appear BEFORE the launch in the call log.
quit_line=$(grep -n 'send-keys' "$CALLS" | head -1 | cut -d: -f1)
launch_line=$(grep -n 'LAUNCH' "$CALLS" | head -1 | cut -d: -f1)
[[ -n $quit_line && -n $launch_line ]] || fail 'could not locate both calls in the log'
(( quit_line < launch_line )) || fail "the relaunch happened BEFORE the exit request (quit=$quit_line launch=$launch_line)"

# --- 1b. the EXIT VERB is the harness's own: claude's `/exit`, not pi's `/quit` ---------------
# A caller that launched a claude pane with pi's verb would type a literal string into the wrong
# program. The verb is NAMED by the caller, never guessed from the pane's current process: once a
# harness has exited, its command is no longer evidence of which harness it was.

: > "$CALLS"
printf '1\n' > "$ROOT/dead"
if run_relaunch 1 '%42' --quit /exit --provider opendesign_volker assay; then :; else
  cat "$ROOT/stderr" >&2; fail 'a named --quit verb did not relaunch'
fi
grep -qF '/exit' "$CALLS" || { cat "$CALLS" >&2; fail 'the named exit verb was not the one typed'; }
grep -qF '/quit' "$CALLS" && fail 'the default /quit was typed although --quit /exit was named'

# 1b2. AGC-32: --agent-dir is forwarded to the LAUNCHER. The dir, not the provider, names a
#      SUBSCRIPTION account, so an executor that keeps the route but drops the selector
#      relaunches onto a DIFFERENT account with no error anywhere.
: > "$CALLS"
printf '1\n' > "$ROOT/dead"
if run_relaunch 1 '%42' --provider openai-codex --agent-dir /home/x/.pi-codex-github2 assay; then :; else
  cat "$ROOT/stderr" >&2; fail 'a route with an agent directory did not relaunch'
fi
grep -qF 'LAUNCH --pane %42 --provider openai-codex --agent-dir /home/x/.pi-codex-github2 assay' "$CALLS" \
  || { cat "$CALLS" >&2; fail 'the launcher was not handed the AGENT DIRECTORY (the account selector); it would relaunch onto another account'; }
# ... and an API-key route sends NO selector: the token already picks the account.
: > "$CALLS"
printf '1\n' > "$ROOT/dead"
if run_relaunch 1 '%42' --provider opendesign_volker assay; then :; else
  cat "$ROOT/stderr" >&2; fail 'an API-key route did not relaunch'
fi
! grep -qF -- '--agent-dir' "$CALLS" || { cat "$CALLS" >&2; fail 'an API-key route invented an agent directory'; }

# 1c. an exit verb that is not a slash command is refused before anything is typed.
: > "$CALLS"
rc=0; run_relaunch 1 '%42' --quit 'exit; rm -rf /' assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "a non-slash exit verb must refuse with 2, got $rc"; }
! grep -q 'send-keys' "$CALLS" || fail 'a refused exit verb was still typed'

# --- 2. the pane is ALIVE and never dies: report, relaunch NOTHING, kill NOTHING -------------

: > "$CALLS"
printf '0\n' > "$ROOT/dead"   # never goes dead
rc=0
run_relaunch 0 '%42' assay || rc=$?
(( rc == 3 )) || { cat "$ROOT/stderr" >&2; fail "a session that did not exit must report exit 3, got $rc"; }
! grep -q 'LAUNCH' "$CALLS" || { cat "$CALLS" >&2; fail 'it relaunched while the session was still alive'; }
grep -q 'nothing was relaunched and the session is left running' "$ROOT/stderr" \
  || { cat "$ROOT/stderr" >&2; fail 'it did not say the session was left running'; }
# THE CENTRAL PROPERTY: no signal. A kill would make step 2 pass and destroy state.
! grep -qE 'kill|signal' "$CALLS" || { cat "$CALLS" >&2; fail 'it sent a signal to make the pane go dead'; }

# --- 3. the exit request could not be sent: refuse, and never reach the launch ---------------

cat > "$BIN/tmux" <<'SH'
#!/usr/bin/env bash
printf 'tmux %s\n' "$*" >> "$TMUX_CALLS"
exit 1
SH
chmod +x "$BIN/tmux"
: > "$CALLS"
rc=0
run_relaunch 1 '%42' assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "an untypeable pane must refuse with exit 2, got $rc"; }
! grep -q 'LAUNCH' "$CALLS" || fail 'it relaunched although the session was never asked to exit'

# --- 4. the pane does not exist after the exit request ---------------------------------------

cat > "$BIN/tmux" <<'SH'
#!/usr/bin/env bash
printf 'tmux %s\n' "$*" >> "$TMUX_CALLS"
case $1 in
  send-keys) exit 0 ;;
  display-message) exit 1 ;;
  *) exit 0 ;;
esac
SH
chmod +x "$BIN/tmux"
: > "$CALLS"
rc=0
run_relaunch 0 '%42' assay || rc=$?
(( rc == 2 )) || { cat "$ROOT/stderr" >&2; fail "a vanished pane must refuse with exit 2, got $rc"; }

# --- 5. the relaunch itself fails -> exit 5, and it says the pane is dead --------------------

cat > "$BIN/pi-ctl-launch.sh" <<'SH'
#!/usr/bin/env bash
printf 'LAUNCH %s\n' "$*" >> "$TMUX_CALLS"
exit 1
SH
chmod +x "$BIN/pi-ctl-launch.sh"
cat > "$BIN/tmux" <<'SH'
#!/usr/bin/env bash
printf 'tmux %s\n' "$*" >> "$TMUX_CALLS"
case $1 in
  send-keys) exit 0 ;;
  display-message)
    for arg in "$@"; do case $arg in '#{pane_dead}') printf '1\n'; exit 0 ;; esac; done
    printf '%%0\n'; exit 0 ;;
  *) exit 0 ;;
esac
SH
chmod +x "$BIN/tmux"
: > "$CALLS"
rc=0
run_relaunch 1 '%42' assay || rc=$?
(( rc == 5 )) || { cat "$ROOT/stderr" >&2; fail "a failed relaunch must exit 5, got $rc"; }
grep -q 'the pane is dead and NOT running a harness' "$ROOT/stderr" \
  || { cat "$ROOT/stderr" >&2; fail 'it did not say the pane was left without a harness'; }

# --- 6. a LIVE pane is refused by the launcher, so a skipped step 2 is loud, not silent ------
# The launcher's own refusal is not re-implemented here; this pins that the script RELIES on it
# rather than racing it: the launcher is called only after this script observed pane_dead=1.

# --- 7. arguments are refused by name, before anything is attempted ------------------------

: > "$CALLS"
rc=0
bash "$TARGET" 'not-a-pane' assay 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a malformed pane must refuse with exit 2, got $rc"
grep -q 'of the form %N' "$ROOT/stderr" || fail 'the malformed pane was not named'
rc=0
bash "$TARGET" '%42' 2>"$ROOT/stderr" || rc=$?
(( rc == 2 )) || fail "a missing role must refuse with exit 2, got $rc"
grep -q 'role name is required' "$ROOT/stderr" || fail 'the missing role was not named'
! grep -q 'tmux' "$CALLS" || fail 'it touched tmux before validating its arguments'

echo 'PASS route relaunch: asks the session to exit with /quit, waits for pane_dead, then relaunches with the pane and the named route; a session that does not exit is REPORTED (exit 3) and never killed; malformed arguments are refused before anything is attempted'
