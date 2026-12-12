"""Publish the deployable mirror without ever destroying the archive."""

from __future__ import annotations

import os
import shutil

from .errors import WorkspaceError
from .paths import assert_disjoint

MARKER = ".wpsalvage-workspace"


def _refuse_symlinks(root: str) -> None:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            if os.path.islink(os.path.join(dirpath, name)):
                raise WorkspaceError(
                    f"refusing to publish: {os.path.join(dirpath, name)} is a symlink",
                    "the crawl tree must contain regular files only")


def stage(raw_dir: str, dest_dir: str, *, force: bool = False) -> str:
    """Copy `raw_dir` into `dest_dir` via a staging directory.

    Refuses overlapping roots, refuses to replace a directory that this tool
    did not create, and never removes the source.
    """
    assert_disjoint(raw_dir, dest_dir, "--raw", "--out")
    if not os.path.isdir(raw_dir):
        raise WorkspaceError(f"crawl tree not found: {raw_dir}",
                             "run the crawl phase first")
    _refuse_symlinks(raw_dir)

    if os.path.isdir(dest_dir):
        marker = os.path.join(dest_dir, MARKER)
        if not os.path.exists(marker) and not force:
            raise WorkspaceError(
                f"refusing to replace {dest_dir}: it was not created by wpsalvage",
                "delete it yourself, choose another --work-dir, or pass --force")

    staging = f"{dest_dir}.staging-{os.getpid()}"
    if os.path.exists(staging):
        shutil.rmtree(staging)
    tmp_old = None

    try:
        shutil.copytree(raw_dir, staging, symlinks=False)
        with open(os.path.join(staging, MARKER), "w", encoding="utf-8") as fh:
            fh.write("created by wpsalvage; safe to replace\n")
        if os.path.isdir(dest_dir):
            tmp_old = f"{dest_dir}.old-{os.getpid()}"
            os.replace(dest_dir, tmp_old)
        os.replace(staging, dest_dir)
    except OSError as exc:
        raise WorkspaceError(f"cannot publish mirror: {exc}") from exc
    finally:
        if os.path.exists(staging):
            shutil.rmtree(staging, ignore_errors=True)
        if tmp_old and os.path.isdir(tmp_old):
            shutil.rmtree(tmp_old, ignore_errors=True)
    return dest_dir
