"""Host-side content import for ``bootstrap.sh configure --import PATH``.

The import algorithm is the shared canonical core in
``consumer-examples/shared/import_core.py``, vendored byte-for-byte into this
stack's ``hooks/_import_core.py`` by
``tls-edge/tools/sync_consumer_shared.py``. This wrapper keeps nginx-mariadb's
public Python API, CLI flags and user-visible messages.

The operator points ``bootstrap.sh configure --import PATH`` at a content
folder or a ``.zip``; the shared core stages it beside the webroot and replaces
the previous content. The import path must live inside the CIU root (for
example the ignored ``imports/`` directory beside the project). Zip members are
validated (no absolute paths, no ``..``/``.``/empty path components, no
symlinks or special files); a symlink inside a folder import and a symlink
source are refused as well. A single shared top-level directory is stripped,
and staged entries are normalised to ``0644`` files / ``0755`` directories so
nginx (uid 101) and php (uid 82) can read them. The top-level ``uploads/``
directory is the exception: a pre-existing one is preserved in place with its
inode, group and at least mode ``0775`` (so php can write uploads), and a newly
imported one is ``0775``. An optional ``--docker-gid GID`` supplies
``DOCKER_GID`` and sets that directory's group best-effort (a refused chown is
ignored).

Importable API:

    stage_import(project_root, import_path, webroot_parent, run_dir=None) -> dict

CLI:

    import_content.py --project-root DIR --import PATH --webroot DIR
                      [--run-dir DIR] [--docker-gid GID]
"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _import_core as core  # noqa: E402

UPLOADS_NAME = core.UPLOADS_NAME
UPLOADS_MODE = core.UPLOADS_MODE

_non_negative_gid = core._non_negative_gid
_coerce_gid = core._coerce_gid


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


def _write_import_env(run_dir: Path, result: dict) -> None:
    core.write_import_env(
        run_dir,
        result["sourced_from"],
        result["kind"],
        result["entries"],
        imported_at=result["imported_at"],
    )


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
    gid = core._coerce_gid(docker_gid)
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise ValueError(f"project root is not a directory: {root}")
    raw_import = Path(import_path)
    if not raw_import.is_absolute():
        raw_import = root / raw_import
    kind = core.validate_source(raw_import, root)
    resolved = raw_import.resolve()
    sourced_from = resolved.relative_to(root).as_posix()
    if any(char in sourced_from for char in ("\r", "\n")):
        raise ValueError("refusing an import path containing a newline")

    webroot = _webroot_path(Path(webroot_parent))
    if webroot.exists() and not webroot.is_dir():
        raise ValueError(f"webroot is not a directory: {webroot}")
    webroot_abs = webroot.resolve() if webroot.exists() else webroot.absolute()
    parent_dir = webroot_abs.parent
    parent_dir.mkdir(parents=True, exist_ok=True)
    entries = core.stage(
        raw_import,
        webroot_abs,
        parent_dir,
        kind=kind,
        docker_gid=gid,
    )
    result = {
        "sourced_from": sourced_from,
        "kind": kind,
        "imported_at": core.now_iso(),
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
