#!/usr/bin/env bash
set -uo pipefail
# The caller's ambient controller configuration is not this check's business:
# every check here builds its own temporary controller root, so an exported
# CONTROLLER_HOME / RUNS_DIR / LOGS_DIR / REPO / HOSTS_FILE must not decide where
# a check reads or writes.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
unset PI_ROUTE PI_MODEL PI_THINKING PI_SESSION_DIR PI_LIVE
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2 CONTROLLER_OD_STATE
unset PI_EXTRA_ARGS PI_REVIEW_MAX_SECONDS PI_REVIEW_MAX_STREAM_BYTES PI_REVIEW_POLL_SECONDS PI_REVIEW_KILL_WAIT_SECONDS
# THE FIXTURE OWNS THE TRANSPORT. The launcher resolves `.env.controller` beside
# itself (the repo's, or a mutation variant's), which ships `PI_TRANSPORT=rpc`
# (AGC-50), while this fake `pi` speaks only the print stream: an un-named launch
# would deadlock in the rpc driver. A caller export is the highest layer, so this
# suite decides the transport itself instead of inheriting a shipped default
# (AGC-57). rpc argv/record cases live in test-pi-rpc.sh, whose fake answers
# JSON-RPC.
export PI_TRANSPORT=print
# The run mode is the wrapper's own switch (review vs implementer) and the
# launcher always exports it for its own child: an ambient value must not decide
# what the DIRECT pi-impl.sh launches below run under.
unset PI_RUN_MODE PI_REVIEW_WRAPPER
# A harness that exports AGENT_ROLE (a pi run does, as AGENT_ROLE=implementer)
# makes every PI_RUN_MODE=review launch refuse with "two different roles", so
# this check unsets it like the other ambient selectors (AGC-57).
unset AGENT_ROLE
# CTL-238: the job/review wrappers consult the limit-aware picker (ctl-pick.py) when
# CTL_PICK=on and no caller named a route key. These checks exercise the STATIC defaults
# and their explicit route overrides, so the caller layer pins the picker off (a caller
# export is the highest layer and wins over the copied .env.controller's CTL_PICK=on).
export CTL_PICK=off
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SRC=${PI_REVIEW_SCRIPT:-$SCRIPT_DIR/../pi-review.sh}
# The three .done readers are judged here on the marker the launcher itself
# left: a verdict the launcher only PRINTS is not a verdict a reader sees.
JOB_STATUS=${JOB_STATUS_SCRIPT:-$SCRIPT_DIR/../job-status.sh}
JOB_CHECK=${JOB_CHECK_SCRIPT:-$SCRIPT_DIR/../job-check.sh}
CTL_STATUS=${CTL_STATUS_SCRIPT:-$SCRIPT_DIR/../ctl-status.sh}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-pi-review-test.XXXXXX")
# Per-check cleanup, run before the root is removed. A check that starts a
# background process MUST register its kill here: `fail` exits the script, and a
# surviving child inherits the caller's stdout and holds the pipe open, so the
# suite would HANG instead of failing (measured on the receipt check's owner).
cleanup_steps=()
add_cleanup() { cleanup_steps+=("$1"); }
cleanup() {
  local step
  for step in "${cleanup_steps[@]}"; do eval "$step" || true; done
  [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"
}
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
contains() { grep -qF -- "$2" "$1" || fail "$3 (missing: $2)"; }
lacks() { ! grep -qF -- "$2" "$1" || fail "$3 (unexpected: $2)"; }

HOME_ROOT=$ROOT/home
CONTROLLER_ROOT=$ROOT/controller
RUNS=$CONTROLLER_ROOT/runs
WORKTREE=$ROOT/worktree
PROMPT=$ROOT/brief.md
REPORTS=$ROOT/reports
STATE=$ROOT/opendesign-state.json
PI_ARGV_LOG=$ROOT/pi-argv.log
PI_PROMPT_LOG=$ROOT/pi-prompt.log
mkdir -p "$HOME_ROOT" "$ROOT/bin" "$CONTROLLER_ROOT" "$RUNS" "$REPORTS" "$WORKTREE"
printf 'review brief\n' > "$PROMPT"
# The reviewed worktree is a real repository with a clean tree: the read-only
# guard reads HEAD, status and a diff hash from git, so a fake directory
# cannot answer it.
git -C "$WORKTREE" init -q
git -C "$WORKTREE" config user.name test
git -C "$WORKTREE" config user.email test@example.invalid
printf 'baseline\n' > "$WORKTREE/tracked.txt"
git -C "$WORKTREE" add tracked.txt
git -C "$WORKTREE" commit -qm baseline
git -C "$WORKTREE" update-ref refs/remotes/origin/main HEAD
ORIGINAL_BRANCH=$(git -C "$WORKTREE" rev-parse --abbrev-ref HEAD)
cp -- "$WORKTREE/.git/info/exclude" "$ROOT/exclude.orig"

# A local controller configuration that asks for the AUTOMATIC route: the
# wrapper's pinned `deepseek-pi-<other>` must win over it, or a review would
# silently re-select an account from this file instead of the other one.
cat > "$CONTROLLER_ROOT/controller.local.env" <<'ENV'
PI_ROUTE="deepseek-pi"
PI_MODEL="deepseek-v4.1-flash-eco-1214"
PI_THINKING="max"
PI_SESSION_DIR="$HOME/.pi/agent/sessions"
ENV
cat > "$HOME_ROOT/.env.ai" <<'ENV'
export OPENDESIGN_API_KEY_VOLKER=test-key
export OPENDESIGN_API_KEY_GITHUB2=test-key
ENV

# The implementer run records the wrapper resolves the OTHER account from.
printf 'deepseek-pi-volker\n' > "$RUNS/impl-volker.route"
printf 'deepseek-pi-github2\n' > "$RUNS/impl-github2.route"
# `deepseek-pi` selected an account at start without recording it as a pin, so
# the account has to come from the session thread.
printf 'deepseek-pi\n' > "$RUNS/impl-thread.route"
printf 'impl-thread-session\n' > "$RUNS/impl-thread.thread"
# A Codex route names no Open Design account at all, and has no thread.
printf 'luna\n' > "$RUNS/impl-luna.route"
# A pi route with a thread the shared state knows nothing about.
printf 'deepseek-pi\n' > "$RUNS/impl-thread-unknown.route"
printf 'ghost-session\n' > "$RUNS/impl-thread-unknown.thread"
python3 - "$STATE" <<'PY'
import json, sys
json.dump({
    "volker": {"last_used_epoch": 0, "blocked_until_epoch": 0},
    "github2": {"last_used_epoch": 0, "blocked_until_epoch": 0},
    "threads": {"impl-thread-session": "volker"},
}, open(sys.argv[1], "w", encoding="utf-8"), sort_keys=True, indent=2)
PY

# The fake pi: it emits the measured success stream, records its argv, and
# optionally performs what a misbehaving reviewer does to the worktree (edit a
# tracked file, create an untracked one, commit, switch branch, hide an edit
# behind an index flag, hide a file behind info/exclude).
cat > "$ROOT/bin/pi" <<'SH'
#!/usr/bin/env bash
set -uo pipefail
printf '%s\n' "$*" >> "$PI_ARGV_LOG"
# One argument per NUL-terminated record: a tool list is ONE argv element
# ("read,grep,find,ls"), and a space-joined log cannot show whether it arrived
# as one value or as five. The read-only-tool-set checks read this log.
for arg in "$@"; do printf '%s\0' "$arg"; done >> "$PI_ARGV_LOG0"
printf '%s' "${!#}" > "$PI_PROMPT_LOG"
# The wrapper must give pi closed stdin; this returns at EOF.
while IFS= read -r _line; do :; done
cat -- "$FAKE_PI_STREAM"
if [[ -n ${FAKE_PI_BURST_BYTES:-} ]]; then
  # A stream that grows past a budget without the run ending: the 3 GB echo
  # loop shape, at a size the test can afford.
  head -c "$FAKE_PI_BURST_BYTES" /dev/zero | tr '\0' 'x' >> "${FAKE_PI_BURST_TARGET:-/dev/null}"
fi
case ${FAKE_PI_ACTION:-none} in
  none) ;;
  write) printf 'reviewer edit\n' >> "$FAKE_PI_EDIT" ;;
  # L5's re-check leg: the path is free at the pre-launch refusal and a writer
  # creates it DURING the run, so only the re-check before the write sees it.
  plant-report) printf 'planted by another writer\n' > "$FAKE_PI_REPORT" ;;
  untracked) printf 'untracked file\n' > "$FAKE_PI_UNTRACKED" ;;
  untracked-content) printf 'changed after launch\n' > "$FAKE_PI_UNTRACKED" ;;
  untracked-in-dir) printf 'second file\n' > "$FAKE_PI_UNTRACKED_DIR/second.txt" ;;
  commit)
    printf 'reviewer commit\n' >> "$FAKE_PI_EDIT"
    git -C "$FAKE_PI_WORKTREE" commit -qam 'reviewer commit'
    ;;
  switch) git -C "$FAKE_PI_WORKTREE" switch -qc reviewer-scratch ;;
  assume-unchanged)
    printf 'reviewer edit\n' >> "$FAKE_PI_EDIT"
    git -C "$FAKE_PI_WORKTREE" update-index --assume-unchanged -- tracked.txt
    ;;
  exclude) printf 'hidden.txt\n' >> "$FAKE_PI_EXCLUDE" ;;
  assert-review-paths)
    [[ -d ${FAKE_REVIEW_MATERIAL_PATH:?} && -f ${FAKE_REVIEW_RECEIPT_PATH:?} ]] || exit 93
    state=$(head -n 1 "$FAKE_REVIEW_RECEIPT_PATH") || exit 93
    [[ $state == STATE=PENDING ]] || exit 93
    printf 'material=directory receipt=file state=%s\n' "$state" > "${FAKE_REVIEW_ASSERTION:?}"
    ;;
  slow) sleep "${FAKE_PI_SLOW_SECONDS:-2}" ;;
  *) echo "unknown FAKE_PI_ACTION=${FAKE_PI_ACTION}" >&2; exit 1 ;;
esac
exit "${FAKE_PI_RC:-0}"
SH
chmod +x "$ROOT/bin/pi"

unset AGCTL_CONTROLLER_CONFIG_SOURCE AGCTL_CONTROLLER_CONFIG_LEGACY AGCTL_CONTROLLER_TOML
# The fixture host file is the LEGACY controller.local.env (derivation-class PI_ROUTE/PI_MODEL/
# PI_THINKING/PI_SESSION_DIR have no controller.toml key); run through the rollback switch.
export AGCTL_CONTROLLER_CONFIG_LEGACY=1
export CONTROLLER_HOME=$CONTROLLER_ROOT CONTROLLER_REPO=$WORKTREE
export PI_ARGV_LOG PI_PROMPT_LOG
PI_ARGV_LOG0=$ROOT/pi-argv0.log
export PI_ARGV_LOG0

# One review launch. $1 run name, $2 write-the-report 1|0, $3 the fake
# reviewer's worktree action, the rest the account selector (`--implementer-run
# <run>` or `--account volker|github2`) and any further wrapper arguments.
launch() {
  local run=$1 action=$2
  shift 2
  local report=$REPORTS/$run.md
  : > "$PI_ARGV_LOG0"
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="${FAKE_PI_STREAM_TEST:-$SCRIPT_DIR/fixtures/pi-success.jsonl}" \
      PI_EXTRA_ARGS="${PI_EXTRA_ARGS_TEST:-}" \
    FAKE_PI_REPORT="$report" \
    FAKE_PI_ACTION="$action" FAKE_PI_EDIT="$WORKTREE/tracked.txt" \
    FAKE_REVIEW_MATERIAL_PATH="$RUNS/$run.review-d" FAKE_REVIEW_RECEIPT_PATH="$RUNS/$run.review" \
    FAKE_REVIEW_ASSERTION="$ROOT/$run.paths" \
    FAKE_PI_SLOW_SECONDS="${FAKE_PI_SLOW_SECONDS_TEST:-${FAKE_PI_SLOW_SECONDS:-2}}" \
    FAKE_PI_UNTRACKED="${FAKE_PI_UNTRACKED_TEST:-$WORKTREE/untracked.txt}" FAKE_PI_WORKTREE="$WORKTREE" \
    FAKE_PI_UNTRACKED_DIR="$WORKTREE/scratch" \
    FAKE_PI_EXCLUDE="$WORKTREE/.git/info/exclude" \
    PI_REVIEW_MAX_SECONDS="${PI_REVIEW_MAX_SECONDS_TEST:-7200}" \
    PI_REVIEW_MAX_STREAM_BYTES="${PI_REVIEW_MAX_STREAM_BYTES_TEST:-268435456}" \
    PI_REVIEW_POLL_SECONDS="${PI_REVIEW_POLL_SECONDS_TEST:-15}" \
    PI_REVIEW_KILL_WAIT_SECONDS="${PI_REVIEW_KILL_WAIT_SECONDS_TEST:-10}" \
    "$SRC" "$WORKTREE" "$PROMPT" "$run" --report "$report" "$@" \
    > "$ROOT/$run.launch.log" 2>&1 < /dev/null
}

last_argv() { grep -- '^-p ' "$PI_ARGV_LOG" 2>/dev/null | tail -n 1 || :; }
argv_has() {
  local argv
  argv=$(last_argv)
  [[ $argv == *"$1"* ]] || fail "$2 (argv: ${argv:-<none>})"
}
pi_invocations() {
  local count=0
  [[ -f $PI_ARGV_LOG ]] && count=$(grep -c -- '^-p ' "$PI_ARGV_LOG" || true)
  echo "${count:-0}"
}
done_line() {
  [[ -f $RUNS/$1.done ]] || fail "run $1 wrote no completion marker"
  head -n 1 "$RUNS/$1.done"
}
# L4: the marker's REVIEW-BUDGET-STOP form and the form the log named are the
# same fact read twice, so they must agree. One helper for both budget checks:
# a marker that claims a group stop the log never made (or the reverse) is a
# stop-shape defect, and a reader that trusted it would be wrong about whether
# the reviewer's own pi was reached.
marker_stop_form() {
  local marker=$1 log=$2 form
  form=$(grep -m1 -E '^REVIEW-BUDGET-STOP=(group|pid)$' <<< "$marker" | cut -d= -f2)
  [[ -n $form ]] || fail 'a budget-stopped review marker does not record which stop form was used'
  if [[ $form == group ]]; then
    grep -qF 'to the launch process group' <<< "$log" \
      || fail 'the marker claims a group stop the log never made'
  else
    grep -qF 'to the launch pid alone' <<< "$log" \
      || fail 'the marker claims a pid stop the log never made'
  fi
}
# The app-level readers, on a marker the launcher wrote: this function is the
# one place a verdict is checked from all three, so no reader can be left
# green by a launcher branch that only PRINTED its verdict.
assert_readers_red() {
  # $1 the run name, $2 the verdict the marker must carry
  local run=$1 verdict=$2 rc=0 out row
  out=$ROOT/$run-readers.out
  # job-status: the marker, never a sidecar.
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$run" \
    > "$out.status" 2>&1 || fail "job-status failed on $run"
  grep -qF "$run: FINISHED $verdict" "$out.status" \
    || { cat "$out.status" >&2; fail "job-status did not show $verdict for $run"; }
  # ctl-status: the row for THIS run, not merely a verdict somewhere in the
  # snapshot -- another run in the same runs dir may carry the same word.
  HOME="$HOME_ROOT" CONTROLLER_HOME=$CONTROLLER_ROOT CONTROLLER_REPO=$WORKTREE \
    CONTROLLER_HOSTS_FILE=/nonexistent/hosts "$CTL_STATUS" > "$out.ctl" 2>&1 \
    || fail "ctl-status failed on $run"
  row=$(grep -F "  $run route=" "$out.ctl" || true)
  [[ -n $row ]] || { cat "$out.ctl" >&2; fail "ctl-status did not list $run"; }
  [[ $row == *"$verdict"* ]] \
    || { cat "$out.ctl" >&2; fail "ctl-status hid the $verdict verdict for $run (row: $row)"; }
  # job-check: red, and the verdict named. Its report argument is optional, so
  # it is called without one on purpose -- that is the shape a controller uses
  # when it does not pass --report.
  HOME="$HOME_ROOT" CONTROLLER_HOME=$CONTROLLER_ROOT CONTROLLER_REPO=$WORKTREE \
    CONTROLLER_BASE_REF=origin/main \
    "$JOB_CHECK" "$run" "$WORKTREE" deepseek-pi-volker > "$out.check" 2>&1 || rc=$?
  [[ $rc == 1 ]] || { cat "$out.check" >&2; fail "job-check exited $rc on $run, expected red (1)"; }
  grep -qF "$verdict: the review did not complete cleanly" "$out.check" \
    || { cat "$out.check" >&2; fail "job-check did not name $verdict as the reason for red"; }
  # A reader that turned the run green is the defect this whole rule exists for.
  ! grep -qF 'JOB-CHECK: green' "$out.check" \
    || { cat "$out.check" >&2; fail "job-check reported $run as green"; }
}
clean_worktree() {
  git -C "$WORKTREE" checkout -q -- . 2>/dev/null || :
  rm -f -- "$WORKTREE/untracked.txt"
}

# --- the account the reviewer runs on ---------------------------------------

# A Volker implementation is reviewed on github2.
check_other_account_for_volker() {
  local rc=0
  launch rev-from-volker none --implementer-run impl-volker || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-from-volker.launch.log" >&2
    fail "a clean review of a Volker implementation exited $rc"
  fi
  [[ $(cat "$RUNS/rev-from-volker.route") == deepseek-pi-github2 ]] \
    || fail 'a Volker implementation was not reviewed on github2'
  argv_has '--model opendesign_github2/' 'the reviewer model comes from the other account provider'
  argv_has '--thinking max' 'the reviewer keeps the thinking level its local environment file names'
  [[ $(done_line rev-from-volker) == 'EXIT=0 OUTCOME=SUCCESS' ]] \
    || fail 'a clean review with its report is not SUCCESS'
  contains "$REPORTS/rev-from-volker.md" 'Completed the fixture task.' \
    'the report is the reviewer final message, saved by the launcher'
  [[ -f $REPORTS/rev-from-volker.md ]] || fail 'the review report is present'
  lacks "$RUNS/rev-from-volker.done" REVIEW-MODIFIED-TREE 'a clean review does not flag the tree'
}

# A github2 implementation is reviewed on volker.
check_other_account_for_github2() {
  local rc=0
  launch rev-from-github2 none --implementer-run impl-github2 || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-from-github2.launch.log" >&2
    fail "a clean review of a github2 implementation exited $rc"
  fi
  [[ $(cat "$RUNS/rev-from-github2.route") == deepseek-pi-volker ]] \
    || fail 'a github2 implementation was not reviewed on volker'
  argv_has '--model opendesign_volker/' 'the reviewer model comes from the Volker provider'
}

# M2: pi-review.sh sets only PI_ROUTE and PI_REPORT -- it names NO thinking
# level -- so a review whose controller.local.env names none runs at the
# committed default thinking level (`high` today, the same as an implementer;
# rule of 2026-11-29, P-plat-CTX item 2). The shared fixture pins
# PI_THINKING="max", which would hide this, so this case swaps the file out and
# restores it afterwards.
#
# The expectation is READ from the launcher's own `.env.controller` rather than
# pinned as a literal: `high` is a shipped default, and a case about precedence
# must not turn red when estate policy moves a default that has nothing to do
# with the mechanism it tests (AGC-57: the AGC-50 transport flip did exactly
# that to two other files).
REVIEW_DIR=$(cd -- "$(dirname -- "$SRC")" && pwd -P)
COMMITTED_THINKING=$(awk -F= '$1 == "PI_THINKING" { print substr($0, length("PI_THINKING") + 2); exit }' "$REVIEW_DIR/.env.controller")
[[ -n $COMMITTED_THINKING ]] || fail "$REVIEW_DIR/.env.controller does not name PI_THINKING"
check_default_thinking_without_local_env() {
  local env_file=$CONTROLLER_ROOT/controller.local.env saved=$ROOT/controller.local.env.saved rc=0
  cp -- "$env_file" "$saved"
  cat > "$env_file" <<'ENV'
PI_ROUTE="deepseek-pi"
PI_MODEL="deepseek-v4.1-flash-eco-1214"
PI_SESSION_DIR="$HOME/.pi/agent/sessions"
ENV
  launch rev-default-thinking none --implementer-run impl-volker || rc=$?
  cp -- "$saved" "$env_file"
  if (( rc != 0 )); then
    cat "$ROOT/rev-default-thinking.launch.log" >&2
    fail "a review without a local PI_THINKING exited $rc"
  fi
  argv_has "--thinking $COMMITTED_THINKING" 'a review with no local PI_THINKING runs at the committed default thinking level'
  # argv_has() reports failure by calling fail, which exits the run, so it can
  # never be negated with `!`: a matching argv must be checked directly here.
  [[ $COMMITTED_THINKING == max || $(last_argv) != *'--thinking max'* ]] \
    || fail "a review with no local PI_THINKING still runs at max (argv: $(last_argv))"
}

# An automatic implementer route records the account only on its session
# thread; the reviewer must still land on the other one.
check_other_account_from_thread() {
  local rc=0
  launch rev-from-thread none --implementer-run impl-thread || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-from-thread.launch.log" >&2
    fail "a review of a thread-recorded Volker run exited $rc"
  fi
  [[ $(cat "$RUNS/rev-from-thread.route") == deepseek-pi-github2 ]] \
    || fail 'a thread-recorded Volker run was not reviewed on github2'
}

# An implementer account that does not exist must refuse (exit 2) and start
# nothing: the wrapper never falls back to the implementer's own account.
check_unknown_implementer_account() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-luna none --implementer-run impl-luna || rc=$?
  (( rc == 2 )) || fail "an implementer run naming no account exited $rc, expected 2"
  contains "$ROOT/refused-luna.launch.log" 'cannot determine the Open Design account of implementer run impl-luna' \
    'the unknown implementer account is what refused the review'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with an unknown implementer account'
}

# The same refusal when the thread record exists but names no account.
check_unknown_thread_account() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-thread none --implementer-run impl-thread-unknown || rc=$?
  (( rc == 2 )) || fail "an unresolvable implementer thread exited $rc, expected 2"
  contains "$ROOT/refused-thread.launch.log" 'no Open Design account is recorded for implementer thread ghost-session' \
    'the unresolvable thread is what refused the review'
  lacks "$ROOT/refused-thread.launch.log" 'lookup failed' 'a lookup that found nothing is not reported as a failed lookup'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with an unresolvable implementer thread'
}

# --account pins the reviewer directly, without any implementer record.
check_account_pinning() {
  local rc=0
  launch rev-pinned none --account volker || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-pinned.launch.log" >&2
    fail "a clean pinned review exited $rc"
  fi
  [[ $(cat "$RUNS/rev-pinned.route") == deepseek-pi-volker ]] \
    || fail '--account did not pin the review account'
  argv_has '--model opendesign_volker/' 'the pinned account selects its provider'
}

# --- the reviewed worktree is left exactly as it was ------------------------

# A reviewer that edits a tracked file is caught, and its edit is NOT reverted.
check_modified_tracked_file() {
  local rc=0
  launch rev-write write --implementer-run impl-volker || rc=$?
  (( rc == 4 )) || fail "a reviewer that edited a tracked file exited $rc, expected 4"
  contains "$RUNS/rev-write.done" 'REVIEW-MODIFIED-TREE' 'an edited tracked file is flagged in the completion marker'
  contains "$ROOT/rev-write.launch.log" 'REVIEW-MODIFIED-TREE' 'the flag is printed, not only recorded'
  contains "$WORKTREE/tracked.txt" 'reviewer edit' 'the wrapper did not revert the reviewer edit'
  clean_worktree
}

# An untracked file is a change too: the reviewer could leave a scratch tree.
check_modified_untracked_file() {
  local rc=0
  launch rev-untracked untracked --implementer-run impl-github2 || rc=$?
  (( rc == 4 )) || fail "a reviewer that added an untracked file exited $rc, expected 4"
  contains "$RUNS/rev-untracked.done" 'REVIEW-MODIFIED-TREE' 'an added untracked file is flagged'
  [[ -f $WORKTREE/untracked.txt ]] || fail 'the wrapper removed the untracked file itself'
  clean_worktree
}

# A reviewer that COMMITS its change leaves a clean tree, which pi-impl.sh's
# own outcome classification calls SUCCESS. Only the HEAD comparison catches it.
check_modified_head() {
  local rc=0
  launch rev-commit commit --implementer-run impl-volker || rc=$?
  (( rc == 4 )) || fail "a reviewer that committed exited $rc, expected 4"
  [[ $(done_line rev-commit) == 'EXIT=0 OUTCOME=SUCCESS' ]] \
    || fail 'the fixture did not reproduce a reviewer commit that pi-impl.sh calls SUCCESS'
  contains "$RUNS/rev-commit.done" 'REVIEW-MODIFIED-TREE' 'a reviewer commit is flagged in the completion marker'
  contains "$ROOT/rev-commit.launch.log" 'HEAD' 'the printed flag names the moved HEAD'
}


# A pre-existing dirty change is not charged to the reviewer: the comparison
# is against the tree's OWN before-state, so only a difference is flagged.
# pi-impl.sh still reports OUTCOME=UNCOMMITTED, which is pi-impl's word about
# the worktree and not about who changed it.
check_dirty_before_state_allowed() {
  local rc=0
  printf 'pre-existing change\n' >> "$WORKTREE/tracked.txt"
  launch rev-dirty none --implementer-run impl-volker || rc=$?
  (( rc == 0 )) || fail "a review over a pre-existing dirty tree exited $rc, expected 0"
  [[ $(done_line rev-dirty) == 'EXIT=0 OUTCOME=UNCOMMITTED' ]] \
    || fail "a review over a dirty tree did not keep pi-impl's UNCOMMITTED word"
  lacks "$RUNS/rev-dirty.done" REVIEW-MODIFIED-TREE 'a pre-existing change was charged to the reviewer'
  clean_worktree
}

# A worktree whose BEFORE-state cannot be read is refused before pi starts.
check_unreadable_before_state_refused() {
  local shim=$ROOT/git-shim real_git before rc=0
  real_git=$(command -v git)
  mkdir -p "$shim"
  cat > "$shim/git" <<SH
#!/usr/bin/env bash
for a in "\$@"; do [[ \$a == status ]] && exit 128; done
exec $real_git "\$@"
SH
  chmod +x "$shim/git"
  before=$(pi_invocations)
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-unreadable --report "$REPORTS/rev-unreadable.md" \
    --account volker > "$ROOT/rev-unreadable.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "an unreadable before-state exited $rc, expected 2"
  contains "$ROOT/rev-unreadable.launch.log" 'cannot record the worktree state before the review' \
    'the unreadable before-state is what refused the review'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started without a readable before-state'
}

# --- refusals ---------------------------------------------------------------

# A report path inside the reviewed worktree cannot be proven unused.
check_report_inside_worktree() {
  local before rc=0
  before=$(pi_invocations)
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-inside --report "$WORKTREE/review.md" --account volker \
    > "$ROOT/rev-inside.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a report inside the worktree exited $rc, expected 2"
  contains "$ROOT/rev-inside.launch.log" 'report path is inside the reviewed worktree' \
    'the in-worktree report path is what refused the review'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with its report inside the worktree'
}

check_account_and_implementer_conflict() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-both none --implementer-run impl-volker --account volker || rc=$?
  (( rc == 2 )) || fail "both account selectors exited $rc, expected 2"
  contains "$ROOT/refused-both.launch.log" 'not both' 'two account selectors are refused'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with two account selectors'
}

check_account_required() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-none none || rc=$?
  (( rc == 2 )) || fail "a missing account selector exited $rc, expected 2"
  contains "$ROOT/refused-none.launch.log" 'give one of --implementer-run' 'a missing selector is refused'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started without an account selector'
}

check_unknown_account_value() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-account none --account luna || rc=$?
  (( rc == 2 )) || fail "an unknown account value exited $rc, expected 2"
  contains "$ROOT/refused-account.launch.log" 'unknown account: luna' 'an unknown account value is refused'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with an unknown account value'
}

check_report_required() {
  local before rc=0
  before=$(pi_invocations)
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    "$SRC" "$WORKTREE" "$PROMPT" rev-no-report-path --account volker \
    > "$ROOT/rev-no-report-path.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a review without --report exited $rc, expected 2"
  contains "$ROOT/rev-no-report-path.launch.log" 'usage: ' 'a review must name its report path'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started without a report path'
}

# --- the read-only tool set -------------------------------------------------

argv0_elements() {
  # One argv element per NUL record; an unset log means pi never ran.
  [[ -s $PI_ARGV_LOG0 ]] || fail "pi never ran (no argv log at $PI_ARGV_LOG0)"
  mapfile -d '' -t ARGV0 < "$PI_ARGV_LOG0"
}
assert_review_argv0() {
  local i model thinking session_dir prompt_arg
  # `--no-extensions --no-mcp` only: the tool narrowing is REVERSED (AGC-10,
  # operator 2026-12-13), so a review carries the implementer tool set and the
  # read-only rule lives in the appended paragraph, not in the argv.
  local -a permitted_review=(--no-extensions --no-mcp) expected=()
  argv0_elements
  if (( ${#ARGV0[@]} != 13 )); then
    fail "review argv has ${#ARGV0[@]} elements, expected 13 (${ARGV0[*]})"
  fi
  for i in "${ARGV0[@]}"; do
    [[ $i != --tools && $i != 'read,grep,find,ls' ]] \
      || fail "review argv narrows pi's tools again ($i); a role is a prompt, not a sandbox"
  done
  [[ ${ARGV0[0]} == -p && ${ARGV0[1]} == --mode && ${ARGV0[2]} == json && ${ARGV0[3]} == --model \
    && ${ARGV0[5]} == --thinking && ${ARGV0[7]} == --session-dir && ${ARGV0[11]} == -- ]] \
    || fail "review argv base or prompt separator is not in the permitted position (${ARGV0[*]})"
  model=${ARGV0[4]}
  thinking=${ARGV0[6]}
  session_dir=${ARGV0[8]}
  prompt_arg=${ARGV0[12]}
  expected=(-p --mode json --model "$model" --thinking "$thinking" --session-dir "$session_dir" \
    "${permitted_review[@]}" -- "$prompt_arg")
  if (( ${#ARGV0[@]} != ${#expected[@]} )); then
    fail "review argv has an unexpected element (${ARGV0[*]})"
  fi
  for (( i = 0; i < ${#expected[@]}; i++ )); do
    [[ ${ARGV0[i]} == "${expected[i]}" ]] \
      || fail "review argv element $i is not permitted (${ARGV0[i]})"
  done
}

# A review used to launch with `--tools read,grep,find,ls`. That narrowing is
# REVERSED (AGC-10, operator 2026-12-13: a role is a prompt, never a sandbox),
# so what this case now witnesses is the ABSENCE of it: the reviewer gets
# pi's own tool set, and the argv carries only the extension switches.
check_read_only_tool_set() {
  local rc=0
  launch rev-toolset none --implementer-run impl-volker || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-toolset.launch.log" >&2
    fail "a review launch exited $rc"
  fi
  assert_review_argv0
  # The rule is still a rule -- it just lives in the prompt now, and this is the
  # witness that the prompt carries it.
  contains "$PI_PROMPT_LOG" 'You may fix small things yourself' \
    'the review prompt states the write authority the operator granted'
  contains "$PI_PROMPT_LOG" 'You may run things' \
    'the review prompt grants the execution the retired ban forbade'
}

# The launcher no longer exports a tool list: it sets pi-impl.sh's REVIEW mode
# and lets the wrapper own the argv. A caller's own PI_EXTRA_ARGS therefore
# cannot widen the review -- review mode refuses a seam that adds anything, so
# the launcher clears it. This case stays load-bearing AFTER the reversal: the
# reviewer now has a real tool set, so a caller-injected `--tools` is the thing
# that must still not arrive.
check_caller_extra_args_replaced() {
  local rc=0
  local PI_EXTRA_ARGS_TEST=$'--tools\nbash,read'
  launch rev-extrawide none --implementer-run impl-github2 || rc=$?
  if (( rc != 0 )); then
    cat "$ROOT/rev-extrawide.launch.log" >&2
    fail "a review whose caller set PI_EXTRA_ARGS exited $rc"
  fi
  assert_review_argv0
  contains "$ROOT/rev-extrawide.launch.log" 'run mode review' \
    'the review is launched in pi-impl.sh review mode, which owns the argv'
  [[ $(cat "$RUNS/rev-extrawide.mode") == review ]] \
    || fail 'a review launch did not record its mode beside the implementer records'
}

# pi-impl.sh refuses the launch contract it owns, before it claims the name.
check_extra_args_cannot_override_contract() {
  local before rc=0
  before=$(pi_invocations)
  PI_EXTRA_ARGS=$'--model\nluna/x' env PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 PI_ROUTE=deepseek-pi-volker \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SCRIPT_DIR/../pi-impl.sh" "$WORKTREE" "$PROMPT" rev-contract \
    > "$ROOT/rev-contract.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "PI_EXTRA_ARGS naming --model exited $rc, expected pi-impl's 2"
  contains "$ROOT/rev-contract.launch.log" "PI_EXTRA_ARGS may not set '--model'" \
    'pi-impl refuses an extra argument that would replace its own model'
  [[ $(pi_invocations) == "$before" ]] || fail 'a launch ran with a replaced model argument'
}

# L2: a non-empty PI_EXTRA_ARGS must be visible in the run's own log. It can
# arrive from the invoking caller (pi-review.sh) or, unnoticed, from a host's
# controller.local.env, which lib.sh sources with `set -a`: an implementer that
# silently lost `edit`/`write` would fail mid-task with no loud error.
check_extra_args_announced() {
  local rc=0 tree=$ROOT/announce-tree
  # An implementer launch preflights the namespace wrapper beside the launcher,
  # and the gate image has no bubblewrap: run a copy whose wrapper is a stub.
  rm -rf -- "$tree"; mkdir -p "$tree"
  ln -s "$(cd -- "$SCRIPT_DIR/.." && pwd -P)"/* "$tree"/
  ln -s "$(cd -- "$SCRIPT_DIR/.." && pwd -P)/.env.controller" "$tree/.env.controller"
  rm -f -- "$tree/pi-pidns-bash"
  printf '#!/usr/bin/env bash\nexit 0\n' > "$tree/pi-pidns-bash"
  chmod 0755 "$tree/pi-pidns-bash"
  PI_EXTRA_ARGS=$'--tools\nread,grep,find,ls' env PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" \
    CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 PI_ROUTE=deepseek-pi-volker \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$tree/pi-impl.sh" "$WORKTREE" "$PROMPT" rev-announce \
    > "$ROOT/rev-announce.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 0 )) || fail "a launch with a two-element PI_EXTRA_ARGS exited $rc"
  contains "$ROOT/rev-announce.launch.log" 'PI_EXTRA_ARGS adds 2 pi argument(s)' \
    'the seam is announced with its argument count'
  contains "$ROOT/rev-announce.launch.log" 'not the plain implementer argv' \
    'the announcement says this launch is not the plain implementer argv'
}


# A review that runs past its wall budget is STOPPED and marked REVIEW-BUDGET.
check_budget_wall_time() {
  local rc=0
  PI_REVIEW_MAX_SECONDS_TEST=1 PI_REVIEW_POLL_SECONDS_TEST=1 FAKE_PI_SLOW_SECONDS_TEST=10 \
    launch rev-budget-wall slow --account volker || rc=$?
  (( rc == 5 )) || fail "a review over its wall budget exited $rc, expected 5"
  contains "$ROOT/rev-budget-wall.launch.log" 'REVIEW-BUDGET' 'the budget stop is printed'
  contains "$ROOT/rev-budget-wall.launch.log" 'wall time' 'the msg names wall time as the reason'
  contains "$RUNS/rev-budget-wall.done" 'REVIEW-BUDGET' 'the run is marked REVIEW-BUDGET'
  [[ ! -e $REPORTS/rev-budget-wall.md ]] || fail 'a stopped review wrote a report'
}

# A stream that grows past its byte budget is the 3 GB echo loop shape.
check_budget_stream_bytes() {
  local rc=0
  PI_REVIEW_MAX_STREAM_BYTES_TEST=1000 PI_REVIEW_POLL_SECONDS_TEST=1 \
    FAKE_PI_BURST_BYTES=20000 FAKE_PI_BURST_TARGET="$RUNS/rev-budget-stream.jsonl" \
    FAKE_PI_SLOW_SECONDS_TEST=10 launch rev-budget-stream slow --implementer-run impl-volker || rc=$?
  (( rc == 5 )) || fail "a review over its stream budget exited $rc, expected 5"
  contains "$RUNS/rev-budget-stream.done" 'REVIEW-BUDGET' 'the run is marked REVIEW-BUDGET'
  contains "$ROOT/rev-budget-stream.launch.log" 'over budget (stream ' 'the message names the stream size'
}

# A malformed budget value is a refusal, not an invented default.
check_budget_value_refused() {
  local before rc=0
  before=$(pi_invocations)
  PI_REVIEW_MAX_SECONDS_TEST=soon launch rev-budget-bad none --account volker || rc=$?
  (( rc == 2 )) || fail "a non-integer budget exited $rc, expected 2"
  contains "$ROOT/rev-budget-bad.launch.log" 'PI_REVIEW_MAX_SECONDS must be a non-negative integer' \
    'a non-integer budget is refused'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with a malformed budget'
}

# The default wall-clock budget is what an ordinary caller gets when it sets
# nothing. It was 1800 s, which stopped real max-effort reviews; the value is
# asserted from the script's own default, not from a test-side mirror.
check_budget_default_wall() {
  local rc=0
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-budget-default --report "$REPORTS/rev-budget-default.md" \
    --account volker > "$ROOT/rev-budget-default.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 0 )) || fail "a pinned review exited $rc"
  contains "$ROOT/rev-budget-default.launch.log" 'wall=7200s' \
    'the wall-clock budget defaults to 7200 s and is printed at launch'
  [[ -e $REPORTS/rev-budget-default.md ]] || fail 'the default-budget review wrote no report'
}

# --- a stale report ----------------------------------------------------------

# A retried review reuses its report path; the reviewer cannot rewrite the file,
# so an existing one would certify a run that produced nothing.
check_stale_report_refused() {
  local before rc=0
  printf 'previous run report\n' > "$REPORTS/rev-stale.md"
  before=$(pi_invocations)
  launch rev-stale none --account volker || rc=$?
  (( rc == 2 )) || fail "a review over an existing report exited $rc, expected 2"
  contains "$ROOT/rev-stale.launch.log" 'the review report already exists' \
    'an existing report path is what refused the review'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started over an existing report'
  [[ $(cat "$REPORTS/rev-stale.md") == 'previous run report' ]] || fail 'the stale report was overwritten'
  rm -f -- "$REPORTS/rev-stale.md"
}

# --- worktree-scoped state classes ------------------------------------------

# The comparison legs the wrapper reports, read from its one flag line only. The
# run name appears elsewhere in the launch log, so a substring search of the
# whole log can match when the leg under test never fired.
changed_legs() {
  local line
  line=$(grep '^REVIEW-MODIFIED-TREE: ' "$ROOT/$1.launch.log" || :)
  [[ $line == 'REVIEW-MODIFIED-TREE: '*' (pi-impl exit '* ]] || return 0
  line=${line#REVIEW-MODIFIED-TREE: }
  printf '%s' "${line%% (pi-impl exit *}"
}
assert_changed_leg() {
  local legs
  legs=$(changed_legs "$1")
  [[ ", $legs, " == *", $2, "* ]] || fail "$3 (reported legs: ${legs:-<none>})"
}

# A branch switch at the SAME commit moves no sha, no status and no diff.
check_modified_head_branch() {
  local rc=0
  launch rev-switch switch --implementer-run impl-volker || rc=$?
  (( rc == 4 )) || fail "a reviewer that switched branch exited $rc, expected 4"
  contains "$RUNS/rev-switch.done" 'REVIEW-MODIFIED-TREE' 'a branch switch is flagged'
  assert_changed_leg rev-switch head-branch 'the printed flag names the symbolic HEAD'
  git -C "$WORKTREE" switch -q "$ORIGINAL_BRANCH" || :
  git -C "$WORKTREE" branch -qD reviewer-scratch 2>/dev/null || :
}

# `update-index --assume-unchanged` hides a tracked edit from status AND diff.
check_modified_index_flags() {
  local rc=0
  launch rev-index assume-unchanged --implementer-run impl-github2 || rc=$?
  (( rc == 4 )) || fail "a reviewer that hid an edit behind an index flag exited $rc, expected 4"
  contains "$RUNS/rev-index.done" 'REVIEW-MODIFIED-TREE' 'an index flag is flagged'
  assert_changed_leg rev-index index-flags 'the printed flag names the index entry flags'
  git -C "$WORKTREE" update-index --no-assume-unchanged -- tracked.txt 2>/dev/null || :
  git -C "$WORKTREE" update-index --really-refresh -q 2>/dev/null || :
  clean_worktree
}

# `info/exclude` is the other way to hide a new file from status.
check_modified_exclude() {
  local rc=0
  launch rev-exclude exclude --implementer-run impl-volker || rc=$?
  (( rc == 4 )) || fail "a reviewer that edited info/exclude exited $rc, expected 4"
  contains "$RUNS/rev-exclude.done" 'REVIEW-MODIFIED-TREE' 'an exclude change is flagged'
  assert_changed_leg rev-exclude exclude 'the printed flag names the exclude file'
  cp -- "$ROOT/exclude.orig" "$WORKTREE/.git/info/exclude"
}

# An edit to a file that was ALREADY untracked leaves the status line identical.
check_modified_untracked_content() {
  local rc=0 FAKE_PI_UNTRACKED_TEST=$WORKTREE/leftover.txt
  printf 'implementer leftover\n' > "$WORKTREE/leftover.txt"
  launch rev-untracked-content untracked-content --implementer-run impl-github2 || rc=$?
  (( rc == 4 )) || fail "a reviewer that edited a pre-existing untracked file exited $rc, expected 4"
  contains "$RUNS/rev-untracked-content.done" 'REVIEW-MODIFIED-TREE' 'an untracked content change is flagged'
  [[ $(cat "$WORKTREE/leftover.txt") == 'changed after launch' ]] \
    || fail 'the fake reviewer did not edit the pre-existing untracked file'
  [[ $(changed_legs rev-untracked-content) == untracked-content ]] \
    || fail "an edit to a pre-existing untracked file must be reported by the content leg alone (reported: $(changed_legs rev-untracked-content))"
  rm -f -- "$WORKTREE/leftover.txt"
  clean_worktree
}

# The diff leg on its own: a further edit to an ALREADY dirty tracked file keeps
# the same ` M` status line and only the diff hash changes.
check_modified_diff_of_dirty_file() {
  local rc=0
  printf 'pre-existing change\n' >> "$WORKTREE/tracked.txt"
  launch rev-dirty-diff write --implementer-run impl-volker || rc=$?
  (( rc == 4 )) || fail "a reviewer that edited an already-dirty file exited $rc, expected 4"
  contains "$RUNS/rev-dirty-diff.done" 'REVIEW-MODIFIED-TREE' 'a further edit to a dirty file is flagged'
  assert_changed_leg rev-dirty-diff diff 'the printed flag names the diff'
  clean_worktree
}


# `-uall`: a second file inside an ALREADY-untracked DIRECTORY leaves the plain
# porcelain line `?? scratch/` unchanged, so the STATUS leg needs the deep form.
# The flag names status specifically: without `-uall` only the untracked-content
# hash would differ and the message would not say "status".
check_untracked_in_untracked_dir() {
  local rc=0
  mkdir -p "$WORKTREE/scratch"
  printf 'first file\n' > "$WORKTREE/scratch/first.txt"
  launch rev-uall untracked-in-dir --implementer-run impl-github2 || rc=$?
  (( rc == 4 )) || fail "a file added inside an untracked directory exited $rc, expected 4"
  contains "$RUNS/rev-uall.done" 'REVIEW-MODIFIED-TREE' 'a deep untracked addition is flagged'
  assert_changed_leg rev-uall status 'the printed flag names the status comparison (-uall)'
  rm -rf -- "$WORKTREE/scratch"
  clean_worktree
}

# A worktree whose AFTER-state cannot be read cannot be certified: the flag is
# written with the reason, not a silent pass.
check_unreadable_after_state_flagged() {
  local shim=$ROOT/git-after real_git counter=$ROOT/git-after.count rc=0
  real_git=$(command -v git)
  mkdir -p "$shim"
  # status call 1 is the before-state, 2 is pi-impl's own classification, 3 is the
  # after-state: failing from the third on models a tree that stopped answering.
  cat > "$shim/git" <<SH
#!/usr/bin/env bash
is_status=0
for a in "\$@"; do [[ \$a == status ]] && is_status=1; done
if (( is_status == 1 )); then
  n=\$(( \$(cat "$counter" 2>/dev/null || printf 0) + 1 ))
  printf '%s' "\$n" > "$counter"
  (( n >= 3 )) && exit 1
fi
exec $real_git "\$@"
SH
  chmod +x "$shim/git"
  rm -f -- "$counter"
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-after-unreadable --report "$REPORTS/rev-after-unreadable.md" \
    --account volker > "$ROOT/rev-after-unreadable.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 4 )) || fail "an unreadable after-state exited $rc, expected 4"
  contains "$ROOT/rev-after-unreadable.launch.log" 'can no longer be read' \
    'an unreadable after-state is flagged with its reason'
  contains "$RUNS/rev-after-unreadable.done" 'REVIEW-MODIFIED-TREE' \
    'an unreadable after-state writes the flag, not a pass'
  rm -f -- "$counter"
}

# --- a foreign completion marker --------------------------------------------

# A refused launch must not append its verdict to an earlier run's marker. The
# launch is refused by pi-impl (the name already has evidence) and the tree
# changes in the same window (a git shim reports a status change on the third
# `status` call, which is the after-state read).
check_foreign_marker_refused() {
  local shim=$ROOT/git-foreign real_git counter=$ROOT/git-foreign.count rc=0
  real_git=$(command -v git)
  mkdir -p "$shim"
  cat > "$shim/git" <<SH
#!/usr/bin/env bash
is_status=0
for a in "\$@"; do [[ \$a == status ]] && is_status=1; done
if (( is_status == 1 )); then
  n=\$(( \$(cat "$counter" 2>/dev/null || printf 0) + 1 ))
  printf '%s' "\$n" > "$counter"
  $real_git "\$@"
  (( n >= 3 )) && printf ' M tracked.txt\n'
  exit 0
fi
exec $real_git "\$@"
SH
  chmod +x "$shim/git"
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/rev-foreign.done"
  rm -f -- "$counter"
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-foreign --report "$REPORTS/rev-foreign.md" \
    --account volker > "$ROOT/rev-foreign.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a refused launch over a foreign marker exited $rc, expected 2"
  contains "$ROOT/rev-foreign.launch.log" 'the review did not start' \
    'the refusal says the review never started'
  [[ $(cat "$RUNS/rev-foreign.done") == 'EXIT=0 OUTCOME=SUCCESS' ]] \
    || fail 'a refused launch appended its verdict to another run marker'
  rm -f -- "$RUNS/rev-foreign.done" "$counter"
}

# An unresolvable report path is refused instead of compared in its raw spelling:
# the old fallback compared the unresolved string, so a symlinked or bound alias
# could slip a report inside the worktree.
check_unresolvable_report_path_refused() {
  local shim=$ROOT/realpath-shim real_realpath before rc=0
  real_realpath=$(command -v realpath)
  mkdir -p "$shim"
  # `realpath -m` effectively never fails on its own, so the refusal branch is
  # pinned through the only seam that reaches it: a realpath that FAILS for the
  # report path only (the worktree and prompt are resolved with -e earlier).
  cat > "$shim/realpath" <<SH
#!/usr/bin/env bash
for a in "\$@"; do [[ \$a == -m ]] && exit 1; done
exec $real_realpath "\$@"
SH
  chmod +x "$shim/realpath"
  before=$(pi_invocations)
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    "$SRC" "$WORKTREE" "$PROMPT" rev-unresolvable --report "$REPORTS/rev-unresolvable.md" \
    --account volker > "$ROOT/rev-unresolvable.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "an unresolvable report path exited $rc, expected 2"
  contains "$ROOT/rev-unresolvable.launch.log" 'cannot resolve the review report path' \
    'an unresolvable report path is refused instead of compared in its raw spelling'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with an unresolvable report path'
}

# M1: a review pi-impl classified as CONTEXT-FULL still carries text (pi writes a
# partial message for stopReason=length), and pi-impl exits 0. Persisting that
# text would certify a review that was cut off mid-way.
check_length_cutoff_not_persisted() {
  local rc=0
  FAKE_PI_STREAM_TEST="$SCRIPT_DIR/fixtures/pi-length.jsonl" \
    launch rev-lengthcut none --account volker || rc=$?
  (( rc == 6 )) || fail "a context-full review exited $rc, expected 6 (REVIEW-NOT-SETTLED)"
  [[ $(done_line rev-lengthcut) == 'EXIT=0 OUTCOME=CONTEXT-FULL' ]] \
    || fail 'the fixture did not reproduce a zero-exit CONTEXT-FULL run'
  contains "$RUNS/rev-lengthcut.done" 'REVIEW-NOT-SETTLED' 'a cut-off review is marked in its marker'
  contains "$ROOT/rev-lengthcut.launch.log" 'CONTEXT-FULL' 'the message names the outcome class'
  [[ ! -e $REPORTS/rev-lengthcut.md ]] || fail 'a cut-off review persisted its partial text as the report'
}

# The same rule for the other non-success classes a zero pi exit can carry. A
# USAGE-LIMIT was previously reported as REVIEW-NO-REPORT, hiding "the review
# account is out of balance".
check_non_success_classes_not_persisted() {
  local rc=0
  FAKE_PI_STREAM_TEST="$SCRIPT_DIR/fixtures/pi-402.jsonl" \
    launch rev-usage-limit none --account volker || rc=$?
  (( rc == 6 )) || fail "a usage-limited review exited $rc, expected 6 (REVIEW-NOT-SETTLED)"
  contains "$RUNS/rev-usage-limit.done" 'OUTCOME=USAGE-LIMIT' 'the usage limit class is recorded'
  contains "$ROOT/rev-usage-limit.launch.log" 'REVIEW-NOT-SETTLED' 'a usage-limited review is not reported as a missing report'
  lacks "$ROOT/rev-usage-limit.launch.log" 'REVIEW-NO-REPORT' 'a usage limit is not folded into the empty-message verdict'
  [[ ! -e $REPORTS/rev-usage-limit.md ]] || fail 'a usage-limited review wrote a report'
}

# M2: material is per run name. A retry with the same name must refuse before
# rewriting the earlier invocation's before-state; that evidence must survive
# byte for byte.
check_earlier_material_not_rewritten() {
  local rc=0 before_sha
  launch rev-material none --account volker || rc=$?
  (( rc == 0 )) || fail "the first review of a name exited $rc"
  before_sha=$(git hash-object -- "$RUNS/rev-material.review-d/before-state.txt")
  # A retry of the same RUN NAME with a fresh report path must be refused by
  # the wrapper's existing-material check before it rewrites that before-state.
  rc=0
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-material --report "$REPORTS/rev-material-retry.md" \
    --account volker > "$ROOT/rev-material-retry.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a retry over an earlier review's material exited $rc, expected 2"
  contains "$ROOT/rev-material-retry.launch.log" 'an earlier review of this name already recorded its before-state' \
    'the earlier before-state is what refused the retry'
  [[ $(git hash-object -- "$RUNS/rev-material.review-d/before-state.txt") == "$before_sha" ]] \
    || fail 'a refused retry rewrote the earlier review before-state'
  [[ ! -e $REPORTS/rev-material-retry.md ]] || fail 'a refused retry wrote a report'
}

# The malformed-budget refusal must come BEFORE the material is rendered: it
# used to run after `prepare_review_material`, so a `PI_REVIEW_MAX_SECONDS=soon`
# typo wrote a fresh `<run>.review-d/before-state.txt` and then refused -- leaving
# evidence of a launch that never happened.
check_budget_refusal_before_material() {
  local before rc=0
  before=$(pi_invocations)
  PI_REVIEW_MAX_SECONDS_TEST=soon launch rev-budget-order none --account volker || rc=$?
  (( rc == 2 )) || fail "a malformed budget exited $rc, expected 2"
  contains "$ROOT/rev-budget-order.launch.log" 'PI_REVIEW_MAX_SECONDS must be a non-negative integer' \
    'the malformed value is what refused'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with a malformed budget'
  [[ ! -e $RUNS/rev-budget-order.review-d/before-state.txt ]] \
    || fail 'the malformed-budget refusal rendered a before-state before refusing'
}

# M3: the process-group ownership is VERIFIED before a group signal is used,
# and the form actually used is printed with the pgid that was read. A ps shim
# reports the launch's pgid as something other than the launch pid, so only the
# pid-only fallback is reachable -- the old code signalled the group, hit ESRCH,
# swallowed it with `|| true`, and claimed a group stop it never made.
#
# The M3 branch that cannot be constructed portably (a launch NOT confirmed
# stopped after TERM+KILL+waits must be reported and not waited on -- a KILL to
# a child this wrapper owns always works here) is a documented safety valve in
# the script and the README; this suite does not certify it.
check_budget_stop_verifies_group() {
  local rc=0 shim=$ROOT/ps-pgid-shim real_ps
  real_ps=$(command -v ps)
  mkdir -p "$shim"
  cat > "$shim/ps" <<SH
#!/usr/bin/env bash
for a in "\$@"; do
  case \$a in
    pgid=*) printf '1\\n'; exit 0 ;;
  esac
done
exec $real_ps "\$@"
SH
  chmod +x "$shim/ps"
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_ACTION=slow \
    FAKE_PI_SLOW_SECONDS=3 PI_REVIEW_MAX_SECONDS=1 PI_REVIEW_POLL_SECONDS=1 \
    PI_REVIEW_KILL_WAIT_SECONDS=1 \
    "$SRC" "$WORKTREE" "$PROMPT" rev-pgid --report "$REPORTS/rev-pgid.md" --account volker \
    > "$ROOT/rev-pgid.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 5 )) || fail "a budget stop over a non-leader launch exited $rc, expected 5"
  contains "$ROOT/rev-pgid.launch.log" 'to the launch pid alone' \
    'the log says which form was used, because the launch is not its own group leader'
  contains "$ROOT/rev-pgid.launch.log" 'pgid=1' 'the log names the pgid it actually read'
  lacks "$ROOT/rev-pgid.launch.log" 'to the launch process group' \
    'the group form is not claimed when the pgid was not verified'
  contains "$RUNS/rev-pgid.done" 'REVIEW-BUDGET' 'the run is still marked REVIEW-BUDGET'
  contains "$RUNS/rev-pgid.done" 'REVIEW-BUDGET-STOP=pid' \
    'the marker records the pid-only stop, whose reviewer may still be running'
  marker_stop_form "$(cat "$RUNS/rev-pgid.done")" "$(cat "$ROOT/rev-pgid.launch.log")"
  # No elapsed bound here: whether the launch's bash exits on TERM before its
  # foreground child is not the wrapper's behaviour to assert. The deterministic
  # facts are which signal form was used, that the run is marked, and that no
  # report was written -- the old group-only path claimed the group form.
  [[ ! -e $REPORTS/rev-pgid.md ]] || fail 'a stopped review wrote a report'
}

# L5: the check and the write use the SAME (resolved) path. This is the
# CONTAINMENT case: a symlink at the report path pointing INSIDE the reviewed
# worktree is resolved first, so the containment refusal (which reasons about
# the resolved path) stops it. The re-check's own leg -- a path that appears
# AFTER the checks -- is a different branch and is pinned by
# check_report_appeared_before_write below.
check_report_symlink_inside_worktree_refused() {
  local before rc=0
  ln -s "$WORKTREE/planted-review.md" "$REPORTS/rev-symlink.md"
  before=$(pi_invocations)
  launch rev-symlink none --account volker || rc=$?
  (( rc == 2 )) || fail "a report symlinked into the worktree exited $rc, expected 2"
  contains "$ROOT/rev-symlink.launch.log" 'report path is inside the reviewed worktree' \
    'the resolved target, not the raw spelling, is what the containment check compared'
  contains "$ROOT/rev-symlink.launch.log" "$WORKTREE/planted-review.md" \
    'the refusal names the resolved target'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started with its report symlinked into the worktree'
  [[ ! -e $WORKTREE/planted-review.md ]] || fail 'the report was written through a symlink into the worktree'
  rm -f -- "$REPORTS/rev-symlink.md"
}

# The reviewer has no write tool: the launcher saves its final message.
check_report_from_final_message() {
  local rc=0
  launch rev-final none --implementer-run impl-github2 || rc=$?
  (( rc == 0 )) || fail "a clean review that wrote no report file exited $rc, expected 0"
  [[ $(done_line rev-final) == 'EXIT=0 OUTCOME=SUCCESS' ]] \
    || fail 'a clean review with text is not SUCCESS'
  contains "$REPORTS/rev-final.md" 'Completed the fixture task.' \
    'the report is the reviewer final assistant message'
  lacks "$RUNS/rev-final.done" REVIEW-MODIFIED-TREE 'a clean review does not flag the tree'
}

# A settled run whose final message carries no text leaves no review.
check_no_text_is_no_report() {
  local rc=0
  FAKE_PI_STREAM_TEST="$SCRIPT_DIR/fixtures/pi-thinking-only.jsonl" \
    launch rev-notext none --implementer-run impl-volker || rc=$?
  (( rc == 2 )) || fail "a review that said nothing exited $rc, expected 2"
  contains "$ROOT/rev-notext.launch.log" 'REVIEW-NO-REPORT' 'a review without text is REVIEW-NO-REPORT'
  contains "$RUNS/rev-notext.done" 'REVIEW-NO-REPORT' 'the marker carries the no-report verdict'
  [[ ! -e $REPORTS/rev-notext.md ]] || fail 'a review that said nothing wrote a report'
}

# L1': the re-check leg L5 introduced. The report path is free at the pre-launch
# refusal and a writer creates it DURING the run, so the only thing that can
# stop it is the re-check immediately before the `cp`. The path is outside the
# worktree, so the containment refusal cannot be what fires.
check_report_appeared_before_write() {
  local rc=0
  clean_worktree
  launch rev-racing-writer plant-report --account volker || rc=$?
  (( rc == 2 )) || fail "a report path taken mid-run exited $rc, expected 2"
  contains "$ROOT/rev-racing-writer.launch.log" 'the review report appeared before the write' \
    'the path that appeared after the checks is what refused the write'
  [[ $(cat "$REPORTS/rev-racing-writer.md") == 'planted by another writer' ]] \
    || fail 'the racing writer report was overwritten'
  # The verdict must be in the MARKER: line 1 is pi-impl's EXIT=0 OUTCOME=SUCCESS,
  # so a reader of line 1 alone certifies a review with no saved report.
  contains "$RUNS/rev-racing-writer.done" 'REVIEW-NO-REPORT' \
    'the marker carries the no-report verdict for the mid-run path'
  contains "$ROOT/rev-racing-writer.launch.log" 'REVIEW-NO-REPORT is recorded beside' \
    'the message says the marker carries the verdict'
  assert_readers_red rev-racing-writer REVIEW-NO-REPORT
}

# M1': a report write that FAILS (a read-only or full report directory) is the
# same class: exit 2 with REVIEW-NO-REPORT in the marker. Here `cp` is the step
# that fails -- a PATH shim refuses it -- which is the other of the two
# post-launch branch bodies and leaves a success-class PI_IMPL marker behind.
# The skip word must reach the third reader too. job-status is the liveness
# read a controller uses most, and an unverified review that reads there as a
# plain FINISHED EXIT=0 is exactly the silence this unit exists to close.
check_adjudication_skip_visible() {
  local out=$ROOT/rev-skip-readers
  printf 'EXIT=0 OUTCOME=SUCCESS\nADJUDICATION-SKIPPED\n' > "$RUNS/rev-skip.done"
  printf 'deepseek-pi-volker\n' > "$RUNS/rev-skip.route"
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" rev-skip > "$out.status" 2>&1 \
    || { cat "$out.status" >&2; fail 'job-status failed on an unadjudicated review'; }
  grep -qF 'rev-skip: FINISHED EXIT=0 OUTCOME=SUCCESS (not adjudicated' "$out.status" \
    || { cat "$out.status" >&2; fail 'job-status did not say the review was not adjudicated'; }
  # It is a NOTE: not a red class, and not a reason for job-check to fail the run.
  ! grep -qF 'rev-skip: FINISHED REVIEW-' "$out.status" \
    || fail 'job-status turned an unadjudicated review into a red review class'
}

# AGC-30 #4: the child's `.done` is NOT the review's completion. The child job
# wrapper writes `EXIT=0 OUTCOME=SUCCESS` the moment the reviewer settles, but
# the wrapper adjudicates only after that, so a poll taken in the window reads a
# clean finish for a review that is about to be refused. The review owner's
# receipt (`<run>.review`) is the fix, and the point of the witness is that the
# SAME marker answers DIFFERENTLY depending on whether the receipt is there --
# a check that only ran with the receipt present would pass on a tree where the
# readers never consult it at all.
check_review_receipt_window() {
  local out=$ROOT/rev-window name=rev-window
  # The owner the receipt names MUST be killed however this check ends. `fail`
  # exits the whole script, and a surviving `sleep` holds the caller's pipe open
  # so `tail` never sees EOF -- measured: an earlier draft hung a suite run this
  # way. So the owner is owned by a variable and cleaned by the EXIT trap, not by
  # the happy path alone.
  receipt_owner=''
  # shellcheck disable=SC2016 # the step is a STRING evaluated at cleanup time, not now
  add_cleanup 'if [[ -n ${receipt_owner} ]]; then kill "$receipt_owner" 2>/dev/null || true; fi'
  # The child settled and its marker reads exactly like a clean review.
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/$name.done"
  printf 'deepseek-pi-volker\n' > "$RUNS/$name.route"
  rm -f "$RUNS/$name.review"

  # 1. WITHOUT the receipt: the run is finished. This is the behaviour the
  # pre-fix tree had in the window too, so asserting it keeps the witness
  # honest -- the fix must NOT make an adjudicated review read as running.
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" > "$out.status.plain" 2>&1 \
    || { cat "$out.status.plain" >&2; fail 'job-status failed on a settled review'; }
  grep -qF "$name: FINISHED EXIT=0 OUTCOME=SUCCESS" "$out.status.plain" \
    || { cat "$out.status.plain" >&2; fail 'a review with no receipt must read as finished'; }

  # 2. WITH the receipt: NOT adjudicated, and the owner's claim is named. A
  # live owner is used deliberately -- a dead pid would be `orphaned`, and the
  # `pending` word is what a controller polls during the run.
  sleep 300 & receipt_owner=$!
  local owner=$receipt_owner ticks
  ticks=$(awk '{print $22}' "/proc/$owner/stat" 2>/dev/null || printf '')
  printf 'STATE=PENDING\nOWNER_PID=%s\nOWNER_START_TICKS=%s\nWHAT=worktree=%s head=deadbeef\n' \
    "$owner" "$ticks" "$WORKTREE" > "$RUNS/$name.review"
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" > "$out.status.pending" 2>&1 \
    || { cat "$out.status.pending" >&2; fail 'job-status failed on a review whose owner is adjudicating'; }
  grep -qF "$name: REVIEW-NOT-ADJUDICATED (the review is still running" "$out.status.pending" \
    || { cat "$out.status.pending" >&2; fail 'job-status read a pending review as finished'; }
  grep -qF 'FINISHED' "$out.status.pending" \
    && fail 'job-status still printed FINISHED while the review was un-adjudicated'

  # 3. The other two readers agree, and job-check calls it RED: a verdict nobody
  # published is not a review this checker may pass.
  # ctl-status lists a row per `.jsonl` stream, newest 20 only, so the name must
  # HAVE a stream to be listed at all (this check's first draft asserted a row
  # that was never printed, which reads identically to the bug it was hunting).
  : > "$RUNS/$name.jsonl"
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$CTL_STATUS" > "$out.status.ctl" 2>&1 \
    || { cat "$out.status.ctl" >&2; fail 'ctl-status failed on a pending review'; }
  grep -qF "$name route=deepseek-pi-volker REVIEW-NOT-ADJUDICATED" "$out.status.ctl" \
    || { cat "$out.status.ctl" >&2; fail 'ctl-status read a pending review as a settled one'; }

  local jc_rc=0
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_CHECK" "$name" "$WORKTREE" deepseek-pi-volker \
    > "$out.status.check" 2>&1 || jc_rc=$?
  (( jc_rc != 0 )) || { cat "$out.status.check" >&2; fail 'job-check passed a review nobody adjudicated'; }
  grep -qF 'REVIEW-NOT-ADJUDICATED' "$out.status.check" \
    || { cat "$out.status.check" >&2; fail 'job-check did not name the un-adjudicated review'; }

  # 4. An owner that is GONE reads as orphaned, not as still running: the receipt
  # alone must not make a dead review look alive forever.
  printf 'STATE=PENDING\nOWNER_PID=999999\nOWNER_START_TICKS=1\n' > "$RUNS/$name.review"
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" > "$out.status.orphan" 2>&1 \
    || { cat "$out.status.orphan" >&2; fail 'job-status failed on an orphaned receipt'; }
  grep -qF "$name: REVIEW-NOT-ADJUDICATED (the review owner is gone" "$out.status.orphan" \
    || { cat "$out.status.orphan" >&2; fail 'job-status did not distinguish a dead owner from a live one'; }

  kill "$owner" 2>/dev/null || true
  receipt_owner=''
  rm -f "$RUNS/$name.review" "$RUNS/$name.done" "$RUNS/$name.route" "$RUNS/$name.jsonl"
  return 0
}

check_review_material_symlink_refused_before_write() {
  local name=review-material-symlink target=$ROOT/review-material-target rc=0 before
  clean_worktree
  mkdir -p -- "$target"
  ln -s -- "$target" "$RUNS/$name.review-d" || fail 'could not create the review material symlink fixture'
  before=$(pi_invocations)
  launch "$name" none --account volker || rc=$?
  [[ -z $(find "$target" -mindepth 1 -maxdepth 1 -print -quit) ]] \
    || fail 'review material was written through the symlink into its target'
  (( rc == 2 )) || fail "a review material symlink exited $rc, expected refusal 2"
  contains "$ROOT/$name.launch.log" 'review material path is a symlink' \
    'the shared classifier refuses the material symlink before rendering'
  [[ -L $RUNS/$name.review-d ]] || fail 'the refused material symlink was replaced'
  [[ $(pi_invocations) == "$before" ]] || fail 'pi launched before the material symlink refusal'

  local linked_before=review-before-state-symlink
  mkdir -p -- "$RUNS/$linked_before.review-d"
  ln -s -- "$ROOT/no-before-state-target" "$RUNS/$linked_before.review-d/before-state.txt" \
    || fail 'could not create the dangling before-state fixture'
  rc=0
  launch "$linked_before" none --account volker || rc=$?
  (( rc == 2 )) || fail "a dangling before-state link exited $rc, expected refusal 2"
  [[ -L $RUNS/$linked_before.review-d/before-state.txt && ! -e $ROOT/no-before-state-target ]] \
    || fail 'review rendering followed a dangling before-state link'

  # THE CHILD-SYMLINK CASE (BLOCKING, measured 2026-12-16). The root-path check
  # above cannot see an entry INSIDE an accepted directory, and the renderer
  # writes with ordinary redirections, which follow a child link. A planted
  # `commits.txt` pointing at a file outside the runs directory had the render
  # truncate that file. The refusal is now "not empty": a partial render is
  # never resumed in place.
  local child_name=review-material-child-symlink sentinel=$ROOT/review-child-sentinel
  printf 'sentinel text that must survive\n' > "$sentinel"
  mkdir -p -- "$RUNS/$child_name.review-d"
  ln -s -- "$sentinel" "$RUNS/$child_name.review-d/commits.txt" \
    || fail 'could not construct the child-symlink material fixture'
  before=$(pi_invocations)
  rc=0
  launch "$child_name" none --account volker || rc=$?
  contains "$sentinel" 'sentinel text that must survive' \
    'review rendering did not write through a child symlink inside the material directory'
  (( rc == 2 )) || fail "a non-empty material directory exited $rc, expected refusal 2"
  contains "$ROOT/$child_name.launch.log" 'review material directory is not empty' \
    'the wrapper refuses a non-empty pre-existing material directory'
  [[ $(pi_invocations) == "$before" ]] || fail 'pi launched despite a non-empty material directory'
}

check_review_material_and_receipt_are_distinct() {
  local name=review-paths-distinct material=$RUNS/review-paths-distinct.review-d
  clean_worktree
  if ! launch "$name" assert-review-paths --account volker; then
    cat "$ROOT/$name.launch.log" >&2
    fail 'the fake pi did not observe review material and receipt together'
  fi
  [[ -d $material && -f $material/before-state.txt ]] \
    || fail 'the review material directory was not rendered at .review-d'
  contains "$ROOT/$name.paths" 'material=directory receipt=file state=STATE=PENDING' \
    'the launch only proceeds when .review-d material and the .review receipt coexist'
  [[ ! -e $RUNS/$name.review ]] || fail 'the successful wrapper did not clear its receipt'
}

check_a_failed_claim_refuses_the_launch() {
  local name=review-claim-fails receipt=$RUNS/review-claim-fails.review rc=0
  clean_worktree
  rm -rf -- "$receipt" "$RUNS/$name.review-d" "$RUNS/$name.done" "$RUNS/$name.jsonl"
  mkdir -p -- "$receipt"
  if launch "$name" none --account volker; then
    fail 'a review launched despite the receipt spelling being a directory'
  else
    rc=$?
  fi
  (( rc == 2 )) || fail "a failed receipt claim exited $rc, expected 2"
  contains "$ROOT/$name.launch.log" "cannot claim the review receipt $receipt; nothing was launched" \
    'a failed claim names its path and refuses before launch'
  [[ ! -e $RUNS/$name.done && ! -e $RUNS/$name.jsonl ]] \
    || fail 'a failed receipt claim left child run records'
  [[ ! -e $RUNS/$name.review-d && ! -L $RUNS/$name.review-d ]] \
    || fail 'a failed receipt claim left rendered review material behind'
}

check_a_legacy_material_dir_is_a_loud_anomaly() {
  local name=legacy-material-anomaly receipt=$RUNS/legacy-material-anomaly.review rc=0
  clean_worktree
  mkdir -p -- "$receipt"
  printf 'head=legacy\n' > "$receipt/before-state.txt"
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/$name.done"
  printf 'deepseek-pi-volker\n' > "$RUNS/$name.route"
  printf '%s\n' "$WORKTREE" > "$RUNS/$name.wt"
  : > "$RUNS/$name.jsonl"

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" \
    > "$ROOT/$name.job-status" 2>&1 || fail 'job-status failed on a legacy material directory'
  contains "$ROOT/$name.job-status" "$name: REVIEW-RECEIPT-ANOMALY ($receipt exists" \
    'job-status reports the path-specific non-file anomaly'
  lacks "$ROOT/$name.job-status" 'FINISHED' 'job-status does not call the legacy directory finished'
  lacks "$ROOT/$name.job-status" 'pending' 'job-status does not mistake the legacy directory for a pending receipt'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_REPO="$WORKTREE" \
    "$CTL_STATUS" > "$ROOT/$name.ctl-status" 2>&1 \
    || fail 'ctl-status failed on a legacy material directory'
  contains "$ROOT/$name.ctl-status" "$name route=deepseek-pi-volker REVIEW-RECEIPT-ANOMALY ($receipt exists" \
    'ctl-status reports the path-specific non-file anomaly'
  lacks "$ROOT/$name.ctl-status" 'FINISHED' 'ctl-status does not call the legacy directory finished'
  lacks "$ROOT/$name.ctl-status" 'pending' 'ctl-status does not mistake the legacy directory for a pending receipt'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$JOB_CHECK" "$name" "$WORKTREE" deepseek-pi-volker > "$ROOT/$name.job-check" 2>&1 || rc=$?
  (( rc != 0 )) || fail 'job-check passed a legacy directory at the receipt spelling'
  contains "$ROOT/$name.job-check" "REVIEW-RECEIPT-ANOMALY: $receipt exists" \
    'job-check raises a path-specific red anomaly'
  lacks "$ROOT/$name.job-check" 'pending' 'job-check does not mistake the legacy directory for a pending receipt'
  lacks "$ROOT/$name.job-check" 'FINISHED' 'job-check does not call the legacy directory finished'
}

check_dangling_receipt_symlink_is_anomaly_in_all_readers() {
  local name=dangling-review-receipt receipt=$RUNS/dangling-review-receipt.review rc=0
  clean_worktree
  rm -f -- "$receipt" "$RUNS/$name.done" "$RUNS/$name.route" "$RUNS/$name.jsonl"
  ln -s -- "$ROOT/no-such-review-receipt-target" "$receipt" \
    || fail 'could not construct the dangling receipt symlink fixture'
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/$name.done"
  printf 'deepseek-pi-volker\n' > "$RUNS/$name.route"
  : > "$RUNS/$name.jsonl"

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" \
    > "$ROOT/$name.job-status" 2>&1 || fail 'job-status failed on a dangling receipt symlink'
  contains "$ROOT/$name.job-status" "$name: REVIEW-RECEIPT-ANOMALY ($receipt exists" \
    'job-status catches a dangling receipt link before a successful .done'
  lacks "$ROOT/$name.job-status" 'FINISHED' 'job-status does not call a dangling-receipt run finished'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_REPO="$WORKTREE" \
    "$CTL_STATUS" > "$ROOT/$name.ctl-status" 2>&1 \
    || fail 'ctl-status failed on a dangling receipt symlink'
  contains "$ROOT/$name.ctl-status" "$name route=deepseek-pi-volker REVIEW-RECEIPT-ANOMALY ($receipt" \
    'ctl-status catches a dangling receipt link before a successful .done'
  lacks "$ROOT/$name.ctl-status" 'FINISHED' 'ctl-status does not call a dangling-receipt run finished'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$JOB_CHECK" "$name" "$WORKTREE" deepseek-pi-volker > "$ROOT/$name.job-check" 2>&1 || rc=$?
  (( rc != 0 )) || fail 'job-check passed a dangling receipt symlink with successful .done'
  contains "$ROOT/$name.job-check" "REVIEW-RECEIPT-ANOMALY: $receipt is a symlink" \
    'job-check catches a dangling receipt link as an anomaly'
  lacks "$ROOT/$name.job-check" 'JOB-CHECK: GREEN' \
    'job-check cannot certify a dangling-receipt run green'
}

# A dangling MATERIAL link is the SECOND spelling of the same disagreement, and
# it was live: `job-status`, `ctl-status` and `job-check` all looked at `.review`
# alone while agctl reported `material=anomaly`, so one successful `.done` plus
# a dangling `.review-d` link read FINISHED EXIT=0 OUTCOME=SUCCESS in the shell
# and `agctl=active material=anomaly` in Python (measured 2026-12-16, AGC-38
# re-review finding 2). The receipt here is ABSENT on purpose: the material path
# is the ONLY evidence, so a reader that never looks at it has nothing else to
# fall back on.
check_dangling_material_symlink_is_anomaly_in_all_readers() {
  local name=dangling-review-material material=$RUNS/dangling-review-material.review-d rc=0
  clean_worktree
  rm -f -- "$material" "$RUNS/$name.review" "$RUNS/$name.done" "$RUNS/$name.route" "$RUNS/$name.jsonl"
  ln -s -- "$ROOT/no-such-review-material-target" "$material" \
    || fail 'could not construct the dangling material symlink fixture'
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/$name.done"
  printf 'deepseek-pi-volker\n' > "$RUNS/$name.route"
  : > "$RUNS/$name.jsonl"

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" \
    > "$ROOT/$name.job-status" 2>&1 || fail 'job-status failed on a dangling material symlink'
  contains "$ROOT/$name.job-status" "$name: REVIEW-MATERIAL-ANOMALY ($material" \
    'job-status catches a dangling material link before a successful .done'
  lacks "$ROOT/$name.job-status" 'FINISHED' 'job-status does not call a dangling-material run finished'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" CONTROLLER_REPO="$WORKTREE" \
    "$CTL_STATUS" > "$ROOT/$name.ctl-status" 2>&1 \
    || fail 'ctl-status failed on a dangling material symlink'
  contains "$ROOT/$name.ctl-status" "$name route=deepseek-pi-volker REVIEW-MATERIAL-ANOMALY ($material" \
    'ctl-status catches a dangling material link before a successful .done'
  lacks "$ROOT/$name.ctl-status" 'FINISHED' 'ctl-status does not call a dangling-material run finished'

  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" \
    "$JOB_CHECK" "$name" "$WORKTREE" deepseek-pi-volker > "$ROOT/$name.job-check" 2>&1 || rc=$?
  (( rc != 0 )) || fail 'job-check passed a dangling material symlink with successful .done'
  contains "$ROOT/$name.job-check" "REVIEW-MATERIAL-ANOMALY: $material is a symlink" \
    'job-check catches a dangling material link as an anomaly'
  lacks "$ROOT/$name.job-check" 'JOB-CHECK: GREEN' \
    'job-check cannot certify a dangling-material run green'
}

check_forcereuse_with_a_stale_receipt() {
  local name=forcereuse-stale-receipt old_session=old-review-session archive rc=0
  clean_worktree
  mkdir -p -- "$RUNS/$name.review-d" "$RUNS/session-modes"
  printf 'head=old-review\n' > "$RUNS/$name.review-d/before-state.txt"
  printf 'STATE=PENDING\nOWNER_PID=999999\nOWNER_START_TICKS=1\nWHAT=old review\n' \
    > "$RUNS/$name.review"
  printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$RUNS/$name.done"
  printf '%s\n' "$WORKTREE" > "$RUNS/$name.wt"
  printf 'deepseek-pi-volker\n' > "$RUNS/$name.route"
  printf '%s\n' "$old_session" > "$RUNS/$name.thread"
  printf 'review\n' > "$RUNS/$name.mode"
  printf '{"type":"session","id":"%s"}\n' "$old_session" > "$RUNS/$name.jsonl"

  if PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      PI_CTL_PIDNS=off CONTROLLER_RUN_FORCE=1 CONTROLLER_OD_STATE="$ROOT/$name-state.json" PI_LIVE=0 \
      FAKE_FIXTURE_DIR="$SCRIPT_DIR/fixtures" FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
      FAKE_PI_SESSION_ID=forcereuse-replacement-session FAKE_PI_RC=0 FAKE_PI_ACTION=none \
      "$SCRIPT_DIR/../pi-impl.sh" "$WORKTREE" "$PROMPT" "$name" \
      > "$ROOT/$name.launch.log" 2>&1 < /dev/null; then
    :
  else
    rc=$?
    cat "$ROOT/$name.launch.log" >&2
    fail "forced reuse with a stale receipt exited $rc"
  fi
  archive=$(find "$RUNS/retired/$name" -mindepth 1 -maxdepth 1 -type d -print -quit)
  [[ -n $archive ]] || fail 'forcereuse did not create a retired archive'
  [[ -f $archive/$name.review && -f $archive/$name.review-d/before-state.txt ]] \
    || fail 'forcereuse did not archive both the stale receipt and material directory'
  [[ ! -e $RUNS/$name.review && ! -e $RUNS/$name.review-d ]] \
    || fail 'forcereuse left old review evidence attached to the new run name'
  [[ $(cat "$RUNS/session-modes/$old_session") == review ]] \
    || fail 'forcereuse did not preserve the retired review session mode'
  HOME="$HOME_ROOT" CONTROLLER_HOME="$CONTROLLER_ROOT" "$JOB_STATUS" "$name" \
    > "$ROOT/$name.status" 2>&1 || fail 'job-status failed after forced reuse'
  contains "$ROOT/$name.status" "$name: FINISHED EXIT=0 OUTCOME=SUCCESS" \
    'the replacement run is not blocked by the retired receipt'
  lacks "$ROOT/$name.status" 'REVIEW-NOT-ADJUDICATED' \
    'a stale receipt is not left to mark the replacement un-adjudicated'
  # Before AGC-38, inspect_review_material looked at the receipt spelling and
  # refused this FILE as unreadable material; leaving it unarchived would also
  # make job-status keep reporting the replacement as not adjudicated.
}

check_report_write_failure_flagged() {
  local rc=0 shim=$ROOT/cp-shim real_cp
  clean_worktree
  real_cp=$(command -v cp)
  mkdir -p "$shim"
  cat > "$shim/cp" <<SH
#!/usr/bin/env bash
for a in "\$@"; do
  case \$a in
    *rev-write-fail.md) printf 'cannot save\n' >&2; exit 1 ;;
  esac
done
exec $real_cp "\$@"
SH
  chmod +x "$shim/cp"
  PATH="$shim:$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" \
    "$SRC" "$WORKTREE" "$PROMPT" rev-write-fail --report "$REPORTS/rev-write-fail.md" \
    --account volker > "$ROOT/rev-write-fail.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a report that cannot be written exited $rc, expected 2"
  [[ $(done_line rev-write-fail) == 'EXIT=0 OUTCOME=SUCCESS' ]] \
    || fail 'the fixture did not reproduce a success-class marker before the failed write'
  contains "$RUNS/rev-write-fail.done" 'REVIEW-NO-REPORT' \
    'a failed report write leaves the no-report verdict in the marker'
  contains "$ROOT/rev-write-fail.launch.log" 'REVIEW-NO-REPORT is recorded beside' \
    'the message says the marker carries the verdict'
  [[ ! -e $REPORTS/rev-write-fail.md ]] || fail 'a failed report write left a report behind'
  assert_readers_red rev-write-fail REVIEW-NO-REPORT
}

# L4': the marker records WHICH stop form was used. A `pid` stop reaches
# pi-impl.sh and not the pi it execs, so a reader of the marker alone must be
# able to tell "stopped" from "the wrapper's child stopped, the reviewer may
# still be running". The pid form is pinned by check_budget_stop_verifies_group;
# here the ordinary run must record a form that AGREES with the log it wrote
# (which form that is depends on whether the launch really leads its group).
check_budget_stop_records_form() {
  marker_stop_form "$(cat "$RUNS/rev-budget-wall.done")" "$(cat "$ROOT/rev-budget-wall.launch.log")"
  # A budget stop is REVIEW-BUDGET whatever the form: the stop line is a
  # qualifier of that verdict, never a verdict of its own, and no reader may
  # turn it into a success or into a missing report.
  lacks "$RUNS/rev-budget-wall.done" 'REVIEW-NO-REPORT' \
    'a budget stop is not reported as a missing report'
  "$JOB_STATUS" rev-budget-wall > "$ROOT/rev-budget-wall.status" 2>&1 \
    || { cat "$ROOT/rev-budget-wall.status" >&2; fail 'job-status failed on the budget-stopped review'; }
  grep -qF 'rev-budget-wall: FINISHED REVIEW-BUDGET ' "$ROOT/rev-budget-wall.status" \
    || { cat "$ROOT/rev-budget-wall.status" >&2; fail 'job-status named a class other than REVIEW-BUDGET for a budget stop'; }
  ! grep -qF 'REVIEW-BUDGET-STOP=' "$ROOT/rev-budget-wall.status" \
    || { cat "$ROOT/rev-budget-wall.status" >&2
         fail 'job-status printed the stop-form line as a class'
       }
}


# --- the account record's other spellings and failure modes ------------------

# The Codex route spellings pin the same account mapping as the pi ones; 97 of
# the 162 real `.route` files in the release run dir use them.
printf 'deepseek-volker\n' > "$RUNS/impl-codex-volker.route"
printf 'deepseek-github2\n' > "$RUNS/impl-codex-github2.route"

check_other_account_for_codex_volker() {
  local rc=0
  launch rev-codex-volker none --implementer-run impl-codex-volker || rc=$?
  (( rc == 0 )) || { cat "$ROOT/rev-codex-volker.launch.log" >&2; fail "a Codex deepseek-volker review exited $rc"; }
  [[ $(cat "$RUNS/rev-codex-volker.route") == deepseek-pi-github2 ]] \
    || fail 'a Codex deepseek-volker implementation was not reviewed on github2'
}

check_other_account_for_codex_github2() {
  local rc=0
  launch rev-codex-github2 none --implementer-run impl-codex-github2 || rc=$?
  (( rc == 0 )) || { cat "$ROOT/rev-codex-github2.launch.log" >&2; fail "a Codex deepseek-github2 review exited $rc"; }
  [[ $(cat "$RUNS/rev-codex-github2.route") == deepseek-pi-volker ]] \
    || fail 'a Codex deepseek-github2 implementation was not reviewed on volker'
}

# AGC-47: a ChatGPT-SUBSCRIPTION implementer names its account in its own `.route`, exactly as
# `h-pi-job.sh` derives it. Before this, both of these fell to the thread fallback -- a lookup that
# CANNOT succeed for a subscription route -- and refused with "no Open Design account is recorded"
# about a record that names it plainly. The reviewer is the OTHER subscription.
printf 'openai-codex-volker\n' > "$RUNS/impl-sub-volker.route"
printf 'openai-codex-github2\n' > "$RUNS/impl-sub-github2.route"
# The launch these witnesses reach is a real subscription launch, so each subscription's agent
# dir must be seeded exactly as test-pi-impl seeds it: an `auth.json` (presence is what the
# launcher checks) and a `settings.json` naming the model the run should record.
for sub in volker github2; do
  mkdir -p "$HOME_ROOT/.pi-codex-$sub"
  printf '{"openai-codex":{"type":"oauth","access":"x","refresh":"y","expires":0,"accountId":"acct"}}\n' \
    > "$HOME_ROOT/.pi-codex-$sub/auth.json"
  printf '{"defaultModel":"gpt-6-luna","defaultProvider":"openai-codex","defaultThinkingLevel":"xhigh"}\n' \
    > "$HOME_ROOT/.pi-codex-$sub/settings.json"
done

check_other_subscription_for_sub_volker() {
  local rc=0
  launch rev-sub-volker none --implementer-run impl-sub-volker || rc=$?
  (( rc == 0 )) || { cat "$ROOT/rev-sub-volker.launch.log" >&2; fail "an openai-codex-volker implementer exited $rc, expected a review on github2"; }
  [[ $(cat "$RUNS/rev-sub-volker.route") == openai-codex-github2 ]] \
    || fail "an openai-codex-volker implementation was not reviewed on the github2 subscription"
  contains "$ROOT/rev-sub-volker.launch.log" "reviewing on the other subscription 'openai-codex-github2'" \
    'the wrapper SAYS it chose the other subscription rather than consulting a thread map'
  lacks "$ROOT/rev-sub-volker.launch.log" 'no Open Design account is recorded' \
    'a subscription route is not refused as a missing Open Design account'
}

check_other_subscription_for_sub_github2() {
  local rc=0
  launch rev-sub-github2 none --implementer-run impl-sub-github2 || rc=$?
  (( rc == 0 )) || { cat "$ROOT/rev-sub-github2.launch.log" >&2; fail "an openai-codex-github2 implementer exited $rc, expected a review on volker"; }
  [[ $(cat "$RUNS/rev-sub-github2.route") == openai-codex-volker ]] \
    || fail "an openai-codex-github2 implementation was not reviewed on the volker subscription"
}

# The non-subscription refusal must now say what is TRUE: a route naming neither an Open Design
# account nor a subscription is a different fact from a thread that carries none (AGC-47 defect 2).
check_nonaccount_route_message_says_which() {
  local before rc=0
  before=$(pi_invocations)
  launch refused-luna-msg none --implementer-run impl-luna || rc=$?
  (( rc == 2 )) || fail "a route naming no account exited $rc, expected 2"
  contains "$ROOT/refused-luna-msg.launch.log" \
    'this route names neither an Open Design account nor a ChatGPT subscription' \
    'the refusal distinguishes a route that names no account from a thread that carries none'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started on a route naming no account'
}

# A lookup that FAILED is not a lookup that found nothing: an unreadable account
# state refuses with the failure wording, never with "no account is recorded".
check_lookup_failed_branch() {
  local before rc=0 corrupt=$ROOT/opendesign-corrupt.json
  printf '{"volker": {"last_used_epoch": 0, "blocked_until_epoch": 0}, "threads": {"t": "luna"}}\n' > "$corrupt"
  before=$(pi_invocations)
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$corrupt" PI_LIVE=0 \
    "$SRC" "$WORKTREE" "$PROMPT" rev-lookup-failed --report "$REPORTS/rev-lookup-failed.md" \
    --implementer-run impl-thread > "$ROOT/rev-lookup-failed.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 2 )) || fail "a corrupt account state exited $rc, expected 2"
  contains "$ROOT/rev-lookup-failed.launch.log" 'the Open Design account lookup failed for implementer thread' \
    'a failed lookup is reported as a failure'
  lacks "$ROOT/rev-lookup-failed.launch.log" 'no Open Design account is recorded' \
    'a failed lookup is not reported as an absent account'
  [[ $(pi_invocations) == "$before" ]] || fail 'a review started after a failed account lookup'
}

# --account bypasses the implementer record by design, and says so on stderr.
check_account_pin_stderr_note() {
  local rc=0
  launch rev-account-note none --account volker || rc=$?
  (( rc == 0 )) || fail "a pinned review exited $rc"
  contains "$ROOT/rev-account-note.launch.log" '--account pins the reviewer with no implementer record to cross-check' \
    'a pinned review warns that nothing cross-checked the account'
}

# r1 #11: pi's own status passes through, and a nonzero one must not read green.
check_pi_rc_passthrough() {
  local rc=0
  PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" CONTROLLER_OD_STATE="$STATE" PI_LIVE=0 \
    FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_RC=1 FAKE_PI_ACTION=none \
    "$SRC" "$WORKTREE" "$PROMPT" rev-pi-rc --report "$REPORTS/rev-pi-rc.md" --account volker \
    > "$ROOT/rev-pi-rc.launch.log" 2>&1 < /dev/null || rc=$?
  (( rc == 1 )) || fail "a pi exit 1 exited $rc, expected 1 passed through"
  [[ $(done_line rev-pi-rc) == 'EXIT=1 OUTCOME=ERROR' ]] \
    || fail 'a nonzero pi exit is not recorded as ERROR'
  [[ ! -e $REPORTS/rev-pi-rc.md ]] || fail 'a failed review wrote a report'
}

# --- documentation ---------------------------------------------------------

# --- documentation ---------------------------------------------------------

check_docs() {
  local readme=$SCRIPT_DIR/../README.md changes=$SCRIPT_DIR/../CHANGES.md
  local design=$SCRIPT_DIR/../docs/DESIGN-GUIDE.md consumers=$SCRIPT_DIR/../docs/CONSUMERS.md
  local runs_source=$SCRIPT_DIR/../../../agctl/src/agctl/runs.py agents=$SCRIPT_DIR/../../../AGENTS.md
  contains "$readme" 'pi-review.sh' 'README names the pi review launcher'
  contains "$readme" 'REVIEW-MODIFIED-TREE' 'README documents the modified-tree flag'
  # shellcheck disable=SC2016 # the backticked route row is the literal README text
  contains "$readme" '| `deepseek-pi-<other>` | `pi-review.sh` |' 'README keeps the pi review route row'
  contains "$readme" 'a role is a prompt, not a sandbox' 'README states the role-is-a-prompt rule for reviews'
  contains "$readme" 'PI_REVIEW_MAX_SECONDS' 'README names the wall-clock budget'
  contains "$readme" 'PI_REVIEW_MAX_STREAM_BYTES' 'README names the stream budget'
  contains "$readme" 'REVIEW-BUDGET' 'README documents the budget verdict'
  contains "$readme" 'REVIEW-NO-REPORT' 'README documents the no-text verdict'
  contains "$readme" 'REVIEW-NOT-SETTLED' 'README documents the not-settled verdict'
  contains "$readme" 'default **7200**' 'README states the raised wall-clock default'
  contains "$readme" 'not confined to' 'README says the read tool is not confined to the worktree'
  contains "$readme" 'means exactly one thing' 'README states what exit 0 means for a review'
  contains "$readme" '<run>.review-d/before-state.txt' 'README names the persisted review material before-state'
  contains "$readme" '<runs-dir>/<run>.review-d/' 'README names the separate review material directory'
  contains "$readme" 'legacy' 'README documents legacy .review/ material compatibility'
  contains "$readme" 'including dangling links' 'README documents dangling receipt symlink anomalies'
  contains "$readme" 'why-the-review-receipt-and-material-have-distinct-paths' \
    'README links the receipt/material design rationale'
  contains "$design" '#### Why the review receipt and material have distinct paths' \
    'DESIGN-GUIDE documents the receipt/material decision'
  # shellcheck disable=SC2016 # the backticked path in the quoted text is the DOCUMENT's literal
  contains "$design" 'legacy `<run>.review/` material directory' \
    'DESIGN-GUIDE documents legacy material as review-mode evidence'
  contains "$design" 'ambient environment flag cannot' \
    'DESIGN-GUIDE explains why callers cannot forge wrapper ownership'
  contains "$consumers" 'scripts/controller/job-status.sh pi-review-run' \
    'CONSUMERS gives a copyable command for checking review receipt state'
  # shellcheck disable=SC2016 # the backticked path in the quoted text is the DOCUMENT's literal
  contains "$consumers" 'legacy `<run>.review/` directory' \
    'CONSUMERS documents legacy material compatibility'
  contains "$runs_source" 'def _review_path_kind(path: Path)' \
    'runs.py classifies review path shapes before scanning records'
  contains "$runs_source" 'mode = path.lstat().st_mode' \
    'runs.py detects dangling review links without following them'
  contains "$runs_source" 'review_receipt_kind' \
    'runs.py exposes its review receipt and legacy-material classes'
  contains "$SCRIPT_DIR/../job-check.sh" 'agctl also classifies review path shapes' \
    'job-check documents the shared review path classification'
  contains "$SCRIPT_DIR/../job-status.sh" 'BOTH spellings are read here now' \
    'job-status documents that it classifies both review path spellings'
  contains "$SCRIPT_DIR/../job-status.sh" 'REVIEW-MATERIAL-ANOMALY' \
    'job-status names the material anomaly it now reports'
  contains "$SCRIPT_DIR/../ctl-status.sh" 'agctl classifies both review path spellings' \
    'ctl-status documents the shared review path classification'
  contains "$changes" 'Review material and receipt have distinct paths' 'CHANGES records AGC-38'
  contains "$readme" 'ls-files -s -v' 'README lists the index-flag comparison'
  contains "$readme" 'info/exclude' 'README lists the exclude comparison'
  contains "$readme" 'untracked files' 'README lists the untracked-content comparison'
  contains "$readme" 'does NOT cover' 'README states what the comparison does NOT cover'
  # L4' (r2): the stop form is documented, together with the fact that a pid
  # stop does not confirm the reviewer stopped, and that the line is not a class.
  contains "$readme" 'REVIEW-BUDGET-STOP=pid' 'README names the stop form the marker records'
  contains "$readme" 'does not confirm that the reviewer stopped' \
    'README says a pid stop is not a confirmed stop of the reviewer'
  contains "$readme" 'never a verdict of its own' 'README says the stop-form line is not a class'
  # M1' (r2): both post-launch write failures are documented as REVIEW-NO-REPORT.
  contains "$readme" 'the path taken by another writer after the checks' \
    'README documents the report path taken after the checks'
  contains "$changes" 'fix round 2' 'CHANGES.md records this fix round'
  contains "$changes" 'REVIEW-BUDGET-STOP=group|pid' 'CHANGES.md names the stop-form line'
  # M4: the old sentence claimed EVERY pi/pi-impl exit status (0 included) passes
  # through unchanged, which the REVIEW-NO-REPORT and report-write paths
  # contradict. The list now names the launcher's own codes and says what 0 means.
  contains "$readme" 'Otherwise pi-impl' "README states which code a settling review returns"
  contains "$readme" 'REVIEW-NOT-SETTLED' "README lists the launcher's own exit codes"
  lacks "$readme" 'any** pi or pi-impl exit status' 'README no longer claims every pi exit status passes through'
  contains "$readme" 'UNREACHABLE for a review' 'README states that rc 3 is unreachable for a review'
  contains "$readme" 'never through the' 'README states the kill path'
  contains "$readme" '<run>.lock' 'README names the owner record the kill path uses'
  contains "$changes" 'pi-review.sh' 'CHANGES.md records the pi review launcher'
  contains "$changes" 'PI_EXTRA_ARGS' 'CHANGES.md records the PI_EXTRA_ARGS seam'
  contains "$changes" 'RG-315' 'CHANGES.md names the remote-gate progress glob fix'
  contains "$agents" 'pi-review.sh' 'AGENTS.md names the pi review launcher'
}

case ${PI_REVIEW_TEST_FOCUS:-} in
  material-path-symlink)
    check_review_material_symlink_refused_before_write
    echo 'PASS pi-review focused material-path symlink refusal'
    exit 0
    ;;
  material-receipt)
    check_review_material_and_receipt_are_distinct
    echo 'PASS pi-review focused receipt/material coexistence'
    exit 0
    ;;
  material-readers)
    check_dangling_material_symlink_is_anomaly_in_all_readers
    echo 'PASS pi-review focused dangling-material reader agreement'
    exit 0
    ;;
esac

check_other_account_for_volker
check_other_account_for_github2
check_default_thinking_without_local_env
check_other_account_from_thread
check_other_account_for_codex_volker
check_other_account_for_codex_github2
check_other_subscription_for_sub_volker
check_other_subscription_for_sub_github2
check_nonaccount_route_message_says_which
check_lookup_failed_branch
check_account_pin_stderr_note
check_pi_rc_passthrough
check_unknown_implementer_account
check_unknown_thread_account
check_account_pinning
check_modified_tracked_file
check_modified_untracked_file
check_dirty_before_state_allowed
check_unreadable_before_state_refused
check_report_inside_worktree
check_account_and_implementer_conflict
check_account_required
check_unknown_account_value
check_report_required
check_modified_head
check_read_only_tool_set
check_caller_extra_args_replaced
check_extra_args_cannot_override_contract
check_budget_wall_time
check_budget_stream_bytes
check_budget_value_refused
check_budget_default_wall
check_extra_args_announced
check_stale_report_refused
check_modified_head_branch
check_modified_index_flags
check_modified_exclude
check_modified_untracked_content
check_modified_diff_of_dirty_file
check_untracked_in_untracked_dir
check_unreadable_after_state_flagged
check_foreign_marker_refused
check_unresolvable_report_path_refused
check_report_from_final_message
check_no_text_is_no_report
check_length_cutoff_not_persisted
check_non_success_classes_not_persisted
check_earlier_material_not_rewritten
check_budget_refusal_before_material
check_budget_stop_verifies_group
check_report_symlink_inside_worktree_refused
check_report_appeared_before_write
check_report_write_failure_flagged
check_adjudication_skip_visible
check_review_receipt_window
check_review_material_symlink_refused_before_write
check_review_material_and_receipt_are_distinct
check_a_failed_claim_refuses_the_launch
check_a_legacy_material_dir_is_a_loud_anomaly
check_dangling_receipt_symlink_is_anomaly_in_all_readers
check_dangling_material_symlink_is_anomaly_in_all_readers
check_forcereuse_with_a_stale_receipt
check_budget_stop_records_form
check_docs

[[ -z $(git -C "$WORKTREE" status --porcelain) ]] \
  || fail 'the reviewed worktree is not clean after the checks'
# --- CTL-103: the review base is explicit, recorded, and never guessed -------------
# A review that is handed the wrong range does not error; it reviews what it was
# given and reports on it. The L4 series review (2026-12-05) received 46 commits
# and 23 files -- an earlier, already-merged package included -- because the base
# was the merge base with a stale origin/main, i.e. the branch's FORK POINT. These
# checks pin the two halves of the fix: an explicit --base is used VERBATIM, and a
# base that cannot be established REFUSES instead of reviewing everything.
check_review_base() {
  local wt=$ROOT/base-worktree
  mkdir -p -- "$wt"
  git -C "$wt" init -q
  git -C "$wt" config user.name test
  git -C "$wt" config user.email test@example.invalid
  printf 'one\n' > "$wt/a.txt"
  git -C "$wt" add a.txt
  git -C "$wt" commit -qm 'first series commit'
  local first second
  first=$(git -C "$wt" rev-parse HEAD)
  printf 'two\n' > "$wt/b.txt"
  git -C "$wt" add b.txt
  git -C "$wt" commit -qm 'second series commit'
  second=$(git -C "$wt" rev-parse HEAD)
  printf 'three\n' > "$wt/c.txt"
  git -C "$wt" add c.txt
  git -C "$wt" commit -qm 'third series commit'
  printf 'brief\n' > "$ROOT/base-prompt.md"

  # (a) An explicit base is used verbatim: the range starts at it, so commits.txt
  # names exactly the two commits after it and never the first.
  local run=base-explicit
  if ! PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      CONTROLLER_OD_STATE="$STATE" \
      FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_SESSION_ID="base-explicit-session" \
      FAKE_PI_RC=0 \
      bash "$SRC" "$wt" "$ROOT/base-prompt.md" "$run" \
      --report "$ROOT/base-explicit.report.md" --account volker --base "$first" \
      > "$ROOT/$run.launch.log" 2>&1 < /dev/null; then
    cat "$ROOT/$run.launch.log" >&2
    fail 'an explicit --base review launch failed'
  fi
  local material=$CONTROLLER_ROOT/runs/$run.review-d
  [[ -f $material/base.txt ]] || fail 'the review base was not recorded with the material'
  grep -qxF "base=$first" "$material/base.txt" \
    || fail 'the recorded base is not the --base the caller passed'
  grep -qxF 'base_source=explicit' "$material/base.txt" \
    || fail 'an explicit --base is not recorded as explicit'
  ! grep -qF 'first series commit' "$material/commits.txt" \
    || fail 'the review range includes the commit BEFORE the explicit base'
  grep -qF 'second series commit' "$material/commits.txt" \
    || fail 'the review range does not include a commit after the explicit base'
  # The reviewer must be TOLD the range, not left to infer it from the diff.
  grep -qF 'base.txt` -- the review base this range starts from' "$material/prompt.md" \
    || fail 'the review prompt does not name the review base'

  # (b) With no --base the branch's OWN upstream wins (that is "the branch's own
  # base", CTL-103), and with NO upstream the fallback is `merge-base HEAD
  # origin/main` -- the mechanism that mis-based the L4 review -- whose result is
  # RECORDED (base_source=origin/main-fallback) and quoted, so a widened range is
  # VISIBLE instead of silently implied by the diff.
  local run3=base-default
  git -C "$wt" update-ref refs/remotes/origin/main "$first"
  # Give the branch a real upstream so the first half is exercised: the review
  # must NOT use origin/main-fallback when the branch tracks something.
  # A configured upstream needs a remote with a fetch refspec, or git refuses to
  # treat the remote-tracking ref as a branch: measured in a scratch repo.
  git -C "$wt" config remote.origin.url .
  git -C "$wt" config --add remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
  git -C "$wt" update-ref refs/remotes/origin/series "$second"
  git -C "$wt" config branch."$(git -C "$wt" rev-parse --abbrev-ref HEAD)".remote origin
  git -C "$wt" config branch."$(git -C "$wt" rev-parse --abbrev-ref HEAD)".merge refs/heads/series
  if ! PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      CONTROLLER_OD_STATE="$STATE" \
      FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_SESSION_ID="base-default-session" \
      FAKE_PI_RC=0 \
      bash "$SRC" "$wt" "$ROOT/base-prompt.md" "$run3" \
      --report "$ROOT/base-default.report.md" --account volker \
      > "$ROOT/$run3.launch.log" 2>&1 < /dev/null; then
    cat "$ROOT/$run3.launch.log" >&2
    fail 'a review with a derivable default base failed'
  fi
  local material3=$CONTROLLER_ROOT/runs/$run3.review-d
  [[ -f $material3/base.txt ]] || fail 'the default review base was not recorded'
  grep -qxF "base=$second" "$material3/base.txt" \
    || fail "the default base is not the branch upstream merge base (got: $(cat "$material3/base.txt"))"
  grep -qxF 'base_source=upstream' "$material3/base.txt" \
    || fail 'a base taken from the branch upstream is not recorded as upstream'
  # The upstream base is the branch's own base: it excludes everything before it.
  ! grep -qF 'first series commit' "$material3/commits.txt" \
    || fail 'the branch-upstream base still includes the commit before it'

  # (b2) With NO upstream the merge base is the FALLBACK, and base.txt must say
  # so: the three sources are labelled apart (explicit / upstream / fallback), so
  # a later reader can tell an intended range from a possibly-widened one.
  git -C "$wt" config --unset branch."$(git -C "$wt" rev-parse --abbrev-ref HEAD)".remote || true
  git -C "$wt" config --unset branch."$(git -C "$wt" rev-parse --abbrev-ref HEAD)".merge || true
  local run3b=base-fallback
  if ! PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      CONTROLLER_OD_STATE="$STATE" \
      FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_SESSION_ID="base-fallback-session" \
      FAKE_PI_RC=0 \
      bash "$SRC" "$wt" "$ROOT/base-prompt.md" "$run3b" \
      --report "$ROOT/base-fallback.report.md" --account volker \
      > "$ROOT/$run3b.launch.log" 2>&1 < /dev/null; then
    cat "$ROOT/$run3b.launch.log" >&2
    fail 'the no-upstream fallback review launch failed'
  fi
  grep -qxF 'base_source=origin/main-fallback' "$CONTROLLER_ROOT/runs/$run3b.review-d/base.txt" \
    || fail 'a merge-base fallback is not recorded as origin/main-fallback'

  # (c) An --base that is not a commit refuses, and never falls back to the
  # default: a caller who named a base gets that base or nothing.
  local run4=base-invalid
  if PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      CONTROLLER_OD_STATE="$STATE" \
      FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_SESSION_ID="base-invalid-session" \
      FAKE_PI_RC=0 \
      bash "$SRC" "$wt" "$ROOT/base-prompt.md" "$run4" \
      --report "$ROOT/base-invalid.report.md" --account volker --base deadbeefdeadbeef \
      > "$ROOT/$run4.launch.log" 2>&1 < /dev/null; then
    cat "$ROOT/$run4.launch.log" >&2
    fail 'an unreadable --base was accepted'
  fi
  grep -q 'is not a commit in' "$ROOT/$run4.launch.log" \
    || fail 'an unreadable --base does not name its refusal'
  [[ ! -e $CONTROLLER_ROOT/runs/$run4.review-d/base.txt ]] \
    || fail 'an unreadable --base still recorded a base'

  # (d) A repository with no origin/main and no HEAD^ refuses instead of
  # reviewing an unknown range: a single root commit and no upstream is the one
  # state in which no base can be established at all.
  local rt=$ROOT/base-root
  mkdir -p -- "$rt"
  git -C "$rt" init -q
  git -C "$rt" config user.name test
  git -C "$rt" config user.email test@example.invalid
  printf 'only\n' > "$rt/only.txt"
  git -C "$rt" add only.txt
  git -C "$rt" commit -qm 'root commit'
  if PATH="$ROOT/bin:$PATH" HOME="$HOME_ROOT" PI_ROUTE=deepseek-pi-volker \
      CONTROLLER_OD_STATE="$STATE" \
      FAKE_PI_STREAM="$SCRIPT_DIR/fixtures/pi-success.jsonl" FAKE_PI_SESSION_ID="base-root-session" \
      FAKE_PI_RC=0 \
      bash "$SRC" "$rt" "$ROOT/base-prompt.md" base-root \
      --report "$ROOT/base-root.report.md" --account volker \
      > "$ROOT/base-root.launch.log" 2>&1 < /dev/null; then
    cat "$ROOT/base-root.launch.log" >&2
    fail 'a review with no establishable base was accepted'
  fi
  grep -q 'no review base could be established' "$ROOT/base-root.launch.log" \
    || fail 'the no-base refusal does not say a base could not be established'
  return 0
}



check_review_base

echo 'PASS pi-review: other-account selection, thread lookup, refusals, read-only tool set, review budget, stale-report refusal, worktree state classes, report from the final message, explicit review base'
