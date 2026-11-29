"""The mount preconditions a verb needs before it looks at ``/.top`` or the ESP.

The removed shell runtime mounted the btrfs top level itself (``ensure_top``:
``mountpoint -q "$TOP" || mount "$TOP"``) and refused to publish a boot menu into
an unmounted ESP (``ensure_esp``: ``mountpoint -q "$BOOT_ESP" || die ...``). The
Python port kept only ``is_dir()``, so an unmounted ``/.top`` read as a filesystem
with no states: ``install-btrfs.sh`` creates ``$T/.top`` and writes its fstab line
but never mounts it, and ``initialize-state`` then refused the correct fresh disk
("requires a fresh filesystem containing only ...", exit 3; VM run 2026-11-29,
DR-133).

The boundary is derived from the resolved sysroot, never a switch that turns the
check off:

* the real root (no ``--sysroot``) mounts ``/.top`` from its own ``/etc/fstab``
  entry and refuses an unmounted ESP;
* ``--sysroot DIR`` is a tree the operator assembled, where D28
  (``docs/DESIGN-CORE-SPLIT.md`` section 11) says dr-state mounts nothing and
  makes no mountpoint checks, so only existence is checked there — the shell
  runtime's own ``TEST_MODE`` branch.

"Is it mounted" is device identity: a path whose ``st_dev`` differs from its
parent's carries its own mount, and btrfs gives every subvolume its own device.
That read happens in the calling process's own view rather than in the mount
table, because the installer runs this runtime through ``chroot``: there
``/proc/self/mountinfo`` still lists the live system's paths
(``/mnt/drtarget/boot/efi``) and not the chroot's (``/boot/efi``), so a
mount-table question (``mountpoint(1)``, a libmount query) would call the mounted
target ESP unmounted and refuse the install. A device read that fails raises
instead of answering "not mounted": folding "could not determine" into "there is
nothing there" is what produced this defect. The read is injected, so a unit test
never mounts anything and never needs root.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from .errors import Refused, StorageError
from .paths import Paths


def device_of(path: Path) -> int:
    """The device number of ``path``, as this process's mount namespace sees it."""

    return os.stat(path).st_dev


class Mounts:
    """The mount preconditions of a verb entry."""

    def ensure_top(self, paths: Paths) -> None:
        raise NotImplementedError

    def ensure_esp(self, paths: Paths) -> None:
        raise NotImplementedError


class AssembledMounts(Mounts):
    """A tree the operator assembled (``--sysroot DIR``): checked, never mounted."""

    def ensure_top(self, paths: Paths) -> None:
        if not paths.top.is_dir():
            raise StorageError(f"btrfs top level {paths.top} is missing")

    def ensure_esp(self, paths: Paths) -> None:
        """Existence only: mounting is not this tree's to do (D28).

        The shell runtime's own ``TEST_MODE`` branch checked the same way (``[ -d
        "$BOOT_ESP" ]``). The check stays because ``install-grub`` creates the
        ``EFI`` subtree it writes into: without it a missing ESP would be created
        inside the state's own filesystem instead of refused.
        """

        if not paths.esp.is_dir():
            raise Refused(f"ESP {paths.esp} is missing")


class SystemMounts(Mounts):
    """The real root: mount ``/.top`` from fstab, refuse an unmounted ESP."""

    def __init__(
        self,
        runner: object,
        *,
        device: Callable[[Path], int] = device_of,
    ) -> None:
        self.runner = runner
        self.device = device
        self._mounted: set[Path] = set()

    def _detail(self, completed: object) -> str:
        return (
            str(getattr(completed, "stderr", "")).strip()
            or str(getattr(completed, "stdout", "")).strip()
        )

    def is_mount_point(self, path: Path) -> bool:
        """Whether ``path`` carries its own mount instead of its parent's.

        This is the question ``mountpoint(1)`` answers, asked with ``st_dev`` so
        that it stays correct inside a chroot where the mount table does not
        describe the caller's paths. An identity that cannot be read raises
        instead of answering "not mounted".
        """

        try:
            return self.device(path) != self.device(path.parent)
        except OSError as error:
            raise StorageError(
                f"cannot read the device identity of {path}: {error}"
            ) from error

    def ensure_top(self, paths: Paths) -> None:
        path = paths.top
        if path in self._mounted:
            return
        if not path.is_dir():
            raise StorageError(
                f"cannot mount the btrfs top level {path}: the directory is missing "
                "(fstab entry missing?)"
            )
        if self.is_mount_point(path):
            self._mounted.add(path)
            return
        completed = self.runner.run(["mount", str(path)])
        if completed.returncode != 0:
            detail = self._detail(completed) or f"mount exited {completed.returncode}"
            raise StorageError(
                f"cannot mount the btrfs top level {path} from its fstab entry: "
                f"{detail}; refusing to read it as a filesystem without states"
            )
        if not self.is_mount_point(path):
            raise StorageError(
                f"{path} is still not a mount point after mounting it; refusing to "
                "read it as a filesystem without states"
            )
        self._mounted.add(path)

    def ensure_esp(self, paths: Paths) -> None:
        path = paths.esp
        if path in self._mounted:
            return
        if not path.is_dir():
            raise Refused(f"ESP {path} is missing")
        if not self.is_mount_point(path):
            raise Refused(
                f"{path} is not mounted; refusing to write the boot menu into the state"
            )
        self._mounted.add(path)


def boundary_for(paths: Paths, runner: object) -> Mounts:
    """The mount boundary of this invocation, derived from its sysroot (D28)."""

    if paths.sysroot == Path("/"):
        return SystemMounts(runner)
    return AssembledMounts()
