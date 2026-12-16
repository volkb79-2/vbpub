#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Run ONE registered run-gate lane on a remote gate worker through the host table.
#
# usage: remote-gate.sh <host-alias> <project-dir-relative-to-repo> <lane> <commit-or-branch> [--base <ref>]
#                       [--collect-store <rel>]... [--seed-store <local dir>=<rel>]... [--store-max-mib <n>] [-- extra run-gate args...]
#        remote-gate.sh status --occupancy [host-alias]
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
# In order:
#   1. Resolve <commit-or-branch> to a full commit in the controller repo (a branch may be given as `x` or `origin/x`).
#   2. Provider identity check -- OPT-IN (CONTROLLER_HOST_API_CHECK_REQUIRED, on/off, default off).
#      Normal operation relies on the explicit ssh address + pinned known-hosts + the on-host
#      `guard`, so a provider control-panel outage cannot block a gate (operator decision
#      2026-12-10). The same switch governs `hx.sh` and the host queue.
#   3. Admission: lane weight (declared resources.memory at that commit / measured peak table / one slot) -> k of N flock
#      slots. Slots are flock files, so the kernel frees them when this process dies; a ticket lock serialises acquisition so
#      a heavy lane cannot be starved and two callers cannot split the free slots between them.
#   4. Throwaway detached worktree of that commit, then scripts/netcup/runner/remote-gate.py `run`: it bundles the commit,
#      uploads and checks it out on the host, runs run-gate there, streams the log back and collects the artifacts.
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

[[ $# -ge 4 ]] || die 'usage: remote-gate.sh <host-alias> <project-dir> <lane> <commit-or-branch> [--base <ref>] [--collect-store <rel>]... [--seed-store <dir>=<rel>]... [--store-max-mib <n>] [-- extra run-gate args...]'
host=$1 pdir=$2 lane=$3 ref=$4; shift 4
base=''
store_args=()   # --collect-store REL / --store-max-mib N, forwarded to remote-gate.py as separate argv words (RG-298)
store_max=''
while [[ ${1:-} == --base || ${1:-} == --collect-store || ${1:-} == --store-max-mib || ${1:-} == --seed-store ]]; do
  opt=$1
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
if [[ ${1:-} == -- ]]; then shift; extra=("$@"); elif [[ $# -gt 0 ]]; then die "unexpected argument '$1' (extra run-gate arguments go after --)"; fi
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
sha=$(git -C "$repo" rev-parse --verify --quiet "$ref^{commit}" || git -C "$repo" rev-parse --verify --quiet "origin/$ref^{commit}") \
  || die "cannot resolve '$ref' to a commit in $repo (fetch it first)"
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

# 3. admission: weight (MiB) -> k of N flock slots
slots=${CONTROLLER_REMOTE_SLOTS:?CONTROLLER_REMOTE_SLOTS is not set: it comes from scripts/controller/.env.controller (1..8, 4 in the shipped default)}      # total slots; unit = budget / slots. Keep one value for every caller.
[[ $slots =~ ^[1-8]$ ]] || die 'CONTROLLER_REMOTE_SLOTS must be 1..8'
budget_mb=${CONTROLLER_REMOTE_BUDGET_MB:?CONTROLLER_REMOTE_BUDGET_MB is not set: it comes from scripts/controller/.env.controller (MiB, 5120 in the shipped default)}   # the host gate slice's MemoryHigh (host-owned limit)
[[ $budget_mb =~ ^[0-9]+$ && $budget_mb -ge $slots ]] || die 'CONTROLLER_REMOTE_BUDGET_MB must be a positive integer MiB, at least one per slot'
unit=$(( budget_mb / slots ))
weights_file=${CONTROLLER_REMOTE_WEIGHTS_FILE:-$CONTROLLER_HOME/remote-gate-weights.tsv}
weight=$("$py" - "$repo" "$sha" "$pdir" "$lane" "$weights_file" "${CONTROLLER_REMOTE_WEIGHT_MB:-}" "$unit" <<'PYEOF'
import math, subprocess, sys, tomllib, re
repo, sha, pdir, lane, wf, forced, unit = sys.argv[1:8]
unit = int(unit)
if forced:
    print(int(forced)); sys.exit()
def mb(v):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kmgKMG])i?[bB]?", str(v).strip())
    if not m: return None
    return float(m.group(1)) * {"k": 1/1024, "m": 1, "g": 1024}[m.group(2).lower()]
declared = None
r = subprocess.run(["git", "-C", repo, "show", f"{sha}:{pdir.rstrip('/')}/run-gate.toml"], capture_output=True, text=True)
if r.returncode == 0:
    try:
        d = tomllib.loads(r.stdout)
        declared = mb(((d.get("lanes") or {}).get(lane) or {}).get("resources", {}).get("memory", ""))
    except Exception:
        pass
measured = None
try:
    for line in open(wf):
        if line.startswith("#") or not line.strip(): continue
        k, v = line.split("\t")[:2]
        if k == f"{pdir.rstrip('/')}:{lane}": measured = float(v) * 1.15   # measured peak + 15% headroom
except FileNotFoundError:
    pass    # no table yet is the documented fallback (declared memory, else the lane class default)
except OSError as error:
    print(f"remote-gate.sh: WARNING: weights file {wf} exists but cannot be read ({error.strerror}); falling back to the declared or class weight", file=sys.stderr)
cands = [x for x in (declared, measured) if x]
if cands:
    w = min(cands)
elif re.search(r"(^|[-_])(r2|mutation|self-qualification[-a-z]*|campaign)($|[-_])", lane):
    w = 2 * unit    # unknown R2-class lane: two slots until it is measured
else:
    w = unit        # unknown ordinary lane: one slot, record its peak afterwards
print(math.ceil(round(w, 6)))   # float noise (800 * 1.15 = 919.9999999999999) must not lose a MiB
PYEOF
)
[[ $weight =~ ^[0-9]+$ ]] || weight=$unit
need=$(( (weight + unit - 1) / unit )); (( need < 1 )) && need=1; (( need > slots )) && need=$slots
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
# Every exit AFTER admission releases the slots and their records; a signal that kills this shell without
# running traps leaves the flock to the kernel but the record behind, which is exactly the stale case the
# reader reports instead of believing it. The two arrays are defined BEFORE the trap so the trap can never
# run `close_slots` with an unset variable (the ticket wait below can still `die`).
held=(); lockfds=(); waited=0
trap 'close_slots --release' EXIT

exec {mfd}>"$lockdir/$host.admit"
flock -w "$admit_deadline" "$mfd" || die "admission ticket not obtained within ${admit_deadline}s" 75
# THIS is when the slots are about to be taken, so it is what a holder record's started_utc names.
acq_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
while (( ${#held[@]} < need )); do
  for i in $(seq 1 "$slots"); do
    (( ${#held[@]} >= need )) && break
    [[ " ${held[*]:-} " == *" $i "* ]] && continue
    exec {sfd}>"$lockdir/$host.slot$i"
    if flock -n "$sfd"; then
      held+=("$i"); lockfds+=("$sfd")
      write_holder_record "$i" || echo "remote-gate.sh: WARNING: slot $i is held but its holder record could not be written; occupancy reports holder=unknown for it" >&2
    else
      exec {sfd}>&-
    fi
  done
  (( ${#held[@]} >= need )) && break
  (( waited % 300 == 0 )) && echo "remote-gate.sh: need $need of $slots $host slots (weight ${weight} MiB), holding ${#held[@]}; waiting (${waited}s)" >&2
  (( waited >= admit_deadline )) && die "slots not free after ${waited}s" 75
  sleep 5; waited=$((waited + 5))
done
exec {mfd}>&-
echo "remote-gate.sh: $host slots [${held[*]}] of $slots (weight ${weight} MiB, unit ${unit}), commit $sha, $pdir:$lane" >&2
if [[ -n ${CONTROLLER_REMOTE_DRYRUN:-} ]]; then
  ( close_slots; exec sleep "${CONTROLLER_REMOTE_DRY_HOLD:?CONTROLLER_REMOTE_DRY_HOLD is not set: it comes from scripts/controller/.env.controller (seconds, 0 in the shipped default)}" )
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
out=${CONTROLLER_REMOTE_OUT:-$CONTROLLER_HOME/remote-gates}
logs=$CONTROLLER_LOGS_DIR
# `ts`, `safe` and `name` were built before admission: the holder record names this run.
run_dir=$out/$name
final=$logs/$name.log
has_run_records() {
  [[ -e $run_dir || -L $run_dir || -e $final || -L $final ]] && return 0
  compgen -G "$logs/$name.verdict-*.json" >/dev/null
}
has_run_records && die "run name '$name' already has records; run record: NOT CREATED"
# The scratch worktree is created and removed per run. Keep it OUTSIDE every editor workspace folder (the default sits under
# $CONTROLLER_HOME, which an IDE may have open): extensions that scan folders adopt it as a repository or index it.
workroot=${CONTROLLER_REMOTE_GATE_WORKROOT:-$CONTROLLER_HOME/remote-gate-work}
mkdir -p -- "$workroot" "$CONTROLLER_HOME/tools" "$out"
out=$(cd -- "$out" && pwd -P) || die "cannot enter the run output directory $out" 3
run_dir=$out/$name
# A relative workroot would resolve differently for `git -C "$repo"` and for the later `cd`: use one absolute physical path.
workroot=$(cd -- "$workroot" && pwd -P) || die "cannot enter the workroot $workroot" 3
wt=$workroot/rgw-$ts-$$
git -C "$repo" worktree add -q --detach "$wt" "$sha" || die 'worktree add failed' 3
# shellcheck disable=SC2329 # installed as the EXIT trap below
cleanup() { git -C "$repo" worktree remove --force "$wt" >/dev/null 2>&1 || echo "remote-gate.sh: could not remove $wt" >&2; }
# The worktree cleanup joins the slot release: both are this invocation's own resources.
trap 'close_slots --release; cleanup' EXIT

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
tmp=$(mktemp "$CONTROLLER_HOME/.rgw-XXXXXX.out")
( close_slots; cd "$wt" && "$py" "$rg" "${run_args[@]}" ${extra[@]+-- "${extra[@]}"} ) 2>&1 | ( close_slots; exec tee "$tmp" >&2 )
rc=${PIPESTATUS[0]}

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
echo "admission: weight=${weight}MiB slots=${#held[@]}/$slots slice_oom_kill_delta=$oomd"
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
