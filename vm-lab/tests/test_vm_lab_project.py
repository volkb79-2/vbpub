"""The vm-lab project as a package: console script, wrapper, QEMU image build, image resolution, environment hints.

No Docker, no QEMU and no network: `docker` is a fake runner or a patched `docker_run` in every test.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from vm_lab import GENERIC_PROFILE, RunnerError
from vm_lab import cli as vm_lab_cli
from vm_lab import core as vm_lab

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parent
# The image build context ships inside the package (package data), so a checkout and an installed wheel resolve it alike.
PACKAGE_DIR = Path(vm_lab.__file__).resolve().parent
IMAGE_CONTEXT = PACKAGE_DIR / "qemu-image"


def completed(argv, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(argv, returncode, stdout, stderr)


class FakeRunner:
    def __init__(self, returncode=0):
        self.calls = []
        self.returncode = returncode

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        return completed(argv, self.returncode)


def build_args(tag=vm_lab.DEFAULT_QEMU_IMAGE_TAG, context=None):
    return SimpleNamespace(tag=tag, context=context)


# --- image build -----------------------------------------------------------------------------------------------------


def test_image_build_runs_docker_build_with_the_default_tag_on_the_project_directory(capsys):
    runner = FakeRunner()
    assert vm_lab.cmd_image_build(GENERIC_PROFILE, build_args(), runner=runner) == 0
    assert runner.calls == [
        (["docker", "build", "--tag", "vm-lab-qemu:local", str(IMAGE_CONTEXT)], {"check": False})
    ]
    assert "built vm-lab-qemu:local" in capsys.readouterr().out


# --- image build context (package data) ---------------------------------------------------------------------------------


def test_the_default_context_is_the_qemu_image_directory_inside_the_package():
    context = vm_lab.resolve_image_context(None)
    assert context == IMAGE_CONTEXT
    assert context.parent == Path(vm_lab_cli.__file__).resolve().parent
    assert (context / "Dockerfile").is_file()
    assert vm_lab.QEMU_IMAGE_CONTEXT == context


def test_an_empty_context_option_counts_as_not_given():
    assert vm_lab.resolve_image_context("") == IMAGE_CONTEXT


def test_the_context_option_overrides_the_packaged_directory(tmp_path):
    assert vm_lab.resolve_image_context(str(tmp_path)) == tmp_path
    assert vm_lab.resolve_image_context(str(tmp_path)) != IMAGE_CONTEXT


def test_image_build_without_the_option_uses_the_packaged_context_and_with_it_the_given_one(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    runner = FakeRunner()
    vm_lab.cmd_image_build(GENERIC_PROFILE, build_args(), runner=runner)
    vm_lab.cmd_image_build(GENERIC_PROFILE, build_args(context=str(tmp_path)), runner=runner)
    assert [call[0][-1] for call in runner.calls] == [str(IMAGE_CONTEXT), str(tmp_path)]


def test_pyproject_ships_the_image_directory_as_package_data():
    config = tomllib.loads((PROJECT / "pyproject.toml").read_text())
    assert config["tool"]["setuptools"]["package-data"]["vm_lab"] == ["qemu-image/*"]


def test_a_built_wheel_carries_the_dockerfile_next_to_the_package(tmp_path):
    """Build the wheel from a copy of the project and read its listing; no network, no Docker."""
    source = tmp_path / "source"
    (source / "src").mkdir(parents=True)
    shutil.copytree(PROJECT / "src" / "vm_lab", source / "src" / "vm_lab", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md"):
        shutil.copy(PROJECT / name, source / name)
    out = tmp_path / "wheels"
    env = {**os.environ, "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_VM_LAB": "0.0.0", "PYTHONDONTWRITEBYTECODE": "1"}
    built = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index", "-w", str(out), str(source)],
        env=env, capture_output=True, text=True, check=False,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    (wheel,) = out.glob("vm_lab-*.whl")
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        dockerfile = archive.read("vm_lab/qemu-image/Dockerfile").decode()
    assert "vm_lab/qemu-image/Dockerfile" in names
    assert dockerfile == (IMAGE_CONTEXT / "Dockerfile").read_text()


def test_image_build_takes_a_tag_and_a_context(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    runner = FakeRunner()
    vm_lab.cmd_image_build(GENERIC_PROFILE, build_args("mine:1", str(tmp_path)), runner=runner)
    assert runner.calls[0][0] == ["docker", "build", "--tag", "mine:1", str(tmp_path)]


def test_image_build_failure_is_an_error_with_the_exit_code():
    with pytest.raises(RunnerError, match=r"docker build failed \(3\): docker build --tag vm-lab-qemu:local"):
        vm_lab.cmd_image_build(GENERIC_PROFILE, build_args(), runner=FakeRunner(returncode=3))


def test_image_build_without_a_dockerfile_names_the_context_and_the_flag(tmp_path):
    runner = FakeRunner()
    with pytest.raises(RunnerError, match=r"no Dockerfile in .*--context"):
        vm_lab.cmd_image_build(GENERIC_PROFILE, build_args(context=str(tmp_path)), runner=runner)
    assert runner.calls == []


def test_the_cli_verb_image_build_reaches_docker_build_with_the_default_tag(monkeypatch):
    runner = FakeRunner()
    monkeypatch.setattr(vm_lab.subprocess, "run", runner)
    assert vm_lab_cli.main(["image", "build"]) == 0
    assert runner.calls[0][0][:4] == ["docker", "build", "--tag", "vm-lab-qemu:local"]
    runner.calls.clear()
    assert vm_lab_cli.main(["image", "build", "--tag", "other:2"]) == 0
    assert runner.calls[0][0][:4] == ["docker", "build", "--tag", "other:2"]


def test_the_dockerfile_uses_a_trixie_digest_base_with_qemu_and_no_ovmf_or_user_pin():
    text = (IMAGE_CONTEXT / "Dockerfile").read_text()
    assert any(line.startswith("ARG DEBIAN_RELEASE=trixie-") for line in text.splitlines())
    assert "FROM debian:${DEBIAN_RELEASE}-slim@${DEBIAN_IMAGE_DIGEST}" in text
    assert "qemu-system-x86" in text and "qemu-utils" in text
    instructions = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert not any(line.startswith("USER ") for line in instructions)
    assert not any("ovmf" in line.lower() for line in instructions)


# --- image resolution ------------------------------------------------------------------------------------------------


def fake_docker(monkeypatch, returncode=0, stderr=""):
    calls = []

    def docker_run(argv, *, check=True, timeout=30):
        calls.append(list(argv))
        return completed(argv, returncode, "", stderr)

    monkeypatch.setattr(vm_lab, "docker_run", docker_run)
    return calls


def test_image_resolution_flag_wins_over_everything(monkeypatch):
    calls = fake_docker(monkeypatch)
    assert vm_lab.resolve_qemu_image(GENERIC_PROFILE, "from-flag:1", {"VM_LAB_QEMU_IMAGE": "from-env:1"}) == "from-flag:1"
    assert calls == []


def test_image_resolution_environment_wins_over_the_local_tag(monkeypatch):
    calls = fake_docker(monkeypatch)
    assert vm_lab.resolve_qemu_image(GENERIC_PROFILE, None, {"VM_LAB_QEMU_IMAGE": "from-env:1"}) == "from-env:1"
    assert calls == []


def test_image_resolution_uses_the_local_tag_when_docker_has_it(monkeypatch):
    calls = fake_docker(monkeypatch, returncode=0)
    assert vm_lab.resolve_qemu_image(GENERIC_PROFILE, None, {}) == "vm-lab-qemu:local"
    assert calls == [["docker", "image", "inspect", "vm-lab-qemu:local"]]


def test_image_resolution_error_names_image_build_when_the_tag_is_absent(monkeypatch):
    fake_docker(monkeypatch, returncode=1, stderr="Error response from daemon: No such image: vm-lab-qemu:local")
    with pytest.raises(RunnerError) as caught:
        vm_lab.resolve_qemu_image(GENERIC_PROFILE, None, {})
    message = str(caught.value)
    assert "pass --image or set VM_LAB_QEMU_IMAGE; no image fallback is selected" in message
    assert "vm-lab-qemu:local does not exist" in message
    assert "`vm-lab image build`" in message


def test_an_unreachable_docker_is_not_reported_as_an_unbuilt_image(monkeypatch):
    fake_docker(monkeypatch, returncode=1, stderr="Cannot connect to the Docker daemon at unix:///var/run/docker.sock")
    with pytest.raises(RunnerError, match=r"could not be checked: .*Cannot connect to the Docker daemon") as caught:
        vm_lab.resolve_qemu_image(GENERIC_PROFILE, None, {})
    assert "does not exist" not in str(caught.value)


def test_a_missing_docker_client_is_not_reported_as_an_unbuilt_image(monkeypatch):
    def docker_run(argv, *, check=True, timeout=30):
        raise RunnerError("command failed to run (docker image inspect vm-lab-qemu:local): no docker")

    monkeypatch.setattr(vm_lab, "docker_run", docker_run)
    with pytest.raises(RunnerError, match="could not be checked: command failed to run"):
        vm_lab.resolve_qemu_image(GENERIC_PROFILE, None, {})


def test_a_profile_without_a_default_tag_never_probes_docker_for_one(monkeypatch):
    calls = fake_docker(monkeypatch)
    other = vm_lab.dataclasses.replace(GENERIC_PROFILE, default_image=None, image_env="OTHER_IMAGE")
    with pytest.raises(RunnerError) as caught:
        vm_lab.resolve_qemu_image(other, None, {})
    assert str(caught.value) == "pass --image or set OTHER_IMAGE; no image fallback is selected"
    assert calls == []


def test_the_truenas_front_has_no_local_tag_fallback():
    spec = importlib.util.spec_from_file_location("tcg_vm_project_test", REPO / "truenas" / "unchained" / "tcg_vm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.PROFILE.default_image is None


# --- environment defaults -------------------------------------------------------------------------------------------


def test_unset_docker_network_says_where_the_value_comes_from(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda: tmp_path / "admission.lock")
    monkeypatch.setenv("CGROUP_PARENT_DEV_BACKGROUND", "dev-background.slice")
    monkeypatch.delenv("DOCKER_NETWORK_INTERNAL", raising=False)
    arguments = [
        "start", "--name", "deb1", "--base-disk", "base.qcow2",
        "--ovmf-code", "OVMF_CODE_4M.fd", "--ovmf-vars", "OVMF_VARS_4M.fd",
        "--display-device", "std", "--state-dir", str(tmp_path),
        "--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22",
    ]
    assert vm_lab.main(GENERIC_PROFILE, arguments) == 1
    error = capsys.readouterr().err
    assert "DOCKER_NETWORK_INTERNAL is unset" in error
    assert "`ciu env print`" in error
    assert "ciu stack environment or the devcontainer" in error


# --- admission lock directory from an installed wheel ---------------------------------------------------------------------

LOCK_NAME = "truenas-tcg-vm-admission.lock"


def fake_git(monkeypatch, *, returncode=0, stdout="", stderr="", error=None):
    calls = []

    def run(argv, **kwargs):
        calls.append(list(argv))
        if error is not None:
            raise error
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(vm_lab.subprocess, "run", run)
    return calls


def test_the_git_probe_next_to_the_module_wins_over_the_explicit_directory(monkeypatch, tmp_path):
    git_dir, other = tmp_path / "git-common", tmp_path / "other"
    git_dir.mkdir()
    other.mkdir()
    calls = fake_git(monkeypatch, stdout=f"{git_dir}\n")
    monkeypatch.setenv(vm_lab.LOCK_DIR_ENV, str(other))
    assert vm_lab.vm_start_lock_path(str(other)) == git_dir / LOCK_NAME
    assert calls[0][:2] == ["git", "-C"] and calls[0][2] == str(Path(vm_lab.__file__).resolve().parent)


def test_without_a_repository_the_environment_directory_is_used_with_the_shared_file_name(monkeypatch, tmp_path):
    fake_git(monkeypatch, returncode=128, stderr="fatal: not a git repository")
    monkeypatch.setenv(vm_lab.LOCK_DIR_ENV, str(tmp_path))
    assert vm_lab.vm_start_lock_path() == tmp_path.resolve() / LOCK_NAME == tmp_path.resolve() / vm_lab.ADMISSION_LOCK_FILENAME


def test_without_a_repository_the_option_wins_over_the_environment(monkeypatch, tmp_path):
    chosen, other = tmp_path / "chosen", tmp_path / "other"
    chosen.mkdir()
    other.mkdir()
    fake_git(monkeypatch, returncode=128, stderr="fatal: not a git repository")
    monkeypatch.setenv(vm_lab.LOCK_DIR_ENV, str(other))
    assert vm_lab.vm_start_lock_path(str(chosen)) == chosen.resolve() / LOCK_NAME


def test_a_missing_git_executable_falls_back_like_a_missing_repository(monkeypatch, tmp_path):
    fake_git(monkeypatch, error=FileNotFoundError("git"))
    monkeypatch.setenv(vm_lab.LOCK_DIR_ENV, str(tmp_path))
    assert vm_lab.vm_start_lock_path() == tmp_path.resolve() / LOCK_NAME


def test_with_no_repository_and_no_directory_the_start_is_refused_naming_both(monkeypatch):
    fake_git(monkeypatch, returncode=128, stderr="fatal: not a git repository")
    monkeypatch.delenv(vm_lab.LOCK_DIR_ENV, raising=False)
    with pytest.raises(RunnerError) as caught:
        vm_lab.vm_start_lock_path()
    message = str(caught.value)
    assert "cannot resolve the shared Git directory for VM admission: fatal: not a git repository" in message
    assert "--lock-dir" in message and "VM_LAB_ADMISSION_LOCK_DIR" in message


@pytest.mark.parametrize("kind", ["relative", "missing", "file"])
def test_an_unusable_explicit_directory_is_refused_not_repaired(monkeypatch, tmp_path, kind):
    fake_git(monkeypatch, returncode=128, stderr="fatal: not a git repository")
    (tmp_path / "plain-file").write_text("x")
    value = {"relative": "locks", "missing": str(tmp_path / "absent"), "file": str(tmp_path / "plain-file")}[kind]
    monkeypatch.setenv(vm_lab.LOCK_DIR_ENV, value)
    with pytest.raises(RunnerError, match=r"VM_LAB_ADMISSION_LOCK_DIR .* not an absolute, existing, writable directory"):
        vm_lab.vm_start_lock_path()
    with pytest.raises(RunnerError, match=r"--lock-dir .* not an absolute, existing, writable directory"):
        vm_lab.vm_start_lock_path(value)


def test_the_admission_lock_is_taken_in_the_explicit_directory(monkeypatch, tmp_path):
    fake_git(monkeypatch, returncode=128, stderr="fatal: not a git repository")
    monkeypatch.delenv(vm_lab.LOCK_DIR_ENV, raising=False)
    with vm_lab.vm_start_admission_lock("vm_lab.py", str(tmp_path)):
        assert (tmp_path / LOCK_NAME).is_file()
        with pytest.raises(RunnerError, match="another tcg_vm.py start is in progress"):
            with vm_lab.vm_start_admission_lock("tcg_vm.py", str(tmp_path)):
                pass


def test_start_and_disk_promote_take_a_lock_dir_option_and_pass_it_to_the_lock(monkeypatch, tmp_path):
    seen = []

    @vm_lab.contextlib.contextmanager
    def recording_lock(program, lock_dir=None):
        seen.append((program, lock_dir))
        yield

    monkeypatch.setattr(vm_lab, "vm_start_admission_lock", recording_lock)
    monkeypatch.setattr(vm_lab, "_cmd_start", lambda profile, args: 0)
    parser = vm_lab.build_parser(GENERIC_PROFILE)
    start = parser.parse_args([
        "start", "--name", "deb1", "--base-disk", "b", "--ovmf-code", "c", "--ovmf-vars", "v", "--state-dir", "s",
        "--memory-mib", "2048", "--cpus", "2", "--forward", "2222:22", "--display-device", "std",
        "--lock-dir", "/locks",
    ])
    assert vm_lab.cmd_start(GENERIC_PROFILE, start) == 0

    class Stop(Exception):
        pass

    def stop(_state_dir):
        raise Stop

    monkeypatch.setattr(vm_lab, "guests_running_on_state_dir", stop)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "disk.raw").write_bytes(b"x")
    (tmp_path / "dest").mkdir()
    promote = parser.parse_args([
        "disk", "promote", "--state-dir", str(tmp_path / "state"), "--dest-dir", str(tmp_path / "dest"),
        "--name", "img", "--lock-dir", "/locks2",
    ])
    with pytest.raises(Stop):
        vm_lab.cmd_disk_promote(GENERIC_PROFILE, promote)
    assert seen == [("vm_lab.py", "/locks"), ("vm_lab.py", "/locks2")]


# --- console script, wrapper, python -m --------------------------------------------------------------------------------


def test_the_console_script_entry_point_imports_and_is_the_cli_main():
    scripts = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts == {"vm-lab": "vm_lab.cli:main"}
    module_name, _, attribute = scripts["vm-lab"].partition(":")
    assert getattr(importlib.import_module(module_name), attribute) is vm_lab_cli.main


def test_the_project_depends_on_vmscreen_and_not_on_cli_extended():
    dependencies = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]["dependencies"]
    # Floor 0.1.0 = the first vmscreen release, the first with `--qemu-dump-dir` (VML-BL-03).
    assert dependencies == ["vmscreen>=0.1.0"]


def test_pillow_is_an_optional_record_extra_only():
    project = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]
    assert project["optional-dependencies"]["record"] == ["Pillow>=11.0"]
    assert not any("pillow" in dependency.lower() for dependency in project["dependencies"])
    assert "vm-lab[record]" in (PROJECT / "README.md").read_text()
    assert "vm-lab[record]" in (PROJECT / "docs" / "CONSUMERS.md").read_text()


def test_the_wrapper_is_executable_and_runs_the_source_next_to_it():
    wrapper = PROJECT / "vm-lab"
    assert wrapper.is_file() and os.access(wrapper, os.X_OK)
    text = wrapper.read_text()
    assert text.startswith("#!/bin/sh")
    assert 'PYTHONPATH="$here/src' in text
    assert "python3 -m vm_lab" in text
    assert (PROJECT / "src" / "vm_lab" / "__main__.py").is_file()


def test_the_wrapper_runs_help_from_a_bare_checkout():
    result = subprocess.run(
        [str(PROJECT / "vm-lab"), "--help"], text=True, capture_output=True, check=False, cwd="/",
        env={**os.environ, "PYTHONPATH": ""},
    )
    assert result.returncode == 0, result.stderr
    # The usage line of the top-level help lists the verbs as {a,b,...}; the word "image" alone also occurs in
    # the `disk` help text, so it proves nothing about the verb.
    assert "image" in top_level_verbs(result.stdout)
    assert {"start", "console", "disk"} <= set(top_level_verbs(result.stdout))


def top_level_verbs(help_text: str) -> list[str]:
    import re

    groups = re.findall(r"\{([a-z][a-z,-]*)\}", help_text)
    assert groups, help_text
    return max((group.split(",") for group in groups), key=len)


def test_python_dash_m_help_lists_the_verbs():
    result = subprocess.run(
        [sys.executable, "-m", "vm_lab", "--help"], text=True, capture_output=True, check=False, cwd="/",
        env={**os.environ, "PYTHONPATH": str(PROJECT / "src")},
    )
    assert result.returncode == 0, result.stderr
    verbs = top_level_verbs(result.stdout)
    for verb in ("start", "stop", "status", "destroy", "image", "disk", "console"):
        assert verb in verbs, verb


# --- documentation ---------------------------------------------------------------------------------------------------


def test_the_user_documents_carry_the_install_forms_and_the_path_recipes():
    readme = (PROJECT / "README.md").read_text()
    consumers = (PROJECT / "docs" / "CONSUMERS.md").read_text()
    design = (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text()
    for phrase in ("vm-lab image build", "vm-lab/vm-lab", "vmscreen", "VM_LAB_QEMU_IMAGE", "vm-lab-qemu:local"):
        assert phrase in readme, phrase
    for phrase in (
        "libraries/cowtree/repo-path vm-lab --project scripts/debian-rollback",
        "libraries/cowtree/repo-path vm-images",
        "pip install",
        "vm-lab image build",
    ):
        assert phrase in consumers, phrase
    assert "qemu-image" in design
    for document in (readme, consumers, design):
        assert "VM_LAB_ADMISSION_LOCK_DIR" in document and "--lock-dir" in document
    assert "scripts/vm-lab" not in readme + consumers + design


def test_the_user_documents_carry_the_status_directory_refusal():
    readme = (PROJECT / "README.md").read_text()
    consumers = (PROJECT / "docs" / "CONSUMERS.md").read_text()
    design = (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text()
    phrases = (
        (readme, "a path that is missing or not a directory, or one that belongs to another guest"),
        (consumers, "a path that is missing or not a directory, or one that belongs to another guest"),
        (
            design,
            "missing paths, paths that are not directories, unreadable or permission-denied "
            "directories, or another guest's directory",
        ),
    )
    for document, phrase in phrases:
        assert phrase in " ".join(document.split()).lower(), phrase


def test_the_user_documents_carry_the_status_permission_refusal():
    documents = (
        (PROJECT / "README.md").read_text(),
        (PROJECT / "docs" / "CONSUMERS.md").read_text(),
        (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text(),
        (REPO / "truenas" / "unchained" / "docs" / "CONSUMERS.md").read_text(),
    )
    for document in documents:
        normalized = " ".join(document.split()).lower()
        assert "unreadable or permission-denied" in normalized
        assert "cannot inspect state directory" in normalized


def test_the_user_documents_carry_the_status_mismatch_paths():
    documents = (
        (PROJECT / "README.md").read_text(),
        (PROJECT / "docs" / "CONSUMERS.md").read_text(),
        (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text(),
        (REPO / "truenas" / "unchained" / "docs" / "CONSUMERS.md").read_text(),
    )
    for document in documents:
        normalized = " ".join(document.split()).lower()
        assert "names both the supplied and resolved paths" in normalized


def test_the_user_documents_carry_the_status_lifecycle_caveats():
    documents = (
        (PROJECT / "README.md").read_text(),
        (PROJECT / "docs" / "CONSUMERS.md").read_text(),
        (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text(),
    )
    for document in documents:
        normalized = " ".join(document.split()).lower()
        assert "only while the container is running" in normalized
        assert "already-stopped container takes its early return instead" in normalized


def test_the_serial_console_documents_name_the_guest_instance_method():
    readme = (PROJECT / "README.md").read_text()
    guest = importlib.import_module("vm_lab.guest")
    assert not hasattr(guest, "serial_write")
    assert hasattr(guest.Guest, "serial_write")
    assert "vm_lab.guest.serial_write" not in readme
    assert "vm_lab.guest.Guest.serial_write" in readme


def test_user_documents_pin_the_versioned_identity_migration_and_open_residual():
    documents = (
        (PROJECT / "README.md").read_text(),
        (PROJECT / "docs" / "DESIGN-GUIDE.md").read_text(),
        (PROJECT / "docs" / "CONSUMERS.md").read_text(),
        (REPO / "truenas" / "unchained" / "docs" / "CONSUMERS.md").read_text(),
    )
    for document in documents:
        normalized = " ".join(document.split())
        assert "vm-lab-state-identity-v1" in normalized
        assert "v2:" in normalized
        assert "--adopt-unversioned-state" in normalized
        assert "VML-BL-36" in normalized
        assert "OPEN" in normalized
        assert "copied, reflinked or hard-linked" in normalized
