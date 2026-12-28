"""Codex adapter declaration (capability-only in this change).

Honest capability: Codex offers the least functionality (DECISION-2026-12-22) and has no
enabled provider dialect in `capability.HARNESS_DIALECTS`; no placement operation is
claimed here, and a request naming the codex harness refuses with a named obstacle.
"""

from __future__ import annotations

from . import Adapter

ADAPTER = Adapter(
    "codex",
    {
        name: False
        for name in ("launch", "steer", "state", "abort", "resume", "readiness", "compact")
    },
    supported=False,
    reason="codex offers the least functionality and no qualified placement transport yet",
)
