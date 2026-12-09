import os
from pathlib import Path
from types import SimpleNamespace
import subprocess

import pytest

from cmru import cli
from cmru import runner


def test_child_release_args_replaces_parent_only_options_and_preserves_operations(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    config = repo / "cmru.orchestration.toml"
    config.write_text("[projects]\n", encoding="utf-8")
    args = cli._child_release_args(
        ["release", "--config", "/old/config.toml", "demo",
         "--resume=/old/worktree", "--dry-run"],
        config, repo, forward_from=None,
    )
    assert args == ["release", "demo", "--dry-run", "--config", "cmru.orchestration.toml"]

    # Keep the selected link path so a transaction child resolves it in the
    # candidate checkout, even when this caller checkout follows an old target.
    linked = repo / "cmru.orchestration.toml"
    linked.unlink()
    target = repo / "cfg" / "old" / "cmru.orchestration.toml"
    target.parent.mkdir(parents=True)
    target.write_text("[projects]\n", encoding="utf-8")
    linked.symlink_to("cfg/old/cmru.orchestration.toml")
    linked_args = cli._child_release_args([], linked, repo, forward_from=None)
    assert linked_args == ["--config", "cmru.orchestration.toml"]
    repo_alias = tmp_path / "repo-alias"
    repo_alias.symlink_to(repo, target_is_directory=True)
    aliased_args = cli._child_release_args(
        [], repo_alias / "cmru.orchestration.toml", repo, forward_from=None,
    )
    assert aliased_args == ["--config", "cmru.orchestration.toml"]

    outside = tmp_path / "outside.toml"
    assert cli._child_release_args([], outside, repo, forward_from=None) == ["--config", str(outside.resolve())]


def test_resume_target_defaults_to_the_saved_scope_and_rejects_widening(tmp_path):
    config_path = tmp_path / "cmru.orchestration.toml"
    configs = {"alpha": object(), "beta": object()}
    project_order = ["alpha", "beta"]

    assert cli._release_resume_target(
        config_path, None, ["beta"], configs, project_order,
    ) == "beta"
    assert cli._release_resume_target(
        config_path, "beta", ["beta"], configs, project_order,
    ) == "beta"
    with pytest.raises(RuntimeError, match="does not match the retained transaction scope"):
        cli._release_resume_target(
            config_path, "alpha,beta", ["beta"], configs, project_order,
        )
    with pytest.raises(RuntimeError, match="no recorded project scope"):
        cli._release_resume_target(
            config_path, None, None, configs, project_order,
        )
    assert cli._release_resume_target(
        config_path, "alpha", None, configs, project_order,
    ) == "alpha"


def test_release_resolve_versions_is_registered_only_on_release(tmp_path, capsys):
    missing = str(tmp_path / "cmru.toml")

    for option in ("--resolve-versions", "--allow-dev-versions"):
        assert cli.main(["release", option, "--config", missing]) == 2
        assert "config file not found" in capsys.readouterr().err

        probes = (
            ["build", option, "--config", missing],
            ["publish", "--from-checkout", option, "--config", missing],
        )
        for argv in probes:
            assert cli.main(argv) == 2
            assert option in capsys.readouterr().err


def test_release_resolve_versions_conflicts_with_resume(tmp_path, capsys):
    assert cli.main([
        "release", "--resolve-versions", "--resume", str(tmp_path / "candidate"),
    ]) == 2
    assert "--resolve-versions and --resume cannot be used together" in capsys.readouterr().err


def test_release_resolve_versions_does_not_accept_the_dev_build_regime(tmp_path, capsys):
    assert cli.main([
        "release", "demo", "--resolve-versions", "--dev-build",
        "--config", str(tmp_path / "cmru.toml"),
    ]) == 2
    assert "--dev-build" in capsys.readouterr().err


def test_release_version_resolution_is_opt_in_and_commits_only_resolver_outputs(
    monkeypatch, tmp_path,
):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=repo, check=True)
    (repo / "cmru.toml").write_text("[project]\n", encoding="utf-8")
    subprocess.run(["git", "add", "cmru.toml"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    calls = []

    def resolve(argv):
        calls.append(argv)
        (repo / "versions.json").write_text("{}\n", encoding="utf-8")
        return 0

    monkeypatch.setattr("cmru.versions.main", resolve)
    omitted = SimpleNamespace(resolve_versions=False, dry_run=False, config="cmru.toml")
    assert not cli._resolve_versions_for_release(
        repo, repo, omitted, ["demo"], expected_base=base,
    )
    assert calls == []

    outside = tmp_path / "external" / "cmru.orchestration.toml"
    outside.parent.mkdir()
    outside.write_text("[versions]\n", encoding="utf-8")
    external_config = SimpleNamespace(
        resolve_versions=True, dry_run=False, config=str(outside),
    )
    with pytest.raises(cli.RefusedBeforeChange, match="inside the release transaction"):
        cli._resolve_versions_for_release(
            repo, repo, external_config, ["demo"], expected_base=base,
        )
    assert calls == []

    requested = SimpleNamespace(resolve_versions=True, dry_run=False, config="cmru.toml")
    assert cli._resolve_versions_for_release(
        repo, repo, requested, ["demo"], expected_base=base,
    )
    assert calls == [["resolve", "--config", str(repo / "cmru.toml")]]
    assert subprocess.run(
        ["git", "show", "HEAD:versions.json"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout == "{}\n"
    assert subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout == ""


def test_cleanup_project_step_dry_run_and_execution_pass_version_and_environment(monkeypatch, tmp_path, capsys):
    command = cli.Command("clean", ["echo", "clean"], tmp_path)
    project = cli.ProjectConfig("demo", {"BASE": "yes"}, {"clean": [command]})
    assert cli.cleanup_project_step(tmp_path, project, "2.3.4", True) is False
    assert "DRY RUN" in capsys.readouterr().out

    seen = {}
    monkeypatch.setattr(cli, "_build_step_config", lambda name, commands: (name, commands))
    monkeypatch.setattr(
        "cmru.runner.execute_step",
        lambda step, root, logs, extra_env, protected_env=None: seen.update(
            step=step, root=root, logs=logs, env=extra_env,
            protected_env=protected_env,
        ) or None,
    )
    assert cli.cleanup_project_step(tmp_path, project, "2.3.4", False) is True
    assert seen == {
        "step": ("clean", [command]), "root": tmp_path, "logs": tmp_path / "logs",
        "env": {"BASE": "yes", "CMRU_VERSION": "2.3.4"},
        "protected_env": {"CMRU_RELEASE_COMMIT": None, "CMRU_RELEASE_TAG": None},
    }


def test_cleanup_project_step_clears_release_pair_after_environment_helper(
    monkeypatch, tmp_path,
):
    monkeypatch.setenv("CMRU_RELEASE_COMMIT", "stale-shell-commit")
    monkeypatch.setenv("CMRU_RELEASE_TAG", "stale-shell-tag")
    step = runner.StepConfig(
        name="clean",
        commands=[{"label": "clean", "argv": ["clean"], "cwd": str(tmp_path)}],
        bake_set_prefix=None, bake_set_vars=[], no_cache_env=None, clean_dirs=[],
        required_env=[], login=None, step_env={}, env_command=["./set-env"],
        registries=[], quiet=True,
    )
    monkeypatch.setattr(cli, "_build_step_config", lambda *_args: step)
    monkeypatch.setattr(
        runner, "apply_env_command",
        lambda *_args: os.environ.update({
            "CMRU_RELEASE_COMMIT": "helper-commit",
            "CMRU_RELEASE_TAG": "helper-tag",
        }),
    )
    monkeypatch.setattr(runner, "maybe_login_multi", lambda *_args: None)
    captured = {}

    def capture_command(_argv, _cwd, _log_file, **_kwargs):
        captured.update(os.environ)
        return runner.CommandResult(elapsed_seconds=0, evidence=None)

    monkeypatch.setattr(runner, "run_command", capture_command)
    project = cli.ProjectConfig("demo", {"BASE": "yes"}, {"clean": []})

    assert cli.cleanup_project_step(tmp_path, project, "2.3.4", False) is True

    assert "CMRU_RELEASE_COMMIT" not in captured
    assert "CMRU_RELEASE_TAG" not in captured
    assert os.environ["CMRU_RELEASE_COMMIT"] == "stale-shell-commit"
    assert os.environ["CMRU_RELEASE_TAG"] == "stale-shell-tag"


def test_cleanup_commit_deletions_refuses_empty_staging_and_reports_commit_failure(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setattr(cli, "_cleanup_worktree_paths", lambda _root: {"generated.py"})
    cached_outputs = iter([""])
    monkeypatch.setattr(cli, "_git", lambda *args: next(cached_outputs))
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kwargs: calls.append(argv) or SimpleNamespace(returncode=0))
    cli.cleanup_commit_deletions(
        tmp_path, "demo", ["v1", "v2"], False, before_paths=set(),
    )
    assert calls == [[
        "git", "-C", str(tmp_path), "add", "-A", "--", ":(literal)generated.py",
    ]]
    assert "nothing staged" in capsys.readouterr().out

    calls.clear()
    monkeypatch.setattr(cli, "_git", lambda *args: "generated.py\n")
    monkeypatch.setattr(
        cli.subprocess, "run",
        lambda argv, **kwargs: calls.append(argv) or SimpleNamespace(
            returncode=1 if "commit" in argv else 0, stderr="", stdout="",
        ),
    )
    cli.cleanup_commit_deletions(
        tmp_path, "demo", ["v1", "v2", "v3", "v4", "v5", "v6"], False,
        before_paths=set(),
    )
    assert calls[-1][4] == "chore(demo): cleanup deleted v1, v2, v3, v4, v5 (+1 more)"
    assert "commit failed" in capsys.readouterr().out
