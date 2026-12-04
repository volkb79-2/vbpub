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
    assert backend.tail_plan_supported() is True


@pytest.mark.parametrize("root_fs", ["zfs", "", "ext3"])
def test_a_root_without_a_backend_is_refused_by_its_name(root_fs):
    with pytest.raises(InstallerError, match="root_fs_unsupported"):
        root_backends.backend_for(root_fs)


def test_ext4_grow_target_is_exactly_the_plan():
    assert root_backends.backend_for("ext4").root_grow_target(
        current_root_sectors=100, plan_root_sectors=4096
    ) == 4096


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
