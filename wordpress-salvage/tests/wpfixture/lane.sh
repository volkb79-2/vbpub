#!/usr/bin/env bash
# Live-fixture lane: run the live tests INSIDE the CIU-managed live runner.
#
# The runner (tests/runner/) joins the per-worktree bridge and reaches WordPress
# by the service alias `wordpress`; the fixture is started by an explicit
# `ciu up --deploy --healthcheck`, never by this lane (a lane has no Docker
# socket). `WPSFIXTURE_BASE_URL` comes from the rendered CIU global and is
# forwarded by the exec environment.
set -euo pipefail
: "${WPSFIXTURE_BASE_URL:?use the rendered CIU fixture origin}"

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project=$(cd -- "$here/../.." && pwd -P)
manifest=${WPSFIXTURE_EXPORT_MANIFEST:-$project/tests/wpfixture/out/manifest.json}
export_file=$project/tests/wpfixture/out/export.xml

test -s "$manifest" || { echo "[wpfixture-lane] missing export manifest: $manifest" >&2; exit 2; }
test -s "$export_file" || { echo "[wpfixture-lane] missing export: $export_file" >&2; exit 2; }
export WPSFIXTURE_EXPORT_MANIFEST=$manifest

printf '[wpfixture-lane] origin %s\n' "$WPSFIXTURE_BASE_URL"
cd "$project"
# The runner mounts the project read-only; the package is imported from this
# checkout, not installed into the image.
export PYTHONPATH="$project/src${PYTHONPATH:+:$PYTHONPATH}"
exec env PYTHONDONTWRITEBYTECODE=1 "${WPSFIXTURE_PYTHON:-/opt/tester-venv/bin/python}" -m pytest \
  tests/test_wpfixture_live.py -m wpfixture -q -rs -p no:cacheprovider "$@"
