#!/usr/bin/env bash
# Start a CLEAN Claude Code session in a pane (the /clear path) and send the successor prompt.
# Usage: clear-resume.sh <tmux-pane-id> <successor-prompt-file> <log-file>
# shellcheck source=lib.sh
# shellcheck disable=SC1091,SC2034,SC2154 # settings and helpers come from the sourced resume-lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# clear-resume.sh <tmux-pane-id> <successor-prompt-file> <log-file>
# CLEAN-SLATE restart of an interactive Claude Code session that runs in a tmux pane: wait until
# the pane is idle, send /clear, wait for the cleared status line, type the successor prompt and
# Enter. /clear ends the session's background work; the default restart that keeps it is
# compact-resume.sh. The session launches this DETACHED (`setsid nohup ... &`, never Bash
# run_in_background), then ends its turn; a controller may also run it on a sub-controller's pane.
# Procedure: AGENTS.md "Successor restart of an interactive session". Proven 5x on 2026-11-24.
#
# Exit codes: 0 clear CONFIRMED and prompt sent; 2 bad arguments, unreadable
# prompt file, unwritable log or no such pane (nothing sent); 3 pane never idle within 30 min
# (nothing sent; an UNRECOGNISED layout counts as not idle and exits 3 - no prompt box, a draft, a
# dialog or a failed capture, so a pane the helper cannot positively read stays untouched);
# 5 the input line never emptied (someone has text there; checked before /clear and
# before the prompt, nothing is typed over it; also the pane still busy 30 min after /clear, prompt
# not sent); 6 a send-keys call failed (nothing more is sent); 7 the per-pane lock (also taken by ctl-keepalive.sh) was
# not obtained within 2 min (nothing sent); **8 `/clear` was never CONFIRMED (the footer never showed
# the cleared marker after the command was accepted), so the successor prompt was NOT sent** - the
# prompt is delivered on a confirmed restart, never on a launch (fixing REVIEW-2026-12-14 finding 7;
# before this, an unconfirmed clear logged a WARN and typed the prompt anyway).
# The reason a pane is not ready is logged once per wait, with the footer.
# Progress goes to <log-file>. Footer markers and the shared idle logic: resume-lib.sh. Test seams (tests/test-clear-resume.sh): CLEAR_RESUME_{POLL,IDLE_TRIES,TYPE_PAUSE,
# FINAL_WAIT,CLEAR_TRIES,LOCK_DIR,LOCK_WAIT}.
RESUME_PREFIX=CLEAR_RESUME
# shellcheck source=resume-lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/resume-lib.sh"
clear_tries=$(seam CLEAR_TRIES 30)
[[ $# -eq 3 ]] || { echo "usage: ${0##*/} <tmux-pane-id> <successor-prompt-file> <log-file>" >&2; exit 2; }
pane=$1; prompt_file=$2; log=$3
check_log
[[ -r $prompt_file ]] || { say "ERROR prompt file unreadable: $prompt_file"; exit 2; }
check_pane
resolve_pane   # the target may be a session name: lock and send on the canonical %pane id
lock_pane      # the keep-alive watcher pings under the same per-pane lock; a held lock is waited for (max 2 min)
say "start pane=$pane prompt=$prompt_file"
idle_or_exit "$idle_tries" 3 "pane never idle within 30 min"
say "pane idle, input empty; sending /clear"
tmux send-keys -t "$pane" '/clear' Enter || { say "ERROR send-keys failed (/clear)"; exit 6; }
ok=0
for _ in $(seq "$clear_tries"); do sleep "$poll"; if foot | grep -qF -- "$CLEARED_MARKER"; then ok=1; break; fi; done
# AN UNCONFIRMED `/clear` MUST NOT BE FOLLOWED BY THE SUCCESSOR PROMPT (REVIEW-2026-12-14
# holistic finding 7). This used to WARN and then send anyway: the prompt is a long instruction
# typed into whatever state the pane is actually in, and if `/clear` did not take, that state is
# the OLD conversation -- a successor brief pasted into the session it was written to replace,
# with the old context still live. The review's rule is that a prompt is delivered on a
# CONFIRMED restart, never on a launch. Measured 2026-12-18: with a stub pane that never shows
# the marker, the old code still issued the prompt send-keys.
#
# Exit 8 is "the pane did not reach the state the next step requires", the same class as exit 5
# (busy after /clear) and 6 (send-keys failed), and it is distinct from 3 (never idle) because
# the pane here DID go idle and accept the command.
if [[ $ok -ne 1 ]]; then
  say "ERROR no '$CLEARED_MARKER' after $clear_tries polls; refusing to send the successor prompt into an UNCONFIRMED restart; footer: $(foot | tr '\n' '|')"
  exit 8
fi
say "clear confirmed ($CLEARED_MARKER)"
sleep "$poll"
idle_or_exit "$idle_tries" 5 "pane busy for 30 min after /clear; prompt NOT sent"
send_text "$(cat -- "$prompt_file")"
sleep "$final_wait"
say "prompt sent; footer: $(foot | tr '\n' '|')"
