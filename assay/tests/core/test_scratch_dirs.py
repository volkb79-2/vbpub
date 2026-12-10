"""Owned judge scratch directories and the abandoned-directory sweep (B571).

Every test builds its own temporary root under ``tmp_path`` and points
``tempfile.tempdir`` at it, so nothing here touches the host temporary
directory. No subprocess starts, no signal is sent and no clock is slept.
"""

from __future__ import annotations

import ast
import fcntl
import json
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import pytest
from conftest import GitRepo, make_lane

from assay import cli, runner, scratch_dirs
from assay.errors import AssayError, Outcome, ReasonCode
from assay.scratch_dirs import (
    MARKER_NAME,
    MARKER_SCHEMA,
    OWNED_PREFIXES,
    OwnedTemporaryDirectory,
    sweep,
)

PROJECT_SRC = Path(scratch_dirs.__file__).resolve().parents[1]

#: A fixed wall clock, so every expiry comparison is exact and no test
#: depends on how long the suite has been running.
NOW = 1_000_000.0

_BASE_MARKER = {
    "schema": MARKER_SCHEMA,
    "prefix": "assay-p23-",
    "pid": 4242,
    "boot_id": "test-boot",
    "created_unix": NOW - 100.0,
    "budget_seconds": 10.0,
}


def _payload(**overrides: object) -> dict:
    payload = dict(_BASE_MARKER)
    payload.update(overrides)
    return payload


def _marker_bytes(**overrides: object) -> bytes:
    return json.dumps(_payload(**overrides), sort_keys=True).encode("utf-8")


def _write_marker(directory: Path, **overrides: object) -> None:
    (directory / MARKER_NAME).write_bytes(_marker_bytes(**overrides))


def _abandoned(
    root: Path, name: str = "assay-p23-abandoned", *, prefix: str = "assay-p23-"
) -> Path:
    """The shape a killed owner leaves: a marked directory with no lock."""
    directory = root / name
    directory.mkdir()
    _write_marker(directory, prefix=prefix)
    return directory


@pytest.fixture(autouse=True)
def _lane_budget_isolated(monkeypatch):
    """Restore the recorded lane budget between tests."""
    monkeypatch.setattr(scratch_dirs, "_lane_budget", None)


@pytest.fixture
def root(tmp_path, monkeypatch) -> Path:
    directory = tmp_path / "scratch-root"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    return directory


def test_a_live_owner_directory_carries_its_marker_and_survives_a_sweep(root):
    scratch_dirs.judge_start(0.5)
    owned = OwnedTemporaryDirectory("assay-p23-")
    marker = json.loads((Path(owned.name) / MARKER_NAME).read_text(encoding="utf-8"))
    assert marker["schema"] == MARKER_SCHEMA
    assert marker["prefix"] == "assay-p23-"
    assert marker["pid"] == os.getpid()
    assert marker["budget_seconds"] == 0.5

    # The owner still holds the marker's lock, so even a far-future sweep
    # must leave the directory and its contents alone.
    (Path(owned.name) / "payload.txt").write_text("live\n", encoding="utf-8")
    assert sweep(root, now=time.time() + 10_000.0) == (0, 0)
    assert (Path(owned.name) / "payload.txt").is_file()

    owned.cleanup()
    assert not Path(owned.name).exists()


def test_the_context_manager_form_removes_the_directory(root):
    scratch_dirs.judge_start(30.0)
    with OwnedTemporaryDirectory("assay-liveness-") as name:
        assert Path(name).is_dir()
        assert (Path(name) / MARKER_NAME).is_file()
    assert not Path(name).exists()


def test_an_unknown_prefix_is_refused(root):
    with pytest.raises(ValueError):
        OwnedTemporaryDirectory("assay-not-an-owned-prefix-")


def test_an_abandoned_directory_older_than_its_budget_is_removed(root):
    directory = _abandoned(root)
    (directory / "nested").mkdir()
    (directory / "nested" / "deep.txt").write_text("stale\n", encoding="utf-8")
    (directory / "top.txt").write_text("stale\n", encoding="utf-8")

    assert sweep(root, now=NOW) == (1, 0)
    assert not directory.exists()


@pytest.mark.parametrize(
    "payload",
    [
        _payload(budget_seconds=None),
        _payload(budget_seconds=0),
        _payload(budget_seconds="10"),
        _payload(budget_seconds=True),
        _payload(budget_seconds=10**400),
        {key: value for key, value in _BASE_MARKER.items() if key != "created_unix"},
        _payload(created_unix=0),
        _payload(created_unix=NOW - 1.0),
        _payload(schema="assay-scratch-owner/0"),
        _payload(prefix="assay-liveness-"),
    ],
)
def test_a_marker_the_sweep_cannot_trust_keeps_the_directory(root, payload):
    directory = root / "assay-p23-untrusted"
    directory.mkdir()
    (directory / MARKER_NAME).write_bytes(json.dumps(payload).encode("utf-8"))
    (directory / "payload.txt").write_text("keep\n", encoding="utf-8")

    assert sweep(root, now=NOW) == (0, 0)
    assert (directory / "payload.txt").is_file()
    assert (directory / MARKER_NAME).is_file()


@pytest.mark.parametrize("raw", [b"not json", b"[" * 3000, b"[]"])
def test_a_marker_that_is_not_a_marker_object_keeps_the_directory(root, raw):
    directory = root / "assay-witness-unreadable"
    directory.mkdir()
    (directory / MARKER_NAME).write_bytes(raw)
    (directory / "payload.txt").write_text("keep\n", encoding="utf-8")

    assert sweep(root, now=NOW) == (0, 0)
    assert (directory / "payload.txt").is_file()


def test_a_directory_without_a_marker_is_left_for_a_later_release(root):
    directory = root / "assay-mutation-witness-pre-b571"
    directory.mkdir()
    (directory / "payload.txt").write_text("keep\n", encoding="utf-8")

    assert sweep(root, now=NOW) == (0, 0)
    assert (directory / "payload.txt").is_file()


def test_a_marker_a_live_owner_holds_locked_is_kept(root):
    directory = _abandoned(root, "assay-witness-locked")
    descriptor = os.open(directory / MARKER_NAME, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert sweep(root, now=NOW + 10_000.0) == (0, 0)
        assert directory.is_dir()
    finally:
        os.close(descriptor)


def test_a_name_without_an_owned_prefix_is_never_considered(root):
    directory = _abandoned(root, "assay-unrelated-neighbour", prefix="assay-p23-")

    assert sweep(root, now=NOW) == (0, 0)
    assert (directory / MARKER_NAME).is_file()


def test_an_eligible_directory_one_level_deeper_is_never_considered(root):
    directory = _abandoned(root, "holder")
    nested = directory / "assay-p23-nested"
    nested.mkdir()
    _write_marker(nested)

    assert sweep(root, now=NOW) == (0, 0)
    assert directory.is_dir()
    assert nested.is_dir()


def test_a_symlink_with_an_owned_name_is_not_followed(root, tmp_path):
    target = tmp_path / "outside-eligible"
    target.mkdir()
    (target / "payload.txt").write_text("keep\n", encoding="utf-8")
    _write_marker(target)
    (root / "assay-p23-linked").symlink_to(target, target_is_directory=True)

    assert sweep(root, now=NOW) == (0, 0)
    assert (target / "payload.txt").is_file()
    assert (target / MARKER_NAME).is_file()


@pytest.mark.parametrize("kind", ["symlink", "fifo", "directory"])
def test_a_marker_that_is_not_a_regular_file_is_not_trusted(root, tmp_path, kind):
    directory = root / "assay-plan-seed-odd-marker"
    directory.mkdir()
    marker = directory / MARKER_NAME
    if kind == "symlink":
        target = tmp_path / "real-marker"
        target.write_bytes(_marker_bytes())
        marker.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(marker)
    else:
        marker.mkdir()

    assert sweep(root, now=NOW) == (0, 0)
    assert directory.is_dir()


def test_a_directory_of_another_user_is_kept(root, monkeypatch):
    directory = _abandoned(root, "assay-ff-preflight-other-user")
    real_euid = os.geteuid()
    monkeypatch.setattr(scratch_dirs.os, "geteuid", lambda: real_euid + 1)

    assert sweep(root, now=NOW) == (0, 0)
    assert (directory / MARKER_NAME).is_file()


def test_a_symlink_inside_a_removed_directory_is_unlinked_and_its_target_survives(
    root, tmp_path
):
    target = tmp_path / "shared-input.txt"
    target.write_text("shared\n", encoding="utf-8")
    directory = _abandoned(root)
    (directory / "link.txt").symlink_to(target)

    assert sweep(root, now=NOW) == (1, 0)
    assert not directory.exists()
    assert target.is_file()
    assert target.read_text(encoding="utf-8") == "shared\n"


def test_a_failing_removal_is_counted_and_keeps_the_marker(root, monkeypatch, capsys):
    directory = _abandoned(root)

    def refuse(_directory_fd: int) -> None:
        raise OSError("bounded removal failure")

    monkeypatch.setattr(scratch_dirs, "_remove_contents", refuse)

    assert sweep(root, now=NOW) == (0, 1)
    assert (directory / MARKER_NAME).is_file()

    scratch_dirs.judge_start(10.0)
    assert "removed 0 abandoned temporary directories; 1 could not be removed" in (
        capsys.readouterr().err
    )


def test_a_worker_thread_records_the_lane_budget(root):
    scratch_dirs.judge_start(7.0)
    markers = []

    def make():
        with OwnedTemporaryDirectory("assay-stmtpos-") as name:
            markers.append(json.loads((Path(name) / MARKER_NAME).read_text()))

    thread = threading.Thread(target=make)
    thread.start()
    thread.join()
    assert markers[0]["budget_seconds"] == 7.0


def test_the_sweep_stops_at_its_time_limit(root, monkeypatch, capsys):
    directory = _abandoned(root)
    monkeypatch.setattr(scratch_dirs, "SWEEP_SECONDS", 0.0)

    assert sweep(root, now=NOW) == (0, 0)
    assert directory.is_dir()
    assert "stopped at its time limit" in capsys.readouterr().err


def test_a_directory_removed_by_another_sweep_is_not_a_failure(root, monkeypatch):
    _abandoned(root)

    def gone(*_args):
        raise FileNotFoundError("removed by another sweep")

    monkeypatch.setattr(scratch_dirs, "_remove_if_abandoned", gone)
    assert sweep(root, now=NOW) == (0, 0)


@pytest.mark.parametrize("error", [BrokenPipeError(), ValueError("closed")])
def test_a_report_that_cannot_be_written_does_not_fail_the_run(
    tmp_path, monkeypatch, error
):
    class _Broken:
        def write(self, _text):
            raise error

        def flush(self):
            raise error

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing-root"))
    monkeypatch.setattr(sys, "stderr", _Broken())

    scratch_dirs.judge_start(10.0)


def test_judge_start_is_silent_when_nothing_is_removed(root, capsys):
    scratch_dirs.judge_start(10.0)

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == ""


def test_judge_start_reports_a_temporary_root_it_cannot_open(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing-root"))

    scratch_dirs.judge_start(10.0)

    assert "scratch sweep skipped" in capsys.readouterr().err


def test_a_marker_open_failure_leaves_a_usable_unmarked_directory(
    root, monkeypatch, capsys
):
    real_open = os.open

    def refuse(path, flags, *args, **kwargs):
        if "assay-owner.json.new" in str(path) and not kwargs.get("dir_fd"):
            raise OSError("marker open refused")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(scratch_dirs.os, "open", refuse)

    owned = OwnedTemporaryDirectory("assay-ff-preflight-")
    assert "could not mark scratch directory" in capsys.readouterr().err
    assert not (Path(owned.name) / MARKER_NAME).exists()

    owned.cleanup()
    assert not Path(owned.name).exists()


def test_a_marker_rename_failure_leaves_a_usable_unmarked_directory(
    root, monkeypatch, capsys
):
    def refuse(*_args, **_kwargs):
        raise OSError("marker rename refused")

    monkeypatch.setattr(scratch_dirs.os, "rename", refuse)

    owned = OwnedTemporaryDirectory("assay-stmtpos-")
    assert "could not mark scratch directory" in capsys.readouterr().err
    assert not (Path(owned.name) / MARKER_NAME).exists()

    owned.cleanup()
    assert not Path(owned.name).exists()


def test_an_unreadable_boot_id_is_recorded_as_null(root, monkeypatch):
    monkeypatch.setattr(scratch_dirs, "_BOOT_ID_PATH", str(root / "no-such-boot-id"))

    scratch_dirs.judge_start(60.0)
    owned = OwnedTemporaryDirectory("assay-mutation-witness-")
    marker = json.loads((Path(owned.name) / MARKER_NAME).read_text(encoding="utf-8"))
    assert marker["boot_id"] is None

    owned.cleanup()
    assert not Path(owned.name).exists()


def test_run_lane_removes_an_abandoned_directory_at_its_start(git_repo: GitRepo, root):
    abandoned = _abandoned(root, "assay-p23-run-lane")
    (abandoned / "payload.txt").write_text("stale\n", encoding="utf-8")
    git_repo.write("README.md", "committed\n")
    commit = git_repo.commit_all("seed")

    lane = make_lane(budget_seconds=30.0)
    runner.run_lane(
        lane,
        commit=commit,
        repo=git_repo.path,
        project_root=git_repo.path,
        adapter=None,
        assay_version="7.1.0",
    )

    assert not abandoned.exists()


def test_the_plan_path_removes_an_abandoned_directory_before_reading_head(
    root, monkeypatch
):
    abandoned = _abandoned(
        root, "assay-plan-seed-abandoned", prefix="assay-plan-seed-"
    )
    lane = make_lane(budget_seconds=30.0)

    def head_rev(*_args, **_kwargs):
        # The sweep is asserted at the FIRST repository call of the plan
        # path, which is what fixes its order (the lane file is read only
        # afterwards, so a stub carrying just its root is enough). The raise
        # is the shortest deterministic stop for a test that is not about
        # planning.
        assert not abandoned.exists(), "the sweep must precede HEAD resolution"
        raise AssayError(
            "bounded stop after the scratch sweep",
            outcome=Outcome.NO_MEASUREMENT,
            reason_code=ReasonCode.HEAD_CHANGED,
        )

    monkeypatch.setattr(cli.git, "head_rev", head_rev)

    with pytest.raises(AssayError):
        cli._discover_plan_jobs(
            types.SimpleNamespace(project_root=Path(".")),
            lane,
            adapter=None,
            base_declaration=None,
            operators=(),
            allow_dirty=False,
            resolve_reuse_command=False,
        )


def test_no_module_creates_a_judge_scratch_directory_outside_the_owned_class():
    used_through_the_class: set[str] = set()
    for path in sorted(PROJECT_SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            callee = node.func
            name = (
                callee.attr
                if isinstance(callee, ast.Attribute)
                else callee.id
                if isinstance(callee, ast.Name)
                else None
            )
            if name in {"TemporaryDirectory", "mkdtemp"}:
                prefix = None
                for keyword in node.keywords:
                    if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant):
                        prefix = keyword.value.value
                assert prefix not in OWNED_PREFIXES, (
                    f"{path}: {name} creates an owned judge scratch directory "
                    "without an owner marker"
                )
            elif name == "OwnedTemporaryDirectory":
                assert node.args and isinstance(node.args[0], ast.Constant), (
                    f"{path}: OwnedTemporaryDirectory needs a prefix literal"
                )
                used_through_the_class.add(node.args[0].value)

    assert used_through_the_class == set(OWNED_PREFIXES)
