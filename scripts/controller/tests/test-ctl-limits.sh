#!/usr/bin/env bash
set -uo pipefail
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset CODEX_ROUTE CODEX_HOME CODEX_HOME_OVERRIDE CODEX_HOME_LUNA CODEX_HOME_REVIEW
unset CODEX_HOME_DEEPSEEK_VOLKER CODEX_HOME_DEEPSEEK_GITHUB2 CODEX_MODEL CODEX_EFFORT
unset CODEX_SQLITE_HOME CONTROLLER_OD_STATE CTL_LIMITS_SCRIPT CODEX_IMPL_SCRIPT

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LIMITS=${CTL_LIMITS_SCRIPT_UNDER_TEST:-$SCRIPT_DIR/../ctl-limits.sh}
IMPL=${CODEX_IMPL_SCRIPT_UNDER_TEST:-$SCRIPT_DIR/../codex-impl.sh}
REVIEW=$SCRIPT_DIR/../codex-review.sh
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-limits-test.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
not_contains() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

HOME_ROOT=$ROOT/home
LUNA_HOME=$HOME_ROOT/.codex2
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
  "$DEEPSEEK_VOLKER_HOME" "$DEEPSEEK_GITHUB2_HOME"
ln -s ../.codex/sessions "$LUNA_HOME/sessions"
ln -s "$SHARED_SESSIONS" "$DEEPSEEK_VOLKER_HOME/sessions"
printf 'never read\n' > "$HOME_ROOT/.codex/auth.json"
printf 'never read\n' > "$HOME_ROOT/.codex2/auth.json"
chmod 000 "$HOME_ROOT/.codex/auth.json" "$HOME_ROOT/.codex2/auth.json"

cat > "$BIN/codex" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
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

# Unreadable auth files are inert: the reader opens only the run's rollout.
[[ $(stat -c '%a' "$HOME_ROOT/.codex/auth.json") == 0 ]] || fail 'auth fixture is not unreadable'
[[ $(stat -c '%a' "$HOME_ROOT/.codex2/auth.json") == 0 ]] || fail 'Luna auth fixture is not unreadable'

# A 99% recorded weekly window is informational: the launch still proceeds.
LIMIT_RUNS=$ROOT/limit-runs
LIMIT_HOME=$ROOT/limit-home
mkdir -p "$LIMIT_RUNS" "$LIMIT_HOME/sessions"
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
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" limit-luna > "$ROOT/limit.out" 2>&1 \
  || fail 'Luna launch at 99% weekly usage did not proceed'
contains "$ROOT/limit.out" 'route luna: weekly 99.0% used (reset ' \
  'Luna prints one weekly information line at 99%'
not_contains "$ROOT/limit.out" 'refusing launch' 'Luna still refused the high-usage launch'
not_contains "$ROOT/limit.out" 'WARNING:' 'Luna emitted throttle-style warning text'
[[ $(grep -c '^route luna: weekly ' "$ROOT/limit.out" || true) -eq 1 ]] \
  || fail 'Luna printed more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run at 99% weekly usage'

# Sol review is also informational, but names its own route.
SOL_LIMIT_RUNS=$ROOT/sol-limit-runs
mkdir -p "$SOL_LIMIT_RUNS"
cp "$LIMIT_HOME/sessions/rollout-luna-limit-thread.jsonl" "$LIMIT_HOME/sessions/rollout-sol-limit-thread.jsonl"
printf 'sol\n' > "$SOL_LIMIT_RUNS/sol-limit.route"
printf 'sol-limit-thread\n' > "$SOL_LIMIT_RUNS/sol-limit.thread"
printf 'EXIT=0 OUTCOME=CODE-EXIT AUTORESUME=0\n' > "$SOL_LIMIT_RUNS/sol-limit.done"
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/limit-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$SOL_LIMIT_RUNS" CODEX_HOME_REVIEW="$LIMIT_HOME" CODEX_SQLITE_HOME="$ROOT/sqlite" \
  FAKE_CODEX_THREAD_ID=limit-sol-run \
  "$REVIEW" "$ROOT" "$SCRIPT_DIR/../rules.md" limit-sol > "$ROOT/limit-sol.out" 2>&1 \
  || fail 'Sol review at 99% weekly usage did not proceed'
contains "$ROOT/limit-sol.out" 'route sol: weekly 99.0% used (reset ' \
  'Sol review prints its route in the information line'
[[ $(grep -c '^route sol: weekly ' "$ROOT/limit-sol.out" || true) -eq 1 ]] \
  || fail 'Sol review printed more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run for the Sol review at 99% usage'

# A past reset also produces one informational line, even below 90%.
PAST_RUNS=$ROOT/past-runs
PAST_HOME=$ROOT/past-home
mkdir -p "$PAST_RUNS" "$PAST_HOME/sessions"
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
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" past-luna > "$ROOT/past.out" 2>&1 \
  || fail 'Luna launch with a past weekly reset did not proceed'
contains "$ROOT/past.out" 'route luna: weekly 20.0% used (reset ' \
  'a past weekly reset produces one information line'
[[ $(grep -c '^route luna: weekly ' "$ROOT/past.out" || true) -eq 1 ]] \
  || fail 'a past reset produced more than one weekly information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run after a past weekly reset'

# No recorded route is silent, not a guess, note, or refusal.
UNKNOWN_RUNS=$ROOT/unknown-runs
mkdir -p "$UNKNOWN_RUNS"
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/unknown-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$UNKNOWN_RUNS" CODEX_ROUTE=luna CODEX_HOME_LUNA="$ROOT/unknown-home" \
  CODEX_SQLITE_HOME="$ROOT/sqlite" FAKE_CODEX_THREAD_ID=unknown-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" unknown-luna > "$ROOT/unknown.out" 2>&1 \
  || fail 'an unknown limit should continue'
not_contains "$ROOT/unknown.out" 'route luna: weekly' 'unknown limits invented an information line'
[[ $(wc -l < "$FAKE_CODEX_LOG") -gt $before ]] || fail 'Codex did not run after an unknown limit'

# The Luna default follows CODEX_HOME_LUNA's operator value; SQLite remains shared.
before=$(wc -l < "$FAKE_CODEX_LOG")
PATH="$BIN:$PATH" HOME="$HOME_ROOT" CONTROLLER_HOME="$ROOT/default-controller" CONTROLLER_REPO="$REPO" \
  CONTROLLER_RUNS_DIR="$ROOT/default-runs" CODEX_ROUTE=luna CODEX_SQLITE_HOME='' \
  CODEX_HOME_LUNA='' FAKE_CODEX_THREAD_ID=default-thread \
  "$IMPL" "$ROOT" "$SCRIPT_DIR/../rules.md" default-luna > "$ROOT/default.out" 2>&1 \
  || fail 'Luna default-home launch failed'
tail -n 1 "$FAKE_CODEX_LOG" > "$ROOT/default-codex.txt"
contains "$ROOT/default-codex.txt" "HOME=$HOME_ROOT/.codex2" \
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
contains "$README_SOURCE" 'default `$HOME/.codex2`' 'README documents the Luna default home'
# shellcheck disable=SC2016
contains "$README_SOURCE" 'default `$HOME/.codex`' 'README documents the Sol review default home'
contains "$README_SOURCE" "the run proceeds until the provider's limit actually hits" \
  'README states that recorded limits never block a launch'
AGENTS_SOURCE=${AGENTS_SOURCE:-$SCRIPT_DIR/../../../AGENTS.md}
# shellcheck disable=SC2016
contains "$AGENTS_SOURCE" 'They must NEVER export `CODEX_HOME` by hand' \
  'AGENTS requires wrapper-owned Codex homes'
contains "$AGENTS_SOURCE" "until the provider's limit actually hits" \
  'AGENTS states that usage notes never throttle a launch'
not_contains "$AGENTS_SOURCE" '.codex' 'AGENTS names no specific Codex home'

echo 'PASS ctl-limits'
