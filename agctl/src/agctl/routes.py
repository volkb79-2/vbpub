"""The route registry: every route states its own effort, and its references must exist.

The document is an **array of tables** (`schema_version = 2`): every route is a `[[route]]`
element naming itself with `id = "..."`, so a route id is a *value* and TOML's dotted-key
splitting has nothing to split — no id ever needs quoting. Two `[[route]]` elements carrying
the same `id` are two array elements `tomllib` accepts, so the duplicate check below is this
module's own; a schema 1 document (root tables, or `schema_version = 1`) is refused with the
arrays to write instead, never translated.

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

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from . import capability
from .config import ConfigError
from .providers import (
    ID_KEY,
    SCHEMA_KEY,
    ProviderRegistry,
    _check_keys,
    _check_schema_version,
    _entry_id,
    _read_document,
    schema_1_refusal,
)

ROUTE_TABLE = "route"

# What this module's schema 2 shape is, in the words its refusals use (never a provider's).
ROUTE_SHAPE = 'one [[route]] element per assignment (id = "<id>")'

ROUTE_KEYS = frozenset({ID_KEY, "provider", "account", "model", "effort", "harnesses"})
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


def _route(body: Any, position: int, path: Path, providers: ProviderRegistry) -> Route:
    """One `[[route]]` element: required keys, resolvable references, a legal effort."""

    if not isinstance(body, dict):
        raise ConfigError(
            f"{path}: [[{ROUTE_TABLE}]] entry {position} must be a table, found "
            f"{type(body).__name__}"
        )
    route_id = _entry_id(body, ROUTE_TABLE, path)
    label = f"route {route_id!r}"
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


def _route_entries(table: Any, path: Path) -> list[Any]:
    """The document's `[[route]]` elements, or a refusal naming what was found instead."""

    if isinstance(table, list):
        return list(table)
    if isinstance(table, dict):
        raise ConfigError(
            schema_1_refusal(path, ROUTE_TABLE, ROUTE_SHAPE)
        )
    raise ConfigError(
        f"{path}: [[{ROUTE_TABLE}]] must be an array of tables, found {type(table).__name__}"
    )


def load(path: Path, providers: ProviderRegistry) -> RouteRegistry:
    """Load one route registry, or refuse with the file, table and field named."""

    path = Path(path)
    document = _read_document(path)
    _check_schema_version(document, path, ROUTE_SHAPE)
    _check_keys(document, {SCHEMA_KEY, ROUTE_TABLE}, "top level", path)
    routes: dict[str, Route] = {}
    if ROUTE_TABLE in document:
        for position, entry in enumerate(_route_entries(document[ROUTE_TABLE], path), start=1):
            route = _route(entry, position, path, providers)
            if route.id in routes:
                # Two array elements with one id: `tomllib` accepts both, so this is the only
                # check that can refuse them.
                raise ConfigError(
                    f"{path}: route id {route.id!r} is declared twice; one route may appear only "
                    "once"
                )
            routes[route.id] = route
    return RouteRegistry(path=path, routes=routes)
