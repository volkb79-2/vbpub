#!/usr/bin/env bash
# shellcheck source=lib.sh
# Launch one pi Open Design job and persist its event stream, overwatch state
# and completion outcome.
# Usage: pi-impl.sh <worktree> <absolute-prompt-file> <run-name> [resume <session-id>] [--report <absolute-path>]
#
# Outcome vocabulary written to <run>.done as `EXIT=<n> OUTCOME=<class>`
# (the first line keeps its historical shape; extra lines are additive):
#
#   SUCCESS          settled `stop` with assistant text, a clean worktree, and
#                    the expected report present when a report path is known.
#   TOOL-CALL-NO-TEXT a settled `stop` whose final assistant message carried a
#                    tool call and no text. Not a success: the run ended on a
#                    call, so the work it was about to do is not evidenced. Not
#                    an EMPTY-COMPLETION either (that class is "no text AND no
#                    tool call") and therefore never continued.
#   CONTEXT-FULL     a settled run whose final `stopReason` is `length`: the
#                    context window filled and the harness stopped the model.
#                    The work is intact; the controller starts a FRESH successor
#                    from the run's forward-oriented state file. The wrapper
#                    never continues it (continuing a full context is the one
#                    continuation that cannot succeed).
#   CONTEXT-BLOCKED  the context guard (CTL-88) ended a run that kept calling
#                    blocked tools: no assistant message follows the block. The
#                    work is unfinished; check the worktree and the priming brief.
#   EMPTY-COMPLETION the final assistant message carried no text (empty or
#                    thinking-only) and no tool call. This is a provider/model
#                    anomaly, not a limit: the wrapper continues the same
#                    session (see <run>.events) before giving up.
#   EMPTY-COMPLETION-RETRIES-EXHAUSTED
#                    still empty after the bounded continues; the controller
#                    decides to restart or abandon.
#   UNCOMMITTED      exit 0 and the worktree has uncommitted changes.
#   NO-REPORT        the expected report file is missing.
#   USAGE-LIMIT      a provider 402 `insufficient_balance` stop.
#   ERROR            a provider error stop, or a nonzero pi exit.
#   INCOMPLETE       a settled or unreadable stream that is not a stop and not
#                    a named limit (an aborted or unsettled stream, a stop the
#                    classifier cannot attribute), or a finish whose worktree
#                    status cannot be read.
#
# The expected report is `--report <path>` or `PI_REPORT`; unset means no
# report check. Every active run also gets <run>.live (liveness/progress,
# read by job-status.sh) and <run>.events (JSON lines, one per continue).
#
# E021_SOFT and E021_HARD set the two thresholds of that block. Their DEFAULT is
# not a literal in this wrapper: it is `soft_tokens`/`hard_tokens` from
# `context-policy.json` beside this script, the same file the pi context
# extension reads, so one policy file describes what the agent is told and what
# the harness enforces. soft is the subtask-boundary yield point, hard the
# unconditional cap. Each value -- the variable or the policy's -- must be a
# positive integer of at most 9 digits and soft must not exceed hard; anything
# else refuses the launch before the run name is claimed. An EMPTY-COMPLETION
# continuation carries the same two paragraphs.
#
# `PI_EXTRA_ARGS` adds pi arguments to this launch: ONE ARGV ELEMENT PER LINE
# (newline separated, so a value may itself contain spaces; no word splitting
# and no eval, so nothing in it is ever reinterpreted as shell syntax). It is
# appended AFTER pi-impl.sh's own arguments and before the `--` prompt
# separator, and it may NOT set the launch contract pi-impl.sh owns: `-p`,
# `--print`, `--mode`, `--model`, `--thinking`, `--session`, `--session-id`,
# `--session-dir`, `-c`/`--continue`, `-r`/`--resume`, `--fork` and a bare `--`
# are refused before anything is claimed or launched. The seam exists for a
# caller that must restrict pi's tools; an empty or unset value adds nothing.
# One shared classifier refuses extension load/disable flags in both modes: the
# implementer keeps its fixed PID namespace backend, and review cannot add code.
# In REVIEW mode the seam is narrower still: every element is refused (see
# PI_RUN_MODE below).
#
# PI_RUN_MODE selects the contract this launch runs under:
#
#   implementer (the default) the implementer tool set pi supplies itself, and
#                            every prompt this launch sends gets the fixed
#                            implementer rule paragraph in
#                            implementer-prompt-rules.md beside this script,
#                            then the voluntary-YIELD block in
#                            implementer-yield-block.md (experiment E-021,
#                            rendered for this run name; see E021_SOFT and
#                            E021_HARD below).
#   review                   pi's argv ALWAYS carries the extension switches
#                            defined ONCE in pi-review-argv beside this script
#                            (`--no-extensions --no-mcp`), a caller's
#                            PI_EXTRA_ARGS is refused by name when it would add
#                            or widen extensions, skills, prompt templates or
#                            project trust, and every prompt gets the fixed
#                            review rule paragraph in review-prompt-rules.md
#                            instead.
#
# The review mode used to narrow pi's TOOLS to `read,grep,find,ls`. That is
# REVERSED (operator 2026-12-13, record §12.1: a role is a PROMPT, never a
# sandbox): a reviewer may run the test that proves its finding and may commit
# a small fix under its own trailer, and `h-pi-review.sh` adjudicates the
# worktree before/after so an unreported change is caught by measurement.
#
# Why a mode and not a caller convention: a review launched or RESUMED through
# this wrapper directly (not through pi-review.sh) gets the wrong rule paragraph
# unless the caller remembers to export the seam. A pi reviewer once ran
# kill/trap scripts in the shared devcontainer for two hours, and "the caller
# remembers" is exactly the kind of rule that does not hold. The mode is
# therefore the wrapper's own switch, and the argv has one definition
# (pi-review-argv) shared with pi-review.sh, which sets the mode instead of
# carrying a second copy of the list.
#
# PI_TRANSPORT selects how pi is spoken to:
#
#   print (the CODE fallback when the variable is empty or unset; DEPRECATED
#                            for a dispatch, and this estate does NOT use it:
#                            `.env.controller` sets rpc). pi runs the prompt and
#                            exits, and nothing can reach it while it runs, so a
#                            dispatch that needs one mid-flight correction has to
#                            be abandoned and re-run (AGC-50). This argv is
#                            unchanged byte for byte.
#   rpc                      `python3 -I <this dir>/pi-rpc-driver.py run ... --
#                            pi --mode rpc ...`: the driver owns the pi child,
#                            writes the same event stream, and takes every
#                            command file in <runs-dir>/<name>.ctl/inbox/ each
#                            pass (only `steer`/`compact` are held during a
#                            compaction cycle, and `abort` while its resume
#                            prompt is unanswered) through
#                            `pi-run-ctl.sh <name> state|steer|abort|compact`
#                            (P-plat-3B(a), CTL-95). Only the start of the argv
#                            changes; the model, thinking, session dir, the
#                            extensions, the review argv, PI_EXTRA_ARGS and the
#                            `--session` resume suffix are the same in both.
#
# Any other PI_TRANSPORT value is refused with exit 2 before the run name is
# claimed, and in `rpc` a missing or unreadable driver beside this script is
# refused the same way. A caller's non-empty value wins over
# controller.local.env, restored like PI_THINKING and PI_RUN_MODE.
#
# The mode is STICKY per run name and per pi session. Every accepted launch
# records it beside the other run records as <runs-dir>/<name>.mode
# ('review' or 'implementer'); a resume records the session mode before pi is
# invoked, while a first launch records it after pi returns with the session id.
# On a resume, the name and session
# records are read, <runs-dir>/*.thread is scanned for exact matches, and the
# bounded heads of <runs-dir>/*.jsonl are scanned for session events. Review in
# ANY of those sources forces review; a resume asking
# for implementer mode is refused before the run name is claimed when the
# review source is already present; the claimed name is re-read before argv is
# built to catch a mode written during preflight. Session mode
# writes are locked and monotonic, so review can never be replaced with
# implementer. A resume takes the recorded mode whenever it does not narrow it:
#  * recorded 'review' + a caller that NAMED implementer mode is REFUSED (exit
#    2) before the name is claimed: a review's session never gets a shell. A
#    caller that named no mode takes the record; a value only the host's
#    controller.local.env supplied is a default for launches that name none, so
#    it cannot flip a review either (it is announced, never obeyed, on a resume).
#  * recorded 'implementer' + a caller asking for review mode is allowed (the
#    stricter mode) and the record is rewritten to 'review'.
#  * a record that exists but is neither word is REFUSED: no correct writer
#    produces it, and guessing would be a fallback that cannot fail loudly.
#  * a record with review EVIDENCE beside it (<runs-dir>/<name>.review-d/
#    before-state.txt, written by pi-review.sh) is read as review even when the
#    record is missing: the session is then known to be a review, and the safe
#    direction is failing closed.
#  * missing records with no review evidence and no matching session/thread
#    or stream record saying review keep the mode the caller named (or the
#    default), so a pre-existing IMPLEMENTER session resumes unchanged.
#  * a resume id must be named EXACTLY by a thread record, session-mode record,
#    or run-stream session event. Pi's prefix lookup is not allowed here, and
#    ids ending `.jsonl` are refused because pi treats them as stream paths.
# The caller's value wins over controller.local.env in the LESS SAFE direction:
# PI_RUN_MODE is saved before that file is sourced and re-applied after, so a
# stale `PI_RUN_MODE=implementer` in a local environment file cannot flip a
# review back to the implementer tool set.
#
# Review mode enforces its tool selection, not a sandbox: the `read` tool still
# reads anything the wrapper's user can (credentials included). With tracked
# guard assets unchanged, each implementer bash command runs in its own user
# and PID namespace, which blocks that command's builtin `kill` and direct
# signal syscalls from addressing outer processes by PID. This prevents
# accidental signals through the current launch path; a same-user agent can edit
# the guard files and change how a later command starts (CTL-65). The prompt
# still forbids experiments in the shared devcontainer; the pi-shims PATH entry
# also refuses ordinary `pkill`, `killall` and signalling `pgrep` spellings.
#
# A run NAME is owned by one live wrapper: the wrapper takes an exclusive
# flock on <runs-dir>/<name>.lock before it writes anything (lib.sh
# controller_run_claim) and releases it on every exit path, so two wrappers on
# one name can never interleave on the name-owned records. A second invocation
# is refused with exit 2 and the live owner's pid; the kernel releases the
# lock when the owner dies, so a TERMed or KILLed wrapper cannot strand a name.
# CONTROLLER_RUN_FORCE=1 retires the previous owner's records into
# <runs-dir>/retired/<name>/<utc-stamp>/ (never deletes them) and is refused
# while an owner is still alive.
#
# Signal guard. Every pi run this wrapper starts gets
# <this dir>/pi-shims FIRST on its PATH, for the first run, a resume and every
# automatic continuation alike. `pkill`, `killall` and a `pgrep` carrying a
# signal argument refuse there with `pi-shim: refused <name>` and exit 126: a
# pattern kill in the shared devcontainer hits other controller sessions (a pi
# agent whose brief banned it still ran `pkill -f 'sleep 30'` and killed other
# sessions' monitors), and a written ban did not hold. Plain `pgrep` passes
# through to the real pgrep. The shims are checked before launch and the launch
# is refused (exit 2) if any is missing or not executable; no environment
# variable switches the guard off.
#
# pi's bash tool inherits PATH and does not run a login shell: it spawns
# /bin/bash with `-c` (dist/utils/shell.js:17-18 and :112-119) under an env that
# is `{...process.env}` with pi's own bin dir prepended (dist/utils/shell.js:147-157,
# passed at dist/core/tools/bash.js:78 and :160/:287). That inherited env is why
# the wrapper's PATH assignment reaches the agent, and the prepended bin dir is
# why a launch is refused while `$PI_CODING_AGENT_DIR/bin` (default
# `$HOME/.pi/agent/bin`) holds any of the three names. That value is read the
# way pi reads it (dist/utils/paths.js `normalizePath` expands a leading `~/`
# against the home directory; dist/config.js:511-513), and a value that is not
# absolute after that expansion is refused, because pi would join it to ITS OWN
# working directory, which this wrapper cannot check beforehand.
#
# PID namespace guard. Every implementer launch also loads the tracked
# pi-pidns-extension.js explicitly with `-e` and `--no-extensions`. That
# extension replaces the built-in bash tool and handles user `!`/`!!` commands;
# both call pi-pidns-bash, which starts each command in a fresh user+PID
# namespace while the tracked guard assets remain unchanged. The project
# settings file cannot replace the explicit extension:
# `--no-extensions` selects only CLI extension paths (dist/core/resource-loader.js:426-428),
# a same-name extension tool replaces built-in bash (docs/extensions.md:2358-2360),
# and the extension supplies its own shellPath through createLocalBashOperations
# (dist/core/tools/bash.js:156-157). Pi's user_bash event covers `!` and `!!`
# (docs/extensions.md:1078-1095). Review mode has no bash in its fixed tool set
# and does not load this extension.
#
# With the tracked guard assets unchanged, this blocks bash signal attempts to
# outer PIDs. It does not protect against a same-user edit to those assets, or
# confine filesystem access: file writes and other Unix sockets remain
# available. `/proc` is deliberately left as the host
# procfs because `--proc /proc` is unavailable in the supported container; a
# shell can see outer PIDs there, but its PID namespace cannot signal them. PID
# 1 inside is bwrap, so `kill -0 1` succeeds by design. `sudo` fails inside, and
# background jobs end with their command. Only the Docker default socket and an
# existing socket named by DOCKER_HOST=unix:// outside /run/docker-api are
# covered; other Unix sockets and network access are not isolated.
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
builtin set -uo pipefail
# An exported Bash function is imported before a noninteractive Bash script's
# first command. Drop those inherited functions before the first external
# command so none can shadow the launcher itself. BASH_ENV is too late to clear
# here if it ran at interpreter startup; child-process boundaries below clear
# it before this launcher's preflight and every Pi invocation.
builtin unset BASH_ENV ENV
while IFS= builtin read -r inherited_function; do
  builtin unset -f "$inherited_function"
done < <(builtin compgen -A function)
builtin unset inherited_function
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
caller_pi_route=${PI_ROUTE-}
caller_pi_model=${PI_MODEL-}
caller_pi_thinking=${PI_THINKING-}
caller_pi_session_dir=${PI_SESSION_DIR-}
caller_pi_extra_args=${PI_EXTRA_ARGS-}
# `${VAR-}` cannot tell an UNSET value from an explicitly EMPTY one, and the
# difference decides what a launch does with a host's controller.local.env (see
# the restore below). `-v` answers set-ness even for an empty value.
caller_pi_extra_args_set=0
[[ -v PI_EXTRA_ARGS ]] && caller_pi_extra_args_set=1
caller_pi_run_mode=${PI_RUN_MODE-}
caller_pi_run_mode_set=0
[[ -v PI_RUN_MODE ]] && caller_pi_run_mode_set=1
# The cross-harness selector (AGC-10) is captured with exactly the same rule as
# its pi alias above: a caller's own request must not be flipped by a stale
# `PI_RUN_MODE` or `AGENT_ROLE` line in the host's controller.local.env.
caller_agent_role=${AGENT_ROLE-}
caller_agent_role_set=0
[[ -v AGENT_ROLE ]] && caller_agent_role_set=1
caller_pi_transport=${PI_TRANSPORT-}
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # lib.sh is linted separately; the source path is resolved at runtime.
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2

# One switch decides every model-facing shell (CTL-109). `off` (the shipped
# default) leaves pi's own bash tool in place and loads no wrapper extension;
# `on` keeps the PID-namespace sandbox; anything else refuses the launch, so a
# typo cannot move the boundary. The controller pane launcher validates the
# same value, and the pi-ctl monitor path is still its own containment (open
# operator question, CTL-109).
pidns_mode=${PI_CTL_PIDNS:?PI_CTL_PIDNS is not configured (see .env.controller)}
case $pidns_mode in
  on|off) ;;
  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\n' "$pidns_mode" >&2; exit 2 ;;
esac

# The host override is loaded after this script's Bash startup, so it can still
# set BASH_ENV/ENV. Remove the startup hooks before
# any child Bash (the namespace preflight or Pi's bash tool) can inherit them.
sanitize_bash_child_environment() {
  builtin unset BASH_ENV ENV
  local function_name
  while IFS= builtin read -r function_name; do
    builtin export -n -f "${function_name?}"
  done < <(builtin compgen -A function)
}
sanitize_bash_child_environment

[[ -z $caller_pi_route ]] || PI_ROUTE=$caller_pi_route
[[ -z $caller_pi_model ]] || PI_MODEL=$caller_pi_model
[[ -z $caller_pi_thinking ]] || PI_THINKING=$caller_pi_thinking
[[ -z $caller_pi_session_dir ]] || PI_SESSION_DIR=$caller_pi_session_dir
# The caller's extra arguments win over a local environment file, like the four
# above: a stale PI_EXTRA_ARGS in controller.local.env must not widen (or narrow)
# a launch the caller configured, and a caller who EXPORTED it as empty has said
# "no extra arguments" -- not "unset", which would let that file's value in.
if (( caller_pi_extra_args_set == 1 )); then PI_EXTRA_ARGS=$caller_pi_extra_args; fi
# The same rule, and it is the one that matters for safety: a caller that asks
# for review mode is not flipped back to the implementer tool set by a
# `PI_RUN_MODE=implementer` line in controller.local.env (lib.sh sources that
# file with `set -a`). A caller that sets nothing keeps whatever the file says;
# an explicit empty value stays empty and is refused below.
if (( caller_pi_run_mode_set == 1 )); then PI_RUN_MODE=$caller_pi_run_mode; fi
# AGENT_ROLE is restored for the same reason and by the same rule: it is the
# cross-harness selector (AGC-10), so a host file must not be able to decide a
# caller's role for it either.
if (( caller_agent_role_set == 1 )); then AGENT_ROLE=$caller_agent_role; fi
# The transport is restored like PI_THINKING: only a NON-EMPTY caller value
# beats controller.local.env. A stale `PI_TRANSPORT=rpc` in a host's file must
# not decide how a caller's launch speaks to pi, and a caller that exported the
# variable as EMPTY has said nothing -- the file's value still decides (L8).
[[ -z $caller_pi_transport ]] || PI_TRANSPORT=$caller_pi_transport

usage() {
  echo "usage: $0 <worktree> <absolute-prompt-file> <run-name> [resume <session-id>] [--report <absolute-path>]" >&2
  exit 2
}

report_path=''
positional=()
while (( $# > 0 )); do
  case $1 in
    --report)
      (( $# >= 2 )) || usage
      report_path=$2
      shift 2
      ;;
    --report=*)
      report_path=${1#--report=}
      shift
      ;;
    *)
      positional+=("$1")
      shift
      ;;
  esac
done
[[ -z ${PI_REPORT-} ]] || report_path=${report_path:-$PI_REPORT}
set -- "${positional[@]}"
[[ $# -ge 3 && $# -le 5 ]] || usage
if [[ -n $report_path ]]; then
  [[ $report_path == /* ]] || { echo 'report path must be absolute' >&2; exit 2; }
fi
[[ $2 == /* ]] || { echo 'prompt path must be absolute' >&2; exit 2; }
worktree=$(realpath -e -- "$1") || usage
prompt=$(realpath -e -- "$2") || usage
name=$3
[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || {
  echo "invalid run name: $name" >&2
  exit 2
}
mode=${4:-new}
session_id=${5:-}
valid_session_id() {
  [[ $1 =~ ^[A-Za-z0-9._-]+$ && $1 != *..* && $1 != . && $1 != *.jsonl ]]
}
if [[ $mode == resume ]]; then
  valid_session_id "$session_id" || usage
elif [[ $mode != new || $# -gt 4 ]]; then
  usage
fi

# --- the run mode: review or implementer (see the header) ---------------------
# Two facts are kept apart here:
#  * WHICH mode was NAMED (requested_mode, with request_origin recording who
#    named it), and
#  * which mode a launch RUNS under once the run-name record has been read.
# `-v` answers "was it set" even for an explicitly EMPTY value, so a set-but-empty
# request is refused by name instead of being defaulted: a launch that named
# nothing takes the default, one that named something wrong is told so.
requested_mode=''
request_origin=''
requested_role=''
# TWO SPELLINGS, ONE DECISION (AGC-10). `AGENT_ROLE` is the cross-harness name
# and `PI_RUN_MODE` its one-release pi alias; `agent_role` (lib.sh) owns which of
# them wins and refuses a caller-side disagreement, so this block never
# reimplements that precedence. pi's OWN mode vocabulary stays
# `implementer|review` -- it is the `.mode` record's grammar and every resume
# path reads it -- so the canonical role is TRANSLATED here and kept aside in
# `requested_role` for the record and the rule-paragraph choice.
#
# `series-reviewer` is accepted and runs as a review today: pi's review template
# carries no series-scope paragraph yet (the tracked role templates arrive
# separately), but the ROLE is recorded as itself so no information is lost and
# the paragraph is purely additive later.
role_named=0
[[ -v PI_RUN_MODE || -v AGENT_ROLE ]] && role_named=1
if (( role_named )); then
  requested_role=$(agent_role pi implementer "$caller_agent_role_set" "$caller_pi_run_mode_set") || exit 2
  case $requested_role in
    implementer) requested_mode=implementer ;;
    reviewer | series-reviewer) requested_mode=review ;;
  esac
  # Who named it decides what it may do: a CALLER's value is a request (it may
  # narrow a recorded implementer run to review), while a value only the host's
  # controller.local.env supplied is a DEFAULT for launches that name none.
  if (( caller_agent_role_set == 1 || caller_pi_run_mode_set == 1 )); then
    request_origin=caller
  else
    request_origin=local-env
  fi
fi
mode_record=$CONTROLLER_RUNS_DIR/$name.mode
session_modes_dir=$CONTROLLER_RUNS_DIR/session-modes
session_mode_lock_fd=''
session_mode_lock_id=''
mode_record_value=''
session_mode_record_value=''
session_review_found=0
session_review_source=''

read_mode_record_if_present() {
  local path=$1
  mode_record_value=''
  if [[ ! -e $path && ! -L $path ]]; then return 1; fi
  if [[ -L $path || ! -f $path || ! -r $path ]]; then
    printf 'cannot establish run mode: %s is unreadable or not a regular file\n' "$path" >&2
    return 2
  fi
  mode_record_value=$(<"$path") || {
    printf 'cannot establish run mode: %s could not be read\n' "$path" >&2
    return 2
  }
  case $mode_record_value in
    implementer | review) return 0 ;;
    *)
      printf "cannot establish run mode: %s is not 'review' or 'implementer'\n" "$path" >&2
      return 2
      ;;
  esac
}

# Session events are at the head of pi's JSONL stream. Read at most 64 KiB per
# file: run streams can be gigabytes, and later events are not needed to bind a
# run name to the session pi opened. Any unreadable candidate makes the scan
# incomplete and therefore refuses a resume rather than being treated as no
# record.
scan_run_stream_sessions() {
  python3 -I - "$1" <<'PY'
import json
import re
import sys
from pathlib import Path

run_dir = Path(sys.argv[1])
run_name_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
session_id_pattern = re.compile(r"^[A-Za-z0-9._-]+$")
for path in sorted(run_dir.glob("*.jsonl")):
    if path.is_symlink() or not path.is_file():
        print(f"cannot scan pi session stream: {path} is not a regular file", file=sys.stderr)
        raise SystemExit(2)
    try:
        with path.open("rb") as source:
            head = source.read(65536)
    except OSError as error:
        print(f"cannot scan pi session stream: {path}: {error}", file=sys.stderr)
        raise SystemExit(2)
    for line in head.splitlines():
        try:
            event = json.loads(line)
        except (UnicodeDecodeError, ValueError):
            continue
        if not isinstance(event, dict) or event.get("type") != "session":
            continue
        value = event.get("id") or event.get("sessionId")
        if not isinstance(value, str) or not session_id_pattern.fullmatch(value):
            break
        name = path.name[:-len(".jsonl")]
        if not run_name_pattern.fullmatch(name) or ".." in name:
            print(f"cannot use pi session stream with an invalid run name: {path}", file=sys.stderr)
            raise SystemExit(2)
        print(f"{name}\t{value}")
        break
PY
}

acquire_session_mode_lock() {
  local id=$1 lock_path nonblocking=${2:-0}
  valid_session_id "$id" || {
    printf 'cannot use unsafe pi session id for a mode record: %s\n' "$id" >&2
    return 2
  }
  if [[ -n $session_mode_lock_fd && $session_mode_lock_id == "$id" ]]; then return 0; fi
  if [[ -n $session_mode_lock_fd ]]; then
    echo 'cannot acquire two pi session mode locks in one launch' >&2
    return 2
  fi
  if [[ -L $session_modes_dir || ( -e $session_modes_dir && ! -d $session_modes_dir ) ]]; then
    printf 'cannot use pi session mode directory: %s is not a real directory\n' "$session_modes_dir" >&2
    return 2
  fi
  mkdir -p -- "$session_modes_dir" || {
    printf 'cannot create pi session mode directory: %s\n' "$session_modes_dir" >&2
    return 2
  }
  lock_path=$session_modes_dir/$id.lock
  exec {session_mode_lock_fd}> "$lock_path" || {
    printf 'cannot open pi session mode lock: %s\n' "$lock_path" >&2
    session_mode_lock_fd=''
    return 2
  }
  if [[ $nonblocking == 1 ]]; then
    flock -x -n "$session_mode_lock_fd" || {
      printf 'cannot lock pi session mode without waiting: %s\n' "$lock_path" >&2
      release_session_mode_lock
      return 2
    }
  elif ! flock -x "$session_mode_lock_fd"; then
    printf 'cannot lock pi session mode: %s\n' "$lock_path" >&2
    release_session_mode_lock
    return 2
  fi
  session_mode_lock_id=$id
}

release_session_mode_lock() {
  [[ -n $session_mode_lock_fd ]] || return 0
  exec {session_mode_lock_fd}>&-
  session_mode_lock_fd=''
  session_mode_lock_id=''
}

write_session_mode() {
  local id=$1 requested_mode=${2:-$run_mode} own_lock=0 path stored_mode='' write_mode rc=0
  write_mode=$requested_mode
  [[ $requested_mode == review || $requested_mode == implementer ]] || {
    printf 'cannot write invalid pi session mode: %s\n' "$requested_mode" >&2
    return 2
  }
  valid_session_id "$id" || {
    printf 'cannot use unsafe pi session id for a mode record: %s\n' "$id" >&2
    return 2
  }
  if [[ $session_mode_lock_id != "$id" ]]; then
    acquire_session_mode_lock "$id" || return 2
    own_lock=1
  fi
  path=$session_modes_dir/$id
  if read_mode_record_if_present "$path"; then
    stored_mode=$mode_record_value
  else
    rc=$?
    if (( rc != 1 )); then
      (( own_lock == 0 )) || release_session_mode_lock
      return 2
    fi
  fi
  # A session record only moves toward the stricter mode. In particular, a
  # stale implementer invocation can never replace a review record.
  if [[ $stored_mode == review || $requested_mode == review ]]; then write_mode=review; fi
  if ! printf '%s\n' "$write_mode" > "$path"; then
    printf 'cannot write pi session mode record: %s\n' "$path" >&2
    (( own_lock == 0 )) || release_session_mode_lock
    return 2
  fi
  (( own_lock == 0 )) || release_session_mode_lock
}

# Forced name reuse retires the old thread and stream. Preserve their mode
# under the session id first, using the same monotonic writer as live resumes.
# The lock is nonblocking here: a concurrent resume may hold the session lock
# while waiting for this run-name lock, so waiting in the opposite order could
# deadlock. Refusing the forced reuse leaves the old records intact.
persist_retired_run_session_mode() {
  local run_name=$1 thread_path thread_id='' stream_id='' old_id='' old_mode=''
  local stream_name stream_session_id streams rc old_review_material
  thread_path=$out/$run_name.thread
  # The shared inspector treats either material directory spelling as review
  # evidence and a regular .review file as a receipt only. If a session id has
  # neither a recorded mode nor material evidence, the refusal below is correct:
  # retirement cannot safely invent the old session's mode from a receipt alone.
  inspect_review_material "$out" "$run_name" || return 2
  # shellcheck disable=SC2154 # inspect_review_material sets this shared result
  old_review_material=$review_material_present
  if [[ -e $thread_path || -L $thread_path ]]; then
    if [[ -L $thread_path || ! -f $thread_path || ! -r $thread_path ]]; then
      printf 'cannot preserve retired pi session mode: thread record is unreadable: %s\n' "$thread_path" >&2
      return 2
    fi
    thread_id=$(<"$thread_path") || return 2
    valid_session_id "$thread_id" || {
      printf 'cannot preserve retired pi session mode: thread record has an invalid session id: %s\n' "$thread_path" >&2
      return 2
    }
  fi
  streams=$(scan_run_stream_sessions "$out") || return 2
  while IFS=$'\t' read -r stream_name stream_session_id; do
    [[ $stream_name == "$run_name" ]] || continue
    stream_id=$stream_session_id
    break
  done <<< "$streams"
  if [[ -n $thread_id && -n $stream_id && $thread_id != "$stream_id" ]]; then
    printf 'cannot preserve retired pi session mode: %s.thread and %s.jsonl name different sessions\n' \
      "$run_name" "$run_name" >&2
    return 2
  fi
  old_id=${thread_id:-$stream_id}
  [[ -n $old_id ]] || return 0

  if read_mode_record_if_present "$out/$run_name.mode"; then
    old_mode=$mode_record_value
  else
    rc=$?
    (( rc == 1 )) || return 2
    if (( old_review_material == 1 )); then
      old_mode=review
    elif read_mode_record_if_present "$session_modes_dir/$old_id"; then
      old_mode=$mode_record_value
    else
      rc=$?
      (( rc == 1 )) || return 2
    fi
  fi
  [[ -n $old_mode ]] || {
    printf 'cannot preserve retired pi session mode: %s has a session id but no recorded mode or review evidence\n' \
      "$run_name" >&2
    printf '  remedy: use a new run name, or write the true mode of that session (the one word review or implementer; review if unsure) to %s and force the reuse again\n' \
      "$out/$run_name.mode" >&2
    return 2
  }
  acquire_session_mode_lock "$old_id" 1 || return 2
  if ! write_session_mode "$old_id" "$old_mode"; then
    release_session_mode_lock
    return 2
  fi
  release_session_mode_lock
}

# A NEW launch is decided by the caller alone: a name that already has a mode
# record is refused as a collision unless CONTROLLER_RUN_FORCE retires the
# records, so the stickiness below belongs to a RESUME only. Reading the record
# of a name this invocation is about to retire would refuse the deliberate
# reuse the force flag exists for.
run_mode=${requested_mode:-implementer}
mode_source=${request_origin:-default}
if [[ $mode == resume ]]; then
  # Serialize mode resolution with every other resume of this session. The lock
  # remains held through the accepted launch's session record write below; a
  # second run name cannot pass a stale implementer read after review was stored.
  acquire_session_mode_lock "$session_id" || exit 2
  stream_sessions=$(scan_run_stream_sessions "$CONTROLLER_RUNS_DIR") || exit 2
  session_id_found=0
  record_mode=''
  mode_record_state=absent
  if read_mode_record_if_present "$mode_record"; then
    record_mode=$mode_record_value
    mode_record_state=valid
  else
    record_rc=$?
    if (( record_rc == 2 )); then mode_record_state=invalid; fi
  fi
  session_mode_path=$session_modes_dir/$session_id
  session_mode_state=absent
  if read_mode_record_if_present "$session_mode_path"; then
    session_mode_record_value=$mode_record_value
    session_mode_state=valid
    session_id_found=1
  else
    record_rc=$?
    if (( record_rc == 2 )); then session_mode_state=invalid; fi
  fi
  [[ $session_mode_state != invalid ]] || {
    echo "cannot establish the run mode of pi session $session_id: $session_mode_path is not 'review' or 'implementer'" >&2
    exit 2
  }
  inspect_review_material "$CONTROLLER_RUNS_DIR" "$name" || exit 2
  current_review_material_present=$review_material_present
  if (( current_review_material_present == 1 )); then
    session_review_found=1
    session_review_source=review-material
  fi

  # Older runs already have <name>.thread and <name>.mode, but no session-mode
  # record. Match the thread content exactly, then read that name's mode. An
  # unreadable candidate cannot be proven unrelated, so it refuses the resume.
  for thread_path in "$CONTROLLER_RUNS_DIR"/*.thread; do
    [[ -e $thread_path || -L $thread_path ]] || continue
    if [[ -L $thread_path || ! -f $thread_path || ! -r $thread_path ]]; then
      printf 'cannot establish pi session mode: thread record is unreadable: %s\n' "$thread_path" >&2
      exit 2
    fi
    thread_session=$(<"$thread_path") || {
      printf 'cannot establish pi session mode: thread record could not be read: %s\n' "$thread_path" >&2
      exit 2
    }
    [[ $thread_session == "$session_id" ]] || continue
    session_id_found=1
    thread_name=${thread_path##*/}
    thread_name=${thread_name%.thread}
    [[ $thread_name != "$name" ]] || continue
    [[ $thread_name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $thread_name != *..* ]] || {
      printf 'cannot establish pi session mode: matching thread has an invalid run name: %s\n' "$thread_path" >&2
      exit 2
    }
    thread_mode_path=$CONTROLLER_RUNS_DIR/$thread_name.mode
    inspect_review_material "$CONTROLLER_RUNS_DIR" "$thread_name" || exit 2
    thread_has_review_material=$review_material_present
    if read_mode_record_if_present "$thread_mode_path"; then
      if [[ $mode_record_value == review ]]; then
        session_review_found=1
        session_review_source=thread-record
      fi
    else
      record_rc=$?
      (( record_rc == 1 )) || exit 2
    fi
    if (( thread_has_review_material == 1 )); then
      session_review_found=1
      session_review_source=thread-review-material
    fi
  done
  while IFS=$'\t' read -r stream_name stream_session_id; do
    [[ -n $stream_name && $stream_session_id == "$session_id" ]] || continue
    session_id_found=1
  done <<< "$stream_sessions"
  while IFS=$'\t' read -r stream_name stream_session_id; do
    [[ -n $stream_name && $stream_session_id == "$session_id" ]] || continue
    [[ $stream_name != "$name" ]] || continue
    inspect_review_material "$CONTROLLER_RUNS_DIR" "$stream_name" || exit 2
    stream_has_review_material=$review_material_present
    stream_mode_path=$CONTROLLER_RUNS_DIR/$stream_name.mode
    if read_mode_record_if_present "$stream_mode_path"; then
      if [[ $mode_record_value == review ]]; then
        session_review_found=1
        session_review_source='stream-record'
      fi
    else
      record_rc=$?
      (( record_rc == 1 )) || exit 2
    fi
    if (( stream_has_review_material == 1 )); then
      session_review_found=1
      session_review_source='stream-review-material'
    fi
  done <<< "$stream_sessions"
  (( session_id_found == 1 )) || {
    printf 'cannot resume unknown pi session id %s: no record names this exact id\n' "$session_id" >&2
    exit 2
  }
  if [[ $session_mode_state == valid && $session_mode_record_value == review ]]; then
    session_review_found=1
    session_review_source=session-record
  fi
  case $mode_record_state in
    valid)
      # A resume takes the RECORD. Refused only when the CALLER asked for
      # implementer mode on a review: a review's session never gets a shell or a
      # writer. A resume that names no mode at all takes the record (that is what
      # the record is for), and a host file's value is not a request against it
      # -- saying so, because a silent override is exactly what a host setting
      # must not be able to do.
      if [[ $record_mode == review && $request_origin == caller && $requested_mode == implementer ]]; then
        echo "run name $name was started as a REVIEW and cannot be resumed in implementer mode" >&2
        echo "  $mode_record records 'review': a review's session never gets a shell or a writer, so the mode is sticky" >&2
        echo '  resume it with PI_RUN_MODE=review, or name no mode at all and the record decides;' >&2
        echo '  retire the name (CONTROLLER_RUN_FORCE=1) only to reuse it for a different run' >&2
        exit 2
      fi
      if [[ $request_origin == local-env && $record_mode != "$requested_mode" ]]; then
        # A host file's value is a DEFAULT for launches that name none, never a
        # request against a record: announced, not obeyed. (The caller's own
        # direction is handled by the refusal above and the narrowing below.)
        printf 'pi-impl: controller.local.env asks for %s mode, but %s is a recorded %s run; the record decides\n' \
          "$requested_mode" "$name" "$record_mode" >&2
      fi
      run_mode=$record_mode
      mode_source=record
      if [[ $record_mode == implementer && $request_origin == caller && $requested_mode == review ]]; then
        # Only this direction is reachable here: review-recording with a caller
        # asking for implementer was refused above. The stricter mode wins, so
        # the session keeps a shell-less, writer-less argv for the rest of its
        # life and the record says so.
        run_mode=review
        mode_source=record-narrowed
        printf 'pi-impl: %s was started as implementer and is now launched as review; the stricter mode wins and the record becomes review\n' "$name" >&2
      fi
      ;;
    invalid)
      echo "cannot establish the run mode of $name: $mode_record is not 'review' or 'implementer'" >&2
      echo '  a record this wrapper never writes is not a fact to guess from; retire the name (CONTROLLER_RUN_FORCE=1) or write the mode it really ran under' >&2
      exit 2
      ;;
    absent)
      # No record: review EVIDENCE beside the name decides. pi-review.sh renders
      # Review material in either the legacy `.review/` or current `.review-d/`
      # directory is review evidence even when the mode record was lost. A
      # regular `.review` receipt alone is not material; with no material the
      # mode the launch named (or the default) stands, preserving implementers.
      if (( current_review_material_present == 1 )); then
        run_mode=review
        mode_source=review-material
        if (( session_review_found == 0 )); then
          session_review_found=1
          session_review_source=review-material
        fi
        printf 'pi-impl: %s has review material but no mode record; it is resumed as a review (fail closed)\n' "$name" >&2
      fi
      ;;
  esac
  if (( session_review_found == 1 )); then
    if [[ $request_origin == caller && $requested_mode == implementer ]]; then
      if [[ $session_review_source == review-material ]]; then
        printf 'run name %s has review material and cannot be resumed in implementer mode\n' "$name" >&2
      else
        printf 'pi session %s is recorded as a REVIEW and cannot be resumed in implementer mode\n' "$session_id" >&2
      fi
      echo '  a review session never gets a shell or a writer, so the mode is sticky across run names' >&2
      echo '  resume it with PI_RUN_MODE=review, or name no mode at all and the session record decides' >&2
      exit 2
    fi
    if [[ $request_origin == local-env && $requested_mode != review ]]; then
      printf 'pi-impl: controller.local.env asks for %s mode, but session %s is a recorded review; the record decides\n' \
        "$requested_mode" "$session_id" >&2
    fi
    run_mode=review
    [[ $mode_record_state == valid && $record_mode == review ]] || mode_source=$session_review_source
  fi
fi
case $run_mode in
  review) review_argv_file=$SCRIPT_DIR/pi-review-argv ;;
  *) review_argv_file='' ;;
esac
review_argv=()
# The mode-agnostic context note (pane/context/hint). Loaded EXPLICITLY in the
# IMPLEMENTER argv because --no-extensions turns off discovery; it only appends to
# tool results and never blocks. It is NOT added to a review: pi-review-argv owns
# that read-only tool selection and REFUSES every extra element, -e included.
note_extension=$SCRIPT_DIR/pi-ctx-note-extension.js
if [[ $run_mode == review ]]; then
  # The one definition of the read-only set. A review that cannot name its tool
  # set must not start: refusing here is the same rule as the signal guard's, and
  # it happens before the name is claimed, so a refusal leaves no run record.
  if [[ ! -r $review_argv_file ]]; then
    echo "the review argv file is missing or unreadable: $review_argv_file" >&2
    echo '  the read-only tool set is defined once there; a review cannot launch without it' >&2
    exit 2
  fi
  review_argv=()
  mapfile -t review_argv < "$review_argv_file" || exit 2
  (( ${#review_argv[@]} > 0 )) || { echo "the review argv file is empty: $review_argv_file" >&2; exit 2; }
fi
printf 'pi-impl: run mode %s (%s) for %s\n' "$run_mode" "$mode_source" "$name" >&2

# The clean/committed classification below is a fact read from git, not a
# guess: a worktree that is not a git worktree cannot answer it, so refuse.
if ! git -C "$worktree" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "worktree is not a git worktree: $worktree" >&2
  exit 2
fi

retry_limit=${PI_EMPTY_RETRY_LIMIT:?PI_EMPTY_RETRY_LIMIT is not configured (see .env.controller)}
[[ $retry_limit =~ ^[0-9]+$ ]] || {
  echo 'PI_EMPTY_RETRY_LIMIT must be a non-negative integer' >&2
  exit 2
}
continue_prompt_file=${PI_CONTINUE_PROMPT_FILE:-"$SCRIPT_DIR/continue-empty-completion.md"}
if [[ ! -r $continue_prompt_file ]]; then
  echo "continue prompt file is not readable: $continue_prompt_file" >&2
  exit 2
fi
# The fixed rule paragraph of this mode. It is a tracked file beside this script
# and it is APPENDED to the prompt of every launch; a launch without it is
# refused rather than started without the rule (the same fail-closed shape as
# the signal guard and the continuation prompt above).
# The paragraph is chosen by the ROLE (AGC-10), so `series-reviewer` gets the
# whole-diff scope paragraph and not the per-package one. It runs under pi's
# `review` MODE (the tool/extension contract is the same); only the text differs.
rules_file=$SCRIPT_DIR/implementer-prompt-rules.md
[[ $run_mode != review ]] || rules_file=$SCRIPT_DIR/review-prompt-rules.md
[[ ${requested_role:-} != series-reviewer ]] || rules_file=$SCRIPT_DIR/series-review-prompt-rules.md
if [[ ! -r $rules_file ]]; then
  echo "pi $run_mode prompt rule file is missing or unreadable: $rules_file" >&2
  echo '  every launch appends its fixed rule paragraph; a prompt without it is not the contract this wrapper promises' >&2
  exit 2
fi
# The implementer's voluntary-YIELD block (experiment E-021, block v4): a
# tracked file beside this script, APPENDED after the rule paragraph of every
# implementer prompt. Review mode never carries it. Its two thresholds are
# rendered into the text, so an unusable value is refused HERE, before the run
# name is claimed, instead of producing a prompt that states nonsense.
yield_block_file=$SCRIPT_DIR/implementer-yield-block.md
yield_block_enabled=0
# The context extension and its policy are named here, ahead of the prompt
# preflight, so the implementer block below can say whether the file is absent
# before any other read of it happens.
ctx_extension=$SCRIPT_DIR/pi-ctx-extension.js
ctx_policy=$SCRIPT_DIR/context-policy.json
# `-` and not `:-` on both: a set-but-EMPTY E021_SOFT (`E021_SOFT=`) must be
# refused by the validation below instead of silently becoming the default,
# which is the masking shape that cannot fail loudly.
# The threshold a UNSET variable takes is not a literal here: it is
# `soft_tokens`/`hard_tokens` from the typed controller snapshot (agctl's
# `context.worker.*`: caller env > host controller.toml > wheel defaults), the
# same owner pi-ctx-extension.js / the snapshot projection reads, so what the
# agent is told and what the harness enforces cannot disagree. The read lives in
# lib.sh `controller_policy_threshold` (sourced above at :86) so the kit has ONE
# policy reader. A missing, invalid or unusable policy refuses the launch HERE,
# before the run name is claimed, instead of being discovered inside pi after
# the claim.
policy_threshold() {
  controller_policy_threshold "$1"
}
if [[ $run_mode == implementer ]]; then
  yield_block_enabled=1
  if [[ ! -r $yield_block_file ]]; then
    echo "pi implementer yield block is missing or unreadable: $yield_block_file" >&2
    echo '  every implementer prompt carries the voluntary yield rule; a prompt without it is not the contract this wrapper promises' >&2
    exit 2
  fi
  # The presence check runs FIRST, so an absent file is named as absent; a
  # readable but unusable policy is refused by the threshold read below, which
  # is the only place its contents are judged.
  if [[ ! -r $ctx_extension || ! -r $ctx_policy ]]; then
    echo "pi context extension or its policy is missing or unreadable: $ctx_extension $ctx_policy" >&2
    exit 2
  fi
  for e021_slot in soft hard; do
    case $e021_slot in
      soft) e021_var=${E021_SOFT+x} e021_name=E021_SOFT e021_key=soft_tokens ;;
      hard) e021_var=${E021_HARD+x} e021_name=E021_HARD e021_key=hard_tokens ;;
    esac
    if [[ -z $e021_var ]]; then
      if ! e021_value=$(policy_threshold "$e021_key"); then
        echo "pi implementer thresholds refused: $e021_name is unset and context-policy.json does not state a usable $e021_key" >&2
        echo '  the policy file is the single source of the two yield thresholds; fix it or set the variable' >&2
        exit 2
      fi
    else
      # A SET value, empty included: the caller's own, validated below.
      case $e021_slot in
        soft) e021_value=$E021_SOFT ;;
        hard) e021_value=$E021_HARD ;;
      esac
    fi
    case $e021_slot in
      soft) e021_soft=$e021_value ;;
      hard) e021_hard=$e021_value ;;
    esac
  done
  unset e021_slot e021_var e021_name e021_key e021_value
  for e021_threshold in "$e021_soft" "$e021_hard"; do
    # A positive decimal integer of at most 9 digits: `10#` keeps a leading zero
    # from being read as an octal prefix (and `08` from aborting the test), and
    # the 9-digit bound keeps shell arithmetic from wrapping a huge value (L6).
    if [[ ! $e021_threshold =~ ^[0-9]{1,9}$ ]] || (( 10#$e021_threshold <= 0 )); then
      echo "E021_SOFT and E021_HARD must be positive integers of at most 9 digits (got soft '$e021_soft', hard '$e021_hard')" >&2
      echo '  they are the yield thresholds rendered into the implementer prompt' >&2
      exit 2
    fi
  done
  unset e021_threshold
  if (( 10#$e021_soft > 10#$e021_hard )); then
    echo "E021_SOFT must not exceed E021_HARD (got soft '$e021_soft', hard '$e021_hard')" >&2
    echo '  the soft threshold is the subtask-boundary yield point, the hard one the unconditional cap' >&2
    exit 2
  fi
fi
live_interval=${PI_LIVE_INTERVAL_SECONDS:?PI_LIVE_INTERVAL_SECONDS is not configured (see .env.controller)}
if [[ ! $live_interval =~ ^[0-9]+$ ]] || (( live_interval == 0 )); then
  echo 'PI_LIVE_INTERVAL_SECONDS must be a positive integer' >&2
  exit 2
fi

# PI_EXTRA_ARGS: extra pi argv elements, one per line (see the header). Refused
# before the run name is claimed, so a malformed value retires and overwrites
# nothing.
extra_pi_args=()
is_pi_extension_control_arg() {
  case $1 in
    --extension | --extension=* | -e | --no-extensions | -ne) return 0 ;;
    *) return 1 ;;
  esac
}

parse_extra_pi_args() {
  local line
  [[ -n ${PI_EXTRA_ARGS-} ]] || return 0
  while IFS= read -r line; do
    [[ -n $line ]] || continue
    [[ ! $line =~ ^[[:space:]]*$ ]] || continue
    case $line in
      -p | --print | --mode | --mode=* | --model | --model=* | --thinking | --thinking=* | \
        --session | --session=* | --session-id | --session-id=* | --session-dir | --session-dir=* | \
        -c | --continue | -r | --resume | --fork | --fork=* | --)
        echo "PI_EXTRA_ARGS may not set '$line': pi-impl.sh owns the launch contract (print mode, mode, model, thinking, session)" >&2
        return 1
        ;;
    esac
    # One shared classification keeps these extension controls refused in both
    # modes. Implementer mode must keep its fixed namespace extension; review
    # mode must not load an extension (and independently rejects every extra).
    if is_pi_extension_control_arg "$line"; then
      if [[ $run_mode == review ]]; then
        echo "PI_EXTRA_ARGS may not set '$line' in review mode: PI_RUN_MODE=review owns pi's extension selection" >&2
      else
        echo "PI_EXTRA_ARGS may not load or disable extensions in implementer mode: the PID namespace shell is fixed" >&2
      fi
      return 1
    fi
    if [[ $run_mode == review ]]; then
      # Review mode owns what the reviewer may DO, so the seam may not touch it.
      # Every spelling is pi 1.6.0's own (its `--help` and dist/cli/args.js, read
      # before this list was written):
      #   --tools/-t        dist/cli/args.js:114  replaces the allowlist, and a
      #                     +name entry ADDS a tool (dist/core/settings-manager.js:57-70)
      #   --exclude-tools/-xt                :127  edits that selection
      #   --no-tools/-nt, --no-builtin-tools/-nbt :108/:111 change it (the latter
      #                     keeps extension/custom tools enabled)
      #   --skill, --no-skills/-ns, --prompt-template, --no-prompt-templates/-np
      #                     :166,:188,:170,:191  instructions the reviewer reads
      #   --approve/-a, --no-approve/-na     :229/:232  project trust, which lets
      #                     project-local extensions load and execute
      #                     (dist/main.js:631-659, dist/core/project-trust.js:18-24)
      # Extension controls are classified once above. `--no-mcp` loads none,
      # and an unparsed `--flag value` only reaches extensions through
      # extensionFlagValues (dist/cli/args.js:236-256, dist/main.js:665), of
      # which there are none.
      case $line in
        --tools | --tools=* | -t | --exclude-tools | --exclude-tools=* | -xt | \
          --no-tools | -nt | --no-builtin-tools | -nbt | \
          --no-mcp | \
          --skill | --skill=* | --no-skills | -ns | \
          --prompt-template | --prompt-template=* | --no-prompt-templates | -np | \
          --approve | -a | --no-approve | -na)
          echo "PI_EXTRA_ARGS may not set '$line' in review mode: PI_RUN_MODE=review owns pi's tool selection, extensions, MCP, skills, prompt templates and project trust" >&2
          return 1
          ;;
      esac
    fi
    extra_pi_args+=("$line")
  done <<< "$PI_EXTRA_ARGS"
  return 0
}
parse_extra_pi_args || exit 2
# The transport is a launch contract like the mode: an unusable value is refused
# HERE, before the run name is claimed, so a bad value retires and overwrites
# nothing. An empty or unset value falls back to print, which is the CODE
# fallback only -- this estate ships rpc in `.env.controller` (AGC-50), so an
# unset variable here means no config was loaded, never "the normal case".
case ${PI_TRANSPORT:-} in
  '' | print) pi_transport=print ;;
  rpc) pi_transport=rpc ;;
  *)
    printf 'unknown PI_TRANSPORT=%s: use rpc (the estate default) or print (deprecated)\n' "${PI_TRANSPORT:-}" >&2
    exit 2
    ;;
esac
rpc_driver=$SCRIPT_DIR/pi-rpc-driver.py
if [[ $pi_transport == rpc && ! -r $rpc_driver ]]; then
  printf 'PI_TRANSPORT=rpc needs the RPC driver beside this script, and %s is missing or unreadable\n' \
    "$rpc_driver" >&2
  exit 2
fi
if [[ $run_mode == review ]] && (( ${#extra_pi_args[@]} > 0 )); then
  # Review mode has no legitimate use for the seam: the review argv already
  # names exactly what the reviewer gets, so ANY extra argument is refused here
  # rather than classified. That is what makes this a refusal instead of a
  # vocabulary to keep up with: a spelling this wrapper's list above missed, a
  # `+name` tool modifier, an extension flag added by a future pi release and an
  # otherwise harmless flag all take the same exit, and the reason is named.
  printf 'PI_EXTRA_ARGS may not add anything in review mode (got %s element(s)); the review argv is owned by PI_RUN_MODE=review\n' \
    "${#extra_pi_args[@]}" >&2
  exit 2
fi
# L2: the seam can come from a caller's export OR from the host override
# `.env.controller.local` (lib.sh parses its assignments into the environment,
# so an unset caller value is silently replaced by the file's). A widened or narrowed implementer
# run must not be invisible: every non-empty seam is announced, with the count
# of arguments it adds, so the run's own log carries the fact.
if (( ${#extra_pi_args[@]} > 0 )); then
  printf 'pi-impl: PI_EXTRA_ARGS adds %s pi argument(s); this launch is not the plain implementer argv\n' \
    "${#extra_pi_args[@]}" >&2
fi

# A same-name invocation can finish and release its claim while this wrapper is
# preflighting. Once this wrapper owns the name, re-read its mode and review
# material before constructing prompts or argv; a late review record can only
# narrow this launch, never leave it with implementer tools.
recheck_claimed_resume_mode() {
  [[ $mode == resume ]] || return 0
  local claimed_name_mode=''
  if read_mode_record_if_present "$mode_record"; then
    claimed_name_mode=$mode_record_value
  else
    local record_rc=$?
    (( record_rc == 1 )) || return 2
  fi
  if [[ $claimed_name_mode == review ]]; then
    if [[ $request_origin == caller && $requested_mode == implementer ]]; then
      printf 'run name %s was started as a REVIEW and cannot be resumed in implementer mode\n' "$name" >&2
      return 2
    fi
    run_mode=review
    mode_source=claimed-name-record
    session_review_found=1
    session_review_source='name-record'
  fi
  inspect_review_material "$CONTROLLER_RUNS_DIR" "$name" || return 2
  current_review_material_present=$review_material_present
  if (( current_review_material_present == 1 )); then
    if [[ $request_origin == caller && $requested_mode == implementer ]]; then
      printf 'run name %s has review material and cannot be resumed in implementer mode\n' "$name" >&2
      return 2
    fi
    run_mode=review
    mode_source=review-material
    session_review_found=1
    session_review_source=review-material
  fi
  if [[ $run_mode == review ]]; then
    if (( ${#extra_pi_args[@]} > 0 )); then
      printf 'PI_EXTRA_ARGS may not add anything in review mode (got %s element(s)); the review argv is owned by PI_RUN_MODE=review\n' \
        "${#extra_pi_args[@]}" >&2
      return 2
    fi
    review_argv_file=$SCRIPT_DIR/pi-review-argv
    if [[ ! -r $review_argv_file ]]; then
      echo "the review argv file is missing or unreadable: $review_argv_file" >&2
      return 2
    fi
    review_argv=()
    mapfile -t review_argv < "$review_argv_file" || return 2
    (( ${#review_argv[@]} > 0 )) || {
      echo "the review argv file is empty: $review_argv_file" >&2
      return 2
    }
    rules_file=$SCRIPT_DIR/review-prompt-rules.md
    # Same role rule as the main selection above: a series review's paragraph is
    # the whole-diff one. Resolved HERE too because this is the continuation path,
    # and a continuation that silently switched scope would be the same defect.
    [[ ${requested_role:-} != series-reviewer ]] || rules_file=$SCRIPT_DIR/series-review-prompt-rules.md
    if [[ ! -r $rules_file ]]; then
      echo "pi review prompt rule file is missing or unreadable: $rules_file" >&2
      return 2
    fi
    printf 'pi-impl: run mode review (%s) for %s\n' "$mode_source" "$name" >&2
  fi
}

# The signal guard (see the header): every shim must exist and be executable.
# This is a fact read from the filesystem, so a missing or non-executable shim
# refuses the launch instead of starting an agent with an unguarded PATH. It is
# checked before the name is claimed, so a refusal leaves no run record behind.
pi_shims_dir=$SCRIPT_DIR/pi-shims
for shim in pkill killall pgrep; do
  if [[ ! -f $pi_shims_dir/$shim || ! -x $pi_shims_dir/$shim ]]; then
    echo "pi signal guard is incomplete: $pi_shims_dir/$shim is missing or not executable" >&2
    exit 2
  fi
done
# pi prepends its OWN tool directory to the PATH of every command its bash tool
# runs (dist/utils/shell.js:147-157 `getShellEnv`, whose binDir is
# dist/config.js:538-540 `join(getAgentDir(), "bin")`, and getAgentDir is
# `$PI_CODING_AGENT_DIR` or $HOME/.pi/agent, dist/config.js:510-515). A
# pkill/killall/pgrep sitting there would be found BEFORE the shims, so the guard
# cannot promise anything while one exists: refuse instead of starting an agent
# with a guard that a download could shadow.
#
# The value is resolved the way pi resolves it (dist/config.js:511-513 calls
# utils/paths.js normalizePath:100-124, which expands a leading `~/` against the
# home directory and returns everything else as written). Bash does NOT
# tilde-expand a variable's value, so a literal test of
# `$PI_CODING_AGENT_DIR/bin/pkill` would miss `~/agents/pi/bin/pkill`: the
# launch would proceed and pi would then put the REAL expanded directory ahead
# of the shims. A value still not absolute after that expansion is joined by pi
# to PI's OWN working directory (the worktree), which this wrapper cannot stat
# as one path, so it is refused with a named message rather than guessed at.
pi_agent_dir=${PI_CODING_AGENT_DIR:-}
if [[ -n $pi_agent_dir ]]; then
  # SC2088 is silenced for the WHOLE statement: the `~/` here is pi's documented
  # spelling, matched literally (bash must not expand it into $HOME before the
  # comparison), not a tilde the author expected to expand.
  # shellcheck disable=SC2088
  case $pi_agent_dir in
    '~') pi_agent_dir=$HOME ;;
    '~/'*) pi_agent_dir=$HOME/${pi_agent_dir#'~/'} ;;
    /*) : ;;
    *)
      echo "pi signal guard cannot be enforced: PI_CODING_AGENT_DIR must be an absolute path or start with ~/ (got '$pi_agent_dir')" >&2
      echo 'pi expands a leading ~/ and joins anything else to its own working directory, so its bin directory cannot be checked before the launch; name an absolute path' >&2
      exit 2
      ;;
  esac
else
  pi_agent_dir=$HOME/.pi/agent
fi
for shim in pkill killall pgrep; do
  if [[ -e $pi_agent_dir/bin/$shim ]]; then
    echo "pi signal guard cannot be enforced: $pi_agent_dir/bin/$shim shadows the shim" >&2
    echo 'pi prepends its own bin directory to the agent PATH; remove that file or move it out of the way' >&2
    exit 2
  fi
done

# The implementer shell boundary is a launch prerequisite. Probe it before the
# run name is claimed, so missing bubblewrap, unavailable namespaces, or a bad
# wrapper leaves no run record. Project shellPath/extensions cannot override
# this CLI-selected extension: --no-extensions ignores discovered settings
# extensions, while the explicit -e extension replaces the built-in bash tool
# and installs a custom createLocalBashOperations({shellPath}) backend.
pidns_wrapper=$SCRIPT_DIR/pi-pidns-bash
pidns_extension=$SCRIPT_DIR/pi-pidns-extension.js
if [[ $run_mode == implementer && $pidns_mode == on ]]; then
  if [[ ! -x $pidns_wrapper ]]; then
    echo "pi PID namespace wrapper is missing or not executable: $pidns_wrapper" >&2
    exit 2
  fi
  if [[ ! -r $pidns_extension ]]; then
    echo "pi PID namespace extension is missing or unreadable: $pidns_extension" >&2
    exit 2
  fi
  sanitize_bash_child_environment
  if pidns_probe_output=$(/usr/bin/env -u SHELLOPTS -u BASHOPTS "$pidns_wrapper" -c true 2>&1); then
    :
  else
    pidns_probe_rc=$?
    printf 'pi implementer launch refused before run name claim: PID namespace preflight failed (exit %s): %s\n' \
      "$pidns_probe_rc" "${pidns_probe_output:-no diagnostic from the wrapper}" >&2
    exit 2
  fi
fi

out=$CONTROLLER_RUNS_DIR
# Ownership first: nothing below may write a name-owned record until this
# invocation holds the name. A refusal here names the live owner and exits 2.
controller_run_claim "$name" || exit 2
recheck_claimed_resume_mode || exit 2
retire_existing=0

review_wrapper_owned=0
review_receipt=$(review_receipt_path "$out" "$name") || exit 2
if review_receipt_owned_by_parent "$review_receipt"; then review_wrapper_owned=1; fi
inspect_review_material "$out" "$name" || exit 2
if [[ $mode == new ]]; then
  existing=()
  while IFS= read -r extension; do
    if [[ -e $out/$name.$extension ]]; then existing+=("$out/$name.$extension"); fi
  done < <(controller_run_record_extensions)
  # The review wrapper creates current material and a pending receipt before
  # this child claims the name. Only a receipt owned by this child's exact live
  # review-wrapper parent for this run proves that relationship; direct callers
  # cannot suppress evidence by setting an environment variable, so stale review
  # artifacts count as evidence.
  if (( review_wrapper_owned == 0 )); then
    for extension in review review-d; do
      if [[ -e $out/$name.$extension ]]; then existing+=("$out/$name.$extension"); fi
    done
  fi
  if (( ${#existing[@]} > 0 )); then
    if [[ ${CONTROLLER_RUN_FORCE:?CONTROLLER_RUN_FORCE is not configured (see .env.controller)} != 1 ]]; then
      echo "controller run name already has evidence: $name" >&2
      printf '  %s\n' "${existing[@]}" >&2
      echo 'set CONTROLLER_RUN_FORCE=1 only to replace an intentionally abandoned or failed run' >&2
      # This invocation REFUSED, so it must not have overwritten the identity of
      # the owner it refused on: the owner record is written only after this
      # preflight passes (lib.sh controller_run_record_owner).
      exit 2
    fi
    # Force means RETIRE: the previous identity moves aside instead of being
    # overwritten. The retirement itself waits until the launch is real (below):
    # a forced launch that is refused later (a bad route, blocked accounts, a
    # missing credential) must leave the previous records where they are.
    retire_existing=1
  fi
fi

# --- CTL-238: the limit-aware route picker -----------------------------------
# A FRESH launch that names no route/model/thinking of its own may let the
# probe-free picker (`ctl-pick.py`) name them from the role's selection policy.
# A caller-named PI_ROUTE/PI_MODEL/PI_THINKING (origin `caller`, which includes
# the explicit values a review wrapper exports) and a resume keep the resolved
# route untouched. When the picker refuses, or its route cannot be expressed in
# this wrapper's grammar (an account with no pi credential home, a foreign
# provider), the configured static default stays and ONE explanation line is
# printed on stderr; the picker never fails a launch.
pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
case $pick_enabled in on|off) ;; *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; exit 2 ;; esac
if [[ $pick_enabled == on && $mode == new ]] \
  && [[ $(agent_role_origin PI_ROUTE) != caller && $(agent_role_origin PI_MODEL) != caller && $(agent_role_origin PI_THINKING) != caller ]]; then
  pick_role=$(agent_role_canonical "${requested_role:-$run_mode}") || exit 2
  pick_json=''
  if pick_json=$(controller_pick_query "$pick_role" "$mode" 0); then
    pick_account=$(controller_pick_field "$pick_json" account)
    pick_model=$(controller_pick_field "$pick_json" model)
    pick_effort=$(controller_pick_field "$pick_json" effort)
    pick_route=''
    pick_thinking=''
    pick_codex_model=''
    pick_receipt=''
    pick_applied=0
    pick_skip=''
    case $pick_account in
      opendesign:volker|opendesign:github2)
        pick_route=deepseek-pi-${pick_account#opendesign:}
        pick_thinking=$pick_effort
        pick_applied=1
        ;;
      codex:volker|codex:github2)
        pick_codex_acct=${pick_account#codex:}
        if [[ -r $HOME/.pi-codex-$pick_codex_acct/auth.json ]]; then
          pick_route=openai-codex-$pick_codex_acct
          pick_codex_model=$pick_model
          pick_thinking=$pick_effort
          pick_applied=1
        else
          pick_skip="no seeded pi credential home $HOME/.pi-codex-$pick_codex_acct/auth.json for account $pick_account"
        fi
        ;;
      '') pick_skip='the picker answered without an account' ;;
      *) pick_skip="account $pick_account is not a pi route (opendesign:<volker|github2>, codex:<github2|volker>)" ;;
    esac
    if (( pick_applied == 1 )); then
      case $pick_thinking in
        off|minimal|low|medium|high|xhigh|max) ;;
        *) pick_skip="effort '$pick_thinking' is not a pi thinking level"; pick_applied=0 ;;
      esac
    fi
    if (( pick_applied == 1 )) && [[ -z $pick_model ]]; then
      pick_skip='the picker answered without a model'; pick_applied=0
    fi
    if (( pick_applied == 1 )); then
      # The picked tuple applies to THIS launch only: it is assigned to the
      # wrapper's own variables, never written to a config file. A subscription
      # route's model/thinking come from its agent dir settings unless
      # PI_COROUTE_MODEL/PI_COROUTE_THINKING are set, so those are set too.
      PI_ROUTE=$pick_route
      PI_MODEL=$pick_model
      PI_THINKING=$pick_thinking
      if [[ -n $pick_codex_model ]]; then
        PI_COROUTE_MODEL=$pick_codex_model
        PI_COROUTE_THINKING=$pick_thinking
        export PI_COROUTE_MODEL PI_COROUTE_THINKING
      fi
      pick_receipt=$(controller_pick_receipt "$pick_json")
      [[ -z $pick_receipt ]] || printf '%s\n' "$pick_receipt" >&2
    else
      printf 'pi-job: picker chose %s, but %s; keeping the configured static default %s\n' \
        "${pick_account:-<none>}" "${pick_skip:-the route is not expressible}" "$PI_ROUTE" >&2
    fi
  fi
fi

route=${PI_ROUTE:?PI_ROUTE is not configured (see .env.controller)}
route_record=$route
od_account=''
od_start_kind=''
od_recorded_account=''
pi_subscription_subaccount=''
case $route in
  deepseek-pi)
    od_start_kind=auto
    if [[ $mode == resume ]]; then
      if od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        find-thread-account "$session_id" "$out"); then
        od_recorded_account=$od_account
        od_start_kind=resume
      else
        lookup_rc=$?
        if (( lookup_rc != 1 )); then exit "$lookup_rc"; fi
        printf 'no recorded Open Design account for session %s; picking a fresh account\n' "$session_id" >&2
        od_start_kind=auto-resume
      fi
    fi
    ;;
  deepseek-pi-volker|deepseek-pi-github2)
    od_account=${route#deepseek-pi-}
    od_start_kind=pinned
    ;;
  # An OpenAI ChatGPT *subscription* (the same logins the codex CLI keeps in
  # ~/.codex-github2 and ~/.codex-volker) served through pi's built-in `openai-codex`
  # provider. Each subscription needs its OWN agent directory, because
  # auth.json is keyed by provider id and two logins for one provider cannot
  # coexist in one file; the directory is seeded once from the codex CLI's
  # auth.json and pi refreshes it itself from then on. The provider and model
  # come from that directory's settings.json, so this route stays independent
  # of whatever the operator keeps in the shared ~/.pi/agent.
  openai-codex-volker|openai-codex-github2)
    od_account=${route#openai-codex-}
    od_start_kind=pinned
    pi_subscription_subaccount=$od_account
    ;;
  *) echo "unknown PI_ROUTE=$route" >&2; exit 2 ;;
esac

model=${PI_MODEL:?PI_MODEL is not configured (see .env.controller)}
thinking=${PI_THINKING:?PI_THINKING is not configured (see .env.controller)}
# An unset session directory is a DERIVATION of HOME, not a config default.
session_dir=${PI_SESSION_DIR:-"$HOME/.pi/agent/sessions"}
# A subscription route overrides all three from its own agent dir below; it needs
# no Open Design account, so the selection block is skipped for it.
if [[ -n $pi_subscription_subaccount ]]; then
  route_record=openai-codex-$pi_subscription_subaccount
fi

if [[ -n $pi_subscription_subaccount ]]; then
  : # selected below, from the agent dir's own settings
elif [[ -n $od_start_kind ]]; then
  case $od_start_kind in
    auto)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start-pi auto) || exit $?
      ;;
    auto-resume)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start-pi auto "$session_id") || exit $?
      ;;
    resume)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start-pi-resume "$od_recorded_account" "$session_id") || exit $?
      ;;
    pinned)
      if [[ $mode == resume ]]; then
        CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
          start-pi "$od_account" "$session_id" >/dev/null || exit $?
      else
        CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
          start-pi "$od_account" >/dev/null || exit $?
      fi
      ;;
  esac
  case $od_account in
    volker|github2) route_record=deepseek-pi-$od_account ;;
    *) echo 'Open Design account selector returned an invalid account' >&2; exit 2 ;;
  esac
else
  echo 'pi route did not select an Open Design account' >&2
  exit 2
fi

if [[ ! -r $HOME/.env.ai ]]; then
  [[ -n $pi_subscription_subaccount ]] || {
    echo "pi route requires the local \$HOME/.env.ai file" >&2
    exit 2
  }
fi
if [[ -z $pi_subscription_subaccount ]]; then
# shellcheck disable=SC1091
if ! . "$HOME/.env.ai" >/dev/null 2>&1; then
  echo 'could not load the local pi API-key environment' >&2
  exit 2
fi
fi
if [[ -z $pi_subscription_subaccount ]]; then
case $od_account in
  volker)
    # Length test, never a value test: `bash -x` would trace the value into stderr.
    # shellcheck disable=SC2015 # intended: any failed test (unset or empty) takes the error branch
    [[ -v OPENDESIGN_API_KEY_VOLKER ]] && (( ${#OPENDESIGN_API_KEY_VOLKER} > 0 )) || {
      echo "OPENDESIGN_API_KEY_VOLKER is not set by \$HOME/.env.ai" >&2
      exit 2
    }
    export OPENDESIGN_API_KEY_VOLKER
    unset OPENDESIGN_API_KEY_GITHUB2
    provider=opendesign_volker
    ;;
  github2)
    # shellcheck disable=SC2015 # intended: any failed test (unset or empty) takes the error branch
    [[ -v OPENDESIGN_API_KEY_GITHUB2 ]] && (( ${#OPENDESIGN_API_KEY_GITHUB2} > 0 )) || {
      echo "OPENDESIGN_API_KEY_GITHUB2 is not set by \$HOME/.env.ai" >&2
      exit 2
    }
    export OPENDESIGN_API_KEY_GITHUB2
    unset OPENDESIGN_API_KEY_VOLKER
    provider=opendesign_github2
    ;;
esac
fi

if [[ -n $pi_subscription_subaccount ]]; then
  # The subscription route: one agent dir per subscription, everything else
  # (provider, model, thinking, session storage) comes from that dir.
  pi_agent_dir=$HOME/.pi-codex-$pi_subscription_subaccount
  if [[ ! -r $pi_agent_dir/auth.json ]]; then
    printf 'pi subscription route needs the seeded credential file %s/auth.json (see %s/README.md)\n' \
      "$pi_agent_dir" "$pi_agent_dir" >&2
    exit 2
  fi
  # Never a value test: the check is pi's own, run without printing anything.
  if ! PI_CODING_AGENT_DIR="$pi_agent_dir" pi auth check --provider openai-codex --json \
      >/dev/null 2>&1; then
    printf 'pi subscription route: %s is not ready (run: PI_CODING_AGENT_DIR=%s pi auth check --provider openai-codex)\n' \
      "openai-codex" "$pi_agent_dir" >&2
    printf '  a codex login refreshes ONLY the codex copy; reseed pi with: %s/pi-auth-reseed.py --from-codex-home <codex-home> --pi-account %s\n' \
      "${BASH_SOURCE[0]%/*}" "$pi_subscription_subaccount" >&2
    exit 2
  fi
  # The agent dir owns this subscription's defaults (defaultProvider,
  # defaultModel, modelThinkingLevels); read them rather than duplicating a
  # model name here, so the README and settings.json stay the single source.
  # Either can still be overridden per launch, which is how a rare escalation to
  # a bigger model is expressed.
  pi_setting() { # pi_setting <key>: the agent dir's settings.json value, or empty
    python3 -I - "$pi_agent_dir/settings.json" "$1" <<'PY' 2>/dev/null || :
import json, sys
try:
    print(json.load(open(sys.argv[1], encoding="utf-8")).get(sys.argv[2], ""))
except Exception:
    pass
PY
  }
  pi_provider=$(pi_setting defaultProvider)
  pi_model=$(pi_setting defaultModel)
  # A controller.local.env may carry PI_MODEL for the Open Design route; leaving
  # it in place would hand DeepSeek's model id to the OpenAI provider. The
  # subscription's model therefore takes precedence over the ambient value, and
  # only an explicit PI_COROUTE_MODEL overrides it. Precedence, highest first:
  # PI_COROUTE_MODEL (per-launch override), the agent dir's own settings.json
  # defaultModel, then PI_SUB_MODEL from `.env.controller` (a REFUSAL when it is
  # missing, never a literal model id in this script -- operator rule 2026-12-25).
  provider=${PI_CODEX_PROVIDER:-${pi_provider:-openai-codex}}
  model=${PI_COROUTE_MODEL:-${pi_model:-${PI_SUB_MODEL:?PI_SUB_MODEL is not set: it comes from scripts/controller/.env.controller (the OpenAI subscription fallback model)}}}
  thinking=${PI_COROUTE_THINKING:?PI_COROUTE_THINKING is not configured (see .env.controller)}
  session_dir=$pi_agent_dir/sessions
  export PI_CODING_AGENT_DIR=$pi_agent_dir
fi

prompt_text=''
IFS= read -r -d '' prompt_text < "$prompt" || :
continue_prompt=''
IFS= read -r -d '' continue_prompt < "$continue_prompt_file" || :
# The mode's fixed rule paragraph, appended after the brief with one blank line
# between them. The brief itself is never rewritten (it is the caller's file);
# the prompt pi receives is the brief PLUS this paragraph, on the first launch of
# every invocation (a resume is a launch too). The EMPTY-COMPLETION continuation
# is the one other prompt this wrapper sends, so it carries the same paragraph.
rules_text=''
IFS= read -r -d '' rules_text < "$rules_file" || :
printf -v prompt_text '%s\n%s' "$prompt_text" "$rules_text"
printf -v continue_prompt '%s\n%s' "$continue_prompt" "$rules_text"
# THE EXPECTED REPORT PATH IS TOLD TO THE AGENT, NOT ONLY CHECKED AFTERWARDS (AGC-64).
# `--report` was validated (absolute, `:351`) and then checked for existence at the end (`:1810`),
# but its value never reached any prompt: the agent learned the path ONLY from the caller's
# hand-written brief, and a brief that names it RELATIVELY leaves the agent to choose its own
# location inside the worktree -- write a complete report there and get stamped `NO-REPORT`
# because the wrapper looked where it alone knew to look. Measured 2026-12-17 on two consecutive
# runs by vbpub-ciu. It goes HERE, after the rule paragraph and before the yield block, so the
# first launch AND the EMPTY-COMPLETION continuation carry it (both are built from these two
# variables), and so does a review, whose report is equally checked at the end.
if [[ -n $report_path ]]; then
  printf -v prompt_text '%s\n%s' "$prompt_text" "Your report MUST be written to exactly this path, creating its directory if needed: $report_path"
  printf -v continue_prompt '%s\n%s' "$continue_prompt" "Your report MUST be written to exactly this path, creating its directory if needed: $report_path"
fi
# The voluntary-YIELD block goes LAST in every implementer prompt, after the rule
# paragraph: the rule paragraph forbids experiments and kills, and the yield
# block tells the agent when to stop and what to write when it does. Both
# prompts of this launch carry it, the first one and the EMPTY-COMPLETION
# continuation, exactly like the rule paragraph.
#
# A controller that rendered this run's YIELD block by hand (the E-021 chain
# procedure) leaves exactly one copy: this wrapper appends its own only when the
# caller's prompt does not already name THIS run together with its own
# priming-brief path. A block naming any OTHER run is the caller's mistake and
# is left alone, so it stays visible instead of being masked by a second copy.
# A resume that is narrowed to REVIEW after the claim (`recheck_claimed_resume_mode`
# can set run_mode=review once this wrapper owns the name) must not carry the
# implementer block: the decision above was taken from the pre-claim mode, so it
# is re-checked against the CURRENT mode here, immediately before the append.
if (( yield_block_enabled == 1 )) && [[ $run_mode != implementer ]]; then
  yield_block_enabled=0
  printf 'pi-impl: run %s is %s after the claim; not appending the implementer yield block\n' \
    "$name" "$run_mode" >&2
fi
if (( yield_block_enabled == 1 )) && \
  [[ $prompt_text == *"Your run name is $name, your priming-brief path is $out/$name.prime.md"* ]]; then
  yield_block_enabled=0
  printf 'pi-impl: the caller prompt already carries this run %s E-021 yield block; not appending a second copy\n' "$name" >&2
fi
if (( yield_block_enabled == 1 )); then
  yield_block_text=''
  IFS= read -r -d '' yield_block_text < "$yield_block_file" || :
  # Every replacement is QUOTED: bash 5.2's pattern substitution replaces an
  # unquoted `&` with the matched text, and a run name or a runs directory may
  # contain one (the default runs dir is `$CONTROLLER_HOME/runs/`, and a caller
  # may name any absolute one).
  yield_block_text=${yield_block_text//@E021_RUN@/"$name"}
  yield_block_text=${yield_block_text//@E021_PRIME@/"$out/$name.prime.md"}
  yield_block_text=${yield_block_text//@E021_SOFT@/"$e021_soft"}
  yield_block_text=${yield_block_text//@E021_HARD@/"$e021_hard"}
  printf -v prompt_text '%s\n%s' "$prompt_text" "$yield_block_text"
  printf -v continue_prompt '%s\n%s' "$continue_prompt" "$yield_block_text"
  printf 'pi-impl: implementer prompt carries the E-021 yield block for %s (soft %s, hard %s)\n' \
    "$name" "$e021_soft" "$e021_hard" >&2
fi
if [[ $pi_transport == rpc ]]; then
  # `--mode rpc` replaces `-p --mode json` and NOTHING else: every element after
  # these two is built exactly as the print transport builds it, so a review
  # argv, the extensions, PI_EXTRA_ARGS and the `--session` suffix are identical
  # in both transports.
  base_pi_args=(--mode rpc --model "$provider/$model" --thinking "$thinking" --session-dir "$session_dir")
else
  base_pi_args=(-p --mode json --model "$provider/$model" --thinking "$thinking" --session-dir "$session_dir")
fi
# Every implementer invocation carries the protected shell extension, including
# the first launch, a resume and each automatic continuation. `--no-extensions`
# excludes project/user extension discovery but keeps the explicit `-e` path.
if [[ $run_mode == implementer ]]; then
  base_pi_args+=(--no-extensions)
  if [[ $pidns_mode == on ]]; then
    base_pi_args+=(-e "$pidns_extension")
  fi
  # Context size and the forced yield reach the agent inside the harness (CTL-88).
  export PI_CTX_RUN=$name PI_CTX_PRIME=$out/$name.prime.md
  base_pi_args+=(-e "$ctx_extension" -e "$note_extension")
fi
# A review's read-only set comes from its one definition (pi-review-argv) and is
# part of the wrapper's OWN argv, so every path below -- the first run, a resume
# and every automatic continuation -- carries it through invoke_pi unchanged.
if [[ $run_mode == review ]]; then
  base_pi_args+=("${review_argv[@]}")
fi
# PI_EXTRA_ARGS is appended after the wrapper's own arguments: a caller can add
# arguments, never replace the launch contract (reserved flags are refused above).
(( ${#extra_pi_args[@]} == 0 )) || base_pi_args+=("${extra_pi_args[@]}")
resume_target=''
[[ $mode != resume ]] || resume_target=$session_id
if [[ $pi_transport == rpc ]]; then
  printf 'pi-impl: transport rpc for %s; pi-run-ctl.sh %s sends state, steer, abort or compact to this run\n' \
    "$name" "$name" >&2
fi

# Every refusal is behind us (a bad route, blocked accounts, a missing local
# credential file or key): the launch is real. Only now does this invocation write
# its identity into the name's owner record and touch the name's own records. A
# launch that refused earlier leaves the previous owner's identity, the previous
# completion marker and the previous worktree/route/thread records exactly as they
# were, so job-check never reports DIED for a name that never started and a
# refused new launch leaves no evidence that would refuse the retry.
if (( retire_existing == 1 )); then
  # Forced reuse of a name that has evidence: the previous identity moves aside
  # instead of being overwritten, and the caller is told what was retired and why.
  if ! persist_retired_run_session_mode "$name"; then
    echo "controller: could not preserve the pi session mode for $name; refusing to retire its records" >&2
    exit 2
  fi
  if retired=$(controller_run_retire_records "$name" "$review_wrapper_owned"); then
    printf 'pi-impl: CONTROLLER_RUN_FORCE=1 retired %s records into %s\n' "$name" "$retired" >&2
    printf '  retired: %s\n' "${existing[@]}" >&2
  else
    echo "controller: could not retire the records of $name; refusing to overwrite them" >&2
    exit 2
  fi
fi
if [[ $mode == resume ]]; then
  # The session lock was acquired before mode resolution. Persist the effective
  # mode and release it before pi starts; a second run name now observes review
  # before it can claim its own name or launch.
  write_session_mode "$session_id" || exit 2
  release_session_mode_lock
fi
controller_run_record_owner
printf '%s\n' "$worktree" > "$out/$name.wt"
printf '%s\n' "$route_record" > "$out/$name.route"
# The mode is a name-owned record like the route, written only by a launch that
# got past every refusal, so a refused launch cannot change the mode a resume
# will be forced into.
printf '%s\n' "$run_mode" > "$out/$name.mode"
# The CANONICAL role rides beside it (AGC-10). `.mode` keeps its two-word grammar
# because every resume path reads it, so `series-reviewer` would otherwise be
# indistinguishable from `reviewer` on a later resume and silently downgraded. A
# resume reads this file and re-states the role it records; the mode stays the
# authority for the tool set, exactly as before.
printf '%s\n' "$(agent_role_canonical "${requested_role:-$run_mode}")" > "$out/$name.role"
# WHICH TRANSPORT this launch used, as a fact of the RUN (AGC-50 part 2). Steerability is decided
# at LAUNCH time and was recoverable only from global config, which is wrong for any run another
# controller launched under a different env -- so a reader could not tell a steerable run from an
# unsteerable one. Written with the other name-owned records, after every refusal, so it describes
# the run that actually exists.
printf '%s\n' "$pi_transport" > "$out/$name.transport"
# WHICH MODEL this launch actually selected, as a fact of the RUN (AGC-53). Route and model are two
# vocabularies with no join -- `openai-codex-github2` and `openai-codex-volker` both resolve to
# `gpt-6-luna` from their agent dir's settings.json -- so a trailer audit keyed on the ROUTE checks a
# value the brief chose instead of the model that ran. Recording the model lets `job-check.sh` compare
# RECORDED MODEL against COMMIT TRAILER, which is the audit that should exist. Written with the other
# name-owned records, after every refusal; `unknown` is a recorded fact, not a missing one.
printf '%s\n' "${model:-unknown}" > "$out/$name.model"
if [[ $mode == resume ]]; then
  rm -f -- "$out/$name.done"
  printf '%s\n' "$session_id" > "$out/$name.thread"
fi

# One pi invocation. $3 is 1 for the first run (truncate stream and stderr) and
# 0 for a continuation that APPENDS to the run's stream and stderr directly, so
# the liveness sidecar and every stream reader see the continuation's events as
# they happen (a continuation continues the whole task and can run for hours).
#
# The transport decides only HOW the same argv is started. In `rpc` the RPC
# driver is the process this wrapper waits on: it owns the pi child, writes the
# run stream itself (it emits the `session` record RPC mode does not), and is
# reachable for `state`, `steer`, `abort` and `compact` through
# `pi-run-ctl.sh`. In `rpc` the prompt is NOT an argv element (RPC mode rejects
# `@file` prompt arguments and takes prompts as a command), so it travels
# through `--prompt`; after a compaction the driver sends its OWN resume prompt
# (a compaction is not an empty completion, so the wrapper's empty-completion
# text would be false there).
invoke_pi() {
  local prompt_text=$1 stream=$2 first_run=$3
  local -a argv=("${base_pi_args[@]}")
  sanitize_bash_child_environment
  [[ -z $resume_target ]] || argv+=(--session "$resume_target")
  # The shim directory goes FIRST on the agent's PATH and only there: this
  # wrapper's own commands keep the caller's PATH. pi's bash tool hands its
  # inherited environment to the shell it spawns, so the agent sees the shims.
  # `${PATH:+:$PATH}` and not `${PATH-}`: an UNSET or EMPTY PATH would otherwise
  # hand the child a trailing empty field, and an empty PATH field means the
  # CURRENT DIRECTORY (the worktree) both to the shim's own lookup and to every
  # command the agent runs.
  if [[ $pi_transport == rpc ]]; then
    if [[ $first_run == 1 ]]; then
      (cd -- "$worktree" && controller_close_ownership_fds \
        && PATH=$pi_shims_dir${PATH:+:$PATH} exec /usr/bin/env -u SHELLOPTS -u BASHOPTS nice \
        python3 -I "$rpc_driver" run --run="$name" --runs-dir="$out" \
        --prompt="$prompt_text" \
        -- pi "${argv[@]}" \
        < /dev/null > "$stream" 2> "$out/$name.err")
    else
      (cd -- "$worktree" && controller_close_ownership_fds \
        && PATH=$pi_shims_dir${PATH:+:$PATH} exec /usr/bin/env -u SHELLOPTS -u BASHOPTS nice \
        python3 -I "$rpc_driver" run --run="$name" --runs-dir="$out" \
        --prompt="$prompt_text" \
        -- pi "${argv[@]}" \
        < /dev/null >> "$stream" 2>> "$out/$name.err")
    fi
  elif [[ $first_run == 1 ]]; then
    (cd -- "$worktree" && controller_close_ownership_fds \
      && PATH=$pi_shims_dir${PATH:+:$PATH} exec /usr/bin/env -u SHELLOPTS -u BASHOPTS nice pi "${argv[@]}" -- "$prompt_text" \
      < /dev/null > "$stream" 2> "$out/$name.err")
  else
    (cd -- "$worktree" && controller_close_ownership_fds \
      && PATH=$pi_shims_dir${PATH:+:$PATH} exec /usr/bin/env -u SHELLOPTS -u BASHOPTS nice pi "${argv[@]}" -- "$prompt_text" \
      < /dev/null >> "$stream" 2>> "$out/$name.err")
  fi
}

# Classify the last assistant message of the (possibly appended) run stream.
# Fields, tab separated: session id, stop reason, usage-limited flag, settled
# flag, aborted flag, has-text flag, has-tool-call flag, context-guard flag (the
# last tool results include a CTL-88 block and no assistant message follows).
# The turn count, tool
# call count and token total are the live sidecar's job (pi-live.py).
inspect_run() {
  python3 -I - "$out/$name.jsonl" "$out/$name.last.txt" <<'PY'
import json
import sys
from pathlib import Path

stream = Path(sys.argv[1])
last_text = ""
session_id = ""
stop_reason = ""
usage_limited = False
settled = False
aborted = False
has_tool_call = False
guard_ended = False

def coding_plan(value):
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, dict):
            if current.get("code") == "insufficient_balance":
                return True
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)
    return False

def message_text(message):
    value = message.get("content")
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        chunks = []
        for part in value:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                chunks.append(part["text"])
        return "".join(chunks)
    return message.get("text", "") if isinstance(message.get("text"), str) else ""

def has_tool_calls(message):
    value = message.get("content")
    if isinstance(value, list):
        for part in value:
            if isinstance(part, dict) and part.get("type") == "toolCall":
                return True
    return False

with stream.open(encoding="utf-8", errors="replace") as source:
    for line in source:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "session" and not session_id:
            value = event.get("id") or event.get("sessionId")
            if isinstance(value, str):
                session_id = value
        if event.get("type") == "message_end":
            message = event.get("message")
            if (isinstance(message, dict) and message.get("role") == "toolResult"
                    and message.get("isError") is True
                    and message_text(message).startswith("[context] Blocked")):
                guard_ended = True
            if isinstance(message, dict) and message.get("role") == "assistant":
                guard_ended = False
                stop_reason = str(message.get("stopReason") or "")
                last_text = message_text(message)
                has_tool_call = has_tool_calls(message)
                error_message = message.get("errorMessage")
                if stop_reason == "error" and isinstance(error_message, str):
                    prefix, separator, encoded = error_message.partition(":")
                    if separator and prefix.strip() == "402":
                        try:
                            usage_limited = coding_plan(json.loads(encoded.strip()))
                        except ValueError:
                            usage_limited = False
        if event.get("type") == "agent_settled":
            settled = True
            aborted = event.get("aborted") is True

Path(sys.argv[2]).write_text(last_text + "\n", encoding="utf-8")
print("\t".join((
    session_id, stop_reason, "1" if usage_limited else "0",
    "1" if settled else "0", "1" if aborted else "0",
    "1" if last_text.strip() else "0", "1" if has_tool_call else "0",
    "1" if guard_ended else "0",
)))
PY
}

# Report the last outcome class. $1 is the pi exit status; the remaining
# classification facts come from inspect_run.
# AGC-64 HALF 2: where else a report LOOKS like it exists, when the expected
# path is absent. Two sources, both already on disk and neither a guess:
#   (1) the worktree's changed/untracked files whose path reads as a report
#       (`*/reports/*.md` or any *.md under a reports dir) -- from the porcelain
#       output the caller already has, so this costs no extra git call;
#   (2) the run's own commits ahead of its upstream, since a run that committed
#       its report leaves nothing in `git status`.
# Prints ONE space-separated list of paths, or nothing. It NEVER decides that one
# of them IS the report: that is the controller's call, and a wrapper that guessed
# would be inventing the very claim this label exists to stop inventing.
report_looking_files() {
  local wt=$1 status=$2 f base
  {
    printf '%s\n' "$status" | while IFS= read -r f; do
      [[ -n $f ]] || continue
      # A DELETED entry is not a report that exists elsewhere: `D` in either
      # column means the file is GONE, and naming it would invert the fact this
      # line is written to carry. Measured while unit-testing this: without the
      # guard, ` D docs/reports/old.md` was reported as a candidate.
      [[ ${f:0:2} == *D* ]] && continue
      f=${f:3}                      # strip the two status columns and the space
      [[ $f == *reports/*.md || $f == *report*.md ]] && printf '%s\n' "$f"
    done
    # (2) commits this run made that its BASE does not have, since a run that
    # COMMITTED its report leaves nothing in `git status`. `@{upstream}` is not
    # used: a gate worktree is typically detached, where it resolves to nothing
    # and the source would silently contribute no evidence. The base is resolved
    # ONCE, preferring the tracked upstream and falling back to origin/main --
    # the base this kit's own fixtures and worktrees carry.
    base=$(git -C "$wt" --no-optional-locks rev-parse --verify --quiet '@{u}' 2>/dev/null) \
      || base=$(git -C "$wt" --no-optional-locks rev-parse --verify --quiet 'origin/main' 2>/dev/null) \
      || base=''
    if [[ -n $base ]]; then
      git -C "$wt" --no-optional-locks log --name-only --pretty=format: \
          "$base..HEAD" 2>/dev/null | grep -E 'report' || true
    fi
  } | sort -u
}

classify_run() {
  local rc=$1
  if [[ $stop_reason == error && $usage_limited == 1 ]]; then
    echo USAGE-LIMIT
  elif [[ $stop_reason == error ]]; then
    echo ERROR
  elif [[ $rc != 0 ]]; then
    echo ERROR
  elif [[ $settled != 1 || $aborted != 0 || -z $thread_id ]]; then
    echo INCOMPLETE
  elif [[ $stop_reason == length ]]; then
    # The context window filled: a real end state of a long run, with a DIFFERENT
    # remedy from an unattributable stream. Decided before the generic
    # not-a-stop branch, and never continued.
    echo CONTEXT-FULL
  elif [[ $guard_ended == 1 ]]; then
    # The context guard ended a run that kept calling blocked tools (CTL-88):
    # unfinished work, whatever the stop reason or the last message says.
    echo CONTEXT-BLOCKED
  elif [[ $stop_reason != stop ]]; then
    echo INCOMPLETE
  elif [[ $has_text != 1 && $has_tool_call == 1 ]]; then
    # A settled message that ends on a tool call and says nothing: the run
    # stopped mid-work. Not a success (the contract requires text), and not an
    # EMPTY-COMPLETION (that class is the one the wrapper continues).
    echo TOOL-CALL-NO-TEXT
  elif [[ $has_text != 1 ]]; then
    # No text and no tool call: pi treats that as the end of the run, so a
    # provider/model anomaly shows up as an exit-0 stop with nothing said.
    echo EMPTY-COMPLETION
  elif ! worktree_state=$(git -C "$worktree" --no-optional-locks status --porcelain 2>/dev/null); then
    # A worktree that cannot answer must not read as clean (fail closed).
    echo INCOMPLETE
  elif [[ -n $worktree_state ]]; then
    echo UNCOMMITTED
  elif [[ -n $report_path && ! -f $report_path ]]; then
    # AGC-64 HALF 2 (CTL-…): the LABEL stays in the closed vocabulary (`NO-REPORT`
    # is parsed downstream -- lib.sh's read_run_outcome, job-status, ctl-status,
    # h-pi-review -- so renaming it would break every consumer), but the bare echo
    # made `NO-REPORT` mean two OPPOSITE states at once: "the run produced no
    # report", and "the run produced a report the wrapper looked for in the wrong
    # place". Measured 2026-12-17 on two consecutive runs: both ended
    # `EXIT=0 OUTCOME=NO-REPORT` having written complete reports elsewhere.
    # The discriminator is already ON DISK, so it is consulted here rather than
    # turned into a brief-side convention a later controller forgets. The second
    # line is ADDITIVE (the first line keeps its historical shape, which every
    # parser reads with `%%[[:space:]]*`), and names only FACTS -- a path, never a
    # verdict: the controller still decides whether what it finds is the report.
    # The discriminator is computed by the CALLER, not here: every caller does
    # `outcome=$(classify_run "$rc")`, and a command substitution runs in a
    # SUBSHELL, so a global assigned here is discarded -- measured live, the
    # function computed the right path and the record still said `none`.
    echo NO-REPORT
  else
    echo SUCCESS
  fi
}

live_pid=''
live_stop() {
  [[ -n $live_pid ]] || return 0
  kill -- "$live_pid" 2>/dev/null || true
  wait "$live_pid" 2>/dev/null || true
  live_pid=''
}
# Every exit path drops the name: the EXIT trap covers success, an error path
# and SIGTERM (bash runs it for TERM), and a SIGKILL leaves it to the kernel,
# which releases the flock when the last holder dies.
trap 'live_stop; controller_run_release' EXIT
if [[ ${PI_LIVE:?PI_LIVE is not configured (see .env.controller)} == 1 ]]; then
  # The sidecar must not inherit the name lock: it can outlive a killed wrapper
  # by one interval, and it holds no ownership of the run name.
  ( controller_close_ownership_fds
    exec python3 "$SCRIPT_DIR/pi-live.py" --stream "$out/$name.jsonl" --worktree "$worktree" \
      --out "$out/$name.live" --run "$name" --wrapper-pid $$ --interval "$live_interval" \
      >/dev/null 2>>"$out/$name.err" ) &
  live_pid=$!
fi

# A resumed run keeps the retry history of its earlier invocations.
if [[ $mode == new ]]; then : > "$out/$name.events"; else : >> "$out/$name.events"; fi
if invoke_pi "$prompt_text" "$out/$name.jsonl" 1; then
  rc=0
else
  rc=$?
fi

inspection=$(inspect_run)
IFS=$'\t' read -r stream_session stop_reason usage_limited settled aborted \
  has_text has_tool_call guard_ended <<< "$inspection"
stream_session_mismatch=0
if [[ $mode == resume && -n $stream_session && $stream_session != "$session_id" ]]; then
  printf 'pi-impl: resumed session %s produced stream session %s; refusing the mismatched run\n' \
    "$session_id" "$stream_session" >&2
  stream_session_mismatch=1
  rc=2
  thread_id=$session_id
else
  thread_id=${stream_session:-$session_id}
fi
if [[ -n $thread_id && $stream_session_mismatch == 0 ]]; then
  printf '%s\n' "$thread_id" > "$out/$name.thread"
  # A completed invocation learns its session id from pi's stream and then
  # records the mode. While the invocation is still running, resume resolution
  # can recover the id and mode from the bounded stream head plus this name's
  # mode record.
  if ! write_session_mode "$thread_id"; then
    printf 'pi-impl: session mode for %s could not be recorded; the run-name mode remains available\n' \
      "$thread_id" >&2
  fi
  # The Open Design thread->account map exists to keep those two API-key
  # accounts apart; a subscription route has no such account, and writing an
  # empty one into the map would make the next deepseek-pi resume believe it
  # belongs to an account that does not exist.
  if [[ -z $pi_subscription_subaccount ]]; then
    if CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
      record-thread "$thread_id" "$od_account"; then
      :
    else
      thread_state_rc=$?
      printf 'Open Design session-account bookkeeping failed for run %s (exit %s); preserving pi exit %s\n' \
        "$name" "$thread_state_rc" "$rc" >&2
    fi
  fi
fi
outcome=$(classify_run "$rc")
if (( stream_session_mismatch == 1 )); then outcome=ERROR; fi

# Continue the SAME session only for the EMPTY-COMPLETION class, which is a
# provider/model anomaly. Every other class is a real state the controller must
# see; nothing is retried on a count of turns, tokens or tool calls.
attempt=0
resume_target=$thread_id
while (( attempt < retry_limit )) && [[ $outcome == EMPTY-COMPLETION ]]; do
  if [[ -z $thread_id ]]; then
    printf '{"ev":"continue-skipped","reason":"no pi session id in the stream"}\n' \
      >> "$out/$name.events"
    break
  fi
  attempt=$((attempt + 1))
  printf '{"ev":"empty-completion-retry-start","attempt":%s}\n' "$attempt" >> "$out/$name.events"
  if invoke_pi "$continue_prompt" "$out/$name.jsonl" 0; then
    attempt_rc=0
  else
    attempt_rc=$?
  fi
  rc=$attempt_rc
  inspection=$(inspect_run)
  IFS=$'\t' read -r stream_session stop_reason usage_limited settled aborted \
    has_text has_tool_call guard_ended <<< "$inspection"
  thread_id=${stream_session:-$thread_id}
  if [[ -n $thread_id ]]; then
    if ! write_session_mode "$thread_id"; then
      printf 'pi-impl: session mode for %s could not be recorded after continuation; the run-name mode remains available\n' \
        "$thread_id" >&2
    fi
  fi
  outcome=$(classify_run "$rc")
  printf '{"ev":"empty-completion-retry","attempt":%s,"exit":%s,"outcome":"%s"}\n' \
    "$attempt" "$rc" "$outcome" >> "$out/$name.events"
done
if (( attempt > 0 )) && [[ $outcome == EMPTY-COMPLETION ]]; then
  outcome=EMPTY-COMPLETION-RETRIES-EXHAUSTED
fi

if (( stream_session_mismatch == 0 )) && [[ -z $pi_subscription_subaccount ]]; then
  if CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" block-run "$od_account" \
    "$out/$name.err" "$out/$name.jsonl"; then
    :
  else
    bookkeeping_rc=$?
    printf 'block-run bookkeeping failed for run %s (exit %s); preserving pi exit %s\n' \
      "$name" "$bookkeeping_rc" "$rc" >&2
  fi
fi

printf '{"ev":"outcome","exit":%s,"outcome":"%s","retries":%s}\n' \
  "$rc" "$outcome" "$attempt" >> "$out/$name.events"
printf 'EXIT=%s OUTCOME=%s\n' "$rc" "$outcome" > "$out/$name.done"
# AGC-64 HALF 2: `NO-REPORT` alone cannot be told from "a report exists elsewhere",
# so when that is the label the record names what else LOOKS like one. Additive:
# line 1 keeps its historical shape, which every parser reads to whitespace.
if [[ $outcome == NO-REPORT ]]; then
  # Computed HERE, in the caller's own shell. Assigning it inside classify_run
  # does not work: every caller runs it in a command substitution, whose
  # SUBSHELL discards the assignment -- measured live, the function printed the
  # right path on stderr and the record still said `none`.
  report_elsewhere=$(report_looking_files "$worktree" "${worktree_state:-}") || report_elsewhere=''
  printf 'REPORT-ELSEWHERE=%s\n' "${report_elsewhere:-none}" >> "$out/$name.done"
fi
if (( attempt > 0 )); then printf 'RETRIES=%s\n' "$attempt" >> "$out/$name.done"; fi
live_stop
exit "$rc"
