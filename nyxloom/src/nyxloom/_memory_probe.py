"""Temporary test-run diagnostic: publish the active nodeid in the worktree."""

import json
import os
from pathlib import Path


def pytest_runtest_logstart(nodeid: str, location: tuple[str, int | None, str]) -> None:
    """Record the active test so a remote memory sample can be attributed."""
    path = Path.cwd().parent / ".run-gate" / "nyxloom-current-test.json"
    payload = {
        "nodeid": nodeid,
        "worker": os.environ.get("PYTEST_XDIST_WORKER", "master"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
