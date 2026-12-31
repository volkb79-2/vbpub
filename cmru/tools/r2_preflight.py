#!/usr/bin/env python3
"""Campaign-shaped R2 pre-flight for CMRU (KI-244).

Copy CMRU's disposable fixture with the same closure and Git listing the
mutation campaign uses, then run the copied suite with the campaign control's
fail-fast flags. The copied tree carries no `.git` and the rollout hook source
override is removed, so a test that only works in a real checkout fails here
before an R2 launch burns a control run.

The copied suite runs under this script's interpreter, which must have
``pytest`` and ``cli_extended`` installed (for example
``/opt/mdt/venv/bin/python3`` on a cockpit or ``/opt/tester-venv/bin/python``
in tester-unified). The default temporary workspace is removed on every exit;
an explicit ``--workspace`` is left as the caller supplied it.

Run from the repository root:

    python3 cmru/tools/r2_preflight.py

Exit 0 only when the copied suite's control passes.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PYTEST_ARGV = (
    "-m", "pytest", "tests/", "-q", "-x",
    "-p", "no:estate_test_policy",
)
PYTHONPATH = "src:../libraries/worktree/src"

#: Optional test seam; when None, ``main`` loads ``copy_project_fixture`` from
#: ``<repo_root>/cmru/tools/project_fixture.py``.
copy_project_fixture = None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the campaign-shaped R2 pre-flight over a copied CMRU fixture.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="vbpub checkout root (default: the checkout containing this script)",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="fixture workspace (default: a fresh temporary directory); must be absent or empty",
    )
    return parser


def _load_fixture_copier(repo_root: Path):
    """Load ``copy_project_fixture`` from the selected checkout's tools directory."""
    path = repo_root / "cmru" / "tools" / "project_fixture.py"
    spec = importlib.util.spec_from_file_location("_cmru_r2_preflight_project_fixture", path)
    if spec is None or spec.loader is None:
        raise OSError(f"cannot load project_fixture from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    copier = getattr(module, "copy_project_fixture", None)
    if copier is None:
        raise RuntimeError(f"project_fixture has no copy_project_fixture: {path}")
    return copier


def _workspace_error(workspace: Path) -> str | None:
    """Return a refusal message when ``workspace`` is a non-directory or non-empty."""
    if not workspace.exists():
        return None
    if not workspace.is_dir():
        return f"workspace must be absent or empty: {workspace}"
    try:
        if any(workspace.iterdir()):
            return f"workspace must be absent or empty: {workspace}"
    except OSError as exc:
        return f"workspace is unreadable: {workspace}: {exc}"
    return None


def _interpreter_error() -> str | None:
    """Return a refusal message when this interpreter cannot run the copied suite."""
    missing = []
    for module in ("pytest", "cli_extended"):
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(module)
    if missing:
        return (
            f"interpreter {sys.executable} cannot import {', '.join(missing)}; "
            "use one with pytest and cli_extended installed (for example "
            "/opt/mdt/venv/bin/python3 or /opt/tester-venv/bin/python)"
        )
    return None


def main(argv: list[str] | None = None) -> int:
    """Copy the fixture and return the copied suite's pytest exit status."""
    args = _parser().parse_args(argv)
    repo_root = (args.repo_root if args.repo_root is not None else Path(__file__).resolve().parents[2]).resolve()
    project_root = repo_root / "cmru"
    temporary_workspace = None
    if args.workspace is None:
        temporary_workspace = tempfile.TemporaryDirectory(prefix="cmru-r2-preflight-")
        workspace = Path(temporary_workspace.name)
    else:
        workspace = args.workspace.resolve()
        problem = _workspace_error(workspace)
        if problem is not None:
            print(f"R2_PREFLIGHT: ERROR {problem}", file=sys.stderr)
            return 2

    try:
        interpreter_problem = _interpreter_error()
        if interpreter_problem is not None:
            print(f"R2_PREFLIGHT: ERROR {interpreter_problem}", file=sys.stderr)
            return 2

        try:
            copier = (
                copy_project_fixture
                if copy_project_fixture is not None
                else _load_fixture_copier(repo_root)
            )
            copied_project = copier(
                repo_root=repo_root,
                project_root=project_root,
                workspace=workspace,
            )
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            print(f"R2_PREFLIGHT: ERROR fixture copy failed: {exc}", file=sys.stderr)
            return 2

        env = os.environ.copy()
        env.pop("HOOK_ROLLOUT_SOURCE_ROOT", None)
        env["PYTHONPATH"] = PYTHONPATH
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        print(f"R2_PREFLIGHT: copied fixture to {copied_project}; running campaign control", flush=True)
        result = subprocess.run(
            [sys.executable, *PYTEST_ARGV],
            cwd=copied_project,
            env=env,
            check=False,
        )
        if result.returncode == 0:
            print(f"R2_PREFLIGHT: PASS copied suite control passed ({copied_project})", flush=True)
            return 0
        print(
            f"R2_PREFLIGHT: FAIL copied suite control exited {result.returncode} ({copied_project})",
            flush=True,
        )
        return result.returncode
    finally:
        if temporary_workspace is not None:
            temporary_workspace.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
