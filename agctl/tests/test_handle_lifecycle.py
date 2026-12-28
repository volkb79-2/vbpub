"""AGC-84 placement handle: dry resolution == launch tuple, the handle store, and steering.

The driver boundary is injected (`run_driver` / `spawn`), so no test starts a real `pi` or a
real driver: a fake driver writes the driver's `results/<id>.json` and journal lines the
real `pi-rpc-driver.py` writes.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from agctl import config as ag_config
from agctl import controller as controller_api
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
