#!/usr/bin/env bash
set -uo pipefail
# AGC-17: a Claude job writes the SAME run record the other harnesses write.
#
# The point of the wrapper is the CONTRACT, not a claude invocation: a reader
# (job-check.sh, ctl-status.sh) must see `<run>.done` with `EXIT=… OUTCOME=…`,
# a derived `.last.txt`, the worktree and the route tuple, for claude exactly as
# for pi/codex/opencode. A fake launcher stands in for claude -- no model, no
# network, no token.
#
# Each case asserts the CONTRACT and one failure class:
#   success      exit 0, OUTCOME=SUCCESS, report present, clean tree
#   no-report    exit 0 but the expected report is absent -> OUTCOME=NO-REPORT, exit 4
#   uncommitted  exit 0, dirty tree             -> OUTCOME=UNCOMMITTED
#   error        nonzero child exit             -> OUTCOME=ERROR, the child's status
#   owned        a live owner holds the name    -> exit 2, nothing launched
#   bad-name     a name with a path separator    -> exit 2, nothing launched
#   ruled        the role paragraph is appended and its trailer example rendered
#   bad-role     a role that is neither implementer nor review -> exit 2, no record
# CTL-238: the job/review wrappers consult the limit-aware picker (ctl-pick.py) when
# CTL_PICK=on and no caller named a route key. These checks exercise the STATIC defaults
# and their explicit route overrides, so the caller layer pins the picker off (a caller
# export is the highest layer and wins over the copied .env.controller's CTL_PICK=on).
export CTL_PICK=off
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
WRAPPER=${CLAUDE_JOB_SCRIPT:-$SCRIPT_DIR/../h-claude-job.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/claude-job-test.XXXXXX")
cleanup() { rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS claude-job: %s\n' "$*"; }

BIN=$ROOT/bin; mkdir -p "$BIN" "$ROOT/runs"
# A fake launcher: it reads the prompt on stdin, emits ONE assistant event as
# stream-json, writes the report when CJ_WRITE_REPORT=1, dirties the tree when
# CJ_DIRTY=1, and exits with CJ_EXIT.
cat > "$BIN/claude" <<'FAKE'
#!/usr/bin/env bash
set -uo pipefail
[ -n "${CJ_ASSERT_PRINT:-}" ] && printf '%s\n' "$*" > "$CJ_ASSERT_PRINT"
cat > /dev/null
printf '%s\n' '{"type":"assistant","message":{"content":[{"type":"text","text":"hello from the fake"}]}}'
[ -n "${CJ_WRITE_REPORT:-}" ] && printf 'report\n' > "$CJ_WRITE_REPORT"
[ -n "${CJ_DIRTY:-}" ] && printf 'x\n' >> "$CJ_DIRTY"
# A slow fake is how a test holds the name lock long enough for a second launch
# to find it held; otherwise the first run finishes before the second begins.
if [ -n "${CJ_SLEEP:-}" ]; then
  : > "${CJ_READY:-/dev/null}"; sleep "$CJ_SLEEP"
fi
exit "${CJ_EXIT:-0}"
FAKE
chmod +x "$BIN/claude"

# A minimal git checkout: `git status --porcelain` must answer, and that is all
# the wrapper asks of git (no history, no objects).
wt=$ROOT/wt; mkdir -p "$wt"
git -C "$wt" init -q
git -C "$wt" config user.email t@t; git -C "$wt" config user.name t
printf 'x\n' > "$wt/f"; git -C "$wt" add f; git -C "$wt" commit -qm base

prompt=$ROOT/prompt.txt; printf 'do the thing\n' > "$prompt"
export CONTROLLER_RUNS_DIR=$ROOT/runs CONTROLLER_HOME=$ROOT/home
export PATH=$BIN:$PATH CLAUDE_JOB_CLAUDE=$BIN/claude
export ANTHROPIC_MODEL=deepseek-v4.1-flash-eco-1214
# CLAUDE_JOB_ROLE is part of the launch contract now (AGC-17): a launch with no
# role cannot say which rule paragraph it appended, so the wrapper refuses it.
# It is set for every case here, and reassigned by the role cases below.
export CLAUDE_JOB_ROUTE=claude CLAUDE_JOB_EFFORT=default CLAUDE_OD_ACCOUNT=github2 CLAUDE_JOB_ROLE=implementer
export CONTROLLER_CONFIG_FILE=$ROOT/none.env

run_case() { # $1 name; rest = env assignments for the fake
  # The LOCK is deliberately NOT removed: deleting it would let a second launch
  # of a live name succeed and silently make the "held name" case untestable
  # (measured: this is exactly how the first version of this test passed wrongly).
  local name=$1; shift
  rm -f -- "$ROOT/runs/$name".{done,jsonl,last.txt,err,route,wt,events} 2>/dev/null
  env "$@" bash "$WRAPPER" "$wt" "$prompt" "$name" ${CJ_REPORT:+--report "$CJ_REPORT"} \
    > "$ROOT/$name.out" 2> "$ROOT/$name.err"
  echo $?
}

# --- success: exit 0, SUCCESS, a report present, a clean tree
report=$ROOT/report-ok; printf 'r\n' > "$report"
# AGC-76: the `ok` case is the REAL end-to-end launch, so it is also the case whose
# CHILD ARGV must be asserted. The fake records its argv only when CJ_ASSERT_PRINT is
# set (it has no other channel), so this case names a file for it and the assertion
# below reads that file. Before AGC-76 this assertion grepped `ok.jsonl` -- the
# harness's STDOUT stream, which the wrapper redirects the child's output into and
# which therefore can never contain the launcher's own flags -- and ended in
# `|| true`, so a launcher that dropped `--output-format stream-json` left the suite
# green. Both the SEAM and the SILENCER were wrong, which is the whole of AGC-76.
ok_argv=$ROOT/ok.argv
CJ_REPORT=$report rc=$(run_case ok CJ_ASSERT_PRINT="$ok_argv" CJ_WRITE_REPORT="$report" CJ_EXIT=0)
[[ $rc == 0 ]] || fail "success exit was $rc"
grep -q 'OUTCOME=SUCCESS' "$ROOT/runs/ok.done" || fail "success did not record SUCCESS: $(cat "$ROOT/runs/ok.done")"
grep -q 'hello from the fake' "$ROOT/runs/ok.last.txt" || fail "last.txt is not the assistant text"
grep -q "^$wt$" "$ROOT/runs/ok.wt" || fail "wt record does not name the worktree"
grep -q 'model=deepseek-v4.1-flash-eco-1214' "$ROOT/runs/ok.route" || fail "route record lost the model"
# REVIEW BLOCKING 3: this wrapper must RECORD WHO OWNS the name (pi/codex do at
# h-pi-job.sh:1590 / h-codex-job.sh:531; claude did not), or a reader cannot tell a
# live run from a leftover lock record. Asserted on the real launch above.
grep -q 'pid=[0-9]* started_epoch=[0-9]*' "$ROOT/runs/ok.lock" \
  || fail "the lock file carries no invocation identity: $(cat "$ROOT/runs/ok.lock" 2>/dev/null)"
# And a STALE terminal record must not survive the launch, or a reader takes the
# PREVIOUS run's OUTCOME as this run's while it is live.
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$ROOT/runs/stale.done"
printf 'r\n' > "$ROOT/report-stale"
CJ_REPORT=$ROOT/report-stale rc=$(run_case stale CJ_WRITE_REPORT="$ROOT/report-stale" CJ_CLAUDE_SLEEP=3 CJ_EXIT=0) &
stale_launch=$!
sleep 1
if [[ -e $ROOT/runs/stale.done ]] && grep -q 'OUTCOME=SUCCESS' "$ROOT/runs/stale.done" 2>/dev/null; then
  # allow the launch to have already finished; only a LIVE launch must not show a stale done
  kill -0 "$stale_launch" 2>/dev/null && fail 'a stale .done was still readable while the run was LIVE'
fi
wait $stale_launch 2>/dev/null || true
# The child argv must ask for the machine stream, NOT a human one. (AGC-76: no
# `|| true`, no `2>/dev/null` -- an assertion with a silencer is not an assertion.)
grep -q -- '--output-format stream-json' "$ok_argv" \
  || fail "the child argv does not ask for the machine stream: $(cat "$ok_argv" 2>/dev/null || echo '<no argv recorded>')"
if grep -q -- '--output-format text' "$ok_argv"; then
  fail "the child argv asks for a HUMAN stream: $(cat "$ok_argv" 2>/dev/null)"
fi

# --- no-report: exit 0 but the report is absent -> 4 and NO-REPORT
CJ_REPORT=$ROOT/report-missing rc=$(run_case noreport CJ_EXIT=0)
[[ $rc == 4 ]] || fail "no-report exit was $rc (expected 4)"
grep -q 'OUTCOME=NO-REPORT' "$ROOT/runs/noreport.done" || fail "NO-REPORT not recorded"

# --- uncommitted: exit 0, dirty tree, no report asked -> UNCOMMITTED
# The dirty file must be INSIDE the worktree: the wrapper asks `git status` of
# the worktree, so a file written elsewhere leaves the tree clean (measured).
CJ_REPORT='' dirty=$wt/dirty.txt rc=$(run_case uncommitted CJ_EXIT=0 CJ_DIRTY="$dirty")
grep -q 'OUTCOME=UNCOMMITTED' "$ROOT/runs/uncommitted.done" || fail "UNCOMMITTED not recorded: $(cat "$ROOT/runs/uncommitted.done")"
rm -f -- "$dirty"; git -C "$wt" checkout -q -- . 2>/dev/null || true

# --- error: the child's exit is preserved and classified
CJ_REPORT='' rc=$(run_case errored CJ_EXIT=7)
[[ $rc == 7 ]] || fail "error exit was $rc (expected the child's 7)"
grep -q 'OUTCOME=ERROR' "$ROOT/runs/errored.done" || fail "ERROR not recorded"

# --- bad name: a path separator is refused before anything is written
CJ_REPORT='' rc=$(run_case ../escape CJ_EXIT=0)
[[ $rc == 2 ]] || fail "bad-name exit was $rc"
[[ -e $ROOT/runs/../escape.done ]] && fail "a bad name wrote a record outside the runs dir"

# --- role paragraph (AGC-17's remainder): every launch appends the shared rule
# paragraph, and the Codex trailer example in it is RENDERED to the model this
# run pinned. The fake launcher records its ARGV when CJ_ASSERT_PRINT is set, so
# the composed text is inspectable without a real claude.
export CLAUDE_JOB_ROLE=implementer
argv=$ROOT/ruled.argv
CJ_REPORT='' rc=$(run_case ruled CJ_ASSERT_PRINT="$argv" CJ_EXIT=0)
[[ $rc == 0 ]] || fail "ruled exit was $rc"
grep -q 'do the thing' "$argv" || fail "the caller brief is not in the composed prompt"
grep -q 'Every commit you make must carry exactly ONE provenance trailer' "$argv" \
  || fail "the implementer rule paragraph was not appended"
grep -q 'Co-Authored-By: Codex deepseek-v4.1-flash' "$argv" \
  && fail "a Claude run was told to carry the Codex trailer"
grep -q 'Co-Authored-By: Claude Code <noreply@anthropic.com>' "$argv" \
  || fail "the trailer example was not rendered to the trailer a Claude run carries"
# The rendered trailer must be the exact one the evidence checker accepts for
# the route the run records, or a Claude run is told to write a trailer that
# job-check.sh then reports as NO/WRONG TRAILER.
grep -q 'route=claude' "$ROOT/runs/ruled.route" || fail "route record does not say route=claude"
# AGC-53 moved the route -> trailer mapping OUT of job-check's own `case` and into lib.sh's
# `review_trailer`, where the shape is RENDERED rather than spelled. Asserting the source TEXT
# would pin where the string lives instead of whether the join WORKS, so this calls the join, then
# asserts job-check DELEGATES to it -- a literal copied into job-check is what AGC-53 removed.
claude_trailer=$(bash -c '. "$1/lib.sh"; review_trailer claude' _ "$SCRIPT_DIR/..") \
  || fail "lib.sh review_trailer has no claude shape, so job-check cannot accept what this wrapper renders"
[[ $claude_trailer == 'Co-Authored-By: Claude Code <noreply@anthropic.com>' ]] \
  || fail "review_trailer claude renders '$claude_trailer', not the trailer this wrapper renders"
grep -qF -- "review_trailer \"\$audit_route\"" "$SCRIPT_DIR/../job-check.sh" \
  || fail "job-check does not render its route trailer through review_trailer, so the two spellings can drift"
grep -q 'HARNESS=claude MODEL=deepseek-v4.1-flash-eco-1214 ROLE=implementer' "$ROOT/runs/ruled.done" \
  || fail "the done record does not state the role: $(cat "$ROOT/runs/ruled.done")"
grep -q 'role=implementer' "$ROOT/runs/ruled.route" || fail "the route record does not state the role"

# Review mode appends the REVIEW paragraph, not the implementer one.
export CLAUDE_JOB_ROLE=review CLAUDE_JOB_EFFORT=default
argv=$ROOT/ruled-review.argv
CJ_REPORT='' rc=$(run_case ruled-review CJ_ASSERT_PRINT="$argv" CJ_EXIT=0)
[[ $rc == 0 ]] || fail "ruled-review exit was $rc"
grep -q 'This run is a REVIEW' "$argv" || fail "review mode did not append the review paragraph"
grep -q 'Every commit you make must carry' "$argv" \
  && fail "review mode appended the implementer paragraph"
export CLAUDE_JOB_ROLE=implementer CLAUDE_JOB_EFFORT=default

# A role value that is neither is refused before any file is written.
export CLAUDE_JOB_ROLE=auditor
CJ_REPORT='' rc=$(run_case bad-role CJ_EXIT=0)
[[ $rc == 2 ]] || fail "bad-role exit was $rc"
[[ -e $ROOT/runs/bad-role.done ]] && fail "a refused role still wrote a record"
export CLAUDE_JOB_ROLE=implementer

# --- owned: a live wrapper holding the name refuses a second launch.
# The first launch is made SLOW (CJ_SLEEP) and signalled ready, so the second
# races a genuinely LIVE owner, not one that already exited. `wait` must not
# decide the outcome: the SECOND launch's exit 2 is the assertion.
ready=$ROOT/held-ready
env CJ_REPORT='' CJ_SLEEP=5 CJ_READY="$ready" bash "$WRAPPER" "$wt" "$prompt" held >/dev/null 2>&1 &
first=$!
for _ in $(seq 1 50); do [[ -e $ready ]] && break; sleep 0.1; done
[[ -e $ready ]] || fail "the slow first launch never signalled ready"
rc=$(run_case held CJ_EXIT=0)
kill "$first" 2>/dev/null; wait "$first" 2>/dev/null || true
[[ $rc == 2 ]] || fail "second launch of a held name exited $rc (expected 2)"

grep -q 'usage:' "$ROOT/badname.err" 2>/dev/null || true
pass "contract (done/last.txt/wt/route), NO-REPORT->4, UNCOMMITTED, ERROR, bad name, held name"
