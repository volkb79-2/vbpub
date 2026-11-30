"""Mount preconditions at the injected filesystem boundary, plus verb entries.

No test mounts anything and none needs root: the device identity and the ``mount``
command are injected, and the tree is a temporary directory. The verb tests drive
the real ``core``/``storage`` code, so the VM failure of 2026-11-29 is reproduced
without a privileged operation: while ``/.top`` is unmounted it holds no state at
all, and mounting it is what makes the installed subvolume visible.
"""

from __future__ import annotations

import io
import unittest
from datetime import UTC, datetime
from pathlib import Path

import _support
from dr_state import ids, metadata
from dr_state.core import Completed, Context, execute, make_context, mount_boundary
from dr_state.errors import Refused, StorageError, exit_code
from dr_state.mounts import AssembledMounts, SystemMounts, boundary_for
from dr_state.paths import Paths
from dr_state.storage.btrfs import BtrfsStorage

INSTALL = "@os-000001-20261129-071029Z-install"
STAMP = "20261129071029"
KERNEL = "6.12.117+deb13-amd64"
LIVE_KERNEL = "6.12.107+deb13-amd64\n"   # the Live ISO's kernel, as /proc/sys/kernel/osrelease reports in a chroot
FSTAB = "UUID=11111111-2222-3333-4444-555555555555 / btrfs defaults 0 0\n"
SHARED_DEVICE = 100
OWN_DEVICE = 101


class DeviceMap:
    """The device number per path: a mount point is a path with its own device."""

    def __init__(self) -> None:
        self.own: set[Path] = set()

    def __call__(self, path: Path) -> int:
        return OWN_DEVICE if path in self.own else SHARED_DEVICE


class MountingRunner:
    """The production subprocess boundary, with ``mount`` answered by a fake."""

    def __init__(
        self,
        devices: DeviceMap,
        *,
        mount_status: int = 0,
        leaves_unmounted: bool = False,
        on_mount: object | None = None,
    ) -> None:
        self.devices = devices
        self.mount_status = mount_status
        self.leaves_unmounted = leaves_unmounted
        self.on_mount = on_mount
        self.mounts: list[Path] = []
        self.packages = "apt\t3.0\n"
        self.environment = ""

    def run(self, argv: list[str], *, input: str | None = None) -> Completed:
        _ = input
        if argv[0] == "dpkg-query":
            return Completed(0, self.packages, "")
        if argv[0] == "grub-editenv":
            operation = argv[2]
            if operation == "create":
                self.environment = ""
                return Completed(0, "", "")
            if operation == "list":
                return Completed(0, self.environment, "")
            if operation == "set":
                key, _, value = argv[3].partition("=")
                self.environment = f"{key}={value}\n"
                return Completed(0, "", "")
        if argv[0] == "mount" and len(argv) == 2:
            path = Path(argv[1])
            self.mounts.append(path)
            if self.mount_status != 0:
                return Completed(self.mount_status, "", "mount: simulated failure")
            if not self.leaves_unmounted:
                self.devices.own.add(path)
                if self.on_mount is not None:
                    self.on_mount(path)
            return Completed(0, "", "")
        return Completed(64, "", f"unsupported fake program: {argv}")


def add_state(root: Path) -> Path:
    boot = root / INSTALL / "boot"
    boot.mkdir(parents=True)
    (boot / f"vmlinuz-{KERNEL}").write_text("kernel\n", encoding="utf-8")
    (boot / f"initrd.img-{KERNEL}").write_text("initrd\n", encoding="utf-8")
    return boot.parent


class MountBoundaryTest(_support.TemporaryRootTest):
    def setUp(self) -> None:
        super().setUp()
        self.paths.top.mkdir()
        self.paths.esp.mkdir(parents=True)
        self.devices = DeviceMap()
        self.runner = MountingRunner(self.devices)

    def boundary(
        self,
        *,
        runner: MountingRunner | None = None,
        device: object | None = None,
    ) -> SystemMounts:
        return SystemMounts(
            runner or self.runner,
            device=device or self.devices,
        )

    def test_an_unmounted_top_level_is_mounted(self) -> None:
        self.assertEqual(self.runner.mounts, [])
        self.boundary().ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [self.paths.top])
        self.assertIn(self.paths.top, self.devices.own)

    def test_an_already_mounted_top_level_is_not_mounted_again(self) -> None:
        self.devices.own.add(self.paths.top)
        boundary = self.boundary()
        boundary.ensure_top(self.paths)
        boundary.ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [])

    def test_a_refused_mount_names_the_path_and_changes_nothing(self) -> None:
        runner = MountingRunner(self.devices, mount_status=32)
        with self.assertRaises(StorageError) as raised:
            self.boundary(runner=runner).ensure_top(self.paths)
        message = str(raised.exception)
        self.assertIn(str(self.paths.top), message)
        self.assertIn("simulated failure", message)
        self.assertEqual(exit_code(raised.exception), 1)
        self.assertEqual(list(self.paths.top.iterdir()), [])

    def test_an_ineffective_mount_is_refused(self) -> None:
        runner = MountingRunner(self.devices, leaves_unmounted=True)
        with self.assertRaisesRegex(StorageError, "still not a mount point"):
            self.boundary(runner=runner).ensure_top(self.paths)

    def test_an_unreadable_device_is_an_error_rather_than_a_verdict(self) -> None:
        def unreadable(path: Path) -> int:
            raise OSError(f"cannot stat {path}")

        with self.assertRaisesRegex(StorageError, "device identity"):
            self.boundary(device=unreadable).ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [])

    def test_a_missing_top_level_is_refused_before_a_mount(self) -> None:
        self.paths.top.rmdir()
        with self.assertRaisesRegex(StorageError, "directory is missing"):
            self.boundary().ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [])

    def test_an_unmounted_esp_is_refused_and_never_mounted(self) -> None:
        with self.assertRaisesRegex(Refused, "is not mounted"):
            self.boundary().ensure_esp(self.paths)
        self.assertEqual(self.runner.mounts, [])

    def test_a_mounted_esp_is_accepted_once(self) -> None:
        self.devices.own.add(self.paths.esp)
        boundary = self.boundary()
        boundary.ensure_esp(self.paths)
        boundary.ensure_esp(self.paths)
        self.assertEqual(self.runner.mounts, [])

    def test_the_assembled_boundary_checks_and_never_mounts(self) -> None:
        AssembledMounts().ensure_top(self.paths)
        AssembledMounts().ensure_esp(self.paths)
        self.assertEqual(self.runner.mounts, [])
        self.paths.top.rmdir()
        with self.assertRaisesRegex(StorageError, "is missing"):
            AssembledMounts().ensure_top(self.paths)


class VerbEntryTest(_support.TemporaryRootTest):
    """The 2026-11-29 VM failure, through the verb entry points themselves."""

    def setUp(self) -> None:
        super().setUp()
        self.paths.top.mkdir()
        self.paths.fstab.parent.mkdir(parents=True, exist_ok=True)
        self.paths.fstab.write_text(FSTAB, encoding="utf-8")
        self.paths.proc_osrelease.parent.mkdir(parents=True, exist_ok=True)
        self.paths.proc_osrelease.write_text(f"{KERNEL}\n", encoding="ascii")
        self.devices = DeviceMap()
        self.runner = MountingRunner(
            self.devices,
            on_mount=lambda path: (
                None if (path / INSTALL).exists() else add_state(path)
            ),
        )
        self.storage = BtrfsStorage(self.paths, self.runner)

    def context(
        self, *, runner: MountingRunner | None = None, env: dict[str, str] | None = None
    ) -> Context:
        runner = runner or self.runner
        return Context(
            paths=self.paths,
            storage=self.storage,
            runner=runner,
            clock=lambda: datetime(2026, 11, 29, 7, 10, tzinfo=UTC),
            env={} if env is None else env,
            mounts=SystemMounts(runner, device=self.devices),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    def add_esp(self, *, mounted: bool = False) -> None:
        self.paths.esp_dir.mkdir(parents=True)
        self.paths.esp_marker.write_text("grub\n", encoding="utf-8")
        self.paths.esp_grubenv.touch()
        if mounted:
            self.devices.own.add(self.paths.esp)

    def test_initialize_state_succeeds_after_the_top_level_is_mounted(self) -> None:
        """On the unfixed code this is the VM failure: no states, exit 3."""

        self.assertEqual(list(self.paths.top.iterdir()), [])
        context = self.context()
        self.assertEqual(execute(context, ("initialize-state", INSTALL, STAMP)), 0)
        self.assertEqual(self.runner.mounts, [self.paths.top])
        parsed = ids.parse(INSTALL)
        self.assertIsNotNone(parsed)
        self.assertIsNotNone(
            metadata.load_sidecar(metadata.sidecar_path(self.paths, parsed))
        )
        self.assertEqual(
            self.paths.counter_file.read_text(encoding="ascii"), "000001\n"
        )
        self.assertIn("initialized", context.stdout.getvalue())

    def test_initialize_state_refuses_a_failed_mount_and_writes_nothing(self) -> None:
        runner = MountingRunner(self.devices, mount_status=32)
        with self.assertRaises(StorageError) as raised:
            execute(self.context(runner=runner), ("initialize-state", INSTALL, STAMP))
        message = str(raised.exception)
        self.assertIn(str(self.paths.top), message)
        self.assertNotIn("fresh filesystem", message)
        self.assertEqual(exit_code(raised.exception), 1)
        self.assertFalse(self.paths.control_dir.exists())
        self.assertFalse(self.paths.counter_file.exists())
        self.assertEqual(sorted(item.name for item in self.paths.top.iterdir()), [])

    def test_initialize_state_records_the_state_kernel_not_the_installers(self) -> None:
        """The chroot's ``uname -r`` is the Live kernel, never the state's one."""

        self.paths.proc_osrelease.write_text(LIVE_KERNEL, encoding="ascii")
        self.assertEqual(execute(self.context(), ("initialize-state", INSTALL, STAMP)), 0)
        parsed = ids.parse(INSTALL)
        self.assertIsNotNone(parsed)
        sidecar = metadata.load_sidecar(metadata.sidecar_path(self.paths, parsed))
        self.assertIsNotNone(sidecar)
        self.assertEqual(sidecar.kernel, KERNEL)

    def test_initialize_state_leaves_an_already_mounted_top_alone(self) -> None:
        add_state(self.paths.top)
        self.devices.own.add(self.paths.top)
        self.assertEqual(
            execute(self.context(), ("initialize-state", INSTALL, STAMP)), 0
        )
        self.assertEqual(self.runner.mounts, [])

    def test_gen_menu_refuses_an_unmounted_top_before_reading_states(self) -> None:
        add_state(self.paths.top)
        runner = MountingRunner(self.devices, mount_status=32)
        with self.assertRaises(StorageError) as raised:
            execute(self.context(runner=runner), ("gen-menu",))
        self.assertIn(str(self.paths.top), str(raised.exception))

    def test_gen_menu_mounts_the_top_and_then_refuses_an_unmounted_esp(self) -> None:
        add_state(self.paths.top)
        self.add_esp()
        with self.assertRaisesRegex(Refused, "boot menu into the state"):
            execute(self.context(), ("gen-menu",))
        self.assertEqual(self.runner.mounts, [self.paths.top])

    def test_gen_menu_publishes_once_the_top_and_the_esp_are_mounted(self) -> None:
        add_state(self.paths.top)
        self.add_esp(mounted=True)
        context = self.context()
        self.assertEqual(execute(context, ("gen-menu",)), 0)
        self.assertEqual(self.runner.mounts, [self.paths.top])
        self.assertIn(INSTALL, self.paths.esp_grub_cfg.read_text(encoding="utf-8"))

    def test_install_grub_refuses_an_unmounted_esp(self) -> None:
        self.paths.esp_dir.mkdir(parents=True)
        with self.assertRaisesRegex(Refused, "boot menu into the state"):
            execute(self.context(), ("install-grub",))
        # ``install-grub`` never reads a state, so it mounts nothing (shell parity).
        self.assertEqual(self.runner.mounts, [])

    def test_install_systemd_boot_refuses_an_unmounted_esp(self) -> None:
        self.paths.esp_dir.mkdir(parents=True)
        with self.assertRaisesRegex(Refused, "boot menu into the state"):
            execute(self.context(), ("install-systemd-boot",))
        # ``install-systemd-boot`` reads no state either: it refuses and mounts nothing.
        self.assertEqual(self.runner.mounts, [])

    def test_prune_refuses_an_unmounted_top_before_it_reads_the_boot_state(self) -> None:
        """The mount error, not a boot-selector refusal, and nothing is deleted."""

        add_state(self.paths.top)
        self.paths.esp_dir.mkdir(parents=True)
        # A systemd-boot marker and no loader.conf: on the unfixed order the selector reader refuses
        # first (here, efivarfs is unavailable) and the mount is never looked at, which is the refusal
        # this test rules out.
        self.paths.esp_marker.write_text("systemd-boot\n", encoding="utf-8")
        runner = MountingRunner(self.devices, mount_status=32)
        with self.assertRaises(StorageError) as raised:
            execute(
                self.context(runner=runner, env={"DR_STATE": INSTALL}),
                ("prune", "--keep", "0"),
            )
        message = str(raised.exception)
        self.assertIn(str(self.paths.top), message)
        self.assertIn("simulated failure", message)
        # The mount refusal is the whole answer: no boot-selector text (efivarfs) leaked into it.
        self.assertNotIn("efivarfs", message)
        self.assertEqual(exit_code(raised.exception), 1)
        self.assertTrue((self.paths.top / INSTALL).is_dir())

    def test_the_boundary_is_derived_from_the_resolved_sysroot(self) -> None:
        assembled = make_context(
            self.paths, storage=self.storage, runner=self.runner, env={}
        )
        assembled_boundary = mount_boundary(assembled)
        self.assertIsInstance(assembled_boundary, AssembledMounts)
        # The assembled tree is only checked, never mounted: its boundary runs no mount command.
        assembled_boundary.ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [])
        self.assertIsInstance(
            mount_boundary(
                Context(
                    paths=self.paths,
                    storage=self.storage,
                    runner=self.runner,
                    clock=lambda: datetime(2026, 11, 29, 7, 10, tzinfo=UTC),
                    env={},
                )
            ),
            AssembledMounts,
        )
        real = Context(
            paths=Paths(Path("/")),
            storage=self.storage,
            runner=self.runner,
            clock=lambda: datetime(2026, 11, 29, 7, 10, tzinfo=UTC),
            env={},
        )
        self.assertIsInstance(mount_boundary(real), SystemMounts)
        # The boundary is decided by ``paths.sysroot`` alone, without looking at any path.
        self.assertIsInstance(boundary_for(Paths(Path("/")), self.runner), SystemMounts)
        self.assertIsInstance(boundary_for(self.paths, self.runner), AssembledMounts)
        # The real-root boundary is the one that mounts, through the injected runner. Drive it on the
        # temporary tree with a fake device map: proving that never reads the real root that
        # ``Paths(Path('/'))`` names, and no path outside the temporary directory is inspected.
        system = SystemMounts(self.runner, device=self.devices)
        system.ensure_top(self.paths)
        self.assertEqual(self.runner.mounts, [self.paths.top])
        self.assertIn(self.paths.top, self.devices.own)


if __name__ == "__main__":
    unittest.main()
