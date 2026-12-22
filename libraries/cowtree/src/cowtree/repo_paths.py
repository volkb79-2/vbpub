"""One repo-root config (``cowtree.toml``) for the shared paths of a repository, and the resolver for it.

Scripts and tests never hardcode where ISOs, base images or VM state live: they ask ``RepoPaths.resolve(name)``
(or the ``cowtree path NAME`` command). The config names each path, gives its plain location inside the checkout
and, optionally, a location below ``$MDT_COW_ROOT/<repo>/`` (``repo`` is a top-level key of the config) where the same folder lives as a btrfs
subvolume. The checkout itself stays where it is; only the selected folders are CoW subvolumes.

This module knows no VM or Docker concept: names such as ``iso`` exist only in the repository's own config file.
It is stdlib-only (Python >= 3.11 for ``tomllib``). ``resolve`` performs no write at all: it reads the environment,
``stat`` and ``/proc/self/mountinfo`` only, so it is cheap and works for any uid. ``provision`` creates directories
and the subvolume and sets its property, and it uses ``cowtree.detect.detect``, which may create the area's own
``.cowtree`` metadata and runs a capability probe.
"""
from __future__ import annotations

import errno
import os
import re
import shlex
import stat
import subprocess
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .backends import LinuxOps, Ops
from .detect import ENV_MODE, ENV_ROOT, _read_mountinfo, detect
from .errors import BackendFailed, InspectionFailed, PathRefused, RepoPathsInvalid, RootInvalid, UsageError, _os_error_text
from .paths import mount_fstype, normalized_absolute

CONFIG_NAME = "cowtree.toml"
#: The name before the rename. Never read: a repository that still holds only this file is refused with a migration hint.
LEGACY_CONFIG_NAME = "vm-lab.toml"
SCHEMA = 1
PLACEHOLDER = "{project}"
#: Name of the directory cowtree itself keeps in every area root; a repository must not claim it.
RESERVED_REPO_NAMES = frozenset({"shared"})
_TOP_KEYS = frozenset({"schema", "repo", "paths"})
_ENTRY_KEYS = frozenset({"repo", "cow", "compression"})
#: Only the two portable values: a level in the per-subvolume property is not guaranteed across btrfs versions and
#: cannot be read back uniformly.
COMPRESSIONS = ("none", "zstd")
_BRACES = re.compile(r"[{}]")
_BAD_SEGMENTS = ("", ".", "..")
_SUBVOLUME_INODE = 256
#: The errno values an inspection may return that do prove the path is absent: no such entry, or a non-directory
#: component above it. Every other OS error (EACCES, ESTALE, EIO, ENOMEM ...) proves nothing about existence.
_ABSENT_ERRNOS = frozenset({errno.ENOENT, errno.ENOTDIR})

Capture = Callable[[Sequence[str]], tuple[int, str]]


@dataclass(frozen=True)
class PathEntry:
    """One named path. ``cow`` is None for a path that is never CoW; ``compression`` None leaves the default."""

    name: str
    repo: str
    cow: str | None
    compression: str | None


@dataclass(frozen=True)
class Resolved:
    """The answer for one name: ``mode`` is ``cow`` (the subvolume under the CoW area) or ``plain`` (in the repo)."""

    path: Path
    mode: str
    name: str
    project: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {"name": self.name, "project": self.project, "path": str(self.path), "mode": self.mode}


def _capture(argv: Sequence[str]) -> tuple[int, str]:
    """The default command runner: the exit status and the combined stdout and stderr."""
    try:
        done = subprocess.run(
            list(argv), check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
        )
    except OSError as exc:
        raise BackendFailed("btrfs", exc.errno, None, f"cannot run {argv[0]!r}: {exc}") from exc
    return done.returncode, done.stdout


def _is_subvolume(path: str) -> bool:
    return os.lstat(path).st_ino == _SUBVOLUME_INODE


@dataclass(frozen=True)
class Btrfs:
    """The injectable boundary of provisioning: run a command, and tell a subvolume from a plain directory."""

    run: Capture = _capture
    is_subvolume: Callable[[str], bool] = _is_subvolume


def _check_relative(value: object, label: str) -> None:
    if not isinstance(value, str) or not value:
        raise RepoPathsInvalid(f"{label} must be a non-empty string")
    if value.startswith("/"):
        raise RepoPathsInvalid(f"{label} must be relative, not absolute: {value!r}")
    if any(part in _BAD_SEGMENTS for part in value.split("/")):
        raise RepoPathsInvalid(f"{label} must not contain empty, '.' or '..' segments: {value!r}")
    if _BRACES.search(value.replace(PLACEHOLDER, "")):
        raise RepoPathsInvalid(f"{label} may only use the {PLACEHOLDER} placeholder: {value!r}")


def _parse_entry(name: str, table: object) -> PathEntry:
    if not name:
        raise RepoPathsInvalid("a path name must not be empty")
    label = f"paths.{name}"
    if not isinstance(table, dict):
        raise RepoPathsInvalid(f"{label} must be a table")
    unknown = sorted(set(table) - _ENTRY_KEYS)
    if unknown:
        raise RepoPathsInvalid(f"{label} has unknown keys: {', '.join(unknown)}")
    _check_relative(table.get("repo"), f"{label}.repo")
    if "cow" in table:
        _check_relative(table["cow"], f"{label}.cow")
    compression = table.get("compression")
    if "compression" in table and compression not in COMPRESSIONS:
        raise RepoPathsInvalid(f"{label}.compression must be none or zstd: {compression!r}")
    cow = table.get("cow")
    if cow is not None and (PLACEHOLDER in table["repo"]) != (PLACEHOLDER in cow):
        raise RepoPathsInvalid(f"{label}: {PLACEHOLDER} must appear in both repo and cow or in neither")
    return PathEntry(name, table["repo"], cow, compression)


def _check_repo_name(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or "/" in value
        or "\\" in value
        or value.startswith(".")
        or value in RESERVED_REPO_NAMES
    ):
        raise RepoPathsInvalid(
            "top-level repo must be one directory name (no '/', no leading dot, not "
            f"{', '.join(sorted(RESERVED_REPO_NAMES))}), not {value!r}"
        )
    return value


def parse_repo_paths(text: str, source: str = CONFIG_NAME) -> tuple[str, dict[str, PathEntry]]:
    """Parse and validate the config text into ``(repo, entries)``; ``repo`` is the top-level key naming the
    repository's folder below the CoW area. Every refusal is a ``RepoPathsInvalid`` naming *source*."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RepoPathsInvalid(f"{source}: invalid TOML: {exc}") from exc
    try:
        unknown = sorted(set(data) - _TOP_KEYS)
        if unknown:
            raise RepoPathsInvalid(f"unknown top-level keys: {', '.join(unknown)}")
        schema = data.get("schema")
        if type(schema) is not int or schema != SCHEMA:
            raise RepoPathsInvalid(f"schema must be {SCHEMA}, not {schema!r}")
        repo = _check_repo_name(data.get("repo"))
        paths = data.get("paths")
        if not isinstance(paths, dict):
            raise RepoPathsInvalid("paths must be a table of named paths")
        return repo, {name: _parse_entry(name, table) for name, table in paths.items()}
    except RepoPathsInvalid as exc:
        raise RepoPathsInvalid(f"{source}: {exc}") from exc


def find_repo_root(start: str | os.PathLike[str]) -> Path:
    """The nearest directory at or above *start* that holds ``cowtree.toml``. *start* is always explicit:
    this never looks at the current directory by itself. A directory holding only the old name is refused (a
    migration hint, no fallback to the old file)."""
    here = Path(os.path.abspath(start))
    if not here.is_dir():
        here = here.parent
    for candidate in (here, *here.parents):
        if (candidate / CONFIG_NAME).is_file():
            return candidate
        _refuse_legacy_name(candidate)
    raise UsageError(f"no {CONFIG_NAME} at or above {str(here)!r}")


def _refuse_legacy_name(directory: Path) -> None:
    """Refuse a directory that still holds the pre-rename config and no ``cowtree.toml``."""
    if (directory / LEGACY_CONFIG_NAME).is_file() and not (directory / CONFIG_NAME).exists():
        raise UsageError(
            f"{str(directory / LEGACY_CONFIG_NAME)!r} was renamed to {CONFIG_NAME}: "
            f"git mv {LEGACY_CONFIG_NAME} {CONFIG_NAME}"
        )


def load_repo_paths(repo_root: str | os.PathLike[str]) -> RepoPaths:
    """Load ``<repo_root>/cowtree.toml``. The CoW mirror folder is the file's own ``repo`` key, never derived from
    the directory name, so a worktree resolves to the same CoW folders as the main checkout."""
    root = Path(os.path.abspath(repo_root))
    config = root / CONFIG_NAME
    _refuse_legacy_name(root)
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise UsageError(f"cannot read {str(config)!r}: {exc}") from exc
    repo, entries = parse_repo_paths(text, str(config))
    return RepoPaths(root, repo, entries)


def _check_project(project: object) -> None:
    if (
        not isinstance(project, str)
        or project.startswith("/")
        or any(part in _BAD_SEGMENTS for part in project.split("/"))
    ):
        raise UsageError(f"project must be a relative directory without '..', '.' or empty segments: {project!r}")


def _property_value(output: str) -> str:
    for line in output.splitlines():
        if line.startswith("compression="):
            return line[len("compression="):].strip()
    return ""


def _provision_command(name: str, project: str | None) -> str:
    project_arg = "" if project is None else f" --project {shlex.quote(project)}"
    return f"repo-path {shlex.quote(name)}{project_arg} --provision"


def _same_compression(current: str, wanted: str) -> bool:
    return current.replace("none", "") == wanted.replace("none", "")


def _fs_type(root: str, ops: Ops) -> str:
    """The filesystem type of *root* from mountinfo (read-only; the injectable boundary of ``resolve``)."""
    return mount_fstype(os.path.realpath(root), _read_mountinfo(ops))


def _configured_root(cow: str | None, environ: Mapping[str, str] | None) -> str | None:
    """The set, non-empty ``MDT_COW_ROOT``, or None (plain) when the entry has no ``cow``, the mode is off, or the
    variable is unset or empty. An invalid ``COWTREE_MODE`` raises ``RootInvalid`` for every entry that has a
    ``cow``, the same in ``resolve`` and ``provision``."""
    if cow is None:
        return None
    env = os.environ if environ is None else environ
    mode = env.get(ENV_MODE, "auto")
    if mode not in {"auto", "off"}:
        raise RootInvalid(f"COWTREE_MODE must be 'auto' or 'off', not {mode!r}")
    root = env.get(ENV_ROOT, "")
    return None if mode == "off" or not root else root


def _is_directory(path: str | os.PathLike[str], *, what: str, root: str) -> bool:
    """True for an existing directory. A confirmed absence (``ENOENT``/``ENOTDIR``) is False; any other OS error while
    looking (EACCES for another uid, ESTALE, EIO) raises ``InspectionFailed``, because it does not prove the target is
    missing and the plain answer would send the caller's data into the checkout instead of the configured folder."""
    try:
        return stat.S_ISDIR(os.stat(path).st_mode)
    except OSError as exc:
        if exc.errno in _ABSENT_ERRNOS:
            return False
        raise InspectionFailed(what, os.fspath(path), exc, root=root) from exc


def _readonly_area_root(cow: str | None, environ: Mapping[str, str] | None, ops: Ops | None) -> str | None:
    """The CoW area root for a plain lookup, using no write. None (plain) when the entry has no ``cow``, the mode
    is off, or ``MDT_COW_ROOT`` is unset or empty. Any other set value must be an absolute, symlink-free, existing
    directory on btrfs, exactly as ``detect()`` requires: a relative path, a symlink, a missing directory or another
    filesystem type raises ``RootInvalid`` (a silent plain answer would hide a mis-mount), and an OS error that does
    not prove it is missing (``EACCES`` for another uid, ``ESTALE``, ``EIO`` ...) raises ``InspectionFailed`` naming
    ``MDT_COW_ROOT`` and the root: an inspection failure is not a plain host."""
    root = _configured_root(cow, environ)
    if root is None:
        return None
    if not normalized_absolute(root):
        raise RootInvalid("MDT_COW_ROOT must be an absolute, normalized path without NUL")
    if os.path.realpath(root) != root:
        raise RootInvalid(f"MDT_COW_ROOT must not contain symlinks: {root!r}")
    operations = ops or LinuxOps()
    try:
        is_directory = stat.S_ISDIR(operations.stat(root).st_mode)
    except OSError as exc:
        if exc.errno not in _ABSENT_ERRNOS:
            raise InspectionFailed("MDT_COW_ROOT", root, exc) from exc
        raise RootInvalid(f"MDT_COW_ROOT is not an existing directory: {root!r}") from None
    if not is_directory:
        raise RootInvalid(f"MDT_COW_ROOT is not an existing directory: {root!r}")
    fs_type = _fs_type(root, operations)
    if fs_type != "btrfs":
        raise RootInvalid(f"MDT_COW_ROOT {root!r} is on filesystem {fs_type!r}, not btrfs; unset it or fix the mount")
    return root


def _checked(tools: Btrfs, argv: Sequence[str], path: Path) -> str:
    status, output = tools.run(argv)
    if status != 0:
        raise BackendFailed("btrfs", None, str(path), f"{' '.join(argv)} exited {status}: {output.strip()}")
    return output


@dataclass(frozen=True)
class RepoPaths:
    """The loaded config of one repository: ``root`` (this checkout or worktree, where the plain paths live),
    ``repo`` (the config's CoW folder name, shared by every checkout of the repository), the entries."""

    root: Path
    repo: str
    entries: Mapping[str, PathEntry]

    def _expand(self, name: str, project: str | None) -> tuple[PathEntry, str, str | None]:
        entry = self.entries.get(name)
        if entry is None:
            raise UsageError(f"unknown path name {name!r}; defined: {', '.join(sorted(self.entries))}")
        if project is not None:
            _check_project(project)
        if PLACEHOLDER not in entry.repo:
            return entry, entry.repo, entry.cow
        if project is None:
            raise UsageError(f"path {name!r} is per project: pass the project directory")
        cow = None if entry.cow is None else entry.cow.replace(PLACEHOLDER, project)
        return entry, entry.repo.replace(PLACEHOLDER, project), cow

    def _provision_area_root(
        self, cow: str | None, environ: Mapping[str, str] | None, ops: Ops | None
    ) -> str | None:
        """The validated btrfs area root for provisioning (``detect()``, which may write ``.cowtree`` and probes),
        or None when this entry never uses one or ``MDT_COW_ROOT`` is unset or empty. A broken area, and a set root
        on a filesystem other than btrfs, raise ``RootInvalid``."""
        if _configured_root(cow, environ) is None:
            return None
        area = detect(environ=environ, ops=ops)
        assert area is not None  # a set root and a mode other than off always give an area or raise
        if area.caps.backend != "btrfs":
            raise RootInvalid(
                f"MDT_COW_ROOT {area.root!r} is on filesystem {area.caps.fs_type!r}, not btrfs; unset it or fix the mount"
            )
        return area.root

    def resolve(
        self,
        name: str,
        *,
        project: str | None = None,
        environ: Mapping[str, str] | None = None,
        ops: Ops | None = None,
    ) -> Resolved:
        """``cow`` mode only when the entry has ``cow``, ``MDT_COW_ROOT`` names a valid btrfs CoW area and
        ``<area>/<repo>/<cow>`` (``repo`` from the config, the same for every worktree) is a btrfs subvolume; a
        confirmed absent target is the plain path inside this checkout or worktree. An existing directory that is not
        a subvolume raises ``PathRefused`` because silently using it would claim CoW without CoW semantics, and an OS
        error that does not prove absence raises ``InspectionFailed`` (naming the target, the configured root and the
        OS error) because "could not look" is not "no CoW configured". Performs no write at all (no ``detect()``): it
        checks that ``MDT_COW_ROOT`` is an absolute, symlink-free, existing directory whose filesystem is btrfs. A set
        ``MDT_COW_ROOT`` that fails that raises ``RootInvalid``; an inspection failure on the root or on the target is
        ``InspectionFailed``."""
        _entry, repo, cow = self._expand(name, project)
        area_root = _readonly_area_root(cow, environ, ops)
        if area_root is not None and cow is not None:
            target = Path(area_root) / self.repo / cow
            what = f"the CoW target for {name!r}"
            if _is_directory(target, what=what, root=area_root):
                try:
                    subvolume = _is_subvolume(target)
                except OSError as exc:
                    if exc.errno not in _ABSENT_ERRNOS:
                        raise InspectionFailed(
                            f"the btrfs subvolume inode of {name!r}", str(target), exc, root=area_root
                        ) from exc
                else:
                    if not subvolume:
                        raise PathRefused(
                            f"{name}: {str(target)!r} is an existing plain directory, not a btrfs subvolume; "
                            f"run {_provision_command(name, project)} once the directory is empty or moved away"
                        )
                    return Resolved(target, "cow", name, project)
                # The target vanished between the directory read and the inode read: it is absent now.
        return Resolved(self.root / repo, "plain", name, project)

    def survey_cow_paths(
        self,
        *,
        project: str | None = None,
        environ: Mapping[str, str] | None = None,
        ops: Ops | None = None,
    ) -> dict[str, object]:
        """Report every declared CoW target without writes; a plain target is an explicit hazard.

        This report requires an active CoW root. Each row's status is ``cow``, ``missing`` (confirmed absent: the
        plain-path state ``resolve`` answers for the same target), ``plain`` (an existing target that is not a btrfs
        subvolume) or ``unreadable``; an unreadable row carries an ``error`` naming the OS error, and the report carries
        ``root_error`` when the root itself could not be inspected. Inspection failures are never reported as
        ``missing``, agreeing with ``resolve``, which raises ``InspectionFailed`` for the same failure instead of
        answering plain. Per-project entries require the caller's project.
        """
        names = sorted(name for name, entry in self.entries.items() if entry.cow is not None)
        if not names:
            return {"entries": [], "plain_hazards": 0}

        configured_root = _configured_root(self.entries[names[0]].cow, environ)
        if configured_root is None:
            raise UsageError("repo-path survey requires COWTREE_MODE=auto and a non-empty MDT_COW_ROOT")
        root_error = None
        try:
            area_root = _readonly_area_root(self.entries[names[0]].cow, environ, ops)
        except InspectionFailed as exc:
            # A report lists every target; name the root's failure instead of letting it read as "no CoW area".
            root_error = str(exc)
            area_root = None
        if area_root is None:
            area_root = configured_root
        rows: list[dict[str, str]] = []
        for name in names:
            _entry, _repo, cow = self._expand(name, project)
            assert cow is not None
            target = Path(area_root) / self.repo / cow
            row = {"name": name, "path": str(target)}
            try:
                info = os.lstat(target)
            except OSError as exc:
                if exc.errno in _ABSENT_ERRNOS:
                    row["status"] = "missing"
                else:
                    row["status"] = "unreadable"
                    row["error"] = _os_error_text(exc)
            else:
                row["status"] = "cow" if stat.S_ISDIR(info.st_mode) and info.st_ino == _SUBVOLUME_INODE else "plain"
            rows.append(row)
        report: dict[str, object] = {
            "entries": rows,
            "plain_hazards": sum(row["status"] == "plain" for row in rows),
        }
        if root_error is not None:
            report["root_error"] = root_error
        return report

    def provision(
        self,
        name: str,
        *,
        project: str | None = None,
        environ: Mapping[str, str] | None = None,
        ops: Ops | None = None,
        btrfs: Btrfs | None = None,
    ) -> Resolved:
        """Create the CoW subvolume of *name* when a valid btrfs area exists and the entry has ``cow``
        (parents as plain directories, then ``btrfs subvolume create``, then the compression property); idempotent.
        An existing plain directory at the CoW location is refused. Without a usable area nothing is created
        and the plain result is returned. The plain repo location is never touched. Unlike ``resolve`` this writes:
        it creates directories and the subvolume, sets the property, and ``detect()`` may create ``.cowtree``."""
        entry, repo, cow = self._expand(name, project)
        area_root = self._provision_area_root(cow, environ, ops)
        if area_root is None or cow is None:
            return Resolved(self.root / repo, "plain", name, project)
        tools = btrfs or Btrfs()
        target = Path(area_root) / self.repo / cow
        wanted = entry.compression
        if os.path.lexists(target):
            if not tools.is_subvolume(str(target)):
                if os.path.isdir(target):
                    try:
                        with os.scandir(target) as children:
                            has_children = next(children, None) is not None
                    except OSError:
                        remedy = "contents could not be inspected; inspect and move any data before provisioning"
                    else:
                        if has_children:
                            remedy = f"contains files or directories; move them, then run {_provision_command(name, project)}"
                        else:
                            remedy = f"is empty; remove it with rmdir, then run {_provision_command(name, project)}"
                    raise PathRefused(
                        f"{name}: {str(target)!r} is an existing plain directory, not a subvolume; {remedy}"
                    )
                raise PathRefused(f"{name}: {str(target)!r} already exists and is not a subvolume; move it away first")
            current = _property_value(_checked(tools, ["btrfs", "property", "get", str(target), "compression"], target))
        else:
            try:
                os.makedirs(target.parent, exist_ok=True)
            except (OSError, ValueError) as exc:
                raise BackendFailed("makedirs", getattr(exc, "errno", None), str(target.parent), str(exc)) from exc
            _checked(tools, ["btrfs", "subvolume", "create", str(target)], target)
            current = None
        if wanted is not None and (current is None or not _same_compression(current, wanted)):
            _checked(tools, ["btrfs", "property", "set", str(target), "compression", wanted], target)
        return Resolved(target, "cow", name, project)
