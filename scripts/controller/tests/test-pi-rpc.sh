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
# A harness that exports AGENT_ROLE (a pi run does, as AGENT_ROLE=implementer)
# makes every PI_RUN_MODE=review case refuse with "two different roles", so this
# check unsets it like the other ambient selectors. Measured 2026-12-16 running
# this file by hand from a pi session; the gate's clean environment hides it.
unset AGENT_ROLE
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2 BASH_ENV ENV PI_CODING_AGENT_DIR
unset FAKE_PIDNS_WRAPPER_RC
# CTL-238: the job/review wrappers consult the limit-aware picker (ctl-pick.py) when
# CTL_PICK=on and no caller named a route key. These checks exercise the STATIC defaults
# and their explicit route overrides, so the caller layer pins the picker off (a caller
# export is the highest layer and wins over the copied .env.controller's CTL_PICK=on).
export CTL_PICK=off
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
for sibling in lib.sh ctl-templates.py .env.controller pi-live.py opendesign-accounts.py pi-review-argv pi-rpc-driver.py pi-run-ctl.sh \
  continue-empty-completion.md implementer-prompt-rules.md implementer-yield-block.md \
  review-prompt-rules.md series-review-prompt-rules.md pi-pidns-extension.js pi-ctx-extension.js controller-config-projection.mjs; do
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
# THE FIXTURE OWNS THE TRANSPORT, not the product's shipped value. The copied
# `.env.controller` above is the committed default set, so a transport case that
# names nothing would silently assert whatever the estate happens to ship:
# AGC-50 flipped `PI_TRANSPORT` print -> rpc and the case below that launches with
# an explicitly empty caller went red while the wrapper was correct (empty falls
# back to the file's value, L8). Remove the line from the COPY, so a transport
# case can only pass on the value IT names -- a caller export, a host file this
# suite writes, or the wrapper's own empty/unset fallback (`print`) -- and a
# shipped default that moves again cannot decide what this suite asserts.
# The same applies to a mutation variant's directory: it carries a copy too.
[[ -r $TEST_CONTROLLER/.env.controller ]] || fail 'the fixture has no copied .env.controller'
sed -i '/^PI_TRANSPORT=/d' "$TEST_CONTROLLER/.env.controller"
if grep -qE '^PI_TRANSPORT=' "$TEST_CONTROLLER/.env.controller"; then
  fail 'the fixture still carries a PI_TRANSPORT line: a shipped default would decide the transport cases'
fi
# -L: pi-impl.sh is a migration SYMLINK to h-pi-job.sh; copy the script, not a
# link that would resolve inside $TEST_CONTROLLER where h-pi-job.sh is absent.
cp -aL -- "$PI_IMPL_SOURCE" "$TEST_CONTROLLER/pi-impl.sh"
SRC=$TEST_CONTROLLER/pi-impl.sh
CTL=$TEST_CONTROLLER/pi-run-ctl.sh
# The copied kit has no agctl/src beside it; the wrapper's policy read (lib.sh
# controller_policy_threshold -> agctl.controller_config snapshot) resolves it
# through AGCTL_SRC.
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
# The fixture host file is the LEGACY controller.local.env (derivation-class PI_ROUTE/PI_MODEL/
# PI_THINKING/PI_SESSION_DIR have no controller.toml key); run through the rollback switch.
export AGCTL_CONTROLLER_CONFIG_LEGACY=1
AGCTL_SRC=$(cd -- "$SCRIPT_DIR/../../../agctl/src" && pwd -P)
export AGCTL_SRC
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
PI_MODEL="deepseek-v4.1-flash-eco-1214"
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
# Every record the fake emits goes to stdout AND to its own log, so a check can
# tell a record the fake never WROTE from a record the driver never READ. A
# record lost in between is absent from the run stream either way, which is
# what made this failure unreadable while it moved from case to case.
out_log=${FAKE_RPC_OUT_LOG:-}
out() { # $1 = one complete protocol line
  printf '%s\n' "$1"
  [[ -z $out_log ]] || printf '%s\n' "$1" >> "$out_log"
}
emit() { out "$1"; }
reply() { # id command success [raw json fields]
  local rid=$1 command=$2 success=$3 extra=${4-} line
  if [[ -n $extra ]]; then
    line=$(printf '{"type":"response","id":"%s","command":"%s","success":%s,%s}' "$rid" "$command" "$success" "$extra")
  else
    line=$(printf '{"type":"response","id":"%s","command":"%s","success":%s}' "$rid" "$command" "$success")
  fi
  out "$line"
}
state_data() {
  local extra=${1-}
  printf '{"sessionId":"%s","isStreaming":true,"isCompacting":false,"messageCount":3,"pendingMessageCount":0,"thinkingLevel":"high","sessionFile":"/fake/session.jsonl","model":{"provider":"opendesign_volker","id":"deepseek-v4.1-flash-eco-1214"%s}}' "$session_id" "$extra"
}
stats_data() {
  printf '{"sessionId":"%s","sessionFile":"/fake/session.jsonl","userMessages":1,"assistantMessages":1,"toolCalls":2,"totalMessages":4,"tokens":{"total":7},"contextUsage":{"tokens":1234,"contextWindow":200000,"percent":1}}' "$session_id"
}
# The real protocol facts this fake reproduces, because the driver's end-of-run
# rules depend on them (review items H1 and M4):
#  * pi emits `agent_settled` exactly ONCE per STARTED run, from that run's own
#    `finally`. A run that was never started emits none.
#  * `compact` aborts the running agent first, so that settle arrives INSIDE the
#    compaction cycle and is the run's own; the compaction then runs on an idle
#    agent.
#  * `abort` on an idle agent (a compaction in progress) stops the compaction,
#    answers the abort and the pending compact, and emits NO further settle. pi
#    stays alive and serves commands until its stdin closes -- it never exits
#    on an abort.
#  * `abort` on a RUNNING agent emits that run's `agent_settled` BEFORE the
#    abort answer arrives (real ordering; a `send` must not read it as a lost
#    answer).
# So `run_active` tracks whether a run is in progress, and only `end_run`
# settles it.
steer_count=0
pending_compact_id=''
pending_abort_id=''
held_resume_id=''
run_active=0
rr=0
line=''
end_run() { # $1 = aborted: true|false
  emit '{"type":"agent_end"}'
  out "$(printf '{"type":"agent_settled","aborted":%s}' "$1")"
  run_active=0
}
emit_success_end() {
  out "$(printf '{"type":"message_end","message":{"role":"assistant","content":[{"type":"text","text":"%s"}],"stopReason":"stop","usage":{"input":1,"output":1,"cacheRead":0,"cacheWrite":0,"totalTokens":2}}}' "$final_text")"
  end_run false
}
emit_empty_end() {
  emit '{"type":"message_end","message":{"role":"assistant","content":[],"stopReason":"stop","usage":{"input":1,"output":1,"cacheRead":0,"cacheWrite":0,"totalTokens":2}}}'
  end_run false
}
emit_steer_delivery() { # $1 = the steer request id (ctl-<inbox id>)
  out "$(printf '{"type":"message_start","message":{"role":"user","content":[{"type":"text","text":"[controller note | from tester | 2026-01-01T00:00:00Z | id %s]"}]}}' "${1#ctl-}")"
}
# A held resume answer is released ONCE the check's marker exists, by the fake's
# own timed read loop -- never by a blocking wait: real pi keeps answering an
# earlier unsettled request's neighbours, which is what a check needs to prove
# the driver is alive during the cycle (a `state` round trip).
release_held_resume() {
  local rid=$held_resume_id
  [[ -n $rid ]] || return 0
  held_resume_id=''
  reply "$rid" prompt true '"data":{"disposition":"started"}'
  run_active=1
  [[ $scenario == compact-steer || $scenario == compact-hold ]] || emit_success_end
}
handle_line() {
  local line=$1 rid rtype fixture
  printf '%s\n' "$line" >> "$stdin_log"
  rid=$(printf '%s' "$line" | sed -n 's/^{"id":"\([^"]*\)".*/\1/p')
  rtype=$(printf '%s' "$line" | sed -n 's/^{"id":"[^"]*","type":"\([^"]*\)".*/\1/p')
  [[ -n $rtype ]] || rtype=$(printf '%s' "$line" | sed -n 's/^{"type":"\([^"]*\)".*/\1/p')
  case $rtype in
    get_state)
      if [[ $scenario == exit-record ]]; then
        # A child that dies AFTER writing a record and BEFORE the session header:
        # the record must still reach the stream, and the driver must report the
        # child's own status instead of losing both.
        emit '{"type":"agent_start"}'
        exit "${FAKE_RPC_RC:-0}"
      fi
      if [[ $scenario == slow-state && $rid == ctl-* ]]; then
        # A taken command whose answer never arrives: the L6 timeout message
        # must know the command was sent, not still queued.
        return 0
      fi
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
      if [[ -n $pending_compact_id ]]; then
        if [[ $scenario == compact-abort-reverse ]]; then
          # Abort answer first, the pending compaction's refusal second.
          reply "$rid" abort true
          reply "$pending_compact_id" compact false '"error":"aborted"'
        else
          reply "$pending_compact_id" compact false '"error":"aborted"'
          reply "$rid" abort true
        fi
        pending_compact_id=''
      elif (( run_active == 1 )); then
        # A running agent: its settle, then the abort answer.
        end_run true
        if [[ $scenario == abort-hold && -n ${FAKE_RPC_SETTLE_MARKER:-} ]]; then
          # The check needs a deterministic window: the settle is out, the
          # abort answer is held until the check releases it.
          : > "$FAKE_RPC_SETTLE_MARKER"
          pending_abort_id=$rid
        else
          reply "$rid" abort true
        fi
      else
        # An idle agent: nothing to settle, and pi stays alive.
        reply "$rid" abort true
      fi
      ;;
    steer)
      if [[ $scenario == ignore ]]; then
        return 0      # a command the check lets time out: never answered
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
        compact-hold)
          emit_steer_delivery "$rid"
          # The run that the held resume restarted settles through this steer:
          # the check needs a run that ends by itself once the cycle is closed.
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
        compact-abort | compact-abort-reverse)
          # The compact's own abort settles the run; the compaction itself is
          # still running, so the answer is held until an abort arrives.
          end_run true
          pending_compact_id=$rid
          [[ -z ${FAKE_RPC_COMPACT_MARKER:-} ]] || : > "$FAKE_RPC_COMPACT_MARKER"
          ;;
        compact-hold)
          # The compaction succeeds and its resume prompt is HELD (see the
          # prompt branch): the cycle is still open while the check acts.
          end_run true
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          [[ -z ${FAKE_RPC_COMPACT_MARKER:-} ]] || : > "$FAKE_RPC_COMPACT_MARKER"
          ;;
        compact-steer)
          end_run true
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          [[ -z ${FAKE_RPC_COMPACT_MARKER:-} ]] || : > "$FAKE_RPC_COMPACT_MARKER"
          ;;
        compact-fail)
          end_run true
          reply "$rid" compact false '"error":"boom"'
          ;;
        *)
          end_run true
          reply "$rid" compact true '"data":{"tokensBefore":100,"estimatedTokensAfter":10}'
          ;;
      esac
      ;;
    prompt)
      if [[ -n ${FAKE_RPC_PROMPT_SEEN:-} ]]; then : > "$FAKE_RPC_PROMPT_SEEN"; fi
      if [[ $rid == drv-resume-* ]]; then
        if [[ $scenario == reject-resume ]]; then
          reply "$rid" prompt false
        elif [[ -n ${FAKE_RPC_HOLD_RESUME:-} && ! -e $FAKE_RPC_HOLD_RESUME ]]; then
          held_resume_id=$rid
        else
          reply "$rid" prompt true '"data":{"disposition":"started"}'
          run_active=1
          # The compaction cycle ends here: a run resumed after it settles next.
          # A hold/steer scenario settles through its own steer or abort instead.
          [[ $scenario == compact-steer || $scenario == compact-hold ]] || emit_success_end
        fi
      else
        case $scenario in
          reject-prompt) reply "$rid" prompt false ;;
          handled-prompt) reply "$rid" prompt true '"data":{"disposition":"handled"}' ;;
          exit-early)
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            exit "${FAKE_RPC_RC:-0}"
            ;;
          child-open | abort-hold | slow-state | wait | ignore)
            # A run that stays open until the check's own command (or abort)
            # settles it; `abort-hold` holds the abort ANSWER behind a marker.
            reply "$rid" prompt true '"data":{"disposition":"started"}'
            run_active=1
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
            run_active=1
            ;;
        esac
      fi
      ;;
    *) : ;;
  esac
}
# One timed read at a time: this is how the fake notices the check's marker (a
# release of the held resume answer) and how it ends on stdin EOF. A read that
# exceeds the timeout returns >128; 1 is EOF, which is the driver closing stdin.
#
# A timeout does NOT mean "no data": `read -t` saves the PARTIAL line it has into
# `line` and reports the timeout (bash manual, `read -t`). Dropping that text
# splices the rest of the line onto the next one -- the next command is handed
# to `handle_line` as a fragment that matches no branch, so it is never answered
# and its `send` waits out its whole budget. The buffer below keeps what was
# read until the newline arrives.
partial=''
while :; do
  rr=0
  IFS= read -r -t 0.05 line || rr=$?
  if (( rr == 0 )); then
    handle_line "$partial$line"
    partial=''
  elif (( rr > 128 )); then
    partial+=$line
  elif (( rr == 1 )); then
    break
  else
    break
  fi
  if [[ -n $held_resume_id && -n ${FAKE_RPC_HOLD_RESUME:-} && -e $FAKE_RPC_HOLD_RESUME ]]; then
    release_held_resume
  fi
  if [[ -n $pending_abort_id && -n ${FAKE_RPC_RELEASE_ABORT:-} && -e $FAKE_RPC_RELEASE_ABORT ]]; then
    reply "$pending_abort_id" abort true
    pending_abort_id=''
  fi
  if [[ -n ${FAKE_RPC_EXIT_MARKER:-} && -e $FAKE_RPC_EXIT_MARKER ]]; then
    # pi dies on its own (a crash, an OOM kill, an unhandled error): the driver
    # must answer and log every command it had taken.
    exit "${FAKE_RPC_RC:-0}"
  fi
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
not_contains() { # $1 file, $2 needle, $3 description -- the ABSENCE half of a two-way assertion
  if grep -qF -- "$2" "$1"; then
    printf -- '--- %s (UNEXPECTED match for %s) ---\n' "${1#"$ROOT"/}" "$2" >&2
    head -c 4000 -- "$1" >&2 || :
    printf '\n' >&2
    fail "$3"
  fi
}
absent() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2 in ${1#"$ROOT"/})"; }

# The rpc cases exercise the implementer shell WITH the PID-namespace wrapper; the
# off default (CTL-109) is covered by test-pi-impl.sh's switch case, and the argv
# shape asserted below is the wrapper's own.
TRANSPORT_ENV=(PI_TRANSPORT=rpc PI_CTL_PIDNS=on)
while_launch() { # $1 = run, $2 = scenario, rest = extra env assignments
  local run=$1 scenario=$2
  shift 2
  env "${TRANSPORT_ENV[@]}" "$@" PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_OD_STATE="$STATE" \
    PI_LIVE=0 \
    FAKE_RPC_SCENARIO="$scenario" FAKE_RPC_SESSION_ID="$run-session" \
    FAKE_RPC_ARGV0_LOG="$ARGV0_LOG" \
    FAKE_RPC_ARGV_LINE_LOG="$ARGV_LINE_LOG" \
    FAKE_RPC_STDIN_LOG="$STDIN_LOG" FAKE_RPC_ENV_LOG="$ENV_LOG" FAKE_RPC_UI_LOG="$UI_LOG" \
    FAKE_RPC_OUT_LOG="$ROOT/$run.pi-out" \
    FAKE_RPC_COUNTER="$ROOT/$run.counter" FAKE_RPC_SEQUENCE_FILE="$ROOT/$run.sequence" \
    FAKE_RPC_PROMPT_SEEN="$ROOT/$run.prompt-seen" \
    FAKE_RPC_HOLD_RESUME="${HOLD_RESUME_MARKER:-}" \
    FAKE_RPC_COMPACT_MARKER="$ROOT/$run.compact-replied" \
    FAKE_RPC_SETTLE_MARKER="$ROOT/$run.settled-notice" \
    FAKE_RPC_RELEASE_ABORT="${RELEASE_ABORT_MARKER:-}" \
    FAKE_RPC_EXIT_MARKER="$ROOT/$run.die" \
    "$SRC" "$WORKTREE" "$PROMPT" "$run" > "$ROOT/$run.launch.log" 2>&1 < /dev/null
}
LAUNCH_PID=''
start_bg() { while_launch "$@" & LAUNCH_PID=$!; }
# A `resume` launch of an existing session: it reuses the same `<run>.ctl`
# directory (and its inbox) as the run it resumes.
while_launch_resume() { # $1 = run, $2 = scenario, $3 = session id, rest = env
  local run=$1 scenario=$2 session=$3
  shift 3
  env "${TRANSPORT_ENV[@]}" "$@" PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_OD_STATE="$STATE" \
    PI_LIVE=0 \
    FAKE_RPC_SCENARIO="$scenario" FAKE_RPC_SESSION_ID="$session" \
    FAKE_RPC_ARGV0_LOG="$ARGV0_LOG" \
    FAKE_RPC_ARGV_LINE_LOG="$ARGV_LINE_LOG" \
    FAKE_RPC_STDIN_LOG="$STDIN_LOG" FAKE_RPC_ENV_LOG="$ENV_LOG" FAKE_RPC_UI_LOG="$UI_LOG" \
    FAKE_RPC_OUT_LOG="$ROOT/$run.pi-out" \
    FAKE_RPC_COUNTER="$ROOT/$run.counter" FAKE_RPC_SEQUENCE_FILE="$ROOT/$run.sequence" \
    FAKE_RPC_PROMPT_SEEN="$ROOT/$run.prompt-seen" \
    FAKE_RPC_HOLD_RESUME="${HOLD_RESUME_MARKER:-}" \
    FAKE_RPC_COMPACT_MARKER="$ROOT/$run.compact-replied" \
    "$SRC" "$WORKTREE" "$PROMPT" "$run" resume "$session" \
    > "$ROOT/$run.launch.log" 2>&1 < /dev/null
}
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
wait_for_line() { # $1 file, $2 needle, $3 description
  local path=$1 needle=$2 what=$3 tries=0
  while ! grep -qF -- "$needle" "$path"; do
    tries=$((tries + 1))
    (( tries < 240 )) || fail "timed out waiting for $what (no '$needle' in ${path#"$ROOT"/})"
    sleep 0.05
  done
}
wait_gone() { # $1 path, $2 description -- the path disappears (bounded, event-driven)
  local path=$1 what=$2 tries=0
  while [[ -e $path ]]; do
    tries=$((tries + 1))
    (( tries < 240 )) || fail "timed out waiting for $what to disappear ($path)"
    sleep 0.05
  done
}

STDIN_BASE=1
stdin_mark() { STDIN_BASE=$(( $(wc -l < "$STDIN_LOG") + 1 )); }
stdin_window() { tail -n "+$STDIN_BASE" "$STDIN_LOG"; }
# A case that asserts a command did NOT reach pi must read its OWN window: the
# log is shared by every case of this suite, so a whole-log search matches a
# line of the same id shape from another run (the fixed ids used here are
# identical across cases). `absent_from_window` names that window explicitly.
absent_from_window() { # $1 needle, $2 description
  if stdin_window | grep -qF -- "$1"; then
    printf -- '--- the window this case covers (%s) ---\n' "${STDIN_LOG#"$ROOT"/}" >&2
    stdin_window >&2 || :
    fail "$2"
  fi
}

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
  local out=$1 status=0 candidate='' failing_run=''
  shift
  for candidate in "$@"; do
    [[ -d $RUNS/$candidate.ctl ]] && failing_run=$candidate
  done
  CTL_OUT=$out
  env PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$CTL" "$@" > "$out" 2>&1 || status=$?
  if (( status != 0 )); then
    # A failing control command must name its own reason: the caller's `fail`
    # then reports WHAT failed instead of only the exit status.
    printf -- '--- %s (exit %s) ---\n' "${out#"$ROOT"/}" "$status" >&2
    cat -- "$out" >&2 || :
    [[ -z $failing_run ]] || dump_run_control "$failing_run"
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

# A command file is written to a dot-prefixed TEMPORARY name and renamed into
# place, exactly like `pi-run-ctl.sh`/`send` does. Writing it straight to its
# final name lets the driver read a half-written file and reject it: a check
# that is meant to prove a rejection proves a race instead.
queue_command() { # $1 run, $2 id, $3 JSON body
  local run=$1 id=$2 body=$3
  printf '%s\n' "$body" > "$RUNS/$run.ctl/inbox/.$id.json.tmp"
  mv -- "$RUNS/$run.ctl/inbox/.$id.json.tmp" "$RUNS/$run.ctl/inbox/$id.json"
}
run_failed() { # $1 run, $2 description
  local err=''
  [[ -s $RUNS/$1.err ]] && err=$(tail -n 3 -- "$RUNS/$1.err")
  cat "$ROOT/$1.launch.log" >&2
  fail "$2 (driver stderr: ${err:-empty})"
}
dump_run_control() { # $1 run: the control channel of a case that failed mid-way
  local run=$1
  printf -- '--- %s journal ---\n' "$run" >&2
  cat -- "$RUNS/$run.control.journal" >&2 || :
  printf -- '--- %s results ---\n' "$run" >&2
  ls -la -- "$RUNS/$run.ctl/results" >&2 || :
  printf -- '--- %s inbox ---\n' "$run" >&2
  ls -la -- "$RUNS/$run.ctl/inbox" >&2 || :
  printf -- '--- %s control dir ---\n' "$run" >&2
  ls -la -- "$RUNS/$run.ctl" >&2 || :
  printf -- '--- %s what pi READ ---\n' "$run" >&2
  tail -n 40 -- "$STDIN_LOG" >&2 || :
  printf -- '--- %s what the fake pi EMITTED ---\n' "$run" >&2
  cat -- "$ROOT/$run.pi-out" >&2 || :
  printf -- '--- %s stream ---\n' "$run" >&2
  cat -- "$RUNS/$run.jsonl" >&2 || :
  printf -- '--- %s completion ---\n' "$run" >&2
  cat -- "$RUNS/$run.done" >&2 || :
  printf -- '--- %s stderr ---\n' "$run" >&2
  cat -- "$RUNS/$run.err" >&2 || :
  printf -- '--- %s events ---\n' "$run" >&2
  cat -- "$RUNS/$run.events" >&2 || :
  printf -- '--- %s launch log ---\n' "$run" >&2
  cat -- "$ROOT/$run.launch.log" >&2 || :
}

# --- 1. an implementer run over rpc, start to finish -------------------------
stdin_mark
run=success-rpc
start_bg "$run" success
wait_bg "$run" 0
argv_elements
assert_rpc_base 'implementer success'
assert_implementer_extensions 'implementer success'
argv_has_pair --model 'opendesign_volker/deepseek-v4.1-flash-eco-1214' 'implementer success: the model is not selected'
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
[[ -f $RUNS/$run.control.journal ]] || fail 'implementer success: no control journal was written'
# M1: the journal is `<run>.control.JOURNAL`, never `*.jsonl`, so `runs/*.jsonl`
# (ctl-status.sh, resume-usage-limited.sh, pi-impl.sh's session scan) sees the
# run's stream and nothing else. One phantom match would list this run twice,
# once with no `.done`, and take one of ctl-status.sh's 20 slots.
streams=()
for candidate in "$RUNS"/*.jsonl; do
  streams+=("${candidate##*/}")
done
[[ ${#streams[@]} == 1 && ${streams[0]} == "$run.jsonl" ]] \
  || fail "the runs dir holds more than this run's stream: ${streams[*]}"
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
# Two cases: an idle run (no command is sent, only the driver's own get_state) and
# a LIVE run whose `state` answer a check can read. `FAKE_RPC_MODEL_EXTRA` puts a
# sentinel INSIDE the model object, which is exactly where real pi keeps the
# request headers; the whitelist must cut it before it reaches the stream, the
# result file, the journal or stderr.
stdin_mark
run=secrets-rpc
sentinel='FAKE-SENTINEL-RPC-7011'
start_bg "$run" secrets FAKE_RPC_MODEL_EXTRA=',"headers":{"x-api-key":"'"$sentinel"'"}'
wait_bg "$run" 0
absent "$RUNS/$run.jsonl" "$sentinel" 'secrets: the get_state sentinel reached the run stream'
absent "$RUNS/$run.err" "$sentinel" 'secrets: the get_state sentinel reached stderr'
absent "$RUNS/$run.control.journal" "$sentinel" 'secrets: the get_state sentinel reached the control journal'
contains "$RUNS/$run.jsonl" '"isStreaming"' 'secrets: the whitelisted state facts are missing from the stream'
contains "$RUNS/$run.jsonl" '"sessionId"' 'secrets: the whitelisted session id is missing from the stream'
absent "$RUNS/$run.jsonl" '"sessionFile"' 'secrets: a non-whitelisted state field reached the stream'

stdin_mark
run=secrets-state
start_bg "$run" state-secret FAKE_RPC_MODEL_EXTRA=',"headers":{"x-api-key":"'"$sentinel"'"}'
wait_open "$run"
ctl_cmd "$ROOT/$run.state.out" --from tester "$run" state || fail 'secrets-state: the state command failed'
contains "$CTL_OUT" '"status":"done"' 'secrets-state: the state result is not done'
contains "$CTL_OUT" '"provider":"opendesign_volker"' 'secrets-state: the result carries no model provider'
absent "$CTL_OUT" "$sentinel" 'secrets-state: the sentinel reached the RESULT of a state command'
for file in "$RUNS/$run.jsonl" "$RUNS/$run.err" "$RUNS/$run.control.journal" "$ROOT/$run.launch.log"; do
  absent "$file" "$sentinel" "secrets-state: the sentinel reached ${file#"$ROOT"/}"
done
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'secrets-state: the closing abort failed'
wait_bg "$run" 0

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
# Every line the fake READ is a whole protocol record. `read -t` saves a PARTIAL
# line into its variable when the timeout expires mid-line (bash manual, `read
# -t`), so a truncating read hands the fake a fragment that matches no branch of
# `handle_line` and silently answers nothing -- the command the fragment belongs
# to is then never answered, and `send` times out. This case stands right here:
# it fails on the first `steer` the driver sends, exactly as the lost-record
# failure did.
while IFS= read -r record || [[ -n $record ]]; do
  [[ $record == \{*\} ]] \
    || fail "steer: pi read a truncated record: $record"
done < "$ROOT/$run.stdin"
contains "$CTL_OUT" '"status":"queued"' 'steer: the result is not queued'
contains "$CTL_OUT" '"ok":true' 'steer: the result is not ok'
contains "$ROOT/$run.stdin" '"type":"steer"' 'steer: the steer command did not reach pi'
contains "$ROOT/$run.stdin" 'check the failing test first' 'steer: the note text is not delivered to pi'
contains "$ROOT/$run.stdin" '[controller note | from tester' 'steer: the note carries no controller-note label'
contains "$RUNS/$run.control.journal" '"action":"steer"' 'steer: the control journal has no steer record'
contains "$RUNS/$run.control.journal" '"phase":"delivered"' 'steer: the journal never recorded the delivery'
absent "$RUNS/$run.control.journal" '"phase":"undelivered"' 'steer: a delivered steer was reported undelivered'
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
contains "$RUNS/$run.control.journal" '"phase":"undelivered"' 'abort: a queued steer was not reported undelivered'
# ... and it must be the DRIVER's own line, not the `clear_queue` payload's text:
# the detail names the state, so deleting that journal write cannot pass.
contains "$RUNS/$run.control.journal" 'accepted, never delivered' \
  'abort: the undelivered line does not say the note was accepted and never delivered'
contains "$RUNS/$run.control.journal" '"action":"steer"' 'abort: the undelivered line does not name the action'

# M3: `send` must not report a command as lost while its answer is still coming.
# The driver removes `<run>.ctl/open` when the run settles and only THEN drains
# the responses of commands it already sent; a poll in that window used to exit
# 3 ('the driver ended without a result') for an abort that was about to succeed.
# The fake holds the abort answer until the check releases it, so the window is
# a fact, not a race.
stdin_mark
run=ctl-slow-abort
settle_marker=$ROOT/$run.settled-notice
RELEASE_ABORT_MARKER=$ROOT/$run.abort-go
start_bg "$run" abort-hold
wait_open "$run"
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort & abort_pid=$!
wait_for_path "$settle_marker" 'the settle the aborted run emitted'
wait_for_line "$STDIN_LOG" '"type":"abort"' 'the fake to read the abort command'
# The settle is in, the abort answer is held: `open` is gone and the result is
# not there yet. That is exactly the window that produced the false exit 3.
wait_gone "$RUNS/$run.ctl/open" 'the open marker of the settled run'
: > "$RELEASE_ABORT_MARKER"
rc=0
wait "$abort_pid" || rc=$?
[[ $rc == 0 ]] || { cat "$ROOT/$run.abort.out" >&2; fail "M3: an abort that succeeded was reported with exit $rc, expected 0"; }
contains "$ROOT/$run.abort.out" '"status":"done"' 'M3: the abort result after the window is not done'
RELEASE_ABORT_MARKER=''
wait_bg "$run" 0
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "slow-abort: outcome is $(done_outcome "$run"), expected INCOMPLETE"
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
rc=0
ctl_cmd "$ROOT/$run.compact.out" --wait 20 --from tester "$run" compact 'focus on the open tests' || rc=$?
if (( rc != 0 )); then
  dump_run_control "$run"
  fail "compact: pi-run-ctl.sh compact failed (exit $rc)"
fi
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
ctl_cmd "$ROOT/$run.compact.out" --wait 20 --from tester "$run" compact || rc=$?
if (( rc != 3 )); then
  dump_run_control "$run"
  fail "compact-fail: send exited $rc, expected 3 for a failed compaction"
fi
contains "$CTL_OUT" '"status":"done"' 'compact-fail: the result is not done'
contains "$CTL_OUT" '"detail":"compaction failed: boom"' 'compact-fail: the result does not report the failure'
wait_bg "$run" 0
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" '"id":"drv-resume-1","type":"prompt"' 'compact-fail: no resume prompt was sent'
contains "$ROOT/$run.stdin" 'compaction failed: boom' 'compact-fail: the resume prompt does not report the failure'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-fail: outcome is $(done_outcome "$run"), expected SUCCESS"

# An abort during a compaction cycle ends it without a resume prompt: the run
# ends as settled instead. Two orders of the two answers, plus both commands
# taken in ONE inbox pass in either order.
#
# The fake answers the pending compact (`compact:false, error "aborted"`, real
# pi stops the compaction) and then the abort, with NO further `agent_settled`
# and no exit: only the compaction's OWN abort settle was emitted, inside the
# cycle. The driver has to end the run from that settle it already saw.
for variant in compact-abort compact-abort-reverse; do
  stdin_mark
  run=ctl-$variant
  base=20260101T000000Z
  start_bg "$run" "$variant"
  wait_open "$run"
  queue_command "$run" "$base-000000000001" \
    "{\"id\":\"$base-000000000001\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\",\"text\":\"compact now\"}"
  wait_for_path "$ROOT/$run.compact-replied" "the compaction command of $run to reach the fake pi"
  queue_command "$run" "$base-000000000002" \
    "{\"id\":\"$base-000000000002\",\"action\":\"abort\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:01Z\"}"
  wait_bg "$run" 0 || run_failed "$run" 'compact-abort: the run did not end after an abort during the cycle'
  stdin_window > "$ROOT/$run.stdin"
  contains "$RUNS/$run.ctl/results/$base-000000000001.json" '"ok":false' \
    "$variant: the stopped compaction is not reported as a failure"
  contains "$RUNS/$run.ctl/results/$base-000000000002.json" '"status":"done"' \
    "$variant: the abort result is not done"
  absent "$ROOT/$run.stdin" 'drv-resume' "$variant: a resume prompt was sent after an abort"
  [[ $(done_outcome "$run") == INCOMPLETE ]] \
    || fail "$variant: outcome is $(done_outcome "$run"), expected INCOMPLETE"
done

# Both commands in ONE inbox pass, abort first: the abort flag must reject the
# compact that is taken in the same pass with it, instead of starting a cycle
# whose answers nobody would wait for.
stdin_mark
run=ctl-one-pass
base=20260101T000000Z
start_bg "$run" compact-abort
wait_open "$run"
queue_command "$run" "$base-000000000005" \
  "{\"id\":\"$base-000000000005\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
queue_command "$run" "$base-000000000004" \
  "{\"id\":\"$base-000000000004\",\"action\":\"abort\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:01Z\"}"
# The abort sorts first (000000000004 < 000000000005), so one pass takes it
# before the compact.
wait_bg "$run" 0 || run_failed "$run" 'one-pass: the run did not end after abort+compact in one pass'
stdin_window > "$ROOT/$run.stdin"
contains "$RUNS/$run.ctl/results/$base-000000000004.json" '"status":"done"' 'one-pass: the abort result is not done'
contains "$RUNS/$run.ctl/results/$base-000000000005.json" '"status":"rejected"' 'one-pass: the compact was not rejected'
contains "$RUNS/$run.ctl/results/$base-000000000005.json" 'abort requested' \
  'one-pass: the rejection does not say an abort was requested'
absent "$ROOT/$run.stdin" 'drv-resume' 'one-pass: a resume prompt was sent after an abort'
absent "$ROOT/$run.stdin" '"type":"compact"' 'one-pass: the rejected compact reached pi'
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "one-pass: outcome is $(done_outcome "$run"), expected INCOMPLETE"

# An abort that arrives while the compaction's resume prompt is sent and NOT
# yet answered stays in the inbox, like a `steer` (it may only act on an active
# run). Once the resume is answered, the abort is taken and ends the run.
stdin_mark
run=ctl-abort-in-cycle
base=20260101T000000Z
compact_id=$base-000000000006
abort_id=$base-000000000007
HOLD_RESUME_MARKER=$ROOT/$run.resume-go
start_bg "$run" compact-hold
wait_open "$run"
queue_command "$run" "$compact_id" \
  "{\"id\":\"$compact_id\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
wait_for_path "$ROOT/$run.compact-replied" 'the compaction response of the fake pi'
queue_command "$run" "$abort_id" \
  "{\"id\":\"$abort_id\",\"action\":\"abort\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:01Z\"}"
# A `state` round trip proves the driver HAS served the inbox while the resume
# answer was still held: the abort is held back, not merely not yet read.
ctl_cmd "$ROOT/$run.state.out" --from tester "$run" state \
  || fail 'abort-in-cycle: the state command during the held cycle failed'
[[ -f $RUNS/$run.ctl/inbox/$abort_id.json ]] \
  || fail 'abort-in-cycle: the abort did not stay in the inbox while the resume answer was held'
absent_from_window "ctl-$abort_id" 'abort-in-cycle: the abort reached pi before the resume was answered'
: > "$ROOT/$run.resume-go"
HOLD_RESUME_MARKER=''
wait_bg "$run" 0 || run_failed "$run" 'abort-in-cycle: the run did not end after the abort'
contains "$RUNS/$run.ctl/results/$abort_id.json" '"status":"done"' 'abort-in-cycle: the taken abort result is not done'
contains "$RUNS/$run.ctl/results/$compact_id.json" '"status":"done"' 'abort-in-cycle: the compact result is not done'
contains "$RUNS/$run.control.journal" 'compaction succeeded' 'abort-in-cycle: the journal does not record the compaction result'
[[ $(done_outcome "$run") == INCOMPLETE ]] || fail "abort-in-cycle: outcome is $(done_outcome "$run"), expected INCOMPLETE"

# A steer queued during the cycle is HELD in the inbox until the cycle ends AND
# a run is active again; a `state` round trip while the resume answer is still
# held proves both: the file is still there and the fake received no steer.
stdin_mark
run=ctl-compact-steer
base=20260101T000000Z
HOLD_RESUME_MARKER=$ROOT/$run.resume-go
start_bg "$run" compact-hold
wait_open "$run"
queue_command "$run" "$base-000000000003" \
  "{\"id\":\"$base-000000000003\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
wait_for_path "$ROOT/$run.compact-replied" 'the compaction response of the fake pi'
queue_command "$run" "$base-000000000004" \
  "{\"id\":\"$base-000000000004\",\"action\":\"steer\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:02Z\",\"text\":\"after the compaction\"}"
# A command that is NOT held proves the driver is still serving the inbox.
ctl_cmd "$ROOT/$run.state.out" --from tester "$run" state \
  || fail 'compact-steer: the state command during the held cycle failed'
contains "$CTL_OUT" '"status":"done"' 'compact-steer: the state result during the cycle is not done'
# The steer file is there BEFORE the cycle ends: it may only reach pi after it.
[[ -f $RUNS/$run.ctl/inbox/$base-000000000004.json ]] \
  || fail 'compact-steer: the steer did not stay in the inbox during the cycle'
absent_from_window "\"id\":\"ctl-$base-000000000004\"" 'compact-steer: the held steer reached the fake pi during the cycle'
: > "$ROOT/$run.resume-go"
HOLD_RESUME_MARKER=''
wait_bg "$run" 0 || run_failed "$run" 'compact-steer: the run did not end'
stdin_window > "$ROOT/$run.stdin"
resume_line=$(grep -n -F -- '"id":"drv-resume-1"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
steer_line=$(grep -n -F -- '"type":"steer"' "$ROOT/$run.stdin" | head -n 1 | cut -d: -f1)
[[ -n $resume_line && -n $steer_line ]] || fail 'compact-steer: the resume prompt or the steer is missing'
(( steer_line > resume_line )) || fail 'compact-steer: the steer was sent before the compaction cycle ended'
contains "$RUNS/$run.control.journal" '"phase":"delivered"' 'compact-steer: the held steer was never delivered'
contains "$RUNS/$run.ctl/results/$base-000000000004.json" '"status":"queued"' \
  'compact-steer: the held steer result is not queued'
[[ $(done_outcome "$run") == SUCCESS ]] || fail "compact-steer: outcome is $(done_outcome "$run"), expected SUCCESS"

# --- 6. invalid commands, send refusals and a timeout ------------------------
stdin_mark
run=ctl-invalid
start_bg "$run" wait
wait_open "$run"
bad_sender=20260101T000000Z-00000000000a
trailing_sender=20260101T000000Z-00000000000e
oversize=20260101T000000Z-00000000000b
symlink=20260101T000000Z-00000000000c
unknown=20260101T000000Z-00000000000d
bad_created=20260101T000000Z-00000000000f
queue_command "$run" "$bad_sender" "{\"id\":\"$bad_sender\",\"action\":\"steer\",\"from\":\"-bad\",\"created\":\"2026-01-01T00:00:00Z\",\"text\":\"x\"}"
# L4: `^...$` with re.match accepts a trailing newline. A sender that ends in
# one must be REFUSED, not silently trimmed by the pattern.
queue_command "$run" "$trailing_sender" "{\"id\":\"$trailing_sender\",\"action\":\"steer\",\"from\":\"tester\n\",\"created\":\"2026-01-01T00:00:00Z\",\"text\":\"x\"}"
printf -v huge '%*s' 40000 ''
queue_command "$run" "$oversize" "{\"id\":\"$oversize\",\"action\":\"steer\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\",\"text\":\"${huge// /x}\"}"
printf '{"id":"%s","action":"steer","from":"tester","created":"2026-01-01T00:00:00Z","text":"x"}\n' "$symlink" \
  > "$ROOT/$symlink.json"
ln -s "$ROOT/$symlink.json" "$RUNS/$run.ctl/inbox/$symlink.json"
queue_command "$run" "$unknown" "{\"id\":\"$unknown\",\"action\":\"dance\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
# L4: `created` must be the ISO UTC form `send` writes: it goes into the
# controller-note label the agent reads, so anything else is rejected.
queue_command "$run" "$bad_created" "{\"id\":\"$bad_created\",\"action\":\"steer\",\"from\":\"tester\",\"created\":\"yesterday\",\"text\":\"x\"}"
for id in "$bad_sender" "$trailing_sender" "$oversize" "$symlink" "$unknown" "$bad_created"; do
  wait_for_path "$RUNS/$run.ctl/results/$id.json" "the rejection result for $id"
  contains "$RUNS/$run.ctl/results/$id.json" '"status":"rejected"' "invalid command $id was not rejected"
  [[ ! -e $RUNS/$run.ctl/inbox/$id.json ]] || fail "invalid command $id was left in the inbox"
done
contains "$RUNS/$run.ctl/results/$trailing_sender.json" 'invalid sender' \
  'L4: a sender with a trailing newline is not refused as an invalid sender'
contains "$RUNS/$run.ctl/results/$bad_created.json" 'created is not' \
  "L4: a non-ISO created time is not refused"
contains "$RUNS/$run.control.journal" '"phase":"rejected"' 'invalid commands: the journal records no rejection'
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
# AGC-50 part 3: a run launched on the PRINT transport has no control directory BY DESIGN. The old
# text ("no live control directory") read as "dead or broken" and blamed an alive run, collapsing
# three distinct states into one sentence. With the launch's `.transport` recorded, the refusal must
# say WHICH case it is. Asserted both ways: the print run gets the transport sentence and NOT the
# dead-run one, and an unrecorded run still gets the dead-run one.
printf 'print\n' > "$RUNS/print-transport.transport"
rc=0
ctl_cmd "$ROOT/print.send.out" --from tester print-transport state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: a print-transport run was not refused with exit 2 (got $rc)"
contains "$ROOT/print.send.out" 'launched on the PRINT transport' \
  'send-refusals: a print-transport run is named as unsteerable BY DESIGN'
contains "$ROOT/print.send.out" 'not because it is dead or broken' \
  'send-refusals: the print-transport refusal explicitly refuses to blame the run'
not_contains "$ROOT/print.send.out" 'no live control directory' \
  'send-refusals: an alive print-transport run must not be reported as a dead one'
rc=0
ctl_cmd "$ROOT/no-transport.send.out" --from tester unrecorded-run state || rc=$?
[[ $rc == 2 ]] || fail "send-refusals: an unrecorded run was not refused (got $rc)"
contains "$ROOT/no-transport.send.out" 'no live control directory' \
  'send-refusals: a run with NO transport record still gets the dead-run message'

# A command nobody answers keeps `send` polling until its budget. L6: the
# message says what is TRUE -- the file is still in the inbox, so it is still
# queued; a command that was already sent says so instead (the next case).
#
# A `steer` queued while a compaction cycle is open is HELD in the inbox (it may
# only act on a run that is active again), which is exactly a file that is still
# queued when its sender's --wait runs out.
stdin_mark
run=ctl-timeout
base=20260101T000000Z
HOLD_RESUME_MARKER=$ROOT/$run.resume-go
start_bg "$run" compact-hold
wait_open "$run"
queue_command "$run" "$base-000000000009" \
  "{\"id\":\"$base-000000000009\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
wait_for_path "$ROOT/$run.compact-replied" 'the compaction response of the fake pi'
rc=0
ctl_cmd "$ROOT/$run.steer.out" --wait 1 --from tester "$run" steer 'held note' || rc=$?
[[ $rc == 4 ]] || fail "timeout: send exited $rc, expected 4"
contains "$CTL_OUT" 'still queued in the inbox' 'timeout: the message does not say the command stays queued'
# The file IS still there: that is why the message may say so.
grep -lF -- 'held note' "$RUNS/$run.ctl/inbox"/*.json > /dev/null \
  || fail 'timeout: no command file was left queued to justify the message'
# A result nobody wrote cannot appear: the run must still be open here, so the
# timeout did not come from a dead driver.
[[ -e $RUNS/$run.ctl/open ]] || fail 'timeout: the run was not live when the command timed out'
# Release the held resume, then close the cycle's run with the steer it takes.
: > "$HOLD_RESUME_MARKER"
HOLD_RESUME_MARKER=''
wait_bg "$run" 0

# L6: a command the driver TOOK (it is gone from the inbox) but pi never answered
# is NOT still queued: the timeout must say it was sent to pi and has no result
# yet. `slow-state` never answers a `state`, so the driver takes the file and the
# timeout reads the real file state.
stdin_mark
run=ctl-timeout-sent
start_bg "$run" slow-state
wait_open "$run"
rc=0
ctl_cmd "$ROOT/$run.state.out" --wait 1 --from tester "$run" state || rc=$?
[[ $rc == 4 ]] || fail "timeout-sent: send exited $rc, expected 4"
contains "$CTL_OUT" 'sent to pi, no result yet' 'L6: a sent command is still reported as queued in the inbox'
absent "$CTL_OUT" 'still queued in the inbox' 'L6: a sent command is still claimed to be queued in the inbox'
ctl_cmd "$ROOT/$run.abort.out" --from tester "$run" abort || fail 'timeout-sent: the closing abort failed'
wait_bg "$run" 0

# --- 7. a dialog is cancelled, a notification is not answered ----------------
stdin_mark
run=dialog-rpc
start_bg "$run" dialog
wait_bg "$run" 0
contains "$UI_LOG" '"id":"ui-select-1"' 'dialog: the select dialog was not answered'
contains "$UI_LOG" '"cancelled":true' 'dialog: the dialog answer is not a cancellation'
absent "$UI_LOG" 'ui-notify-1' 'dialog: a fire-and-forget notification was answered'
contains "$RUNS/$run.control.journal" '"phase":"ui-cancelled"' 'dialog: the journal records no cancelled dialog'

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

# An empty (or unset) value keeps the print argv byte for byte. The fixture's
# `.env.controller` carries NO PI_TRANSPORT line (deleted at its copy above), so
# with no caller value and no host file value the wrapper's own fallback decides:
# that is the mechanism under test, not a value the estate ships.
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
# PI_THINKING; an unset caller takes the file's value, and an explicitly EMPTY
# caller value also takes the file's value (L8: only a NON-EMPTY caller value
# wins -- `print` is the default only when nothing anywhere names rpc).
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
printf 'PI_TRANSPORT="print"\n' >> "$CONTROLLER_ROOT/controller.local.env"
run=precedence-rpc
start_bg "$run" success
wait_bg "$run" 0
argv_elements
argv_has_pair --mode rpc 'precedence: the caller PI_TRANSPORT=rpc lost to controller.local.env'
# The file says rpc here: an unset caller AND an explicitly empty caller both
# take it. With `print` in the file this case could not fail (`print` is the
# wrapper's empty/unset fallback), which is what the review objected to.
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"
printf 'PI_TRANSPORT="rpc"\n' >> "$CONTROLLER_ROOT/controller.local.env"
TRANSPORT_ENV=()
run=precedence-file-rpc
start_bg "$run" success
wait_bg "$run" 0
argv_elements
argv_has_pair --mode rpc 'precedence: the rpc value of controller.local.env did not reach an unset caller launch'
run=precedence-empty-rpc
start_bg "$run" success PI_TRANSPORT=
wait_bg "$run" 0
argv_elements
argv_has_pair --mode rpc 'L8: an explicitly EMPTY caller PI_TRANSPORT beat controller.local.env'
# Print mode IS `-p --mode json`: the file's `print` must reach the launch as
# exactly that pair, and an empty caller must NOT turn rpc into print.
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"
printf 'PI_TRANSPORT="print"\n' >> "$CONTROLLER_ROOT/controller.local.env"
run=precedence-file-print
start_bg "$run" success
wait_bg "$run" 0
argv_elements
argv_has -p 'precedence: the value of controller.local.env did not reach the launch'
argv_has_pair --mode json 'precedence: the print launch did not name --mode json'
sed -i '$d' "$CONTROLLER_ROOT/controller.local.env"
# No transport in the file check below? The file is back to its own content.
# The precedence block above emptied TRANSPORT_ENV to prove the file's value
# reaches an unset caller: halting here left every case below in PRINT mode,
# where a run has no control directory at all. Restore the suite's default.
TRANSPORT_ENV=(PI_TRANSPORT=rpc)

# --- 5b. an end leaves nothing behind and loses no record -------------------
# H2/M2: a command file that is still in the inbox when a run ends is removed
# and answered, a command already taken is answered `failed`, and a
# dot-prefixed temporary file belongs to a sender that is STILL WRITING (L5),
# so it is neither removed nor answered.
#
# A child that dies while a command file is HELD in the inbox (a `steer`
# during a compaction cycle) and a dot-prefixed temporary file is present: the
# held file is removed and answered `rejected`/`stale` with its sender, action
# and text in the journal, and the temporary file is left to its writer (L5).
stdin_mark
run=ctl-exit-held
base=20260101T000000Z
tmp_id=$base-000000000033
held_id=$base-000000000032
HOLD_RESUME_MARKER=$ROOT/$run.resume-go
# The marker that makes the fake die is this run's OWN path, set by `while_launch`
# for every launch: the check only has to touch it.
EXIT_MARKER=$ROOT/$run.die
start_bg "$run" compact-hold
wait_open "$run"
queue_command "$run" "$base-000000000031" \
  "{\"id\":\"$base-000000000031\",\"action\":\"compact\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:00Z\"}"
wait_for_path "$ROOT/$run.compact-replied" 'the compaction response of the fake pi'
queue_command "$run" "$held_id" \
  "{\"id\":\"$held_id\",\"action\":\"steer\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:02Z\",\"text\":\"held note\"}"
printf 'half a command' > "$RUNS/$run.ctl/inbox/.$tmp_id.json.tmp"
: > "$EXIT_MARKER"
wait_bg "$run" 1 || run_failed "$run" 'exit-held: the driver did not exit with the child status'
contains "$RUNS/$run.ctl/results/$held_id.json" '"status":"rejected"' \
  'exit-held: the held steer got no rejected result'
contains "$RUNS/$run.control.journal" '"action":"steer"' 'exit-held: the held steer got no journal line'
contains "$RUNS/$run.control.journal" 'held note' 'exit-held: the held steer journal line carries no text'
contains "$RUNS/$run.control.journal" '"from":"tester"' 'exit-held: the journal line carries no sender'
[[ -e $RUNS/$run.ctl/inbox/$held_id.json ]] && fail 'exit-held: a held steer file survived the end'
[[ -f $RUNS/$run.ctl/inbox/.$tmp_id.json.tmp ]] || fail "L5: the sender's temporary file was removed by the driver"
[[ ! -e $RUNS/$run.ctl/results/.$tmp_id.json ]] || fail 'L5: a dot-prefixed temporary was answered'
absent "$RUNS/$run.control.journal" "$tmp_id" 'L5: a dot-prefixed temporary reached the journal'
absent_from_window "ctl-$held_id" 'exit-held: a file the driver never took was executed'
contains "$RUNS/$run.err" 'pi exited' 'exit-held: the driver does not say the child exited'
[[ $(done_outcome "$run") == ERROR ]] || fail "exit-held: outcome is $(done_outcome "$run"), expected ERROR"

# The child-gone path also answers a command it TOOK and never got an answer
# for: `failed`, with a journal line (the abort answer is held by the fake, and
# the child then dies).
stdin_mark
run=ctl-child-open
abort_marker=$ROOT/$run.die
settle_marker=$ROOT/$run.settled-notice
abort_id=$base-000000000036
start_bg "$run" abort-hold
wait_open "$run"
queue_command "$run" "$abort_id" \
  "{\"id\":\"$abort_id\",\"action\":\"abort\",\"from\":\"tester\",\"created\":\"2026-01-01T00:00:06Z\"}"
wait_for_path "$settle_marker" 'the settle the aborted run emitted'
wait_for_line "$STDIN_LOG" "\"type\":\"abort\"" 'the fake to read the abort command'
# The abort answer is still held: the command is taken and unanswered when the
# child dies.
: > "$abort_marker"
rc=0
wait "$LAUNCH_PID" || rc=$?
if [[ $rc != 1 ]]; then
  # A wrong exit status here says nothing about WHY: dump the case's whole
  # control channel (journal, results, what pi read and emitted, stream, .done).
  dump_run_control "$run"
  fail "child-open: the driver exited $rc, expected 1"
fi
contains "$RUNS/$run.ctl/results/$abort_id.json" '"status":"failed"' \
  'child-open: a taken command got no failed result when the child exited'
contains "$RUNS/$run.control.journal" '"action":"abort"' 'child-open: the taken command got no journal line'
contains "$RUNS/$run.control.journal" '"ok":false' 'child-open: the journal line is not a failure'
[[ -f $RUNS/$run.control.journal ]] || fail 'child-open: no journal was written'
[[ $(done_outcome "$run") == ERROR ]] || fail "child-open: outcome is $(done_outcome "$run"), expected ERROR"

# H2: files already in `inbox/` when the run STARTS are journalled, answered
# `rejected`/`stale` and removed -- never executed. This is reachable without a
# crash: an empty-completion continuation and a `resume` launch reuse the SAME
# `<run>.ctl` directory, so a command left over from the previous child is
# still there when the next one starts.
base=20260101T000000Z
stale_id=$base-000000000041
run2=ctl-stale-start
mkdir -p "$RUNS/$run2.ctl/inbox"
printf '{"id":"%s","action":"compact","from":"tester","created":"2026-01-01T00:00:04Z","text":"queued before the run"}\n' "$stale_id" \
  > "$RUNS/$run2.ctl/inbox/$stale_id.json"
# A `resume` launch is REFUSED for a session id no record names
# (`cannot resume unknown pi session id`), so this case records the same
# <run>.thread a finished run leaves behind. Without it the wrapper exits 2
# before pi starts and the check would report a missing answer for a run that
# never began.
printf '%s\n' "$run2-session" > "$RUNS/$run2.thread"
stdin_mark
rc=0
while_launch_resume "$run2" success "$run2-session" || rc=$?
if (( rc != 0 )); then
  cat "$ROOT/$run2.launch.log" >&2 || :
  fail "stale-start: the resume launch exited $rc"
fi
contains "$RUNS/$run2.ctl/results/$stale_id.json" '"status":"rejected"' \
  'stale-start: a file already in the inbox at start was not answered'
contains "$RUNS/$run2.ctl/results/$stale_id.json" '"detail":"stale"' \
  'stale-start: the answer does not say the command was stale'
[[ -e $RUNS/$run2.ctl/inbox/$stale_id.json ]] && fail 'stale-start: a stale file survived the start'
contains "$RUNS/$run2.control.journal" '"from":"tester"' 'stale-start: the stale journal line carries no sender'
contains "$RUNS/$run2.control.journal" 'queued before the run' 'stale-start: the stale journal line carries no text'
contains "$RUNS/$run2.control.journal" '"action":"compact"' 'stale-start: the stale journal line carries no action'
absent_from_window "ctl-$stale_id" 'stale-start: a stale file was executed'
[[ $(done_outcome "$run2") == SUCCESS ]] || fail "stale-start: outcome is $(done_outcome "$run2"), expected SUCCESS"

# A resume prompt pi REFUSES ends the run there, without losing the run's own
# records.
stdin_mark
run=ctl-reject-resume
base=20260101T000000Z
start_bg "$run" reject-resume
wait_open "$run"
# The compact is sent through the real `send` path (no hand-written file):
# `queue_command` here would add a SECOND command the check then sends, and
# that one arrives after the refused resume has already ended the run -- it is
# swept `stale` and `send` reports exit 3 for a run it never got to join.
ctl_cmd "$ROOT/$run.compact.out" --from tester "$run" compact || fail 'reject-resume: the compact command failed'
wait_bg "$run" 1 || run_failed "$run" 'reject-resume: a refused resume prompt did not fail the run'
stdin_window > "$ROOT/$run.stdin"
contains "$ROOT/$run.stdin" '"id":"drv-resume-1","type":"prompt"' 'reject-resume: no resume prompt was sent'
contains "$RUNS/$run.err" 'resume prompt' 'reject-resume: the driver does not name the refused resume'
[[ $(done_outcome "$run") == ERROR ]] || fail "reject-resume: outcome is $(done_outcome "$run"), expected ERROR"

# Records pi wrote BEFORE an error exit still reach the stream, and the driver
# reports the child's own status.
stdin_mark
run=rpc-exit-record
rc=0
while_launch "$run" exit-record FAKE_RPC_RC=7 || rc=$?
[[ $rc == 7 ]] || fail "exit-record: the driver exited $rc, expected the child's 7"
contains "$RUNS/$run.jsonl" '"type":"agent_start"' 'exit-record: the record pi wrote before dying was lost'
contains "$RUNS/$run.err" 'pi exited' 'exit-record: the driver printed no message about the dead child'
[[ -f $RUNS/$run.control.journal ]] || fail 'exit-record: no control journal was created'

# A forced reuse of a name retires the control directory and the journal too.
TRANSPORT_ENV=(PI_TRANSPORT=rpc)
run=retire-rpc
start_bg "$run" success
wait_bg "$run" 0
[[ -d $RUNS/$run.ctl ]] || fail 'retire: the first run left no control directory to retire'
[[ -f $RUNS/$run.control.journal ]] || fail 'retire: the first run left no control journal to retire'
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
# `retire-rpc.control.journal` the journal. Nothing is renamed on the way in.
[[ -d $archive/$run.ctl ]] || fail 'retire: the retired records do not include the control directory'
[[ -f $archive/$run.control.journal ]] || fail 'retire: the retired records do not include the control journal'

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
