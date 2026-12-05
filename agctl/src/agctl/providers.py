"""The provider registry: services and their accounts, loaded strictly from `providers.toml`.

DESIGN §5.1 splits the launch identity three ways. A **provider** is a service and its
protocol (`openai-codex`, `opendesign`); an **account** is a subscription or credential within
that service (`volker`, `github2`). Two OpenDesign accounts are two accounts of one provider,
never two providers, because the service, its base URL and its protocol are identical.

Rules this module keeps:

* **Strict and additive.** An unknown key, a malformed table, an invalid enum value, a
  duplicate identity or a bad `schema_version` refuses the whole document (exit 2), naming the
  file, the table and the field. A registry is either loaded as declared or not built at all —
  there is no partially built registry.
* **Absence is a refusal, never "no providers".** A named but missing registry file is a
  configuration error naming the path; a file that cannot be parsed is that error with the
  parser's own reason.
* **Paths are translated once, here.** `~` expands and a relative `env_file`/`auth_home`
  resolves against the registry file's own directory, so a consumer never joins a path again.
* **`default_effort` is documentation.** It is loaded for display only (DESIGN §5.4: every
  route states its effort explicitly). No route and no launch reads it; `routes.py` never
  consults a provider for an effort.
* **The samples beside this module are never a default.** The live files are
  `$CONTROLLER_HOME/providers.toml`; nothing here falls back to `providers.sample.toml`.

A refusal is a `ConfigError` (`.config`), never a second error type.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .capability import check_effort
from .config import ConfigError, expand

SCHEMA_KEY = "schema_version"
SCHEMA_VERSION = 1
PROVIDER_TABLE = "provider"
ACCOUNT_TABLE = "account"

# The dialects a provider may declare in this milestone (DESIGN §5.2's two Pi rows). The
# capability table owns the same two names as PAIRS; this set is the dialect half.
DIALECTS = frozenset({"openai-codex", "openai-compatible"})
PROVIDER_KEYS = frozenset({"kind", "base_url", "api_dialect", "default_effort"})
ACCOUNT_KEYS = frozenset({"auth_home", "key_var", "env_file"})


@dataclass(frozen=True)
class Account:
    """One subscription or credential within a provider.

    `auth_home` is an absolute agent directory (a Pi subscription keeps its auth file there);
    `key_var` names the environment variable a service key is read from, optionally with the
    `env_file` it can be read out of. Both paths are already resolved at load.
    """

    id: str
    auth_home: str | None
    key_var: str | None
    env_file: Path | None


@dataclass(frozen=True)
class Provider:
    """One service and its protocol, with its declared accounts."""

    id: str
    kind: str
    api_dialect: str
    base_url: str | None
    default_effort: str | None
    accounts: Mapping[str, Account]


@dataclass(frozen=True)
class ProviderRegistry:
    """The loaded document, bound to the file it came from."""

    path: Path
    providers: Mapping[str, Provider]


def _read_document(path: Path) -> dict[str, Any]:
    """Read and parse one registry file; every failure names the path and its own reason."""

    if not path.exists():
        raise ConfigError(f"{path}: file does not exist")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read ({error})") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: cannot be read as TOML ({error})") from None


def _check_schema_version(document: Mapping[str, Any], path: Path) -> None:
    """`schema_version` is mandatory, an integer (never the boolean `true`), and exactly 1."""

    if SCHEMA_KEY not in document:
        raise ConfigError(
            f"{path}: {SCHEMA_KEY} is required and must be {SCHEMA_VERSION} (it is absent)"
        )
    found = document[SCHEMA_KEY]
    # `true == 1` in Python, so a boolean must be refused explicitly rather than admitted as
    # the integer: a `schema_version = true` document is a typo, not version one.
    if isinstance(found, bool) or not isinstance(found, int) or found != SCHEMA_VERSION:
        raise ConfigError(f"{path}: {SCHEMA_KEY} must be {SCHEMA_VERSION}, found {found!r}")


def _check_keys(table: Mapping[str, Any], allowed: frozenset[str], where: str, path: Path) -> None:
    """Refuse any key outside `allowed`, naming the table and each offending key."""

    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{path}: {where} names unknown key(s): {', '.join(unknown)}")


def _nonempty_str(value: Any, label: str, path: Path) -> str:
    """A non-empty, non-blank string, or a refusal naming the label and the offending value."""

    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {label} must be a non-empty string, found {value!r}")
    return value


def _required_str(
    table: Mapping[str, Any], key: str, label: str, path: Path
) -> str:
    """A mandatory string field of a table, refused by name when it is missing."""

    if key not in table:
        raise ConfigError(f"{path}: {label} is missing the required key {key!r}")
    return _nonempty_str(table[key], f"{label} key {key!r}", path)


def _optional_str(table: Mapping[str, Any], key: str, label: str, path: Path) -> str | None:
    """An optional string field: absent is `None`, present must be a non-empty string."""

    if key not in table:
        return None
    return _nonempty_str(table[key], f"{label} key {key!r}", path)


def _account(
    account_id: str, body: Any, provider_id: str, path: Path
) -> Account:
    """One `[provider.<p>.account.<a>]` table, its paths resolved against the registry."""

    label = f'[provider."{provider_id}".{ACCOUNT_TABLE}."{account_id}"]'
    if not isinstance(body, dict):
        raise ConfigError(f"{path}: {label} must be a table, found {type(body).__name__}")
    _check_keys(body, ACCOUNT_KEYS, label, path)
    auth_home = _optional_str(body, "auth_home", label, path)
    key_var = _optional_str(body, "key_var", label, path)
    declared_file = _optional_str(body, "env_file", label, path)
    if key_var is None and declared_file is not None:
        raise ConfigError(
            f"{path}: {label} declares an env_file without key_var, so no variable names "
            "the value to read"
        )
    if auth_home is None and key_var is None:
        raise ConfigError(
            f"{path}: {label} declares no credential source (neither auth_home nor key_var)"
        )
    resolved_home = None if auth_home is None else str(expand(auth_home, path.parent))
    resolved_file = None if declared_file is None else expand(declared_file, path.parent)
    return Account(
        id=account_id,
        auth_home=resolved_home,
        key_var=key_var,
        env_file=resolved_file,
    )


def _accounts(body: Mapping[str, Any], provider_id: str, path: Path) -> Mapping[str, Account]:
    """The `account` subtable of one provider; absent means no declared accounts."""

    table = body.get(ACCOUNT_TABLE, {})
    if not isinstance(table, dict):
        raise ConfigError(
            f'{path}: [provider."{provider_id}".{ACCOUNT_TABLE}] must be a table, '
            f"found {type(table).__name__}"
        )
    return {
        account_id: _account(account_id, account_body, provider_id, path)
        for account_id, account_body in table.items()
    }


def _documented_effort(body: Mapping[str, Any], label: str, path: Path) -> str | None:
    """The provider's documentation-only effort, validated against the closed vocabulary.

    It is validated so a document cannot carry a value no launch could ever accept (the
    documented default is what an operator copies into a route), but it is never inherited:
    `routes.py` resolves a route's effort from the route alone.
    """

    if "default_effort" not in body:
        return None
    value = _nonempty_str(body["default_effort"], f"{label} key 'default_effort'", path)
    try:
        check_effort(value)
    except ConfigError as error:
        raise ConfigError(f"{path}: {label}: {error}") from None
    return value


def _provider(provider_id: str, body: Any, path: Path) -> Provider:
    """One `[provider.<id>]` table, validated field by field."""

    label = f'[provider."{provider_id}"]'
    if not isinstance(body, dict):
        raise ConfigError(f"{path}: {label} must be a table, found {type(body).__name__}")
    _check_keys(body, PROVIDER_KEYS | {ACCOUNT_TABLE}, label, path)
    kind = _required_str(body, "kind", label, path)
    dialect = _required_str(body, "api_dialect", label, path)
    if dialect not in DIALECTS:
        raise ConfigError(
            f"{path}: {label} declares api_dialect {dialect!r}, which is not supported; "
            f"the valid dialects are: {', '.join(sorted(DIALECTS))}"
        )
    base_url = _optional_str(body, "base_url", label, path)
    documented_effort = _documented_effort(body, label, path)
    return Provider(
        id=provider_id,
        kind=kind,
        api_dialect=dialect,
        base_url=base_url,
        default_effort=documented_effort,
        accounts=_accounts(body, provider_id, path),
    )


def _nested_id_refusal(path: Path, provider_id: str, body: Mapping[str, Any]) -> str:
    """The refusal message for a provider id TOML read as nested tables.

    A provider id is usually dotted (`openai-codex`), so a bare header has two possible
    readings and the refusal names the one the document produced:

    * a table of only sub-tables (`[provider.openai-codex]` + `[provider.openai-codex.account.
      "volker"]`) is a provider that declares no provider key;
    * a table of scalars and sub-tables (`[provider."openai"...]` split, or a bare header with
      real keys) is a provider whose canonical spelling is quoted. Refusing by the id it
      actually produced means the reader is told to quote, not to add a field they wrote.
    """

    nested = ", ".join(sorted(body)) or "(no keys)"
    scalars = sorted(key for key, value in body.items() if not isinstance(value, dict))
    if scalars:
        return (
            f"{path}: provider id {provider_id!r} was read as nested tables (keys: "
            f"{', '.join([*scalars, nested])}); every dotted id must be quoted, so a provider "
            'table is spelled [provider."<id>"] and its id stays ONE registry key'
        )
    return (
        f"{path}: [provider.{provider_id}] declares no provider key, only nested table(s) "
        f"({nested}); a bare dotted id is read as nested tables, so quote every dotted id "
        f'([provider."{provider_id}"]) and every dotted id below it, and a provider table '
        "needs the scalar keys kind and api_dialect"
    )


def load(path: Path) -> ProviderRegistry:
    """Load one provider registry, or refuse with the file, table and field named."""

    path = Path(path)
    document = _read_document(path)
    _check_schema_version(document, path)
    _check_keys(document, {SCHEMA_KEY, PROVIDER_TABLE}, "top level", path)
    table = document.get(PROVIDER_TABLE, {})
    if not isinstance(table, dict):
        raise ConfigError(
            f"{path}: [{PROVIDER_TABLE}] must be a table, found {type(table).__name__}"
        )
    providers: dict[str, Provider] = {}
    for provider_id, body in table.items():
        if isinstance(body, dict) and all(isinstance(value, dict) for value in body.values()):
            # Only tables, no scalar at all: a real provider carries `kind` and `api_dialect` as
            # strings, so this is either a bare dotted header (`[provider.openai-codex]` is TOML
            # for `provider.openai.codex`) or a provider table that declares nothing usable.
            # Both are refused here rather than reported as a missing `kind` in a table the
            # reader never meant to write.
            raise ConfigError(_nested_id_refusal(path, provider_id, body))
        providers[provider_id] = _provider(provider_id, body, path)
    return ProviderRegistry(path=path, providers=providers)
