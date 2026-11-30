#!/usr/bin/env bash
set -uo pipefail
# The pi RPC transport and the run-control channel (P-plat-3B(a)).
#
# A deterministic fake `pi` is the peer: it logs every argv element, env fact and
# protocol record it reads, and answers per FAKE_RPC_SCENARIO. Nothing here
# depends on wall-clock time: "the run is still live" is a marker or a file the
# driver writes (`<run>.ctl/open`), never a sleep-and-hope.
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
# under test does not exist at all, and every case below would fail for a
# confusing reason: say so once, before any fixture is built.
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

# The wrapper resolves shims, prompt rules, the extensions and the driver BESIDE
# itself, so a copied source dir is the unit under test.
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
# One record per stdin line, answered per scenario. `emit` writes a stdout
# record, `reply` one command response. The hold markers are files the CHECK
# creates, so the ordering below is an event, not a race.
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
emit_steer_delivery() { # $1 = the steer command id (ctl-<inbox id>)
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
      if [[ $scenario == state ]]; then emit_success_end; fi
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
      case $scenario in
        steer)
          reply "$rid" steer true '"data":{"disposition":"queued"}'
          emit_steer_delivery "$rid"
          emit_success_end
          ;;
        steer-then-abort)
          steer_count=$((steer_count + 1))
          reply "$rid" steer true '"data":{"disposition":"queued"}'
          if (( steer_count == 1 )); then emit_steer_delivery "$rid"; fi
          ;;
        compact-steer)
          reply "$rid" steer true '"data":{"disposition":"queued"}'
          emit_steer_delivery "$rid"
          emit_success_end
          ;;
        ignore-steer) : ;;
        *)
          reply "$rid" steer true '"data":{"disposition":"queued"}'
          ;;
      esac
      ;;
    compact)
      case $scenario in
        compact|compact-fail)
          emit '{"type":"agent_settled","aborted":true}'
          if [[ $scenario == compact-fail ]]; then
            reply "$rid" compact false '"error":"boom"'
          else
            reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          fi
          ;;
        compact-abort)
          emit '{"type":"agent_settled","aborted":true}'
          pending_compact_id=$rid
          ;;
        compact-steer)
          emit '{"type":"agent_settled","aborted":true}'
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          [[ -z ${FAKE_RPC_COMPACT_MARKER:-} ]] || : > "$FAKE_RPC_COMPACT_MARKER"
          ;;
        *)
          emit '{"type":"agent_settled","aborted":true}'
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          ;;
      esac
      ;;
    prompt)
            if [[ $rid == drv-resume-* ]]; then
        if [[ $scenario == compact-steer ]]; then
          wait_marker "${FAKE_RPC_RESUME_GO:?}"
          reply "$rid" prompt true '"data":{"disposition":"started"}'
          emit_success_end
        else
          reply "$rid" prompt true '"data":{"disposition":"started"}'
          emit_success_end
        fi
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
          success|secrets|review|state|steer|steer-then-abort|compact*)
            if [[ $scenario == success || $scenario == secrets || $scenario == review ]]; then
              reply "$rid" prompt true '"data":{"disposition":"started"}'
              emit_success_end
            else
              reply "$rid" prompt true '"data":{"disposition":"started"}'
            fi
            ;;
          *)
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
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2 in ${1#"$ROOT"/})"; }
absent() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2 in ${1#"$ROOT"/})"; }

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
    "$SRC" "$WORKTREE" "$PROMPT" "$run" > "$ROOT/$run.launch.log" 2>&1 < /dev/null
}

LAUNCH_PID=''
# Every launch below runs the transport under test (rpc) unless a case clears
# this array, which is what the two print-transport cases do: `env` applies the
# assignments in order, so a caller's own PI_TRANSPORT further right still wins.
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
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
    if (( tries >= 200 )); then
      # A driver that failed before the marker appeared leaves its reason in the
      # launch log, the run's stderr, its stream and its argv; print them instead
      # of only the timeout, so a failing lane names the cause, not the wait.
      printf 'DIAG runs dir %s\n' "$RUNS" >&2
      ls -la -- "$RUNS" >&2 || :
      ls -laR -- "$(dirname -- "$path")" >&2 || :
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
        head -c 800 -- "$stream" >&2
        printf '\n' >&2
      done
      printf 'DIAG pi invocations: %s\n' "$(grep -c -F -- INVOCATION "$ARGV0_LOG" 2>/dev/null || :)" >&2
      printf 'DIAG stdin lines: %s\n' "$(wc -l < "$STDIN_LOG" 2>/dev/null || :)" >&2
      tail -n 6 -- "$STDIN_LOG" >&2 || :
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

# Assert the transport-independent part of an rpc argv: `--mode rpc` replaces
# `-p --mode json` and NOTHING else moves.
assert_rpc_base() { # $1 prefix
  local prefix=$1
  argv_has_pair --mode rpc "$prefix: --mode rpc is not one argv pair"
  argv_absent -p "$prefix: print mode flag survived into rpc mode"
  argv_absent --print "$prefix: --print survived into rpc mode"
  argv_has --no-extensions "$prefix: --no-extensions is missing"
  argv_has_pair -e "$TEST_CONTROLLER/pi-pidns-extension.js" "$prefix: the pidns extension is not selected"
  argv_has_pair -e "$TEST_CONTROLLER/pi-ctx-extension.js" "$prefix: the context extension is not selected"
  argv_has_pair --session-dir "$HOME_ROOT/.pi/agent/sessions" "$prefix: the session dir is not the caller's"
  contains "$ENV_LOG" "PATH=$SHIM_DIR" "$prefix: the shim directory is not first on the agent PATH"
}

CTL_OUT=''
ctl_cmd() { # $1 out file, rest: pi-run-ctl.sh arguments
  local out=$1
  shift
  CTL_OUT=$out
  env PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$CTL" "$@" > "$out" 2>&1
}

done_outcome() { # $1 run, prints the OUTCOME word
  local line
  IFS= read -r line < "$RUNS/$1.done" || fail "$1 has no .done marker"
  case $line in
    EXIT=[0-9]*' OUTCOME='*) printf '%s' "${line#*OUTCOME=}" ;;
    *) fail "$1 has a malformed .done marker: $line" ;;
  esac
}

# --- 1. implementer success over rpc -----------------------------------------
stdin_mark
run=success-rpc
start_bg "$run" success
wait_for_path "$RUNS/$run.ctl/open" 'the control directory to open for a live run'
wait_bg "$run" 0
argv_elements
assert_rpc_base 'implementer success'
argv_has_pair --model 'opendesign_volker/deepseek-v4.1-flash-eco' 'implementer success: the model is not selected'
argv_has_pair --thinking high 'implementer success: the thinking level is not selected'
stdin_window > "$ROOT/$run.stdin"
head -n 1 "$RUNS/$run.jsonl" > "$ROOT/$run.first"
contains "$ROOT/$run.first" '"type":"session"' 'implementer success: the first stream record is not the session header'
contains "$ROOT/$run.first" "\"id\":\"$run-session\"" 'implementer success: the session header does not carry the pi session id'
contains "$ROOT/$run.first" '"source":"pi-rpc-driver"' 'implementer success: the session header does not name its source'
contains "$ROOT/$run.first" '"cwd":' 'implementer success: the session header does not record the cwd'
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
[[ $( < "$RUNS/$run.last.txt") == 'Completed the RPC fixture task.' ]] \
  || fail 'implementer success: .last.txt does not hold the final assistant text'

# --- 2. review mode -----------------------------------------------------------
stdin_mark
run=review-rpc
mapfile -t review_tokens < "$SCRIPT_DIR/../pi-review-argv"
start_bg "$run" review PI_RUN_MODE=review
wait_for_path "$RUNS/$run.ctl/open" 'the review control directory to open'
wait_bg "$run" 0
argv_elements
assert_rpc_base 'review'
argv_absent -e 'review: an -e extension flag reached the review argv'
for token in "${review_tokens[@]}"; do argv_has "$token" "review: review argv token '$token' is missing"; done
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" "$(head -n 1 "$SCRIPT_DIR/../review-prompt-rules.md" | cut -c1-80)" \
  'review: the prompt carries no review rule paragraph'
absent "$ROOT/$run.stdin" 'Voluntary yield (experiment E-021' 'review: a review prompt carries the implementer yield block'

# --- 3. state records never leak model headers ---------------------------------
stdin_mark
run=secrets-rpc
sentinel='FAKE-SENTINEL-RPC-7011'
start_bg "$run" secrets FAKE_RPC_MODEL_EXTRA=',"headers":{"x-api-key":"'"$sentinel"'"}'
wait_for_path "$RUNS/$run.ctl/open" 'the secrets control directory to open'
wait_bg "$run" 0
absent "$RUNS/$run.jsonl" "$sentinel" 'secrets: the get_state sentinel reached the run stream'
absent "$RUNS/$run.err" "$sentinel" 'secrets: the get_state sentinel reached stderr'
absent "$RUNS/$run.control.jsonl" "$sentinel" 'secrets: the get_state sentinel reached the control journal'
for result in "$RUNS/$run.ctl/results"/*.json; do
  [[ -e $result ]] || continue
  absent "$result" "$sentinel" 'secrets: the get_state sentinel reached a result file'
done
contains "$RUNS/$run.jsonl" '"isStreaming"' 'secrets: the whitelisted state facts are missing from the stream'
contains "$RUNS/$run.jsonl" '"sessionId"' 'secrets: the whitelisted session id is missing from the stream'
absent "$RUNS/$run.jsonl" '"sessionFile"' 'secrets: a non-whitelisted state field reached the stream'

# --- 4. the prompt response decides the start ----------------------------------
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
for result in "$RUNS/$run.ctl/results"/*.json; do
  [[ -e $result ]] || continue
  contains "$result" '"status":"failed"' 'exit-early: an open command has no failed result'
done

# An empty completion continues the SAME session in a second child, appending
# to the run stream: the transport must not change that contract.
stdin_mark
run=sequence-rpc
printf 'empty\nsuccess\n' > "$ROOT/$run.sequence"
start_bg "$run" sequence
wait_for_path "$RUNS/$run.ctl/open" 'the sequence control directory to open'
wait_bg "$run" 0
argv_elements
argv_has_pair --session "$run-session" 'sequence: the continuation does not resume the recorded session'
[[ $(grep -c -F -- 'INVOCATION' "$ARGV0_LOG") -ge 2 ]] || fail 'sequence: the continuation did not start a second child'
[[ $(grep -c -F -- '"source":"pi-rpc-driver"' "$RUNS/$run.jsonl") == 2 ]] \
  || fail 'sequence: the continuation did not append a second session header to the run stream'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "sequence: outcome is $(done_outcome "$run"), expected SUCCESS"
contains "$RUNS/$run.done" 'RETRIES=1' 'sequence: the continuation was not recorded'

# --- 5. control through pi-run-ctl.sh (steer, state, abort, compact) ---------
stdin_mark
run=ctl-steer
start_bg "$run" steer
wait_for_path "$RUNS/$run.ctl/open" 'the steer control directory to open'
ctl_cmd "$ROOT/$run.steer.out" --from tester "$run" steer 'check the failing test first' \
  || fail 'steer: pi-run-ctl.sh steer failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"queued"' 'steer: the result is not queued'
contains "$CTL_OUT" '"ok":true' 'steer: the result is not ok'
contains "$ROOT/$run.stdin" '"action":"steer"' 'steer: the steer command did not reach pi'
contains "$ROOT/$run.stdin" 'check the failing test first' 'steer: the note text is not delivered to pi'
contains "$RUNS/$run.control.jsonl" '"action":"steer"' 'steer: the control journal has no steer record'
contains "$RUNS/$run.control.jsonl" '"phase":"delivered"' 'steer: the journal never recorded the delivery'
absent "$RUNS/$run.control.jsonl" '"phase":"undelivered"' 'steer: a delivered steer was reported undelivered'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "steer: outcome is $(done_outcome "$run"), expected SUCCESS"

stdin_mark
run=ctl-abort
start_bg "$run" steer-then-abort
wait_for_path "$RUNS/$run.ctl/open" 'the abort control directory to open'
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
start_bg "$run" state
wait_for_path "$RUNS/$run.ctl/open" 'the state control directory to open'
ctl_cmd "$ROOT/$run.state.out" --from tester "$run" state || fail 'state: pi-run-ctl.sh state failed'
wait_bg "$run" 0
contains "$CTL_OUT" '"status":"done"' 'state: the state result is not done'
contains "$CTL_OUT" '"sessionId"' 'state: the result carries no session id'
contains "$CTL_OUT" '"provider":"opendesign_volker"' 'state: the result carries no model provider'
contains "$CTL_OUT" '"messageCount"' 'state: the result carries no message count'
contains "$CTL_OUT" '"toolCalls"' 'state: the result carries no tool-call count'
absent "$CTL_OUT" '"sessionFile"' 'state: a non-whitelisted state field reached the result'
absent "$CTL_OUT" 'headers' 'state: the model headers reached the result'

stdin_mark
run=ctl-compact
start_bg "$run" compact
wait_for_path "$RUNS/$run.ctl/open" 'the compact control directory to open'
ctl_cmd "$ROOT/$run.compact.out" --from tester "$run" compact 'focus on the open tests' \
  || fail 'compact: pi-run-ctl.sh compact failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"done"' 'compact: the compact result is not done'
contains "$ROOT/$run.stdin" '"type":"compact","customInstructions":"focus on the open tests"' \
  'compact: the custom instructions did not reach pi'
contains "$ROOT/$run.stdin" '"type":"prompt","id":"drv-resume-1"' 'compact: no resume prompt was sent'
contains "$ROOT/$run.stdin" 'compaction succeeded' 'compact: the resume prompt does not report the compaction'
contains "$ROOT/$run.stdin" 'Continue the task.' 'compact: the resume prompt does not ask for continuation'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact: outcome is $(done_outcome "$run"), expected SUCCESS"

stdin_mark
run=ctl-compact-fail
start_bg "$run" compact-fail
wait_for_path "$RUNS/$run.ctl/open" 'the compact-fail control directory to open'
ctl_cmd "$ROOT/$run.compact.out" --from tester "$run" compact || fail 'compact-fail: pi-run-ctl.sh compact failed'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" 'compaction failed: boom' 'compact-fail: the resume prompt does not report the failure'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-fail: outcome is $(done_outcome "$run"), expected SUCCESS"

# abort during a compaction cycle: the compact response arrives AFTER the abort,
# so the driver sees the abort first and sends no resume prompt.
stdin_mark
run=ctl-compact-abort
base=20260101T000000Z
start_bg "$run" compact-abort
wait_for_path "$RUNS/$run.ctl/open" 'the compact-abort control directory to open'
printf '{"id":"%s-000000000001","action":"compact","from":"tester","created":"2026-01-01T00:00:00Z","text":"compact now"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000001.json"
printf '{"id":"%s-000000000002","action":"abort","from":"tester","created":"2026-01-01T00:00:01Z"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000002.json"
wait_for_path "$RUNS/$run.ctl/results/$base-000000000002.json" 'the abort result'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$RUNS/$run.ctl/results/$base-000000000002.json" '"status":"done"' 'compact-abort: the abort result is not done'
absent "$ROOT/$run.stdin" 'drv-resume' 'compact-abort: a resume prompt was sent after an abort'
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "compact-abort: outcome is $(done_outcome "$run"), expected INCOMPLETE"

# a steer queued during the cycle is held in the inbox and delivered after it.
stdin_mark
run=ctl-compact-steer
start_bg "$run" compact-steer FAKE_RPC_COMPACT_MARKER="$ROOT/$run.compact-replied" \
  FAKE_RPC_RESUME_GO="$ROOT/$run.resume-go"
wait_for_path "$RUNS/$run.ctl/open" 'the compact-steer control directory to open'
printf '{"id":"%s-000000000003","action":"compact","from":"tester","created":"2026-01-01T00:00:00Z"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000003.json"
wait_for_path "$ROOT/$run.compact-replied" 'the fake compact response'
printf '{"id":"%s-000000000004","action":"steer","from":"tester","created":"2026-01-01T00:00:02Z","text":"after the compaction"}\n' "$base" \
  > "$RUNS/$run.ctl/inbox/$base-000000000004.json"
: > "$ROOT/$run.resume-go"
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
resume_line=$(grep -n -F -- '"id":"drv-resume-1"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
steer_line=$(grep -n -F -- '"type":"steer"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
[[ -n $resume_line && -n $steer_line ]] || fail 'compact-steer: the resume prompt or the steer is missing'
(( steer_line > resume_line )) || fail 'compact-steer: the steer was sent before the compaction cycle ended'
contains "$RUNS/$run.control.jsonl" '"phase":"delivered"' 'compact-steer: the held steer was never delivered'
contains "$RUNS/$run.ctl/results/$base-000000000004.json" '"status":"queued"' 'compact-steer: the held steer result is not queued'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-steer: outcome is $(done_outcome "$run"), expected SUCCESS"

# --- 6. invalid commands, send refusals, and a timeout -----------------------
stdin_mark
run=ctl-invalid
start_bg "$run" hold
wait_for_path "$RUNS/$run.ctl/open" 'the invalid-command control directory to open'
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

# send refuses a finished run, an unknown run, and a run whose driver is gone.
stdin_mark
run=finished-rpc
while_launch "$run" success PI_TRANSPORT=rpc || fail 'send-refusals: the fixture run failed'
rc=0
ctl_cmd "$ROOT/$run.send.out" --from tester "$run" state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: a finished run was not refused with exit 2 (got $rc)"
contains "$CTL_OUT" 'finished' 'send-refusals: the refusal does not name the finished run'
rc=0
ctl_cmd "$ROOT/unknown.send.out" --from tester no-such-run state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: an unknown run was not refused with exit 2 (got $rc)"
psi=$ROOT/dead-driver
mkdir -p "$psi.ctl/inbox" "$psi.ctl/results"
: > "$psi.ctl/lock"
: > "$psi.ctl/open"
chmod 0700 "$psi.ctl"
rc=0
ctl_cmd "$ROOT/dead.send.out" --from tester dead-driver state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: a run with no live driver was not refused with exit 2 (got $rc)"
contains "$CTL_OUT" 'driver' 'send-refusals: the refusal does not name the missing driver'

# a command whose result never arrives keeps `send` polling until its budget.
stdin_mark
run=ctl-timeout
start_bg "$run" ignore-steer
wait_for_path "$RUNS/$run.ctl/open" 'the timeout control directory to open'
rc=0
ctl_cmd "$ROOT/$run.steer.out" --wait 1 --from tester "$run" steer 'ignored note' || rc=$?
[[ $rc == 4 ]] || fail "timeout: send exited $rc, expected 4"
contains "$CTL_OUT" 'queued' 'timeout: the timeout message does not say the command stays queued'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'timeout: the closing abort failed'
wait_bg "$run" 0

# --- 7. a dialog is cancelled, a notification is not answered -----------------
stdin_mark
run=dialog-rpc
start_bg "$run" dialog
wait_for_path "$RUNS/$run.ctl/open" 'the dialog control directory to open'
wait_bg "$run" 0
contains "$UI_LOG" '"id":"ui-select-1"' 'dialog: the select dialog was not answered'
contains "$UI_LOG" '"cancelled":true' 'dialog: the dialog answer is not a cancellation'
absent "$UI_LOG" 'ui-notify-1' 'dialog: a fire-and-forget notification was answered'
contains "$RUNS/$run.control.jsonl" '"phase":"ui-cancelled"' 'dialog: the journal records no cancelled dialog'

# --- 8. transport selection, precedence and forced retirement -----------------
run=bogus-transport
rc=0
while_launch "$run" success PI_TRANSPORT=bogus || rc=$?
[[ $rc == 2 ]] || fail "transport: PI_TRANSPORT=bogus exited $rc, expected 2"
contains "$ROOT/$run.launch.log" 'print' 'transport: the refusal does not name the accepted values'
contains "$ROOT/$run.launch.log" 'rpc' 'transport: the refusal does not name the accepted values'
[[ ! -e $RUNS/$run.ctl ]] || fail 'transport: the refused launch claimed a control directory'
[[ ! -e $RUNS/$run.done ]] || fail 'transport: the refused launch wrote a completion marker'
[[ ! -e $RUNS/$run.jsonl ]] || fail 'transport: the refused launch wrote a stream'

# unset (or empty) keeps the print argv byte for byte.
TRANSPORT_ENV=()
run=print-rpc
rc=0
while_launch "$run" success PI_TRANSPORT= || rc=$?
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
(( rc == 0 )) || fail "transport: the print transport failed (exit $rc)"
argv_elements
argv_has -p 'transport: the print transport lost -p'
argv_has_pair --mode json 'transport: the print transport lost --mode json'
if argv_elements; then
  [[ ${ARGV[${#ARGV[@]}-2]} == -- ]] || fail 'transport: the print transport lost the -- prompt separator'
  [[ ${ARGV[${#ARGV[@]}-1]} == *'brief'* ]] || fail 'transport: the print transport did not pass the prompt as argv'
fi
for element in "${ARGV[@]}"; do
  [[ $element != *'pi-rpc-driver.py'* ]] || fail 'transport: the print transport started the rpc driver'
done
[[ ! -e $RUNS/$run.ctl ]] || fail 'transport: the print transport created a control directory'

# a caller's non-empty value beats controller.local.env.
printf 'PI_TRANSPORT="print"\n' >> "$CONTROLLER_ROOT/controller.local.env"
run=precedence-rpc
start_bg "$run" success PI_TRANSPORT=rpc
wait_for_path "$RUNS/$run.ctl/open" 'the precedence control directory to open'
wait_bg "$run" 0
argv_elements
argv_has_pair --mode rpc 'precedence: the caller PI_TRANSPORT=rpc lost to controller.local.env'
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"
# and with the file's value in place, an UNSET caller takes it: the file says
# print, so this launch is the print argv and never invokes the driver.
printf 'PI_TRANSPORT="print"\n' >> "$CONTROLLER_ROOT/controller.local.env"
TRANSPORT_ENV=()
run=precedence-file-print
rc=0
while_launch "$run" success || rc=$?
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
(( rc == 0 )) || { cat "$ROOT/$run.launch.log" >&2; fail "precedence: the fixture launch failed (exit $rc)"; }
argv_elements
argv_has -p 'precedence: the local file value did not reach the launch'
argv_absent --mode 'precedence: the print launch named --mode'
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"

# a forced reuse of a name retires the control directory and the journal too.
stdin_mark
run=retire-rpc
start_bg "$run" success
wait_for_path "$RUNS/$run.ctl/open" 'the retire control directory to open'
wait_bg "$run" 0
rc=0
while_launch "$run" success CONTROLLER_RUN_FORCE=1 || rc=$?
(( rc == 0 )) || { cat "$ROOT/$run.launch.log" >&2; fail "retire: the forced reuse failed (exit $rc)"; }
archive=''
for candidate in "$RUNS/retired/$run"/*; do
  [[ -d $candidate ]] && { archive=$candidate; break; }
done
[[ -n $archive ]] || fail 'retire: the previous records were not retired'
[[ -d $archive/ctl ]] || fail 'retire: the retired records do not include the control directory'
[[ -f $archive/control.jsonl ]] || fail 'retire: the retired records do not include the control journal'

# --- 9. pi-live counts the same with and without response records -------------
printf '%s\n' \
  '{"type":"session","id":"live-session"}' \
  '{"type":"agent_start"}' \
  '{"type":"message_end","message":{"role":"assistant","content":[{"type":"text","text":"done"}],"stopReason":"stop","usage":{"input":3,"output":4,"cacheRead":0,"cacheWrite":0,"totalTokens":3000}}}' \
  '{"type":"tool_execution_start","toolName":"bash","toolCallId":"c1","args":{"command":"ls"}}' \
  '{"type":"tool_execution_end","toolName":"bash","toolCallId":"c1"}' \
  '{"type":"agent_end"}' \
  '{"type":"agent_settled","aborted":false}' > "$ROOT/$run.live-plain.jsonl"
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
  '{"type":"agent_settled","aborted":false}' > "$ROOT/$run.live-rpc.jsonl"
for kind in plain rpc; do
  python3 -I "$SCRIPT_DIR/../pi-live.py" --stream "$ROOT/$run.live-$kind.jsonl" --worktree "$WORKTREE" \
    --out "$ROOT/$run.live-$kind.json" --run live-$kind --wrapper-pid $$ --once \
    || fail "live: pi-live.py failed on the $kind stream"
done
plain_turns=$(sed -n 's/.*"turns":\([0-9]*\).*/\1/p' "$ROOT/$run.live-plain.json")
rpc_turns=$(sed -n 's/.*"turns":\([0-9]*\).*/\1/p' "$ROOT/$run.live-rpc.json")
plain_calls=$(sed -n 's/.*"tool_calls":\([0-9]*\).*/\1/p' "$ROOT/$run.live-plain.json")
rpc_calls=$(sed -n 's/.*"tool_calls":\([0-9]*\).*/\1/p' "$ROOT/$run.live-rpc.json")
[[ -n $plain_turns && $plain_turns == "$rpc_turns" ]] \
  || fail "live: turns differ (plain=$plain_turns rpc=$rpc_turns)"
[[ -n $plain_calls && $plain_calls == "$rpc_calls" ]] \
  || fail "live: tool calls differ (plain=$plain_calls rpc=$rpc_calls)"

echo 'PASS pi rpc transport'
