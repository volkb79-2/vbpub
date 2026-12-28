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
#   4. CLAUDE_CODE_SESSION_ID (the id the HOOK receives in its JSON; see the note below)
#   5. a generated <role>-<UTC stamp>-<pid> id (a NEW session, never a shared one)
# The directory is `.controller-state/sessions/<id>` in the checkout holding this
# script. Standard subdirs (compact, briefs, reviews, runs) are created.
#
# THE TOPIC IS RECORDED IN THE SESSION DIRECTORY (CTL-163 item 1). `hooks/ctx-hooks.py`
# resolves a session's topic from `CTX_TOPIC`, then legacy `CTX_ROLE`, then `PI_CTL_NAME`,
# then the RECORDED `<state>/sessions/<session_id>/topic` (legacy `role` marker) — and the
# hook's `session_id` is the harness's Claude Code session id, not any id a human picks.
# So this verb MUST be the writer of that record, and its default id MUST be the id the
# hook will ask for: otherwise the advertised recovery ("run ctl-session-dir.sh <topic>
# and it RECORDS it") writes the record under a directory the hook never reads, and the
# next compaction resolves NO topic again. Measured 2026-12-23: the hook's docstring and
# the SessionStart note both promised this write and the script did not do it, so the
# promise was false. Writers write the `topic` marker; readers read `topic` first, then
# the legacy `role` marker (live dirs still carry it until the combined migration).
#
# An explicitly generated `<role>-<stamp>-<pid>` id is still allowed (`--id`, or
# `CTL_SESSION_ID` from a launcher that named its own session), and the record is
# written there too — but such a directory is only reachable by the hook when the
# launcher passes the SAME id in the hook JSON. The default is the id that always works.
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
# The default id is the one the HOOK will ask for: `CLAUDE_CODE_SESSION_ID` is the id
# Claude Code puts in the hook JSON, so a record written under it is reachable by
# `resolve_plan_role()` with no launcher cooperation at all. `CTL_SESSION_ID` stays
# ahead of it: a harness that names its own session has said which id it will use.
id=${CTL_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-}}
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
# AN ID THAT CARRIES A SEPARATOR IS REFUSED AT THE FLAG, not left to the containment
# check. `--id a/b` used to be refused only because the joined path did not resolve;
# once resolution stopped caring about existence it produced `sessions/a/b`, which is
# INSIDE the root and so passes a containment test while being a different directory
# than any session's --id naming contract allows. The check belongs where the id is
# read, so a caller gets the message about the argument it actually passed.
# AN ID WITH A SEPARATOR IS REFUSED BY NAME -- unless the separator only forms `..`
# components. `--id a/b` joins to `sessions/a/b`, which sits INSIDE the root, so a
# containment test accepts it while it is not the directory any id names. `../escape`
# resolves OUT of the root instead, and the containment check below refuses that with
# the RESOLVED path -- the message an operator can act on, and the one the suite
# witnesses. Before this, `a/b` was refused only as a side effect of not resolving.
id_escapes=0
if [[ -n $id && $id == */* ]]; then
  for component in ${id//\// }; do
    [[ $component == .. ]] && id_escapes=1
  done
  if (( ! id_escapes )); then
    printf 'ctl-session-dir: --id %s is not a plain directory name\n' "$id" >&2
    exit 2
  fi
fi
# CONTAINMENT IS MEASURED ON THE RESOLVED PATH, never on the text (AGC-30 finding 8).
# A textual prefix test accepts `../` parents and symlinks that point outside the
# session root while still spelling the right prefix -- so the check would pass and
# `mkdir -p` would write elsewhere. `realpath -e` resolves every component that
# EXISTS; because this runs BEFORE `mkdir`, the last component legitimately may not
# exist yet, so a non-resolving tail is resolved against its parent instead.
sessions_root=$REPO/.controller-state/sessions
# THE NAME CONTRACT FIRST, ON THE TEXT, BECAUSE IT IS ABOUT NAMES NOT LOCATIONS.
# A session directory name is ONE plain path component: `a/b` is not a name, it is a
# path, and resolving it would accept `.../sessions/a/b` as an id. This was checked
# only inside the `realpath -e` failure branch, so an id containing a slash was
# refused precisely BECAUSE it did not resolve -- and once the resolution stopped
# caring about existence (below), it silently became legal (caught by the suite,
# 2026-12-18). The leaf is the name; its parent is resolved separately.
# `..` and `.` are NOT refused here: they RESOLVE, so containment catches them and
# names the directory they resolve to -- a more useful message, and the one the suite
# witnesses. Only a separator inside the final component (which the id check above
# already covers) is a name error rather than a location error.
leaf=${dir##*/}
[[ -n $leaf && $leaf != */* ]] || {
  printf 'ctl-session-dir: cannot resolve the session dir %s: the name is not a plain directory name\n' "$dir" >&2
  exit 2
}
leaf_path=${dir%/*}/$leaf
if [[ -L $leaf_path ]]; then
  # TWO symlink shapes, and only ONE of them is a refusal here.
  # (a) the link RESOLVES: its target is a real location, so it is measured like any
  #     other path -- containment decides, and a link out of the session root is
  #     refused by the resolved-target message below, which names the escape.
  # (b) the link DANGLES: there is no location to measure, and treating the link NAME
  #     as a plain new leaf would `mkdir` it and then fail as "File exists" from a
  #     directory whose containment was never checked. Refuse by name.
  if [[ ! -e $(realpath -e -- "$leaf_path" 2>/dev/null) ]]; then
    printf 'ctl-session-dir: session dir %s is a SYMLINK, and its target does not resolve: refusing a directory whose real location cannot be measured\n' "$dir" >&2
    exit 2
  fi
fi
# RESOLVE WITH `-m`, NEVER WITH `-e`, AND FOR BOTH SIDES. This script's own `mkdir -p`
# is what creates the sessions root and a session's parents, so on a fresh checkout the
# whole chain can legitimately be missing: `-e` then refused the honest FIRST session
# while still refusing the escapes, which is a refusal for the wrong reason. `-m`
# resolves every component that EXISTS (so a symlinked parent is still followed and
# still measurable) and accepts a missing tail. The comparison is then
# resolved-against-resolved whatever the caller spelled and whatever exists yet.
# A RESOLVABLE leaf symlink is measured by its TARGET, never by its own name: the whole
# point of the containment check is that the place written to is the place measured.
# `-L` alone used to refuse it by name, which hid the escape instead of naming it.
resolved=$(realpath -m -- "$dir" 2>/dev/null) || {
  printf 'ctl-session-dir: cannot resolve %s; refusing a directory whose containment cannot be measured\n' "$dir" >&2
  exit 2
}
# THE ROOT MUST RESOLVE TOO, AND WITH -m. `-e` fails on a sessions root that does not exist
# yet, and the old fallback used the caller's SPELLING -- which is exactly the textual test this
# check exists to replace: a root under a symlinked parent would compare a resolved child against
# an unresolved root and refuse an honest directory. `-m` resolves every component that can be
# resolved and accepts a missing tail, so the comparison is resolved-against-resolved on both
# sides; a root the filesystem cannot even canonicalise is a refusal, not a silent fallback.
root_resolved=$(realpath -m -- "$sessions_root" 2>/dev/null) || {
  printf 'ctl-session-dir: cannot resolve the session root %s; refusing a directory whose containment cannot be measured\n' "$sessions_root" >&2
  exit 2
}
case $resolved in "$root_resolved"/?*) ;; *)
  printf 'ctl-session-dir: session dir %s resolves to %s, which is NOT under %s (a parent component or a symlink leaves the session root)\n' "$dir" "$resolved" "$root_resolved" >&2
  exit 2 ;;
esac
# The resolved path is what gets created and printed: reporting the caller's spelling
# would advertise a directory whose containment was never measured.
dir=$resolved
mkdir -p -- "$dir"/{compact,briefs,reviews,runs}
# THE TOPIC RECORD (CTL-163 item 1): `<state>/sessions/<session_id>/topic` (legacy `role`), the durable carrier
# `resolve_plan_role()` reads when neither env carrier is exported -- the case measured on 6 of
# 6 live panes. Two conditions, both because the hook's lookup is narrow:
#   * a DIRECT child of the sessions root, because the hook keys the record on the session id
#     alone and the id IS that leaf; a deeper directory would hold a record nobody reads.
#   * a PLAIN role name (the hook's `ROLE_NAME_RE`), because a value it would skip must not be
#     written as though it were a role -- writing `../escape` here would look recorded.
# Silent on success: this verb's contract is to PRINT a directory, and a note on stderr would
# also be the wrong channel for a fact that belongs in the file. Re-running with the same role
# rewrites nothing, so a session that calls this repeatedly does not churn its own mtime.
if [[ $(dirname -- "$dir") == "$root_resolved" && $role =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  # Writers write the `topic` marker; readers read `topic` first, then the legacy `role` marker.
  record=$dir/topic
  legacy=$dir/role
  current=$(cat -- "$record" 2>/dev/null || :)
  [[ -n $current ]] || current=$(cat -- "$legacy" 2>/dev/null || :)
  if [[ $role != "$current" || ! -e $record ]]; then
    printf '%s\n' "$role" > "$dir/.topic.$$"
    mv -f -- "$dir/.topic.$$" "$record"
  fi
  # THE SESSION-INDEX ROW (CTL-227). The same two conditions: a DIRECT child of the sessions root
  # and a PLAIN role name. `sessions/index.tsv` is `role<TAB><leaf>`, no header, the shape every
  # live row uses (relative under `sessions/`), and readers key on ROLE. ORDERING RULE: ONE ROW
  # PER ROLE, NEWEST REGISTRATION WINS -- `session_dirs` is last-row-wins while `handoff_base`
  # and resume-read take the FIRST row that holds the gated file, so two rows for one role would
  # split STATE and HANDOVER across two directories (the CTL-205 divergence). The new row REPLACES
  # every existing row for this role, and the state the reader served BEFORE the replacement
  # (`role_base` / `handoff_base` under the old rows; role dir when no row holds the file) is
  # seeded into the new dir when that file is absent, so the new session OWNS STATE/HANDOFF. A
  # dir that is not seeded stays unregistered in effect and falls back exactly as before (CTL-206).
  # Atomic (temp in `sessions/` + `mv`) under an flock on `sessions/.index.lock`; idempotent when
  # the row already names this leaf and nothing is seeded; FAIL-OPEN (a registration error never
  # fails the verb). The ordering rules are pinned in `ctl-compact.py:register_session`.
  sessions=$root_resolved
  index=$sessions/index.tsv
  state_home=$(dirname -- "$root_resolved")
  old_state=$state_home/$role
  old_handoff=$state_home/$role
  if [[ -r $index ]]; then
    row_state=$(awk -F '\t' -v r="$role" -v root="$sessions" '$1==r && $2!="" { p=$2; if (substr(p,1,1)!="/") p=root "/" p; last=p } END { print last }' "$index")
    [[ -n $row_state && -e $row_state/STATE.md ]] && old_state=$row_state
    while IFS=$'\t' read -r reg_role reg_dir; do
      [[ $reg_role == "$role" && -n $reg_dir ]] || continue
      case $reg_dir in /*) cand=$reg_dir ;; *) cand=$sessions/$reg_dir ;; esac
      if [[ -e $cand/HANDOFF.md ]]; then old_handoff=$cand; break; fi
    done < "$index"
  fi
  if (
    exec 9>>"$sessions/.index.lock" || exit 0
    flock -x 9 2>/dev/null || true
    leaf=${dir##*/}
    state_home=$(dirname -- "$root_resolved")
    old_state=$state_home/$role; old_handoff=$state_home/$role
    if [[ -r $index ]]; then
      rs=$(awk -F '\t' -v r="$role" -v root="$sessions" '$1==r && $2!="" { p=$2; if (substr(p,1,1)!="/") p=root "/" p; last=p } END { print last }' "$index")
      if [[ -n $rs && -e $rs/STATE.md ]]; then old_state=$rs; fi
      while IFS=$'\t' read -r rr rd; do
        [[ $rr == "$role" && -n $rd ]] || continue
        case $rd in /*) c=$rd ;; *) c=$sessions/$rd ;; esac
        if [[ -e $c/HANDOFF.md ]]; then old_handoff=$c; break; fi
      done < "$index"
    fi
    for f in STATE.md HANDOFF.md DECISIONS.md; do
      src=$old_state/$f
      if [[ $f == HANDOFF.md ]]; then src=$old_handoff/$f; fi
      if [[ ! -e $dir/$f && -f $src ]] && [[ $(realpath -m -- "$src") != $(realpath -m -- "$dir/$f") ]]; then
        if cp -- "$src" "$dir/.$f.$$" && mv -f -- "$dir/.$f.$$" "$dir/$f"; then :; fi
      fi
    done
    keep=''
    if [[ -r $index ]]; then
      keep=$(awk -F '\t' -v r="$role" 'NF && $1!=r' "$index")
    fi
    chain=${keep:+$keep$'\n'}$role$'\t'$leaf
    current=$(cat -- "$index" 2>/dev/null || :)
    if [[ $current != "$chain" ]]; then
      if printf '%s\n' "$chain" > "$sessions/.index.$$" && mv -f -- "$sessions/.index.$$" "$index"; then :; fi
    fi
  ); then :; fi
fi
if ((print_export)); then
  printf 'export CTL_SESSION_DIR=%q CTL_SESSION_ID=%q\n' "$dir" "${id:-${dir##*/}}"
else
  printf '%s\n' "$dir"
fi
