"""Credential resolution: the inherited environment first, the configured file second.

DESIGN §5.1 fixes the order, and it is the whole point of this module:

* **An inherited value wins.** If `key_var` is present in the inherited mapping, that value is
  used and the configured file is NOT consulted. The file is a fallback for a context that
  does not export the variable (a fresh shell, a cron-like launcher), never an override of a
  deliberately set value.
* **A present-but-empty value counts as absent.** An exported-but-empty variable is not a
  credential; it is the ordinary state after `export KEY=` and it falls through to the file.
* **Absence is a refusal, never an empty string.** Resolving a missing credential to `""` fails
  later at the provider, with a message that does not name the variable that was missing.
* **One value comes out, and no value is ever printed.** `resolve` returns a single `str`; the
  environment mapping is never returned, mutated or widened, and a refusal names the variable
  and the file but never the value.
* **The file is read as data, not sourced.** `KEY=VALUE` lines with an optional leading
  `export`, `#` comments and blank lines. No shell expansion, no subprocess, and a line that is
  neither is refused by its LINE NUMBER, never by its content (the content may be part of a
  secret).

A refusal is a `ConfigError` (`.config`), never a second error type.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping

from .config import ConfigError

# `KEY = VALUE` with an optional leading `export`. The value is everything after the FIRST
# `=`, so a base64 or URL-shaped credential keeps its own `=` characters.
_ENV_LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def read_env_file(path: Path) -> Mapping[str, str]:
    """Parse a sourceable `KEY=VALUE` file; refuse a malformed line by its number."""

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: cannot be read ({error})") from None
    values: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_LINE.match(stripped)
        if match is None:
            # Name the position, never the line: a malformed line may hold part of a secret.
            raise ConfigError(
                f"{path}: line {number} is neither a KEY=VALUE assignment nor a comment"
            )
        values[match.group(1)] = stripped[match.end() :].strip()
    return values


def resolve(key_var: str, env_file: Path | None, *, env: Mapping[str, str]) -> str:
    """Resolve one credential: `env` first, then `env_file` when the name is absent there."""

    inherited = env.get(key_var)
    if inherited is not None and inherited.strip():
        return inherited
    if env_file is None:
        raise ConfigError(
            f"{key_var}: is absent from the inherited environment and no env_file is "
            "configured for it"
        )
    if not env_file.exists():
        raise ConfigError(
            f"{key_var}: {env_file}: file does not exist, so the variable cannot be resolved "
            "from it"
        )
    values = read_env_file(env_file)
    value = values.get(key_var)
    if value is None:
        raise ConfigError(f"{key_var}: is absent from the inherited environment and {env_file}")
    if not value.strip():
        raise ConfigError(
            f"{key_var}: {env_file}: the declared value is empty, which is not a credential"
        )
    return value
