"""Run bounded QEMU/TCG guests in a Docker container in the host background slice.

This is the general launcher. A `VmProfile` carries every product-specific
value (labels, names, sizing, forwarded ports) and is passed explicitly. Two
host-policy items are shared by all profiles and therefore name TrueNAS, the
first consumer: the registry of known guest labels (`KNOWN_VM_LABELS`) and the
historical admission lock filename. A consumer project either calls this
module's CLI (`vm-lab`, or `vm-lab/vm-lab` from a bare checkout; sizing on the command
line) or defines its own profile front, the way `truenas/unchained/tcg_vm.py` does.

The VM runs in its own Docker container so TCG CPU use and guest memory do not
consume the interactive devcontainer's cgroup. The launcher refuses to start
unless it can verify the configured systemd slice and available memory budget
through a running host cgroup inspector. The tool owns no VM state: every verb
that touches a guest takes the state directory of the project that owns it.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import errno
import fcntl
import hashlib
import json
import math
import os
import posixpath
import re
import secrets
import selectors
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import termios
import tempfile
import time
import tty
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping

from . import console as vm_lab_console
from . import text as vm_lab_text
from .console import ConsoleError


# Every VM label key any profile uses. Start admission counts running containers
# that carry ANY of these, so all profiles share one host-wide guest cap.
TRUENAS_VM_LABEL = "org.vbpub.truenas.tcg-vm"
GENERIC_VM_LABEL = "org.vbpub.vm-lab.vm"
# The one registry of known VM labels, as (label key, label value) pairs. Start
# admission counts running containers for EVERY pair, each with its own value.
# A profile whose pair is not listed here is refused at start (see cmd_start).
KNOWN_VM_LABELS: tuple[tuple[str, str], ...] = (
    (TRUENAS_VM_LABEL, "true"),
    (GENERIC_VM_LABEL, "true"),
)
# One admission lock file for every profile (the name is historical and fixed).
ADMISSION_LOCK_FILENAME = "truenas-tcg-vm-admission.lock"
CONTAINER_MEMORY_OVERHEAD_MIB = 512  # QEMU and guest overhead above guest RAM.
MIN_GUEST_MEMORY_MIB = 512
MAX_GUEST_MEMORY_MIB = 8192
MIN_GUEST_CPUS = 1
MAX_GUEST_CPUS = 4
MAX_FORWARDS = 8
BOOT_ORDERS = ("c", "dc")
PLAIN_HOST_FIXED_NETWORKS = ("bridge", "host", "none")
QCOW2_MAGIC = b"QFI\xfb"
BASE_FORMATS = ("auto", "qcow2", "raw")
RAW_DISK_NAME = "disk.raw"
QCOW2_OVERLAY_NAME = "disk-overlay.qcow2"
# A state directory's durable identity is a random nonce created in the directory
# itself, never a digest of pathname/device/inode coordinates. The file format and
# the Docker-label formula are versioned so an older label can be recognised and
# refused instead of being mistaken for a mismatch or a matching current label.
STATE_IDENTITY_FILENAME = ".vm-lab-state-identity"
STATE_IDENTITY_FORMAT = "vm-lab-state-identity-v1"
STATE_IDENTITY_LABEL_VERSION = "v2"
STATE_IDENTITY_LABEL_DOMAIN = b"vm-lab.state-identity-label/v2\0"
STATE_IDENTITY_MAX_BYTES = 512
STATE_IDENTITY_NONCE_PATTERN = re.compile(r"[0-9a-f]{64}")
STATE_IDENTITY_LABEL_PATTERN = re.compile(r"v2:[0-9a-f]{64}")
LEGACY_STATE_IDENTITY_LABEL_PATTERN = re.compile(r"[0-9a-f]{64}")
# A raw-disk checkpoint: a reflink clone of the guest's disk.raw beside it, taken
# while no guest runs on the state directory, so an experiment that goes wrong
# costs a restore instead of an install. The name is a plain filename stem so the
# files are recognisable both on disk (disk.snapshot-<label>.raw) and by verb.
SNAPSHOT_FILE_TEMPLATE = "disk.snapshot-{label}.raw"
SNAPSHOT_DIGEST_TEMPLATE = "disk.snapshot-{label}.raw.sha256"
SNAPSHOT_LABEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
CONFIG_DISK_CONTAINER_PATH = "/media/config.img"
# A full copy of a large base can take long; the default 30 s runner timeout is for Docker queries.
COPY_TIMEOUT_SECONDS = 3600
# Recorded for a raw guest as information; a resume does not compare them.
RAW_BASE_INFORMATIONAL_KEYS = ("base_disk", "base_size")
# runner.json records whether the last start used --serial-console (true/false). QEMU writes
# serial.log for EVERY guest, so the log existing says nothing about it; vm_lab_text reads this key.
SERIAL_CONSOLE_KEY = "serial_console"
# runner.json records how the last start booted the guest (absent means "c"). It is the same kind of
# record as the serial console: a resume may boot the disk ("c") after an installer boot ("dc").
BOOT_ORDER_KEY = "boot_order"
# How one start wired its inputs. Recorded, never compared: they are how a start boots the guest,
# not what the guest is.
RECORDED_START_KEYS = (SERIAL_CONSOLE_KEY, BOOT_ORDER_KEY)
PROMOTE_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
PROMOTE_HASH_CHUNK_BYTES = 1024 * 1024
# The QEMU container image of the generic profile: `vm-lab image build` makes it from the packaged qemu-image/,
# and `start` falls back to this tag when Docker has it (see resolve_qemu_image).
DEFAULT_QEMU_IMAGE_TAG = "vm-lab-qemu:local"
# Where the admission lock lives when git finds no repository next to the module (an installed wheel).
LOCK_DIR_ENV = "VM_LAB_ADMISSION_LOCK_DIR"
LOCK_DIR_HELP = (
    f"directory of the admission lock file, used only when no Git repository is found next to the installed "
    f"module (default: {LOCK_DIR_ENV}); give the repository's common Git directory to share the lock with "
    "the starts of every other profile and of a checkout"
)
# The image build context ships inside the package (package data `vm_lab/qemu-image`), so a checkout, an editable
# install and an installed wheel all find the Dockerfile next to this module.
QEMU_IMAGE_CONTEXT = Path(__file__).resolve().parent / "qemu-image"


class RunnerError(vm_lab_console.ConsoleCallError):
    """A fail-closed VM runner preflight or lifecycle error."""


class StateIdentityError(RunnerError):
    """The state directory's versioned identity is missing or invalid."""


class StateIdentityMissing(StateIdentityError):
    """The state directory has no versioned identity file yet."""


@dataclasses.dataclass(frozen=True)
class PortForward:
    """A TCP port forwarded from the container to the guest."""

    name: str
    host_port: int
    guest_port: int

    @property
    def env_name(self) -> str:
        return f"VM_{self.name.upper()}_PORT"


@dataclasses.dataclass(frozen=True)
class PublishedPort:
    """A host binding for one of the profile's named container forwards."""

    name: str
    host_port: int


@dataclasses.dataclass(frozen=True)
class VmProfile:
    """Everything that differs between consumers of the launcher.

    ``sizing_from_cli`` marks a profile whose guest memory, CPU count and port
    forwards are not fixed: the command line must supply ``--memory-mib``,
    ``--cpus`` and ``--forward``, and the start command works on a copy of the
    profile with those values filled in. Otherwise all three are fixed here.
    """

    program: str
    product: str
    description: str
    start_help: str
    vm_label: str
    state_label: str
    label_value: str
    socket_alias_prefix: str
    image_env: str
    extra_disk_drive_prefix: str
    extra_disk_serial_prefix: str
    readonly_media_path: str
    max_concurrent_guests: int
    default_max_concurrent_guests: int
    guest_memory_mib: int | None = None
    cpus: int | None = None
    forwards: tuple[PortForward, ...] = ()
    publish: tuple[PublishedPort, ...] = ()
    sizing_from_cli: bool = False
    display_device: str | None = None
    # The local image tag `start` falls back to when neither --image nor `image_env` is given and Docker has
    # that tag. None: no tag fallback (the profile's image comes from its own environment variable only).
    default_image: str | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.default_max_concurrent_guests <= self.max_concurrent_guests:
            raise RunnerError("default concurrent guest limit must be within the profile maximum")
        if self.guest_memory_mib is not None:
            validate_guest_memory_mib(self.guest_memory_mib)
        if self.cpus is not None:
            validate_guest_cpus(self.cpus)
        names = [forward.name for forward in self.forwards]
        if len(set(names)) != len(names):
            raise RunnerError("port forward names must be unique")
        if not self.sizing_from_cli and (
            self.guest_memory_mib is None or self.cpus is None or not self.forwards
        ):
            raise RunnerError("a fixed-size profile must define guest memory, CPUs and port forwards")
        if self.display_device is None and not self.sizing_from_cli:
            # Fixed-size profiles predate the explicit display choice. Their
            # historical behavior is QEMU's standard VGA device.
            object.__setattr__(self, "display_device", "std")
        if self.display_device is not None and self.display_device not in {"std", "virtio"}:
            raise RunnerError("display device must be 'std' or 'virtio'")

    @property
    def container_memory_bytes(self) -> int:
        assert self.guest_memory_mib is not None
        return (self.guest_memory_mib + CONTAINER_MEMORY_OVERHEAD_MIB) * 1024 * 1024

    @property
    def nano_cpus(self) -> int:
        assert self.cpus is not None
        return self.cpus * 1_000_000_000


GENERIC_PROFILE = VmProfile(
    program="vm_lab.py",
    product="vm-lab",
    description=(
        "Run bounded QEMU/TCG guests (no KVM) in Docker containers in the host background slice.\n\n"
        "Every verb that touches a guest takes the state directory of the project that owns it; "
        "this tool keeps no VM state. Guest RAM, CPU count and forwarded ports are required "
        "options of `start`."
    ),
    start_help="start a bounded local TCG guest",
    vm_label=GENERIC_VM_LABEL,
    state_label="org.vbpub.vm-lab.state-dir-sha256",
    label_value="true",
    socket_alias_prefix="vm-lab",
    image_env="VM_LAB_QEMU_IMAGE",
    extra_disk_drive_prefix="vmlabdata",
    extra_disk_serial_prefix="VMLAB",
    readonly_media_path="/media/vm-lab-readonly.iso",
    max_concurrent_guests=3,
    default_max_concurrent_guests=3,
    sizing_from_cli=True,
    default_image=DEFAULT_QEMU_IMAGE_TAG,
)


def validate_guest_memory_mib(value: int) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not MIN_GUEST_MEMORY_MIB <= value <= MAX_GUEST_MEMORY_MIB
    ):
        raise RunnerError(
            f"guest memory must be between {MIN_GUEST_MEMORY_MIB} and {MAX_GUEST_MEMORY_MIB} MiB"
        )


def validate_guest_cpus(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_GUEST_CPUS <= value <= MAX_GUEST_CPUS:
        raise RunnerError(f"guest CPU count must be between {MIN_GUEST_CPUS} and {MAX_GUEST_CPUS}")


def guest_memory_mib_argument(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer number of MiB") from None
    if not MIN_GUEST_MEMORY_MIB <= number <= MAX_GUEST_MEMORY_MIB:
        raise argparse.ArgumentTypeError(
            f"must be between {MIN_GUEST_MEMORY_MIB} and {MAX_GUEST_MEMORY_MIB}"
        )
    return number


def guest_cpus_argument(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer CPU count") from None
    if not MIN_GUEST_CPUS <= number <= MAX_GUEST_CPUS:
        raise argparse.ArgumentTypeError(f"must be between {MIN_GUEST_CPUS} and {MAX_GUEST_CPUS}")
    return number


def forward_argument(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"([0-9]+):([0-9]+)", value)
    if match is None:
        raise argparse.ArgumentTypeError("must be HOST:GUEST, two TCP port numbers")
    return int(match.group(1)), int(match.group(2))


def publish_argument(value: str) -> tuple[str, int]:
    match = re.fullmatch(r"([A-Za-z0-9_.-]+):([0-9]+)", value)
    if match is None:
        raise argparse.ArgumentTypeError("must be NAME:HOSTPORT, a forward name and a TCP host port")
    return match.group(1), int(match.group(2))


def forwards_from_pairs(pairs: list[tuple[int, int]]) -> tuple[PortForward, ...]:
    """Name command-line forwards fwd1, fwd2, ... in the order given."""
    if not pairs:
        raise RunnerError("at least one --forward HOST:GUEST is required")
    if len(pairs) > MAX_FORWARDS:
        raise RunnerError(f"at most {MAX_FORWARDS} port forwards can be given")
    return tuple(
        PortForward(name=f"fwd{index}", host_port=host, guest_port=guest)
        for index, (host, guest) in enumerate(pairs, start=1)
    )


def resolve_publish(profile: VmProfile, args: argparse.Namespace) -> tuple[PublishedPort, ...]:
    given = getattr(args, "publish", None)
    if given is None:
        return profile.publish
    return tuple(PublishedPort(name=name, host_port=host_port) for name, host_port in given)


def validate_publish(profile: VmProfile, publish: tuple[PublishedPort, ...], *, host_wide: bool = False) -> None:
    forwards = {forward.name for forward in profile.forwards}
    ports_by_name: dict[int, list[str]] = {}
    for binding in publish:
        if binding.name not in forwards:
            raise RunnerError(
                f"published forward {binding.name!r} does not name a forward of the "
                f"{profile.product} profile"
            )
        validate_port(binding.host_port, f"published host port of forward {binding.name}")
        ports_by_name.setdefault(binding.host_port, []).append(binding.name.upper())
    for names in ports_by_name.values():
        if len(names) > 1:
            raise RunnerError(f"{' and '.join(names)} published host ports must differ")
    if host_wide and not publish:
        raise RunnerError(f"--publish-host-wide requires at least one --publish for the {profile.product} profile")


def resolve_profile(profile: VmProfile, args: argparse.Namespace) -> VmProfile:
    """Return the profile a start command runs with, including its publish bindings."""
    if profile.sizing_from_cli:
        forwards = forwards_from_pairs(list(args.forward))
        for forward in forwards:
            validate_port(forward.guest_port, f"guest port of forward {forward.host_port}:{forward.guest_port}")
        profile = dataclasses.replace(
            profile,
            guest_memory_mib=args.memory_mib,
            cpus=args.cpus,
            forwards=forwards,
            display_device=args.display_device,
        )
    publish = resolve_publish(profile, args)
    validate_publish(profile, publish, host_wide=bool(getattr(args, "publish_host_wide", False)))
    return dataclasses.replace(profile, publish=publish)


START_TIMEOUT_SECONDS = 20
DOCKER_START_TIMEOUT_SECONDS = 120
STOP_TIMEOUT_SECONDS = 120
QMP_SOCKET_PATH_MAX_BYTES = 107
MAX_MEMORY_PSI_SOME_AVG10 = 10.0
MAX_MEMORY_PSI_FULL_AVG10 = 1.0
MAX_EXTRA_DISKS = 8
INSPECTOR_CGROUP_MOUNT = "/sys/fs/cgroup"
INSPECTOR_DBUS_MOUNT = "/run/dbus/system_bus_socket"
INSPECTOR_LABEL = "io.vbpub.hostctx"
SECURE_BOOT_CODE_FILENAME = "OVMF_CODE_4M.secboot.fd"
SECURE_BOOT_VARS_MARKER = b"Microsoft Corporation"
HOST_CGROUP_ROOT = Path("/sys/fs/cgroup")
HOST_PROC_ROOT = Path("/proc")
SYSTEMD_UNREADABLE_UINT64 = 2**64 - 1  # systemd reports an unreadable counter as UINT64_MAX.
# busctl get-property output per D-Bus type tag: `s "text"` and `t 123`.
BUSCTL_VALUE_PATTERNS = {"s": r's\s+"([^"]*)"', "t": r"t\s+([0-9]+)"}


@contextlib.contextmanager
def qmp_socket_address(socket_path: Path):
    """Yield a usable local pathname, aliasing long bind-mount paths briefly."""
    if len(os.fsencode(socket_path)) <= QMP_SOCKET_PATH_MAX_BYTES:
        yield socket_path
        return

    try:
        temporary_dir = tempfile.TemporaryDirectory(prefix="vm-lab-qmp-", dir="/tmp")
    except OSError as exc:
        raise RunnerError(f"cannot create a short QMP socket alias under /tmp: {exc}") from exc
    with temporary_dir:
        alias = Path(temporary_dir.name) / "qmp.sock"
        if len(os.fsencode(alias)) > QMP_SOCKET_PATH_MAX_BYTES:
            raise RunnerError(f"temporary QMP socket alias is unexpectedly long: {alias}")
        try:
            os.symlink(socket_path, alias)
        except OSError as exc:
            raise RunnerError(f"cannot create a short QMP socket alias for {socket_path}: {exc}") from exc
        yield alias


def prepare_unix_socket(socket_path: Path, purpose: str) -> None:
    """Remove only a stale Unix socket and refuse to replace a live or other path."""
    try:
        mode = socket_path.lstat().st_mode
    except FileNotFoundError:
        return
    except OSError as exc:
        raise RunnerError(f"cannot inspect {purpose} socket path {socket_path}: {exc}") from exc
    if not stat.S_ISSOCK(mode):
        raise RunnerError(f"refusing to replace non-socket {purpose} path {socket_path}")
    try:
        with qmp_socket_address(socket_path) as address:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(0.5)
                client.connect(str(address))
    except OSError as exc:
        if exc.errno not in {errno.ECONNREFUSED, errno.ENOENT}:
            raise RunnerError(
                f"cannot determine whether {purpose} socket is active at {socket_path}: {exc}"
            ) from exc
    else:
        raise RunnerError(f"{purpose} socket already accepts connections: {socket_path}")
    try:
        socket_path.unlink()
    except OSError as exc:
        raise RunnerError(f"cannot remove stale {purpose} socket {socket_path}: {exc}") from exc


def unix_socket_client_path(
    profile: VmProfile, state_dir: Path, socket_name: str, alias_prefix: str
) -> Path:
    """Return a short host path that reaches a socket in the state directory."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.sock", socket_name):
        raise RunnerError(f"invalid Unix socket basename {socket_name!r}")
    resolved_state = state_dir.resolve(strict=True)
    socket_path = resolved_state / socket_name
    if len(os.fsencode(socket_path)) <= QMP_SOCKET_PATH_MAX_BYTES:
        return socket_path
    digest = hashlib.sha256(os.fsencode(str(resolved_state))).hexdigest()[:16]
    alias = Path(tempfile.gettempdir()) / f"{profile.socket_alias_prefix}-{alias_prefix}-{digest}.sock"
    try:
        alias_mode = alias.lstat().st_mode
    except FileNotFoundError:
        alias_mode = None
    except OSError as exc:
        raise RunnerError(f"cannot inspect {alias_prefix} socket alias {alias}: {exc}") from exc
    if alias_mode is not None:
        if not stat.S_ISLNK(alias_mode) or os.readlink(alias) != str(socket_path):
            raise RunnerError(f"{alias_prefix} socket alias path is occupied by another object: {alias}")
        return alias
    try:
        os.symlink(socket_path, alias)
    except OSError as exc:
        raise RunnerError(f"cannot create short {alias_prefix} socket alias {alias}: {exc}") from exc
    return alias


def prepare_vnc_socket(socket_path: Path) -> None:
    """Remove only a stale VNC socket and refuse to replace a live or other path."""
    prepare_unix_socket(socket_path, "VNC")


def prepare_serial_socket(socket_path: Path) -> None:
    """Remove only a stale serial socket and refuse to replace a live or other path."""
    prepare_unix_socket(socket_path, "serial")


def vnc_socket_client_path(profile: VmProfile, state_dir: Path) -> Path:
    """Return a short host path to the VNC socket in the bind-mounted state directory."""
    return unix_socket_client_path(profile, state_dir, "vnc.sock", "vnc")


def serial_socket_client_path(profile: VmProfile, state_dir: Path) -> Path:
    """Return a short host path to the serial socket in the bind-mounted state directory."""
    return unix_socket_client_path(profile, state_dir, "serial.sock", "serial")


def parse_cpu_max(value: str) -> float | None:
    """Return the cgroup CPU quota in cores, or None for an unlimited quota."""
    parts = value.split()
    if len(parts) != 2:
        raise ValueError(f"malformed cpu.max value: {value!r}")
    if parts[0] == "max":
        return None
    quota, period = (int(part) for part in parts)
    if quota <= 0 or period <= 0:
        raise ValueError(f"invalid cpu.max value: {value!r}")
    return quota / period


def parse_memory_limit(value: str) -> int | None:
    """Return a cgroup memory limit in bytes, or None when it is unlimited."""
    value = value.strip()
    if value == "max":
        return None
    limit = int(value)
    if limit <= 0:
        raise ValueError(f"invalid memory limit: {value!r}")
    return limit


def parse_memory_psi(raw: str) -> tuple[float, float]:
    """Return memory PSI some/full avg10 percentages from cgroup v2 pressure."""
    values: dict[str, float] = {}
    for line in raw.splitlines():
        parts = line.split()
        if not parts or parts[0] not in {"some", "full"}:
            continue
        fields = dict(part.split("=", 1) for part in parts[1:] if "=" in part)
        if "avg10" not in fields:
            continue
        try:
            average = float(fields["avg10"])
        except ValueError as exc:
            raise ValueError(f"malformed memory PSI avg10 value: {fields['avg10']!r}") from exc
        if not math.isfinite(average) or average < 0:
            raise ValueError(f"invalid memory PSI avg10 value: {fields['avg10']!r}")
        values[parts[0]] = average
    if set(values) != {"some", "full"}:
        raise ValueError(f"memory PSI is missing some/full avg10 values: {raw!r}")
    return values["some"], values["full"]


def positive_finite_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero") from None
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return number


def positive_integer(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer greater than zero") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("must be an integer greater than zero")
    return number


def console_ctl_keys(value: str) -> str:
    """Validate queued send-key names before the parser can enqueue anything."""
    try:
        for sequence in value.split(","):
            for key in sequence.split("+"):
                vm_lab_console.validate_key_name(key)
    except ConsoleError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return value


def validate_slice_name(value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.@:-]+\.slice", value):
        raise RunnerError(f"invalid cgroup slice name {value!r}; expected a systemd .slice unit")


def validate_plain_host_slice_name(value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*\.slice", value):
        raise RunnerError(
            f"invalid cgroup slice name {value!r}; expected a plain systemd *.slice unit name"
        )


def validate_boot_order(value: str, *, has_readonly_media: bool) -> None:
    if value not in BOOT_ORDERS:
        raise RunnerError("--boot-order must be c or dc")
    if value == "dc" and not has_readonly_media:
        raise RunnerError("--boot-order dc requires --readonly-media, --iso, or --seed-iso")


def current_uid() -> int:
    """The real UID this process runs under; a seam so a test can state the UID it pretends to be."""
    return os.getuid()


def require_unprivileged_start() -> None:
    """Refuse a root `start`, before any Docker call and before anything is written.

    The container runs as the invoking UID, so a root invocation would run QEMU as container UID 0
    behind the otherwise hardened container. There is no override.

    The wording names no program: every front reaches this (`vm_lab.py` through `cmd_start`, a
    `tcg_vm.py` front directly while it prepares its default state directory) and `main` already
    prefixes the error with the front's own `program`.
    """
    if current_uid() == 0:
        raise RunnerError(
            "refusing to start a guest as root: run the start as an unprivileged user in the "
            "`docker` group; as root the guest's QEMU would run as container UID 0"
        )


def validate_plain_host_network(value: str) -> None:
    if value in PLAIN_HOST_FIXED_NETWORKS or value.startswith("container:"):
        raise RunnerError(
            f"plain-host --network must name a dedicated user-defined Docker network, not {value!r}"
        )


def validate_plain_host_network_identity(value: str, network_name: str, driver: str) -> None:
    if network_name != value:
        raise RunnerError(
            f"plain-host --network {value!r} resolved to Docker network {network_name!r}; "
            "pass the exact network name, not an ID or prefix"
        )
    if driver != "bridge":
        raise RunnerError(
            f"plain-host --network {value!r} must use Docker bridge driver, not {driver!r}"
        )


def validate_max_concurrent_guests(value: int, maximum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise RunnerError(
            f"max concurrent guests must be between 1 and {maximum}"
        )


def validate_active_guest_count(active_names: list[str], max_concurrent_guests: int, maximum: int) -> None:
    validate_max_concurrent_guests(max_concurrent_guests, maximum)
    if len(active_names) >= max_concurrent_guests:
        active = ", ".join(active_names) or "none reported"
        raise RunnerError(
            f"max concurrent guest limit {max_concurrent_guests} reached; active runner(s): {active}"
        )


def require_registered_profile(profile: VmProfile) -> None:
    """Refuse a profile whose label pair the admission count would not see."""
    if (profile.vm_label, profile.label_value) not in KNOWN_VM_LABELS:
        raise RunnerError(
            f"{profile.product} VM label {profile.vm_label}={profile.label_value} is not in "
            "KNOWN_VM_LABELS; its guests would not count against the host-wide guest cap"
        )


def active_guest_names() -> list[str]:
    """Names of running containers that carry any known VM label (host-wide cap)."""
    seen: set[str] = set()
    names: list[str] = []
    for label, value in KNOWN_VM_LABELS:
        ids = docker_run(["docker", "ps", "-q", "--filter", f"label={label}={value}"]).stdout.splitlines()
        for container_id in ids:
            if container_id in seen:
                continue
            seen.add(container_id)
            names.append(docker_inspect(container_id).get("Name", "").lstrip("/"))
    return names


def explicit_lock_dir(lock_dir: str | None, probe_error: str) -> Path:
    """The admission lock directory named by --lock-dir or VM_LAB_ADMISSION_LOCK_DIR (absolute, existing, writable).

    Used only when the Git probe next to this module found no repository (an installed wheel). Nothing is
    invented: with neither given, or a value that is not usable, the start is refused naming both.
    """
    source, value = ("--lock-dir", lock_dir) if lock_dir else (LOCK_DIR_ENV, os.environ.get(LOCK_DIR_ENV, ""))
    both = f"pass --lock-dir DIR or set {LOCK_DIR_ENV} to an absolute existing directory"
    if not value:
        raise RunnerError(f"cannot resolve the shared Git directory for VM admission: {probe_error}; {both}")
    path = Path(value)
    if not path.is_absolute() or not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
        raise RunnerError(f"{source} {value!r} is not an absolute, existing, writable directory; {both}")
    return path.resolve(strict=True)


def vm_start_lock_path(lock_dir: str | None = None) -> Path:
    """The one admission lock file: in the repository's shared Git directory, found by running git next to this module.

    When that probe fails (no repository around an installed wheel, no git), the directory comes from
    ``lock_dir`` (--lock-dir) or VM_LAB_ADMISSION_LOCK_DIR; the file name stays the same historical one,
    so TrueNAS starts and vm-lab starts take one lock when both name the same directory.
    """
    project = Path(__file__).resolve().parent
    try:
        result = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--git-common-dir"],
            text=True,
            capture_output=True,
            check=False,
        )
        probe_error = result.stderr.strip() or "git failed" if result.returncode else None
    except OSError as exc:
        probe_error = str(exc)
    if probe_error is not None:
        return explicit_lock_dir(lock_dir, probe_error) / ADMISSION_LOCK_FILENAME
    common_dir = Path(result.stdout.strip())
    if not common_dir.is_absolute():
        common_dir = project / common_dir
    try:
        common_dir = common_dir.resolve(strict=True)
    except OSError as exc:
        raise RunnerError(f"cannot resolve the shared Git directory for VM admission: {exc}") from exc
    if not common_dir.is_dir() or not os.access(common_dir, os.W_OK | os.X_OK):
        raise RunnerError(f"shared Git directory is not writable for VM admission: {common_dir}")
    return common_dir / ADMISSION_LOCK_FILENAME


@contextlib.contextmanager
def vm_start_admission_lock(program: str, lock_dir: str | None = None):
    """Serialize admission checks and container creation across this repository's worktrees."""
    lock_path = vm_start_lock_path() if lock_dir is None else vm_start_lock_path(lock_dir)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise RunnerError(f"cannot open VM admission lock {lock_path}: {exc}") from exc
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise RunnerError(f"VM admission lock is not a regular file: {lock_path}")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RunnerError(f"another {program} start is in progress; retry after it finishes") from exc
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def mount_source_for_path(
    namespace_path: Path,
    mounts: list[dict[str, Any]],
    *,
    require_writable: bool,
) -> str:
    """Map a local container path through Docker's authoritative mount table."""
    target = PurePosixPath(str(namespace_path))
    matches: list[tuple[int, PurePosixPath, str, bool]] = []
    for mount in mounts:
        destination = PurePosixPath(str(mount.get("Destination", "")))
        source = str(mount.get("Source", ""))
        if not destination.is_absolute() or not source.startswith("/"):
            continue
        try:
            relative = target.relative_to(destination)
        except ValueError:
            continue
        if require_writable and not mount.get("RW", False):
            continue
        matches.append((len(destination.parts), destination, source, bool(mount.get("RW", False))))
    if not matches:
        access = "writable " if require_writable else ""
        raise RunnerError(f"no {access}Docker mount contains {namespace_path}; refusing a namespace-wrong bind")
    _, destination, source, _ = max(matches, key=lambda entry: entry[0])
    relative = target.relative_to(destination)
    host_path = PurePosixPath(source) / relative
    return str(host_path)


def validate_memory_headroom(
    levels: list[dict[str, int | float | None]],
    *,
    requested_cpus: float,
    max_memory_psi_full_avg10: float = MAX_MEMORY_PSI_FULL_AVG10,
    allow_memory_psi_pressure: bool = False,
) -> None:
    """Use live PSI and hard limits for admission; memory.high and VM caps may overcommit.

    ``allow_memory_psi_pressure`` is an explicit one-run escape hatch for a
    human-authorized external-host probe. It skips only PSI threshold refusals;
    PSI readability, hard memory usage, finite limits, and CPU quota remain
    mandatory.
    """
    if not levels:
        raise RunnerError("host cgroup inspector returned no resource levels")
    target = levels[0]
    if target.get("memory_max") is None:
        raise RunnerError("selected background slice has no finite memory.max limit")
    available_cpus: list[float] = []
    for level in levels:
        raw_current = level.get("memory_current")
        if raw_current is None and level.get("memory_max") is not None:
            raise RunnerError(f"cannot read memory.current at finite cgroup {level['path']}")
        current = int(raw_current or 0)
        limit = level.get("memory_max")
        if limit is not None and current >= int(limit):
            raise RunnerError(
                f"memory.current {current} has reached hard memory.max {limit} at {level['path']}"
            )
        if limit is not None:
            some = level.get("memory_psi_some_avg10")
            full = level.get("memory_psi_full_avg10")
            if some is None or full is None:
                raise RunnerError(f"cannot read memory PSI at finite cgroup {level['path']}")
            if not allow_memory_psi_pressure and float(some) >= MAX_MEMORY_PSI_SOME_AVG10:
                raise RunnerError(
                    f"memory PSI some avg10 {some:g}% at {level['path']} meets or exceeds "
                    f"the {MAX_MEMORY_PSI_SOME_AVG10:g}% admission limit"
                )
            if not allow_memory_psi_pressure and float(full) >= max_memory_psi_full_avg10:
                raise RunnerError(
                    f"memory PSI full avg10 {full:g}% at {level['path']} meets or exceeds "
                    f"the {max_memory_psi_full_avg10:g}% admission limit"
                )
        cpu_limit = level.get("cpu_max")
        if cpu_limit is not None:
            available_cpus.append(float(cpu_limit))
    if available_cpus and min(available_cpus) < requested_cpus:
        raise RunnerError(
            f"VM requires {requested_cpus:g} CPUs but the tightest cgroup quota is {min(available_cpus):g}"
        )


def docker_run(argv: list[str], *, check: bool = True, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(argv, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RunnerError(f"command failed to run ({shlex.join(argv)}): {exc}") from exc
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RunnerError(f"command failed ({result.returncode}): {shlex.join(argv)}\n{detail}")
    return result


_DOCKER_CONTAINER_ABSENCE_PATTERN = re.compile(
    r"(?:error(?: response from daemon)?: )?no such (?:object|container): (?P<name>.*)",
    re.IGNORECASE,
)


def _docker_container_inspect_argv(name: str, *options: str) -> list[str]:
    """Build an inspect argv that cannot resolve a same-named non-container object."""
    return ["docker", "inspect", "--type", "container", name, *options]


def _docker_inspect_reports_container_absence(
    name: str, result: subprocess.CompletedProcess[str]
) -> bool:
    """Return true only for Docker's exact typed container-absence diagnostic."""
    if result.returncode == 0:
        return False
    detail = (result.stderr or result.stdout).strip()
    match = _DOCKER_CONTAINER_ABSENCE_PATTERN.fullmatch(detail)
    return match is not None and match.group("name") == name


def _docker_container_absent(name: str) -> bool:
    """Return true only when Docker explicitly reports that the container is absent."""
    result = docker_run(_docker_container_inspect_argv(name), check=False)
    if result.returncode == 0:
        return False
    if _docker_inspect_reports_container_absence(name, result):
        return True
    detail = (result.stderr or result.stdout).strip()
    raise RunnerError(
        f"cannot determine whether Docker container {name!r} exists: "
        f"docker inspect exited {result.returncode}: {detail!r}"
    )


def docker_inspect(name: str) -> dict[str, Any]:
    result = docker_run(
        _docker_container_inspect_argv(name, "--format", "{{json .}}"),
        check=False,
    )
    if result.returncode:
        raise RunnerError(f"Docker container {name!r} is not available: {result.stderr.strip()}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RunnerError(f"Docker returned malformed inspect data for {name!r}") from exc


def inspect_current_container() -> tuple[str, dict[str, Any]]:
    hostname = Path("/etc/hostname").read_text().strip()
    ids = docker_run(["docker", "ps", "-q", "--no-trunc"]).stdout.splitlines()
    matches: list[tuple[str, dict[str, Any]]] = []
    for container_id in ids:
        item = docker_inspect(container_id)
        if item.get("Config", {}).get("Hostname") == hostname:
            matches.append((container_id, item))
    if len(matches) != 1:
        raise RunnerError(
            f"expected one Docker container for cockpit hostname {hostname!r}; found {len(matches)}"
        )
    return matches[0]


def resolve_docker_path(path: Path, mounts: list[dict[str, Any]], *, writable: bool) -> str:
    resolved = path.resolve(strict=True)
    return mount_source_for_path(resolved, mounts, require_writable=writable)


def _has_mount(mounts: list[dict[str, Any]], source: str) -> bool:
    return any(mount.get("Source") == source and mount.get("Destination") == source for mount in mounts)


def _read_only_mount_problem(mounts: list[dict[str, Any]], source: str, description: str) -> str | None:
    """Return why a required host mount is absent or not read-only, or None when it is valid.

    Fails closed: every mount at the required path or beneath it must be read-only.
    """
    if not _has_mount(mounts, source):
        return f"{description} mount {source} is missing"
    for mount in mounts:
        destination = mount.get("Destination")
        if not isinstance(destination, str):
            continue
        if destination != source and not destination.startswith(source.rstrip("/") + "/"):
            continue
        if mount.get("RW") is True:
            return f"{description} mount {destination} is read-write; it must be read-only"
        if mount.get("RW") is not False:
            return f"{description} mount {destination} has no readable read-only state"
    return None


def find_cgroup_inspector() -> str:
    ids = docker_run(
        ["docker", "ps", "-q", "--no-trunc", "--filter", f"label={INSPECTOR_LABEL}=1"]
    ).stdout.splitlines()
    matches: list[str] = []
    matched_names: list[str] = []
    rejected: list[str] = []
    for container_id in ids:
        inspected = docker_inspect(container_id)
        labels = inspected.get("Config", {}).get("Labels") or {}
        if labels.get(INSPECTOR_LABEL) != "1":
            continue
        mounts = inspected.get("Mounts", [])
        problems = [
            problem
            for problem in (
                _read_only_mount_problem(mounts, INSPECTOR_CGROUP_MOUNT, "host cgroup"),
                _read_only_mount_problem(mounts, INSPECTOR_DBUS_MOUNT, "system D-Bus"),
            )
            if problem is not None
        ]
        name = (inspected.get("Name") or container_id).lstrip("/")
        if not problems:
            matches.append(container_id)
            matched_names.append(name)
        else:
            rejected.append(f"{name}: {'; '.join(problems)}")
    labelled_count = len(matches) + len(rejected)
    if labelled_count != 1 or rejected:
        details = []
        if len(matched_names) > 1:
            details.append(f" Labelled containers: {', '.join(matched_names)}.")
        if rejected:
            details.append(f" Invalid labelled containers: {'; '.join(rejected)}.")
        detail = "".join(details)
        remedy = (
            f" Start exactly one host cgroup inspector with Docker label {INSPECTOR_LABEL}=1."
            if labelled_count == 0
            else " Keep exactly one labelled inspector and make its cgroup and system D-Bus mounts read-only."
        )
        raise RunnerError(
            f"expected one running Docker container labelled {INSPECTOR_LABEL}=1 with read-only host "
            f"/sys/fs/cgroup and system D-Bus mounts; found {labelled_count}.{detail}{remedy}"
        )
    return matches[0]


def inspector_exec(inspector: str, argv: list[str]) -> str:
    return docker_run(["docker", "exec", inspector, *argv]).stdout.strip()


def busctl_value(inspector: str, path: str, interface: str, prop: str, signature: str) -> str:
    """Read one host systemd property whose D-Bus type must be `signature` (`s` string or `t` uint64)."""
    raw = inspector_exec(
        inspector,
        [
            "busctl",
            "--address=unix:path=/run/dbus/system_bus_socket",
            "get-property",
            "org.freedesktop.systemd1",
            path,
            interface,
            prop,
        ],
    )
    match = re.fullmatch(BUSCTL_VALUE_PATTERNS[signature], raw)
    if not match:
        raise RunnerError(
            f"could not parse host systemd property {interface}.{prop} as D-Bus type {signature!r}: {raw!r}"
        )
    return match.group(1)


def systemd_slice_path(inspector: str, slice_name: str) -> str:
    validate_slice_name(slice_name)
    object_path = systemd_loaded_unit_path(inspector, slice_name, "slice", "auto-created slices")
    return systemd_control_group(inspector, object_path, slice_name, "org.freedesktop.systemd1.Slice")


def systemd_loaded_unit_path(inspector: str, unit_name: str, kind: str, refusal: str) -> str:
    """Return the object path of a systemd unit that the host manager reports as loaded."""
    object_path = systemd_unit_object_path(inspector, unit_name)
    load_state = busctl_value(inspector, object_path, "org.freedesktop.systemd1.Unit", "LoadState", "s")
    if load_state != "loaded":
        raise RunnerError(f"systemd {kind} {unit_name} has LoadState={load_state!r}; refusing {refusal}")
    return object_path


def systemd_unit_object_path(inspector: str, unit_name: str) -> str:
    """Return the object path for a systemd unit obtained from the host manager."""
    output = inspector_exec(
        inspector,
        [
            "busctl",
            "--address=unix:path=/run/dbus/system_bus_socket",
            "call",
            "org.freedesktop.systemd1",
            "/org/freedesktop/systemd1",
            "org.freedesktop.systemd1.Manager",
            "GetUnit",
            "s",
            unit_name,
        ],
    )
    match = re.fullmatch(r'o\s+"([^"]+)"', output)
    if not match:
        raise RunnerError(f"systemd did not return an object path for {unit_name}: {output!r}")
    return match.group(1)


def systemd_control_group(inspector: str, object_path: str, unit_name: str, interface: str) -> str:
    """Read and validate a systemd unit's cgroup path."""
    control_group = busctl_value(inspector, object_path, interface, "ControlGroup", "s")
    return validate_systemd_control_group(control_group, unit_name)


def validate_systemd_control_group(control_group: str, unit_name: str) -> str:
    """Return a systemd cgroup path only when it is absolute and has no ascent."""
    if not control_group.startswith("/") or ".." in PurePosixPath(control_group).parts:
        raise RunnerError(f"systemd returned an unsafe cgroup path for {unit_name}: {control_group!r}")
    return control_group


def systemd_scope_path(inspector: str, container_id: str) -> str:
    """Resolve Docker's active systemd scope for one container with live tasks."""
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise RunnerError(f"Docker returned an invalid full container ID: {container_id!r}")
    unit_name = f"docker-{container_id}.scope"
    object_path = systemd_loaded_unit_path(inspector, unit_name, "unit", "unresolved units")
    active_state = busctl_value(inspector, object_path, "org.freedesktop.systemd1.Unit", "ActiveState", "s")
    if active_state != "active":
        raise RunnerError(f"Docker systemd scope {unit_name} has ActiveState={active_state!r}")
    tasks_raw = busctl_value(inspector, object_path, "org.freedesktop.systemd1.Scope", "TasksCurrent", "t")
    tasks = int(tasks_raw)
    if tasks == SYSTEMD_UNREADABLE_UINT64:
        raise RunnerError(f"Docker systemd scope {unit_name} has unreadable TasksCurrent={tasks_raw!r}")
    if tasks < 1:
        raise RunnerError(f"Docker systemd scope {unit_name} has no active tasks: TasksCurrent={tasks_raw!r}")
    control_group = systemd_control_group(inspector, object_path, unit_name, "org.freedesktop.systemd1.Scope")
    if control_group.rsplit("/", 1)[-1] != unit_name:
        raise RunnerError(f"systemd returned cgroup path {control_group!r} that does not end in {unit_name}")
    return control_group


def cgroup_file(inspector: str, control_group: str, name: str) -> str | None:
    path = posixpath.normpath(posixpath.join("/sys/fs/cgroup", control_group.lstrip("/"), name))
    result = docker_run(["docker", "exec", inspector, "cat", path], check=False)
    if result.returncode == 0:
        return result.stdout.strip()
    if "No such file or directory" in result.stderr:
        return None
    raise RunnerError(f"cannot read host cgroup file {path}: {result.stderr.strip()}")


def local_cgroup_file(control_group: str, name: str) -> str | None:
    """Read one cgroup-v2 file directly on the Docker host."""
    path = HOST_CGROUP_ROOT / control_group.lstrip("/") / name
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RunnerError(f"cannot read host cgroup file {path}: {exc}") from exc


def _cgroup_levels(
    control_group: str,
    read_file: Callable[[str, str], str | None],
) -> list[dict[str, int | float | None]]:
    levels: list[dict[str, int | float | None]] = []
    current_path = control_group
    while True:
        cpu_raw = read_file(current_path, "cpu.max")
        high_raw = read_file(current_path, "memory.high")
        max_raw = read_file(current_path, "memory.max")
        current_raw = read_file(current_path, "memory.current")
        psi_raw = read_file(current_path, "memory.pressure")
        psi_some, psi_full = parse_memory_psi(psi_raw) if psi_raw is not None else (None, None)
        levels.append(
            {
                "path": current_path,
                "cpu_max": parse_cpu_max(cpu_raw) if cpu_raw is not None else None,
                "memory_high": parse_memory_limit(high_raw) if high_raw is not None else None,
                "memory_max": parse_memory_limit(max_raw) if max_raw is not None else None,
                "memory_current": int(current_raw) if current_raw is not None else None,
                "memory_psi_some_avg10": psi_some,
                "memory_psi_full_avg10": psi_full,
            }
        )
        if current_path == "/":
            break
        current_path = posixpath.dirname(current_path.rstrip("/")) or "/"
    return levels


def cgroup_levels(inspector: str, control_group: str) -> list[dict[str, int | float | None]]:
    return _cgroup_levels(
        control_group,
        lambda path, name: cgroup_file(inspector, path, name),
    )


def local_cgroup_levels(control_group: str) -> list[dict[str, int | float | None]]:
    return _cgroup_levels(control_group, local_cgroup_file)


def cgroup_preflight(
    slice_name: str,
    *,
    requested_cpus: float,
    max_memory_psi_full_avg10: float = MAX_MEMORY_PSI_FULL_AVG10,
) -> tuple[str, list[dict[str, int | float | None]], str]:
    inspector = find_cgroup_inspector()
    control_group = systemd_slice_path(inspector, slice_name)
    levels = cgroup_levels(inspector, control_group)
    validate_memory_headroom(
        levels,
        requested_cpus=requested_cpus,
        max_memory_psi_full_avg10=max_memory_psi_full_avg10,
    )
    return inspector, levels, control_group


def plain_host_systemd_property(unit_name: str, prop: str) -> str:
    """Read one systemd property from the local Docker host."""
    result = docker_run(
        ["systemctl", "show", "--property", prop, "--value", unit_name],
        check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RunnerError(f"cannot read systemd property {prop} of {unit_name}: {detail}")
    value = result.stdout.strip()
    if not value:
        raise RunnerError(f"systemd returned no {prop} value for {unit_name}")
    return value


def plain_host_systemd_slice_path(slice_name: str) -> str:
    """Resolve a loaded slice's cgroup path directly on the Docker host."""
    validate_plain_host_slice_name(slice_name)
    load_state = plain_host_systemd_property(slice_name, "LoadState")
    if load_state != "loaded":
        raise RunnerError(
            f"systemd slice {slice_name} has LoadState={load_state!r}; refusing auto-created slices"
        )
    transient = plain_host_systemd_property(slice_name, "Transient")
    if transient != "no":
        fragment_path = plain_host_systemd_property(slice_name, "FragmentPath")
        if not fragment_path:
            raise RunnerError(
                f"systemd slice {slice_name} has Transient={transient!r} and no FragmentPath; "
                "refusing an auto-created slice"
            )
    control_group = plain_host_systemd_property(slice_name, "ControlGroup")
    return validate_systemd_control_group(control_group, slice_name)


def plain_host_cgroup_preflight(
    slice_name: str,
    *,
    requested_cpus: float,
    max_memory_psi_full_avg10: float = MAX_MEMORY_PSI_FULL_AVG10,
) -> tuple[list[dict[str, int | float | None]], str]:
    control_group = plain_host_systemd_slice_path(slice_name)
    levels = local_cgroup_levels(control_group)
    validate_memory_headroom(
        levels,
        requested_cpus=requested_cpus,
        max_memory_psi_full_avg10=max_memory_psi_full_avg10,
    )
    return levels, control_group


def host_pid_cgroup(inspector: str, pid: int) -> str:
    raw = inspector_exec(inspector, ["cat", f"/hostproc/{pid}/cgroup"])
    return parse_host_cgroup(raw)


def local_pid_cgroup(pid: int) -> str:
    """Read the unified cgroup of a local host PID."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        raise RunnerError(f"Docker returned an invalid host PID: {pid!r}")
    path = HOST_PROC_ROOT / str(pid) / "cgroup"
    try:
        raw = path.read_text()
    except OSError as exc:
        raise RunnerError(f"cannot read host process cgroup {path}: {exc}") from exc
    return parse_host_cgroup(raw)


def parse_host_cgroup(raw: str) -> str:
    unified = [line.split(":", 2)[2] for line in raw.splitlines() if line.startswith("0::")]
    if len(unified) != 1:
        raise RunnerError(f"could not determine a unique unified host cgroup: {raw!r}")
    normalized = posixpath.normpath(unified[0])
    if not normalized.startswith("/") or ".." in PurePosixPath(normalized).parts:
        raise RunnerError(f"host process reported an invalid cgroup path: {unified[0]!r}")
    return normalized


def verify_running_container(
    profile: VmProfile,
    name: str,
    state_dir_hash: str,
    network: str,
    cgroup_parent: str,
    inspector: str | None,
    expected_cgroup_path: str,
) -> dict[str, Any]:
    memory_bytes = profile.container_memory_bytes
    item = docker_inspect(name)
    config = item.get("Config", {})
    labels = config.get("Labels") or {}
    if labels.get(profile.vm_label) != profile.label_value:
        raise RunnerError(f"container {name!r} does not carry this {profile.product} runner's identity labels")
    if require_versioned_state_label(profile, name, labels) != state_dir_hash:
        raise RunnerError(f"container {name!r} does not carry this {profile.product} runner's identity labels")
    host_config = item.get("HostConfig", {})
    if host_config.get("CgroupParent", "").split("/")[-1] != cgroup_parent:
        raise RunnerError(f"container {name!r} has unexpected CgroupParent {host_config.get('CgroupParent')!r}")
    if host_config.get("NanoCpus") != profile.nano_cpus:
        raise RunnerError(f"container {name!r} has unexpected CPU cap {host_config.get('NanoCpus')!r}")
    if host_config.get("Memory") != memory_bytes or host_config.get("MemorySwap") != memory_bytes:
        raise RunnerError(
            f"Docker did not apply the requested {memory_bytes / 1024**3:g} GiB memory and no-swap limits"
        )
    if host_config.get("NetworkMode") != network:
        raise RunnerError(
            f"container {name!r} has unexpected Docker network mode "
            f"{host_config.get('NetworkMode')!r}; expected {network!r}"
        )
    if network not in (item.get("NetworkSettings", {}).get("Networks") or {}):
        raise RunnerError(f"container {name!r} is not attached to required network {network!r}")
    if not item.get("State", {}).get("Running"):
        raise RunnerError(f"container {name!r} exited during startup; inspect with `docker logs {name}`")
    container_id = item.get("Id", "")
    if inspector is None:
        actual_cgroup = local_pid_cgroup(item.get("State", {}).get("Pid"))
    else:
        actual_cgroup = systemd_scope_path(inspector, container_id)
    if actual_cgroup != expected_cgroup_path and not actual_cgroup.startswith(expected_cgroup_path.rstrip("/") + "/"):
        raise RunnerError(
            f"Docker container {name!r} scope is in {actual_cgroup!r}, outside selected slice {expected_cgroup_path!r}"
        )
    if inspector is None:
        leaf = local_cgroup_levels(actual_cgroup)[0]
    else:
        leaf = cgroup_levels(inspector, actual_cgroup)[0]
    if (
        leaf.get("memory_max") != memory_bytes
        or leaf.get("cpu_max") is None
        or abs(float(leaf["cpu_max"]) - float(profile.cpus)) > 0.01
    ):
        raise RunnerError(f"host cgroup read-back does not match requested caps: {leaf}")
    pid = int(item["State"]["Pid"])
    return {
        "container": name,
        "host_pid": pid,
        "host_cgroup": actual_cgroup,
        "cpu_cores": float(leaf["cpu_max"]),
        "memory_max_bytes": int(leaf["memory_max"]),
        "memory_swap_bytes": host_config.get("MemorySwap"),
        "guest_memory_mib": profile.guest_memory_mib,
        "network": network,
        "cgroup_parent": cgroup_parent,
    }


def qmp_command(
    socket_path: Path,
    command: str,
    arguments: dict[str, Any] | None = None,
    timeout: float = 3.0,
) -> Any:
    with qmp_socket_address(socket_path) as address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(address))
            stream = client.makefile("rwb", buffering=0)
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise RunnerError(f"invalid QMP greeting: {greeting!r}")
            stream.write(b'{"execute":"qmp_capabilities"}\r\n')
            while True:
                response = json.loads(stream.readline())
                if "return" in response:
                    break
                if "error" in response:
                    raise RunnerError(f"QMP capabilities failed: {response['error']!r}")
            request: dict[str, Any] = {"execute": command}
            if arguments is not None:
                request["arguments"] = arguments
            stream.write((json.dumps(request) + "\r\n").encode())
            while True:
                response = json.loads(stream.readline())
                if "return" in response:
                    return response["return"]
                if "error" in response:
                    raise RunnerError(f"QMP {command} failed: {response['error']!r}")


def qmp_quit(socket_path: Path, command: str = "quit", timeout: float = 3.0) -> None:
    """Send QMP ``quit`` without waiting for a reply QEMU may not have time to send."""
    with qmp_socket_address(socket_path) as address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(address))
            stream = client.makefile("rwb", buffering=0)
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise RunnerError(f"invalid QMP greeting: {greeting!r}")
            stream.write(b'{"execute":"qmp_capabilities"}\r\n')
            while True:
                response = json.loads(stream.readline())
                if "return" in response:
                    break
                if "error" in response:
                    raise RunnerError(f"QMP capabilities failed: {response['error']!r}")
            stream.write((json.dumps({"execute": command}) + "\r\n").encode())


def qmp_human_monitor_command(socket_path: Path, command_line: str, timeout: float = 3.0) -> str:
    """Run one QEMU HMP command through QMP and return its text response."""
    result = qmp_command(
        socket_path,
        "human-monitor-command",
        {"command-line": command_line},
        timeout,
    )
    if not isinstance(result, str):
        raise RunnerError(f"QMP human-monitor-command returned an unexpected result: {result!r}")
    return result


def require_managed_labels(profile: VmProfile, name: str, labels: Mapping[str, str]) -> None:
    """Refuse a container that does not carry this profile's VM label."""
    if labels.get(profile.vm_label) != profile.label_value:
        raise RunnerError(f"container {name!r} is not a managed {profile.product} TCG VM")


def validate_console_guest(profile: VmProfile, name: str, state_dir: Path) -> Path:
    validate_name(name)
    resolved_state = state_dir.resolve(strict=True)
    item = docker_inspect(name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, name, labels)
    if require_versioned_state_label(profile, name, labels) != state_identity(resolved_state):
        raise RunnerError(f"container {name!r} does not belong to state directory {resolved_state}")
    if not item.get("State", {}).get("Running"):
        raise RunnerError(f"container {name!r} is not running")
    return resolved_state


def cmd_console_screendump(profile: VmProfile, args: argparse.Namespace) -> int:
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
    filename = args.filename
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", filename) or filename in {".", ".."}:
        raise RunnerError("screendump filename must be a simple filename within the VM state directory")
    output = state_dir / filename
    if output.exists() or output.is_symlink():
        raise RunnerError(f"refusing to overwrite existing screendump {output}")
    result = qmp_human_monitor_command(state_dir / "qmp.sock", f"screendump /state/{filename}")
    if not output.is_file():
        raise RunnerError(f"QEMU did not create the requested screendump {output}: {result.strip()}")
    print(f"[screendump] file={output} response={result.strip() or 'ok'}", flush=True)
    return 0


def cmd_console_sendkey(profile: VmProfile, args: argparse.Namespace) -> int:
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
    try:
        vm_lab_console.validate_key_name(args.key)
    except ConsoleError as exc:
        raise RunnerError(str(exc)) from exc
    result = qmp_human_monitor_command(state_dir / "qmp.sock", f"sendkey {args.key}")
    print(f"[sendkey] key={args.key} response={result.strip() or 'ok'}", flush=True)
    return 0


def cmd_console_reset(profile: VmProfile, args: argparse.Namespace) -> int:
    """Hard-reset a managed running guest (QMP system_reset), like the reset button."""
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
    qmp_command(state_dir / "qmp.sock", "system_reset")
    print(f"[reset] {args.name} received system_reset", flush=True)
    return 0


def cmd_console_type(profile: VmProfile, args: argparse.Namespace) -> int:
    """Type US-layout ASCII text into a managed running guest."""
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
    if args.text is not None:
        text = args.text
    else:
        try:
            text = vm_lab_console.strip_one_trailing_newline(Path(args.text_file).read_text())
        except OSError as exc:
            raise RunnerError(f"cannot read --text-file {args.text_file}: {exc}") from exc
    try:
        return vm_lab_console.cmd_console_type(
            state_dir,
            text,
            qmp_call=qmp_command,
        )
    except ConsoleError as exc:
        raise RunnerError(str(exc)) from exc


def cmd_console_record(profile: VmProfile, args: argparse.Namespace) -> int:
    """Record changed frames and execute queued console commands in the foreground."""
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))

    def stop_guest() -> int:
        return cmd_stop(
            profile,
            argparse.Namespace(name=args.name, state_dir=str(state_dir)),
        )

    return vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=qmp_command,
        stop_guest=stop_guest,
    )


# Every error of the screen-text verbs ends as one `vm-lab: <message>` line and exit 1, never a traceback:
# the reader's own errors, a failed QMP call (RunnerError), and socket/JSON errors.
SCREEN_TEXT_ERRORS = (ConsoleError, vm_lab_console.ConsoleCallError, OSError, ValueError)


def console_screen_reader(
    profile: VmProfile,
    state_dir: Path,
    engine: str,
    *,
    since_mark: str | None = None,
    implicit_mark: bool = False,
) -> vm_lab_text.ScreenReader:
    """Build the screen-text reader for a validated guest; engines run one after the other."""
    return vm_lab_text.ScreenReader(
        state_dir=state_dir,
        vmscreen_qmp_path=lambda: unix_socket_client_path(profile, state_dir, "qmp.sock", "qmp"),
        qmp_socket=state_dir / "qmp.sock",
        engine=engine,
        qmp_call=qmp_command,
        since_mark=since_mark,
        implicit_mark=implicit_mark,
    )


def validated_since_mark(args: argparse.Namespace) -> str | None:
    """The --since-mark token, checked before anything connects (a usage error otherwise)."""
    token = getattr(args, "since_mark", None)
    return None if token is None else vm_lab_text.validate_mark(token)


def cmd_console_mark(profile: VmProfile, args: argparse.Namespace) -> int:
    """Print a mark token for the current end of the guest's serial log."""
    try:
        state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
        return vm_lab_text.run_mark(console_screen_reader(profile, state_dir, "serial"))
    except SCREEN_TEXT_ERRORS as exc:
        return vm_lab_text.report_error(str(exc) or type(exc).__name__, as_json=False)


def cmd_console_text(profile: VmProfile, args: argparse.Namespace) -> int:
    """Print the guest's current screen text once (serial log, vmscreen exact text, else OCR)."""
    try:
        since_mark = validated_since_mark(args)
    except vm_lab_text.TextUsageError as exc:
        print(f"vm-lab: {exc}", file=sys.stderr)
        return vm_lab_text.EXIT_USAGE
    try:
        state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
        reader = console_screen_reader(profile, state_dir, args.engine, since_mark=since_mark)
        return vm_lab_text.run_text(reader, as_json=args.json)
    except SCREEN_TEXT_ERRORS as exc:
        return vm_lab_text.report_error(str(exc) or type(exc).__name__, as_json=args.json)


def cmd_console_wait_for_text(profile: VmProfile, args: argparse.Namespace) -> int:
    """Poll the guest's screen until a pattern shows up, a fail pattern shows up, or a boot loop is seen.

    On the serial engine the wait sees only text written after it began: without --since-mark the
    reader takes an implicit mark of the serial log before its first read.
    """
    try:
        spec = vm_lab_text.wait_spec(args)
        since_mark = validated_since_mark(args)
    except vm_lab_text.TextUsageError as exc:
        print(f"vm-lab: {exc}", file=sys.stderr)
        return vm_lab_text.EXIT_USAGE
    try:
        state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
        reader = console_screen_reader(
            profile, state_dir, args.engine, since_mark=since_mark, implicit_mark=since_mark is None
        )
        return vm_lab_text.run_wait(spec, reader)
    except SCREEN_TEXT_ERRORS as exc:
        return vm_lab_text.report_error(str(exc) or type(exc).__name__, as_json=args.json)


def cmd_console_ctl(profile: VmProfile, args: argparse.Namespace) -> int:
    """Queue one command for a recorder; this verb intentionally does not inspect Docker."""
    try:
        target = vm_lab_console.queue_control(args)
    except ConsoleError as exc:
        raise RunnerError(str(exc)) from exc
    print(f"[ctl] queued {target}", flush=True)
    if (Path(args.out) / "DONE").exists():
        print(
            "vm-lab: DONE exists in --out; no recorder appears to be running; "
            "the command stays queued",
            file=sys.stderr,
        )
    return 0


def relay_serial_console(client: socket.socket) -> None:
    """Relay an interactive terminal to QEMU's bidirectional serial chardev."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RunnerError("serial console needs an interactive terminal on stdin and stdout")

    input_fd = sys.stdin.fileno()
    output_fd = sys.stdout.fileno()
    original_terminal = termios.tcgetattr(input_fd)
    selector = selectors.DefaultSelector()

    try:
        tty.setraw(input_fd)
        selector.register(input_fd, selectors.EVENT_READ, "terminal")
        selector.register(client, selectors.EVENT_READ, "serial")
        while True:
            for key, _events in selector.select():
                if key.data == "terminal":
                    data = os.read(input_fd, 4096)
                    if not data:
                        return
                    escape = data.find(b"\x1d")
                    if escape >= 0:
                        if escape:
                            client.sendall(data[:escape])
                        return
                    client.sendall(data)
                else:
                    data = client.recv(4096)
                    if not data:
                        return
                    view = memoryview(data)
                    while view:
                        written = os.write(output_fd, view)
                        view = view[written:]
    except KeyboardInterrupt:
        return
    finally:
        selector.close()
        termios.tcsetattr(input_fd, termios.TCSADRAIN, original_terminal)


def cmd_console_serial(profile: VmProfile, args: argparse.Namespace) -> int:
    state_dir = validate_console_guest(profile, args.name, Path(args.state_dir))
    socket_path = state_dir / "serial.sock"
    try:
        mode = socket_path.lstat().st_mode
    except OSError as exc:
        raise RunnerError(
            f"serial socket is unavailable at {socket_path}; start or resume with --serial-console"
        ) from exc
    if not stat.S_ISSOCK(mode):
        raise RunnerError(f"refusing to connect to non-socket serial path {socket_path}")

    client_path = serial_socket_client_path(profile, state_dir)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.connect(str(client_path))
    except OSError as exc:
        client.close()
        raise RunnerError(f"cannot connect to guest serial socket {client_path}: {exc}") from exc

    print(
        f"[serial] connected to {client_path}; press Ctrl-] to disconnect",
        file=sys.stderr,
        flush=True,
    )
    with client:
        relay_serial_console(client)
    return 0


def _docker_result_diagnostic(result: subprocess.CompletedProcess[str]) -> str:
    """Render both captured streams so a daemon error is not hidden by the other stream."""
    details: list[str] = []
    stderr = (result.stderr or "").strip()
    stdout = (result.stdout or "").strip()
    if stderr:
        details.append(f"stderr={stderr}")
    if stdout:
        details.append(f"stdout={stdout}")
    return "; ".join(details)


def _run_cleanup_docker(
    argv: list[str],
) -> tuple[subprocess.CompletedProcess[str] | None, str]:
    """Run a cleanup command without raising, retaining its exit and daemon diagnostics."""
    command = shlex.join(argv)
    try:
        result = docker_run(argv, check=False)
    except (OSError, RunnerError, subprocess.TimeoutExpired) as exc:
        return None, f"{command} failed to run: {exc}"
    diagnostic = _docker_result_diagnostic(result)
    outcome = f"{command} exited {result.returncode}"
    if diagnostic:
        outcome = f"{outcome}; {diagnostic}"
    return result, outcome


def _docker_inspect_running(
    payload: str, *, state_only: bool
) -> tuple[bool | None, str | None]:
    """Read an exact boolean Running state from either full or State-only inspect JSON."""
    try:
        decoded = json.loads(payload)
    except json.JSONDecodeError as exc:
        return None, f"Docker inspect output was malformed JSON ({exc}); output={payload!r}"
    if state_only:
        state = decoded
        shape_problem = (
            "" if isinstance(state, dict) else "the returned state is not an object"
        )
    else:
        if not isinstance(decoded, dict):
            state = None
            shape_problem = "the returned document is not an object"
        elif "State" not in decoded:
            state = None
            shape_problem = "State is missing"
        else:
            state = decoded["State"]
            shape_problem = "" if isinstance(state, dict) else "State is not an object"
    if shape_problem:
        return (
            None,
            "Docker inspect returned valid JSON with the wrong shape at State.Running: "
            f"{shape_problem}; output={payload!r}",
        )
    assert isinstance(state, dict)
    if "Running" not in state:
        return (
            None,
            "Docker inspect returned valid JSON with the wrong shape at State.Running: "
            f"Running is missing; output={payload!r}",
        )
    running = state["Running"]
    if not isinstance(running, bool):
        return (
            None,
            "Docker inspect returned valid JSON with the wrong shape at State.Running: "
            f"Running is not a boolean; output={payload!r}",
        )
    return running, None


def _remove_stopped_container(name: str, prefix: str = "") -> str:
    """Remove an already stopped container and report only a checked removal result."""
    removed, removed_outcome = _run_cleanup_docker(["docker", "rm", name])
    context = f"{prefix}; " if prefix else ""
    if removed is not None and removed.returncode == 0:
        return f"{context}stopped container removed; state files preserved"
    if removed is not None and _docker_inspect_reports_container_absence(name, removed):
        return f"{context}container is already absent"
    return (
        f"{context}stopped container removal is indeterminate ({removed_outcome}); "
        "state files preserved"
    )


def _force_stop_and_remove(
    name: str,
    reason: str,
    timeout: int,
    *,
    graceful_note: str = "",
) -> str:
    """Attempt kill and rm once, reporting every command outcome before any success claim."""
    killed, killed_outcome = _run_cleanup_docker(["docker", "kill", name])
    deadline = time.monotonic() + timeout
    state_outcome = "indeterminate"
    state_outcome_text = "no post-force-stop inspect completed before the deadline"
    while time.monotonic() < deadline:
        inspected, inspected_outcome = _run_cleanup_docker(
            _docker_container_inspect_argv(name, "--format", "{{json .State}}")
        )
        if inspected is None:
            state_outcome = "indeterminate"
            state_outcome_text = f"container state is indeterminate; {inspected_outcome}"
            break
        if inspected.returncode:
            if _docker_inspect_reports_container_absence(name, inspected):
                state_outcome = "absent"
            else:
                state_outcome = "indeterminate"
                state_outcome_text = (
                    f"container state is indeterminate; {inspected_outcome}"
                )
            if state_outcome == "absent":
                state_outcome_text = inspected_outcome
            break
        running, shape_problem = _docker_inspect_running(
            inspected.stdout, state_only=True
        )
        if shape_problem is not None:
            state_outcome = "indeterminate"
            state_outcome_text = (
                f"container state is indeterminate; {inspected_outcome}; {shape_problem}"
            )
            break
        if running is False:
            state_outcome = "stopped"
            state_outcome_text = f"{inspected_outcome}; State.Running is false"
            break
        state_outcome = "running"
        state_outcome_text = f"{inspected_outcome}; State.Running is true"
        time.sleep(1)

    removed, removed_outcome = _run_cleanup_docker(["docker", "rm", name])
    removed_absent = (
        removed is not None and _docker_inspect_reports_container_absence(name, removed)
    )
    if removed is not None and removed.returncode == 0:
        removal_evidence = "docker rm exited 0"
    elif removed_absent:
        removal_evidence = "docker rm reporting the container absent"
    elif state_outcome == "absent":
        removal_evidence = "Docker inspect reporting the container absent"
    else:
        removal_evidence = None
    details = [
        f"cleanup reason: {reason}",
        killed_outcome,
        state_outcome_text,
        removed_outcome,
    ]
    if graceful_note:
        details.insert(1, f"graceful phase: {graceful_note}")
    detail = "; ".join(details)
    if removal_evidence is not None and killed is not None and killed.returncode == 0:
        stop_summary = (
            f"guest force-stopped ({graceful_note})"
            if graceful_note
            else "guest force-stopped"
        )
        return (
            f"{stop_summary}; container absence confirmed by {removal_evidence} ({detail}); "
            "state files preserved"
        )
    if removal_evidence is not None:
        return (
            f"container absence confirmed by {removal_evidence} after an unsuccessful "
            f"docker kill ({detail}); "
            "state files preserved"
        )
    # Keep the established force-stop failure wording; it is not a shared suffix
    # of the stopped-container branch's diagnostic.
    return (
        f"container cleanup is indeterminate and removal was not confirmed ({detail}); "
        "state files preserved"
    )


def cleanup_failed_start(name: str, state_dir: Path, timeout: int = STOP_TIMEOUT_SECONDS) -> str:
    """Stop the container of a failed start: graceful first, then a bounded force-stop.

    A start that fails a post-start check must not leave a guest running, but the
    graceful path is not always available: a placement or network-identity failure
    can be detected before QMP is usable, and a guest with no working logind
    ignores ACPI entirely. So the graceful attempt is bounded, and anything still
    running afterwards is force-stopped. Cleanup checks every kill and removal
    result before claiming success, and the disk and firmware state are always
    preserved.

    Only Docker's exact container-absence diagnostic counts as absent. If an
    inspect result is indeterminate, cleanup attempts both kill and removal and
    returns the command diagnostics rather than claiming that no guest exists.
    """
    inspected, inspected_outcome = _run_cleanup_docker(
        _docker_container_inspect_argv(name, "--format", "{{json .}}"),
    )
    if inspected is None:
        return _force_stop_and_remove(
            name, f"initial Docker inspect was indeterminate ({inspected_outcome})", timeout
        )
    if inspected.returncode:
        if _docker_inspect_reports_container_absence(name, inspected):
            return "container is already absent"
        return _force_stop_and_remove(
            name, f"initial Docker inspect was indeterminate ({inspected_outcome})", timeout
        )
    running, shape_problem = _docker_inspect_running(inspected.stdout, state_only=False)
    if shape_problem is not None:
        return _force_stop_and_remove(
            name,
            f"initial Docker inspect was indeterminate ({inspected_outcome}; {shape_problem})",
            timeout,
        )
    if running is False:
        return _remove_stopped_container(name)
    socket_path = state_dir / "qmp.sock"
    graceful_note = ""
    if not socket_path.exists():
        graceful_note = "no QMP socket was available"
    else:
        try:
            qmp_command(socket_path, "system_powerdown")
        except (OSError, RunnerError, ValueError) as exc:
            graceful_note = f"graceful QMP shutdown failed: {exc}"
    if graceful_note:
        # No point waiting out the timeout for a shutdown that was never requested.
        deadline = time.monotonic()
    else:
        deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        inspected, inspected_outcome = _run_cleanup_docker(
            _docker_container_inspect_argv(name, "--format", "{{json .State}}")
        )
        if inspected is None:
            graceful_note = (
                "Docker inspect during graceful shutdown was indeterminate: "
                f"{inspected_outcome}"
            )
            break
        if inspected.returncode:
            if _docker_inspect_reports_container_absence(name, inspected):
                return "container is already absent"
            graceful_note = (
                "Docker inspect during graceful shutdown was indeterminate: "
                f"{inspected_outcome}"
            )
            break
        running, shape_problem = _docker_inspect_running(inspected.stdout, state_only=True)
        if shape_problem is not None:
            graceful_note = (
                "Docker inspect during graceful shutdown was indeterminate: "
                f"{inspected_outcome}; {shape_problem}"
            )
            break
        if running is False:
            return _remove_stopped_container(name, "guest shut down gracefully")
        time.sleep(1)
    reason = "graceful shutdown did not complete before the timeout"
    return _force_stop_and_remove(name, reason, timeout, graceful_note=graceful_note)


def validate_name(value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise RunnerError(f"invalid Docker VM name {value!r}")


def validate_plain_host_name(value: str) -> None:
    validate_name(value)
    if "-" not in value:
        raise RunnerError(
            f"invalid plain-host Docker VM name {value!r}; include at least one hyphen so "
            "an all-hex Docker ID prefix cannot select an unrelated container"
        )


def validate_port(value: int, label: str) -> None:
    if not 1 <= value <= 65535:
        raise RunnerError(f"{label} must be between 1 and 65535")


def parse_extra_disk_size(value: str) -> int:
    """Parse a positive byte count or binary K/M/G/T size for a sparse test disk."""
    match = re.fullmatch(r"([1-9][0-9]*)([KMGT]?)", value.upper())
    if match is None:
        raise RunnerError(
            f"invalid extra disk size {value!r}; use a positive byte count or K/M/G/T suffix"
        )
    multiplier = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}[match.group(2)]
    size = int(match.group(1)) * multiplier
    if size > (2**63 - 1):
        raise RunnerError(f"extra disk size {value!r} exceeds the supported signed 64-bit byte range")
    return size


def extra_disk_sizes_bytes(values: list[str]) -> list[int]:
    if len(values) > MAX_EXTRA_DISKS:
        raise RunnerError(f"at most {MAX_EXTRA_DISKS} extra disks can be attached to one guest")
    return [parse_extra_disk_size(value) for value in values]


def inspect_network(name: str) -> tuple[str, str]:
    """Return Docker's exact resolved network name and driver."""
    result = docker_run(
        ["docker", "network", "inspect", name, "--format", "{{.Name}} {{.Driver}}"]
    )
    lines = result.stdout.splitlines()
    if len(lines) != 1:
        raise RunnerError(
            f"Docker network inspect {name!r} returned {len(lines)} records; expected exactly one"
        )
    fields = lines[0].split()
    if len(fields) != 2:
        raise RunnerError(f"Docker returned malformed network identity for {name!r}: {lines[0]!r}")
    return fields[0], fields[1]


def image_exists(name: str) -> None:
    docker_run(["docker", "image", "inspect", name])


def image_id(name: str) -> str:
    return docker_run(["docker", "image", "inspect", name, "--format", "{{.Id}}"]).stdout.strip()


def local_image_state(name: str) -> str | None:
    """Return None when Docker has the image, else the reason it does not.

    "No such image" is the reason of an absent image; any other failure (no daemon, no docker client,
    a timeout) is reported with its own detail, so an unreachable Docker is never read as "not built".
    """
    try:
        result = docker_run(["docker", "image", "inspect", name], check=False)
    except RunnerError as exc:
        return f"could not be checked: {exc}"
    if result.returncode == 0:
        return None
    detail = (result.stderr or result.stdout).strip()
    if "no such image" in detail.lower():
        return "does not exist"
    return f"could not be checked: docker image inspect failed ({result.returncode}): {detail}"


def resolve_qemu_image(profile: VmProfile, flag: str | None, environ: Mapping[str, str] | None = None) -> str:
    """Pick the QEMU image: the flag, else the profile's environment variable, else its local tag if Docker has it."""
    environ = os.environ if environ is None else environ
    if flag:
        return flag
    from_environment = environ.get(profile.image_env, "")
    if from_environment:
        return from_environment
    message = f"pass --image or set {profile.image_env}; no image fallback is selected"
    if profile.default_image is None:
        raise RunnerError(message)
    state = local_image_state(profile.default_image)
    if state is None:
        return profile.default_image
    raise RunnerError(
        f"{message} (the local image {profile.default_image} {state}; run `vm-lab image build` to create it)"
    )


def image_build_argv(tag: str, context: Path) -> list[str]:
    return ["docker", "build", "--tag", tag, str(context)]


def resolve_image_context(option: str | None) -> Path:
    """The build context: `--context DIR` when given, else the qemu-image/ directory packaged with vm_lab."""
    return Path(option) if option else QEMU_IMAGE_CONTEXT


def cmd_image_build(profile: VmProfile, args: argparse.Namespace, *, runner=None) -> int:
    """Build the QEMU container image from the packaged qemu-image/ directory (or --context) with `docker build`."""
    context = resolve_image_context(args.context)
    if not (context / "Dockerfile").is_file():
        raise RunnerError(f"no Dockerfile in {context}; pass --context DIR with a build context")
    argv = image_build_argv(args.tag, context)
    result = (runner or subprocess.run)(argv, check=False)
    if result.returncode:
        raise RunnerError(f"docker build failed ({result.returncode}): {shlex.join(argv)}")
    print(f"[image] built {args.tag} from {context}", flush=True)
    return 0


def container_labels(name: str) -> dict[str, str]:
    item = docker_inspect(name)
    return item.get("Config", {}).get("Labels") or {}


def _state_directory_from_fd(fd: int) -> Path:
    """The resolved directory path named by an open directory descriptor."""
    return Path(os.readlink(f"/proc/self/fd/{fd}"))


def _state_identity_payload(nonce_hex: str) -> bytes:
    return json.dumps(
        {"format": STATE_IDENTITY_FORMAT, "nonce": nonce_hex},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8") + b"\n"


def _state_identity_from_fd(fd: int) -> str:
    """Return the versioned label derived from the nonce held by ``fd``.

    Device and inode are deliberately absent: filesystems reuse them after a
    directory is deleted. The nonce belongs to the guest's state directory and
    survives a rename; it is opened relative to this descriptor so directory
    replacement cannot redirect the read.

    A copy, reflink or hard link of this identity file in another directory,
    including a replacement at the same pathname, reproduces the same label.
    That state-file copy remains the documented VML-BL-36 residual.
    """
    opened = os.fstat(fd)
    if not stat.S_ISDIR(opened.st_mode):
        raise NotADirectoryError(
            errno.ENOTDIR, "not a directory", _state_directory_from_fd(fd)
        )
    try:
        identity_fd = os.open(
            STATE_IDENTITY_FILENAME,
            os.O_RDONLY | os.O_CLOEXEC | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=fd,
        )
    except FileNotFoundError as exc:
        raise StateIdentityMissing(
            f"state directory {_state_directory_from_fd(fd)} has no versioned identity "
            f"file {STATE_IDENTITY_FILENAME}; a legacy or unversioned state directory needs "
            "--resume --adopt-unversioned-state after its old container is removed"
        ) from exc
    except OSError as exc:
        raise StateIdentityError(
            f"cannot read versioned identity file {STATE_IDENTITY_FILENAME} in "
            f"{_state_directory_from_fd(fd)}: {exc}"
        ) from exc
    try:
        metadata = os.fstat(identity_fd)
        if not stat.S_ISREG(metadata.st_mode):
            raise StateIdentityError(
                f"{STATE_IDENTITY_FILENAME} in {_state_directory_from_fd(fd)} is not a regular file"
            )
        if metadata.st_size > STATE_IDENTITY_MAX_BYTES:
            raise StateIdentityError(
                f"{STATE_IDENTITY_FILENAME} in {_state_directory_from_fd(fd)} is larger than "
                f"{STATE_IDENTITY_MAX_BYTES} bytes"
            )
        raw = os.read(identity_fd, STATE_IDENTITY_MAX_BYTES + 1)
    finally:
        os.close(identity_fd)
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StateIdentityError(
            f"{STATE_IDENTITY_FILENAME} in {_state_directory_from_fd(fd)} is not valid "
            f"{STATE_IDENTITY_FORMAT} JSON"
        ) from exc
    if (
        not isinstance(payload, dict)
        or set(payload) != {"format", "nonce"}
        or payload.get("format") != STATE_IDENTITY_FORMAT
        or not isinstance(payload.get("nonce"), str)
        or STATE_IDENTITY_NONCE_PATTERN.fullmatch(payload["nonce"]) is None
    ):
        raise StateIdentityError(
            f"{STATE_IDENTITY_FILENAME} in {_state_directory_from_fd(fd)} is not a valid "
            f"{STATE_IDENTITY_FORMAT} record"
        )
    digest = hashlib.sha256(STATE_IDENTITY_LABEL_DOMAIN + bytes.fromhex(payload["nonce"])).hexdigest()
    return f"{STATE_IDENTITY_LABEL_VERSION}:{digest}"


def _write_all(fd: int, payload: bytes) -> None:
    while payload:
        written = os.write(fd, payload)
        if written <= 0:
            raise OSError(errno.EIO, "short write")
        payload = payload[written:]


def _create_state_identity_from_fd(fd: int, *, allow_existing_state: bool) -> str:
    """Create the nonce atomically in ``fd`` and return its v2 label."""
    opened = os.fstat(fd)
    if not stat.S_ISDIR(opened.st_mode):
        raise NotADirectoryError(
            errno.ENOTDIR, "not a directory", _state_directory_from_fd(fd)
        )
    try:
        return _state_identity_from_fd(fd)
    except StateIdentityMissing:
        pass
    if not allow_existing_state and os.listdir(fd):
        raise StateIdentityMissing(
            f"state directory {_state_directory_from_fd(fd)} is not empty and has no "
            f"versioned identity file {STATE_IDENTITY_FILENAME}; a legacy state directory "
            "needs --resume --adopt-unversioned-state after its old container is removed"
        )

    nonce_hex = secrets.token_hex(32)
    temporary_name = f".{STATE_IDENTITY_FILENAME}.{secrets.token_hex(8)}.partial"
    temporary_fd = os.open(
        temporary_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | getattr(os, "O_NOFOLLOW", 0),
        0o600,
        dir_fd=fd,
    )
    published = False
    try:
        os.fchmod(temporary_fd, 0o600)
        _write_all(temporary_fd, _state_identity_payload(nonce_hex))
        os.fsync(temporary_fd)
        os.close(temporary_fd)
        temporary_fd = -1
        try:
            os.link(
                temporary_name,
                STATE_IDENTITY_FILENAME,
                src_dir_fd=fd,
                dst_dir_fd=fd,
                follow_symlinks=False,
            )
            published = True
        except FileExistsError:
            # Another starter published first. Its nonce, not this candidate, is authoritative.
            pass
        os.fsync(fd)
    finally:
        if temporary_fd >= 0:
            os.close(temporary_fd)
        try:
            os.unlink(temporary_name, dir_fd=fd)
        except FileNotFoundError:
            pass
    if not published:
        return _state_identity_from_fd(fd)
    return _state_identity_from_fd(fd)


def initialize_state_identity(path: Path, *, allow_existing_state: bool = False) -> str:
    """Read a state directory's v2 identity, creating its versioned nonce when absent.

    Creation is allowed for a new empty state directory. An existing non-empty
    directory is adopted only by the explicit migration path, which has already
    required the old container to be removed.
    """
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        return _create_state_identity_from_fd(fd, allow_existing_state=allow_existing_state)
    finally:
        os.close(fd)


def state_identity(path: Path) -> str:
    """Read the versioned nonce identity of the directory named by ``path``.

    This never creates or repairs identity. A caller that first prepares a state
    directory uses ``initialize_state_identity`` instead.
    """
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        return _state_identity_from_fd(fd)
    finally:
        os.close(fd)


def state_label_kind(value: object) -> str:
    """Classify a stored state label as ``versioned``, ``legacy`` or ``invalid``."""
    if not isinstance(value, str):
        return "invalid"
    if STATE_IDENTITY_LABEL_PATTERN.fullmatch(value):
        return "versioned"
    if LEGACY_STATE_IDENTITY_LABEL_PATTERN.fullmatch(value):
        return "legacy"
    return "invalid"


def require_versioned_state_label(
    profile: VmProfile, name: str, labels: Mapping[str, str]
) -> str:
    """Return a current v2 state label, refusing legacy and malformed labels explicitly."""
    value = labels.get(profile.state_label)
    kind = state_label_kind(value)
    if kind == "legacy":
        raise StateIdentityError(
            f"container {name!r} carries legacy or unversioned state label {value!r}; "
            "that label cannot establish the state directory's identity. If it is running, "
            "finish the live operation and stop it with the launcher that created it; then "
            "remove the stopped container with `destroy` and run "
            "`start --resume --adopt-unversioned-state` to create a versioned "
            f"{STATE_IDENTITY_FILENAME} nonce in the preserved state directory"
        )
    if kind != "versioned":
        raise StateIdentityError(
            f"container {name!r} carries an invalid {profile.product} state label {value!r}; "
            f"expected {STATE_IDENTITY_LABEL_VERSION}:<64 lowercase hex digits>"
        )
    return value


def select_disk_format(profile: VmProfile, base_disk: Path, requested: str | None) -> str:
    """Decide whether the base image is used as a qcow2 backing file or cloned as raw.

    ``requested`` is the ``--base-format`` value; None means the option was not
    given. A fixed-size profile (the TrueNAS front) predates raw bases: without
    an explicit option it stays on the qcow2 path and does not even open the
    file, exactly as before. Every other profile defaults to ``auto``: the first
    four bytes decide (``QFI\\xfb`` is qcow2, anything else raw). An explicit
    ``qcow2`` must match the magic; an explicit ``raw`` is taken as stated.
    """
    if requested is None:
        if not profile.sizing_from_cli:
            return "qcow2"
        requested = "auto"
    if requested == "raw":
        return "raw"
    with base_disk.open("rb") as source:
        magic = source.read(len(QCOW2_MAGIC))
    is_qcow2 = magic == QCOW2_MAGIC
    if requested == "qcow2" and not is_qcow2:
        raise RunnerError(
            f"--base-format qcow2 given but {base_disk} does not start with the qcow2 magic "
            f"(first bytes {magic!r}); use --base-format raw or auto"
        )
    return "qcow2" if is_qcow2 else "raw"


def resumable_raw_without_base(profile: VmProfile, state_dir: Path, requested: str | None) -> bool:
    """True when a resume may go on although the base file is gone.

    Only a guest whose ``runner.json`` records a raw disk qualifies, and only
    when the start would itself pick raw (``auto`` or ``raw``; a fixed-size
    profile without the option means qcow2). Anything else keeps the strict
    base resolution and its error.
    """
    if requested is None:
        requested = "qcow2" if not profile.sizing_from_cli else "auto"
    if requested not in ("auto", "raw"):
        return False
    try:
        recorded = json.loads((state_dir / "runner.json").read_text())
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(recorded, dict) and recorded.get("disk_format") == "raw"


def _one_line(text: str) -> str:
    return " ".join(text.split())


def clone_disk(
    source: Path, destination: Path, *, into: Path, allow_full_copy: bool, replace: bool = False
) -> None:
    """Copy ``source`` to the new file ``destination`` with ``cp --reflink``.

    ``replace`` waives only the "refuse an existing destination" check, for a
    ``disk restore`` that puts a checkpoint back over the live disk. The copy is
    still atomic: it is written to ``.<name>.partial`` and renamed onto
    ``destination`` only when whole, so a failed restore leaves the previous
    file in place rather than a half-written disk.

    Tries ``--reflink=always`` first. A failure (typically a different
    filesystem or one without reflinks) is an error that names the cause; only
    with ``allow_full_copy`` does it retry with ``--reflink=auto`` and say that
    the whole file was copied. The copy is written to ``.<name>.partial`` beside
    ``destination`` (refused if that exists), checked, set to mode 0600 (a
    read-only base would otherwise hand its mode to the writable run disk) and
    only then renamed onto ``destination``. Any failure that raises an
    exception, including KeyboardInterrupt, removes the temporary file, so
    ``destination`` is either complete or absent. SIGTERM is not turned into an
    exception here: ``disk promote`` converts it for its own run
    (``signals_as_interrupt``), but a ``start`` killed by SIGTERM (or any
    command killed by SIGKILL) leaves the hidden ``.<name>.partial`` behind,
    and a retry refuses it until it is removed by hand. ``cp`` runs under umask 0077, so the copy is never readable with the
    base's mode.
    """
    if not replace and (destination.exists() or destination.is_symlink()):
        raise RunnerError(f"refusing to overwrite existing {destination}")
    temporary = destination.with_name(f".{destination.name}.partial")
    if temporary.exists() or temporary.is_symlink():
        raise RunnerError(f"refusing to reuse existing {temporary}; remove the leftover of an earlier copy")
    expected_size = source.stat().st_size

    def attempt(reflink: str) -> str | None:
        argv = ["cp", f"--reflink={reflink}", "--", str(source), str(temporary)]
        previous_umask = os.umask(0o077)
        try:
            result = docker_run(argv, check=False, timeout=COPY_TIMEOUT_SECONDS)
            problem: str | None = None
            if result.returncode:
                problem = _one_line(result.stderr or result.stdout) or f"cp exited with status {result.returncode}"
            elif not temporary.is_file() or temporary.stat().st_size != expected_size:
                problem = f"cp reported success but {temporary} is not a {expected_size}-byte copy"
        except RunnerError as exc:
            problem = _one_line(str(exc))
        finally:
            os.umask(previous_umask)
        if problem is not None:
            temporary.unlink(missing_ok=True)
            return problem
        os.chmod(temporary, 0o600)
        return None

    try:
        problem = attempt("always")
        copied_fully = False
        if problem is not None:
            if not allow_full_copy:
                raise RunnerError(
                    f"cannot reflink {source} into {into}: {problem}; base image and state directory must be on "
                    'one btrfs filesystem (see AGENTS.md "Directory conventions and VM files"); '
                    "pass --allow-full-copy to copy the whole file instead"
                )
            problem = attempt("auto")
            if problem is not None:
                raise RunnerError(f"cannot copy {source} into {into}: {problem}")
            copied_fully = True
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    if copied_fully:
        print(f"[disk] full copy of {source} (no reflink possible)", flush=True)
    else:
        print(f"[disk] reflink clone of {source}", flush=True)


def runner_manifest(
    profile: VmProfile,
    *,
    name: str,
    base_disk: Path,
    firmware_code: Path,
    firmware_vars: Path,
    image_id: str,
    network: str,
    cgroup_parent: str,
    host_ports: Mapping[str, int],
    readonly_media: Path | None = None,
    config_disk: Path | None = None,
    extra_disk_sizes: list[int] | None = None,
    disk_format: str = "qcow2",
    cpu_shares: int | None = None,
    boot_order: str = "c",
) -> dict[str, Any]:
    """Identity record of a guest; resume refuses when any recorded value differs.

    Boot inputs are recorded, not compared: ``readonly_media`` (whether a start had a CD-ROM) and
    ``boot_order`` (how it booted) are how one start boots the guest, never part of its identity.

    ``host_ports`` maps each profile forward name to its host port and is
    recorded as ``<name>_port``. A profile whose forwards come from the command
    line also records each guest port, because those are not fixed by the profile.

    ``disk_format`` is ``qcow2`` (the base is the overlay's backing file, so its
    device, inode, size and mtime are recorded) or ``raw`` (the base was only a
    copy source: its path and size are recorded, not an identity the guest still
    depends on).
    """
    if cpu_shares is not None and (
        isinstance(cpu_shares, bool) or not isinstance(cpu_shares, int) or cpu_shares < 1
    ):
        raise RunnerError("CPU shares must be a positive integer")
    validate_boot_order(boot_order, has_readonly_media=readonly_media is not None)
    if set(host_ports) != {forward.name for forward in profile.forwards}:
        raise RunnerError("host ports must name exactly the profile's port forwards")
    if disk_format not in ("qcow2", "raw"):
        raise RunnerError(f"unknown disk format {disk_format!r}")
    # A raw guest's base may be gone on resume (the clone does not need it).
    stat = base_disk.stat() if disk_format == "qcow2" or base_disk.exists() else None
    manifest: dict[str, Any] = {
        "schema": 1,
        "name": name,
        "disk_format": disk_format,
        "base_disk": str(base_disk),
        "firmware_code": file_identity(firmware_code),
        "firmware_vars_template": file_identity(firmware_vars),
        "image_id": image_id,
        "network": network,
        "cgroup_parent": cgroup_parent,
        "cpu_nano_cpus": profile.nano_cpus,
        "memory_bytes": profile.container_memory_bytes,
        "memory_swap_bytes": profile.container_memory_bytes,
        "guest_memory_mib": profile.guest_memory_mib,
    }
    if disk_format == "raw":
        if stat is not None:
            manifest["base_size"] = stat.st_size
    else:
        manifest["base_identity"] = {
            "device": stat.st_dev,
            "inode": stat.st_ino,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
        }
    if profile.sizing_from_cli:
        manifest["display_device"] = profile.display_device
    for forward in profile.forwards:
        manifest[f"{forward.name}_port"] = host_ports[forward.name]
        if profile.sizing_from_cli:
            manifest[f"{forward.name}_guest_port"] = forward.guest_port
    if readonly_media is not None:
        manifest["readonly_media"] = file_identity(readonly_media)
    if config_disk is not None:
        manifest["config_disk"] = file_identity(config_disk)
    if cpu_shares is not None:
        manifest["cpu_shares"] = cpu_shares
    if boot_order != "c":
        manifest[BOOT_ORDER_KEY] = boot_order
    if extra_disk_sizes:
        manifest["extra_disk_sizes_bytes"] = list(extra_disk_sizes)
    return manifest


def file_identity(path: Path) -> dict[str, Any]:
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "path": str(path),
        "device": stat.st_dev,
        "inode": stat.st_ino,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": digest.hexdigest(),
    }


def check_runner_manifest(
    path: Path,
    expected: dict[str, Any],
    *,
    allow_readonly_media_addition: bool = False,
    allow_readonly_media_omission: bool = False,
    allow_config_disk_omission: bool = False,
) -> None:
    """Refuse a resume whose identity differs from the recorded guest.

    ``allow_readonly_media_addition`` accepts a start that attaches media to a guest recorded without
    any; ``allow_readonly_media_omission`` accepts a start that attaches none to a guest whose record
    has one (the recorded entry is kept, and the recorded file need not exist).
    ``allow_config_disk_omission`` is the same allowance for a config disk: the documented workflow is
    to install from `--iso` plus `--config-disk` and then boot the installed disk media-free, and that
    second stage has no config disk to attach. ``config_disk`` is an input like any other, so the
    recorded entry is kept rather than dropped.
    """
    try:
        actual = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise RunnerError(f"cannot read runner identity file {path}: {exc}") from exc
    # How the last start wired its inputs is a record, not an identity: it may differ on resume.
    expected = {k: v for k, v in expected.items() if k not in RECORDED_START_KEYS}
    expected.setdefault("cpu_shares", None)
    if isinstance(actual, dict):
        actual = {k: v for k, v in actual.items() if k not in RECORDED_START_KEYS}
        actual.setdefault("cpu_shares", None)
        # A guest recorded before raw bases existed has no disk_format: it is qcow2.
        recorded_format = actual.get("disk_format", "qcow2")
        requested_format = expected.get("disk_format", "qcow2")
        if recorded_format != requested_format:
            raise RunnerError(
                f"resume disk format differs: the guest in {path} uses a {recorded_format} disk "
                f"but this start asks for {requested_format}"
            )
        actual = {**actual, "disk_format": recorded_format}
        expected = {**expected, "disk_format": requested_format}
        if requested_format == "raw":
            # The clone is independent of its base: the base may have been moved,
            # renamed, replaced or deleted since, and the guest does not care.
            actual = {k: v for k, v in actual.items() if k not in RAW_BASE_INFORMATIONAL_KEYS}
            expected = {k: v for k, v in expected.items() if k not in RAW_BASE_INFORMATIONAL_KEYS}
    if actual == expected:
        return

    comparable_actual = dict(actual)
    comparable_expected = dict(expected)
    if (
        allow_readonly_media_addition
        and "readonly_media" in comparable_expected
        and "readonly_media" not in comparable_actual
    ):
        comparable_expected.pop("readonly_media")
    if (
        allow_readonly_media_omission
        and "readonly_media" in comparable_actual
        and "readonly_media" not in comparable_expected
    ):
        comparable_actual.pop("readonly_media")
    if (
        allow_config_disk_omission
        and "config_disk" in comparable_actual
        and "config_disk" not in comparable_expected
    ):
        comparable_actual.pop("config_disk")

    firmware_device_changed = False
    for field in ("firmware_code", "firmware_vars_template"):
        actual_identity = comparable_actual.get(field)
        expected_identity = comparable_expected.get(field)
        if not isinstance(actual_identity, dict) or not isinstance(expected_identity, dict):
            continue
        if set(actual_identity) != set(expected_identity):
            continue
        if type(actual_identity.get("device")) is not int or type(expected_identity.get("device")) is not int:
            continue
        actual_without_device = {
            key: value for key, value in actual_identity.items() if key != "device"
        }
        expected_without_device = {
            key: value for key, value in expected_identity.items() if key != "device"
        }
        if actual_without_device != expected_without_device:
            continue
        firmware_device_changed |= actual_identity["device"] != expected_identity["device"]
        normalized_identity = dict(actual_identity)
        normalized_identity["device"] = expected_identity["device"]
        comparable_actual[field] = normalized_identity

    if comparable_actual == comparable_expected:
        if firmware_device_changed:
            print(
                "[resume] OVMF source device number changed; path, inode, size, "
                "mtime, and SHA-256 still match",
                flush=True,
            )
        return
    differing = sorted(differing_manifest_keys(comparable_actual, comparable_expected))
    raise RunnerError(
        f"resume identity differs from the existing guest in {path}; "
        f"differing: {', '.join(differing)}"
    )


def differing_manifest_keys(actual: dict[str, Any], expected: dict[str, Any]) -> set[str]:
    """The recorded fields whose values differ, including fields present on one side only.

    Presence is compared separately from the value, so a field recorded as null is not the same
    record as a field that is absent.
    """
    differing: set[str] = set()
    for key in set(actual) | set(expected):
        if (key in actual) != (key in expected) or actual.get(key) != expected.get(key):
            differing.add(key)
    return differing


def write_runner_manifest(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def resume_runner_manifest(
    stored: dict[str, Any],
    *,
    expected: dict[str, Any],
    serial_console: bool,
    boot_order: str,
) -> dict[str, Any]:
    """The record a resume writes: this start's console and boot order, and the recorded media kept.

    Only the fields one start owns are updated. Every other recorded field stays exactly as recorded,
    so a media-less resume cannot drop a recorded ``readonly_media`` entry. ``boot_order`` is present
    only for ``dc``, as on a first start.
    """
    updated = dict(stored)
    updated[SERIAL_CONSOLE_KEY] = serial_console
    if boot_order == "c":
        updated.pop(BOOT_ORDER_KEY, None)
    else:
        updated[BOOT_ORDER_KEY] = boot_order
    if "readonly_media" in expected and "readonly_media" not in stored:
        updated["readonly_media"] = expected["readonly_media"]
    return updated


def rebind_runner_readonly_media(
    manifest_path: Path,
    *,
    name: str,
    readonly_media: Path,
) -> tuple[str, str]:
    """Change a stopped guest's CD-ROM path only when its ISO bytes are identical."""
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise RunnerError(f"cannot read runner identity file {manifest_path}: {exc}") from exc
    if manifest.get("schema") != 1 or manifest.get("name") != name:
        raise RunnerError(f"runner identity in {manifest_path} does not belong to {name!r}")
    previous = manifest.get("readonly_media")
    if not isinstance(previous, dict) or not previous.get("path"):
        raise RunnerError(f"runner identity in {manifest_path} has no read-only media to rebind")

    old_path = Path(previous["path"])
    try:
        old_path = old_path.resolve(strict=True)
    except OSError as exc:
        raise RunnerError(f"recorded read-only media is unavailable at {old_path}: {exc}") from exc
    try:
        old_stat = old_path.stat()
    except OSError as exc:
        raise RunnerError(f"cannot inspect recorded read-only media {old_path}: {exc}") from exc
    for field, value in {
        "path": str(old_path),
        "device": old_stat.st_dev,
        "inode": old_stat.st_ino,
        "size": old_stat.st_size,
        "mtime_ns": old_stat.st_mtime_ns,
    }.items():
        if previous.get(field) != value:
            raise RunnerError(f"recorded read-only media identity changed at {old_path} ({field})")

    new_path = readonly_media.resolve(strict=True)
    if not new_path.is_file():
        raise RunnerError(f"read-only media is not a regular file: {new_path}")
    new_identity = file_identity(new_path)
    shares_inode = (old_stat.st_dev, old_stat.st_ino) == (
        new_identity["device"], new_identity["inode"]
    )
    if not shares_inode and file_identity(old_path) != previous:
        raise RunnerError(f"recorded read-only media contents changed at {old_path}")
    if previous.get("size") != new_identity["size"] or previous.get("sha256") != new_identity["sha256"]:
        raise RunnerError(
            "new read-only media does not contain the exact same bytes as the recorded ISO"
        )

    old_value = previous["path"]
    manifest["readonly_media"] = new_identity
    write_runner_manifest(manifest_path, manifest)
    return old_value, str(new_path)


_QCOW2_DISK_SETUP = '''if [ "$VM_MODE" = "create" ]; then
  test ! -e /state/disk-overlay.qcow2
  qemu-img create -q -f qcow2 -F qcow2 -b /base/disk.qcow2 /state/disk-overlay.qcow2
else
  test -s /state/disk-overlay.qcow2
  test -s /state/OVMF_VARS_4M.fd
fi
'''
_QCOW2_BOOT_DRIVE = "  -drive file=/state/disk-overlay.qcow2,if=virtio,format=qcow2,cache=unsafe \\\n"
# Raw guests: the host already cloned the base into the state directory, so the
# script only checks that the disk is there. The base is not mounted at all.
_RAW_DISK_SETUP = "test -s /state/disk.raw\n"
_RAW_BOOT_DRIVE = "  -drive file=/state/disk.raw,if=virtio,format=raw,cache=unsafe \\\n"


def _replace_once(script: str, old: str, new: str) -> str:
    if script.count(old) != 1:
        raise RunnerError("guest script template changed; the raw disk variant cannot be derived")
    return script.replace(old, new)


def host_command_script(
    profile: VmProfile,
    disk_format: str = "qcow2",
    boot_order: str = "c",
    config_disk: bool = False,
) -> str:
    """The shell script that runs inside the container and execs QEMU.

    The default (``qcow2``) is the historical script, unchanged. ``raw`` boots
    ``/state/disk.raw`` as a raw run disk with relaxed fsync (``cache=unsafe``).
    """
    assert profile.guest_memory_mib is not None and profile.cpus is not None
    if disk_format not in ("qcow2", "raw"):
        raise RunnerError(f"unknown disk format {disk_format!r}")
    if boot_order not in BOOT_ORDERS:
        raise RunnerError("boot order must be c or dc")
    hostfwd = ",".join(
        f"hostfwd=tcp:0.0.0.0:${{{forward.env_name}}}-:{forward.guest_port}" for forward in profile.forwards
    )
    config_disk_script = _CONFIG_DISK_SCRIPT if config_disk else ""
    script = (
        _HOST_SCRIPT_TEMPLATE
        .replace("@@CONFIG_DISK@@", config_disk_script)
        .replace("@@DRIVE_PREFIX@@", profile.extra_disk_drive_prefix)
        .replace("@@SERIAL_PREFIX@@", profile.extra_disk_serial_prefix)
        .replace("@@CPUS@@", str(profile.cpus))
        .replace("@@MEMORY_MIB@@", str(profile.guest_memory_mib))
        .replace("@@HOSTFWD@@", hostfwd)
        .replace("@@BOOT_ORDER@@", boot_order)
    )
    if disk_format == "raw":
        script = _replace_once(script, _QCOW2_DISK_SETUP, _RAW_DISK_SETUP)
        script = _replace_once(script, _QCOW2_BOOT_DRIVE, _RAW_BOOT_DRIVE)
    if profile.display_device == "virtio":
        script = script.replace(
            '  "$@" \\\n  -qmp unix:/state/qmp.sock',
            '  "$@" \\\n  -device virtio-vga \\\n  -qmp unix:/state/qmp.sock',
        )
    return script


_HOST_SCRIPT_TEMPLATE = r'''set -eu
command -v qemu-system-x86_64 >/dev/null
command -v qemu-img >/dev/null
test -s /state/OVMF_CODE_4M.fd
test -s /state/OVMF_VARS_4M.fd
if [ "$VM_MODE" = "create" ]; then
  test ! -e /state/disk-overlay.qcow2
  qemu-img create -q -f qcow2 -F qcow2 -b /base/disk.qcow2 /state/disk-overlay.qcow2
else
  test -s /state/disk-overlay.qcow2
  test -s /state/OVMF_VARS_4M.fd
fi
set --
extra_sizes=${VM_EXTRA_DISK_SIZES_BYTES:-}
if [ -n "$extra_sizes" ]; then
  old_ifs=$IFS
  IFS=,
  index=0
  for size in $extra_sizes; do
    case "$size" in
      ''|*[!0-9]*) echo "invalid extra disk size in VM_EXTRA_DISK_SIZES_BYTES" >&2; exit 2 ;;
    esac
    index=$((index + 1))
    if [ "$index" -gt 8 ]; then
      echo "too many extra disks in VM_EXTRA_DISK_SIZES_BYTES" >&2
      exit 2
    fi
    disk="/state/data-disk-${index}.qcow2"
    if [ "$VM_MODE" = "create" ]; then
      test ! -e "$disk"
      qemu-img create -q -f qcow2 -o preallocation=off "$disk" "$size"
    else
      test -s "$disk"
      info=$(qemu-img info --output=json "$disk" | tr -d '[:space:]')
      printf '%s' "$info" | grep -Fq "\"virtual-size\":$size"
    fi
    # OVMF boot entries in the base image name the primary boot disk's PCI
    # device path. Give test disks fixed higher slots so they cannot take that
    # path and strand the guest in the EFI shell when sparse disks are added.
    pci_addr=$(printf '0x%x' "$((7 + index))")
    set -- "$@" \
      -drive "file=$disk,if=none,id=@@DRIVE_PREFIX@@${index},format=qcow2,cache=unsafe" \
      -device "virtio-blk-pci,drive=@@DRIVE_PREFIX@@${index},serial=@@SERIAL_PREFIX@@$(printf '%03d' "$index"),addr=$pci_addr"
  done
  IFS=$old_ifs
fi
if [ -n "${VM_READONLY_MEDIA:-}" ]; then
  test -s "$VM_READONLY_MEDIA"
  set -- "$@" -cdrom "$VM_READONLY_MEDIA"
fi
@@CONFIG_DISK@@if [ "${VM_VNC_CONSOLE:-0}" = "1" ]; then
  set -- "$@" -vnc unix:/state/vnc.sock
else
  set -- "$@" -display none
fi
if [ "${VM_SERIAL_CONSOLE:-0}" = "1" ]; then
  set -- "$@" -chardev socket,id=serial0,path=/state/serial.sock,server=on,wait=off,logfile=/state/serial.log,logappend=on -serial chardev:serial0
else
  set -- "$@" -serial file:/state/serial.log
fi
umask 077
exec qemu-system-x86_64 \
  -name "$VM_NAME" \
  -machine q35,accel=tcg \
  -cpu max,-vmx,-svm \
  -smp @@CPUS@@ \
  -m @@MEMORY_MIB@@ \
  -rtc base=utc,clock=host \
  -drive if=pflash,format=raw,readonly=on,file=/state/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,file=/state/OVMF_VARS_4M.fd \
  -drive file=/state/disk-overlay.qcow2,if=virtio,format=qcow2,cache=unsafe \
  -netdev "user,id=net0,@@HOSTFWD@@" \
  -device virtio-net-pci,netdev=net0 \
  -boot order=@@BOOT_ORDER@@,menu=on \
  -monitor none \
  "$@" \
  -qmp unix:/state/qmp.sock,server=on,wait=off
'''


_CONFIG_DISK_SCRIPT = '''if [ -n "${VM_CONFIG_DISK:-}" ]; then
  test -s "$VM_CONFIG_DISK"
  set -- "$@" \
    -drive "file=$VM_CONFIG_DISK,if=none,id=@@DRIVE_PREFIX@@cfg,format=raw,readonly=on" \
    -device "virtio-blk-pci,drive=@@DRIVE_PREFIX@@cfg,serial=@@SERIAL_PREFIX@@CFG,addr=0x6"
fi
'''


def print_preflight(
    slice_name: str,
    levels: list[dict[str, int | float | None]],
    control_group: str,
    *,
    memory_bytes: int,
    max_memory_psi_full_avg10: float = MAX_MEMORY_PSI_FULL_AVG10,
) -> None:
    target = levels[0]
    target_current = target["memory_current"]
    target_projected = int(target_current) + memory_bytes if target_current is not None else None
    target_high = target["memory_high"]
    target_max = target["memory_max"]
    print(
        f"[preflight] slice={slice_name} cgroup={control_group} "
        f"cpu-quota={target['cpu_max']} current-memory={target['memory_current']} "
        f"new-guest-cap={memory_bytes} projected-memory={target_projected} "
        f"high-advisory={target_high} cap-exceeds-high-advisory="
        f"{None if target_projected is None or target_high is None else target_projected > int(target_high)} "
        f"max={target_max} cap-exceeds-hard-max="
        f"{None if target_projected is None or target_max is None else target_projected > int(target_max)} "
        f"full-avg10-limit={max_memory_psi_full_avg10:g}% "
        f"psi-some-avg10={target['memory_psi_some_avg10']} "
        f"psi-full-avg10={target['memory_psi_full_avg10']}",
        flush=True,
    )
    for level in levels:
        current = int(level["memory_current"] or 0)
        limit = level["memory_max"]
        high = level["memory_high"]
        projected = current + memory_bytes
        print(
            f"[memory-admission] cgroup={level['path']} current={current} "
            f"projected-memory={projected} high-advisory={high} cap-exceeds-high-advisory="
            f"{None if high is None else projected > int(high)} max={limit} cap-exceeds-hard-max="
            f"{None if limit is None else projected > int(limit)} "
            f"psi-some-avg10={level['memory_psi_some_avg10']} "
            f"psi-full-avg10={level['memory_psi_full_avg10']}",
            flush=True,
        )


def validate_readonly_media_value(value: str | None) -> None:
    """Refuse an empty media option; `None` (the option omitted) is the only way to say "no media".

    `--readonly-media=` (or an unset variable behind `--seed-iso "$SEED"`) used to be read as
    "no media" silently. On a resume that now means the guest boots with no CD-ROM on a start the
    operator believed was re-attaching the installer, so an empty value is refused instead, before
    any write and before any Docker call.
    """
    if value is None or value:
        return
    raise RunnerError("--readonly-media needs a path; omit the option for a start without media")


def validate_secure_boot_firmware(code_source: str, vars_source: str) -> None:
    """Require the enrolled Debian OVMF pair when `start --secure-boot` is requested."""
    plain_pair = "OVMF_CODE_4M.fd + OVMF_VARS_4M.fd (omit --secure-boot for a plain guest)"
    try:
        code = Path(code_source).resolve(strict=True)
    except OSError as exc:
        raise RunnerError(
            f"Secure Boot requested but --ovmf-code is unavailable at {code_source!r}: {exc}; "
            f"plain firmware alternative: {plain_pair}"
        ) from exc
    if not code.is_file():
        raise RunnerError(
            f"Secure Boot requested but --ovmf-code is not a regular firmware file: {code}; "
            f"plain firmware alternative: {plain_pair}"
        )
    if code.name != SECURE_BOOT_CODE_FILENAME:
        raise RunnerError(
            f"Secure Boot requested but --ovmf-code resolves to {code.name!r}, not "
            f"{SECURE_BOOT_CODE_FILENAME}; plain firmware alternative: {plain_pair}"
        )
    try:
        variables = Path(vars_source).resolve(strict=True)
    except OSError as exc:
        raise RunnerError(
            f"Secure Boot requested but --ovmf-vars is unavailable at {vars_source!r}: {exc}; "
            f"plain firmware alternative: {plain_pair}"
        ) from exc
    if not variables.is_file():
        raise RunnerError(
            f"Secure Boot requested but --ovmf-vars is not a regular variable-store file: {variables}; "
            f"plain firmware alternative: {plain_pair}"
        )
    try:
        enrolled_variables = variables.read_bytes()
    except OSError as exc:
        raise RunnerError(
            f"Secure Boot requested but --ovmf-vars cannot be read at {variables}: {exc}; "
            f"plain firmware alternative: {plain_pair}"
        ) from exc
    if SECURE_BOOT_VARS_MARKER not in enrolled_variables:
        raise RunnerError(
            "Secure Boot requested but --ovmf-vars has no Microsoft-enrolled PK/KEK/db entries; "
            f"plain firmware alternative: {plain_pair}"
        )


def cmd_start(profile: VmProfile, args: argparse.Namespace) -> int:
    require_unprivileged_start()
    validate_readonly_media_value(getattr(args, "readonly_media", None))
    profile = resolve_profile(profile, args)
    if getattr(args, "secure_boot", False):
        validate_secure_boot_firmware(args.ovmf_code, args.ovmf_vars)
    with vm_start_admission_lock(profile.program, getattr(args, "lock_dir", None)):
        return _cmd_start(profile, args)


def host_ports_from_args(profile: VmProfile, args: argparse.Namespace) -> dict[str, int]:
    """Host port per forward: `--<name>-port` for fixed profiles, `--forward` otherwise."""
    if profile.sizing_from_cli:
        return {forward.name: forward.host_port for forward in profile.forwards}
    return {forward.name: getattr(args, f"{forward.name}_port") for forward in profile.forwards}


def validate_host_ports(profile: VmProfile, host_ports: Mapping[str, int]) -> None:
    for forward in profile.forwards:
        validate_port(host_ports[forward.name], f"{forward.name.upper()} port")
    names_by_port: dict[int, list[str]] = {}
    for forward in profile.forwards:
        names_by_port.setdefault(host_ports[forward.name], []).append(forward.name.upper())
    for names in names_by_port.values():
        if len(names) > 1:
            raise RunnerError(f"{' and '.join(names)} forwarding ports must differ")


def published_ports_from_inspect(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Docker's host bindings as a stable, machine-readable list."""
    bindings = item.get("HostConfig", {}).get("PortBindings") or {}
    result: list[dict[str, Any]] = []
    if not isinstance(bindings, Mapping):
        return result
    for container_port, host_bindings in bindings.items():
        port_text, separator, protocol = str(container_port).partition("/")
        if not separator or protocol != "tcp" or not port_text.isdigit():
            continue
        if not isinstance(host_bindings, list):
            continue
        for host in host_bindings:
            if not isinstance(host, Mapping):
                continue
            host_port = host.get("HostPort")
            if not isinstance(host_port, str) or not host_port.isdigit():
                continue
            result.append({
                "container_port": int(port_text),
                "host_address": host.get("HostIp") or "",
                "host_port": int(host_port),
            })
    return sorted(result, key=lambda binding: (binding["host_port"], binding["container_port"], binding["host_address"]))


def refuse_published_port_conflicts(
    profile: VmProfile, publish: tuple[PublishedPort, ...], *, host_wide: bool
) -> None:
    """Refuse a binding already used by a running managed guest, under the start lock."""
    if not publish:
        return
    new_address = "0.0.0.0" if host_wide else "127.0.0.1"
    for label, value in KNOWN_VM_LABELS:
        container_ids = docker_run(
            ["docker", "ps", "-q", "--filter", f"label={label}={value}"]
        ).stdout.splitlines()
        for container_id in container_ids:
            item = docker_inspect(container_id)
            guest_name = item.get("Name", "").lstrip("/") or container_id
            for existing in published_ports_from_inspect(item):
                for binding in publish:
                    if binding.host_port != existing["host_port"]:
                        continue
                    existing_address = existing["host_address"]
                    wildcard = {"", "0.0.0.0", "::"} & {new_address, existing_address}
                    if new_address != existing_address and not wildcard:
                        continue
                    raise RunnerError(
                        f"published host port {binding.host_port} for the {profile.product} profile "
                        f"conflicts with running guest {guest_name}"
                    )


def docker_create_argv(
    profile: VmProfile,
    *,
    name: str,
    slice_name: str,
    network: str,
    state_hash: str,
    host_base: str | None,
    host_state: str,
    host_media: str | None,
    host_ports: Mapping[str, int],
    resume: bool,
    vnc_console: bool,
    serial_console: bool,
    disk_sizes_bytes: list[int],
    image: str,
    disk_format: str = "qcow2",
    cpu_shares: int | None = None,
    boot_order: str = "c",
    host_config_disk: str | None = None,
    publish_host_wide: bool = False,
) -> list[str]:
    """The `docker run` argv for one guest.

    Forwarded ports are listened on inside the container by QEMU user-mode
    networking, so they are reachable at the container's address on its Docker
    network. A ``PublishedPort`` adds an explicit Docker host binding; when the
    profile has none, no ``--publish`` is added.

    A qcow2 guest mounts its base read-only as the overlay's backing file. A raw
    guest never sees the base: the host cloned it into the state directory.
    """
    if disk_format == "qcow2" and host_base is None:
        raise RunnerError("a qcow2 guest needs the host path of its base image")
    if cpu_shares is not None and (
        isinstance(cpu_shares, bool) or not isinstance(cpu_shares, int) or cpu_shares < 1
    ):
        raise RunnerError("CPU shares must be a positive integer")
    validate_publish(profile, profile.publish, host_wide=publish_host_wide)
    validate_boot_order(boot_order, has_readonly_media=host_media is not None)
    memory_bytes = profile.container_memory_bytes
    cpu_share_argv = ["--cpu-shares", str(cpu_shares)] if cpu_shares is not None else []
    create_argv = [
        "docker", "run", "--detach", "--init", "--name", name,
        "--cgroup-parent", slice_name,
        "--cpus", f"{float(profile.cpus):g}",
        *cpu_share_argv,
        "--memory", str(memory_bytes),
        "--memory-swap", str(memory_bytes),
        "--pids-limit", "128",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--network", network,
        "--user", f"{os.getuid()}:{os.getgid()}",
        "--label", f"{profile.vm_label}={profile.label_value}",
        "--label", f"{profile.state_label}={state_hash}",
    ]
    if disk_format == "qcow2":
        create_argv.extend(["--mount", f"type=bind,src={host_base},dst=/base/disk.qcow2,readonly"])
    create_argv.extend([
        "--mount", f"type=bind,src={host_state},dst=/state",
        "--env", f"VM_NAME={name}",
    ])
    for forward in profile.forwards:
        create_argv.extend(["--env", f"{forward.env_name}={host_ports[forward.name]}"])
    publish_address = "0.0.0.0" if publish_host_wide else "127.0.0.1"
    for binding in profile.publish:
        create_argv.extend([
            "--publish",
            f"{publish_address}:{binding.host_port}:{host_ports[binding.name]}",
        ])
    create_argv.extend([
        "--env", f"VM_MODE={'resume' if resume else 'create'}",
        "--env", f"VM_VNC_CONSOLE={'1' if vnc_console else '0'}",
        "--env", f"VM_SERIAL_CONSOLE={'1' if serial_console else '0'}",
        "--env", "VM_EXTRA_DISK_SIZES_BYTES=" + ",".join(map(str, disk_sizes_bytes)),
    ])
    if host_media is not None:
        create_argv.extend([
            "--mount", f"type=bind,src={host_media},dst={profile.readonly_media_path},readonly",
            "--env", f"VM_READONLY_MEDIA={profile.readonly_media_path}",
        ])
    if host_config_disk is not None:
        create_argv.extend([
            "--mount", f"type=bind,src={host_config_disk},dst={CONFIG_DISK_CONTAINER_PATH},readonly",
            "--env", f"VM_CONFIG_DISK={CONFIG_DISK_CONTAINER_PATH}",
        ])
    create_argv.extend([
        "--entrypoint", "/bin/sh",
        image,
        "-eu", "-c",
        host_command_script(
            profile,
            disk_format,
            boot_order,
            config_disk=host_config_disk is not None,
        ),
    ])
    return create_argv


def _cmd_start(profile: VmProfile, args: argparse.Namespace) -> int:
    plain_host = bool(getattr(args, "plain_host", False))
    adopt_unversioned_state = bool(getattr(args, "adopt_unversioned_state", False))
    if plain_host:
        validate_plain_host_name(args.name)
    else:
        validate_name(args.name)
    if adopt_unversioned_state and not args.resume:
        raise RunnerError("--adopt-unversioned-state is valid only with --resume")
    require_registered_profile(profile)
    validate_max_concurrent_guests(args.max_concurrent_guests, profile.max_concurrent_guests)
    host_ports = host_ports_from_args(profile, args)
    validate_host_ports(profile, host_ports)
    validate_publish(profile, profile.publish, host_wide=bool(getattr(args, "publish_host_wide", False)))
    refuse_published_port_conflicts(
        profile,
        profile.publish,
        host_wide=bool(getattr(args, "publish_host_wide", False)),
    )

    slice_name = (
        args.cgroup_parent
        if args.cgroup_parent is not None
        else os.environ.get("CGROUP_PARENT_DEV_BACKGROUND", "")
    )
    if not slice_name:
        raise RunnerError(
            "pass --cgroup-parent UNIT or set CGROUP_PARENT_DEV_BACKGROUND; refusing an unplaced VM"
        )
    if plain_host:
        validate_plain_host_slice_name(slice_name)
    else:
        validate_slice_name(slice_name)
    network = args.network or os.environ.get("DOCKER_NETWORK_INTERNAL", "")
    if not network:
        raise RunnerError(
            "DOCKER_NETWORK_INTERNAL is unset; it comes from the ciu stack environment or the devcontainer "
            "(`ciu env print` shows it); pass --network explicitly or set it"
        )
    if plain_host:
        validate_plain_host_network(network)
    image = resolve_qemu_image(profile, args.image)

    requested_base_format = getattr(args, "base_format", None)
    if args.resume and not os.path.lexists(args.base_disk) and resumable_raw_without_base(
        profile, Path(args.state_dir), requested_base_format
    ):
        # A raw guest's disk is its own clone: its base may be gone on resume.
        base_disk = Path(os.path.abspath(args.base_disk))
        disk_format = "raw"
    else:
        base_disk = Path(args.base_disk).resolve(strict=True)
        if not base_disk.is_file():
            raise RunnerError(f"base disk is not a regular file: {base_disk}")
        disk_format = select_disk_format(profile, base_disk, requested_base_format)
        if disk_format == "raw" and os.path.islink(args.base_disk):
            raise RunnerError(f"a raw base disk must not be a symlink: {args.base_disk}")
    allow_full_copy = bool(getattr(args, "allow_full_copy", False))
    firmware_code = Path(args.ovmf_code).resolve(strict=True)
    firmware_vars = Path(args.ovmf_vars).resolve(strict=True)
    if not firmware_code.is_file() or not firmware_vars.is_file():
        raise RunnerError("OVMF code and variable template must both be regular files")
    readonly_media = Path(args.readonly_media).resolve(strict=True) if args.readonly_media else None
    if readonly_media is not None and not readonly_media.is_file():
        raise RunnerError(f"read-only media is not a regular file: {readonly_media}")
    validate_boot_order(args.boot_order, has_readonly_media=readonly_media is not None)
    config_disk = Path(args.config_disk).resolve(strict=True) if args.config_disk else None
    if config_disk is not None and not config_disk.is_file():
        raise RunnerError(f"config disk is not a regular file: {config_disk}")
    disk_sizes_bytes = extra_disk_sizes_bytes(args.data_disk_size)
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    if not os.access(state_dir, os.W_OK | os.X_OK):
        raise RunnerError(f"state directory is not writable: {state_dir}")
    network_identity = inspect_network(network)
    if plain_host:
        validate_plain_host_network_identity(network, *network_identity)
    # A path that creates a nonce must first establish that this exact container
    # name is absent. Reuse that one result below instead of checking again.
    creates_state_identity = not args.resume or adopt_unversioned_state
    container_absent = _docker_container_absent(args.name)
    if creates_state_identity and not container_absent:
        if adopt_unversioned_state:
            labels = container_labels(args.name)
            if labels.get(profile.vm_label) == profile.label_value:
                raise RunnerError(
                    f"cannot adopt state identity while managed container {args.name!r} still exists; "
                    "finish and stop it with the launcher that created it, remove the stopped "
                    "container with `destroy`, then retry"
                )
            raise RunnerError(
                f"cannot adopt state identity while Docker container {args.name!r} exists; "
                "remove the container and retry"
            )
        labels = container_labels(args.name)
        if labels.get(profile.vm_label) != profile.label_value:
            raise RunnerError(f"container name {args.name!r} is owned by another workload")
        raise RunnerError(
            f"Docker container {args.name!r} already exists; a fresh start cannot create "
            "a state identity until that container is removed; use --resume only with "
            "the state directory recorded by that container"
        )
    with qmp_socket_address(state_dir / "qmp.sock"):
        pass
    try:
        if args.resume and adopt_unversioned_state:
            state_hash = initialize_state_identity(state_dir, allow_existing_state=True)
        elif args.resume:
            state_hash = state_identity(state_dir)
        else:
            state_hash = initialize_state_identity(state_dir)
    except StateIdentityError as exc:
        raise RunnerError(str(exc)) from exc

    selected_image_id = image_id(image)
    if plain_host:
        # The local Docker daemon sees the same namespace as this process.
        host_base = str(base_disk) if disk_format == "qcow2" else None
        host_state = str(state_dir)
        host_media = str(readonly_media) if readonly_media is not None else None
        host_config_disk = str(config_disk) if config_disk is not None else None
        inspector: str | None = None
    else:
        _, current = inspect_current_container()
        mounts = current.get("Mounts", [])
        # A raw base is only a copy source on this host; the container never mounts it.
        host_base = resolve_docker_path(base_disk, mounts, writable=False) if disk_format == "qcow2" else None
        host_state = resolve_docker_path(state_dir, mounts, writable=True)
        host_media = resolve_docker_path(readonly_media, mounts, writable=False) if readonly_media else None
        host_config_disk = (
            resolve_docker_path(config_disk, mounts, writable=False) if config_disk is not None else None
        )
    for description, path in (
        ("state", host_state),
        ("base", host_base),
        ("read-only media", host_media),
        ("config disk", host_config_disk),
    ):
        if path is not None and "," in path:
            raise RunnerError(
                f"Docker bind path for the {description} contains a comma; choose a path without commas"
            )
    expected_manifest = runner_manifest(
        profile,
        name=args.name,
        base_disk=base_disk,
        firmware_code=firmware_code,
        firmware_vars=firmware_vars,
        image_id=selected_image_id,
        network=network,
        cgroup_parent=slice_name,
        host_ports=host_ports,
        readonly_media=readonly_media,
        config_disk=config_disk,
        extra_disk_sizes=disk_sizes_bytes,
        disk_format=disk_format,
        cpu_shares=args.cpu_shares,
        boot_order=args.boot_order,
    )
    expected_manifest[SERIAL_CONSOLE_KEY] = bool(args.serial_console)
    manifest_path = state_dir / "runner.json"
    if args.resume:
        check_runner_manifest(
            manifest_path,
            expected_manifest,
            allow_readonly_media_addition=readonly_media is not None,
            allow_readonly_media_omission=readonly_media is None,
            allow_config_disk_omission=config_disk is None,
        )
    elif any(path.name != STATE_IDENTITY_FILENAME for path in state_dir.iterdir()):
        raise RunnerError(f"state directory is not empty; use a fresh directory or --resume: {state_dir}")

    if plain_host:
        levels, control_group = plain_host_cgroup_preflight(
            slice_name,
            requested_cpus=float(profile.cpus),
            max_memory_psi_full_avg10=args.memory_psi_full_avg10_limit,
        )
    else:
        inspector, levels, control_group = cgroup_preflight(
            slice_name,
            requested_cpus=float(profile.cpus),
            max_memory_psi_full_avg10=args.memory_psi_full_avg10_limit,
        )
    print_preflight(
        slice_name,
        levels,
        control_group,
        memory_bytes=profile.container_memory_bytes,
        max_memory_psi_full_avg10=args.memory_psi_full_avg10_limit,
    )

    active = active_guest_names()
    validate_active_guest_count(active, args.max_concurrent_guests, profile.max_concurrent_guests)
    print(
        f"[admission] max-concurrent-guests={args.max_concurrent_guests} active={len(active)} "
        "memory-check=current-usage-plus-next-guest-cap",
        flush=True,
    )
    if not container_absent:
        labels = container_labels(args.name)
        if labels.get(profile.vm_label) != profile.label_value:
            raise RunnerError(f"container name {args.name!r} is owned by another workload")
        if require_versioned_state_label(profile, args.name, labels) != state_hash:
            raise RunnerError(f"container name {args.name!r} is owned by another workload")
        item = docker_inspect(args.name)
        if item.get("State", {}).get("Running"):
            raise RunnerError(f"container {args.name!r} is already running")
        if not args.resume:
            raise RunnerError(f"container {args.name!r} is stopped; pass --resume to reuse its COW disk")
        docker_run(["docker", "rm", args.name])
    # An explicit --resume can also recover state retained after startup
    # verification removed a mis-placed container.

    vnc_socket_path: Path | None = None
    if args.vnc_console:
        prepare_vnc_socket(state_dir / "vnc.sock")
        vnc_socket_path = vnc_socket_client_path(profile, state_dir)

    serial_socket_path: Path | None = None
    if args.serial_console:
        prepare_serial_socket(state_dir / "serial.sock")
        serial_socket_path = serial_socket_client_path(profile, state_dir)

    overlay = state_dir / (RAW_DISK_NAME if disk_format == "raw" else QCOW2_OVERLAY_NAME)
    staged_firmware_code = state_dir / "OVMF_CODE_4M.fd"
    varstore = state_dir / "OVMF_VARS_4M.fd"
    if args.resume:
        if not overlay.is_file() or not staged_firmware_code.is_file() or not varstore.is_file():
            raise RunnerError(
                f"--resume requires {overlay.name}, OVMF_CODE_4M.fd, and OVMF_VARS_4M.fd in the state directory"
            )
        if file_identity(staged_firmware_code)["sha256"] != expected_manifest["firmware_code"]["sha256"]:
            raise RunnerError("staged OVMF code differs from the source firmware recorded for this guest")
    else:
        if disk_format == "raw":
            # Before anything else is written: a failed clone leaves the state directory empty.
            clone_disk(base_disk, state_dir / RAW_DISK_NAME, into=state_dir, allow_full_copy=allow_full_copy)
        os.chmod(state_dir, 0o700)
        shutil.copyfile(firmware_code, staged_firmware_code)
        shutil.copyfile(firmware_vars, varstore)
        os.chmod(staged_firmware_code, 0o600)
        os.chmod(varstore, 0o600)
        write_runner_manifest(manifest_path, expected_manifest)
    if args.resume:
        # The record follows this start (serial console, boot order, media it added); everything else
        # recorded stays, including a recorded media entry this start did not attach.
        stored_manifest = json.loads(manifest_path.read_text())
        updated_manifest = resume_runner_manifest(
            stored_manifest,
            expected=expected_manifest,
            serial_console=bool(args.serial_console),
            boot_order=args.boot_order,
        )
        if updated_manifest != stored_manifest:
            write_runner_manifest(manifest_path, updated_manifest)
    print(f"[source] base={base_disk} state={state_dir}", flush=True)
    if host_base is None:
        print(f"[container] host state mount={host_state}; the raw base is not mounted", flush=True)
    else:
        print(f"[container] host base mount={host_base} host state mount={host_state}", flush=True)
    print(
        f"[limits] cgroup-parent={slice_name} cpus={float(profile.cpus):g} "
        f"cpu-shares={args.cpu_shares} "
        f"memory={profile.container_memory_bytes} "
        f"memory-swap={profile.container_memory_bytes} guest-RAM={profile.guest_memory_mib}MiB network={network}",
        flush=True,
    )
    if disk_sizes_bytes:
        print(
            f"[extra-disks] sparse-qcow2-sizes-bytes={disk_sizes_bytes}",
            flush=True,
        )
    if profile.publish:
        for binding in profile.publish:
            address = "0.0.0.0" if args.publish_host_wide else "127.0.0.1"
            print(
                f"[publish] {binding.name}: {address}:{binding.host_port} -> "
                f"container:{host_ports[binding.name]}",
                flush=True,
            )
        if args.publish_host_wide:
            print(
                "[publish] WARNING: host-wide binding exposes the guest beyond this host's loopback interface",
                flush=True,
            )

    create_argv = docker_create_argv(
        profile,
        name=args.name,
        slice_name=slice_name,
        network=network,
        state_hash=state_hash,
        host_base=host_base,
        host_state=host_state,
        host_media=host_media,
        host_config_disk=host_config_disk,
        host_ports=host_ports,
        resume=args.resume,
        vnc_console=args.vnc_console,
        serial_console=args.serial_console,
        disk_sizes_bytes=disk_sizes_bytes,
        image=image,
        disk_format=disk_format,
        cpu_shares=args.cpu_shares,
        boot_order=args.boot_order,
        publish_host_wide=args.publish_host_wide,
    )
    try:
        docker_run(create_argv, timeout=DOCKER_START_TIMEOUT_SECONDS)
        verified: dict[str, Any] | None = None
        for _ in range(START_TIMEOUT_SECONDS * 4):
            item = docker_inspect(args.name)
            if not item.get("State", {}).get("Running"):
                log = docker_run(["docker", "logs", "--tail", "80", args.name], check=False).stdout
                raise RunnerError(f"QEMU container exited during startup:\n{log}")
            qmp_ready = (state_dir / "qmp.sock").exists()
            vnc_ready = not args.vnc_console or (state_dir / "vnc.sock").exists()
            serial_ready = not args.serial_console or (state_dir / "serial.sock").exists()
            if qmp_ready and vnc_ready and serial_ready:
                verified = verify_running_container(
                    profile, args.name, state_hash, network, slice_name, inspector, control_group
                )
                break
            time.sleep(0.25)
        if verified is None:
            missing = "QMP socket"
            if (state_dir / "qmp.sock").exists():
                missing = "VNC Unix socket" if args.vnc_console and not (state_dir / "vnc.sock").exists() else "serial Unix socket"
            raise RunnerError(f"QEMU did not create its {missing} within {START_TIMEOUT_SECONDS}s")
        vm_status = qmp_command(state_dir / "qmp.sock", "query-status")
    except (RunnerError, OSError, ValueError) as exc:
        cleanup = cleanup_failed_start(args.name, state_dir)
        raise RunnerError(f"{exc}; startup cleanup: {cleanup}") from exc
    result = {
        **verified,
        "mode": "plain-host" if plain_host else "cockpit",
        "qmp_status": vm_status,
        "state_dir": str(state_dir),
    }
    if disk_format == "raw":
        result.update({"disk_format": "raw", "disk": str(overlay)})
    else:
        result["overlay"] = str(overlay)
    if vnc_socket_path is not None:
        result["vnc_socket"] = str(vnc_socket_path)
        print(f"[console] VNC listens on Unix socket only: {vnc_socket_path}", flush=True)
    if serial_socket_path is not None:
        result["serial_socket"] = str(serial_socket_path)
        print(f"[console] serial listens on Unix socket only: {serial_socket_path}", flush=True)
    print("[started] " + json.dumps(result, sort_keys=True), flush=True)
    return 0


def describe_state_disk(
    state_dir: Path, *, dir_fd: int | None = None
) -> tuple[str | None, Path | None]:
    """The guest disk a state directory holds: ("raw", disk.raw), ("qcow2", overlay) or (None, None)."""

    def is_file(name: str) -> bool:
        if dir_fd is None:
            return (state_dir / name).is_file()
        try:
            return stat.S_ISREG(os.stat(name, dir_fd=dir_fd).st_mode)
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise RunnerError(f"cannot inspect state directory {state_dir}: {exc}") from exc

    raw = state_dir / RAW_DISK_NAME
    overlay = state_dir / QCOW2_OVERLAY_NAME
    if is_file(RAW_DISK_NAME):
        return "raw", raw
    if is_file(QCOW2_OVERLAY_NAME):
        return "qcow2", overlay
    return None, None


def _state_directory_mismatch(container: str, supplied: object, resolved: Path) -> str:
    return (
        f"state directory does not match container {container!r}: "
        f"supplied path {supplied!r}, resolved path {resolved}"
    )


def _open_status_state_directory(state_path: object) -> tuple[int, Path]:
    """Open the supplied state directory exactly once and describe that descriptor."""
    opened_path = Path(state_path)
    try:
        fd = os.open(opened_path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except FileNotFoundError as exc:
        raise RunnerError(f"state directory is missing: {state_path}") from exc
    except NotADirectoryError as exc:
        try:
            resolved = opened_path.resolve(strict=True)
        except OSError:
            raise RunnerError(f"cannot inspect state directory {state_path}: {exc}") from exc
        raise RunnerError(f"state directory is not a directory: {resolved}") from exc
    except OSError as exc:
        raise RunnerError(f"cannot inspect state directory {state_path}: {exc}") from exc
    try:
        return fd, _state_directory_from_fd(fd)
    except OSError as exc:
        os.close(fd)
        raise RunnerError(f"cannot inspect state directory {state_path}: {exc}") from exc


def _require_state_path_names_fd(
    state_path: object, state_dir: Path, state_fd: int, container: str
) -> None:
    """Require the supplied pathname to still name the held directory.

    Device and inode are a transient same-object witness, not the durable
    identity: the open descriptor keeps the original inode allocated for this
    comparison, so the filesystem cannot reuse it for a replacement here.
    """
    try:
        named = os.stat(state_path)
    except OSError as exc:
        if isinstance(exc, FileNotFoundError):
            raise RunnerError(_state_directory_mismatch(container, state_path, state_dir)) from exc
        raise RunnerError(f"cannot inspect state directory {state_path}: {exc}") from exc
    opened = os.fstat(state_fd)
    if (
        not stat.S_ISDIR(named.st_mode)
        or (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino)
    ):
        raise RunnerError(_state_directory_mismatch(container, state_path, state_dir))


def cmd_status(profile: VmProfile, args: argparse.Namespace) -> int:
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    state_path = getattr(args, "state_dir", None)
    if state_path is None:
        raise RunnerError("status requires a state directory")
    state = item.get("State", {})
    result: dict[str, Any] = {
        "container": args.name,
        "running": bool(state.get("Running")),
        "status": state.get("Status"),
        "exit_code": state.get("ExitCode"),
        "oom_killed": state.get("OOMKilled"),
        "cgroup_parent": item.get("HostConfig", {}).get("CgroupParent"),
        "cpu_nano_cpus": item.get("HostConfig", {}).get("NanoCpus"),
        "memory_bytes": item.get("HostConfig", {}).get("Memory"),
        "memory_swap_bytes": item.get("HostConfig", {}).get("MemorySwap"),
        "published_ports": published_ports_from_inspect(item),
        "qmp_state": None,
    }
    state_fd, state_dir = _open_status_state_directory(state_path)
    try:
        state_label = require_versioned_state_label(profile, args.name, labels)

        def current_identity() -> str:
            try:
                return _state_identity_from_fd(state_fd)
            except StateIdentityError as exc:
                raise RunnerError(
                    _state_directory_mismatch(args.name, state_path, state_dir)
                    + f"; {exc}"
                ) from exc

        _require_state_path_names_fd(state_path, state_dir, state_fd, args.name)
        if state_label != current_identity():
            raise RunnerError(_state_directory_mismatch(args.name, state_path, state_dir))
        disk_format, disk_file = describe_state_disk(state_dir, dir_fd=state_fd)
        if state_label != current_identity():
            raise RunnerError(_state_directory_mismatch(args.name, state_path, state_dir))
        _require_state_path_names_fd(state_path, state_dir, state_fd, args.name)
        if disk_file is not None:
            result["disk_format"] = disk_format
            result["disk_file"] = str(disk_file)
        if state.get("Running"):
            descriptor_socket = Path(f"/proc/self/fd/{state_fd}/qmp.sock")
            qmp_status = qmp_command(descriptor_socket, "query-status")
            if state_label != current_identity():
                raise RunnerError(_state_directory_mismatch(args.name, state_path, state_dir))
            _require_state_path_names_fd(state_path, state_dir, state_fd, args.name)
            result["qmp_status"] = qmp_status
            if isinstance(qmp_status, Mapping) and isinstance(qmp_status.get("status"), str):
                result["qmp_state"] = qmp_status["status"]
    finally:
        os.close(state_fd)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def cmd_stop(profile: VmProfile, args: argparse.Namespace) -> int:
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    if not item.get("State", {}).get("Running"):
        print(f"[stopped] {args.name} is already {item.get('State', {}).get('Status')}")
        return 0
    state_dir = Path(args.state_dir).resolve(strict=True)
    if require_versioned_state_label(profile, args.name, labels) != state_identity(state_dir):
        raise RunnerError(f"state directory does not match container {args.name!r}")
    qmp_command(state_dir / "qmp.sock", "system_powerdown")
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = docker_inspect(args.name)
        if not current.get("State", {}).get("Running"):
            print(f"[stopped] {args.name} shut down cleanly; state remains at {state_dir}")
            return 0
        time.sleep(1)
    raise RunnerError(
        f"guest did not stop within {STOP_TIMEOUT_SECONDS}s; it remains running. "
        "The runner did not force-stop it; inspect the serial log and QMP state before intervening."
    )


def cmd_terminate_paused(profile: VmProfile, args: argparse.Namespace) -> int:
    """Stop a QEMU process that is already paused, preserving its state."""
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    if not item.get("State", {}).get("Running"):
        print(f"[aborted] {args.name} is already {item.get('State', {}).get('Status')}")
        return 0

    state_dir = Path(args.state_dir).resolve(strict=True)
    if require_versioned_state_label(profile, args.name, labels) != state_identity(state_dir):
        raise RunnerError(f"state directory does not match container {args.name!r}")
    status = qmp_command(state_dir / "qmp.sock", "query-status")
    if not isinstance(status, dict) or status.get("running") is not False:
        raise RunnerError(
            "refusing termination: this action is only for a managed guest QEMU reports as paused; "
            f"observed {status!r}"
        )

    # A paused guest cannot process ACPI shutdown. The operator must choose
    # this explicit lifecycle verb; keep the COW files and require a separate
    # `destroy` for container removal.
    docker_run(["docker", "kill", args.name])
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = docker_inspect(args.name)
        if not current.get("State", {}).get("Running"):
            print(
                f"[terminated] {args.name} QEMU process stopped without guest shutdown; "
                f"state remains at {state_dir}",
                flush=True,
            )
            return 0
        time.sleep(1)
    raise RunnerError(f"QEMU container {args.name!r} remains running after termination request")


def cmd_force_stop(profile: VmProfile, args: argparse.Namespace) -> int:
    """Terminate a managed guest that does not answer ACPI, preserving its state.

    `stop` only asks the guest to power down. A guest without a working logind
    (a ZFS boot, a panic, a stuck install) ignores that request, and the operator
    is then told to intervene by hand. This verb is the explicit, guarded
    equivalent of that intervention: it verifies the exact managed container and
    its ownership label first, then terminates the QEMU process. The disk,
    firmware state and serial log are kept; removing the container stays a
    separate `destroy`.
    """
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    if not item.get("State", {}).get("Running"):
        print(f"[aborted] {args.name} is already {item.get('State', {}).get('Status')}")
        return 0

    state_dir = Path(args.state_dir).resolve(strict=True)
    if require_versioned_state_label(profile, args.name, labels) != state_identity(state_dir):
        raise RunnerError(f"state directory does not match container {args.name!r}")

    # Unlike `terminate-paused` this verb deliberately does NOT require QMP to
    # report a particular state: the whole point is that the guest may be too
    # wedged to answer QMP at all. If QMP does answer, the state is printed so
    # the operator can see what they terminated.
    status: object = "unavailable"
    try:
        status = qmp_command(state_dir / "qmp.sock", "query-status")
    except (RunnerError, OSError, ValueError) as exc:
        # ValueError too: qmp_command parses the greeting and replies with json.loads, which raises
        # JSONDecodeError on a half-crashed QEMU that accepts the socket but emits junk. That is precisely
        # the wedged-guest case this verb exists for, so it must fall through to the kill, not abort before it.
        print(f"[force-stop] QMP did not answer ({exc}); terminating anyway", flush=True)

    docker_run(["docker", "kill", args.name])
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = docker_inspect(args.name)
        if not current.get("State", {}).get("Running"):
            print(
                f"[force-stopped] {args.name} QEMU process terminated without guest shutdown; "
                f"state remains at {state_dir} (observed {status!r}); run `destroy` to remove the container",
                flush=True,
            )
            return 0
        time.sleep(1)
    raise RunnerError(f"QEMU container {args.name!r} remains running after a force-stop request")


def cmd_quit(profile: VmProfile, args: argparse.Namespace) -> int:
    """Ask QEMU itself to exit through QMP, distinct from killing the container."""
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    if not item.get("State", {}).get("Running"):
        print(f"[aborted] {args.name} is already {item.get('State', {}).get('Status')}")
        return 0
    state_dir = Path(args.state_dir).resolve(strict=True)
    if require_versioned_state_label(profile, args.name, labels) != state_identity(state_dir):
        raise RunnerError(f"state directory does not match container {args.name!r}")
    qmp_quit(state_dir / "qmp.sock")
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        current = docker_inspect(args.name)
        if not current.get("State", {}).get("Running"):
            print(
                f"[quit] {args.name} QEMU exited after QMP quit; state remains at {state_dir}",
                flush=True,
            )
            return 0
        time.sleep(1)
    raise RunnerError(
        f"QEMU did not exit within {STOP_TIMEOUT_SECONDS}s after QMP quit; use `force-stop` only if it is unresponsive"
    )


def cmd_destroy(profile: VmProfile, args: argparse.Namespace) -> int:
    validate_name(args.name)
    item = docker_inspect(args.name)
    labels = item.get("Config", {}).get("Labels") or {}
    require_managed_labels(profile, args.name, labels)
    if item.get("State", {}).get("Running"):
        raise RunnerError("refusing to destroy a running guest; use stop first")
    docker_run(["docker", "rm", args.name])
    print(f"[destroyed] removed stopped container {args.name}; COW disk and firmware state were preserved")
    return 0


def cmd_rebind_media(profile: VmProfile, args: argparse.Namespace) -> int:
    validate_name(args.name)
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    container_names = docker_run(["docker", "ps", "-a", "--format", "{{.Names}}"])
    if args.name in container_names.stdout.splitlines():
        item = docker_inspect(args.name)
        labels = item.get("Config", {}).get("Labels") or {}
        require_managed_labels(profile, args.name, labels)
        if require_versioned_state_label(profile, args.name, labels) == state_identity(state_dir):
            raise RunnerError(
                f"container {args.name!r} still references this state directory; "
                "stop the guest and destroy its stopped container before rebinding media"
            )
    old_path, new_path = rebind_runner_readonly_media(
        state_dir / "runner.json",
        name=args.name,
        readonly_media=Path(args.readonly_media),
    )
    print(f"[media-rebound] {old_path} -> {new_path}; ISO bytes and guest disk state are unchanged")
    return 0


def guests_running_on_state_dir(state_dir: Path) -> list[str]:
    """Names of running managed guests that provably use this state directory.

    A legacy or malformed state label is unclassifiable: it may name this
    directory's old path-only digest, so it can never be folded into an empty
    result. Refusing is what keeps disk promotion fail-closed.
    """
    identity = state_identity(state_dir)
    seen: set[str] = set()
    names: list[str] = []
    for label, value in KNOWN_VM_LABELS:
        ids = docker_run(["docker", "ps", "-q", "--filter", f"label={label}={value}"]).stdout.splitlines()
        for container_id in ids:
            if container_id in seen:
                continue
            seen.add(container_id)
            item = docker_inspect(container_id)
            labels = item.get("Config", {}).get("Labels") or {}
            name = item.get("Name", "").lstrip("/") or container_id
            state_values = [
                (key, value)
                for key, value in labels.items()
                if key.endswith(".state-dir-sha256")
            ]
            if not state_values:
                raise StateIdentityError(
                    f"cannot classify running managed guest {name!r}: it has no state-label value; "
                    f"refusing operations on {state_dir}"
                )
            for key, value in state_values:
                if state_label_kind(value) != "versioned":
                    raise StateIdentityError(
                        f"cannot classify running managed guest {name!r}: its state label "
                        f"{key}={value!r} is legacy or invalid. Refusing operations on {state_dir}; "
                        "finish and remove the old container, then recreate it with a versioned "
                        "state-directory nonce"
                    )
                if value == identity:
                    names.append(name)
                    break
    return names


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(PROMOTE_HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_private_sidecar(path: Path) -> None:
    """Validate private-file metadata without opening or reading its contents."""
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise RunnerError(f"cannot inspect --secrets file {path}: {exc}") from exc
    if stat.S_ISLNK(metadata.st_mode):
        raise RunnerError(f"--secrets file must not be a symlink: {path}")
    if not stat.S_ISREG(metadata.st_mode):
        raise RunnerError(f"--secrets file {path} is not a regular file")
    if metadata.st_uid != os.geteuid():
        raise RunnerError(
            f"--secrets file {path} is owned by uid {metadata.st_uid}, not by you (uid {os.geteuid()})"
        )
    mode = stat.S_IMODE(metadata.st_mode)
    if mode != 0o600:
        raise RunnerError(f"--secrets file {path} must have mode 0600 (found {mode:04o}); run chmod 600 {path}")


def compress_zstd(source: Path, destination: Path) -> None:
    """Compress source to destination with the host's zstd executable."""
    if destination.exists() or destination.is_symlink():
        raise RunnerError(f"refusing to overwrite existing {destination}")
    argv = ["zstd", "--quiet", "--force", "--", str(source), "-o", str(destination)]
    result = docker_run(argv, check=False, timeout=COPY_TIMEOUT_SECONDS)
    if result.returncode or not destination.is_file():
        destination.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout).strip()
        raise RunnerError(
            f"cannot compress {source} with zstd: {detail or f'exit {result.returncode}'}; "
            "install zstd on the host or omit --zstd"
        )


def copy_private_sidecar(source: Path, destination: Path) -> None:
    """Copy validated private bytes without opening or parsing them in vm-lab."""
    validate_private_sidecar(source)
    result = docker_run(
        ["cp", "--no-dereference", "--", str(source), str(destination)],
        check=False,
        timeout=COPY_TIMEOUT_SECONDS,
    )
    if result.returncode or not destination.is_file() or destination.is_symlink():
        destination.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout).strip()
        raise RunnerError(f"cannot copy --secrets file: {detail or f'exit {result.returncode}'}")
    os.chmod(destination, 0o600)


def cmd_disk_promote(profile: VmProfile, args: argparse.Namespace) -> int:
    """Publish a stopped guest's raw disk as a read-only base image with its SHA-256."""
    if not PROMOTE_NAME_PATTERN.fullmatch(args.name):
        raise RunnerError(
            f"invalid image name {args.name!r}; use letters, digits, '.', '_' and '-', not starting with a dot"
        )
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    dest_dir = Path(args.dest_dir).resolve(strict=True)
    if not dest_dir.is_dir():
        raise RunnerError(f"destination is not a directory: {dest_dir}")
    if getattr(args, "golden", False):
        if getattr(args, "secrets", None) is not None:
            validate_private_sidecar(Path(args.secrets))
    elif getattr(args, "secrets", None) is not None or getattr(args, "zstd", False):
        raise RunnerError("--secrets and --zstd require --golden")
    source = state_dir / RAW_DISK_NAME
    if not source.is_file() or source.is_symlink():
        if (state_dir / QCOW2_OVERLAY_NAME).is_file():
            raise RunnerError(
                f"disk promote needs a raw disk; {state_dir} holds a qcow2 overlay ({QCOW2_OVERLAY_NAME})"
            )
        raise RunnerError(f"no raw disk {RAW_DISK_NAME} in {state_dir}; nothing to promote")
    try:
        # SIGTERM and SIGHUP become an exception for the whole command, so the cleanup below
        # (and clone_disk's) runs for a killed promote exactly as for Ctrl-C.
        with signals_as_interrupt():
            digest, image = _promote_locked(profile, args, state_dir, dest_dir, source)
    except CommandSignal as exc:
        raise RunnerError(
            f"interrupted by {exc}; the partial copy and digest files were removed"
        ) from None
    print(f"[promoted] {image} sha256={digest}", flush=True)
    return 0


class CommandSignal(BaseException):
    """SIGTERM or SIGHUP turned into an exception for the duration of one command."""


@contextlib.contextmanager
def signals_as_interrupt():
    """Raise ``CommandSignal`` for the first SIGTERM/SIGHUP; ignore later ones; restore the handlers.

    A signal that was already ignored stays ignored (``nohup``). Only works in the main thread.
    """
    delivered = False

    def handler(signum: int, _frame) -> None:
        nonlocal delivered
        if delivered:
            return  # cleanup is running: a second signal must not abort it
        delivered = True
        raise CommandSignal(signal.Signals(signum).name)

    previous: dict[int, Any] = {}
    for signum in (signal.SIGTERM, signal.SIGHUP):
        old = signal.getsignal(signum)
        if old is signal.SIG_IGN:
            continue
        previous[signum] = old
        signal.signal(signum, handler)
    try:
        yield
    finally:
        # Ignore anything that arrives while the handlers are being put back.
        delivered = True
        for signum, old in previous.items():
            signal.signal(signum, signal.SIG_DFL if old is None else old)


def _promote_locked(
    profile: VmProfile, args: argparse.Namespace, state_dir: Path, dest_dir: Path, source: Path
) -> tuple[str, Path]:
    """The promote steps under the start admission lock; returns the digest and the image path."""
    # The start admission lock keeps a `start --resume` from booting the disk
    # between the running-guest check and the end of the copy.
    with vm_start_admission_lock(profile.program, getattr(args, "lock_dir", None)):
        running = guests_running_on_state_dir(state_dir)
        if running:
            raise RunnerError(
                f"refusing to promote while guest {', '.join(running)} is running on {state_dir}; "
                "stop it first (a running guest's disk is not a consistent image)"
            )
        if getattr(args, "golden", False):
            return _promote_golden_locked(args, dest_dir, source)
        image = dest_dir / f"{args.name}.raw"
        digest_file = dest_dir / f"{args.name}.raw.sha256"
        digest_temporary = dest_dir / f".{args.name}.raw.sha256.partial"
        for target in (image, digest_file, digest_temporary):
            if target.exists() or target.is_symlink():
                raise RunnerError(f"refusing to overwrite existing {target}")
        created_digest_temporary = False
        digest_published = False
        try:
            # Complete or absent: clone_disk renames its temporary copy onto `image` only when whole.
            clone_disk(source, image, into=dest_dir, allow_full_copy=bool(getattr(args, "allow_full_copy", False)))
            digest = sha256_of_file(image)
            with digest_temporary.open("x") as handle:
                created_digest_temporary = True
                handle.write(f"{digest}  {image.name}\n")
            os.chmod(image, 0o444)
            os.chmod(digest_temporary, 0o444)
            # From here the digest file may exist (the checks above proved it did not), also
            # when a signal arrives between the rename and the next statement.
            digest_published = True
            os.replace(digest_temporary, digest_file)
        except BaseException:
            if created_digest_temporary:
                digest_temporary.unlink(missing_ok=True)
            if digest_published:
                digest_file.unlink(missing_ok=True)
            image.unlink(missing_ok=True)
            raise
    return digest, image


def _promote_golden_locked(
    args: argparse.Namespace, dest_dir: Path, source: Path
) -> tuple[str, Path]:
    """Write the self-contained golden directory while the admission lock is held."""
    golden = dest_dir / args.name
    partial = dest_dir / f".{args.name}.golden.partial"
    for target in (golden, partial):
        if target.exists() or target.is_symlink():
            raise RunnerError(f"refusing to overwrite existing {target}")
    created = False
    published = False
    try:
        partial.mkdir(mode=0o700)
        created = True
        os.chmod(partial, 0o700)
        image = partial / "source.raw"
        clone_disk(source, image, into=partial, allow_full_copy=bool(getattr(args, "allow_full_copy", False)))
        if getattr(args, "zstd", False):
            compressed = partial / "source.raw.zst"
            compress_zstd(image, compressed)
            image.unlink()
            material = compressed
        else:
            material = image
        digest = sha256_of_file(material)
        digest_file = partial / f"{material.name}.sha256"
        with digest_file.open("x") as handle:
            handle.write(f"{digest}  {material.name}\n")
        secrets = getattr(args, "secrets", None)
        if secrets is not None:
            copy_private_sidecar(Path(secrets), partial / "secrets.toml")
        for path in partial.iterdir():
            if path.is_file() and not path.is_symlink():
                os.chmod(path, 0o600)
        os.replace(partial, golden)
        published = True
    except BaseException:
        if published:
            shutil.rmtree(golden, ignore_errors=True)
        if created and partial.exists():
            shutil.rmtree(partial, ignore_errors=True)
        raise
    return digest, golden / material.name


def validate_snapshot_label(label: str) -> str:
    """Require a plain filename stem for a snapshot label."""
    if not SNAPSHOT_LABEL_PATTERN.fullmatch(label):
        raise RunnerError(
            f"invalid snapshot label {label!r}; use letters, digits, '.' and '-', up to 64 characters, not starting with a dot"
        )
    return label


def validate_raw_disk_for_snapshot(state_dir: Path) -> Path:
    """Return the guest's raw disk, refusing a qcow2 guest with the reason."""
    disk = state_dir / RAW_DISK_NAME
    if disk.is_file() and not disk.is_symlink():
        return disk
    if (state_dir / QCOW2_OVERLAY_NAME).is_file():
        raise RunnerError(
            f"disk snapshot needs a raw disk; {state_dir} holds a qcow2 overlay ({QCOW2_OVERLAY_NAME}). "
            "A raw disk is checkpointed by a reflink clone on the CoW filesystem; this guest's qcow2 "
            "overlay would need QEMU's own snapshot support instead"
        )
    raise RunnerError(f"no raw disk {RAW_DISK_NAME} in {state_dir}; nothing to snapshot")


def cmd_disk_snapshot(profile: VmProfile, args: argparse.Namespace) -> int:
    """Reflink-clone a stopped guest's raw disk into a labelled checkpoint beside it."""
    label = validate_snapshot_label(args.label)
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    source = validate_raw_disk_for_snapshot(state_dir)
    with vm_start_admission_lock(profile.program, getattr(args, "lock_dir", None)):
        # Same rule as promote: a snapshot of a running guest's disk is not a
        # consistent image, and the admission lock keeps a `start --resume` from
        # booting the disk between that check and the end of the clone.
        running = guests_running_on_state_dir(state_dir)
        if running:
            raise RunnerError(
                f"refusing to snapshot while guest {', '.join(running)} is running on {state_dir}; "
                "stop it first (a running guest's disk is not a consistent image)"
            )
        target = state_dir / SNAPSHOT_FILE_TEMPLATE.format(label=label)
        digest_file = state_dir / SNAPSHOT_DIGEST_TEMPLATE.format(label=label)
        digest_temporary = state_dir / f".{digest_file.name}.partial"
        for path in (target, digest_file, digest_temporary):
            if path.exists() or path.is_symlink():
                raise RunnerError(f"refusing to overwrite existing {path}; choose another --label")
        created_digest_temporary = False
        digest_published = False
        try:
            clone_disk(source, target, into=state_dir, allow_full_copy=False)
            digest = sha256_of_file(target)
            with digest_temporary.open("x") as handle:
                created_digest_temporary = True
                handle.write(f"{digest}  {target.name}\n")
            os.chmod(target, 0o444)
            os.chmod(digest_temporary, 0o444)
            digest_published = True
            os.replace(digest_temporary, digest_file)
        except BaseException:
            if created_digest_temporary:
                digest_temporary.unlink(missing_ok=True)
            if digest_published:
                digest_file.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise
    print(f"[snapshot] {target} sha256={digest}", flush=True)
    return 0


def cmd_disk_snapshots(profile: VmProfile, args: argparse.Namespace) -> int:
    """List the labelled checkpoints in a guest's state directory."""
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    found = sorted(state_dir.glob(SNAPSHOT_FILE_TEMPLATE.format(label="*")))
    if not found:
        print(f"[snapshots] none in {state_dir}", flush=True)
        return 0
    for image in found:
        label = image.name[len("disk.snapshot-") : -len(".raw")]
        digest_file = state_dir / SNAPSHOT_DIGEST_TEMPLATE.format(label=label)
        recorded = digest_file.read_text().split()[0] if digest_file.is_file() else "no-digest-file"
        # The plural prefix is deliberate: `disk snapshot` prints "[snapshot] <path>",
        # so a single shared prefix would make a listing line and a creation line
        # indistinguishable to a script filtering the output.
        print(f"[snapshots] label={label} size={image.stat().st_size} sha256={recorded}", flush=True)
    return 0


def validate_raw_disk_for_restore(state_dir: Path) -> Path:
    """Return the live raw disk a restore may replace, refusing a qcow2 guest."""
    disk = state_dir / RAW_DISK_NAME
    if disk.exists() or disk.is_symlink():
        if disk.is_symlink() or not disk.is_file():
            raise RunnerError(f"{disk} is not a regular file; refusing to restore over it")
        return disk
    if (state_dir / QCOW2_OVERLAY_NAME).is_file():
        raise RunnerError(
            f"disk restore needs a raw disk; {state_dir} holds a qcow2 overlay ({QCOW2_OVERLAY_NAME})"
        )
    raise RunnerError(f"no live raw disk {RAW_DISK_NAME} in {state_dir}; copy the checkpoint back by hand")


def cmd_disk_restore(profile: VmProfile, args: argparse.Namespace) -> int:
    """Replace a stopped guest's disk.raw with one of its labelled checkpoints."""
    label = validate_snapshot_label(args.label)
    state_dir = Path(args.state_dir).resolve(strict=True)
    if not state_dir.is_dir():
        raise RunnerError(f"state directory is not a directory: {state_dir}")
    live = validate_raw_disk_for_restore(state_dir)
    checkpoint = state_dir / SNAPSHOT_FILE_TEMPLATE.format(label=label)
    if not checkpoint.is_file() or checkpoint.is_symlink():
        raise RunnerError(f"no snapshot labelled {label!r} in {state_dir}; `disk snapshots` lists them")
    digest_file = state_dir / SNAPSHOT_DIGEST_TEMPLATE.format(label=label)
    with vm_start_admission_lock(profile.program, getattr(args, "lock_dir", None)):
        running = guests_running_on_state_dir(state_dir)
        if running:
            raise RunnerError(
                f"refusing to restore while guest {', '.join(running)} is running on {state_dir}; stop it first"
            )
        if digest_file.is_file():
            recorded = digest_file.read_text().split()[0]
            actual = sha256_of_file(checkpoint)
            if actual != recorded:
                raise RunnerError(
                    f"snapshot {checkpoint.name} does not match its recorded digest "
                    f"({actual} != {recorded}); the checkpoint was modified after it was taken"
                )
        # A restore must not silently copy the whole disk (a wrong file here destroys
        # the live disk), so a full copy needs the caller's opt-in. clone_disk still
        # writes through `.<name>.partial`, so a interrupted restore leaves the old
        # disk in place rather than a half-written one.
        clone_disk(
            checkpoint,
            live,
            into=state_dir,
            allow_full_copy=bool(getattr(args, "allow_full_copy", False)),
            replace=True,
        )
    print(f"[restored] {live} from {checkpoint.name}", flush=True)
    return 0


class _SingleReadOnlyMediaAction(argparse.Action):
    """Store one CD-ROM source while refusing two aliases in the same command."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error("specify only one of --readonly-media, --iso, and --seed-iso")
        setattr(namespace, self.dest, values)


def build_parser(
    profile: VmProfile,
    *,
    state_dir_defaults: tuple[str, str] | None = None,
    image_commands: bool = False,
) -> argparse.ArgumentParser:
    """Build the command line for a profile.

    ``image_commands`` adds the `image build` verb (the generic `vm-lab` command line; a profile front
    such as TrueNAS names its own image through its environment variable and has no build verb).

    ``state_dir_defaults`` is None when ``--state-dir`` is required on every verb
    that takes it. A profile front that derives a default state directory passes
    two help fragments instead: one for `start`, one for the other verbs; it
    must then fill a missing ``--state-dir`` itself (see ``main(prepare_args=)``).
    """
    parser = argparse.ArgumentParser(description=profile.description)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_state_dir(sub: argparse.ArgumentParser, *, starting: bool = False) -> None:
        if state_dir_defaults is None:
            sub.add_argument(
                "--state-dir",
                required=True,
                help=(
                    "writable state directory of the project that owns this guest"
                    + (" (empty, or the existing one with --resume)" if starting else "")
                ),
            )
        elif starting:
            sub.add_argument(
                "--state-dir",
                default=None,
                help=f"empty or resumed writable state directory (default: {state_dir_defaults[0]})",
            )
        else:
            sub.add_argument("--state-dir", default=None, help=f"default: {state_dir_defaults[1]}")

    start = commands.add_parser("start", help=profile.start_help)
    start.add_argument("--name", required=True)
    start.add_argument(
        "--base-disk",
        required=True,
        help=(
            "local base disk image, never written: a qcow2 base is mounted read-only as the overlay's "
            "backing file; a raw base is reflink-cloned into <state-dir>/disk.raw"
        ),
    )
    start.add_argument(
        "--base-format",
        choices=BASE_FORMATS,
        default=None,
        help=(
            "format of --base-disk: auto reads the first 4 bytes (qcow2 magic, else raw); qcow2 must match "
            "the magic; raw is taken as stated "
            + (
                "(default: auto)"
                if profile.sizing_from_cli
                else "(default: qcow2, without reading the file)"
            )
        ),
    )
    start.add_argument(
        "--allow-full-copy",
        action="store_true",
        help=(
            "raw base only: when the reflink clone is impossible (base and state directory not on one "
            "btrfs filesystem), copy the whole file instead of failing"
        ),
    )
    start.add_argument(
        "--adopt-unversioned-state",
        action="store_true",
        help=(
            "with --resume only: after the old labeled container has been removed, create the "
            "state directory's versioned nonce and recreate the container; the old path-only "
            "label is never accepted as identity"
        ),
    )
    start.add_argument("--ovmf-code", required=True, help="local OVMF_CODE_4M.fd source file")
    start.add_argument("--ovmf-vars", required=True, help="local OVMF_VARS_4M.fd template file")
    start.add_argument(
        "--secure-boot",
        action="store_true",
        help=(
            f"require --ovmf-code to resolve to {SECURE_BOOT_CODE_FILENAME} and --ovmf-vars to contain "
            "Microsoft-enrolled PK/KEK/db entries; otherwise start refuses before Docker or guest-state writes"
        ),
    )
    add_state_dir(start, starting=True)
    if profile.sizing_from_cli:
        start.add_argument(
            "--memory-mib",
            type=guest_memory_mib_argument,
            required=True,
            help=(
                f"guest RAM in MiB ({MIN_GUEST_MEMORY_MIB}..{MAX_GUEST_MEMORY_MIB}); the container "
                f"memory limit is this plus {CONTAINER_MEMORY_OVERHEAD_MIB} MiB"
            ),
        )
        start.add_argument(
            "--cpus",
            type=guest_cpus_argument,
            required=True,
            help=f"guest CPU count ({MIN_GUEST_CPUS}..{MAX_GUEST_CPUS}); also the container CPU limit",
        )
        start.add_argument(
            "--forward",
            type=forward_argument,
            action="append",
            required=True,
            metavar="HOST:GUEST",
            help=(
                "forward a TCP port of the container to a guest port; repeat for more "
                f"(up to {MAX_FORWARDS}; example: 2222:22); nothing is forwarded by default"
            ),
        )
        start.add_argument(
            "--display-device",
            choices=("std", "virtio"),
            required=True,
            help=(
                "guest display device: std uses QEMU's standard VGA; virtio uses virtio-vga "
                "(required so the choice is explicit)"
            ),
        )
    start.add_argument(
        "--image",
        help=f"QEMU image; defaults to {profile.image_env}"
        + (f", else the local image {profile.default_image} when Docker has it (`image build`)" if profile.default_image else ""),
    )
    start.add_argument("--network", help="Docker network; defaults to DOCKER_NETWORK_INTERNAL")
    start.add_argument("--cgroup-parent", help="systemd slice; defaults to CGROUP_PARENT_DEV_BACKGROUND")
    start.add_argument(
        "--plain-host",
        action="store_true",
        help=(
            "run directly on the local Docker host: skip cockpit self-inspection and use local paths "
            "plus direct systemd/cgroup checks"
        ),
    )
    start.add_argument(
        "--cpu-shares",
        type=positive_integer,
        default=None,
        help="Docker relative CPU shares; omitted means Docker's default",
    )
    start.add_argument(
        "--boot-order",
        choices=BOOT_ORDERS,
        default="c",
        help="QEMU boot order: c is disk; dc is CD-ROM then disk (dc requires read-only media)",
    )
    start.add_argument(
        "--publish",
        type=publish_argument,
        action="append",
        default=None,
        metavar="NAME:HOSTPORT",
        help=(
            "publish a named forwarded container port on the host at HOSTPORT; repeat for more. "
            "The binding is 127.0.0.1 unless --publish-host-wide is also given"
        ),
    )
    start.add_argument(
        "--publish-host-wide",
        action="store_true",
        help="bind --publish mappings on 0.0.0.0 instead of loopback; prints a warning",
    )
    start.add_argument("--lock-dir", metavar="DIR", help=LOCK_DIR_HELP)
    if not profile.sizing_from_cli:
        for forward in profile.forwards:
            start.add_argument(f"--{forward.name}-port", type=int, default=forward.host_port)
    start.add_argument(
        "--max-concurrent-guests",
        type=int,
        choices=range(1, profile.max_concurrent_guests + 1),
        default=profile.default_max_concurrent_guests,
        help=(
            "repository-wide cap for running managed guests "
            f"(default: {profile.default_max_concurrent_guests}; maximum: {profile.max_concurrent_guests})"
        ),
    )
    start.add_argument(
        "--memory-psi-full-avg10-limit",
        type=positive_finite_float,
        default=MAX_MEMORY_PSI_FULL_AVG10,
        help=f"maximum full memory PSI avg10 percentage for admission (default: {MAX_MEMORY_PSI_FULL_AVG10:g})",
    )
    start.add_argument(
        "--readonly-media",
        "--iso",
        "--seed-iso",
        action=_SingleReadOnlyMediaAction,
        default=None,
        help="optional ISO attached as a read-only CD-ROM (--iso and --seed-iso are aliases)",
    )
    start.add_argument(
        "--config-disk",
        help="optional raw config image attached read-only as a virtio disk at /media/config.img",
    )
    start.add_argument(
        "--data-disk-size",
        action="append",
        default=[],
        metavar="SIZE",
        help=(
            "attach one additional sparse QCOW2 data disk; repeat for more disks "
            f"(up to {MAX_EXTRA_DISKS}; examples: 512M, 2G)"
        ),
    )
    start.add_argument(
        "--vnc-console",
        action="store_true",
        help="enable a local VNC Unix socket at <state-dir>/vnc.sock; headless is the default",
    )
    start.add_argument(
        "--serial-console",
        action="store_true",
        help="enable an interactive serial Unix socket at <state-dir>/serial.sock and log serial output",
    )
    start.add_argument("--resume", action="store_true", help="reuse an exited runner's existing disk (overlay or raw clone) and OVMF vars")
    start.set_defaults(func=cmd_start)
    for verb in ("status", "stop"):
        sub = commands.add_parser(verb)
        sub.add_argument("--name", required=True)
        add_state_dir(sub)
        sub.set_defaults(func=cmd_status if verb == "status" else cmd_stop)
    terminate_paused = commands.add_parser(
        "terminate-paused",
        help="terminate a managed guest QEMU reports as paused; preserves disk state",
    )
    terminate_paused.add_argument("--name", required=True)
    add_state_dir(terminate_paused)
    terminate_paused.set_defaults(func=cmd_terminate_paused)
    force_stop = commands.add_parser(
        "force-stop",
        help="terminate an unresponsive managed guest that ignores ACPI; preserves disk state",
        description=(
            "For a guest that does not answer ACPI (no working logind, a panic, a wedged install). `stop` only "
            "requests a power down and refuses to force; this verb terminates the QEMU process after verifying "
            "the exact managed container and its ownership label. Disk, firmware state and the serial log are "
            "kept, so a following `destroy` removes the container without losing the disk."
        ),
    )
    force_stop.add_argument("--name", required=True)
    add_state_dir(force_stop)
    force_stop.set_defaults(func=cmd_force_stop)
    quit_guest = commands.add_parser(
        "quit",
        help="ask QEMU to exit through QMP; preserves disk state and never force-kills",
        description=(
            "Send QMP `quit` to a managed running guest. QEMU exits itself; Docker is not asked to kill the "
            "container and disk state is kept. `force-stop` is the separate docker-kill path for an unresponsive "
            "QEMU. Use `destroy` afterward to remove the stopped container."
        ),
    )
    quit_guest.add_argument("--name", required=True)
    add_state_dir(quit_guest)
    quit_guest.set_defaults(func=cmd_quit)
    destroy = commands.add_parser("destroy", help="remove a stopped container but preserve its disk state")
    destroy.add_argument("--name", required=True)
    destroy.set_defaults(func=cmd_destroy)
    rebind = commands.add_parser(
        "rebind-media",
        help="update a stopped guest's read-only ISO path after verifying identical contents",
    )
    rebind.add_argument("--name", required=True)
    add_state_dir(rebind)
    rebind.add_argument("--readonly-media", required=True)
    rebind.set_defaults(func=cmd_rebind_media)
    if image_commands:
        image = commands.add_parser("image", help="the QEMU container image the guests run in")
        image_actions = image.add_subparsers(dest="image_action", required=True)
        image_build = image_actions.add_parser(
            "build",
            help=f"build the QEMU image ({DEFAULT_QEMU_IMAGE_TAG} by default) with docker build",
            description=(
                "Run `docker build` on the qemu-image/ directory packaged with vm_lab (Debian trixie-slim with "
                "qemu-system-x86 and qemu-utils; UEFI firmware comes from the caller's host at `start`). "
                "`start` uses the tag when neither --image nor the image environment variable is set."
            ),
        )
        image_build.add_argument("--tag", default=DEFAULT_QEMU_IMAGE_TAG, help="image tag (default: %(default)s)")
        image_build.add_argument(
            "--context", help="build context directory with the Dockerfile (default: the qemu-image/ directory packaged with vm_lab)"
        )
        image_build.set_defaults(func=cmd_image_build)
    disk = commands.add_parser("disk", help="operations on a guest's disk image")
    disk_commands = disk.add_subparsers(dest="disk_action", required=True)
    promote = disk_commands.add_parser(
        "promote",
        help="publish a stopped guest's raw disk as a read-only base image with a .sha256",
        description=(
            "Reflink-copy <state-dir>/disk.raw of a STOPPED guest to <dest-dir>/<name>.raw, write "
            "<name>.raw.sha256 next to it and make both read-only (0444). Needs a raw disk, a destination "
            "on the same btrfs filesystem (or --allow-full-copy), and refuses to overwrite."
        ),
    )
    promote.add_argument(
        "--state-dir", required=True, help="state directory of the stopped guest (always explicit)"
    )
    promote.add_argument("--dest-dir", required=True, help="existing directory that receives the image")
    promote.add_argument(
        "--name", required=True, help="image name: <dest-dir>/<name>.raw (letters, digits, . _ -; no leading dot)"
    )
    promote.add_argument(
        "--allow-full-copy",
        action="store_true",
        help="copy the whole file when a reflink clone is impossible instead of failing",
    )
    promote.add_argument(
        "--golden",
        action="store_true",
        help=(
            "write <dest-dir>/<name>/ with source.raw (or source.raw.zst), its .sha256, "
            "and an optional secrets.toml; directory 0700, files 0600"
        ),
    )
    promote.add_argument(
        "--zstd",
        action="store_true",
        help="with --golden, store source.raw.zst instead of source.raw",
    )
    promote.add_argument(
        "--secrets",
        metavar="PATH",
        help=(
            "with --golden, copy an existing regular, caller-owned mode-0600 secrets file to "
            "secrets.toml without reading or printing its contents"
        ),
    )
    promote.add_argument("--lock-dir", metavar="DIR", help=LOCK_DIR_HELP)
    promote.set_defaults(func=cmd_disk_promote)
    snapshot = disk_commands.add_parser(
        "snapshot",
        help="checkpoint a stopped guest's raw disk as a labelled reflink clone",
        description=(
            "Reflink-clone <state-dir>/disk.raw to <state-dir>/disk.snapshot-<label>.raw beside it, "
            "write disk.snapshot-<label>.raw.sha256 and make both read-only (0444). Needs a raw disk "
            "and the same btrfs filesystem, refuses a running guest and refuses to overwrite an "
            "existing label. An experiment that goes wrong costs a `disk restore` instead of an install."
        ),
    )
    snapshot.add_argument(
        "--state-dir", required=True, help="state directory of the stopped guest (always explicit)"
    )
    snapshot.add_argument(
        "--label",
        required=True,
        help="checkpoint name (letters, digits, . _ -; up to 64 characters; no leading dot)",
    )
    snapshot.add_argument("--lock-dir", metavar="DIR", help=LOCK_DIR_HELP)
    snapshot.set_defaults(func=cmd_disk_snapshot)
    snapshots = disk_commands.add_parser(
        "snapshots", help="list the labelled raw-disk checkpoints in a guest's state directory"
    )
    snapshots.add_argument("--state-dir", required=True, help="state directory to inspect")
    snapshots.set_defaults(func=cmd_disk_snapshots)
    restore = disk_commands.add_parser(
        "restore",
        help="replace a stopped guest's raw disk with one of its labelled checkpoints",
        description=(
            "Reflink-copy <state-dir>/disk.snapshot-<label>.raw over <state-dir>/disk.raw. Verifies the "
            "checkpoint against its recorded sha256 first, refuses a running guest, and refuses to "
            "overwrite when the clone cannot be made (a full copy needs --allow-full-copy)."
        ),
    )
    restore.add_argument(
        "--state-dir", required=True, help="state directory of the stopped guest (always explicit)"
    )
    restore.add_argument("--label", required=True, help="checkpoint name to restore")
    restore.add_argument(
        "--allow-full-copy",
        action="store_true",
        help="copy the whole disk when a reflink clone is impossible instead of failing",
    )
    restore.add_argument("--lock-dir", metavar="DIR", help=LOCK_DIR_HELP)
    restore.set_defaults(func=cmd_disk_restore)
    console = commands.add_parser("console", help="interact with a running guest through its QMP socket")
    console_commands = console.add_subparsers(dest="console_action", required=True)
    screendump = console_commands.add_parser("screendump", help="save the current VGA frame as a PPM image")
    screendump.add_argument("--name", required=True)
    add_state_dir(screendump)
    screendump.add_argument("--filename", default="screendump.ppm")
    screendump.set_defaults(func=cmd_console_screendump)
    sendkey = console_commands.add_parser("sendkey", help="send a QEMU key or key combination to the guest")
    sendkey.add_argument("--name", required=True)
    add_state_dir(sendkey)
    sendkey.add_argument("key")
    sendkey.set_defaults(func=cmd_console_sendkey)
    reset = console_commands.add_parser("reset", help="hard-reset the guest (QMP system_reset)")
    reset.add_argument("--name", required=True)
    add_state_dir(reset)
    reset.set_defaults(func=cmd_console_reset)
    serial = console_commands.add_parser("serial", help="connect interactively to a guest's serial console")
    serial.add_argument("--name", required=True)
    add_state_dir(serial)
    serial.set_defaults(func=cmd_console_serial)
    type_console = console_commands.add_parser(
        "type", help="type US-layout ASCII text into the guest through QMP send-key"
    )
    type_console.add_argument("--name", required=True)
    add_state_dir(type_console)
    type_group = type_console.add_mutually_exclusive_group(required=True)
    type_group.add_argument("--text")
    type_group.add_argument(
        "--text-file",
        help="read text from FILE; exactly one trailing newline is stripped",
    )
    type_console.set_defaults(func=cmd_console_type)
    record = console_commands.add_parser(
        "record", help="record changed frames and execute queued console commands in the foreground"
    )
    record.add_argument("--name", required=True)
    add_state_dir(record)
    record.add_argument("--out", required=True, help="recording output directory")
    record.add_argument("--interval", type=positive_finite_float, default=3.0)
    record.add_argument("--diff-threshold", type=positive_finite_float, default=0.00002)
    record.add_argument("--cursor-w", type=positive_integer, default=24, help="cursor width in pixels")
    record.add_argument("--cursor-h", type=positive_integer, default=40, help="cursor height in pixels")
    record.add_argument("--cap", type=positive_integer, default=2000, help="maximum kept frames")
    record.add_argument("--max-runtime", type=positive_finite_float, default=14400)
    record.add_argument("--qmp-timeout", type=positive_finite_float, default=30)
    record.add_argument(
        "--stop-guest-on-exit",
        action="store_true",
        help="gracefully stop the guest through the stop verb on every exit except ctl --quit",
    )
    record.set_defaults(func=cmd_console_record)
    mark_console = console_commands.add_parser(
        "mark",
        help="print a mark token for the current end of the guest's serial log",
        description=(
            "Print a mark of the guest's serial log (<state-dir>/serial.log, which QEMU writes for every "
            "guest) as the only line on stdout. Give it to `console text` or "
            "`console wait-for-text` as --since-mark to read only text written after this point "
            "(the `auto` engine reads the serial log only for a guest started with --serial-console). "
            "The token is vmscreen's mark: a log truncated or replaced since is an error (exit 1)."
        ),
        epilog=vm_lab_text.MARK_EXIT_CODES_HELP,
    )
    mark_console.add_argument("--name", required=True)
    add_state_dir(mark_console)
    mark_console.set_defaults(func=cmd_console_mark)
    text_console = console_commands.add_parser(
        "text",
        help="print the guest's current screen text once (serial log, vmscreen exact text, else OCR)",
        description=(
            "Print the current screen text once. Engines: serial reads the guest's serial console log "
            "exactly (needs a guest started with --serial-console; the exact-text source of UEFI "
            "guests); vmscreen reads the VGA text buffer exactly (text modes only); ocr recognises a "
            "PNG screendump with `pwmcp ocr` (needs pwmcp's OCR sidecar); auto tries serial first "
            "(only while the log has text), then vmscreen, then ocr."
        ),
        epilog=vm_lab_text.TEXT_EXIT_CODES_HELP,
    )
    text_console.add_argument("--name", required=True)
    add_state_dir(text_console)
    text_console.add_argument("--engine", choices=vm_lab_text.ENGINES, default="auto")
    text_console.add_argument("--since-mark", metavar="TOKEN", help=vm_lab_text.SINCE_MARK_HELP)
    text_console.add_argument(
        "--json", action="store_true", help='print one {"text", "engine", "exact"} object on stdout'
    )
    text_console.set_defaults(func=cmd_console_text)
    wait_text = console_commands.add_parser(
        "wait-for-text",
        help="wait until the guest's screen text matches a pattern",
        description=(
            "Poll the screen text. Order per poll: read the screen, PATTERN (a match wins), "
            "--fail-pattern, the --loop-pattern counter, the timeout, then sleep --interval. "
            "A read that fails is skipped; 10 failed reads in a row end the wait. Engines as for "
            "`console text` (auto: serial, vmscreen, ocr). On the serial engine the wait sees only text "
            "written after it began (an implicit mark is taken at its start) unless --since-mark "
            "gives an earlier point."
        ),
        epilog=vm_lab_text.EXIT_CODES_HELP,
    )
    wait_text.add_argument("--name", required=True)
    add_state_dir(wait_text)
    wait_text.add_argument("pattern", metavar="PATTERN", help="Python regular expression (re.MULTILINE) searched in the screen text")
    wait_text.add_argument("--literal", action="store_true", help="treat PATTERN as plain text")
    wait_text.add_argument("--timeout", type=positive_finite_float, required=True, metavar="S", help="seconds to wait (monotonic clock)")
    wait_text.add_argument(
        "--interval",
        type=positive_finite_float,
        default=vm_lab_text.DEFAULT_INTERVAL_SECONDS,
        metavar="S",
        help=f"seconds between polls (default: {vm_lab_text.DEFAULT_INTERVAL_SECONDS:g})",
    )
    wait_text.add_argument("--engine", choices=vm_lab_text.ENGINES, default="auto")
    wait_text.add_argument("--since-mark", metavar="TOKEN", help=vm_lab_text.SINCE_MARK_HELP)
    wait_text.add_argument(
        "--fail-pattern",
        action="append",
        metavar="REGEX",
        help="stop at once with exit 4 when this matches a screen; repeatable",
    )
    wait_text.add_argument(
        "--loop-pattern",
        metavar="REGEX",
        help="boot-loop detection: count how often this goes from absent to present on the screen",
    )
    wait_text.add_argument(
        "--loop-count",
        type=vm_lab_text.loop_count_argument,
        default=None,
        metavar="N",
        help=f"exit 5 when the loop pattern has appeared N times (default: {vm_lab_text.DEFAULT_LOOP_COUNT}; at least {vm_lab_text.MIN_LOOP_COUNT}; needs --loop-pattern)",
    )
    wait_text.add_argument("--json", action="store_true", help="print one result object on stdout")
    wait_text.set_defaults(func=cmd_console_wait_for_text)
    ctl = console_commands.add_parser("ctl", help="queue one command for a running recorder")
    ctl.add_argument("--out", required=True, help="recording output directory")
    ctl_group = ctl.add_mutually_exclusive_group(required=True)
    ctl_group.add_argument(
        "--keys",
        type=console_ctl_keys,
        help="comma-separated sends; '+' joins one chord (QEMU sendkey names)",
    )
    ctl_group.add_argument("--type", help="US-layout ASCII text to type")
    ctl_group.add_argument(
        "--type-file",
        help=(
            "read text from FILE when the recorder executes it; exactly one trailing "
            "newline is stripped; always redacted"
        ),
    )
    ctl_group.add_argument("--qmp-json", help="JSON object passed to QMP, e.g. {\"execute\":\"reset\"}")
    ctl_group.add_argument("--quit", action="store_true")
    ctl.add_argument("--secret", action="store_true", help="redact --type text in keys.jsonl")
    ctl.set_defaults(func=cmd_console_ctl)
    return parser


def main(
    profile: VmProfile,
    argv: list[str] | None = None,
    *,
    parser: argparse.ArgumentParser | None = None,
    prepare_args=None,
) -> int:
    """Run the command line. ``prepare_args`` may fill in arguments before dispatch."""
    args = (parser or build_parser(profile)).parse_args(argv)
    try:
        if prepare_args is not None:
            prepare_args(args)
        return int(args.func(profile, args))
    except (OSError, ValueError, RunnerError, ConsoleError) as exc:
        print(f"{profile.program}: {exc}", file=sys.stderr)
        return 1
