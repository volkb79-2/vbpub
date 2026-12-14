from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, transaction


@pytest.fixture(autouse=True)
def fake_git_family(monkeypatch):
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setattr(cli.transaction, "backup_was_pushed", lambda *_args: False)
    monkeypatch.setattr(cli.transaction, "source_git_root_for_projects", lambda root, _projects: root)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        lambda _root, _base, project, **_kwargs: getattr(project, "git_tag", True),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_in_candidate",
        lambda _source, _candidate, _config, _configs, names: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )
    monkeypatch.setattr(
        cli, "_project_release_policy_in_candidate",
        lambda _candidate, name, _config: (f"{name}-v", True),
    )


def _dispatch_fixture(monkeypatch, tmp_path, retained, *, evidence_paths=()):
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=tmp_path / "demo", prefix="demo-v",
        github_token="token", evidence_paths=evidence_paths,
    )
    config = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []), cli.GitHubConfig("o", "r", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "retained", "cmru/release/resume", "a" * 40)
    monkeypatch.setattr(cli, "_resolve_config", lambda _: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _: config)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *args: {})
    monkeypatch.setattr(cli.transaction, "resume_workspace", lambda *args, **kwargs: workspace)
    monkeypatch.setattr(cli.transaction, "read_release_scope_for_path", lambda _path: ["demo"])
    monkeypatch.setattr(cli.transaction, "assert_resume_workspace_committed", lambda _path: None)
    monkeypatch.setattr(cli, "_assert_resume_candidate_is_safe_to_replay", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "clear_plan_refused", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "run_child", lambda *args, **kwargs: 0)
    monkeypatch.setattr(cli.transaction, "read_release_results", lambda *args, **kwargs: {"demo": "demo-v1"})
    monkeypatch.setattr(cli.transaction, "backup_was_pushed", lambda *args, **kwargs: True)
    monkeypatch.setattr(cli, "_git", lambda *args, **kwargs: "a" * 40)
    monkeypatch.setattr(
        cli.transaction, "fetch_origin_branch", lambda *args, **kwargs: "a" * 40,
    )
    seen = []
    monkeypatch.setattr(cli.transaction, "retain_success_outputs", lambda *args, **kwargs: seen.append((args, kwargs)) or retained)
    monkeypatch.setattr(cli.transaction, "remove_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *args, **kwargs: transaction._SyncLocalMainResult(True),
    )
    return workspace, seen


def test_resumed_release_retains_by_default_with_no_flags(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli.rollout, "run_post_transaction", lambda *_a, **_kw: pytest.fail("absent rollout invoked"))
    retained = [tmp_path / "demo" / "logs" / "cmru-release" / "demo-v1", tmp_path / "demo" / "artifacts" / "demo-v1"]
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, retained)
    checked = []
    monkeypatch.setattr(cli.transaction, "assert_resume_workspace_committed", lambda path: checked.append(path))
    exc = cli.main(["release", "--resume", str(workspace.path), "--config", str(tmp_path / "cmru.toml")])
    assert exc == 0
    assert checked == [workspace.path]
    assert seen[0][0][3] == {"demo": "demo-v1"}
    assert seen[0][1] == {
        "retain_logs": True, "retain_artifacts": True, "retain_evidence": True,
    }
    out = capsys.readouterr().out
    assert f"Retained release output: {retained[0]}" in out
    assert f"Retained release output: {retained[1]}" in out
    assert out.count("[WARN] Release evidence was retained only") == 1
    assert str(retained[0]) in out and str(retained[1]) in out
    assert "--drain-root" in out and "removable caller worktree" in out


def test_resumed_release_runs_rollout_after_retention(monkeypatch, tmp_path, capsys):
    retained = [tmp_path / "demo/artifacts/demo-v1"]
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, retained)
    original_config = cli.load_config(tmp_path / "cmru.toml")
    project = replace(original_config[1]["demo"], remote_rollout={"after_release": ("dc-rollout:/hook",)})
    monkeypatch.setattr(cli, "load_config", lambda _: (
        original_config[0], {"demo": project}, *original_config[2:],
    ))
    order = []
    original_retain = cli.transaction.retain_success_outputs
    def record_retain(*args, **kwargs):
        order.append("retained")
        return original_retain(*args, **kwargs)
    monkeypatch.setattr(cli.transaction, "retain_success_outputs", record_retain)
    def fake_rollout(configs, names, paths, coordinates, *, channel, commit):
        order.append("rollout")
        assert configs == {"demo": project} and names == ["demo"]
        assert paths == retained and coordinates == {"demo": "demo-v1"}
        assert (channel, commit) == ("released", "a" * 40)
        return [{"name": "demo", "status": "DEGRADED", "error": "hook /hook exit 7"}]
    monkeypatch.setattr(cli.rollout, "run_post_transaction", fake_rollout)
    assert cli.main(["release", "--resume", str(workspace.path), "--config", str(tmp_path / "cmru.toml")]) == 0
    assert order == ["retained", "rollout"] and len(seen) == 1
    assert "post-transaction rollout DEGRADED: hook /hook exit 7" in capsys.readouterr().out


def test_resumed_release_with_drain_root_reports_durable_paths_without_warning(
    monkeypatch, tmp_path, capsys,
):
    drain = tmp_path.parent / "durable-release-evidence"
    drain.mkdir()
    retained = [drain / "demo" / "logs" / "cmru-release" / "demo-v1"]
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, retained)
    resolutions = []
    resolve = transaction._resolve_release_drain_root

    def record_resolution(repo_root, raw_root):
        resolution = resolve(repo_root, raw_root)
        resolutions.append(resolution)
        return resolution

    monkeypatch.setattr(
        transaction, "_resolve_release_drain_root", record_resolution,
    )
    assert cli.main([
        "release", "--resume", str(workspace.path),
        "--drain-root", str(drain),
        "--config", str(tmp_path / "cmru.toml"),
    ]) == 0
    assert seen[0][1]["drain_root"] == resolutions[0]
    assert seen[0][1]["drain_root_resolved"] is True
    assert len(resolutions) == 1
    out = capsys.readouterr().out
    assert f"Drained release output: {retained[0]}" in out
    assert "[WARN] Release evidence was retained only" not in out


def _launcher_args(*, dry_run, drain_root=None, resume=None):
    return SimpleNamespace(
        dry_run=dry_run,
        resume=resume,
        drain_root=drain_root,
        from_worktree=False,
        allow_uncommitted=False,
        ahead_check_ref=None,
        allow_tag_ahead_of_head=False,
        target="demo",
        discard=None,
    )


@pytest.mark.parametrize("dry_run", [False, True], ids=["release", "dry-run"])
def test_drain_root_is_validated_before_dispatch_or_workspace_creation(
    monkeypatch, tmp_path, dry_run, capsys,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=repo / "demo", prefix="demo-v",
        github_token="token",
    )
    configs = {"demo": project}
    missing = tmp_path / "missing-release-drain-root"
    monkeypatch.setattr(
        cli,
        "_dispatch_independent_git_families",
        lambda *_args, **_kwargs: pytest.fail(
            "an invalid drain root must refuse before family dispatch"
        ),
    )
    monkeypatch.setattr(
        transaction,
        "create_workspace",
        lambda *_args, **_kwargs: pytest.fail(
            "an invalid drain root must refuse before workspace creation"
        ),
    )

    with pytest.raises(SystemExit) as caught:
        cli._release_launcher(
            [], _launcher_args(dry_run=dry_run, drain_root=str(missing)),
            tmp_path / "cmru.orchestration.toml", repo, configs, {}, ["demo"],
            ["demo"], ["demo"], None, None, github_config=None,
        )

    assert caught.value.code == 4
    error = capsys.readouterr().err
    assert "release drain root is absent" in error
    assert str(missing) in error


def test_drain_root_non_domain_aware_runtime_error_is_logged_and_exits_one(
    monkeypatch, tmp_path, capsys,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=repo / "demo", prefix="demo-v",
        github_token="token",
    )
    configs = {"demo": project}
    drain = tmp_path / "durable-release-evidence"
    drain.mkdir()

    def fail_resolution(*_args, **_kwargs):
        raise RuntimeError("simulated resolver inspection failure")

    monkeypatch.setattr(transaction, "_resolve_release_drain_root", fail_resolution)
    monkeypatch.setattr(
        cli,
        "_dispatch_independent_git_families",
        lambda *_args, **_kwargs: pytest.fail("resolution failure must exit before dispatch"),
    )

    with pytest.raises(SystemExit) as caught:
        cli._release_launcher(
            [], _launcher_args(dry_run=True, drain_root=str(drain)),
            tmp_path / "cmru.orchestration.toml", repo, configs, {}, ["demo"],
            ["demo"], ["demo"], None, None, github_config=None,
        )

    assert caught.value.code == 1
    assert "simulated resolver inspection failure" in capsys.readouterr().err


def test_new_release_refuses_a_drain_root_inside_the_created_transaction(
    monkeypatch, tmp_path, capsys,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=repo / "demo", prefix="demo-v",
        github_token="token",
    )
    configs = {"demo": project}
    workspace = transaction.ReleaseWorkspace(
        repo, tmp_path / "transaction", "cmru-release-x", "a" * 40,
    )
    workspace.path.mkdir()
    drain = workspace.path / "durable-release-evidence"
    drain.mkdir()
    child_calls = []
    monkeypatch.setattr(
        cli.transaction, "source_git_root_for_projects", lambda *_args: repo,
    )
    monkeypatch.setattr(cli, "_consume_release_snapshot_handoff", lambda *_args: None)
    monkeypatch.setattr(cli, "_child_release_args", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(cli, "_release_handler_preconditions", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli, "_dispatch_independent_git_families", lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(transaction, "release_lock", lambda *_args: nullcontext())
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda *_args, **_kwargs: "a" * 40)
    monkeypatch.setattr(
        transaction, "local_main_divergence_report",
        lambda *_args, **_kwargs: transaction.MainDivergence(),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda *_args, **_kwargs: {"demo": Path("demo/cmru.toml")},
    )
    monkeypatch.setattr(
        transaction, "create_workspace", lambda *_args, **_kwargs: workspace,
    )
    # Head is the default release source since the release-source change, so the
    # handler preconditions resolve the checked-out commit before workspace
    # creation. This fixture is deliberately not a Git repository, so stub the
    # head resolution the same way the origin-main path is stubbed above.
    monkeypatch.setattr(
        transaction, "local_head_commit", lambda *_args, **_kwargs: "a" * 40,
    )
    monkeypatch.setattr(
        transaction, "run_child",
        lambda *args, **kwargs: child_calls.append((args, kwargs)) or 0,
    )

    with pytest.raises(SystemExit) as caught:
        cli._release_launcher(
            [], _launcher_args(dry_run=True, drain_root=str(drain)),
            tmp_path / "cmru.orchestration.toml", repo, configs, {}, ["demo"],
            ["demo"], ["demo"], None, None, github_config=None,
        )

    assert caught.value.code == 4
    assert child_calls == []
    error = capsys.readouterr().err
    assert "outside the internal release transaction worktree" in error
    assert f"transaction={workspace.path}" in error
    assert f"drain={drain}" in error


def test_release_dry_run_reports_the_validated_drain_root(
    monkeypatch, tmp_path, capsys,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=repo / "demo", prefix="demo-v",
        github_token="token",
    )
    configs = {"demo": project}
    drain = tmp_path / "durable-release-evidence"
    drain.mkdir()
    monkeypatch.setattr(
        cli, "_release_gate_preconditions_before_dispatch",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(cli, "_release_handler_preconditions", lambda *_a, **_k: None)
    monkeypatch.setattr(
        cli, "_dispatch_independent_git_families", lambda *_args, **_kwargs: 0,
    )

    with pytest.raises(SystemExit) as caught:
        cli._release_launcher(
            [], _launcher_args(dry_run=True, drain_root=str(drain)),
            tmp_path / "cmru.orchestration.toml", repo, configs, {}, ["demo"],
            ["demo"], ["demo"], None, None, github_config=None,
        )

    assert caught.value.code == 0
    assert (
        f"[DRY RUN] Successful release evidence would be drained to: {drain}"
        in capsys.readouterr().out
    )


def test_resume_refuses_a_drain_root_inside_its_recorded_transaction(
    monkeypatch, tmp_path, capsys,
):
    workspace, _seen = _dispatch_fixture(monkeypatch, tmp_path, [])
    recorded_path = tmp_path.parent / f"{tmp_path.name}-recorded-transaction"
    recorded_path.mkdir(exist_ok=True)
    workspace = transaction.ReleaseWorkspace(
        workspace.repo_root, recorded_path, workspace.branch, workspace.base,
    )
    monkeypatch.setattr(
        transaction, "resume_workspace", lambda *_args, **_kwargs: workspace,
    )
    drain = recorded_path / "durable-release-evidence"
    drain.mkdir()
    child_calls = []
    monkeypatch.setattr(
        transaction, "run_child",
        lambda *args, **kwargs: child_calls.append((args, kwargs)) or 0,
    )

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--drain-root", str(drain),
        "--config", str(tmp_path / "cmru.toml"),
    ])

    assert result == 4
    assert child_calls == []
    error = capsys.readouterr().err
    assert "outside the internal release transaction worktree" in error
    assert str(workspace.path) in error


def test_drain_refusal_preserves_the_internal_transaction(
    monkeypatch, tmp_path, capsys,
):
    workspace, _seen = _dispatch_fixture(monkeypatch, tmp_path, [])
    removed = []
    monkeypatch.setattr(
        cli.transaction, "retain_success_outputs",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            transaction.RefusedBeforeChange("release drain root is absent")
        ),
    )
    monkeypatch.setattr(
        cli.transaction, "remove_workspace",
        lambda *args, **kwargs: removed.append((args, kwargs)),
    )

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--drain-root", str(tmp_path.parent / "missing-drain"),
        "--config", str(tmp_path / "cmru.toml"),
    ])

    assert result == 4
    assert removed == []
    assert "release drain root is absent" in capsys.readouterr().err


def test_resumed_release_exits_6_for_succeeded_with_degraded_evidence(
    monkeypatch, tmp_path, capsys,
):
    retained = [
        tmp_path / "demo" / "artifacts" / "demo-v1",
        tmp_path / "demo" / "evidence" / "cmru-release" / "demo-v1",
    ]
    workspace, _seen = _dispatch_fixture(monkeypatch, tmp_path, [])
    degraded = transaction.ReleaseEvidenceRetentionDegraded(
        retained=retained,
        missing_paths=("demo: coverage.json",),
    )
    monkeypatch.setattr(
        cli.transaction,
        "retain_success_outputs",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(degraded),
    )

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--config", str(tmp_path / "cmru.toml"),
    ])

    assert result == 6
    err = capsys.readouterr().err
    assert "Release published and promoted successfully" in err
    assert "demo: coverage.json" in err
    assert str(retained[1]) in err
    assert "The retained set is incomplete." in err


def test_resumed_release_accepts_the_explicit_saved_scope(monkeypatch, tmp_path, capsys):
    workspace, _seen = _dispatch_fixture(monkeypatch, tmp_path, [])

    assert cli.main([
        "release", "demo", "--resume", str(workspace.path),
        "--config", str(tmp_path / "cmru.toml"),
    ]) == 0
    assert "Resuming recorded project scope:" not in capsys.readouterr().out


def test_resumed_release_refuses_scope_changed_while_waiting_for_lock(
    monkeypatch, tmp_path, capsys,
):
    workspace, _seen = _dispatch_fixture(monkeypatch, tmp_path, [])
    child_calls = []
    monkeypatch.setattr(
        cli.transaction, "run_child",
        lambda *args, **kwargs: child_calls.append((args, kwargs)) or 0,
    )
    scopes = iter([["demo"], ["other"]])
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_path", lambda _path: next(scopes),
    )

    result = cli.main([
        "release", "--resume", str(workspace.path),
        "--config", str(tmp_path / "cmru.toml"),
    ])
    assert result == 4  # a refusal made before anything changed
    err = capsys.readouterr().err
    assert "retained release scope changed while acquiring its lock" in err
    assert "unexpected" not in err
    assert child_calls == []


def test_resumed_release_discard_artifacts_flag_keeps_logs_only(monkeypatch, tmp_path, capsys):
    retained = [tmp_path / "demo" / "logs" / "cmru-release" / "demo-v1"]
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, retained)
    exc = cli.main(["release", "--resume", str(workspace.path), "--discard", "artifacts", "--config", str(tmp_path / "cmru.toml")])
    assert exc == 0
    assert seen[0][0][3] == {"demo": "demo-v1"}
    assert seen[0][1] == {
        "retain_logs": True, "retain_artifacts": False, "retain_evidence": True,
    }
    assert f"Retained release output: {retained[0]}" in capsys.readouterr().out


def test_resumed_release_existing_discard_flags_skip_undeclared_evidence_retention(monkeypatch, tmp_path, capsys):
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, [])
    exc = cli.main([
            "release", "--resume", str(workspace.path),
            "--discard", "logs", "--discard", "artifacts",
            "--config", str(tmp_path / "cmru.toml"),
        ])
    assert exc == 0
    assert seen == []
    assert "Retained release output:" not in capsys.readouterr().out


def test_resumed_release_discarding_logs_and_artifacts_still_retains_declared_evidence(
    monkeypatch, tmp_path, capsys,
):
    retained = [tmp_path / "demo" / "evidence" / "cmru-release" / "demo-v1"]
    workspace, seen = _dispatch_fixture(
        monkeypatch, tmp_path, retained, evidence_paths=("coverage.json",),
    )
    exc = cli.main([
            "release", "--resume", str(workspace.path),
            "--discard", "logs", "--discard", "artifacts",
            "--config", str(tmp_path / "cmru.toml"),
        ])
    assert exc == 0
    assert seen[0][1] == {
        "retain_logs": False, "retain_artifacts": False, "retain_evidence": True,
    }
    assert f"Retained release output: {retained[0]}" in capsys.readouterr().out


def test_resumed_release_discard_evidence_flag_is_independent(monkeypatch, tmp_path, capsys):
    retained = [tmp_path / "demo" / "logs" / "cmru-release" / "demo-v1"]
    workspace, seen = _dispatch_fixture(monkeypatch, tmp_path, retained)
    exc = cli.main([
            "release", "--resume", str(workspace.path), "--discard", "evidence",
            "--config", str(tmp_path / "cmru.toml"),
        ])
    assert exc == 0
    assert seen[0][1] == {
        "retain_logs": True, "retain_artifacts": True, "retain_evidence": False,
    }
    assert f"Retained release output: {retained[0]}" in capsys.readouterr().out
