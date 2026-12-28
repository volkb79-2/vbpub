#!/usr/bin/env python3
"""Host-side webroot content import (folder or zip) for `configure --import`.

The import algorithm is the shared canonical core in
``consumer-examples/shared/import_core.py``, vendored byte-for-byte into this
stack's ``hooks/_import_core.py`` by
``tls-edge/tools/sync_consumer_shared.py``. This wrapper keeps
apache-mariadb's public Python API, CLI flags and user-visible messages.

The operator points `bootstrap.sh configure --import PATH` at a content folder
or a `.zip` holding the webspace content. This module stages that content in a
temporary directory beside the webroot and then replaces the webroot content
with it; the webroot is content, not state, so "import replaces the webroot" is
the contract. The staging logic is a plain pure-API module so it can be unit
tested offline without Docker.

Safety rules (owned by the shared core): the source must live strictly inside
the CIU root (``--root``, not the root itself); staging must be outside the
source tree; a symlink source, any symlink inside a folder import, symlinks in
a zip, unsafe/duplicate/conflicting/special zip members and empty imports are
refused. A single shared top-level directory is stripped. Modes are normalised
(``0644`` files, ``0755`` directories, ``0775`` top-level ``uploads/`` preserved
in place with its inode, mode and gid; ``docker_gid`` sets that group
best-effort). ``import.env`` records ``SOURCED_FROM``, ``KIND=dir|zip``,
``IMPORTED_AT`` and ``ENTRIES`` (the number of regular files imported), mode
0600.

CLI::

    import_content.py --source PATH --webroot DIR --root DIR --run-dir DIR
                      [--docker-gid GID]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _import_core as core  # noqa: E402

FILE_MODE = core.FILE_MODE
DIR_MODE = core.DIR_MODE
UPLOADS_NAME = core.UPLOADS_NAME
UPLOADS_MODE = core.UPLOADS_MODE

_non_negative_gid = core._non_negative_gid
_coerce_gid = core._coerce_gid


def validate_source(
    source: os.PathLike[str] | str,
    allowed_root: os.PathLike[str] | str | None = None,
) -> str:
    """Return ``"dir"`` or ``"zip"`` for a valid source, else raise ``ValueError``."""
    return core.validate_source(source, allowed_root)


def stage(
    source: os.PathLike[str] | str,
    dest: os.PathLike[str] | str,
    parent: os.PathLike[str] | str,
    *,
    allowed_root: os.PathLike[str] | str | None = None,
    kind: str | None = None,
    docker_gid: int | None = None,
) -> int:
    """Stage ``source`` beside ``dest`` under ``parent`` and replace ``dest`` content.

    A pre-existing top-level ``uploads/`` directory is preserved in place with
    its group and at least mode ``0775``; ``docker_gid`` sets that directory's
    group best-effort. Returns the number of regular files imported.
    """
    return core.stage(
        source,
        dest,
        parent,
        allowed_root=allowed_root,
        kind=kind,
        docker_gid=docker_gid,
    )


def write_import_env(run_dir: os.PathLike[str] | str, source: Path, kind: str, entries: int) -> Path:
    """Record ``import.env`` (mode 0600) under ``run_dir`` and return its path."""
    return core.write_import_env(run_dir, Path(source).name, kind, entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="import webroot content from a folder or zip")
    parser.add_argument("--source", required=True)
    parser.add_argument("--webroot", required=True)
    parser.add_argument("--root", required=True, help="the CIU root the source must live under")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument(
        "--docker-gid",
        type=_non_negative_gid,
        default=None,
        help="gid for the top-level uploads directory when known (DOCKER_GID)",
    )
    args = parser.parse_args(argv)
    source = Path(args.source)
    webroot = Path(args.webroot)
    try:
        kind = validate_source(source, args.root)
        entries = stage(
            source,
            webroot,
            webroot.parent,
            allowed_root=args.root,
            kind=kind,
            docker_gid=args.docker_gid,
        )
        write_import_env(args.run_dir, source.resolve(), kind, entries)
    except (ValueError, OSError) as exc:
        print(f"import_content: {exc}", file=sys.stderr)
        return 2
    print(f"imported {entries} entries from {kind} {source.name} into {webroot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
