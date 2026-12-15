"""The session-store reader (AGC-23).

The defect was that a session could exist, be intact, and be unreachable through the one
command an operator would use to continue it. Every case here therefore asks a question
about DISCOVERABILITY rather than about parsing: which store was it found in, and does the
resume mechanism named for it actually apply.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from agctl import sessions as ag_sessions

UUID = "01a278ad-d2e9-7405-96ab-6ed20f077608"


def _session_file(root: pathlib.Path, name: str, *, body: str | None = None) -> pathlib.Path:
    path = root / name
    path.write_text(body if body is not None else "{}\n", encoding="utf-8")
    return path


def test_flat_store_is_labelled_as_the_one_resume_does_not_list(tmp_path: pathlib.Path) -> None:
    """The whole point: a flat session is REAL and is NOT what `/resume` shows."""
    _session_file(tmp_path, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    stores = ag_sessions.discover(tmp_path)
    flat = stores[0]
    assert flat.kind == ag_sessions.FLAT_STORE
    assert len(flat.sessions) == 1
    session = flat.sessions[0]
    assert session.session_id == UUID
    # The hint must SAY the mechanism, not merely that resuming is possible.
    assert "resume" in session.resume_hint()
    assert "/resume will not list it" in session.resume_hint()


def test_project_store_names_the_harness_resume(tmp_path: pathlib.Path) -> None:
    project = tmp_path / "--workspaces-vbpub--"
    project.mkdir()
    _session_file(project, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    stores = ag_sessions.discover(tmp_path)
    kinds = [store.kind for store in stores]
    assert kinds == [ag_sessions.FLAT_STORE, ag_sessions.PROJECT_STORE]
    session = stores[1].sessions[0]
    assert session.resume_hint().startswith("pi /resume")


def test_both_stores_are_reported_not_just_one(tmp_path: pathlib.Path) -> None:
    """A reader that showed only one store would hide exactly the sessions it exists for."""
    _session_file(tmp_path, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    for name in ("--a--", "--b--"):
        child = tmp_path / name
        child.mkdir()
        _session_file(child, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    stores = ag_sessions.discover(tmp_path)
    assert len(stores) == 3
    assert sum(len(store.sessions) for store in stores) == 3


def test_missing_root_is_a_stated_unknown_not_an_empty_list(tmp_path: pathlib.Path) -> None:
    """An absent directory must not read as 'no sessions'."""
    stores = ag_sessions.discover(tmp_path / "absent")
    assert stores[0].error is not None
    rendered = ag_sessions.render(stores)
    assert "UNKNOWN" in rendered


def test_non_session_files_are_ignored(tmp_path: pathlib.Path) -> None:
    _session_file(tmp_path, "notes.txt")
    (tmp_path / "subdir").mkdir()
    stores = ag_sessions.discover(tmp_path)
    assert stores[0].sessions == ()


def test_a_name_without_an_id_is_marked_rather_than_invented(tmp_path: pathlib.Path) -> None:
    """Deriving an id from a name that has none would hand `--resume` a guess."""
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_unnamed.jsonl")
    session = ag_sessions.discover(tmp_path)[0].sessions[0]
    assert session.session_id is None
    assert "does not carry a derivable session id" in session.resume_hint()


def test_the_head_supplies_the_id_when_the_name_does_not(tmp_path: pathlib.Path) -> None:
    """The second source, bounded: a session file is far too big to read for a name."""
    _session_file(
        tmp_path,
        "2026-12-09T20-52-51-818Z_dump.jsonl",
        body=json.dumps({"id": UUID}) + "\n",
    )
    session = ag_sessions.discover(tmp_path)[0].sessions[0]
    assert session.session_id == UUID
    assert "session head" in session.detail


def test_render_orders_newest_first_and_states_what_is_hidden(tmp_path: pathlib.Path) -> None:
    import os

    older_id = "00000000-0000-0000-0000-000000000000"
    older = _session_file(tmp_path, f"2026-01-01T00-00-00-000Z_{older_id}.jsonl")
    newer = _session_file(tmp_path, f"2026-12-01T00-00-00-000Z_{UUID}.jsonl")
    # mtime is the ordering key, and two files written in the same test run can land
    # on the same clock tick. Setting it explicitly is what makes this a witness of
    # the SORT rather than of the filesystem's resolution.
    os.utime(older, (1_000_000, 1_000_000))
    os.utime(newer, (2_000_000, 2_000_000))
    rendered = ag_sessions.render(ag_sessions.discover(tmp_path), limit=1)
    # The newest session is the one an operator is looking for; it must be the one shown.
    assert UUID in rendered
    assert "1 older session(s) not shown" in rendered


def test_payload_carries_every_row_and_every_store(tmp_path: pathlib.Path) -> None:
    _session_file(tmp_path, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    payload = ag_sessions.payload(ag_sessions.discover(tmp_path))
    assert payload["schema"] == "agctl-sessions/1"
    assert payload["stores"][0]["kind"] == ag_sessions.FLAT_STORE
    assert len(payload["sessions"]) == 1


def test_home_threads_so_the_verb_is_testable(tmp_path: pathlib.Path) -> None:
    """`home` must expand `~/.pi/...`; passing HOME AS the root was the first bug here."""
    root = tmp_path / ".pi" / "agent" / "sessions"
    root.mkdir(parents=True)
    _session_file(root, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    stores = ag_sessions.discover(None, home=str(tmp_path))
    assert stores[0].path == root
    assert len(stores[0].sessions) == 1
