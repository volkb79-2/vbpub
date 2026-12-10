"""Behavioural contract tests for isolated, source-first release transactions."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, transaction
from cmru import tester_gate

_real_project_git_tag_policy_at_snapshot = cli._project_git_tag_policy_at_snapshot
_real_project_config_paths_at_snapshot = cli._project_config_paths_at_snapshot
_real_project_config_paths_in_candidate = cli._project_config_paths_in_candidate


# ---------------------------------------------------------------------------
# Real-repo harness for promotion_landed / revert_promotion / sync_local_main —
# these have real git ref/revert/fast-forward semantics not worth mocking.
# ---------------------------------------------------------------------------

def _git(*args, cwd, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {args} failed:\n{r.stderr}")
    return r.stdout.strip()


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git("init", "-q", cwd=path)
    # Set the branch name HEAD will point to before the first commit, so the
    # test is independent of the local git's init.defaultBranch config.
    _git("symbolic-ref", "HEAD", "refs/heads/main", cwd=path)
    _git("config", "user.email", "test@cmru.test", cwd=path)
    _git("config", "user.name", "cmru test", cwd=path)


class _OriginAndClone:
    """A bare ``origin`` remote plus a ``repo_root`` clone with an initial commit
    on ``main``, pushed. :meth:`clone_workspace` mints additional clones standing
    in for release worktrees (they share the same origin, not the real worktree
    mechanism, but that is all these functions actually depend on)."""

    def __enter__(self) -> "_OriginAndClone":
        self.tmp = Path(tempfile.mkdtemp(prefix="cmru_txn_test_"))
        seed = self.tmp / "seed"
        _init_repo(seed)
        (seed / "README.md").write_text("init\n")
        _git("add", "README.md", cwd=seed)
        _git("commit", "-q", "-m", "chore: initial commit", cwd=seed)

        self.origin = self.tmp / "origin.git"
        _git("clone", "-q", "--bare", str(seed), str(self.origin), cwd=self.tmp)

        self.repo_root = self.tmp / "repo"
        _git("clone", "-q", str(self.origin), str(self.repo_root), cwd=self.tmp)
        _git("config", "user.email", "test@cmru.test", cwd=self.repo_root)
        _git("config", "user.name", "cmru test", cwd=self.repo_root)
        return self

    def clone_workspace(self, branch: str, *, path_name: str = "workspace") -> Path:
        path = self.tmp / path_name
        _git("clone", "-q", str(self.origin), str(path), cwd=self.tmp)
        _git("config", "user.email", "test@cmru.test", cwd=path)
        _git("config", "user.name", "cmru test", cwd=path)
        _git("checkout", "-q", "-b", branch, cwd=path)
        return path

    def add_worktree(self, branch: str, *, path_name: str = "workspace") -> Path:
        """A REAL ``git worktree`` of repo_root, matching what
        transaction.create_workspace() does in production — required for
        anything that calls ``git worktree ...``/``git branch ...`` against
        repo_root (list_retained_workspaces, remove_workspace). clone_workspace()
        makes an independent clone instead, which is fine for push/fetch-only
        tests but not for those."""
        path = self.tmp / path_name
        _git("worktree", "add", "-q", "-b", branch, str(path), "main", cwd=self.repo_root)
        return path

    def __exit__(self, *_exc) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


def _project(name: str, *, paths: list[str] | None = None, steps=None):
    return SimpleNamespace(
        name=name,
        cwd=name,
        paths=paths or [name],
        steps=steps or {},
        project_root=Path(name),
        github_token="test-credential",
        known_project_names=frozenset(),
    )


def _github_config():
    return cli.GitHubConfig(
        owner="octocat", repo="demo", token="test-credential", owner_type="user",
    )


@pytest.fixture(autouse=True)
def mocked_invocation_context(monkeypatch):
    """Transaction tests replace the loader with a lightweight fake config."""
    monkeypatch.setattr(
        cli,
        "resolve_invocation_context",
        lambda path: SimpleNamespace(
            config_path=Path(path).resolve(), project_name=None, scope="estate",
        ),
    )
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(cli, "_read_origin_tag_refs", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        lambda _root, _base, project, **_kwargs: getattr(project, "git_tag", True),
    )
    monkeypatch.setattr(
        cli, "_project_config_paths_at_snapshot",
        lambda _root, _base, _config_path, _configs, names: {
            name: Path(name) / "cmru.toml" for name in names
        },
    )


def test_child_args_replaces_absolute_config_with_snapshot_relative_path(tmp_path):
    config = tmp_path / "nested" / "cmru.toml"
    config.parent.mkdir()
    config.write_text("", encoding="utf-8")

    assert cli._child_release_args(
        ["alpha", "--config", str(config)], config, tmp_path, forward_from=None,
    ) == ["alpha", "--config", "nested/cmru.toml"]


def test_child_args_removes_parent_only_resume_option(tmp_path):
    config = tmp_path / "cmru.toml"
    config.write_text("", encoding="utf-8")

    assert cli._child_release_args(
        ["--resume", "/tmp/retained", "alpha"], config, tmp_path, forward_from=None,
    ) == ["alpha", "--config", "cmru.toml"]


def test_required_gate_rejects_project_without_run_tests(tmp_path):
    with pytest.raises(RuntimeError, match="no release gate"):
        cli._run_release_gates(tmp_path, {"alpha": _project("alpha")}, ["alpha"])


def test_build_step_config_defaults_every_project_subprocess_to_quiet():
    """The normal orchestration console is summary-only for every project step."""
    command = cli.Command(label="t", argv=["true"], cwd=".")

    assert cli._build_step_config("run-tests", [command]).quiet is True
    assert cli._build_step_config("prepare", [command]).quiet is True
    assert cli._build_step_config("build", [command]).quiet is True
    assert cli._build_step_config("push", [command]).quiet is True


def test_required_gate_runs_declared_command(tmp_path, monkeypatch):
    project = _project("alpha", steps={"run-tests": [object()]})
    calls: list[tuple[str, Path, object]] = []
    monkeypatch.setattr(cli, "_git", lambda *_args, **_kwargs: "a" * 40)
    monkeypatch.setattr(
        cli, "run_project_step",
        lambda _project, step, root, _logs, **kwargs: calls.append(
            (step, root, kwargs.get("protected_env")),
        ),
    )

    cli._run_release_gates(tmp_path, {"alpha": project}, ["alpha"])

    assert calls == [
        ("run-tests", tmp_path, {"CMRU_RELEASE_GATE_COMMIT": "a" * 40}),
    ]


def test_prepare_commits_only_declared_generated_paths(tmp_path, monkeypatch):
    project = _project("alpha")
    project.commit_generated = ("generated",)
    monkeypatch.setattr(cli, "_worktree_changed_paths", lambda _root: ["alpha/generated/result.txt"])
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kwargs: calls.append((argv, kwargs)))

    assert cli._commit_prepared_generated(tmp_path, project) is True
    assert calls[0][0] == ["git", "add", "-A", "--", "alpha/generated/result.txt"]
    assert calls[1][0][-1] == "chore(alpha): prepare release inputs"


def test_prepare_rejects_undeclared_write(tmp_path, monkeypatch):
    project = _project("alpha")
    project.commit_generated = ("generated",)
    monkeypatch.setattr(cli, "_worktree_changed_paths", lambda _root: ["alpha/not-allowed.txt"])

    with pytest.raises(RuntimeError, match="undeclared paths"):
        cli._commit_prepared_generated(tmp_path, project)


def test_prepare_generates_and_commits_declared_changelog(tmp_path, monkeypatch):
    """A changelog-only release has a source-first prepare commit before its gate."""
    project = _project("alpha")
    project.changelog = "CHANGES.md"
    generated: list[tuple] = []
    committed: list[object] = []

    import cmru.changelog
    monkeypatch.setattr(
        cmru.changelog, "generate_release_changelog",
        lambda *args, **kwargs: generated.append((args, kwargs)) or True,
    )
    monkeypatch.setattr(cli, "_commit_prepared_generated", lambda *_args: committed.append(True) or True)
    monkeypatch.setattr(
        cli, "_pending_release_notes_or_refuse",
        lambda *_args, **_kwargs: SimpleNamespace(version="1.0.0"),
    )
    monkeypatch.setattr(cli, "_fold_pending_release_notes", lambda *_args, **_kwargs: False)

    cli._prepare_release_projects(tmp_path, {"alpha": project}, ["alpha"], minor=True)

    assert generated[0][0][:2] == (tmp_path, project)
    assert generated[0][1]["minor"] is True
    assert committed == [True]


def test_worktree_changed_paths_accepts_clean_git_queries(tmp_path):
    """A clean diff has empty stdout, not an absent Git result."""
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    assert cli._worktree_changed_paths(tmp_path) == []


def test_uncommitted_release_paths_flags_only_the_dirty_project():
    with _OriginAndClone() as h:
        (h.repo_root / "alpha").mkdir()
        (h.repo_root / "alpha" / "untracked.txt").write_text("oops\n")
        ordered = {"alpha": _project("alpha"), "beta": _project("beta")}

        dirty = cli._uncommitted_release_paths(h.repo_root, ordered, ["alpha", "beta"])

        assert list(dirty) == ["alpha"]
        assert dirty["alpha"] == ["alpha/untracked.txt"]


def test_uncommitted_release_paths_ignores_files_outside_declared_project_paths():
    with _OriginAndClone() as h:
        (h.repo_root / "unrelated.txt").write_text("scratch notes\n")
        ordered = {"alpha": _project("alpha")}

        assert cli._uncommitted_release_paths(h.repo_root, ordered, ["alpha"]) == {}


def test_release_aborts_before_creating_a_workspace_when_a_released_project_is_dirty(monkeypatch):
    with _OriginAndClone() as h:
        config = h.repo_root / "cmru.toml"
        config.write_text("", encoding="utf-8")
        (h.repo_root / "alpha").mkdir()
        (h.repo_root / "alpha" / "untracked.txt").write_text("oops\n")

        project = _project("alpha")
        loaded = (h.repo_root, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
                  SimpleNamespace(), _github_config(), SimpleNamespace())
        calls: list[object] = []

        monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
        monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
        monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
        monkeypatch.setattr(
            transaction, "create_workspace", lambda _root, *, base, **_kw: calls.append("created"),
        )
        monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: calls.append("ran-child") or 0)

        exc = cli.main(["release", "--config", str(config), "alpha"])

        assert exc == 4  # exit_codes.REFUSED: uncommitted paths, nothing changed
        # It never got as far as fetching origin or creating the isolated worktree.
        assert calls == []


def test_release_proceeds_when_uncommitted_changes_are_explicitly_allowed(monkeypatch):
    with _OriginAndClone() as h:
        config = h.repo_root / "cmru.toml"
        config.write_text("", encoding="utf-8")
        (h.repo_root / "alpha").mkdir()
        (h.repo_root / "alpha" / "untracked.txt").write_text("oops\n")

        project = _project("alpha")
        loaded = (h.repo_root, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
                  SimpleNamespace(), _github_config(), SimpleNamespace())
        workspace = transaction.ReleaseWorkspace(h.repo_root, h.repo_root / "release", "cmru/release/x", "a" * 40)
        calls: list[object] = []

        monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
        monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
        monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
        monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
        monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
        monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
        monkeypatch.setattr(transaction, "create_workspace", lambda _root, *, base, **_kw: workspace)
        monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: calls.append("ran-child") or 0)
        monkeypatch.setattr(transaction, "remove_workspace", lambda _w: None)
        monkeypatch.setattr(transaction, "remove_backup_branch", lambda _w, **_kwargs: None)
        monkeypatch.setattr(
            transaction, "_sync_local_main_result",
            lambda _root, **_kwargs: transaction._SyncLocalMainResult(True),
        )

        exc = cli.main(["release", "--config", str(config), "alpha", "--allow-uncommitted"])

        assert exc == 0
        assert "ran-child" in calls


def test_release_refuses_unsupported_git_before_creating_candidate_or_running_child(
    tmp_path, monkeypatch, capsys,
):
    config = tmp_path / "cmru.toml"
    config.write_text("", encoding="utf-8")
    project = _project("alpha")
    loaded = (tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
              SimpleNamespace(), _github_config(), SimpleNamespace())
    calls = []
    git_calls = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(transaction, "source_git_root_for_projects", lambda root, _projects: root)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli, "run_local_git", lambda _root, *args, **_kwargs: (
        git_calls.append(args)
        or SimpleNamespace(returncode=129, stdout="", stderr="unknown option: --exists")
    ))
    monkeypatch.setattr(
        transaction, "fetch_origin_main", lambda *_args, **_kwargs: calls.append("fetch"),
    )
    monkeypatch.setattr(
        transaction, "create_workspace", lambda *_args, **_kwargs: calls.append("workspace"),
    )
    monkeypatch.setattr(
        transaction, "run_child", lambda *_args, **_kwargs: calls.append("child"),
    )

    result = cli.main(["release", "--config", str(config), "alpha"])

    assert result == 1
    assert calls == ["fetch"]
    assert git_calls == [(
        "show-ref", "--exists", "refs/tags/__cmru_tag_inspection_probe__",
    )]
    assert "requires Git 2.43 or newer" in capsys.readouterr().err


def test_dry_run_is_not_blocked_by_uncommitted_release_path_changes(monkeypatch):
    """--dry-run has no publish step to protect against silently-omitted local
    edits, and "I have uncommitted work I haven't committed yet" is exactly the
    state you'd run a preview in — the preflight must not fire for it."""
    with _OriginAndClone() as h:
        config = h.repo_root / "cmru.toml"
        config.write_text("", encoding="utf-8")
        (h.repo_root / "alpha").mkdir()
        (h.repo_root / "alpha" / "untracked.txt").write_text("oops\n")

        project = _project("alpha")
        loaded = (h.repo_root, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
                  SimpleNamespace(), _github_config(), SimpleNamespace())
        workspace = transaction.ReleaseWorkspace(h.repo_root, h.repo_root / "release", "cmru/release/x", "a" * 40)
        calls: list[object] = []

        monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
        monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
        monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
        monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
        monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
        monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
        monkeypatch.setattr(transaction, "create_workspace", lambda _root, *, base, **_kw: workspace)
        monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: calls.append("ran-child") or 0)
        monkeypatch.setattr(transaction, "remove_workspace", lambda _w: None)
        monkeypatch.setattr(transaction, "remove_backup_branch", lambda _w, **_kwargs: None)
        monkeypatch.setattr(
            transaction, "_sync_local_main_result",
            lambda _root, **_kwargs: transaction._SyncLocalMainResult(True),
        )

        exc = cli.main(["release", "--config", str(config), "alpha", "--dry-run"])

        assert exc == 0
        assert "ran-child" in calls  # never hit the exit(2) uncommitted-changes gate


@pytest.mark.parametrize("use_internal_snapshot", [False, True])
def test_release_ignores_ambient_snapshot_and_uses_only_launcher_handoff(
    tmp_path, monkeypatch, use_internal_snapshot,
):
    config = tmp_path / "cmru.toml"
    config.write_text(
        """
[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"
[orchestration]
project_order = ["alpha"]
[project.alpha]
prefix = "alpha-v"
cwd = "alpha"
""",
        encoding="utf-8",
    )
    project = _project("alpha")
    loaded = (tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
              SimpleNamespace(), _github_config(), SimpleNamespace())
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "a" * 40)
    calls: list[object] = []
    workspace_bases = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(transaction, "source_git_root_for_projects", lambda root, _projects: root)
    monkeypatch.setattr(cli, "_configure_native_release_logging", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setattr(transaction, "backup_was_pushed", lambda *_args: False)
    monkeypatch.setattr(transaction, "read_release_results", lambda *_args: {})
    monkeypatch.setenv(
        "CMRU_RELEASE_PREFLIGHT_SNAPSHOT", f"{tmp_path.resolve()}:{'c' * 40}",
    )
    monkeypatch.setattr(
        cli, "apply_release_env",
        lambda *_args: (
            os.environ.__setitem__(
                "CMRU_RELEASE_PREFLIGHT_SNAPSHOT", f"{tmp_path.resolve()}:{'d' * 40}",
            ),
            monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, "999999999"),
        ),
    )
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    handoff_base = "a" * 40
    fetched_base = handoff_base if use_internal_snapshot else "b" * 40
    fetched = []
    monkeypatch.setattr(
        transaction, "fetch_origin_main",
        lambda *_args, **_kwargs: fetched.append(True) or fetched_base,
    )
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        cli, "run_local_git",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(
        cli, "_require_local_tag_inspection_support",
        lambda _root: calls.append("tag-inspection-preflight"),
    )
    monkeypatch.setattr(
        transaction, "create_workspace",
        lambda _root, *, base, **_kw: workspace_bases.append(base) or calls.append("workspace") or workspace,
    )
    monkeypatch.setattr(transaction, "write_release_tag_snapshot", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(transaction, "clear_plan_refused", lambda *_args: None)
    monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: calls.append(list(args)) or 0)
    monkeypatch.setattr(transaction, "remove_workspace", lambda _workspace: calls.append("removed"))
    monkeypatch.setattr(transaction, "remove_backup_branch", lambda _workspace, **_kwargs: calls.append("backup-removed"))
    monkeypatch.setattr(transaction, "forget_release_scope", lambda _root, _w: None)
    monkeypatch.setattr(
        transaction, "_sync_local_main_result",
        lambda _root, **_kwargs: calls.append("synced") or transaction._SyncLocalMainResult(True),
    )

    argv = [
            "release", "--config", str(config), "alpha",
            "--discard", "logs", "--discard", "artifacts",
        ]
    if use_internal_snapshot:
        snapshot_fd, snapshot_writer = os.pipe()
        payload = f"{tmp_path.resolve()}:{handoff_base}".encode("utf-8")
        assert os.write(snapshot_writer, payload) == len(payload)
        os.close(snapshot_writer)
        monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, str(snapshot_fd))
    exc = cli.main(argv)

    assert exc == 0
    assert fetched == [True]
    assert workspace_bases == [handoff_base if use_internal_snapshot else fetched_base]
    assert not any(isinstance(call, tuple) for call in calls)
    assert calls.index("tag-inspection-preflight") < calls.index("workspace")
    assert [
        "alpha", "--discard", "logs", "--discard", "artifacts",
        "--config", "cmru.toml",
    ] in calls
    assert "backup-removed" in calls
    assert "synced" in calls
    assert "removed" in calls


def test_multi_family_release_preflights_origin_policies_before_dispatch(
    tmp_path, monkeypatch, capsys,
):
    config = tmp_path / "cmru.toml"
    config.write_text("[project]\n", encoding="utf-8")
    untagged = _project("untagged")
    untagged.git_tag = False
    tagged = _project("tagged")
    tagged.git_tag = False  # caller checkout can lag behind origin/main policy
    untagged_root = tmp_path / "untagged-repo"
    tagged_root = tmp_path / "tagged-repo"
    untagged.project_root = untagged_root / "untagged"
    tagged.project_root = tagged_root / "tagged"
    loaded = (
        tmp_path,
        {"untagged": untagged, "tagged": tagged},
        ["untagged", "tagged"], ["untagged", "tagged"],
        ["untagged", "tagged"], "project-first", {}, SimpleNamespace(),
        _github_config(), SimpleNamespace(),
    )
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda *_args: {untagged_root: [untagged], tagged_root: [tagged]},
    )
    fetched = []
    monkeypatch.setattr(
        transaction, "fetch_origin_main",
        lambda root, **_kwargs: fetched.append(root) or "f" * 40,
    )
    origin_configs = {
        untagged_root: (
            '[project]\nid = "untagged"\nprefix = "untagged-v"\n'
            "[project.release]\ngit_tag = false\n"
        ),
        tagged_root: (
            '[project]\nid = "tagged"\nprefix = "tagged-v"\n'
            "[project.release]\ngit_tag = true\n"
        ),
    }
    monkeypatch.setattr(
        cli, "_read_git_path_at_commit",
        lambda root, *_args, **_kwargs: origin_configs[root],
    )
    monkeypatch.setattr(
        cli, "_resolve_git_file_at_commit",
        lambda root, _revision, path, **_kwargs: (path, origin_configs[root]),
    )
    checked = []

    def refuse_tagged_family(root):
        checked.append(root)
        if root == tagged_root:
            raise RuntimeError("local tag inspection requires Git 2.43 or newer")

    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", refuse_tagged_family)
    monkeypatch.setattr(
        cli, "_dispatch_independent_git_families",
        lambda *_args, **_kwargs: pytest.fail("release family dispatched before full preflight"),
    )

    result = cli.main([
        "release", "untagged,tagged", "--config", str(config),
    ])

    assert result == 1
    assert fetched == [untagged_root, tagged_root]
    assert checked == [tagged_root]
    assert "local tag inspection requires Git 2.43 or newer" in capsys.readouterr().err


def test_multi_family_release_with_untagged_origin_policies_needs_no_tag_support(
    tmp_path, monkeypatch,
):
    config = tmp_path / "cmru.toml"
    config.write_text("[project]\n", encoding="utf-8")
    projects = [_project("left"), _project("right")]
    roots = [tmp_path / "left-repo", tmp_path / "right-repo"]
    for project, root in zip(projects, roots, strict=True):
        project.git_tag = True  # caller checkout is stale; origin/main is untagged
        project.project_root = root / project.name
    loaded = (
        tmp_path,
        {project.name: project for project in projects},
        [project.name for project in projects],
        [project.name for project in projects],
        [project.name for project in projects], "project-first", {}, SimpleNamespace(),
        _github_config(), SimpleNamespace(),
    )
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda *_args: {root: [project] for root, project in zip(roots, projects, strict=True)},
    )
    fetched = []
    monkeypatch.setattr(
        transaction, "fetch_origin_main",
        lambda root, **_kwargs: fetched.append(root) or "f" * 40,
    )
    origin_configs = {
        root: (
            f'[project]\nid = "{project.name}"\n'
            f'prefix = "{project.name}-v"\n'
            "[project.release]\ngit_tag = false\n"
        )
        for root, project in zip(roots, projects, strict=True)
    }
    monkeypatch.setattr(
        cli, "_read_git_path_at_commit",
        lambda root, *_args, **_kwargs: origin_configs[root],
    )
    monkeypatch.setattr(
        cli, "_resolve_git_file_at_commit",
        lambda root, _revision, path, **_kwargs: (
            path, origin_configs[root],
        ),
    )
    monkeypatch.setattr(
        cli, "_require_local_tag_inspection_support",
        lambda _root: pytest.fail("untagged release required Git 2.43 tag support"),
    )
    dispatched = []
    monkeypatch.setattr(
        cli, "_dispatch_independent_git_families",
        lambda *_args, **kwargs: dispatched.append(kwargs["origin_main_snapshots"]) or 0,
    )

    assert cli.main(["release", "left,right", "--config", str(config)]) == 0
    assert fetched == roots
    assert dispatched == [{root: "f" * 40 for root in roots}]


def test_multi_family_preflight_fetch_failure_stops_before_dispatch(
    tmp_path, monkeypatch, capsys,
):
    config = tmp_path / "cmru.toml"
    config.write_text("[project]\n", encoding="utf-8")
    projects = [_project("left"), _project("right")]
    roots = [tmp_path / "left-repo", tmp_path / "right-repo"]
    for project, root in zip(projects, roots, strict=True):
        project.project_root = root / project.name
    loaded = (
        tmp_path,
        {project.name: project for project in projects},
        [project.name for project in projects],
        [project.name for project in projects],
        [project.name for project in projects], "project-first", {}, SimpleNamespace(),
        _github_config(), SimpleNamespace(),
    )
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda *_args: {root: [project] for root, project in zip(roots, projects, strict=True)},
    )
    fetched = []

    def fail_second_fetch(root, **_kwargs):
        fetched.append(root)
        if root == roots[1]:
            raise RuntimeError("origin/main fetch refused")
        return "f" * 40

    monkeypatch.setattr(transaction, "fetch_origin_main", fail_second_fetch)
    monkeypatch.setattr(
        cli, "_dispatch_independent_git_families",
        lambda *_args, **_kwargs: pytest.fail("family dispatched after preflight fetch failure"),
    )

    assert cli.main(["release", "left,right", "--config", str(config)]) == 1
    assert fetched == roots
    assert "origin/main fetch refused" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("project_root", "stdout", "returncode", "expected_error"),
    [
        ("outside", "", 0, "outside Git family"),
        ("inside", "", 1, "Failed to read demo release policy"),
        ("inside", "invalid = [", 0, "Invalid project config"),
        (
            "inside", '[project]\nid = "demo"\nprefix = "demo-v"\n', 0,
            "project.id, project.prefix, and project.release.git_tag are required",
        ),
        (
            "inside",
            '[project]\nid = "demo"\nprefix = "demo-v"\n'
            "[project.release]\ngit_tag = 1\n",
            0,
            "git_tag must be explicitly true or false",
        ),
    ],
)
def test_snapshot_tag_policy_refuses_missing_or_invalid_facts(
    tmp_path, monkeypatch, project_root, stdout, returncode, expected_error,
):
    repo_root = tmp_path / "repo"
    selected_root = tmp_path / project_root if project_root == "outside" else repo_root / "demo"
    project = SimpleNamespace(name="demo", project_root=selected_root)
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )

    def fake_read(*_args, **_kwargs):
        if returncode:
            raise RuntimeError("Failed to read demo release policy: snapshot read failed")
        return stdout

    monkeypatch.setattr(cli, "_read_git_path_at_commit", fake_read)

    with pytest.raises(RuntimeError, match=expected_error):
        cli._project_git_tag_policy_at_snapshot(repo_root, "f" * 40, project)


def test_snapshot_tag_policy_requires_project_root(tmp_path, monkeypatch):
    project = SimpleNamespace(name="demo", project_root=None)
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )
    monkeypatch.setattr(
        cli, "run_local_git",
        lambda *_args, **_kwargs: pytest.fail("read a policy without an authoritative project root"),
    )

    with pytest.raises(RuntimeError, match="project_root is required"):
        cli._project_git_tag_policy_at_snapshot(tmp_path, "f" * 40, project)


def test_snapshot_tag_policy_resolves_relative_project_root(tmp_path, monkeypatch):
    project = SimpleNamespace(name="demo", project_root=Path("projects/demo"))
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )
    seen = []
    monkeypatch.setattr(
        cli, "_read_git_path_at_commit",
        lambda root, revision, path, **_kwargs: seen.append((root, revision, path))
        or '[project]\nid = "demo"\nprefix = "demo-v"\n'
        "[project.release]\ngit_tag = false\n",
    )

    assert cli._project_git_tag_policy_at_snapshot(tmp_path, "f" * 40, project) is False
    assert seen == [(tmp_path, "f" * 40, Path("projects/demo/cmru.toml"))]


def test_snapshot_policy_path_comes_from_the_origin_orchestration_file(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    config_path = repo_root / "cmru.orchestration.toml"
    base = "f" * 40
    project = SimpleNamespace(name="demo", project_root=repo_root / "old/demo")
    configs = {"demo": project}
    read_paths = []
    resolved_paths = []
    monkeypatch.setattr(
        cli, "_project_git_tag_policy_at_snapshot",
        _real_project_git_tag_policy_at_snapshot,
    )

    def fake_read(_root, revision, path, **_kwargs):
        read_paths.append(path)
        assert revision == base
        return (
            '[project]\nid = "demo"\nprefix = "demo-v"\n'
            "[project.release]\ngit_tag = true\n"
        )

    monkeypatch.setattr(cli, "_read_git_path_at_commit", fake_read)
    monkeypatch.setattr(
        cli, "_resolve_git_file_at_commit",
        lambda _root, revision, path, **_kwargs: (
            resolved_paths.append(path) or path,
            '[orchestration.project.demo]\nconfig = "new/demo/cmru.toml"\n'
            if path == Path("cmru.orchestration.toml")
            else "[project.release]\ngit_tag = true\n",
        ),
    )
    paths = _real_project_config_paths_at_snapshot(
        repo_root, base, config_path, configs, ["demo"],
    )

    assert paths == {"demo": Path("new/demo/cmru.toml")}
    assert cli._project_git_tag_policy_at_snapshot(
        repo_root, base, project, project_config_rel=paths["demo"],
    ) is True
    assert read_paths == [Path("new/demo/cmru.toml")]
    assert resolved_paths == [Path("cmru.orchestration.toml"), Path("new/demo/cmru.toml")]


def test_snapshot_project_config_direct_file_uses_its_snapshot_path(tmp_path):
    repo_root = tmp_path / "repo"
    _init_repo(repo_root)
    project_config = repo_root / "projects" / "demo" / "cmru.toml"
    project_config.parent.mkdir(parents=True)
    project_config.write_text("[project.release]\ngit_tag = true\n", encoding="utf-8")
    _git("add", "projects/demo/cmru.toml", cwd=repo_root)
    _git("commit", "-q", "-m", "add project config", cwd=repo_root)
    revision = _git("rev-parse", "HEAD", cwd=repo_root)
    project = SimpleNamespace(name="demo", project_root=repo_root / "old")
    paths = _real_project_config_paths_at_snapshot(
        repo_root, revision, project_config,
        {"demo": project}, ["demo"],
    )

    assert paths == {"demo": Path("projects/demo/cmru.toml")}


def test_snapshot_reader_resolves_project_config_symlinks_inside_git_tree(tmp_path):
    repo_root = tmp_path / "repo"
    _init_repo(repo_root)
    shared = repo_root / "shared"
    shared.mkdir()
    (shared / "cmru.toml").write_text(
        "[project.release]\ngit_tag = true\n", encoding="utf-8",
    )
    project = repo_root / "project"
    project.mkdir()
    (project / "cmru.toml").symlink_to("../shared/cmru.toml")
    (repo_root / "alias").symlink_to("project")
    (repo_root / "cmru.orchestration.toml").write_text(
        '[orchestration.project.demo]\nconfig = "project/cmru.toml"\n',
        encoding="utf-8",
    )
    _git(
        "add", "shared/cmru.toml", "project/cmru.toml", "alias",
        "cmru.orchestration.toml", cwd=repo_root,
    )
    _git("commit", "-q", "-m", "add symlinked project config", cwd=repo_root)
    revision = _git("rev-parse", "HEAD", cwd=repo_root)

    expected = "[project.release]\ngit_tag = true\n"
    assert cli._read_git_path_at_commit(
        repo_root, revision, Path("project/cmru.toml"), source_label="origin/main",
    ) == expected
    assert cli._read_git_path_at_commit(
        repo_root, revision, Path("alias/cmru.toml"), source_label="origin/main",
    ) == expected
    assert _real_project_config_paths_at_snapshot(
        repo_root, revision, repo_root / "cmru.orchestration.toml",
        {"demo": SimpleNamespace(name="demo", project_root=repo_root / "old/demo")},
        ["demo"],
    ) == {"demo": Path("shared/cmru.toml")}


def test_snapshot_and_candidate_follow_orchestration_link_selected_by_caller(tmp_path, monkeypatch):
    source_root = tmp_path / "source"
    _init_repo(source_root)
    target_orchestration = source_root / "cfg" / "cmru.orchestration.toml"
    target_project_config = source_root / "cfg" / "demo" / "cmru.toml"
    old_orchestration = source_root / "cfg" / "old" / "cmru.orchestration.toml"
    old_project_config = source_root / "cfg" / "old" / "demo" / "cmru.toml"
    target_orchestration.parent.mkdir(parents=True)
    target_project_config.parent.mkdir(parents=True)
    old_orchestration.parent.mkdir(parents=True)
    old_project_config.parent.mkdir(parents=True)
    target_orchestration.write_text(
        '[orchestration.project.demo]\nconfig = "demo/cmru.toml"\n',
        encoding="utf-8",
    )
    target_project_config.write_text(
        "[project.release]\ngit_tag = true\n", encoding="utf-8",
    )
    old_orchestration.write_text(
        '[orchestration.project.demo]\nconfig = "demo/cmru.toml"\n',
        encoding="utf-8",
    )
    old_project_config.write_text(
        "[project.release]\ngit_tag = false\n", encoding="utf-8",
    )
    invocation_config = source_root / "cmru.orchestration.toml"
    invocation_config.symlink_to("cfg/cmru.orchestration.toml")
    _git(
        "add", "cfg/cmru.orchestration.toml", "cfg/demo/cmru.toml",
        "cfg/old/cmru.orchestration.toml", "cfg/old/demo/cmru.toml",
        "cmru.orchestration.toml", cwd=source_root,
    )
    _git("commit", "-q", "-m", "add symlinked orchestration config", cwd=source_root)
    revision = _git("rev-parse", "HEAD", cwd=source_root)

    # The caller still resolves the link to the old target while the source
    # snapshot and retained candidate resolve the same selected link to cfg/.
    invocation_config.unlink()
    invocation_config.symlink_to("cfg/old/cmru.orchestration.toml")
    monkeypatch.setattr(
        cli, "resolve_invocation_context",
        lambda *_args, **_kwargs: SimpleNamespace(
            config_path=old_orchestration.resolve(),
            config_reference_path=invocation_config,
        ),
    )
    config_reference = cli._resolve_config(str(invocation_config))
    candidate_root = tmp_path / "candidate"
    _git("clone", "-q", str(source_root), str(candidate_root), cwd=tmp_path)
    repo_alias = tmp_path / "repo-alias"
    repo_alias.symlink_to(source_root, target_is_directory=True)
    aliased_config_reference = repo_alias / "cmru.orchestration.toml"
    configs = {
        "demo": SimpleNamespace(name="demo", project_root=source_root / "old/demo"),
    }

    assert _real_project_config_paths_at_snapshot(
        source_root, revision, config_reference, configs, ["demo"],
    ) == {"demo": Path("cfg/demo/cmru.toml")}
    assert _real_project_config_paths_in_candidate(
        source_root, candidate_root, config_reference, configs, ["demo"],
    ) == {"demo": Path("cfg/demo/cmru.toml")}
    assert _real_project_config_paths_at_snapshot(
        source_root, revision, aliased_config_reference, configs, ["demo"],
    ) == {"demo": Path("cfg/demo/cmru.toml")}
    assert _real_project_config_paths_in_candidate(
        source_root, candidate_root, aliased_config_reference, configs, ["demo"],
    ) == {"demo": Path("cfg/demo/cmru.toml")}


def test_selected_config_link_can_have_alias_filename(tmp_path):
    source_root = tmp_path / "source"
    _init_repo(source_root)
    target_orchestration = source_root / "cfg" / "cmru.orchestration.toml"
    project_config = source_root / "cfg" / "demo" / "cmru.toml"
    target_orchestration.parent.mkdir(parents=True)
    project_config.parent.mkdir(parents=True)
    target_orchestration.write_text(
        '[orchestration.project.demo]\nconfig = "demo/cmru.toml"\n',
        encoding="utf-8",
    )
    project_config.write_text("[project]\nid = \"demo\"\n", encoding="utf-8")
    selected_link = source_root / "current.toml"
    selected_link.symlink_to("cfg/cmru.orchestration.toml")
    _git(
        "add", "cfg/cmru.orchestration.toml", "cfg/demo/cmru.toml", "current.toml",
        cwd=source_root,
    )
    _git("commit", "-q", "-m", "add aliased orchestration filename", cwd=source_root)
    revision = _git("rev-parse", "HEAD", cwd=source_root)
    candidate_root = tmp_path / "candidate"
    _git("clone", "-q", str(source_root), str(candidate_root), cwd=tmp_path)
    configs = {
        "demo": SimpleNamespace(name="demo", project_root=source_root / "cfg/demo"),
    }

    expected = {"demo": Path("cfg/demo/cmru.toml")}
    assert _real_project_config_paths_at_snapshot(
        source_root, revision, selected_link, configs, ["demo"],
    ) == expected
    assert _real_project_config_paths_in_candidate(
        source_root, candidate_root, selected_link, configs, ["demo"],
    ) == expected
    assert cli._child_release_args([], selected_link, source_root, forward_from=None) == [
        "--config", "current.toml",
    ]


def test_direct_project_config_path_resolves_snapshot_and_candidate_symlinks(tmp_path):
    source_root = tmp_path / "source"
    _init_repo(source_root)
    shared_config = source_root / "shared" / "cmru.toml"
    shared_config.parent.mkdir()
    shared_config.write_text("[project.release]\ngit_tag = false\n", encoding="utf-8")
    project_config = source_root / "demo" / "cmru.toml"
    project_config.parent.mkdir()
    project_config.symlink_to("../shared/cmru.toml")
    _git("add", "shared/cmru.toml", "demo/cmru.toml", cwd=source_root)
    _git("commit", "-q", "-m", "add symlinked project config", cwd=source_root)
    revision = _git("rev-parse", "HEAD", cwd=source_root)

    # Keep the caller's config path on the old regular file while snapshot/candidate
    # contains the symlink, as happens when the caller checkout is behind origin.
    project_config.unlink()
    project_config.write_text("[project.release]\ngit_tag = true\n", encoding="utf-8")
    candidate_root = tmp_path / "candidate"
    _git("clone", "-q", str(source_root), str(candidate_root), cwd=tmp_path)
    configs = {"demo": SimpleNamespace(name="demo", project_root=project_config.parent)}

    assert _real_project_config_paths_at_snapshot(
        source_root, revision, project_config, configs, ["demo"],
    ) == {"demo": Path("shared/cmru.toml")}
    assert _real_project_config_paths_in_candidate(
        source_root, candidate_root, project_config, configs, ["demo"],
    ) == {"demo": Path("shared/cmru.toml")}


def test_project_config_symlink_target_must_match_loader_filename(tmp_path):
    repo_root = tmp_path / "repo"
    _init_repo(repo_root)
    project_config = repo_root / "project" / "cmru.toml"
    project_config.parent.mkdir(parents=True)
    target = repo_root / "shared" / "policy.toml"
    target.parent.mkdir()
    target.write_text("[project.release]\ngit_tag = true\n", encoding="utf-8")
    project_config.symlink_to("../shared/policy.toml")
    orchestration = repo_root / "cmru.orchestration.toml"
    orchestration.write_text(
        '[orchestration.project.demo]\nconfig = "project/cmru.toml"\n',
        encoding="utf-8",
    )
    _git("add", "project/cmru.toml", "shared/policy.toml", "cmru.orchestration.toml", cwd=repo_root)
    _git("commit", "-q", "-m", "add config symlink with wrong target basename", cwd=repo_root)
    revision = _git("rev-parse", "HEAD", cwd=repo_root)

    with pytest.raises(RuntimeError, match="project config symlink target must be named cmru.toml"):
        _real_project_config_paths_at_snapshot(
            repo_root, revision, orchestration,
            {"demo": SimpleNamespace(name="demo", project_root=repo_root / "project")},
            ["demo"],
        )


def test_snapshot_reader_refuses_symlink_escape_from_git_tree(tmp_path):
    repo_root = tmp_path / "repo"
    _init_repo(repo_root)
    project = repo_root / "project"
    project.mkdir()
    (project / "cmru.toml").symlink_to("../../outside/cmru.toml")
    _git("add", "project/cmru.toml", cwd=repo_root)
    _git("commit", "-q", "-m", "add escaping config symlink", cwd=repo_root)
    revision = _git("rev-parse", "HEAD", cwd=repo_root)

    with pytest.raises(RuntimeError, match="Symlink escapes the Git family"):
        cli._read_git_path_at_commit(
            repo_root, revision, Path("project/cmru.toml"), source_label="origin/main",
        )


def test_snapshot_config_path_refuses_unsupported_internal_config_name(tmp_path):
    repo_root = tmp_path / "repo"
    _init_repo(repo_root)
    (repo_root / "other.toml").write_text("invalid = true\n", encoding="utf-8")
    _git("add", "other.toml", cwd=repo_root)
    _git("commit", "-q", "-m", "add unsupported config", cwd=repo_root)
    revision = _git("rev-parse", "HEAD", cwd=repo_root)

    with pytest.raises(RuntimeError, match="Unsupported CMRU config path in Git family"):
        _real_project_config_paths_at_snapshot(
            repo_root, revision, repo_root / "other.toml",
            {"demo": SimpleNamespace(name="demo", project_root=repo_root / "demo")},
            ["demo"],
        )


@pytest.mark.parametrize(
    ("orchestration_text", "expected_error"),
    [
        ("invalid = [", "Invalid orchestration config"),
        ("[orchestration.project.other]\nconfig='other/cmru.toml'\n", "has no config path"),
        (
            '[orchestration.project.demo]\nconfig = "../demo/cmru.toml"\n',
            "must stay inside the family",
        ),
        (
            '[orchestration.project.demo]\nconfig = "demo/other.toml"\n',
            "must stay inside the family",
        ),
        ('[orchestration.project.demo]\nconfig = " "\n', "non-empty relative path"),
    ],
)
def test_snapshot_orchestration_path_refuses_missing_or_unsafe_config_paths(
    tmp_path, monkeypatch, orchestration_text, expected_error,
):
    repo_root = tmp_path / "repo"
    config_path = repo_root / "cmru.orchestration.toml"
    base = "f" * 40
    monkeypatch.setattr(
        cli, "_resolve_git_file_at_commit",
        lambda _root, _revision, path, **_kwargs: (path, orchestration_text),
    )

    with pytest.raises(RuntimeError, match=expected_error):
        _real_project_config_paths_at_snapshot(
            repo_root, base, config_path,
            {"demo": SimpleNamespace(name="demo", project_root=repo_root / "demo")},
            ["demo"],
        )


def test_snapshot_orchestration_read_failure_stops_before_policy_lookup(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    monkeypatch.setattr(
        cli, "_resolve_git_file_at_commit",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("Failed to read orchestration config from origin/main")
        ),
    )

    with pytest.raises(RuntimeError, match="Failed to read orchestration config"):
        _real_project_config_paths_at_snapshot(
            repo_root, "f" * 40, repo_root / "cmru.orchestration.toml",
            {"demo": SimpleNamespace(name="demo", project_root=repo_root / "demo")},
            ["demo"],
        )


def test_candidate_orchestration_path_uses_retained_candidate_config(tmp_path):
    source_root = tmp_path / "source"
    candidate_root = tmp_path / "candidate"
    _init_repo(candidate_root)
    config_path = source_root / "cmru.orchestration.toml"
    candidate_config = candidate_root / "cmru.orchestration.toml"
    candidate_config.write_text(
        '[orchestration.project.demo]\nconfig = "new/demo/cmru.toml"\n',
        encoding="utf-8",
    )
    candidate_project_config = candidate_root / "new" / "demo" / "cmru.toml"
    candidate_project_config.parent.mkdir(parents=True)
    candidate_project_config.write_text(
        "[project.release]\ngit_tag = true\n", encoding="utf-8",
    )
    _git("add", "cmru.orchestration.toml", "new/demo/cmru.toml", cwd=candidate_root)
    _git("commit", "-q", "-m", "record candidate config", cwd=candidate_root)

    paths = _real_project_config_paths_in_candidate(
        source_root, candidate_root, config_path,
        {"demo": SimpleNamespace(name="demo", project_root=source_root / "old/demo")},
        ["demo"],
    )

    assert paths == {"demo": Path("new/demo/cmru.toml")}


def test_candidate_direct_project_config_uses_recorded_project_path(tmp_path):
    source_root = tmp_path / "source"
    _init_repo(source_root)
    config_path = source_root / "projects/demo/cmru.toml"
    config_path.parent.mkdir(parents=True)
    config_path.write_text("[project.release]\ngit_tag = false\n", encoding="utf-8")
    _git("add", "projects/demo/cmru.toml", cwd=source_root)
    _git("commit", "-q", "-m", "add project config", cwd=source_root)
    paths = _real_project_config_paths_in_candidate(
        source_root, source_root, config_path,
        {"demo": SimpleNamespace(name="demo", project_root=source_root / "old/demo")},
        ["demo"],
    )

    assert paths == {"demo": Path("projects/demo/cmru.toml")}


def test_candidate_orchestration_read_failure_refuses_resume(tmp_path):
    source_root = tmp_path / "source"
    candidate_root = tmp_path / "candidate"
    _init_repo(candidate_root)
    (candidate_root / "README.md").write_text("candidate without config\n", encoding="utf-8")
    _git("add", "README.md", cwd=candidate_root)
    _git("commit", "-q", "-m", "candidate without config", cwd=candidate_root)
    with pytest.raises(RuntimeError, match="Tracked path is missing from retained candidate"):
        _real_project_config_paths_in_candidate(
            source_root, candidate_root,
            source_root / "cmru.orchestration.toml",
            {"demo": SimpleNamespace(name="demo", project_root=source_root / "demo")},
            ["demo"],
        )


@pytest.mark.parametrize(
    ("content", "expected_error"),
    [
        ("invalid = [", "Invalid project config"),
        (
            '[project]\nid = "demo"\nprefix = "demo-v"\n'
            "[project.release]\ngit_tag = 1\n",
            "git_tag must be explicitly true or false",
        ),
    ],
)
def test_candidate_tag_policy_refuses_invalid_project_policy(
    tmp_path, content, expected_error,
):
    candidate_root = tmp_path / "candidate"
    _init_repo(candidate_root)
    project_config_rel = Path("demo/cmru.toml")
    candidate_config = candidate_root / project_config_rel
    candidate_config.parent.mkdir(parents=True)
    candidate_config.write_text(content, encoding="utf-8")
    _git("add", project_config_rel.as_posix(), cwd=candidate_root)
    _git("commit", "-q", "-m", "record candidate config", cwd=candidate_root)

    with pytest.raises(RuntimeError, match=expected_error):
        cli._project_git_tag_policy_in_candidate(
            candidate_root, "demo", project_config_rel,
        )


def test_candidate_tag_policy_refuses_missing_project_config(tmp_path):
    candidate_root = tmp_path / "candidate"
    _init_repo(candidate_root)
    (candidate_root / "README.md").write_text("candidate without config\n", encoding="utf-8")
    _git("add", "README.md", cwd=candidate_root)
    _git("commit", "-q", "-m", "candidate without config", cwd=candidate_root)
    with pytest.raises(RuntimeError, match="Tracked path is missing from retained candidate"):
        cli._project_git_tag_policy_in_candidate(
            candidate_root, "demo", Path("demo/cmru.toml"),
        )


def test_resume_checks_tag_policy_from_committed_candidate_before_running_child(
    tmp_path, monkeypatch,
):
    source_root = tmp_path / "source"
    _init_repo(source_root)
    candidate_root = tmp_path / "retained"
    _init_repo(candidate_root)
    config_path = tmp_path / "external" / "cmru.orchestration.toml"
    project = cli.ProjectConfig(
        "demo", {}, {}, project_root=source_root / "demo", git_tag=False,
        github_token="token",
    )
    loaded = (
        source_root, {"demo": project}, ["demo"], ["demo"], ["demo"],
        "project-first", {}, SimpleNamespace(), _github_config(), SimpleNamespace(),
    )
    workspace = transaction.ReleaseWorkspace(
        source_root, candidate_root, "cmru-release-test", "a" * 40,
    )
    candidate_config = candidate_root / "demo" / "cmru.toml"
    candidate_config.parent.mkdir(parents=True)
    candidate_config.write_text(
        '[project]\nid = "demo"\nprefix = "demo-v"\n'
        "[project.release]\ngit_tag = true\n",
        encoding="utf-8",
    )
    _git("add", "demo/cmru.toml", cwd=candidate_root)
    _git("commit", "-q", "-m", "record candidate config", cwd=candidate_root)
    events = []

    monkeypatch.setattr(cli, "_resolve_config", lambda _path: config_path)
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli.transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        cli.transaction, "read_release_scope_for_path", lambda _path: ["demo"],
    )
    monkeypatch.setattr(
        cli.transaction, "resume_workspace", lambda *_args, **_kwargs: workspace,
    )
    monkeypatch.setattr(
        cli.transaction, "assert_resume_workspace_committed",
        lambda _path: events.append("candidate-committed"),
    )
    monkeypatch.setattr(
        cli, "_assert_resume_candidate_is_safe_to_replay",
        lambda *_args, **_kwargs: events.append("candidate-safe"),
    )
    monkeypatch.setattr(
        cli, "_require_local_tag_inspection_support",
        lambda _root: events.append("tag-support"),
    )
    monkeypatch.setattr(
        cli.transaction, "run_child",
        lambda *_args, **_kwargs: events.append("child") or 0,
    )
    monkeypatch.setattr(cli.transaction, "retain_success_outputs", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(cli.transaction, "remove_backup_branch", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli.transaction, "remove_workspace", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli.transaction, "forget_release_scope", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "_sync_local_main_result",
        lambda *_args, **_kwargs: transaction._SyncLocalMainResult(True),
    )

    assert cli.main([
        "release", "--resume", str(candidate_root), "--config", str(config_path),
    ]) == 0
    assert events == ["candidate-committed", "candidate-safe", "tag-support", "child"]


@pytest.mark.parametrize("handoff_kind", ["malformed", "wrong-root", "bad-hash"])
def test_snapshot_handoff_rejects_malformed_identity(tmp_path, monkeypatch, handoff_kind):
    repo_root = tmp_path / "repo"
    handoff = {
        "malformed": "not-a-handoff",
        "wrong-root": f"{tmp_path / 'other'}:{'a' * 40}",
        "bad-hash": f"{repo_root}:{'z' * 40}",
    }[handoff_kind]
    with pytest.raises(RuntimeError, match="invalid CMRU preflighted origin/main snapshot handoff"):
        cli._consume_release_snapshot_handoff(repo_root, handoff)


def test_snapshot_handoff_refuses_commit_missing_from_family_object_store(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    monkeypatch.setattr(
        cli, "run_local_git",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1, stdout="", stderr="unknown commit",
        ),
    )

    with pytest.raises(RuntimeError, match="preflighted origin/main commit is unavailable"):
        cli._consume_release_snapshot_handoff(
            repo_root, f"{repo_root.resolve()}:{'a' * 40}",
        )


def test_release_refuses_handoff_after_origin_main_moves(tmp_path, monkeypatch, capsys):
    config = tmp_path / "cmru.toml"
    config.write_text("", encoding="utf-8")
    project = _project("alpha")
    loaded = (
        tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [],
        "project-first", {}, SimpleNamespace(), _github_config(), SimpleNamespace(),
    )
    read_fd, write_fd = os.pipe()
    checked_base = "a" * 40
    assert os.write(
        write_fd, f"{tmp_path.resolve()}:{checked_base}".encode("utf-8"),
    ) == len(f"{tmp_path.resolve()}:{checked_base}".encode("utf-8"))
    os.close(write_fd)
    monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, str(read_fd))
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(transaction, "project_git_family_groups", lambda root, projects: {root: projects})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(
        cli, "run_local_git",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda *_args, **_kwargs: "b" * 40)
    monkeypatch.setattr(
        transaction, "create_workspace",
        lambda *_args, **_kwargs: pytest.fail("workspace created after origin/main moved"),
    )

    assert cli.main(["release", "alpha", "--config", str(config)]) == 4  # refused, nothing changed
    err = capsys.readouterr().err
    assert "origin/main changed after the multi-family release preflight" in err
    assert "unexpected" not in err


@pytest.mark.parametrize("fd_value", ["not-an-int", "0", "999999999"])
def test_main_rejects_invalid_snapshot_pipe_descriptor(tmp_path, monkeypatch, fd_value, capsys):
    monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, fd_value)

    assert cli.main(["status", "--config", str(tmp_path / "cmru.toml")]) == 2
    assert "invalid internal release snapshot pipe" in capsys.readouterr().err


def test_main_rejects_regular_file_as_snapshot_pipe(tmp_path, monkeypatch, capsys):
    data = tmp_path / "not-a-pipe"
    data.write_text("payload", encoding="utf-8")
    fd = os.open(data, os.O_RDONLY)
    monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, str(fd))

    assert cli.main(["status", "--config", str(tmp_path / "cmru.toml")]) == 2
    assert "expected an inherited pipe descriptor" in capsys.readouterr().err


def test_snapshot_pipe_refuses_oversized_payload(tmp_path, monkeypatch):
    read_fd, write_fd = os.pipe()
    os.close(write_fd)
    monkeypatch.setenv(cli._RELEASE_PREFLIGHT_SNAPSHOT_FD_ENV, str(read_fd))
    real_read = cli.os.read
    monkeypatch.setattr(
        cli.os,
        "read",
        lambda fd, size: b"x" * 8193 if fd == read_fd else real_read(fd, size),
    )

    with pytest.raises(RuntimeError, match="snapshot handoff payload is too large"):
        cli._read_release_snapshot_handoff_from_pipe()


def test_parent_reverts_promotion_and_reports_sync_failure_on_child_failure(
    tmp_path, monkeypatch, capsys,
):
    _init_repo(tmp_path)
    config = tmp_path / "cmru.toml"
    config.write_text(
        """
[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"
[orchestration]
project_order = ["alpha"]
[project.alpha]
prefix = "alpha-v"
cwd = "alpha"
""",
        encoding="utf-8",
    )
    project = _project("alpha")
    loaded = (tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
              SimpleNamespace(), _github_config(), SimpleNamespace())
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "a" * 40)
    calls: list[object] = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(transaction, "create_workspace", lambda _root, *, base, **_kw: workspace)
    monkeypatch.setattr(transaction, "write_release_tag_snapshot", lambda *_args, **_kwargs: None)
    # Child fails after the candidate cycle started; the new parent must never
    # infer that source history needs a compensating revert.
    monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: calls.append(list(args)) or 1)
    monkeypatch.setattr(transaction, "plan_was_refused", lambda _root, _w: False)
    monkeypatch.setattr(
        transaction, "revert_promotion",
        lambda _w, *, from_sha=None: calls.append("reverted") or transaction.RevertResult(ok=True, reverted=True),
    )
    monkeypatch.setattr(
        transaction, "_sync_local_main_result",
        lambda _root, **_kwargs: calls.append("synced") or transaction._SyncLocalMainResult(
            False,
            "Could not sync local main automatically: caller checkout is dirty; local main was left untouched.",
        ),
    )
    remove_calls: list[object] = []
    monkeypatch.setattr(transaction, "remove_workspace", lambda _w: remove_calls.append("removed"))
    monkeypatch.setattr(transaction, "remove_backup_branch", lambda _w, **_kwargs: remove_calls.append("backup-removed"))

    exc = cli.main(["release", "--config", str(config), "alpha"])

    assert exc == 1
    assert "reverted" not in calls
    assert "synced" in calls
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "caller checkout is dirty" in output
    assert "rebase conflict" not in output
    assert "candidate was not promoted" in output
    # A failed release retains the worktree/branch for inspection — cleanup must not run.
    assert remove_calls == []


def test_parent_skips_revert_when_promotion_never_landed(tmp_path, monkeypatch):
    _init_repo(tmp_path)
    config = tmp_path / "cmru.toml"
    config.write_text(
        """
[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"
[orchestration]
project_order = ["alpha"]
[project.alpha]
prefix = "alpha-v"
cwd = "alpha"
""",
        encoding="utf-8",
    )
    project = _project("alpha")
    loaded = (tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
              SimpleNamespace(), _github_config(), SimpleNamespace())
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "a" * 40)
    calls: list[object] = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(cli, "_require_local_tag_inspection_support", lambda _root: None)
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(transaction, "create_workspace", lambda _root, *, base, **_kw: workspace)
    monkeypatch.setattr(transaction, "write_release_tag_snapshot", lambda *_args, **_kwargs: None)
    # Child fails before ever reaching promote_workspace (e.g. gates failed).
    monkeypatch.setattr(transaction, "run_child", lambda _workspace, args, **kwargs: 1)
    monkeypatch.setattr(transaction, "plan_was_refused", lambda _root, _w: False)
    monkeypatch.setattr(transaction, "promotion_landed", lambda _root, _w: False)
    monkeypatch.setattr(
        transaction, "revert_promotion",
        lambda _w, **_kw: calls.append("reverted") or transaction.RevertResult(ok=True, reverted=True),
    )
    monkeypatch.setattr(
        transaction, "_sync_local_main_result",
        lambda _root, **_kwargs: calls.append("synced") or transaction._SyncLocalMainResult(True),
    )

    exc = cli.main(["release", "--config", str(config), "alpha"])

    assert exc == 1
    assert "reverted" not in calls   # nothing to revert — promotion never landed
    assert "synced" in calls         # local main is still resynced regardless


def test_release_rejects_the_removed_abandon_option(tmp_path, capsys):
    assert cli.main(["release", "--resume", str(tmp_path / "retained"),
                     "--abandon", "all-previous", "--config", str(tmp_path / "cmru.toml")]) == 2
    assert "unrecognized arguments: --abandon" in capsys.readouterr().err




def test_local_main_ahead_does_not_abort_but_names_the_touched_project_paths(
    tmp_path, monkeypatch,
):
    # KI-238: the release never reads local main (it resets to fetched
    # origin/main), and refs/heads/main is shared with concurrent sessions, so
    # ahead commits are advisory -- and the ones that touch a released project
    # are exactly the work the caller probably meant to include.
    monkeypatch.setattr(transaction, "local_main_divergence", lambda _root, **_kw: (2, 0))
    monkeypatch.setattr(
        transaction, "_git",
        lambda _root, *args, **_kw: (
            "demo/pkg/mod.py\n" if "log" in args else pytest.fail(args)
        ),
    )
    report = transaction.local_main_divergence_report(tmp_path, paths=["demo"])
    assert (report.ahead, report.behind, report.error) == (2, 0, None)
    assert report.touched == ("demo/pkg/mod.py",)


def test_local_main_behind_is_reported_but_allowed(tmp_path, monkeypatch):
    monkeypatch.setattr(transaction, "local_main_divergence", lambda _root, **_kw: (0, 3))

    report = transaction.local_main_divergence_report(tmp_path)
    # No scope given: the touched-path question is UNDETERMINED, not "none".
    assert (report.ahead, report.behind, report.touched) == (0, 3, None)


def test_ahead_paths_against_a_real_repo_scopes_to_the_released_projects(tmp_path):
    # KI-238 boundary: the ahead set is filtered by pathspec, so a concurrent
    # session's commit under another project's directory cannot make a release
    # of THIS project look like it is omitting its own work.
    def git(*argv, check=True):
        return subprocess.run(
            ["git", *argv], cwd=tmp_path, check=check, capture_output=True, text=True,
            env={**os.environ,
                 "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"},
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("1", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "mod.py").write_text("2", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "demo work")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "tool.py").write_text("3", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "another session")

    assert transaction.ahead_paths(tmp_path, paths=["demo"]) == ["demo/mod.py"]
    assert transaction.ahead_paths(tmp_path, paths=["other"]) == ["other/tool.py"]
    # No scope is NOT "nothing touched": it is "the question was not answerable".
    assert transaction.ahead_paths(tmp_path, paths=[]) is None
    report = transaction.local_main_divergence_report(tmp_path, paths=["demo", "other"])
    assert report.ahead == 2 and report.touched == ("demo/mod.py", "other/tool.py")


def test_tester_gate_maps_the_deepest_cockpit_mount_to_docker_host_path(tmp_path):
    repo = Path("/workspaces/vbpub/.worktrees/release")
    mountinfo = (
        "1 0 0:1 / / rw - overlay overlay rw\n"
        "2 1 0:2 /home/vb/vbpub /workspaces/vbpub rw - ext4 /dev/vda rw\n"
    )

    assert tester_gate._physical_path(repo, mountinfo) == Path("/home/vb/vbpub/.worktrees/release")


def test_tester_gate_uses_explicit_container_workdir_and_no_shell(monkeypatch, tmp_path):
    monkeypatch.setattr(tester_gate, "_physical_path", lambda _path: Path("/host/repo"))

    argv = tester_gate.build_docker_command(
        tmp_path, "cmru", ["/opt/tester-venv/bin/python", "-m", "pytest", "tests", "-q"],
        image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    assert argv == [
        "docker", "run", "--cgroup-parent=dev-gates.slice", "--rm", "--init",
        "--mount", "type=bind,src=/host/repo,dst=/worktree",
        "--workdir", "/worktree/cmru", "--memory", "3g", "--memory-swap", "16g",
        "--cpus", "1.5", "--pids-limit", "4096",
        "tester-unified:test",
        "/opt/tester-venv/bin/python", "-m", "pytest", "tests", "-q",
    ]


def test_tester_gate_rejects_paths_outside_the_worktree(tmp_path):
    with pytest.raises(ValueError, match="relative path"):
        tester_gate.build_docker_command(
            tmp_path, "../ciu", ["true"], image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
            pids_limit="4096", cgroup_parent="dev-gates.slice",
        )


def test_tester_gate_command_builder_rejects_unbounded_cpu_limit(tmp_path):
    with pytest.raises(ValueError, match="minimum 0.00001 CPUs"):
        tester_gate.build_docker_command(
            tmp_path, ".", ["true"], image="tester-unified:test", memory="3g",
            memory_swap="16g", cpus="0", pids_limit="4096", cgroup_parent="dev-gates.slice",
        )


def test_tester_gate_resolves_a_consumer_cwd_against_its_git_worktree(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    consumer = repo / "nyxloom"
    consumer.mkdir()

    root, relative = tester_gate._resolve_worktree_context(consumer, ".")

    assert root == repo.resolve()
    assert relative == "nyxloom"


def test_tester_gate_refuses_a_non_git_caller(tmp_path):
    with pytest.raises(SystemExit, match="not inside a Git worktree"):
        tester_gate._resolve_worktree_context(tmp_path, ".")


def test_tester_gate_no_sidecar_by_default_adds_no_docker_wiring(monkeypatch, tmp_path):
    monkeypatch.setattr(tester_gate, "_physical_path", lambda _path: Path("/host/repo"))

    argv = tester_gate.build_docker_command(
        tmp_path, "cmru", ["true"], image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    assert "--network" not in argv
    assert not any("DOCKER_HOST" in part for part in argv)


def test_tester_gate_sidecar_name_attaches_network_and_docker_host(monkeypatch, tmp_path):
    monkeypatch.setattr(tester_gate, "_physical_path", lambda _path: Path("/host/repo"))

    argv = tester_gate.build_docker_command(
        tmp_path, "modern-debian-tools-python-debug", ["true"], sidecar_name="cmru-tester-dind-abc123",
        image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    assert "--network" in argv
    assert "container:cmru-tester-dind-abc123" in argv
    assert "-e" in argv
    assert "DOCKER_HOST=tcp://localhost:2375" in argv


_DIND_LIMITS = {"memory": "2g", "cpus": "1.5", "pids_limit": "2048"}


def test_dind_sidecar_starts_polls_readiness_yields_name_then_tears_down(monkeypatch):
    calls: list[list[str]] = []
    ready_after = 2
    probe_count = {"n": 0}

    def fake_run(argv, **_kw):
        calls.append(argv)
        if argv[:2] == ["docker", "run"]:
            return SimpleNamespace(returncode=0, stdout="containerid\n")
        if argv[:2] == ["docker", "exec"]:
            probe_count["n"] += 1
            ready = probe_count["n"] >= ready_after
            return SimpleNamespace(returncode=0 if ready else 1, stdout="29.6.2\n" if ready else "")
        if argv[:2] in (["docker", "stop"], ["docker", "rm"]):
            return SimpleNamespace(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {argv}")

    monkeypatch.setattr(tester_gate.subprocess, "run", fake_run)
    monkeypatch.setattr(tester_gate.time, "sleep", lambda _s: None)

    with tester_gate.dind_sidecar("docker@sha256:" + "b" * 64, cgroup_parent="dev-gates.slice", **_DIND_LIMITS) as name:
        assert name.startswith("cmru-tester-dind-")
        used_name = name

    start_call = next(c for c in calls if c[:2] == ["docker", "run"])
    assert "--cgroup-parent=dev-gates.slice" in start_call
    assert "--privileged" in start_call
    assert "--init" in start_call
    assert "--pull=never" in start_call
    assert start_call[start_call.index("--memory") + 1] == "2g"
    assert start_call[start_call.index("--cpus") + 1] == "1.5"
    assert start_call[start_call.index("--pids-limit") + 1] == "2048"
    assert used_name in start_call
    assert probe_count["n"] >= ready_after  # readiness was actually polled, not assumed
    stop_call = next(c for c in calls if c[:2] == ["docker", "stop"])
    assert used_name in stop_call
    rm_call = next(c for c in calls if c[:3] == ["docker", "rm", "-f"])
    assert rm_call[-1] == used_name


def test_dind_sidecar_tears_down_even_when_the_body_raises(monkeypatch):
    stopped = []

    def fake_run(argv, **_kw):
        if argv[:2] == ["docker", "run"]:
            return SimpleNamespace(returncode=0, stdout="containerid\n")
        if argv[:2] == ["docker", "exec"]:
            return SimpleNamespace(returncode=0, stdout="29.6.2\n")
        if argv[:2] == ["docker", "stop"]:
            stopped.append(argv)
            return SimpleNamespace(returncode=0, stdout="")
        if argv[:2] == ["docker", "rm"]:
            return SimpleNamespace(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {argv}")

    monkeypatch.setattr(tester_gate.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="boom"):
        with tester_gate.dind_sidecar("docker@sha256:" + "b" * 64, cgroup_parent="dev-gates.slice", **_DIND_LIMITS) as _name:
            raise RuntimeError("boom")

    assert len(stopped) == 1


def test_dind_sidecar_raises_if_never_ready_within_timeout(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(tester_gate.time, "monotonic", lambda: clock["t"])

    def fake_sleep(seconds):
        clock["t"] += seconds

    monkeypatch.setattr(tester_gate.time, "sleep", fake_sleep)

    def fake_run(argv, **_kw):
        if argv[:2] == ["docker", "run"]:
            return SimpleNamespace(returncode=0, stdout="containerid\n")
        if argv[:2] == ["docker", "exec"]:
            return SimpleNamespace(returncode=1, stdout="")  # never ready
        if argv[:2] in (["docker", "stop"], ["docker", "rm"]):
            return SimpleNamespace(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {argv}")

    monkeypatch.setattr(tester_gate.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="did not become ready"):
        with tester_gate.dind_sidecar("docker@sha256:" + "b" * 64, ready_timeout=2.0, cgroup_parent="dev-gates.slice", **_DIND_LIMITS):
            pass  # pragma: no cover — never reached


_PROBE_DIGEST = "debian@sha256:" + "a" * 64
_CLEAN_EVENTS = "pids.events max 0\nmemory.events low 0\nmemory.events oom_kill 0\n"


def _clean_gate_run(captured, root):
    """Fake ``subprocess.run`` for a mocked ``build_docker_command``: every
    launch "succeeds" and leaves the clean cgroup-events file the in-container
    wrapper would have written at the path ``main`` asked for."""
    def run(*_args, **_kwargs):
        events = root / captured["events_file"]
        events.parent.mkdir(parents=True, exist_ok=True)
        events.write_text(_CLEAN_EVENTS, encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="")
    return run


def test_tester_gate_main_wires_enable_docker_through_a_dind_sidecar(monkeypatch, tmp_path):
    captured = {}
    monkeypatch.setattr(
        tester_gate, "build_docker_command",
        lambda *args, **kwargs: captured.update(kwargs) or ["true"],
    )
    monkeypatch.setattr(tester_gate, "check_slice_unit", lambda *_: (True, "ok"))
    monkeypatch.setenv("CMRU_TESTER_UNIFIED_IMAGE", "tester-unified:test")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PROBE_IMAGE", _PROBE_DIGEST)
    monkeypatch.setenv("CMRU_TESTER_CPUS", "1.5")
    monkeypatch.setenv("CMRU_TESTER_PIDS_LIMIT", "4096")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PARENT", "dev-gates.slice")
    monkeypatch.setenv("CMRU_TESTER_DIND_IMAGE", "docker@sha256:" + "b" * 64)
    monkeypatch.setenv("CMRU_TESTER_DIND_MEMORY", "2g")
    monkeypatch.setenv("CMRU_TESTER_DIND_CPUS", "1.5")
    monkeypatch.setenv("CMRU_TESTER_DIND_PIDS_LIMIT", "2048")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_FORWARD_VAR", "dev-background.slice")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_FORWARD_GATES_VAR", "dev-gates.slice")
    monkeypatch.setenv("CMRU_TESTER_MEMORY", "3g")
    monkeypatch.setenv("CMRU_TESTER_MEMORY_SWAP", "16g")
    monkeypatch.setattr(tester_gate.subprocess, "run", _clean_gate_run(captured, tmp_path))
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(tester_gate, "_resolve_worktree_context", lambda _cwd, _relative: (tmp_path, _relative))
    sidecar_kwargs = {}

    @contextmanager
    def fake_sidecar(image, *, cgroup_parent, memory, cpus, pids_limit):
        assert cgroup_parent == "dev-gates.slice"
        sidecar_kwargs.update(image=image, memory=memory, cpus=cpus, pids_limit=pids_limit)
        yield "cmru-tester-dind-fixedname"

    monkeypatch.setattr(tester_gate, "dind_sidecar", fake_sidecar)

    assert tester_gate.main(["--cwd", "modern-debian-tools-python-debug", "--enable-docker", "--", "true"]) == 0

    assert sidecar_kwargs == {
        "image": "docker@sha256:" + "b" * 64, "memory": "2g", "cpus": "1.5", "pids_limit": "2048",
    }
    assert captured["sidecar_name"] == "cmru-tester-dind-fixedname"
    # Placement comes from the declared gates tier, while the forwarded vars
    # are separate declarations for code running inside the gate.
    assert captured["cgroup_parent"] == "dev-gates.slice"
    assert captured["cgroup_parent_dev_background"] == "dev-background.slice"
    assert captured["cgroup_parent_dev_gates"] == "dev-gates.slice"
    assert captured["memory"] == "3g"
    assert captured["memory_swap"] == "16g"
    assert captured["cpus"] == "1.5"
    # The image resolved from the environment (args.image is None here) must
    # reach the launch VERBATIM — pins the `args.image or env or ""` resolution
    # at tester_gate.py:568 (mutation guard: an Or->And there empties it).
    assert captured["image"] == "tester-unified:test"


def test_tester_gate_main_skips_sidecar_when_docker_not_enabled(monkeypatch, tmp_path):
    captured = {}
    monkeypatch.setattr(
        tester_gate, "build_docker_command",
        lambda *args, **kwargs: captured.update(kwargs) or ["true"],
    )
    monkeypatch.setattr(tester_gate, "check_slice_unit", lambda *_: (True, "ok"))
    monkeypatch.setenv("CMRU_TESTER_UNIFIED_IMAGE", "tester-unified:test")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PROBE_IMAGE", _PROBE_DIGEST)
    monkeypatch.setenv("CMRU_TESTER_CPUS", "1.5")
    monkeypatch.setenv("CMRU_TESTER_PIDS_LIMIT", "4096")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PARENT", "dev-gates.slice")
    monkeypatch.setenv("CMRU_TESTER_MEMORY", "3g")
    monkeypatch.setenv("CMRU_TESTER_MEMORY_SWAP", "16g")
    monkeypatch.setattr(tester_gate.subprocess, "run", _clean_gate_run(captured, tmp_path))
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(tester_gate, "_resolve_worktree_context", lambda _cwd, _relative: (tmp_path, _relative))

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("dind_sidecar() must not run when --enable-docker is absent")

    monkeypatch.setattr(tester_gate, "dind_sidecar", fail_if_called)

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) == 0

    assert captured.get("sidecar_name") is None
    # Same image-resolution guard on the non-docker launch path (tester_gate.py:568).
    assert captured["image"] == "tester-unified:test"


def _full_tester_env(monkeypatch):
    """Every REQUIRED_TESTER_ENV value set, so the KI-17 aggregate preflight
    passes and a test can then isolate exactly ONE unresolvable input."""
    monkeypatch.setenv("CMRU_TESTER_UNIFIED_IMAGE", "tester-unified:test")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PARENT", "dev-gates.slice")
    monkeypatch.setenv("CMRU_TESTER_MEMORY", "3g")
    monkeypatch.setenv("CMRU_TESTER_MEMORY_SWAP", "16g")
    monkeypatch.setenv("CMRU_TESTER_CPUS", "1.5")
    monkeypatch.setenv("CMRU_TESTER_PIDS_LIMIT", "4096")
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PROBE_IMAGE", _PROBE_DIGEST)


def test_tester_gate_main_refuses_when_no_cgroup_parent_declared(monkeypatch, tmp_path, capsys):
    # Gate placement is mandatory. A copied-out direct invocation must fail
    # before the Docker command rather than launching beside production.
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_CGROUP_PARENT", raising=False)
    monkeypatch.delenv("CGROUP_PARENT_DEV_BACKGROUND", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    def fake_run(argv, **_k):
        raise AssertionError(f"Docker/git launch should not occur: {argv}")

    monkeypatch.setattr(tester_gate.subprocess, "run", fake_run)

    monkeypatch.setattr(
        tester_gate, "_resolve_worktree_context", lambda _cwd, rel: (tmp_path, rel)
    )

    exit_info = tester_gate.main(["--cwd", "cmru", "--", "true"])
    assert exit_info != 0


def test_tester_gate_main_errors_when_no_memory_resolvable(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_MEMORY", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))

    def fail_if_called(*_a, **_k):
        raise AssertionError("must not launch docker when the memory limit is unresolvable")

    monkeypatch.setattr(tester_gate.subprocess, "run", fail_if_called)

    # KI-17: main aborts up front, at the aggregate preflight, naming the one
    # missing variable and its real source — before any container spin-up.
    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_tester_gate_main_errors_when_no_memory_swap_resolvable(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_MEMORY_SWAP", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))

    def fail_if_called(*_a, **_k):
        raise AssertionError("must not launch docker when the memory-swap limit is unresolvable")

    monkeypatch.setattr(tester_gate.subprocess, "run", fail_if_called)

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_tester_gate_main_errors_when_no_cpu_limit_resolvable(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_CPUS", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(
        tester_gate.subprocess, "run",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must not launch Docker")),
    )

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_tester_gate_main_errors_when_no_probe_image_resolvable(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_CGROUP_PROBE_IMAGE", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(
        tester_gate, "check_slice_unit",
        lambda *_a: (_ for _ in ()).throw(AssertionError("must not probe without an image")),
    )

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_tester_gate_main_errors_when_no_dind_image_resolvable(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_DIND_IMAGE", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(
        tester_gate, "dind_sidecar",
        lambda *_a: (_ for _ in ()).throw(AssertionError("must not start Docker-in-Docker")),
    )

    # DIND is required by the preflight only under --enable-docker (KI-17),
    # matching where resolve_dind_image is actually reached.
    assert tester_gate.main(["--cwd", "cmru", "--enable-docker", "--", "true"]) != 0


def test_tester_gate_forwards_cgroup_parent_dev_background_into_the_container(monkeypatch, tmp_path):
    monkeypatch.setattr(tester_gate, "_physical_path", lambda _path: Path("/host/repo"))

    argv = tester_gate.build_docker_command(
        tmp_path, "cmru", ["true"], memory="3g", memory_swap="16g",
        image="tester-unified:test", cpus="1.5", pids_limit="4096",
        cgroup_parent_dev_background="dev-background.slice",
        cgroup_parent="dev-gates.slice",
    )

    assert "-e" in argv
    assert "CGROUP_PARENT_DEV_BACKGROUND=dev-background.slice" in argv


def test_tester_gate_omits_cgroup_parent_dev_background_when_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(tester_gate, "_physical_path", lambda _path: Path("/host/repo"))

    argv = tester_gate.build_docker_command(
        tmp_path, "cmru", ["true"], image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    assert not any("CGROUP_PARENT_DEV_BACKGROUND" in part for part in argv)


def test_git_common_dir_returns_none_for_an_ordinary_checkout(tmp_path):
    _init_repo(tmp_path)

    assert tester_gate._git_common_dir(tmp_path) is None


def test_git_common_dir_resolves_a_linked_worktree_to_the_shared_git_dir(tmp_path):
    main_repo = tmp_path / "main"
    _init_repo(main_repo)
    (main_repo / "f.txt").write_text("x")
    _git("add", "f.txt", cwd=main_repo)
    _git("commit", "-q", "-m", "init", cwd=main_repo)
    worktree = tmp_path / "wt"
    _git("worktree", "add", "-q", "-b", "release-test", str(worktree), cwd=main_repo)

    common = tester_gate._git_common_dir(worktree)

    assert common == (main_repo / ".git").resolve()


def test_build_docker_command_mounts_the_shared_git_dir_for_a_linked_worktree(monkeypatch, tmp_path):
    """The exact failure this closes: a release-transaction worktree's `.git`
    is a FILE pointing at an absolute host path outside the mounted subtree
    — without this extra mount, any git command needing history (not just
    the checked-out files) fails inside the gate container with `fatal: not
    a git repository`, even though the worktree itself mounted cleanly."""
    main_repo = tmp_path / "main"
    _init_repo(main_repo)
    (main_repo / "f.txt").write_text("x")
    _git("add", "f.txt", cwd=main_repo)
    _git("commit", "-q", "-m", "init", cwd=main_repo)
    worktree = tmp_path / "wt"
    _git("worktree", "add", "-q", "-b", "release-test2", str(worktree), cwd=main_repo)

    monkeypatch.setattr(tester_gate, "_physical_path", lambda p: p)

    argv = tester_gate.build_docker_command(
        worktree, "cmru", ["true"], image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    common_dir = str((main_repo / ".git").resolve())
    assert f"type=bind,src={common_dir},dst={common_dir},readonly" in argv


def test_build_docker_command_adds_no_extra_mount_for_an_ordinary_checkout(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    monkeypatch.setattr(tester_gate, "_physical_path", lambda p: p)

    argv = tester_gate.build_docker_command(
        tmp_path, "cmru", ["true"], image="tester-unified:test", memory="3g", memory_swap="16g", cpus="1.5",
        pids_limit="4096", cgroup_parent="dev-gates.slice",
    )

    assert argv.count("--mount") == 1


def test_tester_gate_main_refuses_to_launch_into_a_missing_slice(monkeypatch, tmp_path):
    # Full required env so the KI-17 preflight passes and control reaches the
    # slice existence probe — the behaviour under test here. The slice is now
    # DECLARED (the ambient var is no longer read).
    _full_tester_env(monkeypatch)
    monkeypatch.setenv("CMRU_TESTER_CGROUP_PARENT", "missing-gates.slice")
    monkeypatch.setattr(
        tester_gate, "check_slice_unit",
        lambda *_: (False, "missing-gates.slice: LoadState=not-found — the unit is not installed on this host"),
    )
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))

    def fail_if_called(*_a, **_k):
        raise AssertionError("must not launch docker into a slice that fails the existence preflight")

    monkeypatch.setattr(tester_gate.subprocess, "run", fail_if_called)

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_tester_gate_main_refuses_to_launch_without_an_explicit_image(monkeypatch, tmp_path):
    _full_tester_env(monkeypatch)
    monkeypatch.delenv("CMRU_TESTER_UNIFIED_IMAGE", raising=False)
    monkeypatch.setattr(tester_gate.Path, "cwd", staticmethod(lambda: tmp_path))

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("must not launch docker when the image is unconfigured")

    monkeypatch.setattr(tester_gate.subprocess, "run", fail_if_called)

    assert tester_gate.main(["--cwd", "cmru", "--", "true"]) != 0


def test_run_child_marks_process_as_transaction_child(
    tmp_path, monkeypatch, process_run_seam,
):
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "b" * 40)
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        observed["cwd"] = kwargs["cwd"]
        observed["env"] = kwargs["env"]
        return SimpleNamespace(returncode=17)

    process_run_seam(transaction, fake_run)
    assert transaction.run_child(workspace, ["alpha"]) == 17
    assert observed["command"][-2:] == ["release", "alpha"]
    assert observed["command"][0].endswith("cmru")
    assert observed["cwd"] == workspace.path
    assert observed["env"][transaction.CHILD_ENV] == "1"
    assert observed["env"][transaction.BRANCH_ENV] == workspace.branch


def test_run_child_passes_launcher_controller_identity_to_transaction(
    tmp_path, monkeypatch, process_run_seam,
):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "release", "cmru-release-identity", "b" * 40,
    )
    identity = {
        "version": "6.2.0",
        "wheel_sha256": "a" * 64,
        "distribution_sha256": "c" * 64,
    }
    observed = {}

    def fake_run(_command, **kwargs):
        observed.update(kwargs["env"])
        return SimpleNamespace(returncode=0)

    process_run_seam(transaction, fake_run)
    assert transaction.run_child(
        workspace, ["demo"], controller_identity=identity,
    ) == 0

    assert observed[transaction.RELEASE_CONTROLLER_VERSION_ENV] == "6.2.0"
    assert observed[transaction.RELEASE_CONTROLLER_WHEEL_SHA256_ENV] == "a" * 64
    assert observed[transaction.RELEASE_CONTROLLER_FILES_SHA256_ENV] == "c" * 64


def _refused_identity_cases():
    good = {"version": "6.2.0", "wheel_sha256": "a" * 64, "distribution_sha256": "c" * 64}
    cases = [
        ("incomplete", {key: value for key, value in good.items() if key != name})
        for name in good
    ]
    cases += [
        ("malformed", {**good, "version": ""}),
        ("malformed", {**good, "version": 6}),
        ("malformed", {**good, "wheel_sha256": "z" * 64}),
        ("malformed", {**good, "wheel_sha256": 7}),
        ("malformed", {**good, "distribution_sha256": "c" * 63}),
        ("malformed", {**good, "distribution_sha256": None}),
    ]
    return cases


@pytest.mark.parametrize(("problem", "identity"), _refused_identity_cases())
def test_run_child_refuses_an_incomplete_or_malformed_controller_identity_before_launch(
    tmp_path, monkeypatch, problem, identity,
):
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "release", "cmru-release-identity", "b" * 40,
    )
    launched = []
    monkeypatch.setattr(
        transaction.subprocess, "run", lambda *args, **kwargs: launched.append(args),
    )

    with pytest.raises(
        RuntimeError,
        match=rf"release controller identity is {problem} before child launch",
    ):
        transaction.run_child(workspace, ["demo"], controller_identity=identity)

    assert launched == []  # no child process ever ran under an unproven controller


def test_resume_requires_operator_fixes_to_be_committed_on_retained_branch():
    with _OriginAndClone() as h:
        workspace = h.clone_workspace("cmru/release/resume")
        (workspace / "README.md").write_text("corrected candidate\n")
        with pytest.raises(RuntimeError, match="Commit the fixes on that release branch"):
            transaction.assert_resume_workspace_committed(workspace)

        _git("add", "README.md", cwd=workspace)
        _git("commit", "-q", "-m", "fix: correct release candidate", cwd=workspace)
        transaction.assert_resume_workspace_committed(workspace)


def test_promote_workspace_fast_forwards_remote_main():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/abc123")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "generated.txt").write_text("prepared\n")
        _git("add", "generated.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: prepare release inputs", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/abc123", base)

        transaction.promote_workspace(workspace)  # no concurrent push — succeeds on the first try

        _git("fetch", "-q", "origin", "main", cwd=h.repo_root)
        assert _git("rev-parse", "origin/main", cwd=h.repo_root) == _git("rev-parse", "HEAD", cwd=workspace_path)


def test_promote_workspace_fails_closed_on_a_concurrent_unrelated_push():
    """A candidate that was already built must never be rebased onto a new main."""
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/race")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "generated.txt").write_text("prepared\n")
        _git("add", "generated.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: prepare release inputs", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/race", base)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "concurrent.txt").write_text("someone else\n")
        _git("add", "concurrent.txt", cwd=other)
        _git("commit", "-q", "-m", "concurrent change", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        with pytest.raises(RuntimeError, match="candidate was not promoted"):
            transaction.promote_workspace(workspace)

        _git("fetch", "-q", "origin", "main", cwd=h.repo_root)
        assert _git("rev-parse", "origin/main", cwd=h.repo_root) != _git("rev-parse", "HEAD", cwd=workspace_path)
        remote_files = _git("ls-tree", "-r", "--name-only", "origin/main", cwd=h.repo_root)
        assert "generated.txt" not in remote_files
        assert "concurrent.txt" in remote_files
        assert _git("status", "--porcelain=v1", cwd=workspace_path) == ""


def test_promote_workspace_does_not_start_a_rebase_on_a_concurrent_conflict():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/conflict")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "README.md").write_text("workspace change\n")
        _git("add", "README.md", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: workspace edits README", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/conflict", base)

        other = h.clone_workspace("scratch2", path_name="other2")
        (other / "README.md").write_text("concurrent conflicting change\n")
        _git("add", "README.md", cwd=other)
        _git("commit", "-q", "-m", "concurrent conflicting edit", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        with pytest.raises(RuntimeError, match="candidate was not promoted"):
            transaction.promote_workspace(workspace)

        # Never left mid-rebase — a retained worktree must be immediately usable.
        assert not (workspace_path / ".git" / "rebase-merge").exists()
        assert not (workspace_path / ".git" / "rebase-apply").exists()
        assert _git("status", "--porcelain=v1", cwd=workspace_path) == ""


def test_promote_workspace_leaves_candidate_and_checkpoint_unchanged_on_race():
    """A failed final promotion leaves the built candidate and progress intact."""
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/multi")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/multi", base)

        (workspace_path / "a.txt").write_text("project a\n")
        _git("add", "a.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: project a", cwd=workspace_path)
        after_a = _git("rev-parse", "HEAD", cwd=workspace_path)
        transaction.write_release_progress(h.repo_root, workspace, after_a)

        (workspace_path / "b.txt").write_text("project b\n")
        _git("add", "b.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: project b", cwd=workspace_path)

        other = h.clone_workspace("scratch3", path_name="other3")
        (other / "concurrent.txt").write_text("someone else\n")
        _git("add", "concurrent.txt", cwd=other)
        _git("commit", "-q", "-m", "concurrent change", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        with pytest.raises(RuntimeError, match="candidate was not promoted"):
            transaction.promote_workspace(workspace)

        new_checkpoint = transaction.read_release_progress(h.repo_root, workspace)
        assert new_checkpoint is not None
        assert new_checkpoint == after_a
        assert _git("rev-list", "--count", f"{new_checkpoint}..HEAD", cwd=workspace_path) == "1"
        assert _git("merge-base", new_checkpoint, "HEAD", cwd=workspace_path) == new_checkpoint


def test_promote_workspace_raises_immediately_for_a_non_race_push_failure(
    monkeypatch, tmp_path, process_run_seam,
):
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "c" * 40)
    monkeypatch.setattr(transaction, "read_release_progress", lambda *_a, **_k: None)
    calls = []

    def fake_run(argv, **_kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=1, stdout="", stderr="fatal: could not read Password\n")

    process_run_seam(transaction, fake_run)

    with pytest.raises(RuntimeError, match="could not read Password"):
        transaction.promote_workspace(workspace)

    assert len(calls) == 1  # not a race signature — no retry attempted


def test_promote_workspace_attempts_exactly_once_on_non_fast_forward(
    monkeypatch, tmp_path, process_run_seam,
):
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "c" * 40)
    rejected = SimpleNamespace(returncode=1, stdout="", stderr="! [rejected]  HEAD -> main (non-fast-forward)\n")
    calls = []

    def fake_run(argv, **_kwargs):
        calls.append(argv)
        if argv[:2] == ["git", "push"]:
            return rejected
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    process_run_seam(transaction, fake_run)

    with pytest.raises(RuntimeError, match="candidate was not promoted"):
        transaction.promote_workspace(workspace)

    push_attempts = [c for c in calls if c[:2] == ["git", "push"]]
    assert len(push_attempts) == 1


def test_resume_rejects_worktree_from_another_repository(tmp_path, monkeypatch):
    retained = tmp_path / "retained"
    retained.mkdir()
    monkeypatch.setattr(transaction, "_common_git_dir", lambda path: Path("/a") if path == tmp_path else Path("/b"))

    with pytest.raises(RuntimeError, match="not a worktree"):
        transaction.resume_workspace(tmp_path, retained)


def test_resume_adopts_only_a_validated_legacy_release_worktree():
    with _OriginAndClone() as h:
        branch = "cmru-release-20260928_120000-alpha-ab12cd"
        retained = h.add_worktree(branch, path_name="legacy-release")
        initial = _git("rev-parse", "HEAD", cwd=retained)
        legacy = transaction.ReleaseWorkspace(
            repo_root=h.repo_root, path=retained, branch=branch, base=initial,
        )
        transaction.write_release_progress(h.repo_root, legacy, initial)

        resumed = transaction.resume_workspace(h.repo_root, retained)

        assert resumed.context is not None
        record = transaction._shared_worktree().find_workspace(
            resumed.context.git_common_dir, resumed.context.worktree_path,
        )
        assert record is not None
        assert record.purpose == "cmru-legacy"
        assert resumed.context.namespace.labels["cmru.purpose"] == "release"
        assert resumed.workspace_id == resumed.context.workspace_id
        assert resumed.base == initial


def test_resume_refuses_recordless_legacy_release_without_valid_progress():
    with _OriginAndClone() as h:
        branch = "cmru-release-20260928_120001-alpha-ab12cd"
        retained = h.add_worktree(branch, path_name="legacy-release")

        with pytest.raises(RuntimeError, match="no valid CMRU release progress record"):
            transaction.resume_workspace(h.repo_root, retained)

        _top, common, _branch, _head = transaction._shared_worktree().discover_git_context(retained)
        assert transaction._shared_worktree().find_workspace(common, retained) is None


def test_resume_refuses_legacy_progress_outside_the_candidate_history():
    with _OriginAndClone() as h:
        branch = "cmru-release-20260928_120002-alpha-ab12cd"
        retained = h.add_worktree(branch, path_name="legacy-release")
        _git("checkout", "-q", "-b", "unrelated", cwd=h.repo_root)
        (h.repo_root / "README.md").write_text("unrelated commit\n")
        _git("add", "README.md", cwd=h.repo_root)
        _git("commit", "-q", "-m", "unrelated work", cwd=h.repo_root)
        unrelated = _git("rev-parse", "HEAD", cwd=h.repo_root)
        legacy = transaction.ReleaseWorkspace(
            repo_root=h.repo_root, path=retained, branch=branch, base=unrelated,
        )
        transaction.write_release_progress(h.repo_root, legacy, unrelated)

        with pytest.raises(RuntimeError, match="not an ancestor of the retained candidate"):
            transaction.resume_workspace(h.repo_root, retained)

        _top, common, _branch, _head = transaction._shared_worktree().discover_git_context(retained)
        assert transaction._shared_worktree().find_workspace(common, retained) is None


def test_push_backup_branch_force_pushes_under_its_own_name_and_records_it(
    tmp_path, monkeypatch, process_run_seam,
):
    monkeypatch.setattr(transaction, "read_release_source", lambda *_args: None)
    """KI-15: a successful push MUST be recorded as this transaction's own
    state (mark_backup_pushed) -- that record is what later tells cleanup
    apart "nothing to delete" from "delete this"."""
    _init_repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "c" * 40)
    calls = []
    real_run = transaction.subprocess.run

    def spy(argv, **kwargs):
        calls.append((argv, kwargs))
        if argv[:2] == ["git", "push"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return real_run(argv, **kwargs)  # the internal git-common-dir lookup mark_backup_pushed makes

    process_run_seam(transaction, spy)

    transaction.push_backup_branch(workspace)

    push = next(call for call in calls if call[0][:2] == ["git", "push"])
    assert push[0] == ["git", "push", "--force", "origin", "HEAD:refs/heads/cmru/release/x"]
    assert push[1]["cwd"] == workspace.path
    assert push[1]["check"] is True
    assert transaction.backup_was_pushed(tmp_path, workspace) is True


def test_remove_backup_branch_is_a_true_no_op_when_never_pushed(
    tmp_path, monkeypatch, process_run_seam,
):
    """KI-15, direction 2 -- the paired must-succeed control: a transaction
    that never called push_backup_branch (dry run, "nothing to release", or a
    refused release plan) must not even ATTEMPT a delete. A spy proves the
    git delete command itself is never invoked; a bare "no error printed"
    assertion could not distinguish that from an attempt whose output merely
    happens to be captured."""
    _init_repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "c" * 40)
    calls = []
    real_run = transaction.subprocess.run

    def spy(argv, **kwargs):
        calls.append(argv)
        return real_run(argv, **kwargs)

    process_run_seam(transaction, spy)

    transaction.remove_backup_branch(workspace)  # must not raise

    assert not any("--delete" in call for call in calls)


def test_remove_backup_branch_still_attempts_delete_when_pushed_best_effort(
    tmp_path, monkeypatch, process_run_seam,
):
    """KI-15, direction 1: when THIS transaction DID push a backup, cleanup
    must still attempt the delete -- tracking push-state must never become an
    excuse to skip a delete that is actually owed, or a real backup branch is
    left on origin forever. The attempt itself stays best-effort: output is
    captured rather than left to reach real stderr, so a failure here (as
    mocked below) must not raise."""
    _init_repo(tmp_path)
    workspace = transaction.ReleaseWorkspace(tmp_path, tmp_path / "release", "cmru/release/x", "c" * 40)
    transaction.mark_backup_pushed(tmp_path, workspace)
    calls = []
    real_run = transaction.subprocess.run

    def spy(argv, **kwargs):
        if argv[:2] == ["git", "push"]:
            calls.append((argv, kwargs))
            return SimpleNamespace(returncode=1, stdout="", stderr="error: unable to delete\n")
        return real_run(argv, **kwargs)  # the internal git-common-dir lookup backup_was_pushed makes

    process_run_seam(transaction, spy)

    transaction.remove_backup_branch(workspace)  # must not raise even though the mock "fails"

    assert calls[0][0] == ["git", "push", "origin", "--delete", "cmru/release/x"]
    assert calls[0][1]["check"] is False
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["text"] is True


def test_promotion_landed_false_before_promote_true_after():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/abc123")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "generated.txt").write_text("prepared\n")
        _git("add", "generated.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: prepare release inputs", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/abc123", base,
        )

        assert transaction.promotion_landed(h.repo_root, workspace) is False

        transaction.promote_workspace(workspace)

        assert transaction.promotion_landed(h.repo_root, workspace) is True


def test_promotion_landed_false_when_origin_advanced_past_release():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/moved")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/moved", base)
        transaction.promote_workspace(workspace)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "z.txt").write_text("z\n")
        _git("add", "z.txt", cwd=other)
        _git("commit", "-q", "-m", "someone else's release", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert transaction.promotion_landed(h.repo_root, workspace) is False


def test_revert_promotion_restores_content_and_pushes_a_revert_commit():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/def456")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "generated.txt").write_text("prepared\n")
        _git("add", "generated.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: prepare release inputs", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/def456", base,
        )
        transaction.promote_workspace(workspace)

        result = transaction.revert_promotion(workspace)
        assert result.ok is True
        assert result.reverted is True  # a revert commit was actually pushed

        origin_main = _git("rev-parse", "main", cwd=h.origin)
        show = subprocess.run(
            ["git", "show", f"{origin_main}:generated.txt"],
            cwd=h.origin, capture_output=True, text=True,
        )
        assert show.returncode != 0  # generated.txt no longer exists at origin/main's tip


def test_revert_promotion_is_a_noop_when_nothing_was_promoted():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/noop")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/noop", base)

        result = transaction.revert_promotion(workspace)
        assert result.ok is True
        assert result.reverted is False  # nothing needed undoing — distinct from "reverted"


def test_revert_promotion_fails_closed_when_origin_advanced_past_it():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/conflict")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        (workspace_path / "shared.txt").write_text("prepared\n")
        _git("add", "shared.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: prepare release inputs", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/conflict", base,
        )
        transaction.promote_workspace(workspace)

        # Someone else pushes on top before the revert lands.
        other = h.clone_workspace("scratch2", path_name="other2")
        (other / "shared.txt").write_text("someone else's edit\n")
        _git("add", "shared.txt", cwd=other)
        _git("commit", "-q", "-m", "unrelated edit", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert transaction.revert_promotion(workspace).ok is False
        # Local revert (successful or aborted) must never leave a dirty working tree.
        assert _git("status", "--porcelain", cwd=workspace_path) == ""


def test_sync_local_main_fast_forwards_when_main_is_checked_out():
    with _OriginAndClone() as h:
        other = h.clone_workspace("scratch", path_name="other")
        (other / "new.txt").write_text("x\n")
        _git("add", "new.txt", cwd=other)
        _git("commit", "-q", "-m", "advance", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert _git("branch", "--show-current", cwd=h.repo_root) == "main"
        assert transaction.sync_local_main(h.repo_root) is True
        assert _git("rev-parse", "main", cwd=h.repo_root) == _git("rev-parse", "main", cwd=h.origin)


def test_sync_local_main_updates_ref_when_main_is_not_checked_out():
    with _OriginAndClone() as h:
        _git("checkout", "-q", "-b", "other-branch", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "new.txt").write_text("y\n")
        _git("add", "new.txt", cwd=other)
        _git("commit", "-q", "-m", "advance", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert transaction.sync_local_main(h.repo_root) is True
        assert _git("rev-parse", "main", cwd=h.repo_root) == _git("rev-parse", "main", cwd=h.origin)


def test_sync_local_main_rebases_local_only_commits_instead_of_failing():
    """A release only ever commits declared, mechanical generated paths (S-REL.4a),
    so local commits made while it built essentially never touch the same files —
    a rebase should replay them on top cleanly rather than refusing outright."""
    with _OriginAndClone() as h:
        (h.repo_root / "local-work.txt").write_text("local work in progress\n")
        _git("add", "local-work.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "wip: local work while release built", cwd=h.repo_root)
        local_commit_before = _git("rev-parse", "HEAD", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "release-generated.txt").write_text("generated by the release\n")
        _git("add", "release-generated.txt", cwd=other)
        _git("commit", "-q", "-m", "chore(alpha): prepare release inputs", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert transaction.sync_local_main(h.repo_root) is True
        assert (h.repo_root / "local-work.txt").exists()
        assert (h.repo_root / "release-generated.txt").exists()
        # History stays linear — no merge commit — but the local commit WAS
        # rewritten (replayed on the new base): same message/content, new hash.
        log = _git("log", "--format=%H %s", cwd=h.repo_root).splitlines()
        assert local_commit_before not in [line.split(" ", 1)[0] for line in log]
        assert any(line.endswith("wip: local work while release built") for line in log)
        parents = _git("log", "-1", "--format=%P", cwd=h.repo_root).split()
        assert len(parents) == 1  # a rebase, not a merge commit
        # Local main is legitimately ahead of origin/main now (the developer's
        # own unpushed work) — a state KI-238 reports as an advisory warning
        # until the developer pushes it themselves.
        ahead, _behind = transaction.local_main_divergence(h.repo_root)
        assert ahead >= 1


@pytest.mark.parametrize("git_outcome", ["runtime-error", "empty"])
def test_git_path_exists_reports_unreadable_git_path(monkeypatch, tmp_path, git_outcome):
    if git_outcome == "runtime-error":
        def failing_git(*_args, **_kwargs):
            raise RuntimeError("git metadata unavailable")

        monkeypatch.setattr(transaction, "_git", failing_git)
    else:
        monkeypatch.setattr(transaction, "_git", lambda *_args, **_kwargs: "")

    assert transaction._git_path_exists(tmp_path, "rebase-merge") is None


def test_git_path_exists_resolves_relative_git_path_against_repository(monkeypatch, tmp_path):
    state = tmp_path / "metadata" / "rebase-merge"
    state.parent.mkdir()
    state.touch()
    monkeypatch.setattr(transaction, "_git", lambda *_args, **_kwargs: "metadata/rebase-merge")

    assert transaction._git_path_exists(tmp_path, "rebase-merge") is True


def test_git_path_exists_reports_oserror_without_guessing(monkeypatch, tmp_path):
    state = tmp_path / "rebase-merge"
    monkeypatch.setattr(transaction, "_git", lambda *_args, **_kwargs: str(state))

    def unreadable(_path):
        raise OSError("permission denied")

    monkeypatch.setattr(type(state), "exists", unreadable)

    assert transaction._git_path_exists(tmp_path, "rebase-merge") is None


def test_rebase_in_progress_is_unknown_when_either_layout_cannot_be_inspected(
    monkeypatch, tmp_path,
):
    observations = iter([False, None])
    monkeypatch.setattr(
        transaction, "_git_path_exists", lambda *_args, **_kwargs: next(observations),
    )

    assert transaction._rebase_in_progress(tmp_path) is None


def test_sync_local_main_refuses_clean_checkout_with_existing_rebase(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        monkeypatch.setattr(transaction, "_rebase_in_progress", lambda _root: True)
        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "a rebase is already in progress" in result.reason
        assert "no new rebase or abort was attempted" in result.reason
        assert not any(argv[1:2] == ["rebase"] for argv in calls)


def test_sync_local_main_refuses_dirty_current_main_without_rebase(
    monkeypatch, process_run_seam,
):
    """A dirty caller must not let cleanup invoke rebase or rebase-abort."""
    with _OriginAndClone() as h:
        (h.repo_root / "README.md").write_text("dirty caller edit\n")
        (h.repo_root / "untracked.txt").write_text("caller-only\n")
        local_tip_before = _git("rev-parse", "main", cwd=h.repo_root)
        content_before = (h.repo_root / "README.md").read_text()

        other = h.clone_workspace("scratch", path_name="other")
        (other / "remote.txt").write_text("remote release\n")
        _git("add", "remote.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)

        assert transaction.sync_local_main(h.repo_root) is False
        assert not any(argv[1:2] == ["rebase"] for argv in calls)
        assert not any(argv[1:3] == ["rebase", "--abort"] for argv in calls)
        assert _git("rev-parse", "main", cwd=h.repo_root) == local_tip_before
        assert (h.repo_root / "README.md").read_text() == content_before
        assert (h.repo_root / "untracked.txt").read_text() == "caller-only\n"
        result = transaction._sync_local_main_result(h.repo_root)
        assert result.ok is False
        assert "dirty" in result.reason
        assert "tracked or untracked changes" in result.reason  # REL-13: ignored files are not blanket-blocking
        assert "conflict" not in result.reason


def test_rel13_sync_local_main_ignores_ordinary_ignored_files(monkeypatch):
    """Ignored build output that origin/main does not touch must not block the sync."""
    with _OriginAndClone() as h:
        (h.repo_root / ".gitignore").write_text("*.log\ncache/\n")
        _git("add", ".gitignore", cwd=h.repo_root)
        _git("commit", "-q", "-m", "chore: ignore logs", cwd=h.repo_root)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=h.repo_root)
        (h.repo_root / "cmru.release.log").write_text("keep me\n")
        (h.repo_root / "cache").mkdir()
        (h.repo_root / "cache" / "blob").write_text("keep me too\n")

        other = h.clone_workspace("scratch", path_name="other")
        (other / "later.txt").write_text("a later main commit\n")
        _git("add", "later.txt", cwd=other)
        _git("commit", "-q", "-m", "later", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is True, result.reason
        assert (h.repo_root / "later.txt").read_text() == "a later main commit\n"
        assert (h.repo_root / "cmru.release.log").read_text() == "keep me\n"
        assert (h.repo_root / "cache" / "blob").read_text() == "keep me too\n"


def test_sync_local_main_refuses_ignored_untracked_content_before_rebase(
    monkeypatch, process_run_seam,
):
    """Ignored local content must survive when rebase would make its path tracked."""
    with _OriginAndClone() as h:
        (h.repo_root / ".gitignore").write_text("ignored-local.txt\nignored-dir/\n")
        _git("add", ".gitignore", cwd=h.repo_root)
        _git("commit", "-q", "-m", "chore: ignore local files", cwd=h.repo_root)
        (h.repo_root / "ignored-local.txt").write_text("must survive\n")
        (h.repo_root / "ignored-dir").mkdir()
        (h.repo_root / "ignored-dir" / "nested.txt").write_text("also survives\n")
        local_tip_before = _git("rev-parse", "main", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "ignored-local.txt").write_text("remote tracked file\n")
        _git("add", "ignored-local.txt", cwd=other)
        _git("commit", "-q", "-m", "track the former ignored path", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "ignored" in result.reason and "overwrite" in result.reason
        assert not any(argv[1:2] == ["rebase"] for argv in calls)
        assert not any(argv[1:3] == ["rebase", "--abort"] for argv in calls)
        assert _git("rev-parse", "main", cwd=h.repo_root) == local_tip_before
        assert (h.repo_root / "ignored-local.txt").read_text() == "must survive\n"
        assert (h.repo_root / "ignored-dir" / "nested.txt").read_text() == "also survives\n"


def test_sync_local_main_does_not_call_abort_or_claim_conflict_for_other_rebase_failure(
    monkeypatch, process_run_seam,
):
    """A failed hook is not a content conflict and needs no post-hoc guess."""
    with _OriginAndClone() as h:
        (h.repo_root / "local.txt").write_text("local\n")
        _git("add", "local.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local work", cwd=h.repo_root)
        local_tip_before = _git("rev-parse", "main", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "remote.txt").write_text("remote\n")
        _git("add", "remote.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        hook = h.repo_root / ".git" / "hooks" / "pre-rebase"
        hook.write_text("#!/bin/sh\nexit 42\n")
        hook.chmod(0o755)
        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)
        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "without establishing a content conflict" in result.reason
        assert "undetermined" in result.reason
        assert not any(argv[1:3] == ["rebase", "--abort"] for argv in calls)
        assert _git("rev-parse", "main", cwd=h.repo_root) == local_tip_before
        assert _git("status", "--porcelain", cwd=h.repo_root) == ""


def test_sync_local_main_reports_indeterminate_state_when_rebase_state_is_unknown(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        (h.repo_root / "local.txt").write_text("local\n")
        _git("add", "local.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local work", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "remote.txt").write_text("remote\n")
        _git("add", "remote.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        hook = h.repo_root / ".git" / "hooks" / "pre-rebase"
        hook.write_text("#!/bin/sh\nexit 42\n")
        hook.chmod(0o755)
        states = iter([False, None])
        monkeypatch.setattr(
            transaction, "_rebase_in_progress", lambda _root: next(states),
        )
        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "conflict state could not be determined" in result.reason
        assert "cause is undetermined" in result.reason
        assert not any(argv[1:3] == ["rebase", "--abort"] for argv in calls)


def test_sync_local_main_reports_indeterminate_state_when_ls_files_cannot_be_inspected(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        (h.repo_root / "local.txt").write_text("local\n")
        _git("add", "local.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local work", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "remote.txt").write_text("remote\n")
        _git("add", "remote.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        hook = h.repo_root / ".git" / "hooks" / "pre-rebase"
        hook.write_text("#!/bin/sh\nexit 42\n")
        hook.chmod(0o755)
        real_git = transaction._git

        def failing_ls_files(repo_root, *args, **kwargs):
            if args == ("ls-files", "-u"):
                raise RuntimeError("index inspection unavailable")
            return real_git(repo_root, *args, **kwargs)

        monkeypatch.setattr(transaction, "_git", failing_ls_files)
        calls: list[list[str]] = []
        real_run = subprocess.run

        def spy_run(argv, *args, **kwargs):
            calls.append(list(argv))
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, spy_run)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "conflict state could not be determined" in result.reason
        assert "local main was not claimed to be synchronized" in result.reason
        assert not any(argv[1:3] == ["rebase", "--abort"] for argv in calls)


def test_sync_local_main_aborts_cleanly_on_real_conflict():
    with _OriginAndClone() as h:
        (h.repo_root / "README.md").write_text("local edit\n")
        _git("add", "README.md", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local edit to README", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "README.md").write_text("conflicting release edit\n")
        _git("add", "README.md", cwd=other)
        _git("commit", "-q", "-m", "conflicting release edit", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        result = transaction._sync_local_main_result(h.repo_root)
        assert result.ok is False
        assert _git("status", "--porcelain", cwd=h.repo_root) == ""  # rebase --abort ran
        assert (h.repo_root / "README.md").read_text() == "local edit\n"  # untouched
        reason = result.reason
        assert "genuine conflict" in reason
        assert "dirty" not in reason


def test_sync_local_main_reports_conflict_when_abort_fails(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        (h.repo_root / "README.md").write_text("local edit\n")
        _git("add", "README.md", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local edit to README", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "README.md").write_text("conflicting release edit\n")
        _git("add", "README.md", cwd=other)
        _git("commit", "-q", "-m", "conflicting release edit", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        calls: list[list[str]] = []
        real_run = subprocess.run

        def fail_abort(argv, *args, **kwargs):
            calls.append(list(argv))
            if list(argv) == ["git", "rebase", "--abort"]:
                return SimpleNamespace(returncode=1)
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, fail_abort)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "genuine conflict" in result.reason
        assert "automatic rebase cleanup failed" in result.reason
        assert "was aborted" not in result.reason
        assert ["git", "rebase", "--abort"] in calls


@pytest.mark.parametrize(
    (
        "block_abort",
        "fail_conflict_inspection",
        "expected_reason",
        "unexpected_reason",
        "expected_rebase_state",
    ),
    [
        (
            False,
            False,
            "in-progress state was aborted successfully",
            "could not be aborted",
            False,
        ),
        (
            True,
            False,
            "in-progress state could not be aborted",
            "was aborted successfully",
            True,
        ),
        (
            False,
            True,
            "conflict state could not be determined",
            "in-progress state was aborted successfully",
            False,
        ),
    ],
)
def test_sync_local_main_classifies_real_interrupted_rebase_abort(
    monkeypatch,
    block_abort,
    fail_conflict_inspection,
    expected_reason,
    unexpected_reason,
    expected_rebase_state,
):
    with _OriginAndClone() as h:
        (h.repo_root / "local.txt").write_text("local\n")
        _git("add", "local.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "local work", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "remote.txt").write_text("remote\n")
        _git("add", "remote.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        original_main = _git("rev-parse", "main", cwd=h.repo_root)
        hook_dir = h.repo_root / ".git" / "cmru-test-hooks"
        hook_dir.mkdir()
        _git(
            "config",
            "--local",
            "core.hooksPath",
            str(hook_dir),
            cwd=h.repo_root,
        )
        hook_pids = h.repo_root / ".git" / "cmru-test-hook-pids"
        hook_script = (
            "#!/bin/sh\n"
            "set -eu\n"
            'git_dir=$(git rev-parse --git-dir)\n'
            'printf "%s\\n" "$$" >> "$git_dir/cmru-test-hook-pids"\n'
            'if test -d "$git_dir/rebase-merge" || test -d "$git_dir/rebase-apply"; then\n'
            '    printf "active\\n" > "$git_dir/post-rewrite-state"\n'
            'else\n'
            '    printf "inactive\\n" > "$git_dir/post-rewrite-state"\n'
            "fi\n"
            + (' : > "$git_dir/index.lock"\n' if block_abort else "")
            + 'kill -TERM "$PPID"\n'
        )
        for hook_name in ("post-rewrite", "pre-applypatch", "post-applypatch"):
            hook = hook_dir / hook_name
            hook.write_text(hook_script)
            hook.chmod(0o755)
        # The hook is the subprocess boundary: it terminates Git's real
        # rebase after Git has created its in-progress state. Keep the product
        # call in pytest's process so the registered coverage collector sees
        # the defensive classification below.
        if fail_conflict_inspection:
            real_git = transaction._git

            def failing_ls_files(repo_root, *args, **kwargs):
                if args == ("ls-files", "-u"):
                    raise RuntimeError("index inspection unavailable")
                return real_git(repo_root, *args, **kwargs)

            monkeypatch.setattr(transaction, "_git", failing_ls_files)
        try:
            result = transaction._sync_local_main_result(h.repo_root)
        finally:
            if hook_pids.exists():
                for raw_pid in hook_pids.read_text(encoding="ascii").splitlines():
                    try:
                        hook_pid = int(raw_pid)
                        deadline = time.monotonic() + 5
                        while True:
                            waited_pid, _status = os.waitpid(hook_pid, os.WNOHANG)
                            if waited_pid == hook_pid:
                                break
                            if time.monotonic() >= deadline:
                                raise TimeoutError(
                                    f"test Git hook pid {hook_pid} was not reaped within 5 seconds"
                                )
                            time.sleep(0.01)
                    except ChildProcessError:
                        # Git may have collected a hook before it was signalled.
                        pass
            # The failed-abort fixture deliberately leaves a real lock behind;
            # remove it after the shipped function has observed the failure so
            # the temporary repository can be discarded normally.
            (h.repo_root / ".git" / "index.lock").unlink(missing_ok=True)

        assert result.ok is False
        if fail_conflict_inspection:
            assert "conflict state could not be determined" in result.reason
        else:
            assert "without an established content conflict" in result.reason
        assert expected_reason in result.reason
        assert unexpected_reason not in result.reason
        assert "genuine conflict" not in result.reason
        assert (h.repo_root / ".git" / "post-rewrite-state").read_text() == "active\n"
        git_dir = Path(_git("rev-parse", "--git-dir", cwd=h.repo_root))
        if not git_dir.is_absolute():
            git_dir = h.repo_root / git_dir
        rebase_layouts = tuple(
            layout
            for layout in ("rebase-merge", "rebase-apply")
            if (git_dir / layout).exists()
        )
        rebase_state = bool(rebase_layouts)
        assert rebase_state is expected_rebase_state
        # A failed abort may leave backend-specific worktree residue; the
        # contract observable here is that no unmerged content conflict was
        # established, while the rebase state itself remains detectable.
        assert _git("ls-files", "-u", cwd=h.repo_root) == ""
        if block_abort:
            if "rebase-merge" in rebase_layouts:
                assert _git("rev-parse", "main", cwd=h.repo_root) != original_main
            else:
                assert "rebase-apply" in rebase_layouts
                assert _git("rev-parse", "main", cwd=h.repo_root) == original_main
        else:
            assert _git("rev-parse", "main", cwd=h.repo_root) == original_main


def test_sync_local_main_does_not_force_move_a_diverged_non_current_main():
    with _OriginAndClone() as h:
        _git("branch", "extra-main-commit", cwd=h.repo_root)
        _git("checkout", "-q", "extra-main-commit", cwd=h.repo_root)
        (h.repo_root / "x.txt").write_text("x\n")
        _git("add", "x.txt", cwd=h.repo_root)
        _git("commit", "-q", "-m", "commit landed on main via another ref", cwd=h.repo_root)
        _git("branch", "-f", "main", "extra-main-commit", cwd=h.repo_root)
        _git("checkout", "-q", "-b", "other-branch", "extra-main-commit", cwd=h.repo_root)
        stale_main = _git("rev-parse", "main", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "y.txt").write_text("y\n")
        _git("add", "y.txt", cwd=other)
        _git("commit", "-q", "-m", "advance", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        assert transaction.sync_local_main(h.repo_root) is False
        assert _git("rev-parse", "main", cwd=h.repo_root) == stale_main


def test_sync_local_main_reports_failure_to_update_non_current_main(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        _git("checkout", "-q", "-b", "other-branch", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "new.txt").write_text("remote\n")
        _git("add", "new.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)
        stale_main = _git("rev-parse", "main", cwd=h.repo_root)

        calls: list[list[str]] = []
        real_run = subprocess.run

        def fail_branch_update(argv, *args, **kwargs):
            calls.append(list(argv))
            if list(argv) == ["git", "branch", "-f", "main", "origin/main"]:
                return SimpleNamespace(returncode=1)
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, fail_branch_update)

        result = transaction._sync_local_main_result(h.repo_root)

        assert result.ok is False
        assert "updating the non-current local main ref failed" in result.reason
        assert "left untouched" in result.reason
        assert ["git", "branch", "-f", "main", "origin/main"] in calls
        assert _git("rev-parse", "main", cwd=h.repo_root) == stale_main


def test_sync_local_main_names_the_worktree_that_owns_main(monkeypatch):
    with _OriginAndClone() as h:
        _git("checkout", "-q", "-b", "release-caller", cwd=h.repo_root)
        main_worktree = h.tmp / "main owner"
        _git("worktree", "add", "-q", str(main_worktree), "main", cwd=h.repo_root)
        stale_main = _git("rev-parse", "main", cwd=h.repo_root)

        other = h.clone_workspace("scratch", path_name="other")
        (other / "new.txt").write_text("remote main\n")
        _git("add", "new.txt", cwd=other)
        _git("commit", "-q", "-m", "advance origin main", cwd=other)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=other)

        local_calls: list[tuple[str, ...]] = []
        run_local_git = transaction.run_local_git

        def record_local_git(repo_root, *args, **kwargs):
            local_calls.append(tuple(args))
            return run_local_git(repo_root, *args, **kwargs)

        monkeypatch.setattr(transaction, "run_local_git", record_local_git)
        result = transaction._sync_local_main_result(h.repo_root)

        remedy = f"git -C {shlex.quote(str(main_worktree))} pull --ff-only"
        assert result.ok is False
        assert f"`main` is checked out in another worktree at {main_worktree}" in result.reason
        assert remedy in result.reason
        assert ("branch", "-f", "main", "origin/main") not in local_calls
        assert _git("rev-parse", "main", cwd=h.repo_root) == stale_main
        assert _git("rev-parse", "origin/main", cwd=h.repo_root) != stale_main


def test_sync_local_main_reports_worktree_inventory_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(transaction, "run_remote_git", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        transaction, "_git",
        lambda _root, *args, **_kwargs: "feature" if args == ("branch", "--show-current") else "",
    )

    def fail_inventory(_root):
        raise OSError("inventory unavailable")

    monkeypatch.setattr(
        transaction, "_shared_worktree",
        lambda: SimpleNamespace(list_git_worktrees=fail_inventory),
    )
    monkeypatch.setattr(
        transaction, "run_local_git",
        lambda *_args, **_kwargs: pytest.fail("no local ref update is safe without inventory"),
    )

    result = transaction._sync_local_main_result(tmp_path)

    assert result.ok is False
    assert "Git's worktree inventory could not be read (inventory unavailable)" in result.reason
    assert "git worktree list --porcelain" in result.reason


def test_sync_local_main_refuses_multiple_main_worktrees(monkeypatch, tmp_path):
    paths = (tmp_path / "main one", tmp_path / "main two")
    worktrees = [
        SimpleNamespace(branch="main", path=path, is_prunable=False)
        for path in paths
    ]
    monkeypatch.setattr(transaction, "run_remote_git", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        transaction, "_git",
        lambda _root, *args, **_kwargs: "feature" if args == ("branch", "--show-current") else "",
    )
    monkeypatch.setattr(
        transaction, "_shared_worktree",
        lambda: SimpleNamespace(list_git_worktrees=lambda _root: worktrees),
    )
    monkeypatch.setattr(
        transaction, "run_local_git",
        lambda *_args, **_kwargs: pytest.fail("duplicate main checkouts must not move refs"),
    )

    result = transaction._sync_local_main_result(tmp_path)

    assert result.ok is False
    assert "multiple worktrees" in result.reason
    assert shlex.quote(str(paths[0])) in result.reason
    assert shlex.quote(str(paths[1])) in result.reason


def test_sync_local_main_refuses_prunable_main_worktree(monkeypatch, tmp_path):
    main_path = tmp_path / "stale main"
    worktrees = [SimpleNamespace(branch="main", path=main_path, is_prunable=True)]
    monkeypatch.setattr(transaction, "run_remote_git", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        transaction, "_git",
        lambda _root, *args, **_kwargs: "feature" if args == ("branch", "--show-current") else "",
    )
    monkeypatch.setattr(
        transaction, "_shared_worktree",
        lambda: SimpleNamespace(list_git_worktrees=lambda _root: worktrees),
    )
    monkeypatch.setattr(
        transaction, "run_local_git",
        lambda *_args, **_kwargs: pytest.fail("a prunable registration must not move refs"),
    )

    result = transaction._sync_local_main_result(tmp_path)

    assert result.ok is False
    assert "Git marks the worktree registered for `main` as prunable" in result.reason
    assert str(main_path) in result.reason


# ---------------------------------------------------------------------------
# cmru abandon: scope-marked cleanup of retained release worktrees
# ---------------------------------------------------------------------------

def test_write_and_read_release_scope_round_trips():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/scope1")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/scope1", base)

        assert transaction.read_release_scope(h.repo_root, workspace) is None

        transaction.write_release_scope(h.repo_root, workspace, ["ciu", "cmru"])

        assert transaction.read_release_scope(h.repo_root, workspace) == ["ciu", "cmru"]


def test_release_tag_snapshot_round_trips_is_immutable_and_is_forgotten():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/tag-snapshot")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/tag-snapshot", base,
        )
        snapshot = {
            "refs/tags/demo-v1": "a" * 40,
            "refs/tags/demo-v2^{}": "b" * 40,
        }

        assert transaction.read_release_tag_snapshot(h.repo_root, workspace) is None
        transaction.write_release_tag_snapshot(h.repo_root, workspace, snapshot)
        assert transaction.read_release_tag_snapshot(h.repo_root, workspace) == snapshot
        with pytest.raises(RuntimeError, match="release tag snapshot already exists"):
            transaction.write_release_tag_snapshot(h.repo_root, workspace, {})

        attempts = {"refs/tags/demo-v3": "c" * 40}
        transaction.write_release_tag_attempts(h.repo_root, workspace, attempts)
        assert transaction.read_release_tag_attempts(h.repo_root, workspace) == attempts
        transaction.write_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace, attempts,
        )
        assert transaction.read_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace,
        ) == attempts
        transaction.write_release_tag_attempts(h.repo_root, workspace, attempts)
        assert transaction.read_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace,
        ) == {}
        with pytest.raises(RuntimeError, match="changed after a prior push attempt"):
            transaction.write_release_tag_attempts(
                h.repo_root, workspace, {"refs/tags/demo-v3": "d" * 40},
            )

        transaction.forget_release_scope(h.repo_root, workspace)
        assert transaction.read_release_tag_snapshot(h.repo_root, workspace) is None
        assert transaction.read_release_tag_attempts(h.repo_root, workspace) is None
        assert transaction.read_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace,
        ) == {}


def test_release_tag_attempt_can_rotate_after_exact_absence_confirmation():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/tag-retry")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/tag-retry", base,
        )
        first = {"refs/tags/demo-v1": "c" * 40}
        retry = {"refs/tags/demo-v1": "d" * 40}
        transaction.write_release_tag_attempts(h.repo_root, workspace, first)
        transaction.write_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace, first,
        )

        transaction.write_release_tag_attempts(h.repo_root, workspace, retry)

        assert transaction.read_release_tag_attempts(h.repo_root, workspace) == retry
        assert transaction.read_confirmed_absent_release_tag_attempts(
            h.repo_root, workspace,
        ) == {}


@pytest.mark.parametrize(
    "snapshot",
    [
        {"refs/heads/main": "a" * 40},
        {"refs/tags/": "a" * 40},
        {"refs/tags/demo tag": "a" * 40},
        {"refs/tags/demo?name": "a" * 40},
        {"refs/tags/demo-v1": "bad"},
    ],
)
def test_write_release_tag_snapshot_rejects_invalid_ref_facts(snapshot):
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/bad-tag-snapshot")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/bad-tag-snapshot", base,
        )
        with pytest.raises(RuntimeError, match="origin tag snapshot contains a malformed ref record"):
            transaction.write_release_tag_snapshot(h.repo_root, workspace, snapshot)


@pytest.mark.parametrize(
    "payload,message",
    [
        ("not-json", "cannot read release tag snapshot"),
        ("[]", "release tag snapshot is malformed"),
        ('{"refs/heads/main":"' + "a" * 40 + '"}', "release tag snapshot is malformed"),
        ('{"refs/tags/demo-v1":"bad"}', "release tag snapshot is malformed"),
        ('{"refs/tags/demo-v1":"' + "a" * 40 + '","refs/tags/demo-v1":"' + "b" * 40 + '"}', "cannot read release tag snapshot"),
    ],
)
def test_read_release_tag_snapshot_refuses_corrupt_sidecars(payload, message):
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/corrupt-tag-snapshot")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/corrupt-tag-snapshot", base,
        )
        path = transaction._scope_dir(h.repo_root) / f"{transaction._release_token(workspace)}.tags.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(RuntimeError, match=message):
            transaction.read_release_tag_snapshot(h.repo_root, workspace)


def test_read_release_tag_snapshot_refuses_nonregular_sidecar():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/nonregular-tag-snapshot")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/nonregular-tag-snapshot", base,
        )
        path = transaction._scope_dir(h.repo_root) / f"{transaction._release_token(workspace)}.tags.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir()
        with pytest.raises(RuntimeError, match="release tag snapshot is not a regular file"):
            transaction.read_release_tag_snapshot(h.repo_root, workspace)


def test_parse_ls_remote_refs_accepts_valid_rows_and_rejects_ambiguous_output():
    assert transaction.parse_ls_remote_refs(
        "\n" + "a" * 40 + "\trefs/tags/demo-v1\n"
        + "b" * 40 + "\trefs/tags/demo-v2^{}\n",
        namespace="refs/tags/", description="origin tag lookup",
    ) == {
        "refs/tags/demo-v1": "a" * 40,
        "refs/tags/demo-v2^{}": "b" * 40,
    }
    assert transaction.parse_ls_remote_refs(
        "c" * 40 + "\trefs/heads/main\n",
        namespace="refs/heads/", description="origin branch lookup",
    ) == {"refs/heads/main": "c" * 40}

    for output, namespace in (
        ("malformed row", "refs/heads/"),
        ("bad\trefs/heads/main", "refs/heads/"),
        ("a" * 40 + "\trefs/tags/demo-v1", "refs/heads/"),
        ("a" * 40 + "\trefs/heads/main^{}", "refs/heads/"),
        ("a" * 40 + "\trefs/tags/^{}", "refs/tags/"),
        ("a" * 40 + "\trefs/tags/bad?name", "refs/tags/"),
        ("a" * 40 + "\trefs/tags/name..part", "refs/tags/"),
        ("a" * 40 + "\trefs/heads/main.lock", "refs/heads/"),
        ("a" * 40 + "\trefs/tags/demo-v1\n" + "a" * 40 + "\trefs/tags/demo-v1", "refs/tags/"),
    ):
        with pytest.raises(RuntimeError, match="malformed ref record|duplicate ref record"):
            transaction.parse_ls_remote_refs(
                output, namespace=namespace, description="origin ref lookup",
            )


def test_read_release_scope_for_path_uses_the_candidate_git_family():
    with _OriginAndClone() as h:
        branch = "cmru-release-20260930_120000-demo-abcdef"
        workspace_path = h.add_worktree(branch)
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, branch, base)

        assert transaction.read_release_scope_for_path(workspace_path) is None
        transaction.write_release_scope(h.repo_root, workspace, ["demo"])
        assert transaction.read_release_scope_for_path(workspace_path) == ["demo"]


def test_read_release_scope_for_workspace_never_needs_the_listed_path():
    with _OriginAndClone() as h:
        workspace = transaction.ReleaseWorkspace(
            h.repo_root,
            h.tmp / "host-namespace" / "not-mounted-here",
            "cmru-release-20261001_120000-demo-abcdef",
            "a" * 40,
        )
        transaction.write_release_scope(h.repo_root, workspace, ["demo"])

        assert transaction.read_release_scope_for_workspace(h.repo_root, workspace) == ["demo"]


def test_read_release_scope_for_workspace_rejects_corrupt_sidecar():
    with _OriginAndClone() as h:
        workspace = transaction.ReleaseWorkspace(
            h.repo_root,
            h.tmp / "host-namespace" / "not-mounted-here",
            "cmru-release-20261001_120000-demo-abcdef",
            "a" * 40,
        )
        scope_path = transaction._scope_dir(h.repo_root) / f"{transaction._release_token(workspace)}.json"
        scope_path.parent.mkdir(parents=True, exist_ok=True)
        scope_path.write_text("not-json", encoding="utf-8")

        with pytest.raises(RuntimeError, match="cannot read recorded release scope"):
            transaction.read_release_scope_for_workspace(h.repo_root, workspace)


def test_read_release_scope_for_workspace_rejects_nonrelease_branch():
    workspace = transaction.ReleaseWorkspace(Path("."), Path("missing"), "main", "a" * 40)
    with pytest.raises(RuntimeError, match="not a retained CMRU release branch"):
        transaction.read_release_scope_for_workspace(Path("."), workspace)


def test_read_release_scope_for_workspace_refuses_scope_stat_errors(monkeypatch):
    with _OriginAndClone() as h:
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, h.tmp / "foreign" / "missing",
            "cmru-release-20261001_120000-demo-abcdef", "a" * 40,
        )
        metadata = transaction._scope_dir(h.repo_root) / f"{transaction._release_token(workspace)}.json"
        original_lstat = Path.lstat

        def fail_scope_stat(path):
            if path == metadata:
                raise PermissionError("permission denied")
            return original_lstat(path)

        monkeypatch.setattr(Path, "lstat", fail_scope_stat)
        with pytest.raises(RuntimeError, match="cannot inspect recorded release scope.*permission denied"):
            transaction.read_release_scope_for_workspace(h.repo_root, workspace)


@pytest.mark.parametrize(
    "payload", [[], 7, ["demo", "demo"], [" demo"], [""], [1]],
)
def test_read_release_scope_for_workspace_rejects_malformed_scope_shapes(payload):
    with _OriginAndClone() as h:
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, h.tmp / "foreign" / "missing",
            "cmru-release-20261001_120000-demo-abcdef", "a" * 40,
        )
        metadata = transaction._scope_dir(h.repo_root) / f"{transaction._release_token(workspace)}.json"
        metadata.parent.mkdir(parents=True, exist_ok=True)
        metadata.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(RuntimeError, match="recorded release scope is malformed"):
            transaction.read_release_scope_for_workspace(h.repo_root, workspace)


def test_write_and_read_release_progress_round_trips():
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/progress1")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/progress1", base)

        assert transaction.read_release_progress(h.repo_root, workspace) is None

        transaction.write_release_progress(h.repo_root, workspace, "deadbeef" * 5)

        assert transaction.read_release_progress(h.repo_root, workspace) == "deadbeef" * 5


def test_release_progress_written_from_a_real_worktree_is_visible_from_repo_root():
    """The production shape: the CHILD writes progress with repo_root == the
    worktree path (its own cwd); the PARENT later reads it with repo_root == the
    original checkout. Both must resolve to the same shared git-common-dir.
    clone_workspace() makes an independent clone (its own .git), which cannot
    exercise this — a real `git worktree add` (add_worktree) is required."""
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/shared-common-dir")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/shared-common-dir", base)

        # Child: writes using its own cwd (the worktree) as repo_root.
        transaction.write_release_progress(workspace_path, workspace, "cafef00d" * 5)

        # Parent: reads using the original checkout as repo_root.
        assert transaction.read_release_progress(h.repo_root, workspace) == "cafef00d" * 5


def test_abandon_workspace_forgets_release_progress_too():
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/progress2")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/progress2", base)
        transaction.write_release_progress(h.repo_root, workspace, "cafef00d" * 5)

        transaction.abandon_workspace(h.repo_root, workspace)

        assert transaction.read_release_progress(h.repo_root, workspace) is None


def test_revert_promotion_scoped_to_from_sha_leaves_earlier_commits_alone():
    """Per-project releases (S-REL, build-all-projects-after-another): project A's
    commit is already promoted and published when project B's commit is promoted
    and then B's build/publish fails. Reverting from the checkpoint after A (not
    workspace.base) must undo only B's content, leaving A's live."""
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/scoped")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/scoped", base)

        # Project A: commit + promote (this succeeds and stays).
        (workspace_path / "project_a.txt").write_text("a released\n")
        _git("add", "project_a.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore(a): prepare release inputs", cwd=workspace_path)
        transaction.promote_workspace(workspace)
        checkpoint_after_a = _git("rev-parse", "HEAD", cwd=workspace_path)

        # Project B: commit + promote, then its build/publish fails.
        (workspace_path / "project_b.txt").write_text("b in flight\n")
        _git("add", "project_b.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore(b): prepare release inputs", cwd=workspace_path)
        transaction.promote_workspace(workspace)

        result = transaction.revert_promotion(workspace, from_sha=checkpoint_after_a)
        assert result.ok is True
        assert result.reverted is True

        origin_main = _git("rev-parse", "main", cwd=h.origin)
        a_present = subprocess.run(
            ["git", "show", f"{origin_main}:project_a.txt"], cwd=h.origin, capture_output=True, text=True,
        )
        b_present = subprocess.run(
            ["git", "show", f"{origin_main}:project_b.txt"], cwd=h.origin, capture_output=True, text=True,
        )
        assert a_present.returncode == 0  # project A's release is untouched
        assert b_present.returncode != 0  # project B's in-flight commit was reverted


@pytest.fixture(autouse=True)
def _explicit_publish_credential(monkeypatch):
    """Transaction tests exercise release mechanics, not secret resolution."""
    monkeypatch.setenv("GITHUB_PUSH_PAT", "test-credential")


def _seq_project(
    name, *, prefix=None, git_tag=True, strategy="scm", steps=None,
    commit_generated=(), build_step="build",
):
    declared_steps = steps or {}
    return SimpleNamespace(
        name=name,
        cwd=name,
        paths=[name],
        prefix=prefix,
        scm_dist=None,
        artifacts=[],
        git_tag=git_tag,
        version=SimpleNamespace(strategy=strategy),
        steps=declared_steps,
        runner_steps={
            step_name: cli._build_step_config(step_name, commands)
            for step_name, commands in declared_steps.items()
        },
        env={},
        build_metadata={},
        artifact_dirs=(),
        build_step=build_step,
        commit_generated=commit_generated,
        github_token="test-credential",
        known_project_names=frozenset(),
    )


def test_resolve_versions_from_git_skips_projects_not_exactly_tagged_on_head():
    """git describe --exact-match legitimately exits non-zero for any project whose
    tag isn't on the current commit. With projects releasing one after another
    (S-CLI.5a), that's the normal case for every scm_dist project except whichever
    one is currently being tagged/built — must not raise (regression: it did, the
    first time this ran for real against multiple scm_dist projects in one run)."""
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/multi-scm")
        _git("tag", "-a", "alpha-v1.0.0", "-m", "alpha 1.0.0", cwd=workspace_path)

        alpha = SimpleNamespace(prefix="alpha-v", scm_dist="alpha")
        beta = SimpleNamespace(prefix="beta-v", scm_dist="beta")  # never tagged at all
        env_alpha, env_beta = (
            "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ALPHA",
            "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_BETA",
        )
        os.environ.pop(env_alpha, None)
        os.environ.pop(env_beta, None)
        try:
            cli.resolve_versions_from_git(workspace_path, {"alpha": alpha, "beta": beta})
            assert os.environ.get(env_alpha) == "1.0.0"
            assert env_beta not in os.environ
        finally:
            os.environ.pop(env_alpha, None)
            os.environ.pop(env_beta, None)


def test_resolve_versions_from_git_clears_stale_pretend_version_and_normalises_dots():
    """BG-09: an inherited pretend-version for a project whose HEAD is NOT on its
    tag must be dropped (KI-53 forwards it into the wheel builder), and a dotted
    dist name maps to the underscore-normalised variable setuptools-scm reads."""
    with _OriginAndClone() as h:
        workspace_path = h.clone_workspace("cmru/release/stale-pretend")
        _git("tag", "-a", "dotted-v2.0.0", "-m", "dotted 2.0.0", cwd=workspace_path)
        dotted = SimpleNamespace(prefix="dotted-v", scm_dist="my.dotted-dist")
        untagged = SimpleNamespace(prefix="untagged-v", scm_dist="untagged")
        env_dotted = "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_MY_DOTTED_DIST"
        env_untagged = "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_UNTAGGED"
        os.environ[env_untagged] = "9.9.9"
        os.environ.pop(env_dotted, None)
        try:
            cli.resolve_versions_from_git(workspace_path, {"d": dotted, "u": untagged})
            assert os.environ.get(env_dotted) == "2.0.0"
            assert env_untagged not in os.environ
        finally:
            os.environ.pop(env_dotted, None)
            os.environ.pop(env_untagged, None)


def test_release_projects_sequentially_lets_a_later_project_see_an_earlier_ones_fresh_tag():
    """The actual bug this whole feature exists to fix: an OCI-image-style project
    (here 'beta', git_tag=False) that resolves a sibling wheel-style project's
    (here 'alpha') release must see alpha's tag as ALREADY published — not the
    previous run's — because alpha's entire cycle (prepare/gate/promote/tag/
    build/publish) finishes before beta's cycle starts."""
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/seq")
        (workspace_path / "beta").mkdir()
        # release steps write their own step logs under repo_root/logs/ — ignore
        # it so that doesn't trip release_cmd's clean-working-tree guard.
        (workspace_path / ".gitignore").write_text("logs/\n")
        _git("add", ".gitignore", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: ignore step logs", cwd=workspace_path)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=workspace_path)
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/seq", base)

        alpha = _seq_project(
            "alpha", prefix="alpha-v", git_tag=True, strategy="scm",
            steps={
                "run-tests": [cli.Command(label="t", argv=["true"], cwd=".")],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
        )
        beta = _seq_project(
            "beta", git_tag=False, build_step="prepare",
            steps={
                "run-tests": [cli.Command(label="t", argv=["true"], cwd=".")],
                # This is beta standing in for mdt: its own "prepare" (which is
                # where mdt's real image build lives) resolves alpha's release —
                # the assertion below checks it saw alpha's tag, not "(none)".
                    "prepare": [cli.Command(
                        label="resolve alpha",
                        argv=["bash", "-c", "git tag --list 'alpha-v*' > seen_alpha_tag.txt"],
                    cwd=".",
                )],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
            commit_generated=("seen_alpha_tag.txt",),
        )
        configs = {"alpha": alpha, "beta": beta}

        released = cli._release_projects_sequentially(
            workspace_path, configs, workspace, ["alpha", "beta"],
            github_config=cli.GitHubConfig("owner", "repo", "test-credential", "user"),
            env_config=cli.ReleaseEnvConfig({}, None),
        )

        assert released == ["alpha (alpha-v0.1.0)", "beta (no git tag)"]
        seen = (workspace_path / "beta" / "seen_alpha_tag.txt").read_text().strip()
        assert seen == "alpha-v0.1.0"  # beta's prepare saw alpha's brand-new tag, live

        # Both projects' work landed on origin/main.
        origin_main = _git("rev-parse", "main", cwd=h.origin)
        beta_file = subprocess.run(
            ["git", "show", f"{origin_main}:beta/seen_alpha_tag.txt"],
            cwd=h.origin, capture_output=True, text=True,
        )
        assert beta_file.returncode == 0
        assert "alpha-v0.1.0" in _git("tag", "--list", "alpha-v*", cwd=h.origin)


def test_release_stops_before_publisher_when_release_tag_push_fails(monkeypatch):
    with _OriginAndClone() as h:
        branch = "cmru/release/tag-push-failure"
        workspace_path = h.add_worktree(branch)
        (workspace_path / "alpha").mkdir()
        (workspace_path / "alpha" / "feature.txt").write_text("candidate\n")
        _git("add", "alpha/feature.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "feat: alpha candidate", cwd=workspace_path)
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, branch, base)
        project = _seq_project(
            "alpha", prefix="alpha-v", strategy="scm",
            steps={
                "run-tests": [cli.Command(label="gate", argv=["true"], cwd=".")],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
        )
        step_calls = []
        monkeypatch.setattr(
            cli, "run_project_step",
            lambda project, step, _root, _logs, **_kw: step_calls.append((project.name, step)),
        )

        real_remote_git = cli.run_remote_git

        def fail_tag_push(root, *args, **kwargs):
            if args[:2] == ("push", "origin"):
                assert args == ("push", "origin", "alpha-v0.1.0")
                return SimpleNamespace(returncode=1, stdout="", stderr="transport failed")
            return real_remote_git(root, *args, **kwargs)

        monkeypatch.setattr(cli, "run_remote_git", fail_tag_push)
        with pytest.raises(RuntimeError, match="stopped before build or publish"):
            cli._release_projects_sequentially(
                workspace_path,
                {"alpha": project},
                workspace,
                ["alpha"],
                github_config=_github_config(),
                env_config=cli.ReleaseEnvConfig({}, None),
            )

        assert step_calls == [("alpha", "run-tests")]
        assert _git("tag", "--list", "alpha-v0.1.0", cwd=workspace_path) == ""
        remote_tags = _git("ls-remote", "--tags", "origin", "refs/tags/alpha-v0.1.0", cwd=workspace_path)
        assert remote_tags == ""
        assert _git("rev-parse", "main", cwd=h.origin) == _git("rev-parse", "main", cwd=h.repo_root)


def test_release_projects_sequentially_checkpoints_only_up_to_the_last_success():
    """alpha finishes fully (it has no prepare step, so its cycle commits
    nothing — its checkpoint equals the run's starting base). beta's prepare
    commits, but beta's gate (which runs after prepare) fails, so beta advances
    local HEAD without ever promoting. read_release_progress must stop at the
    checkpoint written after alpha, not "wherever HEAD currently is" — proving
    the checkpoint deliberately excludes beta's unpromoted local commit rather
    than just tracking HEAD."""
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/partial")
        (workspace_path / "beta").mkdir()
        (workspace_path / ".gitignore").write_text("logs/\n")
        _git("add", ".gitignore", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: ignore step logs", cwd=workspace_path)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=workspace_path)
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/partial", base)

        alpha = _seq_project(
            "alpha", prefix="alpha-v", git_tag=True, strategy="scm",
            steps={
                "run-tests": [cli.Command(label="t", argv=["true"], cwd=".")],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
        )
        beta = _seq_project(
            "beta", git_tag=False, build_step="prepare",
            steps={
                "run-tests": [cli.Command(label="t", argv=["false"], cwd=".")],
                    "prepare": [cli.Command(
                        label="write", argv=["bash", "-c", "echo prepared > output.txt"], cwd=".",
                )],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
            commit_generated=("output.txt",),
        )
        configs = {"alpha": alpha, "beta": beta}

        with pytest.raises(subprocess.CalledProcessError):
            cli._release_projects_sequentially(
                workspace_path, configs, workspace, ["alpha", "beta"],
                github_config=cli.GitHubConfig("owner", "repo", "test-credential", "user"),
                env_config=cli.ReleaseEnvConfig({}, None),
            )

        # alpha committed nothing (no prepare step), so its checkpoint is `base`.
        checkpoint = transaction.read_release_progress(workspace_path, workspace)
        assert checkpoint == base

        # beta's prepare DID commit locally...
        assert (workspace_path / "beta" / "output.txt").exists()
        assert _git("rev-parse", "HEAD", cwd=workspace_path) != base  # local HEAD moved past checkpoint

        # ...but its gate failed before promote_workspace was ever called for it,
        # so that commit never reached origin/main — the checkpoint correctly
        # excludes it instead of trusting "wherever HEAD ended up".
        assert _git("rev-parse", "main", cwd=h.origin) == base
        assert "alpha-v0.1.0" in _git("tag", "--list", "alpha-v*", cwd=h.origin)


def test_release_projects_sequentially_seeds_checkpoint_from_this_runs_base_not_a_stale_one():
    """--resume reuses the SAME branch token as the failed attempt it's continuing,
    so a stale .progress file from that earlier attempt is still on disk under
    this run's token. Without seeding the checkpoint to *this* run's own base at
    the top of the loop, a later failure would read that stale (older) value and
    could revert past a commit the operator made while fixing things up for the
    resume — see the review finding this test locks in."""
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/resume-token")
        (workspace_path / ".gitignore").write_text("logs/\n")
        _git("add", ".gitignore", cwd=workspace_path)
        _git("commit", "-q", "-m", "chore: ignore step logs", cwd=workspace_path)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=workspace_path)
        stale_base = _git("rev-parse", "HEAD", cwd=workspace_path)
        stale_workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/resume-token", stale_base,
        )
        # Simulate the earlier (failed) attempt on this same branch token having
        # already fully released some project, checkpointing at stale_base.
        transaction.write_release_progress(workspace_path, stale_workspace, stale_base)

        # The operator commits a fix while resuming — this run's real base.
        (workspace_path / "fix.txt").write_text("operator's fix\n")
        _git("add", "fix.txt", cwd=workspace_path)
        _git("commit", "-q", "-m", "fix: operator correction", cwd=workspace_path)
        _git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=workspace_path)
        new_base = _git("rev-parse", "HEAD", cwd=workspace_path)
        assert new_base != stale_base
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/resume-token", new_base)

        gamma = _seq_project(
            "gamma", git_tag=False,
            steps={
                "run-tests": [cli.Command(label="t", argv=["false"], cwd=".")],
                "build": [cli.Command(label="build", argv=["true"], cwd=".")],
                "push": [cli.Command(label="push", argv=["true"], cwd=".")],
            },
        )
        with pytest.raises(subprocess.CalledProcessError):
            cli._release_projects_sequentially(
                workspace_path, {"gamma": gamma}, workspace, ["gamma"],
                github_config=cli.GitHubConfig("owner", "repo", "test-credential", "user"),
                env_config=cli.ReleaseEnvConfig({}, None),
            )

        checkpoint = transaction.read_release_progress(workspace_path, workspace)
        assert checkpoint == new_base
        assert checkpoint != stale_base


def test_list_retained_workspaces_finds_release_worktrees_only():
    with _OriginAndClone() as h:
        h.add_worktree("cmru/release/abc", path_name="release-a")
        h.add_worktree("not-a-release-branch", path_name="unrelated")

        found = {w.branch for w in transaction.list_retained_workspaces(h.repo_root)}

        assert found == {"cmru/release/abc"}


def test_list_cmru_workspaces_discovers_retained_build_and_release_worktrees():
    with _OriginAndClone() as h:
        h.add_worktree("cmru/release/abc", path_name="release-a")
        h.add_worktree("cmru/build/def", path_name="build-a")
        h.add_worktree("human/topic", path_name="unrelated")

        found = {w.branch for w in transaction.list_cmru_workspaces(h.repo_root)}

        assert found == {"cmru/release/abc", "cmru/build/def"}


def test_retain_successful_build_outputs_copies_commit_addressed_record(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    main_project = repo_root / "alpha"
    child_root = tmp_path / "build-worktree"
    child_project = child_root / "alpha"
    (child_project / "logs" / "cmru").mkdir(parents=True)
    (child_project / "logs" / "cmru" / "run-tests.log").write_text("passed\n")
    (child_project / "dist").mkdir()
    (child_project / "dist" / "alpha.whl").write_bytes(b"wheel bytes")
    main_project.mkdir(parents=True)
    project = SimpleNamespace(project_root=main_project, artifact_dirs=("dist",))
    workspace = transaction.ReleaseWorkspace(
        repo_root=repo_root, path=child_root, branch="cmru/build/abc", base="a" * 40,
    )

    def fake_git(_path, *args, check=True):
        values = {
            ("rev-parse", "HEAD"): "a" * 40,
            ("show", "-s", "--format=%ct", "HEAD"): "0",
            ("show", "-s", "--format=%cI", "HEAD"): "1970-01-01T00:00:00+00:00",
            ("status", "--porcelain=v1", "--untracked-files=all"): " M alpha/generated.txt\n",
        }
        return values[args]

    monkeypatch.setattr(transaction, "_git", fake_git)

    retained = transaction.retain_successful_build_outputs(
        repo_root, workspace, {"alpha": project}, ["alpha"], source_mode="origin-main",
    )

    output_id = f"19700101T000000Z_{'a' * 40}"
    assert retained == [main_project / "logs" / output_id, main_project / "artifacts" / output_id]
    manifest = json.loads((main_project / "artifacts" / output_id / "build.json").read_text())
    assert manifest["publication"] == "forbidden"
    assert manifest["source_commit"] == "a" * 40
    assert manifest["source_tree_changes"] == [" M alpha/generated.txt"]
    assert (main_project / "logs" / output_id / "cmru" / "run-tests.log").read_text() == "passed\n"
    assert (main_project / "artifacts" / output_id / "dist" / "alpha.whl").read_bytes() == b"wheel bytes"
    with pytest.raises(RuntimeError, match="source tree changes; only a clean source tree"):
        transaction.validate_retained_build_output(project, "alpha", output_id)

    # A clean record can be explicitly modeled to check the remaining
    # manifest and artifact-integrity refusal paths below.
    manifest["publication"] = "eligible"
    manifest["source_tree_changes"] = []
    (main_project / "artifacts" / output_id / "build.json").write_text(
        json.dumps(manifest), encoding="utf-8",
    )
    validated = transaction.validate_retained_build_output(project, "alpha", output_id)
    assert validated["manifest"] == manifest
    manifest_path = main_project / "artifacts" / output_id / "build.json"
    manifest["source_commit_date"] = "1970-01-02T00:00:00+00:00"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(RuntimeError, match="source date does not match"):
        transaction.validate_retained_build_output(project, "alpha", output_id)
    manifest["source_commit_date"] = "1970-01-01T00:00:00+00:00"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (main_project / "artifacts" / output_id / "dist" / "alpha.whl").write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="retained artifact bytes differ"):
        transaction.validate_retained_build_output(project, "alpha", output_id)
    (main_project / "artifacts" / output_id / "dist" / "alpha.whl").write_bytes(b"wheel bytes")
    manifest["unexpected"] = "ignored?"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(RuntimeError, match="does not authorize publication"):
        transaction.validate_retained_build_output(project, "alpha", output_id)
    manifest.pop("unexpected")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (main_project / "artifacts" / output_id / "dist" / "extra.whl").write_bytes(b"extra")
    with pytest.raises(RuntimeError, match="retained artifact bytes differ"):
        transaction.validate_retained_build_output(project, "alpha", output_id)
    (main_project / "artifacts" / output_id / "dist" / "extra.whl").unlink()
    # Retention copied before worktree removal; a caller-side retention failure
    # can therefore still be debugged from the original source tree.
    assert (child_project / "dist" / "alpha.whl").exists()

    dry_targets = transaction.delete_retained_build_output(
        repo_root, project, "alpha", output_id, dry_run=True,
    )
    assert dry_targets == [main_project / "logs" / output_id, main_project / "artifacts" / output_id]
    assert (main_project / "artifacts" / output_id).exists()
    transaction.delete_retained_build_output(repo_root, project, "alpha", output_id, dry_run=False)
    assert not (main_project / "logs" / output_id).exists()
    assert not (main_project / "artifacts" / output_id).exists()


def test_discard_build_workspace_requires_exact_managed_build_worktree():
    with _OriginAndClone() as h:
        parent = h.repo_root / ".worktrees"
        parent.mkdir()
        path = parent / "cmru-build-debug"
        _git("worktree", "add", "-q", "-b", "cmru/build/debug", str(path), "main", cwd=h.repo_root)

        preview = transaction.discard_build_workspace(h.repo_root, path, dry_run=True)
        assert preview.branch == "cmru/build/debug"
        assert path.is_dir()

        stale_preview = transaction.ReleaseWorkspace(
            repo_root=h.repo_root, path=path, branch=preview.branch, base="b" * 40,
        )
        with pytest.raises(RuntimeError, match="identity changed after cleanup preview"):
            transaction.discard_build_workspace(
                h.repo_root, path, dry_run=False, expected_workspace=stale_preview,
            )
        assert path.is_dir()

        transaction.discard_build_workspace(
            h.repo_root, path, dry_run=False, expected_workspace=preview,
        )
        assert not path.exists()


def test_discard_build_workspace_refuses_when_managed_record_disappears(monkeypatch):
    with _OriginAndClone() as h:
        parent = h.repo_root / ".worktrees"
        parent.mkdir()
        path = parent / "cmru-build-managed"
        _git("worktree", "add", "-q", "-b", "cmru/build/managed", str(path), "main", cwd=h.repo_root)
        shared = transaction._shared_worktree()
        workspace_id = shared.workspace_id_for_path(path)
        record = SimpleNamespace(purpose="cmru-build")
        context = SimpleNamespace(workspace_id=workspace_id)
        current_record = [record]
        monkeypatch.setattr(
            transaction, "_shared_workspace_record", lambda *_args: current_record[0],
        )
        monkeypatch.setattr(shared, "ensure_workspace", lambda _record: context)

        preview = transaction.discard_build_workspace(h.repo_root, path, dry_run=True)
        assert preview.context is context

        current_record[0] = None
        with pytest.raises(RuntimeError, match="identity changed after cleanup preview"):
            transaction.discard_build_workspace(
                h.repo_root, path, dry_run=False, expected_workspace=preview,
            )
        assert path.is_dir()
        _git("worktree", "remove", "--force", str(path), cwd=h.repo_root)


def test_parent_build_retains_successful_outputs_then_removes_worktree(tmp_path, monkeypatch):
    config = tmp_path / "cmru.toml"
    config.write_text("", encoding="utf-8")
    project = SimpleNamespace(project_root=tmp_path / "alpha", github_token="")
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / ".worktrees" / "build", "cmru/build/abc", "a" * 40,
    )
    loaded = (
        tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
        SimpleNamespace(), _github_config(), SimpleNamespace(),
    )
    calls: list[str] = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(
        transaction, "create_workspace", lambda _root, *, base, purpose, **_kw: workspace,
    )
    monkeypatch.setattr(transaction, "run_child", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        transaction,
        "retain_successful_build_outputs",
        lambda *_args, **_kw: calls.append("retained") or [tmp_path / "alpha" / "logs" / "record"],
    )
    monkeypatch.setattr(transaction, "remove_workspace", lambda _workspace: calls.append("removed"))

    exc = cli.main(["build", "--config", str(config), "alpha"])

    assert exc == 0
    assert calls == ["retained", "removed"]


def test_parent_build_failure_keeps_worktree_and_does_not_retain_outputs(tmp_path, monkeypatch):
    config = tmp_path / "cmru.toml"
    config.write_text("", encoding="utf-8")
    project = SimpleNamespace(project_root=tmp_path / "alpha")
    workspace = transaction.ReleaseWorkspace(
        tmp_path, tmp_path / ".worktrees" / "build", "cmru/build/abc", "a" * 40,
    )
    loaded = (
        tmp_path, {"alpha": project}, ["alpha"], ["alpha"], [], "project-first", {},
        SimpleNamespace(), _github_config(), SimpleNamespace(),
    )
    calls: list[str] = []

    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(cli, "_uncommitted_release_paths", lambda *_args: {})
    monkeypatch.setattr(transaction, "release_lock", lambda _root: nullcontext())
    monkeypatch.setattr(transaction, "fetch_origin_main", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_head_commit", lambda _root, **_kwargs: "a" * 40)
    monkeypatch.setattr(transaction, "local_main_divergence_report", lambda *_, **__: transaction.MainDivergence())
    monkeypatch.setattr(
        transaction, "create_workspace", lambda _root, *, base, purpose, **_kw: workspace,
    )
    monkeypatch.setattr(transaction, "run_child", lambda *_args, **_kwargs: 1)
    monkeypatch.setattr(
        transaction, "retain_successful_build_outputs", lambda *_args, **_kw: calls.append("retained"),
    )
    monkeypatch.setattr(transaction, "remove_workspace", lambda _workspace: calls.append("removed"))

    exc = cli.main(["build", "--config", str(config), "alpha"])

    assert exc == 1
    assert calls == []


def test_abandon_workspace_removes_worktree_branch_backup_and_scope():
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/def")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(h.repo_root, workspace_path, "cmru/release/def", base)
        transaction.write_release_scope(h.repo_root, workspace, ["ciu"])
        transaction.push_backup_branch(workspace)  # origin now also has cmru/release/def

        transaction.abandon_workspace(h.repo_root, workspace)

        assert not workspace_path.exists()
        assert "cmru/release/def" not in _git("branch", "--list", cwd=h.repo_root)
        remote_branches = _git("ls-remote", "--heads", "origin", cwd=h.repo_root)
        assert "cmru/release/def" not in remote_branches
        assert transaction.read_release_scope(h.repo_root, workspace) is None


def test_abandon_workspace_removes_only_recorded_local_release_tag_attempt():
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/local-tag-cleanup")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/local-tag-cleanup", base,
        )
        tag_ref = "refs/tags/alpha-v9"
        _git("tag", "alpha-v9", cwd=workspace_path)
        tag_oid = _git("rev-parse", tag_ref, cwd=workspace_path)
        transaction.write_release_scope(h.repo_root, workspace, ["alpha"])
        transaction.write_release_tag_snapshot(h.repo_root, workspace, {})
        transaction.write_release_tag_attempts(h.repo_root, workspace, {tag_ref: tag_oid})
        transaction.push_backup_branch(workspace)

        transaction.abandon_workspace(
            h.repo_root,
            workspace,
            expected_remote_candidate_oid=_git("rev-parse", "HEAD", cwd=workspace_path),
            expected_remote_tag_refs={},
            release_tag_prefixes=("alpha-v",),
            expected_local_tag_refs={tag_ref: tag_oid},
            local_tags_to_remove={tag_ref: tag_oid},
        )

        assert _git("show-ref", "--verify", tag_ref, cwd=h.repo_root, check=False) == ""
        assert not workspace_path.exists()
        assert transaction.read_release_tag_attempts(h.repo_root, workspace) is None






def test_abandon_keeps_local_evidence_when_remote_candidate_deletion_fails(
    monkeypatch, process_run_seam,
):
    with _OriginAndClone() as h:
        workspace_path = h.add_worktree("cmru/release/retained")
        base = _git("rev-parse", "HEAD", cwd=workspace_path)
        workspace = transaction.ReleaseWorkspace(
            h.repo_root, workspace_path, "cmru/release/retained", base,
        )
        transaction.write_release_scope(h.repo_root, workspace, ["ciu"])
        transaction.write_release_progress(h.repo_root, workspace, "b" * 40)
        transaction.push_backup_branch(workspace)
        real_run = subprocess.run

        def reject_remote_delete(argv, *args, **kwargs):
            if list(argv) == [
                "git", "push",
                f"--force-with-lease=refs/heads/{workspace.branch}:{base}",
                "origin", f":refs/heads/{workspace.branch}",
            ]:
                return subprocess.CompletedProcess(argv, 1, "", "permission denied")
            return real_run(argv, *args, **kwargs)

        process_run_seam(transaction, reject_remote_delete)

        with pytest.raises(RuntimeError, match="local worktree and transaction metadata were retained"):
            transaction.abandon_workspace(h.repo_root, workspace)

        assert workspace_path.is_dir()
        assert transaction.read_release_scope(h.repo_root, workspace) == ["ciu"]
        assert transaction.read_release_progress(h.repo_root, workspace) == "b" * 40
        assert transaction.backup_was_pushed(h.repo_root, workspace)
        assert not transaction.backup_was_removed(h.repo_root, workspace)
        assert workspace.branch in _git(
            "ls-remote", "--heads", "origin", f"refs/heads/{workspace.branch}",
            cwd=h.repo_root,
        )


def test_cmru_does_not_claim_or_discard_a_foreign_shared_workspace(tmp_path):
    from worktree import create_workspace, remove_workspace

    with _OriginAndClone() as h:
        target = h.repo_root / ".worktrees" / "cmru-build-owned-by-ciu"
        context = create_workspace(
            h.repo_root,
            target,
            branch="cmru-build-owned-by-ciu",
            base="HEAD",
            purpose="ciu",
        )

        assert transaction.list_cmru_workspaces(h.repo_root) == []
        with pytest.raises(RuntimeError, match="not a CMRU build transaction"):
            transaction.discard_build_workspace(h.repo_root, target, dry_run=False)

        remove_workspace(context)


def test_ahead_paths_uses_literal_pathspecs_and_reports_merges_first_parent(tmp_path):
    # Two reviewer findings pinned in one real-git test:
    #  * a root containing a GLOB must not select other projects' files
    #    (pathspecs are handed over as :(literal), not raw);
    #  * a merge commit's changes must be visible (plain `git log --name-only`
    #    hides them, which would have reported a merged change as untouched).
    def git(*argv, check=True):
        return subprocess.run(
            ["git", *argv], cwd=tmp_path, check=check, capture_output=True, text=True,
            env={**os.environ,
                 "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"},
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("1", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
    # A glob-shaped project root, and a same-shaped sibling it must NOT match.
    (tmp_path / "demo*").mkdir()
    (tmp_path / "demo-star").mkdir()
    (tmp_path / "demo-star" / "other.py").write_text("x", encoding="utf-8")
    (tmp_path / "demo*" / "own.py").write_text("2", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "glob work")
    # An "evil merge" -- a conflict resolution that INTRODUCES a file neither
    # side had. Only the merge commit's own diff carries it: plain
    # `git log --name-only` shows nothing for merges, so without -m this file
    # is invisible and the caller would report "touches no released project".
    (tmp_path / "conflict.txt").write_text("base", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "conflict base")
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
    git("checkout", "-q", "-b", "side")
    (tmp_path / "conflict.txt").write_text("side", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "side conflict")
    git("checkout", "-q", "main")
    (tmp_path / "conflict.txt").write_text("main", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "main conflict")
    git("merge", "side", "-m", "merge side", check=False)
    (tmp_path / "conflict.txt").write_text("resolved", encoding="utf-8")
    (tmp_path / "demo*" / "from-merge-resolution.py").write_text("r", encoding="utf-8")
    # An ahead file in the SIBLING tree a raw `demo*` pathspec would also match.
    (tmp_path / "demo-star" / "leak.py").write_text("l", encoding="utf-8")
    git("add", ".") ; git("commit", "-qm", "merge side (resolution adds a file)")

    # `own.py` was committed BEFORE origin/main was re-pointed, so only the
    # resolution's own file is ahead -- the glob-shaped sibling tree is still
    # absent from the result, which is what the literal pathspec buys.
    assert transaction.ahead_paths(tmp_path, paths=["demo*"]) == [
        "demo*/from-merge-resolution.py",
    ]
