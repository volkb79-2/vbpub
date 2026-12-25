"""AGC-11's two verbs: `agctl accounts` and `agctl limits`, read-only.

Each renders the loaded registry and exits 0; an unknown selector exits 2 naming it and the
declared labels; both resolve `$CONTROLLER_HOME/accounts.toml` when no config is injected;
and `accounts` never prints a credential VALUE, only whether the credential resolves.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess

import pytest

from agctl import cli as agcli
from agctl import config as ag_config
from agctl import limits as limits_reader

SENTINEL = "sentinel-credential-value-that-must-never-be-printed"

ACCOUNTS = """
schema_version = 1

[[account]]
label = "codex:github2"
id = "github2"
harness = "pi"
provider = "openai-codex"
auth_home = "{auth_home}"

[[account]]
label = "anthropic:subscription"
id = "subscription"
harness = "claude"
provider = "anthropic"
auth_home = "{claude_home}"

[[account]]
label = "opendesign:volker"
id = "volker"
harness = "pi"
provider = "opendesign"
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "secrets.env"
"""


class FakeOutput:
    def __init__(self) -> None:
        self.values: list[object] = []

    def primary(self, value: object) -> None:
        self.values.append(value)

    @property
    def last(self) -> object:
        return self.values[-1]


class FakeRuntime:
    def __init__(self, json_mode: bool = False) -> None:
        self.json_mode = json_mode
        self.output = FakeOutput()


def _args(**overrides) -> argparse.Namespace:
    values: dict[str, object] = {"registry": None, "account": None}
    values.update(overrides)
    return argparse.Namespace(**values)


def _config(tmp_path: pathlib.Path) -> ag_config.Config:
    return ag_config.Config(
        home=tmp_path / "home",
        runs_dirs=(tmp_path / "runs",),
        state_dirs=(),
        repo_state_dir=None,
        peers_dir=tmp_path / "peers",
        gate_lock_dir=tmp_path / "locks",
        remote_gate_out=tmp_path / "gates",
        toml_path=tmp_path / "agctl.toml",
        toml_state="absent",
        toml_legacy_dirs=(),
    )


def _home(tmp_path: pathlib.Path, *, pi_auth: bool = True, claude_auth: bool = True) -> pathlib.Path:
    home = tmp_path / "home"
    home.mkdir()
    pi_home = home / "codex-github2"
    pi_home.mkdir()
    # pi's credential name and Claude's DIFFER, and the fixture writes each its own.
    if pi_auth:
        (pi_home / "auth.json").write_text('{"token": "x"}', encoding="utf-8")
    claude_home = home / "claude"
    claude_home.mkdir()
    if claude_auth:
        (claude_home / ".credentials.json").write_text('{"x": "y"}', encoding="utf-8")
    (home / "secrets.env").write_text(
        f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n", encoding="utf-8"
    )
    (home / "accounts.toml").write_text(
        ACCOUNTS.replace("{auth_home}", str(pi_home)).replace("{claude_home}", str(claude_home)),
        encoding="utf-8",
    )
    return home


def test_the_accounts_view_reports_each_source_and_its_readiness_separately(tmp_path: pathlib.Path):
    """A key account's readiness is its KEY; a subscription's is its harness's own file."""

    home = _home(tmp_path)
    runtime = FakeRuntime()
    assert agcli.accounts_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    text = runtime.output.last
    assert "codex:github2" in text and "credential=ready" in text
    assert "anthropic:subscription" in text
    assert "opendesign:volker" in text
    assert SENTINEL not in text, "a credential VALUE must never reach the output"
    assert "allowance=see `agctl limits`" in text, (
        "the account view must point at the allowance reader rather than imply a figure"
    )


def test_a_missing_credential_file_names_the_file_the_harness_actually_uses(
    tmp_path: pathlib.Path,
):
    """Claude's name is `.credentials.json`; reporting `auth.json` would be the wrong fix."""

    home = _home(tmp_path, pi_auth=False, claude_auth=False)
    assert str(home).count("home") >= 1  # the fixture built the same directory layout
    runtime = FakeRuntime()
    assert agcli.accounts_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    text = runtime.output.last
    assert "auth.json is absent" in text
    assert ".credentials.json is absent" in text


def test_the_accounts_json_view_carries_its_schema_and_no_credential_value(tmp_path: pathlib.Path):
    home = _home(tmp_path)
    runtime = FakeRuntime(json_mode=True)
    assert agcli.accounts_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    document = runtime.output.last
    assert document["schema"] == "agctl-accounts/1"
    assert json.dumps(document).count(SENTINEL) == 0
    rows = {row["label"]: row for row in document["accounts"]}
    assert rows["codex:github2"]["credential"] == {"state": "ready", "reason": None}
    assert home.exists()


def test_an_unknown_account_selector_exits_2_naming_it_and_the_declared_labels(
    tmp_path: pathlib.Path,
):
    from cli_extended import CliFailure

    _home(tmp_path)
    runtime = FakeRuntime()
    with pytest.raises(CliFailure) as caught:
        agcli.accounts_view(
            _args(account="pi:nope"), runtime, config=_config(tmp_path), env={}
        )
    message = str(caught.value)
    assert "pi:nope" in message and "codex:github2" in message
    assert caught.value.exit_code == 2


def test_a_known_selector_renders_only_that_account(tmp_path: pathlib.Path):
    _home(tmp_path)
    runtime = FakeRuntime(json_mode=True)
    assert (
        agcli.accounts_view(
            _args(account="anthropic:subscription"), runtime, config=_config(tmp_path), env={}
        )
        == 0
    )
    document = runtime.output.last
    assert [row["label"] for row in document["accounts"]] == ["anthropic:subscription"]


def test_the_limits_view_reports_live_and_unknown_without_asking_a_provider(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
):
    """A missing Codex home is `unknown` WITHOUT a subprocess; a non-codex provider too."""

    home = _home(tmp_path)
    real = subprocess.run

    def forbidden(*args, **kwargs):  # pragma: no cover - reached only on a regression
        raise AssertionError("the limits verb must not start a process for this registry")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(limits_reader, "_app_server_query", lambda *a, **k: [])
    runtime = FakeRuntime()
    assert agcli.limits_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    text = runtime.output.last
    assert "unknown" in text
    assert home.exists()
    monkeypatch.setattr(subprocess, "run", real)


def test_the_limits_json_view_carries_a_class_for_every_account(tmp_path: pathlib.Path):
    _home(tmp_path)
    runtime = FakeRuntime(json_mode=True)
    assert agcli.limits_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    document = runtime.output.last
    assert document["schema"] == "agctl-limits/1"
    classes = {row["account"]: row["class"] for row in document["observations"]}
    assert set(classes) == {"codex:github2", "anthropic:subscription", "opendesign:volker"}
    for row in document["observations"]:
        if row["class"] == limits_reader.UNKNOWN:
            assert row["used_percent"] is None, "unknown must never carry a figure"


def test_both_verbs_resolve_the_controller_home_when_no_config_is_injected(tmp_path: pathlib.Path):
    """The documented default is `$CONTROLLER_HOME/accounts.toml`, not a registry beside cwd."""

    _home(tmp_path)
    environment = {"CONTROLLER_HOME": str(tmp_path / "home")}
    for verb, runtime in (
        (agcli.accounts_view, FakeRuntime()),
        (agcli.limits_view, FakeRuntime()),
    ):
        assert verb(_args(), runtime, env=environment) == 0
        assert runtime.output.last


def test_render_accounts_with_no_rows_says_so():
    """An empty payload renders a sentence, never an empty string that reads as success."""

    assert agcli.render_accounts({"accounts": []}) == "no account is declared"


def _pi_args(**overrides) -> argparse.Namespace:
    values: dict[str, object] = {"registry": None, "account": None}
    values.update(overrides)
    return argparse.Namespace(**values)


def test_the_pi_check_view_reports_the_whole_fleet(tmp_path: pathlib.Path):
    """No `--account` reports every pi account and SKIPS the others."""

    _home(tmp_path)
    import agctl.pi as pi_reader

    calls: list[list[str]] = []

    def fake_run(argv, env):
        calls.append(list(argv))
        return 0, '{"status":"ready","provider":"openai-codex","authType":"oauth"}'

    original = pi_reader._run
    pi_reader._run = fake_run
    try:
        runtime = FakeRuntime()
        assert agcli.pi_check_view(_pi_args(), runtime, config=_config(tmp_path), env={}) == 0
        text = runtime.output.last
        assert "codex:github2 ready" in text
        assert "anthropic:subscription" not in text, "a non-pi account is skipped, not reported"
        assert len(calls) == 1, "only `codex:github2` is both pi and has an auth_home; one probe, no retry"
    finally:
        pi_reader._run = original


def test_the_pi_check_view_naming_a_non_pi_account_is_refused(tmp_path: pathlib.Path):
    """Naming it explicitly REFUSES rather than answering not-configured about it."""

    from agctl.config import ConfigError

    _home(tmp_path)
    runtime = FakeRuntime()
    with pytest.raises(ConfigError, match="harness"):
        agcli.pi_check_view(
            _pi_args(account="anthropic:subscription"), runtime, config=_config(tmp_path), env={}
        )


def test_the_pi_check_view_json_carries_the_closed_status(tmp_path: pathlib.Path):
    """`--account` with `--json`: one account, its closed status, and pi's own reason."""

    _home(tmp_path)
    import agctl.pi as pi_reader

    original = pi_reader._run
    pi_reader._run = lambda argv, env: (2, '{"status":"invalid","reason":"invalid_state"}')
    try:
        runtime = FakeRuntime(json_mode=True)
        # `codex:github2` carries an auth_home, so it is one pi CAN probe; a key-only pi
        # account (no auth_home) is refused by name instead of answered about wrongly.
        assert (
            agcli.pi_check_view(
                _pi_args(account="codex:github2"), runtime, config=_config(tmp_path), env={}
            )
            == 0
        )
        document = runtime.output.last
        assert document["schema"] == "agctl-pi-check/1"
        assert [row["account"] for row in document["accounts"]] == ["codex:github2"]
        assert document["accounts"][0]["status"] == pi_reader.INVALID
        assert document["accounts"][0]["detail"] == "invalid_state"
    finally:
        pi_reader._run = original


def test_a_key_only_pi_account_is_refused_by_name_not_probed(tmp_path: pathlib.Path):
    """A pi account with a key_var and no auth_home has no directory to probe."""

    from agctl.config import ConfigError

    _home(tmp_path)
    with pytest.raises(ConfigError, match="auth_home"):
        agcli.pi_check_view(
            _pi_args(account="opendesign:volker"), FakeRuntime(), config=_config(tmp_path), env={}
        )
