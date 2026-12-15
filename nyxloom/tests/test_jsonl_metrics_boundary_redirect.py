"""Regression witness for malformed redirect tokens in transcript commands."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _load_tool():
    path = TOOLS / "jsonl-metrics.py"
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_lexed_redirect_target_with_unbalanced_quote_does_not_abort_scan():
    """The inner split sees `%s'` after `<%ae>` was lexed as redirection."""
    metrics = _load_tool()
    command = "git log -3 --format='%h %an <%ae> %s' -- dir"

    metrics._bash_redirect_targets(command)  # may retain an unclassified raw token
    assert metrics.extract_bash_writes(command) == []
