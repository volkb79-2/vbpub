"""ZFS storage invariants at a stateful fake subprocess boundary."""

from __future__ import annotations

from datetime import UTC, datetime

import _support
from _zfs_support import ZfsModelRunner, put_boot
from dr_state import core, ids
from dr_state.boot.zbm import ZbmBoot
from dr_state.errors import Refused, StorageError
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


class ZfsStorageTest(_support.TemporaryRootTest):
    def setUp(self) -> None:
        super().setUp()
        (self.root / "run").mkdir()
        self.install = state(1, 15, "install")
        self.apt = state(2, 16, "apt")
        self.manual = state(3, 17, "manual-fix")
        self.runner = ZfsModelRunner()
        self.runner.root_target = str(self.root)
        self.runner.add_dataset(dataset(self.install))
        self.runner.root_source = dataset(self.install)
        self.storage = ZfsStorage(self.paths, self.runner)

    def test_core_detects_zfs_and_uses_its_control_directory(self) -> None:
        detected = core.detect_storage(self.paths, self.runner)
        self.assertIsInstance(detected, ZfsStorage)
        context = core.make_context(self.paths, runner=self.runner)
        self.assertEqual(context.paths.control_dir, detected.control_dir)
        self.assertFalse(self.paths.top.exists())
        core._ensure_top(context)

    def test_other_root_filesystems_still_raise_storage_error(self) -> None:
        self.runner.fstype = "ext4"
        with self.assertRaisesRegex(StorageError, "unsupported storage backend 'ext4'"):
            core.detect_storage(self.paths, self.runner)

    def test_zbm_marker_selects_the_boot_backend(self) -> None:
        self.paths.esp.mkdir(parents=True)
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("zfsbootmenu\n", encoding="utf-8")
        context = core.make_context(self.paths, runner=self.runner)
        self.assertIsInstance(core._require_boot(context), ZbmBoot)

    def test_core_publication_scopes_nonrunning_be_kernel_mounts(self) -> None:
        version = "6.12.117+deb13-amd64"
        kernels = {version: (b"kernel", b"initrd")}
        self.runner.datasets[dataset(self.install)].kernels = kernels
        self.runner.add_dataset(dataset(self.apt), kernels=kernels)
        self.runner.bootfs = dataset(self.apt)
        put_boot(self.root, kernels)
        self.paths.esp.mkdir(parents=True)
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("zfsbootmenu\n", encoding="utf-8")
        context = core.make_context(self.paths, runner=self.runner)

        core._publish(context)

        self.assertEqual(self.runner.bootfs, dataset(self.apt))
        self.assertEqual(self.runner.mounts, {})

    def test_set_default_names_and_promotes_a_running_unmanaged_zbm_clone(self) -> None:
        version = "6.12.117+deb13-amd64"
        kernels = {version: (b"kernel", b"initrd")}
        self.runner.datasets[dataset(self.install)].kernels = kernels
        checkpoint = self.runner.add_snapshot(
            dataset(self.install),
            self.apt.bare,
            properties={"org.dr-state:parent": self.install.name},
        )
        unmanaged = "rpool/ROOT/zbm-clone"
        self.runner.add_dataset(unmanaged, origin=checkpoint)
        self.runner.root_source = unmanaged
        self.runner.bootfs = dataset(self.install)
        put_boot(self.root, kernels)
        self.paths.esp.mkdir(parents=True)
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("zfsbootmenu\n", encoding="utf-8")
        context = core.make_context(self.paths, runner=self.runner)

        self.assertEqual(core.cmd_set_default(context, (self.apt.name,)), 0)

        self.assertNotIn(unmanaged, self.runner.datasets)
        self.assertEqual(self.runner.root_source, dataset(self.apt))
        self.assertEqual(self.runner.bootfs, dataset(self.apt))
        self.assertIn(f"{dataset(self.apt)}@{self.apt.bare}", self.runner.snapshots)
        self.assertEqual(self.runner.mounts, {})

    def test_set_default_refuses_a_missing_marker_before_renaming_storage(self) -> None:
        version = "6.12.117+deb13-amd64"
        self.runner.datasets[dataset(self.install)].kernels[version] = (b"kernel", b"initrd")
        checkpoint = self.runner.add_snapshot(dataset(self.install), self.apt.bare)
        unmanaged = "rpool/ROOT/zbm-clone"
        self.runner.add_dataset(unmanaged, origin=checkpoint)
        self.runner.root_source = unmanaged
        context = core.make_context(self.paths, runner=self.runner)

        with self.assertRaisesRegex(Refused, "install-zfsbootmenu"):
            core.cmd_set_default(context, (self.apt.name,))

        self.assertIn(unmanaged, self.runner.datasets)
        self.assertNotIn(dataset(self.apt), self.runner.datasets)

    def test_zfs_control_writes_require_the_control_dataset_mount(self) -> None:
        context = core.make_context(self.paths, runner=self.runner)
        self.runner.control_source = "rpool/ROOT/os-other"
        with self.assertRaisesRegex(Refused, "rpool/DR-META"):
            core._ensure_control(context)
        self.assertFalse(context.paths.control_dir.exists())

        self.runner.control_source = "rpool/DR-META"
        core._ensure_control(context)
        self.assertTrue(context.paths.metadata_dir.is_dir())

    def test_prune_skips_a_held_zfs_checkpoint_and_continues(self) -> None:
        version = "6.12.117+deb13-amd64"
        kernels = {version: (b"kernel", b"initrd")}
        self.runner.datasets[dataset(self.install)].kernels = kernels
        held = self.runner.add_snapshot(
            dataset(self.install), self.apt.bare, holds=("keep-before-upgrade",)
        )
        removable = self.runner.add_snapshot(dataset(self.install), self.manual.bare)
        put_boot(self.root, kernels)
        self.paths.esp.mkdir(parents=True)
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("zfsbootmenu\n", encoding="utf-8")
        context = core.make_context(self.paths, runner=self.runner)

        self.assertEqual(core.cmd_prune(context, ("--keep", "0")), 0)

        self.assertIn(held, self.runner.snapshots)
        self.assertNotIn(removable, self.runner.snapshots)

    def test_list_reports_live_and_checkpoint_once_and_keeps_unmanaged(self) -> None:
        self.runner.add_dataset("rpool/ROOT/os-0001")
        duplicate = state(4, 18, "duplicate")
        self.runner.add_dataset(dataset(duplicate))
        self.runner.add_snapshot(dataset(self.install), duplicate.bare)
        checkpoint = self.runner.add_snapshot(
            dataset(self.install),
            self.apt.bare,
            properties={"org.dr-state:parent": self.install.name},
        )
        self.runner.add_dataset(dataset(self.apt), origin=checkpoint)
        self.runner.add_snapshot(dataset(self.apt), self.apt.bare)
        self.runner.add_snapshot(dataset(self.install), self.manual.bare)

        listed = self.storage.list()
        by_name = {item.name: item for item in listed}

        self.assertEqual(len(by_name), len(listed))
        self.assertEqual(by_name[self.install.name].kind, "live")
        self.assertEqual(by_name[self.apt.name].kind, "live")
        self.assertEqual(by_name[self.manual.name].kind, "checkpoint")
        self.assertEqual(by_name["@os-0001"].kind, "live")
        self.assertNotIn(duplicate.name, by_name)
        self.assertEqual(by_name[duplicate.name + "~dataset"].kind, None)
        self.assertEqual(
            by_name[duplicate.name + "~duplicate-os-000001-20261124-101500Z-install"].kind,
            None,
        )

    def test_snapshot_records_parent_and_abandons_a_partial_snapshot(self) -> None:
        self.storage.snapshot(self.install, self.apt)
        created = f"{dataset(self.install)}@{self.apt.bare}"
        self.assertIn(created, self.runner.snapshots)
        self.assertEqual(
            self.runner.snapshots[created].properties["org.dr-state:parent"],
            (self.install.name, "local"),
        )

        with self.assertRaisesRegex(Refused, "already exists"):
            self.storage.snapshot(self.install, self.apt)
        self.assertIn(created, self.runner.snapshots)

        self.runner.partial_snapshot_failure = True
        with self.assertRaises(StorageError):
            self.storage.snapshot(self.install, self.manual)
        self.assertNotIn(f"{dataset(self.install)}@{self.manual.bare}", self.runner.snapshots)

    def test_snapshot_refuses_a_same_leaf_snapshot_under_an_unrelated_holder(self) -> None:
        existing = self.runner.add_snapshot(dataset(self.manual), self.apt.bare)

        with self.assertRaisesRegex(Refused, "already exists"):
            self.storage.snapshot(self.install, self.apt)

        self.assertIn(existing, self.runner.snapshots)
        self.assertNotIn(f"{dataset(self.install)}@{self.apt.bare}", self.runner.snapshots)

    def test_activate_clones_promotes_and_is_idempotent(self) -> None:
        self.runner.add_snapshot(
            dataset(self.install),
            self.apt.bare,
            properties={"org.dr-state:parent": self.install.name},
        )

        self.storage.activate(self.apt)
        activated = self.runner.datasets[dataset(self.apt)]
        self.assertEqual(activated.origin, "-")
        self.assertEqual(activated.properties["canmount"], ("noauto", "local"))
        self.assertEqual(activated.properties["mountpoint"], ("/", "local"))
        self.assertEqual(
            activated.properties["org.zfsbootmenu:commandline"],
            ("console=ttyS0,115200", "local"),
        )
        self.assertIn(f"{dataset(self.apt)}@{self.apt.bare}", self.runner.snapshots)
        self.assertEqual(self.storage.parent(self.apt), self.install)

        self.storage.activate(self.apt)
        self.assertEqual(
            [name for name in self.runner.datasets if name == dataset(self.apt)],
            [dataset(self.apt)],
        )
        self.assertEqual(
            len([name for name in self.runner.snapshots if name.endswith("@" + self.apt.bare)]),
            1,
        )

    def test_delete_refuses_clones_other_snapshots_and_children_by_name(self) -> None:
        checkpoint = self.runner.add_snapshot(dataset(self.install), self.apt.bare)
        self.runner.add_dataset("rpool/ROOT/recovery", origin=checkpoint)
        with self.assertRaisesRegex(Refused, "rpool/ROOT/recovery"):
            self.storage.delete(self.apt)

        del self.runner.datasets["rpool/ROOT/recovery"]
        self.runner.root_source = dataset(self.apt)
        self.runner.add_snapshot(dataset(self.install), "unexpected-snapshot")
        with self.assertRaisesRegex(Refused, "unexpected-snapshot"):
            self.storage.delete(self.install)

        del self.runner.snapshots[f"{dataset(self.install)}@unexpected-snapshot"]
        self.runner.add_dataset(dataset(self.install) + "/child")
        with self.assertRaisesRegex(Refused, "child"):
            self.storage.delete(self.install)

    def test_delete_refuses_held_checkpoints_and_names_the_hold(self) -> None:
        self.runner.add_snapshot(dataset(self.install), self.apt.bare, holds=("keep-before-upgrade",))

        with self.assertRaisesRegex(Refused, "keep-before-upgrade"):
            self.storage.delete(self.apt)

        del self.runner.snapshots[f"{dataset(self.install)}@{self.apt.bare}"]
        own_snapshot = self.runner.add_snapshot(
            dataset(self.install),
            self.install.bare,
            holds=("keep-install",),
        )
        self.runner.root_source = "rpool/ROOT/recovery"
        with self.assertRaisesRegex(Refused, "keep-install"):
            self.storage.delete(self.install)
        self.assertIn(own_snapshot, self.runner.snapshots)

    def test_delete_removes_a_live_be_and_its_unheld_same_leaf_snapshot(self) -> None:
        self.runner.add_snapshot(dataset(self.install), self.install.bare)
        self.runner.root_source = "rpool/ROOT/recovery"
        self.storage.delete(self.install)
        self.assertNotIn(dataset(self.install), self.runner.datasets)
        self.assertNotIn(f"{dataset(self.install)}@{self.install.bare}", self.runner.snapshots)

    def test_kernels_read_running_other_and_checkpoint_inside_session(self) -> None:
        kernels = {
            "6.12.117+deb13-amd64": (b"kernel", b"initrd"),
            "6.12.107+deb13-amd64": (b"", b"empty-kernel"),
        }
        self.runner.datasets[dataset(self.install)].kernels = kernels
        put_boot(self.root, kernels)
        running = self.storage.kernels(self.install.name)
        self.assertEqual([pair.version for pair in running], ["6.12.117+deb13-amd64"])
        self.assertEqual(running[0].fs_vmlinuz, "/boot/vmlinuz-6.12.117+deb13-amd64")

        self.runner.add_dataset(dataset(self.apt), kernels={
            "6.12.120+deb13-amd64": (b"other-kernel", b"other-initrd"),
        })
        with self.storage.session():
            other = self.storage.kernels(self.apt.name)
            self.assertTrue(other[0].vmlinuz.is_file())
            self.assertEqual(other[0].vmlinuz.read_bytes(), b"other-kernel")
        self.assertFalse(other[0].vmlinuz.exists())

        snapshot = self.runner.add_snapshot(dataset(self.install), self.manual.bare)
        put_boot(self.root / ".zfs" / "snapshot" / self.manual.bare, {
            "6.12.118+deb13-amd64": (b"checkpoint-kernel", b"checkpoint-initrd"),
        })
        with self.storage.session():
            checkpoint = self.storage.kernels(self.manual.name)
            self.assertEqual(checkpoint[0].vmlinuz.read_bytes(), b"checkpoint-kernel")
        self.assertIn(snapshot, self.runner.snapshots)

        other = state(4, 18, "other")
        other_checkpoint = self.runner.add_snapshot(dataset(self.apt), other.bare)
        with self.storage.session():
            mounted_checkpoint = self.storage.kernels(other.name)
            self.assertEqual(mounted_checkpoint[0].vmlinuz.read_bytes(), b"other-kernel")
        self.assertEqual(self.runner.mounts, {})
        self.assertIn(other_checkpoint, self.runner.snapshots)

    def test_parent_running_locator_root_args_space_and_control_dir(self) -> None:
        checkpoint = self.runner.add_snapshot(
            dataset(self.install),
            self.apt.bare,
            properties={"org.dr-state:parent": self.install.name},
        )
        self.assertEqual(self.storage.parent(self.apt), self.install)
        self.runner.add_dataset(dataset(self.manual), origin=checkpoint)
        self.assertEqual(self.storage.parent(self.manual), self.apt)

        self.paths.proc_cmdline.parent.mkdir(parents=True, exist_ok=True)
        self.paths.proc_cmdline.write_text(
            f"root=ZFS=stale {self.install.name}\n", encoding="utf-8"
        )
        self.runner.root_source = dataset(self.manual)
        self.assertEqual(self.storage.running(), self.manual.name)
        self.runner.root_source = "rpool/ROOT/renamed-by-zbm"
        self.assertEqual(self.storage.running(), "@renamed-by-zbm")

        self.assertEqual(self.storage.locator(self.install), dataset(self.install))
        self.assertEqual(self.storage.root_args(self.install), f"root={dataset(self.install)}")
        self.assertEqual(self.storage.space().free, self.runner.pool_free + self.runner.pool_freeing)
        self.assertEqual(
            self.storage.control_dir,
            self.paths.absolute("/var/lib/debian-rollback"),
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
