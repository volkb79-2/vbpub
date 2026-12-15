#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config loader is sourced by path, not followed
# One BOUNDED check: is a limit-driven self-restart due, and if so perform it.
#
# Usage: ctl-restart-check.sh <role> [--allowance-json FILE] [--apply]
#
# AGC-20's wiring, and deliberately NOT a daemon. `agctl restart.py` records why a background
# poller is the shape that costs a working session: a stale figure, a transient read or an
# unattended loop becomes a session restarted mid-turn. So this script does ONE check and exits,
# and a controller ARMS it (its own /loop, a cron entry, or a detached successor helper) rather
# than leaving it running forever. The same reason `ctl-keepalive.sh` has `--once`.
#
# **It plans by default and writes only with `--apply`.** A restart is destructive in a way a
# report is not: it ends a session that may be mid-turn. Every other verb in this kit that writes
# plans first (`agctl auth reseed`, `ctl compact`), and a limit-driven restart deserves the same
# respect -- the operator can see WHAT would happen before it does.
#
# **The decisions are NOT re-implemented here.** This script reads the allowance the caller
# supplied (`agctl limits --json`), asks `agctl restart-due` whether a restart is due, and on a
# DUE answer calls `route-relaunch.sh` -- the executor that ASK-EXITs, WAITs for the pane to go
# dead, and RELAUNCHes. Three programs in `agctl`'s shape, each already proven separately; this is
# only the JOIN, so it stays small enough to prove the join.
#
# **`unknown` and stale windows never fire**, and that is enforced by `agctl restart-due`, not
# restated here: a join that re-decided would be a second authority, and the two would drift.
#
# Exit codes: 0 nothing due (the common, healthy case); 1 a restart is DUE but was not applied
# (no --apply); 2 bad arguments; 3 the restart was applied; 4 due but refused (no eligible route,
# or a route this join cannot yet map to launcher arguments -- see the `--apply` branch).
#
# KNOWN GAP, stated here so no reader assumes otherwise: `restart-due` decides the route by its
# REGISTRY id, and `route-relaunch.sh` takes the launcher tuple. Until a resolver joins them, an
# applied restart would land on the configured default and could return the session to the
# account the decision exists to escape. So `--apply` fails closed (exit 4) rather than doing
# that. Fixing it is AGC-31's remainder, not a change to make here.
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
# shellcheck source=lib.sh
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib.sh"

fail() { printf 'ctl-restart-check: %s\n' "$*" >&2; exit 2; }

role='' allowance_file='' apply=0
while (($#)); do
  case $1 in
    --apply) apply=1 ;;
    --allowance-json) (($# >= 2)) || fail '--allowance-json needs a file'; allowance_file=$2; shift ;;
    --allowance-json=*) allowance_file=${1#--allowance-json=} ;;
    --*) fail "unknown option: $1" ;;
    *) [[ -z $role ]] || fail "unexpected argument: $1"; role=$1 ;;
  esac
  shift
done
[[ -n $role ]] || fail 'usage: ctl-restart-check.sh <role> [--allowance-json FILE] [--apply]'

# The seams a test drives: the two programs this script JOINS, and the policy numbers. Each has a
# real default, so production behaviour is unchanged by their existence.
seam() { local v=CTL_RESTART_$1; printf '%s' "${!v:-$2}"; }
agctl_bin=$(seam AGCTL agctl)
# shellcheck disable=SC2034 # read and validated for the caller/test seam; the APPLY path refuses below
relaunch_bin=$(seam RELAUNCH "$SCRIPT_DIR/route-relaunch.sh")
at_or_above=$(seam AT_OR_ABOVE 90)
clear_at_or_below=$(seam CLEAR_AT_OR_BELOW 70)
max_age_seconds=$(seam MAX_AGE_SECONDS 600)

[[ -n $allowance_file ]] || fail 'an --allowance-json file is required: the allowance is READ, never assumed'
[[ -r $allowance_file ]] || fail "cannot read the allowance file: $allowance_file"

say() { printf 'ctl-restart-check: %s\n' "$*" >&2; }

# The allowance document is `agctl limits --json`: the account, its class, the figure and when it
# was observed. Parsed here rather than re-derived, so this script cannot invent a percentage.
read -r account klass used_percent observed_at < <(
  python3 - "$allowance_file" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1], encoding="utf-8"))
# `agctl limits --json` reports one observation per account; the caller supplies the one under
# judgement. A missing field is printed EMPTY (never a made-up value): an absent `used_percent`
# must reach restart-due as "no number", which it treats exactly like unknown.
primary = doc.get("observation") or doc
print(
    primary.get("account", ""),
    primary.get("class", primary.get("klass", "")),
    "" if primary.get("used_percent") is None else primary["used_percent"],
    "" if primary.get("observed_at") is None else primary["observed_at"],
)
PY
) || fail "cannot parse the allowance file: $allowance_file"
[[ -n $account && -n $klass ]] || fail "the allowance file names no account or no class: $allowance_file"

# The candidates come from the selector when the caller has one; without it, restart-due refuses
# a due restart (exit 4) rather than relaunching onto the exhausted account -- which is the
# correct outcome, not a failure of this script.
args=(
  restart-due
  --json
  --account "$account" --klass "$klass"
  --at-or-above "$at_or_above" --clear-at-or-below "$clear_at_or_below"
  --max-age-seconds "$max_age_seconds"
)
[[ -n $used_percent ]] && args+=(--used-percent "$used_percent")
[[ -n $observed_at ]] && args+=(--observed-at "$observed_at")
# A `while read` without a trailing newline DROPS the last line (measured 2026-12-15:
# `printf 'a,no,x b,eligible' | tr ' ' '\n' | while read` yields only `a,no,x`). The candidate
# list is the one thing a due restart branches on, so the last entry vanishing would silently
# remove the ONLY eligible route and hand restart-due a refusal that looks like a healthy
# window. `done < <(...)` does not re-open the stream, so the trailing `|| [[ -n $candidate ]]`
# is what makes the final line readable rather than the fix a newline the caller might omit.
while IFS= read -r candidate || [[ -n $candidate ]]; do
  [[ -n $candidate ]] && args+=(--candidate "$candidate")
done < <(seam CANDIDATES '' | tr ' ' '\n')

due_rc=0
verdict=''
verdict=$("$agctl_bin" "${args[@]}") || due_rc=$?
case $due_rc in
  0) ;;
  1)
    say "$account is not due a restart; nothing to do"
    exit 0 ;;
  4)
    # Due, but no eligible route: restart-due already printed which and why. A failure to find a
    # destination is not this script's to paper over.
    say "a restart is due for $account but no eligible route would take it; nothing was applied"
    exit 4 ;;
  *)
    fail "agctl restart-due failed with exit $due_rc; nothing was applied" ;;
esac

# `restart-due` DECIDES THE ROUTE, and that is the whole point of it: the account at 95% must be
# relaunched onto a DIFFERENT one, so a join that relaunches onto "whatever the env file names"
# can put the session straight back onto the exhausted account. The route is read from the
# MACHINE-readable payload (`--json`), never grepped out of the prose, because a parsed field is
# a fact this script can refuse on while a substring is a guess. A payload with no `route` is
# treated as a refusal to act, not as "use the default": an absent destination is exactly the
# case where a default would be wrong.
chosen_route=$(
  printf '%s' "$verdict" | python3 -c 'import json, sys
try:
    doc = json.load(sys.stdin)
except ValueError:
    sys.exit(2)
route = doc.get("route")
print(route if isinstance(route, str) else "")' 2>/dev/null
) || fail "cannot read the restart-due JSON payload; nothing was applied"
[[ -n $chosen_route ]] || fail "restart-due says DUE but names no route; refusing to relaunch onto the configured default"

if (( ! apply )); then
  say "$account is DUE a restart onto '$chosen_route'; --apply was not given, so nothing was applied"
  exit 1
fi

# FAIL CLOSED on a route this join cannot yet plan. `restart-due` names a route by its REGISTRY
# id (`routes.toml`: provider + account + model + effort + harnesses); `route-relaunch.sh` takes
# the LAUNCHER tuple (`--provider/--model/--thinking`). Nothing here resolves the first into the
# second, so applying now would relaunch onto the env file's DEFAULT -- which can be the very
# account the decision exists to escape (measured 2026-12-15: a due-onto-routeB decision
# relaunched onto the configured default with no route argument at all). Refusing is the
# correct outcome until the resolver exists; relaunching onto a guess is the defect.
say "a restart is due for '$account' onto route '$chosen_route', but this join cannot map that route id to launcher arguments yet; nothing was applied"
exit 4
