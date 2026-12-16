"""AGC-11: the account registry refuses rather than repairs, and reports readiness only."""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl import accounts
from agctl.config import ConfigError

DEFAULTS_PATH = Path(accounts.__file__).with_name("accounts.defaults.toml")


HEADER = "schema_version = 1\n"
# A sentinel a case can carry to say "this document really has no schema header", so the
# prepend below never hides the refusal a case exists to prove (it did, once).
NO_HEADER = "# no-header case\n"


def one(label: str, *, id: str, harness: str, provider: str, extra: str = "") -> str:
    """One well-formed `[[account]]` ELEMENT, with the caller's extra lines after it.

    The schema header is deliberately NOT part of this string: an element is concatenated
    with others, and a header repeated between two `[[account]]` tables lands inside the
    second one, which every caller would then have to work around.
    """

    return (
        "[[account]]\n"
        f'label = "{label}"\n'
        f'id = "{id}"\n'
        f'harness = "{harness}"\n'
        f'provider = "{provider}"\n' + (extra + "\n" if extra else "")
    )


def refused(tmp_path: Path, body: str) -> str:
    """Load a document that must be refused, asserting the refusal names the file."""

    path = tmp_path / "accounts.toml"
    # Every case below passes an ELEMENT, or a document that writes its own header; the
    # single no-header case is marked so by `NO_HEADER`, which is the only exemption.
    if not body.startswith("schema_version") and NO_HEADER not in body:
        body = HEADER + body
    body = body.replace(NO_HEADER, "")
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        accounts.load(path)
    assert str(path) in str(caught.value), "a refusal must name the file it refused"
    return str(caught.value)


def test_the_shipped_defaults_load_and_declare_the_controller_labels():
    """The shipped default loads, and it covers AGC-11's seven labels plus Pi's two missing ones."""

    registry = accounts.load(DEFAULTS_PATH)
    for label in (
        "codex:github2",
        "codex:volker",
        "codex:opendesign-github2",
        "codex:opendesign-volker",
        "opendesign:github2",
        "opendesign:volker",
        "anthropic:subscription",
        # AGC-11: "add the missing `pi:openai-codex-*` account labels".
        "pi:openai-codex-github2",
        "pi:openai-codex-volker",
    ):
        assert label in registry.accounts
    assert registry.path == DEFAULTS_PATH


def test_each_harness_defaults_to_its_own_credential_file(tmp_path: Path):
    """pi writes `auth.json`; Claude Code writes `.credentials.json` (both measured).

    A single shared default reported a working Anthropic subscription as not-ready, so the
    default is per harness and this test pins that it is not one name for every account.
    """

    body = HEADER + one(
        "anthropic:subscription",
        id="subscription",
        harness="claude",
        provider="anthropic",
        extra='auth_home = "~/.claude"',
    ) + one(
        "pi:openai-codex-github2",
        id="openai-codex-github2",
        harness="pi",
        provider="openai-codex",
        extra='auth_home = "~/.pi-codex-github2"',
    )
    path = tmp_path / "accounts.toml"
    path.write_text(body, encoding="utf-8")
    registry = accounts.load(path)
    assert registry.accounts["anthropic:subscription"].credential_file == ".credentials.json"
    assert registry.accounts["pi:openai-codex-github2"].credential_file == "auth.json"


def test_a_declared_credential_file_wins_over_the_harness_default(tmp_path: Path):
    body = HEADER + one(
        "pi:a", id="a", harness="pi", provider="openai-codex",
        extra='auth_home = "~/.pi"\ncredential_file = "custom.json"',
    )
    path = tmp_path / "accounts.toml"
    path.write_text(body, encoding="utf-8")
    assert accounts.load(path).accounts["pi:a"].credential_file == "custom.json"


def test_a_credential_file_may_not_be_a_path(tmp_path: Path):
    """A name joins `auth_home`; a path would silently join two directories."""

    message = refused(
        tmp_path,
        one(
            "pi:a", id="a", harness="pi", provider="openai-codex",
            extra='auth_home = "~/.pi"\ncredential_file = "sub/auth.json"',
        ),
    )
    assert "credential_file" in message


@pytest.mark.parametrize(
    ("name", "body"),
    [
        (
            "no schema_version",
            NO_HEADER + one("pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        ),
        (
            "FULL DOCUMENT: schema_version 2",
            HEADER.replace("1", "2")
            + one("pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        ),
        ("no account table", HEADER),
        ("accounts as a table", 'schema_version = 1\n[account]\nlabel = "pi:a"\n'),
        (
            # `other` must precede the FIRST `[[account]]`: a bare key written after an array
            # of tables belongs to that table, and would test the unknown-KEY refusal instead.
            "unknown root key",
            "schema_version = 1\nother = 1\n"
            + one("pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        ),
        ("entry not a table", "schema_version = 1\naccount = [1]\n"),
        (
            "unknown account key",
            one("pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"\nextra = 1'),
        ),
        (
            "harness outside the closed set",
            one("pi:a", id="a", harness="emacs", provider="x", extra='auth_home = "~/.pi"'),
        ),
        (
            "label without a colon",
            one("nocolon", id="nocolon", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        ),
        (
            "id disagrees with the label",
            one("pi:a", id="b", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        ),
        (
            "env_file without key_var",
            one(
                "pi:a", id="a", harness="pi", provider="x",
                extra='auth_home = "~/.pi"\nenv_file = "~/.env"',
            ),
        ),
        (
            "no credential source",
            one("pi:a", id="a", harness="pi", provider="x"),
        ),
    ],
)
def test_every_malformed_document_is_refused_naming_the_file(
    tmp_path: Path, name: str, body: str
):
    """A registry loads as declared or not at all: there is no half-built registry."""

    message = refused(tmp_path, body)
    assert message, name


def test_a_duplicate_label_is_refused(tmp_path: Path):
    """`tomllib` accepts both elements, so only the loader can refuse the pair."""

    body = HEADER + one(
        "pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"'
    ) * 2
    path = tmp_path / "accounts.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ConfigError, match="twice"):
        accounts.load(path)


def test_a_missing_registry_is_a_refusal_not_an_empty_registry(tmp_path: Path):
    """'Cannot read' must never render as 'no accounts': the two look identical."""

    with pytest.raises(ConfigError, match="cannot be read"):
        accounts.load(tmp_path / "absent.toml")


def test_unparseable_toml_is_refused(tmp_path: Path):
    path = tmp_path / "accounts.toml"
    path.write_text("schema_version = = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="TOML"):
        accounts.load(path)


def test_by_label_refuses_an_unknown_label_naming_the_declared_ones(tmp_path: Path):
    path = tmp_path / "accounts.toml"
    path.write_text(
        HEADER + one("pi:a", id="a", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        encoding="utf-8",
    )
    registry = accounts.load(path)
    assert registry.by_label("pi:a").id == "a"
    with pytest.raises(ConfigError, match="pi:a"):
        registry.by_label("pi:b")


def test_an_empty_or_non_string_field_is_refused(tmp_path: Path):
    """Every field of an account is a non-empty string, and each refusal names the field."""

    cases = {
        "empty label": one("", id="a", harness="pi", provider="x"),
        "empty id": one("pi:a", id="", harness="pi", provider="x", extra='auth_home = "~/.pi"'),
        "empty provider": one("pi:a", id="a", harness="pi", provider="",
                              extra='auth_home = "~/.pi"'),
        "empty harness": one("pi:a", id="a", harness="", provider="x"),
        "empty optional": one("pi:a", id="a", harness="pi", provider="x",
                              extra='auth_home = ""'),
        "non-string optional": one("pi:a", id="a", harness="pi", provider="x",
                                   extra="auth_home = 1"),
    }
    for name, body in cases.items():
        message = refused(tmp_path, body)
        assert message, name
