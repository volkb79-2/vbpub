"""Behavioral witnesses for the 8.1.1 transaction R2 survivors."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import transaction


def _promotion_case(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    scope = tmp_path / "scope"
    scope.mkdir()
    workspace = transaction.ReleaseWorkspace(
        root, root / "candidate", "cmru-release-demo", "a" * 40,
    )
    monkeypatch.setattr(transaction, "_scope_dir", lambda _root: scope)
    monkeypatch.setattr(transaction, "_ensure_scope_dir", lambda _root: scope)
    path = scope / f"{transaction._release_token(workspace)}.promotion-failure.json"
    return root, workspace, path


def test_promotion_failure_record_is_written_with_canonical_sorted_keys(tmp_path, monkeypatch):
    root, workspace, path = _promotion_case(tmp_path, monkeypatch)

    transaction.write_release_promotion_failure(
        root, workspace, candidate_commit="b" * 40, error="merge conflict",
    )

    text = path.read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize(
    ("change", "extra"),
    [
        ({}, {"unknown": "unexpected"}),
        ({"schema_version": True}, {}),
        ({"schema_version": 2}, {}),
        ({"transaction": "cmru-release-other"}, {}),
        ({"base": "c" * 40}, {}),
        ({"candidate_commit": []}, {}),
        ({"candidate_commit": "not-a-commit"}, {}),
    ],
    ids=[
        "extra-field-206", "boolean-schema-208", "unknown-schema-210",
        "wrong-branch-212", "wrong-base-214", "nonstring-commit-216",
        "malformed-commit-217",
    ],
)
def test_promotion_failure_reader_refuses_each_malformed_record(
    tmp_path, monkeypatch, change, extra,
):
    root, workspace, path = _promotion_case(tmp_path, monkeypatch)
    record = {
        "schema_version": 1,
        "transaction": workspace.branch,
        "base": workspace.base,
        "candidate_commit": "b" * 40,
        "error": "merge conflict",
    }
    record.update(change)
    record.update(extra)
    path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(RuntimeError, match="promotion failure record is malformed"):
        transaction.read_release_promotion_failure(root, workspace)


@pytest.mark.parametrize(
    ("immutable_id", "message"),
    [
        ("", "has no immutable ID"),
        ("nested/demo-v1", "not a safe immutable coordinate"),
    ],
    ids=["empty-id-225", "nested-id-228"],
)
def test_retention_rejects_empty_or_nested_immutable_coordinate(
    tmp_path, immutable_id, message,
):
    root = tmp_path / "repo"
    (root / "demo").mkdir(parents=True)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "candidate", "cmru-release-demo", "a" * 40)
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(RuntimeError, match=message):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": immutable_id},
            retain_logs=False, retain_artifacts=False, retain_evidence=False,
        )


def _drain_case(tmp_path):
    root = tmp_path / "repo"
    (root / "demo").mkdir(parents=True)
    child = tmp_path / "candidate" / "demo"
    child.mkdir(parents=True)
    drain = tmp_path / "drain"
    drain.mkdir()
    workspace = transaction.ReleaseWorkspace(
        root, child.parent, "cmru-release-demo", "a" * 40,
    )
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=("dist",),
        evidence_paths=("report.json",),
    )
    return root, child, drain, workspace, project


def _retain_to_drain(root, drain, workspace, project, *, logs=False, artifacts=False, evidence=False):
    return transaction.retain_success_outputs(
        root, workspace, {"demo": project}, {"demo": "demo-v1"},
        retain_logs=logs, retain_artifacts=artifacts, retain_evidence=evidence,
        drain_root=drain, drain_root_resolved=True,
    )


def test_drain_log_collision_refuses_before_moving_the_source(tmp_path):
    root, child, drain, workspace, project = _drain_case(tmp_path)
    source = child / "logs" / "release.log"
    source.parent.mkdir()
    source.write_text("new\n", encoding="utf-8")
    target = drain / "demo" / "logs" / "cmru-release" / "demo-v1"
    target.mkdir(parents=True)
    (target / "release.log").write_text("old\n", encoding="utf-8")

    with pytest.raises(transaction.RefusedBeforeChange, match="retained log destination") as caught:
        _retain_to_drain(root, drain, workspace, project, logs=True)

    assert caught.value.exit_code == 4
    assert source.read_text(encoding="utf-8") == "new\n"
    assert (target / "release.log").read_text(encoding="utf-8") == "old\n"


def test_drain_artifact_root_collision_refuses_before_moving_the_source(tmp_path):
    root, child, drain, workspace, project = _drain_case(tmp_path)
    source = child / "dist" / "demo.whl"
    source.parent.mkdir()
    source.write_bytes(b"new")
    target = drain / "demo" / "artifacts" / "demo-v1"
    target.mkdir(parents=True)
    (target / "prior.txt").write_text("old\n", encoding="utf-8")

    with pytest.raises(transaction.RefusedBeforeChange, match="retained artifact destination") as caught:
        _retain_to_drain(root, drain, workspace, project, artifacts=True)

    assert caught.value.exit_code == 4
    assert source.read_bytes() == b"new"
    assert (target / "prior.txt").read_text(encoding="utf-8") == "old\n"


def test_drain_artifact_member_collision_after_race_refuses_before_move(tmp_path, monkeypatch):
    root, child, drain, workspace, project = _drain_case(tmp_path)
    source = child / "dist" / "demo.whl"
    source.parent.mkdir()
    source.write_bytes(b"new")
    artifact_root = drain / "demo" / "artifacts" / "demo-v1"
    target = artifact_root / "dist"
    target.mkdir(parents=True)
    (target / "prior.txt").write_text("old\n", encoding="utf-8")
    real_exists = Path.exists
    first_check = True

    def raced_exists(path):
        nonlocal first_check
        if path == artifact_root and first_check:
            first_check = False
            return False  # destination appeared after the root precheck
        return real_exists(path)

    monkeypatch.setattr(Path, "exists", raced_exists)
    with pytest.raises(transaction.RefusedBeforeChange, match="artifact directory destination") as caught:
        _retain_to_drain(root, drain, workspace, project, artifacts=True)

    assert caught.value.exit_code == 4
    assert first_check is False
    assert source.read_bytes() == b"new"
    assert (target / "prior.txt").read_text(encoding="utf-8") == "old\n"


def test_drain_evidence_member_collision_after_race_refuses_before_move(tmp_path, monkeypatch):
    root, child, drain, workspace, project = _drain_case(tmp_path)
    source = child / "report.json"
    source.write_text('{"new": true}\n', encoding="utf-8")
    evidence_root = drain / "demo" / "evidence" / "cmru-release" / "demo-v1"
    target = evidence_root / "report.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"old": true}\n', encoding="utf-8")
    real_exists = Path.exists
    first_check = True

    def raced_exists(path):
        nonlocal first_check
        if path == evidence_root and first_check:
            first_check = False
            return False  # destination appeared after the root precheck
        return real_exists(path)

    monkeypatch.setattr(Path, "exists", raced_exists)
    with pytest.raises(transaction.RefusedBeforeChange, match="evidence destination") as caught:
        _retain_to_drain(root, drain, workspace, project, evidence=True)

    assert caught.value.exit_code == 4
    assert first_check is False
    assert source.read_text(encoding="utf-8") == '{"new": true}\n'
    assert target.read_text(encoding="utf-8") == '{"old": true}\n'


def test_touched_project_warning_is_flushed_before_merge_starts(tmp_path, monkeypatch):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "candidate", "cmru-release-demo", "a" * 40,
    )

    class BufferedOutput:
        def __init__(self):
            self.pending = ""
            self.visible = ""

        def write(self, value):
            self.pending += value

        def flush(self):
            self.visible += self.pending
            self.pending = ""

    output = BufferedOutput()
    monkeypatch.setattr(transaction.sys, "stdout", output)
    monkeypatch.setattr(
        transaction, "run_remote_git",
        lambda *_a, **_k: subprocess.CompletedProcess([], 0, "", ""),
    )

    def local_git(_path, *args, **_kwargs):
        if args[:2] == ("merge-base", "--is-ancestor"):
            return subprocess.CompletedProcess([], 1, "", "")
        if args[:1] == ("merge",):
            assert "changed project paths: demo/source.py" in output.visible
            return subprocess.CompletedProcess([], 0, "", "")
        raise AssertionError(args)

    def git(_path, *args, **_kwargs):
        if args == ("rev-parse", "origin/main"):
            return "c" * 40
        if args[:1] == ("merge-base",):
            return "d" * 40
        if args[:1] == ("diff",):
            return "demo/source.py\n"
        raise AssertionError(args)

    monkeypatch.setattr(transaction, "run_local_git", local_git)
    monkeypatch.setattr(transaction, "_git", git)

    transaction._merge_origin_main_into_candidate(
        workspace, git_auth=None, project_paths=("demo",), release_label="demo-v1",
    )
    assert "changed project paths: demo/source.py" in output.visible
    assert output.pending == ""
