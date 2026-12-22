from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
import platform
import urllib.parse
import urllib.request

import pytest

from debian_install_v2 import installer as installer_mod
from debian_install_v2.actions import HostActions
from debian_install_v2.bootstrap import main
from debian_install_v2.config import Config, ConfigError, load_config
from debian_install_v2.installer import (
    STAGE2_INSTALLER_COMPLETE_SENTINEL,
    Installer,
    SWAP_TYPE_GUID,
)
from debian_install_v2.state import StateError, StateStore
from debian_install_v2.tests.test_fake_integration import FakeHostActions

APT_INSTALL_PACKAGES = ("ca-certificates", "curl", "git", "python3", "augeas-tools")
APT_INSTALL_ARGV = (
    "/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "install", "-y",
    "--no-install-recommends", *APT_INSTALL_PACKAGES,
)


def make_installer(tmp_path, *, dry_run=True, **config_overrides):
    defaults = {
        "telegram_bot_token": "",
        "telegram_chat_id": "",
        "auto_reboot_after_stage1": False,
        "credential_mode": "systemd",
    }
    defaults.update(config_overrides)
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        **defaults,
    )
    actions = FakeHostActions() if not dry_run else HostActions(dry_run=True)
    if not dry_run:
        actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
        actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(512 * 1024 ** 3)
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer


def test_mkdir_real_path(tmp_path):
    actions = HostActions(dry_run=False)
    actions.mkdir(str(tmp_path / "real-dir"))
    assert (tmp_path / "real-dir").is_dir()


def test_stage2_config_missing_config_dict(tmp_path):
    d = tmp_path / "state"
    d.mkdir(parents=True)
    (d / "state.json").write_text(json.dumps({"schema_version": 1, "config": 5}))
    from debian_install_v2.bootstrap import _stage2_config
    from debian_install_v2.state import StateStore
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(StateStore, "load", lambda self: {"schema_version": 1, "config": 5})
    with pytest.raises(StateError, match="configuration object"):
        _stage2_config(str(d))
    monkeypatch.undo()


def test_stage2_config_refuses_state_dir_mismatch(tmp_path, monkeypatch):
    from debian_install_v2.bootstrap import _stage2_config

    saved_config = Config(
        state_dir=str(tmp_path / "saved-state"), credential_mode="systemd"
    )
    monkeypatch.setattr(
        StateStore,
        "load",
        lambda self: {"schema_version": 1, "config": asdict(saved_config)},
    )
    with pytest.raises(StateError, match="does not match state_dir"):
        _stage2_config(str(tmp_path / "different-state"))


def test_cli_status_success(tmp_path, capsys):
    installer = make_installer(tmp_path)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({
        "schema_version": 1, "fresh_install": True,
        "swap_disk_total_gb": 32, "swap_partition_count": 8,
        "telegram_bot_token": "", "telegram_chat_id": "",
        "auto_reboot_after_stage1": False, "never_reboot": True,
        "credential_mode": "systemd",
        "state_dir": str(tmp_path / "state"), "log_dir": str(tmp_path / "logs"),
    }))
    assert main(["status", "--config", str(cfg), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["schema_version"] == 1


def test_module_main_exit():
    import subprocess, sys
    result = subprocess.run(
        [sys.executable, "-m", "debian_install_v2.bootstrap", "resume"],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True, text=True,
    )
    assert result.returncode == 2


def test_resume_systemd_credentials_missing(tmp_path):
    installer = make_installer(tmp_path)
    installer._stage2 = lambda: None
    installer.resume()
    assert installer.config.telegram_bot_token == ""


def test_show_plan_real_dump(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(512 * 1024 ** 3)
    installer.actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = (
        "label: gpt\ndevice: /dev/vda\n\n/dev/vda3 : start=2500608, size=20971520, type=abc\n"
    )
    plan = installer.show_plan()
    assert plan["release"] == "trixie"
    assert len(plan["swap_partitions"]) == 4


def test_verify_missing_backup(tmp_path):
    installer = make_installer(tmp_path)
    state_dir = Path(installer.config.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "disk-transaction.json").write_text(json.dumps({
        "backup": str(state_dir / "nope.sfdisk"),
        "checksum": str(state_dir / "nope.sha256"),
    }))
    with pytest.raises(RuntimeError, match="backup or checksum is missing"):
        installer.verify()


def test_verify_rejects_malformed_transaction_manifest(tmp_path):
    installer = make_installer(tmp_path)
    state_dir = Path(installer.config.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "disk-transaction.json").write_text("[]\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="must be a JSON object"):
        installer.verify()


def test_verify_rejects_transaction_manifest_path_with_nul(tmp_path):
    installer = make_installer(tmp_path)
    state_dir = Path(installer.config.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "disk-transaction.json").write_text(json.dumps({
        "backup": "/tmp/backup\u0000.sfdisk",
        "checksum": "/tmp/backup.sha256",
    }), encoding="utf-8")
    with pytest.raises(RuntimeError, match="no valid backup path"):
        installer.verify()


def test_disable_stage2_real_marker(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.disable_stage2()
    assert (Path(installer.config.state_dir) / "stage2_done").exists()
    assert (
        Path(installer.config.state_dir)
        / STAGE2_INSTALLER_COMPLETE_SENTINEL
    ).exists()


def test_configure_apt_real_backup_and_policy(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    sources = Path("/etc/apt/sources.list.d/debian.sources")
    monkeypatch.setattr("pathlib.Path.is_file", lambda self, *a, **kw: True)
    monkeypatch.setattr("shutil.copy2", lambda *a, **kw: None)
    sleep_calls = []
    monkeypatch.setattr(installer_mod.time, "sleep", lambda seconds: sleep_calls.append(seconds))
    installer.actions.outputs[("/usr/bin/apt-cache", "policy")] = "nothing"
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")] = ""
    installer.actions.outputs[APT_INSTALL_ARGV] = ""
    with pytest.raises(RuntimeError, match="APT configuration did not resolve"):
        installer._configure_apt()
    # Every retry attempt re-ran apt-get update, not just the first.
    update_calls = [p for p in installer.actions.planned if p.argv == ("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")]
    assert len(update_calls) == 3
    # Regression: must sleep between attempts 1->2 and 2->3 (2 sleeps), but
    # NOT after the final (3rd) attempt before raising -- there's no point
    # backing off before giving up for good.
    assert len(sleep_calls) == 2


def test_configure_apt_retries_transient_suite_resolution_failure(tmp_path, monkeypatch):
    """Regression for a real bug found live 2026-09-08: apt-get update on a
    freshly-booted VPS fetched release/updates/security fine but silently
    dropped backports/testing/unstable on the first pass, then succeeded
    immediately on a manual retry with no changes at all. _configure_apt
    must retry rather than hard-fail the whole bootstrap on the first miss.
    """
    installer = make_installer(tmp_path, dry_run=False)
    monkeypatch.setattr("pathlib.Path.is_file", lambda self, *a, **kw: True)
    monkeypatch.setattr("shutil.copy2", lambda *a, **kw: None)
    monkeypatch.setattr(installer_mod.time, "sleep", lambda seconds: None)
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")] = ""
    installer.actions.outputs[APT_INSTALL_ARGV] = ""

    policy_calls = {"n": 0}
    incomplete_policy = "trixie trixie-updates trixie-security"
    complete_policy = "trixie trixie-updates trixie-security trixie-backports testing unstable"
    which_calls = []
    run_calls = []
    monkeypatch.setattr(
        installer_mod.shutil, "which",
        lambda name: which_calls.append(name) or f"/usr/bin/{name}",
    )

    def fake_run(argv, description="", dangerous=False):
        run_calls.append(tuple(argv))
        if tuple(argv) == ("/usr/bin/apt-cache", "policy"):
            policy_calls["n"] += 1
            return incomplete_policy if policy_calls["n"] == 1 else complete_policy
        return installer.actions.outputs.get(tuple(argv), "")

    monkeypatch.setattr(installer.actions, "run", fake_run)

    installer._configure_apt()  # must not raise: second attempt resolves cleanly

    assert policy_calls["n"] == 2
    assert which_calls == ["augtool", "augparse"]
    assert installer.state.load()["steps"]["apt_packages"]["detail"] == " ".join(APT_INSTALL_PACKAGES)
    assert APT_INSTALL_ARGV in run_calls


@pytest.mark.parametrize("missing_binary", ("augtool", "augparse"))
def test_configure_apt_fails_when_augeas_tool_is_missing(tmp_path, monkeypatch, missing_binary):
    installer = make_installer(tmp_path, dry_run=False)
    monkeypatch.setattr("pathlib.Path.is_file", lambda self, *a, **kw: True)
    monkeypatch.setattr("shutil.copy2", lambda *a, **kw: None)
    installer.actions.outputs[("/usr/bin/apt-cache", "policy")] = (
        "trixie trixie-updates trixie-security trixie-backports testing unstable"
    )
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")] = ""
    installer.actions.outputs[APT_INSTALL_ARGV] = ""
    which_calls = []

    def fake_which(name):
        which_calls.append(name)
        return None if name == missing_binary else f"/usr/bin/{name}"

    monkeypatch.setattr(installer_mod.shutil, "which", fake_which)

    with pytest.raises(RuntimeError, match=rf"augeas-tools.*{missing_binary}"):
        installer._configure_apt()

    assert which_calls == ["augtool", "augparse"]


def test_docker_unsupported_arch(tmp_path, monkeypatch):
    installer = make_installer(tmp_path)
    monkeypatch.setattr(platform, "machine", lambda: "riscv64")
    with pytest.raises(RuntimeError, match="unsupported architecture"):
        installer._install_docker()


def test_docker_non_https_scheme(tmp_path, monkeypatch):
    installer = make_installer(tmp_path)
    monkeypatch.setattr(urllib.parse, "urlparse", lambda url: urllib.parse.ParseResult(
        scheme="http", netloc="", path="", params="", query="", fragment=""
    ))
    with pytest.raises(RuntimeError, match="must use HTTPS"):
        installer._install_docker()


def test_docker_real_download(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"FAKE-KEY"
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: FakeResponse())
    installer.actions.mkdir = lambda path: None
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")] = ""
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "install", "-y", "--no-install-recommends", "ca-certificates", "curl", "gnupg")] = ""
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "install", "-y", "--no-install-recommends", "containerd.io", "docker-buildx-plugin", "docker-ce", "docker-ce-cli", "docker-compose-plugin")] = ""
    installer.actions.outputs[("/usr/bin/systemctl", "enable", "--now", "docker")] = ""
    installer._install_docker()
    assert installer.actions.files["/etc/apt/keyrings/docker.asc"].decode() == "FAKE-KEY"


def test_parse_partition_entries_skips_non_digit(tmp_path):
    installer = make_installer(tmp_path)
    dump = (
        "label: gpt\n"
        "/dev/vda3 : start=1, size=2, type=abc\n"
        "/dev/vdax : start=9, size=9, type=def\n"
    )
    entries = installer._parse_partition_entries(dump)
    assert 3 in entries
    assert "vdax" not in {str(k) for k in entries}


def test_parse_partition_entries_tolerates_real_padded_dump_format(tmp_path):
    # Adversarial review finding: a naive line.split() on the real padded
    # sfdisk --dump format (multiple spaces after `=`) splits "start=" and
    # "        2048," into SEPARATE tokens, silently dropping both the
    # start= and size= keys entirely -- confirmed by direct execution
    # before this fix. _validate_plan_geometry() then raised an uncaught
    # KeyError instead of a clean diagnostic on the rollback-decision path.
    installer = make_installer(tmp_path)
    dump = (
        "label: gpt\n"
        "/dev/vda1 : start=        2048, size=     1050624, type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b, "
        'name="EFI System Partition"\n'
        "/dev/vda3 : start=     2500608, size=    20971520, type=0fc63daf-8483-4772-8e79-3d69d8477de4\n"
    )
    entries = installer._parse_partition_entries(dump)
    assert entries[1]["start"] == "2048"
    assert entries[1]["size"] == "1050624"
    assert entries[1]["name"] == "EFI System Partition"
    assert entries[3]["start"] == "2500608"
    assert entries[3]["size"] == "20971520"


def test_geometry_missing_root(tmp_path):
    installer = make_installer(tmp_path)
    with pytest.raises(RuntimeError, match="does not preserve the root partition"):
        installer._validate_plan_geometry({}, {}, 100)


def test_geometry_root_grows(tmp_path):
    installer = make_installer(tmp_path)
    current = {3: {"start": "100", "size": "100"}}
    plan = {3: {"start": "100", "size": "500"}}
    with pytest.raises(RuntimeError, match="grows the root partition"):
        installer._validate_plan_geometry(current, plan, 100)


def test_geometry_overlap(tmp_path):
    installer = make_installer(tmp_path)
    current = {3: {"start": "100", "size": "100"}}
    plan = {
        3: {"start": "100", "size": "100"},
        4: {"start": "150", "size": "100"},
    }
    with pytest.raises(RuntimeError, match="overlap"):
        installer._validate_plan_geometry(current, plan, 100)


def test_geometry_bad_swap_numbering(tmp_path):
    installer = make_installer(tmp_path)
    current = {3: {"start": "100", "size": "100"}}
    plan = {
        3: {"start": "100", "size": "100"},
        6: {
            "start": "250", "size": "100",
            "type": SWAP_TYPE_GUID,
        },
    }
    with pytest.raises(RuntimeError, match="unexpected swap numbering"):
        installer._validate_plan_geometry(current, plan, 100)


def test_plan_too_small(tmp_path):
    installer = make_installer(tmp_path, swap_disk_total_gb=1, swap_partition_count=2048)
    with pytest.raises(RuntimeError, match="GPT partition-number limit"):
        installer._plan_swap_partitions()


def test_plan_disk_too_small(tmp_path):
    installer = make_installer(tmp_path, swap_disk_total_gb=10240)
    with pytest.raises(RuntimeError, match="no usable space for a positive-size root"):
        installer._plan_swap_partitions()


def test_write_plan_real_keeps_earlier_partitions(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.config = installer.config.__class__(
        **{**installer.config.__dict__, "partitioning": {"root": "*"}}
    )
    installer.actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = (
        "label: gpt\n"
        "device: /dev/vda\n"
        "\n"
        "/dev/vdax : start=1, size=1, type=bad\n"
        "/dev/vda1 : start=2048, size=1000, type=efi\n"
        "/dev/vda2 : start=4096, size=1000, type=boot\n"
        "/dev/vda3 : start=2500608, size=20971520, type=linux\n"
    )
    partitions = [(30000000, 1000), (30010000, 1000)]
    plan = installer._write_sfdisk_plan(partitions, 20971520)
    assert "/dev/vda1" in plan
    assert "/dev/vda2" in plan
    assert "size=20971520" in plan
    # Adversarial review finding: header_lines used to match every
    # non-root partition line too (not just true header/metadata lines),
    # duplicating each earlier partition's entry in the generated plan --
    # the exact script Case B's initramfs hook applies blindly at boot.
    assert plan.count("/dev/vda1 ") == 1
    assert plan.count("/dev/vda2 ") == 1
    assert "type=0657fd6d" in plan


def test_write_plan_root_without_size(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.config = installer.config.__class__(
        **{**installer.config.__dict__, "partitioning": {"root": "*"}}
    )
    installer.actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = (
        "label: gpt\n"
        "device: /dev/vda\n"
        "\n"
        "/dev/vda3 : start=2500608, type=linux\n"
    )
    plan = installer._write_sfdisk_plan([(30000000, 1000)], 20971520)
    assert "size=20971520" in plan


def test_docker_aarch64_dry_run(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=True)
    monkeypatch.setattr(platform, "machine", lambda: "aarch64")
    installer._install_docker()
    assert installer.actions.dry_run_writes["/etc/apt/keyrings/docker.asc"] == "dry-run-gpg-key\n"


def test_health_gate_failures(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/sbin/swapon", "--show=NAME,TYPE,SIZE,PRIO", "--noheadings")] = ""
    installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", "/dev/vda4")] = ""

    # missing PARTUUID
    with pytest.raises(RuntimeError, match="missing PARTUUID"):
        installer._health_gate_swap_devices()

    # present but not active
    installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", "/dev/vda4")] = "uuid4"
    for num in range(5, 8):
        installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", f"/dev/vda{num}")] = f"uuid{num}"
    with pytest.raises(RuntimeError, match="formatted but not active"):
        installer._health_gate_swap_devices()

    # active but not in fstab
    installer.actions.outputs[("/usr/sbin/swapon", "--show=NAME,TYPE,SIZE,PRIO", "--noheadings")] = (
        "\n".join(f"/dev/vda{n} partition 1G 10" for n in range(4, 8))
    )
    with pytest.raises(RuntimeError, match="absent from fstab"):
        installer._health_gate_swap_devices()


def test_activate_swap_partitions_real(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/sbin/swapoff", "-a")] = ""
    for num in range(4, 8):
        p = f"/dev/vda{num}"
        installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", p)] = f"uuid{num}"
        installer.actions.outputs[("/usr/sbin/mkswap", p)] = ""
        installer.actions.outputs[("/usr/sbin/swapon", "-p", "10", p)] = ""
    installer._activate_swap_partitions()
    fstab = installer.actions.files["/etc/fstab"].decode()
    assert fstab.count(" none swap sw,pri=10,discard=once,nofail,noauto 0 0") == 4
    # Regression, 2026-09-08: confirmed live against real Debian 13 trixie
    # (`which partx` / `which blkid` / `which swapon` on v1001.vxxu.de) --
    # partx lives at /usr/bin/partx (not /usr/sbin), while blkid and swapon
    # live at /usr/sbin (not /usr/bin, which the code briefly, wrongly, used
    # for both). Every fake-actions test faked the subprocess call, so a
    # bare FileNotFoundError for the wrong path was never exercised until a
    # real host actually reached this code.
    argvs = [action.argv for action in installer.actions.planned]
    assert all(argv[0] != "/usr/bin/blkid" for argv in argvs)
    assert all(argv[0] != "/usr/bin/swapon" for argv in argvs)
    assert any(argv[0] == "/usr/sbin/swapon" for argv in argvs)


def test_install_stage2_systemd_credentials(tmp_path):
    installer = make_installer(
        tmp_path, dry_run=False,
        telegram_bot_token="123:token", telegram_chat_id="456",
        credential_mode="systemd",
    )
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/bin/systemctl", "daemon-reload")] = ""
    installer.actions.outputs[("/usr/bin/systemctl", "enable", "vbpub-bootstrap-stage2.service")] = ""
    installer._install_stage2()
    assert installer.actions.files["/etc/vbpub/credentials/telegram_bot_token"].decode() == "123:token\n"
    assert installer.actions.files["/etc/vbpub/credentials/telegram_chat_id"].decode() == "456\n"
    # Unit setup alone does not yet certify stage one: reboot handling runs and
    # must succeed before the wrapper writes the advertised completion marker.
    assert not (Path(installer.config.state_dir) / "stage1_done").exists()


def test_notify_failure(tmp_path, monkeypatch, caplog):
    installer = make_installer(tmp_path, dry_run=False, telegram_bot_token="tok", telegram_chat_id="cid")
    def boom(*a, **kw):
        raise OSError("network down")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    installer._notify("hello")
    assert "Telegram notification failed" in caplog.text
    assert "network down" in caplog.text


def test_reboot_real(tmp_path):
    """Regression, 2026-09-08: a real Netcup host confirmed that rebooting
    synchronously from inside the still-running customScript process
    strands the provider's own install-tracking task forever (it never
    sees cloud-init report completion), permanently locking the server
    against any further reinstall. _reboot() must schedule a delayed,
    detached reboot via systemd-run instead of calling `systemctl reboot`
    directly -- see _reboot()'s own docstring/comment for the full story."""
    installer = make_installer(tmp_path, dry_run=False, auto_reboot_after_stage1=True, never_reboot=False)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    reboot_argv = (
        "/usr/bin/systemd-run", "--on-active", "60", "--", "/usr/bin/systemctl", "reboot",
    )
    timer_unit = "run-r1234567890abcdef.timer"
    verify_argv = ("/usr/bin/systemctl", "is-active", timer_unit)
    installer.actions.outputs[reboot_argv] = (
        f"Running timer as unit: {timer_unit}\n"
    )
    installer.actions.outputs[verify_argv] = "active\n"
    installer._reboot()
    assert any(a.argv == reboot_argv for a in installer.actions.planned)
    assert any(a.argv == verify_argv for a in installer.actions.planned)
    # the old synchronous call must never recur
    assert not any(a.argv == ("/usr/bin/systemctl", "reboot") for a in installer.actions.planned)


def test_module_main_block():
    import runpy, sys
    old_argv = sys.argv
    saved_module = sys.modules.pop("debian_install_v2.bootstrap", None)
    sys.argv = ["bootstrap", "resume"]
    try:
        with pytest.raises(SystemExit):
            runpy.run_module("debian_install_v2.bootstrap", run_name="__main__",
                             alter_sys=True)
    finally:
        sys.argv = old_argv
        if saved_module is not None:
            sys.modules["debian_install_v2.bootstrap"] = saved_module


def test_activate_swap_missing_partuuid(tmp_path):
    installer = make_installer(tmp_path, dry_run=False)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/sbin/swapoff", "-a")] = ""
    installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", "/dev/vda4")] = ""
    with pytest.raises(RuntimeError, match="no PARTUUID"):
        installer._activate_swap_partitions()


def test_activate_swap_partuuid_disappears(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/sbin/swapoff", "-a")] = ""
    installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", "/dev/vda4")] = "uuid4"
    installer.actions.outputs[("/usr/sbin/mkswap", "/dev/vda4")] = ""
    installer.actions.outputs[("/usr/sbin/swapon", "-p", "10", "/dev/vda4")] = ""
    real_run = installer.actions.run
    calls = {"n": 0}
    def flaky(argv, **kw):
        if argv == ["/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", "/dev/vda4"]:
            calls["n"] += 1
            if calls["n"] == 2:
                return ""
        return real_run(argv, **kw)
    monkeypatch.setattr(installer.actions, "run", flaky)
    with pytest.raises(RuntimeError, match="PARTUUID disappeared"):
        installer._activate_swap_partitions()


def test_notify_dry_run_returns_early(tmp_path):
    installer = make_installer(tmp_path, dry_run=True, telegram_bot_token="tok", telegram_chat_id="cid")
    installer._notify("hello")  # must not raise; early return path


def test_configure_zswap_starts_units_this_boot_not_just_enables_them(tmp_path):
    # Regression, 2026-09-09 (v1001 round 10 -- the first round this code
    # was ever actually reached, ~9ab176399 predates this whole live-test
    # effort): zswap-config.service/thp-config.service are
    # WantedBy=sysinit.target, a target already passed earlier in the
    # SAME boot _stage2() runs in -- a bare `enable` only symlinks the
    # unit for the NEXT boot, so _health_gate_swap_devices() (called
    # right after, same boot, no reboot in between) read the kernel's
    # still-default 'lzo' compressor instead of the configured one and
    # failed the whole install. Must be `enable --now` (two tokens -- a
    # first attempt at this fix used the single, non-existent token
    # "enable-now" and would have printed "Unknown operation enable-now."
    # instead of fixing anything; caught by review before it shipped).
    installer = make_installer(tmp_path, dry_run=False)
    installer._configure_zswap()
    argvs = [a.argv for a in installer.actions.planned]
    assert ("/usr/bin/systemctl", "enable", "--now", "zswap-config.service", "vbpub-min-free-floor.service") in argvs
    # Neither the original bug (bare enable, no --now at all) nor the
    # first, also-wrong fix attempt (the single, non-existent token
    # "enable-now") may reappear.
    assert ("/usr/bin/systemctl", "enable", "zswap-config.service", "vbpub-min-free-floor.service") not in argvs
    assert not any("enable-now" in argv for argv in argvs)


def test_health_gate_compressor_and_log(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    monkeypatch.setattr(installer, "_memory_total_bytes", lambda: 8 * 1024 ** 3)
    installer.actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer.actions.outputs[("/usr/sbin/swapon", "--show=NAME,TYPE,SIZE,PRIO", "--noheadings")] = (
        "\n".join(f"/dev/vda{n} partition 1G 10" for n in range(4, 8))
    )
    for num in range(4, 8):
        installer.actions.outputs[("/usr/sbin/blkid", "-s", "PARTUUID", "-o", "value", f"/dev/vda{num}")] = f"uuid{num}"
    fstab_content = "\n".join(f"PARTUUID=uuid{num} none swap sw,pri=10 0 0" for num in range(4, 8))
    real_read = Path.read_text
    real_is_file = Path.is_file

    def fake_read(self, *a, **kw):
        s = str(self)
        if s == "/etc/fstab":
            return fstab_content
        if s.endswith("compressor"):
            return "lz4\n"

    def fake_is_file(self, *a, **kw):
        return str(self) == "/etc/fstab" or real_is_file(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", fake_read)
    monkeypatch.setattr(Path, "is_file", fake_is_file)
    with pytest.raises(RuntimeError, match="zswap compressor"):
        installer._health_gate_swap_devices()

    zswap_values = {
        "compressor": "zstd", "enabled": "Y", "max_pool_percent": "25",
        "accept_threshold_percent": "90", "shrinker_enabled": "Y",
    }

    def fake_read_match(self, *a, **kw):
        s = str(self)
        if s == "/etc/fstab":
            return fstab_content
        if s.startswith("/sys/module/zswap/parameters/"):
            return zswap_values[s.rsplit("/", 1)[1]] + "\n"

    monkeypatch.setattr(Path, "read_text", fake_read_match)
    with pytest.raises(RuntimeError, match="stage2 log does not exist"):
        installer._health_gate_swap_devices()


def test_configure_journald_writes_1g_60d_retention(tmp_path):
    installer = make_installer(tmp_path)
    installer._configure_journald()
    written = installer.actions.dry_run_writes["/etc/systemd/journald.conf.d/99-vbpub-v2.conf"]
    assert "SystemMaxUse=1G" in written
    assert "MaxRetentionSec=60d" in written
    assert "200M" not in written
    assert "12month" not in written


def test_config_docker_daemon_defaults():
    config = Config(telegram_bot_token="", telegram_chat_id="")
    assert config.docker_live_restore is True
    assert config.docker_log_driver == "journald"
    assert config.docker_log_max_size == "50m"
    assert config.docker_log_max_file == "3"


def test_config_docker_log_driver_empty_rejected():
    with pytest.raises(ConfigError, match="docker_log_driver"):
        load_config(raw_json=json.dumps({"docker_log_driver": ""}))


@pytest.mark.parametrize("bad", ["", "abc", "50x", "-5m"])
def test_config_docker_log_max_size_invalid_rejected(bad):
    with pytest.raises(ConfigError, match="docker_log_max_size"):
        load_config(raw_json=json.dumps({"docker_log_max_size": bad}))


@pytest.mark.parametrize("bad", ["", "0", "-1", "abc"])
def test_config_docker_log_max_file_invalid_rejected(bad):
    with pytest.raises(ConfigError, match="docker_log_max_file"):
        load_config(raw_json=json.dumps({"docker_log_max_file": bad}))


def test_configure_docker_daemon_dry_run_merges_against_empty_base(tmp_path):
    installer = make_installer(
        tmp_path, docker_live_restore=False, docker_log_driver="local",
        docker_log_max_size="10m", docker_log_max_file="7",
    )
    installer._configure_docker_daemon()
    written = json.loads(installer.actions.dry_run_writes["/etc/docker/daemon.json"])
    assert written == {
        "live-restore": False,
        "log-driver": "local",
        "log-opts": {"max-size": "10m", "max-file": "7"},
        "default-address-pools": [{"base": "10.240.0.0/16", "size": 24}],
        "builder": {"gc": {"enabled": True, "defaultMaxUsedSpace": "50GB", "defaultReservedSpace": "10GB"}},
    }


def _patch_daemon_json_exists(monkeypatch, content: dict) -> None:
    real_is_file = Path.is_file
    real_read_text = Path.read_text

    def fake_is_file(self, *a, **kw):
        return str(self) == "/etc/docker/daemon.json" or real_is_file(self, *a, **kw)

    def fake_read_text(self, *a, **kw):
        if str(self) == "/etc/docker/daemon.json":
            return json.dumps(content)
        return real_read_text(self, *a, **kw)

    monkeypatch.setattr(Path, "is_file", fake_is_file)
    monkeypatch.setattr(Path, "read_text", fake_read_text)


def test_configure_docker_daemon_merges_existing_unrelated_key(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    _patch_daemon_json_exists(monkeypatch, {"dns": ["1.1.1.1"]})
    installer._configure_docker_daemon()
    written = json.loads(installer.actions.files["/etc/docker/daemon.json"])
    assert written["dns"] == ["1.1.1.1"]
    assert written["live-restore"] is True
    assert written["log-driver"] == "journald"
    assert "log-opts" not in written


def test_configure_docker_daemon_sets_log_opts_for_json_file_and_local_only(tmp_path):
    for driver in ("json-file", "local"):
        installer = make_installer(tmp_path, docker_log_driver=driver)
        installer._configure_docker_daemon()
        written = json.loads(installer.actions.dry_run_writes["/etc/docker/daemon.json"])
        assert written["log-opts"] == {"max-size": "50m", "max-file": "3"}

    installer = make_installer(tmp_path, docker_log_driver="journald")
    installer._configure_docker_daemon()
    written = json.loads(installer.actions.dry_run_writes["/etc/docker/daemon.json"])
    assert "log-opts" not in written


def test_configure_docker_daemon_drops_stale_log_opts_when_driver_changes(tmp_path, monkeypatch):
    # A host previously provisioned with docker_log_driver=json-file (i.e.
    # every host provisioned before the 2026-09-09 default flip to
    # journald) re-run under the new default must not keep a stale,
    # meaningless log-opts block -- this function owns log-driver/log-opts
    # together, so an idempotent re-run must fully reflect the current
    # driver, not just add to what's there.
    installer = make_installer(tmp_path, dry_run=False, docker_log_driver="journald")
    _patch_daemon_json_exists(monkeypatch, {
        "log-driver": "json-file",
        "log-opts": {"max-size": "50m", "max-file": "3"},
    })
    installer._configure_docker_daemon()
    written = json.loads(installer.actions.files["/etc/docker/daemon.json"])
    assert written["log-driver"] == "journald"
    assert "log-opts" not in written


def test_install_docker_merges_existing_key_and_omits_daemon_config_owned_keys(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    _patch_daemon_json_exists(monkeypatch, {"dns": ["1.1.1.1"]})

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"FAKE-KEY"
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: FakeResponse())
    installer.actions.mkdir = lambda path: None
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "update", "-qq")] = ""
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "install", "-y", "--no-install-recommends", "ca-certificates", "curl", "gnupg")] = ""
    installer.actions.outputs[("/usr/bin/apt-get", "-o", "DPkg::Lock::Timeout=600", "install", "-y", "--no-install-recommends", "containerd.io", "docker-buildx-plugin", "docker-ce", "docker-ce-cli", "docker-compose-plugin")] = ""
    installer.actions.outputs[("/usr/bin/systemctl", "enable", "--now", "docker")] = ""
    installer._install_docker()
    written = json.loads(installer.actions.files["/etc/docker/daemon.json"])
    assert written["dns"] == ["1.1.1.1"]
    assert written["features"] == {"buildkit": True}
    assert written["metrics-addr"] == "127.0.0.1:9323"
    assert written["storage-driver"] == "overlay2"
    assert written["userland-proxy"] is False
    assert "live-restore" not in written
    assert "log-driver" not in written
    assert "log-opts" not in written


def test_read_json_for_merge_rejects_unparseable_existing_file(tmp_path, monkeypatch):
    installer = make_installer(tmp_path, dry_run=False)
    real_is_file = Path.is_file
    real_read_text = Path.read_text
    monkeypatch.setattr(
        Path, "is_file",
        lambda self, *a, **kw: str(self) == "/etc/docker/daemon.json" or real_is_file(self, *a, **kw),
    )
    monkeypatch.setattr(
        Path, "read_text",
        lambda self, *a, **kw: "{not json" if str(self) == "/etc/docker/daemon.json" else real_read_text(self, *a, **kw),
    )
    with pytest.raises(RuntimeError, match="unparseable"):
        installer._configure_docker_daemon()


def test_configure_cgroup2_flags_dry_run(tmp_path):
    installer = make_installer(tmp_path)
    installer._configure_cgroup2_flags()
    script = installer.actions.dry_run_writes["/usr/local/sbin/vbpub-cgroup2-flags.sh"]
    assert "memory_recursiveprot" in script
    assert "memory_hugetlb_accounting" in script
    unit = installer.actions.dry_run_writes["/etc/systemd/system/cgroup2-flags.service"]
    assert "ExecStart=/usr/local/sbin/vbpub-cgroup2-flags.sh" in unit
    assert "WantedBy=sysinit.target" in unit
