#!/usr/bin/env bash
set -uo pipefail
# Unit 4's A4, steps 1-2: the SHARED review adjudication in lib.sh.
#
# Why a separate file: the helpers live in `lib.sh` now, so the harness-specific
# review suites no longer exercise them where they are defined. This check judges
# the shared surface directly, so a mutant of `lib.sh` is killed by a test that
# names the behaviour rather than by a wrapper's side effect.
#
# The three behaviours here are the ones the design note commits to:
#   1. `record_tree_state` + the TREE_* globals round-trip a worktree's state.
#   2. `marker_is_ours` / `read_run_outcome` answer for THIS invocation only, and
#      refuse an earlier run's marker (the r1 #7 rule).
#   3. `reviewer_commits_added` / `reviewer_commits_foreign` separate an ALLOWED
#      easy fix (a commit under the reviewer's own trailer) from any other
#      change -- the distinction that makes a Codex/Claude review adjudicable
#      without the false RED that pi's `REVIEW-MODIFIED-TREE` would produce.
#   4. `review_verdict_line` writes the verdict beside `EXIT=` only when the
#      marker is this invocation's, and still records something when the name
#      had no marker at all.
unset CONTROLLER_HOME CONTROLLER_RUNS_DIR CONTROLLER_LOGS_DIR CONTROLLER_REPO CONTROLLER_HOSTS_FILE
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
LIB=${LIB_SCRIPT:-$SCRIPT_DIR/../lib.sh}
[[ -r $LIB ]] || { echo "cannot read $LIB" >&2; exit 2; }
# shellcheck source=../lib.sh
# shellcheck disable=SC1090,SC1091 # the helper is sourced by path, as every wrapper does
. "$LIB"

ROOT=$(mktemp -d "${TMPDIR:-/tmp}/controller-review-adjudication.XXXXXX")
cleanup() { [[ -n ${KEEP_TEST_ROOT:-} ]] || rm -rf -- "$ROOT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
equal() { [[ $1 == "$2" ]] || fail "$3 (got '$1', want '$2')"; }

WT=$ROOT/wt
git init -q -- "$WT" || fail 'cannot create the probe worktree'
git -C "$WT" config user.email reviewer@example.com
git -C "$WT" config user.name Reviewer
git -C "$WT" commit -q --allow-empty -m base || fail 'cannot create the base commit'

# --- 1. record_tree_state ----------------------------------------------------
record_tree_state "$WT" || fail 'record_tree_state refused a readable worktree'
BASE_HEAD=$TREE_HEAD
[[ -n $TREE_HEAD ]] || fail 'record_tree_state left TREE_HEAD empty'
[[ $TREE_SYMHEAD == refs/heads/main || $TREE_SYMHEAD == refs/heads/master ]] \
  || fail "record_tree_state did not record the symbolic HEAD (got '$TREE_SYMHEAD')"
equal "$TREE_STATUS" '' 'a clean worktree records an empty status'
# The INDEX leg must see an assume-unchanged flag: `status` and `diff HEAD` both
# hide it, which is why the recorder hashes `ls-files -v`.
printf 'x\n' > "$WT/a.txt" && git -C "$WT" add a.txt && git -C "$WT" commit -qm 'tracked file'
git -C "$WT" update-index --assume-unchanged a.txt || fail 'cannot set assume-unchanged'
record_tree_state "$WT" || fail 'record_tree_state refused after the index change'
INDEX_FLAGGED=$TREE_INDEX
git -C "$WT" update-index --no-assume-unchanged a.txt || fail 'cannot clear assume-unchanged'
record_tree_state "$WT" || fail 'record_tree_state refused after clearing the flag'
[[ $INDEX_FLAGGED != "$TREE_INDEX" ]] \
  || fail 'the index leg does not see an assume-unchanged flag (it is hidden from status and diff)'

# --- 2. marker_is_ours / read_run_outcome ------------------------------------
# `marker` / `marker_before` are the caller's side of the dynamic-scope contract
# `lib.sh` states (it reads them, this test writes them), and `run_outcome` is
# the same contract in the other direction. Suppressed per site below.
# shellcheck disable=SC2034
marker=$ROOT/run.done
marker_before=absent
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$marker" || fail 'cannot write the marker'
marker_is_ours || fail 'a marker this invocation created is not recognised as ours'
read_run_outcome || fail 'read_run_outcome refused a marker of ours with a class'
# shellcheck disable=SC2154 # set by read_run_outcome, which lib.sh sources
equal "$run_outcome" SUCCESS 'read_run_outcome reads line 1'"'"'s class'
# An EARLIER run's marker: same path, same mtime, so nothing of ours was written.
# shellcheck disable=SC2034 # read by marker_is_ours inside lib.sh
marker_before=$(stat -c %y -- "$marker")
marker_is_ours && fail 'an unchanged marker must not be read as this invocation'"'"'s'
read_run_outcome && fail 'read_run_outcome answered from an earlier run'"'"'s marker'
equal "$run_outcome" '' 'a refused read leaves run_outcome empty'
# A marker with no class on line 1 answers nothing.
marker_before=absent
printf 'no class here\n' > "$marker"
read_run_outcome && fail 'a marker without OUTCOME= answered a class'

# --- 3. reviewer_commits_added / reviewer_commits_foreign ---------------------
TRAILER='Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>'
git -C "$WT" commit -q --allow-empty -m "easy fix under the reviewer's own trailer

$TRAILER" || fail 'cannot create the reviewer commit'
git -C "$WT" commit -q --allow-empty -m 'a commit with no trailer at all' || fail 'cannot create the foreign commit'
reviewer_commits_added "$WT" "$BASE_HEAD" > "$ROOT/added" || fail 'reviewer_commits_added failed'
[ "$(wc -l < "$ROOT/added")" -eq 3 ] || fail "expected 3 added commits, got $(wc -l < "$ROOT/added")"
reviewer_commits_added "$WT" "$BASE_HEAD" | reviewer_commits_foreign "$WT" "$TRAILER" > "$ROOT/foreign" \
  || fail 'reviewer_commits_foreign failed'
# `a.txt`'s commit and the untrailered commit are foreign; ONLY the trailered one is not.
[ "$(wc -l < "$ROOT/foreign")" -eq 2 ] \
  || fail "expected 2 foreign commits (the tracked file and the untrailered one), got $(wc -l < "$ROOT/foreign")"
# HEAD is the UNTRAILERED commit created last; HEAD~1 is the trailered reviewer
# fix. The assertion order matters: a reversed pair here proves nothing.
grep -qF "$(git -C "$WT" rev-parse HEAD)" "$ROOT/foreign" \
  || fail 'the untrailered commit is not reported foreign'
grep -qF "$(git -C "$WT" rev-parse HEAD~1)" "$ROOT/foreign" \
  && fail 'the trailered commit IS reported foreign (an allowed easy fix would read as a defect)'
# The SAME commits judged against another harness's trailer are ALL foreign.
reviewer_commits_added "$WT" "$BASE_HEAD" \
  | reviewer_commits_foreign "$WT" 'Co-Authored-By: Claude Code <noreply@anthropic.com>' > "$ROOT/foreign2" \
  || fail 'reviewer_commits_foreign failed for the second trailer'
[ "$(wc -l < "$ROOT/foreign2")" -eq 3 ] \
  || fail "under a foreign harness trailer every commit is foreign; got $(wc -l < "$ROOT/foreign2") of 3"
# Commits given as ARGUMENTS (no stdin) answer the same set: the trailered
# reviewer fix given explicitly must NOT be foreign.
reviewer_commits_foreign "$WT" "$TRAILER" "$(git -C "$WT" rev-parse HEAD~1)" > "$ROOT/foreign3" \
  || fail 'reviewer_commits_foreign refused explicit commit arguments'
[ -s "$ROOT/foreign3" ] && fail 'the trailered commit given as an argument is reported foreign'
# ...and the untrailered one given explicitly MUST be.
reviewer_commits_foreign "$WT" "$TRAILER" "$(git -C "$WT" rev-parse HEAD)" > "$ROOT/foreign4" \
  || fail 'reviewer_commits_foreign refused explicit commit arguments'
[ -s "$ROOT/foreign4" ] || fail 'the untrailered commit given as an argument is not reported foreign'

# --- 4. review_verdict_line -------------------------------------------------
# (a) the name had no marker: the verdict is recorded alone, never silently lost.
marker_before=absent
rm -f -- "$marker"
review_verdict_line "$marker" REVIEW-NOT-SETTLED || fail 'a missing marker was not recorded'
grep -qF 'OUTCOME=REVIEW-NOT-SETTLED' "$marker" || fail 'the fallback marker carries no verdict'
# (b) the marker IS ours: the verdict goes BESIDE the wrapper's own EXIT= line,
# so a reader that samples line 1 alone still sees the verdict in the file.
marker_before=absent
printf 'EXIT=0 OUTCOME=SUCCESS\n' > "$marker"
review_verdict_line "$marker" REVIEW-FIXED-TREE || fail 'our own marker refused the verdict'
grep -qF 'EXIT=0 OUTCOME=SUCCESS' "$marker" || fail 'the wrapper'"'"'s own line was rewritten'
grep -qF 'REVIEW-FIXED-TREE' "$marker" || fail 'the verdict is not in the marker'
# (c) an EARLIER run's marker: refuse, and write nothing at all.
# shellcheck disable=SC2034 # read by review_verdict_line inside lib.sh
marker_before=$(stat -c %y -- "$marker")
review_verdict_line "$marker" REVIEW-MODIFIED-TREE && fail 'a verdict was stamped onto an earlier run'"'"'s marker'
grep -qF 'REVIEW-MODIFIED-TREE' "$marker" && fail 'the earlier run'"'"'s marker was modified'

# --- 5. review_adjudicate: the whole verdict, all seven outcomes --------------
# Step 3 of the design: the ONE adjudicator the Codex and Claude review wrappers
# now call instead of `exec`ing their child. ORDER MATTERS in each case: baseline
# the tree, THEN mutate it, THEN adjudicate. A probe that baselines after the
# mutation compares two identical states and reads clean -- measured while
# building this, and the reason this helper is structured this way.
ADJ_RUNS=$ROOT/adjruns
mkdir -p "$ADJ_RUNS"
# shellcheck disable=SC2034 # read by review_adjudicate inside lib.sh
CONTROLLER_RUNS_DIR=$ADJ_RUNS
ADJ_TRAILER='Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>'
adj_baseline() { ADJ_H=$(git -C "$WT" rev-parse HEAD); ADJ_D=$(review_tree_digest "$WT"); }
adj_case() { # label, outcome, launch rc, write-last(0 absent|1 text|2 EMPTY) -> prints rc and verdict
  local label=$1 outcome=$2 launch=$3 write_last=$4 marker rc v
  marker=$ADJ_RUNS/$label.done
  # shellcheck disable=SC2034 # read by marker_is_ours inside lib.sh
  marker_before=absent
  printf 'EXIT=%s OUTCOME=%s\n' "$launch" "$outcome" > "$marker"
  rm -f -- "$ADJ_RUNS/$label.last.txt"
  case $write_last in
    1) printf 'the review text\n' > "$ADJ_RUNS/$label.last.txt" ;;
    # An EMPTY file is NOT the same as an absent one (CTL-146): pi writes empty
    # or whitespace-only text for a message cut off by its context window, so a
    # test that only distinguishes "exists" from "does not" certifies a run that
    # said nothing. `-s` (non-empty) is the discriminator, and this case is what
    # makes that visible -- measured: a surviving mutant of `-s` -> `-e` passed
    # the whole suite before this line existed.
    2) : > "$ADJ_RUNS/$label.last.txt" ;;
  esac
  review_adjudicate "$WT" "$marker" "$ADJ_H" "$ADJ_D" "$ADJ_TRAILER" "$launch" >/dev/null 2>&1
  rc=$?
  v=$(grep -o 'REVIEW-[A-Z-]*' "$marker" | tail -1)
  printf '%s %s\n' "$rc" "$v"
}
# A FRESH worktree for this block, so the earlier mutations above cannot leak in.
ADJ_WT=$ROOT/adjwt
git init -q -- "$ADJ_WT" || fail 'cannot create the adjudication worktree'
git -C "$ADJ_WT" config user.email reviewer@example.com
git -C "$ADJ_WT" config user.name Reviewer
git -C "$ADJ_WT" commit -q --allow-empty -m base || fail 'cannot create the adjudication base'
adj_wt=$WT # restore the shared name the blocks above use before this one
WT=$ADJ_WT

adj_baseline; equal "$(adj_case clean SUCCESS 0 1)" '0 ' 'a clean review must be clean (no verdict word)'
adj_baseline
git -C "$WT" commit -q --allow-empty -m "an easy fix under the reviewer's own trailer

$ADJ_TRAILER" || fail 'cannot create the reviewer fix'
equal "$(adj_case allowed-fix SUCCESS 0 1)" '0 REVIEW-FIXED-TREE' \
  'a commit under the reviewer trailer is an ALLOWED fix, not a modification'
adj_baseline
git -C "$WT" commit -q --allow-empty -m 'a commit with no trailer' || fail 'cannot create the foreign commit'
equal "$(adj_case foreign-commit SUCCESS 0 1)" '4 REVIEW-MODIFIED-TREE' \
  'a commit without the reviewer trailer is a modification'
adj_baseline
printf 'x\n' >> "$WT/uncommitted.txt"
equal "$(adj_case dirty-tree SUCCESS 0 1)" '4 REVIEW-MODIFIED-TREE' \
  'an uncommitted edit is a modification (no trailer can authorise it)'
# The non-tree verdicts. A success class needs REVIEW TEXT to be clean; a
# settled-but-not-success class is REVIEW-NOT-SETTLED; a nonzero launch passes
# its own status through and writes no verdict of its own.
adj_baseline
equal "$(adj_case no-report SUCCESS 0 0)" '2 REVIEW-NO-REPORT' \
  'a success class with no review text must not read clean'
equal "$(adj_case context-full CONTEXT-FULL 0 1)" '6 REVIEW-NOT-SETTLED' \
  'a settled non-success class must not read clean'
# CODE-EXIT is codex-impl.sh's OWN name for "exited 0" -- a codex review is
# never given --report, so that is its success class. A hardcoded SUCCESS-only
# whitelist would fail every real Codex review while passing this test (a
# measured near-value witness, CTL-126 point 3), so the class is pinned here.
equal "$(adj_case codex-exit CODE-EXIT 0 1)" '0 ' \
  "codex-impl's CODE-EXIT with review text is a settled success"
equal "$(adj_case codex-exit-no-text CODE-EXIT 0 0)" '2 REVIEW-NO-REPORT' \
  'CODE-EXIT with no review text is still REVIEW-NO-REPORT'
equal "$(adj_case nonzero SUCCESS 3 1)" '3 ' 'a nonzero launch passes its own status through'
# CTL-146. NO-REPORT is codex-impl.sh's word for "a --report path was given and
# the child wrote no file there", NOT a statement about the REVIEW TEXT: the
# launcher extracts the last `agent_message` into `<run>.last.txt` on every
# launch path. Measured 2026-12-23 (76 of 76 agent_messages in the stored streams
# are item.completed-wrapped, which is exactly what codex_extract_last_text reads).
# Today the class reaches the failure list first, so a review whose complete text
# IS on disk exits 6 REVIEW-NOT-SETTLED -- a FALSE FAILURE, and it also leaves NO
# verdict in the marker, which is why ctl-status could not report it. The text test
# must decide, not the class name; the ticket's own proposed fixture.
equal "$(adj_case no-report-with-text NO-REPORT 0 1)" '0 ' \
  'CTL-146: NO-REPORT with review text is a settled success (the text IS the report)'
# ... but WITHOUT text it must NOT become the final "the reviewer said nothing".
# NO-REPORT names an absent --report FILE, and AGC-64 records that the body may
# still be in `<run>.prime.md` or the worktree's own commits. Finalising it green
# is the defect above; finalising REVIEW-NO-REPORT certifies nothing while hiding
# where to look. Unsettled + the pointer is the only honest verdict.
equal "$(adj_case no-report-no-text NO-REPORT 0 0)" '6 REVIEW-NOT-SETTLED' \
  'CTL-146/AGC-64: NO-REPORT with no text is UNSETTLED, never a final "no report exists"'
equal "$(adj_case no-report-empty-text NO-REPORT 0 2)" '6 REVIEW-NOT-SETTLED' \
  'CTL-146: an EMPTY last.txt is no review text either (pi writes one for a cut-off message)'
equal "$(adj_case code-exit-empty-text CODE-EXIT 0 2)" '2 REVIEW-NO-REPORT' \
  'CTL-146: an EMPTY last.txt in a success class is REVIEW-NO-REPORT'
WT=$adj_wt

# --- 8. review_trailer: ONE mapping, and it must AGREE with job-check's -------
# The mapping used to exist THREE times (h-codex-review.sh, h-claude-review.sh,
# job-check.sh), and the wrappers' comments claimed they READ job-check's -- they
# did not. Only job-check's copy was exercised, so a drift there would have made
# every wrapper's `reviewer_commits_foreign` accept or refuse the wrong commits.
#
# AGC-53 REMOVED job-check's third copy: it now renders each route's trailer through
# `review_trailer`, so there is ONE spelling and no agreement to keep. The old check
# parsed job-check's own `case`, which no longer exists -- asserting source text would
# now pin where a string LIVES rather than whether the join works. So this asserts the
# stronger fact instead: job-check DELEGATES to the helper, for the audit path.
job_check=$SCRIPT_DIR/../job-check.sh
[[ -r $job_check ]] || fail 'job-check.sh is missing, so the delegation cannot be checked'
grep -qF -- "review_trailer \"\$audit_route\"" "$job_check" \
  || fail 'job-check.sh does not render its route trailer through review_trailer, so the two spellings can drift again'

# Every single-trailer route must render its EXACT trailer, not merely something non-empty.
# `[[ -n $got ]]` was too weak: a drifted arm still renders a string, so the
# `review-trailer-drift` mutant (an extra `claude)` line printing the wrong address) survived
# it, and the lane caught that. The expected text is stated here, one row per route, so a
# drift in ANY arm changes a value this test compares -- which is the property the mutant
# probe exists to prove.
while IFS='|' read -r route want; do
  got=$(review_trailer "$route") || fail "review_trailer refused route $route, which job-check knows"
  [[ $got == "$want" ]] || fail "review_trailer($route) is '$got', not '$want'"
done <<'ROWS'
luna|Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>
sol|Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>
claude|Co-Authored-By: Claude Code <noreply@anthropic.com>
deepseek|Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>
deepseek-volker|Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>
deepseek-pi-github2|Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>
opencode|Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>
ROWS
# A refusal is asserted POSITIVELY: `review_trailer any && fail ...` only fires when the
# caller SUCCEEDS, so a wrongly-refusing function would leave the line as a bare `&&` and
# it passed by falling through. `if` reaches `fail` on both branches.
if review_trailer any >/dev/null 2>&1; then
  fail 'review_trailer accepted route any, which has no single trailer'
fi
if review_trailer made-up >/dev/null 2>&1; then
  fail 'review_trailer accepted an unknown route'
fi

echo 'PASS review-adjudication: tree state and its index leg, marker ownership, outcome class, reviewer-trailer separation, verdict placement and refusal, and the seven verdicts review_adjudicate returns'
