"""Focused contracts for commit-bound release-gate evidence retention."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cmru import config, transaction


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "test")
    (root / "demo").mkdir()
    (root / "demo" / "source.py").write_text("x = 1\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "initial")
    return root


def project_document() -> str:
    return '''schema_version = 1
[github]
owner = "acme"
repo = "vbpub"
owner_type = "org"
token_source = "cmru"
[targets]
host = "github"
registry = []
[runtime]
kind = "none"
[project]
id = "demo"
description = "demo"
prefix = "demo-v"
artifacts = ["wheel"]
[project.version]
strategy = "scm"
bump = "patch"
[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]
evidence_paths = ["coverage.json", ".assay"]
[steps.run-tests]
quiet = true
commands = [{label = "tests", argv = ["true"], cwd = "."}]
[steps.build]
quiet = true
commands = [{label = "build", argv = ["true"], cwd = "."}]
[steps.push]
quiet = true
commands = [{label = "push", argv = ["true"], cwd = "."}]
'''


def test_config_loads_evidence_paths_against_project_root_and_rejects_unsafe_paths(tmp_path, capsys):
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    # A path with this name at the orchestration root must not affect the
    # project-local declaration in projects/demo.
    (tmp_path / "outside").mkdir()
    (tmp_path / "coverage.json").symlink_to(tmp_path / "outside" / "coverage.json")
    path = project_root / "cmru.toml"
    path.write_text(project_document(), encoding="utf-8")
    loaded = config.load_forge_config(path)
    assert loaded.projects["demo"].evidence_paths == ["coverage.json", ".assay"]

    path.write_text(
        project_document().replace('"coverage.json", ".assay"', '"."'),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        config.load_forge_config(path)
    assert "evidence_paths" in capsys.readouterr().err

    path.write_text(project_document().replace('"coverage.json", ".assay"', '"../coverage.json"'), encoding="utf-8")
    with pytest.raises(SystemExit):
        config.load_forge_config(path)
    assert "evidence_paths" in capsys.readouterr().err

    linked = project_root / "linked"
    linked.mkdir()
    (linked / "report.json").symlink_to(tmp_path / "outside" / "report.json")
    path.write_text(
        project_document().replace('"coverage.json", ".assay"', '"linked/report.json"'),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        config.load_forge_config(path)
    assert "symlink" in capsys.readouterr().err

    path.write_text(
        project_document().replace(
            '"coverage.json", ".assay"', '"coverage.json", "coverage.json/nested"',
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        config.load_forge_config(path)
    assert "overlapping" in capsys.readouterr().err


@pytest.mark.parametrize(
    "declared_paths",
    [
        '"coverage.json", "coverage.json"',
        '"coverage.json/nested", "coverage.json"',
    ],
)
def test_config_rejects_duplicate_and_reverse_overlapping_paths(
    tmp_path, capsys, declared_paths,
):
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    path = project_root / "cmru.toml"
    path.write_text(
        project_document().replace('"coverage.json", ".assay"', declared_paths),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        config.load_forge_config(path)
    assert "overlapping" in capsys.readouterr().err


def test_release_retains_files_and_directories_with_commit_hash_manifest(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.create_workspace(root, base=git(root, "rev-parse", "HEAD"), purpose="release")
    child = workspace.path / "demo"
    (child / "coverage.json").write_text('{"percent": 100}\n', encoding="utf-8")
    (child / ".assay").mkdir()
    (child / ".assay" / "verdict-demo.json").write_text('{"status":"passed"}\n', encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("coverage.json", ".assay"),
    )

    retained = transaction.retain_success_outputs(
        root,
        workspace,
        {"demo": project},
        {"demo": "demo-v1"},
        retain_logs=False,
        retain_artifacts=False,
    )

    evidence_root = root / "demo" / "evidence" / "cmru-release" / "demo-v1"
    assert retained == [evidence_root]
    assert (evidence_root / "coverage.json").read_text(encoding="utf-8") == '{"percent": 100}\n'
    assert (evidence_root / ".assay" / "verdict-demo.json").is_file()
    manifest = json.loads((evidence_root / "evidence.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "cmru-release-evidence"
    assert manifest["source_commit"] == git(root, "rev-parse", "HEAD")
    files = {
        entry["path"]: entry
        for item in manifest["paths"]
        for entry in item["files"]
    }
    assert files["coverage.json"]["sha256"] == hashlib.sha256(
        b'{"percent": 100}\n'
    ).hexdigest()
    assert files[".assay/verdict-demo.json"]["bytes"] == str(len(b'{"status":"passed"}\n'))
    manifest_text = (evidence_root / "evidence.json").read_text(encoding="utf-8")
    assert manifest_text.splitlines()[1].strip().startswith('"immutable_id"')
    assert not (child / "coverage.json").exists()
    assert not (child / ".assay").exists()
    transaction.remove_workspace(workspace)


def test_missing_or_symlinked_evidence_preflight_preserves_logs_and_sources(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    (child / "logs").mkdir(parents=True)
    (child / "logs" / "step.log").write_text("passed\n", encoding="utf-8")
    (child / "outside.json").write_text("outside\n", encoding="utf-8")
    (child / "coverage.json").symlink_to(child / "outside.json")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("coverage.json",),
    )

    with pytest.raises(RuntimeError, match="symlink"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=False,
        )

    assert (child / "logs" / "step.log").is_file()
    assert (child / "coverage.json").is_symlink()
    assert not (root / "demo" / "evidence").exists()


def test_missing_evidence_degrades_but_retains_available_outputs(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.create_workspace(
        root, base=git(root, "rev-parse", "HEAD"), purpose="release",
    )
    child = workspace.path / "demo"
    (child / "logs").mkdir(parents=True)
    (child / "logs" / "step.log").write_text("passed\n", encoding="utf-8")
    (child / "dist").mkdir()
    (child / "dist" / "demo.whl").write_bytes(b"wheel")
    (child / "report.json").write_text("report\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=("dist",),
        evidence_paths=("coverage.json", "report.json", "other-missing.json"),
    )

    with pytest.raises(transaction.ReleaseEvidenceRetentionDegraded) as raised:
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=True,
        )

    degraded = raised.value
    assert degraded.exit_code == transaction.RELEASE_EVIDENCE_DEGRADED_EXIT_CODE == 6
    assert degraded.outcome == transaction.RELEASE_EVIDENCE_DEGRADED_OUTCOME
    assert degraded.missing_paths == (
        "demo: coverage.json",
        "demo: other-missing.json",
    )
    logs_root = root / "demo" / "logs" / "cmru-release" / "demo-v1"
    artifacts_root = root / "demo" / "artifacts" / "demo-v1"
    evidence_root = root / "demo" / "evidence" / "cmru-release" / "demo-v1"
    assert degraded.retained == (logs_root, artifacts_root, evidence_root)
    assert (logs_root / "step.log").read_text(encoding="utf-8") == "passed\n"
    assert (artifacts_root / "dist" / "demo.whl").read_bytes() == b"wheel"
    assert (evidence_root / "report.json").read_text(encoding="utf-8") == "report\n"
    manifest = json.loads((evidence_root / "evidence.json").read_text(encoding="utf-8"))
    assert manifest["missing_paths"] == ["coverage.json", "other-missing.json"]
    assert not (child / "logs").exists()
    assert not (child / "dist").exists()
    assert not (child / "report.json").exists()

    message = str(degraded)
    published_at = message.index("Release published and promoted successfully")
    missing_at = message.index("Missing declared evidence paths:")
    retained_at = message.index("Retained available outputs:")
    incomplete_at = message.index("The retained set is incomplete.")
    assert published_at < missing_at < retained_at < incomplete_at
    assert "demo: coverage.json" in message
    assert "demo: other-missing.json" in message
    assert str(evidence_root) in message
    transaction.remove_workspace(workspace)


def test_overlapping_evidence_paths_are_refused_before_moves(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    (child / "coverage.json").mkdir(parents=True)
    (child / "coverage.json" / "nested.json").write_text("coverage\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("coverage.json", "coverage.json/nested.json"),
    )

    with pytest.raises(RuntimeError, match="collision/overlap"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
        )

    assert (child / "coverage.json" / "nested.json").is_file()
    assert not (root / "demo" / "evidence").exists()


def test_evidence_destination_collision_is_refused_without_moving_sources(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "coverage.json").write_text("coverage\n", encoding="utf-8")
    destination = root / "demo" / "evidence" / "cmru-release" / "demo-v1"
    destination.mkdir(parents=True)
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("coverage.json",),
    )

    with pytest.raises(RuntimeError, match="retained evidence destination already exists"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
        )
    assert (child / "coverage.json").is_file()


def test_evidence_move_failure_rolls_back_sources_and_destination(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "one.json").write_text("one\n", encoding="utf-8")
    (child / "two.json").write_text("two\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("one.json", "two.json"),
    )
    real_move = transaction.shutil.move
    calls = 0

    def fail_second_evidence(source, target):
        nonlocal calls
        if Path(source).parent == child:
            calls += 1
            if calls == 2:
                raise OSError("simulated evidence move failure")
        return real_move(source, target)

    with patch.object(transaction.shutil, "move", side_effect=fail_second_evidence):
        with pytest.raises(OSError, match="simulated evidence move failure"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "demo-v1"},
                retain_logs=False, retain_artifacts=False,
            )

    assert (child / "one.json").is_file()
    assert (child / "two.json").is_file()
    assert not (root / "demo" / "evidence").exists()


def test_evidence_retention_allows_multiple_files_in_one_nested_directory(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.create_workspace(
        root, base=git(root, "rev-parse", "HEAD"), purpose="release",
    )
    child = workspace.path / "demo"
    (child / "reports" / "nested").mkdir(parents=True)
    (child / "reports" / "nested" / "one.json").write_text("one\n", encoding="utf-8")
    (child / "reports" / "nested" / "two.json").write_text("two\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(),
        evidence_paths=("reports/nested/one.json", "reports/nested/two.json"),
    )

    try:
        retained = transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
        )
        evidence_root = root / "demo" / "evidence" / "cmru-release" / "demo-v1"
        assert retained == [evidence_root]
        assert (evidence_root / "reports/nested/one.json").is_file()
        assert (evidence_root / "reports/nested/two.json").is_file()
    finally:
        transaction.remove_workspace(workspace)


def test_discard_evidence_opt_out_leaves_generated_paths_in_worktree(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "coverage.json").write_text("coverage\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("coverage.json",),
    )

    retained = transaction.retain_success_outputs(
        root, workspace, {"demo": project}, {"demo": "demo-v1"},
        retain_logs=False, retain_artifacts=False, retain_evidence=False,
    )
    assert retained == []
    assert (child / "coverage.json").is_file()
    assert not (root / "demo" / "evidence").exists()


@pytest.mark.parametrize(
    "raw_path",
    [None, "", 42, "/absolute/report.json", "../report.json", "."],
)
def test_runtime_evidence_path_validator_rejects_non_relative_values(raw_path):
    with pytest.raises(RuntimeError, match="evidence"):
        transaction._declared_evidence_path("demo", raw_path)


def test_runtime_evidence_path_validator_rejects_an_outside_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    with pytest.raises(RuntimeError, match="escaped"):
        transaction._assert_no_symlink_components(root, tmp_path / "outside", "demo")


def test_no_symlink_components_rejects_a_symlinked_project_root(tmp_path):
    real_root = tmp_path / "real"
    real_root.mkdir()
    linked_root = tmp_path / "linked"
    linked_root.symlink_to(real_root, target_is_directory=True)
    with pytest.raises(RuntimeError, match="project root is a symlink"):
        transaction._assert_no_symlink_components(
            linked_root, linked_root / "report.json", "demo"
        )


def test_evidence_hashes_rejects_a_direct_symlink_and_missing_path(tmp_path):
    target = tmp_path / "target.json"
    target.write_text("target\n", encoding="utf-8")
    linked = tmp_path / "linked.json"
    linked.symlink_to(target)
    with pytest.raises(RuntimeError, match="is a symlink"):
        transaction._evidence_hashes(linked, Path("linked.json"), "demo")
    with pytest.raises(RuntimeError, match="missing"):
        transaction._evidence_hashes(
            tmp_path / "missing.json", Path("missing.json"), "demo"
        )


def test_evidence_hashes_walks_directories_and_rejects_nested_symlinks(tmp_path):
    directory = tmp_path / "evidence"
    (directory / "nested").mkdir(parents=True)
    (directory / "nested" / "report.json").write_text("ok\n", encoding="utf-8")
    entries = transaction._evidence_hashes(directory, Path("evidence"), "demo")
    assert [entry["path"] for entry in entries] == ["evidence/nested/report.json"]

    linked = directory / "nested" / "linked.json"
    linked.symlink_to(directory / "nested" / "report.json")
    with pytest.raises(RuntimeError, match="contains a symlink"):
        transaction._evidence_hashes(directory, Path("evidence"), "demo")


def test_evidence_hashes_rejects_non_regular_directory_entries(tmp_path):
    directory = tmp_path / "evidence"
    directory.mkdir()
    fifo = directory / "stream"
    os.mkfifo(fifo)
    with pytest.raises(RuntimeError, match="non-regular"):
        transaction._evidence_hashes(directory, Path("evidence"), "demo")


def test_retention_rejects_manifest_name_before_source_access(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("evidence.json",)
    )
    with pytest.raises(RuntimeError, match="retention manifest"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
        )


def test_retention_rejects_source_symlink_after_component_check(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    outside = child / "outside.json"
    outside.write_text("outside\n", encoding="utf-8")
    (child / "coverage.json").symlink_to(outside)
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("coverage.json",)
    )
    with patch.object(transaction, "_assert_no_symlink_components"):
        with pytest.raises(RuntimeError, match="declared evidence path is a symlink"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "demo-v1"},
                retain_logs=False, retain_artifacts=False,
            )


def test_retention_rejects_an_existing_evidence_destination(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "coverage.json").write_text("coverage\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("coverage.json",)
    )
    destination = (
        root / "demo" / "evidence" / "cmru-release" / "demo-v1" / "coverage.json"
    )
    real_exists = Path.exists

    def fake_exists(path):
        if Path(path) == destination:
            return True
        return real_exists(path)

    with patch.object(Path, "exists", autospec=True, side_effect=fake_exists):
        with pytest.raises(RuntimeError, match="evidence destination already exists"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "demo-v1"},
                retain_logs=False, retain_artifacts=False,
            )


def test_retention_rejects_a_dangling_evidence_root_symlink(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "coverage.json").write_text("coverage\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("coverage.json",)
    )
    evidence_parent = root / "demo" / "evidence" / "cmru-release"
    evidence_parent.mkdir(parents=True)
    (evidence_parent / "demo-v1").symlink_to(tmp_path / "missing-evidence", target_is_directory=True)
    with patch.object(transaction, "_assert_no_symlink_components"):
        with pytest.raises(RuntimeError, match="retained evidence destination already exists"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "demo-v1"},
                retain_logs=False, retain_artifacts=False,
            )


def test_retention_rejects_a_symlinked_evidence_file_destination(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "coverage.json").write_text("coverage\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("coverage.json",)
    )
    evidence_root = root / "demo" / "evidence" / "cmru-release" / "demo-v1"
    evidence_root.mkdir(parents=True)
    destination = evidence_root / "coverage.json"
    destination.symlink_to(tmp_path / "missing-coverage")
    real_exists = Path.exists

    def fake_exists(path):
        if Path(path) in {evidence_root, destination}:
            return False
        return real_exists(path)

    with patch.object(transaction, "_assert_no_symlink_components"):
        with patch.object(Path, "exists", autospec=True, side_effect=fake_exists):
            with pytest.raises(RuntimeError, match="evidence destination already exists"):
                transaction.retain_success_outputs(
                    root, workspace, {"demo": project}, {"demo": "demo-v1"},
                    retain_logs=False, retain_artifacts=False,
                )


def test_retention_rejects_non_regular_source_after_component_check(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    os.mkfifo(child / "stream")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("stream",)
    )
    with pytest.raises(RuntimeError, match="not a file/directory"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
        )


def test_retention_rolls_back_and_reports_cleanup_failure(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "one.json").write_text("one\n", encoding="utf-8")
    (child / "two.json").write_text("two\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("one.json", "two.json")
    )
    real_move = transaction.shutil.move
    real_rmtree = transaction.shutil.rmtree
    moves = 0

    def fail_second_move(source, target):
        nonlocal moves
        if Path(source).parent == child:
            moves += 1
            if moves == 2:
                raise OSError("simulated evidence move failure")
        return real_move(source, target)

    def fail_rollback_rmtree(path, *args, **kwargs):
        if Path(path).parent.name == "cmru-release":
            raise OSError("simulated rollback cleanup failure")
        return real_rmtree(path, *args, **kwargs)

    with patch.object(transaction.shutil, "move", side_effect=fail_second_move):
        with patch.object(transaction.shutil, "rmtree", side_effect=fail_rollback_rmtree):
            with pytest.raises(RuntimeError, match="retention rollback failed"):
                transaction.retain_success_outputs(
                    root, workspace, {"demo": project}, {"demo": "demo-v1"},
                    retain_logs=False, retain_artifacts=False,
                )


def test_retention_reports_original_move_error_when_parent_cleanup_fails(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "report.json").write_text("report\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("report.json",)
    )
    real_move = transaction.shutil.move
    real_rmtree = transaction.shutil.rmtree
    real_rmdir = Path.rmdir

    def fail_move(source, target):
        if Path(source).parent == child:
            raise OSError("simulated move failure")
        return real_move(source, target)

    def fail_rmdir(path):
        if Path(path).name in {"cmru-release", "evidence"}:
            raise OSError("simulated parent cleanup failure")
        return real_rmdir(path)

    with patch.object(transaction.shutil, "move", side_effect=fail_move):
        with patch.object(Path, "rmdir", autospec=True, side_effect=fail_rmdir):
            with pytest.raises(OSError, match="simulated move failure"):
                transaction.retain_success_outputs(
                    root, workspace, {"demo": project}, {"demo": "demo-v1"},
                    retain_logs=False, retain_artifacts=False,
                )


def test_retention_preserves_an_existing_evidence_parent_on_move_failure(tmp_path):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    child.mkdir(parents=True)
    (child / "report.json").write_text("report\n", encoding="utf-8")
    evidence_parent = root / "demo" / "evidence" / "cmru-release"
    evidence_parent.mkdir(parents=True)
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("report.json",)
    )

    def fail_move(source, target):
        if Path(source).parent == child:
            raise OSError("simulated move failure")
        return transaction.shutil.move(source, target)

    with patch.object(transaction.shutil, "move", side_effect=fail_move):
        with pytest.raises(OSError, match="simulated move failure"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "demo-v1"},
                retain_logs=False, retain_artifacts=False,
            )
    assert evidence_parent.is_dir()


def test_retention_does_not_remove_existing_evidence_root_when_evidence_is_discarded(
    tmp_path,
):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "release", "cmru/release/x", "a" * 40)
    child = workspace.path / "demo"
    (child / "logs").mkdir(parents=True)
    (child / "logs" / "step.log").write_text("log\n", encoding="utf-8")
    evidence_root = root / "demo" / "evidence" / "cmru-release" / "old"
    evidence_root.mkdir(parents=True)
    marker = evidence_root / "keep.txt"
    marker.write_text("keep\n", encoding="utf-8")
    project = SimpleNamespace(
        project_root=root / "demo", artifact_dirs=(), evidence_paths=("report.json",),
    )

    def fail_move(source, target):
        if Path(source) == child / "logs":
            raise OSError("simulated log move failure")
        return transaction.shutil.move(source, target)

    with patch.object(transaction.shutil, "move", side_effect=fail_move):
        with pytest.raises(OSError, match="simulated log move failure"):
            transaction.retain_success_outputs(
                root, workspace, {"demo": project}, {"demo": "old"},
                retain_logs=True, retain_artifacts=False, retain_evidence=False,
            )
    assert marker.read_text(encoding="utf-8") == "keep\n"


def test_drain_evidence_rollback_keeps_project_root_and_reports_boundary_refusal(
    monkeypatch, tmp_path,
):
    root = repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(
        root, tmp_path / "release", "cmru-release-drain", "a" * 40,
    )
    source = workspace.path / "demo" / "reports" / "gate.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"status":"PASS"}\n', encoding="utf-8")
    drain = tmp_path / "durable-drain"
    drain.mkdir()
    drain_project_root = drain / "demo"
    project = SimpleNamespace(
        project_root=root / "demo",
        artifact_dirs=(),
        evidence_paths=("reports",),
    )

    def fail_after_evidence_move(*_args, **_kwargs):
        raise OSError("simulated evidence manifest failure")

    monkeypatch.setattr(transaction, "_git", fail_after_evidence_move)
    with pytest.raises(OSError, match="simulated evidence manifest failure"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False,
            drain_root=drain,
        )

    assert drain_project_root.is_dir()
    assert source.is_file()
    assert not (drain_project_root / "evidence").exists()

    rollback_errors: list[Exception] = []
    transaction._remove_empty_evidence_parent_chain(
        Path("/"), drain_project_root, rollback_errors,
    )
    assert len(rollback_errors) == 1
    assert isinstance(rollback_errors[0], transaction.TransactionDirectoryRootError)
    assert "refusing to remove project boundary /" in str(rollback_errors[0])
