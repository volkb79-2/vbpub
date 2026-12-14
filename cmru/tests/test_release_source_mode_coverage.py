"""Focused witnesses for release-source validation and recovery records."""
from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, transaction


def _workspace(tmp_path: Path, *, labels=None, branch="cmru-release-test"):
    root = tmp_path / "repo"
    root.mkdir(parents=True, exist_ok=True)
    context = SimpleNamespace(
        workspace_id="workspace-id",
        namespace=SimpleNamespace(labels=labels),
    )
    return root, transaction.ReleaseWorkspace(
        root, root / ".worktrees" / branch, branch, "a" * 40, context,
    )


def test_release_source_selectors_refuse_modes_outside_the_closed_vocabulary(tmp_path):
    with pytest.raises(ValueError, match="unsupported default release source mode"):
        cli._release_source_commit(tmp_path, "unknown", git_auth=None)
    with pytest.raises(ValueError, match="unsupported default release source mode"):
        cli._preflight_multi_family_release_tag_support(
            tmp_path, {}, (), config_path=tmp_path / "cmru.toml",
            git_auth=None, source_mode="unknown",
        )
    with pytest.raises(ValueError, match="unknown snapshot source mode"):
        cli._snapshot_source_name(tmp_path, "a" * 40, source_mode="unknown")


def test_release_launcher_refuses_two_explicit_source_selectors_before_work(tmp_path):
    with pytest.raises(cli.UsageRefusal, match="select different release sources"):
        cli._release_launcher(
            [], SimpleNamespace(from_worktree=True, from_origin_main=True, resume=None),
            tmp_path / "cmru.toml", tmp_path, {}, {}, [], [], None, None, None,
            github_config=cli.GitHubConfig("owner", "repo", "token", "user"),
        )


def _install_resume_launcher(monkeypatch, tmp_path, *, recorded_mode):
    config_path = tmp_path / "cmru.toml"
    config_path.write_text("", encoding="utf-8")
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v",
        github_token="token",
    )
    loaded = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"],
        "project-first", {}, cli.CleanupConfig([], [], [], []),
        cli.GitHubConfig("owner", "repo", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "retained", "cmru-release-retained", "a" * 40,
    )
    workspace.path.mkdir(parents=True)
    monkeypatch.setattr(cli, "_resolve_config", lambda _path: config_path)
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli.transaction, "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(
        cli.transaction, "source_git_root_for_projects", lambda root, _projects: root,
    )
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli.transaction, "resume_workspace", lambda *_a, **_k: workspace)
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_path", lambda _path: ["demo"],
    )
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli.transaction, "read_release_source_mode",
        lambda *_a, **_k: recorded_mode,
    )
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_a, **_k: {})
    return workspace


def test_resume_refuses_switching_a_retained_head_candidate_to_origin_main(
    monkeypatch, tmp_path, capsys,
):
    workspace = _install_resume_launcher(monkeypatch, tmp_path, recorded_mode="head")

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--from-origin-main", "--config", str(tmp_path / "cmru.toml"),
    ])

    assert result == 2
    assert "resume cannot switch it to 'origin-main'" in capsys.readouterr().err


def test_resume_refuses_allow_uncommitted_on_a_retained_head_candidate(
    monkeypatch, tmp_path, capsys,
):
    workspace = _install_resume_launcher(monkeypatch, tmp_path, recorded_mode="head")

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--allow-uncommitted", "--config", str(tmp_path / "cmru.toml"),
    ])

    assert result == 2
    assert "retained head release" in capsys.readouterr().err


def _install_new_launcher(
    monkeypatch, tmp_path, *, child_rc, pushed, remote_sha, promotion_failure=None,
):
    config_path = tmp_path / "cmru.toml"
    config_path.write_text("", encoding="utf-8")
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v",
        github_token="token",
    )
    loaded = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"],
        "project-first", {}, cli.CleanupConfig([], [], [], []),
        cli.GitHubConfig("owner", "repo", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "retained", "cmru-release-retained", "a" * 40,
    )
    sync_calls = []
    monkeypatch.setattr(cli, "_resolve_config", lambda _path: config_path)
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "_release_handler_preconditions", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_a, **_k: {})
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        lambda _root, _base, project, **_kwargs: getattr(project, "git_tag", False),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config, _configs, names, **_kwargs: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
    monkeypatch.setattr(cli, "_read_origin_tag_refs", lambda *_a, **_k: {})
    monkeypatch.setattr(cli.transaction, "write_release_tag_snapshot", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli.transaction, "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(
        cli.transaction, "source_git_root_for_projects", lambda root, _projects: root,
    )
    monkeypatch.setattr(
        cli.transaction, "fetch_origin_main", lambda *_a, **_k: "a" * 40,
    )
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda *_a, **_k: transaction.MainDivergence(),
    )
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli.transaction, "create_workspace", lambda *_a, **_k: workspace)
    monkeypatch.setattr(cli.transaction, "clear_plan_refused", lambda *_a, **_k: None)
    monkeypatch.setattr(cli.transaction, "run_child", lambda *_a, **_k: child_rc)
    monkeypatch.setattr(cli.transaction, "plan_was_refused", lambda *_a, **_k: False)
    monkeypatch.setattr(cli.transaction, "read_release_results", lambda *_a, **_k: {})
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_a, **_k: None)
    monkeypatch.setattr(cli.transaction, "backup_was_pushed", lambda *_a, **_k: pushed)
    monkeypatch.setattr(
        cli.transaction, "read_release_promotion_failure",
        lambda *_a, **_k: promotion_failure,
    )
    monkeypatch.setattr(cli, "_git", lambda *_a, **_k: "a" * 40)
    monkeypatch.setattr(
        cli.transaction, "fetch_origin_branch", lambda *_a, **_k: remote_sha,
    )
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *_a, **_k: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *_a, **_k: sync_calls.append(True) or transaction._SyncLocalMainResult(True),
    )
    args = [
        "release", "demo", "--from-origin-main", "--config", str(config_path),
        "--discard", "logs", "--discard", "artifacts", "--discard", "evidence",
    ]
    return workspace, args, sync_calls


def test_success_refuses_to_report_a_remote_branch_at_the_wrong_commit(
    monkeypatch, tmp_path,
):
    workspace, args, sync_calls = _install_new_launcher(
        monkeypatch, tmp_path, child_rc=0, pushed=True, remote_sha="b" * 40,
    )

    result = cli.main(args)

    assert result == 4
    assert sync_calls == []


def test_published_promotion_failure_names_recovery_and_leaves_main_untouched(
    monkeypatch, tmp_path, capsys,
):
    failure = {"candidate_commit": "b" * 40, "error": "merge conflict"}
    workspace, args, sync_calls = _install_new_launcher(
        monkeypatch, tmp_path, child_rc=1, pushed=True, remote_sha="b" * 40,
        promotion_failure=failure,
    )

    result = cli.main(args)

    assert result == 1
    output = capsys.readouterr().err
    assert f"origin/{workspace.branch} carries tagged commit {'b' * 40}" in output
    assert "origin/main was NOT advanced" in output
    assert "Local main was left untouched" in output
    assert f"origin/{workspace.branch} into main" in output
    assert f"cmru abandon {workspace.branch}" in output
    assert "do not repeat the release" in output
    assert sync_calls == []


def test_head_divergence_reports_ahead_and_behind_as_advisory(capsys):
    cli._report_main_divergence(
        transaction.MainDivergence(ahead=2, touched=("demo/a.txt",)),
        label="Local main", verb="release", base="a" * 40, source_mode="head",
    )
    output = capsys.readouterr().out
    assert "2 commit(s) ahead" in output
    assert "this head release includes those local commits" in output

    cli._report_main_divergence(
        transaction.MainDivergence(behind=3),
        label="Local main", verb="release", base="a" * 40, source_mode="head",
    )
    output = capsys.readouterr().out
    assert "3 commit(s) behind" in output
    assert "omits origin's newer commits" in output
    assert "may conflict" in output


@pytest.mark.parametrize(
    ("source_mode", "feature_source"),
    [("unknown", False), ("worktree", False)],
)
def test_create_workspace_refuses_invalid_or_inconsistent_source_modes(
    tmp_path, source_mode, feature_source,
):
    needle = "unknown CMRU source mode" if source_mode == "unknown" else "require source_mode='worktree'"
    with pytest.raises(ValueError, match=needle):
        transaction.create_workspace(
            tmp_path, base="a" * 40, purpose="build",
            feature_source=feature_source, source_mode=source_mode,
        )


def test_create_workspace_defaults_a_direct_build_to_origin_main(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    created = {}
    context = SimpleNamespace()
    shared = SimpleNamespace(
        WorkspaceError=RuntimeError,
        workspace_id_for_path=lambda _path: "workspace-id",
        create_workspace=lambda _root, path, **kwargs: created.update(
            path=path, kwargs=kwargs,
        ) or context,
        remove_workspace=lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(transaction, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(
        transaction, "_new_transaction_branch", lambda *_args, **_kwargs: "cmru-build-demo",
    )
    monkeypatch.setattr(transaction, "_worktree_dirname", lambda _branch: "candidate")
    monkeypatch.setattr(
        transaction, "run_local_git",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stdout="", stderr="",
        ),
    )

    workspace = transaction.create_workspace(
        root, base="a" * 40, purpose="build", scope="demo",
    )

    assert workspace.context is context
    assert created["kwargs"]["labels"]["cmru.source_mode"] == "origin-main"


def test_release_source_reader_refuses_a_normal_mode_with_a_feature_record(
    tmp_path, monkeypatch,
):
    root, workspace = _workspace(tmp_path, labels={"cmru.source_mode": "head"})
    scope = tmp_path / "scope"
    scope.mkdir()
    monkeypatch.setattr(transaction, "_scope_dir", lambda _root: scope)
    (scope / f"{transaction._release_token(workspace)}.source.json").write_text(
        "{}", encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="source record exists"):
        transaction.read_release_source(root, workspace)


@pytest.mark.parametrize(
    ("labels", "feature_source", "needle"),
    [
        ([], False, "labels are malformed"),
        ({"cmru.source_mode": "unknown"}, False, "unknown release source mode"),
        ({"cmru.source_mode": "head"}, True, "mode disagrees"),
    ],
)
def test_resume_source_mode_refuses_malformed_or_inconsistent_records(
    tmp_path, labels, feature_source, needle,
):
    root, workspace = _workspace(tmp_path, labels=labels)

    with pytest.raises(RuntimeError, match=needle):
        transaction.read_release_source_mode(
            root, workspace, feature_source=feature_source,
        )


def test_resume_source_mode_derives_feature_identity_and_refuses_a_mismatch(
    tmp_path, monkeypatch,
):
    root, workspace = _workspace(tmp_path, labels={"cmru.source_mode": "worktree"})
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)

    with pytest.raises(RuntimeError, match="mode disagrees"):
        transaction.read_release_source_mode(root, workspace)


def test_promotion_failure_record_refuses_an_invalid_candidate(tmp_path, monkeypatch):
    root, workspace = _workspace(tmp_path)
    scope = tmp_path / "scope"
    scope.mkdir()
    monkeypatch.setattr(transaction, "_ensure_scope_dir", lambda _root: scope)

    with pytest.raises(RuntimeError, match="invalid candidate commit"):
        transaction.write_release_promotion_failure(
            root, workspace, candidate_commit="not-a-sha", error="conflict",
        )


def test_promotion_failure_record_round_trips_and_refuses_malformed_files(
    tmp_path, monkeypatch,
):
    root, workspace = _workspace(tmp_path)
    scope = tmp_path / "scope"
    scope.mkdir()
    monkeypatch.setattr(transaction, "_ensure_scope_dir", lambda _root: scope)
    monkeypatch.setattr(transaction, "_scope_dir", lambda _root: scope)
    path = scope / f"{transaction._release_token(workspace)}.promotion-failure.json"

    transaction.write_release_promotion_failure(
        root, workspace, candidate_commit="b" * 40, error="merge conflict",
    )
    assert transaction.read_release_promotion_failure(root, workspace) == {
        "candidate_commit": "b" * 40,
        "error": "merge conflict",
    }

    path.write_text("not json", encoding="utf-8")
    with pytest.raises(RuntimeError, match="cannot read promotion failure record"):
        transaction.read_release_promotion_failure(root, workspace)

    path.write_text(
        json.dumps({
            "schema_version": 1,
            "transaction": workspace.branch,
            "base": workspace.base,
            "candidate_commit": "b" * 40,
            "error": 3,
        }),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="malformed or does not match"):
        transaction.read_release_promotion_failure(root, workspace)

    path.unlink()
    path.mkdir()
    with pytest.raises(RuntimeError, match="not a regular file"):
        transaction.read_release_promotion_failure(root, workspace)


def test_promotion_failure_reader_distinguishes_inspection_errors_from_absence(
    tmp_path, monkeypatch,
):
    root, workspace = _workspace(tmp_path)
    scope = tmp_path / "scope"
    scope.mkdir()
    path = scope / f"{transaction._release_token(workspace)}.promotion-failure.json"
    monkeypatch.setattr(transaction, "_scope_dir", lambda _root: scope)
    original_lstat = Path.lstat

    def failing_lstat(self):
        if self == path:
            raise OSError("inspection denied")
        return original_lstat(self)

    monkeypatch.setattr(Path, "lstat", failing_lstat)
    with pytest.raises(RuntimeError, match="cannot inspect promotion failure record"):
        transaction.read_release_promotion_failure(root, workspace)
