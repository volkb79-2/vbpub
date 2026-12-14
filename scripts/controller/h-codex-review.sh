#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Start an independent Codex review; the prompt must require read-only review behavior.
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2
export CODEX_ROUTE=sol
export CODEX_MODEL=${CODEX_REVIEW_MODEL:?CODEX_REVIEW_MODEL is not set: it comes from scripts/controller/.env.controller}
export CODEX_EFFORT=${CODEX_REVIEW_EFFORT:?CODEX_REVIEW_EFFORT is not set: it comes from scripts/controller/.env.controller}
export CODEX_HOME_OVERRIDE=${CODEX_HOME_REVIEW:-"$HOME/.codex"}
export CODEX_RUN_MODE=review
exec "$SCRIPT_DIR/codex-impl.sh" "$@"
