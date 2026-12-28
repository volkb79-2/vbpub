"""The route registry: assignments that reference real providers and accounts, strictly.

O1 lives here: **every route states its effort explicitly**, and a provider's `default_effort`
is never inherited. O2 lives here too: an unknown key, a missing key, a dangling reference or
a bad enum value refuses at load with the file, table and field named, and no partially built
registry survives a refusal.
"""

from __future__ import annotations

import pathlib
import tomllib

import pytest

from agctl import config as ag_config
from agctl import providers as ag_providers
from agctl import routes as ag_routes

PROVIDERS = """
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "max"

[[provider.account]]
id = "volker"
auth_home = "~/.pi-codex-volker"

[[provider.account]]
id = "github2"
auth_home = "~/.pi-codex-github2"

[[provider]]
id = "opendesign"
kind = "openai-compatible"
api_dialect = "openai-compatible"

[[provider.account]]
id = "volker"
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "secrets.env"
"""

VALID_ROUTES = """
schema_version = 2

[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["pi"]
"""


def _providers(tmp_path: pathlib.Path, text: str = PROVIDERS) -> ag_providers.ProviderRegistry:
    path = tmp_path / "providers.toml"
    path.write_text(text, encoding="utf-8")
    return ag_providers.load(path)


def _routes(tmp_path: pathlib.Path, text: str) -> pathlib.Path:
    path = tmp_path / "routes.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_valid_route_resolves_to_its_own_stated_fields(tmp_path):
    registry = ag_routes.load(_routes(tmp_path, VALID_ROUTES), _providers(tmp_path))

    assert registry.path == tmp_path / "routes.toml"
    route = registry.routes["impl-github2-luna"]
    assert (route.provider, route.account, route.model) == ("openai-codex", "github2", "gpt-6-luna")
    assert route.effort == "high"
    assert route.harnesses == ("pi",)


def test_a_route_states_its_own_effort_and_never_inherits_the_provider_default(tmp_path):
    # O1's positive half: the provider documents `max`, the route states `high`, and the
    # difference is accepted — a use-case choice, not a defect. There is no code path that
    # reads `default_effort` to fill a route (the loader is handed the provider registry only
    # to resolve references, and this assertion pins the resolved value to the route's own).
    providers = _providers(tmp_path)
    assert providers.providers["openai-codex"].default_effort == "max"

    registry = ag_routes.load(_routes(tmp_path, VALID_ROUTES), providers)

    assert registry.routes["impl-github2-luna"].effort == "high"


def test_a_route_omitting_effort_is_refused_naming_the_route_and_the_field(tmp_path):
    # O1's negative half: no route may omit `effort`, and no provider default may stand in.
    text = """
schema_version = 2

[[route]]
id = "x"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
harnesses = ["pi"]
"""
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    message = str(raised.value)
    assert "x" in message
    assert "'effort'" in message
    assert raised.value.exit_code == 2


def test_an_account_is_resolved_within_its_provider_not_globally(tmp_path):
    # Both sample providers legitimately declare an account called `volker`, so a loader that
    # resolved accounts in ONE global namespace would accept `(opendesign, github2)` — an
    # account that exists only under `openai-codex`. The refusal must name the provider.
    text = """
schema_version = 2

[[route]]
id = "z"
provider = "opendesign"
account = "github2"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
"""
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    message = str(raised.value)
    assert "z" in message
    assert "github2" in message
    assert "opendesign" in message


def test_the_same_account_id_under_its_own_provider_is_accepted(tmp_path):
    text = """
schema_version = 2

[[route]]
id = "ok"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
"""
    registry = ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    assert registry.routes["ok"].account == "volker"


R = (
    'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
    'account = "github2"\n'
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The file must exist and parse; a parse failure names the file and the reason.
        ("schema_version = 2\n[route\n", "cannot be read as TOML"),
        # The one legal version is 2; version 1 has its own actionable refusal below.
        ("schema_version = 3\n", "must be 2"),
        ("", "schema_version"),
        ("schema_version = true\n", "must be 2"),
        # Only the two top-level names may appear.
        ("schema_version = 2\n[model]\n", "unknown key"),
        # `route` must be an array of tables.
        ("schema_version = 2\nroute = 3\n", "must be an array of tables"),
        # A route ELEMENT must be a table: `[route]` is the schema 1 root table.
        ("schema_version = 2\n[route]\nid = \"r\"\n", "schema 1 shape"),
        # Schema 2 names every element with `id`, so an element without one is not addressable.
        ("schema_version = 2\n\n[[route]]\nmodel = \"m\"\n", "missing the key 'id'"),
        # No unknown key in a route.
        (
            R + 'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["pi"]\nmodel_alias = "x"\n',
            "unknown key",
        ),
        # The provider must exist in the provider registry.
        (
            R.replace('provider = "openai-codex"', 'provider = "nope"')
            + 'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["pi"]\n',
            "nope",
        ),
        # Every required key is required, and the refusal names the field.
        (
            'schema_version = 2\n\n[[route]]\nid = "r"\naccount = "github2"\n'
            'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["pi"]\n',
            "missing the required key 'provider'",
        ),
        (
            'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
            'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["pi"]\n',
            "missing the required key 'account'",
        ),
        (
            'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
            'account = "github2"\neffort = "high"\nharnesses = ["pi"]\n',
            "missing the required key 'model'",
        ),
        (
            'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
            'account = "github2"\nmodel = "gpt-6-luna"\nharnesses = ["pi"]\n',
            "missing the required key 'effort'",
        ),
        (
            'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
            'account = "github2"\nmodel = "gpt-6-luna"\neffort = "high"\n',
            "missing the required key 'harnesses'",
        ),
        # An empty scalar is not a declared value.
        (
            R + 'model = ""\neffort = "high"\nharnesses = ["pi"]\n',
            "non-empty string",
        ),
        # `harnesses` is a non-empty list of strings, checked one by one.
        (
            R + 'model = "gpt-6-luna"\neffort = "high"\nharnesses = "pi"\n',
            "non-empty list of harness names",
        ),
        (
            R + 'model = "gpt-6-luna"\neffort = "high"\nharnesses = []\n',
            "non-empty list of harness names",
        ),
        (
            R + 'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["pi", 3]\n',
            "non-empty list of harness names",
        ),
        # The effort vocabulary is closed.
        (
            R + 'model = "gpt-6-luna"\neffort = "maximum"\nharnesses = ["pi"]\n',
            "maximum",
        ),
        # A repeated KEY is still tomllib's own refusal, named with the file; a repeated
        # `id` VALUE is the loader's own check, proved separately below.
        (
            R + 'model = "a"\neffort = "high"\nharnesses = ["pi"]\nmodel = "b"\n',
            "TOML",
        ),
    ],
)
def test_a_malformed_route_document_refuses_and_names_the_problem(tmp_path, text, expected):
    path = tmp_path / "routes.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_routes.load(path, _providers(tmp_path))

    assert str(path) in str(raised.value)


def test_an_absent_route_registry_refuses_naming_the_path(tmp_path):
    missing = tmp_path / "routes.toml"

    with pytest.raises(ag_config.ConfigError, match="does not exist") as raised:
        ag_routes.load(missing, _providers(tmp_path))

    assert str(missing) in str(raised.value)


def test_an_unreadable_route_registry_refuses_rather_than_reporting_no_routes(tmp_path):
    path = tmp_path / "routes.toml"
    path.write_bytes(b"schema_version = 2\n\xff\xfe[route]\n")

    with pytest.raises(ag_config.ConfigError, match="cannot be read"):
        ag_routes.load(path, _providers(tmp_path))


@pytest.mark.parametrize(
    ("harness", "expected"),
    [
        # `codex` is a real harness with no enabled pair in this milestone; the refusal names
        # the pair and the enabled pairs (capability.require owns that message).
        ("codex", "codex/openai-codex"),
        # An unknown harness is refused against the provider's declared dialect.
        ("some-harness", "some-harness/openai-codex"),
    ],
)
def test_an_impossible_harness_dialect_pair_is_refused_at_load(tmp_path, harness, expected):
    text = (
        'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
        'account = "github2"\n'
        f'model = "gpt-6-luna"\neffort = "high"\nharnesses = ["{harness}"]\n'
    )

    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    message = str(raised.value)
    assert "pi/openai-codex" in message
    assert "pi/openai-compatible" in message


def test_every_harness_of_a_route_is_checked_against_the_provider_dialect(tmp_path):
    # The first harness is valid and the second is not: checking only the first would load a
    # route a launch could never satisfy.
    text = """
schema_version = 2

[[route]]
id = "r"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["pi", "codex"]
"""
    with pytest.raises(ag_config.ConfigError, match="codex/openai-codex"):
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))


def test_a_route_over_openai_compatible_is_checked_against_that_dialect(tmp_path):
    text = """
schema_version = 2

[[route]]
id = "od"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["pi"]
"""
    registry = ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    assert registry.routes["od"].harnesses == ("pi",)


def test_a_claude_route_loads_through_the_real_registry(tmp_path):
    text = """
schema_version = 2

[[route]]
id = "claude-od"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
harnesses = ["claude"]
"""
    registry = ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    assert registry.routes["claude-od"].harnesses == ("claude",)


def test_a_claude_route_refuses_an_unsupported_provider_dialect(tmp_path):
    text = """
schema_version = 2

[[route]]
id = "wrong-dialect"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["claude"]
"""
    with pytest.raises(ag_config.ConfigError, match="claude/openai-codex") as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))

    assert "pi/openai-codex" in str(raised.value)
    assert "pi/openai-compatible" in str(raised.value)


def test_a_document_declaring_no_route_is_an_empty_registry(tmp_path):
    registry = ag_routes.load(_routes(tmp_path, "schema_version = 2\n"), _providers(tmp_path))

    assert registry.routes == {}


def test_one_invalid_route_refuses_the_whole_document(tmp_path):
    text = """
schema_version = 2

[[route]]
id = "good"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["pi"]

[[route]]
id = "bad"
provider = "nope"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["pi"]
"""
    with pytest.raises(ag_config.ConfigError, match="nope"):
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path))


# The two committed defaults load together: a route file is only meaningful against the
# provider registry it references, and both are the §5.5 facts. They ARE the shipped default
# layer (AGC-45), so this test is what keeps a fresh install's first read loadable.
DEFAULTS_PROVIDERS = pathlib.Path(ag_providers.__file__).parent / "providers.defaults.toml"
DEFAULTS_ROUTES = pathlib.Path(ag_routes.__file__).parent / "routes.defaults.toml"


def test_the_committed_route_defaults_load_against_the_committed_provider_defaults():
    registry = ag_routes.load(DEFAULTS_ROUTES, ag_providers.load(DEFAULTS_PROVIDERS))

    # CTL-238 added the second-account routes the default selection policies rank.
    assert sorted(registry.routes) == [
        "impl-github2-luna", "impl-volker-luna", "od-eco", "od-eco-github2", "review-sol",
    ]
    # §5.4: each route's resolved effort is its own stated value, never the provider's
    # documented default (`xhigh` here, which the OD route deliberately does not use).
    assert registry.routes["impl-github2-luna"].effort == "xhigh"
    assert registry.routes["review-sol"].effort == "medium"
    assert registry.routes["od-eco"].effort == "high"
    assert (registry.routes["review-sol"].provider, registry.routes["review-sol"].model) == (
        "openai-codex",
        "gpt-6.2-sol",
    )
    assert registry.routes["od-eco"].account == "volker"
    assert all(route.harnesses == ("pi",) for route in registry.routes.values())


# ----------------------------------------------------- schema 2: arrays of tables
#
# A route is a `[[route]]` element naming itself with `id = "..."`, so a route id with a dot
# in it is a value and needs no quoting. Two `[[route]]` entries with the same id are two
# array elements TOML accepts, so the duplicate check is the loader's own.

V2_PROVIDERS = """
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"

[[provider.account]]
id = "github2"
auth_home = "~/.pi-codex-github2"
"""

V2_ROUTES = """
schema_version = 2

[[route]]
id = "impl-github2-luna"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "high"
harnesses = ["pi"]
"""


def test_a_schema_2_route_document_loads(tmp_path):
    registry = ag_routes.load(_routes(tmp_path, V2_ROUTES), _providers(tmp_path, V2_PROVIDERS))

    route = registry.routes["impl-github2-luna"]
    assert (route.provider, route.account) == ("openai-codex", "github2")
    assert (route.model, route.effort) == ("gpt-6-luna", "high")
    assert route.harnesses == ("pi",)


def test_a_route_id_containing_a_dot_is_a_plain_value_and_needs_no_quoting(tmp_path):
    text = (
        'schema_version = 2\n\n[[route]]\nid = "impl.gpt-6.2"\nprovider = "openai-codex"\n'
        'account = "github2"\nmodel = "gpt-6.2-sol"\neffort = "medium"\nharnesses = ["pi"]\n'
    )

    registry = ag_routes.load(_routes(tmp_path, text), _providers(tmp_path, V2_PROVIDERS))

    assert list(registry.routes) == ["impl.gpt-6.2"]
    assert registry.routes["impl.gpt-6.2"].model == "gpt-6.2-sol"


def test_a_schema_1_route_document_is_refused_naming_the_version_and_the_new_shape(tmp_path):
    path = _routes(
        tmp_path,
        'schema_version = 1\n\n[route."r"]\nprovider = "openai-codex"\naccount = "github2"\n'
        'model = "m"\neffort = "high"\nharnesses = ["pi"]\n',
    )

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_routes.load(path, _providers(tmp_path, V2_PROVIDERS))

    message = str(raised.value)
    assert str(path) in message
    assert "must be 2" in message
    assert "found 1" in message
    # This file is told about ROUTES: the shape string is per registry, so a routes document is
    # never handed a provider's arrays.
    assert 'one [[route]] element per assignment (id = "<id>")' in message
    assert "provider" not in message
    assert "unknown" not in message.lower()
    assert raised.value.exit_code == 2


def test_a_duplicate_route_id_is_refused(tmp_path):
    text = (
        'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'
        'account = "github2"\nmodel = "a"\neffort = "high"\nharnesses = ["pi"]\n\n'
        '[[route]]\nid = "r"\nprovider = "openai-codex"\naccount = "github2"\n'
        'model = "b"\neffort = "high"\nharnesses = ["pi"]\n'
    )

    assert [entry["id"] for entry in tomllib.loads(text)["route"]] == ["r", "r"]

    with pytest.raises(ag_config.ConfigError, match="route id 'r' is declared twice") as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path, V2_PROVIDERS))

    assert str(tmp_path / "routes.toml") in str(raised.value)


# A route element with the required `id` and `provider`, so each case below can add the one
# field it is about.
ELEMENT = 'schema_version = 2\n\n[[route]]\nid = "r"\nprovider = "openai-codex"\n'


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A route ELEMENT must be a table: `route = [3]` parses as a list of integers.
        ("schema_version = 2\nroute = [3]\n", "must be a table"),
        # Schema 2 names every element, and an `id` must be a usable string.
        (
            'schema_version = 2\n\n[[route]]\nid = 3\nprovider = "openai-codex"\n',
            "non-empty string",
        ),
        (
            'schema_version = 2\n\n[[route]]\nid = ""\nprovider = "openai-codex"\n',
            "non-empty string",
        ),
        # An empty value is not a declared field, whichever field it is.
        (
            ELEMENT + 'account = ""\nmodel = "m"\neffort = "high"\nharnesses = ["pi"]\n',
            "non-empty string",
        ),
    ],
)
def test_a_schema_2_route_element_that_is_malformed_is_refused(tmp_path, text, expected):
    path = _routes(tmp_path, text)

    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_routes.load(path, _providers(tmp_path, V2_PROVIDERS))

    assert str(path) in str(raised.value)


def test_the_old_root_table_route_shape_is_refused_as_the_schema_1_shape(tmp_path):
    text = (
        'schema_version = 2\n\n[route."r"]\nprovider = "openai-codex"\naccount = "github2"\n'
        'model = "m"\neffort = "high"\nharnesses = ["pi"]\n'
    )

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_routes.load(_routes(tmp_path, text), _providers(tmp_path, V2_PROVIDERS))

    message = str(raised.value)
    assert str(tmp_path / "routes.toml") in message
    assert "schema 1 shape" in message
    assert 'one [[route]] element per assignment (id = "<id>")' in message
    assert "must be quoted" not in message
    assert "provider" not in message
