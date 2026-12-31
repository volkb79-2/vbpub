"""CMRU-7: build snapshots inherit the source branch's configured upstream ref."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from cmru import cli, transaction


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check:
        assert result.returncode == 0, result.stderr or result.stdout
    return result


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    (root / "demo").mkdir()
    (root / "demo" / "cmru.toml").write_text("schema_version = 1\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _add_origin_and_track_main(root: Path, tmp_path: Path) -> tuple[str, str]:
    """Give ``main`` an origin/main upstream and advance it one commit ahead.

    Returns ``(fork_point, head)`` where fork point is the old origin/main tip.
    """
    fork_point = _git(root, "rev-parse", "HEAD").stdout.strip()
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "origin", "main")
    _git(root, "fetch", "-q", "origin")
    _git(root, "branch", "--set-upstream-to=origin/main", "main")
    _git(root, "commit", "-q", "--allow-empty", "-m", "ahead of upstream")
    head = _git(root, "rev-parse", "HEAD").stdout.strip()
    assert head != fork_point
    return fork_point, head


def _install_build_cli(monkeypatch, root: Path, seen: dict):
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=root / "demo", build_step="build",
    )
    config_path = root / "cmru.toml"
    loaded = (
        root, {"demo": project}, ["demo"], ["demo"], ["demo"], "project-first", {},
        cli.CleanupConfig([], [], [], []),
        cli.GitHubConfig("owner", "repo", "", "user"),
        cli.ReleaseEnvConfig({}, None),
    )
    monkeypatch.setattr(cli, "_resolve_config", lambda _path: config_path)
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config, _configs, names, **_kwargs: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )

    def capture_child(workspace, _child_args, **_kwargs):
        seen["workspace"] = workspace
        upstream = _git(
            workspace.path, "rev-parse", "--abbrev-ref", "--symbolic-full-name",
            "@{upstream}", check=False,
        )
        seen["upstream_rc"] = upstream.returncode
        seen["upstream"] = upstream.stdout.strip()
        merge = _git(
            workspace.path, "merge-base", "HEAD", "@{upstream}", check=False,
        )
        seen["merge_base_rc"] = merge.returncode
        seen["merge_base"] = merge.stdout.strip()
        return 0

    monkeypatch.setattr(cli.transaction, "run_child", capture_child)
    monkeypatch.setattr(
        cli.transaction, "retain_successful_build_outputs",
        lambda *_args, **_kwargs: [root / "demo" / "artifacts" / "build-id"],
    )
    monkeypatch.setattr(
        cli.transaction, "validate_retained_build_output", lambda *_args: {},
    )


def test_build_snapshot_inherits_source_upstream_and_fork_point(
    monkeypatch, tmp_path,
):
    root = _repo(tmp_path)
    fork_point, head = _add_origin_and_track_main(root, tmp_path)
    source_upstream = _git(
        root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}",
    ).stdout.strip()
    source_merge_base = _git(
        root, "merge-base", "HEAD", "@{upstream}",
    ).stdout.strip()
    assert source_upstream == "origin/main"
    assert source_merge_base == fork_point
    seen: dict = {}
    _install_build_cli(monkeypatch, root, seen)

    assert cli.main(["build", "demo", "--config", str(root / "cmru.toml")]) == 0

    assert seen["workspace"].base == head
    assert seen["upstream_rc"] == 0
    assert seen["upstream"] == source_upstream
    assert seen["merge_base_rc"] == 0
    assert seen["merge_base"] == source_merge_base
    assert seen["merge_base"] != head
    assert seen["merge_base"] != seen["workspace"].base


def test_build_snapshot_from_origin_main_warns_and_has_no_upstream(
    monkeypatch, tmp_path, capsys,
):
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD").stdout.strip()
    _git(root, "remote", "add", "origin", str(root))
    _git(root, "update-ref", "refs/remotes/origin/main", base)
    seen: dict = {}
    _install_build_cli(monkeypatch, root, seen)
    monkeypatch.setattr(
        cli.transaction, "fetch_origin_main", lambda *_args, **_kwargs: base,
    )
    monkeypatch.setattr(
        cli.transaction, "local_main_divergence_report",
        lambda *_args, **_kwargs: transaction.MainDivergence(),
    )

    assert cli.main([
        "build", "demo", "--from-origin-main", "--config", str(root / "cmru.toml"),
    ]) == 0

    assert seen["upstream_rc"] != 0
    assert seen["merge_base_rc"] != 0
    output = capsys.readouterr().out
    assert "--from-origin-main builds the fetched origin/main snapshot itself" in output
    assert "need an explicit --base" in output


def test_build_source_branch_without_upstream_warns_and_sets_none(
    monkeypatch, tmp_path, capsys,
):
    root = _repo(tmp_path)
    _git(root, "branch", "feature")
    _git(root, "checkout", "-q", "feature")
    seen: dict = {}
    _install_build_cli(monkeypatch, root, seen)

    assert cli.main(["build", "demo", "--config", str(root / "cmru.toml")]) == 0

    assert seen["upstream_rc"] != 0
    assert seen["merge_base_rc"] != 0
    output = capsys.readouterr().out
    assert "has no configured upstream" in output
    assert "no usable upstream" in output
    assert "--base" in output


def test_build_detached_source_has_no_upstream_and_warns(
    monkeypatch, tmp_path, capsys,
):
    root = _repo(tmp_path)
    _git(root, "checkout", "-q", "--detach", "HEAD")
    seen: dict = {}
    _install_build_cli(monkeypatch, root, seen)

    assert cli.main(["build", "demo", "--config", str(root / "cmru.toml")]) == 0

    assert seen["upstream_rc"] != 0
    assert seen["merge_base_rc"] != 0
    output = capsys.readouterr().out
    assert "detached HEAD" in output
    assert "no usable upstream" in output
    assert "--base" in output


def test_local_head_branch_raises_on_git_failure(tmp_path):
    with pytest.raises(RuntimeError, match="branch --show-current failed"):
        transaction.local_head_branch(tmp_path)


def test_build_dangling_configured_upstream_warns_and_has_no_upstream(
    monkeypatch, tmp_path, capsys,
):
    root = _repo(tmp_path)
    _add_origin_and_track_main(root, tmp_path)
    # As after a remote branch deletion plus `git fetch --prune`: the branch
    # config still names the upstream ref, but the ref no longer exists.
    _git(root, "update-ref", "-d", "refs/remotes/origin/main")
    configured = _git(
        root, "for-each-ref", "--format=%(upstream)", "refs/heads/main",
    ).stdout.strip()
    assert configured == "refs/remotes/origin/main"
    seen: dict = {}
    _install_build_cli(monkeypatch, root, seen)

    assert cli.main(["build", "demo", "--config", str(root / "cmru.toml")]) == 0

    assert seen["upstream_rc"] != 0
    assert seen["merge_base_rc"] != 0
    output = capsys.readouterr().out
    assert "has no configured upstream that resolves to a commit" in output
    assert "no usable upstream" in output
    assert "--base" in output


def test_local_branch_upstream_ref_raises_on_rev_parse_failure(
    monkeypatch, tmp_path,
):
    root = _repo(tmp_path)
    _git(root, "remote", "add", "origin", str(tmp_path / "origin.git"))
    _git(root, "config", "branch.main.remote", "origin")
    _git(root, "config", "branch.main.merge", "refs/heads/gone")
    monkeypatch.setattr(
        transaction, "run_local_git",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            ["git"], 128, stdout="", stderr="fatal: simulated git failure",
        ),
    )

    with pytest.raises(RuntimeError, match="rev-parse --verify --quiet"):
        transaction.local_branch_upstream_ref(root, "main")


def test_create_workspace_rolls_back_when_setting_upstream_fails(tmp_path):
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD").stdout.strip()

    with pytest.raises(RuntimeError, match="set-upstream-to=no-such-source"):
        transaction.create_workspace(
            root, base=base, purpose="build", upstream_ref="no-such-source",
        )

    worktrees = root / ".worktrees"
    assert not worktrees.exists() or list(worktrees.iterdir()) == []
    listed = _git(root, "worktree", "list", "--porcelain").stdout
    assert listed.count("worktree ") == 1
    assert _git(root, "branch", "--list", "cmru-build-*").stdout.strip() == ""
