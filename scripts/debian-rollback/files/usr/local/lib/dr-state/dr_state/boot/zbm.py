"""ZFSBootMenu's auto-discovered BE view and ESP installation."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path
from typing import Sequence

from .. import ids
from ..errors import BootConfigError, BootError, CapacityError, Refused, Unsupported
from ..lock import atomic_write
from ..metadata import write_esp_format
from ..paths import Paths
from ..storage import Storage
from ..storage.zfs import POOL, ROOT_DATASET
from . import BootTarget, Inspection, Selector, Violation

ZBM_EFI_SHA256 = "9910458dfe7fc2895214922e22b6ae2513cd0f5a43d4d3c5526eee26e69a2198"
ESP_RESERVE = 128 * 1024 * 1024
_LOCAL_SOURCES = frozenset({"local", "received"})
_LIMIT_PROPERTIES = ("quota", "reservation", "refquota", "refreservation")


class Filesystem:
    """Filesystem observations used by installation."""

    def statvfs(self, path: Path) -> os.statvfs_result:
        return os.statvfs(path)


class ZbmBoot:
    """Publish ZFS defaults through ``bootfs`` and leave menu discovery to ZBM."""

    name = "zfsbootmenu"
    supports_oneshot = False

    def __init__(
        self,
        paths: Paths,
        storage: Storage,
        runner: object,
        *,
        filesystem: Filesystem | None = None,
    ) -> None:
        self.paths = paths
        self.storage = storage
        self.runner = runner
        self.filesystem = filesystem or Filesystem()

    def _run(self, argv: list[str]) -> str:
        completed = self.runner.run(argv)
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise BootError(
                f"{' '.join(argv)} failed"
                + (f": {detail}" if detail else "")
            )
        return completed.stdout

    def _property(self, dataset: str, prop: str) -> tuple[str, str]:
        output = self._run(
            ["zfs", "get", "-H", "-p", "-o", "value,source", prop, dataset]
        )
        fields = output.rstrip("\n").split("\t")
        if len(fields) != 2:
            raise BootError(f"cannot read ZFS property {prop} on {dataset}")
        return fields[0], fields[1]

    def _marker_value(self) -> str | None:
        marker = self.paths.esp_marker
        try:
            status = os.lstat(marker)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise Refused(f"cannot inspect bootloader marker {marker}: {error}") from error
        if stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode):
            raise Refused(f"bootloader marker {marker} is not a regular file")
        try:
            return marker.read_text(encoding="utf-8").replace("\r", "").replace("\n", "")
        except (OSError, UnicodeError) as error:
            raise Refused(f"cannot read bootloader marker {marker}: {error}") from error

    def _prepare_publication(self) -> None:
        if not self.paths.esp.is_dir():
            raise Refused(f"ESP {self.paths.esp} is missing or not mounted; refusing to publish")
        marker = self._marker_value()
        if marker is None:
            raise Refused(
                f"bootloader marker {self.paths.esp_marker} is missing; "
                f"check that the ESP {self.paths.esp} is mounted, and run "
                "install-zfsbootmenu only if it is"
            )
        if marker != self.name:
            raise BootConfigError(
                f"bootloader marker {self.paths.esp_marker} names {marker!r}, "
                f"not {self.name!r}"
            )

    @staticmethod
    def _ensure_directory(path: Path) -> None:
        try:
            status = os.lstat(path)
        except FileNotFoundError:
            path.mkdir()
            return
        except OSError as error:
            raise BootError(f"cannot inspect ESP directory {path}: {error}") from error
        if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
            raise BootError(f"ESP path {path} is not a real directory")

    def _efi_digest(self, source: Path) -> tuple[str, int]:
        try:
            status = os.lstat(source)
            if stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode):
                raise BootError(f"ZFSBootMenu EFI source {source} is not a regular file")
            digest = hashlib.sha256()
            with source.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
            return digest.hexdigest(), status.st_size
        except BootError:
            raise
        except OSError as error:
            raise BootError(f"cannot read ZFSBootMenu EFI source {source}: {error}") from error

    @staticmethod
    def _copy_atomic(source: Path, destination: Path, expected_digest: str) -> None:
        try:
            status = os.lstat(destination)
        except FileNotFoundError:
            status = None
        except OSError as error:
            raise BootError(f"cannot inspect ESP file {destination}: {error}") from error
        if status is not None and (
            stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode)
        ):
            raise BootError(f"ESP file {destination} is not a regular file")

        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=".dr-state.tmp.", dir=destination.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(file_descriptor, "wb") as output, source.open("rb") as input_stream:
                copied_digest = hashlib.sha256()
                while chunk := input_stream.read(1024 * 1024):
                    output.write(chunk)
                    copied_digest.update(chunk)
                output.flush()
                os.fsync(output.fileno())
            if copied_digest.hexdigest() != expected_digest:
                raise BootError(f"ZFSBootMenu EFI source {source} changed while copying")
            os.chmod(temporary, 0o644)
            os.replace(temporary, destination)
        except BootError:
            temporary.unlink(missing_ok=True)
            raise
        except OSError as error:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise BootError(f"cannot install ZFSBootMenu at {destination}: {error}") from error

    def install(self) -> None:
        """Copy the pinned ZBM EFI to its primary, backup and fallback paths."""

        if not self.paths.esp.is_dir():
            raise Refused(f"ESP {self.paths.esp} is missing or not mounted")
        source = self.paths.zbm_efi_source
        digest, size = self._efi_digest(source)
        if digest != ZBM_EFI_SHA256:
            raise BootError(
                f"ZFSBootMenu EFI {source} has SHA-256 {digest}, "
                f"expected {ZBM_EFI_SHA256}"
            )
        try:
            space = self.filesystem.statvfs(self.paths.esp)
            free = int(space.f_bavail) * int(space.f_frsize)
        except OSError as error:
            raise BootError(f"cannot read free space on ESP {self.paths.esp}: {error}") from error
        required = size * 3 + ESP_RESERVE
        if free < required:
            raise CapacityError(
                f"ESP needs {required} free bytes for three ZFSBootMenu copies "
                f"and a {ESP_RESERVE}-byte reserve; it has {free}"
            )

        for directory in (
            self.paths.esp / "EFI",
            self.paths.esp_dir,
            self.paths.esp_zbm_dir,
            self.paths.esp / "EFI" / "BOOT",
        ):
            self._ensure_directory(directory)
        for destination in (
            self.paths.esp_zbm_efi,
            self.paths.esp_zbm_backup,
            self.paths.esp_shim,
        ):
            self._copy_atomic(source, destination, ZBM_EFI_SHA256)
        try:
            remaining = self.filesystem.statvfs(self.paths.esp)
            free_after = int(remaining.f_bavail) * int(remaining.f_frsize)
        except OSError as error:
            raise BootError(f"cannot recheck free space on ESP {self.paths.esp}: {error}") from error
        if free_after < ESP_RESERVE:
            raise CapacityError(
                f"ESP has {free_after} bytes free after ZFSBootMenu installation; "
                f"at least {ESP_RESERVE} bytes must remain"
            )
        atomic_write(self.paths.esp_marker, "zfsbootmenu\n", mode=0o644)
        write_esp_format(self.paths)

    def capacity(self, keep: Sequence[BootTarget]) -> None:
        _ = keep
        return None

    def payload(self, target: BootTarget) -> list[tuple[str, int]]:
        _ = target
        return []

    def publish(
        self,
        targets: Sequence[BootTarget],
        default: ids.StateId,
        *,
        clear_default_variable: bool = False,
    ) -> None:
        """Leave ZBM's menu discovery alone and update only pool ``bootfs``."""

        _ = clear_default_variable
        self._prepare_publication()
        target_names = tuple(target.state.name for target in targets)
        if default.name not in target_names:
            raise Refused(f"default {default.name} is not in the bootable ZFS BE set")
        if len(set(target_names)) != len(target_names):
            raise BootError("ZFSBootMenu target set repeats a state")
        target = next(item for item in targets if item.state == default)
        current = self.default(strict=False)
        if current is not None and current.state == default.name and current.raw == target.locator:
            return
        self._run(["zpool", "set", f"bootfs={target.locator}", POOL])

    def default(self, *, strict: bool) -> Selector | None:
        try:
            raw = self._run(
                ["zpool", "get", "-H", "-p", "-o", "value", "bootfs", POOL]
            ).strip()
        except BootError as error:
            if strict:
                raise BootConfigError(str(error)) from error
            return None
        if not raw or raw == "-":
            return None
        prefix = ROOT_DATASET + "/"
        leaf = raw.removeprefix(prefix) if raw.startswith(prefix) else ""
        parsed = ids.parse("@" + leaf) if leaf and "/" not in leaf else None
        live = {
            item.name
            for item in self.storage.list()
            if item.kind == "live" and ids.parse(item.name) is not None
        }
        if parsed is None or parsed.name not in live:
            if strict:
                raise BootConfigError(f"bootfs {raw!r} does not name an existing managed ZFS BE")
            return None
        return Selector(raw=raw, state=parsed.name, entry=None, known=True)

    def oneshot(self, *, strict: bool) -> None:
        _ = strict
        return None

    def set_oneshot(self, state: ids.StateId) -> None:
        _ = state
        raise Unsupported("zfsbootmenu does not support one-shot boots")

    def protected(self) -> frozenset[str]:
        selected = self.default(strict=True)
        if selected is None or selected.state is None:
            return frozenset()
        return frozenset({selected.state})

    def inspect(self) -> Inspection:
        """Report ZBM-discoverable BEs and their C12 invariants."""

        violations: list[Violation] = []
        published: set[str] = set()

        def violation(state: str, detail: str) -> None:
            violations.append(
                Violation(code="C12", severity="warning", subject=state, detail=detail)
            )

        with self.storage.session():
            for item in self.storage.list():
                parsed = ids.parse(item.name)
                if parsed is None or item.kind != "live":
                    continue
                dataset = self.storage.locator(parsed)
                canmount, canmount_source = self._property(dataset, "canmount")
                mountpoint, mountpoint_source = self._property(dataset, "mountpoint")
                commandline, commandline_source = self._property(
                    dataset, "org.zfsbootmenu:commandline"
                )
                active, _ = self._property(dataset, "org.zfsbootmenu:active")

                if canmount != "noauto" or canmount_source not in _LOCAL_SOURCES:
                    violation(
                        item.name,
                        f"canmount must be local or received noauto, got {canmount!r} ({canmount_source})",
                    )
                if mountpoint != "/" or mountpoint_source not in _LOCAL_SOURCES:
                    violation(
                        item.name,
                        f"mountpoint must be local or received /, got {mountpoint!r} ({mountpoint_source})",
                    )
                if commandline_source not in _LOCAL_SOURCES or commandline in {"", "-"}:
                    violation(
                        item.name,
                        "org.zfsbootmenu:commandline must be present and local or received",
                    )
                if any(argument.startswith("root=") for argument in commandline.split()):
                    violation(item.name, "org.zfsbootmenu:commandline must not contain root=")
                if active == "off":
                    violation(
                        item.name, "org.zfsbootmenu:active must not be off"
                    )
                for prop in _LIMIT_PROPERTIES:
                    value, _ = self._property(dataset, prop)
                    if value not in {"", "-", "none", "0"}:
                        violation(item.name, f"{prop} must be unset; got {value!r}")

                kernels = self.storage.kernels(item.name)
                if not kernels:
                    violation(item.name, "BE has no non-empty kernel/initrd pair in /boot")
                if mountpoint == "/" and active != "off" and kernels:
                    published.add(item.name)

        return Inspection(
            published=frozenset(published),
            stale_owned=(),
            violations=tuple(violations),
        )
