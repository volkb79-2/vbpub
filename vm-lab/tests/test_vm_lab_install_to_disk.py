"""Install from media, then boot the installed disk: boot inputs are records, not the guest's identity.

The fake Docker boundary of `test_vm_lab_plain_host.py` is reused (the same container-argv parser),
so the assertions are about what one start asks Docker to run and what `runner.json` records, never
about how the launcher builds its argv. The UID a start reads comes from `conftest.py`, so nothing
here depends on the UID the gate runs as.
"""

from __future__ import annotations

import dataclasses
import json
import os

import pytest

from vm_lab import GENERIC_PROFILE
from vm_lab import core as vm_lab

from test_vm_lab_plain_host import (  # noqa: F401  (the fakes of the plain-host start tests)
    DockerBoundary,
    ForbiddenDocker,
    docker_configuration,
    docker_mounts,
    install_start_fakes,
    run_to_docker,
    start_arguments,
)

CDROM_DESTINATION = "/media/vm-lab-readonly.iso"


def state_of(root):
    return root.resolve() / "state"


def recorded(root) -> dict:
    return json.loads((state_of(root) / "runner.json").read_text())


def installed(root) -> None:
    """Stand in for the disk the guest installed onto: a resumed qcow2 guest needs its overlay."""
    (state_of(root) / "disk-overlay.qcow2").write_bytes(b"QFI\xfb installed disk")


def assert_refused(root, monkeypatch, capsys, *extra: str, reason: str = "resume identity differs") -> None:
    """A refused resume reaches no `docker run` and leaves the state directory untouched."""
    boundary = DockerBoundary()
    install_start_fakes(monkeypatch, root, boundary, plain_host=True)
    result = vm_lab.main(GENERIC_PROFILE, start_arguments(root, *extra) + ["--plain-host", "--resume"])
    assert result == 1
    assert boundary.create_argv is None
    assert reason in capsys.readouterr().err


def test_install_media_then_a_media_less_disk_boot_is_accepted(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    result, install_argv = run_to_docker(
        tmp_path, monkeypatch, "--seed-iso", str(media), "--boot-order", "dc"
    )
    assert result == 1  # the fake boundary stops at `docker run`
    capsys.readouterr()
    install_manifest = recorded(tmp_path)
    assert install_manifest["boot_order"] == "dc"
    assert install_manifest["readonly_media"]["sha256"]
    assert CDROM_DESTINATION in docker_mounts(docker_configuration(install_argv))
    assert "-boot order=dc,menu=on" in install_argv[-1]

    installed(tmp_path)
    result, resume_argv = run_to_docker(tmp_path, monkeypatch, "--resume")
    assert result == 1
    capsys.readouterr()
    configuration = docker_configuration(resume_argv)
    assert CDROM_DESTINATION not in docker_mounts(configuration)
    assert "VM_READONLY_MEDIA" not in configuration["environment"]
    assert "VM_MODE=resume" in resume_argv
    assert "-boot order=c,menu=on" in resume_argv[-1]
    resumed = recorded(tmp_path)
    assert "boot_order" not in resumed
    assert resumed["readonly_media"] == install_manifest["readonly_media"]
    assert {key: value for key, value in resumed.items() if key not in ("boot_order", "serial_console")} == {
        key: value for key, value in install_manifest.items() if key not in ("boot_order", "serial_console")
    }


def test_a_resume_with_the_same_media_after_a_media_less_one_is_accepted(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media))
    capsys.readouterr()
    installed_manifest = recorded(tmp_path)
    installed(tmp_path)
    assert run_to_docker(tmp_path, monkeypatch, "--resume")[0] == 1
    capsys.readouterr()
    assert recorded(tmp_path) == installed_manifest  # nothing this start owns changed: no rewrite
    assert run_to_docker(tmp_path, monkeypatch, "--resume", "--seed-iso", str(media))[0] == 1
    capsys.readouterr()
    assert recorded(tmp_path) == installed_manifest


def test_a_different_iso_is_refused_even_after_a_media_less_resume(monkeypatch, tmp_path, capsys):
    first = tmp_path / "installer.iso"
    second = tmp_path / "other.iso"
    first.write_bytes(b"installer media")
    second.write_bytes(b"a different installer")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(first))
    capsys.readouterr()
    manifest_path = state_of(tmp_path) / "runner.json"
    recorded_bytes = manifest_path.read_bytes()

    installed(tmp_path)
    assert run_to_docker(tmp_path, monkeypatch, "--resume")[0] == 1
    capsys.readouterr()
    assert manifest_path.read_bytes() == recorded_bytes  # the recorded entry stays

    assert_refused(tmp_path, monkeypatch, capsys, "--seed-iso", str(second))
    assert manifest_path.read_bytes() == recorded_bytes


def test_a_dc_resume_keeps_the_boot_order_record(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media))
    capsys.readouterr()
    installed(tmp_path)
    assert run_to_docker(
        tmp_path, monkeypatch, "--resume", "--seed-iso", str(media), "--boot-order", "dc"
    )[0] == 1
    capsys.readouterr()
    assert recorded(tmp_path)["boot_order"] == "dc"


def test_a_media_less_resume_does_not_need_the_recorded_iso_file(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media), "--boot-order", "dc")
    capsys.readouterr()
    media_path = media.resolve()
    media.unlink()
    installed(tmp_path)
    assert run_to_docker(tmp_path, monkeypatch, "--resume")[0] == 1
    capsys.readouterr()
    resumed = recorded(tmp_path)
    assert resumed["readonly_media"]["path"] == str(media_path)
    assert "boot_order" not in resumed


def test_dc_without_media_is_still_refused_on_resume(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media), "--boot-order", "dc")
    capsys.readouterr()
    assert_refused(
        tmp_path,
        monkeypatch,
        capsys,
        "--boot-order",
        "dc",
        reason="--boot-order dc requires --readonly-media, --iso, or --seed-iso",
    )


@pytest.mark.parametrize(
    "early",
    [["--cpu-shares", "32"], ["--config-disk"]],
    ids=["cpu-shares", "config-disk"],
)
def test_a_refused_resume_for_another_identity_field_writes_nothing(monkeypatch, tmp_path, capsys, early):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media), "--cpu-shares", "64")
    capsys.readouterr()
    manifest_path = state_of(tmp_path) / "runner.json"
    recorded_bytes = manifest_path.read_bytes()
    extra = list(early)
    if early == ["--config-disk"]:
        config = tmp_path / "config.img"
        config.write_bytes(b"config")
        extra.append(str(config))
    installed(tmp_path)
    assert_refused(tmp_path, monkeypatch, capsys, *extra)
    assert manifest_path.read_bytes() == recorded_bytes


def test_a_refused_resume_names_the_field_that_differs(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media), "--cpu-shares", "64")
    capsys.readouterr()
    manifest_path = state_of(tmp_path) / "runner.json"
    recorded_bytes = manifest_path.read_bytes()
    installed(tmp_path)
    boundary = DockerBoundary()
    install_start_fakes(monkeypatch, tmp_path, boundary, plain_host=True)
    result = vm_lab.main(
        GENERIC_PROFILE, start_arguments(tmp_path, "--cpu-shares", "32") + ["--plain-host", "--resume"]
    )
    assert result == 1
    assert boundary.create_argv is None
    err = capsys.readouterr().err
    assert "resume identity differs" in err
    assert "differing: cpu_shares" in err
    assert manifest_path.read_bytes() == recorded_bytes


def test_an_empty_media_value_on_a_media_less_resume_is_refused(monkeypatch, tmp_path, capsys):
    media = tmp_path / "installer.iso"
    media.write_bytes(b"installer media")
    run_to_docker(tmp_path, monkeypatch, "--seed-iso", str(media), "--boot-order", "dc")
    capsys.readouterr()
    manifest_path = state_of(tmp_path) / "runner.json"
    recorded_bytes = manifest_path.read_bytes()
    installed(tmp_path)
    # `--seed-iso ""` is what an unset variable behind `--seed-iso "$SEED"` passes: it is refused
    # rather than read as "no media", so the guest cannot silently boot without its installer.
    assert_refused(
        tmp_path,
        monkeypatch,
        capsys,
        "--seed-iso",
        "",
        reason="--readonly-media needs a path; omit the option for a start without media",
    )
    assert manifest_path.read_bytes() == recorded_bytes
    assert "readonly_media" in recorded(tmp_path)


def test_an_empty_media_value_on_a_first_start_is_refused_too(monkeypatch, tmp_path, capsys):
    boundary = DockerBoundary()
    install_start_fakes(monkeypatch, tmp_path, boundary, plain_host=True)
    result = vm_lab.main(
        GENERIC_PROFILE, start_arguments(tmp_path, "--readonly-media", "") + ["--plain-host"]
    )
    assert result == 1
    assert boundary.create_argv is None
    assert "--readonly-media needs a path" in capsys.readouterr().err
    assert list(state_of(tmp_path).iterdir()) == []
    assert not (tmp_path.resolve() / "admission.lock").exists()


def test_current_uid_is_the_real_uid_without_the_gate_fixture(monkeypatch):
    monkeypatch.undo()  # drop the autouse fixture's stated UID: the seam must read the real one
    assert vm_lab.current_uid() == os.getuid()


def test_the_root_refusal_names_the_front_not_another_program(monkeypatch, tmp_path, capsys):
    front = dataclasses.replace(GENERIC_PROFILE, program="tcg_vm.py")
    monkeypatch.setattr(vm_lab, "docker_run", ForbiddenDocker())
    monkeypatch.setattr(vm_lab, "current_uid", lambda: 0)
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path.resolve() / "admission.lock")
    assert vm_lab.main(front, start_arguments(tmp_path) + ["--plain-host"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("tcg_vm.py: refusing to start a guest as root")
    assert "vm-lab" not in err
    assert list(state_of(tmp_path).iterdir()) == []


def test_a_guest_recorded_without_media_may_add_one_on_resume(monkeypatch, tmp_path, capsys):
    run_to_docker(tmp_path, monkeypatch)
    capsys.readouterr()
    assert "readonly_media" not in recorded(tmp_path)
    media = tmp_path / "added.iso"
    media.write_bytes(b"added media")
    installed(tmp_path)
    assert run_to_docker(tmp_path, monkeypatch, "--resume", "--seed-iso", str(media))[0] == 1
    capsys.readouterr()
    assert recorded(tmp_path)["readonly_media"]["path"] == str(media.resolve())
    assert "boot_order" not in recorded(tmp_path)


def test_start_as_root_is_refused_before_docker_and_writes_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(vm_lab, "docker_run", ForbiddenDocker())
    monkeypatch.setattr(vm_lab, "current_uid", lambda: 0)
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path.resolve() / "admission.lock")
    assert vm_lab.main(GENERIC_PROFILE, start_arguments(tmp_path) + ["--plain-host"]) == 1
    err = capsys.readouterr().err
    assert "refusing to start a guest as root" in err
    assert "unprivileged user in the `docker` group" in err
    assert list(state_of(tmp_path).iterdir()) == []
    assert not (tmp_path.resolve() / "admission.lock").exists()


def test_root_refusal_happens_in_cockpit_mode_too(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(vm_lab, "docker_run", ForbiddenDocker())
    monkeypatch.setattr(vm_lab, "current_uid", lambda: 0)
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path.resolve() / "admission.lock")
    assert vm_lab.main(GENERIC_PROFILE, start_arguments(tmp_path)) == 1
    assert "refusing to start a guest as root" in capsys.readouterr().err
    assert list(state_of(tmp_path).iterdir()) == []
    assert not (tmp_path.resolve() / "admission.lock").exists()


def test_another_verb_is_not_refused_for_root(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(vm_lab, "current_uid", lambda: 0)
    guest = {
        "Config": {
            "Labels": {
                GENERIC_PROFILE.vm_label: GENERIC_PROFILE.label_value,
                # Match this state directory so the status identity check passes.
                GENERIC_PROFILE.state_label: vm_lab.initialize_state_identity(
                    tmp_path, allow_existing_state=True
                ),
            }
        },
        "State": {"Running": False, "Status": "exited", "ExitCode": 0},
        "HostConfig": {},
    }
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: guest)
    assert vm_lab.main(GENERIC_PROFILE, ["status", "--name", "deb1", "--state-dir", str(tmp_path)]) == 0
