"""Raw base images cloned by reflink, and `disk promote`.

No Docker, no QEMU, no btrfs: every host command goes through the injectable
`vm_lab.docker_run`, which these tests replace by a recorder. `cp` is a fake
that copies bytes (or fails the way a cross-device reflink does); the guest
script is run only against fake `qemu-system-x86_64` and `qemu-img` programs.
"""

from __future__ import annotations

import dataclasses
import errno
import hashlib
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from vm_lab import core as vm_lab
from vm_lab import GENERIC_PROFILE, PortForward, RunnerError

QCOW2_BYTES = b"QFI\xfb" + b"\x00" * 60
RAW_BYTES = b"\xeb\x63\x90 raw disk image " + b"\x01" * 100
CROSS_DEVICE = "cp: failed to clone '/b/base.raw' from '/s/disk.raw': Invalid cross-device link"


def non_identity_state_entries(state: Path) -> list[str]:
    return sorted(path.name for path in state.iterdir() if path.name != vm_lab.STATE_IDENTITY_FILENAME)


# --- a fake host ------------------------------------------------------------------------


class FakeHost:
    """Replaces `vm_lab.docker_run`: records every argv and answers `cp`, `docker ps` and `docker run`."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        # One entry per `cp` call, consumed in order; the last one repeats. Each is None (copy the
        # bytes, like a working reflink) or (stderr, leaves_partial_file).
        # "short" is a cp that reports success but leaves a truncated file.
        self.cp_plan: list[tuple[str, bool] | str | None] = [None]
        self.running: dict[str, dict] = {}  # container id -> inspect item
        self.cp_umasks: list[int] = []  # the process umask at each cp call

    def cp_calls(self) -> list[list[str]]:
        return [call for call in self.calls if call[0] == "cp"]

    def docker_run_calls(self) -> list[list[str]]:
        return [call for call in self.calls if call[:2] == ["docker", "run"]]

    def __call__(self, argv, **_kwargs):
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "cp":
            during = os.umask(0o077)  # read the umask in force while cp runs, then put it back
            os.umask(during)
            self.cp_umasks.append(during)
            index = min(len(self.cp_calls()) - 1, len(self.cp_plan) - 1)
            plan = self.cp_plan[index]
            source, destination = Path(argv[-2]), Path(argv[-1])
            if plan is None:
                shutil.copyfile(source, destination)
                os.chmod(destination, source.stat().st_mode & 0o777)  # cp keeps the source's mode
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if plan == "short":
                destination.write_bytes(b"short")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if plan == "interrupt":
                destination.write_bytes(b"half a copy")
                raise KeyboardInterrupt
            if plan == "interrupt-after-success":
                shutil.copyfile(source, destination)
                raise KeyboardInterrupt
            stderr, partial = plan
            if partial:
                destination.write_bytes(b"partial")
            return SimpleNamespace(returncode=1, stdout="", stderr=stderr)
        if argv[0] == "zstd":
            source = Path(argv[argv.index("--") + 1])
            destination = Path(argv[argv.index("-o") + 1])
            shutil.copyfile(source, destination)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if argv[:2] == ["docker", "run"]:
            raise RunnerError("stop after capturing the run argv")
        if argv[:2] == ["docker", "inspect"]:
            name = argv[argv.index("--type") + 2]
            return SimpleNamespace(
                returncode=1,
                stdout="",
                stderr=f"Error response from daemon: No such object: {name}",
            )
        if argv[:3] == ["docker", "ps", "-q"]:
            wanted = argv[argv.index("--filter") + 1] if "--filter" in argv else ""
            ids = [cid for cid, item in self.running.items() if wanted in item["_ps_filters"]]
            return SimpleNamespace(returncode=0, stdout="\n".join(ids), stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class FakeQMPServer:
    """One-shot real Unix-socket QMP peer used to prove the directory descriptor is held."""

    def __init__(self, socket_path: Path, qmp_state: str) -> None:
        self.socket_path = socket_path
        self.qmp_state = qmp_state
        self.commands: list[str] = []
        self.errors: list[BaseException] = []
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(socket_path))
        self.listener.listen(1)
        self.listener.settimeout(2)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        try:
            connection, _ = self.listener.accept()
            with connection:
                connection.settimeout(2)
                stream = connection.makefile("rwb", buffering=0)
                stream.write(b'{"QMP":{}}\r\n')
                capabilities = json.loads(stream.readline())
                self.commands.append(capabilities["execute"])
                assert capabilities == {"execute": "qmp_capabilities"}
                stream.write(b'{"return":{}}\r\n')
                request = json.loads(stream.readline())
                self.commands.append(request["execute"])
                stream.write(
                    (json.dumps({"return": {"status": self.qmp_state}}) + "\r\n").encode()
                )
        except BaseException as exc:
            if not isinstance(exc, (socket.timeout, OSError)):
                self.errors.append(exc)

    def close(self) -> None:
        self.listener.close()
        self.thread.join(timeout=3)
        assert not self.thread.is_alive(), f"fake QMP peer at {self.socket_path} did not stop"
        assert self.errors == []


@pytest.fixture
def host(monkeypatch) -> FakeHost:
    fake = FakeHost()
    monkeypatch.setattr(vm_lab, "docker_run", fake)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda cid: fake.running[cid])
    return fake


LEVELS = [{
    "path": "/x", "cpu_max": 5.0, "memory_high": 5 * 1024**3, "memory_max": 8 * 1024**3,
    "memory_current": 1024**3, "memory_psi_some_avg10": 0.0, "memory_psi_full_avg10": 0.0,
}]


class StartRig:
    def __init__(self, root: Path, host: FakeHost) -> None:
        self.root = root
        self.host = host
        self.state = root / "state"
        self.state.mkdir()
        for name, content in (("c.fd", b"c"), ("v.fd", b"v")):
            (root / name).write_bytes(content)

    def base(self, name: str, content: bytes, mode: int = 0o444) -> Path:
        path = self.root / name
        if path.exists():
            path.chmod(0o644)
        path.write_bytes(content)
        path.chmod(mode)
        return path

    def argv(self, base: Path, *extra: str) -> list[str]:
        return [
            "start", "--name", "deb1", "--base-disk", str(base),
            "--ovmf-code", str(self.root / "c.fd"), "--ovmf-vars", str(self.root / "v.fd"),
            "--state-dir", str(self.state), "--image", "img:1",
            "--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22", "--display-device", "std",
            *extra,
        ]

    def start(self, base: Path, *extra: str) -> int:
        return vm_lab.main(GENERIC_PROFILE, self.argv(base, *extra))


@pytest.fixture
def rig(monkeypatch, tmp_path, host) -> StartRig:
    root = tmp_path.resolve()
    mounts = [{"Destination": str(root), "Source": "/host" + str(root), "RW": True}]
    monkeypatch.setattr(vm_lab, "inspect_network", lambda name: (name, "bridge"))
    monkeypatch.setattr(vm_lab, "image_id", lambda _name: "sha256:img")
    monkeypatch.setattr(vm_lab, "inspect_current_container", lambda: ("cid", {"Mounts": mounts}))
    monkeypatch.setattr(vm_lab, "cgroup_preflight", lambda *_a, **_k: ("insp", LEVELS, "/cg"))
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: root / "admission.lock")
    monkeypatch.setenv("CGROUP_PARENT_DEV_BACKGROUND", "dev-background.slice")
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", "net")
    return StartRig(root, host)


def fixed_size_profile():
    return dataclasses.replace(
        GENERIC_PROFILE,
        sizing_from_cli=False,
        guest_memory_mib=1024,
        cpus=1,
        forwards=(PortForward(name="ssh", host_port=2222, guest_port=22),),
        display_device=None,
    )


# --- base format detection ---------------------------------------------------------------


def test_auto_reads_the_magic_and_an_explicit_format_overrides_it(tmp_path):
    qcow2 = tmp_path / "a.img"
    raw = tmp_path / "b.img"
    qcow2.write_bytes(QCOW2_BYTES)
    raw.write_bytes(RAW_BYTES)
    detect = lambda path, requested: vm_lab.select_disk_format(GENERIC_PROFILE, path, requested)  # noqa: E731
    assert detect(qcow2, None) == "qcow2" and detect(qcow2, "auto") == "qcow2"
    assert detect(raw, None) == "raw" and detect(raw, "auto") == "raw"
    assert detect(qcow2, "qcow2") == "qcow2"
    assert detect(raw, "raw") == "raw"
    # An explicit raw is taken as stated, even for a file that happens to carry the qcow2 magic.
    assert detect(qcow2, "raw") == "raw"
    (tmp_path / "short.img").write_bytes(b"QF")
    assert detect(tmp_path / "short.img", "auto") == "raw"


def test_explicit_qcow2_that_does_not_match_the_magic_is_an_error(tmp_path):
    raw = tmp_path / "b.img"
    raw.write_bytes(RAW_BYTES)
    with pytest.raises(RunnerError, match="--base-format qcow2 given but .*qcow2 magic"):
        vm_lab.select_disk_format(GENERIC_PROFILE, raw, "qcow2")


def test_a_fixed_size_profile_keeps_qcow2_by_default_without_opening_the_file(tmp_path):
    fixed = fixed_size_profile()
    missing = tmp_path / "does-not-exist"
    assert vm_lab.select_disk_format(fixed, missing, None) == "qcow2"
    raw = tmp_path / "b.img"
    raw.write_bytes(RAW_BYTES)
    assert vm_lab.select_disk_format(fixed, raw, None) == "qcow2"
    assert vm_lab.select_disk_format(fixed, raw, "raw") == "raw"
    assert vm_lab.select_disk_format(fixed, raw, "auto") == "raw"


# --- raw start ---------------------------------------------------------------------------


def test_raw_start_clones_with_exact_cp_argv_and_boots_the_clone(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    # The copy goes to a temporary name and is renamed onto disk.raw only when whole.
    assert host.cp_calls() == [["cp", "--reflink=always", "--", str(base), str(rig.state / ".disk.raw.partial")]]
    assert ".disk.raw.partial" not in {path.name for path in rig.state.iterdir()}
    assert (rig.state / "disk.raw").read_bytes() == RAW_BYTES
    # The base is read-only (0444); the run disk must be writable by the guest's user.
    assert (rig.state / "disk.raw").stat().st_mode & 0o777 == 0o600

    [run] = host.docker_run_calls()
    script = run[-1]
    assert "-drive file=/state/disk.raw,if=virtio,format=raw,cache=unsafe \\\n" in script
    assert "disk-overlay" not in script
    assert "-b /base" not in script and "qemu-img create -q -f qcow2 -F qcow2" not in script
    joined = "\n".join(run[:-1])
    assert "/base/" not in joined and str(base) not in joined and "/host" + str(base) not in joined
    assert [item for item in run if item.startswith("type=bind")] == [
        f"type=bind,src=/host{rig.root}/state,dst=/state"
    ]

    manifest = json.loads((rig.state / "runner.json").read_text())
    assert manifest["disk_format"] == "raw"
    assert manifest["base_disk"] == str(base)
    assert manifest["base_size"] == len(RAW_BYTES)
    assert "base_identity" not in manifest


def test_raw_start_prints_the_reflink_line_and_no_full_copy_line(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base)
    out = capsys.readouterr().out
    assert f"[disk] reflink clone of {base}" in out
    assert "full copy" not in out
    assert "the raw base is not mounted" in out


def test_qcow2_start_is_unchanged_mounts_the_base_and_never_calls_cp(rig, host, capsys):
    base = rig.base("base.qcow2", QCOW2_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    assert host.cp_calls() == []
    assert not (rig.state / "disk.raw").exists()
    [run] = host.docker_run_calls()
    assert f"type=bind,src=/host{base},dst=/base/disk.qcow2,readonly" in run
    profile = vm_lab.resolve_profile(
        GENERIC_PROFILE, vm_lab.build_parser(GENERIC_PROFILE).parse_args(rig.argv(base)[:]),
    )
    assert run[-1] == vm_lab.host_command_script(profile)
    assert run[-1] == vm_lab.host_command_script(profile, "qcow2")
    assert "qemu-img create -q -f qcow2 -F qcow2 -b /base/disk.qcow2 /state/disk-overlay.qcow2" in run[-1]
    assert "-drive file=/state/disk-overlay.qcow2,if=virtio,format=qcow2,cache=unsafe \\\n" in run[-1]
    assert "disk.raw" not in run[-1]
    manifest = json.loads((rig.state / "runner.json").read_text())
    assert manifest["disk_format"] == "qcow2" and "base_identity" in manifest and "base_size" not in manifest


def test_explicit_base_format_overrides_auto_in_a_real_start(rig, host, capsys):
    qcow2_named_raw = rig.base("odd.qcow2", QCOW2_BYTES)
    assert rig.start(qcow2_named_raw, "--base-format", "raw") == 1
    assert [call[:2] for call in host.cp_calls()] == [["cp", "--reflink=always"]]
    capsys.readouterr()


def test_explicit_qcow2_with_a_raw_base_fails_before_anything_is_written(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base, "--base-format", "qcow2") == 1
    assert "qcow2 magic" in capsys.readouterr().err
    assert host.calls == []
    assert list(rig.state.iterdir()) == []


def test_a_raw_base_that_is_a_symlink_is_refused(rig, host, capsys):
    real = rig.base("real.raw", RAW_BYTES)
    link = rig.root / "link.raw"
    link.symlink_to(real)
    assert rig.start(link) == 1
    assert "must not be a symlink" in capsys.readouterr().err
    assert host.cp_calls() == [] and list(rig.state.iterdir()) == []


def test_host_wide_publish_prints_a_warning_and_reaches_docker_argv(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base, "--publish", "fwd1:22022", "--publish-host-wide") == 1
    captured = capsys.readouterr()
    assert "[publish] WARNING: host-wide binding" in captured.out
    [docker_run] = host.docker_run_calls()
    values = [docker_run[index + 1] for index, item in enumerate(docker_run) if item == "--publish"]
    assert values == ["0.0.0.0:22022:2222"]


def test_publish_refuses_a_host_port_used_by_a_running_managed_guest(rig, host, capsys):
    other = rig.root / "other-state"
    other.mkdir()
    running_guest_on(host, other)
    [item] = host.running.values()
    item["HostConfig"] = {
        "PortBindings": {
            "2222/tcp": [{"HostIp": "127.0.0.1", "HostPort": "22022"}],
        },
    }
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base, "--publish", "fwd1:22022") == 1
    err = capsys.readouterr().err
    assert "published host port 22022 for the vm-lab profile conflicts with running guest deb1" in err
    assert host.cp_calls() == [] and host.docker_run_calls() == []


# --- clone failure -----------------------------------------------------------------------


def test_clone_failure_is_one_loud_line_removes_the_partial_and_starts_nothing(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    host.cp_plan = [(CROSS_DEVICE, True)]
    assert rig.start(base) == 1
    captured = capsys.readouterr()
    lines = [line for line in captured.err.splitlines() if line.strip()]
    assert lines == [
        f"vm_lab.py: cannot reflink {base} into {rig.state}: {CROSS_DEVICE}; base image and state "
        'directory must be on one btrfs filesystem (see AGENTS.md "Directory conventions and VM files"); '
        "pass --allow-full-copy to copy the whole file instead"
    ]
    assert not (rig.state / "disk.raw").exists()
    # A retry on the same directory is still a first start; only its durable nonce remains.
    assert non_identity_state_entries(rig.state) == []
    assert host.docker_run_calls() == []
    assert len(host.cp_calls()) == 1


def test_allow_full_copy_retries_with_reflink_auto_and_says_so(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    host.cp_plan = [(CROSS_DEVICE, True), None]
    assert rig.start(base, "--allow-full-copy") == 1
    out = capsys.readouterr().out
    assert host.cp_calls() == [
        ["cp", "--reflink=always", "--", str(base), str(rig.state / ".disk.raw.partial")],
        ["cp", "--reflink=auto", "--", str(base), str(rig.state / ".disk.raw.partial")],
    ]
    assert f"[disk] full copy of {base} (no reflink possible)" in out
    assert "reflink clone of" not in out
    assert (rig.state / "disk.raw").read_bytes() == RAW_BYTES
    assert len(host.docker_run_calls()) == 1


def test_allow_full_copy_does_not_copy_fully_when_the_reflink_works(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base, "--allow-full-copy")
    out = capsys.readouterr().out
    assert [call[1] for call in host.cp_calls()] == ["--reflink=always"]
    assert "[disk] reflink clone of" in out and "full copy" not in out


def test_a_failing_full_copy_is_also_an_error_without_a_partial_file(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    host.cp_plan = [(CROSS_DEVICE, True), ("cp: error writing: No space left on device", True)]
    assert rig.start(base, "--allow-full-copy") == 1
    err = capsys.readouterr().err
    assert "cannot copy" in err and "No space left on device" in err
    assert non_identity_state_entries(rig.state) == [] and host.docker_run_calls() == []


def test_cp_that_succeeds_but_leaves_a_wrong_sized_file_is_an_error(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    host.cp_plan = ["short"]
    assert rig.start(base) == 1
    assert f"is not a {len(RAW_BYTES)}-byte copy" in capsys.readouterr().err
    assert non_identity_state_entries(rig.state) == [] and host.docker_run_calls() == []


# --- resume ------------------------------------------------------------------------------


def test_first_start_creates_a_private_v1_nonce_and_labels_with_its_v2_identity(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    identity_path = rig.state / vm_lab.STATE_IDENTITY_FILENAME
    record = json.loads(identity_path.read_text())
    assert record["format"] == "vm-lab-state-identity-v1"
    assert identity_path.stat().st_mode & 0o777 == 0o600
    identity = vm_lab.state_identity(rig.state)
    assert identity.startswith("v2:")
    [run] = host.docker_run_calls()
    assert f"{GENERIC_PROFILE.state_label}={identity}" in run


def test_state_identity_publication_enforces_exact_0600_under_a_restrictive_umask(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    previous = os.umask(0o777)
    try:
        identity = vm_lab.initialize_state_identity(state)
    finally:
        os.umask(previous)
    identity_path = state / vm_lab.STATE_IDENTITY_FILENAME
    assert identity.startswith("v2:")
    assert stat.S_IMODE(identity_path.stat().st_mode) == 0o600


def test_resume_without_a_versioned_identity_names_the_explicit_migration(
    rig, host, capsys
):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    (rig.state / vm_lab.STATE_IDENTITY_FILENAME).unlink()
    capsys.readouterr()
    assert rig.start(base, "--resume") == 1
    err = capsys.readouterr().err
    assert "has no versioned identity file" in err
    assert "--resume --adopt-unversioned-state" in err
    assert len(host.docker_run_calls()) == 1


def test_explicit_adoption_creates_a_new_nonce_and_never_reuses_the_old_label(
    rig, host, capsys
):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    old_identity = vm_lab.state_identity(rig.state)
    (rig.state / vm_lab.STATE_IDENTITY_FILENAME).unlink()
    capsys.readouterr()
    assert rig.start(base, "--resume", "--adopt-unversioned-state") == 1
    new_identity = vm_lab.state_identity(rig.state)
    assert new_identity.startswith("v2:") and new_identity != old_identity
    resume_run = host.docker_run_calls()[-1]
    assert f"{GENERIC_PROFILE.state_label}={new_identity}" in resume_run
    assert f"{GENERIC_PROFILE.state_label}={old_identity}" not in resume_run


def test_adoption_refuses_before_creating_a_nonce_while_the_old_container_exists(
    rig, host, capsys, monkeypatch
):
    base = rig.base("base.raw", RAW_BYTES)
    old_guest = {
        "Config": {"Labels": {
            GENERIC_PROFILE.vm_label: GENERIC_PROFILE.label_value,
            GENERIC_PROFILE.state_label: hashlib.sha256(str(rig.state.resolve()).encode()).hexdigest(),
        }},
        "State": {"Running": False, "Status": "exited"},
    }
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: old_guest)
    monkeypatch.setattr(
        vm_lab,
        "docker_run",
        lambda argv, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr="")
        if argv[:2] == ["docker", "inspect"]
        else host(argv),
    )
    assert rig.start(base, "--resume", "--adopt-unversioned-state") == 1
    err = capsys.readouterr().err
    assert "cannot adopt state identity while managed container 'deb1' still exists" in err
    assert "remove the stopped container with `destroy`" in err
    assert not (rig.state / vm_lab.STATE_IDENTITY_FILENAME).exists()
    assert host.docker_run_calls() == []


def test_adoption_raises_on_an_indeterminate_inspect_without_nonce_or_guest(
    rig, host, capsys, monkeypatch
):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    identity_path = rig.state / vm_lab.STATE_IDENTITY_FILENAME
    identity_path.unlink()
    host.calls.clear()
    daemon_error = (
        "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
        "Is the docker daemon running?"
    )

    def unreachable_inspect(argv, **_kwargs):
        if argv[:2] == ["docker", "inspect"]:
            return SimpleNamespace(returncode=1, stdout="", stderr=daemon_error)
        return host(argv)

    monkeypatch.setattr(vm_lab, "docker_run", unreachable_inspect)
    args = vm_lab.build_parser(GENERIC_PROFILE).parse_args(
        rig.argv(base, "--resume", "--adopt-unversioned-state")
    )
    profile = vm_lab.resolve_profile(GENERIC_PROFILE, args)
    with pytest.raises(
        RunnerError, match="cannot determine whether Docker container 'deb1' exists"
    ) as raised:
        vm_lab._cmd_start(profile, args)
    assert daemon_error in str(raised.value)
    assert not identity_path.exists()
    assert host.docker_run_calls() == []


@pytest.mark.parametrize(
    "daemon_error",
    [
        (
            "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
            "Is the docker daemon running?"
        ),
        "Error response from daemon: permission denied",
    ],
)
def test_start_raises_on_indeterminate_presence_before_creating_identity(
    rig, host, capsys, monkeypatch, daemon_error
):
    base = rig.base("base.raw", RAW_BYTES)
    identity_path = rig.state / vm_lab.STATE_IDENTITY_FILENAME

    def denied_inspect(argv, **_kwargs):
        if argv[:2] == ["docker", "inspect"]:
            return SimpleNamespace(returncode=1, stdout="", stderr=daemon_error)
        return host(argv)

    monkeypatch.setattr(vm_lab, "docker_run", denied_inspect)
    args = vm_lab.build_parser(GENERIC_PROFILE).parse_args(rig.argv(base))
    profile = vm_lab.resolve_profile(GENERIC_PROFILE, args)
    with pytest.raises(
        RunnerError, match="cannot determine whether Docker container 'deb1' exists"
    ) as raised:
        vm_lab._cmd_start(profile, args)
    assert daemon_error in str(raised.value)
    assert not identity_path.exists()
    assert host.docker_run_calls() == []


def test_start_refuses_confirmed_presence_before_creating_identity(
    rig, host, capsys, monkeypatch
):
    base = rig.base("base.raw", RAW_BYTES)
    identity_path = rig.state / vm_lab.STATE_IDENTITY_FILENAME
    item = {
        "Config": {
            "Labels": {
                GENERIC_PROFILE.vm_label: GENERIC_PROFILE.label_value,
                GENERIC_PROFILE.state_label: "foreign-state",
            }
        },
        "State": {"Running": False, "Status": "exited"},
    }

    def existing_container_inspect(argv, **_kwargs):
        if argv[:2] == ["docker", "inspect"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps(item), stderr="")
        return host(argv)

    monkeypatch.setattr(vm_lab, "docker_run", existing_container_inspect)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: item)
    args = vm_lab.build_parser(GENERIC_PROFILE).parse_args(rig.argv(base))
    profile = vm_lab.resolve_profile(GENERIC_PROFILE, args)
    with pytest.raises(
        RunnerError, match="Docker container 'deb1' already exists"
    ) as raised:
        vm_lab._cmd_start(profile, args)
    assert "fresh start cannot create" in str(raised.value)
    assert not identity_path.exists()
    assert host.docker_run_calls() == []


@pytest.mark.parametrize(
    "message",
    [
        "error: no such object: deb1",
        "error: no such container: deb1",
        "Error: No such object: deb1",
        "Error response from daemon: No such container: deb1",
        "No such object: deb1",
    ],
)
def test_container_absence_accepts_exact_docker_forms_under_container_scope(
    monkeypatch, message
):
    calls = []

    def absent_inspect(argv, **_kwargs):
        calls.append(list(argv))
        return SimpleNamespace(returncode=1, stdout="[]", stderr=message)

    monkeypatch.setattr(vm_lab, "docker_run", absent_inspect)
    assert vm_lab._docker_container_absent("deb1") is True
    assert calls == [["docker", "inspect", "--type", "container", "deb1"]]


@pytest.mark.parametrize(
    "message",
    [
        (
            "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
            "Is the docker daemon running?"
        ),
        "Error response from daemon: permission denied",
        "error: no such object deb1",
        "error: no such object: other",
        "warning: error: no such object: deb1",
        "error: no such object: deb1\nerror: daemon timed out",
        "error: no such volume: deb1",
        "error: no such object: deb1 (gone)",
        "No such object",
        "error: no such object: DEB1",
    ],
)
def test_container_absence_rejects_other_error_shapes_under_container_scope(
    monkeypatch, message
):
    calls = []

    def indeterminate_inspect(argv, **_kwargs):
        calls.append(list(argv))
        return SimpleNamespace(returncode=1, stdout="[]", stderr=message)

    monkeypatch.setattr(vm_lab, "docker_run", indeterminate_inspect)
    with pytest.raises(
        RunnerError, match="cannot determine whether Docker container 'deb1' exists"
    ):
        vm_lab._docker_container_absent("deb1")
    assert calls == [["docker", "inspect", "--type", "container", "deb1"]]


def test_start_accepts_recorded_docker_29_absence_and_reaches_docker_run(
    rig, host, capsys, monkeypatch
):
    base = rig.base("base.raw", RAW_BYTES)

    def docker_29_inspect(argv, **kwargs):
        if argv[:2] == ["docker", "inspect"]:
            return SimpleNamespace(
                returncode=1,
                stdout="[]",
                stderr="error: no such object: deb1",
            )
        return host(argv, **kwargs)

    monkeypatch.setattr(vm_lab, "docker_run", docker_29_inspect)
    assert rig.start(base) == 1
    capsys.readouterr()
    assert len(host.docker_run_calls()) == 1


def test_an_image_with_the_same_name_does_not_make_a_container_present(
    rig, host, capsys, monkeypatch
):
    base = rig.base("base.raw", RAW_BYTES)
    image_item = {"Id": "sha256:" + "1" * 64, "Config": {"Labels": {}}}
    inspect_calls = []

    def image_only(argv, **kwargs):
        if argv[:2] == ["docker", "inspect"]:
            inspect_calls.append(list(argv))
            if argv[2:4] == ["--type", "container"]:
                return SimpleNamespace(
                    returncode=1,
                    stdout="[]",
                    stderr="error: no such object: deb1",
                )
            return SimpleNamespace(returncode=0, stdout=json.dumps(image_item), stderr="")
        return host(argv, **kwargs)

    monkeypatch.setattr(vm_lab, "docker_run", image_only)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: image_item)
    assert rig.start(base) == 1
    capsys.readouterr()
    assert len(host.docker_run_calls()) == 1
    assert inspect_calls
    assert all(
        call[:5] == ["docker", "inspect", "--type", "container", "deb1"]
        for call in inspect_calls
    )


def test_docker_inspect_scopes_ownership_reads_to_containers(monkeypatch):
    item = {"Id": "sha256:" + "2" * 64, "Config": {"Labels": {"owner": "image"}}}
    calls = []

    def raw_inspect(argv, **_kwargs):
        calls.append(list(argv))
        return SimpleNamespace(returncode=0, stdout=json.dumps(item), stderr="")

    monkeypatch.setattr(vm_lab, "docker_run", raw_inspect)
    assert vm_lab.docker_inspect("deb1") == item
    assert calls == [
        ["docker", "inspect", "--type", "container", "deb1", "--format", "{{json .}}"]
    ]


def test_adoption_flag_is_refused_without_resume(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base, "--adopt-unversioned-state") == 1
    assert "--adopt-unversioned-state is valid only with --resume" in capsys.readouterr().err
    assert host.calls == [] and list(rig.state.iterdir()) == []


def test_resume_reuses_the_disk_and_never_clones_again(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    disk = rig.state / "disk.raw"
    disk.write_bytes(b"guest wrote here")  # a resumed guest keeps its own changes
    assert rig.start(base, "--resume") == 1
    capsys.readouterr()
    assert len(host.cp_calls()) == 1
    assert disk.read_bytes() == b"guest wrote here"
    assert len(host.docker_run_calls()) == 2
    resume_run = host.docker_run_calls()[-1]
    assert "VM_MODE=resume" in resume_run


def test_start_records_whether_the_guest_was_started_with_serial_console(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base)
    assert json.loads((rig.state / "runner.json").read_text())["serial_console"] is False


def test_start_with_serial_console_records_true_and_resume_keeps_or_updates_it(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base, "--serial-console")
    path = rig.state / "runner.json"
    first = json.loads(path.read_text())
    assert first["serial_console"] is True
    rig.start(base, "--resume", "--serial-console")  # not an identity change
    assert json.loads(path.read_text()) == first
    rig.start(base, "--resume")  # this start no longer wires the serial socket: the record follows
    later = json.loads(path.read_text())
    assert later["serial_console"] is False
    assert {k: v for k, v in later.items() if k != "serial_console"} == {
        k: v for k, v in first.items() if k != "serial_console"
    }


def test_a_guest_without_the_record_resumes_and_gets_it_added(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base)
    path = rig.state / "runner.json"
    stored = json.loads(path.read_text())
    del stored["serial_console"]
    path.write_text(json.dumps(stored))
    rig.start(base, "--resume", "--serial-console")
    assert json.loads(path.read_text()) == {**stored, "serial_console": True}


def test_resume_with_a_different_format_is_an_error_naming_both(rig, host, capsys):
    raw_base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(raw_base) == 1
    capsys.readouterr()
    qcow2_base = rig.base("other.qcow2", QCOW2_BYTES)
    assert rig.start(qcow2_base, "--resume") == 1
    err = capsys.readouterr().err
    assert "resume disk format differs" in err and "uses a raw disk" in err and "asks for qcow2" in err
    assert len(host.docker_run_calls()) == 1


def test_resume_without_the_raw_disk_is_refused(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    (rig.state / "disk.raw").unlink()
    capsys.readouterr()
    assert rig.start(base, "--resume") == 1
    assert "--resume requires disk.raw, OVMF_CODE_4M.fd" in capsys.readouterr().err
    assert len(host.cp_calls()) == 1


def test_a_guest_recorded_before_raw_bases_existed_resumes_as_qcow2(tmp_path):
    base = tmp_path / "base.qcow2"
    code = tmp_path / "c.fd"
    variables = tmp_path / "v.fd"
    for path, content in ((base, QCOW2_BYTES), (code, b"c"), (variables, b"v")):
        path.write_bytes(content)
    profile = vm_lab.resolve_profile(
        GENERIC_PROFILE,
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(
            ["start", "--name", "g", "--base-disk", "b", "--ovmf-code", "c", "--ovmf-vars", "v",
             "--state-dir", "s", "--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22",
             "--display-device", "std"]
        ),
    )

    def manifest(disk_format: str) -> dict:
        return vm_lab.runner_manifest(
            profile, name="g", base_disk=base, firmware_code=code, firmware_vars=variables,
            image_id="sha256:i", network="n", cgroup_parent="s.slice", host_ports={"fwd1": 2222},
            disk_format=disk_format,
        )

    legacy = manifest("qcow2")
    del legacy["disk_format"]
    path = tmp_path / "runner.json"
    vm_lab.write_runner_manifest(path, legacy)
    vm_lab.check_runner_manifest(path, manifest("qcow2"))
    with pytest.raises(RunnerError, match="uses a qcow2 disk but this start asks for raw"):
        vm_lab.check_runner_manifest(path, manifest("raw"))
    assert manifest("raw")["base_size"] == len(QCOW2_BYTES)
    assert "base_identity" not in manifest("raw") and "base_identity" in manifest("qcow2")


# --- status ------------------------------------------------------------------------------


def test_state_identity_is_a_versioned_nonce_not_reusable_filesystem_coordinates(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    forced = SimpleNamespace(st_dev=41, st_ino=99)
    original_fstat = vm_lab.os.fstat

    def reusable_coordinates(fd: int):
        observed = original_fstat(fd)
        if stat.S_ISDIR(observed.st_mode):
            # Make both incarnations of this pathname report the same coordinate
            # pair. The filesystem allocator is not part of the witness.
            return SimpleNamespace(
                st_mode=stat.S_IFDIR,
                st_dev=forced.st_dev,
                st_ino=forced.st_ino,
            )
        return observed

    monkeypatch.setattr(vm_lab.os, "fstat", reusable_coordinates)
    nonce_values = iter(("1" * 64, "2" * 64))
    original_token_hex = vm_lab.secrets.token_hex

    def deterministic_token_hex(length: int) -> str:
        if length == 32:
            return next(nonce_values)
        return original_token_hex(length)

    monkeypatch.setattr(vm_lab.secrets, "token_hex", deterministic_token_hex)

    def old_coordinate_identity() -> str:
        payload = b"\0".join(
            (
                os.fsencode(str(state.resolve())),
                str(forced.st_dev).encode(),
                str(forced.st_ino).encode(),
            )
        )
        return hashlib.sha256(payload).hexdigest()

    first_old_identity = old_coordinate_identity()
    first_identity = vm_lab.initialize_state_identity(state)
    first_record = json.loads((state / vm_lab.STATE_IDENTITY_FILENAME).read_text())
    assert first_record["format"] == "vm-lab-state-identity-v1"
    assert vm_lab.STATE_IDENTITY_FORMAT == "vm-lab-state-identity-v1"
    assert first_identity.startswith("v2:")

    (state / vm_lab.STATE_IDENTITY_FILENAME).unlink()
    state.rmdir()
    state.mkdir()
    second_old_identity = old_coordinate_identity()
    second_identity = vm_lab.initialize_state_identity(state)
    second_record = json.loads((state / vm_lab.STATE_IDENTITY_FILENAME).read_text())
    assert second_record["format"] == "vm-lab-state-identity-v1"
    assert first_record["nonce"] == "1" * 64
    assert second_record["nonce"] == "2" * 64
    assert second_record["nonce"] != first_record["nonce"]
    assert second_identity != first_identity
    # The old coordinate formula had every input equal across these incarnations.
    assert first_old_identity == second_old_identity


def test_a_copied_nonce_file_reproduces_the_identity_and_remains_a_documented_residual(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    first_identity = vm_lab.initialize_state_identity(first)
    second_identity = vm_lab.initialize_state_identity(second)
    assert first_identity != second_identity
    shutil.copy2(first / vm_lab.STATE_IDENTITY_FILENAME, second / vm_lab.STATE_IDENTITY_FILENAME)
    assert vm_lab.state_identity(second) == first_identity


def test_state_label_classification_keeps_legacy_unversioned_labels_distinguishable():
    current = "v2:" + "a" * 64
    assert vm_lab.state_label_kind(current) == "versioned"
    # Both the original path-only digest and round 6's coordinate digest had
    # this shape, so validation refuses both as legacy/unversioned.
    assert vm_lab.state_label_kind("b" * 64) == "legacy"
    assert vm_lab.state_label_kind("V2:" + "a" * 64) == "invalid"
    assert vm_lab.state_label_kind(None) == "invalid"


def test_status_refuses_a_legacy_label_instead_of_accepting_or_misclassifying_it(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "state"
    state.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    legacy = hashlib.sha256(str(state.resolve()).encode()).hexdigest()
    guest = {
        "Config": {"Labels": {
            GENERIC_PROFILE.vm_label: GENERIC_PROFILE.label_value,
            GENERIC_PROFILE.state_label: legacy,
        }},
        "State": {"Running": True, "Status": "running"},
        "HostConfig": {},
    }
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    monkeypatch.setattr(
        vm_lab,
        "qmp_command",
        lambda *_args, **_kwargs: pytest.fail("legacy label reached QMP"),
    )
    code = vm_lab.main(
        GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(state)]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "legacy or unversioned state label" in captured.err
    assert "--adopt-unversioned-state" in captured.err


def test_status_keeps_the_qmp_probe_on_the_descriptor_directory_after_a_swap(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "state"
    foreign = tmp_path / "foreign"
    moved = tmp_path / "moved-state"
    state.mkdir()
    foreign.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    (foreign / vm_lab.QCOW2_OVERLAY_NAME).write_bytes(QCOW2_BYTES)
    guest = stopped_status_guest(state, running=True)
    vm_lab.initialize_state_identity(foreign, allow_existing_state=True)

    owned_qmp = FakeQMPServer(state / "qmp.sock", "OWNED-QMP")
    foreign_qmp = FakeQMPServer(foreign / "qmp.sock", "FOREIGN-QMP")
    original_qmp = vm_lab.qmp_command
    swapped = False

    def swap_then_qmp(path, command, *args, **kwargs):
        nonlocal swapped
        if not swapped:
            state.rename(moved)
            foreign.rename(state)
            swapped = True
        return original_qmp(path, command, *args, **kwargs)

    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    monkeypatch.setattr(vm_lab, "qmp_command", swap_then_qmp)
    try:
        code = vm_lab.main(
            GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(state)]
        )
    finally:
        owned_qmp.close()
        foreign_qmp.close()
    captured = capsys.readouterr()
    assert swapped
    assert code == 1
    assert captured.out == ""
    assert "state directory does not match container 'deb1'" in captured.err
    assert owned_qmp.commands == ["qmp_capabilities", "query-status"]
    assert foreign_qmp.commands == []
    assert "FOREIGN-QMP" not in captured.out + captured.err


def test_stopped_status_makes_zero_qmp_calls(tmp_path, capsys, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    guest = stopped_status_guest(state, running=False)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    monkeypatch.setattr(
        vm_lab,
        "qmp_command",
        lambda *_args, **_kwargs: pytest.fail("stopped status connected to QMP"),
    )
    assert vm_lab.cmd_status(
        GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state))
    ) == 0
    assert json.loads(capsys.readouterr().out)["qmp_state"] is None


def stopped_status_guest(state_dir: Path | None = None, *, running: bool = False) -> dict:
    labels = {GENERIC_PROFILE.vm_label: GENERIC_PROFILE.label_value}
    if state_dir is not None:
        labels[GENERIC_PROFILE.state_label] = vm_lab.initialize_state_identity(
            state_dir, allow_existing_state=True
        )
    return {
        "Config": {"Labels": labels},
        "State": {
            "Running": running,
            "Status": "running" if running else "exited",
            "ExitCode": 0 if not running else None,
        },
        "HostConfig": {},
    }


def record_status_identity(monkeypatch) -> list[Path]:
    calls: list[Path] = []
    original = vm_lab._state_identity_from_fd

    def identity(fd: int) -> str:
        calls.append(vm_lab._state_directory_from_fd(fd))
        return original(fd)

    monkeypatch.setattr(vm_lab, "_state_identity_from_fd", identity)
    return calls


def record_status_disk_description(monkeypatch, before=None) -> list[Path]:
    calls: list[Path] = []
    original = vm_lab.describe_state_disk

    def describe(path: Path, *, dir_fd: int | None = None) -> tuple[str | None, Path | None]:
        calls.append(path)
        if before is not None:
            before()
        if dir_fd is None:
            return original(path)
        return original(path, dir_fd=dir_fd)

    monkeypatch.setattr(vm_lab, "describe_state_disk", describe)
    return calls


def test_status_prints_the_disk_format_and_file_for_a_matching_stopped_guest(tmp_path, capsys, monkeypatch):
    state = tmp_path / "owned"
    state.mkdir()
    (state / "disk.raw").write_bytes(RAW_BYTES)
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    identity_calls = record_status_identity(monkeypatch)
    disk_calls = record_status_disk_description(monkeypatch)
    assert vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state))) == 0
    assert identity_calls == [state, state]
    assert disk_calls == [state]
    result = json.loads(capsys.readouterr().out)
    assert result["disk_format"] == "raw" and result["disk_file"] == str(state / "disk.raw")
    assert result["qmp_state"] is None


def test_status_refuses_another_guests_qcow2_disk_and_reports_nothing(tmp_path, capsys, monkeypatch):
    owned = tmp_path / "owned"
    owned.mkdir()
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / vm_lab.QCOW2_OVERLAY_NAME).write_bytes(QCOW2_BYTES)
    guest = stopped_status_guest(owned)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    identity_calls = record_status_identity(monkeypatch)
    disk_calls = record_status_disk_description(monkeypatch)
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(foreign)))
    message = str(raised.value)
    assert "container 'deb1'" in message and str(foreign) in message
    assert identity_calls == [foreign]
    assert disk_calls == []
    assert capsys.readouterr().out == ""


def test_status_names_the_supplied_symlink_and_its_resolved_foreign_directory(
    tmp_path, capsys, monkeypatch
):
    owned = tmp_path / "owned"
    owned.mkdir()
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    supplied = tmp_path / "supplied-link"
    supplied.symlink_to(foreign, target_is_directory=True)
    guest = stopped_status_guest(owned)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    disk_calls = record_status_disk_description(monkeypatch)
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(supplied)))
    message = str(raised.value)
    assert "container 'deb1'" in message
    assert str(supplied) in message and str(foreign) in message
    assert disk_calls == []
    assert capsys.readouterr().out == ""


def test_status_accepts_a_supplied_symlink_to_the_matching_state_directory(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "owned"
    state.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    supplied = tmp_path / "supplied-link"
    supplied.symlink_to(state, target_is_directory=True)
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    code = vm_lab.main(
        GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(supplied)]
    )
    result = json.loads(capsys.readouterr().out)
    assert code == 0
    assert result["disk_format"] == "raw"
    assert result["disk_file"] == str(state / vm_lab.RAW_DISK_NAME)


def test_status_reports_a_matching_stopped_guests_qcow2_disk(tmp_path, capsys, monkeypatch):
    state = tmp_path / "owned"
    state.mkdir()
    overlay = state / vm_lab.QCOW2_OVERLAY_NAME
    overlay.write_bytes(QCOW2_BYTES)
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    identity_calls = record_status_identity(monkeypatch)
    assert vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state))) == 0
    assert identity_calls == [state, state]
    result = json.loads(capsys.readouterr().out)
    assert result["disk_format"] == "qcow2" and result["disk_file"] == str(overlay)
    assert result["qmp_state"] is None


def test_status_refuses_an_explicit_empty_state_directory_and_names_the_compared_path(
    tmp_path, capsys, monkeypatch
):
    owned = tmp_path / "owned"
    owned.mkdir()
    guest = stopped_status_guest(owned)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    compared = Path("").resolve()
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=""))
    message = str(raised.value)
    assert "container 'deb1'" in message and str(compared) in message
    assert capsys.readouterr().out == ""


def test_status_reports_no_disk_from_a_matching_empty_state_directory(tmp_path, capsys, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    guest = stopped_status_guest(empty)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    identity_calls = record_status_identity(monkeypatch)
    vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(empty)))
    assert identity_calls == [empty, empty]
    assert "disk_format" not in json.loads(capsys.readouterr().out)


def test_status_refuses_a_missing_state_directory(tmp_path, capsys, monkeypatch):
    missing = tmp_path / "missing"
    guest = stopped_status_guest()
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(missing)))
    message = str(raised.value)
    assert "state directory is missing" in message and str(missing) in message
    assert capsys.readouterr().out == ""


def test_status_requires_a_state_directory(capsys, monkeypatch):
    guest = stopped_status_guest()
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    with pytest.raises(RunnerError, match="status requires a state directory"):
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=None))
    assert capsys.readouterr().out == ""


def test_status_translates_a_non_directory_resolution_failure(
    tmp_path, capsys, monkeypatch
):
    blocker = tmp_path / "regular-file"
    blocker.write_bytes(b"not a directory")
    state = blocker / "owned"
    guest = stopped_status_guest()
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    with pytest.raises(RunnerError, match="cannot inspect state directory") as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state)))
    assert str(state) in str(raised.value)
    assert capsys.readouterr().out == ""


def test_status_refuses_a_regular_file_at_the_state_directory_path(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "owned"
    state.write_bytes(b"not a directory")
    guest = stopped_status_guest()
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    identity_calls = record_status_identity(monkeypatch)
    disk_calls = record_status_disk_description(monkeypatch)
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state)))
    message = str(raised.value)
    assert "state directory is not a directory" in message and str(state) in message
    assert identity_calls == []
    assert disk_calls == []
    assert capsys.readouterr().out == ""


def test_status_refuses_a_state_directory_that_disappears_after_identity(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "vanishing"
    state.mkdir()
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    disk_calls = record_status_disk_description(monkeypatch)
    original = vm_lab._state_identity_from_fd
    identity_calls: list[Path] = []

    def identity(fd: int) -> str:
        result = original(fd)
        identity_calls.append(vm_lab._state_directory_from_fd(fd))
        if len(identity_calls) == 1:
            (state / vm_lab.STATE_IDENTITY_FILENAME).unlink()
            state.rmdir()
        return result

    monkeypatch.setattr(vm_lab, "_state_identity_from_fd", identity)
    with pytest.raises(RunnerError) as raised:
        vm_lab.cmd_status(GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(state)))
    message = str(raised.value)
    assert "state directory does not match container 'deb1'" in message
    assert "supplied path" in message and str(state) in message
    assert len(identity_calls) == 1
    assert disk_calls == [state]
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("replacement", ["regular-file", "foreign-directory"])
def test_status_cli_refuses_a_path_replaced_between_validation_and_disk_discovery(
    replacement, tmp_path, capsys, monkeypatch
):
    state = tmp_path / "owned"
    state.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    foreign = None
    if replacement == "foreign-directory":
        foreign = tmp_path / "foreign"
        foreign.mkdir()
        (foreign / vm_lab.RAW_DISK_NAME).write_bytes(b"FOREIGN-GUEST-DISK")
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    moved_original = tmp_path / "moved-original"

    def replace_path():
        state.rename(moved_original)
        if foreign is None:
            state.write_bytes(b"replacement is no longer a directory")
        else:
            foreign.rename(state)

    disk_calls = record_status_disk_description(monkeypatch, before=replace_path)
    code = vm_lab.main(
        GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(state)]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    expected = "state directory does not match container 'deb1'"
    assert expected in captured.err
    assert disk_calls == [state]


def test_status_cli_refuses_a_foreign_directory_swapped_in_before_the_open(
    tmp_path, capsys, monkeypatch
):
    state = tmp_path / "owned"
    state.mkdir()
    (state / vm_lab.RAW_DISK_NAME).write_bytes(RAW_BYTES)
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / vm_lab.QCOW2_OVERLAY_NAME).write_bytes(b"FOREIGN-GUEST-DISK")
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    moved_original = tmp_path / "moved-original"
    original_open = vm_lab.os.open
    swapped = False

    def swap_before_open(path, flags, *args, **kwargs):
        nonlocal swapped
        if not swapped and Path(path) == state:
            state.rename(moved_original)
            foreign.rename(state)
            swapped = True
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(vm_lab.os, "open", swap_before_open)
    code = vm_lab.main(
        GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(state)]
    )
    captured = capsys.readouterr()
    assert swapped
    assert code != 0
    assert captured.out == ""
    assert '"disk_format": "qcow2"' not in captured.out
    assert vm_lab.QCOW2_OVERLAY_NAME not in captured.out


def test_status_cli_refuses_a_permission_denied_state_directory(tmp_path, capsys, monkeypatch):
    state = tmp_path / "unreadable"
    state.mkdir()
    guest = stopped_status_guest(state)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)

    def deny_open(*_args, **_kwargs):
        raise PermissionError(errno.EACCES, "Permission denied", str(state))

    monkeypatch.setattr(vm_lab.os, "open", deny_open)
    code = vm_lab.main(
        GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(state)]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert f"cannot inspect state directory {state}: [Errno 13] Permission denied" in captured.err


# --- the guest script --------------------------------------------------------------------


def run_raw_script(tmp_path: Path, *, with_disk: bool, mode: str = "create") -> subprocess.CompletedProcess:
    profile = vm_lab.resolve_profile(
        GENERIC_PROFILE,
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(
            ["start", "--name", "g", "--base-disk", "b", "--ovmf-code", "c", "--ovmf-vars", "v",
             "--state-dir", "s", "--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22",
             "--display-device", "std"]
        ),
    )
    state = tmp_path / "state"
    state.mkdir()
    (state / "OVMF_CODE_4M.fd").write_bytes(b"code")
    (state / "OVMF_VARS_4M.fd").write_bytes(b"vars")
    if with_disk:
        (state / "disk.raw").write_bytes(RAW_BYTES)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    qemu = fake_bin / "qemu-system-x86_64"
    qemu.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$ARGS_FILE\"\n")
    qemu.chmod(0o755)
    qemu_img = fake_bin / "qemu-img"
    qemu_img.write_text("#!/bin/sh\ntouch \"$IMG_CALLED\"\nexit 0\n")
    qemu_img.chmod(0o755)
    command = vm_lab.host_command_script(profile, "raw").replace("/state", str(state))
    return subprocess.run(
        ["/bin/sh", "-c", command],
        env={
            **os.environ,
            "PATH": f"{fake_bin}:/usr/bin:/bin",
            "ARGS_FILE": str(tmp_path / "qemu-args"),
            "IMG_CALLED": str(tmp_path / "qemu-img-called"),
            "VM_MODE": mode, "VM_NAME": "g", "VM_FWD1_PORT": "2222", "VM_READONLY_MEDIA": "",
            "VM_VNC_CONSOLE": "0", "VM_SERIAL_CONSOLE": "0",
        },
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("mode", ["create", "resume"])
def test_raw_script_boots_the_clone_and_never_creates_an_overlay(tmp_path, mode):
    result = run_raw_script(tmp_path, with_disk=True, mode=mode)
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "qemu-args").read_text().splitlines()
    assert f"file={tmp_path / 'state' / 'disk.raw'},if=virtio,format=raw,cache=unsafe" in args
    assert not any("qcow2" in item for item in args)
    assert not (tmp_path / "qemu-img-called").exists()


def test_raw_script_refuses_to_start_without_its_disk(tmp_path):
    result = run_raw_script(tmp_path, with_disk=False)
    assert result.returncode != 0
    assert not (tmp_path / "qemu-args").exists()


# --- disk promote ------------------------------------------------------------------------


@pytest.fixture
def promote_rig(host, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "lock-dir").mkdir()
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: root / "lock-dir" / "admission.lock")
    state = root / "state"
    dest = root / "images"
    state.mkdir()
    dest.mkdir()
    vm_lab.initialize_state_identity(state, allow_existing_state=True)
    (state / "disk.raw").write_bytes(RAW_BYTES * 50)
    return SimpleNamespace(state=state, dest=dest, tmp=root)


def promote(rig, name="debian-13", *extra: str) -> int:
    return vm_lab.main(
        GENERIC_PROFILE,
        ["disk", "promote", "--state-dir", str(rig.state), "--dest-dir", str(rig.dest), "--name", name, *extra],
    )


def running_guest_on(host: FakeHost, state: Path, *, cid="abc123", name="deb1") -> None:
    label, value = vm_lab.KNOWN_VM_LABELS[1]
    identity = vm_lab.initialize_state_identity(state, allow_existing_state=True)
    host.running[cid] = {
        "Name": "/" + name,
        "Config": {"Labels": {label: value, GENERIC_PROFILE.state_label: identity}},
        "_ps_filters": {f"label={label}={value}"},
    }


def running_legacy_guest_on(
    host: FakeHost,
    state: Path,
    *,
    cid="legacy123",
    name="p16-swap-2355",
    state_label: str | None = "legacy",
) -> None:
    label, value = vm_lab.KNOWN_VM_LABELS[1]
    if state_label == "legacy":
        state_label = hashlib.sha256(str(state.resolve()).encode()).hexdigest()
    labels = {label: value}
    if state_label is not None:
        labels[GENERIC_PROFILE.state_label] = state_label
    host.running[cid] = {
        "Name": "/" + name,
        "Config": {"Labels": labels},
        "_ps_filters": {f"label={label}={value}"},
    }


def test_promote_copies_hashes_and_makes_both_files_read_only(promote_rig, host, capsys):
    assert promote(promote_rig) == 0
    image = promote_rig.dest / "debian-13.raw"
    digest_file = promote_rig.dest / "debian-13.raw.sha256"
    expected = hashlib.sha256((promote_rig.state / "disk.raw").read_bytes()).hexdigest()
    assert host.cp_calls() == [[
        "cp", "--reflink=always", "--", str(promote_rig.state / "disk.raw"),
        str(promote_rig.dest / ".debian-13.raw.partial"),
    ]]
    assert sorted(path.name for path in promote_rig.dest.iterdir()) == ["debian-13.raw", "debian-13.raw.sha256"]
    assert image.read_bytes() == RAW_BYTES * 50
    assert digest_file.read_text() == f"{expected}  debian-13.raw\n"
    assert image.stat().st_mode & 0o777 == 0o444 and digest_file.stat().st_mode & 0o777 == 0o444
    assert f"[promoted] {image} sha256={expected}" in capsys.readouterr().out
    # The guest's own disk is untouched and stays writable.
    assert (promote_rig.state / "disk.raw").read_bytes() == RAW_BYTES * 50
    assert os.access(promote_rig.state / "disk.raw", os.W_OK)


def test_promote_hashes_the_final_file_in_one_mebibyte_chunks(promote_rig, host, monkeypatch, capsys):
    (promote_rig.state / "disk.raw").write_bytes(b"\x07" * (2 * 1024 * 1024 + 5))
    reads: list[int] = []
    real_open = Path.open

    def spying_open(self, *args, **kwargs):
        handle = real_open(self, *args, **kwargs)
        if self.name == "debian-13.raw" and args and args[0] == "rb":
            original = handle.read

            class Spy:
                def read(self_inner, size=-1):
                    reads.append(size)
                    return original(size)

                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *exc):
                    handle.close()

            return Spy()
        return handle

    monkeypatch.setattr(Path, "open", spying_open)
    assert promote(promote_rig) == 0
    capsys.readouterr()
    assert reads and set(reads) == {1024 * 1024}


def test_promote_refuses_a_running_guest(promote_rig, host, capsys):
    running_guest_on(host, promote_rig.state)
    assert promote(promote_rig) == 1
    assert "refusing to promote while guest deb1 is running" in capsys.readouterr().err
    assert host.cp_calls() == [] and list(promote_rig.dest.iterdir()) == []


@pytest.mark.parametrize(
    ("state_label", "expected"),
    [
        ("a" * 64, "legacy or invalid"),
        ("v3:" + "a" * 64, "legacy or invalid"),
        (None, "no state-label value"),
    ],
)
def test_promote_refuses_when_a_running_guest_has_an_unclassifiable_label(
    promote_rig, host, capsys, state_label, expected
):
    running_legacy_guest_on(host, promote_rig.state, state_label=state_label)
    assert promote(promote_rig) == 1
    err = capsys.readouterr().err
    assert "cannot classify running managed guest 'p16-swap-2355'" in err
    assert expected in err
    assert host.cp_calls() == [] and list(promote_rig.dest.iterdir()) == []


def test_promote_ignores_a_running_guest_of_another_state_directory(promote_rig, host, capsys):
    other = promote_rig.tmp / "other-state"
    other.mkdir()
    running_guest_on(host, other)
    assert promote(promote_rig) == 0
    capsys.readouterr()


def test_promote_refuses_a_qcow2_state_directory(promote_rig, host, capsys):
    (promote_rig.state / "disk.raw").unlink()
    (promote_rig.state / "disk-overlay.qcow2").write_bytes(QCOW2_BYTES)
    assert promote(promote_rig) == 1
    assert "promote needs a raw disk" in capsys.readouterr().err
    assert host.cp_calls() == []


def test_promote_refuses_a_state_directory_without_any_disk(promote_rig, host, capsys):
    (promote_rig.state / "disk.raw").unlink()
    assert promote(promote_rig) == 1
    assert "nothing to promote" in capsys.readouterr().err


@pytest.mark.parametrize("existing", ["debian-13.raw", "debian-13.raw.sha256"])
def test_promote_never_overwrites(promote_rig, host, capsys, existing):
    (promote_rig.dest / existing).write_bytes(b"precious")
    assert promote(promote_rig) == 1
    assert "refusing to overwrite existing" in capsys.readouterr().err
    assert (promote_rig.dest / existing).read_bytes() == b"precious"
    assert host.cp_calls() == []


@pytest.mark.parametrize("name", [".hidden", "a/b", "../x", "", "has space", "a:b", "é"])
def test_promote_refuses_a_bad_name(promote_rig, host, capsys, name):
    assert promote(promote_rig, name) == 1
    assert "invalid image name" in capsys.readouterr().err
    assert host.cp_calls() == [] and list(promote_rig.dest.iterdir()) == []


@pytest.mark.parametrize("name", ["debian-13", "a.b_c-1", "X"])
def test_promote_accepts_the_documented_names(promote_rig, host, capsys, name):
    assert promote(promote_rig, name) == 0
    capsys.readouterr()
    assert (promote_rig.dest / f"{name}.raw").is_file()


def test_promote_requires_an_existing_destination_directory(promote_rig, host, capsys):
    missing = promote_rig.tmp / "nope"
    code = vm_lab.main(
        GENERIC_PROFILE,
        ["disk", "promote", "--state-dir", str(promote_rig.state), "--dest-dir", str(missing), "--name", "n"],
    )
    assert code == 1 and host.cp_calls() == [] and not missing.exists()
    capsys.readouterr()
    plain = promote_rig.tmp / "plain-file"
    plain.write_bytes(b"x")
    code = vm_lab.main(
        GENERIC_PROFILE,
        ["disk", "promote", "--state-dir", str(promote_rig.state), "--dest-dir", str(plain), "--name", "n"],
    )
    assert code == 1 and "destination is not a directory" in capsys.readouterr().err


def test_a_failed_promote_copy_leaves_no_image_and_no_digest(promote_rig, host, capsys):
    host.cp_plan = [(CROSS_DEVICE, True)]
    assert promote(promote_rig) == 1
    err = capsys.readouterr().err
    assert "cannot reflink" in err and "pass --allow-full-copy" in err and str(promote_rig.dest) in err
    assert list(promote_rig.dest.iterdir()) == []


def test_promote_allow_full_copy_retries_with_reflink_auto(promote_rig, host, capsys):
    host.cp_plan = [(CROSS_DEVICE, True), None]
    assert promote(promote_rig, "debian-13", "--allow-full-copy") == 0
    out = capsys.readouterr().out
    assert [call[1] for call in host.cp_calls()] == ["--reflink=always", "--reflink=auto"]
    assert "[disk] full copy of" in out and "[promoted]" in out


def test_an_interrupt_while_promote_hashes_leaves_no_image_digest_or_partial(promote_rig, host, monkeypatch):
    real_open = Path.open
    reads: list[int] = []

    def interrupting_open(self, *args, **kwargs):
        handle = real_open(self, *args, **kwargs)
        if self.name == "debian-13.raw" and args and args[0] == "rb":

            class Interrupted:
                def read(self_inner, size=-1):
                    reads.append(size)
                    raise KeyboardInterrupt

                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *exc):
                    handle.close()

            return Interrupted()
        return handle

    monkeypatch.setattr(Path, "open", interrupting_open)
    with pytest.raises(KeyboardInterrupt):
        promote(promote_rig)
    assert reads == [1024 * 1024], "the interrupt must have hit the hashing read of the copied file"
    assert len(host.cp_calls()) == 1
    assert list(promote_rig.dest.iterdir()) == []  # no N.raw, no .sha256, no hidden partial
    # The guest's own disk is untouched.
    assert (promote_rig.state / "disk.raw").read_bytes() == RAW_BYTES * 50


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("where", ["hashing", "digest-written"])
def test_a_signal_during_promote_removes_the_copy_and_every_partial_file(
    promote_rig, host, monkeypatch, capsys, signum, where
):
    before = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGHUP)}
    if before[signum] is signal.SIG_IGN:
        pytest.skip("this signal is ignored by the test process (nohup); promote leaves it ignored")
    real_hash = vm_lab.sha256_of_file
    real_replace = os.replace

    def killed_hash(path):
        signal.raise_signal(signum)
        return real_hash(path)  # not reached

    def killed_after_publish(src, dst):
        real_replace(src, dst)
        if str(dst).endswith(".sha256"):  # the digest file now exists, the command is not finished
            signal.raise_signal(signum)

    if where == "hashing":
        monkeypatch.setattr(vm_lab, "sha256_of_file", killed_hash)
    else:
        monkeypatch.setattr(vm_lab.os, "replace", killed_after_publish)
    assert promote(promote_rig) == 1
    assert f"interrupted by {signal.Signals(signum).name}" in capsys.readouterr().err
    # No N.raw, no N.raw.sha256, no hidden .partial or digest partial.
    assert list(promote_rig.dest.iterdir()) == []
    assert (promote_rig.state / "disk.raw").read_bytes() == RAW_BYTES * 50
    assert {n: signal.getsignal(n) for n in before} == before


def test_promote_removes_both_files_when_the_digest_cannot_be_written(promote_rig, host, monkeypatch, capsys):
    def explode(_path):
        raise OSError("disk read failed")

    monkeypatch.setattr(vm_lab, "sha256_of_file", explode)
    assert promote(promote_rig) == 1
    assert "disk read failed" in capsys.readouterr().err
    assert list(promote_rig.dest.iterdir()) == []


@pytest.mark.parametrize("compressed", [False, True])
def test_golden_promote_writes_a_private_self_contained_directory(
    promote_rig, host, capsys, compressed
):
    secret = promote_rig.tmp / "secrets.toml"
    secret.write_text("password = 'never-print-this-golden-secret'\n")
    secret.chmod(0o600)
    material = "source.raw.zst" if compressed else "source.raw"
    extra = ["--golden", "--secrets", str(secret), *(["--zstd"] if compressed else [])]
    assert promote(promote_rig, "truenas-golden", *extra) == 0
    golden = promote_rig.dest / "truenas-golden"
    assert golden.is_dir() and golden.stat().st_mode & 0o777 == 0o700
    assert sorted(path.name for path in golden.iterdir()) == sorted([
        material,
        f"{material}.sha256",
        "secrets.toml",
    ])
    expected = hashlib.sha256((golden / material).read_bytes()).hexdigest()
    assert (golden / f"{material}.sha256").read_text() == f"{expected}  {material}\n"
    assert secret.read_text() not in capsys.readouterr().out
    for path in golden.iterdir():
        assert path.stat().st_mode & 0o777 == 0o600
    assert (golden / "secrets.toml").read_text() == secret.read_text()


@pytest.mark.parametrize("problem", ["symlink", "mode", "owner"])
def test_golden_refuses_unsafe_secret_sidecars_without_creating_the_directory(
    promote_rig, host, monkeypatch, capsys, problem
):
    secret = promote_rig.tmp / "secrets.toml"
    secret.write_text("password = 'secret'\n")
    secret.chmod(0o600)
    if problem == "symlink":
        target = promote_rig.tmp / "secret-content"
        secret.rename(target)
        secret.symlink_to(target)
    elif problem == "mode":
        secret.chmod(0o640)
    else:
        monkeypatch.setattr(vm_lab.os, "geteuid", lambda: secret.stat().st_uid + 1)
    assert promote(promote_rig, "golden", "--golden", "--secrets", str(secret)) == 1
    err = capsys.readouterr().err
    assert {
        "symlink": "must not be a symlink",
        "mode": "must have mode 0600",
        "owner": "owned by uid",
    }[problem] in err
    assert host.cp_calls() == [] and not (promote_rig.dest / "golden").exists()


def test_golden_refuses_an_existing_destination_directory(promote_rig, host, capsys):
    (promote_rig.dest / "golden").mkdir()
    (promote_rig.dest / "golden" / "keep").write_text("precious")
    assert promote(promote_rig, "golden", "--golden") == 1
    assert "refusing to overwrite existing" in capsys.readouterr().err
    assert host.cp_calls() == []
    assert (promote_rig.dest / "golden" / "keep").read_text() == "precious"


def test_golden_copies_secrets_without_opening_them_in_vm_lab(promote_rig, host, monkeypatch):
    secret = promote_rig.tmp / "secrets.toml"
    secret.write_text("password = 'opaque'\n")
    secret.chmod(0o600)
    real_open = Path.open

    def guarded_open(path, *args, **kwargs):
        if path.name == "secrets.toml":
            pytest.fail("vm-lab opened the secrets file instead of copying it externally")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    assert promote(promote_rig, "golden", "--golden", "--secrets", str(secret)) == 0
    copied = promote_rig.dest / "golden" / "secrets.toml"
    assert copied.is_file() and copied.stat().st_mode & 0o777 == 0o600
    secret_copy = next(call for call in host.cp_calls() if call[-1].endswith("/secrets.toml"))
    assert secret_copy[:2] == ["cp", "--no-dereference"]


def test_golden_failure_removes_its_directory_and_partials(promote_rig, host, capsys):
    host.cp_plan = [(CROSS_DEVICE, True)]
    assert promote(promote_rig, "golden", "--golden") == 1
    assert "cannot reflink" in capsys.readouterr().err
    assert list(promote_rig.dest.iterdir()) == []


# --- help --------------------------------------------------------------------------------


def test_start_help_names_the_new_options_and_disk_promote_has_help(capsys):
    parser = vm_lab.build_parser(GENERIC_PROFILE)
    with pytest.raises(SystemExit):
        parser.parse_args(["start", "--help"])
    start_help = " ".join(capsys.readouterr().out.split())
    assert "--base-format {auto,qcow2,raw}" in start_help and "--allow-full-copy" in start_help
    assert "--publish NAME:HOSTPORT" in start_help and "--publish-host-wide" in start_help
    assert "(default: auto)" in start_help
    with pytest.raises(SystemExit):
        parser.parse_args(["disk", "promote", "--help"])
    promote_help = " ".join(capsys.readouterr().out.split())
    for option in ("--state-dir", "--dest-dir", "--name", "--allow-full-copy", "--golden", "--zstd", "--secrets"):
        assert option in promote_help
    assert "truenas" not in start_help.lower() + promote_help.lower()


def test_a_fixed_size_front_documents_its_qcow2_default(capsys):
    parser = vm_lab.build_parser(fixed_size_profile())
    with pytest.raises(SystemExit):
        parser.parse_args(["start", "--help"])
    assert "(default: qcow2, without reading the file)" in " ".join(capsys.readouterr().out.split())


# --- fix round 1 ---------------------------------------------------------------------------


def test_raw_resume_does_not_depend_on_the_base_file(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()

    def resume(path: Path) -> str:
        assert rig.start(path, "--resume") == 1
        return capsys.readouterr().err

    moved = rig.root / "moved.raw"
    base.rename(moved)
    moved.chmod(0o644)
    steps = [
        ("renamed", lambda: None),
        ("resized", lambda: moved.write_bytes(RAW_BYTES + b"a refreshed, larger build")),
        ("deleted", lambda: moved.unlink()),
    ]
    for count, (what, change) in enumerate(steps, start=2):
        change()
        err = resume(moved)
        assert "stop after capturing the run argv" in err, (what, err)
        assert "identity differs" not in err and "No such file" not in err, (what, err)
        assert len(host.docker_run_calls()) == count
    assert len(host.cp_calls()) == 1
    assert not moved.exists()


def test_raw_resume_with_the_base_gone_still_refuses_another_disk_format(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    base.chmod(0o644)
    base.unlink()
    # An explicit qcow2 start cannot be satisfied by a missing base: the strict error stays.
    assert rig.start(base, "--resume", "--base-format", "qcow2") == 1
    assert "No such file" in capsys.readouterr().err
    assert len(host.docker_run_calls()) == 1


def test_qcow2_resume_is_still_blocked_by_a_changed_base(rig, host, capsys):
    base = rig.base("base.qcow2", QCOW2_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    rig.base("base.qcow2", QCOW2_BYTES + b"\x00" * 16)  # same magic, different size and mtime
    assert rig.start(base, "--resume") == 1
    assert "resume identity differs" in capsys.readouterr().err
    assert len(host.docker_run_calls()) == 1


def test_raw_resume_still_compares_everything_else(rig, host, capsys):
    base = rig.base("base.raw", RAW_BYTES)
    assert rig.start(base) == 1
    capsys.readouterr()
    argv = rig.argv(base, "--resume")
    argv[argv.index("--cpus") + 1] = "3"
    assert vm_lab.main(GENERIC_PROFILE, argv) == 1
    assert "resume identity differs" in capsys.readouterr().err
    assert len(host.docker_run_calls()) == 1


@pytest.fixture
def known_umask():
    previous = os.umask(0o022)
    try:
        yield 0o022
    finally:
        os.umask(previous)


def test_cp_runs_under_umask_0077_and_the_umask_is_restored(rig, host, capsys, known_umask):
    base = rig.base("base.raw", RAW_BYTES)
    rig.start(base)
    capsys.readouterr()
    assert host.cp_umasks == [0o077]
    assert os.umask(known_umask) == known_umask
    assert (rig.state / "disk.raw").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("plan", ["interrupt", "interrupt-after-success"])
def test_an_interrupted_start_clone_leaves_nothing_and_restores_the_umask(rig, host, known_umask, plan):
    base = rig.base("base.raw", RAW_BYTES)
    host.cp_plan = [plan]
    with pytest.raises(KeyboardInterrupt):
        rig.start(base)
    assert non_identity_state_entries(rig.state) == []
    assert host.docker_run_calls() == []
    assert os.umask(known_umask) == known_umask
    # The directory is still a first-start directory: a retry clones again.
    host.cp_plan = [None]
    assert rig.start(base) == 1
    assert (rig.state / "disk.raw").read_bytes() == RAW_BYTES


@pytest.mark.parametrize("plan", ["interrupt", "interrupt-after-success"])
def test_an_interrupted_promote_leaves_no_image_digest_or_temporary_file(promote_rig, host, known_umask, plan):
    host.cp_plan = [plan]
    with pytest.raises(KeyboardInterrupt):
        promote(promote_rig)
    assert list(promote_rig.dest.iterdir()) == []
    assert os.umask(known_umask) == known_umask
    # The admission lock was released: the retry works.
    host.cp_plan = [None]
    assert promote(promote_rig) == 0
    assert sorted(p.name for p in promote_rig.dest.iterdir()) == ["debian-13.raw", "debian-13.raw.sha256"]


def test_promote_takes_the_start_admission_lock(promote_rig, host, capsys):
    with vm_lab.vm_start_admission_lock("vm_lab.py"):
        assert promote(promote_rig) == 1
    assert "another vm_lab.py start is in progress" in capsys.readouterr().err
    assert host.cp_calls() == [] and list(promote_rig.dest.iterdir()) == []
    assert promote(promote_rig) == 0


def test_promote_refuses_and_keeps_a_leftover_temporary_file(promote_rig, host, capsys):
    leftover = promote_rig.dest / ".debian-13.raw.partial"
    leftover.write_bytes(b"someone else's copy")
    assert promote(promote_rig) == 1
    assert "refusing to reuse existing" in capsys.readouterr().err
    assert leftover.read_bytes() == b"someone else's copy"
    assert host.cp_calls() == []
