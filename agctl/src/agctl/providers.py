"""The provider registry: services and their accounts, loaded strictly from `providers.toml`.

DESIGN §5.1 splits the launch identity three ways. A **provider** is a service and its
protocol (`openai-codex`, `opendesign`); an **account** is a subscription or credential within
that service (`volker`, `github2`). Two OpenDesign accounts are two accounts of one provider,
never two providers, because the service, its base URL and its protocol are identical.

The document is an **array of tables** (`schema_version = 2`): every provider is a
`[[provider]]` element naming itself with `id = "..."`, and every account is a
`[[provider.account]]` element with its own `id`. An id is therefore a *value*, and TOML's
dotted-key splitting — the reason an id containing a dot once had to be quoted — has nothing
left to split. No id of any shape ever needs quoting.

Rules this module keeps:

* **Strict and additive.** An unknown key, a malformed table, an invalid enum value, a
  duplicate identity or a bad `schema_version` refuses the whole document (exit 2), naming the
  file, the table and the field. A registry is either loaded as declared or not built at all —
  there is no partially built registry.
* **The duplicate identity check is this module's own.** `tomllib` refuses a repeated *key*
  (`[provider."a"]` written twice), but two `[[provider]]` elements carrying `id = "a"` are two
  distinct array elements and both parse, so a provider id, an account id within one provider
  and a route id would each pass unnoticed without the explicit checks below.
* **Schema 1 is refused, never translated.** A document in the old root-table shape or with
  `schema_version = 1` is refused with the file, the version found and the arrays to write
  instead. Auto-migrating would turn a deliberate operator decision into an invisible rewrite.
* **Absence is a refusal, never "no providers".** A named but missing registry file is a
  configuration error naming the path; a file that cannot be parsed is that error with the
  parser's own reason.
* **Paths are translated once, here.** `~` expands and a relative `env_file`/`auth_home`
  resolves against the registry file's own directory, so a consumer never joins a path again.
* **`default_effort` is documentation.** It is loaded for display only (DESIGN §5.4: every
  route states its effort explicitly). No route and no launch reads it; `routes.py` never
  consults a provider for an effort.
* **`providers.defaults.toml` beside this module IS the shipped default**, not a sample to
  copy: `config.resolve` reads it as the LAST layer with a WARNING naming it, and the operator
  overrides it at `~/.config/agctl/providers.toml`, which wins. A path this loader is GIVEN is
  loaded as declared — the choice of layer belongs to the resolver, never to this module.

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
SCHEMA_VERSION = 2
PROVIDER_TABLE = "provider"
ACCOUNT_TABLE = "account"
ID_KEY = "id"

# The dialects a provider may declare in this milestone (DESIGN §5.2's two Pi rows). The
# capability table owns the same two names as PAIRS; this set is the dialect half.
DIALECTS = frozenset({"openai-codex", "openai-compatible"})
PROVIDER_KEYS = frozenset(
    {ID_KEY, "kind", "base_url", "api_dialect", "default_effort", ACCOUNT_TABLE}
)
ACCOUNT_KEYS = frozenset({ID_KEY, "auth_home", "key_var", "env_file"})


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


def schema_1_refusal(path: Path, name: str, shape: str) -> str:
    """The refusal for a document still written in the retired root-table grammar.

    Shared with `routes.py` so the two registries refuse the same migration with the same
    instruction: what the old shape was, what to write instead, and that nothing is translated.
    """

    return (
        f"{path}: [{name}] is a table of tables, which is the schema 1 shape; schema 2 writes "
        f"each entry as an array of tables ({shape}). Rewrite the file in the schema 2 shape: "
        "schema 1 is refused, never translated or upgraded."
    )


def schema_1_version_refusal(path: Path, shape: str) -> str:
    """The refusal for `schema_version = 1`, naming the version found and the arrays to write."""

    return (
        f"{path}: {SCHEMA_KEY} must be {SCHEMA_VERSION}, found 1; schema 1 spelled every entry "
        f"as a root table, while schema 2 writes each one as an array of tables ({shape}). "
        "Rewrite the file in the schema 2 shape: a schema 1 document is refused, never "
        "translated or upgraded."
    )


# What this module's schema 2 shape is, in the words its refusals use. Each loader states its
# own, so a routes file is never told to write a `[[provider]]` element.
PROVIDER_SHAPE = (
    'one [[provider]] element per service (id = "<id>"), then its [[provider.account]] '
    'elements (id = "<account>")'
)


def _check_schema_version(document: Mapping[str, Any], path: Path, shape: str) -> None:
    """`schema_version` is mandatory, an integer (never the boolean `true`), and exactly 2."""

    if SCHEMA_KEY not in document:
        raise ConfigError(
            f"{path}: {SCHEMA_KEY} is required and must be {SCHEMA_VERSION} (it is absent)"
        )
    found = document[SCHEMA_KEY]
    if isinstance(found, int) and not isinstance(found, bool) and found == 1:
        # Version 1 is a document an operator really has on disk, so the refusal says what to
        # write rather than only that the number is wrong. It is never translated for them.
        raise ConfigError(schema_1_version_refusal(path, shape))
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


def _entry_id(body: Mapping[str, Any], kind: str, path: Path) -> str:
    """The `id` an array element names itself with; a value, so any id is legal unquoted."""

    if ID_KEY not in body:
        raise ConfigError(
            f"{path}: one [[{kind}]] entry is missing the key {ID_KEY!r}; schema 2 names every "
            f"entry with {ID_KEY} = \"<id>\" (an id is a value, so no id ever needs quoting)"
        )
    return _nonempty_str(body[ID_KEY], f"one [[{kind}]] entry key {ID_KEY!r}", path)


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


def _account(body: Any, position: int, provider_id: str, path: Path) -> Account:
    """One `[[provider.account]]` element, its paths resolved against the registry."""

    if not isinstance(body, dict):
        raise ConfigError(
            f"{path}: [[provider.account]] entry {position} of provider {provider_id!r} must be "
            f"a table, found {type(body).__name__}"
        )
    account_id = _entry_id(body, ACCOUNT_TABLE, path)
    label = f"provider {provider_id!r} account {account_id!r}"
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
    """The provider's `[[provider.account]]` array; absent means no declared accounts."""

    if ACCOUNT_TABLE not in body:
        return {}
    entries = body[ACCOUNT_TABLE]
    if isinstance(entries, dict):
        raise ConfigError(
            f"{path}: provider {provider_id!r} declares its accounts as a table, which is the "
            "schema 1 shape; schema 2 writes each account as an array of tables "
            '([[provider.account]] with id = "<account>"). Rewrite the file in the schema 2 '
            "shape: schema 1 is refused, never translated."
        )
    if not isinstance(entries, list):
        raise ConfigError(
            f"{path}: provider {provider_id!r} key {ACCOUNT_TABLE!r} must be an array of tables "
            f'([[provider.account]] with id = "<account>"), found {type(entries).__name__}'
        )
    accounts: dict[str, Account] = {}
    for position, entry in enumerate(entries, start=1):
        account = _account(entry, position, provider_id, path)
        if account.id in accounts:
            # `tomllib` accepts both elements, so only this check refuses the pair.
            raise ConfigError(
                f"{path}: provider {provider_id!r} declares account id {account.id!r} twice; an "
                "account id is unique within its provider (the same id under a different "
                "provider is allowed)"
            )
        accounts[account.id] = account
    return accounts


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


def _provider(body: Any, position: int, path: Path) -> Provider:
    """One `[[provider]]` element, validated field by field."""

    if not isinstance(body, dict):
        raise ConfigError(
            f"{path}: [[{PROVIDER_TABLE}]] entry {position} must be a table, found "
            f"{type(body).__name__}"
        )
    provider_id = _entry_id(body, PROVIDER_TABLE, path)
    label = f"provider {provider_id!r}"
    _check_keys(body, PROVIDER_KEYS, label, path)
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


def _orphan_account_refusal(path: Path, accounts: Any) -> str:
    """The refusal for `[[provider.account]]` elements that precede any `[[provider]]`.

    TOML gives an account array to the most recently declared provider, so a document that
    opens with an account leaves it on no provider at all — and, worse, an account written
    between two providers would silently join the *previous* one. The refusal names the account
    ids it can read, because an array position tells a reader nothing to fix.
    """

    if not isinstance(accounts, list):
        raise ConfigError(
            f"{path}: [[{PROVIDER_TABLE}.{ACCOUNT_TABLE}]] before any [[{PROVIDER_TABLE}]] must "
            f"be an array of tables, found {type(accounts).__name__}"
        )
    names = [
        repr(entry[ID_KEY])
        for entry in accounts
        if isinstance(entry, dict) and ID_KEY in entry
    ]
    named = ", ".join(names) or "an unnamed account"
    return (
        f"{path}: [[{PROVIDER_TABLE}.{ACCOUNT_TABLE}]] {named} declares an account before any "
        f"[[{PROVIDER_TABLE}]], so it belongs to no provider; an account array attaches to the "
        'most recently declared [[provider]], so write the [[provider]] element (with id = '
        '"<provider id>") first'
    )


def _provider_entries(table: Any, path: Path) -> list[Any]:
    """The document's `[[provider]]` elements, or a refusal naming what was found instead."""

    if isinstance(table, list):
        return list(table)
    if isinstance(table, dict):
        if set(table) == {ACCOUNT_TABLE}:
            raise ConfigError(_orphan_account_refusal(path, table[ACCOUNT_TABLE]))
        raise ConfigError(
            schema_1_refusal(path, PROVIDER_TABLE, PROVIDER_SHAPE)
        )
    raise ConfigError(
        f"{path}: [[{PROVIDER_TABLE}]] must be an array of tables, found "
        f"{type(table).__name__}"
    )


def load(path: Path) -> ProviderRegistry:
    """Load one provider registry, or refuse with the file, table and field named."""

    path = Path(path)
    document = _read_document(path)
    _check_schema_version(document, path, PROVIDER_SHAPE)
    _check_keys(document, {SCHEMA_KEY, PROVIDER_TABLE}, "top level", path)
    providers: dict[str, Provider] = {}
    if PROVIDER_TABLE in document:
        entries = _provider_entries(document[PROVIDER_TABLE], path)
        for position, entry in enumerate(entries, start=1):
            provider = _provider(entry, position, path)
            if provider.id in providers:
                # Two array elements with one id: `tomllib` accepts both, so this is the only
                # check that can refuse them.
                raise ConfigError(
                    f"{path}: provider id {provider.id!r} is declared twice; one provider may "
                    "appear only once"
                )
            providers[provider.id] = provider
    return ProviderRegistry(path=path, providers=providers)
