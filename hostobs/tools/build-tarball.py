#!/usr/bin/env python3
"""Build a source archive and Cargo.lock pin using only the Python standard library.

The archive's version comes from ``--version`` when it is given, otherwise from
``Version:`` in the METADATA of the one wheel the preceding build step wrote to
the same outdir. There is no environment, tag or fallback version source.
"""

from __future__ import annotations

import argparse
import fnmatch
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
import zipfile


_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[a-zA-Z0-9.+-]*)?\Z")
_REQUIRED = (
    "Cargo.toml",
    "Cargo.lock",
    "README.md",
    "CHANGES.md",
    "bins/probe",
    "crates",
    "deploy/systemd",
    "deploy/tmpfiles.d/hostobs.conf",
    "docs",
    "python/pyproject.toml",
    "python/hostobs_client",
)
_TREES = ("bins/probe", "crates", "deploy/systemd", "docs", "python/hostobs_client")
_FILES = (
    "Cargo.toml",
    "Cargo.lock",
    "README.md",
    "CHANGES.md",
    "deploy/tmpfiles.d/hostobs.conf",
    "python/pyproject.toml",
)


class Refusal(Exception):
    """A user-facing, single-line build refusal."""


_WHEEL_GLOB = "hostobs_client-*.whl"
_STALE_GLOBS = ("hostobs-v*.tar.gz", "hostobs-v*.tar.gz.sha256")


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise Refusal(message)


def _arguments(argv: list[str] | None) -> tuple[str | None, str]:
    parser = Parser(add_help=False)
    parser.add_argument("--version")
    parser.add_argument("--outdir")
    args = parser.parse_args(argv)
    version = (args.version or "").strip() or None
    if version is not None and not _VERSION.fullmatch(version):
        raise Refusal(f"version is not a valid hostobs version: {version!r}")
    if not args.outdir or not args.outdir.strip():
        raise Refusal("outdir is required: pass --outdir (project-relative or absolute)")
    return version, args.outdir


def _outdir(root: Path, raw: str) -> Path:
    """Resolve *raw* to a directory inside *root*, refusing escapes and symlinks.

    The lexical path is checked, not the resolved one: a symlinked component
    below the project root would redirect the writes outside it, so each
    component is probed without following it.
    """
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = root / candidate
    lexical = Path(os.path.normpath(str(candidate)))
    try:
        relative = lexical.relative_to(root)
    except ValueError as exc:
        raise Refusal(f"outdir must resolve inside the project root: {raw}") from exc
    probe = root
    for part in relative.parts:
        probe = probe / part
        if probe.is_symlink():
            raise Refusal(f"outdir must not traverse a symbolic link: {raw}")
    if probe.exists() and not probe.is_dir():
        raise Refusal(f"outdir is not a directory: {raw}")
    return probe


def _entries(outdir: Path, raw: str) -> list[str]:
    """Return the entry names of *outdir*; a directory that does not exist yet has none.

    An enumeration failure is a refusal, never an empty listing: an outdir this
    process cannot read is not an empty outdir, and neither the stale-output
    removal nor the wheel lookup may treat it as one.
    """
    if not outdir.exists():
        return []
    try:
        with os.scandir(outdir) as scan:
            return sorted(item.name for item in scan)
    except OSError as exc:
        raise Refusal(f"cannot enumerate the outdir {raw}: {exc}") from exc


def _wheel_names(entries: list[str]) -> list[str]:
    return [name for name in entries if fnmatch.fnmatchcase(name, _WHEEL_GLOB)]


def _stale_names(entries: list[str]) -> list[str]:
    return [
        name for name in entries
        if any(fnmatch.fnmatchcase(name, pattern) for pattern in _STALE_GLOBS)
    ]


def _version_from_wheel(outdir: Path, raw: str, names: list[str]) -> str | None:
    """Read the wheel's ``Version:`` METADATA field; None when no wheel is there.

    Exactly one wheel, one ``*.dist-info/METADATA`` member and one non-empty
    ``Version:`` header are required; each other state is a refusal that names
    the outdir, because the version is a file fact, not a guess.
    """
    if not names:
        return None
    if len(names) > 1:
        raise Refusal(
            f"more than one {_WHEEL_GLOB} in the outdir {raw}: {', '.join(names)}"
        )
    wheel = names[0]
    try:
        with zipfile.ZipFile(outdir / wheel) as archive:
            members = [
                member for member in archive.namelist()
                if member.endswith("/METADATA")
                and member[: -len("/METADATA")].endswith(".dist-info")
            ]
            if not members:
                raise Refusal(
                    f"{wheel} in the outdir {raw} has no *.dist-info/METADATA member"
                )
            metadata = archive.read(members[0]).decode("utf-8", "replace")
    except (
        OSError, EOFError, RuntimeError, NotImplementedError, ValueError,
        zipfile.BadZipFile,
    ) as exc:
        raise Refusal(f"cannot read {wheel} in the outdir {raw}: {exc}") from exc
    for line in metadata.splitlines():
        if not line.strip():
            break
        if line.startswith("Version:"):
            version = line[len("Version:"):].strip()
            if not version:
                raise Refusal(f"{wheel} in the outdir {raw} has an empty Version: field")
            return version
    raise Refusal(f"{wheel} in the outdir {raw} has no Version: field in its METADATA")


def _input_paths(root: Path) -> list[Path]:
    for relative in _REQUIRED:
        path = root / relative
        if not path.exists():
            raise Refusal(f"required input is missing: {relative}")
        if relative in _TREES and not path.is_dir():
            raise Refusal(f"required input is not a directory: {relative}")
    paths = {relative: root / relative for relative in _FILES}
    for tree in _TREES:
        for path in (root / tree).rglob("*"):
            if path.is_file() or path.is_symlink():
                paths[path.relative_to(root).as_posix()] = path
    return [paths[name] for name in sorted(paths)]


def _archive_info(path: Path, name: str, epoch: int | None) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    stat = path.lstat()
    info.size = stat.st_size if path.is_file() else 0
    info.mode = stat.st_mode & 0o777
    info.mtime = epoch if epoch is not None else int(stat.st_mtime)
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    if path.is_symlink():
        info.type = tarfile.SYMTYPE
        info.linkname = os.readlink(path)
        info.size = 0
    else:
        info.type = tarfile.REGTYPE
    return info


def _write_archive(path: Path, root: Path, version: str, inputs: list[Path], epoch: int | None) -> None:
    lock_hash = hashlib.sha256((root / "Cargo.lock").read_bytes()).hexdigest()
    pin = json.dumps(
        {"Cargo.lock": {"sha256": lock_hash}}, sort_keys=True, separators=(",", ":")
    ).encode("ascii") + b"\n"
    prefix = f"hostobs-v{version}"
    gzip_mtime = epoch if epoch is not None and epoch <= 0xFFFFFFFF else 0
    with path.open("wb") as raw:
        with gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", mtime=gzip_mtime, compresslevel=9,
        ) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for source in inputs:
                    relative = source.relative_to(root).as_posix()
                    info = _archive_info(source, f"{prefix}/{relative}", epoch)
                    if info.issym():
                        archive.addfile(info)
                    else:
                        with source.open("rb") as stream:
                            archive.addfile(info, stream)
                pin_info = tarfile.TarInfo(f"{prefix}/_pins.json")
                pin_info.size = len(pin)
                pin_info.mode = 0o644
                pin_info.mtime = epoch if epoch is not None else 0
                pin_info.uid = pin_info.gid = 0
                pin_info.uname = pin_info.gname = ""
                archive.addfile(pin_info, io.BytesIO(pin))


def main(argv: list[str] | None = None) -> int:
    try:
        given, raw_outdir = _arguments(argv)
        root = Path(__file__).resolve().parent.parent
        inputs = _input_paths(root)
        raw_epoch = os.environ.get("SOURCE_DATE_EPOCH")
        try:
            epoch = int(raw_epoch) if raw_epoch is not None else None
        except ValueError as exc:
            raise Refusal("SOURCE_DATE_EPOCH must be an integer") from exc
        if epoch is not None and epoch < 0:
            raise Refusal("SOURCE_DATE_EPOCH must not be negative")

        dist = _outdir(root, raw_outdir)
        dist.mkdir(parents=True, exist_ok=True)
        entries = _entries(dist, raw_outdir)
        wheels = _wheel_names(entries)
        from_wheel = _version_from_wheel(dist, raw_outdir, wheels)
        if from_wheel is not None and not _VERSION.fullmatch(from_wheel):
            # The derived value names the archive, so it is validated exactly like
            # an explicit --version: an arbitrary METADATA string must not become
            # a path or an artifact name no hostobs version can carry.
            raise Refusal(
                f"the wheel in the outdir {raw_outdir} carries a version that is not a "
                f"valid hostobs version: {from_wheel!r}"
            )
        if given is not None and from_wheel is not None and given != from_wheel:
            raise Refusal(
                f"--version {given} disagrees with the wheel in the outdir {raw_outdir}, "
                f"which says {from_wheel}"
            )
        version = given if given is not None else from_wheel
        if version is None:
            raise Refusal(
                f"no {_WHEEL_GLOB} in the outdir {raw_outdir} to read the version from; "
                "pass --version"
            )
        name = f"hostobs-v{version}.tar.gz"
        target = dist / name
        if target.is_symlink():
            raise Refusal(f"output is a symbolic link: {name}")
        for stale in _stale_names(entries):
            (dist / stale).unlink()
            print(f"removed stale {dist.relative_to(root).as_posix()}/{stale}")
        with tempfile.TemporaryDirectory(prefix=".hostobs-tarball-", dir=dist) as temporary:
            staged = Path(temporary) / name
            _write_archive(staged, root, version, inputs, epoch)
            digest = hashlib.sha256(staged.read_bytes()).hexdigest()
            staged_hash = Path(temporary) / f"{name}.sha256"
            staged_hash.write_text(f"{digest}  {name}\n", encoding="ascii")
            staged.replace(target)
            staged_hash.replace(dist / f"{name}.sha256")
        print(f"built {dist.relative_to(root).as_posix()}/{name} and "
              f"{dist.relative_to(root).as_posix()}/{name}.sha256")
        return 0
    except (OSError, Refusal, tarfile.TarError, zipfile.BadZipFile) as exc:
        reason = str(exc).replace("\n", " ").strip()
        print(f"build-tarball: {reason or type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
