#!/usr/bin/env bash
# Prove that the CLI library suite rejects a disabled output-redaction guard.
# A rejection counts only when the unchanged copy passes the oracle test and the
# mutated copy fails that same test (pytest exit 1, no error). Anything else is
# an infrastructure failure (exit 2).
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python_bin="${CLI_EXTENDED_PYTHON:-python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
  echo "canary: no usable Python interpreter at $python_bin" >&2
  exit 2
fi

work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT
cp -a "$project_dir/src" "$project_dir/tests" "$project_dir/pyproject.toml" "$work_dir/"

oracle="tests/test_output.py::test_primary_json_and_json_mode_redact_nested_values"
oracle_re="${oracle//./\\.}"

# Runs the oracle test in the copy. Sets oracle_status; writes the output to $1 and shows it.
run_oracle() {
  oracle_status=0
  PYTHONUNBUFFERED=1 PYTHONPATH="$work_dir/src" PYTHONDONTWRITEBYTECODE=1 "$python_bin" \
    -m pytest "$work_dir/$oracle" -vv -x -rfE --color=no -p no:cacheprovider \
    --basetemp="$work_dir/pytest-tmp" >"$1" 2>&1 || oracle_status=$?
  cat "$1"
}

echo "canary: control run on the unchanged copy; it must pass"
run_oracle "$work_dir/control.log"
if [ "$oracle_status" -ne 0 ]; then
  echo "canary: control run failed (pytest exit $oracle_status); infrastructure failure, nothing was proven" >&2
  exit 2
fi
if ! grep -Eq '^(=+ )?1 passed([ ,]|$)' "$work_dir/control.log"; then
  echo "canary: the control run did not pass the oracle test (skipped, expected failure or not run); infrastructure failure, nothing was proven" >&2
  exit 2
fi

if ! "$python_bin" - "$work_dir/src/cli_extended/output.py" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text()
before = """                redact_value(value, ())
                if self.debug_raw
                else redact_value(value, self.secrets),"""
after = """                redact_value(value, ())
                if True
                else redact_value(value, self.secrets),"""
if before not in text:
    raise SystemExit("canary target moved; refusing to claim it was tested")
path.write_text(text.replace(before, after, 1))
PY
then
  exit 2
fi

echo "canary: the following test run is EXPECTED to fail"
run_oracle "$work_dir/mutated.log"
if [ "$oracle_status" -eq 0 ]; then
  echo "canary survived: JSON redaction test did not reject disabled redaction" >&2
  exit 1
fi
if [ "$oracle_status" -ne 1 ] \
  || ! grep -Eq "^FAILED [^ ]*${oracle_re}( |$)" "$work_dir/mutated.log" \
  || grep -q '^ERROR ' "$work_dir/mutated.log"; then
  echo "canary: the mutated run did not cleanly fail the oracle test (pytest exit $oracle_status); infrastructure failure, nothing was proven" >&2
  exit 2
fi
echo "canary rejected: JSON redaction test fails when its guard is disabled"
