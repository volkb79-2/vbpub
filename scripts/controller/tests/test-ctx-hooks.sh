#!/usr/bin/env bash
# Offline tests for scripts/controller/hooks/ctx-hooks.py using fixture hook
# JSON and a fake extract command. No session, no network, no real transcript.
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes. Relying on the caller ("run it with env -u") moved the
# same defect into the operator's shell, where it read as a product bug.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
# CTL_REGISTER_DEFERRED is exported by a managed launch (this checkout's own pane carries it);
# the deferred-ownership witnesses below set it explicitly on their own run lines, so an
# ambient value must not answer for the default-registration checks.
unset CTL_REGISTER_DEFERRED
# The hook reads CTX_* tuning and ~/.claude/settings.json: neither the caller's
# environment nor its real HOME may decide what is judged here.
while IFS= read -r name; do unset "$name"; done < <(compgen -v | grep -E '^CTX_|^CLAUDE_PROJECT_DIR$' | grep -vx CTX_HOOKS_SCRIPT)
# PI_CTL_NAME is a managed pane's TOPIC carrier and the hook derives the plan path from it
# (AGC-43). An ambient value would decide which plan file this test judges, so it is cleared too.
unset PI_CTL_NAME
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
HOOKS=${CTX_HOOKS_SCRIPT:-$SCRIPT_DIR/../hooks/ctx-hooks.py}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-ctx-hooks-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
# CTL-184: the CTL-169 block's success branch called `pass`, which no other helper in this file
# provides (only test-claude-job.sh and test-remote-gate.sh define it). Every GREEN run therefore
# printed `line 815: pass: command not found` and exited 0 anyway: the assertion still ran and its
# else-branch still called the real `fail`, but a witness that cannot SAY it passed is one nobody
# can audit. One definition, and the success sentence is now the assertion's own evidence.
pass() { echo "ok: $*"; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
matches() { grep -qE -- "$2" "$1" || fail "$3 (no match: $2)"; }
not_contains() {
  local needle=$1 description=$2
  shift 2
  ! grep -qF -- "$needle" "$@" || fail "$description (unexpected: $needle)"
}

export HOME=$ROOT/home
mkdir -p "$HOME/.claude"
export CONTROLLER_HOME=$ROOT/controller-home
STATE=$ROOT/state
TRANSCRIPT=$ROOT/session.jsonl
BIN=$ROOT/bin
mkdir -p "$STATE" "$BIN"
# The estate collector the PostToolUse hook spawns (AGC-52 step 3). It is CONFIGURED here, once,
# so every pre-existing post-tool-use witness stays byte-compatible: the first successful
# collection records a silent BASELINE, and an unchanged estate never speaks. The witnesses that
# need a CHANGED estate or a FAILING collector override CTX_ESTATE_CMD for that one call.
export FAKE_ESTATE_LOG=$ROOT/estate-argv.log
: > "$FAKE_ESTATE_LOG"
cat > "$BIN/fake-estate" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_ESTATE_LOG"
printf 'PHASE fixture control\nDIGEST 0: nothing needs a look\n'
SH
chmod +x "$BIN/fake-estate"
export CTX_ESTATE_CMD=$BIN/fake-estate
# A call that names no --state-dir would resolve to the `.controller-state` of the checkout that holds the
# script, and a run from the main checkout would append to the LIVE hook log. Every call here gets this
# throwaway directory instead; the checks that test the walk-up and the script-repo fallback clear it.
export CTX_STATE_DIR=$ROOT/state-default

# A transcript whose last assistant usage says the context is 150k tokens.
python3 - "$TRANSCRIPT" <<'PY'
import json
import sys

records = [
    {"type": "user", "uuid": "u1", "timestamp": "2026-11-15T09:00:00Z",
     "message": {"role": "user", "content": "Controller goal fixture."}},
]
for fill in (60_000, 150_000):
    records.append({"type": "assistant", "uuid": f"a{fill}",
                    "timestamp": "2026-11-15T09:01:00Z",
                    "message": {"role": "assistant", "id": f"m{fill}",
                                "content": [{"type": "text", "text": "prose"}],
                                "usage": {"input_tokens": fill,
                                          "cache_read_input_tokens": 0,
                                          "cache_creation_input_tokens": 0}}})
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    for record in records:
        handle.write(json.dumps(record) + "\n")
PY

# Fake extract: honours --since and prints a readback document with a marker.
# It also answers `extract --help` the way the installed tool does: the options it
# OFFERS come from FAKE_EXTRACT_OFFERS (unset: all three newer ones; set-but-empty:
# none, which is the shipped nyxloom 0.13.0 shape), and a real call that carries one
# it does not offer exits 2 with the real tool's "unrecognized arguments" message.
# Help calls go to their own log, so FAKE_EXTRACT_LOG holds REAL calls only.
cat > "$BIN/fake-extract" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
offers=${FAKE_EXTRACT_OFFERS-"--tail-prose-tokens --goal-file --goal-prompt"}
if [[ ${2:-} == --help ]]; then
  printf '%s\n' "$*" >> "${FAKE_EXTRACT_HELP_LOG:-/dev/null}"
  printf 'usage: fake-extract extract SESSION [options]\n'
  for name in --preset --budget-tokens --since --redact-pattern --no-color $offers; do
    printf '  %s\n' "$name"
  done
  exit "${FAKE_EXTRACT_HELP_RC:-0}"
fi
printf '%s\n' "$*" >> "$FAKE_EXTRACT_LOG"
unknown=''
for name in --tail-prose-tokens --goal-file --goal-prompt; do
  if [[ " $offers " != *" $name "* && " $* " == *" $name "* ]]; then
    unknown=${unknown:+$unknown }$name
  fi
done
if [[ -n $unknown ]]; then
  printf '[ERROR] fake-extract extract: unrecognized arguments: %s\n' "$unknown" >&2
  printf 'usage: fake-extract extract SESSION [options]\n' >&2
  exit 2
fi
# The marker shape the REAL extract emits. Measured 2026-12-14 against nyxloom's
# `--preset readback`: the document carries the render footer
# `<!-- nyxloom-extract: format=… marker=<m> … -->` and NO `[readback marker: …]` line, so a
# fixture is honest only if it omits the bracket form too. FAKE_EXTRACT_BRACKET_MARKER=1 emits
# the layout-preset bracket line as well, to keep the second supported shape covered.
body=$(cat <<'TX'
## Goal of the session (anchor -- included once per read-back, never truncated)
OPERATOR: Controller goal fixture.
## Delta since the previous read-back
fake light+darkness: secret-token-fixture must never appear
TX
)
# EXACTLY ONE marker shape per run, so each shape is witnessed by a document that carries only it:
# a fixture with both would let the footer satisfy the bracket assertion and vice versa (measured
# 2026-12-14: a bracket-only mutation passed the bracket witness until the fixture was split).
if [[ -n ${FAKE_EXTRACT_BRACKET_MARKER:-} ]]; then
  payload="$body"$'\n[readback marker: fake-marker-7]'
else
  payload="$body"$'\n<!-- nyxloom-extract: format=claude-code marker=fake-marker-7 placement=both -->'
fi
payload=${payload//fake-marker-7/${FAKE_MARKER:-fake-marker-7}}
# FAKE_EXTRACT_ECHO_PATTERNS: echo every --redact-pattern value the tool was given,
# the way nyxloom 0.13.0 does it -- as a placeholder line on success
# (session_extract/mangle.py) and as the invalid-regex error on failure
# (cli.py). Both texts name the pattern, which is what the hook must not record.
rc=${FAKE_EXTRACT_RC:-0}
if [[ -n ${FAKE_EXTRACT_STDERR:-} ]]; then printf '%s\n' "$FAKE_EXTRACT_STDERR" >&2; fi
if [[ -n ${FAKE_EXTRACT_ECHO_PATTERNS:-} ]]; then
  # $# counts $0, so a pair that ends the command is flag ${!#} - 1, value ${!#}.
  for ((i = 1; i < $#; i++)); do
    [[ ${!i} == --redact-pattern ]] || continue
    j=$((i + 1))
    if [[ $rc != 0 ]]; then
      printf "error: --redact-pattern '%s': invalid regex: x\n" "${!j}" >&2
    else
      printf "[redacted paragraph -- matched --redact-pattern '%s']\n" "${!j}"
    fi
  done
fi
if [[ -n ${FAKE_EXTRACT_EXTRA_STDOUT:-} ]]; then printf '%s\n' "$FAKE_EXTRACT_EXTRA_STDOUT"; fi
printf '%s\n' "$payload"
exit "$rc"
SH
# A fake extract that answers --help at once and hangs on a real call, for the
# timeout case.
cat > "$BIN/fake-extract-slow" <<'SH'
#!/usr/bin/env bash
if [[ ${2:-} == --help ]]; then
  printf 'usage: fake-extract extract SESSION [options]\n'
  printf '  %s\n' --preset --budget-tokens --since --redact-pattern --no-color \
    --tail-prose-tokens --goal-file --goal-prompt
  exit 0
fi
printf '%s\n' "$*" >> "$FAKE_EXTRACT_LOG"
sleep 60
printf 'never\n'
SH
# A fake extract that hangs only on --help: the probe runs out of its share of the
# build timeout, so the build must neither wait for it nor pass a newer option.
cat > "$BIN/fake-extract-hang-help" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
if [[ ${2:-} == --help ]]; then
  sleep 60
fi
printf '%s\n' "$*" >> "$FAKE_EXTRACT_LOG"
printf 'quick readback\n[readback marker: help-hang-1]\n'
exit 0
SH
chmod +x "$BIN/fake-extract" "$BIN/fake-extract-slow" "$BIN/fake-extract-hang-help"
export FAKE_EXTRACT_LOG=$ROOT/extract-argv.log
export FAKE_EXTRACT_HELP_LOG=$ROOT/extract-help-argv.log
: > "$FAKE_EXTRACT_LOG"
: > "$FAKE_EXTRACT_HELP_LOG"

hook() { # hook <mode> <json> [extra args...]
  local mode=$1 payload=$2
  shift 2
  printf '%s' "$payload" | python3 "$HOOKS" "$mode" "$@"
}

run() { # run <outfile> <mode> <json> [extra args...]
  local out=$1 mode=$2 payload=$3
  shift 3
  hook "$mode" "$payload" "$@" > "$out" 2>&1
  local rc=$?
  [[ $rc == 0 ]] || fail "$mode exited $rc (a hook must never fail the session): $(cat "$out")"
}

MAIN_JSON='{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","hook_event_name":"SessionStart","source":"compact"}'

# Compact receipts are scoped to a real tmux pane and top-level compact events.
export TMUX_PANE=%41
run "$ROOT/receipt-1.out" session-start "$MAIN_JSON" --state-dir "$STATE" --extract "$BIN/fake-extract"
RECEIPT=$CONTROLLER_HOME/compact-receipts/%41.json
[[ -f $RECEIPT ]] || fail 'compact SessionStart did not write its receipt'
python3 - "$RECEIPT" <<'PY' || fail 'compact receipt fields are missing'
import json, sys
receipt = json.load(open(sys.argv[1], encoding="utf-8"))
assert receipt["session_id"] == "sess-1", receipt
assert receipt["timestamp"].endswith("+00:00"), receipt
assert receipt["write_id"], receipt
PY
cp "$RECEIPT" "$ROOT/receipt-first.json"
run "$ROOT/receipt-2.out" session-start "$MAIN_JSON" --state-dir "$STATE" --extract "$BIN/fake-extract"
! cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail 'second compact receipt did not change'
cp "$RECEIPT" "$ROOT/receipt-first.json"
for source in resume startup; do
  run "$ROOT/receipt-$source.out" session-start \
    '{"session_id":"sess-1","cwd":"'"$ROOT"'","source":"'"$source"'"}' \
    --state-dir "$STATE" --extract "$BIN/fake-extract"
  cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail "$source unexpectedly wrote a compact receipt"
done
for pane in invalid '' ; do
  if [[ -n $pane ]]; then export TMUX_PANE=$pane; else unset TMUX_PANE; fi
  run "$ROOT/receipt-bad-pane.out" session-start "$MAIN_JSON" --state-dir "$STATE" --extract "$BIN/fake-extract"
  cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail 'bad or missing TMUX_PANE wrote a receipt'
done
export TMUX_PANE=%41
run "$ROOT/receipt-subagent.out" session-start \
  '{"session_id":"sess-1","cwd":"'"$ROOT"'","source":"compact","agent_id":"child-1"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail 'subagent compaction wrote a receipt'
CTX_HOOK_ROLE=agent run "$ROOT/receipt-agent-role.out" session-start "$MAIN_JSON" \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail 'agent role compaction wrote a receipt'
CTX_SESSION_KIND=spawned run "$ROOT/receipt-spawned-kind.out" session-start "$MAIN_JSON" \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
cmp -s "$ROOT/receipt-first.json" "$RECEIPT" || fail 'spawned session kind wrote a receipt'
# CTL-227: SessionStart REFRESHES a role session's sessions/index.tsv row and seeds STATE from the
# role dir (the Claude launch unsets CLAUDE_CODE_SESSION_ID, so the hook is where session_id and
# role meet). Fixture ONLY under $ROOT.
IDX_STATE=$ROOT/state-index227
mkdir -p "$IDX_STATE/idxrole" "$IDX_STATE/sessions/idx-sid"
printf 'ROLE-DIR-STATE-227\n' > "$IDX_STATE/idxrole/STATE.md"
CTX_TOPIC=idxrole PI_CTL_NAME='' run "$ROOT/idx227.out" session-start \
  '{"session_id":"idx-sid","source":"startup","cwd":"'"$ROOT"'"}' \
  --state-dir "$IDX_STATE" --extract "$BIN/fake-extract"
if grep -qxF $'idxrole\tidx-sid' "$IDX_STATE/sessions/index.tsv" 2>/dev/null; then
  pass 'CTL-227: SessionStart writes the session-index row'
else
  fail 'CTL-227: SessionStart did not write the session-index row'
fi
if [[ -f $IDX_STATE/sessions/idx-sid/STATE.md ]]; then
  pass 'CTL-227: the role-dir STATE is seeded into the session dir'
else
  fail 'CTL-227: the session dir was not seeded with STATE'
fi

# REVIEW FINDING 5: CTL_REGISTER_DEFERRED=1 (exported by a managed launch, e.g. the Claude pane
# env) means the launch waiter owns registration: SessionStart must write NO sessions/index.tsv
# row and seed nothing, for every source (startup, resume, compact).
IDX_DEFER=$ROOT/state-index-defer
mkdir -p "$IDX_DEFER/idxrole" "$IDX_DEFER/sessions/idx-sid"
printf 'ROLE-DIR-STATE-DEFER
' > "$IDX_DEFER/idxrole/STATE.md"
for source in startup resume compact; do
  CTL_REGISTER_DEFERRED=1 CTX_TOPIC=idxrole PI_CTL_NAME='' run "$ROOT/idxdefer-$source.out" session-start \
    '{"session_id":"idx-sid","transcript_path":"'"$TRANSCRIPT"'","source":"'"$source"'","cwd":"'"$ROOT"'"}' \
    --state-dir "$IDX_DEFER" --extract "$BIN/fake-extract"
  if [[ -e $IDX_DEFER/sessions/index.tsv ]]; then
    fail "CTL_REGISTER_DEFERRED=1 ($source): SessionStart wrote sessions/index.tsv"
  fi
  if [[ -f $IDX_DEFER/sessions/idx-sid/STATE.md ]]; then
    fail "CTL_REGISTER_DEFERRED=1 ($source): SessionStart seeded the prepared session dir"
  fi
done
pass 'CTL_REGISTER_DEFERRED=1: SessionStart writes no index row and seeds nothing (startup/resume/compact)'

printf 'blocked\n' > "$ROOT/controller-home-file"
before_output=$ROOT/receipt-unwritable.out
CONTROLLER_HOME=$ROOT/controller-home-file hook session-start "$MAIN_JSON" --state-dir "$STATE" --extract "$BIN/fake-extract" \
  > "$before_output" 2>&1 || fail 'unwritable compact receipt changed hook exit status'
cmp -s "$ROOT/receipt-1.out" "$before_output" || fail 'unwritable compact receipt changed hook output'

# 1. pre-compact success: readback-<sid>-N.md written, marker stored, summariser note.
run "$ROOT/pc1.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
[[ -f $STATE/readback-sess-1-1.md ]] || fail 'pre-compact did not write readback-sess-1-1.md'
contains "$STATE/readback-sess-1-1.md" 'Goal of the session' 'the readback document is stored'
contains "$ROOT/pc1.out" "session's ORIGINAL goal" 'summariser note asks for the goal'
contains "$ROOT/pc1.out" 'IN-FLIGHT list' 'summariser note asks for the in-flight list'
contains "$ROOT/pc1.out" 'readback-sess-1-1.md' 'summariser note names the readback'
# The FIGURE, not just the phrase. Measured defect 2026-12-14: `estimated_tokens` is a raw token
# COUNT (len(text)//4) and the note appended `k`, so a 29,770-token readback printed
# "29770k estimated tokens" -- off by 1000x, in the one line a controller uses to judge whether
# reading the readback is affordable. Every earlier witness checked only that the phrase
# 'estimated tokens' appeared, so the unit was never held to its meaning.
python3 - "$ROOT/pc1.out" "$STATE/readback-sess-1-1.md" <<'PY' || fail 'the printed token figure is not in thousands'
import re, sys
out = open(sys.argv[1], encoding="utf-8").read()
size = len(open(sys.argv[2], encoding="utf-8").read())
tokens = max(1, size // 4)               # the recorded estimate: a RAW count
shown = re.search(r"\(([0-9.]+)k estimated tokens\)", out)
assert shown, "no '<n>k estimated tokens' figure in the summariser note"
value = float(shown.group(1))
assert abs(value - tokens / 1000) < 0.1, (value, tokens, size)   # thousands, not the raw count
assert value < tokens, (shown.group(0), tokens)                 # the 1000x form cannot pass
PY
[[ ! -e $STATE/readback-state-sess-1.json ]] || fail 'the readback state landed in the state directory root'
python3 - "$STATE/hooks/readback-state-sess-1.json" <<'PY' || fail 'readback state did not record the marker (expected under hooks/)'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["marker"] == "fake-marker-7", state
assert state["n"] == 1, state
PY
contains "$FAKE_EXTRACT_LOG" '--preset readback' 'the extract command uses the readback preset'
contains "$FAKE_EXTRACT_LOG" '--budget-tokens 30000' 'the controller budget is the default'
contains "$FAKE_EXTRACT_LOG" '--tail-prose-tokens 10000' 'the default tail is 10000'

# 2. second compaction: N increments and the previous marker is passed as --since.
run "$ROOT/pc2.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"manual"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
[[ -f $STATE/readback-sess-1-2.md ]] || fail 'second pre-compact did not write readback-sess-1-2.md'
contains "$FAKE_EXTRACT_LOG" '--since fake-marker-7' 'the previous readback marker is used as the cut'

# 2a. BOTH marker shapes are understood, in a session of their own so neither can be satisfied
# by the other's record. Measured defect 2026-12-14: only `[readback marker: …]` was matched,
# while the live `--preset readback` document carries the `<!-- nyxloom-extract: … marker=… -->`
# footer and no bracket line at all. Consequence: every real readback recorded marker: None,
# SessionStart printed "marker unknown", and the next build was never given `--since` -- each
# compaction re-extracted the whole session. The fixture above now emits ONLY the footer shape,
# so case 1 is the footer witness; this case pins the bracket shape so a future cleanup cannot
# delete support for the layout preset's document.
FAKE_EXTRACT_BRACKET_MARKER=1 run "$ROOT/pc-bracket.out" pre-compact \
  '{"session_id":"sess-2","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-bracket" --extract "$BIN/fake-extract"
python3 - "$ROOT/state-bracket/hooks/readback-state-sess-2.json" <<'PY' || fail 'the bracket marker shape is no longer understood'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["marker"] == "fake-marker-7", state
PY

# 3. a lost state file cannot re-use a number (highest on disk wins).
rm -f -- "$STATE/hooks/readback-state-sess-1.json"
run "$ROOT/pc3.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
[[ -f $STATE/readback-sess-1-3.md ]] || fail 'readback numbering did not follow the files on disk'
[[ ! -e $STATE/readback-sess-1-1.md ]] && fail 'the first readback vanished'

# 4. extract failure: exit 0, a log line, a durable failure, no readback file.
export FAKE_EXTRACT_RC=2
run "$ROOT/pc-fail.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
unset FAKE_EXTRACT_RC
contains "$ROOT/pc-fail.out" 'could not be built automatically' 'failure is announced to the summariser'
contains "$STATE/hooks/hook-log.jsonl" '"ev": "readback"' 'failure is logged'
python3 - "$STATE/hooks/readback-state-sess-1.json" <<'PY' || fail 'a failed build was not recorded durably'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["ok"] is False and "extract exited 2" in state["reason"], state
PY

# 4b. An error followed by the extract's own help text must still report the
#     CAUSE: the help names options, so the last line is not the reason.
export FAKE_EXTRACT_RC=2
export FAKE_EXTRACT_STDERR=$'[ERROR] fake extractor failure\nusage: fake-extract extract SESSION [options]'
run "$ROOT/pc-help-after-error.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
unset FAKE_EXTRACT_STDERR FAKE_EXTRACT_RC
python3 - "$STATE/hooks/readback-state-sess-1.json" <<'PY' || fail 'a help-after-error build dropped the extractor diagnostic'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert "[ERROR] fake extractor failure" in state["reason"], state
assert "usage: fake-extract" not in state["reason"], state
PY

# 5. timeout: the 20 s hard cap keeps the hook responsive. --timeout 3 is above
#    the 3 s the rest of this case needs, so no answer has to arrive inside a
#    share shorter than a process start; the bound is 7 s above the budget.
: > "$FAKE_EXTRACT_LOG"
start=$SECONDS
run "$ROOT/pc-slow.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract-slow" --timeout 3
(( SECONDS - start <= 10 )) || fail 'the hook did not return quickly on a slow extract'
contains "$ROOT/pc-slow.out" 'timeout' 'a slow extract is reported as a timeout'
# The slow fake answers --help at once, so the probe lists the newer options and
# the build still passes them: this is the tool that HAS the options.
contains "$FAKE_EXTRACT_LOG" '--tail-prose-tokens 10000' 'a tool whose --help lists the option still gets the tail'
python3 - "$HOOKS" <<'PY' || fail 'the 20 s hard cap is not enforced'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.HARD_TIMEOUT == 20.0, module.HARD_TIMEOUT
PY

# 6. missing transcript: no crash, no extraction attempted, manual build path.
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-none.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"/nonexistent/session.jsonl","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
contains "$ROOT/pc-none.out" 'could not be built automatically' 'a missing transcript is reported'
[[ ! -s $FAKE_EXTRACT_LOG ]] || fail 'a missing transcript still ran the extract'

# 7. session-start[compact]: read order, this session's readback path and size
#    (the builds above ended in failures, so a fresh successful build comes first).
run "$ROOT/pc7.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$STATE" --extract "$BIN/fake-extract"
: > "$FAKE_EXTRACT_LOG"
: > "$FAKE_EXTRACT_HELP_LOG"
run "$ROOT/ss.out" session-start "$MAIN_JSON" --state-dir "$STATE" --extract "$BIN/fake-extract"
[[ ! -s $FAKE_EXTRACT_HELP_LOG ]] || fail 'session-start after a good build probed the extract --help'
[[ ! -s $FAKE_EXTRACT_LOG ]] || fail 'session-start after a good build ran the extract'
# the manual-command path is the contrast: a failed build DOES probe here
run "$ROOT/ss-print.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-print" \
  --extract "$BIN/fake-extract"
contains "$ROOT/ss-print.out" 'BUILD IT BY HAND' 'a session with no readback still gets the by-hand command'
[[ -s $FAKE_EXTRACT_HELP_LOG ]] || fail 'printing the by-hand command did not probe the extract --help'
contains "$ROOT/ss.out" 'CONTROLLER RESUME' 'session-start prints the read order'
contains "$ROOT/ss.out" 'DECISIONS-FROZEN-ARCHIVE.md' 'the read order names main frozen decision archive (CTL-163: the root log is estate-wide history)'
contains "$ROOT/ss.out" 'HANDOFF.md' 'the read order names the handoff file'
contains "$ROOT/ss.out" "$STATE/readback-sess-1-4.md" 'session-start names the newest readback'
contains "$ROOT/ss.out" 'estimated tokens' 'session-start reports the readback size'
python3 - "$ROOT/ss.out" <<'PY' || fail 'session-start output exceeds the hook cap'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
assert len(text) <= 10000, len(text)
PY
python3 - "$ROOT/ss.out" <<'PY' || fail 'session-start output exceeds the hook cap'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
assert len(text) <= 10000, len(text)
PY

# 8. session-start after a FAILED build prints the exact manual command.
export FAKE_EXTRACT_RC=2
run "$ROOT/pc-fail2.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-fail" --extract "$BIN/fake-extract"
unset FAKE_EXTRACT_RC
run "$ROOT/ss-fail.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-fail" \
  --extract "$BIN/fake-extract"
contains "$ROOT/ss-fail.out" 'BUILD IT BY HAND' 'a failed build yields the manual command'
contains "$ROOT/ss-fail.out" '--preset readback' 'the manual command names the preset'
contains "$ROOT/ss-fail.out" "$TRANSCRIPT" 'the manual command names the session file'
contains "$ROOT/ss-fail.out" "readback-sess-1-N.md" 'the manual command names the target file'

# 9. a subagent's own transcript is used, never the parent's.
PARENT=$ROOT/transcripts/sess/subagents
mkdir -p "$PARENT" "$ROOT/transcripts"
python3 - "$ROOT/transcripts/parent-session.jsonl" "$PARENT/agent-child1.jsonl" <<'PY'
import json
import sys

def record(path, fill):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "assistant", "uuid": "a1",
                                 "timestamp": "2026-11-15T09:00:00Z",
                                 "message": {"role": "assistant", "id": "m1",
                                             "content": [{"type": "text", "text": "x"}],
                                             "usage": {"input_tokens": fill}}}) + "\n")

record(sys.argv[1], 250_000)
record(sys.argv[2], 120_000)
PY
run "$ROOT/sub.out" post-tool-use \
  '{"session_id":"sess","transcript_path":"'"$ROOT/transcripts/parent-session.jsonl"'","agent_id":"child1","cwd":"'"$ROOT"'","agent_type":"general-purpose"}' \
  --state-dir "$STATE"
contains "$ROOT/sub.out" '120k' 'a subagent note uses its own transcript size'
not_contains '250k' 'a subagent note must not report the parent size' "$ROOT/sub.out"

# 10. the pressure ladder (module level): no note below 100k, one per 50k step,
#     a compaction (context shrank) re-arms it.
python3 - "$HOOKS" <<'PY' || fail 'the pressure ladder behaves wrongly'
import importlib.util, sys, tempfile
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    state = Path(tmp)
    assert module.pressure_note(90_000, state, "main") is None
    first = module.pressure_note(105_000, state, "main")
    assert first is not None and "Context pressure is rising" in first, first
    assert module.pressure_note(120_000, state, "main") is None
    above = module.pressure_note(210_000, state, "main")
    assert above is not None and "semantic boundary" in above, above
    assert module.pressure_note(40_000, state, "main") is None
    again = module.pressure_note(105_000, state, "main")
    assert again is not None, again
PY

# 10b. role wording, module level: each role by its distinguishing phrase.
python3 - "$HOOKS" <<'PY' || fail 'the pressure wording does not differ by role'
import importlib.util, os, sys, tempfile
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from pathlib import Path
def note(fill, who, kind, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        return module.pressure_note(fill, Path(tmp), who, kind, **kw)
ctl_low = note(105_000, "c", "controller")
ctl_inform = note(200_000, "c", "controller")
ctl_urge = note(250_000, "c", "controller")
ctl_force = note(300_000, "c", "controller")
agent_low = note(150_000, "a", "spawned")
agent_soft = note(210_000, "a", "spawned")
# below 200k: persist and plan the stop, no instruction to compact yet (the AGENTS.md ladder bullet says the same)
assert "Context pressure is rising" in ctl_low and "from 200k on, plan a voluntary stop" in ctl_low, ctl_low
assert "compact-resume.sh" not in ctl_low and "FORCED" not in ctl_low and "STOP voluntarily" not in ctl_low, ctl_low
# 200k INFORM: a voluntary stop for compaction at the next semantic boundary, not yet forced
assert "[controller] Past 200k:" in ctl_inform and "reach a voluntary stop for compaction" in ctl_inform, ctl_inform
assert "good compaction point" in ctl_inform and "ctl compact --self" in ctl_inform, ctl_inform
assert "FORCED" not in ctl_inform and "second reminder" not in ctl_inform, ctl_inform
# 250k: the same reminder with a stronger urge, and it names the forced yield
assert "[controller] Past 250k (second reminder, more urgent)" in ctl_urge and "STOP voluntarily" in ctl_urge, ctl_urge
assert "At 300k a yield is FORCED" in ctl_urge and "ctl compact --self" in ctl_urge, ctl_urge
# 300k: the forced yield, with the grace and what is still allowed (grace from the policy file)
assert module.controller_limits()[3] == 15, module.controller_limits()
assert "FORCED YIELD: past 300k. 15 more tool calls pass, then every tool call is DENIED" in ctl_force, ctl_force
assert "the `ctl compact` call" in ctl_force and "Write/Edit under the state directory" in ctl_force, ctl_force
# AGC-46: THE WITNESS. The note a session READS at 200k+ must name the ATOMIC verb and its ONE-call
# form, and must NOT instruct the old helper launch: the path an agent follows is the path the note
# prints, and the note that printed `launch scripts/controller/compact-resume.sh` produced four
# separate writes (measured twice by the operator). The helper stays named only as the FALLBACK.
for text in (ctl_inform, ctl_urge, ctl_force):
    assert "ctl compact --self" in text and "--keep" in text and "--spec -" in text, text
    assert "ONE call" in text, text
    assert "launch scripts/controller/compact-resume.sh" not in text, text
assert "FALLBACK" in ctl_inform and "compact-resume.sh" in ctl_inform, ctl_inform
# the removed 500k/650k ceilings and the old wording are gone from every controller note
for text in (ctl_low, ctl_inform, ctl_urge, ctl_force):
    assert "500k" not in text and "650k" not in text and "ceiling" not in text and "set READY" not in text, text
assert agent_low.startswith("[ctx 150k") and "PARTIAL" not in agent_low and "[agent]" not in agent_low, agent_low
assert "finish or return PARTIAL with a handoff report" in agent_soft, agent_soft
assert "handover" not in agent_soft and "READY" not in agent_soft and "FORCED" not in agent_soft, agent_soft
# every role is told to weigh the same three things (AGENTS.md ladder); the marker-only agent note is not.
for text in (ctl_low, ctl_inform, ctl_urge, ctl_force, agent_soft):
    assert "Weigh the REMAINING EFFORT" in text and "prose readback alone" in text, text
assert "Weigh" not in agent_low, agent_low
# the thresholds are named values: the same fill flips the wording, through the environment or `limits`.
assert "FORCED YIELD" in note(260_000, "c", "controller", limits=(100_000, 150_000, 250_000, 2))
assert "2 more tool calls pass" in note(260_000, "c", "controller", limits=(100_000, 150_000, 250_000, 2))
assert "FORCED YIELD" not in note(300_000, "c", "controller", limits=(200_000, 250_000, 350_000, 5))
assert module.controller_limits() == (200_000, 250_000, 300_000, 15)
os.environ.update(CTX_INFORM_AT="150000", CTX_URGE_AT="x", CTX_FORCE_AT="-5", CTX_FORCE_GRACE="0")
assert module.controller_limits() == (150_000, 250_000, 300_000, 0)   # bad values keep the default; grace 0 is legal
# nit2: the three thresholds are kept in order (inform <= urge <= force), so an inverted pair
# cannot produce contradictory wording.
os.environ.update(CTX_INFORM_AT="260000", CTX_URGE_AT="200000", CTX_FORCE_AT="250000", CTX_FORCE_GRACE="5")
assert module.controller_limits() == (260_000, 260_000, 260_000, 5), module.controller_limits()
os.environ.update(CTX_INFORM_AT="200000", CTX_URGE_AT="240000", CTX_FORCE_AT="210000")
assert module.controller_limits() == (200_000, 240_000, 240_000, 5), module.controller_limits()
for name in ("CTX_INFORM_AT", "CTX_URGE_AT", "CTX_FORCE_AT", "CTX_FORCE_GRACE"):
    del os.environ[name]
assert "PARTIAL" in note(150_000, "a", "spawned", soft=120_000)

def kind(argv, hook):
    _, args = module.options(["post-tool-use", *argv])
    return module.session_kind(args, hook)

assert kind([], {}) == "controller"
assert kind([], {"agent_id": "x"}) == "spawned"
assert kind(["--session-kind", "spawned"], {}) == "spawned"
assert kind(["--session-kind", "controller"], {"agent_id": "x"}) == "controller"
assert kind(["--session-kind", "bogus"], {"agent_id": "x"}) == "spawned"
os.environ["CTX_HOOK_ROLE"] = "agent"
assert kind([], {}) == "spawned"
os.environ["CTX_HOOK_ROLE"] = "controller"
assert kind([], {"agent_id": "x"}) == "controller"
assert kind(["--session-kind", "spawned"], {}) == "spawned"   # the flag wins over the live hook's variable
PY

# 10c. end to end at fake-transcript sizes around the ladder's edges. `notes` runs
#      one post-tool-use in a fresh state dir and leaves the output in $ROOT/n.out.
cat > "$ROOT/mk.py" <<'PY'
import json, sys
path, fill = sys.argv[1], int(sys.argv[2])
model = sys.argv[3] if len(sys.argv) > 3 else "claude-opus-5-5"
with open(path, "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"type": "assistant", "uuid": "a1", "timestamp": "2026-11-15T09:00:00Z",
                             "message": {"role": "assistant", "id": "m1", "model": model,
                                         "content": [{"type": "text", "text": "x"}],
                                         "usage": {"input_tokens": fill}}}) + "\n")
PY
SEQ=0
notes() { # notes <fill> <model> [extra hook args...]; env of the caller applies
  local fill=$1 model=$2
  shift 2
  SEQ=$((SEQ + 1))
  python3 "$ROOT/mk.py" "$ROOT/t$SEQ.jsonl" "$fill" "$model"
  run "$ROOT/n.out" post-tool-use \
    '{"session_id":"s'"$SEQ"'","transcript_path":"'"$ROOT/t$SEQ.jsonl"'","cwd":"'"$ROOT"'","tool_name":"Bash"}' \
    --state-dir "$ROOT/state-n$SEQ" "$@"
}
notes 99000 claude-opus-5-5
[[ ! -s $ROOT/n.out ]] || fail 'a controller at 99k got a note'
notes 151000 claude-opus-5-5
contains "$ROOT/n.out" 'Context pressure is rising' 'controller below 200k is told to persist and plan the stop'
contains "$ROOT/n.out" '[ctx 151k]' 'the free marker names the fill'
not_contains 'compact-resume.sh' 'controller below 200k is not told to compact yet' "$ROOT/n.out"
notes 199999 claude-opus-5-5
not_contains 'voluntary stop for compaction at the next' 'one token below 200000 is still the low wording' "$ROOT/n.out"
notes 200000 claude-opus-5-5
contains "$ROOT/n.out" 'reach a voluntary stop for compaction at the next semantic boundary' 'exactly 200000 INFORMs the controller'
contains "$ROOT/n.out" 'ctl compact --self' 'the INFORM note names the atomic verb in its ONE-call form'
not_contains 'launch scripts/controller/compact-resume.sh' 'the INFORM note does not instruct the old helper launch' "$ROOT/n.out"
not_contains 'FORCED' 'the INFORM note does not force' "$ROOT/n.out"
notes 249999 claude-opus-5-5
not_contains 'more urgent' 'one token below 250000 is the first reminder' "$ROOT/n.out"
notes 250000 claude-opus-5-5
contains "$ROOT/n.out" 'second reminder, more urgent' 'exactly 250000 is the stronger reminder'
notes 299999 claude-opus-5-5
not_contains 'FORCED YIELD' 'one token below 300000 is not forced' "$ROOT/n.out"
notes 300000 claude-opus-5-5
contains "$ROOT/n.out" 'FORCED YIELD: past 300k. 15 more tool calls pass' 'exactly 300000 announces the forced yield and the grace'
notes 651000 claude-opus-5-5
contains "$ROOT/n.out" 'FORCED YIELD' 'far past 300k stays in the forced wording (no 500k/650k tier)'
not_contains 'set READY' 'the old handover wording is gone' "$ROOT/n.out"
CTX_HOOK_ROLE=agent notes 99000 claude-opus-5-5
[[ ! -s $ROOT/n.out ]] || fail 'an agent at 99k got a note'
CTX_HOOK_ROLE=agent notes 151000 claude-opus-5-5
contains "$ROOT/n.out" '[ctx 151k]' 'an agent below its soft threshold still gets the marker'
not_contains 'PARTIAL' 'an agent below 200k is not told to wrap up' "$ROOT/n.out"
CTX_HOOK_ROLE=agent notes 201000 claude-opus-5-5
contains "$ROOT/n.out" 'finish or return PARTIAL with a handoff report' 'an agent at 200k is told to finish or return PARTIAL'
not_contains 'READY' 'an agent is not told to write a controller handover' "$ROOT/n.out"
# the controller thresholds come from named variables; the agent keeps CTX_SOFT_AGENT.
CTX_FORCE_AT=400000 CTX_URGE_AT=350000 notes 320000 claude-opus-5-5
not_contains 'FORCED YIELD' 'CTX_FORCE_AT moves the forced yield' "$ROOT/n.out"
CTX_FORCE_AT=garbage notes 300000 claude-opus-5-5
contains "$ROOT/n.out" 'FORCED YIELD' 'an invalid CTX_FORCE_AT falls back to 300000'
CTX_FORCE_GRACE=2 notes 300000 claude-opus-5-5
contains "$ROOT/n.out" '2 more tool calls pass' 'CTX_FORCE_GRACE sets the grace'
CTX_HOOK_ROLE=agent notes 301000 claude-opus-5-5
not_contains 'FORCED' 'an agent is never forced' "$ROOT/n.out"
CTX_HOOK_ROLE=agent CTX_SOFT_AGENT=120000 notes 151000 claude-opus-5-5
contains "$ROOT/n.out" 'PARTIAL' 'CTX_SOFT_AGENT lowers the agent threshold'

# 10d0. the growth marker counts calls to the forced yield (300k), never to a settings.json window or
#       a 500k ceiling; past the forced yield it prints no calls-left figure.
marker_probe() { # marker_probe <tag> <first fill> <second fill>: the second run's growth marker
  local tag=$1 json
  json='{"session_id":"mark-'"$tag"'","transcript_path":"'"$ROOT/mark-$tag.jsonl"'","cwd":"'"$ROOT"'"}'
  python3 "$ROOT/mk.py" "$ROOT/mark-$tag.jsonl" "$2"
  hook post-tool-use "$json" --state-dir "$ROOT/state-mark-$tag" > /dev/null
  python3 "$ROOT/mk.py" "$ROOT/mark-$tag.jsonl" "$3"
  hook post-tool-use "$json" --state-dir "$ROOT/state-mark-$tag"
}
printf '%s' '{"autoCompactWindow":900000}' > "$HOME/.claude/settings.json"
# 151k right after a 101k marker = 50000 tokens/call; calls left = (300k - 151k) / 50000.
marker_probe a 101000 151000 > "$ROOT/mark-a.out"
contains "$ROOT/mark-a.out" '~2 calls to the 300k forced yield at this rate' 'the marker counts calls to the forced yield'
not_contains 'ceiling' 'no ceiling in the marker, whatever settings.json says' "$ROOT/mark-a.out"
marker_probe b 251000 301000 > "$ROOT/mark-b.out"
contains "$ROOT/mark-b.out" '+50k over' 'the marker still shows the growth'
not_contains 'calls to the' 'past the forced yield there is no calls-left figure' "$ROOT/mark-b.out"
rm -f -- "$HOME/.claude/settings.json"

# 10d0b. no ceiling or autoCompactWindow reaches the thresholds: a 400k or 900k window changes nothing.
#        Exact boundaries of the agent soft threshold (200000).
mkdir -p "$ROOT/h-big/.claude"
printf '%s' '{"autoCompactWindow":400000,"modelSettings":{"claude-sonnet-5-5":{"autoCompactWindow":400000}}}' > "$ROOT/h-big/.claude/settings.json"
HOME=$ROOT/h-big notes 299999 claude-sonnet-5-5
not_contains 'FORCED YIELD' 'a 400k window does not move the forced yield below 300k' "$ROOT/n.out"
HOME=$ROOT/h-big notes 300000 claude-sonnet-5-5
contains "$ROOT/n.out" 'FORCED YIELD' 'a 400k window still forces at exactly 300k'
not_contains 'lowered from' 'no threshold is lowered by a window' "$ROOT/n.out"
CTX_HOOK_ROLE=agent notes 199999 claude-opus-5-5
not_contains 'PARTIAL' 'one token below 200000 is below the agent soft threshold' "$ROOT/n.out"
CTX_HOOK_ROLE=agent notes 200000 claude-opus-5-5
contains "$ROOT/n.out" 'PARTIAL' 'exactly 200000 is at the agent soft threshold'
contains "$ROOT/n.out" 'Weigh the REMAINING EFFORT' 'the agent note carries the weigh sentence'
compgen -G "$ROOT/state-n$SEQ/hooks/pressure-*" > /dev/null || fail 'pressure state files are not under <state>/hooks/'
! compgen -G "$ROOT/state-n$SEQ/pressure-*" > /dev/null || fail 'a pressure state file landed in the state dir root'

# 10d1. a controller past 200k whose HANDOFF.md is older than 15 minutes is warned;
#       a fresh file, an agent, and a fill below 200k are not.
mkdir -p "$ROOT/state-stale/main"
printf '## RESUME HERE #1\n' > "$ROOT/state-stale/main/HANDOFF.md"
touch -d '30 minutes ago' "$ROOT/state-stale/main/HANDOFF.md"
python3 "$ROOT/mk.py" "$ROOT/stale.jsonl" 251000
STALE_JSON='{"session_id":"st","transcript_path":"'"$ROOT/stale.jsonl"'","cwd":"'"$ROOT"'"}'
stale_run() { # stale_run <tag> [extra args...]
  local tag=$1
  shift
  rm -rf "$ROOT/state-stale/hooks/pressure-"*
  # THIS SESSION IS MAIN, and now has to SAY so (CTL-163 item 1). The fixture above puts the
  # handover at `state-stale/main/HANDOFF.md`; before CTL-163 the absent carrier was itself read as
  # `main`, so this line was unnecessary. An unconfigured pane no longer resolves to main, so the
  # role is stated the way a real main session states it. The FACT under test is unchanged: a
  # 30-minute-old handover is flagged to the controller that would carry it.
  CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/stale-$tag.out" post-tool-use "$STALE_JSON" --state-dir "$ROOT/state-stale" "$@"
}
stale_run old
contains "$ROOT/stale-old.out" 'STALE STATE: the handover you would carry is' 'a 30-minute-old handover is flagged to a controller'
contains "$ROOT/stale-old.out" 'state-stale/main/HANDOFF.md' 'the warning NAMES the handover path it measured, not a bare HANDOFF.md (CTL-161)'
matches "$ROOT/stale-old.out" '\(3[0-9] min ago\)' 'the warning names the age'
touch "$ROOT/state-stale/main/HANDOFF.md"
stale_run fresh
not_contains 'STALE STATE' 'a fresh handover is not flagged' "$ROOT/stale-fresh.out"
touch -d '5 minutes ago' "$ROOT/state-stale/main/HANDOFF.md"
stale_run edge
not_contains 'STALE STATE' 'a handover under the 15-minute limit is not flagged' "$ROOT/stale-edge.out"
touch -d '30 minutes ago' "$ROOT/state-stale/main/HANDOFF.md"
stale_run agent --session-kind spawned
not_contains 'STALE STATE' 'an agent is never told to append to the controller handover' "$ROOT/stale-agent.out"
python3 "$ROOT/mk.py" "$ROOT/stale.jsonl" 151000
stale_run low
not_contains 'STALE STATE' 'below 200k there is no stale warning' "$ROOT/stale-low.out"
python3 "$ROOT/mk.py" "$ROOT/stale.jsonl" 251000
stale_run nofile --handoff-file "$ROOT/does-not-exist.md"
not_contains 'STALE STATE' 'a missing handover file is not flagged' "$ROOT/stale-nofile.out"
# exact boundaries: the handover is 30 minutes old (stale) in both runs; 200000 is the stale threshold.
python3 "$ROOT/mk.py" "$ROOT/stale.jsonl" 199999
stale_run just-below
not_contains 'STALE STATE' 'one token below 200000 there is no stale warning' "$ROOT/stale-just-below.out"
python3 "$ROOT/mk.py" "$ROOT/stale.jsonl" 200000
stale_run at-200k
contains "$ROOT/stale-at-200k.out" 'STALE STATE' 'exactly 200000 gets the stale warning'
# the 15-minute limit, with a pinned clock: 14 min 59 s is fresh, exactly 15 min is stale.
python3 - "$HOOKS" <<'PY' || fail 'the 15-minute stale boundary is wrong'
import importlib.util, os, sys, tempfile
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from pathlib import Path
base = 1_000_000_000
with tempfile.TemporaryDirectory() as tmp:
    handoff = Path(tmp) / "HANDOFF.md"
    handoff.write_text("x")
    os.utime(handoff, (base, base))
    for seconds, stale in ((899, False), (900, True), (960, True)):
        module.time.time = lambda s=seconds: base + s
        text = module.pressure_note(250_000, Path(tmp) / f"s{seconds}", "main", handoff=handoff)
        assert ("STALE STATE" in text) == stale, (seconds, text)
        assert module.handoff_age(handoff)[1] == seconds // 60
PY

# 10d2. the read order is taken from the newest RESUME HERE block's READ FIRST line.
mkdir -p "$ROOT/state-ro/main"
cat > "$ROOT/state-ro/main/HANDOFF.md" <<'MD'
## RESUME HERE #1 (older)
READ FIRST: OLD-LIST-MARKER
## RESUME HERE #2 (2026-11-24T10:00Z, ctl, Opus) SUPERSEDES #1
FIRST ACTION: none
READ FIRST: (1) docs/NEW-LIST-MARKER-ONE.md; (2) plan.yaml item XYZ-7
  (3) .controller-state/operator-decisions.md last 2 sections
AFTER A RESTART OF THE ENVIRONMENT: RESTART-SECTION-MARKER
(#2 10:30Z) update line UPDATE-LINE-MARKER
MD
# THIS fixture is a MAIN session, so it STATES that (CTL-163 item 1). Its handover sits at
# `state-ro/main/HANDOFF.md`, and before CTL-163 the absent carrier was itself read as `main`; an
# unconfigured pane no longer resolves to main, so the role is written the way a real main session
# writes it. The FACTS under test (which block the read order comes from, and that it is labelled
# main's) are unchanged.
CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/ro.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-ro" --extract "$BIN/fake-extract"
contains "$ROOT/ro.out" 'NEW-LIST-MARKER-ONE' 'the read order is the newest block READ FIRST list'
contains "$ROOT/ro.out" 'last 2 sections' 'a continuation line of the READ FIRST list is kept'
contains "$ROOT/ro.out" 'RESUME HERE #2' 'the output names the block it was taken from'
contains "$ROOT/ro.out" 'FIRST ACTION: none' 'the block FIRST ACTION line is printed (05b nit 4)'
contains "$ROOT/ro.out" "$ROOT/scripts/controller/resume-read.sh main" 'the main controller is pointed at resume-read.sh main'
contains "$ROOT/ro.out" 'scripts/controller/resume-read.sh <topic>' 'a sub-controller is pointed at resume-read.sh <topic>'
contains "$ROOT/ro.out" 'FIRST COMMAND is ONE tool call' 'resume-read.sh is the single first command'
# CTL-201: claude's SessionStart must name the PROSE LEG (`ctl resume-prose <role>`), which pi's start
# block already named. Before this line it lived only in the onboarding skill TEXT, so a claude
# controller resumed without its last session's own words while a pi controller got them -- the same
# contract, different by harness. This assertion is the parity pin (clause iv): delete the prose line
# from ROLE_RULE and it goes RED.
contains "$ROOT/ro.out" 'resume-prose <role>' 'CTL-201: the prose leg is named at claude start too'
contains "$ROOT/ro.out" 'STATE files win' 'CTL-201: prose is supplementary -- state wins, disagreement is the finding'
contains "$ROOT/ro.out" 'PRIME-main-controller.md' 'the live pointer to the main controller PRIME file is carried'
# CTL-190: the reader serves no PROGRAM slice any more, so the role rule must not promise one.
# A greeting that still names it sends a successor to read a slice it will never receive.
not_contains 'PROGRAM.md section 1-3 headings' 'CTL-190: the retired PROGRAM slice is no longer promised' "$ROOT/ro.out"
not_contains 'section 8' 'CTL-190: the retired section 8 tail is no longer promised' "$ROOT/ro.out"
contains "$ROOT/ro.out" 'the worktree count' 'the main-controller shape is still described (the slice list did not collapse)'
contains "$ROOT/ro.out" 'ListAgents' 'the live reality-check wording is carried'
contains "$ROOT/ro.out" 'write your state file at the next boundary' 'the live closing line is carried'
not_contains 'OLD-LIST-MARKER' 'an older block is never used' "$ROOT/ro.out"
not_contains 'RESTART-SECTION-MARKER' 'the list ends where the next section starts' "$ROOT/ro.out"
not_contains 'PROGRESS-last' 'no plan item id is hard-coded in the hook' "$ROOT/ro.out"
# A new project role is added to the hook guidance from the same on-disk STATE.md predicate
# resume-read uses. AGC-41 layer 1: the STATIC rule names no project role any more -- it used to
# enumerate (platform, core, assay, hostobs, edge, rollback), which is 6 of the 11 roles on disk
# and reads authoritative while omitting most of them (and omitted agctl, ciu, cmru, truenas,
# wp-aio). It also said "for platform and assay also .../HANDOFF.md", which resume-read.sh:286
# contradicts in its own words: "The file decides; there is no list of which topics have a
# handoff." The only authoritative list left is the DERIVED one, which is measured off disk.
DERIVED_STATE=$ROOT/state-derived
mkdir -p "$DERIVED_STATE/brand-new"
printf 'STATE-BRAND-NEW\n' > "$DERIVED_STATE/brand-new/STATE.md"
# CTL-163 item 2: `main` is NOT excluded by name from this enumeration. The list used to skip
# `main` unconditionally (`candidate.name == "main"`), so a `main` that HAS a STATE.md -- the
# operator's "a controller like every other, just having different tasks" -- could never appear
# in the very guidance a session uses to find its own role. It is listed now for the same reason
# `brand-new` is: the FILE exists. A `main` WITHOUT a STATE.md stays absent, which is asserted
# separately below so this case cannot pass by listing the name unconditionally.
mkdir -p "$DERIVED_STATE/main"
printf 'STATE-MAIN-ROLE\n' > "$DERIVED_STATE/main/STATE.md"
run "$ROOT/derived-role.out" session-start "$MAIN_JSON" --state-dir "$DERIVED_STATE" --extract "$BIN/fake-extract"
contains "$ROOT/derived-role.out" 'DERIVED PROJECT CONTROLLER roles (from on-disk state)' \
  'the hook emits its derived project-controller guidance'
contains "$ROOT/derived-role.out" 'brand-new (vbpub-brand-new)' 'a fresh STATE.md role appears in the derived guidance'
# THE WITNESS for item 2, POSITIVE half: a `main` with a STATE.md is enumerated like any role.
contains "$ROOT/derived-role.out" 'main (vbpub-main)' \
  'CTL-163(2): a main WITH a STATE.md is derived like every other role, not skipped by name'
contains "$ROOT/derived-role.out" 'resume-read.sh <role>' 'the derived controller is told its first read command'
# ... and the NEGATIVE half, in the tree that has no main/STATE.md: the name alone is not a role.
NO_MAIN_STATE=$ROOT/state-no-main-state
mkdir -p "$NO_MAIN_STATE/main"
run "$ROOT/no-main-role.out" session-start "$MAIN_JSON" --state-dir "$NO_MAIN_STATE" --extract "$BIN/fake-extract"
not_contains 'main (vbpub-main)' 'CTL-163(2): a main directory WITHOUT a STATE.md is not advertised' \
  "$ROOT/no-main-role.out"
# AGC-41 layer 1 witness, NEGATIVE half: the STATIC rule must name no project role. Each of these
# was in the old literal list (or in its "for platform and assay" clause) and every one of them is
# now spoken only by the DERIVED line, which is measured off disk. Asserting the names are ABSENT
# from the static rule is what fails against the old text; asserting the derived line exists would
# pass against it too, because the derived line was already there beside the stale list.
not_contains 'platform, core, assay, hostobs, edge, rollback' 'the static role rule names no project roles' \
  "$ROOT/derived-role.out"
not_contains 'for platform and assay also' 'the static role rule carries no platform/assay handoff carve-out' \
  "$ROOT/derived-role.out"
# POSITIVE half, and the one that makes the negative mean something: the SAME run must still carry
# the derived line and the fresh role. Without this, emptying ROLE_RULE entirely would pass.
contains "$ROOT/derived-role.out" 'brand-new (vbpub-brand-new)' 'the derived line is the one that names roles'
# HA-09 / the operator's bar: "the user should not need to know how to call scripts, all in the skill".
# The greeting must POINT AT THE SKILL, and say the reader's own headers outrank any list -- including
# this greeting. Asserted positively because a rule that names only the raw command is what a
# successor follows INSTEAD of the skill (measured: the per-slice path enumeration did exactly that,
# and CTL-167 then made half of it wrong).
# shellcheck disable=SC2016 # the backticks are the GREETING's marks, not a substitution
contains "$ROOT/derived-role.out" '`controller-onboarding` SKILL' 'the greeting points at the skill, not only at the command'
contains "$ROOT/derived-role.out" 'Read the headers the reader' 'the greeting says the reader headers outrank any list'
# The handover clause must now be stated as the FILE's rule, not a platform/assay list, or the
# negative above would be satisfied by deleting the guidance instead of correcting it.
contains "$ROOT/derived-role.out" 'the file decides' 'the static rule states the file-decides rule for HANDOFF slices'
mkdir -p "$ROOT/outside-role"
printf 'STATE-OUTSIDE-ROLE\n' > "$ROOT/outside-role/STATE.md"
ln -s "$ROOT/outside-role" "$DERIVED_STATE/linked-role"
run "$ROOT/linked-role.out" session-start "$MAIN_JSON" --state-dir "$DERIVED_STATE" --extract "$BIN/fake-extract"
not_contains 'linked-role (vbpub-linked-role)' 'a symlinked role directory is not advertised by the hook' "$ROOT/linked-role.out"
contains "$ROOT/linked-role.out" 'brand-new (vbpub-brand-new)' 'a real directory remains in derived guidance beside a symlink'
NO_DERIVED_STATE=$ROOT/state-no-derived
mkdir -p "$NO_DERIVED_STATE/brand-new"
run "$ROOT/no-derived-role.out" session-start "$MAIN_JSON" --state-dir "$NO_DERIVED_STATE" --extract "$BIN/fake-extract"
not_contains 'brand-new (vbpub-brand-new)' 'a role without STATE.md is not called a controller' "$ROOT/no-derived-role.out"
not_contains 'DERIVED PROJECT CONTROLLER roles' 'no derived controller line is emitted without a qualifying STATE.md' \
  "$ROOT/no-derived-role.out"
# CTL-169: A NEWEST-FIRST (PREPENDED) HANDOVER. Every fixture above APPENDS (#1 then #2), so none of
# them could tell "highest numbered" from "last in the file" -- which is exactly how the hook and the
# reader came to answer DIFFERENTLY for a real prepended handover (measured on
# `.controller-state/harness-audit/HANDOFF.md`: #10 newest-first, the hook announced #2).
mkdir -p "$ROOT/state-ro3/main"
cat > "$ROOT/state-ro3/main/HANDOFF.md" <<'MD'
## RESUME HERE #9 (newest, prepended)
FIRST ACTION: none
READ FIRST: (1) docs/PREPEND-NEWEST-MARKER.md
## RESUME HERE #1 (oldest, at the bottom of the file)
FIRST ACTION: none
READ FIRST: (1) docs/PREPEND-OLDEST-MARKER.md
MD
CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/ro-pre.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-ro3" --extract "$BIN/fake-extract"
contains "$ROOT/ro-pre.out" 'PREPEND-NEWEST-MARKER' 'the HIGHEST-numbered block is used, not the last one in the file'
contains "$ROOT/ro-pre.out" 'RESUME HERE #9' 'the output names the newest block it was taken from'
not_contains 'PREPEND-OLDEST-MARKER' 'the oldest block is never used in a newest-first handover' "$ROOT/ro-pre.out"
# ... and the READER agrees with the HOOK on the same file. The two must not answer differently:
# that disagreement is the whole defect. `resume-read.sh`'s own selection is the reference.
REAL_READER=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/resume-read.sh
[[ -x $REAL_READER ]] || fail "CTL-169: the real reader is missing at $REAL_READER (the check would be vacuous)"
reader_out=$(RESUME_READ_STATE="$ROOT/state-ro3" RESUME_READ_REPO="$ROOT/repo" bash "$REAL_READER" main 2>&1)
if [[ $reader_out == *PREPEND-NEWEST-MARKER* && $reader_out != *PREPEND-OLDEST-MARKER* ]]; then
  pass "CTL-169: the reader serves the newest block too (hook and reader agree)"
else
  fail "CTL-169: the reader did not serve ONLY the newest block of a prepended handover"
fi
mkdir -p "$ROOT/state-ro2/main"
printf '## RESUME HERE #3 (no list here)\nFIRST ACTION: none\n' > "$ROOT/state-ro2/main/HANDOFF.md"
# Same reason as the `state-ro` fixture above: this handover is MAIN's, so the session states its
# role instead of relying on "absent means main" (CTL-163 item 1).
CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/ro2.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-ro2" --extract "$BIN/fake-extract"
contains "$ROOT/ro2.out" 'FALLBACK' 'a block without READ FIRST is said to be a fallback'
contains "$ROOT/ro2.out" 'FIRST ACTION: none' 'the FIRST ACTION line is printed in the fallback too'
contains "$ROOT/ro2.out" 'HANDOFF.md' 'the fallback names the handover file'
# state dir found by walking up from the hook's cwd (a cd into a worktree).
mkdir -p "$ROOT/proj/.controller-state" "$ROOT/proj/.worktrees/w1/scripts"
mkdir -p "$ROOT/proj/.controller-state/main"
printf '## RESUME HERE #9\nREAD FIRST: WALKUP-MARKER\n' > "$ROOT/proj/.controller-state/main/HANDOFF.md"
# The handover below is MAIN's, so the walking-up session states that role (CTL-163 item 1): the
# FACT under test is the state-dir WALK-UP from a worktree cwd, not the old "absent means main".
CTX_TOPIC='main' PI_CTL_NAME='' CTX_STATE_DIR='' run "$ROOT/walk.out" session-start \
  '{"session_id":"w","cwd":"'"$ROOT/proj/.worktrees/w1/scripts"'","source":"compact"}' --extract "$BIN/fake-extract"
contains "$ROOT/walk.out" 'WALKUP-MARKER' 'the state directory is found above a worktree cwd'
CTX_HANDOFF_FILE="$ROOT/state-ro/main/HANDOFF.md" run "$ROOT/envh.out" session-start "$MAIN_JSON" \
  --state-dir "$ROOT/state-ro2" --extract "$BIN/fake-extract"
contains "$ROOT/envh.out" 'NEW-LIST-MARKER-ONE' 'CTX_HANDOFF_FILE points the hook at another handover file'

# AGC-41: a session with a ROLE, a state dir and NO handover must be told "no handover yet", and
# must NEVER be handed the MAIN controller's first action. The fixture is the shape of the real
# failure (measured 2026-12-16): main's handover carried a hostile FIRST ACTION, and a fresh
# project controller was told to run it -- another project's gate work.
# NOTE which file is "main's": for the MAIN role the hook reads `<state>/HANDOFF.md` (the central
# one), so that is where the hostile main marker goes. Putting it in `<state>/main/HANDOFF.md`
# would have made the negative assertions pass for the WRONG reason -- the file was never read
# by anyone. (Measured: the first version of this fixture did exactly that, and the positive
# control below is what caught it.)
RO2_STATE=$ROOT/state-agc41
mkdir -p "$RO2_STATE/brand-new" "$RO2_STATE/main"
printf '## 2026-12-16T00:00Z — brand-new state\n' > "$RO2_STATE/brand-new/STATE.md"
printf '## RESUME HERE #2\nFIRST ACTION: HOSTILE-MAIN-FIRST-ACTION isolate another project gate\nREAD FIRST: MAIN-ONLY-MARKER\n' \
  > "$RO2_STATE/main/HANDOFF.md"
# role given as a pi managed-pane alias, which is how a project controller is really named
CTX_TOPIC='' PI_CTL_NAME='vbpub-brand-new' run "$ROOT/agc41.out" session-start "$MAIN_JSON" \
  --state-dir "$RO2_STATE" --extract "$BIN/fake-extract"
not_contains 'HOSTILE-MAIN-FIRST-ACTION' 'a project role is not handed MAIN first-action' "$ROOT/agc41.out"
not_contains 'MAIN-ONLY-MARKER' 'nor main handover READ FIRST list' "$ROOT/agc41.out"
contains "$ROOT/agc41.out" 'NO HANDOVER YET for brand-new' 'the absence is REPORTED, not substituted'
contains "$ROOT/agc41.out" "$RO2_STATE/brand-new/HANDOFF.md" 'the report NAMES this role handover path'
# and the SAME fixture for a main session still reads main material, so the fix did not just silence it
CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/agc41-main.out" session-start "$MAIN_JSON" \
  --state-dir "$RO2_STATE" --extract "$BIN/fake-extract"
contains "$ROOT/agc41-main.out" 'HOSTILE-MAIN-FIRST-ACTION' 'a main session DOES get main handover first action'

# 10d3. PreCompact tells the summariser how old the handover is and what merged since.
GREPO=$ROOT/grepo
git init -q "$GREPO"
GITENV=(-c user.email=t@example.invalid -c user.name=t -c commit.gpgsign=false)
OLD_DATE=$(date -u -d '3 hours ago' +%Y-%m-%dT%H:%M:%SZ)
GIT_COMMITTER_DATE=$OLD_DATE GIT_AUTHOR_DATE=$OLD_DATE git -C "$GREPO" "${GITENV[@]}" commit -q --allow-empty -m 'old-merge-subject' \
  || fail 'could not create the old fixture commit'
git -C "$GREPO" "${GITENV[@]}" commit -q --allow-empty -m 'recent-merge-subject' || fail 'could not create the recent fixture commit'
[[ $(git -C "$GREPO" rev-list --count HEAD) == 2 ]] || fail 'the fixture repository does not hold both commits'
# a side branch merged with --no-ff (only the merge is first-parent), then origin/main is pinned and
# HEAD moves on, so a list built from HEAD or without --first-parent would show the extra subjects.
MAINB=$(git -C "$GREPO" symbolic-ref --short HEAD)
git -C "$GREPO" checkout -q -b side-branch
git -C "$GREPO" "${GITENV[@]}" commit -q --allow-empty -m 'side-branch-subject' || fail 'could not create the side commit'
git -C "$GREPO" checkout -q "$MAINB"
git -C "$GREPO" "${GITENV[@]}" merge -q --no-ff -m 'merged-side-subject' side-branch || fail 'could not create the merge'
git -C "$GREPO" update-ref refs/remotes/origin/main HEAD
git -C "$GREPO" "${GITENV[@]}" commit -q --allow-empty -m 'head-only-subject' || fail 'could not create the head-only commit'
mkdir -p "$ROOT/state-pc/main"
printf '## RESUME HERE #1\n' > "$ROOT/state-pc/main/HANDOFF.md"
touch -d '30 minutes ago' "$ROOT/state-pc/main/HANDOFF.md"
# MAIN's handover, so the session states that role (CTL-163 item 1). The FACTS under test -- which
# file was read, how old it is, and which merges came after -- are unchanged.
CTX_TOPIC='main' PI_CTL_NAME='' run "$ROOT/pcn.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' --state-dir "$ROOT/state-pc" --extract "$BIN/fake-extract" --repo-root "$GREPO"
contains "$ROOT/pcn.out" "HANDOVER IT READ is" 'the summariser is told which handover it read'
matches "$ROOT/pcn.out" 'HANDOVER IT READ is .*state-pc/main/HANDOFF.md' 'the summariser is NAMED the exact handover path, not a bare "HANDOFF.md"'
matches "$ROOT/pcn.out" '\(3[0-9] min before this compaction\)' 'the summariser is told its age'
contains "$ROOT/pcn.out" 'recent-merge-subject' 'a merge since the handover is listed'
not_contains 'old-merge-subject' 'a merge older than the handover is not listed' "$ROOT/pcn.out"
contains "$ROOT/pcn.out" 'merged-side-subject' 'the merge commit of a side branch is listed'
not_contains 'side-branch-subject' 'a commit inside a merged side branch is not first-parent' "$ROOT/pcn.out"
not_contains 'head-only-subject' 'the list is read from origin/main, not from HEAD' "$ROOT/pcn.out"

# 10d3a. CTL-161: a project role's pre-compact cites ITS OWN handover, not main's. The carrier is
# what makes the difference; without `CTX_TOPIC` the hook resolves to NO topic, so this proves it
# also reaches the NOTE (naming the role and the file is how a wrong role stops being invisible).
mkdir -p "$ROOT/state-pc/agctl" "$ROOT/state-pc/main"
printf '## RESUME HERE #1\n' > "$ROOT/state-pc/main/HANDOFF.md"
touch -d '11 days ago' "$ROOT/state-pc/main/HANDOFF.md"           # main's file, frozen long ago
printf '## RESUME HERE #1\n' > "$ROOT/state-pc/agctl/HANDOFF.md"
touch -d '2 minutes ago' "$ROOT/state-pc/agctl/HANDOFF.md"    # this role's file, fresh
CTX_TOPIC='agctl' PI_CTL_NAME='' run "$ROOT/pcn-role.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' --state-dir "$ROOT/state-pc" --extract "$BIN/fake-extract" --repo-root "$GREPO"
# shellcheck disable=SC2016 # the backticked word is literal PROSE in the hook's note (a role NAME), the same case the rest of this file disables for
matches "$ROOT/pcn-role.out" 'role is `agctl`' 'a project role is NAMED in the summariser note'
matches "$ROOT/pcn-role.out" 'HANDOVER IT READ is .*state-pc/agctl/HANDOFF.md' 'the note cites the PROJECT ROLE handover path'
matches "$ROOT/pcn-role.out" '\([0-9] min before this compaction\)' 'the age is measured from the role handover'

# 10e. statusline and stop carry the fill.
python3 "$ROOT/mk.py" "$ROOT/sl.jsonl" 201000
run "$ROOT/sl.out" statusline '{"transcript_path":"'"$ROOT/sl.jsonl"'"}'
contains "$ROOT/sl.out" 'ctx 201k' 'statusline prints the fill'
run "$ROOT/sp.out" stop '{"transcript_path":"'"$ROOT/sl.jsonl"'"}'
contains "$ROOT/sp.out" 'ctx 201k]' 'stop prints the fill in its systemMessage'

# 10d. an unexpected crash inside run() is logged, exits 0, and a session-start
#      crash still tells the session how to build the readback by hand.
python3 - "$HOOKS" "$ROOT/crash.log" <<'PY' || fail 'a crash inside run() escaped or went unlogged'
import importlib.util, io, sys, contextlib, json
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from pathlib import Path
def boom(mode, args):
    module.ACTIVE_LOG = Path(sys.argv[2])
    raise RuntimeError("boom")
module.run = boom
out = io.StringIO()
with contextlib.redirect_stdout(out):
    assert module.main(["session-start"]) == 0
assert "build the readback by hand" in out.getvalue(), out.getvalue()
assert module.main(["pre-compact"]) == 0
lines = [json.loads(x) for x in open(sys.argv[2], encoding="utf-8")]
assert lines and lines[-1]["ev"] == "hook-error" and "boom" in lines[-1]["err"], lines
PY
# a non-string transcript_path is ignored rather than crashing the hook.
run "$ROOT/badtype.out" session-start '{"transcript_path":123,"cwd":["a"],"agent_id":{"x":1},"source":5}' \
  --state-dir "$ROOT/state-badtype"
contains "$ROOT/badtype.out" 'CONTROLLER RESUME' 'a malformed hook input still prints the read order'

# 11. the pressure note is delivered as PostToolUse additionalContext JSON.
run "$ROOT/ptu.out" post-tool-use \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","tool_name":"Bash"}' \
  --state-dir "$STATE"
python3 - "$ROOT/ptu.out" <<'PY' || fail 'the pressure note is not valid PostToolUse JSON'
import json, sys
payload = json.load(open(sys.argv[1], encoding="utf-8"))
hook_output = payload["hookSpecificOutput"]
assert hook_output["hookEventName"] == "PostToolUse", payload
assert "Context pressure is rising" in hook_output["additionalContext"], payload
PY

# 11b. CTL-185: the hop-off REMINDER on a compact SessionStart. Four arms, each a fact:
#      (a) warmed + marker unset  -> the line names the verb and the anchor it would write;
#      (b) warmed + marker ALREADY at the anchor -> says warming is already off, never "hop off"
#          (the lie class CTL-183 fixed in the verb, in the reminder this time);
#      (c) NOT warmed -> SILENCE (a session the watcher does not warm has nothing to stop, and this
#          text is read on every compaction, so noise here is a tax on every resume);
#      (d) any source other than `compact` -> SILENCE (the trigger is the event, not a timer).
HOPROOT=$ROOT/hop
mkdir -p "$HOPROOT/controller/keepalive" "$HOPROOT/sessions" "$HOPROOT/projects/-workspaces-x" "$HOPROOT/proc/7"
HOP_SID=aaaaaaaa-1111-2222-3333-444444444444
# The verb's liveness test reads /proc/<pid>/stat and compares field 22, so the fixture carries a
# REAL stat for a REAL live pid; a fabricated pid would make every arm take the refusal path and the
# warmed arms would never be exercised (the "fixture lacks the defect's shape" failure, inverted).
cp /proc/$$/stat "$HOPROOT/proc/7/stat"
HOP_START=$(awk '{ rest=$0; sub(/^[^)]*\) /,"",rest); split(rest,f," "); print f[20] }' "$HOPROOT/proc/7/stat")
printf '{"pid":7,"sessionId":"%s","name":"vbpub-platform","procStart":"%s"}\n' "$HOP_SID" "$HOP_START" \
  > "$HOPROOT/sessions/7.json"
printf '%s\n' '{"type":"assistant","timestamp":"2026-12-23T23:00:00Z","message":{"usage":{"input_tokens":1000}}}' \
  > "$HOPROOT/projects/-workspaces-x/$HOP_SID.jsonl"
hop_start() { # hop_start <outfile> <source> <session-id>; env of the caller applies
  printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","source":"%s"}' "$3" "$TRANSCRIPT" "$ROOT" "$2" \
  | env CONTROLLER_HOME="$HOPROOT/controller" KEEPALIVE_SESSIONS_DIR="$HOPROOT/sessions" \
        KEEPALIVE_PROJECTS_DIR="$HOPROOT/projects" KEEPALIVE_PROC="$HOPROOT/proc" \
        python3 "$HOOKS" session-start --state-dir "$ROOT/state-hop$4" --extract "$BIN/fake-extract" > "$1" 2>&1
}
rm -f "$HOPROOT/controller/keepalive/$HOP_SID.abort"
hop_start "$ROOT/hop-a.out" compact "$HOP_SID" ""
contains "$ROOT/hop-a.out" 'HOP OFF?' 'a warmed session compacting is told it may stop warming'
contains "$ROOT/hop-a.out" 'ctl hop-off' 'the reminder names the verb, not just the idea'
[[ ! -e $HOPROOT/controller/keepalive/$HOP_SID.abort ]] || fail 'the reminder WROTE a marker (it must only remind; --dry-run writes nothing)'
printf '%s\n' 1798066800 > "$HOPROOT/controller/keepalive/$HOP_SID.abort"
hop_start "$ROOT/hop-b.out" compact "$HOP_SID" "b"
contains "$ROOT/hop-b.out" 'WARMING IS ALREADY OFF' 'a marker already at the anchor is reported as already off'
not_contains 'HOP OFF?' 'the reminder does not propose work already done' "$ROOT/hop-b.out"
rm -f "$HOPROOT/controller/keepalive/$HOP_SID.abort"
hop_start "$ROOT/hop-c.out" compact 'bbbbbbbb-2222-3333-4444-555555555555' "c"
not_contains 'HOP OFF?' 'an UNWARMED session gets silence, not a reminder of nothing' "$ROOT/hop-c.out"
not_contains 'NOT WARMED' 'an unwarmed session is not lectured about coverage on every compaction' "$ROOT/hop-c.out"
hop_start "$ROOT/hop-d.out" startup "$HOP_SID" "d"
not_contains 'HOP OFF?' 'a startup is not a compaction' "$ROOT/hop-d.out"

# 12. statusline and stop are quiet, valid, and never raise.
run "$ROOT/status.out" statusline '{}'
contains "$ROOT/status.out" 'ctx ?' 'statusline without a transcript still answers'
run "$ROOT/stop.out" stop '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'"}'
python3 - "$ROOT/stop.out" <<'PY' || fail 'the stop marker is not valid JSON'
import json, sys
payload = json.load(open(sys.argv[1], encoding="utf-8"))
assert "ctx" in payload["systemMessage"], payload
PY

# 12a. the Stop backstop (DEC-015): a top-level controller at fill >= force (300000) gets
#      {"decision":"block","reason": ...} naming `ctl compact --self ... --spec -`, once per
#      fill band, never when the harness says stop_hook_active, never for an agent/spawned
#      session, and fail open on a bad transcript.
STOPD=$ROOT/state-stop
mkdir -p "$STOPD"
python3 "$ROOT/mk.py" "$ROOT/stop-hi.jsonl" 300000
python3 "$ROOT/mk.py" "$ROOT/stop-lo.jsonl" 299999
stop_call() { # stop_call <out> <sid> <transcript> [hook json extra] [ctl args...]
  local out=$1 sid=$2 transcript=$3 extra=${4:-}
  shift 3
  (( $# )) && shift
  run "$out" stop '{"session_id":"'"$sid"'","transcript_path":"'"$transcript"'","cwd":"'"$ROOT"'"'"$extra"'}' \
    --state-dir "$STOPD" "$@"
}
stop_payload() { python3 - "$1" <<'PY'
import json, sys
payload = json.load(open(sys.argv[1], encoding="utf-8"))
print(payload.get("decision") or "none")
assert "systemMessage" in payload or payload.get("decision") == "block", payload
PY
}
# below the force threshold: the plain systemMessage, never a decision
stop_call "$ROOT/stop-lo.out" stop-lo "$ROOT/stop-lo.jsonl"
[[ $(stop_payload "$ROOT/stop-lo.out") == none ]] || fail 'a Stop below 300k blocked'
contains "$ROOT/stop-lo.out" 'ctx 299k' 'below the force threshold the Stop marker still carries the fill'
# at the force threshold: decision:block, the reason names the atomic self-compact call
stop_call "$ROOT/stop-hi1.out" stop-hi1 "$ROOT/stop-hi.jsonl"
[[ $(stop_payload "$ROOT/stop-hi1.out") == block ]] || fail 'a Stop at 300k did not block'
contains "$ROOT/stop-hi1.out" 'ctl compact --self' 'the stop-block reason names ctl compact --self'
contains "$ROOT/stop-hi1.out" '--spec -' 'the stop-block reason names the one-call --spec payload'
contains "$ROOT/stop-hi1.out" '--keep' 'the stop-block reason names the required --keep selector'
# the same band again: the once-per-band marker stops a loop
stop_call "$ROOT/stop-hi2.out" stop-hi1 "$ROOT/stop-hi.jsonl"
[[ $(stop_payload "$ROOT/stop-hi2.out") == none ]] || fail 'a second Stop in the same band blocked again'
contains "$ROOT/stop-hi2.out" 'ctx 300k' 'the second Stop in a band prints the plain marker'
# a Stop covered by the harness's own stop_hook_active guard never blocks
stop_call "$ROOT/stop-act.out" stop-act "$ROOT/stop-hi.jsonl" ',"stop_hook_active":true'
[[ $(stop_payload "$ROOT/stop-act.out") == none ]] || fail 'stop_hook_active:true still blocked'
# a fresh band: falling below the threshold clears the marker, so a later Stop at 300k blocks again
stop_call "$ROOT/stop-band.out" stop-hi1 "$ROOT/stop-lo.jsonl"
[[ $(stop_payload "$ROOT/stop-band.out") == none ]] || fail 'a Stop below 300k blocked'
stop_call "$ROOT/stop-hi3.out" stop-hi1 "$ROOT/stop-hi.jsonl"
[[ $(stop_payload "$ROOT/stop-hi3.out") == block ]] || fail 'the stop-block marker did not reset below the force threshold'
# not for an agent or a spawned session
CTX_HOOK_ROLE=agent stop_call "$ROOT/stop-agent.out" stop-agent "$ROOT/stop-hi.jsonl"
[[ $(stop_payload "$ROOT/stop-agent.out") == none ]] || fail 'an agent session was stop-blocked'
stop_call "$ROOT/stop-sub.out" stop-sub "$ROOT/stop-hi.jsonl" ',"agent_id":"child1"'
[[ $(stop_payload "$ROOT/stop-sub.out") == none ]] || fail 'a subagent Stop was blocked'
stop_call "$ROOT/stop-spawned.out" stop-spawned "$ROOT/stop-hi.jsonl" '' --session-kind spawned
[[ $(stop_payload "$ROOT/stop-spawned.out") == none ]] || fail 'a spawned session was stop-blocked'
# fail open: an unreadable transcript answers the plain marker and exits 0
stop_call "$ROOT/stop-bad.out" stop-bad "$ROOT/no-such-transcript.jsonl"
[[ $(stop_payload "$ROOT/stop-bad.out") == none ]] || fail 'a bad transcript was stop-blocked'
contains "$ROOT/stop-bad.out" 'ctx ?' 'a bad transcript still prints the unknown-fill marker'
contains "$STOPD/hooks/hook-log.jsonl" '"ev": "stop-block"' 'a stop-block is logged'
# pre-compact and session-start drop the stop marker with the grace count (a new band begins)
printf '{"blocked": true, "at": 300000}' > "$STOPD/hooks/stopblock-stop-band-main.json"
run "$ROOT/stop-pc.out" pre-compact '{"session_id":"stop-band","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' --state-dir "$STOPD" --extract "$BIN/fake-extract"
[[ ! -e $STOPD/hooks/stopblock-stop-band-main.json ]] || fail 'pre-compact did not drop the stop-block marker'
printf '{"blocked": true, "at": 300000}' > "$STOPD/hooks/stopblock-stop-band-main.json"
run "$ROOT/stop-ss.out" session-start '{"session_id":"stop-band","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","source":"startup"}' --state-dir "$STOPD" --extract "$BIN/fake-extract"
[[ ! -e $STOPD/hooks/stopblock-stop-band-main.json ]] || fail 'session-start did not drop the stop-block marker'

# 12b. the estate digest (AGC-52 step 3): a SESSION subscription delivered batched on the
#      existing PostToolUse path. The collector runs at most once per bucket; the FIRST
#      successful collection is a silent baseline (the hook's other witnesses stay silent);
#      an unchanged estate then says nothing; a changed one says ONE bounded block; and a
#      collector that cannot deliver says ESTATE FAILED -- silence must be EARNED.
ESTATE=$ROOT/state-estate
mkdir -p "$ESTATE"
python3 "$ROOT/mk.py" "$ROOT/estate.jsonl" 50000
ESTATE_JSON='{"session_id":"est","transcript_path":"'"$ROOT"'/estate.jsonl","cwd":"'"$ROOT"'","tool_name":"Bash"}'
estate_call() { # estate_call <out> <now> [more hook args...]; the caller's CTX_ESTATE_CMD applies
  local out=$1 now=$2
  shift 2
  hook post-tool-use "$ESTATE_JSON" --state-dir "$ESTATE" --estate-now "$now" "$@" > "$out"
}
cat > "$BIN/fake-estate-change" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_ESTATE_LOG"
printf 'GATE tests BUDGET_EXCEEDED v1001 6af1201 [x/lane.log] -- UNPROVEN (AGC-51)\n'
SH
chmod +x "$BIN/fake-estate-change"
cat > "$BIN/fake-estate-fail" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_ESTATE_LOG"
printf 'cannot read the estate root\n' >&2
exit 7
SH
chmod +x "$BIN/fake-estate-fail"
cat > "$BIN/fake-estate-big" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_ESTATE_LOG"
for i in $(seq 1 400); do printf 'GATE row %s needs a look [evidence/%s/lane.log]\n' "$i" "$i"; done
SH
chmod +x "$BIN/fake-estate-big"
# A digest sized BETWEEN the OLD 9,000 literal and the REAL 10,000 cap: 9,400 chars. This is the CTL-154
# boundary witness -- at the old literal it is CUT (the truncation marker appears), at the cap it is
# delivered whole. It must PASS only once the constant is the cap, never the literal.
cat > "$BIN/fake-estate-medium" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_ESTATE_LOG"
# one marker the assertion can look for at the END of the row, then pad to 9,400 chars total
head='GATE row 9400 END-OF-MEDIUM-DIGEST needs a look'
pad=$((9400 - ${#head} - 1))
printf '%s' "$head"
printf ' %*s' "$pad" '' | tr ' ' 'x'
printf '\n'
SH
chmod +x "$BIN/fake-estate-medium"
: > "$FAKE_ESTATE_LOG"
estate_call "$ROOT/est1.out" 100
[[ ! -s $ROOT/est1.out ]] || fail 'the first successful collection was not a silent baseline'
[[ -f $ESTATE/hooks/estate-est-main.json ]] || fail 'the digest state is not <state>/hooks/estate-<session>-<who>.json'
estate_call "$ROOT/est2.out" 150
[[ ! -s $ROOT/est2.out ]] || fail 'an unchanged estate inside its bucket spoke'
[[ $(wc -l < "$FAKE_ESTATE_LOG") -eq 1 ]] || fail 'the digest collector was re-run inside its batch bucket'
CTX_ESTATE_CMD=$BIN/fake-estate-change estate_call "$ROOT/est3.out" 400
contains "$ROOT/est3.out" 'GATE tests BUDGET_EXCEEDED' 'a changed estate emits the digest row'
python3 - "$ROOT/est3.out" <<'PY' || fail 'the digest block is not ONE bounded PostToolUse additionalContext'
import json, sys
payload = json.load(open(sys.argv[1], encoding="utf-8"))
output = payload["hookSpecificOutput"]
assert output["hookEventName"] == "PostToolUse", payload
text = output["additionalContext"]
assert len(text) <= 9000, len(text)
assert "BUDGET_EXCEEDED" in text, text
PY
estate_call "$ROOT/est4.out" 401
[[ ! -s $ROOT/est4.out ]] || fail 'the changed digest spoke again inside its bucket'
CTX_ESTATE_CMD=$BIN/fake-estate-fail estate_call "$ROOT/est5.out" 700
contains "$ROOT/est5.out" 'ESTATE FAILED' 'a collector failure is spoken, never silent'
contains "$ROOT/est5.out" 'exited 7' 'the FAILED line names the failure it saw'
CTX_ESTATE_CMD=$BIN/fake-estate-fail estate_call "$ROOT/est6.out" 701
[[ ! -s $ROOT/est6.out ]] || fail 'the same collector failure was repeated inside its bucket'
CTX_ESTATE_CMD=$ROOT/no-such-collector estate_call "$ROOT/est7.out" 1200
contains "$ROOT/est7.out" 'ESTATE FAILED' 'an unrunnable collector is a distinct failure, spoken'
CTX_ESTATE_CMD=$BIN/fake-estate-big estate_call "$ROOT/est8.out" 1400
contains "$ROOT/est8.out" 'GATE row 1 needs a look' 'the bounded digest still carries its first rows'
contains "$ROOT/est8.out" 'truncated at the hook cap' 'an oversized digest is bounded, not passed whole'
python3 - "$ROOT/est8.out" <<'PY' || fail 'the oversized digest was not bounded to the hook cap'
import json, sys
text = json.load(open(sys.argv[1], encoding="utf-8"))["hookSpecificOutput"]["additionalContext"]
assert len(text) <= 10000, len(text)
PY
# CTL-154 boundary witness: a 9,400-char digest survives WHOLE. At the old 9_000 literal it was cut (the
# marker appeared and END-OF-MEDIUM-DIGEST was gone); at the real 10,000 cap it arrives intact. This
# assertion FAILS at 9,000 and PASSES at 10,000, so the boundary is proven to be the cap, not the literal.
CTX_ESTATE_CMD=$BIN/fake-estate-medium estate_call "$ROOT/est9.out" 1600
python3 - "$ROOT/est9.out" <<'PY' || fail 'a digest between 9000 and 10000 was cut instead of delivered whole (CTL-154: the cap is 10000, not the 9000 literal)'
import json, sys
text = json.load(open(sys.argv[1], encoding="utf-8"))["hookSpecificOutput"]["additionalContext"]
assert "truncated at the hook cap" not in text, "the 9,400-char digest was truncated at the old 9,000 literal"
assert "END-OF-MEDIUM-DIGEST" in text, "the digest tail was lost"
PY
# the DEFAULT collector argv is derived from PATH, never a second literal default.
python3 - "$HOOKS" <<'PY' || fail 'the default collector argv is not agctl estate --digest'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
os.environ.pop("CTX_ESTATE_CMD", None)
_, args = module.options(["post-tool-use"])
args.estate_cmd = None
module.shutil.which = lambda name: f"/fake/bin/{name}" if name == "agctl" else None
argv, why = module.estate_command(args)
assert argv == ["/fake/bin/agctl", "estate", "--digest"], (argv, why)
PY

# 13. no raise: garbage stdin, an unknown mode and a bad flag all exit 0.
printf 'not json at all' | python3 "$HOOKS" pre-compact > "$ROOT/garbage.out" 2>&1 \
  || fail 'garbage stdin failed the hook'
run "$ROOT/unknown.out" not-a-mode '{}'
printf '{}' | python3 "$HOOKS" session-start --bad-flag > "$ROOT/badflag.out" 2>&1 \
  || fail 'a bad flag failed the hook'

# 14. a controller readback carries NO goal anchor (its anchor is plan.yaml);
#     a spawned session's controller can pin one with --goal-file.
not_contains '--goal-prompt' 'a controller readback must not carry the first prompt as a goal' \
  "$FAKE_EXTRACT_LOG"
GOAL=$ROOT/goal.md
printf 'Hold the release line until the report is signed.\n' > "$GOAL"
run "$ROOT/pc-goal.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"manual"}' \
  --state-dir "$ROOT/state-goal" --extract "$BIN/fake-extract" --goal-file "$GOAL"
contains "$FAKE_EXTRACT_LOG" "--goal-file $GOAL" 'an optional goal file is forwarded to the extract'
export FAKE_EXTRACT_RC=2
run "$ROOT/pc-goalfail.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-goalfail" --extract "$BIN/fake-extract" --goal-file "$GOAL"
unset FAKE_EXTRACT_RC
run "$ROOT/ss-goalfail.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-goalfail" \
  --extract "$BIN/fake-extract" --goal-file "$GOAL"
contains "$ROOT/ss-goalfail.out" "--goal-file $GOAL" 'the manual command keeps the pinned goal'

# 14a. the goal anchor: only a SPAWNED session (kind) or an explicit flag/env
#      asks for it; --goal-file wins over it.
PC_JSON='{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}'
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-spawned.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-k1" \
  --extract "$BIN/fake-extract" --session-kind spawned
contains "$FAKE_EXTRACT_LOG" '--goal-prompt' 'a spawned session asks for its goal prompt'
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-flag.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-k2" \
  --extract "$BIN/fake-extract" --goal-prompt
contains "$FAKE_EXTRACT_LOG" '--goal-prompt' 'an explicit flag asks for the goal prompt'
: > "$FAKE_EXTRACT_LOG"
CTX_READBACK_GOAL_PROMPT=1 run "$ROOT/pc-env.out" pre-compact "$PC_JSON" \
  --state-dir "$ROOT/state-k3" --extract "$BIN/fake-extract"
contains "$FAKE_EXTRACT_LOG" '--goal-prompt' 'the env switch asks for the goal prompt'
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-both.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-k4" \
  --extract "$BIN/fake-extract" --goal-prompt --goal-file "$GOAL"
not_contains '--goal-prompt' 'a pinned goal file wins over the first prompt' "$FAKE_EXTRACT_LOG"
contains "$FAKE_EXTRACT_LOG" "--goal-file $GOAL" 'the pinned goal file is forwarded'
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-ctl.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-k5" \
  --extract "$BIN/fake-extract" --session-kind controller
not_contains '--goal-prompt' 'an explicit controller never gets the first prompt' "$FAKE_EXTRACT_LOG"

# 14d. a PreCompact fired inside a subagent builds nothing into the controller's
#      state (unless a kind is named explicitly); it still exits 0.
: > "$FAKE_EXTRACT_LOG"
SUB_PC='{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto","agent_id":"child9"}'
run "$ROOT/pc-sub.out" pre-compact "$SUB_PC" --state-dir "$ROOT/state-sub" \
  --extract "$BIN/fake-extract"
[[ ! -s $FAKE_EXTRACT_LOG ]] || fail 'a subagent compaction ran the extract'
! compgen -G "$ROOT/state-sub/readback-state*" > /dev/null || fail 'a subagent compaction touched the readback state'
! compgen -G "$ROOT/state-sub/hooks/readback-state*" > /dev/null || fail 'a subagent compaction wrote a readback state under hooks/'
contains "$ROOT/state-sub/hooks/hook-log.jsonl" 'subagent compaction' 'the skipped subagent compaction is logged'
SUB_OWN='{"session_id":"sess","transcript_path":"'"$ROOT/transcripts/parent-session.jsonl"'","cwd":"'"$ROOT"'","trigger":"auto","agent_id":"child1"}'
run "$ROOT/pc-sub2.out" pre-compact "$SUB_OWN" --state-dir "$ROOT/state-sub2" \
  --extract "$BIN/fake-extract" --session-kind spawned
contains "$FAKE_EXTRACT_LOG" "agent-child1.jsonl" 'an explicit kind builds from the subagent own transcript'
contains "$FAKE_EXTRACT_LOG" '--goal-prompt' 'an explicit spawned kind asks for the goal prompt'

# 14e. redaction patterns reach the extract (flag and env), and a pattern -- which
#      can itself be a secret -- is never logged, stored or printed.
: > "$FAKE_EXTRACT_LOG"
CTX_READBACK_REDACT_PATTERNS=$'env-pattern-secret-1\n\nenv-pattern-secret-2' \
  run "$ROOT/pc-redact.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-redact" \
  --extract "$BIN/fake-extract" --redact-pattern flag-pattern-secret
contains "$FAKE_EXTRACT_LOG" '--redact-pattern flag-pattern-secret' 'the flag pattern reaches the extract'
contains "$FAKE_EXTRACT_LOG" '--redact-pattern env-pattern-secret-1' 'the first env pattern reaches the extract'
contains "$FAKE_EXTRACT_LOG" '--redact-pattern env-pattern-secret-2' 'the second env pattern reaches the extract'
[[ $(grep -o -- '--redact-pattern' "$FAKE_EXTRACT_LOG" | wc -l) == 3 ]] || fail 'a blank env line became a pattern'
not_contains 'pattern-secret' 'a redaction pattern must never be stored or logged' \
  "$ROOT/state-redact/hooks/readback-state-sess-1.json" "$ROOT/state-redact/hooks/hook-log.jsonl" \
  "$ROOT/pc-redact.out"
contains "$ROOT/state-redact/hooks/readback-state-sess-1.json" '<REGEX>' 'the stored command shows a placeholder'
export FAKE_EXTRACT_RC=2
CTX_READBACK_REDACT_PATTERNS='env-pattern-secret-1' run "$ROOT/pc-redact-fail.out" pre-compact "$PC_JSON" \
  --state-dir "$ROOT/state-redact-fail" --extract "$BIN/fake-extract"
unset FAKE_EXTRACT_RC
CTX_READBACK_REDACT_PATTERNS='env-pattern-secret-1' run "$ROOT/ss-redact.out" session-start "$MAIN_JSON" \
  --state-dir "$ROOT/state-redact-fail" --extract "$BIN/fake-extract"
contains "$ROOT/ss-redact.out" '--redact-pattern <REGEX>' 'the manual command names the redaction flag'
not_contains 'pattern-secret' 'the manual command must not print a pattern' "$ROOT/ss-redact.out"

# 14f. a pattern can be a secret, so no hook record may repeat it. With a pattern
#      configured the hook withholds the extract's own error text and rewrites the
#      placeholder line the tool writes (nyxloom 0.13.0 names the matching pattern
#      in both places). Without patterns nothing is withheld or rewritten.
PATTERN='fix1-madeup-pattern-zbq7'
OKSTATE=$ROOT/state-pattern-ok
: > "$FAKE_EXTRACT_LOG"
FAKE_EXTRACT_ECHO_PATTERNS=1 CTX_READBACK_REDACT_PATTERNS=$PATTERN \
  run "$ROOT/pc-pattern-ok.out" pre-compact "$PC_JSON" --state-dir "$OKSTATE" \
  --extract "$BIN/fake-extract"
OKRB=$OKSTATE/readback-sess-1-1.md
[[ -f $OKRB ]] || fail 'the patterned build wrote no readback'
contains "$OKRB" '[redacted paragraph]' 'the placeholder line is rewritten to the bare placeholder'
not_contains 'matched' 'the rewritten placeholder keeps none of the tool detail' "$OKRB"
not_contains '--redact-pattern' 'the rewritten placeholder names no option' "$OKRB"
contains "$OKRB" 'Goal of the session' 'the other readback lines are kept'
contains "$OKRB" 'fake light+darkness: secret-token-fixture must never appear' 'the rest of the readback is kept'
not_contains "$PATTERN" 'no hook record may name the pattern' \
  "$OKRB" "$OKSTATE/hooks/readback-state-sess-1.json" "$OKSTATE/hooks/hook-log.jsonl" \
  "$ROOT/pc-pattern-ok.out"
python3 - "$OKSTATE/hooks/readback-state-sess-1.json" "$OKSTATE/hooks/hook-log.jsonl" "$OKRB" <<'PY' \
  || fail 'the recorded size does not describe the written readback'
import json, os, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
log = [json.loads(line) for line in open(sys.argv[2], encoding="utf-8") if line.strip()]
builds = [r for r in log if r.get("ev") == "readback"]
text = open(sys.argv[3], encoding="utf-8").read()
assert state["ok"] is True, state
assert state["bytes"] == len(text) == os.path.getsize(sys.argv[3]), state
assert builds[-1]["bytes"] == len(text), builds[-1]
assert builds[-1]["estimated_tokens"] == max(1, len(text) // 4), builds[-1]
PY
run "$ROOT/ss-pattern-ok.out" session-start "$MAIN_JSON" --state-dir "$OKSTATE" --extract "$BIN/fake-extract"
not_contains "$PATTERN" 'a successful build leaves the pattern out of the SessionStart output' \
  "$ROOT/ss-pattern-ok.out"
# a failed build: the extract names the invalid pattern on stderr, so the hook keeps
# no extract text at all -- neither in the log, the state, nor the two outputs.
FAKE_EXTRACT_ECHO_PATTERNS=1 FAKE_EXTRACT_RC=2 CTX_READBACK_REDACT_PATTERNS=$PATTERN \
  run "$ROOT/pc-pattern-fail.out" pre-compact "$PC_JSON" --state-dir "$ROOT/state-pattern-fail" \
  --extract "$BIN/fake-extract"
contains "$ROOT/pc-pattern-fail.out" \
  'extract exited 2 (detail withheld: redaction patterns are configured)' \
  'a patterned failure withholds the extract text from the summariser note'
run "$ROOT/ss-pattern-fail.out" session-start "$MAIN_JSON" \
  --state-dir "$ROOT/state-pattern-fail" --extract "$BIN/fake-extract"
contains "$ROOT/ss-pattern-fail.out" \
  'LAST BUILD FAILED: extract exited 2 (detail withheld: redaction patterns are configured)' \
  'the failure the next session reads is withheld too'
not_contains "$PATTERN" 'a patterned failure repeats the pattern nowhere' \
  "$ROOT/pc-pattern-fail.out" "$ROOT/ss-pattern-fail.out" \
  "$ROOT/state-pattern-fail/hooks/readback-state-sess-1.json" \
  "$ROOT/state-pattern-fail/hooks/hook-log.jsonl"
[[ ! -e $ROOT/state-pattern-fail/readback-sess-1-1.md ]] || fail 'a failed build wrote a readback'
# the `except Exception` path: an extract that cannot be executed at all.
printf '#!/usr/bin/env bash\n' > "$BIN/fake-extract-not-executable"
CTX_READBACK_REDACT_PATTERNS=$PATTERN run "$ROOT/pc-pattern-exc.out" pre-compact "$PC_JSON" \
  --state-dir "$ROOT/state-pattern-exc" --extract "$BIN/fake-extract-not-executable"
matches "$ROOT/pc-pattern-exc.out" \
  'could not run: (PermissionError|FileNotFoundError) \(detail withheld: redaction patterns are configured\)' \
  'the exception class is named and its message withheld when a pattern is configured'
not_contains "$PATTERN" 'the exception path repeats no pattern' \
  "$ROOT/pc-pattern-exc.out" "$ROOT/state-pattern-exc/hooks/hook-log.jsonl"
# control: with no pattern configured the same texts are kept as before -- the
# stderr line reaches the reason and a placeholder-like line is left untouched.
FAKE_EXTRACT_RC=2 FAKE_EXTRACT_STDERR="error: --redact-pattern '(left-as-was)': invalid regex: x" \
  run "$ROOT/pc-nopattern-fail.out" pre-compact "$PC_JSON" \
  --state-dir "$ROOT/state-nopattern-fail" --extract "$BIN/fake-extract"
contains "$ROOT/pc-nopattern-fail.out" \
  "error: --redact-pattern '(left-as-was)': invalid regex: x" \
  'without a configured pattern the extract error text is still carried'
not_contains 'detail withheld' 'nothing is withheld when no pattern is configured' \
  "$ROOT/pc-nopattern-fail.out"
FAKE_EXTRACT_EXTRA_STDOUT="[redacted paragraph -- matched --redact-pattern 'left-as-was']" \
  run "$ROOT/pc-nopattern-ok.out" pre-compact "$PC_JSON" \
  --state-dir "$ROOT/state-nopattern-ok" --extract "$BIN/fake-extract"
contains "$ROOT/state-nopattern-ok/readback-sess-1-1.md" \
  "[redacted paragraph -- matched --redact-pattern 'left-as-was']" \
  'without a configured pattern a placeholder-like line is left untouched'

# 14b. an extract that reports `none` (an empty delta) must NOT overwrite the
#      stored marker: the next readback would otherwise restart from scratch.
export FAKE_MARKER=none
run "$ROOT/pc-nonemarker.out" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-goal" --extract "$BIN/fake-extract"
unset FAKE_MARKER
python3 - "$ROOT/state-goal/hooks/readback-state-sess-1.json" <<'PY' || fail 'a none marker replaced the stored marker'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["marker"] == "fake-marker-7", state
assert state["ok"] is True and state["n"] == 2, state
PY

# 14c. the SessionStart output is capped under the harness's 10,000 characters
#      even when the stored failure reason is enormous.
mkdir -p "$ROOT/state-huge/hooks"
python3 - "$ROOT/state-huge/hooks/readback-state-sess-1.json" <<'PY'
import json, sys
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"ok": False, "reason": "x" * 30_000, "marker": "m1"}, handle)
PY
run "$ROOT/ss-huge.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-huge" \
  --extract "$BIN/fake-extract"
python3 - "$ROOT/ss-huge.out" <<'PY' || fail 'an enormous failure reason overflowed the SessionStart cap'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
assert len(text) <= 10000, len(text)
assert text.startswith("CONTROLLER RESUME"), text[:80]
PY

# 16. readback state is per session: two sessions share one state dir and never see
#     each other's files, markers or numbers; a failed build is never covered by an
#     older readback; a session that never built one gets the manual command.
PS=$ROOT/state-ps
mkdir -p "$PS"
printf 'legacy readback of another session\n' > "$PS/readback-8.md"
pc_json() { printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","trigger":"auto"}' "$1" "$TRANSCRIPT" "$ROOT"; }
ss_json() { printf '{"session_id":"%s","transcript_path":"%s","cwd":"%s","source":"compact"}' "$1" "$TRANSCRIPT" "$ROOT"; }
run "$ROOT/ps-a1.out" pre-compact "$(pc_json sess-A)" --state-dir "$PS" --extract "$BIN/fake-extract"
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/ps-b1.out" pre-compact "$(pc_json sess-B)" --state-dir "$PS" --extract "$BIN/fake-extract"
[[ -f $PS/readback-sess-A-1.md && -f $PS/readback-sess-B-1.md ]] || fail 'each session did not get its own readback file'
not_contains '--since' 'session B must not start from session A marker' "$FAKE_EXTRACT_LOG"
run "$ROOT/ps-a2.out" pre-compact "$(pc_json sess-A)" --state-dir "$PS" --extract "$BIN/fake-extract"
[[ -f $PS/readback-sess-A-2.md && ! -e $PS/readback-sess-B-2.md ]] || fail 'readback numbers are not per session'
run "$ROOT/ps-ssa.out" session-start "$(ss_json sess-A)" --state-dir "$PS" --extract "$BIN/fake-extract"
contains "$ROOT/ps-ssa.out" "$PS/readback-sess-A-2.md" 'session A is pointed at its own newest readback'
not_contains 'readback-sess-B' 'session A is never pointed at session B' "$ROOT/ps-ssa.out"
not_contains 'readback-8.md' 'a legacy session-less readback is never printed' "$ROOT/ps-ssa.out"
run "$ROOT/ps-ssb.out" session-start "$(ss_json sess-B)" --state-dir "$PS" --extract "$BIN/fake-extract"
contains "$ROOT/ps-ssb.out" "$PS/readback-sess-B-1.md" 'session B is pointed at its own readback'
FAKE_EXTRACT_RC=2 run "$ROOT/ps-a3.out" pre-compact "$(pc_json sess-A)" --state-dir "$PS" --extract "$BIN/fake-extract"
run "$ROOT/ps-ssa2.out" session-start "$(ss_json sess-A)" --state-dir "$PS" --extract "$BIN/fake-extract"
contains "$ROOT/ps-ssa2.out" 'LAST BUILD FAILED' 'a failed build is reported'
contains "$ROOT/ps-ssa2.out" 'BUILD IT BY HAND' 'a failed build yields the manual command'
not_contains 'NEWEST READBACK' 'a stale readback is not printed after a failed build' "$ROOT/ps-ssa2.out"
not_contains 'readback-sess-A-2.md' 'the older readback is not named after a failed build' "$ROOT/ps-ssa2.out"
run "$ROOT/ps-ssb2.out" session-start "$(ss_json sess-B)" --state-dir "$PS" --extract "$BIN/fake-extract"
contains "$ROOT/ps-ssb2.out" "$PS/readback-sess-B-1.md" 'session B is unaffected by session A failing'
run "$ROOT/ps-ssc.out" session-start "$(ss_json sess-C)" --state-dir "$PS" --extract "$BIN/fake-extract"
contains "$ROOT/ps-ssc.out" 'BUILD IT BY HAND' 'a session that never built one gets the manual command'
not_contains 'NEWEST READBACK' 'a session without a build is never given another readback' "$ROOT/ps-ssc.out"

# 16b. the role rule precedes the main controller's list; a non-writer session is told not to follow it.
python3 - "$ROOT/ro.out" <<'PY' || fail 'the role rule is missing or comes after the list'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
for needle in ("MAIN CONTROLLER (vbpub-main-controller)", "SUB-CONTROLLER vbpub-<topic>", "/STATE.md",
               "-successor.md", "ANY OTHER SESSION", "do not act as a controller", "is NOT yours"):
    assert needle in text, needle
assert text.index("Find your role") < text.index("NEW-LIST-MARKER-ONE"), text
PY
CTX_MAIN_CONTROLLER=vbpub-other run "$ROOT/ro3.out" session-start "$MAIN_JSON" --state-dir "$ROOT/state-ro" --extract "$BIN/fake-extract"
contains "$ROOT/ro3.out" 'MAIN CONTROLLER (vbpub-other)' 'the main controller name is configurable'

# 16c. CTX_HOOK_ROLE=agent skips the readback build like a subagent; an explicit kind still builds.
: > "$FAKE_EXTRACT_LOG"
CTX_HOOK_ROLE=agent run "$ROOT/pc-roleenv.out" pre-compact "$(pc_json sess-R)" --state-dir "$ROOT/state-roleenv" \
  --extract "$BIN/fake-extract"
[[ ! -s $FAKE_EXTRACT_LOG ]] || fail 'CTX_HOOK_ROLE=agent ran the extract'
! compgen -G "$ROOT/state-roleenv/readback-*" > /dev/null || fail 'CTX_HOOK_ROLE=agent wrote a readback'
! compgen -G "$ROOT/state-roleenv/hooks/readback-*" > /dev/null || fail 'CTX_HOOK_ROLE=agent wrote readback state under hooks/'
contains "$ROOT/state-roleenv/hooks/hook-log.jsonl" 'subagent compaction' 'the skipped build is logged'
CTX_HOOK_ROLE=agent run "$ROOT/pc-roleenv2.out" pre-compact "$(pc_json sess-R)" --state-dir "$ROOT/state-roleenv" \
  --extract "$BIN/fake-extract" --session-kind spawned
[[ -f $ROOT/state-roleenv/readback-sess-R-1.md ]] || fail 'an explicit session kind did not build'

# 17. no .controller-state above the cwd: fall back to the repo holding the script; with none, write nothing.
SOLO=$ROOT/solo
mkdir -p "$SOLO/scripts/controller/hooks" "$ROOT/elsewhere"
cp -- "$HOOKS" "$SOLO/scripts/controller/hooks/ctx-hooks.py"
# the hook DERIVES its ladder from the typed controller configuration (agctl's
# controller_config + shipped defaults; one owner); a copied tree needs that package
# where the hook looks for it (parents[3]/agctl/src), exactly as a real checkout has it.
mkdir -p "$SOLO/agctl/src"
cp -a -- "$SCRIPT_DIR/../../../agctl/src/agctl" "$SOLO/agctl/src/agctl"
mkdir -p "$SOLO/home"
# isolate the copied tree from the caller's host config and environment overrides
SOLO_ENV=(env -u AGCTL_CONTROLLER_TOML HOME="$SOLO/home" XDG_CONFIG_HOME="$SOLO/xdg")
python3 "$ROOT/mk.py" "$ROOT/solo.jsonl" 151000
SOLO_JSON='{"session_id":"solo","transcript_path":"'"$ROOT/solo.jsonl"'","cwd":"'"$ROOT/elsewhere"'"}'
printf '%s' "$SOLO_JSON" | "${SOLO_ENV[@]}" CTX_STATE_DIR='' python3 "$SOLO/scripts/controller/hooks/ctx-hooks.py" post-tool-use > "$ROOT/solo1.out" 2>&1 \
  || fail 'a hook with no state directory failed'
contains "$ROOT/solo1.out" 'Context pressure is rising' 'the note is still delivered without a state directory'
[[ ! -e $ROOT/elsewhere/.controller-state && ! -e $SOLO/.controller-state ]] || fail 'the hook created a state directory'
mkdir -p "$SOLO/.controller-state"
printf '%s' "$SOLO_JSON" | "${SOLO_ENV[@]}" CTX_STATE_DIR='' python3 "$SOLO/scripts/controller/hooks/ctx-hooks.py" post-tool-use > "$ROOT/solo2.out" 2>&1 \
  || fail 'the script-repo fallback failed'
[[ -f $SOLO/.controller-state/hooks/hook-log.jsonl ]] || fail 'the script repo state directory was not used'

# 17b. The readback budgets are DERIVATIONS of the typed controller configuration
# (agctl's controller.defaults.toml + one host controller.toml), not literals in the
# hook: an edit to the host TOML must move what the extract is asked for. The solo
# tree copies its own agctl package, so editing that copy's host controller.toml
# cannot affect the real checkout this test runs from.
mkdir -p "$ROOT/solo-host"
cat > "$ROOT/solo-host/controller.toml" <<'TOML'
schema_version = 1
[readback]
budget_tokens = 41000
tail_prose_tokens = 7000
TOML
: > "$FAKE_EXTRACT_LOG"
printf '%s' "$SOLO_JSON" | "${SOLO_ENV[@]}" AGCTL_CONTROLLER_TOML="$ROOT/solo-host/controller.toml" CTX_STATE_DIR='' python3 "$SOLO/scripts/controller/hooks/ctx-hooks.py" pre-compact \
  --state-dir "$ROOT/state-solo3" --extract "$BIN/fake-extract" > "$ROOT/solo3.out" 2>&1 \
  || fail 'a pre-compact build from the solo tree failed'
contains "$FAKE_EXTRACT_LOG" '--budget-tokens 41000' \
  'the readback budget follows the policy file, not a literal in the hook'
contains "$FAKE_EXTRACT_LOG" '--tail-prose-tokens 7000' \
  'the prose tail follows the policy file, not a literal in the hook'
[[ ! -e $ROOT/elsewhere/.controller-state ]] || fail 'the hook wrote under the cwd'

# 18. pre-tool-use, the forced yield: 15 grace calls from 300k (controller.force_grace_calls,
#     DEC-015), then every call is denied except the handover itself (Write/Edit under the state
#     dir or plan.yaml, the atomic `ctl compact` call).
PT=$ROOT/state-pt
mkdir -p "$PT"
python3 "$ROOT/mk.py" "$ROOT/pt-hi.jsonl" 300000
python3 "$ROOT/mk.py" "$ROOT/pt-lo.jsonl" 299999
pt() { # pt <transcript> <sid> <tool> <tool_input json> [more args]: output in $ROOT/pt.out
  local t=$1 sid=$2 tool=$3 input=$4
  shift 4
  run "$ROOT/pt.out" pre-tool-use \
    '{"session_id":"'"$sid"'","transcript_path":"'"$t"'","cwd":"'"$ROOT"'","tool_name":"'"$tool"'","tool_input":'"$input"'}' \
    --state-dir "$PT" "$@"
}
is_denied() { python3 - "$ROOT/pt.out" <<'PY'
import json, sys
out = json.load(open(sys.argv[1], encoding="utf-8"))["hookSpecificOutput"]
assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny", out
text = out["permissionDecisionReason"]
for needle in ("FORCED YIELD", "300k", "15-call grace", "COMPOSE the handover TEXT", "scripts/controller/compact-resume.sh",
               "DETACHED", "end the turn"):
    assert needle in text, (needle, text)
PY
}
# is_denied_with <needle>...: a deny, plus the caller's own needles (the launch template, H1/M1).
is_denied_with() {
  is_denied || return 1
  local needle
  for needle in "$@"; do
    grep -qF -- "$needle" "$ROOT/pt.out" || fail "the deny reason does not name: $needle"
  done
}
is_allowed() { [[ ! -s $ROOT/pt.out ]]; }
pt "$ROOT/pt-lo.jsonl" s1 Bash '{"command":"ls"}'
is_allowed || fail 'a call below 300k was not passed silently'
for i in $(seq 1 15); do
  pt "$ROOT/pt-hi.jsonl" s1 Bash '{"command":"ls"}'
  is_allowed || fail "grace call $i at 300k was denied"
done
pt "$ROOT/pt-hi.jsonl" s1 Bash '{"command":"ls"}'
is_denied || fail 'the 16th call at 300k was not denied with the yield instruction'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"/etc/hostname"}'
is_denied || fail 'a Read after the grace was not denied'
contains "$PT/hooks/hook-log.jsonl" '"ev": "force-deny"' 'a deny is logged'
# the allow-list: the handover itself still passes
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$PT"'/HANDOFF.md","content":"x"}'
is_allowed || fail 'a handover write under the state directory was denied'
pt "$ROOT/pt-hi.jsonl" s1 Edit '{"file_path":"'"$PT"'/handovers/vbpub-x-successor.md","old_string":"a","new_string":"b"}'
is_allowed || fail 'an Edit of a handover file was denied'
# CTL-163 item 1 changes this on purpose. It used to be ALLOWED because "absent carrier" was read
# as `main`, so the plan under `main/` was "its own". An unconfigured session now has NO role, so no
# plan file is its own -- and the deny is the safe answer: writing a guess is how a project
# controller overwrote main's plan (AGC-43). Both arms are pinned, so the rule cannot pass by
# accident: without a carrier it is DENIED, and a session that STATES main may write main's plan.
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$PT"'/main/plan.yaml","content":"x"}'
is_denied || fail 'CTL-163(1): an UNCONFIGURED session was allowed to write a plan file it cannot prove is its own'
pt_as_main() { CTX_TOPIC='main' PI_CTL_NAME='' pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$PT"'/main/plan.yaml","content":"x"}'; }
pt_as_main
is_allowed || fail 'CTL-163(1): a session that STATES role main was denied its own plan'
# 18a. the ONE plan file a NON-main role may write (AGC-43). Witness of the incident: the allow-list
#      permitted `<repo>/plan.yaml` for EVERY role, so a project controller following the handover
#      skill's bare `plan.yaml` wrote MAIN's plan. The topic comes from CTX_TOPIC (or a managed pane's
#      PI_CTL_NAME): the hook JSON carries no role, and the derivation itself lives in plan_path(),
#      the same function resume-read.sh asks through `plan-path`.
pt_as() { # pt_as <role|PI:alias> <tool> <file_path>: pt() in a named role
  local carrier=$1 tool=$2 path=$3
  local payload='{"session_id":"s1","transcript_path":"'"$ROOT"'/pt-hi.jsonl","cwd":"'"$ROOT"'","tool_name":"'"$tool"'","tool_input":{"file_path":"'"$path"'","content":"x"}}'
  if [[ $carrier == PI:* ]]; then
    printf '%s' "$payload" | PI_CTL_NAME=${carrier#PI:} python3 "$HOOKS" pre-tool-use --state-dir "$PT" > "$ROOT/pt.out" 2>&1
  else
    printf '%s' "$payload" | CTX_TOPIC=$carrier python3 "$HOOKS" pre-tool-use --state-dir "$PT" > "$ROOT/pt.out" 2>&1
  fi
}
mkdir -p "$PT/proj"
pt_as proj Write "$PT/proj/plan.yaml"
is_allowed || fail 'a project role was denied its OWN plan file'
pt_as PI:vbpub-proj Write "$PT/proj/plan.yaml"
is_allowed || fail 'a managed pane PI_CTL_NAME alias was denied its own plan file'
# The MAIN controller is addressed by two names (`main` and the long MAIN_CONTROLLER_DEFAULT), and
# the long one must resolve to main too: a pane carrying it would otherwise be denied main's own
# plan at exactly the forced yield the allow-list exists for.
pt_as PI:vbpub-main-controller Write "$PT/main/plan.yaml"
is_allowed || fail 'the main controller long name (vbpub-main-controller) was denied MAIN plan'
mkdir -p "$PT/main"
pt_as proj Write "$PT/main/plan.yaml"
is_denied || fail 'a project role was allowed to write MAIN plan (CTL-163 keeps this true even when main resides INSIDE the state tree)'
contains "$ROOT/pt.out" "$PT/main/plan.yaml" 'the refusal names the plan file it refused'
contains "$ROOT/pt.out" "$PT/proj/plan.yaml" 'the refusal names the role OWN plan path'
# The EXACT sentence, not a substring the generic allow-list phrase also carries ("... and of <own>"):
# a witness another clause can satisfy cannot tell which clause produced it (CTL-126 #3).
contains "$ROOT/pt.out" "Your own plan file is $PT/proj/plan.yaml (topic proj, from CTX_TOPIC)" \
  'the refusal says WHICH file is the role own, and where the role came from'
# Reading main's plan is NOT writing it: a project controller may check what main is doing.
pt_as proj Read "$PT/main/plan.yaml"
is_allowed || fail 'a project role was denied a READ of main plan'
pt_as proj Write "$PT/other-role/plan.yaml"
# CTL-163 / AGC-43, RE-TIGHTENED: the plan single-writer rule now WINS over the broad state
# root. Before CTL-163 this was "KNOWN AND ACCEPTED" -- another role's plan UNDER the state dir
# was allowed because the state root is a writable root by design, and main's plan was safe only
# because it sat OUTSIDE it. Moving main to `<state>/main/plan.yaml` removes that accident of
# location, so the rule can no longer lean on it: a plan file is writable ONLY when it is the
# role's own. This is a DELIBERATE narrowing, recorded as the new contract, not a regression.
is_denied || fail 'another role plan UNDER the state dir was allowed (CTL-163: the plan single-writer rule wins)'
pt_as proj Write "$ROOT/plan.yml"
is_denied || fail 'a .yml spelling of main plan was allowed'
contains "$ROOT/pt.out" 'NOT your plan file' 'the refusal says the named plan is not the role own'
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$ROOT"'/src/code.py","content":"x"}'
is_denied || fail 'a write outside the state directory was allowed'
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$PT"'/../src/escape.md","content":"x"}'
is_denied || fail 'a .. escape out of the state directory was allowed'
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":"'"$PT"'-sibling/x.md","content":"x"}'
is_denied || fail 'a sibling directory sharing the state directory prefix was allowed'
# The launch must be THIS hook's own scripts/controller/compact-resume.sh (M1): a copy under the
# state directory, another checkout's copy, or any second command after the launch is refused. The
# path comes from the hook under test (a mutant copy resolves to its own directory).
LAUNCH_SCRIPT=$(python3 - "$HOOKS" <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(Path(module.controller_dir()) / "compact-resume.sh")
PY
)
CLEAR_SCRIPT=${LAUNCH_SCRIPT%compact-resume.sh}clear-resume.sh
SCRATCH=$ROOT/scratch
mkdir -p "$SCRATCH"
# shellcheck disable=SC2016 # the fixtures carry a literal $TMUX_PANE and $(id)
for launch in \
  "setsid nohup $LAUNCH_SCRIPT \"\$TMUX_PANE\" $PT/compact-guidance.txt $PT/compact-prompt.txt $PT/launch.log >/dev/null 2>&1 &" \
  "nohup $LAUNCH_SCRIPT %13 g.md p.md $PT/launch.log > $PT/launch.log 2>&1 &" \
  "$CLEAR_SCRIPT %4 $PT/prompt.md $PT/launch.log" \
  "bash $LAUNCH_SCRIPT %13 g.md p.md $PT/launch.log"; do
  pt "$ROOT/pt-hi.jsonl" s1 Bash '{"command":"'"${launch//\"/\\\"}"'"}'
  is_allowed || fail "the compact-resume launch was denied: $launch"
done
# the deny reason carries a copy-paste template with the state dir in it (H1)
pt "$ROOT/pt-hi.jsonl" s1 Bash '{"command":"ls"}'
is_denied_with "$LAUNCH_SCRIPT" "$PT/compact-guidance.txt" "under the state dir" "ONE payload" \
  || fail 'the deny reason does not carry the launch template of H1'
contains "$ROOT/pt.out" "ctl compact --self" 'the deny reason names the ATOMIC verb, not only the superseded helper'
contains "$ROOT/pt.out" "--spec -" 'the deny reason carries the ONE-call form'
contains "$ROOT/pt.out" "FALLBACK" 'the deny reason keeps the helper as the FALLBACK, not as the instruction'
# --- CTL-140: a message that RECOMMENDS a command must be shown to pass its OWN gate ---------------
# Operator-reported 2026-12-18: a wp-aio controller at 314k context was denied, tried to build the
# payload in /tmp (denied), then wrote the handover BY HAND and ended the turn with NO `ctl compact`
# and NO helper launched. The message was the defect: it printed `--guidance … --prompt …` inline, so
# it read as "supply these two files", and it told the agent its scratchpad dir passes WITHOUT saying
# where that is. An agent that does not know the path guesses /tmp -- which is denied.
#
# The counterfactual discipline (`counterfactual-must-mirror-the-advice`): take the command the
# message PRINTS and drive it through the same allow-list the message's own deny uses. If the advice
# cannot pass the gate, the advice is wrong no matter how reasonable it reads.
contains "$ROOT/pt.out" 'are bare file names' 'the verb writes them, not the agent'
contains "$ROOT/pt.out" 'nothing needs to exist beforehand' 'the two names are OUTPUT targets'
contains "$ROOT/pt.out" 'you create NO file' 'the payload is STDIN; the agent writes no file'
contains "$ROOT/pt.out" 'DO NOT WRITE' 'the compose-the-text instruction contradicts a file write'
contains "$ROOT/pt.out" 'NEW state section to APPEND' 'STATE section is appended; prior sections stay'
contains "$ROOT/pt.out" 'rotation happens only at the FOLD' 'rotation is the fold only (--keep)'; not_contains 'REPLACED and anything you leave' 'the stale REPLACED wording is gone' "$ROOT/pt.out"
contains "$ROOT/pt.out" 'NEXT number' 'a re-applied block number is refused; the message says so'
# The scratchpad is NAMED when the harness supplies it, so the permission is usable.
scratch_pt() { # scratch_pt [scratchpad json value]: deny reason in $ROOT/pt.out for a denied call
  local sc=${1:-'"'"$ROOT/scratch"'"'}
  printf '%s' '{"session_id":"s1","transcript_path":"'"$ROOT/pt-hi.jsonl"'","cwd":"'"$ROOT"'","scratchpad_dir":'"$sc"',"tool_name":"Bash","tool_input":{"command":"ls"}}' \
    | python3 "$HOOKS" pre-tool-use --state-dir "$PT" > "$ROOT/pt.out" 2>&1
}
scratch_pt
contains "$ROOT/pt.out" "$ROOT/scratch" 'the deny reason NAMES the scratchpad dir it grants'
scratch_pt 'null'
contains "$ROOT/pt.out" 'NOT supplied by this harness' 'a harness without a scratchpad is told it needs none'
# shellcheck disable=SC2016
for bad in \
  "$LAUNCH_SCRIPT %13 g p l; rm -rf /x" \
  "$LAUNCH_SCRIPT %13 g p l && ls" \
  "ls | $LAUNCH_SCRIPT %13 g p l" \
  "echo $LAUNCH_SCRIPT %13" \
  'compact-resume.sh %13 g p l' \
  "$LAUNCH_SCRIPT-evil %13" \
  "$LAUNCH_SCRIPT \$(id) g p l" \
  "$LAUNCH_SCRIPT %13 g p l & git push origin main" \
  "$LAUNCH_SCRIPT & ls" \
  "$LAUNCH_SCRIPT %13 g p l > $HOME/.bashrc" \
  "$PT/scripts/controller/compact-resume.sh %13 g p l" \
  "$ROOT/scripts/controller/compact-resume.sh %13 g p l" \
  'ls
'"$LAUNCH_SCRIPT"' %13 g p l'; do
  pt "$ROOT/pt-hi.jsonl" s1 Bash "$(python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$bad")"
  is_denied || fail "a Bash call that is not just the launch was allowed: $bad"
done
# a lone `&` is a command separator (M1): each of these chains a second command onto the launch.
# shellcheck disable=SC2016
for chained in \
  "$LAUNCH_SCRIPT %13 g p l & rm -rf $ROOT/victim &" \
  "setsid nohup $LAUNCH_SCRIPT %13 g p l > /dev/null & echo done &"; do
  pt "$ROOT/pt-hi.jsonl" s1 Bash "$(python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$chained")"
  is_denied || fail "a lone '&' chained a second command past the allow-list: $chained"
done
# 18c. THE ATOMIC VERB AT THE FORCED YIELD (AGC-46). The pressure note and the deny reason both
#      instruct `ctl compact --spec`; if that call were refused while the FIVE-CALL ritual it replaces
#      (four Writes + the old helper) stayed allowed, the allow-list would invert the intent it exists
#      for. The verb's payload is a HEREDOC and its body is a handover -- markdown that quotes shell
#      commands, so it carries `;`, `|`, `$(...)` and backticks -- and the body is DATA: scanning it
#      as command text would deny the call for its own CONTENT.
COMPACT_VERB=$(python3 - "$HOOKS" <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(Path(module.controller_dir()) / "ctl")
PY
)
is_allowed_command() { # is_allowed_command <label> <command>
  pt "$ROOT/pt-hi.jsonl" s1 Bash "$(python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$2")"
  is_allowed || fail "the atomic verb was DENIED at the forced yield ($1): $2"
}
is_denied_command() { # is_denied_command <label> <command>: a deny, never allowed
  pt "$ROOT/pt-hi.jsonl" s1 Bash "$(python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$2")"
  is_denied || fail "a Bash call the allow-list must refuse was allowed ($1): $2"
}
# A handover body as a real one looks: a control operator, a pipe, a substitution and a backtick.
# shellcheck disable=SC2016 # FIXTURE text on purpose: a real handover quotes these, unexpanded.
HB='## RESUME HERE #4'$'\n''run `date -u`; git log | head -3; $(id)'
verb_spec="$COMPACT_VERB compact --self --pane %13 --state-dir $PT --topic demo --keep 'marker-prefix:## <heading>' --guidance compact-guidance.txt --prompt compact-prompt.txt --spec -"
is_allowed_command 'a --spec file on STDIN' "$verb_spec < $PT/spec.md"
is_allowed_command 'a QUOTED heredoc whose body is a handover' "$verb_spec <<'SPEC'"$'\n'"=== HANDOVER ==="$'\n'"$HB"$'\n''SPEC'
is_allowed_command 'setsid nohup with one trailing & on its own line' "setsid nohup $verb_spec <<'SPEC'"$'\n''body'$'\n''SPEC'$'\n''&'
is_allowed_command 'the --no-resume save-only form' "$verb_spec --no-resume <<'SPEC'"$'\n'"=== HANDOVER ==="$'\n'"$HB"$'\n''SPEC'
is_allowed_command 'the ctl-compact.py backend spelled directly' "$COMPACT_VERB-compact.py --pane %13 --state-dir $PT --spec -"
# CTL-140, the counterfactual: the message's OWN printed verb, in the form a real handover uses, must
# pass the allow-list that the message's deny applies. If it did not, the advice would be refused by
# the gate that gives the advice -- and the agent is left to invent a workaround at 300k context.
is_allowed_command 'the PRINTED --spec - form, with NO pre-created output files' \
  "$verb_spec <<'SPEC'"$'\n''=== HANDOVER ==='$'\n'"$HB"$'\n''=== GUIDANCE ==='$'\n'''$'\n''=== PROMPT ==='$'\n''FIRST ACTION: x'$'\n''=== STATE ==='$'\n''s'$'\n''SPEC'
# `ctl` takes GLOBAL flags BEFORE the verb (`ctl -H claude compact …` is in ctl's own usage line),
# so the allow-list must skip them to the verb word rather than require the verb in position 1: a
# deny that also refuses a legitimate spelling of the command it exists to permit protects nothing.
is_allowed_command 'the -H spelling of the verb' "$COMPACT_VERB -H claude compact --self --pane %13 --state-dir $PT --topic demo --keep 'marker-prefix:## <heading>' --guidance compact-guidance.txt --prompt compact-prompt.txt --spec - <<'SPEC'"$'\n''body'$'\n''SPEC'
is_allowed_command 'the -r spelling of the verb' "$COMPACT_VERB -r implementer compact --pane %13 --state-dir $PT --spec -"
is_allowed_command 'a -- separator before the verb' "$COMPACT_VERB -- compact --pane %13 --state-dir $PT --spec -"
# The other direction, and the one that matters most: what the hook STEERS AWAY FROM. A raw Bash
# heredoc write of the handover (four of these were the observed ritual) is DENIED, and the same
# content through the verb is ALLOWED. A chained command and a non-compact verb stay refused.
is_denied_command 'a raw Bash heredoc write of HANDOFF.md' "cat >> $PT/HANDOFF.md <<'EOF'"$'\n'"$HB"$'\n''EOF'
is_denied_command 'a second command chained after the verb' "$verb_spec < $PT/spec.md ; rm -rf $ROOT/victim"
is_denied_command 'a non-compact ctl verb' "$COMPACT_VERB restart -H claude --compact"
is_denied_command 'a non-compact ctl verb behind a GLOBAL flag' "$COMPACT_VERB -H claude restart --compact"
is_denied_command 'ctl help, which is a flag not a verb' "$COMPACT_VERB --help"
is_denied_command 'an UNQUOTED heredoc whose body expands' "$verb_spec <<SPEC"$'\n'"\$(id)"$'\n''SPEC'
is_denied_command 'an unterminated heredoc' "$verb_spec <<'SPEC'"$'\n''no terminator'
# The H1 allow-list: what an interactive controller really needs once the grace is used. Read is a
# READ-ONLY pass (the harness refuses an Edit of a file this conversation did not Read, and
# resume-read.sh prints HANDOFF.md through a Bash call, so no Read is registered for it).
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$PT"'/HANDOFF.md"}'
is_allowed || fail 'a Read of HANDOFF.md under the state directory was denied (H1)'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$PT"'/../state-pt/plan.yaml"}'
is_allowed || fail 'a Read with a ../ segment inside the state directory was denied'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$PT"'/main/plan.yaml"}'
is_allowed || fail 'a Read of main plan.yaml was denied (CTL-163: it lives under the state root now)'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$LAUNCH_SCRIPT"'"}'
is_allowed || fail 'a Read under scripts/controller/ was denied'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$ROOT"'/src/code.py"}'
is_denied || fail 'a Read outside the allowed roots was allowed'
pt "$ROOT/pt-hi.jsonl" s1 Read '{"file_path":"'"$PT"'-sibling/HANDOFF.md"}'
is_denied || fail 'a Read of a sibling of the state directory was allowed'
# Skill: the controller-handover skill is what the deny tells the session to load.
pt "$ROOT/pt-hi.jsonl" s1 Skill '{"skill":"controller-handover"}'
is_allowed || fail 'the controller-handover skill was denied (H1)'
pt "$ROOT/pt-hi.jsonl" s1 Skill '{"skill":"controller-self-compact"}'
is_allowed || fail 'the controller-self-compact skill was denied (H1)'
pt "$ROOT/pt-hi.jsonl" s1 Skill '{"skill":"assay-cli"}'
is_denied || fail 'an unrelated skill was allowed'
# Write/Edit under the hook input's scratchpad_dir (real hook input carries it).
pt_scratch() { # pt_scratch <tool> <file_path>
  run "$ROOT/pt.out" pre-tool-use \
    '{"session_id":"s1","transcript_path":"'"$ROOT/pt-hi.jsonl"'","cwd":"'"$ROOT"'","scratchpad_dir":"'"$SCRATCH"'","tool_name":"'"$1"'","tool_input":{"file_path":"'"$2"'","content":"x"}}' \
    --state-dir "$PT"
}
pt_scratch Write "$SCRATCH/compact-guidance.txt"
is_allowed || fail 'a Write to the scratchpad dir was denied (H1)'
pt_scratch Edit "$SCRATCH/sub/prompt.txt"
is_allowed || fail 'an Edit inside the scratchpad dir was denied'
pt_scratch Write "$ROOT/src/code.py"
is_denied || fail 'a Write outside the state dir and the scratchpad was allowed'
pt_scratch Write "$SCRATCH-sibling/x.md"
is_denied || fail 'a sibling of the scratchpad dir was allowed'
# MultiEdit is the same handover write as Edit.
pt "$ROOT/pt-hi.jsonl" s1 MultiEdit '{"file_path":"'"$PT"'/HANDOFF.md","edits":[{"old_string":"a","new_string":"b"}]}'
is_allowed || fail 'a MultiEdit of the handover was denied'
pt "$ROOT/pt-hi.jsonl" s1 MultiEdit '{"file_path":"'"$ROOT"'/src/code.py","edits":[]}'
is_denied || fail 'a MultiEdit outside the state directory was allowed'
# fail open: a tool_input that is not an object, a missing file_path, and a garbage payload.
pt "$ROOT/pt-hi.jsonl" s1 Bash '{"command":["ls","-l"]}'
is_denied || fail 'a non-string command was allowed (it must just be denied, not crash)'
pt "$ROOT/pt-hi.jsonl" s1 Write '{"file_path":null}'
is_denied || fail 'a null file_path was allowed'
pt "$ROOT/pt-hi.jsonl" s1 Write '{}'
is_denied || fail 'a write with no file_path was allowed'
pt "$ROOT/pt-hi.jsonl" s1 Bash 'not-an-object'
is_allowed || fail 'stdio that is not hook JSON must deny nothing (the fail-open)'
[[ ! -s $ROOT/pt-garbage.out ]] || fail 'a null tool_input was denied (the fail-open must hold)'
[[ ! -s $ROOT/pt-garbage2.out ]] || fail 'garbage stdin was denied (the fail-open must hold)'

# allowed calls are not counted: 3 handover writes, then 15 plain calls still pass and the 16th is denied
for i in 1 2 3; do pt "$ROOT/pt-hi.jsonl" s2 Write '{"file_path":"'"$PT"'/HANDOFF.md","content":"x"}'; done
for i in $(seq 1 15); do
  pt "$ROOT/pt-hi.jsonl" s2 Bash '{"command":"ls"}'
  is_allowed || fail "plain call $i after handover writes was denied"
done
pt "$ROOT/pt-hi.jsonl" s2 Bash '{"command":"ls"}'
is_denied || fail 'handover writes were counted against the grace'
# the countdown rides on post-tool-use; falling below 300k (a compaction) resets the count
pt "$ROOT/pt-hi.jsonl" s3 Bash '{"command":"ls"}'
pt "$ROOT/pt-hi.jsonl" s3 Bash '{"command":"ls"}'
PT_POST='{"session_id":"s3","transcript_path":"'"$ROOT/pt-hi.jsonl"'","cwd":"'"$ROOT"'","tool_name":"Bash"}'
run "$ROOT/pt-post1.out" post-tool-use "$PT_POST" --state-dir "$PT"
# L4: the 300k step note prints what is LEFT (2 of the 15 grace calls are used), like the countdown,
# not the full grace.
contains "$ROOT/pt-post1.out" 'FORCED YIELD: past 300k. 13 more tool calls pass' 'the 300k note announces the grace that is left'
run "$ROOT/pt-post2.out" post-tool-use "$PT_POST" --state-dir "$PT"
contains "$ROOT/pt-post2.out" '13 grace tool calls left' 'every call past 300k counts the grace down'
pt "$ROOT/pt-lo.jsonl" s3 Bash '{"command":"ls"}'
[[ ! -e $PT/hooks/force-s3-main.json ]] || fail 'the force count survived a compaction'
for i in $(seq 1 15); do pt "$ROOT/pt-hi.jsonl" s3 Bash '{"command":"ls"}'; is_allowed || fail "grace call $i after a reset was denied"; done
# not for agents, not without a readable fill, grace 0 and a moved threshold
for i in 1 2 3 4 5 6 7; do
  CTX_HOOK_ROLE=agent pt "$ROOT/pt-hi.jsonl" s4 Bash '{"command":"ls"}'
  is_allowed || fail 'an agent session was denied'
done
pt "$ROOT/pt-hi.jsonl" s5 Bash '{"command":"ls"}' --session-kind spawned
is_allowed || fail 'a spawned session was denied'
for i in 1 2 3 4 5 6 7; do pt "$ROOT/no-such-transcript.jsonl" s6 Bash '{"command":"ls"}'; is_allowed || fail 'an unreadable fill denied a call'; done
CTX_FORCE_GRACE=0 pt "$ROOT/pt-hi.jsonl" s7 Bash '{"command":"ls"}'
contains "$ROOT/pt.out" '"permissionDecision": "deny"' 'CTX_FORCE_GRACE=0 did not deny the first call'
contains "$ROOT/pt.out" '0-call grace' 'the deny names the configured grace'
CTX_FORCE_AT=350000 pt "$ROOT/pt-hi.jsonl" s8 Bash '{"command":"ls"}'
is_allowed || fail 'CTX_FORCE_AT did not move the forced yield'

# 18c. the tmux host-server guard: a Paned Bash tool inherits $TMUX (the cockpit's default
#      server), so TMUX_TMPDIR is not isolation; destructive verbs are refused unless the lab
#      or an explicit socket is used. This is the 2026-12-13T14:57:16Z incident (the probe
#      `TMUX_TMPDIR=... tmux kill-server` killed every session in the devcontainer).
guard_json() { python3 -c 'import json,sys; print(json.dumps({"command": sys.argv[1]}))' "$1"; }
guard_call() { # guard_call <command> [extra pt args]
  local command=$1
  shift
  pt "$ROOT/pt-lo.jsonl" s-guard Bash "$(guard_json "$command")" "$@"
}
guard_denied() { # guard_denied <needle>: the reason is a PreToolUse deny naming the needle
  python3 - "$ROOT/pt.out" "$1" <<'PY'
import json, sys
out = json.load(open(sys.argv[1], encoding="utf-8"))["hookSpecificOutput"]
assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny", out
assert sys.argv[2] in out["permissionDecisionReason"], out["permissionDecisionReason"]
PY
}
guard_call 'tmux kill-server'
guard_denied 'lab.sh run' || fail 'the tmux kill-server guard did not deny the default server'
# shellcheck disable=SC2016 # the fixture carries a literal $S
guard_call 'TMUX_TMPDIR=$S tmux list-panes -t %1'
guard_denied 'NOT isolation' || fail 'TMUX_TMPDIR was accepted as a private server (the 2026-12-13 shape)'
# shellcheck disable=SC2016 # the fixture carries a literal $S
guard_call 'TMUX_TMPDIR=$S tmux kill-server'
guard_denied 'NOT isolation' || fail 'TMUX_TMPDIR + kill-server was not treated as the host server'
guard_call 'tmux kill-session'
guard_denied 'bare' || fail 'a bare tmux kill-session was allowed'
guard_call "bash -c 'tmux kill-server'"
guard_denied 'kill-server' || fail 'a -c-wrapped tmux kill-server was allowed'
# a wrapper must not hide the verb: sudo/env/xargs and a shell -c payload all keep
# tmux+kill-server in one segment.
guard_call 'sudo tmux kill-server'
guard_denied 'lab.sh run' || fail 'sudo hid tmux kill-server'
guard_call 'env tmux kill-server'
guard_denied 'lab.sh run' || fail 'env hid tmux kill-server'
guard_call 'xargs tmux kill-server'
guard_denied 'lab.sh run' || fail 'xargs hid tmux kill-server'
# a reader is not an executor: echo/grep/rg of the words pass
guard_call 'echo "tmux kill-server"'
is_allowed || fail 'echoing the words was denied'
guard_call "rg -n 'tmux kill-server' docs"
is_allowed || fail 'searching for the words was denied'
guard_call "bash -c 'grep kill-server notes'"
is_allowed || fail 'a shell -c grep without tmux was denied'
guard_call 'docker exec lab tmux kill-server'
is_allowed || fail 'a command targeting another environment was denied'
# the harness-facing CLI (pi) uses the same policy
printf '%s' '{"command":"tmux kill-server"}' | python3 "$HOOKS" tmux-guard > "$ROOT/tg-cli-deny.out" \
  || fail 'the tmux-guard CLI failed'
contains "$ROOT/tg-cli-deny.out" '"block": true' 'the tmux-guard CLI did not block kill-server'
printf '%s' '{"command":"tmux list-panes"}' | python3 "$HOOKS" tmux-guard > "$ROOT/tg-cli-allow.out" \
  || fail 'the tmux-guard CLI failed on an allowed command'
contains "$ROOT/tg-cli-allow.out" '"block": false' 'the tmux-guard CLI blocked a read-only probe'
guard_call 'tmux kill-server' --session-kind spawned
guard_denied 'lab.sh run' || fail 'a spawned session bypassed the tmux guard'
guard_call 'tmux kill-session -t vbpub-lab'
is_allowed || fail 'a targeted tmux kill-session was denied'
guard_call 'tmux new-window -n agctl '"'"'CLAUDE_OD_ACCOUNT=volker claude-od --resume x'"'"''
is_allowed || fail 'a tmux window creation was denied'
guard_call 'tmux list-panes -t %1'
is_allowed || fail 'a read-only tmux probe was denied'
guard_call 'pgrep -af tmux'
is_allowed || fail 'a process search was denied'
guard_call "scripts/controller/lab.sh run -- bash -c 'tmux kill-server'"
is_allowed || fail 'the lab wrapper was denied'
guard_call 'env -u TMUX tmux -L probe kill-server'
is_allowed || fail 'an explicit private socket was denied'
guard_call 'tmux -L probe kill-server'
is_allowed || fail 'an explicit -L socket was denied'
contains "$PT/hooks/hook-log.jsonl" '"ev": "tmux-deny"' 'a tmux deny is logged'

# 18d. a denied call is RECORDED by the hook itself as ONE content-free blocked-call line
#      (which the digest reports), it is never auto-approved, and the command's own text
#      never reaches the record or the output (decision 2.5, AGC-52 step 5).
BLOCKED=$ROOT/state-blocked
mkdir -p "$BLOCKED"
printf '%s' '{"session_id":"sb","transcript_path":"'"$ROOT"'/pt-lo.jsonl","cwd":"'"$ROOT"'","tool_name":"Bash","tool_input":{"command":"tmux kill-server # CANARY-7f3a"}}' \
  | python3 "$HOOKS" pre-tool-use --state-dir "$BLOCKED" > "$ROOT/blocked.out" 2>&1 \
  || fail 'a denied call failed the hook'
contains "$ROOT/blocked.out" '"permissionDecision": "deny"' 'the blocked call must stay denied'
not_contains '"permissionDecision": "allow"' 'a blocked call is never auto-approved' "$ROOT/blocked.out"
not_contains 'CANARY-7f3a' 'the denied command text never reaches the hook output' "$ROOT/blocked.out"
python3 - "$BLOCKED/hooks/hook-log.jsonl" <<'PY' || fail 'a denied call did not record exactly one content-free blocked-call line'
import json, sys
records = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
blocked = [record for record in records if record.get("ev") == "blocked-call"]
assert len(blocked) == 1, blocked
record = blocked[0]
assert record.get("tool") == "Bash", record
assert set(record) <= {"ev", "tool", "reason", "t"}, record
assert "CANARY-7f3a" not in json.dumps(record), record
assert len(record.get("reason", "")) <= 160, record
PY
# the forced-yield deny records too, and its record carries no tool input either.
FORCEB=$ROOT/state-forceb
mkdir -p "$FORCEB"
python3 "$ROOT/mk.py" "$ROOT/forceb.jsonl" 300000
forceb_call() { # forceb_call <command>: one pre-tool-use in its own state dir
  python3 -c 'import json, sys; print(json.dumps({"session_id": "fb", "transcript_path": sys.argv[1], "cwd": sys.argv[2], "tool_name": "Bash", "tool_input": {"command": sys.argv[3]}}))' \
    "$ROOT/forceb.jsonl" "$ROOT" "$1" \
    | python3 "$HOOKS" pre-tool-use --state-dir "$FORCEB" > "$ROOT/forceb.out" 2>&1 \
    || fail 'a pre-tool-use call failed the hook'
}
for i in $(seq 1 16); do forceb_call "ls # CANARY-fb-$i"; done
contains "$ROOT/forceb.out" '"permissionDecision": "deny"' 'the forced-yield deny did not fire'
python3 - "$FORCEB/hooks/hook-log.jsonl" <<'PY' || fail 'the forced-yield deny recorded no content-free blocked call'
import json, sys
records = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
blocked = [record for record in records if record.get("ev") == "blocked-call"]
assert len(blocked) == 1, blocked
assert blocked[0].get("tool") == "Bash", blocked[0]
assert "CANARY-fb" not in json.dumps(blocked[0]), blocked[0]
PY

# 18a. M2/L1: the fill is never read from the pre-compaction tail, and the grace count of the
#      fill band that ended is dropped by pre-compact and by session-start.
python3 - "$ROOT/pt-compacted.jsonl" <<'PY'
import json, sys
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"type": "assistant", "uuid": "old", "timestamp": "2026-11-24T18:00:00Z",
                             "message": {"role": "assistant", "id": "mold", "model": "claude-opus-5-5",
                                         "content": [{"type": "text", "text": "pre-compaction"}],
                                         "usage": {"input_tokens": 320_000}}}) + "\n")
    handle.write(json.dumps({"type": "system", "subtype": "compact_boundary",
                             "timestamp": "2026-11-24T18:21:00Z"}) + "\n")
    # the attachments the harness re-adds right after the boundary
    for line in ("file-a", "file-b", "file-c"):
        handle.write(json.dumps({"type": "user", "message": {"role": "user", "content": line}}) + "\n")
PY
python3 - "$HOOKS" "$ROOT/pt-compacted.jsonl" <<'PY' || fail 'the fill is still read across a compact_boundary (M2)'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.last_assistant(sys.argv[2]) == (None, None), module.last_assistant(sys.argv[2])
PY
# the grace is exhausted (used 20 > 15): the ONLY thing that lets this call pass is the boundary
# stop in last_assistant, which makes the fill unknown -> fail open.
printf '{"used": 20, "at": 320000}' > "$PT/hooks/force-sC-main.json"
run "$ROOT/pt-c1.out" pre-tool-use '{"session_id":"sC","transcript_path":"'"$ROOT/pt-compacted.jsonl"'","cwd":"'"$ROOT"'","tool_name":"Bash","tool_input":{"command":"scripts/controller/resume-read.sh main"}}' --state-dir "$PT"
[[ ! -s $ROOT/pt-c1.out ]] || fail 'the first call after a compaction was denied on the pre-compaction fill (M2)'
[[ -e $PT/hooks/force-sC-main.json ]] || fail 'an unknown fill must not consume or clear the grace count'
# a force file with the grace used is dropped by pre-compact and by session-start (both, so the
# reset does not depend on which of the two hooks fires)
force_file=$PT/hooks/force-sess-1-main.json
printf '{"used": 9, "at": 300000}' > "$force_file"
run "$ROOT/pt-pc.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' --state-dir "$PT" --extract "$BIN/fake-extract"
[[ ! -e $force_file ]] || fail 'pre-compact did not drop the grace count of the ending fill band (M2)'
printf '{"used": 9, "at": 300000}' > "$force_file"
run "$ROOT/pt-ss.out" session-start "$MAIN_JSON" --state-dir "$PT" --extract "$BIN/fake-extract"
[[ ! -e $force_file ]] || fail 'session-start did not drop the grace count of the ending fill band (M2)'
# another session's force file is untouched by both
printf '{"used": 9, "at": 300000}' > "$PT/hooks/force-sess-OTHER-main.json"
run "$ROOT/pt-pc2.out" pre-compact '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' --state-dir "$PT" --extract "$BIN/fake-extract"
[[ -f $PT/hooks/force-sess-OTHER-main.json ]] || fail 'pre-compact dropped another session grace count'
# L2: the grace count is incremented under a lock, so parallel tool calls of one message cannot
# lose increments (12 concurrent increments must end at 12 exactly).
python3 - "$HOOKS" "$ROOT/state-race" <<'PY' || fail 'the grace counter lost increments under concurrency (L2)'
import importlib.util, subprocess, sys
from pathlib import Path
code = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location('ctx_hooks', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(module.bump_force_count(__import__('pathlib').Path(sys.argv[2]), 'race', 'main', 320000))
"""
state = Path(sys.argv[2])
state.mkdir(parents=True, exist_ok=True)
procs = [subprocess.Popen([sys.executable, "-c", code, sys.argv[1], str(state)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(12)]
seen = sorted(int(p.communicate()[0].decode().strip()) for p in procs)
assert seen == list(range(1, 13)), seen
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.force_count(state, 'race', 'main') == 12, module.force_count(state, 'race', 'main')
PY
# L1: a <synthetic> record and an all-zero usage record are not a context reading
python3 - "$ROOT/pt-synthetic.jsonl" <<'PY'
import json, sys
records = [
    {"type": "assistant", "uuid": "real", "timestamp": "2026-11-24T17:00:00Z",
     "message": {"role": "assistant", "id": "mreal", "model": "claude-opus-5-5",
                 "content": [{"type": "text", "text": "real"}],
                 "usage": {"input_tokens": 260_000}}},
    {"type": "assistant", "uuid": "s1", "timestamp": "2026-11-24T17:01:00Z",
     "message": {"role": "assistant", "id": "ms1", "model": "<synthetic>",
                 "stop_reason": "tool_use", "content": [{"type": "text", "text": "synthetic"}],
                 "usage": {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}},
    {"type": "assistant", "uuid": "s2", "timestamp": "2026-11-24T17:02:00Z",
     "message": {"role": "assistant", "id": "ms2", "model": "claude-opus-5-5",
                 "content": [{"type": "text", "text": "zero"}],
                 "usage": {"input_tokens": 0}}},
]
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    for record in records:
        handle.write(json.dumps(record) + "\n")
PY
python3 - "$HOOKS" "$ROOT/pt-synthetic.jsonl" <<'PY' || fail 'a synthetic or all-zero record still resets the fill (L1)'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
fill, model = module.last_assistant(sys.argv[2])
assert (fill, model) == (260_000, "claude-opus-5-5"), (fill, model)
PY
run "$ROOT/pt-syn.out" post-tool-use '{"session_id":"sS","transcript_path":"'"$ROOT/pt-synthetic.jsonl"'","cwd":"'"$ROOT"'","tool_name":"Bash"}' --state-dir "$PT"
contains "$ROOT/pt-syn.out" 'ctx 260k' 'the note reports the last real fill, not the synthetic record (L1)'
not_contains 'ctx 0k' 'a zero-usage synthetic record is never the fill' "$ROOT/pt-syn.out"

# 18b. pre-compact prunes: the newest 3 readbacks per session stay, old pressure/force/readback-state files go.
PR=$ROOT/state-prune
mkdir -p "$PR/hooks"
for n in 1 2 3 4 5; do printf x > "$PR/readback-sess-P-$n.md"; done
printf x > "$PR/readback-other-1.md"
printf x > "$PR/hooks/pressure-new.json"
printf x > "$PR/hooks/hook-log.jsonl"
for old in pressure-old force-old readback-state-old; do printf x > "$PR/hooks/$old.json"; touch -d '30 days ago' "$PR/hooks/$old.json"; done
touch -d '30 days ago' "$PR/hooks/hook-log.jsonl"
run "$ROOT/prune.out" pre-compact "$(pc_json sess-P)" --state-dir "$PR" --extract "$BIN/fake-extract"
for n in 4 5 6; do [[ -f $PR/readback-sess-P-$n.md ]] || fail "readback $n was pruned"; done
for n in 1 2 3; do [[ ! -e $PR/readback-sess-P-$n.md ]] || fail "readback $n was not pruned"; done
[[ -f $PR/readback-other-1.md ]] || fail 'another session readback was pruned'
for old in pressure-old force-old readback-state-old; do [[ ! -e $PR/hooks/$old.json ]] || fail "$old.json was not pruned"; done
[[ -f $PR/hooks/pressure-new.json && -f $PR/hooks/hook-log.jsonl && -f $PR/hooks/readback-state-sess-P.json ]] \
  || fail 'pruning removed a recent file or the hook log'
# a readback state written by the old hook (in the state root) is still honoured
mkdir -p "$ROOT/state-legacy"
printf 'old readback\n' > "$ROOT/state-legacy/readback-sess-L-3.md"
printf '{"ok": true, "n": 3, "path": "%s", "marker": "legacy-marker"}' "$ROOT/state-legacy/readback-sess-L-3.md" > "$ROOT/state-legacy/readback-state-sess-L.json"
run "$ROOT/legacy.out" session-start "$(ss_json sess-L)" --state-dir "$ROOT/state-legacy" --extract "$BIN/fake-extract"
contains "$ROOT/legacy.out" "$ROOT/state-legacy/readback-sess-L-3.md" 'a readback state in the old location is still read'
# a call that names no state directory writes to the test default, never to a checkout's live state
contains "$ROOT/state-default/hooks/hook-log.jsonl" 'unknown-mode' 'a call without --state-dir logged to the throwaway default'

# 15. the hook never writes a secret into its log or its output.
not_contains 'secret-token-fixture' 'the hook must not leak extract output into the log' \
  "$ROOT/pc1.out" "$STATE/hooks/hook-log.jsonl"

# 21. the newer extract options are probed, never assumed. The shipped
#     nyxloom-harness 0.13.0 lists none of --tail-prose-tokens, --goal-file and
#     --goal-prompt and refuses an unknown option with exit 2, so every
#     automatic build and the printed by-hand command must work there too.
#  21a. an extract whose --help lists NONE of them: the build succeeds, the real
#       call carries none of the three, and each one that was asked for is named
#       in `dropped`; a redaction pattern is still passed.
mkdir -p "$ROOT/state-old"
: > "$FAKE_EXTRACT_LOG"
: > "$FAKE_EXTRACT_HELP_LOG"
FAKE_EXTRACT_OFFERS='' CTX_READBACK_REDACT_PATTERNS='' run "$ROOT/pc-old.out" pre-compact "$(pc_json sess-old)" \
  --state-dir "$ROOT/state-old" --extract "$BIN/fake-extract" --tail-prose-tokens 7000 \
  --goal-prompt --redact-pattern old-tool-pattern-secret
contains "$ROOT/pc-old.out" "session's ORIGINAL goal" 'the old tool still yields a readback'
[[ -f $ROOT/state-old/readback-sess-old-1.md ]] || fail 'the old tool wrote no readback file'
[[ -s $FAKE_EXTRACT_HELP_LOG ]] || fail 'the old tool was never asked for its --help'
for name in --tail-prose-tokens --goal-prompt --goal-file; do
  not_contains "$name" "an option the installed tool does not offer must not be passed" "$FAKE_EXTRACT_LOG"
done
contains "$FAKE_EXTRACT_LOG" '--redact-pattern old-tool-pattern-secret' 'redaction is never dropped'
contains "$FAKE_EXTRACT_LOG" '--preset readback' 'the preset is still passed'
contains "$FAKE_EXTRACT_LOG" '--budget-tokens 30000' 'the budget is still passed'
contains "$FAKE_EXTRACT_LOG" '--no-color' 'the no-color switch is still passed'
python3 - "$ROOT/state-old/hooks/readback-state-sess-old.json" "$ROOT/state-old/hooks/hook-log.jsonl" <<'PY' || fail 'the dropped options are not recorded'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["dropped"] == ["--tail-prose-tokens", "--goal-prompt"], state
assert "--tail-prose-tokens" not in " ".join(state["command"]), state["command"]
records = [json.loads(line) for line in open(sys.argv[2], encoding="utf-8") if line.strip()]
builds = [r for r in records if r.get("ev") == "readback"]
assert builds and builds[-1]["dropped"] == ["--tail-prose-tokens", "--goal-prompt"], builds[-1]
PY
not_contains 'old-tool-pattern-secret' 'a pattern is still never stored or logged' \
  "$ROOT/state-old/hooks/readback-state-sess-old.json" "$ROOT/state-old/hooks/hook-log.jsonl" "$ROOT/pc-old.out"

#  21b. the by-hand command of that tool carries none of the three and keeps the
#       rest, including --since once a marker is stored. Each of the three is
#       really asked for in these calls, so each absence is a real assertion:
#       the by-hand command of a tool that does not list them cannot apply a goal
#       file (`--goal-file`), whatever other option the help shows.
run "$ROOT/pc-old2.out" pre-compact "$(pc_json sess-old)" --state-dir "$ROOT/state-old" \
  --extract "$BIN/fake-extract" --goal-file "$GOAL"
python3 - "$ROOT/state-old/hooks/readback-state-sess-old.json" <<'PY' || fail 'the old tool stored no marker'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["ok"] is True and state["marker"], state
PY
export FAKE_EXTRACT_OFFERS=''
FAKE_EXTRACT_RC=2 run "$ROOT/pc-old-fail.out" pre-compact "$(pc_json sess-old)" \
  --state-dir "$ROOT/state-old" --extract "$BIN/fake-extract" --tail-prose-tokens 7000 --goal-file "$GOAL"
unset FAKE_EXTRACT_RC
run "$ROOT/ss-old.out" session-start "$(ss_json sess-old)" --state-dir "$ROOT/state-old" \
  --extract "$BIN/fake-extract" --tail-prose-tokens 7000 --goal-file "$GOAL"
contains "$ROOT/ss-old.out" 'BUILD IT BY HAND' 'a failed build still prints the by-hand command'
contains "$ROOT/ss-old.out" '--preset readback' 'the by-hand command keeps the preset'
contains "$ROOT/ss-old.out" '--budget-tokens 30000' 'the by-hand command keeps the budget'
contains "$ROOT/ss-old.out" "$TRANSCRIPT" 'the by-hand command keeps the transcript'
contains "$ROOT/ss-old.out" '--since fake-marker-7' 'the by-hand command keeps the stored marker'
for name in --tail-prose-tokens --goal-prompt "--goal-file $GOAL"; do
  not_contains "$name" 'the by-hand command of the old tool carries a newer option' "$ROOT/ss-old.out"
done

#  21c. an extract that offers only some of them gets exactly those (--goal-file
#       is asked for and offered here; the tail is asked for and not offered).
export FAKE_EXTRACT_OFFERS='--goal-file --goal-prompt'
: > "$FAKE_EXTRACT_LOG"
run "$ROOT/pc-some.out" pre-compact "$(pc_json sess-some)" --state-dir "$ROOT/state-some" \
  --extract "$BIN/fake-extract" --tail-prose-tokens 7000 --goal-file "$GOAL"
contains "$FAKE_EXTRACT_LOG" "--goal-file $GOAL" 'an offered goal file is passed'
not_contains '--tail-prose-tokens' 'an unoffered tail is dropped' "$FAKE_EXTRACT_LOG"
python3 - "$ROOT/state-some/hooks/readback-state-sess-some.json" <<'PY' || fail 'the partial tool dropped list is wrong'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["dropped"] == ["--tail-prose-tokens"], state
PY

#  21d. a probe that cannot answer (non-zero exit) drops all three and still
#       builds the base command.
: > "$FAKE_EXTRACT_LOG"
FAKE_EXTRACT_HELP_RC=3 run "$ROOT/pc-probe-rc.out" pre-compact "$(pc_json sess-probe-rc)" \
  --state-dir "$ROOT/state-probe-rc" --extract "$BIN/fake-extract" --tail-prose-tokens 7000 --goal-prompt
[[ -f $ROOT/state-probe-rc/readback-sess-probe-rc-1.md ]] || fail 'a failing probe blocked the build'
[[ " $(cat "$FAKE_EXTRACT_LOG") " == *' --tail-prose-tokens '* ]] && fail 'a failing probe still passed the tail'
[[ " $(cat "$FAKE_EXTRACT_LOG") " == *' --goal-prompt '* ]] && fail 'a failing probe still passed the goal prompt'
python3 - "$ROOT/state-probe-rc/hooks/readback-state-sess-probe-rc.json" <<'PY' || fail 'a failing probe did not record what it dropped'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["dropped"] == ["--tail-prose-tokens", "--goal-prompt"], state
PY
unset FAKE_EXTRACT_OFFERS

#  21e. a hanging `--help` probe costs the build its share of the ONE timeout: at
#       --timeout 1 nothing is left for the extract, so the build reports the
#       timeout (no file, nothing newer passed) -- the whole point: the probe's
#       seconds come out of the build.
: > "$FAKE_EXTRACT_LOG"
start=$SECONDS
run "$ROOT/pc-probe-hang.out" pre-compact "$(pc_json sess-probe-hang)" \
  --state-dir "$ROOT/state-probe-hang" --extract "$BIN/fake-extract-hang-help" --timeout 1 --tail-prose-tokens 7000
(( SECONDS - start <= 8 )) || fail 'a hanging --help probe held the hook'
contains "$ROOT/pc-probe-hang.out" "session's ORIGINAL goal" 'the summariser note is printed after a hanging probe'
matches "$ROOT/pc-probe-hang.out" 'timeout after 1s' 'the probe excess is reported as the build timeout'
not_contains '--tail-prose-tokens' 'a probe that never answered must drop the newer options' "$FAKE_EXTRACT_LOG"
python3 - "$ROOT/state-probe-hang/hooks/readback-state-sess-probe-hang.json" <<'PY' || fail 'the hanging probe was not recorded as a timeout'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["ok"] is False and "timeout after 1s" in state["reason"], state
assert state["dropped"] == ["--tail-prose-tokens"], state
PY
#  the other half of that rule: the probe buys the build no second budget. A hang
#  with --timeout 15 still ends in a SUCCESSFUL build: the probe takes at most its
#  5 s, and the extract that answers at once gets the other 10.
: > "$FAKE_EXTRACT_LOG"
start=$SECONDS
run "$ROOT/pc-probe-hang15.out" pre-compact "$(pc_json sess-probe-hang15)" \
  --state-dir "$ROOT/state-probe-hang15" --extract "$BIN/fake-extract-hang-help" --timeout 15 --tail-prose-tokens 7000
(( SECONDS - start <= 27 )) || fail 'a --help hang past its share held the whole build'
contains "$ROOT/pc-probe-hang15.out" "session's ORIGINAL goal" 'a build after a hanging probe is still a readback'
not_contains 'could not be built automatically' 'a --help hang of 5 s does not fail a 15 s build' \
  "$ROOT/pc-probe-hang15.out"
[[ -f $ROOT/state-probe-hang15/readback-sess-probe-hang15-1.md ]] || fail 'a 5 s probe hang left no time for the extract'
not_contains '--tail-prose-tokens' 'a probe that timed out offered nothing, so the tail is left out' "$FAKE_EXTRACT_LOG"
contains "$FAKE_EXTRACT_LOG" '--preset readback' 'the base command is still run after a probe timeout'
python3 - "$ROOT/state-probe-hang15/hooks/readback-state-sess-probe-hang15.json" <<'PY' || fail 'the 5 s share was not what bounded the probe'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["ok"] is True and "reason" not in state, state
assert state["dropped"] == ["--tail-prose-tokens"], state
PY
#  the other half of that rule: a tool that answers --help at once and hangs on the
#  real call is still a timeout, and a slow case never starts its fake sooner than
#  the budget, so --timeout 3 is enough and the bound is 7 s above it.
start=$SECONDS
run "$ROOT/pc-slow-help.out" pre-compact "$(pc_json sess-slow-help)" \
  --state-dir "$ROOT/state-slow-help" --extract "$BIN/fake-extract-slow" --timeout 3
(( SECONDS - start <= 10 )) || fail 'a hanging extract held the hook past its timeout'
contains "$ROOT/pc-slow-help.out" 'timeout after 3s' 'a hanging real call is still a timeout'

#  21f. the modes that build nothing start no extract process at all, probe
#       included: statusline, post-tool-use, pre-tool-use and stop.
: > "$FAKE_EXTRACT_LOG"
: > "$FAKE_EXTRACT_HELP_LOG"
run "$ROOT/no-start-status.out" statusline "$(ss_json sess-N)" --extract "$BIN/fake-extract"
run "$ROOT/no-start-post.out" post-tool-use "$(pc_json sess-N)" --extract "$BIN/fake-extract"
run "$ROOT/no-start-pre.out" pre-tool-use "$(pc_json sess-N)" --extract "$BIN/fake-extract"
run "$ROOT/no-start-stop.out" stop "$(ss_json sess-N)" --extract "$BIN/fake-extract"
[[ ! -s $FAKE_EXTRACT_LOG ]] || fail 'a non-building mode ran the extract'
[[ ! -s $FAKE_EXTRACT_HELP_LOG ]] || fail 'a non-building mode probed the extract --help'

#  21g. the crash fallback text names no newer option: a newer nyxloom has the
#       tail default itself.
python3 - "$HOOKS" <<'PY' || fail 'the crash fallback still names an option the installed tool may lack'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
marker = "failed unexpectedly; build the readback by hand:"
start = text.index(marker)
fallback = text[start:text.index(")", start)]
assert "--preset readback" in fallback, fallback
for name in ("--tail-prose-tokens", "--goal-file", "--goal-prompt", "--redact-pattern"):
    assert name not in fallback, (name, fallback)
PY

#  21h. the option match is a WHOLE name: a help text that lists only a longer
#       name (`--goal-file-extra`) does not offer `--goal-file`.
: > "$FAKE_EXTRACT_LOG"
: > "$FAKE_EXTRACT_HELP_LOG"
FAKE_EXTRACT_OFFERS='--goal-file-extra --tail-prose-tokens-extra' \
  run "$ROOT/pc-longer.out" pre-compact "$(pc_json sess-longer)" --state-dir "$ROOT/state-longer" \
  --extract "$BIN/fake-extract" --tail-prose-tokens 7000 --goal-file "$GOAL"
contains "$ROOT/pc-longer.out" "session's ORIGINAL goal" 'the longer names do not stop the build'
for name in --tail-prose-tokens "--goal-file $GOAL"; do
  not_contains "$name" "a longer option name does not offer this option" "$FAKE_EXTRACT_LOG"
done
python3 - "$ROOT/state-longer/hooks/readback-state-sess-longer.json" <<'PY' || fail 'a longer help name counted as the option'
import json, sys
state = json.load(open(sys.argv[1], encoding="utf-8"))
assert state["ok"] is True, state
assert state["dropped"] == ["--tail-prose-tokens", "--goal-file"], state
PY
unset FAKE_EXTRACT_OFFERS

#  22. COST (INFORMATIONAL, never an assertion). AGC-52 decision section 5 makes the digest's
#      per-call cost a DESIGN constraint, because the hook runs on EVERY tool call, so the figure
#      is MEASURED here on this lane's own host and printed for the report. Nothing below asserts
#      a duration: a test whose verdict depends on host speed or load is a test that lies.
cost_ms() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.0f", (b - a) * 1000 }'; }
cost_probe() { # cost_probe <label> <command...>: one measured line on stderr, never a verdict
  local label=$1 start=$EPOCHREALTIME end
  shift
  "$@" > /dev/null 2>&1
  end=$EPOCHREALTIME
  printf 'COST %s: %s ms\n' "$label" "$(cost_ms "$start" "$end")" >&2
}
COSTSTATE=$ROOT/state-cost
mkdir -p "$COSTSTATE"
python3 "$ROOT/mk.py" "$ROOT/cost.jsonl" 50000
COST_JSON='{"session_id":"cost","transcript_path":"'"$ROOT"'/cost.jsonl","cwd":"'"$ROOT"'"}'
cost_hook() { printf '%s' "$COST_JSON" | python3 "$HOOKS" post-tool-use --state-dir "$COSTSTATE" "${@}" > /dev/null 2>&1; }
# the ships-every-call path: the collector result is cached, so this is a state read plus a
# string compare. The first call pays the collection; the second is the steady state.
cost_hook --estate-now 10
cost_hook --estate-now 20
cost_probe 'hook post-tool-use, collector cached (the per-call path)' cost_hook --estate-now 21
cost_probe 'hook post-tool-use, collector refresh (once per bucket)' cost_hook --estate-now 4000
# the collector itself, on this lane's synthetic estate (no git root, no gate records): a FLOOR
# for the real cost, which the backlog measures at ~1.4 s for `estate --header` over 4358 gate
# dirs. `python3 -m agctl` is the same reader the derived `agctl estate --digest` runs.
# run-suite.sh's REPO_ROOT is not exported, so this derives the same checkout from this file's
# own location instead of depending on a parent's shell variable.
WT_ROOT=$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)
COST_PY=python3
if PYTHONPATH="$WT_ROOT/agctl/src:$WT_ROOT/libraries/cli-extended/src" "$COST_PY" -m agctl estate --digest \
    > /dev/null 2>&1; then
  COST_ENV=(env PYTHONPATH="$WT_ROOT/agctl/src:$WT_ROOT/libraries/cli-extended/src" "$COST_PY" -m agctl)
  cost_probe 'collector python3 -m agctl estate --digest (synthetic estate)' \
    "${COST_ENV[@]}" estate --digest
else
  printf 'COST collector: not measured (python3 -m agctl is unavailable in this lane)\n' >&2
fi

echo 'PASS controller ctx hooks: readback build, marker, numbering, failure, timeout, subagent, 200/250/300k ladder, forced yield, prune, extract option probe, estate digest delivery, blocked-call record'
# review: `env -u TMUX` alone is NOT isolation; without -L/-S tmux falls back to
# the same default socket, which is this cockpit's server.
guard_call 'env -u TMUX tmux kill-server'
guard_denied 'kill-server' || fail 'env -u TMUX reached the default server'
guard_call 'env -u TMUX tmux -L lab1 kill-server'
is_allowed || fail 'an explicit private socket was denied'
# review: the lab exemption is anchored and segment-scoped; a reader cannot
# execute through substitution, backticks, find -exec or rg --pre; a single `&`
# is a segment boundary.
guard_call 'scripts/controller/lab.sh run -- true; tmux kill-server'
guard_denied 'kill-server' || fail 'a lab segment exempted a following kill-server'
guard_call 'tmux kill-server # lab.sh run'
guard_denied 'kill-server' || fail 'a lab comment exempted kill-server'
# shellcheck disable=SC2016 # the fixture carries a literal $(...)
guard_call 'echo $(tmux kill-server)'
guard_denied 'kill-server' || fail 'command substitution bypassed the reader rule'
# shellcheck disable=SC2016 # the fixture carries literal backticks
guard_call 'echo `tmux kill-server`'
guard_denied 'kill-server' || fail 'backticks bypassed the reader rule'
guard_call "find . -exec tmux kill-server {} \\;"
guard_denied 'kill-server' || fail 'find -exec bypassed the reader rule'
guard_call "rg --pre 'tmux kill-server' ."
guard_denied 'kill-server' || fail 'rg --pre bypassed the reader rule'
guard_call 'true & tmux kill-server'
guard_denied 'kill-server' || fail 'a single & hid the verb'
# shellcheck disable=SC2016 # the fixture carries a literal $(...)
guard_call 'scripts/controller/lab.sh run -- echo $(tmux kill-server)'
guard_denied 'kill-server' || fail 'a lab prefix hid an outer command substitution'

# ── CTL-161 carrier half: an unconfigured pane must not silently BECOME main ────────────────────
# The safety half (`7ad17ac41`) made a wrong role VISIBLE by naming the path -- and on this estate
# it fired in production three times in one session, always the same way: a pane carrying no
# `CTX_TOPIC` resolved to `main` and was told main's frozen 2026-12-12 handover was its own. The
# refusal that remains after naming it is that "absent" is still read as "main" with NO mark on
# the output, so a reader cannot tell a real main from an unconfigured pane. This pins the mark.
CTL_NOROLE=$ROOT/ctl-norole.out
run "$CTL_NOROLE" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-pc" --extract "$BIN/fake-extract" --repo-root "$GREPO"
grep -qE '(role|role_source).*default|unconfigured|no CARRIER|no (role|topic) carrier' "$CTL_NOROLE" \
  || fail 'CTL-161(c): a pane with NO role carrier is not marked as UNCONFIGURED (it reads as a real main)'
# THE POSITIVE CONTROL: a pane that DOES carry a role must not be marked unconfigured, or the mark
# would be printed for every session and mean nothing.
CTL_WITHROLE=$ROOT/ctl-withrole.out
CTX_TOPIC='agctl' PI_CTL_NAME='' run "$CTL_WITHROLE" pre-compact \
  '{"session_id":"sess-1","transcript_path":"'"$TRANSCRIPT"'","cwd":"'"$ROOT"'","trigger":"auto"}' \
  --state-dir "$ROOT/state-pc" --extract "$BIN/fake-extract" --repo-root "$GREPO"
! grep -qE 'unconfigured|no CARRIER|no (role|topic) carrier' "$CTL_WITHROLE" \
  || fail 'CTL-161(c) negative control: a pane WITH a carrier must not be called unconfigured'

# ── CTL-163 item 1: the RECORDED-TOPIC carrier, and "absent" must stop meaning `main` ──────────────
# MEASURED 2026-12-23 (CTL-163): 6 of 6 live Claude panes carry ONLY `TMUX_PANE` — no `CTX_TOPIC`, no
# `PI_CTL_NAME`, no `CTL_SESSION_DIR`. They were all hand-started, so CTL-127's "export CTX_TOPIC on
# every launch path" has no launch path to export on. The durable carrier has to be a RECORDED topic:
# something a session WRITES once and the hook READS thereafter, surviving the compactions that are
# exactly when the wrong file gets quoted. (2026-12-23 the carrier was named `role`; the 2026-12-28
# topic-only rename left ONLY `topic` -- the old role carriers are GONE and are proven ignored here.)
#
# That is CTL-161's root cause and CTL-163's item 1 removes it: an unconfigured session must resolve
# to an EXPLICIT unconfigured answer, never to another role's persistence.
#
# THE RECORD is `<state>/sessions/<session_id>/topic` — the same directory `ctl-session-dir.sh`
# already creates per session, and the same `<session>/` the ticket names. No second registry is
# invented: `sessions/index.tsv` maps TOPIC -> dir, which is the wrong direction for this question.
CTL163_STATE=$ROOT/state-ctl163
mkdir -p "$CTL163_STATE/proj"
printf '## 2026-12-23T00:00Z — proj state\n' > "$CTL163_STATE/proj/STATE.md"
printf '## RESUME HERE #1\n' > "$CTL163_STATE/proj/HANDOFF.md"

# (a) NO carrier at all -> NOT main. The witness the ticket names, asserted on the plan path because
# that is the derivation BOTH the reader and the forced-yield allow-list share (AGC-43). Both env
# carriers are cleared with `env -u` so a CTX_TOPIC the caller exports cannot decide the oracle.
NOCARRIER=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 "$HOOKS" plan-path --state-dir "$CTL163_STATE" </dev/null 2>&1)
[[ $NOCARRIER != *"/main/"* ]] || fail "CTL-163(1): a pane with NO carrier still resolves to main's plan ($NOCARRIER)"
case $NOCARRIER in
  *"no role carrier"*"UNCONFIGURED"*|*"no role carrier"*|*"no topic carrier"*"UNCONFIGURED"*|*"no topic carrier"*) : ;;
  *) fail "CTL-163(1): a carrier-less pane must say NO TOPIC CARRIER was found, got: $NOCARRIER" ;;
esac

# (b) A RECORDED topic IS a carrier, and it must WIN over "absent" with BOTH env carriers unset. This
# is CTL-161's acceptance witness, and it is what a hand-started pane relies on.
mkdir -p "$CTL163_STATE/sessions/sess-rec"
printf 'proj\n' > "$CTL163_STATE/sessions/sess-rec/topic"
RECORDED=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 - "$HOOKS" "$CTL163_STATE" <<'PY'
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
# The PRODUCTION contract: the hook JSON carries the session id, and the state dir is where the
# record lives. Both are passed, because a record read from anywhere else would not be the one a
# real pane relies on.
role, source = module.resolve_plan_role({"session_id": "sess-rec"}, Path(sys.argv[2]))
print(role, source, sep="|")
PY
)
[[ $RECORDED == 'proj|'* ]] || fail "CTL-163(1): a session with a RECORDED topic did not resolve to it (got: $RECORDED)"
[[ $RECORDED == *'|recorded'* || $RECORDED == *'|session-record'* ]] \
  || fail "CTL-163(1): the source must name the RECORD, not a guess (got: $RECORDED)"

# (c) THE ENV CARRIER STILL WINS over the record: an explicit CTX_TOPIC is a launcher that DECIDED,
# and a stale record must not override it.
ENVWINS=$(env -u PI_CTL_NAME CTX_TOPIC='other' python3 - "$HOOKS" "$CTL163_STATE" <<'PY'
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
print(module.resolve_plan_role({"session_id": "sess-rec"}, Path(sys.argv[2]))[0])
PY
)
[[ $ENVWINS == 'other' ]] || fail "CTL-163(1): CTX_TOPIC must WIN over a recorded topic (got: $ENVWINS)"

# (c2) TOPIC-ONLY RENAME (2026-12-28): the REMOVED legacy carriers have NO effect at all. A
# `<session>/role` marker is IGNORED (no topic resolved), and a `CTX_ROLE` env carrier is IGNORED
# (the record decides). Without these two arms the rename could be silently reverted.
mkdir -p "$CTL163_STATE/sessions/sess-legacy"
printf 'proj\n' > "$CTL163_STATE/sessions/sess-legacy/role"
LEGACYREC=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 - "$HOOKS" "$CTL163_STATE" <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
print(module.resolve_plan_role({"session_id": "sess-legacy"}, Path(sys.argv[2]))[0])
PY
)
[[ -z $LEGACYREC ]] || fail "topic-only: a legacy <session>/role marker still resolved ($LEGACYREC)"
LEGACYENV=$(env -u CTX_TOPIC -u PI_CTL_NAME CTX_ROLE='other' python3 - "$HOOKS" "$CTL163_STATE" <<'PY'
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
print(module.resolve_plan_role({"session_id": "sess-rec"}, Path(sys.argv[2]))[0])
PY
)
[[ $LEGACYENV == 'proj' ]] || fail "topic-only: a legacy CTX_ROLE env carrier still won over the recorded topic (got: $LEGACYENV)"

# (d) A MALFORMED record is refused, not repaired: it cannot name a plan outside the state tree.
mkdir -p "$CTL163_STATE/sessions/sess-bad"
printf '../escape\n' > "$CTL163_STATE/sessions/sess-bad/topic"
BADREC=$(env -u CTX_TOPIC -u PI_CTL_NAME python3 - "$HOOKS" "$CTL163_STATE" <<'PY'
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("ctx_hooks", sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
print(module.resolve_plan_role({"session_id": "sess-bad"}, Path(sys.argv[2]))[0])
PY
)
[[ $BADREC != *escape* ]] || fail "CTL-163(1): a malformed recorded topic named a path ($BADREC)"
