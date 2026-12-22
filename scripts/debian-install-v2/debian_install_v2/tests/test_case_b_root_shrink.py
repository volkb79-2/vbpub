"""Case B: root-fills-disk shrink -- _plan_root_shrink()/_verify_and_apply_root_shrink().

Covers the Python-side planning/verify/cleanup logic (the parts unit-testable
without a real device or reboot) per CASE-B-ROOT-SHRINK-DESIGN.md. The
initramfs hook scripts themselves are content-checked here (fixed paths,
structural shape) and were separately verified with `dash -n` + `shellcheck`
against realistic sfdisk/resize2fs fixture output -- a real end-to-end proof
still needs the isolated QEMU/TCG VM lane in `testing/vm/` (design doc open
item 4), which this file does not attempt.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

import pytest

from debian_install_v2 import layout_policy
from debian_install_v2 import installer as installer_module
from debian_install_v2.config import Config
from debian_install_v2.installer import (
    BTRFS_PLAN_ROOT_SHRINK_FIXED_REFUSAL,
    BTRFS_PLAN_ROOT_SHRINK_PERCENTAGE_REFUSAL,
    BTRFS_PLAN_ROOT_SHRINK_STAR_REFUSAL,
    BTRFS_ROOT_SHRINK_REFUSAL,
    Installer,
    InstallerError,
    _root_size_evidence,
)
from debian_install_v2.state import StateStore
from debian_install_v2.tests.test_fake_integration import FakeHostActions


# A disk small enough, with root large enough, that the default swap shape
# (32 GiB / 8 devices) cannot fit after root without shrinking it first:
# 50 GiB disk, root already at 45 GiB -> only ~3.8 GiB free.
DISK_GIB = 50
ROOT_SECTORS = 45 * 1024 ** 3 // 512
ROOT_START = 2_500_608
CASE_B_DUMP = (
    "label: gpt\ndevice: /dev/vda\n\n"
    f"/dev/vda3 : start={ROOT_START}, size={ROOT_SECTORS}, type=0fc63daf-8483-4772-8e79-3d69d8477de4"
)

DUMPE2FS_OUTPUT = "\n".join([
    "Filesystem volume name:   <none>",
    "Block size:               4096",
    "",
])
RESIZE2FS_OUTPUT = "\n".join([
    "resize2fs 1.47.0 (5-Feb-2023)",
    "Estimated minimum size of the filesystem: 2000000",
    "",
])
CASE_B_REBOOT_SCHEDULE_ARGV = (
    "/usr/bin/systemd-run", "--on-active", "60",
    "--", "/usr/bin/systemctl", "reboot",
)
CASE_B_REBOOT_TIMER = "run-r1234567890abcdef.timer"


def make_case_b_installer(tmp_path: Path, **config_overrides) -> tuple[Installer, FakeHostActions]:
    defaults = {
        "telegram_bot_token": "",
        "telegram_chat_id": "",
        "auto_reboot_after_stage1": False,
        "swap_disk_total_gb": 32,
        "swap_partition_count": 8,
        # This fixture exercises a 50 GiB shrink plan with 32 GiB swap.
        "partitioning": {},
    }
    defaults.update(config_overrides)
    config = Config(
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        **defaults,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE")] = "/dev/vda3 / ext4\n"
    actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(DISK_GIB * 1024 ** 3)
    actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = CASE_B_DUMP
    actions.outputs[("/usr/sbin/dumpe2fs", "-h", "/dev/vda3")] = DUMPE2FS_OUTPUT
    actions.outputs[("/usr/sbin/resize2fs", "-P", "/dev/vda3")] = RESIZE2FS_OUTPUT
    # Stage one legitimately reaches the delayed-reboot path when automatic
    # reboot is enabled. A real systemd-run reports the transient timer unit on
    # the same merged stdout/stderr stream HostActions.run() returns; the strict
    # production parser must keep seeing that real shape in this shared fake.
    actions.outputs[CASE_B_REBOOT_SCHEDULE_ARGV] = (
        f"Running timer as unit: {CASE_B_REBOOT_TIMER}\n"
    )
    actions.outputs[("/usr/bin/systemctl", "is-active", CASE_B_REBOOT_TIMER)] = "active\n"
    installer = Installer(config, actions)
    installer._root_used_bytes = lambda: 8 * 1024 ** 3
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer, actions


def make_case_a_installer(tmp_path: Path) -> tuple[Installer, FakeHostActions]:
    """The existing (small root, huge disk) fixture -- plenty of free space."""
    config = Config(
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="",
        telegram_chat_id="",
        auto_reboot_after_stage1=False,
        swap_disk_total_gb=32,
        swap_partition_count=8,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(512 * 1024 ** 3)
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer, actions


def make_btrfs_case_b_installer(
    tmp_path: Path,
    *,
    disk_facts: tuple[int, int, int] | None = None,
    **config_overrides,
) -> tuple[Installer, FakeHostActions]:
    """A btrfs root on the same 50 GiB disk whose 45 GiB root leaves too little tail."""
    defaults = dict(
        schema_version=2,
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="",
        telegram_chat_id="",
        auto_reboot_after_stage1=False,
        swap_policy="on",
        swap_disk_total_gb=32,
        swap_partition_count=8,
        partitioning={},
    )
    defaults.update(config_overrides)
    config = Config(**defaults)
    actions = FakeHostActions()
    actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(DISK_GIB * 1024 ** 3)
    actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = CASE_B_DUMP
    installer = Installer(config, actions, inspect_host=False)
    installer.root_fs = "btrfs"
    installer.root_disk = "vda"
    installer.root_partition_path = "/dev/vda3"
    installer.root_number = 3
    installer._root_used_bytes = lambda: 8 * 1024 ** 3
    if disk_facts is not None:
        installer._disk_facts = lambda: disk_facts
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer, actions


def plan_at_pool_end(
    installer: Installer,
    *,
    partitioning: dict[str, object] | None = None,
    pool_end: int | None = None,
    swap_policy: str | None = None,
    swap_partition_count: int | None = None,
) -> layout_policy.PoolPlan:
    """Plan with the same arguments ``_btrfs_plan_shrinks_without_tail_swap`` uses."""
    disk_sectors, root_start, current_sectors = installer._disk_facts()
    config = installer.config
    spec = layout_policy.disk_spec(
        config.partitioning if partitioning is None else partitioning,
        root_fs="btrfs",
        schema_version=config.schema_version,
        swap_policy=config.swap_policy if swap_policy is None else swap_policy,
        swap_partition_count=(
            config.swap_partition_count
            if swap_partition_count is None
            else swap_partition_count
        ),
    )
    return layout_policy.plan_pool(
        spec,
        root_start=root_start,
        pool_end=layout_policy.gpt_safe_end(disk_sectors) if pool_end is None else pool_end,
        root_current_size=current_sectors,
        min_root_sectors=config.preserve_root_size_gb * 1024 ** 3 // 512,
    )


def _shrinking_current(planned: layout_policy.PoolPlan) -> int:
    """Use the production precondition: the helper runs only for a shrinking plan."""
    current = planned.root_size + 1
    assert current > planned.root_size
    return current


def _percentage_remedy_case(
    tmp_path: Path,
    *,
    partitioning: dict[str, object],
    disk_gib: int,
    current_sectors: int,
    root_start: int = ROOT_START,
) -> tuple[Installer, layout_policy.DiskSpec, layout_policy.PoolPlan, str]:
    """Call the production helper only with a plan that actually shrinks."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            disk_gib * 1024 ** 3 // 512,
            root_start,
            current_sectors,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(disk_gib * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=root_start,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size < current_sectors
    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=root_start,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    return installer, spec, planned, remedy


# --- _root_filesystem_facts ------------------------------------------------

def test_ext4_root_filesystem_facts_dry_run_keeps_the_synthetic_probe_shape(tmp_path):
    """The ext4 dry-run shortcut must stay synthetic and must not run either probe tool."""
    installer, actions = make_case_a_installer(tmp_path)
    installer.actions.dry_run = True
    block_size, minimum_blocks = installer._root_filesystem_facts()
    assert block_size == 4096
    assert minimum_blocks > 0
    assert not any(
        Path(action.argv[0]).name in {"dumpe2fs", "resize2fs"}
        for action in actions.planned
    )


def test_root_filesystem_facts_parses_real_tool_output(tmp_path):
    installer, _ = make_case_b_installer(tmp_path)
    block_size, minimum_blocks = installer._root_filesystem_facts()
    assert block_size == 4096
    assert minimum_blocks == 2_000_000


def test_btrfs_star_root_shrink_to_fit_tail_swap_uses_the_swap_refusal(tmp_path):
    """A swap plan that needs a btrfs shrink must name the operator's remedy, not an ext-tool failure."""
    # The separate probe-boundary test below independently witnesses the lower guard.
    installer, actions = make_btrfs_case_b_installer(tmp_path)
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan()
    message = str(raised.value)
    assert "reduce swap_disk_total_gb to 1 GiB" in message
    assert "larger disk" in message
    minimum = plan_at_pool_end(
        installer,
        pool_end=layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
        - layout_policy.SECTORS_PER_GIB,
    )
    assert minimum.root_size >= ROOT_SECTORS
    assert "dumpe2fs" not in message
    assert "block size" not in message
    assert not any(
        Path(action.argv[0]).name in {"dumpe2fs", "resize2fs"}
        for action in actions.planned
    )


def test_btrfs_root_shrink_plan_is_refused_in_a_dry_run_without_ext_probes(tmp_path):
    """The refusal is about the plan, so a dry run must show it and still avoid both ext tools."""
    installer, actions = make_btrfs_case_b_installer(tmp_path)
    actions.dry_run = True
    installer._disk_facts = lambda: (
        DISK_GIB * 1024 ** 3 // 512,
        ROOT_START,
        ROOT_SECTORS,
    )
    with pytest.raises(
        InstallerError,
    ) as raised:
        installer._resolve_swap_plan()
    message = str(raised.value)
    assert "reduce swap_disk_total_gb to 1 GiB" in message
    assert "larger disk" in message
    assert not any(
        Path(action.argv[0]).name in {"dumpe2fs", "resize2fs"}
        for action in actions.planned
    )


def test_btrfs_fixed_root_replans_actual_tail_swap_geometry_before_naming_a_raise(
    tmp_path, monkeypatch
):
    """A 32 GiB tail rejects the raised root; only a proven swap reduction may be named."""
    calls = []
    real_plan_pool = layout_policy.plan_pool

    def counting_plan_pool(*args, **kwargs):
        calls.append(kwargs["pool_end"])
        return real_plan_pool(*args, **kwargs)

    monkeypatch.setattr(layout_policy, "plan_pool", counting_plan_pool)
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        partitioning={"root": 10, "reserve_gb": "*"},
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    current_size = _root_size_evidence(20 * 1024 ** 3 // 512)
    actual_pool_end = (
        layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
        - 32 * 1024 ** 3 // 512
    )
    minimum_pool_end = (
        layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
        - layout_policy.SECTORS_PER_GIB
    )
    message = str(raised.value)
    assert "the plan itself would shrink the btrfs root" in message
    assert "over-allocates the pool by 3.19 GiB" in message
    assert "raise partitioning.root to at least" not in message
    assert "reduce swap_disk_total_gb to 1 GiB" in message
    assert f"re-planned root {current_size}" in message
    assert calls == [actual_pool_end, actual_pool_end, minimum_pool_end]

    with pytest.raises(layout_policy.LayoutPolicyError, match="over-allocates the pool"):
        plan_at_pool_end(
            installer,
            partitioning={"root": 20, "reserve_gb": "*"},
            pool_end=actual_pool_end,
        )
    minimum = plan_at_pool_end(
        installer,
        partitioning={"root": 20, "reserve_gb": "*"},
        pool_end=minimum_pool_end,
    )
    assert minimum.root_size >= 20 * 1024 ** 3 // 512


def test_btrfs_percentage_root_shrink_names_measured_partition_rebalance(tmp_path):
    """A partition-volume rebalance is measured before the fixed reserve."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_disk_total_gb=1,
        swap_partition_count=1,
        partitioning={
            "root": "25%",
            "reserve_gb": 4,
            "data": {
                "kind": "partitions",
                "volumes": [{"size": "75%", "fs": "none", "label": "BL30_DATA"}],
            },
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    swap_sectors = 1 * 1024 ** 3 // 512
    reserve_sectors = 4 * 1024 ** 3 // 512
    pool_end = (
        layout_policy.gpt_safe_end(disk_sectors) - swap_sectors - reserve_sectors
    )
    planned_root_sectors = (
        (pool_end - ROOT_START) * 25 // 100 // layout_policy.ALIGN
    ) * layout_policy.ALIGN
    expected_remedy = (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    expected = (
        "the plan itself would shrink the btrfs root from "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)} to "
        f"{_root_size_evidence(planned_root_sectors)}; btrfs cannot shrink it; "
        f"{expected_remedy}"
    )
    assert message == expected
    assert expected_remedy in message
    assert "larger pool" in message


def test_btrfs_percentage_root_swap_off_names_partition_rebalance(
    tmp_path,
):
    """With swap off, a partition-volume rebalance is measured against the actual pool."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning={
            "root": "25%",
            "reserve_gb": 4,
            "data": {
                "kind": "partitions",
                "volumes": [{"size": "75%", "fs": "ext4", "label": "BL30_DATA", "mount": "/data"}],
            },
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    reserve_sectors = 4 * 1024 ** 3 // 512
    pool_end = layout_policy.gpt_safe_end(disk_sectors) - reserve_sectors
    planned_root_sectors = (
        (pool_end - ROOT_START) * 25 // 100 // layout_policy.ALIGN
    ) * layout_policy.ALIGN
    expected_remedy = (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    expected = (
        "the plan itself would shrink the btrfs root from "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)} to "
        f"{_root_size_evidence(planned_root_sectors)}; btrfs cannot shrink it; "
        f"{expected_remedy}"
    )
    assert message == expected
    assert expected_remedy in message
    remedy = plan_at_pool_end(
        installer,
        partitioning={
            "root": "45%",
            "reserve_gb": 4,
            "data": {
                "kind": "partitions",
                "volumes": [{"size": "55%", "fs": "ext4", "label": "BL30_DATA", "mount": "/data"}],
            },
        },
    )
    assert remedy.root_size >= 20 * 1024 ** 3 // 512


def test_btrfs_percentage_100_root_remedy_names_reserve_gb(tmp_path):
    """A reserve reduction is named only when the zero-reserve re-plan grows root."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning={
            "root": "100%",
            "reserve_gb": 40,
            "data": {"kind": "none"},
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    reserve_sectors = 40 * 1024 ** 3 // 512
    pool_end = layout_policy.gpt_safe_end(disk_sectors) - reserve_sectors
    planned_root_sectors = pool_end - ROOT_START
    expected_remedy = (
        "lowering partitioning.reserve_gb in the same change (which grows the "
        "percentage root), or use a larger pool"
    )
    expected = (
        "the plan itself would shrink the btrfs root from "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)} to "
        f"{_root_size_evidence(planned_root_sectors)}; btrfs cannot shrink it; "
        f"{expected_remedy}"
    )
    assert message == expected
    assert expected_remedy in message

    remedy = plan_at_pool_end(
        installer,
        partitioning={
            "root": "100%",
            "reserve_gb": 25,
            "data": {"kind": "none"},
        },
    )
    assert remedy.root_size >= 20 * 1024 ** 3 // 512


@pytest.mark.parametrize(
    ("reserve_shape", "partitioning", "expected_remedy"),
    [
        (
            "fixed-nonzero-none",
            {
                "root": "100%",
                "reserve_gb": 40,
                "data": {"kind": "none"},
            },
            (
                "lowering partitioning.reserve_gb in the same change (which grows the "
                "percentage root), or use a larger pool"
            ),
        ),
        (
            "zero-none",
            {
                "root": "100%",
                "reserve_gb": 0,
                "data": {"kind": "none"},
            },
            "use a larger pool to grow the percentage root",
        ),
        (
            "star-subvolumes",
            {
                "root": "25%",
                "reserve_gb": "*",
                "data": {
                    "kind": "subvolumes",
                    "volumes": [{"name": "@cow", "mount": "/srv/cow"}],
                },
            },
            (
                "raising partitioning.root's percentage allocation in the same change, "
                "or use a larger pool"
            ),
        ),
        (
            "star-subvolumes-whole-pool",
            {
                "root": "100%",
                "reserve_gb": "*",
                "data": {
                    "kind": "subvolumes",
                    "volumes": [{"name": "@cow", "mount": "/srv/cow"}],
                },
            },
            "use a larger pool to grow the percentage root",
        ),
    ],
)
def test_btrfs_percentage_root_remedy_covers_accepted_reserve_shapes(
    tmp_path, reserve_shape, partitioning, expected_remedy
):
    """The full classifier message names only a lever a re-plan proves."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.disk_spec(
        partitioning,
        root_fs="btrfs",
        schema_version=2,
        swap_policy="off",
        swap_partition_count=0,
    )
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    current_size = _root_size_evidence(current_sectors)
    planned_size = _root_size_evidence(planned.root_size)
    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    message = (
        f"the plan itself would shrink the btrfs root from {current_size} to "
        f"{planned_size}; btrfs cannot shrink it; {remedy}"
    )
    expected_message = (
        f"the plan itself would shrink the btrfs root from {current_size} to "
        f"{planned_size}; btrfs cannot shrink it; {expected_remedy}"
    )
    assert message == expected_message, reserve_shape
    assert expected_remedy in message


def test_btrfs_percentage_none_zero_reserve_whole_pool_is_swap_caused(
    tmp_path,
):
    """A whole-pool none root shrinks only because tail swap takes the pool."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="on",
        swap_disk_total_gb=32,
        swap_partition_count=8,
        partitioning={
            "root": "100%",
            "reserve_gb": 0,
            "data": {"kind": "none"},
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    expected = (
        "the btrfs root cannot be shrunk to fit swap; reduce swap_disk_total_gb "
        "to 1 GiB (the legal minimum; re-planned root 47.807 GiB "
        "(100257792 sectors)) or use a larger disk"
    )
    assert str(raised.value) == expected
    assert "percentage allocation" not in str(raised.value)


def test_btrfs_percentage_star_reserve_subvolumes_proves_percentage_headroom(tmp_path):
    """The accepted 25%/star/subvolumes plan grows when root is re-planned to 100%."""
    partitioning = {
        "root": "25%",
        "reserve_gb": "*",
        "data": {
            "kind": "subvolumes",
            "volumes": [{"name": "@cow", "mount": "/srv/cow"}],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    pool_end = layout_policy.gpt_safe_end(disk_sectors)
    planned_root_sectors = (
        (pool_end - ROOT_START) * 25 // 100 // layout_policy.ALIGN
    ) * layout_policy.ALIGN
    expected_remedy = (
        "raising partitioning.root's percentage allocation in the same change, "
        "or use a larger pool"
    )
    expected = (
        "the plan itself would shrink the btrfs root from "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)} to "
        f"{_root_size_evidence(planned_root_sectors)}; btrfs cannot shrink it; "
        f"{expected_remedy}"
    )
    assert str(raised.value) == expected
    assert expected_remedy in str(raised.value)


def test_btrfs_percentage_lvm_names_pv_size_at_actual_tail_swap_end(tmp_path):
    """A pv_size rebalance is measured against the actual pool with a tail swap."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="on",
        swap_disk_total_gb=1,
        swap_partition_count=1,
        partitioning={
            "root": "25%",
            "reserve_gb": 4,
            "data": {
                "kind": "lvm",
                "vg": "vg_data",
                "pv_size": "75%",
                "volumes": [
                    {"name": "data", "size": "*", "fs": "ext4", "mount": "/data"}
                ],
            },
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    swap_sectors = 1 * 1024 ** 3 // 512
    reserve_sectors = 4 * 1024 ** 3 // 512
    pool_end = (
        layout_policy.gpt_safe_end(disk_sectors) - swap_sectors - reserve_sectors
    )
    planned_root_sectors = (
        (pool_end - ROOT_START) * 25 // 100 // layout_policy.ALIGN
    ) * layout_policy.ALIGN
    expected_remedy = (
        "raising partitioning.root requires lowering partitioning.data.pv_size "
        "in the same change, or use a larger pool"
    )
    expected = (
        "the plan itself would shrink the btrfs root from "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)} to "
        f"{_root_size_evidence(planned_root_sectors)}; btrfs cannot shrink it; "
        f"{expected_remedy}"
    )
    assert message == expected
    assert expected_remedy in message

    actual_pool_end = (
        layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
        - layout_policy.SECTORS_PER_GIB
    )
    remedy = plan_at_pool_end(
        installer,
        partitioning={
            "root": "46%",
            "reserve_gb": 4,
            "data": {
                "kind": "lvm",
                "vg": "vg_data",
                "pv_size": "54%",
                "volumes": [
                    {"name": "data", "size": "*", "fs": "ext4", "mount": "/data"}
                ],
            },
        },
        pool_end=actual_pool_end,
    )
    assert remedy.root_size >= 20 * 1024 ** 3 // 512


def test_btrfs_percentage_partitions_rebalance_names_volume_lever(tmp_path):
    """Root 90% + a 10% partition volume grows by moving one point between them."""
    partitioning = {
        "root": "90%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {
                    "size": "10%",
                    "label": "MDT_COW",
                    "mount": "/srv/x",
                    "fs": "ext4",
                }
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    rebalanced = replace(
        spec,
        root=layout_policy.Size("percent", 9100),
        data=layout_policy.DataArea(
            "partitions",
            volumes=(
                replace(spec.data.volumes[0], size=layout_policy.Size("percent", 900)),
            ),
        ),
    )
    rebalanced_plan = layout_policy.plan_pool(
        rebalanced,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 92_119_040
    assert rebalanced_plan.root_size == 93_140_992
    assert rebalanced_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    assert "lowering the partitioning.data volume percentages" in remedy
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_lvm_rebalance_names_pv_size_lever(tmp_path):
    """Root 40% + pv_size 60% grows only when the original full LVM plan is valid."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "volumes": [
                {
                    "size": 5,
                    "name": "lv0",
                    "mount": "/srv/lv",
                    "fs": "ext4",
                }
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    pv_sectors = planned.extents[0][1]
    layout_policy.plan_lvs(
        spec.data,
        layout_policy.estimate_vg_extents(pv_sectors),
    )
    rebalanced = replace(
        spec,
        root=layout_policy.Size("percent", 4100),
        data=replace(spec.data, pv_size=layout_policy.Size("percent", 5900)),
    )
    rebalanced_plan = layout_policy.plan_pool(
        rebalanced,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 40_941_568
    assert rebalanced_plan.root_size == 41_963_520
    assert rebalanced_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size "
        "in the same change, or use a larger pool"
    )
    assert "lowering partitioning.data.pv_size" in remedy
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_partial_rebalance_uses_a_smaller_proven_step(tmp_path):
    """Root 99% + 1% grows at a half-point step, not only at the fixed one-point step."""
    partitioning = {
        "root": "99%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {"size": "1%", "label": "MDT_COW", "mount": "/srv/x", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = 101_900_000
    assert current_sectors > planned.root_size
    half_point = replace(
        spec,
        root=layout_policy.Size("percent", 9950),
        data=layout_policy.DataArea(
            "partitions",
            volumes=(
                replace(spec.data.volumes[0], size=layout_policy.Size("percent", 50)),
            ),
        ),
    )
    half_point_plan = layout_policy.plan_pool(
        half_point,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 101_330_944
    assert half_point_plan.root_size == 101_842_944
    assert half_point_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_star_partition_rebalance_names_root_raise(tmp_path):
    """A star partition absorbs a one-point root raise and proves the same-change lever."""
    partitioning = {
        "root": "25%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {"size": "*", "label": "MDT_COW", "mount": "/srv/x", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    raised = replace(spec, root=layout_policy.Size("percent", 2600))
    raised_plan = layout_policy.plan_pool(
        raised,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 25_587_712
    assert raised_plan.root_size == 26_611_712
    assert raised_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root's percentage allocation in the same change, "
        "or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_star_lvm_pv_rebalance_names_root_raise(tmp_path):
    """A star PV absorbs a one-point root raise and proves the same-change lever."""
    partitioning = {
        "root": "25%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "*",
            "volumes": [
                {"size": 5, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    raised = replace(spec, root=layout_policy.Size("percent", 2600))
    raised_plan = layout_policy.plan_pool(
        raised,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 25_587_712
    assert raised_plan.root_size == 26_611_712
    assert raised_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root's percentage allocation in the same change, "
        "or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_rebalance_lowers_only_one_competing_volume(tmp_path):
    """Root 90% + two 5% volumes grows by lowering one volume, not both."""
    partitioning = {
        "root": "90%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {"size": "5%", "label": "A", "mount": "/data/a", "fs": "ext4"},
                {"size": "5%", "label": "B", "mount": "/data/b", "fs": "ext4"},
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    one_volume_lowered = replace(
        spec,
        root=layout_policy.Size("percent", 9100),
        data=layout_policy.DataArea(
            "partitions",
            volumes=(
                replace(spec.data.volumes[0], size=layout_policy.Size("percent", 400)),
                spec.data.volumes[1],
            ),
        ),
    )
    lowered_plan = layout_policy.plan_pool(
        one_volume_lowered,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert planned.root_size == 92_119_040
    assert lowered_plan.root_size == 93_140_992
    assert lowered_plan.root_size > planned.root_size

    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_advice_must_reach_the_root_on_disk(tmp_path):
    """A volume edit that grows past the plan but not to the installed root is not advice."""
    partitioning = {
        "root": "99.50%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {"size": "0.14%", "label": "A", "mount": "/d/a", "fs": "ext4"},
                {"size": "0.14%", "label": "B", "mount": "/d/b", "fs": "ext4"},
                {"size": "*", "label": "C", "mount": "/d/c", "fs": "ext4"},
            ],
        },
    }
    _, _, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=101_883_904,
    )
    assert planned.root_size == 101_842_944
    assert remedy == (
        "raising partitioning.root's percentage allocation in the same change, "
        "or use a larger pool"
    )
    assert "lowering the partitioning.data volume percentages" not in remedy


def test_btrfs_percentage_joint_reduction_spreads_ten_volumes_above_their_floors(tmp_path):
    """The joint candidate spreads the needed edit instead of flooring its first volume."""
    partitioning = {
        "root": "90%",
        "reserve_gb": 0,
        "data": {
            "kind": "partitions",
            "volumes": [
                {
                    "size": "1%",
                    "label": f"V{index}",
                    "mount": f"/data/v{index}",
                    "fs": "ext4",
                }
                for index in range(10)
            ],
        },
    }
    _, spec, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=93_500_000,
    )
    assert planned.root_size == 92_119_040
    assert remedy == (
        "raising partitioning.root requires lowering the partitioning.data "
        "volume percentages in the same change, or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy

    pool_end = layout_policy.gpt_safe_end(50 * 1024 ** 3 // 512)
    joint = installer_module._partition_joint_rebalance_trial(
        spec,
        step=140,
        minimum_bp_by_index=installer_module._partition_percentage_floors(
            spec,
            root_start=ROOT_START,
            pool_end=pool_end,
        ),
    )
    assert joint is not None
    assert [volume.size.value for volume in joint.data.volumes] == [86] * 10

    spread = replace(
        joint,
        root=layout_policy.Size("percent", 9140),
    )
    spread_plan = layout_policy.plan_pool(
        spread,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=93_500_000,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert spread_plan.root_size == 93_550_592
    assert spread_plan.root_size >= 93_500_000
    assert all(
        length >= layout_policy.MIN_SECTORS["ext4"]
        for _start, length in spread_plan.extents
    )


def test_btrfs_percentage_reserve_is_searched_jointly_with_root_and_volume(tmp_path):
    """A reserve/root/volume witness wins before the larger-pool fallback."""
    partitioning = {
        "root": "95%",
        "reserve_gb": 4,
        "data": {
            "kind": "partitions",
            "volumes": [
                {"size": "5%", "label": "A", "mount": "/d/a", "fs": "ext4"}
            ],
        },
    }
    _, spec, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=10,
        current_sectors=20_000_000,
        root_start=2048,
    )
    assert planned.root_size == 11_948_032
    assert remedy == (
        "raising partitioning.root, lowering partitioning.reserve_gb, and "
        "lowering the partitioning.data volume percentages in the same change, "
        "or use a larger pool"
    )

    witness = replace(
        spec,
        root=layout_policy.Size("percent", 9895),
        reserve=layout_policy.Size("gib", 0),
        data=layout_policy.DataArea(
            "partitions",
            volumes=(
                replace(
                    spec.data.volumes[0],
                    size=layout_policy.Size("percent", 105),
                ),
            ),
        ),
    )
    witness_plan = layout_policy.plan_pool(
        witness,
        root_start=2048,
        pool_end=layout_policy.gpt_safe_end(10 * 1024 ** 3 // 512),
        root_current_size=20_000_000,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert witness_plan.root_size == 20_746_240
    assert witness_plan.root_size >= 20_000_000


def test_btrfs_percentage_fallback_bound_is_derived_from_the_full_grid(
    tmp_path, monkeypatch
):
    """Derive and pin the exhausted grid bound on its maximising shapes."""
    disk_gib = 20_000
    root_start = 2048
    pool_end = layout_policy.gpt_safe_end(disk_gib * 1024 ** 3 // 512)
    real_plan_pool = layout_policy.plan_pool
    fallback = "use a larger pool to grow the percentage root"
    boundary_sectors = 41_938_841_600
    cases = (
        # The executable maximum: 8 families x 9,999 basis points + 1.
        ("minimum-root", "0.01%", "99.99%", 1, 4_192_256, 79_991, 79_993),
        # preserve_root_size_gb=4 requires the next legal root, 0.03%.
        ("4-gib-floor", "0.03%", "99.97%", 4, 12_580_864, 79_975, 79_977),
        # Existing non-maximal evidence: a 1% root leaves only 9,900 steps.
        ("one-percent-non-maximal", "1%", "99%", 4, 419_407_872, 79_199, 79_201),
    )
    for name, root, pv_size, preserve_gib, planned_root, accepted_calls, exhausted_calls in cases:
        partitioning = {
            "root": root,
            "reserve_gb": 1,
            "data": {
                "kind": "lvm",
                "vg": "vg0",
                "pv_size": pv_size,
                "vg_free_gib": 1,
                "volumes": [
                    {"name": "fixed", "size": 1, "mount": "/srv/fixed", "fs": "ext4"},
                    *[
                        {"name": f"pct{index}", "size": "8%", "fs": "none"}
                        for index in range(1, 11)
                    ],
                    {"name": "star", "size": "*", "mount": "/srv/star", "fs": "ext4"},
                ],
            },
        }
        spec = layout_policy.parse_partitioning(partitioning)
        candidates = installer_module._percentage_raise_candidates(
            spec,
            root_start=root_start,
            pool_end=pool_end,
        )
        family_counts = Counter(label for label, _candidate in candidates)
        families = len(family_counts)
        basis_points = installer_module._PERCENTAGE_ROOT_BP_LIMIT - spec.root.value
        assert families <= 8, name
        assert max(family_counts.values()) == basis_points, name
        assert len(candidates) == families * basis_points, name
        assert exhausted_calls == families * basis_points + 1, name

        case_dir = tmp_path / name
        case_dir.mkdir()
        for offset, expected_calls in ((0, accepted_calls), (1, exhausted_calls)):
            current_sectors = boundary_sectors + offset
            planned = real_plan_pool(
                spec,
                root_start=root_start,
                pool_end=pool_end,
                root_current_size=current_sectors,
                min_root_sectors=preserve_gib * 1024 ** 3 // 512,
            )
            assert planned.root_size == planned_root, name
            assert current_sectors > planned.root_size, name

            installer, _ = make_btrfs_case_b_installer(
                case_dir / str(current_sectors),
                disk_facts=(
                    disk_gib * 1024 ** 3 // 512,
                    root_start,
                    current_sectors,
                ),
                preserve_root_size_gb=preserve_gib,
                swap_policy="off",
                swap_disk_total_gb=None,
                swap_partition_count=0,
                partitioning=partitioning,
            )
            calls = 0

            def counting_plan_pool(*args, **kwargs):
                nonlocal calls
                calls += 1
                return real_plan_pool(*args, **kwargs)

            monkeypatch.setattr(layout_policy, "plan_pool", counting_plan_pool)
            remedy = installer._btrfs_percentage_root_raise_remedy(
                spec,
                root_start=root_start,
                pool_end=pool_end,
                current_sectors=current_sectors,
                planned_sectors=planned.root_size,
            )

            assert calls == expected_calls, name
            if offset:
                assert remedy == fallback, name
            else:
                assert remedy != fallback, name
            monkeypatch.setattr(layout_policy, "plan_pool", real_plan_pool)

    project = Path(__file__).resolve().parents[2]
    for name in ("CHANGES.md", "TODO.md"):
        text = (project / name).read_text(encoding="utf-8")
        assert "79,993" in text, name
        assert "79,977" in text, name
        assert "79,199" in text, name
        assert "79,201" in text, name
        assert "non-maximal" in text, name
        assert "8 * 9,999 + 1 = 79,993" in text, name
        assert "8 * 9,997 + 1 = 79,977" in text, name
        assert "root_size=4,192,256" in text, name
        assert "root_size=12,580,864" in text, name
        assert "current_sectors=41,938,841,600" in text, name
        assert "current_sectors=41,938,841,601" in text, name
        assert "79,201-call exhaustion path is the worst case" not in text, name
        assert "64,001" not in text, name


def test_btrfs_percentage_root_and_reserve_are_named_together(tmp_path):
    """A root raise that only fits at zero reserve names both edits."""
    partitioning = {
        "root": "25%",
        "reserve_gb": 25,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "*",
            "volumes": [{"size": "*", "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}],
        },
    }
    _, _, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=30 * 1024 ** 3 // 512,
    )
    assert planned.root_size < 30 * 1024 ** 3 // 512
    assert remedy == (
        "raising partitioning.root and lowering partitioning.reserve_gb in the "
        "same change, or use a larger pool"
    )


def test_btrfs_percentage_lvm_fixed_lv_is_searched_as_a_joint_edit(tmp_path):
    """The 21 GiB shape needs a root/PV rebalance plus an LV reduction to reach current."""
    partitioning = {
        "root": "59.60%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "40.40%",
            "volumes": [
                {"size": 8, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    _, _, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=21,
        current_sectors=31_457_280,
    )
    assert planned.root_size == 24_756_224
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size and "
        "the partitioning.data LVM volume sizes in the same change, or use a larger pool"
    )
    assert "use a larger pool to grow the percentage root" not in remedy


def test_btrfs_percentage_lvm_reduced_candidate_actually_lowers_the_fixed_lv(tmp_path):
    """The lvm-volume-sizes advice carries an LV edit and both planners accept it."""
    partitioning = {
        "root": "59.60%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "40.40%",
            "volumes": [
                {"size": 8, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    installer, spec, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=21,
        current_sectors=31_457_280,
    )
    assert planned.root_size == 24_756_224
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size and "
        "the partitioning.data LVM volume sizes in the same change, or use a larger pool"
    )

    nominal = replace(
        spec,
        root=layout_policy.Size("percent", 7580),
        data=replace(spec.data, pv_size=layout_policy.Size("percent", 2420)),
    )
    reduced = installer._lvm_volume_reduction_candidate(
        nominal,
        root_start=ROOT_START,
        pool_end=layout_policy.gpt_safe_end(21 * 1024 ** 3 // 512),
        current_sectors=31_457_280,
    )
    assert reduced is not None
    assert reduced.data.volumes[0].size == layout_policy.Size("gib", 1)
    reduced_plan = layout_policy.plan_pool(
        reduced,
        root_start=ROOT_START,
        pool_end=layout_policy.gpt_safe_end(21 * 1024 ** 3 // 512),
        root_current_size=31_457_280,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert reduced_plan.root_size >= 31_457_280
    layout_policy.plan_lvs(
        reduced.data,
        layout_policy.estimate_vg_extents(reduced_plan.extents[0][1]),
    )


def test_btrfs_percentage_lvm_vg_free_names_pv_and_free_reductions(tmp_path):
    """The vg_free_gib sentence names the PV edit its accepted candidate also performs."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "vg_free_gib": 1,
            "volumes": [
                {"size": 29, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    _, _, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=41_500_000,
    )
    assert planned.root_size == 40_941_568
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size and "
        "partitioning.data.vg_free_gib in the same change, or use a larger pool"
    )


def test_btrfs_percentage_lvm_volume_and_free_names_every_edit(tmp_path):
    """The combined LVM sentence names the PV, LV-size and vg-free edits."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "vg_free_gib": 1,
            "volumes": [
                {
                    "size": 2,
                    "name": f"lv{index}",
                    "mount": f"/srv/lv{index}",
                    "fs": "ext4",
                }
                for index in range(29)
            ],
        },
    }
    _, _, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=41_500_000,
    )
    assert planned.root_size == 40_941_568
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size, "
        "the partitioning.data LVM volume sizes, and partitioning.data.vg_free_gib "
        "in the same change, or use a larger pool"
    )


def test_btrfs_percentage_lvm_pv_size_uses_an_integer_root_step(tmp_path):
    """A 55-basis-point root/PV edit reaches current where the old 50-bp ladder missed it."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "volumes": [
                {"size": 29, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    _, spec, planned, remedy = _percentage_remedy_case(
        tmp_path,
        partitioning=partitioning,
        disk_gib=50,
        current_sectors=41_500_000,
    )
    assert planned.root_size == 40_941_568
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size "
        "in the same change, or use a larger pool"
    )
    witness = replace(
        spec,
        root=layout_policy.Size("percent", 4055),
        data=replace(spec.data, pv_size=layout_policy.Size("percent", 5945)),
    )
    witness_plan = layout_policy.plan_pool(
        witness,
        root_start=ROOT_START,
        pool_end=layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512),
        root_current_size=41_500_000,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert witness_plan.root_size == 41_504_768
    layout_policy.plan_lvs(
        witness.data,
        layout_policy.estimate_vg_extents(witness_plan.extents[0][1]),
    )


def test_btrfs_percentage_remedy_rejects_a_non_shrinking_call(tmp_path):
    """The private helper fails loudly if its production precondition is broken."""
    installer, spec, planned, _ = _percentage_remedy_case(
        tmp_path,
        partitioning={
            "root": "99%",
            "reserve_gb": 0,
            "data": {
                "kind": "partitions",
                "volumes": [
                    {"size": "1%", "label": "A", "mount": "/d/a", "fs": "ext4"}
                ],
            },
        },
        disk_gib=50,
        current_sectors=101_900_000,
    )
    with pytest.raises(ValueError, match="requires a shrinking plan"):
        installer._btrfs_percentage_root_raise_remedy(
            spec,
            root_start=ROOT_START,
            pool_end=layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512),
            current_sectors=planned.root_size,
            planned_sectors=planned.root_size,
        )


def test_btrfs_percentage_lvm_rejects_pv_size_advice_when_plan_lvs_fails(
    tmp_path, monkeypatch
):
    """Pool geometry alone cannot certify pv_size advice when LVs no longer fit."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "volumes": [
                {"size": 29, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    pv_sectors = planned.extents[0][1]
    layout_policy.plan_lvs(
        spec.data,
        layout_policy.estimate_vg_extents(pv_sectors),
    )

    calls = []

    def rejecting_plan_lvs(area, vg_extents):
        calls.append(vg_extents)
        raise layout_policy.LayoutPolicyError(
            "LV sizes (29.00 GiB) exceed the VG (28.79 GiB)"
        )

    monkeypatch.setattr(layout_policy, "plan_lvs", rejecting_plan_lvs)
    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert calls
    assert remedy == "use a larger pool to grow the percentage root"
    assert "pv_size" not in remedy


def test_btrfs_percentage_lvm_names_only_a_valid_full_plan(tmp_path, monkeypatch):
    """A smaller proven PV step is named only after plan_lvs accepts its full plan."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "volumes": [
                {"size": 29, "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=0,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    current_sectors = _shrinking_current(planned)
    real_plan_lvs = layout_policy.plan_lvs
    checked = []

    def checking_plan_lvs(area, vg_extents):
        checked.append(vg_extents)
        return real_plan_lvs(area, vg_extents)

    monkeypatch.setattr(layout_policy, "plan_lvs", checking_plan_lvs)
    remedy = installer._btrfs_percentage_root_raise_remedy(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        current_sectors=current_sectors,
        planned_sectors=planned.root_size,
    )
    assert remedy == (
        "raising partitioning.root requires lowering partitioning.data.pv_size "
        "in the same change, or use a larger pool"
    )
    chosen = replace(
        spec,
        root=layout_policy.Size("percent", 4050),
        data=replace(spec.data, pv_size=layout_policy.Size("percent", 5950)),
    )
    chosen_plan = layout_policy.plan_pool(
        chosen,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    assert chosen_plan.root_size > planned.root_size
    layout_policy.plan_lvs(
        chosen.data,
        layout_policy.estimate_vg_extents(chosen_plan.extents[0][1]),
    )
    assert checked


def test_btrfs_percentage_sized_lv_is_a_valid_plan(tmp_path):
    """LVM volumes accept percent sizes and render an ``-l`` percentage plan."""
    partitioning = {
        "root": "40%",
        "reserve_gb": 0,
        "data": {
            "kind": "lvm",
            "vg": "vg0",
            "pv_size": "60%",
            "volumes": [
                {"size": "10%", "name": "lv0", "mount": "/srv/lv", "fs": "ext4"}
            ],
        },
    }
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning=partitioning,
    )
    spec = layout_policy.parse_partitioning(partitioning)
    pool_end = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    current_sectors = 20 * 1024 ** 3 // 512
    planned = layout_policy.plan_pool(
        spec,
        root_start=ROOT_START,
        pool_end=pool_end,
        root_current_size=current_sectors,
        min_root_sectors=4 * 1024 ** 3 // 512,
    )
    lv_plans = layout_policy.plan_lvs(
        spec.data,
        layout_policy.estimate_vg_extents(planned.extents[0][1]),
    )
    assert lv_plans[0].args[0] == "-l"
    assert lv_plans[0].args[1].isdigit()


def test_btrfs_fixed_root_refusal_names_allocation_or_disk_fix_when_root_alone_fails(tmp_path):
    """The raised root fails with 29 GiB data; the message must not present it as the fix."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning={
            "root": 10,
            "reserve_gb": "*",
            "data": {
                "kind": "partitions",
                "volumes": [{"size": 29, "fs": "ext4", "label": "BL30_DATA", "mount": "/data"}],
            },
        },
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    assert "the plan itself would shrink the btrfs root" in message
    assert (
        f"raising partitioning.root to the current "
        f"{_root_size_evidence(20 * 1024 ** 3 // 512)}"
    ) in message
    assert "raise partitioning.root to at least" not in message
    assert "over-allocates the pool" in message
    assert "plan_pool" in message
    assert "partitioning.data" in message
    assert "partitioning.reserve_gb" in message
    assert "larger disk" in message

    with pytest.raises(layout_policy.LayoutPolicyError, match="over-allocates the pool"):
        plan_at_pool_end(
            installer,
            partitioning={
                "root": 20,
                "reserve_gb": "*",
                "data": {
                    "kind": "partitions",
                    "volumes": [{"size": 29, "fs": "ext4", "label": "BL30_DATA", "mount": "/data"}],
                },
            },
        )
    accepted = plan_at_pool_end(
        installer,
        partitioning={
            "root": 20,
            "reserve_gb": "*",
            "data": {
                "kind": "partitions",
                "volumes": [{"size": 19, "fs": "ext4", "label": "BL30_DATA", "mount": "/data"}],
            },
        },
    )
    assert accepted.root_size >= 20 * 1024 ** 3 // 512


def test_btrfs_swap_remedy_uses_swap_off_when_minimum_swap_still_shrinks(tmp_path):
    """A 1 GiB swap re-plan still shrinks; the emitted off-policy re-plan is accepted."""
    current_sectors = 102_100_000
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            current_sectors,
        ),
        preserve_root_size_gb=4,
        swap_policy="on",
        swap_disk_total_gb=1,
        swap_partition_count=1,
        partitioning={"root": "*", "reserve_gb": 0},
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    assert "reduce swap_disk_total_gb to 1 GiB (the legal minimum)" in message
    assert "still leaves root at" in message
    assert 'set swap_policy: "off"' in message
    assert "larger disk" in message

    boundary = layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
    minimum_swap = layout_policy.SECTORS_PER_GIB
    minimum = plan_at_pool_end(installer, pool_end=boundary - minimum_swap)
    swap_off = plan_at_pool_end(
        installer,
        pool_end=boundary,
        swap_policy="off",
        swap_partition_count=0,
    )
    assert minimum.root_size < current_sectors
    assert swap_off.root_size >= current_sectors


def test_btrfs_star_root_shrink_uses_the_star_remedy(tmp_path):
    """A star root with fixed data/reserve demand needs less allocation or more disk when swap removal is insufficient."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        swap_disk_total_gb=1,
        swap_partition_count=1,
        partitioning={"root": "*", "reserve_gb": 35},
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    pool_end = (
        layout_policy.gpt_safe_end(disk_sectors) - 1 * 1024 ** 3 // 512
    )
    planned_root_sectors = pool_end - ROOT_START - 35 * 1024 ** 3 // 512
    assert message == BTRFS_PLAN_ROOT_SHRINK_STAR_REFUSAL.format(
        current_size=_root_size_evidence(20 * 1024 ** 3 // 512),
        planned_size=_root_size_evidence(planned_root_sectors),
    )


def test_btrfs_swap_less_plan_pool_error_is_plan_caused(tmp_path, monkeypatch):
    """A swap-less layout that cannot be planned proves the shrink is plan-caused, not swap-caused."""
    calls = 0
    real_plan_pool = layout_policy.plan_pool

    def failing_counterfactual(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise layout_policy.LayoutPolicyError("swap-less plan does not fit")
        return real_plan_pool(*args, **kwargs)

    monkeypatch.setattr(layout_policy, "plan_pool", failing_counterfactual)
    installer, _ = make_btrfs_case_b_installer(tmp_path)
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan()
    message = str(raised.value)
    disk_sectors = DISK_GIB * 1024 ** 3 // 512
    pool_end = (
        layout_policy.gpt_safe_end(disk_sectors) - 32 * 1024 ** 3 // 512
    )
    planned_root_sectors = pool_end - ROOT_START
    assert message == BTRFS_PLAN_ROOT_SHRINK_STAR_REFUSAL.format(
        current_size=_root_size_evidence(45 * 1024 ** 3 // 512),
        planned_size=_root_size_evidence(planned_root_sectors),
    )


def test_btrfs_fixed_root_shrink_names_the_plan_cause_at_the_decision_point(tmp_path):
    """Pre-supplied facts bypass the probe, so only the decision-point guard can raise here."""
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning={"root": 10, "reserve_gb": "*"},
    )
    installer._disk_facts = lambda: (
        DISK_GIB * 1024 ** 3 // 512,
        ROOT_START,
        20 * 1024 ** 3 // 512,
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    assert message == BTRFS_PLAN_ROOT_SHRINK_FIXED_REFUSAL.format(
        current_size=_root_size_evidence(20 * 1024 ** 3 // 512),
        planned_size=_root_size_evidence(10 * 1024 ** 3 // 512),
        remedy=(
            "raise partitioning.root to at least the current "
            f"{_root_size_evidence(20 * 1024 ** 3 // 512)}"
        ),
    )
    assert "dumpe2fs" not in message
    assert "block size" not in message


def test_btrfs_fixed_root_raise_replans_against_actual_tail_swap_pool(tmp_path, monkeypatch):
    """A 4 GiB tail accepts the raised root, so every re-plan uses that installed boundary."""
    calls = []
    real_plan_pool = layout_policy.plan_pool

    def counting_plan_pool(*args, **kwargs):
        calls.append(kwargs["pool_end"])
        return real_plan_pool(*args, **kwargs)

    monkeypatch.setattr(layout_policy, "plan_pool", counting_plan_pool)
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            20 * 1024 ** 3 // 512,
        ),
        preserve_root_size_gb=4,
        swap_policy="on",
        swap_disk_total_gb=4,
        swap_partition_count=1,
        partitioning={"root": 10, "reserve_gb": "*"},
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    assert "the plan itself would shrink the btrfs root" in message
    actual_pool_end = (
        layout_policy.gpt_safe_end(DISK_GIB * 1024 ** 3 // 512)
        - 4 * 1024 ** 3 // 512
    )
    remedy = plan_at_pool_end(
        installer,
        partitioning={"root": 20, "reserve_gb": "*"},
        pool_end=actual_pool_end,
    )
    assert remedy.root_size >= 20 * 1024 ** 3 // 512
    assert message.endswith(
        f"raise partitioning.root to at least the current {_root_size_evidence(20 * 1024 ** 3 // 512)}"
    )
    assert calls == [actual_pool_end, actual_pool_end, actual_pool_end]


def test_btrfs_root_sizes_one_mib_apart_render_distinctly(tmp_path):
    """Three decimal GiB plus raw sectors must distinguish a 1 MiB shrink."""
    one_mib_sectors = 1024 ** 2 // 512
    current_sectors = 20 * 1024 ** 3 // 512 + one_mib_sectors
    installer, _ = make_btrfs_case_b_installer(
        tmp_path,
        disk_facts=(
            DISK_GIB * 1024 ** 3 // 512,
            ROOT_START,
            current_sectors,
        ),
        swap_policy="off",
        swap_disk_total_gb=None,
        swap_partition_count=0,
        partitioning={"root": 20, "reserve_gb": "*"},
    )
    with pytest.raises(InstallerError) as raised:
        installer._resolve_swap_plan(
            root_safety_facts=(4096, 2_000_000, 8 * 1024 ** 3),
        )
    message = str(raised.value)
    assert message == BTRFS_PLAN_ROOT_SHRINK_FIXED_REFUSAL.format(
        current_size=_root_size_evidence(current_sectors),
        planned_size=_root_size_evidence(20 * 1024 ** 3 // 512),
        remedy=(
            "raise partitioning.root to at least the current "
            f"{_root_size_evidence(current_sectors)}"
        ),
    )
    assert "20.001 GiB (41945088 sectors)" in message
    assert "20.000 GiB (41943040 sectors)" in message


def test_btrfs_root_filesystem_facts_refuses_before_the_dry_run_placeholder(tmp_path):
    """The probe boundary independently refuses btrfs instead of inventing ext filesystem facts."""
    installer, actions = make_btrfs_case_b_installer(tmp_path)
    actions.dry_run = True
    with pytest.raises(InstallerError) as raised:
        installer._root_filesystem_facts()
    assert str(raised.value) == BTRFS_ROOT_SHRINK_REFUSAL
    assert not any(
        Path(action.argv[0]).name in {"dumpe2fs", "resize2fs"}
        for action in actions.planned
    )


def test_ext4_root_shrink_probe_runs_both_tools_before_the_existing_minimum_error(tmp_path):
    """Positive control: ext4 keeps both exact commands and its existing resize2fs -P error."""
    installer, actions = make_case_b_installer(tmp_path)
    actions.outputs[("/usr/sbin/resize2fs", "-P", "/dev/vda3")] = (
        "resize2fs 1.47.0 (5-Feb-2023)\n"
    )
    with pytest.raises(
        InstallerError,
        match="could not determine minimum root filesystem size from resize2fs -P",
    ):
        installer._root_filesystem_facts()
    probes = [
        action.argv
        for action in actions.planned
        if Path(action.argv[0]).name in {"dumpe2fs", "resize2fs"}
    ]
    assert probes == [
        ("/usr/sbin/dumpe2fs", "-h", "/dev/vda3"),
        ("/usr/sbin/resize2fs", "-P", "/dev/vda3"),
    ]


# --- _plan_root_shrink: Case A (no-op) -------------------------------------

def test_plan_root_shrink_is_noop_when_free_space_already_covers_swap(tmp_path):
    installer, actions = make_case_a_installer(tmp_path)
    installer._plan_root_shrink()
    state = StateStore(installer.config.state_dir).load()
    assert state["steps"]["root_shrink"] == {
        "status": "not_needed",
        "detail": "existing free space already covers the planned swap shape",
    }
    assert "/etc/vbpub/root-shrink-plan.env" not in actions.files
    assert "/etc/initramfs-tools/hooks/vbpub-root-shrink" not in actions.files


# --- _plan_root_shrink: Case B (hook install) ------------------------------

def test_plan_root_shrink_installs_hook_when_disk_lacks_space(tmp_path):
    installer, actions = make_case_b_installer(tmp_path)
    installer._plan_root_shrink()

    state = StateStore(installer.config.state_dir).load()
    step = state["steps"]["root_shrink"]
    assert step["status"] == "planned"

    env_content = actions.files["/etc/vbpub/root-shrink-plan.env"].decode()
    fields = dict(line.split("=", 1) for line in env_content.splitlines() if line)
    assert fields["DEVICE"] == "/dev/vda3"
    assert fields["DISK"] == "/dev/vda"
    assert fields["SFDISK_PLAN"] == "/etc/vbpub/root-shrink-plan.sfdisk"
    target_sectors = int(fields["TARGET_SECTORS"])
    target_blocks = int(fields["TARGET_BLOCKS"])
    assert 0 < target_sectors < ROOT_SECTORS  # genuinely shrinks, never a no-op or growth
    assert target_blocks == target_sectors * 512 // 4096

    plan_text = actions.files["/etc/vbpub/root-shrink-plan.sfdisk"].decode()
    assert f"size={target_sectors}" in plan_text
    assert plan_text.count("type=0657fd6d") == 8  # 8 swap partitions appended, per config

    hook = actions.files["/etc/initramfs-tools/hooks/vbpub-root-shrink"].decode()
    assert "copy_exec /usr/sbin/sfdisk /usr/sbin/sfdisk" in hook
    # Regression, 2026-09-09 (r1002 round 4): resize2fs is NOT bundled
    # automatically by e2fsprogs's own initramfs-tools hook the way
    # e2fsck is -- it must be copy_exec'd explicitly here, or the
    # premount hook's `resize2fs -P "$DEVICE"` fails as "not found" at
    # boot and the whole shrink silently no-ops (confirmed live via
    # lsinitramfs on the real, booted initrd).
    assert "copy_exec /usr/sbin/resize2fs /usr/sbin/resize2fs" in hook
    premount = actions.files["/etc/initramfs-tools/scripts/local-premount/vbpub-root-shrink"].decode()
    assert "/etc/vbpub/root-shrink-plan.env" in premount
    assert premount.startswith("#!/bin/sh\n")

    update_initramfs_calls = [a for a in actions.planned if a.argv[:2] == ("/usr/sbin/update-initramfs", "-u")]
    assert update_initramfs_calls
    # Regression, 2026-09-09: a bare `-u` only rebuilds the CURRENTLY
    # RUNNING kernel's initrd -- live-confirmed on r1002 that a newer
    # kernel can get installed earlier in stage1 (an ordinary apt
    # dependency pull) and GRUB's reboot then boots THAT kernel's own,
    # separately-generated, hookless initrd, silently no-opping the whole
    # shrink with zero disk change and no logged failure. Must be `-k all`
    # so every installed kernel's initrd gets the hook, regardless of
    # which one is running now or which one GRUB ultimately boots.
    assert update_initramfs_calls[0].argv == ("/usr/sbin/update-initramfs", "-u", "-k", "all")


def test_plan_root_shrink_treats_preserve_root_size_as_a_floor_not_a_target(tmp_path):
    # The disk-maximizing policy leaves ~16.8 GiB after the explicit 32 GiB
    # swap target. preserve_root_size_gb=10 is a refusal floor, not a target.
    installer, actions = make_case_b_installer(tmp_path)
    installer._plan_root_shrink()
    env_content = actions.files["/etc/vbpub/root-shrink-plan.env"].decode()
    fields = dict(line.split("=", 1) for line in env_content.splitlines() if line)
    target_gib = int(fields["TARGET_SECTORS"]) * 512 / 1024 ** 3
    assert target_gib > 10


def test_plan_root_shrink_refuses_when_preserve_is_smaller_than_filesystem_minimum(tmp_path):
    # preserve_root_size_gb=1 GiB is far below the fixture's real minimum
    # (~7.8 GiB with margin) -- CASE-B-ROOT-SHRINK-DESIGN.md's "always
    # verify at runtime, refuse if it doesn't fit" rule: this must refuse
    # outright, never silently target a larger size than configured
    # (adversarial review finding -- an earlier version of this test
    # asserted the silent-clamp behavior as correct, which was itself the
    # bug: nothing told the operator preserve_root_size_gb was overridden).
    installer, actions = make_case_b_installer(
        tmp_path, preserve_root_size_gb=1, swap_disk_total_gb=45
    )
    # Since the layout policy (NC-12) the generic root minimum (20% of the disk) refuses this shrink first; the
    # filesystem-minimum refusal stays behind it as the second guard. Either way: refuse, write nothing.
    with pytest.raises(RuntimeError, match="root filesystem minimum plus 256 MiB|below the minimum of 10 GiB"):
        installer._plan_root_shrink()
    assert "/etc/vbpub/root-shrink-plan.env" not in actions.files


def test_plan_root_shrink_raises_when_disk_still_lacks_space_after_shrink(tmp_path):
    installer, _ = make_case_b_installer(tmp_path, swap_disk_total_gb=10240)
    with pytest.raises(RuntimeError, match="no usable space for a positive-size root"):
        installer._plan_root_shrink()


def test_plan_root_shrink_refuses_a_noop_or_growing_target(tmp_path):
    # preserve_root_size_gb larger than the CURRENT root -- the computed
    # target would not actually shrink anything.
    installer, _ = make_case_b_installer(tmp_path, preserve_root_size_gb=1000)
    with pytest.raises(RuntimeError, match="below the minimum"):
        installer._plan_root_shrink()


def test_plan_root_shrink_refuses_swap_count_over_gpt_limit(tmp_path):
    # Direct Config construction bypasses the public <=64 schema check; the
    # planner still refuses a layout that cannot fit GPT partition numbers.
    installer, _ = make_case_b_installer(tmp_path, swap_disk_total_gb=1, swap_partition_count=2048)
    with pytest.raises(RuntimeError, match="GPT partition-number limit"):
        installer._plan_root_shrink()


def test_plan_root_shrink_refuses_zero_swap_count_explicitly(tmp_path):
    # Direct Config construction bypasses the public >=1 schema check; this
    # must fail as a clear policy error rather than a division-by-zero.
    installer, _ = make_case_b_installer(tmp_path, swap_partition_count=0)
    with pytest.raises(RuntimeError, match="swap_partition_count must be at least one"):
        installer._plan_root_shrink()


def test_root_filesystem_facts_raises_when_block_size_unparseable(tmp_path):
    installer, actions = make_case_b_installer(tmp_path)
    actions.outputs[("/usr/sbin/dumpe2fs", "-h", "/dev/vda3")] = "Filesystem volume name:   <none>\n"
    with pytest.raises(RuntimeError, match="block size"):
        installer._root_filesystem_facts()


def test_root_filesystem_facts_raises_when_minimum_size_unparseable(tmp_path):
    installer, actions = make_case_b_installer(tmp_path)
    actions.outputs[("/usr/sbin/resize2fs", "-P", "/dev/vda3")] = "resize2fs 1.47.0 (5-Feb-2023)\n"
    with pytest.raises(RuntimeError, match="minimum root filesystem size"):
        installer._root_filesystem_facts()


# --- show_plan() / _resolve_swap_plan ---------------------------------------

def test_show_plan_falls_back_to_shrink_plan_instead_of_crashing(tmp_path):
    """Adversarial-review regression, 2026-09-08: show_plan() used to call
    _plan_swap_partitions() directly and unguarded -- for a Case B disk
    (root already fills the disk, no free space for swap) this raised
    "disk lacks space for known swap shape" straight out of show_plan(),
    which install() calls (via _initial_report_message()) BEFORE its own
    try/except around _stage1(). That crash happened on a real live host:
    no "Install FAILED" notification was ever sent (nothing wraps this
    call), and state.json was never even marked "failed" -- a completely
    silent death. show_plan() must now resolve the SAME shrink-aware plan
    _plan_root_shrink() would, purely as a preview with no side effects."""
    installer, actions = make_case_b_installer(tmp_path)
    plan = installer.show_plan()  # must not raise
    assert plan["new_root_size_sectors"] < ROOT_SECTORS  # a real shrink is reflected
    assert len(plan["swap_partitions"]) == 8
    # no side effects: a preview must not install the actual shrink hook
    assert "/etc/initramfs-tools/hooks/vbpub-root-shrink" not in actions.files
    assert "/etc/vbpub/root-shrink-plan.env" not in actions.files


def test_show_plan_matches_plan_root_shrink_target(tmp_path):
    """The preview and the real plan _plan_root_shrink() installs a hook
    for must agree on the target root size and swap layout -- otherwise
    the Telegram "Install plan" message would mislead the operator about
    what's actually about to happen."""
    installer, _ = make_case_b_installer(tmp_path)
    plan = installer.show_plan()
    partitions, target_root_sectors, shrink_needed = installer._resolve_swap_plan()
    assert shrink_needed is True
    assert plan["new_root_size_sectors"] == target_root_sectors
    assert [(swap["start"], swap["sectors"]) for swap in plan["swap_partitions"]] == partitions


def test_show_plan_case_a_unaffected(tmp_path):
    installer, _ = make_case_a_installer(tmp_path)
    plan = installer.show_plan()
    _partitions, new_root_size, shrink_needed = installer._resolve_swap_plan()
    assert shrink_needed is False
    assert plan["new_root_size_sectors"] == new_root_size


# --- _verify_and_apply_root_shrink ------------------------------------------

def _seed_root_shrink_step(installer: Installer, status: str, detail: str = "") -> None:
    StateStore(installer.config.state_dir).mark_step("root_shrink", status, detail)


def test_verify_root_shrink_noop_when_no_step_recorded(tmp_path):
    installer, actions = make_case_a_installer(tmp_path)
    # False -> _stage2() must still call _apply_known_swap_shape() normally.
    assert installer._verify_and_apply_root_shrink() is False
    state = StateStore(installer.config.state_dir).load()
    assert "root_shrink" not in state["steps"]


def test_verify_root_shrink_noop_when_step_not_planned(tmp_path):
    installer, actions = make_case_a_installer(tmp_path)
    _seed_root_shrink_step(installer, "not_needed", "existing free space already covers the planned swap shape")
    assert installer._verify_and_apply_root_shrink() is False
    state = StateStore(installer.config.state_dir).load()
    assert state["steps"]["root_shrink"]["status"] == "not_needed"  # untouched


def _patch_plan_env(monkeypatch, content: str) -> None:
    """_verify_and_apply_root_shrink() reads the fixed real path
    /etc/vbpub/root-shrink-plan.env directly (same established pattern as
    _detect_release()'s os-release read and resume()'s credential-file reads
    -- a raw Path(...) gated by `not self.actions.dry_run`, not something
    HostActions wraps). Patch only THAT path's is_file/read_text, delegating
    every other Path to the real implementation -- StateStore's own
    state.json read goes through the same methods and must keep working.
    """
    target = "/etc/vbpub/root-shrink-plan.env"
    real_is_file = Path.is_file
    real_read_text = Path.read_text

    def fake_is_file(self, *a, **kw):
        if str(self) == target:
            return True
        return real_is_file(self, *a, **kw)

    def fake_read_text(self, *a, **kw):
        if str(self) == target:
            return content
        return real_read_text(self, *a, **kw)

    monkeypatch.setattr(Path, "is_file", fake_is_file)
    monkeypatch.setattr(Path, "read_text", fake_read_text)
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **kw: None)


def test_verify_root_shrink_success_cleans_up_and_falls_through(tmp_path, monkeypatch):
    installer, actions = make_case_b_installer(tmp_path)
    # Simulate the hook having ALREADY shrunk root on a prior boot: the live
    # sfdisk dump now reports a root partition at/below the planned target.
    shrunk_sectors = 10 * 1024 ** 3 // 512
    actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = (
        f"label: gpt\ndevice: /dev/vda\n\n/dev/vda3 : start={ROOT_START}, size={shrunk_sectors}, "
        f"type=0fc63daf-8483-4772-8e79-3d69d8477de4"
    )
    _seed_root_shrink_step(installer, "planned", "target root ... hook installed")
    _patch_plan_env(
        monkeypatch,
        f"DEVICE=/dev/vda3\nDISK=/dev/vda\nTARGET_BLOCKS=1\nTARGET_SECTORS={shrunk_sectors + 1000}\n"
        f"SFDISK_PLAN=/etc/vbpub/root-shrink-plan.sfdisk\n",
    )
    # True -> _stage2() must SKIP _apply_known_swap_shape() (adversarial
    # review finding: the hook's own sfdisk write already placed the swap
    # partitions in the same write that shrunk root; re-running
    # _apply_known_swap_shape() would try to write them again and
    # _validate_plan_geometry() would refuse it as a fresh-install-contract
    # violation, crashing stage2 right after this reports success).
    assert installer._verify_and_apply_root_shrink() is True
    state = StateStore(installer.config.state_dir).load()
    assert state["steps"]["root_shrink"]["status"] == "success"
    cleanup_initramfs_calls = [a for a in actions.planned if a.argv[:2] == ("/usr/sbin/update-initramfs", "-u")]
    assert cleanup_initramfs_calls
    # Same reasoning as the build-side regression test above: more than one
    # kernel can be installed by the time cleanup runs too.
    assert cleanup_initramfs_calls[0].argv == ("/usr/sbin/update-initramfs", "-u", "-k", "all")


def test_verify_root_shrink_failure_raises_and_notifies_without_crashing(tmp_path, monkeypatch):
    installer, actions = make_case_b_installer(tmp_path)
    # Root is STILL the original (unshrunk) size -- the hook silently no-op'd
    # or failed on the prior boot.
    _seed_root_shrink_step(installer, "planned", "target root ... hook installed")
    _patch_plan_env(
        monkeypatch,
        "DEVICE=/dev/vda3\nDISK=/dev/vda\nTARGET_BLOCKS=1\nTARGET_SECTORS=1000\n"
        "SFDISK_PLAN=/etc/vbpub/root-shrink-plan.sfdisk\n",
    )
    with pytest.raises(RuntimeError, match="root shrink did not complete"):
        installer._verify_and_apply_root_shrink()
    state = StateStore(installer.config.state_dir).load()
    assert state["steps"]["root_shrink"]["status"] == "failed"


def test_verify_root_shrink_dry_run_assumes_success(tmp_path):
    installer, actions = make_case_a_installer(tmp_path)
    installer.actions.dry_run = True
    _seed_root_shrink_step(installer, "planned", "target root ... hook installed")
    # False, deliberately, even though the state is marked "success": no real
    # hook ever wrote anything in dry-run, so the ordinary Case-A dry-run
    # planning path (_apply_known_swap_shape()) must still run to show its
    # plan -- only a REAL post-hook success (verified against a real device)
    # skips it.
    assert installer._verify_and_apply_root_shrink() is False
    state = StateStore(installer.config.state_dir).load()
    assert state["steps"]["root_shrink"]["status"] == "success"


# --- stage1/stage2 wiring: still no-op / unaffected in the ordinary dry-run path

def test_stage1_and_stage2_still_dry_run_clean_with_root_shrink_wired_in(tmp_path):
    from debian_install_v2.actions import HostActions

    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        credential_mode="systemd",
    )
    actions = HostActions(dry_run=True)
    installer = Installer(config, actions)
    installer.install()
    # A real (non-dry-run) StateStore seed is required here regardless of
    # this test's own purpose: install()'s own dry-run state.save_new()
    # never touches disk (StateStore.dry_run mirrors actions.dry_run), so
    # resume()'s later state.load() would otherwise raise StateError. Same
    # pattern test_gstammtisch_incorporation.py's install_dry() helper uses.
    StateStore(config.state_dir).save_new(StateStore.new(config))
    installer.resume()  # must not raise -- proves _plan_root_shrink()/_verify_and_apply_root_shrink() are silent no-ops on the default Case-A dry-run fixture
    # stage2 still reached and planned the ordinary swap-activation work
    # (unaffected by the new root_shrink wiring on this Case-A fixture).
    assert any(action.argv[0] == "/usr/sbin/mkswap" for action in actions.planned)


def test_stage1_validates_shrink_with_pre_cleanup_usage_before_removing_swap_backings(tmp_path, monkeypatch):
    installer, _actions = make_case_b_installer(
        tmp_path,
        run_journald_config=False,
        run_apt_config=False,
        run_user_config=False,
        run_docker_install=False,
        run_apt_auto_upgrade=False,
    )
    events = []
    snapshot = (4096, 2_000_000, 14 * 1024 ** 3)
    resolved = ([(10, 20)], 30, True)

    for method in (
        "_secure_bootstrap_files",
        "_configure_persistent_ssh_keys",
        "_configure_controller_ssh_key",
        "_hold_apt_timers",
        "_install_notify_helper",
    ):
        monkeypatch.setattr(installer, method, lambda name=method: events.append((name,)))
    monkeypatch.setattr(installer, "_packages", lambda *args: events.append(("packages",)))
    monkeypatch.setattr(installer, "_upgrade_at_install", lambda: events.append(("upgrade",)))
    monkeypatch.setattr(
        installer,
        "_resolve_root_shrink_plan",
        lambda **kwargs: events.append(("resolve", kwargs)) or resolved,
    )
    monkeypatch.setattr(
        installer,
        "_root_shrink_safety_facts",
        lambda: events.append(("snapshot",)) or snapshot,
    )
    monkeypatch.setattr(
        installer,
        "_remove_managed_swap_backings",
        lambda: events.append(("remove-backings",)),
    )
    monkeypatch.setattr(
        installer,
        "_plan_root_shrink",
        lambda plan: events.append(("plan-hook", plan)),
    )
    monkeypatch.setattr(installer, "_install_stage2", lambda: events.append(("stage2",)))
    monkeypatch.setattr(installer, "_reboot", lambda: events.append(("reboot",)))

    installer._stage1()

    snapshot_index = next(i for i, event in enumerate(events) if event[0] == "snapshot")
    resolve_index = next(
        i for i, event in enumerate(events)
        if event[0] == "resolve" and event[1].get("root_safety_facts") == snapshot
    )
    cleanup_index = next(i for i, event in enumerate(events) if event[0] == "remove-backings")
    hook_index = next(i for i, event in enumerate(events) if event[0] == "plan-hook")
    assert snapshot_index < resolve_index < cleanup_index < hook_index
    assert events[resolve_index][1]["root_safety_facts"] == snapshot
    assert events[hook_index][1] == resolved


# --- _stage2() control flow: the critical post-Case-B-success regression ---

def test_stage2_skips_apply_known_swap_shape_when_root_shrink_already_wrote_swap(tmp_path, monkeypatch):
    # Adversarial review finding: _apply_known_swap_shape() re-running after
    # a REAL Case B success would try to write the same swap partitions the
    # hook's own sfdisk plan already placed on disk, and
    # _validate_plan_geometry() would refuse it as "existing partition
    # follows root and would be dropped" -- crashing stage2 immediately
    # after root_shrink reported success. Proven here at the level that
    # actually matters (does _stage2() call _apply_known_swap_shape() at
    # all) rather than by re-simulating the whole zswap/cgroup2/ksm/oomd
    # pipeline: every other stage2 step is stubbed to a no-op spy so this
    # test is exclusively about the one conditional the fix added.
    installer, actions = make_case_a_installer(tmp_path)
    calls = []
    monkeypatch.setattr(installer, "_packages", lambda *a, **k: None)
    monkeypatch.setattr(installer, "_configure_control_plane_memory_min", lambda: None)
    monkeypatch.setattr(installer, "_verify_control_plane_memory_min", lambda: None)
    monkeypatch.setattr(installer, "_verify_and_apply_root_shrink", lambda: True)
    monkeypatch.setattr(installer, "_grow_root_to_plan", lambda: calls.append("grow_root"))
    monkeypatch.setattr(installer, "_configure_zswap", lambda: None)
    monkeypatch.setattr(installer, "_configure_cgroup2_flags", lambda: None)
    monkeypatch.setattr(installer, "_configure_ksm", lambda: None)
    monkeypatch.setattr(installer, "_configure_oomd", lambda: None)
    monkeypatch.setattr(installer, "_configure_fstrim", lambda: None)
    monkeypatch.setattr(installer, "_configure_tmp_size", lambda: None)
    monkeypatch.setattr(installer, "_configure_auto_reboot", lambda: None)
    monkeypatch.setattr(installer, "_apply_known_swap_shape", lambda: calls.append("apply_known_swap_shape"))
    monkeypatch.setattr(installer, "_activate_swap_partitions", lambda: calls.append("activate_swap_partitions"))
    monkeypatch.setattr(installer, "_health_gate_swap_devices", lambda: calls.append("health_gate"))
    installer._stage2()
    assert calls == ["grow_root", "activate_swap_partitions", "health_gate"]  # apply_known_swap_shape must NOT appear


def test_stage2_still_calls_apply_known_swap_shape_for_case_a(tmp_path, monkeypatch):
    installer, actions = make_case_a_installer(tmp_path)
    calls = []
    monkeypatch.setattr(installer, "_packages", lambda *a, **k: None)
    monkeypatch.setattr(installer, "_configure_control_plane_memory_min", lambda: None)
    monkeypatch.setattr(installer, "_verify_control_plane_memory_min", lambda: None)
    monkeypatch.setattr(installer, "_verify_and_apply_root_shrink", lambda: False)
    monkeypatch.setattr(installer, "_grow_root_to_plan", lambda: calls.append("grow_root"))
    monkeypatch.setattr(installer, "_configure_zswap", lambda: None)
    monkeypatch.setattr(installer, "_configure_cgroup2_flags", lambda: None)
    monkeypatch.setattr(installer, "_configure_ksm", lambda: None)
    monkeypatch.setattr(installer, "_configure_oomd", lambda: None)
    monkeypatch.setattr(installer, "_configure_fstrim", lambda: None)
    monkeypatch.setattr(installer, "_configure_tmp_size", lambda: None)
    monkeypatch.setattr(installer, "_configure_auto_reboot", lambda: None)
    monkeypatch.setattr(installer, "_apply_known_swap_shape", lambda: calls.append("apply_known_swap_shape"))
    monkeypatch.setattr(installer, "_activate_swap_partitions", lambda: calls.append("activate_swap_partitions"))
    monkeypatch.setattr(installer, "_health_gate_swap_devices", lambda: calls.append("health_gate"))
    installer._stage2()
    assert calls == ["apply_known_swap_shape", "grow_root", "activate_swap_partitions", "health_gate"]
