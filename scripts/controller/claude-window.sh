#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config/help helper is sourced by path, not followed
# claude-window.sh — launch a Claude Code session in a tmux pane (controller start/resume or worker).
# Usage:
#   claude-window.sh --topic NAME [--account LABEL] [--pane %N|NAME|--new-window] [--prose-from OLD-ID] [options]
#   claude-window.sh NAME [options]   (a lone positional <topic> on a fresh start is the topic, same as --topic NAME)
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
#     --ignore-tmux because prose seeding needs the pane composer. It REQUIRES a topic, known from
#     --topic NAME, a lone positional NAME, CTX_TOPIC, or --name vbpub-<topic>; with none of those
#     it REFUSES loudly (exit 2) naming the missing --topic and the correct invocation -- prose is
#     never silently dropped and the topic word is never forwarded to the harness as a prompt (CTL-237).
#   * A lone positional NAME on a fresh start is accepted AS the topic (like --topic NAME), not
#     forwarded into the harness's arguments.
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
#   --topic NAME                 controller topic (or give NAME as the single positional word on start)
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
#   ARGS...                      remaining arguments passed to the harness unchanged (except a
#                                lone positional plain topic word on start, which is the topic)
#
# Exit codes: 0 launched (pane id printed); 2 usage refusal/unknown account/not in tmux/target
# pane not replaceable/prose refused/prep or registration commit failed (nothing started, or the
# newly launched pane was killed when the post-readiness commit failed) or the seed paste failed
# (seed-not-pasted receipt, saved artifact kept, registration stands); 3 the window never
# reached an idle prompt box within the timeout or exited (pane left open and readable, NOT killed;
# nothing registered or pasted).
#
# Receipts (review #2 finding 4; same ordered shape as pi-ctl-launch.sh): `receipt: process-started`,
# `session-ready` (idle EMPTY prompt box; bound to session_id), `registration-committed`,
# `seed-pasted-unsent` or `seed-not-pasted reason=... artifact=...`. Order: wait ready -> commit ->
# paste. On the CURRENT-pane path this script returns before the launch finishes; its stderr line
# names `receipt-file=<path>` written atomically by the detached --_wait-ready waiter with the
# remaining receipts plus `final status=ok|failed rc=<n> reason=<slug>`.
set -uo pipefail

usage() { controller_help_page "${BASH_SOURCE[0]}"; }

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) usage; exit 0 ;; esac
controller_load_config || exit 2

account=${CTL_ACCOUNT_WINDOW_CLAUDE:?CTL_ACCOUNT_WINDOW_CLAUDE is not configured (see .env.controller)}
shell_commands=${CTL_PANE_SHELL_COMMANDS:?CTL_PANE_SHELL_COMMANDS is not configured (see .env.controller)}
exit_shell=${CTL_PANE_EXIT_SHELL:?CTL_PANE_EXIT_SHELL is not configured (see .env.controller)}
# CTL-238: explicit picker overrides (a caller value always wins and is explained).
account_explicit=0
pick_hint=''
pick_route=''
pick_effort=''
pick_model=''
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
wait_session=''
wait_receipt=''
commit_topic=''
commit_session=''
commit_state_dir=''
commit_repo=''
state_dir_opt=''
repo_root_opt=''
harness_args=()
positionals=()
while (($#)); do
  case $1 in
    --account) (($# >= 2)) || { echo 'ERROR: --account needs a label' >&2; exit 2; }; account=$2; account_explicit=1; shift ;;
    --account=*) account=${1#--account=}; account_explicit=1 ;;
    # CTL-238 picker overrides: --hint/--route feed the picker; --model is ALSO forwarded
    # to the harness (claude accepts it); --effort is recorded/explained only.
    --hint) (($# >= 2)) || { echo 'ERROR: --hint needs a route' >&2; exit 2; }; pick_hint=$2; shift ;;
    --hint=*) pick_hint=${1#*=} ;;
    --route) (($# >= 2)) || { echo 'ERROR: --route needs a route' >&2; exit 2; }; pick_route=$2; shift ;;
    --route=*) pick_route=${1#*=} ;;
    --effort) (($# >= 2)) || { echo 'ERROR: --effort needs a value' >&2; exit 2; }; pick_effort=$2; shift ;;
    --effort=*) pick_effort=${1#*=} ;;
    --model) (($# >= 2)) || { echo 'ERROR: --model needs a value' >&2; exit 2; }; pick_model=$2; harness_args+=(--model "$2"); shift ;;
    --model=*) pick_model=${1#*=}; harness_args+=("$1") ;;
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
    --_session-id) (($# >= 2)) || { echo 'ERROR: --_session-id needs an id' >&2; exit 2; }; wait_session=$2; shift ;;
    --_receipt-file) (($# >= 2)) || { echo 'ERROR: --_receipt-file needs a path' >&2; exit 2; }; wait_receipt=$2; shift ;;
    --_commit-topic) (($# >= 2)) || { echo 'ERROR: --_commit-topic needs a topic' >&2; exit 2; }; commit_topic=$2; shift ;;
    --_commit-session) (($# >= 2)) || { echo 'ERROR: --_commit-session needs a session id' >&2; exit 2; }; commit_session=$2; shift ;;
    --_commit-state-dir) (($# >= 2)) || { echo 'ERROR: --_commit-state-dir needs a directory' >&2; exit 2; }; commit_state_dir=$2; shift ;;
    --_commit-repo) (($# >= 2)) || { echo 'ERROR: --_commit-repo needs a directory' >&2; exit 2; }; commit_repo=$2; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; harness_args+=("$@"); break ;;
    *) positionals+=("$1") ;;
  esac
  shift
done
# CTL-237: a LONE positional plain topic word on a fresh start is the TOPIC (like --topic NAME).
# It is never forwarded into the harness as the first prompt: `ctl -H claude start --prose-from
# ID harness-audit` used to drop the prose AND type the bare topic name into the composer.
# A --topic caller, a resume, or any non-topic-word/multiple positional keeps forwarding unchanged.
if [[ $mode == start && $explicit_topic == 0 && ${#positionals[@]} -eq 1 && \
      ${positionals[0]} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && ${positionals[0]} != . && ${positionals[0]} != .. ]]; then
  topic=${positionals[0]}
  explicit_topic=1
  positionals=()
fi
if (( ${#positionals[@]} )); then
  harness_args+=("${positionals[@]}")
fi

# --- Receipts (review #2 finding 4) -----------------------------------------------------------
# Ordered launch receipts printed identically by claude-window.sh, pi-ctl-launch.sh and the
# detached waiters (`receipt: <name> key=value...` on stderr):
#   process-started        the harness process was spawned (tmux create/respawn or direct exec)
#   session-ready          the idle, EMPTY prompt box was observed; carries session=<expected id>
#                          (the launch generation: a ready receipt naming another id does not
#                          satisfy this launch)
#   registration-committed the topic's row is registered in sessions/index.tsv (only when committed)
#   seed-pasted-unsent     the saved seed-prose.md was pasted UNSENT (Enter NOT sent)
#   seed-not-pasted reason=<why> artifact=<saved path>   the saved seed was kept, NOT pasted (exit 2)
# One rule for both launchers: commit registration AFTER readiness is confirmed, BEFORE paste; a
# paste refusal keeps the saved artifact and the registration and exits 2.
receipt() { # $1 = receipt name; remaining = key=value fields
  local name=$1 field
  shift
  printf 'receipt: %s' "$name" >&2
  for field in "$@"; do printf ' %s' "$field" >&2; done
  printf '\n' >&2
}
# Detached-waiter receipt file: the waiter owns session-ready, registration-committed and seed-*
# receipts and writes them plus `final status=ok|failed rc=<n> reason=<slug>` ATOMICALLY at the
# end (temp + rename), so a reader never sees a partial receipt file.
receipt_lines=()
final_status=ok final_rc=0 final_reason=''
receipt_record() { # print + keep for the receipt file
  local name=$1 field line
  shift
  line="receipt: $name"
  for field in "$@"; do line+=" $field"; done
  receipt_lines+=("$line")
  printf '%s\n' "$line" >&2
}
write_wait_receipt_file() { # $1 = path; atomic temp + rename, mode 0600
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
finish_wait() { # $1 exit code, $2 reason slug: record final status, write the receipt file, exit
  final_status=ok final_rc=0 final_reason=''
  if (( $1 != 0 )); then final_status=failed final_rc=$1 final_reason=$2; fi
  write_wait_receipt_file "$wait_receipt" || printf 'ERROR: could not write the receipt file %s\n' "$wait_receipt" >&2
  exit "$1"
}

paste_seed_unsent() { # $1 pane, $2 prose file: 0 only after BOTH tmux calls succeeded
  local pane=$1 file=$2 buffer=vbpub-seed-$$
  command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH' >&2; return 2; }
  [[ -f $file && -r $file ]] || { printf 'ERROR: seed prose file is unreadable: %s\n' "$file" >&2; return 2; }
  tmux load-buffer -b "$buffer" "$file" || { printf 'ERROR: tmux load-buffer failed for %s\n' "$file" >&2; return 2; }
  # NO send-keys Enter: the operator adds their own instructions after the quote block and presses Enter.
  tmux paste-buffer -p -d -b "$buffer" -t "$pane" || { printf 'ERROR: tmux paste-buffer failed for %s\n' "$pane" >&2; return 2; }
  printf 'seed prose pasted UNSENT into %s from %s (Enter NOT sent; saved artifact: %s)\n' "$pane" "$file" "$file" >&2
  return 0
}

# Wait for the harness's idle, EMPTY prompt box (evidence required BEFORE the commit and BEFORE
# any paste). Exit 2 = bad timeout; exit 3 = never ready (pane left open/readable): dead, not
# logged in, busy, non-empty input row, or no box.
claude_wait_ready() { # $1 pane, $2 account, $3 timeout
  local pane=$1 acct=$2 ready_timeout=$3 ready=0 dead=0 frame state tick
  [[ $ready_timeout =~ ^[0-9]+$ ]] || { printf 'ERROR: CTL_CLAUDE_WINDOW_READY_SECONDS is not a number: %s\n' "$ready_timeout" >&2; exit 2; }
  for ((tick = 0; tick < ready_timeout; tick++)); do
    state=$(tmux display-message -p -t "$pane" '#{pane_dead}' 2>/dev/null) || { dead=1; break; }
    if [[ $state == 1 ]]; then dead=1; break; fi
    # CTL-239: the pane-died hook respawns a live shell within one tick, so the transient
    # pane_dead=1 can be missed; the @vbpub_harness_exited marker is the durable exit evidence.
    if [[ $(tmux display-message -p -t "$pane" '#{@vbpub_harness_exited}' 2>/dev/null) == 1 ]]; then dead=1; break; fi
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

# Seed delivery AFTER commit (one order for both launchers): paste UNSENT; on ANY refusal keep
# the saved artifact, print seed-not-pasted + a seed-not-pasted receipt naming reason and artifact,
# and exit 2 (the registration already committed stands).
deliver_seed_or_exit() { # $1 pane, $2 prose file, $3 expected session id
  local pane=$1 file=$2 session=$3
  if ! paste_seed_unsent "$pane" "$file"; then
    receipt_record seed-not-pasted reason=paste-failed artifact="$file"
    finish_wait 2 paste-failed
  fi
  receipt_record seed-pasted-unsent topic="${topic_use:-}" pane="$pane" session_id="$session" artifact="$file"
}

# Internal detached waiter for the CURRENT pane path: tmux respawn-pane kills the launching
# script, so this process (started with setsid) waits for readiness, COMMITS the registration,
# then pastes the seed prose (the launcher that started it is already gone and printed only the
# pane id + the receipt file path). It owns the remaining receipts and the receipt file.
if (( wait_only )); then
  [[ -n $target_pane ]] || { echo 'ERROR: internal waiter needs --pane' >&2; exit 2; }
  ready_timeout=${wait_timeout:-${CTL_CLAUDE_WINDOW_READY_SECONDS:?CTL_CLAUDE_WINDOW_READY_SECONDS is not set (see .env.controller)}}
  claude_wait_ready "$target_pane" "$account" "$ready_timeout"
  receipt_record session-ready topic="${commit_topic:-}" pane="$target_pane" session_id="${wait_session:-$commit_session}" generation="${wait_session:-$commit_session}"
  if [[ -n $commit_topic && -n $commit_session && -n $commit_state_dir ]]; then
    commit_registration "$commit_topic" "$commit_session" "$commit_state_dir" "$commit_repo" || finish_wait 2 commit-failed
    receipt_record registration-committed topic="$commit_topic" session_id="$commit_session"
  fi
  if [[ -n $wait_prose_file ]]; then
    deliver_seed_or_exit "$target_pane" "$wait_prose_file" "${wait_session:-$commit_session}"
  fi
  finish_wait 0 ok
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
# CTL-237: --prose-from needs a topic (to prepare the session and render the prose block for that
# role). With none from --topic, the positional, CTX_TOPIC or --name vbpub-<topic>, refuse loudly
# with the correct invocation -- never silently drop the prose and never forward the word as a prompt.
if [[ -n $prose_from && -z $topic ]]; then
  echo 'ERROR: --prose-from requires a topic: pass --topic <topic> (or one positional <topic>), set CTX_TOPIC, or name the window --name vbpub-<topic>' >&2
  printf 'ERROR: correct invocation: ctl -H claude start --topic <topic> --prose-from %s\n' "$prose_from" >&2
  exit 2
fi

# CTL-238: the limit-aware picker. On a FRESH start with no explicit --account the picker
# (ctl-pick.py, probe-free) chooses the account; the static CTL_ACCOUNT_WINDOW_CLAUDE default
# is the LAST fallback when the picker refuses (no agctl, no eligible route, CTL_PICK=off).
# A resume never re-picks: the session keeps the account it was launched on.
pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
case $pick_enabled in on|off) ;; *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; exit 2 ;; esac
# A claude-window start is a CONTROLLER conversation (the worker path is h-claude-job.sh), so
# the pick role follows the policy role `controller`; an explicit --role flag is not added
# because `-r` on this launcher targets worker roles through AGENT_ROLE, which the policy
# names `implementer/reviewer` and which a controller start must not inherit from .env.
pick_role=controller
pick_receipt=''
if [[ $pick_enabled == on && $mode == start && $account_explicit == 0 ]]; then
  pick_args=(--role "$pick_role" --json)
  [[ -n $pick_model ]] && pick_args+=(--model "$pick_model")
  [[ -n $pick_effort ]] && pick_args+=(--effort "$pick_effort")
  [[ -n $pick_hint ]] && pick_args+=(--hint "$pick_hint")
  [[ -n $pick_route ]] && pick_args+=(--route "$pick_route")
  pick_json=''
  if pick_json=$(python3 "$SCRIPT_DIR/ctl-pick.py" "${pick_args[@]}" 2>/dev/null) && [[ -n $pick_json ]]; then
    pick_account=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("account",""))' "$pick_json" 2>/dev/null) || pick_account=''
    case $pick_account in
      opendesign:*|anthropic:*)
        account=$pick_account
        pick_receipt=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print("receipt: pick role={} route={} account={} model={} effort={} source={} reason={}".format(d.get("role",""),d.get("route",""),d.get("account",""),d.get("model",""),d.get("effort",""),d.get("source",""),d.get("reason") or "none"))' "$pick_json" 2>/dev/null) || pick_receipt='' ;;
      '') : ;; # picker answered without an account: keep the static default
      *) printf 'claude-window: picker chose account %s, which is not a Claude route; keeping the configured default %s\n' "$pick_account" "$account" >&2 ;;
    esac
  fi
fi
if [[ -n $pick_receipt ]]; then printf '%s\n' "$pick_receipt" >&2; fi
if [[ $pick_enabled == off && ( -n $pick_hint || -n $pick_route ) ]]; then
  printf 'claude-window: CTL_PICK=off; --hint/--route are not applied (account is the configured default)\n' >&2
fi
# An explicit --account/--model/--effort override is honoured and explained.
if [[ $account_explicit == 1 || -n $pick_effort || -n $pick_model || -n $pick_hint || -n $pick_route ]]; then
  ov_reason=''
  [[ $account_explicit == 1 ]] && ov_reason="${ov_reason:+$ov_reason; }explicit --account $account"
  [[ -n $pick_model ]] && ov_reason="${ov_reason:+$ov_reason; }explicit --model $pick_model"
  [[ -n $pick_effort ]] && ov_reason="${ov_reason:+$ov_reason; }explicit --effort $pick_effort"
  [[ -n $pick_hint ]] && ov_reason="${ov_reason:+$ov_reason; }hint $pick_hint"
  [[ -n $pick_route ]] && ov_reason="${ov_reason:+$ov_reason; }explicit --route $pick_route"
  [[ -n $pick_model ]] && pick_receipt_line=override || pick_receipt_line=override
  if [[ -n $ov_reason && -z $pick_receipt ]]; then
    printf 'receipt: pick role=%s route=%s account=%s model=%s effort=%s source=override reason=%s\n' \
      "$pick_role" "${pick_route:--}" "$account" "${pick_model:--}" "${pick_effort:--}" "$ov_reason" >&2
  fi
fi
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
  # --prose-from with a CARRIER topic (CTX_TOPIC / --name vbpub-<topic>) also prepares and commits
  # the topic's session: prose is never silently dropped just because --topic was not spelled.
  if [[ $explicit_topic == 1 || -n $prose_from ]]; then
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
# REVIEW FINDING 5: a managed launch with a prepared session owns the registration and commits
# it only after confirmed readiness (the same deferred ownership contract as the Pi launcher's
# CTL_REGISTER_DEFERRED=1). The hook's SessionStart must not write sessions/index.tsv or seed the
# prepared dir before that commit (the settings now fire SessionStart on startup|resume|compact).
(( need_commit )) && pane_env+=("CTL_REGISTER_DEFERRED=1")
env_unset='-u CLAUDE_CODE_SESSION_ID -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_SSE_PORT'
expected_session=${session_id_use:-${resume_id:-}}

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
  receipt process-started topic="${topic_use:--}" pane=- mode=direct session_id="${expected_session:--}"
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
  # CTL-239: when the harness exits, the pane RETURNS TO A LIVE SHELL (pane-died hook) instead
  # of staying a dead corpse; a failed registration aborts before the harness is spawned.
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || {
    tmux kill-pane -t "$pane" 2>/dev/null || true
    exit 2; }
elif [[ $target_mode == current ]]; then
  # CTL-239: the pane returns to a live shell when the harness exits (registered before respawn
  # so the hook is in place the moment the harness can exit).
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || exit 2
  # respawn-pane kills this launcher (it runs in the replaced pane): detach the readiness/commit/
  # paste waiter before respawning. The waiter writes its receipts + final status atomically to
  # the receipt file named on the launcher's stderr line (review #2 finding 4).
  log_file=${TMPDIR:-/tmp}/vbpub-claude-wait-${pane#%}-$$.log
  receipt_file=${TMPDIR:-/tmp}/vbpub-claude-wait-${pane#%}-$$.receipt
  waiter_cmd=(env bash "${BASH_SOURCE[0]}" --_wait-ready --pane "$pane" --account "$account" --_ready-timeout "$ready_timeout_opt" --_receipt-file "$receipt_file" --_session-id "$expected_session")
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
  receipt process-started topic="${topic_use:--}" pane="$pane" mode=respawned-current-pane session_id="${expected_session:--}" receipt_file="$receipt_file"
  printf 'launched: account=%s mode=%s topic=%s pane=%s readiness-waiter-log=%s receipt-file=%s session-id=%s\n' \
    "$account" "$mode_label" "${topic_use:--}" "$pane" "$log_file" "$receipt_file" "${expected_session:--}" >&2
  if [[ -n $prose_path_out ]]; then
    printf 'seed prose will be pasted UNSENT into %s by the waiter (Enter NOT sent); saved artifact: %s\n' "$pane" "$prose_path_out" >&2
  fi
  printf '%s\n' "$pane"
  exit 0
else
  # CTL-239: explicit --pane target: the hook is registered before the harness replaces the shell.
  controller_pane_exit_shell_hook "$pane" "$cwd" "$exit_shell" || exit 2
  tmux respawn-pane -k -t "$pane" -c "$cwd" "$full_command" || {
    printf 'ERROR: tmux could not respawn pane %s\n' "$pane" >&2; exit 2; }
fi
# Order (one rule for both launchers, review #2 finding 4): wait for the idle EMPTY prompt box ->
# receipt session-ready (bound to this session id) -> commit registration -> paste seed UNSENT.
receipt process-started topic="${topic_use:--}" pane="$pane" mode="$mode_label" session_id="${expected_session:--}"
claude_wait_ready "$pane" "$account" "$ready_timeout_opt"
receipt session-ready topic="${topic_use:--}" pane="$pane" session_id="${expected_session:--}" generation="$expected_session"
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
  receipt seed-pasted-unsent topic="${topic_use:--}" pane="$pane" session_id="${expected_session:--}" artifact="$prose_path_out"
fi
printf 'launched: account=%s mode=%s topic=%s pane=%s window=%s\n' \
  "$account" "$mode_label" "${topic_use:--}" "$pane" "${name:-}" >&2
printf '%s\n' "$pane"
