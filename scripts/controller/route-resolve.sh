#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
# Turn a REGISTRY route id into the LAUNCHER tuple (AGC-31).
#
# Usage: route-resolve.sh <route-id> [--agent-dir PATH]
#
# WHY THIS EXISTS. `agctl restart-due` decides a restart onto a route by its REGISTRY id
# (`routes.toml`: provider + account + model + effort + harnesses) and `route-relaunch.sh`
# takes the LAUNCHER tuple (`--provider/--model/--thinking`). Those are two different
# identities, and a join that skipped the translation relaunched onto the env DEFAULT --
# measured 2026-12-15: a `DUE onto routeB` decision produced `RELAUNCH %9 vbpub-main`. When
# the decision fires because the current account is at 95%, the default is exactly the
# account the restart exists to leave. This program is the missing half.
#
# WHERE THE TUPLE COMES FROM, and it is not negotiable: the ROUTE REGISTRY, read through
# `agctl routes --json` (which loads it through `routes.py`, resolving `provider` and
# `account` inside their own namespace). NEVER the prose of `restart-due` -- a substring
# is a guess while a parsed field is a fact -- and NEVER `.env.controller`, which names
# the DEFAULT; a default used as a destination is the defect this program corrects.
#
# THE TRANSLATION IS A JOIN ON DECLARED FACTS, never a name rewrite. Measured against the
# live pi (2026-12-15): pi's provider names for one service are `<key_var lowercase>`
# (`opendesign_volker` reads `OPENDESIGN_API_KEY_VOLKER`), and a subscription account is
# selected by `PI_CODING_AGENT_DIR` while its provider token stays the api dialect
# (`openai-codex`). So an account is translated from the thing that actually selects it:
#   * `key_var`  -> the token is `<provider id>_<last component of the variable, lowercased>`
#                   (measured: `OPENDESIGN_API_KEY_VOLKER` is `opendesign_volker`; the WHOLE
#                   name lowercased is a provider pi REFUSES), and the pane's existing
#                   `~/.env.ai` load supplies the key (pi-ctl-pane.sh's own contract);
#   * `auth_home`-> the provider token is the account's declared provider id and the account is
#                   chosen by the AGENT DIRECTORY, passed through `--agent-dir` (AGC-32).
#                   pi-ctl-launch.sh puts it in the PANE's environment and route-relaunch.sh
#                   forwards it. Before AGC-32 no launcher took one, so this shape REFUSED --
#                   and a silent fallback would have relaunched onto a different ACCOUNT,
#                   which is the defect this program exists to correct.
#
# EFFORT IS CHECKED FOR LEGALITY BEFORE ANY PANE IS TOUCHED (`agctl preflight`). An effort
# the harness cannot serve is a REFUSAL here, where nothing has been typed; discovering it
# from the launcher's own refusal is the same fact one pane too late.
#
# Output: ONE JSON object on stdout (`--json` is the only format; a shell caller parses a
# field, it does not read prose):
#   {"route","provider","model","effort","thinking","account","agent_dir","harness","quit_verb"}
#
# Exit codes:
#   0  resolved; the tuple above is what the executor should be given
#   2  bad arguments, or the route registry refuses the document / does not declare this id
#   4  the route exists but NO launcher in this kit can run it (the refusal names both)
#   5  the route's effort fails `agctl preflight` LEGALITY for the target harness
#   6  the legality probe could not decide (unreachable/unreadable is NOT "unsupported")
# Writes nothing, launches nothing, types nothing. It has no `tmux`, no `kill` and no
# `send-keys` in any path: it is a translator, and the executor stays the executor.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
# shellcheck source=lib.sh
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"

fail() { printf 'route-resolve: %s\n' "$*" >&2; exit "${2:-2}"; }

route_id='' agent_dir=''
while (($#)); do
  case $1 in
    --agent-dir) (($# >= 2)) || fail '--agent-dir needs a path'; agent_dir=$2; shift ;;
    --agent-dir=*) agent_dir=${1#--agent-dir=} ;;
    --*) fail "unknown option: $1" ;;
    *) [[ -z $route_id ]] || fail "unexpected argument: $1"; route_id=$1 ;;
  esac
  shift
done
[[ -n $route_id ]] || fail 'usage: route-resolve.sh <route-id> [--agent-dir PATH]'

# The seams a test drives. Each has a real default, so production is unchanged by them.
seam() { local v=ROUTE_RESOLVE_$1; printf '%s' "${!v:-$2}"; }
agctl_bin=$(seam AGCTL agctl)
preflight_bin=$(seam PREFLIGHT '')   # empty: the same agctl binary, see below
[[ -n $preflight_bin ]] || preflight_bin=$agctl_bin

# The registry rows for THIS route id, as a parsed document. `agctl routes --route <id>`
# refuses an undeclared id with its own exit 2 naming the declared ones -- the loader's
# refusal rather than a second opinion here, which is the point of resolving by id.
#
# stderr goes to its OWN file, in the caller's temp directory and never into the
# repository: the payload on stdout has to stay parseable, and a scratch file written
# beside the script would be a write this read-only translator does not get to make.
err_file=$(mktemp "${TMPDIR:-/tmp}/route-resolve.XXXXXX") || fail 'cannot create a scratch file for the registry error'
rows=$("$agctl_bin" routes --json --route "$route_id" 2>"$err_file") || {
  rc=$?
  detail=$(cat -- "$err_file" 2>/dev/null) || detail=''
  rm -f -- "$err_file"
  fail "the route registry refused '$route_id': ${detail:-agctl routes exited $rc}" 2
}
rm -f -- "$err_file"

# ... but the registry knows nothing about pi's provider names, so `providers --json` is
# asked for the ACCOUNT's credential source: that is the fact the translation joins on.
provider_doc=$("$agctl_bin" providers --json 2>/dev/null) || provider_doc=''

read -r provider account model effort harness < <(
  printf '%s' "$rows" | python3 -c 'import json, sys
doc = json.load(sys.stdin)
table = doc.get("routes") or []
if len(table) != 1:
    sys.exit(2)
row = table[0]
print(row.get("provider", ""), row.get("account", ""), row.get("model", ""),
      (row.get("effort") or {}).get("value", ""),
      (row.get("harnesses") or [""])[0])' 2>/dev/null
) || fail "cannot read the route payload for '$route_id'"
[[ -n $provider && -n $account && -n $model && -n $effort && -n $harness ]] || {
  fail "'$route_id' resolved to an incomplete tuple (provider='$provider' account='$account' model='$model' effort='$effort' harness='$harness'); refusing rather than launching on half a route"
}

# The account's credential SOURCE decides how the provider token is spelled. Both fields
# are read from the registry, never from the environment: an inherited variable is a
# credential, not an identity.
read -r auth_home key_var < <(
  printf '%s' "$provider_doc" | python3 -c 'import json, sys
doc = json.load(sys.stdin)
for row in doc.get("providers") or []:
    if row.get("id") != sys.argv[1]:
        continue
    for acct in row.get("accounts") or []:
        if acct.get("id") != sys.argv[2]:
            continue
        print(acct.get("auth_home") or "-", acct.get("key_var") or "-")
        sys.exit(0)
sys.exit(2)' "$provider" "$account" 2>/dev/null
) || fail "the provider registry does not resolve account '$account' of '$provider'"

# One enabled pair per harness in this milestone (pi), and the executor is pi's launcher.
# A route that does not admit pi cannot be handed to it -- refused with both halves named.
[[ $harness == pi ]] || {
  fail "route '$route_id' admits harness '$harness', and the only relaunch executor in this kit launches 'pi'; refusing rather than falling back" 4
}

agent_for_probe='-' quit_verb='/quit' provider_token=''
if [[ $auth_home != - ]]; then
  # A SUBSCRIPTION account is selected by its agent directory, not by an API key: pi reads its
  # credentials from $PI_CODING_AGENT_DIR and two accounts can share a provider and model, so the
  # PATH is what names the account. AGC-32 closed the executor-side gap: pi-ctl-launch.sh now
  # takes --agent-dir and puts it in the PANE's environment, and route-relaunch.sh forwards it.
  # The provider token is the subscription provider itself (the account's declared provider id),
  # which is what `pi` answers to for this account; the agent dir is what picks WHICH subscription.
  #
  # The dir must be a path this kit may launch with: absolute, or `~/` for the run user's home.
  # A relative one would resolve against whatever cwd the pane inherited -- a different ACCOUNT,
  # not a broken path, which is the failure this refuses to have.
  # `~/` is a PATTERN here, not an expansion: the kit accepts that SPELLING and pi resolves it
  # under the run user's home (the same rule pi-impl.sh:1222 and pi-ctl-launch.sh apply).
  # shellcheck disable=SC2088
  case $auth_home in
    /*|'~/'*) ;;
    *) fail "route '$route_id' selects account '$account' by agent directory '$auth_home', which is neither absolute nor ~/-rooted; it would resolve against the pane's cwd and could select a DIFFERENT account" 4 ;;
  esac
  provider_token=$provider
  [[ $provider_token =~ ^[a-z][a-z0-9_-]*$ ]] \
    || fail "provider id '$provider' is not a name pi can use as a subscription provider token"
  agent_for_probe=$auth_home
elif [[ $key_var != - ]]; then
  # pi names one API-key provider per KEY VARIABLE, by a rule that is not a single
  # lowercasing: `OPENDESIGN_API_KEY_VOLKER` is `opendesign_volker`, i.e. the SERVICE half
  # keeps its name and the ACCOUNT half follows. The service name is the account's
  # PROVIDER id (the declared service, never an inherited variable), and the account half
  # is the key_var's LAST component. Both parts must be pi-nameable, so a declaration
  # that cannot spell a provider token is a refusal rather than a guess.
  provider_token=${provider}_$(
    printf '%s' "$key_var" | tr '[:upper:]' '[:lower:]' | sed 's/^.*_//'
  )
  [[ $provider =~ ^[a-z][a-z0-9_]*$ ]] || fail "provider id '$provider' is not a name pi can use"
  [[ $provider_token =~ ^[a-z][a-z0-9_]*$ ]] \
    || fail "account '$account' declares key_var '$key_var', which cannot be spelled as a pi provider token"
  agent_for_probe=${HOME}/.pi/agent
else
  fail "account '$account' of '$provider' declares neither a key_var nor an auth_home; there is no credential source to launch with"
fi
[[ -n $agent_dir ]] && agent_for_probe=$agent_dir

# LEGALITY, before a pane is touched. `preflight` names the harness's own supported set;
# exit 1 there is UNDECIDED (the probe was unreachable), which is NOT "unsupported" and
# must not be reported as an illegal effort.
preflight_err=$("$preflight_bin" preflight --provider "$provider_token" --model "$model" \
  --effort "$effort" --agent-dir "$agent_for_probe" 2>&1 >/dev/null) || {
  rc=$?
  case $rc in
    2) fail "the harness reports route '$route_id' effort '$effort' as ILLEGAL: ${preflight_err:-no detail}" 5 ;;
    1) fail "the legality probe could not decide for '$route_id' (unreachable or unreadable, NOT unsupported): ${preflight_err:-no detail}" 6 ;;
    *) fail "agctl preflight failed with exit $rc; nothing was resolved" 6 ;;
  esac
}

python3 - "$route_id" "$provider_token" "$model" "$effort" "$account" "$agent_for_probe" "$harness" "$quit_verb" <<'PY'
import json, sys
route, provider, model, effort, account, agent_dir, harness, quit_verb = sys.argv[1:9]
json.dump(
    {
        "route": route,
        "provider": provider,
        "model": model,
        # The registry calls it `effort`; the LAUNCHER flag is `--thinking`. Both spellings
        # are carried so a caller never has to know that a rename happened.
        "effort": effort,
        "thinking": effort,
        "account": account,
        "agent_dir": None if agent_dir == "-" else agent_dir,
        "harness": harness,
        "quit_verb": quit_verb,
    },
    sys.stdout,
    sort_keys=True,
)
sys.stdout.write("\n")
PY
exit 0
