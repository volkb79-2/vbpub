#!/usr/bin/env bash
# Direct witnesses for pi-ctl-wait.sh (the detached waiter for pi-ctl-launch.sh's current-pane
# path): readiness -> registration commit -> session file; commit failure -> loud error, exit 2,
# session file NOT written; paste failure -> NO "pasted UNSENT" success line, distinct failure
# line, exit 2. Uses a fake tmux only (no server, no pi, no model).
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/pi-ctl-wait-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

WAIT=${PI_CTL_WAIT_SCRIPT:-$CONTROLLER_DIR/pi-ctl-wait.sh}
[[ -f $WAIT ]] || fail 'pi-ctl-wait.sh is missing'
BIN=$ROOT/bin; mkdir -p "$BIN"
# Fake tmux: display-message answers pane_dead (0 alive / 1 dead); load-buffer/paste-buffer exit 0
# unless WAIT_PASTE_FAIL names the failing subcommand.
cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\0' "$@" >> "${WAIT_TMUX_ARGV:?}"
case ${1-} in
  display-message)
    fmt=${!#}
    case $fmt in
      '#{pane_dead}') printf '%s\n' "${WAIT_PANE_DEAD:-0}"; exit 0 ;;
      *) printf '%%1\n'; exit 0 ;;
    esac ;;
  load-buffer|paste-buffer)
    [[ ${WAIT_PASTE_FAIL:-} == "$1" ]] && exit 1
    exit 0 ;;
  *) exit 2 ;;
esac
TMUX
chmod 0700 "$BIN/tmux"

# A state root with a prepared topic (ctl-start.py prepare creates the session dir + marker
# WITHOUT registering; the waiter's commit is what registers).
STATE=$ROOT/state
mkdir -p "$ROOT/repo/scripts/controller"
cp -- "$CONTROLLER_DIR/ctl-start.py" "$CONTROLLER_DIR/ctl-compact.py" "$CONTROLLER_DIR/ctl-prime.py" \
  "$ROOT/repo/scripts/controller/"
mkdir -p "$ROOT/repo/agctl/src/agctl/templates"
cp -- "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-state.md" \
  "$CONTROLLER_DIR/../../agctl/src/agctl/templates/controller-prime.md" "$ROOT/repo/agctl/src/agctl/templates/"
: > "$ROOT/repo/agctl/src/agctl/__init__.py"
TOPIC=waittopic
SESSION=vbpub-waittopic-1
python3 -I "$ROOT/repo/scripts/controller/ctl-start.py" prepare --topic "$TOPIC" --session-id "$SESSION" \
  --state-dir "$STATE" --repo-root "$ROOT/repo" >/dev/null 2>&1 || fail 'fixture prepare failed'
[[ ! -e $STATE/sessions/index.tsv ]] || fail 'fixture prepare unexpectedly registered the session'
SESSION_FILE=$ROOT/session-file
READY_FILE=$ROOT/ready
TOKEN=tok-1
PROSE=$ROOT/seed-prose.md
printf 'seed prose marker\n' > "$PROSE"
export WAIT_TMUX_ARGV=$ROOT/tmux.argv

run_wait() { # $1 state root; env WAIT_* overrides read by direct env prefix
  local state_root=${1:-$STATE}
  env -i HOME="$ROOT/home" PATH="$BIN:/usr/bin:/bin" WAIT_TMUX_ARGV="$WAIT_TMUX_ARGV" \
    WAIT_PANE_DEAD="${WAIT_PANE_DEAD:-0}" WAIT_PASTE_FAIL="${WAIT_PASTE_FAIL:-}" \
    bash "$WAIT" '%1' "$READY_FILE" "$TOKEN" "${WAIT_TIMEOUT:-2}" "$SESSION_FILE" "$SESSION" "$TOPIC" \
      "vbpub-$TOPIC" "${WAIT_PROSE:-}" "$state_root" "$ROOT/repo"
}

# 1. Ready path: the waiter commits AFTER readiness, registers the prepared session, THEN writes
#    the session file.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
: > "$WAIT_TMUX_ARGV"
rc=0
run_wait "$STATE" >"$ROOT/commit-ok.out" 2>&1 || rc=$?
[[ $rc -eq 0 ]] || fail "ready path waiter exited $rc: $(cat "$ROOT/commit-ok.out")"
grep -q $'^waittopic\t' "$STATE/sessions/index.tsv" || fail 'waiter ready path did not commit/register the session'
[[ $(<"$SESSION_FILE") == "$SESSION" ]] || fail 'waiter did not write the session file after commit'

# 2. Commit failure: the session dir is missing -> ctl-start.py commit refuses -> waiter exits 2
#    with a loud ERROR and writes NO session file.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
BAD_STATE=$ROOT/state-empty
mkdir -p "$BAD_STATE/sessions"
rc=0
run_wait "$BAD_STATE" >"$ROOT/commit-fail.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "commit failure rc was $rc (want 2)"
grep -Fq 'ERROR: registration commit failed' "$ROOT/commit-fail.out" || fail 'commit failure did not report loudly'
[[ ! -e $SESSION_FILE ]] || fail 'commit failure wrote the session file'

# 3. Paste failure: load-buffer/paste-buffer non-zero -> NO "pasted UNSENT" success line, a
#    distinct failure line naming NOT pasted, exit 2 (session file already written by then).
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL=paste-buffer run_wait "$STATE" >"$ROOT/paste-fail.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "paste failure rc was $rc (want 2)"
if grep -q 'pasted UNSENT' "$ROOT/paste-fail.out"; then fail 'paste failure claimed the prose was pasted UNSENT'; fi
grep -Fq 'could not paste the seed prose' "$ROOT/paste-fail.out" || fail 'paste failure did not print a distinct failure line'
grep -Fq 'NOT pasted' "$ROOT/paste-fail.out" || fail 'paste failure did not say NOT pasted'

# 4. Paste success: both tmux calls succeed -> success line printed once, after the paste.
rm -f "$SESSION_FILE" "$READY_FILE"
printf '%s\n' "$TOKEN" > "$READY_FILE"
rc=0
WAIT_PROSE=$PROSE WAIT_PASTE_FAIL='' run_wait "$STATE" >"$ROOT/paste-ok.out" 2>&1 || rc=$?
[[ $rc -eq 0 ]] || fail "paste-success waiter exited $rc: $(cat "$ROOT/paste-ok.out")"
grep -Fq 'pasted UNSENT' "$ROOT/paste-ok.out" || fail 'paste success did not report pasted UNSENT'
grep -Fq 'Enter NOT sent' "$ROOT/paste-ok.out" || fail 'paste success did not say Enter not sent'

# 5. Never ready (timeout): exit 2, no session file.
rm -f "$SESSION_FILE" "$READY_FILE"
rc=0
WAIT_TIMEOUT=1 run_wait "$STATE" >"$ROOT/timeout.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "timeout rc was $rc (want 2)"
grep -Fq 'did not signal extension session_start' "$ROOT/timeout.out" || fail 'timeout did not report its own message'
[[ ! -e $SESSION_FILE ]] || fail 'timeout wrote the session file'

# 6. Source-order guard for pi-ctl-launch.sh's paste block (MINOR 7): the success line must come
#    AFTER the tmux load-buffer/paste-buffer failure check.
launch=$CONTROLLER_DIR/pi-ctl-launch.sh
fail_line=$(grep -n 'tmux could not paste the seed prose' "$launch" | head -1 | cut -d: -f1)
ok_line=$(grep -n 'seed prose pasted UNSENT' "$launch" | head -1 | cut -d: -f1)
[[ -n $fail_line && -n $ok_line ]] || fail 'pi-ctl-launch.sh paste lines missing'
(( fail_line < ok_line )) || fail 'pi-ctl-launch.sh prints the paste success line before/without the failure check'

echo 'PASS pi-ctl-wait: ready commits+registers then writes session file, commit failure loud+no session file, paste failure has no success line, timeout exits 2'
