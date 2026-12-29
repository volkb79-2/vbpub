#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Launch one Codex implementation or review job and persist its run stream locally.
# Usage: codex-impl.sh <worktree> <prompt-file> <run-name> [resume <session-id>] [--report <absolute-path>]
#
# A run NAME is owned by one live wrapper: the invocation takes an exclusive
# flock on <runs-dir>/<name>.lock (lib.sh controller_run_claim) before it writes
# any name-owned record and releases it on every exit path, so a second
# invocation on the same name is refused with exit 2 and the live owner's pid.
# The lock file also records the owner's identity (pid, start epoch, the pid's
# kernel start ticks, boot id), which is what lets a reader name a DEAD owner.
#
# The Codex child does NOT inherit that lock: every launch path here closes the
# ownership descriptor (`controller_close_ownership_fds`, lib.sh) immediately
# before exec, exactly as pi-impl.sh does. A Codex agent can outlive a killed
# wrapper by hours and a daemon it leaves behind can outlive both, so without
# that close a SIGKILLed wrapper strands its run name while the child lives -
# job-check then says DIED and advises a relaunch that refuses with exit 2.
#
# Prompt scaffolding (CTL-102, 2026-12-05): the prompt file is the BRIEF and is
# never rewritten. Like pi-impl.sh this wrapper appends, in this order, the
# run mode's fixed rule paragraph (`implementer-prompt-rules.md`, or
# `review-prompt-rules.md` when CODEX_RUN_MODE=review) and — implementer mode
# only — the rendered E-021 voluntary-yield block naming this run's own
# priming-brief path, so a Codex implementer yields with a brief a successor can
# be primed from instead of stopping silently. A missing rule file or yield
# block is a refusal BEFORE the run name is claimed, never a launch without them.
#
# Every exit path writes <run>.done as `EXIT=<n> OUTCOME=<class>
# AUTORESUME=<k> EFFORT=<value>`. The class is `CODE-EXIT` (the Codex stream
# carries no pi stop reason, so the one fact this wrapper can state is the
# child's own exit status), except `NO-REPORT` when a `--report` path was given
# and the child exited 0 without writing it. A resume that is killed before it
# reaches the marker leaves no `.done`, and `job-check.sh` reports that from the
# owner record as `DIED`, never as `RUNNING`.
#
# Not carried, deliberately: the `.live` progress sidecar and steering. pi's
# sidecar parses pi's event stream; steering needs pi's RPC input channel, which
# `codex exec` has no equivalent of. CTL-102 records both as open.
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init || exit 2

usage() { echo "usage: $0 <worktree> <prompt-file> <run-name> [resume <session-id>] [--report <absolute-path>]" >&2; exit 2; }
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
[[ -z ${CODEX_REPORT-} ]] || report_path=${report_path:-$CODEX_REPORT}
(( ${#positional[@]} >= 3 && ${#positional[@]} <= 5 )) || usage
worktree=$(realpath -e -- "${positional[0]}") || usage
prompt=$(realpath -e -- "${positional[1]}") || usage
name=${positional[2]}
[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || { echo "invalid run name: $name" >&2; exit 2; }
mode=${positional[3]:-new}
session_id=${positional[4]:-}
if [[ $mode == resume ]]; then [[ -n $session_id ]] || usage
elif [[ $mode != new || ${#positional[@]} -gt 4 ]]; then usage
fi
if [[ -n $report_path ]]; then
  [[ $report_path == /* ]] || { echo 'report path must be absolute' >&2; exit 2; }
fi
out=$CONTROLLER_RUNS_DIR

# The prompt scaffolding (CTL-102), resolved and validated BEFORE the run name is
# claimed: a launch that cannot carry the mode's rule paragraph (or, for an
# implementer, the rendered yield block) is refused here rather than started
# without the contract it promises. The BRIEF file itself is never rewritten;
# only the text sent to the child carries the appended paragraphs.
#
# The selector is `AGENT_ROLE` for every harness (AGC-10); `CODEX_RUN_MODE`
# remains its one-release alias and `h-codex-review.sh` still sets it, so the
# role a review launch runs under is the same one `AGENT_ROLE=reviewer` names.
# `agent_role` refuses two selectors that disagree rather than resolving by
# precedence, and answers `reviewer` for the older `review` spelling.
run_mode=$(agent_role codex implementer) || { echo 'codex: the launch role is not a usable role' >&2; exit 2; }
codex_exec_flags=()
# `--ephemeral` belongs to the REVIEW role, not to the alias spelling: it is what
# keeps a reviewer from writing a session record into the account's home.
case $run_mode in
  reviewer|series-reviewer) codex_exec_flags+=(--ephemeral) ;;
esac
rule_file=$SCRIPT_DIR/implementer-prompt-rules.md
# The flat md files are the no-agctl fallback/rollback (a deployed flat tree has no
# agctl/src beside it); the packaged templates through ctl-templates.py are primary.
case $run_mode in
  reviewer) rule_file=$SCRIPT_DIR/review-prompt-rules.md ;;
  # The role decides the PARAGRAPH (AGC-10): a series review states a whole-diff
  # scope, which is a different text and not a different mode.
  series-reviewer) rule_file=$SCRIPT_DIR/series-review-prompt-rules.md ;;
esac
if [[ ! -r $rule_file ]]; then
  echo "codex $run_mode prompt rule file is missing or unreadable: $rule_file" >&2
  echo '  every launch appends its fixed rule paragraph; a prompt without it is not the contract this wrapper promises' >&2
  exit 2
fi
yield_block_file=''
e021_soft=''
e021_hard=''
if [[ $run_mode == implementer ]]; then
  yield_block_file=$SCRIPT_DIR/implementer-yield-block.md
  if [[ ! -r $yield_block_file ]]; then
    echo "codex implementer yield block is missing or unreadable: $yield_block_file" >&2
    echo '  an implementer prompt without it yields with no priming brief; refuse rather than launch' >&2
    exit 2
  fi
  # The thresholds the block renders. They are NOT literals here, and not in
  # `.env.controller` either: the default is the typed controller configuration's
  # `context.worker.soft_tokens`/`hard_tokens` (wheel `controller.defaults.toml`
  # < host `controller.toml`), read through the SAME accessor pi-impl.sh uses
  # (`controller_policy_threshold`, lib.sh), because `pi-ctx-extension.js`
  # enforces the numbers the prompt TOLD the agent. `E021_SOFT`/`E021_HARD` are
  # the caller's overrides (an empty one falls back, as it always did here).
  # This file used to carry 120000/250000 inline while the policy moved to
  # 220000/252000 (operator 2026-12-05): a second source of truth that had
  # already drifted, and the drift is what the accessor removes.
  e021_soft=${E021_SOFT:-$(controller_policy_threshold soft_tokens)}
  e021_hard=${E021_HARD:-$(controller_policy_threshold hard_tokens)}
  for e021_threshold in "$e021_soft" "$e021_hard"; do
    if [[ ! $e021_threshold =~ ^[0-9]{1,9}$ ]] || (( 10#$e021_threshold <= 0 )); then
      echo "E021_SOFT and E021_HARD must be positive integers of at most 9 digits (got soft '$e021_soft', hard '$e021_hard')" >&2
      echo '  their default is context.worker.soft_tokens/hard_tokens in controller.defaults.toml / host controller.toml; fix that or set E021_SOFT/E021_HARD' >&2
      exit 2
    fi
  done
  unset e021_threshold
  if (( 10#$e021_soft > 10#$e021_hard )); then
    echo "E021_SOFT must not exceed E021_HARD (got soft '$e021_soft', hard '$e021_hard')" >&2
    exit 2
  fi
fi
# Ownership first: nothing below may write a name-owned record until this
# invocation holds the name.
controller_run_claim "$name" || exit 2
retire_existing=0
auto_count=0
codex_launched=0
codex_extract_last_text() {
  # The JSON stream is the result: extract the final completed agent message
  # from the child that just exited. A stream with no such item removes the
  # previous producer's file rather than leaving it to read as this run's text.
  python3 - "$1" "$2" <<'PY'
import json
import os
from pathlib import Path
import sys
import tempfile

stream = Path(sys.argv[1])
target = Path(sys.argv[2])
last_text = None
try:
    with stream.open(encoding="utf-8", errors="replace") as source:
        for line in source:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("type") != "item.completed":
                continue
            item = event.get("item")
            if not isinstance(item, dict) or item.get("type") != "agent_message":
                continue
            text = item.get("text")
            if isinstance(text, str):
                last_text = text
except OSError:
    last_text = None

if last_text is None:
    try:
        target.unlink()
    except FileNotFoundError:
        pass
    raise SystemExit(0)

fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write(last_text)
    os.replace(temporary, target)
except BaseException:
    try:
        os.unlink(temporary)
    except FileNotFoundError:
        pass
    raise
PY
}
# The outcome class both .done writers use (CTL-102). NO-REPORT matches pi's
# contract: a run that exited 0 but left no file at the --report path has not
# finished its package, whatever its exit status says. The class is derived
# here, once, so the normal path and the EXIT-trap path cannot disagree.
codex_outcome() { # codex_outcome <exit-status>
  if [[ $1 == 0 && -n $report_path && ! -f $report_path ]]; then
    printf 'NO-REPORT'
  else
    printf 'CODE-EXIT'
  fi
}
# shellcheck disable=SC2329 # installed as the EXIT trap below
codex_finish() {
  # Every exit path (normal, child failure, bookkeeping failure, an error path
  # after the claim) states the run's outcome and drops the name. The marker is
  # written once: the normal path below writes the full one, and this fills it in
  # only when the wrapper exits through some other path. A launched child's
  # stream is also authoritative here, so a signal exit replaces or removes the
  # previous invocation's text before the fresh marker becomes readable.
  local status=$?
  # Only a launched child can exit: before the launch the wrapper states no
  # child outcome at all, and an unlaunched name keeps its "no .done" state.
  if (( codex_launched == 1 )); then
    codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"
    if [[ ! -e $out/$name.done ]]; then
      printf 'EXIT=%s OUTCOME=%s AUTORESUME=%s EFFORT=%s\n' \
        "$status" "$(codex_outcome "$status")" "$auto_count" "$effort" > "$out/$name.done"
    fi
  fi
  controller_run_release
}
trap codex_finish EXIT
# A bare EXIT trap is not enough when the wrapper is signalled: Bash's default
# signal action can terminate it before the bookkeeping runs. Convert the
# interrupt signals into an explicit exit status so `codex_finish` always sees
# the final stream and writes this invocation's marker.
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ $mode == new ]]; then
  existing=()
  for extension in 'done' 'jsonl' 'err'; do
    [[ -e $out/$name.$extension ]] && existing+=("$out/$name.$extension")
  done
  # Codex name reuse follows pi's shared receipt/material shape classifier;
  # in particular a dangling receipt symlink is evidence, not an absent path.
  for extension in review review-d; do
    review_path="$out/$name.$extension"
    review_path_kind "$review_path" || exit 2
    # shellcheck disable=SC2154 # review_path_kind sets the shared classification
    [[ $review_path_class == absent ]] || existing+=("$review_path")
  done
  if (( ${#existing[@]} > 0 )); then
    if [[ ${CONTROLLER_RUN_FORCE:?CONTROLLER_RUN_FORCE is not set: it comes from scripts/controller/.env.controller (0 refuses a name with evidence, 1 replaces one)} != 1 ]]; then
      echo "controller run name already has evidence: $name" >&2
      printf '  %s\n' "${existing[@]}" >&2
      echo 'set CONTROLLER_RUN_FORCE=1 only to replace an intentionally abandoned or failed run' >&2
      # A refusal must not overwrite the identity of the owner it refused on.
      exit 2
    fi
    # Force means RETIRE, exactly as in pi-impl.sh. The retirement itself waits
    # until the launch is real (below): a forced launch that is refused later (a
    # bad route, blocked accounts) must leave the previous records where they are.
    retire_existing=1
  fi
fi

# --- CTL-238: the limit-aware route picker -----------------------------------
# A FRESH launch that names no route/model/effort/home of its own may let the
# probe-free picker (`ctl-pick.py`) name them from the role's selection policy.
# A caller-named CODEX_ROUTE/CODEX_MODEL/CODEX_EFFORT/CODEX_HOME_OVERRIDE (which
# includes the explicit values h-codex-review.sh exports) and a resume keep the
# resolved route untouched. When the picker refuses, or its route cannot be
# expressed in this wrapper's grammar, the configured static default stays and
# ONE explanation line is printed on stderr; the picker never fails a launch.
pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
case $pick_enabled in on|off) ;; *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; exit 2 ;; esac
if [[ $pick_enabled == on && $mode == new ]] \
  && [[ $(agent_role_origin CODEX_ROUTE) != caller && $(agent_role_origin CODEX_MODEL) != caller \
     && $(agent_role_origin CODEX_EFFORT) != caller && $(agent_role_origin CODEX_HOME_OVERRIDE) != caller ]]; then
  pick_json=''
  if pick_json=$(controller_pick_query "$run_mode" "$mode" 0); then
    pick_route_id=$(controller_pick_field "$pick_json" route)
    pick_account=$(controller_pick_field "$pick_json" account)
    pick_model=$(controller_pick_field "$pick_json" model)
    pick_effort=$(controller_pick_field "$pick_json" effort)
    pick_applied=0
    pick_skip=''
    pick_route=''
    pick_home=''
    pick_model_override=0
    case $pick_route_id in
      impl-github2-luna) pick_route=luna; pick_home=$HOME/.codex-github2; pick_applied=1 ;;
      impl-volker-luna) pick_route=luna; pick_home=$HOME/.codex-volker; pick_applied=1 ;;
      review-sol) pick_route=sol; pick_home=$HOME/.codex-github2; pick_applied=1; pick_model_override=1 ;;
      od-eco) pick_route=deepseek-volker; pick_applied=1 ;;
      od-eco-github2) pick_route=deepseek-github2; pick_applied=1 ;;
      *)
        case $pick_account in
          opendesign:volker) pick_route=deepseek-volker; pick_applied=1 ;;
          opendesign:github2) pick_route=deepseek-github2; pick_applied=1 ;;
          codex:github2) pick_route=luna; pick_home=$HOME/.codex-github2; pick_applied=1 ;;
          codex:volker) pick_route=luna; pick_home=$HOME/.codex-volker; pick_applied=1 ;;
          '') pick_skip='the picker answered without an account' ;;
          *) pick_skip="route '$pick_route_id' / account $pick_account is not a codex route this wrapper serves" ;;
        esac ;;
    esac
    if (( pick_applied == 1 )) && [[ $pick_route == luna || $pick_route == sol ]]; then
      if [[ ! -s $pick_home/auth.json ]]; then
        pick_skip="the picked subscription home $pick_home carries no auth.json"; pick_applied=0
      fi
    fi
    if (( pick_applied == 1 )); then
      case $pick_effort in
        minimal|low|medium|high|xhigh|max) ;;
        *) pick_skip="effort '$pick_effort' is not a codex effort"; pick_applied=0 ;;
      esac
    fi
    if (( pick_applied == 1 )) && (( pick_model_override == 1 )) && [[ -z $pick_model ]]; then
      pick_skip='the picker answered without a model'; pick_applied=0
    fi
    if (( pick_applied == 1 )); then
      # The picked tuple applies to THIS launch only: assigned to the wrapper's
      # own variables, never written to a config file. An Open Design route is
      # PINNED to the picked account (deepseek-volker|deepseek-github2), never
      # the automatic `deepseek` old-alternates-between-accounts route.
      CODEX_ROUTE=$pick_route
      if [[ $pick_route == luna || $pick_route == sol ]]; then
        CODEX_HOME_OVERRIDE=$pick_home
        export CODEX_HOME_OVERRIDE
      fi
      if (( pick_model_override == 1 )); then
        # review-sol's routes.defaults.toml entry states the pair (gpt-6.2-sol,
        # medium), the same pair the sol route's config default carries
        # (CODEX_MODEL_SOL / CODEX_REVIEW_EFFORT). The picked pair is used for
        # THIS launch only; an explanation line names it only when it actually
        # differs from that configured default.
        CODEX_MODEL=$pick_model
        CODEX_EFFORT=$pick_effort
        export CODEX_MODEL CODEX_EFFORT
        if [[ $pick_model != "$CODEX_MODEL_SOL" || $pick_effort != "$CODEX_REVIEW_EFFORT" ]]; then
          printf 'codex-job: picked route %s launches model %s effort %s for this launch (the configured route default stays %s/%s)\n' \
            "$pick_route_id" "$pick_model" "$pick_effort" "$CODEX_MODEL_SOL" "$CODEX_REVIEW_EFFORT" >&2
        fi
      fi
      pick_receipt=$(controller_pick_receipt "$pick_json")
      [[ -z $pick_receipt ]] || printf '%s\n' "$pick_receipt" >&2
    else
      printf 'codex-job: picker chose %s, but %s; keeping the configured static default %s\n' \
        "${pick_account:-<none>}" "${pick_skip:-the route is not expressible}" "$CODEX_ROUTE" >&2
    fi
  fi
fi

route=${CODEX_ROUTE:?CODEX_ROUTE is not set: it comes from scripts/controller/.env.controller (luna, sol, deepseek-volker, deepseek-github2)}
route_record=$route
od_account=''
od_start_kind=''
od_recorded_account=''
case $route in
  luna)
    route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_LUNA:-"$HOME/.codex-github2"}}
    default_model=${CODEX_MODEL_LUNA:?CODEX_MODEL_LUNA is not set: it comes from scripts/controller/.env.controller (the luna route model id)}
    default_effort=xhigh
    auto_default=0
    ;;
  sol)
    route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_REVIEW:-"$HOME/.codex-github2"}}
    default_model=${CODEX_MODEL_SOL:?CODEX_MODEL_SOL is not set: it comes from scripts/controller/.env.controller (the sol route model id)}
    default_effort=${CODEX_REVIEW_EFFORT:?CODEX_REVIEW_EFFORT is not set: it comes from scripts/controller/.env.controller (the sol route effort)}
    auto_default=0
    ;;
  deepseek)
    od_start_kind=auto
    if [[ $mode == resume ]]; then
      if od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" find-thread-account "$session_id" "$out"); then
        od_recorded_account=$od_account
        od_start_kind=resume
      else
        lookup_rc=$?
        if (( lookup_rc != 1 )); then exit "$lookup_rc"; fi
        printf 'no recorded Open Design account for thread %s; picking a fresh account\n' "$session_id" >&2
        od_start_kind=auto-resume
      fi
    fi
    default_model=${CODEX_OPENDESIGN_MODEL:?CODEX_OPENDESIGN_MODEL is not set: it comes from scripts/controller/.env.controller (the Open Design route model id)}
    default_effort=high
    auto_default=2
    ;;
  deepseek-volker|deepseek-github2)
    od_account=${route#deepseek-}
    route_record=$route
    od_start_kind=pinned
    default_model=${CODEX_OPENDESIGN_MODEL:?CODEX_OPENDESIGN_MODEL is not set: it comes from scripts/controller/.env.controller (the Open Design route model id)}
    default_effort=high
    auto_default=2
    ;;
  *) echo "unknown CODEX_ROUTE=$route" >&2; exit 2 ;;
esac
auto_limit=${CODEX_AUTO_CONTINUE:-$auto_default}
if [[ ! $auto_limit =~ ^[0-9]+$ ]] || ! python3 - "$auto_limit" <<'PY'
import sys
try:
    value = int(sys.argv[1])
except ValueError:
    raise SystemExit(1)
raise SystemExit(0 if value <= 2147483647 else 1)
PY
then
  echo 'CODEX_AUTO_CONTINUE must be a non-negative integer within the shell counter range' >&2
  exit 2
fi

codex_limit_note() {
  # shellcheck disable=SC2034 # route_name is expanded by the detached evaluator below.
  local route_name=$1 ignore_run=$2 limits_output limit_stderr_fd note_pid note_command
  local ownership_fd=${CONTROLLER_RUN_LOCK_FD:-}
  local limit_formatter='' limit_job=''
  command -v setsid >/dev/null 2>&1 || return 0
  limits_output=$(mktemp "${TMPDIR:-/tmp}/codex-limit-note.XXXXXX") || return 0

  # shellcheck disable=SC2034 # formatter is passed to the detached evaluator below.
  IFS= read -r -d '' limit_formatter <<'PY' || :
import json
import math
import os
import sys

route = sys.argv[1]
try:
    with open(sys.argv[2], encoding="utf-8", errors="replace") as source:
        document = json.load(source)
    row = next(item for item in document["routes"] if item["route"] == route)
    weekly = row["weekly"]
    used = weekly["used_percent"]
    renewed = weekly["renewed"] is True
    if (
        isinstance(used, (int, float))
        and not isinstance(used, bool)
        and math.isfinite(used)
        and (used >= 90 or renewed)
    ):
        if renewed:
            reset = weekly.get("window") or "window renewed: usage since then unknown"
        else:
            reset = weekly.get("resets_at")
            reset = f"reset {reset}" if reset else "reset unknown"
        os.write(
            int(sys.argv[3]),
            f"route {route}: weekly {used:.1f}% used ({reset})\n".encode(),
        )
except Exception:
    # The reader is advisory. Malformed input or formatting failures are silent.
    pass
PY

  # shellcheck disable=SC2034 # job body is expanded by the detached evaluator below.
  IFS= read -r -d '' limit_job <<'SH' || :
route_name=$1
limits_output=$2
limits_script=$3
runs_dir=$4
formatter=$5
limit_stderr_fd=$6
ignore_run=$7
close_stderr() {
  if [[ $limit_stderr_fd =~ ^[0-9]+$ ]]; then
    eval "exec $limit_stderr_fd>&-"
  fi
  limit_stderr_fd=''
}
cleanup() {
  close_stderr
  rm -f -- "$limits_output"
}
trap cleanup EXIT HUP INT TERM

(
  close_stderr
  CTL_LIMITS_IGNORE_RUN="$ignore_run" \
    timeout -k 1 5 "$limits_script" --json --route "$route_name" --runs-dir "$runs_dir"
) > "$limits_output" 2>/dev/null </dev/null
reader_status=$?
if (( reader_status == 0 )); then
  python3 -c "$formatter" "$route_name" "$limits_output" "$limit_stderr_fd" \
    >/dev/null 2>/dev/null
fi
close_stderr
SH

  exec {limit_stderr_fd}>&2 || { rm -f -- "$limits_output"; return 0; }
  # The job is a separate session and inherits only the duplicated original
  # stderr (and no run lock). Its own I/O and the reader's output own no caller
  # pipe; only that spare stderr descriptor can carry the optional line.
  # shellcheck disable=SC2016 # intentionally expanded by the eval immediately below.
  note_command='setsid bash -c "$limit_job" codex-limit-note "$route_name" "$limits_output" "$limits_script" "$out" "$limit_formatter" "$limit_stderr_fd" "$ignore_run" 0</dev/null >/dev/null 2>/dev/null'
  if [[ $ownership_fd =~ ^[0-9]+$ ]]; then
    note_command+=" $ownership_fd>&-"
  fi
  # shellcheck disable=SC2294 # all expanded values are internal, quoted arguments; the numeric FD is validated above.
  eval "$note_command &"
  note_pid=$!
  disown "$note_pid" 2>/dev/null || :
  exec {limit_stderr_fd}>&-
}

# shellcheck disable=SC2034 # expanded by the detached evaluator in codex_limit_note.
limits_script=${CTL_LIMITS_SCRIPT:-$SCRIPT_DIR/ctl-limits.sh}
if [[ $route == luna || $route == sol ]]; then
  ignore_run=''
  [[ $mode != new ]] || ignore_run=$name
  codex_limit_note "$route" "$ignore_run"
fi

export CODEX_SQLITE_HOME=${CODEX_SQLITE_HOME:-"$HOME/.codex/sqlite-shared"}
model=${CODEX_MODEL:-$default_model}
effort=${CODEX_EFFORT:-$default_effort}
# The approved project-document bound. It is a `-c` override, and codex 0.174.0
# silently IGNORES a `-c` key it does not know (`-c totally_bogus_key=1` loads and
# runs), so a stale key would leave the bound unapplied with nothing to show for it.
project_doc_key=project_doc_max_bytes
project_doc_bytes=131072
project_doc_args=(-c "$project_doc_key=$project_doc_bytes")
case $effort in
  minimal|low|medium|high|xhigh|max) ;;
  *)
    echo 'CODEX_EFFORT must be one of minimal, low, medium, high, xhigh, max' >&2
    exit 2
    ;;
esac

if [[ -n $od_start_kind ]]; then
  volker_home=${CODEX_HOME_DEEPSEEK_VOLKER:-"$HOME/.codex-opendesign-volker"}
  github2_home=${CODEX_HOME_DEEPSEEK_GITHUB2:-"$HOME/.codex-opendesign-github2"}
  volker_catalog=$volker_home/catalog/opendesign-models.json
  github2_catalog=$github2_home/catalog/opendesign-models.json
  case $od_start_kind in
    auto)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start auto "$volker_catalog" "$github2_catalog") || exit $?
      ;;
    auto-resume)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start auto "$volker_catalog" "$github2_catalog" "$session_id") || exit $?
      ;;
    resume)
      od_account=$(CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
        start-resume "$od_recorded_account" "$session_id" "$volker_catalog" "$github2_catalog") || exit $?
      ;;
    pinned)
      catalog=$volker_catalog
      [[ $od_account != github2 ]] || catalog=$github2_catalog
      if [[ $mode == resume ]]; then
        CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
          start "$od_account" "$catalog" "$session_id" >/dev/null || exit $?
      else
        CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
          start "$od_account" "$catalog" >/dev/null || exit $?
      fi
      ;;
  esac
  route_record=deepseek-$od_account
  case $od_account in
    volker) route_home=$volker_home ;;
    github2) route_home=$github2_home ;;
    *) echo 'Open Design account selector returned an invalid account' >&2; exit 2 ;;
  esac
else
  if [[ $route == luna || $route == sol ]]; then
    export CODEX_HOME=$route_home
  fi
fi
if [[ -n $od_start_kind ]]; then
  export CODEX_HOME=$route_home
fi

# FAIL LOUD, AT THE POINT OF RESOLUTION -- never a late, opaque refusal from codex itself.
#
# The `.codex` -> `.codex-volker`/`.codex-github2` naming migration moved every subscription's
# `auth.json` OUT of `~/.codex`/`~/.codex2` into per-account homes. Nothing checked that the home a
# route resolved to still CARRIED auth, so a codex launch into an authless home failed far downstream
# as `not supported when using Codex with a ChatGPT account` -- an AUTH-TYPE refusal that reads like an
# entitlement verdict, and the operator saw "model unavailable" for a home holding no credentials at
# all. A home that cannot authenticate is a LAUNCHER error, and it is cheapest to say so here.
#
# Only the SUBSCRIPTION routes (luna, sol) are checked: an Open Design route authenticates from an
# API key in the environment, not from a file in the home, so requiring auth.json there would refuse a
# correct launch.
if [[ -z $od_start_kind ]]; then
  case $route in
    luna|sol)
      if [[ ! -d $route_home ]]; then
        echo "codex route '$route' resolves to $route_home, which is not a directory: set CODEX_HOME_LUNA/CODEX_HOME_REVIEW to an account home that exists (a subscription home is ~/.codex-github2 or ~/.codex-volker)" >&2
        exit 2
      fi
      if [[ ! -s $route_home/auth.json ]]; then
        # Name the VARIABLE and the HOME, and suggest the account homes -- the two things a caller
        # needs to fix it. `.codex` is now the log/data holder and carries no auth by design.
        echo "codex route '$route' resolves to $route_home, which carries NO auth.json: that home cannot authenticate. Set CODEX_HOME_LUNA/CODEX_HOME_REVIEW to an account home (~/.codex-github2 for the github2 subscription, ~/.codex-volker for volker). NOTE ~/.codex is the log/data holder and has no auth by design" >&2
        exit 2
      fi
      ;;
  esac
fi

# Prove the installed CLI KNOWS the key before the launch: one probe with a value the
# key cannot accept. A CLI that knows it refuses that value and names the key (the
# type is usize: `in \`project_doc_max_bytes\``); a CLI that does not know the key
# ignores both the key and the value. Probe output that names no such key is a
# refusal, because launching without the bound is the silent wrong answer.
codex_project_doc_guard() {
  local probe
  probe=$(codex exec -c "$project_doc_key=__controller-probe-not-a-number__" \
    --skip-git-repo-check -s read-only - </dev/null 2>&1) || true
  case $probe in
    *"$project_doc_key"*) return 0 ;;
  esac
  echo "codex-impl: the installed codex CLI does not accept $project_doc_key=$project_doc_bytes; refusing to launch without the project-document bound" >&2
  printf '  probe output: %s\n' "${probe//$'\n'/ | }" >&2
  echo '  a bound the CLI ignores is worse than none: fix the CLI version or the key, then relaunch' >&2
  exit 2
}
codex_project_doc_guard
# Held, preflighted AND past every refusal (a bad route, a bad continuation
# count, blocked accounts): only now may this invocation write its owner record.
# A launch that refuses earlier leaves the previous owner's identity readable,
# so job-check never reports DIED for a name that never started.
if (( retire_existing == 1 )); then
  # Forced reuse of a name that has evidence: the previous identity moves aside
  # and the caller is told what was retired, so a reused name never silently
  # discards the evidence of the run it replaced.
  if retired=$(controller_run_retire_records "$name"); then
    printf 'codex-impl: CONTROLLER_RUN_FORCE=1 retired %s records into %s\n' "$name" "$retired" >&2
    printf '  retired: %s\n' "${existing[@]}" >&2
  else
    echo "controller: could not retire the records of $name; refusing to overwrite them" >&2
    exit 2
  fi
fi
controller_run_record_owner

printf '%s\n' "$worktree" > "$out/$name.wt"
printf '%s\n' "$route_record" > "$out/$name.route"
# The canonical role, in one file for every harness (AGC-10). claude already
# carries `role=` in its `.route`; pi writes `<name>.role`; this is the same
# field so a reader does not have to know which harness wrote the run in order
# to learn what role it ran under.
printf '%s\n' "$run_mode" > "$out/$name.role"

# The composed prompt (CTL-102): the caller's brief, then the mode's rule
# paragraph, then — implementer mode only — the rendered yield block LAST, so
# the agent ends its reading at the instructions for stopping. A caller that
# already rendered this run's block by hand (the E-021 chain does that) is not
# given a second copy: the duplicate guard reads the rendered first line, the
# same test pi-impl.sh applies.
prompt_text=''
IFS= read -r -d '' prompt_text < "$prompt" || :
rules_text=''
controller_rules_text "$rule_file" rules_text
printf -v prompt_text '%s\n%s' "$prompt_text" "$rules_text"
if [[ $run_mode == implementer ]]; then
  if [[ $prompt_text == *"Your run name is $name, your priming-brief path is $out/$name.prime.md"* ]]; then
    printf 'codex-impl: the caller prompt already carries this run %s E-021 yield block; not appending a second copy\n' \
      "$name" >&2
  else
    yield_block_text=''
    controller_yield_block_text "$yield_block_file" "$name" "$out/$name.prime.md" \
      "$e021_soft" "$e021_hard" yield_block_text
    printf -v prompt_text '%s\n%s' "$prompt_text" "$yield_block_text"
    printf 'codex-impl: implementer prompt carries the E-021 yield block for %s (soft %s, hard %s)\n' \
      "$name" "$e021_soft" "$e021_hard" >&2
  fi
fi
# The continuation prompt carries the same rule paragraph (it is a launch too).
continue_prompt_text='You stopped after thinking without acting: continue the task from where you are now, call tools for real'
printf -v continue_prompt_text '%s\n%s' "$continue_prompt_text" "$rules_text"

if [[ $mode == resume ]]; then
  # A resume of a name that already completed must not leave the PREVIOUS
  # run's `.done` or `.last.txt` readable while this child works: both are this
  # invocation's evidence, so they start absent. The stream needs no such
  # removal because the launch below truncates it.
  rm -f -- "$out/$name.done" "$out/$name.last.txt"
  codex_launched=1
  # The name lock belongs to THIS wrapper. The child must not inherit its open
  # descriptor: a Codex agent can outlive a killed wrapper by hours, and that
  # inherited flock is what made a SIGKILLed wrapper strand its run name
  # ('owned by pid <dead>' forever, and later resumes refused with exit 2).
  if (cd -- "$worktree" && controller_close_ownership_fds && \
    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\"$effort\"" \
    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$session_id" - <<< "$prompt_text" > "$out/$name.jsonl" 2> "$out/$name.err"); then
    rc=0
  else
    rc=$?
  fi
  codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"
else
  codex_launched=1
  # A new run is refused above when any name-owned record exists (a resume
  # deliberately keeps a recording name alive), so no stream removal is needed.
  # Same rule as the resume above: the agent closes the ownership descriptor.
  if (controller_close_ownership_fds && \
    nice codex exec -C "$worktree" -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\"$effort\"" \
    -s danger-full-access "${codex_exec_flags[@]}" --skip-git-repo-check --json - \
    <<< "$prompt_text" > "$out/$name.jsonl" 2> "$out/$name.err"); then
    rc=0
  else
    rc=$?
  fi
  codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"
fi

reasoning_end() {
  python3 - "$1" <<'PY'
import json
import sys

state = None
last_item = None
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    event_type = event.get("type")
    if event_type == "turn.started":
        state = "started"
        last_item = None
    elif event_type in ("item.started", "item.completed"):
        state = "in_progress"
        last_item = (event.get("item") or {}).get("type")
    elif event_type == "turn.completed":
        state = "completed"
    elif event_type == "turn.failed":
        state = "failed"
sys.exit(0 if state == "completed" and last_item == "reasoning" else 1)
PY
}

thread_id=$session_id
if [[ -z $thread_id ]]; then
  thread_id=$(python3 - "$out/$name.jsonl" <<'PY'
import json
import sys
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if event.get("type") == "thread.started" and event.get("thread_id"):
        print(event["thread_id"])
        break
PY
)
fi
if [[ -n $thread_id ]]; then printf '%s\n' "$thread_id" > "$out/$name.thread"; fi
if [[ -n $od_account && -n $thread_id ]]; then
  if CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" \
    record-thread "$thread_id" "$od_account"; then
    :
  else
    thread_state_rc=$?
    printf 'Open Design thread-account bookkeeping failed for run %s (exit %s); preserving Codex exit %s\n' \
      "$name" "$thread_state_rc" "$rc" >&2
  fi
fi

auto_log=$out/$name.autoresume.log
printf 'ROUTE=%s LIMIT=%s\n' "$route_record" "$auto_limit" > "$auto_log"
while (( auto_count < auto_limit )) && reasoning_end "$out/$name.jsonl"; do
  if [[ -z $thread_id ]]; then
    echo 'AUTORESUME stopped: no thread id in the Codex stream' >> "$auto_log"
    break
  fi
  auto_count=$((auto_count + 1))
  attempt_stream=$(mktemp "$out/.${name}.autoresume.XXXXXX") || { echo 'could not create auto-resume stream' >&2; rc=1; break; }
  if (cd -- "$worktree" && controller_close_ownership_fds && \
    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\"$effort\"" \
    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$thread_id" - <<< "$continue_prompt_text" > "$attempt_stream" 2>> "$out/$name.err"); then
    attempt_rc=0
  else
    attempt_rc=$?
  fi
  cat -- "$attempt_stream" >> "$out/$name.jsonl"
  # The whole invocation stream is the source of truth. A failed or empty later
  # attempt must not erase a completed agent message that this invocation's
  # primary child (or an earlier continuation) already produced.
  codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"
  rm -f -- "$attempt_stream"
  printf 'AUTORESUME attempt=%s EXIT=%s THREAD=%s\n' "$auto_count" "$attempt_rc" "$thread_id" >> "$auto_log"
  rc=$attempt_rc
done
if [[ -n $od_account ]]; then
  if CONTROLLER_RUNS_DIR="$out" python3 "$SCRIPT_DIR/opendesign-accounts.py" block-run "$od_account" \
    "$out/$name.err" "$out/$name.jsonl"; then
    :
  else
    bookkeeping_rc=$?
    printf 'block-run bookkeeping failed for run %s (exit %s); preserving Codex exit %s\n' \
      "$name" "$bookkeeping_rc" "$rc" >&2
  fi
fi
printf 'EXIT=%s OUTCOME=%s AUTORESUME=%s EFFORT=%s\n' \
  "$rc" "$(codex_outcome "$rc")" "$auto_count" "$effort" > "$out/$name.done"
exit "$rc"
