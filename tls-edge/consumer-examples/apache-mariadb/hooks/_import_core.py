#!/usr/bin/env python3
"""Canonical webroot content-import core (shared by both consumer-example stacks).

This is the ONE implementation of the content importer used by both
``apache-mariadb`` and ``nginx-mariadb``. It is vendored byte-for-byte into
each stack as ``hooks/_import_core.py`` by
``tls-edge/tools/sync_consumer_shared.py``; edit this canonical file and run
the sync tool, never edit a vendored copy by hand.

The shared core owns source-kind detection (folder or ``.zip``), validation
(no symlink sources, no symlinks or special files inside a folder import, no
symlink/special/unsafe/duplicate/conflicting zip members, no empty import),
staging into a temporary directory beside the webroot, atomic replacement of
the webroot content while preserving a pre-existing top-level ``uploads/``
directory in place (inode, mode, gid), mode normalisation (``0644`` files,
``0755`` directories, ``0775`` uploads), and the mode-``0600`` ``import.env``
write via ``mkstemp`` + ``os.replace``. Each stack's ``hooks/import_content.py``
remains a thin wrapper that keeps that stack's public Python API, CLI flags and
user-visible messages.

Safety rules:

* The source must live strictly inside the CIU root (``allowed_root``, not the
  root itself): the host Docker daemon resolves the webroot bind source on the
  host filesystem, so a path elsewhere cannot be mounted. Staging is created
  beside the webroot and must be outside the source tree, so a source that is
  an ancestor of the staging parent is refused. A symlink source, or any
  symlink inside a folder import, is refused. Symlinks in a zip are refused.
  Zip members that are absolute, carry ``..`` traversal, ``.`` or empty path
  components, use a backslash, duplicate another member (including after a
  shared top-level directory is stripped), conflict as a file and a directory,
  or carry a special file type (not regular file or directory) are refused.
* A zip (or folder) whose every member shares one single top-level directory
  has that directory stripped, so a typical exported archive lands its files
  directly in the webroot. An empty folder/zip is refused.
* Modes are normalised: files ``0644``, directories ``0755``. The top-level
  ``uploads/`` directory is the one exception: a pre-existing ``uploads/``
  directory is preserved in place and keeps its group and mode (at least
  ``0775``, so php can write uploads); a newly imported ``uploads/`` is
  ``0775``. When ``docker_gid`` is supplied the directory's group is set to
  that gid (best effort: a chown without permission is ignored).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

FILE_MODE = 0o644
DIR_MODE = 0o755
UPLOADS_NAME = "uploads"
UPLOADS_MODE = 0o775
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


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


def now_iso() -> str:
    """UTC timestamp in the import.env ``IMPORTED_AT`` format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
            f"source {str(source)!r} is outside the CIU root {str(root)!r}; "
            "import content must live strictly inside it (for example under imports/)"
        ) from exc
    if resolved == root:
        raise ValueError(
            f"source {str(source)!r} is the CIU root itself; import content must "
            "live strictly inside it (for example under imports/)"
        )


def validate_source(
    source: os.PathLike[str] | str,
    allowed_root: os.PathLike[str] | str | None = None,
) -> str:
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
    if "\x00" in raw:
        raise ValueError(f"refusing unsafe zip member path: {raw!r}")
    if raw.startswith(("/", "\\")) or _DRIVE_RE.match(raw) or (len(raw) >= 2 and raw[1] == ":"):
        raise ValueError(f"refusing absolute zip member path: {raw!r}")
    if "\\" in raw:
        raise ValueError(f"refusing zip member with a backslash: {raw!r}")
    stripped = raw.rstrip("/")
    if not stripped:
        raise ValueError(f"refusing empty zip member path: {raw!r}")
    parts = stripped.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"refusing unsafe zip member path: {raw!r}")
    return PurePosixPath(*parts)


def _stage_zip(source: Path, staging: Path) -> int:
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            if not infos:
                raise ValueError(f"source zip {str(source)!r} is empty")
            parsed: list[tuple[zipfile.ZipInfo, tuple[str, ...], bool]] = []
            for info in infos:
                pure = _safe_zip_name(info.filename)
                file_type = stat.S_IFMT(info.external_attr >> 16)
                is_dir = info.is_dir() or file_type == stat.S_IFDIR
                if file_type:
                    if file_type == stat.S_IFLNK:
                        raise ValueError(f"refusing symlink zip member: {info.filename!r}")
                    if file_type not in (stat.S_IFREG, stat.S_IFDIR):
                        raise ValueError(f"refusing special zip member: {info.filename!r}")
                parsed.append((info, tuple(pure.parts), bool(is_dir)))
            file_parts = [parts for _, parts, is_dir in parsed if not is_dir]
            if not file_parts:
                raise ValueError(f"source zip {str(source)!r} is empty")
            firsts = {parts[0] for parts in file_parts}
            shared_top = (
                next(iter(firsts))
                if len(firsts) == 1 and all(len(parts) > 1 for parts in file_parts)
                else None
            )
            entries: list[tuple[zipfile.ZipInfo, tuple[str, ...], bool]] = []
            for info, parts, is_dir in parsed:
                if shared_top is not None and parts and parts[0] == shared_top:
                    parts = parts[1:]
                if not parts:
                    continue
                entries.append((info, parts, is_dir))
            by_path: dict[tuple[str, ...], bool] = {}
            for info, parts, is_dir in entries:
                prior = by_path.get(parts)
                if prior is not None:
                    if prior != is_dir:
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
                    if not is_dir:
                        raise ValueError(f"refusing duplicate zip member: {info.filename!r}")
                else:
                    by_path[parts] = is_dir
            for info, parts, is_dir in entries:
                for cut in range(1, len(parts)):
                    if by_path.get(parts[:cut]) is False:
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
            staged_paths: list[tuple[str, ...]] = []
            for info, parts, is_dir in entries:
                target = staging.joinpath(*parts)
                try:
                    target.relative_to(staging)
                except ValueError as exc:
                    raise ValueError(f"refusing escaping zip member: {info.filename!r}") from exc
                if is_dir:
                    if target.exists() and not target.is_dir():
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if target.exists():
                    raise ValueError(f"refusing duplicate zip member: {info.filename!r}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as reader, open(target, "wb") as writer:
                    shutil.copyfileobj(reader, writer)
                os.chmod(target, FILE_MODE)
                staged_paths.append(parts)
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError(f"not a readable zip archive: {source}: {exc}") from exc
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
    src_real = src.resolve()
    parent_real = staging_parent.resolve()
    try:
        parent_real.relative_to(src_real)
    except ValueError:
        pass
    else:
        raise ValueError(
            f"staging parent {str(staging_parent)!r} must be outside the source tree "
            f"{str(src_real)!r}"
        )
    staging = Path(tempfile.mkdtemp(prefix=".import-", dir=str(staging_parent)))
    try:
        try:
            staging.resolve().relative_to(src_real)
        except ValueError:
            pass
        else:
            raise ValueError(
                f"staging {str(staging)!r} must be outside the source tree {str(src_real)!r}"
            )
        if detected == "dir":
            entries = _stage_dir(src, staging)
        else:
            entries = _stage_zip(src, staging)
        _replace_contents(staging, webroot, docker_gid=gid)
        return entries
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def write_import_env(
    run_dir: os.PathLike[str] | str,
    sourced_from: str,
    kind: str,
    entries: int,
    *,
    imported_at: str | None = None,
) -> Path:
    """Record ``import.env`` (mode 0600) under ``run_dir`` and return its path."""
    stamp = imported_at or now_iso()
    for value in (str(sourced_from), str(kind), str(stamp)):
        if any(char in value for char in ("\r", "\n")):
            raise ValueError("refusing an import path or value containing a newline")
    target_dir = Path(run_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    content = (
        f"SOURCED_FROM={sourced_from}\n"
        f"KIND={kind}\n"
        f"IMPORTED_AT={stamp}\n"
        f"ENTRIES={entries}\n"
    )
    fd, tmp_name = tempfile.mkstemp(prefix=".import.env.", dir=str(target_dir))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, str(target_dir / "import.env"))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    os.chmod(target_dir / "import.env", 0o600)
    return target_dir / "import.env"
