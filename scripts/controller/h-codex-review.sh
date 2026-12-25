#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Start an independent Codex review AND adjudicate what it did (A4/AGC-10).
#
# WHY THIS NO LONGER `exec`s. Until 2026-12-14 this was a four-line shim:
# `exec codex-impl.sh` with the review role exported. An `exec` replaces this
# process, so NO code of this wrapper can run after the child settles -- which
# meant a Codex review could modify the reviewed tree, or settle in a class that
# is not a success, and every consumer (`job-check`, `ctl-status`, `job-status`)
# would still read the run GREEN. Only `h-pi-review.sh` adjudicated, because pi
# review holds no write tool and its wrapper therefore owns the report.
#
# The reviewer here DOES hold write authority, and the operator (2026-12-13)
# explicitly allows an easy fix under the reviewer's own trailer. So the rule
# this wrapper applies is NOT pi's "any change is a defect": a change is judged
# by WHO made it. `review_adjudicate` (lib.sh) is the one implementation, shared
# with h-claude-review.sh, and it distinguishes
#   REVIEW-FIXED-TREE       -- every added commit carries this route's trailer
#   REVIEW-MODIFIED-TREE    -- anything else (unknown author, working-tree edit,
#                              a branch switch, another trailer's commit)
#   REVIEW-NO-REPORT        -- settled in a success class with no review text
#   REVIEW-NOT-SETTLED      -- settled in a class that is not a success class
# Each is written beside codex-impl.sh's own `EXIT=` line, so a reader that
# samples line 1 alone still sees the verdict in the file.
#
# The trailer is NOT restated here: `job-check.sh:95-120` owns the route ->
# exact-trailer mapping (`sol` for this route), and this wrapper reads through
# the same case rather than carrying a second copy (the CTL-126 hazard).
#
# Exit codes: 0 clean; 4 REVIEW-MODIFIED-TREE; 2 REVIEW-NO-REPORT; 6
# REVIEW-NOT-SETTLED; 2 usage/refusal before anything launched; otherwise the
# child's own status, unchanged.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
controller_init || exit 2

usage() {
  echo "usage: $0 <worktree> <absolute-prompt-file> <run-name> [--report <absolute-path>] [--detach]" >&2
  exit 2
}
[[ $# -ge 3 ]] || usage
worktree=$(realpath -e -- "$1" 2>/dev/null) || { echo "h-codex-review: no such worktree: $1" >&2; exit 2; }
name=$3
# A detached launch hands the record to a pane: this process cannot adjudicate
# a review it does not wait for, so it says so instead of reporting a verdict
# it never took.
for arg in "$@"; do
  [[ $arg == --detach ]] && {
    echo 'h-codex-review: --detach cannot adjudicate a review; run it in the foreground (ctl review -H codex without --detach)' >&2
    exit 2
  }
done


CODEX_ROUTE=sol
export CODEX_ROUTE
export CODEX_MODEL=${CODEX_REVIEW_MODEL:?CODEX_REVIEW_MODEL is not set: it comes from scripts/controller/.env.controller}
export CODEX_EFFORT=${CODEX_REVIEW_EFFORT:?CODEX_REVIEW_EFFORT is not set: it comes from scripts/controller/.env.controller}
export CODEX_HOME_OVERRIDE=${CODEX_HOME_REVIEW:-"$HOME/.codex-github2"}
# THIS SHIM IS THE REVIEW ENTRY POINT, so review is the role it launches under,
# whatever the caller's environment said. That is the AGC-9 fix and it is
# unchanged by `AGENT_ROLE`: before `agent_role` existed, `export CODEX_RUN_MODE=review`
# simply overwrote a caller's `implementer`; with two selectors that disagree
# being a REFUSAL (AGC-10), the override has to be taken back by name rather
# than left to look like a conflict. A caller who really wants an implementer
# run uses the JOB entry point -- that is what `ctl job -H codex` is.
unset AGENT_ROLE CODEX_RUN_MODE
export CODEX_RUN_MODE=review

out=${CONTROLLER_RUNS_DIR:?CONTROLLER_RUNS_DIR is not configured (see .env.controller)}
marker=$out/$name.done
# The lib contract: `marker_before` is the marker's mtime BEFORE the launch, or
# `absent`. Every helper below reads it from this scope.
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
  echo "h-codex-review: $worktree is not a git checkout, so the review cannot be adjudicated; the launch proceeds and the run is marked ADJUDICATION-SKIPPED" >&2
fi
reviewer_trailer=$(review_trailer "$CODEX_ROUTE") || {
  echo "codex: the route $CODEX_ROUTE has no known trailer, so a change it makes cannot be
recognised as its own; refusing rather than guessing" >&2
  exit 2
}

# Run the child in THIS process's lifetime (not exec), capture its status, then
# adjudicate. `|| rc=$?` keeps a nonzero status without aborting under -e-free
# `set -uo pipefail`.
rc=0
"$SCRIPT_DIR/codex-impl.sh" "$@" || rc=$?
if [[ -n $before_digest ]]; then
  review_adjudicate "$worktree" "$marker" "$before_head" "$before_digest" "$reviewer_trailer" "$rc"
  exit $?
fi
# No adjudication was possible: record that fact so the run is not green by
# silence (the same rule as every other verdict in this wrapper).
review_verdict_line "$marker" ADJUDICATION-SKIPPED || true
exit "$rc"
