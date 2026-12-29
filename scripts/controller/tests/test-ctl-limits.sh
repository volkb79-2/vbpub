#!/usr/bin/env bash
set -uo pipefail
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
unset CODEX_ROUTE CODEX_HOME CODEX_HOME_OVERRIDE CODEX_HOME_LUNA CODEX_HOME_REVIEW
unset CODEX_HOME_DEEPSEEK_VOLKER CODEX_HOME_DEEPSEEK_GITHUB2 CODEX_MODEL CODEX_EFFORT
unset CODEX_SQLITE_HOME CONTROLLER_OD_STATE CTL_LIMITS_SCRIPT CTL_LIMITS_IGNORE_RUN CODEX_IMPL_SCRIPT

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LIMITS=${CTL_LIMITS_SCRIPT_UNDER_TEST:-$SCRIPT_DIR/../ctl-limits.sh}
IMPL=${CODEX_IMPL_SCRIPT_UNDER_TEST:-$SCRIPT_DIR/../codex-impl.sh}
REVIEW=${CODEX_REVIEW_SCRIPT:-$SCRIPT_DIR/../codex-review.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-limits-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
contains() {
  if ! grep -qF -- "$2" "$1"; then
    printf '%s\n' "--- actual contents of $1 ---" >&2
    sed -n '1,80p' -- "$1" >&2
    fail "$3 (missing: $2)"
  fi
}
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }
wait_for_file() {
  local path=$1 attempts=${2:-200} attempt=0
  while (( attempt < attempts )); do
    [[ -e $path ]] && return 0
    sleep 0.05
    attempt=$((attempt + 1))
  done
  return 1
}
wait_for_line() {
  local path=$1 text=$2 attempts=${3:-200} attempt=0
  while (( attempt < attempts )); do
    grep -qF -- "$text" "$path" 2>/dev/null && return 0
    sleep 0.05
    attempt=$((attempt + 1))
  done
  return 1
}
wait_for_process_exit() {
  local pid=$1 attempts=${2:-200} attempt=0
  while (( attempt < attempts )); do
    kill -0 "$pid" 2>/dev/null || return 0
    sleep 0.05
    attempt=$((attempt + 1))
  done
  return 1
}

HOME_ROOT=$ROOT/home
LUNA_HOME=$HOME_ROOT/.codex-github2
REVIEW_HOME=$HOME_ROOT/.codex
SHARED_SESSIONS=$REVIEW_HOME/sessions
RUNS=$ROOT/runs
CONTROLLER_ROOT=$ROOT/controller
REPO=$ROOT/repo
OD_STATE=$ROOT/opendesign-accounts.json
DEEPSEEK_VOLKER_HOME=$ROOT/deepseek-volker
DEEPSEEK_GITHUB2_HOME=$ROOT/deepseek-github2
BIN=$ROOT/bin
mkdir -p "$HOME_ROOT" "$LUNA_HOME" "$SHARED_SESSIONS" "$RUNS" "$CONTROLLER_ROOT" "$REPO" "$BIN" \
  "$DEEPSEEK_VOLKER_HOME" "$DEEPSEEK_GITHUB2_HOME" "$ROOT/limit-controller" \
  "$ROOT/past-controller" "$ROOT/unknown-controller" "$ROOT/default-controller" \
  "$ROOT/reader-controller"
ln -s ../.codex/sessions "$LUNA_HOME/sessions"
ln -s "$SHARED_SESSIONS" "$DEEPSEEK_VOLKER_HOME/sessions"
printf 'never read\n' > "$HOME_ROOT/.codex/auth.json"
printf 'never read\n' > "$HOME_ROOT/.codex-github2/auth.json"
chmod 000 "$HOME_ROOT/.codex/auth.json" "$HOME_ROOT/.codex-github2/auth.json"

cat > "$BIN/codex" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
# The wrapper proves the installed CLI knows the project-document key with one probe
# (an invalid value the usize key must reject BY NAME); answer it as codex 0.174.0
# does, before logging or counting this call: a probe is not a run.
if [[ $* == *project_doc_max_bytes=__controller-probe-not-a-number__* ]]; then
  printf 'Error loading config.toml: invalid type: string "__controller-probe-not-a-number__", expected usize\nin `project_doc_max_bytes`\n' >&2
  exit 1
fi
last=''
argv="$*"
while (( $# > 0 )); do
  case $1 in
    -o)
      last=$2
      shift 2
      ;;
    *)
      shift
      ;;
  esac
done
printf 'HOME=%s SQLITE=%s ARGS=%s\n' "${CODEX_HOME:-}" "${CODEX_SQLITE_HOME:-}" "$argv" >> "$FAKE_CODEX_LOG"
cat > "$FAKE_CODEX_PROMPT_LOG"
if [[ -n ${FAKE_CODEX_ERROR:-} ]]; then
  printf '%s\n' "$FAKE_CODEX_ERROR" >&2
  exit "${FAKE_CODEX_RC:-1}"
fi
printf '{"type":"thread.started","thread_id":"%s"}\n' "${FAKE_CODEX_THREAD_ID:-probe-thread}"
printf '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n'
printf '{"type":"turn.completed"}\n'
[[ -z $last ]] || printf 'ok\n' > "$last"
SH
chmod +x "$BIN/codex"
export FAKE_CODEX_LOG=$ROOT/codex.log FAKE_CODEX_PROMPT_LOG=$ROOT/codex.prompt
: > "$FAKE_CODEX_LOG"

python3 - "$RUNS" "$SHARED_SESSIONS" "$OD_STATE" <<'PY'
from pathlib import Path
import json
import os
import sys
import time

runs = Path(sys.argv[1])
sessions = Path(sys.argv[2])
now = int(time.time())


def rate(primary, weekly, primary_reset, weekly_reset, plan="plus", balance="4.25"):
    return {
        "total_token_usage": {},
        "rate_limits": {
            "primary": {
                "used_percent": primary,
                "window_minutes": 300,
                "resets_at": primary_reset,
            },
            "secondary": {
                "used_percent": weekly,
                "window_minutes": 10080,
                "resets_at": weekly_reset,
            },
            "credits": {
                "has_credits": float(balance) > 0,
                "unlimited": False,
                "balance": balance,
            },
            "plan_type": plan,
        },
    }


def run(name, route, thread, mtime, done=True):
    (runs / f"{name}.route").write_text(route + "\n", encoding="utf-8")
    (runs / f"{name}.thread").write_text(thread + "\n", encoding="utf-8")
    if done:
        (runs / f"{name}.done").write_text("EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n", encoding="utf-8")
    os.utime(runs / f"{name}.route", (mtime, mtime))
    if done:
        os.utime(runs / f"{name}.done", (mtime, mtime))


def rollout(thread, payloads, mtime):
    path = sessions / "2026" / "11" / "18" / f"rollout-2026-11-18T12-00-00-{thread}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        stream.write("{malformed\n")
        for payload in payloads:
            stream.write(json.dumps({"type": "event_msg", "payload": payload}) + "\n")
    os.utime(path, (mtime, mtime))


old = now - 7200
new = now - 60
run("luna-old-low", "luna", "luna-thread", old)
run("luna-new-high", "luna", "luna-thread", new)
run("review-run", "sol", "review-thread", new)
run("volker-run", "deepseek-volker", "volker-thread", new)
rollout(
    "luna-thread",
    [
        rate(10, 20, now + 1800, now + 86400),
        rate(91, 92, now + 1800, now + 86400),
    ],
    new,
)
rollout(
    "review-thread",
    [
        rate(
            15,
            30,
            now + 1200,
            now - 10,
            plan="pro",
            balance="1.5",
        )
    ],
    new,
)
rollout("volker-thread", [rate(5, 10, now + 600, now + 7000)], new)
# This rollout is in a Codex sessions tree but has no matching run/thread
# evidence. It must never be attributed to a route by directory discovery.
rollout(
    "unattributed-account",
    [rate(99, 100, now + 3600, now + 90000)],
    now + 10,
)

state = {
    "volker": {
        "last_used_epoch": now - 30,
        "blocked_until_epoch": now + 900,
    },
    "github2": {
        "last_used_epoch": 0,
        "blocked_until_epoch": 0,
    },
    "threads": {"volker-thread": "volker"},
}
Path(sys.argv[3]).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
PY

report() {
  PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_REPO="$REPO" \
    CONTROLLER_RUNS_DIR="$RUNS" CONTROLLER_OD_STATE="$OD_STATE" \
    CODEX_HOME_LUNA="$LUNA_HOME" CODEX_HOME_REVIEW="$REVIEW_HOME" \
    CODEX_HOME_DEEPSEEK_VOLKER="$DEEPSEEK_VOLKER_HOME" \
    CODEX_HOME_DEEPSEEK_GITHUB2="$DEEPSEEK_GITHUB2_HOME" \
    "$LIMITS" "$@"
}

report --json > "$ROOT/report.json" 2> "$ROOT/report.err" \
  || fail 'read-only limit report did not exit 0'
[[ ! -s $ROOT/report.err ]] || fail "read-only report wrote stderr: $(cat "$ROOT/report.err")"
python3 - "$ROOT/report.json" "$LUNA_HOME" "$REVIEW_HOME" "$DEEPSEEK_VOLKER_HOME" \
  "$DEEPSEEK_GITHUB2_HOME" "$OD_STATE" <<'PY' || fail 'JSON limit report lost route attribution or newest-record precedence'
import json
import sys
from pathlib import Path

document = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
rows = {row["route"]: row for row in document["routes"]}
assert set(rows) == {"luna", "sol", "deepseek-volker", "deepseek-github2"}

luna = rows["luna"]
assert luna["codex_home"] == sys.argv[2]
assert luna["run"] == "luna-new-high"
assert luna["thread"] == "luna-thread"
assert luna["five_hour"]["used_percent"] == 91.0
assert luna["weekly"]["used_percent"] == 92.0
assert luna["weekly"]["resets_at"] is not None
assert luna["weekly"]["renewed"] is False
assert luna["credits"]["balance"] == "4.25"
assert luna["plan"] == "plus"
assert "unattributed-account" not in (luna["rollout"] or "")

sol = rows["sol"]
assert sol["label"] == "sol/review"
assert sol["codex_home"] == sys.argv[3]
assert sol["run"] == "review-run"
assert sol["five_hour"]["used_percent"] == 15.0
assert sol["weekly"]["used_percent"] == 30.0
assert sol["weekly"]["renewed"] is True
assert sol["weekly"]["resets_at"] is None
assert sol["weekly"]["window"] == "window renewed: usage since then unknown"
assert sol["plan"] == "pro"

volker = rows["deepseek-volker"]
assert volker["run"] == "volker-run"
assert volker["five_hour"]["used_percent"] == 5.0
assert volker["weekly"]["used_percent"] == 10.0
assert volker["blocked"] is True
assert volker["blocked_until"].endswith("Z")

github2 = rows["deepseek-github2"]
assert github2["codex_home"] == sys.argv[5]
assert github2["run"] == "unknown (no run recorded for this route)"
assert github2["five_hour"]["used_percent"] is None
assert github2["blocked_until"] is None
PY

report --max-age-hours 0 --json > "$ROOT/stale.json" || fail 'stale report failed'
python3 - "$ROOT/stale.json" <<'PY' || fail '--max-age-hours did not mark an old completed row stale'
import json, sys
rows = {row["route"]: row for row in json.load(open(sys.argv[1], encoding="utf-8"))["routes"]}
assert rows["luna"]["stale"] is True
PY

report --route luna > "$ROOT/luna.txt" || fail 'single-route report failed'
contains "$ROOT/luna.txt" '5h: 91.0% used; reset ' 'plain report prints 5h usage and UTC reset'
contains "$ROOT/luna.txt" 'weekly: 92.0% used; reset ' 'plain report prints weekly usage'
report --route deepseek-github2 > "$ROOT/github2.txt" || fail 'unknown route report failed'
contains "$ROOT/github2.txt" 'unknown (no run recorded for this route)' \
  'unknown route reports no-run evidence instead of guessing'

# Thread matching is an exact filename segment. A rollout for xabc must not
# answer a run recorded for abc. A same-name FIFO is ignored without blocking.
COLLISION_RUNS=$ROOT/collision-runs
COLLISION_HOME=$ROOT/collision-home
mkdir -p "$COLLISION_RUNS" "$COLLISION_HOME/sessions/trap"
printf '{"fixture":"auth"}\n' > "$COLLISION_HOME/auth.json"

printf 'luna\n' > "$COLLISION_RUNS/collision-run.route"
printf 'abc\n' > "$COLLISION_RUNS/collision-run.thread"
printf 'EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n' > "$COLLISION_RUNS/collision-run.done"
python3 - "$COLLISION_HOME/sessions" "$(date +%s)" <<'PY'
from pathlib import Path
import json, sys
sessions = Path(sys.argv[1]); now = int(sys.argv[2])
def payload(five, weekly):
    return {"payload": {"rate_limits": {
        "primary": {"used_percent": five, "window_minutes": 300, "resets_at": now + 300},
        "secondary": {"used_percent": weekly, "window_minutes": 10080, "resets_at": now + 8000},
    }}}
(sessions / "rollout-2026-11-18T12-00-00-abc.jsonl").write_text(
    json.dumps(payload(11, 12)) + "\n", encoding="utf-8")
(sessions / "rollout-2026-11-18T12-00-01-xabc.jsonl").write_text(
    "{malformed\n" + json.dumps(payload(99, 100)) + "\n", encoding="utf-8")
PY
mkfifo "$COLLISION_HOME/sessions/trap/rollout-2026-11-18T12-00-02-abc.jsonl"
if timeout 5 env PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/collision-controller" \
  CONTROLLER_REPO="$REPO" CONTROLLER_RUNS_DIR="$COLLISION_RUNS" CODEX_HOME_LUNA="$COLLISION_HOME" \
  "$LIMITS" --json --route luna > "$ROOT/collision.json" 2> "$ROOT/collision.err"; then
  :
else
  fail 'limit reader hung on a FIFO or exceeded its wall budget'
fi
python3 - "$ROOT/collision.json" <<'PY' || fail 'thread prefix collision cross-attributed a rollout'
import json, sys
row = json.load(open(sys.argv[1], encoding="utf-8"))["routes"][0]
assert row["thread"] == "abc"
assert row["five_hour"]["used_percent"] == 11.0
assert row["weekly"]["used_percent"] == 12.0
PY

# Unreadable auth files are inert: the reader opens only the run's rollout.
[[ $(stat -c '%a' "$HOME_ROOT/.codex/auth.json") == 0 ]] || fail 'auth fixture is not unreadable'
[[ $(stat -c '%a' "$HOME_ROOT/.codex-github2/auth.json") == 0 ]] || fail 'Luna auth fixture is not unreadable'

# A 99% recorded weekly window is informational: the launch still proceeds.
LIMIT_RUNS=$ROOT/limit-runs
LIMIT_HOME=$ROOT/limit-home
mkdir -p "$LIMIT_RUNS" "$LIMIT_HOME/sessions"
# An account home MUST carry auth.json, because `h-codex-job.sh` REFUSES a subscription route whose
# home is missing or authless at the point of resolution (a launch into such a home used to fail far
# downstream as codex's opaque "not supported when using Codex with a ChatGPT account"). This fixture
# models a REAL account home, so it must have the credential the guard looks for. The CONTENT is never
# read by the fake codex: this arm is about the LIMIT reading, not authentication.
printf '{"fixture":"auth"}\n' > "$LIMIT_HOME/auth.json"
python3 - "$LIMIT_RUNS" "$LIMIT_HOME" "$(date +%s)" <<'PY'
from pathlib import Path
import json, sys
runs = Path(sys.argv[1]); home = Path(sys.argv[2]); now = int(sys.argv[3])
(runs / "luna-limit.route").write_text("luna\n", encoding="utf-8")
(runs / "luna-limit.thread").write_text("luna-limit-thread\n", encoding="utf-8")
(runs / "luna-limit.done").write_text("EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n", encoding="utf-8")
payload = {"payload": {"rate_limits": {
    "primary": {"used_percent": 50, "window_minutes": 300, "resets_at": now + 3600},
    "secondary": {"used_percent": 99, "window_minutes": 10080, "resets_at": now + 86400},
    "credits": {"balance": "1"}, "plan_type": "plus",
}}}
(home / "sessions" / "rollout-luna-limit-thread.jsonl").write_text(json.dumps(payload) + "\n", encoding="utf-8")
PY
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/limit-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$LIMIT_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$LIMIT_HOME" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" FAKE_CODEX_THREAD_ID=limit-luna-run \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" limit-luna > "$ROOT/limit.out" 2> "$ROOT/limit.err" \
  || fail 'Luna launch at 99% weekly usage did not proceed'
[[ ! -s $ROOT/limit.out ]] || fail 'Luna limit information leaked to stdout'
wait_for_line "$ROOT/limit.err" 'route luna: weekly 99.0% used (reset ' 140 \
  || fail 'Luna did not print one weekly information line at 99%'
not_contains "$ROOT/limit.err" 'refusing launch' 'Luna still refused the high-usage launch'
not_contains "$ROOT/limit.err" 'WARNING:' 'Luna emitted throttle-style warning text'
[[ $(grep -c '^route luna: weekly ' "$ROOT/limit.err" || true) -eq 1 ]] \
  || fail 'Luna printed more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run at 99% weekly usage'

# Sol review pins its own route despite ambient implementation routing.
SOL_LIMIT_RUNS=$ROOT/sol-limit-runs
mkdir -p "$SOL_LIMIT_RUNS"
cp "$LIMIT_HOME/sessions/rollout-luna-limit-thread.jsonl" "$LIMIT_HOME/sessions/rollout-sol-limit-thread.jsonl"
printf 'sol\n' > "$SOL_LIMIT_RUNS/sol-limit.route"
printf 'sol-limit-thread\n' > "$SOL_LIMIT_RUNS/sol-limit.thread"
printf 'EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n' > "$SOL_LIMIT_RUNS/sol-limit.done"
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/limit-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$SOL_LIMIT_RUNS" CODEX_HOME_REVIEW="$LIMIT_HOME" CODEX_SQLITE_HOME="$ROOT/sqlite" \
  CODEX_ROUTE=luna CODEX_REVIEW_MODEL=gpt-6-custom FAKE_CODEX_THREAD_ID=limit-sol-run \
  "$REVIEW" "$ROOT" "$SCRIPT_DIR/../rules.md" limit-sol > "$ROOT/limit-sol.out" 2> "$ROOT/limit-sol.err" \
  || fail 'Sol review at 99% weekly usage did not proceed'
[[ ! -s $ROOT/limit-sol.out ]] || fail 'Sol limit information leaked to stdout'
wait_for_line "$ROOT/limit-sol.err" 'route sol: weekly 99.0% used (reset ' 140 \
  || fail 'Sol review did not print its route in the information line'
contains "$ROOT/limit-sol.err" 'cannot be adjudicated' \
  'a non-checkout launch reports that it could not be adjudicated instead of passing silently'
contains "$SOL_LIMIT_RUNS/limit-sol.done" 'ADJUDICATION-SKIPPED' \
  'the unadjudicated run carries the skip verdict in its marker'
contains "$SOL_LIMIT_RUNS/limit-sol.route" 'sol' \
  'Sol review records sol despite an ambient CODEX_ROUTE=luna'
[[ $(grep -c '^route sol: weekly ' "$ROOT/limit-sol.err" || true) -eq 1 ]] \
  || fail 'Sol review printed more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run for the Sol review at 99% usage'

# A past reset also produces one informational line, even below 90%.
PAST_RUNS=$ROOT/past-runs
PAST_HOME=$ROOT/past-home
mkdir -p "$PAST_RUNS" "$PAST_HOME/sessions"
printf '{"fixture":"auth"}\n' > "$PAST_HOME/auth.json"

python3 - "$PAST_RUNS" "$PAST_HOME" "$(date +%s)" <<'PY'
from pathlib import Path
import json, sys
runs = Path(sys.argv[1]); home = Path(sys.argv[2]); now = int(sys.argv[3])
(runs / "luna-past.route").write_text("luna\n", encoding="utf-8")
(runs / "luna-past.thread").write_text("luna-past-thread\n", encoding="utf-8")
(runs / "luna-past.done").write_text("EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n", encoding="utf-8")
payload = {"payload": {"rate_limits": {
    "primary": {"used_percent": 20, "window_minutes": 300, "resets_at": now + 3600},
    "secondary": {"used_percent": 20, "window_minutes": 10080, "resets_at": now - 60},
    "credits": {"balance": "1"}, "plan_type": "plus",
}}}
(home / "sessions" / "rollout-luna-past-thread.jsonl").write_text(json.dumps(payload) + "\n", encoding="utf-8")
PY
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/past-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$PAST_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$PAST_HOME" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" FAKE_CODEX_THREAD_ID=past-luna-run \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" past-luna > "$ROOT/past.out" 2> "$ROOT/past.err" \
  || fail 'Luna launch with a past weekly reset did not proceed'
[[ ! -s $ROOT/past.out ]] || fail 'a renewed window leaked limit information to stdout'
wait_for_line "$ROOT/past.err" \
  'route luna: weekly 20.0% used (window renewed: usage since then unknown)' 140 \
  || fail 'a renewed window did not use the reader normalized fact'
[[ $(grep -c '^route luna: weekly ' "$ROOT/past.err" || true) -eq 1 ]] \
  || fail 'a past reset produced more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run after a past weekly reset'

# No recorded route is silent, not a guess, note, or refusal.
UNKNOWN_RUNS=$ROOT/unknown-runs
mkdir -p "$UNKNOWN_RUNS"
mkdir -p "$ROOT/unknown-home"
printf '{"fixture":"auth"}\n' > "$ROOT/unknown-home/auth.json"
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/unknown-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$UNKNOWN_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$ROOT/unknown-home" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" FAKE_CODEX_THREAD_ID=unknown-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" unknown-luna > "$ROOT/unknown.out" 2> "$ROOT/unknown.err" \
  || fail 'an unknown limit should continue'
[[ ! -s $ROOT/unknown.out ]] || fail 'an unknown limit wrote to stdout'
not_contains "$ROOT/unknown.err" 'route luna: weekly' 'unknown limits invented an information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run after an unknown limit'

# Every reader failure is advisory: missing, crashing/garbage, malformed, and
# hanging readers neither change the launch status nor leak errors to stdout.
cat > "$BIN/limits-crash" <<'SH'
#!/usr/bin/env bash
printf 'garbage on stdout\n'
printf 'reader crashed\n' >&2
exit 9
SH
cat > "$BIN/limits-malformed" <<'SH'
#!/usr/bin/env bash
printf '{not json\n'
SH
cat > "$BIN/limits-hang" <<'SH'
#!/usr/bin/env bash
exec sleep 30
SH
chmod +x "$BIN/limits-crash" "$BIN/limits-malformed" "$BIN/limits-hang"
READER_RUNS=$ROOT/reader-runs
mkdir -p "$READER_RUNS"
for reader_case in missing crash malformed hang; do
  case $reader_case in
    missing) reader=$ROOT/no-such-limits-reader ;;
    crash) reader=$BIN/limits-crash ;;
    malformed) reader=$BIN/limits-malformed ;;
    hang) reader=$BIN/limits-hang ;;
  esac
  if timeout 8 env PATH="$BIN:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_HOME="$ROOT/reader-controller" CONTROLLER_REPO="$REPO" \
    CONTROLLER_RUNS_DIR="$READER_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$LIMIT_HOME" \
    CODEX_SQLITE_HOME="$ROOT/sqlite" CTL_LIMITS_SCRIPT="$reader" \
    FAKE_CODEX_THREAD_ID="reader-$reader_case-thread" \
    "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" "reader-$reader_case" \
    > "$ROOT/reader-$reader_case.out" 2> "$ROOT/reader-$reader_case.err"; then
    :
  else
    fail "$reader_case limits reader prevented or delayed the launch"
  fi
  [[ ! -s $ROOT/reader-$reader_case.out ]] || fail "$reader_case reader leaked to stdout"
  if [[ -s $ROOT/reader-$reader_case.err ]]; then
    # The wrapper's own informational lines (the `codex-impl:` prefix) are expected; a
    # reader error is not. Nothing else may reach the launcher's stderr.
    grep -v '^codex-impl: ' -- "$ROOT/reader-$reader_case.err" > "$ROOT/reader-$reader_case.err.other" || :
    if [[ -s $ROOT/reader-$reader_case.err.other ]]; then
      printf '%s\n' "--- $reader_case launcher stderr (reader-owned lines) ---" >&2
      sed -n '1,20p' -- "$ROOT/reader-$reader_case.err.other" >&2
      fail "$reader_case reader error was not discarded"
    fi
  fi
  contains "$READER_RUNS/reader-$reader_case.done" 'EXIT=0' \
    "$reader_case reader did not leave the normal launch outcome"
done

# Informational reporting has no pre-launch rendezvous. This reader starts and
# blocks until a synchronization file is created by the test, while Codex must
# already have started. The outer timeout is only a deadlock guard.
SYNC_RUNS=$ROOT/sync-runs
mkdir -p "$SYNC_RUNS"
cat > "$BIN/limits-sync" <<'SH'
#!/usr/bin/env bash
trap '' TERM
printf 'started\n' > "$LIMIT_SYNC_STARTED"
while [[ ! -e $LIMIT_SYNC_RELEASE ]]; do sleep 0.05; done
printf '%s\n' '{"routes":[{"route":"luna","weekly":{"used_percent":99,"resets_at":"2099-11-19T10:00:00Z","renewed":false}}]}'
SH
chmod +x "$BIN/limits-sync"
SYNC_STARTED=$ROOT/limits-sync.started
SYNC_RELEASE=$ROOT/limits-sync.release
before=$(wc -l < "$FAKE_CODEX_LOG")
timeout 12 env PATH="$BIN:$PATH" HOME="$HOME_ROOT" \
  CONTROLLER_HOME="$ROOT/reader-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$SYNC_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$LIMIT_HOME" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" CTL_LIMITS_SCRIPT="$BIN/limits-sync" \
  LIMIT_SYNC_STARTED="$SYNC_STARTED" LIMIT_SYNC_RELEASE="$SYNC_RELEASE" \
  FAKE_CODEX_THREAD_ID=sync-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" sync-reader \
  > "$ROOT/sync-reader.out" 2> "$ROOT/sync-reader.err" &
sync_guard=$!
sync_ready=0
for _ in {1..200}; do
  if [[ -e $SYNC_STARTED && ! -e $SYNC_RELEASE ]] \
    && [[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]]; then
    sync_ready=1
    break
  fi
  sleep 0.05
done
if (( sync_ready != 1 )); then
  touch "$SYNC_RELEASE"
  wait "$sync_guard" 2>/dev/null || :
  fail 'Codex did not start while the detached limits reader was blocked'
fi
if wait "$sync_guard"; then
  :
else
  sync_rc=$?
  touch "$SYNC_RELEASE"
  fail "wrapper did not return while the limits reader was blocked (exit $sync_rc)"
fi
[[ ! -e $SYNC_RELEASE ]] || fail 'test released the reader before checking the launch'
contains "$SYNC_RUNS/sync-reader.done" 'EXIT=0' \
  'the wrapper did not leave its normal outcome before releasing the reader'
touch "$SYNC_RELEASE"

# timeout -k 1 5 must SIGKILL a reader that handles but ignores SIGTERM. The
# wrapper itself returns normally and does not inherit that job's status.
IGNORE_RUNS=$ROOT/ignore-term-runs
mkdir -p "$IGNORE_RUNS"
cat > "$BIN/limits-ignore-term" <<'SH'
#!/usr/bin/env bash
trap 'printf "TERM\n" > "$LIMIT_TERM_MARKER"' TERM
printf '%s\n' "$$" > "$LIMIT_TERM_PID"
while :; do sleep 1; done
SH
chmod +x "$BIN/limits-ignore-term"
IGNORE_PID=$ROOT/limits-ignore-term.pid
IGNORE_MARKER=$ROOT/limits-ignore-term.marker
if timeout 15 env PATH="$BIN:$PATH" HOME="$HOME_ROOT" \
  CONTROLLER_HOME="$ROOT/reader-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$IGNORE_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$LIMIT_HOME" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" CTL_LIMITS_SCRIPT="$BIN/limits-ignore-term" \
  LIMIT_TERM_PID="$IGNORE_PID" LIMIT_TERM_MARKER="$IGNORE_MARKER" \
  FAKE_CODEX_THREAD_ID=ignore-term-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" ignore-term-reader \
  > "$ROOT/ignore-term.out" 2> "$ROOT/ignore-term.err"; then
  :
else
  fail 'a SIGTERM-ignoring limits reader changed the wrapper exit status'
fi
contains "$IGNORE_RUNS/ignore-term-reader.done" 'EXIT=0' \
  'the wrapper did not retain its normal outcome with a hostile reader'
wait_for_file "$IGNORE_PID" 200 || fail 'the SIGTERM-ignoring reader never started'
ignore_pid=$(head -n 1 "$IGNORE_PID")
wait_for_process_exit "$ignore_pid" 200 \
  || fail 'the SIGTERM-ignoring reader was not killed after the SIGKILL fallback'
contains "$IGNORE_MARKER" 'TERM' \
  'the reader did not prove it handled SIGTERM before the SIGKILL fallback'

# A reader-owned detached child holds the reader's stdout. Capturing the
# wrapper's stdout through a pipe must reach EOF when the wrapper exits, while
# the controlled child is still alive waiting for its release. The outer
# timeout is only a deadlock guard; the assertion is causal, not elapsed-time.
CHILD_HOLD_RUNS=$ROOT/child-hold-runs
mkdir -p "$CHILD_HOLD_RUNS"
cat > "$BIN/limits-hold-stdout" <<'SH'
#!/usr/bin/env bash
setsid bash -c '
printf "%s\n" "$BASHPID" > "$LIMIT_CHILD_PID"
while [[ ! -e $LIMIT_CHILD_RELEASE ]]; do sleep 0.05; done
printf "detached child had inherited stdout\n"
' &
exit 0
SH
chmod +x "$BIN/limits-hold-stdout"
CHILD_PID=$ROOT/limits-child.pid
CHILD_RELEASE=$ROOT/limits-child.release
before=$(wc -l < "$FAKE_CODEX_LOG")
if timeout 15 env PATH="$BIN:$PATH" HOME="$HOME_ROOT" \
  CONTROLLER_HOME="$ROOT/reader-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$CHILD_HOLD_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$LIMIT_HOME" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" CTL_LIMITS_SCRIPT="$BIN/limits-hold-stdout" \
  LIMIT_CHILD_PID="$CHILD_PID" LIMIT_CHILD_RELEASE="$CHILD_RELEASE" \
  FAKE_CODEX_THREAD_ID=child-hold-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" child-hold-reader \
  2> "$ROOT/child-hold.err" | cat > "$ROOT/child-hold.out"; then
  :
else
  fail 'the wrapper stdout pipe waited for a detached reader descendant'
fi
contains "$CHILD_HOLD_RUNS/child-hold-reader.done" 'EXIT=0' \
  'the wrapper did not complete before the caller stdout pipe closed'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run in the child-hold case'
wait_for_file "$CHILD_PID" 200 || fail 'the stdout-holding reader child never started'
child_pid=$(head -n 1 "$CHILD_PID")
[[ ! -e $CHILD_RELEASE ]] || fail 'the child was released before the caller pipe returned'
kill -0 "$child_pid" 2>/dev/null \
  || fail 'the detached reader child was gone before the caller pipe returned'
printf 'release\n' > "$CHILD_RELEASE"
wait_for_process_exit "$child_pid" 200 || kill -9 "$child_pid" 2>/dev/null || :

# The Luna default follows CODEX_HOME_LUNA's operator value; SQLite remains shared.
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/default-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$ROOT/default-runs" CODEX_ROUTE=luna CODEX_SQLITE_HOME='' \
  CODEX_HOME_LUNA='' FAKE_CODEX_THREAD_ID=default-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" default-luna > "$ROOT/default.out" 2>&1 \
  || fail 'Luna default-home launch failed'
tail -n 1 "$FAKE_CODEX_LOG" > "$ROOT/default-codex.txt"
contains "$ROOT/default-codex.txt" "HOME=$HOME_ROOT/.codex-github2" \
  'Luna default home is the CODEX_HOME_LUNA fallback'
contains "$ROOT/default-codex.txt" "SQLITE=$HOME_ROOT/.codex/sqlite-shared" \
  'shared Codex session database keeps its existing default'

# Probe is opt-in, starts exactly one wrapper call, and requires the literal answer.
before=$(wc -l < "$FAKE_CODEX_LOG")
report --probe luna > "$ROOT/probe.out" 2>&1 || fail 'Luna probe did not answer ok'
contains "$ROOT/probe.out" 'probe luna: ok' 'probe reports a successful answer'
[[ $(wc -l < "$FAKE_CODEX_LOG") -eq $before+1 ]] || fail 'probe did not start exactly one Codex invocation'
contains "$FAKE_CODEX_PROMPT_LOG" 'Reply with the single word ok. Do not call any tools.' \
  'probe sends the tiny no-tools prompt'

README_SOURCE=${README_SOURCE:-$SCRIPT_DIR/../README.md}
contains "$README_SOURCE" 'scripts/controller/ctl-limits.sh' 'README documents the limits reader'
contains "$README_SOURCE" 'attributes limits by the directory' \
  'README rejects session-directory attribution'
# shellcheck disable=SC2016 # these are literal Markdown strings, not expansions
contains "$README_SOURCE" 'default `$HOME/.codex-github2`' 'README documents the Luna default home'
# shellcheck disable=SC2016
contains "$README_SOURCE" 'default `$HOME/.codex-github2`' 'README documents the Sol review default home'
contains "$README_SOURCE" 'The run proceeds until the' \
  'README states that recorded limits never block a launch'
contains "$README_SOURCE" 'best-effort, detached background' \
  'README documents the detached limits reader'
contains "$README_SOURCE" "may print one informational line to the wrapper's original stderr" \
  'README documents the original-stderr information channel'
contains "$README_SOURCE" 'The job has a five-second timeout' \
  'README documents the reader timeout'
contains "$README_SOURCE" 'SIGKILL fallback after SIGTERM' \
  'README documents the hard-kill fallback'
not_contains "$README_SOURCE" 'cannot block a launch' \
  'README must not claim the detached reader cannot affect launch capture'
not_contains "$README_SOURCE" 'tools disabled by the prompt' \
  'README does not claim probe tools are disabled'
contains "$README_SOURCE" 'prompt that instructs the model not to call' \
  'README describes the probe no-tools instruction accurately'
contains "$README_SOURCE" 'A documented informational limitation: if the same thread is resumed under' \
  'README documents the same-thread route attribution limit'
ENV_EXAMPLE=${ENV_EXAMPLE:-$SCRIPT_DIR/../.env.controller.local.example}
# shellcheck disable=SC2016 # literal shell assignment in the example
contains "$ENV_EXAMPLE" 'CODEX_HOME_LUNA="$HOME/.codex-github2"' \
  'the local environment example follows the Luna CODEX_HOME_LUNA default'
CONFIGURATION_SOURCE=${CONFIGURATION_SOURCE:-$SCRIPT_DIR/../docs/CONFIGURATION.md}
contains "$CONFIGURATION_SOURCE" "honoured by \`codex-impl.sh\` on Luna and an explicit Sol route" \
  'CONFIGURATION documents CODEX_HOME_OVERRIDE for both Codex routes'
CHANGES_SOURCE=${CHANGES_SOURCE:-$SCRIPT_DIR/../CHANGES.md}
contains "$CHANGES_SOURCE" 'best-effort detached background job' \
  'CHANGES documents the detached limits reader'
contains "$CHANGES_SOURCE" 'five-second timeout with a one-second' \
  'CHANGES documents the hard-kill fallback'
not_contains "$CHANGES_SOURCE" 'reader runs with a five-second timeout' \
  'CHANGES does not retain the old synchronous-reader wording'
AGENTS_SOURCE=${AGENTS_SOURCE:-$SCRIPT_DIR/../../../AGENTS.md}
contains "$AGENTS_SOURCE" 'Do not export a Codex home by hand' \
  'AGENTS requires wrapper-owned Codex homes'
contains "$AGENTS_SOURCE" "provider's limit actually hits" \
  'AGENTS states that usage notes never throttle a launch'

echo 'PASS ctl-limits'
