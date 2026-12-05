"""The provider registry: strict load, naming file/table/field on every refusal.

Every case here is a document a reader could plausibly write; each one must either load
exactly as declared or refuse with exit 2, naming the file and the field, and never leave a
partially built registry behind.
"""

from __future__ import annotations

import pathlib
import tomllib

import pytest

from agctl import config as ag_config
from agctl import providers as ag_providers

VALID = """
schema_version = 1

[provider."openai-codex"]
kind = "openai-subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"

[provider."openai-codex".account."volker"]
auth_home = "~/.pi-codex-volker"

[provider."opendesign"]
kind = "openai-compatible"
api_dialect = "openai-compatible"
base_url = "https://amr-link.open-design.ai/v1"

[provider."opendesign".account."volker"]
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "secrets.env"
"""


def _write(tmp_path: pathlib.Path, text: str, name: str = "providers.toml") -> pathlib.Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_valid_document_loads_every_declared_fact(tmp_path):
    registry = ag_providers.load(_write(tmp_path, VALID))

    assert registry.path == tmp_path / "providers.toml"
    assert sorted(registry.providers) == ["openai-codex", "opendesign"]

    codex = registry.providers["openai-codex"]
    assert codex.kind == "openai-subscription"
    assert codex.api_dialect == "openai-codex"
    assert codex.base_url is None
    # `default_effort` is documentation: it is loaded and reported, and no route reads it.
    assert codex.default_effort == "xhigh"
    assert sorted(codex.accounts) == ["volker"]
    # `~` is expanded and a relative path is resolved against the registry's own directory,
    # once, here at load; no consumer joins a path again.
    assert codex.accounts["volker"].auth_home == str(
        pathlib.Path("~").expanduser() / ".pi-codex-volker"
    )
    assert codex.accounts["volker"].key_var is None
    assert codex.accounts["volker"].env_file is None

    opendesign = registry.providers["opendesign"]
    assert opendesign.base_url == "https://amr-link.open-design.ai/v1"

    od_account = opendesign.accounts["volker"]
    assert od_account.key_var == "OPENDESIGN_API_KEY_VOLKER"
    assert od_account.env_file == tmp_path / "secrets.env"
    assert od_account.auth_home is None


def test_a_quoted_dotted_id_is_one_provider_key(tmp_path):
    # Quoting is the documented spelling, and it yields ONE provider id per table.
    registry = ag_providers.load(_write(tmp_path, VALID))

    assert "openai-codex" in registry.providers
    assert "openai" not in registry.providers


def test_a_hyphenated_id_needs_no_quotes_to_stay_one_key(tmp_path):
    # TOML nests on the DOT, so `openai-codex` has no dot: quoted and bare spellings parse
    # identically and both yield one provider id. Only an id that CONTAINS a dot splits.
    bare = _write(tmp_path, VALID.replace('[provider."openai-codex"]', "[provider.openai-codex]"))

    registry = ag_providers.load(bare)

    assert "openai-codex" in registry.providers


def test_a_dotted_provider_id_is_refused_rather_than_read_as_nested_tables(tmp_path):
    # A real id with a dot in it (`gpt-6.2-sol`-shaped service names exist) is `provider.gpt-6`
    # + `.2-sol` when unquoted: the registry would see a provider of only sub-tables and no
    # service fact at all, so the refusal names the id TOML actually produced and says to quote.
    text = 'schema_version = 1\n\n[provider.gpt-6.2-sol]\nkind = "openai-subscription"\n'

    with pytest.raises(ag_config.ConfigError, match="quote every dotted id") as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert "gpt-6" in message
    assert "provider table needs the scalar keys" in message


def test_a_document_declaring_no_provider_is_an_empty_registry(tmp_path):
    # A well-formed document that declares nothing loads as an empty registry; it is not a
    # malformed document reported as "no entries" (the malformed cases below each refuse).
    registry = ag_providers.load(_write(tmp_path, "schema_version = 1\n"))

    assert registry.providers == {}


def test_an_absent_registry_file_refuses_naming_the_path(tmp_path):
    missing = tmp_path / "providers.toml"

    with pytest.raises(ag_config.ConfigError, match="does not exist") as raised:
        ag_providers.load(missing)

    assert str(missing) in str(raised.value)
    assert raised.value.exit_code == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A parse failure names the file and the parser's own reason.
        ("[provider\n", "cannot be read as TOML"),
        # An undecodable byte sequence is a read failure, never an empty registry.
        (None, "cannot be read"),
        # `schema_version` is mandatory and has exactly one legal value.
        ('[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n', "schema_version"),
        ("schema_version = 2\n", "must be 1"),
        ('schema_version = "1"\n', "must be 1"),
        # `true == 1` in Python: the boolean form must not pass as the integer 1.
        ("schema_version = true\n", "must be 1"),
        # Only `schema_version` and the one table may appear at the top level.
        ("schema_version = 1\n[providers]\n", "unknown key"),
        # The registry table itself must be a table.
        ("schema_version = 1\nprovider = 3\n", r"\[provider\] must be a table"),
        # A provider entry must be a table.
        ('schema_version = 1\n[provider]\nx = 3\n', r'\[provider\."x"\] must be a table'),
        # Only the declared provider keys (plus `account`) may appear.
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            'base_uri = "u"\n',
            "unknown key",
        ),
        # `account` itself must be a table.
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            'account = ["a"]\n',
            "must be a table",
        ),
        # An account entry must be a table, and only account keys may appear in it.
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            '[provider."p".account]\na = 3\n',
            r'account\."a"\] must be a table',
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            '[provider."p".account."a"]\nkey_var = "V"\nkeyvar = "W"\n',
            "unknown key",
        ),
        # Required service facts, and their type/emptiness. A provider that declares an
        # account is a real provider table (not a bare dotted id), so it reaches the normal
        # field checks.
        (
            'schema_version = 1\n[provider."p"]\napi_dialect = "openai-codex"\n'
            '[provider."p".account."a"]\nkey_var = "V"\n',
            "missing the required key 'kind'",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\n'
            '[provider."p".account."a"]\nkey_var = "V"\n',
            "missing the required key 'api_dialect'",
        ),
        ('schema_version = 1\n[provider."p"]\nkind = 3\napi_dialect = "openai-codex"\n', "non-empty string"),
        (
            'schema_version = 1\n[provider."p"]\nkind = ""\napi_dialect = "openai-codex"\n',
            "non-empty string",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            "base_url = 3\n",
            "non-empty string",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            '[provider."p".account."a"]\nauth_home = 3\n',
            "non-empty string",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            '[provider."p".account."a"]\nkey_var = ""\nauth_home = "~"\n',
            "non-empty string",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            "default_effort = \"\"\n",
            "non-empty string",
        ),
        (
            'schema_version = 1\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n'
            '[provider."p".account."a"]\nkey_var = "V"\nkey_var = "W"\n',
            "TOML",  # a duplicate key is tomllib's own refusal, named with the file
        ),
    ],
)
def test_a_malformed_provider_document_refuses_and_names_the_problem(tmp_path, text, expected):
    path = tmp_path / "providers.toml"
    if text is None:
        # One byte sequence that is not UTF-8: the read itself fails, and that must never be
        # reported as "no providers".
        path.write_bytes(b"schema_version = 1\n\xff\xfe[provider]\n")
    else:
        path.write_text(text, encoding="utf-8")

    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_providers.load(path)

    assert str(path) in str(raised.value)


def test_an_unknown_api_dialect_names_the_provider_and_the_valid_dialects(tmp_path):
    text = """
schema_version = 1

[provider."dark"]
kind = "anthropic"
api_dialect = "anthropic-messages"
"""
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert "dark" in message
    assert "openai-codex" in message
    assert "openai-compatible" in message


@pytest.mark.parametrize("effort", ["maximum", "HIGH", "lo"])
def test_an_invalid_default_effort_refuses_naming_the_value_and_the_set(tmp_path, effort):
    text = f"""
schema_version = 1

[provider."p"]
kind = "x"
api_dialect = "openai-codex"
default_effort = "{effort}"
"""
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert repr(effort) in message
    for valid in ("off", "minimal", "low", "medium", "high", "xhigh", "max"):
        assert valid in message


def test_every_declared_effort_value_is_accepted(tmp_path):
    text = """
schema_version = 1

[provider."p"]
kind = "x"
api_dialect = "openai-codex"
default_effort = "off"
"""
    assert ag_providers.load(_write(tmp_path, text)).providers["p"].default_effort == "off"


@pytest.mark.parametrize(
    ("account_body", "expected"),
    [
        # An account that names no credential source cannot be resolved by anything: it is a
        # declaration of nothing, so it is refused rather than reported as an empty account.
        ("", "declares no credential source"),
        # `env_file` names the file a variable is read from; without `key_var` there is no
        # name to read, so the file would never be consulted.
        ('env_file = "s.env"\n', "env_file without key_var"),
    ],
)
def test_an_account_must_declare_a_usable_credential_source(tmp_path, account_body, expected):
    text = (
        'schema_version = 1\n\n[provider."p"]\nkind = "x"\napi_dialect = "openai-codex"\n\n'
        '[provider."p".account."a"]\n' + account_body
    )
    with pytest.raises(ag_config.ConfigError, match=expected) as raised:
        ag_providers.load(_write(tmp_path, text))

    assert 'account."a"' in str(raised.value)


def test_a_provider_declaring_no_account_is_valid(tmp_path):
    # Subscription providers (an agent directory per account) may declare accounts too, but a
    # provider with none is not an error: nothing references it yet.
    text = """
schema_version = 1

[provider."p"]
kind = "x"
api_dialect = "openai-codex"
"""
    registry = ag_providers.load(_write(tmp_path, text))

    assert registry.providers["p"].accounts == {}


def test_one_invalid_entry_refuses_the_whole_document(tmp_path):
    # A valid entry beside an invalid one must not yield a registry holding only the valid one:
    # the refusal is all-or-nothing ("no partially built registry").
    text = """
schema_version = 1

[provider."good"]
kind = "x"
api_dialect = "openai-codex"

[provider."bad"]
kind = "x"
api_dialect = "anthropic-messages"
"""
    with pytest.raises(ag_config.ConfigError, match="anthropic-messages"):
        ag_providers.load(_write(tmp_path, text))


def test_an_account_credential_path_resolves_against_the_registry_directory(tmp_path):
    # The registry lives under $CONTROLLER_HOME, not the caller's cwd: a relative `env_file`
    # is the registry's neighbour, so the file is found wherever the CLI is invoked from.
    home = tmp_path / "controller"
    home.mkdir()
    registry = home / "providers.toml"
    registry.write_text(
        """
schema_version = 1

[provider."od"]
kind = "openai-compatible"
api_dialect = "openai-compatible"

[provider."od".account."volker"]
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = ".env.ai"
""",
        encoding="utf-8",
    )

    loaded = ag_providers.load(registry)

    assert loaded.providers["od"].accounts["volker"].env_file == home / ".env.ai"


# The committed sample beside the module is *data*, never a default: nothing here reads it at
# run time (DESIGN §5.1), so this test is the only thing that keeps it loadable. A sample the
# shipped loader refuses would ship an adopter a starting point that does not start.
SAMPLE = pathlib.Path(ag_providers.__file__).parent / "providers.sample.toml"


def test_the_committed_provider_sample_loads_through_the_shipped_loader():
    registry = ag_providers.load(SAMPLE)

    assert sorted(registry.providers) == ["openai-codex", "opendesign"]

    codex = registry.providers["openai-codex"]
    assert codex.kind == "openai-subscription"
    assert codex.api_dialect == "openai-codex"
    assert codex.base_url is None
    assert sorted(codex.accounts) == ["github2", "volker"]
    # The DESIGN §5.5 agent directories, literally, resolved once at load.
    assert codex.accounts["volker"].auth_home == str(
        pathlib.Path("~").expanduser() / ".pi-codex-volker"
    )
    assert codex.accounts["github2"].auth_home == str(
        pathlib.Path("~").expanduser() / ".pi-codex-github2"
    )

    opendesign = registry.providers["opendesign"]
    assert opendesign.kind == "openai-compatible"
    assert opendesign.api_dialect == "openai-compatible"
    assert opendesign.base_url == "https://amr-link.open-design.ai/v1"
    assert sorted(opendesign.accounts) == ["github2", "volker"]
    # Both OD accounts name their own variable and read it out of the sourceable file.
    for account_id, key_var in (
        ("volker", "OPENDESIGN_API_KEY_VOLKER"),
        ("github2", "OPENDESIGN_API_KEY_GITHUB2"),
    ):
        account = opendesign.accounts[account_id]
        assert account.key_var == key_var
        assert account.env_file == pathlib.Path("~").expanduser() / ".env.ai"
        assert account.auth_home is None


# ----------------------------------------------------- schema 2: arrays of tables
#
# The id of a provider or account is a VALUE (`id = "..."`) rather than a table header, so
# TOML has no dotted key to split and no id ever needs quoting. What TOML stops doing for the
# loader is refusing a duplicate id: two `[[provider]]` entries with `id = "a"` are two
# distinct array elements and both parse, so the loader must own that check.

V2 = """
schema_version = 2

[[provider]]
id = "openai-codex"
kind = "openai-subscription"
api_dialect = "openai-codex"

[[provider.account]]
id = "volker"
auth_home = "~/.pi-codex-volker"

[[provider]]
id = "opendesign"
kind = "openai-compatible"
api_dialect = "openai-compatible"

[[provider.account]]
id = "volker"
key_var = "OPENDESIGN_API_KEY_VOLKER"
env_file = "secrets.env"
"""


def test_a_schema_2_document_loads_as_an_array_of_tables(tmp_path):
    registry = ag_providers.load(_write(tmp_path, V2))

    assert sorted(registry.providers) == ["openai-codex", "opendesign"]
    assert registry.providers["openai-codex"].kind == "openai-subscription"
    assert sorted(registry.providers["openai-codex"].accounts) == ["volker"]
    assert registry.providers["openai-codex"].accounts["volker"].auth_home == str(
        pathlib.Path("~").expanduser() / ".pi-codex-volker"
    )
    # A relative credential path still resolves against the registry's own directory, once.
    assert registry.providers["opendesign"].accounts["volker"].env_file == tmp_path / "secrets.env"


def test_an_id_containing_a_dot_is_a_plain_value_and_needs_no_quoting(tmp_path):
    # The whole point of the grammar: `gpt-6.2-sol` is a value now, so the rule "quote every
    # dotted id" has nothing left to describe.
    text = (
        'schema_version = 2\n\n[[provider]]\nid = "gpt-6.2-sol"\nkind = "x"\n'
        'api_dialect = "openai-codex"\n'
    )

    registry = ag_providers.load(_write(tmp_path, text))

    assert list(registry.providers) == ["gpt-6.2-sol"]


def test_a_schema_1_document_is_refused_naming_the_version_and_the_new_shape(tmp_path):
    # Schema 1 is never translated or upgraded: a silent rewrite would turn a deliberate
    # operator decision into an invisible edit. The refusal states what to write instead.
    path = _write(
        tmp_path,
        'schema_version = 1\n\n[provider."openai-codex"]\nkind = "x"\n'
        'api_dialect = "openai-codex"\n',
    )

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_providers.load(path)

    message = str(raised.value)
    assert str(path) in message
    assert "must be 2" in message
    assert "found 1" in message
    assert "[[provider]]" in message
    assert "[[provider.account]]" in message
    assert raised.value.exit_code == 2


def test_the_schema_1_refusal_is_actionable_and_never_an_unknown_version(tmp_path):
    # "unknown version" names nothing an operator can act on; the message must say which
    # version was found and which shape to write.
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_providers.load(_write(tmp_path, "schema_version = 1\n"))

    message = str(raised.value)
    assert "unknown" not in message.lower()
    assert "array of tables" in message


def test_a_duplicate_provider_id_is_refused(tmp_path):
    # This document PARSES (proved below), so only the loader's own check can refuse it.
    text = (
        'schema_version = 2\n\n[[provider]]\nid = "a"\nkind = "x"\napi_dialect = "openai-codex"\n\n'
        '[[provider]]\nid = "a"\nkind = "x"\napi_dialect = "openai-codex"\n'
    )

    assert [entry["id"] for entry in tomllib.loads(text)["provider"]] == ["a", "a"]

    with pytest.raises(ag_config.ConfigError, match="provider id \"a\" is declared twice") as raised:
        ag_providers.load(_write(tmp_path, text))

    assert str(tmp_path / "providers.toml") in str(raised.value)


def test_a_duplicate_account_id_within_one_provider_is_refused(tmp_path):
    text = (
        'schema_version = 2\n\n[[provider]]\nid = "p"\nkind = "x"\napi_dialect = "openai-codex"\n\n'
        '[[provider.account]]\nid = "a"\nkey_var = "V"\n\n'
        '[[provider.account]]\nid = "a"\nkey_var = "W"\n'
    )

    assert [account["id"] for account in tomllib.loads(text)["provider"][0]["account"]] == [
        "a",
        "a",
    ]

    with pytest.raises(ag_config.ConfigError, match='declares account id "a" twice') as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert 'provider "p"' in message


def test_the_same_account_id_under_two_different_providers_is_allowed(tmp_path):
    # The other direction of the rule. `volker` is legitimately an account of both services,
    # so a check that refused this would refuse a real document to protect nothing.
    registry = ag_providers.load(_write(tmp_path, V2))

    assert registry.providers["openai-codex"].accounts["volker"].key_var is None
    assert (
        registry.providers["opendesign"].accounts["volker"].key_var
        == "OPENDESIGN_API_KEY_VOLKER"
    )


def test_an_orphaned_account_array_is_refused_by_name(tmp_path):
    # TOML gives `[[provider.account]]` to the most recently declared `[[provider]]`; a file
    # that opens with an account produces an account on no provider. The refusal names the
    # account id, never an array index (an index would tell a reader nothing to fix).
    text = 'schema_version = 2\n\n[[provider.account]]\nid = "ghost"\nauth_home = "x"\n'

    with pytest.raises(ag_config.ConfigError, match="ghost") as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert "[[provider]]" in message


def test_an_account_array_before_its_provider_never_joins_a_provider(tmp_path):
    # The half TOML refuses itself: an orphan account followed by a provider is a parse error,
    # so no path can attach the account to that provider. Proving it is refused -- rather than
    # loaded with the account silently on the following provider -- is the point here.
    text = (
        'schema_version = 2\n\n[[provider.account]]\nid = "ghost"\nauth_home = "x"\n\n'
        '[[provider]]\nid = "shadow"\nkind = "x"\napi_dialect = "openai-codex"\n'
    )

    with pytest.raises(ag_config.ConfigError, match="cannot be read as TOML"):
        ag_providers.load(_write(tmp_path, text))


def test_the_old_root_table_shape_is_refused_as_the_schema_1_shape(tmp_path):
    # `[provider."a"]` is a root table, not an array element: it is the schema 1 spelling, and
    # the refusal says which array to write instead of naming a quoting rule that no longer
    # exists.
    text = 'schema_version = 2\n\n[provider."a"]\nkind = "x"\napi_dialect = "openai-codex"\n'

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_providers.load(_write(tmp_path, text))

    message = str(raised.value)
    assert str(tmp_path / "providers.toml") in message
    assert "schema 1 shape" in message
    assert "[[provider]]" in message
    assert "must be quoted" not in message
    assert "quote every dotted id" not in message
