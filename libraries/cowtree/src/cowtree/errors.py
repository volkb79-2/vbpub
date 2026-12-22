"""Typed failures raised by cowtree."""
from __future__ import annotations

import errno


class CowError(Exception):
    """Base class for failures safe for a consumer to classify."""

    code = "cow"


class RootInvalid(CowError):
    code = "root-invalid"


class SpaceRefused(CowError):
    code = "space"

    def __init__(self, needed_bytes: int, available_bytes: int, estimate: dict[str, int]):
        self.needed_bytes = needed_bytes
        self.available_bytes = available_bytes
        self.estimate = dict(estimate)
        rendered = ", ".join(f"{key}={value}" for key, value in sorted(self.estimate.items()))
        super().__init__(f"space estimate needs {needed_bytes} bytes but only {available_bytes} are available ({rendered})")


class PathRefused(CowError):
    code = "path"


class DestinationExists(PathRefused):
    """A destination appeared before an exclusive backend create."""


class RepoPathsInvalid(PathRefused):
    """``cowtree.toml`` is malformed or breaks one of its validation rules (status 5, like any refused path)."""


class InspectionFailed(CowError):
    """A read-only lookup of a configured path failed, so whether it exists is unproven.

    This is deliberately not one of the plain-path states: ``RepoPaths.resolve`` answers ``plain`` only for a
    *confirmed* absence (``MDT_COW_ROOT`` unset, ``COWTREE_MODE=off``, an entry without ``cow``, or ``ENOENT``/``ENOTDIR``
    on the CoW target). A ``PermissionError``, ``ESTALE``, ``EIO`` or any other error while looking means "I could not
    look", which must not be reported as "there is no CoW area": the consumer would write its data into the checkout
    instead of the configured shared folder. ``path`` is the configured root or the exact target, and ``error``
    (with ``errno`` repeating its number) preserves the OS error; the resolver raises it ``from`` that error, so
    ``__cause__`` is set as well and a caller can tell this from the plain states.
    """

    code = "inspection"

    def __init__(self, what: str, path: str, error: OSError, *, root: str | None = None):
        self.what = what
        self.path = path
        self.error = error
        self.errno = error.errno
        self.root = root
        message = f"cannot inspect {what} at {path!r}"
        if root is not None:
            message += f" under the configured CoW root (MDT_COW_ROOT={root!r})"
        message += f": {_os_error_text(error)}; whether it exists is unproven, so plain mode cannot be assumed"
        super().__init__(message)


def _os_error_text(error: OSError) -> str:
    """One line naming the OS error's symbolic name, number and text, for an error message or a report row."""
    if error.errno is None:
        return str(error)
    name = errno.errorcode.get(error.errno)
    detail = error.strerror or str(error)
    return f"{name} ({error.errno}): {detail}" if name else f"errno {error.errno}: {detail}"


class UsageError(CowError):
    """The caller asked for something that cannot be answered: unknown name, missing project, no config found."""

    code = "usage"


class BackendFailed(CowError):
    code = "backend"

    def __init__(self, op: str, err: int | None, path: str | None = None, detail: str | None = None):
        self.op = op
        self.errno = err
        self.path = path
        self.detail = detail
        message = f"backend operation {op!r} failed"
        if err is not None:
            message += f" (errno={err})"
        if path is not None:
            message += f" at {path!r}"
        if detail:
            message += f": {detail}"
        super().__init__(message)


class LeaseHeld(CowError):
    code = "lease"


class CacheBusy(CowError):
    """A key lock, or the global garbage-collection lock, could not be taken in time."""

    code = "busy"


class KeyMissing(CowError):
    """The requested key is not published (or has no valid COMPLETE marker)."""

    code = "key-missing"


class KeyCollision(CowError):
    """``ensure`` found the key published with a different content identity than the caller's."""

    code = "key-collision"


class TreeInvalid(CowError):
    """A published tree no longer matches its verification manifest."""

    code = "tree-invalid"


class Unrepairable(CowError):
    """An entry cannot be repaired from the template; the caller must degrade or reset the worker."""

    code = "unrepairable"
