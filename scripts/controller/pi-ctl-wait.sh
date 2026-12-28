#!/usr/bin/env bash
# Internal detached readiness waiter for pi-ctl-launch.sh's current-pane path.
# Usage: pi-ctl-wait.sh <pane> <ready_file> <ready_token> <ready_timeout> <session_file> <session_id> <topic> <tmux_session_name> <prose_path|""> [<commit_state_root|"">] [<repo_root>] [<receipt_file|"">]
#
# The launcher reports `receipt: process-started` with `receipt_file=<path>` and returns before
# this waiter finishes. The waiter owns the remaining ordered receipts (printed on stderr with
# the SAME shape as pi-ctl-launch.sh and claude-window.sh):
#   session-ready            the extension's session_start token `<session_id>-$$` was observed
#   registration-committed   ctl-start.py commit succeeded (only when a commit was requested)
#   seed-pasted-unsent       the saved seed-prose.md was pasted UNSENT (Enter NOT sent)
#   seed-not-pasted reason=<why> artifact=<path>   the saved seed was kept, NOT pasted (exit 2)
# and writes the whole receipt file ATOMICALLY at the end (temp + rename): the receipt lines
# followed by `final status=ok` or `final status=failed rc=<n> reason=<slug>`, so a reader never
# sees a partial receipt file. A failed receipt file is still written (status=failed) before exit.
#
# Order (review #2 finding 4): readiness (token + pane alive) -> registration commit -> session
# file -> empty-composer evidence -> paste. The registration commit runs ONLY after readiness is
# confirmed and the pane is still alive, BEFORE the session file is written; on commit failure
# the session file is NOT written and the waiter exits 2. The seed prose success line is printed
# ONLY after both tmux load-buffer and paste-buffer succeeded, and only after the composer probe
# showed an idle, EMPTY pi composer (pi-resume-lib.sh pi_parse/pi_state_of geometry); a busy or
# non-empty composer keeps the saved artifact and reports seed-not-pasted.
set -uo pipefail
pane=$1 ready_file=$2 ready_token=$3 ready_timeout=$4 session_file=$5 session_id=$6
topic=$7 tmux_session_name=$8 prose_path=${9:-} commit_state_root=${10:-} repo_root=${11:-} receipt_file=${12:-}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

receipt_lines=()
final_status=ok
final_rc=0
final_reason=''
receipt() { # $1 = receipt name; remaining = key=value fields; printed now and kept for the file
  local name=$1 field line
  shift
  line="receipt: $name"
  for field in "$@"; do line+=" $field"; done
  receipt_lines+=("$line")
  printf '%s\n' "$line" >&2
}
write_receipt_file() { # atomic: temp + rename, mode 0600; never leaves a partial receipt file
  [[ -n $receipt_file ]] || return 0
  local tmp=$receipt_file.tmp.$BASHPID line
  {
    for line in "${receipt_lines[@]}"; do printf '%s\n' "$line"; done
    printf 'final status=%s rc=%s reason=%s\n' "$final_status" "$final_rc" "${final_reason:-none}"
  } > "$tmp" || { rm -f -- "$tmp"; return 1; }
  chmod 0600 -- "$tmp"
  mv -f -- "$tmp" "$receipt_file" || { rm -f -- "$tmp"; return 1; }
}
finish() { # $1 exit code, $2 reason slug: record the final status, write the receipt file, exit
  final_status=ok final_rc=0 final_reason=''
  if (( $1 != 0 )); then final_status=failed final_rc=$1 final_reason=$2; fi
  write_receipt_file || printf 'ERROR: could not write the receipt file %s\n' "$receipt_file" >&2
  exit "$1"
}

pane_alive() {
  # CTL-239: a pane whose harness exited respawns a live shell through the pane-died hook, so
  # pane_dead=1 is only transient; @vbpub_harness_exited=1 is the durable exit evidence.
  local dead marker
  dead=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || return 1
  [[ $dead == 0 ]] || return 1
  marker=$(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) || return 1
  [[ $marker != 1 ]]
}

# Empty-composer evidence before pasting into pi (SHARED geometry, one source): pi-resume-lib.sh's
# pi_parse/pi_state_of -- footer `NN.N%/NNNk`, flat bottom rule, top rule, editor region between
# the two rules blank, no busy marker on the top rule. The session_start token proves extension
# startup only, not an idle/empty composer.
RESUME_PREFIX=PI_CTL_WAIT_PROBE
# shellcheck source=pi-resume-lib.sh disable=SC1091
. "$SCRIPT_DIR/pi-resume-lib.sh"
# pi_parse/pi_capture read the global `pane`; it is the same target this waiter watches.
pi_composer_probe() { # 0 idle+empty, 1 busy or unreadable box, 2 the composer has text
  local rc
  pi_parse; rc=$?
  (( rc == 0 )) || return 1
  pi_state_of
  case $? in
    0) return 0 ;;
    2) return 2 ;;
    *) return 1 ;;
  esac
}
pi_wait_composer_empty() { # $1 seconds: 0 idle+empty, 1 busy/unreadable, 2 has text
  local ticks=$(( $1 * 2 )) tick st=1
  (( ticks >= 1 )) || ticks=1
  for ((tick = 0; tick < ticks; tick++)); do
    pi_composer_probe; st=$?
    (( st == 0 )) && return 0
    sleep 0.5
  done
  return "$st"
}

ready=0
for ((tick = 0; tick < ready_timeout * 10; tick++)); do
  if [[ -f $ready_file && ! -L $ready_file ]]; then
    IFS= read -r observed_token < "$ready_file" || :
    if [[ $observed_token == "$ready_token" ]]; then ready=1; break; fi
  fi
  pane_alive || break
  sleep 0.1
done
if (( ! ready )); then
  if ! pane_alive; then
    printf 'ERROR: pi pane for topic %s (pane %s of tmux session %s) exited before signalling extension session_start; saved session id was not changed\n' \
      "$topic" "$pane" "$tmux_session_name" >&2
    finish 2 pane-exited-before-ready
  else
    printf 'ERROR: pi pane for topic %s (pane %s of tmux session %s) did not signal extension session_start within %s seconds; saved session id was not changed\n' \
      "$topic" "$pane" "$tmux_session_name" "$ready_timeout" >&2
    finish 2 ready-timeout
  fi
fi
if ! pane_alive; then
  printf 'ERROR: pi for topic %s (pane %s of tmux session %s) signalled extension session_start but its pane is no longer running; saved session id was not changed\n' \
    "$topic" "$pane" "$tmux_session_name" >&2
  finish 2 pane-died-after-ready
fi
receipt session-ready topic="$topic" pane="$pane" session_id="$session_id" generation="$ready_token"
if [[ -n $commit_state_root ]]; then
  commit_err=$(python3 -I "$SCRIPT_DIR/ctl-start.py" commit --topic "$topic" --session-id "$session_id" \
    --state-dir "$commit_state_root" --repo-root "${repo_root:-$SCRIPT_DIR/../..}" 2>&1 >/dev/null) || {
    printf 'ERROR: registration commit failed for topic %s session %s: %s\n' "$topic" "$session_id" "$commit_err" >&2
    printf 'ERROR: rerun: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$topic" "$session_id" "$commit_state_root" "${repo_root:-$SCRIPT_DIR/../..}" >&2
    finish 2 commit-failed
  }
  receipt registration-committed topic="$topic" session_id="$session_id"
fi
session_tmp=$session_file.tmp.$BASHPID
printf '%s\n' "$session_id" > "$session_tmp"
chmod 0600 -- "$session_tmp"
mv -f -- "$session_tmp" "$session_file"
rm -f -- "$ready_file"
if [[ -n $prose_path ]]; then
  pi_wait_composer_empty "$ready_timeout"; probe_rc=$?
  if (( probe_rc != 0 )); then
    if (( probe_rc == 2 )); then
      printf 'ERROR: pi composer of %s is not empty; seed prose NOT pasted (saved artifact: %s)\n' "$pane" "$prose_path" >&2
      receipt seed-not-pasted reason=composer-has-text artifact="$prose_path"
      finish 2 composer-has-text
    else
      printf 'ERROR: pi composer of %s did not show an idle empty prompt box; seed prose NOT pasted (saved artifact: %s)\n' "$pane" "$prose_path" >&2
      receipt seed-not-pasted reason=composer-not-idle artifact="$prose_path"
      finish 2 composer-not-idle
    fi
  fi
  if ! tmux load-buffer -b "vbpub-seed-$$" "$prose_path" || ! tmux paste-buffer -p -d -b "vbpub-seed-$$" -t "$pane"; then
    printf 'ERROR: tmux could not paste the seed prose into %s from %s (NOT pasted)\n' "$pane" "$prose_path" >&2
    receipt seed-not-pasted reason=paste-failed artifact="$prose_path"
    finish 2 paste-failed
  fi
  printf 'seed prose pasted UNSENT into %s (Enter NOT sent; saved artifact: %s)\n' "$pane" "$prose_path" >&2
  receipt seed-pasted-unsent topic="$topic" pane="$pane" artifact="$prose_path"
fi
printf 'Started pi controller %s in tmux session %s (session id %s).\n' "$topic" "$tmux_session_name" "$session_id"
finish 0 ok
