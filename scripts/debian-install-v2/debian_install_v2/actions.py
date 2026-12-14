from __future__ import annotations

from dataclasses import dataclass
import os
import re
from pathlib import Path, PurePosixPath
import shlex
import signal
import shutil
import subprocess
import hashlib
import tempfile
from typing import Any


class ActionError(RuntimeError):
    pass


class ActionTimeout(ActionError):
    """The command exceeded its timeout; its whole process group was killed and reaped."""


class ActionUnreapable(ActionError):
    """The command timed out and its child could not be reaped even after SIGKILL
    (e.g. uninterruptible D-state I/O). Whatever it held (a mount, a device) is
    still in use: callers treat this as a cleanup failure and stop."""


# Seconds between SIGTERM and SIGKILL, and how long to wait for the reap after SIGKILL.
TERM_GRACE_SECONDS = 10.0
KILL_REAP_SECONDS = 10.0


# The ONLY `-o` value apt-get accepts: a bounded-digits dpkg lock timeout.
# Anything else (e.g. -o APT::Update::Pre-Invoke::=...) is arbitrary command
# execution via apt config and is refused.
_APT_LOCK_TIMEOUT_RE = re.compile(r"DPkg::Lock::Timeout=[0-9]{1,5}")
_DD_OPERAND_RE = re.compile(r"(if|of|bs|count|conv)=[^\s=]+")
_CLOUD_INIT_CLEAN_ARGV = {
    ("clean",),
    ("clean", "--logs", "--seed"),
}
# The installer benchmark rungs (config.IO_BENCHMARK_PROFILES). A literal copy
# on purpose: this module is the command allow-list and imports no other
# package module, so it cannot take the tuple from config. The copy cannot
# drift silently: every rung's runner argv is sent through this validator by
# the installer tests, which are parametrized over config's vocabulary, so a
# rung added to config without being added here is refused (and that test red).
_IOBENCH_PROFILES = {"veryquick", "quick", "standard"}


_SAFE_COMMANDS = {
    "apt-cache": {"policy"},
    # full-upgrade/-s: the notify-only install-time pending count (simulation).
    "apt-get": {"update", "install", "upgrade", "full-upgrade"},
    "bash": {"-c"},
    # flag-checked since 2026-11-05 (div2-layout-tests): value selectors,
    # lookups, and the offset/size-bounded low-level span probe.
    "blkid": {"-s", "-o", "-t", "-U", "-L", "-p", "-O", "-S"},
    "blockdev": {"--getsize64", "--rereadpt"},
    "btrfs": {"filesystem", "subvolume", "--raw"},
    "chattr": {"+C"},
    "curl": set(),
    "cloud-init": set(),
    # dd has no dash options here; its key=value operands are checked against _DD_OPERAND_RE
    "dd": set(),
    "df": {"-B1", "-h", "--output=used"},
    "dumpe2fs": {"-h"},
    "e2fsck": {"-f", "-n", "-y", "-v"},
    "fallocate": {"-l"},
    "findmnt": {
        "-n", "-rn", "-o", "SOURCE,FSTYPE", "SOURCE,TARGET,FSTYPE",
        "SOURCE,FSTYPE,TARGET,FSROOT", "SOURCE,FSTYPE,FSROOT", "--nofsroot",
    },
    "find": {"-mindepth", "1", "-maxdepth", "-print", "-quit"},
    "sha256sum": set(),
    "free": {"-g"},
    "git": {"clone", "fetch", "reset"},
    "hostname": {"-f", "-I"},
    "ip": {"-j"},
    # Per-host CPU benchmark (installer._run_cpu_benchmark). No --force/--binary/--state-dir:
    # the installer never re-measures and never redirects the facts directory.
    "cpu_benchmark.py": {"--major", "--geekbench-version", "--sha256", "--produced-by", "--timeout"},
    "lsblk": {"-no", "-o"},
    "lsattr": {"-d"},
    "lvremove": {"-y"},
    # LT-UPG: list an initrd's contents to verify the root-shrink hook is in it.
    "lsinitramfs": set(),
    "lspci": set(),
    "mkdir": {"-p"},
    "mkfs.ext4": {"-F", "-q", "-O", "-L"},
    # Data area (installer._configure_data_area): filesystems on a BLANK new
    # partition/LV only; lvm2 for the optional PV/VG/LV layout.
    "mkfs.btrfs": {"-L"},
    "mkfs.xfs": {"-L"},
    "pvcreate": {"-y"},
    "vgcreate": {"-s"},  # non-empty so unknown options are refused
    "vgchange": {"-ay"},
    # The only wipe path is the identity-checked temporary swap span, before
    # the guarded installer benchmark runner and again before swap restoration.
    "wipefs": {"-a"},
    "iobench-install-runner": set(),
    "lvcreate": {"-y", "-n", "-L", "-l"},  # -L NG fixed, -l N extents, -l 100%FREE for the "*" LV
    "lvs": {"--noheadings", "-o"},
    "vgs": {"--noheadings", "-o"},
    "pvs": {"--noheadings", "-o"},
    "mkswap": {"-L"},
    "modprobe": {"zstd"},
    "mount": {"-t", "-o"},
    "partx": {"-a", "-d", "-u", "--nr"},
    "pip3": {"install"},
    "resize2fs": {"-P"},
    "sfdisk": {"--dump", "--force", "--no-reread", "--no-tell-kernel", "-N"},
    "sh": {"-c"},
    "sshd": {"-T"},
    "swapon": {"-p", "--show=NAME,TYPE,SIZE,PRIO", "--noheadings"},
    "swapoff": {"-a"},
    "sync": set(),
    "sysctl": {"-n"},
    "systemctl": {
        "daemon-reload",
        "disable",
        "enable",
        "reboot",
        "restart",
        "show",
        "start",
    },
    "systemd-detect-virt": set(),
    # THP/KSM tmpfiles.d entries are applied immediately with --create --boot
    # (`w!` lines are skipped without --boot).
    "systemd-tmpfiles": {"--create", "--boot"},
    # Used only to schedule the delayed, detached stage1->stage2 reboot
    # (see installer.py's _reboot()) -- "--" is required so systemd-run's
    # own option parsing doesn't try to interpret the target command as
    # more systemd-run flags.
    "systemd-run": {"--on-active", "--"},
    "tee": {"-a"},
    "udevadm": {"settle", "trigger"},
    "umount": {"-v"},  # non-empty: any other option (-f, -l) is refused
    # LT-UPG: the single install-time upgrade run (lock wait comes from apt config).
    "unattended-upgrade": {"-v"},
    "update-grub": set(),
    "update-initramfs": {"-u", "-k"},
    "wget": {"-q"},
    "xfs_growfs": {"/"},
    # Internal rollback-layer calls. `env` is special-cased below so it can
    # clear only DR_STATE and exec only dr-state; it is never a general
    # allowlist bypass.
    "env": {"-u"},
}


@dataclass(frozen=True)
class PlannedAction:
    argv: tuple[str, ...]
    description: str
    dangerous: bool = False


class HostActions:
    """All privileged operations pass through one auditable execution point."""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.planned: list[PlannedAction] = []
        self.dry_run_writes: dict[str, str] = {}
        self.dry_run_removals: list[str] = []

    @staticmethod
    def _validate(argv: list[str], allow_shell: bool = False) -> None:
        if not argv or any(not isinstance(value, str) or not value for value in argv):
            raise ActionError("command must be a non-empty list of non-empty strings")
        executable = Path(argv[0])
        if not executable.is_absolute():
            raise ActionError(f"commands must use an absolute executable path: {argv[0]}")
        command = executable.name
        if command not in _SAFE_COMMANDS:
            raise ActionError(f"executable is not on the action allowlist: {command}")
        allowed = _SAFE_COMMANDS[command]
        if command == "cloud-init":
            if tuple(argv[1:]) not in _CLOUD_INIT_CLEAN_ARGV:
                raise ActionError(
                    "cloud-init invocation is not allowlisted: "
                    f"{argv[1:]!r}"
                )
        elif command == "iobench-install-runner":
            expected = str(Path(__file__).resolve().parents[1] / "tools" / "iobench-install-runner")
            if argv[0] != expected or len(argv) != 13:
                raise ActionError("iobench installer invocation is not the fixed planned-partition command")
            if argv[1] != "--profile" or argv[2] not in _IOBENCH_PROFILES:
                raise ActionError("iobench installer profile is not one of the released rungs")
            if argv[3] != "--target" or not re.fullmatch(r"/dev/[A-Za-z0-9._/-]+", argv[4]):
                raise ActionError("iobench installer target is not a block-device path")
            if argv[5] != "--expect-size" or not re.fullmatch(r"[1-9][0-9]*", argv[6]):
                raise ActionError("iobench installer size is invalid")
            if argv[7] != "--expect-partuuid" or not re.fullmatch(r"[0-9A-Fa-f-]{36}", argv[8]):
                raise ActionError("iobench installer PARTUUID is invalid")
            for value, flag in ((argv[10], "--state-dir"), (argv[12], "--output")):
                if not Path(value).is_absolute() or ".." in Path(value).parts:
                    raise ActionError(f"iobench installer {flag} path is invalid")
            if (argv[9], argv[11]) != ("--state-dir", "--output"):
                raise ActionError("iobench installer paths are not the fixed state/output pair")
            # The installer builds exactly `<state_dir>/iobench/<rung>` and
            # `<state_dir>/io-benchmark.json`. Anything wider would let a caller
            # bug have the runner, running as root, atomically replace an
            # arbitrary file (its own is_symlink check does not stop that).
            state_dir = Path(argv[10])
            if state_dir.name != argv[2]:
                raise ActionError("iobench installer state directory is not the rung's own directory")
            if argv[12] != str(state_dir.parent.parent / "io-benchmark.json"):
                raise ActionError("iobench installer output is not the install's io-benchmark.json")
        elif command == "btrfs":
            filesystem_show = (
                len(argv) == 5
                and argv[1:4] == ["filesystem", "show", "--raw"]
                and argv[4].startswith("/dev/")
            )
            # `max` grows the root filesystem to its (already enlarged)
            # partition, and `/` is the one mount point the installer owns.
            filesystem_resize = (
                len(argv) == 5
                and argv[1:4] == ["filesystem", "resize", "max"]
                and argv[4] == "/"
            )
            subvolume_show_or_create = (
                len(argv) == 4
                and argv[1:3] in (["subvolume", "show"], ["subvolume", "create"])
                and re.fullmatch(r"/\.top/@[A-Za-z0-9_.+-]{1,48}", argv[3])
            )
            if not (filesystem_show or filesystem_resize or subvolume_show_or_create):
                raise ActionError(f"btrfs invocation is not allowlisted: {argv[1:]!r}")
        elif command == "chattr":
            if (
                len(argv) != 3
                or argv[1] != "+C"
                or not re.fullmatch(r"/\.top/@[A-Za-z0-9_.+-]{1,48}", argv[2])
            ):
                raise ActionError(f"chattr invocation is not allowlisted: {argv[1:]!r}")
        elif command == "find":
            if (
                len(argv) != 8
                or argv[2:] != ["-mindepth", "1", "-maxdepth", "1", "-print", "-quit"]
                or re.fullmatch(r"/\.top/@[A-Za-z0-9_.+-]{1,48}", argv[1]) is None
            ):
                raise ActionError(f"find invocation is not allowlisted: {argv[1:]!r}")
        elif command == "env":
            if not (
                len(argv) >= 5
                and argv[1:4] == ["-u", "DR_STATE", "/usr/local/sbin/dr-state"]
                and argv[4:] in (
                    ["list"],
                    ["snapshot", "--reason", "host-setup"],
                )
            ):
                raise ActionError(f"env invocation is not allowlisted: {argv[1:]!r}")
        elif allowed:
            if command == "apt-get":
                args = argv[1:]
                for index, arg in enumerate(args):
                    if arg == "-o":
                        value = args[index + 1] if index + 1 < len(args) else ""
                        if not _APT_LOCK_TIMEOUT_RE.fullmatch(value):
                            raise ActionError(f"apt-get -o value is not allowlisted: {value!r}")
                    elif arg.startswith("-o") or arg.startswith("--option"):
                        raise ActionError(f"apt-get option form is not allowlisted: {arg!r}")
            if command in {"apt-get", "git", "systemctl"}:
                if not any(arg in allowed for arg in argv[1:]):
                    raise ActionError(f"{command} operation is not allowlisted")
            elif not all(arg in allowed for arg in argv[1:] if arg.startswith("-")):
                unexpected = [arg for arg in argv[1:] if arg.startswith("-") and arg not in allowed]
                if unexpected:
                    raise ActionError(f"{command} option(s) are not allowlisted: {unexpected}")
        if command == "dd":
            bad = [arg for arg in argv[1:] if not _DD_OPERAND_RE.fullmatch(arg)]
            if bad:
                raise ActionError(f"dd operand(s) are not allowlisted: {bad}")
        if not allow_shell and command in {"bash", "sh"}:
            raise ActionError("shell commands are only accepted through write_file templates")

    def run(
        self,
        argv: list[str],
        description: str = "",
        dangerous: bool = False,
        input: str | None = None,
        timeout: float | None = None,
        merge_stderr: bool = True,
    ) -> str | None:
        self._validate(list(argv))
        planned = PlannedAction(tuple(argv), description or shlex.join(argv), dangerous)
        self.planned.append(planned)
        if self.dry_run:
            return None
        if timeout is None:
            # apt-get never prompts (dpkg conffile / debconf / needrestart).
            extra = {"env": {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}} if Path(argv[0]).name in {"apt-get", "unattended-upgrade"} else {}
            result = subprocess.run(
                argv,
                **extra,
                check=False,
                text=True,
                input=input,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
            )
            returncode, stdout = result.returncode, result.stdout
            stderr = "" if merge_stderr else (result.stderr or "")
        else:
            returncode, stdout, stderr = self._run_bounded(
                argv,
                input,
                timeout,
                planned.description,
                merge_stderr=merge_stderr,
            )
        if returncode != 0:
            raise ActionError(
                f"action failed ({returncode}): {planned.description}\n{stdout}{stderr}"
            )
        return stdout

    @staticmethod
    def _run_bounded(
        argv: list[str],
        input: str | None,
        timeout: float,
        description: str,
        term_grace: float | None = None,
        reap_wait: float | None = None,
        merge_stderr: bool = True,
    ) -> tuple[int, str, str]:
        """Run ``argv`` in its own session with a hard time limit.

        Deliberately NOT subprocess.run(timeout=): its post-kill wait() blocks
        forever on an uninterruptible (D-state) child. On expiry the whole
        process GROUP gets SIGTERM, then SIGKILL after a grace period (so an
        orphaned grandchild such as fio dies too); a child still not reaped
        afterwards raises ActionUnreapable.
        """
        term_grace = TERM_GRACE_SECONDS if term_grace is None else term_grace
        reap_wait = KILL_REAP_SECONDS if reap_wait is None else reap_wait
        proc = subprocess.Popen(
            argv,
            text=True,
            stdin=subprocess.PIPE if input is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
            start_new_session=True,
        )
        try:
            # communicate() (not a bare wait()) so a chatty child cannot fill the pipe.
            stdout, stderr = proc.communicate(input, timeout=timeout)
            return proc.returncode, stdout or "", stderr or ""
        except subprocess.TimeoutExpired:
            pass
        for sig, wait_for in ((signal.SIGTERM, term_grace), (signal.SIGKILL, reap_wait)):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=wait_for)
            except subprocess.TimeoutExpired:
                continue
            try:  # straggling grandchildren that outlived the leader (same group)
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            for stream in (proc.stdout, proc.stdin):
                try:
                    if stream:
                        stream.close()
                except OSError:
                    pass
            raise ActionTimeout(f"action timed out after {timeout:g}s and was killed: {description}")
        raise ActionUnreapable(
            f"action timed out after {timeout:g}s and the child (pid {proc.pid}) could not be reaped "
            f"after SIGKILL: {description}"
        )

    def read(self, argv: list[str]) -> str:
        output = self.run(argv, dangerous=False)
        return output or ""

    def write_file(self, path: str, content: str, mode: int = 0o644) -> None:
        target = PurePosixPath(path)
        if not path.startswith("/") or ".." in target.parts:
            raise ActionError(f"output path must be absolute and normalized: {path}")
        self.planned.append(PlannedAction(("/usr/bin/tee", path), f"write {path}", True))
        if self.dry_run:
            self.dry_run_writes[path] = content
            return
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=destination.parent, prefix=f".{destination.name}.", delete=False
            ) as handle:
                temporary_name = handle.name
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary_name, mode)
            os.replace(temporary_name, destination)
        except BaseException:
            if temporary_name:
                try:
                    os.unlink(temporary_name)
                except FileNotFoundError:
                    pass
            raise

    def remove_file(self, path: str) -> None:
        """Delete one file (missing is fine); recorded in dry-run."""
        target = PurePosixPath(path)
        if not path.startswith("/") or ".." in target.parts:
            raise ActionError(f"path must be absolute and normalized: {path}")
        self.planned.append(PlannedAction(("/usr/bin/rm", "-f", path), f"remove {path}", True))
        if self.dry_run:
            self.dry_run_removals.append(path)
            return
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass

    def mkdir(self, path: str) -> None:
        self.planned.append(PlannedAction(("/usr/bin/mkdir", "-p", path), f"create directory {path}", True))
        if not self.dry_run:
            Path(path).mkdir(parents=True, exist_ok=True)

    def copy_file(self, source: str, destination: str, mode: int = 0o644) -> None:
        content = Path(source).read_text(encoding="utf-8")
        self.write_file(destination, content, mode)

    def read_file(self, path: str) -> str:
        """Read one absolute normalized host file."""
        target = PurePosixPath(path)
        if not path.startswith("/") or ".." in target.parts:
            raise ActionError(f"path must be absolute and normalized: {path}")
        return Path(path).read_text(encoding="utf-8")

    def exists(self, path: str) -> bool:
        return Path(path).exists()

    def list_files(self, path: str) -> list[str]:
        """The file names directly under one absolute directory."""
        target = PurePosixPath(path)
        if not path.startswith("/") or ".." in target.parts:
            raise ActionError(f"directory path must be absolute and normalized: {path}")
        return sorted(entry.name for entry in Path(path).iterdir() if entry.is_file())

    def which(self, executable: str) -> bool:
        return shutil.which(executable) is not None
