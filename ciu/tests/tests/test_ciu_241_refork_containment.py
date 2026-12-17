"""CIU-241: `ciu worktree refork` accepts a branch that LANDED in the trunk.

`refork` used to require `merge-base --is-ancestor <trunk> HEAD` (trunk inside
the branch). The ordinary end-of-life state of a merged instance is the OPPOSITE
containment — HEAD inside the trunk — so refork refused it with "diverged and
was not rebased", a false statement whose prescribed remedy (rebase) is wrong
for a merged branch.

Real Git worktrees and real merges; only CIU env generation is faked.
"""
from __future__ import annotations

import json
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


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    assert _git(["add", name], repo).returncode == 0
    assert _git(["commit", "-m", name], repo).returncode == 0
    return _git(["rev-parse", "HEAD"], repo).stdout.strip()


def _stored(record) -> dict:
    return json.loads(record.record_path.read_text(encoding="utf-8"))


def test_refork_records_the_tip_of_a_branch_that_landed_in_the_trunk(
    tmp_repo, fake_generate_env
):
    """241(a): merge into the trunk, ADVANCE the trunk, refork re-records the tip."""
    record = worktree.create(tmp_repo, "one", base="main")
    checkout = record.git_worktree_path
    tip = _commit(checkout, "own.txt")

    assert _git(
        ["merge", "--no-ff", record.branch, "-m", "land one"], tmp_repo
    ).returncode == 0
    trunk_tip = _commit(tmp_repo, "later.txt")
    # The end-of-life containment: the trunk contains the branch, not vice versa.
    # A `--no-ff` merge makes the branch tip an ancestor of the trunk, so the
    # containment to REFUTE is the trunk inside the branch (`merge-base
    # --is-ancestor main tip`), the one refork used to demand.
    assert _git(["merge-base", "--is-ancestor", "main", tip], tmp_repo).returncode == 1
    assert _git(["merge-base", "--is-ancestor", tip, "main"], tmp_repo).returncode == 0

    assert worktree.inspect_instance(tmp_repo, "one")["fork_point"]["status"] == "stale"

    document = worktree.refork_instance(tmp_repo, "one")
    assert document["operation"] == "refork"
    assert document["refork"]["changed"] is True
    assert document["refork"]["fork_point_sha"] == tip
    assert _stored(record)["fork_point_sha"] == tip
    assert worktree.inspect_instance(tmp_repo, "one")["fork_point"]["status"] == "current"

    # Idempotence is unchanged: a current record stays byte-identical.
    before = record.record_path.read_bytes()
    second = worktree.refork_instance(tmp_repo, "one")
    assert second["refork"]["changed"] is False
    assert second["refork"]["fork_point_sha"] == tip
    assert record.record_path.read_bytes() == before


def test_refork_still_refuses_a_genuinely_diverged_branch(tmp_repo, fake_generate_env):
    """241(b): neither contains the other — refused, naming both facts."""
    record = worktree.create(tmp_repo, "one", base="main")
    tip = _commit(record.git_worktree_path, "own.txt")
    trunk_tip = _commit(tmp_repo, "later.txt")
    previous = _stored(record)["fork_point_sha"]

    with pytest.raises(worktree.WorktreeError) as exc:
        worktree.refork_instance(tmp_repo, "one")

    message = str(exc.value)
    assert "diverged" in message
    # The two containment facts, each with its commit.
    assert trunk_tip in message and tip in message
    assert "'main' is not an ancestor of HEAD" in message
    assert "HEAD is not an ancestor of 'main'" in message
    assert _stored(record)["fork_point_sha"] == previous
