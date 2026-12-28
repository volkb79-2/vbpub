#!/usr/bin/env bash
# shellcheck disable=SC1091 # lib.sh is resolved at runtime beside PANE_SCRIPT, not followed
set -uo pipefail
# CTL-239: a controller pane whose harness exits RETURNS TO A LIVE SHELL instead of staying a
# dead corpse. This is the REAL-tmux witness: a private scratch server on `tmux -L <unique>`
# (never the caller's socket; `env -u TMUX` for the creating calls, then TMUX=<socket_path> so
# lib.sh/ctl-pane.sh reach the SAME private server without touching the cockpit's).
#
# What is judged, against tmux's own state (no fake tmux):
#   1. controller_pane_exit_shell_hook registers a pane-scoped one-shot pane-died hook (refuses a
#      non-%N pane and a shell command carrying ';' or a newline);
#   2. when the pane's child (stand-in for the harness) exits, the hook fires: the pane respawns
#      the configured shell in its cwd (pane_dead back to 0, pane_current_command = bash,
#      @vbpub_harness_exited=1, hook unset, remain-on-exit off), and the exit marker is DURABLE
#      after the fast respawn (pane_dead=1 is only transient);
#   3. the waiters that read the marker refuse a returned shell: controller_pane_harness_exited
#      (0 = exited), ctl-pane.sh exists (2, names the harness exit), ctl-compact.py preflight
#      (Refusal, the bash shell is not a Claude pane), ctl-relaunch-run.py's pane_dead (True);
#   4. the returned shell's OWN exit closes the pane (remain-on-exit was turned off);
#   5. a re-launch on the same pane CLEARS the stale marker (set-option -p -u at hook install).
#
# Seams: CTL_PANE_SCRIPT (mutated ctl-pane.sh variant; lib.sh is sourced beside it), so a lib.sh
# mutant is judged through a variant directory. The scratch server is ALWAYS killed on exit.
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
PANE_SCRIPT=${CTL_PANE_SCRIPT:-$CONTROLLER_DIR/ctl-pane.sh}
LIB_SRC=$(cd -- "$(dirname -- "$PANE_SCRIPT")" && pwd -P)/lib.sh
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/pane-exit-shell-test.XXXXXX")
SOCK="ctl239-pane-exit-$$-${RANDOM}"
TM() { env -u TMUX tmux -L "$SOCK" "$@"; }
cleanup() { TM kill-server 2>/dev/null || true; rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

command -v tmux >/dev/null 2>&1 || { echo 'SKIP pane-exit-shell: tmux is not installed'; echo 'PASS pane-exit-shell (skipped: no tmux)'; exit 0; }
[[ -x $PANE_SCRIPT ]] || fail "ctl-pane.sh not executable: $PANE_SCRIPT"
[[ -r $LIB_SRC ]] || fail "lib.sh is not beside ctl-pane.sh: $LIB_SRC"

mkdir -p "$ROOT/cwd"
TM new-session -d -s t -x 80 -y 24 -c "$ROOT/cwd" 'sleep 300' || fail 'could not start the private scratch tmux server'
SOCKET_PATH=$(TM display-message -p '#{socket_path}') || fail 'could not read the private socket path'
[[ -n $SOCKET_PATH && $SOCKET_PATH == *"$SOCK"* ]] || fail "socket_path did not name the private socket: $SOCKET_PATH"
# From here on every `tmux` call without -L (lib.sh, ctl-pane.sh, ctl-compact.py's wrapper via
# -S) must reach the PRIVATE server: TMUX=<socket_path>,<pid>,<session> is tmux's own handle.
export TMUX="$SOCKET_PATH,0,0"
unset TMUX_PANE
# shellcheck source=../lib.sh
source "$LIB_SRC"
P=$(TM list-panes -t t -F '#{pane_id}') || fail 'list-panes failed'
[[ $P =~ ^%[0-9]+$ ]] || fail "no pane id from the scratch server: $P"
export TMUX_PANE=$P

# 1. Refusals BEFORE any registration: non-%N pane; ';' / newline in the shell command.
if controller_pane_exit_shell_hook 't' "$ROOT/cwd" 'bash -l' 2>"$ROOT/e1"; then fail 'accepted a non-%N pane'; fi
grep -q 'literal pane id' "$ROOT/e1" || fail 'non-%N refusal wording missing'
if controller_pane_exit_shell_hook "$P" "$ROOT/cwd" 'bash -l; echo x' 2>"$ROOT/e2"; then fail 'accepted a ; in the shell command'; fi
if controller_pane_exit_shell_hook "$P" "$ROOT/cwd" $'bash -l\necho' 2>"$ROOT/e3"; then fail 'accepted a newline in the shell command'; fi
if controller_pane_exit_shell_hook "$P" "$ROOT/cwd" '' 2>"$ROOT/e4"; then fail 'accepted an empty shell command'; fi

# 2. Register on a remain-on-exit pane, then replace its child with a short-lived stand-in for
#    the harness in the same cwd.
TM set-option -w -t "$P" remain-on-exit on || fail 'remain-on-exit could not be set'
controller_pane_exit_shell_hook "$P" "$ROOT/cwd" 'bash -l' || fail 'hook registration failed on the scratch pane'
TM show-hooks -p -t "$P" 2>/dev/null | grep -q 'pane-died' || fail 'show-hooks -p does not list the pane-died hook'
TM respawn-pane -k -t "$P" -c "$ROOT/cwd" "sh -c 'sleep 0.3; exit 0'" || fail 'respawn-pane of the stand-in failed'
# The hook respawns the pane within tmux ticks: poll the DURABLE marker (pane_dead=1 is transient).
ok=0
for _ in $(seq 1 100); do
  marker=$(TM display-message -p -t "$P" '#{@vbpub_harness_exited}' 2>/dev/null) || marker=
  dead=$(TM display-message -p -t "$P" '#{pane_dead}' 2>/dev/null) || dead=
  if [[ $marker == 1 && $dead == 0 ]]; then ok=1; break; fi
  sleep 0.1
done
(( ok )) || fail "the pane-died hook did not respawn a shell (marker='$marker' dead='$dead' cmd='$(TM display-message -p -t "$P" '#{pane_current_command}' 2>/dev/null)')"
cmd=$(TM display-message -p -t "$P" '#{pane_current_command}')
[[ $cmd == bash ]] || fail "the respawned pane runs '$cmd', not bash (CTL_PANE_EXIT_SHELL='bash -l')"
cwd_now=$(TM display-message -p -t "$P" '#{pane_current_path}')
[[ $cwd_now == "$ROOT/cwd" ]] || fail "the respawned shell is in '$cwd_now', not the pane cwd $ROOT/cwd"
roe=$(TM show-options -w -t "$P" 2>/dev/null | grep -c '^remain-on-exit off' || true)
[[ $roe -ge 1 ]] || fail 'remain-on-exit was not turned off for the respawned shell'
if TM show-hooks -p -t "$P" >"$ROOT/hooks-after" 2>/dev/null; then
  grep -q 'pane-died' "$ROOT/hooks-after" && fail 'the one-shot pane-died hook did not unset itself'
fi
# The respawned shell is LIVE (pane_dead=0), so the marker alone is the exit evidence.
[[ $(TM display-message -p -t "$P" '#{pane_dead}') == 0 ]] || fail 'pane_dead is not 0 after the respawn'
[[ $(TM display-message -p -t "$P" '#{@vbpub_harness_exited}') == 1 ]] || fail 'the exit marker is not 1'

# 3. Waiters detect the exit (the pane exists and pane_dead=0, so a has-session-only check would
#    call it a live harness).
controller_pane_harness_exited "$P"; rc=$?
[[ $rc -eq 0 ]] || fail "controller_pane_harness_exited on a returned shell returned $rc (want 0 = exited)"
out=$(bash "$PANE_SCRIPT" exists "$P" 2>&1); rc=$?
[[ $rc -eq 2 ]] || fail "ctl-pane.sh exists on a returned shell returned $rc (want 2)"
grep -q 'harness has exited' <<<"$out" || fail "ctl-pane.sh exists did not name the harness exit: $out"
# ctl-compact.py preflight: the respawned shell runs bash, not a Claude session.
CONTROLLER_TMUX_SOCKET=$SOCKET_PATH python3 -I - "$CONTROLLER_DIR/ctl-compact.py" "$P" <<'PY' || fail 'ctl-compact.py preflight accepted a returned shell'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ctl_compact", sys.argv[1])
m = importlib.util.module_from_spec(spec); sys.modules["ctl_compact"] = m; spec.loader.exec_module(m)
try:
    m.preflight(sys.argv[2])
except m.Refusal as e:
    assert e.exit_code == 3, e.exit_code
    assert "not a Claude Code session" in str(e), str(e)
    sys.exit(0)
sys.exit(1)
PY
# ctl-relaunch-run.py: pane_dead() treats the marker as dead; the running check refuses 'bash'.
CONTROLLER_TMUX_SOCKET=$SOCKET_PATH python3 -I - "$CONTROLLER_DIR/ctl-relaunch-run.py" "$P" <<'PY' || fail 'ctl-relaunch-run.py pane_dead missed the marker'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ctl_relaunch_run", sys.argv[1])
m = importlib.util.module_from_spec(spec); sys.modules["ctl_relaunch_run"] = m; spec.loader.exec_module(m)
assert m.pane_dead(sys.argv[2]) is True, "marker=1 pane was not dead"
PY
marker_file=$ROOT/relaunch.request
printf 'STATE=PENDING\nSESSION=s3probe\nPANE=%s\nHARNESS=claude\nRESUME_SESSION_ID=\nROUTE_PROVIDER=opentdesign\nROUTE_MODEL=m\nROUTE_THINKING=high\n' "$P" > "$marker_file"
out=$(CONTROLLER_TMUX_SOCKET=$SOCKET_PATH python3 -I "$CONTROLLER_DIR/ctl-relaunch-run.py" "$marker_file" --defaults "$CONTROLLER_DIR/.env.controller" 2>&1); rc=$?
[[ $rc -eq 2 ]] || fail "ctl-relaunch-run.py on a returned shell exited $rc (want 2): $out"
grep -q "runs 'bash'" <<<"$out" || fail "ctl-relaunch-run.py refusal did not name the shell process: $out"
head -1 "$marker_file" | grep -q 'REFUSED' || fail 'ctl-relaunch-run.py did not leave the marker REFUSED'

# 4. The returned shell's OWN exit closes the pane (remain-on-exit is off, no second corpse).
TM send-keys -t "$P" 'exit' Enter || fail 'could not type exit into the returned shell'
gone=0
for _ in $(seq 1 50); do
  if ! TM list-panes -t t -F '#{pane_id}' 2>/dev/null | grep -qx "$P"; then gone=1; break; fi
  sleep 0.1
done
(( gone )) || fail 'the respawned shell exited but its pane stayed (a corpse remains)'

# 5. Stale marker cleared at launch: a new pane carrying the marker from an earlier harness is
#    cleared when the hook is installed again (set-option -p -u in the hook installer).
TM new-session -d -s t2 -x 80 -y 24 -c "$ROOT/cwd" 'sleep 300' || fail 'second session failed (the server exited with its last pane)'
P2=$(TM list-panes -t t2 -F '#{pane_id}') || fail 'second pane lookup failed'
TM set-option -p -t "$P2" @vbpub_harness_exited 1
TM set-option -w -t "$P2" remain-on-exit on
controller_pane_exit_shell_hook "$P2" "$ROOT/cwd" 'bash -l' || fail 'hook registration failed on the second pane'
[[ -z $(TM display-message -p -t "$P2" '#{@vbpub_harness_exited}' 2>/dev/null | tr -d '[:space:]') ]] || fail 'a stale @vbpub_harness_exited survived a re-launch'
controller_pane_harness_exited "$P2"; rc=$?
[[ $rc -eq 1 ]] || fail "a live pane without marker reported exited (rc=$rc)"
# The hook is PANE-scoped: the first pane's second window does not carry the hook for another pane.
TM kill-pane -t "$P2" 2>/dev/null || true

echo 'PASS pane-exit-shell: pane-died hook respawns a live bash in the pane cwd with durable @vbpub_harness_exited=1 (pane_dead 0), waiters refuse the returned shell (lib helper, ctl-pane exists, ctl-compact preflight, ctl-relaunch-run), shell exit closes the pane, stale marker cleared at launch'
