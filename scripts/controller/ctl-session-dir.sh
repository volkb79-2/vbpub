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
# The STATE root, which is NOT the install root. This script ships in the deployed flat bin/
# (`docs/design/agctl/PLAN-2026-12-PRODUCT.md` §4b), where `../..` is some /opt/mdt path and
# not the operator's checkout: the sessions it must resolve live in the checkout/home the
# caller names. The sibling state-root tools have their own override contracts; this new
# CTL_SESSION_REPO selector is deliberately deployed-only, and those existing variables are
# not changed in this round. Without an override, a deployed copy would create session dirs under
# /opt/mdt/controller and reported nothing wrong. A nonempty override is accepted only
# from a deployed bin/ whose parent release directory carries VERSION and MANIFEST.sha256.
# A checkout invocation refuses an inherited override instead of silently redirecting state.
DERIVED_REPO=$(cd -- "$SCRIPT_DIR/../.." && pwd -P)
if [[ -n ${CTL_SESSION_REPO:-} ]]; then
  if [[ ! -f $SCRIPT_DIR/../VERSION || ! -f $SCRIPT_DIR/../MANIFEST.sha256 ]]; then
    printf 'REFUSED: CTL_SESSION_REPO=%s would override checkout-derived root %s; this override is deployed-only (requires sibling VERSION and MANIFEST.sha256)\n' \
      "$CTL_SESSION_REPO" "$DERIVED_REPO" >&2
    exit 2
  fi
  REPO=$CTL_SESSION_REPO
else
  REPO=$DERIVED_REPO
fi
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
# CONTAINMENT IS MEASURED ON THE RESOLVED PATH, never on the text (AGC-30 finding 8).
# A textual prefix test accepts `../` parents and symlinks that point outside the
# session root while still spelling the right prefix -- so the check would pass and
# `mkdir -p` would write elsewhere. `realpath -e` resolves every component that
# EXISTS; because this runs BEFORE `mkdir`, the last component legitimately may not
# exist yet, so a non-resolving tail is resolved against its parent instead.
sessions_root=$REPO/.controller-state/sessions
resolved=$(realpath -e -- "$dir" 2>/dev/null) || resolved=''
if [[ -z $resolved ]]; then
  # The path does not fully resolve. TWO different situations, and conflating them
  # was a real defect: (a) the directory is simply NEW, so only the final component
  # is missing; (b) the final component is a SYMLINK, and `realpath -e` failed
  # because its TARGET is missing. Treating (b) as (a) would resolve the link name
  # as a plain leaf and then `mkdir` it, producing a confusing "File exists" from
  # a path whose containment was never measured. So a symlink is refused by NAME.
  parent=$(realpath -e -- "${dir%/*}" 2>/dev/null) || parent=''
  leaf=${dir##*/}
  leaf_path=${dir%/*}/$leaf
  if [[ -L $leaf_path ]]; then
    printf 'ctl-session-dir: session dir %s is a SYMLINK, and its target does not resolve: refusing a directory whose real location cannot be measured\n' "$dir" >&2
    exit 2
  fi
  [[ -n $parent && -n $leaf && $leaf != */* && $leaf != .. && $leaf != . ]] || {
    printf 'ctl-session-dir: cannot resolve the session dir %s: a parent component does not exist, or the name is not a plain directory name\n' "$dir" >&2
    exit 2
  }
  resolved=$parent/$leaf
fi
root_resolved=$(realpath -e -- "$sessions_root" 2>/dev/null) || root_resolved=$sessions_root
case $resolved in "$root_resolved"/?*) ;; *)
  printf 'ctl-session-dir: session dir %s resolves to %s, which is NOT under %s (a parent component or a symlink leaves the session root)\n' "$dir" "$resolved" "$root_resolved" >&2
  exit 2 ;;
esac
# The resolved path is what gets created and printed: reporting the caller's spelling
# would advertise a directory whose containment was never measured.
dir=$resolved
mkdir -p -- "$dir"/{compact,briefs,reviews,runs}
if ((print_export)); then
  printf 'export CTL_SESSION_DIR=%q CTL_SESSION_ID=%q\n' "$dir" "${id:-${dir##*/}}"
else
  printf '%s\n' "$dir"
fi
