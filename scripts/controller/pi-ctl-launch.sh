#!/usr/bin/env bash
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: pi-ctl-launch.sh [--print-command] [--fresh|--resume]
                        [--pane %N|NAME|--new-window] [--ignore-tmux]
                        [--prose-from OLD-SESSION-ID]
                        [--provider P --model M --thinking T] <topic>
                        (--topic NAME is accepted as an alias of the positional topic)

Start a NEW pi controller conversation for a TOPIC (`--fresh`, the default) or
continue the recorded one (`--resume`). PI_CTL_PROVIDER accepts opendesign_volker
(default) or opendesign_github2. With --fresh a topic without persistence is
auto-created (STATE + generic PRIME + session directory) through the local
ctl-start.py; the session is REGISTERED in sessions/index.tsv only AFTER the
launch is confirmed (readiness signalled and the pane still alive). A refused
or never-ready launch leaves the topic files and the active registration
untouched. --print-command prints the launch command and creates NOTHING.

Pane targeting (controller pane contract): the default target is the CURRENT
tmux pane ($TMUX_PANE); --pane %N|NAME targets an existing pane that must be DEAD
or running one of the configured shells (CTL_PANE_SHELL_COMMANDS); --new-window
creates a new detached window in the caller's tmux session; outside tmux all three
refuse (exit 2) unless --ignore-tmux prints a WARN and runs pi directly in this
shell. --prose-from pastes the old session's bounded prose into pi's composer
UNSENT (no Enter) after readiness AND only after the pi composer probe shows an idle, empty
composer; it is refused with --ignore-tmux. Ordered receipts on stderr (review #2 finding 4):
`receipt: process-started`, `session-ready` (extension session_start token; does NOT prove an empty
composer), `registration-committed`, then `seed-pasted-unsent` or `seed-not-pasted reason=<why>
artifact=<path>` (exit 2; commit stands). Commit precedes paste. On the current-pane path the
launcher returns at once; its stderr line names `receipt-file=<path>`, written atomically by the
detached waiter (pi-ctl-wait.sh) with the remaining receipts and `final status=ok|failed`.

--provider/--model/--thinking
           name the ROUTE this launch runs, overriding PI_CTL_PROVIDER /
           PI_CTL_MODEL / PI_CTL_THINKING (AGC-20). This is how a session restarts
           ITSELF onto another account, model or effort in the pane it already
           occupies: the env files describe the DEFAULT, and a self-restart names
           a different tuple deliberately. A caller-named value always beats the
           configured one -- the kit's established precedence (a host value is a
           default, never an override).

--agent-dir PATH
           the pi AGENT DIRECTORY this launch selects (AGC-32). A SUBSCRIPTION
           account is not chosen by an API key at all: pi reads its credentials
           from $PI_CODING_AGENT_DIR (default $HOME/.pi/agent), so two accounts
           with the same provider and model are distinguishable ONLY by this
           path. Without it a subscription route cannot be launched into a pane
           and route-resolve.sh refuses that shape rather than relaunching onto
           a different account. The path must be ABSOLUTE or start with ~/ (the
           pi-impl.sh rule, for the same reason: it becomes a launch path).
           An API-key route does NOT need it, and passing one there is refused
           -- the token already selects the account, and a second selector
           would be a second opinion about which credential pi uses.
EOF
}

print_command=0
fresh=0
resume_mode=0
target_pane=
want_new_window=0
ignore_tmux=0
prose_from=
topic_flag=
role=
# AGC-20: the route a SELF-RESTART names. Empty means "use the configured value",
# which is the ordinary launch; a value here is a caller-named override, so it must
# win over the env file exactly as every other caller-named value does in this kit.
route_provider=''
route_model=''
route_thinking=''
# CTL-238: explicit picker overrides. A caller-named --route/--hint feeds the picker; an
# explicit --provider/--model/--thinking wins over the picker and is explained.
pick_hint=''
pick_route=''
# AGC-32: the SUBSCRIPTION account's selector. Absent means "this launch uses the provider's
# API-key dialect", which is every launch that existed before this flag.
route_agent_dir=''
while (($#)); do
  case $1 in
    --print-command) print_command=1 ;;
    --fresh) fresh=1; resume_mode=0 ;;
    --resume) resume_mode=1; fresh=0 ;;
    --pane)
      (($# >= 2)) || { echo 'ERROR: --pane needs a target (%N or name)' >&2; exit 2; }
      target_pane=$2
      shift
      ;;
    --pane=*)
      target_pane=${1#--pane=}
      ;;
    --new-window) want_new_window=1 ;;
    --ignore-tmux) ignore_tmux=1 ;;
    --prose-from)
      (($# >= 2)) || { echo 'ERROR: --prose-from needs an old session id' >&2; exit 2; }
      prose_from=$2
      shift
      ;;
    --prose-from=*) prose_from=${1#--prose-from=} ;;
    --topic)
      (($# >= 2)) || { echo 'ERROR: --topic needs a topic name' >&2; exit 2; }
      topic_flag=$2
      shift
      ;;
    --agent-dir)
      (($# >= 2)) || { echo 'ERROR: --agent-dir needs a path' >&2; exit 2; }
      # An EMPTY value is not "no selector": it would read as absent and launch the API-key
      # dialect this subscription route exists to avoid, with NO error anywhere.
      [[ -n $2 ]] || { echo 'ERROR: --agent-dir needs a non-empty path' >&2; exit 2; }
      route_agent_dir=$2
      shift
      ;;
    --provider|--model|--thinking)
      flag=$1
      (($# >= 2)) || { echo "ERROR: $flag needs a value" >&2; exit 2; }
      case $flag in
        --provider) route_provider=$2 ;;
        --model) route_model=$2 ;;
        --thinking) route_thinking=$2 ;;
      esac
      shift
      ;;
    --provider=*|--model=*|--thinking=*)
      case $1 in
        --provider=*) route_provider=${1#--provider=} ;;
        --model=*) route_model=${1#--model=} ;;
        --thinking=*) route_thinking=${1#--thinking=} ;;
      esac
      ;;
    --agent-dir=*)
      # The `=` form gets the same empty-value refusal as the space form.
      [[ -n ${1#--agent-dir=} ]] || { echo 'ERROR: --agent-dir needs a non-empty path' >&2; exit 2; }
      route_agent_dir=${1#--agent-dir=}
      ;;
    --hint)
      (($# >= 2)) || { echo 'ERROR: --hint needs a route' >&2; exit 2; }
      pick_hint=$2
      shift
      ;;
    --hint=*) pick_hint=${1#--hint=} ;;
    --route)
      (($# >= 2)) || { echo 'ERROR: --route needs a route' >&2; exit 2; }
      pick_route=$2
      shift
      ;;
    --route=*) pick_route=${1#--route=} ;;
    --help|-h) usage; exit 0 ;;
    --*) usage; exit 2 ;;
    *)
      if [[ -n $role ]]; then usage; exit 2; fi
      role=$1
      ;;
  esac
  shift
done
if [[ -n $topic_flag ]]; then
  [[ -z $role || $role == "$topic_flag" ]] || { printf 'ERROR: topic given twice (%s and %s)\n' "$role" "$topic_flag" >&2; exit 2; }
  role=$topic_flag
fi
if [[ -n $target_pane && $want_new_window -eq 1 ]]; then
  echo 'ERROR: --pane and --new-window are mutually exclusive' >&2; exit 2
fi
if (( ignore_tmux )) && [[ -n $prose_from ]]; then
  echo 'REFUSED: --prose-from cannot be combined with --ignore-tmux: prose seeding needs the tmux pane composer (it is never silently dropped or re-routed into a system prompt)' >&2
  exit 2
fi
# AGC-32: the agent directory becomes a LAUNCH path, so it is validated the way pi-impl.sh
# validates its own (absolute, or `~/` for the run user's home): a relative path would resolve
# against whatever cwd the pane happened to inherit, and the wrong directory is a different
# ACCOUNT, not a broken path.
# `~/` below is a PATTERN, not an expansion: it is accepted as a SPELLING (pi resolves it under
# the run user's home), exactly as pi-impl.sh's own check does.
# shellcheck disable=SC2088
if [[ -n $route_agent_dir ]]; then
  case $route_agent_dir in
    /*) ;;
    '~/'*) ;;
    *) printf 'ERROR: --agent-dir must be an absolute path or start with ~/ (got %q)\n' "$route_agent_dir" >&2
       exit 2 ;;
  esac
fi
[[ -n $role ]] || {
  # CTL-237 parity: --prose-from needs a topic to prepare the session and render the prose block.
  # Without a <topic>/--topic, refuse loudly naming what is missing (never silently drop prose).
  if [[ -n $prose_from ]]; then
    printf 'ERROR: --prose-from requires a topic: pass <topic> (positional) or --topic <topic>; correct invocation: ctl -H pi start --topic <topic> --prose-from %s\n' "$prose_from" >&2
  fi
  usage; exit 2
}
[[ $role =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || {
  printf 'ERROR: invalid controller role name: %s\n' "$role" >&2
  exit 2
}

command -v flock >/dev/null 2>&1 || {
  echo 'ERROR: flock is required to hold the controller session lock' >&2
  exit 2
}

reject_symlink_components() {
  local candidate=$1 current=/ rest component
  [[ $candidate == /* ]] || return 1
  rest=${candidate#/}
  while [[ -n $rest ]]; do
    if [[ $rest == */* ]]; then
      component=${rest%%/*}
      rest=${rest#*/}
    else
      component=$rest
      rest=
    fi
    [[ -z $component || $component == . ]] && continue
    if [[ $component == .. ]]; then
      current=${current%/*}
      [[ -n $current ]] || current=/
      continue
    fi
    if [[ $current == / ]]; then current=/$component; else current=$current/$component; fi
    [[ ! -L $current ]] || return 1
  done
  return 0
}

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# A PATH SEAM, in the same class as KEEPALIVE_PROC: it decides WHERE this launcher looks, never
# WHAT it launches, and its absence has the derived answer. It exists because the root is derived
# from $BASH_SOURCE, so a mutant staged outside the repo could never run at all -- it died at
# `git -C ... rev-parse` ("not a git repository", measured 2026-12-15) instead of on the change it
# carries, and a kill that proves nothing is worse than no mutant.
REPO_ROOT=${PI_CTL_REPO_ROOT:-$(cd -- "$SCRIPT_DIR/../.." && pwd -P)}
# ONE state root for BOTH the topic/PRIME resolution and ctl-start.py (worktree default):
# `${PI_CTL_STATE_ROOT:-$REPO_ROOT/.controller-state}`. Never resolved from MAIN_ROOT: a
# worktree launch and a main-checkout launch must agree on the root they were given.
ctl_state_root=${PI_CTL_STATE_ROOT:-$REPO_ROOT/.controller-state}
COMMON_GIT_DIR=$(git -C "$REPO_ROOT" rev-parse --path-format=absolute --git-common-dir)
MAIN_ROOT=$(dirname -- "$COMMON_GIT_DIR")
: "${HOME:?HOME is required}"

# Every default comes from the centralised config (`.env.controller`, then the
# host's `.env.controller.local`), never from an inline literal here: the same
# values are read by pi-impl.sh and the pane, and an inline copy is how
# `thinking` came to default to `max` in one launcher and `high` in the other.
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
controller_load_config || exit 2

provider=${PI_CTL_PROVIDER:?PI_CTL_PROVIDER is not configured (see .env.controller)}
model=${PI_CTL_MODEL:?PI_CTL_MODEL is not configured (see .env.controller)}
thinking=${PI_CTL_THINKING:?PI_CTL_THINKING is not configured (see .env.controller)}

# AGC-20: a caller-NAMED route wins over the configured default, and it wins HERE --
# after the config is loaded, so the default is still required to EXIST (an unset
# PI_CTL_PROVIDER is a broken configuration, not something a flag papers over). The
# kit's precedence rule is one-directional: a caller's value beats a file's value,
# and a file's value is a default rather than an override.
# CTL-238: the limit-aware picker. On a FRESH controller start with no explicit --provider/
# --model/--thinking, ctl-pick.py (probe-free) names the route from the role's selection policy;
# the configured PI_CTL_* values are the LAST fallback when the picker refuses or is off. A
# resume never re-picks: the session keeps the account/model it was launched on.
pick_enabled=${CTL_PICK:?CTL_PICK is not configured (see .env.controller)}
case $pick_enabled in on|off) ;; *) printf 'ERROR: CTL_PICK=%s; use on or off\n' "$pick_enabled" >&2; exit 2 ;; esac
pick_explicit=0
[[ -z $route_provider ]] || pick_explicit=1
[[ -z $route_model ]] || pick_explicit=1
[[ -z $route_thinking ]] || pick_explicit=1
pick_receipt=''
if [[ $pick_enabled == on && $fresh == 1 && $pick_explicit == 0 ]]; then
  pick_args=(--role controller --json)
  [[ -n $pick_hint ]] && pick_args+=(--hint "$pick_hint")
  [[ -n $pick_route ]] && pick_args+=(--route "$pick_route")
  pick_json=''
  if pick_json=$(python3 "$SCRIPT_DIR/ctl-pick.py" "${pick_args[@]}" 2>/dev/null) && [[ -n $pick_json ]]; then
    pick_account=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("account",""))' "$pick_json" 2>/dev/null) || pick_account=''
    pick_model=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("model",""))' "$pick_json" 2>/dev/null) || pick_model=''
    pick_effort=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("effort",""))' "$pick_json" 2>/dev/null) || pick_effort=''
    case $pick_account in
      opendesign:volker) provider=opendesign_volker ;;
      opendesign:github2) provider=opendesign_github2 ;;
      opendesign:*)
        printf 'pi-ctl-launch: picker chose account %s, which this launcher does not serve (opendesign_volker|opendesign_github2); keeping the configured default %s\n' "$pick_account" "$provider" >&2
        pick_model='' pick_effort='' ;;
      '') : ;; # picker answered without an account: keep the static default
      *) printf 'pi-ctl-launch: picker chose account %s, not a pi Open Design account; keeping the configured default %s\n' "$pick_account" "$provider" >&2
         pick_model='' pick_effort='' ;;
    esac
    if [[ -n $pick_model ]]; then model=$pick_model; fi
    if [[ -n $pick_effort ]]; then
      case $pick_effort in
        off|minimal|low|medium|high|xhigh|max) thinking=$pick_effort ;;
        *) printf 'pi-ctl-launch: picker chose effort %q, which is not a pi thinking level; keeping %s\n' "$pick_effort" "$thinking" >&2 ;;
      esac
    fi
    pick_receipt=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print("receipt: pick role={} route={} account={} model={} effort={} source={} reason={}".format(d.get("role",""),d.get("route",""),d.get("account",""),d.get("model",""),d.get("effort",""),d.get("source",""),d.get("reason") or "none"))' "$pick_json" 2>/dev/null) || pick_receipt=''
  fi
fi
if [[ -n $pick_receipt ]]; then printf '%s\n' "$pick_receipt" >&2; fi
# AGC-20: a caller-NAMED route wins over the configured default (and over the picker), and it
# wins HERE -- after the config is loaded, so the default is still required to EXIST (an unset
# PI_CTL_PROVIDER is a broken configuration, not something a flag papers over). The kit's
# precedence rule is one-directional: a caller's value beats a file's value, and a file's value
# is a default rather than an override.
[[ -z $route_provider ]] || provider=$route_provider
[[ -z $route_model ]] || model=$route_model
[[ -z $route_thinking ]] || thinking=$route_thinking
if [[ -z $pick_receipt && ( -n $route_provider || -n $route_model || -n $route_thinking || -n $pick_hint || -n $pick_route ) ]]; then
  ov=''
  [[ -n $route_provider ]] && ov="${ov:+$ov; }explicit --provider $provider"
  [[ -n $route_model ]] && ov="${ov:+$ov; }explicit --model $model"
  [[ -n $route_thinking ]] && ov="${ov:+$ov; }explicit --thinking $thinking"
  [[ -n $pick_hint ]] && ov="${ov:+$ov; }hint $pick_hint"
  [[ -n $pick_route ]] && ov="${ov:+$ov; }explicit --route $pick_route"
  printf 'receipt: pick role=controller route=%s account=%s model=%s effort=%s source=override reason=%s\n' \
    "${pick_route:--}" "$provider" "$model" "$thinking" "$ov" >&2
fi

# A value that was overridden is ANNOUNCED, never silently discarded: the kit's
# rule for a configured value is "a default for launches that name none", and a
# default that a caller stepped over must still be visible -- otherwise a broken
# entry in the env file stays hidden for exactly as long as somebody keeps naming
# the field on the command line, and surfaces on the next launch that does not.
named=''
[[ -z $route_provider ]] || named="$named provider"
[[ -z $route_model ]] || named="$named model"
[[ -z $route_thinking ]] || named="$named thinking"
if [[ -n $named ]]; then
  printf 'pi-ctl-launch: caller-named route overrides the configured default (%s )\n' "$named" >&2
fi

# Validate the FINAL values, whoever named them: a self-restart is exactly the path
# where an unchecked value would otherwise reach a launch.
case $provider in
  opendesign_volker|opendesign_github2) ;;
  *) printf 'ERROR: provider must be opendesign_volker or opendesign_github2, not %q\n' "$provider" >&2; exit 2 ;;
esac
# The effort set is pi's OWN introspection grammar (AGC-6's `preflight`), not a list
# invented here: an effort pi does not accept must be refused at the launch that
# names it rather than discovered at the first token.
case $thinking in
  off|minimal|low|medium|high|xhigh|max) ;;
  *) printf 'ERROR: thinking must be one of off, minimal, low, medium, high, xhigh, max, not %q\n' "$thinking" >&2; exit 2 ;;
esac
cwd_input=${PI_CTL_CWD:-$REPO_ROOT}
[[ -d $cwd_input ]] || { printf 'ERROR: PI_CTL_CWD is not a directory: %s\n' "$cwd_input" >&2; exit 2; }
cwd=$(cd -- "$cwd_input" && pwd -P)
root=${PI_CTL_ROOT:-$HOME/controller/pi-ctl}
[[ $root == /* ]] || { echo 'ERROR: PI_CTL_ROOT must be an absolute path' >&2; exit 2; }
reject_symlink_components "$root" || {
  printf 'ERROR: PI_CTL_ROOT contains a symlink path component: %s\n' "$root" >&2
  exit 2
}
root=$(realpath -m -- "$root")
[[ $root != / ]] || { echo 'ERROR: PI_CTL_ROOT cannot be /' >&2; exit 2; }
for repo_path in "$REPO_ROOT" "$MAIN_ROOT"; do
  case $root in
    "$repo_path"|"$repo_path"/*)
      echo 'ERROR: PI_CTL_ROOT must be outside the repository' >&2
      exit 2
      ;;
  esac
done
for checked_path in "$root/locks" "$root/locks/$role.lock" "$root/sessions" "$root/sessions/$role.session"; do
  reject_symlink_components "$checked_path" || {
    printf 'ERROR: PI_CTL_ROOT state path contains a symlink component: %s\n' "$checked_path" >&2
    exit 2
  }
done
# HARNESS PARITY (operator 2026-12-24: "we aim for pluggable harnesses so it should not matter
# if i resume a controller with pi or claude regardless of what harness was used on the last
# session"). A CLAUDE controller gets its rules from the SessionStart hook, which names
# `resume-read.sh <role>` as the first command -- so it needs NO rules FILE. This launcher has to
# hand pi ONE file, and it defaulted to the dead main-era `PROGRAM-2026-11-24/PRIME-<role>.md`,
# which is why that directory could never be deleted. The rules a role actually owns are its
# TOPIC-DIR PRIME.md, rendered from the SAME generic template the claude side points at
# (`agctl/src/agctl/templates/controller-prime.md`) -- ONE rule, ONE content source, either
# harness. Resolution, in order:
#   1. $PI_CTL_PRIME                      an explicit caller choice, honoured exactly.
#   2. <state>/<role>/PRIME.md            the topic's OWN prime (CTL-167: a topic's own wins).
#   3. render it with the LOCAL ctl-start.py prepare (the SINGLE topic + PRIME creator; the
#      PATH `ctl prime` call is gone -- it ignored the selected state root and hid failures).
#   4. refuse, naming what to do -- never fall back to a retired PROGRAM file.
# A topic with no prime FILE is not an error on the claude side either, so the refusal here only
# fires when pi is asked to start a topic that has neither an explicit prime nor a rendered one.
# Validate the rules file BEFORE any tmux preflight or topic/session creation: a launch that
# refuses for a missing PRIME must leave no STATE/session dir behind (and never write a live
# checkout's `.controller-state/` just to fail on the next check).
validate_prime() { # $1 prime path
  local prime_path=$1
  [[ -r $prime_path && -f $prime_path && ! -L $prime_path ]] || {
    printf 'ERROR: role rules file is missing or not a regular file: %s\n' "$prime_path" >&2
    case $role in
      vbpub-*) printf "ERROR: '%s' is the tmux session name; the launcher prefixes it, so the ROLE is '%s'\n" "$role" "${role#vbpub-}" >&2 ;;
    esac
    prime_dir=${prime_path%/*}
    roles=()
    for f in "$prime_dir"/PRIME-*.md; do
      [[ -f $f ]] || continue
      name=${f##*/}
      roles+=("${name#PRIME-}")
    done
    if (( ${#roles[@]} )); then
      printf 'ERROR: roles with a default rules file in %s: %s\n' "$prime_dir" "${roles[*]}" >&2
    fi
    printf 'ERROR: to start a new role, name its rules file explicitly: PI_CTL_PRIME=/abs/path/PRIME-<role>.md %s --fresh <role>\n' "${0##*/}" >&2
    exit 2
  }
}
if [[ -n ${PI_CTL_PRIME:-} ]]; then
  prime=$PI_CTL_PRIME
  [[ $prime == /* ]] || { echo 'ERROR: PI_CTL_PRIME must be an absolute path' >&2; exit 2; }
elif [[ -f $ctl_state_root/$role/PRIME.md ]]; then
  prime=$ctl_state_root/$role/PRIME.md
else
  prime=$ctl_state_root/$role/PRIME.md
fi
pi_bin=${PI_CTL_BIN:?PI_CTL_BIN is not set: it comes from scripts/controller/.env.controller (pi in the shipped default)}
session_dir=${PI_CTL_SESSION_DIR:-$HOME/.pi/agent/sessions}
[[ $session_dir == /* ]] || { echo 'ERROR: PI_CTL_SESSION_DIR must be an absolute path' >&2; exit 2; }
ready_timeout=${PI_CTL_STARTUP_TIMEOUT_SECONDS:?PI_CTL_STARTUP_TIMEOUT_SECONDS is not set: it comes from scripts/controller/.env.controller (seconds, 30 in the shipped default)}
[[ $ready_timeout =~ ^[0-9]+$ && $ready_timeout -ge 1 && $ready_timeout -le 120 ]] || {
  echo 'ERROR: PI_CTL_STARTUP_TIMEOUT_SECONDS must be from 1 to 120' >&2
  exit 2
}
pidns_extension=$SCRIPT_DIR/pi-pidns-extension.js
controller_extension=$SCRIPT_DIR/pi-ctl/extension.mjs
pidns_wrapper=$SCRIPT_DIR/pi-pidns-bash
pane_script=$SCRIPT_DIR/pi-ctl-pane.sh
session_name=vbpub-$role
session_file=$root/sessions/$role.session

pointer_id=''
if [[ -e $session_file || -L $session_file ]]; then
  [[ -f $session_file && ! -L $session_file && -r $session_file ]] || {
    printf 'ERROR: invalid active session record: %s\n' "$session_file" >&2
    exit 2
  }
  IFS= read -r pointer_id < "$session_file" || :
  [[ $pointer_id =~ ^[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]$ ]] || {
    printf 'ERROR: invalid active session id for role %s\n' "$role" >&2
    exit 2
  }
  case $pointer_id in
    "vbpub-$role"|"vbpub-$role-"*) ;;
    *) printf 'ERROR: active session id does not belong to role %s\n' "$role" >&2; exit 2 ;;
  esac
fi

# MODE. `--fresh` mints a NEW id. `--resume` resolves the TOPIC through the SHARED INDEX
# (`sessions/index.tsv`, the authoritative ownership table): the private `.session` pointer is a
# LEGACY fallback that may only DIAGNOSE or EXPLICITLY ADOPT an unindexed session -- it never
# overrides a newer index row (review #2 BLOCKING 2: a stale pointer re-registering an older id
# as newest). A conversation recorded for another HARNESS is refused (a fresh start with
# --prose-from seeds its prose); a different ACCOUNT is announced by the helper.
index_id=''
need_commit=0
if (( fresh )); then
  printf -v stamp '%(%Y%m%dT%H%M%SZ)T' -1
  session_id=vbpub-$role-$stamp-$$
else
  have_topic_state=0
  [[ -f $ctl_state_root/$role/STATE.md ]] && have_topic_state=1
  if (( print_command )); then
    # --print-command is strictly READ-ONLY and resolves the SAME choice a real resume would:
    # the index row when the index exists (read as plain TSV; no helper, no write).
    if [[ -f $ctl_state_root/sessions/index.tsv ]]; then
      index_id=$(awk -F '\t' -v t="$role" '$1 == t && $2 != "" { leaf = $2; sub(/.*\//, "", leaf); id = leaf } END { print id }' "$ctl_state_root/sessions/index.tsv")
    fi
    if [[ -n $index_id ]]; then
      session_id=$index_id
    elif [[ -n $pointer_id ]]; then
      session_id=$pointer_id
    else
      session_id=vbpub-$role
    fi
  elif (( have_topic_state )); then
    resolve_err=$(mktemp "${TMPDIR:-/tmp}/pi-ctl-resolve.XXXXXX") || { echo 'ERROR: cannot create a temporary file for the resume resolution' >&2; exit 2; }
    resolve_args=(resolve --topic "$role" --harness pi --state-dir "$ctl_state_root" --repo-root "$REPO_ROOT")
    resolve_out=''
    if ! resolve_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${resolve_args[@]}" 2>"$resolve_err"); then
      [[ -s $resolve_err ]] && cat -- "$resolve_err" >&2
      rm -f -- "$resolve_err"
      printf 'ERROR: resume resolution failed for topic %s; nothing started\n' "$role" >&2
      exit 2
    fi
    [[ -s $resolve_err ]] && cat -- "$resolve_err" >&2
    rm -f -- "$resolve_err"
    recorded_harness='' index_session=''
    while IFS=$'\t' read -r _k _v; do
      case $_k in
        harness) recorded_harness=$_v ;;
        session_id) index_session=$_v ;;
      esac
    done <<<"$resolve_out"
    if [[ -n $recorded_harness && $recorded_harness != pi ]]; then
      printf 'ERROR: topic %s is recorded on harness %s: a pi resume cannot continue that conversation; start a fresh one seeded from its prose: ctl -H pi start --topic %s --prose-from %s\n' \
        "$role" "$recorded_harness" "$role" "$index_session" >&2
      exit 2
    fi
    if [[ -n $index_session ]]; then
      session_id=$index_session
    elif [[ -n $pointer_id ]]; then
      # No index row: the legacy pointer is EXPLICITLY ADOPTED, announced loudly and registered
      # only after the launch is confirmed (need_commit below).
      session_id=$pointer_id
      printf 'WARN: topic %s has no index row; adopting the legacy pi pointer %s as its conversation (announced; registered only after launch confirmation)\n' "$role" "$session_id" >&2
      need_commit=1
    else
      session_id=vbpub-$role
    fi
  elif [[ -n $pointer_id ]]; then
    # No topic STATE: this is a plain worker/legacy launch that resumes its own pointer record.
    session_id=$pointer_id
  else
    session_id=vbpub-$role
  fi
fi

# The role's own launch (the non-pane path, `--print-command` and the direct
# invocation) honours the same `PI_CTL_PIDNS` switch as the pane script, so the
# two paths cannot disagree about whether the model-facing bash runs sandboxed.
note_extension=$SCRIPT_DIR/pi-ctx-note-extension.js
role_extensions=(-e "$controller_extension" -e "$note_extension")
pidns_mode=${PI_CTL_PIDNS:?PI_CTL_PIDNS is not configured (see .env.controller)}
case $pidns_mode in
  off) printf 'pi-ctl-launch: PI_CTL_PIDNS=off, model bash runs WITHOUT the bwrap namespace\n' >&2 ;;
  on) role_extensions=(-e "$pidns_extension" "${role_extensions[@]}") ;;
  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\n' "$pidns_mode" >&2; exit 2 ;;
esac

pi_args=(--no-extensions --no-approve
  "${role_extensions[@]}"
  --provider "$provider" --model "$model" --thinking "$thinking"
  --session-dir "$session_dir" --session-id "$session_id" --name "$session_name")
controller_env=()
# AGC-32: a SUBSCRIPTION route is selected by this variable and by nothing else, so it must
# reach the pane's environment. It is set here from the FLAG (or from an already-exported
# value), never invented: an unset selector means this launch is an API-key route, which is
# every launch that existed before the flag. `pi` reads it at process start (pi-impl.sh:1464
# exports it for the same reason), so it belongs in the pane env, not in this shell.
if [[ -n $route_agent_dir ]]; then controller_env+=("PI_CODING_AGENT_DIR=$route_agent_dir"); fi
for env_name in PI_CTL_POLL_MS PI_CTL_MAX_MESSAGE_BYTES PI_CTL_MAX_SEND_BYTES \
  PI_CTL_SEND_LIMIT PI_CTL_INBOUND_LIMIT PI_CTL_LOOP_WINDOW_SECONDS \
  PI_CTL_COMPACT_AT PI_CTL_COMPACT_BACKOFF_SECONDS PI_CTL_PIDNS; do
  if [[ -v $env_name ]]; then controller_env+=("$env_name=${!env_name}"); fi
done
# Zero-overlap: every launched pi session gets its own storage directory and the
# pane environment names it, so prompts/compact files/briefs never share a path.
# A fresh start without an explicit PI_CTL_PRIME auto-creates the topic
# persistence (STATE, PRIME, session dir + marker) through the LOCAL
# ctl-start.py prepare; a plain --fresh worker keeps the old lightweight
# directory. Registration in sessions/index.tsv is DEFERRED to commit after the
# launch is confirmed (readiness + pane alive). Resume never seeds prose.
ctl_session_dir=$ctl_state_root/sessions/$session_id
prose_path=''
prep_out=''

# --- 1. ALL non-destructive preflight BEFORE any topic/session creation ---------------------
# A refused start (live lock, missing tmux, unreplaceable pane, set-option failure, missing
# explicit PI_CTL_PRIME) must leave STATE/PRIME/session dir/sessions/index.tsv untouched.
# --print-command is strictly read-only and runs none of this (it creates NOTHING).
shell_commands=${CTL_PANE_SHELL_COMMANDS:?CTL_PANE_SHELL_COMMANDS is not configured (see .env.controller)}
exit_shell=${CTL_PANE_EXIT_SHELL:?CTL_PANE_EXIT_SHELL is not configured (see .env.controller)}
pane_replaceable() { # $1 target; prints resolved pane id or fails
  local target=$1 resolved _pid dead cmd allow ok
  resolved=$(tmux display-message -p -t "$target" $'#{pane_id}\t#{pane_dead}\t#{pane_current_command}' 2>/dev/null) || resolved=
  [[ -n $resolved ]] || { printf 'ERROR: no such tmux pane: %s\n' "$target" >&2; return 1; }
  IFS=$'\t' read -r _pid dead cmd <<<"$resolved"
  [[ $_pid =~ ^%[0-9]+$ ]] || { printf 'ERROR: could not resolve pane %s\n' "$target" >&2; return 1; }
  ok=0
  if [[ $dead == 1 ]]; then ok=1; fi
  if (( ! ok )); then
    for allow in $shell_commands; do [[ $cmd == "$allow" ]] && { ok=1; break; }; done
  fi
  if (( ! ok )); then
    printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\n' "$target" "$_pid" "${cmd:-unknown}" >&2
    printf 'ERROR: close its process first, or start the controller in a new window (--new-window)\n' >&2
    return 1
  fi
  printf '%s\n' "$_pid"
}
pane_window=
existing=
current_session=
target_pane_mode=
# An explicit PI_CTL_PRIME is validated BEFORE any tmux preflight or topic prep: a missing
# explicit rules file refuses by name and creates NO STATE/session dir; the launcher never
# renders for an explicit prime.
explicit_prime=0
if [[ -n ${PI_CTL_PRIME:-} ]]; then explicit_prime=1; fi
if (( ! print_command )) && (( explicit_prime )); then
  validate_prime "$prime"
fi
if (( print_command )); then
  :
else
  # The controller lock FIRST: a live flock refuses the launch before any tmux call, any topic
  # prep or any state write (the lock is the liveness fact, not the tmux session).
  umask 077
  mkdir -p -- "$root/locks" "$root/sessions"
  chmod 0700 -- "$root" "$root/locks" "$root/sessions"
  lock_file=$root/locks/$role.lock
  if [[ -L $lock_file || ( -e $lock_file && ! -f $lock_file ) ]]; then
    printf 'ERROR: controller lock path is not a regular, non-symlink file: %s\n' "$lock_file" >&2
    exit 2
  fi
  if ! flock -n "$lock_file" true; then
    printf 'ERROR: controller %s already has a live session lock\n' "$role" >&2
    exit 2
  fi
  if (( ignore_tmux )); then
    printf 'WARN: --ignore-tmux: running pi directly in this shell; unavailable without a tmux pane: prose seeding into the composer, remain-on-exit/pane survival, pane read/steer/restart/compact --self\n' >&2
  else
    command -v tmux >/dev/null 2>&1 || { echo 'ERROR: tmux is not available on PATH (use --ignore-tmux to run without tmux)' >&2; exit 2; }
    if (( want_new_window == 0 )) && [[ -z $target_pane ]]; then
      [[ -n ${TMUX_PANE:-} ]] || { echo 'ERROR: not inside a tmux pane (TMUX_PANE is empty); pass --pane %N|NAME, --new-window or --ignore-tmux' >&2; exit 2; }
      target_pane=${TMUX_PANE}
      target_pane_mode=current
    elif (( want_new_window == 1 )); then
      target_pane_mode=new-window
    else
      target_pane_mode=pane
    fi
    if [[ $target_pane_mode == new-window ]]; then
      current_session=$(tmux display-message -p '#{session_name}' 2>/dev/null) || { echo 'ERROR: could not read the current tmux session name' >&2; exit 2; }
    else
      existing=$(pane_replaceable "$target_pane") || exit 2
      tmux set-option -w -t "$existing" remain-on-exit on 2>/dev/null || {
        printf 'ERROR: tmux could not set remain-on-exit on %s; refusing to respawn the pane\n' "$existing" >&2
        exit 2
      }
      # CTL-239: the pane returns to a live shell when its harness exits (pane-died hook).
      controller_pane_exit_shell_hook "$existing" "$cwd" "$exit_shell" || exit 2
    fi
  fi
fi

# --- 2. Topic preparation through the LOCAL ctl-start.py (the ONE topic + PRIME creator) -----
if (( ! print_command )); then
  if (( fresh )); then
    prep_args=(prepare --topic "$role" --session-id "$session_id" --harness pi --account "$provider" --state-dir "$ctl_state_root" --repo-root "$REPO_ROOT")
    if [[ -n $prose_from ]]; then prep_args+=(--prose-from "$prose_from"); fi
    prep_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${prep_args[@]}") || {
      printf 'ERROR: topic preparation failed for %s; nothing started\n' "$role" >&2
      exit 2
    }
    while IFS=$'\t' read -r _k _v; do
      case $_k in
        session_dir) ctl_session_dir=$_v ;;
        prose_path) [[ -n $_v ]] && prose_path=$_v ;;
      esac
    done <<<"$prep_out"
    need_commit=1
  elif (( resume_mode )) && [[ -f $ctl_state_root/$role/STATE.md ]]; then
    prep_args=(resume --topic "$role" --harness pi --account "$provider" --state-dir "$ctl_state_root" --repo-root "$REPO_ROOT")
    prep_args+=(--session-id "$session_id" --adopt)
    prep_out=$(python3 -I "$SCRIPT_DIR/ctl-start.py" "${prep_args[@]}") || {
      printf 'ERROR: resume preparation failed for %s; nothing started\n' "$role" >&2
      exit 2
    }
    while IFS=$'\t' read -r _k _v; do
      case $_k in
        session_dir) [[ -n $_v ]] && ctl_session_dir=$_v ;;
      esac
    done <<<"$prep_out"
    need_commit=1
  fi
fi

# --- 3. Resolve + validate the rules file (after prep rendered it when absent and PI_CTL_PRIME unset)
if [[ -z ${PI_CTL_PRIME:-} ]]; then
  prime=$ctl_state_root/$role/PRIME.md
fi
if (( ! print_command )); then
  validate_prime "$prime"
fi

# --- 4. Session dir + pane env ------------------------------------------------------------
if (( ! print_command )); then
  mkdir -p -- "$ctl_session_dir"/{compact,briefs,reviews,runs}
fi
# CTX_TOPIC is the controller-namespace carrier. CTL_REGISTER_DEFERRED=1 tells the pi
# extension NOT to race ctl-compact.py:register_session at session_start: this launcher commits
# the registration AFTER readiness is confirmed (a direct pi launch without the launcher keeps
# the extension's fail-open registration).
controller_env+=("CTL_SESSION_DIR=$ctl_session_dir" "CTL_SESSION_ID=$session_id" "CTX_TOPIC=$role" "CTL_STATE_ROOT=$ctl_state_root" "CTL_REGISTER_DEFERRED=1")
ready_token=$session_id-$$
ready_file=$root/sessions/.ready-$role-$ready_token
pane_args=(env "${controller_env[@]}" "PI_CTL_READY_FILE=$ready_file" "PI_CTL_READY_TOKEN=$ready_token" "$pane_script" "$role" "$provider" "$model" "$thinking" \
  "$session_id" "$root" "$prime" "$pi_bin" "$session_dir" "$pidns_extension" \
  "$controller_extension" "$pidns_wrapper" "$session_name")
printf -v pane_command '%q ' "${pane_args[@]}"
pane_command=${pane_command% }

if (( print_command )); then
  printf 'tmux session: %s\nworking directory: %q\nactive pi session id: %s\nsession lock: %s (flock held by the pane until pi exits)\n' \
    "$session_name" "$cwd" "$session_id" "$root/locks/$role.lock"
  echo 'lock requirement: util-linux flock must be available; pi started by hand without the pane lock is refused'
  echo 'restart rule: the role flock, not the tmux session, says whether a pi is live; an existing session gets a new window'
  printf 'pi command: %q' "$pi_bin"
  for argument in "${pi_args[@]}"; do printf ' %q' "$argument"; done
  printf '\npane command: %s\n' "$pane_command"
  exit 0
fi

# A caller that sourced credentials earlier must not pass them into the tmux client.
unset OPENDESIGN_API_KEY_VOLKER OPENDESIGN_API_KEY_GITHUB2

commit_registration() { # $1 pane description for errors
  local err
  err=$(python3 -I "$SCRIPT_DIR/ctl-start.py" commit --topic "$role" --session-id "$session_id" \
    --state-dir "$ctl_state_root" --repo-root "$REPO_ROOT" 2>&1 >/dev/null) || {
    printf 'ERROR: registration commit failed for topic %s session %s: %s\n' "$role" "$session_id" "$err" >&2
    printf 'ERROR: rerun: python3 -I %s/ctl-start.py commit --topic %s --session-id %s --state-dir %s --repo-root %s\n' \
      "$SCRIPT_DIR" "$role" "$session_id" "$ctl_state_root" "$REPO_ROOT" >&2
    return 2
  }
  return 0
}

# --- Receipts (review #2 finding 4) -----------------------------------------------------------
# Ordered launch receipts printed identically by this launcher, claude-window.sh and the detached
# pi-ctl-wait.sh waiter (one `receipt: <name> key=value...` line each on stderr):
#   process-started        the harness process was spawned (tmux create/respawn or direct child)
#   session-ready          the harness baseline is up. pi: the extension's session_start token
#                          (`<session_id>-$$`, bound to this launch generation). It does NOT prove
#                          an idle/empty composer -- see the empty-composer evidence below
#   registration-committed the topic's row is registered in sessions/index.tsv (only when committed)
#   seed-pasted-unsent     the saved seed-prose.md was pasted UNSENT (Enter NOT sent)
#   seed-not-pasted reason=<why> artifact=<saved path>   the saved seed was kept, NOT pasted
# Commit BEFORE paste: ownership of a confirmed-started session is recorded first; a paste refusal
# leaves the registration and the saved artifact and exits 2.
receipt() { # $1 = receipt name; remaining = key=value fields
  local name=$1 field
  shift
  printf 'receipt: %s' "$name" >&2
  for field in "$@"; do printf ' %s' "$field" >&2; done
  printf '\n' >&2
}
# Empty-composer evidence before pasting into pi: the SAME measured pane geometry the restart
# helpers use (pi-resume-lib.sh pi_parse/pi_state_of: footer `NN.N%/NNNk`, flat rule, top rule,
# editor region between the rules blank, no busy marker on the top rule). The session_start token
# proves extension startup only; the composer could still be busy or non-empty.
RESUME_PREFIX=PI_CTL_START_PROBE
pane=''
# shellcheck source=pi-resume-lib.sh disable=SC1091
. "$SCRIPT_DIR/pi-resume-lib.sh"
pi_composer_probe() { # $1 pane: 0 idle+empty, 1 busy or unreadable box, 2 the composer has text
  local p=$1 rc
  pane=$p
  pi_parse; rc=$?
  (( rc == 0 )) || return 1
  pi_state_of
  case $? in
    0) return 0 ;;
    2) return 2 ;;
    *) return 1 ;;
  esac
}
pi_wait_composer_empty() { # $1 pane, $2 seconds: 0 idle+empty, 1 busy/unreadable, 2 has text
  local p=$1 ticks=$(( $2 * 2 )) tick st=1
  (( ticks >= 1 )) || ticks=1
  for ((tick = 0; tick < ticks; tick++)); do
    pi_composer_probe "$p"; st=$?
    (( st == 0 )) && return 0
    sleep 0.5
  done
  return "$st"
}
paste_seed_prose() { # $1 pane, $2 saved seed path; returns 0 only after BOTH tmux calls succeeded
  if ! tmux load-buffer -b "vbpub-seed-$$" "$2" || ! tmux paste-buffer -p -d -b "vbpub-seed-$$" -t "$1"; then
    printf 'ERROR: tmux could not paste the seed prose into %s from %s (NOT pasted)\n' "$1" "$2" >&2
    return 2
  fi
  return 0
}

if (( ignore_tmux )); then
  # DIRECT LAUNCH (review #2 BLOCKING 1). The harness used to be `exec`ed after the registration
  # had ALREADY been committed and WITHOUT the pane script's lifetime flock / credential
  # projection. Now the SAME tmux-independent process setup runs as a CHILD (pi-ctl-pane.sh holds
  # the role flock and projects the credentials), the launcher waits for the extension's
  # session_start readiness token, and ONLY THEN commits the registration, updates the pointer and
  # waits for the harness to exit (propagating its status). A child that fails before readiness
  # leaves sessions/index.tsv and the session pointer byte-for-byte unchanged.
  rm -f -- "$ready_file"
  env "${controller_env[@]}" "PI_CTL_READY_FILE=$ready_file" "PI_CTL_READY_TOKEN=$ready_token" \
    "$pane_script" "$role" "$provider" "$model" "$thinking" \
    "$session_id" "$root" "$prime" "$pi_bin" "$session_dir" "$pidns_extension" \
    "$controller_extension" "$pidns_wrapper" "$session_name" &
  child_pid=$!
  receipt process-started topic="$role" pane=- mode=direct session_id="$session_id"
  ready=0
  for ((tick = 0; tick < ready_timeout * 10; tick++)); do
    if [[ -f $ready_file && ! -L $ready_file ]]; then
      IFS= read -r observed_token < "$ready_file" || :
      if [[ $observed_token == "$ready_token" ]]; then ready=1; break; fi
    fi
    kill -0 "$child_pid" 2>/dev/null || break
    sleep 0.1
  done
  if (( ! ready )); then
    if kill -0 "$child_pid" 2>/dev/null; then
      kill "$child_pid" 2>/dev/null || true
      wait "$child_pid" 2>/dev/null || true
      printf 'ERROR: direct pi launch for role %s did not signal extension session_start within %s seconds; registration not committed and saved session id was not changed\n' \
        "$role" "$ready_timeout" >&2
    else
      wait "$child_pid" 2>/dev/null || true
      printf 'ERROR: direct pi launch for role %s exited before signalling extension session_start; registration not committed and saved session id was not changed\n' \
        "$role" >&2
    fi
    rm -f -- "$ready_file"
    exit 2
  fi
  if ! kill -0 "$child_pid" 2>/dev/null; then
    wait "$child_pid" 2>/dev/null || true
    rm -f -- "$ready_file"
    printf 'ERROR: direct pi launch for role %s signalled extension session_start but the harness is no longer running; registration not committed and saved session id was not changed\n' \
      "$role" >&2
    exit 2
  fi
  rm -f -- "$ready_file"
  receipt session-ready topic="$role" pane=- session_id="$session_id" generation="$ready_token"
  if (( need_commit )); then
    if ! commit_registration direct; then
      kill "$child_pid" 2>/dev/null || true
      wait "$child_pid" 2>/dev/null || true
      exit 2
    fi
    receipt registration-committed topic="$role" session_id="$session_id"
  fi
  session_tmp=$session_file.tmp.$BASHPID
  printf '%s\n' "$session_id" > "$session_tmp"
  chmod 0600 -- "$session_tmp"
  mv -f -- "$session_tmp" "$session_file"
  child_status=0
  wait "$child_pid" || child_status=$?
  exit "$child_status"
fi

# --- 5. Launch -----------------------------------------------------------------------------
rm -f -- "$ready_file"
if [[ $target_pane_mode == new-window ]]; then
  if ! pane_window=$(tmux new-window -d -P -F '#{pane_id}' -t "$current_session" -n "$session_name" -c "$cwd" "$pane_command"); then
    printf 'ERROR: tmux could not create the new window in %s\n' "$current_session" >&2
    exit 2
  fi
  tmux set-option -w -t "$pane_window" remain-on-exit on 2>/dev/null || {
    tmux kill-pane -t "$pane_window" 2>/dev/null || true
    printf 'ERROR: tmux could not set remain-on-exit on %s; the pane would die with its harness\n' "$pane_window" >&2
    exit 2
  }
  # CTL-239: the pane returns to a live shell when its harness exits (pane-died hook).
  controller_pane_exit_shell_hook "$pane_window" "$cwd" "$exit_shell" || {
    tmux kill-pane -t "$pane_window" 2>/dev/null || true
    exit 2
  }
  launch_mode="new-window"
else
  if [[ $target_pane_mode == current ]]; then
    # respawn-pane kills this launcher (it shares the pane): detach the readiness/commit waiter.
    log_file=${TMPDIR:-/tmp}/vbpub-pi-wait-${existing#%}-$$.log
    receipt_file=${TMPDIR:-/tmp}/vbpub-pi-wait-${existing#%}-$$.receipt
    waiter_commit_root=''
    if (( need_commit )); then waiter_commit_root=$ctl_state_root; fi
    waiter=(env bash "$SCRIPT_DIR/pi-ctl-wait.sh" "$existing" "$ready_file" "$ready_token" "$ready_timeout" "$session_file" "$session_id" "$role" "$session_name" "$prose_path" "$waiter_commit_root" "$REPO_ROOT" "$receipt_file")
    if command -v setsid >/dev/null 2>&1; then
      setsid nohup "${waiter[@]}" >"$log_file" 2>&1 &
    else
      nohup "${waiter[@]}" >"$log_file" 2>&1 &
    fi
    if ! tmux respawn-pane -k -t "$existing" -c "$cwd" "$pane_command"; then
      printf 'ERROR: tmux could not respawn pane %s\n' "$existing" >&2
      exit 2
    fi
    receipt process-started topic="$role" pane="$existing" mode=respawned-current-pane session_id="$session_id" receipt_file="$receipt_file"
    # The launcher returns BEFORE the detached waiter finishes; the waiter owns the remaining
    # receipts (session-ready, registration-committed, seed-*, final=ok|failed) and writes them
    # plus the final status atomically to its receipt file at the end (review #2 finding 4).
    printf 'launched: mode=respawned-current-pane topic=%s pane=%s readiness-waiter-log=%s receipt-file=%s session-id=%s\n' "$role" "$existing" "$log_file" "$receipt_file" "$session_id" >&2
    printf '%s\n' "$existing"
    exit 0
  fi
  if ! tmux respawn-pane -k -t "$existing" -c "$cwd" "$pane_command"; then
    printf 'ERROR: tmux could not respawn pane %s\n' "$existing" >&2
    exit 2
  fi
  pane_window=$existing
  launch_mode="respawned-explicit-pane"
fi
# The readiness handle is the PANE id. Since AGC-22 every window is marked
# remain-on-exit, so a pane whose harness exited still RESOLVES: the liveness
# question is no longer "does the id answer" but "is its child alive", which tmux
# answers with #{pane_dead}. A probe that only asked list-panes would now call a
# corpse alive and report a dead launch as a slow start.
[[ ${pane_window:-} =~ ^%[0-9]+$ ]] || {
  printf 'ERROR: tmux reported no usable pane id for %s (%s)\n' "$session_name" "${pane_window:-empty}" >&2
  exit 2
}
pane_alive() { # 0 the pane's harness process is still running, 1 it is dead or gone
  # CTL-239: a pane whose harness exited respawns a live shell through the pane-died hook, so
  # pane_dead=1 is only transient; @vbpub_harness_exited=1 is the durable exit evidence.
  ! controller_pane_harness_exited "$pane_window"
}
printf 'pi-ctl-launch: %s in tmux session %s, pane %s\n' "$launch_mode" "$session_name" "$pane_window" >&2
receipt process-started topic="$role" pane="$pane_window" mode="$launch_mode" session_id="$session_id"

ready=0
for ((tick = 0; tick < ready_timeout * 10; tick++)); do
  if [[ -f $ready_file && ! -L $ready_file ]]; then
    IFS= read -r observed_token < "$ready_file" || :
    if [[ $observed_token == "$ready_token" ]]; then ready=1; break; fi
  fi
  # The pane's OWN id is the liveness probe: with a session that may hold
  # unrelated windows, `has-session` never goes false, so a dead pane would
  # wait out the whole timeout and be reported as a slow start.
  pane_alive || break
  sleep 0.1
done
if (( ! ready )); then
  if ! pane_alive; then
    printf 'ERROR: pi pane for role %s (pane %s of tmux session %s) exited before signalling extension session_start; saved session id was not changed\n' \
      "$role" "$pane_window" "$session_name" >&2
  else
    printf 'ERROR: pi pane for role %s (pane %s of tmux session %s) did not signal extension session_start within %s seconds; saved session id was not changed\n' \
      "$role" "$pane_window" "$session_name" "$ready_timeout" >&2
  fi
  exit 2
fi
# Readiness is a signal, not a life: a pane that wrote its token and then exited
# would otherwise be announced as `Started` for a controller that is not running,
# and a conclusion ("Started") may never claim more than the comparison behind it.
if ! pane_alive; then
  printf 'ERROR: pi for role %s (pane %s of tmux session %s) signalled extension session_start but its pane is no longer running; saved session id was not changed\n' \
    "$role" "$pane_window" "$session_name" >&2
  exit 2
fi
receipt session-ready topic="$role" pane="$pane_window" session_id="$session_id" generation="$ready_token"

# Registration is committed ONLY here, after the launch is confirmed: a refused or never-ready
# launch must not replace the topic's active rows in sessions/index.tsv. On failure the saved
# session id is NOT changed and the launch reports loudly.
if (( need_commit )); then
  commit_registration "$pane_window" || exit 2
  receipt registration-committed topic="$role" session_id="$session_id"
fi
session_tmp=$session_file.tmp.$BASHPID
printf '%s\n' "$session_id" > "$session_tmp"
chmod 0600 -- "$session_tmp"
mv -f -- "$session_tmp" "$session_file"
rm -f -- "$ready_file"
if [[ -n $prose_path ]]; then
  # Commit BEFORE paste (one order for both launchers, review #2 finding 4). Pasting into pi
  # needs empty-composer evidence: the session_start token proves extension startup only.
  pi_wait_composer_empty "$pane_window" "$ready_timeout"; probe_rc=$?
  if (( probe_rc != 0 )); then
    if (( probe_rc == 2 )); then
      printf 'ERROR: pi composer of %s is not empty; seed prose NOT pasted (saved artifact: %s)\n' "$pane_window" "$prose_path" >&2
      receipt seed-not-pasted reason=composer-has-text artifact="$prose_path"
    else
      printf 'ERROR: pi composer of %s did not show an idle empty prompt box; seed prose NOT pasted (saved artifact: %s)\n' "$pane_window" "$prose_path" >&2
      receipt seed-not-pasted reason=composer-not-idle artifact="$prose_path"
    fi
    exit 2
  fi
  if ! paste_seed_prose "$pane_window" "$prose_path"; then
    receipt seed-not-pasted reason=paste-failed artifact="$prose_path"
    exit 2
  fi
  printf 'seed prose pasted UNSENT into %s (Enter NOT sent; saved artifact: %s)\n' "$pane_window" "$prose_path" >&2
  receipt seed-pasted-unsent topic="$role" pane="$pane_window" artifact="$prose_path"
fi
printf 'Started pi controller %s in tmux session %s (session id %s).\n' "$role" "$session_name" "$session_id"
