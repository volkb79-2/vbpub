"""CIU-247 — a nested CIU root committed LATER is visible to a worktree that
predates it.

Observed (ciu 7.28.0, consumer `wordpress-salvage`): a root committed on the
branch of an EXISTING worktree had no runtime entry in that worktree's
committed-root enumeration, so `ciu up --dir <stack>` refused with

    [S16] nested CIU root ... has 0 committed runtime entries; expected exactly one

even with an explicit `--root-folder`, and `ciu worktree ensure` did not re-derive
it either.

The diagnosis, which these witnesses pin: `_committed_root_entries` enumerates
the ALLOCATION-TIME set in the PRIMARY worktree at the record's fork point, and
`_verify_unrecorded_nested_root_runtime` trusts the persisted `root_entries`
verbatim. A root that exists only on the linked worktree's branch is present in
NEITHER, and `ensure`'s ready fast path (`_ready_roots_are_complete`) compared
the recorded set against that same primary/fork-point derivation, so it always
agreed and fast-returned ready.

Every arm below runs on REAL Git, real shared-workspace records and real
generated-facts files; only `ciu env generate` (whose derivation is CIU-75's own
subject) and the Docker daemon are replaced at their seams. The controlled-wrong
arms restore the pre-fix behaviour and show the same corpus RED.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import workspace_env, worktree  # noqa: E402

from test_ciu_worktree import _git, _instance_id_for  # noqa: E402,F401

MARKER = "ciu.global.defaults.toml.j2"


def _commit(git_root: Path, message: str) -> None:
    assert _git(["add", "."], git_root).returncode == 0
    assert _git(["commit", "-m", message], git_root).returncode == 0


def _network_for(path: Path) -> str:
    return f"repo-{_instance_id_for(path)}-network"


@pytest.fixture
def later_root_env(tmp_path, monkeypatch, write_instance_facts):
    """A monorepo CIU root `component`, one managed worktree, and a SECOND CIU
    root committed on that worktree's branch AFTER the worktree existed.

    The new root is committed exactly the way the consumer did it: the root
    directory and its marker land as a commit on the worktree's own branch, so
    the PRIMARY checkout's tree (where the allocation set is enumerated) never
    contains it.
    """
    git_root = tmp_path / "mono"
    component = git_root / "component"
    component.mkdir(parents=True)
    assert _git(["init", "-b", "main"], git_root).returncode == 0
    assert _git(["config", "user.email", "t@example.com"], git_root).returncode == 0
    assert _git(["config", "user.name", "Test"], git_root).returncode == 0
    (component / MARKER).write_text("[ciu]\n", encoding="utf-8")
    (git_root / ".gitignore").write_text(
        "ciu.env\nciu.global.instance.toml.j2\nciu.instance.generated.toml\n",
        encoding="utf-8",
    )
    _commit(git_root, "init")

    def write_facts(path: Path) -> None:
        write_instance_facts(
            path,
            instance_id=_instance_id_for(path),
            network=_network_for(path),
            repo_root=str(path),
            physical_repo_root=str(path),
            repo_name="repo",
        )

    def fake_generate_env_in(
        path: Path, *, identity_only: bool = False, allocation_lock_held: bool = False
    ) -> int:
        write_facts(Path(path))
        return 0

    def fake_generate_ciu_env(
        path: Path, output_path=None, *, notice_stream=None, **kwargs
    ) -> Path:
        # `_committed_root_entries` prepares every NON-selected committed root
        # through this seam; the real verb's derivation is not this file's
        # subject (see test_ciu_248_offline_root.py for that).
        write_facts(Path(path))
        return Path(path) / "ciu.env"

    monkeypatch.setattr(worktree, "_generate_env_in", fake_generate_env_in)
    monkeypatch.setattr(workspace_env, "generate_ciu_env", fake_generate_ciu_env)
    monkeypatch.setattr(worktree, "_docker_network_exists", lambda _network: False)
    monkeypatch.setattr(worktree, "_docker_network_details", lambda _network: None)

    record = worktree.create(component, "later-root", profile="core")
    judged = record.git_worktree_path
    new_root = judged / "wordpress-salvage"
    new_root.mkdir()
    (new_root / MARKER).write_text("[ciu]\n", encoding="utf-8")
    _commit(judged, "add wordpress-salvage CIU root on the branch")
    # Deliberately NO generated facts yet: the witness for `ensure` proves the
    # newly visible root was PREPARED (its facts appear), not merely listed.

    shared = worktree._shared_record_for_checkout(record.ciu_root)
    assert shared is not None
    return type("Env", (), {
        "git_root": git_root,
        "component": component,
        "record": record,
        "judged": judged,
        "new_root": new_root,
        "shared": shared,
        "root_offsets": lambda _self=0: [
            entry["offset"] for entry in _entries(shared) if isinstance(entry, dict)
        ],
    })


def _write_new_root_facts(env, write_instance_facts) -> None:
    write_instance_facts(
        env.new_root,
        instance_id=_instance_id_for(env.new_root),
        network=_network_for(env.new_root),
        repo_root=str(env.new_root),
        physical_repo_root=str(env.new_root),
        repo_name="repo",
    )


def _entries(shared) -> list:
    entries = shared.metadata.get("root_entries")
    assert isinstance(entries, list), entries
    return entries


def _fresh_shared(env):
    """Re-read the family record: `ensure` rewrites it as a whole."""
    shared = worktree._shared_record_for_checkout(env.record.ciu_root)
    assert shared is not None
    return shared


def _with_metadata(shared, **changes):
    meta = dict(shared.metadata)
    for key, value in changes.items():
        meta[key] = value
    return replace(shared, metadata=meta)


class TestLaterCommittedRootIsVisible:
    """The enumeration and the runtime verification both see the judged tree."""

    def test_allocation_time_set_does_not_contain_the_later_root(self, later_root_env):
        """The staleness itself: after `create`, the recorded set is the
        PRIMARY checkout's fork-point set, which does not carry the root that
        this worktree's own branch commits."""
        assert later_root_env.record.ciu_root_offset == Path("component")
        assert [entry["offset"] for entry in _entries(later_root_env.shared)] == [
            "component"
        ]
        assert (later_root_env.new_root / MARKER).is_file()
        assert _git(
            ["cat-file", "-e", "HEAD:wordpress-salvage/" + MARKER],
            later_root_env.judged,
        ).returncode == 0

    def test_ensure_rederives_and_prepares_the_later_root(self, later_root_env):
        """`ciu worktree ensure` must re-derive, not fast-return ready on the
        recorded set — and the newly visible root is PREPARED, not merely listed
        (its generated facts do not exist until the preparation step runs)."""
        assert workspace_env.read_generated_facts(later_root_env.new_root) == {}

        ensured = worktree.ensure(later_root_env.component, later_root_env.record.logical_name)

        assert ensured.state == "ready"
        entries = [entry for entry in _entries(_fresh_shared(later_root_env)) if isinstance(entry, dict)]
        assert [entry["offset"] for entry in entries] == [
            "component",
            "wordpress-salvage",
        ]
        later_entry = entries[1]
        assert later_entry["state"] == "ready"
        assert later_entry["root_instance_id"]
        assert later_entry["network"] == _network_for(later_root_env.new_root)
        # The new root's generated facts exist — it was prepared, not just
        # recorded as ready.
        facts = workspace_env.read_generated_facts(later_root_env.new_root)
        assert facts["instance_id"] == _instance_id_for(later_root_env.new_root)

    def test_runtime_verification_accepts_the_later_root(
        self, later_root_env, write_instance_facts
    ):
        """The reported refusal, exact seam: `_verify_unrecorded_nested_root_runtime`
        used to answer "0 committed runtime entries" for a root this checkout
        commits. It must accept it, proving identity against the generated facts."""
        _write_new_root_facts(later_root_env, write_instance_facts)
        shared = _with_metadata(later_root_env.shared, root_entries=[
            entry for entry in _entries(later_root_env.shared)
            if entry.get("offset") == "component"
        ])
        worktree._verify_unrecorded_nested_root_runtime(
            later_root_env.new_root,
            shared,
            expected_instance_id=_instance_id_for(later_root_env.new_root),
            expected_network=_network_for(later_root_env.new_root),
        )

    def test_explicit_root_folder_reaches_the_same_acceptance(
        self, later_root_env, write_instance_facts
    ):
        """The entry's second observation: an explicit `--root-folder` at the
        later root must reach the acceptance path too — the block was downstream
        of root resolution, never in it."""
        _write_new_root_facts(later_root_env, write_instance_facts)
        resolved = workspace_env.resolve_env_root(
            later_root_env.judged, later_root_env.new_root.resolve(), MARKER
        )
        assert resolved == later_root_env.new_root.resolve()

        shared = _with_metadata(later_root_env.shared, root_entries=[])
        worktree._verify_unrecorded_nested_root_runtime(
            resolved,
            shared,
            expected_instance_id=_instance_id_for(resolved),
            expected_network=_network_for(resolved),
        )


class TestS16IsNotWeakened:
    """A root that is genuinely not committed refuses, and refuses louder."""

    def test_uncommitted_root_still_refuses_with_both_remedies(self, later_root_env):
        """A directory with a marker that the branch never committed is NOT a
        root of this checkout: refusal, with the count AND both remedies
        (previously the message named a symptom and no remedy)."""
        drafts = later_root_env.judged / "drafts"
        drafts.mkdir()
        (drafts / MARKER).write_text("[ciu]\n", encoding="utf-8")
        shared = _with_metadata(later_root_env.shared, root_entries=[])

        with pytest.raises(
            worktree.RuntimeNetworkVerificationError,
            match=r"has 0 committed runtime entries; expected exactly one.*"
                  r"commit the root marker on this branch.*ciu worktree ensure",
        ):
            worktree._verify_unrecorded_nested_root_runtime(
                drafts,
                shared,
                expected_instance_id=None,
                expected_network="",
            )

    def test_duplicate_recorded_entries_still_refuse_as_ambiguous(
        self, later_root_env, write_instance_facts
    ):
        """The recorded set can still legitimately disagree with the tree (a
        corrupted record): two entries for one offset is ambiguous and refuses,
        naming the re-derivation remedy."""
        _write_new_root_facts(later_root_env, write_instance_facts)
        shared = _with_metadata(later_root_env.shared, root_entries=[
            {"offset": "wordpress-salvage", "root_instance_id": "a",
             "network": "repo-a-network", "state": "ready"},
            {"offset": "wordpress-salvage", "root_instance_id": "b",
             "network": "repo-b-network", "state": "ready"},
        ])
        with pytest.raises(
            worktree.RuntimeNetworkVerificationError,
            match=r"has 2 committed runtime entries; expected exactly one.*"
                  r"ciu worktree ensure",
        ):
            worktree._verify_unrecorded_nested_root_runtime(
                later_root_env.new_root,
                shared,
                expected_instance_id=_instance_id_for(later_root_env.new_root),
                expected_network=_network_for(later_root_env.new_root),
            )


class TestControlledWrong:
    """CONTROLLED-WRONG counterparts: the pre-fix behaviour, restored.

    The release enumerated only the PRIMARY checkout at the fork point and
    trusted the recorded `root_entries` verbatim. Re-creating exactly that
    through the two decision seams the fix introduced turns the witnesses above
    RED, so they are witnesses of the fix and not of the surrounding code.
    """

    @pytest.fixture
    def pre_fix(self, later_root_env, monkeypatch):
        monkeypatch.setattr(
            worktree, "_own_checkout_committed_roots", lambda *_args: None
        )
        monkeypatch.setattr(
            worktree, "_root_committed_at_own_head", lambda *_args: False
        )
        return later_root_env

    def test_ensure_fast_returns_ready_and_never_rederives(self, pre_fix):
        """Pre-fix: the recorded set and the re-derived set agree by
        construction, so `ensure` fast-returns and the new root stays invisible."""
        ensured = worktree.ensure(pre_fix.component, pre_fix.record.logical_name)

        assert ensured.state == "ready"
        entries = [entry["offset"] for entry in _entries(_fresh_shared(pre_fix))]
        assert entries == ["component"]
        assert "wordpress-salvage" not in entries

    def test_runtime_verification_refuses_with_zero_entries(
        self, pre_fix, write_instance_facts
    ):
        """Pre-fix: the reported refusal, reproduced byte for byte."""
        _write_new_root_facts(pre_fix, write_instance_facts)
        shared = _with_metadata(pre_fix.shared, root_entries=[
            entry for entry in _entries(pre_fix.shared)
            if entry.get("offset") == "component"
        ])

        with pytest.raises(
            worktree.RuntimeNetworkVerificationError,
            match="has 0 committed runtime entries; expected exactly one",
        ):
            worktree._verify_unrecorded_nested_root_runtime(
                pre_fix.new_root,
                shared,
                expected_instance_id=_instance_id_for(pre_fix.new_root),
                expected_network=_network_for(pre_fix.new_root),
            )


class TestSeamsRefuseRatherThanGuess:
    """The three ways the new seams must NOT answer.

    Each one distinguishes "I could not look" from "there is nothing there":
    an unreadable judged checkout, an unreadable own HEAD, and a selected root
    that lies outside the record's checkout. None may silently reuse the stale
    recorded set.
    """

    def test_own_checkout_roots_returns_none_for_the_primary_checkout(
        self, later_root_env
    ):
        """The shared-base rule stays the answer for the primary checkout: that
        is where the allocation set is already enumerated, and CIU-107 still
        governs a moved primary HEAD."""
        primary = worktree.primary_worktree_root(later_root_env.component).resolve()
        record = replace(
            later_root_env.record,
            git_worktree_path=primary,
            ciu_root_offset=later_root_env.component.relative_to(primary),
        )

        assert worktree._own_checkout_committed_roots(record, primary) is None

    def test_own_checkout_roots_returns_none_when_the_selected_root_is_elsewhere(
        self, later_root_env, tmp_path
    ):
        """A record whose selected root is outside its own checkout is not the
        judged tree for that enumeration; the allocation set stands."""
        primary = worktree.primary_worktree_root(later_root_env.component).resolve()
        # `ciu_root` is derived (`git_worktree_path / ciu_root_offset`), so an
        # offset that climbs out of the checkout is the shape to pin.
        record = replace(
            later_root_env.record,
            ciu_root_offset=Path("..") / "not-in-this-checkout",
        )

        assert worktree._own_checkout_committed_roots(record, primary) is None

    def test_own_checkout_roots_refuses_an_unreadable_judged_checkout(
        self, later_root_env, tmp_path
    ):
        """A judged checkout whose own HEAD cannot be enumerated is a refusal,
        never a silent fall-back to the allocation set."""
        primary = worktree.primary_worktree_root(later_root_env.component).resolve()
        broken = tmp_path / "broken-checkout"
        broken.mkdir()
        record = replace(
            later_root_env.record,
            git_worktree_path=broken,
            ciu_root_offset=Path("."),
        )

        with pytest.raises(
            worktree.WorktreeError, match="could not enumerate the committed CIU roots"
        ):
            worktree._own_checkout_committed_roots(record, primary)

    def test_own_head_membership_refuses_an_unreadable_checkout(self, tmp_path):
        """Membership is a git fact: an unreadable checkout cannot answer
        "this root is not committed here" — that answer is reserved for a
        checkout that really does not carry it."""
        not_a_checkout = tmp_path / "not-a-checkout"
        not_a_checkout.mkdir()

        with pytest.raises(
            worktree.RuntimeNetworkVerificationError,
            match="could not determine whether .* is a committed CIU root",
        ):
            worktree._root_committed_at_own_head(not_a_checkout)
