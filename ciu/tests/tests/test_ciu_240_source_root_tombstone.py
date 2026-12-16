"""CIU-240: `ciu worktree rm` accepts an instance created from inside a linked
worktree that has since been removed.

The record's `source_git_root` is the INVOKING checkout's toplevel
(`libraries/worktree/src/worktree/core.py::discover_git_context`), so an
instance created from inside a linked worktree inherits a path that later
becomes a tombstone. `rm` compared that field with the toplevel of whichever
checkout invoked `rm`, so a removed source worktree could never match again.

Real Git worktrees; the fixture removes the creating worktree with plain
`git worktree remove`, and the record is never hand-edited.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import worktree  # noqa: E402
from tests.test_ciu_worktree_lease import (  # noqa: E402,F401
    _git,
    fake_generate_env,
    tmp_repo,
)


def _instance_from_inside_a_worktree(tmp_repo):
    """An instance whose recorded source root is a LINKED worktree."""
    outer = worktree.create(tmp_repo, "outer", base="main")
    inner = worktree.create(outer.git_worktree_path, "inner", base="main")
    shared = worktree._shared_record_for_logical_name(tmp_repo, "inner")
    assert Path(shared.source_git_root).resolve() == outer.git_worktree_path.resolve()
    return outer, inner


def test_rm_accepts_a_source_worktree_that_was_removed(
    tmp_repo, fake_generate_env, monkeypatch
):
    outer, inner = _instance_from_inside_a_worktree(tmp_repo)
    assert _git(
        ["worktree", "remove", "--force", str(outer.git_worktree_path)], tmp_repo
    ).returncode == 0
    assert not outer.git_worktree_path.exists()

    monkeypatch.setattr(
        worktree, "_clean_in",
        lambda root, *, yes, plan_only=False, **_kw: 0,
    )
    name = Path(inner.git_worktree_path).name
    document = worktree.remove_document(tmp_repo, name, dry_run=True)
    assert document["status"] == "dry-run"
    assert document["removed_path"] == str(inner.git_worktree_path)

    removed = worktree.remove(tmp_repo, name)
    assert not removed.exists()


def test_rm_refuses_a_source_root_that_is_not_this_repository(
    tmp_repo, fake_generate_env, tmp_path
):
    """The tombstone is accepted only as a worktree of THIS repository."""
    outer, inner = _instance_from_inside_a_worktree(tmp_repo)
    source = outer.git_worktree_path
    assert _git(["worktree", "remove", "--force", str(source)], tmp_repo).returncode == 0
    assert not source.exists()

    # The recorded source path is now a DIFFERENT repository's checkout.
    source.mkdir(parents=True)
    assert _git(["init", "-b", "main"], source).returncode == 0
    assert _git(["config", "user.email", "t@example.com"], source).returncode == 0
    assert _git(["config", "user.name", "Test"], source).returncode == 0
    (source / "README.md").write_text("other\n", encoding="utf-8")
    assert _git(["add", "README.md"], source).returncode == 0
    assert _git(["commit", "-m", "other"], source).returncode == 0

    name = Path(inner.git_worktree_path).name
    with pytest.raises(worktree.WorktreeRemovalError) as exc:
        worktree.remove_document(tmp_repo, name, dry_run=True)
    message = str(exc.value)
    assert "source" in message
    assert "git worktree add" in message  # a supported remedy, not "hand-edit"
    assert inner.git_worktree_path.is_dir()
