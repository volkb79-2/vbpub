"""Root filesystem backends: the filesystem-specific half of the disk plan.

The disk plan itself (partition arithmetic, swap placement, the free tail) is
filesystem-agnostic and lives in `layout_policy` and `installer`. Everything
that differs between an ext4 root and a btrfs root -- how the root filesystem
is grown after its partition reached the planned size, what "the filesystem
filled the partition" means, and how a swap partition is formatted and named
in `/etc/fstab` -- is behind this one seam, so a fourth root filesystem can
join later without touching the plan.

The seam holds no state and no arithmetic: it is handed the live `Installer`
and calls through it (`installer._run`, `installer._root_filesystem_facts`,
...), which is also what lets every installer test keep patching the installer
instance -- the fake boundaries and the argv allowlist guard are unchanged.

`Ext4Backend` is the pre-existing behaviour verbatim (`resize2fs`, `dumpe2fs`
block count x block size, `mkswap` + `sw,pri=` fstab row). It is the proof that
this seam is a pure refactor: the whole ext4 suite passes with no test change.
"""

from __future__ import annotations

import abc


def backend_for(root_fs: str) -> RootBackend:
    """The backend for a discovered root filesystem.

    A module-local import of `InstallerError` because `installer` imports this
    module: the refusal must be the installer's own error type so every
    existing `except InstallerError` path (and its exit-code contract) keeps
    working.
    """
    from .installer import InstallerError

    backend = _BACKENDS.get(root_fs)
    if backend is None:
        raise InstallerError(
            f"root_fs_unsupported: root filesystem {root_fs!r} has no layout backend"
        )
    return backend()


class RootBackend(abc.ABC):
    """The filesystem-specific operations a growable root plan needs."""

    name = ""

    @abc.abstractmethod
    def root_grow_target(self, *, current_root_sectors: int, plan_root_sectors: int) -> int:
        """The sector size the ROOT PARTITION must reach for this plan.

        This is the only place a filesystem may disagree with the plan: the
        512-byte sector arithmetic of `_plan_swap_partitions` is shared, and a
        volume-managed root (btrfs) may need alignment of its own.
        """

    @abc.abstractmethod
    def probe_growable_root(self, installer) -> None:
        """Read-only proof that the root filesystem can be grown at all.

        Runs BEFORE `sfdisk -N` edits GPT, so an unsupported filesystem is
        still a refusal that has not touched the partition table.
        """

    @abc.abstractmethod
    def grow_root(self, installer, *, dry_run: bool) -> None:
        """Grow the mounted root filesystem to fill its (already grown) partition."""

    @abc.abstractmethod
    def grown_root_refusal(self, installer, *, partition_sectors: int) -> str:
        """`""` when the filesystem really fills the partition, else the refusal.

        A separate method from `grow_root` on purpose: "resize2fs exited 0" is
        not "the filesystem is the partition's size", and a backend whose
        filesystem cannot be measured must refuse rather than assume success.
        """

    @abc.abstractmethod
    def tail_plan_supported(self) -> bool:
        """Whether this root filesystem can take the tail data/swap plan."""

    @abc.abstractmethod
    def format_swap(self, installer, *, path: str, label: str) -> None:
        """Write a swap signature with the fstab-stable label."""

    @abc.abstractmethod
    def fstab_swap_row(self, *, partuuid: str, priority: int, discard: bool) -> str:
        """The `/etc/fstab` activation row for one formatted swap partition."""


class Ext4Backend(RootBackend):
    """An ext4 root: the behaviour this seam was extracted from, unchanged."""

    name = "ext4"

    def root_grow_target(self, *, current_root_sectors: int, plan_root_sectors: int) -> int:
        return plan_root_sectors

    def probe_growable_root(self, installer) -> None:
        # dumpe2fs -h + resize2fs -P: read-only, safe against a mounted root.
        installer._root_filesystem_facts()

    def grow_root(self, installer, *, dry_run: bool) -> None:
        installer._run(
            ["/usr/sbin/resize2fs", installer.root_partition_path],
            "grow root filesystem to the enlarged partition"
            if dry_run
            else "grow root filesystem to fill its partition",
            dangerous=True,
        )

    def grown_root_refusal(self, installer, *, partition_sectors: int) -> str:
        fs_bytes = installer._root_filesystem_bytes()
        partition_bytes = partition_sectors * 512
        # resize2fs fills the partition up to a partial block/group; a filesystem more than
        # 1 MiB + 0.1 percent short of the partition means the resize did not happen.
        if fs_bytes > partition_bytes or partition_bytes - fs_bytes > 1048576 + partition_bytes // 1000:
            return (
                f"root filesystem is {fs_bytes} bytes but the partition is {partition_bytes} bytes "
                "after resize2fs; refusing to record root_resize success"
            )
        return ""

    def tail_plan_supported(self) -> bool:
        return True

    def format_swap(self, installer, *, path: str, label: str) -> None:
        installer._run(["/usr/sbin/mkswap", "-L", label, path], f"format {path}", dangerous=True)

    def fstab_swap_row(self, *, partuuid: str, priority: int, discard: bool) -> str:
        discard_option = ",discard=once" if discard else ""
        return f"PARTUUID={partuuid} none swap sw,pri={priority}{discard_option} 0 0"


_BACKENDS: dict[str, type[RootBackend]] = {
    "ext4": Ext4Backend,
}
