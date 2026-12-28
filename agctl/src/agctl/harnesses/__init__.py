"""Harness adapters: the thin, honest boundary between shared lifecycle and a harness.

Each adapter declares a CAPABILITY table (what its transport really offers) and translates
a `LaunchSpec` into native argv, environment DATA and readiness observations. Placement
refuses an unsupported harness or a missing capability, naming the ask and the obstacle.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import ConfigError

CAPABILITY_NAMES = ("launch", "steer", "state", "abort", "resume", "readiness", "compact")


@dataclass(frozen=True)
class Adapter:
    """One harness's declared capabilities and the operations it can perform."""

    name: str
    capabilities: dict[str, bool]
    supported: bool
    reason: str | None = None

    def require(self, capability: str) -> None:
        if not self.supported:
            raise ConfigError(
                f"harness {self.name!r} cannot serve {capability!r}: "
                f"{self.reason or 'not qualified'}"
            )
        if capability not in self.capabilities:
            raise ConfigError(
                f"capability {capability!r} is not declared; declared: "
                f"{', '.join(sorted(self.capabilities))}"
            )
        if not self.capabilities[capability]:
            raise ConfigError(
                f"harness {self.name!r} does not offer {capability!r}: "
                f"{self.reason or 'not implemented'}"
            )


_OPENCODE = Adapter(
    "opencode",
    {name: False for name in CAPABILITY_NAMES},
    supported=False,
    reason="opencode has no qualified controller transport",
)


def get(harness: str) -> Adapter:
    """The adapter for `harness`; an unknown harness refuses naming the declared ones."""

    from . import claude, codex, pi

    table = {
        "pi": pi.ADAPTER,
        "claude": claude.ADAPTER,
        "codex": codex.ADAPTER,
        "opencode": _OPENCODE,
    }
    adapter = table.get(harness)
    if adapter is None:
        raise ConfigError(
            f"harness {harness!r} is not declared; the declared harnesses are: "
            f"{', '.join(sorted(table))}"
        )
    return adapter
