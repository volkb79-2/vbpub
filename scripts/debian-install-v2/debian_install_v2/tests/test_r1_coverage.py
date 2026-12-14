from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path

import pytest
from cli_extended import invoke_module, invoke_script

from debian_install_v2.actions import ActionError, HostActions
from debian_install_v2.bootstrap import build_cli, main
from debian_install_v2.config import Config, ConfigError, load_config
from debian_install_v2.installer import Installer
from debian_install_v2.state import StateError, StateStore
from debian_install_v2.templates import (
    CONTROL_PLANE_MEMORY_MIN,
    CONTROL_PLANE_SYSTEM_SLICE_UNIT,
    STAGE2_INSTALLER_COMPLETE_SENTINEL,
    control_plane_system_slice_memory_min_bytes,
)


BASE_CONFIG = {
    "schema_version": 1,
    "fresh_install": True,
    "swap_disk_total_gb": 32,
    "swap_partition_count": 8,
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "auto_reboot_after_stage1": False,
    "never_reboot": True,
    "credential_mode": "systemd",
}


def write_config(tmp_path, **overrides):
    data = {**BASE_CONFIG,
            "state_dir": str(tmp_path / "state"),
            "log_dir": str(tmp_path / "logs")}
    data.update(overrides)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data))
    return str(path)


# --- bootstrap.py CLI ---

def test_cli_top_level_version_is_clean(capsys):
    assert main(["--version"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "debian-install-v2 2.0.1\n"
    assert captured.err == ""

def test_documented_wrapper_top_level_version_is_clean(tmp_path):
    wrapper = Path(__file__).resolve().parents[2] / "debian-install-v2.py"
    proc = invoke_script(wrapper, ["--version"], home=tmp_path / "home", cwd=tmp_path)
    assert proc.returncode == 0
    assert proc.stdout == "debian-install-v2 2.0.1\n"
    assert proc.stderr == ""


def test_cli_parser_diagnostics_are_separated_from_help(capsys):
    assert main(["--unknown"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(
        "[ERROR] debian-install-v2.py: the following arguments are required: VERB"
        "\n\nDEBIAN-INSTALL-V2 2.0.1 — Debian host installer\n\nUsage:"
    )


def test_cli_install_dry_run(tmp_path, capsys):
    cfg = write_config(tmp_path)
    rc = main(["install", "--config", cfg, "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    plan = json.loads(out)
    assert plan["result"] == "planned"


def test_cli_install_dry_run_via_inline_config_json(tmp_path, capsys):
    """--config-json (inline, no file) is the mechanism a user pastes into a
    web-hoster's custom-command field would need -- it has existed since
    build_parser() added it but had zero test coverage."""
    data = {**BASE_CONFIG,
            "state_dir": str(tmp_path / "state"),
            "log_dir": str(tmp_path / "logs")}
    rc = main(["install", "--config-json", json.dumps(data), "--dry-run"])
    assert rc == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["result"] == "planned"


def test_cli_config_and_config_json_mutually_exclusive(tmp_path):
    cfg = write_config(tmp_path)
    assert main(["install", "--config", cfg, "--config-json", "{}", "--dry-run"]) == 2


def test_cli_status_requires_state(tmp_path):
    cfg = write_config(tmp_path)
    rc = main(["status", "--config", cfg])
    assert rc == 1


def test_cli_missing_config_refused():
    rc = main(["install"])
    assert rc == 2


def test_cli_resume_uses_state_config(tmp_path, monkeypatch):
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    installer = Installer(config, HostActions(dry_run=True))
    StateStore(config.state_dir).save_new(StateStore.new(config))
    monkeypatch.setenv("VBPUB_STATE_DIR", config.state_dir)
    assert main(["resume", "--dry-run"]) == 0


def test_resume_refuses_manifest_with_different_state_dir(tmp_path):
    current = Config(
        state_dir=str(tmp_path / "current"),
        log_dir=str(tmp_path / "logs"),
        credential_mode="systemd",
    )
    persisted = Config(
        state_dir=str(tmp_path / "other"),
        log_dir=str(tmp_path / "logs"),
        credential_mode="systemd",
    )
    store = StateStore(current.state_dir)
    store.save_new(StateStore.new(persisted))
    installer = Installer(current, HostActions(dry_run=True), inspect_host=False)
    with pytest.raises(StateError, match="does not match the loaded state directory"):
        installer.resume()


def test_cli_verify_after_manifest_is_read_only(tmp_path, monkeypatch):
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    state_dir = Path(config.state_dir)
    backup_dir = state_dir / "backups"
    backup_dir.mkdir(parents=True)
    backup = backup_dir / "ptable.sfdisk"
    backup.write_text("label: gpt\n")
    checksum = backup_dir / "ptable.sfdisk.sha256"
    digest = hashlib.sha256(backup.read_bytes()).hexdigest()
    checksum.write_text(f"{digest}  ptable.sfdisk\n")
    (state_dir / "disk-transaction.json").write_text(json.dumps({
        "backup": str(backup), "checksum": str(checksum)
    }))
    state_path = state_dir / "state.json"
    StateStore(config.state_dir).save_new(StateStore.new(config))
    before_state = state_path.read_bytes()
    monkeypatch.setattr(Installer, "_health_gate_swap_devices", lambda self, **kwargs: None)
    # A fixed MemTotal: this test proves the readback sequence, and its result
    # must not depend on how much RAM the machine running the gate has.
    monkeypatch.setattr(Installer, "_memory_total_bytes", lambda self: 8 * 1024 ** 3)

    expected_memory_min = {
        unit: str(value[1]) for unit, value in CONTROL_PLANE_MEMORY_MIN.items()
    }
    expected_memory_min[CONTROL_PLANE_SYSTEM_SLICE_UNIT] = str(
        control_plane_system_slice_memory_min_bytes(CONTROL_PLANE_MEMORY_MIN)
    )
    observed_units = []

    def systemctl_show(self, argv, description=""):
        assert argv[:3] == ["/usr/bin/systemctl", "show", "-p"]
        prop, unit = argv[3:5]
        if prop == "LoadState":
            return "LoadState=loaded\n"
        assert prop == "MemoryMin"
        observed_units.append(unit)
        return f"MemoryMin={expected_memory_min[unit]}\n"

    monkeypatch.setattr(Installer, "_run", systemctl_show)
    assert main(["verify", "--config", write_config(tmp_path)]) == 0
    assert observed_units == list(expected_memory_min)
    assert state_path.read_bytes() == before_state


def test_verify_does_not_claim_a_dry_run_is_a_live_check(tmp_path):
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="", credential_mode="systemd",
    )
    installer = Installer(config, HostActions(dry_run=True))
    state_dir = Path(config.state_dir)
    backup_dir = state_dir / "backups"
    backup_dir.mkdir(parents=True)
    backup = backup_dir / "ptable.sfdisk"
    backup.write_text("label: gpt\n")
    checksum = backup_dir / "ptable.sfdisk.sha256"
    checksum.write_text(
        f"{hashlib.sha256(backup.read_bytes()).hexdigest()}  ptable.sfdisk\n"
    )
    (state_dir / "disk-transaction.json").write_text(json.dumps({
        "backup": str(backup), "checksum": str(checksum)
    }))
    with pytest.raises(RuntimeError, match="requires live host checks"):
        installer.verify()


def test_cli_disable_and_show_plan(tmp_path, monkeypatch):
    cfg = write_config(tmp_path)
    assert main(["disable-stage2", "--config", cfg, "--dry-run"]) == 0
    plan = {
        "release": "trixie",
        "root_device": "/dev/vda3",
        "new_root_size_sectors": 1024,
        "root_shrink_check": "not required",
        "swap_policy": "off",
        "swap_total_gb": None,
        "swap_achieved_mib": None,
        "swap_retained_before_root_gb": None,
        "swap_after_root_gb": None,
        "swap_partitions": [],
        "partitioning": {"root": "*"},
        "root_policy": "resize",
        "data_partitions": [],
        "plan_table": [{"entry": "root", "device": "/dev/vda3", "number": 3,
                        "identifier": "PARTLABEL=root", "start": 2048, "start_gib": 0.0,
                        "sectors": 1024, "gib": 0.0}],
        "sfdisk_plan": "label: gpt\n",
    }

    class PlanOnly:
        def show_plan(self):
            return plan

    monkeypatch.setattr(
        "debian_install_v2.bootstrap._make_installer",
        lambda args, runtime: PlanOnly(),
    )
    assert main(["plan", "--config", cfg]) == 0


def test_module_invocation_help(tmp_path):
    result = invoke_module(
        "debian_install_v2.bootstrap",
        ["--help"],
        home=tmp_path / "home",
        cwd=Path(__file__).resolve().parents[2],
    )
    assert result.returncode == 0
    assert "<verb>" in result.stdout


def test_cli_resume_without_env():
    rc = main(["resume"])
    assert rc == 2


# --- config validation edge cases ---


def test_config_rejects_bad_schema_version(tmp_path):
    data = dict(BASE_CONFIG, schema_version=99)
    with pytest.raises(ConfigError, match="schema_version"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_non_bool(tmp_path):
    data = dict(BASE_CONFIG, fresh_install="yes")
    with pytest.raises(ConfigError, match="must be a JSON boolean"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_non_int_swap_size():
    data = dict(BASE_CONFIG, swap_disk_total_gb="32")
    with pytest.raises(ConfigError, match="must be an integer"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_swap_size_out_of_range():
    data = dict(BASE_CONFIG, swap_disk_total_gb=999999)
    with pytest.raises(ConfigError, match="swap_disk_total_gb"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_file_count_out_of_range():
    data = dict(BASE_CONFIG, swap_partition_count=0)
    with pytest.raises(ConfigError, match="swap_partition_count"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_bad_pool_percent():
    data = dict(BASE_CONFIG, zswap_pool_percent=200)
    with pytest.raises(ConfigError, match="zswap_pool_percent"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_bad_priority():
    data = dict(BASE_CONFIG, swap_priority=-1)
    with pytest.raises(ConfigError, match="swap_priority"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_relative_path():
    data = dict(BASE_CONFIG, log_dir="relative/path")
    with pytest.raises(ConfigError, match="absolute path"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_non_string_field():
    data = dict(BASE_CONFIG, log_dir=123)
    with pytest.raises(ConfigError, match="must be a string"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_preserve_root_out_of_range():
    data = dict(BASE_CONFIG, preserve_root_size_gb=0)
    with pytest.raises(ConfigError, match="preserve_root_size_gb"):
        load_config(raw_json=json.dumps(data))


def test_config_rejects_bad_credential_mode():
    data = dict(BASE_CONFIG, credential_mode="magic")
    with pytest.raises(ConfigError, match="credential_mode"):
        load_config(raw_json=json.dumps(data))


def test_config_root_storage_requires_var_lib():
    data = dict(BASE_CONFIG, credential_mode="root-storage",
                state_dir="/tmp/state")
    with pytest.raises(ConfigError, match="/var/lib"):
        load_config(raw_json=json.dumps(data))


def test_config_invalid_json():
    with pytest.raises(ConfigError, match="cannot read configuration"):
        load_config(raw_json="{invalid")


def test_config_non_object_root():
    with pytest.raises(ConfigError, match="JSON object"):
        load_config(raw_json="[1,2]")


def test_config_neither_file_nor_json():
    with pytest.raises(ConfigError, match="exactly one"):
        load_config()


def test_config_both_file_and_json(tmp_path):
    cfg = write_config(tmp_path)
    with pytest.raises(ConfigError, match="exactly one"):
        load_config(path=cfg, raw_json="{}")


# --- state error paths ---


def test_state_load_missing(tmp_path):
    store = StateStore(str(tmp_path / "nonexistent"))
    with pytest.raises(StateError, match="does not exist"):
        store.load()


def test_state_load_corrupt(tmp_path):
    d = tmp_path / "state"
    d.mkdir(parents=True)
    (d / "state.json").write_text("{bad")
    store = StateStore(str(d))
    with pytest.raises(StateError, match="cannot load state manifest"):
        store.load()


def test_state_load_bad_schema(tmp_path):
    d = tmp_path / "state"
    d.mkdir(parents=True)
    (d / "state.json").write_text('{"schema_version": 99}')
    store = StateStore(str(d))
    with pytest.raises(StateError, match="unsupported"):
        store.load()


def test_state_save_updates_and_cleanup(tmp_path):
    d = tmp_path / "state"
    d.mkdir(parents=True)
    store = StateStore(str(d))
    store.save_new(StateStore.new(Config(
        state_dir=str(d), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
    )))
    store.save(status="success")
    assert store.load()["status"] == "success"

    bad = d / "state.json"
    bad.unlink()
    bad.mkdir()
    with pytest.raises(OSError):
        store.save_new({"schema_version": 1, "config": {}})
    assert list(d.glob(".state.json.*")) == []


def test_state_cleanup_file_not_found(tmp_path, monkeypatch):
    import debian_install_v2.state as state_module
    d = tmp_path / "state"
    d.mkdir(parents=True)

    def boom(*args, **kwargs):
        raise OSError("boom")

    monkeypatch.setattr(os, "replace", boom)
    store = StateStore(str(d))
    # The temp file gets created, os.replace raises OSError, and cleanup
    # unlink is reached; simulate the unlink racing by making it raise
    # FileNotFoundError once.
    orig_unlink = os.unlink
    calls = {"n": 0}
    def flaky_unlink(path):
        calls["n"] += 1
        raise FileNotFoundError
    monkeypatch.setattr(os, "unlink", flaky_unlink)
    with pytest.raises(OSError):
        store.save_new({"schema_version": 1, "config": {}})
    assert calls["n"] >= 1


# --- actions error paths ---


def test_action_empty_argv():
    actions = HostActions(dry_run=True)
    with pytest.raises(ActionError, match="non-empty"):
        actions.run([])


def test_action_shell_refused_dry_run():
    actions = HostActions(dry_run=True)
    with pytest.raises(ActionError, match="shell commands"):
        actions.run(["/bin/sh", "-c", "echo"])


def test_action_systemctl_unknown_op():
    actions = HostActions(dry_run=True)
    with pytest.raises(ActionError, match="not allowlisted"):
        actions.run(["/usr/bin/systemctl", "destroy", "x"])


def test_action_real_execution_success_and_failure(tmp_path):
    actions = HostActions(dry_run=False)
    ok_dir = tmp_path / "ok"
    actions.run(["/usr/bin/mkdir", "-p", str(ok_dir)], "create dir")
    assert ok_dir.is_dir()
    blocker = tmp_path / "blocker"
    blocker.write_text("file")
    with pytest.raises(ActionError, match="failed"):
        actions.run(["/usr/bin/mkdir", "-p", str(blocker / "sub")], "will fail")


def test_action_read_and_copy_and_helpers(tmp_path):
    actions = HostActions(dry_run=False)
    target = tmp_path / "sub"
    assert actions.read(["/usr/bin/mkdir", "-p", str(target)]) == ""
    src = tmp_path / "src.txt"
    src.write_text("content")
    dst = tmp_path / "dst.txt"
    actions.copy_file(str(src), str(dst))
    assert dst.read_text() == "content"
    assert actions.exists(str(tmp_path)) is True
    assert actions.which("python3") is True
    assert actions.which("definitely-not-a-real-binary-xyz") is False


def test_write_file_cleanup_on_failure(tmp_path):
    actions = HostActions(dry_run=False)
    destination = tmp_path / "occupied"
    destination.mkdir()
    with pytest.raises(OSError):
        actions.write_file(str(destination), "content")
    assert list(tmp_path.glob(".occupied.*")) == []


def test_write_file_cleanup_races(tmp_path, monkeypatch):
    actions = HostActions(dry_run=False)
    destination = tmp_path / "occupied"
    destination.mkdir()
    orig_unlink = os.unlink
    def flaky_unlink(path):
        raise FileNotFoundError
    monkeypatch.setattr(os, "unlink", flaky_unlink)
    with pytest.raises(OSError):
        actions.write_file(str(destination), "content")


def test_write_file_real(tmp_path):
    actions = HostActions(dry_run=False)
    target = tmp_path / "test.txt"
    actions.write_file(str(target), "hello\n")
    assert target.read_text() == "hello\n"


def test_write_file_rejects_relative(tmp_path, monkeypatch):
    # cwd isolated to tmp_path: if this guard's `or` were ever mutated to
    # `and` (a real mutation-testing finding, not hypothetical), the write
    # would silently succeed instead of raising -- and without this chdir it
    # would land in the tracked source tree (the suite's own cwd), dirtying
    # the snapshot assay measures rather than merely failing this one test.
    monkeypatch.chdir(tmp_path)
    actions = HostActions(dry_run=False)
    with pytest.raises(ActionError, match="absolute"):
        actions.write_file("relative.txt", "x")
    assert not (tmp_path / "relative.txt").exists()


# --- installer operational commands ---


def _make_with_state(tmp_path):
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    actions = HostActions(dry_run=True)
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer


def test_status_returns_state_and_logs(tmp_path):
    installer = _make_with_state(tmp_path)
    result = installer.status()
    assert result["schema_version"] == 1
    assert result["dry_run"] is True


def test_verify_missing_manifest(tmp_path):
    installer = _make_with_state(tmp_path)
    with pytest.raises(RuntimeError, match="does not exist"):
        installer.verify()


def test_show_plan_returns_partitions(tmp_path):
    installer = _make_with_state(tmp_path)
    plan = installer.show_plan()
    assert len(plan["swap_partitions"]) == 4
    assert plan["release"] == "trixie"


def test_disable_stage2_sets_state(tmp_path):
    installer = _make_with_state(tmp_path)
    installer.disable_stage2()
    assert any(
        action.description == "disable stage2 unit"
        for action in installer.actions.planned
    )


def test_disable_stage2_writes_sentinel_and_next_resume_noops(
    tmp_path, monkeypatch,
):
    """A disabled stage two must remain disabled across a later resume."""
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))

    installer.disable_stage2()

    state_dir = Path(config.state_dir)
    assert (state_dir / "stage2_done").exists()
    assert (state_dir / STAGE2_INSTALLER_COMPLETE_SENTINEL).exists()
    monkeypatch.setattr(
        installer,
        "_stage2",
        lambda: (_ for _ in ()).throw(AssertionError("disabled stage2 ran")),
    )
    planned = list(actions.planned)
    assert installer.resume() is False
    assert actions.planned == planned


def test_resume_removes_controller_ssh_key_only_after_stage2_done_marker(tmp_path, monkeypatch):
    # Regression, 2026-09-09 (v1001 round 12, the first fully successful
    # live install this whole effort): _remove_controller_ssh_key() used
    # to run INSIDE _stage2(), before the caller (resume()) ever touches
    # the stage2_done marker file. scp-api-install-host.py's own
    # completion poller authenticates with that exact controller key --
    # revoking it before the marker exists let a successful install
    # permanently strand its own external poller (unable to reconnect to
    # ever see the marker it's waiting for), which then spuriously
    # reported a TimeoutError for an install that had actually succeeded.
    # Must happen strictly after the marker is on disk.
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    monkeypatch.setattr(installer, "_stage2", lambda: None)

    marker_existed_at_call_time = {}

    def fake_remove_key():
        marker_existed_at_call_time["value"] = (
            Path(config.state_dir, "stage2_done").exists()
        )

    monkeypatch.setattr(installer, "_remove_controller_ssh_key", fake_remove_key)
    installer.resume()
    assert marker_existed_at_call_time["value"] is True


def test_resume_loads_credentials_and_thread(tmp_path, monkeypatch):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    state_dir = Path(config.state_dir)
    cred_dir = tmp_path / "systemd-credentials"
    cred_dir.mkdir(parents=True)
    (cred_dir / "telegram_bot_token").write_text("123:token\n")
    (cred_dir / "telegram_chat_id").write_text("456\n")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(cred_dir))
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    (state_dir / "telegram_thread_id").write_text("789\n")
    monkeypatch.setattr(installer, "_stage2", lambda: None)
    installer.resume()
    assert installer.config.telegram_bot_token == "123:token"
    assert installer.config.telegram_chat_id == "456"
    state = StateStore(config.state_dir).load()
    assert state["telegram_thread_id"] == "789"
    assert state["status"] == "success"
    assert (state_dir / "stage2_done").exists()


@pytest.mark.parametrize("dry_run", [False, True])
def test_ext4_stage2_completion_sentinel_tracks_real_completion_and_dry_run(
    tmp_path, monkeypatch, dry_run,
):
    """The ext4 completion path must write the unit sentinel only for a real run."""
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    actions = FakeHostActions()
    actions.dry_run = dry_run
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))
    monkeypatch.setattr(installer, "_stage2", lambda: None)

    assert installer.resume() is True

    state_dir = Path(config.state_dir)
    assert (state_dir / "stage2_done").exists() is not dry_run
    assert (state_dir / STAGE2_INSTALLER_COMPLETE_SENTINEL).exists() is not dry_run


def test_resume_failure_records_state(tmp_path, monkeypatch):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        credential_mode="systemd",
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    installer = Installer(config, actions)
    StateStore(config.state_dir).save_new(StateStore.new(config))

    def boom():
        raise RuntimeError("boom")
    monkeypatch.setattr(installer, "_stage2", boom)
    with pytest.raises(RuntimeError, match="boom"):
        installer.resume()
    state = StateStore(config.state_dir).load()
    assert state["status"] == "failed"
    assert state["last_error"] == "boom"


def test_discover_root_rejects_non_block(tmp_path):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "overlay overlay\n"
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
    )
    with pytest.raises(RuntimeError, match="plain block-device"):
        Installer(config, actions)


def test_discover_root_rejects_malformed(tmp_path):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/mystery ext4\n"
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
    )
    with pytest.raises(RuntimeError, match="cannot derive"):
        Installer(config, actions)


def test_detect_release_unsupported(tmp_path, monkeypatch):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    fake_content = 'PRETTY_NAME="Debian GNU/Linux 99"\nVERSION_CODENAME=notreal\n'
    monkeypatch.setattr("pathlib.Path.read_text", lambda self, **kw: fake_content)
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
    )
    with pytest.raises(ConfigError, match="unsupported or undetected"):
        Installer(config, actions)


def test_show_plan_reads_existing_file(tmp_path):
    installer = _make_with_state(tmp_path)
    plan_path = Path(installer.config.state_dir) / "partition-plan.sfdisk"
    plan_path.write_text("custom-plan\n")
    plan = installer.show_plan()
    assert plan["sfdisk_plan"] == "custom-plan\n"


def test_disk_facts_missing_root(tmp_path):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/sbin/blockdev", "--getsize64", "/dev/vda")] = str(512 * 1024 ** 3)
    actions.outputs[("/usr/sbin/sfdisk", "--dump", "/dev/vda")] = "label: gpt\ndevice: /dev/vda\n\n"
    installer = Installer(config, actions)
    with pytest.raises(RuntimeError, match="could not parse"):
        installer._disk_facts()


def _configure_preflight_vda(installer, entries, *, root_number, root_start, root_size):
    installer.root_disk = "vda"
    installer.root_number = root_number
    installer.root_partition_path = f"/dev/vda{root_number}"
    installer._disk_facts = lambda: (40_000_000, root_start, root_size)
    installer._live_partition_entries = lambda *_args: entries


def test_preflight_rejects_unexpected_mounts(tmp_path):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE")] = (
        "/dev/vda3 / ext4\n/dev/vda4 /mnt ext4\n"
    )
    installer = Installer(config, actions)
    _configure_preflight_vda(
        installer,
        {
            3: {"start": "2048", "size": "10000", "type": "linux"},
            4: {"start": "12048", "size": "10000", "type": "linux"},
        },
        root_number=3,
        root_start=2048,
        root_size=10000,
    )
    with pytest.raises(RuntimeError, match="partitions are mounted"):
        installer._preflight_disk_transaction()


def test_preflight_allows_high_numbered_boot_partition_physically_before_root(tmp_path):
    """Debian genericcloud uses p14/p15 before root p1; IDs are not order.

    The ESP is mounted during the transaction and must be allowed because its
    full extent ends before root starts and the writer preserves it unchanged.
    """
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE")] = (
        "/dev/vda15 /boot/efi vfat\n/dev/vda1 / ext4\n"
    )
    installer = Installer(config, actions)
    _configure_preflight_vda(
        installer,
        {
            14: {"start": "2048", "size": "6144", "type": "bios"},
            15: {"start": "8192", "size": "253952", "type": "efi"},
            1: {"start": "262144", "size": "20000000", "type": "linux"},
        },
        root_number=1,
        root_start=262144,
        root_size=20000000,
    )
    preflight = installer._preflight_disk_transaction()
    assert preflight["holders"] == []
    assert len(preflight["mounts"]) == 2


def test_preflight_rejects_mounted_partition_physically_after_root(tmp_path):
    """Mounted data after root remains a refusal, regardless of partition ID."""
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda1 ext4\n"
    actions.outputs[("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE")] = (
        "/dev/vda15 /boot/efi vfat\n/dev/vda1 / ext4\n/dev/vda2 /mnt ext4\n"
    )
    installer = Installer(config, actions)
    _configure_preflight_vda(
        installer,
        {
            15: {"start": "8192", "size": "253952", "type": "efi"},
            1: {"start": "262144", "size": "20000000", "type": "linux"},
            2: {"start": "20262144", "size": "10000", "type": "linux"},
        },
        root_number=1,
        root_start=262144,
        root_size=20000000,
    )
    with pytest.raises(RuntimeError, match="partitions are mounted"):
        installer._preflight_disk_transaction()


def test_preflight_rejects_holders(tmp_path, monkeypatch):
    from debian_install_v2.tests.test_fake_integration import FakeHostActions
    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
    )
    actions = FakeHostActions()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    actions.outputs[("/usr/bin/findmnt", "-rn", "-o", "SOURCE,TARGET,FSTYPE")] = "/dev/vda3 / ext4\n"
    installer = Installer(config, actions)
    monkeypatch.setattr("pathlib.Path.is_dir", lambda self, **kw: True)
    monkeypatch.setattr("pathlib.Path.iterdir", lambda self, **kw: iter([Path("/fake/dm-0")]))
    with pytest.raises(RuntimeError, match="active holder"):
        installer._preflight_disk_transaction()


# --- controller SSH key install/removal ---------------------------------

_AUTHORIZED_KEYS = "/root/.ssh/authorized_keys"
_real_path_is_file = Path.is_file
_real_path_read_text = Path.read_text


def _fake_is_file(result):
    # Scoped to /root/.ssh/authorized_keys only -- a blanket Path.is_file
    # monkeypatch also breaks StateStore.load()'s own is_file() check, since
    # _mark_step() (called by both methods under test) reads real state.json.
    def _fn(self, *a, **kw):
        if str(self) == _AUTHORIZED_KEYS:
            return result
        return _real_path_is_file(self, *a, **kw)
    return _fn


def _fake_read_text(content):
    def _fn(self, *a, **kw):
        if str(self) == _AUTHORIZED_KEYS:
            return content
        return _real_path_read_text(self, *a, **kw)
    return _fn


def _make_with_pubkey(tmp_path, pubkey=""):
    from debian_install_v2.actions import PlannedAction
    from debian_install_v2.tests.test_fake_integration import FakeHostActions

    class _FakeActionsWithSSH(FakeHostActions):
        # FakeHostActions fakes run()/write_file() but not mkdir() -- these
        # tests need dry_run=False (to reach _configure_controller_ssh_key's
        # real, non-dry-run branches), and the real mkdir() would otherwise
        # try to create /root/.ssh on the test host for real.
        def mkdir(self, path: str) -> None:
            self.planned.append(PlannedAction(("/usr/bin/mkdir", "-p", path), f"create directory {path}", True))

    config = Config(
        state_dir=str(tmp_path / "state"), log_dir=str(tmp_path / "logs"),
        telegram_bot_token="", telegram_chat_id="",
        auto_reboot_after_stage1=False,
        controller_ssh_pubkey=pubkey,
    )
    actions = _FakeActionsWithSSH()
    actions.outputs[("/usr/bin/findmnt", "-n", "-o", "SOURCE,FSTYPE", "--nofsroot", "/")] = "/dev/vda3 ext4\n"
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return Installer(config, actions), actions


def test_configure_controller_ssh_key_skipped_when_not_configured(tmp_path):
    installer, actions = _make_with_pubkey(tmp_path)
    installer._configure_controller_ssh_key()
    assert "/root/.ssh/authorized_keys" not in actions.files
    assert not any(a.argv[0] == "/usr/bin/mkdir" for a in actions.planned)


def test_configure_controller_ssh_key_installs_when_configured(tmp_path, monkeypatch):
    pubkey = "ssh-ed25519 AAAAtest vbpub-controller-ephemeral-v1001-20260908"
    installer, actions = _make_with_pubkey(tmp_path, pubkey)
    monkeypatch.setattr(Path, "is_file", _fake_is_file(False))
    installer._configure_controller_ssh_key()
    assert actions.files["/root/.ssh/authorized_keys"].decode() == pubkey + "\n"


def test_configure_controller_ssh_key_preserves_existing_entries(tmp_path, monkeypatch):
    """Regression: Config.controller_ssh_pubkey is meant to be an ADDITIONAL
    safety net alongside whatever the provider's own key injection already
    put in authorized_keys (the operator's real, persistent key) -- it must
    never clobber that."""
    operator_key = "ssh-ed25519 AAAAoperator operator@laptop"
    pubkey = "ssh-ed25519 AAAAephemeral vbpub-controller-ephemeral"
    installer, actions = _make_with_pubkey(tmp_path, pubkey)
    monkeypatch.setattr(Path, "is_file", _fake_is_file(True))
    monkeypatch.setattr(Path, "read_text", _fake_read_text(operator_key + "\n"))
    installer._configure_controller_ssh_key()
    content = actions.files["/root/.ssh/authorized_keys"].decode()
    assert operator_key in content
    assert pubkey in content


def test_configure_controller_ssh_key_idempotent(tmp_path, monkeypatch):
    pubkey = "ssh-ed25519 AAAAtest vbpub-controller-ephemeral"
    installer, actions = _make_with_pubkey(tmp_path, pubkey)
    monkeypatch.setattr(Path, "is_file", _fake_is_file(True))
    monkeypatch.setattr(Path, "read_text", _fake_read_text(pubkey + "\n"))
    installer._configure_controller_ssh_key()
    assert "/root/.ssh/authorized_keys" not in actions.files


def test_remove_controller_ssh_key_noop_when_not_configured(tmp_path):
    installer, actions = _make_with_pubkey(tmp_path)
    installer._remove_controller_ssh_key()
    assert "/root/.ssh/authorized_keys" not in actions.files


def test_remove_controller_ssh_key_strips_only_the_ephemeral_line(tmp_path, monkeypatch):
    """Regression / design requirement: at the end of stage2, the
    controller's own ephemeral key must be removed -- no further controller
    access is needed -- but the operator's own persistent key must survive."""
    operator_key = "ssh-ed25519 AAAAoperator operator@laptop"
    pubkey = "ssh-ed25519 AAAAephemeral vbpub-controller-ephemeral"
    installer, actions = _make_with_pubkey(tmp_path, pubkey)
    monkeypatch.setattr(Path, "is_file", _fake_is_file(True))
    monkeypatch.setattr(Path, "read_text", _fake_read_text(f"{operator_key}\n{pubkey}\n"))
    installer._remove_controller_ssh_key()
    content = actions.files["/root/.ssh/authorized_keys"].decode()
    assert operator_key in content
    assert pubkey not in content


def test_remove_controller_ssh_key_skips_when_file_missing(tmp_path, monkeypatch):
    pubkey = "ssh-ed25519 AAAAtest vbpub-controller-ephemeral"
    installer, actions = _make_with_pubkey(tmp_path, pubkey)
    monkeypatch.setattr(Path, "is_file", _fake_is_file(False))
    installer._remove_controller_ssh_key()
    assert "/root/.ssh/authorized_keys" not in actions.files
