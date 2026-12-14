"""Shared text glyphs for the content-free session report renderers.

`extract-report` and the session-family usage report print the same concept --
a count that was never observed -- so they must print it the same way.
"""

from __future__ import annotations

UNKNOWN = "—"


def count(value: int | None) -> str:
    """Render an optional count, using the shared unknown glyph when absent."""
    return UNKNOWN if value is None else str(value)
