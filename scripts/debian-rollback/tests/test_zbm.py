"""ZFSBootMenu's auto-discovery and ESP installation contract."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import _support
from _zfs_support import ZfsModelRunner, put_boot
from dr_state import ids
from dr_state.boot import BootTarget, Violation
from dr_state.boot import zbm as zbm_module
from dr_state.boot.zbm import ZbmBoot
from dr_state.errors import Unsupported
from dr_state.storage import KernelPair
from dr_state.storage.zfs import ZfsStorage


def state(sequence: int, minute: int, slug: str) -> ids.StateId:
    value = ids.make(
        sequence,
        datetime(2026, 11, 24, 10, minute, tzinfo=UTC),
        slug,
    )
    if value is None:
        raise AssertionError("invalid fixture state")
    return value


def dataset(value: ids.StateId) -> str:
    return f"rpool/ROOT/{value.bare}"


class FixedSpace:
    def __init__(self, free: int) -> None:
        self.free = free

    def statvfs(self, path: Path) -> object:
        _ = path
        return SimpleNamespace(f_bavail=self.free, f_frsize=1)


class ZbmTest(_support.TemporaryRootTest):
    def setUp(self) -> None:
        super().setUp()
        self.paths.esp.mkdir(parents=True)
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("zfsbootmenu\n", encoding="utf-8")
        self.install = state(1, 15, "install")
        self.apt = state(2, 16, "apt")
        self.runner = ZfsModelRunner()
        self.runner.add_dataset(dataset(self.install))
        self.runner.add_dataset(
            dataset(self.apt),
            kernels={"6.12.117+deb13-amd64": (b"other-kernel", b"other-initrd")},
        )
        self.runner.root_target = str(self.root)
        self.runner.root_source = dataset(self.install)
        self.runner.bootfs = dataset(self.install)
        self.storage = ZfsStorage(self.paths, self.runner)
        self.boot = ZbmBoot(self.paths, self.storage, self.runner)
        self.kernel = KernelPair(
            version="6.12.117+deb13-amd64",
            vmlinuz=self.root / "vmlinuz",
            initrd=self.root / "initrd.img",
            fs_vmlinuz="/boot/vmlinuz-6.12.117+deb13-amd64",
            fs_initrd="/boot/initrd.img-6.12.117+deb13-amd64",
        )

    def target(self, value: ids.StateId) -> BootTarget:
        return BootTarget(
            state=value,
            title=f"Debian {value.name} (kernel {self.kernel.version})",
            kernel=self.kernel,
            root_args=f"root={dataset(value)}",
            locator=dataset(value),
        )

    def test_publish_changes_only_the_pool_bootfs_default(self) -> None:
        self.paths.esp_format_file.write_text("1\n", encoding="utf-8")
        before = {path.relative_to(self.paths.esp) for path in self.paths.esp.rglob("*") if path.is_file()}

        self.boot.publish((self.target(self.install), self.target(self.apt)), self.apt)

        after = {path.relative_to(self.paths.esp) for path in self.paths.esp.rglob("*") if path.is_file()}
        self.assertEqual(self.runner.bootfs, dataset(self.apt))
        self.assertEqual(after, before)
        self.assertEqual(self.paths.esp_format_file.read_text(encoding="utf-8"), "1\n")

    def test_default_protected_and_no_oneshot(self) -> None:
        selected = self.boot.default(strict=True)
        self.assertIsNotNone(selected)
        self.assertEqual(selected.state, self.install.name)
        self.assertEqual(selected.raw, dataset(self.install))
        self.assertEqual(self.boot.protected(), frozenset({self.install.name}))
        self.assertIsNone(self.boot.oneshot(strict=True))
        with self.assertRaises(Unsupported):
            self.boot.set_oneshot(self.apt)

    def test_inspect_reports_c12_property_and_kernel_violations(self) -> None:
        version = self.kernel.version
        put_boot(self.root, {version: (b"kernel", b"initrd")})
        self.runner.datasets[dataset(self.install)].kernels[version] = (b"kernel", b"initrd")
        valid = self.boot.inspect()
        self.assertEqual(valid.published, frozenset({self.install.name, self.apt.name}))
        self.assertFalse(valid.violations)

        self.runner.datasets[dataset(self.apt)].properties.update(
            {
                "canmount": ("noauto", "received"),
                "mountpoint": ("/", "received"),
                "org.zfsbootmenu:commandline": ("console=ttyS0,115200", "received"),
            }
        )
        self.assertFalse(self.boot.inspect().violations)

        self.runner.datasets[dataset(self.apt)].properties.update(
            {
                "canmount": ("auto", "local"),
                "mountpoint": ("/other", "local"),
                "org.zfsbootmenu:commandline": ("root=ZFS=pool/root", "local"),
                "org.zfsbootmenu:active": ("off", "local"),
                "quota": ("10G", "local"),
                "reservation": ("1G", "local"),
                "refquota": ("5G", "local"),
                "refreservation": ("512M", "local"),
            }
        )
        self.runner.datasets[dataset(self.apt)].kernels.clear()

        inspection = self.boot.inspect()
        self.assertTrue(all(isinstance(item, Violation) for item in inspection.violations))
        self.assertTrue(all(item.code == "C12" and item.severity == "warning" for item in inspection.violations))
        details = " ".join(item.detail for item in inspection.violations)
        for expected in (
            "canmount",
            "mountpoint",
            "commandline",
            "active",
            "quota",
            "reservation",
            "refquota",
            "refreservation",
            "kernel",
        ):
            self.assertIn(expected, details)

    def test_install_writes_marker_format_and_three_verified_copies(self) -> None:
        source = self.paths.absolute(
            "/usr/local/share/debian-rollback/"
            "zfsbootmenu-recovery-x86_64-v3.1.0-linux6.12.EFI"
        )
        source.parent.mkdir(parents=True)
        payload = b"verified ZFSBootMenu EFI fixture"
        source.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        reserve = 128 * 1024 * 1024
        self.boot = ZbmBoot(
            self.paths,
            self.storage,
            self.runner,
            filesystem=FixedSpace(reserve + len(payload) * 3),
        )

        with patch.object(zbm_module, "ZBM_EFI_SHA256", digest):
            self.boot.install()

        copies = (
            self.paths.esp / "EFI" / "ZBM" / "zfsbootmenu.EFI",
            self.paths.esp / "EFI" / "ZBM" / "zfsbootmenu.EFI.bak",
            self.paths.esp / "EFI" / "BOOT" / "BOOTX64.EFI",
        )
        self.assertEqual([path.read_bytes() for path in copies], [payload] * 3)
        self.assertEqual(self.paths.esp_marker.read_text(encoding="utf-8"), "zfsbootmenu\n")
        self.assertEqual(self.paths.esp_format_file.read_text(encoding="utf-8"), "1\n")


if __name__ == "__main__":
    import unittest

    unittest.main()
