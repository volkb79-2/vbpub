"""ZFS storage invariants at a stateful fake subprocess boundary."""

from __future__ import annotations

from datetime import UTC, datetime

import _support
from _zfs_support import ZfsModelRunner, put_boot
from dr_state import ids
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

    def test_list_reports_live_and_checkpoint_once_and_keeps_unmanaged(self) -> None:
        self.runner.add_dataset("rpool/ROOT/os-0001")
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

    def test_snapshot_records_parent_and_abandons_a_partial_snapshot(self) -> None:
        self.storage.snapshot(self.install, self.apt)
        created = f"{dataset(self.install)}@{self.apt.bare}"
        self.assertIn(created, self.runner.snapshots)
        self.assertEqual(
            self.runner.snapshots[created].properties["org.dr-state:parent"],
            (self.install.name, "local"),
        )

        self.runner.partial_snapshot_failure = True
        with self.assertRaises(StorageError):
            self.storage.snapshot(self.install, self.manual)
        self.assertNotIn(f"{dataset(self.install)}@{self.manual.bare}", self.runner.snapshots)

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
