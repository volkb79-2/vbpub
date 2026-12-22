"""The host-sat-queue results ledger must carry the exit code its verdict came with.

Two defects measured on current origin/main (2026-12-22):

* `run_one` read only `result.json`'s `"verdict"`. A record that says `verdict: PASS` with
  `exit_code: 1` was therefore stored as a clean PASS, and the ledger had no `exit_code`
  column that could contradict it later.
* `record()` wrote eight tab-separated fields, none of them the exit code.

The subject is the REAL queue script (sourced with a throwaway `CONTROLLER_HOME`), driven
through a body script written to disk: a fixture that reimplements `record()` cannot witness
what `record()` writes, and inline `$'\\t'` quoting is not the behaviour under test.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

QUEUE = Path(__file__).resolve().parents[1] / "runner" / "host-sat-queue.sh"
HEADER = ["utc", "host", "lane", "commit", "run_name", "verdict", "seconds", "log", "exit_code"]
HOSTS = {"hosts": {"runner-a": {"queue_lanes": ["fake/project|suite"]}}}


def run_body(tmp_path: Path, body: str, *args: str, **env_extra: str) -> subprocess.CompletedProcess:
    """Source the queue script, then run `body` with the queue path as $1 and `args` after it."""
    home = tmp_path / "controller"
    (home / "logs" / "host-sat-queue" / "runs").mkdir(parents=True, exist_ok=True)
    (home / "hosts.local.json").write_text(json.dumps(HOSTS) + "\n")
    body_path = tmp_path / "body.sh"
    body_path.write_text('source "$1"\nshift\n' + body)
    env = {**os.environ, "CONTROLLER_HOME": str(home), "PY": "python3", **env_extra}
    return subprocess.run(["bash", str(body_path), str(QUEUE), *args], env=env,
                          capture_output=True, text=True, timeout=120)


def test_the_ledger_row_carries_the_exit_code_beside_its_verdict(tmp_path):
    """One row, nine fields, exit code in the column the shipped header names.

    A `record()` whose printf format names eight fields prints a ninth argument on a
    SECOND line (printf repeats its format), so a reader sees a header, a short row, and
    a stray value bound to nothing: the row cannot be read back as one record.
    """
    proc = run_body(tmp_path, """
HOST=runner-a
check_ok() { return 0; }
run_one() {
  LAST_VERDICT=INFRA
  record "$(now)" "$HOST" fake/project:suite deadbeef sat-fake PASS 3 fake.log 0
}
sleep() { exit 0; }
loop runner-a
""", HOST_SAT_MAX_CONSEC_INFRA="9")
    assert proc.returncode == 0, proc.stderr
    rows = (tmp_path / "controller" / "logs" / "host-sat-results.tsv").read_text().splitlines()
    assert len(rows) == 2, f"one header plus exactly one row, got {rows!r}"
    assert rows[0].split("\t") == HEADER
    fields = rows[1].split("\t")
    assert len(fields) == len(HEADER), f"a row is one whole record, got {fields!r}"
    assert fields[2] == "fake/project:suite" and fields[3] == "deadbeef" and fields[4] == "sat-fake"
    assert fields[5] == "PASS" and fields[6] == "3" and fields[7] == "fake.log" and fields[8] == "0"


def test_a_pass_with_a_nonzero_exit_code_is_never_recorded_as_a_pass(tmp_path):
    """The defect itself: `verdict: PASS` with `exit_code: 1` must not come out as a pass.

    The verdict is what the lane printed; the exit code is what the runner returned. When
    they disagree, neither can be certified, so the row must not read as a clean PASS —
    and the exit code must travel beside it so a reader can see why.
    """
    result = tmp_path / "result.json"
    result.write_text(json.dumps({"lane": "suite", "verdict": "PASS", "exit_code": 1}) + "\n")
    proc = run_body(tmp_path, """
HOST=runner-a
IFS=$'\\t' read -r verdict exit_code <<<"$(result_verdict "$1")"
printf 'VERDICT=%s EXIT=%s\\n' "$verdict" "$exit_code"
""", str(result))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "VERDICT=INFRA:PASS_EXIT_MISMATCH EXIT=1", proc.stdout


def test_a_clean_pass_and_a_missing_record_still_read_as_they_always_did(tmp_path):
    """The refusal above must not swallow the ordinary states.

    An exit code of 0 is a real PASS, and a run with no `result.json` at all is UNKNOWN.
    A refusal that also fires on the healthy case gets switched off, and then it protects
    nothing.
    """
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps({"lane": "suite", "verdict": "PASS", "exit_code": 0}) + "\n")
    absent = tmp_path / "absent.json"
    proc = run_body(tmp_path, """
HOST=runner-a
for record_file in "$@"; do
  IFS=$'\\t' read -r verdict exit_code <<<"$(result_verdict "$record_file")"
  printf '%s|%s\\n' "$verdict" "$exit_code"
done
""", str(clean), str(absent))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["PASS|0", "INFRA:UNKNOWN|-"]
