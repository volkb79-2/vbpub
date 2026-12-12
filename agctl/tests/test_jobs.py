"""The job registry is a file: a second session sees the first session's events."""

from __future__ import annotations

import io
import json

from cli_extended import CliIdentity

from agctl.cli import build_cli


def _app():
    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _run(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    status = _app().run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_register_event_and_list_cross_a_session_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    status, stdout, stderr = _run(
        ["job", "register", "--id", "nightly", "--run", "gate-run-nightly", "--pane", "%87", "--json"]
    )
    assert status == 0 and stderr == ""
    record = json.loads(stdout)
    assert record["schema"] == "agctl-job/1"
    assert record["state"] == "registered"
    assert (tmp_path / "jobs" / "nightly.json").is_file()

    status, stdout, stderr = _run(
        ["job", "event", "--id", "nightly", "--state", "completed", "--exit-code", "0", "--json"]
    )
    assert status == 0 and stderr == ""
    assert json.loads(stdout)["state"] == "completed"

    status, stdout, stderr = _run(["job", "list", "--json"])
    assert status == 0 and stderr == ""
    listed = json.loads(stdout)
    assert listed["schema"] == "agctl-jobs/1"
    assert listed["jobs"][0]["id"] == "nightly"
    assert listed["jobs"][0]["state"] == "completed"


def test_subscribe_prints_the_producer_sessions_events_as_ndjson(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "j"])[0] == 0
    assert _run(["job", "event", "--id", "j", "--state", "started"])[0] == 0
    assert _run(["job", "event", "--id", "j", "--state", "completed"])[0] == 0

    status, stdout, stderr = _run(["job", "subscribe", "--id", "j"])
    assert status == 0 and stderr == ""
    events = [json.loads(line) for line in stdout.splitlines()]
    assert [event["state"] for event in events] == ["registered", "started", "completed"]
    assert all(event["schema"] == "agctl-job-event/1" for event in events)


def test_follow_returns_at_once_for_a_terminal_job_and_runs_the_hook(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    marker = tmp_path / "notified"
    assert _run(["job", "register", "--id", "fast"])[0] == 0
    assert _run(["job", "event", "--id", "fast", "--state", "failed", "--exit-code", "7"])[0] == 0

    status, stdout, stderr = _run(
        ["job", "subscribe", "--id", "fast", "--follow", "--wait", "5",
         "--on-complete", f"cat >> {marker}"]
    )
    assert status == 0 and stderr == ""
    assert json.loads(stdout.splitlines()[-1])["state"] == "failed"
    assert json.loads(marker.read_text(encoding="utf-8"))["job"] == "fast"


def test_follow_times_out_nonzero_when_no_terminal_event_arrives(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "slow"])[0] == 0

    status, _, stderr = _run(["job", "subscribe", "--id", "slow", "--follow", "--wait", "0.4"])
    assert status == 1
    assert "no terminal event" in stderr


def test_the_registry_refuses_duplicates_reopening_paths_and_unknown_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "dup"])[0] == 0
    status, _, stderr = _run(["job", "register", "--id", "dup"])
    assert status == 2 and "already registered" in stderr

    status, _, stderr = _run(["job", "register", "--id", "a/b"])
    assert status == 2 and "not a path" in stderr

    status, _, stderr = _run(["job", "event", "--id", "missing", "--state", "started"])
    assert status == 2 and "no registered job" in stderr

    assert _run(["job", "event", "--id", "dup", "--state", "completed"])[0] == 0
    status, _, stderr = _run(["job", "event", "--id", "dup", "--state", "started"])
    assert status == 2 and "already completed" in stderr

    status, _, stderr = _run(["job", "event", "--id", "dup", "--state", "exploded"])
    assert status == 2 and "unknown job state" in stderr


def test_follow_reads_a_half_written_non_ascii_line_exactly_once(tmp_path, monkeypatch):
    # A non-ASCII note makes a character offset differ from a byte offset, and a
    # reader that catches half a line used to skip it. This event log is appended
    # in two pieces on purpose.
    import threading
    import time

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "utf"])[0] == 0
    event_file = tmp_path / "jobs" / "utf.events.jsonl"
    line = ('{"schema":"agctl-job-event/1","id":"utf","state":"output",'
            '"at":"2026-12-11T23:00:00Z","note":"dash—here"}\n').encode("utf-8")
    first, rest = line[:len(line) // 2], line[len(line) // 2:]

    def append_rest():
        time.sleep(0.25)
        with open(event_file, "ab") as target:
            target.write(rest)

    with open(event_file, "ab") as target:
        target.write(first)
    appender = threading.Thread(target=append_rest)
    appender.start()

    status, stdout, stderr = _run(
        ["job", "subscribe", "--id", "utf", "--follow", "--wait", "2"]
    )
    appender.join()
    assert status == 1  # no terminal event in the window, but the line was read once
    events = [json.loads(row) for row in stdout.splitlines()]
    assert [event["state"] for event in events] == ["registered", "output"]
    assert events[1]["note"] == "dash—here"


def test_two_concurrent_registers_have_exactly_one_winner(tmp_path, monkeypatch):
    import threading

    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    outcomes = []

    def register():
        try:
            jobs.register(str(tmp_path), "race")
            outcomes.append("ok")
        except jobs.JobError as error:
            outcomes.append(str(error))

    threads = [threading.Thread(target=register) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes.count("ok") == 1
    assert any("already registered" in outcome for outcome in outcomes)
