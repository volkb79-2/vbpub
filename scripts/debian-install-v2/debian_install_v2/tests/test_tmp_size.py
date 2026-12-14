"""The /tmp tmpfs ceiling: config key, derived default, drop-in, live apply.

Debian's stock `tmp.mount` shipped `Options=...,size=50%,...`, i.e. a tmpfs
sized to half of RAM. On an 8 GB host that is ~3.9 GiB, and a real fill once
left 0 bytes free so every `docker exec` failed with a misleading "cockpit
container is not running". This installer now sets an explicit size instead of
inheriting that default (operator decision, docs/DESIGN-GUIDE.md "The /tmp
tmpfs ceiling"): unset means half the effective swap total, an explicit
`tmp_size_gib` wins, and the drop-in must restate the stock options because a
systemd `Options=` assignment replaces the whole list. These tests pin each
half of that rule at a fake `HostActions` boundary so a future edit cannot
quietly restore the `size=50%` inheritance or drop an option.
"""

from __future__ import annotations

import pytest

from debian_install_v2.actions import ActionError, HostActions, PlannedAction
from debian_install_v2.config import (
    TMP_SIZE_OFF_SWAP_FALLBACK_GIB,
    Config,
    ConfigError,
    load_config,
    validate_config,
)
from debian_install_v2.disk_layout import GIB, automatic_swap_size_gb
from debian_install_v2.installer import Installer
from debian_install_v2.templates import (
    TMP_MOUNT_DROPIN,
    TMP_MOUNT_STOCK_OPTIONS_WITHOUT_SIZE,
    TMP_MOUNT_UNIT,
    render_tmp_mount_dropin,
)

DROPIN_PATH = f"/etc/systemd/system/{TMP_MOUNT_UNIT}.d/{TMP_MOUNT_DROPIN}"


class _RecordingActions(HostActions):
    """A fake boundary: records writes, answers findmnt/mount deterministically.

    The production ``_validate`` still runs on every argv, so a test that
    exercises the installer also proves the remount and findmnt invocations
    remain allowlisted.
    """

    def __init__(
        self,
        *,
        tmp_fstype="tmpfs",
        tmp_is_mount=True,
        tmp_mount_error: str | None = None,
        tmp_empty_row: bool = False,
        tmp_options: str | None = None,
        later_dropins: list[str] | None = None,
        dropin_list_error: str | None = None,
        dry_run=False,
    ):
        super().__init__(dry_run=dry_run)
        self.files: dict[str, str] = {}
        self.tmp_fstype = tmp_fstype
        self.tmp_is_mount = tmp_is_mount
        self.tmp_mount_error = tmp_mount_error
        self.tmp_empty_row = tmp_empty_row
        self.tmp_options = tmp_options
        self.later_dropins = list(later_dropins or [])
        self.dropin_list_error = dropin_list_error
        self.remount_error: str | None = None
        self.remounts: list[tuple[str, ...]] = []
        self.options_reads: list[tuple[str, ...]] = []
        self.dropin_lists: list[str] = []

    def run(self, argv, description="", dangerous=False, input=None, timeout=None):
        self._validate(list(argv))
        key = tuple(argv)
        self.planned.append(PlannedAction(key, description or " ".join(argv), dangerous))
        if argv[0] == "/usr/bin/findmnt" and argv[-1] == "/tmp":
            field = argv[argv.index("-o") + 1]
            if field == "OPTIONS":
                self.options_reads.append(key)
                return f"{self.tmp_options or ''}\n"
            if not self.tmp_is_mount:
                raise ActionError("action failed (1): read the /tmp filesystem type\n")
            if self.tmp_mount_error:
                raise ActionError(self.tmp_mount_error)
            if self.tmp_empty_row:
                return ""
            return f"{self.tmp_fstype} {self.tmp_fstype}\n"
        if argv[0] == "/usr/bin/mount" and "remount" in " ".join(argv):
            if self.remount_error:
                raise ActionError(self.remount_error)
            self.remounts.append(key)
            if self.tmp_options is None:
                remount_size = next(
                    option.removeprefix("remount,")
                    for option in argv
                    if option.startswith("remount,size=")
                )
                gib = int(remount_size.removeprefix("size=").removesuffix("G"))
                # findmnt reports the kernel-normalized tmpfs size, not the
                # unit string passed to mount.
                self.tmp_options = f"rw,nosuid,nodev,relatime,size={gib * 1024**2}k"
            return ""
        return ""

    def write_file(self, path: str, content: str, mode: int = 0o644) -> None:
        self.planned.append(PlannedAction(("/usr/bin/tee", path), f"write {path}", True))
        if self.dry_run:
            self.dry_run_writes[path] = content
        else:
            self.files[path] = content

    def list_files(self, path: str) -> list[str]:
        self.dropin_lists.append(path)
        if self.dropin_list_error:
            raise OSError(self.dropin_list_error)
        return list(self.later_dropins)


class _RecordingState:
    """A step recorder that ignores ``dry_run`` so a dry-run's step is visible."""

    def __init__(self) -> None:
        self.steps: dict[str, dict[str, str]] = {}

    def load(self):
        return {"steps": dict(self.steps)}

    def mark_step(self, name: str, status: str, detail: str = "") -> None:
        self.steps[name] = {"status": status, "detail": detail}


def _installer(tmp_path, *, actions=None, **overrides) -> Installer:
    config = Config(
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="",
        telegram_chat_id="",
        credential_mode="systemd",
        **overrides,
    )
    installer = Installer(config, actions or _RecordingActions(), inspect_host=False)
    installer.state = _RecordingState()
    return installer


# --- the resolved-size rule -------------------------------------------------


def test_default_tmp_size_is_half_the_effective_swap_total(tmp_path):
    """Unset tmp_size_gib must derive from the SAME swap-total path as the plan.

    With an explicit swap total of 16 the effective total is 16 by definition,
    so half is 8. This pins "half the effective swap total" rather than a
    hand-picked literal.
    """
    installer = _installer(tmp_path, swap_disk_total_gb=16)
    assert installer._resolve_tmp_size_gib() == 8


def test_default_tmp_size_follows_the_automatic_swap_total(tmp_path, monkeypatch):
    """With no explicit swap total, the default must reuse automatic_swap_size_gb.

    Disk 512 GiB and 8 GiB RAM make automatic sizing pick min(20% of disk, 2x
    RAM) = 16 GiB; half of that is 8. Patching the two host-fact readers keeps
    the test independent of the gate host's own disk and RAM.
    """
    installer = _installer(tmp_path)
    monkeypatch.setattr(installer, "_disk_facts", lambda: (512 * GIB // 512, 0, 0))
    monkeypatch.setattr(installer, "_memory_total_bytes", lambda: 8 * GIB)
    expected_total = automatic_swap_size_gb(disk_bytes=512 * GIB, memory_bytes=8 * GIB)
    assert expected_total == 16
    assert installer._resolve_tmp_size_gib() == 8


def test_default_tmp_size_floors_at_one_gib_for_a_tiny_swap_total(tmp_path):
    """Half of a 3 GiB swap is 1.5 GiB; the floor keeps a usable whole-GiB ceiling."""
    installer = _installer(tmp_path, swap_disk_total_gb=3)
    assert installer._resolve_tmp_size_gib() == 1


def test_explicit_tmp_size_wins_over_the_derived_default(tmp_path):
    """An explicit tmp_size_gib must not be overridden by the half-swap rule."""
    installer = _installer(tmp_path, swap_disk_total_gb=16, tmp_size_gib=4)
    assert installer._resolve_tmp_size_gib() == 4


def test_swap_off_uses_the_documented_fallback(tmp_path):
    """With no swap there is no total to halve; the fallback must apply, not 0."""
    installer = _installer(tmp_path, swap_policy="off")
    assert installer._resolve_tmp_size_gib() == TMP_SIZE_OFF_SWAP_FALLBACK_GIB
    assert TMP_SIZE_OFF_SWAP_FALLBACK_GIB >= 1


def test_swap_off_still_honours_an_explicit_tmp_size(tmp_path):
    """The fallback is only the DEFAULT: an operator value still wins with swap off."""
    installer = _installer(tmp_path, swap_policy="off", tmp_size_gib=6)
    assert installer._resolve_tmp_size_gib() == 6


# --- the rendered drop-in ---------------------------------------------------


def test_rendered_dropin_carries_the_resolved_size_and_keeps_every_stock_option():
    """The Options= assignment replaces the whole stock list, so all of it must be restated.

    A drop-in's `Options=` is a string list, not an append: omitting mode=1777
    would change /tmp's permissions, and a leftover `size=50%` would restore
    exactly the inherited default this change removes.
    """
    text = render_tmp_mount_dropin(8)
    assert "[Mount]" in text
    option_line = next(line for line in text.splitlines() if line.startswith("Options="))
    options = option_line.removeprefix("Options=").split(",")
    assert options[0] == "size=8G"
    # Scoped to the OPTIONS, not the whole document: the drop-in's own comment
    # deliberately names the `size=50%` default it replaces, so a document-wide
    # search would fail on the explanation rather than on the setting.
    assert not [option for option in options if "size=50%" in option]
    assert not [option for option in options if "%" in option]
    assert option_line.count("size=") == 1
    for stock in TMP_MOUNT_STOCK_OPTIONS_WITHOUT_SIZE:
        assert stock in options, stock


def test_rendered_dropin_refuses_a_non_positive_size():
    for bad in (0, -1, True):
        with pytest.raises(ValueError):
            render_tmp_mount_dropin(bad)


# --- applying it ------------------------------------------------------------


def test_configure_reports_success_only_after_a_matching_live_readback(tmp_path):
    """A remount alone is not proof: the live OPTIONS read-back must carry the resolved size.

    The fake reports kernel-normalized ``8388608k`` for 8G, so this also pins
    semantic size matching rather than a fragile literal-string comparison.
    """
    actions = _RecordingActions(tmp_fstype="tmpfs")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(8)
    assert actions.remounts == [("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")]
    assert actions.options_reads == [
        ("/usr/bin/findmnt", "-rn", "-o", "OPTIONS", "/tmp")
    ]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert "8 GiB" in step["detail"]


def test_configure_warns_when_findmnt_cannot_read_the_tmp_mount(tmp_path):
    """A failed mount read is not evidence of "no tmpfs"; a skip there would certify a false state."""
    actions = _RecordingActions(
        tmp_mount_error=(
            "action failed (1): read the /tmp filesystem type\n"
            "findmnt: failed to read the mount table"
        )
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert DROPIN_PATH in actions.files
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "could not be determined" in step["detail"]
    assert "failed to read the mount table" in step["detail"]


def test_configure_skips_when_tmp_is_not_its_own_mount(tmp_path):
    """The legitimate exit-1 empty result means no live tmpfs to remount; the boot drop-in still applies."""
    actions = _RecordingActions(tmp_is_mount=False)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert DROPIN_PATH in actions.files
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "skipped"
    assert "no /tmp mount" in step["detail"]


def test_configure_warns_on_an_exit_zero_empty_findmnt_row(tmp_path):
    """An exit-zero response with no row did not establish a filesystem type, so it cannot be skipped."""
    actions = _RecordingActions(tmp_empty_row=True)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "exited 0 with no row" in step["detail"]


def test_configure_does_not_claim_a_cap_when_tmp_is_not_a_tmpfs(tmp_path):
    """A real non-tmpfs filesystem type gets a skip that names it, never a live-cap claim."""
    actions = _RecordingActions(tmp_fstype="overlay")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    # The durable drop-in is still written (so a future tmpfs /tmp is capped)...
    assert DROPIN_PATH in actions.files
    # ...but nothing is remounted and the step is `skipped`, naming the real type.
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "skipped"
    assert "overlay" in step["detail"]
    assert "not a tmpfs" in step["detail"]


def test_configure_warns_when_live_options_do_not_carry_the_resolved_size(tmp_path):
    """A successful remount command is not proof of the live value; warn with what findmnt actually shows."""
    actions = _RecordingActions(tmp_options="rw,relatime,size=50%")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "rw,relatime,size=50%" in step["detail"]
    assert "size=8G is not live" in step["detail"]


def test_configure_warns_when_a_later_dropin_overrides_ours_at_reboot(tmp_path):
    """Lexicographically later drop-ins win at boot, so a live-only success would hide a reboot regression."""
    later = "99-site-tmp-size.conf"
    actions = _RecordingActions(later_dropins=[TMP_MOUNT_DROPIN, later])
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(8)
    assert actions.remounts == [("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert later in step["detail"]
    assert "override this value at the next boot" in step["detail"]


def test_configure_reports_a_warn_on_a_failed_live_remount(tmp_path):
    """The drop-in is durable; a failed immediate remount must warn, never abort."""
    actions = _RecordingActions(tmp_fstype="tmpfs")
    actions.remount_error = "mount: /tmp: remount failed"
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "remount failed" in step["detail"]


def test_dry_run_writes_the_dropin_but_skips_the_remount(tmp_path):
    """A dry run plans the ceiling (drop-in + step) without touching the live host."""
    actions = _RecordingActions(dry_run=True)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.dry_run_writes[DROPIN_PATH] == render_tmp_mount_dropin(8)
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "planned"
    assert "8 GiB" in step["detail"]


# --- config validation ------------------------------------------------------


def test_default_config_tmp_size_is_unset():
    assert Config().tmp_size_gib is None


def test_tmp_size_loads_from_config_json():
    config = load_config(raw_json='{"tmp_size_gib": 8}')
    assert config.tmp_size_gib == 8


@pytest.mark.parametrize(
    "value, message",
    [
        (0, "1 to 1024"),
        (1025, "1 to 1024"),
        (-1, "1 to 1024"),
        ("8", "integer"),
        (True, "integer"),
    ],
)
def test_invalid_tmp_size_is_rejected(value, message):
    with pytest.raises(ConfigError, match=message):
        validate_config(Config(tmp_size_gib=value))
