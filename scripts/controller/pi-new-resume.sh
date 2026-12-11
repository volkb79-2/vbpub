#!/usr/bin/env bash
# Start a CLEAN pi session in a pane (the /new path) and send the successor prompt.
# Usage: pi-new-resume.sh <tmux-pane-id> <successor-prompt-file> <log-file>
# shellcheck source=lib.sh
# shellcheck disable=SC1091,SC2034,SC2154 # settings and helpers come from the sourced pi-resume-lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# pi-new-resume.sh <tmux-pane-id> <successor-prompt-file> <log-file>
# CLEAN-SLATE restart of an interactive pi session in a tmux pane, the pi parity of
# clear-resume.sh. pi has no /clear: its clean-slate verb is /new, which starts a fresh session and
# leaves the previous one resumable by id. Like /clear, /new ends the session's background work; the
# default restart that keeps it is pi-compact-resume.sh. Launch it DETACHED (`setsid nohup ... &`),
# then end the turn; a controller may also run it on a sub-controller's pane.
# Procedure: AGENTS.md "Successor restart of an interactive session".
#
# Exit codes: 0 prompt sent (a fresh footer not observed within 60 s only logs WARN, matching
# clear-resume.sh); 2 bad arguments, unreadable prompt file, unwritable log or no such pane (nothing
# sent); 3 pane never idle within 30 min (nothing sent; an UNRECOGNISED layout counts as busy, so a
# pane the helper cannot positively read stays untouched); 5 the editor region never emptied
# (someone has text there; checked before /new and before the prompt, nothing is typed over it;
# also the pane still busy 30 min after /new, prompt not sent); 6 a send-keys call failed (nothing
# more is sent); 7 the per-pane lock (also taken by ctl-keepalive.sh and the Claude helpers) was not
# obtained within 2 min (nothing sent). Progress goes to <log-file>. Pane logic and seams:
# pi-resume-lib.sh.
RESUME_PREFIX=PI_NEW
# shellcheck source=pi-resume-lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/pi-resume-lib.sh"
pi_seams
new_tries=$(seam NEW_TRIES 30)
[[ $# -eq 3 ]] || { echo "usage: ${0##*/} <tmux-pane-id> <successor-prompt-file> <log-file>" >&2; exit 2; }
pane=$1; prompt_file=$2; log=$3
check_log
[[ -r $prompt_file ]] || { say "ERROR prompt file unreadable: $prompt_file"; exit 2; }
check_pane
resolve_pane
lock_pane
say "start pane=$pane prompt=$prompt_file"
idle_or_exit "$idle_tries" 3 "pane never idle within 30 min"
say "pane idle, editor empty; sending /new"
tmux send-keys -t "$pane" '/new' Enter || { say "ERROR send-keys failed (/new)"; exit 6; }
freshly=0 confirmed=0
for _ in $(seq "$new_tries"); do
  sleep "$poll"
  pane_state; st=$?
  (( st == 1 )) && continue
  if (( st == 0 )) && pi_is_fresh; then
    freshly=$((freshly + 1))
    (( freshly >= pi_settle )) && { confirmed=1; break; }
  else
    freshly=0
  fi
done
if (( confirmed )); then
  say "new session confirmed (footer $(pi_percent)%)"
else
  say "WARN no fresh footer (0.0% or '?') within 60 s; footer: $(pi_foot_of | tr '\n' '|')"
fi
sleep "$poll"
idle_or_exit "$idle_tries" 5 "pane busy for 30 min after /new; prompt NOT sent"
pi_send_text "$(cat -- "$prompt_file")"
sleep "$final_wait"
say "prompt sent; footer: $(pi_foot_of | tr '\n' '|')"
