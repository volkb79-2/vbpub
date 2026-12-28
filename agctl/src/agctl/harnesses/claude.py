"""Claude Code adapter declaration (capability-only in this change).

Honest capability: the shared lifecycle has no Claude placement launcher yet; the shell
`claude-window.sh` owner remains the launcher during migration (review row 2). No operation
is claimed, so a placement request naming the claude harness refuses with a named obstacle
rather than pretending to launch or steer.
"""

from __future__ import annotations

import json
from typing import Mapping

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

# The native compaction operation this adapter owns (review step 5): the shell helper contract
# `compact-resume.sh <pane> <guidance-file|''> <resume-prompt-file> <log>`, the idle-pane
# preflight and the session-bound SessionStart(compact) hook receipt. Placement is NOT claimed
# above: the capability table stays capability-only while this helper path is the operation.
COMPACT_HELPER = "h-claude-compact.sh"


def compact_argv(helper: str, *, pane: str, guidance: str, prompt: str, log: str) -> list[str]:
    """The Claude helper argv: an empty guidance is the bare compact (AGC-39)."""

    return [helper, pane, guidance, prompt, log]


def compact_preflight(ctl, pane: str):
    """Claude is a tmux pane: reuse ctl compact's idle-pane preflight (exit 3 refuses)."""

    return ctl.preflight(pane)


def compact_confirmed(context: Mapping[str, object]) -> dict[str, object]:
    """The session-bound hook receipt: changed content bound to the expected session id.

    A changed receipt naming ANOTHER session is reported as `wrong_session` so the caller says
    so rather than reading a neighbour's compaction as its own; missing/unparseable content is
    no receipt.
    """

    before = str(context.get("receipt_before") or "")
    after = str(context.get("receipt_after") or "")
    expected = str(context.get("session_id") or "")
    if not after or after == before:
        return {
            "confirmed": False,
            "wrong_session": False,
            "detail": "no changed SessionStart(compact) receipt was observed; the session may "
            "have compacted if its hook is missing",
        }
    try:
        payload = json.loads(after)
    except json.JSONDecodeError:
        payload = None
    if not isinstance(payload, dict):
        return {
            "confirmed": False,
            "wrong_session": False,
            "detail": "the changed compaction receipt is not a JSON object",
        }
    if expected and payload.get("session_id") != expected:
        return {
            "confirmed": False,
            "wrong_session": True,
            "detail": f"the changed compaction receipt names session "
            f"{payload.get('session_id')!r}, not the expected {expected!r}",
        }
    return {
        "confirmed": True,
        "wrong_session": False,
        "detail": "a changed SessionStart(compact) receipt bound to the session was observed",
    }
