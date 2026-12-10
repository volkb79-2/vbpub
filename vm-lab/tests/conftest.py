"""Expose the in-repository vmscreen package to the vm-lab unit lane."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "libraries" / "vmscreen" / "src"))


@pytest.fixture(autouse=True)
def unprivileged_start(monkeypatch):
    """Every start test states its UID at the boundary instead of inheriting the gate's.

    `start` refuses UID 0 (VML-BL-14). A gate that runs the suite as root would otherwise make
    every start test refuse for the wrong reason, and the tests must not depend on the UID they
    run under.
    """
    from vm_lab import core as vm_lab

    monkeypatch.setattr(vm_lab, "current_uid", lambda: 1003)
