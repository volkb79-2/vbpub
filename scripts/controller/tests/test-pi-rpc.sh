#!/usr/bin/env bash
set -uo pipefail
# The pi RPC transport and the run-control channel (P-plat-3B(a)).
#
# A deterministic fake `pi` is the peer: it logs every argv element, env fact and
# protocol record it reads, and answers per FAKE_RPC_SCENARIO. No case depends on
# wall-clock time or on host load: a run is "still live" when the driver's
# `<run>.ctl/open` marker exists, which happens only after pi accepted the prompt
# and before pi settled, and the run stays open until the check's own command
# (or its `abort`) ends it. The two cases that must queue a command INSIDE a
# compaction cycle hold the resume prompt behind a marker file.
#
# What this proves is argv- and record-level. What it cannot prove is a live pi:
# that is named in the package report.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CONTROLLER_OD_STATE CONTROLLER_RUN_FORCE CONTROLLER_RUN_TOKEN
unset CONTROLLER_GATE_LOCK CONTROLLER_GATE2_LOCK CONTROLLER_GATE_LOCK_DIR
unset PI_ROUTE PI_MODEL PI_THINKING PI_SESSION_DIR PI_RUN_MODE PI_EXTRA_ARGS
unset PI_TRANSPORT PI_RUN_CTL_FROM PI_LIVE PI_EMPTY_RETRY_LIMIT PI_REPORT
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2 BASH_ENV ENV PI_CODING_AGENT_DIR
unset FAKE_PIDNS_WRAPPER_RC
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PI_IMPL_SOURCE=${PI_IMPL_SCRIPT:-$SCRIPT_DIR/../pi-impl.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-pi-rpc-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

# The two files this package adds beside pi-impl.sh. Without them the transport
# under test does not exist at all, so say that once instead of failing every
# case for a confusing reason.
for required in pi-rpc-driver.py pi-run-ctl.sh; do
  [[ -r $SCRIPT_DIR/../$required ]] || fail "missing $required beside pi-impl.sh (P-plat-3B(a) adds it)"
done
if [[ ${PI_IMPL_SCRIPT+x} ]]; then
  [[ -f $PI_IMPL_SOURCE && -r $PI_IMPL_SOURCE ]] \
    || fail "unreadable override PI_IMPL_SCRIPT: $PI_IMPL_SOURCE"
fi

HOME_ROOT=$ROOT/home
CONTROLLER_ROOT=$ROOT/controller
WORKTREE=$ROOT/worktree
PROMPT=$ROOT/brief.md
STATE=$ROOT/opendesign-state.json
RUNS=$CONTROLLER_ROOT/runs
ARGV0_LOG=$ROOT/pi-argv0.log
ARGV_LINE_LOG=$ROOT/pi-argv.log
STDIN_LOG=$ROOT/pi-stdin.log
ENV_LOG=$ROOT/pi-env.log
UI_LOG=$ROOT/pi-ui.log
TEST_CONTROLLER=$ROOT/controller-source
PI_IMPL_SOURCE_DIR=$(cd -- "$(dirname -- "$PI_IMPL_SOURCE")" && pwd -P)
mkdir -p "$TEST_CONTROLLER" "$HOME_ROOT" "$ROOT/bin" "$CONTROLLER_ROOT" "$WORKTREE"
: > "$ARGV0_LOG"
: > "$ARGV_LINE_LOG"
: > "$STDIN_LOG"
: > "$ENV_LOG"
: > "$UI_LOG"

# The wrapper resolves the shims, the prompt rules, the extensions and the
# driver BESIDE itself, so a copied source directory is the unit under test.
for sibling in lib.sh pi-live.py opendesign-accounts.py pi-review-argv pi-rpc-driver.py pi-run-ctl.sh \
  continue-empty-completion.md implementer-prompt-rules.md implementer-yield-block.md \
  review-prompt-rules.md pi-pidns-extension.js pi-ctx-extension.js context-policy.json; do
  if [[ -e $PI_IMPL_SOURCE_DIR/$sibling ]]; then
    cp -a -- "$PI_IMPL_SOURCE_DIR/$sibling" "$TEST_CONTROLLER/$sibling"
  else
    cp -a -- "$SCRIPT_DIR/../$sibling" "$TEST_CONTROLLER/$sibling"
  fi
done
if [[ -d $PI_IMPL_SOURCE_DIR/pi-shims ]]; then
  cp -a -- "$PI_IMPL_SOURCE_DIR/pi-shims" "$TEST_CONTROLLER/pi-shims"
else
  cp -a -- "$SCRIPT_DIR/../pi-shims" "$TEST_CONTROLLER/pi-shims"
fi
cp -a -- "$PI_IMPL_SOURCE" "$TEST_CONTROLLER/pi-impl.sh"
SRC=$TEST_CONTROLLER/pi-impl.sh
CTL=$TEST_CONTROLLER/pi-run-ctl.sh
SHIM_DIR=$TEST_CONTROLLER/pi-shims
cat > "$TEST_CONTROLLER/pi-pidns-bash" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
[[ $# == 2 && $1 == -c && $2 == true ]] || exit 91
exit "${FAKE_PIDNS_WRAPPER_RC:-0}"
SH
chmod 0755 "$TEST_CONTROLLER/pi-pidns-bash"

printf 'brief\n' > "$PROMPT"
git -C "$WORKTREE" init -q
git -C "$WORKTREE" config user.name test
git -C "$WORKTREE" config user.email test@example.invalid
printf 'baseline\n' > "$WORKTREE/baseline.txt"
git -C "$WORKTREE" add baseline.txt
git -C "$WORKTREE" commit -qm baseline
git -C "$WORKTREE" update-ref refs/remotes/origin/main HEAD
printf 'task\n' > "$WORKTREE/task.txt"
git -C "$WORKTREE" add task.txt
git -C "$WORKTREE" commit -qm task
cat > "$CONTROLLER_ROOT/controller.local.env" <<'ENV'
PI_ROUTE="deepseek-pi-volker"
PI_MODEL="deepseek-v4.1-flash-eco"
PI_THINKING="high"
ENV
cat > "$HOME_ROOT/.env.ai" <<'ENV'
export OPENDESIGN_API_KEY_VOLKER=test-key
export OPENDESIGN_API_KEY_GITHUB2=test-key
ENV

# --- the fake pi --------------------------------------------------------------
# One record per stdin line, answered per scenario. `answer_prompt` and
# `answer_resume` are the check's sync points: the fake holds a response behind
# a marker file the check creates, so an ordering claim is an event, not a race.
cat > "$ROOT/bin/pi" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
printf 'INVOCATION\0' >> "${FAKE_RPC_ARGV0_LOG:?}"
for arg in "$@"; do printf '%s\0' "$arg" >> "${FAKE_RPC_ARGV0_LOG:?}"; done
printf '%s\n' "$*" >> "${FAKE_RPC_ARGV_LINE_LOG:?}"
printf 'PATH=%s\n' "${PATH-}" >> "${FAKE_RPC_ENV_LOG:?}"
scenario=${FAKE_RPC_SCENARIO:-success}
session_id=${FAKE_RPC_SESSION_ID:-fake-rpc-session}
final_text=${FAKE_RPC_FINAL_TEXT:-Completed the RPC fixture task.}
stdin_log=${FAKE_RPC_STDIN_LOG:?}
counter=${FAKE_RPC_COUNTER:-}
invocation=1
if [[ -n $counter ]]; then
  if [[ -f $counter ]]; then invocation=$(( $(cat "$counter") + 1 )); fi
  printf '%s' "$invocation" > "$counter"
fi
emit() { printf '%s\n' "$1"; }
reply() { # id command success [raw json fields]
  local rid=$1 command=$2 success=$3 extra=${4-}
  if [[ -n $extra ]]; then
    printf '{"type":"response","id":"%s","command":"%s","success":%s,%s}\n' "$rid" "$command" "$success" "$extra"
  else
    printf '{"type":"response","id":"%s","command":"%s","success":%s}\n' "$rid" "$command" "$success"
  fi
}
state_data() {
  local extra=${1-}
  printf '{"sessionId":"%s","isStreaming":true,"isCompacting":false,"messageCount":3,"pendingMessageCount":0,"thinkingLevel":"high","sessionFile":"/fake/session.jsonl","model":{"provider":"opendesign_volker","id":"deepseek-v4.1-flash-eco"%s}}' "$session_id" "$extra"
}
stats_data() {
  printf '{"sessionId":"%s","sessionFile":"/fake/session.jsonl","userMessages":1,"assistantMessages":1,"toolCalls":2,"totalMessages":4,"tokens":{"total":7},"contextUsage":{"tokens":1234,"contextWindow":200000,"percent":1}}' "$session_id"
}
emit_success_end() {
  printf '{"type":"message_end","message":{"role":"assistant","content":[{"type":"text","text":"%s"}],"stopReason":"stop","usage":{"input":1,"output":1,"cacheRead":0,"cacheWrite":0,"totalTokens":2}}}\n' "$final_text"
  emit '{"type":"agent_end"}'
  emit '{"type":"agent_settled","aborted":false}'
}
emit_empty_end() {
  emit '{"type":"message_end","message":{"role":"assistant","content":[],"stopReason":"stop","usage":{"input":1,"output":1,"cacheRead":0,"cacheWrite":0,"totalTokens":2}}}'
  emit '{"type":"agent_end"}'
  emit '{"type":"agent_settled","aborted":false}'
}
emit_steer_delivery() { # $1 = the steer request id (ctl-<inbox id>)
  printf '{"type":"message_start","message":{"role":"user","content":[{"type":"text","text":"[controller note | from tester | 2026-01-01T00:00:00Z | id %s]"}]}}\n' "${1#ctl-}"
}
wait_marker() { # $1 marker path
  local path=$1 tries=0
  while [[ ! -e $path ]]; do
    sleep 0.05
    tries=$((tries + 1))
    (( tries < 1200 )) || { printf 'fake pi: marker never appeared: %s\n' "$path" >&2; exit 92; }
  done
}
steer_count=0
pending_compact_id=''
while IFS= read -r line; do
  printf '%s\n' "$line" >> "$stdin_log"
  rid=$(printf '%s' "$line" | sed -n 's/^{"id":"\([^"]*\)".*/\1/p')
  rtype=$(printf '%s' "$line" | sed -n 's/^{"id":"[^"]*","type":"\([^"]*\)".*/\1/p')
  [[ -n $rtype ]] || rtype=$(printf '%s' "$line" | sed -n 's/^{"type":"\([^"]*\)".*/\1/p')
  case $rtype in
    get_state)
      reply "$rid" get_state true "\"data\":$(state_data "${FAKE_RPC_MODEL_EXTRA-}")"
      ;;
    get_session_stats)
      reply "$rid" get_session_stats true "\"data\":$(stats_data)"
      ;;
    extension_ui_response)
      printf '%s\n' "$line" >> "${FAKE_RPC_UI_LOG:?}"
      ;;
    clear_queue)
      if [[ $scenario == steer-then-abort ]]; then
        reply "$rid" clear_queue true '"data":{"steering":["undelivered queued text"],"followUp":[]}'
      else
        reply "$rid" clear_queue true '"data":{"steering":[],"followUp":[]}'
      fi
      ;;
    abort)
      reply "$rid" abort true
      if [[ -n $pending_compact_id ]]; then
        reply "$pending_compact_id" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
        pending_compact_id=''
      fi
      emit '{"type":"agent_settled","aborted":true}'
      # An abort ends the low-level run; pi then stops serving commands.
      exit "${FAKE_RPC_RC:-0}"
      ;;
    steer)
      if [[ $scenario == ignore ]]; then
        continue      # a command the check lets time out: never answered
      fi
      steer_count=$((steer_count + 1))
      reply "$rid" steer true '"data":{"disposition":"queued"}'
      case $scenario in
        steer-then-abort)
          if (( steer_count == 1 )); then emit_steer_delivery "$rid"; fi
          ;;
        compact-steer)
          emit_steer_delivery "$rid"
          emit_success_end
          ;;
        steer)
          emit_steer_delivery "$rid"
          emit_success_end
          ;;
      esac
      ;;
    compact)
      case $scenario in
        compact-abort)
          emit '{"type":"agent_settled","aborted":true}'
          pending_compact_id=$rid
          ;;
        compact-steer)
          emit '{"type":"agent_settled","aborted":true}'
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          [[ -z ${FAKE_RPC_COMPACT_MARKER:-} ]] || : > "$FAKE_RPC_COMPACT_MARKER"
          ;;
        compact-fail)
          emit '{"type":"agent_settled","aborted":true}'
          reply "$rid" compact false '"error":"boom"'
          ;;
        *)
          emit '{"type":"agent_settled","aborted":true}'
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          ;;
      esac
      ;;
    prompt)
      if [[ -n ${FAKE_RPC_PROMPT_SEEN:-} ]]; then : > "$FAKE_RPC_PROMPT_SEEN"; fi
      if [[ $rid == drv-resume-* ]]; then
        if [[ -n ${FAKE_RPC_HOLD_RESUME:-} ]]; then wait_marker "$FAKE_RPC_HOLD_RESUME"; fi
        reply "$rid" prompt true '"data":{"disposition":"started"}'
        # The compaction cycle ends here: a run resumed after it settles next.
        # The compact-steer case settles through its own steer instead.
        [[ $scenario == compact-steer ]] || emit_success_end
      else
        case $scenario in
          reject-prompt) reply "$rid" prompt false ;;
          handled-prompt) reply "$rid" prompt true '"data":{"disposition":"handled"}' ;;
          exit-early)
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            exit "${FAKE_RPC_RC:-0}"
            ;;
          sequence)
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            fixture=''
            if [[ -n ${FAKE_RPC_SEQUENCE_FILE:-} && -r $FAKE_RPC_SEQUENCE_FILE ]]; then
              fixture=$(sed -n "${invocation}p" "$FAKE_RPC_SEQUENCE_FILE")
            fi
            case $fixture in
              empty) emit_empty_end ;;
              *) emit_success_end ;;
            esac
            ;;
          dialog)
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            emit '{"type":"extension_ui_request","id":"ui-notify-1","method":"notify","message":"hello"}'
            emit '{"type":"extension_ui_request","id":"ui-select-1","method":"select","title":"pick","options":["a","b"]}'
            emit_success_end
            ;;
          success | review | secrets)
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            emit_success_end
            ;;
          *)
            # Driven by a control command: the run stays open until that command
            # (or the check's closing abort) settles it.
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            ;;
        esac
      fi
      ;;
    *) : ;;
  esac
done
exit "${FAKE_RPC_RC:-0}"
SH
chmod 0755 "$ROOT/bin/pi"

# --- helpers ------------------------------------------------------------------
contains() { # $1 file, $2 needle, $3 description
  if ! grep -qF -- "$2" "$1"; then
    printf -- '--- %s (no match for %s) ---\n' "${1#"$ROOT"/}" "$2" >&2
    head -c 4000 -- "$1" >&2 || :
    printf '\n' >&2
    fail "$3"
  fi
}
absent() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2 in ${1#"$ROOT"/})"; }

TRANSPORT_ENV=(PI_TRANSPORT=rpc)
while_launch() { # $1 = run, $2 = scenario, rest = extra env assignments
  local run=$1 scenario=$2
  shift 2
  env "${TRANSPORT_ENV[@]}" "$@" PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_OD_STATE="$STATE" \
    PI_LIVE=0 \
    FAKE_RPC_SCENARIO="$scenario" FAKE_RPC_SESSION_ID="$run-session" \
    FAKE_RPC_ARGV0_LOG="$ARGV0_LOG" FAKE_RPC_ARGV_LINE_LOG="$ARGV_LINE_LOG" \
    FAKE_RPC_STDIN_LOG="$STDIN_LOG" FAKE_RPC_ENV_LOG="$ENV_LOG" FAKE_RPC_UI_LOG="$UI_LOG" \
    FAKE_RPC_COUNTER="$ROOT/$run.counter" FAKE_RPC_SEQUENCE_FILE="$ROOT/$run.sequence" \
    FAKE_RPC_PROMPT_SEEN="$ROOT/$run.prompt-seen" \
    FAKE_RPC_HOLD_RESUME="${HOLD_RESUME_MARKER:-}" \
    FAKE_RPC_COMPACT_MARKER="$ROOT/$run.compact-replied" \
    "$SRC" "$WORKTREE" "$PROMPT" "$run" > "$ROOT/$run.launch.log" 2>&1 < /dev/null
}
LAUNCH_PID=''
start_bg() { while_launch "$@" & LAUNCH_PID=$!; }
wait_bg() { # $1 run, $2 expected exit status
  local run=$1 expected=$2 rc=0
  wait "$LAUNCH_PID" || rc=$?
  if [[ $rc != "$expected" ]]; then
    cat "$ROOT/$run.launch.log" >&2
    fail "$run exited $rc, expected $expected"
  fi
}
wait_for_path() { # $1 path, $2 description
  local path=$1 what=$2 tries=0
  while [[ ! -e $path ]]; do
    tries=$((tries + 1))
    if (( tries >= 240 )); then
      # A driver that failed before the marker appeared leaves its reason in the
      # launch log, the run's stderr, its stream and its completion marker: print
      # them, so a failing lane names the cause and not the wait.
      printf 'DIAG records in %s\n' "$RUNS" >&2
      ls -la -- "$RUNS" >&2 || :
      for log in "$ROOT"/*.launch.log; do
        [[ -s $log ]] || continue
        printf -- '--- %s ---\n' "${log#"$ROOT"/}" >&2
        tail -n 40 -- "$log" >&2
      done
      for err in "$RUNS"/*.err; do
        [[ -s $err ]] || continue
        printf -- '--- %s ---\n' "${err#"$RUNS"/}" >&2
        tail -n 40 -- "$err" >&2
      done
      for stream in "$RUNS"/*.jsonl; do
        [[ -s $stream ]] || continue
        printf -- '--- %s ---\n' "${stream#"$RUNS"/}" >&2
        head -c 600 -- "$stream" >&2
        printf '\n' >&2
      done
      for done_file in "$RUNS"/*.done; do
        [[ -s $done_file ]] || continue
        printf -- '--- %s ---\n' "${done_file#"$RUNS"/}" >&2
        cat -- "$done_file" >&2
      done
      fail "timed out waiting for $what ($path)"
    fi
    sleep 0.05
  done
}
# A live run: pi accepted the prompt and has not settled yet.
wait_open() { wait_for_path "$RUNS/$1.ctl/open" "the control directory of $1 to open"; }

STDIN_BASE=1
stdin_mark() { STDIN_BASE=$(( $(wc -l < "$STDIN_LOG") + 1 )); }
stdin_window() { tail -n "+$STDIN_BASE" "$STDIN_LOG"; }

argv_elements() { # fills ARGV with the LAST invocation's argv elements
  local i last=-1
  local -a all=()
  [[ -s $ARGV0_LOG ]] || fail 'pi never ran (no argv log)'
  mapfile -d '' -t all < "$ARGV0_LOG"
  for (( i = 0; i < ${#all[@]}; i++ )); do [[ ${all[i]} == INVOCATION ]] && last=$i; done
  (( last >= 0 )) || fail 'argv log has no invocation boundary'
  ARGV=("${all[@]:last+1}")
}
argv_has() {
  local element
  argv_elements
  for element in "${ARGV[@]}"; do [[ $element == "$1" ]] && return 0; done
  fail "$2 (argv: ${ARGV[*]})"
}
argv_has_pair() {
  local i
  argv_elements
  for (( i = 0; i + 1 < ${#ARGV[@]}; i++ )); do
    [[ ${ARGV[i]} == "$1" && ${ARGV[i+1]} == "$2" ]] && return 0
  done
  fail "$3 (argv: ${ARGV[*]})"
}
argv_absent() {
  local element
  argv_elements
  for element in "${ARGV[@]}"; do [[ $element == "$1" ]] && fail "$2 (argv: ${ARGV[*]})"; done
  return 0
}
# The transport-independent part of an rpc argv: `--mode rpc` replaces
# `-p --mode json` and NOTHING else moves.
assert_rpc_base() { # $1 prefix
  local prefix=$1
  argv_has_pair --mode rpc "$prefix: --mode rpc is not one argv pair"
  argv_absent -p "$prefix: the print-mode flag survived into rpc mode"
  argv_absent --print "$prefix: --print survived into rpc mode"
  argv_has_pair --session-dir "$HOME_ROOT/.pi/agent/sessions" "$prefix: the session dir is not the caller's"
  contains "$ENV_LOG" "PATH=$SHIM_DIR" "$prefix: the shim directory is not first on the agent PATH"
}
assert_implementer_extensions() { # $1 prefix
  local prefix=$1
  argv_has --no-extensions "$prefix: --no-extensions is missing"
  argv_has_pair -e "$TEST_CONTROLLER/pi-pidns-extension.js" "$prefix: the pidns extension is not selected"
  argv_has_pair -e "$TEST_CONTROLLER/pi-ctx-extension.js" "$prefix: the context extension is not selected"
}

CTL_OUT=''
ctl_cmd() { # $1 out file, rest: pi-run-ctl.sh arguments
  local out=$1 status=0
  shift
  CTL_OUT=$out
  env PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$CTL" "$@" > "$out" 2>&1 || status=$?
  if (( status != 0 )); then
    # A failing control command must name its own reason: the caller's `fail`
    # then reports WHAT failed instead of only the exit status.
    printf -- '--- %s (exit %s) ---\n' "${out#"$ROOT"/}" "$status" >&2
    cat -- "$out" >&2 || :
  fi
  return "$status"
}
done_outcome() { # $1 run: prints the OUTCOME word of its .done marker
  local line
  IFS= read -r line < "$RUNS/$1.done" || fail "$1 has no .done marker"
  case $line in
    EXIT=[0-9]*' OUTCOME='*) printf '%s' "${line#*OUTCOME=}" ;;
    *) fail "$1 has a malformed .done marker: $line" ;;
  esac
}

# --- 1. an implementer run over rpc, start to finish -------------------------
stdin_mark
run=success-rpc
start_bg "$run" success
wait_bg "$run" 0
argv_elements
assert_rpc_base 'implementer success'
assert_implementer_extensions 'implementer success'
argv_has_pair --model 'opendesign_volker/deepseek-v4.1-flash-eco' 'implementer success: the model is not selected'
argv_has_pair --thinking high 'implementer success: the thinking level is not selected'
for element in "${ARGV[@]}"; do
  [[ $element != *'pi-rpc-driver.py'* ]] || fail 'implementer success: the driver reached pi as an argv element'
done
stdin_window > "$ROOT/$run.stdin"
head -n 1 "$RUNS/$run.jsonl" > "$ROOT/$run.first"
contains "$ROOT/$run.first" '"type":"session"' 'implementer success: the first stream record is not the session header'
contains "$ROOT/$run.first" "\"id\":\"$run-session\"" 'implementer success: the session header does not carry the pi session id'
contains "$ROOT/$run.first" '"source":"pi-rpc-driver"' 'implementer success: the session header does not name its source'
contains "$ROOT/$run.first" '"cwd":' 'implementer success: the session header records no cwd'
contains "$ROOT/$run.stdin" '"type":"prompt","message":"brief' 'implementer success: the prompt did not arrive as a prompt command with the brief'
contains "$ROOT/$run.stdin" 'Voluntary yield (experiment E-021, block v4)' 'implementer success: the prompt carries no yield block'
contains "$ROOT/$run.stdin" "YIELD run=$run gauge=" 'implementer success: the yield block is not rendered for this run'
contains "$ROOT/$run.stdin" "$(head -n 1 "$SCRIPT_DIR/../implementer-prompt-rules.md" | cut -c1-80)" \
  'implementer success: the prompt carries no implementer rule paragraph'
contains "$ROOT/$run.launch.log" "pi-run-ctl.sh $run" 'implementer success: no stderr line names the control command'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "implementer success: outcome is $(done_outcome "$run"), expected SUCCESS"
[[ -f $RUNS/$run.control.jsonl ]] || fail 'implementer success: no control journal was written'
[[ -f $RUNS/$run.ctl/lock ]] || fail 'implementer success: the control lock file is missing'
[[ -d $RUNS/$run.ctl/inbox && -d $RUNS/$run.ctl/results ]] || fail 'implementer success: the inbox or results directory is missing'
[[ ! -e $RUNS/$run.ctl/open ]] || fail 'implementer success: the open marker survived a settled run'
[[ $( < "$RUNS/$run.last.txt") == 'Completed the RPC fixture task.' ]] \
  || fail 'implementer success: .last.txt does not hold the final assistant text'

# --- 2. review mode ----------------------------------------------------------
stdin_mark
run=review-rpc
mapfile -t review_tokens < "$SCRIPT_DIR/../pi-review-argv"
start_bg "$run" review PI_RUN_MODE=review
wait_bg "$run" 0
argv_elements
assert_rpc_base 'review'
argv_absent -e 'review: an -e extension flag reached the review argv'
for token in "${review_tokens[@]}"; do argv_has "$token" "review: review argv token '$token' is missing"; done
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" "$(head -n 1 "$SCRIPT_DIR/../review-prompt-rules.md" | cut -c1-80)" \
  'review: the prompt carries no review rule paragraph'
absent "$ROOT/$run.stdin" 'Voluntary yield (experiment E-021' 'review: a review prompt carries the implementer yield block'

# --- 3. state responses never leak the model headers -------------------------
stdin_mark
run=secrets-rpc
sentinel='FAKE-SENTINEL-RPC-7011'
start_bg "$run" secrets FAKE_RPC_MODEL_EXTRA=',"headers":{"x-api-key":"'"$sentinel"'"}'
wait_bg "$run" 0
absent "$RUNS/$run.jsonl" "$sentinel" 'secrets: the get_state sentinel reached the run stream'
absent "$RUNS/$run.err" "$sentinel" 'secrets: the get_state sentinel reached stderr'
absent "$RUNS/$run.control.jsonl" "$sentinel" 'secrets: the get_state sentinel reached the control journal'
contains "$RUNS/$run.jsonl" '"isStreaming"' 'secrets: the whitelisted state facts are missing from the stream'
contains "$RUNS/$run.jsonl" '"sessionId"' 'secrets: the whitelisted session id is missing from the stream'
absent "$RUNS/$run.jsonl" '"sessionFile"' 'secrets: a non-whitelisted state field reached the stream'

# --- 4. the prompt response decides the start ---------------------------------
stdin_mark
run=reject-rpc
rc=0
while_launch "$run" reject-prompt || rc=$?
(( rc != 0 )) || fail 'reject: a rejected prompt launched a successful run'
contains "$RUNS/$run.done" 'OUTCOME=ERROR' 'reject: a rejected prompt is not an ERROR'
contains "$RUNS/$run.err" 'prompt' 'reject: stderr does not name the rejected prompt'
[[ ! -e $RUNS/$run.ctl/open ]] || fail 'reject: a rejected prompt created the open marker'

run=handled-rpc
rc=0
while_launch "$run" handled-prompt || rc=$?
(( rc != 0 )) || fail 'handled: a "handled" prompt launched a successful run'
contains "$RUNS/$run.done" 'OUTCOME=ERROR' 'handled: a handled prompt is not an ERROR'

run=exit-early-rpc
rc=0
while_launch "$run" exit-early || rc=$?
(( rc != 0 )) || fail 'exit-early: a child that exited before settling produced a success'
contains "$RUNS/$run.done" 'OUTCOME=ERROR' 'exit-early: a dead child is not an ERROR'

# An empty completion continues the SAME session in a second child, appending
# to the run stream: the transport must not change that contract.
stdin_mark
run=sequence-rpc
printf 'empty\nsuccess\n' > "$ROOT/$run.sequence"
start_bg "$run" sequence
wait_bg "$run" 0
argv_elements
argv_has_pair --session "$run-session" 'sequence: the continuation does not resume the recorded session'
[[ $(grep -c -F -- 'INVOCATION' "$ARGV0_LOG") -ge 2 ]] || fail 'sequence: the continuation did not start a second child'
[[ $(grep -c -F -- '"source":"pi-rpc-driver"' "$RUNS/$run.jsonl") == 2 ]] \
  || fail 'sequence: the continuation did not append a second session header to the run stream'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "sequence: outcome is $(done_outcome "$run"), expected SUCCESS"
contains "$RUNS/$run.done" 'RETRIES=1' 'sequence: the continuation was not recorded'

# --- 5. control through pi-run-ctl.sh ----------------------------------------
stdin_mark
run=ctl-steer
start_bg "$run" steer
wait_open "$run"
ctl_cmd "$ROOT/$run.steer.out" --from tester "$run" steer 'check the failing test first' \
  || fail 'steer: pi-run-ctl.sh steer failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"queued"' 'steer: the result is not queued'
contains "$CTL_OUT" '"ok":true' 'steer: the result is not ok'
contains "$ROOT/$run.stdin" '"type":"steer"' 'steer: the steer command did not reach pi'
contains "$ROOT/$run.stdin" 'check the failing test first' 'steer: the note text is not delivered to pi'
contains "$ROOT/$run.stdin" '[controller note | from tester' 'steer: the note carries no controller-note label'
contains "$RUNS/$run.control.jsonl" '"action":"steer"' 'steer: the control journal has no steer record'
contains "$RUNS/$run.control.jsonl" '"phase":"delivered"' 'steer: the journal never recorded the delivery'
absent "$RUNS/$run.control.jsonl" '"phase":"undelivered"' 'steer: a delivered steer was reported undelivered'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "steer: outcome is $(done_outcome "$run"), expected SUCCESS"

stdin_mark
run=ctl-abort
start_bg "$run" steer-then-abort
wait_open "$run"
ctl_cmd "$ROOT/$run.steer1.out" --from tester "$run" steer 'first note' \
  || fail 'abort: the first steer failed'
ctl_cmd "$ROOT/$run.steer2.out" --from tester "$run" steer 'never delivered' \
  || fail 'abort: the second steer failed'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'abort: pi-run-ctl.sh abort failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"done"' 'abort: the abort result is not done'
clear_line=$(grep -n -F -- '"type":"clear_queue"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
abort_line=$(grep -n -F -- '"type":"abort"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
[[ -n $clear_line && -n $abort_line ]] || fail 'abort: clear_queue and abort are not both sent'
(( clear_line < abort_line )) || fail 'abort: abort was sent before clear_queue'
contains "$RUNS/$run.control.jsonl" '"phase":"undelivered"' 'abort: a queued steer was not reported undelivered'
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "abort: outcome is $(done_outcome "$run"), expected INCOMPLETE"

stdin_mark
run=ctl-state
start_bg "$run" wait
wait_open "$run"
ctl_cmd "$ROOT/$run.state.out" --from tester "$run" state || fail 'state: pi-run-ctl.sh state failed'
contains "$CTL_OUT" '"status":"done"' 'state: the state result is not done'
contains "$CTL_OUT" '"sessionId"' 'state: the result carries no session id'
contains "$CTL_OUT" '"provider":"opendesign_volker"' 'state: the result carries no model provider'
contains "$CTL_OUT" '"messageCount"' 'state: the result carries no message count'
contains "$CTL_OUT" '"toolCalls"' 'state: the result carries no tool-call count'
absent "$CTL_OUT" '"sessionFile"' 'state: a non-whitelisted state field reached the result'
absent "$CTL_OUT" 'headers' 'state: the model headers reached the result'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'state: the closing abort failed'
wait_bg "$run" 0
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "state: outcome is $(done_outcome "$run"), expected INCOMPLETE"

stdin_mark
run=ctl-compact
start_bg "$run" compact
wait_open "$run"
ctl_cmd "$ROOT/$run.compact.out" --from tester "$run" compact 'focus on the open tests' \
  || fail 'compact: pi-run-ctl.sh compact failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"done"' 'compact: the compact result is not done'
contains "$ROOT/$run.stdin" ',"customInstructions":"focus on the open tests"' \
  'compact: the custom instructions did not reach pi'
contains "$ROOT/$run.stdin" '"id":"drv-resume-1","type":"prompt"' 'compact: no resume prompt was sent'
contains "$ROOT/$run.stdin" 'compaction succeeded' 'compact: the resume prompt does not report the compaction'
contains "$ROOT/$run.stdin" 'Continue the task.' 'compact: the resume prompt does not ask for continuation'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact: outcome is $(done_outcome "$run"), expected SUCCESS"

stdin_mark
run=ctl-compact-fail
start_bg "$run" compact-fail
wait_open "$run"
# A FAILED compaction is still a answered command: the result says status done
# with detail 'compaction failed: ...' and ok false (that is why this one exits
# 3), and the run is resumed anyway -- losing the compaction is not a reason to
# lose the work.
rc=0
ctl_cmd "$ROOT/$run.compact.out" --from tester "$run" compact || rc=$?
[[ $rc == 3 ]] || fail "compact-fail: send exited $rc, expected 3 for a failed compaction"
contains "$CTL_OUT" '"status":"done"' 'compact-fail: the result is not done'
contains "$CTL_OUT" '"detail":"compaction failed: boom"' 'compact-fail: the result does not report the failure'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" '"id":"drv-resume-1","type":"prompt"' 'compact-fail: no resume prompt was sent'
contains "$ROOT/$run.stdin" 'compaction failed: boom' 'compact-fail: the resume prompt does not report the failure'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-fail: outcome is $(done_outcome "$run"), expected SUCCESS"

# An abort during a compaction cycle ends it without a resume prompt: the run
# ends as settled instead.
stdin_mark
run=ctl-compact-abort
base=20260101T000000Z
start_bg "$run" compact-abort
wait_open "$run"
printf '{"id":"%s-000000000001","action":"compact","from":"tester","created":"2026-01-01T00:00:00Z","text":"compact now"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000001.json"
printf '{"id":"%s-000000000002","action":"abort","from":"tester","created":"2026-01-01T00:00:01Z"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000002.json"
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$RUNS/$run.ctl/results/$base-000000000002.json" '"status":"done"' 'compact-abort: the abort result is not done'
absent "$ROOT/$run.stdin" 'drv-resume' 'compact-abort: a resume prompt was sent after an abort'
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "compact-abort: outcome is $(done_outcome "$run"), expected INCOMPLETE"

# A steer queued during the cycle is HELD in the inbox and delivered after it.
stdin_mark
run=ctl-compact-steer
HOLD_RESUME_MARKER=$ROOT/$run.resume-go
start_bg "$run" compact-steer
wait_open "$run"
printf '{"id":"%s-000000000003","action":"compact","from":"tester","created":"2026-01-01T00:00:00Z"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000003.json"
wait_for_path "$ROOT/$run.compact-replied" 'the compaction response of the fake pi'
printf '{"id":"%s-000000000004","action":"steer","from":"tester","created":"2026-01-01T00:00:02Z","text":"after the compaction"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000004.json"
# The steer file is there BEFORE the cycle ends: it may only reach pi after it.
[[ -f $RUNS/$run.ctl/inbox/$base-000000000004.json ]] \
  || fail 'compact-steer: the steer did not stay in the inbox during the cycle'
: > "$ROOT/$run.resume-go"
HOLD_RESUME_MARKER=''
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
resume_line=$(grep -n -F -- '"id":"drv-resume-1"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
steer_line=$(grep -n -F -- '"type":"steer"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
[[ -n $resume_line && -n $steer_line ]] || fail 'compact-steer: the resume prompt or the steer is missing'
(( steer_line > resume_line )) || fail 'compact-steer: the steer was sent before the compaction cycle ended'
contains "$RUNS/$run.control.jsonl" '"phase":"delivered"' 'compact-steer: the held steer was never delivered'
contains "$RUNS/$run.ctl/results/$base-000000000004.json" '"status":"queued"' \
  'compact-steer: the held steer result is not queued'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-steer: outcome is $(done_outcome "$run"), expected SUCCESS"

# --- 6. invalid commands, send refusals and a timeout ------------------------
stdin_mark
run=ctl-invalid
start_bg "$run" wait
wait_open "$run"
bad_sender=20260101T000000Z-00000000000a
oversize=20260101T000000Z-00000000000b
symlink=20260101T000000Z-00000000000c
unknown=20260101T000000Z-00000000000d
printf '{"id":"%s","action":"steer","from":"-bad","created":"2026-01-01T00:00:00Z","text":"x"}\n' "$bad_sender" \
  > "$RUNS/$run.ctl/inbox/$bad_sender.json"
printf -v huge '%*s' 40000 ''
printf '{"id":"%s","action":"steer","from":"tester","created":"2026-01-01T00:00:00Z","text":"%s"}\n' "$oversize" "${huge// /x}" \
  > "$RUNS/$run.ctl/inbox/$oversize.json"
printf '{"id":"%s","action":"steer","from":"tester","created":"2026-01-01T00:00:00Z","text":"x"}\n' "$symlink" \
  > "$ROOT/$symlink.json"
ln -s "$ROOT/$symlink.json" "$RUNS/$run.ctl/inbox/$symlink.json"
printf '{"id":"%s","action":"dance","from":"tester","created":"2026-01-01T00:00:00Z"}\n' "$unknown" \
  > "$RUNS/$run.ctl/inbox/$unknown.json"
for id in "$bad_sender" "$oversize" "$symlink" "$unknown"; do
  wait_for_path "$RUNS/$run.ctl/results/$id.json" "the rejection result for $id"
  contains "$RUNS/$run.ctl/results/$id.json" '"status":"rejected"' "invalid command $id was not rejected"
  [[ ! -e $RUNS/$run.ctl/inbox/$id.json ]] || fail "invalid command $id was left in the inbox"
done
contains "$RUNS/$run.control.jsonl" '"phase":"rejected"' 'invalid commands: the journal records no rejection'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'invalid commands: the closing abort failed'
wait_bg "$run" 0
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "invalid commands: outcome is $(done_outcome "$run"), expected INCOMPLETE"

# `send` refuses a finished run, an unknown run and a run whose driver is gone.
stdin_mark
run=finished-rpc
start_bg "$run" success
wait_bg "$run" 0
rc=0
ctl_cmd "$ROOT/$run.send.out" --from tester "$run" state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: a finished run was not refused with exit 2 (got $rc)"
contains "$CTL_OUT" 'finished' 'send-refusals: the refusal does not name the finished run'
rc=0
ctl_cmd "$ROOT/unknown.send.out" --from tester no-such-run state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: an unknown run was not refused with exit 2 (got $rc)"
mkdir -p "$RUNS/dead-driver.ctl/inbox" "$RUNS/dead-driver.ctl/results"
chmod 0700 "$RUNS/dead-driver.ctl"
: > "$RUNS/dead-driver.ctl/lock"
: > "$RUNS/dead-driver.ctl/open"
rc=0
ctl_cmd "$ROOT/dead.send.out" --from tester dead-driver state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: a run with no live driver was not refused with exit 2 (got $rc)"
contains "$CTL_OUT" 'driver' 'send-refusals: the refusal does not name the missing driver'

# A command nobody answers keeps `send` polling until its budget, and says that
# the command stays queued.
stdin_mark
run=ctl-timeout
start_bg "$run" ignore
wait_open "$run"
rc=0
ctl_cmd "$ROOT/$run.steer.out" --wait 1 --from tester "$run" steer 'ignored note' || rc=$?
[[ $rc == 4 ]] || fail "timeout: send exited $rc, expected 4"
contains "$CTL_OUT" 'queued' 'timeout: the message does not say the command stays queued'
# A result nobody wrote cannot appear: the run must still be open here, so the
# timeout did not come from a dead driver.
[[ -e $RUNS/$run.ctl/open ]] || fail 'timeout: the run was not live when the command timed out'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'timeout: the closing abort failed'
wait_bg "$run" 0

# --- 7. a dialog is cancelled, a notification is not answered ----------------
stdin_mark
run=dialog-rpc
start_bg "$run" dialog
wait_bg "$run" 0
contains "$UI_LOG" '"id":"ui-select-1"' 'dialog: the select dialog was not answered'
contains "$UI_LOG" '"cancelled":true' 'dialog: the dialog answer is not a cancellation'
absent "$UI_LOG" 'ui-notify-1' 'dialog: a fire-and-forget notification was answered'
contains "$RUNS/$run.control.jsonl" '"phase":"ui-cancelled"' 'dialog: the journal records no cancelled dialog'

# --- 8. transport selection, precedence and forced retirement ----------------
run=bogus-transport
rc=0
while_launch "$run" success PI_TRANSPORT=bogus || rc=$?
[[ $rc == 2 ]] || fail "transport: PI_TRANSPORT=bogus exited $rc, expected 2"
contains "$ROOT/$run.launch.log" 'print' 'transport: the refusal does not name the accepted values'
contains "$ROOT/$run.launch.log" 'rpc' 'transport: the refusal does not name the accepted values'
[[ ! -e $RUNS/$run.ctl ]] || fail 'transport: the refused launch created a control directory'
[[ ! -e $RUNS/$run.done ]] || fail 'transport: the refused launch wrote a completion marker'
[[ ! -e $RUNS/$run.jsonl ]] || fail 'transport: the refused launch wrote a stream'

# An empty (or unset) value keeps the print argv byte for byte.
TRANSPORT_ENV=()
run=print-rpc
rc=0
while_launch "$run" success PI_TRANSPORT= || rc=$?
(( rc == 0 )) || fail "transport: the print transport failed (exit $rc)"
argv_elements
argv_has -p 'transport: the print transport lost -p'
argv_has_pair --mode json 'transport: the print transport lost --mode json'
[[ ${ARGV[${#ARGV[@]}-2]} == -- ]] || fail 'transport: the print transport lost the -- prompt separator'
[[ ${ARGV[${#ARGV[@]}-1]} == *'brief'* ]] || fail 'transport: the print transport did not pass the prompt as argv'
for element in "${ARGV[@]}"; do
  [[ $element != *'pi-rpc-driver.py'* ]] || fail 'transport: the print transport started the rpc driver'
done
[[ ! -e $RUNS/$run.ctl ]] || fail 'transport: the print transport created a control directory'

# A caller's non-empty value beats controller.local.env, restored like
# PI_THINKING and PI_RUN_MODE; an unset caller takes the file's value.
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
printf 'PI_TRANSPORT="print"\n' >> "$CONTROLLER_ROOT/controller.local.env"
run=precedence-rpc
start_bg "$run" success
wait_bg "$run" 0
argv_elements
argv_has_pair --mode rpc 'precedence: the caller PI_TRANSPORT=rpc lost to controller.local.env'
TRANSPORT_ENV=()
run=precedence-file-print
rc=0
while_launch "$run" success || rc=$?
(( rc == 0 )) || { cat "$ROOT/$run.launch.log" >&2; fail "precedence: the print launch failed (exit $rc)"; }
argv_elements
argv_has -p 'precedence: the value of controller.local.env did not reach the launch'
# Print mode IS `-p --mode json`: the file's `print` must reach the launch as
# exactly that pair.
argv_has_pair --mode json 'precedence: the print launch did not name --mode json'
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"

# A forced reuse of a name retires the control directory and the journal too.
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
run=retire-rpc
start_bg "$run" success
wait_bg "$run" 0
[[ -d $RUNS/$run.ctl ]] || fail 'retire: the first run left no control directory to retire'
[[ -f $RUNS/$run.control.jsonl ]] || fail 'retire: the first run left no control journal to retire'
rc=0
while_launch "$run" success CONTROLLER_RUN_FORCE=1 || rc=$?
(( rc == 0 )) || { cat "$ROOT/$run.launch.log" >&2; fail "retire: the forced reuse failed (exit $rc)"; }
archive=''
for candidate in "$RUNS/retired/$run"/*; do
  [[ -d $candidate ]] && { archive=$candidate; break; }
done
[[ -n $archive ]] || fail 'retire: the previous records were not retired'
# The retirement MOVES each record (mv of <name>.<ext>), so the archive keeps
# the name-qualified basename: `retire-rpc.ctl` is the control directory and
# `retire-rpc.control.jsonl` the journal. Nothing is renamed on the way in.
[[ -d $archive/$run.ctl ]] || fail 'retire: the retired records do not include the control directory'
[[ -f $archive/$run.control.jsonl ]] || fail 'retire: the retired records do not include the control journal'

# --- 9. pi-live counts the same with and without response records ------------
printf '%s\n' \
  '{"type":"session","id":"live-session"}' \
  '{"type":"agent_start"}' \
  '{"type":"message_end","message":{"role":"assistant","content":[{"type":"text","text":"done"}],"stopReason":"stop","usage":{"input":3,"output":4,"cacheRead":0,"cacheWrite":0,"totalTokens":3000}}}' \
  '{"type":"tool_execution_start","toolName":"bash","toolCallId":"c1","args":{"command":"ls"}}' \
  '{"type":"tool_execution_end","toolName":"bash","toolCallId":"c1"}' \
  '{"type":"agent_end"}' \
  '{"type":"agent_settled","aborted":false}' > "$ROOT/live-plain.jsonl"
printf '%s\n' \
  '{"type":"session","id":"live-session"}' \
  '{"type":"response","id":"drv-state","command":"get_state","success":true,"data":{"sessionId":"live-session","isStreaming":true}}' \
  '{"type":"response","id":"drv-prompt","command":"prompt","success":true,"data":{"disposition":"started"}}' \
  '{"type":"agent_start"}' \
  '{"type":"message_end","message":{"role":"assistant","content":[{"type":"text","text":"done"}],"stopReason":"stop","usage":{"input":3,"output":4,"cacheRead":0,"cacheWrite":0,"totalTokens":3000}}}' \
  '{"type":"tool_execution_start","toolName":"bash","toolCallId":"c1","args":{"command":"ls"}}' \
  '{"type":"response","id":"drv-clear","command":"clear_queue","success":true,"data":{"steering":[],"followUp":[]}}' \
  '{"type":"tool_execution_end","toolName":"bash","toolCallId":"c1"}' \
  '{"type":"agent_end"}' \
  '{"type":"agent_settled","aborted":false}' > "$ROOT/live-rpc.jsonl"
for kind in plain rpc; do
  # `--interval` is required (the snapshot cadence) and `--once` still reads
  # the stream once: neither changes what is counted, which is the point.
  python3 -I "$SCRIPT_DIR/../pi-live.py" --stream "$ROOT/live-$kind.jsonl" --worktree "$WORKTREE" \
    --out "$ROOT/live-$kind.json" --run "live-$kind" --wrapper-pid $$ --interval 1 --once \
    || fail "live: pi-live.py failed on the $kind stream"
done
# The snapshot field is `assistant_turns` (pi-live.py:650), so read that name
# and assert the VALUE too: two empty snapshots also agree on nothing. The
# snapshot is `json.dump` output with the default separators, so the space
# after the colon is optional in the pattern and present in the file.
for kind in plain rpc; do
  [[ -s $ROOT/live-$kind.json ]] || fail "live: the $kind snapshot was not written"
done
plain_turns=$(sed -n 's/.*"assistant_turns": *\([0-9][0-9]*\).*/\1/p' "$ROOT/live-plain.json")
rpc_turns=$(sed -n 's/.*"assistant_turns": *\([0-9][0-9]*\).*/\1/p' "$ROOT/live-rpc.json")
plain_calls=$(sed -n 's/.*"tool_calls": *\([0-9][0-9]*\).*/\1/p' "$ROOT/live-plain.json")
rpc_calls=$(sed -n 's/.*"tool_calls": *\([0-9][0-9]*\).*/\1/p' "$ROOT/live-rpc.json")
[[ $plain_turns == 1 && $plain_calls == 1 ]] \
  || fail "live: the plain stream was not counted as 1 turn and 1 call (turns=$plain_turns calls=$plain_calls)"
[[ $plain_turns == "$rpc_turns" ]] \
  || fail "live: turns differ (plain=$plain_turns rpc=$rpc_turns)"
[[ $plain_calls == "$rpc_calls" ]] \
  || fail "live: tool calls differ (plain=$plain_calls rpc=$rpc_calls)"

echo 'PASS pi rpc transport'
