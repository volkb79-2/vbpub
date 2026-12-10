"""Lightweight exception types shared by harness command boundaries."""


class SearchError(ValueError):
    """Search could not inspect a declared local session store completely."""


class SearchUsageError(SearchError):
    """Search options are invalid or unsupported by the requested mode."""
