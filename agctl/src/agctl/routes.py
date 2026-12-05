"""The route registry: every route states its own effort, and its references must exist.

DESIGN §5.1: a **route** is an assignment — which provider, which account, which model, which
effort, and which harnesses may consume it. DESIGN §5.4 is the binding rule this module
implements:

* **`effort` is required on every route**, and the loader refuses a route without it, naming
  the route and the field.
* **A provider's `default_effort` is documentation.** Nothing here reads it: the resolved
  `Route.effort` is the route's own string, and a route whose effort differs from the
  provider's documented default is an ordinary use-case choice — never an error, never
  downgraded toward the documented value.
* **References are resolved inside their own namespace.** An `account` must be a declared
  account OF the named provider. Both seeded providers legitimately declare an account called
  `volker`, so a loader that resolved accounts in one global namespace would accept an
  account that belongs to a different service.
* **Every listed harness is checked against the provider's dialect** through
  `capability.require` (the capability table is the only place a pair can be enabled), over
  the whole list: checking only the first would load a route a launch could never satisfy.
* **Strict and additive.** An unknown key, a missing required key, a bad enum value or a
  duplicate route id refuses the whole document (exit 2), naming the file, the table and the
  field; no partially built registry survives.

A refusal is a `ConfigError` (`.config`), never a second error type.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from . import capability
from .config import ConfigError
from .providers import ProviderRegistry

SCHEMA_KEY = "schema_version"
SCHEMA_VERSION = 1
ROUTE_TABLE = "route"

ROUTE_KEYS = frozenset({"provider", "account", "model", "effort", "harnesses"})
REQUIRED_ROUTE_KEYS = frozenset({"provider", "account", "model", "effort", "harnesses"})
# The order a missing required key is reported in: the order a reader would write them, so
# a document missing several fields always names the first one it would have typed.
REQUIRED_ROUTE_ORDER = ("provider", "account", "model", "effort", "harnesses")


@dataclass(frozen=True)
class Route:
    """One assignment. `effort` is this route's own stated choice, never an inherited value."""

    id: str
    provider: str
    account: str
    model: str
    effort: str
    harnesses: tuple[str, ...]


@dataclass(frozen=True)
class RouteRegistry:
    """The loaded document, bound to the file it came from."""

    path: Path
    routes: Mapping[str, Route]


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
    # `true == 1` in Python, so a boolean must be refused explicitly: a `schema_version = true`
    # document is a typo, not version one.
    if isinstance(found, bool) or not isinstance(found, int) or found != SCHEMA_VERSION:
        raise ConfigError(f"{path}: {SCHEMA_KEY} must be {SCHEMA_VERSION}, found {found!r}")


def _check_keys(table: Mapping[str, Any], allowed: frozenset[str], where: str, path: Path) -> None:
    """Refuse any key outside `allowed`, naming the table and each offending key."""

    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{path}: {where} names unknown key(s): {', '.join(unknown)}")


def _require_str(table: Mapping[str, Any], key: str, label: str, path: Path) -> str:
    """A mandatory non-empty string field; presence is checked by the caller first."""

    value = table[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{path}: {label} key {key!r} must be a non-empty string, found {value!r}")
    return value


def _harnesses(body: Mapping[str, Any], label: str, path: Path) -> tuple[str, ...]:
    """A non-empty list of harness names; each one is validated by the caller."""

    value = body.get("harnesses")
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item.strip() for item in value)
    ):
        raise ConfigError(
            f"{path}: {label} key 'harnesses' must be a non-empty list of harness names, "
            f"found {value!r}"
        )
    return tuple(value)


def _route(route_id: str, body: Any, path: Path, providers: ProviderRegistry) -> Route:
    """One `[route.<id>]` table: required keys, resolvable references, a legal effort."""

    label = f'[route."{route_id}"]'
    if not isinstance(body, dict):
        raise ConfigError(f"{path}: {label} must be a table, found {type(body).__name__}")
    _check_keys(body, ROUTE_KEYS, label, path)
    for key in REQUIRED_ROUTE_ORDER:
        # Named before any value check, so a route missing several fields still reports the
        # first one the brief's decision table names rather than a type error on a missing key.
        if key not in body:
            raise ConfigError(f"{path}: {label} is missing the required key {key!r}")
    provider_id = _require_str(body, "provider", label, path)
    provider = providers.providers.get(provider_id)
    if provider is None:
        raise ConfigError(
            f"{path}: {label} names provider {provider_id!r}, which is not declared in "
            f"{providers.path}; the declared providers are: "
            f"{', '.join(sorted(providers.providers)) or '(none)'}"
        )
    account_id = _require_str(body, "account", label, path)
    if account_id not in provider.accounts:
        # Resolved within the named provider, never in a global account namespace: the same
        # account id may exist under another service and must not satisfy this reference.
        raise ConfigError(
            f"{path}: {label} names account {account_id!r}, which provider {provider_id!r} "
            f"does not declare; {provider_id!r} declares: "
            f"{', '.join(sorted(provider.accounts)) or '(none)'}"
        )
    model = _require_str(body, "model", label, path)
    effort = _require_str(body, "effort", label, path)
    try:
        capability.check_effort(effort)
    except ConfigError as error:
        raise ConfigError(f"{path}: {label}: {error}") from None
    harnesses = _harnesses(body, label, path)
    for harness in harnesses:
        try:
            capability.require(harness, provider.api_dialect)
        except ConfigError as error:
            raise ConfigError(f"{path}: {label}: {error}") from None
    return Route(
        id=route_id,
        provider=provider_id,
        account=account_id,
        model=model,
        effort=effort,
        harnesses=harnesses,
    )


def load(path: Path, providers: ProviderRegistry) -> RouteRegistry:
    """Load one route registry, or refuse with the file, table and field named."""

    path = Path(path)
    document = _read_document(path)
    _check_schema_version(document, path)
    _check_keys(document, {SCHEMA_KEY, ROUTE_TABLE}, "top level", path)
    table = document.get(ROUTE_TABLE, {})
    if not isinstance(table, dict):
        raise ConfigError(
            f"{path}: [{ROUTE_TABLE}] must be a table, found {type(table).__name__}"
        )
    return RouteRegistry(
        path=path,
        routes={
            route_id: _route(route_id, body, path, providers)
            for route_id, body in table.items()
        },
    )
