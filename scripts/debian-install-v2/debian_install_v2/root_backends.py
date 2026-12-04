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

`BtrfsBackend` shares the whole plan (the same `sfdisk -N` partition growth and
`partx -u`), so only the filesystem half differs: `btrfs filesystem resize max /`
instead of `resize2fs`, and a verification that refuses rather than assume
success, because btrfs has no `dumpe2fs` block-count equivalent.
"""

from __future__ import annotations

import abc
import re

# `\tdevid 1 size 21474836480 used 1073741824 path /dev/vda2` (show --raw).
_BTRFS_DEVID_RE = re.compile(
    r"devid\s+(?P<devid>[0-9]+)\s+size\s+(?P<size>[0-9]+)\s+used\s+[0-9]+\s+path\s+(?P<path>\S+)$"
)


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


class BtrfsBackend(RootBackend):
    """A btrfs root: same partition plan, `btrfs filesystem resize` instead."""

    name = "btrfs"

    def root_grow_target(self, *, current_root_sectors: int, plan_root_sectors: int) -> int:
        # The partition arithmetic is the shared one: a btrfs root takes
        # exactly the planned sector extent, so nothing is lost to alignment
        # beyond what the planner already applied to every boundary.
        return plan_root_sectors

    def probe_growable_root(self, installer) -> None:
        # `btrfs filesystem show --raw` is the read-only proof that the root
        # is a single-device btrfs filesystem the kernel will resize later;
        # the device count itself is already checked at discovery.
        installer._run(
            ["/usr/bin/btrfs", "filesystem", "show", "--raw", installer.root_partition_path],
            "read the btrfs root filesystem size before growing it",
        )

    def grow_root(self, installer, *, dry_run: bool) -> None:
        # `max` grows to the enclosing partition, which `sfdisk -N` + `partx -u`
        # already enlarged: no absolute size is passed, so a concurrent
        # partition change cannot make the two sizes disagree silently.
        installer._run(
            ["/usr/bin/btrfs", "filesystem", "resize", "max", "/"],
            "grow root filesystem to the enlarged partition"
            if dry_run
            else "grow root filesystem to fill its partition",
            dangerous=True,
        )

    def grown_root_refusal(self, installer, *, partition_sectors: int) -> str:
        """Refuse when the mounted btrfs root does not fill its partition.

        btrfs has no `dumpe2fs` equivalent, so the size comes from the filesystem
        itself: the per-device `size`/`used` lines of `btrfs filesystem show --raw`.
        A filesystem smaller than the partition (beyond one 1 MiB-aligned block
        group of slack, the same tolerance the ext4 backend allows) means the
        resize did not happen, and that must be a refusal, never a success.
        """
        out = installer._run(
            ["/usr/bin/btrfs", "filesystem", "show", "--raw", installer.root_partition_path],
            "read the btrfs root filesystem size after growing it",
        )
        device_bytes = btrfs_device_bytes(out, partition=installer.root_partition_path)
        partition_bytes = partition_sectors * 512
        tolerance = 1048576 + partition_bytes // 1000
        if device_bytes > partition_bytes:
            return (
                f"btrfs root filesystem is {device_bytes} bytes, larger than its "
                f"partition's {partition_bytes} bytes; refusing to record root_resize success"
            )
        if partition_bytes - device_bytes > tolerance:
            return (
                f"btrfs root filesystem is {device_bytes} bytes but the partition is "
                f"{partition_bytes} bytes after `btrfs filesystem resize max`; "
                "refusing to record root_resize success"
            )
        return ""

    def tail_plan_supported(self) -> bool:
        return True

    def format_swap(self, installer, *, path: str, label: str) -> None:
        # A swap partition is a plain block device: the same `mkswap` ran on
        # ext4 hosts before this seam existed, so there is nothing
        # filesystem-specific to change here.
        installer._run(["/usr/sbin/mkswap", "-L", label, path], f"format {path}", dangerous=True)

    def fstab_swap_row(self, *, partuuid: str, priority: int, discard: bool) -> str:
        discard_option = ",discard=once" if discard else ""
        return f"PARTUUID={partuuid} none swap sw,pri={priority}{discard_option} 0 0"


def btrfs_device_bytes(show_output: str, *, partition: str) -> int:
    """The `size` of the backing device that IS the root partition, in bytes.

    `btrfs filesystem show --raw <device>` prints one `devid N size X used Y
    path /dev/...` line per device. The size is a size-scoped fact of the
    filesystem half, not of the disk plan, so it lives here with the only
    consumer that reads it. A missing or unparsable line refuses: a size this
    code cannot read is not evidence that the resize worked.
    """
    from .installer import InstallerError

    matched = None
    for line in show_output.splitlines():
        match = _BTRFS_DEVID_RE.match(line.strip())
        if not match:
            continue
        if match.group("path") == partition:
            matched = match
    if matched is None:
        raise InstallerError(
            f"could not read the btrfs backing device size for {partition} "
            "from `btrfs filesystem show --raw`; refusing to record root_resize success"
        )
    return int(matched.group("size"))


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
    "btrfs": BtrfsBackend,
}
