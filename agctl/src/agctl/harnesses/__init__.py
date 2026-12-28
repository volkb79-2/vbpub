"""Harness adapters: the thin, honest boundary between shared lifecycle and a harness.

Each adapter declares a CAPABILITY table (what its transport really offers) and translates
a `LaunchSpec` into native argv, environment DATA and readiness observations. Placement
refuses an unsupported harness or a missing capability, naming the ask and the obstacle.
"""

from __future__ import annotations

import subprocess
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


def run_helper(argv: list[str], env: dict[str, str], timeout: int) -> tuple[int, str, str]:
    """Run a native compaction helper synchronously; the default injectable runner seam.

    An ``OSError`` (missing helper, unlaunchable binary) is NOT caught here: the caller
    distinguishes a helper that could not be launched from a helper that ran and exited.
    """

    try:
        completed = subprocess.run(
            argv, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return -1, "", f"the helper did not finish within {timeout}s"
    return completed.returncode, completed.stdout, completed.stderr


def spawn_helper(argv: list[str], env: dict[str, str], timeout: int = 0) -> int:
    """Start a native compaction helper DETACHED; the default injectable detached seam.

    `setsid` (`start_new_session=True`) so closing the caller cannot take the helper down, with
    stdio to DEVNULL: the helper writes its own log and returns no exit status to this process.
    Returns the launched pid. An ``OSError`` (missing helper, unlaunchable binary) is NOT caught
    here: the caller tells a helper that could not be launched from one that ran and exited.
    `timeout` is unused (the helper outlives the caller) and keeps the signature symmetric with
    `run_helper`.
    """

    try:
        process = subprocess.Popen(
            argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, check=False,
        )
    except TypeError:  # pragma: no cover - a test shim without `check` (a Popen stub)
        process = subprocess.Popen(
            argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return int(process.pid)


def compact_adapter(harness: str):
    """The adapter module that owns native compaction for `harness`.

    Claude and Pi each declare a compact operation (helper argv, preflight and receipt
    confirmation). Any other declared harness goes through its own capability table and refuses
    with the named obstacle (Codex: no qualified native compaction); an unknown harness refuses
    naming the declared ones.
    """

    from . import claude, pi

    module = {"claude": claude, "pi": pi}.get(harness)
    if module is not None:
        return module
    get(harness).require("compact")
