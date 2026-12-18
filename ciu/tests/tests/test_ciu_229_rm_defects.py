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

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import worktree  # noqa: E402
from ciu.workspace_env import read_instance_identity_env  # noqa: E402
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


def test_a_root_whose_identity_cannot_be_read_joins_the_one_refusal(
    tmp_repo, fake_generate_env, write_instance_facts, monkeypatch
):
    """CIU-229 item 2: an UNREADABLE root is identity-less, not a crash.

    The refusal above counts a root whose generated record is merely absent or
    empty. A root whose record is present and UNPARSEABLE raises
    ``WorkspaceEnvError`` from the identity reader — one root's corrupt file
    must not abort the whole `ciu worktree rm` plan, it is one more root CIU
    cannot prove and therefore one more item in the same single refusal.
    """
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
    # Every other root proves its identity, so only ONE is identity-less.
    for root in (target, target / "ciu", target / "svc-a"):
        write_instance_facts(
            root, instance_id="abc123", network="repo-network",
            repo_root=str(root), physical_repo_root=str(root), repo_name="repo",
        )
    (target / "svc-b" / "ciu.instance.generated.toml").write_text(
        "[ciu.instance.generated\n", encoding="utf-8"
    )

    calls: list[Path] = []
    monkeypatch.setattr(
        worktree, "_clean_in",
        lambda root, *, yes, plan_only=False, **_kw: calls.append(root) or 0,
    )
    ciu_root = tmp_repo / "ciu"

    # Sanity: the corrupt record really does raise from the identity reader.
    with pytest.raises(ValueError):
        read_instance_identity_env(target / "svc-b")

    document = worktree.remove_document(ciu_root, "plain", dry_run=True)
    refusals = [
        blocker for blocker in document["blockers"]
        if "is not a CIU-managed worktree instance" in blocker
    ]
    assert len(refusals) == 1
    refusal = refusals[0]
    assert refusal.count("no readable generated instance identity") == 1
    assert "1 of the " in refusal
    assert str(target / "svc-b") in refusal
    assert calls == []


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


def test_dry_run_reports_mergedness_it_could_not_prove(tmp_repo, fake_generate_env, monkeypatch):
    """CIU-229 item 3: an unanswerable comparison is reportable, not a guess.

    ``merge-base --is-ancestor`` answers 0 (contained) or 1 (not contained);
    any other status is the question itself failing (a damaged object, a ref
    that is not a commit), and folding it into "not contained" would report
    an unmerged branch on no evidence. The plan must name the ref it failed on.
    """
    record = worktree.create(tmp_repo, "one", base="main")
    _commit(record.git_worktree_path, "own.txt")  # never merged anywhere

    real_git = worktree._git

    def unanswerable(args, cwd):
        if args[:1] == ["merge-base"] and "--is-ancestor" in args:
            return subprocess.CompletedProcess(args, 128, "", "fatal: bad object")
        return real_git(args, cwd)

    monkeypatch.setattr(worktree, "_git", unanswerable)

    document = worktree.remove_document(tmp_repo, "one", dry_run=True)
    branch = document["branch"]
    assert branch["outcome"] == "kept-unmerged"
    assert "could not prove mergedness into refs/heads/main" in branch["reason"]
    assert "fatal: bad object" in branch["reason"]
    # The refusal names the comparison that failed, not a guessed verdict.
    assert "is not contained in base branch" not in branch["reason"]
