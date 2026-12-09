"""The mdt-tmux classification and cleanup, against a scripted tmux.

The script is loaded as a module (it has no .py suffix, like mdt-perms). tmux is
never executed: `MdtTmux` is fed the exact `-F` format strings and canned output,
so a test states the sessions, the panes, the clients and the processes, and
asserts the class and the suggestion that follow. The `go` path runs its real
`switch-client` against that fake and is asserted by its argv, not by a real
tmux server.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_LOADER = importlib.machinery.SourceFileLoader("mdt_tmux", str(ROOT / "scripts" / "mdt-tmux"))
SPEC = importlib.util.spec_from_loader("mdt_tmux", _LOADER)
mdt_tmux = importlib.util.module_from_spec(SPEC)
sys.modules["mdt_tmux"] = mdt_tmux        # dataclasses resolve the module from sys.modules
_LOADER.exec_module(mdt_tmux)


class FakeTmux:
    """Answers tmux's own -F queries, and records every other invocation."""

    def __init__(self, sessions=(), panes=(), clients=(), listening=True,
                 windows=None, fail_kill=False):
        self.sessions = list(sessions)
        self.panes = list(panes)
        self.clients = list(clients)
        self.listening = listening
        self.windows = dict(windows or {})
        self.fail_kill = fail_kill
        self.calls: list[list[str]] = []

    def __call__(self, args):
        self.calls.append(list(args))
        cmd = args[0]
        if cmd == "list-sessions":
            if not self.listening:
                return _Result(1, "", "no server running")
            return _Result(0, _lines(self.sessions), "")
        if cmd == "list-panes":
            return _Result(0, _lines(self.panes), "")
        if cmd == "list-clients":
            return _Result(0, _lines(self.clients), "")
        if cmd == "list-windows" and "-t" in args:
            target = args[args.index("-t") + 1]
            return _Result(0, _lines(self.windows.get(target, ())), "")
        if cmd == "switch-client" and "-t" in args:
            target = args[args.index("-t") + 1]
            self.sessions = [(sid, name, created, activity,
                              1 if sid == target else 0, windows, path)
                             for sid, name, created, activity, _a, windows, path in self.sessions]
            return _Result(0, "", "")
        if cmd == "kill-session" and "-t" in args:
            if self.fail_kill:
                return _Result(1, "", "session could not be ended")
            target = args[args.index("-t") + 1]
            self.sessions = [s for s in self.sessions if s[0] != target]
            return _Result(0, "", "")
        return _Result(0, "", "")

def _lines(rows) -> str:
    return "".join("|".join(str(c) for c in row) + "\n" for row in rows)


class _Result:
    def __init__(self, rc, out, err):
        self.returncode, self.stdout, self.stderr = rc, out, err


SESSION = ("$1", "vscode-20261204T101010Z-777", 1700000000, 1700000100, 0, 1, "/workspaces/x")


@pytest.fixture()
def fake(monkeypatch):
    def _make(sessions=(SESSION,), panes=(), clients=(), listening=True,
              procs=None, history=None, keep=(), windows=None, fail_kill=False):
        tm = FakeTmux(sessions, panes, clients, listening, windows, fail_kill)
        monkeypatch.setattr(mdt_tmux, "tmux_run", tm)
        monkeypatch.setattr(mdt_tmux, "snapshot", lambda: dict(procs or {}))
        monkeypatch.setattr(mdt_tmux, "read_history", lambda: dict(history or {}))
        monkeypatch.setattr(mdt_tmux, "read_keep", lambda: list(keep))
        monkeypatch.delenv("TMUX", raising=False)
        return tm
    return _make


PANE_SHELL = ("$1", 1, 1, "%1", 7000, "zsh", "/workspaces/x", 1, "x:~/x", 0)
PANE_AGENT = ("$1", 1, 1, "%1", 7000, "claude", "/workspaces/x", 1, "x:~/x", 0)


def a_proc(pid, prog, fg=False, ppid=7000):
    return {"pid": pid, "prog": prog, "fg": fg, "etime_s": 5, "args": prog}


def test_an_empty_shell_is_suggested(fake):
    fake(panes=[PANE_SHELL])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "IDLE"
    assert views[0].suggested is True


def test_an_agent_pane_is_never_a_candidate(fake):
    fake(panes=[PANE_AGENT])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "AGENT"
    assert views[0].suggested is False


def test_a_named_agent_supplies_the_label(fake):
    fake(panes=[PANE_SHELL], procs={
        7001: mdt_tmux.Proc(7001, 7000, 1, 1, "pts/1", -1, "S", 30, "claude --name vbpub-core")})
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "AGENT"
    assert views[0].label == "vbpub-core"


def test_a_foreground_job_makes_a_session_live(fake):
    fake(panes=[PANE_SHELL], procs={
        7001: mdt_tmux.Proc(7001, 7000, 7001, 1, "pts/1", 7001, "S", 30, "htop")})
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "LIVE"
    assert views[0].suggested is False


def test_a_background_job_in_a_shell_only_session_is_review(fake):
    fake(panes=[PANE_SHELL], procs={
        7001: mdt_tmux.Proc(7001, 7000, 1, 1, "pts/1", -1, "S", 30, "sleep 600")})
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "REVIEW"
    assert views[0].suggested is False


def test_a_job_notice_in_the_title_is_review(fake):
    panes = [(PANE_SHELL[0], 1, 1, "%1", 7000, "zsh", "/workspaces/x", 1, "[1]+ Stopped claude", 0)]
    fake(panes=panes)
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "REVIEW"


def test_a_plain_title_does_not_make_review(fake):
    fake(panes=[PANE_SHELL])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "IDLE"


def test_an_attached_session_is_never_suggested_even_when_empty(fake):
    fake(panes=[PANE_SHELL],
         sessions=[("$1", "vscode-20261204T101010Z-777", 1700000000, 1700000100, 1, 1, "/workspaces/x")])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].attached is True
    assert views[0].suggested is False


def test_a_keep_entry_protects_a_session(fake):
    fake(panes=[PANE_SHELL], keep=["vscode-20261204T101010Z"])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].keep
    assert views[0].suggested is False


def test_a_dead_pane_is_other_and_not_suggested(fake):
    panes = [(PANE_SHELL[0], 1, 1, "%1", 7000, "zsh", "/workspaces/x", 1, "x:~/x", 1)]
    fake(panes=panes)
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "OTHER"


def test_a_login_shell_is_not_a_foreground_job(fake):
    fake(panes=[PANE_SHELL], procs={
        7001: mdt_tmux.Proc(7001, 7000, 7001, 1, "pts/1", 7001, "S", 30, "-bash")})
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].cls == "IDLE"


def test_a_reconnected_tab_being_attached_is_idle_and_not_suggested(fake):
    fake(panes=[PANE_SHELL], clients=[("/dev/pts/38", "vscode-20261204T101010Z-777")],
         history={"detached": [{"client_addr": "38"}], "attached": []},
         sessions=[("$1", "vscode-20261204T101010Z-777", 1700000000, 1700000100, 1, 1, "/workspaces/x")])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].suggested is False


def test_select_target_prefers_a_live_session_over_an_empty_prefix(fake):
    sessions = [
        ("$1", "vscode-20261204T101010Z-777", 1700000000, 0, 0, 1, "/w"),
        ("$2", "vbpub-core", 1700000000, 0, 0, 1, "/w"),
    ]
    panes = [PANE_SHELL, ("$2", 1, 1, "%2", 7000, "zsh", "/w", 1, "w:~/w", 0)]
    fake(sessions=sessions, panes=panes)
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert mdt_tmux.select_target(views, "77").name == "vscode-20261204T101010Z-777"
    assert mdt_tmux.select_target(views, "vbpub") is not None


def test_go_switches_the_client_and_ends_the_empty_tab_session(fake, monkeypatch):
    sessions = [
        ("$1", "vscode-20261204T101010Z-777", 1700000000, 0, 1, 1, "/w"),
        ("$2", "vbpub-core", 1700000000, 0, 0, 1, "/w"),
    ]
    panes = [PANE_SHELL, ("$2", 1, 1, "%2", 7000, "zsh", "/w", 1, "w:~/w", 0)]
    tm = fake(sessions=sessions, panes=panes,
              clients=[("/dev/pts/38", "vscode-20261204T101010Z-777")])
    monkeypatch.setenv("TMUX", "/tmp/tmux-100/default,1,38")
    assert mdt_tmux.main(["go", "vbpub"]) == 0
    assert ["switch-client", "-t", "$2"] in tm.calls
    assert ["kill-session", "-t", "$1"] in tm.calls


def test_go_never_targets_a_session_that_holds_an_agent(fake):
    fake(panes=[PANE_AGENT])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert mdt_tmux.select_target(views, "claude") is None


def test_clean_dry_run_ends_nothing(fake, monkeypatch, capsys):
    tm = fake(panes=[PANE_SHELL])
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["clean", "--dry-run"]) == 0
    assert ["kill-session", "-t", "$1"] not in tm.calls
    assert "dry run" in capsys.readouterr().out


def test_clean_keeps_a_session_a_keep_entry_names(fake):
    tm = fake(panes=[PANE_SHELL], keep=["vscode-20261204T101010Z"])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert views[0].suggested is False
    assert mdt_tmux.main(["clean", "--yes", "--all"]) == 0
    assert ["kill-session", "-t", "$1"] not in tm.calls


def test_clean_reports_a_failed_session_end(fake, monkeypatch, capsys):
    tm = fake(panes=[PANE_SHELL], fail_kill=True)
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")

    assert mdt_tmux.main(["clean"]) == 1
    assert ["kill-session", "-t", "$1"] in tm.calls
    error = capsys.readouterr().err
    assert "failed" in error
    assert "session could not be ended" in error


def test_caller_session_id_matches_by_address_suffix(fake, monkeypatch):
    fake(clients=[("/dev/pts/38", "vscode-20261204T101010Z-777")])
    monkeypatch.setenv("TMUX", "/tmp/tmux-100/default,1,38")
    assert mdt_tmux.caller_session_id() == "$1"


def test_inside_a_session_falls_back_to_the_client_that_a_tmux_reports(fake, monkeypatch):
    fake(clients=[("/dev/pts/38", "vscode-20261204T101010Z-777")])
    monkeypatch.setenv("TMUX", "/tmp/tmux-100/default,1,38")
    assert mdt_tmux.inside_a_session() == (True, "$1")


def test_a_missing_server_is_reported_not_crash(fake, capsys):
    fake(listening=False)
    assert mdt_tmux.main(["list"]) == 0
    assert "no tmux server" in capsys.readouterr().out


def test_json_list_returns_an_empty_array_when_no_server_exists(fake, capsys):
    fake(listening=False)

    assert mdt_tmux.main(["list", "--json"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_the_hook_helper_quotes_its_path_in_the_hook_command():
    command = mdt_tmux.hook_command("detached")
    assert command.startswith('run-shell -b "')
    assert "detached" in command
    assert "#{q:hook_client}" in command


def test_the_hook_uses_format_variables_this_tmux_actually_expands():
    """hook_session_name/hook_session are empty on 3.7c; the real ones must come through.

    The record has to land as ts, event, session_name, session_id, client, pid,
    attached — an unresolvable variable shifts the fields and the history is
    silently misread.
    """
    command = mdt_tmux.hook_command("attached")
    assert "#{q:session_name}" in command and "#{q:session_id}" in command
    assert "hook_session_name" not in command and "hook_session}" not in command
    assert command.index("#{q:session_name}") < command.index("#{q:hook_client}")


def test_a_history_line_is_read_by_its_field_names(tmp_path, monkeypatch):
    monkeypatch.setenv("MDT_TMUX_STATE_DIR", str(tmp_path))
    (tmp_path / "history.db").write_text(
        "1\tclient-attached\tvbpub-core\t$2\t/dev/pts/35\t1932691\t1\n"
        "2\tclient-attached\t\t\t/dev/pts/35\t1930841\t1\n")
    events = mdt_tmux.read_history()
    first = events["client-attached"][0]
    assert (first["session_name"], first["session_id"]) == ("vbpub-core", "$2")
    assert first["client_addr"] == "/dev/pts/35"
    assert first["client_pid"] == "1932691"
    # A shifted/empty record is still read; only the address drives analysis.
    assert events["client-attached"][1]["client_addr"] == "/dev/pts/35"


def test_prune_dry_run_names_the_remnants_and_ends_nothing(fake, monkeypatch, capsys):
    tm = fake(panes=[PANE_SHELL])
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune", "--dry-run"]) == 0
    assert "would end" in capsys.readouterr().out
    assert ["kill-session", "-t", "$1"] not in tm.calls


def test_prune_ends_a_tab_session_whose_client_detached(fake, monkeypatch):
    tm = fake(panes=[PANE_SHELL],
              history={"attached": [{"session_name": "vscode-20261204T101010Z-777",
                                     "session_id": "$1", "client_addr": "35"}],
                       "detached": [{"client_addr": "35"}]})
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune"]) == 0
    assert ["kill-session", "-t", "$1"] in tm.calls


def test_prune_keeps_a_tab_whose_client_never_left(fake, monkeypatch):
    tm = fake(panes=[PANE_SHELL], clients=[("/dev/pts/35", "vscode-20261204T101010Z-777")],
              history={"attached": [{"session_name": "vscode-20261204T101010Z-777",
                                     "session_id": "$1", "client_addr": "35"}]})
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune"]) == 0
    assert ["kill-session", "-t", "$1"] not in tm.calls


def test_prune_never_ends_an_agent_or_a_keep_entry(fake, monkeypatch):
    tm = fake(panes=[PANE_AGENT])
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune"]) == 0
    tm = fake(panes=[PANE_SHELL], keep=["vscode-20261204T101010Z"])
    assert mdt_tmux.main(["prune"]) == 0
    assert ["kill-session", "-t", "$1"] not in tm.calls


def test_prune_leaves_a_named_controller_session_alone(fake, monkeypatch):
    tm = fake(sessions=[("$9", "vbpub-core", 1700000000, 0, 0, 1, "/w")],
              panes=[("$9", 1, 1, "%1", 7000, "zsh", "/w", 1, "w:~/w", 0)])
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune"]) == 0
    assert ["kill-session", "-t", "$9"] not in tm.calls


def test_prune_still_ends_a_remnant_whose_client_had_come_back_before(fake, monkeypatch):
    """History is never cleared: an old attach is not proof the client is back."""
    tm = fake(panes=[PANE_SHELL],
              history={"attached": [{"session_name": "vscode-20261204T101010Z-777",
                                     "session_id": "$1", "client_addr": "35"}],
                       "detached": [{"client_addr": "35"}]})
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune", "--quiet"]) == 0
    assert ["kill-session", "-t", "$1"] in tm.calls


def test_the_hook_helper_runs_prune_on_attach_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MDT_TMUX_STATE_DIR", str(tmp_path))
    mdt_tmux.write_hook_helper()
    body = (tmp_path / "hook").read_text()
    assert '[ "$event" = client-attached ]' in body
    assert "prune --quiet" in body
    assert (tmp_path / "hook").stat().st_mode & 0o111
    # The path must be quoted exactly once: `'\"path\"'` is a quoted literal
    # string, not a command, and the hook then silently prunes nothing.
    line = next(ln for ln in body.splitlines() if "prune --quiet" in ln)
    assert line.strip().startswith("'") and "'\"mdt-tmux'" not in line


def test_every_subcommand_builds_its_parser():
    """A parser broken by hand-editing fails at --help, not at the first real run."""
    for command in ("list", "clean", "go", "init", "prune", "help"):
        try:
            assert mdt_tmux.main([command, "--help"]) == 0
        except SystemExit as exc:                 # argparse exits 0 on --help
            assert exc.code == 0, command


def test_an_unnamed_agent_is_flagged_but_kept(fake):
    """The interview's flag: say the agent carries no name, never clean it."""
    fake(panes=[PANE_AGENT])
    view = mdt_tmux.build_views(mdt_tmux.list_sessions())[0]
    assert view.cls == "AGENT" and view.suggested is False
    assert mdt_tmux.holds(view) == "claude (unnamed)"


def test_a_named_agent_shows_its_name_not_the_unnamed_flag(fake):
    fake(panes=[PANE_SHELL], procs={
        7001: mdt_tmux.Proc(7001, 7000, 1, 1, "pts/1", -1, "S", 30, "claude --name vbpub-core")})
    view = mdt_tmux.build_views(mdt_tmux.list_sessions())[0]
    assert mdt_tmux.holds(view) == "claude vbpub-core"


def test_a_missing_tmux_binary_is_a_clear_error_not_a_crash(capsys, monkeypatch):
    """A broken MDT_TMUX_BIN must not look like "no server", nor traceback."""
    monkeypatch.setattr(mdt_tmux, "TMUX", "/nonexistent/tmux")
    with pytest.raises(SystemExit) as exit_info:
        mdt_tmux.list_sessions()
    assert exit_info.value.code and "no such file or directory" in str(exit_info.value.code)


def test_list_asks_for_one_output_format(fake, capsys):
    assert mdt_tmux.main(["list", "--json", "--all"]) == 2
    assert "--json and --all" in capsys.readouterr().err


def _gather_sessions(source_attached=0):
    return [
        ("$1", "vscode-20261204T101010Z-777", 1700000000, 0, 0, 1, "/workspaces/x"),
        ("$2", "vscode-20261204T101011Z-778", 1700000001, 0, source_attached, 1, "/workspaces/x"),
    ]


def _gather_panes():
    return [PANE_SHELL,
            ("$2", 1, 1, "%2", 7001, "zsh", "/workspaces/x", 1, "x:~/x", 0)]


def _gather_windows():
    return {"$1": [("@1", 1)], "$2": [("@2", 2)]}


def test_gather_dry_run_previews_windows_without_moving_them(fake, monkeypatch, capsys):
    tm = fake(sessions=_gather_sessions(), panes=_gather_panes(), windows=_gather_windows())
    monkeypatch.setattr(mdt_tmux, "inside_a_session", lambda: (True, "$1"))

    assert mdt_tmux.main(["gather", "$1", "--dry-run"]) == 0

    out = capsys.readouterr().out
    assert "Destination: $1" in out
    assert "1 window moved" in out
    assert "dry run" in out
    assert not any(call[0] in {"move-window", "link-window"} for call in tm.calls)


def test_gather_skips_attached_sources_by_default(fake, monkeypatch, capsys):
    tm = fake(sessions=_gather_sessions(source_attached=1), panes=_gather_panes(),
              windows=_gather_windows())
    monkeypatch.setattr(mdt_tmux, "inside_a_session", lambda: (True, "$1"))

    assert mdt_tmux.main(["gather", "$1", "--dry-run"]) == 0

    out = capsys.readouterr().out
    assert "attached; pass --include-attached to opt in" in out
    assert not any(call[0] in {"move-window", "link-window"} for call in tm.calls)


def test_gather_moves_confirmed_detached_windows_to_destination(fake, monkeypatch):
    tm = fake(sessions=_gather_sessions(), panes=_gather_panes(), windows=_gather_windows())
    monkeypatch.setattr(mdt_tmux, "inside_a_session", lambda: (True, "$1"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")

    assert mdt_tmux.main(["gather", "$1"]) == 0
    assert ["move-window", "-d", "-s", "$2:@2", "-t", "$1:"] in tm.calls


def test_gather_includes_attached_sources_only_when_requested(fake, monkeypatch):
    tm = fake(sessions=_gather_sessions(source_attached=1), panes=_gather_panes(),
              windows=_gather_windows())
    monkeypatch.setattr(mdt_tmux, "inside_a_session", lambda: (True, "$1"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")

    assert mdt_tmux.main(["gather", "$1", "--include-attached"]) == 0
    assert ["move-window", "-d", "-s", "$2:@2", "-t", "$1:"] in tm.calls


def test_go_names_its_candidates_by_name_and_time(fake):
    sessions = [("$1", "vscode-20261204T101010Z-777", 1700000000, 0, 0, 1, "/w"),
                ("$2", "vbpub-core", 1700000000, 0, 0, 1, "/w")]
    fake(sessions=sessions, panes=[PANE_SHELL, ("$2", 1, 1, "%2", 7000, "zsh", "/w", 1, "w:~/w", 0)])
    views = mdt_tmux.build_views(mdt_tmux.list_sessions())
    assert mdt_tmux.select_target(views, "vbpub-core") is not None
    assert mdt_tmux.select_target(views, "nope") is None


def test_clean_at_end_of_input_keeps_everything(fake, monkeypatch):
    tm = fake(panes=[PANE_SHELL])
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)

    def no_input(_prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", no_input)
    assert mdt_tmux.main(["clean"]) == 0
    assert ["kill-session", "-t", "$1"] not in tm.calls


def test_clean_dry_run_says_that_yes_was_ignored(fake, monkeypatch, capsys):
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    fake(panes=[PANE_SHELL])
    assert mdt_tmux.main(["clean", "--dry-run", "--yes"]) == 0
    assert "--yes would have ended" in capsys.readouterr().out


def test_prune_reports_a_session_it_could_not_end(fake, monkeypatch, capsys):
    class Refusing(FakeTmux):
        def __call__(self, args):
            if args[0] == "kill-session":
                return _Result(1, "", "can't find session")
            return super().__call__(args)
    tm = Refusing([SESSION], [PANE_SHELL])
    monkeypatch.setattr(mdt_tmux, "tmux_run", tm)
    monkeypatch.setattr(mdt_tmux, "snapshot", lambda: {})
    monkeypatch.setattr(mdt_tmux, "read_history", lambda: {})
    monkeypatch.setattr(mdt_tmux, "read_keep", lambda: [])
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr(mdt_tmux, "caller_session_id", lambda: None)
    assert mdt_tmux.main(["prune"]) == 1
    assert "could not end" in capsys.readouterr().err


def test_title_notice_only_counts_a_square_bracket_title():
    assert mdt_tmux.title_notice("[1] 12345") == "[1] 12345"
    assert mdt_tmux.title_notice("host:~/dir") == ""
    assert mdt_tmux.title_notice("") == ""
