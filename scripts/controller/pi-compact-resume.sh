#!/usr/bin/env bash
# Compact a pi session IN PLACE through its pane, then send the successor prompt.
# Usage: pi-compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# shellcheck source=lib.sh
# shellcheck disable=SC1091,SC2034,SC2154 # settings and helpers come from the sourced pi-resume-lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# pi-compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# DEFAULT successor restart of an interactive pi session in a tmux pane, the pi parity of
# compact-resume.sh: wait until the pane is idle, send `/compact <guidance>`, confirm the compaction
# by the context drop in the footer (pi has no SessionStart hook for a bare session, so the footer
# is the receipt), wait until it is idle again, then type the resume prompt and Enter. The session
# is kept as a summary and its background work (monitors, subagents, background shells) survives;
# a clean slate on pi is /new (pi-new-resume.sh). Launch it DETACHED (`setsid nohup ... &`, never
# Bash run_in_background), then end the turn. Procedure: AGENTS.md "Successor restart of an
# interactive session".
#
# Measured on pi 1.8.0 (2026-12-09): the idle TUI is `rule / editor / rule / cwd • name /
# NN.N%/328k (auto)`; the status line is embedded in the top rule. `/compact <instructions>` is a
# pi command (interactive-mode.js handles it), and the footer percentage drops after a successful
# compaction (measured 94.6% -> 19.7%).
#
# Exit codes: 0 resume prompt sent after a confirmed compaction; 2 bad arguments, unreadable
# guidance/prompt file, unwritable log or no such pane (nothing sent); 3 pane never idle within
# 30 min (nothing sent; an UNRECOGNISED layout - no footer, no editor box, a draft, a dialog or a
# failed capture - counts as busy here too, so a pane the helper cannot positively read stays
# untouched); 4 a compaction started (the pane showed Working/Compacting) but the footer did not
# drop within 60 min, or the pane went idle without a drop, so the resume prompt was NOT sent;
# 5 the editor region never emptied (someone has text there, or the pane stayed busy before the
# resume prompt; checked before /compact and before the prompt, nothing is typed over it); 6 a
# send-keys call failed (text may be partly typed, nothing more is sent); 7 the per-pane lock (also
# taken by ctl-keepalive.sh and the Claude helpers) was not obtained within 2 min (nothing sent);
# 8 no compaction started within 2 min (the pane never showed a busy marker and the footer never
# dropped) on EVERY attempt, and the fallback is disabled, so the resume prompt was not sent.
# 9 the compaction could not be confirmed (no start, no drop, an unreadable footer, or a timeout),
# so the LAST-RESORT fallback sent the resume prompt anyway, flattened, with a WARN naming why --
# a session that cannot compact must still be restarted rather than left dead. Disable with
# PI_COMPACT_FALLBACK=0, which turns those paths back into exits 4/8 and sends nothing.
# Progress goes to <log-file>. Pane logic and test seams: pi-resume-lib.sh.
RESUME_PREFIX=PI_COMPACT
# shellcheck source=pi-resume-lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/pi-resume-lib.sh"
[[ $# -eq 4 ]] || { echo "usage: ${0##*/} <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>" >&2; exit 2; }
pane=$1; guidance_file=$2; prompt_file=$3; log=$4
pi_seams
check_log
[[ -r $guidance_file ]] || { say "ERROR guidance file unreadable: $guidance_file"; exit 2; }
[[ -r $prompt_file ]] || { say "ERROR prompt file unreadable: $prompt_file"; exit 2; }
check_pane
resolve_pane   # the target may be a session name: lock and send on the canonical %pane id
lock_pane      # shared with ctl-keepalive.sh and the Claude resume helpers; a held lock is waited for (max 2 min)
say "start pane=$pane guidance=$guidance_file prompt=$prompt_file"
idle_or_exit "$idle_tries" 3 "pane never idle within 30 min"
pi_fallback=$(seam FALLBACK 1)   # 1 = on give-up, send the resume prompt anyway (exit 9)
pi_retries=$(seam RETRIES 2)     # /compact attempts when no busy marker and no drop are ever seen
pi_parse; pi_pre=${PI_PERCENT:-}
say "pane idle, editor empty; context before: ${pi_pre:-?}% footer: $(pi_foot_of | tr '\n' '|')"
guidance=$(cat -- "$guidance_file"); guidance=${guidance//$'\n'/ }
if [[ -z $guidance ]]; then pi_send_text '/compact'; else pi_send_text "/compact $guidance"; fi
resume_unconfirmed() { # $1 = why; $2 = exit when the fallback is disabled (default 4)
  local why=$1 code=${2:-4}
  # A session that cannot compact must still be restarted: the successor needs the prompt, and the
  # old context is summarized by pi itself even when the footer gave no receipt. Refusing to send
  # leaves a dead pane and forces the operator to write the restart prompt by hand (CTL-113).
  if (( pi_fallback )); then
    say "WARN $why; sending the resume prompt WITHOUT a confirmed compaction (fallback)"
    idle_or_exit "$idle_tries" 5 "pane busy for 30 min after a failed compaction; nothing sent"
    pi_send_text "$(cat -- "$prompt_file")"
    sleep "$final_wait"
    say "WARN fallback resume prompt sent; footer: $(pi_foot_of | tr '
' '|')"
    exit 9
  fi
  say "ERROR $why; resume prompt NOT sent"
  exit "$code"
}

start_attempt=0
while :; do
start_attempt=$((start_attempt + 1))
saw_busy=0 confirmed=0 quiet=0
for _ in $(seq "$pi_start_tries"); do
  pane_state; st=$?
  if (( st == 1 )); then
    saw_busy=1
    break   # the compaction is visibly running; the completion loop measures the drop
  elif (( st == 0 )) && pi_dropped "$(pi_percent)"; then
    quiet=$((quiet + 1))
    (( quiet >= pi_settle )) && { confirmed=1; break; }
  else
    quiet=0
  fi
  sleep "$poll"
done
if [[ -n ${pi_pre:-} ]] && (( ! confirmed )) && (( saw_busy == 0 )); then
  # a fast compaction can drop the footer before the busy frame was captured
  after=$(pi_percent)
  pi_dropped "$after" && confirmed=1
fi
if (( confirmed || saw_busy )); then break; fi
if (( start_attempt >= pi_retries )); then
  resume_unconfirmed "no compaction started after ${pi_retries} attempts (no busy marker, no context drop)" 8
fi
say "WARN no compaction started (attempt ${start_attempt}/${pi_retries}); re-sending /compact"
sleep 5
if [[ -z $guidance ]]; then pi_send_text '/compact'; else pi_send_text "/compact $guidance"; fi
done
if (( ! confirmed )); then
  for _ in $(seq "$pi_done_tries"); do
    pane_state; st=$?
    if (( st == 1 )); then
      saw_busy=1; quiet=0
    elif (( st == 0 )); then
      after=$(pi_percent)
      if [[ -z ${pi_pre:-} ]]; then
        # an unknown pre-compaction percentage (pi showed '?') cannot confirm a drop; an idle pane
        # after a visible compaction is the best receipt there is, and it is logged as such.
        quiet=$((quiet + 1))
        (( quiet >= pi_settle )) && { confirmed=1; say "WARN no pre-compaction percentage was readable; confirmed by idle-after-compaction only"; break; }
      else
        if [[ -z $after ]]; then
          # the post-compaction footer showed '?' (unreadable count): a drop cannot be computed, so
          # an idle pane after a visible compaction is the receipt, exactly as for an unknown pre
          # percentage. Treating this as "no drop" is what killed the 2026-12-11 session (CTL-113).
          quiet=$((quiet + 1))
          if (( quiet >= pi_settle )); then
            confirmed=1
            say "WARN the post-compaction percentage is unreadable (footer showed '?'); confirmed by idle-after-compaction only"
            break
          fi
        elif pi_dropped "$after"; then
          quiet=$((quiet + 1))
          (( quiet >= pi_settle )) && { confirmed=1; break; }
        else
          quiet=$((quiet + 1))
          if (( quiet >= pi_quiet_tries )); then
            resume_unconfirmed "compaction finished without a context drop (${pi_pre}% -> ${after:-?})"

          fi
        fi
      fi
    else
      quiet=0
    fi
    sleep "$poll"
  done
fi
(( confirmed )) || resume_unconfirmed "compaction not confirmed within the ${pi_done_tries}-poll window"
say "compaction confirmed; footer: $(pi_foot_of | tr '\n' '|')"
sleep "$pi_settle"
idle_or_exit "$idle_tries" 5 "pane busy for 30 min after the compaction; resume prompt NOT sent"
pi_send_text "$(cat -- "$prompt_file")"
sleep "$final_wait"
say "resume prompt sent; footer: $(pi_foot_of | tr '\n' '|')"
