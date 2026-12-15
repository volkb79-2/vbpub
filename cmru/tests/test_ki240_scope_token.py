"""KI-240: a many-project release/build keeps its full scope off the pathname."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from cmru import transaction


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "README.md").write_text("source\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "-c", "user.name=CMRU Test", "-c", "user.email=test@example.invalid",
         "commit", "-q", "-m", "source")
    return root, _git(root, "rev-parse", "HEAD")


def _long_scope() -> list[str]:
    return [f"project-{number:03d}" for number in range(40)]


@pytest.mark.parametrize("purpose", ["release", "build"])
def test_many_project_transaction_uses_bounded_name_for_worktree_and_sidecars(
    tmp_path, purpose,
):
    root, base = _repo(tmp_path)
    names = _long_scope()
    workspace = transaction.create_workspace(
        root, base=base, purpose=purpose, scope=",".join(names),
    )
    try:
        assert workspace.path.is_dir()
        assert workspace.branch == workspace.path.name
        assert len(workspace.path.name.encode("utf-8")) <= 255
        assert len((transaction._release_token(workspace) + ".promotion-failure.json").encode("utf-8")) <= 255
        assert re.search(r"-40-projects-[0-9a-f]{12}-[0-9a-z]{6}$", workspace.branch)
    finally:
        transaction.remove_workspace(workspace)


def test_short_scope_keeps_its_literal_readable_name():
    branch = transaction._new_transaction_branch("release", "demo,ciu", identity="a1b2c3")
    assert "-demo-ciu-a1b2c3" in branch
    assert "-projects-" not in branch


def test_long_but_fitting_scope_keeps_its_literal_token():
    scope = "a" * 200
    branch = transaction._new_transaction_branch("release", scope, identity="a1b2c3")

    assert f"-{scope}-a1b2c3" in branch
    assert len(branch.encode("utf-8")) <= 255
    token = branch.removeprefix("cmru-release-")
    assert len((token + ".promotion-failure.json").encode("utf-8")) <= 255


def test_identity_that_leaves_no_room_refuses_with_a_value_error(monkeypatch):
    """The bound is only reachable if the identity itself consumes the budget.

    With the shipped constants the bounded hash token (``<N>-projects-<12 hex>``, 23 bytes) always
    fits the residual scope budget, so the guard is a real invariant rather than dead code. Shrinking
    the component limit models the case it exists for -- an identity long enough that no scope token
    can be safe -- and the constructor must refuse instead of emitting an oversized branch or
    worktree basename.
    """
    # 40 bytes is less than the fixed head+tail (33) and the sidecar overhead (46) alone, so EVERY
    # scope is refused -- long and short alike. That is the honest shape of the guard.
    monkeypatch.setattr(transaction, "_MAX_FS_COMPONENT_BYTES", 40)
    for scope in ("a" * 200, "dddd"):
        with pytest.raises(ValueError, match="leaves no room for a safe scope token"):
            transaction._new_transaction_branch("release", scope, identity="a")

    # 60 bytes leaves a positive residual budget, so an ordinary short scope still fits and only an
    # overlong one is hashed. This separates "the identity consumed the budget" from "the scope was
    # long", which is what the guard is about.
    monkeypatch.setattr(transaction, "_MAX_FS_COMPONENT_BYTES", 60)
    assert "-dddd-" in transaction._new_transaction_branch(
        "release", "dddd", identity="a",
    )


def test_resume_and_cleanup_read_full_scope_from_sidecar(tmp_path):
    root, base = _repo(tmp_path)
    names = _long_scope()
    workspace = transaction.create_workspace(
        root, base=base, purpose="release", scope=",".join(names),
    )
    try:
        transaction.write_release_scope(root, workspace, names)
        resumed = transaction.resume_workspace(root, workspace.path)

        assert transaction.read_release_scope_for_path(resumed.path) == names
        assert transaction.read_release_scope(root, resumed) == names
        assert transaction.read_release_scope_for_workspace(root, resumed) == names
        sidecars = transaction.release_sidecar_paths(root, resumed.branch)
        assert len(sidecars) == 1 and sidecars[0].is_file()

        transaction.forget_release_scope(root, resumed)
        assert transaction.read_release_scope(root, resumed) is None
        assert transaction.release_sidecar_paths(root, resumed.branch) == []
    finally:
        transaction.remove_workspace(workspace)
