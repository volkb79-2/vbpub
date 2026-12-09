"""``tools/canary-run.sh``: a rejection counts only when the mutated run fails the oracle.

The script is run for real (``bash``, the copy of ``src``/``tests`` and the mutation block). The
only fake is the interpreter: ``CLI_EXTENDED_PYTHON`` points at a bash stub that replays a
scripted pytest exit code and output, counting each oracle run it serves. Stub call 1 is the
control run on the unchanged copy, call 2 the mutated run (the mutation block itself is called
with ``-``, which the stub forwards to the real interpreter).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PACKAGE_ROOT / "tools" / "canary-run.sh"

STUB = """#!/usr/bin/env bash
if [ "$1" = "-" ]; then exec "$REAL_PYTHON" "$@"; fi
n=$(( $(cat "$STUB_DIR/count" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$STUB_DIR/count"
cat "$STUB_DIR/out.$n"
exit "$(cat "$STUB_DIR/rc.$n")"
"""

ORACLE = "tests/test_output.py::test_primary_json_and_json_mode_redact_nested_values"
FAILED_LINE = f"FAILED ../../tmp/x/{ORACLE} - AssertionError"
OTHER_FAILED_LINE = (
    "FAILED ../../tmp/x/tests/test_output.py::test_json_mode_keeps_secrets - AssertionError"
)


def _write_run(tmp_path: Path, number: int, returncode: int, output: str) -> None:
    (tmp_path / f"out.{number}").write_text(output, encoding="utf-8")
    (tmp_path / f"rc.{number}").write_text(f"{returncode}\n", encoding="utf-8")


def _run_script(tmp_path: Path) -> tuple[subprocess.CompletedProcess, int]:
    """Run the real canary script with the stub interpreter; return the result and stub calls."""
    stub = tmp_path / "python-stub"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    env = dict(os.environ)
    env.update({
        "CLI_EXTENDED_PYTHON": str(stub),
        "REAL_PYTHON": sys.executable,
        "STUB_DIR": str(tmp_path),
        "TMPDIR": str(tmp_path),
    })
    result = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=600,
    )
    counter = tmp_path / "count"
    calls = int(counter.read_text(encoding="utf-8").strip() or 0) if counter.exists() else 0
    return result, calls


@pytest.mark.parametrize(
    ("control_rc", "mutated_rc", "mutated_output", "expected_exit", "expected_calls", "message"),
    [
        # The control run must pass, else nothing is attempted and nothing is proven.
        (1, None, None, 2, 1, "control run failed"),
        (2, None, None, 2, 1, "control run failed"),
        (4, None, None, 2, 1, "control run failed"),
        # The mutated run: a pass is a survived canary, a clean oracle failure is a rejection.
        (0, 0, "1 passed\n", 1, 2, "canary survived"),
        (0, 1, FAILED_LINE + "\n", 0, 2, "canary rejected"),
        (0, 1, "1 passed\n", 2, 2, "did not cleanly fail the oracle test"),
        (0, 1, OTHER_FAILED_LINE + "\n", 2, 2, "did not cleanly fail the oracle test"),
        (
            0, 1, FAILED_LINE + "\nERROR at setup of another test\n",
            2, 2, "did not cleanly fail the oracle test",
        ),
        (0, 2, FAILED_LINE + "\n", 2, 2, "did not cleanly fail the oracle test"),
        (0, 4, FAILED_LINE + "\n", 2, 2, "did not cleanly fail the oracle test"),
        (0, 1, FAILED_LINE.replace("test_output.py", "test_outputXpy") + "\n", 2, 2, "did not cleanly fail the oracle test"),
    ],
)
def test_the_canary_only_counts_a_clean_failure_of_the_oracle_test(
    tmp_path, control_rc, mutated_rc, mutated_output, expected_exit, expected_calls, message,
):
    _write_run(tmp_path, 1, control_rc, "1 passed\n" if control_rc == 0 else "1 failed\n")
    if mutated_rc is not None:
        _write_run(tmp_path, 2, mutated_rc, mutated_output)
    result, calls = _run_script(tmp_path)
    assert result.returncode == expected_exit, result
    assert calls == expected_calls, (calls, result.stdout, result.stderr)
    stream = result.stdout if expected_exit == 0 else result.stderr
    assert message in stream
    if expected_exit != 0:
        assert "canary rejected" not in result.stdout


def test_a_clean_rejection_reports_it_on_stdout(tmp_path):
    _write_run(tmp_path, 1, 0, "1 passed\n")
    _write_run(tmp_path, 2, 1, FAILED_LINE + "\n")
    result, calls = _run_script(tmp_path)
    assert result.returncode == 0 and calls == 2
    assert "canary rejected" in result.stdout
    assert "control run on the unchanged copy" in result.stdout
    assert FAILED_LINE in result.stdout, "the oracle's output is shown, not swallowed"


@pytest.mark.parametrize(
    "control_output",
    [
        "1 skipped in 0.01s\n",
        "1 xfailed in 0.01s\n",
        "1 xpassed in 0.01s\n",
        "no tests ran in 0.01s\n",
    ],
)
def test_a_control_run_whose_oracle_test_did_not_pass_proves_nothing(tmp_path, control_output):
    _write_run(tmp_path, 1, 0, control_output)
    result, calls = _run_script(tmp_path)
    assert result.returncode == 2, result
    assert calls == 1, (calls, result.stdout, result.stderr)
    assert "did not pass" in result.stderr
    assert "canary rejected" not in result.stdout


def test_a_decorated_passing_control_summary_is_a_passing_control(tmp_path):
    _write_run(tmp_path, 1, 0, "===== 1 passed, 1 warning in 0.05s =====\n")
    _write_run(tmp_path, 2, 1, FAILED_LINE + "\n")
    result, calls = _run_script(tmp_path)
    assert result.returncode == 0, result
    assert calls == 2, (calls, result.stdout, result.stderr)
