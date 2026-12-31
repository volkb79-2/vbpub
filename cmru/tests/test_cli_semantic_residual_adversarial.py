from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, transaction
from cmru.credential_handoff import CredentialHandoff


def _config(tmp_path, project):
    return (
        tmp_path, {project.name: project}, [project.name], [project.name], [],
        "project-first", {}, cli.CleanupConfig([], [], [], []),
        cli.GitHubConfig("owner", "repo", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )


def test_build_refuses_uncommitted_snapshot_before_fetch_or_workspace(monkeypatch, tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", build_step="build")
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: _config(tmp_path, project))
    monkeypatch.setattr(cli.transaction, "project_git_family_groups", lambda root, projects: {root: list(projects)})
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {"demo": ["demo/input.py"]})
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: (_ for _ in ()).throw(AssertionError("fetch")))
    exc = cli.main(["build", "--config", str(tmp_path / "cmru.toml"), "demo"])
    assert exc == 4  # refused before anything changed (W2-INTEG C7), not "failed after start"


def test_build_success_runs_child_retains_outputs_and_reports_cleanup_command(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli.rollout, "run_post_transaction", lambda *_a, **_kw: pytest.fail("absent rollout invoked"))
    project = cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", build_step="build")
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: _config(tmp_path, project))
    monkeypatch.setattr(cli.transaction, "project_git_family_groups", lambda root, projects: {root: list(projects)})
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/build/abc", "a" * 40)
    calls = []
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(cli.transaction, "local_head_commit", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(cli.transaction, "local_head_branch", lambda *_, **__: None)
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config, _configs, names, **_kwargs: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )
    monkeypatch.setattr(cli.transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *args, **kwargs: workspace)
    monkeypatch.setattr(cli.transaction, "run_child", lambda w, args, **kwargs: calls.append((w, args, kwargs)) or 0)
    retained = [tmp_path / "demo" / "artifacts" / "build-1"]
    monkeypatch.setattr(cli.transaction, "retain_successful_build_outputs", lambda *args, **_kw: retained)
    monkeypatch.setattr(cli.transaction, "validate_retained_build_output", lambda *_args: {"manifest": {"publication": "eligible"}})
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda w: calls.append(("removed", w)))
    exc = cli.main(["build", "--config", str(tmp_path / "cmru.toml"), "demo"])
    assert exc == 0
    assert calls[0][1] == ["demo", "--config", "cmru.toml"]
    assert calls[0][2] == {
        "verb": "build", "project_names": ["demo"],
        "credentials": CredentialHandoff(root="token", projects={"demo": ""}),
    }
    assert calls[-1] == ("removed", workspace)
    output = capsys.readouterr().out
    assert "cmru publish demo" in output
    assert "--delete-build-output build-1 --yes" in output


def test_build_runs_configured_rollout_after_retention(monkeypatch, tmp_path, capsys):
    project = replace(
        cli.ProjectConfig("demo", {}, {}, project_root=tmp_path / "demo", build_step="build"),
        auto_install={"after_build": ("venv:/opt/mdt/venv",)},
    )
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: _config(tmp_path, project))
    monkeypatch.setattr(cli.transaction, "project_git_family_groups", lambda root, projects: {root: list(projects)})
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/build/abc", "a" * 40)
    monkeypatch.setattr(cli.transaction, "fetch_origin_main", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(cli.transaction, "local_head_commit", lambda *_, **__: "b" * 40)
    monkeypatch.setattr(cli.transaction, "local_head_branch", lambda *_, **__: None)
    monkeypatch.setattr(cli, "_project_config_paths_at_snapshot", lambda _root, _base, _config, _configs, names, **_kw: {
        name: Path(name) / "cmru.toml" for name in names
    })
    monkeypatch.setattr(cli.transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *_, **__: workspace)
    monkeypatch.setattr(cli.transaction, "run_child", lambda *_, **__: 0)
    retained = [tmp_path / "demo/artifacts/build-1"]
    order = []
    monkeypatch.setattr(cli.transaction, "retain_successful_build_outputs", lambda *_, **__: order.append("retained") or retained)
    monkeypatch.setattr(cli.transaction, "validate_retained_build_output", lambda *_: {"manifest": {"publication": "eligible"}})
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *_: order.append("removed"))
    def fake_rollout(configs, names, paths, coordinates, *, channel, commit):
        order.append("rollout")
        assert configs == {"demo": project} and names == ["demo"]
        assert paths == retained and coordinates == {"demo": "build-1"}
        assert (channel, commit) == ("internal", "b" * 40)
        return [{"name": "demo", "status": "DEGRADED", "error": "install refused"}]
    monkeypatch.setattr(cli.rollout, "run_post_transaction", fake_rollout)
    assert cli.main(["build", "--config", str(tmp_path / "cmru.toml"), "demo"]) == 0
    assert order == ["retained", "rollout", "removed"]
    assert "post-transaction rollout DEGRADED: install refused" in capsys.readouterr().out


def test_rollout_reporter_names_current_verified_and_degraded(monkeypatch):
    messages = []
    monkeypatch.setattr(cli, "log_info", lambda message: messages.append(("info", message)))
    monkeypatch.setattr(cli, "log_warn", lambda message: messages.append(("warn", message)))
    cli._report_rollout_outcomes([
        {"name": "demo", "status": "already current"},
        {"name": "other", "status": "ok", "evidence": "/evidence/other.json"},
        {"name": "broken", "status": "DEGRADED", "error": "hook failed"},
    ])
    assert messages == [
        ("info", "demo: local installation already current; nothing written"),
        ("info", "other: post-transaction rollout verified; evidence: /evidence/other.json"),
        ("warn", "broken: post-transaction rollout DEGRADED: hook failed"),
    ]


def test_isolated_build_requires_declared_artifact_step_and_orders_prepare_gate_build(monkeypatch, tmp_path):
    missing = cli.ProjectConfig("missing", {}, {}, build_step="")
    with pytest.raises(RuntimeError, match="build_step is absent"):
        cli._run_isolated_build_projects(tmp_path, {"missing": missing}, ["missing"])

    project = cli.ProjectConfig("demo", {}, {}, build_step="build", runner_steps={"prepare": [], "run-tests": [], "build": []})
    seen = []
    monkeypatch.setattr(cli, "_run_project_steps", lambda root, configs, names, phases: seen.append(phases))
    cli._run_isolated_build_projects(tmp_path, {"demo": project}, ["demo"])
    assert seen == [["prepare", "run-tests", "build"]]


def test_worktrees_dispatch_reports_empty_and_prunable_records(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_current_git_root", lambda: Path("/repo"))
    monkeypatch.setattr(cli.transaction, "list_cmru_workspaces", lambda _: [])
    cli.main(["worktrees"])
    assert "No retained CMRU" in capsys.readouterr().out

    workspace = transaction.ReleaseWorkspace(
        Path("/repo"), Path("/missing"), "cmru/release/x", "a" * 40,
        is_prunable=True,
    )
    monkeypatch.setattr(cli.transaction, "list_cmru_workspaces", lambda _: [workspace])
    cli.main(["worktrees"])
    output = capsys.readouterr().out
    assert "action: withheld" in output

    workspace = transaction.ReleaseWorkspace(
        Path("/repo"), Path("/repo/.worktrees/cmru-release-demo"),
        "cmru-release-demo", "a" * 40,
    )
    monkeypatch.setattr(cli.transaction, "list_cmru_workspaces", lambda _: [workspace])
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_workspace",
        lambda _root, _workspace: ["demo"],
    )
    cli.main(["worktrees"])
    output = capsys.readouterr().out
    assert "project scope: demo" in output
    assert "resume: cmru release demo" in output
    assert "repeat the same --config PATH" in output


def test_worktrees_legacy_scope_advice_requires_target_and_external_config(monkeypatch, tmp_path, capsys):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "foreign-namespace" / "missing",
        "cmru-release-20261001_000000-demo-abcdef", "a" * 40,
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(cli.transaction, "list_cmru_workspaces", lambda _root: [workspace])
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_workspace",
        lambda _root, _workspace: None,
    )
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_path",
        lambda _path: (_ for _ in ()).throw(AssertionError("must not inspect listed path")),
    )

    cli.main(["worktrees"])

    output = capsys.readouterr().out
    assert "project scope: missing" in output
    assert "pass its explicit target" in output
    assert "repeat the original external --config PATH" in output
    assert "resume: cmru release" not in output


def test_worktrees_unreadable_scope_withholds_resume(monkeypatch, tmp_path, capsys):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "foreign-namespace" / "missing",
        "cmru-release-20261001_000000-demo-abcdef", "a" * 40,
    )
    monkeypatch.setattr(cli, "_current_git_root", lambda: tmp_path)
    monkeypatch.setattr(cli.transaction, "list_cmru_workspaces", lambda _root: [workspace])
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_workspace",
        lambda _root, _workspace: (_ for _ in ()).throw(RuntimeError("unreadable")),
    )

    cli.main(["worktrees"])

    output = capsys.readouterr().out
    assert "project scope: unreadable" in output
    assert "resume: withheld" in output
