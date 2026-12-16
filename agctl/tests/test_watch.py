"""`agctl watch` is one record per session: a second session reads the first session's watches.

The registry shape is the job registry's on purpose (`jobs.py`); these witnesses assert the
behaviour the digest later depends on: an add MERGES (it never replaces the session's other
subscriptions), an absent registry is EMPTY rather than an error, and a remove names exactly
one subscription (an unknown id is a refusal that lists the known ones).
"""

from __future__ import annotations

import io
import json

import pytest
from cli_extended import CliIdentity

from agctl import watch
from agctl.cli import build_cli


def _app():
    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _run(argv, *, environment=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    status = _app().run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_a_second_add_merges_into_the_session_record_instead_of_replacing_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "sess-1")

    assert _run(["watch", "add", "--kind", "gate", "--selector", "agctl-tests"])[0] == 0
    status, stdout, stderr = _run(
        ["watch", "add", "--kind", "run", "--selector", "agc52-monitor", "--batch-seconds", "240"]
    )
    assert status == 0 and stderr == ""
    assert "watching run:agc52-monitor for session sess-1" in stdout

    record = watch.read(str(tmp_path), "sess-1")
    assert record["schema"] == "agctl-watch/1"
    assert [entry["id"] for entry in record["subscriptions"]] == [
        "gate:agctl-tests",
        "run:agc52-monitor",
    ]
    assert record["subscriptions"][1]["batch_seconds"] == 240

    # Adding the SAME subscription again updates it in place: two adds are still one watch,
    # and a batch override chosen earlier survives an add that omits it.
    assert _run(["watch", "add", "--kind", "run", "--selector", "agc52-monitor"])[0] == 0
    assert _run(
        ["watch", "add", "--kind", "run", "--selector", "agc52-monitor", "--batch-seconds", "90"]
    )[0] == 0
    record = watch.read(str(tmp_path), "sess-1")
    assert len(record["subscriptions"]) == 2
    assert record["subscriptions"][1]["batch_seconds"] == 90
    assert record["subscriptions"][1]["id"] == "run:agc52-monitor"


def test_an_absent_registry_lists_as_empty_and_a_populated_one_lists_per_subscription(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "sess-1")

    status, stdout, stderr = _run(["watch", "list"])
    assert status == 0 and stderr == ""
    assert stdout == "no watch subscriptions\n"

    assert _run(["watch", "add", "--kind", "gate", "--selector", "agctl-tests"])[0] == 0
    assert _run(
        ["watch", "add", "--kind", "launch", "--selector", "impl-9", "--batch-seconds", "120"]
    )[0] == 0
    assert _run(["watch", "add", "--kind", "run", "--selector", "r-2", "--session", "sess-2"])[0] == 0

    status, stdout, stderr = _run(["watch", "list"])
    assert status == 0 and stderr == ""
    # One line per subscription, every session's, the policy value named as `policy`
    # (this module carries no literal batch default).
    assert stdout.splitlines() == [
        "sess-1 gate:agctl-tests batch=policy",
        "sess-1 launch:impl-9 batch=120s",
        "sess-2 run:r-2 batch=policy",
    ]

    status, stdout, _ = _run(["watch", "list", "--session", "sess-2", "--json"])
    assert status == 0
    listed = json.loads(stdout)
    assert listed["schema"] == "agctl-watches/1"
    assert [row["session"] for row in listed["sessions"]] == ["sess-2"]
    assert listed["sessions"][0]["subscriptions"][0]["id"] == "run:r-2"


def test_remove_names_one_subscription_and_an_unknown_id_is_refused_with_the_known_ones(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "sess-1")
    assert _run(["watch", "add", "--kind", "gate", "--selector", "agctl-tests"])[0] == 0
    assert _run(["watch", "add", "--kind", "run", "--selector", "r-1"])[0] == 0

    status, stdout, stderr = _run(["watch", "remove", "--id", "gate:agctl-tests"])
    assert status == 0 and stderr == ""
    assert stdout == "removed gate:agctl-tests from session sess-1\n"
    assert [entry["id"] for entry in watch.read(str(tmp_path), "sess-1")["subscriptions"]] == [
        "run:r-1"
    ]

    status, _, stderr = _run(["watch", "remove", "--id", "gate:not-watched"])
    assert status == 2
    assert "no subscription 'gate:not-watched' in session 'sess-1'" in stderr
    assert "known: run:r-1" in stderr

    # Removing the last subscription leaves no empty record behind.
    assert _run(["watch", "remove", "--id", "run:r-1"])[0] == 0
    assert watch.read(str(tmp_path), "sess-1") is None

    status, _, stderr = _run(["watch", "remove", "--id", "run:r-1"])
    assert status == 2 and "no watch subscriptions for this session" in stderr


def test_the_session_id_comes_from_the_same_environment_estate_reads_and_absence_refuses(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.delenv("CTL_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)

    status, _, stderr = _run(["watch", "add", "--kind", "run", "--selector", "r-1"])
    assert status == 2
    assert "no session id" in stderr and "CTL_SESSION_ID" in stderr

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "claude-sess")
    assert _run(["watch", "add", "--kind", "run", "--selector", "r-1"])[0] == 0
    assert watch.read(str(tmp_path), "claude-sess") is not None

    # CTL_SESSION_ID wins, exactly as estate.py::_own_phase resolves the caller's own claim:
    # the new subscription lands in the CTL record, and the CLAUDE record keeps only its own.
    monkeypatch.setenv("CTL_SESSION_ID", "ctl-sess")
    assert _run(["watch", "add", "--kind", "run", "--selector", "r-2"])[0] == 0
    assert [e["id"] for e in watch.read(str(tmp_path), "ctl-sess")["subscriptions"]] == ["run:r-2"]
    assert [e["id"] for e in watch.read(str(tmp_path), "claude-sess")["subscriptions"]] == ["run:r-1"]

    status, _, stderr = _run(["watch", "add", "--kind", "run", "--selector", "r-1",
                              "--session", "a/b"])
    assert status == 2 and "not a path" in stderr


def test_add_refuses_an_unknown_kind_an_empty_selector_and_a_nonpositive_batch(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "sess-1")

    status, _, stderr = _run(["watch", "add", "--kind", "everything", "--selector", "x"])
    assert status == 2 and "unknown watch kind 'everything'" in stderr
    assert "gate, run, lease, launch" in stderr

    status, _, stderr = _run(["watch", "add", "--kind", "gate", "--selector", "   "])
    assert status == 2 and "a watch needs a selector" in stderr

    status, _, stderr = _run(["watch", "add", "--kind", "gate", "--selector", "x",
                              "--batch-seconds", "0"])
    assert status == 2 and "must be a positive integer" in stderr


def test_a_corrupt_record_is_reported_unreadable_and_hides_no_other_session(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["watch", "add", "--kind", "run", "--selector", "good", "--session", "ok"])[0] == 0
    (tmp_path / "watches" / "bad.json").write_text("{not json", encoding="utf-8")

    status, stdout, stderr = _run(["watch", "list"])
    assert status == 0 and stderr == ""
    assert stdout.splitlines() == [
        f"unreadable bad at {tmp_path / 'watches' / 'bad.json'}",
        "ok run:good batch=policy",
    ]

    # An add to the corrupt session is refused with the reason, not silently overwritten.
    status, _, stderr = _run(["watch", "add", "--kind", "run", "--selector", "x", "--session", "bad"])
    assert status == 2 and "cannot read" in stderr


def test_a_failed_record_write_removes_its_temp_file_and_tolerates_a_vanished_one(tmp_path, monkeypatch):
    import os

    monkeypatch.setattr(watch.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError, match="disk full"):
        watch._write_record(tmp_path / "watches" / "x.json", {"session": "x"})
    assert [name for name in os.listdir(tmp_path / "watches") if name.endswith(".tmp")] == []

    def replace_then_vanish(source, target):
        os.unlink(source)
        raise OSError("rename failed")

    monkeypatch.setattr(watch.os, "replace", replace_then_vanish)
    with pytest.raises(OSError, match="rename failed"):
        watch._write_record(tmp_path / "watches" / "y.json", {"session": "y"})


def test_add_and_remove_emit_the_record_when_json_was_asked_for(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "sess-1")

    status, stdout, stderr = _run(
        ["watch", "add", "--kind", "gate", "--selector", "agctl-tests", "--json"]
    )
    assert status == 0 and stderr == ""
    record = json.loads(stdout)
    assert record["schema"] == "agctl-watch/1"
    assert record["subscriptions"][0]["id"] == "gate:agctl-tests"

    status, stdout, stderr = _run(["watch", "remove", "--id", "gate:agctl-tests", "--json"])
    assert status == 0 and stderr == ""
    assert json.loads(stdout)["subscriptions"] == []
