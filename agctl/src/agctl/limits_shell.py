"""The document join: `ctl-limits.sh --json` (a shell document) -> `agctl-limits/1` (CTL-238).

The shell reader `scripts/controller/ctl-limits.sh --json` and `agctl limits --json` answer the
SAME question in two shapes (CTL-238 measured gap 2): the shell reader reports four Codex
routes keyed by `codex_home` with `five_hour`/`weekly` windows, while the selector consumes
`Observation`/`Hint` records keyed by the account registry's `prefix:account` label. This
module is the ONE join between them and it is PURE: it starts no process (never `--probe`,
which spends a real generation), it takes the shell's JSON object as an argument, and every
rule in it is exercised by the suite.

Rules the join keeps, each a trap measured while building it:

* **Attribution is by HOME, not by route name.** A shell row names a `codex_home`; the
  account registry says which account has that `auth_home`. The match is on the expanded
  path (`~/.codex-github2` and `/home/.../.codex-github2` compare equal). A row whose home
  matches no declared account is NOT guessed at and is NOT dropped: it is reported in
  `unmapped`, because a silent drop would make a declared account look unknown.
* **One home, several labels.** The live account registry can hold both `codex:github2` (a
  Codex-home login) and another label sharing that home; when the registry has more than one
  account sharing a home, the observation is emitted under EVERY label that home declares,
  with the same facts. Picking one would leave the other route looking `unknown` — an
  eligible class — and could silently win a ranking.
* **Carry a renewed window honestly.** `resets_at_epoch` is absolute even when the window has
  already renewed; in that case the `used_percent` describes the PREVIOUS window and must NOT
  be carried as the current usage (it would read an exhausted past window as the present
  state). The join emits a `None` used_percent for that window (an `unknown` window), keeping
  the future reset epoch as the window's own fact.
* **The observation time is the document's own `generated_at`**, parsed to an epoch and never
  "now": the age of the evidence belongs in the record, not hidden.
* **Hints stay hints.** `blocked_until_epoch` (Open Design local block) becomes a `Hint` for a
  FUTURE epoch, NEVER a percentage and never a refusal. `window_end_epoch` is absent from the
  shell document and stays `None`.
* **`unknown` carries a reason.** A row that maps but states no window percentage becomes an
  `unknown` observation whose `detail` names the row's own condition (stale evidence, or no
  figure stated) — so an `unknown` is never confused with a measured `0%`.

A malformed document is a `ConfigError` (`.config`), never a partially converted view.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from .accounts import AccountRegistry
from .config import ConfigError
from .limits import Hint, Observation, Window

SCHEMA_OUT = "agctl-limits/1"
# What an observation's `source` names: the shell reader that produced the evidence.
SHELL_SOURCE = "ctl-limits.sh"
FIVE_HOUR_MINUTES = 300.0
WEEKLY_MINUTES = 10080.0


@dataclass(frozen=True)
class Joined:
    """The converter's whole answer: observations, hints, and what could not be mapped."""

    observations: tuple[Observation, ...]
    hints: tuple[Hint, ...]
    unmapped: tuple[str, ...]

    def payload(self, *, registry: Path) -> dict[str, Any]:
        """The `agctl-limits/1` document, so `agctl select --limits-json` reads it directly."""

        return {
            "schema": SCHEMA_OUT,
            "registry": str(registry),
            "observations": [
                {
                    "account": item.account,
                    "class": "unknown" if item.used_percent is None else "live",
                    "source": item.source,
                    "observed_at": item.observed_at,
                    "used_percent": item.used_percent,
                    "primary": None if item.primary is None else _window_payload(item.primary),
                    "secondary": None
                    if item.secondary is None
                    else _window_payload(item.secondary),
                    "detail": item.detail,
                }
                for item in sorted(self.observations, key=lambda entry: entry.account)
            ],
            "hints": [
                {
                    "account": item.account,
                    "blocked_until_epoch": item.blocked_until_epoch,
                    "window_end_epoch": item.window_end_epoch,
                    "observed_at": item.observed_at,
                }
                for item in sorted(self.hints, key=lambda entry: entry.account)
            ],
            "unmapped": list(self.unmapped),
        }


def _window_payload(window: Window) -> dict[str, Any]:
    return {
        "used_percent": window.used_percent,
        "window_minutes": window.window_minutes,
        "resets_at": window.resets_at,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _epoch_text(value: Any) -> float | None:
    """`generated_at` is UTC ISO (`...Z`); an unparseable value is no time, not zero."""

    text = _text(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _home_key(value: str) -> str:
    """The expanded home path, as the ONE spelling two sides compare by."""

    return str(Path(value).expanduser())


def _homes_by_label(registry: AccountRegistry) -> dict[str, list[str]]:
    """home path -> every declared account label carrying that `auth_home`.

    A Codex-home row for an Open Design account (`~/.codex-opendesign-volker`) names a
    `codex:opendesign-volker` login; the policy's `od-eco*` routes resolve to the
    `opendesign:volker` label that shares the SAME `key_var` (one API key, one account,
    two harness spellings). A label sharing the key variable of a home-matching account is
    therefore carried under the same observation — a fact join on the declared credential,
    never a name rewrite — so the route the selector ranks sees the window its account has.
    """

    homes: dict[str, list[str]] = {}
    for label, account in registry.accounts.items():
        if account.auth_home is None:
            continue
        homes.setdefault(_home_key(account.auth_home), []).append(label)
    result: dict[str, list[str]] = {}
    for home, labels in homes.items():
        expanded = list(labels)
        keys = {
            registry.accounts[label].key_var
            for label in labels
            if registry.accounts[label].key_var is not None
        }
        for label, account in registry.accounts.items():
            if label not in expanded and account.key_var in keys:
                expanded.append(label)
        result[home] = sorted(expanded)
    return result


def _window(fact: Any, minutes: float) -> Window | None:
    """One shell window (`five_hour`/`weekly`) -> a `Window`, or None when it states nothing.

    A `renewed` window's `used_percent` describes the PREVIOUS window, so the percentage is
    NOT carried; the future reset epoch still is, because it is a real fact about the window
    that is now in use. A window with neither a usable percentage nor a reset is None.
    """

    if not isinstance(fact, dict):
        return None
    percent = _number(fact.get("used_percent"))
    if fact.get("renewed") is True:
        percent = None
    reset = _number(fact.get("resets_at_epoch"))
    if percent is None and reset is None:
        return None
    return Window(used_percent=percent, window_minutes=minutes, resets_at=reset)


def _detail(row: Mapping[str, Any]) -> str | None:
    """Why a mapped row carries no percentage, from that row's own facts.

    `None` means the row states figures; the reason is only built for a row that states none.
    """

    stale = row.get("stale")
    age = _number(row.get("age_hours"))
    pieces: list[str] = []
    if stale is True and age is not None:
        pieces.append(f"evidence is stale: {age:g}h old at the document's generated_at")
    if not pieces:
        pieces.append("ctl-limits.sh states no window percentage for this route")
    return "; ".join(pieces)


def _unmapped_reason(row: Mapping[str, Any]) -> str:
    route = _text(row.get("route")) or "?"
    home = row.get("codex_home")
    if not isinstance(home, str) or not home.strip():
        return f"route {route}: the row declares no codex_home"
    return f"route {route}: codex_home {home} matches no declared account's auth_home"


def _row_hint(
    row: Mapping[str, Any], labels: list[str], observed_at: float
) -> list[Hint]:
    """The row's local block as HINTS, never as a percentage.

    A block is emitted only for a FUTURE epoch at the document's own time: `blocked` false
    is the shell's way of saying the epoch is past, and carrying a closed block as an open
    hint would order a usable account behind a re-armed one. `window_end_epoch` is not in the
    shell document, so it stays None.
    """

    if row.get("blocked") is not True:
        return []
    epoch = _number(row.get("blocked_until_epoch"))
    if epoch is None or epoch <= observed_at:
        return []
    return [Hint(label, epoch, None, observed_at) for label in labels]


def from_shell(
    document: Mapping[str, Any], registry: AccountRegistry, *, path: Path | None = None
) -> Joined:
    """Convert one `ctl-limits.sh --json` document; refuse a malformed one naming the file."""

    where = "" if path is None else f"{path}: "
    if not isinstance(document, dict):
        raise ConfigError(f"{where}the shell document must be a JSON object")
    routes = document.get("routes")
    if not isinstance(routes, list):
        raise ConfigError(f"{where}the shell document has no 'routes' list")
    generated = _epoch_text(document.get("generated_at"))
    observed_at = 0.0 if generated is None else generated
    homes = _homes_by_label(registry)
    observations: list[Observation] = []
    hints: list[Hint] = []
    unmapped: list[str] = []
    for index, row in enumerate(routes):
        if not isinstance(row, dict):
            raise ConfigError(f"{where}routes[{index}] must be an object")
        home = row.get("codex_home")
        labels = (
            sorted(homes.get(_home_key(home), ())) if isinstance(home, str) and home.strip() else []
        )
        if not labels:
            unmapped.append(_unmapped_reason(row))
            continue
        primary = _window(row.get("five_hour"), FIVE_HOUR_MINUTES)
        secondary = _window(row.get("weekly"), WEEKLY_MINUTES)
        stated = primary is not None or secondary is not None
        detail = None if stated else _detail(row)
        for label in labels:
            observations.append(
                Observation(
                    account=label,
                    source=SHELL_SOURCE,
                    observed_at=observed_at,
                    primary=primary,
                    secondary=secondary,
                    detail=detail,
                )
            )
        hints.extend(_row_hint(row, labels, observed_at))
    return Joined(tuple(observations), tuple(hints), tuple(unmapped))


def load_shell_json(path: Path) -> Mapping[str, Any]:
    """Read a shell document from disk; an unreadable or non-object file is a refusal."""

    try:
        document = json.loads(Path(str(path)).expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ConfigError(f"limits shell document {path}: cannot be read ({error})") from None
    if not isinstance(document, dict):
        raise ConfigError(f"limits shell document {path}: the top level must be a JSON object")
    return document


def join_file(path: Path, registry: AccountRegistry) -> Joined:
    """The CLI seam: `--from-shell <file>` reads and converts in one call (never probes)."""

    return from_shell(load_shell_json(path), registry, path=path)
