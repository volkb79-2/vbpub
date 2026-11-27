#!/usr/bin/env bash
# Launch one Codex implementation or review job and persist its run stream locally.
# Usage: codex-impl.sh <worktree> <prompt-file> <run-name> [resume <session-id>]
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
# Every exit path writes <run>.done as `EXIT=<n> OUTCOME=<class>
# AUTORESUME=<k> EFFORT=<value>` (the historical first-line shape, additive).
# The class is `CODE-EXIT`: the Codex stream carries no pi stop reason, so the
# one fact this wrapper can state is the child's own exit status. A resume that
# is killed before it reaches the marker leaves no `.done`, and `job-check.sh`
# reports that from the owner record as `DIED`, never as `RUNNING`.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_init

usage() { echo "usage: $0 <worktree> <prompt-file> <run-name> [resume <session-id>]" >&2; exit 2; }
[[ $# -ge 3 && $# -le 5 ]] || usage
worktree=$(realpath -e -- "$1") || usage
prompt=$(realpath -e -- "$2") || usage
name=$3
[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || { echo "invalid run name: $name" >&2; exit 2; }
mode=${4:-new}
session_id=${5:-}
if [[ $mode == resume ]]; then [[ -n $session_id ]] || usage
elif [[ $mode != new || $# -gt 4 ]]; then usage
fi
out=$CONTROLLER_RUNS_DIR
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
      printf 'EXIT=%s OUTCOME=CODE-EXIT AUTORESUME=%s EFFORT=%s\n' \
        "$status" "$auto_count" "$effort" > "$out/$name.done"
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
  if (( ${#existing[@]} > 0 )); then
    if [[ ${CONTROLLER_RUN_FORCE:-0} != 1 ]]; then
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

route=${CODEX_ROUTE:-luna}
route_record=$route
od_account=''
od_start_kind=''
od_recorded_account=''
case $route in
  luna)
    route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_LUNA:-"$HOME/.codex2"}}
    default_model=gpt-6-luna
    default_effort=xhigh
    auto_default=0
    ;;
  sol)
    route_home=${CODEX_HOME_OVERRIDE:-${CODEX_HOME_REVIEW:-"$HOME/.codex"}}
    default_model=gpt-6-sol
    default_effort=xhigh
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
    default_model=deepseek-v4.1-flash-eco
    default_effort=max
    auto_default=2
    ;;
  deepseek-volker|deepseek-github2)
    od_account=${route#deepseek-}
    route_record=$route
    od_start_kind=pinned
    default_model=deepseek-v4.1-flash-eco
    default_effort=max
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
export CODEX_SQLITE_HOME=${CODEX_SQLITE_HOME:-"$HOME/.codex/sqlite-shared"}
model=${CODEX_MODEL:-$default_model}
effort=${CODEX_EFFORT:-$default_effort}
project_doc_args=(-c project_doc_max_bytes=131072)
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
    --skip-git-repo-check --json "$session_id" - < "$prompt" > "$out/$name.jsonl" 2> "$out/$name.err"); then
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
    -s danger-full-access --skip-git-repo-check --json - \
    < "$prompt" > "$out/$name.jsonl" 2> "$out/$name.err"); then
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

continue_prompt='You stopped after thinking without acting: continue the task from where you are now, call tools for real'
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
    --skip-git-repo-check --json "$thread_id" - <<< "$continue_prompt" > "$attempt_stream" 2>> "$out/$name.err"); then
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
printf 'EXIT=%s OUTCOME=CODE-EXIT AUTORESUME=%s EFFORT=%s\n' \
  "$rc" "$auto_count" "$effort" > "$out/$name.done"
exit "$rc"
