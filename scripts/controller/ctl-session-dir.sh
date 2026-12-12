#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path
# ctl-session-dir — resolve and create THIS session's storage directory.
#
# usage: ctl-session-dir.sh <role> [--id ID] [--print-export]
#
# Zero-overlap contract: every session owns one directory and writes ONLY there.
# Resolution, first match:
#   1. CTL_SESSION_DIR (set by the harness launcher; verified absolute)
#   2. --id ID
#   3. CTL_SESSION_ID
#   4. a generated <role>-<UTC stamp>-<pid> id (a NEW session, never a shared one)
# The directory is `.controller-state/sessions/<id>` in the checkout holding this
# script. Standard subdirs (compact, briefs, reviews, runs) are created.
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REPO=$(cd -- "$SCRIPT_DIR/../.." && pwd -P)
case ${1-} in -h|--help)
  sed -n '2,/^set -euo/{s/^# //;p}' "${BASH_SOURCE[0]}" | sed '$d'; exit 0 ;;
esac
role=${1:-}
[[ -n $role && $role != */* ]] || { printf 'ctl-session-dir: a plain role name is required\n' >&2; exit 2; }
shift || true
id=${CTL_SESSION_ID:-}
print_export=0
while (($#)); do
  case $1 in
    --id) id=${2:-}; [[ -n $id ]] || { printf 'ctl-session-dir: --id needs a value\n' >&2; exit 2; }; shift 2 ;;
    --print-export) print_export=1; shift ;;
    *) printf 'ctl-session-dir: unknown argument: %s\n' "$1" >&2; exit 2 ;;
  esac
done
if [[ -n ${CTL_SESSION_DIR:-} ]]; then
  dir=$CTL_SESSION_DIR
else
  if [[ -z $id ]]; then
    printf -v stamp '%(%Y%m%dT%H%M%SZ)T' -1
    id="$role-$stamp-$$"
  fi
  dir=$REPO/.controller-state/sessions/$id
fi
[[ $dir == /* ]] || { printf 'ctl-session-dir: session dir must be absolute: %s\n' "$dir" >&2; exit 2; }
case $dir in "$REPO"/.controller-state/sessions/*) ;; *)
  printf 'ctl-session-dir: session dir must be under %s/.controller-state/sessions/: %s\n' "$REPO" "$dir" >&2; exit 2 ;;
esac
mkdir -p -- "$dir"/{compact,briefs,reviews,runs}
if ((print_export)); then
  printf 'export CTL_SESSION_DIR=%q CTL_SESSION_ID=%q\n' "$dir" "${id:-${dir##*/}}"
else
  printf '%s\n' "$dir"
fi
