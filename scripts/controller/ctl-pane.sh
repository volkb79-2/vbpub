#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# One harness-neutral send/read contract over the tmux panes every harness already
# runs in (AGC-19).
#
# Usage:
#   ctl-pane.sh send <pane> <file>      paste a file's text into a pane and press Enter
#   ctl-pane.sh send-text <pane> <text> the same, for a short inline steer
#   ctl-pane.sh read <pane>             print the pane's visible screen, verbatim
#   ctl-pane.sh wait-idle <pane> [SECS] wait until the pane's screen stops changing
#   ctl-pane.sh exists <pane>           exit 0 if the pane exists and is not dead
#
# WHY THIS EXISTS. Session steering works today for exactly one harness at a time:
# `ctl send` writes a peer envelope into a pi extension's inbox, `ctl steer` is
# `codex-tmux.sh --steer`, and a Claude self-compaction is the one-off
# `h-claude-compact.sh`. Those are three mechanisms for one operation, and the
# operator's worked example -- compact myself and resume -- is the Claude one,
# which no other harness can use. This is the READ and WRITE half they share:
#
#   * the mechanism is tmux, which every harness here already runs under;
#   * the pane is ALWAYS named explicitly, never inferred from a cursor position,
#     so a caller cannot steer the wrong window by being in the wrong place;
#   * a missing or dead pane is a LOUD failure (exit 2), never a silent no-op;
#   * this is NOT a message bus. There is no queue, no delivery receipt beyond
#     what tmux itself can prove, and no retry loop.
#
# WHAT IT DOES NOT DO, said here so no caller assumes it:
#   * `send` does not prove the harness SUBMITTED the text. A busy Codex pane can
#     hold a paste in its composer indefinitely (codex-tmux.sh's header measured
#     20+ minutes), and this contract does not pretend to know. A caller that
#     needs a receipt uses `read` afterwards and decides for itself; the harness
#     specific scripts keep their stricter checks.
#   * `read` returns the VISIBLE screen, not a scrollback history.
#
# Exit codes: 0 success; 2 usage, a missing/dead pane, or an unreadable file.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 2
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # lib.sh is linted separately; the source path is resolved at runtime.
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac

# The two cadences `wait-idle` runs on are CONFIGURATION: they load from
# `.env.controller` the same way every other estate knob does, so no literal here
# can drift from the operand every command reads. `:?` rather than `:-` after the
# load, because a key MISSING from the shipped defaults is estate drift and a
# silent built-in fallback would hide it.
controller_load_config || exit 2
CTL_PANE_IDLE_SECONDS=${CTL_PANE_IDLE_SECONDS:?CTL_PANE_IDLE_SECONDS is not set: it comes from scripts/controller/.env.controller (seconds, 120 in the shipped default)}
CTL_PANE_POLL_SECONDS=${CTL_PANE_POLL_SECONDS:?CTL_PANE_POLL_SECONDS is not set: it comes from scripts/controller/.env.controller (seconds, 5 in the shipped default)}

usage() {
  echo "usage: $0 <send|send-text|read|wait-idle|exists> <pane> [file|text|SECS]" >&2
  exit 2
}

# EVERY command needs a pane, and it is checked the same way: `list-panes` answers
# for a session, a window and a pane target alike, so a typo is refused before any
# text is pasted -- not after, where it would have gone into whatever tmux chose.
pane_target_ok() {
  local pane=$1
  [[ -n $pane ]] || { echo "ctl-pane: a pane target is required" >&2; return 2; }
  tmux list-panes -t "$pane" >/dev/null 2>&1 || {
    echo "ctl-pane: no such pane: $pane" >&2
    echo '  name the pane explicitly (tmux list-panes -a -F "#{pane_id} #{pane_title}")' >&2
    return 2
  }
  # A pane whose process has exited still EXISTS and still accepts keystrokes into
  # a dead shell. That is the failure this refuses: text typed there is lost while
  # the command reports success.
  if [[ $(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) == 1 ]]; then
    echo "ctl-pane: the pane's process has exited: $pane" >&2
    return 2
  fi
  # CTL-239: a controller pane whose harness exited respawns a LIVE SHELL (pane-died hook), so
  # pane_dead=0 again -- but the harness is gone. @vbpub_harness_exited=1 is the durable exit
  # evidence; steering the returned shell would lose the text just the same.
  if [[ $(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) == 1 ]]; then
    echo "ctl-pane: the pane's harness has exited (it returned to a shell): $pane" >&2
    return 2
  fi
  return 0
}

pane_screen() {
  # `-p` prints to stdout; `-J` joins wrapped lines so a wrapped URL or path does
  # not read as two lines. NOT `-e`: escape sequences in a caller's comparison
  # would make two identical screens compare unequal.
  tmux capture-pane -p -J -t "$1" 2>/dev/null
}

cmd_send_text() {
  local pane=$1 text=$2
  pane_target_ok "$pane" || return 2
  # A private buffer name: two controllers steering different panes at the same
  # moment must not overwrite each other's paste. `$$` is this process, and the
  # buffer is deleted as soon as it is pasted.
  if ! tmux load-buffer -b "ctl-pane-$$" - <<< "$text"; then
    echo "ctl-pane: could not stage the text for $pane" >&2
    return 2
  fi
  # `-p` pastes in bracketed mode, which is what keeps a multi-line steer from
  # submitting itself line by line -- the harness's composer receives one paste.
  tmux paste-buffer -b "ctl-pane-$$" -t "$pane" -p || {
    tmux delete-buffer -b "ctl-pane-$$" 2>/dev/null || true
    echo "ctl-pane: could not paste into $pane" >&2
    return 2
  }
  tmux delete-buffer -b "ctl-pane-$$" 2>/dev/null || true
  # Enter submits. NOT `C-m` and not a literal newline: both are interpreted by
  # some harness composers as an editing key rather than a submit.
  tmux send-keys -t "$pane" Enter || { echo "ctl-pane: could not send Enter to $pane" >&2; return 2; }
  return 0
}

cmd_send() {
  local pane=$1 file=$2 text
  [[ -n $file ]] || usage
  [[ -r $file ]] || { echo "ctl-pane: unreadable file: $file" >&2; return 2; }
  # Read ONCE into a variable rather than letting tmux read the file: the text that
  # is staged and the text that is pasted are then provably the same read, and a
  # file edited between the two steps cannot produce a half-old paste.
  text=$(<"$file") || { echo "ctl-pane: cannot read $file" >&2; return 2; }
  cmd_send_text "$pane" "$text"
}

cmd_read() {
  local pane=$1 screen
  pane_target_ok "$pane" || return 2
  screen=$(pane_screen "$pane") || { echo "ctl-pane: cannot capture $pane" >&2; return 2; }
  printf '%s\n' "$screen"
}

cmd_wait_idle() {
  # "Idle" is the only definition this layer can honestly own: the visible screen
  # has not changed for one poll interval. It is NOT "the harness finished";
  # a pane showing a spinner-free prompt that is still working looks identical.
  #
  # The two cadences are CONFIGURATION, not literals in this file: they come from
  # `.env.controller` like every other estate knob, and a missing one is a loud
  # refusal naming the file rather than a silent built-in default (the
  # config-centralization rule; AGC-19 shipped these as inline fallbacks and the
  # suite lane caught it).
  local pane=$1 limit=${2:-$CTL_PANE_IDLE_SECONDS} last='' current='' waited=0
  [[ $limit =~ ^[0-9]+$ ]] || { echo "ctl-pane: SECS must be a whole number of seconds (got '$limit')" >&2; return 2; }
  pane_target_ok "$pane" || return 2
  while (( waited < limit )); do
    current=$(pane_screen "$pane") || { echo "ctl-pane: cannot capture $pane" >&2; return 2; }
    if [[ -n $last && $current == "$last" ]]; then
      return 0
    fi
    last=$current
    sleep "$CTL_PANE_POLL_SECONDS"
    waited=$(( waited + CTL_PANE_POLL_SECONDS ))
  done
  echo "ctl-pane: $pane did not go idle within ${limit}s" >&2
  echo '  it may still be working; re-read the pane instead of assuming it finished' >&2
  return 2
}

verb=${1:-}
shift || true
case $verb in
  send | send-text | read | wait-idle | exists)
    pane=${1:-}
    [[ -n $pane ]] || usage
    shift || true
    ;;
  *) usage ;;
esac
case $verb in
  send) cmd_send "$pane" "${1:-}" ;;
  send-text) cmd_send_text "$pane" "${1:-}" ;;
  read) cmd_read "$pane" ;;
  wait-idle) cmd_wait_idle "$pane" "${1:-}" ;;
  exists) pane_target_ok "$pane" ;;
esac
