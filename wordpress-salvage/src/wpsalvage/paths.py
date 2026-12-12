"""Path allocation with containment.

Every filesystem path derived from remote content (a URL path, a WXR permalink,
an attachment name) goes through here. Remote content is hostile input: a page
URL of ``/../../etc/passwd`` or a Windows-style ``/C:\\x`` must not be able to
place a file outside the workspace.
"""

from __future__ import annotations

import os
import posixpath
import re

from .errors import PathEscapeError

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def safe_relative(candidate: str) -> str:
    """Normalise a workspace-relative path, refusing anything that escapes it.

    Rejects NUL bytes, backslashes (a Windows separator that posixpath would
    treat as a name character), drive letters, absolute paths and any ``..``
    segment that survives decoding.
    """
    if not candidate:
        raise PathEscapeError(candidate, "empty path")
    if "\x00" in candidate:
        raise PathEscapeError(candidate, "NUL byte")
    if "\\" in candidate:
        raise PathEscapeError(candidate, "backslash separator")
    if _DRIVE_RE.match(candidate):
        raise PathEscapeError(candidate, "drive letter")

    raw = candidate
    raw = raw.removeprefix("/")
    if any(part == ".." for part in raw.split("/")):
        raise PathEscapeError(candidate, "'..' segment")

    normalised = posixpath.normpath(raw)
    if normalised.startswith("..") or normalised.startswith("/"):
        raise PathEscapeError(candidate, "escapes the root")
    if normalised in ("", "."):
        raise PathEscapeError(candidate, "empty path")
    return normalised


def within(root: str, relative: str) -> str:
    """Absolute path for `relative` under `root`, verified to stay inside."""
    rel = safe_relative(relative)
    root_abs = os.path.abspath(root)
    dest = os.path.join(root_abs, rel)
    parent = os.path.dirname(dest)
    if os.path.realpath(parent) != parent and \
            not _is_within(os.path.realpath(parent), os.path.realpath(root_abs)):
        raise PathEscapeError(relative, "parent resolves outside the root")
    if not _is_within(os.path.abspath(dest), root_abs):
        raise PathEscapeError(relative, "escapes the root")
    return dest


def _is_within(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def write_bytes(root: str, relative: str, data: bytes) -> str:
    """Write `data` to `relative` under `root` without following symlinks."""
    dest = within(root, relative)
    if os.path.islink(dest):
        raise PathEscapeError(relative, "destination is a symlink")
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    if os.path.islink(parent):
        raise PathEscapeError(relative, "parent is a symlink")
    with open(dest, "wb") as fh:
        fh.write(data)
    return dest


def assert_disjoint(a: str, b: str, what_a: str, what_b: str) -> None:
    """Refuse two workspace roots that are the same or nested inside each other."""
    ra, rb = os.path.realpath(a), os.path.realpath(b)
    if ra == rb:
        raise PathEscapeError(f"{what_a}={a} {what_b}={b}", "same directory")
    if _is_within(ra, rb) or _is_within(rb, ra):
        raise PathEscapeError(f"{what_a}={a} {what_b}={b}", "nested directories")
