"""VM console typing and recorder behavior without QEMU, Docker, or real time."""

from __future__ import annotations

import json
import os
import re
import signal
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops

from vm_lab import console as vm_lab_console
from vm_lab import core as vm_lab


class FakeClock:
    def __init__(self, now: float = 100.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def record_args(out: Path, **overrides):
    values = {
        "out": str(out),
        "name": "deb1",
        "state_dir": "state",
        "stop_guest_on_exit": False,
        "interval": 3.0,
        "diff_threshold": 0.00002,
        "cursor_w": 24,
        "cursor_h": 40,
        "cap": 2000,
        "max_runtime": 14400.0,
        "qmp_timeout": 30.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def blank(size=(100, 100)) -> Image.Image:
    return Image.new("RGB", size, "black")


def changed(size=(100, 100), pixels=1) -> Image.Image:
    image = blank(size)
    for index in range(pixels):
        image.putpixel((index % size[0], index // size[0]), (255, 255, 255))
    return image


def run_record(
    tmp_path: Path,
    screens,
    *,
    clock=None,
    stop=None,
    qmp_call=None,
    args=None,
):
    clock = clock or FakeClock()
    state_dir = tmp_path / "state"
    state_dir.mkdir(exist_ok=True)
    out = tmp_path / "capture"
    args = args or record_args(out)

    def next_screen():
        item = next(screens)
        if isinstance(item, BaseException):
            # An injected screen source owns no screendump file. Removal of the
            # recorder's own file is tested through the production screendump path.
            raise item
        return item

    rc = vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=qmp_call or (lambda *_a, **_k: {}),
        stop_guest=stop,
        clock=clock,
        sleep=clock.sleep,
        next_screen=next_screen,
        image_module=Image,
        image_chops=ImageChops,
    )
    return rc, out, state_dir


def done_reason(out: Path) -> str:
    return (out / "DONE").read_text().strip()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("abcXYZ", [["a"], ["b"], ["c"], ["shift", "x"], ["shift", "y"], ["shift", "z"]]),
        ("09", [["0"], ["9"]]),
        ("\n\t", [["ret"], ["tab"]]),
    ],
)
def test_text_mapping_preserves_letters_capitals_digits_newline_and_tab(text, expected):
    assert vm_lab_console.text_to_keys(text) == expected


def test_text_mapping_covers_each_base_and_shifted_punctuation_group():
    assert vm_lab_console.text_to_keys(" !@#$%^&*()") == [
        ["spc"],
        ["shift", "1"],
        ["shift", "2"],
        ["shift", "3"],
        ["shift", "4"],
        ["shift", "5"],
        ["shift", "6"],
        ["shift", "7"],
        ["shift", "8"],
        ["shift", "9"],
        ["shift", "0"],
    ]
    assert vm_lab_console.text_to_keys("-=.,/;'[]\\`") == [
        ["minus"],
        ["equal"],
        ["dot"],
        ["comma"],
        ["slash"],
        ["semicolon"],
        ["apostrophe"],
        ["bracket_left"],
        ["bracket_right"],
        ["backslash"],
        ["grave_accent"],
    ]
    assert vm_lab_console.text_to_keys('_+:"><{}|~?') == [
        ["shift", "minus"],
        ["shift", "equal"],
        ["shift", "semicolon"],
        ["shift", "apostrophe"],
        ["shift", "dot"],
        ["shift", "comma"],
        ["shift", "bracket_left"],
        ["shift", "bracket_right"],
        ["shift", "backslash"],
        ["shift", "grave_accent"],
        ["shift", "slash"],
    ]


@pytest.mark.parametrize("text", ["é", "£", "\r", "\x00"])
def test_unmappable_text_is_rejected_before_any_send(text):
    calls = []

    def qmp_call(*args):
        calls.append(args)

    with pytest.raises(vm_lab_console.ConsoleError, match=re.escape(repr(text[0]))):
        vm_lab_console.send_text(
            Path("/state/qmp.sock"),
            "ok" + text,
            qmp_call=qmp_call,
            timeout=3,
            sleep=lambda _seconds: None,
        )
    assert calls == []


def test_console_type_refuses_a_container_without_the_profile_labels(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        vm_lab,
        "docker_inspect",
        lambda _name: {"Config": {"Labels": {}}, "State": {"Running": True}},
    )
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *args: calls.append(args))
    with pytest.raises(vm_lab.RunnerError, match="not a managed vm-lab TCG VM"):
        vm_lab.cmd_console_type(
            vm_lab.GENERIC_PROFILE,
            SimpleNamespace(name="deb1", state_dir=str(tmp_path), text="abc", text_file=None),
        )
    assert calls == []


def test_console_type_validates_the_whole_text_before_opening_qmp(monkeypatch, tmp_path):
    calls = []
    labels = {
        vm_lab.GENERIC_PROFILE.vm_label: vm_lab.GENERIC_PROFILE.label_value,
        vm_lab.GENERIC_PROFILE.state_label: vm_lab.initialize_state_identity(
            tmp_path, allow_existing_state=True
        ),
    }
    monkeypatch.setattr(
        vm_lab,
        "docker_inspect",
        lambda _name: {"Config": {"Labels": labels}, "State": {"Running": True}},
    )
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *args: calls.append(args))
    monkeypatch.setattr(vm_lab_console.time, "sleep", lambda _seconds: None)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path), text="abcé", text_file=None)
    assert vm_lab.main(vm_lab.GENERIC_PROFILE, ["console", "type", "--name", "deb1", "--state-dir", str(tmp_path), "--text", "abcé"]) == 1
    with pytest.raises(vm_lab.RunnerError, match="unmappable character"):
        vm_lab.cmd_console_type(vm_lab.GENERIC_PROFILE, args)
    assert calls == []


def test_console_type_sends_one_short_qmp_call_per_character(monkeypatch, tmp_path):
    calls = []
    labels = {
        vm_lab.GENERIC_PROFILE.vm_label: vm_lab.GENERIC_PROFILE.label_value,
        vm_lab.GENERIC_PROFILE.state_label: vm_lab.initialize_state_identity(
            tmp_path, allow_existing_state=True
        ),
    }
    monkeypatch.setattr(
        vm_lab,
        "docker_inspect",
        lambda _name: {"Config": {"Labels": labels}, "State": {"Running": True}},
    )
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *args: calls.append(args) or {})
    monkeypatch.setattr(vm_lab_console.time, "sleep", lambda _seconds: None)
    args = SimpleNamespace(name="deb1", state_dir=str(tmp_path), text="aB", text_file=None)
    assert vm_lab.cmd_console_type(vm_lab.GENERIC_PROFILE, args) == 0
    assert [call[1] for call in calls] == ["send-key", "send-key"]
    assert calls[0][2]["keys"] == [{"type": "qcode", "data": "a"}]
    assert calls[1][2]["keys"] == [
        {"type": "qcode", "data": "shift"},
        {"type": "qcode", "data": "b"},
    ]


def test_console_type_text_file_strips_exactly_one_trailing_newline(
    monkeypatch, tmp_path, capsys
):
    calls = []
    labels = {
        vm_lab.GENERIC_PROFILE.vm_label: vm_lab.GENERIC_PROFILE.label_value,
        vm_lab.GENERIC_PROFILE.state_label: vm_lab.initialize_state_identity(
            tmp_path, allow_existing_state=True
        ),
    }
    monkeypatch.setattr(
        vm_lab,
        "docker_inspect",
        lambda _name: {"Config": {"Labels": labels}, "State": {"Running": True}},
    )
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *args: calls.append(args) or {})
    monkeypatch.setattr(vm_lab_console.time, "sleep", lambda _seconds: None)
    text_file = tmp_path / "text.txt"
    text_file.write_text("ab\n\n")
    args = vm_lab.build_parser(vm_lab.GENERIC_PROFILE).parse_args([
        "console", "type",
        "--name", "deb1",
        "--state-dir", str(tmp_path),
        "--text-file", str(text_file),
    ])
    assert vm_lab.cmd_console_type(vm_lab.GENERIC_PROFILE, args) == 0
    assert [call[2]["keys"][0]["data"] for call in calls] == ["a", "b", "ret"]
    parser = vm_lab.build_parser(vm_lab.GENERIC_PROFILE)
    for verb in ("type", "ctl"):
        with pytest.raises(SystemExit) as exit_info:
            parser.parse_args(["console", verb, "-h"])
        assert exit_info.value.code == 0
        # argparse wraps help text; compare with the line breaks collapsed.
        help_text = " ".join(capsys.readouterr().out.split())
        assert "exactly one trailing newline is stripped" in help_text


def test_console_type_requires_exactly_one_of_text_and_text_file(tmp_path):
    parser = vm_lab.build_parser(vm_lab.GENERIC_PROFILE)
    base = ["console", "type", "--name", "deb1", "--state-dir", str(tmp_path)]
    for options in ([], ["--text", "abc", "--text-file", str(tmp_path / "text.txt")]):
        with pytest.raises(SystemExit) as exit_info:
            parser.parse_args([*base, *options])
        assert exit_info.value.code == 2


@pytest.mark.parametrize(
    ("pixels", "expected_frames"),
    [(99, 1), (100, 2), (101, 2)],
)
def test_keep_rule_at_under_at_and_over_threshold(tmp_path, pixels, expected_frames):
    args = record_args(
        tmp_path / "capture",
        diff_threshold=0.01,
        cap=2,
        max_runtime=0.015,
        interval=0.01,
        cursor_w=1,
        cursor_h=1,
    )
    screens = iter([blank(), changed(pixels=pixels), blank()])
    rc, out, _state = run_record(tmp_path, screens, args=args)
    assert rc == 0
    assert len(list((out / "frames").glob("*.png"))) == expected_frames


@pytest.mark.parametrize(
    ("luma", "changed"),
    [(47, False), (48, False), (49, True)],
)
def test_luma_boundary_keeps_only_differences_above_48(luma, changed):
    old = Image.new("RGB", (10, 10), (0, 0, 0))
    new = Image.new("RGB", (10, 10), (0, 0, 0))
    new.putpixel((0, 0), (luma, luma, luma))
    fraction, small = vm_lab_console.diff_stats(old, new, (24, 40), ImageChops)
    if changed:
        assert fraction == 0.01
        assert small is True
    else:
        assert (fraction, small) == (0.0, False)


def test_a_frame_size_change_is_kept(tmp_path):
    args = record_args(tmp_path / "capture", cap=2, max_runtime=100)
    rc, out, _state = run_record(
        tmp_path,
        iter([blank((20, 20)), changed((30, 30), pixels=1)]),
        args=args,
    )
    assert rc == 0
    assert done_reason(out) == "cap"
    files = sorted((out / "frames").glob("*.png"))
    assert [Image.open(path).size for path in files] == [(20, 20), (30, 30)]


def test_both_cursor_phases_are_learned_then_suppressed_and_a_new_small_change_is_kept(tmp_path):
    base = blank()
    phase_on = blank()
    phase_on.paste((255, 255, 255), (10, 10, 15, 15))
    genuine = blank()
    genuine.paste((255, 255, 255), (20, 20, 30, 30))
    args = record_args(
        tmp_path / "capture",
        diff_threshold=0.0002,
        cursor_w=20,
        cursor_h=20,
        cap=2,
    )
    genuine_two = blank()
    genuine_two.paste((255, 255, 255), (30, 30, 40, 40))
    screens = iter([base, phase_on, base, phase_on, genuine, genuine_two])
    rc, out, _state = run_record(tmp_path, screens, args=args)
    assert rc == 0
    files = sorted((out / "frames").glob("*.png"))
    assert [path.name for path in files] == ["0001_0s.png", "0002_15s.png"]
    kept = Image.open(files[1]).convert("RGB")
    assert kept.getpixel((25, 25)) == (255, 255, 255)


def test_a_small_change_that_persists_is_kept_once_as_the_old_rule_does(tmp_path):
    base = blank()
    small = blank()
    small.paste((255, 255, 255), (10, 10, 12, 12))
    args = record_args(
        tmp_path / "capture",
        diff_threshold=0.0002,
        cursor_w=10,
        cursor_h=10,
        cap=2,
        max_runtime=100,
    )
    rc, out, _state = run_record(tmp_path, iter([base, small, small]), args=args)
    assert rc == 0
    assert done_reason(out) == "cap"
    files = sorted((out / "frames").glob("*.png"))
    assert len(files) == 2
    assert Image.open(files[-1]).convert("RGB").getpixel((10, 10)) == (255, 255, 255)


def test_a_change_below_the_threshold_is_never_kept_however_long_it_persists(tmp_path):
    # Old rule: every poll is compared with the LAST KEPT frame, never with the
    # previous poll, and a frame needs fraction >= threshold to be considered.
    # A persistent change under the threshold therefore adds nothing.
    base = blank()
    faint = blank()
    faint.putpixel((5, 5), (255, 255, 255))  # 1 of 10000 pixels = 0.0001
    args = record_args(
        tmp_path / "capture",
        diff_threshold=0.0002,
        cursor_w=10,
        cursor_h=10,
        interval=1,
        max_runtime=5.5,
    )
    rc, out, _state = run_record(
        tmp_path,
        iter([base, faint, faint, faint, faint, faint, faint]),
        args=args,
    )
    assert rc == 0
    assert done_reason(out) == "max-runtime"
    assert [path.name for path in (out / "frames").glob("*.png")] == ["0001_0s.png"]


def test_resume_continues_numbering_uses_original_clock_and_compares_last_frame(tmp_path):
    clock = FakeClock(100)
    args = record_args(tmp_path / "capture", cap=1)
    rc, out, state_dir = run_record(tmp_path, iter([blank()]), clock=clock, args=args)
    assert rc == 0
    first = json.loads((out / "manifest.jsonl").read_text())
    assert first["file"] == "0001_0s.png"
    assert json.loads((out / "state.json").read_text())["t0_epoch"] == 100

    clock.now = 110
    args = record_args(out, cap=1, max_runtime=1000)

    def equal_frame_then_queue_quit():
        (out / "inbox").mkdir(exist_ok=True)
        (out / "inbox" / "resume-quit.json").write_text('{"quit": true}')
        return blank()

    rc = vm_lab_console.cmd_console_record(
        args,
        tmp_path / "state",
        qmp_call=lambda *_args, **_kwargs: {},
        stop_guest=None,
        clock=clock,
        sleep=clock.sleep,
        next_screen=equal_frame_then_queue_quit,
        image_module=Image,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert len((out / "manifest.jsonl").read_text().splitlines()) == 1
    assert done_reason(out) == "quit-command"

    clock.now = 120
    args = record_args(out, max_runtime=1000, cap=1)
    rc, _out, _state = run_record(tmp_path, iter([changed(pixels=100)]), clock=clock, args=args)
    assert rc == 0
    resumed = json.loads((out / "manifest.jsonl").read_text().splitlines()[-1])
    assert (resumed["sequence"], resumed["file"]) == (2, "0002_20s.png")
    assert done_reason(out) == "cap"


def test_resume_without_state_json_uses_the_documented_legacy_clock_fallback(tmp_path):
    out = tmp_path / "capture"
    frames = out / "frames"
    frames.mkdir(parents=True)
    Image.new("RGB", (100, 100), "black").save(frames / "0007_10s.png")
    (out / "manifest.jsonl").write_text(
        json.dumps({
            "sequence": 7, "elapsed_s": 10, "file": "0007_10s.png",
            "sha256": "x", "width": 100, "height": 100,
            "fraction_of_pixels_changed": 1.0, "keys_before": [],
        }) + "\n"
    )
    clock = FakeClock(1000)
    args = record_args(out, interval=3.0, cap=1)
    rc, _out, _state = run_record(tmp_path, iter([changed(pixels=100)]), clock=clock, args=args)
    assert rc == 0
    resumed = json.loads((out / "manifest.jsonl").read_text().splitlines()[-1])
    assert resumed["file"] == "0008_13s.png"


def test_done_is_written_for_cap_and_the_temporary_screendump_is_removed(tmp_path):
    rc, out, state_dir = run_record(tmp_path, iter([blank()]), args=record_args(tmp_path / "capture", cap=1))
    assert rc == 0
    assert done_reason(out) == "cap"
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_done_is_written_for_quit_and_gtemp_is_absent(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"quit": true}')
    rc, out, state_dir = run_record(tmp_path, iter([blank()]), args=record_args(out))
    assert rc == 0
    assert done_reason(out) == "quit-command"
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_done_is_written_for_max_runtime(tmp_path):
    clock = FakeClock()
    rc, out, state_dir = run_record(
        tmp_path,
        iter([blank(), blank(), blank()]),
        clock=clock,
        args=record_args(tmp_path / "capture", max_runtime=0.5, cap=10),
    )
    assert rc == 0
    assert done_reason(out) == "max-runtime"
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_done_is_written_for_an_injected_error_and_gtemp_is_removed(tmp_path, capsys):
    rc, out, state_dir = run_record(
        tmp_path,
        iter([RuntimeError("screen source failed")]),
        args=record_args(tmp_path / "capture"),
    )
    assert rc == 1
    assert done_reason(out).startswith("error:")
    assert "screen source failed" in done_reason(out)
    assert "RuntimeError(" not in done_reason(out)
    assert "vm-lab: screen source failed" in capsys.readouterr().err
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_qmp_errors_in_queued_key_and_type_commands_are_logged_and_recording_continues(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"keys": [["not-a-qcode"]]}')
    (out / "inbox" / "0002.json").write_text('{"type": "hunter2", "secret": true}')
    stop_calls = []

    def qmp_call(_socket, command, _arguments, _timeout):
        assert command == "send-key"
        raise vm_lab.RunnerError("QMP send-key failed: invalid key")

    def poll_then_queue_quit():
        (out / "inbox" / "0003.json").write_text('{"quit": true}')
        return blank()

    state_dir = tmp_path / "state"
    clock = FakeClock()
    rc = vm_lab_console.cmd_console_record(
        record_args(out, stop_guest_on_exit=True),
        state_dir,
        qmp_call=qmp_call,
        stop_guest=lambda: stop_calls.append("stop"),
        clock=clock,
        sleep=clock.sleep,
        next_screen=poll_then_queue_quit,
        image_module=Image,
        image_chops=ImageChops,
    )
    # Both failures were survived: the recorder polled afterwards and ended on
    # the explicit quit, which never stops the guest.
    assert rc == 0
    assert done_reason(out) == "quit-command"
    assert stop_calls == []
    assert len((out / "manifest.jsonl").read_text().splitlines()) == 1
    entries = [json.loads(line) for line in (out / "keys.jsonl").read_text().splitlines()]
    assert entries == [
        {
            "t": 0.0,
            "sent": {
                "keys": ["not-a-qcode"],
                "result": {"error": "QMP send-key failed: invalid key"},
            },
        },
        {
            "t": 0.0,
            "sent": {
                "type": "TYPE:<7 chars redacted>",
                "result": {"error": "QMP send-key failed: invalid key"},
            },
        },
    ]
    assert "hunter2" not in (out / "keys.jsonl").read_text()


def test_a_command_error_does_not_by_itself_stop_the_guest_or_fail_the_recorder(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"keys": [["ret"]]}')
    stop_calls = []

    def qmp_call(*_args):
        raise OSError("socket vanished")

    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        qmp_call=qmp_call,
        stop=lambda: stop_calls.append("stop"),
        args=record_args(out, cap=1, stop_guest_on_exit=True),
    )
    # The only stop is the one requested by reaching the frame cap.
    assert rc == 0
    assert done_reason(out) == "cap"
    assert stop_calls == ["stop"]
    entry = json.loads((out / "keys.jsonl").read_text())
    assert entry["sent"] == {"keys": ["ret"], "result": {"error": "socket vanished"}}


def test_unmappable_character_in_redacted_file_text_is_not_named_in_keys_jsonl(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    secret = tmp_path / "secret.txt"
    secret.write_text("abé\n")
    (out / "inbox" / "0001.json").write_text(json.dumps({"type_file": str(secret)}))
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        args=record_args(out, cap=1),
    )
    assert rc == 0
    log = (out / "keys.jsonl").read_text()
    assert "é" not in log and "u00e9" not in log
    assert json.loads(log)["sent"] == {
        "type": "TYPE:<3 chars redacted>",
        "result": {"error": "unmappable character in redacted text"},
    }


def test_runner_errors_of_a_script_copy_of_vm_lab_are_tolerated(monkeypatch, tmp_path):
    # A copy of vm_lab.core loaded under another module name (as the launcher once ran as
    # __main__) has its own RunnerError class, not the one of the importable `vm_lab.core`.
    # The recorder must still survive what that copy's qmp_command raises. The copy is
    # named inside the package so its relative imports resolve to the real console module.
    import importlib.util

    path = Path(vm_lab.__file__).resolve()
    spec = importlib.util.spec_from_file_location("vm_lab.core_script_copy", path)
    copy = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "vm_lab.core_script_copy", copy)
    spec.loader.exec_module(copy)
    assert copy.RunnerError is not vm_lab.RunnerError

    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"keys": [["ret"]]}')

    def qmp_call(*_args):
        raise copy.RunnerError("QMP send-key failed: from the script copy")

    rc, out, _state = run_record(
        tmp_path,
        iter([copy.RunnerError("QMP screendump failed: from the script copy"), blank()]),
        qmp_call=qmp_call,
        args=record_args(out, cap=1),
    )
    assert rc == 0
    assert done_reason(out) == "cap"
    assert "from the script copy" in (out / "keys.jsonl").read_text()


def test_screendump_qmp_error_and_unreadable_png_are_skipped(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    out = tmp_path / "capture"
    clock = FakeClock()
    args = record_args(
        out,
        interval=1,
        cap=1,
        max_runtime=100,
    )
    screendumps = 0

    def qmp_call(_socket, command, _arguments, _timeout):
        nonlocal screendumps
        assert command == "screendump"
        screendumps += 1
        temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
        if screendumps == 1:
            raise vm_lab.RunnerError("QMP screendump failed: transient")
        if screendumps == 2:
            temporary.write_bytes(b"not a PNG")
        else:
            blank().save(temporary)
        return {}

    rc = vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=qmp_call,
        stop_guest=None,
        clock=clock,
        sleep=clock.sleep,
    )
    assert rc == 0
    assert done_reason(out) == "cap"
    assert [path.name for path in sorted((out / "frames").glob("*.png"))] == ["0001_2s.png"]
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_ten_consecutive_screen_capture_failures_end_with_exact_reason(tmp_path):
    args = record_args(tmp_path / "capture", interval=1, max_runtime=100)
    screens = iter([
        vm_lab.RunnerError(f"QMP screendump failed: failure {index}")
        for index in range(vm_lab_console.MAX_CONSECUTIVE_SCREEN_CAPTURE_FAILURES)
    ])
    rc, out, state_dir = run_record(tmp_path, screens, args=args)
    assert rc == 1
    assert done_reason(out) == (
        "error: 10 consecutive screen captures failed: "
        "QMP screendump failed: failure 9"
    )
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_a_successful_poll_resets_the_consecutive_failure_counter(tmp_path):
    args = record_args(tmp_path / "capture", interval=1, cap=2, max_runtime=100)
    first_failures = [
        vm_lab.RunnerError(f"QMP screendump failed: first {index}")
        for index in range(9)
    ]
    second_failures = [
        vm_lab.RunnerError(f"QMP screendump failed: second {index}")
        for index in range(9)
    ]
    screens = iter([*first_failures, blank(), *second_failures, changed(pixels=100)])
    rc, out, _state = run_record(tmp_path, screens, args=args)
    assert rc == 0
    assert done_reason(out) == "cap"
    assert len(list((out / "frames").glob("*.png"))) == 2


def test_qmp_json_execution_logs_the_old_return_and_error_result_shapes(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    success = {"execute": "query-status"}
    failure = {"execute": "system_reset", "arguments": {"unused": True}}
    (out / "inbox" / "0001.json").write_text(json.dumps({"qmp": success}))
    (out / "inbox" / "0002.json").write_text(json.dumps({"qmp": failure}))
    calls = []

    def qmp_call(_socket, command, arguments, _timeout):
        calls.append((command, arguments))
        if command == "system_reset":
            raise vm_lab.RunnerError("QMP system_reset failed: not permitted")
        return {"status": "running"}

    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        qmp_call=qmp_call,
        args=record_args(out, cap=1),
    )
    assert rc == 0
    assert calls == [
        ("query-status", {}),
        ("system_reset", {"unused": True}),
    ]
    entries = [json.loads(line) for line in (out / "keys.jsonl").read_text().splitlines()]
    assert entries == [
        {"t": 0.0, "sent": {"qmp": success, "result": {"return": {"status": "running"}}}},
        {
            "t": 0.0,
            "sent": {
                "qmp": failure,
                "result": {"error": "QMP system_reset failed: not permitted"},
            },
        },
    ]


def test_ctl_keys_conversion_and_hold_time_reach_qmp_arguments(tmp_path):
    vm_lab.cmd_console_ctl(
        vm_lab.GENERIC_PROFILE,
        parse_ctl(tmp_path, "--keys", "down,down,ret"),
    )
    vm_lab.cmd_console_ctl(
        vm_lab.GENERIC_PROFILE,
        parse_ctl(tmp_path, "--keys", "shift+a"),
    )
    calls = []

    def qmp_call(_socket, command, arguments, _timeout):
        calls.append((command, arguments))
        return {}

    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        qmp_call=qmp_call,
        args=record_args(tmp_path / "capture", cap=1),
    )
    assert rc == 0
    assert calls == [
        ("send-key", {"keys": [{"type": "qcode", "data": "down"}], "hold-time": 80}),
        ("send-key", {"keys": [{"type": "qcode", "data": "down"}], "hold-time": 80}),
        ("send-key", {"keys": [{"type": "qcode", "data": "ret"}], "hold-time": 80}),
        (
            "send-key",
            {
                "keys": [
                    {"type": "qcode", "data": "shift"},
                    {"type": "qcode", "data": "a"},
                ],
                "hold-time": 80,
            },
        ),
    ]
    entries = [json.loads(line) for line in (out / "keys.jsonl").read_text().splitlines()]
    assert [entry["sent"] for entry in entries] == [
        ["down", "down", "ret"],
        ["shift+a"],
    ]


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
def test_signal_handler_writes_done_cleans_temporary_and_stops_armed_guest(tmp_path, signum):
    calls = []
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    args = record_args(
        tmp_path / "capture",
        stop_guest_on_exit=True,
        max_runtime=100,
    )
    handlers_before = {
        number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGHUP)
    }
    installed_during = {}

    def interrupted_screendump(_socket, _command, _arguments, _timeout):
        installed_during.update(
            {number: signal.getsignal(number) for number in handlers_before}
        )
        (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).write_bytes(b"partial")
        vm_lab_console._recorder_signal_handler(signum, None)

    rc = vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=interrupted_screendump,
        stop_guest=lambda: calls.append("stop"),
        clock=FakeClock(),
        sleep=lambda _seconds: None,
        image_module=Image,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert done_reason(tmp_path / "capture") == f"signal: {signal.Signals(signum).name}"
    assert calls == ["stop"]
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()
    # Both signals were handled for the duration of the run and restored after.
    assert set(installed_during.values()) == {vm_lab_console._recorder_signal_handler}
    assert {n: signal.getsignal(n) for n in handlers_before} == handlers_before


def test_unparseable_inbox_file_is_renamed_bad_and_recording_continues(tmp_path, capsys):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text("{not json")
    (out / "inbox" / "0002.json").write_text("[1, 2]")
    (out / "inbox" / "0003.json").write_text('{"quit": true}')
    rc, out, _state = run_record(tmp_path, iter([blank()]), args=record_args(out))
    assert rc == 0
    assert done_reason(out) == "quit-command"
    assert not (out / "inbox" / "0001.json").exists()
    assert (out / "inbox" / "0001.bad").read_text() == "{not json"
    assert (out / "inbox" / "0002.bad").read_text() == "[1, 2]"
    stderr = capsys.readouterr().err.splitlines()
    assert len(stderr) == 2
    assert "unreadable recorder inbox command 0001.json" in stderr[0]
    assert "unreadable recorder inbox command 0002.json" in stderr[1]


def test_manifest_entry_has_every_old_field_and_type(tmp_path):
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        args=record_args(tmp_path / "capture", cap=1),
    )
    assert rc == 0
    entry = json.loads((out / "manifest.jsonl").read_text())
    assert set(entry) == {
        "sequence",
        "elapsed_s",
        "file",
        "sha256",
        "width",
        "height",
        "fraction_of_pixels_changed",
        "keys_before",
    }
    assert type(entry["sequence"]) is int
    assert type(entry["elapsed_s"]) is int
    assert type(entry["file"]) is str
    assert type(entry["sha256"]) is str
    assert type(entry["width"]) is int
    assert type(entry["height"]) is int
    assert type(entry["fraction_of_pixels_changed"]) is float
    assert type(entry["keys_before"]) is list
    assert entry["sequence"] == 1
    assert entry["elapsed_s"] == 0
    assert entry["file"] == "0001_0s.png"
    assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
    assert (entry["width"], entry["height"]) == (100, 100)
    assert entry["fraction_of_pixels_changed"] == 1.0
    assert entry["keys_before"] == []


def test_existing_recorder_temporary_is_refused_and_not_deleted(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
    temporary.write_bytes(b"someone else's file")
    calls = []
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        qmp_call=lambda *args: calls.append(args),
        args=record_args(tmp_path / "capture", stop_guest_on_exit=True),
        stop=lambda: calls.append("stop"),
    )
    assert rc == 1
    assert "refusing to overwrite existing recorder screendump" in done_reason(out)
    assert "another recorder may be running" in done_reason(out)
    assert "stale and may be deleted" in done_reason(out)
    assert str(temporary) in done_reason(out)
    assert temporary.read_bytes() == b"someone else's file"
    assert calls == []


@pytest.mark.parametrize(
    ("reason", "screen_items"),
    [
        ("cap", [blank()]),
        ("max-runtime", [blank(), blank()]),
        ("error", [RuntimeError("boom")]),
        ("quit-command", [blank()]),
    ],
)
def test_stop_guest_on_exit_except_for_quit(tmp_path, reason, screen_items):
    out = tmp_path / "capture"
    if reason == "quit-command":
        (out / "inbox").mkdir(parents=True)
        (out / "inbox" / "0001.json").write_text('{"quit": true}')
    calls = []
    args = record_args(
        out,
        stop_guest_on_exit=True,
        cap=1 if reason == "cap" else 10,
        max_runtime=0.5,
    )
    rc, out, _state = run_record(
        tmp_path,
        iter(screen_items),
        clock=FakeClock(),
        stop=lambda: calls.append("stop"),
        args=args,
    )
    if reason == "error":
        assert done_reason(out).startswith(reason)
    else:
        assert done_reason(out) == reason
    assert calls == ([] if reason == "quit-command" else ["stop"])
    assert rc == (1 if reason == "error" else 0)


def test_without_stop_guest_on_exit_the_guest_is_never_stopped(tmp_path):
    calls = []
    run_record(
        tmp_path,
        iter([blank()]),
        stop=lambda: calls.append("stop"),
        args=record_args(tmp_path / "capture", cap=1),
    )
    assert calls == []


def test_recorder_removes_a_stale_done_before_the_loop_starts(tmp_path):
    out = tmp_path / "capture"
    out.mkdir()
    (out / "DONE").write_text("stale reason\n")
    seen = []

    def first_screen():
        seen.append((out / "DONE").exists())
        return blank()

    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=1),
        tmp_path / "state",
        qmp_call=lambda *_args, **_kwargs: {},
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
        next_screen=first_screen,
        image_module=Image,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert seen == [False]
    assert done_reason(out) == "cap"


def test_done_is_written_after_stop_guest_on_exit_finishes(tmp_path):
    out = tmp_path / "capture"
    observations = []
    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=1, stop_guest_on_exit=True),
        tmp_path / "state",
        qmp_call=lambda *_args, **_kwargs: {},
        stop_guest=lambda: observations.append((out / "DONE").exists()),
        clock=FakeClock(),
        sleep=lambda _seconds: None,
        next_screen=blank,
        image_module=Image,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert observations == [False]
    assert done_reason(out) == "cap"


def parse_ctl(tmp_path: Path, *options):
    return vm_lab.build_parser(vm_lab.GENERIC_PROFILE).parse_args(
        ["console", "ctl", "--out", str(tmp_path / "capture"), *options]
    )


def test_ctl_requires_exactly_one_command(capsys):
    parser = vm_lab.build_parser(vm_lab.GENERIC_PROFILE)
    for options in (["--keys", "ret", "--quit"], ["--type", "abc", "--qmp-json", '{"execute":"close"}']):
        with pytest.raises(SystemExit) as exit_info:
            parser.parse_args(["console", "ctl", "--out", "capture", *options])
        assert exit_info.value.code == 2
        assert "not allowed with" in capsys.readouterr().err


def test_queue_control_also_refuses_multiple_commands_at_runtime(tmp_path):
    args = SimpleNamespace(
        out=str(tmp_path / "capture"),
        keys="ret",
        type=None,
        type_file=None,
        qmp_json=None,
        quit=True,
        secret=False,
    )
    with pytest.raises(vm_lab_console.ConsoleError, match="exactly one"):
        vm_lab_console.queue_control(args)
    assert not (tmp_path / "capture" / "inbox").exists()


def test_ctl_rejects_secret_without_type_and_unmappable_text_without_queueing(tmp_path):
    args = parse_ctl(tmp_path, "--keys", "ret", "--secret")
    with pytest.raises(vm_lab.RunnerError, match="--secret is only valid with --type"):
        vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, args)
    args = parse_ctl(tmp_path, "--type", "é")
    with pytest.raises(vm_lab.RunnerError, match="nothing queued"):
        vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, args)
    assert not list((tmp_path / "capture" / "inbox").glob("*.json"))


def test_ctl_keys_with_invalid_key_name_exits_2_and_queues_nothing(tmp_path, capsys):
    parser = vm_lab.build_parser(vm_lab.GENERIC_PROFILE)
    with pytest.raises(SystemExit) as exit_info:
        parser.parse_args([
            "console", "ctl",
            "--out", str(tmp_path / "capture"),
            "--keys", "ret,bad-key?",
        ])
    assert exit_info.value.code == 2
    assert "'bad-key?'" in capsys.readouterr().err
    inbox = tmp_path / "capture" / "inbox"
    assert not inbox.exists() or not list(inbox.glob("*.json"))


def test_ctl_warns_when_done_exists_but_still_queues_and_exits_zero(tmp_path, capsys):
    out = tmp_path / "capture"
    out.mkdir()
    (out / "DONE").write_text("quit-command\n")
    args = parse_ctl(tmp_path, "--keys", "ret")
    assert vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, args) == 0
    assert len(list((out / "inbox").glob("*.json"))) == 1
    assert not list((out / "inbox").glob("*.tmp"))
    stderr = capsys.readouterr().err.splitlines()
    assert len(stderr) == 1
    assert "no recorder appears to be running" in stderr[0]
    assert "the command stays queued" in stderr[0]


def test_ctl_secret_and_type_file_are_redacted_and_file_text_never_reaches_files(tmp_path):
    out = tmp_path / "capture"
    secret_text = "hunter2"
    file_text = "file-only-secret"
    text_file = tmp_path / "secret.txt"
    text_file.write_text(file_text + "\n")
    vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, parse_ctl(tmp_path, "--type", secret_text, "--secret"))
    vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, parse_ctl(tmp_path, "--type-file", str(text_file)))
    inbox_text = "".join(path.read_text() for path in (out / "inbox").glob("*.json"))
    assert file_text not in inbox_text
    # --secret only redacts the log: the typed text itself does sit in the inbox.
    assert secret_text in inbox_text

    calls = []
    clock = FakeClock()
    args = record_args(out, cap=1)
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        clock=clock,
        qmp_call=lambda *args: calls.append(args) or {},
        args=args,
    )
    assert rc == 0
    log = (out / "keys.jsonl").read_text()
    assert secret_text not in log and file_text not in log
    assert "TYPE:<7 chars redacted>" in log
    assert "TYPE:<16 chars redacted>" in log
    assert all(call[1] == "send-key" for call in calls)


def test_each_recorder_poll_and_queued_command_makes_its_own_qmp_call(tmp_path):
    calls = []
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"keys": [["ret"]]}')
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    clock = FakeClock()
    args = record_args(out, max_runtime=3, interval=2)

    def qmp_call(_socket, command, arguments, _timeout):
        calls.append((_socket, command, arguments, _timeout))
        if command == "screendump":
            Image.new("RGB", (20, 20), "black").save(
                state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
            )
        return {}

    rc = vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=qmp_call,
        stop_guest=None,
        clock=clock,
        sleep=clock.sleep,
    )
    # One send-key from the queued command, then one screendump per poll.
    assert [call[1] for call in calls] == ["send-key", "screendump", "screendump"]
    assert calls[0][0] == tmp_path / "state" / "qmp.sock"


def test_production_screendump_uses_state_directory_and_removes_temporary_file(tmp_path):
    calls = []
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    out = tmp_path / "capture"
    args = record_args(out, cap=1)

    def qmp_call(_socket, command, arguments, _timeout):
        calls.append((command, dict(arguments)))
        Image.new("RGB", (20, 20), "black").save(
            state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
        )
        return {}

    rc = vm_lab_console.cmd_console_record(
        args,
        state_dir,
        qmp_call=qmp_call,
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert calls == [(
        "screendump",
        {"filename": "/state/" + vm_lab_console.RECORDER_TEMP_FILENAME, "format": "png"},
    )]
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()


def test_pillow_missing_fails_record_clearly_and_does_not_stop_guest_while_type_still_works(
    monkeypatch, tmp_path
):
    real_import = vm_lab_console.importlib.import_module

    def no_pillow(name):
        if name.startswith("PIL."):
            raise ModuleNotFoundError("No module named 'PIL'")
        return real_import(name)

    monkeypatch.setattr(vm_lab_console.importlib, "import_module", no_pillow)
    stop_calls = []
    rc = vm_lab_console.cmd_console_record(
        record_args(tmp_path / "capture", stop_guest_on_exit=True),
        tmp_path,
        qmp_call=lambda *_args, **_kwargs: {},
        stop_guest=lambda: stop_calls.append("stop"),
    )
    assert rc == 1
    assert "Pillow is required" in done_reason(tmp_path / "capture")
    assert "pip install 'vm-lab[record]'" in done_reason(tmp_path / "capture")
    assert stop_calls == []

    calls = []
    labels = {
        vm_lab.GENERIC_PROFILE.vm_label: vm_lab.GENERIC_PROFILE.label_value,
        vm_lab.GENERIC_PROFILE.state_label: vm_lab.initialize_state_identity(
            tmp_path, allow_existing_state=True
        ),
    }
    monkeypatch.setattr(vm_lab, "docker_inspect", lambda _name: {"Config": {"Labels": labels}, "State": {"Running": True}})
    monkeypatch.setattr(vm_lab, "qmp_command", lambda *args: calls.append(args))
    monkeypatch.setattr(vm_lab_console.time, "sleep", lambda _seconds: None)
    assert vm_lab.cmd_console_type(
        vm_lab.GENERIC_PROFILE,
        SimpleNamespace(name="deb1", state_dir=str(tmp_path), text="abc", text_file=None),
    ) == 0
    assert len(calls) == 3


def parse_start(*extra):
    return vm_lab.build_parser(vm_lab.GENERIC_PROFILE).parse_args(
        [
            "start", "--name", "deb1", "--base-disk", "base.qcow2",
            "--ovmf-code", "code.fd", "--ovmf-vars", "vars.fd",
            "--state-dir", "state", "--memory-mib", "2048", "--cpus", "2",
            "--forward", "2222:22", *extra,
        ]
    )


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--cap", "0"),
        ("--cap", "-1"),
        ("--cursor-w", "0"),
        ("--cursor-w", "-1"),
        ("--cursor-h", "0"),
        ("--cursor-h", "-1"),
    ],
)
def test_record_bounds_require_positive_integers(option, value, capsys):
    parser = vm_lab.build_parser(vm_lab.GENERIC_PROFILE)
    with pytest.raises(SystemExit) as exit_info:
        parser.parse_args([
            "console", "record",
            "--name", "deb1",
            "--state-dir", "state",
            "--out", "capture",
            option, value,
        ])
    assert exit_info.value.code == 2
    assert option in capsys.readouterr().err


def test_generic_start_requires_an_explicit_display_device(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_start()
    assert exit_info.value.code == 2
    assert "--display-device" in capsys.readouterr().err


def test_display_device_renders_virtio_and_std_with_std_matching_today():
    std = vm_lab.resolve_profile(vm_lab.GENERIC_PROFILE, parse_start("--display-device", "std"))
    virtio = vm_lab.resolve_profile(vm_lab.GENERIC_PROFILE, parse_start("--display-device", "virtio"))
    std_script = vm_lab.host_command_script(std)
    virtio_script = vm_lab.host_command_script(virtio)
    assert "-device virtio-vga" not in std_script
    assert '-device virtio-vga \\\n  -qmp unix:/state/qmp.sock' in virtio_script
    assert virtio_script.replace("  -device virtio-vga \\\n", "") == std_script


def test_truenas_profile_is_fixed_to_std_and_has_no_display_option():
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "truenas" / "unchained" / "tcg_vm.py"
    spec = importlib.util.spec_from_file_location("tcg_vm_console_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.PROFILE.display_device == "std"
    parser = module.build_parser()
    base = [
        "start", "--name", "tns", "--base-disk", "base.qcow2",
        "--ovmf-code", "code.fd", "--ovmf-vars", "vars.fd",
        "--state-dir", "state",
    ]
    with pytest.raises(SystemExit):
        parser.parse_args([*base, "--display-device", "virtio"])


def test_generic_resume_identity_records_display_device(monkeypatch, tmp_path):
    base = tmp_path / "base.qcow2"
    code = tmp_path / "code.fd"
    variables = tmp_path / "vars.fd"
    base.write_bytes(b"b")
    code.write_bytes(b"c")
    variables.write_bytes(b"v")
    profile = vm_lab.resolve_profile(vm_lab.GENERIC_PROFILE, parse_start("--display-device", "virtio"))
    manifest = vm_lab.runner_manifest(
        profile,
        name="deb1",
        base_disk=base,
        firmware_code=code,
        firmware_vars=variables,
        image_id="sha256:image",
        network="internal",
        cgroup_parent="dev-background.slice",
        host_ports={"fwd1": 2222},
    )
    assert manifest["display_device"] == "virtio"


def test_console_recorder_and_display_choice_are_documented_for_users():
    project = Path(__file__).resolve().parents[1]
    readme = (project / "README.md").read_text()
    design = (project / "docs" / "DESIGN-GUIDE.md").read_text()
    consumers = (project / "docs" / "CONSUMERS.md").read_text()
    assert all(
        phrase in readme
        for phrase in (
            "`console type`",
            "`console record`",
            "`console ctl`",
            "`--display-device {std,virtio}`",
        )
    )
    assert all(
        phrase in design
        for phrase in (
            "QMP connections are short-lived",
            "frames pass through the state directory",
            "No process killing",
            "display device is an explicit choice",
        )
    )
    assert "console record $S --out \"$CAP\"" in consumers
    assert "console ctl --out \"$CAP\" --type-file" in consumers
    assert all(
        phrase in readme
        for phrase in (
            "`--publish NAME:HOSTPORT`",
            "`--golden`",
            "| `quit` |",
            "`qmp_state`",
            "`truenas/unchained`",
        )
    )
    assert all(
        phrase in design
        for phrase in (
            "Host publication is explicit and default-off",
            "Status has a scalar QMP state",
            "Screendumps are PPMs inside the state directory",
            "Golden directories co-locate private material",
        )
    )
    assert all(
        phrase in consumers
        for phrase in (
            "--publish fwd1:22022",
            "--golden --zstd",
            "`.<name>.golden.partial`",
            "`qmp_state`",
            "`quit` sends QMP `quit`",
        )
    )


def test_an_ignored_sighup_stays_ignored_so_nohup_keeps_the_recorder_alive(tmp_path):
    seen = {}
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:

        def screen():
            seen["hup"] = signal.getsignal(signal.SIGHUP)
            seen["term"] = signal.getsignal(signal.SIGTERM)
            return blank()

        rc = vm_lab_console.cmd_console_record(
            record_args(tmp_path / "capture", cap=1),
            state_dir,
            qmp_call=lambda *_args, **_kwargs: {},
            stop_guest=None,
            clock=FakeClock(),
            sleep=lambda _seconds: None,
            next_screen=screen,
            image_module=Image,
            image_chops=ImageChops,
        )
        after = signal.getsignal(signal.SIGHUP)
    finally:
        signal.signal(signal.SIGHUP, before)
    assert rc == 0
    assert seen["hup"] is signal.SIG_IGN
    assert seen["term"] is vm_lab_console._recorder_signal_handler
    assert after is signal.SIG_IGN


def test_signal_handlers_stay_installed_until_the_guest_stop_and_done_are_finished(tmp_path):
    seen = {}
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    out = tmp_path / "capture"

    def stop():
        seen["term"] = signal.getsignal(signal.SIGTERM)
        seen["done_exists"] = (out / "DONE").exists()
        # A second signal during the stop must not lose DONE.
        vm_lab_console._recorder_signal_handler(signal.SIGTERM, None)
        seen["stop_finished"] = True

    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=1, stop_guest_on_exit=True),
        state_dir,
        qmp_call=lambda *_args, **_kwargs: {},
        stop_guest=stop,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
        next_screen=blank,
        image_module=Image,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert seen == {
        "term": vm_lab_console._recorder_signal_handler,
        "done_exists": False,
        "stop_finished": True,
    }
    assert done_reason(out) == "cap"
    assert signal.getsignal(signal.SIGTERM) is not vm_lab_console._recorder_signal_handler


def test_wrongly_shaped_inbox_objects_are_logged_and_do_not_end_the_recording(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text("{}")
    (out / "inbox" / "0002.json").write_text('{"qmp": {}}')
    (out / "inbox" / "0003.json").write_text('{"keys": 5}')
    (out / "inbox" / "0004.json").write_text('{"quit": true}')
    stops = []
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        args=record_args(out, stop_guest_on_exit=True),
        stop=lambda: stops.append("stop"),
    )
    assert rc == 0
    assert done_reason(out) == "quit-command"
    assert stops == []
    sent = [json.loads(line)["sent"] for line in (out / "keys.jsonl").read_text().splitlines()]
    assert len(sent) == 3
    assert sent[0]["malformed"] == []
    assert sent[1]["qmp"] == {}
    assert sent[2]["keys"] == "<malformed keys>"
    assert all(set(entry["result"]) == {"error"} for entry in sent)


@pytest.mark.parametrize("use_file", [False, True])
def test_ctl_rejection_of_secret_text_does_not_name_the_character(tmp_path, use_file):
    if use_file:
        secret_file = tmp_path / "secret.txt"
        secret_file.write_text("pä\n")
        args = parse_ctl(tmp_path, "--type-file", str(secret_file))
    else:
        args = parse_ctl(tmp_path, "--type", "pä", "--secret")
    with pytest.raises(vm_lab.RunnerError, match="nothing queued") as raised:
        vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, args)
    assert "ä" not in str(raised.value)
    assert "cannot be typed" in str(raised.value)
    assert not list((tmp_path / "capture" / "inbox").glob("*.json"))


def test_ctl_writes_the_inbox_command_through_a_hidden_temporary_and_a_rename(
    monkeypatch, tmp_path
):
    renames = []
    real_replace = vm_lab_console.os.replace

    def replace(source, target):
        source, target = Path(source), Path(target)
        renames.append((source.name, target.name, source.read_text(), target.exists()))
        real_replace(source, target)

    monkeypatch.setattr(vm_lab_console.os, "replace", replace)
    assert vm_lab.cmd_console_ctl(vm_lab.GENERIC_PROFILE, parse_ctl(tmp_path, "--keys", "ret")) == 0
    inbox = tmp_path / "capture" / "inbox"
    (queued,) = inbox.glob("*.json")
    assert renames == [(f".{queued.name}.tmp", queued.name, '{"keys": [["ret"]]}', False)]
    assert [path.name for path in inbox.iterdir()] == [queued.name]


def test_a_foreign_screendump_file_mid_run_is_a_skipped_poll_and_is_not_deleted(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
    out = tmp_path / "capture"
    screendumps = []
    observed = []
    stops = []

    def qmp_call(_socket, command, _arguments, _timeout):
        assert command == "screendump"
        screendumps.append(command)
        colour = "black" if len(screendumps) == 1 else "white"
        Image.new("RGB", (20, 20), colour).save(temporary)
        return {}

    def sleep(_seconds):
        # After the first kept frame another recorder's file appears once.
        if len(screendumps) == 1 and not observed:
            temporary.write_bytes(b"foreign")
            observed.append("placed")
        elif observed == ["placed"] and temporary.exists():
            observed.append(temporary.read_bytes())
            temporary.unlink()

    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=2, stop_guest_on_exit=True),
        state_dir,
        qmp_call=qmp_call,
        stop_guest=lambda: stops.append(done_reason(out) if (out / "DONE").exists() else None),
        clock=FakeClock(),
        sleep=sleep,
    )
    assert rc == 0
    assert observed == ["placed", b"foreign"]
    # One capture before the skipped poll and two after it: a 20x20 change is
    # cursor-sized, so it is kept only once the following poll confirms it.
    assert len(screendumps) == 3
    assert done_reason(out) == "cap"
    assert stops == [None]


# --- VML-07: recorder signals during the guest stop, screendump ownership ---------


@pytest.fixture
def recorder_flag_restored(monkeypatch):
    """Leave the module's 'ending' flag as the test found it."""
    monkeypatch.setattr(vm_lab_console, "_recorder_ending", False)


def test_a_first_signal_while_the_resume_frame_is_loaded_is_not_swallowed(tmp_path):
    """The `except Exception` around the resume-frame load must not eat the stop request."""
    assert not issubclass(vm_lab_console.RecorderSignal, Exception)
    out = tmp_path / "capture"
    (out / "frames").mkdir(parents=True)
    (out / "manifest.jsonl").write_text(
        json.dumps({"sequence": 1, "elapsed_s": 0, "file": "0001_0s.png"}) + "\n"
    )
    (out / "state.json").write_text(json.dumps({"t0_epoch": 100.0}))

    class SignalledOnOpen:
        @staticmethod
        def open(_path):
            signal.raise_signal(signal.SIGTERM)

    rc = vm_lab_console.cmd_console_record(
        record_args(out, max_runtime=100),
        tmp_path / "state",
        qmp_call=lambda *_a, **_k: {},
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
        next_screen=blank,
        image_module=SignalledOnOpen,
        image_chops=ImageChops,
    )
    assert rc == 0
    assert done_reason(out) == "signal: SIGTERM"
    assert vm_lab_console._recorder_ending is False


def test_a_screendump_file_that_qemu_replaced_by_rename_is_adopted_and_cleaned_up(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME

    def replacing_screendump(_socket, _command, _arguments, _timeout):
        replacement = state_dir / "qemu-wrote-this.png"
        blank().save(replacement)
        os.replace(replacement, temporary)  # a new inode at the name

    rc = vm_lab_console.cmd_console_record(
        record_args(tmp_path / "capture", cap=1),
        state_dir,
        qmp_call=replacing_screendump,
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert done_reason(tmp_path / "capture") == "cap"
    assert not temporary.exists()


def test_a_replacement_file_of_another_owner_is_not_adopted_and_not_removed(tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
    monkeypatch.setattr(vm_lab_console, "_our_uid", lambda: os.getuid() + 1)  # the file is "not ours"

    def replacing_screendump(_socket, _command, _arguments, _timeout):
        replacement = state_dir / "someone-elses.png"
        blank().save(replacement)
        os.replace(replacement, temporary)

    rc = vm_lab_console.cmd_console_record(
        record_args(tmp_path / "capture", cap=1),
        state_dir,
        qmp_call=replacing_screendump,
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert temporary.exists()  # foreign file: kept, as before


def test_the_handler_ignores_every_signal_after_the_first(recorder_flag_restored):
    with pytest.raises(vm_lab_console.RecorderSignal, match="signal: SIGTERM"):
        vm_lab_console._recorder_signal_handler(signal.SIGTERM, None)
    # No exception, whatever the signal: the recorder is already ending.
    assert vm_lab_console._recorder_signal_handler(signal.SIGHUP, None) is None
    assert vm_lab_console._recorder_signal_handler(signal.SIGTERM, None) is None


@pytest.mark.parametrize("second", [signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("first", ["signal", "cap"])
def test_a_second_signal_during_the_final_guest_stop_does_not_abort_the_stop(tmp_path, first, second):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    out = tmp_path / "capture"
    steps = []

    def screendump(_socket, _command, _arguments, _timeout):
        if first == "signal":
            signal.raise_signal(signal.SIGTERM)  # the real handler: ends the loop cleanly
        Image.new("RGB", (20, 20), "black").save(state_dir / vm_lab_console.RECORDER_TEMP_FILENAME)

    def stop_guest():
        steps.append("stop started")
        signal.raise_signal(second)  # a real second signal while the guest is stopping
        steps.append("stop finished")

    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=1, stop_guest_on_exit=True, max_runtime=100),
        state_dir,
        qmp_call=screendump,
        stop_guest=stop_guest,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert steps == ["stop started", "stop finished"]
    assert done_reason(out) == ("signal: SIGTERM" if first == "signal" else "cap")
    assert not (state_dir / vm_lab_console.RECORDER_TEMP_FILENAME).exists()
    assert signal.getsignal(signal.SIGTERM) is not vm_lab_console._recorder_signal_handler
    assert vm_lab_console._recorder_ending is False


def test_the_recorder_creates_its_own_screendump_file_exclusively_before_qemu_writes_it(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
    seen = {}

    def screendump(_socket, _command, _arguments, _timeout):
        seen["exists"] = temporary.exists()
        seen["size"] = temporary.stat().st_size
        seen["mode"] = temporary.stat().st_mode & 0o777
        blank().save(temporary)

    rc = vm_lab_console.cmd_console_record(
        record_args(tmp_path / "capture", cap=1),
        state_dir,
        qmp_call=screendump,
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert seen["exists"] is True and seen["size"] == 0
    assert seen["mode"] & 0o077 == 0  # private: the screen may show typed secrets
    assert not temporary.exists()


@pytest.mark.parametrize("failure", ["signal", "error"])
def test_cleanup_after_an_interrupted_screendump_removes_its_own_file_but_not_a_foreign_one(tmp_path, failure):
    """Both outcomes of the ownership check, for a signal and for an ordinary error."""
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    temporary = state_dir / vm_lab_console.RECORDER_TEMP_FILENAME
    stops = []
    outcomes = {}
    clock = FakeClock()

    def interrupted(foreign: bool):
        if foreign:
            # Another process replaced our file by its own at the same name. Our file is
            # moved aside, not deleted, so its inode number cannot be reused by the new one.
            temporary.rename(state_dir / f"moved-away-{len(stops)}-{failure}")
            temporary.write_bytes(b"foreign recorder")
        else:
            temporary.write_bytes(b"our partial dump")
        if failure == "signal":
            signal.raise_signal(signal.SIGTERM)
        raise vm_lab.RunnerError("QMP screendump failed")

    for foreign in (False, True):
        out = tmp_path / f"capture-{foreign}"
        temporary.unlink(missing_ok=True)
        try:
            vm_lab_console.cmd_console_record(
                record_args(out, interval=1, max_runtime=1000, stop_guest_on_exit=True),
                state_dir,
                qmp_call=lambda *_a, foreign=foreign: interrupted(foreign),
                stop_guest=lambda: stops.append("stop"),
                clock=clock,
                sleep=clock.sleep,
            )
        finally:
            outcomes[foreign] = temporary.read_bytes() if temporary.exists() else None
    assert outcomes == {False: None, True: b"foreign recorder"}
    assert stops == ["stop", "stop"]


def test_remove_if_owned_compares_the_file_identity_not_the_name(tmp_path):
    path = tmp_path / "dump.png"
    path.write_bytes(b"ours")
    identity = vm_lab_console._file_identity(path)
    assert identity is not None
    # Same name, different file: left alone. The old file is moved aside, not deleted,
    # so its inode number cannot be reused by the new one.
    path.rename(tmp_path / "moved-away.png")
    path.write_bytes(b"theirs")
    assert vm_lab_console._file_identity(path) != identity
    vm_lab_console._remove_if_owned(path, identity)
    assert path.read_bytes() == b"theirs"
    # Nothing was ever created: nothing is removed.
    vm_lab_console._remove_if_owned(path, None)
    assert path.read_bytes() == b"theirs"
    # The file the recorder created: removed.
    vm_lab_console._remove_if_owned(path, vm_lab_console._file_identity(path))
    assert not path.exists()


def test_a_qmp_end_of_file_is_a_skipped_poll_not_the_end_of_the_recording(tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    out = tmp_path / "capture"
    calls = []

    def screendump(_socket, _command, _arguments, _timeout):
        calls.append("screendump")
        if len(calls) == 1:
            # What reading a closed QMP socket produces.
            raise json.JSONDecodeError("Expecting value", "", 0)
        blank().save(state_dir / vm_lab_console.RECORDER_TEMP_FILENAME)

    rc = vm_lab_console.cmd_console_record(
        record_args(out, cap=1, interval=1, max_runtime=100),
        state_dir,
        qmp_call=screendump,
        stop_guest=None,
        clock=FakeClock(),
        sleep=lambda _seconds: None,
    )
    assert rc == 0
    assert calls == ["screendump", "screendump"]
    assert done_reason(out) == "cap"
    assert issubclass(json.JSONDecodeError, vm_lab_console.TOLERATED_CALL_ERRORS)


def test_plain_type_text_is_logged_with_the_text_in_a_type_label(tmp_path):
    out = tmp_path / "capture"
    (out / "inbox").mkdir(parents=True)
    (out / "inbox" / "0001.json").write_text('{"type": "hi"}')
    sent = []
    rc, out, _state = run_record(
        tmp_path,
        iter([blank()]),
        qmp_call=lambda _socket, command, arguments, _timeout: sent.append((command, arguments)) or {},
        args=record_args(out, cap=1),
    )
    assert rc == 0
    entries = [json.loads(line) for line in (out / "keys.jsonl").read_text().splitlines()]
    assert [entry["sent"] for entry in entries] == ["TYPE:hi"]
    assert [command for command, _ in sent] == ["send-key", "send-key"]


@pytest.mark.parametrize(
    ("screen_items", "cap", "reason_prefix", "rc_expected"),
    [([blank()], 1, "cap", 0), ([RuntimeError("screen boom")], 10, "error: screen boom", 1)],
)
def test_a_failing_guest_stop_keeps_the_done_reason_and_the_exit_status(
    tmp_path, capsys, screen_items, cap, reason_prefix, rc_expected
):
    def stop_guest():
        raise RuntimeError("container did not stop")

    rc, out, _state = run_record(
        tmp_path,
        iter(screen_items),
        args=record_args(tmp_path / "capture", cap=cap, stop_guest_on_exit=True),
        stop=stop_guest,
    )
    assert done_reason(out) == reason_prefix
    assert rc == rc_expected
    assert "vm-lab: stop-guest-on-exit failed: container did not stop" in capsys.readouterr().err
