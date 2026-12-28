#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
# Relaunch a harness in an EXISTING pane under a DIFFERENT route (AGC-20, want 2 + want 3).
#
# Usage: route-relaunch.sh <pane> [--provider P] [--model M] [--thinking T] [--agent-dir PATH]
#                         [--quit /exit] <role>
#
# --agent-dir PATH  the pi AGENT DIRECTORY this relaunch selects (AGC-32). A SUBSCRIPTION
#                   account is chosen by that path and by nothing else, so a route whose
#                   credential source is an `auth_home` cannot be relaunched without it. It is
#                   forwarded to pi-ctl-launch.sh, which puts it in the PANE's environment.
#
# Why this exists, and why it is not a flag on `ctl restart`. AGC-20's remaining want reads like
# "make `ctl restart` pass the route through", and that CANNOT work: `ctl restart` dispatches to
# the resume helpers, which TYPE A SLASH-COMMAND into an already-running harness (`/compact`,
# `/new`, `/clear`). A `/new` starts a fresh session INSIDE THE SAME pi PROCESS, so the account,
# model and effort stay whatever that process was started with. A slash-command cannot change
# them. Changing the route needs a full harness RELAUNCH in the same pane -- which is exactly
# `pi-ctl-launch.sh --pane %N` (AGC-22's capability, routed by AGC-20's `--provider/--model/
# --thinking`).
#
# THE ORDER IS THE WHOLE PROBLEM, and it is why this is a script rather than three commands a
# caller assembles:
#   1. ASK the running session to exit.
#   2. WAIT for the pane to go DEAD -- bounded, and a timeout FAILS.
#   3. RELAUNCH with the new route into that same pane.
# `pi-ctl-launch.sh --pane` refuses a LIVE pane (`pane_dead=0`, pi-ctl-launch.sh:328-335), which
# is correct -- replacing a working session's pane would destroy state nobody asked to lose. So a
# caller that skipped step 2 does not get a subtle bug: it gets a refusal. The danger runs the
# OTHER way, and is what this script exists to prevent: a helper that KILLS a session to make
# step 2 pass. A limit-driven self-restart must not kill a working session, so the exit in step 1
# is always a REQUEST (`/quit` typed at an idle prompt), and a harness that does not exit is
# reported rather than killed.
#
# Exit codes: 0 relaunched; 2 bad arguments or a pane that does not exist; 3 the session did not
# exit within the bound (NOTHING was relaunched, and the session is left running); 4 the pane
# never went dead after the harness exited; 5 the relaunch itself failed.
# NEVER kills: this script has no `kill` in any path, deliberately.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
# shellcheck source=lib.sh
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"
# `resume-lib.sh` owns the ONE tmux wrapper (A6): it honours CONTROLLER_TMUX_SOCKET, so this
# script reaches the SAME server the caller preflighted. A bare `tmux` call would resolve against
# whatever server the environment selected, which is how a helper once typed into the wrong pane.
# shellcheck source=resume-lib.sh
# shellcheck disable=SC1091
source "$SCRIPT_DIR/resume-lib.sh"

fail() { printf 'route-relaunch: %s\n' "$*" >&2; exit "${2:-2}"; }

pane=''
route_args=()
role=''
# The harness's OWN exit verb. Default `/quit` keeps the pi path byte-identical; a claude
# relaunch passes `--quit /exit`. Validated as a slash-command so a caller cannot pass a shell
# line that a later `send-keys` would run as text at a prompt.
quit_verb='/quit'
while (($#)); do
  case $1 in
    --provider|--model|--thinking|--agent-dir)
      (($# >= 2)) || fail "$1 needs a value"
      route_args+=("$1" "$2"); shift ;;
    --provider=*|--model=*|--thinking=*|--agent-dir=*) route_args+=("$1") ;;
    --quit)
      # The EXIT VERB is the harness's own: pi's `/quit` and claude's `/exit` are different
      # commands, and a caller that launched a claude pane with pi's verb would type a literal
      # string into the wrong program. Named by the caller (or by ctl-relaunch.py's helper)
      # rather than guessed from the pane's current process, because an EXITED harness's
      # command is no longer evidence of which harness it was.
      (($# >= 2)) || fail '--quit needs the exit verb to type (e.g. /quit or /exit)'
      quit_verb=$2; shift ;;
    --quit=*) quit_verb=${1#--quit=} ;;
    --*) fail "unknown option: $1" ;;
    *) if [[ -z $pane ]]; then pane=$1; elif [[ -z $role ]]; then role=$1; else fail "unexpected argument: $1"; fi ;;
  esac
  shift
done

[[ -n $pane ]] || fail 'usage: route-relaunch.sh <pane> [--provider P --model M --thinking T] <role>'
[[ $pane =~ ^%[0-9]+$ ]] || fail "the pane must be a tmux pane id of the form %N, not '$pane'"
[[ -n $role ]] || fail 'the role name is required: it decides the session, the lock, and the prime file'

# The seams a test drives. Every external effect is behind one of these, so the ORDER can be
# proved without tmux, a harness, a credential or an operator pane.
# The READER is defined before its first use: shellcheck's SC2218 catches the reverse, and
# `poll` below would have been empty on the first run (a `sleep ''` is an error, so the script
# would have died at its first poll rather than at a clear refusal).
route_relaunch_seam() {
  local v=ROUTE_RELAUNCH_$1
  printf '%s' "${!v:-$2}"
}
route_relaunch_tmux() { tmux "$@"; }
ask_exit_tries=$(route_relaunch_seam ASK_EXIT_TRIES 30)
dead_tries=$(route_relaunch_seam DEAD_TRIES 120)
poll=$(route_relaunch_seam POLL 1)

say() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }

# --- step 1: ASK the session to exit. A REQUEST, never a signal. ---------------------------
# `/quit` is pi's own exit verb. It is typed into an idle prompt; a pane that is mid-turn is
# given time to settle first, because typing over a running turn is how a steer becomes an
# accidental command (the measured hazard behind ctl-send's guard).
[[ $quit_verb =~ ^/[a-z][a-z0-9-]{0,15}$ ]] || fail "the exit verb must be a slash command like /quit, not '$quit_verb'"
say "asking the session in $pane to exit with $quit_verb"
quit_sent=0
for (( attempt = 0; attempt < ask_exit_tries; attempt++ )); do
  if route_relaunch_tmux send-keys -t "$pane" "$quit_verb" Enter 2>/dev/null; then
    quit_sent=1
    break
  fi
  sleep "$poll"
done
(( quit_sent )) || fail "could not type $quit_verb into $pane (the pane may not exist)" 2

# --- step 2: WAIT for the pane to go DEAD, bounded. -------------------------------------
# `pane_dead` is the tmux server's own answer, not this script's opinion: with remain-on-exit the
# window stays and the flag flips when its child exits. Waiting on THAT is what makes step 3 safe.
say "waiting for $pane to go dead"
dead=0
for (( attempt = 0; attempt < dead_tries; attempt++ )); do
  state=$(route_relaunch_tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || state=''
  [[ -n $state ]] || fail "no such tmux pane: $pane" 2
  # CTL-239: the pane-died hook respawns a live shell within one tmux tick, so pane_dead=1 is
  # transient and a poll can miss it; the @vbpub_harness_exited=1 marker is the durable exit evidence.
  if [[ $state == 1 ]]; then dead=1; break; fi
  marker=$(route_relaunch_tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) || marker=''
  if [[ $marker == 1 ]]; then dead=1; break; fi
  sleep "$poll"
done
(( dead )) || {
  # The session did not exit. NOTHING is relaunched (a relaunch would be refused by the launcher,
  # and killing to make it pass is exactly what this script refuses to do), and the session is
  # left running so an operator can see it and decide.
  say "$pane is still alive after ${dead_tries} checks; nothing was relaunched and the session is left running"
  exit 3
}

# --- step 3: RELAUNCH into the same pane with the new route. ---------------------------------
# The launcher is a SEAM, not a hard-coded sibling: it is a program this script CALLS, so a test
# has to be able to stand in for it. Resolved by the seam first and by its real path second --
# the default is the real one, so production behaviour is unchanged by the seam's existence.
launcher=$(route_relaunch_seam LAUNCHER "$SCRIPT_DIR/pi-ctl-launch.sh")
say "pane $pane is dead; relaunching role '$role' there${route_args[0]:+ with a named route}"
if ! "$launcher" --pane "$pane" "${route_args[@]}" "$role"; then
  fail "the relaunch of '$role' in $pane failed; the pane is dead and NOT running a harness" 5
fi
say "relaunched '$role' in $pane"
exit 0
