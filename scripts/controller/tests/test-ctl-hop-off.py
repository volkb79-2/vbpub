"""``ctl hop-off`` — STOP the cache-warmth watcher warming a session (CTL-179).

THE DEFECT THIS PREVENTS. Keepalive and idle-compaction are a SEQUENCE, not alternatives: warm a
bounded window while the operator may still continue at full context, then idle-compact, then STOP
WARMING — because after a compaction the context is CHEAP and every further ping regrows what was
just trimmed. Step three had no mechanism: the watcher's abort marker could only be written by the
watcher itself, and it is ANCHOR-scoped, so it stopped one ping rather than the warming.

Every witness below is about a fact that, when wrong, makes the tool LIE rather than fail:
  * coverage is decided by the session's NAME, not its ID (measured: the id of the session named
    `vbpub-main-controller` is a bare UUID) — a witness proves the name is what is compared;
  * a STALE session record is not coverage (25 of this estate's 27 records are stale);
  * the anchor is the watcher's own rule, so a marker that the watcher ignores (a wrong anchor) is
    a refusal, never a quiet no-op;
  * `--stop` removes the marker, so warming resumes at once.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
UNDER_TEST = CONTROLLER / "ctl-hop-off.py"


def load_module(name: str = "ctl_hop_off_under_test"):
    spec = importlib.util.spec_from_file_location(name, UNDER_TEST)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def make_home(tmp_path: Path) -> Path:
    home = tmp_path / "controller"
    (home / "keepalive").mkdir(parents=True, exist_ok=True)
    return home


def make_projects(tmp_path: Path, sid: str, records: list[dict], cwd: str = "/workspaces/x") -> Path:
    projects = tmp_path / "projects"
    project = projects / cwd.replace("/", "-")
    project.mkdir(parents=True, exist_ok=True)
    (project / f"{sid}.jsonl").write_text(
        "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
    return projects


def make_sessions(tmp_path: Path, records: list[dict]) -> Path:
    sessions = tmp_path / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    for index, record in enumerate(records):
        (sessions / f"{record['pid']}.json").write_text(json.dumps(record), encoding="utf-8")
    return sessions


def assistant(stamp: str, tokens: int = 1000, **extra) -> dict:
    return {"type": "assistant", "timestamp": stamp,
            "message": {"usage": {"input_tokens": tokens}, **extra}}


def configure(module, tmp_path, monkeypatch, *, home, projects, sessions, proc):
    monkeypatch.setattr(module, "controller_home", lambda: home)
    monkeypatch.setattr(module, "projects_dir", lambda: projects)
    monkeypatch.setattr(module, "sessions_dir", lambda: sessions)
    monkeypatch.setattr(module, "process_is_this_record", lambda record: bool(record.get("_live")))
    return module


def hop_off_ready(tmp_path, monkeypatch, *, names, sessions_records, transcript_records,
                  sid="aaaaaaaa-1111-2222-3333-444444444444"):
    module = load_module(f"hop_{len(names)}_{len(sessions_records)}_{len(transcript_records)}")
    home = make_home(tmp_path)
    projects = make_projects(tmp_path, sid, transcript_records)
    sessions = make_sessions(tmp_path, sessions_records)
    configure(module, tmp_path, monkeypatch, home=home, projects=projects, sessions=sessions,
              proc=tmp_path)
    monkeypatch.setattr(module, "coverage_names", lambda: names)
    return module, home, sid


# ── coverage is the session's NAME, never its id ────────────────────────────────────────────────

def test_coverage_is_asked_of_the_session_record_not_guessed_from_the_id(tmp_path, monkeypatch):
    """The measured shape: the id is a bare UUID and the ROLE lives in the session's name.

    A witness that compared the ID against KEEPALIVE_NAMES would refuse this session -- which is
    exactly the defect this test exists to kill, and it killed the verb on its first live run.
    """
    module = load_module("hop_name")
    home = make_home(tmp_path)
    sid = "2bd3b531-dcee-45af-af1d-f1281e846f35"
    projects = make_projects(tmp_path, sid, [assistant("2026-12-23T23:30:56.746Z")])
    sessions = make_sessions(tmp_path, [
        {"pid": 1582, "sessionId": sid, "name": "vbpub-main-controller", "_live": True},
        # a STALE record claiming the SAME id (measured: two files did, only one pid alive)
        {"pid": 1554, "sessionId": sid, "name": "vbpub-main-controller", "_live": False},
    ])
    configure(module, tmp_path, monkeypatch, home=home, projects=projects, sessions=sessions,
              proc=tmp_path)
    monkeypatch.setattr(module, "coverage_names", lambda: ["vbpub-main-controller"])
    assert module.is_warmed(sid) is True, (
        "the session NAMED vbpub-main-controller was not recognised as warmed; coverage was "
        "decided from the id instead of the record's name")
    result = module.hop_off(sid, cwd=None, stop=False, dry_run=True)
    assert result["anchor"] == "1798068656", result["anchor"]   # 2026-12-23T23:30:56.746Z as epoch
    assert result["changed"] is True


def test_an_uncovered_name_refuses_and_says_which_name_it_saw(tmp_path, monkeypatch):
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "Model name and version flavor", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    with pytest.raises(module.Refusal, match="not covered by the keepalive watcher"):
        module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    assert not (home / "keepalive" / f"{sid}.abort").exists(), "a refused call wrote a marker"


def test_a_session_with_no_live_record_is_not_coverage(tmp_path, monkeypatch):
    """25 of 27 records on this estate are stale. A stale record's name must not decide coverage."""
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": False}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    with pytest.raises(module.Refusal, match="no live session record"):
        module.hop_off(sid, cwd=None, stop=False, dry_run=False)


def test_two_LIVE_records_for_one_id_are_refused(tmp_path, monkeypatch):
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True},
                          {"pid": 8, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    with pytest.raises(module.Refusal, match="ambiguous"):
        module.hop_off(sid, cwd=None, stop=False, dry_run=False)


# ── the anchor is the watcher's rule, because a wrong marker is INERT ──────────────────────────

def test_the_anchor_skips_error_and_synthetic_records_exactly_as_the_watcher_does(tmp_path, monkeypatch):
    """A marker at an anchor the watcher never computes is a SILENT no-op — the worst outcome here,
    because the receipt would claim warming had stopped while it continued."""
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[
            assistant("2026-12-23T23:00:00Z"),
            # the newest records are NOT requests: Claude Code's own error record and a synthetic one
            assistant("2026-12-23T23:20:00Z", tokens=0),
            {"type": "assistant", "timestamp": "2026-12-23T23:25:00Z",
             "message": {"usage": {"input_tokens": 500}, "model": "<synthetic>"}},
            {"type": "assistant", "timestamp": "2026-12-23T23:26:00Z",
             "isApiErrorMessage": True, "message": {"usage": {"input_tokens": 500}}},
        ])
    result = module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    assert result["anchor"] == "1798066800", result   # the marker payload is TEXT of an EPOCH integer
    written = (home / "keepalive" / f"{sid}.abort").read_text().strip()
    assert written == "1798066800", written


def test_a_transcript_with_no_request_is_a_refusal_not_an_empty_marker(tmp_path, monkeypatch):
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[{"type": "user", "timestamp": "2026-12-23T23:00:00Z",
                             "message": {"content": "hello"}}])
    with pytest.raises(module.Refusal, match="no anchor to mark"):
        module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    assert not (home / "keepalive" / f"{sid}.abort").exists()


def test_an_ambiguous_transcript_is_refused_rather_than_first_won(tmp_path, monkeypatch):
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    other = tmp_path / "projects" / "-workspaces-y"
    other.mkdir(parents=True)
    (other / f"{sid}.jsonl").write_text(json.dumps(assistant("2026-12-23T22:00:00Z")) + "\n")
    with pytest.raises(module.Refusal, match="2 transcripts"):
        module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    # naming the project resolves the ambiguity instead of refusing
    result = module.hop_off(sid, cwd="/workspaces/x", stop=False, dry_run=True)
    assert result["anchor"] == "1798066800"


# ── --stop resumes warming; a run record is not a session ──────────────────────────────────────

def test_stop_removes_the_marker_so_warming_resumes_at_once(tmp_path, monkeypatch):
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    marker = home / "keepalive" / f"{sid}.abort"
    assert marker.is_file()
    result = module.hop_off(sid, cwd=None, stop=True, dry_run=False)
    assert result["removed"] is True and result["action"] == "resume-warming"
    assert not marker.exists(), "--stop must take the marker away, or warming never resumes"
    # stop on a session that was never marked is a receipt, not a refusal
    again = module.hop_off(sid, cwd=None, stop=True, dry_run=False)
    assert again["removed"] is False


def test_a_DRY_RUN_stop_never_reports_a_removal_it_did_not_PERFORM(tmp_path, monkeypatch):
    """CTL-183 (found by CTL-182 F7): `--stop --dry-run` returned ``"removed": true`` over a marker
    still on disk — a receipt for an act the call did not perform, which is CTL-180a's lie class.

    A witness here must assert BOTH arms, or it passes the bug: the marker is still present AND
    ``removed`` is False AND ``would_remove`` says what a real run would do. Asserting only
    ``would_remove is True`` would be green on a verb that also claims ``removed``.
    """
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    marker = home / "keepalive" / f"{sid}.abort"
    assert marker.is_file()
    planned = module.hop_off(sid, cwd=None, stop=True, dry_run=True)
    assert planned["removed"] is False, (
        "a DRY RUN reported that it removed the marker; the receipt describes an act the call "
        f"never performed: {planned}")
    assert planned["would_remove"] is True and planned["changed"] is True
    assert marker.is_file(), "the dry run took the marker away"
    # the real run, on the same marker, performs exactly what the dry run predicted
    performed = module.hop_off(sid, cwd=None, stop=True, dry_run=False)
    assert performed["removed"] is True and performed["would_remove"] is True
    assert not marker.exists()


def test_a_dry_run_stop_on_an_UNMARKED_session_predicts_nothing(tmp_path, monkeypatch):
    """The other arm: no marker on disk means a real run would remove nothing, so both fields are
    False. A field that is always True is not a report."""
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    planned = module.hop_off(sid, cwd=None, stop=True, dry_run=True)
    assert planned["removed"] is False and planned["would_remove"] is False
    assert planned["changed"] is False


def test_a_run_record_is_refused_by_name_not_mistaken_for_a_session(tmp_path, monkeypatch):
    """`pi-ctl/<role>/<role>.session` holds a RUN id such as `vbpub-hostobs-20261128T…`; there is no
    controller pane and no anchor, and a marker under that name would stop nothing."""
    module = load_module("hop_run")
    make_home(tmp_path)
    with pytest.raises(module.Refusal, match="RUN record"):
        module.hop_off("vbpub-hostobs-20261128T213401Z-3581770", cwd=None, stop=False,
                       dry_run=False)
    with pytest.raises(module.Refusal, match="not a Claude Code session id"):
        module.hop_off("../../etc/passwd", cwd=None, stop=False, dry_run=False)


def test_the_receipt_names_when_warming_resumes(tmp_path, monkeypatch):
    """The lifetime is anchor-scoped, and the receipt says so rather than leaving it to be inferred:
    the operator's next turn moves the anchor, so the marker stops ONE idle stretch."""
    module, home, sid = hop_off_ready(
        tmp_path, monkeypatch, names=["vbpub-platform"],
        sessions_records=[{"pid": 7, "sessionId": "aaaaaaaa-1111-2222-3333-444444444444",
                           "name": "vbpub-platform", "_live": True}],
        transcript_records=[assistant("2026-12-23T23:00:00Z")])
    result = module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    assert "next assistant record" in result["resumes_when"]
    assert result["previous_anchor"] is None
    # a second call at the SAME anchor is a no-op and says so
    again = module.hop_off(sid, cwd=None, stop=False, dry_run=False)
    assert again["changed"] is False and again["previous_anchor"] == "1798066800"
