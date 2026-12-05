"""Shared import path and temporary-root helpers for the unit tests."""

from __future__ import annotations

import sys
import tempfile
import unittest
from collections.abc import AbstractContextManager
from contextlib import nullcontext
from pathlib import Path
from typing import NoReturn

_PROJECT = Path(__file__).resolve().parents[1]
_LIBRARY = _PROJECT / "files" / "usr" / "local" / "lib" / "dr-state"
if str(_LIBRARY) not in sys.path:
    sys.path.insert(0, str(_LIBRARY))

from dr_state.ids import StateId
from dr_state.paths import Paths
from dr_state.storage import KernelPair, Space, Stored


class StorageTestDouble:
    """Shared unused operations for test doubles passed as Storage."""

    name = "btrfs"
    paths: Paths

    @property
    def control_dir(self) -> Path:
        return self.paths.control_dir

    def session(self) -> AbstractContextManager[None]:
        return nullcontext()

    def list(self) -> list[Stored]:
        return self._unexpected("list")

    def running(self) -> str | None:
        return self._unexpected("running")

    def snapshot(self, source: StateId, target: StateId) -> None:
        _ = source, target
        self._unexpected("snapshot")

    def activate(self, state: StateId) -> None:
        _ = state
        self._unexpected("activate")

    def delete(self, state: StateId) -> None:
        _ = state
        self._unexpected("delete")

    def kernels(self, state: str) -> list[KernelPair]:
        _ = state
        return self._unexpected("kernels")

    def parent(self, state: StateId) -> StateId | None:
        _ = state
        return self._unexpected("parent")

    def locator(self, state: StateId) -> str:
        _ = state
        return self._unexpected("locator")

    def root_args(self, state: StateId) -> str:
        _ = state
        return self._unexpected("root_args")

    def space(self) -> Space:
        return self._unexpected("space")

    @staticmethod
    def _unexpected(operation: str) -> NoReturn:
        raise AssertionError(f"unexpected Storage.{operation} call in test double")


class TemporaryRootTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.paths = Paths(self.root)
    def tearDown(self) -> None:
        self._temporary.cleanup()
    def make_control_dir(self) -> None:
        self.paths.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.paths.control_dir.chmod(0o700)
        self.paths.metadata_dir.chmod(0o700)
    def isolate_lock_path(self) -> None:
        self.paths.lock_file.parent.mkdir(parents=True, exist_ok=True)
