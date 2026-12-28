"""AGC-84 placement handle: dry resolution == launch tuple, the handle store, and steering.

The driver boundary is injected (`run_driver` / `spawn`), so no test starts a real `pi` or a
real driver: a fake driver writes the driver's `results/<id>.json` and journal lines the
real `pi-rpc-driver.py` writes.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib

import pytest

from agctl import config as ag_config
from agctl import controller as controller_api
from agctl import harnesses
from agctl import providers as provider_registry
from agctl import routes as route_registry
from agctl import accounts as account_registry
from agctl import selection as selector
from agctl.config import ConfigError
from agctl.controller import handles, lifecycle

PROVIDERS = """schema_version = 2

[[provider]]
id = "opendesign"
kind = "api"
base_url = "https://od.example"
api_dialect = "openai-compatible"
default_effort = "high"

[[provider.account]]
id = "one"
key_var = "OD_KEY_ONE"

[[provider.account]]
id = "two"
key_var = "OD_KEY_TWO"

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"

[[provider.account]]
id = "sub"
auth_home = "{home}/sub-agent"
"""

ROUTES = """schema_version = 2

[[route]]
id = "a"
provider = "opendesign"
account = "one"
model = "m1"
effort = "high"
harnesses = ["pi"]

[[route]]
id = "b"
provider = "opendesign"
account = "two"
model = "m2"
effort = "xhigh"
harnesses = ["pi"]

[[route]]
id = "sub-xhigh"
provider = "openai-codex"
account = "sub"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]
"""

ACCOUNTS = """schema_version = 1

[[account]]
label = "opendesign:one"
id = "one"
harness = "pi"
provider = "opendesign"
key_var = "OD_KEY_ONE"

[[account]]
label = "opendesign:two"
id = "two"
harness = "pi"
provider = "opendesign"
key_var = "OD_KEY_TWO"

[[account]]
label = "codex:sub"
id = "sub"
harness = "pi"
provider = "openai-codex"
auth_home = "{home}/sub-agent"
"""

TOML = """[[selection]]
role = "implementer"
routes = ["a", "b"]

[[selection]]
role = "reviewer"
routes = ["a", "b", "sub-xhigh"]
"""


def _tree(tmp_path: pathlib.Path):
    home = tmp_path / "home"
    home.mkdir()
    agent = home / "sub-agent"
    agent.mkdir()
    (agent / "auth.json").write_text("{}", encoding="utf-8")
    (home / "providers.toml").write_text(PROVIDERS.format(home=home), encoding="utf-8")
    (home / "routes.toml").write_text(ROUTES, encoding="utf-8")
    (home / "accounts.toml").write_text(ACCOUNTS.format(home=home), encoding="utf-8")
    (home / "agctl.toml").write_text(TOML, encoding="utf-8")
    config = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)
    providers = provider_registry.load(home / "providers.toml")
    routes = route_registry.load(home / "routes.toml", providers)
    accounts = account_registry.load(home / "accounts.toml")
    return home, config, providers, routes, accounts


def _inputs(tmp_path, home, config, providers, routes, accounts, *, env=None, observations=()):
    return lifecycle.Inputs(
        config=config,
        providers=providers,
        routes=routes,
        accounts=accounts,
        environment={"OD_KEY_ONE": "secret-one", "OD_KEY_TWO": "secret-two"} if env is None else env,
        observations=observations,
        now=100.0,
    )


def _request(**overrides):
    base = dict(
        operation="start",
        topic="demo",
        role="implementer",
        session_kind="spawned",
        route=None,
        hint=None,
        policy_role=None,
        state_root="/state",
        conversation=None,
        pane=None,
    )
    base.update(overrides)
    return lifecycle.LaunchRequest(**base)


def _window(used: float, resets_at: float):
    from agctl import limits

    return limits.Window(used_percent=used, window_minutes=300, resets_at=resets_at)


def _obs(account: str, primary):
    from agctl import limits

    return limits.Observation(
        account=account, source="test", observed_at=100.0, primary=primary,
        secondary=None, detail=None,
    )


# --- the AGC-84 structural test: dry resolution == the selection tuple --------------------


def test_handle_tuple_equals_resolve_output_for_the_same_request(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    request = _request(role="reviewer")
    spec = lifecycle.build_launch_spec(request, inputs)

    policy = {p.role: p for p in config.selection}["reviewer"]
    dialects = {pid: p.api_dialect for pid, p in providers.providers.items()}
    decision = selector.select(
        routes, accounts, policy, dialects,
        observations=(), environment=inputs.environment, now=100.0, requested=None,
    )
    assert decision.selected == spec.route
    route = routes.routes[decision.selected]
    assert spec.tuple() == (decision.selected, route.provider, route.account, route.model, route.effort)
    assert spec.harness == "pi"
    assert spec.selection_source == decision.source


def test_named_route_exhausted_refuses_naming_both_ask_and_obstacle(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(
        tmp_path, home, config, providers, routes, accounts,
        observations=(_obs("opendesign:one", _window(100.0, 500.0)),),
    )
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(route="a"), inputs)
    message = str(raised.value)
    assert "'a'" in message and "exhausted" in message


def test_named_non_default_available_route_is_honoured_not_substituted(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(role="reviewer", route="sub-xhigh"), inputs)
    assert spec.route == "sub-xhigh"
    assert spec.effort == "xhigh"
    assert spec.model == "gpt-6-luna"
    assert spec.selection_source == "hint"
    assert spec.substitution is None


def test_hint_with_exhausted_candidate_substitutes_and_reports_the_change(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(
        tmp_path, home, config, providers, routes, accounts,
        observations=(_obs("opendesign:one", _window(100.0, 500.0)),),
    )
    spec = lifecycle.build_launch_spec(_request(hint="a"), inputs)
    assert spec.route == "b"
    assert spec.substitution is not None
    assert "'a'" in spec.substitution and "exhausted" in spec.substitution


def test_unreadable_provider_fact_still_places_with_unknown_allowance_label(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    # No observations at all: the allowance is UNKNOWN and stays eligible, labelled.
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(), inputs)
    assert spec.route in ("a", "b")


def test_both_account_kinds_carry_credential_data_and_never_material(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    subscription = lifecycle.build_launch_spec(_request(role="reviewer", route="sub-xhigh"), inputs)
    assert subscription.credential.home is not None
    assert subscription.credential.key_var is None
    keyed = lifecycle.build_launch_spec(_request(route="b"), inputs)
    assert keyed.credential.key_var == "OD_KEY_TWO"
    assert keyed.credential.home is None
    for spec in (subscription, keyed):
        blob = json.dumps(spec.as_dict())
        assert "secret-one" not in blob and "secret-two" not in blob


def test_role_session_kind_and_operation_are_validated(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    with pytest.raises(ConfigError, match="role"):
        lifecycle.build_launch_spec(_request(role="nope"), inputs)
    with pytest.raises(ConfigError, match="session_kind"):
        lifecycle.build_launch_spec(_request(session_kind="nope"), inputs)
    with pytest.raises(ConfigError, match="operation"):
        lifecycle.build_launch_spec(_request(operation="nope"), inputs)
    with pytest.raises(ConfigError, match="topic"):
        lifecycle.build_launch_spec(_request(topic=" "), inputs)
    with pytest.raises(ConfigError, match="both"):
        lifecycle.build_launch_spec(_request(route="a", hint="b"), inputs)


def test_harness_adapter_table_and_refusals():
    from agctl import harnesses

    pi = harnesses.get("pi")
    assert pi.supported and pi.capabilities["steer"]
    for name in ("claude", "codex", "opencode"):
        adapter = harnesses.get(name)
        assert not adapter.supported
        with pytest.raises(ConfigError) as raised:
            adapter.require("launch")
        assert name in str(raised.value)
    with pytest.raises(ConfigError, match="unknown"):
        harnesses.get("unknown")


# --- the handle store, steering, state, exit ---------------------------------------------


class _FakeDriver:
    """Mimics the pi-rpc-driver `send` result + journal lines for a handle run."""

    def __init__(self, home: pathlib.Path) -> None:
        self.calls: list[list[str]] = []
        self.seen_stdin: list[str | None] = []
        self.results_dir = home / "runs"

    def __call__(self, argv, *, stdin_text=None, timeout=0):
        self.calls.append(list(argv))
        self.seen_stdin.append(stdin_text)
        action = argv[argv.index("--action") + 1]
        run = argv[argv.index("--run") + 1]
        runs_dir = pathlib.Path(argv[argv.index("--runs-dir") + 1])
        identifier = "cmd-1"
        result = {
            "id": identifier,
            "ok": True,
            "status": "queued" if action == "steer" else "done",
            "detail": "queued" if action == "steer" else "",
            "data": {"sessionId": "sess-1", "isStreaming": False} if action == "state" else {},
        }
        (runs_dir / f"{run}.control.journal").parent.mkdir(parents=True, exist_ok=True)
        with open(runs_dir / f"{run}.control.journal", "a", encoding="utf-8") as journal:
            journal.write(
                json.dumps({"phase": "delivered", "id": identifier, "ok": True}) + "\n"
            )
        return 0, json.dumps(result), ""


def _spawn(argv, env, log_path):
    return 4242


def test_handle_start_steer_state_exit_and_reconnect(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = handles.HandleStore(tmp_path / "controller-home")
    seen_env: dict[str, str] = {}

    def spawn(argv, env, log_path):
        seen_env.update(env)
        return 4242

    record = handles.start(
        store,
        "demo-impl",
        spec,
        prompt="hello",
        runs_dir=tmp_path / "runs",
        driver="/drv/pi-rpc-driver.py",
        env={"OD_KEY_TWO": "secret-two"},
        spawn=spawn,
    )
    assert record["status"] == "running"
    assert record["pid"] == 4242
    assert record["protocol_version"] == handles.PROTOCOL_VERSION
    assert seen_env["OD_KEY_TWO"] == "secret-two"
    assert "secret-two" not in json.dumps(record)
    stored = store.read("demo-impl")
    assert stored["spec"]["effort"] == spec.effort

    fake = _FakeDriver(tmp_path)
    receipt = handles.steer(store, "demo-impl", "carry on", wait=5, run_driver=fake)
    assert receipt["accepted"] and receipt["delivered"] and receipt["command_id"] == "cmd-1"
    assert fake.seen_stdin[-1] == "carry on"
    assert "--action" in fake.calls[-1] and "steer" in fake.calls[-1]

    # Reconnect: a fresh store instance (another process) reads the same record.
    reconnect = handles.HandleStore(tmp_path / "controller-home")
    snapshot = handles.state(reconnect, "demo-impl", run_driver=fake)
    assert snapshot["record"]["id"] == "demo-impl"
    assert snapshot["live"]["ok"] and snapshot["live"]["data"]["sessionId"] == "sess-1"

    exited = handles.exit_handle(reconnect, "demo-impl", run_driver=fake)
    assert exited["status"] == "exited"
    assert "abort" in fake.calls[-1]


def test_corrupt_record_refusal_and_duplicate_create(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = handles.HandleStore(tmp_path / "ch")
    record = handles.start(
        store, "h1", spec, prompt="p", runs_dir=tmp_path / "runs",
        driver="/d.py", env={"OD_KEY_TWO": "x"}, spawn=_spawn,
    )
    with pytest.raises(handles.HandleError, match="already exists"):
        store.create(record)
    store.path("h1").write_text("{not json", encoding="utf-8")
    with pytest.raises(handles.HandleError, match="cannot read"):
        store.read("h1")
    store.path("h1").write_text(json.dumps({"schema": "other"}), encoding="utf-8")
    with pytest.raises(handles.HandleError, match="not a agctl-handle/1"):
        store.read("h1")
    rows = store.list()
    assert rows and rows[0]["status"] == "unreadable"
    with pytest.raises(handles.HandleError, match="invalid handle id"):
        store.read("../escape")


# --- lifecycle refusal paths -----------------------------------------------------------------


def test_policy_for_an_undeclared_role_refuses(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(policy_role="nope"), inputs)
    assert "no [[selection]] policy declares role 'nope'" in str(raised.value)


def test_named_route_not_declared_refuses(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(route="missing"), inputs)
    assert "named route 'missing' cannot be placed" in str(raised.value)
    assert "does not declare" in str(raised.value)


def test_named_route_declared_but_not_a_policy_candidate_is_honoured(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(role="implementer", route="sub-xhigh"), inputs)
    assert spec.route == "sub-xhigh"
    assert spec.selection_source == "hint"


def test_hint_that_can_be_served_is_used_without_substitution(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(hint="a"), inputs)
    assert spec.route == "a"
    assert spec.substitution is None


def test_hint_undeclared_with_no_placeable_fallback_refuses(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(
        tmp_path, home, config, providers, routes, accounts,
        observations=(
            _obs("opendesign:one", _window(100.0, 500.0)),
            _obs("opendesign:two", _window(100.0, 500.0)),
        ),
    )
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(hint="ghost"), inputs)
    assert "hint 'ghost' could not be honoured" in str(raised.value)
    assert "no policy route can be placed" in str(raised.value)


def test_no_route_can_be_placed_without_hint_refuses(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(
        tmp_path, home, config, providers, routes, accounts,
        observations=(
            _obs("opendesign:one", _window(100.0, 500.0)),
            _obs("opendesign:two", _window(100.0, 500.0)),
        ),
    )
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(), inputs)
    assert "no route can be placed for role 'implementer'" in str(raised.value)


def test_declared_route_whose_account_label_is_undeclared_refuses(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    # Drop `codex:sub` from the loaded accounts registry: the route still loads from the
    # provider registry, but the account label the route spells is not declared.
    without = account_registry.AccountRegistry(
        path=accounts.path,
        accounts={k: v for k, v in accounts.accounts.items() if k != "codex:sub"},
    )
    inputs = _inputs(tmp_path, home, config, providers, routes, without)
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(role="implementer", route="sub-xhigh"), inputs)
    assert "codex:sub" in str(raised.value)
    assert "declared labels are" in str(raised.value)


def test_route_with_no_placement_harness_and_account_harness_mismatch_refuse(tmp_path):
    from agctl.accounts import Account, AccountRegistry
    from agctl.routes import Route, RouteRegistry

    home, config, providers, routes, accounts = _tree(tmp_path)
    spec_source = lifecycle.build_launch_spec(_request(route="b"), _inputs(
        tmp_path, home, config, providers, routes, accounts
    ))
    no_harness_route = Route(
        id="x", provider="opendesign", account="two", model="m2", effort="high",
        harnesses=("opencode",),
    )
    routes_x = RouteRegistry(
        path=routes.path, routes={**routes.routes, "x": no_harness_route}
    )
    inputs_x = _inputs(tmp_path, home, config, providers, routes_x, accounts)
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(role="implementer", route="x"), inputs_x)
    assert "none of the placement harnesses" in str(raised.value)

    mismatched = Account(
        id="two", label="opendesign:two", harness="codex", provider="opendesign",
        auth_home=None, key_var="OD_KEY_TWO", env_file=None, credential_file="auth.json",
    )
    accounts_x = AccountRegistry(
        path=accounts.path,
        accounts={**accounts.accounts, "opendesign:two": mismatched},
    )
    inputs_m = _inputs(tmp_path, home, config, providers, routes, accounts_x)
    with pytest.raises(ConfigError) as raised:
        lifecycle.build_launch_spec(_request(route="b"), inputs_m)
    assert "declares harness 'codex'" in str(raised.value)
    assert spec_source.route == "b"


# --- adapter capabilities and the Pi adapter functions ----------------------------------------


def test_adapter_require_undeclared_and_disabled_capability_refuse():
    from agctl.harnesses import Adapter

    partial = Adapter("demo", {"launch": True, "steer": False}, supported=True)
    with pytest.raises(ConfigError) as raised:
        partial.require("compact")
    assert "capability 'compact' is not declared" in str(raised.value)
    with pytest.raises(ConfigError) as raised:
        partial.require("steer")
    assert "does not offer 'steer'" in str(raised.value)
    assert "not implemented" in str(raised.value)


def test_pi_provider_token_environment_child_resume_and_readiness(tmp_path):
    from agctl.controller.lifecycle import Credential
    from agctl.harnesses import pi as pi_adapter

    sub_cred = Credential(
        account="codex:sub", harness="pi", provider="openai-codex",
        home="/agent/sub", key_var=None, env_file=None, credential_file="auth.json",
    )
    key_cred = Credential(
        account="opendesign:one", harness="pi", provider="opendesign",
        home=None, key_var="OD_KEY_ONE", env_file=None, credential_file="auth.json",
    )
    empty_cred = Credential(
        account="x:y", harness="pi", provider="p",
        home=None, key_var=None, env_file=None, credential_file="auth.json",
    )
    assert pi_adapter.provider_token(sub_cred) == "openai-codex"
    assert pi_adapter.provider_token(key_cred) == "opendesign_one"
    with pytest.raises(ConfigError, match="neither a credential home nor a key_var"):
        pi_adapter.provider_token(empty_cred)

    base = {"HOME": "/home/x", "PI_CODING_AGENT_DIR": "/stale"}
    sub_env = pi_adapter.environment(sub_cred, base)
    assert sub_env["PI_CODING_AGENT_DIR"] == "/agent/sub"
    assert base["PI_CODING_AGENT_DIR"] == "/stale"  # never mutates the caller's mapping
    env_file = tmp_path / "secrets.env"
    env_file.write_text("OD_KEY_ONE=from-file\n", encoding="utf-8")
    file_cred = dataclasses.replace(key_cred, env_file=str(env_file))
    resolved = pi_adapter.environment(file_cred, base)
    assert resolved["OD_KEY_ONE"] == "from-file"
    with pytest.raises(ConfigError, match="no credential source"):
        pi_adapter.environment(empty_cred, base)

    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    sub_spec = lifecycle.build_launch_spec(_request(role="reviewer", route="sub-xhigh"), inputs)
    key_spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    sub_argv = pi_adapter.child_argv(sub_spec, session_dir="/sess", pi_bin="/bin/pi")
    assert sub_argv[0] == "/bin/pi"
    assert sub_argv[sub_argv.index("--session-dir") + 1] == "/sess"
    conv_spec = dataclasses.replace(key_spec, conversation="conv-7")
    argv = pi_adapter.child_argv(conv_spec)
    assert argv[argv.index("--session") + 1] == "conv-7"
    resumed = pi_adapter.resume_argv(key_spec, conversation="conv-9")
    assert resumed[resumed.index("--session") + 1] == "conv-9"

    with pytest.raises(ConfigError, match="needs the account record"):
        pi_adapter.readiness(key_spec, env={})
    sub_account = accounts.accounts["codex:sub"]
    calls = []

    def run(argv, env):
        calls.append((argv, env))
        return 0, json.dumps({"status": "ready", "authType": "oauth"})

    ready = pi_adapter.readiness(
        sub_spec, env={"HOME": "/h"}, account=sub_account, run=run
    )
    assert ready.status == "ready" and ready.auth_type == "oauth"
    assert calls and calls[0][1]["PI_CODING_AGENT_DIR"] == sub_account.auth_home
    assert "openai-codex" in calls[0][0]

    key_account = accounts.accounts["opendesign:two"]
    key_ready = pi_adapter.readiness(key_spec, env={"OD_KEY_TWO": "secret"}, account=key_account)
    assert key_ready.status == "ready" and key_ready.auth_type == "api-key"
    assert key_ready.detail is None and key_ready.agent_dir is None
    key_missing = pi_adapter.readiness(key_spec, env={}, account=key_account)
    assert key_missing.status == "not-configured"
    assert key_missing.auth_type is None
    assert "OD_KEY_TWO" in (key_missing.detail or "")


# --- handle store edge paths ------------------------------------------------------------------


def test_handle_store_missing_exists_version_id_and_empty_list(tmp_path):
    store = handles.HandleStore(tmp_path / "ch")
    assert store.list() == []
    with pytest.raises(handles.HandleError, match="no handle record at"):
        store.read("absent")
    assert store.exists("absent") is False
    record = {"schema": handles.SCHEMA, "id": "h", "protocol_version": handles.PROTOCOL_VERSION}
    created = store.write(record)
    assert store.exists("h") is True
    assert created["updated"]
    wrong_version = dict(record, protocol_version=2)
    store.path("h").write_text(json.dumps(wrong_version), encoding="utf-8")
    with pytest.raises(handles.HandleError, match="protocol version 2"):
        store.read("h")
    wrong_id = dict(record, id="other")
    store.path("h").write_text(json.dumps(wrong_id), encoding="utf-8")
    with pytest.raises(handles.HandleError, match="does not match"):
        store.read("h")


def test_write_record_cleans_its_tempfile_when_replace_fails(tmp_path, monkeypatch):
    store = handles.HandleStore(tmp_path / "ch")
    record = {"schema": handles.SCHEMA, "id": "h", "protocol_version": handles.PROTOCOL_VERSION}

    def broken_replace(source, target):
        raise RuntimeError("replace failed")

    monkeypatch.setattr(handles.os, "replace", broken_replace)
    with pytest.raises(RuntimeError):
        store.write(record)
    assert list((tmp_path / "ch" / "handles").glob("*.tmp")) == []

    def broken_unlink(path):
        raise FileNotFoundError(path)

    monkeypatch.setattr(handles.os, "unlink", broken_unlink)
    with pytest.raises(RuntimeError):
        store.write(record)


def test_parse_result_rejects_missing_or_non_dict_receipts():
    assert handles._parse_result(0, 'noise\n{"ok": true}\n', "") == {"ok": True}
    with pytest.raises(handles.HandleError, match="exit 3"):
        handles._parse_result(3, "not json", "driver said no")
    with pytest.raises(handles.HandleError, match="no detail"):
        handles._parse_result(1, "[1, 2]", "")
    with pytest.raises(handles.HandleError, match="no result receipt"):
        handles._parse_result(0, "", "")


def test_run_driver_real_subprocess_and_oserror():
    code, stdout, stderr = handles._run_driver(
        [
            "python3", "-I", "-c",
            "import sys; print('{\"ok\": true}'); sys.stderr.write('warn\\n'); sys.exit(3)",
        ],
        stdin_text=None,
        timeout=30,
    )
    assert code == 3 and '"ok": true' in stdout and "warn" in stderr
    code, stdout, stderr = handles._run_driver(
        ["/definitely/not/a/binary"], stdin_text=None, timeout=5
    )
    assert code == -1 and stdout == ""
    assert "driver could not be run" in stderr


def test_spawn_detached_opens_the_log_and_returns_the_pid(tmp_path, monkeypatch):
    seen = {}

    class FakeProcess:
        pid = 9876

    def fake_popen(argv, **kwargs):
        seen["argv"] = list(argv)
        seen["kwargs"] = kwargs
        return FakeProcess()

    monkeypatch.setattr(handles.subprocess, "Popen", fake_popen)
    log_path = tmp_path / "runs" / "h.log"
    pid = handles._spawn_detached(["/bin/echo", "hi"], {"A": "1"}, log_path)
    assert pid == 9876
    assert seen["argv"] == ["/bin/echo", "hi"]
    assert seen["kwargs"]["start_new_session"] is True
    assert seen["kwargs"]["env"] == {"A": "1"}
    assert log_path.is_file()


def test_delivered_in_journal_skips_malformed_lines_and_handles_absence(tmp_path):
    journal = tmp_path / "j.jsonl"
    journal.write_text(
        "not json\n"
        + json.dumps({"phase": "queued", "id": "cmd-1", "ok": True}) + "\n"
        + json.dumps({"phase": "delivered", "id": "cmd-1", "ok": False}) + "\n",
        encoding="utf-8",
    )
    assert handles._delivered_in_journal(journal, "cmd-1") is False
    with open(journal, "a", encoding="utf-8") as sink:
        sink.write(json.dumps({"phase": "delivered", "id": "cmd-1", "ok": True}) + "\n")
    assert handles._delivered_in_journal(journal, "cmd-1") is True
    assert handles._delivered_in_journal(tmp_path / "absent.jsonl", "cmd-1") is False


def test_adapter_for_and_context_refusals_and_empty_basename(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    claude_spec = dataclasses.replace(spec, harness="claude")
    with pytest.raises(handles.HandleError, match="no placement driver"):
        handles._adapter_for(claude_spec)
    with pytest.raises(handles.HandleError, match="carries no spec"):
        handles._context({"id": "x"})
    with pytest.raises(ConfigError, match="cannot be derived"):
        handles.basename_for_spec(dataclasses.replace(spec, topic="...", operation=""))
    assert handles.basename_for_spec(dataclasses.replace(spec, topic="a b")) == "a-b-start"
    long_name = handles.basename_for_spec(dataclasses.replace(spec, topic="x" * 80))
    assert len(long_name) == 64


def test_start_refuses_non_pi_harness_before_spawning(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = dataclasses.replace(
        lifecycle.build_launch_spec(_request(route="b"), inputs), harness="claude"
    )
    store = handles.HandleStore(tmp_path / "ch")
    with pytest.raises(handles.HandleError, match="no placement driver"):
        handles.start(
            store, "h-claude", spec, prompt="p", runs_dir=tmp_path / "runs",
            driver="/d.py", spawn=_spawn,
        )
    assert store.list() == []


class _UndeliveredDriver:
    """A driver that accepts the steer but never journals `delivered`."""

    def __init__(self, result: dict, journal_lines: list[str] | None = None) -> None:
        self.result = result
        self.journal_lines = journal_lines or []

    def __call__(self, argv, *, stdin_text=None, timeout=0):
        runs_dir = pathlib.Path(argv[argv.index("--runs-dir") + 1])
        run = argv[argv.index("--run") + 1]
        runs_dir.mkdir(parents=True, exist_ok=True)
        with open(runs_dir / f"{run}.control.journal", "a", encoding="utf-8") as journal:
            for line in self.journal_lines:
                journal.write(line + "\n")
        return 0, json.dumps(self.result), ""


def _store_with_handle(tmp_path, spec, handle_id="demo"):
    store = handles.HandleStore(tmp_path / "ch")
    handles.start(
        store, handle_id, spec, prompt="p", runs_dir=tmp_path / "runs",
        driver="/drv/pi-rpc-driver.py", env={"OD_KEY_TWO": "x"}, spawn=_spawn,
    )
    return store


def test_steer_refusals_and_unconfirmed_delivery(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = _store_with_handle(tmp_path, spec)

    with pytest.raises(handles.HandleError, match="non-empty note text"):
        handles.steer(store, "demo", "   ")

    refused = handles.steer(
        store, "demo", "hi", wait=0,
        run_driver=_UndeliveredDriver(
            {"id": "cmd-1", "ok": False, "status": "refused", "detail": "run finished"}
        ),
    )
    assert refused["accepted"] is False and refused["delivered"] is False
    assert refused["detail"] == "run finished"

    no_id = handles.steer(
        store, "demo", "hi", wait=0,
        run_driver=_UndeliveredDriver({"ok": True, "status": "queued"}),
    )
    assert no_id["accepted"] is True and no_id["delivered"] is False
    assert no_id["command_id"] is None

    unconfirmed = handles.steer(
        store, "demo", "hi", wait=0, confirm_delivery=False,
        run_driver=_UndeliveredDriver({"id": "cmd-2", "ok": True, "status": "queued"}),
    )
    assert unconfirmed["delivered"] is False
    assert unconfirmed["detail"] == "accepted, delivery not confirmed"

    # With a bounded wait, polling times out and keeps the driver's own detail text.
    titled = handles.steer(
        store, "demo", "hi", wait=0, poll_seconds=0.01,
        run_driver=_UndeliveredDriver(
            {"id": "cmd-3", "ok": True, "status": "queued", "detail": "queued to child"}
        ),
    )
    assert titled["delivered"] is False and titled["detail"] == "queued to child"

    # A delivered line for another id does not confirm this command.
    other = handles.steer(
        store, "demo", "hi", wait=0,
        run_driver=_UndeliveredDriver(
            {"id": "cmd-4", "ok": True, "status": "queued"},
            journal_lines=[json.dumps({"phase": "delivered", "id": "cmd-other", "ok": True})],
        ),
    )
    assert other["delivered"] is False


def test_state_reports_driver_error_and_exited_record(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = _store_with_handle(tmp_path, spec)

    def broken_driver(argv, *, stdin_text=None, timeout=0):
        return 0, "", "driver unreachable"

    snapshot = handles.state(store, "demo", run_driver=broken_driver)
    assert snapshot["live"]["ok"] is False
    assert snapshot["live"]["status"] == "lost"
    assert "no result receipt" in snapshot["live"]["detail"]

    record = store.read("demo")
    record["status"] = "exited"
    store.write(record)
    exited_snapshot = handles.state(store, "demo", run_driver=broken_driver)
    assert exited_snapshot["live"]["status"] == "exited"

    def state_driver(argv, *, stdin_text=None, timeout=0):
        return 0, json.dumps({"ok": True, "status": "running", "detail": None, "data": None}), ""

    live_snapshot = handles.state(store, "demo", run_driver=state_driver)
    assert live_snapshot["live"]["data"] == {}
    assert live_snapshot["live"]["status"] == "exited"


def test_exit_handle_refusal_marks_the_record_lost(tmp_path):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = _store_with_handle(tmp_path, spec)

    def refused_driver(argv, *, stdin_text=None, timeout=0):
        return 0, json.dumps({"ok": False, "status": "refused", "detail": "no driver"}), ""

    record = handles.exit_handle(store, "demo", run_driver=refused_driver)
    assert record["status"] == "lost"
    assert store.read("demo")["status"] == "lost"



def test_steer_sleeps_between_polls_when_delivery_arrives_later(tmp_path, monkeypatch):
    home, config, providers, routes, accounts = _tree(tmp_path)
    inputs = _inputs(tmp_path, home, config, providers, routes, accounts)
    spec = lifecycle.build_launch_spec(_request(route="b"), inputs)
    store = _store_with_handle(tmp_path, spec)
    (tmp_path / "runs").mkdir(parents=True, exist_ok=True)
    writes = {"count": 0}

    def first_call_driver(argv, *, stdin_text=None, timeout=0):
        return 0, json.dumps({"id": "cmd-sleep", "ok": True, "status": "queued"}), ""

    journal = tmp_path / "runs" / "demo.control.journal"
    real_sleep = handles.time.sleep

    def sleep_then_deliver(seconds):
        writes["count"] += 1
        if writes["count"] == 1:
            with open(journal, "a", encoding="utf-8") as sink:
                sink.write(json.dumps({"phase": "delivered", "id": "cmd-sleep", "ok": True}) + "\n")
        real_sleep(0)

    monkeypatch.setattr(handles.time, "sleep", sleep_then_deliver)
    receipt = handles.steer(
        store, "demo", "hi", wait=5, poll_seconds=0.01, run_driver=first_call_driver
    )
    assert receipt["delivered"] is True
    assert writes["count"] == 1
