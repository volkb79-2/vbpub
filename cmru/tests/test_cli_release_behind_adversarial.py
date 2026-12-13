from contextlib import nullcontext
from pathlib import Path

import pytest

from cmru import cli, transaction
from cmru.credential_handoff import CredentialHandoff


@pytest.fixture(autouse=True)
def fake_release_preflight(monkeypatch):
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setattr(cli.transaction, "backup_was_pushed", lambda *_args: False)
    monkeypatch.setattr(cli.transaction, "read_release_results", lambda *_args: {})
    monkeypatch.setattr(cli.transaction, "source_git_root_for_projects", lambda root, _projects: root)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(cli, "_read_origin_tag_refs", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(cli.transaction, "write_release_tag_snapshot", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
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
    monkeypatch.setattr(cli.transaction, "clear_plan_refused", lambda *_args: None)


def test_release_uses_fetched_origin_and_moved_config_path_when_local_main_is_behind(
    monkeypatch, tmp_path, capsys,
):
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path / "old" / "demo",
        prefix="demo-v", github_token="token",
    )
    config = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "b" * 40)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.orchestration.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda *_, **__: transaction.MainDivergence(behind=1),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda *_args, **_kwargs: {"demo": Path("new/demo/cmru.toml")},
    )
    workspace_args = {}
    handed = []
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *args, **kwargs: workspace_args.update(kwargs) or workspace)
    monkeypatch.setattr(
        cli.transaction, "run_child",
        lambda *args, **kwargs: handed.append(kwargs.get("credentials")) or 0,
    )
    monkeypatch.setattr(cli.transaction, "remove_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *args, **kwargs: transaction._SyncLocalMainResult(True),
    )
    exc = cli.main([
            "release", "demo", "--from-origin-main",
            "--config", str(tmp_path / "cmru.orchestration.toml"),
            "--discard", "logs", "--discard", "artifacts",
        ])
    assert exc == 0
    assert workspace_args == {
        "base": "b" * 40,
        "scope": "demo",
        "source_git_root": tmp_path,
        "git_auth": cli.GitHubGitAuth(owner="o", repo="r", token="token"),
        "require_remote_branch_absent": False,
        "feature_source": False,
        "source_mode": "origin-main",
    }
    # The parent hands its already-resolved credential to the child; it copies
    # no secret file into the release worktree.
    assert handed == [CredentialHandoff(root="token", projects={"demo": "token"})]
    output = capsys.readouterr().out
    assert "1 commit(s) behind origin/main" in output
    assert "Release transaction complete" in output


def test_release_ref_flag_overrides_the_ahead_of_origin_comparison_ref(monkeypatch, tmp_path):
    # KI-20: --ref reaches the divergence report instead of the default
    # local "main" -- proves the CLI flag actually threads through, not just
    # that the function itself accepts a ref kwarg (already unit-tested).
    project = cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v", github_token="token")
    config = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "b" * 40)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    seen_refs = []
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda _root, **kwargs: seen_refs.append(kwargs.get("ref")) or transaction.MainDivergence(),
    )
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *args, **kwargs: workspace)
    monkeypatch.setattr(cli.transaction, "run_child", lambda *args, **kwargs: 0)
    monkeypatch.setattr(cli.transaction, "remove_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *args, **kwargs: transaction._SyncLocalMainResult(True),
    )
    exc = cli.main([
            "release", "demo", "--from-origin-main", "--config", str(tmp_path / "cmru.toml"),
            "--discard", "logs", "--discard", "artifacts",
            "--ahead-check-ref", "origin/main",
        ])
    assert exc == 0
    assert seen_refs == ["origin/main"]


def test_release_ref_flag_defaults_to_main_when_omitted(monkeypatch, tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v", github_token="token")
    config = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "b" * 40)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    seen_refs = []
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda _root, **kwargs: seen_refs.append(kwargs.get("ref")) or transaction.MainDivergence(),
    )
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *args, **kwargs: workspace)
    monkeypatch.setattr(cli.transaction, "run_child", lambda *args, **kwargs: 0)
    monkeypatch.setattr(cli.transaction, "remove_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *args, **kwargs: transaction._SyncLocalMainResult(True),
    )
    exc = cli.main([
            "release", "demo", "--from-origin-main", "--config", str(tmp_path / "cmru.toml"),
            "--discard", "logs", "--discard", "artifacts",
        ])
    assert exc == 0
    assert seen_refs == ["main"]


def test_a_relative_project_root_is_scoped_against_the_git_root(tmp_path, monkeypatch):
    # KI-238: a relative project_root must be joined to the Git root, exactly
    # as _uncommitted_release_paths does; resolving it against the process cwd
    # would silently drop every released path and turn a "touches the released
    # project" warning into a misleading "touches no released project" one.
    project = cli.ProjectConfig("demo", {}, {}, project_root=Path("demo"), prefix="demo-v")
    seen = {}
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda _root, **kwargs: seen.update(kwargs) or transaction.MainDivergence(),
    )
    assert cli._project_relative_roots(tmp_path, {"demo": project}, ["demo"]) == ["demo"]
    assert seen == {}
    # Positive control: the absolute spelling of the same root agrees.
    absolute = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v",
    )
    assert cli._project_relative_roots(tmp_path, {"demo": absolute}, ["demo"]) == ["demo"]


def test_a_project_root_outside_the_git_root_contributes_no_path(tmp_path):
    outside = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path.parent / "elsewhere", prefix="demo-v",
    )
    assert cli._project_relative_roots(tmp_path, {"demo": outside}, ["demo"]) == []
    assert cli._project_relative_roots(tmp_path, {}, ["ghost"]) == []
