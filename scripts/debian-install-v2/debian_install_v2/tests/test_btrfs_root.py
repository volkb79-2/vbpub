"""IC-M1a: v2 on an ISO-installed, single-device btrfs root.

These are fake-boundary tests. Every argv passes HostActions validation, but
no host command runs and no real mount, subvolume, partition or filesystem is
touched.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil

import pytest

from debian_install_v2 import inuse_partition_editor, layout_policy
from debian_install_v2.actions import ActionError, HostActions, PlannedAction
from debian_install_v2.config import Config, ConfigError, load_config
from debian_install_v2.customscript import build_customscript_bundle
from debian_install_v2.installer import (
    CompletedInstallRefusal,
    INSTALL_COMPLETE_MARKER,
    ROLLBACK_STATE_COMMAND,
    STAGE2_INSTALLER_COMPLETE_SENTINEL,
    HostIdentityRefusal,
    Installer,
    InstallerError,
)
from debian_install_v2.state import StateStore
from debian_install_v2.templates import (
    CUSTOMSCRIPT_COMPLETE_MARKER,
    STAGE1_COMPLETE_MARKER,
)


COW_VOLUME = {"name": "@cow", "mount": "/srv/cow", "nocow": False}
NOCOW_VOLUME = {"name": "@cow-nocow", "mount": "/srv/cow-nocow", "nocow": True}
VALID_PARTITIONING = {
    "root": "*",
    "reserve_gb": 0,
    "data": {"kind": "subvolumes", "volumes": [COW_VOLUME]},
}
VALID_BTRFS_CONFIG = {
    "schema_version": 2,
    "fresh_install": True,
    "swap_policy": "off",
    "swap_partition_count": 0,
    "run_io_benchmark": False,
    "credential_mode": "systemd",
    "partitioning": VALID_PARTITIONING,
}
MANAGED_LIST = (
    "@os-000001-20261124-121500Z-host (running, default) "
    "kernel=6.12.0-1-amd64 created=2026-11-24T12:15:00Z reason=install os=Debian GNU/Linux\n"
)


class BoundaryActions(HostActions):
    """Scripted HostActions with an observable, validated argv boundary.

    `dynamic(key, input) -> (handled, output)` answers the few commands that
    depend on earlier commands; `fallback(key) -> output` answers the rest.
    Both run only after the production allowlist accepted the argv.
    """

    def __init__(self, *, outputs=None, errors=None, existing=None, dynamic=None,
                 fallback=None, nodes=None):
        super().__init__(dry_run=False)
        self.outputs = dict(outputs or {})
        self.errors = dict(errors or {})
        self.existing = set(existing or ())
        self.nodes = nodes
        self.dynamic = dynamic
        self.fallback = fallback
        self.files: dict[str, str] = {}
        self.modes: dict[str, int] = {}

    def run(
        self,
        argv,
        description: str = "",
        dangerous: bool = False,
        input: str | None = None,
        timeout: float | None = None,
    ):
        self._validate(list(argv))
        key = tuple(argv)
        self.planned.append(PlannedAction(key, description or " ".join(argv), dangerous))
        if key in self.errors:
            raise self.errors[key]
        if self.dynamic is not None:
            handled, value = self.dynamic(key, input)
            if handled:
                return value
        if self.fallback is not None:
            return self.fallback(key, input)
        return self.outputs.get(key, "")

    def write_file(self, path: str, content: str, mode: int = 0o644) -> None:
        self.planned.append(PlannedAction(("/usr/bin/tee", path), f"write {path}", True))
        self.files[path] = content
        self.modes[path] = mode

    def remove_file(self, path: str) -> None:
        self.planned.append(PlannedAction(("/usr/bin/rm", "-f", path), f"remove {path}", True))

    def exists(self, path: str) -> bool:
        if self.nodes is not None and path.startswith("/dev/"):
            return path in self.nodes
        return path in self.existing


class RecordingState:
    def __init__(self, steps=None):
        self.data = {"steps": dict(steps or {})}
        self.saved: list[dict[str, object]] = []

    def load(self):
        return {"steps": dict(self.data["steps"])}

    def mark_step(self, name: str, status: str, detail: str = "") -> None:
        self.data["steps"][name] = {"status": status, "detail": detail}

    def save(self, **changes):
        self.saved.append(dict(changes))
        return {"steps": dict(self.data["steps"]), **changes}


def _btrfs_installer(
    tmp_path: Path,
    *,
    partitioning=None,
    actions=None,
    state=None,
    config_overrides=None,
) -> Installer:
    config_data = dict(VALID_BTRFS_CONFIG)
    if partitioning is not None:
        config_data["partitioning"] = partitioning
    config_data.update(config_overrides or {})
    config_data["state_dir"] = str(tmp_path / "state")
    config_data["log_dir"] = str(tmp_path / "logs")
    config = Config(**config_data)
    installer = Installer(config, actions or BoundaryActions(), inspect_host=False)
    installer._install_complete_marker = tmp_path / "install-v2-complete"
    installer.root_fs = "btrfs"
    installer.root_disk = "vda"
    installer.root_partition_path = "/dev/vda2"
    installer.root_number = 2
    installer.state = state or RecordingState()
    Path(config.state_dir).mkdir(parents=True, exist_ok=True)
    return installer


def _root_device_output(devids: tuple[str, ...] = ("1",)) -> str:
    devid_lines = "\n".join(
        f"\tdevid {devid} size 21474836480 used 1073741824 path /dev/vda{index}"
        for index, devid in enumerate(devids, start=1)
    )
    return f"Label: none  uuid: 00000000-0000-0000-0000-000000000000\n{devid_lines}\n"


def _assert_btrfs_command_allowlist(
    actions: BoundaryActions, allowed: set[str],
) -> None:
    tools = [Path(action.argv[0]).name for action in actions.planned]
    assert set(tools) <= allowed, actions.planned


# ------------------------------------------------------- live-geometry model

# A 512 GiB disk whose installed root is the ISO's 3 GiB, with the swap_policy=on
# plan of _btrfs_installer(config_overrides=SWAP_ON_OVERRIDES): root grows to
# 494 GiB and four 4 GiB swaps start at the plan boundary it grew to.
DISK_SECTORS = 512 * 1024 ** 3 // 512
ROOT_START = 2500608
OLD_ROOT_SECTORS = 3 * 1024 ** 3 // 512
PLAN_ROOT_END = 1040185344
PLAN_ROOT_SECTORS = PLAN_ROOT_END - ROOT_START
SWAP_START = PLAN_ROOT_END
SWAP_SIZE = 4 * 1024 ** 3 // 512
SWAP_ON_OVERRIDES = {
    "swap_policy": "on", "swap_partition_count": 4, "swap_disk_total_gb": 16,
}
_BTRFS_SHOW = ("/usr/bin/btrfs", "filesystem", "show", "--raw", "/dev/vda2")
_BTRFS_RESIZE = ("/usr/bin/btrfs", "filesystem", "resize", "max", "/")
_SFDISK_DUMP = ("/usr/sbin/sfdisk", "--dump", "/dev/vda")
_SFDISK_WRITE = ("/usr/sbin/sfdisk", "--force", "--no-reread", "/dev/vda")
_SFDISK_GROW = ("/usr/sbin/sfdisk", "--no-reread", "--no-tell-kernel", "-N", "2", "/dev/vda")
_BLOCKDEV = ("/usr/sbin/blockdev", "--getsize64", "/dev/vda")
_BLOCKDEV_2 = ("/usr/sbin/blockdev", "--getsize64", "/dev/vda2")
_SWAPON_SHOW = ("/usr/sbin/swapon", "--show=NAME,TYPE,SIZE,PRIO", "--noheadings")


class BtrfsLayoutHost:
    """A live-geometry model: one partition table that commands move.

    `sfdisk --force` applies the installer's own plan text, `sfdisk -N` grows the
    root entry, `partx -u` follows the table into the "kernel" view, and
    `btrfs filesystem resize max /` makes the filesystem as large as the root
    entry. Every other argv is still validated by BoundaryActions' allowlist.

    The table and the kernel are TWO facts, never one: `sfdisk -N` runs with
    --no-tell-kernel and the restore write with --no-reread, so only `partx -u`
    moves `kernel_sectors`. A restore that skips `partx -u` therefore leaves the
    kernel holding the grown root while the table reads back correct -- exactly
    the stale-kernel hazard a table-only check cannot see (review finding D1).
    """

    # When set, `sfdisk -N` ignores the size it was told and writes this one
    # instead -- the only way to model a tool that produced a boundary the
    # plan never asked for.
    grow_sectors: int | None = None

    # When cleared, `partx -u` never SHRINKS the kernel's view (a kernel that
    # ignores a rescan that would shrink it): the table moves down, the kernel
    # stays where the grow put it -- the real stale-kernel hazard.
    kernel_shrinks_on_rescan: bool = True

    def __init__(self, *, root_sectors: int = OLD_ROOT_SECTORS):
        self.table = {2: {"start": str(ROOT_START), "size": str(root_sectors),
                          "type": layout_policy.LINUX_FS_TYPE_GUID}}
        # The kernel's own view of the root partition, in sectors. It starts
        # equal to the table and only `partx -u` moves it.
        self.kernel_sectors = root_sectors
        self.fs_bytes = root_sectors * 512
        self.active_swaps: list[str] = []
        self.resize_calls = 0
        self.show_output: str | None = None
        self.nodes: set[str] = {"/dev/vda2"}
        self.writes: list[str] = []

    # --- the live facts -------------------------------------------------

    def dump(self) -> str:
        lines = ["label: gpt", "device: /dev/vda", ""]
        for number, attrs in sorted(self.table.items()):
            rendered = ", ".join(f"{key}={value}" for key, value in attrs.items())
            lines.append(f"/dev/vda{number} : {rendered}")
        return "\n".join(lines) + "\n"

    def root_sectors(self) -> int:
        return int(self.table[2]["size"])

    def show(self) -> str:
        if self.show_output is not None:
            return self.show_output
        return (
            "Label: none  uuid: 00000000-0000-0000-0000-000000000000\n"
            f"\tdevid 1 size {self.fs_bytes} used 1073741824 path /dev/vda2\n"
        )

    def swapon_show(self) -> str:
        return "".join(
            f"{path} partition {SWAP_SIZE * 512 // 1024 ** 2}M {index}\n"
            for index, path in enumerate(self.active_swaps)
        )

    def apply_plan(self, plan_text: str) -> None:
        table = {}
        for line in plan_text.splitlines():
            match = re.match(r"^(/dev/vda\d+)\s*:\s*(.*)$", line.strip())
            if not match:
                continue
            attrs = dict(inuse_partition_editor.ATTR_RE.findall(match.group(2)))
            table[int(match.group(1)[len("/dev/vda"):])] = {
                key: value.strip('"') for key, value in attrs.items()
            }
        self.table = table

    def run(self, key, input):
        if key == _BLOCKDEV:
            return True, f"{DISK_SECTORS * 512}\n"
        if key == _BLOCKDEV_2:
            # `blockdev --getsize64` reads the KERNEL's view, not the table's.
            return True, f"{self.kernel_sectors * 512}\n"
        if key == _SFDISK_DUMP:
            return True, self.dump()
        if key == _BTRFS_SHOW:
            return True, self.show()
        if key == _SFDISK_WRITE and input:
            self.writes.append(input)
            self.apply_plan(input)
            return True, ""
        if key == _SFDISK_GROW and input:
            grown = int(input.strip().lstrip(",").split()[0])
            self.table[2]["size"] = str(self.grow_sectors if self.grow_sectors is not None else grown)
            return True, ""

        if key[:3] == ("/usr/bin/partx", "-u", "--nr"):
            # `partx -u` moves the kernel to the table's root size. `sfdisk -N`
            # (--no-tell-kernel) and the restore write (--no-reread) deliberately
            # leave the kernel where it was, so this is the ONLY command that
            # resizes the kernel's view of the root.
            table_sectors = self.root_sectors()
            if table_sectors >= self.kernel_sectors or self.kernel_shrinks_on_rescan:
                self.kernel_sectors = table_sectors
            return True, ""
        if key[:3] == ("/usr/bin/partx", "-a", "--nr"):
            for number in self.table:
                self.nodes.add(f"/dev/vda{number}")
            return True, ""
        if key == _BTRFS_RESIZE:
            self.fs_bytes = self.root_sectors() * 512
            self.resize_calls += 1
            return True, ""
        if key == _SWAPON_SHOW:
            return True, self.swapon_show()
        if key[:2] == ("/usr/bin/udevadm", "settle"):
            return True, ""
        if key[0] == "/usr/sbin/mkswap":
            self.active_swaps.append(key[-1])
            return True, ""
        if key[:2] == ("/usr/sbin/swapon", "-p"):
            self.active_swaps.append(key[-1])
            return True, ""
        if key[:3] == ("/usr/bin/findmnt", "-rn", "-o"):
            if key[3] == "SOURCE,TARGET,FSTYPE":
                return True, ""  # the disk preflight: no partition of this disk is mounted
            raise ActionError("action failed (1): not mounted")
        return False, None

    def other(self, key: tuple[str, ...]) -> str:
        path = key[-1] if key and key[-1].startswith("/") else ""
        if key[:3] == ("/usr/sbin/blkid", "-s", "PARTUUID"):
            return "partuuid" + re.sub(r"\D", "", path)
        if key[:3] == ("/usr/sbin/blkid", "-s", "TYPE"):
            return ""
        if key[:3] == ("/usr/sbin/blkid", "-s", "UUID"):
            return "1234-abcd"
        if key[:4] == ("/usr/sbin/blkid", "-t", "LABEL"):
            raise ActionError("action failed (2): no such label")
        if key == ("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE"):
            return ""
        if key == ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE,FSROOT", "/.top"):
            return "/dev/vda2 btrfs /"
        if key[:3] == ("/usr/bin/btrfs", "subvolume", "show"):
            raise ActionError("action failed (1): not a subvolume")
        if key[:3] == ("/usr/bin/btrfs", "subvolume", "create"):
            return ""
        if key[:2] == ("/usr/bin/lsattr", "-d"):
            return f"---------------------- {path}"
        if key[:4] == ("/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE,TARGET"):
            return f"/dev/vda2[/{path.rsplit('/', 1)[-1]}] btrfs {path} /@cow"
        return ""


def _swap_plan_host(*, root_sectors: int = OLD_ROOT_SECTORS, swap_start: int | None = None):
    host = BtrfsLayoutHost(root_sectors=root_sectors)
    if swap_start is not None:
        # A following swap pins the root's end to its own start.
        for index in range(4):
            number = 3 + index
            host.table[number] = {
                "start": str(swap_start + index * SWAP_SIZE), "size": str(SWAP_SIZE),
                "type": "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",
            }
    return host


def _layout_actions(host, *, existing=None) -> BoundaryActions:
    def fallback(key, _input):
        if key[:2] == ("/usr/bin/stat", "-c"):
            return "1" if key[-1] in host.nodes else None
        return host.other(key)
    return BoundaryActions(
        existing=existing, dynamic=host.run, fallback=fallback,
        nodes=host.nodes,
    )


def _unreadable_show() -> BtrfsLayoutHost:
    """A root whose `btrfs filesystem show --raw` prints no device line."""
    host = BtrfsLayoutHost()
    host.show_output = "Label: none  uuid: 00000000-0000-0000-0000-000000000000\n"
    return host


def _stage2_log(tmp_path: Path) -> Path:
    log = tmp_path / "stage2.log"
    log.write_text("running\n")
    return log


def _fstab_installer(tmp_path, *, partitioning=None, config_overrides=None, fstab_rows=None):
    """An installer that serves /etc/fstab from a callable (fstab is never a real temp file)."""
    installer = _btrfs_installer(
        tmp_path, partitioning=partitioning, config_overrides=config_overrides,
    )
    installer._read_fstab_lines = fstab_rows or (lambda: [])
    return installer


def _stage_two_installer(tmp_path, actions, *, partitioning=None, config_overrides=None, fstab_rows=None):
    """The installer wired to a live-geometry model, with the non-layout steps inert."""
    installer = _fstab_installer(
        tmp_path, partitioning=partitioning, config_overrides=config_overrides, fstab_rows=fstab_rows,
    )
    installer.actions = actions
    for name in (
        "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
        "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
        "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_configure_iocost",
        "_verify_control_plane_memory_min", "_run_cpu_benchmark",
        "_release_apt_timers", "_cleanup_cloud_init_cache",
        "_snapshot_host_setup_once", "_run_io_benchmark",
    ):
        setattr(installer, name, lambda *_a, **_k: None)
    return installer


def _sequence_names(actions: BoundaryActions) -> list[str]:
    """The layout sequence's verbs, with the data-subvolume argv folded into one name."""
    names = []
    for action in actions.planned:
        name = Path(action.argv[0]).name
        if name in {"env", "tee"}:
            continue
        if action.argv[1:2] == ("--show=NAME,TYPE,SIZE,PRIO",):
            name = "swapon-show"
        elif action.argv[1:4] == ("filesystem", "show", "--raw"):
            name = "btrfs-show"
        elif action.argv[1:4] == ("filesystem", "resize", "max"):
            name = "btrfs-resize"
        elif action.argv[1:3] in (("subvolume", "create"), ("subvolume", "show")) or (
            name == "findmnt" and action.argv[-1].startswith("/.top")
        ):
            name = "btrfs-data"
        names.append(name)
    return names


def _first_index(names: list[str], *wanted: str) -> int:
    for index, name in enumerate(names):
        if name in wanted:
            return index
    raise AssertionError(f"none of {wanted} ran; sequence was {names}")


_INERT_STAGE_TWO = (
    "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
    "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
    "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_configure_iocost",
    "_verify_control_plane_memory_min", "_run_cpu_benchmark",
    "_release_apt_timers", "_cleanup_cloud_init_cache",
    "_snapshot_host_setup_once",
)


def _stub_layout_steps(installer) -> None:
    """Inert layout steps for tests that are about something other than the layout.

    Stage two on btrfs now reaches the real plan (a table read, a grow and a
    swap activation), which needs a live-geometry boundary; a test that does
    not model one stubs the layout out instead of scripting a whole disk.
    """
    installer._swap_partitions_already_planned_in_table = lambda: False
    for name in (
        "_disable_active_swap", "_ensure_disk_transaction_manifest",
        "_apply_known_swap_shape", "_grow_root_to_plan",
        "_configure_root_cap_boot_guards", "_activate_swap_partitions",
        "_configure_data_area", "_health_gate_swap_devices",
    ):
        setattr(installer, name, lambda *_a, **_k: None)


# ---------------------------------------------------------------- discovery


def test_root_discovery_uses_nofsroot_and_reports_btrfs_without_subvol_suffix(tmp_path):
    findmnt_argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")
    btrfs_show_argv = ("/usr/bin/btrfs", "filesystem", "show", "--raw", "/dev/vda2")
    actions = BoundaryActions(outputs={
        findmnt_argv: "/dev/vda2 btrfs\n",
        btrfs_show_argv: _root_device_output(),
    })
    installer = Installer(Config(state_dir=str(tmp_path / "state")), actions, inspect_host=False)

    assert installer._discover_root() == ("vda", "/dev/vda2", 2)
    assert installer.root_fs == "btrfs"
    assert [action.argv for action in actions.planned] == [findmnt_argv, btrfs_show_argv]


def test_without_nofsroot_a_btrfs_subvolume_suffix_is_rejected(tmp_path):
    findmnt_argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")
    actions = BoundaryActions(outputs={
        findmnt_argv: "/dev/vda2[/@os-000001-20261124-121500Z-host] btrfs\n",
    })
    installer = Installer(Config(state_dir=str(tmp_path / "state")), actions, inspect_host=False)

    with pytest.raises(HostIdentityRefusal, match="subvolume suffix"):
        installer._discover_root()


def test_extra_findmnt_columns_are_malformed_not_multi_device(tmp_path):
    findmnt_argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")
    actions = BoundaryActions(outputs={
        findmnt_argv: "/dev/vda2 /dev/vdb2 btrfs\n",
    })
    installer = Installer(Config(state_dir=str(tmp_path / "state")), actions, inspect_host=False)

    with pytest.raises(HostIdentityRefusal, match="root mount discovery is malformed"):
        installer._discover_root()


@pytest.mark.parametrize("devids", [(), ("1", "2")])
def test_btrfs_requires_exactly_one_backing_device(tmp_path, devids):
    findmnt_argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")
    btrfs_show_argv = ("/usr/bin/btrfs", "filesystem", "show", "--raw", "/dev/vda2")
    actions = BoundaryActions(outputs={
        findmnt_argv: "/dev/vda2 btrfs\n",
        btrfs_show_argv: _root_device_output(tuple(devids)),
    })
    installer = Installer(Config(state_dir=str(tmp_path / "state")), actions, inspect_host=False)

    expected = "root_device_list_unavailable" if not devids else "root_multi_device"
    with pytest.raises(HostIdentityRefusal, match=expected):
        installer._discover_root()


def test_zfs_root_is_refused_with_root_fs_unsupported(tmp_path):
    findmnt_argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")
    actions = BoundaryActions(outputs={findmnt_argv: "rpool/ROOT/debian zfs\n"})
    installer = Installer(Config(state_dir=str(tmp_path / "state")), actions, inspect_host=False)

    assert installer._discover_root() == ("", "rpool/ROOT/debian", 0)
    with pytest.raises(HostIdentityRefusal, match="root_fs_unsupported"):
        installer._validate_root_config()


# ---------------------------------------------------------- root validation


@pytest.mark.parametrize(
    ("schema_version", "partitioning", "swap_policy", "swap_count", "expected"),
    [
        (1, VALID_PARTITIONING, "off", 0, "btrfs_config_requires_schema_version_2"),
    ],
)
def test_each_btrfs_layout_refusal_has_a_named_code(
    schema_version, partitioning, swap_policy, swap_count, expected
):
    with pytest.raises(layout_policy.LayoutPolicyError, match=expected):
        layout_policy.disk_spec(
            partitioning,
            root_fs="btrfs",
            schema_version=schema_version,
            swap_policy=swap_policy,
            swap_partition_count=swap_count,
        )


PARTITION_DATA = {
    "kind": "partitions",
    "volumes": [{"size": "*", "fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"}],
}
LVM_DATA = {
    "kind": "lvm",
    "vg": "vg_data",
    "volumes": [{"name": "cow", "size": "*", "fs": "btrfs", "mount": "/srv/cow", "label": "MDT_COW"}],
}


@pytest.mark.parametrize(
    ("partitioning", "swap_policy", "swap_count"),
    [
        (VALID_PARTITIONING, "off", 0),
        (VALID_PARTITIONING, "on", 4),
        (VALID_PARTITIONING, "off", 1),
        ({**VALID_PARTITIONING, "root": 160}, "off", 0),
        ({**VALID_PARTITIONING, "root": "40%"}, "on", 2),
        ({**VALID_PARTITIONING, "reserve_gb": 1}, "on", 4),
        ({**VALID_PARTITIONING, "data": {"kind": "none"}}, "on", 4),
        ({**VALID_PARTITIONING, "root": 160, "data": PARTITION_DATA}, "off", 0),
        ({**VALID_PARTITIONING, "root": 160, "data": LVM_DATA}, "on", 4),
    ],
)
def test_a_btrfs_plan_accepts_the_ext4_legal_shapes(
    partitioning, swap_policy, swap_count
):
    """A btrfs root owns the same disk plan as ext4 (swap, fixed/percent root,
    reserve, and every data kind); only `subvolumes_require_btrfs` is ext4-only.
    """
    spec = layout_policy.disk_spec(
        partitioning,
        root_fs="btrfs",
        schema_version=2,
        swap_policy=swap_policy,
        swap_partition_count=swap_count,
        run_io_benchmark=False,
    )
    assert spec.root_policy in {"resize", "untouched"}


def test_a_btrfs_plan_keeps_the_root_fs_unsupported_refusal():
    with pytest.raises(layout_policy.LayoutPolicyError, match="root_fs_unsupported"):
        layout_policy.disk_spec(
            VALID_PARTITIONING, root_fs="zfs", schema_version=2,
            swap_policy="off", swap_partition_count=0,
        )


def test_schema_two_subvolumes_require_btrfs_and_schema_two():
    with pytest.raises(layout_policy.LayoutPolicyError, match="subvolumes_require_btrfs"):
        layout_policy.disk_spec(
            VALID_PARTITIONING,
            root_fs="ext4",
            schema_version=2,
            swap_policy="off",
            swap_partition_count=0,
        )
    with pytest.raises(layout_policy.LayoutPolicyError, match="subvolumes_require_schema_version_2"):
        layout_policy.disk_spec(
            VALID_PARTITIONING,
            schema_version=1,
            swap_policy="off",
            swap_partition_count=0,
        )


def test_ext4_keeps_positive_swap_count_and_requires_tail_swap_for_iobench():
    with pytest.raises(layout_policy.LayoutPolicyError, match="ext4_swap_partition_count_required"):
        layout_policy.disk_spec(
            {**VALID_PARTITIONING, "data": {"kind": "none"}},
            root_fs="ext4",
            schema_version=2,
            swap_policy="off",
            swap_partition_count=0,
        )
    with pytest.raises(layout_policy.LayoutPolicyError, match="io_benchmark_requires_tail_swap_span"):
        layout_policy.disk_spec(
            {**VALID_PARTITIONING, "data": {"kind": "none"}},
            root_fs="ext4",
            schema_version=2,
            swap_policy="off",
            swap_partition_count=4,
            run_io_benchmark=True,
        )
    with pytest.raises(layout_policy.LayoutPolicyError, match="io_benchmark_requires_tail_swap_span"):
        layout_policy.disk_spec(
            {"root": "*", "reserve_gb": 0, "data": {"kind": "none"}},
            root_fs="ext4",
            schema_version=2,
            swap_policy="on",
            swap_partition_count=0,
            run_io_benchmark=True,
        )


def test_other_root_filesystems_are_refused_by_name():
    with pytest.raises(layout_policy.LayoutPolicyError, match="root_fs_unsupported"):
        layout_policy.disk_spec(
            {}, root_fs="xfs", schema_version=2, swap_policy="on", swap_partition_count=4,
        )


def test_schema_one_still_loads_and_means_ext4():
    config = load_config(raw_json='{"schema_version":1}')
    assert config.schema_version == 1
    layout_policy.disk_spec(
        config.partitioning,
        root_fs="ext4",
        schema_version=config.schema_version,
        swap_policy=config.swap_policy,
        swap_partition_count=config.swap_partition_count,
    )
    with pytest.raises(layout_policy.LayoutPolicyError, match="data_kind_none_requires_schema_version_2"):
        layout_policy.disk_spec(
            {"data": {"kind": "none"}},
            schema_version=1,
            swap_policy="on",
            swap_partition_count=4,
        )


@pytest.mark.parametrize("partitioning", [
    {"root": "*", "reserve_gb": 0},
    {"root": "*", "reserve_gb": 0, "iobench_raw_gb": False},
])
def test_btrfs_install_benchmark_request_is_accepted_but_stage_two_skips_it(
    tmp_path, monkeypatch, partitioning,
):
    spec = layout_policy.disk_spec(
        partitioning,
        root_fs="btrfs",
        schema_version=2,
        swap_policy="off",
        swap_partition_count=0,
        run_io_benchmark=True,
    )
    assert spec.partition_count == 0

    installer = _btrfs_installer(
        tmp_path,
        partitioning=partitioning,
        config_overrides={"run_io_benchmark": True},
    )
    installer._validate_root_config()
    _stub_layout_steps(installer)
    # The other stage-two steps write real host paths; only the benchmark step is under test.
    for name in (
        "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
        "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
        "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_configure_iocost",
        "_configure_data_area", "_health_gate_swap_devices",
        "_verify_control_plane_memory_min", "_run_cpu_benchmark",
        "_release_apt_timers", "_cleanup_cloud_init_cache",
    ):
        monkeypatch.setattr(installer, name, lambda *args, **kwargs: None)
    installer._stage2()
    assert installer.state.data["steps"]["io_benchmark"]["status"] == "skipped"
    assert "iobench_raw_unavailable_on_btrfs" in installer.state.data["steps"]["io_benchmark"]["detail"]


def test_schema_two_btrfs_subvolume_config_loads_and_is_accepted():
    config = load_config(raw_json=json.dumps(VALID_BTRFS_CONFIG))
    spec = layout_policy.disk_spec(
        config.partitioning,
        root_fs="btrfs",
        schema_version=config.schema_version,
        swap_policy=config.swap_policy,
        swap_partition_count=config.swap_partition_count,
        run_io_benchmark=config.run_io_benchmark,
    )
    assert spec.data.kind == "subvolumes"
    assert spec.data.volumes[0].name == "@cow"
    assert spec.data.volumes[0].nocow is False
    assert spec.partition_count == 0
    assert layout_policy.data_area_packages(spec.data) == ["btrfs-progs"]


def test_data_none_is_accepted_on_btrfs():
    partitioning = {
        "root": "*", "reserve_gb": 0,
        "data": {"kind": "none"},
    }
    spec = layout_policy.disk_spec(
        partitioning,
        root_fs="btrfs",
        schema_version=2,
        swap_policy="off",
        swap_partition_count=0,
    )
    assert spec.data.kind == "none"


# ------------------------------------------------------------- exclusions


@pytest.mark.parametrize("mount", [
    "/", "/boot", "/etc", "/usr", "/usr/local", "/root", "/tmp", "/proc",
    "/sys", "/dev", "/run", "/bin", "/sbin", "/var", "/var/lib",
    "/var/lib/dpkg", "/var/lib/apt", "/var/lib/systemd", "/var/lib/cloud",
    "/var/cache/apt", "/srv", "/home", "/var/lib/docker", "/var/lib/containerd",
])
def test_subvolume_mount_at_or_above_an_excluded_path_is_refused(mount):
    partitioning = {
        **VALID_PARTITIONING,
        "data": {"kind": "subvolumes", "volumes": [
            {"name": "@cow", "mount": mount},
        ]},
    }
    with pytest.raises(layout_policy.LayoutPolicyError, match="mount"):
        layout_policy.disk_spec(partitioning, root_fs="btrfs", schema_version=2,
                                swap_policy="off", swap_partition_count=0)


@pytest.mark.parametrize(
    ("mount", "isolate_iso_rule"),
    [
        ("/var/www", False),
        ("/var/lib/containers", False),
        ("/var/lib/postgresql", False),
        ("/var/lib/mysql", False),
        ("/var/lib", True),
    ],
)
def test_iso_exclusions_refuse_paths_not_covered_by_general_mount_policy(
    mount, isolate_iso_rule, monkeypatch,
):
    if isolate_iso_rule:
        # /var/lib is also a general mount-policy refusal. Isolate C9 here so
        # the ancestor direction is pinned to the ISO exclusion message itself.
        monkeypatch.setattr(layout_policy, "_check_mount", lambda value, _what: value)
    partitioning = {
        **VALID_PARTITIONING,
        "data": {"kind": "subvolumes", "volumes": [
            {"name": "@cow", "mount": mount},
        ]},
    }
    with pytest.raises(
        layout_policy.LayoutPolicyError, match="at or above excluded path",
    ):
        layout_policy.disk_spec(
            partitioning, root_fs="btrfs", schema_version=2,
            swap_policy="off", swap_partition_count=0,
        )


@pytest.mark.parametrize(
    "mount",
    [
        "/srv/cow",
        "/home/alice/data",
        "/var/lib/postgresql/x",
    ],
)
def test_subvolume_mount_below_an_excluded_path_is_accepted(mount):
    partitioning = {
        **VALID_PARTITIONING,
        "data": {"kind": "subvolumes", "volumes": [
            {"name": "@cow", "mount": mount},
        ]},
    }
    spec = layout_policy.disk_spec(
        partitioning, root_fs="btrfs", schema_version=2,
        swap_policy="off", swap_partition_count=0,
    )
    assert spec.data.volumes[0].mount == mount


@pytest.mark.parametrize("mount", [
    "/etc/example",
    "/usr/example",
    "/boot/cache",
    "/tmp/scratch",
    "/proc/x",
    "/sys/x",
    "/dev/x",
    "/run/x",
    "/var/lib/dpkg/cache",
    "/var/log/other",
    "/var/lib/docker/volumes/scratch",
    "/var/lib/containerd",
])
def test_subvolume_mounts_keep_existing_protected_tree_checks(mount):
    partitioning = {
        **VALID_PARTITIONING,
        "data": {"kind": "subvolumes", "volumes": [
            {"name": "@cow", "mount": mount},
        ]},
    }
    with pytest.raises(layout_policy.LayoutPolicyError, match="mount"):
        layout_policy.disk_spec(
            partitioning, root_fs="btrfs", schema_version=2,
            swap_policy="off", swap_partition_count=0,
        )


# ---------------------------------------------------------- the stage-two layout


def test_btrfs_stage_two_applies_the_shared_layout_in_the_ext4_order(tmp_path):
    """A btrfs root applies the same layout sequence as ext4, in the same order.

    The table write, the root grow and the swap activation are the ext4 steps
    (they are filesystem-agnostic); only the filesystem half -- `btrfs
    filesystem resize max /` instead of `resize2fs` -- comes from the seam.
    """
    partitioning = {**VALID_PARTITIONING, "data": {"kind": "none"}}
    host = _swap_plan_host()
    installer = _stage_two_installer(
        tmp_path, _layout_actions(host),
        partitioning=partitioning,
        config_overrides={**SWAP_ON_OVERRIDES, "run_zswap_config": False, "stage2_output": str(_stage2_log(tmp_path))},
        fstab_rows=lambda: ["UUID=root / btrfs noatime,compress=zstd:3 0 0"]
        + [f"PARTUUID=partuuid{number} none swap sw,pri=10 0 0" for number in (3, 4, 5, 6)],
    )
    events: list[str] = []

    def record(name):
        def call(*_args, **_kwargs):
            events.append(name)
        return call

    for name in (
        "_disable_active_swap", "_ensure_disk_transaction_manifest",
        "_grow_root_to_plan", "_configure_root_cap_boot_guards",
    ):
        setattr(installer, name, record(name))

    def apply_swap_shape():
        # stand in for the plan's one table write: the tail swaps the plan owns
        record("_apply_known_swap_shape")()
        partitions, _target = installer._plan_swap_partitions()
        for number, (start, size) in zip(
            installer._tail_swap_numbers(len(partitions), {}), partitions,
        ):
            host.table[number] = {
                "start": str(start), "size": str(size),
                "type": "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",
            }
        installer._swap_numbers = list(
            installer._tail_swap_numbers(len(partitions), {})
        )

    def activate_swaps():
        # stand in for the activation: mkswap/swapon/fstab for the planned tails
        record("_activate_swap_partitions")()
        numbers = installer._swap_numbers
        installer._persist_fstab([
            f"PARTUUID=partuuid{number} none swap sw,pri=10 0 0" for number in numbers
        ])
        host.active_swaps = [f"/dev/vda{number}" for number in numbers]

    installer._apply_known_swap_shape = apply_swap_shape
    installer._activate_swap_partitions = activate_swaps

    installer._stage2()

    assert events == [
        "_disable_active_swap", "_apply_known_swap_shape",
        "_ensure_disk_transaction_manifest", "_grow_root_to_plan",
        "_configure_root_cap_boot_guards", "_activate_swap_partitions",
    ], events
    steps = installer.state.data["steps"]
    assert "btrfs_swap_stage_two_pending" not in str(steps)
    assert "btrfs_root_grow_stage_two_pending" not in str(steps)


def test_btrfs_stage_two_activates_swaps_and_grows_the_root(tmp_path):
    """The real swap/grow/data sequence runs end to end on the fake boundary."""
    host = _swap_plan_host()
    actions = _layout_actions(host)
    written: dict[str, str] = {
        "/etc/fstab": "UUID=root / btrfs noatime,compress=zstd:3 0 0\n",
    }
    installer = _stage_two_installer(
        tmp_path, actions,
        config_overrides={**SWAP_ON_OVERRIDES, "run_zswap_config": False,
                          "stage2_output": str(_stage2_log(tmp_path))},
        fstab_rows=lambda: written["/etc/fstab"].splitlines(),
    )
    install_write = installer.actions.write_file
    installer.actions.write_file = lambda path, content, mode=0o644: (
        written.__setitem__(path, content), install_write(path, content, mode)
    )[1]

    installer._stage2()

    names = _sequence_names(actions)
    probe = _first_index(names, "btrfs-show")
    grow = _first_index(names, "btrfs-resize")
    assert probe < grow, names  # the read-only probe precedes sfdisk -N
    assert names.count("btrfs-resize") == 1, names
    assert grow < _first_index(names, "mkswap"), names
    assert _first_index(names, "mkswap") < _first_index(names, "swapon"), names
    assert installer.state.data["steps"]["root_resize"]["status"] == "success"
    assert names.count("partx") >= 2, names  # the plan write and the root grow rescan
    # the table, the kernel view and the filesystem all end at the plan boundary
    entries = installer._parse_partition_entries(host.dump())
    assert int(entries[2]["size"]) == PLAN_ROOT_SECTORS
    assert int(entries[2]["start"]) + int(entries[2]["size"]) == SWAP_START
    assert min(int(entries[number]["start"]) for number in (3, 4, 5, 6)) == SWAP_START
    assert host.fs_bytes == PLAN_ROOT_SECTORS * 512
    assert installer.state.data["steps"]["root_resize"]["status"] == "success"
    assert installer.state.data["steps"]["swap_partitions"]["status"] == "success"
    assert "4 native GPT swaps activated" in installer.state.data["steps"]["swap_partitions"]["detail"]
    assert written["/etc/fstab"].count(" swap ") == 4
    _assert_btrfs_command_allowlist(
        actions,
        {"btrfs", "blkid", "blockdev", "chattr", "findmnt", "lsattr", "mkdir",
         "mkswap", "mount", "partx", "sfdisk", "swapon", "systemctl", "tee", "udevadm"},
    )


def test_btrfs_stage_two_writes_the_root_cap_boot_guards_when_root_is_capped(tmp_path):
    """A capped btrfs root keeps cloud-init and initramfs from growing it later.

    The ext4 stage-one test asserts these two files; on btrfs the same step ran
    STUBBED in every stage-two test, so nothing proved the files are written at
    all -- the ext4 assertions alone would stay green if the btrfs path silently
    skipped them.
    """
    partitioning = {**VALID_PARTITIONING, "root": 160}
    installer = _stage_two_installer(
        tmp_path, BoundaryActions(),
        partitioning=partitioning,
        config_overrides={"run_zswap_config": False, "stage2_output": str(_stage2_log(tmp_path))},
    )
    # Everything else in the layout needs live geometry; the guards are the step
    # under test, so they are NOT stubbed (`_stage_two_installer` already stubs
    # the non-layout steps).
    installer._swap_partitions_already_planned_in_table = lambda: False
    for name in (
        "_disable_active_swap", "_ensure_disk_transaction_manifest",
        "_apply_known_swap_shape", "_grow_root_to_plan",
        "_activate_swap_partitions", "_configure_data_area",
        "_health_gate_swap_devices",
    ):
        setattr(installer, name, lambda *_a, **_k: None)

    assert installer._root_guarded() is True  # partitioning.root is a fixed GiB count
    installer._stage2()

    files = installer.actions.files
    assert files["/etc/cloud/cloud.cfg.d/99-debian-install-v2-root-cap.cfg"] == (
        "growpart: {mode: off}\nresize_rootfs: false\n"
    )
    assert files["/etc/growroot-disabled"] == ""


def test_btrfs_stage_two_writes_no_root_cap_boot_guards_for_an_unguarded_root(tmp_path):
    """The same step writes nothing when the plan lets the root grow (`root: "*"`)."""
    installer = _stage_two_installer(
        tmp_path, BoundaryActions(),
        config_overrides={"run_zswap_config": False, "stage2_output": str(_stage2_log(tmp_path))},
    )
    installer._swap_partitions_already_planned_in_table = lambda: False
    for name in (
        "_disable_active_swap", "_ensure_disk_transaction_manifest",
        "_apply_known_swap_shape", "_grow_root_to_plan",
        "_activate_swap_partitions", "_configure_data_area",
        "_health_gate_swap_devices",
    ):
        setattr(installer, name, lambda *_a, **_k: None)

    assert installer._root_guarded() is False
    installer._stage2()

    files = installer.actions.files
    assert "/etc/cloud/cloud.cfg.d/99-debian-install-v2-root-cap.cfg" not in files
    assert "/etc/growroot-disabled" not in files


def test_btrfs_grow_refuses_a_table_size_the_plan_did_not_ask_for(tmp_path):
    """`sfdisk -N` may report a size nobody planned; that is a refusal AND a restore.

    The check is the end-at-plan proof: the grown root must END where the plan
    ends it. A tool that produced a different boundary leaves a live table whose
    root covers sectors the plan never granted, so the refusal must put the
    pre-change table back (the M1 restore) rather than only report a surprise.
    """
    host = _swap_plan_host()
    host.grow_sectors = PLAN_ROOT_SECTORS + 2048
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    pre_change_table = host.dump()

    with pytest.raises(InstallerError, match="sfdisk produced root size") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    assert f"sfdisk produced root size {PLAN_ROOT_SECTORS + 2048} sectors" in message
    assert "the pre-change partition table was restored and confirmed" in message
    assert (
        installer._parse_partition_entries(host.dump())
        == installer._parse_partition_entries(pre_change_table)
    )


def test_btrfs_grow_refuses_to_swallow_a_partition_at_the_old_root_end(tmp_path):
    """A swap that starts exactly at the OLD root end ends up inside the grown root.

    "Starts after the old root end" is not "is safe to grow over": the plan
    permits at most `following_start - root_start` sectors there, and that
    bound must be enforced, not merely printed in a diagnostic.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)

    with pytest.raises(InstallerError, match="start before it"):
        installer._grow_root_to_plan()

    assert installer.state.data["steps"]["root_resize"]["status"] != "success"


def test_btrfs_grow_restores_the_pre_change_table_when_it_refuses(tmp_path):
    """A refused grow must leave the disk as it was (review finding M1).

    The grow edits the table FIRST (`sfdisk -N` + `partx -u`) and only then
    discovers that a partition sitting at the OLD root end is inside the grown
    extent. Without a restore, every later run sees a root that already
    overlaps its neighbour and refuses with "overlap the current root extent",
    so the only way out is a manual `sfdisk` restore.

    The table alone is NOT the rollback: `sfdisk --no-reread` writes the old
    table but leaves the kernel holding the ENLARGED root, which is the
    stale-kernel hazard the restore primitive's own docstring names. The
    restore must therefore also `partx -u` the root back (review finding D1).
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    pre_change_table = host.dump()

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    # (a) the refusal says the restore was confirmed, not merely attempted --
    # and says WHICH two things it confirmed (the table and the kernel)
    message = str(excinfo.value)
    assert "the pre-change partition table was restored and confirmed" in message
    assert "table and kernel" in message
    # (b) exactly one restore ran, through the one restore primitive
    restore_writes = [
        action for action in actions.planned
        if tuple(action.argv[:3]) == ("/usr/sbin/sfdisk", "--force", "--no-reread")
    ]
    assert len(restore_writes) == 1, [action.argv for action in actions.planned]
    # (c) it was fed the PRE-CHANGE dump, and the table read back afterwards
    # is the pre-change one again (the fake host applies the same text a real
    # `sfdisk --dump` would read back)
    # `sfdisk --dump` loses the trailing newline through _run()'s strip and the
    # restore primitive re-terminates it, so the written text is the dump plus
    # exactly one newline
    assert host.writes[-1] == pre_change_table.rstrip("\n") + "\n"
    assert host.dump() == pre_change_table
    # (d) the KERNEL is back to the pre-change root size too, not only the
    # table: without the restore's own `partx -u` the kernel keeps the grown
    # root and the sentence above would be a false certification.
    assert host.kernel_sectors == OLD_ROOT_SECTORS
    assert installer.state.data["steps"]["root_resize"]["status"] != "success"


def test_btrfs_grow_refusal_persists_the_pre_change_table_it_offers(tmp_path, monkeypatch):
    """The refusal's remedy names a file that EXISTS (review finding D2).

    The old sentence pointed at the transaction manifest's `backup` file, but
    the manifest is written by stage two only: a resumed stage-one/offline
    path need not have one, so the remedy could name a file that is not
    there. The capture is therefore persisted beside `sfdisk -N` itself, with
    the same backup+checksum pair the disk transaction uses, and the remedy of
    a restore that FAILED names that very path.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    pre_change_table = host.dump()
    # The restore itself FAILS (the one branch that offers a manual remedy):
    # `sfdisk --force` --no-reread of the old table is refused by the tool.
    restore_argv = ("/usr/sbin/sfdisk", "--force", "--no-reread", "/dev/vda")
    actions.errors[restore_argv] = ActionError("action failed (1): the device refused the write")

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    backups = sorted(
        path for path in actions.files if "/backups/ptable-" in path and path.endswith(".sfdisk")
    )
    assert len(backups) == 1, sorted(actions.files)
    backup_path = backups[0]
    assert actions.files[backup_path] == pre_change_table.rstrip("\n") + "\n"
    assert actions.modes[backup_path] == 0o600
    # the checksum sibling names the backup and matches its content
    digest = hashlib.sha256(actions.files[backup_path].encode("utf-8")).hexdigest()
    assert actions.files[backup_path + ".sha256"] == f"{digest}  {backup_path.rsplit('/', 1)[-1]}\n"
    assert actions.modes[backup_path + ".sha256"] == 0o644
    # ...and the remedy names the very path that was written, not a manifest
    message = str(excinfo.value)
    assert "could NOT be restored" in message
    assert backup_path in message
    assert "transaction manifest" not in message
    assert "the live table still does not match the pre-change one" in message


def test_btrfs_failed_kernel_rescan_after_a_restored_table_names_the_partx_remedy(
    tmp_path, monkeypatch,
):
    """A failed `partx -u` is NOT a failed table write (L1 review, run 7, item A).

    `_restore_partition_table` writes the table back FIRST and only then rescans
    the kernel, so one `except ActionError` covers three distinguishable states:
    the table write failed, a `partx -d/-u/-a` failed after the write succeeded,
    or a `udevadm settle` failed. When the write succeeded the table IS restored
    and only the KERNEL is stale -- yet the old sentence said "the growth is
    still live, restore it by hand from <backup>", which is wrong about the
    table and offers an `sfdisk` restore that cannot fix a stale kernel. The
    sentence must be read back from the live table, never assumed.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    pre_change_table = host.dump()
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    # `_run_with_retries` sleeps 1s between the 5 attempts; this is a mechanism
    # test, not a timing one. The retry count itself is still exercised.
    monkeypatch.setattr("debian_install_v2.installer.time.sleep", lambda _seconds: None)

    calls = {"count": 0}
    host_run = host.run

    def dynamic(key, input):
        if key[:3] == ("/usr/bin/partx", "-u", "--nr"):
            calls["count"] += 1
            # The FIRST `partx -u` here is the forward grow's own rescan (it
            # must succeed, or nothing is grown); every further one belongs to
            # the restore loop (whose `--nr` is a range, `2:2`) and fails.
            if calls["count"] > 1:
                raise ActionError("action failed (1): partx -u could not update the kernel")
        return host_run(key, input)

    # Wrapping rather than replacing keeps the live-geometry model: everything
    # except the restore's own rescan still answers as a real host would.
    actions.dynamic = dynamic

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    # The table write DID reach the disk: the live table is the pre-change one
    # again (the fake host applies the same text a real `sfdisk --dump` reads).
    assert host.dump() == pre_change_table
    # So the sentence may not say the table is unrestored, nor that the growth
    # is still live: only the kernel's view is behind the table.
    assert "could NOT be restored" not in message
    assert "the growth is still live" not in message
    assert "the pre-change partition table IS restored" in message
    assert "KERNEL" in message
    # and the remedy is the command that finishes the job, not an sfdisk
    # restore of a table that is already correct.
    assert f"partx -u --nr {installer.root_number} /dev/{installer.root_disk}" in message


def test_btrfs_failed_table_write_still_says_the_table_is_unrestored(tmp_path):
    """The failed-write state keeps the unrestored wording, with read-back evidence.

    The distinguishing arm above must not swallow this one: when `sfdisk --force`
    itself fails, the live table still shows the grown root, so the sentence
    keeps "could NOT be restored" and the persisted backup path -- and says
    WHICH read-back proves it, so the claim is a measured fact, not a default.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    pre_change_table = host.dump()
    restore_argv = ("/usr/sbin/sfdisk", "--force", "--no-reread", "/dev/vda")
    actions.errors[restore_argv] = ActionError("action failed (1): the device refused the write")

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    assert "could NOT be restored" in message
    # the live table really is still the grown one, and the sentence says so
    assert host.dump() != pre_change_table
    assert "the live table still does not match the pre-change one" in message
    backups = sorted(
        path for path in actions.files if "/backups/ptable-" in path and path.endswith(".sfdisk")
    )
    assert len(backups) == 1, sorted(actions.files)
    assert backups[0] in message
    assert "transaction manifest" not in message


def test_btrfs_both_halves_clean_after_an_udev_failure_claims_no_stale_state(tmp_path):
    """A `udevadm settle` failure changes neither half, so the sentence says so.

    The third state of the same `except`: the table write and the rescan both
    succeeded, only a `udevadm settle` failed. Reporting that as a stale kernel
    would send the operator to run `partx -u` on a kernel that is already
    correct, so the arm reads BOTH halves back and, when both match, offers no
    restore command at all (review, L1 fix run 7).
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    pre_change_table = host.dump()
    settle_argv = ("/usr/bin/udevadm", "settle")
    restore_argv = ("/usr/sbin/sfdisk", "--force", "--no-reread", "/dev/vda")
    state = {"restored": False}
    host_run = host.run

    def dynamic(key, input):
        if key == restore_argv and input:
            # The table write goes through the model, then the settle AFTER it
            # fails: the write and the rescan both succeeded.
            handled, value = host_run(key, input)
            state["restored"] = True
            return handled, value
        if key == settle_argv and state["restored"]:
            raise ActionError("action failed (1): udevadm settle timed out")
        return host_run(key, input)

    actions.dynamic = dynamic

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    assert host.dump() == pre_change_table
    assert host.kernel_sectors == OLD_ROOT_SECTORS
    assert "the pre-change partition table IS restored" in message
    # both halves read back clean: no stale state, and no no-op restore remedy
    assert "neither a stale table nor a stale kernel" in message
    assert "partx -u --nr" not in message
    assert "could NOT be restored" not in message


def test_btrfs_grow_refusal_persisted_backup_is_planned_in_a_dry_run(tmp_path):
    """The backup write is in the dry-run trace and nothing is written for real."""
    actions = HostActions(dry_run=True)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)

    installer._grow_root_to_plan()

    writes = sorted(path for path in actions.dry_run_writes if "/backups/ptable-" in path)
    assert len(writes) == 2, writes
    backup_path = next(path for path in writes if not path.endswith(".sha256"))
    assert backup_path.endswith(".sfdisk")
    # the dry-run dump is the plan's own synthetic table, terminated once
    assert actions.dry_run_writes[backup_path].startswith("label: gpt")
    assert actions.dry_run_writes[backup_path].endswith("\n")
    assert not actions.dry_run_writes[backup_path].endswith("\n\n")
    # the planned-action trace lists the writes ...
    tee_paths = [
        action.argv[1] for action in actions.planned
        if action.argv[0].rsplit("/", 1)[-1] == "tee" and "/backups/ptable-" in action.argv[1]
    ]
    assert sorted(tee_paths) == writes
    # ...and nothing was written to disk: the state directory holds no backup
    assert not list((Path(installer.config.state_dir) / "backups").glob("ptable-*"))


def test_btrfs_grow_refusal_persists_the_backup_before_the_table_edit(tmp_path):
    """The persisted backup exists BEFORE `sfdisk -N` runs, not after a refusal.

    A run killed between the edit and the boundary check must still leave the
    pre-change table on disk; writing it only on the refusal path would leave
    exactly that window with nothing to restore from.
    """
    host = BtrfsLayoutHost()
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)

    installer._grow_root_to_plan()

    argvs = [action.argv for action in actions.planned]
    grow_index = next(index for index, argv in enumerate(argvs) if argv[:5] == _SFDISK_GROW[:5])
    backup_index = next(
        index for index, argv in enumerate(argvs)
        if "tee" in argv[0] and "/backups/ptable-" in argv[1] and argv[1].endswith(".sfdisk")
    )
    assert backup_index < grow_index, [argv for argv in argvs]
    assert installer.state.data["steps"]["root_resize"]["status"] == "success"


def test_btrfs_grow_refusal_does_not_claim_kernel_restore_it_did_not_confirm(tmp_path):
    """A restored table with a still-grown kernel is NOT "restored and confirmed".

    The witness for the D1 sentence: the table reads back correct, but the
    kernel ignored the rescan, so the rollback is half done. Reporting that as
    confirmed would certify exactly the stale-kernel state the restore exists
    to remove.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    host.kernel_shrinks_on_rescan = False
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    # the TABLE half succeeded, so it is not the read-back-mismatch sentence
    assert "the read-back does NOT match" not in message
    # ...but the kernel kept the grown root, so "restored and confirmed" is
    # NOT sayable here (and neither is the read-back-mismatch variant, which
    # would blame the TABLE for a KERNEL that did not follow the rescan)
    assert "restored and confirmed" not in message
    assert "KERNEL still reports" in message and str(host.kernel_sectors) in message
    # the remedy is the exact command that finishes the job (a correct one: it
    # names this disk's root partition number and device, not a placeholder)
    assert f"partx -u --nr {installer.root_number} /dev/{installer.root_disk}" in message
    assert host.kernel_sectors != OLD_ROOT_SECTORS
    assert installer.state.data["steps"]["root_resize"]["status"] != "success"


def test_the_restore_sentence_needs_the_kernel_half_of_a_sizeless_capture(tmp_path):
    """A capture that states no root size cannot confirm the KERNEL half.

    The table read-back matches, so a table-only sentence would say "restored
    and confirmed" on the one half it managed to check. The kernel comparison
    has no expected value here, so it must be reported as unconfirmed.
    """
    sizeless = (
        "label: gpt\ndevice: /dev/vda\n\n"
        f"/dev/vda2 : start={ROOT_START}, type={layout_policy.LINUX_FS_TYPE_GUID}\n"
    )
    installer = _btrfs_installer(tmp_path, config_overrides=SWAP_ON_OVERRIDES)
    installer._restore_partition_table = lambda *_a, **_k: None
    installer._run = lambda argv, *_a, **_k: sizeless

    sentence = installer._restore_pre_change_table(sizeless, "/state/backups/ptable-1.sfdisk")

    assert "does not state the root partition's size" in sentence
    assert "restored and confirmed" not in sentence


def test_the_restore_sentence_reports_an_unreadable_kernel_size_as_unconfirmed(tmp_path):
    """A kernel size that cannot be read is NOT a confirmation."""
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    dump = host.dump()
    # The read-back must return the restored table, so the vertex moves on to
    # the kernel comparison; only the kernel size read fails.
    installer = _btrfs_installer(tmp_path, actions=_layout_actions(host), config_overrides=SWAP_ON_OVERRIDES)
    installer._restore_partition_table = lambda *_a, **_k: None

    def unreadable():
        raise ActionError("action failed (1): cannot open /dev/vda2")

    installer._kernel_partition_sectors = unreadable

    sentence = installer._restore_pre_change_table(dump, "/state/backups/ptable-1.sfdisk")

    assert "root size could not be read back" in sentence
    assert "restored and confirmed" not in sentence


def test_btrfs_grow_refusal_does_not_claim_a_restore_it_did_not_confirm(tmp_path, monkeypatch):
    """The restore sentence is a read-back fact, never a constant (finding M1).

    `_restore_partition_table` does not verify its own result, so a restore
    whose write did nothing must NOT be reported as a restore.
    """
    host = _swap_plan_host(swap_start=OLD_ROOT_SECTORS + ROOT_START)
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    monkeypatch.setattr(type(installer), "_restore_partition_table", lambda *_a, **_k: None)

    with pytest.raises(InstallerError, match="start before it") as excinfo:
        installer._grow_root_to_plan()

    message = str(excinfo.value)
    assert "was restored and confirmed" not in message
    assert "the read-back does NOT match" in message
    assert installer.state.data["steps"]["root_resize"]["status"] != "success"


def test_btrfs_grow_refuses_when_the_filesystem_size_cannot_be_read(tmp_path):
    """A success that cannot be measured is not a success (the seam's own rule)."""
    host = _unreadable_show()
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)

    with pytest.raises(InstallerError, match="could not read the btrfs backing device size"):
        installer._grow_root_to_plan()

    assert installer.state.data["steps"].get("root_resize", {}).get("status") != "success"


def test_btrfs_grow_refuses_a_filesystem_short_of_its_partition(tmp_path, monkeypatch):
    """`resize max` exited 0 but the filesystem did not follow: a refusal, never a success."""
    host = _swap_plan_host()
    actions = _layout_actions(host)
    installer = _btrfs_installer(tmp_path, actions=actions, config_overrides=SWAP_ON_OVERRIDES)
    # the filesystem half of the seam does nothing, so the measured size stays short
    backend = type(installer._root_backend())()
    monkeypatch.setattr(backend, "grow_root", lambda *_a, **_k: None)
    monkeypatch.setattr(installer, "_root_backend", lambda: backend)

    with pytest.raises(InstallerError, match="but the partition is"):
        installer._grow_root_to_plan()

    assert installer.state.data["steps"]["root_resize"]["status"] != "success"


def test_btrfs_stage_two_keeps_the_stage2_log_health_check(tmp_path):
    """The health gate keeps exactly one live stage2-log check on btrfs too."""
    partitioning = {**VALID_PARTITIONING, "data": {"kind": "none"}}
    missing_log = tmp_path / "absent.log"
    host = _swap_plan_host()
    installer = _stage_two_installer(
        tmp_path, _layout_actions(host),
        partitioning=partitioning,
        config_overrides={"run_zswap_config": False, "stage2_output": str(missing_log)},
    )
    installer._active_swap_sources = lambda: {}
    installer._health_gate_iocost = lambda: None

    with pytest.raises(InstallerError, match=f"stage2 log does not exist: {missing_log}"):
        installer._health_gate_swap_devices()


def test_btrfs_health_gate_verifies_the_activated_swaps(tmp_path):
    """The gate checks the same swap facts as ext4: PARTUUID, active, in fstab."""
    partitioning = {**VALID_PARTITIONING, "data": {"kind": "none"}}
    stage2_log = tmp_path / "stage2.log"
    stage2_log.write_text("running\n")
    host = _swap_plan_host(root_sectors=PLAN_ROOT_SECTORS, swap_start=SWAP_START)
    written: dict[str, str] = {}
    installer = _stage_two_installer(
        tmp_path, _layout_actions(host),
        partitioning=partitioning,
        config_overrides={
            "run_zswap_config": False, "stage2_output": str(stage2_log),
            **SWAP_ON_OVERRIDES,
        },
    )
    installer._read_fstab_lines = lambda: written.get("/etc/fstab", "").splitlines()
    planner_write = installer.actions.write_file
    installer.actions.write_file = lambda path, content, mode=0o644: (
        written.__setitem__(path, content), planner_write(path, content, mode)
    )[1]

    installer._activate_swap_partitions()
    installer._health_gate_swap_devices()

    assert written["/etc/fstab"].count(" swap ") == 4
    step = installer.state.data["steps"]["health_gate"]
    assert step["status"] == "success"
    assert "4 swaps verified" in step["detail"]
    assert "pending" not in step["detail"]



def test_btrfs_stage_one_records_resize_skips_without_calling_ext4_hooks(tmp_path, monkeypatch):
    actions = BoundaryActions()
    installer = _btrfs_installer(
        tmp_path,
        actions=actions,
        state=RecordingState({"root_shrink": {"status": "planned"}}),
    )
    for name in ("_configure_root_cap_boot_guards", "_plan_root_shrink"):
        monkeypatch.setattr(installer, name, lambda name=name: (_ for _ in ()).throw(
            AssertionError(f"ext4-only {name} ran on btrfs")
        ))

    installer._mark_btrfs_stage1_layout_skips()

    step = installer.state.data["steps"]["root_shrink"]
    assert step["status"] == "skipped"
    # The retired refusal code must not survive in the record: CHANGES.md names
    # it retired, and a record that still carries it reads as a refusal that
    # can be matched. The detail says what is absent instead.
    assert "btrfs_root_resize_unsupported" not in step["detail"]
    assert "no btrfs shrink hook" in step["detail"]
    assert not actions.planned


def test_stage_one_btrfs_branch_does_not_plan_shrink_or_partition(tmp_path, monkeypatch):
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    events = []
    def record(*_args, _name, **_kwargs):
        events.append(_name)

    for name in (
        "_secure_bootstrap_files", "_configure_persistent_ssh_keys", "_configure_controller_ssh_key",
        "_configure_journald", "_hold_apt_timers", "_configure_apt", "_packages",
        "_install_notify_helper", "_configure_users", "_install_docker",
        "_configure_docker_daemon", "_configure_docker_cleanup", "_configure_apt_auto_upgrade",
        "_upgrade_at_install", "_configure_control_plane_memory_min", "_install_stage2", "_reboot",
    ):
        monkeypatch.setattr(installer, name, lambda *args, name=name, **kwargs: record(*args, _name=name, **kwargs))

    installer._stage1()

    assert events[-3:] == ["_configure_control_plane_memory_min", "_install_stage2", "_reboot"]
    assert "_resolve_root_shrink_plan" not in events
    assert "_remove_managed_swap_backings" not in events
    assert "root_shrink" in installer.state.data["steps"]
    assert installer.state.data["steps"]["root_shrink"]["status"] == "skipped"
    _assert_btrfs_command_allowlist(actions, set())


# -------------------------------------------------------------- subvolumes
def test_nocow_is_set_on_the_empty_subvolume_before_any_file_activity(tmp_path):
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    create = ("/usr/bin/btrfs", "subvolume", "create", "/.top/@cow")
    chattr = ("/usr/bin/chattr", "+C", "/.top/@cow")
    actions = BoundaryActions(errors={show: ActionError("action failed (1): not a subvolume")})
    installer = _btrfs_installer(tmp_path, actions=actions)

    assert installer._ensure_btrfs_subvolume("@cow", True) == "/.top/@cow"

    assert [action.argv for action in actions.planned] == [show, create, chattr]
    assert not actions.files
    assert all(action.dangerous for action in actions.planned[1:])


def test_subvolume_rerun_accepts_the_same_nocow_property_without_mutation(tmp_path):
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    lsattr = ("/usr/bin/lsattr", "-d", "/.top/@cow")
    actions = BoundaryActions(
        outputs={show: "Name: @cow\n", lsattr: "---------------C------ /.top/@cow\n"},
        existing={"/.top/@cow"},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)

    assert installer._ensure_btrfs_subvolume("@cow", True) == "/.top/@cow"
    assert [action.argv for action in actions.planned] == [show, lsattr]


def test_subvolume_rerun_with_different_nocow_property_is_refused(tmp_path):
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    lsattr = ("/usr/bin/lsattr", "-d", "/.top/@cow")
    find = (
        "/usr/bin/find", "/.top/@cow",
        "-mindepth", "1", "-maxdepth", "1", "-print", "-quit",
    )
    actions = BoundaryActions(
        outputs={
            show: "Name: @cow\n",
            lsattr: "---------------------- /.top/@cow\n",
            find: "/.top/@cow/data\n",
        },
        existing={"/.top/@cow"},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)

    with pytest.raises(InstallerError, match="btrfs_subvolume_properties_differ"):
        installer._ensure_btrfs_subvolume("@cow", True)


def test_existing_empty_subvolume_recovers_missing_nocow(tmp_path):
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    lsattr = ("/usr/bin/lsattr", "-d", "/.top/@cow")
    find = (
        "/usr/bin/find", "/.top/@cow",
        "-mindepth", "1", "-maxdepth", "1", "-print", "-quit",
    )
    chattr = ("/usr/bin/chattr", "+C", "/.top/@cow")
    actions = BoundaryActions(
        outputs={show: "Name: @cow\n", lsattr: "---------------------- /.top/@cow\n"},
        existing={"/.top/@cow"},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)

    assert installer._ensure_btrfs_subvolume("@cow", True) == "/.top/@cow"
    assert [action.argv for action in actions.planned] == [show, lsattr, find, chattr]


def test_existing_non_subvolume_path_is_a_named_property_refusal(tmp_path):
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    actions = BoundaryActions(
        errors={show: ActionError("action failed (1): not a subvolume")},
        existing={"/.top/@cow"},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)

    with pytest.raises(InstallerError, match="btrfs_subvolume_properties_differ"):
        installer._ensure_btrfs_subvolume("@cow", False)


def test_top_level_mount_must_be_subvolid_five(tmp_path):
    argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE,FSROOT", "/.top")
    actions = BoundaryActions(outputs={argv: "/dev/vda2 btrfs /@rootfs\n"})
    installer = _btrfs_installer(tmp_path, actions=actions)

    with pytest.raises(InstallerError, match="btrfs_top_level_required"):
        installer._require_btrfs_top_level()


@pytest.mark.parametrize(
    "row",
    [
        "/dev/vda2 tmpfs /\n",
        "/dev/vdb2 btrfs /\n",
        "/dev/vda3 btrfs /\n",
        "/dev/vdas2 btrfs /\n",
        "tmpfs tmpfs /\n",
    ],
)
def test_top_level_mount_must_be_the_btrfs_root_partition(tmp_path, row):
    argv = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE,FSROOT", "/.top")
    actions = BoundaryActions(outputs={argv: row})
    installer = _btrfs_installer(tmp_path, actions=actions)

    with pytest.raises(InstallerError, match="btrfs_top_level_required") as exc_info:
        installer._require_btrfs_top_level()
    assert "/dev/vda2" in str(exc_info.value)


def test_fstab_subvolume_lines_use_root_options_plus_user_subvol_rm_allowed(tmp_path, monkeypatch):
    top = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE,FSROOT", "/.top")
    show_cow = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    show_nocow = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow-nocow")
    create_cow = ("/usr/bin/btrfs", "subvolume", "create", "/.top/@cow")
    create_nocow = ("/usr/bin/btrfs", "subvolume", "create", "/.top/@cow-nocow")
    chattr_nocow = ("/usr/bin/chattr", "+C", "/.top/@cow-nocow")
    findmnt_cow = ("/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE,TARGET,FSROOT", "/srv/cow")
    findmnt_nocow = (
        "/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE,TARGET,FSROOT", "/srv/cow-nocow",
    )
    actions = BoundaryActions(
        outputs={top: "/dev/vda2 btrfs /\n"},
        errors={show_cow: ActionError("action failed (1): no subvolume"), show_nocow: ActionError("action failed (1): no subvolume"),
                findmnt_cow: ActionError("action failed (1): not mounted"),
                findmnt_nocow: ActionError("action failed (1): not mounted")},
    )
    installer = _btrfs_installer(
        tmp_path,
        actions=actions,
        partitioning={**VALID_PARTITIONING, "data": {
            "kind": "subvolumes", "volumes": [COW_VOLUME, NOCOW_VOLUME],
        }},
    )
    monkeypatch.setattr(
        installer,
        "_read_fstab_lines",
        lambda: ["UUID=root / btrfs noatime,compress=zstd:3 0 0"],
    )
    monkeypatch.setattr(installer, "_packages", lambda *args, **kwargs: None)

    installer._configure_btrfs_subvolumes(installer._data_area_cfg())

    fstab = actions.files["/etc/fstab"]
    assert "UUID=root /srv/cow btrfs noatime,compress=zstd:3,user_subvol_rm_allowed,subvol=@cow 0 0" in fstab
    assert "UUID=root /srv/cow-nocow btrfs noatime,compress=zstd:3,user_subvol_rm_allowed,subvol=@cow-nocow 0 0" in fstab
    assert create_cow in [action.argv for action in actions.planned]
    assert create_nocow in [action.argv for action in actions.planned]
    assert chattr_nocow in [action.argv for action in actions.planned]
    assert ("/usr/bin/mount", "/srv/cow") in [action.argv for action in actions.planned]
    assert ("/usr/bin/mount", "/srv/cow-nocow") in [action.argv for action in actions.planned]
    assert installer.state.data["steps"]["data_area"]["status"] == "success"


def test_existing_mount_is_accepted_only_for_the_configured_subvolume(tmp_path, monkeypatch):
    top = ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE,FSROOT", "/.top")
    show = ("/usr/bin/btrfs", "subvolume", "show", "/.top/@cow")
    lsattr = ("/usr/bin/lsattr", "-d", "/.top/@cow")
    findmnt = ("/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE,TARGET,FSROOT", "/srv/cow")
    actions = BoundaryActions(outputs={
        top: "/dev/vda2 btrfs /\n",
        show: "Name: @cow\n",
        lsattr: "---------------------- /.top/@cow\n",
        findmnt: "/dev/vda2[/@cow] btrfs /srv/cow /@cow\n",
    })
    installer = _btrfs_installer(tmp_path, actions=actions)
    monkeypatch.setattr(installer, "_read_fstab_lines", lambda: ["UUID=root / btrfs defaults 0 0"])
    monkeypatch.setattr(installer, "_packages", lambda *args, **kwargs: None)

    installer._configure_btrfs_subvolumes(installer._data_area_cfg())

    assert ("/usr/bin/mount", "/srv/cow") not in [action.argv for action in actions.planned]
    actions.outputs[findmnt] = "/dev/vda2[/@rootfs] btrfs /srv/cow /@rootfs\n"
    actions.planned.clear()
    with pytest.raises(InstallerError, match="btrfs_subvolume_mount_differs"):
        installer._configure_btrfs_subvolumes(installer._data_area_cfg())
    assert ("/usr/bin/mount", "/srv/cow") not in [action.argv for action in actions.planned]
    actions.outputs[findmnt] = "/dev/vdb2[/@cow] btrfs /srv/cow /@cow\n"
    actions.planned.clear()
    with pytest.raises(InstallerError, match="btrfs_subvolume_mount_differs"):
        installer._configure_btrfs_subvolumes(installer._data_area_cfg())
    assert ("/usr/bin/mount", "/srv/cow") not in [action.argv for action in actions.planned]


def test_subvolume_names_are_top_level_and_reserved_names_are_refused():
    for name in ("home", "@/etc", "@os-000001-20261124-121500Z-host", "@docker", "a" * 50):
        partitioning = {
            **VALID_PARTITIONING,
            "data": {"kind": "subvolumes", "volumes": [{"name": name, "mount": "/srv/x"}]},
        }
        with pytest.raises(layout_policy.LayoutPolicyError, match="name"):
            layout_policy.disk_spec(
                partitioning, root_fs="btrfs", schema_version=2,
                swap_policy="off", swap_partition_count=0,
            )


def test_multiple_data_subvolumes_do_not_accept_nested_mounts():
    partitioning = {
        **VALID_PARTITIONING,
        "data": {"kind": "subvolumes", "volumes": [
            {"name": "@a", "mount": "/srv/a"},
            {"name": "@b", "mount": "/srv/a/nested"},
        ]},
    }
    with pytest.raises(layout_policy.LayoutPolicyError, match="mount point collision"):
        layout_policy.disk_spec(
            partitioning, root_fs="btrfs", schema_version=2,
            swap_policy="off", swap_partition_count=0,
        )


# ------------------------------------------------------ swap / benchmark / cloud-init


def test_btrfs_benchmark_skip_is_still_named_and_swap_is_no_longer_pending(tmp_path, monkeypatch):
    """The benchmark skip keeps its name; the swap and grow skips are gone.

    A swap record that still says "pending" while the swaps are active would be
    a false statement in the install record and the completion summary, and so
    would a health gate that never checked a device.
    """
    stage2_log = tmp_path / "stage2.log"
    stage2_log.write_text("running\n")
    partitioning = {**VALID_PARTITIONING, "data": {"kind": "none"}}
    host = _swap_plan_host()
    actions = _layout_actions(host)
    written: dict[str, str] = {}

    def write_file(path, content, mode=0o644):
        written[path] = content

    installer = _fstab_installer(
        tmp_path,
        partitioning=partitioning,
        config_overrides={
            "stage2_output": str(stage2_log), "run_zswap_config": False,
            **SWAP_ON_OVERRIDES,
        },
        fstab_rows=lambda: written.get("/etc/fstab", "").splitlines(),
    )
    installer.actions = actions
    installer.actions.write_file = write_file

    for name in (
        "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
        "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
        "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_configure_iocost",
        "_configure_data_area", "_verify_control_plane_memory_min",
        "_run_cpu_benchmark", "_release_apt_timers", "_cleanup_cloud_init_cache",
        "_snapshot_host_setup_once",
    ):
        monkeypatch.setattr(installer, name, lambda *args, **kwargs: None)
    installer._stage2()

    steps = installer.state.data["steps"]
    assert "iobench_raw_unavailable_on_btrfs" in steps["io_benchmark"]["detail"]
    assert "Q-A" in steps["io_benchmark"]["detail"]
    assert "btrfs_swap_stage_two_pending" not in str(steps)
    assert "btrfs_root_grow_stage_two_pending" not in str(steps)
    assert "btrfs_swap_needs_p3" not in str(steps)
    assert steps["health_gate"]["status"] == "success"
    assert "4 swaps verified" in steps["health_gate"]["detail"]
    _assert_btrfs_command_allowlist(
        actions,
        {"btrfs", "blkid", "blockdev", "findmnt", "mkdir", "mkswap", "partx",
         "sfdisk", "swapon", "systemctl", "tee", "udevadm", "chattr", "find",
         "lsattr"},
    )


def test_btrfs_iocost_ignores_a_stale_benchmark_file_and_names_the_skip(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    (state_dir / "io-benchmark.json").write_text(json.dumps({
        "results": {
            key: 1
            for key in (
                "rbps", "wbps", "rseqiops", "rrandiops", "wseqiops", "wrandiops",
            )
        }
    }), encoding="utf-8")
    actions = BoundaryActions(existing={"/etc/systemd/system/vbpub-iocost.service"})
    installer = _btrfs_installer(tmp_path, actions=actions)

    installer._configure_iocost()

    step = installer.state.data["steps"]["iocost"]
    assert step["status"] == "skipped"
    assert "iocost_not_configured_btrfs" in step["detail"]
    assert "install-time benchmark import on a btrfs root is pending" in step["detail"]
    assert actions.planned[0].argv == (
        "/usr/bin/systemctl", "disable", "vbpub-iocost.service",
    )
    assert not actions.files


def test_cloud_init_cleanup_absent_is_a_named_noop(tmp_path):
    actions = BoundaryActions(existing=set())
    installer = _btrfs_installer(
        tmp_path,
        actions=actions,
        config_overrides={"cloud_init_cleanup_mode": "clean"},
    )

    installer._cleanup_cloud_init_cache()

    step = installer.state.data["steps"]["cloud_init_cache_cleanup"]
    assert step["status"] == "skipped"
    assert "cloud_init_absent" in step["detail"]
    assert not actions.planned


# --------------------------------------------------------------- snapshots


def _snapshot_actions(**overrides) -> BoundaryActions:
    list_argv = ("/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND, "list")
    snapshot_argv = (
        "/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND,
        "snapshot", "--reason", "host-setup",
    )
    outputs = {list_argv: MANAGED_LIST}
    errors = {}
    outputs.update(overrides.pop("outputs", {}))
    errors.update(overrides.pop("errors", {}))
    return BoundaryActions(
        outputs=outputs,
        errors=errors,
        existing={ROLLBACK_STATE_COMMAND},
        **overrides,
    )


def _resume_btrfs_installer(
    tmp_path: Path, actions: BoundaryActions, monkeypatch,
) -> Installer:
    installer = _btrfs_installer(tmp_path, actions=actions)
    _stub_layout_steps(installer)
    store = StateStore(installer.config.state_dir)
    store.save_new(StateStore.new(installer.config))
    installer.state = store
    for name in (
        "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
        "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
        "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_configure_iocost",
        "_configure_data_area", "_health_gate_swap_devices",
        "_verify_control_plane_memory_min", "_run_cpu_benchmark",
        "_release_apt_timers", "_cleanup_cloud_init_cache",
    ):
        monkeypatch.setattr(installer, name, lambda *args, **kwargs: None)
    return installer


def _ext4_installer(tmp_path: Path, monkeypatch) -> Installer:
    """An ext4, schema-2 installer wired to a real StateStore."""
    config = Config(
        schema_version=2,
        swap_policy="on",
        swap_partition_count=4,
        credential_mode="systemd",
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
    )
    installer = Installer(config, BoundaryActions(), inspect_host=False)
    installer._install_complete_marker = tmp_path / "install-v2-complete"
    installer.root_fs = "ext4"
    installer.root_disk = "vda"
    installer.root_partition_path = "/dev/vda3"
    installer.root_number = 3
    store = StateStore(config.state_dir)
    store.save_new(StateStore.new(config))
    installer.state = store
    monkeypatch.setattr(installer, "_secure_bootstrap_files", lambda: None)
    return installer


def test_host_setup_snapshot_runs_once_and_is_the_last_successful_step(tmp_path):
    actions = _snapshot_actions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    _stub_layout_steps(installer)
    installer._configure_control_plane_memory_min = lambda: installer._mark_step("memory", "success")
    installer._packages = lambda *args, **kwargs: installer._mark_step("packages", "success")
    for name in (
        "_configure_zswap", "_configure_cgroup2_flags", "_configure_ksm",
        "_configure_oomd", "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot",
        "_run_io_benchmark", "_configure_iocost", "_configure_data_area",
        "_health_gate_swap_devices", "_verify_control_plane_memory_min",
        "_run_cpu_benchmark", "_release_apt_timers", "_cleanup_cloud_init_cache",
    ):
        setattr(installer, name, lambda name=name: None)

    installer._stage2()

    steps = installer.state.data["steps"]
    successful = [name for name, value in steps.items() if value["status"] == "success"]
    assert successful[-1] == "host_setup_snapshot"
    snapshot_calls = [
        action.argv for action in actions.planned
        if action.argv[4:] == ("snapshot", "--reason", "host-setup")
    ]
    assert len(snapshot_calls) == 1
    assert actions.planned[-1].argv == (
        "/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND,
        "snapshot", "--reason", "host-setup",
    )
    assert actions.planned[-1].dangerous is True
    _assert_btrfs_command_allowlist(actions, {"env", "tee"})


def test_successful_host_setup_snapshot_is_not_repeated_on_retry(tmp_path):
    actions = _snapshot_actions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._snapshot_host_setup_once()
    first_calls = list(actions.planned)
    installer._snapshot_host_setup_once()

    assert actions.planned == first_calls


def test_host_setup_snapshot_failure_is_visible_and_marks_the_step_failed(tmp_path):
    snapshot_argv = (
        "/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND,
        "snapshot", "--reason", "host-setup",
    )
    actions = _snapshot_actions(errors={snapshot_argv: ActionError("snapshot failed")})
    installer = _btrfs_installer(tmp_path, actions=actions, state=RecordingState())

    with pytest.raises(ActionError, match="snapshot failed"):
        installer._snapshot_host_setup_once()

    step = installer.state.data["steps"]["host_setup_snapshot"]
    assert step["status"] == "failed"
    assert "snapshot failed" in step["detail"]


def test_snapshot_step_is_pending_when_the_snapshot_command_runs(tmp_path):
    snapshot_argv = (
        "/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND,
        "snapshot", "--reason", "host-setup",
    )
    actions = _snapshot_actions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    observed = []
    real_run = actions.run

    def run(argv, *args, **kwargs):
        if tuple(argv) == snapshot_argv:
            observed.append(
                installer.state.load()["steps"]["host_setup_snapshot"]["status"]
            )
        return real_run(argv, *args, **kwargs)

    actions.run = run
    installer._snapshot_host_setup_once()

    assert observed == ["run"]
    assert installer.state.data["steps"]["host_setup_snapshot"]["status"] == "success"


def test_layer_absent_or_unmanaged_root_takes_no_snapshot(tmp_path):
    actions = BoundaryActions(existing=set())
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._snapshot_host_setup_once()
    assert installer.state.data["steps"]["host_setup_snapshot"]["status"] == "skipped"
    assert "rollback_layer_absent" in installer.state.data["steps"]["host_setup_snapshot"]["detail"]
    assert not actions.planned

    list_argv = ("/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND, "list")
    actions = BoundaryActions(
        outputs={
            list_argv: (
                "@os-000001-20261124-121500Z-host "
                "kernel=6.12.0-1-amd64 reason=running\n"
            )
        },
        existing={ROLLBACK_STATE_COMMAND, "/usr/local/sbin/dr-state"},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._snapshot_host_setup_once()
    assert installer.state.data["steps"]["host_setup_snapshot"]["status"] == "skipped"
    assert "rollback_layer_unmanaged" in installer.state.data["steps"]["host_setup_snapshot"]["detail"]
    assert [action.argv for action in actions.planned] == [list_argv]


def test_resume_completes_marker_before_the_last_snapshot_step(tmp_path, monkeypatch):
    actions = _snapshot_actions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    snapshot_probe = {}
    real_snapshot = installer._snapshot_host_setup_once

    def snapshot():
        snapshot_probe["marker"] = marker.exists()
        snapshot_probe["state"] = installer.state.load()
        real_snapshot()

    monkeypatch.setattr(installer, "_snapshot_host_setup_once", snapshot)

    assert installer.resume() is True

    assert snapshot_probe["marker"] is True
    assert snapshot_probe["state"]["phase"] == "done"
    assert snapshot_probe["state"]["status"] == "success"
    assert actions.planned[-1].argv[4:] == ("snapshot", "--reason", "host-setup")


def test_resume_failed_snapshot_removes_marker_and_fails_stage_two(tmp_path, monkeypatch):
    snapshot_argv = (
        "/usr/bin/env", "-u", "DR_STATE", ROLLBACK_STATE_COMMAND,
        "snapshot", "--reason", "host-setup",
    )
    actions = _snapshot_actions(errors={snapshot_argv: ActionError("snapshot failed")})
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    sentinel = Path(installer.config.state_dir) / STAGE2_INSTALLER_COMPLETE_SENTINEL

    with pytest.raises(ActionError, match="snapshot failed"):
        installer.resume()

    assert not marker.exists()
    assert not sentinel.exists()
    state = installer.state.load()
    assert state["status"] == "failed"
    assert state["phase"] == "stage2"
    assert "snapshot failed" in state["last_error"]
    assert actions.planned[-1].argv[4:] == ("snapshot", "--reason", "host-setup")


def test_btrfs_complete_summary_names_the_layer_skip(tmp_path, monkeypatch):
    actions = BoundaryActions(existing=set())
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    sent = []
    monkeypatch.setattr(installer, "_notify", lambda message, **_kwargs: sent.append(message))
    monkeypatch.setattr(Installer, "_notifications_enabled", property(lambda self: True))
    monkeypatch.setattr("debian_install_v2.installer.collect_host_facts", lambda _installer: {})
    monkeypatch.setattr(
        "debian_install_v2.installer.format_facts_html", lambda _facts: "",
    )

    installer.resume()

    assert any(
        "Install complete" in message and "rollback_layer_absent" in message
        for message in sent
    ), sent


# ------------------------------------------------------------- stage2 rerun


def test_stage2_dry_run_writes_neither_completion_nor_installer_sentinel(tmp_path):
    """A planned run must not make the host look complete or suppress the unit."""
    actions = BoundaryActions()
    actions.dry_run = True
    installer = _btrfs_installer(tmp_path, actions=actions)
    _stub_layout_steps(installer)
    marker = Path(installer.config.state_dir) / "stage2_done"
    sentinel = Path(installer.config.state_dir) / STAGE2_INSTALLER_COMPLETE_SENTINEL

    installer._stage2()

    assert not marker.exists()
    assert not sentinel.exists()


def test_caller_marker_with_unfinished_state_runs_stage2(
    tmp_path, monkeypatch,
):
    """stage2_done alone is caller evidence, not proof that stage two ran."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    called = []
    monkeypatch.setattr(installer, "_stage2", lambda: called.append("stage2"))
    monkeypatch.setattr(installer, "_remove_controller_ssh_key", lambda: None)

    assert installer.stage2_complete is False
    assert installer.resume() is True

    assert called == ["stage2"]
    state = installer.state.load()
    assert state["phase"] == "stage2"
    assert state["status"] == "running"


def test_failed_legacy_cleanup_is_not_settled_and_resume_reruns(
    tmp_path, monkeypatch,
):
    """A marker written before a failed cleanup tail does not settle stage two."""
    installer = _ext4_installer(tmp_path, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer._install_complete_marker.touch()
    installer.state.mark_step("cloud_init_cache_cleanup", "failed", "clean")
    installer.state.save(phase="stage2", status="failed")
    called = []
    monkeypatch.setattr(installer, "_stage2", lambda: called.append("stage2"))
    monkeypatch.setattr(installer, "_remove_controller_ssh_key", lambda: None)

    state = installer.state.load()
    assert marker.exists()
    assert installer._install_complete_marker.exists()
    assert state["steps"]["cloud_init_cache_cleanup"]["status"] == "failed"
    assert state["phase"] == "stage2"
    assert state["status"] == "failed"
    assert installer.stage2_complete is False
    assert installer.resume() is True

    assert called == ["stage2"]


@pytest.mark.parametrize("cleanup_status", ["success", "skipped"])
def test_legacy_disk_marker_survives_post_stage2_failure(
    tmp_path, monkeypatch, cleanup_status,
):
    """Successful or skipped cleanup proves a later failure happened after the guarded tail."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    install_complete = installer._install_complete_marker
    marker.touch()
    install_complete.touch()
    installer.state.mark_step("cloud_init_cache_cleanup", cleanup_status, cleanup_status)
    installer.state.save(phase="stage2", status="failed")
    monkeypatch.setattr(
        installer,
        "_stage2",
        lambda: (_ for _ in ()).throw(AssertionError("legacy stage2 reran")),
    )
    monkeypatch.setattr(
        installer,
        "_secure_bootstrap_files",
        lambda: (_ for _ in ()).throw(AssertionError("bootstrap cleanup reran")),
    )
    monkeypatch.setattr(
        installer,
        "_snapshot_host_setup_once",
        lambda: (_ for _ in ()).throw(AssertionError("snapshot reran")),
    )

    assert installer.stage2_complete is True
    assert installer.resume() is False
    assert not actions.planned


def test_legacy_fixed_marker_without_cleanup_step_is_not_complete(
    tmp_path, monkeypatch,
):
    """Both markers without the cleanup step are not enough to prove the guarded tail ran."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer._install_complete_marker.touch()
    installer.state.save(phase="stage2", status="failed")

    assert installer.stage2_complete is False


def test_legacy_fixed_marker_with_malformed_cleanup_status_is_not_complete(
    tmp_path, monkeypatch,
):
    """Malformed step data is incomplete evidence, not an exception from the predicate."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer._install_complete_marker.touch()
    manifest = installer.state.load()
    manifest["steps"]["cloud_init_cache_cleanup"] = {
        "status": ["malformed"],
        "detail": "foreign state",
    }
    installer.state.path.write_text(json.dumps(manifest), encoding="utf-8")

    assert installer.stage2_complete is False


def test_legacy_stage2_done_with_completed_state_is_a_pure_noop(
    tmp_path, monkeypatch,
):
    """A genuine pre-sentinel completion keeps its old resume-noop behavior."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer.state.save(phase="done", status="success")
    monkeypatch.setattr(
        installer,
        "_stage2",
        lambda: (_ for _ in ()).throw(AssertionError("completed stage2 reran")),
    )
    monkeypatch.setattr(
        installer,
        "_secure_bootstrap_files",
        lambda: (_ for _ in ()).throw(AssertionError("bootstrap cleanup reran")),
    )
    monkeypatch.setattr(
        installer,
        "_snapshot_host_setup_once",
        lambda: (_ for _ in ()).throw(AssertionError("snapshot reran")),
    )

    assert installer.stage2_complete is True
    assert installer.resume() is False
    assert not actions.planned


def test_installer_sentinel_alone_marks_stage2_complete(tmp_path):
    """The installer-owned sentinel is sufficient without stage2_done or state."""
    actions = BoundaryActions(errors={
        ("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/"):
            HostIdentityRefusal("host discovery must not run"),
    })
    installer = _btrfs_installer(tmp_path, actions=actions)
    sentinel = Path(installer.config.state_dir) / STAGE2_INSTALLER_COMPLETE_SENTINEL
    sentinel.touch()

    completed = Installer(installer.config, actions, inspect_host=False)
    completed._inspect_on_resume = True

    assert completed.stage2_complete is True
    assert completed.resume() is False
    assert not actions.planned


@pytest.mark.parametrize("state_content", [None, "{"])
def test_legacy_marker_with_missing_or_invalid_state_is_not_complete(
    tmp_path, state_content,
):
    """Caller-only markers cannot become completion through unreadable state."""
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    (state_dir / "stage2_done").touch()
    if state_content is not None:
        (state_dir / "state.json").write_text(state_content, encoding="utf-8")
    config = Config(
        state_dir=str(state_dir),
        log_dir=str(tmp_path / "logs"),
        credential_mode="systemd",
    )

    installer = Installer(config, BoundaryActions(), inspect_host=False)

    assert installer.stage2_complete is False


def test_caller_marker_with_invalid_utf8_state_is_not_complete(
    tmp_path, monkeypatch,
):
    """Invalid UTF-8 state is incomplete, not an exception from the predicate."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer.state.path.write_bytes(b"\xff")

    assert installer.stage2_complete is False


def test_contradictory_completed_state_is_not_complete(
    tmp_path, monkeypatch,
):
    """A caller marker cannot certify phase=done together with status=failed."""
    actions = BoundaryActions()
    installer = _resume_btrfs_installer(tmp_path, actions, monkeypatch)
    marker = Path(installer.config.state_dir) / "stage2_done"
    marker.touch()
    installer.state.save(phase="done", status="failed")

    assert installer.stage2_complete is False


# ------------------------------------------------------- stage2 unit / env


def test_stage_two_unit_has_the_exact_firstboot_cleanup_line(tmp_path):
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._install_stage2()

    unit = actions.files["/etc/systemd/system/vbpub-bootstrap-stage2.service"]
    completion = f"{installer.config.state_dir}/stage2_done"
    expected = (
        "ExecStartPost=/bin/sh -c 'if [ -e "
        f"{completion}"
        " ]; then exec /usr/bin/rm -f -- "
        "/root/.vbpub/firstboot.json /root/.vbpub/firstboot.started; fi'"
    )
    cleanup_lines = [line for line in unit.splitlines() if line.startswith("ExecStartPost=/bin/sh -c")]
    assert cleanup_lines == [expected]
    assert "Environment=DR_STATE=none" in unit.splitlines()
    assert "%" not in cleanup_lines[0]


def test_stage2_unit_guard_is_not_the_caller_marker(tmp_path):
    """A caller-written stage2_done must not suppress the reboot-crossing unit."""
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    caller_marker = Path(installer.config.state_dir) / "stage2_done"
    caller_marker.parent.mkdir(parents=True, exist_ok=True)
    caller_marker.touch()
    installer._install_stage2()

    unit = actions.files["/etc/systemd/system/vbpub-bootstrap-stage2.service"]
    state_dir = installer.config.state_dir
    guard_lines = [
        line for line in unit.splitlines()
        if line.startswith("ConditionPathExists=")
    ]
    assert guard_lines == [
        f"ConditionPathExists={state_dir}/stage1_done",
        f"ConditionPathExists=!{state_dir}/{STAGE2_INSTALLER_COMPLETE_SENTINEL}",
    ]
    assert f"ConditionPathExists=!{state_dir}/stage2_done" not in unit


@pytest.mark.parametrize(
    "failing_command",
    [
        ("/usr/bin/systemctl", "daemon-reload"),
        ("/usr/bin/systemctl", "enable", "vbpub-bootstrap-stage2.service"),
    ],
    ids=("daemon-reload", "enable"),
)
def test_stage_one_setup_failure_leaves_no_stage1_done_marker(
    tmp_path, failing_command,
):
    actions = BoundaryActions(
        errors={failing_command: ActionError("stage2 unit setup failed")},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / "stage1_done"
    marker.touch()

    with pytest.raises(ActionError, match="stage2 unit setup failed"):
        installer._install_stage2()

    assert not marker.exists()


def test_failed_retry_clears_stale_stage1_marker_at_stage_one_start(
    tmp_path, monkeypatch,
):
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / "stage1_done"
    marker.touch()

    def fail_early():
        raise RuntimeError("early stage-one failure")

    monkeypatch.setattr(installer, "_secure_bootstrap_files", fail_early)
    with pytest.raises(RuntimeError, match="early stage-one failure"):
        installer._stage1()

    assert not marker.exists()


def test_reboot_scheduling_failure_leaves_no_stage1_done_marker(tmp_path):
    reboot_argv = (
        "/usr/bin/systemd-run",
        "--on-active", "60",
        "--", "/usr/bin/systemctl", "reboot",
    )
    actions = BoundaryActions(
        errors={reboot_argv: ActionError("reboot scheduling failed")},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / "stage1_done"

    with pytest.raises(ActionError, match="reboot scheduling failed"):
        installer._install_stage2_and_reboot()

    assert not marker.exists()


def test_marker_cleanup_oserror_does_not_mask_the_original_failure(
    tmp_path, monkeypatch, caplog,
):
    reboot_argv = (
        "/usr/bin/systemd-run",
        "--on-active", "60",
        "--", "/usr/bin/systemctl", "reboot",
    )
    actions = BoundaryActions(
        errors={reboot_argv: ActionError("reboot scheduling failed")},
    )
    installer = _btrfs_installer(tmp_path, actions=actions)

    def fail_cleanup():
        raise OSError("cleanup failed")

    monkeypatch.setattr(installer, "_remove_stage1_complete_marker", fail_cleanup)
    with pytest.raises(ActionError, match="reboot scheduling failed"):
        installer._install_stage2_and_reboot()

    assert "could not remove the stage1 completion marker after failure" in caplog.text


REBOOT_SCHEDULE_ARGV = (
    "/usr/bin/systemd-run",
    "--on-active", "60",
    "--", "/usr/bin/systemctl", "reboot",
)
REBOOT_TIMER = "run-r1234567890abcdef.timer"
REBOOT_ACTIVE_ARGV = ("/usr/bin/systemctl", "is-active", REBOOT_TIMER)


def test_inactive_reboot_timer_fails_while_stage1_marker_is_absent(tmp_path):
    observed = {}

    def record_and_fail(key, _input):
        if key == REBOOT_ACTIVE_ARGV:
            observed["marker_at_is_active"] = marker.exists()
            raise ActionError("unit is inactive")
        return False, ""

    actions = BoundaryActions(
        outputs={REBOOT_SCHEDULE_ARGV: f"Running timer as unit: {REBOOT_TIMER}\n"},
        dynamic=record_and_fail,
    )
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER

    with pytest.raises(ActionError, match="unit is inactive"):
        installer._install_stage2_and_reboot()

    assert not marker.exists()
    assert observed == {"marker_at_is_active": False}
    assert REBOOT_ACTIVE_ARGV in [action.argv for action in actions.planned]


def test_dry_run_does_not_probe_timer_status(tmp_path):
    actions = BoundaryActions()
    actions.dry_run = True
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER

    installer._install_stage2_and_reboot()

    assert not [
        action for action in actions.planned
        if action.argv[:2] == ("/usr/bin/systemctl", "is-active")
    ]
    assert not marker.exists()


def test_active_scheduled_reboot_timer_leaves_stage1_marker(tmp_path):
    actions = BoundaryActions(outputs={
        REBOOT_SCHEDULE_ARGV: f"Running timer as unit: {REBOOT_TIMER}\n",
        REBOOT_ACTIVE_ARGV: "active\n",
    })
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER

    installer._install_stage2_and_reboot()

    assert marker.exists()
    assert REBOOT_ACTIVE_ARGV in [action.argv for action in actions.planned]


def test_stage1_marker_requires_successful_reboot_verification(tmp_path):
    actions = BoundaryActions(outputs={
        REBOOT_SCHEDULE_ARGV: f"Running timer as unit: {REBOOT_TIMER}\n",
        REBOOT_ACTIVE_ARGV: "active\n",
    })
    installer = _btrfs_installer(tmp_path, actions=actions)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER

    installer._install_stage2()
    assert not marker.exists()

    installer._install_stage2_and_reboot()
    assert marker.exists()
    assert REBOOT_ACTIVE_ARGV in [action.argv for action in actions.planned]


def test_deferred_reboot_writes_stage1_marker_for_manual_resume(tmp_path):
    actions = BoundaryActions()
    installer = _btrfs_installer(
        tmp_path,
        actions=actions,
        config_overrides={"never_reboot": True},
    )
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER

    installer._install_stage2_and_reboot()

    assert marker.exists()
    assert not [action for action in actions.planned if action.argv[0] == "/usr/bin/systemd-run"]


def test_bundle_completion_marker_is_distinct_from_the_stage_one_unit_condition(tmp_path):
    actions = BoundaryActions(outputs={
        REBOOT_SCHEDULE_ARGV: f"Running timer as unit: {REBOOT_TIMER}\n",
        REBOOT_ACTIVE_ARGV: "active\n",
    })
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._install_stage2_and_reboot()

    bundle = build_customscript_bundle(installer.config)
    unit = actions.files["/etc/systemd/system/vbpub-bootstrap-stage2.service"]
    stage_one_condition = next(
        line for line in unit.splitlines()
        if line.startswith("ConditionPathExists=") and not line.startswith("ConditionPathExists=!")
    )
    expected_marker = f"{installer.config.state_dir}/{CUSTOMSCRIPT_COMPLETE_MARKER}"
    assert bundle["completionMarker"] == expected_marker
    assert stage_one_condition == (
        f"ConditionPathExists={installer.config.state_dir}/{STAGE1_COMPLETE_MARKER}"
    )
    assert not Path(bundle["completionMarker"]).exists()
    assert Path(bundle["completionMarker"]).name == CUSTOMSCRIPT_COMPLETE_MARKER
    assert Path(stage_one_condition.split("=", 1)[1]).exists()


def test_prepare_fresh_install_clears_stale_marker_before_inspection_can_fail(
    tmp_path, monkeypatch,
):
    installer = _btrfs_installer(tmp_path)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER
    marker.touch()

    def fail_inspection():
        raise InstallerError("inspection failed")

    monkeypatch.setattr(installer, "inspect", fail_inspection)
    installer.prepare_fresh_install()
    with pytest.raises(InstallerError, match="inspection failed"):
        installer.inspect()

    assert not marker.exists()


def test_prepare_fresh_install_preserves_markers_on_completed_refusal(
    tmp_path, monkeypatch,
):
    installer = _btrfs_installer(tmp_path)
    marker = Path(installer.config.state_dir) / STAGE1_COMPLETE_MARKER
    marker.touch()
    completed = tmp_path / "install-v2-complete"
    completed.touch()
    monkeypatch.setattr(
        "debian_install_v2.installer.INSTALL_COMPLETE_MARKER", str(completed),
    )

    with pytest.raises(CompletedInstallRefusal, match="completion marker"):
        installer.prepare_fresh_install()

    assert marker.exists()


def test_stage_two_unit_full_render_is_golden(tmp_path):
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._install_stage2()

    unit = actions.files["/etc/systemd/system/vbpub-bootstrap-stage2.service"]
    working_directory = str(Path(__file__).resolve().parents[2])
    python = shutil.which("python3") or "/usr/bin/python3"
    state_dir = installer.config.state_dir
    expected = f"""\
[Unit]
Description=vbpub debian install stage2
After=network-online.target local-fs.target
Wants=network-online.target
ConditionPathExists={state_dir}/stage1_done
ConditionPathExists=!{state_dir}/{STAGE2_INSTALLER_COMPLETE_SENTINEL}
OnFailure=vbpub-bootstrap-failed@%n.service

[Service]
Type=oneshot
EnvironmentFile=-/etc/vbpub/bootstrap.env
Environment=DR_STATE=none
WorkingDirectory={working_directory}
# ONE launch path: the installed entrypoint puts the cli-extended wheel beside
# it on sys.path. `python3 -m debian_install_v2...` bypasses that and crashes
# with ModuleNotFoundError: cli_extended (live v1001 2026-10-06).
ExecStart={python} {working_directory}/debian-install-v2.py resume --yes
ExecStartPost=/bin/sh -c 'if [ -e {state_dir}/stage2_done ]; then exec /usr/bin/rm -f -- /root/.vbpub/firstboot.json /root/.vbpub/firstboot.started; fi'
TimeoutStartSec=infinity
StandardOutput=append:{installer.config.stage2_output}
StandardError=append:{installer.config.stage2_output}

[Install]
WantedBy=multi-user.target
"""
    assert unit == expected


def test_stage_units_export_dr_state_none(tmp_path):
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    installer._install_stage2()
    unit = actions.files["/etc/systemd/system/vbpub-bootstrap-stage2.service"]
    bundle = build_customscript_bundle(
        installer.config,
        repo_url="https://example.test/repo.git",
        repo_branch="main",
        repo_commit=None,
        bootstrap_url="https://example.test/bootstrap.py",
    )

    assert "Environment=DR_STATE=none" in unit
    assert "DR_STATE=none" in bundle["customScript"]


def test_stage2_completion_writes_installer_sentinel(tmp_path, monkeypatch):
    """Genuine btrfs completion writes the unit sentinel and preserves stage2_done."""
    actions = BoundaryActions()
    installer = _btrfs_installer(tmp_path, actions=actions)
    _stub_layout_steps(installer)
    for name in (
        "_configure_control_plane_memory_min", "_packages", "_configure_zswap",
        "_configure_cgroup2_flags", "_configure_ksm", "_configure_oomd",
        "_configure_fstrim", "_configure_tmp_size", "_configure_auto_reboot", "_run_io_benchmark",
        "_configure_iocost", "_configure_data_area", "_health_gate_swap_devices",
        "_verify_control_plane_memory_min", "_run_cpu_benchmark",
        "_release_apt_timers", "_cleanup_cloud_init_cache",
    ):
        monkeypatch.setattr(installer, name, lambda *args, **kwargs: None)
    installer._stage2()

    assert actions.files[INSTALL_COMPLETE_MARKER] == "schema_version=2\n"
    assert (Path(installer.config.state_dir) / "stage2_done").exists()
    assert (Path(installer.config.state_dir) / STAGE2_INSTALLER_COMPLETE_SENTINEL).exists()
    assert installer.state.saved[-1] == {"phase": "done", "status": "success"}


def test_invalid_schema_versions_still_fail_config_load():
    with pytest.raises(ConfigError, match="schema_version must be one of 1, 2"):
        load_config(raw_json='{"schema_version":3}')


@pytest.mark.parametrize("state_dir", [
    "/var/lib/v%b",
    "/var/lib/a b",
    "/var/lib/a'b",
    "/var/lib/$b",
    "/var/lib/*",
    "/var/lib/../escape",
])
def test_state_dir_outside_the_strict_safe_path_pattern_is_refused(state_dir):
    with pytest.raises(ConfigError, match="unsafe_state_path"):
        load_config(raw_json=json.dumps({"state_dir": state_dir}))
