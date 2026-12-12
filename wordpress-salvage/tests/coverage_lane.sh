#!/usr/bin/env bash
set -euo pipefail
# Assay R1 lane: whole-package line+branch coverage, INCLUDING the CLI child
# spawned by the contract tests. The child starts coverage via
# tests/_cov_site/sitecustomize.py + COVERAGE_PROCESS_START; the parent runs each
# pytest invocation. Both write parallel data files, combined once at the end.
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$project"
python=${COVERAGE_PYTHON:-}
if [[ -z $python ]]; then
  # The gate image's venv is the canonical interpreter; a developer checkout
  # without it falls back to the interpreter running this script.
  if [[ -x /opt/tester-venv/bin/python ]]; then python=/opt/tester-venv/bin/python; else python=python3; fi
fi
if [[ $python == */* ]]; then
  [[ -x $python ]] || { echo "coverage lane: no interpreter at $python (set COVERAGE_PYTHON)" >&2; exit 2; }
else
  command -v "$python" >/dev/null 2>&1 || { echo "coverage lane: $python is not on PATH (set COVERAGE_PYTHON)" >&2; exit 2; }
fi
# Each lane owns its OWN data-file prefix. The `tests` lane runs `pytest --cov` in
# this same project directory, so a shared `.coverage` basename let one lane's
# `combine()` read (or this lane's cleanup delete) the other's raw data — the
# R1 verdict could then describe another run's measurement. The final JSON is
# still the lane-declared artifact path at the project root.
mkdir -p "$project/.assay"
rm -f -- "$project/coverage.json"
rm -f -- "$project/.assay/.coverage-r1" "$project/.assay"/.coverage-r1.*
# The contract test child runs with cwd=<tmp_path>; without an ABSOLUTE data
# file every child would write its parallel data into a different temporary
# directory and combine would never see it.
export COVERAGE_FILE="$project/.assay/.coverage-r1"
export COVERAGE_RCFILE="$project/tests/coverage.rc"
export COVERAGE_PROCESS_START="$project/tests/coverage.rc"
# The hermetic lane uses libraries/cli-extended/src from the worktree; if this
# checkout is the vbpub monorepo, judge THAT source here too instead of the
# installed wheel, so R0 and R1 cannot describe different dependency code.
lib_src=$project/../libraries/cli-extended/src
[[ -d $lib_src ]] || lib_src=
export PYTHONPATH="$project/tests/_cov_site:$project/src${lib_src:+:$lib_src}${PYTHONPATH:+:$PYTHONPATH}"
"$python" -m coverage run -m pytest tests -q -rs
"$python" -m coverage combine
"$python" -m coverage json -o coverage.json
