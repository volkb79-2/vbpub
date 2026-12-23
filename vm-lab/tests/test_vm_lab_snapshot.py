"""Raw-disk checkpoints: `disk snapshot`, `disk snapshots` and `disk restore`.

No Docker, no QEMU, no btrfs: every host command goes through the injectable
`vm_lab.docker_run`, replaced here by the same recorder the promote tests use,
so `cp --reflink` is a fake that copies bytes or fails the way a cross-device
reflink does. The verbs are driven through `vm_lab.main`, so the real parser is
exercised too.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from vm_lab import GENERIC_PROFILE, RunnerError
from vm_lab import core as vm_lab

from test_vm_lab_disk import CROSS_DEVICE, FakeHost, host, running_guest_on  # noqa: F401

RAW_BYTES = b"\xeb\x63\x90 raw disk image " + b"\x02" * 120


@pytest.fixture()
def snap_rig(host, tmp_path, monkeypatch):  # noqa: F811
    """A state directory holding a stopped raw guest's disk.raw.

    The admission lock is a plain flock on a path under the temp root, so it
    needs no faking and never touches the estate's real lock directory.
    """
    root = tmp_path.resolve()
    (root / "lock-dir").mkdir()
    # vm_start_lock_path takes an optional --lock-dir argument; swallow it so the
    # call under test (which may pass none) resolves to the temp path either way.
    monkeypatch.setattr(vm_lab, "vm_start_lock_path", lambda *_args: root / "lock-dir" / "admission.lock")
    state = root / "state"
    state.mkdir()
    vm_lab.initialize_state_identity(state, allow_existing_state=True)
    (state / "disk.raw").write_bytes(RAW_BYTES)
    return SimpleNamespace(state=state, tmp=root)


def snapshot(rig, label="pre-install", *extra: str) -> int:
    return vm_lab.main(
        GENERIC_PROFILE,
        ["disk", "snapshot", "--state-dir", str(rig.state), "--label", label, *extra],
    )


def snapshots(rig, *extra: str) -> int:
    return vm_lab.main(GENERIC_PROFILE, ["disk", "snapshots", "--state-dir", str(rig.state), *extra])


def restore(rig, label="pre-install", *extra: str) -> int:
    return vm_lab.main(
        GENERIC_PROFILE,
        ["disk", "restore", "--state-dir", str(rig.state), "--label", label, *extra],
    )


def test_snapshot_writes_a_readonly_clone_and_a_digest(snap_rig, host, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    image = snap_rig.state / "disk.snapshot-pre-install.raw"
    digest_file = snap_rig.state / "disk.snapshot-pre-install.raw.sha256"
    expected = hashlib.sha256(RAW_BYTES).hexdigest()
    assert host.cp_calls() == [
        [
            "cp", "--reflink=always", "--",
            str(snap_rig.state / "disk.raw"),
            str(snap_rig.state / ".disk.snapshot-pre-install.raw.partial"),
        ]
    ]
    assert image.read_bytes() == RAW_BYTES
    assert digest_file.read_text() == f"{expected}  disk.snapshot-pre-install.raw\n"
    assert image.stat().st_mode & 0o777 == 0o444 and digest_file.stat().st_mode & 0o777 == 0o444
    assert f"[snapshot] {image} sha256={expected}" in capsys.readouterr().out
    # The guest's live disk is untouched and stays writable.
    assert (snap_rig.state / "disk.raw").read_bytes() == RAW_BYTES
    assert os.access(snap_rig.state / "disk.raw", os.W_OK)


def test_snapshot_refuses_a_running_guest(snap_rig, host):  # noqa: F811
    running_guest_on(host, snap_rig.state)
    assert snapshot(snap_rig) == 1
    assert not (snap_rig.state / "disk.snapshot-pre-install.raw").exists()
    assert host.cp_calls() == []


def test_snapshot_refuses_to_overwrite_an_existing_label(snap_rig, host, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    before = len(host.cp_calls())
    assert snapshot(snap_rig) == 1
    err = capsys.readouterr().err
    assert "refusing to overwrite" in err and "choose another --label" in err
    assert len(host.cp_calls()) == before


def test_snapshot_does_not_copy_fully_when_the_reflink_is_impossible(snap_rig, host, capsys):  # noqa: F811
    """A checkpoint is only worth having if it is a reflink clone, so there is no full-copy option."""
    host.cp_plan = [(CROSS_DEVICE, True)]
    assert snapshot(snap_rig, "x") == 1
    err = capsys.readouterr().err
    assert "cannot reflink" in err
    # The refusal text offers --allow-full-copy generically, but `disk snapshot` does
    # not declare it, so that offer is a dead end here and the refusal is final. Pin it
    # through the parser rather than by scraping help text.
    with pytest.raises(SystemExit) as caught:
        vm_lab.build_parser(GENERIC_PROFILE).parse_args(
            ["disk", "snapshot", "--state-dir", "s", "--label", "x", "--allow-full-copy"]
        )
    assert caught.value.code == 2
    assert not (snap_rig.state / "disk.snapshot-x.raw").exists()
    assert not (snap_rig.state / ".disk.snapshot-x.raw.partial").exists()


def test_snapshot_refuses_a_qcow2_guest_and_names_the_reason(snap_rig, capsys):  # noqa: F811
    (snap_rig.state / "disk.raw").unlink()
    (snap_rig.state / vm_lab.QCOW2_OVERLAY_NAME).write_bytes(b"QFI\xfb")
    assert snapshot(snap_rig) == 1
    err = capsys.readouterr().err
    assert "needs a raw disk" in err and vm_lab.QCOW2_OVERLAY_NAME in err


def test_snapshot_refuses_an_invalid_label(snap_rig, capsys):  # noqa: F811
    for bad in (".hidden", "has space", "x" * 65):
        assert snapshot(snap_rig, bad) == 1
        assert "invalid snapshot label" in capsys.readouterr().err
    assert not list(snap_rig.state.glob("disk.snapshot-*"))


def test_snapshots_lists_labels_in_name_order(snap_rig, capsys):  # noqa: F811
    assert snapshots(snap_rig) == 0
    assert "[snapshots] none" in capsys.readouterr().out
    assert snapshot(snap_rig, "b") == 0
    assert snapshot(snap_rig, "a") == 0
    assert snapshots(snap_rig) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[snapshots]")]
    assert [line.split("label=")[1].split()[0] for line in lines] == ["a", "b"]
    assert all("sha256=" in line for line in lines)


def test_snapshots_names_a_missing_digest_file(snap_rig, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    (snap_rig.state / "disk.snapshot-pre-install.raw.sha256").unlink()
    assert snapshots(snap_rig) == 0
    assert "no-digest-file" in capsys.readouterr().out


def test_restore_puts_the_checkpoint_back_over_the_live_disk(snap_rig, host, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    broken = b"a broken experiment"
    (snap_rig.state / "disk.raw").write_bytes(broken)
    assert restore(snap_rig) == 0
    assert (snap_rig.state / "disk.raw").read_bytes() == RAW_BYTES
    assert f"[restored] {snap_rig.state / 'disk.raw'}" in capsys.readouterr().out
    # The checkpoint survives the restore and stays read-only.
    checkpoint = snap_rig.state / "disk.snapshot-pre-install.raw"
    assert checkpoint.read_bytes() == RAW_BYTES
    assert checkpoint.stat().st_mode & 0o777 == 0o444


def test_restore_refuses_a_checkpoint_that_no_longer_matches_its_digest(snap_rig, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    checkpoint = snap_rig.state / "disk.snapshot-pre-install.raw"
    checkpoint.chmod(0o644)
    checkpoint.write_bytes(b"tampered")
    broken = b"a broken experiment"
    (snap_rig.state / "disk.raw").write_bytes(broken)
    assert restore(snap_rig) == 1
    assert "does not match its recorded digest" in capsys.readouterr().err
    assert (snap_rig.state / "disk.raw").read_bytes() == broken


def test_restore_refuses_a_running_guest(snap_rig, host, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    broken = b"a broken experiment"
    (snap_rig.state / "disk.raw").write_bytes(broken)
    running_guest_on(host, snap_rig.state)
    assert restore(snap_rig) == 1
    assert "stop it first" in capsys.readouterr().err
    assert (snap_rig.state / "disk.raw").read_bytes() == broken


def test_restore_names_a_missing_label(snap_rig, capsys):  # noqa: F811
    assert restore(snap_rig, "nope") == 1
    err = capsys.readouterr().err
    assert "no snapshot labelled 'nope'" in err and "disk snapshots" in err


def test_restore_leaves_the_old_disk_when_the_copy_fails(snap_rig, host, capsys):  # noqa: F811
    """Atomicity: a failed restore must not leave a half-written live disk."""
    assert snapshot(snap_rig) == 0
    broken = b"a broken experiment"
    (snap_rig.state / "disk.raw").write_bytes(broken)
    host.cp_plan = [None, (CROSS_DEVICE, True)]
    assert restore(snap_rig) == 1
    assert (snap_rig.state / "disk.raw").read_bytes() == broken
    assert not (snap_rig.state / ".disk.raw.partial").exists()
    assert "cannot reflink" in capsys.readouterr().err


def test_restore_copies_fully_only_with_the_flag(snap_rig, host, capsys):  # noqa: F811
    assert snapshot(snap_rig) == 0
    (snap_rig.state / "disk.raw").write_bytes(b"a broken experiment")
    host.cp_plan = [None, (CROSS_DEVICE, True), None]
    assert restore(snap_rig, "pre-install", "--allow-full-copy") == 0
    assert (snap_rig.state / "disk.raw").read_bytes() == RAW_BYTES
    assert [call[1] for call in host.cp_calls()][1:] == ["--reflink=always", "--reflink=auto"]
    assert "full copy of" in capsys.readouterr().out


def test_the_verbs_are_wired_into_the_parser():
    parser = vm_lab.build_parser(GENERIC_PROFILE)
    parsed = parser.parse_args(["disk", "snapshot", "--state-dir", "s", "--label", "pre"])
    assert parsed.func is vm_lab.cmd_disk_snapshot and parsed.label == "pre"
    parsed = parser.parse_args(["disk", "snapshots", "--state-dir", "s"])
    assert parsed.func is vm_lab.cmd_disk_snapshots
    parsed = parser.parse_args(["disk", "restore", "--state-dir", "s", "--label", "pre"])
    assert parsed.func is vm_lab.cmd_disk_restore and parsed.allow_full_copy is False
    parsed = parser.parse_args(
        ["disk", "restore", "--state-dir", "s", "--label", "pre", "--allow-full-copy"]
    )
    assert parsed.allow_full_copy is True


def test_clone_disk_refuses_an_existing_destination_unless_replacing(snap_rig, host):  # noqa: F811
    source = snap_rig.tmp / "source.raw"
    source.write_bytes(b"new")
    destination = snap_rig.tmp / "destination.raw"
    destination.write_bytes(b"old")
    with pytest.raises(RunnerError) as caught:
        vm_lab.clone_disk(source, destination, into=snap_rig.tmp, allow_full_copy=False)
    assert "refusing to overwrite" in str(caught.value)
    assert destination.read_bytes() == b"old"
    vm_lab.clone_disk(source, destination, into=snap_rig.tmp, allow_full_copy=False, replace=True)
    assert destination.read_bytes() == b"new"


def test_restore_is_refused_when_there_is_no_live_disk(snap_rig, capsys):  # noqa: F811
    (snap_rig.state / "disk.raw").unlink()
    assert restore(snap_rig) == 1
    assert "no live raw disk" in capsys.readouterr().err
