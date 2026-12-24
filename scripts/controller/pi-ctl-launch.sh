#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: pi-ctl-launch.sh [--print-command] [--fresh] [--pane %N]
                        [--provider P --model M --thinking T] <role>

Start or resume a pi sub-controller in tmux. PI_CTL_PROVIDER accepts
opendesign_volker (default) or opendesign_github2.

--pane %N  start the harness in an EXISTING pane instead of making one. The pane
           must be DEAD (its child already exited); a live pane is refused, never
           replaced. The pane id is preserved across the respawn.

--provider/--model/--thinking
           name the ROUTE this launch runs, overriding PI_CTL_PROVIDER /
           PI_CTL_MODEL / PI_CTL_THINKING (AGC-20). This is how a session restarts
           ITSELF onto another account, model or effort in the pane it already
           occupies: the env files describe the DEFAULT, and a self-restart names
           a different tuple deliberately. A caller-named value always beats the
           configured one -- the kit's established precedence (a host value is a
           default, never an override).

--agent-dir PATH
           the pi AGENT DIRECTORY this launch selects (AGC-32). A SUBSCRIPTION
           account is not chosen by an API key at all: pi reads its credentials
           from $PI_CODING_AGENT_DIR (default $HOME/.pi/agent), so two accounts
           with the same provider and model are distinguishable ONLY by this
           path. Without it a subscription route cannot be launched into a pane
           and route-resolve.sh refuses that shape rather than relaunching onto
           a different account. The path must be ABSOLUTE or start with ~/ (the
           pi-impl.sh rule, for the same reason: it becomes a launch path).
           An API-key route does NOT need it, and passing one there is refused
           -- the token already selects the account, and a second selector
           would be a second opinion about which credential pi uses.
EOF
}

print_command=0
fresh=0
target_pane=
role=
# AGC-20: the route a SELF-RESTART names. Empty means "use the configured value",
# which is the ordinary launch; a value here is a caller-named override, so it must
# win over the env file exactly as every other caller-named value does in this kit.
route_provider=''
route_model=''
route_thinking=''
# AGC-32: the SUBSCRIPTION account's selector. Absent means "this launch uses the provider's
# API-key dialect", which is every launch that existed before this flag.
route_agent_dir=''
while (($#)); do
  case $1 in
    --print-command) print_command=1 ;;
    --fresh) fresh=1 ;;
    --agent-dir)
      (($# >= 2)) || { echo 'ERROR: --agent-dir needs a path' >&2; exit 2; }
      # An EMPTY value is not "no selector": it would read as absent and launch the API-key
      # dialect this subscription route exists to avoid, with NO error anywhere.
      [[ -n $2 ]] || { echo 'ERROR: --agent-dir needs a non-empty path' >&2; exit 2; }
      route_agent_dir=$2
      shift
      ;;
    --provider|--model|--thinking)
      flag=$1
      (($# >= 2)) || { echo "ERROR: $flag needs a value" >&2; exit 2; }
      case $flag in
        --provider) route_provider=$2 ;;
        --model) route_model=$2 ;;
        --thinking) route_thinking=$2 ;;
      esac
      shift
      ;;
    --provider=*|--model=*|--thinking=*)
      case $1 in
        --provider=*) route_provider=${1#--provider=} ;;
        --model=*) route_model=${1#--model=} ;;
        --thinking=*) route_thinking=${1#--thinking=} ;;
      esac
      ;;
    --agent-dir=*)
      # The `=` form gets the same empty-value refusal as the space form.
      [[ -n ${1#--agent-dir=} ]] || { echo 'ERROR: --agent-dir needs a non-empty path' >&2; exit 2; }
      route_agent_dir=${1#--agent-dir=}
      ;;
    --pane)
      (($# >= 2)) || { echo 'ERROR: --pane needs a pane id (%N)' >&2; exit 2; }
      target_pane=$2
      shift
      ;;
    --pane=*)
      target_pane=${1#--pane=}
      ;;
    --help|-h) usage; exit 0 ;;
    --*) usage; exit 2 ;;
    *)
      if [[ -n $role ]]; then usage; exit 2; fi
      role=$1
      ;;
  esac
  shift
done
[[ -z $target_pane || $target_pane =~ ^%[0-9]+$ ]] || {
  printf 'ERROR: --pane takes a tmux pane id of the form %%N, not %q\n' "$target_pane" >&2
  exit 2
}
# AGC-32: the agent directory becomes a LAUNCH path, so it is validated the way pi-impl.sh
# validates its own (absolute, or `~/` for the run user's home): a relative path would resolve
# against whatever cwd the pane happened to inherit, and the wrong directory is a different
# ACCOUNT, not a broken path.
# `~/` below is a PATTERN, not an expansion: it is accepted as a SPELLING (pi resolves it under
# the run user's home), exactly as pi-impl.sh's own check does.
# shellcheck disable=SC2088
if [[ -n $route_agent_dir ]]; then
  case $route_agent_dir in
    /*) ;;
    '~/'*) ;;
    *) printf 'ERROR: --agent-dir must be an absolute path or start with ~/ (got %q)\n' "$route_agent_dir" >&2
       exit 2 ;;
  esac
fi
[[ -n $role ]] || { usage; exit 2; }
[[ $role =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || {
  printf 'ERROR: invalid controller role name: %s\n' "$role" >&2
  exit 2
}

command -v flock >/dev/null 2>&1 || {
  echo 'ERROR: flock is required to hold the controller session lock' >&2
  exit 2
}

reject_symlink_components() {
  local candidate=$1 current=/ rest component
  [[ $candidate == /* ]] || return 1
  rest=${candidate#/}
  while [[ -n $rest ]]; do
    if [[ $rest == */* ]]; then
      component=${rest%%/*}
      rest=${rest#*/}
    else
      component=$rest
      rest=
    fi
    [[ -z $component || $component == . ]] && continue
    if [[ $component == .. ]]; then
      current=${current%/*}
      [[ -n $current ]] || current=/
      continue
    fi
    if [[ $current == / ]]; then current=/$component; else current=$current/$component; fi
    [[ ! -L $current ]] || return 1
  done
  return 0
}

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# A PATH SEAM, in the same class as KEEPALIVE_PROC: it decides WHERE this launcher looks, never
# WHAT it launches, and its absence has the derived answer. It exists because the root is derived
# from $BASH_SOURCE, so a mutant staged outside the repo could never run at all -- it died at
# `git -C ... rev-parse` ("not a git repository", measured 2026-12-15) instead of on the change it
# carries, and a kill that proves nothing is worse than no mutant.
REPO_ROOT=${PI_CTL_REPO_ROOT:-$(cd -- "$SCRIPT_DIR/../.." && pwd -P)}
COMMON_GIT_DIR=$(git -C "$REPO_ROOT" rev-parse --path-format=absolute --git-common-dir)
MAIN_ROOT=$(dirname -- "$COMMON_GIT_DIR")
: "${HOME:?HOME is required}"

# Every default comes from the centralised config (`.env.controller`, then the
# host's `.env.controller.local`), never from an inline literal here: the same
# values are read by pi-impl.sh and the pane, and an inline copy is how
# `thinking` came to default to `max` in one launcher and `high` in the other.
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_load_config || exit 2

provider=${PI_CTL_PROVIDER:?PI_CTL_PROVIDER is not configured (see .env.controller)}
model=${PI_CTL_MODEL:?PI_CTL_MODEL is not configured (see .env.controller)}
thinking=${PI_CTL_THINKING:?PI_CTL_THINKING is not configured (see .env.controller)}

# AGC-20: a caller-NAMED route wins over the configured default, and it wins HERE --
# after the config is loaded, so the default is still required to EXIST (an unset
# PI_CTL_PROVIDER is a broken configuration, not something a flag papers over). The
# kit's precedence rule is one-directional: a caller's value beats a file's value,
# and a file's value is a default rather than an override.
[[ -z $route_provider ]] || provider=$route_provider
[[ -z $route_model ]] || model=$route_model
[[ -z $route_thinking ]] || thinking=$route_thinking

# A value that was overridden is ANNOUNCED, never silently discarded: the kit's
# rule for a configured value is "a default for launches that name none", and a
# default that a caller stepped over must still be visible -- otherwise a broken
# entry in the env file stays hidden for exactly as long as somebody keeps naming
# the field on the command line, and surfaces on the next launch that does not.
named=''
[[ -z $route_provider ]] || named="$named provider"
[[ -z $route_model ]] || named="$named model"
[[ -z $route_thinking ]] || named="$named thinking"
if [[ -n $named ]]; then
  printf 'pi-ctl-launch: caller-named route overrides the configured default (%s )\n' "$named" >&2
fi

# Validate the FINAL values, whoever named them: a self-restart is exactly the path
# where an unchecked value would otherwise reach a launch.
case $provider in
  opendesign_volker|opendesign_github2) ;;
  *) printf 'ERROR: provider must be opendesign_volker or opendesign_github2, not %q\n' "$provider" >&2; exit 2 ;;
esac
# The effort set is pi's OWN introspection grammar (AGC-6's `preflight`), not a list
# invented here: an effort pi does not accept must be refused at the launch that
# names it rather than discovered at the first token.
case $thinking in
  off|minimal|low|medium|high|xhigh|max) ;;
  *) printf 'ERROR: thinking must be one of off, minimal, low, medium, high, xhigh, max, not %q\n' "$thinking" >&2; exit 2 ;;
esac
cwd_input=${PI_CTL_CWD:-$REPO_ROOT}
[[ -d $cwd_input ]] || { printf 'ERROR: PI_CTL_CWD is not a directory: %s\n' "$cwd_input" >&2; exit 2; }
cwd=$(cd -- "$cwd_input" && pwd -P)
root=${PI_CTL_ROOT:-$HOME/controller/pi-ctl}
[[ $root == /* ]] || { echo 'ERROR: PI_CTL_ROOT must be an absolute path' >&2; exit 2; }
reject_symlink_components "$root" || {
  printf 'ERROR: PI_CTL_ROOT contains a symlink path component: %s\n' "$root" >&2
  exit 2
}
root=$(realpath -m -- "$root")
[[ $root != / ]] || { echo 'ERROR: PI_CTL_ROOT cannot be /' >&2; exit 2; }
for repo_path in "$REPO_ROOT" "$MAIN_ROOT"; do
  case $root in
    "$repo_path"|"$repo_path"/*)
      echo 'ERROR: PI_CTL_ROOT must be outside the repository' >&2
      exit 2
      ;;
  esac
done
for checked_path in "$root/locks" "$root/locks/$role.lock" "$root/sessions" "$root/sessions/$role.session"; do
  reject_symlink_components "$checked_path" || {
    printf 'ERROR: PI_CTL_ROOT state path contains a symlink component: %s\n' "$checked_path" >&2
    exit 2
  }
done
# HARNESS PARITY (operator 2026-12-24: "we aim for pluggable harnesses so it should not matter
# if i resume a controller with pi or claude regardless of what harness was used on the last
# session"). A CLAUDE controller gets its rules from the SessionStart hook, which names
# `resume-read.sh <role>` as the first command -- so it needs NO rules FILE. This launcher has to
# hand pi ONE file, and it defaulted to the dead main-era `PROGRAM-2026-11-24/PRIME-<role>.md`,
# which is why that directory could never be deleted. The rules a role actually owns are its
# ROLE-DIR PRIME.md, which `ctl prime` renders from the SAME generic template the claude side
# points at (`agctl/src/agctl/templates/controller-prime.md`) -- ONE rule, ONE content source,
# either harness. Resolution, in order:
#   1. $PI_CTL_PRIME                      an explicit caller choice, honoured exactly.
#   2. <state>/<role>/PRIME.md            the role's OWN prime (CTL-167: a role's own wins).
#   3. render it from the generic template, if the template is reachable.
#   4. refuse, naming what to do -- never fall back to a retired PROGRAM file.
# A role with no prime FILE is not an error on the claude side either, so the refusal here only
# fires when pi is asked to start a role that has neither an explicit prime nor a renderable one.
if [[ -n ${PI_CTL_PRIME:-} ]]; then
  prime=$PI_CTL_PRIME
elif [[ -f ${PI_CTL_STATE_ROOT:-$MAIN_ROOT/.controller-state}/$role/PRIME.md ]]; then
  prime=${PI_CTL_STATE_ROOT:-$MAIN_ROOT/.controller-state}/$role/PRIME.md
else
  prime=
fi
if [[ -z $prime ]] && command -v ctl >/dev/null 2>&1; then
  # Render from the generic template, so pi and claude start from the SAME rules. A render that
  # refuses leaves `prime` empty and falls through to the named refusal below; it is never a
  # silent PROGRAM fallback.
  ctl prime "$role" >/dev/null 2>&1 || true
  candidate=${PI_CTL_STATE_ROOT:-$MAIN_ROOT/.controller-state}/$role/PRIME.md
  [[ -f $candidate ]] && prime=$candidate
fi
[[ -n $prime ]] || prime=${PI_CTL_STATE_ROOT:-$MAIN_ROOT/.controller-state}/$role/PRIME.md
[[ $prime == /* ]] || { echo 'ERROR: PI_CTL_PRIME must be an absolute path' >&2; exit 2; }
pi_bin=${PI_CTL_BIN:?PI_CTL_BIN is not set: it comes from scripts/controller/.env.controller (pi in the shipped default)}
session_dir=${PI_CTL_SESSION_DIR:-$HOME/.pi/agent/sessions}
[[ $session_dir == /* ]] || { echo 'ERROR: PI_CTL_SESSION_DIR must be an absolute path' >&2; exit 2; }
ready_timeout=${PI_CTL_STARTUP_TIMEOUT_SECONDS:?PI_CTL_STARTUP_TIMEOUT_SECONDS is not set: it comes from scripts/controller/.env.controller (seconds, 30 in the shipped default)}
[[ $ready_timeout =~ ^[0-9]+$ && $ready_timeout -ge 1 && $ready_timeout -le 120 ]] || {
  echo 'ERROR: PI_CTL_STARTUP_TIMEOUT_SECONDS must be from 1 to 120' >&2
  exit 2
}
pidns_extension=$SCRIPT_DIR/pi-pidns-extension.js
controller_extension=$SCRIPT_DIR/pi-ctl/extension.mjs
pidns_wrapper=$SCRIPT_DIR/pi-pidns-bash
pane_script=$SCRIPT_DIR/pi-ctl-pane.sh
session_name=vbpub-$role
session_file=$root/sessions/$role.session

if (( fresh )); then
  printf -v stamp '%(%Y%m%dT%H%M%SZ)T' -1
  session_id=vbpub-$role-$stamp-$$
elif [[ -e $session_file || -L $session_file ]]; then
  [[ -f $session_file && ! -L $session_file && -r $session_file ]] || {
    printf 'ERROR: invalid active session record: %s\n' "$session_file" >&2
    exit 2
  }
  IFS= read -r session_id < "$session_file" || :
  [[ $session_id =~ ^[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]$ ]] || {
    printf 'ERROR: invalid active session id for role %s\n' "$role" >&2
    exit 2
  }
  case $session_id in
    "vbpub-$role"|"vbpub-$role-"*) ;;
    *) printf 'ERROR: active session id does not belong to role %s\n' "$role" >&2; exit 2 ;;
  esac
else
  session_id=vbpub-$role
fi

# The role's own launch (the non-pane path, `--print-command` and the direct
# invocation) honours the same `PI_CTL_PIDNS` switch as the pane script, so the
# two paths cannot disagree about whether the model-facing bash runs sandboxed.
note_extension=$SCRIPT_DIR/pi-ctx-note-extension.js
role_extensions=(-e "$controller_extension" -e "$note_extension")
pidns_mode=${PI_CTL_PIDNS:?PI_CTL_PIDNS is not configured (see .env.controller)}
case $pidns_mode in
  off) printf 'pi-ctl-launch: PI_CTL_PIDNS=off, model bash runs WITHOUT the bwrap namespace\n' >&2 ;;
  on) role_extensions=(-e "$pidns_extension" "${role_extensions[@]}") ;;
  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\n' "$pidns_mode" >&2; exit 2 ;;
esac

pi_args=(--no-extensions --no-approve
  "${role_extensions[@]}"
  --provider "$provider" --model "$model" --thinking "$thinking"
  --session-dir "$session_dir" --session-id "$session_id" --name "$session_name")
controller_env=()
# AGC-32: a SUBSCRIPTION route is selected by this variable and by nothing else, so it must
# reach the pane's environment. It is set here from the FLAG (or from an already-exported
# value), never invented: an unset selector means this launch is an API-key route, which is
# every launch that existed before the flag. `pi` reads it at process start (pi-impl.sh:1464
# exports it for the same reason), so it belongs in the pane env, not in this shell.
if [[ -n $route_agent_dir ]]; then controller_env+=("PI_CODING_AGENT_DIR=$route_agent_dir"); fi
for env_name in PI_CTL_POLL_MS PI_CTL_MAX_MESSAGE_BYTES PI_CTL_MAX_SEND_BYTES \
  PI_CTL_SEND_LIMIT PI_CTL_INBOUND_LIMIT PI_CTL_LOOP_WINDOW_SECONDS \
  PI_CTL_COMPACT_AT PI_CTL_COMPACT_BACKOFF_SECONDS PI_CTL_PIDNS; do
  if [[ -v $env_name ]]; then controller_env+=("$env_name=${!env_name}"); fi
done
# Zero-overlap: every launched pi session gets its own storage directory and the
# pane environment names it, so prompts/compact files/briefs never share a path.
ctl_session_dir=$REPO_ROOT/.controller-state/sessions/$session_id
mkdir -p -- "$ctl_session_dir"/{compact,briefs,reviews,runs}
controller_env+=("CTL_SESSION_DIR=$ctl_session_dir" "CTL_SESSION_ID=$session_id")
ready_token=$session_id-$$
ready_file=$root/sessions/.ready-$role-$ready_token
pane_args=(env "${controller_env[@]}" "PI_CTL_READY_FILE=$ready_file" "PI_CTL_READY_TOKEN=$ready_token" "$pane_script" "$role" "$provider" "$model" "$thinking" \
  "$session_id" "$root" "$prime" "$pi_bin" "$session_dir" "$pidns_extension" \
  "$controller_extension" "$pidns_wrapper" "$session_name")
printf -v pane_command '%q ' "${pane_args[@]}"
pane_command=${pane_command% }

if (( print_command )); then
  printf 'tmux session: %s\nworking directory: %q\nactive pi session id: %s\nsession lock: %s (flock held by the pane until pi exits)\n' \
    "$session_name" "$cwd" "$session_id" "$root/locks/$role.lock"
  echo 'lock requirement: util-linux flock must be available; pi started by hand without the pane lock is refused'
  echo 'restart rule: the role flock, not the tmux session, says whether a pi is live; an existing session gets a new window'
  printf 'pi command: %q' "$pi_bin"
  for argument in "${pi_args[@]}"; do printf ' %q' "$argument"; done
  printf '\npane command: %s\n' "$pane_command"
  exit 0
fi

# A caller that sourced credentials earlier must not pass them into the tmux client.
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2

[[ -r $prime && -f $prime && ! -L $prime ]] || {
  printf 'ERROR: role rules file is missing or not a regular file: %s\n' "$prime" >&2
  case $role in
    vbpub-*) printf "ERROR: '%s' is the tmux session name; the launcher prefixes it, so the ROLE is '%s'\n" "$role" "${role#vbpub-}" >&2 ;;
  esac
  prime_dir=${prime%/*}
  roles=()
  for f in "$prime_dir"/PRIME-*.md; do
    [[ -f $f ]] || continue
    name=${f##*/}
    roles+=("${name#PRIME-}")
  done
  if (( ${#roles[@]} )); then
    printf 'ERROR: roles with a default rules file in %s: %s\n' "$prime_dir" "${roles[*]}" >&2
  fi
  printf 'ERROR: to start a new role, name its rules file explicitly: PI_CTL_PRIME=/abs/path/PRIME-<role>.md %s --fresh <role>\n' "${0##*/}" >&2
  exit 2
}
command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH' >&2; exit 2; }
umask 077
mkdir -p -- "$root/locks" "$root/sessions"
chmod 0700 -- "$root" "$root/locks" "$root/sessions"

lock_file=$root/locks/$role.lock
if [[ -L $lock_file || ( -e $lock_file && ! -f $lock_file ) ]]; then
  printf 'ERROR: controller lock path is not a regular, non-symlink file: %s\n' "$lock_file" >&2
  exit 2
fi
if ! flock -n "$lock_file" true; then
  printf 'ERROR: controller %s already has a live session lock\n' "$role" >&2
  exit 2
fi

rm -f -- "$ready_file"
# AGC-22: the PANE is the persistent thing, the harness the transient one. Every
# window created here is given `remain-on-exit`, so when the harness exits the
# window and its id SURVIVE (tmux marks the pane dead and keeps its output
# readable) instead of vanishing. Without it the pane id a controller recorded
# resolves to nothing and there is no place to restart a harness (operator,
# 2026-12-13: "the tmux pane should not close when the harness ends").
#
# An existing window for THIS role is REUSED by respawning its dead pane, which is
# the operator's other half of the same request: "start a new controller (or
# resume one) in an existing tmux pane". A live pane is never touched - the role
# flock proven free above says no harness is running in it, and a LIVE pane with
# no harness is someone's shell, so it is left alone and a new window is added.
# Reuse is therefore gated on `#{pane_dead}`, which tmux sets only for a pane
# whose child exited (nothing else can mark a running pane this way).
if [[ -n $target_pane ]]; then
  # An EXPLICIT pane (`--pane %N`): the operator's own window, whatever it is
  # called. Only a DEAD pane can be respawned - a live pane holds someone's
  # running process, and replacing it would kill work this launcher does not own.
  dead=$(tmux display-message -p -t "$target_pane" '#{pane_dead}' 2>/dev/null) || dead=
  [[ -n $dead ]] || { printf 'ERROR: no such tmux pane: %s\n' "$target_pane" >&2; exit 2; }
  [[ $dead == 1 ]] || {
    printf 'ERROR: pane %s is still running a process (pane_dead=0); refusing to replace it\n' "$target_pane" >&2
    printf 'ERROR: close its process first, or start the controller in a new window\n' >&2
    exit 2
  }
  existing=$(tmux display-message -p -t "$target_pane" '#{pane_id}') || existing=
  [[ -n $existing ]] || { printf 'ERROR: could not resolve pane %s\n' "$target_pane" >&2; exit 2; }
  if ! tmux respawn-pane -k -t "$existing" -c "$cwd" "$pane_command"; then
    printf 'ERROR: tmux could not respawn the dead pane %s\n' "$existing" >&2
    exit 2
  fi
  pane_window=$existing
  launch_mode="respawned-explicit-pane"
elif tmux has-session -t "$session_name" 2>/dev/null; then
  # No explicit target: find a DEAD window this role already owns, named
  # "pi-<role>" exactly and holding exactly one pane, so an operator's own window
  # with a similar name is never respawned by accident. A tab separates the fields
  # because a window name may contain spaces.
  # `break` is needed so a role with two dead windows respawns the first found;
  # `|| :` keeps `set -e` from aborting the pipe on a short read.
  existing=$(tmux list-panes -t "$session_name" -F '#{window_name}	#{pane_id}	#{pane_dead}	#{window_panes}' 2>/dev/null |
    while IFS=$'\t' read -r wname id dead panes; do
      if [[ $wname == "pi-$role" && $dead == 1 && $panes == 1 ]]; then printf '%s\n' "$id"; break; fi
    done) || :
  if [[ -n $existing ]]; then
    # respawn-pane replaces the dead pane's child in place: the pane id stays the
    # same, which is exactly the identity a recorded controller handle depends on.
    if ! tmux respawn-pane -k -t "$existing" -c "$cwd" "$pane_command"; then
      printf 'ERROR: tmux could not respawn the dead pi pane %s for role %s\n' "$existing" "$role" >&2
      exit 2
    fi
    pane_window=$(tmux display-message -p -t "$existing" '#{pane_id}') || pane_window=
      launch_mode="respawned-dead-pane"
  fi
fi
if [[ -z ${pane_window:-} ]]; then
  if tmux has-session -t "$session_name" 2>/dev/null; then
    # A session that exists is NOT a live pi: it can be the operator's own
    # windows, a window whose pane ran and exited, or a stale client. The role's
    # liveness fact is the kernel flock proven free above, so attach a NEW window
    # (detached, so the operator's current window and their own windows stay
    # exactly as they were). Refusing on the session made a restart impossible
    # from a multi-window session (operator, 2026-12-09).
    if ! pane_window=$(tmux new-window -d -P -F '#{pane_id}' -t "$session_name" -n "pi-$role" -c "$cwd" "$pane_command"); then
      printf 'ERROR: tmux could not add a pi window to the existing session %s\n' "$session_name" >&2
      exit 2
    fi
    launch_mode="added-window-to-existing-session"
  else
    if ! pane_window=$(tmux new-session -d -P -F '#{pane_id}' -s "$session_name" -c "$cwd" "$pane_command"); then
      printf 'ERROR: tmux could not create controller session %s\n' "$session_name" >&2
      exit 2
    fi
    launch_mode=created-session
  fi
  # Marked AFTER creation so the option is in force before the harness exits; a
  # window that never signals readiness is killed by the caller anyway.
  tmux set-option -w -t "$pane_window" remain-on-exit on 2>/dev/null || {
    printf 'ERROR: tmux could not set remain-on-exit on %s; the pane would die with its harness\n' "$pane_window" >&2
    exit 2
  }
fi
# The readiness handle is the PANE id. Since AGC-22 every window is marked
# remain-on-exit, so a pane whose harness exited still RESOLVES: the liveness
# question is no longer "does the id answer" but "is its child alive", which tmux
# answers with #{pane_dead}. A probe that only asked list-panes would now call a
# corpse alive and report a dead launch as a slow start.
[[ ${pane_window:-} =~ ^%[0-9]+$ ]] || {
  printf 'ERROR: tmux reported no usable pane id for %s (%s)\n' "$session_name" "${pane_window:-empty}" >&2
  exit 2
}
pane_alive() { # 0 the pane's harness process is still running, 1 it is dead or gone
  local dead
  dead=$(tmux display-message -p -t "$pane_window" '#{pane_dead}' 2>/dev/null) || return 1
  [[ $dead == 0 ]]
}
printf 'pi-ctl-launch: %s in tmux session %s, pane %s\n' "$launch_mode" "$session_name" "$pane_window" >&2

ready=0
for ((tick = 0; tick < ready_timeout * 10; tick++)); do
  if [[ -f $ready_file && ! -L $ready_file ]]; then
    IFS= read -r observed_token < "$ready_file" || :
    if [[ $observed_token == "$ready_token" ]]; then ready=1; break; fi
  fi
  # The pane's OWN id is the liveness probe: with a session that may hold
  # unrelated windows, `has-session` never goes false, so a dead pane would
  # wait out the whole timeout and be reported as a slow start.
  pane_alive || break
  sleep 0.1
done
if (( ! ready )); then
  if ! pane_alive; then
    printf 'ERROR: pi pane for role %s (pane %s of tmux session %s) exited before signalling extension session_start; saved session id was not changed\n' \
      "$role" "$pane_window" "$session_name" >&2
  else
    printf 'ERROR: pi pane for role %s (pane %s of tmux session %s) did not signal extension session_start within %s seconds; saved session id was not changed\n' \
      "$role" "$pane_window" "$session_name" "$ready_timeout" >&2
  fi
  exit 2
fi
# Readiness is a signal, not a life: a pane that wrote its token and then exited
# would otherwise be announced as `Started` for a controller that is not running,
# and a conclusion ("Started") may never claim more than the comparison behind it.
if ! pane_alive; then
  printf 'ERROR: pi for role %s (pane %s of tmux session %s) signalled extension session_start but its pane is no longer running; saved session id was not changed\n' \
    "$role" "$pane_window" "$session_name" >&2
  exit 2
fi

session_tmp=$session_file.tmp.$BASHPID
printf '%s\n' "$session_id" > "$session_tmp"
chmod 0600 -- "$session_tmp"
mv -f -- "$session_tmp" "$session_file"
rm -f -- "$ready_file"
printf 'Started pi controller %s in tmux session %s (session id %s).\n' "$role" "$session_name" "$session_id"
