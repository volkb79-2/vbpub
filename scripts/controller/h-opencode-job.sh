#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Launch an OpenCode job and persist the event stream and last assistant text.
# Usage: opencode-impl.sh <worktree> <prompt-file> <run-name>
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2
[[ $# == 3 ]] || { echo "usage: $0 <worktree> <prompt-file> <run-name>" >&2; exit 2; }
worktree=$(realpath -e -- "$1") || exit 2
prompt=$(realpath -e -- "$2") || exit 2
name=$3
[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || { echo "invalid run name: $name" >&2; exit 2; }
opencode_bin=${OPENCODE_COMMAND:?OPENCODE_COMMAND is not set: it comes from scripts/controller/.env.controller (opencode in the shipped default)}
# THE MODEL ID COMES FROM CONFIG, NEVER FROM A LITERAL HERE (operator rule
# 2026-12-25: "the model name only occurs on config, it should not be in
# scripts!"). Two config sources, in precedence order: a caller's
# `OPENCODE_MODEL` is a FULL `provider/model` and wins outright (unchanged
# documented override); otherwise the id is composed
# `$OPENCODE_PROVIDER/$OPENCODE_MODEL_ID`, both from `.env.controller`, so a
# rename touches config only. Both are `${VAR:?}` -- a missing value REFUSES
# naming the variable and its file, rather than launching a run against a model
# nobody chose.
if [[ -n ${OPENCODE_MODEL:-} ]]; then
  model=$OPENCODE_MODEL
else
  provider=${OPENCODE_PROVIDER:?OPENCODE_PROVIDER is not set: it comes from scripts/controller/.env.controller (opendesign_github2 in the shipped default)}
  model_id=${OPENCODE_MODEL_ID:?OPENCODE_MODEL_ID is not set: it comes from scripts/controller/.env.controller (the route model id for the configured provider)}
  model=$provider/$model_id
fi

# A3/CTL-37: ONE run name carries ONE run. This wrapper used to write its records
# without ever claiming the name, so a second launch -- or any other wrapper -- could
# truncate a LIVE run's jsonl/err under the same name. Claim before the first write,
# like h-claude-job.sh and h-codex-job.sh do.
out=${CONTROLLER_RUNS_DIR:?CONTROLLER_RUNS_DIR is not configured (see .env.controller)}
mkdir -p -- "$out" || exit 2
controller_run_claim "$name" || exit 2
# WHO owns the name now (REVIEW-2026-12-14 holistic, BLOCKING 3). The claim takes the
# kernel lock but leaves the previous owner's pid in the lock file, so a reader cannot
# tell a live run from a leftover record. pi/codex record their identity here
# (`h-pi-job.sh:1590`, `h-codex-job.sh:531`); this wrapper did not.
controller_run_record_owner
# A stale terminal record must not outlive the launch for the same reason as in
# h-claude-job.sh: a reader would take the PREVIOUS run's OUTCOME as this run's.
rm -f -- "$out/$name.done"

# The worktree and the route facts, recorded BEFORE the child starts: the record and the
# run cannot disagree, and job-check.sh can name the tree the run was given.
printf '%s\n' "$worktree" > "$out/$name.wt"
printf 'harness=opencode model=%s\n' "$model" > "$out/$name.route"

if (cd -- "$worktree" && nice "$opencode_bin" run -m "$model" --auto --format json --title "$name" "$(<"$prompt")" \
  > "$out/$name.jsonl" 2> "$out/$name.err"); then
  rc=0
else
  rc=$?
fi
python3 - "$out/$name.jsonl" > "$out/$name.last.txt" <<'PY' 2>/dev/null || true
import json, sys
last = ""
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    value = event.get("text") or (event.get("part") or {}).get("text") or ""
    if value:
        last = value
print(last)
PY
printf 'EXIT=%s\n' "$rc" > "$out/$name.done"
controller_run_release
exit "$rc"
