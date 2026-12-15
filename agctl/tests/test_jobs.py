"""The job registry is a file: a second session sees the first session's events."""

from __future__ import annotations

import io
import json

import pytest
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
        ["job", "register", "--id", "nightly", "--owner", "vbpub-main-controller",
         "--run", "gate-run-nightly", "--pane", "%87", "--json"]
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
    assert _run(["job", "register", "--id", "j", "--owner", "ctl"])[0] == 0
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
    assert _run(["job", "register", "--id", "fast", "--owner", "ctl"])[0] == 0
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
    assert _run(["job", "register", "--id", "slow", "--owner", "ctl"])[0] == 0

    status, _, stderr = _run(["job", "subscribe", "--id", "slow", "--follow", "--wait", "0.4"])
    assert status == 1
    assert "no terminal event" in stderr


def test_the_registry_refuses_duplicates_reopening_paths_and_unknown_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "dup", "--owner", "ctl"])[0] == 0
    status, _, stderr = _run(["job", "register", "--id", "dup", "--owner", "ctl"])
    assert status == 2 and "already registered" in stderr

    status, _, stderr = _run(["job", "register", "--id", "a/b", "--owner", "ctl"])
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
    assert _run(["job", "register", "--id", "utf", "--owner", "ctl"])[0] == 0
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
            jobs.register(str(tmp_path), "race", owner="ctl")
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


def test_an_empty_registry_lists_as_empty_rather_than_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, stdout, stderr = _run(["job", "list"])

    assert status == 0 and stderr == ""
    assert stdout == "no registered jobs\n"


def test_a_corrupt_record_is_reported_unreadable_and_hides_no_other_job(tmp_path, monkeypatch):
    # The plan's own requirement: the caller reports the corrupt file separately
    # instead of silently dropping it. Both the JobError ("cannot read") and the
    # unreadable row are part of that contract.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "good", "--owner", "ctl"])[0] == 0
    (tmp_path / "jobs" / "bad.json").write_text("{not json", encoding="utf-8")

    status, stdout, stderr = _run(["job", "list", "--json"])
    assert status == 0 and stderr == ""
    jobs_out = json.loads(stdout)["jobs"]
    by_id = {row["id"]: row for row in jobs_out}
    assert by_id["good"]["state"] == "registered"
    assert by_id["bad"] == {
        "schema": "agctl-job/1",
        "id": "bad",
        "state": "unreadable",
        "path": str(tmp_path / "jobs" / "bad.json"),
    }


def test_a_corrupt_record_refuses_a_state_change_with_its_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    (tmp_path / "jobs").mkdir(parents=True)
    (tmp_path / "jobs" / "broken.json").write_text("{not json", encoding="utf-8")

    status, _, stderr = _run(["job", "event", "--id", "broken", "--state", "started"])
    assert status == 2
    assert "cannot read" in stderr


def test_registering_with_a_note_carries_it_into_the_first_event(tmp_path, monkeypatch):
    from agctl import jobs

    record = jobs.register(str(tmp_path), "noted", owner="ctl", note="started by the controller")
    events = jobs.read_events(str(tmp_path), "noted")

    assert record["note"] == "started by the controller"
    assert events == [
        {
            "schema": "agctl-job-event/1",
            "id": "noted",
            "state": "registered",
            "at": record["created"],
            "note": "started by the controller",
            "seq": 0,
        }
    ]


def test_a_state_change_note_is_kept_on_the_record(tmp_path, monkeypatch):
    from agctl import jobs

    jobs.register(str(tmp_path), "noted", owner="ctl")
    record = jobs.emit(str(tmp_path), "noted", "failed", note="gate said no")

    assert record["state"] == "failed"
    assert record["note"] == "gate said no"


def test_a_failed_record_write_removes_its_temp_file(tmp_path, monkeypatch):
    # The atomic replace is the only thing that publishes a record; when it fails
    # the partial temp must not be left behind for the next writer to trip over.
    import os

    from agctl import jobs

    monkeypatch.setattr(jobs.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("disk full")))

    with pytest.raises(OSError, match="disk full"):
        jobs._write_record(tmp_path / "jobs" / "x.json", {"id": "x"})

    leftovers = [name for name in os.listdir(tmp_path / "jobs") if name.endswith(".tmp")]
    assert leftovers == []


def test_a_failed_record_write_tolerates_a_temp_file_someone_else_removed(tmp_path, monkeypatch):
    # Same failure, but a concurrent cleaner got there first: the except must not
    # turn a missing temp into a second, unrelated exception.
    import os

    from agctl import jobs

    def replace_then_vanish(source, target):
        os.unlink(source)
        raise OSError("rename failed")

    monkeypatch.setattr(jobs.os, "replace", replace_then_vanish)

    with pytest.raises(OSError, match="rename failed"):
        jobs._write_record(tmp_path / "jobs" / "y.json", {"id": "y"})


def test_replaying_an_event_log_skips_blank_and_malformed_lines(tmp_path, monkeypatch):
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    assert _run(["job", "register", "--id", "messy", "--owner", "ctl"])[0] == 0
    event_file = tmp_path / "jobs" / "messy.events.jsonl"
    with open(event_file, "a", encoding="utf-8") as target:
        target.write("\n   \n{not json\n")

    events = jobs.read_events(str(tmp_path), "messy")

    assert [event["state"] for event in events] == ["registered"]


def test_replaying_an_absent_event_log_yields_no_events_rather_than_an_error(tmp_path, monkeypatch):
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    assert _run(["job", "register", "--id", "quiet", "--owner", "ctl"])[0] == 0
    (tmp_path / "jobs" / "quiet.events.jsonl").unlink()

    assert jobs.read_events(str(tmp_path), "quiet") == []


def test_follow_reports_only_complete_lines_and_skips_junk_while_it_waits(tmp_path, monkeypatch):
    from agctl import jobs

    # A waiting reader sees the log grow; blank and malformed lines must not
    # become events, and a missing log must not raise.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    assert _run(["job", "register", "--id", "growing", "--owner", "ctl"])[0] == 0
    event_file = tmp_path / "jobs" / "growing.events.jsonl"
    with open(event_file, "a", encoding="utf-8") as target:
        target.write("\n   \n{not json\n")

    seen, terminal = jobs.follow(str(tmp_path), "growing", wait_seconds=0.2, poll_seconds=0.05)

    assert [event["state"] for event in seen] == ["registered"]
    assert terminal is False


def test_follow_on_a_log_that_never_appears_ends_at_its_deadline(tmp_path, monkeypatch):
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    assert _run(["job", "register", "--id", "quiet", "--owner", "ctl"])[0] == 0
    (tmp_path / "jobs" / "quiet.events.jsonl").unlink()

    seen, terminal = jobs.follow(str(tmp_path), "quiet", wait_seconds=0.2, poll_seconds=0.05)

    assert seen == [] and terminal is False


def test_follow_flags_a_terminal_event_and_keeps_reading_what_follows_it(tmp_path, monkeypatch):
    # A producer may append past its own terminal event (a supervisor noting why).
    # The reader must return the terminal flag from THAT line while still handing
    # back the later lines, rather than truncating the log at the first one.
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "chatty", "--owner", "ctl"])[0] == 0
    event_file = tmp_path / "jobs" / "chatty.events.jsonl"
    with open(event_file, "a", encoding="utf-8") as target:
        target.write('{"schema":"agctl-job-event/1","id":"chatty","state":"completed","at":"2026-12-14T00:00:00Z"}\n')
        target.write('{"schema":"agctl-job-event/1","id":"chatty","state":"aborted","at":"2026-12-14T00:00:01Z"}\n')

    seen, terminal = jobs.follow(str(tmp_path), "chatty", wait_seconds=0.2, poll_seconds=0.05)

    assert [event["state"] for event in seen] == ["registered", "completed", "aborted"]
    assert terminal is True


def test_subscribe_json_and_follow_emit_one_payload(tmp_path, monkeypatch):
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["job", "register", "--id", "watched", "--owner", "ctl"])[0] == 0

    status, stdout, stderr = _run(
        ["job", "subscribe", "--id", "watched", "--follow", "--wait", "0.2", "--json"]
    )

    assert status == 1
    payload = json.loads(stdout)
    assert payload["schema"] == "agctl-job-events/1"
    assert [event["state"] for event in payload["events"]] == ["registered"]
    assert payload["terminal"] is False
    assert "no terminal event" in stderr


def test_subscribe_refuses_an_id_that_is_a_path(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, _, stderr = _run(["job", "subscribe", "--id", "a/b"])

    assert status == 2
    assert "not a path" in stderr


def test_the_human_list_names_the_owner_and_what_is_watched(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(
        ["job", "register", "--id", "nightly", "--owner", "vbpub-main-controller",
         "--watches", "gate-run-nightly", "--run", "gate-run-nightly"]
    )[0] == 0

    status, stdout, stderr = _run(["job", "list"])
    assert status == 0 and stderr == ""
    assert stdout.splitlines()[0].startswith("registered")
    assert "owner=vbpub-main-controller" in stdout
    assert "watches=gate-run-nightly" in stdout
    assert "run=gate-run-nightly" in stdout


def test_a_blank_owner_is_refused_rather_than_stored(tmp_path, monkeypatch):
    # Section 14.4's monitor "survives the session that started it and is
    # discoverable by anyone who needs it" -- an ownerless record is discoverable
    # as a file and unanswerable as a question. Blank is the shape a shell
    # variable that was never set produces, so it is refused like an omission.
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    with pytest.raises(jobs.JobError, match="needs an owner"):
        jobs.register(str(tmp_path), "blank", owner="")
    with pytest.raises(jobs.JobError, match="needs an owner"):
        jobs.register(str(tmp_path), "spaced", owner="   ")
    assert not (tmp_path / "jobs" / "blank.json").exists()
    assert not (tmp_path / "jobs" / "spaced.json").exists()

    # The CLI cannot express an ownerless registration at all: the flag is
    # required, so the omission is refused before any file is touched.
    status, _, stderr = _run(["job", "register", "--id", "flagless"])
    assert status == 2 and "--owner" in stderr


def test_an_absent_monitor_is_a_loud_error_not_an_empty_result(tmp_path, monkeypatch):
    # Section 14.4: "a missed window and an absent monitor are loud errors". An
    # empty list reads as "registered, nothing yet", so a subscriber that typed the
    # wrong id would wait on silence and call it quiet.
    from agctl import jobs

    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))

    with pytest.raises(jobs.JobError, match="no registered job"):
        jobs.read_events(str(tmp_path), "no-such-monitor")
    status, _, stderr = _run(["job", "subscribe", "--id", "no-such-monitor"])
    assert status == 2
    assert "no registered job" in stderr


def test_two_subscribers_each_get_only_events_after_their_own_cursor(tmp_path, monkeypatch):
    # The point of the registry (section 14.4): two controllers, or a controller
    # and a reviewer, wait on ONE job and each spend ONE call. Without a per-
    # subscriber cursor the second window either replays events already acted on
    # or skips the ones it never saw -- both are silent losses of a trigger.
    from agctl import jobs

    jobs.register(str(tmp_path), "vmjob", owner="controller-a")
    jobs.emit(str(tmp_path), "vmjob", "started")
    jobs.emit(str(tmp_path), "vmjob", "output", output="kernel booted")

    first, _ = jobs.follow(str(tmp_path), "vmjob", wait_seconds=0.1)
    assert [event["state"] for event in first] == ["registered", "started", "output"]
    cursor = first[-1]["seq"]

    jobs.emit(str(tmp_path), "vmjob", "completed", exit_code=0)

    second, terminal = jobs.follow(str(tmp_path), "vmjob", wait_seconds=0.1, after=cursor)
    assert terminal is True
    assert [event["state"] for event in second] == ["completed"]
    assert second[0]["seq"] == cursor + 1, "seq must advance by exactly one per event"


def test_a_seq_cursor_survives_two_events_inside_one_second(tmp_path, monkeypatch):
    # `seq` exists because the clock cannot order events: the record's timestamps
    # are second-resolution, so a cursor keyed to `at` would replay one of two
    # same-second events or skip its neighbour, depending on the comparison.
    from agctl import jobs

    monkeypatch.setattr(jobs, "_now", lambda: "2026-12-15T00:00:00Z")
    jobs.register(str(tmp_path), "twin", owner="ctl")
    jobs.emit(str(tmp_path), "twin", "started")
    jobs.emit(str(tmp_path), "twin", "output")

    events = jobs.read_events(str(tmp_path), "twin")
    assert {event["at"] for event in events} == {"2026-12-15T00:00:00Z"}
    assert [event["seq"] for event in events] == [0, 1, 2]

    tail, _ = jobs.follow(str(tmp_path), "twin", wait_seconds=0.1, after=1)
    assert [event["seq"] for event in tail] == [2]


def test_the_json_list_and_subscribe_payloads_carry_the_owner_and_seq(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(
        ["job", "register", "--id", "payload", "--owner", "controller-b", "--watches", "vm"]
    )[0] == 0

    status, stdout, stderr = _run(["job", "list", "--json"])
    assert status == 0 and stderr == ""
    assert json.loads(stdout)["jobs"][0]["owner"] == "controller-b"
    assert json.loads(stdout)["jobs"][0]["watches"] == "vm"

    status, stdout, stderr = _run(["job", "subscribe", "--id", "payload", "--json"])
    assert status == 0 and stderr == ""
    assert json.loads(stdout)["events"][0]["seq"] == 0
