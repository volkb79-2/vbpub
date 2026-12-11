"""The seed hook's diagnosis, not just its failure class.

The fixture stack once failed every retry with
`docker operation failed (exit 1)`: the command and its stderr were discarded,
so the operator could not tell a missing image from a bad config. These tests
pin the message shape that replaced it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

HOOK = Path(__file__).parent / "wpfixture" / "hooks" / "post_compose_seed.py"


def _hook():
    spec = importlib.util.spec_from_file_location("post_compose_seed_unit", HOOK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Result:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_failure_names_the_command_and_the_stderr_tail(monkeypatch):
    hook = _hook()
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return _Result(returncode=1, stderr=b"Error response from daemon: No such image: wordpress:test\n")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    with pytest.raises(hook.ProvisionError) as caught:
        hook._run(["docker", "inspect", "a b"])
    message = str(caught.value)
    assert "docker inspect 'a b' failed (exit 1)" in message
    assert "No such image: wordpress:test" in message
    assert calls == [["docker", "inspect", "a b"]]


def test_the_stderr_tail_is_bounded(monkeypatch):
    hook = _hook()
    monkeypatch.setattr(
        hook.subprocess, "run",
        lambda *a, **k: _Result(returncode=2, stderr=b"x" * 5000 + b"THE-END"),
    )
    with pytest.raises(hook.ProvisionError) as caught:
        hook._run(["docker", "compose", "up"])
    message = str(caught.value)
    assert "THE-END" in message
    assert len(message) < 3000, "the stderr tail must stay bounded"
