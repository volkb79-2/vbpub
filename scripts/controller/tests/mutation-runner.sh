#!/usr/bin/env bash
# Bounded worker pool for scripts/controller mutation checks.
#
# The lane has three CPUs and a 4 GiB memory cap. Each worker also has its own
# address-space and wall-clock bounds before its test command is started.

MUTATION_RUNNER_MAX_JOBS=3
MUTATION_RUNNER_CHECK_TIMEOUT_SECONDS=600
MUTATION_RUNNER_MEMORY_LIMIT_KB=1048576
# Explicit per-check ceiling: 2 TiB of virtual address space, never RSS.
# It is reserved for checks that declare it; ordinary checks keep the 1 GiB cap.
MUTATION_RUNNER_MAX_ADDRESS_SPACE_LIMIT_KB=2147483648

mutation_runner_width_is_valid() {
  [[ ${MUTATION_RUNNER_JOBS:-} =~ ^[0-9]+$ ]] \
    && (( MUTATION_RUNNER_JOBS >= 1 && MUTATION_RUNNER_JOBS <= MUTATION_RUNNER_MAX_JOBS ))
}

mutation_runner_configure_width() {
  local value detected

  if [[ ${CONTROLLER_MUTATION_JOBS+x} ]]; then
    value=$CONTROLLER_MUTATION_JOBS
    if [[ ! $value =~ ^[0-9]+$ ]]; then
      return 1
    fi
    while [[ ${#value} -gt 1 && ${value:0:1} == 0 ]]; do value=${value#0}; done
    [[ $value != 0 ]] || return 1
    # A normalized multi-digit positive value is above this runner's cap.
    [[ ${#value} == 1 ]] || return 1
    (( value <= MUTATION_RUNNER_MAX_JOBS )) || return 1
    MUTATION_RUNNER_JOBS=$value
    return 0
  fi

  detected=$(nproc 2>/dev/null) || return 1
  [[ $detected =~ ^[0-9]+$ ]] || return 1
  while [[ ${#detected} -gt 1 && ${detected:0:1} == 0 ]]; do detected=${detected#0}; done
  [[ $detected != 0 ]] || return 1
  if [[ ${#detected} -gt 1 ]] || (( detected > MUTATION_RUNNER_MAX_JOBS )); then
    MUTATION_RUNNER_JOBS=$MUTATION_RUNNER_MAX_JOBS
  else
    MUTATION_RUNNER_JOBS=$detected
  fi
}

mutation_runner_init() {
  local root=${1-}
  if [[ -z $root ]]; then
    printf 'ERROR: mutation runner needs a result root\n' >&2
    return 2
  fi
  MUTATION_RUNNER_JOBS=0
  if ! mutation_runner_configure_width; then
    if [[ ${CONTROLLER_MUTATION_JOBS+x} ]]; then
      printf 'ERROR: CONTROLLER_MUTATION_JOBS must be a positive integer from 1 to %s\n' \
        "$MUTATION_RUNNER_MAX_JOBS" >&2
    else
      printf 'ERROR: nproc did not return a positive CPU count; set CONTROLLER_MUTATION_JOBS to 1..%s\n' \
        "$MUTATION_RUNNER_MAX_JOBS" >&2
    fi
    return 2
  fi
  if ! mutation_runner_width_is_valid; then
    printf 'ERROR: effective mutation worker width must be from 1 to %s\n' \
      "$MUTATION_RUNNER_MAX_JOBS" >&2
    return 2
  fi
  if ! command -v timeout >/dev/null 2>&1; then
    printf 'ERROR: mutation checks require GNU timeout for the per-check wall limit\n' >&2
    return 2
  fi
  if (( BASH_VERSINFO[0] < 5 || ( BASH_VERSINFO[0] == 5 && BASH_VERSINFO[1] < 1 ) )); then
    printf 'ERROR: mutation scheduling requires Bash 5.1 or newer for wait -n -p\n' >&2
    return 2
  fi

  MUTATION_RUNNER_ROOT=$root
  MUTATION_RUNNER_RESULTS=$root/mutation-results
  MUTATION_RUNNER_REGISTERED=$root/mutation-registered
  MUTATION_RUNNER_STARTED=$root/mutation-started
  MUTATION_RUNNER_PENDING_DIR=$root/mutation-pending
  MUTATION_RUNNER_SKIPPED_DIR=$root/mutation-skipped
  MUTATION_RUNNER_STOP=$root/mutation-survivor-seen
  if ! mkdir -p -- "$MUTATION_RUNNER_RESULTS" "$MUTATION_RUNNER_REGISTERED" \
    "$MUTATION_RUNNER_STARTED" "$MUTATION_RUNNER_PENDING_DIR" "$MUTATION_RUNNER_SKIPPED_DIR"; then
    printf 'ERROR: cannot create mutation runner state under %s\n' "$root" >&2
    return 1
  fi
  if [[ ${MUTATION_RUNNER_LOCK_FD+x} ]]; then
    exec {MUTATION_RUNNER_LOCK_FD}>&-
    unset MUTATION_RUNNER_LOCK_FD
  fi
  MUTATION_RUNNER_LOCK_FILE=$root/mutation-runner.lock
  if ! : > "$MUTATION_RUNNER_LOCK_FILE" || ! exec {MUTATION_RUNNER_LOCK_FD}>"$MUTATION_RUNNER_LOCK_FILE"; then
    printf 'ERROR: cannot create mutation runner admission lock under %s\n' "$root" >&2
    return 1
  fi

  MUTATION_RUNNER_PIDS=()
  MUTATION_RUNNER_PID_LABELS=()
  MUTATION_RUNNER_PID_GROUPS=()
  MUTATION_RUNNER_PENDING_LABELS=()
  MUTATION_RUNNER_PENDING_GROUPS=()
  MUTATION_RUNNER_PENDING_MEMORY_LIMITS=()
  MUTATION_RUNNER_PENDING_KILL_POLICIES=()
  MUTATION_RUNNER_FAILURE_LABELS=()
  MUTATION_RUNNER_FAILURE_REASONS=()
  MUTATION_RUNNER_REGISTERED_COUNT=0
  MUTATION_RUNNER_STARTED_COUNT=0
  MUTATION_RUNNER_REPORTED_COUNT=0
  MUTATION_RUNNER_KILLED_COUNT=0
  MUTATION_RUNNER_REAPED_COUNT=0
  MUTATION_RUNNER_FAILURE_COUNT=0
  MUTATION_RUNNER_SKIPPED_COUNT=0
  MUTATION_RUNNER_SURVIVOR_OBSERVED=0
  MUTATION_RUNNER_STARTED_SECONDS=$SECONDS
}

mutation_runner_normalize_address_space_limit() {
  local value=${1-} minimum_exclusive=${2-0} maximum=$MUTATION_RUNNER_MAX_ADDRESS_SPACE_LIMIT_KB
  [[ $value =~ ^[0-9]+$ && $minimum_exclusive =~ ^[0-9]+$ ]] || return 1
  while [[ ${#value} -gt 1 && ${value:0:1} == 0 ]]; do value=${value#0}; done
  while [[ ${#minimum_exclusive} -gt 1 && ${minimum_exclusive:0:1} == 0 ]]; do
    minimum_exclusive=${minimum_exclusive#0}
  done
  (( ${#value} <= ${#maximum} && ${#minimum_exclusive} <= ${#maximum} )) || return 1
  local numeric_value=$((10#$value)) numeric_minimum=$((10#$minimum_exclusive))
  (( numeric_value > numeric_minimum && numeric_value <= maximum )) || return 1
  MUTATION_RUNNER_NORMALIZED_ADDRESS_SPACE_LIMIT_KB=$numeric_value
}

mutation_runner_fail() {
  local label=${1-<runner>} reason=${2-unknown failure}
  MUTATION_RUNNER_FAILURE_LABELS+=("$label")
  MUTATION_RUNNER_FAILURE_REASONS+=("$reason")
  MUTATION_RUNNER_FAILURE_COUNT=$((MUTATION_RUNNER_FAILURE_COUNT + 1))
}

mutation_runner_observe_survivor() {
  if [[ -e $MUTATION_RUNNER_STOP ]]; then
    MUTATION_RUNNER_SURVIVOR_OBSERVED=1
  fi
}

mutation_runner_group_for_command() {
  local argument basename
  MUTATION_RUNNER_COMMAND_GROUP=
  for argument in "$@"; do
    basename=${argument##*/}
    case $basename in
      # Short wall-clock checks are isolated from all other pool work.
      test-ctl-status.sh|test-ctx-hooks.sh|test-pi-review.sh|test_remote_gate_cache.sh)
        MUTATION_RUNNER_COMMAND_GROUP=exclusive:$basename
        return 0
        ;;
      # Longer event polls are serialized by suite; each still has the worker
      # pool available for checks from independent test files.
      test-wrappers.sh|test-pi-impl.sh|test-remote-gate.sh|test_dev.py)
        MUTATION_RUNNER_COMMAND_GROUP=$basename
        return 0
        ;;
    esac
  done
  return 0
}

mutation_runner_group_active() {
  local wanted=$1 index
  for (( index = 0; index < ${#MUTATION_RUNNER_PID_GROUPS[@]}; index++ )); do
    [[ ${MUTATION_RUNNER_PID_GROUPS[index]} == "$wanted" ]] && return 0
  done
  return 1
}

mutation_runner_exclusive_active() {
  local index
  for (( index = 0; index < ${#MUTATION_RUNNER_PID_GROUPS[@]}; index++ )); do
    [[ ${MUTATION_RUNNER_PID_GROUPS[index]} == exclusive:* ]] && return 0
  done
  return 1
}

mutation_runner_unlock_parent() {
  flock -u "$MUTATION_RUNNER_LOCK_FD"
}

mutation_runner_command_available() {
  local command_name=${1-} lookup_path=${PATH-} path_overridden=0
  [[ -n $command_name ]] || return 1

  if [[ ${command_name##*/} == env ]]; then
    shift
    while (( $# > 0 )); do
      case $1 in
        --)
          shift
          break
          ;;
        -i|-0|--ignore-environment|--null)
          shift
          ;;
        -u|--unset|-C|--chdir|--argv0)
          (( $# >= 2 )) || return 1
          shift 2
          ;;
        --unset=*|--chdir=*|--argv0=*)
          shift
          ;;
        *=*)
          if [[ $1 == PATH=* ]]; then
            lookup_path=${1#PATH=}
            path_overridden=1
          fi
          shift
          ;;
        -*)
          return 1
          ;;
        *)
          break
          ;;
      esac
    done
    command_name=${1-}
  fi

  [[ -n $command_name ]] || return 1
  if (( path_overridden )); then
    PATH=$lookup_path command -v "$command_name" >/dev/null 2>&1
  else
    command -v "$command_name" >/dev/null 2>&1
  fi
}

# A pi source mutant is judged through an override variable. A test that cannot
# read the overriding file says so and exits nonzero: a broken check, never a
# killed mutant. Only commands that set such a variable are read for the line.
mutation_runner_override_unreadable() {
  local log=$1 argument
  shift
  for argument in "$@"; do
    case $argument in
      PI_PIDNS_WORKER_SCRIPT=*|PI_PIDNS_WRAPPER_SCRIPT=*|PI_IMPL_SCRIPT=*)
        grep -q '^ERROR: unreadable override ' "$log"
        return
        ;;
    esac
  done
  return 1
}

mutation_runner_has_test_assertion_failure() {
  local log=$1
  grep -Eq '^not ok [0-9]+ - ' "$log" && grep -Fq 'ERR_ASSERTION' "$log"
}

mutation_runner_worker() {
  local label=$1 log=$2 memory_limit_kb=$3 kill_policy=$4
  local status outcome result_tmp stop_rc=0 log_fd
  shift 4

  # The test command must not inherit the runner's admission descriptor.
  exec {MUTATION_RUNNER_LOCK_FD}>&-
  if ! exec {log_fd}>"$log"; then
    printf 'WORKER ERROR: could not open log for %s\n' "$label" >&2
    return 69
  fi
  if ! ulimit -v "$memory_limit_kb"; then
    printf 'WORKER ERROR: could not apply the %s KiB per-check address-space limit for %s\n' \
      "$memory_limit_kb" "$label" >&"$log_fd"
    exec {log_fd}>&-
    return 73
  fi

  # Resolve command startup separately: an executed command's nonzero status,
  # including 126 or 127, keeps the original KILLED meaning.
  if ! mutation_runner_command_available "$@"; then
    status=127
    outcome=SPAWN_ERROR
    printf 'WORKER ERROR: test command could not be started: %s\n' "$1" >&"$log_fd"
  elif timeout --verbose --signal=TERM --kill-after=2s \
    "$MUTATION_RUNNER_CHECK_TIMEOUT_SECONDS" "$@" >&"$log_fd" 2>&1; then
    status=0
    outcome=SURVIVED
    local worker_lock_fd
    if exec {worker_lock_fd}>"$MUTATION_RUNNER_LOCK_FILE"; then
      if flock -x "$worker_lock_fd"; then
        : > "$MUTATION_RUNNER_STOP" || stop_rc=$?
        flock -u "$worker_lock_fd" || stop_rc=$?
      else
        stop_rc=$?
      fi
      exec {worker_lock_fd}>&-
    else
      stop_rc=$?
    fi
  else
    status=$?
    if (( status == 124 )) \
      || { (( status >= 128 )) && grep -Fq 'timeout: sending signal' "$log"; }; then
      outcome=TIMEOUT
    elif (( status == 125 )); then
      outcome=RUNNER_ERROR
    elif (( status >= 128 )) \
      || grep -Eiq 'out of memory|cannot allocate|failed to allocate|allocation failed|xmalloc:|memoryerror' "$log"; then
      outcome=RESOURCE_LIMIT
    elif mutation_runner_override_unreadable "$log" "$@"; then
      outcome=OVERRIDE_ERROR
    elif [[ $kill_policy == assertion-only ]] \
      && mutation_runner_has_test_assertion_failure "$log"; then
      outcome=KILLED
    elif [[ $kill_policy == assertion-only ]]; then
      outcome=CHECK_FAILURE
    elif [[ $kill_policy == any-nonzero ]]; then
      outcome=KILLED
    else
      outcome=RUNNER_ERROR
    fi
  fi
  exec {log_fd}>&-

  result_tmp=$MUTATION_RUNNER_RESULTS/$label.result.tmp.$BASHPID
  if ! printf '%s %s\n' "$outcome" "$status" > "$result_tmp"; then
    printf 'WORKER ERROR: could not write result for %s\n' "$label" >&2
    return 70
  fi
  if ! mv -- "$result_tmp" "$MUTATION_RUNNER_RESULTS/$label.result"; then
    printf 'WORKER ERROR: could not publish result for %s\n' "$label" >&2
    return 71
  fi

  if [[ $outcome == SURVIVED ]]; then
    printf 'SURVIVED: %s\n' "$label" >&2
  elif [[ $outcome == SPAWN_ERROR ]]; then
    printf 'WORKER ERROR: test command could not be started for %s (status %s)\n' \
      "$label" "$status" >&2
  elif [[ $outcome == TIMEOUT ]]; then
    printf 'TIMEOUT: %s exceeded %s seconds\n' \
      "$label" "$MUTATION_RUNNER_CHECK_TIMEOUT_SECONDS" >&2
  elif [[ $outcome == RESOURCE_LIMIT ]]; then
    printf 'RESOURCE LIMIT: %s ended with status %s under the per-check memory bound\n' \
      "$label" "$status" >&2
  elif [[ $outcome == RUNNER_ERROR ]]; then
    printf 'WORKER ERROR: timeout utility failed for %s (status %s)\n' \
      "$label" "$status" >&2
  elif [[ $outcome == OVERRIDE_ERROR ]]; then
    printf 'WORKER ERROR: unreadable mutation override for %s (status %s)\n' \
      "$label" "$status" >&2
  elif [[ $outcome == CHECK_FAILURE ]]; then
    printf 'CHECK FAILURE: %s failed without a TAP test assertion failure\n' "$label" >&2
  else
    printf 'KILLED: %s\n' "$label"
  fi
  (( stop_rc == 0 )) || return 72
  return 0
}

mutation_runner_pending_remove() {
  local index=$1
  unset 'MUTATION_RUNNER_PENDING_LABELS[index]' 'MUTATION_RUNNER_PENDING_GROUPS[index]' \
    'MUTATION_RUNNER_PENDING_MEMORY_LIMITS[index]' 'MUTATION_RUNNER_PENDING_KILL_POLICIES[index]'
  MUTATION_RUNNER_PENDING_LABELS=("${MUTATION_RUNNER_PENDING_LABELS[@]}")
  MUTATION_RUNNER_PENDING_GROUPS=("${MUTATION_RUNNER_PENDING_GROUPS[@]}")
  MUTATION_RUNNER_PENDING_MEMORY_LIMITS=("${MUTATION_RUNNER_PENDING_MEMORY_LIMITS[@]}")
  MUTATION_RUNNER_PENDING_KILL_POLICIES=("${MUTATION_RUNNER_PENDING_KILL_POLICIES[@]}")
}

mutation_runner_start_check() {
  local label=$1 group=$2 memory_limit_kb=$3 kill_policy=$4 argv_file=$5 log pid
  local -a command_argv=()
  if ! mapfile -d '' -t command_argv < "$argv_file" || (( ${#command_argv[@]} == 0 )); then
    mutation_runner_fail "$label" 'pending check has no readable command'
    return 1
  fi
  if ! flock -x "$MUTATION_RUNNER_LOCK_FD"; then
    mutation_runner_fail "$label" 'could not acquire the worker admission lock'
    return 1
  fi
  if mutation_runner_should_stop; then
    mutation_runner_unlock_parent || mutation_runner_fail '<runner>' 'could not release the worker admission lock'
    return 0
  fi
  if ! : > "$MUTATION_RUNNER_STARTED/$label"; then
    mutation_runner_unlock_parent || mutation_runner_fail '<runner>' 'could not release the worker admission lock'
    mutation_runner_fail "$label" 'could not record worker start'
    return 1
  fi
  log=$MUTATION_RUNNER_ROOT/$label.log
  if ! : > "$log"; then
    mutation_runner_unlock_parent || mutation_runner_fail '<runner>' 'could not release the worker admission lock'
    mutation_runner_fail "$label" 'could not create per-check log'
    return 1
  fi
  ( mutation_runner_worker "$label" "$log" "$memory_limit_kb" "$kill_policy" "${command_argv[@]}" ) &
  pid=$!
  if [[ ! $pid =~ ^[0-9]+$ ]] || [[ $pid == 0 ]]; then
    mutation_runner_unlock_parent || mutation_runner_fail '<runner>' 'could not release the worker admission lock'
    mutation_runner_fail "$label" 'worker spawn did not return a usable PID'
    return 1
  fi
  MUTATION_RUNNER_PIDS+=("$pid")
  MUTATION_RUNNER_PID_LABELS+=("$label")
  MUTATION_RUNNER_PID_GROUPS+=("$group")
  MUTATION_RUNNER_STARTED_COUNT=$((MUTATION_RUNNER_STARTED_COUNT + 1))
  mutation_runner_unlock_parent || mutation_runner_fail '<runner>' 'could not release the worker admission lock'
  return 0
}

mutation_runner_dispatch_pending() {
  local index exclusive_index candidate label group memory_limit_kb kill_policy argv_file
  if ! mutation_runner_width_is_valid; then
    mutation_runner_fail '<runner>' \
      "effective mutation worker width is outside 1..$MUTATION_RUNNER_MAX_JOBS at dispatch"
    return 1
  fi
  mutation_runner_should_stop && return 0

  while (( ${#MUTATION_RUNNER_PIDS[@]} < MUTATION_RUNNER_JOBS )); do
    (( ${#MUTATION_RUNNER_PENDING_LABELS[@]} > 0 )) || return 0
    mutation_runner_should_stop && return 0
    mutation_runner_exclusive_active && return 0

    exclusive_index=-1
    for (( index = 0; index < ${#MUTATION_RUNNER_PENDING_GROUPS[@]}; index++ )); do
      if [[ ${MUTATION_RUNNER_PENDING_GROUPS[index]} == exclusive:* ]]; then
        exclusive_index=$index
        break
      fi
    done

    candidate=-1
    if (( ${#MUTATION_RUNNER_PIDS[@]} == 0 )); then
      for (( index = 0; index < ${#MUTATION_RUNNER_PENDING_GROUPS[@]}; index++ )); do
        (( exclusive_index < 0 || index < exclusive_index )) || break
        group=${MUTATION_RUNNER_PENDING_GROUPS[index]}
        if [[ -n $group ]] && mutation_runner_group_active "$group"; then
          continue
        fi
        candidate=$index
        break
      done
      if (( candidate < 0 && exclusive_index >= 0 )); then
        candidate=$exclusive_index
      fi
    else
      # A pending exclusive check waits for current workers to drain, but it
      # does not reserve free slots while those workers are still running.
      for (( index = 0; index < ${#MUTATION_RUNNER_PENDING_GROUPS[@]}; index++ )); do
        group=${MUTATION_RUNNER_PENDING_GROUPS[index]}
        [[ $group == exclusive:* ]] && continue
        if [[ -n $group ]] && mutation_runner_group_active "$group"; then
          continue
        fi
        candidate=$index
        break
      done
    fi
    if (( candidate < 0 )); then
      return 0
    fi

    label=${MUTATION_RUNNER_PENDING_LABELS[candidate]}
    group=${MUTATION_RUNNER_PENDING_GROUPS[candidate]}
    memory_limit_kb=${MUTATION_RUNNER_PENDING_MEMORY_LIMITS[candidate]}
    kill_policy=${MUTATION_RUNNER_PENDING_KILL_POLICIES[candidate]}
    argv_file=$MUTATION_RUNNER_PENDING_DIR/$label.argv
    mutation_runner_pending_remove "$candidate"
    if ! mutation_runner_start_check "$label" "$group" "$memory_limit_kb" "$kill_policy" "$argv_file"; then
      rm -f -- "$argv_file"
      continue
    fi
    rm -f -- "$argv_file"
  done
  return 0
}

mutation_runner_reap_one() {
  local pid label wait_status=0 result_file outcome status extra index completed_pid=
  if (( ${#MUTATION_RUNNER_PIDS[@]} == 0 )); then
    mutation_runner_fail '<runner>' 'attempted to wait with no registered worker'
    return 1
  fi

  if wait -n -p completed_pid "${MUTATION_RUNNER_PIDS[@]}"; then
    wait_status=0
  else
    wait_status=$?
  fi
  if [[ ! $completed_pid =~ ^[0-9]+$ ]]; then
    mutation_runner_fail '<runner>' "wait did not identify a worker (status $wait_status)"
    return 1
  fi
  pid=$completed_pid
  index=-1
  for (( index = 0; index < ${#MUTATION_RUNNER_PIDS[@]}; index++ )); do
    [[ ${MUTATION_RUNNER_PIDS[index]} == "$pid" ]] && break
  done
  if (( index >= ${#MUTATION_RUNNER_PIDS[@]} )); then
    mutation_runner_fail '<runner>' "wait returned unregistered worker $pid"
    return 1
  fi
  label=${MUTATION_RUNNER_PID_LABELS[index]}
  unset 'MUTATION_RUNNER_PIDS[index]' 'MUTATION_RUNNER_PID_LABELS[index]' 'MUTATION_RUNNER_PID_GROUPS[index]'
  MUTATION_RUNNER_PIDS=("${MUTATION_RUNNER_PIDS[@]}")
  MUTATION_RUNNER_PID_LABELS=("${MUTATION_RUNNER_PID_LABELS[@]}")
  MUTATION_RUNNER_PID_GROUPS=("${MUTATION_RUNNER_PID_GROUPS[@]}")
  MUTATION_RUNNER_REAPED_COUNT=$((MUTATION_RUNNER_REAPED_COUNT + 1))

  if (( wait_status != 0 )); then
    mutation_runner_fail "$label" "worker exited with status $wait_status"
  fi

  result_file=$MUTATION_RUNNER_RESULTS/$label.result
  if [[ ! -f $result_file ]]; then
    mutation_runner_fail "$label" 'worker ended without writing a result'
    mutation_runner_observe_survivor
    return 0
  fi
  MUTATION_RUNNER_REPORTED_COUNT=$((MUTATION_RUNNER_REPORTED_COUNT + 1))

  outcome='' status='' extra=''
  IFS=' ' read -r outcome status extra < "$result_file" || outcome=
  if [[ -n $extra ]]; then outcome=; fi
  case $outcome in
    KILLED)
      if [[ $status =~ ^[0-9]+$ ]] && (( status > 0 )); then
        MUTATION_RUNNER_KILLED_COUNT=$((MUTATION_RUNNER_KILLED_COUNT + 1))
      else
        mutation_runner_fail "$label" "invalid KILLED result status: ${status:-missing}"
      fi
      ;;
    SURVIVED)
      if [[ $status == 0 ]]; then
        MUTATION_RUNNER_SURVIVOR_OBSERVED=1
        mutation_runner_fail "$label" 'mutant survived'
      else
        mutation_runner_fail "$label" "invalid SURVIVED result status: ${status:-missing}"
      fi
      ;;
    SPAWN_ERROR)
      if [[ $status == 127 ]]; then
        mutation_runner_fail "$label" 'test command could not be started'
      else
        mutation_runner_fail "$label" "invalid SPAWN_ERROR result status: ${status:-missing}"
      fi
      ;;
    TIMEOUT)
      if [[ $status == 124 || $status == 137 ]]; then
        mutation_runner_fail "$label" "check exceeded the ${MUTATION_RUNNER_CHECK_TIMEOUT_SECONDS}s wall limit"
      else
        mutation_runner_fail "$label" "invalid TIMEOUT result status: ${status:-missing}"
      fi
      ;;
    RESOURCE_LIMIT)
      if [[ $status =~ ^[0-9]+$ ]] && (( status > 0 )); then
        mutation_runner_fail "$label" "check hit a per-check resource limit (status $status)"
      else
        mutation_runner_fail "$label" "invalid RESOURCE_LIMIT result status: ${status:-missing}"
      fi
      ;;
    RUNNER_ERROR)
      mutation_runner_fail "$label" "timeout utility failed (status ${status:-missing})"
      ;;
    OVERRIDE_ERROR)
      mutation_runner_fail "$label" 'used an unreadable mutation override; this is not a killed mutant'
      ;;
    CHECK_FAILURE)
      if [[ $status =~ ^[0-9]+$ ]] && (( status > 0 )); then
        mutation_runner_fail "$label" 'check failed without a TAP test assertion failure; not counted as a killed mutant'
      else
        mutation_runner_fail "$label" "invalid CHECK_FAILURE result status: ${status:-missing}"
      fi
      ;;
    *)
      mutation_runner_fail "$label" "invalid worker result: $(<"$result_file")"
      ;;
  esac
  mutation_runner_observe_survivor
  return 0
}

mutation_runner_progress() {
  printf 'PROGRESS: registered=%s started=%s reaped=%s width=%s\n' \
    "$MUTATION_RUNNER_REGISTERED_COUNT" "$MUTATION_RUNNER_STARTED_COUNT" \
    "$MUTATION_RUNNER_REAPED_COUNT" "$MUTATION_RUNNER_JOBS" >&2
}

mutation_runner_should_stop() {
  mutation_runner_observe_survivor
  (( MUTATION_RUNNER_SURVIVOR_OBSERVED != 0 ))
}

# DEC-011 / CTL-230: the mutation manifest ($root/mutation-manifest.tsv) lists every
# mutant staged or skipped by mutate-sources.py.  A check whose argv names a manifest
# row whose status is `skipped` is not registered: it prints
# 'SKIPPED (out of scope: <source>)', increments the skip count and is audited apart
# from checks=.  Unset/`all` scope leaves every row in-scope, so nothing skips.
mutation_runner_manifest_skip_source() {
  local wanted=$1 manifest=$MUTATION_RUNNER_ROOT/mutation-manifest.tsv staged source status
  [[ -f $manifest ]] || return 1
  while IFS=$'\t' read -r staged source status; do
    [[ $status == skipped ]] || continue
    if [[ $staged == */ ]]; then
      [[ $wanted == "${staged%/}/"* ]] && { printf '%s' "$source"; return 0; }
    else
      [[ $wanted == "$staged" ]] && { printf '%s' "$source"; return 0; }
    fi
  done < "$manifest"
  return 1
}

mutation_runner_manifest_check_skip() {
  local label=$1 argument word relative source
  shift
  for argument in "$@"; do
    word=$argument
    case $word in
      *=*) word=${word#*=} ;;
    esac
    [[ $word == "$MUTATION_RUNNER_ROOT/"* ]] || continue
    relative=${word#"$MUTATION_RUNNER_ROOT/"}
    if source=$(mutation_runner_manifest_skip_source "$relative"); then
      mutation_runner_skip "$label" "$source"
      return 0
    fi
  done
  return 1
}

mutation_runner_skip() {
  local label=${1-<missing-label>} file=${2-}
  if [[ ! $label =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    mutation_runner_fail '<runner>' "invalid check label: $label"
    return 0
  fi
  if [[ -e $MUTATION_RUNNER_REGISTERED/$label || -e $MUTATION_RUNNER_SKIPPED_DIR/$label ]]; then
    mutation_runner_fail "$label" 'duplicate check label would share a log and result path'
    return 0
  fi
  if ! printf '%s\n' "$file" > "$MUTATION_RUNNER_SKIPPED_DIR/$label"; then
    mutation_runner_fail "$label" 'could not record skipped check label'
    return 0
  fi
  MUTATION_RUNNER_SKIPPED_COUNT=$((MUTATION_RUNNER_SKIPPED_COUNT + 1))
  printf 'SKIPPED (out of scope: %s)\n' "$file"
  return 0
}

mutation_runner_register_check() {
  local label=${1-} memory_limit_kb=${2-} kill_policy=${3-} minimum_exclusive=${4-0}
  local group argv_file
  if (( $# < 5 )); then
    mutation_runner_fail "${label:-<missing-label>}" 'check has no command'
    return 0
  fi
  if mutation_runner_manifest_check_skip "$label" "${@:2}"; then
    return 0
  fi
  shift 4
  mutation_runner_group_for_command "$@"
  group=$MUTATION_RUNNER_COMMAND_GROUP
  MUTATION_RUNNER_REGISTERED_COUNT=$((MUTATION_RUNNER_REGISTERED_COUNT + 1))

  if ! mutation_runner_width_is_valid; then
    mutation_runner_fail '<runner>' \
      "effective mutation worker width is outside 1..$MUTATION_RUNNER_MAX_JOBS at dispatch"
    mutation_runner_progress
    return 0
  fi

  if [[ $kill_policy != any-nonzero && $kill_policy != assertion-only ]]; then
    mutation_runner_fail "$label" "invalid mutation kill policy: $kill_policy"
    mutation_runner_progress
    return 1
  fi
  if ! mutation_runner_normalize_address_space_limit "$memory_limit_kb" "$minimum_exclusive"; then
    mutation_runner_fail "$label" "invalid per-check address-space limit: ${memory_limit_kb:-missing} KiB"
    mutation_runner_progress
    return 1
  fi
  memory_limit_kb=$MUTATION_RUNNER_NORMALIZED_ADDRESS_SPACE_LIMIT_KB

  if [[ ! $label =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    mutation_runner_fail '<runner>' "invalid check label: $label"
    mutation_runner_progress
    return 0
  fi
  if [[ -e $MUTATION_RUNNER_REGISTERED/$label ]]; then
    mutation_runner_fail "$label" 'duplicate check label would share a log and result path'
    mutation_runner_progress
    return 0
  fi
  if ! : > "$MUTATION_RUNNER_REGISTERED/$label"; then
    mutation_runner_fail "$label" 'could not register check label'
    mutation_runner_progress
    return 0
  fi

  if mutation_runner_should_stop; then
    mutation_runner_progress
    return 0
  fi

  argv_file=$MUTATION_RUNNER_PENDING_DIR/$label.argv
  if ! printf '%s\0' "$@" > "$argv_file"; then
    mutation_runner_fail "$label" 'could not save pending check command'
    mutation_runner_progress
    return 0
  fi
  MUTATION_RUNNER_PENDING_LABELS+=("$label")
  MUTATION_RUNNER_PENDING_GROUPS+=("$group")
  MUTATION_RUNNER_PENDING_MEMORY_LIMITS+=("$memory_limit_kb")
  MUTATION_RUNNER_PENDING_KILL_POLICIES+=("$kill_policy")
  mutation_runner_dispatch_pending || :
  mutation_runner_progress
  return 0
}

expect_killed() {
  local label=${1-}
  if (( $# < 2 )); then
    mutation_runner_fail "${label:-<missing-label>}" 'check has no command'
    return 0
  fi
  label=$1
  shift
  mutation_runner_register_check "$label" "$MUTATION_RUNNER_MEMORY_LIMIT_KB" any-nonzero 0 "$@"
}

expect_assertion_killed_with_address_space_limit() {
  local label=${1-} memory_limit_kb=${2-}
  if (( $# < 3 )); then
    mutation_runner_fail "${label:-<missing-label>}" 'assertion-only check needs a limit and command'
    return 0
  fi
  shift 2
  mutation_runner_register_check "$label" "$memory_limit_kb" assertion-only \
    "$MUTATION_RUNNER_MEMORY_LIMIT_KB" "$@"
}

expect_killed_with_address_space_limit() {
  local label=${1-} memory_limit_kb=${2-}
  if (( $# < 3 )); then
    mutation_runner_fail "${label:-<missing-label>}" 'check needs a limit and command'
    return 0
  fi
  shift 2
  mutation_runner_register_check "$label" "$memory_limit_kb" any-nonzero \
    "$MUTATION_RUNNER_MEMORY_LIMIT_KB" "$@"
}

mutation_runner_print_failure_entry() {
  local index=$1 label log
  label=${MUTATION_RUNNER_FAILURE_LABELS[index]}
  printf 'FAIL: %s: %s\n' "$label" "${MUTATION_RUNNER_FAILURE_REASONS[index]}" >&2
  if [[ $label =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    log=$MUTATION_RUNNER_ROOT/$label.log
    if [[ -f $log ]]; then
      printf '%s\n' "--- tail: $log ---" >&2
      tail -n 40 -- "$log" >&2
    fi
  fi
}

mutation_runner_print_failures() {
  local index reason not_started=0
  local -a survivor_indices=()
  for (( index = 0; index < ${#MUTATION_RUNNER_FAILURE_LABELS[@]}; index++ )); do
    reason=${MUTATION_RUNNER_FAILURE_REASONS[index]}
    if [[ $reason == 'not started after a survivor was observed' ]]; then
      not_started=$((not_started + 1))
    elif [[ $reason == *surviv* ]]; then
      survivor_indices+=("$index")
    else
      mutation_runner_print_failure_entry "$index"
    fi
  done
  if (( not_started > 0 )); then
    printf 'FAIL: %s registered checks were not started after a survivor was observed\n' \
      "$not_started" >&2
  fi
  for index in "${survivor_indices[@]}"; do
    mutation_runner_print_failure_entry "$index"
  done
}

mutation_runner_finish() {
  local registered_file label result_file outcome status extra reported=0
  local old_nullglob=0
  local -a result_files=()

  while (( ${#MUTATION_RUNNER_PIDS[@]} > 0 || ${#MUTATION_RUNNER_PENDING_LABELS[@]} > 0 )); do
    mutation_runner_observe_survivor
    if (( MUTATION_RUNNER_SURVIVOR_OBSERVED )); then
      if (( ${#MUTATION_RUNNER_PIDS[@]} > 0 )); then
        if ! mutation_runner_reap_one; then break; fi
        continue
      fi
      MUTATION_RUNNER_PENDING_LABELS=()
      MUTATION_RUNNER_PENDING_GROUPS=()
      MUTATION_RUNNER_PENDING_MEMORY_LIMITS=()
      MUTATION_RUNNER_PENDING_KILL_POLICIES=()
      break
    fi

    mutation_runner_dispatch_pending || :
    if (( ${#MUTATION_RUNNER_PIDS[@]} > 0 )); then
      if ! mutation_runner_reap_one; then break; fi
      continue
    fi
    if (( ${#MUTATION_RUNNER_PENDING_LABELS[@]} > 0 )); then
      mutation_runner_fail '<runner>' 'pending checks remain but no worker is available to start them'
      MUTATION_RUNNER_PENDING_LABELS=()
      MUTATION_RUNNER_PENDING_GROUPS=()
      MUTATION_RUNNER_PENDING_MEMORY_LIMITS=()
      MUTATION_RUNNER_PENDING_KILL_POLICIES=()
      break
    fi
  done

  if shopt -q nullglob; then old_nullglob=1; fi
  shopt -s nullglob
  result_files=("$MUTATION_RUNNER_RESULTS"/*.result)
  (( old_nullglob )) || shopt -u nullglob
  reported=${#result_files[@]}

  for registered_file in "$MUTATION_RUNNER_REGISTERED"/*; do
    [[ -f $registered_file ]] || continue
    label=${registered_file##*/}
    result_file=$MUTATION_RUNNER_RESULTS/$label.result
    if [[ ! -e $MUTATION_RUNNER_STARTED/$label ]]; then
      if (( MUTATION_RUNNER_SURVIVOR_OBSERVED )) || [[ -e $MUTATION_RUNNER_STOP ]]; then
        mutation_runner_fail "$label" 'not started after a survivor was observed'
      else
        mutation_runner_fail "$label" 'registered check was not started'
      fi
      continue
    fi
    if [[ ! -f $result_file ]]; then
      mutation_runner_fail "$label" 'registered worker has no result file'
      continue
    fi
    outcome='' status='' extra=''
    IFS=' ' read -r outcome status extra < "$result_file" || outcome=
    if [[ -n $extra ]]; then outcome=; fi
    if [[ $outcome == SURVIVED && $status == 0 ]]; then
      # The reap path records the named survivor. Keep this audit as an
      # independent final guard if a caller reaches finish with a result file
      # that was not accounted for by the worker list.
      if (( MUTATION_RUNNER_SURVIVOR_OBSERVED == 0 )); then
        mutation_runner_fail "$label" 'survivor result was not observed by the parent'
      fi
    elif [[ $outcome == SPAWN_ERROR && $status == 127 ]]; then
      : # The reap path has already recorded this as a failed command spawn.
    elif [[ $outcome == TIMEOUT && ( $status == 124 || $status == 137 ) ]] \
      || [[ $outcome == RESOURCE_LIMIT && $status =~ ^[0-9]+$ ]] \
      || [[ $outcome == RUNNER_ERROR || $outcome == OVERRIDE_ERROR ]] \
      || { [[ $outcome == CHECK_FAILURE && $status =~ ^[0-9]+$ ]] && (( status > 0 )); }; then
      : # The reap path records these as lane failures, never as KILLED.
    elif [[ $outcome != KILLED || ! $status =~ ^[0-9]+$ ]] || (( status == 0 )); then
      mutation_runner_fail "$label" 'worker result did not say the check was killed'
    fi
  done

  if (( MUTATION_RUNNER_REGISTERED_COUNT != reported )); then
    mutation_runner_fail '<runner>' \
      "registered $MUTATION_RUNNER_REGISTERED_COUNT checks but found $reported reported results"
  fi
  if (( MUTATION_RUNNER_REGISTERED_COUNT != MUTATION_RUNNER_REPORTED_COUNT )); then
    mutation_runner_fail '<runner>' \
      "registered $MUTATION_RUNNER_REGISTERED_COUNT checks but collected $MUTATION_RUNNER_REPORTED_COUNT results"
  fi

  mutation_runner_print_failures
  local elapsed=$((SECONDS - MUTATION_RUNNER_STARTED_SECONDS))
  if (( MUTATION_RUNNER_FAILURE_COUNT > 0 )); then
    printf 'SUMMARY: FAIL checks=%s reported=%s killed=%s elapsed_seconds=%s skipped=%s\n' \
      "$MUTATION_RUNNER_REGISTERED_COUNT" "$reported" \
      "$MUTATION_RUNNER_KILLED_COUNT" "$elapsed" "$MUTATION_RUNNER_SKIPPED_COUNT"
    return 1
  fi
  printf 'SUMMARY: PASS checks=%s reported=%s killed=%s elapsed_seconds=%s skipped=%s\n' \
    "$MUTATION_RUNNER_REGISTERED_COUNT" "$reported" \
    "$MUTATION_RUNNER_KILLED_COUNT" "$elapsed" "$MUTATION_RUNNER_SKIPPED_COUNT"
  return 0
}
