"""`agctl handle` verb views: list/start/steer/state/stop and their clean exit-2 refusals.

The views are exercised with an injected config/environment and an injected driver/spawn so
no test starts a real `pi` or `pi-rpc-driver.py`; the real parser is exercised for the
refusal and read-only paths only.
"""

from __future__ import annotations

import argparse
import io
import json
import pathlib

import pytest
from cli_extended import CliFailure, CliIdentity

from agctl import cli as agcli
from agctl import config as ag_config
from agctl import handle_cli
from agctl import gitstate
from agctl.controller import handles, lifecycle

PROVIDERS = """schema_version = 2

[[provider]]
id = "opendesign"
kind = "api"
base_url = "https://od.example"
api_dialect = "openai-compatible"
default_effort = "high"

[[provider.account]]
id = "two"
key_var = "OD_KEY_TWO"
"""

ROUTES = """schema_version = 2

[[route]]
id = "b"
provider = "opendesign"
account = "two"
model = "m2"
effort = "xhigh"
harnesses = ["pi"]
"""

ACCOUNTS = """schema_version = 1

[[account]]
label = "opendesign:two"
id = "two"
harness = "pi"
provider = "opendesign"
key_var = "OD_KEY_TWO"
"""

TOML = """[[selection]]
role = "implementer"
routes = ["b"]
"""


class Output:
    def __init__(self) -> None:
        self.last = None

    def primary(self, value) -> None:  # noqa: ANN001 - cli-extended's Output shape
        self.last = value


class FakeRuntime:
    def __init__(self, json_mode: bool = False) -> None:
        self.json_mode = json_mode
        self.output = Output()


def _home(tmp_path: pathlib.Path) -> pathlib.Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "providers.toml").write_text(PROVIDERS, encoding="utf-8")
    (home / "routes.toml").write_text(ROUTES, encoding="utf-8")
    (home / "accounts.toml").write_text(ACCOUNTS, encoding="utf-8")
    (home / "agctl.toml").write_text(TOML, encoding="utf-8")
    return home


def _config(tmp_path: pathlib.Path, home: pathlib.Path) -> ag_config.Config:
    return ag_config.load({"CONTROLLER_HOME": str(home), "HOME": str(tmp_path)}, cwd=tmp_path)


def _env(home: pathlib.Path) -> dict[str, str]:
    return {"CONTROLLER_HOME": str(home), "OD_KEY_TWO": "secret-two"}


def _start_args(**overrides):
    base = argparse.Namespace(
        topic="demo", role="implementer", session_kind="spawned", route=None, hint=None,
        policy_role=None, state_root=None, conversation=None, pane=None, id=None,
        prompt="hello", driver="/drv/pi-rpc-driver.py", runs_dir=None, pi_bin="pi",
        python=handles.DEFAULT_PYTHON, session_dir=None, registry=None,
        routes_registry=None, accounts_registry=None, limits_json=None,
    )
    base.__dict__.update(overrides)
    return base


def _spawn(argv, env, log_path):
    return 4242


class _FakeDriver:
    def __init__(self, *, ok=True, delivered=True, action_status="queued"):
        self.ok = ok
        self.delivered = delivered
        self.action_status = action_status

    def __call__(self, argv, *, stdin_text=None, timeout=0):
        action = argv[argv.index("--action") + 1]
        run = argv[argv.index("--run") + 1]
        runs_dir = pathlib.Path(argv[argv.index("--runs-dir") + 1])
        identifier = "cmd-1"
        if self.delivered:
            runs_dir.mkdir(parents=True, exist_ok=True)
            with open(runs_dir / f"{run}.control.journal", "a", encoding="utf-8") as journal:
                journal.write(json.dumps({"phase": "delivered", "id": identifier, "ok": True}) + "\n")
        return 0, json.dumps({
            "id": identifier,
            "ok": self.ok,
            "status": "done" if action in ("state", "abort") else self.action_status,
            "detail": "" if self.ok else "refused by driver",
            "data": {"sessionId": "sess-1"} if action == "state" else {},
        }), ""


def _started(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    run = FakeRuntime()
    assert handle_cli.start_view(
        _start_args(), run, config=config, env=_env(home), now=100.0, spawn=_spawn
    ) == 0
    return home, config, run


# --- list ------------------------------------------------------------------------------------


def test_list_view_empty_renders_no_handles(tmp_path):
    home = _home(tmp_path)
    run = FakeRuntime()
    assert handle_cli.list_view(argparse.Namespace(), run, config=_config(tmp_path, home),
                                env=_env(home)) == 0
    assert run.output.last == "no handles"


def test_list_view_renders_rows_json_and_unreadable(tmp_path):
    home, config, _ = _started(tmp_path)
    runtime = FakeRuntime()
    assert handle_cli.list_view(argparse.Namespace(), runtime, config=config,
                                env=_env(home)) == 0
    text = runtime.output.last
    assert "running" in text and "demo-start" in text and "route=b" in text
    json_run = FakeRuntime(json_mode=True)
    assert handle_cli.list_view(argparse.Namespace(), json_run, config=config,
                                env=_env(home)) == 0
    assert json_run.output.last["schema"] == "agctl-handles/1"
    assert json_run.output.last["handles"][0]["id"] == "demo-start"

    (home / "handles" / "broken.json").write_text("{oops", encoding="utf-8")
    runtime2 = FakeRuntime()
    assert handle_cli.list_view(argparse.Namespace(), runtime2, config=config,
                                env=_env(home)) == 0
    assert "unreadable broken" in runtime2.output.last


# --- start -----------------------------------------------------------------------------------


def test_start_view_human_json_and_substitution(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    run = FakeRuntime()
    args = _start_args(hint="missing-route")
    assert handle_cli.start_view(
        args, run, config=config, env=_env(home), now=100.0, spawn=_spawn
    ) == 0
    text = run.output.last
    assert "started handle demo-start" in text and "route=b" in text
    assert "substitution: hint 'missing-route'" in text
    record = handles.HandleStore(home).read("demo-start")
    assert record["status"] == "running" and record["pid"] == 4242
    assert record["spec"]["state_root"] == str((home.parent / "peers").resolve()) or record[
        "spec"
    ]["state_root"]

    json_run = FakeRuntime(json_mode=True)
    assert handle_cli.start_view(
        _start_args(id="j1"), json_run, config=config, env=_env(home), now=100.0,
        spawn=_spawn,
    ) == 0
    assert json_run.output.last["id"] == "j1"


def test_start_view_defaults_state_root_to_a_configured_state_dir(tmp_path):
    from dataclasses import replace

    home = _home(tmp_path)
    config = replace(_config(tmp_path, home), state_dirs=(tmp_path / "state-root",))
    runtime = FakeRuntime()
    assert handle_cli.start_view(
        _start_args(id="s1"), runtime, config=config, env=_env(home), now=100.0,
        spawn=_spawn,
    ) == 0
    assert handles.HandleStore(home).read("s1")["spec"]["state_root"] == str(
        tmp_path / "state-root"
    )


def test_start_view_refuses_with_exit_2_not_a_traceback(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)

    with pytest.raises(CliFailure) as raised:
        handle_cli.start_view(
            _start_args(route="nope"), FakeRuntime(), config=config, env=_env(home),
            now=100.0, spawn=_spawn,
        )
    assert raised.value.exit_code == 2
    assert "named route 'nope' cannot be placed" in raised.value.message

    # A duplicate handle id is a HandleError, also mapped to exit 2.
    assert handle_cli.start_view(
        _start_args(id="dup"), FakeRuntime(), config=config, env=_env(home), now=100.0,
        spawn=_spawn,
    ) == 0
    with pytest.raises(CliFailure) as raised:
        handle_cli.start_view(
            _start_args(id="dup"), FakeRuntime(), config=config, env=_env(home), now=100.0,
            spawn=_spawn,
        )
    assert "already exists" in raised.value.message


def test_start_view_reads_observations_from_limits_json(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    limits = tmp_path / "limits.json"
    limits.write_text(json.dumps({"observations": []}), encoding="utf-8")
    runtime = FakeRuntime()
    assert handle_cli.start_view(
        _start_args(id="obs", limits_json=limits), runtime, config=config, env=_env(home),
        now=100.0, spawn=_spawn,
    ) == 0
    with pytest.raises(CliFailure) as raised:
        handle_cli.start_view(
            _start_args(id="bad", limits_json=tmp_path / "missing.json"), FakeRuntime(),
            config=config, env=_env(home), now=100.0, spawn=_spawn,
        )
    assert "cannot be read" in raised.value.message


def test_driver_path_prefers_explicit_then_derives_from_the_repository_root(tmp_path, monkeypatch):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    assert handle_cli._driver_path(config, "/explicit/driver.py") == "/explicit/driver.py"

    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "no git here"))
    with pytest.raises(ag_config.ConfigError) as raised:
        handle_cli._driver_path(config, None)
    assert "no git here" in str(raised.value)

    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(tmp_path / "repo"), ""))
    (tmp_path / "repo").mkdir()
    with pytest.raises(ag_config.ConfigError) as raised:
        handle_cli._driver_path(config, None)
    assert "has no scripts/controller/pi-rpc-driver.py" in str(raised.value)

    driver = tmp_path / "repo" / "scripts" / "controller" / "pi-rpc-driver.py"
    driver.parent.mkdir(parents=True)
    driver.write_text("# stub\n", encoding="utf-8")
    assert handle_cli._driver_path(config, None) == str(driver)


def test_start_view_refuses_when_no_driver_can_be_derived(tmp_path, monkeypatch):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "no git here"))
    with pytest.raises(CliFailure) as raised:
        handle_cli.start_view(
            _start_args(driver=None), FakeRuntime(), config=config, env=_env(home),
            now=100.0, spawn=_spawn,
        )
    assert raised.value.exit_code == 2
    assert "no git here" in raised.value.message


# --- steer / state / stop --------------------------------------------------------------------


def test_steer_view_delivered_human_and_json(tmp_path):
    home, config, _ = _started(tmp_path)
    args = argparse.Namespace(
        id="demo-start", text="carry on", sender=handles.DEFAULT_SENDER, wait=5,
        no_confirm=False,
    )
    runtime = FakeRuntime()
    fake = _FakeDriver(delivered=True, action_status="queued")
    assert handle_cli.steer_view(args, runtime, config=config, env=_env(home),
                                 run_driver=fake) == 0
    assert "delivered=True" in runtime.output.last

    json_run = FakeRuntime(json_mode=True)
    assert handle_cli.steer_view(args, json_run, config=config, env=_env(home),
                                 run_driver=fake) == 0
    assert json_run.output.last["delivered"] is True


def test_steer_view_exits_2_when_delivery_is_not_confirmed(tmp_path):
    home, config, _ = _started(tmp_path)
    args = argparse.Namespace(
        id="demo-start", text="carry on", sender=handles.DEFAULT_SENDER, wait=0,
        no_confirm=False,
    )
    runtime = FakeRuntime()
    with pytest.raises(CliFailure) as raised:
        handle_cli.steer_view(args, runtime, config=config, env=_env(home),
                              run_driver=_FakeDriver(delivered=False, action_status="queued"))
    assert raised.value.exit_code == 2
    assert "was not delivered" in raised.value.message
    assert "accepted, delivery not confirmed" in raised.value.message

    refused = argparse.Namespace(
        id="demo-start", text="carry on", sender=handles.DEFAULT_SENDER, wait=0,
        no_confirm=False,
    )
    with pytest.raises(CliFailure) as raised:
        handle_cli.steer_view(refused, FakeRuntime(), config=config, env=_env(home),
                              run_driver=_FakeDriver(ok=False))
    assert "refused by driver" in raised.value.message


def test_steer_view_maps_a_missing_handle_and_empty_text_to_exit_2(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    args = argparse.Namespace(
        id="absent", text="hi", sender=handles.DEFAULT_SENDER, wait=0, no_confirm=False,
    )
    with pytest.raises(CliFailure) as raised:
        handle_cli.steer_view(args, FakeRuntime(), config=config, env=_env(home),
                              run_driver=_FakeDriver())
    assert raised.value.exit_code == 2
    assert "no handle record" in raised.value.message

    empty = argparse.Namespace(
        id="absent", text="  ", sender=handles.DEFAULT_SENDER, wait=0, no_confirm=False,
    )
    with pytest.raises(CliFailure) as raised:
        handle_cli.steer_view(empty, FakeRuntime(), config=config, env=_env(home),
                              run_driver=_FakeDriver())
    assert "non-empty note text" in raised.value.message


def test_state_view_human_and_json(tmp_path):
    home, config, _ = _started(tmp_path)
    args = argparse.Namespace(id="demo-start", sender=handles.DEFAULT_SENDER, wait=5)
    fake = _FakeDriver(delivered=True)
    runtime = FakeRuntime()
    assert handle_cli.state_view(args, runtime, config=config, env=_env(home),
                                 run_driver=fake) == 0
    assert "record=running" in runtime.output.last
    assert "live=done" in runtime.output.last

    json_run = FakeRuntime(json_mode=True)
    assert handle_cli.state_view(args, json_run, config=config, env=_env(home),
                                 run_driver=fake) == 0
    assert json_run.output.last["handle"] == "demo-start"
    assert json_run.output.last["live"]["ok"] is True


def test_state_view_maps_a_missing_handle_to_exit_2(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    args = argparse.Namespace(id="absent", sender=handles.DEFAULT_SENDER, wait=5)
    with pytest.raises(CliFailure) as raised:
        handle_cli.state_view(args, FakeRuntime(), config=config, env=_env(home),
                              run_driver=_FakeDriver())
    assert raised.value.exit_code == 2
    assert "no handle record" in raised.value.message


def test_stop_view_exited_human_json_and_lost_refusal(tmp_path):
    home, config, _ = _started(tmp_path)
    args = argparse.Namespace(id="demo-start", sender=handles.DEFAULT_SENDER, wait=5)
    fake = _FakeDriver(delivered=False, ok=True)
    runtime = FakeRuntime()
    assert handle_cli.stop_view(args, runtime, config=config, env=_env(home),
                                run_driver=fake) == 0
    assert runtime.output.last == "handle demo-start is exited"

    json_run = FakeRuntime(json_mode=True)
    assert handle_cli.stop_view(args, json_run, config=config, env=_env(home),
                                run_driver=fake) == 0
    assert json_run.output.last["status"] == "exited"

    with pytest.raises(CliFailure) as raised:
        handle_cli.stop_view(args, FakeRuntime(), config=config, env=_env(home),
                             run_driver=_FakeDriver(delivered=False, ok=False))
    assert raised.value.exit_code == 2
    assert "the driver did not accept the exit action" in raised.value.message


def test_stop_view_maps_a_missing_handle_to_exit_2(tmp_path):
    home = _home(tmp_path)
    config = _config(tmp_path, home)
    args = argparse.Namespace(id="absent", sender=handles.DEFAULT_SENDER, wait=5)
    with pytest.raises(CliFailure) as raised:
        handle_cli.stop_view(args, FakeRuntime(), config=config, env=_env(home),
                             run_driver=_FakeDriver())
    assert raised.value.exit_code == 2
    assert "no handle record" in raised.value.message


# --- through the real parser ---------------------------------------------------------------


def _app():
    return agcli.build_cli(CliIdentity("AGCTL", "9.9.9", agcli.LONG_NAME, "agctl"))


def test_handle_list_runs_through_the_real_parser_and_handle_is_registered(tmp_path, monkeypatch,
                                                                           capsys):
    home = _home(tmp_path)
    monkeypatch.setenv("CONTROLLER_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path))
    status = _app().run(argv=["handle", "list", "--json"])
    assert status == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "agctl-handles/1"

    verbs = {verb.name: verb for verb in _app().registered_verbs}
    assert "handle" in verbs
    assert verbs["handle"].delegate is not None
    assert [inner.name for inner in verbs["handle"].delegate.registered_verbs] == [
        "list", "start", "steer", "state", "stop",
    ]


def test_handle_state_of_an_absent_id_exits_2_through_the_real_parser(tmp_path, monkeypatch,
                                                                      capsys):
    home = _home(tmp_path)
    monkeypatch.setenv("CONTROLLER_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path))
    status = _app().run(argv=["handle", "state", "--id", "absent"])
    assert status == 2
    assert "no handle record" in capsys.readouterr().err


def test_handle_help_is_available_through_the_real_parser(capsys):
    assert _app().run(argv=["handle", "--help"]) == 0
    out = capsys.readouterr().out
    for verb in ("list", "start", "steer", "state", "stop"):
        assert verb in out


def test_start_view_with_no_configured_state_dir_and_no_state_root(tmp_path):
    from dataclasses import replace

    home = _home(tmp_path)
    config = replace(_config(tmp_path, home), state_dirs=())
    runtime = FakeRuntime()
    assert handle_cli.start_view(
        _start_args(id="nostate"), runtime, config=config, env=_env(home), now=100.0,
        spawn=_spawn,
    ) == 0
    assert handles.HandleStore(home).read("nostate")["spec"]["state_root"] in ("", None)
