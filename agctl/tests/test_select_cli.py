"""AGC-12's `agctl select` verb: the handler, the `--limits-json` reader, and the refusals.

The handler is exercised directly with an injected Config and environment, the way
`test_accounts_cli.py` exercises `accounts` and `limits`: the real parser is covered by
`test_provider_route_cli.py`'s registry tests, and a launch through `build_cli` would only
add the same argument plumbing.
"""

from __future__ import annotations

import argparse
import json
import pathlib

import pytest

from agctl import cli as agcli
from agctl import config as ag_config
from agctl import limits as limits_reader

PROVIDERS = """schema_version = 2

[[provider]]
id = "opendesign"
kind = "api"
base_url = "https://od.example"
api_dialect = "openai-compatible"
default_effort = "high"

[[provider.account]]
id = "one"
key_var = "OD_KEY"

[[provider.account]]
id = "two"
key_var = "OD_KEY"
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
"""

ACCOUNTS = """schema_version = 1

[[account]]
label = "opendesign:one"
id = "one"
harness = "pi"
provider = "opendesign"
key_var = "OD_KEY"

[[account]]
label = "opendesign:two"
id = "two"
harness = "pi"
provider = "opendesign"
key_var = "OD_KEY"
"""

TOML = """[[selection]]
role = "impl"
routes = ["a", "b"]
min_effort = "xhigh"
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


def home_of(tmp_path: pathlib.Path) -> pathlib.Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "providers.toml").write_text(PROVIDERS, encoding="utf-8")
    (home / "routes.toml").write_text(ROUTES, encoding="utf-8")
    (home / "accounts.toml").write_text(ACCOUNTS, encoding="utf-8")
    (home / "agctl.toml").write_text(TOML, encoding="utf-8")
    return home


def args_of(**overrides) -> argparse.Namespace:
    base = argparse.Namespace(
        role="impl", registry=None, routes_registry=None,
        accounts_registry=None, hint=None, limits_json=None,
    )
    base.__dict__.update(overrides)
    return base


def config_of(tmp_path: pathlib.Path, home: pathlib.Path) -> ag_config.Config:
    return ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)


def test_select_ranks_and_reports_the_policy_winner(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    runtime = FakeRuntime()
    assert agcli.select_view(
        args_of(), runtime, config=config_of(tmp_path, home), env={"OD_KEY": "x"}
    ) == 0
    text = runtime.output.last
    # `a` states `high`, below the policy's `xhigh` floor, so `b` is the only eligible route.
    assert "impl: b (policy)" in text
    assert "below the policy floor" in text


def test_select_json_carries_the_allowance_class_per_candidate(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    runtime = FakeRuntime(json_mode=True)
    agcli.select_view(args_of(), runtime, config=config_of(tmp_path, home), env={"OD_KEY": "x"})
    document = runtime.output.last
    assert document["schema"] == "agctl-selection/1"
    classes = {row["route"]: row["allowance_class"] for row in document["candidates"]}
    assert classes == {"a": "unknown", "b": "unknown"}


def test_select_reads_observations_from_a_limits_json_and_never_probes(tmp_path: pathlib.Path, monkeypatch):
    # The probe-free contract: the verb reads the supplied document and starts NO process.
    home = home_of(tmp_path)
    limits_path = tmp_path / "limits.json"
    limits_path.write_text(
        json.dumps({
            "schema": "agctl-limits/1",
            "observations": [
                {
                    "account": "opendesign:two", "source": "codex-app-server",
                    "observed_at": 1000.0, "used_percent": 10.0,
                    "primary": {"used_percent": 10.0, "window_minutes": 300, "resets_at": 1200.0},
                    "secondary": None, "detail": None,
                },
            ],
        }),
        encoding="utf-8",
    )

    def forbidden(*args, **kwargs):  # pragma: no cover - reached only on a regression
        raise AssertionError("select must not start a process")

    monkeypatch.setattr(limits_reader, "_app_server_query", forbidden)
    runtime = FakeRuntime()
    assert agcli.select_view(
        args_of(limits_json=limits_path), runtime,
        config=config_of(tmp_path, home), env={"OD_KEY": "x"}, now=1000.0,
    ) == 0
    text = runtime.output.last
    assert "allowance=measured" in text
    assert "usable_reset=200s" in text


def test_select_honours_a_hint_that_loses_on_suitability(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    runtime = FakeRuntime()
    agcli.select_view(
        args_of(hint="a"), runtime, config=config_of(tmp_path, home), env={"OD_KEY": "x"}
    )
    text = runtime.output.last
    assert "impl: a (hint)" in text
    assert "the hint is honoured" in text


def test_select_refuses_a_role_no_policy_declares(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    with pytest.raises(ag_config.ConfigError) as raised:
        agcli.select_view(
            args_of(role="review"), FakeRuntime(),
            config=config_of(tmp_path, home), env={"OD_KEY": "x"},
        )
    assert "review" in str(raised.value)
    assert "declared roles are: impl" in str(raised.value)


def test_select_exits_2_when_nothing_is_eligible(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    runtime = FakeRuntime()
    # An environment with no key: every candidate's credential is not-ready.
    assert agcli.select_view(
        args_of(), runtime, config=config_of(tmp_path, home), env={}
    ) == 2
    assert "not ready" in runtime.output.last


def test_a_limits_json_with_no_observations_list_is_refused(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text('{"schema": "x"}', encoding="utf-8")
    with pytest.raises(ag_config.ConfigError) as raised:
        agcli.select_view(
            args_of(limits_json=bad), FakeRuntime(),
            config=config_of(tmp_path, home), env={"OD_KEY": "x"},
        )
    assert "no 'observations' list" in str(raised.value)


def test_an_unreadable_limits_json_is_refused_naming_the_path(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    missing = tmp_path / "absent.json"
    with pytest.raises(ag_config.ConfigError) as raised:
        agcli.select_view(
            args_of(limits_json=missing), FakeRuntime(),
            config=config_of(tmp_path, home), env={"OD_KEY": "x"},
        )
    assert str(missing) in str(raised.value)


def test_an_observation_entry_without_an_account_is_refused(tmp_path: pathlib.Path):
    home = home_of(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"observations": [{"used_percent": 5}]}), encoding="utf-8")
    with pytest.raises(ag_config.ConfigError) as raised:
        agcli.select_view(
            args_of(limits_json=bad), FakeRuntime(),
            config=config_of(tmp_path, home), env={"OD_KEY": "x"},
        )
    assert "must be an object with an 'account' name" in str(raised.value)
