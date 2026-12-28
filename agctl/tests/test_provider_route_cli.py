"""The two read-only registry verbs: `agctl providers` and `agctl routes`.

O5 in full. Each verb renders the loaded registry and exits 0; an unknown selector exits 2
naming it and the declared ids; neither verb writes a file, starts a subprocess or reaches
the network; an account's credential readiness is its own labelled field, never merged into a
model-availability claim; and no credential value ever reaches the output.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import tempfile

import pytest
from cli_extended import CliFailure

from agctl import cli as agcli
from agctl import config as ag_config
from agctl import providers as ag_providers
from agctl import routes as ag_routes

SENTINEL = "sentinel-credential-value-that-must-never-be-printed"

PROVIDERS = """
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"

[[provider.account]]
id = "github2"
auth_home = "{auth_home}"

[[provider.account]]
id = "volker"
auth_home = "{auth_home}"

[[provider]]
id = "opendesign"
kind = "openai-compatible"
api_dialect = "openai-compatible"
base_url = "https://amr-link.open-design.ai/v1"

[[provider.account]]
id = "volker"
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "secrets.env"

[[provider.account]]
id = "github2"
key_var = "OPENDESIGN_API_KEY_GITHUB2"
"""

ROUTES = """
schema_version = 2

[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]

[[route]]
id = "review-sol"
provider = "openai-codex"
account = "github2"
model = "gpt-6.2-sol"
effort = "medium"
harnesses = ["pi"]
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
    values: dict[str, object] = {"registry": None, "provider": None, "route": None}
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


def _home(tmp_path: pathlib.Path, *, auth_json: bool = True) -> pathlib.Path:
    """A controller home holding both registries, one agent dir and one sourceable file."""

    home = tmp_path / "home"
    home.mkdir()
    auth_home = home / "agent"
    auth_home.mkdir()
    if auth_json:
        (auth_home / "auth.json").write_text('{"token": "x"}', encoding="utf-8")
    (home / "providers.toml").write_text(
        PROVIDERS.replace("{auth_home}", str(auth_home)), encoding="utf-8"
    )
    (home / "routes.toml").write_text(ROUTES, encoding="utf-8")
    # `volker`'s key is in the file, with a value a relayed output must never contain;
    # `github2`'s key is in neither this file nor the inherited mapping unless a test says so.
    (home / "secrets.env").write_text(
        f"OPENDESIGN_API_KEY_VOLKER={SENTINEL}\n", encoding="utf-8"
    )
    return home


def _ident():
    from cli_extended import CliIdentity

    return CliIdentity("AGCTL", "9.9.9", agcli.LONG_NAME, "agctl")


def _verbs() -> dict[str, object]:
    return {verb.name: verb for verb in agcli.build_cli(_ident()).registered_verbs}


def _flags(verb) -> list[str]:
    return [flag for option in verb.options for flag in option.flags]


# ---------------------------------------------------------------- registration (read-only)


@pytest.mark.parametrize(
    ("name", "selector"),
    (("providers", "--provider"), ("routes", "--route")),
)
def test_both_registry_verbs_are_flat_read_only_and_declare_their_options(name, selector):
    verb = _verbs()[name]

    assert verb.mutating is False
    assert verb.include_progress is False
    # `include_json` is on by default; a hand-declared `--json` OptionSpec is a conflicting
    # option string, so no option here may claim it.
    assert verb.include_json is True
    assert _flags(verb) == ["--registry", selector]


def test_the_help_output_names_both_registry_verbs(capsys):
    assert agcli.build_cli(_ident()).run(argv=["--help"]) == 0
    out = capsys.readouterr().out
    assert "providers" in out
    assert "routes" in out


@pytest.mark.parametrize("name", ("providers", "routes"))
def test_each_registry_verb_prints_its_own_help_with_json_and_registry(capsys, name):
    assert agcli.build_cli(_ident()).run(argv=[name, "--help"]) == 0
    out = capsys.readouterr().out
    assert "--json" in out
    assert "--registry" in out


def test_an_empty_registry_option_value_is_a_usage_error(capsys):
    # `--registry` names a file; `--registry ''` names nothing, and an empty value must not
    # quietly become the current directory or fall back to the default registry.
    assert agcli.build_cli(_ident()).run(argv=["routes", "--registry", ""]) == 2
    err = capsys.readouterr().err
    assert "--registry" in err
    assert "empty" in err


# ---------------------------------------------------------------- `agctl providers`


def test_with_no_live_provider_file_the_shipped_default_is_read_and_the_warning_names_it(
    tmp_path, capsys
):
    # AGC-45's LAST layer: the wheel's `providers.defaults.toml`. A fresh install must run on
    # it, and a host that believes it configured something it never did must see the warning.
    home = _home(tmp_path)
    (home / "providers.toml").unlink()

    runtime = FakeRuntime()
    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0

    rendered = str(runtime.output.last)
    assert "provider openai-codex" in rendered
    assert "provider opendesign" in rendered
    default = pathlib.Path(ag_providers.__file__).parent / "providers.defaults.toml"
    err = capsys.readouterr().err
    assert str(default) in err, "the warning must NAME the shipped default it used"
    assert "SHIPPED DEFAULT" in err


def test_the_providers_view_labels_documented_effort_and_credential_readiness_separately(tmp_path):
    _home(tmp_path)
    runtime = FakeRuntime()

    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0

    text = str(runtime.output.last)
    assert "provider openai-codex" in text
    assert "kind=openai-subscription" in text
    # `default_effort` is documentation, labelled as never inherited.
    assert "documented default (not inherited)=xhigh" in text
    # The agent directory holds its auth file, so that account's credential is ready.
    assert "account github2" in text
    assert "credential=ready" in text
    # `volker`'s key resolves out of the configured file ...
    assert "credential=ready" in text
    # ... and `github2`'s key is nowhere, so it reports its own reason, naming the variable
    # and never a value. Readiness is never turned into a model availability claim.
    assert "credential=not_ready:OPENDESIGN_API_KEY_GITHUB2" in text
    assert "available" not in text
    assert SENTINEL not in text


def test_an_inherited_value_makes_an_account_ready_without_the_file(tmp_path):
    _home(tmp_path)
    runtime = FakeRuntime()

    assert (
        agcli.providers_view(
            _args(), runtime, config=_config(tmp_path), env={"OPENDESIGN_API_KEY_GITHUB2": SENTINEL}
        )
        == 0
    )

    text = str(runtime.output.last)
    assert "credential=not_ready" not in text
    # A resolved value never enters a row either, however it was resolved.
    assert SENTINEL not in text


def test_an_account_whose_agent_directory_holds_no_auth_file_names_the_missing_file(tmp_path):
    _home(tmp_path, auth_json=False)

    runtime = FakeRuntime()
    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0

    text = str(runtime.output.last)
    assert "credential=not_ready:auth.json" in text


def test_an_explicit_registry_path_wins_over_the_controller_home(tmp_path):
    home = _home(tmp_path)
    elsewhere = tmp_path / "elsewhere.toml"
    elsewhere.write_text(
        """
schema_version = 2

[[provider]]
id = "solo"
kind = "openai-compatible"
api_dialect = "openai-compatible"
""",
        encoding="utf-8",
    )
    (home / "providers.toml").unlink()

    runtime = FakeRuntime()
    assert (
        agcli.providers_view(
            _args(registry=str(elsewhere)), runtime, config=_config(tmp_path), env={}
        )
        == 0
    )

    text = str(runtime.output.last)
    assert "provider solo" in text
    assert "openai-codex" not in text


def test_the_config_dir_file_is_what_the_verb_reads_when_it_agrees_with_nothing_else(
    tmp_path, capsys
):
    # AGC-45, witness 1 at the VERB boundary. `~/.config/agctl/providers.toml` and the legacy
    # `$CONTROLLER_HOME/providers.toml` disagree; the live-config home must decide, and the
    # legacy file must be named on stderr. Before this change the verb never looked in
    # `~/.config/agctl/` at all — the file below was ignored in silence.
    home = _home(tmp_path)
    live = tmp_path / "xdg" / "agctl"  # `$XDG_CONFIG_HOME/agctl/`, the XDG rule
    live.mkdir(parents=True)
    (live / "providers.toml").write_text(
        """
schema_version = 2

[[provider]]
id = "from-config"
kind = "openai-compatible"
api_dialect = "openai-compatible"
""",
        encoding="utf-8",
    )

    runtime = FakeRuntime()
    assert (
        agcli.providers_view(
            _args(),
            runtime,
            config=_config(tmp_path),
            env={"XDG_CONFIG_HOME": str(tmp_path / "xdg")},
        )
        == 0
    )

    rendered = str(runtime.output.last)
    assert "provider from-config" in rendered
    assert "provider openai-codex" not in rendered, "the legacy file must NOT be what it read"
    err = capsys.readouterr().err
    assert str(home / "providers.toml") in err, "the warning must NAME the shadowed legacy file"
    assert str(live / "providers.toml") in err


def test_the_providers_json_view_carries_its_schema_and_never_a_credential_value(tmp_path):
    _home(tmp_path)

    runtime = FakeRuntime(json_mode=True)
    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0

    payload = runtime.output.last
    dumped = json.dumps(payload)
    assert payload["schema"] == "agctl-providers/1"
    assert [provider["id"] for provider in payload["providers"]] == [
        "openai-codex",
        "opendesign",
    ]
    codex = payload["providers"][0]
    assert codex["documented_default_effort"] == {"value": "xhigh", "inherited": False}
    accounts = {account["id"]: account for account in codex["accounts"]}
    assert accounts["github2"]["credential"] == {"state": "ready", "reason": None}
    od = {account["id"]: account for account in payload["providers"][1]["accounts"]}
    assert od["volker"]["credential"]["state"] == "ready"
    assert od["github2"]["credential"]["state"] == "not_ready"
    assert "OPENDESIGN_API_KEY_GITHUB2" in od["github2"]["credential"]["reason"]
    assert SENTINEL not in dumped


def test_an_unknown_provider_selector_exits_2_naming_it_and_the_declared_ids(tmp_path):
    _home(tmp_path)

    with pytest.raises(CliFailure) as raised:
        agcli.providers_view(
            _args(provider="not-a-provider"), FakeRuntime(), config=_config(tmp_path), env={}
        )

    message = str(raised.value)
    assert "not-a-provider" in message
    assert "openai-codex" in message
    assert "opendesign" in message
    assert raised.value.exit_code == 2


def test_a_known_provider_selector_renders_only_that_provider(tmp_path):
    _home(tmp_path)

    runtime = FakeRuntime()
    assert (
        agcli.providers_view(
            _args(provider="opendesign"), runtime, config=_config(tmp_path), env={}
        )
        == 0
    )
    text = str(runtime.output.last)
    assert "provider opendesign" in text
    assert "provider openai-codex" not in text


def test_the_providers_json_view_of_a_missing_selector_is_refused_the_same_way(tmp_path):
    _home(tmp_path)

    with pytest.raises(CliFailure, match="not-a-provider"):
        agcli.providers_view(
            _args(provider="not-a-provider", registry=None),
            FakeRuntime(json_mode=True),
            config=_config(tmp_path),
            env={},
        )


def test_an_empty_provider_registry_renders_an_empty_view(tmp_path):
    home = _home(tmp_path)
    (home / "providers.toml").write_text("schema_version = 2\n", encoding="utf-8")

    runtime = FakeRuntime()
    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    assert "no provider is declared" in str(runtime.output.last)


# ---------------------------------------------------------------- `agctl routes`


def test_the_routes_view_marks_every_effort_as_the_routes_own_stated_choice(tmp_path):
    _home(tmp_path)

    runtime = FakeRuntime()
    assert agcli.routes_view(_args(), runtime, config=_config(tmp_path)) == 0

    text = str(runtime.output.last)
    assert "route impl-github2-luna" in text
    assert "effort=xhigh (route's own stated choice)" in text
    # The provider documents `xhigh`; `review-sol` states `medium`, and the row reports the
    # route's own value rather than the documented default.
    assert "effort=medium (route's own stated choice)" in text
    assert "gpt-6.2-sol" in text


def test_with_no_live_route_file_the_shipped_default_is_read_and_the_warning_names_it(
    tmp_path, capsys
):
    home = _home(tmp_path)
    (home / "routes.toml").unlink()

    runtime = FakeRuntime()
    assert agcli.routes_view(_args(), runtime, config=_config(tmp_path)) == 0

    rendered = str(runtime.output.last)
    assert "route impl-github2-luna" in rendered
    default = pathlib.Path(ag_routes.__file__).parent / "routes.defaults.toml"
    err = capsys.readouterr().err
    assert str(default) in err, "the warning must NAME the shipped default it used"
    assert "SHIPPED DEFAULT" in err


def test_a_named_routes_file_is_resolved_against_the_providers_file_beside_it(tmp_path):
    # A route is only meaningful against a provider registry, so a named routes file takes its
    # provider registry from its own directory — the registry pairing is never guessed.
    other = tmp_path / "other"
    other.mkdir()
    (other / "providers.toml").write_text(
        """
schema_version = 2

[[provider]]
id = "od"
kind = "openai-compatible"
api_dialect = "openai-compatible"

[[provider.account]]
id = "solo"
key_var = "SOLO_KEY"
""",
        encoding="utf-8",
    )
    (other / "routes.toml").write_text(
        """
schema_version = 2

[[route]]
id = "solo-route"
provider = "od"
account = "solo"
model = "some-model"
effort = "low"
harnesses = ["pi"]
""",
        encoding="utf-8",
    )

    runtime = FakeRuntime()
    assert (
        agcli.routes_view(
            _args(registry=str(other / "routes.toml")),
            runtime,
            config=_config(tmp_path),
        )
        == 0
    )

    assert "route solo-route" in str(runtime.output.last)


def test_a_missing_providers_file_beside_the_named_routes_file_refuses(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "routes.toml").write_text("schema_version = 2\n", encoding="utf-8")

    with pytest.raises(ag_config.ConfigError) as raised:
        agcli.routes_view(
            _args(registry=str(other / "routes.toml")),
            FakeRuntime(),
            config=_config(tmp_path),
        )

    assert str(other / "providers.toml") in str(raised.value)
    assert raised.value.exit_code == 2


def test_an_unknown_route_selector_exits_2_naming_it_and_the_declared_ids(tmp_path):
    _home(tmp_path)

    with pytest.raises(CliFailure) as raised:
        agcli.routes_view(_args(route="nope"), FakeRuntime(), config=_config(tmp_path))

    message = str(raised.value)
    assert "nope" in message
    assert "impl-github2-luna" in message
    assert "review-sol" in message
    assert raised.value.exit_code == 2


def test_an_unknown_route_selector_in_an_empty_registry_names_no_declared_id(tmp_path):
    home = _home(tmp_path)
    (home / "routes.toml").write_text("schema_version = 2\n", encoding="utf-8")

    with pytest.raises(CliFailure) as raised:
        agcli.routes_view(_args(route="nope"), FakeRuntime(), config=_config(tmp_path))

    assert "(none)" in str(raised.value)
    assert raised.value.exit_code == 2


def test_a_known_route_selector_renders_only_that_route(tmp_path):
    _home(tmp_path)

    runtime = FakeRuntime()
    assert (
        agcli.routes_view(_args(route="review-sol"), runtime, config=_config(tmp_path))
        == 0
    )
    text = str(runtime.output.last)
    assert "route review-sol" in text
    assert "impl-github2-luna" not in text


def test_the_routes_json_view_carries_its_schema_and_the_routes_stated_effort(tmp_path):
    _home(tmp_path)

    runtime = FakeRuntime(json_mode=True)
    assert agcli.routes_view(_args(), runtime, config=_config(tmp_path)) == 0

    payload = runtime.output.last
    assert payload["schema"] == "agctl-routes/1"
    routes = {route["id"]: route for route in payload["routes"]}
    assert sorted(routes) == ["impl-github2-luna", "review-sol"]
    assert routes["review-sol"]["effort"] == {"value": "medium", "stated_by": "route"}
    assert routes["impl-github2-luna"]["harnesses"] == ["pi"]


# ---------------------------------------------------------------- read-only by construction


def test_neither_view_writes_a_file_or_starts_a_subprocess(tmp_path, monkeypatch):
    home = _home(tmp_path)

    def _explode(*args, **kwargs):
        raise AssertionError("a read-only view must not start a subprocess")

    monkeypatch.setattr(subprocess, "run", _explode)
    monkeypatch.setattr(os, "system", _explode)
    before = {
        path.relative_to(tmp_path): path.stat().st_mtime_ns
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    assert agcli.providers_view(_args(), FakeRuntime(), config=_config(tmp_path), env={}) == 0
    assert agcli.routes_view(_args(), FakeRuntime(), config=_config(tmp_path)) == 0

    after = {
        path.relative_to(tmp_path): path.stat().st_mtime_ns
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    assert after == before
    assert home.joinpath("routes.toml").exists()


def test_a_provider_declaring_no_account_reports_that_instead_of_a_blank_row(tmp_path):
    home = _home(tmp_path)
    (home / "providers.toml").write_text(
        """
schema_version = 2

[[provider]]
id = "solo"
kind = "openai-compatible"
api_dialect = "openai-compatible"
""",
        encoding="utf-8",
    )

    runtime = FakeRuntime()
    assert agcli.providers_view(_args(), runtime, config=_config(tmp_path), env={}) == 0
    assert "no account is declared" in str(runtime.output.last)


def test_an_empty_route_registry_says_so_instead_of_printing_nothing(tmp_path):
    home = _home(tmp_path)
    (home / "routes.toml").write_text("schema_version = 2\n", encoding="utf-8")

    runtime = FakeRuntime()
    assert agcli.routes_view(_args(), runtime, config=_config(tmp_path)) == 0
    assert "no route is declared" in str(runtime.output.last)


def test_the_verbs_resolve_the_controller_home_when_no_config_is_injected(tmp_path, monkeypatch):
    # The handlers default to `config.load(...)`, the same resolver `estate` uses; the test
    # points the home at a temp tree through the environment rather than re-implementing it.
    home = _home(tmp_path)
    monkeypatch.setenv("CONTROLLER_HOME", str(home))

    runtime = FakeRuntime()
    # `env=None` means the inherited environment, for both the config and the credentials.
    assert agcli.providers_view(_args(), runtime) == 0
    assert "provider openai-codex" in str(runtime.output.last)

    assert agcli.routes_view(_args(), FakeRuntime()) == 0


# ---------------------------------------------------------------- the documents stay honest
#
# AGENTS.md: a capability is not shipped until a reader can find it, and the documents facing
# that reader (README, docs/DESIGN-GUIDE.md, docs/CONSUMERS.md) are part of the change. These
# two tests are what make a stale sentence a red lane instead of a stale sentence: every TOML
# block CONSUMERS.md prints must load through the SHIPPED loader, and every `agctl <verb>`
# command it shows must be a verb this CLI really registers.

DOCS = pathlib.Path(agcli.__file__).parent.parent.parent / "docs"


def _fenced(text: str, language: str) -> list[str]:
    """The body of every ```<language> fenced block in one document."""

    blocks: list[str] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if current is None:
            if line.strip() == f"```{language}":
                current = []
            continue
        if line.strip() == "```":
            blocks.append("\n".join(current))
            current = None
        else:
            current.append(line)
    return blocks


def _relative_links(text: str) -> list[str]:
    """Every relative `[text](target)` link target in one document (absolute and anchors skipped)."""

    targets: list[str] = []
    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        target = match.group(1).strip()
        if not target or target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        targets.append(target.split("#", 1)[0])
    return targets


def _bash_verbs(text: str) -> list[str]:
    """`agctl <verb>` tokens in the document's bash blocks (prose may name later phases)."""

    verbs: list[str] = []
    for block in _fenced(text, "bash"):
        for line in block.splitlines():
            words = line.split("#", 1)[0].split()
            for index, word in enumerate(words[:-1]):
                if word == "agctl" and not words[index + 1].startswith("-"):
                    verbs.append(words[index + 1])
    return verbs


def test_every_toml_block_in_the_consumer_guide_loads_through_the_shipped_loader():
    text = (DOCS / "CONSUMERS.md").read_text(encoding="utf-8")
    blocks = _fenced(text, "toml")

    # One provider document and one route document; an empty scrape must not pass silently.
    assert len(blocks) == 2, "CONSUMERS.md must show exactly one providers.toml and one routes.toml"

    from agctl import providers as provider_registry
    from agctl import routes as route_registry

    with tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        (base / "providers.toml").write_text(blocks[0], encoding="utf-8")
        (base / "routes.toml").write_text(blocks[1], encoding="utf-8")

        providers = provider_registry.load(base / "providers.toml")
        routes = route_registry.load(base / "routes.toml", providers)

    # The named ids and the efforts the guide prints are the ones that really resolve.
    assert sorted(providers.providers) == ["openai-codex", "opendesign"]
    assert sorted(providers.providers["opendesign"].accounts) == ["volker"]
    assert sorted(routes.routes) == ["impl-github2-luna", "od-eco", "review-sol"]
    assert routes.routes["review-sol"].effort == "medium"


def test_every_command_the_consumer_guide_shows_is_a_verb_this_cli_registers():
    text = (DOCS / "CONSUMERS.md").read_text(encoding="utf-8")
    verbs = _bash_verbs(text)

    assert verbs, "CONSUMERS.md must show the commands a reader runs"
    registered = {verb.name for verb in agcli.build_cli(_ident()).registered_verbs}
    assert set(verbs) <= registered, f"{sorted(set(verbs) - registered)} is not registered"


def test_every_toml_block_in_the_readme_loads_through_the_shipped_loader():
    # The README shows the shape as well as naming the verbs, so its blocks are witnesses too:
    # a grammar the shipped loader rejects must not survive in a document facing an adopter.
    # The blocks are consecutive (providers first, then routes), which this pairs them by.
    text = (DOCS.parent / "README.md").read_text(encoding="utf-8")
    blocks = _fenced(text, "toml")

    assert len(blocks) == 2, "README.md must show one providers.toml and one routes.toml"

    from agctl import providers as provider_registry
    from agctl import routes as route_registry

    with tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        (base / "providers.toml").write_text(blocks[0], encoding="utf-8")
        (base / "routes.toml").write_text(blocks[1], encoding="utf-8")

        providers = provider_registry.load(base / "providers.toml")
        routes = route_registry.load(base / "routes.toml", providers)

    assert sorted(providers.providers) == ["openai-codex"]
    assert sorted(routes.routes) == ["impl-github2-luna"]
    assert routes.routes["impl-github2-luna"].account == "github2"


def test_the_readme_documents_the_two_registries_among_its_verbs():
    text = (DOCS.parent / "README.md").read_text(encoding="utf-8")

    assert "agctl providers" in text
    assert "agctl routes" in text
    # The shipped defaults are named, and each named file really exists: a reader who follows
    # the README's own precedence list must not hit a missing file (AGC-45).
    from agctl import providers as provider_registry

    seeds = pathlib.Path(provider_registry.__file__).parent
    assert "providers.defaults.toml" in text
    assert "routes.defaults.toml" in text
    assert "~/.config/agctl/" in text
    assert (seeds / "providers.defaults.toml").is_file()
    assert (seeds / "routes.defaults.toml").is_file()


def test_every_relative_link_in_the_three_documents_resolves():
    # AGENTS.md: every cross-document anchor must resolve. The three reader-facing documents
    # are README.md (what), docs/DESIGN-GUIDE.md (why) and docs/CONSUMERS.md (how); a link
    # between them, or to the frozen design, is checked against the filesystem here.
    documents = {
        DOCS.parent / "README.md": DOCS.parent,
        DOCS / "DESIGN-GUIDE.md": DOCS,
        DOCS / "CONSUMERS.md": DOCS,
    }
    for document, base in documents.items():
        broken = [link for link in _relative_links(document.read_text(encoding="utf-8")) if not (base / link).exists()]
        assert broken == [], f"{document.name} links to absent path(s): {broken}"


def test_claude_adapter_readme_anchor_resolves_to_its_design_section():
    readme = (DOCS.parent / "README.md").read_text(encoding="utf-8")
    design = (DOCS / "DESIGN-GUIDE.md").read_text(encoding="utf-8")

    assert "docs/DESIGN-GUIDE.md#claude-session-adapter" in readme
    assert "### Claude session adapter" in design.splitlines()


def test_the_link_checker_reports_a_target_that_does_not_exist():
    # The witness that the check above compares the filesystem and is not vacuous: a synthetic
    # document whose only link names nothing must be reported.
    text = "see [`docs/GONE.md`](docs/GONE.md) and [`absent.md`](absent.md)\n"

    assert _relative_links(text) == ["docs/GONE.md", "absent.md"]


def test_the_selector_refusal_reaches_the_caller_as_exit_2_through_the_real_parser(
    tmp_path, monkeypatch, capsys
):
    # The handler raises CliFailure(exit_code=2); this proves the CLI's own dispatch turns it
    # into a 2 for a real invocation, not only in a direct handler call.
    _home(tmp_path)
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path / "home"))

    assert agcli.build_cli(_ident()).run(argv=["routes", "--route", "nope"]) == 2
    err = capsys.readouterr().err
    assert "nope" in err
    assert "impl-github2-luna" in err


@pytest.mark.parametrize("name", ("providers", "routes"))
def test_a_quoted_tilde_registry_path_is_expanded_not_taken_literally(tmp_path, monkeypatch, name, capsys):
    # The documented spelling is `--registry ~/controller/routes.toml`; a QUOTED argument reaches
    # the CLI with the tilde intact, and a registry under the home directory must still be found
    # rather than refused as a missing literal path.
    _home(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path / "home"))
    file_name = "providers.toml" if name == "providers" else "routes.toml"

    assert agcli.build_cli(_ident()).run(argv=[name, "--registry", f"~/{file_name}"]) == 2
    assert f"~/{file_name}" not in capsys.readouterr().err
