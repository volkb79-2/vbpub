#!/usr/bin/env bash
# Live-fixture lane for the `wpfixture` gate lane (host mode, opt-in).
#
# INTERIM wiring. The target is dstdns's pattern: an `exec`-mode environment
# running this script (or pytest) inside a long-running `test-runner` ciu stack
# that joins the dynamic per-worktree network (`{{ deploy.network_name }}`), so
# `WPSFIXTURE_BASE_URL=http://wordpress:80` works by container DNS. This script
# does not start the stack: an ephemeral lane container gets no Docker socket, so
# bring-up stays an explicit operator step today:
#
#     cd <checkout>/wordpress-salvage
#     ciu up --dir tests/wpfixture --healthcheck     # publishes 127.0.0.1:18085
#     WPSFIXTURE_BASE_URL=http://127.0.0.1:18085 run-gate wpfixture
#     ciu down --dir tests/wpfixture
#
# This lane verifies the fixture is reachable (fail with a precise message, not
# a cascade of connection errors), runs the live tests, and reports the WXR
# export's digest so a deterministic re-run is comparable.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project=$(cd -- "$here/../.." && pwd -P)
base_url=${WPSFIXTURE_BASE_URL:-http://127.0.0.1:18085}
command=${1:-pytest}

say() { printf '[wpfixture-lane] %s\n' "$*"; }

require_fixture() {
  local status
  status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
    --max-time "${WPSFIXTURE_PROBE_SECONDS:-15}" "$base_url/" || true)
  if [[ $status != 2* ]]; then
    say "the WordPress fixture is not reachable at $base_url (HTTP ${status:-no response})."
    say "Start it first (it is NOT started by this lane):"
    say "  cd $project && ciu up --dir tests/wpfixture --healthcheck"
    exit 2
  fi
  say "fixture reachable at $base_url (HTTP $status)"
}

case $command in
  pytest)
    require_fixture
    shift || true
    cd "$project"
    exec "${WPSFIXTURE_PYTHON:-python3}" -m pytest tests -q -m wpfixture \
      -p no:cacheprovider "$@"
    ;;
  probe)
    require_fixture
    ;;
  export)
    require_fixture
    cd "$project"
    ./run.sh export
    ;;
  *)
    say "usage: lane.sh [pytest|probe|export]"
    exit 2
    ;;
esac
