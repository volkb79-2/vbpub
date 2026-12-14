#!/usr/bin/env bash
# Start (or re-steer) the Codex TUI in a tmux window and paste the brief into it.
# Usage: codex-tmux.sh <window-name> <workdir> <brief-file> [model]
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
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
# Exit codes: 0 launched and the brief was pasted; 2 bad arguments (usage), missing brief, or tmux
# not available / not inside a tmux session; 3 the TUI never showed its composer within 60 s (or
# asked to sign in). A missing brief in the transcript is a WARN, not a failure: the pane is open
# and can be steered manually.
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
**)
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
sleep 5
# The paste is not a receipt: the dialog above eats keystrokes, so confirm the brief actually
# reached the transcript before claiming success. A missing first line = nothing was sent.
probe=$(head -c 60 "$brief" | tr '\n' ' ')
if ! tmux capture-pane -p -t "$pane" 2>/dev/null | grep -Fq -- "${probe:0:25}"; then
  echo "WARN the brief's opening line was not found in the transcript; steering it manually may be needed" >&2
fi
printf '%s\n' "$pane"
echo "launched: CODEX_HOME=$codex_home model=$model pane=$pane" >&2
