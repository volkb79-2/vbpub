#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Run ONE registered run-gate lane on a remote gate worker through the host table.
#
# usage: remote-gate.sh <host-alias> <project-dir-relative-to-repo> <lane> <commit-or-branch> [--base <ref>]
#                       [--collect-store <rel>]... [--seed-store <local dir>=<rel>]... [--store-max-mib <n>] [--adopt] [-- extra lane args...]
#        remote-gate.sh status --occupancy [host-alias]
#
# The `-- extra lane args...` pass-through is the LANE's own argv: the rendered host job puts run-gate's end-of-options
# marker in front of it (scripts/netcup/runner/remote-gate.py, JOB_TEMPLATE `args=`), so `... -- --shard 2/8` delivers
# `--shard` to the lane's command flags (a lane must declare `accepts_args = true`).
#
# THIS WORKS FOR A COMMAND LANE (`kind = "command"`) AND IS REFUSED FOR AN ASSAY LANE, and the difference is
# run-gate's, correctly so (CTL-155, measured 2026-12-22 after a peer generalised one lane to all). A command
# lane takes the words after `--` verbatim. An assay lane forwards its OWN flags, and the three run-gate also
# owns (`--jobs`, `--shard`, `--merge-shards`) are refused there with exit 2 ("is owned by Run-Gate"), because
# assay does not own them. So `--shard` reaches topos/hostobs/cmru-command lanes and NOT to `ciu`/`ciu-gate`,
# which declare `kind = "assay"`. The refusal is the tool behaving correctly; the mistake is assuming every
# lane is command-kind. ONE marker is enough, and the older
# two-marker spelling (`... -- --base X -- --shard 2/8`) means exactly the same thing: every leading `--` in the
# pass-through is stripped (here and in the runner), so both spellings resolve to the same EXTRA array and the same
# run-gate argv (AGC-54). run-gate's OWN options are NOT passable this way -- the ones a caller needs are named options
# here (`--base`), and anything after `--` is a lane word.
#
# `status --occupancy` is READ-ONLY and is the ONLY supported way to ask who holds a host's admission slots
# (`ctl gate-slots` forwards to it). With no host alias it reads every alias in CONTROLLER_REMOTE_GATE_HOSTS.
# Per host it prints one line per slot -- HELD, with the holder's pid, run name, weight, started_utc and
# controller home when the holder left a record, or FREE -- plus the transient acquisition-ticket line and a
# count. It takes each slot's flock with `-n` and DROPS it at once, so it never holds a slot and can never
# make the next lane wait; it never creates, truncates or removes a lock or holder file. (`status` is a
# reserved first argument: no host alias may be named `status`.)
#
# NEVER read that state from an mtime or from /proc/locks. Both were measured wrong on 2026-12-16, in both
# directions, and each failure reads as a confident answer:
#   * `ls -la <host>.slot<N>` answers "when did this file last change", not "is it held". v1001.slot5
#     carried 08:08:48 and was FREE while slot1..3 carried 11:17:31 and were HELD -- and slot4 carried the
#     SAME 11:17:31 and was FREE, so one mtime value covered a held and a free slot. A peer reported "all
#     eight v1001 slots FREE" off mtimes while its own clients were alive and holding four of them.
#   * `/proc/locks` reports held inodes as free: `grep -c <inode> /proc/locks` returned 0 for slot inodes that
#     were provably held, so it is not a signal for this question at all.
# The flock IS the source of truth: `flock -n "<slot file>" true` exits 0 when free and 1 when held. That read
# agreed exactly with a /proc/<pid>/fd link count (slots 1-3 HELD, 4-8 FREE) on both hosts at 11:32, 11:39
# and 11:42. Beside each slot the writer leaves <host>.slot<N>.holder (one KEY=value per line: pid, run,
# weight, started_utc, host, slot, controller_home) and removes it on release. The record is ADVISORY: the
# reader compares the recorded pid's presence with the flock result and prints STALE-RECORD when the flock is
# free although a record survives (a killed writer that never reached its release), instead of believing
# either the record or the lock alone. `controller_home` is in the record because the lock directory is
# per-HOME (the open AGC-30 clause): two controller homes can over-admit the same host and cannot see each
# other's locks, so a later reconciliation needs the writing home's identity, not just a pid.
#
#
# In order:
#   1. Resolve <commit-or-branch> to a full commit in the controller repo (a branch may be given as `x` or `origin/x`).
#   2. Provider identity check -- OPT-IN (CONTROLLER_HOST_API_CHECK_REQUIRED, on/off, default off).
#      Normal operation relies on the explicit ssh address + pinned known-hosts + the on-host
#      `guard`, so a provider control-panel outage cannot block a gate (operator decision
#      2026-12-10). The same switch governs `hx.sh` and the host queue.
#   2b. Duplicate refusal (AGC-55): a run in this controller that is STILL LIVE for the same (project_dir, lane) is
#      refused (exit 79, naming that run) instead of silently sharing or duplicating it; `--adopt` is the explicit opt-in.
#   3. Admission: the lane's demand is weighed on TWO resources into k of N flock slots -- memory (MiB: declared
#      resources.memory at that commit / measured peak table / one slot) and CPU (MEASURED cores from the project's
#      committed footprint manifest, never the declared `resources.cpus` cap, which overstates real demand ~3x).
#      Slots are flock files, so the kernel frees them when this process dies; a ticket lock serialises acquisition so
#      a heavy lane cannot be starved and two callers cannot split the free slots between them.
#   4. Throwaway detached worktree of that commit, then scripts/netcup/runner/remote-gate.py `run`: it bundles the commit,
#      uploads and checks it out on the host, runs run-gate there, streams the log back and collects the artifacts.
#      While it runs, a liveness record the CALLER can read is kept current (see 2b and the monitor below): the host job
#      writes a heartbeat, this wrapper reads it, and the record says WORKING, STALLED (unchanged for N reads), ABSENT
#      or UNREACHABLE -- the states a scheduler must tell apart, and none of them is inferred from silence.
#   5. Reads this invocation's public run directory only after the runner returns and it has meta.json; writes the log and
#      copies verdict JSON files only from that record. The record stays visible to status/logs/collect/cancel throughout the run.
# Exit codes: a created run record is successful only when this invocation pinned a PASS and the host checkout was
#    verified at the requested commit. Every other created record is non-zero (the runner's code, or 1 if that is 0),
#    with THREE exceptions, applied in this order BEFORE that rule: lane-local OOM is 76, an unbound PASS is 3,
#    and a verified unknown-lane ERROR refusal is 2. (Read the exceptions first: the blanket "runner's code"
#    does not describe a created record that never got as far as a verdict.) 76 additionally requires a NONZERO
#    runner status: with rc 0 an OOM-evidence lane line falls to the ordinary fallback and exits 1, never 76.
#    A bound PASS or shard PASS keeps the runner's status
#    (normally 0); a run-gate BUDGET_EXCEEDED (exit 4) keeps its non-zero lane code. 2 is also usage/refusal; 3 is
#    identity or transport failure, an unbound PASS, or no run record despite rc 0; 75 PSI refused or slots busy;
#    79 a LIVE run already holds this (project_dir, lane) in this controller (pass --adopt to launch anyway);
#   76 INCONCLUSIVE-OOM only with LANE-LOCAL anchored evidence AND a nonzero runner status: an ERROR verdict
#    whose own line carries `cgroup resource event during execution` AND `memory.events oom_kill +`. With
#    rc 0 that line is NOT 76 (the ordinary fallback returns 1). The SHARED slice's oom_kill
#    delta is a WARNING beside a failing lane and never causes 76 (any neighbour can bump it), so a
#    shared delta keeps the runner's own status. Not a lane FAIL.
#    Classification uses owned evidence only: the runner's checkout line, the exact anchored run-gate verdict, the
#    result.json lane/verdict/code checked against this commit's lane declaration for unknown-lane refusal, and the
#    OOM counters. Free lane output (test stderr in lane.log) never decides a verdict; it may print OOMKilled, Killed,
#    exit 137 or BUDGET_EXCEEDED anywhere.
# Never prints secrets. Host, SSH key, pin and identity command come only from the private host table (README, docs/CONFIGURATION.md).
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2

die() { echo "remote-gate.sh: $*" >&2; exit "${2:-2}"; }

# The program-directory tool read other names; a stale setting would be ignored silently, so name the replacement (never mapped).
for renamed in REMOTE_GATE_V1001_SLOTS:CONTROLLER_REMOTE_SLOTS REMOTE_GATE_V1001_BUDGET_MB:CONTROLLER_REMOTE_BUDGET_MB \
               REMOTE_GATE_WEIGHT_MB:CONTROLLER_REMOTE_WEIGHT_MB REMOTE_GATE_SLOT_WAIT_S:CONTROLLER_REMOTE_SLOT_WAIT_S \
               REMOTE_GATE_WAIT_PSI:CONTROLLER_REMOTE_WAIT_PSI REMOTE_GATE_DRYRUN:CONTROLLER_REMOTE_DRYRUN \
               REMOTE_GATE_PY:CONTROLLER_REMOTE_PYTHON REMOTE_GATE_DRY_HOLD:CONTROLLER_REMOTE_DRY_HOLD; do
  old_name=${renamed%%:*}
  [[ -z ${!old_name:-} ]] || echo "remote-gate.sh: WARNING: $old_name is set but not read here (not mapped); use ${renamed#*:}" >&2
done

# --- status --occupancy: the ONLY supported read of remote-gate admission state ---------------------
# Defined before argument parsing, because `status` is a READ: it needs no lane, no commit, no project, no
# host table and no ssh contact, and it takes no admission lock. An mtime and /proc/locks are NOT readings of
# this state (the header records both measured failures).
slot_lock_state() {
  # slot_lock_state <lock file>: print FREE, HELD, or UNREADABLE <why> for one lock file.
  # The flock is taken with -n and DROPPED at once: this asks the kernel one question and keeps nothing, so a
  # monitoring read can never become the slot holder that the next real lane waits on. A file this user
  # cannot open is UNREADABLE, never HELD: a failed read is not occupancy.
  local file=$1 err rc=0
  if [[ ! -e $file ]]; then printf 'FREE\n'; return 0; fi   # a held slot necessarily HAS its file
  err=$(flock -n "$file" true 2>&1) || rc=$?
  if (( rc == 0 )); then
    if [[ -n $err ]]; then printf 'UNREADABLE %s\n' "$err"; else printf 'FREE\n'; fi
  elif (( rc == 1 )) && [[ -z $err ]]; then printf 'HELD\n'
  elif [[ -n $err ]]; then printf 'UNREADABLE %s\n' "$err"
  else printf 'UNREADABLE flock exited %s\n' "$rc"; fi
}

record_summary() {
  # record_summary <holder record>: print the identity the acquisition path wrote and whether the recorded
  # pid is present. Liveness is asked of /proc only: no signal is sent to a pid this reader did not start,
  # and the answer is advisory anyway (a zombie keeps a /proc entry).
  local file=$1 line pid='' run='' weight='' started='' home='' state=''
  # A record that disappeared between the caller's test and this read is GONE, not unreadable: the two
  # answers are different facts and this reader does not collapse them.
  if [[ ! -r $file ]]; then
    if [[ -e $file ]]; then printf 'holder=unknown record=UNREADABLE'; else printf 'holder=unknown record=gone'; fi
    return 0
  fi
  while IFS= read -r line; do
    case $line in
      pid=*) pid=${line#*=} ;;
      run=*) run=${line#*=} ;;
      weight=*) weight=${line#*=} ;;
      started_utc=*) started=${line#*=} ;;
      controller_home=*) home=${line#*=} ;;
      *) ;;   # host=/slot= say which slot the record is about; the file NAME already answers that
    esac
  done < "$file"
  if [[ $pid =~ ^[0-9]+$ ]]; then
    if [[ -d /proc/$pid ]]; then state=present; else state=absent; fi
  else state=invalid; fi
  printf 'pid=%s run=%s weight=%s started_utc=%s controller_home=%s pid-state=%s' \
    "${pid:-unknown}" "${run:-unknown}" "${weight:-unknown}" "${started:-unknown}" "${home:-unknown}" "$state"
}

occupancy_line() {
  # occupancy_line <host> <slot> <slot_lock_state output>: one line, from the FLOCK first and the record second.
  local host=$1 slot=$2 out=$3
  local state tail=''
  local record=$lockdir/$host.slot$slot.holder
  state=${out%% *}
  [[ $out == "$state" ]] || tail=${out#* }
  case $state in
    HELD)
      if [[ -e $record ]]; then
        printf '%s slot%s: HELD %s\n' "$host" "$slot" "$(record_summary "$record")"
      else
        printf '%s slot%s: HELD holder=unknown (no holder record: another controller home took it, or the writer predates the record)\n' "$host" "$slot"
      fi ;;
    FREE)
      if [[ -e $record ]]; then
        printf '%s slot%s: FREE STALE-RECORD %s (the flock is free, so this record is stale)\n' \
          "$host" "$slot" "$(record_summary "$record")"
      else
        printf '%s slot%s: FREE\n' "$host" "$slot"
      fi ;;
    *)
      printf '%s slot%s: %s %s (the flock could not be read; this is not an occupied slot)\n' \
        "$host" "$slot" "$state" "$tail" ;;
  esac
}

handle_status() {
  # handle_status [--occupancy] [host-alias]: the READ-ONLY occupancy report (see the header). It reads, prints
  # and exits; it never takes, holds or releases an admission lock and never writes admission state.
  local -a hosts=() indices=()
  local arg host f base idx n state out held
  local slots
  [[ ${1-} == --occupancy ]] || die "status: only --occupancy is supported (usage: remote-gate.sh status --occupancy [host-alias])"
  shift
  if (($#)); then hosts=("$1"); shift; fi
  (($# == 0)) || die "status --occupancy takes at most one host alias (unexpected '$1')"
  if ((${#hosts[@]} == 0)); then
    [[ -n ${CONTROLLER_REMOTE_GATE_HOSTS:-} ]] || die 'status --occupancy: no host given and CONTROLLER_REMOTE_GATE_HOSTS is empty; name a host alias, or set the allow-list of hosts that may receive a gate'
    read -r -a hosts <<< "${CONTROLLER_REMOTE_GATE_HOSTS}"
  fi
  for arg in "${hosts[@]}"; do controller_validate_host_alias "$arg" || exit 2; done
  # An empty home would turn $lockdir into a root-level path and report FREE from a directory that is not
  # this controller's: refuse rather than answer from the wrong place.
  [[ -n $CONTROLLER_HOME ]] || die 'status --occupancy: CONTROLLER_HOME is empty (controller_init could not resolve it; the home directory does not exist)'
  slots=${CONTROLLER_REMOTE_SLOTS:?CONTROLLER_REMOTE_SLOTS is not set: it comes from scripts/controller/.env.controller (1..8, 4 in the shipped default)}
  [[ $slots =~ ^[1-8]$ ]] || die 'CONTROLLER_REMOTE_SLOTS must be 1..8'
  lockdir=$CONTROLLER_HOME/remote-gate-locks
  if [[ -d $lockdir ]]; then
    printf 'remote-gate.sh: occupancy read from %s (read-only: each slot flock is taken and dropped at once)\n' "$lockdir"
  else
    printf 'remote-gate.sh: occupancy: no lock directory at %s yet (no admission has taken a slot in this controller home), so every slot below is FREE\n' "$lockdir"
  fi
  for host in "${hosts[@]}"; do
    # The configured geometry (every writer uses CONTROLLER_REMOTE_SLOTS), plus any slot file this lock
    # directory still holds: a lowered CONTROLLER_REMOTE_SLOTS must not hide a slot somebody still holds.
    indices=()
    for ((n = 1; n <= slots; n++)); do indices+=("$n"); done
    for f in "$lockdir/$host".slot*; do
      [[ -e $f ]] || continue
      base=${f#"$lockdir/$host.slot"}
      case $base in *.holder) continue ;; esac
      [[ $base =~ ^[0-9]+$ ]] || continue
      idx=$((10#$base))
      (( idx > slots )) && indices+=("$idx")
    done
    mapfile -t indices < <(printf '%s\n' "${indices[@]}" | sort -n -u)
    held=0
    for n in "${indices[@]}"; do
      out=$(slot_lock_state "$lockdir/$host.slot$n")
      state=${out%% *}
      [[ $state != HELD ]] || held=$((held + 1))
      occupancy_line "$host" "$n" "$out"
    done
    printf '%s admit: %s (transient acquisition ticket, held only while a caller is choosing slots)\n' \
      "$host" "$(slot_lock_state "$lockdir/$host.admit")"
    printf '%s: %s of %s listed slot(s) held\n' "$host" "$held" "${#indices[@]}"
  done
  return 0
}

case ${1-} in
  status) shift; handle_status "$@"; exit $? ;;
esac

[[ $# -ge 4 ]] || die 'usage: remote-gate.sh <host-alias> <project-dir> <lane> <commit-or-branch> [--base <ref>] [--collect-store <rel>]... [--seed-store <dir>=<rel>]... [--store-max-mib <n>] [-- extra lane args...]  (run-gate ends its own options BEFORE these: they are LANE flags/the lane argv, not run-gate flags)'
host=$1 pdir=$2 lane=$3 ref=$4; shift 4
base=''
adopt=0
store_args=()   # --collect-store REL / --store-max-mib N, forwarded to remote-gate.py as separate argv words (RG-298)
store_max=''
while [[ ${1:-} == --base || ${1:-} == --collect-store || ${1:-} == --store-max-mib || ${1:-} == --seed-store || ${1:-} == --adopt ]]; do
  opt=$1
  if [[ $opt == --adopt ]]; then adopt=1; shift; continue; fi
  [[ $# -ge 2 && -n $2 ]] || die "$opt needs a value"
  case $opt in
    --base) [[ -z $base ]] || die '--base given twice'; base=$2 ;;
    --collect-store)
      # the same refusals remote-gate.py makes (it normalises and checks symlinks), here before any slot is taken
      [[ $2 != /* && $2 =~ ^[A-Za-z0-9._@+=,:/-]+$ ]] || die "--collect-store '$2' must be a relative path of A-Za-z0-9._@+=,:/- characters"
      [[ /$2/ != */../* ]] || die "--collect-store '$2' must stay inside the repository (no '..')"
      [[ /$2/ != */.git/* ]] || die "--collect-store '$2' must not have a '.git' component"
      store_args+=(--collect-store "$2") ;;
    --seed-store)
      # <local dir>=<rel>: the runner runs from a throwaway worktree, so the local side is made absolute HERE (the caller's cwd)
      [[ $2 == *=* && $2 != *=*=* ]] || die "--seed-store '$2' must be <local dir>=<relative path> (exactly one '=')"
      seed_local=${2%%=*} seed_rel=${2#*=}
      [[ -n $seed_local && -d $seed_local ]] || die "--seed-store '$2': the local side is not an existing directory"
      [[ $seed_rel != /* && $seed_rel =~ ^[A-Za-z0-9._@+,:/-]+$ && /$seed_rel/ != */../* ]] || die "--seed-store '$2': the target must be a relative path inside the repository"
      [[ /$seed_rel/ != */.git/* ]] || die "--seed-store '$2': the target must not have a '.git' component"
      seed_local=$(cd -- "$seed_local" && pwd -P) || die "--seed-store '$2': cannot resolve the local directory"
      store_args+=(--seed-store "$seed_local=$seed_rel") ;;
    --store-max-mib)
      [[ -z $store_max ]] || die '--store-max-mib given twice'
      [[ $2 =~ ^[1-9][0-9]{0,6}$ ]] || die "--store-max-mib '$2' must be a positive whole number of MiB"
      store_max=$2; store_args+=(--store-max-mib "$2") ;;
  esac
  shift 2
done
extra=()
if [[ ${1:-} == -- ]]; then shift; extra=("$@"); elif [[ $# -gt 0 ]]; then die "unexpected argument '$1' (extra lane arguments go after --)"; fi
# The old pass-through spelling `-- --base <ref>` (or `--base=<ref>`) reaches the same effect as the --base option: only
# remote-gate.py's own --base also bundles the base commit, so the host has it; run-gate alone would not find it there.
kept=()
while (( ${#extra[@]} > 0 )); do
  case ${extra[0]} in
    --base|--base=*)
      [[ -z $base ]] || die '--base given twice (option and pass-through)'
      if [[ ${extra[0]} == --base ]]; then
        [[ ${#extra[@]} -ge 2 && -n ${extra[1]} ]] || die '--base needs a ref'
        base=${extra[1]}; extra=("${extra[@]:2}")
      else
        base=${extra[0]#--base=}; extra=("${extra[@]:1}")
        [[ -n $base ]] || die '--base needs a ref'
      fi ;;
    *) kept+=("${extra[0]}"); extra=("${extra[@]:1}") ;;
  esac
done
extra=(${kept[@]+"${kept[@]}"})
# The `--` a caller types is THIS wrapper's own separator: the arg loop above consumes the first one, so a caller who used
# the documented one marker arrives with `extra=(--shard 2/8)` and a caller who used the old two-marker workaround
# arrives with a leading `--` still in place. run-gate's marker is inserted exactly once, by the rendered job, so strip
# the caller's: both spellings then reach the host as the same EXTRA array (AGC-54). Idempotent (a loop, like
# lane_extra() on the runner side), and needed there as well because the runner snapshot comes from origin/main while
# this file is read from the checkout it lives in.
while [[ ${extra[0]:-} == -- ]]; do extra=("${extra[@]:1}"); done
controller_validate_host_alias "$host" || exit 2
[[ $pdir != /* && $pdir != *..* ]] || die 'project dir must be relative to the repo root and stay inside it'
[[ $lane =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || die 'invalid lane name'
# The run name is ALSO an admission fact: the holder record written on acquire names this run, and the same
# name identifies this invocation's log and record. It depends on nothing that admission produces, so it is
# built once, here, instead of after the slots are taken.
ts=$(date -u +%Y%m%dT%H%M%S)
safe=$(printf '%s' "$lane" | tr -c 'A-Za-z0-9\n' -)
# Put the PID before variable-length fields so it survives the runner's 60-character name limit.
name="rgw-${ts}-p$$-${safe}-${host}"; name=${name:0:60}

# Which aliases may receive a gate is local policy: the host table also names acceptance hosts that must never get one.
case " ${CONTROLLER_REMOTE_GATE_HOSTS:-} " in
  *" $host "*) ;;
  *) die "host '$host' is not in CONTROLLER_REMOTE_GATE_HOSTS (space-separated aliases allowed to receive gates; set it in .env.controller.local)" ;;
esac
hosts_file=${CONTROLLER_REMOTE_HOSTS_FILE:-$CONTROLLER_HOSTS_FILE}
[[ $hosts_file == /* ]] || hosts_file=$CONTROLLER_HOME/$hosts_file
[[ -f $hosts_file ]] || die "host table missing: $hosts_file"
# Membership in the host table is CONFIGURATION too, and it must be refused here rather than
# discovered halfway: the table carries the ssh argv, the pin file and the on-host guard, so an
# alias it does not name cannot be contacted safely at all -- whatever the provider-API switch says
# (it used to be caught only because every call happened to resolve the api_check first).
controller_host_scalar "$host" guard "$hosts_file" >/dev/null || die "alias '$host' is not in the host table $hosts_file" 3
# The provider-API switch is CONFIGURATION: validate it once, before anything contacts a host.
provider_api_check=$(controller_flag_state CONTROLLER_HOST_API_CHECK_REQUIRED) || exit 2
py=${CONTROLLER_REMOTE_PYTHON:?CONTROLLER_REMOTE_PYTHON is not set: it comes from scripts/controller/.env.controller (python3 in the shipped default, needs 3.11+ for tomllib)}
"$py" -c 'import tomllib' 2>/dev/null || die "$py cannot import tomllib (needs Python 3.11+); set CONTROLLER_REMOTE_PYTHON"
repo=$(git -C "$CONTROLLER_REPO" rev-parse --show-toplevel 2>/dev/null) || die "CONTROLLER_REPO is not a git checkout: $CONTROLLER_REPO"

# 1. commit
sha=$(git -C "$repo" rev-parse --verify --quiet "$ref^{commit}" || git -C "$repo" rev-parse --verify --quiet "origin/$ref^{commit}") || sha=''
if [[ -z $sha ]]; then
  # AGC-49: WHICH KIND of failure this is decides the remedy, and one of the old remedies is a no-op. The
  # text ended in "(fetch it first)" for every case, so a truncated or mistyped OBJECT ID sent the caller to
  # `git fetch`, which cannot produce it -- a local object either exists or it does not, and an absent one
  # does not arrive from a remote because someone typed it wrong. The arms below are separated by what the
  # STRING IS, never by a network probe: this is a refusal path and must not contact a remote to word itself.
  if [[ $ref =~ ^[0-9a-f]{4,40}$ ]]; then
    # An all-hex string short enough to be an id is being used AS an id. Ask the local object store, which
    # is shared with every worktree, whether some object carries this prefix.
    prefix_hit=$(git -C "$repo" rev-parse --disambiguate="$ref" 2>/dev/null | head -n 1)
    if [[ -n $prefix_hit ]]; then
      # An object with this prefix IS in the repository but does not dereference to a commit -- a tree,
      # a blob or an annotated tag. Fetching cannot change that either: the object is already here and
      # its TYPE is what is wrong. Measured: `rev-parse --verify <tree>^{commit}` fails exactly here.
      obj_type=$(git -C "$repo" cat-file -t "$prefix_hit" 2>/dev/null || printf 'object')
      die "cannot resolve '$ref' to a COMMIT: an object with that prefix exists in $repo ('$prefix_hit') but it is a $obj_type, not a commit. A gate takes a commit, so fetching again changes nothing -- pass the commit that owns it (for a tree, its enclosing commit; for a tag, its ^{commit})."
    fi
    die "cannot resolve '$ref': no object in $repo carries that prefix. A mistyped or missing id is not something \`git fetch\` can produce, so fetching would be a no-op with a wrong explanation -- re-check the characters, or read the id from a run's own record (its .wt / meta.json sha) if this was a gate."
  fi
  die "cannot resolve '$ref' to a commit in $repo, and origin/$ref does not resolve either: this ref genuinely exists in neither the local repository nor origin, which is the case \`git -C $repo fetch\` was always meant for. (A branch that was never pushed is the exception: no fetch will create it.)"
fi
[[ $sha =~ ^[0-9a-f]{40}$ ]] || die "unexpected commit id '$sha'"
if [[ -n $base ]]; then
  git -C "$repo" rev-parse --verify --quiet "$base^{commit}" >/dev/null || die "--base '$base' does not resolve to a commit in $repo"
fi

api_check() {
  # Provider control-panel identity check. THIS IS A PROVIDER-AVAILABILITY DEPENDENCY, not a
  # transport one: when a provider's API is down (measured 2026-12-10: netcup answered HTTP 503 for
  # every server-details call) this refused every remote gate although SSH, DNS and the hosts were
  # fine. Operator decision 2026-12-10: normal operation does not call the provider. Identity is
  # established (a) by DNS/address resolution of the alias and (b) by the on-host `guard`, which
  # reads the provider-assigned /etc/vbpub/server-id and is repeated on EVERY remote command.
  #
  # The switch is CONTROLLER_HOST_API_CHECK_REQUIRED, classified by the kit's ONE boolean
  # vocabulary (`controller_flag_state` in lib.sh: `1`/`true`/`yes`/`on` enable,
  # `0`/`false`/`no`/`off` and unset/empty disable, anything else refuses). A bare non-empty test
  # would treat `0` as ON. The value is validated ONCE at startup (below), so this is a plain read.
  # CONTROLLER_REMOTE_API_CHECK only selects WHICH check runs; it does not enable one by itself.
  [[ ${provider_api_check:-off} == on ]] || return 0
  if [[ -n ${CONTROLLER_REMOTE_API_CHECK:-} ]]; then "$CONTROLLER_REMOTE_API_CHECK" "$host"; return $?; fi
  local -a command=()
  controller_host_argv command "$host" api_check "$hosts_file" || return 2
  (cd -- "$CONTROLLER_HOME" && "${command[@]}")
}
remote_probe() {
  # One identity-guarded read-only command on the host: the same wrapping hx.sh uses, but against this script's host table.
  local remote_command=$1 guard script quoted
  local -a ssh_argv=()
  controller_host_argv ssh_argv "$host" ssh "$hosts_file" || return 1
  guard=$(controller_host_scalar "$host" guard "$hosts_file") || return 1
  script=$(printf 'set -e\nif ! { %s\n}; then printf "GUARD-FAIL\\n" >&2; exit 98; fi\n%s\n' "$guard" "$remote_command")
  quoted=$(python3 -c 'import shlex,sys; print(shlex.quote(sys.argv[1]))' "$script") || return 1
  "${ssh_argv[@]}" "bash -c $quoted"
}

# 2. identity: the on-host guard is the fail-closed check; the provider API is opt-in (one switch, see api_check).
api_check >/dev/null 2>&1 || die "provider identity check for $host FAILED; refusing to contact the host" 3

# 2c. this run's own identity, needed BEFORE admission: a duplicate is refused without waiting for a slot, and the
#     evidence a caller reads while the run is live is named here.
out=${CONTROLLER_REMOTE_OUT:-$CONTROLLER_HOME/remote-gates}
logs=$CONTROLLER_LOGS_DIR
# `ts`, `safe` and `name` were built above, before the allow-list check: AGC-56's holder record names this run,
# and this run's own claim/log/record are keyed on the same name here.
mkdir -p -- "$out"
out=$(cd -- "$out" && pwd -P) || die "cannot enter the run output directory $out" 3
run_dir=$out/$name
final=$logs/$name.log
has_run_records() {
  [[ -e $run_dir || -L $run_dir || -e $final || -L $final ]] && return 0
  compgen -G "$logs/$name.verdict-*.json" >/dev/null
}
has_run_records && die "run name '$name' already has records; run record: NOT CREATED"

# 2d. duplicate refusal (AGC-55 ii). run-gate keys its in-flight record by (project_dir, lane), and a second launch
#     of the SAME key in one worktree FOLLOWS the first one there (`... follow — no new container was started`) instead
#     of starting its own: both clients then stream a live log, so the duplication looks exactly like success. That is
#     a dangerous DEFAULT for a scheduler, and this wrapper is where a controller can see it. The claim below is written
#     per run (name, host, project_dir, lane, commit, owner pid and that process's START time, and, once it ends,
#     finished_utc + rc). A claim is LIVE while it has no finished_utc and its owner either provably runs (pid AND start
#     time match) or CANNOT be resolved from here: a pid from another PID namespace reads as UNKNOWN, and assuming death
#     there would be a certification of life the caller never made. A DEAD owner whose pid number was REUSED reads DEAD,
#     because the start time is the identity -- exactly how run-gate's own inflight record answers this question.
#     `--adopt` is the explicit opt-in: it launches anyway and says which live run this launch is sharing.
claims_dir=$CONTROLLER_HOME/remote-gate-claims
liveness_dir=$CONTROLLER_HOME/remote-gate-liveness
mkdir -p -- "$claims_dir" "$liveness_dir"
claim_file=$claims_dir/$name.json
claim_write() {
  # claim_write <finished_utc|-> <rc|->: rewrite this run's claim atomically. The finish call repeats the identity
  # arguments because the whole file is rewritten; it is small and this directory is private controller state.
  "$py" - "$claim_file" "$name" "$host" "$pdir" "$lane" "$sha" "$run_dir" "$ts_utc" "$$" "$pid_start" "$pid_ns" "$boot_id" "$1" "$2" <<'PYCLAIM'
import json, os, sys
(path, name, host, pdir, lane, sha, run_dir, started, pid, start, pns, boot, finished, rc) = sys.argv[1:15]
claim = {"schema": 1, "name": name, "host": host, "project_dir": pdir, "lane": lane, "sha": sha,
         "run_dir": run_dir, "started_utc": started, "pid": int(pid),
         "pid_start": int(start) if start.isdigit() else None,
         "pid_namespace": pns or None, "boot_id": boot or None}
if finished != "-":
    claim["finished_utc"] = finished
    claim["rc"] = int(rc) if rc.lstrip("-").isdigit() else None
tmp = path + ".tmp" + str(os.getpid())
fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(claim, handle, indent=1, sort_keys=True)
        handle.write("\n")
    os.replace(tmp, path)
finally:
    try: os.unlink(tmp)
    except OSError: pass
PYCLAIM
}
ts_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
pid_start=$(awk '{ sub(/^.*\) /, ""); print $20 }' "/proc/$$/stat" 2>/dev/null) || pid_start=
# The owner is identified by a CONJUNCTION, exactly as run-gate's own inflight record does it: pid + that process's
# start time, plus the PID NAMESPACE it was written in and the boot id. Without the namespace, a pid from another
# namespace either reads absent here (mistaken for a dead owner) or names an unrelated live process; with it, "absent"
# means DEAD only when the claim came from THIS namespace, and a foreign pid stays UNKNOWN (which reads as LIVE).
pid_ns=$(readlink /proc/self/ns/pid 2>/dev/null) || pid_ns=
boot_id=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null) || boot_id=
duplicate=$("$py" - "$claims_dir" "$pdir" "$lane" "$sha" "$name" "$pid_ns" "$boot_id" <<'PYDUP'
import json, os, sys
claims, pdir, lane, own_sha, own, my_ns, my_boot = sys.argv[1:8]

def owner(claim):
    """True alive, False provably dead, None cannot be resolved from here (never a silent 'dead').
    A claim from ANOTHER pid namespace (or another boot) is UNKNOWN: its pid does not name a process here."""
    pid, start = claim.get("pid"), claim.get("pid_start")
    if claim.get("pid_namespace") != my_ns or claim.get("boot_id") != my_boot:
        return None
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        with open("/proc/%d/stat" % pid, "rb") as handle:
            data = handle.read().decode("utf-8", "replace")
    except OSError:
        return False        # same namespace, same boot, no such pid: that owner is provably gone
    try:
        fields = data[data.rindex(")") + 2:].split()
    except ValueError:
        return None
    if len(fields) < 20:
        return None
    if start is None:
        return True     # a claim without a start time: existence is everything there is to read
    return fields[19] == str(start)     # field 22 of /proc/<pid>/stat; a REUSED pid must not read as alive

for entry in sorted(os.listdir(claims)):
    if not entry.endswith(".json"):
        continue
    try:
        with open(os.path.join(claims, entry), encoding="utf-8") as handle:
            claim = json.load(handle)
    except (OSError, ValueError):
        continue
    if not isinstance(claim, dict) or claim.get("name") in (None, own):
        continue
    # THE COMMIT IS PART OF THE IDENTITY (CTL-62). The key used to be (project_dir, lane) only, so a
    # run gate-different COMMITS of the same lane -- routine, and keyed apart by the slot locks,
    # which is why both can be admitted in the first place -- refused each other with exit 79 and
    # named a run the caller was not duplicating. run-gate's own in-flight record keys on
    # (project_dir, lane) because ONE worktree holds one checkout; this wrapper must key on what
    # makes two launches the SAME launch, and the commit is what the lane is judged on.
    # A `?` sha (a claim written before this field was readable) is NOT treated as equal: it can
    # never prove a duplicate, and refusing a launch on a guessed key is the defect being removed.
    if claim.get("project_dir") != pdir or claim.get("lane") != lane:
        continue
    if own_sha and claim.get("sha") != own_sha:
        continue
    if claim.get("finished_utc"):
        continue     # a finished run blocks nobody: re-running one lane is routine
    state = owner(claim)
    if state is False:
        continue     # the owner is provably gone: a stale claim is not a live run
    print("\t".join([str(claim.get("name")), str(claim.get("host") or "?"), str(claim.get("started_utc") or "?"),
                     str(claim.get("sha") or "?"), str(claim.get("pid") or "?"),
                     "unknown-here" if state is None else "alive", str(claim.get("run_dir") or "?")]))
    break
PYDUP
)
if [[ -n $duplicate ]]; then
  IFS=$'\t' read -r dup_name dup_host dup_started dup_sha dup_pid dup_state dup_dir <<< "$duplicate"
  if (( adopt )); then
    echo "remote-gate.sh: --adopt: a run for $pdir:$lane is already LIVE ($dup_name on $dup_host, owner pid $dup_pid $dup_state, started $dup_started); launching anyway and treating that run as the one this launch shares" >&2
  else
    {
      echo 'remote-gate.sh: REFUSED: a LIVE run already holds this (project_dir, lane) in this controller'
      echo "  existing run: $dup_name"
      echo "  host:         $dup_host"
      echo "  started:      $dup_started   commit: $dup_sha"
      echo "  owner:        pid $dup_pid ($dup_state)"
      echo "  project:lane: $pdir:$lane"
      echo "  run record:   $dup_dir"
      echo 'A second launch would follow or duplicate that run instead of starting its own, and both clients would'
      echo 'stream a live log — the duplicate would look like success. Wait for it, use a distinct lane or worktree,'
      echo 'or pass --adopt to launch anyway (run-gate then follows the run it finds).'
    } >&2
    exit 79
  fi
fi
claim_write - -
wt=''
# AGC-56's holder records and this run's claim are released by the ONE exit trap below, so the two rules meet
# here: the slot arrays exist BEFORE that trap is installed, so it can never run `close_slots` with an unset
# variable (a `die` between here and the acquisition loop still exits through it); `close_slots` itself is
# defined further down, beside the lock directory it reads, and a trap resolves a function at CALL time.
held=(); lockfds=(); waited=0
# Set once inside the first selection pass (the record's started_utc), never restamped by a later
# pass. Declared here because the script runs under `set -u` and a pass that finds every slot
# immediately still reads it.
acq_utc=''
# shellcheck disable=SC2329 # installed as the EXIT trap below
cleanup() { [[ -z $wt ]] || git -C "$repo" worktree remove --force "$wt" >/dev/null 2>&1 || echo "remote-gate.sh: could not remove $wt" >&2; }
# shellcheck disable=SC2329 # installed as the EXIT trap below
finish() {
  local rc=$?
  stop_monitor
  claim_write "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$rc" >/dev/null 2>&1 || true
  close_slots --release
  cleanup
}
trap finish EXIT
# 2e. liveness (AGC-55 iii). The host job writes a heartbeat that does not depend on the lane printing anything (the
#     controller suite is silent for an hour by construction); this wrapper reads it and keeps a record the CALLER can
#     read. Its states are kept apart ON PURPOSE: working (the stamp advanced), stalled (the same stamp for N reads),
#     absent (the job has not written one yet), and unreachable (this client could not read the host -- which is not
#     the same fact as a dead worker, and a "could not determine" is never reported as an observation).
heartbeat_s=${CONTROLLER_REMOTE_HEARTBEAT_S:?CONTROLLER_REMOTE_HEARTBEAT_S is not set: it comes from scripts/controller/.env.controller (seconds between worker-heartbeat reads, 60 in the shipped default)}
[[ $heartbeat_s =~ ^[0-9]+$ ]] || die 'CONTROLLER_REMOTE_HEARTBEAT_S must be a non-negative integer'
stall_reads=${CONTROLLER_REMOTE_HEARTBEAT_STALL_READS:?CONTROLLER_REMOTE_HEARTBEAT_STALL_READS is not set: it comes from scripts/controller/.env.controller (consecutive unchanged reads that mean STALLED, 3 in the shipped default)}
[[ $stall_reads =~ ^[1-9][0-9]*$ ]] || die 'CONTROLLER_REMOTE_HEARTBEAT_STALL_READS must be a positive whole number'
max_reads=${CONTROLLER_REMOTE_HEARTBEAT_MAX_READS:?CONTROLLER_REMOTE_HEARTBEAT_MAX_READS is not set: it comes from scripts/controller/.env.controller (a hard cap on heartbeat reads, 360 in the shipped default)}
[[ $max_reads =~ ^[1-9][0-9]*$ ]] || die 'CONTROLLER_REMOTE_HEARTBEAT_MAX_READS must be a positive whole number'

# 3. admission: k of N flock slots, weighed on memory (MiB) AND measured CPU demand (cores).
#    MEMORY, unchanged: declared resources.memory at that commit / measured peak + 15% / a lane-class default.
#    CPU (AGC-55): the old weight had no CPU term at all, while every tester-unified lane inherits the environment's
#    `cpus = "3"` cap and they all share what the host really has. PSI is a MEMORY signal, so CPU over-admission never
#    fired (measured: two co-admitted suite lanes ran one TAP subtest a median 1.79x slower, worst 3.9-5.7x). The unit
#    here is MEASURED demand, NEVER the declared `resources.cpus` cap: a peer sampled its own --cpus 3 r2 lanes at
#    0.3-0.9 vCPU each (mutation is serial), so the cap sum overstates real demand ~3x and weighing it would
#    over-serialise a campaign. The measurement is the project's COMMITTED footprint manifest at this commit
#    (`run-gate footprint <lane> --write`, key lanes.<lane>.cpu_cores), or the optional third column of the local
#    weights table. A lane with no measurement adds no CPU weight and the admission line SAYS SO -- a made-up core
#    count is the invented default this kit refuses, and a silent zero would certify an unmeasured demand as measured.
slots=${CONTROLLER_REMOTE_SLOTS:?CONTROLLER_REMOTE_SLOTS is not set: it comes from scripts/controller/.env.controller (1..8, 4 in the shipped default)}      # total slots; unit = budget / slots. Keep one value for every caller.
[[ $slots =~ ^[1-8]$ ]] || die 'CONTROLLER_REMOTE_SLOTS must be 1..8'
budget_mb=${CONTROLLER_REMOTE_BUDGET_MB:?CONTROLLER_REMOTE_BUDGET_MB is not set: it comes from scripts/controller/.env.controller (MiB, 5120 in the shipped default)}   # the host gate slice's MemoryHigh (host-owned limit)
[[ $budget_mb =~ ^[0-9]+$ && $budget_mb -ge $slots ]] || die 'CONTROLLER_REMOTE_BUDGET_MB must be a positive integer MiB, at least one per slot'
unit=$(( budget_mb / slots ))
# The CPU capacity is the host's own core count (host-owned, like the MiB budget). It is NOT read from the lane
# declaration: `resources.cpus` is the ENVIRONMENT cap every lane shares, and it is what overstates demand.
cpus=${CONTROLLER_REMOTE_CPUS:?CONTROLLER_REMOTE_CPUS is not set: it comes from scripts/controller/.env.controller (the host core count, 8 in the shipped default)}
[[ $cpus =~ ^[1-9][0-9]*$ ]] || die 'CONTROLLER_REMOTE_CPUS must be a positive whole number of cores'
(( cpus >= slots )) || die "CONTROLLER_REMOTE_CPUS ($cpus) must be at least one core per slot ($slots)"
unit_cpu=$(( cpus / slots ))   # cores one slot represents
weights_file=${CONTROLLER_REMOTE_WEIGHTS_FILE:-$CONTROLLER_HOME/remote-gate-weights.tsv}
weight_line=$("$py" - "$repo" "$sha" "$pdir" "$lane" "$weights_file" "${CONTROLLER_REMOTE_WEIGHT_MB:-}" "$unit" "$unit_cpu" <<'PYEOF'
import json, math, re, subprocess, sys, tomllib
repo, sha, pdir, lane, wf, forced_mb, unit, unit_cpu = sys.argv[1:9]
unit = int(unit)
unit_cpu = int(unit_cpu)

def emit(mem, cpu, cpu_from):
    mem_need = max(1, math.ceil(round(mem / unit, 6)))
    cpu_need = 0 if cpu is None else max(1, math.ceil(round(cpu / unit_cpu, 6)))
    # "-" rather than an empty field: `read` with IFS=tab COLLAPSES runs of tabs, so an empty field would vanish
    # and its neighbours would shift into the wrong variables.
    print("%d\t%s\t%d\t%d\t%s" % (math.ceil(round(mem, 6)), "-" if cpu is None else round(cpu, 3),
                                  mem_need, cpu_need, cpu_from))
    sys.exit()

def show(path):   # the file as of THIS commit: a weight must describe what is judged, not the working tree
    r = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (sha, path)], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None

def mb(v):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kmgKMG])i?[bB]?", str(v).strip())
    if not m: return None
    return float(m.group(1)) * {"k": 1/1024, "m": 1, "g": 1024}[m.group(2).lower()]

if forced_mb:
    emit(float(forced_mb), None, "not-weighed")
pdir = pdir.rstrip("/")
declared = None
text = show(pdir + "/run-gate.toml")
if text:
    try:
        lanes = tomllib.loads(text).get("lanes") or {}
        declared = mb((lanes.get(lane) or {}).get("resources", {}).get("memory", ""))
    except Exception:
        pass
measured = None
measured_cpu = None
try:
    for line in open(wf):
        if line.startswith("#") or not line.strip(): continue
        fields = line.split("\t")
        if fields[0].strip() != "%s:%s" % (pdir, lane): continue
        if len(fields) > 1 and fields[1].strip():
            measured = float(fields[1]) * 1.15   # measured peak + 15% headroom
        if len(fields) > 2 and fields[2].strip():   # optional measured CPU cores (column 3)
            try: measured_cpu = float(fields[2])
            except ValueError: measured_cpu = None
except FileNotFoundError:
    pass    # no table yet is the documented fallback (declared memory, else the lane class default)
except OSError as error:
    print("remote-gate.sh: WARNING: weights file %s exists but cannot be read (%s); falling back to the declared or class weight" % (wf, error.strerror), file=sys.stderr)
cands = [x for x in (declared, measured) if x]
if cands:
    mem = min(cands)
elif re.search(r"(^|[-_])(r2|mutation|self-qualification[-a-z]*|campaign)($|[-_])", lane):
    mem = 2 * unit    # unknown R2-class lane: two slots until it is measured
else:
    mem = unit        # unknown ordinary lane: one slot, record its peak afterwards
# CPU: measured demand only (see the admission comment above). The optional weights-table column is the operator's
# own measurement of this host; the committed footprint manifest is the lane's measured cost at this commit.
cpu_weight = measured_cpu
cpu_from = "weights-table" if measured_cpu is not None else None
if cpu_weight is None:
    manifest = show(pdir + "/run-gate.footprint.json")
    if manifest:
        try:
            entry = (json.loads(manifest).get("lanes") or {}).get(lane) or {}
            cores = entry.get("cpu_cores") or {}
            for key, label in (("avg_median", "footprint-avg"), ("max", "footprint-peak")):
                value = cores.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                    cpu_weight, cpu_from = float(value), label
                    break
        except (ValueError, AttributeError):
            pass
if cpu_weight is not None and cpu_weight <= 0:
    cpu_weight, cpu_from = None, None
emit(mem, cpu_weight, cpu_from or "unmeasured")
PYEOF
)
IFS=$'\t' read -r weight cpu_weight mem_need cpu_need cpu_from <<< "$weight_line"
[[ $cpu_weight == - ]] && cpu_weight=''   # the not-weighed marker back to "absent" for the rest of this script
[[ $weight =~ ^[0-9]+$ ]] || weight=$unit
[[ $mem_need =~ ^[0-9]+$ && $mem_need -ge 1 ]] || mem_need=1
[[ $cpu_need =~ ^[0-9]+$ ]] || cpu_need=0
need=$mem_need
(( cpu_need > need )) && need=$cpu_need
(( need < 1 )) && need=1; (( need > slots )) && need=$slots
if [[ -n $cpu_weight ]]; then cpu_text="cpu ${cpu_weight} cores (${cpu_from})"; else cpu_text="cpu unmeasured (${cpu_from}: memory decides; record it with run-gate footprint <lane> --write)"; fi
lockdir=$CONTROLLER_HOME/remote-gate-locks
mkdir -p -- "$lockdir"
admit_deadline=${CONTROLLER_REMOTE_SLOT_WAIT_S:?CONTROLLER_REMOTE_SLOT_WAIT_S is not set: it comes from scripts/controller/.env.controller (seconds, 7200 in the shipped default)}
[[ $admit_deadline =~ ^[0-9]+$ ]] || die 'CONTROLLER_REMOTE_SLOT_WAIT_S must be a non-negative integer'
# The holder RECORD. Admission state exists only as flocks, so without a record "who holds this host" has no
# answer at all -- and the estate answered it from mtimes, which is wrong in both directions (header).
# Beside every slot this shell takes it writes <host>.slot<N>.holder, one KEY=value per line: the identity
# a reader can print. It is ADVISORY, never authoritative: the flock stays the source of truth, so the
# reader compares this pid's presence with the flock and reports STALE-RECORD rather than believing either
# alone. `controller_home` is carried because the lock directory is per-HOME (the open AGC-30 clause): two
# controller homes can over-admit the same host and see only their own locks, so a later reconciliation
# needs the writing home's identity, not just a pid.
write_holder_record() {
  # write_holder_record <slot>: written through a private temporary and renamed, so a reader never sees a
  # half-written record. A failure to write does not fail the run (the flock is what admits): the caller
  # warns, and occupancy then reports holder=unknown for that slot.
  local slot=$1 file tmp
  file=$lockdir/$host.slot$slot.holder
  tmp=$file.tmp.$$
  if printf 'pid=%s\nrun=%s\nweight=%s\nstarted_utc=%s\nhost=%s\nslot=%s\ncontroller_home=%s\n' \
       "$$" "$name" "$weight" "$acq_utc" "$host" "$slot" "$CONTROLLER_HOME" > "$tmp" 2>/dev/null \
     && mv -f -- "$tmp" "$file" 2>/dev/null; then
    return 0
  fi
  rm -f -- "$tmp" 2>/dev/null
  return 1
}

close_slots() {
  # The slot descriptors must not be inherited by children: a runner that outlived this process would keep
  # the slots held. The FLAG is what separates the two callers, and only these two exist:
  #   * a SUBSHELL calls it WITHOUT `--release` (the runner pipeline and the dry-run hold), and closes only
  #     its inherited copy of the descriptors;
  #   * the EXIT trap runs in the process that OWNS the slots and passes `--release`, which also removes the
  #     holder records.
  # A subshell that closed its copy has NOT released the lock -- the owner's open file description still
  # holds it -- so removing a record there would erase a held slot's identity for the rest of the run. That
  # is why the removal is behind the flag and never a side effect of closing descriptors.
  local fd slot
  for fd in "${lockfds[@]}"; do eval "exec $fd>&-"; done
  [[ ${1:-} == --release ]] || return 0
  for slot in "${held[@]}"; do rm -f -- "$lockdir/$host.slot$slot.holder" 2>/dev/null; done
  return 0
}
# The exit trap is installed in 2c, BEFORE admission, so both the claim and these slots are always released:
# every exit after that point runs `finish`, and a signal that kills this shell without running traps leaves
# the flock to the kernel but the record behind -- exactly the stale case the occupancy reader reports
# instead of believing it.

exec {mfd}>"$lockdir/$host.admit"
# THE TICKET IS NEVER HELD WHILE WAITING (CTL-62). It used to be taken once, before the whole
# acquire loop, and dropped only after it -- so a caller that needed a slot it could not get
# held the ticket across every `sleep 5` for up to `admit_deadline` (7200 s shipped). One heavy
# lane then blocked EVERY other caller from even choosing slots: anti-starvation became
# head-of-line blocking, the opposite of what the ticket exists for.
#
# It is taken for ONE SELECTION PASS and released before the sleep. The guarantee it exists for
# is unchanged where it is actually needed -- two callers cannot split a free set between them
# INSIDE a pass -- and the cost is the one the ticket names: a caller may be beaten to a slot by
# a batch of lighter ones. That is a wait, which the deadline already bounds and the progress
# line already reports; a caller blocked behind a ticket it cannot see is not.
#
# `flock -u` releases while the descriptor stays open, so a pass costs no open/close churn.
while (( ${#held[@]} < need )); do
  flock -w "$admit_deadline" "$mfd" || die "admission ticket not obtained within ${admit_deadline}s" 75
  # THIS is when the slots are about to be taken, so it is what a holder record's started_utc
  # names. Set once: a later pass that adds slots must not restamp the run as newer than it is.
  [[ -n $acq_utc ]] || acq_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  for i in $(seq 1 "$slots"); do
    (( ${#held[@]} >= need )) && break
    [[ " ${held[*]:-} " == *" $i " ]] && continue
    exec {sfd}>"$lockdir/$host.slot$i"
    if flock -n "$sfd"; then
      held+=("$i"); lockfds+=("$sfd")
      write_holder_record "$i" || echo "remote-gate.sh: WARNING: slot $i is held but its holder record could not be written; occupancy reports holder=unknown for it" >&2
    else
      exec {sfd}>&-
    fi
  done
  # RELEASED BEFORE THE SLEEP, ON EVERY PATH OUT OF THIS PASS. The `break` cases release it
  # too: leaving the descriptor open would keep the ticket past the loop and back to exactly
  # the defect this fixes.
  flock -u "$mfd"
  (( ${#held[@]} >= need )) && break
  (( waited % 300 == 0 )) && echo "remote-gate.sh: need $need of $slots $host slots (weight ${weight} MiB, $cpu_text), holding ${#held[@]}; waiting (${waited}s)" >&2
  (( waited >= admit_deadline )) && die "slots not free after ${waited}s" 75
  sleep 5; waited=$((waited + 5))
done
# The descriptor is still open on both exits (the ticket itself is already released); closing it
# keeps the old invariant that this shell holds no admit descriptor past admission.
exec {mfd}>&-
echo "remote-gate.sh: $host slots [${held[*]}] of $slots (weight ${weight} MiB, $cpu_text, unit ${unit} MiB/${unit_cpu} cores), commit $sha, $pdir:$lane" >&2

monitor_pid=''
stop_monitor() {
  # This is OUR OWN child (never a pattern, never a group): kill it and reap it so the final record is final.
  [[ -z ${monitor_pid:-} ]] && return 0
  kill "$monitor_pid" 2>/dev/null || true
  wait "$monitor_pid" 2>/dev/null || true
  monitor_pid=''
}
liveness_summary() {
  local file=$liveness_dir/$name.heartbeat key value worker=- phase=- state=- reads=- unchanged=-
  if [[ -f $file ]]; then
    while IFS='=' read -r key value; do
      case $key in
        worker) worker=$value ;; phase) phase=$value ;; state) state=$value ;;
        reads) reads=$value ;; unchanged) unchanged=$value ;;
      esac
    done < "$file"
  fi
  printf 'worker heartbeat %s (phase %s, %s), unchanged for %s of %s read(s)' "$worker" "$phase" "$state" "$unchanged" "$reads"
}
liveness_monitor() {
  local reads=0 unchanged=0 reply stamp last_stamp='' phase='unknown' worker=absent state=absent text
  local record=$liveness_dir/$name.heartbeat
  while (( reads < max_reads )); do
    if reply=$(remote_probe "cat \"\$HOME/rg/$name/heartbeat\" 2>/dev/null || true" 2>/dev/null); then
      if [[ -n $reply ]]; then
        stamp=$reply
        worker=present
        [[ $reply =~ phase=([A-Za-z0-9_.-]+) ]] && phase=${BASH_REMATCH[1]}
        if [[ -n $last_stamp && $stamp == "$last_stamp" ]]; then unchanged=$((unchanged + 1)); else unchanged=0; fi
        last_stamp=$stamp
      else
        worker=absent; unchanged=0
      fi
    else
      worker=unreachable; unchanged=0     # a failed read is not a reading of the worker
    fi
    if [[ $worker == unreachable ]]; then state=unreachable
    elif [[ $worker == absent ]]; then state=absent
    elif (( unchanged >= stall_reads )); then state=stalled
    else state=working
    fi
    reads=$((reads + 1))
    text=$(printf 'utc=%s\nrun=%s\nrun_dir=%s\nlane=%s\nhost=%s\nreads=%d\nunchanged=%d\nstall_reads=%d\nworker=%s\nphase=%s\nstate=%s' \
      "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$name" "$run_dir" "$pdir:$lane" "$host" \
      "$reads" "$unchanged" "$stall_reads" "$worker" "$phase" "$state")
    printf '%s\n' "$text" > "$liveness_dir/.$name.heartbeat.$BASHPID" \
      && mv -f -- "$liveness_dir/.$name.heartbeat.$BASHPID" "$record"
    if [[ -d $run_dir ]]; then
      printf '%s\n' "$text" > "$run_dir/.heartbeat.$BASHPID" 2>/dev/null \
        && mv -f -- "$run_dir/.heartbeat.$BASHPID" "$run_dir/heartbeat" 2>/dev/null
    fi
    if [[ $state == stalled ]] && (( unchanged % stall_reads == 0 )); then
      echo "remote-gate.sh: liveness: STALLED — the worker heartbeat has not advanced for $unchanged reads (phase $phase, run $name); the lane may be wedged. Record: $record" >&2
    fi
    (( reads < max_reads )) && sleep "$heartbeat_s"
  done
}

# The run-gate argv the host job will execute, stated ONCE here so the dry run can print it: the lane word, the
# comparison base, then run-gate's own end-of-options marker in front of the pass-through. remote-gate.py's
# JOB_TEMPLATE `args=` composes exactly this, and the two statements are pinned against each other by
# tests/test-remote-gate.sh (this line) and scripts/netcup/tests/test_remote_gate_repos.py (the argv the rendered job
# really hands run-gate).
# The base is shown as the commit the runner hands the job, not the ref the caller typed; a `main`/`origin/main` name
# means the FETCHED origin/main, so a dry run can be one fetch behind that.
dry_argv() {
  local -a argv=("$lane")
  local baseref=$base shown='' word
  [[ $baseref != main && $baseref != origin/main ]] || baseref=origin/main
  [[ -z $base ]] || argv+=(--base "$(git -C "$repo" rev-parse --verify --quiet "$baseref^{commit}" || printf '%s' "$base")")
  (( ! ${#extra[@]} )) || argv+=(-- "${extra[@]}")
  for word in "${argv[@]}"; do shown+=" <$word>"; done
  printf '%s' "${shown# }"
}
if [[ -n ${CONTROLLER_REMOTE_DRYRUN:-} ]]; then
  ( close_slots; exec sleep "${CONTROLLER_REMOTE_DRY_HOLD:?CONTROLLER_REMOTE_DRY_HOLD is not set: it comes from scripts/controller/.env.controller (seconds, 0 in the shipped default)}" )
  # A dry run exists to answer the ONE question a failed launch raises afterwards: what argv will actually reach the
  # lane? Before AGC-54 it printed the slots and the commit only, so a wrong pass-through stayed invisible until every
  # shard of a multi-shard run returned verdict=ERROR. Print the resolved pass-through array and the argv it produces.
  printf 'remote-gate.sh: EXTRA' >&2
  printf ' [%s]' ${extra[@]+"${extra[@]}"} >&2
  printf '\n' >&2
  printf 'remote-gate.sh: run-gate argv: %s\n' "$(dry_argv)" >&2
  echo "remote-gate.sh: dry run, nothing sent to the host" >&2
  exit 0
fi

# the slice OOM counter before the run (read-only, identity-guarded): INCONCLUSIVE-OOM instead of FAIL
oom_kill() {
  api_check >/dev/null 2>&1 || { echo -1; return; }
  remote_probe "awk '/^oom_kill /{print \$2}' /sys/fs/cgroup/dev.slice/dev-gates.slice/memory.events" 2>/dev/null || echo -1
}
oom0=$(oom_kill)

# 4. run
# `ts`, `safe`, `name`, `out`, `logs`, `run_dir` and the record refusal were decided in 2c, BEFORE admission:
# the duplicate claim is keyed on them, and AGC-56's holder record names this run. Nothing here recomputes them.

# The scratch worktree is created and removed per run. Keep it OUTSIDE every editor workspace folder (the default sits under
# $CONTROLLER_HOME, which an IDE may have open): extensions that scan folders adopt it as a repository or index it.
workroot=${CONTROLLER_REMOTE_GATE_WORKROOT:-$CONTROLLER_HOME/remote-gate-work}
mkdir -p -- "$workroot" "$CONTROLLER_HOME/tools"
# A relative workroot would resolve differently for `git -C "$repo"` and for the later `cd`: use one absolute physical path.
workroot=$(cd -- "$workroot" && pwd -P) || die "cannot enter the workroot $workroot" 3
wt=$workroot/rgw-$ts-$$
git -C "$repo" worktree add -q --detach "$wt" "$sha" || die 'worktree add failed' 3


rg=${CONTROLLER_REMOTE_GATE_PY:-}
if [[ -z $rg ]]; then
  # The runner is taken from the reference branch, never from the commit under test: a gate must not run its own runner.
  rg=$CONTROLLER_HOME/tools/remote-gate-main.py
  runner_ref=${CONTROLLER_REMOTE_GATE_PY_REF:?CONTROLLER_REMOTE_GATE_PY_REF is not set: it comes from scripts/controller/.env.controller (origin/main in the shipped default)}
  # Concurrent runs share this path: each writes its own temporary file in the same directory and renames it over the
  # snapshot (atomic), so one run can never publish or truncate the other's half-written copy.
  rg_tmp=$(mktemp "$rg.XXXXXX") || die "cannot create a temporary runner snapshot beside $rg" 3
  if git -C "$repo" show "$runner_ref:scripts/netcup/runner/remote-gate.py" > "$rg_tmp" 2>/dev/null; then
    mv -f -- "$rg_tmp" "$rg" || { rm -f -- "$rg_tmp"; die "cannot install the runner snapshot: $rg" 3; }
  else
    rm -f -- "$rg_tmp"
    die "cannot read scripts/netcup/runner/remote-gate.py from $runner_ref" 3
  fi
fi
[[ -f $rg ]] || die "remote-gate.py not found: $rg" 3

run_args=(--hosts-file "$hosts_file" --out-dir "$out" run "$host" . "$lane" --project-dir "$pdir")
run_args+=(--repo "${CONTROLLER_REMOTE_REPO_NAME:?CONTROLLER_REMOTE_REPO_NAME is not set: it comes from scripts/controller/.env.controller (vbpub in the shipped default)}")   # this IS the vbpub repo: the checkout directory name must not decide
[[ -z $base ]] || run_args+=(--base "$base")
run_args+=(${store_args[@]+"${store_args[@]}"})
run_args+=(--name "$name" --wait-psi "${CONTROLLER_REMOTE_WAIT_PSI:?CONTROLLER_REMOTE_WAIT_PSI is not set: it comes from scripts/controller/.env.controller (seconds, 120 in the shipped default)}")
# 4b. the liveness monitor (AGC-55 iii): its own subshell closes the inherited slot descriptors (the same invariant as
#     the runner), then it reads the host job's heartbeat and keeps the CALLER-readable record current while it runs.
( close_slots; liveness_monitor ) &
monitor_pid=$!
tmp=$(mktemp "$CONTROLLER_HOME/.rgw-XXXXXX.out")
( close_slots; cd "$wt" && "$py" "$rg" "${run_args[@]}" ${extra[@]+-- "${extra[@]}"} ) 2>&1 | ( close_slots; exec tee "$tmp" >&2 )
rc=${PIPESTATUS[0]}
stop_monitor
if [[ -d $run_dir && -f $liveness_dir/$name.heartbeat ]]; then
  cp -f -- "$liveness_dir/$name.heartbeat" "$run_dir/.heartbeat.copy.$$" 2>/dev/null \
    && mv -f -- "$run_dir/.heartbeat.copy.$$" "$run_dir/heartbeat" 2>/dev/null
fi

# 5. read only a public record this invocation created. The unique name is the ownership
# proof: the pre-launch refusal rejects an existing record, and the runner repeats that
# check when it creates the run directory. Concurrent wrappers cannot share the PID in
# the name, so there is no same-name writer to race.
run_created=0
[[ ! -f $run_dir/meta.json ]] || run_created=1
checked=0
if (( run_created )); then
  checked=$(grep -Ec "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z checkout [^[:space:]]+ at ${sha}\$" \
    "$run_dir/job.log" 2>/dev/null || true)
fi
oom1=$(oom_kill)
oomd=-1; [[ $oom0 =~ ^[0-9]+$ && $oom1 =~ ^[0-9]+$ ]] && oomd=$(( oom1 - oom0 ))
# run-gate's own verdict line for THIS lane: exact lane, or a real shard name
# (`<lane>.shard<K>of<N>`). The whole verdict line must start at column one;
# quoted test output and similarly named lanes never count.
rg_line=''
if (( run_created )); then
  rg_line=$(awk -v lane="$lane" '
    BEGIN { tag = "run-gate: lane \047" }
    {
      tag_at = index($0, tag)
      if (tag_at == 0) next
      rest = substr($0, tag_at + length(tag))
      quote = index(rest, "\047")
      if (quote == 0) next
      candidate = substr(rest, 1, quote - 1)
      accepted = candidate == lane
      shard_prefix = lane ".shard"
      if (!accepted && index(candidate, shard_prefix) == 1) {
        shard = substr(candidate, length(shard_prefix) + 1)
        accepted = shard ~ /^[0-9]+of[0-9]+$/
      }
      prefix = tag candidate "\047 verdict "
      if (accepted && index($0, prefix) == 1) line = $0
    }
    END { if (line != "") print line }
  ' "$run_dir/lane.log" 2>/dev/null)
fi
rg_verdict=''
if [[ -n $rg_line ]]; then rg_verdict=${rg_line#* verdict }; rg_verdict=${rg_verdict%%[;[:space:]]*}; fi
result_exit_code=''
if (( run_created )) && [[ -f $run_dir/result.json ]]; then
  result_exit_code=$(python3 - "$run_dir/result.json" 2>/dev/null <<'PY' || true
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        value = json.load(f).get("exit_code")
    if type(value) is int:
        print(value)
except (OSError, ValueError, AttributeError):
    pass
PY
  )
fi
# The structured record plus this commit's lane declaration classify an unknown-lane refusal even
# when lane.log is absent or its diagnostic wording cannot be parsed. Indeterminate evidence is
# not promoted to a refusal; the ordinary fail-closed classifier still rejects the created run.
unknown_lane_refusal=0
if (( run_created )) && [[ $result_exit_code == 2 && -f $run_dir/result.json ]]; then
  unknown_lane_refusal=$("$py" - "$run_dir/result.json" "$wt/$pdir/run-gate.toml" "$wt" "$pdir" "$lane" 2>/dev/null <<'PY' || true
import json, pathlib, sys, tomllib
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        result = json.load(f)
    with open(sys.argv[2], "rb") as f:
        project = tomllib.load(f)
    repo_root = pathlib.Path(sys.argv[3]).resolve()
    project_dir = (repo_root / sys.argv[4]).resolve()
    lane = sys.argv[5]
    central = {}
    for parent in project_dir.parents:  # nearest strict ancestor, never above this checkout
        try:
            parent.relative_to(repo_root)
        except ValueError:
            break
        candidate = parent / "run-gate.root.toml"
        if candidate.is_file():
            with candidate.open("rb") as f:
                central = tomllib.load(f)
            break
        if parent == repo_root:
            break
    lanes = dict(central.get("lanes") or {})
    lanes.update(project.get("lanes") or {})
    if (result.get("lane") == lane and result.get("verdict") == "ERROR"
            and result.get("exit_code") == 2 and lane not in lanes):
        print("1")
except (OSError, ValueError, TypeError, AttributeError):
    pass
PY
  )
  [[ $unknown_lane_refusal == 1 ]] || unknown_lane_refusal=0
fi
vline=$rg_line
rg_is_shard=0
# A shard is marked only when its pinned run-gate verdict is PASS; the output below then says SHARD PASS.
case $rg_line in
  "run-gate: lane '$lane.shard"*) [[ $rg_verdict != PASS ]] || rg_is_shard=1 ;;
esac
pass_unbound=0
if (( run_created )) && [[ $rg_verdict == PASS && ${checked:-0} -lt 1 ]]; then
  pass_unbound=1
  rg_verdict=''
  vline=''
fi

n=0
if (( run_created && !pass_unbound )) && [[ -d $run_dir/artifacts ]]; then
  while IFS= read -r -d '' f; do
    candidate=$((n + 1))
    artifact_tmp=$(mktemp "$logs/.${name}.verdict.XXXXXX") || break
    if cp -- "$f" "$artifact_tmp" && ln -- "$artifact_tmp" "$logs/$name.verdict-$candidate.json" 2>/dev/null; then
      n=$candidate
    fi
    rm -f -- "$artifact_tmp"
  done < <(find "$run_dir/artifacts" -type f -name 'verdict*.json' -print0 2>/dev/null)
fi

final_tmp=$(mktemp "$logs/.${name}.log.XXXXXX") || die "cannot create a private log under $logs" 3
{
  echo "remote-gate.sh: host=$host run=$name lane=$pdir:$lane requested=$ref"
  if (( run_created )); then
    if [[ -f $run_dir/job.log ]]; then echo '--- job.log (host side) ---'; cat "$run_dir/job.log"; fi
    if [[ -f $run_dir/lane.log ]]; then echo '--- lane.log ---'; cat "$run_dir/lane.log"; fi
  fi
  echo '--- remote-gate output ---'; cat "$tmp"
  if (( run_created )); then
    if [[ ${checked:-0} -ge 1 ]]; then
      echo "remote-gate: bound run-gate.commit=$sha (host checkout verified at this commit) run=$name"
    fi
  else echo 'remote-gate: run record: NOT CREATED; no existing record was read or copied'; fi
  echo "remote-gate: admission weight=${weight}MiB slots=${#held[@]}/$slots slice_oom_kill_delta=$oomd"
  echo "remote-gate: liveness $(liveness_summary) record=$liveness_dir/$name.heartbeat"
} > "$final_tmp"
rm -f -- "$tmp"
log_written=0
if ln -- "$final_tmp" "$final" 2>/dev/null; then log_written=1; fi
rm -f -- "$final_tmp"

echo '----'
if (( run_created )); then
  echo "run record: CREATED ($run_dir)"
else
  echo 'run record: NOT CREATED (no existing record was read or copied)'
fi
if (( log_written )); then echo "log:      $final"; else echo "log:      NOT WRITTEN (could not publish without replacement: $final)"; fi
if (( run_created )); then
  if (( pass_unbound )); then
    echo 'verdicts: 0 JSON file(s) copied'
  else
    echo "verdicts: $n JSON file(s) copied to $logs/$name.verdict-*.json"
  fi
  echo "commit:   run-gate.commit=$sha  (checkout verified on host: ${checked:-0} line(s))"
  if (( pass_unbound )); then
    echo "verdict:  PASS NOT READ (its job log does not bind checkout to run-gate.commit=$sha)"
  elif (( rg_is_shard )); then
    echo "verdict:  SHARD PASS (not a full-run PASS; $vline)"
  else
    echo "verdict:  ${vline:-NO VERDICT LINE (see the log and $run_dir/result.json)}"
  fi
else
  echo 'verdicts: 0 JSON file(s) copied'
  echo 'verdict:  NO RUN RECORD CREATED'
fi
echo "admission: weight=${weight}MiB $cpu_text slots=${#held[@]}/$slots slice_oom_kill_delta=$oomd"
echo "liveness:  $(liveness_summary)"
echo "liveness record: $liveness_dir/$name.heartbeat (while it ran, the same record was written into the run record as heartbeat)"
# A10/CTL-62: OOM attribution is LANE-LOCAL, not the shared gate slice. run-gate snapshots
# ITS OWN cgroup before and after the lane (run_gate.py:1516-1547) and, on any resource event
# during execution, prints an anchored `verdict ERROR; reason ... cgroup resource event during
# execution (memory.events oom_kill +N ...)`. That is the only lane-local OOM signal in the
# estate: neither run-gate nor the runner classifies a container's OOMKilled state, and a
# stream that simply ends with no verdict could be a timeout, a cancel or a crash, so it is
# never read as an OOM. The shared `oomd` slice delta is a WARNING: any OTHER lane in
# dev-gates.slice can bump it, so it must not turn this lane's real FAIL into
# INCONCLUSIVE-OOM. A budget verdict stays run-gate's own kill and keeps its code.
lane_oom=0
if (( run_created )) && [[ $rg_verdict == ERROR ]] && grep -q 'cgroup resource event during execution' <<< "$rg_line" \
   && grep -q 'memory.events oom_kill +' <<< "$rg_line"; then
  lane_oom=1
fi
# `lane_oom` can only be 1 when `rg_verdict == ERROR` (set above), so a budget verdict
# can never reach this branch; the old `!= BUDGET_EXCEEDED` guard here was dead code.
if (( run_created && rc != 0 )) && (( lane_oom )); then
  echo 'verdict:  INCONCLUSIVE-OOM (this lane'"'"'s own cgroup recorded an oom_kill during the run; NOT a lane FAIL, retry with fewer neighbours)'
  (( log_written )) && echo 'remote-gate: INCONCLUSIVE-OOM' >> "$final"
  exit 76
fi
if (( run_created && rc != 0 )) && (( oomd > 0 )); then
  echo 'admission: WARNING slice_oom_kill_delta>0 during a failing lane, but no lane-local OOM evidence; the slice is shared, so this is not attributed to this lane'
fi
if (( pass_unbound )); then exit 3; fi
if (( rc == 0 && !run_created )); then exit 3; fi
# A shard reaches this classifier with rg_verdict=PASS only when its pinned line says PASS.
# Success requires both that verdict and the checked host checkout; every other created record fails closed.
gate_passed=0
if (( run_created && checked >= 1 )) && [[ $rg_verdict == PASS ]]; then gate_passed=1; fi
if (( run_created && unknown_lane_refusal )); then
  known_lanes_line=$(awk -v lane="$lane" '
    index($0, "run-gate: unknown lane \047" lane "\047") == 1 && index($0, "known lanes:") { print; exit }
  ' "$run_dir/lane.log" 2>/dev/null)
  if [[ -n $known_lanes_line ]]; then
    echo "remote-gate.sh: run-gate refused lane '$lane' (ERROR; result.json exit_code 2); run record: $run_dir; choose one of the known lanes shown below"
    printf '%s\n' "$known_lanes_line"
  else
    echo "remote-gate.sh: run-gate refused lane '$lane' (ERROR; result.json exit_code 2); known lanes were not captured; inspect run record: $run_dir"
  fi
  exit 2
fi
if (( gate_passed )); then
  if (( rc == 0 )); then exit 0; fi
  echo "remote-gate.sh: lane '$lane' has a pinned PASS but the runner exited $rc; run record: $run_dir (result: $run_dir/result.json)"
  exit "$rc"
fi
failure_rc=$rc
(( failure_rc != 0 )) || failure_rc=1
if (( run_created )); then
  echo "remote-gate.sh: lane '$lane' has non-PASS verdict ${rg_verdict:-NO VERDICT LINE}; run record: $run_dir (result: $run_dir/result.json)"
  [[ -z $rg_line ]] || printf 'remote-gate.sh: pinned verdict line: %s\n' "$rg_line"
else
  echo "remote-gate.sh: runner exited $rc without creating a run record"
fi
exit "$failure_rc"
