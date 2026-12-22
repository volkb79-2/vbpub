#!/usr/bin/env bash
# Compact a Claude Code session IN PLACE through its pane, then send the successor prompt.
# Usage: compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# shellcheck source=lib.sh
# shellcheck disable=SC1091,SC2034,SC2154 # settings and helpers come from the sourced resume-lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -u
# compact-resume.sh <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>
# DEFAULT restart of an interactive Claude Code session in a tmux pane: wait until the pane is
# idle, send `/compact ` and its guidance as separate literal chunks, confirm the
# changed SessionStart(compact) receipt belongs to the expected session when its id is
# known, wait until it finishes (then idle again; max 60 min),
# and type the resume prompt and Enter.
# The session is kept as a summary and its background work (subagents, Monitors, background
# shells, codex runs) survives, unlike /clear (clear-resume.sh). Measured 2026-11-24: 442k -> ~60k
# tokens in ~46 s. Launch it DETACHED (`setsid nohup ... &`, never Bash run_in_background), then
# end the turn. Procedure: AGENTS.md "Successor restart of an interactive session".
#
# Exit codes: 0 resume prompt sent after a confirmed compaction; 2 bad
# arguments, unreadable guidance/prompt file, unwritable log or no such pane (nothing sent);
# 3 pane never idle within 30 min (nothing sent); 4 compaction not finished within 60 min (the
# /compact was sent, the resume prompt was not; an UNRECOGNISED layout - no prompt box, a draft, a
# dialog or a failed capture - counts as busy here too, so the exit does not prove a compaction was
# running); 5 the input line never emptied (someone has text there, or the pane stayed busy before
# the resume prompt; checked before /compact and before the prompt, nothing is typed over it); 6 a
# send-keys call failed (text may be partly typed, nothing more is sent); 7 the per-pane lock (also
# taken by ctl-keepalive.sh) was not obtained within 2 min (nothing sent). A pane that is not ready
# for a reason the helper cannot read logs that reason once per wait, with the footer; 8 no changed
# SessionStart(compact) receipt was observed after /compact, so the resume prompt was not sent (the
# session may have compacted if its hook is missing, or its receipt may name another session).
# Expected id: COMPACT_RESUME_SESSION_ID, else CLAUDE_CODE_SESSION_ID when TMUX_PANE is the target.
# With no known id, any changed receipt for the pane is accepted; a different session sharing it
# can therefore confirm compaction.
# Progress goes to <log-file>. Footer markers
# and the shared idle logic: resume-lib.sh. Test seams (tests/test-compact-resume.sh):
# COMPACT_RESUME_{POLL,IDLE_TRIES,TYPE_PAUSE,FINAL_WAIT,START_TRIES,DONE_TRIES,SETTLE,LOCK_DIR,LOCK_WAIT,RECEIPT_DIR,SESSION_ID}.
# Receipt confirmation defaults to a 120-second window (60 polls at 2 seconds).
RESUME_PREFIX=COMPACT_RESUME
# shellcheck source=resume-lib.sh
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/resume-lib.sh"
BUSY_MARKERS+=("$COMPACTING_MARKER")
FOOT_LINES=6                   # the compaction status line sits higher than the working one
start_tries=$(seam START_TRIES 60) done_tries=$(seam DONE_TRIES 1800) settle=$(seam SETTLE 3)
[[ $# -eq 4 ]] || { echo "usage: ${0##*/} <tmux-pane-id> <compact-guidance-file> <resume-prompt-file> <log-file>" >&2; exit 2; }
pane=$1; guidance_file=$2; prompt_file=$3; log=$4
check_log
# GUIDANCE IS OPTIONAL (AGC-39). An empty path, or one naming a file that does not exist, means
# a BARE `/compact`: the SessionStart(compact) hook already re-primes the session with its role,
# its one first command and this session's readback, so a typed guidance is normally a hand-made
# copy of facts the hook delivers mechanistically -- typed at the worst possible moment, from
# the context the compaction exists to relieve. Absence is honoured ONLY as "no guidance"; a path
# that EXISTS but cannot be read is still an error, because that is a failure, not an omission.
if [[ -n $guidance_file && -e $guidance_file ]]; then
  [[ -r $guidance_file ]] || { say "ERROR guidance file unreadable: $guidance_file"; exit 2; }
else
  guidance_file=''   # BARE /compact: the send below types the command with nothing after it
fi
# THE RESUME PROMPT IS NOT OPTIONAL, deliberately: it is a DIFFERENT mechanism, sent after the
# compact settles, and it is what makes a session continue instead of idling at an empty prompt.
[[ -r $prompt_file ]] || { say "ERROR prompt file unreadable: $prompt_file"; exit 2; }
check_pane
resolve_pane   # the target may be a session name: lock and send on the canonical %pane id
expected_session_id=${COMPACT_RESUME_SESSION_ID:-}
if [[ -z $expected_session_id && ${TMUX_PANE:-} == "$pane" ]]; then
  expected_session_id=${CLAUDE_CODE_SESSION_ID:-}
fi
if [[ -n $expected_session_id && ! $expected_session_id =~ ^[A-Za-z0-9-]+$ ]]; then
  say "ERROR invalid expected session id"
  exit 2
fi
if [[ -n $expected_session_id ]]; then
  say "expected compact receipt session_id=$expected_session_id"
else
  say "no expected compact receipt session id; any changed receipt for this pane is accepted"
fi
lock_pane      # the keep-alive watcher pings under the same per-pane lock; a held lock is waited for (max 2 min)
say "start pane=$pane guidance=$guidance_file prompt=$prompt_file"
idle_or_exit "$idle_tries" 3 "pane never idle within 30 min"
# The GUIDANCE is typed as one literal LINE for `/compact`: newlines become spaces. An EMPTY
# guidance_file means the bare `/compact` (AGC-39): `guidance` stays empty and `send_chunks` is
# skipped below. The RESUME PROMPT (line ~151) is a DIFFERENT send (`send_paste`): it keeps its
# own line breaks. Do not fold the two.
guidance=''
[[ -z $guidance_file ]] || { guidance=$(cat -- "$guidance_file") || { say "ERROR cannot read guidance: $guidance_file"; exit 2; }; guidance=${guidance//$'\n'/ }; }
say "pane idle, input empty; footer before: $(foot | grep -o 'ctx [0-9?]*k\?' | tail -1)"
# Say WHICH form is being typed, so the log answers it without the reader inferring from an empty
# `guidance=` on the start line (AGC-39).
[[ -n $guidance ]] || say "guidance: bare /compact (nothing follows the command; the hook re-primes the session)"
receipt_dir=$(seam RECEIPT_DIR "${CONTROLLER_HOME:-$HOME/controller}/compact-receipts")
receipt_path=$receipt_dir/$pane.json
receipt_before=$(cat -- "$receipt_path" 2>/dev/null || :)
receipt_confirms() {
  local receipt=$1 session_id
  [[ -n $receipt && $receipt != "$receipt_before" ]] || return 1
  if [[ -n $expected_session_id ]]; then
    session_id=$(sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9-]*\)".*/\1/p' <<<"$receipt")
    [[ $session_id == "$expected_session_id" ]] || return 1
  fi
  return 0
}
send_chunks '/compact '
[[ -z $guidance ]] || send_chunks "$guidance"
sleep "$type_pause"
tmux send-keys -t "$pane" Enter || { say "ERROR send-keys failed (Enter)"; exit 6; }
started=0; quiet=0; not_ready_said=0   # one not-ready line for this wait (see resume-lib.sh say_once)
for phase_name in window completion; do
  phase_tries=$start_tries
  [[ $phase_name == completion ]] && phase_tries=$done_tries
  for _ in $(seq "$phase_tries"); do
    receipt_now=$(cat -- "$receipt_path" 2>/dev/null || :)
    if receipt_confirms "$receipt_now"; then
      started=1
      break 2
    fi
    view=$(pane_view "$(tmux capture-pane -e -p -t "$pane")")
    busy_beside_box "$view"; pane_status=$?
    if [[ $pane_status -eq 0 || $pane_status -eq 3 || $pane_status -eq 2 ]]; then
      quiet=0
    else
      quiet=$((quiet + 1))
    fi
    if [[ $quiet -ge 3 && $phase_name == completion ]]; then
      receipt_now=$(cat -- "$receipt_path" 2>/dev/null || :)
      if receipt_confirms "$receipt_now"; then started=1; break 2; fi
      say "ERROR no changed compaction receipt at $receipt_path; the SessionStart(compact) hook may be missing; resume prompt NOT sent"
      exit 8
    fi
    sleep "$poll"
  done
  if [[ $phase_name == window && $quiet -ge 3 ]]; then
    receipt_now=$(cat -- "$receipt_path" 2>/dev/null || :)
    if receipt_confirms "$receipt_now"; then started=1; break; fi
    say "ERROR no changed compaction receipt at $receipt_path; the SessionStart(compact) hook may be missing; resume prompt NOT sent"
    exit 8
  fi
done
if [[ $started -ne 1 ]]; then
  receipt_now=$(cat -- "$receipt_path" 2>/dev/null || :)
  if receipt_confirms "$receipt_now"; then started=1; fi
fi
if [[ $started -ne 1 ]]; then
  say "ERROR compaction not finished within 60 min (no receipt); resume prompt NOT sent"
  exit 4
fi
say "compaction receipt observed: $receipt_path"
wait_idle "$done_tries" busy-only || { say "ERROR compaction not finished within 60 min"; exit 4; }
say "compaction done; footer: $(foot | tr '\n' '|')"
sleep "$settle"
idle_or_exit "$idle_tries" 5 "pane busy for 30 min after the compaction; resume prompt NOT sent"
# CTL-154: the prompt is a multi-paragraph document whose OWN line breaks are part of its meaning
# (`FIRST ACTION: …` on one line, `Then: …` on the next). `send_text "$(cat …)"` typed it as one
# literal LINE under a command substitution, which strips trailing newlines and leaves the terminal
# to render `cmd` glued to the next sentence (`agctlIt`, `block.Then:`) -- measured in the raw JSONL:
# the delivered prompt carried ZERO newlines while an operator's own newline-typed message kept all
# 43. `send_paste` delivers it as ONE bracketed paste, so the composer receives the file's real
# structure, not one run-on line. (pi's helper is deliberately NOT this path: pi's editor drops LF,
# so pi keeps `pi_send_text`'s flatten.)
send_paste "$prompt_file"
sleep "$final_wait"
say "resume prompt sent; footer: $(foot | tr '\n' '|')"
