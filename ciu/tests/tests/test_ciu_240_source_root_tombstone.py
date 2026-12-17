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

import os
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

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


class _UnconvertiblePath(os.PathLike):
    """A value claiming to be a path that ``os.fspath`` cannot convert.

    ``_source_root_accepted``/``_resourced_shared_record`` accept the recorded
    source root as ``str`` (the removal checkpoint, from JSON) or ``Path`` (a
    library record). This is the third shape those guards exist for: an object
    that passes the ``os.PathLike`` test and then raises from its protocol.
    """

    def __fspath__(self) -> str:
        raise TypeError("this recorded value carries no path")


def test_source_root_with_no_usable_path_is_refused(tmp_repo, fake_generate_env):
    """CIU-240: a record/checkpoint that carries NO path is a refusal, not a crash."""
    shared = worktree._shared_worktree()
    family_root, common = shared.discover_git_root(tmp_repo)

    # The ordinary shape: `checkpoint.get("source_git_root")` on a checkpoint
    # that has no such key (or a record field that is null).
    accepted, detail = worktree._source_root_accepted(
        tmp_repo, common, family_root, None
    )
    assert accepted is False
    assert detail == "missing (the record carries no creating checkout path)"

    # And a value that claims to be a path but cannot be converted.
    accepted, detail = worktree._source_root_accepted(
        tmp_repo, common, family_root, _UnconvertiblePath()
    )
    assert accepted is False
    assert detail == "missing (the record carries no creating checkout path)"


def test_rm_accepts_a_source_worktree_that_still_exists(
    tmp_repo, fake_generate_env, monkeypatch
):
    """CIU-240: a LIVE creating checkout that Git still registers is accepted.

    Only the TOMBSTONE was exercised before; the other accepted shape is a
    source root that exists and is still a worktree of this repository while
    it is NOT the invoking checkout, so neither the tombstone nor the invoking
    path accepts it and Git's own registration is what proves it.
    """
    outer, inner = _instance_from_inside_a_worktree(tmp_repo)
    shared = worktree._shared_worktree()
    family_root, common = shared.discover_git_root(tmp_repo)
    resolved = outer.git_worktree_path.resolve()

    accepted, detail = worktree._source_root_accepted(
        tmp_repo, common, family_root, outer.git_worktree_path
    )
    assert accepted is True
    assert detail == f"the worktree {resolved} of this repository"
    assert detail != f"the invoking checkout {Path(family_root).resolve()}"

    # `ciu clean` is the neighbour tests' stand-in here (CIU env generation is
    # faked too); the removal's record/repository checks run for real.
    monkeypatch.setattr(
        worktree, "_clean_in",
        lambda root, *, yes, plan_only=False, **_kw: 0,
    )
    name = Path(inner.git_worktree_path).name
    removed = worktree.remove(tmp_repo, name)
    assert not removed.exists()
    assert resolved.is_dir()


def test_resourcing_leaves_a_record_with_no_usable_source_root(
    tmp_repo, fake_generate_env
):
    """CIU-240: nothing to re-source means the record is returned untouched."""
    _instance_from_inside_a_worktree(tmp_repo)
    shared = worktree._shared_worktree()
    record = worktree._shared_record_for_logical_name(tmp_repo, "inner")
    assert record is not None
    family_root, _common = shared.discover_git_root(tmp_repo)

    absent = replace(record, source_git_root=None)
    assert worktree._resourced_shared_record(shared, absent, family_root) is absent

    unconvertible = SimpleNamespace(source_git_root=_UnconvertiblePath())
    assert (
        worktree._resourced_shared_record(shared, unconvertible, family_root)
        is unconvertible
    )
    # The record on disk is untouched by either call.
    assert shared.read_record(record.record_path).source_git_root == record.source_git_root


def test_resourcing_refuses_a_record_that_changed_under_the_lock(
    tmp_repo, fake_generate_env, monkeypatch
):
    """CIU-240: re-sourcing must not overwrite a record that changed under it.

    The creating checkout's tombstone is what makes this helper take the
    workspace lock and re-read the record; the re-read record is then the
    authority, and a different identity means CIU is about to heal somebody
    else's record.
    """
    outer, inner = _instance_from_inside_a_worktree(tmp_repo)
    assert _git(
        ["worktree", "remove", "--force", str(outer.git_worktree_path)], tmp_repo
    ).returncode == 0
    assert not outer.git_worktree_path.exists()

    shared = worktree._shared_worktree()
    record = worktree._shared_record_for_logical_name(tmp_repo, "inner")
    assert record is not None
    family_root, _common = shared.discover_git_root(tmp_repo)
    before = Path(record.record_path).read_text(encoding="utf-8")

    real_read = shared.read_record

    def changed(path):
        # The record really changed between the caller's read and the locked
        # re-read; this is what the guard compares.
        return replace(real_read(path), branch="a-different-branch")

    monkeypatch.setattr(shared, "read_record", changed)
    with pytest.raises(worktree.WorktreeError) as exc:
        worktree._resourced_shared_record(shared, record, family_root)

    assert "identity changed before re-sourcing" in str(exc.value)

    assert Path(record.record_path).read_text(encoding="utf-8") == before
