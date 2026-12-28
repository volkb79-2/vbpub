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


def test_a_limit_that_fits_everything_says_nothing_about_hiding(tmp_path: pathlib.Path) -> None:
    # "0 older session(s) not shown" would make a complete list read as a
    # truncation. The tail line exists to warn, so it must only appear when there
    # is something to warn about -- and an EMPTY store must not print it either.
    _session_file(tmp_path, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    rendered = ag_sessions.render(ag_sessions.discover(tmp_path), limit=5)
    assert "not shown" not in rendered

    empty = tmp_path / "empty"
    empty.mkdir()
    assert "not shown" not in ag_sessions.render(ag_sessions.discover(empty), limit=5)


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


def _run_sessions(argv, tmp_path, monkeypatch):
    import io

    from cli_extended import CliIdentity

    from agctl.cli import build_cli

    monkeypatch.setenv("HOME", str(tmp_path))
    app = build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))
    stdout, stderr = io.StringIO(), io.StringIO()
    status = app.run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_the_sessions_verb_prints_the_human_listing(tmp_path: pathlib.Path, monkeypatch) -> None:
    """The module being right is not the operator being served: the VERB must run."""
    root = tmp_path / ".pi" / "agent" / "sessions"
    root.mkdir(parents=True)
    _session_file(root, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")

    status, stdout, stderr = _run_sessions(["sessions"], tmp_path, monkeypatch)
    assert status == 0 and stderr == ""
    assert "flat (controller-written; /resume does NOT list this)" in stdout
    assert UUID in stdout


def test_the_sessions_verb_emits_the_payload(tmp_path: pathlib.Path, monkeypatch) -> None:
    root = tmp_path / ".pi" / "agent" / "sessions"
    root.mkdir(parents=True)
    _session_file(root, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")

    status, stdout, stderr = _run_sessions(["sessions", "--json"], tmp_path, monkeypatch)
    assert status == 0 and stderr == ""
    payload = json.loads(stdout)
    assert payload["schema"] == "agctl-sessions/1"
    assert payload["stores"][0]["kind"] == ag_sessions.FLAT_STORE


def test_the_sessions_verb_honours_root_and_limit(tmp_path: pathlib.Path, monkeypatch) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _session_file(elsewhere, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")

    status, stdout, stderr = _run_sessions(
        ["sessions", "--root", str(elsewhere), "--limit", "1"], tmp_path, monkeypatch
    )
    assert status == 0 and stderr == ""
    assert str(elsewhere) in stdout


def test_the_sessions_verb_refuses_a_negative_limit(tmp_path: pathlib.Path, monkeypatch) -> None:
    # A negative limit would silently mean "show all but the last N" if it reached
    # a slice; it is a typo, so it is refused rather than reinterpreted.
    status, _, stderr = _run_sessions(["sessions", "--limit", "-1"], tmp_path, monkeypatch)
    assert status == 2
    assert "--limit must not be negative" in stderr


def test_a_name_without_a_underscore_has_no_derivable_id() -> None:
    # `_session_id_from_name` is asked directly here rather than through a file:
    # the question is about the NAME, and two of its three refusals (no separator,
    # a tail that is not a uuid) are reached only for names a scan of a real
    # directory would already have filtered out by the `.jsonl` suffix test.
    assert ag_sessions._session_id_from_name(pathlib.Path("2026-12-09T20-52-51-818Z.jsonl")) is None
    assert ag_sessions._session_id_from_name(pathlib.Path(f"2026-12-09_{UUID}")) == UUID


def test_a_tail_that_is_not_a_uuid_is_refused_not_passed_to_resume(tmp_path: pathlib.Path) -> None:
    # A 36-character tail with the wrong dash count is not a uuid; handing it to
    # `--resume` would fail later and confusingly, which is exactly the failure
    # mode this module exists to remove.
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_not-a-uuid-but-36-chars-long.jsonl")
    session = ag_sessions.discover(tmp_path)[0].sessions[0]
    assert session.session_id is None
    assert "no derivable session id" in session.detail
    assert "unavailable" in session.resume_hint()


def test_an_unreadable_session_head_yields_no_id_rather_than_raising(tmp_path: pathlib.Path) -> None:
    from unittest import mock

    # The head is a SECOND source. When it cannot be opened the row must still be
    # listed -- it is a real file an operator may want -- with the id unknown.
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_named.jsonl")
    with mock.patch.object(ag_sessions.Path, "open", side_effect=OSError("permission denied")):
        assert ag_sessions._head_session_id(tmp_path / "named.jsonl") is None


@pytest.mark.parametrize(
    "body",
    [
        "not json at all\n",
        "\n\n{\"other\": 1}\n",
    ],
)
def test_a_head_that_is_junk_or_names_no_id_yields_no_id(tmp_path: pathlib.Path, body: str) -> None:
    # Every early return in the head reader is a refusal to guess: junk, a
    # non-object line, an object without a session-id key, and an object whose
    # keys are not strings. None of them may produce an id.
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_named.jsonl", body=body)
    session = ag_sessions.discover(tmp_path)[0].sessions[0]
    assert session.session_id is None


def test_a_head_of_only_blank_lines_names_no_id(tmp_path: pathlib.Path) -> None:
    # The `continue` past a blank line is what lets a file whose head is still
    # being written be read; a head with no content at all ends at the final
    # return rather than inventing an id from an empty string.
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_named.jsonl", body="\n   \n\t\n")
    assert ag_sessions._head_session_id(tmp_path / "named.jsonl") is None
    assert ag_sessions.discover(tmp_path)[0].sessions[0].session_id is None


def test_a_head_that_is_a_bare_json_scalar_names_no_id(tmp_path: pathlib.Path) -> None:
    # A JSON line that parses but is not an OBJECT (`[1]` or `"x"`) must not be
    # treated as a record; `isinstance(body, Mapping)` is what refuses it.
    _session_file(tmp_path, "2026-12-09T20-52-51-818Z_named.jsonl", body='["not", "a", "record"]\n')
    assert ag_sessions._head_session_id(tmp_path / "named.jsonl") is None
    # And through `discover`, where the head is the SECOND source: a junk head
    # must still leave the row listed, with no id, rather than dropping it.
    assert ag_sessions.discover(tmp_path)[0].sessions[0].session_id is None


def test_the_id_keys_are_all_accepted(tmp_path: pathlib.Path) -> None:
    # `SESSION_ID_KEYS` is a tuple because harness versions disagree; a reader
    # that honoured only the first would silently lose the id on one of them.
    for key in ag_sessions.SESSION_ID_KEYS:
        _session_file(
            tmp_path,
            f"2026-12-09T20-52-51-818Z_{key}.jsonl",
            body=json.dumps({key: UUID}) + "\n",
        )
        assert ag_sessions.discover(tmp_path)[0].sessions[-1].session_id == UUID


def test_a_path_that_exists_but_is_not_a_directory_is_a_stated_error(tmp_path: pathlib.Path) -> None:
    # "does not exist" and "is a file" are different facts; collapsing them would
    # tell an operator to create a directory that is already there under another
    # shape, and the diagnosis would be wrong.
    not_a_dir = tmp_path / "sessions"
    not_a_dir.write_text("", encoding="utf-8")
    store = ag_sessions.discover(not_a_dir)[0]
    assert store.error is not None and "is not a directory" in store.error
    assert ag_sessions.render([store]).count("UNKNOWN") == 1


def test_a_directory_that_cannot_be_listed_reports_why(tmp_path: pathlib.Path) -> None:
    from unittest import mock

    root = tmp_path / "sessions"
    root.mkdir()
    with mock.patch.object(ag_sessions.Path, "iterdir", side_effect=OSError("input/output error")):
        store = ag_sessions.discover(root)[0]
    assert store.error is not None and "cannot be listed" in store.error
    # And `discover` itself must survive the same failure while looking for
    # project children: an unreadable root is one store's error, not a crash.
    with mock.patch.object(ag_sessions.Path, "iterdir", side_effect=OSError("input/output error")):
        stores = ag_sessions.discover(root)
    assert len(stores) == 1


def test_a_session_that_cannot_be_stat_ed_is_listed_with_its_reason(tmp_path: pathlib.Path) -> None:
    from unittest import mock

    _session_file(tmp_path, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    with mock.patch.object(ag_sessions.Path, "stat", side_effect=OSError("stale handle")):
        store = ag_sessions.discover(tmp_path)[0]
    assert len(store.sessions) == 1
    assert "cannot be stat-ed" in store.sessions[0].detail
    assert store.sessions[0].session_id is None


def test_human_sizes_never_print_a_bare_fraction_of_a_byte(tmp_path: pathlib.Path) -> None:
    assert ag_sessions._human_size(0) == "0 B"
    assert ag_sessions._human_size(999) == "999 B"
    assert ag_sessions._human_size(1024) == "1.0 KiB"
    assert ag_sessions._human_size(1024**2) == "1.0 MiB"
    # The loop's last unit is GiB and it RETURNS rather than dividing again; a
    # 2 TiB session is absurd, but the branch must exist so the function is total.
    assert ag_sessions._human_size(5 * 1024**4) == "5120.0 GiB"


def test_a_child_directory_that_is_not_a_project_store_is_ignored(tmp_path: pathlib.Path) -> None:
    # Only `--<mangled-cwd>--` is a project store. Anything else in the session
    # root is not one, and folding it into the list would report a directory of
    # attachments as sessions the operator might resume.
    (tmp_path / "attachments").mkdir()
    _session_file(tmp_path / "attachments", f"2026-12-09_{UUID}.jsonl")
    stores = ag_sessions.discover(tmp_path)
    assert [store.kind for store in stores] == [ag_sessions.FLAT_STORE]



def _registry(home: pathlib.Path, body: str) -> None:
    path = home / ".config" / "agctl" / "accounts.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("schema_version = 1\n" + body, encoding="utf-8")


def _account(label: str, harness: str, provider: str, home: pathlib.Path | None) -> str:
    lines = [
        "[[account]]",
        f'label = "{label}"',
        f'id = "{label.split(":")[1]}"',
        f'harness = "{harness}"',
        f'provider = "{provider}"',
    ]
    if home is not None:
        lines.append(f'auth_home = "{home}"')
    else:
        lines.append(f'key_var = "SOME_KEY_{label.upper().replace(":", "_").replace("-", "_")}"')
    return "\n".join(lines) + "\n"


def test_discover_accounts_lists_registry_pi_homes_only_when_asked(tmp_path: pathlib.Path) -> None:
    default = tmp_path / ".pi" / "agent" / "sessions"
    default.mkdir(parents=True)
    _session_file(default, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    pi_home = tmp_path / "pi-home"
    alt = pi_home / "sessions"
    alt.mkdir(parents=True)
    _session_file(alt, f"2026-12-10T20-52-51-818Z_{UUID}.jsonl")
    project = alt / "--workspaces-vbpub--"
    project.mkdir()
    _session_file(project, f"2026-12-11T20-52-51-818Z_{UUID}.jsonl")
    codex_home = tmp_path / "codex-home"
    codex_sessions = codex_home / "sessions" / "2026" / "12"
    codex_sessions.mkdir(parents=True)
    _session_file(codex_sessions, f"rollout-2026-12-28-{UUID}.jsonl")
    _registry(
        tmp_path,
        _account("pi:openai-codex-github2", "pi", "openai-codex", pi_home)
        + _account("codex:github2", "pi", "openai-codex", codex_home)
        + _account("opendesign:github2", "pi", "opendesign", None),
    )

    plain = ag_sessions.discover(None, home=str(tmp_path))
    assert [store.path for store in plain] == [default]
    listed = ag_sessions.discover(None, home=str(tmp_path), accounts=True)
    assert [store.path for store in listed] == [default, alt, project]
    assert listed[1].kind == ag_sessions.FLAT_STORE
    assert listed[2].kind == ag_sessions.PROJECT_STORE
    # an explicit --root never consults the registry (the caller pointed at one store)
    explicit = ag_sessions.discover(tmp_path / "elsewhere", home=str(tmp_path), accounts=True)
    assert [store.path for store in explicit] == [tmp_path / "elsewhere"]
    # with no `home` threaded, the process HOME decides where the registry lives
    assert [store.path for store in ag_sessions.discover(None, accounts=False)] == [
        pathlib.Path.home() / ".pi/agent/sessions"
    ]


def test_discover_accounts_uses_process_home_when_home_is_not_threaded(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    pi_home = tmp_path / "pi-home"
    alt = pi_home / "sessions"
    alt.mkdir(parents=True)
    _session_file(alt, f"2026-12-10T20-52-51-818Z_{UUID}.jsonl")
    _registry(tmp_path, _account("pi:other", "pi", "openai-codex", pi_home))
    listed = ag_sessions.discover(None, accounts=True)
    assert [store.path for store in listed] == [tmp_path / ".pi/agent/sessions", alt]


def test_the_sessions_verb_accepts_accounts(tmp_path: pathlib.Path, monkeypatch) -> None:
    root = tmp_path / ".pi" / "agent" / "sessions"
    root.mkdir(parents=True)
    _session_file(root, f"2026-12-09T20-52-51-818Z_{UUID}.jsonl")
    alt = tmp_path / "pi-home" / "sessions"
    alt.mkdir(parents=True)
    _session_file(alt, f"2026-12-10T20-52-51-818Z_{UUID}.jsonl")
    _registry(tmp_path, _account("pi:other", "pi", "openai-codex", tmp_path / "pi-home"))
    status, stdout, stderr = _run_sessions(["sessions", "--accounts"], tmp_path, monkeypatch)
    assert status == 0 and stderr == ""
    assert str(alt) in stdout
    status, stdout, _ = _run_sessions(["sessions", "--accounts", "--json"], tmp_path, monkeypatch)
    payload = json.loads(stdout)
    assert [store["path"] for store in payload["stores"]] == [str(root), str(alt)]
