#!/usr/bin/env bash
# shellcheck disable=SC2016 # generated fixtures intentionally preserve runtime shell expressions
# Round-4 witnesses for the NoCloud builder's asynchronous trace writer.
#
# The builder reports its exact `tee` PID over fd 8 and that writer's final status
# over fd 9. These tests make ordinary process exit indistinguishable from an FD
# leak: after both descriptors are closed, the builder blocks while appending its
# result to an unread report FIFO. The test checks the builder's exact fd table at
# that point, then wakes held fd observers that must reach EOF. Removing the
# explicit close leaves fd 8 and fd 9 visible and the observers blocked.
#
# The second witness uses a writer that traps TERM and keeps running. It can only
# finish after the finalizer escalates to KILL, so the test can distinguish the
# required KILL path from a TERM that happened to succeed.
#
# A builder without both trace functions stops at the setup gate below and exits
# 2. That refusal proves only that the contract is absent; the single-line
# close-removal and KILL-removal mutations are the behavioral witnesses.
#
# Signals and traps below run only in the registered tester-unified lane. Every
# signal targets a PID this test launched and recorded, never a pattern or group.
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK=$(mktemp -d)
fail=0
cases=0
WAITED_RC=0
TEST_TICK_FD=6
OWNED_PIDS=()

bad() { echo "FAIL $*"; fail=1; }
ok_case() { cases=$((cases + 1)); }
hung() { # hung PID MESSAGE: abort a timed-out fixture, not the implementation under test
  local pid=$1
  shift
  owned_stop "$pid"
  echo "HUNG $*"
  exit 124
}

owned_add() {
  OWNED_PIDS+=("$1")
}

owned_running() { # owned_running PID
  local wanted=$1 pid
  for pid in $(jobs -pr); do
    [ "$pid" = "$wanted" ] && return 0
  done
  return 1
}

process_running() { # process_running PID: false for an exited or zombie process
  local pid=$1 state
  [ -r "/proc/$pid/stat" ] || return 1
  state=$(awk '{ print $3 }' "/proc/$pid/stat" 2>/dev/null) || return 1
  [ "$state" != Z ]
}

tick() {
  IFS= read -r -t 0.1 -u "$TEST_TICK_FD" _ 2>/dev/null || :
}

owned_wait_until() { # owned_wait_until PID ABSOLUTE-DEADLINE; sets WAITED_RC
  local pid=$1 deadline=$2
  while owned_running "$pid"; do
    (( SECONDS < deadline )) || return 124
    tick
  done
  wait "$pid"
  WAITED_RC=$?
  return 0
}

wait_for_file_until() { # wait_for_file_until FILE ABSOLUTE-DEADLINE
  local path=$1 deadline=$2
  while [ ! -e "$path" ]; do
    (( SECONDS < deadline )) || return 124
    tick
  done
}

owned_stop() { # owned_stop PID: exact PID this test started
  local pid=$1 deadline
  if ! process_running "$pid"; then
    wait "$pid" 2>/dev/null || :
    return 0
  fi
  kill -TERM "$pid" 2>/dev/null || :
  deadline=$((SECONDS + 1))
  while process_running "$pid" && (( SECONDS < deadline )); do
    tick
  done
  if process_running "$pid"; then
    kill -KILL "$pid" 2>/dev/null || :
  fi
  wait "$pid" 2>/dev/null || :
}

# shellcheck disable=SC2329 # invoked indirectly through the EXIT trap
cleanup() {
  local pid
  trap - EXIT
  set +e
  for pid in "${OWNED_PIDS[@]}"; do
    process_running "$pid" && kill -TERM "$pid" 2>/dev/null || :
  done
  for pid in "${OWNED_PIDS[@]}"; do
    process_running "$pid" && kill -KILL "$pid" 2>/dev/null || :
  done
  for pid in "${OWNED_PIDS[@]}"; do
    wait "$pid" 2>/dev/null || :
  done
  exec 6>&- 2>/dev/null || :
  rm -rf "$WORK"
}
trap cleanup EXIT

TEST_HERE=$HERE
DR159_STAGE=$WORK/dr159-seed
(
  # shellcheck disable=SC1091 # resolved from this test's own checkout
  source "$TEST_HERE/../poc/build-seed.sh"
  stage_seed "$DR159_STAGE" grub "$TEST_HERE/../files" >"$WORK/stage.out" 2>"$WORK/stage.err"
)
rc=$?
ok_case
[ "$rc" = 0 ] || bad "DR159 trace setup: seed staging failed with rc=$rc: $(tr '\n' ' ' <"$WORK/stage.err")"

builder_script=$WORK/dr-build.sh
if [ -f "$DR159_STAGE/user-data" ]; then
  awk '
    /^  - path: \/usr\/local\/sbin\/dr-build\.sh$/ { found=1; next }
    found && /^    content: \|$/ { content=1; next }
    content {
      if (substr($0, 1, 6) != "      ") exit
      print substr($0, 7)
    }
  ' "$DR159_STAGE/user-data" >"$builder_script"
fi
ok_case
[ -s "$builder_script" ] || bad "DR159 trace setup: staged user-data has no embedded builder"

trace_helper=$WORK/trace-helpers.sh
: >"$trace_helper"
instrumented_helper=$WORK/trace-helpers-instrumented.sh
if [ -s "$builder_script" ]; then
  for trace_function in tee finish_build_signal finish_build_trace; do
    awk -v signature="$trace_function() {" '
      $0 == signature { copy=1 }
      copy { print }
      copy && /^}$/ { exit }
    ' "$builder_script" >>"$trace_helper"
  done
fi

ok_case
if [ -s "$trace_helper" ]; then
  marker_line='  printf x >"$trace_test_after_close_marker"'
  awk -v marker_line="$marker_line" '
    !inserted && /^ +printf / && /DR-BUILD-TRACE/ {
      print marker_line
      inserted=1
    }
    { print }
    END { exit !inserted }
  ' "$trace_helper" >"$instrumented_helper"
  instrumentation_rc=$?
else
  instrumentation_rc=1
  : >"$instrumented_helper"
fi
[ "$instrumentation_rc" = 0 ] \
  || bad "DR159-REPORT-FDS-NO-LEAK: the test could not place its post-close observer in the finalizer"
trace_helper=$instrumented_helper

trace_drain_limit=$(awk -F= '$1 == "trace_drain_limit" { print $2; exit }' "$builder_script")
trace_kill_grace=$(awk -F= '$1 == "trace_kill_grace" { print $2; exit }' "$builder_script")
ok_case
if [[ $trace_drain_limit =~ ^[1-9][0-9]*$ && $trace_kill_grace =~ ^[1-9][0-9]*$ ]]; then
  # Used only to abort a hung fixture; elapsed time is not a test verdict.
  trace_runner_timeout=$((trace_drain_limit + 2 * trace_kill_grace + 5))
else
  bad "DR159 trace setup: bounds are not positive integer seconds: drain='$trace_drain_limit' kill='$trace_kill_grace'"
  trace_drain_limit=5
  trace_kill_grace=1
  trace_runner_timeout=12
fi

ok_case # the setup contract-presence check, separate from setup refusal
if ! grep -Fq 'tee() {' "$trace_helper" ||
  ! grep -Fq 'finish_build_trace() {' "$trace_helper"; then
  echo "SETUP-REFUSED DR159 trace writer contract is absent: the builder has no tee()/finish_build_trace() functions to witness"
  exit 2
fi

reader_script=$WORK/trace-reader.sh
{
  printf '%s\n' '#!/usr/bin/env bash' 'set -uo pipefail' 'export LC_ALL=C'
  # shellcheck disable=SC2016 # these expressions expand in the generated reader
  printf '%s\n' \
    'feed=$1 output=$2 ready=$3 go=$4 tick_path=$5' \
    ': >"$output"' \
    'exec 3<"$feed"' \
    'if [ "$ready" != - ]; then' \
    '  exec 4<>"$tick_path"' \
    '  : >"$ready"' \
    '  while [ ! -e "$go" ]; do' \
    '    IFS= read -r -t 0.1 -u 4 _ || :' \
    '  done' \
    '  exec 4>&-' \
    'fi' \
    'while IFS= read -r line <&3; do' \
    '  printf "%s\t%s\n" "$EPOCHREALTIME" "$line" >>"$output"' \
    'done' \
    'printf "%s\t__EOF__\n" "$EPOCHREALTIME" >>"$output"'
} >"$reader_script"

fake_helper=$WORK/trace-helpers-fake.sh
sed 's#/usr/bin/tee#"$trace_tee_bin"#g' "$trace_helper" >"$fake_helper"

reader_has_eof() { # reader_has_eof FILE
  awk -F '\t' '$2 == "__EOF__" { found=1 } END { exit !found }' "$1"
}

start_reader() { # start_reader FEED OUTPUT READY GO TICK; sets STARTED_PID
  bash "$reader_script" "$1" "$2" "$3" "$4" "$5" &
  STARTED_PID=$!
  owned_add "$STARTED_PID"
}

write_runner() { # write_runner LABEL SERIAL WRITER-LOG REPORT-FIFO HELPER BODY
  local label=$1 serial_path=$2 writer_log=$3 report_fifo=$4 helper=$5 body_type=$6
  local runner=$WORK/$label-build.sh runner_state=$WORK/$label-state
  rm -rf "$runner_state"
  mkdir -p "$runner_state"
  mkfifo "$runner_state/writer-pid" "$runner_state/writer-status"
  {
    printf '%s\n' '#!/usr/bin/env bash'
    printf 'source %q\n' "$helper"
    printf 'trace_drain_limit=%q trace_kill_grace=%q trace_report_log=%q\n' \
      "$trace_drain_limit" "$trace_kill_grace" "$report_fifo"
    printf 'trace_tee_bin=%q\n' "$WORK/dr159-term-ignoring-writer.sh"
    printf 'trace_pid_fifo=%q trace_status_fifo=%q\n' \
      "$runner_state/writer-pid" "$runner_state/writer-status"
    printf 'trace_pid_reader_ready=%q trace_status_reader_ready=%q\n' \
      "$WORK/$label-writer-pid.ready" "$WORK/$label-writer-status.ready"
    printf 'trace_test_tick=%q\n' "$WORK/$label-tick"
    printf 'trace_test_after_close_marker=%q\n' "$WORK/$label-after-close"
    # shellcheck disable=SC2016 # these expressions expand in the generated runner
    printf '%s\n' \
      'exec 8<>"$trace_pid_fifo" 9<>"$trace_status_fifo"' \
      'exec 6<>"$trace_test_tick"' \
      'rm -f "$trace_test_tick"' \
      'while [ ! -e "$trace_pid_reader_ready" ] || [ ! -e "$trace_status_reader_ready" ]; do' \
      '  IFS= read -r -t 0.1 -u 6 _ || :' \
      'done' \
      'rm -f "$trace_pid_fifo" "$trace_status_fifo"' \
      'rmdir "${trace_pid_fifo%/*}"' \
      'exec 6>&-' \
      'build_signal=' \
      'build_signal_status=0'
    printf 'exec > >(tee %q %q >/dev/null) 2>&1\n' "$serial_path" "$writer_log"
    printf '%s\n' \
      'tee_pid=$!' \
      'trap finish_build_trace EXIT' \
      "trap 'finish_build_signal TERM 15' TERM" \
      "trap 'finish_build_signal INT 2' INT" \
      "trap 'finish_build_signal HUP 1' HUP" \
      'echo DR159-TRACE-PROBE'
    case "$body_type" in
      success) printf '%s\n' 'exit 0' ;;
      exit-7) printf '%s\n' 'exit 7' ;;
      set-e) printf '%s\n' 'set -e' 'false' ;;
      signal) printf '%s\n' 'kill -TERM "$BASHPID"' ;;
      *) bad "DR159 trace internal error: unknown body '$body_type'" ;;
    esac
  } >"$runner"
}

run_descriptor_case() { # run_descriptor_case LABEL BODY WANT-STATUS WANT-DRAIN BLOCKED-SERIAL
  local label=$1 body_type=$2 want_status=$3 want_drain=$4 blocked_serial=$5
  local case_dir=$WORK/$label serial_path writer_log report_fifo tick_path
  local builder_pid pid_reader_pid status_reader_pid report_reader_pid deadline
  local pid_rc status_rc builder_rc report_rc expected_signal=none
  local marker=$WORK/$label-after-close go_pid=$WORK/$label-go-pid go_status=$WORK/$label-go-status
  local case_start_fail=$fail marker_ready=yes descriptors_closed=no
  local pid_read=$WORK/$label-writer-pid.read status_read=$WORK/$label-writer-status.read
  local report_read=$WORK/$label-report.read err=$WORK/$label.err

  mkdir -p "$case_dir"
  serial_path=$case_dir/serial
  writer_log=$case_dir/build.log
  report_fifo=$case_dir/report.fifo
  tick_path=$case_dir/tick
  mkfifo "$report_fifo" "$tick_path"
  : >"$writer_log"
  if [ "$blocked_serial" = yes ]; then
    mkfifo "$serial_path"
  else
    : >"$serial_path"
  fi
  rm -f "$pid_read" "$status_read" "$report_read" "$marker" "$go_pid" "$go_status" \
    "$WORK/$label-writer-pid.ready" "$WORK/$label-writer-status.ready"

  exec 6<>"$tick_path"
  write_runner "$label" "$serial_path" "$writer_log" "$report_fifo" "$trace_helper" "$body_type"
  start_reader "$WORK/$label-state/writer-pid" "$pid_read" \
    "$WORK/$label-writer-pid.ready" "$go_pid" "$tick_path"
  pid_reader_pid=$STARTED_PID
  start_reader "$WORK/$label-state/writer-status" "$status_read" \
    "$WORK/$label-writer-status.ready" "$go_status" "$tick_path"
  status_reader_pid=$STARTED_PID

  bash "$WORK/$label-build.sh" >"$WORK/$label.out" 2>"$err" &
  builder_pid=$!
  owned_add "$builder_pid"
  deadline=$((SECONDS + trace_runner_timeout))

  if ! wait_for_file_until "$marker" "$deadline"; then
    hung "$builder_pid" "DR159-REPORT-FDS-NO-LEAK-$label: builder did not reach the post-close observer before the hang failsafe"
  fi

  ok_case
  if owned_running "$builder_pid"; then
    :
  else
    bad "DR159-REPORT-FDS-NO-LEAK-$label: builder exited before the observer released its blocked result append"
    marker_ready=no
  fi

  if [ "$marker_ready" = yes ]; then
    descriptors_closed=yes
    ok_case
    if [ -L "/proc/$builder_pid/fd/8" ]; then
      descriptors_closed=no
      bad "DR159-REPORT-FDS-NO-LEAK-$label: builder fd 8 is still open after the finalizer's close"
    fi
    ok_case
    if [ -L "/proc/$builder_pid/fd/9" ]; then
      descriptors_closed=no
      bad "DR159-REPORT-FDS-NO-LEAK-$label: builder fd 9 is still open after the finalizer's close"
    fi
    : >"$go_pid"
    : >"$go_status"
  else
    ok_case
    bad "DR159-REPORT-FDS-NO-LEAK-$label: fd 8 closure could not be observed"
    ok_case
    bad "DR159-REPORT-FDS-NO-LEAK-$label: fd 9 closure could not be observed"
  fi

  deadline=$((SECONDS + trace_runner_timeout))
  if [ "$descriptors_closed" = yes ]; then
    if owned_wait_until "$pid_reader_pid" "$deadline"; then
      pid_rc=$WAITED_RC
    else
      hung "$pid_reader_pid" "DR159-REPORT-FDS-NO-LEAK-$label: fd 8 reader did not finish before the hang failsafe"
    fi
    if owned_wait_until "$status_reader_pid" "$deadline"; then
      status_rc=$WAITED_RC
    else
      hung "$status_reader_pid" "DR159-REPORT-FDS-NO-LEAK-$label: fd 9 reader did not finish before the hang failsafe"
    fi
  else
    owned_stop "$pid_reader_pid"
    owned_stop "$status_reader_pid"
    pid_rc=1
    status_rc=1
  fi

  ok_case
  if [ "$pid_rc" -eq 0 ] && reader_has_eof "$pid_read"; then
    :
  else
    bad "DR159-REPORT-FDS-NO-LEAK-$label: fd 8 did not reach EOF (reader rc=$pid_rc)"
  fi
  ok_case
  if [ "$status_rc" -eq 0 ] && reader_has_eof "$status_read"; then
    :
  else
    bad "DR159-REPORT-FDS-NO-LEAK-$label: fd 9 did not reach EOF (reader rc=$status_rc)"
  fi

  start_reader "$report_fifo" "$report_read" - - -
  report_reader_pid=$STARTED_PID
  deadline=$((SECONDS + trace_runner_timeout))
  if owned_wait_until "$builder_pid" "$deadline"; then
    builder_rc=$WAITED_RC
  else
    hung "$builder_pid" "DR159-REPORT-FDS-NO-LEAK-$label: builder did not finish before the hang failsafe"
  fi
  if owned_wait_until "$report_reader_pid" "$deadline"; then
    report_rc=$WAITED_RC
  else
    hung "$report_reader_pid" "DR159-REPORT-FDS-NO-LEAK-$label: result reader did not finish before the hang failsafe"
  fi
  exec 6>&-

  ok_case
  if [ "$builder_rc" = "$want_status" ]; then
    :
  else
    bad "DR159-REPORT-FDS-NO-LEAK-$label: rc=$builder_rc, want $want_status ($(tr '\n' ' ' <"$err"))"
  fi
  ok_case
  if [ "$report_rc" -eq 0 ] && reader_has_eof "$report_read"; then
    :
  else
    bad "DR159-REPORT-FDS-NO-LEAK-$label: the delayed result reader did not finish"
  fi

  [ "$body_type" != signal ] || expected_signal=TERM
  ok_case
  if [ "$want_drain" = complete ]; then
    grep -Eq "DR-BUILD-TRACE signal=$expected_signal drain=complete trace_rc=0$" "$report_read" \
      || bad "DR159-REPORT-FDS-NO-LEAK-$label: the completed drain was not recorded"
  else
    grep -Eq "DR-BUILD-TRACE signal=$expected_signal drain=incomplete trace_rc=(137|143)$" "$report_read" \
      || bad "DR159-REPORT-FDS-NO-LEAK-$label: the incomplete drain was not recorded"
  fi

  ok_case
  if [ "$want_drain" = complete ]; then
    grep -Fqx DR159-TRACE-PROBE "$writer_log" \
      || bad "DR159-REPORT-FDS-NO-LEAK-$label: the completed writer lost the probe"
  else
    ! grep -Fqx DR159-TRACE-PROBE "$writer_log" \
      || bad "DR159-REPORT-FDS-NO-LEAK-$label: a blocked writer nevertheless delivered the probe"
  fi

  if [ "$fail" -ne "$case_start_fail" ]; then
    echo "--- DR159 $label diagnostics ---"
    echo "builder rc=$builder_rc pid_reader_rc=$pid_rc status_reader_rc=$status_rc report_reader_rc=$report_rc"
    echo "report: $(tr '\n' ' ' <"$report_read" 2>/dev/null)"
    echo "stderr: $(tr '\n' ' ' <"$err" 2>/dev/null)"
    echo "fd8: $(tr '\n' ' ' <"$pid_read" 2>/dev/null)"
    echo "fd9: $(tr '\n' ' ' <"$status_read" 2>/dev/null)"
  fi
}

run_descriptor_case dr159-report-fds-success success 0 complete no
run_descriptor_case dr159-report-fds-exit-7 exit-7 7 complete no
run_descriptor_case dr159-report-fds-set-e set-e 1 complete no
run_descriptor_case dr159-report-fds-signal signal 143 complete no
run_descriptor_case dr159-report-fds-incomplete-ordinary success 1 incomplete yes
run_descriptor_case dr159-report-fds-incomplete-signal signal 143 incomplete yes

term_writer=$WORK/dr159-term-ignoring-writer.sh
start_marker=$WORK/kill-start.marker
term_marker=$WORK/kill-term.marker
exit_marker=$WORK/kill-exit.marker
hold_fifo=$WORK/kill-writer.hold
mkfifo "$hold_fifo"
{
  printf '%s\n' '#!/usr/bin/env bash' 'set -uo pipefail' 'export LC_ALL=C'
  # shellcheck disable=SC2016 # these expressions expand in the generated writer
  printf 'start_marker=%q\nterm_marker=%q\nexit_marker=%q\nhold_fifo=%q\n' \
    "$start_marker" "$term_marker" "$exit_marker" "$hold_fifo"
  printf '%s\n' \
    'trap '\''printf "TERM\t%s\t%s\n" "$BASHPID" "$EPOCHREALTIME" >>"$term_marker"'\'' TERM' \
    'trap '\''printf "EXIT\t%s\t%s\n" "$BASHPID" "$EPOCHREALTIME" >>"$exit_marker"'\'' EXIT' \
    'printf "START\t%s\t%s\n" "$BASHPID" "$EPOCHREALTIME" >"$start_marker"' \
    'exec 3<>"$hold_fifo"' \
    'while :; do' \
    '  IFS= read -r -t 3600 -u 3 _ || :' \
    'done'
} >"$term_writer"
chmod +x "$term_writer"

kill_label=dr159-trace-kill-ignores-term
kill_case=$WORK/$kill_label
kill_serial=$kill_case/serial
kill_writer_log=$kill_case/build.log
kill_report=$kill_case/report.fifo
kill_tick=$kill_case/tick
kill_pid_read=$WORK/$kill_label-writer-pid.read
kill_status_read=$WORK/$kill_label-writer-status.read
kill_report_read=$WORK/$kill_label-report.read
kill_marker=$WORK/$kill_label-after-close
kill_go_pid=$WORK/$kill_label-go-pid
kill_go_status=$WORK/$kill_label-go-status
mkdir -p "$kill_case"
mkfifo "$kill_report" "$kill_tick"
: >"$kill_serial"
: >"$kill_writer_log"
rm -f "$kill_pid_read" "$kill_status_read" "$kill_report_read" \
  "$kill_marker" "$kill_go_pid" "$kill_go_status" \
  "$WORK/$kill_label-writer-pid.ready" "$WORK/$kill_label-writer-status.ready" \
  "$start_marker" "$term_marker" "$exit_marker"

exec 6<>"$kill_tick"
write_runner "$kill_label" "$kill_serial" "$kill_writer_log" "$kill_report" "$fake_helper" success
start_reader "$WORK/$kill_label-state/writer-pid" "$kill_pid_read" \
  "$WORK/$kill_label-writer-pid.ready" "$kill_go_pid" "$kill_tick"
kill_pid_reader=$STARTED_PID
start_reader "$WORK/$kill_label-state/writer-status" "$kill_status_read" \
  "$WORK/$kill_label-writer-status.ready" "$kill_go_status" "$kill_tick"
kill_status_reader=$STARTED_PID
bash "$WORK/$kill_label-build.sh" >"$WORK/$kill_label.out" 2>"$WORK/$kill_label.err" &
kill_builder=$!
owned_add "$kill_builder"
deadline=$((SECONDS + trace_runner_timeout))

if ! wait_for_file_until "$kill_marker" "$deadline"; then
  hung "$kill_builder" "DR159-TRACE-KILL-IGNORES-TERM: builder did not reach the post-close observer before the hang failsafe"
fi
ok_case
if owned_running "$kill_builder"; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: builder exited before the observer released its blocked result append"
fi
kill_descriptors_closed=yes
ok_case
if [ -L "/proc/$kill_builder/fd/8" ]; then
  bad "DR159-TRACE-KILL-IGNORES-TERM: builder fd 8 is still open after the finalizer's close"
  kill_descriptors_closed=no
fi
ok_case
if [ -L "/proc/$kill_builder/fd/9" ]; then
  bad "DR159-TRACE-KILL-IGNORES-TERM: builder fd 9 is still open after the finalizer's close"
  kill_descriptors_closed=no
fi
: >"$kill_go_pid"
: >"$kill_go_status"
kill_writer_left_running=no
kill_writer_pid=$(awk -F '\t' '$1 == "START" { print $2; exit }' "$start_marker" 2>/dev/null)
if [[ $kill_writer_pid =~ ^[1-9][0-9]*$ ]] && process_running "$kill_writer_pid"; then
  kill_writer_left_running=yes
  owned_add "$kill_writer_pid"
  owned_stop "$kill_writer_pid"
fi

deadline=$((SECONDS + trace_runner_timeout))
if [ "$kill_descriptors_closed" = yes ]; then
  if owned_wait_until "$kill_pid_reader" "$deadline"; then
    kill_pid_rc=$WAITED_RC
  else
    hung "$kill_pid_reader" "DR159-TRACE-KILL-IGNORES-TERM: fd 8 reader did not finish before the hang failsafe"
  fi
  if owned_wait_until "$kill_status_reader" "$deadline"; then
    kill_status_rc=$WAITED_RC
  else
    hung "$kill_status_reader" "DR159-TRACE-KILL-IGNORES-TERM: fd 9 reader did not finish before the hang failsafe"
  fi
else
  owned_stop "$kill_pid_reader"
  owned_stop "$kill_status_reader"
  kill_pid_rc=1
  kill_status_rc=1
fi

ok_case
if [ "$kill_pid_rc" -eq 0 ] && reader_has_eof "$kill_pid_read"; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: fd 8 did not reach EOF (reader rc=$kill_pid_rc)"
fi
ok_case
if [ "$kill_status_rc" -eq 0 ] && reader_has_eof "$kill_status_read"; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: fd 9 did not reach EOF (reader rc=$kill_status_rc)"
fi
start_reader "$kill_report" "$kill_report_read" - - -
kill_report_reader=$STARTED_PID
deadline=$((SECONDS + trace_runner_timeout))
if owned_wait_until "$kill_builder" "$deadline"; then
  kill_builder_rc=$WAITED_RC
else
  hung "$kill_builder" "DR159-TRACE-KILL-IGNORES-TERM: builder did not finish before the hang failsafe"
fi
if owned_wait_until "$kill_report_reader" "$deadline"; then
  kill_report_rc=$WAITED_RC
else
  hung "$kill_report_reader" "DR159-TRACE-KILL-IGNORES-TERM: result reader did not finish before the hang failsafe"
fi
exec 6>&-

ok_case
if [ "$kill_builder_rc" = 1 ]; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: rc=$kill_builder_rc, want 1 after an incomplete KILL drain"
fi
ok_case
if [ "$kill_report_rc" -eq 0 ] && reader_has_eof "$kill_report_read"; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: the delayed result reader did not finish"
fi
ok_case
recorded_trace_rc=$(awk -F '\t' '
  $2 ~ /^DR-BUILD-TRACE signal=none drain=incomplete trace_rc=[0-9]+$/ {
    value=$2
    sub(/^DR-BUILD-TRACE signal=none drain=incomplete trace_rc=/, "", value)
    print value
  }
' "$kill_report_read" | tail -n 1)
trace_record_ok=no
if [ "$recorded_trace_rc" = 137 ]; then
  trace_record_ok=yes
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: the log records trace_rc='${recorded_trace_rc:-unknown}', want 137"
fi

reported_writer=$(awk -F '\t' '$1 == "START" { print $2; exit }' "$start_marker" 2>/dev/null)
term_pid=$(awk -F '\t' '$1 == "TERM" { print $2; exit }' "$term_marker" 2>/dev/null)
term_observed=no
[ -z "$term_pid" ] || term_observed=yes
ok_case
if [[ $reported_writer =~ ^[1-9][0-9]*$ && $reported_writer = "$term_pid" ]]; then
  :
else
  bad "DR159-TRACE-KILL-IGNORES-TERM: TERM did not reach the exact reported writer PID (reported='$reported_writer' term='$term_pid')"
fi
exit_trap=no
ok_case
if [ "$kill_writer_left_running" = yes ]; then
  bad "DR159-TRACE-KILL-IGNORES-TERM: the finalizer left the TERM-ignoring writer running after its post-close observer"
elif [ -s "$exit_marker" ]; then
  exit_trap=yes
  bad "DR159-TRACE-KILL-IGNORES-TERM: the TERM-ignoring writer ran an EXIT trap, so it was not KILLed"
else
  :
fi

echo "DR159-TRACE-KILL-IGNORES-TERM: writer=$reported_writer TERM-observed=$term_observed EXIT-trap=$exit_trap recorded_trace_rc=${recorded_trace_rc:-unknown} log137=$trace_record_ok"
if [ "$fail" -ne 0 ]; then
  echo "--- DR159 $kill_label diagnostics ---"
  echo "builder rc=$kill_builder_rc pid_reader_rc=$kill_pid_rc status_reader_rc=$kill_status_rc report_reader_rc=$kill_report_rc"
  echo "report: $(tr '\n' ' ' <"$kill_report_read" 2>/dev/null)"
  echo "stderr: $(tr '\n' ' ' <"$WORK/$kill_label.err" 2>/dev/null)"
  echo "fd8: $(tr '\n' ' ' <"$kill_pid_read" 2>/dev/null)"
  echo "fd9: $(tr '\n' ' ' <"$kill_status_read" 2>/dev/null)"
  if [ -s "$start_marker" ]; then
    echo "start: $(tr '\n' ' ' <"$start_marker")"
  else
    echo "start: <absent>"
  fi
  if [ -s "$term_marker" ]; then
    echo "term: $(tr '\n' ' ' <"$term_marker")"
  else
    echo "term: <absent>"
  fi
  if [ -s "$exit_marker" ]; then
    echo "exit: $(tr '\n' ' ' <"$exit_marker")"
  else
    echo "exit: <absent>"
  fi
fi
[ "$fail" = 0 ] && echo "test-dr159-trace-writer: OK ($cases cases)"
exit "$fail"
