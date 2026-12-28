#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config/help helper is sourced by path, not followed
# claude-window.sh — launch a Claude Code session in a tmux pane (controller start/resume or worker).
# Usage:
#   claude-window.sh --topic NAME [--account LABEL] [--pane %N|NAME|--new-window] [--prose-from OLD-ID] [options]
#   claude-window.sh --resume [SESSION-ID] [--topic NAME] [same pane options]
#
# Semantics:
#   * start (default) is a FRESH conversation bound to a controller TOPIC. With --topic it
#     auto-creates the topic persistence (STATE from the packaged skeleton, PRIME from the generic
#     template when absent), creates the session dir and topic marker through ctl-start.py and
#     launches `claude --session-id <uuid>`. The session is registered in sessions/index.tsv ONLY
#     AFTER the launch is confirmed (readiness/paste succeeded): every non-destructive preflight
#     (arguments, account, tmux, target pane, remain-on-exit) runs BEFORE ctl-start.py, so a
#     refused start leaves the active registration and the topic files untouched. Without --topic
#     (a plain worker launch) it starts a bare claude.
#   * --resume continues the SAME old conversation: `claude --resume <id>` (never --session-id).
#     The id is positional/--resume=<id>, or resolved from --topic via sessions/index.tsv; the
#     session dir is created/prepared when missing and registered after the launch is confirmed.
#   * --prose-from OLD-SESSION-ID renders bounded prose with ctl-resume-prose.py (same extractor),
#     saves it as <new-session-dir>/seed-prose.md, and after the harness is idle/ready PASTES it
#     into the composer UNSENT (tmux load-buffer + paste-buffer -p; NO Enter). It is refused with
#     --ignore-tmux because prose seeding needs the pane composer.
#
# Pane targeting:
#   default target: the current tmux pane ($TMUX_PANE); --pane %N|NAME targets an existing pane;
#   --new-window creates a new detached window in the caller's session (named vbpub-<topic>
#   unless --name). An existing pane is replaced ONLY when dead (pane_dead=1) or running one of
#   the configured shell commands (CTL_PANE_SHELL_COMMANDS); a live harness is REFUSED (exit 2).
#   Outside tmux default/--pane/--new-window refuse (exit 2, nothing started) unless
#   --ignore-tmux is given, which prints a WARN and execs the harness in this shell.
#
# Options:
#   --topic NAME                 controller topic
#   --account LABEL              account-home.py label, default $CTL_ACCOUNT_WINDOW_CLAUDE
#   --resume [ID]                resume mode; ID optional when --topic names the session
#   --pane %N|NAME               replace this existing tmux pane (dead or shell only)
#   --new-window                 create a new detached tmux window in the caller's session
#   --ignore-tmux                warn and run the harness directly in this shell (exec)
#   --prose-from ID              seed prose from this old session id (paste unsent)
#   --name NAME                  tmux window name
#   --cwd DIR                    working directory (default: this shell's cwd)
#   --state-dir DIR              controller state root for topic prep (default: $CTL_STATE_ROOT
#                                or $CTX_STATE_DIR or <repo>/.controller-state)
#   --repo-root DIR              checkout used to locate state/templates (default: this script's repo)
#   --new                        accepted as an explicit fresh-start spelling (default)
#   ARGS...                      remaining arguments passed to the harness unchanged
#
# Exit codes: 0 launched (pane id printed); 2 usage refusal/unknown account/not in tmux/target
# pane not replaceable/prose refused/prep or registration commit failed (nothing started, or the
# newly launched pane was killed when the post-readiness commit failed); 3 the window never
# reached an idle prompt box within the timeout or exited (pane left open and readable, NOT killed;
# nothing registered).
set -uo pipefail

usage() { controller_help_page "${BASH_SOURCE[0]}"; }

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) usage; exit 0 ;; esac
controller_load_config || exit 2

account=${CTL_ACCOUNT_WINDOW_CLAUDE:?CTL_ACCOUNT_WINDOW_CLAUDE is not configured (see .env.controller)}
shell_commands=${CTL_PANE_SHELL_COMMANDS:?CTL_PANE_SHELL_COMMANDS is not configured (see .env.controller)}
resume_id=
mode=start
explicit_topic=0
topic=
name=
cwd=$PWD
target_pane=
want_new_window=0
ignore_tmux=0
prose_from=
session_id_opt=
wait_only=0
wait_prose_file=''
wait_timeout=''
commit_topic=''
commit_session=''
commit_state_dir=''
commit_repo=''
state_dir_opt=''
repo_root_opt=''
harness_args=()
while (($#)); do
  case $1 in
    --account) (($# >= 2)) || { echo 'ERROR: --account needs a label' >&2; exit 2; }; account=$2; shift ;;
    --account=*) account=${1#--account=} ;;
    --topic) (($# >= 2)) || { echo 'ERROR: --topic needs a topic name' >&2; exit 2; }; topic=$2; explicit_topic=1; shift ;;
    --topic=*) topic=${1#*=}; explicit_topic=1 ;;
    --resume)
      mode=resume
      if (($# >= 2)) && [[ $2 != -* ]]; then resume_id=$2; shift; fi ;;
    --resume=*) resume_id=${1#--resume=}; mode=resume ;;
    --session-id) (($# >= 2)) || { echo 'ERROR: --session-id needs an id' >&2; exit 2; }; session_id_opt=$2; shift ;;
    --session-id=*) session_id_opt=${1#--session-id=} ;;
    --new) mode=start; resume_id= ;;
    --pane) (($# >= 2)) || { echo 'ERROR: --pane needs a target' >&2; exit 2; }; target_pane=$2; shift ;;
    --pane=*) target_pane=${1#--pane=} ;;
    --new-window) want_new_window=1 ;;
    --ignore-tmux) ignore_tmux=1 ;;
    --prose-from) (($# >= 2)) || { echo 'ERROR: --prose-from needs an old session id' >&2; exit 2; }; prose_from=$2; shift ;;
    --prose-from=*) prose_from=${1#--prose-from=} ;;
    --name) (($# >= 2)) || { echo 'ERROR: --name needs a value' >&2; exit 2; }; name=$2; shift ;;
    --name=*) name=${1#--name=} ;;
    --cwd) (($# >= 2)) || { echo 'ERROR: --cwd needs a directory' >&2; exit 2; }; cwd=$2; shift ;;
    --cwd=*) cwd=${1#--cwd=} ;;
    --state-dir) (($# >= 2)) || { echo 'ERROR: --state-dir needs a directory' >&2; exit 2; }; state_dir_opt=$2; shift ;;
    --state-dir=*) state_dir_opt=${1#--state-dir=} ;;
    --repo-root) (($# >= 2)) || { echo 'ERROR: --repo-root needs a directory' >&2; exit 2; }; repo_root_opt=$2; shift ;;
    --repo-root=*) repo_root_opt=${1#--repo-root=} ;;
    --_wait-ready) wait_only=1 ;;
    --_prose-file) (($# >= 2)) || { echo 'ERROR: --_prose-file needs a path' >&2; exit 2; }; wait_prose_file=$2; shift ;;
    --_ready-timeout) (($# >= 2)) || { echo 'ERROR: --_ready-timeout needs a value' >&2; exit 2; }; wait_timeout=$2; shift ;;
    --_commit-topic) (($# >= 2)) || { echo 'ERROR: --_commit-topic needs a topic' >&2; exit 2; }; commit_topic=$2; shift ;;
    --_commit-session) (($# >= 2)) || { echo 'ERROR: --_commit-session needs a session id' >&2; exit 2; }; commit_session=$2; shift ;;
    --_commit-state-dir) (($# >= 2)) || { echo 'ERROR: --_commit-state-dir needs a directory' >&2; exit 2; }; commit_state_dir=$2; shift ;;
    --_commit-repo) (($# >= 2)) || { echo 'ERROR: --_commit-repo needs a directory' >&2; exit 2; }; commit_repo=$2; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; harness_args+=("$@"); break ;;
    *) harness_args+=("$1") ;;
  esac
  shift
done

paste_unsent() { # $1 pane, $2 prose file
  local pane=$1 file=$2 buffer=vbpub-seed-$$
  command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH' >&2; return 2; }
  [[ -f $file && -r $file ]] || { printf 'ERROR: seed prose file is unreadable: %s\n' "$file" >&2; return 2; }
  tmux load-buffer -b "$buffer" "$file" || { printf 'ERROR: tmux load-buffer failed for %s\n' "$file" >&2; return 2; }
  # NO send-keys Enter: the operator adds their own instructions after the quote block and presses Enter.
  tmux paste-buffer -p -d -b "$buffer" -t "$pane" || { printf 'ERROR: tmux paste-buffer failed for %s\n' "$pane" >&2; return 2; }
  printf 'seed prose pasted UNSENT into %s from %s (Enter NOT sent; saved artifact: %s)\n' "$pane" "$file" "$file" >&2
  return 0
}

claude_ready_and_paste() { # $1 pane, $2 account, $3 timeout, $4 prose file (optional)
  local pane=$1 acct=$2 ready_timeout=$3 prose_file=${4:-} ready=0 dead=0 frame state tick
  [[ $ready_timeout =~ ^[0-9]+$ ]] || { printf 'ERROR: CTL_CLAUDE_WINDOW_READY_SECONDS is not a number: %s\n' "$ready_timeout" >&2; exit 2; }
  for ((tick = 0; tick < ready_timeout; tick++)); do
    state=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || { dead=1; break; }
    if [[ $state == 1 ]]; then dead=1; break; fi
    frame=$(tmux capture-pane -p -t "$pane" 2>/dev/null) || true
    frame=${frame//$'\xc2\xa0'/ }
    if grep -q 'esc to interrupt' <<<"$frame"; then :
    elif grep -qE '^(❯|>|│)[[:space:]]*$' <<<"$frame" && grep -qE '^[─━]{10,}' <<<"$frame"; then ready=1; break
    fi
    sleep 1
  done
  if (( ! ready )); then
    if (( dead )); then
      printf 'ERROR: the claude pane %s exited before showing its prompt box; the pane is left open and readable (tmux attach, then inspect it)\n' "$pane" >&2
      exit 3
    fi
    if grep -q 'Not logged in' <<<"$frame"; then
      printf 'ERROR: the claude pane %s is NOT LOGGED IN for account %s (it shows "Not logged in · run /login"); the pane is left open and readable\n' "$pane" "$acct" >&2
      printf 'ERROR: pass a logged-in account instead, e.g. --account opendesign:github2 (account-home.py --list names the labels)\n' >&2
      exit 3
    fi
    local box_shape=0
    if grep -qE '^(❯|>|│)' <<<"$frame" && grep -qE '^[─━]{10,}' <<<"$frame"; then box_shape=1; fi
    if grep -q 'esc to interrupt' <<<"$frame"; then
      if (( box_shape )); then
        printf 'ERROR: the claude pane %s is still BUSY/STARTING after %s s: the capture shows the prompt box drawn with the esc to interrupt busy marker (a turn is running, not an idle prompt box); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
      else
        printf 'ERROR: the claude pane %s is still BUSY/STARTING after %s s: the capture shows the esc to interrupt busy marker (a turn is running, not an idle prompt box); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
      fi
      exit 3
    fi
    if (( box_shape )); then
      printf 'ERROR: the claude pane %s shows its prompt box but NOT an idle one after %s s (the input row holds text or a placeholder/tip); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
      exit 3
    fi
    printf 'ERROR: the claude pane %s did not show its prompt box within %s s; the pane is left open and readable (capture it before closing: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2
    exit 3
  fi
  if [[ -n $prose_file ]]; then
    paste_unsent "$pane" "$prose_file" || exit 2
  fi
}

# Register a prepared session ONLY after the launch is confirmed (the commit half of ctl-start.py:
# prepare does not touch sessions/index.tsv, so a refused or never-ready launch cannot replace the
# topic's active registration). Failure is reported loudly and refuses the launch (exit 2).
commit_registration() { # $1 topic, $2 session id, $3 state root, $4 repo root
  local topic=$1 session=$2 root=$3 repo=$4 err
  err=$(python3 -I "$SCRIPT_DIR/ctl-start.py" commit --topic "$topic" --session-id "$session" \
    --state-dir "$root" --repo-root "$repo" 2>&1 >/dev/null) || {
    printf 'ERROR: registration commit failed for topic %s session %s: %s\n' "$topic" "$session" "$err" >&2
    printf 'ERROR: rerun: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$topic" "$session" "$root" "$repo" >&2
    return 2
  }
  return 0
}

# Internal detached waiter for the CURRENT pane path: tmux respawn-pane kills the launching
# script, so this process (started with setsid) waits for readiness and pastes the seed prose, then
# commits the registration (the launcher that started it is already gone).
if (( wait_only )); then
  [[ -n $target_pane ]] || { echo 'ERROR: internal waiter needs --pane' >&2; exit 2; }
  ready_timeout=${wait_timeout:-${CTL_CLAUDE_WINDOW_READY_SECONDS:?CTL_CLAUDE_WINDOW_READY_SECONDS is not set (see .env.controller)}}
  claude_ready_and_paste "$target_pane" "$account" "$ready_timeout" "$wait_prose_file"
  if [[ -n $commit_topic && -n $commit_session && -n $commit_state_dir ]]; then
    commit_registration "$commit_topic" "$commit_session" "$commit_state_dir" "$commit_repo" || exit 2
  fi
  exit 0
fi

[[ -d $cwd ]] || { printf 'ERROR: --cwd is not a directory: %s\n' "$cwd" >&2; exit 2; }
if [[ -n $target_pane && $want_new_window -eq 1 ]]; then
  echo 'ERROR: --pane and --new-window are mutually exclusive' >&2; exit 2
fi
if (( ignore_tmux )) && [[ -n $prose_from ]]; then
  echo 'REFUSED: --prose-from cannot be combined with --ignore-tmux: prose seeding needs the tmux pane composer (it is never silently dropped or re-routed into a system prompt)' >&2
  exit 2
fi
if [[ $mode == resume && -z $resume_id && -z $topic && -z ${CTX_TOPIC:-} ]]; then
  echo 'ERROR: resume needs a session id or --topic NAME' >&2; exit 2
fi
if [[ $mode == start && $explicit_topic == 1 && -z $topic ]]; then
  echo 'ERROR: --topic needs a non-empty topic name' >&2; exit 2
fi

# A topic named by an env carrier (or the documented --name vbpub-<topic> shape) is used for the
# pane env, but ONLY an explicit --topic creates/registers persistence here.
carrier_topic=''
if [[ $explicit_topic == 1 ]]; then
  carrier_topic=$topic
elif [[ -n ${CTX_TOPIC:-} ]]; then
  carrier_topic=${CTX_TOPIC}
elif [[ $name == vbpub-[A-Za-z0-9]* ]]; then
  _n=${name#vbpub-}
  [[ ! $_n =~ [^A-Za-z0-9._-] ]] && carrier_topic=$_n
fi
[[ -n $topic ]] || topic=$carrier_topic

# The account is a PROVIDER account label (record §12.1: the label is cross-harness), so the
# harness is derived from its provider half, never guessed.
registry_labels=$(python3 "$SCRIPT_DIR/account-home.py" --list 2>/dev/null) || {
  echo 'ERROR: cannot read the account registry (model-defaults.json beside this script)' >&2; exit 2; }
grep -qF -- "$account	" <<<"$registry_labels" || {
  printf 'ERROR: unknown account label: %s\n' "$account" >&2
  printf 'ERROR: known labels: %s\n' "$(cut -f1 <<<"$registry_labels" | tr '\n' ' ')" >&2
  exit 2; }
env_file=${OPENDESIGN_ENV_FILE:-$HOME/.env.ai}
case $account in
  anthropic:*)
    command -v claude >/dev/null 2>&1 || { echo 'ERROR: claude is not on PATH' >&2; exit 2; }
    launch=(claude) ;;
  opendesign:*)
    command -v claude-od >/dev/null 2>&1 || { echo 'ERROR: claude-od is not on PATH (the Open Design route launcher)' >&2; exit 2; }
    opendesign_account=${account#opendesign:}
    [[ -n $opendesign_account ]] || { printf 'ERROR: account label names no opendesign account: %s\n' "$account" >&2; exit 2; }
    [[ -r $env_file ]] || { printf 'ERROR: route keys file is unreadable: %s\n' "$env_file" >&2; exit 2; }
    launch=(env "CLAUDE_OD_ACCOUNT=$opendesign_account" claude-od) ;;
  *) printf 'ERROR: account %s is not a Claude route (use anthropic:<x> or opendesign:<x>)\n' "$account" >&2; exit 2 ;;
esac

# ALL non-destructive preflight runs BEFORE ctl-start.py prepares anything: a refused start must
# leave the topic files and the session registration untouched (only the commit after a confirmed
# launch edits sessions/index.tsv).
pane=
dead=
cmd=
target_mode=
current_session=
ready_timeout_opt=${CTL_CLAUDE_WINDOW_READY_SECONDS:?CTL_CLAUDE_WINDOW_READY_SECONDS is not set (see .env.controller)}
[[ $ready_timeout_opt =~ ^[0-9]+$ ]] || { printf 'ERROR: CTL_CLAUDE_WINDOW_READY_SECONDS is not a number: %s\n' "$ready_timeout_opt" >&2; exit 2; }
if (( ! ignore_tmux )); then
  command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH (use --ignore-tmux to run without tmux)' >&2; exit 2; }
  current_pane=${TMUX_PANE:-}
  if [[ $want_new_window -eq 0 && -z $target_pane ]]; then
    [[ -n $current_pane ]] || { echo 'ERROR: not inside a tmux pane (TMUX_PANE is empty); pass --pane %N, --new-window or --ignore-tmux' >&2; exit 2; }
    target_pane=$current_pane
    target_mode=current
  elif [[ $want_new_window -eq 1 ]]; then
    target_mode=new-window
  else
    target_mode=pane
  fi
  if [[ $target_mode == new-window ]]; then
    current_session=$(tmux display-message -p '#{session_name}' 2>/dev/null) || {
      echo 'ERROR: could not read the current tmux session name (use --ignore-tmux to run without tmux)' >&2; exit 2; }
    [[ -n $current_session ]] || { echo 'ERROR: could not read the current tmux session name' >&2; exit 2; }
  else
    resolved=$(tmux display-message -p -t "$target_pane" $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}' 2>/dev/null) || resolved=''
    if [[ -z $resolved ]]; then
      printf 'ERROR: no such tmux pane: %s\n' "$target_pane" >&2; exit 2
    fi
    IFS=$'\t' read -r pane dead cmd <<<"$resolved"
    [[ $pane =~ ^%[0-9]+$ ]] || { printf 'ERROR: tmux could not resolve pane %s to a pane id\n' "$target_pane" >&2; exit 2; }
    replaceable=0
    if [[ $dead == 1 ]]; then replaceable=1; fi
    if (( ! replaceable )); then
      for allow in $shell_commands; do
        [[ $cmd == "$allow" ]] && { replaceable=1; break; }
      done
    fi
    if (( ! replaceable )); then
      printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\n' "$target_pane" "$pane" "${cmd:-unknown}" >&2
      echo 'ERROR: close its process first, or start the controller in a new window (--new-window)' >&2
      exit 2
    fi
    # remain-on-exit BEFORE respawning: a failure aborts before any shell is replaced.
    tmux set-option -w -t "$pane" remain-on-exit on 2>/dev/null || {
      printf 'ERROR: tmux could not set remain-on-exit on %s; refusing to respawn the pane\n' "$pane" >&2
      exit 2; }
  fi
fi

state_root_out=''
session_dir_out=''
prose_path_out=''
session_id_use=''
topic_use=$topic
need_commit=0
prep_repo=${repo_root_opt:-$SCRIPT_DIR/../..}
prep_state=${state_dir_opt:-${CTX_STATE_DIR:-}}
if [[ $mode == resume ]]; then
  prep_args=(resume)
  [[ -n $resume_id ]] && prep_args+=(--session-id "$resume_id")
  [[ -n $topic ]] && prep_args+=(--topic "$topic")
  prep_args+=(--repo-root "$prep_repo")
  [[ -n $prep_state ]] && prep_args+=(--state-dir "$prep_state")
  prep_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${prep_args[@]}") || {
    echo 'ERROR: resume preparation failed; nothing started' >&2; exit 2; }
  while IFS=$'\t' read -r _k _v; do
    case $_k in
      state_root) state_root_out=$_v ;;
      topic) topic_use=$_v; [[ -n $_v ]] && topic=$_v ;;
      session_id) session_id_use=$_v; [[ -n $resume_id ]] || resume_id=$_v ;;
      session_dir) session_dir_out=$_v ;;
      prose_path) prose_path_out=$_v ;;
    esac
  done <<<"$prep_out"
  [[ -n $resume_id ]] || { echo 'ERROR: no session id resolved for resume' >&2; exit 2; }
  launch+=(--resume "$resume_id")
  mode_label=resume
  [[ -n $topic_use && -n $session_id_use && -n $state_root_out ]] && need_commit=1
else
  if [[ $explicit_topic == 1 ]]; then
    if [[ -z $session_id_opt ]]; then
      session_id_opt=$(python3 -I -c 'import uuid; print(uuid.uuid4())')
    fi
    prep_args=(prepare --topic "$topic" --session-id "$session_id_opt" --repo-root "$prep_repo")
    [[ -n $prose_from ]] && prep_args+=(--prose-from "$prose_from")
    [[ -n $prep_state ]] && prep_args+=(--state-dir "$prep_state")
    prep_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${prep_args[@]}") || {
      echo 'ERROR: topic preparation failed; nothing started' >&2; exit 2; }
    while IFS=$'\t' read -r _k _v; do
      case $_k in
        state_root) state_root_out=$_v ;;
        topic) topic_use=$_v; topic=$_v ;;
        session_id) session_id_use=$_v ;;
        session_dir) session_dir_out=$_v ;;
        prose_path) prose_path_out=$_v ;;
      esac
    done <<<"$prep_out"
    [[ -n $session_id_use ]] || { echo 'ERROR: prepare returned no session id' >&2; exit 2; }
    session_id_opt=$session_id_use
    launch+=(--session-id "$session_id_use")
    mode_label=fresh-topic
    [[ -n $topic_use && -n $session_id_use && -n $state_root_out ]] && need_commit=1
  else
    mode_label=fresh
  fi
fi
launch+=("${harness_args[@]}")

if [[ -z $name ]]; then
  if [[ -n $topic_use ]]; then
    name=vbpub-$topic_use
  else
    name=claude-$(basename -- "$cwd")
    [[ -n ${PI_CTL_NAME-} ]] && name=$PI_CTL_NAME
  fi
fi

shell_quote() { printf '%s' "$1" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/"; }
pane_env=()
[[ -n $state_root_out ]] && pane_env+=("RESUME_READ_STATE=$state_root_out" "CTX_STATE_DIR=$state_root_out")
[[ -n $session_dir_out ]] && pane_env+=("CTL_SESSION_DIR=$session_dir_out" "CTL_SESSION_ID=${session_id_use:-${resume_id:-}}")
if [[ -n $topic_use ]]; then
  pane_env+=("CTX_TOPIC=$topic_use")
fi
env_unset='-u CLAUDE_CODE_SESSION_ID -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_SSE_PORT'

if (( ignore_tmux )); then
  printf 'WARN: --ignore-tmux: running the harness directly in this shell; unavailable without a tmux pane: prose seeding into the composer, remain-on-exit/pane survival, pane read/steer/restart/compact --self\n' >&2
  # DIRECT LAUNCH (review #2 BLOCKING 1): a direct launch cannot observe the harness's idle prompt
  # box in-process (the harness replaces this shell via exec), so ownership is NOT published
  # before the harness has started. The prepared session is kept and the commit command is
  # printed; run it once the harness shows its prompt box, or start inside a tmux pane.
  if (( need_commit )); then
    printf 'WARN: --ignore-tmux: registration NOT committed (a direct launch cannot confirm harness readiness); prepared session: %s\n' "$session_dir_out" >&2
    printf 'WARN: after the harness shows its prompt box, register with: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" >&2
  fi
  for assignment in "${pane_env[@]}"; do export "${assignment?}"; done
  # shellcheck disable=SC2086 # the unset words are literal env flags
  unset CLAUDE_CODE_SESSION_ID CLAUDECODE CLAUDE_CODE_ENTRYPOINT CLAUDE_CODE_SSE_PORT 2>/dev/null || true
  exec "${launch[@]}"
fi

pane_command=
for arg in "${launch[@]}"; do
  [[ -n $pane_command ]] && pane_command+=' '
  pane_command+=$(shell_quote "$arg")
done
full_command="env $env_unset"
for assignment in "${pane_env[@]}"; do full_command+=" $(shell_quote "$assignment")"; done
full_command+=" $pane_command"

if [[ $target_mode == new-window ]]; then
  pane=$(tmux new-window -d -P -F '#{pane_id}' -t "$current_session" -n "$name" -c "$cwd" "$full_command") || {
    echo 'ERROR: tmux new-window failed' >&2; exit 2; }
  [[ $pane =~ ^%[0-9]+$ ]] || { echo "ERROR: tmux reported no pane id ($pane)" >&2; exit 2; }
  tmux set-option -w -t "$pane" remain-on-exit on 2>/dev/null || {
    tmux kill-pane -t "$pane" 2>/dev/null || true
    echo "ERROR: tmux could not set remain-on-exit on $pane; the pane would die with its harness" >&2
    exit 2; }
elif [[ $target_mode == current ]]; then
  # respawn-pane kills this launcher (it runs in the replaced pane): detach the readiness/paste/
  # commit waiter before respawning. It writes its status to the log named below.
  log_file=${TMPDIR:-/tmp}/vbpub-claude-wait-${pane#%}-$$.log
  waiter_cmd=(env bash "${BASH_SOURCE[0]}" --_wait-ready --pane "$pane" --account "$account" --_ready-timeout "$ready_timeout_opt")
  if [[ -n $prose_path_out ]]; then
    waiter_cmd+=(--_prose-file "$prose_path_out")
  fi
  if (( need_commit )); then
    waiter_cmd+=(--_commit-topic "$topic_use" --_commit-session "$session_id_use" --_commit-state-dir "$state_root_out" --_commit-repo "$prep_repo")
  fi
  if command -v setsid >/dev/null 2>&1; then
    setsid nohup "${waiter_cmd[@]}" >"$log_file" 2>&1 &
  else
    nohup "${waiter_cmd[@]}" >"$log_file" 2>&1 &
  fi
  tmux respawn-pane -k -t "$pane" -c "$cwd" "$full_command" || {
    printf 'ERROR: tmux could not respawn pane %s\n' "$pane" >&2; exit 2; }
  printf 'launched: account=%s mode=%s topic=%s pane=%s readiness-waiter-log=%s\n' \
    "$account" "$mode_label" "${topic_use:--}" "$pane" "$log_file" >&2
  if [[ -n $prose_path_out ]]; then
    printf 'seed prose will be pasted UNSENT into %s by the waiter (Enter NOT sent); saved artifact: %s\n' "$pane" "$prose_path_out" >&2
  fi
  printf '%s\n' "$pane"
  exit 0
else
  tmux respawn-pane -k -t "$pane" -c "$cwd" "$full_command" || {
    printf 'ERROR: tmux could not respawn pane %s\n' "$pane" >&2; exit 2; }
fi
claude_ready_and_paste "$pane" "$account" "$ready_timeout_opt" "$prose_path_out"
if (( need_commit )); then
  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {
    if [[ $target_mode == new-window ]]; then
      tmux kill-pane -t "$pane" 2>/dev/null || true
      printf 'ERROR: the newly created window %s was killed because the registration commit failed; nothing registered\n' "$pane" >&2
    fi
    exit 2
  }
fi
printf 'launched: account=%s mode=%s topic=%s pane=%s window=%s\n' \
  "$account" "$mode_label" "${topic_use:--}" "$pane" "${name:-}" >&2
printf '%s\n' "$pane"
