#!/usr/bin/env python3
"""Host-side webroot content import (folder or zip) for `configure --import`.

The operator points `bootstrap.sh configure --import PATH` at a content folder
or a `.zip` holding the webspace content. This module stages that content in a
temporary directory beside the webroot and then replaces the webroot content
with it; the webroot is content, not state, so "import replaces the webroot" is
the contract. The staging logic is a plain pure-API module so it can be unit
tested offline without Docker.

Safety rules:

* The source must live inside the CIU root (``--root``): the host Docker daemon
  resolves the webroot bind source on the host filesystem, so a path elsewhere
  cannot be mounted. A symlink source, or any symlink inside a folder import,
  is refused. Symlinks in a zip are refused. Zip members that are absolute,
  carry ``..`` traversal components, or use a backslash are refused.
* A zip (or folder) whose every member shares one single top-level directory
  has that directory stripped, so a typical exported archive lands its files
  directly in the webroot. An empty folder/zip is refused.
* Modes are normalised: files ``0644``, directories ``0755``. The Apache worker
  (uid 82) and php (uid 82) must be able to read the content; a restrictive
  umask or host mode would otherwise make the stack serve 403. The top-level
  ``uploads/`` directory is the one exception: a pre-existing ``uploads/``
  directory is preserved in place and keeps its group and mode (at least
  ``0775``, so php can write uploads); a newly imported ``uploads/`` is
  ``0775``. When ``--docker-gid GID`` is supplied the directory's group is set
  to that gid (best effort: a chown without permission is ignored).
* ``import.env`` records ``SOURCED_FROM``, ``KIND=dir|zip``, ``IMPORTED_AT``
  and ``ENTRIES`` (the number of regular files imported), mode 0600.

CLI::

    import_content.py --source PATH --webroot DIR --root DIR --run-dir DIR
                      [--docker-gid GID]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

FILE_MODE = 0o644
DIR_MODE = 0o755
UPLOADS_NAME = "uploads"
UPLOADS_MODE = 0o775


def _non_negative_gid(raw: str) -> int:
    try:
        gid = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid gid {raw!r}: expected an integer"
        ) from exc
    if gid < 0:
        raise argparse.ArgumentTypeError(f"invalid gid {raw!r}: must be non-negative")
    return gid


def _coerce_gid(value: int | str | None) -> int | None:
    if value is None:
        return None
    gid = int(value)
    if gid < 0:
        raise ValueError(f"docker gid must be a non-negative integer, got {value!r}")
    return gid


def _is_real_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _snapshot_dir(path: Path) -> tuple[int, int, int] | None:
    if not _is_real_dir(path):
        return None
    st = path.stat()
    return (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode))


def _clear_children(path: Path) -> None:
    for child in list(path.iterdir()):
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def _restore_uploads(
    dest: Path, snapshot: tuple[int, int, int] | None, docker_gid: int | None
) -> None:
    uploads = dest / UPLOADS_NAME
    if not _is_real_dir(uploads):
        return
    if snapshot is not None:
        mode = max(snapshot[2], UPLOADS_MODE)
        gid = docker_gid if docker_gid is not None else snapshot[1]
    else:
        mode = UPLOADS_MODE
        gid = docker_gid
    if gid is not None:
        try:
            os.chown(uploads, -1, gid)
        except OSError:
            # Best effort: a non-root importer may not be allowed to change gid.
            pass
    os.chmod(uploads, mode)


def _check_inside(source: Path, allowed_root: Path | None) -> None:
    if allowed_root is None:
        return
    root = allowed_root.resolve()
    try:
        resolved = source.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"source {str(source)!r} cannot be resolved: {exc}") from exc
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"source {str(source)!r} is outside the CIU root {str(root)!r}"
        ) from exc


def validate_source(source: os.PathLike[str] | str, allowed_root: os.PathLike[str] | str | None = None) -> str:
    """Return ``"dir"`` or ``"zip"`` for a valid source, else raise ``ValueError``."""
    path = Path(source)
    root = Path(allowed_root) if allowed_root is not None else None
    if path.is_symlink():
        raise ValueError(f"refusing symlink source {str(path)!r}")
    if not path.exists():
        raise ValueError(f"source {str(path)!r} does not exist")
    _check_inside(path, root)
    if path.is_dir():
        return "dir"
    if path.is_file():
        if path.suffix.lower() != ".zip":
            raise ValueError(f"source {str(path)!r} is neither a directory nor a .zip file")
        try:
            with zipfile.ZipFile(path) as archive:
                archive.infolist()
        except (zipfile.BadZipFile, OSError) as exc:
            raise ValueError(f"source {str(path)!r} is not a readable zip: {exc}") from exc
        return "zip"
    raise ValueError(f"source {str(path)!r} is neither a directory nor a file")


def _safe_zip_name(raw: str) -> PurePosixPath:
    if not raw:
        raise ValueError("refusing a zip member with an empty name")
    if "\\" in raw:
        raise ValueError(f"refusing zip member with a backslash: {raw!r}")
    if raw.startswith("/"):
        raise ValueError(f"refusing absolute zip member path: {raw!r}")
    if len(raw) >= 2 and raw[1] == ":":
        raise ValueError(f"refusing drive-qualified zip member path: {raw!r}")
    pure = PurePosixPath(raw)
    if pure.is_absolute() or any(part == ".." for part in pure.parts):
        raise ValueError(f"refusing traversing zip member path: {raw!r}")
    if not pure.parts:
        raise ValueError(f"refusing empty zip member path: {raw!r}")
    return pure


def _strip_top_dir(names: list[PurePosixPath]) -> list[PurePosixPath]:
    """Strip one shared top-level directory from every member, else unchanged."""
    firsts = {name.parts[0] for name in names}
    if len(firsts) != 1:
        return names
    top = next(iter(firsts))
    if all(len(name.parts) == 1 for name in names):
        # Every member is the top entry itself (a single file or empty dirs):
        # nothing to strip into the webroot.
        return names
    return [PurePosixPath(*name.parts[1:]) if len(name.parts) > 1 else name for name in names]


def _stage_zip(source: Path, staging: Path) -> int:
    with zipfile.ZipFile(source) as archive:
        infos = archive.infolist()
        file_infos: list[tuple[PurePosixPath, zipfile.ZipInfo]] = []
        dir_paths: list[PurePosixPath] = []
        all_names: list[PurePosixPath] = []
        for info in infos:
            pure = _safe_zip_name(info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"refusing symlink zip member: {info.filename!r}")
            all_names.append(pure)
            if info.is_dir():
                dir_paths.append(pure)
                continue
            file_infos.append((pure, info))
        if not file_infos:
            raise ValueError(f"source zip {str(source)!r} is empty")
        all_stripped = _strip_top_dir(all_names)
        stripped_names = {orig: new for orig, new in zip(all_names, all_stripped)}
        stripped_top = all_names[0].parts[0] if all_stripped != all_names else None
        for pure in dir_paths:
            if stripped_top is not None and pure.parts == (stripped_top,):
                continue
            dest_rel = stripped_names[pure]
            staging.joinpath(*dest_rel.parts).mkdir(parents=True, exist_ok=True)
        staged_paths: list[PurePosixPath] = []
        for pure, info in file_infos:
            dest_rel = stripped_names[pure]
            staged_paths.append(dest_rel)
            target = staging.joinpath(*dest_rel.parts)
            try:
                target.relative_to(staging)
            except ValueError as exc:
                raise ValueError(f"refusing escaping zip member: {info.filename!r}") from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as reader, open(target, "wb") as writer:
                shutil.copyfileobj(reader, writer)
            os.chmod(target, FILE_MODE)
    for dirpath, dirnames, _ in os.walk(staging):
        for name in dirnames:
            os.chmod(Path(dirpath) / name, DIR_MODE)
    return len(staged_paths)


def _stage_dir(source: Path, staging: Path) -> int:
    count = 0
    for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
        dirnames.sort()
        filenames.sort()
        rel_dir = Path(dirpath).relative_to(source)
        for name in dirnames:
            entry = Path(dirpath) / name
            if entry.is_symlink():
                raise ValueError(f"refusing symlink in source folder: {str(entry)!r}")
            if not entry.is_dir():
                raise ValueError(f"refusing non-directory entry in source folder: {str(entry)!r}")
            target_dir = staging / rel_dir / name
            target_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(target_dir, DIR_MODE)
        for name in filenames:
            entry = Path(dirpath) / name
            if entry.is_symlink():
                raise ValueError(f"refusing symlink in source folder: {str(entry)!r}")
            mode = entry.lstat().st_mode
            if not stat.S_ISREG(mode):
                raise ValueError(f"refusing non-regular file in source folder: {str(entry)!r}")
            target = staging / rel_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(entry, target)
            os.chmod(target, FILE_MODE)
            count += 1
    if count == 0:
        raise ValueError(f"source folder {str(source)!r} is empty")
    os.chmod(staging, DIR_MODE)
    return count


def _replace_contents(staging: Path, dest: Path, *, docker_gid: int | None = None) -> None:
    if dest.exists() and not dest.is_dir():
        raise ValueError(f"webroot {str(dest)!r} exists and is not a directory")
    if not dest.exists():
        dest.mkdir(parents=True, mode=DIR_MODE)
    gid = _coerce_gid(docker_gid)
    uploads_snapshot = _snapshot_dir(dest / UPLOADS_NAME)
    preserved_uploads: Path | None = None
    for child in list(dest.iterdir()):
        if (
            child.name == UPLOADS_NAME
            and uploads_snapshot is not None
            and not child.is_symlink()
            and child.is_dir()
        ):
            _clear_children(child)
            preserved_uploads = child
            continue
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    for child in list(staging.iterdir()):
        target = dest / child.name
        if child.name == UPLOADS_NAME and preserved_uploads is not None:
            if not child.is_symlink() and child.is_dir():
                for nested in list(child.iterdir()):
                    shutil.move(str(nested), str(preserved_uploads / nested.name))
                continue
            shutil.rmtree(preserved_uploads)
            preserved_uploads = None
        shutil.move(str(child), str(target))
    _restore_uploads(dest, uploads_snapshot, gid)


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
    src = Path(source)
    webroot = Path(dest)
    staging_parent = Path(parent)
    gid = _coerce_gid(docker_gid)
    detected = kind or validate_source(src, allowed_root)
    if not staging_parent.exists() or not staging_parent.is_dir():
        raise ValueError(f"staging parent {str(staging_parent)!r} is not a directory")
    staging = Path(tempfile.mkdtemp(prefix=".import-", dir=str(staging_parent)))
    try:
        if detected == "dir":
            entries = _stage_dir(src, staging)
        else:
            entries = _stage_zip(src, staging)
        _replace_contents(staging, webroot, docker_gid=gid)
        return entries
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def write_import_env(run_dir: os.PathLike[str] | str, source: Path, kind: str, entries: int) -> Path:
    """Record ``import.env`` (mode 0600) under ``run_dir`` and return its path."""
    target = Path(run_dir) / "import.env"
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = (
        f"SOURCED_FROM={source.name}\n"
        f"KIND={kind}\n"
        f"IMPORTED_AT={stamp}\n"
        f"ENTRIES={entries}\n"
    ).encode("utf-8")
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, data)
    finally:
        os.close(fd)
    return target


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
