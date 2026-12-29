#!/usr/bin/env bash
set -euo pipefail

# The launcher defaults are under test here; ambient operator routing must not
# change the expected default-provider case below.
unset PI_CTL_PROVIDER
unset PI_CTL_TEST_ROOT

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
# The pane launcher is DERIVED above, so a mutation of it could not be injected:
# every call site would keep running the real script and a "killed" mutant would
# only be proving the real one passes. An explicit override is the seam
# test-pi-pidns.sh already uses (PI_PIDNS_WORKER_SCRIPT) for the same reason.
PANE_SCRIPT=${PI_CTL_PANE_SCRIPT:-$CONTROLLER_DIR/pi-ctl-pane.sh}
# An override that names nothing must say so: otherwise a mistyped path fails as
# some unrelated assertion further down ("pane did not explain the flock
# requirement") and the reader looks in the wrong place entirely.
[[ -f $PANE_SCRIPT ]] || { echo "FAIL: PI_CTL_PANE_SCRIPT names no file: $PANE_SCRIPT" >&2; exit 1; }
# THE LAUNCHER ITSELF IS A SEAM, for the same reason and with a measured cost: it used to be
# hard-coded, so a mutant of pi-ctl-launch.sh was judged by the REAL file and "survived" no matter
# what it did -- a green that proves nothing (the lesson this kit states as "a test's subject must
# be a seam"). Every invocation below goes through $LAUNCHER.
LAUNCHER=${PI_CTL_LAUNCH_SCRIPT:-$CONTROLLER_DIR/pi-ctl-launch.sh}
[[ -f $LAUNCHER ]] || { echo "FAIL: PI_CTL_LAUNCH_SCRIPT names no file: $LAUNCHER" >&2; exit 1; }
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-pi-ctl.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
# The default model the launcher resolves is CONFIG (operator rule 2026-12-25: a model id lives in
# config, not in a script). The launcher reads `.env.controller` beside itself, so the expectation
# must be the same file's value -- restating the literal makes this test red on the next rename.
CONFIG_MODEL=$(sed -n 's/^PI_CTL_MODEL=//p' "$CONTROLLER_DIR/.env.controller")
[[ -n $CONFIG_MODEL ]] || fail 'PI_CTL_MODEL is absent from .env.controller: the default-model arms have no value to assert'
has_arg() {
  local wanted=$1 argument
  shift
  for argument in "$@"; do [[ $argument == "$wanted" ]] && return 0; done
  return 1
}
contains_arg() {
  local wanted=$1 argument
  shift
  for argument in "$@"; do [[ $argument == "$wanted" ]] && return 0; done
  fail "expected argv element: $wanted"
}
command_contains_word() {
  local wanted=$1 command=$2
  [[ " $command " == *" $wanted "* ]]
}

BIN=$ROOT/bin
HOME_DIR=$ROOT/home
STATE_ROOT=$ROOT/state
WORK_DIR=$ROOT/work
PRIME=$ROOT/PRIME-hostobs.md
mkdir -p "$BIN" "$HOME_DIR" "$WORK_DIR"
chmod 0700 "$ROOT" "$BIN" "$HOME_DIR" "$WORK_DIR"
printf 'Role rule marker for launcher test.\n' > "$PRIME"
chmod 0600 "$PRIME"
cat > "$HOME_DIR/.env.ai" <<'ENVFILE'
OPENDESIGN_API_KEY_VOLKER='test-volker-secret-marker'
OPENDESIGN_API_KEY_GITHUB2='test-github2-secret-marker'
ENVFILE
chmod 0600 "$HOME_DIR/.env.ai"
EMPTY_BIN=$ROOT/empty-bin
mkdir -p "$EMPTY_BIN"

cat > "$BIN/tmux" <<'TMUX'
#!/usr/bin/env bash
set -uo pipefail
: "${PI_CTL_TEST_TMUX_ARGV:?}"
: "${PI_CTL_TEST_TMUX_KEYS:?}"
: "${PI_CTL_TEST_TMUX_STATE:?}"
: "${PI_CTL_TEST_TMUX_LAUNCH:?}"
: "${PI_CTL_TEST_TMUX_ALIVE:?}"    # AGC-22 liveness: present = pane_dead 0
: "${PI_CTL_TEST_TMUX_SETOPT:?}"   # AGC-22 remain-on-exit record
printf '%s\0' "$@" >> "$PI_CTL_TEST_TMUX_ARGV"
{
  if [[ -v OPENDESIGN_API_KEY_VOLKER ]]; then printf 'VOLKER=present\n'; else printf 'VOLKER=unset\n'; fi
  if [[ -v OPENDESIGN_API_KEY_GITHUB2 ]]; then printf 'GITHUB2=present\n'; else printf 'GITHUB2=unset\n'; fi
} > "$PI_CTL_TEST_TMUX_KEYS"
case ${1-} in
  has-session) exit "${PI_CTL_TEST_HAS_SESSION_RC:-1}" ;;
  new-session|new-window)
    : > "$PI_CTL_TEST_TMUX_STATE"
    # AGC-22: a NEW window is not a dead pane, so every later liveness probe
    # answers pane_dead=0.
    : > "$PI_CTL_TEST_TMUX_ALIVE"
    pane_command=${!#}
    # The launch call's command goes to its own record: after a launch the
    # launcher still calls `list-panes`, so "the last argument of all tmux calls"
    # is the window id, not the pane command (the lane caught that).
    printf '%s\0' "$pane_command" >> "$PI_CTL_TEST_TMUX_LAUNCH"
    if [[ ${PI_CTL_TEST_READY_MODE:-ready} == ready ]]; then
      [[ $pane_command =~ PI_CTL_READY_FILE=([^[:space:]]+) ]] || exit 3
      ready_file=${BASH_REMATCH[1]}
      [[ $pane_command =~ PI_CTL_READY_TOKEN=([^[:space:]]+) ]] || exit 3
      ready_token=${BASH_REMATCH[1]}
      mkdir -p "$(dirname -- "$ready_file")"
      printf '%s\n' "$ready_token" > "$ready_file"
    fi
    # `-P -F '#{pane_id}'`: the launcher reads this line as its pane handle.
    printf '%%%s\n' "${PI_CTL_TEST_PANE_ID:-1}"
    # A pane that dies must make the handle unreachable, not look like a slow
    # start: that is the difference the readiness loop has to report.
    [[ ${PI_CTL_TEST_PANE_DIES:-0} == 1 ]] && rm -f -- "$PI_CTL_TEST_TMUX_ALIVE"
    exit 0
    ;;
  respawn-pane)
    # AGC-22 reuse: -k replaces a DEAD pane's child in place; the id is preserved.
    # The command is the last argument, exactly as for new-window.
    : > "$PI_CTL_TEST_TMUX_STATE"
    : > "$PI_CTL_TEST_TMUX_ALIVE"
    printf '%s\0' "${!#}" >> "$PI_CTL_TEST_TMUX_LAUNCH"
    [[ ${PI_CTL_TEST_READY_MODE:-ready} == ready ]] || exit 0
    pane_command=${!#}
    [[ $pane_command =~ PI_CTL_READY_FILE=([^[:space:]]+) ]] || exit 3
    ready_file=${BASH_REMATCH[1]}
    [[ $pane_command =~ PI_CTL_READY_TOKEN=([^[:space:]]+) ]] || exit 3
    mkdir -p "$(dirname -- "$ready_file")"
    printf '%s\n' "${BASH_REMATCH[1]}" > "$ready_file"
    exit 0
    ;;
  load-buffer|paste-buffer|send-keys) printf '%s\0' "$@" >> "$PI_CTL_TEST_TMUX_ARGV"; exit 0 ;;
  set-option)
    # remain-on-exit must be set on the window before the harness can exit.
    printf '%s\0' "$@" >> "$PI_CTL_TEST_TMUX_SETOPT"
    exit 0
    ;;
  set-hook)
    # CTL-239: the pane-died exit hook is registered like a pane option.
    printf '%s\0' "$@" >> "$PI_CTL_TEST_TMUX_SETOPT"
    exit 0
    ;;
  display-message)
    # The liveness/handle probe: `#{pane_dead}` answers 0 while alive (a file
    # stands for the running child), `#{pane_id}` echoes the pane back.
    format=${!#}
    case $format in
      '#{pane_dead}') [[ -e $PI_CTL_TEST_TMUX_ALIVE ]] && { printf '0\n'; exit 0; } || { printf '1\n'; exit 0; } ;;
      '#{@vbpub_harness_exited}') [[ ${PI_CTL_TEST_TMUX_MARKER:-0} == 1 ]] && printf '1\n' || printf '\n' ; exit 0 ;;   # CTL-239 durable exit marker
      $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}')
        if [[ -e $PI_CTL_TEST_TMUX_ALIVE ]]; then printf '%%1\t0\t%s\n' "${PI_CTL_TEST_PANE_CMD:-node}"; else printf '%%1\t1\t%s\n' "${PI_CTL_TEST_PANE_CMD:-node}"; fi; exit 0 ;;
      '#{pane_id}')
        # An explicit target (--pane %N) is echoed; a session/window target resolves
        # to the fake's own pane id.
        target=
        for ((i = 1; i <= $#; i++)); do [[ ${!i} == -t ]] && { j=$((i + 1)); target=${!j}; }; done
        [[ -n $target && $target == %* ]] && printf '%s\n' "$target" || printf '%%%s\n' "${PI_CTL_TEST_PANE_ID:-1}"
        exit 0 ;;
      *) printf '\n'; exit 0 ;;
    esac
    ;;
  list-panes)
    # Bare `-t <pane>` from the readiness loop's old probe: answer when the pane
    # exists. The formatted listing (window_name/pane_id/pane_dead/window_panes)
    # answers the dead-window scan.
    if [[ $* == *'#{window_name}'* ]]; then
      # AGC-22 scan: name the one dead window this role owns. The launcher greps
      # it, so the name must be the role's own (`pi-<role>`). An empty answer means
      # the role has no dead window, which is the ordinary case.
      [[ ${PI_CTL_TEST_DEAD_WINDOW:-0} != 1 ]] && exit 0
      printf '%s\t%%%s\t1\t1\n' "pi-${PI_CTL_TEST_ROLE:-hostobs}" "${PI_CTL_TEST_PANE_ID:-1}"
      exit 0
    fi
    [[ -e $PI_CTL_TEST_TMUX_STATE ]] && exit 0 || exit 1
    ;;
  *) exit 2 ;;
esac
TMUX
cat > "$BIN/pi" <<'PI'
#!/usr/bin/env bash
set -uo pipefail
: "${PI_CTL_TEST_PI_ARGV:?}"
: "${PI_CTL_TEST_PI_KEYS:?}"
: "${PI_CTL_LOCK_FD:?pi did not inherit the controller lock descriptor}"
: "${PI_CTL_TEST_LOCK_PATH:?}"
[[ $(readlink -- "/proc/self/fd/$PI_CTL_LOCK_FD") == "$PI_CTL_TEST_LOCK_PATH" ]] || exit 41
grep -Eq '^lock:[[:space:]]*[0-9]+:[[:space:]]+FLOCK[[:space:]]+ADVISORY[[:space:]]+WRITE([[:space:]]|$)' \
  "/proc/self/fdinfo/$PI_CTL_LOCK_FD" || exit 42
printf '%s\0' "$@" > "$PI_CTL_TEST_PI_ARGV"
{
  if [[ -v OPENDESIGN_API_KEY_VOLKER ]]; then printf 'VOLKER=present\n'; else printf 'VOLKER=unset\n'; fi
  if [[ -v OPENDESIGN_API_KEY_GITHUB2 ]]; then printf 'GITHUB2=present\n'; else printf 'GITHUB2=unset\n'; fi
} > "$PI_CTL_TEST_PI_KEYS"
# Direct-launch readiness fixture: the harness child either signals the extension's session_start
# token (then stays alive briefly so the launcher can observe it) or dies before readiness.
if [[ -n ${PI_CTL_READY_FILE:-} && ${PI_CTL_TEST_PI_READY:-ready} == ready ]]; then
  printf '%s\n' "${PI_CTL_READY_TOKEN:-}" > "$PI_CTL_READY_FILE"
fi
sleep 0.4
exit 0
PI
chmod 0700 "$BIN/tmux" "$BIN/pi"
PATH_VALUE=$BIN:/usr/bin:/bin
TMUX_ARGV=$ROOT/tmux.argv
PI_ARGV=$ROOT/pi.argv
PI_KEYS=$ROOT/pi.keys
TMUX_STATE=$ROOT/tmux.state
TMUX_LAUNCH=$ROOT/tmux.launch
TMUX_ALIVE=$ROOT/tmux.alive       # AGC-22: exists while the fake pane's child "runs"
TMUX_SETOPT=$ROOT/tmux.setopt     # AGC-22: every set-option (remain-on-exit) call
last_pane_command() {
  local -a launches=()
  mapfile -d '' -t launches < "$TMUX_LAUNCH"
  ((${#launches[@]} > 0)) || fail 'the fake tmux recorded no launch call'
  printf '%s' "${launches[-1]}"
}

run_launcher() {
  local env_name
  local state_root=${PI_CTL_TEST_ROOT:-$STATE_ROOT}
  local -a configured=()
  local -a routing=()
  if [[ -v PI_CTL_PROVIDER ]]; then routing+=("PI_CTL_PROVIDER=$PI_CTL_PROVIDER"); fi
  for env_name in PI_CTL_POLL_MS PI_CTL_MAX_MESSAGE_BYTES PI_CTL_MAX_SEND_BYTES \
    PI_CTL_SEND_LIMIT PI_CTL_INBOUND_LIMIT PI_CTL_LOOP_WINDOW_SECONDS \
    PI_CTL_COMPACT_AT PI_CTL_COMPACT_BACKOFF_SECONDS PI_CTL_STARTUP_TIMEOUT_SECONDS; do
    if [[ -v $env_name ]]; then configured+=("$env_name=${!env_name}"); fi
  done
  # PI_CTL_REPO_ROOT is passed EXPLICITLY when a caller set it: `env -i` starts from an empty
  # environment, so an inherited value would never reach a STAGED launcher and every mutant would
  # die at `git -C ... rev-parse` instead of on the change it carries (measured 2026-12-15).
  env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$state_root" \
    ${PI_CTL_REPO_ROOT:+PI_CTL_REPO_ROOT="$PI_CTL_REPO_ROOT"} \
    PI_CTL_STATE_ROOT="$ROOT/state-ctl" \
    PI_CTL_CWD="$WORK_DIR" PI_CTL_PRIME="$PRIME" PI_CTL_BIN="$BIN/pi" \
    PI_CTL_SESSION_DIR="$ROOT/sessions" PI_CTL_TEST_TMUX_ARGV="$TMUX_ARGV" \
    PI_CTL_TEST_TMUX_KEYS="$ROOT/tmux.keys" PI_CTL_TEST_TMUX_STATE="$TMUX_STATE" \
    PI_CTL_TEST_TMUX_LAUNCH="$TMUX_LAUNCH" \
    PI_CTL_TEST_TMUX_ALIVE="$TMUX_ALIVE" PI_CTL_TEST_TMUX_SETOPT="$TMUX_SETOPT" \
    PI_CTL_TEST_DEAD_WINDOW="${PI_CTL_TEST_DEAD_WINDOW:-0}" \
    PI_CTL_TEST_READY_MODE="${PI_CTL_TEST_READY_MODE:-ready}" PI_CTL_TEST_PANE_CMD="${PI_CTL_TEST_PANE_CMD:-bash}" \
    PI_CTL_TEST_HAS_SESSION_RC="${PI_CTL_TEST_HAS_SESSION_RC:-1}" \
    PI_CTL_TEST_PANE_DIES="${PI_CTL_TEST_PANE_DIES:-0}" \
    PI_CTL_TEST_TMUX_MARKER="${PI_CTL_TEST_TMUX_MARKER:-0}" \
    OPENDESIGN_API_KEY_VOLKER='ambient-volker-secret-marker' \
    OPENDESIGN_API_KEY_GITHUB2='ambient-github2-secret-marker' \
    TMUX_PANE="${PI_CTL_TEST_TMUX_PANE-%1}" \
    PI_CTL_TEST_TMUX_PANE="${PI_CTL_TEST_TMUX_PANE-}" \
    "${configured[@]}" "${routing[@]}" \
    "$LAUNCHER" "$@"
}

# AGC-32: a SUBSCRIPTION route is selected by PI_CODING_AGENT_DIR and by nothing else, so the
# launcher must pass it into the PANE's environment. Two properties, and the second is the one
# that would silently launch the wrong account: absent means absent (no selector is invented),
# and present means present in the pane env (not merely in this shell).
agent_dir_out=$(run_launcher --print-command --agent-dir "$ROOT/pi-codex-github2" hostobs)
[[ $agent_dir_out == *"PI_CODING_AGENT_DIR=$ROOT/pi-codex-github2"* ]] \
  || fail '--agent-dir did not reach the pane environment (the subscription account would not be selected)'
plain_out=$(run_launcher --print-command hostobs)
[[ $plain_out != *PI_CODING_AGENT_DIR* ]] \
  || fail 'a launch without --agent-dir invented a PI_CODING_AGENT_DIR selector'
if run_launcher --print-command --agent-dir 'relative/path' hostobs > "$ROOT/agent-rel.out" 2>&1; then
  fail '--agent-dir accepted a RELATIVE path (it resolves against the pane cwd, which is a different account)'
fi
grep -q 'absolute path or start with ~/' "$ROOT/agent-rel.out" || fail 'the relative --agent-dir refusal did not say the rule'
if run_launcher --print-command --agent-dir '' hostobs > "$ROOT/agent-empty.out" 2>&1; then
  fail '--agent-dir accepted an EMPTY value (it reads as no selector and launches the API-key dialect)'
fi

print_output=$(run_launcher --print-command hostobs)
[[ $print_output == *"opendesign_volker"* && $print_output == *"$CONFIG_MODEL"* && $print_output == *"high"* ]] \
  || fail '--print-command did not show the resolved defaults (thinking defaults to high since bea44ae93)'
[[ $print_output == *"$STATE_ROOT/locks/hostobs.lock"* && $print_output == *'flock held by the pane until pi exits'* ]] \
  || fail '--print-command did not describe the persistent pane lock'
[[ ! -e $TMUX_ARGV && ! -e $STATE_ROOT ]] || fail '--print-command started or wrote launcher state'
[[ $print_output != *'test-volker-secret-marker'* && $print_output != *'test-github2-secret-marker'* ]] \
  || fail '--print-command exposed a key'

symlink_target=$ROOT/symlink-target
root_link=$ROOT/state-link
mkdir -m 0755 "$symlink_target"
ln -s "$symlink_target" "$root_link"
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
if PI_CTL_TEST_ROOT="$root_link/" run_launcher --print-command hostobs > "$ROOT/root-link.out" 2>&1; then
  fail 'launcher accepted a symlinked root with a trailing slash'
fi
grep -Fq 'PI_CTL_ROOT contains a symlink path component' "$ROOT/root-link.out" \
  || fail 'launcher did not identify the symlinked root refusal'
[[ $(stat -c '%a' "$symlink_target") == 755 && ! -e $symlink_target/locks ]] \
  || fail 'symlinked root refusal changed or created target state'
[[ ! -s $TMUX_ARGV ]] || fail 'launcher called tmux for a symlinked root'

alias_target=$ROOT/alias-target
mkdir -p "$alias_target/child"
alias_path=$ROOT/state-alias
ln -s "$alias_target/child" "$alias_path"
normalized_root=$alias_path/../normalized-root
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
if PI_CTL_TEST_ROOT="$normalized_root" run_launcher --print-command hostobs > "$ROOT/normalized-link.out" 2>&1; then
  fail 'launcher accepted a symlink component removed by path normalization'
fi
grep -Fq 'PI_CTL_ROOT contains a symlink path component' "$ROOT/normalized-link.out" \
  || fail 'launcher did not inspect path components before normalization'
[[ ! -e $alias_target/normalized-root && ! -s $TMUX_ARGV ]] \
  || fail 'normalized symlink refusal created state or called tmux'

if env -i HOME="$HOME_DIR" PATH="$EMPTY_BIN" /bin/bash "$LAUNCHER" --print-command hostobs \
  > "$ROOT/no-flock-launch.out" 2>&1; then
  fail 'launcher accepted a missing flock command'
fi
grep -Fq 'flock is required' "$ROOT/no-flock-launch.out" || fail 'launcher did not explain the flock requirement'

unset PI_CTL_TEST_HAS_SESSION_RC
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
: > "$TMUX_SETOPT"
run_launcher --new-window hostobs > "$ROOT/launch.out"
[[ -s $TMUX_ARGV ]] || fail 'launcher did not call the fake tmux'
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
contains_arg 'new-window' "${tmux_args[@]}"
contains_arg 'vbpub-hostobs' "${tmux_args[@]}"
# AGC-22: a window created here must survive its harness. (The record is reset
# immediately above, so this cannot pass on an earlier case's content.)
[[ -s $TMUX_SETOPT ]] || fail 'launcher never set remain-on-exit on the new window'
mapfile -d '' -t setopt_args < "$TMUX_SETOPT"
[[ ${setopt_args[*]} == *'remain-on-exit'* && ${setopt_args[*]} == *'on'* ]] \
  || fail 'launcher created a window that would die with its harness'
# CTL-239: the launcher registers the pane-scoped pane-died exit hook so the pane returns to a
# live shell when the harness exits (payload: marker, self-unset, remain-on-exit off, respawn).
[[ ${setopt_args[*]} == *'set-hook'*'pane-died'* ]] \
  || fail 'launcher did not register the pane-died exit hook on the new window'
[[ ${setopt_args[*]} == *'@vbpub_harness_exited 1'* && ${setopt_args[*]} == *'respawn-pane'* ]] \
  || fail 'the registered pane-died hook lacks the marker/respawn payload'
pane_command=$(last_pane_command)
command_contains_word 'opendesign_volker' "$pane_command" \
  || fail 'default provider was not an exact pane-command argument'
command_contains_word "$CONFIG_MODEL" "$pane_command" \
  || fail 'default model was not an exact pane-command argument'
command_contains_word 'high' "$pane_command" \
  || fail 'default thinking level was not an exact pane-command argument'
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == 'vbpub-hostobs' ]] || fail 'launcher did not persist the per-role pi session id'
[[ $(stat -c '%a' "$STATE_ROOT") == 700 && $(stat -c '%a' "$STATE_ROOT/sessions") == 700 ]] \
  || fail 'launcher state directories were not private'
[[ $(<"$ROOT/tmux.keys") == $'VOLKER=unset\nGITHUB2=unset' ]] || fail 'launcher forwarded an ambient API key to tmux'
if grep -aFq 'test-volker-secret-marker' "$TMUX_ARGV" "$ROOT/launch.out"; then fail 'key appeared in tmux argv or launcher output'; fi
if grep -aFq 'test-github2-secret-marker' "$TMUX_ARGV" "$ROOT/launch.out"; then fail 'key appeared in tmux argv or launcher output'; fi
if grep -aFq 'ambient-volker-secret-marker' "$TMUX_ARGV" "$ROOT/launch.out"; then fail 'ambient volker key appeared in tmux argv or launcher output'; fi
if grep -aFq 'ambient-github2-secret-marker' "$TMUX_ARGV" "$ROOT/launch.out"; then fail 'ambient github2 key appeared in tmux argv or launcher output'; fi

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
PI_CTL_SEND_LIMIT=3 run_launcher --new-window hostobs > "$ROOT/limit.out"
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
[[ ${tmux_args[*]} == *'PI_CTL_SEND_LIMIT=3'* ]] || fail 'launcher did not pass a safe loop-limit override into the pane'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
PI_CTL_PROVIDER=opendesign_github2 run_launcher --new-window hostobs > "$ROOT/github2.out"
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
pane_command=$(last_pane_command)
command_contains_word 'opendesign_github2' "$pane_command" \
  || fail 'github2 provider was not an exact pane-command argument'
if grep -aFq 'test-volker-secret-marker' "$TMUX_ARGV" "$ROOT/github2.out"; then fail 'volker key appeared in tmux argv or output'; fi
if grep -aFq 'test-github2-secret-marker' "$TMUX_ARGV" "$ROOT/github2.out"; then fail 'github2 key appeared in tmux argv or output'; fi

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
run_launcher --new-window --fresh hostobs > "$ROOT/fresh.out"
fresh_id=$(<"$STATE_ROOT/sessions/hostobs.session")
[[ $fresh_id =~ ^vbpub-hostobs-[A-Za-z0-9._-]+$ ]] || fail '--fresh did not select a new pi session id'
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
run_launcher --new-window hostobs > "$ROOT/resume.out"
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
[[ ${tmux_args[*]} == *"$fresh_id"* ]] || fail 'normal launch did not resume the selected fresh session id'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
if PI_CTL_TEST_READY_MODE=fail PI_CTL_STARTUP_TIMEOUT_SECONDS=1 run_launcher --new-window --fresh hostobs > "$ROOT/startup-failed.out" 2>&1; then
  fail 'launcher reported success before extension session_start readiness'
fi
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == "$fresh_id" ]] \
  || fail 'failed pane startup replaced the last resumable session id'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
# Operator 2026-12-09: a tmux session that already exists — the operator's own
# windows, or a window whose pane ran and exited — must not make a restart
# impossible. The role flock, not the session, says whether a pi is live, so the
# launcher adds a NEW window to the session it finds.
PI_CTL_TEST_HAS_SESSION_RC=0 run_launcher --new-window hostobs > "$ROOT/existing.out" 2>&1
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
contains_arg 'new-window' "${tmux_args[@]}"
if has_arg 'new-session' "${tmux_args[@]}"; then
  fail 'launcher created a second tmux session instead of reusing the existing one'
fi
contains_arg 'vbpub-hostobs' "${tmux_args[@]}"
# AGC-22: every window it creates must survive its harness.
[[ -s $TMUX_SETOPT ]] || fail 'launcher never set a window option; remain-on-exit is missing'
mapfile -d '' -t setopt_args < "$TMUX_SETOPT"
[[ ${setopt_args[*]} == *'remain-on-exit'* && ${setopt_args[*]} == *'on'* ]] \
  || fail 'launcher did not set remain-on-exit on the window it created'
contains_arg 'vbpub-hostobs' "${tmux_args[@]}"
pane_command=$(last_pane_command)
command_contains_word 'opendesign_volker' "$pane_command" \
  || fail 'reused-session pane command was not the resolved provider'
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == "$fresh_id" ]] \
  || fail 'reusing an existing session changed the saved session id'
grep -Fq 'new-window' "$ROOT/existing.out" || true
if grep -aFq 'test-volker-secret-marker' "$ROOT/existing.out"; then fail 'key appeared in existing-session launch output'; fi
[[ $(<"$ROOT/tmux.keys") == $'VOLKER=unset\nGITHUB2=unset' ]] \
  || fail 'reused-session launch forwarded an ambient API key to tmux'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
: > "$TMUX_SETOPT"
# AGC-22, operator 2026-12-13: "the operator should be able to start a new
# controller (or resume one) in an EXISTING tmux pane". A dead window this role
# already owns is REUSED by respawning its pane, so the pane id is preserved
# instead of a pile of corpses accumulating. No window is created.
unset PI_CTL_TEST_HAS_SESSION_RC
rm -f -- "$TMUX_ALIVE"
PI_CTL_TEST_DEAD_WINDOW=1 PI_CTL_TEST_HAS_SESSION_RC=0 PI_CTL_TEST_PANE_CMD=claude run_launcher --pane %1 hostobs > "$ROOT/respawn.out" 2>&1
mapfile -d '' -t tmux_args < "$TMUX_ARGV"
contains_arg 'respawn-pane' "${tmux_args[@]}"
if has_arg 'new-window' "${tmux_args[@]}" || has_arg 'new-session' "${tmux_args[@]}"; then
  fail 'launcher created a window although the role owned a dead pane to reuse'
fi
grep -Fq 'respawned-explicit-pane' "$ROOT/respawn.out" || fail 'launcher did not report that it respawned the existing dead pane'
pane_command=$(last_pane_command)
command_contains_word 'opendesign_volker' "$pane_command" \
  || fail 'respawned pane command was not the resolved provider'
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == "$fresh_id" ]] \
  || fail 'respawn into a dead pane changed the saved session id'
# No set-option for a respawned pane: remain-on-exit is a WINDOW option and was set
# when that window was created; re-asserting it would be a second source of truth.
[[ -s $TMUX_SETOPT ]] || fail 'launcher did not set remain-on-exit on the pane before respawning'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
: > "$TMUX_SETOPT"
# Two distinct deaths, two distinct reports: a pane that never signalled is an exit
# before readiness; a pane that DID write its token and then vanished must not be
# announced as `Started` (readiness is a signal, not a life).
# `VAR=x func` keeps VAR in THIS shell after the call (a bash rule for functions,
# not for external commands), so a prefix used earlier would silently steer this
# case. State the two facts this case is about and nothing else.
unset PI_CTL_TEST_HAS_SESSION_RC PI_CTL_TEST_PANE_DIES PI_CTL_TEST_READY_MODE
if PI_CTL_TEST_PANE_DIES=1 PI_CTL_TEST_READY_MODE=fail PI_CTL_STARTUP_TIMEOUT_SECONDS=1 run_launcher --new-window hostobs > "$ROOT/pane-died.out" 2>&1; then
  fail "launcher reported success when the pane window died before readiness; it said: $(tr '\n' '|' < "$ROOT/pane-died.out")"
fi
grep -Fq 'exited before signalling extension session_start' "$ROOT/pane-died.out" \
  || fail 'a pane that died without signalling was reported as a slow start instead of an exit'
# CTL-239: the pane-died hook respawns a live shell, so pane_dead is 0 again while the ready
# token never arrives: @vbpub_harness_exited=1 is the durable exit evidence pane_alive reads.
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
rm -f -- "$TMUX_ALIVE"
unset PI_CTL_TEST_HAS_SESSION_RC PI_CTL_TEST_PANE_DIES PI_CTL_TEST_READY_MODE
if PI_CTL_TEST_TMUX_MARKER=1 PI_CTL_TEST_READY_MODE=fail PI_CTL_STARTUP_TIMEOUT_SECONDS=1 run_launcher --new-window hostobs > "$ROOT/pane-marker.out" 2>&1; then
  fail "launcher reported success for a pane whose harness exited (marker=1) while pane_dead=0: $(tr '\n' '|' < "$ROOT/pane-marker.out")"
fi
grep -Fq 'exited before signalling extension session_start' "$ROOT/pane-marker.out" \
  || fail 'a returned-shell pane (marker=1, pane_dead=0) was reported as a timeout instead of an exit'
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == "$fresh_id" ]] \
  || fail 'a pane that died before readiness replaced the saved session id'

: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
unset PI_CTL_TEST_HAS_SESSION_RC PI_CTL_TEST_READY_MODE
if PI_CTL_TEST_PANE_DIES=1 PI_CTL_STARTUP_TIMEOUT_SECONDS=1 run_launcher --new-window hostobs > "$ROOT/pane-gone-after-ready.out" 2>&1; then
  fail "launcher reported success for a pane that signalled readiness and then exited; it said: $(tr '\n' '|' < "$ROOT/pane-gone-after-ready.out")"
fi
grep -Fq 'signalled extension session_start but its pane is no longer running' "$ROOT/pane-gone-after-ready.out" \
  || fail 'a pane that signalled and then exited did not report its own message'
[[ $(<"$STATE_ROOT/sessions/hostobs.session") == "$fresh_id" ]] \
  || fail 'a pane that exited after signalling replaced the saved session id'

# A missing role rules file must say what to do, naming the knob and the mistake the operator made:
: > "$TMUX_ARGV"
if env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$STATE_ROOT" PI_CTL_CWD="$WORK_DIR" \
  ${PI_CTL_REPO_ROOT:+PI_CTL_REPO_ROOT="$PI_CTL_REPO_ROOT"} \
  PI_CTL_PRIME="$ROOT/no-such-dir/PRIME-vbpub-assay.md" PI_CTL_BIN="$BIN/pi" \
  PI_CTL_SESSION_DIR="$ROOT/sessions" PI_CTL_TEST_TMUX_ARGV="$TMUX_ARGV" \
  PI_CTL_TEST_TMUX_KEYS="$ROOT/tmux.keys" PI_CTL_TEST_TMUX_STATE="$TMUX_STATE" \
  "$LAUNCHER" --fresh vbpub-assay > "$ROOT/missing-prime.out" 2>&1; then
  fail 'launcher accepted a missing role rules file'
fi
grep -Fq 'is the tmux session name' "$ROOT/missing-prime.out" || fail 'missing rules refusal did not name the session-name mistake'
grep -Fq "the ROLE is 'assay'" "$ROOT/missing-prime.out" || fail 'missing rules refusal did not give the bare role'
grep -Fq 'PI_CTL_PRIME=' "$ROOT/missing-prime.out" || fail 'missing rules refusal did not name PI_CTL_PRIME'
[[ ! -s $TMUX_ARGV && ! -e $STATE_ROOT/locks/vbpub-assay.lock ]] || fail 'missing rules refusal created state or called tmux'

# BLOCKING 2: an UNKNOWN topic with a CUSTOM state root and NO ctl on PATH. The LOCAL
# ctl-start.py prepare is the single topic+PRIME creator; it renders STATE + PRIME into the
# selected root, the session is registered ONLY after readiness, and the pane carries
# CTL_REGISTER_DEFERRED=1 so the pi extension does not race that commit.
UNKNOWN_ROOT=$ROOT/state-unknown
: > "$TMUX_ARGV"; : > "$TMUX_LAUNCH"; : > "$TMUX_SETOPT"
unset PI_CTL_TEST_HAS_SESSION_RC PI_CTL_TEST_READY_MODE PI_CTL_TEST_PANE_DIES
if env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$STATE_ROOT" PI_CTL_CWD="$WORK_DIR" \
  ${PI_CTL_REPO_ROOT:+PI_CTL_REPO_ROOT="$PI_CTL_REPO_ROOT"} \
  PI_CTL_STATE_ROOT="$UNKNOWN_ROOT" PI_CTL_BIN="$BIN/pi" \
  PI_CTL_SESSION_DIR="$ROOT/sessions" PI_CTL_TEST_TMUX_ARGV="$TMUX_ARGV" \
  PI_CTL_TEST_TMUX_KEYS="$ROOT/tmux.keys" PI_CTL_TEST_TMUX_STATE="$TMUX_STATE" \
  PI_CTL_TEST_TMUX_LAUNCH="$TMUX_LAUNCH" PI_CTL_TEST_TMUX_ALIVE="$TMUX_ALIVE" \
  PI_CTL_TEST_TMUX_SETOPT="$TMUX_SETOPT" PI_CTL_TEST_PANE_CMD=bash \
  bash "$LAUNCHER" --new-window --fresh newtopic > "$ROOT/unknown-topic.out" 2>&1; then :; else
  fail "unknown-topic launcher arm failed: $(tr '\n' '|' < "$ROOT/unknown-topic.out")"
fi
[[ -f $UNKNOWN_ROOT/newtopic/STATE.md ]] || fail 'unknown topic: local ctl-start.py did not create STATE.md in the custom state root'
[[ -f $UNKNOWN_ROOT/newtopic/PRIME.md ]] || fail 'unknown topic: local ctl-start.py did not render PRIME.md in the custom state root'
row=$(grep $'^newtopic\t' "$UNKNOWN_ROOT/sessions/index.tsv" 2>/dev/null) || fail 'unknown topic: session was not registered after readiness'
row_leaf=${row#*$'\t'}
[[ $(cat "$UNKNOWN_ROOT/sessions/$row_leaf/topic" 2>/dev/null) == newtopic ]] || fail 'unknown topic: topic marker was not written'
pane_command=$(last_pane_command)
[[ $pane_command == *CTL_REGISTER_DEFERRED=1* ]] || fail 'launcher did not export CTL_REGISTER_DEFERRED=1 into the pane command (extension would race the commit)'
[[ $pane_command == *CTL_STATE_ROOT=$UNKNOWN_ROOT* ]] || fail 'pane command did not carry the unified custom state root'
[[ $pane_command == *CTX_TOPIC=newtopic* ]] || fail 'pane command did not carry CTX_TOPIC'

# --print-command for an UNKNOWN topic is strictly read-only: creates NOTHING (no state root,
# no session dir, no tmux call).
: > "$TMUX_ARGV"; : > "$TMUX_LAUNCH"
PRINT_ROOT=$ROOT/state-print
if ! env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$STATE_ROOT" PI_CTL_CWD="$WORK_DIR" \
  ${PI_CTL_REPO_ROOT:+PI_CTL_REPO_ROOT="$PI_CTL_REPO_ROOT"} \
  PI_CTL_STATE_ROOT="$PRINT_ROOT" PI_CTL_BIN="$BIN/pi" \
  PI_CTL_SESSION_DIR="$ROOT/sessions" PI_CTL_TEST_TMUX_ARGV="$TMUX_ARGV" \
  PV_IGNORE=1 bash "$LAUNCHER" --print-command newtopic > "$ROOT/print-unknown.out" 2>&1; then
  fail "print-command for an unknown topic failed: $(tr '\n' '|' < "$ROOT/print-unknown.out")"
fi
[[ ! -e $PRINT_ROOT ]] || fail '--print-command created a custom state root'
[[ ! -s $TMUX_ARGV && ! -s $TMUX_LAUNCH ]] || fail '--print-command called tmux for an unknown topic'

# prepare failure = launch refusal (exit 2 showing its stderr, no tmux launch). A regular file at
# <root>/newtopic makes ctl-start.py publish_state refuse (topic dir exists without STATE.md).
BAD_ROOT=$ROOT/state-bad
mkdir -p "$BAD_ROOT"
printf 'blocker\n' > "$BAD_ROOT/badtopic"
: > "$TMUX_ARGV"; : > "$TMUX_LAUNCH"; : > "$TMUX_SETOPT"
rc=0
env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$STATE_ROOT" PI_CTL_CWD="$WORK_DIR" \
  PI_CTL_STATE_ROOT="$BAD_ROOT" PI_CTL_BIN="$BIN/pi" \
  PI_CTL_SESSION_DIR="$ROOT/sessions" PI_CTL_TEST_TMUX_ARGV="$TMUX_ARGV" \
  PI_CTL_TEST_TMUX_KEYS="$ROOT/tmux.keys" PI_CTL_TEST_TMUX_STATE="$TMUX_STATE" \
  PI_CTL_TEST_TMUX_LAUNCH="$TMUX_LAUNCH" PI_CTL_TEST_TMUX_ALIVE="$TMUX_ALIVE" \
  PI_CTL_TEST_TMUX_SETOPT="$TMUX_SETOPT" PI_CTL_TEST_PANE_CMD=bash \
  bash "$LAUNCHER" --new-window --fresh badtopic > "$ROOT/badtopic.out" 2>&1 || rc=$?
[[ $rc -eq 2 ]] || fail "prepare failure rc was $rc (want 2): $(tr '\n' '|' < "$ROOT/badtopic.out")"
grep -Fq 'topic preparation failed for badtopic' "$ROOT/badtopic.out" || fail 'prepare failure did not report its refusal'
[[ ! -s $TMUX_LAUNCH ]] || fail 'prepare failure still launched a tmux pane'
[[ ! -e $BAD_ROOT/sessions/index.tsv ]] || fail 'prepare failure registered a session'

mkdir -p "$STATE_ROOT/locks"
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"

run_pane() {
  local provider=$1
  local role=${2:-hostobs}
  local state_root=${3:-$STATE_ROOT}
  env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_PIDNS="${PI_CTL_PIDNS:-on}" \
    PI_CTL_TEST_PI_ARGV="$PI_ARGV" \
    PI_CTL_TEST_PI_KEYS="$PI_KEYS" PI_CTL_TEST_LOCK_PATH="$state_root/locks/$role.lock" \
    "$PANE_SCRIPT" "$role" "$provider" "$CONFIG_MODEL" max \
      "$fresh_id" "$state_root" "$PRIME" "$BIN/pi" "$ROOT/sessions" \
      "$CONTROLLER_DIR/pi-pidns-extension.js" "$CONTROLLER_DIR/pi-ctl/extension.mjs" \
      "$CONTROLLER_DIR/pi-pidns-bash" "vbpub-$role"
}

if env -i HOME="$HOME_DIR" PATH="$EMPTY_BIN" PI_CTL_PIDNS=off /bin/bash "$PANE_SCRIPT" \
  hostobs opendesign_volker "$CONFIG_MODEL" max "$fresh_id" "$STATE_ROOT" "$PRIME" "$BIN/pi" \
  "$ROOT/sessions" "$CONTROLLER_DIR/pi-pidns-extension.js" "$CONTROLLER_DIR/pi-ctl/extension.mjs" \
  "$CONTROLLER_DIR/pi-pidns-bash" vbpub-hostobs > "$ROOT/no-flock-pane.out" 2>&1; then
  fail 'pane accepted a missing flock command'
fi
grep -Fq 'flock is required' "$ROOT/no-flock-pane.out" || fail 'pane did not explain the flock requirement'

run_pane opendesign_volker > "$ROOT/pane.out" 2>&1
[[ $(<"$PI_KEYS") == $'VOLKER=present\nGITHUB2=unset' ]] || fail 'volker launch did not export only the volker key'
mapfile -d '' -t pi_args < "$PI_ARGV"
contains_arg '--no-extensions' "${pi_args[@]}"
contains_arg '--no-approve' "${pi_args[@]}"
contains_arg "$CONTROLLER_DIR/pi-pidns-extension.js" "${pi_args[@]}"
contains_arg "$CONTROLLER_DIR/pi-ctl/extension.mjs" "${pi_args[@]}"
contains_arg 'opendesign_volker' "${pi_args[@]}"
contains_arg "$CONFIG_MODEL" "${pi_args[@]}"
contains_arg 'max' "${pi_args[@]}"
contains_arg "$fresh_id" "${pi_args[@]}"

# PI_CTL_PIDNS=off drops ONLY the namespace extension; the controller extension
# (inbox, tools, locks) must stay, or the role would lose its controller".
# Anything but the explicit `off` keeps the sandbox, and a bad value is a refusal.
run_pane_off() {
  env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_PIDNS=off \
    PI_CTL_TEST_PI_ARGV="$PI_ARGV" PI_CTL_TEST_PI_KEYS="$PI_KEYS" \
    PI_CTL_TEST_LOCK_PATH="$STATE_ROOT/locks/$role_off.lock" \
    "$PANE_SCRIPT" "$role_off" opendesign_volker "$CONFIG_MODEL" high \
      "$fresh_id" "$STATE_ROOT" "$PRIME" "$BIN/pi" "$ROOT/sessions" \
      "$CONTROLLER_DIR/pi-pidns-extension.js" "$CONTROLLER_DIR/pi-ctl/extension.mjs" \
      "$CONTROLLER_DIR/pi-pidns-bash" "vbpub-$role_off"
}
role_off=nosandbox
run_pane_off > "$ROOT/pane-off.out" 2>&1
mapfile -d '' -t pi_args_off < "$PI_ARGV"
if has_arg "$CONTROLLER_DIR/pi-pidns-extension.js" "${pi_args_off[@]}"; then
  fail 'PI_CTL_PIDNS=off still loaded the namespace extension'
fi
contains_arg "$CONTROLLER_DIR/pi-ctl/extension.mjs" "${pi_args_off[@]}" \
  || fail 'PI_CTL_PIDNS=off dropped the controller extension too'
grep -Fq 'PI_CTL_PIDNS=off' "$ROOT/pane-off.out" \
  || fail 'PI_CTL_PIDNS=off left no trace saying the sandbox was disabled'
# A bad value refuses rather than silently choosing one of the two behaviours.
if env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_PIDNS=of \
    PI_CTL_TEST_PI_ARGV="$PI_ARGV" PI_CTL_TEST_PI_KEYS="$PI_KEYS" \
    PI_CTL_TEST_LOCK_PATH="$STATE_ROOT/locks/bad.lock" \
    "$PANE_SCRIPT" bad opendesign_volker "$CONFIG_MODEL" high \
      "$fresh_id" "$STATE_ROOT" "$PRIME" "$BIN/pi" "$ROOT/sessions" \
      "$CONTROLLER_DIR/pi-pidns-extension.js" "$CONTROLLER_DIR/pi-ctl/extension.mjs" \
      "$CONTROLLER_DIR/pi-pidns-bash" vbpub-bad > "$ROOT/pane-bad.out" 2>&1; then
  fail 'a mistyped PI_CTL_PIDNS was accepted instead of refused'
fi
# Under the toml configuration source (default since 2026-12-29) the typed
# projection refuses the enum value before the pane sees it, naming the key and
# the value; the point of the witness is that the bad value is REFUSED and NAMED,
# whichever layer refuses it.
{ grep -Fq 'PI_CTL_PIDNS=of' "$ROOT/pane-bad.out" || grep -Fq 'environment PI_CTL_PIDNS' "$ROOT/pane-bad.out"; } \
  || fail 'the refused PI_CTL_PIDNS value was not named'
grep -Fq "'of'" "$ROOT/pane-bad.out" \
  || fail 'the refused PI_CTL_PIDNS value was not shown'
# The pane's OWN enum arm must refuse too, not only the toml projection: under the
# legacy configuration source the projection is not consulted, and only the pane
# case statement stands between a typo and the sandbox boundary. This arm fails
# via shell fail() (not TAP), which is what the any-nonzero mutation policy sees.
if env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" AGCTL_CONTROLLER_CONFIG_SOURCE=legacy PI_CTL_PIDNS=of \
    PI_CTL_TEST_PI_ARGV="$PI_ARGV" PI_CTL_TEST_PI_KEYS="$PI_KEYS" \
    PI_CTL_TEST_LOCK_PATH="$STATE_ROOT/locks/bad-legacy.lock" \
    "$PANE_SCRIPT" bad opendesign_volker "$CONFIG_MODEL" high \
      "$fresh_id" "$STATE_ROOT" "$PRIME" "$BIN/pi" "$ROOT/sessions" \
      "$CONTROLLER_DIR/pi-pidns-extension.js" "$CONTROLLER_DIR/pi-ctl/extension.mjs" \
      "$CONTROLLER_DIR/pi-pidns-bash" vbpub-bad > "$ROOT/pane-bad-legacy.out" 2>&1; then
  fail 'the legacy pane path accepted a mistyped PI_CTL_PIDNS instead of refusing'
fi
grep -Fq 'PI_CTL_PIDNS=of; use on or off' "$ROOT/pane-bad-legacy.out" \
  || fail 'the legacy pane path did not refuse the mistyped PI_CTL_PIDNS itself'
if grep -aFq 'test-volker-secret-marker' "$PI_ARGV" "$ROOT/pane.out"; then fail 'volker key appeared in pi argv or output'; fi
if grep -aFq 'test-github2-secret-marker' "$PI_ARGV" "$ROOT/pane.out"; then fail 'github2 key appeared in pi argv or output'; fi

lock_file=$STATE_ROOT/locks/hostobs.lock
lock_inode=$(stat -c '%d:%i' "$lock_file")
[[ $(stat -c '%a' "$lock_file") == 600 ]] || fail 'pane lock file is not private'
: > "$PI_ARGV"
ready_fifo=$ROOT/lock-ready.fifo
release_fifo=$ROOT/lock-release.fifo
mkfifo "$ready_fifo" "$release_fifo"
(
  exec {holder_fd}>>"$lock_file"
  if flock -n "$holder_fd"; then holder_result=held; else holder_result=failed; fi
  printf '%s\n' "$holder_result" > "$ready_fifo"
  IFS= read -r release_token < "$release_fifo"
  [[ $holder_result == held && $release_token == release ]]
) &
holder_pid=$!
IFS= read -r holder_result < "$ready_fifo"
: > "$TMUX_ARGV"
: > "$TMUX_LAUNCH"
if run_launcher --new-window hostobs > "$ROOT/lock.out" 2>&1; then fail 'launcher accepted a live kernel session lock'; fi
grep -Fq 'already has a live session lock' "$ROOT/lock.out" || fail 'launcher did not explain the live lock refusal'
[[ ! -s $TMUX_ARGV ]] || fail 'launcher reached tmux despite a live flock'
if run_pane opendesign_github2 > "$ROOT/contended-pane.out" 2>&1; then
  contention_status=0
else
  contention_status=$?
fi
printf 'release\n' > "$release_fifo"
if wait "$holder_pid"; then holder_status=0; else holder_status=$?; fi
[[ $holder_result == held && $holder_status == 0 ]] || fail 'test-owned holder did not acquire and release the flock normally'
[[ $contention_status != 0 ]] || fail 'pane started pi while another process held the role flock'
grep -Fq 'already has a live session lock' "$ROOT/contended-pane.out" \
  || fail 'pane did not explain the live flock refusal'
[[ ! -s $PI_ARGV ]] || fail 'pane reached pi despite a live flock'
[[ $(stat -c '%d:%i' "$lock_file") == "$lock_inode" ]] || fail 'the persistent lock file inode was replaced'
flock -n "$lock_file" true || fail 'pi exit did not release its kernel session lock'

lock_target=$ROOT/lock-target
printf 'lock target\n' > "$lock_target"
symlink_lock_root=$ROOT/symlink-lock-root
mkdir -p "$symlink_lock_root/locks"
ln -s "$lock_target" "$symlink_lock_root/locks/symlink-role.lock"
if run_pane opendesign_volker symlink-role "$symlink_lock_root" > "$ROOT/symlink-lock.out" 2>&1; then fail 'pane accepted a symlink lock path'; fi
grep -Fq 'regular, non-symlink file' "$ROOT/symlink-lock.out" || fail 'pane did not refuse a symlink lock path clearly'
[[ $(<"$lock_target") == 'lock target' ]] || fail 'symlink lock refusal changed its target'

nonregular_lock_root=$ROOT/nonregular-lock-root
mkdir -p "$nonregular_lock_root/locks/symlink-role.lock"
if run_pane opendesign_volker symlink-role "$nonregular_lock_root" > "$ROOT/nonregular-lock.out" 2>&1; then fail 'pane accepted a non-regular lock path'; fi
grep -Fq 'regular, non-symlink file' "$ROOT/nonregular-lock.out" || fail 'pane did not refuse a non-regular lock path clearly'
[[ $(stat -c '%d:%i' "$lock_file") == "$lock_inode" ]] || fail 'the lock inode changed during refusal checks'

run_pane opendesign_github2 > "$ROOT/pane.out" 2>&1
[[ $(<"$PI_KEYS") == $'VOLKER=unset\nGITHUB2=present' ]] || fail 'github2 launch did not export only the github2 key'
if grep -aFq 'test-volker-secret-marker' "$PI_ARGV" "$ROOT/pane.out"; then fail 'volker key appeared in github2 pi argv or output'; fi
if grep -aFq 'test-github2-secret-marker' "$PI_ARGV" "$ROOT/pane.out"; then fail 'github2 key appeared in pi argv or output'; fi

# BLOCKING 1 (review #2): a DIRECT (--ignore-tmux) launch must NOT publish ownership before the
# harness starts. Existing registration row + Pi pointer are snapshotted; a child that dies before
# readiness leaves both byte-for-byte unchanged and exits 2; a child that acknowledges readiness
# DOES register the new session and update the pointer, after the ack.
DIR_ROOT=$ROOT/state-direct
mkdir -p "$DIR_ROOT/sessions/vbpub-direct" "$DIR_ROOT/sessions/direct" "$DIR_ROOT/direct" "$DIR_ROOT/locks"
printf 'state\n' > "$DIR_ROOT/direct/STATE.md"
printf 'direct\told-direct\n' > "$DIR_ROOT/sessions/index.tsv"
mkdir -p "$ROOT/sessions"
printf 'vbpub-direct-old\n' > "$DIR_ROOT/sessions/direct.session"
cp "$DIR_ROOT/sessions/index.tsv" "$ROOT/index.direct.before"
cp "$DIR_ROOT/sessions/direct.session" "$ROOT/pointer.direct.before"
run_direct() {
  env -i HOME="$HOME_DIR" PATH="$PATH_VALUE" PI_CTL_ROOT="$DIR_ROOT" \
    PI_CTL_STATE_ROOT="$DIR_ROOT" PI_CTL_CWD="$WORK_DIR" PI_CTL_PRIME="$prime_missing_ok" \
    PI_CTL_BIN="$BIN/pi" PI_CTL_SESSION_DIR="$ROOT/sessions" \
    PI_CTL_STARTUP_TIMEOUT_SECONDS=1 PI_CTL_PIDNS=off PI_CTL_TEST_PI_ARGV="$PI_ARGV" \
    PI_CTL_TEST_PI_KEYS="$PI_KEYS" PI_CTL_TEST_LOCK_PATH="$DIR_ROOT/locks/direct.lock" \
    PI_CTL_TEST_PI_READY="$1" bash "$LAUNCHER" --fresh --ignore-tmux direct
}
prime_missing_ok=$DIR_ROOT/direct/PRIME.md
printf 'DIRECT-PRIME\n' > "$prime_missing_ok"
: > "$DIR_ROOT/direct/STATE.md"
rc=0; out=$(run_direct fail 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "direct launch whose child failed before readiness exited $rc (want 2): $out"
grep -q 'registration not committed' <<<"$out" || fail "direct never-ready launch did not say it withheld registration: $out"
cmp -s "$ROOT/index.direct.before" "$DIR_ROOT/sessions/index.tsv" || fail 'direct never-ready launch changed sessions/index.tsv (ownership published before harness start)'
cmp -s "$ROOT/pointer.direct.before" "$DIR_ROOT/sessions/direct.session" || fail 'direct never-ready launch changed the Pi .session pointer'
rc=0; out=$(run_direct ready 2>&1) || rc=$?
[[ $rc -eq 0 ]] || fail "direct ready launch exited $rc (want 0): $out"
grep -q $'^direct\tvbpub-direct-' "$DIR_ROOT/sessions/index.tsv" || fail 'direct launch that acknowledged readiness did not register: '"$(cat "$DIR_ROOT/sessions/index.tsv")"
grep -q '^vbpub-direct-' "$DIR_ROOT/sessions/direct.session" || fail 'direct ready launch did not update the Pi pointer'
# Finding 4: the direct ready launch prints the ordered receipts (process-started, session-ready
# bound to the launch generation, registration-committed) and never claims a paste (no composer).
grep -q '^receipt: process-started topic=direct pane=- mode=direct session_id=vbpub-direct-' <<<"$out" || fail "direct launch printed no process-started receipt: $out"
grep -q '^receipt: session-ready topic=direct pane=- session_id=vbpub-direct-' <<<"$out" || fail "direct launch printed no generation-bound session-ready receipt: $out"
grep -q '^receipt: registration-committed topic=direct session_id=vbpub-direct-' <<<"$out" || fail "direct launch printed no registration-committed receipt: $out"
ps_line=$(grep -n '^receipt: process-started' <<<"$out" | cut -d: -f1)
sr_line=$(grep -n '^receipt: session-ready' <<<"$out" | cut -d: -f1)
rc_line=$(grep -n '^receipt: registration-committed' <<<"$out" | cut -d: -f1)
(( ps_line < sr_line && sr_line < rc_line )) || fail "direct launch receipts out of order: process=$ps_line ready=$sr_line commit=$rc_line"
grep -q '^receipt: seed-' <<<"$out" && fail 'direct launch claimed a seed receipt without a composer probe (--prose-from is refused with --ignore-tmux)'

# CTL-237 parity: --prose-from with NO topic refuses loudly naming --topic, before any prep.
rc=0; out=$(run_launcher --fresh --print-command --prose-from old-session-id 2>&1) || rc=$?
[[ $rc -eq 2 ]] || fail "--prose-from without a topic exited $rc (want 2): $out"
grep -q -- '--prose-from requires a topic' <<<"$out" || fail "pi no-topic prose refusal did not name what is missing: $out"
grep -q -- '--prose-from old-session-id' <<<"$out" || fail "pi no-topic prose refusal did not name the correct invocation: $out"
node --test --test-timeout=180000 --test-force-exit --test-reporter=tap "$CONTROLLER_DIR/pi-ctl/test-core.mjs"
echo 'PASS pi controller harness tests'
