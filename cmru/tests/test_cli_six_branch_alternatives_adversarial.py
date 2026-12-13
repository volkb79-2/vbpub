from types import SimpleNamespace

import pytest

from cmru import cli, transaction, version


def _config(tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v", github_token="token")
    return (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )


def test_cleanup_project_with_no_step_or_deletions_is_safe_noop(monkeypatch, tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, prefix=None, github_token="token")
    github = cli.GitHubConfig("o", "r", "token", "user")
    monkeypatch.setattr(cli, "resolve_versions_from_git", lambda *_: None)
    monkeypatch.setattr(cli, "github_for_project", lambda *args: github)
    monkeypatch.setattr(cli, "apply_project_release_env", lambda *args: None)
    cli.run_cleanup_verb(tmp_path, {"demo": project}, ["demo"], cli.CleanupConfig([], [], [], []), github, cli.ReleaseEnvConfig({}, None), None, False)


def test_cleanup_prefixed_project_with_no_deletions_skips_commit(monkeypatch, tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v", github_token="token")
    github = cli.GitHubConfig("o", "r", "token", "user")
    monkeypatch.setattr(cli, "resolve_versions_from_git", lambda *_: None)
    monkeypatch.setattr(cli, "github_for_project", lambda *args: github)
    monkeypatch.setattr(cli, "apply_project_release_env", lambda *args: None)
    monkeypatch.setattr(cli, "cleanup_project_releases_and_tags", lambda *args, **_kwargs: [])
    monkeypatch.setattr(cli, "_latest_version_for_prefix", lambda *args, **_kwargs: "1.0.0")
    monkeypatch.setattr(cli, "cleanup_project_step", lambda *args, **kwargs: False)
    monkeypatch.setattr(cli, "cleanup_commit_deletions", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("commit")))
    cli.run_cleanup_verb(tmp_path, {"demo": project}, ["demo"], cli.CleanupConfig([], [], [], []), github, cli.ReleaseEnvConfig({}, None), None, False)


def test_sequential_no_tag_no_build_skips_build_and_checkpoints(monkeypatch, tmp_path):
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v", git_tag=True)
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/release/x", "a" * 40)
    monkeypatch.setattr(transaction, "write_release_progress", lambda *args: None)
    monkeypatch.setattr(transaction, "clear_release_promotion_failure", lambda *_a, **_k: None)
    monkeypatch.setattr(transaction, "start_untagged_publication_record", lambda *a: None)
    monkeypatch.setattr(transaction, "mark_untagged_publication_started", lambda *a: None)
    monkeypatch.setattr(cli, "apply_project_release_env", lambda *args: None)
    monkeypatch.setattr(cli, "_prepare_release_projects", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_run_release_gates", lambda *args, **_kw: None)
    monkeypatch.setattr(transaction, "promote_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(transaction, "push_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(version, "release_cmd", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_tag_on_head", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_run_project_steps", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("build")))
    monkeypatch.setattr(cli, "_git", lambda *args, **kwargs: "b" * 40)
    monkeypatch.setattr(cli, "_assert_release_gate_source_matches_commit", lambda *_a, **_k: None)
    assert cli._release_projects_sequentially(tmp_path, {"demo": project}, workspace, ["demo"], github_config=cli.GitHubConfig("o", "r", "t", "user"), env_config=cli.ReleaseEnvConfig({}, None), no_build=True) == []


def test_worktrees_withholds_action_for_prunable_registration(monkeypatch, tmp_path, capsys):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "missing", "cmru/release/x", "a" * 40,
        is_prunable=True,
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(transaction, "list_cmru_workspaces", lambda _: [workspace])
    cli.main(["worktrees"])
    output = capsys.readouterr().out
    assert "action: withheld" in output
    assert "Git marks this worktree registration prunable" in output


def test_worktrees_withholds_build_discard_for_prunable_registration(
    monkeypatch, tmp_path, capsys
):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "build", "cmru-build-abc", "a" * 40,
        is_prunable=True,
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(transaction, "list_cmru_workspaces", lambda _: [workspace])

    cli.main(["worktrees"])

    output = capsys.readouterr().out
    assert "action: withheld" in output
    assert "--discard-build-worktree" not in output


def test_worktrees_unknown_purpose_prunable_path_reports_registration_state(monkeypatch, tmp_path, capsys):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "missing", "cmru/other/x", "a" * 40,
        is_prunable=True,
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(transaction, "list_cmru_workspaces", lambda _: [workspace])
    cli.main(["worktrees"])
    assert "action: withheld" in capsys.readouterr().out


def test_worktrees_unknown_purpose_existing_path_has_no_action_hint(monkeypatch, tmp_path, capsys):
    path = tmp_path / "existing"
    path.mkdir()
    workspace = transaction.ReleaseWorkspace(
        tmp_path, path, "cmru/other/x", "a" * 40, is_prunable=False
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(transaction, "list_cmru_workspaces", lambda _: [workspace])
    cli.main(["worktrees"])
    assert "other: cmru/other/x" in capsys.readouterr().out


def test_status_without_project_delegates_all_ordered_projects(monkeypatch, tmp_path):
    config = _config(tmp_path)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "project_git_family_groups", lambda root, projects: {root: list(projects)})
    seen = []
    monkeypatch.setattr(version, "status_cmd", lambda *args, **kwargs: seen.append(args[1]))
    monkeypatch.setattr(cli.transaction, "is_transaction_child", lambda _root: True)
    cli.main(["status", "--config", str(tmp_path / "cmru.toml")])
    assert len(seen) == 1
    assert seen[0]["demo"].name == "demo"
    assert seen[0]["demo"].project_root == tmp_path


def test_release_dry_run_without_project_filters_detected_projects(monkeypatch, tmp_path):
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)
    config = _config(tmp_path)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setenv(transaction.BRANCH_ENV, "cmru/release/x")
    monkeypatch.setenv(transaction.BASE_ENV, "a" * 40)
    monkeypatch.setattr(version, "detect_changed_projects", lambda *args, **kwargs: [("demo", "changed")])
    calls = []
    monkeypatch.setattr(version, "release_cmd", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(cli.transaction, "is_transaction_child", lambda _root: True)
    cli.main(["release", "--dry-run", "--config", str(tmp_path / "cmru.toml")])
    (forwarded,) = calls
    # The dry-run preview is told the full registry (scope names) as well.
    assert set(forwarded.pop("known_projects")) == {"demo"}
    assert forwarded.pop("known_project_names") is None
    assert forwarded == {"minor": False, "major": False, "set_version": None, "dry_run": True}


def test_release_dry_run_project_filter_applies_to_detected_projects(monkeypatch, tmp_path):
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setenv(transaction.BRANCH_ENV, "cmru-release-test")
    monkeypatch.setenv(transaction.BASE_ENV, "a" * 40)
    config = _config(tmp_path)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(version, "detect_changed_projects", lambda *args, **kwargs: [("demo", "changed")])
    calls = []
    monkeypatch.setattr(version, "release_cmd", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(cli.transaction, "is_transaction_child", lambda _root: True)
    cli.main(["release", "--dry-run", "demo", "--config", str(tmp_path / "cmru.toml")])
    assert "project_filter" not in calls[0]
