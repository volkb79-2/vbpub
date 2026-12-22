#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Read-only controller snapshot. No fetch, SSH, Docker, or agent process control.
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2
[[ $# == 0 ]] || { echo "usage: $0" >&2; exit 2; }

done_state() {
  # $1 the run's completion marker. pi-review.sh APPENDS its own verdict line
  # (REVIEW-MODIFIED-TREE, REVIEW-BUDGET, REVIEW-NO-REPORT, REVIEW-NOT-SETTLED)
  # after pi-impl.sh's line 1, which can read `EXIT=0 OUTCOME=SUCCESS` for a
  # reviewer commit; reading line 1 alone shows a tampered or stopped review as
  # green. One rule for all three readers (job-check.sh, job-status.sh and here):
  # a verdict is ANY line of the marker that contains it.
  local marker=$1 first verdict=''
  first=$(head -n 1 "$marker" | head -c 70)
  for candidate in REVIEW-MODIFIED-TREE REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED; do
    grep -qF -- "$candidate" "$marker" && verdict=$candidate
  done
  # REVIEW-FIXED-TREE is NOT a red word: it says the reviewer made an easy fix
  # under its own trailer, which the operator allows (2026-12-13). It is read
  # separately so a legitimate fix is visible rather than either hidden or
  # counted as a defect (unit 4's step 5).
  # The words that qualify the row without making it red. One variable for both,
  # because the row has one slot for them and a second copy would drift.
  local note_words=''
  grep -qF -- 'REVIEW-FIXED-TREE' "$marker" && note_words='REVIEW-FIXED-TREE'
  # ADJUDICATION-SKIPPED: no tree comparison was possible (the path is not a
  # checkout). Shown as a note so an unverified review never reads as a clear one.
  grep -qF -- 'ADJUDICATION-SKIPPED' "$marker" && note_words="${note_words:+$note_words }ADJUDICATION-SKIPPED"
  if [[ -n $verdict ]]; then
    # The no-marker fallback writes the verdict INTO line 1: printing it twice
    # in one row is noise, not evidence.
    case $first in
      *"$verdict"*) printf '%s' "$first${note_words:+ $note_words}" ;;
      *) printf '%s %s%s' "$verdict" "$first" "${note_words:+ $note_words}" ;;
    esac
  else
    printf '%s%s' "$first" "${note_words:+ $note_words}"
  fi
}

now=$(date +%s)
age() {
  local then=${1:-} delta
  [[ $then =~ ^[0-9]+$ ]] || { echo '?'; return; }
  delta=$((now - then)); (( delta < 0 )) && delta=0
  if (( delta < 90 )); then echo "${delta}s"
  elif (( delta < 5400 )); then echo "$((delta / 60))m"
  else echo "$((delta / 3600))h$(((delta % 3600) / 60))m"; fi
}

echo "=== controller $(date -u '+%F %T')Z"
echo "home=$CONTROLLER_HOME repo=$CONTROLLER_REPO"
echo "--- repository"
if git -C "$CONTROLLER_REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  printf 'head=%s branch=%s\n' "$(git -C "$CONTROLLER_REPO" rev-parse --short HEAD)" \
    "$(git -C "$CONTROLLER_REPO" branch --show-current)"
  git -C "$CONTROLLER_REPO" status --short | sed 's/^/  /'
  printf 'worktrees=%s\n' "$(git -C "$CONTROLLER_REPO" worktree list | wc -l)"
else
  echo "repository unavailable"
fi

echo "--- recent release logs"
shopt -s nullglob
release_logs=("$CONTROLLER_HOME"/logs/release-*.log)
shopt -u nullglob
if (( ${#release_logs[@]} == 0 )); then echo "  none"
else
  mapfile -t ordered < <(python3 - "${release_logs[@]}" <<'PY'
import os, sys
for path in sorted(sys.argv[1:], key=os.path.getmtime, reverse=True)[:2]:
    print(path)
PY
  )
  for file in "${ordered[@]}"; do
    [[ -n $file ]] || continue
    last=$(tail -n 1 "$file" 2>/dev/null | cut -c1-110)
    exit_line=$(grep -E '^EXIT=[0-9]+' "$file" 2>/dev/null | tail -n 1 || true)
    printf '  %s %s age=%s | %s\n' "$(basename "$file" .log)" "${exit_line:-RUNNING}" \
      "$(age "$(stat -c %Y "$file" 2>/dev/null || true)")" "$last"
  done
fi

echo "--- controller runs"
# AGC-48: the runs live where CONTROLLER_RUNS_DIR says, NOT at `$CONTROLLER_HOME/runs`. Reading the
# home-default created a second defect on top of the decoy directory: this estate configures
# CONTROLLER_RUNS_DIR elsewhere, so this section listed 108-hour-old rows from a stale directory
# while 1,972 current runs sat unread in the configured one. One variable, used by every line below.
runs_dir=${CONTROLLER_RUNS_DIR:-$CONTROLLER_HOME/runs}
shopt -s nullglob
run_files=("$runs_dir"/*.jsonl)
shopt -u nullglob
if (( ${#run_files[@]} == 0 )); then echo "  none"
else
  mapfile -t ordered < <(python3 - "${run_files[@]}" <<'PY'
import os, sys
for path in sorted(sys.argv[1:], key=os.path.getmtime, reverse=True)[:20]:
    print(path)
PY
  )
  for file in "${ordered[@]}"; do
    [[ -n $file ]] || continue
    name=${file##*/}; name=${name%.jsonl}; mtime=$(stat -c %Y "$file" 2>/dev/null || true)
    route=$(cat "$runs_dir/$name.route" 2>/dev/null || echo unknown)
    # The review owner's receipt outranks `.done`: the child writes `.done` the
    # moment the reviewer settles, but the wrapper adjudicates after that, so a
    # row read from `.done` alone shows a review about to be refused as finished
    # (AGC-30 #4). Checked FIRST, for that same reason.
    # agctl classifies both review path spellings before its generic record
    # scan; this shell reader also makes a legacy .review/ directory an anomaly,
    # so `.done` cannot certify that ambiguous name as finished.
    receipt_path=$runs_dir/$name.review
    review_path_kind "$receipt_path" || { echo "cannot classify review receipt path: $receipt_path" >&2; exit 2; }
    # shellcheck disable=SC2154 # review_path_kind sets the shared classification
    receipt_class=$review_path_class receipt_resolved=$review_path_resolved
    # The MATERIAL path is the second spelling of review evidence: an anomaly
    # there (a symlink, or a file where a directory belongs) leaves the
    # adjudication evidence unreadable while `.done` still reads clean, so this
    # reader must not print a finished row for it. agctl reports the material
    # kind separately; this agrees with that (AGC-38 re-review finding 2,
    # 2026-12-16). Classified EAGERLY, into its own variables, so the shared
    # helper's globals are not clobbered by a second call.
    material_path=$runs_dir/$name.review-d
    review_path_kind "$material_path" || { echo "cannot classify review material path: $material_path" >&2; exit 2; }
    # shellcheck disable=SC2154 # review_path_kind sets the shared classification
    material_class=$review_path_class material_resolved=$review_path_resolved
    if [[ $receipt_class == receipt ]]; then
      printf '  %s route=%s REVIEW-NOT-ADJUDICATED (%s) age=%s\n' "$name" "$route" \
        "$(review_receipt_state "$receipt_path")" "$(age "$mtime")"
    elif [[ $receipt_class != absent ]]; then
      if [[ -L $receipt_path ]]; then
        anomaly="is a symlink (resolved target: ${receipt_resolved:-unresolved}); adjudication state cannot be trusted"
      else
        anomaly="exists as $receipt_class, not a regular receipt; adjudication state cannot be read"
      fi
      printf '  %s route=%s REVIEW-RECEIPT-ANOMALY (%s %s) age=%s\n' \
        "$name" "$route" "$receipt_path" "$anomaly" "$(age "$mtime")"
    elif [[ $material_class != absent && $material_class != material ]]; then
      if [[ -L $material_path ]]; then
        material_anomaly="is a symlink (resolved target: ${material_resolved:-unresolved}); adjudication evidence cannot be trusted"
      else
        material_anomaly="exists as $material_class, not a review material directory; adjudication evidence cannot be read"
      fi
      printf '  %s route=%s REVIEW-MATERIAL-ANOMALY (%s %s) age=%s\n' \
        "$name" "$route" "$material_path" "$material_anomaly" "$(age "$mtime")"
    elif [[ -f $runs_dir/$name.done ]]; then
      printf '  %s route=%s %s age=%s\n' "$name" "$route" \
        "$(done_state "$runs_dir/$name.done")" "$(age "$mtime")"
    else
      size=$(stat -c %s "$file" 2>/dev/null || echo '?')
      state="RUNNING (last write $(age "$mtime") ago, ${size} bytes)"
      [[ $mtime =~ ^[0-9]+$ ]] && (( now - mtime > 900 )) && state="$state STALLED?"
      printf '  %s route=%s %s\n' "$name" "$route" "$state"
    fi
  done
fi

echo "--- host queues"
if [[ -f $CONTROLLER_HOSTS_FILE ]]; then
  if hosts=$(controller_host_list); then
  if [[ -z $hosts ]]; then echo "  no hosts configured"
  else
    while IFS= read -r host; do
      [[ -n $host ]] || continue
      queue=$CONTROLLER_HOME/logs/host-sat-queue
      pid=$(cat "$queue/$host.pid" 2>/dev/null || true)
      if [[ -n $pid ]] && controller_pid_alive "$pid"; then alive="alive pid=$pid"; else alive=DEAD; fi
      current=$(cut -c1-100 "$queue/$host.current" 2>/dev/null || true)
      read -r streak last_pass <<<"$(awk -F '\t' -v h="$host" '
        NR>1 && $2==h {
          if ($6 ~ /^INFRA/) streak++
          else if ($6 !~ /^PAUSED/) { streak=0; if ($6 ~ /^PASS/) pass=$1 }
        }
        END { printf "%d %s\n", streak, pass }
      ' "$CONTROLLER_HOME/logs/host-sat-results.tsv" 2>/dev/null)" || true
      streak=${streak:-0}; pass_epoch=""
      if [[ -n ${last_pass:-} ]]; then pass_epoch=$(date -u -d "$last_pass" +%s 2>/dev/null || true); fi
      [[ -n $pass_epoch ]] && pass_age="$(age "$pass_epoch") ago" || pass_age=never
      printf '  %s: loop %s | in flight: %s | INFRA streak=%s | last PASS=%s\n' \
        "$host" "$alive" "${current:-idle}" "$streak" "$pass_age"
      flag=$CONTROLLER_HOME/host-sat-queue.disabled.$host
      flag_newer=0
      if [[ -e $flag ]]; then
        flag_mtime=$(stat -c %Y "$flag" 2>/dev/null || true)
        printf '    host flag present age=%s\n' "$(age "$flag_mtime")"
        if [[ -s $flag ]]; then sed 's/^/      /' "$flag"; else echo '      pause metadata: absent (legacy empty flag)'; fi
        if [[ -z $pass_epoch || ${flag_mtime:-0} -gt $pass_epoch ]]; then flag_newer=1; fi
      else
        echo '    host flag: none'
      fi
      if [[ -e $CONTROLLER_HOME/host-sat-queue.disabled ]]; then
        echo '    global flag present'
        if [[ -s $CONTROLLER_HOME/host-sat-queue.disabled ]]; then
          sed 's/^/      /' "$CONTROLLER_HOME/host-sat-queue.disabled"
        else echo '      pause metadata: absent (legacy empty flag)'; fi
      fi
      if (( streak >= 2 || flag_newer == 1 )); then
        reasons=''
        (( streak >= 2 )) && reasons="INFRA streak=$streak"
        (( flag_newer == 1 )) && reasons="${reasons:+$reasons; }pause flag is newer than the last PASS"
        echo "    ATTENTION $host: $reasons"
      fi
    done <<< "$hosts"
  fi
  else
    echo "  invalid host table: $CONTROLLER_HOSTS_FILE"
  fi
else
  echo "  configure $CONTROLLER_HOSTS_FILE to inspect host queues"
fi
if [[ -f $CONTROLLER_HOME/logs/host-sat-results.tsv ]]; then
  echo '--- recent host queue results'
  tail -n 6 "$CONTROLLER_HOME/logs/host-sat-results.tsv" | \
    awk -F '\t' '{printf "  %s %s %s %s %ss\n",substr($1,12,5),$2,$3,$6,$7}'
fi
exit 0
