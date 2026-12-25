#!/usr/bin/env bash
# shellcheck source=lib.sh
# shellcheck disable=SC1091 # the shared config/host-table loader is sourced by path, not followed
# Report the limits of the four Codex routes from controller run evidence.
#
# This is read-only and never starts Codex unless --probe is requested. A
# rollout does not identify the account that produced it: the two Codex profiles
# have separate accounts but a shared session store. Attribution therefore starts
# with a run's own <run>.route and <run>.thread records; the rollout is only the
# source of the rate_limits facts for that recorded thread.
#
# Usage: ctl-limits.sh [--json] [--route NAME] [--max-age-hours N]
#                      [--runs-dir DIR] [--probe ROUTE]
# shellcheck disable=SC1091 # the shared help/config helper is sourced by path, not followed
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib.sh"
case ${1-} in -h|--help) controller_help_page "${BASH_SOURCE[0]}"; exit 0 ;; esac
set -uo pipefail

usage() {
  echo "usage: $0 [--json] [--route luna|sol|review|sol/review|deepseek-volker|deepseek-github2]" \
    '[--max-age-hours N] [--runs-dir DIR] [--probe ROUTE]' >&2
}

json=0
route_filter=''
max_age_hours=''
runs_override=''
probe_route=''
while (( $# > 0 )); do
  case $1 in
    --json)
      json=1
      shift
      ;;
    --route)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      route_filter=$2
      shift 2
      ;;
    --max-age-hours)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      max_age_hours=$2
      shift 2
      ;;
    --runs-dir)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      runs_override=$2
      shift 2
      ;;
    --probe)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      probe_route=$2
      shift 2
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done

normalize_route() {
  case ${1:-} in
    luna) printf '%s\n' luna ;;
    sol|review|sol/review) printf '%s\n' sol ;;
    deepseek-volker|deepseek-github2) printf '%s\n' "$1" ;;
    *) return 1 ;;
  esac
}

if [[ -n $route_filter ]]; then
  route_filter=$(normalize_route "$route_filter") || { echo "unknown route: $route_filter" >&2; exit 2; }
fi
if [[ -n $probe_route ]]; then
  probe_route=$(normalize_route "$probe_route") || { echo "unknown route: $probe_route" >&2; exit 2; }
fi
if [[ -n $max_age_hours && ! $max_age_hours =~ ^[0-9]+([.][0-9]+)?$ ]]; then
  echo '--max-age-hours must be a non-negative number' >&2
  exit 2
fi

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=lib.sh
. "$SCRIPT_DIR/lib.sh"
if [[ -n $runs_override ]]; then
  export CONTROLLER_RUNS_DIR=$runs_override
fi
# Normal reporting must not create a controller home or runs directory. Probe
# clears this below because the wrapper it explicitly starts owns its records.
CONTROLLER_INIT_READONLY=1 controller_init || exit 2
runs_dir=${runs_override:-$CONTROLLER_RUNS_DIR}

if [[ -n $probe_route ]]; then
  unset CONTROLLER_INIT_READONLY
  probe_dir=$(mktemp -d "${TMPDIR:-/tmp}/controller-limit-probe.XXXXXX") || exit 2
  trap 'rm -rf -- "$probe_dir"' EXIT
  prompt=$probe_dir/prompt.md
  printf '%s\n' 'Reply with the single word ok. Do not call any tools.' > "$prompt"
  probe_run="limits-probe-${probe_route}-$(date -u +%Y%m%dT%H%M%SZ)-$$"
  case $probe_route in
    sol) launcher=$SCRIPT_DIR/codex-review.sh ;;
    *) launcher=${CODEX_IMPL_SCRIPT:-$SCRIPT_DIR/codex-impl.sh} ;;
  esac
  probe_log=$probe_dir/launcher.log
  if CONTROLLER_RUNS_DIR="$runs_dir" CODEX_ROUTE="$probe_route" \
    CODEX_AUTO_CONTINUE=0 "$launcher" "$probe_dir" "$prompt" "$probe_run" \
    > "$probe_log" 2>&1; then
    probe_rc=0
  else
    probe_rc=$?
  fi
  answer=''
  if [[ -r $runs_dir/$probe_run.last.txt ]]; then
    answer=$(awk 'NR == 1 { print; exit }' "$runs_dir/$probe_run.last.txt")
  fi
  if (( probe_rc == 0 )) && [[ $answer == ok ]]; then
    printf 'probe %s: ok (run %s)\n' "$probe_route" "$probe_run"
    exit 0
  fi
  printf 'probe %s: refused (wrapper exit %s; answer %s)\n' \
    "$probe_route" "$probe_rc" "${answer:-missing}" >&2
  if [[ -s $probe_log ]]; then
    tail -n 40 -- "$probe_log" >&2
  fi
  if [[ -s $runs_dir/$probe_run.err ]]; then
    tail -n 40 -- "$runs_dir/$probe_run.err" >&2
  fi
  exit 2
fi

routes=()
if [[ -n $route_filter ]]; then
  routes=("$route_filter")
else
  routes=(luna sol deepseek-volker deepseek-github2)
fi

timeout 3 python3 - "$runs_dir" "$json" "$max_age_hours" "${routes[@]}" <<'PY'
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time


runs_dir = Path(sys.argv[1])
as_json = sys.argv[2] == "1"
max_age = float(sys.argv[3]) if sys.argv[3] else None
requested_routes = sys.argv[4:]
now_epoch = time.time()
now_utc = datetime.fromtimestamp(now_epoch, timezone.utc)
wall_deadline = time.monotonic() + 2.7
rollout_tail_bytes = 2 * 1024 * 1024
ignore_run = os.environ.get("CTL_LIMITS_IGNORE_RUN") or None


def configured_path(variable: str, default: str) -> Path:
    raw = os.environ.get(variable) or default
    raw = os.path.expandvars(os.path.expanduser(raw))
    return Path(raw)


def utc_text(epoch: float | int | None) -> str | None:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(float(epoch), timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except (OverflowError, TypeError, ValueError):
        return None


def epoch_value(value):
    if isinstance(value, bool):
        return None
    number = finite_number(value)
    if number is not None:
        # Rollouts normally carry seconds; tolerate a millisecond spelling.
        if number > 10_000_000_000:
            number /= 1000
        return number
    if isinstance(value, str):
        stripped = value.strip()
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", stripped):
            return epoch_value(float(stripped))
        try:
            parsed = datetime.fromisoformat(stripped.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return None
        return parsed.timestamp()
    return None


luna_home = configured_path(
    "CODEX_HOME_OVERRIDE",
    os.environ.get("CODEX_HOME_LUNA") or str(Path.home() / ".codex-github2"),
)
if "CODEX_HOME_OVERRIDE" not in os.environ:
    luna_home = configured_path("CODEX_HOME_LUNA", str(Path.home() / ".codex-github2"))

route_config = {
    "luna": ("luna", luna_home),
    "sol": (
        "sol/review",
        # IMPORTANT 5 (fresh review 2026-12-25): this default was `~/.codex`, the AUTHLESS log/data
        # home. The launcher (h-codex-job.sh:288) defaults the sol route to `~/.codex-github2`, and
        # the fail-loud guard REFUSES `~/.codex` outright -- so the limits reader attributed Sol
        # usage to a home that can no longer launch Sol. Keep this equal to the launcher's default.
        configured_path(
            "CODEX_HOME_OVERRIDE",
            os.environ.get("CODEX_HOME_REVIEW") or str(Path.home() / ".codex-github2"),
        )
        if "CODEX_HOME_OVERRIDE" in os.environ
        else configured_path("CODEX_HOME_REVIEW", str(Path.home() / ".codex-github2")),
    ),
    "deepseek-volker": (
        "deepseek-volker",
        configured_path(
            "CODEX_HOME_DEEPSEEK_VOLKER",
            str(Path.home() / ".codex-opendesign-volker"),
        ),
    ),
    "deepseek-github2": (
        "deepseek-github2",
        configured_path(
            "CODEX_HOME_DEEPSEEK_GITHUB2",
            str(Path.home() / ".codex-opendesign-github2"),
        ),
    ),
}


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def newest_run(route: str):
    candidates = []
    try:
        route_files = list(runs_dir.glob("*.route"))
    except OSError:
        route_files = []
    for path in route_files:
        if not path.is_file():
            continue
        if read_text(path).splitlines()[0:1] != [route]:
            continue
        run = path.name[: -len(".route")]
        if run == ignore_run:
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        candidates.append((mtime, run, path))
    if not candidates:
        return None
    return max(candidates, key=lambda entry: (entry[0], entry[1]))


def walk_rate_limits(value):
    if isinstance(value, dict):
        limit = value.get("rate_limits")
        if isinstance(limit, dict):
            return limit
        for child in value.values():
            found = walk_rate_limits(child)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = walk_rate_limits(child)
            if found is not None:
                return found
    return None


_session_roots = {}


def session_root(home: Path):
    key = os.fspath(home)
    if key not in _session_roots:
        try:
            _session_roots[key] = Path(os.path.realpath(home / "sessions"))
        except OSError:
            _session_roots[key] = None
    return _session_roots[key]


def regular_file(path: Path):
    try:
        mode = os.stat(path, follow_symlinks=False).st_mode
    except OSError:
        return False
    return stat.S_ISREG(mode)


def rollout_files(home: Path, thread: str):
    if not thread or not re.fullmatch(r"[A-Za-z0-9._-]+", thread):
        return []
    sessions = session_root(home)
    if sessions is None:
        return []
    found = []
    try:
        for root, _dirs, files in os.walk(sessions, followlinks=False):
            if time.monotonic() >= wall_deadline:
                return []
            for filename in files:
                # The run record carries the whole thread id. Match its exact
                # filename segment so thread "abc" cannot claim rollout xabc.
                if filename.startswith("rollout-") and filename.endswith(f"-{thread}.jsonl"):
                    path = Path(root) / filename
                    if not regular_file(path):
                        continue
                    try:
                        mtime = os.stat(path, follow_symlinks=False).st_mtime
                    except OSError:
                        continue
                    found.append((mtime, str(path), path))
    except OSError:
        return []
    return [entry[2] for entry in sorted(found)]


def newest_rate_limits(home: Path, thread: str):
    latest = None
    latest_path = None
    for path in rollout_files(home, thread):
        if time.monotonic() >= wall_deadline:
            return None, None
        try:
            with path.open("rb") as source:
                file_stat = os.fstat(source.fileno())
                if not stat.S_ISREG(file_stat.st_mode):
                    continue
                source.seek(max(0, file_stat.st_size - rollout_tail_bytes))
                data = source.read(rollout_tail_bytes)
        except OSError:
            continue
        for line in data.decode("utf-8", errors="replace").splitlines():
            if time.monotonic() >= wall_deadline:
                return None, None
            try:
                event = json.loads(line)
            except (TypeError, ValueError):
                continue
            limit = walk_rate_limits(event)
            if limit is not None:
                latest = limit
                latest_path = path
    return latest, latest_path


def window_fact(limit, key: str, minutes: int):
    item = limit.get(key) if isinstance(limit, dict) else None
    if isinstance(item, dict):
        configured_minutes = finite_number(item.get("window_minutes"))
        if configured_minutes is not None and configured_minutes != minutes:
            item = None
    if not isinstance(item, dict):
        item = None
        if isinstance(limit, dict):
            for candidate in (limit.get("primary"), limit.get("secondary")):
                candidate_minutes = (
                    finite_number(candidate.get("window_minutes"))
                    if isinstance(candidate, dict)
                    else None
                )
                if candidate_minutes == minutes:
                    item = candidate
                    break
    if not isinstance(item, dict):
        return {
            "used_percent": None,
            "resets_at": None,
            "resets_at_epoch": None,
            "renewed": None,
        }
    used = finite_number(item.get("used_percent"))
    reset_epoch = epoch_value(item.get("resets_at"))
    renewed = reset_epoch is not None and reset_epoch <= now_epoch
    result = {
        "used_percent": used,
        "resets_at": None if renewed else utc_text(reset_epoch),
        "resets_at_epoch": reset_epoch,
        "renewed": renewed,
    }
    if renewed:
        result["window"] = "window renewed: usage since then unknown"
    return result


def credits_fact(limit):
    credits = limit.get("credits") if isinstance(limit, dict) else None
    if not isinstance(credits, dict):
        return {"balance": None, "has_credits": None, "unlimited": None}
    balance = credits.get("balance")
    if isinstance(balance, bool):
        balance = None
    elif balance is not None and not isinstance(balance, (str, int, float)):
        balance = None
    if finite_number(balance) is None and not isinstance(balance, str):
        balance = None
    has_credits = credits.get("has_credits")
    if not isinstance(has_credits, bool):
        has_credits = None
    unlimited = credits.get("unlimited")
    if not isinstance(unlimited, bool):
        unlimited = None
    return {"balance": balance, "has_credits": has_credits, "unlimited": unlimited}


def od_state_path() -> Path:
    raw = os.environ.get("CONTROLLER_OD_STATE")
    if raw:
        path = Path(os.path.expandvars(os.path.expanduser(raw)))
    else:
        path = runs_dir / "opendesign-accounts.json"
    return path


od_state = {}
try:
    od_state = json.loads(od_state_path().read_text(encoding="utf-8"))
except (OSError, TypeError, ValueError):
    od_state = {}


def blocked_until(route: str):
    if route not in ("deepseek-volker", "deepseek-github2") or not isinstance(od_state, dict):
        return None
    account = route.removeprefix("deepseek-")
    entry = od_state.get(account)
    if not isinstance(entry, dict):
        return None
    epoch = epoch_value(entry.get("blocked_until_epoch"))
    if epoch is None or epoch <= 0:
        return None
    return {
        "blocked_until": utc_text(epoch),
        "blocked_until_epoch": epoch,
        "blocked": epoch > now_epoch,
    }


rows = []
for route in requested_routes:
    label, home = route_config[route]
    selected = newest_run(route)
    if selected is None:
        row = {
            "route": route,
            "label": label,
            "codex_home": str(home),
            "run": "unknown (no run recorded for this route)",
            "ended_at": None,
            "age_hours": None,
            "stale": None,
            "thread": None,
            "five_hour": window_fact(None, "primary", 300),
            "weekly": window_fact(None, "secondary", 10080),
            "credits": credits_fact(None),
            "plan": None,
            "rollout": None,
        }
        if route in ("deepseek-volker", "deepseek-github2"):
            row.update(blocked_until(route) or {"blocked_until": None, "blocked": None})
        rows.append(row)
        continue

    route_mtime, run, _route_path = selected
    del route_mtime
    done_path = runs_dir / f"{run}.done"
    ended_epoch = None
    try:
        ended_epoch = done_path.stat().st_mtime
    except OSError:
        pass
    age_hours = None if ended_epoch is None else max(0.0, (now_epoch - ended_epoch) / 3600)
    stale = None if age_hours is None or max_age is None else age_hours > max_age
    thread = read_text(runs_dir / f"{run}.thread").strip() or None
    limit, rollout = newest_rate_limits(home, thread or "")
    row = {
        "route": route,
        "label": label,
        "codex_home": str(home),
        "run": run,
        "ended_at": utc_text(ended_epoch),
        "age_hours": age_hours,
        "stale": stale,
        "thread": thread,
        "five_hour": window_fact(limit, "primary", 300),
        "weekly": window_fact(limit, "secondary", 10080),
        "credits": credits_fact(limit),
        "plan": limit.get("plan_type") if isinstance(limit, dict) and isinstance(limit.get("plan_type"), str) else None,
        "rollout": None if rollout is None else str(rollout),
    }
    if route in ("deepseek-volker", "deepseek-github2"):
        row.update(blocked_until(route) or {"blocked_until": None, "blocked": None})
    rows.append(row)

document = {
    "generated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
    "runs_dir": str(runs_dir),
    "routes": rows,
}


def plain_value(used, reset, renewed):
    if renewed:
        return "window renewed: usage since then unknown"
    if used is None:
        return "unknown"
    reset_text = reset or "unknown"
    return f"{used:.1f}% used; reset {reset_text}"


if as_json:
    print(json.dumps(document, indent=2, sort_keys=True, allow_nan=False))
else:
    for row in rows:
        print(f"{row['label']}:")
        print(f"  codex home: {row['codex_home']}")
        print(f"  run: {row['run']}")
        print(f"  ended: {row['ended_at'] or 'unknown'}")
        print(
            "  5h: "
            + plain_value(
                row["five_hour"]["used_percent"],
                row["five_hour"]["resets_at"],
                row["five_hour"]["renewed"],
            )
        )
        print(
            "  weekly: "
            + plain_value(
                row["weekly"]["used_percent"],
                row["weekly"]["resets_at"],
                row["weekly"]["renewed"],
            )
        )
        balance = row["credits"]["balance"]
        print(f"  credits: {'unknown' if balance is None else balance}")
        print(f"  plan: {row['plan'] or 'unknown'}")
        if "blocked_until" in row:
            print(f"  blocked until: {row['blocked_until'] or 'not blocked / unknown'}")
        if row["stale"]:
            print(f"  stale: older than {max_age:g} hours")
PY
report_rc=$?
if (( report_rc != 0 )); then
  echo "ctl-limits: report generation failed (exit $report_rc); treating limits as unknown" >&2
fi
# The reporting contract is deliberately informational and non-gating.
exit 0
