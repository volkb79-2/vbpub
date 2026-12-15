"""Boot-time activation of installer-owned swap partitions."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from debian_install_v2 import templates
from debian_install_v2.actions import HostActions
from debian_install_v2.config import Config
from debian_install_v2.installer import Installer
from debian_install_v2.state import StateStore


EXPECTED_SWAP_ACTIVATE_SERVICE = """\
[Unit]
Description=Activate and verify fstab swap partitions
DefaultDependencies=no
After=zswap-config.service
Before=swap.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/vbpub/vbpub-swap-activate
FailureAction=none
TimeoutStartSec=30s

[Install]
RequiredBy=swap.target
"""

EXPECTED_MIN_FREE_FLOOR_SERVICE = """\
[Unit]
Description=Raise vm.min_free_kbytes to a floor when the kernel value is lower
DefaultDependencies=no
After=systemd-sysctl.service
Before=sysinit.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/vbpub/vbpub-min-free-floor

[Install]
WantedBy=sysinit.target
"""


def make(tmp_path: Path, **overrides) -> Installer:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config = Config(
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="",
        telegram_chat_id="",
        credential_mode="systemd",
        **overrides,
    )
    installer = Installer(config, HostActions(dry_run=True), inspect_host=False)
    installer.root_disk = "vda"
    installer.state.dry_run = False
    StateStore(config.state_dir).save_new(StateStore.new(config))
    return installer


def fake_swapon(
    tmp_path: Path, *, active: bool, initially_active: tuple[Path, ...] = ()
) -> tuple[Path, Path, Path]:
    swapon = tmp_path / "swapon"
    active_file = tmp_path / "active-swaps"
    log = tmp_path / "swapon.log"
    active_file.write_text(
        "".join(f"{path}\n" for path in initially_active), encoding="utf-8"
    )
    log.write_text("", encoding="utf-8")
    swapon.write_text(
        """\
#!/bin/sh
if [ "$1" = "--show=NAME" ]; then
  [ "$VBPUB_TEST_SWAP_ACTIVE" = "1" ] && cat "$VBPUB_TEST_SWAP_NAMES"
  exit 0
fi
printf '%s\\n' "$*" >> "$VBPUB_TEST_SWAP_LOG"
path=
while [ "$#" -gt 0 ]; do
  case "$1" in
    -p) shift 2 ;;
    --discard=*) shift ;;
    *) path=$1; shift ;;
  esac
done
[ "$VBPUB_TEST_SWAP_ACTIVE" = "1" ] || exit 0
printf '%s\\n' "$path" >> "$VBPUB_TEST_SWAP_NAMES"
""",
        encoding="utf-8",
    )
    swapon.chmod(0o755)
    return swapon, active_file, log


def run_activate_script(
    tmp_path: Path,
    fstab: str,
    *,
    active: bool = True,
    initially_active: tuple[Path, ...] = (),
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    script = tmp_path / "vbpub-swap-activate"
    script.write_text(templates.SWAP_ACTIVATE_SCRIPT, encoding="utf-8")
    fstab_path = tmp_path / "fstab"
    fstab_path.write_text(fstab, encoding="utf-8")
    swapon, active_file, log = fake_swapon(
        tmp_path, active=active, initially_active=initially_active
    )
    env = {
        **os.environ,
        "VBPUB_FSTAB": str(fstab_path),
        "VBPUB_SWAPON": str(swapon),
        "VBPUB_SWAP_WAIT_SECONDS": "0",
        "VBPUB_TEST_SWAP_ACTIVE": "1" if active else "0",
        "VBPUB_TEST_SWAP_NAMES": str(active_file),
        "VBPUB_TEST_SWAP_LOG": str(log),
    }
    result = subprocess.run(
        ["sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    return result, active_file, log


def test_swap_activation_unit_literally_bypasses_generated_device_jobs(tmp_path):
    installer = make(tmp_path)
    installer._configure_swap_activation()

    assert installer.actions.dry_run_writes[
        "/etc/systemd/system/vbpub-swap-activate.service"
    ] == EXPECTED_SWAP_ACTIVATE_SERVICE
    assert installer.actions.dry_run_writes[
        "/usr/lib/vbpub/vbpub-swap-activate"
    ] == templates.SWAP_ACTIVATE_SCRIPT
    assert templates.SWAP_ACTIVATE_SERVICE == EXPECTED_SWAP_ACTIVATE_SERVICE
    assert (
        "/usr/bin/systemctl",
        "enable",
        "--now",
        "vbpub-swap-activate.service",
    ) in [action.argv for action in installer.actions.planned]
    assert "RequiredBy=swap.target" in templates.SWAP_ACTIVATE_SERVICE

    off = make(tmp_path / "off", swap_policy="off")
    installed = {
        "/etc/systemd/system/vbpub-swap-activate.service",
        "/usr/lib/vbpub/vbpub-swap-activate",
    }
    off.actions.exists = lambda path: path in installed
    off._disable_active_swap()
    assert installed <= set(off.actions.dry_run_removals)
    assert (
        "/usr/bin/systemctl",
        "disable",
        "vbpub-swap-activate.service",
    ) in [action.argv for action in off.actions.planned]


def test_swap_activation_script_literally_uses_noauto_rows_and_their_priority_and_discard(
    tmp_path,
):
    first = tmp_path / "swap-a"
    second = tmp_path / "swap-b"
    first.write_text("")
    second.write_text("")
    result, active_file, log = run_activate_script(
        tmp_path,
        (
            f"{first} none swap sw,pri=10,discard=once,nofail,noauto 0 0\n"
            f"{second} none swap sw,pri=20,discard=pages,nofail,noauto 0 0\n"
        ),
    )

    assert result.returncode == 0
    assert result.stdout == "vbpub-swap-activate: every configured swap source is active\n"
    assert result.stderr == ""
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{first} -p 10 --discard=once",
        f"{second} -p 20 --discard=pages",
    ]
    assert active_file.read_text(encoding="utf-8").splitlines() == [
        str(first),
        str(second),
    ]

    repeated, repeated_active, repeated_log = run_activate_script(
        tmp_path,
        (
            f"{first} none swap sw,pri=10,discard=once,nofail,noauto 0 0\n"
            f"{second} none swap sw,pri=20,discard=pages,nofail,noauto 0 0\n"
        ),
        initially_active=(first, second),
    )
    assert repeated.returncode == 0
    assert repeated.stdout == "vbpub-swap-activate: every configured swap source is active\n"
    assert repeated_log.read_text(encoding="utf-8") == ""
    assert repeated_active.read_text(encoding="utf-8").splitlines() == [
        str(first),
        str(second),
    ]


def test_swap_activation_script_names_an_absent_noauto_device(tmp_path):
    missing = tmp_path / "missing-swap"
    result, _active_file, _log = run_activate_script(
        tmp_path,
        f"{missing} none swap sw,pri=10,discard=once,nofail,noauto 0 0\n",
    )

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (
        f"vbpub-swap-activate: swap device path(s) absent after 0s: {missing}\n"
    )


def test_swap_activation_script_names_a_source_swapon_did_not_activate(tmp_path):
    source = tmp_path / "swap-a"
    source.write_text("")
    result, _active_file, _log = run_activate_script(
        tmp_path,
        f"{source} none swap sw,pri=10,discard=once,nofail,noauto 0 0\n",
        active=False,
    )

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (
        "vbpub-swap-activate: fstab swap source(s) inactive after activation: "
        f"{source}({source})\n"
    )


def test_min_free_floor_service_literally_executes_from_the_root_subvolume(tmp_path):
    installer = make(tmp_path)
    installer._configure_zswap()

    assert installer.actions.dry_run_writes[
        "/etc/systemd/system/vbpub-min-free-floor.service"
    ] == EXPECTED_MIN_FREE_FLOOR_SERVICE
    assert installer.actions.dry_run_writes[
        "/usr/lib/vbpub/vbpub-min-free-floor"
    ] == templates.render_min_free_floor_script()
    assert "/usr/local/sbin/vbpub-min-free-floor" not in installer.actions.dry_run_writes
    assert "After=local-fs.target" not in templates.MIN_FREE_FLOOR_SERVICE
    assert "Before=sysinit.target" in templates.MIN_FREE_FLOOR_SERVICE


def test_swap_fstab_row_literally_opts_out_of_generated_boot_activation():
    assert Installer._swap_fstab_entry(
        "PARTUUID=abcd none swap sw,pri=10,discard=once,nofail,"
        "x-systemd.device-timeout=5s 0 0"
    ) == (
        "PARTUUID=abcd none swap sw,pri=10,discard=once,nofail,noauto 0 0"
    )
