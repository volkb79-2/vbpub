from contextlib import nullcontext
from pathlib import Path

import pytest

from cmru import cli, transaction


def test_build_warns_when_local_main_is_behind_but_uses_fetched_origin(monkeypatch, tmp_path, capsys):
    project = cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", build_step="build")
    config = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/build/x", "b" * 40)
    retained = [tmp_path / "demo" / "artifacts" / "build-id"]
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config, _configs, names, **_kwargs: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda *_, **__: transaction.MainDivergence(behind=2),
    )
    workspace_args = {}
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *args, **kwargs: workspace_args.update(kwargs) or workspace)
    child = []
    monkeypatch.setattr(cli.transaction, "run_child", lambda *args, **kwargs: child.append(args) or 0)
    monkeypatch.setattr(cli.transaction, "retain_successful_build_outputs", lambda *args, **_kw: retained)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *args: None)
    exc = cli.main(["build", "demo", "--from-origin-main", "--config", str(tmp_path / "cmru.toml")])
    assert exc == 0
    assert child
    assert workspace_args == {
        "base": "b" * 40, "purpose": "build", "scope": "demo",
        "source_git_root": tmp_path, "source_mode": "origin-main",
        "upstream_ref": None,
    }
    output = capsys.readouterr().out
    assert "2 commit(s) behind origin/main" in output
    assert "uses fetched origin/main bbbbbbbbbbbb" in output
    assert "--from-origin-main builds the fetched origin/main snapshot itself" in output
