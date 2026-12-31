"""The campaign-shaped R2 pre-flight script (KI-244)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import r2_preflight  # noqa: E402


def _run_recorder(returncode, calls):
    def run(argv, *, cwd, env, check):
        calls.append((argv, cwd, env, check))
        return subprocess.CompletedProcess(argv, returncode, "", "")

    return run


def test_main_copies_the_campaign_fixture_and_runs_the_fail_fast_control(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    repo_root = tmp_path / "repo"
    copied = workspace / "cmru"
    copies = []

    def copy_project_fixture(*, repo_root, project_root, workspace):
        copies.append((repo_root, project_root, workspace))
        return copied

    calls = []
    monkeypatch.setattr(r2_preflight, "copy_project_fixture", copy_project_fixture)
    monkeypatch.setattr(
        r2_preflight.subprocess, "run", _run_recorder(0, calls),
    )
    monkeypatch.setenv("HOOK_ROLLOUT_SOURCE_ROOT", "/somewhere/else")

    assert r2_preflight.main([
        "--repo-root", str(repo_root), "--workspace", str(workspace),
    ]) == 0

    assert copies == [(repo_root, repo_root / "cmru", workspace)]
    argv, cwd, env, check = calls[0]
    assert argv == [
        sys.executable, "-m", "pytest", "tests/", "-q", "-x",
        "-p", "no:estate_test_policy", "--cli-case-partial",
    ]
    assert cwd == copied
    assert env["PYTHONPATH"] == "src:../libraries/worktree/src"
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert "HOOK_ROLLOUT_SOURCE_ROOT" not in env
    assert check is False
    output = capsys.readouterr()
    assert output.out.splitlines()[-1].startswith("R2_PREFLIGHT: PASS ")


def test_main_returns_the_copied_suite_failure_exit_code(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda *, repo_root, project_root, workspace: workspace / "cmru",
    )
    calls = []
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(1, calls))

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 1
    assert calls
    assert capsys.readouterr().out.splitlines()[-1].startswith("R2_PREFLIGHT: FAIL ")


def test_main_defaults_to_this_checkout_and_a_fresh_workspace(tmp_path, monkeypatch):
    copies = []
    calls = []

    def copy_project_fixture(*, repo_root, project_root, workspace):
        copies.append((repo_root, project_root, workspace))
        return workspace / "cmru"

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", copy_project_fixture)
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, calls))
    monkeypatch.setattr(r2_preflight.tempfile, "mkdtemp", lambda **kwargs: str(tmp_path / "auto-ws"))

    assert r2_preflight.main([]) == 0

    repo_root, project_root, workspace = copies[0]
    assert repo_root == Path(__file__).resolve().parents[2]
    assert project_root == repo_root / "cmru"
    assert workspace == tmp_path / "auto-ws"


def test_main_refuses_a_nonempty_workspace_without_copying(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "stale.txt").write_text("stale\n", encoding="utf-8")
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda **_kwargs: pytest.fail("copy_project_fixture must not run"),
    )

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 2
    assert "workspace must be absent or empty" in capsys.readouterr().err


def test_main_turns_a_fixture_copy_refusal_into_exit_two(tmp_path, monkeypatch, capsys):
    def refuse(**_kwargs):
        raise ValueError("required tracked CMRU fixture inputs are missing")

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", refuse)
    monkeypatch.setattr(r2_preflight.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("no pytest"))

    assert r2_preflight.main([
        "--repo-root", str(tmp_path), "--workspace", str(tmp_path / "ws"),
    ]) == 2
    assert "fixture copy failed" in capsys.readouterr().err


def test_hook_source_override_is_removed_from_the_child_environment(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda *, repo_root, project_root, workspace: workspace / "cmru",
    )
    calls = []
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, calls))
    original = os.environ.get("HOOK_ROLLOUT_SOURCE_ROOT")
    monkeypatch.setenv("HOOK_ROLLOUT_SOURCE_ROOT", str(tmp_path))

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 0
    assert "HOOK_ROLLOUT_SOURCE_ROOT" not in calls[0][2]
    assert os.environ.get("HOOK_ROLLOUT_SOURCE_ROOT") == str(tmp_path)
    if original is None:
        monkeypatch.delenv("HOOK_ROLLOUT_SOURCE_ROOT", raising=False)
