#!/usr/bin/env python3
"""Campaign-shaped R2 pre-flight for CMRU (KI-244).

Copy CMRU's disposable fixture with the same closure and Git listing the
mutation campaign uses, then run the copied suite with the campaign control's
fail-fast flags. The copied tree carries no `.git` and the rollout hook source
override is removed, so a test that only works in a real checkout fails here
before an R2 launch burns a control run.

Run from the repository root:

    python3 cmru/tools/r2_preflight.py

Exit 0 only when the copied suite's control passes.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from project_fixture import copy_project_fixture

PYTEST_ARGV = (
    "-m", "pytest", "tests/", "-q", "-x",
    "-p", "no:estate_test_policy", "--cli-case-partial",
)
PYTHONPATH = "src:../libraries/worktree/src"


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


def main(argv: list[str] | None = None) -> int:
    """Copy the fixture and return the copied suite's pytest exit status."""
    args = _parser().parse_args(argv)
    repo_root = (args.repo_root if args.repo_root is not None else Path(__file__).resolve().parents[2]).resolve()
    project_root = repo_root / "cmru"
    if args.workspace is None:
        workspace = Path(tempfile.mkdtemp(prefix="cmru-r2-preflight-"))
    else:
        workspace = args.workspace.resolve()
        if workspace.exists() and any(workspace.iterdir()):
            print(f"R2_PREFLIGHT: ERROR workspace must be absent or empty: {workspace}", file=sys.stderr)
            return 2

    try:
        copied_project = copy_project_fixture(
            repo_root=repo_root,
            project_root=project_root,
            workspace=workspace,
        )
    except (OSError, RuntimeError, ValueError) as exc:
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


if __name__ == "__main__":
    raise SystemExit(main())
