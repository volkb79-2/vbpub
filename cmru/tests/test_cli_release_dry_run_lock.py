"""KI-254: a read-only ``cmru release --dry-run`` must not take the release lock.

The exclusive ``release_lock`` serializes mutating release transactions. A dry-run
is a read-only preview (it creates and removes only its own disposable candidate),
so it must plan while another release holds the lock, while a real release still
refuses with exit 4.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from cmru import cli, transaction


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "test")
    (repo / "README.md").write_text("fixture\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "initial")
    return repo


@pytest.fixture(autouse=True)
def _release_preflight_fakes(monkeypatch):
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setattr(
        cli.transaction, "source_git_root_for_projects",
        lambda root, _projects: root,
    )
    monkeypatch.setattr(
        cli.transaction, "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        lambda _root, _base, project, **_kwargs: getattr(project, "git_tag", True),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config, _configs, names, **_kwargs: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
    monkeypatch.setattr(cli, "_read_origin_tag_refs", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        cli.transaction, "write_release_tag_snapshot", lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        cli.transaction, "clear_plan_refused", lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        cli.transaction, "read_release_promotion_failure", lambda *_args, **_kwargs: None,
    )


def _launcher_fixture(monkeypatch, tmp_path):
    repo = _git_repo(tmp_path)
    project = cli.ProjectConfig(
        "alpha", {}, {}, project_root=tmp_path / "alpha", prefix="alpha-v",
        github_token="token",
    )
    loaded = (
        repo, {"alpha": project}, ["alpha"], ["alpha"], ["alpha"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(
        repo, tmp_path / "candidate", "cmru-release-test", "a" * 40,
    )
    calls = []
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args: {})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_a, **_k: "a" * 40)
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda *_a, **_k: transaction.MainDivergence(),
    )
    monkeypatch.setattr(
        cli.transaction, "create_workspace", lambda *_a, **_k: workspace,
    )
    monkeypatch.setattr(cli.transaction, "run_child", lambda *_a, **_k: 0)
    monkeypatch.setattr(cli.transaction, "plan_was_refused", lambda *_a: False)
    monkeypatch.setattr(cli.transaction, "backup_was_pushed", lambda *_a: False)
    monkeypatch.setattr(cli.transaction, "read_release_results", lambda *_a: {})
    monkeypatch.setattr(
        cli.transaction, "retain_success_outputs", lambda *_a, **_k: [],
    )
    monkeypatch.setattr(
        cli.transaction, "remove_workspace",
        lambda ws: calls.append(("remove", ws.branch)),
    )
    monkeypatch.setattr(
        cli.transaction, "forget_release_scope",
        lambda _root, ws: calls.append(("forget", ws.branch)),
    )
    monkeypatch.setattr(
        cli, "_record_release_controller_identity",
        lambda _phase: {
            "version": "0", "wheel_sha256": "0", "distribution_sha256": "0",
        },
    )
    return repo, workspace, calls


def test_release_dry_run_plans_while_the_exclusive_release_lock_is_held(
    monkeypatch, tmp_path, capsys,
):
    repo, workspace, calls = _launcher_fixture(monkeypatch, tmp_path)
    with transaction.release_lock(repo):
        status = cli.main([
            "release", "alpha", "--from-origin-main", "--dry-run",
            "--config", str(tmp_path / "cmru.toml"),
        ])
    assert status == 0
    output = capsys.readouterr().out
    assert "Release preview complete" in output
    assert calls == [
        ("remove", workspace.branch), ("forget", workspace.branch),
    ]


def test_real_release_still_refuses_while_the_exclusive_lock_is_held(
    monkeypatch, tmp_path, capsys,
):
    repo, _workspace, calls = _launcher_fixture(monkeypatch, tmp_path)
    with transaction.release_lock(repo):
        status = cli.main([
            "release", "alpha", "--from-origin-main",
            "--config", str(tmp_path / "cmru.toml"),
        ])
    assert status == 4
    captured = capsys.readouterr()
    assert "Another cmru release transaction is already running" in (
        captured.out + captured.err
    )
    assert calls == []
