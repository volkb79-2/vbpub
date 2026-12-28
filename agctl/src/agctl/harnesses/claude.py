"""Claude Code adapter declaration (capability-only in this change).

Honest capability: the shared lifecycle has no Claude placement launcher yet; the shell
`claude-window.sh` owner remains the launcher during migration (review row 2). No operation
is claimed, so a placement request naming the claude harness refuses with a named obstacle
rather than pretending to launch or steer.
"""

from __future__ import annotations

from . import Adapter

ADAPTER = Adapter(
    "claude",
    {
        name: False
        for name in ("launch", "steer", "state", "abort", "resume", "readiness", "compact")
    },
    supported=False,
    reason="the shared Claude placement adapter is not implemented in this change; "
    "claude-window.sh remains the launch owner",
)
