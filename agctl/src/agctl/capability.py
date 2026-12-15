"""The harness capability table and the closed effort vocabulary (DESIGN §5.2, §5.4).

Rules this module keeps:

* **A pair is enabled only when an adapter exercised it.** Protocol compatibility alone proves
  nothing: an `openai-codex`-shaped endpoint that accepts a request is not evidence that a
  harness's stream parser, resume handling and outcome classifier work against that provider.
  In the Pi-only milestone exactly two pairs are enabled, and Claude Code and Codex have none
  until their adapters exist.
* **A refusal always names the way forward.** Every refusal lists the pairs that ARE enabled,
  so a reader is never told "not allowed" and left with nothing to write instead.
* **The effort set is closed and code-owned** (DESIGN §5.4 source 1: `pi --help`, pi 1.8.0).
  An unsupported value is a loud refusal, never ignored and never silently clamped; a provider
  dialect may narrow this set later, it may never widen it.
* **This module owns the vocabulary.** `ALL_EFFORTS` and `check_effort` live here, once, so no
  other module can drift into a second copy of the same seven values.

A refusal is a `ConfigError` (`.config`), never a second error type: it is a configuration
fact, exit 2, and cli-extended reads `exit_code` off the exception it was given.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .config import ConfigError

# The seven values Pi accepts (`pi --help`, pi 1.8.0). A launch takes a fresh per-model
# introspection as well (DESIGN §5.4 source 2); this set is the legality floor, not a claim
# that every model serves all seven.
ALL_EFFORTS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")

# The ONE enabled pair set of the Pi-only milestone (DESIGN §5.2 rows 1 and 2). Claude Code
# and Codex are added only with their own adapters.
HARNESS_DIALECTS: Mapping[str, frozenset[str]] = {
    "pi": frozenset({"openai-codex", "openai-compatible"}),
}


@dataclass(frozen=True)
class Refusal:
    """One refused `(harness, api_dialect)` pair, with the pairs that would be accepted."""

    harness: str
    dialect: str
    valid: tuple[str, ...]


def _enabled_pairs() -> tuple[str, ...]:
    """Every enabled pair as `harness/dialect`, sorted so the list is stable text."""

    return tuple(
        sorted(
            f"{harness}/{dialect}"
            for harness, dialects in HARNESS_DIALECTS.items()
            for dialect in dialects
        )
    )


def check(harness: str, dialect: str) -> Refusal | None:
    """`None` when the pair is enabled, otherwise the refusal describing it."""

    if dialect in HARNESS_DIALECTS.get(harness, frozenset()):
        return None
    return Refusal(harness=harness, dialect=dialect, valid=_enabled_pairs())


def require(harness: str, dialect: str) -> None:
    """Refuse an impossible pair, naming the pair verbatim and the enabled pairs."""

    refusal = check(harness, dialect)
    if refusal is None:
        return
    raise ConfigError(
        f"harness/dialect pair '{harness}/{dialect}' is not enabled in this milestone; "
        f"the enabled pairs are: {', '.join(refusal.valid)}"
    )


def check_effort(value: str) -> None:
    """Refuse an effort outside the closed seven-value vocabulary, naming the valid set."""

    if value in ALL_EFFORTS:
        return
    raise ConfigError(
        f"effort {value!r} is not supported; the valid values are: "
        f"{', '.join(ALL_EFFORTS)}"
    )


def effort_rank(value: str) -> int:
    """The position of an effort in `ALL_EFFORTS`, low to high; refuse an unknown one.

    A selector compares a policy's quality floor against a route's stated effort, and that
    comparison is only meaningful as an ORDER. The order is this module's to own: a second
    list of seven names elsewhere is the drift `check_effort` already prevents.
    """

    check_effort(value)
    return ALL_EFFORTS.index(value)
