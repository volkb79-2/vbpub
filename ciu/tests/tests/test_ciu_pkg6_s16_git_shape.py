"""PKG-6 — S16 is not git-shaped: the ownership/identity package.

One package, four tickets, one seam:

* **CIU-252 cause 1** — the S16.9 ownership record was looked up at
  ``repo_root / ciu.worktree-instance.json`` only, where *repo_root* is the
  CIU root `resolve_env_root` selected. A record that legitimately lives at the
  Git TOP-LEVEL was therefore never found for a deep CIU root, nothing was
  labelled, and `ciu down` became a no-op for a whole stack. The lookup is now
  ONE root-independent rule (SPEC S16.9): the explicit CIU root, else a walk up
  to the nearest CIU root that carries the record, else the record's own
  location.
* **CIU-252 cause 2** — the ownership fragment was built from the BASE render
  only, so a MODE overlay's own services (CIU-249) carried no label and
  `_owner_verdict` refused them. The fragment now covers the MERGED service set.
* **CIU-163 / CIU-222** — a standalone CIU root that is no Git repository (or a
  fresh `git init` with no commit) died at S16.3/S2.8. Those Git-derived facts
  are now recorded as ABSENT, and the S16 family steps that need a Git common
  directory (family lock, budget slot, managed-checkout record) are skipped for
  a positively non-Git root — loudly, never silently, for an INDETERMINATE one.
* **CIU-167** — an absent derived primary CIU root means "the primary checkout
  has no policy for this root": no cap, no lock, no lease. A CONFIGURED cap
  that cannot be enforced still refuses loudly.

The assertions that matter are the NEGATIVE ones: a root with no Git identity
must FAIL (this file's non-Git fixtures), and the git-family path must still
take its lock, so the degradation cannot leak into a real repository.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy, engine, worktree  # noqa: E402
from ciu.config_constants import GLOBAL_CONFIG_DEFAULTS, MACHINE_DIR  # noqa: E402
from ciu.workspace_env import (  # noqa: E402
    MACHINE_FACT_ENV_KEYS,
    read_generated_facts,
    write_generated_facts,
)
from tests.test_ciu_249_modes import (  # noqa: E402
    _declare_modes,
    _deploy,
    _stack_with_mode_templates,
)
from tests.test_ciu_render_selection_context import _build_repo  # noqa: E402

INSTANCE_ID = "pkg6-instance"
NETWORK = "pkg6-net"


# ---------------------------------------------------------------------------
# Fixtures — a CIU root, its generated facts, and an S16 record
# ---------------------------------------------------------------------------


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=False
    )


def _git_repo(path: Path) -> Path:
    """A real repository with one commit (never a fake)."""
    path.mkdir(parents=True, exist_ok=True)
    for argv in (
        ["init", "-b", "main"],
        ["config", "user.email", "t@example.com"],
        ["config", "user.name", "Test"],
        ["commit", "--allow-empty", "-m", "init"],
    ):
        done = _git(argv, path)
        assert done.returncode == 0, f"git {argv} failed: {done.stderr}"
    return path


def _facts(
    root: Path, *, instance_id: str = INSTANCE_ID, network: str = NETWORK,
    physical: str | None = None,
) -> Path:
    """This root's generated identity facts — what `ciu env generate` writes."""
    root.mkdir(parents=True, exist_ok=True)
    return write_generated_facts(
        root,
        {
            "repo_name": root.name or "repo",
            "instance_id": instance_id,
            "network": network,
            "physical_repo_root": physical or str(root),
            "repo_root": str(root),
            "public_fqdn": "",
        },
        machine_facts={key: "0" for key in MACHINE_FACT_ENV_KEYS},
    )


def _marker(root: Path) -> Path:
    """Make *root* a CIU root (`ciu.global.defaults.toml.j2` beside it)."""
    root.mkdir(parents=True, exist_ok=True)
    path = root / GLOBAL_CONFIG_DEFAULTS
    path.write_text("[ciu]\n", encoding="utf-8")
    return path


def _record(
    root: Path, *, offset: str = ".", worktree_path: Path | None = None,
    instance_id: str = INSTANCE_ID, network: str = NETWORK,
    state: str = "ready",
) -> Path:
    """A schema-v1 S16 record at *root*, describing *worktree_path* + *offset*."""
    doc = {
        "schema_version": 1,
        "logical_name": "managed",
        "display_name": "managed",
        "branch": "managed",
        "git_worktree_path": str((worktree_path or root).resolve()),
        "ciu_root_offset": offset,
        "created_at_utc": "2026-12-17T00:00:00Z",
        "base_ref": "main",
        "state": state,
        "runtime": {"instance_id": instance_id, "network": network},
        "recovery_status": None,
    }
    path = root / worktree.WORKTREE_INSTANCE_RECORD
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _labels(root: Path, physical: str | None = None) -> dict[str, str]:
    return {
        engine.OWNERSHIP_LABEL_INSTANCE: INSTANCE_ID,
        engine.OWNERSHIP_LABEL_REPO_ROOT: physical or str(root),
    }


# ===========================================================================
# CIU-252 cause 1 — ONE root-independent record lookup (SPEC S16.9)
# ===========================================================================


class TestTheRecordIsFoundWhereverItLives:
    def test_a_ciu_root_below_the_git_toplevel_is_labelled(self, tmp_path):
        """The `wp-aio` shape, measured in the field: the CIU root is a
        SUBDIRECTORY of the Git top-level, and the record lives at the
        top-level. The old `repo_root / record` lookup missed it and nothing
        was labelled — for the whole stack, base services included."""
        top = _git_repo(tmp_path / "top")
        ciu_root = top / "wp-aio"
        _marker(ciu_root)
        _facts(ciu_root)
        record = _record(top, offset="wp-aio", worktree_path=top)

        assert (ciu_root / worktree.WORKTREE_INSTANCE_RECORD).is_file() is False
        assert engine._instance_record_root(ciu_root) == (top.resolve(), record)
        assert engine.workspace_ownership_labels(ciu_root) == _labels(ciu_root)

    def test_a_gitless_root_is_labelled_from_its_own_record(self, tmp_path):
        """CIU-163/CIU-222: a standalone root with NO `.git` at all carries its
        record at its own root. Rule 1 finds it, and nothing here needs Git."""
        root = tmp_path / "standalone"
        _marker(root)
        _facts(root)
        _record(root)
        assert not (root / ".git").exists()

        assert engine._instance_record_root(root) == (
            root.resolve(), root / worktree.WORKTREE_INSTANCE_RECORD
        )
        assert engine.workspace_ownership_labels(root) == _labels(root)

    def test_a_primary_checkout_still_gets_no_labels(self, tmp_path):
        """The reservation is unchanged: a checkout no record describes is a
        PRIMARY/unmanaged checkout and stamps nothing."""
        root = tmp_path / "primary"
        _marker(root)
        _facts(root)
        assert engine._instance_record_root(root) is None
        assert engine.workspace_ownership_labels(root) is None

    def test_a_record_of_another_checkout_is_never_borrowed(self, tmp_path):
        """A nested project inside a managed worktree must not inherit its
        parent's identity: the record proves which CIU root it describes, and
        a record that describes somewhere else is not this root's."""
        parent = tmp_path / "parent"
        parent.mkdir()
        _record(parent, offset="somewhere-else", worktree_path=parent)
        root = parent / "proj"
        _marker(root)
        _facts(root)

        assert engine._instance_record_root(root) is None
        assert engine.workspace_ownership_labels(root) is None

    def test_a_malformed_ancestor_record_is_skipped_not_borrowed(
        self, tmp_path
    ):
        """An unreadable record cannot prove anything, so it is skipped rather
        than turned into a label — a mislabel is worse than no label."""
        parent = tmp_path / "parent"
        parent.mkdir()
        (parent / worktree.WORKTREE_INSTANCE_RECORD).write_text(
            "{not json\n", encoding="utf-8"
        )
        root = parent / "proj"
        _marker(root)
        _facts(root)

        assert engine._instance_record_root(root) is None
        assert engine.workspace_ownership_labels(root) is None

    def test_the_ciuroot_marker_ranks_above_a_nearer_bare_record(self, tmp_path):
        """The rule's ORDER: a CIU root that carries the record (marker +
        record) wins over a nearer directory that carries only the record —
        that is rule 2 before rule 3, not "nearest record wins"."""
        family = tmp_path / "family"
        _marker(family)
        far_record = _record(family, offset="a/deep", worktree_path=family)
        near = family / "a"
        near.mkdir()
        _record(near, offset="deep", worktree_path=near)
        root = near / "deep"
        _marker(root)
        _facts(root)

        assert engine._instance_record_root(root) == (family.resolve(), far_record)


# ===========================================================================
# CIU-252 cause 2 — the fragment covers the MERGED service set
# ===========================================================================

BASE_COMPOSE = """services:
  demo:
    image: alpine:3
volumes:
  demo-data: {}
networks:
  demo-net: {}
  workspace:
    external: true
"""

MODE_COMPOSE = """services:
  installer:
    image: alpine:3
volumes:
  mode-data: {}
networks:
  mode-net: {}
"""


class TestTheOwnershipFragmentCoversEveryMergedDocument:
    LABELS: dict[str, str] = {
        engine.OWNERSHIP_LABEL_INSTANCE: "abc123",
        engine.OWNERSHIP_LABEL_REPO_ROOT: "/host/repo",
    }

    def _entries(self) -> list[str]:
        return [f"{key}={value}" for key, value in sorted(self.LABELS.items())]

    def test_a_mode_service_the_base_does_not_have_is_labelled(self, tmp_path):
        """THE ORACLE for CIU-252 cause 2: the mode's own service is in the
        fragment. Labelling the base only left it unlabelled, so
        `_owner_verdict` refused it and `ciu down` could not stop the
        container `ciu up --mode` had just started."""
        import yaml

        path = engine.write_ownership_overlay(
            tmp_path, BASE_COMPOSE, self.LABELS, merged_compose_texts=[MODE_COMPOSE]
        )
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert doc["services"]["installer"]["labels"] == self._entries()
        assert doc["services"]["demo"]["labels"] == self._entries()
        assert doc["volumes"]["mode-data"]["labels"] == self._entries()
        assert doc["networks"]["mode-net"]["labels"] == self._entries()
        assert "workspace" not in doc["networks"]

    def test_a_non_mapping_mode_document_is_skipped(self, tmp_path):
        """A mode overlay that is not a Compose mapping cannot contribute
        services; the base set is still labelled and nothing crashes."""
        import yaml

        path = engine.write_ownership_overlay(
            tmp_path, BASE_COMPOSE, self.LABELS,
            merged_compose_texts=["- a\n- b\n"],
        )
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert set(doc["services"]) == {"demo"}

    @pytest.mark.ciu_test_repo_reader
    def test_profile_mode_up_labels_the_mode_service_end_to_end(
        self, tmp_path, monkeypatch, shared_test_repo_read_lock
    ):
        """The wiring: `ciu up --mode init` writes a fragment that carries the
        mode's OWN service, and that label is what makes the container
        removable by its own checkout — while a FOREIGN instance is still
        refused (the negative pin)."""
        import yaml

        monkeypatch.setenv("CIU_SECRET_LICENSE", "demo")
        repo = _build_repo(tmp_path, monkeypatch)
        _declare_modes(repo)
        stack = _stack_with_mode_templates(repo)
        facts = read_generated_facts(repo)
        _record(repo, instance_id=facts["instance_id"], network=facts["network"])

        assert _deploy(monkeypatch, repo, None, mode="init") == 0

        base = (stack / "ciu.compose.yml").read_text(encoding="utf-8")
        assert "installer" not in base, "the mode service must not be in the base"
        fragment = yaml.safe_load(
            (stack / MACHINE_DIR / engine.OWNERSHIP_OVERLAY_NAME).read_text(
                encoding="utf-8"
            )
        )
        services = set(fragment["services"])
        assert "installer" in services, "the mode's own service is unlabelled"
        assert "app" in services

        owner = deploy._clean_owner(repo)
        entries = fragment["services"]["installer"]["labels"]
        labelled = dict(entry.split("=", 1) for entry in entries)
        assert deploy._owner_verdict(
            owner,
            labelled[engine.OWNERSHIP_LABEL_INSTANCE],
            labelled[engine.OWNERSHIP_LABEL_REPO_ROOT],
        ) is None
        assert deploy._owner_verdict(
            owner, "another-instance", labelled[engine.OWNERSHIP_LABEL_REPO_ROOT]
        ) == "owned by another instance (another-instance)"


# ===========================================================================
# CIU-163 / CIU-222 — a root with no Git identity
# ===========================================================================


class TestTheNonGitRoot:
    def test_a_gitless_root_verifies_its_runtime_without_a_family_lock(
        self, tmp_path
    ):
        """CIU-222's measured failure, at its exact site: `ciu env generate`
        reached `verify_own_runtime_network` and died in `_allocation_lock`
        with `[S16.3] git rev-parse --git-common-dir failed`. A non-Git root
        has no family to lock against, so it takes no lock and — having no
        record either — is not a managed checkout."""
        root = tmp_path / "standalone"
        _marker(root)
        _facts(root)
        assert not (root / ".git").exists()

        assert worktree._git_family_absent(root) is True
        assert worktree.verify_own_runtime_network(
            root, expected_instance_id=INSTANCE_ID, expected_network=NETWORK,
        ) is None

    def test_a_repository_without_a_commit_has_no_managed_record(self, tmp_path):
        """A bare `git init` is a readable repository with no commit. Before
        this fix the failure merely MOVED from `git-common-dir` to
        `rev-parse HEAD`; both are now "no identity", not "unreadable"."""
        root = tmp_path / "fresh"
        root.mkdir()
        for argv in (["init", "-b", "main"],):
            done = _git(argv, root)
            assert done.returncode == 0, done.stderr
        _marker(root)
        _facts(root)

        assert worktree.repository_without_commit(root) is True
        assert worktree._git_family_absent(root) is False
        assert worktree.verify_own_runtime_network(
            root, expected_instance_id=INSTANCE_ID, expected_network=NETWORK,
        ) is None

    def test_a_real_repository_still_takes_the_family_lock(self, tmp_path):
        """The control the degradation must not swallow: a real repository
        with a commit is a family, so the allocation lock is still taken in
        its Git common dir."""
        repo = _git_repo(tmp_path / "family")
        _marker(repo)
        _facts(repo)

        assert worktree._git_family_absent(repo) is False
        assert worktree.verify_own_runtime_network(
            repo, expected_instance_id=INSTANCE_ID, expected_network=NETWORK,
        ) is None
        lock = worktree._git_common_dir(repo) / worktree._ALLOCATION_LOCK_NAME
        assert lock.is_file(), "a Git family must still take the allocation lock"

    def test_an_unreadable_repository_is_never_reported_as_unmanaged(
        self, tmp_path
    ):
        """`iso` vs emptiness: a repository whose `.git` is broken must refuse
        loudly, not degrade to "no recorded checkout".

        The refusal is the FAMILY's: `_git_family_absent` does not read a failed
        git call as an absent family, so the allocation lock is still taken and
        `_git_common_dir` raises its own `[S16.3]` — it fires BEFORE any record
        lookup, which is the loudest form of "this is not an unmanaged root"."""
        root = tmp_path / "broken"
        root.mkdir()
        (root / ".git").write_text("gitdir: /nonexistent/nope\n", encoding="utf-8")
        _marker(root)
        _facts(root)

        assert worktree.repository_without_commit(root) is False
        assert worktree._git_family_absent(root) is False
        with pytest.raises(
            worktree.WorktreeError, match=r"\[S16\.3\].*git-common-dir"
        ):
            worktree.verify_own_runtime_network(
                root, expected_instance_id=INSTANCE_ID, expected_network=NETWORK,
            )

    def test_an_unreadable_repository_keeps_its_family_policy_loud(self, tmp_path):
        """The same distinction one level up: a broken repository must not
        silently drop a configured cap."""
        root = tmp_path / "broken-policy"
        root.mkdir()
        (root / ".git").write_text("gitdir: /nonexistent/nope\n", encoding="utf-8")
        _marker(root)

        with pytest.raises(worktree.WorktreeError, match=r"\[S16\.3\]"):
            worktree.resolve_worktree_cap(root)

    def test_repository_without_commit_is_false_without_git(self, tmp_path, monkeypatch):
        """No Git executable is "cannot tell", never "no commit"."""
        root = tmp_path / "nogit"

        def boom(*_args, **_kwargs):
            raise OSError("git is not runnable here")

        monkeypatch.setattr(worktree.procutil, "run_cmd", boom)
        assert worktree.repository_without_commit(root) is False

    def test_env_generate_tolerates_a_repository_without_a_commit(
        self, tmp_path, monkeypatch
    ):
        """CIU-163's acceptance, at the S2.8 site: `git rev-parse HEAD` fails
        on a fresh `git init`, and path-only identity derivation is
        deterministic in that state."""
        from ciu import workspace_env

        root = tmp_path / "repo"
        root.mkdir()
        done = _git(["init", "-b", "main"], root)
        assert done.returncode == 0, done.stderr
        _marker(root)
        monkeypatch.setattr(workspace_env, "_detect_docker_gid", lambda: "999")
        assert worktree.repository_without_commit(root) is True
        assert workspace_env.generate_ciu_env(root) is not None

    def test_env_generate_still_refuses_an_unreadable_repository(
        self, tmp_path, monkeypatch
    ):
        """The S2.8 refusal survives where it belongs: a repository that
        exists but cannot be read is NOT the absent-commit shape."""
        from ciu import workspace_env

        root = tmp_path / "broken-identity"
        root.mkdir()
        (root / ".git").write_text("gitdir: /nonexistent/nope\n", encoding="utf-8")
        _marker(root)
        monkeypatch.setattr(workspace_env, "_detect_docker_gid", lambda: "999")

        with pytest.raises(workspace_env.WorkspaceEnvError, match=r"\[S2\.8\]"):
            workspace_env.generate_ciu_env(root)


# ===========================================================================
# CIU-167 — an absent primary CIU root is no policy (operator 2026-12-17)
# ===========================================================================


class TestAbsentPrimaryCiuRootIsNoPolicy:
    def _linked_family(self, tmp_path: Path) -> Path:
        """A linked worktree whose CIU root exists ONLY there (CIU-167)."""
        primary = _git_repo(tmp_path / "primary")
        linked = tmp_path / "linked"
        done = _git(["worktree", "add", "-b", "feature", str(linked)], primary)
        assert done.returncode == 0, done.stderr
        ciu_root = linked / "sub"
        _marker(ciu_root)
        (ciu_root / GLOBAL_CONFIG_DEFAULTS).write_text(
            "[deploy]\nproject_name = \"demo\"\nenvironment_tag = \"dev\"\n"
            "\n[ciu.worktree]\nmax_concurrent_instances = 2\n",
            encoding="utf-8",
        )
        assert not (primary / "sub").exists()
        return ciu_root

    def test_no_cap_no_lock_and_no_lease_for_an_absent_primary_root(
        self, tmp_path, monkeypatch
    ):
        """The measured failure: `ciu up` rendered everything and then died at
        `[S16.3] derived primary CIU root ... does not exist`, with no policy
        configured anywhere. An absent primary root is "no policy"."""
        monkeypatch.delenv("CIU_MAX_CONCURRENT_WORKTREES", raising=False)
        ciu_root = self._linked_family(tmp_path)

        assert worktree.resolve_worktree_cap(ciu_root) is None
        assert worktree.resolve_worktree_lease_ttl(ciu_root) is None
        assert worktree._primary_worktree_table(ciu_root) is None
        with worktree.worktree_budget_slot(ciu_root, None, NETWORK, Path("app")):
            pass

    def test_the_configured_cap_is_still_read_and_refuses_loudly(
        self, tmp_path, monkeypatch
    ):
        """The NEGATIVE witness: the cap is not silently dropped. An ambient
        `CIU_MAX_CONCURRENT_WORKTREES` is honoured, and the slot refuses
        loudly because it cannot enumerate a family for it."""
        monkeypatch.setenv("CIU_MAX_CONCURRENT_WORKTREES", "2")
        gitless = tmp_path / "gitless"
        _marker(gitless)
        _facts(gitless)

        assert worktree.resolve_worktree_cap(gitless) == 2
        with pytest.raises(worktree.WorktreeError, match=r"\[S16\.3\]"):
            with worktree.worktree_budget_slot(
                gitless, 2, NETWORK, Path("applications/demo")
            ):
                pass

    def test_primary_ciu_root_itself_stays_a_loud_refusal(self, tmp_path):
        """The absent primary root is absorbed ONLY by the policy reader. Any
        caller that asked for THE root still gets the [S16.3] refusal."""
        ciu_root = self._linked_family(tmp_path)
        with pytest.raises(worktree.WorktreeError, match=r"\[S16\.3\].*does not exist"):
            worktree.primary_ciu_root(ciu_root)
