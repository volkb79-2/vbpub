#!/usr/bin/env bash
# Live-fixture lane for the `wpfixture` gate lane (host mode, opt-in).
#
# WHAT IT DOES NOT DO: it does not start or stop the WordPress stack. run-gate
# gives an ephemeral lane container no Docker socket, and a lane's `network`
# may only be "none" or "default" (run_gate.py `_validate_network`), so a
# container lane can neither bring the stack up nor reach its loopback port.
# The stack is therefore a separate, explicit step owned by the operator:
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
