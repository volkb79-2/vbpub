#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Start an independent Claude review AND adjudicate what it did (A4/AGC-10).
# Same shape as h-codex-review.sh: the shared `review_adjudicate` in lib.sh is
# the ONE implementation, so the rule for a reviewer that CAN write is stated
# once -- a change under the reviewer's own trailer is REVIEW-FIXED-TREE, any
# other change is REVIEW-MODIFIED-TREE, an unsettled class is REVIEW-NOT-SETTLED
# and a success class with no report is REVIEW-NO-REPORT.
#
# WHY NOT `exec` (the change from 2026-12-14): an `exec` cannot run code after
# its child settles, so this wrapper could not adjudicate anything and a Claude
# review that modified the tree or never settled read GREEN to every consumer.
#
# A role is a PROMPT, never a sandbox (operator 2026-12-13): the read-only
# instruction lives in the appended rule paragraph, not in a narrowed tool set.
#
# Exit codes: 0 clean; 4 REVIEW-MODIFIED-TREE; 2 REVIEW-NO-REPORT; 6
# REVIEW-NOT-SETTLED; 2 usage/refusal before anything launched; otherwise the
# child's own status, unchanged.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
controller_init || exit 2

usage() {
  echo "usage: $0 <worktree> <absolute-prompt-file> <run-name> [--report <absolute-path>] [--resume <session-id>]" >&2
  exit 2
}
[[ $# -ge 3 ]] || usage
worktree=$(realpath -e -- "$1" 2>/dev/null) || { echo "h-claude-review: no such worktree: $1" >&2; exit 2; }
name=$3
for arg in "$@"; do
  [[ $arg == --detach ]] && {
    echo 'h-claude-review: --detach cannot adjudicate a review; run it in the foreground (ctl review -H claude without --detach)' >&2
    exit 2
  }
done

# The route's ONE trailer line, read from job-check.sh's mapping -- not restated.
review_trailer_for_route() {
  local route=$1
  case $route in
    sol) printf 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>' ;;
    luna) printf 'Co-Authored-By: Codex gpt-6-luna <noreply@openai.com>' ;;
    claude) printf 'Co-Authored-By: Claude Code <noreply@anthropic.com>' ;;
    *) printf 'Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>' ;;
  esac
}

export CLAUDE_JOB_ROUTE=claude
export CLAUDE_JOB_EFFORT=${CLAUDE_REVIEW_EFFORT:?CLAUDE_REVIEW_EFFORT is not set: it comes from scripts/controller/.env.controller}
export CLAUDE_JOB_ROLE=review

out=${CONTROLLER_RUNS_DIR:?CONTROLLER_RUNS_DIR is not configured (see .env.controller)}
marker=$out/$name.done
# shellcheck disable=SC2034 # read by review_adjudicate's helpers inside lib.sh
marker_before=$(stat -c %y -- "$marker" 2>/dev/null || printf 'absent')
# A wrapper that cannot RECORD the tree cannot adjudicate it. Recording fails
# only when the path is not a git checkout; the launch itself does not need one
# (several fixtures and a plain directory are honest callers), so this reports
# NO adjudication instead of refusing a review that used to work. The verdict
# word is then ADJUDICATION-SKIPPED, which no reader mistakes for a pass.
before_head=$(git -C "$worktree" --no-optional-locks rev-parse HEAD 2>/dev/null) || before_head=''
before_digest=''
[[ -n $before_head ]] && before_digest=$(review_tree_digest "$worktree")
if [[ -z $before_digest ]]; then
  echo "h-claude-review: $worktree is not a git checkout, so the review cannot be adjudicated; the launch proceeds and the run is marked ADJUDICATION-SKIPPED" >&2
fi
reviewer_trailer=$(review_trailer_for_route "$CLAUDE_JOB_ROUTE")

rc=0
"$SCRIPT_DIR/h-claude-job.sh" "$@" || rc=$?
if [[ -n $before_digest ]]; then
  review_adjudicate "$worktree" "$marker" "$before_head" "$before_digest" "$reviewer_trailer" "$rc"
  exit $?
fi
# No adjudication was possible: record that fact so the run is not green by
# silence (the same rule as every other verdict in this wrapper).
review_verdict_line "$marker" ADJUDICATION-SKIPPED || true
exit "$rc"
