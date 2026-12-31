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
        "-p", "no:estate_test_policy",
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
    cleaned = []

    class FakeTemporaryDirectory:
        def __init__(self, *, prefix):
            self.prefix = prefix
            self.name = str(tmp_path / "auto-ws")

        def cleanup(self):
            cleaned.append(True)

    def copy_project_fixture(*, repo_root, project_root, workspace):
        copies.append((repo_root, project_root, workspace))
        return workspace / "cmru"

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", copy_project_fixture)
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, calls))
    monkeypatch.setattr(r2_preflight.tempfile, "TemporaryDirectory", FakeTemporaryDirectory)

    assert r2_preflight.main([]) == 0

    repo_root, project_root, workspace = copies[0]
    assert repo_root == Path(__file__).resolve().parents[2]
    assert project_root == repo_root / "cmru"
    assert workspace == tmp_path / "auto-ws"
    assert cleaned == [True]


@pytest.mark.parametrize("returncode", [0, 1])
def test_main_removes_the_default_workspace_on_pass_and_on_failure(
    returncode, monkeypatch, capsys,
):
    seen = []

    def copy_project_fixture(*, repo_root, project_root, workspace):
        seen.append(workspace)
        return workspace / "cmru"

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", copy_project_fixture)
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(returncode, []))

    assert r2_preflight.main([]) == returncode

    workspace = seen[0]
    assert "cmru-r2-preflight-" in workspace.name
    assert not workspace.exists()
    assert capsys.readouterr().out.splitlines()[-1].startswith("R2_PREFLIGHT: ")


def test_main_removes_the_default_workspace_on_a_copy_refusal(monkeypatch, capsys):
    seen = []

    def refuse(*, repo_root, project_root, workspace):
        seen.append(workspace)
        raise ValueError("required tracked CMRU fixture inputs are missing")

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", refuse)

    assert r2_preflight.main([]) == 2
    assert not seen[0].exists()
    assert "fixture copy failed" in capsys.readouterr().err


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


def test_main_refuses_a_workspace_that_is_a_regular_file(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws-file"
    workspace.write_text("not a directory\n", encoding="utf-8")
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda **_kwargs: pytest.fail("copy_project_fixture must not run"),
    )

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 2
    assert "workspace must be absent or empty" in capsys.readouterr().err


def test_main_refuses_an_unreadable_workspace(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    original = Path.iterdir

    def unreadable(path):
        if path == workspace:
            raise PermissionError("permission denied")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", unreadable)
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda **_kwargs: pytest.fail("copy_project_fixture must not run"),
    )

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 2
    assert "workspace is unreadable" in capsys.readouterr().err


def test_main_accepts_an_existing_empty_workspace(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    copies = []
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda *, repo_root, project_root, workspace: (copies.append(workspace), workspace / "cmru")[1],
    )
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, []))

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 0
    assert copies == [workspace]


def test_main_turns_a_fixture_copy_refusal_into_exit_two(tmp_path, monkeypatch, capsys):
    def refuse(**_kwargs):
        raise ValueError("required tracked CMRU fixture inputs are missing")

    monkeypatch.setattr(r2_preflight, "copy_project_fixture", refuse)
    monkeypatch.setattr(r2_preflight.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("no pytest"))

    assert r2_preflight.main([
        "--repo-root", str(tmp_path), "--workspace", str(tmp_path / "ws"),
    ]) == 2
    assert "fixture copy failed" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["pytest", "cli_extended"])
def test_interpreter_check_names_a_missing_module(missing, monkeypatch):
    real_find_spec = r2_preflight.importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        if name == missing:
            return None
        return real_find_spec(name, *args, **kwargs)

    monkeypatch.setattr(r2_preflight.importlib.util, "find_spec", find_spec)
    problem = r2_preflight._interpreter_error()
    assert problem is not None
    assert missing in problem
    assert "cannot import" in problem


def test_main_checks_the_interpreter_before_copying(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        r2_preflight, "_interpreter_error",
        lambda: "interpreter /bad/python cannot import pytest, cli_extended",
    )
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda **_kwargs: pytest.fail("copy_project_fixture must not run"),
    )

    assert r2_preflight.main([
        "--repo-root", str(tmp_path), "--workspace", str(tmp_path / "ws"),
    ]) == 2
    error = capsys.readouterr().err
    assert "R2_PREFLIGHT: ERROR" in error
    assert "cannot import pytest, cli_extended" in error


def test_main_loads_copy_project_fixture_from_the_selected_repo_root(tmp_path, monkeypatch):
    repo_root = tmp_path / "other-repo"
    tools = repo_root / "cmru" / "tools"
    tools.mkdir(parents=True)
    (tools / "project_fixture.py").write_text(
        "from pathlib import Path\n"
        "def copy_project_fixture(*, repo_root, project_root, workspace):\n"
        "    workspace.mkdir(parents=True, exist_ok=True)\n"
        "    (workspace / 'closure-source.txt').write_text(str(repo_root), encoding='utf-8')\n"
        "    return workspace / 'cmru'\n",
        encoding="utf-8",
    )
    workspace = tmp_path / "ws"
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, []))

    assert r2_preflight.main(["--repo-root", str(repo_root), "--workspace", str(workspace)]) == 0
    assert (workspace / "closure-source.txt").read_text(encoding="utf-8") == str(repo_root.resolve())


def test_hook_source_override_is_removed_from_the_child_environment(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    monkeypatch.setattr(
        r2_preflight, "copy_project_fixture",
        lambda *, repo_root, project_root, workspace: workspace / "cmru",
    )
    calls = []
    monkeypatch.setattr(r2_preflight.subprocess, "run", _run_recorder(0, calls))
    monkeypatch.setenv("HOOK_ROLLOUT_SOURCE_ROOT", str(tmp_path))

    assert r2_preflight.main(["--repo-root", str(tmp_path), "--workspace", str(workspace)]) == 0
    assert "HOOK_ROLLOUT_SOURCE_ROOT" not in calls[0][2]
    assert os.environ.get("HOOK_ROLLOUT_SOURCE_ROOT") == str(tmp_path)
