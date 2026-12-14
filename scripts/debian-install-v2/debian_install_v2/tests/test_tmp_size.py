"""The /tmp tmpfs ceiling: config key, derived default, drop-in, live apply.

Debian's stock `tmp.mount` shipped `Options=...,size=50%,...`, i.e. a tmpfs
sized to half of RAM. On an 8 GB host that is ~3.9 GiB, and a real fill once
left 0 bytes free so every `docker exec` failed with a misleading "cockpit
container is not running". This installer now sets an explicit size instead of
inheriting that default (operator decision, docs/DESIGN-GUIDE.md "The /tmp
tmpfs ceiling"): unset means half the effective swap total, an explicit
`tmp_size_gib` wins, and the drop-in must restate the stock options because a
systemd `Options=` assignment replaces the whole list. This test surface also
pins mountinfo as the mount-existence fact and findmnt only as the OPTIONS
reader, so a failure from one cannot masquerade as a fact from the other.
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
    TMP_MOUNT_DROPIN_PATH,
    TMP_MOUNT_STOCK_OPTIONS_WITHOUT_SIZE,
    render_tmp_mount_dropin,
)

DROPIN_PATH = TMP_MOUNT_DROPIN_PATH
MOUNTINFO_PATH = "/proc/self/mountinfo"


class _RecordingActions(HostActions):
    """A fake boundary: records writes and answers mount facts deterministically.

    The production ``_validate`` still runs on every argv, so a test that
    exercises the installer also proves the remount and findmnt OPTIONS invocations
    remain allowlisted.
    """

    def __init__(
        self,
        *,
        tmp_fstype="tmpfs",
        tmp_is_mount=True,
        tmp_mount_error: str | None = None,
        tmp_mountinfo: str | None = None,
        tmp_mountinfo_error: str | None = None,
        tmp_options: str | None = None,
        tmp_options_stderr: str = "",
        dropin_paths: list[str] | None = None,
        dropin_contents: dict[str, str | bytes] | None = None,
        systemctl_show_output: str | None = None,
        systemctl_show_error: str | None = None,
        load_state: str = "loaded",
        dry_run=False,
    ):
        super().__init__(dry_run=dry_run)
        self.files: dict[str, str] = {}
        self.tmp_fstype = tmp_fstype
        self.tmp_is_mount = tmp_is_mount
        self.tmp_mount_error = tmp_mount_error
        self.tmp_mountinfo = tmp_mountinfo
        self.tmp_mountinfo_error = tmp_mountinfo_error
        self.tmp_options = tmp_options
        self.tmp_options_stderr = tmp_options_stderr
        self.dropin_paths = (
            [DROPIN_PATH] if dropin_paths is None else list(dropin_paths)
        )
        self.dropin_contents = dict(dropin_contents or {})
        self.systemctl_show_output = systemctl_show_output
        self.systemctl_show_error = systemctl_show_error
        self.load_state = load_state
        self.remount_error: str | None = None
        self.remounts: list[tuple[str, ...]] = []
        self.options_reads: list[tuple[str, ...]] = []
        self.options_merge_stderr: list[bool] = []
        self.systemctl_shows: list[tuple[str, ...]] = []
        self.file_reads: list[str] = []

    def run(
        self,
        argv,
        description="",
        dangerous=False,
        input=None,
        timeout=None,
        merge_stderr=True,
    ):
        self._validate(list(argv))
        key = tuple(argv)
        self.planned.append(PlannedAction(key, description or " ".join(argv), dangerous))
        if argv[0] == "/usr/bin/systemctl" and argv[1:2] == ["show"]:
            self.systemctl_shows.append(key)
            if self.systemctl_show_error:
                raise ActionError(self.systemctl_show_error)
            if self.systemctl_show_output is not None:
                return self.systemctl_show_output
            return (
                f"DropInPaths={' '.join(self.dropin_paths)}\n"
                "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
                f"LoadState={self.load_state}\n"
            )
        if argv[0] == "/usr/bin/findmnt" and argv[-1] == "/tmp":
            field = argv[argv.index("-o") + 1]
            if field == "OPTIONS":
                self.options_reads.append(key)
                self.options_merge_stderr.append(merge_stderr)
                diagnostic = (
                    f"{self.tmp_options_stderr}\n"
                    if merge_stderr and self.tmp_options_stderr
                    else ""
                )
                return f"{diagnostic}{self.tmp_options or ''}\n"
            if not self.tmp_is_mount:
                raise ActionError("action failed (1): read the /tmp filesystem type\n")
            if self.tmp_mount_error:
                raise ActionError(self.tmp_mount_error)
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

    def read_file(self, path: str) -> str:
        self.file_reads.append(path)
        if path == MOUNTINFO_PATH:
            if self.tmp_mountinfo_error:
                raise OSError(self.tmp_mountinfo_error)
            if self.tmp_mountinfo is not None:
                return self.tmp_mountinfo
            if not self.tmp_is_mount:
                return "36 29 0:36 / / rw,relatime - overlay overlay rw\n"
            return (
                f"36 29 0:36 / /tmp rw,nosuid,nodev - {self.tmp_fstype} "
                "tmpfs rw\n"
            )
        content = self.dropin_contents.get(path, "[Mount]\n")
        if isinstance(content, bytes):
            return content.decode("utf-8")
        return content


class _RecordingState:
    """A step recorder that ignores ``dry_run`` so a dry-run's step is visible."""

    def __init__(self) -> None:
        self.steps: dict[str, dict[str, str]] = {}

    def load(self):
        return {"steps": dict(self.steps)}

    def mark_step(self, name: str, status: str, detail: str = "") -> None:
        self.steps[name] = {"status": status, "detail": detail}


def _installer(
    tmp_path, *, actions=None, memory_total_gib: int = 16, **overrides
) -> Installer:
    config = Config(
        state_dir=str(tmp_path / "state"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="",
        telegram_chat_id="",
        credential_mode="systemd",
        **overrides,
    )
    installer = Installer(config, actions or _RecordingActions(), inspect_host=False)
    installer._memory_total_bytes = lambda: memory_total_gib * GIB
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


def test_derived_ceiling_is_clamped_to_the_documented_maximum(tmp_path):
    """A 10240 GiB swap total derives 5120 GiB, which the shared 1024 GiB bound must clamp."""
    actions = _RecordingActions()
    installer = _installer(
        tmp_path, actions=actions, swap_disk_total_gb=10240
    )
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(1024)
    step = installer.state.load()["steps"]["tmp_size"]
    assert "derived 5120 GiB from swap" in step["detail"]
    assert "clamped to the documented 1024 GiB ceiling" in step["detail"]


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


def test_live_size_match_requires_exactly_one_size_member():
    """Two observed size members are ambiguous and cannot verify the one requested ceiling."""
    assert not Installer._tmp_live_size_matches("rw,size=8G,size=8G", 8)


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
    assert actions.systemctl_shows == [
        (
            "/usr/bin/systemctl",
            "show",
            "tmp.mount",
            "-p",
            "DropInPaths",
            "-p",
            "FragmentPath",
            "-p",
            "LoadState",
        )
    ]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert "8 GiB" in step["detail"]
    assert "systemctl reported 1 loaded tmp.mount drop-in" in step["detail"]
    assert "none but ours assigns Options=" in step["detail"]
    assert DROPIN_PATH not in actions.file_reads


def test_configure_uses_mountinfo_when_findmnt_existence_read_fails(tmp_path):
    """A findmnt exit-1 empty response cannot turn a mountinfo-confirmed /tmp into a skip."""
    mountinfo = "36 29 0:36 / /tmp rw,nosuid,nodev - tmpfs tmpfs rw\n"
    actions = _RecordingActions(
        tmp_fstype="overlay",
        tmp_mountinfo=mountinfo,
        tmp_mount_error="action failed (1): read the /tmp filesystem type\n",
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert DROPIN_PATH in actions.files
    assert actions.remounts == [("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert MOUNTINFO_PATH in actions.file_reads


def test_configure_skips_when_mountinfo_has_no_tmp_mount(tmp_path):
    """No exact /tmp row in mountinfo is positive evidence that there is no mount to cap.

    The mount-existence decision must come from mountinfo. The pre-mountinfo
    implementation consulted findmnt for this fact and would pass a test that
    checked only the final skipped status.
    """
    actions = _RecordingActions(tmp_is_mount=False)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert DROPIN_PATH in actions.files
    assert actions.remounts == []
    assert MOUNTINFO_PATH in actions.file_reads
    assert not any(action.argv[0] == "/usr/bin/findmnt" for action in actions.planned)
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "skipped"
    assert "no /tmp mount" in step["detail"]


def test_configure_warns_when_mountinfo_is_unreadable(tmp_path):
    """An unreadable mount table cannot certify that /tmp is unmounted."""
    actions = _RecordingActions(tmp_mountinfo_error="permission denied")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "cannot read /proc/self/mountinfo" in step["detail"]
    assert "permission denied" in step["detail"]


def test_configure_warns_when_mountinfo_is_empty(tmp_path):
    """An empty mount table is malformed host state, not evidence that /tmp has no mount."""
    actions = _RecordingActions(tmp_mountinfo="\n")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "/proc/self/mountinfo is empty" in step["detail"]


def test_configure_warns_when_mountinfo_has_a_malformed_tmp_row(tmp_path):
    """A malformed non-empty /tmp row is indeterminate, so it must become a warned step not an exception."""
    row = "36 29 0:36 / /tmp rw,nosuid,nodev - tmpfs\n"
    actions = _RecordingActions(tmp_mountinfo=row)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "malformed mountinfo /tmp row" in step["detail"]
    assert row.strip() in step["detail"]


def test_configure_warns_when_another_mountinfo_row_is_malformed(tmp_path):
    """A malformed non-/tmp row makes the whole table indeterminate, never a positive skip."""
    row = "36 29 0:36 /var/lib/docker rw,relatime - overlay overlay rw"
    actions = _RecordingActions(tmp_mountinfo=row)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.remounts == []
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "malformed mountinfo row" in step["detail"]
    assert row in step["detail"]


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
    assert "does not establish exactly one size=8G member" in step["detail"]


def test_configure_ignores_separate_findmnt_stderr_on_a_valid_readback(tmp_path):
    """A successful probe's diagnostics are not OPTIONS rows and cannot invalidate the value."""
    actions = _RecordingActions(
        tmp_options="rw,nosuid,nodev,size=8388608k",
        tmp_options_stderr="LIBMOUNT_DEBUG: diagnostic only",
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert actions.options_merge_stderr == [False]
    assert "LIBMOUNT_DEBUG" not in step["detail"]


def test_configure_warns_when_findmnt_returns_only_separate_stderr(tmp_path):
    """An exit-zero probe with an empty stdout and a diagnostic on stderr is not a size."""
    actions = _RecordingActions(
        tmp_options="",
        tmp_options_stderr="LIBMOUNT_DEBUG: diagnostic only",
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "OPTIONS read-back ''" in step["detail"]
    assert actions.options_merge_stderr == [False]
    assert "LIBMOUNT_DEBUG" not in step["detail"]


def test_configure_still_warns_on_a_real_failed_readback_with_stderr(tmp_path):
    """Separating diagnostics must not turn a genuinely wrong OPTIONS value into success."""
    actions = _RecordingActions(
        tmp_options="rw,relatime,size=50%",
        tmp_options_stderr="LIBMOUNT_DEBUG: diagnostic only",
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "size=50%" in step["detail"]
    assert actions.options_merge_stderr == [False]


def test_configure_warns_when_live_options_readback_has_multiple_lines(tmp_path):
    """A well-formed size on one line cannot verify a read-back with extra malformed rows."""
    actions = _RecordingActions(tmp_options="rw,size=8G,\nnot-a-row")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "rw,size=8G,\\nnot-a-row" in step["detail"]
    assert "does not establish exactly one size=8G member" in step["detail"]


def test_configure_warns_when_a_later_run_dropin_assigns_options(tmp_path):
    """Every manager-loaded type-wide and control-path Options= assignment is inspected."""
    control = "/etc/systemd/system.control/tmp.mount.d/99-site.conf"
    type_wide = "/etc/systemd/system/mount.d/99-global.conf"
    actions = _RecordingActions(
        dropin_paths=[DROPIN_PATH, control, type_wide],
        dropin_contents={
            control: "[Mount]\nOptions=size=99G\n",
            type_wide: "[Mount]\nOptions=size=50%\n",
        },
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(8)
    assert actions.remounts == [("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert actions.systemctl_shows == [
        (
            "/usr/bin/systemctl",
            "show",
            "tmp.mount",
            "-p",
            "DropInPaths",
            "-p",
            "FragmentPath",
            "-p",
            "LoadState",
        )
    ]
    assert control in actions.file_reads
    assert type_wide in actions.file_reads
    assert control in step["detail"]
    assert type_wide in step["detail"]
    assert "assigns Options=" in step["detail"]


def test_configure_warns_when_a_manager_loaded_vendor_dropin_assigns_options(tmp_path):
    """The manager's loaded-path list reaches vendor drop-ins outside the write directory."""
    path = "/usr/lib/systemd/system/tmp.mount.d/99-vendor-tmp-size.conf"
    actions = _RecordingActions(
        dropin_paths=[DROPIN_PATH, path],
        dropin_contents={path: "[Mount]\nOptions=size=50%\n"},
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert path in step["detail"]
    assert "assigns Options=" in step["detail"]


def test_configure_inspects_only_the_shadowing_manager_reported_dropin(tmp_path):
    """A higher-precedence basename shadows its lower copy; the manager reports which one loaded."""
    shadowing = "/etc/systemd/system/tmp.mount.d/99-shadowed.conf"
    shadowed = "/run/systemd/system/tmp.mount.d/99-shadowed.conf"
    actions = _RecordingActions(
        dropin_paths=[DROPIN_PATH, shadowing],
        dropin_contents={
            shadowing: "[Mount]\n# no Options assignment\n",
            shadowed: "[Mount]\nOptions=size=50%\n",
        },
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert actions.systemctl_shows == [
        (
            "/usr/bin/systemctl",
            "show",
            "tmp.mount",
            "-p",
            "DropInPaths",
            "-p",
            "FragmentPath",
            "-p",
            "LoadState",
        )
    ]
    assert shadowing in actions.file_reads
    assert shadowed not in actions.file_reads
    assert shadowed not in step["detail"]


def test_configure_warns_when_a_later_conf_is_not_valid_utf8(tmp_path):
    """An undecodable manager-loaded drop-in cannot be inspected, so an override cannot be ruled out."""
    path = "/etc/systemd/system/tmp.mount.d/99-site-tmp-size.conf"
    actions = _RecordingActions(
        dropin_paths=[DROPIN_PATH, path],
        dropin_contents={path: b"\xff[Mount]\nOptions=size=99G\n"},
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert path in step["detail"]
    assert "could not be read" in step["detail"]
    assert "an Options= override cannot be ruled out" in step["detail"]


def test_configure_succeeds_when_all_manager_reported_foreign_dropins_have_no_options(
    tmp_path,
):
    """Loaded files without Options= do not contradict what our own loaded drop-in assigns."""
    other = "/etc/systemd/system/mount.d/50-description-only.conf"
    actions = _RecordingActions(
        dropin_paths=[DROPIN_PATH, other],
        dropin_contents={other: "[Mount]\n# no Options assignment\n"},
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert other in actions.file_reads
    assert "systemctl reported 2 loaded tmp.mount drop-ins" in step["detail"]


def test_configure_fails_closed_when_manager_omits_our_written_dropin(tmp_path):
    """A manager list that does not include our path cannot certify that our file governs."""
    other = "/etc/systemd/system/mount.d/50-description-only.conf"
    actions = _RecordingActions(
        dropin_paths=[other],
        dropin_contents={other: "[Mount]\n# no Options assignment\n"},
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert f"did not report our drop-in {DROPIN_PATH}" in step["detail"]
    assert "effective drop-in set could not be established" in step["detail"]


def test_configure_fails_closed_when_manager_show_fails(tmp_path):
    """A failed manager query cannot certify the loaded set even when the live remount works."""
    actions = _RecordingActions(systemctl_show_error="manager unavailable")
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "could not establish tmp.mount's effective drop-in set" in step["detail"]
    assert "manager unavailable" in step["detail"]
    assert "an Options= override cannot be ruled out" in step["detail"]


@pytest.mark.parametrize(
    ("systemctl_show_output", "expected_warning"),
    [
        pytest.param(
            f"DropInPaths={DROPIN_PATH}\n"
            "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
            "LoadState=loaded\n"
            "this-is-not-a-property\n",
            "['this-is-not-a-property']",
            id="malformed-property-line",
        ),
        pytest.param(
            f"DropInPaths={DROPIN_PATH}\n"
            "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
            "LoadState=loaded\n"
            "DropInPaths=/run/systemd/system/tmp.mount.d/99-duplicate.conf\n",
            "['DropInPaths=/run/systemd/system/tmp.mount.d/99-duplicate.conf']",
            id="duplicate-required-property",
        ),
        pytest.param(
            "DropInPaths=relative-dropin.conf\n"
            "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
            "LoadState=loaded\n",
            "returned a non-absolute tmp.mount DropInPaths entry: "
            "'relative-dropin.conf'",
            id="non-absolute-dropin-path",
        ),
        pytest.param(
            f"DropInPaths={DROPIN_PATH}\n"
            "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
            "LoadState=error\n",
            "LoadState=error; the effective drop-in set could not be established",
            id="unexpected-load-state",
        ),
    ],
)
def test_configure_fails_closed_on_bad_manager_property_evidence(
    tmp_path, systemctl_show_output, expected_warning
):
    """Malformed manager facts cannot certify tmp.mount's effective drop-in set."""
    actions = _RecordingActions(systemctl_show_output=systemctl_show_output)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert expected_warning in step["detail"]


def test_configure_fails_closed_without_a_usable_dropin_paths_property(tmp_path):
    """An omitted DropInPaths property is unknown manager state, never an empty verified set."""
    actions = _RecordingActions(
        systemctl_show_output=(
            "FragmentPath=/usr/lib/systemd/system/tmp.mount\n"
            "LoadState=loaded\n"
        )
    )
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "omitted tmp.mount properties DropInPaths" in step["detail"]
    assert "effective drop-in set could not be established" in step["detail"]


def test_configure_fails_closed_on_an_empty_dropin_paths_property(tmp_path):
    """The property is present but empty after our write, so it cannot identify a governing set."""
    actions = _RecordingActions(dropin_paths=[])
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "returned no usable tmp.mount DropInPaths" in step["detail"]
    assert "an Options= override cannot be ruled out" in step["detail"]


@pytest.mark.parametrize("load_state", ["masked", "not-found"])
def test_configure_reports_an_unloaded_tmp_mount_honestly(tmp_path, load_state):
    """A masked or absent unit is not governed by the drop-in, even if its path was written."""
    actions = _RecordingActions(load_state=load_state)
    installer = _installer(tmp_path, actions=actions, swap_disk_total_gb=16)
    installer._configure_tmp_size()
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert actions.remounts == [
        ("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")
    ]
    assert f"LoadState={load_state}" in step["detail"]
    assert "the written drop-in does not govern this unit" in step["detail"]


def test_configure_caps_the_live_remount_at_host_ram(tmp_path):
    """With swap disabled during stage two, a swap-derived drop-in larger than RAM needs a RAM live cap."""
    actions = _RecordingActions()
    installer = _installer(
        tmp_path,
        actions=actions,
        swap_disk_total_gb=32,
        memory_total_gib=8,
    )
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(16)
    assert actions.remounts == [("/usr/bin/mount", "-o", "remount,size=8G", "/tmp")]
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "success"
    assert "the drop-in is 16 GiB" in step["detail"]
    assert "the live remount is capped to 8 GiB" in step["detail"]
    assert "because swap is not active yet during stage two" in step["detail"]


def test_configure_refuses_a_sub_one_gib_live_remount_never_size_zero(tmp_path):
    """A below-1-GiB host has no positive whole-GiB cap; size=0G would remove the tmpfs limit."""
    actions = _RecordingActions()
    installer = _installer(
        tmp_path,
        actions=actions,
        tmp_size_gib=4,
        memory_total_gib=0,
    )
    installer._memory_total_bytes = lambda: 500 * 1024**2
    installer._configure_tmp_size()
    assert actions.files[DROPIN_PATH] == render_tmp_mount_dropin(4)
    assert actions.remounts == []
    assert not any("size=0G" in action.argv for action in actions.planned)
    step = installer.state.load()["steps"]["tmp_size"]
    assert step["status"] == "warned"
    assert "below 1 GiB" in step["detail"]
    assert "size=0G" in step["detail"]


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
