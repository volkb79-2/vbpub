"""``agctl state`` — AGC-25's emitter: the session supplies the phase, the tool makes it durable.

The vocabulary tests live in `test_state.py`; these pin the WRITING half, which is the
part that did not exist: a claim on disk, the last one winning, and a refusal naming
the closed set instead of a coerced or invented phase.
"""

from __future__ import annotations

import io
import json

import pytest
from cli_extended import CliIdentity

from agctl import state_cli
from agctl.cli import build_cli


def _app():
    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _run(argv, env=None, monkeypatch=None):
    if env is not None:
        monkeypatch.setenv("CONTROLLER_HOME", env)
    stdout, stderr = io.StringIO(), io.StringIO()
    status = _app().run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_emit_appends_one_renderable_claim_and_show_answers_both_questions(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, stdout, stderr = _run(["state", "emit", "--session", "s1", "--phase", "AT-BOUNDARY",
                                   "--next", "review merged; next unit is X"])
    assert status == 0 and stderr == ""
    assert stdout.startswith("STATE session=s1 at=")
    assert 'phase=AT-BOUNDARY next="review merged; next unit is X"' in stdout

    status, stdout, stderr = _run(["state", "show", "--session", "s1", "--json"])
    assert status == 0 and stderr == ""
    payload = json.loads(stdout)
    assert payload["schema"] == "agctl-state-claim/1"
    assert payload["phase"] == "AT-BOUNDARY"
    # AT-BOUNDARY is a file boundary, NOT a compaction point: the vocabulary keeps
    # READY-FOR-COMPACT distinct precisely so this answer is false here.
    assert payload["compacts_cheaply"] is False
    assert payload["awaits_human"] is False


def test_the_last_claim_wins_because_the_line_is_the_last_line(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["state", "emit", "--session", "s2", "--phase", "CONVERGING"])[0] == 0
    assert _run(["state", "emit", "--session", "s2", "--phase", "READY-FOR-COMPACT",
                 "--next", "handover written"])[0] == 0

    status, stdout, stderr = _run(["state", "show", "--session", "s2", "--json"])
    payload = json.loads(stdout)
    assert payload["phase"] == "READY-FOR-COMPACT"
    assert payload["compacts_cheaply"] is True
    assert (tmp_path / "state" / "s2.state").read_text(encoding="utf-8").count("STATE ") == 2


def test_a_session_that_never_spoke_is_unknown_and_not_a_default_phase(tmp_path, monkeypatch):
    # "unknown" is a real answer; returning CONVERGING would claim work is happening.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, stdout, stderr = _run(["state", "show", "--session", "silent", "--json"])
    assert status == 0 and stderr == ""
    payload = json.loads(stdout)
    assert payload["claim"] is None
    assert payload["phase"] == "unknown"

    status, stdout, stderr = _run(["state", "show", "--session", "silent"])
    assert status == 0 and stderr == ""
    assert "unknown" in stdout


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--session", "s", "--phase", "sleeping"], "not in the closed set"),
        (["--session", "s", "--phase", "CONVERGING", "--next", "x" * 121], "the limit is 120"),
        (["--session", "s", "--phase", "CONVERGING", "--next", 'has a " in it'], "double quote"),
        (["--session", "a/b", "--phase", "CONVERGING"], "not a path"),
    ],
)
def test_a_claim_the_vocabulary_forbids_is_refused_by_name(tmp_path, monkeypatch, argv, message):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, stdout, stderr = _run(["state", "emit", *argv])
    assert status == 2
    assert stdout == ""
    assert message in stderr


def test_a_phase_outside_the_set_is_refused_with_the_alternatives_named(tmp_path, monkeypatch):
    # A closed set that refuses without telling the caller what IS valid is only half
    # the rule; the refusal is the discovery path.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, _, stderr = _run(["state", "emit", "--session", "s", "--phase", "sleeping"])
    assert status == 2
    for phase in ("CONVERGING", "READY-FOR-COMPACT", "AWAITING-DECISION"):
        assert phase in stderr


def test_emit_takes_the_session_from_the_environment_when_not_given(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.setenv("CTL_SESSION_ID", "from-env")
    status, stdout, stderr = _run(["state", "emit", "--phase", "IMPLEMENTING"])
    assert status == 0 and stderr == ""
    assert "session=from-env" in stdout


def test_emit_refuses_when_no_session_id_is_available(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.delenv("CTL_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    status, _, stderr = _run(["state", "emit", "--phase", "IMPLEMENTING"])
    assert status == 2
    assert "no session id" in stderr


def test_two_sessions_never_interleave_in_one_file(tmp_path, monkeypatch):
    # One file per session is what makes "the last line is THIS session's claim"
    # true; a shared file would answer about whichever wrote last.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["state", "emit", "--session", "a", "--phase", "BLOCKED"])[0] == 0
    assert _run(["state", "emit", "--session", "b", "--phase", "READY-FOR-COMPACT"])[0] == 0

    status, stdout, _ = _run(["state", "show", "--session", "a", "--json"])
    assert json.loads(stdout)["phase"] == "BLOCKED"
    assert json.loads(stdout)["awaits_human"] is True
    status, stdout, _ = _run(["state", "show", "--session", "b", "--json"])
    assert json.loads(stdout)["compacts_cheaply"] is True


def test_the_at_stamp_can_be_supplied_and_is_not_a_receipt_of_arrival(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, stdout, stderr = _run(["state", "emit", "--session", "s", "--phase", "CONVERGING",
                                   "--at", "2026-12-14T00:00:00Z"])
    assert status == 0 and stderr == ""
    assert "at=2026-12-14T00:00:00Z" in stdout


def test_a_garbage_at_stamp_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, _, stderr = _run(["state", "emit", "--session", "s", "--phase", "CONVERGING",
                              "--at", "yesterday"])
    assert status == 2
    assert "must be a UTC instant" in stderr


def test_a_half_written_line_never_becomes_a_claim(tmp_path, monkeypatch):
    # A reader can arrive mid-append; the last COMPLETE line is the answer.
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    assert _run(["state", "emit", "--session", "s", "--phase", "AT-BOUNDARY"])[0] == 0
    path = tmp_path / "state" / "s.state"
    with open(path, "a", encoding="utf-8") as target:
        target.write("STATE session=s at=2026-12-14T0")

    claim = state_cli.read(path)
    assert claim is not None and claim.phase == "AT-BOUNDARY"


def test_show_on_a_path_shaped_session_id_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, _, stderr = _run(["state", "show", "--session", "../escape"])
    assert status == 2
    assert "not a path" in stderr


def test_show_refuses_when_no_session_id_is_available(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    monkeypatch.delenv("CTL_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    status, _, stderr = _run(["state", "show"])
    assert status == 2
    assert "no session id" in stderr
