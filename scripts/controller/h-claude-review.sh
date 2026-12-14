#!/usr/bin/env bash
# shellcheck source=lib.sh
# Start an independent Claude review (AGC-17). Same shape as codex-review.sh: it
# sets the REVIEW role facts and hands off to h-claude-job.sh, so the record and
# the contract are shared with every other harness.
#
# A role is a PROMPT, never a sandbox (operator 2026-12-13): the read-only
# instruction lives in the appended rule paragraph, not in a narrowed tool set.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
controller_init || exit 2
export CLAUDE_JOB_ROUTE=claude
export CLAUDE_JOB_EFFORT=${CLAUDE_REVIEW_EFFORT:?CLAUDE_REVIEW_EFFORT is not set: it comes from scripts/controller/.env.controller}
export CLAUDE_JOB_ROLE=review
exec "$SCRIPT_DIR/h-claude-job.sh" "$@"
