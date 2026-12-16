"""CIU-229: three `ciu worktree rm` defects measured during a real cleanup.

1. the first attempt failed with "ignored state changed since the initial
   inventory" and a retry succeeded — the change was CIU's OWN earlier step in
   the same `rm` (a child `ciu` run writing an interpreter cache into the
   checkout), which the inventory could neither excuse nor name;
2. a record-less (`git worktree add`) checkout with N identity-less committed
   CIU roots refused once PER ROOT (12 refusals for one `rm`);
3. `--dry-run` reported a landed branch "kept-unmerged" because it compared a
   stale LOCAL `main` instead of the configured upstream.

Real Git worktrees and a real remote; only `ciu clean` (`_clean_in`) and CIU
env generation are stand-ins, as in the neighbouring lifecycle tests.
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


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    assert _git(["add", name], repo).returncode == 0
    assert _git(["commit", "-m", name], repo).returncode == 0
    return _git(["rev-parse", "HEAD"], repo).stdout.strip()


def _ignore(tmp_repo: Path, *patterns: str) -> None:
    ignore = tmp_repo / ".gitignore"
    ignore.write_text(
        ignore.read_text(encoding="utf-8") + "".join(f"{item}\n" for item in patterns),
        encoding="utf-8",
    )
    assert _git(["add", ".gitignore"], tmp_repo).returncode == 0
    assert _git(["commit", "-m", "ignore"], tmp_repo).returncode == 0


# --- (1) the inventory must not refuse CIU's own step ----------------------


def test_rm_ignores_its_own_child_run_interpreter_cache(tmp_repo, fake_generate_env, monkeypatch):
    """A child `ciu` run writes `__pycache__` into the checkout it cleans."""
    _ignore(tmp_repo, "__pycache__/")
    record = worktree.create(tmp_repo, "one", base="main")
    checkout = record.git_worktree_path

    def clean(root, *, yes, plan_only=False, **_kwargs):
        if not plan_only:
            cache = Path(root) / "__pycache__"
            cache.mkdir(exist_ok=True)
            (cache / "step.cpython-314.pyc").write_bytes(b"\0" * 64)
        return 0

    monkeypatch.setattr(worktree, "_clean_in", clean)
    removed = worktree.remove(tmp_repo, "one")
    assert not removed.exists()


def test_rm_names_the_ignored_path_that_changed_under_it(
    tmp_repo, fake_generate_env, monkeypatch
):
    """A change CIU did not make stays a refusal — and now says WHICH path."""
    _ignore(tmp_repo, "junk/")
    record = worktree.create(tmp_repo, "one", base="main")

    def clean(root, *, yes, plan_only=False, **_kwargs):
        if not plan_only:
            junk = Path(root) / "junk"
            junk.mkdir(exist_ok=True)
            (junk / "payload.bin").write_bytes(b"user data")
        return 0

    monkeypatch.setattr(worktree, "_clean_in", clean)
    with pytest.raises(worktree.WorktreeRemovalError) as exc:
        worktree.remove(tmp_repo, "one")

    message = str(exc.value)
    assert "ignored state changed since the initial inventory" in message
    assert "junk" in message
    assert record.git_worktree_path.is_dir()


# --- (2) one refusal for a record-less checkout, never one per root --------


def test_a_record_less_worktree_refuses_once_with_a_supported_remedy(
    tmp_repo, fake_generate_env, monkeypatch
):
    # A monorepo shape: the CIU root sits BELOW the git toplevel (as in vbpub).
    for name in ("ciu", "svc-a", "svc-b"):
        root = tmp_repo / name
        root.mkdir()
        (root / "ciu.global.defaults.toml.j2").write_text("[ciu]\n", encoding="utf-8")
    assert _git(["add", "-A"], tmp_repo).returncode == 0
    assert _git(["commit", "-m", "roots"], tmp_repo).returncode == 0

    target = tmp_repo / ".worktrees" / "plain"
    target.parent.mkdir()
    assert _git(
        ["worktree", "add", "-b", "plain", str(target), "main"], tmp_repo
    ).returncode == 0
    for name in ("", "ciu", "svc-a", "svc-b"):
        (target / name / "ciu.instance.generated.toml").write_text(
            "[ciu]\n", encoding="utf-8"
        )
    ciu_root = tmp_repo / "ciu"
    calls: list[Path] = []
    monkeypatch.setattr(
        worktree, "_clean_in",
        lambda root, *, yes, plan_only=False, **_kw: calls.append(root) or 0,
    )

    document = worktree.remove_document(ciu_root, "plain", dry_run=True)
    refusals = [
        blocker for blocker in document["blockers"]
        if "is not a CIU-managed worktree instance" in blocker
    ]
    assert len(refusals) == 1
    refusal = refusals[0]
    assert refusal.count("no readable generated instance identity") == 1
    assert "git worktree remove" in refusal
    assert calls == []

    with pytest.raises(worktree.WorktreeRemovalError) as exc:
        worktree.remove_document(ciu_root, "plain")
    message = str(exc.value)
    assert message.count("is not a CIU-managed worktree instance") == 1
    assert "git worktree remove" in message
    assert calls == []
    assert target.is_dir()
    assert _git(["rev-parse", "--verify", "refs/heads/plain"], tmp_repo).returncode == 0


# --- (3) the merged check must use the CONFIGURED upstream ----------------


def test_dry_run_judges_mergedness_against_the_upstream_not_stale_main(
    tmp_repo, fake_generate_env, tmp_path
):
    remote = tmp_path / "origin.git"
    assert _git(["init", "--bare", "-b", "main", str(remote)], tmp_repo).returncode == 0
    assert _git(["remote", "add", "origin", str(remote)], tmp_repo).returncode == 0
    assert _git(["push", "origin", "main"], tmp_repo).returncode == 0

    record = worktree.create(tmp_repo, "one", base="main")
    tip = _commit(record.git_worktree_path, "own.txt")

    # Land the branch on the upstream in a separate clone, then fetch: the
    # LOCAL main stays stale, which is the state the old comparison misread.
    lander = tmp_path / "lander"
    assert _git(["clone", str(remote), str(lander)], tmp_repo).returncode == 0
    assert _git(["config", "user.email", "t@example.com"], lander).returncode == 0
    assert _git(["config", "user.name", "Test"], lander).returncode == 0
    assert _git(
        ["fetch", str(tmp_repo), f"refs/heads/{record.branch}:refs/heads/landed"],
        lander,
    ).returncode == 0
    assert _git(
        ["merge", "--no-ff", "landed", "-m", "land one"], lander
    ).returncode == 0
    assert _git(["push", "origin", "main"], lander).returncode == 0
    assert _git(["fetch", "origin"], tmp_repo).returncode == 0
    # Fixture sanity: the tip is in the upstream and NOT in the stale local main.
    assert _git(["merge-base", "--is-ancestor", tip, "refs/remotes/origin/main"], tmp_repo).returncode == 0
    assert _git(["merge-base", "--is-ancestor", tip, "refs/heads/main"], tmp_repo).returncode == 1

    document = worktree.remove_document(tmp_repo, "one", dry_run=True)
    assert document["branch"]["outcome"] == "deleted"
    assert "origin/main" in document["branch"]["reason"]
