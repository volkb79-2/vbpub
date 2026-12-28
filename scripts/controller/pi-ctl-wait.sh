#!/usr/bin/env bash
# Internal detached readiness waiter for pi-ctl-launch.sh's current-pane path.
# Usage: pi-ctl-wait.sh <pane> <ready_file> <ready_token> <ready_timeout> <session_file> <session_id> <topic> <tmux_session_name> <prose_path|""> [<commit_state_root|"">] [<repo_root>]
# The registration commit (ctl-start.py commit) runs ONLY after readiness is confirmed and the
# pane is still alive, BEFORE the session file is written; on commit failure the session file is
# not written and the waiter exits 2. The seed prose success line is printed ONLY after both tmux
# load-buffer and paste-buffer succeeded.
set -uo pipefail
pane=$1 ready_file=$2 ready_token=$3 ready_timeout=$4 session_file=$5 session_id=$6
topic=$7 tmux_session_name=$8 prose_path=${9:-} commit_state_root=${10:-} repo_root=${11:-}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
pane_alive() {
  local dead
  dead=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || return 1
  [[ $dead == 0 ]]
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
  else
    printf 'ERROR: pi pane for topic %s (pane %s of tmux session %s) did not signal extension session_start within %s seconds; saved session id was not changed\n' \
      "$topic" "$pane" "$tmux_session_name" "$ready_timeout" >&2
  fi
  exit 2
fi
if ! pane_alive; then
  printf 'ERROR: pi for topic %s (pane %s of tmux session %s) signalled extension session_start but its pane is no longer running; saved session id was not changed\n' \
    "$topic" "$pane" "$tmux_session_name" >&2
  exit 2
fi
if [[ -n $commit_state_root ]]; then
  commit_err=$(python3 -I "$SCRIPT_DIR/ctl-start.py" commit --topic "$topic" --session-id "$session_id" \
    --state-dir "$commit_state_root" --repo-root "${repo_root:-$SCRIPT_DIR/../..}" 2>&1 >/dev/null) || {
    printf 'ERROR: registration commit failed for topic %s session %s: %s\n' "$topic" "$session_id" "$commit_err" >&2
    printf 'ERROR: rerun: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$topic" "$session_id" "$commit_state_root" "${repo_root:-$SCRIPT_DIR/../..}" >&2
    exit 2
  }
fi
session_tmp=$session_file.tmp.$BASHPID
printf '%s\n' "$session_id" > "$session_tmp"
chmod 0600 -- "$session_tmp"
mv -f -- "$session_tmp" "$session_file"
rm -f -- "$ready_file"
if [[ -n $prose_path ]]; then
  if ! tmux load-buffer -b "vbpub-seed-$$" "$prose_path" || ! tmux paste-buffer -p -d -b "vbpub-seed-$$" -t "$pane"; then
    printf 'ERROR: tmux could not paste the seed prose into %s from %s (NOT pasted)\n' "$pane" "$prose_path" >&2
    exit 2
  fi
  printf 'seed prose pasted UNSENT into %s (Enter NOT sent; saved artifact: %s)\n' "$pane" "$prose_path" >&2
fi
printf 'Started pi controller %s in tmux session %s (session id %s).\n' "$topic" "$tmux_session_name" "$session_id"
