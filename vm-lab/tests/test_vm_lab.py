"""Behaviour of the general launcher: sizing, forwards, labels, admission, console reset.

No Docker, no QEMU, no timing: Docker and QMP calls are replaced by recorders,
and the container shell script is run with fake `qemu-system-x86_64` and
`qemu-img` programs that only write their arguments to a file.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from vm_lab import core as vm_lab
from vm_lab import GENERIC_PROFILE, RunnerError, VmProfile

TRUENAS_FRONT = Path(__file__).resolve().parents[2] / "truenas" / "unchained" / "tcg_vm.py"


def load_truenas_front():
    spec = importlib.util.spec_from_file_location("tcg_vm_under_test", TRUENAS_FRONT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TCG_VM = load_truenas_front()
TRUENAS = TCG_VM.PROFILE

START_ARGS = [
    "start", "--name", "deb1", "--base-disk", "base.qcow2",
    "--ovmf-code", "OVMF_CODE_4M.fd", "--ovmf-vars", "OVMF_VARS_4M.fd",
    "--display-device", "std",
]
SIZING = ["--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22"]


def parse_start(*extra: str) -> object:
    return vm_lab.build_parser(GENERIC_PROFILE).parse_args(
        START_ARGS + ["--state-dir", "artifacts/vm-lab/deb1", *extra]
    )


@pytest.fixture
def ovmf_firmware_pairs(tmp_path):
    plain_code = tmp_path / "OVMF_CODE_4M.fd"
    plain_vars = tmp_path / "OVMF_VARS_4M.fd"
    secure_code = tmp_path / "OVMF_CODE_4M.secboot.fd"
    secure_code_alias = tmp_path / "OVMF_CODE_4M.ms.fd"
    secure_vars = tmp_path / "OVMF_VARS_4M.ms.fd"
    plain_code.write_bytes(b"plain OVMF code fixture")
    plain_vars.write_bytes(b"plain OVMF variables without enrolled certificates")
    secure_code.write_bytes(b"Secure Boot OVMF code fixture")
    secure_code_alias.symlink_to(secure_code.name)
    secure_vars.write_bytes(b"Microsoft Corporation enrolled PK KEK db fixture")
    return SimpleNamespace(
        plain_code=plain_code,
        plain_vars=plain_vars,
        secure_code=secure_code,
        secure_code_alias=secure_code_alias,
        secure_vars=secure_vars,
    )


def start_args_with_firmware(tmp_path, code: Path, variables: Path, *extra: str):
    arguments = START_ARGS.copy()
    arguments[arguments.index("--ovmf-code") + 1] = str(code)
    arguments[arguments.index("--ovmf-vars") + 1] = str(variables)
    return vm_lab.build_parser(GENERIC_PROFILE).parse_args(
        arguments
        + [
            "--state-dir",
            str(tmp_path / "guest-state"),
            *SIZING,
            "--lock-dir",
            str(tmp_path / "locks"),
            *extra,
        ]
    )


def sized_profile(memory_mib: int = 2048, cpus: int = 2, forwards=("2222:22",)) -> VmProfile:
    extra: list[str] = ["--memory-mib", str(memory_mib), "--cpus", str(cpus)]
    for forward in forwards:
        extra += ["--forward", forward]
    return vm_lab.resolve_profile(GENERIC_PROFILE, parse_start(*extra))


def create_argv(profile: VmProfile, host_ports: dict[str, int], **overrides) -> list[str]:
    values = dict(
        name="deb1",
        slice_name="dev-background.slice",
        network="internal",
        state_hash="a" * 64,
        host_base="/host/base.qcow2",
        host_state="/host/state",
        host_media=None,
        host_ports=host_ports,
        resume=False,
        vnc_console=False,
        serial_console=False,
        disk_sizes_bytes=[],
        image="qemu:test",
    )
    values.update(overrides)
    return vm_lab.docker_create_argv(profile, **values)


def option_values(argv: list[str], option: str) -> list[str]:
    return [argv[index + 1] for index, item in enumerate(argv) if item == option]


# --- sizing --------------------------------------------------------------


@pytest.mark.parametrize(
    ("memory_mib", "expected_bytes"),
    [
        (512, 1024 * 1024 * 1024),
        (2048, 2560 * 1024 * 1024),
        (3072, 3_758_096_384),
        (8192, 8704 * 1024 * 1024),
    ],
)
def test_container_memory_is_guest_ram_plus_512_mib(memory_mib, expected_bytes):
    profile = sized_profile(memory_mib=memory_mib)
    assert profile.container_memory_bytes == expected_bytes
    argv = create_argv(profile, {"fwd1": 2222})
    assert option_values(argv, "--memory") == [str(expected_bytes)]
    assert option_values(argv, "--memory-swap") == [str(expected_bytes)]
    assert f"-m {memory_mib} " in vm_lab.host_command_script(profile)


def test_three_gib_guest_reproduces_the_truenas_container_limit():
    assert sized_profile(memory_mib=3072).container_memory_bytes == TRUENAS.container_memory_bytes
    assert TRUENAS.container_memory_bytes == 3_758_096_384


@pytest.mark.parametrize("cpus", [1, 2, 4])
def test_cpu_count_sets_smp_and_the_docker_cpu_limit(cpus):
    profile = sized_profile(cpus=cpus)
    assert profile.nano_cpus == cpus * 1_000_000_000
    assert f"-smp {cpus} " in vm_lab.host_command_script(profile)
    assert option_values(create_argv(profile, {"fwd1": 2222}), "--cpus") == [str(cpus)]


def test_memory_headroom_check_uses_the_computed_container_limit(capsys):
    profile = sized_profile(memory_mib=1024)
    levels = [{
        "path": "/dev.slice/dev-background.slice",
        "cpu_max": 5.0,
        "memory_high": 5 * 1024**3,
        "memory_max": 8 * 1024**3,
        "memory_current": 1 * 1024**3,
        "memory_psi_some_avg10": 0.0,
        "memory_psi_full_avg10": 0.0,
    }]
    vm_lab.print_preflight(
        "dev-background.slice", levels, "/dev.slice/dev-background.slice",
        memory_bytes=profile.container_memory_bytes,
    )
    output = capsys.readouterr().out
    assert f"new-guest-cap={1536 * 1024 * 1024}" in output
    assert f"projected-memory={1024**3 + 1536 * 1024 * 1024}" in output


def test_cpu_quota_check_refuses_more_cpus_than_the_slice_allows():
    levels = [{
        "path": "/dev.slice/dev-background.slice",
        "cpu_max": 3.0,
        "memory_high": None,
        "memory_max": 8 * 1024**3,
        "memory_current": 1024**3,
        "memory_psi_some_avg10": 0.0,
        "memory_psi_full_avg10": 0.0,
    }]
    vm_lab.validate_memory_headroom(levels, requested_cpus=3.0)
    with pytest.raises(RunnerError, match="requires 4 CPUs but the tightest cgroup quota is 3"):
        vm_lab.validate_memory_headroom(levels, requested_cpus=4.0)


# --- forwards ------------------------------------------------------------


def test_forwards_are_rendered_into_hostfwd_and_container_environment():
    profile = sized_profile(forwards=("2222:22", "8080:80"))
    script = vm_lab.host_command_script(profile)
    assert (
        '-netdev "user,id=net0,hostfwd=tcp:0.0.0.0:${VM_FWD1_PORT}-:22,'
        'hostfwd=tcp:0.0.0.0:${VM_FWD2_PORT}-:80" \\\n'
    ) in script
    argv = create_argv(profile, {"fwd1": 2222, "fwd2": 8080})
    environment = option_values(argv, "--env")
    assert "VM_FWD1_PORT=2222" in environment
    assert "VM_FWD2_PORT=8080" in environment


def test_forwards_stay_inside_the_container_network_and_are_never_published():
    argv = create_argv(sized_profile(), {"fwd1": 2222})
    assert "--publish" not in argv and "-p" not in argv
    assert not any(item.startswith("--publish") for item in argv)
    assert option_values(argv, "--network") == ["internal"]


def test_publish_maps_a_named_forward_to_loopback_by_default():
    args = parse_start(*SIZING, "--publish", "fwd1:22022")
    profile = vm_lab.resolve_profile(GENERIC_PROFILE, args)
    argv = create_argv(profile, {"fwd1": 2222})
    assert option_values(argv, "--publish") == ["127.0.0.1:22022:2222"]


def test_publish_host_wide_is_an_explicit_second_decision():
    args = parse_start(*SIZING, "--publish", "fwd1:22022", "--publish-host-wide")
    profile = vm_lab.resolve_profile(GENERIC_PROFILE, args)
    argv = create_argv(profile, {"fwd1": 2222}, publish_host_wide=True)
    assert option_values(argv, "--publish") == ["0.0.0.0:22022:2222"]


def test_fixed_profile_publish_field_is_used_without_a_cli_override():
    profile = dataclasses.replace(
        TRUENAS,
        publish=(vm_lab.PublishedPort("ssh", 22022),),
    )
    argv = create_argv(profile, {"ssh": 2222, "https": 8443})
    assert option_values(argv, "--publish") == ["127.0.0.1:22022:2222"]


@pytest.mark.parametrize(
    ("publish", "message"),
    [
        ("ssh:22022", "does not name a forward"),
        ("fwd1:0", "between 1 and 65535"),
    ],
)
def test_publish_names_an_existing_forward_and_range_checks_the_host_port(publish, message):
    args = parse_start(*SIZING, "--publish", publish)
    with pytest.raises(RunnerError, match=message):
        vm_lab.resolve_profile(GENERIC_PROFILE, args)


def test_published_host_ports_must_be_unique():
    args = parse_start(*SIZING, "--publish", "fwd1:22022", "--publish", "fwd1:22022")
    with pytest.raises(RunnerError, match="published host ports must differ"):
        vm_lab.resolve_profile(GENERIC_PROFILE, args)


def test_publish_host_wide_without_publish_is_refused():
    args = parse_start(*SIZING, "--publish-host-wide")
    with pytest.raises(RunnerError, match="--publish-host-wide requires"):
        vm_lab.resolve_profile(GENERIC_PROFILE, args)


def run_guest_script(tmp_path: Path, profile: VmProfile, environment: dict[str, str]) -> list[str]:
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "OVMF_CODE_4M.fd").write_bytes(b"code")
    (state_dir / "OVMF_VARS_4M.fd").write_bytes(b"vars")
    base_disk = tmp_path / "base.qcow2"
    base_disk.write_bytes(b"base")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    args_file = tmp_path / "qemu-args"
    qemu = fake_bin / "qemu-system-x86_64"
    qemu.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$ARGS_FILE\"\n")
    qemu.chmod(0o755)
    qemu_img = fake_bin / "qemu-img"
    qemu_img.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = create ]; then\n"
        "  if [ \"$7\" = -b ]; then touch \"$9\"; else touch \"$7\"; fi\n"
        "fi\n"
        "exit 0\n"
    )
    qemu_img.chmod(0o755)
    command = vm_lab.host_command_script(profile).replace("/state", str(state_dir)).replace(
        "/base/disk.qcow2", str(base_disk)
    )
    result = subprocess.run(
        ["/bin/sh", "-c", command],
        env={
            **os.environ,
            "PATH": f"{fake_bin}:/usr/bin:/bin",
            "ARGS_FILE": str(args_file),
            "VM_MODE": "create",
            "VM_NAME": "deb1",
            "VM_READONLY_MEDIA": "",
            "VM_VNC_CONSOLE": "0",
            "VM_SERIAL_CONSOLE": "0",
            **environment,
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return args_file.read_text().splitlines()


def test_guest_script_gives_qemu_the_requested_sizing_and_forwards(tmp_path):
    profile = sized_profile(memory_mib=1536, cpus=3, forwards=("2222:22", "8080:80"))
    qemu_args = run_guest_script(
        tmp_path, profile, {"VM_FWD1_PORT": "2222", "VM_FWD2_PORT": "8080"}
    )
    assert qemu_args[qemu_args.index("-smp") + 1] == "3"
    assert qemu_args[qemu_args.index("-m") + 1] == "1536"
    assert qemu_args[qemu_args.index("-netdev") + 1] == (
        "user,id=net0,hostfwd=tcp:0.0.0.0:2222-:22,hostfwd=tcp:0.0.0.0:8080-:80"
    )


def test_generic_extra_disks_use_the_generic_drive_and_serial_names(tmp_path):
    profile = sized_profile()
    qemu_args = run_guest_script(
        tmp_path, profile, {"VM_FWD1_PORT": "2222", "VM_EXTRA_DISK_SIZES_BYTES": "1073741824"}
    )
    assert any(item.endswith(",if=none,id=vmlabdata1,format=qcow2,cache=unsafe") for item in qemu_args)
    assert "virtio-blk-pci,drive=vmlabdata1,serial=VMLAB001,addr=0x8" in qemu_args


# --- required and bounded command-line values ---------------------------------


@pytest.mark.parametrize(
    "missing",
    ["--state-dir", "--memory-mib", "--cpus", "--forward", "--display-device"],
)
def test_start_refuses_a_missing_required_option(missing, capsys):
    arguments = START_ARGS + ["--state-dir", "artifacts/vm-lab/deb1", *SIZING]
    index = arguments.index(missing)
    del arguments[index:index + 2]
    with pytest.raises(SystemExit) as exit_info:
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(arguments)
    assert exit_info.value.code == 2
    assert missing in capsys.readouterr().err


@pytest.mark.parametrize("verb", ["status", "stop", "force-stop", "terminate-paused"])
def test_every_state_dir_verb_requires_an_explicit_state_dir(verb, capsys):
    parser = vm_lab.build_parser(GENERIC_PROFILE)
    with pytest.raises(SystemExit):
        parser.parse_args([verb, "--name", "deb1"])
    assert "--state-dir" in capsys.readouterr().err
    assert parser.parse_args([verb, "--name", "deb1", "--state-dir", "x"]).state_dir == "x"


@pytest.mark.parametrize("action", [
    ["console", "sendkey", "ret"],
    ["console", "screendump"],
    ["console", "reset"],
    ["console", "serial"],
    ["console", "type", "--text", "hello"],
    ["console", "record", "--out", "capture"],
])
def test_every_console_verb_requires_an_explicit_state_dir(action, capsys):
    parser = vm_lab.build_parser(GENERIC_PROFILE)
    arguments = action[:2] + ["--name", "deb1"] + action[2:]
    with pytest.raises(SystemExit):
        parser.parse_args(arguments)
    assert "--state-dir" in capsys.readouterr().err


def test_rebind_media_requires_an_explicit_state_dir(capsys):
    with pytest.raises(SystemExit):
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(
            ["rebind-media", "--name", "deb1", "--readonly-media", "x.iso"]
        )
    assert "--state-dir" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--memory-mib", "511"),
        ("--memory-mib", "8193"),
        ("--memory-mib", "lots"),
        ("--cpus", "0"),
        ("--cpus", "5"),
        ("--cpus", "1.5"),
        ("--forward", "2222"),
        ("--forward", "2222:"),
        ("--forward", "ssh:22"),
        ("--forward", "-1:22"),
    ],
)
def test_start_refuses_out_of_range_or_malformed_sizing(option, value, capsys):
    arguments = START_ARGS + ["--state-dir", "artifacts/vm-lab/deb1", *SIZING]
    arguments[arguments.index(option) + 1] = value
    with pytest.raises(SystemExit) as exit_info:
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(arguments)
    assert exit_info.value.code == 2
    assert option in capsys.readouterr().err


@pytest.mark.parametrize("memory_mib", [512, 8192])
@pytest.mark.parametrize("cpus", [1, 4])
def test_sizing_at_the_bounds_is_accepted(memory_mib, cpus):
    profile = sized_profile(memory_mib=memory_mib, cpus=cpus)
    assert (profile.guest_memory_mib, profile.cpus) == (memory_mib, cpus)


def test_forward_ports_are_range_checked_on_both_sides():
    with pytest.raises(RunnerError, match="guest port of forward 2222:70000 must be between 1 and 65535"):
        sized_profile(forwards=("2222:70000",))
    profile = sized_profile(forwards=("70000:22",))
    with pytest.raises(RunnerError, match="FWD1 port must be between 1 and 65535"):
        vm_lab.validate_host_ports(profile, {"fwd1": 70000})
    with pytest.raises(RunnerError, match="FWD1 port must be between 1 and 65535"):
        vm_lab.validate_host_ports(profile, {"fwd1": 0})


def test_two_forwards_cannot_share_a_host_port():
    profile = sized_profile(forwards=("2222:22", "2222:80"))
    with pytest.raises(RunnerError, match="FWD1 and FWD2 forwarding ports must differ"):
        vm_lab.validate_host_ports(profile, {"fwd1": 2222, "fwd2": 2222})


def test_more_than_eight_forwards_are_refused():
    with pytest.raises(RunnerError, match="at most 8 port forwards"):
        sized_profile(forwards=tuple(f"{3000 + n}:{n + 1}" for n in range(9)))


def test_a_fixed_size_profile_must_define_its_sizing():
    with pytest.raises(RunnerError, match="fixed-size profile must define"):
        dataclasses.replace(GENERIC_PROFILE, sizing_from_cli=False)
    with pytest.raises(RunnerError, match="guest memory must be between 512 and 8192 MiB"):
        dataclasses.replace(GENERIC_PROFILE, guest_memory_mib=100)
    with pytest.raises(RunnerError, match="guest CPU count must be between 1 and 4"):
        dataclasses.replace(GENERIC_PROFILE, cpus=9)


def test_truenas_front_keeps_its_fixed_sizing_and_gains_no_sizing_options():
    parser = TCG_VM.build_parser()
    base = [
        "start", "--name", "deb1", "--base-disk", "base.qcow2",
        "--ovmf-code", "OVMF_CODE_4M.fd", "--ovmf-vars", "OVMF_VARS_4M.fd",
        "--state-dir", "artifacts/vm-lab/deb1",
    ]
    for option, value in (
        ("--memory-mib", "2048"),
        ("--cpus", "2"),
        ("--forward", "2222:22"),
        ("--display-device", "virtio"),
    ):
        with pytest.raises(SystemExit):
            parser.parse_args(base + [option, value])
    args = parser.parse_args(base)
    assert (args.ssh_port, args.https_port) == (2222, 8443)
    assert (TRUENAS.guest_memory_mib, TRUENAS.cpus) == (3072, 2)


def test_start_refuses_without_an_image_from_flag_or_environment(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path / "admission.lock")
    monkeypatch.delenv("VM_LAB_QEMU_IMAGE", raising=False)
    monkeypatch.setenv("CGROUP_PARENT_DEV_BACKGROUND", "dev-background.slice")
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", "internal")
    docker_calls = []

    def docker_without_the_image(argv, *, check=True, timeout=30):
        # Hermetic: the local-tag lookup never reaches a real daemon; any other docker call is a test failure.
        docker_calls.append(list(argv))
        assert argv == ["docker", "image", "inspect", "vm-lab-qemu:local"], argv
        return subprocess.CompletedProcess(argv, 1, "", "Error response from daemon: No such image: vm-lab-qemu:local")

    monkeypatch.setattr(vm_lab, "docker_run", docker_without_the_image)
    arguments = START_ARGS + ["--state-dir", str(tmp_path), *SIZING]
    assert vm_lab.main(GENERIC_PROFILE, arguments) == 1
    error = capsys.readouterr().err
    assert "vm_lab.py: pass --image or set VM_LAB_QEMU_IMAGE; no image fallback is selected" in error
    assert "`vm-lab image build`" in error
    assert docker_calls == [["docker", "image", "inspect", "vm-lab-qemu:local"]]


# --- labels and shared admission -------------------------------------------


def test_container_carries_the_generic_labels_and_nothing_from_truenas():
    state_identity = "v2:" + "b" * 64
    argv = create_argv(sized_profile(), {"fwd1": 2222}, state_hash=state_identity)
    assert option_values(argv, "--label") == [
        "org.vbpub.vm-lab.vm=true",
        "org.vbpub.vm-lab.state-dir-sha256=" + state_identity,
    ]


def test_all_profiles_share_one_label_registry_and_one_lock_file(monkeypatch, tmp_path):
    assert (TRUENAS.vm_label, TRUENAS.label_value) in vm_lab.KNOWN_VM_LABELS
    assert (GENERIC_PROFILE.vm_label, GENERIC_PROFILE.label_value) in vm_lab.KNOWN_VM_LABELS
    assert len(vm_lab.KNOWN_VM_LABELS) == len(set(vm_lab.KNOWN_VM_LABELS))
    # The registry is closed: an added pair is counted host-wide, so adding one must be a visible change here.
    assert set(vm_lab.KNOWN_VM_LABELS) == {
        (TRUENAS.vm_label, TRUENAS.label_value),
        (GENERIC_PROFILE.vm_label, GENERIC_PROFILE.label_value),
    }
    assert vm_lab.ADMISSION_LOCK_FILENAME == "truenas-tcg-vm-admission.lock"

    git_dir = tmp_path / "git-common"
    git_dir.mkdir()
    monkeypatch.setattr(
        vm_lab.subprocess, "run",
        lambda *_a, **_k: SimpleNamespace(returncode=0, stdout=f"{git_dir}\n", stderr=""),
    )
    assert vm_lab.vm_start_lock_path() == git_dir / "truenas-tcg-vm-admission.lock"


def test_a_second_start_is_refused_naming_the_calling_program(monkeypatch, tmp_path):
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path / "admission.lock")
    with vm_lab.vm_start_admission_lock("tcg_vm.py"):
        with pytest.raises(RunnerError, match="another vm_lab.py start is in progress; retry after it finishes"):
            with vm_lab.vm_start_admission_lock("vm_lab.py"):
                pass


def fake_running_guests(monkeypatch, by_label: dict[tuple[str, str], list[tuple[str, str]]]):
    """Docker answers `ps --filter label=KEY=VALUE` and `inspect ID` from a table.

    The table is keyed by (label key, label value); a query with another value
    finds nothing, as real Docker would.
    """
    names = {container_id: name for guests in by_label.values() for container_id, name in guests}
    ps_calls: list[list[str]] = []

    def fake_docker_run(argv, **_kwargs):
        assert argv[:4] == ["docker", "ps", "-q", "--filter"], argv
        ps_calls.append(argv)
        key, _, value = argv[4].removeprefix("label=").partition("=")
        ids = "\n".join(container_id for container_id, _ in by_label.get((key, value), []))
        return SimpleNamespace(returncode=0, stdout=ids, stderr="")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker_run)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda container_id: {"Name": "/" + names[container_id]})
    return ps_calls


def profile_pair(profile: VmProfile) -> tuple[str, str]:
    return (profile.vm_label, profile.label_value)


def test_admission_counts_truenas_and_generic_guests_together(monkeypatch):
    ps_calls = fake_running_guests(monkeypatch, {
        profile_pair(TRUENAS): [("id-t", "tns-one")],
        profile_pair(GENERIC_PROFILE): [("id-g", "deb-one")],
    })
    active = vm_lab.active_guest_names()
    assert active == ["tns-one", "deb-one"]
    assert [call[4] for call in ps_calls] == [f"label={key}={value}" for key, value in vm_lab.KNOWN_VM_LABELS]
    # One guest of each profile fills a host-wide cap of 2 for BOTH profiles.
    with pytest.raises(RunnerError, match=r"limit 2 reached; active runner\(s\): tns-one, deb-one"):
        vm_lab.validate_active_guest_count(active, 2, GENERIC_PROFILE.max_concurrent_guests)
    with pytest.raises(RunnerError, match=r"limit 2 reached; active runner\(s\): tns-one, deb-one"):
        TCG_VM.validate_active_guest_count(active, 2)
    vm_lab.validate_active_guest_count(active, 3, GENERIC_PROFILE.max_concurrent_guests)


def test_each_known_profile_counts_against_the_others_cap_even_with_a_different_label_value(monkeypatch):
    other = dataclasses.replace(
        GENERIC_PROFILE,
        product="example",
        vm_label="org.vbpub.example.vm",
        state_label="org.vbpub.example.state-dir-sha256",
        label_value="enabled",
    )
    monkeypatch.setattr(vm_lab, "KNOWN_VM_LABELS", (*vm_lab.KNOWN_VM_LABELS, profile_pair(other)))
    ps_calls = fake_running_guests(monkeypatch, {
        profile_pair(TRUENAS): [("id-t", "tns-one")],
        profile_pair(GENERIC_PROFILE): [("id-g", "deb-one")],
        profile_pair(other): [("id-o", "ex-one")],
    })
    active = vm_lab.active_guest_names()
    assert active == ["tns-one", "deb-one", "ex-one"]
    assert "label=org.vbpub.example.vm=enabled" in [call[4] for call in ps_calls]
    assert "label=org.vbpub.example.vm=true" not in [call[4] for call in ps_calls]
    # The TrueNAS and generic starts see the example profile's guest, and the
    # example start sees theirs: the same count serves every profile.
    for caller_max in (TRUENAS.max_concurrent_guests, other.max_concurrent_guests):
        with pytest.raises(RunnerError, match=r"limit 3 reached; active runner\(s\): tns-one, deb-one, ex-one"):
            vm_lab.validate_active_guest_count(active, 3, caller_max)


def test_a_profile_missing_from_the_registry_is_refused_at_start(monkeypatch, tmp_path):
    vm_lab.require_registered_profile(TRUENAS)
    vm_lab.require_registered_profile(GENERIC_PROFILE)
    unknown = dataclasses.replace(GENERIC_PROFILE, product="example", vm_label="org.vbpub.example.vm")
    with pytest.raises(RunnerError, match="org.vbpub.example.vm=true is not in KNOWN_VM_LABELS"):
        vm_lab.require_registered_profile(unknown)
    same_key_other_value = dataclasses.replace(GENERIC_PROFILE, label_value="enabled")
    with pytest.raises(RunnerError, match="is not in KNOWN_VM_LABELS"):
        vm_lab.require_registered_profile(same_key_other_value)

    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path / "admission.lock")
    arguments = START_ARGS + ["--state-dir", str(tmp_path), *SIZING]
    args = vm_lab.build_parser(unknown).parse_args(arguments)
    with pytest.raises(RunnerError, match="is not in KNOWN_VM_LABELS"):
        vm_lab.cmd_start(unknown, args)
    monkeypatch.setattr(vm_lab, "KNOWN_VM_LABELS", (*vm_lab.KNOWN_VM_LABELS, profile_pair(unknown)))
    vm_lab.require_registered_profile(unknown)


def test_secure_boot_refuses_the_plain_pair_before_lock_docker_or_state_write(
    monkeypatch, tmp_path, ovmf_firmware_pairs
):
    args = start_args_with_firmware(
        tmp_path, ovmf_firmware_pairs.plain_code, ovmf_firmware_pairs.plain_vars, "--secure-boot"
    )
    lock_calls = []
    docker_calls = []

    @vm_lab.contextlib.contextmanager
    def recording_lock(*lock_args, **_kwargs):
        lock_calls.append(lock_args)
        yield

    monkeypatch.setattr(vm_lab, "require_unprivileged_start", lambda: None)
    monkeypatch.setattr(vm_lab, "vm_start_admission_lock", recording_lock)
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_kwargs: docker_calls.append(argv))
    monkeypatch.setattr(vm_lab, "_cmd_start", lambda *_args: pytest.fail("plain firmware reached _cmd_start"))

    with pytest.raises(RunnerError, match=r"not OVMF_CODE_4M.secboot.fd.*OVMF_CODE_4M.fd \+ OVMF_VARS_4M.fd"):
        vm_lab.cmd_start(GENERIC_PROFILE, args)

    assert lock_calls == []
    assert docker_calls == []
    assert not (tmp_path / "guest-state").exists()


def test_secure_boot_refuses_a_plain_variables_store(monkeypatch, tmp_path, ovmf_firmware_pairs):
    args = start_args_with_firmware(
        tmp_path, ovmf_firmware_pairs.secure_code, ovmf_firmware_pairs.plain_vars, "--secure-boot"
    )
    lock_calls = []

    @vm_lab.contextlib.contextmanager
    def recording_lock(*lock_args, **_kwargs):
        lock_calls.append(lock_args)
        yield

    monkeypatch.setattr(vm_lab, "require_unprivileged_start", lambda: None)
    monkeypatch.setattr(vm_lab, "vm_start_admission_lock", recording_lock)
    monkeypatch.setattr(vm_lab, "docker_run", lambda *_args, **_kwargs: pytest.fail("plain VARS reached Docker"))
    monkeypatch.setattr(vm_lab, "_cmd_start", lambda *_args: pytest.fail("plain VARS reached _cmd_start"))

    with pytest.raises(RunnerError, match=r"no Microsoft-enrolled PK/KEK/db entries.*OVMF_CODE_4M.fd \+"):
        vm_lab.cmd_start(GENERIC_PROFILE, args)

    assert lock_calls == []
    assert not (tmp_path / "guest-state").exists()


def test_secure_boot_accepts_the_debian_secboot_pair_fixture(monkeypatch, tmp_path, ovmf_firmware_pairs):
    args = start_args_with_firmware(
        tmp_path,
        ovmf_firmware_pairs.secure_code_alias,
        ovmf_firmware_pairs.secure_vars,
        "--secure-boot",
    )
    lock_calls = []
    starts = []

    @vm_lab.contextlib.contextmanager
    def recording_lock(*lock_args, **_kwargs):
        lock_calls.append(lock_args)
        yield

    monkeypatch.setattr(vm_lab, "require_unprivileged_start", lambda: None)
    monkeypatch.setattr(vm_lab, "vm_start_admission_lock", recording_lock)
    monkeypatch.setattr(vm_lab, "_cmd_start", lambda profile, parsed: starts.append((profile, parsed)) or 0)

    assert args.secure_boot is True
    assert vm_lab.cmd_start(GENERIC_PROFILE, args) == 0
    assert lock_calls == [("vm_lab.py", str(tmp_path / "locks"))]
    assert len(starts) == 1
    started_profile, started_args = starts[0]
    assert started_args is args
    assert (started_profile.guest_memory_mib, started_profile.cpus) == (2048, 2)
    assert [(forward.host_port, forward.guest_port) for forward in started_profile.forwards] == [(2222, 22)]


def test_plain_pair_stays_legal_without_secure_boot_intent(monkeypatch, tmp_path, ovmf_firmware_pairs):
    args = start_args_with_firmware(tmp_path, ovmf_firmware_pairs.plain_code, ovmf_firmware_pairs.plain_vars)
    starts = []

    @vm_lab.contextlib.contextmanager
    def recording_lock(*_args, **_kwargs):
        yield

    monkeypatch.setattr(vm_lab, "require_unprivileged_start", lambda: None)
    monkeypatch.setattr(vm_lab, "vm_start_admission_lock", recording_lock)
    monkeypatch.setattr(vm_lab, "_cmd_start", lambda profile, parsed: starts.append((profile, parsed)) or 0)

    assert args.secure_boot is False
    assert vm_lab.cmd_start(GENERIC_PROFILE, args) == 0
    assert len(starts) == 1
    started_profile, started_args = starts[0]
    assert started_args is args
    assert (started_profile.guest_memory_mib, started_profile.cpus) == (2048, 2)
    assert [(forward.host_port, forward.guest_port) for forward in started_profile.forwards] == [(2222, 22)]


def test_admission_with_no_running_guests_lists_none(monkeypatch):
    fake_running_guests(monkeypatch, {})
    assert vm_lab.active_guest_names() == []
    vm_lab.validate_active_guest_count([], 1, 3)


def test_the_concurrent_guest_limit_is_bounded_by_the_profile_maximum():
    with pytest.raises(RunnerError, match="between 1 and 3"):
        vm_lab.validate_max_concurrent_guests(4, GENERIC_PROFILE.max_concurrent_guests)
    with pytest.raises(RunnerError, match="between 1 and 3"):
        vm_lab.validate_max_concurrent_guests(0, GENERIC_PROFILE.max_concurrent_guests)
    assert vm_lab.build_parser(GENERIC_PROFILE).parse_args(
        START_ARGS + ["--state-dir", "s", *SIZING]
    ).max_concurrent_guests == 3


# --- verbs that act on one guest -------------------------------------------


def labelled_guest(profile: VmProfile, state_dir: Path, *, running: bool = True) -> dict:
    return {
        "Config": {"Labels": {
            profile.vm_label: profile.label_value,
            profile.state_label: vm_lab.initialize_state_identity(
                state_dir, allow_existing_state=True
            ),
        }},
        "State": {"Running": running, "Status": "running" if running else "exited"},
    }


def record_qmp(monkeypatch) -> list[tuple[Path, str]]:
    calls: list[tuple[Path, str]] = []
    monkeypatch.setattr(vm_lab, "qmp_command", lambda path, command, *_a, **_k: calls.append((path, command)))
    return calls


def test_console_reset_sends_system_reset_to_a_managed_running_guest(monkeypatch, tmp_path, capsys):
    guest = labelled_guest(GENERIC_PROFILE, tmp_path)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_console_reset(GENERIC_PROFILE, args) == 0
    assert calls == [(tmp_path.resolve() / "qmp.sock", "system_reset")]
    assert "[reset] deb1 received system_reset" in capsys.readouterr().out


def test_console_reset_is_also_available_through_the_truenas_front(monkeypatch, tmp_path):
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(TRUENAS, tmp_path))
    calls = record_qmp(monkeypatch)
    assert TCG_VM.cmd_console_reset(SimpleNamespace(name="tns-a", state_dir=str(tmp_path))) == 0
    assert calls == [(tmp_path.resolve() / "qmp.sock", "system_reset")]
    args = TCG_VM.build_parser().parse_args(["console", "reset", "--name", "tns-a", "--state-dir", "x"])
    assert args.func is vm_lab.cmd_console_reset


def test_status_exposes_qmp_state_and_published_port_mapping(monkeypatch, tmp_path, capsys):
    guest = labelled_guest(GENERIC_PROFILE, tmp_path)
    guest["HostConfig"] = {
        "PortBindings": {
            "2222/tcp": [{"HostIp": "127.0.0.1", "HostPort": "22022"}],
        },
    }
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    monkeypatch.setattr(
        vm_lab,
        "qmp_command",
        lambda _path, command, *_a, **_k: {"status": "running", "running": True} if command == "query-status" else None,
    )
    assert vm_lab.cmd_status(
        GENERIC_PROFILE, SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    ) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["qmp_status"]["status"] == "running"
    assert result["qmp_state"] == "running"
    assert result["published_ports"] == [{
        "container_port": 2222,
        "host_address": "127.0.0.1",
        "host_port": 22022,
    }]


def test_quit_uses_qmp_quit_and_never_docker_kill(monkeypatch, tmp_path, capsys):
    guests = iter([
        labelled_guest(GENERIC_PROFILE, tmp_path),
        labelled_guest(GENERIC_PROFILE, tmp_path, running=False),
    ])
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: next(guests))
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    qmp_calls: list[tuple[Path, str]] = []
    monkeypatch.setattr(
        vm_lab, "qmp_quit", lambda path, command="quit", *_a, **_k: qmp_calls.append((path, command))
    )
    monkeypatch.setattr(vm_lab.time, "sleep", lambda _seconds: None)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_quit(GENERIC_PROFILE, args) == 0
    assert qmp_calls == [(tmp_path.resolve() / "qmp.sock", "quit")]
    assert docker_calls == []
    assert "[quit] deb1 QEMU exited after QMP quit" in capsys.readouterr().out


def test_console_reset_refuses_a_container_without_the_profile_labels(monkeypatch, tmp_path):
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    other_identity = vm_lab.initialize_state_identity(tmp_path, allow_existing_state=True)
    for labels in ({}, {TRUENAS.vm_label: "true", TRUENAS.state_label: other_identity}):
        guest = {"Config": {"Labels": labels}, "State": {"Running": True}}
        monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name, guest=guest: guest)
        with pytest.raises(RunnerError, match="container 'deb1' is not a managed vm-lab TCG VM"):
            vm_lab.cmd_console_reset(GENERIC_PROFILE, args)
    assert calls == []


def test_console_reset_refuses_wrong_state_dir_and_stopped_guest(monkeypatch, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    vm_lab.initialize_state_identity(tmp_path, allow_existing_state=True)
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(GENERIC_PROFILE, other))
    with pytest.raises(RunnerError, match="does not belong to state directory"):
        vm_lab.cmd_console_reset(GENERIC_PROFILE, args)
    monkeypatch.setattr(
        vm_lab, "docker_inspect", lambda _name: labelled_guest(GENERIC_PROFILE, tmp_path, running=False)
    )
    with pytest.raises(RunnerError, match="container 'deb1' is not running"):
        vm_lab.cmd_console_reset(GENERIC_PROFILE, args)
    assert calls == []


@pytest.mark.parametrize("command", ["status", "stop", "force_stop", "quit", "terminate_paused", "destroy"])
def test_single_guest_verbs_refuse_the_other_profiles_guest(command, monkeypatch, tmp_path):
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(TRUENAS, tmp_path))
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="tns-a", state_dir=str(tmp_path))
    handler = getattr(vm_lab, f"cmd_{command}")
    with pytest.raises(RunnerError, match="container 'tns-a' is not a managed vm-lab TCG VM"):
        handler(GENERIC_PROFILE, args)
    assert docker_calls == [] and calls == []


def test_truenas_keeps_its_own_refusal_message_for_a_generic_guest(monkeypatch, tmp_path):
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(GENERIC_PROFILE, tmp_path))
    with pytest.raises(RunnerError, match="container 'deb1' is not a managed TrueNAS TCG VM"):
        TCG_VM.cmd_destroy(SimpleNamespace(name="deb1", state_dir=str(tmp_path)))


def test_destroy_removes_only_a_stopped_guest_of_its_own_profile(monkeypatch, tmp_path, capsys):
    docker_calls: list[list[str]] = []
    guests = iter([labelled_guest(GENERIC_PROFILE, tmp_path),
                   labelled_guest(GENERIC_PROFILE, tmp_path, running=False)])
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: next(guests))
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    args = SimpleNamespace(name="deb1")
    with pytest.raises(RunnerError, match="refusing to destroy a running guest"):
        vm_lab.cmd_destroy(GENERIC_PROFILE, args)
    assert docker_calls == []
    assert vm_lab.cmd_destroy(GENERIC_PROFILE, args) == 0
    assert docker_calls == [["docker", "rm", "deb1"]]
    assert "[destroyed] removed stopped container deb1" in capsys.readouterr().out


# --- resume identity -------------------------------------------------------


def manifest_for(profile: VmProfile, tmp_path: Path, host_ports: dict[str, int]) -> dict:
    base = tmp_path / "base.qcow2"
    code = tmp_path / "OVMF_CODE_4M.fd"
    variables = tmp_path / "OVMF_VARS_4M.fd"
    for path, content in ((base, b"base"), (code, b"code"), (variables, b"vars")):
        if not path.exists():  # rewriting would change mtime and make manifests differ for the wrong reason
            path.write_bytes(content)
    return vm_lab.runner_manifest(
        profile,
        name="deb1",
        base_disk=base,
        firmware_code=code,
        firmware_vars=variables,
        image_id="sha256:image",
        network="internal",
        cgroup_parent="dev-background.slice",
        host_ports=host_ports,
    )


def test_manifest_records_sizing_and_both_ports_of_every_cli_forward(tmp_path):
    manifest = manifest_for(sized_profile(memory_mib=2048, cpus=3), tmp_path, {"fwd1": 2222})
    assert manifest["guest_memory_mib"] == 2048
    assert manifest["memory_bytes"] == manifest["memory_swap_bytes"] == 2560 * 1024 * 1024
    assert manifest["cpu_nano_cpus"] == 3_000_000_000
    assert (manifest["fwd1_port"], manifest["fwd1_guest_port"]) == (2222, 22)
    assert "ssh_port" not in manifest and "https_port" not in manifest


def test_resume_refuses_a_changed_guest_port_memory_or_cpu_count(tmp_path):
    path = tmp_path / "runner.json"
    original = manifest_for(sized_profile(), tmp_path, {"fwd1": 2222})
    vm_lab.write_runner_manifest(path, original)
    vm_lab.check_runner_manifest(path, original)
    for changed in (
        manifest_for(sized_profile(forwards=("2222:2200",)), tmp_path, {"fwd1": 2222}),
        manifest_for(sized_profile(memory_mib=4096), tmp_path, {"fwd1": 2222}),
        manifest_for(sized_profile(cpus=4), tmp_path, {"fwd1": 2222}),
    ):
        with pytest.raises(RunnerError, match="resume identity differs"):
            vm_lab.check_runner_manifest(path, changed)


def test_resume_accepts_omitting_the_config_disk_but_still_expects_it_afterwards(tmp_path):
    """The install-then-boot-media-free workflow (VML-BL-34).

    A guest recorded WITH a config disk must be resumable WITHOUT one: that is the documented second
    stage, booting the installed disk with no media attached. The recorded entry is an input, so it is
    kept in the record — a later resume still expects it — and the omission alone is not an identity
    change. Refusing it (the old `differing: config_disk`) made `--resume` unusable for that stage.
    """
    path = tmp_path / "runner.json"
    config_disk = tmp_path / "config.img"
    base = tmp_path / "base.qcow2"
    code = tmp_path / "OVMF_CODE_4M.fd"
    variables = tmp_path / "OVMF_VARS_4M.fd"
    for created, content in ((base, b"base"), (code, b"code"), (variables, b"vars"),
                             (config_disk, b"config")):
        created.write_bytes(content)
    with_config = vm_lab.runner_manifest(
        sized_profile(),
        name="deb1",
        base_disk=base,
        firmware_code=code,
        firmware_vars=variables,
        image_id="sha256:image",
        network="internal",
        cgroup_parent="dev-background.slice",
        host_ports={"fwd1": 2222},
        config_disk=config_disk,
    )
    without_config = {k: v for k, v in with_config.items() if k != "config_disk"}
    vm_lab.write_runner_manifest(path, with_config)

    # omitting it is accepted
    vm_lab.check_runner_manifest(path, without_config, allow_config_disk_omission=True)
    # ...and the record still carries it, so the next resume expects it again
    stored = json.loads(path.read_text())
    assert "config_disk" in vm_lab.resume_runner_manifest(
        stored,
        expected=without_config,
        serial_console=False,
        boot_order="c",
    )
    # a DIFFERENT config disk is still an identity change, with or without the allowance
    other = tmp_path / "other.img"
    other.write_bytes(b"other")
    changed = dict(without_config)
    changed["config_disk"] = vm_lab.file_identity(other)
    for allowance in (False, True):
        with pytest.raises(RunnerError, match="differing: config_disk"):
            vm_lab.check_runner_manifest(path, changed, allow_config_disk_omission=allowance)


def test_truenas_manifest_keeps_its_historical_keys(tmp_path):
    manifest = manifest_for(TRUENAS, tmp_path, {"ssh": 2222, "https": 8443})
    assert (manifest["ssh_port"], manifest["https_port"]) == (2222, 8443)
    assert manifest["cpu_nano_cpus"] == 2_000_000_000
    assert manifest["memory_bytes"] == 3_758_096_384
    assert manifest["guest_memory_mib"] == 3072
    assert not any(key.endswith("_guest_port") for key in manifest)


def test_manifest_refuses_host_ports_that_do_not_match_the_profile(tmp_path):
    with pytest.raises(RunnerError, match="host ports must name exactly"):
        manifest_for(sized_profile(), tmp_path, {"ssh": 2222})


# --- the two profiles build separate scripts --------------------------------


def test_truenas_script_has_no_generic_text_and_generic_script_has_no_truenas_text():
    truenas_script = vm_lab.host_command_script(TRUENAS)
    generic_script = vm_lab.host_command_script(sized_profile(forwards=("2222:22", "8443:443")))
    generic_argv = create_argv(sized_profile(), {"fwd1": 2222}, host_media="/host/x.iso")

    assert "id=truenasdata${index}" in truenas_script
    assert "serial=TNEXTRA" in truenas_script
    assert "${VM_SSH_PORT}-:22,hostfwd=tcp:0.0.0.0:${VM_HTTPS_PORT}-:443" in truenas_script
    assert "-smp 2 " in truenas_script and "-m 3072 " in truenas_script
    for generic_only in ("vmlab", "VMLAB", "VM_FWD", "vm-lab"):
        assert generic_only not in truenas_script

    assert "vmlabdata" in generic_script and "VMLAB" in generic_script and "VM_FWD1_PORT" in generic_script
    haystacks = [generic_script, "\n".join(generic_argv)]
    for text in haystacks:
        lowered = text.lower()
        assert "truenas" not in lowered
        assert "tnextra" not in lowered
    assert "dst=/media/vm-lab-readonly.iso,readonly" in "\n".join(generic_argv)


def test_generic_help_is_product_neutral_and_truenas_help_is_unchanged(capsys):
    with pytest.raises(SystemExit):
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(["--help"])
    generic_help = capsys.readouterr().out
    assert "truenas" not in generic_help.lower()
    assert "tcg_vm" not in generic_help
    # argparse re-wraps the description to the terminal width; compare without line breaks.
    assert "state directory of the project that owns it" in " ".join(generic_help.split())
    with pytest.raises(SystemExit):
        TCG_VM.build_parser().parse_args(["--help"])
    truenas_help = capsys.readouterr().out
    assert "Run up to three bounded TrueNAS QEMU/TCG guests in the host background slice." in truenas_help


def test_truenas_docker_argv_is_built_from_its_profile_values():
    argv = create_argv(TRUENAS, {"ssh": 2222, "https": 8443}, host_media="/host/x.iso")
    assert option_values(argv, "--cpus") == ["2"]
    assert option_values(argv, "--memory") == ["3758096384"]
    assert option_values(argv, "--label")[0] == "org.vbpub.truenas.tcg-vm=true"
    environment = option_values(argv, "--env")
    assert environment[:3] == ["VM_NAME=deb1", "VM_SSH_PORT=2222", "VM_HTTPS_PORT=8443"]
    assert "VM_READONLY_MEDIA=/media/truenas-readonly.iso" in environment


# --- force-stop: the explicit verb for a guest that ignores ACPI (VML-BL-12) --


def test_force_stop_terminates_a_running_guest_and_keeps_its_state(monkeypatch, tmp_path, capsys):
    """A guest that ignores ACPI is terminated with docker kill, and the disk is kept."""
    guests = iter([labelled_guest(GENERIC_PROFILE, tmp_path),
                   labelled_guest(GENERIC_PROFILE, tmp_path, running=False)])
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: next(guests))
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_force_stop(GENERIC_PROFILE, args) == 0
    assert docker_calls == [["docker", "kill", "deb1"]]
    assert calls == [(tmp_path.resolve() / "qmp.sock", "query-status")]
    out = capsys.readouterr().out
    assert "[force-stopped] deb1 QEMU process terminated without guest shutdown" in out
    # the verb must never remove the container: that is `destroy`'s job, and it would lose the disk
    assert not any(argv[:2] == ["docker", "rm"] for argv in docker_calls)


def test_force_stop_still_terminates_when_qmp_does_not_answer(monkeypatch, tmp_path, capsys):
    """The wedged-guest case: QMP is unreachable, and that is precisely why this verb exists."""

    def no_qmp(_path, _command, *_a, **_k):
        raise RunnerError("cannot connect to the QMP socket")

    guests = iter([labelled_guest(GENERIC_PROFILE, tmp_path),
                   labelled_guest(GENERIC_PROFILE, tmp_path, running=False)])
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: next(guests))
    monkeypatch.setattr(vm_lab, "qmp_command", no_qmp)
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_force_stop(GENERIC_PROFILE, args) == 0
    assert docker_calls == [["docker", "kill", "deb1"]]
    out = capsys.readouterr().out
    assert "QMP did not answer" in out
    assert "'unavailable'" in out


def test_force_stop_still_terminates_when_qmp_answers_with_junk(monkeypatch, tmp_path, capsys):
    """A half-crashed QEMU accepts the socket but emits unparseable JSON.

    qmp_command parses every reply with json.loads, so junk raises JSONDecodeError (a ValueError). That is the
    worst wedged-guest case, and the catch must include ValueError or the exception escapes before `docker kill`
    and the guest is LEFT RUNNING — the inverse of this verb's contract.
    """
    import json as _json

    def junk_qmp(_path, _command, *_a, **_k):
        raise _json.JSONDecodeError("Expecting value", "", 0)

    guests = iter([labelled_guest(GENERIC_PROFILE, tmp_path),
                   labelled_guest(GENERIC_PROFILE, tmp_path, running=False)])
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: next(guests))
    monkeypatch.setattr(vm_lab, "qmp_command", junk_qmp)
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_force_stop(GENERIC_PROFILE, args) == 0
    assert docker_calls == [["docker", "kill", "deb1"]]
    out = capsys.readouterr().out
    assert "QMP did not answer" in out


def test_force_stop_refuses_an_other_profiles_guest(monkeypatch, tmp_path):
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(TRUENAS, tmp_path))
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="tns-a", state_dir=str(tmp_path))
    with pytest.raises(RunnerError, match="container 'tns-a' is not a managed vm-lab TCG VM"):
        vm_lab.cmd_force_stop(GENERIC_PROFILE, args)
    assert docker_calls == [] and calls == []


def test_force_stop_refuses_a_state_directory_that_is_not_the_guest(monkeypatch, tmp_path):
    """A mismatched state dir must refuse before killing anything."""
    other = tmp_path / "other"
    other.mkdir()
    vm_lab.initialize_state_identity(tmp_path, allow_existing_state=True)
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: labelled_guest(GENERIC_PROFILE, other))
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    with pytest.raises(RunnerError, match="state directory does not match container 'deb1'"):
        vm_lab.cmd_force_stop(GENERIC_PROFILE, args)
    assert docker_calls == []


def test_force_stop_reports_an_already_stopped_guest_and_does_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        vm_lab, "docker_inspect", lambda _name: labelled_guest(GENERIC_PROFILE, tmp_path, running=False)
    )
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(vm_lab, "docker_run", lambda argv, **_k: docker_calls.append(argv))
    calls = record_qmp(monkeypatch)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path))
    assert vm_lab.cmd_force_stop(GENERIC_PROFILE, args) == 0
    assert docker_calls == [] and calls == []
    assert "[aborted] deb1 is already exited" in capsys.readouterr().out


# --- cleanup_failed_start: a failed start must never leave a guest running (VML-BL-13) ---


class _FakeInspect:
    """A docker inspect result object with the fields cleanup_failed_start reads."""

    def __init__(self, returncode: int, stdout: str, stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _state_json(running: bool) -> str:
    """Fixture for `docker inspect --format '{{json .State}}'`."""
    return json.dumps({"Running": running})


def _full_inspect_json(running: bool) -> str:
    """Fixture for production `docker inspect --format '{{json .}}'`."""
    return json.dumps({"State": {"Running": running}})


def _fake_clock(step: float | None = None):
    """An increasing stand-in for vm_lab.time.

    cleanup_failed_start polls in `while time.monotonic() < deadline` loops and sleeps inside them. A fake
    whose monotonic() always returns the same value can never reach the deadline, so each pass appends to
    docker_calls until the 1 GiB gate lane is OOM-killed (measured 2026-12-13: exit 137 with
    slice_oom_kill_delta=3). The fake sleep therefore advances the clock, by the real sleep duration unless
    `step` says otherwise.
    """
    clock = {"now": 0.0}
    if step is not None and step <= 0:
        # A zero (or negative) step would make the clock stand still again, which is the exact defect this
        # helper exists to prevent: a poll loop under it never reaches its deadline. Refuse it loudly.
        raise ValueError("_fake_clock step must be > 0; a frozen clock re-creates the OOM-per-masquerade")

    def monotonic() -> float:
        return clock["now"]

    def sleep(seconds: float) -> None:
        clock["now"] += step if step is not None else seconds

    return type("T", (), {"monotonic": staticmethod(monotonic), "sleep": staticmethod(sleep)})


def _assert_kill_then_rm_once(docker_calls: list[list[str]]) -> None:
    """A force-stop path issues exactly one kill, then exactly one rm."""
    kill_call = ["docker", "kill", "deb1"]
    rm_call = ["docker", "rm", "deb1"]
    kill_indexes = [
        index for index, call in enumerate(docker_calls) if call[:2] == ["docker", "kill"]
    ]
    rm_indexes = [
        index for index, call in enumerate(docker_calls) if call[:2] == ["docker", "rm"]
    ]
    assert len(kill_indexes) == 1
    assert docker_calls[kill_indexes[0]] == kill_call
    assert len(rm_indexes) == 1
    assert docker_calls[rm_indexes[0]] == rm_call
    assert kill_indexes[0] < rm_indexes[0]


def _assert_only_rm_once(docker_calls: list[list[str]]) -> None:
    """A stopped-container path issues exactly one rm and no kill."""
    kill_indexes = [
        index for index, call in enumerate(docker_calls) if call[:2] == ["docker", "kill"]
    ]
    rm_indexes = [
        index for index, call in enumerate(docker_calls) if call[:2] == ["docker", "rm"]
    ]
    assert len(kill_indexes) == 0
    assert len(rm_indexes) == 1
    assert docker_calls[rm_indexes[0]] == ["docker", "rm", "deb1"]


def _assert_unresolved_removal(result: str, removal_error: str, diagnostic: str) -> None:
    """A removal failure keeps its rm error, reports the owning diagnostic, and claims no success."""
    assert removal_error in result
    assert diagnostic in result
    assert "container absence confirmed" not in result
    assert "stopped container removed" not in result


def test_cleanup_failed_start_removes_a_container_that_never_came_up(monkeypatch, tmp_path):
    """No QMP socket (a placement or network-identity failure): force-stop instead of leaving it running."""
    docker_calls: list[list[str]] = []
    guest = _full_inspect_json(True)
    state = {"running": True}

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[:2] == ["docker", "kill"]:
            state["running"] = False
            return _FakeInspect(0, "")
        if argv[:2] == ["docker", "inspect"]:
            if argv[-1] == "{{json .}}":
                return _FakeInspect(0, guest)
            return _FakeInspect(0, _state_json(state["running"]))
        return _FakeInspect(0, "")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    monkeypatch.setattr(vm_lab, "time", _fake_clock())
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    _assert_kill_then_rm_once(docker_calls)
    inspect_calls = [call for call in docker_calls if call[:2] == ["docker", "inspect"]]
    assert inspect_calls
    assert all(
        call[:5] == ["docker", "inspect", "--type", "container", "deb1"]
        for call in inspect_calls
    )
    assert "force-stopped" in result
    assert "no QMP socket" in result
    assert "guest force-stopped (no QMP socket was available)" in result
    assert "container absence confirmed by docker rm exited 0" in result
    # a runaway poll would not fail any assertion above, it would just eat the lane container
    assert len(docker_calls) <= 10


def test_cleanup_failed_start_force_stops_after_a_graceful_timeout(monkeypatch, tmp_path):
    """ACPI was requested but ignored: the bounded wait ends in a force-stop, not a left-behind guest."""
    # The graceful branch is only reachable when the socket exists, so create it: without it this test would
    # take the no-socket path and "pass" while never sending the powerdown its comment claims.
    (tmp_path / "qmp.sock").touch()
    docker_calls: list[list[str]] = []
    state = {"running": True}
    qmp_commands: list[str] = []

    def fake_qmp(_path, command, *_a, **_k):
        qmp_commands.append(command)
        return {"running": True}

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[:2] == ["docker", "kill"]:
            state["running"] = False
            return _FakeInspect(0, "")
        if argv[-1] == "{{json .}}":
            return _FakeInspect(0, _full_inspect_json(True))
        return _FakeInspect(0, _state_json(state["running"]))

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    monkeypatch.setattr(vm_lab, "qmp_command", fake_qmp)
    monkeypatch.setattr(vm_lab, "time", _fake_clock())
    result = vm_lab.cleanup_failed_start("deb1", tmp_path, timeout=5)
    # the graceful system_powerdown was sent, the bounded wait expired, and only then the kill
    assert qmp_commands == ["system_powerdown"]
    _assert_kill_then_rm_once(docker_calls)
    assert "force-stopped" in result
    assert "no QMP socket" not in result
    assert len(docker_calls) <= 20


def test_cleanup_failed_start_is_still_graceful_when_the_guest_answers(monkeypatch, tmp_path):
    """The happy path must stay graceful: no kill when the guest shuts down within the timeout."""
    (tmp_path / "qmp.sock").touch()
    docker_calls: list[list[str]] = []
    state = {"running": True}

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[-1] == "{{json .}}":
            return _FakeInspect(0, _full_inspect_json(True))
        return _FakeInspect(0, _state_json(state["running"]))

    def fake_qmp(_path, command, *_a, **_k):
        state["running"] = False
        return {"running": True}

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    monkeypatch.setattr(vm_lab, "qmp_command", fake_qmp)
    monkeypatch.setattr(vm_lab, "time", _fake_clock())
    result = vm_lab.cleanup_failed_start("deb1", tmp_path, timeout=1)
    _assert_only_rm_once(docker_calls)
    assert "shut down gracefully" in result
    assert len(docker_calls) <= 10


def test_cleanup_failed_start_attempts_removal_when_initial_inspect_is_indeterminate(
    monkeypatch, tmp_path
):
    docker_calls: list[list[str]] = []
    daemon_error = "Error response from daemon: permission denied"

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[:2] == ["docker", "inspect"]:
            return _FakeInspect(1, "", daemon_error)
        return _FakeInspect(0, "")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    assert "already absent" not in result
    assert "indeterminate" in result
    assert daemon_error in result
    _assert_kill_then_rm_once(docker_calls)


def test_cleanup_failed_start_attempts_removal_when_post_kill_inspect_is_indeterminate(
    monkeypatch, tmp_path
):
    docker_calls: list[list[str]] = []
    daemon_error = "Error response from daemon: permission denied"

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[:2] == ["docker", "kill"]:
            return _FakeInspect(0, "")
        if argv[:2] == ["docker", "inspect"]:
            if argv[-1] == "{{json .}}":
                return _FakeInspect(0, _full_inspect_json(True))
            return _FakeInspect(1, "", daemon_error)
        return _FakeInspect(0, "")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    assert "already absent" not in result
    assert "indeterminate" in result
    assert daemon_error in result
    assert "container state is indeterminate" in result
    assert "container absence confirmed by docker rm exited 0" in result
    _assert_kill_then_rm_once(docker_calls)


def test_cleanup_failed_start_skips_removal_only_for_typed_absence(monkeypatch, tmp_path):
    calls: list[list[str]] = []

    def fake_docker(argv, **_kwargs):
        calls.append(argv)
        assert argv[:5] == ["docker", "inspect", "--type", "container", "deb1"]
        return _FakeInspect(
            1,
            "",
            "Error response from daemon: No such container: deb1",
        )

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    assert result == "container is already absent"
    assert [call[:2] for call in calls] == [["docker", "inspect"]]


def _cleanup_after_failed_initial_inspect(monkeypatch, tmp_path, failure):
    docker_calls: list[list[str]] = []
    first_inspect = {"pending": True}

    def fake_docker(argv, **_kwargs):
        docker_calls.append(argv)
        if argv[:2] == ["docker", "inspect"] and first_inspect["pending"]:
            first_inspect["pending"] = False
            if isinstance(failure, BaseException):
                raise failure
            return failure
        if argv[:2] == ["docker", "inspect"]:
            return _FakeInspect(0, _state_json(False))
        if argv[:2] == ["docker", "kill"]:
            return _FakeInspect(1, "", "docker kill permission denied")
        if argv[:2] == ["docker", "rm"]:
            return _FakeInspect(1, "", "docker rm permission denied")
        raise AssertionError(f"unexpected Docker call: {argv}")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    _assert_kill_then_rm_once(docker_calls)
    assert "docker kill permission denied" in result
    assert "docker rm permission denied" in result
    assert "container absence confirmed" not in result
    assert "stopped container removed" not in result
    return result, docker_calls


def test_cleanup_failed_start_attempts_force_cleanup_when_initial_inspect_raises_oserror(
    monkeypatch, tmp_path
):
    result, _calls = _cleanup_after_failed_initial_inspect(
        monkeypatch, tmp_path, OSError("inspect transport failed")
    )
    assert "indeterminate" in result
    assert "inspect transport failed" in result


def test_cleanup_failed_start_attempts_force_cleanup_when_initial_inspect_times_out(
    monkeypatch, tmp_path
):
    timeout = subprocess.TimeoutExpired(["docker", "inspect"], 30)
    result, _calls = _cleanup_after_failed_initial_inspect(monkeypatch, tmp_path, timeout)
    assert "indeterminate" in result
    assert "timed out" in result


def test_cleanup_failed_start_attempts_force_cleanup_when_initial_inspect_is_malformed(
    monkeypatch, tmp_path
):
    result, _calls = _cleanup_after_failed_initial_inspect(
        monkeypatch, tmp_path, _FakeInspect(0, "{not-json")
    )
    assert "indeterminate" in result
    assert "malformed" in result


@pytest.mark.parametrize(
    ("payload", "cause"),
    [
        (json.dumps({}), "State is missing"),
        (json.dumps({"State": {}}), "Running is missing"),
        (json.dumps({"State": []}), "State is not an object"),
        (json.dumps({"State": {"Running": "yes"}}), "Running is not a boolean"),
        (json.dumps([]), "the returned document is not an object"),
        # r11 regression payload: the initial full inspect returned State only.
        (
            _state_json(True),
            "State is missing",
        ),
    ],
)
def test_cleanup_failed_start_attempts_force_cleanup_when_initial_inspect_wrong_shape(
    monkeypatch, tmp_path, payload, cause
):
    result, _calls = _cleanup_after_failed_initial_inspect(
        monkeypatch, tmp_path, _FakeInspect(0, payload)
    )
    assert "indeterminate" in result
    assert "wrong shape at State.Running" in result
    assert cause in result


def test_cleanup_failed_start_reports_an_initial_stopped_container_removal_error(
    monkeypatch, tmp_path
):
    calls: list[list[str]] = []
    removal_error = "Error response from daemon: permission denied"

    def fake_docker(argv, **_kwargs):
        calls.append(argv)
        if argv[:2] == ["docker", "inspect"]:
            assert argv == [
                "docker",
                "inspect",
                "--type",
                "container",
                "deb1",
                "--format",
                "{{json .}}",
            ]
            return _FakeInspect(0, _full_inspect_json(False))
        if argv[:2] == ["docker", "rm"]:
            return _FakeInspect(1, "", removal_error)
        raise AssertionError(f"unexpected Docker call: {argv}")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    _assert_only_rm_once(calls)
    _assert_unresolved_removal(
        result, removal_error, "stopped container removal is indeterminate"
    )


def test_cleanup_failed_start_reports_a_graceful_removal_error(monkeypatch, tmp_path):
    (tmp_path / "qmp.sock").touch()
    calls: list[list[str]] = []
    removal_error = "Error response from daemon: permission denied"

    def fake_docker(argv, **_kwargs):
        calls.append(argv)
        if argv[:2] == ["docker", "inspect"]:
            if argv[-1] == "{{json .}}":
                return _FakeInspect(0, _full_inspect_json(True))
            return _FakeInspect(0, _state_json(False))
        if argv[:2] == ["docker", "rm"]:
            return _FakeInspect(1, "", removal_error)
        raise AssertionError(f"unexpected Docker call: {argv}")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *_a, **_k: {"running": True})
    result = vm_lab.cleanup_failed_start("deb1", tmp_path, timeout=1)
    _assert_only_rm_once(calls)
    _assert_unresolved_removal(
        result, removal_error, "stopped container removal is indeterminate"
    )


def test_cleanup_failed_start_reports_a_force_stop_removal_error(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    removal_error = "Error response from daemon: permission denied"
    state = {"running": True}

    def fake_docker(argv, **_kwargs):
        calls.append(argv)
        if argv[:2] == ["docker", "kill"]:
            state["running"] = False
            return _FakeInspect(0, "")
        if argv[:2] == ["docker", "inspect"]:
            if argv[-1] == "{{json .}}":
                return _FakeInspect(0, _full_inspect_json(state["running"]))
            return _FakeInspect(0, _state_json(state["running"]))
        if argv[:2] == ["docker", "rm"]:
            return _FakeInspect(1, "", removal_error)
        raise AssertionError(f"unexpected Docker call: {argv}")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    _assert_kill_then_rm_once(calls)
    _assert_unresolved_removal(
        result,
        removal_error,
        "container cleanup is indeterminate and removal was not confirmed",
    )


def test_cleanup_failed_start_reports_a_force_stop_request_error(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    kill_error = "Error response from daemon: permission denied"
    state = {"running": True}

    def fake_docker(argv, **_kwargs):
        calls.append(argv)
        if argv[:2] == ["docker", "kill"]:
            state["running"] = False
            return _FakeInspect(1, "", kill_error)
        if argv[:2] == ["docker", "inspect"]:
            if argv[-1] == "{{json .}}":
                return _FakeInspect(0, _full_inspect_json(state["running"]))
            return _FakeInspect(0, _state_json(state["running"]))
        if argv[:2] == ["docker", "rm"]:
            state["running"] = False
            return _FakeInspect(0, "")
        raise AssertionError(f"unexpected Docker call: {argv}")

    monkeypatch.setattr(vm_lab, "docker_run", fake_docker)
    result = vm_lab.cleanup_failed_start("deb1", tmp_path)
    _assert_kill_then_rm_once(calls)
    assert kill_error in result
    assert "force-stopped" not in result
