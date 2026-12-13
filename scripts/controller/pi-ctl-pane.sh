#!/usr/bin/env bash
# The pane the controller launches inside tmux; arguments come from pi-ctl-launch.sh.
# Usage: pi-ctl-pane.sh <role> <provider> <model> <thinking> <run-token> <state-dir> <prime-file> <harness> <session-dir> <extensions...>
# shellcheck disable=SC1091 # the shared help helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -euo pipefail

if (($# != 13)); then
  echo 'ERROR: pi controller pane received an invalid launch contract' >&2
  exit 2
fi

command -v flock >/dev/null 2>&1 || {
  echo 'ERROR: flock is required to hold the controller session lock' >&2
  exit 2
}

# The pane was created by tmux, whose children inherit the SERVER's environment,
# not the launcher caller's: source the configured account files here so a key
# available in the operator's shell also reaches this pane (CTL_SOURCE_FILES).
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh disable=SC1091
. "$SCRIPT_DIR/lib.sh"
controller_load_config || exit 2
controller_source_env_files

role=$1
provider=$2
model=$3
thinking=$4
session_id=$5
root=$6
prime=$7
pi_bin=$8
session_dir=$9
pidns_extension=${10}
controller_extension=${11}
pidns_wrapper=${12}
expected_session_name=${13}

[[ $role =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || { echo 'ERROR: invalid controller role name' >&2; exit 2; }
case $provider in
  opendesign_volker|opendesign_github2) ;;
  *) echo 'ERROR: PI_CTL_PROVIDER must be opendesign_volker or opendesign_github2' >&2; exit 2 ;;
esac
[[ $session_id =~ ^[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]$ ]] || { echo 'ERROR: invalid pi session id' >&2; exit 2; }
[[ $expected_session_name == "vbpub-$role" ]] || { echo 'ERROR: invalid tmux session name' >&2; exit 2; }
[[ $root == /* ]] || { echo 'ERROR: PI_CTL_ROOT must be an absolute path' >&2; exit 2; }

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

reject_symlink_components "$root" || {
  printf 'ERROR: PI_CTL_ROOT contains a symlink path component: %s\n' "$root" >&2
  exit 2
}
lock_dir=$root/locks
lock_file=$lock_dir/$role.lock
[[ -d $lock_dir && ! -L $lock_dir ]] || {
  printf 'ERROR: controller lock directory is missing or unsafe: %s\n' "$lock_dir" >&2
  exit 2
}
[[ ! -L $lock_file && ( ! -e $lock_file || -f $lock_file ) ]] || {
  printf 'ERROR: controller lock path must be a regular, non-symlink file: %s\n' "$lock_file" >&2
  exit 2
}
umask 077
if ! exec {lock_fd}>>"$lock_file"; then
  printf 'ERROR: could not open controller session lock: %s\n' "$lock_file" >&2
  exit 2
fi
[[ $lock_fd =~ ^[0-9]+$ && $lock_fd -ge 3 && $lock_fd -le 255 ]] || {
  echo 'ERROR: controller session lock descriptor is outside the supported range' >&2
  exit 2
}
if ! flock -n "$lock_fd"; then
  printf 'ERROR: controller %s already has a live session lock\n' "$role" >&2
  exit 2
fi
export PI_CTL_LOCK_FD=$lock_fd

[[ -r $HOME/.env.ai && -f $HOME/.env.ai ]] || { echo 'ERROR: local pi API-key environment file is missing or unreadable' >&2; exit 2; }

# The credential file is opened only after tmux has started this pane. It is
# never passed as argv, and source output is suppressed.
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2
# shellcheck disable=SC1091
if ! . "$HOME/.env.ai" >/dev/null 2>&1; then
  echo 'ERROR: could not load the local pi API-key environment' >&2
  exit 2
fi

case $provider in
  opendesign_volker)
    [[ -v OPENDESIGN_API_KEY_VOLKER && -n $OPENDESIGN_API_KEY_VOLKER ]] || {
      echo 'ERROR: OPENDESIGN_API_KEY_VOLKER is not set by ~/.env.ai' >&2
      exit 2
    }
    export OPENDESIGN_API_KEY_VOLKER
    unset OPENDESIGN_API_KEY_GITHUB2
    ;;
  opendesign_github2)
    [[ -v OPENDESIGN_API_KEY_GITHUB2 && -n $OPENDESIGN_API_KEY_GITHUB2 ]] || {
      echo 'ERROR: OPENDESIGN_API_KEY_GITHUB2 is not set by ~/.env.ai' >&2
      exit 2
    }
    export OPENDESIGN_API_KEY_GITHUB2
    unset OPENDESIGN_API_KEY_VOLKER
    ;;
esac

export PI_CTL_NAME=$role
export PI_CTL_ROOT=$root
export PI_CTL_PRIME=$prime
export PI_CTL_PIDNS_WRAPPER=$pidns_wrapper
export PI_CTL_PROVIDER=$provider

# The namespace extension around the model-facing bash tool: ON or OFF.
#
# Pane extension settings live with the namespace code, not in the central config, because nothing
# here VERIFIES a sourceable file: the pane runs as a `env -i`-style child under `flock`, and
# a SILENTLY SKIPPED load would change the sandbox boundary unnoticed. The launcher resolves the
# default (`.env.controller`: PI_CTL_PIDNS=off) and passes the decided value here, so the two
# paths cannot disagree. A value supplied by the cage/tests still wins, because it is set.
#
# The sandbox has real costs and they are not obvious: bwrap puts an ephemeral tmpfs over the
# container's tmux socket directory, so no tmux client can reach the server, masks the Docker
# socket, and gives every tool call a private /tmp. Anything other than `off` keeps it, and an
# unrecognised value refuses the launch, so a typo cannot silently move the boundary either way.
role_extensions=(-e "$controller_extension")
case ${PI_CTL_PIDNS:?PI_CTL_PIDNS must be set (on|off) by the launcher or the caller} in
  off) printf 'pi-ctl-pane: PI_CTL_PIDNS=off, model bash runs WITHOUT the bwrap namespace\n' >&2 ;;
  on) role_extensions=(-e "$pidns_extension" "${role_extensions[@]}") ;;
  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\n' "${PI_CTL_PIDNS:-}" >&2; exit 2 ;;
esac

exec "$pi_bin" \
  --no-extensions --no-approve \
  "${role_extensions[@]}" \
  --provider "$provider" --model "$model" --thinking "$thinking" \
  --session-dir "$session_dir" --session-id "$session_id" --name "$expected_session_name"
