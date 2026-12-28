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
# THE ROLE IS A PROMPT (AGC-17's remainder, AGC-14's shape). Every launch appends
# the mode's fixed rule paragraph from the shared template set
# (`implementer-prompt-rules.md`, or `review-prompt-rules.md` when
# CLAUDE_JOB_ROLE=review), exactly as pi-impl.sh and codex-impl.sh do; a launcher
# that cannot read the paragraph refuses the launch instead of starting an agent
# with no role contract. One shared line is written FOR the Codex routes -- the
# provenance trailer example -- so this wrapper renders it to the trailer a
# Claude run actually carries (`Co-Authored-By: Claude <pinned model>`), and
# refuses if that example is no longer present rather than appending a
# falsehood about the run's own commits.
#
# NOT appended: the E-021 implementer yield block. It is rendered for the pi and
# codex context extensions; a Claude job has no equivalent enforcement (AGC-14
# item 5), so claiming it here would instruct an agent about a mechanism it does
# not have.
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

# The role and its rule paragraph are validated BEFORE the name is claimed or a
# pane is started: a detach that reported `DETACHED` for a launch whose child
# will refuse is a false success, and the whole point of appending the paragraph
# is that a launch without it is not this wrapper's contract.
# The selector is `AGENT_ROLE` for every harness (AGC-10); `CLAUDE_JOB_ROLE`
# remains its one-release alias and `h-claude-review.sh` still sets it, so a
# review launched through that shim and one launched with `AGENT_ROLE=reviewer`
# are the same role. `agent_role` refuses two selectors that disagree instead of
# resolving by precedence, and answers `reviewer` for the older `review` spelling.
role=$(agent_role claude implementer) || { echo 'h-claude-job: the launch role is not a usable role' >&2; exit 2; }
# The role paragraph is selected by the ROLE, not by the alias spelling, so the
# wiring points below cannot drift from `AGENT_ROLE`'s sense of these names.
# The flat md files are the no-agctl fallback/rollback (a deployed flat tree has no
# agctl/src beside it); the packaged templates through ctl-templates.py are primary.
rule_file=$SCRIPT_DIR/implementer-prompt-rules.md
case $role in
  reviewer) rule_file=$SCRIPT_DIR/review-prompt-rules.md ;;
  # The role decides the PARAGRAPH (AGC-10): a series review states a whole-diff
  # scope, which is a different text and not a different mode.
  series-reviewer) rule_file=$SCRIPT_DIR/series-review-prompt-rules.md ;;
esac
if [[ ! -r $rule_file ]]; then
  echo "h-claude-job: $role prompt rule file is missing or unreadable: $rule_file" >&2
  echo '  every launch appends its fixed rule paragraph; a prompt without it is not the contract this wrapper promises' >&2
  exit 2
fi

out=${CONTROLLER_RUNS_DIR:?CONTROLLER_RUNS_DIR is not configured (see .env.controller)}
mkdir -p -- "$out" || exit 2
claude_bin=${CLAUDE_JOB_CLAUDE:-claude}
claude_launch=("$claude_bin")

# One run name carries one run: a live owner refuses this launch before any file
# is touched, so a second launch can never overwrite a running run's records.
controller_run_claim "$name" || exit 2
# WHO owns the name now (REVIEW-2026-12-14 holistic, BLOCKING 3). The claim takes the
# kernel lock, but until this call the lock file still carries the PREVIOUS owner's
# pid, so `job-check` could not tell a live run from a leftover record, and a stale
# `.done` below stayed readable as the current run's outcome. pi/codex record their
# identity here (`h-pi-job.sh:1590`, `h-codex-job.sh:531`); this wrapper did not.
controller_run_record_owner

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
# --- CTL-238: the limit-aware route picker -----------------------------------
# A FRESH launch that names no ANTHROPIC_MODEL / CLAUDE_OD_ACCOUNT of its own
# may let the probe-free picker (`ctl-pick.py`) name them from the role's
# selection policy. A caller-named model/account (which includes the explicit
# values h-claude-review.sh exports: CLAUDE_JOB_ROLE, CLAUDE_JOB_EFFORT,
# CLAUDE_JOB_ROUTE) and a resume keep the configured values untouched. No shipped
# selection policy admits an anthropic or claude route today, so for the shipped
# defaults the picker answers a codex/opendesign account that this wrapper does
# not serve: ONE explanation line is printed and the static default stays. The
# picker never fails a launch.
pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
case $pick_enabled in on|off) ;; *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; controller_run_release; exit 2 ;; esac
if [[ $pick_enabled == on && -z $resume ]] \
  && [[ $(agent_role_origin ANTHROPIC_MODEL) != caller && $(agent_role_origin CLAUDE_OD_ACCOUNT) != caller \
     && $(agent_role_origin CLAUDE_JOB_ROUTE) != caller && $(agent_role_origin CLAUDE_JOB_EFFORT) != caller ]]; then
  pick_json=''
  if pick_json=$(controller_pick_query "$role" new 0); then
    pick_account=$(controller_pick_field "$pick_json" account)
    pick_model=$(controller_pick_field "$pick_json" model)
    pick_applied=0
    pick_skip=''
    pick_od_account=''
    case $pick_account in
      opendesign:volker|opendesign:github2)
        pick_od_account=${pick_account#opendesign:}; pick_applied=1 ;;
      anthropic:*)
        pick_od_account=''; pick_applied=1 ;;
      '') pick_skip='the picker answered without an account' ;;
      *) pick_skip="account $pick_account is not a Claude route (anthropic:<x> or opendesign:<x>)" ;;
    esac
    if (( pick_applied == 1 )) && [[ -z $pick_model ]]; then
      pick_skip='the picker answered without a model'; pick_applied=0
    fi
    if (( pick_applied == 1 )); then
      # The picked tuple applies to THIS launch only. The account reaches the run
      # record and the purpose-built claude-od launcher the same way
      # claude-window.sh does: `env CLAUDE_OD_ACCOUNT=<acct> claude-od` for an
      # Open Design account, plain `claude` for an anthropic one. CLAUDE_JOB_CLAUDE
      # (the test seam) always wins: when a caller named a launcher, that launcher
      # runs and the account is only recorded.
      if [[ -n $pick_od_account ]]; then
        CLAUDE_OD_ACCOUNT=$pick_od_account
        export CLAUDE_OD_ACCOUNT
        if [[ -z ${CLAUDE_JOB_CLAUDE:-} ]]; then
          claude_launch=(env "CLAUDE_OD_ACCOUNT=$pick_od_account" claude-od)
        fi
      fi
      ANTHROPIC_MODEL=$pick_model
      export ANTHROPIC_MODEL
      pick_receipt=$(controller_pick_receipt "$pick_json")
      [[ -z $pick_receipt ]] || printf '%s\n' "$pick_receipt" >&2
    else
      printf 'claude-job: picker chose %s, but %s; keeping the configured static default\n' \
        "${pick_account:-<none>}" "${pick_skip:-the route is not expressible}" >&2
    fi
  fi
fi

model=${ANTHROPIC_MODEL:?ANTHROPIC_MODEL is not set: the launcher pins the real model id (CTL-122)}
route=${CLAUDE_JOB_ROUTE:?CLAUDE_JOB_ROUTE is not configured (see .env.controller)}

# The composed prompt (AGC-17's remainder): the caller's brief, then the mode's
# rule paragraph. The RENDERED paragraph varies only in the trailer example the
# shared file carries for the Codex routes; everything else is verbatim, so one
# template still owns the contract for every harness (AGC-14's wanted shape).
prompt_text=$(cat -- "$prompt") || { echo "h-claude-job: cannot read $prompt" >&2; controller_run_release; exit 2; }
controller_rules_text "$rule_file" rules_text
codex_trailer_line='Co-Authored-By: Codex deepseek-v4.1-flash <noreply@openai.com>'
# The Claude trailer is the estate's established shape and the ONE string
# `job-check.sh`'s `claude` route accepts; the pinned model stays in `.route`
# and `.done`, where a reader (and the attribution rule) expects it.
claude_trailer_line='Co-Authored-By: Claude Code <noreply@anthropic.com>'
if [[ $rules_text == *"$codex_trailer_line"* ]]; then
  # Quoted substitutions: bash 5.2 expands an unquoted `&` to the matched text.
  rules_text=${rules_text//"$codex_trailer_line"/"$claude_trailer_line"}
elif [[ $rules_text == *'Co-Authored-By:'* ]]; then
  # A rule file that talks about trailers but no longer names the example this
  # wrapper knows is a drifted template: refuse rather than append instructions
  # pointing a Claude run at a Codex trailer.
  echo "h-claude-job: $rule_file mentions a trailer but not the example this wrapper renders" >&2
  echo '  update the rendering here with the template change instead of appending a stale paragraph' >&2
  controller_run_release; exit 2
fi
printf -v prompt_text '%s\n%s' "$prompt_text" "$rules_text"
# A STALE `.done` MUST NOT SURVIVE THE TRUNCATION (BLOCKING 3). The three streams are
# emptied here, but the terminal record was left standing: while this run was live, a
# reader that had not noticed the new launch read the PREVIOUS run's `OUTCOME` as
# current. pi removes it at launch (`h-pi-job.sh:1617`); this wrapper did not. Removing
# it AFTER the claim is safe -- a live owner refuses the claim above, so this name is
# this invocation's alone from here on.
rm -f -- "$out/$name.done"
: > "$out/$name.jsonl"
: > "$out/$name.err"
: > "$out/$name.events"
printf '%s\n' "$worktree" > "$out/$name.wt"
printf 'harness=claude route=%s account=%s model=%s effort=%s role=%s\n' \
  "$route" "${CLAUDE_OD_ACCOUNT:?CLAUDE_OD_ACCOUNT is not configured (see .env.controller)}" \
  "$model" "${CLAUDE_JOB_EFFORT:?CLAUDE_JOB_EFFORT is not configured (see .env.controller)}" \
  "$role" > "$out/$name.route"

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
  nice "${claude_launch[@]}" "${child_args[@]}" -- "$prompt_text" \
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
else
  # IS THE TREE CLEAN? Ask git and CHECK ITS STATUS (REVIEW-2026-12-14 holistic,
  # BLOCKING 4: "treats a failed `git status` with empty stdout as clean"). The old
  # shape read `$(git ... status --porcelain 2>/dev/null)` and treated EMPTY output as
  # clean -- but a FAILED status also prints nothing on stdout. Measured 2026-12-18:
  # `git status --porcelain` in a repo whose .git is unreadable exits 128 with empty
  # stdout, so a broken tree read as CLEAN and the run was classified as if the agent
  # had left nothing behind. `lib.sh:1361` already gets this right (`|| return 1`).
  tree_state='unknown'
  if tree_status=$(git -C "$worktree" --no-optional-locks status --porcelain 2>/dev/null); then
    if [[ -z $tree_status ]]; then tree_state='clean'; else tree_state='dirty'; fi
  fi
  if [[ $tree_state == unknown ]]; then
    # Cannot tell clean from dirty, so cannot tell NO-REPORT from UNCOMMITTED. Say
    # so in the record instead of picking one; the exit status stays the child's.
    outcome=UNKNOWN-TREE
  elif [[ $tree_state == clean && -n $report && ! -e $report ]]; then
    # A clean tree with no report is the NO-REPORT class: the work the caller asked
    # for is not evidenced. A DIRTY tree with no report is UNCOMMITTED instead --
    # the agent did work, it just has not landed it.
    outcome=NO-REPORT
  elif [[ -n $report && ! -e $report ]]; then
    outcome=NO-REPORT
  elif [[ $tree_state == dirty ]]; then
    outcome=UNCOMMITTED
  fi
fi

printf 'EXIT=%s OUTCOME=%s HARNESS=claude MODEL=%s ROLE=%s\n' "$rc" "$outcome" "$model" "$role" > "$out/$name.done"
controller_run_release
[[ $outcome == NO-REPORT ]] && exit 4
exit "$rc"
