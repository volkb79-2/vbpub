"""Host-side content import for ``bootstrap.sh configure --import PATH``.

Stages an operator content folder or a ``.zip`` into the stack's webroot
(``vol-web-html``), replacing the previous content. The import path must live
inside the CIU root (for example the ignored ``imports/`` directory beside the
project). Zip members are validated (no absolute paths, no ``..``, no symlinks
or special files), a single shared top-level directory is stripped, and staged
entries are normalised to ``0644`` files / ``0755`` directories so nginx (uid
101) and php (uid 82) can read them. The top-level ``uploads/`` directory is
the exception: a pre-existing one is preserved in place with its group and at
least mode ``0775`` (so php can write uploads), and a newly imported one is
``0775``. An optional ``--docker-gid GID`` supplies ``DOCKER_GID`` and sets
that directory's group best-effort (a refused chown is ignored).

Importable API:

    stage_import(project_root, import_path, webroot_parent, run_dir=None) -> dict

CLI:

    import_content.py --project-root DIR --import PATH --webroot DIR
                      [--run-dir DIR] [--docker-gid GID]
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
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
    with os.scandir(path) as iterator:
        entries = list(iterator)
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path)
        else:
            os.unlink(entry.path)


def _restore_uploads(
    webroot: Path, snapshot: tuple[int, int, int] | None, docker_gid: int | None
) -> None:
    uploads = webroot / UPLOADS_NAME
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


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _webroot_path(webroot_parent: Path) -> Path:
    """The webroot hostdir: ``vol-web-html`` below its parent.

    The stack's webroot is always the CIU hostdir ``vol-web-html`` directly
    below the CIU root, so callers pass the parent directory (or the webroot
    path itself, which is accepted unchanged).
    """
    raw = Path(webroot_parent)
    if raw.name == "vol-web-html":
        return raw
    return raw / "vol-web-html"


def _clear_dir(path: Path) -> None:
    with os.scandir(path) as iterator:
        entries = list(iterator)
    for entry in entries:
        if entry.name == UPLOADS_NAME and entry.is_dir(follow_symlinks=False):
            # Preserve the top-level uploads directory itself (its inode and
            # ownership are the operator's source of truth); replace its content.
            _clear_children(Path(entry.path))
        elif entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path)
        else:
            os.unlink(entry.path)


def _normalise_modes(webroot: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(webroot, followlinks=False):
        if Path(dirpath) != webroot:
            os.chmod(dirpath, 0o755)
        for name in filenames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                os.unlink(path)
            else:
                os.chmod(path, 0o644)


def _copy_folder_tree(
    source: Path,
    destination: Path,
    import_root: Path,
    rel: str,
    stack: set[Path],
) -> int:
    real = source.resolve()
    if real in stack:
        raise ValueError(f"refusing symlink cycle inside the import at {rel}")
    stack.add(real)
    files = 0
    try:
        with os.scandir(source) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
        for entry in entries:
            source_path = Path(entry.path)
            target_path = destination / entry.name
            child_rel = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_symlink():
                target = source_path.resolve()
                if not _within(target, import_root):
                    raise ValueError(
                        f"refusing symlink escaping the import: {child_rel}"
                    )
                if not target.exists():
                    raise ValueError(f"refusing broken symlink in the import: {child_rel}")
                if target.is_dir():
                    target_path.mkdir(parents=True, exist_ok=True)
                    files += _copy_folder_tree(target, target_path, import_root, child_rel, stack)
                elif target.is_file():
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(target, target_path)
                    files += 1
                else:
                    raise ValueError(f"refusing special file in the import: {child_rel}")
            elif entry.is_dir(follow_symlinks=False):
                target_path.mkdir(parents=True, exist_ok=True)
                files += _copy_folder_tree(source_path, target_path, import_root, child_rel, stack)
            elif entry.is_file(follow_symlinks=False):
                target_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_path, target_path)
                files += 1
            else:
                raise ValueError(f"refusing special file in the import: {child_rel}")
    finally:
        stack.remove(real)
    return files


def _split_zip_name(name: str) -> list[str]:
    if not name or name.startswith(("/", "\\")) or _DRIVE_RE.match(name):
        raise ValueError(f"refusing absolute zip member path: {name!r}")
    if "\\" in name or "\x00" in name:
        raise ValueError(f"refusing unsafe zip member path: {name!r}")
    stripped = name.rstrip("/")
    if not stripped:
        raise ValueError("refusing empty zip member path")
    parts = stripped.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"refusing unsafe zip member path: {name!r}")
    return parts


def _zip_entries(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, list[str], bool]]:
    infos = zf.infolist()
    if not infos:
        raise ValueError("refusing empty import (zip has no entries)")
    parsed: list[tuple[zipfile.ZipInfo, list[str], bool]] = []
    for info in infos:
        parts = _split_zip_name(info.filename)
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        is_dir = info.is_dir() or (file_type == stat.S_IFDIR)
        if file_type:
            if file_type == stat.S_IFLNK:
                raise ValueError(f"refusing symlink zip member: {info.filename!r}")
            if file_type not in (stat.S_IFREG, stat.S_IFDIR):
                raise ValueError(f"refusing special zip member: {info.filename!r}")
        parsed.append((info, parts, bool(is_dir)))

    file_parts = [parts for info, parts, is_dir in parsed if not is_dir]
    if not file_parts:
        raise ValueError("refusing empty import (zip has no files)")
    first = {parts[0] for parts in file_parts}
    shared_top = (
        len(first) == 1
        and all(len(parts) > 1 for parts in file_parts)
        and next(iter(first))
    )
    entries: list[tuple[zipfile.ZipInfo, list[str], bool]] = []
    for info, parts, is_dir in parsed:
        if shared_top and parts and parts[0] == shared_top:
            parts = parts[1:]
        if not parts:
            continue
        entries.append((info, parts, is_dir))
    return entries


def _extract_zip(archive: Path, staged: Path) -> int:
    try:
        with zipfile.ZipFile(archive) as zf:
            entries = _zip_entries(zf)
            by_path: dict[tuple[str, ...], bool] = {}
            for info, parts, is_dir in entries:
                key = tuple(parts)
                prior = by_path.get(key)
                if prior is not None:
                    if prior != is_dir:
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
                    if not is_dir:
                        raise ValueError(f"refusing duplicate zip member: {info.filename!r}")
                else:
                    by_path[key] = is_dir
            for info, parts, is_dir in entries:
                for cut in range(1, len(parts)):
                    if by_path.get(tuple(parts[:cut])) is False:
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
            files = 0
            for info, parts, is_dir in entries:
                target = staged.joinpath(*parts)
                if is_dir:
                    if target.exists() and not target.is_dir():
                        raise ValueError(f"refusing conflicting zip member: {info.filename!r}")
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if target.exists():
                    raise ValueError(f"refusing duplicate zip member: {info.filename!r}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, open(target, "wb") as destination:
                    shutil.copyfileobj(source, destination)
                files += 1
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError(f"not a readable zip archive: {archive}") from exc
    if files == 0:
        raise ValueError("refusing empty import (zip has no files)")
    return files


def _write_import_env(run_dir: Path, result: dict) -> None:
    for value in (result["sourced_from"], result["kind"], result["imported_at"]):
        if any(char in value for char in ("\r", "\n")):
            raise ValueError("refusing an import path or value containing a newline")
    run_dir.mkdir(parents=True, exist_ok=True)
    content = (
        f"SOURCED_FROM={result['sourced_from']}\n"
        f"KIND={result['kind']}\n"
        f"IMPORTED_AT={result['imported_at']}\n"
        f"ENTRIES={result['entries']}\n"
    )
    fd, tmp_name = tempfile.mkstemp(prefix=".import.env.", dir=run_dir)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, run_dir / "import.env")
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    os.chmod(run_dir / "import.env", 0o600)


def stage_import(
    project_root: os.PathLike[str] | str,
    import_path: os.PathLike[str] | str,
    webroot_parent: os.PathLike[str] | str,
    *,
    run_dir: os.PathLike[str] | str | None = None,
    docker_gid: int | None = None,
) -> dict:
    """Replace the webroot content with a folder or zip import.

    ``project_root`` is the CIU root (``$HERE``); the import must resolve to a
    strict descendant of it (for example ``imports/site.zip``). A pre-existing
    top-level ``uploads/`` directory is preserved in place with its group and at
    least mode ``0775``; ``docker_gid`` sets that directory's group best-effort.
    Returns ``{"sourced_from", "kind", "imported_at", "entries", "webroot"}``
    and, when ``run_dir`` is given, records ``RUN_DIR/import.env`` (mode 0600).
    """
    gid = _coerce_gid(docker_gid)
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise ValueError(f"project root is not a directory: {root}")
    raw_import = Path(import_path)
    if not raw_import.is_absolute():
        raw_import = root / raw_import
    resolved = raw_import.resolve()
    if not _within(resolved, root) or resolved == root:
        raise ValueError(
            f"refusing import path {import_path!s}: it must live inside this CIU root "
            f"(for example under imports/ beside the project: {root / 'imports'})"
        )
    if not resolved.exists():
        raise ValueError(f"import path does not exist: {resolved}")
    sourced_from = resolved.relative_to(root).as_posix()
    if any(char in sourced_from for char in ("\r", "\n")):
        raise ValueError("refusing an import path containing a newline")

    webroot = _webroot_path(Path(webroot_parent))
    if webroot.exists() and not webroot.is_dir():
        raise ValueError(f"webroot is not a directory: {webroot}")
    webroot_abs = webroot.resolve() if webroot.exists() else webroot.absolute()
    uploads_snapshot = _snapshot_dir(webroot_abs / UPLOADS_NAME)
    parent_dir = webroot_abs.parent
    parent_dir.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".import-stage-", dir=parent_dir))
    try:
        if resolved.is_dir():
            kind = "dir"
            entries = _copy_folder_tree(resolved, staged, resolved, "", set())
        elif resolved.is_file():
            if resolved.suffix.lower() != ".zip":
                raise ValueError(
                    f"import path must be a content folder or a .zip file: {resolved}"
                )
            kind = "zip"
            entries = _extract_zip(resolved, staged)
        else:
            raise ValueError(f"import path is neither a folder nor a .zip file: {resolved}")
        if entries == 0:
            raise ValueError("refusing empty import (no files)")

        if not webroot_abs.exists():
            webroot_abs.mkdir(mode=0o775, parents=True, exist_ok=True)
        else:
            _clear_dir(webroot_abs)
        preserved_uploads = (
            webroot_abs / UPLOADS_NAME if uploads_snapshot is not None else None
        )
        for child in sorted(staged.iterdir(), key=lambda item: item.name):
            if preserved_uploads is not None and child.name == UPLOADS_NAME:
                if child.is_dir() and not child.is_symlink():
                    for nested in sorted(child.iterdir(), key=lambda item: item.name):
                        shutil.move(
                            str(nested), str(preserved_uploads / nested.name)
                        )
                    continue
                shutil.rmtree(preserved_uploads)
                preserved_uploads = None
            shutil.move(str(child), str(webroot_abs / child.name))
        _normalise_modes(webroot_abs)
        _restore_uploads(webroot_abs, uploads_snapshot, gid)
    finally:
        shutil.rmtree(staged, ignore_errors=True)

    result = {
        "sourced_from": sourced_from,
        "kind": kind,
        "imported_at": _now(),
        "entries": entries,
        "webroot": str(webroot_abs),
    }
    if run_dir is not None:
        _write_import_env(Path(run_dir), result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="stage imported content into the webroot")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--import", dest="import_path", required=True)
    parser.add_argument("--webroot", required=True)
    parser.add_argument("--run-dir", default="")
    parser.add_argument(
        "--docker-gid",
        type=_non_negative_gid,
        default=None,
        help="gid for the top-level uploads directory when known (DOCKER_GID)",
    )
    args = parser.parse_args(argv)
    try:
        result = stage_import(
            Path(args.project_root),
            args.import_path,
            Path(args.webroot),
            run_dir=Path(args.run_dir) if args.run_dir else None,
            docker_gid=args.docker_gid,
        )
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print(f"import refused: {exc}", file=sys.stderr)
        return 2
    print(
        f"imported {result['entries']} file(s) from {result['sourced_from']} "
        f"({result['kind']}) into {result['webroot']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
