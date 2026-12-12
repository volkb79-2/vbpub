"""Exceptions with messages an operator can act on."""

from __future__ import annotations


class SalvageError(Exception):
    """Base class. `hint` is rendered as a separate Hint/Next line."""

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint


class FetchError(SalvageError):
    """A URL could not be retrieved."""

    def __init__(self, url: str, reason: str, status: int | None = None,
                 hint: str | None = None):
        self.url = url
        self.reason = reason
        self.status = status
        super().__init__(f"{reason}  [{url}]", hint)


class RobotsDisallowed(SalvageError):
    """robots.txt forbids fetching this URL."""


class WxrError(SalvageError):
    """The export file could not be parsed or is not WXR."""


class PathEscapeError(SalvageError):
    """A URL or export value would place a file outside the workspace."""

    def __init__(self, candidate: str, detail: str):
        super().__init__(
            f"refusing to write outside the workspace: {candidate!r} ({detail})",
            "the value comes from remote content and is treated as hostile input",
        )


class WorkspaceError(SalvageError):
    """The workspace layout or a destination directory is unusable."""
