#!/usr/bin/env bash
# Start (or re-steer) the Codex TUI in a tmux window and paste the brief into it.
# Usage: codex-tmux.sh <window-name> <workdir> <brief-file> [model]
#        codex-tmux.sh --steer <pane> <file>       (deliver into a running pane, with a receipt)
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# ── the delivery receipt (CTL-124) ───────────────────────────────────────────────
# A steer pasted into a BUSY codex pane can sit UNSUBMITTED in the composer for 20+ minutes while
# the launcher prints success; codex takes text mid-turn only via Tab. The receipt must come from
# the pane's OWN state: the transcript and the composer render identical text, so grepping for the
# brief's opening decides nothing. The three tells are the peer's measurement, not invented here:
#   'tab to queue message'      -> UNSENT  (still in the composer)
#   'Queued follow-up inputs'   -> QUEUED  (submitted, will be delivered)
#   neither + EMPTY composer    -> SENT
codex_composer_text() { # $1 = pane; prints the composer's prompt text (empty when idle)
  local frame
  frame=$(tmux capture-pane -p -t "$1" 2>/dev/null) || return 1
  # MEASURED SHAPE (codex 0.169.1, lab 2026-12-14): the composer is the LAST row whose first
  # non-blank character is `›` - it is a ONE-ROW prompt line, not a bordered │ box. Its text is
  # what follows the `›`; continuation rows (soft-wrapped pastes) follow it with no marker.
  # Whatever appears earlier with the same text is the transcript, which is precisely why the
  # old "grep the brief's first 25 chars" probe decided nothing.
  awk '
    { if (match($0, /›/)) { last = NR; keep[NR] = $0 } }
    END {
      if (!last) exit 1
      line = keep[last]
      sub(/.*›/, "", line)
      gsub(/^[ \t]+/, "", line)
      gsub(/[ \t]+$/, "", line)
      print line
      for (i = last + 1; i <= NR; i++) {
        if (!(i in keep)) { if (i <= NR) print ""; break }
        print ""
      }
    }
  ' <<<"$frame" | sed -e '/^$/d' | paste -sd' ' - | sed -E 's/[[:space:]]{2,}/ /g'
}

codex_wait_receipt() { # $1 = pane, $2 = seconds (<=0 = a single observation), $3 = 1 to allow one Tab retry
  # MEASURED (codex 0.169.1, lab 2026-12-14) - the receipt is a SUBMISSION tell, not the composer:
  #   * after Enter the submitted text STAYS in the composer for the WHOLE turn (measured: it cleared
  #     only when the reply landed, ~35 s), so "text is present" proves nothing either way;
  #   * a turn that is starting shows `Waiting for startup  . esc cancel`;
  #   * a running turn, or a mid-turn paste, shows `tab to queue message` / `Queued follow-up inputs`.
  # The old 25-character grep could not tell a committed message from an unsent one - which is how a
  # steer sat unsent for 20+ minutes while the launcher printed STEERED.
  local pane=$1 deadline=$2 retried=0 state end
  (( deadline > 0 )) && end=$((SECONDS + deadline))
  while :; do
    if ! state=$(tmux capture-pane -p -t "$pane" 2>/dev/null); then
      (( deadline <= 0 )) && { printf 'UNREADABLE\n'; return 1; }
      sleep 2; continue
    fi
    case $state in
      *'Waiting for startup'*|*'Wat ing for startup'*) printf 'SUBMITTED\n'; return 0 ;;
      *'Queued follow-up inputs'*) printf 'QUEUED\n'; return 0 ;;
      *'esc to interrupt'*) printf 'SUBMITTED\n'; return 0 ;;
    esac
    # None of the submission tells. codex queues a mid-turn message only via Tab; send it ONCE,
    # then keep polling. deadline<=0 means one observation only (a caller that knows it is busy).
    if (( $3 )) && (( ! retried )) && grep -q 'tab to queue message' <<<"$state"; then
      tmux send-keys -t "$pane" Tab; retried=1
    fi
    (( deadline <= 0 )) && { printf 'UNSENT\n'; return 1; }
    (( SECONDS < end )) || break
    sleep 2
  done
  printf 'UNSENT\n'; return 1
}

steer_verb() {
  pane=${1:-} text=${2:-}
  [[ -n $pane && -n $text ]] || { echo "usage: ${0##*/} --steer <pane> <file>" >&2; exit 2; }
  [[ -r $text ]] || { echo "ERROR steer file unreadable: $text" >&2; exit 2; }
  tmux list-panes -t "$pane" >/dev/null 2>&1 || { echo "ERROR no such pane: $pane" >&2; exit 2; }
  [[ $(tmux display-message -p -t "$pane" '#{pane_dead}') == 1 ]] && {
    echo "ERROR pane $pane is dead; restart the harness in it before steering" >&2; exit 2; }
  # CTL-239: a pane whose harness exited respawns a live shell (pane-died hook), so steer would
  # paste into a bash prompt; @vbpub_harness_exited=1 is the durable exit evidence.
  [[ $(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) == 1 ]] && {
    echo "ERROR pane $pane's harness has exited (the pane returned to a shell); restart the harness in it before steering" >&2; exit 2; }
  tmux load-buffer -b "steer-$$" "$text"
  tmux paste-buffer -b "steer-$$" -t "$pane" -p
  tmux delete-buffer -b "steer-$$" 2>/dev/null || true
  sleep 1
  tmux send-keys -t "$pane" Enter
  receipt=$(codex_wait_receipt "$pane" "${CTL_CODEX_SENT_SECONDS:?CTL_CODEX_SENT_SECONDS is not configured (see .env.controller)}" 1) || true
  case $receipt in
    SUBMITTED|QUEUED|SENT) printf '%s\n' "$receipt"; exit 0 ;;
    *)
      echo "ERROR the steer is still UNSENT in $pane's composer after ${CTL_CODEX_SENT_SECONDS:?unset}s" >&2
      echo "ERROR codex queues mid-turn only via Tab and that did not take; read: tmux capture-pane -p -t $pane" >&2
      exit 4 ;;
  esac
}

# The steer verb is handled BEFORE any launch setup: it needs no window, workdir, brief or account.
if [[ ${1:-} == --steer ]]; then
  shift
  steer_verb "$@"
fi
# codex-tmux.sh <window-name> <workdir> <brief-file> [--model M]
# Launch INTERACTIVE codex in a NEW tmux window and deliver the brief as its first message.
# Why interactive: a `codex exec` run is one-shot -- steering it later means resuming the session
# (and `codex exec resume` INHERITS the configured model unless -m is passed, measured 2026-12-11:
# a resume announced gpt-6-luna against a sol-medium brief and had to be killed). In a pane the same
# session can be READ (`tmux capture-pane -p -t PANE`) and STEERED (`tmux load-buffer` + `paste-buffer`
# + `send-keys Enter`) at any time, with no session bookkeeping.
# Prints the pane id on stdout. The window stays open (--keep is implicit); close it with
# `tmux kill-window -t PANE` once the agent has reported, or leave it for inspection.
#
# Exit codes: 0 the brief was DELIVERED (receipt SENT or QUEUED — see below); 2 bad arguments
# (usage), missing brief, or tmux not available / not inside a tmux session; 3 the TUI never showed
# its composer within 60 s (or asked to sign in); 4 the text is still UNSENT in the composer (codex
# queues mid-turn only via Tab and the retry did not take) — the pane is left readable.
# CTL-124: a paste is NOT a receipt. Until 2026-12-14 a steer printed success and could sit unsubmitted
# in the composer for 20+ min; the receipt is now the composer's own state, polled for
# CTL_CODEX_SENT_SECONDS (default 30).
name=${1:-}; workdir=${2:-}; brief=${3:-}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_load_config || exit 2
model=${4:-${CTL_MODEL_WINDOW_OPENAI:?CTL_MODEL_WINDOW_OPENAI is not configured (see .env.controller)}}
# NEVER inherit the ambient CODEX_HOME: the default-homed codex here is a different, rate-limited
# ChatGPT account (measured 2026-12-11: "gpt-6.2-sol is not supported when using Codex with a
# ChatGPT account"). The working account lives in the dedicated home below.
account=${CTL_ACCOUNT_WINDOW_OPENAI:?CTL_ACCOUNT_WINDOW_OPENAI is not configured (see .env.controller)}
# The account label is resolved to a CODEX_HOME by the ONE registry, never hardcoded here.
codex_home=${CODEX_INTERACTIVE_HOME:-$("$SCRIPT_DIR/account-home.py" "codex:$account")} || {
  echo "ERROR unknown account: $account (see model-defaults.json)" >&2; exit 2; }
[[ -n $name && -n $workdir && -n $brief ]] || {
  echo "usage: ${0##*/} <window-name> <workdir> <brief-file> [model]" >&2; exit 2; }
[[ -r $brief ]] || { echo "ERROR brief file unreadable: $brief" >&2; exit 2; }
[[ -d $workdir ]] || { echo "ERROR workdir does not exist: $workdir" >&2; exit 2; }
tmux display-message -p '#{session_name}' >/dev/null 2>&1 || {
  echo "ERROR not inside a tmux session" >&2; exit 2; }
pane=$(tmux new-window -n "$name" -c "$workdir" -P -F '#{pane_id}' \
  "env CODEX_HOME=$codex_home codex -m '$model'") || {
  echo "ERROR tmux new-window failed" >&2; exit 2; }
# AGC-22: the pane outlives its harness. With remain-on-exit the window and its
# pane id SURVIVE codex exiting (tmux keeps the dead pane and its last output
# readable), so the operator can read what happened and a starter can respawn
# in that same pane. Without it the id printed above resolves to nothing the
# moment codex exits (operator, 2026-12-13).
tmux set-option -w -t "$pane" remain-on-exit on 2>/dev/null || {
  echo "ERROR tmux could not set remain-on-exit on $pane; the pane would die with codex" >&2
  tmux kill-pane -t "$pane" 2>/dev/null || true
  exit 2; }
# CTL-239: a harness pane RETURNS TO A LIVE SHELL when codex exits (one contract for every
# harness pane starter). The codex window is new (no previous shell), so the pane returns to the
# configured CTL_PANE_EXIT_SHELL instead of staying a dead corpse; the last output stays readable
# in scrollback. h-claude-job.sh's --detach job pane is NOT a harness pane and keeps remain-on-exit
# only (its output is the job record).
exit_shell=${CTL_PANE_EXIT_SHELL:?CTL_PANE_EXIT_SHELL is not configured (see .env.controller)}
controller_pane_exit_shell_hook "$pane" "$workdir" "$exit_shell" || {
  tmux kill-pane -t "$pane" 2>/dev/null || true
  exit 2; }
# Wait for the composer: the TUI draws a bordered input box; an empty capture or a login/trust
# dialog is NOT ready. Give it 60 s (boot + auth refresh).
ready=0
attempt=0
for _ in $(seq 60); do
  attempt=$((attempt + 1))
  frame=$(tmux capture-pane -p -t "$pane" 2>/dev/null || true)
  case $frame in
    *"trust the contents"*|*"Do you trust"*)
      tmux send-keys -t "$pane" y Enter; sleep 2 ;;
    *"Update available"*)
      # codex 0.174's startup update notice: 1 = update now, 2 = skip, 3 = skip until next version.
      # Never run a global npm install from a probe: Down Down Enter picks "skip until next version".
      tmux send-keys -t "$pane" Down Down Enter; sleep 2 ;;
    *"Switch to gpt-"*|*"rate limit"*)
      # codex 0.174 offers a cheaper model when the plan's limits are near. "Keep current model
      # (never show again)" is the THIRD entry and persists the answer, so the dialog cannot
      # reappear mid-run; picking the second one (Down Enter) was measured to come back on the
      # next prompt and block a pasted brief.
      tmux send-keys -t "$pane" Down Down Enter; sleep 2 ;;
    *"Select login method"*|*"Sign in"*)
      echo "ERROR codex is asking to sign in; authenticate CODEX_HOME=$codex_home first" >&2
      exit 3 ;;
  esac
  if grep -qE '^\s*[│>]\s*$|╭|╰|┌|└|OpenAI Codex' <<<"$frame"; then ready=1; break; fi
  # A dialog this helper does not know by name must not wedge the launch: esc backs out of the
  # known modal shapes, and a composer check follows on the next iteration.
  if grep -qE 'enter select · esc back|esc to cancel' <<<"$frame" && (( attempt > 20 )); then
    tmux send-keys -t "$pane" Escape; sleep 1
  fi
  sleep 1
done
(( ready )) || { echo "ERROR codex TUI did not show its composer within 60 s (pane $pane)" >&2; exit 3; }
tmux load-buffer -b "codex-$$" "$brief"
tmux paste-buffer -b "codex-$$" -t "$pane" -p
tmux delete-buffer -b "codex-$$" 2>/dev/null || true
sleep 1
tmux send-keys -t "$pane" Enter
# CTL-124: the paste is NOT a receipt. A steer pasted into a BUSY codex pane prints STEERED and
# then sits UNSUBMITTED in the composer for 20+ minutes; codex takes text mid-turn only via Tab.
# The receipt must come from the pane's OWN state, and only the composer can tell us (the transcript
# and the composer render identical text, so grepping for the brief's opening proves nothing).
# The three tells are the peer's measurement, not invented here:
#   'tab to queue message'      -> UNSENT (still in the composer)
#   'Queued follow-up inputs'   -> QUEUED  (submitted, will be delivered)
#   neither + EMPTY composer    -> SENT
receipt=$(codex_wait_receipt "$pane" "${CTL_CODEX_SENT_SECONDS:?CTL_CODEX_SENT_SECONDS is not configured (see .env.controller)}" 1) || true
case $receipt in
  SUBMITTED|QUEUED|SENT) ;;
  *)
    echo "ERROR the brief is still UNSENT in $pane's composer after ${CTL_CODEX_SENT_SECONDS:?unset}s" >&2
    echo "ERROR codex queues mid-turn only via Tab and that did not take; read: tmux capture-pane -p -t $pane" >&2
    exit 4 ;;
esac
printf '%s\n' "$pane"
echo "launched: CODEX_HOME=$codex_home model=$model pane=$pane receipt=$receipt" >&2
