#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config/help helper is sourced by path, not followed
# codex-window.sh — launch a Codex TUI CONTROLLER session bound to a TOPIC in a tmux pane.
# Usage:
#   codex-window.sh --topic NAME [options]
#   codex-window.sh NAME [options]   (a lone positional <topic> is the topic, same as --topic NAME)
#
# This is the codex CONTROLLER launcher (CTL-236: the harness is decoupled from the
# role). It prepares the topic (STATE, PRIME, session dir) through ctl-start.py, starts
# `codex` in a tmux pane with the controller env (CTX_TOPIC, CTL_SESSION_DIR,
# CTL_SESSION_ID, CTX_STATE_DIR, RESUME_READ_STATE) and NO BRIEF PASTE, waits for the
# composer, then commits the session registration in sessions/index.tsv.
# Implementer launches that paste a brief stay on codex-tmux.sh (`ctl -H codex job`
# dispatches codex-impl.sh; `ctl -H codex review` dispatches codex-review.sh).
# The codex CLI accepts no launch-time session id, so core of `ctl -H codex resume` is
# NOT implemented here: a terminated codex controller is succeeded by a FRESH topic
# session seeded with its prose (`--prose-from <old-session-id>`), and self-compaction
# uses the `ctl compact --self --no-resume` save path.
#
# Options:
#   --topic NAME                 controller topic (or give NAME as the single positional word)
#   --account LABEL              codex account label (`github2` or `codex:github2`), default
#                                $CTL_ACCOUNT_WINDOW_OPENAI, resolved by account-home.py
#   --model M                    codex model id, default $CTL_MODEL_WINDOW_OPENAI
#   --effort E                   optional reasoning effort: minimal|low|medium|high|xhigh|max
#   --pane %N|NAME               replace this existing tmux pane (dead or shell only)
#   --new-window                 create a new detached tmux window in the caller's session
#   --ignore-tmux                warn and run codex directly in this shell (exec; registration
#                                is NOT committed, the commit command is printed)
#   --prose-from ID              seed prose from this old session id (saved as seed-prose.md,
#                                pasted into the composer UNSENT AFTER commit; no Enter)
#   --name NAME                  tmux window name (default vbpub-<topic>)
#   --cwd DIR                    working directory (default: this shell's cwd)
#   --state-dir DIR              controller state root (default $CTL_STATE_ROOT or
#                                $CTX_STATE_DIR or <repo>/.controller-state)
#   --repo-root DIR              checkout used to locate state/templates (default: this repo)
#   --session-id ID              session directory id (default: a fresh uuid4)
#
# Pane targeting follows claude-window.sh: default the current tmux pane ($TMUX_PANE);
# --pane %N|NAME targets an existing pane that must be dead or running a configured shell
# (CTL_PANE_SHELL_COMMANDS); --new-window creates a detached window; outside tmux all
# refuse (exit 2) unless --ignore-tmux. remain-on-exit is set for every pane (AGC-22) and
# a pane whose codex exits returns to a live shell via the CTL-239 pane-died hook
# (@vbpub_harness_exited=1; the readiness waiter treats that marker as a harness exit).
#
# Exit codes: 0 launched (pane id printed on stdout); 2 usage/preflight refusal (nothing
# started or registration not committed); 3 the pane exited, asked to sign in, or never
# showed its composer within CTL_CODEX_WINDOW_READY_SECONDS (pane left open and readable).
# Receipts on stderr: `process-started`, `session-ready`, `registration-committed`,
# `seed-pasted-unsent` or `seed-not-pasted reason=... artifact=...` (exit 2; commit stands).
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
usage() { controller_help_page "${BASH_SOURCE[0]}"; }
case ${1-} in -h|--help) usage; exit 0 ;; esac
controller_load_config || exit 2

account_opt=''
model_opt=''
effort=''
topic=
explicit_topic=0
name=
cwd=$PWD
target_pane=
want_new_window=0
ignore_tmux=0
prose_from=
session_id_opt=
state_dir_opt=''
repo_root_opt=''
wait_only=0
wait_prose_file=''
wait_timeout=''
wait_session=''
wait_receipt=''
commit_topic=''
commit_session=''
commit_state_dir=''
commit_repo=''
wait_codex_home=''
positionals=()
while (($#)); do
  case $1 in
    --account) (($# >= 2)) || { echo 'ERROR: --account needs a label' >&2; exit 2; }; account_opt=$2; shift ;;
    --account=*) account_opt=${1#--account=} ;;
    --model) (($# >= 2)) || { echo 'ERROR: --model needs a model id' >&2; exit 2; }; model_opt=$2; shift ;;
    --model=*) model_opt=${1#--model=} ;;
    --effort) (($# >= 2)) || { echo 'ERROR: --effort needs a value' >&2; exit 2; }; effort=$2; shift ;;
    --effort=*) effort=${1#--effort=} ;;
    --topic) (($# >= 2)) || { echo 'ERROR: --topic needs a topic name' >&2; exit 2; }; topic=$2; explicit_topic=1; shift ;;
    --topic=*) topic=${1#*=}; explicit_topic=1 ;;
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
    --session-id) (($# >= 2)) || { echo 'ERROR: --session-id needs an id' >&2; exit 2; }; session_id_opt=$2; shift ;;
    --session-id=*) session_id_opt=${1#--session-id=} ;;
    --_wait-ready) wait_only=1 ;;
    --_prose-file) (($# >= 2)) || { echo 'ERROR: --_prose-file needs a path' >&2; exit 2; }; wait_prose_file=$2; shift ;;
    --_ready-timeout) (($# >= 2)) || { echo 'ERROR: --_ready-timeout needs a value' >&2; exit 2; }; wait_timeout=$2; shift ;;
    --_session-id) (($# >= 2)) || { echo 'ERROR: --_session-id needs an id' >&2; exit 2; }; wait_session=$2; shift ;;
    --_receipt-file) (($# >= 2)) || { echo 'ERROR: --_receipt-file needs a path' >&2; exit 2; }; wait_receipt=$2; shift ;;
    --_commit-topic) (($# >= 2)) || { echo 'ERROR: --_commit-topic needs a topic' >&2; exit 2; }; commit_topic=$2; shift ;;
    --_commit-session) (($# >= 2)) || { echo 'ERROR: --_commit-session needs a session id' >&2; exit 2; }; commit_session=$2; shift ;;
    --_commit-state-dir) (($# >= 2)) || { echo 'ERROR: --_commit-state-dir needs a directory' >&2; exit 2; }; commit_state_dir=$2; shift ;;
    --_commit-repo) (($# >= 2)) || { echo 'ERROR: --_commit-repo needs a directory' >&2; exit 2; }; commit_repo=$2; shift ;;
    --_codex-home) (($# >= 2)) || { echo 'ERROR: --_codex-home needs a value' >&2; exit 2; }; wait_codex_home=$2; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; while (($#)); do positionals+=("$1"); shift; done ;;
    -*) echo "ERROR: unknown option: $1" >&2; exit 2 ;;
    *) positionals+=("$1") ;;
  esac
  shift
done

# A lone positional plain topic word is the TOPIC (the claude-window / CTL-237 contract).
if [[ $explicit_topic == 0 && ${#positionals[@]} -eq 1 && \
      ${positionals[0]} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && ${positionals[0]} != . && ${positionals[0]} != .. ]]; then
  topic=${positionals[0]}
  explicit_topic=1
  positionals=()
fi
if (( ${#positionals[@]} )); then
  printf 'ERROR: unexpected positional argument: %s\n' "${positionals[0]}" >&2
  echo 'ERROR: codex-window.sh launches a topic-bound CONTROLLER session and never pastes a brief; use codex-tmux.sh for an implementer brief' >&2
  exit 2
fi
if [[ $explicit_topic == 1 && -z $topic ]]; then
  echo 'ERROR: --topic needs a non-empty topic name' >&2
  exit 2
fi
# Carrier topic: CTX_TOPIC or the documented --name vbpub-<topic> shape.
carrier_topic=''
if [[ $explicit_topic == 0 ]]; then
  if [[ -n ${CTX_TOPIC:-} ]]; then
    carrier_topic=${CTX_TOPIC}
  elif [[ $name == vbpub-[A-Za-z0-9]* ]]; then
    _n=${name#vbpub-}
    [[ ! $_n =~ [^A-Za-z0-9._-] ]] && carrier_topic=$_n
  fi
  [[ -n $carrier_topic ]] && topic=$carrier_topic
fi

# --- receipts ---------------------------------------------------------------------------
receipt() { # $1 = receipt name; remaining = key=value fields
  local rname=$1 field
  shift
  printf 'receipt: %s' "$rname" >&2
  for field in "$@"; do printf ' %s' "$field" >&2; done
  printf '\n' >&2
}
receipt_lines=()
final_status=ok final_rc=0 final_reason=''
receipt_record() {
  local rname=$1 field line
  shift
  line="receipt: $rname"
  for field in "$@"; do line+=" $field"; done
  receipt_lines+=("$line")
  printf '%s\n' "$line" >&2
}
write_wait_receipt_file() {
  local path=$1 tmp line
  [[ -n $path ]] || return 0
  tmp=$path.tmp.$$
  {
    for line in "${receipt_lines[@]}"; do printf '%s\n' "$line"; done
    printf 'final status=%s rc=%s reason=%s\n' "$final_status" "$final_rc" "${final_reason:-none}"
  } > "$tmp" || { rm -f -- "$tmp"; return 1; }
  chmod 0600 -- "$tmp"
  mv -f -- "$tmp" "$path" || { rm -f -- "$tmp"; return 1; }
}
finish_wait() {
  final_status=ok final_rc=0 final_reason=''
  if (( $1 != 0 )); then final_status=failed final_rc=$1 final_reason=$2; fi
  write_wait_receipt_file "$wait_receipt" || printf 'ERROR: could not write the receipt file %s\n' "$wait_receipt" >&2
  exit "$1"
}

paste_seed_unsent() { # $1 pane, $2 prose file
  local pane=$1 file=$2 buffer=vbpub-seed-$$
  command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH' >&2; return 2; }
  [[ -f $file && -r $file ]] || { printf 'ERROR: seed prose file is unreadable: %s\n' "$file" >&2; return 2; }
  tmux load-buffer -b "$buffer" "$file" || { printf 'ERROR: tmux load-buffer failed for %s\n' "$file" >&2; return 2; }
  # NO send-keys Enter: seed prose is a quote block, UNSENT (claude-window parity).
  tmux paste-buffer -p -d -b "$buffer" -t "$pane" || { printf 'ERROR: tmux paste-buffer failed for %s\n' "$pane" >&2; return 2; }
  printf 'seed prose pasted UNSENT into %s from %s (Enter NOT sent; saved artifact: %s)\n' "$pane" "$file" "$file" >&2
  return 0
}

# Wait for the Codex TUI composer (codex-tmux.sh's measured frame geometry): a `›` composer
# row with no busy/starting marker. Returns 0 ready, 3 never ready (message printed), 2 bad
# timeout. Never pastes anything.
codex_wait_ready() { # $1 pane, $2 timeout seconds, $3 codex_home for the sign-in message
  local pane=$1 ready_timeout=$2 home_hint=${3:-the account home} ready=0 dead=0 frame state last=none tick
  [[ $ready_timeout =~ ^[0-9]+$ ]] || { printf 'ERROR: CTL_CODEX_WINDOW_READY_SECONDS is not a number: %s\n' "$ready_timeout" >&2; return 2; }
  for ((tick = 0; tick < ready_timeout; tick++)); do
    state=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || { dead=1; break; }
    if [[ $state == 1 ]]; then dead=1; break; fi
    # CTL-239: the pane-died hook respawns a live shell within one tick, so the transient
    # pane_dead=1 can be missed; the @vbpub_harness_exited marker is the durable exit evidence.
    if [[ $(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) == 1 ]]; then dead=1; break; fi
    frame=$(tmux capture-pane -p -t "$pane" 2>/dev/null) || true
    case $frame in
      *"Select login method"*|*"Sign in"*)
        printf 'ERROR: codex is asking to sign in; authenticate CODEX_HOME=%s first\n' "$home_hint" >&2
        return 3 ;;
      *"Update available"*)
        tmux send-keys -t "$pane" Down Down Enter; sleep 2; last=update; continue ;;
      *"trust the contents"*|*"Do you trust"*)
        tmux send-keys -t "$pane" y Enter; sleep 2; last=trust; continue ;;
      *"Switch to gpt-"*|*"rate limit"*)
        tmux send-keys -t "$pane" Down Down Enter; sleep 2; last=rate-limit; continue ;;
    esac
    if grep -qE 'Waiting for startup|esc cancel|esc to interrupt|tab to queue message|Queued follow-up inputs' <<<"$frame"; then
      last=busy
    elif grep -qE '^›' <<<"$frame"; then
      ready=1; break
    else
      last=no-composer
    fi
    sleep 1
  done
  if (( ready )); then return 0; fi
  if (( dead )); then
    printf 'ERROR: the codex pane %s exited before showing its composer; the pane is left open and readable\n' "$pane" >&2
    return 3
  fi
  case $last in
    busy)
      printf 'ERROR: the codex pane %s is still BUSY/STARTING after %s s (the capture shows a running or starting turn, not an idle composer); the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2 ;;
    *)
      printf 'ERROR: the codex pane %s did not show its composer within %s s; the pane is left open and readable (capture it: tmux capture-pane -p -t %s)\n' "$pane" "$ready_timeout" "$pane" >&2 ;;
  esac
  return 3
}

commit_registration() { # $1 topic, $2 session id, $3 state root, $4 repo root
  local c_topic=$1 c_session=$2 c_root=$3 c_repo=$4 err
  err=$(python3 -I "$SCRIPT_DIR/ctl-start.py" commit --topic "$c_topic" --session-id "$c_session" \
    --state-dir "$c_root" --repo-root "$c_repo" 2>&1 >/dev/null) || {
    printf 'ERROR: registration commit failed for topic %s session %s: %s\n' "$c_topic" "$c_session" "$err" >&2
    printf 'ERROR: rerun: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$c_topic" "$c_session" "$c_root" "$c_repo" >&2
    return 2
  }
  return 0
}

deliver_seed_or_exit() { # $1 pane, $2 prose file, $3 expected session id
  local d_pane=$1 file=$2 session=$3
  if ! paste_seed_unsent "$d_pane" "$file"; then
    receipt_record seed-not-pasted reason=paste-failed artifact="$file"
    finish_wait 2 paste-failed
  fi
  receipt_record seed-pasted-unsent topic="${topic_use:-}" pane="$d_pane" session_id="$session" artifact="$file"
}

# Internal detached waiter for the CURRENT-pane path: respawn-pane kills the launcher.
if (( wait_only )); then
  [[ -n $target_pane ]] || { echo 'ERROR: internal waiter needs --pane' >&2; exit 2; }
  ready_timeout=${wait_timeout:-${CTL_CODEX_WINDOW_READY_SECONDS:?CTL_CODEX_WINDOW_READY_SECONDS is not set (see .env.controller)}}
  codex_wait_ready "$target_pane" "$ready_timeout" "$wait_codex_home" || finish_wait 3 ready-timeout
  receipt_record session-ready topic="${commit_topic:-}" pane="$target_pane" session_id="${wait_session:-$commit_session}" generation="${wait_session:-$commit_session}"
  if [[ -n $commit_topic && -n $commit_session && -n $commit_state_dir ]]; then
    commit_registration "$commit_topic" "$commit_session" "$commit_state_dir" "$commit_repo" || finish_wait 2 commit-failed
    receipt_record registration-committed topic="$commit_topic" session_id="$commit_session"
  fi
  if [[ -n $wait_prose_file ]]; then
    topic_use=${commit_topic:-}
    deliver_seed_or_exit "$target_pane" "$wait_prose_file" "${wait_session:-$commit_session}"
  fi
  finish_wait 0 ok
fi

# --- configuration (centralised; loud refusal, no inline defaults) ----------------------
model=${model_opt:-${CTL_MODEL_WINDOW_OPENAI:?CTL_MODEL_WINDOW_OPENAI is not configured (see .env.controller)}}
account_raw=${account_opt:-${CTL_ACCOUNT_WINDOW_OPENAI:?CTL_ACCOUNT_WINDOW_OPENAI is not configured (see .env.controller)}}
case $account_raw in
  codex:*) account_label=$account_raw ;;
  *:*) printf 'ERROR: --account %s is not a codex account label (use github2 or codex:<account>)\n' "$account_raw" >&2; exit 2 ;;
  *) account_label=codex:$account_raw ;;
esac
shell_commands=${CTL_PANE_SHELL_COMMANDS:?CTL_PANE_SHELL_COMMANDS is not configured (see .env.controller)}
exit_shell=${CTL_PANE_EXIT_SHELL:?CTL_PANE_EXIT_SHELL is not configured (see .env.controller)}
ready_timeout_opt=${CTL_CODEX_WINDOW_READY_SECONDS:?CTL_CODEX_WINDOW_READY_SECONDS is not set (see .env.controller)}

[[ -d $cwd ]] || { printf 'ERROR: --cwd is not a directory: %s\n' "$cwd" >&2; exit 2; }
if [[ -n $target_pane && $want_new_window -eq 1 ]]; then
  echo 'ERROR: --pane and --new-window are mutually exclusive' >&2; exit 2
fi
if (( ignore_tmux )) && [[ -n $prose_from ]]; then
  echo 'REFUSED: --prose-from cannot be combined with --ignore-tmux: prose seeding needs the tmux pane composer (it is never silently dropped)' >&2
  exit 2
fi
if [[ -z $topic ]]; then
  echo 'ERROR: codex-window.sh starts a controller session bound to a topic: pass --topic NAME (or one positional <topic>)' >&2
  exit 2
fi
if [[ $explicit_topic == 1 && -z $topic ]]; then
  echo 'ERROR: --topic needs a non-empty topic name' >&2; exit 2
fi
if [[ -n $effort ]]; then
  case $effort in
    minimal|low|medium|high|xhigh|max) ;;
    *) echo 'ERROR: --effort must be one of minimal, low, medium, high, xhigh, max' >&2; exit 2 ;;
  esac
fi
if [[ ! $ready_timeout_opt =~ ^[0-9]+$ ]]; then
  printf 'ERROR: CTL_CODEX_WINDOW_READY_SECONDS is not a number: %s\n' "$ready_timeout_opt" >&2; exit 2
fi
command -v codex >/dev/null 2>&1 || { echo 'ERROR: codex is not on PATH' >&2; exit 2; }

# Resolve the account label through the ONE registry (model-defaults.json beside this script).
acct_err=$(mktemp "${TMPDIR:-/tmp}/codex-window-acct.XXXXXX") || { echo 'ERROR: cannot create a temporary file' >&2; exit 2; }
codex_home=$(python3 "$SCRIPT_DIR/account-home.py" "$account_label" 2>"$acct_err") || {
  cat "$acct_err" >&2 2>/dev/null || true
  rm -f -- "$acct_err"
  printf 'ERROR: unknown codex account: %s (see model-defaults.json)\n' "$account_label" >&2
  exit 2; }
rm -f -- "$acct_err"

# --- tmux preflight (nothing created before this passes) --------------------------------
pane=''
dead=''
cmd=''
target_mode=''
current_session=''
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
    tmux set-option -w -t "$pane" remain-on-exit on 2>/dev/null || {
      printf 'ERROR: tmux could not set remain-on-exit on %s; refusing to respawn the pane\n' "$pane" >&2
      exit 2; }
  fi
fi

# --- topic preparation through the ONE creator (ctl-start.py; commit is deferred) ------
state_root_out=''
session_dir_out=''
prose_path_out=''
session_id_use=''
if [[ -z $session_id_opt ]]; then
  session_id_opt=$(python3 -I -c 'import uuid; print(uuid.uuid4())')
fi
need_commit=0
prep_repo=${repo_root_opt:-$SCRIPT_DIR/../..}
prep_state=${state_dir_opt:-${CTL_STATE_ROOT:-${CTX_STATE_DIR:-}}}
prep_args=(prepare --topic "$topic" --session-id "$session_id_opt" --harness codex --account "$account_label" --repo-root "$prep_repo")
[[ -n $prose_from ]] && prep_args+=(--prose-from "$prose_from")
[[ -n $prep_state ]] && prep_args+=(--state-dir "$prep_state")
prep_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${prep_args[@]}") || {
  echo 'ERROR: topic preparation failed for codex controller; nothing started' >&2; exit 2; }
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
[[ -n $topic_use && -n $state_root_out ]] && need_commit=1

if [[ -z $name ]]; then name=vbpub-$topic_use; fi

launch=(env "CODEX_HOME=$codex_home" codex -m "$model")
[[ -n $effort ]] && launch+=(-c "model_reasoning_effort=\"$effort\"")
shell_quote() { printf '%s' "$1" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/"; }
pane_env=("RESUME_READ_STATE=$state_root_out" "CTX_STATE_DIR=$state_root_out" \
  "CTL_SESSION_DIR=$session_dir_out" "CTL_SESSION_ID=$session_id_use" "CTX_TOPIC=$topic_use")
(( need_commit )) && pane_env+=("CTL_REGISTER_DEFERRED=1")

if (( ignore_tmux )); then
  printf 'WARN: --ignore-tmux: running codex directly in this shell; registration is NOT committed and unavailable without a tmux pane: prose seeding, pane survival, pane read/steer\n' >&2
  if (( need_commit )); then
    printf 'WARN: after codex shows its composer, register with: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" >&2
  fi
  for assignment in "${pane_env[@]}"; do export "${assignment?}"; done
  receipt process-started topic="${topic_use:--}" pane=- mode=direct session_id="${session_id_use}"
  exec "${launch[@]}"
fi

pane_command=
for arg in "${launch[@]}"; do
  [[ -n $pane_command ]] && pane_command+=' '
  pane_command+=$(shell_quote "$arg")
done
full_command="env"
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
  # CTL-239: when the harness exits, the pane RETURNS TO A LIVE SHELL (pane-died hook) instead
  # of staying a dead corpse; a failed registration aborts before the harness is spawned.
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || {
    tmux kill-pane -t "$pane" 2>/dev/null || true
    exit 2; }
elif [[ $target_mode == current ]]; then
  # CTL-239: the pane returns to a live shell when the harness exits (registered before respawn
  # so the hook is in place the moment the harness can exit).
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || exit 2
  log_file=${TMPDIR:-/tmp}/vbpub-codex-wait-${pane#%}-$$.log
  receipt_file=${TMPDIR:-/tmp}/vbpub-codex-wait-${pane#%}-$$.receipt
  waiter_cmd=(env bash "${BASH_SOURCE[0]}" --_wait-ready --pane "$pane" --_ready-timeout "$ready_timeout_opt" --_receipt-file "$receipt_file" --_session-id "$session_id_use" --_codex-home "$codex_home")
  [[ -n $prose_path_out ]] && waiter_cmd+=(--_prose-file "$prose_path_out")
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
  receipt process-started topic="${topic_use:--}" pane="$pane" mode=respawned-current-pane session_id="$session_id_use" receipt_file="$receipt_file"
  printf 'launched: account=%s model=%s topic=%s pane=%s readiness-waiter-log=%s receipt-file=%s session-id=%s\n' \
    "$account_label" "$model" "${topic_use:--}" "$pane" "$log_file" "$receipt_file" "$session_id_use" >&2
  printf '%s\n' "$pane"
  exit 0
else
  # CTL-239: explicit --pane target: the hook is registered before the harness replaces the shell.
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || exit 2
  tmux respawn-pane -k -t "$pane" -c "$cwd" "$full_command" || {
    printf 'ERROR: tmux could not respawn pane %s\n' "$pane" >&2; exit 2; }
fi

receipt process-started topic="${topic_use:--}" pane="$pane" mode=fresh-topic session_id="$session_id_use"
codex_wait_ready "$pane" "$ready_timeout_opt" "$codex_home" || exit 3
receipt session-ready topic="${topic_use:--}" pane="$pane" session_id="$session_id_use" generation="$session_id_use"
if (( need_commit )); then
  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {
    if [[ $target_mode == new-window ]]; then
      tmux kill-pane -t "$pane" 2>/dev/null || true
      printf 'ERROR: the newly created window %s was killed because the registration commit failed; nothing registered\n' "$pane" >&2
    fi
    exit 2
  }
  receipt registration-committed topic="$topic_use" session_id="$session_id_use"
fi
if [[ -n $prose_path_out ]]; then
  if ! paste_seed_unsent "$pane" "$prose_path_out"; then
    receipt seed-not-pasted reason=paste-failed artifact="$prose_path_out"
    exit 2
  fi
  receipt seed-pasted-unsent topic="${topic_use:--}" pane="$pane" session_id="$session_id_use" artifact="$prose_path_out"
fi
printf 'launched: account=%s model=%s mode=fresh-topic topic=%s pane=%s window=%s\n' \
  "$account_label" "$model" "${topic_use:--}" "$pane" "${name:-}" >&2
printf '%s\n' "$pane"
