"""The account registry: ONE list of launch identities, loaded from `accounts.toml`.

AGC-11's problem was that account identity lived in three places at once —
`model-defaults.json`'s seven labels, `account-home.py`'s home resolution, and the
wrappers' own route `case` statements — so a reader that wanted "which accounts exist"
had to pick one and silently inherit the others' staleness. This module is the one
registry; `limits.py` reads its accounts and never invents an eleventh.

Design references: AGC-11, records §12.2/§13.1/§13.2, and
`scripts/controller/docs/ROUTE-SELECTION-FINDINGS-AND-PLAN-2026-12-13.md` P1.

Rules this module keeps, each a measured consequence rather than a preference:

* **A label is `prefix:account` and is never rewritten.** `codex:github2` is the spelling
  a launcher passes to `account-home.py`; normalising it here would give one account two
  names and bring back the split registry this module exists to remove. The prefix is the
  PROVIDER family, not necessarily the harness (`opendesign:github2` is a pi account), so
  `harness` is its own field and the prefix is checked only for shape.
* **A home is optional and absolute once loaded.** An account with `auth_home` is a
  subscription whose harness keeps its own `auth.json` there (pi's rule). An account
  without one is a key account reaching a compatible API; the key is resolved by
  `creds.resolve`, so `key_var` is required exactly when `auth_home` is absent-and-claimed.
* **Readiness is not allowance, and neither is availability.** This module says only
  WHERE an account's credential lives and WHETHER it resolves. A live allowance figure
  belongs to `limits.py` with its own observation time (records §12.2); inferring it from
  a credential would be the "number that looks like an allowance and is not one" the
  operator removed (§13.1).
* **`harness` is a closed set** (`pi`, `claude`, `codex`). A harness is the program that
  consumes the account, and a typo there must refuse rather than produce an account no
  launcher can ever select.
* **Strict and additive, refuse rather than repair.** An unknown key, a non-string id, a
  duplicate label, a missing `schema_version`, or a bad schema version refuses the whole
  document (exit 2), naming the file and the field. A registry is loaded as declared or
  not at all — there is no partially built registry, because a half-loaded one would let
  a caller iterate identities it never declared.
* **Absence is a refusal, never "no accounts".** A named-but-missing file, or an unreadable
  one, is a configuration error naming the path. "Empty" would render identically to a
  correct empty registry, which is the masked-default hazard AGENTS.md names.
* **`accounts.defaults.toml` beside this module IS the shipped default**, not a sample to
  copy: `config.resolve` reads it as the LAST layer with a WARNING naming it, and the operator
  overrides it at `~/.config/agctl/accounts.toml`, which wins. A path this loader is GIVEN is
  loaded as declared — the choice of layer belongs to the resolver, never to this module.

A refusal is a `ConfigError` (`.config`), never a second error type.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .config import ConfigError, expand

SCHEMA_KEY = "schema_version"
SCHEMA_VERSION = 1
ACCOUNT_TABLE = "account"
ID_KEY = "id"
LABEL_KEY = "label"
HARNESS_KEY = "harness"
PROVIDER_KEY = "provider"
AUTH_HOME_KEY = "auth_home"
KEY_VAR_KEY = "key_var"
ENV_FILE_KEY = "env_file"
CREDENTIAL_FILE_KEY = "credential_file"
# Each harness's own credential file name, measured 2026-12-15: pi keeps `auth.json`
# inside its agent directory, Claude Code keeps `.credentials.json` inside `~/.claude`.
DEFAULT_CREDENTIAL_FILE = {"pi": "auth.json", "claude": ".credentials.json", "codex": "auth.json"}

# The harnesses this milestone can launch or read. A harness outside this set is a typo
# that would otherwise produce an account no launcher selects, so it is refused here rather
# than discovered at launch time (AGC-11's "no launch gate" is about allowance, not names).
HARNESSES = frozenset({"pi", "claude", "codex"})
ACCOUNT_KEYS = frozenset(
    {ID_KEY, LABEL_KEY, HARNESS_KEY, PROVIDER_KEY, AUTH_HOME_KEY, KEY_VAR_KEY, ENV_FILE_KEY,
    CREDENTIAL_FILE_KEY}
)


@dataclass(frozen=True)
class Account:
    """One launch identity: which harness reads it, where its credential lives, what it is.

    `label` keeps the `harness:account` spelling the controller already uses. `id` is the
    bare account name inside its provider (`github2`); `provider` names the service
    (`openai-codex`, `opendesign`, `anthropic`). `auth_home` and `env_file` are absolute
    after load: `~` is expanded and a relative value resolves against the registry's own
    directory, so no consumer joins a path a second time.
    """

    id: str
    label: str
    harness: str
    provider: str
    auth_home: str | None
    key_var: str | None
    env_file: Path | None
    # The name of the file, inside `auth_home`, that holds the credential. It is DECLARED
    # because the harnesses disagree: pi writes `auth.json` and Claude Code writes
    # `.credentials.json` (both measured 2026-12-15), so a reader that assumed one name
    # reported a working Anthropic subscription as not-ready.
    credential_file: str


@dataclass(frozen=True)
class AccountRegistry:
    """The loaded document, bound to the file it came from."""

    path: Path
    accounts: Mapping[str, Account]

    def by_label(self, label: str) -> Account:
        """The account a launcher names, or a refusal listing the declared labels.

        A refusal here is the same class as an undeclared route: the caller asked for
        something that does not exist, and the answer says what does.
        """

        account = self.accounts.get(label)
        if account is None:
            declared = ", ".join(sorted(self.accounts)) or "(none)"
            raise ConfigError(
                f"{self.path}: account {label!r} is not declared; the declared labels are: "
                f"{declared}"
            )
        return account


def credential_state(account: "Account | object", environment: Mapping[str, str]) -> dict[str, Any]:
    """One account's credential readiness, labelled as such and never as availability.

    This lives here, beside the registry that owns "where a credential lives", because two
    consumers need the SAME answer: `agctl providers` reports it and the AGC-12 selector
    refuses an account it reports not-ready. Two copies would eventually disagree, and the
    disagreement would read as one verb saying ready while another excludes the same account.

    A key account is judged on its KEY even when it also names an `auth_home`: the home is
    provider configuration, and checking it instead would report a credential the account
    cannot actually use (measured on `codex:opendesign-*`, which carry both). A subscription
    account is ready when its own `credential_file` is present in its agent directory — the
    declared name, because pi writes `auth.json` and Claude Code writes `.credentials.json`.

    The account is typed loosely because `providers.py` has its own older `Account` without a
    `credential_file`; for that one the pi name is the correct default.
    """

    from . import creds as credentials

    if account.key_var is not None:
        try:
            credentials.resolve(account.key_var, account.env_file, env=environment)
        except ConfigError as error:
            return {"state": "not_ready", "reason": str(error)}
        return {"state": "ready", "reason": None}
    auth_home = account.auth_home
    if auth_home is not None:
        name = getattr(account, "credential_file", "auth.json")
        auth_file = Path(auth_home) / name
        if auth_file.is_file():
            return {"state": "ready", "reason": None}
        return {
            "state": "not_ready",
            "reason": f"{name} is absent from the agent directory {auth_file}",
        }
    return {  # pragma: no cover - both loaders refuse an account with no credential source
        "state": "not_ready",
        "reason": "the account declares no credential source",
    }


def _refuse(path: Path, message: str) -> "ConfigError":
    return ConfigError(f"{path}: {message}")


def _nonempty_str(body: Mapping[str, Any], key: str, label: str, path: Path) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _refuse(path, f"account {label!r} key {key!r} must be a non-empty string")
    return value.strip()


def _optional_str(body: Mapping[str, Any], key: str, label: str, path: Path) -> str | None:
    if key not in body:
        return None
    value = body[key]
    if not isinstance(value, str) or not value.strip():
        raise _refuse(path, f"account {label!r} key {key!r} must be a non-empty string when present")
    return value.strip()


def _check_keys(body: Mapping[str, Any], label: str, path: Path) -> None:
    unknown = sorted(set(body) - ACCOUNT_KEYS)
    if unknown:
        raise _refuse(
            path,
            f"account {label!r} declares unknown key(s) {', '.join(unknown)}; the declared keys "
            f"are: {', '.join(sorted(ACCOUNT_KEYS))}",
        )


def _account(body: Any, position: int, path: Path) -> Account:
    """One `[[account]]` element, its paths resolved against the registry."""

    if not isinstance(body, dict):
        raise _refuse(
            path, f"[[account]] entry {position} must be a table, found {type(body).__name__}"
        )
    label = _nonempty_str(body, LABEL_KEY, f"[[account]] entry {position}", path)
    _check_keys(body, label, path)
    harness = _nonempty_str(body, HARNESS_KEY, label, path)
    if harness not in HARNESSES:
        raise _refuse(
            path,
            f"account {label!r} declares harness {harness!r}; the allowed harnesses are: "
            f"{', '.join(sorted(HARNESSES))}",
        )
    # A label's PREFIX is not always its harness: the controller's own registry spells
    # `opendesign:github2` for a PI account (the prefix is the provider family, the harness
    # is `pi`). So the prefix is kept verbatim and only its shape is checked; the one
    # canonical fact enforced is that `id` is the label's own account name, so the two
    # spellings of one account cannot drift apart.
    prefix, separator, suffix = label.partition(":")
    if not prefix or not separator or not suffix:
        raise _refuse(path, f"account {label!r} is not a `prefix:account` label")
    provider = _nonempty_str(body, PROVIDER_KEY, label, path)
    account_id = _nonempty_str(body, ID_KEY, label, path)
    if account_id != suffix:
        raise _refuse(
            path,
            f"account {label!r} declares id {account_id!r}, which is not the label's own account "
            f"name {suffix!r}; write the label once and both fields follow it",
        )
    auth_home = _optional_str(body, AUTH_HOME_KEY, label, path)
    key_var = _optional_str(body, KEY_VAR_KEY, label, path)
    declared_file = _optional_str(body, ENV_FILE_KEY, label, path)
    # Defaulted per HARNESS, never to one name for every account: each harness's own
    # measured credential file is the only defensible default, and a wrong name reports
    # readiness backwards (the failure was measured, not anticipated).
    credential_file = _optional_str(body, CREDENTIAL_FILE_KEY, label, path) or (
        DEFAULT_CREDENTIAL_FILE.get(harness, "auth.json")
    )
    if auth_home is not None and "/" in credential_file:
        raise _refuse(
            path,
            f"account {label!r} names credential_file {credential_file!r}; it is a FILE NAME "
            "inside auth_home, so a path here would silently join two directories",
        )
    if key_var is None and declared_file is not None:
        raise _refuse(
            path, f"account {label!r} declares an env_file without key_var, so no variable names "
            "the value to read",
        )
    if auth_home is None and key_var is None:
        raise _refuse(
            path,
            f"account {label!r} declares no credential source (neither auth_home nor key_var), "
            "so a launcher would have nothing to check before it starts",
        )
    resolved_home = None if auth_home is None else str(expand(auth_home, path.parent))
    resolved_file = None if declared_file is None else expand(declared_file, path.parent)
    return Account(
        id=account_id,
        label=label,
        harness=harness,
        provider=provider,
        auth_home=resolved_home,
        key_var=key_var,
        env_file=resolved_file,
        credential_file=credential_file,
    )


def load(path: Path) -> AccountRegistry:
    """Load the registry strictly, or refuse naming the file and the field."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError(f"{path}: cannot be read ({error})") from None
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: cannot be parsed as TOML ({error})") from None
    if not isinstance(document, dict):  # pragma: no cover - tomllib always returns a dict
        raise ConfigError(f"{path}: the document is not a TOML table")
    version = document.get(SCHEMA_KEY)
    if version is None:
        raise _refuse(path, f"has no {SCHEMA_KEY}; this registry is schema {SCHEMA_VERSION}")
    if version != SCHEMA_VERSION:
        raise _refuse(
            path,
            f"declares {SCHEMA_KEY} = {version!r}; this loader reads schema {SCHEMA_VERSION} "
            "only and refuses rather than translating",
        )
    entries = document.get(ACCOUNT_TABLE)
    if entries is None:
        raise _refuse(
            path,
            f"declares no [[{ACCOUNT_TABLE}]] table; an account registry with no accounts is "
            "almost certainly an unedited template, so it is refused rather than reported empty",
        )
    if not isinstance(entries, list):
        raise _refuse(
            path,
            f"key {ACCOUNT_TABLE!r} must be an array of tables "
            f'([[{ACCOUNT_TABLE}]] with label = "<harness:account>"), found '
            f"{type(entries).__name__}",
        )
    unknown_root = sorted(
        key for key in document if key not in {SCHEMA_KEY, ACCOUNT_TABLE}
    )
    if unknown_root:
        raise _refuse(
            path,
            f"declares unknown root key(s) {', '.join(unknown_root)}; the declared keys are: "
            f"{SCHEMA_KEY}, {ACCOUNT_TABLE}",
        )
    accounts: dict[str, Account] = {}
    for position, entry in enumerate(entries, start=1):
        account = _account(entry, position, path)
        if account.label in accounts:
            # `tomllib` accepts both elements: only this check refuses the duplicate.
            raise _refuse(
                path, f"declares account label {account.label!r} twice; a label is unique"
            )
        accounts[account.label] = account
    return AccountRegistry(path=path, accounts=accounts)
