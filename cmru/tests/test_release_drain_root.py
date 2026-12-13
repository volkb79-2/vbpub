"""KI-158: successful release evidence survives removal of the caller worktree."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import transaction
from tests._git_isolation import git_isolation  # noqa: F401

pytestmark = pytest.mark.usefixtures("git_isolation")
BASE = "a" * 40


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    return result.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "demo").mkdir()
    (root / "demo" / "source.txt").write_text("source\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
         "commit", "-q", "-m", "initial")
    return root


def _sources(workspace: transaction.ReleaseWorkspace) -> tuple[Path, Path, Path]:
    child = workspace.path / "demo"
    (child / "logs").mkdir(parents=True)
    (child / "logs" / "release.log").write_text("release log\n", encoding="utf-8")
    (child / "dist").mkdir()
    (child / "dist" / "demo.whl").write_bytes(b"wheel")
    (child / "reports").mkdir()
    (child / "reports" / "gate.json").write_text('{"status":"PASS"}\n', encoding="utf-8")
    return child / "logs", child / "dist", child / "reports"


def test_linked_rel_worktree_drain_survives_outer_worktree_removal(tmp_path):
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    outer = tmp_path / "rel-nyxloom"
    _git(root, "worktree", "add", "-q", "-b", "rel-nyxloom", str(outer), base)
    internal = root / ".worktrees" / "cmru-release-drain"
    _git(root, "worktree", "add", "-q", "-b", "cmru-release-drain", str(internal), base)
    workspace = transaction.ReleaseWorkspace(
        outer, internal, "cmru-release-drain", base,
    )
    _sources(workspace)
    drain = tmp_path / "durable-release-evidence"
    drain.mkdir()
    project = SimpleNamespace(
        project_root=outer / "demo",
        artifact_dirs=("dist",),
        evidence_paths=("reports",),
    )

    retained = transaction.retain_success_outputs(
        outer, workspace, {"demo": project}, {"demo": "demo-v1"},
        retain_logs=True, retain_artifacts=True, drain_root=drain,
    )

    log_root = drain / "demo" / "logs" / "cmru-release" / "demo-v1"
    artifact_root = drain / "demo" / "artifacts" / "demo-v1"
    evidence_root = drain / "demo" / "evidence" / "cmru-release" / "demo-v1"
    assert retained == [log_root, artifact_root, evidence_root]
    assert (log_root / "release.log").read_text(encoding="utf-8") == "release log\n"
    assert (artifact_root / "dist" / "demo.whl").read_bytes() == b"wheel"
    assert (evidence_root / "reports" / "gate.json").is_file()

    release_manifest = json.loads((artifact_root / "release.json").read_text(encoding="utf-8"))
    assert release_manifest["source_commit"] == base
    assert release_manifest["artifacts"][0]["files"][0]["sha256"] == hashlib.sha256(
        b"wheel"
    ).hexdigest()
    evidence_manifest = json.loads((evidence_root / "evidence.json").read_text(encoding="utf-8"))
    assert evidence_manifest["source_commit"] == base
    assert evidence_manifest["paths"][0]["files"][0]["path"] == "reports/gate.json"
    assert not (outer / "demo" / "logs" / "cmru-release" / "demo-v1").exists()
    assert not (internal / "demo" / "logs").exists()
    assert not (internal / "demo" / "dist").exists()
    assert not (internal / "demo" / "reports").exists()

    _git(root, "worktree", "remove", "--force", str(outer))
    assert not outer.exists()
    assert log_root.is_dir() and artifact_root.is_dir() and evidence_root.is_dir()
    assert not (outer / "demo" / "logs" / "cmru-release" / "demo-v1").exists()


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("absent", "drain root is absent"), ("inside-caller", "outside the caller worktree"),
        ("inside-internal", "outside the internal release transaction"),
        ("symlink-escape", "path is or crosses a symlink"),
        ("occupied", "retained log destination already exists"),
    ],
)
def test_drain_refusals_happen_before_the_affected_source_move(tmp_path, fault, message):
    root = _repo(tmp_path)
    internal = tmp_path / "internal"
    _git(root, "worktree", "add", "-q", "-b", "cmru-release-refusal", str(internal), "main")
    workspace = transaction.ReleaseWorkspace(root, internal, "cmru-release-refusal",
                                             _git(root, "rev-parse", "HEAD"))
    source_logs, _dist, _reports = _sources(workspace)
    project = SimpleNamespace(project_root=root / "demo")
    drain = tmp_path / "drain"
    drain.mkdir()
    if fault == "absent":
        drain = tmp_path / "missing-drain"
    elif fault == "inside-caller":
        drain = root / "archive"
        drain.mkdir()
    elif fault == "inside-internal":
        drain = internal / "archive"
        drain.mkdir()
    elif fault == "symlink-escape":
        (drain / "demo").mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        (drain / "demo" / "logs").symlink_to(outside, target_is_directory=True)
    elif fault == "occupied":
        occupied = drain / "demo" / "logs" / "cmru-release" / "demo-v1"
        occupied.mkdir(parents=True)
        (occupied / "old.log").write_text("old\n", encoding="utf-8")

    with pytest.raises(transaction.RefusedBeforeChange, match=message):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=False, drain_root=drain,
        )

    assert (source_logs / "release.log").is_file()


def test_drain_root_is_a_single_existing_directory(tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, root / "internal", "cmru-release-x", BASE)
    _sources(workspace)
    drain_file = tmp_path / "drain-file"
    drain_file.write_text("not a directory\n", encoding="utf-8")
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(transaction.RefusedBeforeChange, match="not a directory"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=False, drain_root=drain_file,
        )
    assert (workspace.path / "demo" / "logs" / "release.log").is_file()


def test_drain_root_may_not_itself_be_a_symlink(tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, root / "internal", "cmru-release-x", BASE)
    _sources(workspace)
    real = tmp_path / "real-drain"
    real.mkdir()
    link = tmp_path / "linked-drain"
    link.symlink_to(real, target_is_directory=True)
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(transaction.RefusedBeforeChange, match="path is or crosses a symlink"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=False, drain_root=link,
        )
    assert (workspace.path / "demo" / "logs" / "release.log").is_file()


def test_relative_drain_root_resolves_against_the_callers_cwd(monkeypatch, tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, root / "internal", "cmru-release-x", BASE)
    _sources(workspace)
    drain = tmp_path / "relative-drain"
    drain.mkdir()
    monkeypatch.chdir(tmp_path)
    project = SimpleNamespace(project_root=root / "demo")

    retained = transaction.retain_success_outputs(
        root, workspace, {"demo": project}, {"demo": "demo-v1"},
        retain_logs=True, retain_artifacts=False, drain_root=Path("relative-drain"),
    )

    assert retained == [drain / "demo" / "logs" / "cmru-release" / "demo-v1"]
    assert retained[0].joinpath("release.log").is_file()
    assert not (workspace.path / "demo" / "logs").exists()


def test_default_retention_entry_with_no_results_returns_an_empty_list(tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, root / "internal", "cmru-release-x", BASE)

    retained = transaction.retain_success_outputs(
        root, workspace, {}, {},
        retain_logs=True, retain_artifacts=True, retain_evidence=True,
    )

    assert retained == []


def test_preflight_resolved_drain_root_is_reused_without_resolution(monkeypatch, tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "internal", "cmru-release-x", BASE)
    _sources(workspace)
    drain = (tmp_path / "durable-drain")
    drain.mkdir()
    monkeypatch.setattr(
        transaction, "_resolve_release_drain_root",
        lambda *_args, **_kwargs: pytest.fail("the validated root was resolved twice"),
    )
    project = SimpleNamespace(project_root=root / "demo")

    retained = transaction.retain_success_outputs(
        root, workspace, {"demo": project}, {"demo": "demo-v1"},
        retain_logs=True, retain_artifacts=False,
        drain_root=drain, drain_root_resolved=True,
    )

    assert retained == [drain / "demo" / "logs" / "cmru-release" / "demo-v1"]
    assert retained[0].joinpath("release.log").is_file()


def test_preflight_resolved_drain_root_must_be_absolute(tmp_path):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "internal", "cmru-release-x", BASE)
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(RuntimeError, match="must be absolute"):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False, retain_evidence=False,
            drain_root=Path("relative-drain"), drain_root_resolved=True,
        )


def test_drain_root_inspection_oserror_is_refused_with_the_inspection_result(
    monkeypatch, tmp_path,
):
    root = _repo(tmp_path)
    drain = tmp_path / "drain"
    drain.mkdir()

    def fail_resolve(_path, *_args, **_kwargs):
        raise OSError("simulated drain-root inspection failure")

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(transaction.RefusedBeforeChange) as caught:
        transaction._resolve_release_drain_root(root, drain)

    message = str(caught.value)
    assert f"cannot inspect release drain root {drain}" in message
    assert "simulated drain-root inspection failure" in message


def test_drain_root_inside_the_internal_transaction_is_refused_before_its_source_move(
    tmp_path,
):
    root = _repo(tmp_path)
    internal = tmp_path / "internal"
    _git(root, "worktree", "add", "-q", "-b", "cmru-release-inside",
         str(internal), "main")
    workspace = transaction.ReleaseWorkspace(
        root, internal, "cmru-release-inside", _git(root, "rev-parse", "HEAD"),
    )
    source_logs, _dist, _reports = _sources(workspace)
    drain = internal / "durable-release-evidence"
    drain.mkdir()
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(transaction.RefusedBeforeChange) as caught:
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=True, retain_artifacts=False, drain_root=drain,
        )

    message = str(caught.value)
    assert "outside the internal release transaction worktree" in message
    assert f"transaction={internal.resolve()}" in message
    assert f"drain={drain.resolve()}" in message
    assert (source_logs / "release.log").is_file()


@pytest.mark.parametrize(
    ("immutable_id", "message"),
    [
        (None, "release result has no immutable ID"),
        ("../demo-v1", "release result is not a safe immutable coordinate"),
    ],
)
def test_retention_requires_a_safe_immutable_result_coordinate(
    tmp_path, immutable_id, message,
):
    root = _repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(root, tmp_path / "internal", "cmru-release-x", BASE)
    project = SimpleNamespace(project_root=root / "demo")

    with pytest.raises(RuntimeError, match=message):
        transaction.retain_success_outputs(
            root, workspace, {"demo": project}, {"demo": immutable_id},
            retain_logs=False, retain_artifacts=False, retain_evidence=False,
        )


def test_retention_refuses_project_root_outside_the_selected_workspace(tmp_path):
    selected = tmp_path / "selected"
    selected.mkdir()
    internal = tmp_path / "internal"
    workspace = transaction.ReleaseWorkspace(selected, internal, "cmru-release-x", BASE)
    project_root = tmp_path / "outside" / "demo"
    project_root.mkdir(parents=True)
    project = SimpleNamespace(project_root=project_root)

    with pytest.raises(RuntimeError) as caught:
        transaction.retain_success_outputs(
            selected, workspace, {"demo": project}, {"demo": "demo-v1"},
            retain_logs=False, retain_artifacts=False, retain_evidence=False,
        )

    assert str(caught.value) == (
        f"demo: project_root is outside the selected Git workspace "
        f"{selected}: {project_root.resolve()}"
    )
