"""The root-filesystem backend seam (`root_backends.py`).

Subtask 3 of the minimal-root package: the ext4 behaviour is moved BEHIND the
seam and nothing else changes. The proof of that refactor is the whole existing
ext4 suite passing unchanged; this file covers the seam's own surface -- which
backend a discovered root maps to, and the exact strings the ext4 backend
contributes to `/etc/fstab`.
"""
from __future__ import annotations

import pytest

from debian_install_v2 import root_backends
from debian_install_v2.installer import InstallerError


def test_ext4_root_gets_the_ext4_backend():
    backend = root_backends.backend_for("ext4")
    assert isinstance(backend, root_backends.Ext4Backend)
    assert backend.name == "ext4"


@pytest.mark.parametrize("root_fs", ["zfs", "", "ext3"])
def test_a_root_without_a_backend_is_refused_by_its_name(root_fs):
    with pytest.raises(InstallerError, match="root_fs_unsupported"):
        root_backends.backend_for(root_fs)


def test_btrfs_device_bytes_keeps_the_first_line_for_the_partition():
    """Two lines can name the same partition: the first one wins.

    `btrfs filesystem show --raw` prints one section per filesystem that lists
    the device, so a second section can repeat `path /dev/vda2` with a different
    size. A last-match-wins loop silently answers with the later line; the
    reported size must come from the first line the listing gives for the
    partition.
    """
    show = (
        "Label: none  uuid: 00000000-0000-0000-0000-000000000000\n"
        "\tdevid 1 size 21474836480 used 1073741824 path /dev/vda2\n"
        "Label: none  uuid: 11111111-1111-1111-1111-111111111111\n"
        "\tdevid 1 size 10737418240 used 1073741824 path /dev/vda2\n"
    )
    assert root_backends.btrfs_device_bytes(show, partition="/dev/vda2") == 21474836480


@pytest.mark.parametrize(
    ("discard", "expected"),
    [
        (True, "PARTUUID=abcd none swap sw,pri=10,discard=once 0 0"),
        (False, "PARTUUID=abcd none swap sw,pri=-2 0 0"),
    ],
)
def test_ext4_swap_fstab_rows(discard, expected):
    priority = 10 if discard else -2
    row = root_backends.backend_for("ext4").fstab_swap_row(
        partuuid="abcd", priority=priority, discard=discard
    )
    assert row == expected
