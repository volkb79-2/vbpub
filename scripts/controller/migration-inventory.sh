#!/usr/bin/env bash
# Generate the per-role MIGRATION INVENTORY from the estate (CTL-168).
#
# The migration is a SEPARATE, deliberate phase: legacy state (a shared PROGRAM-*/PRIME-<role>.md a
# role still reads, bytes at the state root, a stale file that a successor would be handed first) is
# retired BEFORE a successor is onboarded, by one agent per role. That agent needs a MEASURED
# inventory, not prose: which directory the READER serves for each role, how big each file is, how
# stale it is, and which shared files a role currently depends on.
#
# This script writes NOTHING and MIGRATES NOTHING. It is a report, so the plan that follows it is
# derived from the estate rather than from anyone's memory of it.
#
#   usage: scripts/controller/migration-inventory.sh [--state-dir DIR] [--topic TOPIC]
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
STATE_ROOT=${RESUME_READ_STATE:-$SCRIPT_DIR/../../.controller-state}
ONLY_ROLE=
JSON=0
while [[ $# -gt 0 ]]; do
  case $1 in
    --state-dir) STATE_ROOT=$2; shift 2 ;;
    --topic) ONLY_ROLE=$2; shift 2 ;;
    --json) printf 'migration-inventory: --json is not implemented; this script emits markdown only\n' >&2; exit 2 ;;
    *) printf 'unknown argument: %s\n' "$1" >&2; exit 2 ;;
  esac
done

STATE_ROOT=$(cd -- "$STATE_ROOT" 2>/dev/null && pwd) || { printf 'no such state root\n' >&2; exit 2; }
INDEX=$STATE_ROOT/sessions/index.tsv

registered() { # registered <role> -> its session dir, or empty
  [[ -r $INDEX ]] || return 0
  awk -F '\t' -v r="$1" '$1 == r { print $2; exit }' "$INDEX"
}

size_of() { # size_of <path> -> bytes, or '-' when absent
  [[ -f $1 ]] && stat -c%s -- "$1" || printf '%s' '-'
}

mtime_of() {
  [[ -f $1 ]] && stat -c%y -- "$1" | cut -c1-16 || printf '%s' '-'
}

# roles(): the ONE predicate for "a role is present" -- a readable regular STATE.md in its own
# directory, symlinks refused, the same test resume-read.sh:project_role and ctx-hooks ask.
roles() {
  local d r
  for d in "$STATE_ROOT"/*/; do
    r=$(basename -- "$d")
    case $r in sessions|handovers|archive|briefs|runs|logs|hooks|successor-runs) continue ;; esac
    [[ -f $d/STATE.md && ! -L $d/STATE.md && -r $d/STATE.md ]] && printf '%s\n' "$r"
  done
}

if [[ $JSON -eq 1 ]]; then
  python3 "$SCRIPT_DIR/hooks/ctx-hooks.py" plan-path "__probe__" --state-dir "$STATE_ROOT" >/dev/null 2>&1
fi

printf '# Migration inventory — generated %s from %s\n\n' "$(date -u +%Y-%m-%dT%H:%MZ)" "$STATE_ROOT"
printf '%s\n' "Writes nothing. One row per role. \`STATE BASE\` is the directory the READER serves for that"
printf '%s\n' "role's STATE/HANDOFF/DECISIONS (a registered session dir with a STATE.md wins). \`PLAN\` is"
printf '%s\n' 'always the role directory (AGC-43). SHARED PRIME names the stale programme file a role'
printf 'would read if it has no own prime.\n\n'
printf '| role | STATE BASE | own STATE | session STATE | HANDOFF | plan | own PRIME | shared PRIME | needs |\n'
printf '|---|---|---|---|---|---|---|---|---|\n'

for role in $(roles); do
  [[ -n $ONLY_ROLE && $role != "$ONLY_ROLE" ]] && continue
  srow=$(registered "$role")
  if [[ -n $srow ]]; then
    case $srow in /*) sdir=$srow ;; *) sdir=$STATE_ROOT/sessions/$srow ;; esac
    if [[ -f $sdir/STATE.md ]]; then
      base=$sdir
      basedesc="session $(basename -- "$sdir")"
    else
      base=$STATE_ROOT/$role; basedesc="role dir"
    fi
  else
    sdir=""; base=$STATE_ROOT/$role; basedesc="role dir"
  fi
  own_state=$(size_of "$STATE_ROOT/$role/STATE.md")
  sess_state=$(size_of "${sdir:-/nonexistent}/STATE.md")
  handoff=$(size_of "$base/HANDOFF.md")
  plan=$(size_of "$STATE_ROOT/$role/plan.yaml")
  own_prime="-"; [[ -f $STATE_ROOT/$role/PRIME.md ]] && own_prime=$(size_of "$STATE_ROOT/$role/PRIME.md")
  shared="-"
  for candidate in "$STATE_ROOT"/PROGRAM-*/PRIME-"$role".md; do
    [[ -f $candidate ]] && shared=$(size_of "$candidate")" $(basename -- "$candidate")"
  done
  needs=""
  [[ $own_prime == - ]] && needs="${needs}PRIME;"
  [[ $plan == - ]] && needs="${needs}PLAN;"
  [[ $handoff == - ]] && needs="${needs}HANDOFF;"
  printf '| %s | %s | %s | %s | %s | %s | %s | %s | %s |\n' \
    "$role" "$basedesc" "$own_state" "$sess_state" "$handoff" "$plan" "$own_prime" "$shared" "${needs:-ok}"
done

printf '\n## Shared programme files (the main-era directory)\n\n'
for p in "$STATE_ROOT"/PROGRAM-*; do
  [[ -d $p ]] || continue
  printf '### %s\n\n' "$(basename -- "$p")"
  printf '| file | bytes | mtime | read by |\n|---|---|---|---|\n'
  for f in "$p"/*; do
    [[ -f $f ]] || continue
    name=$(basename -- "$f")
    case $name in
      PRIME-*)
        role=${name#PRIME-}; role=${role%.md}; role=${role%-controller}
        if [[ $role == main ]]; then readby="role main (ITS OWN; not stale)";
        elif [[ -f $STATE_ROOT/$role/PRIME.md ]]; then readby="NO (role has its own)";
        else readby="role $role (STALE)"; fi ;;
      PLAN-*) readby="nothing (dead; plan is <role>/plan.yaml)" ;;
      PROGRAM.md) readby="NOTHING (CTL-190: retired from every role's read; preserved at docs/design/controller-instrumentation/PROGRAM-2026-11-24-FROZEN.md)" ;;
      *) readby="nothing" ;;
    esac
    printf '| %s | %s | %s | %s |\n' "$name" "$(stat -c%s -- "$f")" "$(stat -c%y -- "$f" | cut -c1-16)" "$readby"
  done
  printf '\n'
done
