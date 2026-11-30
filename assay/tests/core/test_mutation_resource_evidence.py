"""B111 measurement evidence: baseline setup/teardown forwarding (O9), the
resource sidecar and event-time readers, and the end-to-end candidate
evidence (O8).

B206 (assay 12): resource NUMBERS no longer come from Assay. The sidecar
keeps only the spawn time, the candidate's evidence is Assay's own clock
(phase and startup seconds) plus the cgprofile `profile`, and the first
failing test (B205). Nothing here asserts a duration or a sample count.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from conftest import GitRepo, make_lane, make_r2_judge

from assay import liveness, mutation, runner
from assay import observer_windows as ow
from assay.adapters.python import PythonAdapter
from assay.config import MutationConfig
from assay.errors import Outcome


def _write(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path


def _phase(nodeid: Any, when: str, duration: Any, pid: int = 100) -> dict[str, Any]:
    return {"event": "phase", "when": when, "nodeid": nodeid, "duration_s": duration, "t": 1.0, "pid": pid}


def _call(nodeid: Any, pid: int = 100) -> dict[str, Any]:
    return {
        "event": "test",
        "when": "call",
        "nodeid": nodeid,
        "outcome": "passed",
        "duration_s": 1.0,
        "t": 1.0,
        "pid": pid,
    }


# --------------------------------------------------------------------------
# O9: baseline phase durations
# --------------------------------------------------------------------------


def test_o9_setup_and_teardown_pair_positionally_in_the_owner_stream(tmp_path: Path) -> None:
    events = _write(
        tmp_path / "baseline.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 100},
            _phase("a", "setup", 0.1),  # a setup error: no call follows it
            _phase("a", "setup", 0.2),
            _call("a"),
            _phase("a", "teardown", 0.3),
            _phase("a", "teardown", 9.9),  # a second teardown is never paired
            _phase("a", "setup", 0.4),  # the duplicate run of the same nodeid
            _call("a"),
            _phase("a", "teardown", 0.5),
            _phase("b", "setup", True),
            _call("b"),
            _phase("b", "teardown", -1.0),
            _phase("c", "setup", 0.6),
            _call("c"),  # the final call has no teardown
            _phase("d", "setup", 10**400),
            _call("d"),
            _phase("zz", "teardown", 0.7),  # no call is waiting for it
            _phase("a", "other", 0.8),
            _phase(["unhashable"], "setup", 0.9),
            _call(["unhashable"]),
            {"event": "phase", "when": "setup", "duration_s": 5.0, "pid": 100},
            _phase("a", "setup", 8.0, pid=200),  # a foreign process
            _call("a", pid=200),
            _phase("a", "teardown", 8.5, pid=200),
        ],
    )
    assert liveness.baseline_phase_durations(events) == [
        {"setup_s": 0.2, "teardown_s": 0.3},
        {"setup_s": 0.4, "teardown_s": 0.5},
        {"setup_s": None, "teardown_s": None},
        {"setup_s": 0.6, "teardown_s": None},
        {"setup_s": None, "teardown_s": None},
        {"setup_s": None, "teardown_s": None},
    ]
    assert len(liveness.baseline_phase_durations(events)) == len(
        liveness.baseline_test_events(events)
    )


def test_o9_a_legacy_file_without_pids_keeps_the_merged_view(tmp_path: Path) -> None:
    events = _write(
        tmp_path / "legacy.ndjson",
        [
            {"event": "phase", "when": "setup", "nodeid": "a", "duration_s": 0.1},
            {"event": "test", "nodeid": "a", "outcome": "passed", "duration_s": 1.0},
            {"event": "phase", "when": "teardown", "nodeid": "a", "duration_s": 0.2},
        ],
    )
    assert liveness.baseline_phase_durations(events) == [{"setup_s": 0.1, "teardown_s": 0.2}]


def test_o9_a_missing_or_absent_events_file_has_no_rows(tmp_path: Path) -> None:
    assert liveness.baseline_phase_durations(None) == []
    assert liveness.baseline_phase_durations(tmp_path / "absent.ndjson") == []


def test_per_test_baseline_uses_the_last_duration_for_each_repeated_phase(
    tmp_path: Path,
) -> None:
    events = _write(
        tmp_path / "repeated-nodeid.ndjson",
        [
            {"event": "session_start", "pid": 100},
            _phase("same", "setup", 1.0),
            {**_call("same"), "duration_s": 2.0},
            _phase("same", "teardown", 3.0),
            _phase("same", "setup", 4.0),
            {**_call("same"), "duration_s": 5.0},
            _phase("same", "teardown", 6.0),
        ],
    )
    # Each phase uses the second occurrence; the two test runs are not added
    # together into a single, inflated per-test CPU baseline.
    assert liveness.baseline_per_test_seconds(events) == {"same": 15.0}


def test_per_test_baseline_skips_unusable_nodes_and_other_phase_kinds(
    tmp_path: Path,
) -> None:
    events = _write(
        tmp_path / "unusable-baseline-records.ndjson",
        [
            _phase("ignored", "other", 9.0),
            _phase(["unhashable"], "setup", 8.0),
            _call(["unhashable"]),
            _phase("kept", "setup", 1.0),
            _call("kept"),
            _phase("kept", "teardown", 3.0),
        ],
    )

    assert liveness.baseline_per_test_seconds(events) == {"kept": 5.0}


# --------------------------------------------------------------------------
# read_resource_sidecar / first_event_times
# --------------------------------------------------------------------------

_SIDECAR = {"format": 1, "spawned_at": 1790000000.5}


def test_read_resource_sidecar_is_none_unless_the_file_is_a_format_1_object(
    tmp_path: Path,
) -> None:
    events = tmp_path / "events.ndjson"
    sidecar = events.with_suffix(liveness.RESOURCE_SIDECAR_SUFFIX)
    assert liveness.read_resource_sidecar(events) is None  # absent
    for content in (b"\xff", b"[]", b'{"format": 2}', b"{not json"):
        sidecar.write_bytes(content)
        assert liveness.read_resource_sidecar(events) is None
    sidecar.write_text(json.dumps(_SIDECAR), encoding="utf-8")
    assert liveness.read_resource_sidecar(events) == _SIDECAR


def test_first_event_times_of_a_missing_file_is_none_none(tmp_path: Path) -> None:
    assert liveness.first_event_times(None) == (None, None)
    assert liveness.first_event_times(tmp_path / "absent.ndjson") == (None, None)


def test_first_event_times_uses_the_owners_first_test_record(tmp_path: Path) -> None:
    events = tmp_path / "events.ndjson"
    _write(
        events,
        [
            {"event": "session_start", "t": 5.0, "pid": 9},
            {"event": "test", "t": 6.0, "pid": 8, "nodeid": "foreign"},
            {"event": "test", "t": 7, "pid": 9, "nodeid": "owned"},
        ],
    )
    assert liveness.first_event_times(events) == (5.0, 7)


def test_first_event_times_without_a_test_record_is_start_only(tmp_path: Path) -> None:
    events = _write(
        tmp_path / "events.ndjson",
        [
            {"event": "session_start", "t": 5.0, "pid": 9},
            {"event": "phase", "when": "setup", "t": 6.0, "pid": 9},
        ],
    )
    assert liveness.first_event_times(events) == (5.0, None)


@pytest.mark.parametrize("raw", ["true", '"1"', "1e999", "null"])
def test_first_event_times_rejects_a_t_that_is_not_a_finite_number(
    tmp_path: Path, raw: str
) -> None:
    events = tmp_path / "events.ndjson"
    events.write_text(
        '{"event": "session_start", "t": %s, "pid": 9}\n'
        '{"event": "test", "t": %s, "pid": 9, "nodeid": "a"}\n' % (raw, raw),
        encoding="utf-8",
    )
    assert liveness.first_event_times(events) == (None, None)


# --------------------------------------------------------------------------
# _startup_seconds: the startup gaps are exact differences of recorded
# stamps (hand-written sidecar and events, no clock)
# --------------------------------------------------------------------------


def _startup_fixture(
    tmp_path: Path, *, sidecar: dict[str, Any] | None, events: list[dict[str, Any]] | None
) -> Path:
    events_path = tmp_path / "candidate.ndjson"
    if sidecar is not None:
        events_path.with_suffix(liveness.RESOURCE_SIDECAR_SUFFIX).write_text(
            json.dumps(sidecar), encoding="utf-8"
        )
    if events is not None:
        _write(events_path, events)
    return events_path


_STAMPED_EVENTS = [
    {"event": "session_start", "t": 100.25, "pid": 9},
    {"event": "test", "t": 101.5, "pid": 9, "nodeid": "a"},
]


def test_startup_seconds_are_the_stamp_differences(tmp_path: Path) -> None:
    path = _startup_fixture(tmp_path, sidecar={**_SIDECAR, "spawned_at": 100.0}, events=_STAMPED_EVENTS)
    assert mutation._startup_seconds(path) == {"to_session_start": 0.25, "to_first_test": 1.5}


@pytest.mark.parametrize(
    ("sidecar", "events"),
    [
        (None, _STAMPED_EVENTS),  # no sidecar: no spawn stamp
        ({**_SIDECAR, "spawned_at": 100.0}, None),  # no events file: no session or test stamp
        ({**_SIDECAR, "spawned_at": True}, _STAMPED_EVENTS),  # an ill-typed spawn stamp
    ],
)
def test_startup_seconds_are_none_when_an_operand_is_missing(
    tmp_path: Path, sidecar: dict[str, Any] | None, events: list[dict[str, Any]] | None
) -> None:
    startup = mutation._startup_seconds(
        _startup_fixture(tmp_path, sidecar=sidecar, events=events)
    )
    assert startup == {"to_session_start": None, "to_first_test": None}


def test_startup_seconds_refuse_a_negative_gap(tmp_path: Path) -> None:
    path = _startup_fixture(
        tmp_path, sidecar={**_SIDECAR, "spawned_at": 102.0}, events=_STAMPED_EVENTS
    )
    assert mutation._startup_seconds(path) == {"to_session_start": None, "to_first_test": None}


def test_the_sidecar_is_written_with_the_spawn_time_only(tmp_path: Path) -> None:
    """B206: the liveness monitor records no CPU, RSS or IO number."""
    runner_ = liveness.LivenessRunner(events_dir=tmp_path / "events", expect_next_event_within_s=30)
    completed = runner_(
        [sys.executable, "-c", "pass"], env=dict(os.environ), cwd=tmp_path, timeout=60
    )
    assert completed.returncode == 0
    sidecar = liveness.read_resource_sidecar(runner_._events_path_for_cwd(tmp_path))
    assert sidecar is not None
    assert set(sidecar) == {"format", "spawned_at"}


# --------------------------------------------------------------------------
# first_failing_test (B205)
# --------------------------------------------------------------------------


def _failed(nodeid: Any, pid: int | None = 9, outcome: str = "failed") -> dict[str, Any]:
    return {"event": "test", "when": "call", "nodeid": nodeid, "outcome": outcome,
            "duration_s": 1.0, "t": 1.0, "pid": pid}


def test_first_failing_test_is_the_first_failed_test_event_of_the_owner(tmp_path: Path) -> None:
    events = _write(
        tmp_path / "e.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed("foreign::t", pid=8),  # not the owner's stream
            _failed("ok::t", outcome="passed"),
            _failed("tests/a.py::test_first"),
            _failed("tests/a.py::test_second"),
        ],
    )
    assert liveness.first_failing_test(events) == "tests/a.py::test_first"


def test_first_failing_test_is_none_when_unknown(tmp_path: Path) -> None:
    assert liveness.first_failing_test(None) is None
    assert liveness.first_failing_test(tmp_path / "absent.ndjson") is None
    passed = _write(
        tmp_path / "p.ndjson",
        [{"event": "session_start", "t": 0.0, "pid": 9}, _failed("a::t", outcome="passed")],
    )
    assert liveness.first_failing_test(passed) is None
    nameless = _write(
        tmp_path / "n.ndjson",
        [{"event": "session_start", "t": 0.0, "pid": 9}, _failed(["a"]), _failed("")],
    )
    assert liveness.first_failing_test(nameless) is None
    # B578: a collection error writes no hook record at all.
    collected = _write(
        tmp_path / "c.ndjson",
        [{"event": "session_start", "t": 0.0, "pid": 9},
         {"event": "session_finish", "exitstatus": 2, "t": 2.0, "pid": 9}],
    )
    assert liveness.first_failing_test(collected) is None


def _failed_phase(nodeid: Any, when: str, pid: int = 9, outcome: str = "failed") -> dict[str, Any]:
    return {"event": "phase", "when": when, "nodeid": nodeid, "outcome": outcome,
            "duration_s": 1.0, "t": 1.0, "pid": pid}


def test_first_failing_test_names_a_setup_failure(tmp_path: Path) -> None:
    """B578: with `-x` the run stops on the first failed report of ANY phase.

    A fixture that raises in setup writes a `phase` record and (for the
    first item) no `test` record at all; reading only `test` records left the
    kill unnamed.
    """
    events = _write(
        tmp_path / "setup.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/a.py::test_breaks_in_fixture", "setup"),
            _failed_phase("tests/a.py::test_never_runs", "setup", outcome="skipped"),
        ],
    )
    assert liveness.first_failing_test(events) == "tests/a.py::test_breaks_in_fixture"


def test_first_failing_test_names_a_teardown_failure_after_a_passed_call(
    tmp_path: Path,
) -> None:
    events = _write(
        tmp_path / "teardown.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/a.py::test_passes_then_breaks", "setup", outcome="passed"),
            _failed("tests/a.py::test_passes_then_breaks", outcome="passed"),
            _failed_phase("tests/a.py::test_passes_then_breaks", "teardown"),
        ],
    )
    assert liveness.first_failing_test(events) == "tests/a.py::test_passes_then_breaks"


def test_first_failing_test_is_the_first_failed_record_in_stream_order(
    tmp_path: Path,
) -> None:
    call_first = _write(
        tmp_path / "call-first.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed("tests/a.py::test_call_fails"),
            _failed_phase("tests/b.py::test_setup_fails", "setup"),
        ],
    )
    phase_first = _write(
        tmp_path / "phase-first.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/b.py::test_setup_fails", "setup"),
            _failed("tests/a.py::test_call_fails"),
        ],
    )
    assert liveness.first_failing_test(call_first) == "tests/a.py::test_call_fails"
    assert liveness.first_failing_test(phase_first) == "tests/b.py::test_setup_fails"


def test_first_failing_test_does_not_name_passed_or_skipped_phase_records(
    tmp_path: Path,
) -> None:
    events = _write(
        tmp_path / "not-failed.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/a.py::test_one", "setup", outcome="passed"),
            _failed_phase("tests/a.py::test_one", "teardown", outcome="skipped"),
            _failed_phase("tests/a.py::test_two", "setup", outcome="passed"),
            _failed("tests/a.py::test_two", outcome="passed"),
        ],
    )
    assert liveness.first_failing_test(events) is None


def test_first_failing_test_ignores_a_foreign_pid_phase_with_no_test_record(
    tmp_path: Path,
) -> None:
    """B578 nested-process guard: with no `test` record `_owner_stream`
    cannot apply its `test`-record pid rule and returns the merged stream, so
    a foreign producer's failed `phase` record must be filtered here."""
    events = _write(
        tmp_path / "foreign.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/foreign.py::test_setup", "setup", pid=8),
            _failed_phase("tests/mine.py::test_setup", "setup"),
        ],
    )
    assert liveness.first_failing_test(events) == "tests/mine.py::test_setup"
    unstamped = _write(
        tmp_path / "unstamped.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/a.py::test_setup", "setup", pid=None),
            _failed_phase("tests/a.py::test_setup", "setup", pid=8),
        ],
    )
    assert liveness.first_failing_test(unstamped) == "tests/a.py::test_setup"
    foreign_only = _write(
        tmp_path / "foreign-only.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/foreign.py::test_setup", "setup", pid=8),
        ],
    )
    assert liveness.first_failing_test(foreign_only) is None


def test_first_failing_test_names_the_relayed_twin_of_a_worker_setup_failure(
    tmp_path: Path,
) -> None:
    """B622: the xdist shape with NO `test` record at all.

    The owner (pid 9) wrote `session_start`; a worker (pid 8) wrote the failed
    `setup` phase record and the controller RELAYED it as its own report
    stamped with the owner pid. Because no `test` record exists,
    `_owner_stream` cannot establish the owner from `test` records and returns
    the merged stream, so the pid rule inside `first_failing_test` decides: the
    worker's record is ignored and the controller's relayed twin is named.

    The two records carry different node ids here (a relayed nested-process
    report can name a different node from the worker's own record), so the
    assertion can tell the relayed record from the worker record; in a real
    xdist run the ids coincide and the pid decides alone.
    """
    events = _write(
        tmp_path / "relayed.ndjson",
        [
            {"event": "session_start", "t": 0.0, "pid": 9},
            _failed_phase("tests/worker.py::test_setup", "setup", pid=8),
            _failed_phase("tests/relayed.py::test_setup", "setup", pid=9),
        ],
    )
    assert liveness.first_failing_test(events) == "tests/relayed.py::test_setup"
    # Not merely "a name came back": the worker's own record is what the
    # merged (unstamped) view would have named first.
    assert liveness.first_failing_test(
        _write(
            tmp_path / "worker-first.ndjson",
            [
                {"event": "session_start", "t": 0.0, "pid": 9},
                _failed_phase("tests/worker.py::test_setup", "setup", pid=None),
                _failed_phase("tests/relayed.py::test_setup", "setup", pid=9),
            ],
        )
    ) == "tests/worker.py::test_setup"


def _timeout_message(argv: list[str], cwd: Path, expired: Any) -> str:
    """(B630) Name what ran and print the child's output as text."""

    def readable(output: bytes | str | None) -> str:
        if output is None:
            return "<none>"
        if isinstance(output, bytes):
            return output.decode("utf-8", errors="replace")
        return output

    return (
        f"the real pytest child for B578 did not finish within {expired.timeout}s; "
        f"argv={argv!r} cwd={cwd}\n"
        f"stdout:\n{readable(expired.stdout)}\nstderr:\n{readable(expired.stderr)}"
    )


def test_the_real_child_timeout_message_names_argv_and_readable_output(
    tmp_path: Path,
) -> None:
    import subprocess as _subprocess

    expired = _subprocess.TimeoutExpired(["py"], 120, output=b"partial \xc3\xa9")
    message = _timeout_message(["py", "-m", "pytest"], tmp_path, expired)
    assert "argv=['py', '-m', 'pytest']" in message
    assert f"cwd={tmp_path}" in message
    assert "stdout:\npartial é\n" in message
    assert message.endswith("stderr:\n<none>")


def _real_child_env(
    base: Mapping[str, str], liveness_dir: Path, events_path: Path
) -> dict[str, str]:
    """(B630, B644) Build the real pytest child's environment from ``base``."""
    child_env = {
        name: value for name, value in base.items() if not name.startswith("PYTEST_")
    }
    # (B630) Only the plugins named with `-p` are loaded.
    child_env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    child_env[liveness.ASSAY_LIVENESS_EVENTS_ENV] = str(events_path)
    child_env.pop(liveness.ASSAY_LIVENESS_EXIT_ENV, None)
    # (B644) The child needs only the plugin directory; no path is inherited.
    child_env["PYTHONPATH"] = str(liveness_dir)
    return child_env


def test_the_real_child_environment_drops_pytest_names_and_the_inherited_path(
    tmp_path: Path,
) -> None:
    base = {
        "PATH": "/usr/bin",
        "PYTEST_ADDOPTS": "-x",
        "PYTEST_SOME_LATER_NAME": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "",
        "PYTHONPATH": "/inherited",
        liveness.ASSAY_LIVENESS_EVENTS_ENV: "/inherited/events",
        liveness.ASSAY_LIVENESS_EXIT_ENV: "/inherited/exit",
    }
    liveness_dir = tmp_path / "liveness"
    events_path = tmp_path / "events.ndjson"

    assert _real_child_env(base, liveness_dir, events_path) == {
        "PATH": "/usr/bin",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        liveness.ASSAY_LIVENESS_EVENTS_ENV: str(events_path),
        "PYTHONPATH": str(liveness_dir),
    }


def _run_real_child(argv: list[str], cwd: Path, env: dict[str, str]) -> Any:
    """(B630, B644) Run the child with a bound; a timeout fails readably."""
    import subprocess as _subprocess

    try:
        return _subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except _subprocess.TimeoutExpired as expired:
        raise AssertionError(_timeout_message(argv, cwd, expired)) from expired


def test_the_real_child_runs_in_the_given_directory_with_the_given_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess as _subprocess

    calls: list[tuple[list[str], dict[str, Any]]] = []
    finished = object()

    def record(argv: list[str], **kwargs: Any) -> Any:
        calls.append((argv, kwargs))
        return finished

    monkeypatch.setattr(_subprocess, "run", record)
    env = {"ONLY": "this"}

    assert _run_real_child(["py", "-m", "pytest"], tmp_path, env) is finished

    [(argv, kwargs)] = calls
    assert argv == ["py", "-m", "pytest"]
    assert kwargs["cwd"] == tmp_path
    assert kwargs["env"] == {"ONLY": "this"}


def test_a_real_child_timeout_fails_with_the_readable_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess as _subprocess

    def never_finishes(argv: list[str], **kwargs: Any) -> Any:
        raise _subprocess.TimeoutExpired(argv, kwargs["timeout"], output=b"partial")

    monkeypatch.setattr(_subprocess, "run", never_finishes)

    with pytest.raises(AssertionError) as caught:
        _run_real_child(["py", "-m", "pytest"], tmp_path, {})

    message = str(caught.value)
    assert "did not finish within 120s" in message
    assert "argv=['py', '-m', 'pytest']" in message
    assert f"cwd={tmp_path}" in message
    assert "stdout:\npartial\n" in message


def test_first_failing_test_names_a_setup_failure_of_a_real_pytest_run(
    tmp_path: Path,
) -> None:
    """B578 real behaviour: a real pytest process under the real materialized
    plugin, whose ONLY failure is a fixture raising in setup, exits 1 and its
    events file names that test."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "test_sample.py").write_text(
        "import pytest\n\n"
        "@pytest.fixture\ndef broken():\n"
        "    raise RuntimeError('fixture setup failure')\n\n"
        "def test_needs_broken_fixture(broken):\n"
        "    assert True\n\n"
        "def test_would_pass():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    # B621: pin config discovery to THIS temporary project, so an ambient
    # pytest configuration (a parent `pytest.ini`/`tox.ini`/`pyproject.toml`
    # section with `addopts` or a `testpaths`) cannot change what the child
    # collects or how it reports.
    (project / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    liveness_dir = tmp_path / "liveness"
    plugin_path = liveness.materialize_liveness_plugin(liveness_dir)
    assert plugin_path.is_file()
    events_path = tmp_path / "events.ndjson"
    child_env = _real_child_env(os.environ, liveness_dir, events_path)
    argv = [
        sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:pytest_cov",
        "-p", liveness.LIVENESS_PLUGIN_MODULE_NAME,
        "-c", str(project / "pytest.ini"), "--rootdir", str(project),
        str(project / "test_sample.py"),
    ]
    result = _run_real_child(argv, project, child_env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert liveness.first_failing_test(events_path) == "test_sample.py::test_needs_broken_fixture"


# --------------------------------------------------------------------------
# O8: end-to-end candidate resource evidence on a real liveness R2 lane
# --------------------------------------------------------------------------


def _seed_two_candidate_lane(repo: GitRepo) -> tuple[str, str]:
    repo.write(".gitignore", "__pycache__/\n.pytest_cache/\n")
    repo.write("src/mod.py", "def flag(value):\n    return value >= 0\n")
    repo.write(
        "tests/test_behavior.py",
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))\n"
        "from mod import flag\n\n"
        "def test_behavior():\n"
        "    assert flag(1)\n"
        "    assert not flag(0)\n"
        "    assert flag(9)\n"
        "    assert not flag(10)\n",
    )
    base = repo.commit_all("seed test project")
    repo.write("src/mod.py", "def flag(value):\n    return value > 0 and value < 10\n")
    return base, repo.commit_all("two compare-swap mutation sites")


def test_candidate_event_carries_a_profile_and_no_assay_measured_numbers(
    git_repo: GitRepo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ASSAY_RESOURCE_OBSERVER_SOCKET", raising=False)
    base, head = _seed_two_candidate_lane(git_repo)
    lane = make_lane(
        rigor=("R0", "R2"),
        argv=(sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"),
        judge=make_r2_judge(
            source_root_paths=(git_repo.path / "src",),
            base=base,
            mutation=MutationConfig(
                jobs=1,
                max_mutants=10,
                operators=("python:compare-swap",),
                liveness="true",
            ),
        ),
        budget="2m",
        budget_seconds=120,
    )
    state_dir = tmp_path / "state"
    progress = tmp_path / "progress.jsonl"
    constructed: list[dict[str, Any]] = []

    class SpyRunner(liveness.LivenessRunner):
        def __init__(self, **kwargs: Any) -> None:
            constructed.append(kwargs)
            super().__init__(**kwargs)

    monkeypatch.setattr(liveness, "LivenessRunner", SpyRunner)

    def judge_lane(**extra: Any):
        return runner.run_lane(
            lane,
            commit=head,
            repo=git_repo.path,
            project_root=git_repo.path,
            adapter=PythonAdapter(),
            assay_version="0.1.0",
            resume=True,
            state_dir=state_dir,
            **extra,
        )

    verdict = judge_lane(progress_artifact=progress)
    assert verdict.outcome is Outcome.PASS
    assert constructed and all("sampler" not in kwargs for kwargs in constructed)

    events = [
        json.loads(line)
        for line in progress.read_text(encoding="utf-8").splitlines()
        if json.loads(line)["event"] == "candidate"
    ]
    records = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(state_dir.glob("*.json"))
    ]
    assert len(events) == 2
    assert len(records) == len(events)
    keys = ("phase_seconds", "startup_seconds")
    removed = {"cpu_seconds", "peak_rss_bytes", "write_bytes", "judge_rss_bytes", "resources"}
    for event in events:
        assert set(keys) <= set(event)
        assert not removed & set(event)  # hard cut: no old key, no alias
        profile = event["profile"]
        ow.validate_profile(profile)
        # No observer: an explicit NO_MEASUREMENT, every metric null.
        assert (profile["status"], profile["reason"]) == ("NO_MEASUREMENT", "OBSERVER_UNAVAILABLE")
        assert all(value is None for value in profile["metrics"].values())
        assert profile["wall_seconds"] == event["elapsed_seconds"]  # Assay's own clock
        assert event["worker_count"] == 1
        assert event["first_failing_test"] == "tests/test_behavior.py::test_behavior"
        phases = event["phase_seconds"]
        assert set(phases) == {"materialize", "command", "integrity", "teardown"}
        assert all(isinstance(value, float) and value >= 0 for value in phases.values())
        startup = event["startup_seconds"]
        assert set(startup) == {"to_session_start", "to_first_test"}
        assert all(
            value is None or isinstance(value, float) for value in startup.values()
        )
    records_by_id = {record["candidate_id"]: record for record in records}
    for event in events:
        record = records_by_id[event["candidate_id"]]
        assert record["resources"] == {key: event[key] for key in keys}
        assert record["profile"] == event["profile"]
        assert record["worker_count"] == 1
        assert record["first_failing_test"] == event["first_failing_test"]
    # One resource-profile/1 line per candidate, next to the progress stream.
    profile_lines = [
        json.loads(line)
        for line in (tmp_path / "progress.profile.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert sorted(line["subject"]["id"] for line in profile_lines) == sorted(
        event["candidate_id"] for event in events
    )
    assert [line for line in profile_lines if line["status"] != "NO_MEASUREMENT"] == []
    document = verdict.to_dict()
    r2 = document["judgment"]["r2"]
    assert r2["jobs"] == 1 and r2["worker_counts"] == {"1": 2}
    assert r2["profile"]["status_counts"] == {"MEASURED": 0, "PARTIAL": 0, "NO_MEASUREMENT": 2}
    assert r2["profile"]["reason_counts"] == {"OBSERVER_UNAVAILABLE": 2}
    killed = [item for claim in document["claims"] if claim.get("mutation")
              for item in claim["mutation"]["killed"]]
    assert {item["first_failing_test"] for item in killed} == {
        "tests/test_behavior.py::test_behavior"
    }

    # A resumed run reuses the state records (the loader accepts `resources`)
    # and classifies identically.
    resumed_progress = tmp_path / "resumed.jsonl"
    resumed = judge_lane(progress_artifact=resumed_progress)
    assert resumed.outcome is Outcome.PASS
    assert resumed.to_dict()["claims"] == verdict.to_dict()["claims"]
    resumed_events = [
        json.loads(line)
        for line in resumed_progress.read_text(encoding="utf-8").splitlines()
    ]
    resume = [event for event in resumed_events if event["event"] == "resume"]
    assert [(event["resumed_total"], event["rejected_total"]) for event in resume] == [
        (2, 0)
    ]
    assert [event for event in resumed_events if event["event"] == "candidate"] == []
