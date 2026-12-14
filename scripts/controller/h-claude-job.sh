#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Launch one NON-INTERACTIVE Claude Code job (AGC-17) and persist the same run
# record the other harnesses write.
# Usage: h-claude-job.sh <worktree> <absolute-prompt-file> <run-name> [--report <absolute-path>] [--resume <session-id>]
#
# WHY THIS EXISTS. Claude was the one harness with no job entry point: `ctl job`
# accepted pi, codex and opencode and refused claude BY NAME, so every Claude
# worker had to be launched by hand through the interactive helpers. "Every
# harness carries every role" was false on day one. This wrapper gives Claude the
# same contract as pi-impl.sh/codex-impl.sh:
#
#   <run>.done       `EXIT=<n> OUTCOME=<class>` (the first line, like the others)
#   <run>.jsonl      the harness's own event stream (here: stream-json)
#   <run>.last.txt   the last assistant text, derived from that stream
#   <run>.err        stderr
#   <run>.wt         the worktree, so a reader needs no caller
#   <run>.route      the resolved harness/account/model tuple
#   <run>.lock       the name lock (controller_run_claim; a live owner refuses a second launch)
#
# STARTED IN ITS OWN DETACHED TMUX PANE (record section 14.3). An agent must
# outlive the controller's pane: closing the controller costs its session and
# nothing else. `--detach` does that; without it the process runs in the caller's
# terminal (a test, or a controller that deliberately waits).
#
# THE MODEL IS A REAL ID. claude-od refuses the retired tier words on --model and
# refuses an unpinned session, so the id here comes from the settings file's
# ANTHROPIC_MODEL, never from a tier alias. This wrapper passes NO --model: the
# launcher's own pin is the single source (DEC-002/DEC-006).
#
# Exit codes: 0 the child exited 0 and (with --report) the report exists;
# 2 usage, an unreadable worktree/prompt, an invalid run name, or a run name
# already owned by a live wrapper (nothing launched); 3 the worktree is not a git
# checkout; 4 NO-REPORT (the child exited 0 but the expected report is absent);
# otherwise the child's own exit status.
#
# Outcome classes follow pi-impl.sh's vocabulary so one reader can serve all
# harnesses: SUCCESS, NO-REPORT, ERROR (a nonzero child exit), UNCOMMITTED (exit
# 0 with a dirty tree), CONTEXT-FULL (a stream whose last event is a
# API-error/limit stop), USAGE-LIMIT is NOT claimed here — Claude's own stream
# does not distinguish a provider 402, so an unexplained nonzero exit stays ERROR
# rather than inventing a class the stream does not prove.
#
# Test seams: CLAUDE_JOB_CLAUDE (the launcher; default `claude`), CLAUDE_JOB_EXTRA
# (one extra argv element per line), CLAUDE_JOB_TIMEOUT_SECONDS.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
controller_init || exit 2

usage() { echo "usage: $0 <worktree> <prompt-file> <run-name> [--report <path>] [--resume <session-id>] [--detach]" >&2; exit 2; }

worktree='' prompt='' name='' report='' resume='' detach=0
[[ $# -ge 3 ]] || usage
worktree=$(realpath -e -- "$1" 2>/dev/null) || { echo "h-claude-job: no such worktree: $1" >&2; exit 2; }
prompt=$(realpath -e -- "$2" 2>/dev/null) || { echo "h-claude-job: no such prompt file: $2" >&2; exit 2; }
name=$3; shift 3
# The legacy name grammar, shared with pi-impl.sh and codex-impl.sh: a name is a
# file stem, so it may not contain a path separator or `..`.
[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || { echo "h-claude-job: invalid run name: $name" >&2; exit 2; }
while (($#)); do
  case $1 in
    # --report names a file the AGENT is expected to WRITE, so it does not exist
    # yet: `realpath -e` (which requires the target) would refuse every honest
    # use. `-m` canonicalises a path that need not exist, and the absolute-path
    # check is what a reader needs.
    --report) [[ $# -ge 2 ]] || usage
      [[ $2 == /* ]] || { echo "h-claude-job: --report needs an absolute path: $2" >&2; exit 2; }
      report=$(realpath -m -- "$2") || exit 2; shift 2 ;;
    --resume) [[ $# -ge 2 ]] || usage; resume=$2; shift 2 ;;
    --detach) detach=1; shift ;;
    *) usage ;;
  esac
done
git -C "$worktree" rev-parse --git-dir >/dev/null 2>&1 || { echo "h-claude-job: not a git checkout: $worktree" >&2; exit 3; }
[[ -r $prompt ]] || { echo "h-claude-job: unreadable prompt: $prompt" >&2; exit 2; }

out=${CONTROLLER_RUNS_DIR:?CONTROLLER_RUNS_DIR is not configured (see .env.controller)}
mkdir -p -- "$out" || exit 2
claude_bin=${CLAUDE_JOB_CLAUDE:-claude}

# One run name carries one run: a live owner refuses this launch before any file
# is touched, so a second launch can never overwrite a running run's records.
controller_run_claim "$name" || exit 2

if ((detach)); then
  # A pane of its own, NOT the controller's: closing the controller must not kill
  # the work (record 14.3). remain-on-exit keeps the output readable after the
  # child ends. The pane name is the run name, so `tmux list-panes` finds it.
  command -v tmux >/dev/null 2>&1 || { echo "h-claude-job: --detach needs tmux on PATH" >&2; controller_run_release; exit 2; }
  tmux new-session -d -s "$name" -n "$name" "$0" "$worktree" "$prompt" "$name" \
    ${report:+--report "$report"} ${resume:+--resume "$resume"} || {
    echo "h-claude-job: could not start the detached pane $name" >&2; controller_run_release; exit 2; }
  tmux set-option -p -t "$name" remain-on-exit on 2>/dev/null || true
  printf 'DETACHED pane=%s run=%s\n' "$name" "$name"
  # The pane owns the lock now; this invocation must not hold it while exiting.
  controller_run_release
  exit 0
fi

# The model and route facts: the launcher's own settings pin, so the record and
# the run cannot disagree. A launcher that does not expose them leaves both
# fields `unknown` rather than inventing a name. CLAUDE_JOB_ROUTE/EFFORT and the
# account are CONFIG keys, so they come from .env.controller, never from an
# inline fallback (the rule test-config-centralized.sh enforces).
# ANTHROPIC_MODEL is REQUIRED, not defaulted: an unpinned session is exactly what
# claude-od refuses at launch (CTL-122), and recording `unknown` as the model of a
# run that DID pin one would make the record lie about what ran.
model=${ANTHROPIC_MODEL:?ANTHROPIC_MODEL is not set: the launcher pins the real model id (CTL-122)}
route=${CLAUDE_JOB_ROUTE:?CLAUDE_JOB_ROUTE is not configured (see .env.controller)}

prompt_text=$(cat -- "$prompt") || { echo "h-claude-job: cannot read $prompt" >&2; controller_run_release; exit 2; }
: > "$out/$name.jsonl"
: > "$out/$name.err"
: > "$out/$name.events"
printf '%s\n' "$worktree" > "$out/$name.wt"
printf 'harness=claude route=%s account=%s model=%s effort=%s\n' \
  "$route" "${CLAUDE_OD_ACCOUNT:?CLAUDE_OD_ACCOUNT is not configured (see .env.controller)}" \
  "$model" "${CLAUDE_JOB_EFFORT:?CLAUDE_JOB_EFFORT is not configured (see .env.controller)}" > "$out/$name.route"

# The child must not inherit the name-lock descriptor: a claude process can
# outlive a killed wrapper, and an inherited flock is what strands a run name
# ('owned by pid <dead>' forever). Same rule as pi-impl.sh and codex-impl.sh.
extra=()
if [[ -n ${CLAUDE_JOB_EXTRA:-} ]]; then
  while IFS= read -r line; do
    [[ -n $line ]] && extra+=("$line")
  done <<< "${CLAUDE_JOB_EXTRA}"
fi
resume_args=()
[[ -n $resume ]] && resume_args=(--resume "$resume")

# stream-json gives a machine stream (the record contract); --verbose is required
# by claude for stream-json in print mode. --bare is NOT used: hooks stay, so a
# job sees the same context notes an interactive session would.
child_args=(--print --output-format stream-json --verbose)
((${#resume_args[@]})) && child_args+=("${resume_args[@]}")
((${#extra[@]})) && child_args+=("${extra[@]}")

controller_launched=1
# The lock is held by THIS wrapper for the whole run, and is released in the EXIT
# trap. `controller_close_ownership_fds` only matters for a child that must not
# INHERIT the descriptor -- and it must be called in the child's subshell, not
# here: called in the wrapper it closes the wrapper's own lock, which makes the
# run name claimable while the run is live (measured 2026-12-14: the "held name"
# case caught exactly that). pi-impl.sh gets this right by calling it inside the
# launch subshell.
trap 'controller_run_release' EXIT
# stdin is /dev/null, deliberately. `--print` takes the prompt from ARGV, so the
# child must never read the caller's stdin: a wrapper launched from a terminal
# (or from a pipe) would otherwise block forever waiting for input the prompt
# already supplied. Measured 2026-12-14: without this the first test hung.
if (cd -- "$worktree" && \
  nice "$claude_bin" "${child_args[@]}" -- "$prompt_text" \
  < /dev/null > "$out/$name.jsonl" 2> "$out/$name.err"); then
  rc=0
else
  rc=$?
fi

# The last assistant text, derived from the stream by ONE parser (CTL-38: a
# `.last.txt` is always derived, never a second write of the same truth).
python3 - "$out/$name.jsonl" > "$out/$name.last.txt" 2>/dev/null <<'PY' || : > "$out/$name.last.txt"
import json, sys
last = ""
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    msg = event.get("message") or {}
    if event.get("type") == "assistant":
        for part in msg.get("content") or ():
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                last = part["text"]
print(last)
PY

outcome=SUCCESS
if ((rc != 0)); then
  outcome=ERROR
elif [[ -z $(git -C "$worktree" status --porcelain 2>/dev/null) ]] && [[ -n $report && ! -e $report ]]; then
  # A clean tree with no report is the NO-REPORT class: the work the caller asked
  # for is not evidenced. A DIRTY tree with no report is UNCOMMITTED instead --
  # the agent did work, it just has not landed it.
  outcome=NO-REPORT
elif [[ -n $report && ! -e $report ]]; then
  outcome=NO-REPORT
elif [[ -n $(git -C "$worktree" status --porcelain 2>/dev/null) ]]; then
  outcome=UNCOMMITTED
fi

printf 'EXIT=%s OUTCOME=%s HARNESS=claude MODEL=%s\n' "$rc" "$outcome" "$model" > "$out/$name.done"
controller_run_release
[[ $outcome == NO-REPORT ]] && exit 4
exit "$rc"
