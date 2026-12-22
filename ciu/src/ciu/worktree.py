"""S16 — per-worktree stack instances (`ciu worktree create|rm|list`).

WHY THIS IS CIU'S JOB
--------------------
A git worktree of a CIU repo is already a distinct CIU instance: ``INSTANCE_ID``
is a six-character lower-case base-36 identity of the canonical PHYSICAL repo
path (S2), so a second checkout gets its own network, container prefix and
volumes automatically. Everything needed to stand
one up is therefore already CIU's data — instance identity, network naming,
profile narrowing (S7.5), the render-input layer. What was missing was a verb
that COMPOSES them, so consumers wrote it out as prose instead: a five-step
recipe (``git worktree add`` → ``ciu env generate`` → hand-append
``CIU_SERVICES_PROFILE`` → render → up) that each operator retyped and could get
subtly wrong.

It passes the placement test in ``docs/DESIGN-NOTES.md`` D7 — *would a project
using only CIU still get value from this?* — because isolated instances are what
any CIU consumer wants from a second checkout, with no other tool involved.

THE ORDER IN `rm` IS THE POINT
------------------------------
``ciu clean`` FIRST, ``git worktree remove`` SECOND.

``ciu down`` stops containers but PRESERVES volumes, so it leaves ``vol-*`` bind
dirs behind — and Postgres, Redis and friends chown those to their own uid, so a
subsequent ``rm -rf`` of the worktree fails with ``Permission denied`` and
strands them on disk. ``ciu clean`` routes removal through a privileged helper
(``engine.privileged_rmtree``) for exactly this reason.

Doing it in the other order is worse than slow, it is unrecoverable-by-CIU:
once the checkout is gone, so is the rendered config that told CIU what to
remove, and the leftovers can only be cleared by hand with a root helper
container. This module refuses to remove a checkout it has not cleaned.
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any

from . import config_model
from . import procutil
from .config_constants import GLOBAL_CONFIG_DEFAULTS, GLOBAL_CONFIG_INSTANCE_OVERRIDES
from .paths import to_physical_path
# CIU-85: the identity half of `_CIU_IDENTITY_ENV_KEYS` (below) is DERIVED
# from this, the same canonical fact->env-name table `workspace_env.py`'s
# own `LEGACY_IDENTITY_ENV_KEYS` derives from, rather than hand-maintained
# as a second, independently-drifting list. `workspace_env.py` never
# imports `worktree.py` (verified — no cycle), so this is a safe top-level
# import, unlike the rest of this module's `workspace_env` uses, which stay
# local/deferred by established convention.
from .workspace_env import DOCKER_GID_OPTIONAL_ENV, GENERATED_FACT_ENV_KEYS, NETWORK_OWNER_LABEL

DEFAULT_WORKTREE_DIR = ".worktrees"
WORKTREE_INSTANCE_RECORD = "ciu.worktree-instance.json"
# S16.9 (CIU-25 substrate): v2 is the lease-only mutation target for legacy
# records. CIU-135's v3 adds durable initial-overlay intent; v4 adds the
# one-time pending marker and create/adopt origin; v5 adds checkout-reset
# recovery state and the identity of a verified runtime network. Ready v1-v4
# records remain readable, while incomplete records without enough recovery
# evidence are refused.
WORKTREE_INSTANCE_SCHEMA_VERSION = 2
WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION = 3
WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION = 4
WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION = 5
WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION = 6
WORKTREE_INSTANCE_BASE_SCHEMA_VERSION = 1
WORKTREE_INSTANCE_SCHEMA_VERSIONS = frozenset({1, 2, 3, 4, 5, 6})
_NETWORK_OWNER_LABEL = NETWORK_OWNER_LABEL
_NETWORK_ID_RE = re.compile(r"^[0-9a-f]{64}$")
_CIU_WORKTREE_RECORD_METADATA = "ciu_worktree_record"
_CIU_WORKTREE_REMOVAL_METADATA = "ciu_worktree_removal"
_CIU_CHECKOUT_RESET_PHASE_METADATA = "ciu_checkout_reset_phase"
_CIU_CHECKOUT_RESET_PHASES = frozenset({"not-started", "started", "complete"})


def _shared_worktree():
    """Load the canonical internal workspace library in source/wheel mode."""
    try:
        import worktree
        return worktree
    except ModuleNotFoundError:
        import sys
        library_src = Path(__file__).resolve().parents[3] / "libraries" / "worktree" / "src"
        if not library_src.is_dir():
            raise
        sys.path.insert(0, str(library_src))
        import worktree
        return worktree


def _shared_record_for_checkout(path: Path):
    """Return the neutral record owning *path*, if this is a new allocation.

    CIU's root/runtime record remains product-owned, but the shared record is
    the authoritative lifecycle and lease record.  The lookup is deliberately
    by the Git-family context and exact checkout path; it never guesses from a
    logical name or from an ambient root.
    """
    shared = _shared_worktree()
    try:
        top, common, _branch, _head = shared.discover_git_context(Path(path))
    except shared.WorkspaceError as exc:
        # A legacy/unit-test CIU record may exist in a real non-Git directory.
        # Return None only when the filesystem positively shows there is no Git
        # metadata in this path's ancestry and no external Git dir was supplied.
        # A broken .git file, inaccessible repository, or failed Git executable
        # is indeterminate and must not make a managed checkout look unmanaged.
        if exc.category == "git-error" and (
            not _path_may_have_git_context(path) or repository_without_commit(path)
        ):
            return None
        raise WorktreeError(
            f"[S16] cannot determine Git-family ownership for {Path(path)}: {exc}"
        ) from exc
    return shared.find_workspace(common, top.resolve())


def _path_may_have_git_context(path: Path) -> bool:
    """Return true when Git metadata or an external Git selector may exist."""
    import os

    if any(os.environ.get(key) for key in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"
    )):
        return True
    candidate = Path(path)
    try:
        candidate = candidate.resolve(strict=True)
        if not candidate.is_dir():
            candidate = candidate.parent
        current = candidate
        while True:
            try:
                (current / ".git").lstat()
                return True
            except FileNotFoundError:
                pass
            except OSError:
                # An unreadable marker is evidence of an indeterminate Git
                # checkout, not proof that the directory is unmanaged.
                return True
            parent = current.parent
            if parent == current:
                return False
            current = parent
    except OSError:
        return True


def repository_without_commit(path: Path) -> bool:
    """True when Git finds a repository here but *HEAD* does not resolve.

    A fresh ``git init`` is a perfectly readable repository with zero commits
    (CIU-163/CIU-222): ``git rev-parse HEAD`` fails while every repository
    fact CIU needs — git dir, common dir, toplevel — answers. That is an
    ABSENT commit, not an unreadable repository, and the path-only identity
    derivation of `ciu env generate` is deterministic in it. Sandbox refs and
    grafts do not change the answer: without ``HEAD`` there is no commit
    identity to record either way.
    """
    try:
        head = procutil.run_cmd(
            ["git", "-C", str(path), "rev-parse", "--verify", "--quiet", "HEAD"],
        )
        git_dir = procutil.run_cmd(
            ["git", "-C", str(path), "rev-parse", "--git-dir"],
        )
    except OSError:
        return False
    return (
        head.returncode != 0
        and git_dir.returncode == 0
        and bool(git_dir.stdout.strip())
    )


def _git_family_absent(repo_root: Path) -> bool:
    """True only when the filesystem POSITIVELY shows no Git family here.

    CIU-163/CIU-222: a standalone CIU root that is not a repository has no
    sibling checkout to coordinate with, so the S16 steps that need a Git
    common directory (the family allocation lock, the budget slot, the
    managed-checkout record) are skipped for it. Every INDETERMINATE case —
    Git metadata somewhere up the ancestry, an external ``GIT_DIR`` selector,
    an unreadable ``.git``, a failing git executable — stays a loud error:
    that is the same distinction :func:`_shared_record_for_checkout` already
    makes, and folding "cannot tell" into "there is none" is how a managed
    checkout silently loses its lock.
    """
    try:
        _git_common_dir(repo_root)
    except WorktreeError:
        return not _path_may_have_git_context(repo_root)
    return False


def is_linked_git_worktree(repo_root: Path) -> bool:
    """True when *repo_root* is inside a linked git worktree (git-dir != common-dir)."""
    def rev(flag: str) -> str:
        # procutil always captures text; "" (not None) is the only "unknown" value,
        # which the truthiness test below treats uniformly (CIU-201).
        try:
            done = procutil.run_cmd(
                ["git", "-C", str(repo_root), "rev-parse", "--path-format=absolute", flag],
            )
        except OSError:
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    git_dir, common = rev("--git-dir"), rev("--git-common-dir")
    return bool(git_dir and common and os.path.realpath(git_dir) != os.path.realpath(common))


def require_git_answers(repo_root: Path) -> None:
    """CIU-215: refuse when git cannot say whether *repo_root* is linked.

    :func:`is_linked_git_worktree` answers ``False`` for "unknown" as well as
    for "primary"; an opted-in stack must not silently lose its mount because
    git is missing, too old for ``--path-format``, or refuses the directory
    (dubious ownership). Only a clean answer passes.
    """
    argv = ["git", "-C", str(repo_root), "rev-parse", "--path-format=absolute",
            "--git-dir", "--git-common-dir"]
    try:
        done = procutil.run_cmd(argv)
    except OSError as exc:
        raise WorktreeError(
            f"[CIU-215] cannot tell whether {repo_root} is a linked git worktree: "
            f"git is not runnable ({exc}); [linked_worktree] needs a git answer"
        ) from exc
    if done.returncode != 0 or len(done.stdout.split()) < 2:
        detail = (done.stderr.strip().splitlines() or ["no output"])[-1]
        raise WorktreeError(
            f"[CIU-215] cannot tell whether {repo_root} is a linked git worktree: "
            f"git rev-parse failed ({detail}); [linked_worktree] needs a git answer"
        )


@dataclass(frozen=True)
class GitMountPlan:
    """CIU-215: where a linked checkout's git metadata lives (logical paths).

    Every path is in THIS process's namespace and is exactly what the
    checkout's gitfile names; :meth:`physical` translates one of them into the
    daemon's namespace for a bind source (never ``stat`` the result locally).
    """

    repo_root: Path
    top: Path
    gitfile: Path
    admin: Path
    common: Path

    def physical(self, path: Path) -> Path:
        return _physical_workspace_target(self.repo_root, path)


def _read_git_pointer(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise WorktreeError(f"[CIU-215] cannot read {what} {path}: {exc}") from exc


def git_common_dir_mount(repo_root: Path) -> GitMountPlan:
    """Derive a linked checkout's common dir from its gitfile (CIU-215, S16.4.9).

    The target is read from ``<git top>/.git`` (``gitdir: <admin>``) and
    ``<admin>/commondir`` and joined lexically (no ``resolve``); a relative
    gitfile is joined against the checkout's logical path. It is then
    cross-checked against ``git rev-parse --git-common-dir``; a disagreement
    refuses with both paths named. The git top comes from the shared library
    because a CIU root can sit below it.
    """
    shared = _shared_worktree()
    try:
        top, _common = shared.discover_git_root(Path(repo_root))
    except shared.WorkspaceError as exc:
        raise WorktreeError(
            f"[CIU-215] cannot determine the git checkout of {repo_root}: {exc}"
        ) from exc
    gitfile = top / ".git"
    text = _read_git_pointer(gitfile, "gitfile")
    match = re.fullmatch(r"gitdir:\s*(.+)", text)
    if match is None:
        raise WorktreeError(
            f"[CIU-215] {gitfile} is not a linked-worktree gitfile "
            "('gitdir: <path>'); the git common-dir mount is for a linked worktree"
        )
    admin = Path(os.path.normpath(top / match.group(1).strip()))
    commondir = _read_git_pointer(admin / "commondir", "commondir file")
    common = Path(os.path.normpath(admin / commondir))
    done = procutil.run_cmd(
        ["git", "-C", str(top), "rev-parse", "--path-format=absolute", "--git-common-dir"]
    )
    reported = done.stdout.strip() if done.returncode == 0 else ""
    if not reported or os.path.realpath(common) != os.path.realpath(reported):
        raise WorktreeError(
            f"[CIU-215] the gitfile {gitfile} names the common dir {common}, but "
            f"git reports {reported or '(no answer)'}; refusing to mount a git "
            "directory the two sources disagree on"
        )
    return GitMountPlan(
        repo_root=Path(repo_root), top=top, gitfile=gitfile, admin=admin, common=common
    )


def _physical_workspace_target(repo_root: Path, target: Path) -> Path:
    """Translate one logical checkout path into the daemon's path namespace."""

    shared = _shared_worktree()
    from .workspace_env import _detect_physical_repo_root

    primary = primary_worktree_root(repo_root).resolve()
    physical_primary = _detect_physical_repo_root(primary)
    return shared.physical_path(
        target, logical_root=primary, physical_root=physical_primary
    )


def _ensure_shared_record(
    repo_root: Path,
    record: "WorktreeInstanceRecord",
) -> object | None:
    """Adopt a pre-library CIU record into the neutral lifecycle once.

    CIU's root record remains the compatibility-facing product record, but a
    checkout must also have the neutral record before a lifecycle operation can
    claim that the shared library owns it.  Older CIU records are migrated on
    the first ensure/remove-adjacent operation; the checkout is never reset or
    otherwise changed by this bridge.
    """

    shared = _shared_worktree()
    existing = _shared_record_for_checkout(record.git_worktree_path)
    if existing is not None:
        return existing
    try:
        return shared.adopt_workspace(
            primary_worktree_root(repo_root),
            record.git_worktree_path,
            purpose="ciu",
            physical_target=_physical_workspace_target(
                repo_root, record.git_worktree_path
            ),
            labels={"ciu.logical_name": record.logical_name},
            metadata={
                "ciu_root_offset": str(record.ciu_root_offset),
                "legacy_record": True,
            },
        )
    except shared.WorkspaceError as exc:
        raise WorktreeError(
            f"[S16] could not adopt CIU checkout into shared workspace lifecycle: {exc}"
        ) from exc


def _shared_record_for_logical_name(
    repo_root: Path, logical_name: str
) -> object | None:
    """Find a CIU-owned shared record when its per-root record is missing."""
    shared = _shared_worktree()
    try:
        _top, common, _branch, _head = shared.discover_git_context(repo_root)
        records = shared.list_workspaces(common)
    except shared.WorkspaceError as exc:
        raise WorktreeError(
            f"[S16] cannot inspect shared worktree records while recovering "
            f"{logical_name!r}: {exc}"
        ) from exc
    matches = [
        record for record in records
        if record.purpose == "ciu"
        and record.labels.get("ciu.logical_name") == logical_name
    ]
    if len(matches) > 1:
        raise WorktreeError(
            f"[S16] multiple shared CIU workspaces claim logical identity "
            f"{logical_name!r}; refusing ambiguous recovery"
        )
    return matches[0] if matches else None


def _restore_missing_instance_record(
    repo_root: Path, logical_name: str
) -> WorktreeInstanceRecord | None:
    """Restore a lost CIU record only from its durable shared snapshot.

    CIU allocation spans two records: the neutral workspace record and this
    adapter record. The shared record carries the exact CIU allocation intent
    so an interruption between their writes does not strand an occupied Git
    checkout or lose its requested overlay.
    """
    shared = _shared_worktree()
    shared_record = _shared_record_for_logical_name(repo_root, logical_name)
    if shared_record is None:
        return None
    snapshot = shared_record.metadata.get(_CIU_WORKTREE_RECORD_METADATA)
    if not isinstance(snapshot, dict):
        raise WorktreeError(
            f"[S16] shared CIU workspace {logical_name!r} exists at "
            f"{shared_record.worktree_path}, but it has no durable CIU "
            "record snapshot; refusing to create a second checkout. Inspect "
            "the existing workspace and recover its CIU record first."
        )
    raw_offset = shared_record.metadata.get("ciu_root_offset")
    if not isinstance(raw_offset, str):
        raise WorktreeError(
            f"[S16] shared CIU workspace {logical_name!r} has no valid root offset"
        )
    offset = Path(raw_offset)
    if offset.is_absolute() or ".." in offset.parts:
        raise WorktreeError(
            f"[S16] shared CIU workspace {logical_name!r} has unsafe root offset "
            f"{offset}"
        )
    record_path = shared_record.worktree_path / offset / WORKTREE_INSTANCE_RECORD
    try:
        record = _record_from_dict(snapshot, record_path)
        context = shared.ensure_workspace(shared_record)
    except (WorktreeError, shared.WorkspaceError) as exc:
        raise WorktreeError(
            f"[S16] cannot safely restore CIU record for {logical_name!r}: {exc}"
        ) from exc
    selected_offset = _ciu_root_offset(Path(repo_root))
    if (
        record.logical_name != logical_name
        or record.git_worktree_path.resolve() != shared_record.worktree_path.resolve()
        or record.git_worktree_path.resolve() != Path(context.worktree_path).resolve()
        or record.branch != shared_record.branch
        or record.ciu_root_offset != offset
        or record.ciu_root_offset != selected_offset
        or record.base_ref != shared_record.base_commit
        or shared_record.labels.get("ciu.logical_name") != logical_name
    ):
        raise WorktreeError(
            f"[S16] shared CIU workspace {logical_name!r} disagrees with its "
            "saved CIU allocation snapshot; refusing recovery"
        )
    if record.adopted is not True and record.fork_point_sha is None:
        reset_phase = shared_record.metadata.get(
            _CIU_CHECKOUT_RESET_PHASE_METADATA
        )
        if reset_phase != "not-started" or record.checkout_reset_pending is not True:
            raise WorktreeError(
                f"[S16] cannot restore incomplete allocation {logical_name!r}: "
                "its durable shared snapshot says the initial checkout reset "
                f"is {reset_phase!r}, not definitely `not-started`. Inspect the "
                "checkout and choose an operator-directed recovery."
            )
    if record.state == "ready":
        # The shared record owns the current lease mirror. Initial overlay
        # payload is cleared in the ready snapshot, so recovery cannot replay
        # it over a later operator edit or deletion.
        record = replace(record, lease=shared_record.lease)
    _write_instance_record(record)
    return record


def _sync_shared_lease(ciu_root: Path, lease) -> None:
    """Mirror the CIU adapter lease into the neutral ownership record."""
    try:
        shared = _shared_worktree()
        record = _shared_record_for_checkout(ciu_root)
        if record is not None:
            # Lease and root-entry updates share one neutral record. Re-read
            # inside the Git-family lock so this mirror cannot overwrite a
            # concurrent root-entry update with the stale copy above.
            with shared.workspace_lock(record.git_common_dir):
                current = shared.read_record(record.record_path)
                shared.write_record(replace(current, lease=lease))
    except Exception as exc:
        raise WorktreeError(
            f"[S16.9] could not update shared workspace lease for {ciu_root}: {exc}"
        ) from exc
#: CIU-106: the only shape `fork_point_sha` may take when present.
_FULL_SHA_RE = re.compile(r"[0-9a-f]{40}")
WORKTREE_LEASE_MODES = frozenset({"held", "perpetual"})
WORKTREE_LEASE_KEYS = frozenset(
    {"holder", "acquired_at_utc", "renewed_at_utc", "expires_at_utc", "mode"}
)
WORKTREE_LIFECYCLE_STATES = frozenset(
    {"allocating", "ready", "recovery-required"}
)
WORKTREE_RECOVERY_STATUSES = frozenset(
    {
        "checkout-incomplete", "env-generation-failed", "runtime-collision",
        "runtime-verification-failed",
    }
)
_ALLOCATION_LOCK_NAME = "ciu-worktree-allocation.lock"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# Generic lifecycle failures come from the neutral library.  CIU adds product
# context to their messages but must not maintain a second exception taxonomy.
WorktreeError = _shared_worktree().WorkspaceError


class WorktreeRemovalError(WorktreeError):
    """A failed removal with its stable per-phase report attached."""

    def __init__(self, message: str, phase_report: dict[str, Any]) -> None:
        super().__init__(message, category="cleanup-refusal")
        self.phase_report = phase_report


class RuntimeNetworkVerificationError(WorktreeError):
    """CIU could not establish runtime identity/network uniqueness."""


class RuntimeNetworkOwnershipError(RuntimeNetworkVerificationError):
    """A present network or identity is proven to belong to another instance."""


class RuntimeNetworkOwnershipUnprovenError(RuntimeNetworkVerificationError):
    """A present network has no evidence proving that this instance owns it."""


class RuntimeNetworkProbeError(RuntimeNetworkVerificationError):
    """Docker could not determine whether the named runtime network exists."""


@dataclass(frozen=True)
class WorktreeInfo:
    """CIU display record adapted from the neutral Git inventory."""

    path: Path
    branch: str
    head: str
    is_primary: bool


# Lease parsing and validation are supplied by the neutral library.  The alias
# preserves CIU's serialized record spelling and lets existing adapter code
# remain product-focused.
WorktreeLease = _shared_worktree().Lease


@dataclass(frozen=True)
class WorktreeInstanceRecord:
    """Durable identity for one CIU-managed linked worktree (schema v1-v5).

    The record deliberately contains no current Git revision (derived during
    inspection) and no secret-bearing values.  It is written at the target
    CIU root, which can be below the Git worktree root in a monorepo.

    ``schema_version`` is 1 for legacy records, 2 for lease-aware records, 3
    for records that checkpoint the initial overlay intent, 4 for records
    that track pending first-allocation recovery and whether the target was
    adopted, and 5 for records that track reset uncertainty and a verified
    runtime-network object id, and 6 for records that also carry
    ``base_branch_ref`` (the moving local branch the frozen ``base_ref`` was
    taken from, or null). A legacy record read from disk is never upgraded by
    inspection.
    """

    logical_name: str
    display_name: str
    branch: str
    git_worktree_path: Path
    ciu_root_offset: Path
    created_at_utc: str
    #: New create records store the resolved full commit SHA here so validation,
    #: workspace creation, and the first reset cannot resolve a moving ref
    #: differently. Historical records may retain a symbolic name.
    base_ref: str
    state: str
    instance_id: str | None = None
    network: str | None = None
    recovery_status: str | None = None
    lease: WorktreeLease | None = None
    schema_version: int = WORKTREE_INSTANCE_BASE_SCHEMA_VERSION
    #: CIU-106 — the commit ``base_ref`` POINTED AT when this worktree was
    #: created, captured once and never updated. ``base_ref`` alone cannot
    #: answer "what did this tree fork from?", because the branch it names
    #: keeps moving: once that branch has ABSORBED this worktree's work (a
    #: ``--no-ff`` merge, or a fast-forward), ``merge-base(base_ref, HEAD)``
    #: stops being the fork point and becomes this tree's own pre-merge tip.
    #: In the fast-forward case NO local signal separates those two states,
    #: which is why the fork commit has to be written down rather than
    #: derived. A consumer compares it against a freshly computed
    #: ``merge-base``: equal means the record still describes this tree,
    #: anything else means it is spent.
    #:
    #: ``None`` is a legitimate, permanent value, not a migration gap:
    #: ``adopt()`` has no meaningful fork commit to record, and every record
    #: written before this field existed simply lacks it. Consumers must
    #: FAIL CLOSED on absence — treat it as "cannot vouch for this record"
    #: — never as "no constraint".
    fork_point_sha: str | None = None
    #: CIU-135 — the exact rendered instance-overlay payload requested when
    #: this lifecycle allocation began.  ``None`` is a known request for no
    #: CIU-generated overlay only when ``overlay_intent_known`` is true;
    #: older records lack both fields and cannot be safely resumed if the
    #: allocation is incomplete.
    initial_overlay: str | None = None
    overlay_intent_known: bool = False
    #: True only until the first allocation reaches ready. This durable bit
    #: prevents a later interrupted repair of an already-ready worktree from
    #: treating the original overlay as unfinished setup and replaying it over
    #: operator-owned edits or deletion.
    initial_overlay_pending: bool = False
    #: True when explicitly adopted, false when newly created, and None when
    #: a pre-v4 ready record did not retain its origin. Adoption may reuse an
    #: existing network; ordinary creation recovery may not claim a new one.
    adopted: bool | None = None
    #: True while the initial Git reset may have run but its resulting commit
    #: has not been checkpointed. ensure never repeats that destructive reset.
    checkout_reset_pending: bool | None = None
    #: Docker's immutable network object id, recorded after ownership is
    #: verified. A missing id is allowed for gate runs where Docker is absent.
    network_id: str | None = None
    #: Schema v6 — the canonical LOCAL branch name (no ``refs/heads/``) that
    #: ``base_ref`` was frozen from, or ``None`` (adopted checkout, tag, raw
    #: commit, remote-tracking ref, ``HEAD``, or a branch that did not point at
    #: the frozen commit). Computed once at allocation, never inferred from
    #: the SHA and never recomputed. Only serialized from schema 6.
    base_branch_ref: str | None = None

    @property
    def ciu_root(self) -> Path:
        return self.git_worktree_path / self.ciu_root_offset

    @property
    def record_path(self) -> Path:
        return self.ciu_root / WORKTREE_INSTANCE_RECORD

    def to_dict(self) -> dict[str, Any]:
        if self.schema_version < WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION and (
            self.overlay_intent_known or self.initial_overlay is not None
        ):
            raise ValueError(
                "initial overlay intent requires worktree record schema version 3"
            )
        if self.schema_version >= WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION:
            if self.initial_overlay is not None and not self.overlay_intent_known:
                raise ValueError(
                    "unknown initial overlay intent cannot carry a payload"
                )
        if self.schema_version < WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION and (
            self.initial_overlay_pending
        ):
            raise ValueError(
                "initial overlay pending marker requires worktree record schema version 4"
            )
        if self.schema_version >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION:
            if not isinstance(self.initial_overlay_pending, bool):
                raise ValueError("initial overlay pending marker must be boolean")
            if self.adopted is not None and not isinstance(self.adopted, bool):
                raise ValueError("worktree adopted marker must be boolean or null")
            if self.initial_overlay_pending and not self.overlay_intent_known:
                raise ValueError(
                    "pending initial overlay recovery requires known intent"
                )
            if self.initial_overlay_pending and self.adopted is None:
                raise ValueError(
                    "pending initial overlay recovery requires known allocation origin"
                )
            if self.initial_overlay_pending and self.state == "ready":
                raise ValueError(
                    "a ready worktree record cannot have pending overlay recovery"
                )
        if self.schema_version < WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION and (
            self.checkout_reset_pending is not None or self.network_id is not None
        ):
            raise ValueError(
                "checkout-reset and network-id fields require worktree record "
                "schema version 5"
            )
        if self.schema_version >= WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION:
            if not isinstance(self.checkout_reset_pending, bool):
                raise ValueError("checkout reset pending marker must be boolean")
            if self.network_id is not None and not _NETWORK_ID_RE.fullmatch(
                self.network_id if isinstance(self.network_id, str) else ""
            ):
                raise ValueError("runtime network id must be a full 64-hex Docker id or null")
            if self.network_id is not None and self.network is None:
                raise ValueError("runtime network id requires a runtime network name")
            if self.checkout_reset_pending and (
                self.adopted is not False
                or self.state == "ready"
                or self.fork_point_sha is not None
            ):
                raise ValueError(
                    "a pending checkout reset requires a created allocation with "
                    "no ready state or saved fork point"
                )
        if self.schema_version < WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION:
            if self.base_branch_ref is not None:
                raise ValueError(
                    "base_branch_ref requires worktree record schema version 6"
                )
        elif not _valid_base_branch_ref(self.base_branch_ref):
            raise ValueError("base_branch_ref must be a clean branch name or null")
        doc: dict[str, Any] = {
            "schema_version": self.schema_version,
            "logical_name": self.logical_name,
            "display_name": self.display_name,
            "branch": self.branch,
            "git_worktree_path": str(self.git_worktree_path),
            "ciu_root_offset": str(self.ciu_root_offset),
            "created_at_utc": self.created_at_utc,
            "base_ref": self.base_ref,
            "state": self.state,
            "runtime": {
                "instance_id": self.instance_id,
                "network": self.network,
            },
            "recovery_status": self.recovery_status,
        }
        # A v1 record serializes EXACTLY as it always did — no `lease` key at
        # all. Only an explicit lease operation upgrades a legacy record.
        if self.schema_version >= 2:
            doc["lease"] = self.lease.to_dict() if self.lease is not None else None
        # CIU-106: emitted ONLY when there is one, for the same reason `lease`
        # is emitted only from v2 — a record that has nothing to say about its
        # fork point stays byte-identical to what this version always wrote,
        # so `adopt`'s output and every pre-CIU-106 record share one shape
        # instead of sprouting an explicit `null` that readers would have to
        # tell apart from absence. No schema_version bump: the key is
        # OPTIONAL on read (see `_record_from_dict`), so a record with it and
        # a record without it are both valid v1 (and both valid v2).
        if self.fork_point_sha is not None:
            doc["fork_point_sha"] = self.fork_point_sha
        if self.schema_version >= WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION:
            doc["initial_overlay"] = self.initial_overlay
            doc["overlay_intent_known"] = self.overlay_intent_known
        if self.schema_version >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION:
            doc["initial_overlay_pending"] = self.initial_overlay_pending
            doc["adopted"] = self.adopted
        if self.schema_version >= WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION:
            doc["checkout_reset_pending"] = self.checkout_reset_pending
            doc["network_id"] = self.network_id
        if self.schema_version >= WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION:
            doc["base_branch_ref"] = self.base_branch_ref
        return doc


def _valid_base_branch_ref(value: object) -> bool:
    """True for ``None`` or a plausible canonical short branch name: non-blank,
    no whitespace/control characters, no revision syntax (``~ ^ : ? * [ \\``,
    ``..``, ``@{``), no leading ``-`` and no ``refs/`` prefix."""
    if value is None:
        return True
    return (
        isinstance(value, str)
        and bool(value)
        and not value.startswith(("-", "refs/"))
        and ".." not in value
        and "@{" not in value
        and not any(
            ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch in "~^:?*[\\"
            for ch in value
        )
    )


def _validate_name(value: str, *, label: str) -> str:
    if not _NAME_RE.fullmatch(value):
        raise WorktreeError(
            f"[S16] invalid {label} {value!r}: expected one non-hidden Git-safe "
            "component containing only letters, digits, '.', '_' or '-'"
        )
    return value


def _parse_utc_timestamp(value: Any, *, label: str, path: Path) -> datetime:
    """One ISO-8601 instant that MUST carry an explicit UTC offset (S16.9).

    ``datetime.fromisoformat`` happily returns a NAIVE datetime for
    ``"2026-08-25T12:00:00"``; comparing that against an aware ``now`` raises,
    and "fixing" it by assuming local time would make a lease expire at a
    time nobody wrote down. So offset-less input is refused here, at the
    parse boundary, rather than anywhere a comparison happens.
    """
    if not isinstance(value, str) or not value:
        raise WorktreeError(f"[S16.9] malformed lease {label} in {path}: {value!r}")
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise WorktreeError(
            f"[S16.9] lease {label} in {path} is not an ISO-8601 instant: "
            f"{value!r} ({exc})"
        ) from exc
    if parsed.tzinfo is None:
        raise WorktreeError(
            f"[S16.9] lease {label} in {path} has no UTC offset: {value!r} — "
            "a naive timestamp is refused, never parsed as local time"
        )
    return parsed


def _lease_from_dict(raw: Any, path: Path) -> WorktreeLease:
    if not isinstance(raw, dict) or set(raw) != set(WORKTREE_LEASE_KEYS):
        raise WorktreeError(
            f"[S16.9] malformed lease in {path}: expected an object with keys "
            f"{sorted(WORKTREE_LEASE_KEYS)}"
        )
    holder = raw["holder"]
    if not isinstance(holder, str) or not holder:
        raise WorktreeError(f"[S16.9] malformed lease holder in {path}: {holder!r}")
    mode = raw["mode"]
    if mode not in WORKTREE_LEASE_MODES:
        raise WorktreeError(
            f"[S16.9] unknown lease mode {mode!r} in {path}; closed vocabulary: "
            f"{', '.join(sorted(WORKTREE_LEASE_MODES))}"
        )
    _parse_utc_timestamp(raw["acquired_at_utc"], label="acquired_at_utc", path=path)
    _parse_utc_timestamp(raw["renewed_at_utc"], label="renewed_at_utc", path=path)
    expires = raw["expires_at_utc"]
    if mode == "held":
        if expires is None:
            raise WorktreeError(
                f"[S16.9] lease mode 'held' in {path} requires expires_at_utc; "
                "an unbounded claim must say so explicitly (mode 'perpetual')"
            )
        _parse_utc_timestamp(expires, label="expires_at_utc", path=path)
    elif expires is not None:
        raise WorktreeError(
            f"[S16.9] lease mode 'perpetual' in {path} forbids expires_at_utc, "
            f"got {expires!r} — a perpetual lease can never lapse"
        )
    return WorktreeLease(
        holder=holder, acquired_at_utc=raw["acquired_at_utc"],
        renewed_at_utc=raw["renewed_at_utc"], expires_at_utc=expires, mode=mode,
    )


def _ciu_root_marker_present(root: Path) -> bool:
    """Read the checkout's committed CIU-root fact from the filesystem.

    A CIU-created generic Git worktree has a ready lifecycle record but no CIU
    runtime identity. The distinction is the marker file in the record's own
    CIU-root directory, never an absent identity value by itself.
    """
    marker = Path(root) / GLOBAL_CONFIG_DEFAULTS
    try:
        mode = marker.lstat().st_mode
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise WorktreeError(
            f"[S16] could not determine CIU root status; could not inspect "
            f"CIU root marker {marker}: {exc}"
        ) from exc
    if stat.S_ISLNK(mode):
        try:
            target_mode = marker.stat().st_mode
        except OSError as exc:
            raise WorktreeError(
                f"[S16] could not determine CIU root status; could not inspect "
                f"CIU root marker {marker}: {exc}"
            ) from exc
        if stat.S_ISREG(target_mode):
            return True
    elif stat.S_ISREG(mode):
        return True
    raise WorktreeError(
        f"[S16] CIU root marker {marker} is not a regular file"
    )


def _ciu_root_committed_at_checkout(worktree_path: Path, offset: Path) -> bool:
    """Determine root membership from the sibling's committed tree, not disk.

    A local deletion of the tracked marker cannot turn an unreadable managed
    sibling into a rootless checkout while its generated runtime may remain.
    """
    from .workspace import CiuWorkspaceError, discover_committed_roots

    try:
        git_root = git_toplevel(worktree_path)
        roots = discover_committed_roots(git_root, base="HEAD")
    except (WorktreeError, CiuWorkspaceError) as exc:
        raise WorktreeError(
            f"[S16] could not determine committed CIU-root membership for "
            f"{worktree_path}: {exc}"
        ) from exc
    selected = git_root if offset == Path(".") else git_root / offset
    return selected.resolve() in roots


def _record_from_dict(raw: Any, path: Path) -> WorktreeInstanceRecord:
    if not isinstance(raw, dict):
        raise WorktreeError(f"[S16] {path} must contain one JSON object")
    required = {
        "schema_version", "logical_name", "display_name", "branch",
        "git_worktree_path", "ciu_root_offset", "created_at_utc", "base_ref",
        "state", "runtime", "recovery_status",
    }
    # The key set is SCHEMA-DEPENDENT: v2+ records carry `lease`, v3+ records
    # carry initial-overlay intent, v4 adds its durable pending marker and
    # explicit create/adopt origin, and v5 adds reset phase and network id.
    # Equality checks here deliberately avoid set membership so malformed
    # unhashable JSON values reach the normal schema refusal below instead of
    # leaking TypeError.
    declared_version = raw.get("schema_version")
    if declared_version in (2, 3, 4, 5, 6):
        required = required | {"lease"}
    if declared_version in (
        WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION,
        WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
    ):
        required = required | {"initial_overlay", "overlay_intent_known"}
    if declared_version in (
        WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION,
        WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
    ):
        required = required | {"initial_overlay_pending", "adopted"}
    if declared_version in (
        WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
    ):
        required = required | {"checkout_reset_pending", "network_id"}
    if declared_version == WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION:
        required = required | {"base_branch_ref"}
    # CIU-106: `fork_point_sha` is OPTIONAL in every schema version — present
    # on records `create()` wrote since CIU-106, absent on `adopt()`'s and on
    # every record written before it. Both shapes are valid, which is why
    # this needed no schema_version bump; the strict key-set check below is
    # kept exactly as strict for everything else.
    optional = {"fork_point_sha"}
    if set(raw) - optional != required:
        missing = sorted(required - set(raw))
        unknown = sorted(set(raw) - required - optional)
        raise WorktreeError(
            f"[S16] malformed {path} (schema_version {declared_version!r}): "
            f"missing={missing}, unknown={unknown}"
        )
    if (
        type(declared_version) is not int
        or declared_version not in WORKTREE_INSTANCE_SCHEMA_VERSIONS
    ):
        raise WorktreeError(
            f"[S16] unsupported worktree record schema_version "
            f"{raw['schema_version']!r} in {path}"
        )
    lease = None
    if (
        declared_version in (
            2,
            WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION,
            WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION,
            WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
            WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
        )
        and raw["lease"] is not None
    ):
        lease = _lease_from_dict(raw["lease"], path)
    runtime = raw["runtime"]
    if not isinstance(runtime, dict) or set(runtime) != {"instance_id", "network"}:
        raise WorktreeError(f"[S16] malformed runtime identity in {path}")
    scalar_strings = (
        "logical_name", "display_name", "branch", "git_worktree_path",
        "ciu_root_offset", "created_at_utc", "base_ref", "state",
    )
    if any(not isinstance(raw[key], str) or not raw[key] for key in scalar_strings):
        raise WorktreeError(f"[S16] malformed required string field in {path}")
    _validate_name(raw["logical_name"], label="logical name")
    _validate_name(raw["display_name"], label="display name")
    state = raw["state"]
    if state not in WORKTREE_LIFECYCLE_STATES:
        raise WorktreeError(f"[S16] unknown lifecycle state {state!r} in {path}")
    recovery = raw["recovery_status"]
    if recovery is not None and recovery not in WORKTREE_RECOVERY_STATUSES:
        raise WorktreeError(f"[S16] unknown recovery status {recovery!r} in {path}")
    for key, value in runtime.items():
        if value is not None and (not isinstance(value, str) or not value):
            raise WorktreeError(f"[S16] malformed runtime.{key} in {path}")
    identity_values = (runtime["instance_id"], runtime["network"])
    if (identity_values[0] is None) != (identity_values[1] is None):
        raise WorktreeError(f"[S16] incomplete runtime identity in {path}")
    if state == "ready":
        if recovery is not None:
            raise WorktreeError(f"[S16] ready record carries recovery_status in {path}")
        if identity_values == (None, None) and _ciu_root_marker_present(path.parent):
            raise WorktreeError(
                f"[S16] ready record lacks a closed runtime identity in {path}"
            )
    if state != "recovery-required" and recovery is not None:
        raise WorktreeError(f"[S16] {state!r} record carries recovery_status in {path}")
    offset = Path(raw["ciu_root_offset"])
    if offset.is_absolute() or ".." in offset.parts:
        raise WorktreeError(f"[S16] unsafe ciu_root_offset in {path}: {offset}")
    git_path = Path(raw["git_worktree_path"])
    if not git_path.is_absolute():
        raise WorktreeError(f"[S16] git_worktree_path is not absolute in {path}")
    fork_point = raw.get("fork_point_sha")
    # Absent is legal; PRESENT-but-not-a-real-object-name is malformed. A
    # consumer's whole use of this field is an equality test against a fresh
    # `merge-base`, so a value that could never be one is worse than no value
    # — it would silently never match and look like a spent record.
    if fork_point is not None and not _FULL_SHA_RE.fullmatch(
        fork_point if isinstance(fork_point, str) else ""
    ):
        raise WorktreeError(
            f"[S16] fork_point_sha in {path} is not a full 40-hex object "
            f"name: {fork_point!r}"
        )
    overlay_intent_known = False
    initial_overlay = None
    initial_overlay_pending = False
    adopted = None
    checkout_reset_pending = None
    network_id = None
    base_branch_ref = None
    if declared_version in (
        WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION,
        WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
        WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
    ):
        if not isinstance(raw["overlay_intent_known"], bool):
            raise WorktreeError(
                f"[S16] malformed initial overlay intent in {path}: "
                "overlay_intent_known must be boolean"
            )
        initial_overlay = raw["initial_overlay"]
        if initial_overlay is not None and not isinstance(initial_overlay, str):
            raise WorktreeError(
                f"[S16] malformed initial_overlay in {path}: expected a string or null"
            )
        overlay_intent_known = raw["overlay_intent_known"]
        if not overlay_intent_known and initial_overlay is not None:
            raise WorktreeError(
                f"[S16] malformed initial overlay intent in {path}: an unknown "
                "intent cannot carry a payload"
            )
        if declared_version in (
            WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION,
            WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
            WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
        ):
            if not isinstance(raw["initial_overlay_pending"], bool):
                raise WorktreeError(
                    f"[S16] malformed initial overlay intent in {path}: "
                    "initial_overlay_pending must be boolean"
                )
            initial_overlay_pending = raw["initial_overlay_pending"]
            if raw["adopted"] is not None and not isinstance(raw["adopted"], bool):
                raise WorktreeError(
                    f"[S16] malformed worktree origin in {path}: "
                    "adopted must be boolean or null"
                )
            adopted = raw["adopted"]
            if initial_overlay_pending and adopted is None:
                raise WorktreeError(
                    f"[S16] malformed worktree origin in {path}: pending "
                    "initial overlay recovery requires known allocation origin"
                )
            if initial_overlay_pending and not overlay_intent_known:
                raise WorktreeError(
                    f"[S16] malformed initial overlay intent in {path}: pending "
                    "recovery requires known intent"
                )
            if initial_overlay_pending and state == "ready":
                raise WorktreeError(
                    f"[S16] malformed initial overlay intent in {path}: a ready "
                    "record cannot have pending recovery"
                )
        if declared_version in (
            WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
            WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
        ):
            if not isinstance(raw["checkout_reset_pending"], bool):
                raise WorktreeError(
                    f"[S16] malformed checkout phase in {path}: "
                    "checkout_reset_pending must be boolean"
                )
            checkout_reset_pending = raw["checkout_reset_pending"]
            raw_network_id = raw["network_id"]
            if raw_network_id is not None and not _NETWORK_ID_RE.fullmatch(
                raw_network_id if isinstance(raw_network_id, str) else ""
            ):
                raise WorktreeError(
                    f"[S16] malformed runtime network id in {path}: expected "
                    "a full 64-hex Docker id or null"
                )
            network_id = raw_network_id
            if network_id is not None and runtime["network"] is None:
                raise WorktreeError(
                    f"[S16] malformed runtime network id in {path}: "
                    "network_id requires a runtime network name"
                )
            if checkout_reset_pending and (
                adopted is not False or state == "ready" or fork_point is not None
            ):
                raise WorktreeError(
                    f"[S16] malformed checkout phase in {path}: pending reset "
                    "requires a created allocation with no ready state or saved "
                    "fork point"
                )
        if declared_version == WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION:
            base_branch_ref = raw["base_branch_ref"]
            if not _valid_base_branch_ref(base_branch_ref):
                raise WorktreeError(
                    f"[S16] malformed base_branch_ref in {path}: expected a "
                    "branch name without whitespace or control characters, or null"
                )
    return WorktreeInstanceRecord(
        logical_name=raw["logical_name"], display_name=raw["display_name"],
        branch=raw["branch"], git_worktree_path=git_path,
        ciu_root_offset=offset, created_at_utc=raw["created_at_utc"],
        base_ref=raw["base_ref"], state=state,
        instance_id=runtime["instance_id"], network=runtime["network"],
        recovery_status=recovery, lease=lease,
        schema_version=declared_version,
        fork_point_sha=fork_point,
        initial_overlay=initial_overlay,
        overlay_intent_known=overlay_intent_known,
        initial_overlay_pending=initial_overlay_pending,
        adopted=adopted,
        checkout_reset_pending=checkout_reset_pending,
        network_id=network_id,
        base_branch_ref=base_branch_ref,
    )


def read_instance_record(path: Path) -> WorktreeInstanceRecord:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorktreeError(f"[S16] could not read valid instance record {path}: {exc}") from exc
    try:
        return _record_from_dict(raw, path)
    except WorktreeError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise WorktreeError(
            f"[S16] could not read valid instance record {path}: {exc}"
        ) from exc


def _write_instance_record(record: WorktreeInstanceRecord) -> None:
    """Durably replace one record; a crash yields old-or-new, never partial."""
    path = record.record_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(record.to_dict(), indent=2, sort_keys=True) + "\n"
    replaced = False
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        replaced = True
        directory_fd = os.open(
            path.parent,
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
        )
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        if replaced:
            raise WorktreeError(
                f"[S16] record {path} was replaced, but its parent directory "
                f"could not be synced; durability is uncertain: {exc}"
            ) from exc
        raise WorktreeError(f"[S16] could not atomically write {path}: {exc}") from exc


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_stamp(instant: datetime) -> str:
    """The record's ONE timestamp spelling — exactly what ``created_at_utc``
    has always been written as (``...Z``), so a lease timestamp and an
    allocation timestamp in the same file are the same format."""
    return instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# S16.9 — explicit ownership lease (CIU-25 substrate, NOT the reap verb)
# ---------------------------------------------------------------------------


def _host_identity() -> str:
    """This machine's name for a lease HOLDER string.

    Deliberately not a new identity mechanism: this calls
    ``workspace_env.detect_devcontainer_name()`` (CIU-59 — factored from
    four independently-duplicated call sites, this one included), the
    devcontainer name when there is one, the container/host ``HOSTNAME``
    otherwise, and records into ``ciu.env`` as ``DEVCONTAINER_NAME``. Unlike
    the INSTANCE_ID half of the holder string, this one is deliberately
    AMBIENT: it names the machine holding the lease right now, not the
    workspace being leased. The trailing ``or "unknown-host"`` fallback is
    this call site's OWN addition, not shared by the other three — a lease
    holder string must never be empty.
    """
    from .workspace_env import detect_devcontainer_name

    return detect_devcontainer_name() or "unknown-host"


def lease_holder(instance_id: str) -> str:
    """``ciu@<hostname>:<INSTANCE_ID>`` — who holds a lease (S16.9)."""
    return f"ciu@{_host_identity()}:{instance_id}"


def acquire_lease(
    record: WorktreeInstanceRecord,
    *,
    ttl_hours: float,
    holder: str,
    now: datetime | None = None,
) -> WorktreeInstanceRecord:
    """Return *record* with a ``held`` lease acquired or RENEWED (S16.9).

    A renewal preserves ``acquired_at_utc`` (when the claim first started)
    and moves ``renewed_at_utc``/``expires_at_utc`` — losing the original
    acquisition instant would erase the only evidence of how long an instance
    has actually been owned.
    """
    if not ttl_hours > 0:
        raise WorktreeError(
            f"[S16.9] lease ttl must be a positive number of hours, got {ttl_hours!r}"
        )
    instant = now or _utc_now()
    stamp = _utc_stamp(instant)
    expires = _utc_stamp(instant + timedelta(hours=ttl_hours))
    acquired = record.lease.acquired_at_utc if record.lease is not None else stamp
    return replace(
        record,
        lease=WorktreeLease(
            holder=holder, acquired_at_utc=acquired, renewed_at_utc=stamp,
            expires_at_utc=expires, mode="held",
        ),
        schema_version=max(record.schema_version, WORKTREE_INSTANCE_SCHEMA_VERSION),
    )


def make_lease_perpetual(
    record: WorktreeInstanceRecord,
    *,
    holder: str,
    now: datetime | None = None,
) -> WorktreeInstanceRecord:
    """Return *record* with an explicit unbounded (``perpetual``) lease."""
    instant = now or _utc_now()
    stamp = _utc_stamp(instant)
    acquired = record.lease.acquired_at_utc if record.lease is not None else stamp
    return replace(
        record,
        lease=WorktreeLease(
            holder=holder, acquired_at_utc=acquired, renewed_at_utc=stamp,
            expires_at_utc=None, mode="perpetual",
        ),
        schema_version=max(record.schema_version, WORKTREE_INSTANCE_SCHEMA_VERSION),
    )


def release_lease(record: WorktreeInstanceRecord) -> WorktreeInstanceRecord:
    """Return *record* with no lease at all (``lease: null``).

    A legacy record becomes v2; a v3 record stays v3 so its overlay-intent
    checkpoint is not discarded. A null lease still distinguishes an explicit
    release from a record that predates leasing.
    """
    return replace(
        record,
        lease=None,
        schema_version=max(record.schema_version, WORKTREE_INSTANCE_SCHEMA_VERSION),
    )


def instance_record_path(ciu_root: Path) -> Path:
    """The record of the checkout AT *ciu_root* — by exact path, never a
    search that could climb to the PRIMARY checkout's record (S16)."""
    return Path(ciu_root) / WORKTREE_INSTANCE_RECORD


def read_own_instance_record(ciu_root: Path) -> WorktreeInstanceRecord | None:
    """This checkout's OWN record, or ``None`` when it has none.

    ``None`` is the PRIMARY / unmanaged-checkout answer and is what gates
    every lease and ownership-label behavior in this package: a checkout with
    no lifecycle record is not a managed worktree instance and is left
    completely alone.
    """
    path = instance_record_path(ciu_root)
    if not path.is_file():
        return None
    return read_instance_record(path)


def acquire_own_lease(
    ciu_root: Path, *, ttl_hours: float, now: datetime | None = None
) -> WorktreeInstanceRecord | None:
    """Acquire/renew the ``held`` lease on the checkout at *ciu_root*.

    Returns ``None`` — writing nothing — when that checkout carries no
    instance record (PRIMARY or unmanaged): `ciu up` there behaves exactly as
    it did before this package existed.
    """
    ciu_root = Path(ciu_root).resolve()
    with _allocation_lock(ciu_root):
        record = read_own_instance_record(ciu_root)
        if record is None:
            return None
        instance_id = record.instance_id or _runtime_identity(ciu_root)[0]
        updated = acquire_lease(
            record, ttl_hours=ttl_hours, holder=lease_holder(instance_id), now=now
        )
        _write_instance_record(updated)
        # `ciu up` reaches this adapter entry point directly, rather than going
        # through `apply_lease`. Keep the neutral lifecycle record's ownership
        # claim in lockstep or the shared remover could miss an active CIU lease.
        _sync_shared_lease(ciu_root, updated.lease)
        return updated


def release_own_lease(ciu_root: Path) -> WorktreeInstanceRecord | None:
    """Clear the lease on the checkout at *ciu_root* (``None`` when unmanaged).

    Callers invoke this ONLY after a teardown they verified succeeded — a
    failed clean must leave the lease exactly as it was, because the lease is
    the evidence that something still owns those Docker resources.
    """
    ciu_root = Path(ciu_root).resolve()
    with _allocation_lock(ciu_root):
        record = read_own_instance_record(ciu_root)
        if record is None:
            return None
        # Nothing claimed => nothing to clear, and in particular a v1 record is
        # NOT dragged up to v2 by a teardown that had no lease to release.
        if record.lease is None:
            return record
        updated = release_lease(record)
        _write_instance_record(updated)
        _sync_shared_lease(ciu_root, None)
        return updated


def generated_worktree_name(prefix: str, feature: str, *, now: datetime | None = None) -> str:
    """Return the unsuffixed human-sortable generated name (D-005)."""
    _validate_name(prefix, label="generated prefix")
    _validate_name(feature, label="feature description")
    instant = now or _utc_now()
    if instant.tzinfo is None:
        raise WorktreeError("[S16] generated-name clock must be timezone-aware")
    stamp = instant.astimezone(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{prefix}-{stamp}-{feature}"


# A Git adapter read that does not answer within this bound is reported as a
# FAILED completed process, so every caller's existing refusal path names it.
_GIT_TIMEOUT_SECONDS = 60.0
# The JSON cleanup arm's child may be a whole `ciu clean`; it is bounded but
# generously, because it must outlive a real cleanup rather than a read.
_CLEANUP_CHILD_TIMEOUT_SECONDS = 600.0


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    argv = ["git", *args]
    try:
        return procutil.run_cmd(argv, cwd=str(cwd), timeout=_GIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            argv, 1, "", f"git did not answer within {_GIT_TIMEOUT_SECONDS:g}s"
        )
    except OSError as exc:  # pragma: no cover - git absent is environmental
        raise WorktreeError(f"[S16] could not run git: {exc}") from exc


def list_worktrees(repo_root: Path) -> list[WorktreeInfo]:
    """Adapt the neutral, NUL-safe Git inventory to CIU's display record."""
    try:
        entries = _shared_worktree().list_git_worktrees(repo_root)
    except WorktreeError as exc:
        raise WorktreeError(
            f"[S16] could not list Git worktrees for {repo_root}: {exc}"
        ) from exc
    return [
        WorktreeInfo(
            path=entry.path,
            branch=entry.branch or (
                "(detached)" if entry.is_detached else "(bare)" if entry.is_bare else "(unknown)"
            ),
            head=(entry.head or "")[:8],
            is_primary=entry.is_primary,
        )
        for entry in entries
    ]


def find_worktree(repo_root: Path, name: str) -> WorktreeInfo | None:
    """Look a worktree up by NAME (its directory basename) or by path."""
    target = Path(name)
    for wt in list_worktrees(repo_root):
        if wt.path.name == name or (target.is_absolute() and wt.path == target):
            return wt
    return None


@dataclass(frozen=True)
class SharedInfraRefService:
    """S16.1/CIU-52 — one CIU-resolved address for a service that belongs to
    the REFERENCE instance, recorded under this (joining) instance's own local
    alias.

    Deliberately a THIRD axis, independent of both
    :attr:`SharedInfraIntent.services` (which names THIS instance's own
    diverging-tier containers to connect) and
    :attr:`SharedInfraIntent.ref_projects` (which names the REFERENCE's compose
    projects, used only for AND-combined liveness). Those two are NOT paired
    with each other and neither can supply a reference-side service name, so
    an alias is never inferred from either: pointing this instance's OWN copy
    of a service at the reference's copy of it would be actively wrong.

    *container* is always CIU-derived (``deploy.container_name`` applied to the
    REFERENCE's own rendered global config) and authenticated against live
    Docker state before it is written — never hand-typed.
    """

    alias: str
    service: str
    container: str
    port: int | None = None


@dataclass(frozen=True)
class SharedInfraIntent:
    """S16.1/CIU-22 — a worktree's recorded intent to join a reference
    instance's shared-infra network, resolved and validated once at
    ``worktree create --shared-infra`` time and persisted verbatim into this
    worktree's own global instance overlay (see
    :func:`parse_shared_infra_config`,
    :func:`connect_shared_infra_after_up`).

    *ref_services* (S16.1/CIU-52) is OPTIONAL and defaults to ``()``: an
    instance that declares none behaves exactly as it did before that field
    existed — byte-identical overlay text, and not one extra Docker call at
    either `add` or join time.
    """

    ref_path: Path
    network: str
    services: tuple[str, ...]
    ref_projects: tuple[str, ...]
    ref_services: tuple[SharedInfraRefService, ...] = ()


# S16.1/CIU-52 grammars. Every recorded value passes through the worktree
# overlay, which is Jinja-rendered and `$VAR`-expanded (S3.2) and secret-
# scanned (S3.1a) on every later read — so `$` (and `{`) must be structurally
# impossible in an alias, a reference service key, or a derived container
# name, rather than merely unlikely.
_REF_SERVICE_ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_REF_SERVICE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
_REF_SERVICE_CONTAINER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _split_unique_list(raw: str, *, label: str) -> tuple[str, ...]:
    """Split *raw* on commas into a non-empty, duplicate-free, order-preserving
    tuple. Every item is stripped; a blank item or a duplicate is a loud
    ``WorktreeError`` — this is shared by add-time CLI parsing and ciu.env
    intent parsing so both reject the same malformed input the same way."""
    items = [p.strip() for p in raw.split(",")]
    if not raw or any(not item for item in items):
        raise WorktreeError(
            f"[S16.1] {label} must be a non-empty comma-separated list with no "
            f"blank items: {raw!r}"
        )
    seen: set[str] = set()
    for item in items:
        if item in seen:
            raise WorktreeError(f"[S16.1] {label} contains a duplicate item: {item!r}")
        seen.add(item)
    return tuple(items)


def _config_string_list(value: Any, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise WorktreeError(f"[S16.1] {label} must be a non-empty string array")
    items = tuple(item.strip() for item in value)
    if len(set(items)) != len(items):
        raise WorktreeError(f"[S16.1] {label} contains a duplicate item")
    return items


def _parse_ref_services_arg(raw: str, *, label: str) -> tuple[tuple[str, str], ...]:
    """S16.1/CIU-52 CLI grammar — parse ``alias[,alias=ref_service,...]`` into
    ``(alias, reference_service)`` pairs, sorted by alias.

    A bare item means "the alias equals the reference's own service key" (the
    common case); ``alias=ref_service`` is the rename escape hatch. Splitting
    reuses :func:`_split_unique_list`, so a blank item, an empty value and a
    verbatim duplicate are refused with the exact wording the sibling
    shared-infra flags already use. Alias uniqueness is then enforced on the
    ALIAS specifically (``vault,vault=vault`` is two distinct items but one
    alias); two different aliases MAY legitimately name the same reference
    service.
    """
    pairs: dict[str, str] = {}
    for item in _split_unique_list(raw, label=label):
        alias, sep, service = item.partition("=")
        if not sep:
            service = alias
        if not _REF_SERVICE_ALIAS_RE.fullmatch(alias):
            raise WorktreeError(
                f"[S16.1] {label} alias {alias!r} must match "
                f"{_REF_SERVICE_ALIAS_RE.pattern!r}; it becomes a "
                "[topology.services.<alias>] table key in this instance's own "
                "configuration."
            )
        if not _REF_SERVICE_NAME_RE.fullmatch(service):
            raise WorktreeError(
                f"[S16.1] {label} reference service {service!r} (alias "
                f"{alias!r}) must match {_REF_SERVICE_NAME_RE.pattern!r}."
            )
        if alias in pairs:
            raise WorktreeError(
                f"[S16.1] {label} contains a duplicate alias: {alias!r}"
            )
        pairs[alias] = service
    return tuple(sorted(pairs.items()))


def _config_ref_services(
    value: Any, *, label: str
) -> tuple[SharedInfraRefService, ...]:
    """S16.1/CIU-52 stored-TOML grammar — a table of tables keyed by alias,
    each ``{service, container, port?}``.

    The alias is the value's identity (it becomes ``topology.services.<alias>``
    in this instance's own config) and must be unique, which a TOML table key
    enforces structurally — hence a table rather than a flat list. Returns a
    deterministic tuple sorted by alias, matching the order
    :func:`_worktree_overlay_text` writes, so the overlay round-trips exactly.
    """
    if not isinstance(value, dict) or not value:
        raise WorktreeError(f"[S16.1] {label} must be a non-empty table of tables")
    entries: list[SharedInfraRefService] = []
    for alias in sorted(value):
        if not _REF_SERVICE_ALIAS_RE.fullmatch(alias):
            raise WorktreeError(
                f"[S16.1] {label} alias {alias!r} must match "
                f"{_REF_SERVICE_ALIAS_RE.pattern!r}"
            )
        raw = value[alias]
        if not isinstance(raw, dict):
            raise WorktreeError(f"[S16.1] {label}.{alias} must be a table")
        required = {"service", "container"}
        optional = {"port"}
        missing, unknown = required - set(raw), set(raw) - (required | optional)
        if missing or unknown:
            raise WorktreeError(
                f"[S16.1] malformed {label}.{alias}: "
                f"missing={sorted(missing)}, unknown={sorted(unknown)}"
            )
        service = raw["service"]
        if not isinstance(service, str) or not _REF_SERVICE_NAME_RE.fullmatch(service):
            raise WorktreeError(
                f"[S16.1] {label}.{alias}.service must be a string matching "
                f"{_REF_SERVICE_NAME_RE.pattern!r}; got {service!r}"
            )
        container = raw["container"]
        if not isinstance(container, str) or not _REF_SERVICE_CONTAINER_RE.fullmatch(
            container
        ):
            raise WorktreeError(
                f"[S16.1] {label}.{alias}.container must be a string matching "
                f"{_REF_SERVICE_CONTAINER_RE.pattern!r}; got {container!r}"
            )
        port = raw.get("port")
        if port is not None and (not isinstance(port, int) or isinstance(port, bool)):
            raise WorktreeError(
                f"[S16.1] {label}.{alias}.port must be an integer; got {port!r}"
            )
        entries.append(
            SharedInfraRefService(
                alias=alias, service=service, container=container, port=port
            )
        )
    return tuple(entries)


def parse_shared_infra_config(global_config: Mapping[str, Any]) -> SharedInfraIntent | None:
    """Read the closed S16.1 intent from the rendered worktree config layer."""
    ciu = global_config.get("ciu", {})
    if not isinstance(ciu, dict):
        raise WorktreeError("[S16.1] [ciu] must be a table")
    instance = ciu.get("instance", {})
    if not isinstance(instance, dict):
        raise WorktreeError("[S16.1] [ciu.instance] must be a table")
    raw = instance.get("shared_infra")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise WorktreeError("[S16.1] [ciu.instance.shared_infra] must be a table")
    # The shape stays CLOSED; CIU-52 widens it by exactly one OPTIONAL key.
    # Both halves of the original message survive verbatim, so an unknown key
    # is still named and a missing required key is still named.
    required = {"ref_path", "network", "services", "ref_projects"}
    optional = {"ref_services"}
    missing, unknown = required - set(raw), set(raw) - (required | optional)
    if missing or unknown:
        raise WorktreeError(
            "[S16.1] malformed [ciu.instance.shared_infra]: "
            f"missing={sorted(missing)}, unknown={sorted(unknown)}"
        )
    if not isinstance(raw["ref_path"], str) or not raw["ref_path"]:
        raise WorktreeError("[S16.1] shared_infra.ref_path must be a non-empty string")
    if not isinstance(raw["network"], str) or not raw["network"]:
        raise WorktreeError("[S16.1] shared_infra.network must be a non-empty string")
    ref_services: tuple[SharedInfraRefService, ...] = ()
    if "ref_services" in raw:
        ref_services = _config_ref_services(
            raw["ref_services"], label="shared_infra.ref_services"
        )
    return SharedInfraIntent(
        ref_path=Path(raw["ref_path"]), network=raw["network"],
        services=_config_string_list(raw["services"], label="shared_infra.services"),
        ref_projects=_config_string_list(
            raw["ref_projects"], label="shared_infra.ref_projects"
        ),
        ref_services=ref_services,
    )


def _worktree_overlay_text(
    profile: str | None, shared_infra: SharedInfraIntent | None
) -> str | None:
    """Render CIU-owned initial local settings as a sparse TOML template."""
    profiles = (
        _split_unique_list(profile, label="--profile")
        if profile is not None else ()
    )
    if not profiles and shared_infra is None:
        return None
    lines = [
        "# Worktree-local sparse global override (S3.1b / S16).",
        "# Durable configuration: preserved by `ciu clean` and `ciu env generate`.",
        "[ciu.instance]",
    ]
    if profiles:
        lines.append(f"service_profiles = {json.dumps(list(profiles))}")
    if shared_infra is not None:
        lines.extend([
            "",
            "[ciu.instance.shared_infra]",
            f"ref_path = {json.dumps(str(shared_infra.ref_path))}",
            f"network = {json.dumps(shared_infra.network)}",
            f"services = {json.dumps(list(shared_infra.services))}",
            f"ref_projects = {json.dumps(list(shared_infra.ref_projects))}",
        ])
        # S16.1/CIU-52. Sub-tables of the parent intent FIRST, then the
        # top-level [topology.*] blocks they feed — the order a human reads
        # top-to-bottom. Emitted only when ref_services is non-empty, so an
        # instance that declares none gets byte-identical text to before.
        for entry in shared_infra.ref_services:
            lines.extend([
                "",
                f"[ciu.instance.shared_infra.ref_services.{entry.alias}]",
                f"service = {json.dumps(entry.service)}",
                f"container = {json.dumps(entry.container)}",
            ])
            if entry.port is not None:
                lines.append(f"port = {entry.port}")
        if shared_infra.ref_services:
            lines.extend([
                "",
                "# S16.1/CIU-52 — CIU-resolved addressing for the reference instance's shared",
                "# services. Do not hand-edit; re-run `ciu worktree create --shared-infra ...`.",
            ])
            for entry in shared_infra.ref_services:
                lines.extend([
                    "",
                    f"[topology.services.{entry.alias}]",
                    f"internal_host = {json.dumps(entry.container)}",
                ])
                if entry.port is not None:
                    lines.append(f"internal_port = {entry.port}")
    return "\n".join(lines) + "\n"


def _assert_overlay_root_in_commit(
    repo_root: Path,
    commit: str,
    offset: Path,
) -> None:
    """Refuse a requested overlay unless its target root is in the selected tree."""
    git_root = git_toplevel(repo_root)
    expected_root = (git_root / offset).resolve()
    from .workspace import discover_committed_roots

    roots = discover_committed_roots(git_root, base=commit)
    if expected_root not in roots:
        raise WorktreeError(
            f"[S16] initial overlay options target {expected_root}, which is not "
            f"a committed CIU root at {commit}; select a committed CIU root "
            "before requesting --profile or shared-infrastructure settings"
        )


def _write_worktree_overlay(
    ciu_root: Path, profile: str | None, shared_infra: SharedInfraIntent | None
) -> None:
    payload = _worktree_overlay_text(profile, shared_infra)
    _write_rendered_worktree_overlay(ciu_root, payload)


def _write_rendered_worktree_overlay(ciu_root: Path, payload: str | None) -> None:
    """Atomically publish a prevalidated overlay without replacing user data."""
    if payload is None:
        return
    path = ciu_root / GLOBAL_CONFIG_INSTANCE_OVERRIDES
    if os.path.lexists(path):
        raise WorktreeError(
            f"[S16] refusing to overwrite existing instance override {path}"
        )
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=ciu_root,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as fh:
            tmp = Path(fh.name)
            # This is non-secret configuration consumed by containers whose
            # uid differs from the CIU host process. Keep the established
            # rendered-config read mode rather than NamedTemporaryFile's
            # private 0600 default.
            os.fchmod(fh.fileno(), 0o644)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        # A same-directory hard link publishes the complete, fsynced file
        # without replacing an operator overlay created after the preflight.
        os.link(tmp, path)
    except OSError as exc:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass
        if exc.errno == errno.EEXIST and os.path.lexists(path):
            raise WorktreeError(
                f"[S16] refusing to overwrite existing instance override {path}"
            ) from exc
        raise WorktreeError(f"[S16] could not write {path}: {exc}") from exc
    else:
        # Reaching this branch means NamedTemporaryFile returned and assigned
        # the path before the atomic link succeeded.
        assert tmp is not None
        try:
            tmp.unlink()
        except OSError:
            # The target is already published; a temp-file cleanup failure
            # must not turn a successful overlay write into a false failure.
            pass


def _ensure_initial_overlay(record: WorktreeInstanceRecord) -> None:
    """Prove or restore the exact overlay intent recorded before allocation."""
    if not record.overlay_intent_known:
        raise WorktreeError(
            f"[S16] cannot safely resume {record.logical_name!r}: its instance "
            "record predates durable overlay intent; inspect the checkout and "
            "choose an operator-directed recovery"
        )
    payload = record.initial_overlay
    if payload is None:
        return

    path = record.ciu_root / GLOBAL_CONFIG_INSTANCE_OVERRIDES
    expected_bytes = payload.encode("utf-8")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        try:
            _write_rendered_worktree_overlay(record.ciu_root, payload)
            return
        except WorktreeError:
            # The file may have appeared after the missing-path check. Read
            # it without following links and accept only byte-identical data.
            if not os.path.lexists(path):
                raise
            try:
                fd = os.open(path, flags)
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise WorktreeError(
                        f"[S16] cannot safely resume {record.logical_name!r}: "
                        f"initial instance override {path} is a symlink"
                    ) from exc
                raise WorktreeError(
                    f"[S16] cannot verify initial instance override {path}: {exc}"
                ) from exc
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise WorktreeError(
                f"[S16] cannot safely resume {record.logical_name!r}: initial "
                f"instance override {path} is a symlink"
            ) from exc
        raise WorktreeError(
            f"[S16] cannot verify initial instance override {path}: {exc}"
        ) from exc

    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise WorktreeError(
                f"[S16] cannot safely resume {record.logical_name!r}: initial "
                f"instance override {path} is not a regular file"
            )
        with os.fdopen(fd, "rb") as stream:
            fd = -1
            existing_bytes = stream.read()
    except OSError as exc:
        raise WorktreeError(
            f"[S16] cannot verify initial instance override {path}: {exc}"
        ) from exc
    finally:
        if fd >= 0:
            os.close(fd)
    if existing_bytes != expected_bytes:
        raise WorktreeError(
            f"[S16] cannot safely resume {record.logical_name!r}: initial "
            f"instance override {path} differs from the recorded allocation "
            "intent; refusing to replace it"
        )


def _check_reference_network_and_projects(network: str, ref_projects: tuple[str, ...]) -> None:
    """S16.1 — the two reference-live Docker checks, shared by add-time
    preflight and post-up revalidation: *network* must exist, and EVERY
    *ref_projects* entry (AND-combined, never OR) must have at least one
    RUNNING container on it carrying ``com.docker.compose.project=<R>``. This
    proves only that something carrying each operator-supplied label is
    running — R is never derived or independently authenticated by CIU.

    A network containing only an unrelated/undeclared-project container (the
    masquerader case) fails here because the per-project query is scoped to
    both the network AND the exact declared label — a bare labelled-container
    count on the network is not accepted as liveness.
    """
    try:
        inspect = procutil.docker(["network", "inspect", network], capture=True, check=False)
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(f"[S16.1] could not inspect network {network!r}: {exc}") from exc
    if inspect.returncode != 0:
        raise WorktreeError(
            f"[S16.1] shared-infra network {network!r} does not exist or is not "
            f"inspectable: {(inspect.stderr or inspect.stdout or '').strip()}"
        )

    for project in ref_projects:
        try:
            ps = procutil.docker(
                [
                    "ps",
                    "--filter", f"network={network}",
                    "--filter", f"label=com.docker.compose.project={project}",
                    "--format", "{{.ID}}",
                ],
                capture=True, check=False,
            )
        except (FileNotFoundError, OSError) as exc:
            raise WorktreeError(
                f"[S16.1] could not query reference project {project!r} on "
                f"network {network!r}: {exc}"
            ) from exc
        ids = [line for line in (ps.stdout or "").splitlines() if line.strip()]
        if ps.returncode != 0 or not ids:
            raise WorktreeError(
                f"[S16.1] shared-infra reference project {project!r} has no "
                f"running container on network {network!r}; the reference "
                "instance does not look live. Bring it up first, or drop "
                "--shared-infra."
            )


def _live_ref_service_names(network: str, service: str) -> list[str]:
    """S16.1/CIU-52 — the NAMES of containers currently RUNNING on *network*
    that carry ``com.docker.compose.service=<service>``.

    Shared verbatim by add-time authentication and join-time re-verification:
    same query, same failure shape, so the two can never drift into disagreeing
    about what "live" means.

    A query that cannot be ANSWERED is a loud failure, never an empty result.
    An unreachable daemon, a missing binary and a non-zero ``docker ps`` all
    raise — collapsing any of them into ``[]`` would turn "CIU could not
    determine this" into "CIU determined the container is absent", which for
    the add-time caller is a silent refusal-for-the-wrong-reason and for the
    join-time caller would be indistinguishable from real staleness.
    """
    try:
        res = procutil.docker(
            [
                "ps", "--no-trunc",
                "--filter", f"network={network}",
                "--filter", f"label=com.docker.compose.service={service}",
                "--format", "{{.Names}}",
            ],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.1] could not query reference service {service!r} on "
            f"network {network!r}: {exc}"
        ) from exc
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.1] could not query reference service {service!r} on "
            f"network {network!r}: "
            f"{(res.stderr or res.stdout or '').strip()}"
        )
    names = {
        name.strip()
        for line in (res.stdout or "").splitlines()
        for name in line.split(",")
        if name.strip()
    }
    return sorted(names)


def _authenticate_ref_services(
    network: str, entries: tuple[SharedInfraRefService, ...], *, recorded: bool
) -> None:
    """S16.1/CIU-52 — prove every entry's container name is a container that
    is ACTUALLY running, right now, on the reference's network under that
    service label.

    This is what makes the derivation trustworthy rather than merely plausible:
    a stale recording, a reference that was re-created under a new identity, or
    a wrong derivation all fail here instead of being written into (or acted
    on from) this instance's own addressing. The container name itself carries
    the reference's ``project_name``/``environment_tag``, which IS the
    authenticating fact — so the query is deliberately NOT additionally scoped
    by ``com.docker.compose.project``: a reference may legitimately run a
    shared service under a project the operator never needed to declare via
    ``--shared-infra-ref-projects`` for liveness, and scoping to those would
    refuse a correct configuration.

    *recorded* selects add-time ("resolved", nothing written yet) from
    join-time ("recorded", already persisted) phrasing and remedy.
    """
    for entry in entries:
        live = _live_ref_service_names(network, entry.service)
        if entry.container in live:
            continue
        message = (
            f"[S16.1] {'recorded' if recorded else 'resolved'} reference "
            f"container {entry.container!r} for service {entry.service!r} "
            f"(alias {entry.alias!r}) is not live on network {network!r} "
            f"(found: {live}). The reference instance may be stopped, or its "
            "identity may have changed."
        )
        if recorded:
            message += (
                " Restore it, re-run `ciu worktree create --shared-infra` to "
                "update the recorded reference, or `ciu down` this instance."
            )
        raise WorktreeError(message)


def _resolve_ref_services(
    requested: tuple[tuple[str, str], ...],
    *,
    ref_ciu_root: Path,
    ref_env: Mapping[str, str],
    network: str,
) -> tuple[SharedInfraRefService, ...]:
    """S16.1/CIU-52 — derive each requested reference service's QUALIFIED
    container name from the REFERENCE's OWN rendered global config, then
    authenticate it against live Docker state before it is trusted.

    The derivation source is the reference's own configuration and nothing
    else — never string surgery on ``ref_projects`` (which names compose
    projects, not services, and is not paired with anything) and never this
    instance's own config (which would produce this instance's copy of the
    service, the exact wrong answer).

    ``write_rendered=False`` and ``environ=ref_env`` are both mandatory and
    both load-bearing, mirroring :func:`resolve_worktree_cap` and
    :func:`_resolve_budget_candidates`, which read another checkout's policy
    the same way: the first keeps CIU from writing ``ciu.global.toml`` into a
    checkout it does not own, the second keeps THIS process's ambient
    environment (its own ``INSTANCE_ID``, ``REPO_ROOT``, ...) from leaking into
    the reference's templates and silently producing a name that belongs to
    neither instance.
    """
    if not requested:
        return ()

    # Lazy import: deploy.py imports engine, which imports worktree, so a
    # module-level import here would cycle. Same reason as the existing lazy
    # `from . import engine` in _candidate_project.
    from . import deploy as deploy_mod

    try:
        ref_global = config_model.render_global_chain(
            ref_ciu_root, ref_ciu_root, write_rendered=False, environ=ref_env,
        )
    except ValueError as exc:
        raise WorktreeError(
            f"[S16.1] could not render the shared-infra reference's own global "
            f"configuration at {ref_ciu_root}: {exc}"
        ) from exc

    resolved: list[SharedInfraRefService] = []
    for alias, service in requested:
        try:
            container = deploy_mod.container_name(ref_global, service)
        except ValueError as exc:
            raise WorktreeError(
                f"[S16.1] could not resolve reference service {service!r} "
                f"(alias {alias!r}) from {ref_ciu_root}: {exc}"
            ) from exc
        if not _REF_SERVICE_CONTAINER_RE.fullmatch(container):
            raise WorktreeError(
                f"[S16.1] reference service {service!r} (alias {alias!r}) "
                f"derives container name {container!r}, which is not a legal "
                f"container name ({_REF_SERVICE_CONTAINER_RE.pattern!r}); the "
                "reference's deploy.project_name/environment_tag look wrong."
            )
        resolved.append(
            SharedInfraRefService(
                alias=alias, service=service, container=container,
                port=_ref_service_port(ref_global, service),
            )
        )

    _authenticate_ref_services(network, tuple(resolved), recorded=False)
    return tuple(resolved)


def _ref_service_port(ref_global: Mapping[str, Any], service: str) -> int | None:
    """The reference's own declared ``topology.services.<service>.internal_port``,
    or ``None`` when it declares none.

    Never invented: an absent (or non-integer) value stays ``None`` so the
    overlay writes no ``internal_port`` key at all, leaving any committed
    default in the joining instance's own chain to survive the merge.
    """
    topology = ref_global.get("topology")
    services = topology.get("services") if isinstance(topology, dict) else None
    entry = services.get(service) if isinstance(services, dict) else None
    port = entry.get("internal_port") if isinstance(entry, dict) else None
    return port if isinstance(port, int) and not isinstance(port, bool) else None


def _preflight_shared_infra_for_add(
    repo_root: Path,
    *,
    shared_infra: str,
    shared_infra_services: str,
    shared_infra_ref_projects: str,
    shared_infra_ref_services: str | None = None,
) -> SharedInfraIntent:
    """S16.1 — resolve and validate `worktree create --shared-infra` input
    BEFORE any side effect (no git worktree, no checkout). Read-only Docker
    checks only; see the module's O1 contract."""
    from .workspace_env import (
        GENERATED_FACTS_HEADER,
        WorkspaceEnvError,
        generated_facts_path,
        identity_env_from_facts,
        read_generated_facts,
    )

    managed_ref = find_instance_record(repo_root, shared_infra)
    ref = (
        find_worktree(repo_root, str(managed_ref.git_worktree_path))
        if managed_ref is not None else find_worktree(repo_root, shared_infra)
    )
    if ref is None:
        raise WorktreeError(
            f"[S16.1] --shared-infra {shared_infra!r} does not resolve to a "
            f"registered worktree under {repo_root}. `ciu worktree list` shows "
            "what exists."
        )

    # CIU-75: the reference's network is a FACT read, so it comes from that
    # checkout's own `[ciu.instance.generated]` facts file — the sole
    # instance-fact source since 7.7.0 — not from its legacy `ciu.env` export.
    ref_ciu_root = ref.path / _ciu_root_offset(repo_root)
    try:
        ref_facts = read_generated_facts(ref_ciu_root)
    # CIU-62's three-exception lesson survives the cutover in one narrower
    # form: read failure, non-UTF-8 byte and malformed table all arrive as
    # WorkspaceEnvError from the reader, which normalizes them at the seam.
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[S16.1] could not read {ref_ciu_root}: {exc}") from exc

    network = ref_facts.get("network", "")
    if not network:
        raise WorktreeError(
            f"[S16.1] {ref_ciu_root} declares no generated instance network "
            f"(no {GENERATED_FACTS_HEADER}.network in "
            f"{generated_facts_path(ref_ciu_root).name}), so it is not a usable CIU "
            "instance. Run `ciu env generate` there first."
        )

    # The environment the REFERENCE's own config chain renders against
    # (`_resolve_ref_services` below): ambient MINUS every CIU identity key,
    # PLUS the reference's own facts — the same rule `_sanitized_target_env`
    # and `_resolve_budget_candidates` use since CIU-75. This process's own
    # INSTANCE_ID/REPO_ROOT must never reach the reference's templates.
    ref_env = {
        k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS
    }
    ref_env.update(identity_env_from_facts(ref_facts))

    services = _split_unique_list(shared_infra_services, label="--shared-infra-services")
    ref_projects = _split_unique_list(
        shared_infra_ref_projects, label="--shared-infra-ref-projects"
    )
    # Grammar first, alongside its two siblings: a malformed flag is refused
    # before CIU asks Docker anything at all.
    requested_ref_services: tuple[tuple[str, str], ...] = ()
    if shared_infra_ref_services is not None:
        requested_ref_services = _parse_ref_services_arg(
            shared_infra_ref_services, label="--shared-infra-ref-services"
        )

    _check_reference_network_and_projects(network, ref_projects)

    ref_services = _resolve_ref_services(
        requested_ref_services,
        ref_ciu_root=ref.path / _ciu_root_offset(repo_root),
        ref_env=ref_env,
        network=network,
    )

    return SharedInfraIntent(
        ref_path=ref.path, network=network, services=services,
        ref_projects=ref_projects, ref_services=ref_services,
    )


def _generate_env_with_lock_held() -> int:
    """Run full env generation under the caller's allocation lock.

    The ordinary CLI converts an invalid or unreadable workspace identity into
    a concise ``[ERROR]`` diagnostic. This private child entry point preserves
    that behavior while avoiding a second lock acquisition.
    """
    from .workspace_env import WorkspaceEnvError
    from .deploy import action_generate_env

    try:
        return action_generate_env(None, Path.cwd(), allocation_lock_held=True)
    except WorkspaceEnvError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


def _generate_env_in(
    worktree: Path,
    *,
    identity_only: bool = False,
    allocation_lock_held: bool = False,
) -> int:
    """Run ``ciu env generate`` INSIDE *worktree*, with the primary checkout's
    repo-path variables STRIPPED from the child environment.

    CIU-10 reconciles a pre-set ``PHYSICAL_REPO_ROOT`` against mountinfo, so an
    inherited value is usually caught — but the honest input here is *no* value:
    the whole point of generating is to DERIVE this checkout's identity, and an
    inherited one is another repo's answer to the same question.

    CIU-85: strips the same ``_CIU_IDENTITY_ENV_KEYS`` its siblings do, via
    that shared tuple, rather than its own separately hand-maintained
    literal — the pre-fix copy here predated `PUBLIC_FQDN` joining the
    identity tuple (CIU-47) and had silently fallen one key behind; an
    ambient ``PUBLIC_FQDN`` leaking through here would have been silently
    *adopted* as this checkout's own by `_detect_public_fqdn`'s "no
    independently-derived value: the pre-set value stands" rule — the exact
    cross-checkout leak CIU-47 fixed elsewhere.
    """
    import os
    import sys

    env = {
        k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS
    }
    # CIU-161: preparing a checkout never touches Docker, so its env generation
    # must not die on a missing Docker group id.
    env[DOCKER_GID_OPTIONAL_ENV] = "1"
    argv = [sys.executable, "-m", "ciu.cli", "env", "generate"]
    if identity_only:
        if allocation_lock_held:
            raise WorktreeError(
                "[S16] identity-only env generation cannot reuse the allocation lock"
            )
        argv.append("--identity-only")
    elif allocation_lock_held:
        # This child is an internal call made while the parent owns the family
        # lock. Enter the implementation directly; never expose a CLI switch
        # that lets an ordinary user bypass allocation serialization.
        argv = [
            sys.executable, "-c",
            "from ciu.worktree import _generate_env_with_lock_held; "
            "raise SystemExit(_generate_env_with_lock_held())",
        ]
    try:
        return subprocess.run(argv, cwd=str(worktree), env=env, check=False).returncode
    except OSError as exc:  # pragma: no cover - environmental
        raise WorktreeError(f"[S16] could not run `ciu env generate`: {exc}") from exc


def _run_cleanup_child(
    argv: list[str], *, cwd: Path, env: dict[str, str], json_output: bool,
) -> int:
    """Run a cleanup child while preserving the single-document JSON stdout contract."""
    if not json_output:
        return subprocess.run(argv, cwd=str(cwd), env=env, check=False).returncode
    try:
        result = procutil.run_cmd(
            argv, cwd=str(cwd), env=env, timeout=_CLEANUP_CHILD_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        result = subprocess.CompletedProcess(
            argv,
            1,
            "",
            "the JSON cleanup child did not answer within "
            f"{_CLEANUP_CHILD_TIMEOUT_SECONDS:g}s",
        )
    if result.stdout:
        sys.stderr.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode


def _clean_in(
    worktree: Path, *, yes: bool, json_output: bool = False, plan_only: bool = False,
) -> int:
    """Run ``ciu clean`` INSIDE *worktree*, under that worktree's own identity.

    A subprocess, not an in-process call, and deliberately so. S1.1 requires
    ``--root-folder`` to agree with ``REPO_ROOT``; this process's REPO_ROOT
    normally points at the PRIMARY checkout, so an in-process clean of a
    worktree would either abort on that guard or — worse, if the guard were
    bypassed — clean the wrong instance. Handing the child the worktree's own
    environment makes the two agree honestly instead of arguing.
    """
    import os
    import sys

    # CIU-75: read the target checkout's identity from its OWN
    # `[ciu.instance.generated]` facts file by exact path — never through
    # `find_workspace_env`-style searching, which prefers `$REPO_ROOT` over
    # the directory it was given and would therefore answer with the PRIMARY's
    # identity, cleaning the wrong instance under a convincingly-correct-
    # looking env. The path is a fact, not something to search for.
    #
    # Only the IDENTITY keys are overlaid onto the ambient environment, where
    # the pre-cutover code overlaid every `ciu.env` key. That is the whole
    # delta and it is deliberate: identity is per-checkout (which is exactly
    # why this function exists), while the rest of `ciu.env` — USER_UID,
    # DOCKER_GID, PYTHON_EXECUTABLE, HOST_MDT_TMP — are facts about the
    # MACHINE, identical in both checkouts and now taken live from this
    # process rather than from a file that may predate a rebuild.
    from .workspace_env import (
        WorkspaceEnvError,
        generated_facts_path,
        outdated_generated_identity,
        read_instance_identity_env,
    )

    try:
        outdated = outdated_generated_identity(worktree)
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[S16] could not read {worktree}: {exc}") from exc
    if outdated is not None:
        if plan_only:
            # The retired-identity clean prints its own exact-label prompt.
            return 0
        # A migration read would create the replacement identity and, later,
        # its network. This checkout is being removed, so clean resources
        # under the old identity directly and leave its generated file alone.
        env = {k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS}
        argv = [
            sys.executable, "-m", "ciu.cli", "clean", "--identity",
            outdated["instance_id"], "--yes",
        ]
        try:
            return _run_cleanup_child(
                argv, cwd=worktree, env=env, json_output=json_output
            )
        except OSError as exc:
            raise WorktreeError(
                f"[S16] could not run `ciu clean --identity "
                f"{outdated['instance_id']}`: {exc}"
            ) from exc

    try:
        identity = read_instance_identity_env(worktree)
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[S16] could not read {worktree}: {exc}") from exc
    if not identity:
        raise WorktreeError(
            f"[S16] {generated_facts_path(worktree)} carries no "
            "generated instance identity, so CIU cannot tell which instance to "
            "clean. Run `ciu env generate` in that worktree first — cleaning "
            "under the PRIMARY checkout's environment would target the wrong "
            "stack."
        )
    # CIU-85: strip THIS process's own identity keys before overlaying the
    # target's, matching the two siblings that already do
    # (`_sanitized_target_env`, `_resolve_budget_candidates`). Harmless in
    # practice today — `identity` always carries all six overlay-fact keys
    # once `not identity` above has refused an empty table, so every key in
    # `_CIU_IDENTITY_ENV_KEYS` bar one is overwritten regardless — but
    # `CIU_SERVICES_PROFILE` is NOT an overlay fact and was therefore never
    # in `identity`, so without the strip the CALLER's service-profile
    # selection leaked into the child `ciu clean`, unlike its two siblings.
    env = {k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS}
    env.update(identity)

    argv = [sys.executable, "-m", "ciu.cli", "clean"]
    argv += ["--dry-run"] if plan_only else (["--yes"] if yes else [])
    try:
        if not plan_only:
            # CIU-191: print the removal plan (containers, volumes, networks by
            # name, and what is left alone) BEFORE the `--yes` / confirmation
            # gate acts. Its exit status is deliberately ignored: the real
            # clean enumerates again and fails closed on anything
            # indeterminate.
            _run_cleanup_child(
                [sys.executable, "-m", "ciu.cli", "clean", "--dry-run"],
                cwd=worktree, env=env, json_output=json_output,
            )
        return _run_cleanup_child(
            argv, cwd=worktree, env=env, json_output=json_output
        )
    except OSError as exc:  # pragma: no cover - environmental
        raise WorktreeError(f"[S16] could not run `ciu clean`: {exc}") from exc


@contextmanager
def _allocation_lock(repo_root: Path) -> Iterator[None]:
    lock_path = _git_common_dir(repo_root) / _ALLOCATION_LOCK_NAME
    try:
        lock_fh = open(lock_path, "a+")
    except OSError as exc:
        raise WorktreeError(f"[S16] could not open allocation lock {lock_path}: {exc}") from exc
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        lock_fh.close()


def _record_ignore_pattern(offset: Path) -> str:
    parts = [] if offset == Path(".") else list(offset.parts)
    return "/" + "/".join([*parts, WORKTREE_INSTANCE_RECORD])


def _ensure_record_is_excluded(repo_root: Path, offset: Path) -> None:
    """Locally exclude CIU's identity record for every sibling checkout."""
    exclude = _git_common_dir(repo_root) / "info" / "exclude"
    pattern = _record_ignore_pattern(offset)
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
        if pattern not in existing:
            with exclude.open("a", encoding="utf-8") as fh:
                if existing and exclude.stat().st_size:
                    fh.write("\n" if not exclude.read_text(encoding="utf-8").endswith("\n") else "")
                fh.write(pattern + "\n")
    except OSError as exc:
        raise WorktreeError(
            f"[S16] could not exclude machine identity record via {exclude}: {exc}"
        ) from exc


@dataclass(frozen=True)
class _InstanceRecordProblem:
    record_path: Path
    worktree_path: Path
    logical_name: str | None
    detail: str


@dataclass(frozen=True)
class _InstanceRegistryScan:
    records: tuple[WorktreeInstanceRecord, ...]
    problems: tuple[_InstanceRecordProblem, ...]


def _record_logical_name_hint(path: Path) -> str | None:
    """Recover only the name needed to protect a requested record from a
    failing parse. This hint never makes a malformed record usable.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RuntimeError):
        return None
    if isinstance(raw, dict):
        value = raw.get("logical_name")
        if isinstance(value, str) and value:
            return value
    return None


def _registered_record_problem(
    record: WorktreeInstanceRecord, wt: WorktreeInfo, offset: Path,
) -> str | None:
    if record.git_worktree_path.resolve() != wt.path.resolve():
        return (
            f"record claims Git path {record.git_worktree_path}, but Git "
            f"registers {wt.path}"
        )
    if record.ciu_root_offset != offset:
        return (
            f"record claims CIU-root offset {record.ciu_root_offset}, but "
            f"this family derives {offset}"
        )
    if record.branch != wt.branch:
        return (
            f"record claims branch {record.branch!r}, but Git registers "
            f"{wt.branch!r}"
        )
    return None


def _scan_instance_records(repo_root: Path) -> _InstanceRegistryScan:
    """Parse and cross-check each sibling independently.

    A sibling that cannot be trusted is retained as a finding for warnings,
    branch hygiene, and target-specific refusals. It does not erase the rest
    of the family inventory.
    """
    offset = _ciu_root_offset(repo_root)
    records: list[WorktreeInstanceRecord] = []
    problems: list[_InstanceRecordProblem] = []
    seen_logical: dict[str, Path] = {}
    for wt in list_worktrees(repo_root):
        path = wt.path / offset / WORKTREE_INSTANCE_RECORD
        try:
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise WorktreeError(
                    f"[S16] could not inspect instance record {path}: {exc}"
                ) from exc
            if not stat.S_ISREG(mode):
                raise WorktreeError(f"[S16] instance record path {path} is not a file")
            record = read_instance_record(path)
            detail = _registered_record_problem(record, wt, offset)
            if detail is not None:
                raise WorktreeError(f"[S16] {path} {detail}")
        except WorktreeError as exc:
            problems.append(_InstanceRecordProblem(
                record_path=path,
                worktree_path=wt.path,
                logical_name=_record_logical_name_hint(path),
                detail=str(exc),
            ))
            continue
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            problems.append(_InstanceRecordProblem(
                record_path=path,
                worktree_path=wt.path,
                logical_name=_record_logical_name_hint(path),
                detail=f"[S16] could not validate instance record {path}: {exc}",
            ))
            continue

        previous = seen_logical.get(record.logical_name)
        if previous is not None:
            problems.append(_InstanceRecordProblem(
                record_path=path,
                worktree_path=wt.path,
                logical_name=record.logical_name,
                detail=(
                    f"[S16] duplicate logical worktree identity "
                    f"{record.logical_name!r} within one Git family "
                    f"(also claimed by {previous})"
                ),
            ))
        else:
            seen_logical[record.logical_name] = path
        records.append(record)
    return _InstanceRegistryScan(tuple(records), tuple(problems))


def _warn_registry_problems(problems: tuple[_InstanceRecordProblem, ...]) -> None:
    if not problems:
        return
    print(
        f"[WARN] [S16] {len(problems)} sibling instance record(s) could not be "
        "used for identity checks; continuing with the readable records.",
        file=sys.stderr,
        flush=True,
    )
    for problem in problems:
        print(f"[WARN] [S16] {problem.record_path}: {problem.detail}",
              file=sys.stderr, flush=True)


def list_instance_records(
    repo_root: Path,
    *,
    target_logical_name: str | None = None,
    target_path: Path | None = None,
) -> list[WorktreeInstanceRecord]:
    """Read every sibling independently and warn about unusable records.

    When a caller names a target, an unreadable/inconsistent record at that
    logical name or checkout path remains a hard refusal. An unrelated
    sibling is warned about and excluded from the returned identity set.
    """
    scan = _scan_instance_records(repo_root)
    resolved_target_path = Path(target_path).resolve() if target_path is not None else None
    target_problems = [
        problem for problem in scan.problems
        if (
            target_logical_name is not None
            and problem.logical_name == target_logical_name
        ) or (
            resolved_target_path is not None
            and problem.worktree_path.resolve() == resolved_target_path
        )
    ]
    other_problems = tuple(
        problem for problem in scan.problems if problem not in target_problems
    )
    _warn_registry_problems(other_problems)
    if target_problems:
        problem = target_problems[0]
        target = (
            f"logical identity {target_logical_name!r}"
            if problem.logical_name == target_logical_name
            else f"checkout path {problem.worktree_path}"
        )
        raise WorktreeError(
            f"[S16] requested {target} has an unreadable or inconsistent "
            f"instance record at {problem.record_path}: {problem.detail}"
        )
    return list(scan.records)


def find_instance_record(
    repo_root: Path,
    logical_name: str,
    *,
    target_path: Path | None = None,
) -> WorktreeInstanceRecord | None:
    records = list_instance_records(
        repo_root,
        target_logical_name=logical_name,
        target_path=target_path,
    )
    matches = [record for record in records if record.logical_name == logical_name]
    if not matches and target_path is not None:
        target = Path(target_path).resolve()
        matches = [
            record for record in records
            if record.git_worktree_path.resolve() == target
        ]
    if len(matches) > 1:
        raise WorktreeError(f"[S16] ambiguous logical identity {logical_name!r}")
    return matches[0] if matches else None


# ---------------------------------------------------------------------------
# S16.4 / S16.5 — structured JSON documents and capability discovery (D-009)
# ---------------------------------------------------------------------------

WORKTREE_JSON_SCHEMA_VERSION = 2
CAPABILITIES_SCHEMA_VERSION = 1

# Closed operation vocabulary for every structured document. The status
# vocabulary is WORKTREE_LIFECYCLE_STATES plus the terminal "removed"; a
# recovery-required instance additionally carries a closed recovery_status
# (WORKTREE_RECOVERY_STATUSES).
WORKTREE_JSON_OPERATIONS = frozenset({
    "adopt", "create", "ensure", "inspect", "lease", "list", "refork", "remove",
})
WORKTREE_JSON_STATUSES = WORKTREE_LIFECYCLE_STATES | {"removed"}

# The closed, sorted allowlist of shipped machine contracts. Consumers
# allowlist these identifiers instead of inferring features from SemVer
# (D-009). An identifier is added only when its code path ships in the SAME
# release; `worktree.up.v1`/`worktree.exec-local.v1` ship in P05;
# `worktree.exec-target.v1` ships in P06.
WORKTREE_CAPABILITIES = (
    "worktree.branches.v1",
    # S16.9/S16.10, ciu-P26 + ciu-P27: the ownership lease (record schema v2 +
    # `ciu worktree lease`) and the Docker-resource reap survey/transaction
    # that reads it. Advertised together because a consumer that can reap must
    # be able to declare a lease first — reaping is only ever as safe as the
    # ownership signal it consults.
    "worktree.lease.v1",
    "worktree.reap.v1",
    "worktree.identity.v1",
    "worktree.inspect.v1",
    "worktree.lifecycle-json.v1",
    "worktree.up.v1",
    "worktree.exec-local.v1",
    "worktree.exec-target.v1",
)


def build_instance_document(
    operation: str,
    record: WorktreeInstanceRecord,
    git_facts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """One versioned instance document: the persisted record plus, when
    *git_facts* is supplied, freshly derived Git facts (S16.4). *operation*
    must be a member of the closed :data:`WORKTREE_JSON_OPERATIONS`
    vocabulary; *status* is the record's own lifecycle state."""
    if operation not in WORKTREE_JSON_OPERATIONS:
        raise WorktreeError(
            f"[S16] unknown document operation {operation!r}; closed vocabulary: "
            f"{', '.join(sorted(WORKTREE_JSON_OPERATIONS))}"
        )
    doc: dict[str, Any] = {
        "schema_version": WORKTREE_JSON_SCHEMA_VERSION,
        "operation": operation,
        "status": record.state,
        "instance": record.to_dict(),
    }
    if git_facts is not None:
        doc["git"] = dict(git_facts)
    return doc


def _current_git_facts(repo_root: Path, record: WorktreeInstanceRecord) -> dict[str, Any]:
    """Freshly read Git facts for one managed instance (S16.4).

    The registered path, branch/detached state and HEAD come from the CURRENT
    ``git worktree list``; dirty comes from ``git status --porcelain``. A
    record whose checkout is no longer a registered worktree, or whose status
    cannot be read, is a refusal — never a repaired or guessed value.
    """
    wt = find_worktree(repo_root, str(record.git_worktree_path))
    if wt is None:
        raise WorktreeError(
            f"[S16] instance record claims {record.git_worktree_path}, but Git "
            f"no longer registers that checkout as a worktree under {repo_root}"
        )
    status = _git(["status", "--porcelain"], wt.path)
    if status.returncode != 0:
        raise WorktreeError(
            f"[S16] could not read git status for {wt.path}: "
            f"{(status.stderr or status.stdout).strip()}"
        )
    return {
        "registered": True,
        "path": str(wt.path),
        "branch": wt.branch,
        "detached": wt.branch == "(detached)",
        "primary": wt.is_primary,
        "head": wt.head,
        "dirty": bool(status.stdout.strip()),
    }


def _refork_trunk(
    repo_root: Path, record: WorktreeInstanceRecord, onto: str | None
) -> str:
    """CIU-142: the trunk ref a refork measures against (explicit, else the
    record's own base branch, else the repo default, else ``main``)."""
    trunk = onto or record.base_branch_ref or _default_branch(repo_root) or "main"
    resolved = _git(
        ["rev-parse", "--verify", "--quiet", "--end-of-options",
         f"{trunk}^{{commit}}"],
        repo_root,
    )
    sha = resolved.stdout.strip() if resolved.returncode == 0 else ""
    if not _FULL_SHA_RE.fullmatch(sha):
        raise WorktreeError(
            f"[CIU-142] trunk ref {trunk!r} does not resolve to a commit in "
            f"{repo_root}; name it with --onto"
        )
    return trunk


def _fork_point_staleness(
    repo_root: Path, record: WorktreeInstanceRecord
) -> dict[str, Any]:
    """CIU-142: compare the recorded fork point with merge-base(trunk, HEAD).

    Read-only and best-effort: an unresolvable trunk or HEAD yields
    ``status: "unknown"`` rather than failing `inspect`.
    """
    recorded = record.fork_point_sha
    info: dict[str, Any] = {"recorded": recorded, "merge_base": None}
    try:
        trunk = _refork_trunk(repo_root, record, None)
    except WorktreeError:
        info.update(status="unknown", trunk=None)
        return info
    info["trunk"] = trunk
    base = _git(["merge-base", trunk, "HEAD"], record.git_worktree_path)
    merge_base = base.stdout.strip() if base.returncode == 0 else ""
    if not _FULL_SHA_RE.fullmatch(merge_base):
        info["status"] = "unknown"
        return info
    info["merge_base"] = merge_base
    if recorded is None:
        info["status"] = "unrecorded"
    elif recorded == merge_base:
        info["status"] = "current"
    else:
        info["status"] = "stale"
        info["remedy"] = f"ciu worktree refork {record.logical_name}"
    return info


def refork_instance(
    repo_root: Path,
    logical_name: str,
    *,
    onto: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """`ciu worktree refork LOGICAL [--onto TRUNK]` (CIU-142).

    Re-record ``fork_point_sha`` after a legitimate rebase so run-gate's
    derived base (R-35a: merge-base must equal the recorded fork point) works
    again. Refuses a dirty tree, and refuses ONLY a genuinely diverged branch —
    one where neither containment holds. Two states are legitimate (CIU-241):
    a rebased branch CONTAINS the trunk, and a LANDED branch is CONTAINED in
    the trunk, which is the ordinary end-of-life state of a merged instance.
    The recorded value is always ``merge-base(trunk, HEAD)``: the trunk after a
    rebase, the branch tip after a landing. The record schema is unchanged, so
    the previous value and the timestamp are reported in the returned document,
    not persisted. Idempotent: an already-current record is left byte-identical.
    """
    repo_root = Path(repo_root).resolve()
    with _allocation_lock(repo_root):
        record = find_instance_record(repo_root, logical_name)
        if record is None:
            raise WorktreeError(
                f"[CIU-142] no managed worktree instance named {logical_name!r} "
                f"under {repo_root}; `ciu worktree list` shows what exists."
            )
        if record.state != "ready":
            raise WorktreeError(
                f"[CIU-142] {logical_name!r} is in state {record.state!r}; "
                f"run `ciu worktree ensure {logical_name}` before re-recording "
                "its fork point"
            )
        checkout = record.git_worktree_path
        trunk = _refork_trunk(repo_root, record, onto)
        status = _git(["status", "--porcelain"], checkout)
        if status.returncode != 0:
            raise WorktreeError(
                f"[CIU-142] could not read git status for {checkout}: "
                f"{(status.stderr or status.stdout).strip()}"
            )
        if status.stdout.strip():
            raise WorktreeError(
                f"[CIU-142] {checkout} has uncommitted changes; commit or stash "
                "them before re-recording the fork point"
            )
        head = _git(
            ["rev-parse", "--verify", "--end-of-options", "HEAD^{commit}"],
            checkout,
        )
        head_sha = head.stdout.strip() if head.returncode == 0 else ""
        if not _FULL_SHA_RE.fullmatch(head_sha):
            raise WorktreeError(
                f"[CIU-142] could not resolve HEAD in {checkout}: "
                f"{(head.stderr or head.stdout).strip()}"
            )
        # Two containments are legitimate: a rebased branch contains the trunk,
        # and a LANDED branch is contained in the trunk. Only "neither" is a
        # divergence, so both facts are measured before refusing.
        trunk_in_branch = _git(
            ["merge-base", "--is-ancestor", trunk, "HEAD"], checkout
        ).returncode == 0
        branch_in_trunk = _git(
            ["merge-base", "--is-ancestor", "HEAD", trunk], checkout
        ).returncode == 0
        if not (trunk_in_branch or branch_in_trunk):
            trunk_sha = _git(
                ["rev-parse", "--verify", "--end-of-options", f"{trunk}^{{commit}}"],
                checkout,
            ).stdout.strip()
            trunk_named = (
                f"{trunk!r} ({trunk_sha})" if _FULL_SHA_RE.fullmatch(trunk_sha)
                else f"{trunk!r}"
            )
            raise WorktreeError(
                f"[CIU-142] trunk {trunk_named} and HEAD {head_sha} in {checkout} "
                f"are diverged: {trunk!r} is not an ancestor of HEAD, and HEAD "
                f"is not an ancestor of {trunk!r}. Neither containment holds, "
                "so the branch was neither rebased onto nor landed in the "
                "trunk; rebase it onto the trunk (or merge the trunk into "
                "it), then re-run refork"
            )
        base = _git(["merge-base", trunk, "HEAD"], checkout)
        new_fork = base.stdout.strip() if base.returncode == 0 else ""
        if not _FULL_SHA_RE.fullmatch(new_fork):
            raise WorktreeError(
                f"[CIU-142] could not compute merge-base({trunk}, HEAD) in {checkout}"
            )
        previous = record.fork_point_sha
        changed = previous != new_fork
        if changed:
            record = replace(record, fork_point_sha=new_fork)
            _write_instance_record(record)
    doc = build_instance_document("refork", record)
    doc["refork"] = {
        "trunk": trunk,
        "previous_fork_point_sha": previous,
        "fork_point_sha": new_fork,
        "changed": changed,
        "at_utc": _utc_stamp(now or _utc_now()),
    }
    return doc


def inspect_instance(repo_root: Path, logical_name: str) -> dict[str, Any]:
    """Build the ``ciu worktree inspect LOGICAL --json`` document (S16.4).

    No logical record is a refusal; a record whose Git facts cannot be read
    truthfully is a refusal. Never a stale-record-only result.
    """
    repo_root = Path(repo_root).resolve()
    record = find_instance_record(repo_root, logical_name)
    if record is None:
        raise WorktreeError(
            f"[S16] no managed worktree instance named {logical_name!r} under "
            f"{repo_root}; `ciu worktree list` shows what exists."
        )
    doc = build_instance_document(
        "inspect", record, _current_git_facts(repo_root, record)
    )
    # CIU-142: name a spent fork point and its remedy; additive key.
    doc["fork_point"] = _fork_point_staleness(repo_root, record)
    return doc


def list_instances(repo_root: Path) -> dict[str, Any]:
    """Build the ``ciu worktree list --json`` document: every managed
    instance with its freshly derived Git facts, in git's own order."""
    repo_root = Path(repo_root).resolve()
    instances = [
        build_instance_document(
            "inspect", record, _current_git_facts(repo_root, record)
        )
        for record in list_instance_records(repo_root)
    ]
    return {
        "schema_version": WORKTREE_JSON_SCHEMA_VERSION,
        "operation": "list",
        "status": "ready",
        "instances": instances,
    }


def remove_document(
    repo_root: Path,
    name: str,
    *,
    yes: bool = False,
    force: bool = False,
    keep_branch: bool = False,
    delete_branch: bool = False,
    root_escalation: str | tuple[str, ...] | list[str] | None = None,
    discard_protected_state: str | tuple[str, ...] | list[str] | None = None,
    discard_changes: str | tuple[str, ...] | list[str] | None = None,
    json_output: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run clean-then-remove and return its versioned lifecycle report."""
    repo_root = Path(repo_root).resolve()
    phase_report: dict[str, Any] = {}
    details: dict[str, Any] = {}
    try:
        removed_path = remove(
            repo_root, name, yes=yes, force=force,
            keep_branch=keep_branch, delete_branch=delete_branch,
            root_escalation=root_escalation, _json_output=json_output,
            dry_run=dry_run,
            discard_protected_state=discard_protected_state,
            discard_changes=discard_changes,
            _phase_report=phase_report, _details=details,
        )
    except WorktreeRemovalError as exc:
        exc.document = {
            "schema_version": WORKTREE_JSON_SCHEMA_VERSION,
            "operation": "remove",
            "status": "failed",
            "phase_report": exc.phase_report,
            "error": str(exc),
        }
        record = details.get("record")
        if record is not None:
            exc.document["instance"] = record.to_dict()
        for key in (
            "branch", "ignored_state", "discarded_state", "removed_by_clean",
            "discarded_changes", "uncommitted_changes",
            "privileged_retry", "resumed",
        ):
            if key in details:
                exc.document[key] = details[key]
        branch = exc.document.get("branch")
        if branch is not None and branch.get("outcome") == "deleted":
            branch_phase = exc.phase_report["phases"].get("branch_removal")
            if branch_phase != "deleted":
                branch["outcome"] = "failed" if branch_phase == "failed" else "not-deleted"
                branch["reason"] = (
                    "branch removal was attempted but failed; the reported tip is "
                    "the pre-cleanup tip"
                    if branch_phase == "failed" else
                    "removal stopped before branch deletion; the ref was not changed"
                )
        raise
    if dry_run:
        return {
            "schema_version": WORKTREE_JSON_SCHEMA_VERSION,
            "operation": "remove",
            "status": "dry-run",
            "removed_path": str(removed_path),
            "branch": details["branch"],
            "ignored_state": details["ignored_state"],
            "uncommitted_changes": details["uncommitted_changes"],
            **details["dry_run"],
        }
    doc: dict[str, Any] = {
        "schema_version": WORKTREE_JSON_SCHEMA_VERSION,
        "operation": "remove",
        "status": "removed",
        "removed_path": str(removed_path),
        "phase_report": phase_report,
        "branch": details["branch"],
        "ignored_state": details["ignored_state"],
        "discarded_state": details["discarded_state"],
        "removed_by_clean": details["removed_by_clean"],
        "discarded_changes": details["discarded_changes"],
    }
    for key in ("privileged_retry", "resumed"):
        if key in details:
            doc[key] = details[key]
    record = details.get("record")
    if record is not None:
        doc["instance"] = record.to_dict()
    return doc


def _lease_duration_hours(text: str) -> float:
    """Parse one ``--extend`` duration into hours (S16.9).

    Reuses the codebase's ONE duration grammar (``deploy.parse_duration_seconds``,
    the strict form of what ``deploy._seconds`` has always accepted: ``24h``,
    ``90m``, ``3600``) rather than inventing a second spelling. The import is
    lazy because ``deploy`` imports this module.
    """
    from . import deploy as deploy_mod

    try:
        seconds = deploy_mod.parse_duration_seconds(text)
    except ValueError as exc:
        raise WorktreeError(f"[S16.9] invalid lease duration {text!r}: {exc}") from exc
    if seconds <= 0:
        raise WorktreeError(
            f"[S16.9] lease duration must be positive, got {text!r}"
        )
    return seconds / 3600.0


def apply_lease(
    repo_root: Path,
    logical_name: str,
    *,
    extend: str | None = None,
    perpetual: bool = False,
    release: bool = False,
    now: datetime | None = None,
) -> WorktreeInstanceRecord:
    """`ciu worktree lease LOGICAL (--extend D | --perpetual | --release)`.

    The explicit operator verb behind S16.9. It touches the RECORD only: it
    runs no Docker query and does not care whether the instance is currently
    up. Extending or releasing a claim on a stopped instance is exactly as
    meaningful as on a running one — the lease describes ownership of the
    instance's resources, not their current run state.

    *now* mirrors `acquire_lease`/`make_lease_perpetual`'s own optional
    override (CIU-76): absent, both fall back to real wall-clock time as
    always; a caller (a test freezing a fixture clock) can pin the instant
    the acquire/renew/perpetual math runs against, rather than letting it
    silently race the real clock. `--release` ignores it — releasing a lease
    is not time-based.
    """
    repo_root = Path(repo_root).resolve()
    if sum((extend is not None, perpetual, release)) != 1:
        raise WorktreeError(
            "[S16.9] `ciu worktree lease` needs exactly one of --extend "
            "DURATION, --perpetual or --release"
        )
    with _allocation_lock(repo_root):
        # Re-read only after acquiring the same lock as create/ensure. A lease
        # update built from an allocating snapshot must not overwrite the
        # ready transition, cleared overlay marker, or network evidence.
        record = find_instance_record(repo_root, logical_name)
        if record is None:
            raise WorktreeError(
                f"[S16.9] no managed worktree instance named {logical_name!r} under "
                f"{repo_root}; `ciu worktree list` shows what exists."
            )
        if release:
            # Unconditional, unlike the teardown-driven clear: the operator asked
            # for "claims nothing", so the record says so even if it said so
            # already (and a v1 record is normalized to v2 by that statement).
            updated = release_lease(record)
        else:
            instance_id = record.instance_id or _runtime_identity(record.ciu_root)[0]
            holder = lease_holder(instance_id)
            updated = (
                make_lease_perpetual(record, holder=holder, now=now)
                if perpetual
                else acquire_lease(
                    record, ttl_hours=_lease_duration_hours(str(extend)),
                    holder=holder, now=now,
                )
            )
        _write_instance_record(updated)
        _sync_shared_lease(updated.ciu_root, updated.lease)
        return updated


def capabilities_document() -> dict[str, Any]:
    """The versioned, closed capability allowlist (S16.5 / D-009). Only
    machine contracts shipped in THIS release are advertised."""
    return {
        "schema_version": CAPABILITIES_SCHEMA_VERSION,
        "capabilities": sorted(WORKTREE_CAPABILITIES),
    }


# ---------------------------------------------------------------------------
# S16.8 — worktree BRANCH hygiene (CIU-25, git half): survey + prune
# ---------------------------------------------------------------------------

# 3 widens the closed category vocabulary with the two ignored-state outcomes.
# Strict consumers refuse unknown members fail-closed, so a widened
# vocabulary is a schema bump — the same rule S17.3's provenance document
# follows when verdicts widen.
BRANCHES_SCHEMA_VERSION = 4

# Closed category vocabulary. Every local branch collapses into exactly one:
#   base          — the branch the survey is measured against (never touched)
#   mainline      — the repository's DEFAULT branch (origin/HEAD's target;
#                   policy fallback: literally "main"/"master" when origin/HEAD
#                   is unresolvable) — never pruned even when the survey runs
#                   against another base: "clean up merged branches" can never
#                   mean deleting a mainline
#   current       — somebody's working context, even when merged: the PRIMARY
#                   checkout's branch OR the branch of the checkout this
#                   command was INVOKED FROM (ciu-P28: pruning the invoking
#                   checkout removed the operator's own cwd out from under the
#                   loop, so the next git call raised and the whole prune
#                   aborted with no document — see prune_branches)
#   managed-instance — its checkout carries a CIU-managed instance record, at
#                   ANY lifecycle state. NEVER removed here: the git-half prune
#                   does a bare `git worktree remove`, and removing a managed
#                   checkout without `ciu clean` FIRST destroys the rendered
#                   config that tells CIU what to clean, orphaning
#                   containers/volumes/networks and stranding root-owned vol-*
#                   directories no unprivileged operator can delete
#                   (ciu-P28 / see remove()). Dispose with `ciu worktree rm`.
#   prunable      — fully merged into base AND (no checkout, or a clean,
#                   non-primary, non-invoking, unmanaged checkout) with no
#                   protected ignored state
#   merged-dirty  — merged but its checkout carries uncommitted changes;
#                   decide by hand what to do with the dirt first
#   merged-protected — merged and clean, but carries protected ignored state
#   merged-ignored-unknown — ignored state could not be enumerated; never prune
#   unmerged      — has commits not in base → keep; attributes inform the decision
BRANCH_CATEGORIES = (
    "base", "mainline", "current", "managed-instance",
    "prunable", "merged-dirty", "merged-protected",
    "merged-ignored-unknown", "unmerged",
)

_MAINLINE_FALLBACKS = ("main", "master")
_IGNORED_STATE_MAX_PATHS = 10_000
_IGNORED_STATE_MAX_FILES = 10_000
_IGNORED_STATE_MAX_BYTES = 1_073_741_824
_IGNORED_STATE_MAX_TOTAL_ENTRIES = 100_000
_PERMISSION_RETRY_WALK_MAX_ENTRIES = 100_000
_REGENERABLE_IGNORED_NAMES = frozenset({
    "ciu.env", "ciu.instance.generated.toml", WORKTREE_INSTANCE_RECORD,
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
})


def _ignored_state_group(relative: str) -> tuple[str, str]:
    """Return the visible ignored entry and its evidence-backed class."""
    parts = PurePosixPath(relative.rstrip("/")).parts
    if not parts or PurePosixPath(relative).is_absolute() or ".." in parts:
        raise WorktreeError(f"[S16.8] Git returned an unsafe ignored path {relative!r}")
    try:
        assay_index = parts.index(".assay")
    except ValueError:
        assay_index = -1
    if assay_index >= 0:
        return "/".join(parts[: assay_index + 1]), "protected"
    volume_index = next(
        (index for index, part in enumerate(parts) if part.startswith("vol-")),
        -1,
    )
    if volume_index >= 0:
        return "/".join(parts[: volume_index + 1]), "protected"
    if parts[0] in _REGENERABLE_IGNORED_NAMES:
        return parts[0], "regenerable"
    for index, part in enumerate(parts):
        if part in _REGENERABLE_IGNORED_NAMES:
            return "/".join(parts[: index + 1]), "regenerable"
    return parts[0], "unclassified"


def _measure_ignored_entry(
    checkout: Path, relative: str, total_budget: list[int] | None = None,
) -> tuple[int, int, bool, str | None, bool]:
    """Measure ignored content without following symlinks and with hard caps.

    ``total_budget`` is shared by all ignored roots in one checkout inventory.
    It counts every visited filesystem entry, including directories, so many
    tiny ignored roots cannot multiply the per-entry cap into an unbounded walk.
    """
    root = checkout / Path(*PurePosixPath(relative).parts)
    pending = [root]
    file_count = 0
    byte_count = 0
    capped = False
    protected_descendant = False
    try:
        while pending:
            if total_budget is not None and total_budget[0] <= 0:
                capped = True
                break
            path = pending.pop()
            if total_budget is not None:
                total_budget[0] -= 1
            if path != root and (
                path.name == ".assay" or path.name.startswith("vol-")
            ):
                protected_descendant = True
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                with os.scandir(path) as children:
                    for child in children:
                        if len(pending) + file_count >= _IGNORED_STATE_MAX_FILES:
                            capped = True
                            break
                        pending.append(Path(child.path))
                if capped:
                    break
                continue
            file_count += 1
            byte_count += path.lstat().st_size
            if byte_count > _IGNORED_STATE_MAX_BYTES:
                byte_count = _IGNORED_STATE_MAX_BYTES
                capped = True
            if file_count >= _IGNORED_STATE_MAX_FILES:
                capped = capped or bool(pending)
                break
    except OSError as exc:
        return 0, 0, True, f"{type(exc).__name__}: {exc}", protected_descendant
    return file_count, byte_count, capped, None, protected_descendant


def _ignored_state_summary(checkout: Path) -> list[dict[str, Any]]:
    """List ignored entries with bounded size facts; errors remain distinct."""
    result = _git(
        ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
        checkout,
    )
    if result.returncode != 0:
        reason = (result.stderr or result.stdout).strip()
        raise WorktreeError(
            f"[S16.8] could not enumerate ignored state in {checkout}: {reason}"
        )
    if len(result.stdout.encode("utf-8", errors="surrogateescape")) > 1_048_576:
        raise WorktreeError(
            f"[S16.8] ignored-state listing in {checkout} exceeds the 1 MiB limit"
        )
    raw_paths = [value.rstrip("/") for value in result.stdout.split("\0") if value]
    if len(raw_paths) > _IGNORED_STATE_MAX_PATHS:
        raise WorktreeError(
            f"[S16.8] ignored-state listing in {checkout} exceeds the "
            f"{_IGNORED_STATE_MAX_PATHS}-path limit"
        )
    paths = sorted(set(raw_paths), key=lambda value: (value.count("/"), value))
    roots: list[str] = []
    for relative in paths:
        if not any(relative.startswith(parent + "/") for parent in roots):
            roots.append(relative)

    grouped: dict[str, dict[str, Any]] = {}
    total_budget = [_IGNORED_STATE_MAX_TOTAL_ENTRIES]
    for relative in roots:
        display_path, entry_class = _ignored_state_group(relative)
        file_count, byte_count, capped, size_error, protected_descendant = (
            _measure_ignored_entry(checkout, relative, total_budget)
        )
        if protected_descendant or capped or size_error is not None:
            entry_class = "protected"
        protected_reason = None
        if entry_class == "protected":
            if size_error is not None:
                protected_reason = "unreadable"
            elif capped:
                protected_reason = "walk-capped"
            elif protected_descendant:
                protected_reason = "descendant"
            else:
                protected_reason = "name"
        current = grouped.get(display_path)
        if current is None:
            current = {
                "path": display_path,
                "class": entry_class,
                "file_count": 0,
                "bytes": 0,
                "capped": False,
            }
            grouped[display_path] = current
        elif current["class"] != entry_class:
            if current["class"] == "protected" or entry_class == "protected":
                current["class"] = "protected"
            else:
                raise WorktreeError(
                    f"[S16.8] ignored entry {display_path!r} has conflicting classes"
                )
        if protected_reason is not None:
            reason_priority = {
                "name": 1, "descendant": 2, "walk-capped": 3, "unreadable": 4,
            }
            old_reason = current.get("protected_reason")
            if old_reason is None or reason_priority[protected_reason] > reason_priority[old_reason]:
                current["protected_reason"] = protected_reason
        if size_error is not None:
            current["file_count"] = 0
            current["bytes"] = 0
            current["capped"] = True
            current["size_error"] = size_error
        elif "size_error" not in current:
            current["file_count"] += file_count
            current["bytes"] = min(
                _IGNORED_STATE_MAX_BYTES, current["bytes"] + byte_count
            )
            current["capped"] = current["capped"] or capped or (
                current["bytes"] == _IGNORED_STATE_MAX_BYTES
            )
    return [grouped[path] for path in sorted(grouped)]


def _format_ignored_state_item(item: dict[str, Any]) -> str:
    """Render one measured or unreadable ignored-state group."""
    reason = (
        f", reason={item['protected_reason']}"
        if item.get("protected_reason") is not None else ""
    )
    if item.get("size_error"):
        return (
            f"{item['path']} ({item['class']}{reason}, size unavailable: "
            f"{item['size_error']})"
        )
    return (
        f"{item['path']} ({item['class']}{reason}, {item['file_count']} file(s), "
        f"{item['bytes']} bytes)"
    )


_IGNORED_RUN_CACHE_NAMES = frozenset({
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
})


def _is_run_cache_ignored_entry(display_path: str) -> bool:
    """True for a cache that CIU's OWN child runs write into a checkout."""
    return any(part in _IGNORED_RUN_CACHE_NAMES for part in display_path.split("/"))


def _ignored_state_changes(
    initial: list[dict[str, Any]],
    latest: list[dict[str, Any]],
    *,
    checkout: Path,
    record: WorktreeInstanceRecord | None,
) -> list[str]:
    """The ignored entries that changed under the initial inventory (CIU-229).

    `rm` re-reads the inventory after `ciu clean` ran in this same operation,
    and that child `ciu` process WRITES into the checkout it cleans (interpreter
    bytecode caches). Those entries are regenerable, CIU-owned, and can hold no
    user data, so their appearance or growth is not a change a removal must
    review. Everything else — a new entry, one that BECAME protected, growth,
    newly unreadable sizing, a newly capped walk — is reported BY PATH, so the
    refusal names what changed instead of leaving the operator to compare two
    inventories. Removal-only changes (an entry clean deleted) stay allowed, as
    does protected state that became unclassified, exactly as before.
    """
    initial_by_path = {item["path"]: item for item in initial}
    lease_record_path = None
    if record is not None and record.lease is not None:
        # `_worktree_change_paths` has already established that this record
        # belongs to the checkout; a violated invariant must fail closed here.
        lease_record_path = record.record_path.relative_to(checkout).as_posix()

    changes: list[str] = []
    for item in latest:
        if _is_run_cache_ignored_entry(item["path"]):
            continue
        previous = initial_by_path.get(item["path"])
        if previous is None:
            changes.append(f"{item['path']} (new {item['class']} entry)")
            continue
        if item["class"] == "protected" and previous["class"] != "protected":
            changes.append(f"{item['path']} (became protected)")
            continue
        if item.get("size_error") and not previous.get("size_error"):
            changes.append(f"{item['path']} (became unreadable)")
            continue
        if item["file_count"] > previous["file_count"]:
            changes.append(
                f"{item['path']} ({previous['file_count']} -> "
                f"{item['file_count']} file(s))"
            )
            continue
        is_lease_record = (
            item["path"] == lease_record_path and item["class"] == "regenerable"
        )
        if not is_lease_record and item["bytes"] > previous["bytes"]:
            changes.append(
                f"{item['path']} ({previous['bytes']} -> {item['bytes']} bytes)"
            )
            continue
        if item["capped"] and not previous["capped"]:
            changes.append(f"{item['path']} (walk capped)")
    return changes


def _ignored_state_removed_by_clean(
    initial: list[dict[str, Any]], latest: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return complete ignored entries present before clean and absent after."""
    latest_paths = {item["path"] for item in latest}
    return [dict(item) for item in initial if item["path"] not in latest_paths]


def _format_changed_paths(paths: list[str]) -> str:
    """Keep refusal diagnostics readable while preserving full JSON evidence."""
    if len(paths) <= 20:
        return ", ".join(paths)
    return (
        f"{', '.join(paths[:20])} (showing first 20 of {len(paths)} total paths)"
    )


def _physical_checkout_for_identity_clean(
    ciu_root: Path, instance_id: str,
) -> Path:
    """Resolve the same physical owner path used to stamp Docker labels."""
    from .workspace_env import (
        WorkspaceEnvError,
        _detect_physical_repo_root,
        read_generated_facts,
    )

    try:
        detected = _detect_physical_repo_root(ciu_root)
        facts = read_generated_facts(ciu_root, allow_repair=False)
    except (OSError, WorkspaceEnvError) as exc:
        raise WorktreeError(
            f"[CIU-151] could not resolve the physical owner path for {ciu_root}: {exc}"
        ) from exc

    recorded_physical = facts.get("physical_repo_root")
    if not recorded_physical:
        return detected
    recorded_logical = facts.get("repo_root")
    if (
        not recorded_logical
        or os.path.normpath(recorded_logical) != os.path.normpath(str(ciu_root.resolve()))
        or facts.get("instance_id") != instance_id
    ):
        raise WorktreeError(
            f"[CIU-151] generated facts in {ciu_root} do not match the recorded "
            "checkout root and instance identity"
        )
    if (
        not os.path.isabs(recorded_physical)
        or os.path.normpath(recorded_physical) != os.path.normpath(str(detected))
    ):
        raise WorktreeError(
            f"[CIU-151] generated physical root {recorded_physical!r} in {ciu_root} "
            f"does not match the resolved physical root {detected}"
        )
    return Path(recorded_physical)


def _worktree_change_paths(
    checkout: Path, record: WorktreeInstanceRecord | None,
) -> list[str]:
    """Read tracked and non-ignored untracked paths, allowing only CIU's record."""
    result = _git(
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"], checkout
    )
    if result.returncode != 0:
        raise WorktreeError(
            f"[S16] could not inspect uncommitted changes in {checkout}: "
            f"{(result.stderr or result.stdout).strip()}"
        )
    record_path: str | None = None
    if record is not None:
        try:
            record_path = record.record_path.relative_to(checkout).as_posix()
        except ValueError as exc:
            raise WorktreeError(
                f"[S16] CIU record {record.record_path} is outside checkout {checkout}"
            ) from exc

    raw_entries = [entry for entry in result.stdout.split("\0") if entry]
    paths: list[str] = []
    index = 0
    while index < len(raw_entries):
        entry = raw_entries[index]
        status, path = entry[:2], entry[3:]
        index += 1
        if status == "??" and path == record_path:
            continue
        paths.append(path)
        if "R" in status or "C" in status:
            if index < len(raw_entries):
                paths.append(raw_entries[index])
                index += 1
    return sorted(set(paths))


def _default_branch(repo_root: Path) -> str | None:
    """The repo's default branch: origin/HEAD's target, else None."""
    res = _git(["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], repo_root)
    if res.returncode == 0:
        return res.stdout.strip().removeprefix("origin/")
    return None


def _resolve_base_branch(repo_root: Path, base: str) -> str:
    """Verify *base* names a LOCAL BRANCH; refuse loudly otherwise.

    A local branch is required — not a SHA, not a remote-tracking ref —
    because classification and the destructive prune reason about branch
    NAMES against this anchor. Accepting `--base <SHA>` let the branch whose
    tip WAS that SHA classify as prunable and get deleted: the survey's own
    anchor removed by its own prune (review finding).
    """
    res = _git(
        ["rev-parse", "--verify", "--quiet", f"refs/heads/{base}"], repo_root
    )
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.8] --base {base!r} does not name a LOCAL BRANCH in {repo_root} "
            "(SHAs and remote-tracking refs are refused — the prune reasons "
            "about branch names). Pass e.g. `ciu worktree branches --base main`."
        )
    return base


def _is_ancestor(repo_root: Path, ancestor_ref: str, descendant_ref: str) -> bool:
    res = _git(
        ["merge-base", "--is-ancestor", ancestor_ref, descendant_ref], repo_root
    )
    return res.returncode == 0


def _prune_base_sanity(repo_root: Path, base: str) -> None:
    """Refuse `-y` when the base is not contained in any checkout's HEAD.

    Git's `branch -d` judges mergedness against HEAD/upstream, NOT against an
    arbitrary --base. Pruning a base no checkout contains could remove linked
    checkouts while `branch -d` then refuses every branch — half-pruned state
    reported as success (the reproduced review BLOCKER). The survey answers
    any base; the DESTRUCTIVE pass demands one git itself agrees with.
    """
    base_sha = _git(["rev-parse", "--verify", f"refs/heads/{base}"], repo_root)
    assert base_sha.returncode == 0  # _resolve_base_branch already ran
    base_tip = base_sha.stdout.strip()

    safeties: list[str] = []
    for wt in list_worktrees(repo_root):
        if wt.is_primary and wt.branch != "(detached)":
            safeties.append(wt.branch)
    default = _default_branch(repo_root)
    if default:
        safeties.append(default)

    for head in dict.fromkeys(safeties):
        head_sha = _git(["rev-parse", "--verify", f"refs/heads/{head}"], repo_root)
        if head_sha.returncode == 0 and base_tip == head_sha.stdout.strip():
            return  # the base IS a working HEAD
        if _is_ancestor(repo_root, base_tip, head):
            return
    raise WorktreeError(
        f"[S16.8] --base {base!r} is not contained in any checkout's HEAD or "
        "origin/HEAD. Pruning against it could remove checkouts while Git then "
        "refuses the branch deletions (its mergedness rule uses HEAD/upstream, "
        "not --base) — leaving half-removed state. Survey only, or pass the "
        "branch your work actually merges target (e.g. the mainline)."
    )


def _branch_facts(repo_root: Path, base: str) -> list[dict[str, Any]]:
    """Per-local-branch facts, batched through for-each-ref/rev-list."""
    fmt = "%(refname:short)%00%(objectname:short)%00%(committerdate:iso-strict)%00%(contents:subject)"
    res = _git(["for-each-ref", "refs/heads", "--format", fmt], repo_root)
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.8] git for-each-ref failed: {(res.stderr or res.stdout).strip()}"
        )
    facts: list[dict[str, Any]] = []
    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        name, sha, date, subject = (line.split("\x00", 3) + ["", "", "", ""])[:4]
        # ahead/behind in ONE call: left = base-only commits (behind),
        # right = branch-only commits (ahead).
        lr = _git(["rev-list", "--count", "--left-right", f"{base}...{name}"], repo_root)
        ahead = behind = -1
        if lr.returncode == 0 and "\t" in lr.stdout:
            behind_s, ahead_s = lr.stdout.split()
            behind, ahead = int(behind_s), int(ahead_s)
        diff = _git(["diff", "--name-only", f"{base}...{name}"], repo_root)
        changed_files = (
            len([ln for ln in diff.stdout.splitlines() if ln.strip()])
            if diff.returncode == 0 else -1
        )
        facts.append({
            "name": name,
            "head": sha,
            "last_commit_at": date,
            "last_commit_subject": subject,
            "ahead": ahead,
            "behind": behind,
            "changed_files": changed_files,
            # merged = zero branch-only commits
            "merged": ahead == 0,
        })
    return facts


def branch_hygiene(repo_root: Path, *, base: str = "main") -> dict[str, Any]:
    """Build the ``ciu worktree branches`` document (S16.8 / CIU-25).

    A GROUNDED staleness survey — never age-based, never process-based: a
    branch is prunable only when Git itself proves nothing would be lost
    (zero commits not in *base*) AND any checkout of it is clean. Attributes
    (#changed files vs the merge-base, ahead/behind, last-commit age, ciu
    instance linkage) are surfaced so a human can rule on the rest.
    """
    repo_root = Path(repo_root).resolve()
    _resolve_base_branch(repo_root, base)
    facts = _branch_facts(repo_root, base)
    worktrees = list_worktrees(repo_root)
    checkout_map: dict[str, list[Path]] = {}
    # Checkouts that are somebody's working context RIGHT NOW and are
    # therefore never a removal candidate this run: the primary, and the
    # checkout this command was invoked from. The invoking one is load-bearing
    # (ciu-P28): its branch used to classify `prunable`, so `-y` removed the
    # operator's own cwd mid-loop and every following `git` call raised.
    guarded_paths: set[Path] = {git_toplevel(repo_root).resolve()}
    for wt in worktrees:
        checkout_map.setdefault(wt.branch, []).append(wt.path)
        if wt.is_primary:
            guarded_paths.add(wt.path.resolve())
    registry = _scan_instance_records(repo_root)
    _warn_registry_problems(registry.problems)
    records = {r.git_worktree_path.resolve(): r for r in registry.records}
    untrusted_paths = {
        problem.worktree_path.resolve() for problem in registry.problems
    }
    default_branch = _default_branch(repo_root)

    branches: list[dict[str, Any]] = []
    for fact in facts:
        name = fact["name"]
        checkouts = sorted(str(p) for p in checkout_map.get(name, []))
        checkout: str | None = checkouts[0] if checkouts else None
        dirty = False
        ignored_state: list[dict[str, Any]] | None = None
        ignored_state_error: str | None = None
        if checkout:
            st = _git(["status", "--porcelain"], Path(checkout))
            dirty = st.returncode != 0 or bool(st.stdout.strip())
            try:
                ignored_state = _ignored_state_summary(Path(checkout))
            except WorktreeError as exc:
                ignored_state_error = str(exc)
        record = (
            records.get(Path(checkout).resolve()) if checkout else None
        )
        ciu_instance = (
            {"logical_name": record.logical_name, "state": record.state}
            if record is not None else None
        )

        if name == base:
            # exact name only: "feature/main" is a real branch with its own
            # work, never the anchor (review finding — endswith misfiled it
            # into base, hiding it from every actionable category)
            category = "base"
        elif name == default_branch or (
            default_branch is None and name in _MAINLINE_FALLBACKS
        ):
            # Never prune a mainline, even when the survey runs against
            # another base and the mainline happens to be fully merged.
            category = "mainline"
        elif checkout and Path(checkout).resolve() in guarded_paths:
            # The primary checkout's branch — and the INVOKING checkout's —
            # are somebody's working context: even when merged, removing one
            # would yank a live workspace (the invoking one, the very cwd the
            # rest of the prune loop still needs).
            category = "current"
        elif ciu_instance is not None:
            # A CIU-managed checkout is disposed of by `ciu worktree rm`
            # (clean-then-remove), never by this git-half prune's bare
            # `git worktree remove` — see the vocabulary comment above.
            category = "managed-instance"
        elif checkout and Path(checkout).resolve() in untrusted_paths:
            # A record that cannot be parsed or cross-checked still means CIU
            # may own this checkout. Preserve it for `ciu worktree rm` or
            # explicit operator repair; git pruning cannot prove it safe.
            category = "managed-instance"
        elif fact["merged"]:
            if checkout and dirty:
                category = "merged-dirty"
            elif ignored_state_error is not None:
                category = "merged-ignored-unknown"
            elif ignored_state and any(
                entry["class"] == "protected" for entry in ignored_state
            ):
                category = "merged-protected"
            else:
                category = "prunable"
        else:
            category = "unmerged"

        branches.append({
            **fact,
            "category": category,
            "checkout": checkout,
            "dirty": dirty,
            "ciu_instance": ciu_instance,
            **({"ignored_state": ignored_state} if checkout else {}),
            **(
                {"ignored_state_error": ignored_state_error}
                if ignored_state_error is not None else {}
            ),
        })

    branches.sort(key=lambda b: (b["category"], b["name"]))
    counts = {c: sum(1 for b in branches if b["category"] == c) for c in BRANCH_CATEGORIES}
    prunable_n = counts["prunable"]
    hint = (
        f"{prunable_n} branch(es) are fully merged, have no tracked or "
        "untracked changes, and have no protected ignored state; ignored "
        "entries that `-y` will delete are listed per branch. re-run with "
        "-y/--yes to prune them."
    ) if prunable_n else "nothing prunable."
    managed_n = counts["managed-instance"]
    if managed_n:
        # Name the escape hatch: -y deliberately refuses these, so the
        # operator must be told which command DOES dispose of them safely.
        hint += (
            f" {managed_n} branch(es) carry a CIU-managed instance and are "
            "never pruned here — dispose of each with `ciu worktree rm NAME`, "
            "which runs `ciu clean` BEFORE removing the checkout."
        )
    if registry.problems:
        hint += (
            f" {len(registry.problems)} sibling record(s) were unreadable or "
            "inconsistent; their branches are protected from pruning."
        )
    return {
        "schema_version": BRANCHES_SCHEMA_VERSION,
        "operation": "branches",
        "status": "survey",
        "base": base,
        "counts": counts,
        "hint": hint,
        "branches": branches,
    }


def _prune_candidate_refusal(git_root: Path, name: str) -> str:
    """Why ``git branch -d NAME`` would refuse, read-only, or ``""``.

    Both arms exist because ``git worktree remove`` runs FIRST: a refusal
    discovered by ``branch -d`` is discovered when the checkout is already
    gone — the half-pruned state the reviews reproduced. Git's own deletion
    rule is "contained in the upstream, else contained in HEAD", and *git_root*
    is the PRIMARY worktree, so ``HEAD`` here is exactly the HEAD the real
    ``branch -d`` will judge against (ciu-P28: it used to be the INVOKING
    checkout's HEAD, which falsely reported merged branches "not fully
    merged" — after destroying their checkouts).
    """
    tip = _git(["rev-parse", "--verify", f"refs/heads/{name}"], git_root)
    up = _git(["rev-parse", "--verify", "--quiet", f"{name}@{{upstream}}"], git_root)
    if up.returncode == 0:
        if tip.returncode == 0 and not _is_ancestor(
            git_root, tip.stdout.strip(), up.stdout.strip()
        ):
            return (
                "tracks an upstream that does not contain it — git branch -d "
                "would refuse after the checkout was gone; reconcile the "
                "upstream first"
            )
        return ""  # upstream contains it: git deletes regardless of HEAD
    if tip.returncode == 0 and not _is_ancestor(git_root, tip.stdout.strip(), "HEAD"):
        return (
            "not contained in the PRIMARY checkout's HEAD, which is the HEAD "
            "`git branch -d` judges against — it would refuse after the "
            "checkout was gone; merge it there (or into an upstream) first"
        )
    return ""


def prune_branches(
    repo_root: Path,
    *,
    base: str = "main",
    yes: bool = False,
    discard_protected_state: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Remove prunable branches plus exact protected-state dispositions.

    Every destructive git command runs from the PRIMARY worktree, never from
    the invoking checkout: ``git branch -d`` judges mergedness against the
    HEAD of the worktree it runs in, so invoking from a linked checkout that
    was behind used to report fully-merged branches as "not fully merged"
    while destroying their checkouts anyway (ciu-P28). It also means the
    prune's own cwd is a checkout no candidate can remove.

    Removal order per branch: the read-only refusal pre-checks
    (:func:`_prune_candidate_refusal`), then ``git worktree remove`` (Git
    re-verifies cleanliness and refuses dirt — belt to our braces), then
    ``git branch -d`` (Git re-verifies mergedness). A refusal ANYWHERE — a
    non-zero exit or an unexpected raise — moves that branch to *failed* WITH
    the reason and the prune continues to the remaining candidates; nothing
    escapes the loop, so a document is always returned. The overall status is
    ``pruned`` only when every prunable branch was removed. Without *yes* no
    side effect happens: the caller gets the survey with an explicit hint.
    """
    if isinstance(discard_protected_state, str):
        discard_names = [discard_protected_state]
    else:
        discard_names = list(discard_protected_state)
    if len(set(discard_names)) != len(discard_names):
        raise WorktreeError("[S16.8] --discard-protected-state branch names must be unique")
    survey = branch_hygiene(repo_root, base=base)
    by_name = {branch["name"]: branch for branch in survey["branches"]}
    for name in discard_names:
        if not name or name == "all" or name not in by_name:
            raise WorktreeError(
                f"[S16.8] --discard-protected-state requires an exact local branch; "
                f"{name!r} does not name one"
            )
        if by_name[name]["category"] != "merged-protected":
            raise WorktreeError(
                f"[S16.8] branch {name!r} is not a clean merged branch with "
                "protected ignored state; nothing is authorized for discard"
            )
    authorized = set(discard_names)
    candidates = [
        branch for branch in survey["branches"]
        if branch["category"] == "prunable"
        or (branch["category"] == "merged-protected" and branch["name"] in authorized)
    ]
    skipped = [
        {
            "branch": branch["name"],
            "reason": (
                "protected ignored state"
                if branch["category"] == "merged-protected"
                else "ignored state could not be enumerated"
            ),
        }
        for branch in survey["branches"]
        if branch["category"] in {"merged-protected", "merged-ignored-unknown"}
        and branch["name"] not in authorized
    ]
    if not yes:
        # branch_hygiene's hint already says what -y would do; a survey is
        # side-effect-free by construction.
        return survey

    # BLOCKER fix (review): the destructive pass demands a base git itself
    # agrees with, BEFORE anything is touched.
    _prune_base_sanity(repo_root, base)

    repo_root = Path(repo_root).resolve()
    git_root = primary_worktree_root(repo_root)
    removed: list[str] = []
    failed: list[dict[str, str]] = []
    discarded: list[dict[str, Any]] = []
    for branch in candidates:
        name = branch["name"]
        try:
            failure = ""
            current_state: list[dict[str, Any]] | None = None
            if branch["checkout"]:
                try:
                    current_state = _ignored_state_summary(Path(branch["checkout"]))
                except WorktreeError as exc:
                    failure = f"ignored state could not be enumerated before removal: {exc}"
                if not failure and current_state != branch.get("ignored_state"):
                    failure = "ignored state changed since the survey; review it and retry"
            if not failure:
                failure = _prune_candidate_refusal(git_root, name)
            if not failure and branch["checkout"]:
                res = _git(["worktree", "remove", branch["checkout"]], git_root)
                if res.returncode != 0:
                    failure = (res.stderr or res.stdout).strip()
            if not failure:
                res = _git(["branch", "-d", name], git_root)
                if res.returncode != 0:
                    failure = (res.stderr or res.stdout).strip()
        except WorktreeError as exc:
            # One candidate's failure is never the whole operation's: the
            # review reproduced an unhandled mid-loop raise that returned NO
            # document at all and silently left every later candidate
            # unprocessed. Name it, keep going.
            failure = (
                f"unexpected git failure, remaining branches still processed: {exc}"
            )
        if failure:
            failed.append({"branch": name, "reason": failure})
        else:
            removed.append(name)
            for item in current_state or []:
                discarded.append({"branch": name, **item})

    # Re-survey AFTER the removals so the returned document reports the
    # post-prune truth (counts/branches), not the stale pre-prune snapshot.
    fresh = branch_hygiene(repo_root, base=base)
    survey["branches"] = fresh["branches"]
    survey["counts"] = fresh["counts"]
    survey["hint"] = fresh["hint"]
    survey["operation"] = "branches-prune"
    survey["status"] = "pruned" if not failed else "partial"
    survey["removed"] = removed
    survey["failed"] = failed
    survey["skipped"] = skipped
    survey["discarded"] = discarded
    return survey


# ---------------------------------------------------------------------------
# S16.10 — Docker-resource REAP (CIU-25, docker half): survey + destroy
# ---------------------------------------------------------------------------
#
# The structural twin of S16.8's branch hygiene, one layer down: a closed
# survey that classifies EVERY Docker resource group into exactly one
# category, and a SEPARATE `-y` pass that acts on exactly the categories a
# fact — never a heuristic — proves safe.
#
# The one rule that governs every line below: **CIU destroys only what it can
# PROVE it owns and PROVE nothing still claims.** Age, directory-basename
# similarity and "no process is running" appear nowhere in this file, by
# construction — the backlog entry (CIU-25) names all three as the wrong
# answer, because a long-lived worktree is a legitimate thing and a stopped
# instance is not an abandoned one. Ownership is DECLARED, by ciu-P26's lease
# and `ciu.instance` label, or it is not known; and what is not known is not
# destroyed.

REAP_SCHEMA_VERSION = 1

# Closed category vocabulary. Every surveyed resource group collapses into
# exactly one member — never zero, never two (the precedence rule that makes
# that true is :func:`_classify_reap_group`, read top to bottom):
#   owned            — attributable to a checkout that still exists and still
#                      claims it: a record whose lease is held/perpetual/
#                      unconfigured, OR (no record) a REGISTERED worktree whose
#                      own generated facts declare that instance_id. Never destroyed
#   lease-expired    — a readable record whose `held` lease's expires_at_utc is
#                      in the past at survey time (S16.9). The ONLY grounded
#                      "the operator's claim has lapsed" signal there is
#   checkout-missing — unclaimed (as `orphaned`) AND the group's own
#                      `ciu.repo-root` label names a directory that no longer
#                      exists. NOTE: this is a REFINEMENT of `orphaned`, not a
#                      separate licence — a group only reaches either test once
#                      no record and no checkout claims its id, which is what
#                      licenses removal; the label only decides which message
#                      the operator reads. The instance record lives INSIDE the
#                      checkout, so a vanished checkout takes its record with
#                      it: `ciu.repo-root` is the only durable, checkout-
#                      EXTERNAL evidence of where an instance used to live
#   orphaned         — resources labelled `ciu.instance=<id>` for an id that
#                      matches NO instance record and NO registered checkout,
#                      and whose recorded repo root does still exist (or was
#                      never labelled)
#   partial-cleanup  — the attributed record DECLARES state
#                      `recovery-required`: CIU itself wrote down that this
#                      instance's lifecycle did not complete. Deliberately
#                      NARROWER than the original carve, which also counted "a
#                      group with some (not all) of its resources present" —
#                      undecidable (nothing records what "all" would be) and
#                      catastrophic (`ciu down` preserves volumes on purpose,
#                      so a legitimately-stopped owned instance would have
#                      qualified). See the ciu-P27 handoff amendment
#   unattributable   — no `ciu.instance` label AND no identity-form compose
#                      project name: CIU cannot prove whose these are. NEVER
#                      destroyed, under any flag combination
#   ambiguous        — the attribution does not resolve to exactly one
#                      TRUSTWORTHY record: more than one identity claims the
#                      group, more than one record claims the identity, or the
#                      one record that does is contradicted by Git. NEVER
#                      destroyed, under any flag combination
REAP_CATEGORIES = (
    "owned", "lease-expired", "checkout-missing", "orphaned",
    "partial-cleanup", "unattributable", "ambiguous",
)

# The categories `-y` may act on, and the DEFAULT set when `--category` is
# absent (they are the same tuple on purpose: there is no category that is
# destructible-but-off-by-default, because an operator reading `--category`'s
# help must not have to discover a hidden extra). `owned`, `unattributable`
# and `ambiguous` are absent STRUCTURALLY, not by policy: `--category` refuses
# every name outside this tuple, so no flag combination can reach them.
REAP_DESTRUCTIBLE_CATEGORIES = (
    "checkout-missing", "lease-expired", "orphaned", "partial-cleanup",
)

# Closed document-status vocabulary: a side-effect-free survey, a `-y
# --dry-run` plan, a fully successful pass, and a pass where at least one
# targeted group was not disposed of (the CLI exits 1 on that last one).
REAP_STATUSES = frozenset({"survey", "dry-run", "reaped", "partial"})

_IDENTITY_NETWORK_SUFFIX = "-network"


def _ownership_label_keys() -> tuple[str, str]:
    """The ``(ciu.instance, ciu.repo-root)`` label keys ciu-P26 stamps on every
    managed instance's resources. ``engine`` owns that closed vocabulary
    (S16.9), and the import is lazy because ``engine`` imports THIS module."""
    from . import engine as engine_mod

    return (
        engine_mod.OWNERSHIP_LABEL_INSTANCE,
        engine_mod.OWNERSHIP_LABEL_REPO_ROOT,
    )


def _reap_docker_rows(args: list[str], *, what: str, fields: int) -> list[list[str]]:
    """One read-only, tab-separated Docker enumeration.

    Two failure modes, deliberately answered differently:

    * **docker is ABSENT** — a CIU workspace can legitimately be local-only.
      No Docker means no Docker resources, an empty enumeration is the honest
      answer, and an empty survey destroys nothing.
    * **docker is PRESENT and the query FAILED** — a refusal. A survey that
      silently under-reports is the input to a destructive pass, and the
      group it failed to see is exactly the one whose absence would let a
      shared network look unused.

    Every field is pulled with an explicit ``{{.Label "k"}}`` lookup rather
    than parsed out of the comma-joined ``{{.Labels}}`` blob: a label VALUE
    containing a comma would split that blob wrong, and a mis-parsed
    ``ciu.instance`` is a mis-attribution — the one error class this whole
    module exists to prevent.
    """
    try:
        res = procutil.docker(args, capture=True, check=False)
    except (FileNotFoundError, OSError):
        return []
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.10] could not enumerate {what}: "
            f"{(res.stderr or res.stdout or '').strip()} — refusing rather than "
            "surveying from an incomplete picture, because a group this query "
            "failed to see is a group a destructive pass would misjudge."
        )
    rows: list[list[str]] = []
    for line in (res.stdout or "").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != fields:
            raise WorktreeError(
                f"[S16.10] unparseable {what} row from docker (expected {fields} "
                f"tab-separated fields): {line!r}"
            )
        rows.append(parts)
    return rows


@dataclass(frozen=True)
class ReapIdentities:
    """Everything the survey knows about WHO could own Docker resources.

    ``records`` are the parsed instance records; ``findings`` are the
    inconsistencies met on the way (never raised — see
    :func:`survey_instance_records`); ``distrusted`` are the INSTANCE_IDs
    whose record Git contradicts; ``checkouts``/``networks`` map every
    registered checkout's INSTANCE_ID to its path and its identity network;
    ``unresolved`` names checkouts that carry a record FILE whose identity
    could not be established at all.
    """

    records: tuple[WorktreeInstanceRecord, ...]
    findings: tuple[dict[str, str], ...]
    distrusted: frozenset[str]
    checkouts: dict[str, str]
    networks: dict[str, str]
    unresolved: tuple[str, ...]


def _reap_record_inconsistencies(
    record: WorktreeInstanceRecord,
    wt: WorktreeInfo,
    offset: Path,
    seen_logical: dict[str, str],
) -> list[str]:
    """The same four cross-checks :func:`list_instance_records` RAISES on,
    rendered as strings so a survey can report them and continue."""
    out: list[str] = []
    if record.git_worktree_path.resolve() != wt.path.resolve():
        out.append(
            f"record claims Git path {record.git_worktree_path}, but Git "
            f"registers {wt.path}"
        )
    if record.ciu_root_offset != offset:
        out.append(
            f"record claims CIU-root offset {record.ciu_root_offset}, but this "
            f"family derives {offset}"
        )
    if record.branch != wt.branch:
        out.append(
            f"record claims branch {record.branch!r}, but Git registers "
            f"{wt.branch!r}"
        )
    if record.logical_name in seen_logical:
        out.append(
            f"duplicate logical worktree identity {record.logical_name!r} within "
            f"one Git family (also claimed by {seen_logical[record.logical_name]})"
        )
    return out


def survey_instance_records(repo_root: Path) -> ReapIdentities:
    """:func:`list_instance_records` for a DESTRUCTIVE reader — never raises.

    This survey reads every checkout independently so one inconsistency
    cannot hide the remaining host state. That is exactly right for a reap
    survey,
    which is most needed precisely when something is already broken: one bad
    record would blind the operator to every other instance on the host, and
    "the survey crashed" is the worst possible answer to "what is safe to
    delete?".

    So this sibling collects each inconsistency as a FINDING and keeps going.
    The findings are then load-bearing in two places, both of them in the
    SAFE direction:

    1. an inconsistent record can never license destruction — every group it
       would have attributed classifies ``ambiguous`` instead
       (:func:`_classify_reap_group`);
    2. a checkout carrying a record FILE whose identity cannot be established
       at all disarms the ``orphaned`` category outright (:func:`reap_groups`)
       — a corrupted record on a LIVE instance must never make that
       instance's labelled resources look unclaimed.

    Identity is also derived per checkout INDEPENDENTLY of the record, from
    that checkout's own ``[ciu.instance.generated]`` facts file by exact
    path (:func:`_runtime_identity`,
    never the ambient environment — the CIU-41 contamination species), so a
    live checkout whose record was deleted is still recognised as an owner.
    """
    repo_root = Path(repo_root).resolve()
    offset = _ciu_root_offset(repo_root)
    records: list[WorktreeInstanceRecord] = []
    findings: list[dict[str, str]] = []
    distrusted: set[str] = set()
    checkouts: dict[str, str] = {}
    networks: dict[str, str] = {}
    unresolved: list[str] = []
    seen_logical: dict[str, str] = {}

    for wt in list_worktrees(repo_root):
        ciu_root = wt.path / offset
        record_path = ciu_root / WORKTREE_INSTANCE_RECORD
        record: WorktreeInstanceRecord | None = None
        has_record_file = record_path.is_file()
        if has_record_file:
            try:
                record = read_instance_record(record_path)
            except WorktreeError as exc:
                findings.append({
                    "kind": "unreadable-record",
                    "path": str(record_path),
                    "detail": str(exc),
                })
            else:
                for detail in _reap_record_inconsistencies(
                    record, wt, offset, seen_logical
                ):
                    findings.append({
                        "kind": "inconsistent-record",
                        "path": str(record_path),
                        "detail": detail,
                    })
                    if record.instance_id:
                        distrusted.add(record.instance_id)
                seen_logical.setdefault(record.logical_name, str(record_path))
                records.append(record)

        identity: tuple[str, str] | None = None
        if record is not None and record.instance_id and record.network:
            identity = (record.instance_id, record.network)
        else:
            # No record, or an `allocating` one with no runtime identity yet:
            # the checkout's OWN `ciu.instance.generated.toml`
            # is the authority (CIU-75), read by exact path. Absent/unreadable is not an error here — a checkout
            # that never generated an environment never stamped a label.
            try:
                identity = _runtime_identity(ciu_root)
            except WorktreeError:
                identity = None
        if identity is not None:
            checkouts[identity[0]] = str(wt.path)
            networks[identity[0]] = identity[1]
        elif has_record_file and not (
            record is not None
            and record.state == "ready"
            and record.instance_id is None
            and record.network is None
        ):
            # This checkout WAS a managed instance, so it may well have
            # stamped `ciu.instance` labels — and we cannot say which id.
            # A ready record with no runtime identity is the explicit rootless
            # Git-worktree case; it has no CIU marker and could not have
            # created CIU-labeled resources.
            unresolved.append(str(wt.path))

    findings.sort(key=lambda f: (f["kind"], f["path"], f["detail"]))
    return ReapIdentities(
        records=tuple(records),
        findings=tuple(findings),
        distrusted=frozenset(distrusted),
        checkouts=checkouts,
        networks=networks,
        unresolved=tuple(unresolved),
    )


def _lease_is_expired(record: WorktreeInstanceRecord, instant: datetime) -> bool:
    """True only for a ``held`` lease whose expiry has PASSED (S16.9).

    Every other shape answers False, and every one of them is the safe
    direction: no lease at all (a v1 record, or a released v2 one) means the
    instance never participated in leasing or explicitly claims nothing —
    neither is evidence of abandonment; ``perpetual`` can never lapse by
    definition. An unparseable stored expiry is also False: the read path
    already refuses such a record (:func:`_parse_utc_timestamp`), and if one
    somehow reaches here, "I cannot read the claim" must never be rounded
    down to "there is no claim".
    """
    lease = record.lease
    if lease is None or lease.mode != "held" or lease.expires_at_utc is None:
        return False
    try:
        expires = _parse_utc_timestamp(
            lease.expires_at_utc, label="expires_at_utc", path=record.record_path
        )
    except WorktreeError:
        return False
    return expires <= instant


def _classify_reap_group(
    ids: set[str],
    repo_roots: set[str],
    *,
    records_by_id: dict[str, WorktreeInstanceRecord],
    duplicated_ids: set[str],
    identities: ReapIdentities,
    instant: datetime,
) -> tuple[str, str]:
    """The closed partition, as ONE ordered chain of first-match-wins rules.

    Written as a single function with early returns precisely so the
    precedence is readable top-to-bottom and a group cannot land in two
    buckets: the first rule that fires is the answer. The order encodes two
    policies — every un-provable attribution resolves to a NEVER-destroyed
    category before any destructible one is considered, and among the
    destructible ones the most operationally specific fact wins (a checkout
    that is GONE is a more actionable truth than a lease that lapsed, and
    `ciu clean` cannot run there either way).
    """
    if len(ids) > 1:
        return "ambiguous", (
            "more than one CIU identity claims this group ("
            + ", ".join(sorted(ids))
            + "); CIU will not guess which one owns it"
        )
    if not ids:
        return "unattributable", (
            "no `ciu.instance` label and no identity-form compose project name — "
            "CIU cannot prove whose these resources are, so it will never remove "
            "them; dispose of them by hand if you know better"
        )
    instance_id = next(iter(ids))
    if instance_id in duplicated_ids:
        return "ambiguous", (
            f"more than one instance record claims INSTANCE_ID {instance_id!r}"
        )
    if instance_id in identities.distrusted:
        return "ambiguous", (
            f"the record claiming INSTANCE_ID {instance_id!r} is contradicted by "
            "Git (see this document's `findings`); a record CIU cannot trust can "
            "never license destruction"
        )
    record = records_by_id.get(instance_id)
    if record is None:
        checkout = identities.checkouts.get(instance_id)
        if checkout is not None:
            return "owned", (
                f"no instance record claims {instance_id!r}, but the registered "
                f"checkout {checkout} declares that instance_id in its own "
                "generated identity facts — a live checkout still owns what it "
                "created"
            )
        if repo_roots and not any(Path(root).is_dir() for root in repo_roots):
            return "checkout-missing", (
                f"labelled ciu.instance={instance_id}, claimed by no record and "
                "no registered checkout, and its own ciu.repo-root label ("
                + ", ".join(sorted(repo_roots))
                + ") names a directory that is not present (deleted, or on a "
                "currently-unavailable mount — filesystem absence cannot "
                "distinguish the two) — `ciu clean` cannot run there right "
                "now. The Docker resources are this verb's half; a stale Git "
                "registration is `ciu worktree branches`' (or `git worktree "
                "prune`'s)"
            )
        return "orphaned", (
            f"labelled ciu.instance={instance_id}, which matches no instance "
            "record and no registered checkout in this Git family"
        )
    if record.state == "recovery-required":
        return "partial-cleanup", (
            f"instance {record.logical_name!r} DECLARES state "
            f"'recovery-required' ({record.recovery_status}) — CIU itself "
            "recorded that this instance's lifecycle did not complete"
        )
    if _lease_is_expired(record, instant):
        return "lease-expired", (
            f"instance {record.logical_name!r}'s held lease expired at "
            f"{record.lease.expires_at_utc if record.lease else '?'} "
            f"(holder {record.lease.holder if record.lease else '?'})"
        )
    return "owned", (
        f"instance {record.logical_name!r} is registered, its checkout exists, "
        "and nothing says its claim has lapsed"
    )


def _reap_group_documents(
    repo_root: Path, instant: datetime
) -> tuple[list[dict[str, Any]], ReapIdentities]:
    """Enumerate + classify every Docker resource group (the survey's core)."""
    identities = survey_instance_records(repo_root)
    instance_label, root_label = _ownership_label_keys()
    ownership = f'{{{{.Label "{instance_label}"}}}}\t{{{{.Label "{root_label}"}}}}'

    containers = _reap_docker_rows(
        [
            "ps", "-a", "--no-trunc", "--format",
            '{{.ID}}\t{{.Names}}\t{{.Label "com.docker.compose.project"}}\t'
            + ownership,
        ],
        what="containers", fields=5,
    )
    volumes = _reap_docker_rows(
        [
            "volume", "ls", "--format",
            '{{.Name}}\t{{.Label "com.docker.compose.project"}}\t' + ownership,
        ],
        what="volumes", fields=4,
    )
    networks = _reap_docker_rows(
        [
            "network", "ls", "--format",
            '{{.Name}}\t{{.Label "com.docker.compose.project"}}\t' + ownership,
        ],
        what="networks", fields=4,
    )

    raw: dict[str, dict[str, Any]] = {}

    def bucket(key: str, project: str | None) -> dict[str, Any]:
        return raw.setdefault(key, {
            "key": key, "compose_project": project,
            "containers": [], "volumes": [], "networks": [],
            "label_ids": set(), "repo_roots": set(),
        })

    # A resource with no compose project is not a GROUP member: `ciu up`
    # always deploys through compose, so anything compose never created is
    # not this verb's business and is left entirely alone (never surveyed,
    # therefore never destroyed).
    def claim(group: dict[str, Any], inst: str, root: str) -> None:
        if inst:
            group["label_ids"].add(inst)
        if root:
            group["repo_roots"].add(root)

    for cid, cname, project, inst, root in containers:
        if not project:
            continue
        group = bucket(project, project)
        group["containers"].append({"id": cid, "name": cname})
        claim(group, inst, root)
    for vname, project, inst, root in volumes:
        if not project:
            continue
        group = bucket(project, project)
        group["volumes"].append(vname)
        claim(group, inst, root)
    for nname, project, inst, root in networks:
        if not project:
            continue
        group = bucket(project, project)
        group["networks"].append(nname)
        claim(group, inst, root)

    # The IDENTITY network (S2.6 `{repo}-{id}-network`) is the one resource
    # compose never creates: `ciu env generate` makes it and every stack
    # declares it `external: true`, so it carries no compose project label and
    # ciu-P26 deliberately never labels it either. It is therefore attached by
    # NAME, and only ever to an identity CIU already knows — an unrecognised
    # loose network on the host is not evidence of anything and is ignored.
    network_owner = {name: iid for iid, name in identities.networks.items()}
    for nname, project, inst, root in networks:
        if project:
            continue
        owner = inst or network_owner.get(nname)
        if not owner:
            continue
        attached = [
            group for group in raw.values() if owner in group["label_ids"]
        ]
        if not attached:
            attached = [bucket(nname, None)]
            claim(attached[0], owner, root)
        for group in attached:
            group["networks"].append(nname)

    # Identity-form project-name attribution: `{repo}-{id}-{stack}`
    # (engine.identity_compose_project_name) for a config-less deployment,
    # whose containers a pre-P26 `ciu up` never labelled. Derived from the
    # identity network name, which already carries the same `{repo}-{id}`
    # prefix, so there is no second spelling of the convention to drift.
    prefixes = {
        iid: net[: -len(_IDENTITY_NETWORK_SUFFIX)]
        for iid, net in identities.networks.items()
        if net.endswith(_IDENTITY_NETWORK_SUFFIX)
    }
    records_by_id: dict[str, WorktreeInstanceRecord] = {}
    duplicated_ids: set[str] = set()
    for record in identities.records:
        if not record.instance_id:
            continue
        if record.instance_id in records_by_id:
            duplicated_ids.add(record.instance_id)
        records_by_id[record.instance_id] = record

    documents: list[dict[str, Any]] = []
    for group in raw.values():
        project = group["compose_project"]
        name_ids = {
            iid for iid, prefix in prefixes.items()
            if project and project.startswith(prefix + "-")
        }
        ids = set(group["label_ids"]) | name_ids
        category, reason = _classify_reap_group(
            ids, set(group["repo_roots"]), records_by_id=records_by_id,
            duplicated_ids=duplicated_ids, identities=identities,
            instant=instant,
        )
        instance_id = next(iter(ids)) if len(ids) == 1 else None
        record = records_by_id.get(instance_id) if instance_id else None
        documents.append({
            "key": group["key"],
            "compose_project": project,
            "category": category,
            "reason": reason,
            "instance_id": instance_id,
            "repo_roots": sorted(group["repo_roots"]),
            "logical_name": record.logical_name if record is not None else None,
            "state": record.state if record is not None else None,
            "ciu_root": str(record.ciu_root) if record is not None else None,
            "checkout_exists": (
                record.ciu_root.is_dir() if record is not None else False
            ),
            "lease": (
                record.lease.to_dict()
                if record is not None and record.lease is not None else None
            ),
            "containers": sorted(group["containers"], key=lambda c: c["id"]),
            "volumes": sorted(set(group["volumes"])),
            "networks": sorted(set(group["networks"])),
        })
    documents.sort(key=lambda g: (g["category"], g["key"]))
    return documents, identities


def _reap_hint(counts: Mapping[str, int], identity_complete: bool) -> str:
    destructible = sum(counts[c] for c in REAP_DESTRUCTIBLE_CATEGORIES)
    if destructible:
        hint = (
            f"{destructible} resource group(s) are provably disposable "
            f"({', '.join(f'{c}={counts[c]}' for c in REAP_DESTRUCTIBLE_CATEGORIES if counts[c])}); "
            "re-run with -y/--yes to reap them (add --dry-run first to see the "
            "exact commands)."
        )
    else:
        hint = "nothing provably disposable."
    if counts["unattributable"]:
        hint += (
            f" {counts['unattributable']} group(s) are unattributable and are "
            "NEVER reaped — CIU cannot prove whose they are. Inspect one with "
            "`docker ps -a --filter label=com.docker.compose.project=<project>` "
            "and remove it by hand with "
            "`docker compose -p <project> down -v` if you know it is yours."
        )
    if counts["ambiguous"]:
        hint += (
            f" {counts['ambiguous']} group(s) are ambiguous and are NEVER "
            "reaped — see each group's `reason` (and this document's "
            "`findings`) for the competing claims, and reconcile them first."
        )
    if not identity_complete:
        hint += (
            " At least one registered checkout carries an instance record CIU "
            "could not read an identity from, so the `orphaned` category is "
            "DISARMED for this run: an id that looks unclaimed might simply be "
            "the one that could not be read."
        )
    return hint


def survey_reap_groups(
    repo_root: Path, *, now: datetime | None = None
) -> dict[str, Any]:
    """Build the ``ciu worktree reap`` survey document (S16.10 / CIU-25).

    Side-effect-free by construction: every Docker call below is a read-only
    enumeration, and nothing on disk is written — a v1 instance record is not
    even re-serialized, let alone upgraded (S16.9 makes that structural).

    *now* is injectable and must be timezone-aware; lease expiry is evaluated
    against it and nothing else. Tests never call the real clock, and the
    document carries no timestamp of its own, so two consecutive surveys of an
    unchanged host are byte-identical.
    """
    repo_root = Path(repo_root).resolve()
    instant = now or _utc_now()
    if instant.tzinfo is None:
        raise WorktreeError(
            "[S16.10] the reap survey clock must be timezone-aware; a naive "
            "instant would compare against stored UTC expiries by up to a day "
            "of luck"
        )
    groups, identities = _reap_group_documents(repo_root, instant)
    counts = {c: sum(1 for g in groups if g["category"] == c) for c in REAP_CATEGORIES}
    identity_complete = not identities.unresolved
    return {
        "schema_version": REAP_SCHEMA_VERSION,
        "operation": "reap",
        "status": "survey",
        "identity_complete": identity_complete,
        "unresolved_checkouts": list(identities.unresolved),
        "counts": counts,
        "findings": [dict(f) for f in identities.findings],
        "hint": _reap_hint(counts, identity_complete),
        "groups": groups,
    }


def resolve_reap_categories(raw: str | None) -> tuple[str, ...]:
    """Parse ``--category C[,C...]`` into the closed destructible set.

    Every name outside :data:`REAP_DESTRUCTIBLE_CATEGORIES` is a REFUSAL,
    including the three real-but-protected categories. That is the whole
    safety property of this verb stated as code: ``--category unattributable``
    and ``--category ambiguous`` do not select a protected category, they fail
    the command, so there is no flag combination anywhere that reaches one.
    """
    if raw is None:
        return REAP_DESTRUCTIBLE_CATEGORIES
    names = tuple(dict.fromkeys(p.strip() for p in raw.split(",") if p.strip()))
    if not names:
        raise WorktreeError(
            "[S16.10] --category needs at least one category name; closed "
            f"selectable vocabulary: {', '.join(sorted(REAP_DESTRUCTIBLE_CATEGORIES))}"
        )
    for name in names:
        if name in REAP_DESTRUCTIBLE_CATEGORIES:
            continue
        if name in REAP_CATEGORIES:
            raise WorktreeError(
                f"[S16.10] refusing --category {name!r}: that category is never "
                "acted on by this verb, and there is deliberately no flag that "
                "forces it. CIU removes a resource group only when a record, a "
                "lease or an ownership label PROVES what it is; "
                f"{name!r} means exactly that no such proof exists. Selectable: "
                f"{', '.join(sorted(REAP_DESTRUCTIBLE_CATEGORIES))}."
            )
        raise WorktreeError(
            f"[S16.10] unknown --category {name!r}; selectable vocabulary: "
            f"{', '.join(sorted(REAP_DESTRUCTIBLE_CATEGORIES))}"
        )
    return names


def _reap_plan(group: Mapping[str, Any]) -> list[str]:
    """The exact remediation this group would receive, as operator commands."""
    if _reap_uses_clean(group):
        return [f"(cd {group['ciu_root']} && ciu clean -y)"]
    plan: list[str] = []
    if group["containers"]:
        plan.append(
            "docker rm -f " + " ".join(c["id"] for c in group["containers"])
        )
    if group["volumes"]:
        plan.append("docker volume rm " + " ".join(group["volumes"]))
    for network in group["networks"]:
        plan.append(
            f"docker network rm {network}  # only if no container is still joined"
        )
    return plan or ["# nothing to remove"]


def _reap_uses_clean(group: Mapping[str, Any]) -> bool:
    """True when this group's checkout can still clean itself.

    `ciu clean` is authoritative: it knows the rendered config, the `vol-*`
    hostdirs and the root-helper path a bare `docker rm` knows nothing about.
    The ciu-P28 hotfix lesson binds this — a reap that touches a MANAGED
    instance goes through clean-then-remove, never a bare resource deletion —
    so the direct path below is reached ONLY when there is no checkout left to
    run it in.

    CIU-75: the readiness signal is the checkout's ``[ciu.instance.generated]``
    facts file, NOT its ``ciu.env``. `ciu clean` derives the identity
    network and the identity compose project from that table now, so a
    checkout carrying only a legacy `ciu.env` can no longer clean itself and
    answering True for one would send this reap into a `_clean_in` that must
    refuse. Presence, not readability: a present-but-corrupt table still
    answers True here so `_clean_in` refuses loudly, rather than this
    predicate quietly demoting indeterminacy to a bare docker removal.

    **What False actually costs, stated because it is not a refusal.** The
    caller falls through to `docker rm -f` + volume/network removal. That
    disposes of the docker resources and NOTHING else: no hostdir removal, no
    root-helper path, so `vol-*` data stays on disk. `_reap_one_group` says so
    in its notes when the checkout still exists — a reap that quietly leaves
    data behind is worse than one that refuses, and it must not be silent.
    """
    from .workspace_env import has_generated_facts

    ciu_root = group.get("ciu_root")
    if not ciu_root:
        return False
    return has_generated_facts(Path(ciu_root))


def _docker_reap(args: list[str], *, what: str) -> str:
    """Run one DESTRUCTIVE docker command; return "" or the real error text."""
    try:
        res = procutil.docker(args, capture=True, check=False)
    except (FileNotFoundError, OSError) as exc:
        return f"{what}: {exc}"
    if res.returncode != 0:
        return f"{what}: {(res.stderr or res.stdout or '').strip()}"
    return ""


def _reap_network(
    network: str, removed_ids: set[str], blocked_by: list[str]
) -> tuple[str, str]:
    """Remove one network, or say why it was left standing. -> (note, failure).

    Two independent guards, either of which alone means "leave it":

    1. any container STILL joined that this pass did not just remove — the
       shared-infra case (S16.1), where another instance's containers hold a
       second membership on this network. Tearing it down would break a live
       instance that never asked to be reaped;
    2. any OTHER surveyed group of the same identity not yet disposed of —
       one workspace's several stacks share one identity network, and the last
       one out turns off the light.
    """
    if blocked_by:
        return (
            f"network {network} left standing: still needed by "
            + ", ".join(sorted(blocked_by)),
            "",
        )
    if not _docker_network_exists(network):
        return f"network {network} was already gone", ""
    joined = _network_container_ids(network) - removed_ids
    if joined:
        return (
            f"network {network} left standing: {len(joined)} container(s) from "
            "another instance are still joined to it "
            f"({', '.join(sorted(joined))})",
            "",
        )
    failure = _docker_reap(["network", "rm", network], what=f"network rm {network}")
    if failure:
        return "", failure
    return f"removed network {network}", ""


def _reap_one_group(
    group: Mapping[str, Any], blocked_networks_by: Mapping[str, list[str]]
) -> tuple[list[str], str]:
    """Dispose of exactly one group. -> (notes, failure-reason-or-"").

    Strict order — containers, then volumes, then networks — and the first
    failure ABORTS this group: a volume still attached to a container we
    failed to remove cannot be removed either, and reporting the second,
    derived error would bury the real one.
    """
    notes: list[str] = []
    if _reap_uses_clean(group):
        try:
            rc = _clean_in(Path(str(group["ciu_root"])), yes=True)
        except WorktreeError as exc:
            return notes, f"`ciu clean` could not run in {group['ciu_root']}: {exc}"
        if rc != 0:
            return notes, (
                f"`ciu clean` failed (exit {rc}) in {group['ciu_root']}; the "
                "instance's own teardown is authoritative and CIU will not "
                "second-guess it with a bare docker removal"
            )
        return [f"cleaned in {group['ciu_root']}"], ""

    # CIU-75, review round 1: say so when a checkout that STILL EXISTS is being
    # disposed of the blunt way. `_reap_uses_clean` answering False sends this
    # group down the bare-docker path — it does not refuse — so hostdir removal
    # and the root-helper never run and `vol-*` data stays on disk. Before the
    # cutover that happened to a checkout with no `ciu.env`; now it happens to
    # one with no generated table, which is a state an upgrade can produce.
    # Silence here is the estate's own "data left on disk, nobody told" defect.
    _reap_root = group.get("ciu_root")
    if _reap_root and Path(str(_reap_root)).is_dir():
        from .workspace_env import GENERATED_FACTS_HEADER

        notes.append(
            f"{_reap_root} has no {GENERATED_FACTS_HEADER} table, so `ciu clean` "
            "could not run there: docker resources were removed directly and "
            "hostdir/root-helper cleanup did NOT run. Run `ciu env generate` in "
            "that checkout and `ciu clean` if vol-* data remains."
        )

    removed_ids = {c["id"] for c in group["containers"]}
    if group["containers"]:
        failure = _docker_reap(
            ["rm", "-f", *sorted(removed_ids)], what="container rm",
        )
        if failure:
            return notes, failure
        notes.append(f"removed {len(removed_ids)} container(s)")
    if group["volumes"]:
        failure = _docker_reap(
            ["volume", "rm", *group["volumes"]], what="volume rm",
        )
        if failure:
            return notes, failure
        notes.append(f"removed {len(group['volumes'])} volume(s)")
    for network in group["networks"]:
        note, failure = _reap_network(
            network, removed_ids, blocked_networks_by.get(network, [])
        )
        if failure:
            return notes, failure
        notes.append(note)
    return notes, ""


def reap_groups(
    repo_root: Path,
    *,
    yes: bool = False,
    categories: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Survey, and with *yes* reap exactly the provably-disposable groups.

    Without *yes* this is :func:`survey_reap_groups` verbatim — no side
    effect of any kind, the same contract ``worktree branches`` has.

    With *yes*, one group's failure is never the whole sweep's: it lands in
    ``failed`` with the real error text and every other targeted group is
    still processed, so a document is always returned. The returned document
    is then a RE-SURVEY of the post-state, not the pre-pass plan — what an
    operator needs after a destructive verb is what is true NOW.
    """
    # Validated BEFORE anything is enumerated: `--category ambiguous` must
    # fail as the refusal it is, not after a Docker error incidentally
    # produced some other exit code.
    active = resolve_reap_categories(categories)
    survey = survey_reap_groups(repo_root, now=now)
    if not yes:
        return survey

    targets = [g for g in survey["groups"] if g["category"] in active]
    if dry_run:
        survey["status"] = "dry-run"
        survey["categories"] = list(active)
        survey["plan"] = [
            {"group": g["key"], "category": g["category"], "commands": _reap_plan(g)}
            for g in targets
        ]
        return survey

    # A network is shared by every group of one identity; a group is a blocker
    # for it until that group has been successfully disposed of.
    # An UNTARGETED group (an `owned` sibling stack, say) never leaves this
    # map, so it blocks its identity network for the whole pass.
    pending: dict[str, set[str]] = {}
    for group in survey["groups"]:
        for network in group["networks"]:
            pending.setdefault(network, set()).add(group["key"])

    reaped: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for group in targets:
        blocked = {
            network: sorted(pending.get(network, set()) - {group["key"]})
            for network in group["networks"]
        }
        if group["category"] == "orphaned" and not survey["identity_complete"]:
            failed.append({"group": group["key"], "reason": (
                "refusing to reap an `orphaned` group while "
                + ", ".join(survey["unresolved_checkouts"])
                + " carries an instance record CIU could not read an identity "
                "from: an id that looks unclaimed may simply be the one that "
                "could not be read. Repair or remove that record first."
            )})
            continue
        try:
            notes, failure = _reap_one_group(group, blocked)
        except WorktreeError as exc:
            # Nothing escapes this loop: an unexpected refusal mid-sweep must
            # not leave every later group silently unprocessed (the ciu-P28
            # defect shape, one layer down).
            notes, failure = [], (
                f"unexpected failure, remaining groups still processed: {exc}"
            )
        if failure:
            failed.append({"group": group["key"], "reason": failure})
            continue
        for network in group["networks"]:
            pending.get(network, set()).discard(group["key"])
        reaped.append({"group": group["key"], "notes": notes})

    fresh = survey_reap_groups(repo_root, now=now)
    survey["groups"] = fresh["groups"]
    survey["counts"] = fresh["counts"]
    survey["findings"] = fresh["findings"]
    survey["hint"] = fresh["hint"]
    survey["identity_complete"] = fresh["identity_complete"]
    survey["unresolved_checkouts"] = fresh["unresolved_checkouts"]
    survey["status"] = "reaped" if not failed else "partial"
    survey["categories"] = list(active)
    survey["reaped"] = reaped
    survey["failed"] = failed
    return survey


# ---------------------------------------------------------------------------
# S16.6 — exact selected-worktree control (`worktree up` / `worktree exec`)
# ---------------------------------------------------------------------------

# Ambient environment keys that describe SOME CIU instance (root, identity,
# network, profile). They are stripped from the child environment so a
# sibling checkout's values can never contaminate the selected instance.
#
# CIU-85: the identity half is DERIVED from `GENERATED_FACT_ENV_KEYS` (the
# canonical fact->env-name table, `workspace_env.py`) instead of a second,
# hand-maintained literal — the same "two lists that must agree" shape
# CIU-75 already removed elsewhere by deriving `LEGACY_IDENTITY_ENV_KEYS`
# from the identical table. This is also how `PUBLIC_FQDN` — one of the six
# identity facts since CIU-47, but absent from the OLD hand-written five-plus-
# one list here — joins BY CONSTRUCTION rather than needing to be remembered.
# `CIU_SERVICES_PROFILE` is not a `[ciu.instance.generated]` fact (it is a CLI
# selection, not a workspace identity value) and stays the one hand-added
# member on top.
#
# CIU-191: the names Docker Compose and the deploy tags read straight from the
# environment are identity too. A shell that sourced another instance's
# env files would otherwise steer a child `ciu clean`/`docker compose down`
# onto that instance's project.
_CIU_IDENTITY_ENV_KEYS = tuple(GENERATED_FACT_ENV_KEYS.values()) + (
    "CIU_SERVICES_PROFILE",
    "COMPOSE_PROJECT_NAME",
    "PROJECT_NAME",
    "ENVIRONMENT_TAG",
)

# CIU-75: the exact `[ciu.instance.generated]` facts required to identify the
# selected record/root. `public_fqdn` is deliberately NOT here — CIU derives it
# only when the workspace declares one, so an empty value is legitimate and
# requiring it would refuse every FQDN-less instance.
_REQUIRED_TARGET_FACTS = (
    "repo_root",
    "physical_repo_root",
    "instance_id",
    "network",
    "repo_name",
)


def _require_ready_record(
    repo_root: Path, logical_name: str
) -> WorktreeInstanceRecord:
    """One exact ready managed record, or a refusal (missing or not ready)."""
    record = find_instance_record(repo_root, logical_name)
    if record is None:
        raise WorktreeError(
            f"[S16] no managed worktree instance named {logical_name!r} under "
            f"{repo_root}; `ciu worktree list` shows what exists."
        )
    if record.state != "ready":
        raise WorktreeError(
            f"[S16] instance {logical_name!r} is {record.state}, not ready; "
            f"resume it with `ciu worktree ensure {logical_name}`"
        )
    return record


def _sanitized_target_env(
    repo_root: Path, record: WorktreeInstanceRecord
) -> dict[str, str]:
    """The child environment for the selected instance (S16.6).

    Ambient process environment MINUS every CIU root/identity/network/profile
    key, then overlaid with the target's OWN ``[ciu.instance.generated]``
    facts read by exact path (CIU-75 — ``ciu.instance.generated.toml`` is the
    sole instance-fact source; the target's legacy ``ciu.env`` is never
    consulted) — never
    sourced through a shell, never inherited from a sibling. Those facts must
    identify the selected record/root: a missing fact, or a repo_root /
    instance_id / network that disagrees with the record, is a refusal, never
    an invented fallback.
    """
    env = {k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS}
    from .workspace_env import (
        WorkspaceEnvError,
        generated_facts_path,
        identity_env_from_facts,
        read_generated_facts,
    )

    facts_path = generated_facts_path(record.ciu_root)
    try:
        facts = read_generated_facts(record.ciu_root)
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[S16] could not read {facts_path}: {exc}") from exc
    missing = [k for k in _REQUIRED_TARGET_FACTS if not facts.get(k)]
    if missing:
        raise WorktreeError(
            f"[S16] {facts_path} lacks required identity fact(s): "
            f"{', '.join(missing)}"
        )
    if Path(facts["repo_root"]).resolve() != record.ciu_root.resolve():
        raise WorktreeError(
            f"[S16] {facts_path} repo_root {facts['repo_root']!r} does not "
            f"match the selected instance's CIU root {record.ciu_root}"
        )
    if facts["instance_id"] != record.instance_id:
        raise WorktreeError(
            f"[S16] {facts_path} instance_id {facts['instance_id']!r} does "
            f"not match the selected record's {record.instance_id!r}. "
            + _IDENTITY_MISMATCH_REMEDY.format(name=record.logical_name)
        )
    if facts["network"] != record.network:
        raise WorktreeError(
            f"[S16] {facts_path} network {facts['network']!r} does not "
            f"match the selected record's {record.network!r}. "
            + _IDENTITY_MISMATCH_REMEDY.format(name=record.logical_name)
        )
    env.update(identity_env_from_facts(facts))
    return env


def _run_child(
    argv: list[str], cwd: Path, env: Mapping[str, str]
) -> subprocess.CompletedProcess:
    """Run *argv* (no shell) in *cwd* under *env*; return the raw result.

    The single subprocess seam for `worktree up`/`worktree exec`, so tests
    replace exactly this call — never the whole subprocess module, which would
    also swallow the git plumbing.
    """
    return subprocess.run(list(argv), cwd=str(cwd), env=dict(env), check=False)


def up_instance(
    repo_root: Path, logical_name: str, *, all_profiles: bool = False,
) -> int:
    """``ciu worktree up LOGICAL`` — start the selected ready instance exactly.

    Reads that instance's OWN ``[ciu.instance.generated]`` facts by
    exact path, builds the
    sanitized child environment (:func:`_sanitized_target_env`), and invokes
    CIU's existing up entry point as a subprocess in the instance's CIU root —
    never in-process, so the target's own ``REPO_ROOT``/identity rule honestly.
    Returns the child's exact exit code; a missing/not-ready record, an
    invalid/mismatched target env, or a child-start failure refuses loudly.
    """
    repo_root = Path(repo_root).resolve()
    with _allocation_lock(repo_root):
        record = _require_ready_record(repo_root, logical_name)
        env = _sanitized_target_env(repo_root, record)
        import sys

        global_config = config_model.render_global_chain(
            record.ciu_root, record.ciu_root, write_rendered=False, environ=env,
        )
        declared_profiles = resolve_worktree_up_profiles(global_config)
        argv = [sys.executable, "-m", "ciu.cli", "up"]
        if declared_profiles and not all_profiles:
            for profile_name in declared_profiles:
                argv.extend(["--profile", profile_name])
            # Keep profiles in one deploy process. Several dstdns stacks rely
            # on requires/provides checks across profile boundaries before any
            # start.
            argv.extend(["--deploy", "--healthcheck"])

        # Verify the exact Docker network immediately before launching the
        # managed child. `ciu up` can create an absent network, but a present
        # same-name replacement must not be reused just because this record
        # was previously ready. Keep this read/check/write serialized with
        # allocation and lease record updates, then release the lock before
        # waiting for the potentially long deploy.
        if record.instance_id is not None and record.network is not None:
            try:
                verified = _verify_and_record_network(
                    record,
                    record.instance_id,
                    record.network,
                    claim_unlabeled_network=False,
                )
            except RuntimeNetworkOwnershipError:
                _mark_recovery(record, "runtime-collision")
                raise
            except RuntimeNetworkOwnershipUnprovenError:
                _mark_recovery(record, "runtime-verification-failed")
                raise
            if verified != record:
                _write_instance_record(verified)
                record = verified
    try:
        res = _run_child(argv, record.ciu_root, env)
    except OSError as exc:
        raise WorktreeError(
            f"[S16] could not run `ciu worktree up {logical_name}` in "
            f"{record.ciu_root}: {exc}"
        ) from exc
    return res.returncode


def exec_instance(repo_root: Path, logical_name: str, argv: list[str]) -> int:
    """``ciu worktree exec LOGICAL -- ARGV...`` — run exact argv WITHOUT a
    shell in the selected ready instance's CIU root, under the sanitized
    target environment. Never starts/cleans/renders anything implicitly.
    Returns the child's exact exit code (never a wrapper-masked value).
    """
    repo_root = Path(repo_root).resolve()
    record = _require_ready_record(repo_root, logical_name)
    if not argv or argv[0] != "--":
        raise WorktreeError(
            "[S16] `ciu worktree exec LOGICAL -- ARGV...` requires a `--` "
            "separator and at least one argv element"
        )
    child_argv = argv[1:]
    if not child_argv:
        raise WorktreeError(
            "[S16] exec requires at least one argv element after `--`"
        )
    env = _sanitized_target_env(repo_root, record)
    try:
        res = _run_child(child_argv, record.ciu_root, env)
    except OSError as exc:
        raise WorktreeError(
            f"[S16] could not run exec argv in {record.ciu_root}: {exc}"
        ) from exc
    return res.returncode


# ---------------------------------------------------------------------------
# S16.7 — declared worktree container targets (`exec --target`)
# ---------------------------------------------------------------------------

_EXEC_TARGET_KEYS = frozenset({"stack", "service", "workdir", "requires_worktree_mount"})


@dataclass(frozen=True)
class ExecTarget:
    """One declared ``[ciu.worktree.exec_targets.<alias>]`` entry (S16.7).

    The alias is a Git-safe single component; ``stack``/``service``/``workdir``
    are required non-empty strings; ``requires_worktree_mount`` is a boolean
    defaulting to true (false is the only opt-out). Exactly these four keys
    exist — there is no arbitrary service-selection escape hatch.
    """

    alias: str
    stack: str
    service: str
    workdir: str
    requires_worktree_mount: bool


def parse_exec_targets(raw: Mapping[str, Any]) -> dict[str, ExecTarget]:
    """Validate ``[ciu.worktree.exec_targets]`` and return ``alias ->
    ExecTarget``. Unknown keys, unknown aliases, empty strings, or malformed
    booleans refuse loudly.
    """
    targets: dict[str, ExecTarget] = {}
    for alias, entry in raw.items():
        _validate_name(alias, label="exec target alias")
        if not isinstance(entry, Mapping):
            raise WorktreeError(f"[S16.7] exec target {alias!r} must be a table")
        unknown = set(entry) - _EXEC_TARGET_KEYS
        if unknown:
            raise WorktreeError(
                f"[S16.7] exec target {alias!r} has unknown key(s): "
                f"{', '.join(sorted(unknown))}"
            )
        for key in ("stack", "service", "workdir"):
            value = entry.get(key)
            if not isinstance(value, str) or not value:
                raise WorktreeError(
                    f"[S16.7] exec target {alias!r} requires a non-empty "
                    f"string '{key}'"
                )
        requires = entry.get("requires_worktree_mount", True)
        if not isinstance(requires, bool):
            raise WorktreeError(
                f"[S16.7] exec target {alias!r} 'requires_worktree_mount' must "
                f"be a boolean, got {requires!r}"
            )
        targets[alias] = ExecTarget(
            alias=alias,
            stack=entry["stack"],
            service=entry["service"],
            workdir=entry["workdir"],
            requires_worktree_mount=requires,
        )
    return targets


def resolve_exec_targets_config(
    global_config: Mapping[str, Any],
) -> dict[str, ExecTarget]:
    """Extract and validate ``[ciu.worktree.exec_targets]`` from a rendered
    global config; empty mapping when none is declared."""
    ciu = global_config.get("ciu", {})
    if not isinstance(ciu, dict):
        raise WorktreeError("[S16.7] [ciu] must be a table")
    worktree_cfg = ciu.get("worktree")
    if worktree_cfg is None:
        return {}
    if not isinstance(worktree_cfg, dict):
        raise WorktreeError("[S16.7] [ciu.worktree] must be a table")
    raw_targets = worktree_cfg.get("exec_targets")
    if raw_targets is None:
        return {}
    if not isinstance(raw_targets, dict):
        raise WorktreeError("[S16.7] [ciu.worktree.exec_targets] must be a table")
    return parse_exec_targets(raw_targets)


def _resolve_target_container(project: str, service: str, network: str) -> str:
    """Exactly one RUNNING container for the selected compose project/service
    on the selected instance's own network — never a substring match, and
    never an implicit `up`. Zero or multiple matches refuse.
    """
    try:
        res = procutil.docker(
            [
                "ps",
                "--filter", f"label=com.docker.compose.project={project}",
                "--filter", f"label=com.docker.compose.service={service}",
                "--filter", f"network={network}",
                "--format", "{{.ID}}",
            ],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.7] could not query target container for project {project!r} "
            f"service {service!r} on network {network!r}: {exc}"
        ) from exc
    ids = [line for line in (res.stdout or "").splitlines() if line.strip()]
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.7] `docker ps` failed for target project {project!r} "
            f"service {service!r}: {(res.stderr or res.stdout or '').strip()}"
        )
    if len(ids) != 1:
        raise WorktreeError(
            f"[S16.7] expected exactly one running container for project "
            f"{project!r} service {service!r} on network {network!r}, found "
            f"{len(ids)}; no `up` is ever started implicitly"
        )
    return ids[0]


def _workdir_within(workdir: str, destination: str) -> bool:
    """True when the container *workdir* equals *destination* or is a strict
    subdirectory of it (path-component comparison, no filesystem access)."""
    work = workdir.rstrip("/")
    dest = destination.rstrip("/")
    return work == dest or work.startswith(dest + "/")


def _verify_worktree_mount(
    container_id: str,
    record: WorktreeInstanceRecord,
    workdir: str,
    env: Mapping[str, str],
) -> None:
    """Require a bind mount whose HOST source is the selected Git worktree's
    physical path and whose CONTAINER destination contains the declared
    workdir (S16.7).

    Docker's own ``inspect`` output is the ONLY namespace authority: the
    host-side ``Source`` is compared against the physical (host-namespace)
    translation of the record's Git path (derived with the target's own
    REPO_ROOT/PHYSICAL_REPO_ROOT), and the container-side ``Destination``
    against the declared workdir. No local filesystem predicate is ever run on
    a path belonging to the other namespace.
    """
    physical = os.path.normpath(str(to_physical_path(
        record.git_worktree_path,
        repo_root=Path(env["REPO_ROOT"]),
        physical_root=Path(env["PHYSICAL_REPO_ROOT"]),
    )))
    _verify_checkout_mount(container_id, physical, workdir)


def _verify_checkout_mount(
    container_id: str,
    physical_checkout: str | Path,
    workdir: str,
) -> None:
    """Prove an already-running container mounts this checkout at *workdir*.

    Shared by the managed-worktree alias and CIU-118's general ``ciu exec``.
    The caller supplies the Docker-visible checkout path from CIU's generated
    identity facts; this function compares Docker's mount source and never
    asks the local kernel to validate a path from another namespace.
    """
    try:
        res = procutil.docker(
            ["inspect", "--format", "{{json .Mounts}}", container_id],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.7] could not inspect target container {container_id} "
            f"mounts: {exc}"
        ) from exc
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.7] `docker inspect` failed for {container_id}: "
            f"{(res.stderr or res.stdout or '').strip()}"
        )
    try:
        mounts = json.loads(res.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise WorktreeError(
            f"[S16.7] `docker inspect` returned unparseable mounts for "
            f"{container_id}"
        ) from exc
    physical = os.path.normpath(str(physical_checkout))
    for mount in mounts:
        if not isinstance(mount, dict):
            continue
        source = mount.get("Source")
        destination = mount.get("Destination")
        if not isinstance(source, str) or not isinstance(destination, str):
            continue
        if os.path.normpath(source) != physical:
            continue
        if _workdir_within(workdir, destination):
            return
    raise WorktreeError(
        f"[S16.7] target container {container_id} does not mount the selected "
        f"worktree {physical} at a path containing workdir {workdir!r}"
    )


def exec_target_instance(
    repo_root: Path, logical_name: str, alias: str, argv: list[str]
) -> int:
    """``ciu worktree exec LOGICAL --target ALIAS -- ARGV...`` — run exact
    argv (no shell) inside the ONE already-running container for the declared
    target of the selected instance.

    All config/selection/mount validation happens BEFORE any Docker
    execution; `up` is never started implicitly. The selected target's own
    global chain is rendered (without writing) under the instance's exact
    environment; the exact compose project/service/network identity is
    derived with the existing naming rule; exactly one running container must
    match; the worktree-mount proof is mandatory by default. Returns the exact
    ``docker exec`` exit code.
    """
    repo_root = Path(repo_root).resolve()
    record = _require_ready_record(repo_root, logical_name)
    env = _sanitized_target_env(repo_root, record)
    if not argv or argv[0] != "--":
        raise WorktreeError(
            "[S16.7] `ciu worktree exec LOGICAL --target ALIAS -- ARGV...` "
            "requires a `--` separator and at least one argv element"
        )
    child_argv = argv[1:]
    if not child_argv:
        raise WorktreeError(
            "[S16.7] exec --target requires at least one argv element after `--`"
        )

    global_config = config_model.render_global_chain(
        record.ciu_root, record.ciu_root, write_rendered=False, environ=env
    )
    targets = resolve_exec_targets_config(global_config)
    target = targets.get(alias)
    if target is None:
        declared = ", ".join(sorted(targets)) or "(none)"
        raise WorktreeError(
            f"[S16.7] no exec target alias {alias!r} declared in "
            f"{record.ciu_root}; declared: {declared}"
        )

    from . import engine

    stack = record.ciu_root / target.stack
    try:
        project = engine.compose_project_name(global_config, stack)
    except ValueError as exc:
        raise WorktreeError(
            f"[S16.7] could not derive the compose project for target "
            f"{alias!r}: {exc}"
        ) from exc
    network = env["DOCKER_NETWORK_INTERNAL"]

    container_id = _resolve_target_container(project, target.service, network)
    if target.requires_worktree_mount:
        _verify_worktree_mount(container_id, record, target.workdir, env)

    # NO `--` in the docker argv: `docker exec` stops option-parsing at the
    # CONTAINER positional, so a `--` after it would be executed AS the
    # command inside the container (measured live at review: exit 127,
    # `exec: "--": executable file not found`). The CLI-level `--` separator
    # was already consumed by the parser; child_argv is verbatim.
    docker_argv = ["exec", "-w", target.workdir, container_id, *child_argv]
    try:
        res = procutil.docker(docker_argv, capture=False, check=False)
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.7] could not run `docker exec` in {container_id}: {exc}"
        ) from exc
    return res.returncode


def _branch_exists(repo_root: Path, branch: str) -> bool:
    return _git(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], repo_root).returncode == 0


def _runtime_identity(ciu_root: Path) -> tuple[str, str]:
    """The (instance_id, network) *ciu env generate* just derived for *ciu_root*.

    CIU-75: read from that checkout's own ``[ciu.instance.generated]`` facts
    file, the sole instance-fact source since 7.7.0. The legacy ``ciu.env``
    export is written by the same generate and carries the same two values,
    but is no longer read back by anything inside CIU.
    """
    from .workspace_env import (
        WorkspaceEnvError,
        generated_facts_path,
        read_generated_facts,
    )

    facts_path = generated_facts_path(ciu_root)
    try:
        facts = read_generated_facts(ciu_root)
    except WorkspaceEnvError as exc:
        raise WorktreeError(
            f"[S16] could not read generated runtime identity from "
            f"{facts_path}: {exc}"
        ) from exc
    instance_id = facts.get("instance_id", "")
    network = facts.get("network", "")
    if not instance_id or not network:
        raise WorktreeError(
            f"[S16] {facts_path} lacks instance_id or network"
        )
    return instance_id, network


def _check_runtime_collision(
    repo_root: Path, record: WorktreeInstanceRecord, instance_id: str, network: str
) -> None:
    try:
        scan = _scan_instance_records(repo_root)
    except WorktreeError as exc:
        raise RuntimeNetworkVerificationError(
            f"[S16] could not verify runtime identity uniqueness: {exc}"
        ) from exc
    offset = _ciu_root_offset(repo_root)
    runtime_problems = []
    for problem in scan.problems:
        try:
            has_runtime_root = _ciu_root_committed_at_checkout(
                problem.worktree_path, offset
            )
        except WorktreeError as exc:
            raise RuntimeNetworkVerificationError(
                f"[S16] could not determine whether unreadable sibling "
                f"{problem.worktree_path} has runtime identity: {exc}"
            ) from exc
        if has_runtime_root:
            runtime_problems.append(problem)
    if runtime_problems:
        details = "; ".join(
            f"{problem.record_path}: {problem.detail}"
            for problem in runtime_problems[:3]
        )
        remaining = len(runtime_problems) - 3
        if remaining > 0:
            details += f"; and {remaining} more unreadable CIU-root record(s)"
        raise RuntimeNetworkVerificationError(
            "[S16] cannot verify runtime identity uniqueness because a CIU-root "
            f"sibling record is unreadable or inconsistent: {details}"
        )
    for other in scan.records:
        if other.logical_name == record.logical_name:
            continue
        if other.instance_id == instance_id:
            raise RuntimeNetworkOwnershipError(
                f"[S16] runtime INSTANCE_ID {instance_id!r} already belongs to "
                f"logical instance {other.logical_name!r}"
            )
        if other.network == network:
            raise RuntimeNetworkOwnershipError(
                f"[S16] runtime network {network!r} already belongs to "
                f"logical instance {other.logical_name!r}"
            )


#: CIU-172: the recovery named by every generated-vs-recorded identity refusal
#: (a legacy record whose id differs from the path-derived one).
_IDENTITY_MISMATCH_REMEDY = (
    "Remedy: run `ciu worktree ensure {name}` to re-derive and record the "
    "checkout's identity; if it then reports it cannot prove ownership of an "
    "existing runtime network, run `ciu worktree ensure {name} "
    "--adopt-existing-network`."
)


def _docker_socket_absent() -> bool:
    """True only when the Docker endpoint is a unix socket that does not exist.

    Remote endpoints (tcp://, ssh://) are never "absent": an unreachable one is
    an indeterminate probe, not proof that Docker is not in use.
    """
    from .workspace_env import _docker_socket_candidates

    host = os.environ.get("DOCKER_HOST", "")
    if host and not host.startswith("unix://"):
        return False
    return not any(Path(path).exists() for path in _docker_socket_candidates())


def _docker_network_exists(network: str) -> bool:
    """Check one exact host network name; Docker absence means local-only CIU."""
    try:
        result = procutil.docker(
            # Docker's network name filter is substring-based, not a regular
            # expression. Ask for candidates by substring and prove exact
            # membership from the returned names below.
            ["network", "ls", "--filter", f"name={network}", "--format", "{{.Name}}"],
            capture=True, check=False,
        )
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise RuntimeNetworkProbeError(
            f"[S16] could not verify host runtime-network uniqueness for "
            f"{network!r}: {exc}"
        ) from exc
    if result.returncode != 0:
        if _docker_socket_absent():
            # CIU-161: preparing a checkout does not need Docker. With no
            # socket at all there is no host network that could collide, which
            # is the same "local-only CIU" answer as a missing docker binary.
            print(
                "[INFO] [S16] no Docker socket in this environment; runtime-network "
                "uniqueness is not checked (set DOCKER_HOST=unix:///path/to/docker.sock "
                "before `ciu up` to use Docker).",
                flush=True,
            )
            return False
        raise RuntimeNetworkProbeError(
            f"[S16] could not verify host runtime-network uniqueness for "
            f"{network!r}: {(result.stderr or result.stdout or '').strip()}. "
            "Remedy: start the Docker daemon or point DOCKER_HOST at a reachable "
            "socket, then run `ciu worktree ensure <name>` to resume."
        )
    return network in {line.strip() for line in (result.stdout or "").splitlines()}


def _docker_network_details(network: str) -> dict[str, Any] | None:
    """Return the exact Docker network object and labels, or None if absent."""
    if not _docker_network_exists(network):
        return None
    try:
        result = procutil.docker(
            ["network", "inspect", network], capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise RuntimeNetworkProbeError(
            f"[S16] could not inspect existing runtime network {network!r}: {exc}"
        ) from exc
    if result.returncode != 0:
        raise RuntimeNetworkProbeError(
            f"[S16] could not inspect existing runtime network {network!r}: "
            f"{(result.stderr or result.stdout or '').strip()}"
        )
    try:
        inspected = json.loads(result.stdout or "")
    except json.JSONDecodeError as exc:
        raise RuntimeNetworkProbeError(
            f"[S16] docker network inspect {network!r} returned invalid JSON"
        ) from exc
    if (
        not isinstance(inspected, list)
        or len(inspected) != 1
        or not isinstance(inspected[0], dict)
        or inspected[0].get("Name") != network
    ):
        raise RuntimeNetworkProbeError(
            f"[S16] docker network inspect {network!r} did not return exactly "
            "that network"
        )
    details = inspected[0]
    network_id = details.get("Id")
    labels = details.get("Labels")
    if not isinstance(network_id, str) or not _NETWORK_ID_RE.fullmatch(network_id):
        raise RuntimeNetworkProbeError(
            f"[S16] docker network inspect {network!r} returned no full object id"
        )
    if labels is None:
        labels = {}
    if not isinstance(labels, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in labels.items()
    ):
        raise RuntimeNetworkProbeError(
            f"[S16] docker network inspect {network!r} returned malformed labels"
        )
    return {"id": network_id, "labels": labels}


def _verify_and_record_network(
    record: WorktreeInstanceRecord,
    instance_id: str,
    network: str,
    *,
    claim_unlabeled_network: bool,
    require_network_present: bool = False,
) -> WorktreeInstanceRecord:
    """Accept only the recorded Docker object or a network labeled for this ID.

    `claim_unlabeled_network` is a deliberate one-time operator assertion used
    by `worktree adopt` and recovery. It never overrides a conflicting owner
    label and its exact Docker object id is persisted for later comparisons.
    """
    details = _docker_network_details(network)
    if details is None:
        if require_network_present:
            raise RuntimeNetworkVerificationError(
                f"[S16] managed runtime network {network!r} disappeared before "
                "Compose startup; refusing to let Compose resolve or create it"
            )
        if claim_unlabeled_network:
            raise RuntimeNetworkVerificationError(
                f"[S16] no existing runtime network {network!r} is available "
                "to adopt"
            )
        # Keep the last verified object id across an outage/removal. Clearing
        # it here would make a later same-name replacement look like a first
        # observation and erase the evidence needed to reject it.
        return record

    labels = details["labels"]
    labeled_owner = labels.get(_NETWORK_OWNER_LABEL)
    if labeled_owner is not None and labeled_owner != instance_id:
        raise RuntimeNetworkOwnershipError(
            f"[S16] runtime network {network!r} carries owner instance "
            f"{labeled_owner!r}, expected {instance_id!r}"
        )
    if record.network_id is not None and details["id"] == record.network_id:
        return record
    if labeled_owner == instance_id:
        return _record_with_verified_network_id(record, details["id"])
    if (
        claim_unlabeled_network
        and record.network_id is None
        and labeled_owner is None
    ):
        return _record_with_verified_network_id(record, details["id"])

    previous = record.network_id or "not recorded"
    raise RuntimeNetworkOwnershipUnprovenError(
        f"[S16] cannot prove ownership of existing runtime network {network!r}: "
        f"Docker object id is {details['id']!r} (recorded {previous!r}) and it "
        f"does not carry {_NETWORK_OWNER_LABEL}={instance_id!r}; for a known "
        "legacy network, explicitly use `--adopt-existing-network` to record "
        "this exact object"
    )


def _root_committed_at_own_head(ciu_root: Path) -> bool:
    """CIU-247: is *ciu_root* a committed CIU root of ITS OWN checkout?

    The membership half of the same gap as :func:`_own_checkout_committed_roots`:
    the recorded ``root_entries`` are the ALLOCATION-TIME set, so a root
    committed on the judged worktree's branch afterwards is missing from them
    even though the tree carries it. An unreadable checkout is a refusal here —
    only a positive "this checkout does not commit this root" may refuse
    membership.
    """
    from .workspace import CiuWorkspaceError, discover_committed_roots

    try:
        roots = discover_committed_roots(git_toplevel(ciu_root), base="HEAD")
    except (WorktreeError, CiuWorkspaceError) as exc:
        raise RuntimeNetworkVerificationError(
            f"[S16] could not determine whether {ciu_root} is a committed CIU "
            f"root of its own checkout: {exc}"
        ) from exc
    # `discover_committed_roots` already resolves every root it returns.
    return ciu_root.resolve() in roots


def _verify_unrecorded_nested_root_runtime(
    ciu_root: Path,
    shared_record: object,
    *,
    expected_instance_id: str | None,
    expected_network: str,
) -> None:
    """Verify a prepared CIU root whose checkout record belongs to a sibling root.

    A shared checkout has one CIU instance record at its selected root offset,
    while the family record carries prepared identity facts for every committed
    CIU root. A different root offset must prove itself against that entry and
    the runtime family before startup; absence of a per-root record alone does
    not make it unmanaged.

    CIU-247: the entry it must find is the ALLOCATION-TIME set, so a CIU root
    committed on this worktree's branch AFTERWARDS has none. Such a root
    proves itself instead by MEMBERSHIP of its own checkout's committed tree
    (re-derived from that checkout's HEAD) plus the generated-facts identity
    comparison below. A root the checkout does not commit still refuses, and
    both refusals name their remedies.
    """
    metadata = shared_record.metadata
    raw_selected_offset = metadata.get("ciu_root_offset")
    if not isinstance(raw_selected_offset, str):
        raise RuntimeNetworkVerificationError(
            "[S16] shared CIU checkout has no selected root offset"
        )
    selected_offset = Path(raw_selected_offset)
    if selected_offset.is_absolute() or ".." in selected_offset.parts:
        raise RuntimeNetworkVerificationError(
            f"[S16] shared CIU checkout has unsafe selected root offset {selected_offset}"
        )
    logical_name = shared_record.labels.get("ciu.logical_name", "unknown")
    root_offset = _ciu_root_offset(ciu_root)
    if root_offset == selected_offset:
        raise RuntimeNetworkVerificationError(
            f"[S16] managed checkout {logical_name!r} at {ciu_root} has no CIU "
            f"instance record; run `ciu worktree ensure {logical_name}` to restore it"
        )

    entries = metadata.get("root_entries")
    if not isinstance(entries, list):
        raise RuntimeNetworkVerificationError(
            "[S16] shared CIU checkout has no valid committed root entries"
        )
    offset_text = root_offset.as_posix() if root_offset != Path(".") else "."
    matches = [
        entry for entry in entries
        if isinstance(entry, dict)
        and entry.get("offset") == offset_text
    ]
    # CIU-247: both remedies the refusal used to leave unstated.
    committed_root_absent_remedy = (
        "Remedy: commit the root marker on this branch (or create the worktree "
        "from a base that already contains it) and run `ciu worktree ensure "
        f"{logical_name}`, which re-derives this checkout's committed root set."
    )
    if len(matches) > 1:
        raise RuntimeNetworkVerificationError(
            f"[S16] nested CIU root {ciu_root} has {len(matches)} committed "
            "runtime entries; expected exactly one. "
            "Remedy: remove the duplicate recorded entry by re-deriving the set "
            f"with `ciu worktree ensure {logical_name}`."
        )
    entry: dict[str, Any] | None = matches[0] if matches else None
    if entry is None:
        # CIU-247: `root_entries` is persisted at allocation from the PRIMARY
        # worktree at the fork point, so a CIU root committed on THIS worktree's
        # branch afterwards has no entry although the tree being judged carries
        # it. Membership is re-derived from this checkout's own HEAD before
        # refusing; a root that is genuinely not committed there still refuses
        # (S16 is not weakened), now with both remedies named.
        if not _root_committed_at_own_head(ciu_root):
            raise RuntimeNetworkVerificationError(
                f"[S16] nested CIU root {ciu_root} has {len(matches)} committed "
                "runtime entries; expected exactly one. "
                + committed_root_absent_remedy
            )
    try:
        actual_instance_id, actual_network = _runtime_identity(ciu_root)
    except WorktreeError as exc:
        raise RuntimeNetworkVerificationError(str(exc)) from exc
    if (
        expected_instance_id != actual_instance_id
        or expected_network != actual_network
        or (
            entry is not None
            and (
                entry.get("root_instance_id") != actual_instance_id
                or entry.get("network") != actual_network
                or entry.get("state") != "ready"
            )
        )
    ):
        raise RuntimeNetworkVerificationError(
            f"[S16] nested CIU root {ciu_root} runtime identity does not match "
            "its committed shared-workspace entry"
        )

    snapshot = metadata.get(_CIU_WORKTREE_RECORD_METADATA)
    if not isinstance(snapshot, dict):
        raise RuntimeNetworkVerificationError(
            "[S16] shared CIU checkout has no parent instance snapshot for "
            "nested-root verification"
        )
    record_path = (
        Path(shared_record.worktree_path) / selected_offset / WORKTREE_INSTANCE_RECORD
    )
    try:
        parent_record = _record_from_dict(snapshot, record_path)
    except WorktreeError as exc:
        raise RuntimeNetworkVerificationError(
            f"[S16] cannot verify nested-root runtime from the shared snapshot: {exc}"
        ) from exc
    nested_record = replace(
        parent_record,
        logical_name=f"#{parent_record.logical_name}@{offset_text}",
        ciu_root_offset=root_offset,
        instance_id=actual_instance_id,
        network=actual_network,
        network_id=None,
        state="ready",
    )
    _check_runtime_collision(
        ciu_root, nested_record, actual_instance_id, actual_network
    )
    # Nested roots have no separate CIU instance record in which to persist a
    # network object id. Requiring the exact owner label still rejects an
    # unlabelled or foreign same-name object before CIU can attach to it.
    _verify_and_record_network(
        nested_record,
        actual_instance_id,
        actual_network,
        claim_unlabeled_network=False,
    )


def verify_own_runtime_network(
    ciu_root: Path,
    *,
    expected_instance_id: str | None,
    expected_network: str,
    allow_allocating_instance: bool = False,
    allocation_lock_held: bool = False,
    require_network_present: bool = False,
) -> WorktreeInstanceRecord | None:
    """Verify and checkpoint this managed checkout's live runtime network.

    Unmanaged and rootless checkouts remain untouched. A managed checkout must
    be ready and its generated identity must match the saved record before it
    may start. The explicit allocation-time caller may also verify a matching
    allocating record after identity preflight. An absent network is allowed
    so the normal startup path can create it; a second call then verifies and
    records the new Docker object. A final pre-Compose caller sets
    ``require_network_present`` so Compose cannot resolve or create a network
    that disappeared after the normal startup check.
    """
    ciu_root = Path(ciu_root).resolve()
    if allocation_lock_held and not allow_allocating_instance:
        raise RuntimeNetworkVerificationError(
            "[S16] internal allocation-lock reuse requires an allocating-record check"
        )
    lock = (
        nullcontext()
        if allocation_lock_held or _git_family_absent(ciu_root)
        else _allocation_lock(ciu_root)
    )
    with lock:
        record = read_own_instance_record(ciu_root)
        if record is None:
            try:
                shared_record = _shared_record_for_checkout(ciu_root)
            except WorktreeError as exc:
                raise RuntimeNetworkVerificationError(
                    f"[S16] could not determine whether {ciu_root} is a managed "
                    f"checkout without its CIU record: {exc}"
                ) from exc
            if shared_record is not None and shared_record.purpose == "ciu":
                if not isinstance(
                    shared_record.labels.get("ciu.logical_name"), str
                ):
                    raise RuntimeNetworkVerificationError(
                        "[S16] shared CIU checkout has no valid logical-name label"
                    )
                _verify_unrecorded_nested_root_runtime(
                    ciu_root,
                    shared_record,
                    expected_instance_id=expected_instance_id,
                    expected_network=expected_network,
                )
            return None
        # CIU-197: an ADOPT writes its durable no-reset marker as
        # `recovery-required` from the very first record (see
        # `_finish_allocation`), so the allocation-time caller must also
        # accept that state for an adopted record, or every adopt (and every
        # `ensure` resume of one) refuses its own env-generation child.
        allocating_state = record.state == "allocating" or (
            record.state == "recovery-required" and record.adopted is True
        )
        if record.state != "ready" and not (
            allow_allocating_instance and allocating_state
        ):
            raise RuntimeNetworkVerificationError(
                f"[S16] managed worktree {record.logical_name!r} is "
                f"{record.state!r}; run `ciu worktree ensure "
                f"{record.logical_name}` before starting it"
            )
        if record.instance_id is None and record.network is None:
            if _ciu_root_marker_present(ciu_root):
                raise RuntimeNetworkVerificationError(
                    f"[S16] managed CIU root {ciu_root} has no saved runtime "
                    f"identity; run `ciu worktree ensure {record.logical_name}`"
                )
            return record
        if (
            expected_instance_id != record.instance_id
            or expected_network != record.network
        ):
            raise RuntimeNetworkVerificationError(
                f"[S16] generated runtime identity for {ciu_root} does not match "
                "its managed worktree record. "
                + _IDENTITY_MISMATCH_REMEDY.format(name=record.logical_name)
            )
        try:
            _check_runtime_collision(
                ciu_root, record, record.instance_id, record.network
            )
        except RuntimeNetworkOwnershipError:
            _mark_recovery(record, "runtime-collision")
            raise
        try:
            verified = _verify_and_record_network(
                record,
                record.instance_id,
                record.network,
                claim_unlabeled_network=False,
                require_network_present=require_network_present,
            )
        except RuntimeNetworkOwnershipError:
            _mark_recovery(record, "runtime-collision")
            raise
        except RuntimeNetworkOwnershipUnprovenError:
            _mark_recovery(record, "runtime-verification-failed")
            raise
        if verified != record:
            shared_context = _shared_record_for_checkout(ciu_root)
            if shared_context is not None:
                _write_shared_ciu_record_snapshot(shared_context, verified)
            _write_instance_record(verified)
        return verified


def _record_with_verified_network_id(
    record: WorktreeInstanceRecord,
    network_id: str,
) -> WorktreeInstanceRecord:
    """Persist network evidence using the current record schema."""
    return replace(
        record,
        schema_version=max(
            record.schema_version, WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION
        ),
        checkout_reset_pending=False,
        network_id=network_id,
    )


def _mark_recovery(record: WorktreeInstanceRecord, status: str) -> WorktreeInstanceRecord:
    failed = replace(record, state="recovery-required", recovery_status=status)
    _write_instance_record(failed)
    return failed


def _allocated_commit_sha(
    record: WorktreeInstanceRecord,
    workspace_context: object,
    *,
    require_current_head: bool = False,
) -> str:
    """Return the saved allocation commit, refusing to infer a moved target.

    New CIU-created records carry their post-checkout fork point. Adopted and
    older records use their saved full-SHA target when available; records with
    only a symbolic base may use the shared workspace's base commit, but only
    while the checkout still points at that commit.
    """
    commit = record.fork_point_sha
    if commit is None and _FULL_SHA_RE.fullmatch(record.base_ref):
        commit = record.base_ref

    if require_current_head or record.fork_point_sha is None:
        head = _git(
            ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
            record.git_worktree_path,
        )
        current = head.stdout.strip() if head.returncode == 0 else ""
        if commit is None:
            workspace_base = getattr(workspace_context, "base_commit", None)
            valid_workspace_base = (
                isinstance(workspace_base, str)
                and _FULL_SHA_RE.fullmatch(workspace_base)
            )
            if valid_workspace_base and current == workspace_base:
                commit = workspace_base
            elif valid_workspace_base and _FULL_SHA_RE.fullmatch(current):
                raise WorktreeError(
                    f"[CIU-107] [S16] worktree HEAD moved from recorded allocation commit "
                    f"{workspace_base!r} (current HEAD is {current}); refusing "
                    "to infer roots or reset the checkout"
                )
            else:
                detail = (head.stderr or head.stdout).strip() or (
                    f"workspace base={workspace_base or 'missing'}, "
                    f"current HEAD={current or 'unreadable'}"
                )
                raise WorktreeError(
                    f"[S16] could not determine the allocated worktree commit at "
                    f"{record.git_worktree_path}; refusing to infer it from the "
                    f"current checkout: {detail}"
                )
        elif not _FULL_SHA_RE.fullmatch(current) or current != commit:
            raise WorktreeError(
                f"[CIU-107] [S16] worktree HEAD moved from recorded allocation commit "
                f"{commit!r} (current HEAD is {current or 'unreadable'}); "
                "refusing to infer roots or reset the checkout"
            )

    if not isinstance(commit, str) or not _FULL_SHA_RE.fullmatch(commit):
        raise WorktreeError(
            "[S16] allocation commit is unavailable from both the CIU "
            "record and shared workspace record"
        )
    return commit


def _assert_explicit_ensure_base_matches(
    repo_root: Path,
    record: WorktreeInstanceRecord,
    requested_base: str,
) -> None:
    """Require an explicit ensure base to name the saved allocation commit."""
    resolved = _git(
        ["rev-parse", "--verify", "--quiet", "--end-of-options",
         f"{requested_base}^{{commit}}"],
        repo_root,
    )
    requested = resolved.stdout.strip() if resolved.returncode == 0 else ""
    if not _FULL_SHA_RE.fullmatch(requested):
        raise WorktreeError(
            f"[S16] ensure --base {requested_base!r} does not "
            "resolve to a commit in the selected Git family"
        )

    saved = record.fork_point_sha
    if saved is None and _FULL_SHA_RE.fullmatch(record.base_ref):
        saved = record.base_ref
    if saved is None:
        workspace_context = _shared_record_for_checkout(record.git_worktree_path)
        workspace_base = getattr(workspace_context, "base_commit", None)
        head = _git(
            ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
            record.git_worktree_path,
        )
        current = head.stdout.strip() if head.returncode == 0 else ""
        if (
            isinstance(workspace_base, str)
            and _FULL_SHA_RE.fullmatch(workspace_base)
            and current == workspace_base
        ):
            saved = workspace_base
    if saved is None or not _FULL_SHA_RE.fullmatch(saved):
        raise WorktreeError(
            f"[S16] cannot compare ensure --base {requested_base!r} "
            f"with {record.logical_name!r}: the allocation commit is not recorded "
            "or provable; omit --base to resume this existing worktree"
        )
    if requested != saved:
        raise WorktreeError(
            f"[S16] ensure base mismatch for {record.logical_name!r}: requested "
            f"{requested_base!r} resolves to {requested}, but the "
            f"recorded allocation commit is {saved}"
        )


def _assert_allocation_checkout_reset_is_safe(
    record: WorktreeInstanceRecord,
) -> None:
    """Refuse to repeat an uncheckpointed checkout over any local work.

    `create_workspace()` deliberately adds a linked checkout with
    `--no-checkout`. This check is used only by the synchronous first
    allocation, before its one reset attempt. The durable
    `checkout_reset_pending` marker is written first; if the reset may have
    run but its exact HEAD was not checkpointed, `ensure()` refuses instead
    of calling this helper again. This is important because a pristine
    no-checkout index and a populated checkout whose tracked files were all
    staged for deletion have the same Git status.
    """
    checkout = record.git_worktree_path
    status = _git(
        ["status", "--porcelain=v1", "-z", "--untracked-files=all",
         "--ignored=matching"], checkout
    )
    if status.returncode != 0:
        raise WorktreeError(
            f"[S16] cannot safely resume {record.logical_name!r}: could not inspect "
            f"the incomplete checkout at {checkout}: "
            f"{(status.stderr or status.stdout).strip()}"
        )
    entries = [entry for entry in status.stdout.split("\0") if entry]
    if not entries:
        return

    tracked = _git(["ls-tree", "-r", "--name-only", "-z", "HEAD"], checkout)
    if tracked.returncode != 0:
        raise WorktreeError(
            f"[S16] cannot safely resume {record.logical_name!r}: could not inspect "
            f"the allocated tree at {checkout}: "
            f"{(tracked.stderr or tracked.stdout).strip()}"
        )
    tracked_paths = {path for path in tracked.stdout.split("\0") if path}
    record_path = record.record_path.relative_to(checkout).as_posix()
    missing_tracked: set[str] = set()
    unexpected: list[str] = []
    for entry in entries:
        code, path = entry[:2], entry[3:]
        # A --no-checkout worktree has an empty index, so porcelain reports
        # each tree path as a staged deletion (`D `), not a worktree deletion
        # (` D`). Compare against HEAD's tree; `ls-files` is empty here.
        if code == "D " and path in tracked_paths:
            missing_tracked.add(path)
        elif code in {"??", "!!"} and path == record_path:
            # The CIU lifecycle record is intentionally untracked and
            # locally excluded. Porcelain can still report it in callers that
            # provide a partial/fixture exclude, so whitelist only this exact
            # file rather than ignoring arbitrary untracked/ignored content.
            continue
        else:
            unexpected.append(entry)
    if unexpected or missing_tracked != tracked_paths:
        preview = ", ".join(repr(entry[:120]) for entry in entries[:4])
        if len(entries) > 4:
            preview += f", … ({len(entries)} total entries)"
        raise WorktreeError(
            f"[S16] cannot safely resume {record.logical_name!r}: the incomplete "
            f"checkout at {checkout} is not wholly unpopulated: "
            f"{len(missing_tracked)}/{len(tracked_paths)} tracked paths are absent "
            f"and git status reported {preview or 'no entries'}. Inspect it before "
            "retrying `ciu worktree ensure`."
        )



def _committed_root_entries(
    repo_root: Path,
    record: WorktreeInstanceRecord,
    workspace_context: object | None,
    *,
    prepare: bool,
    persist: bool,
    allocation_commit: str | None = None,
    verify_persisted: bool = False,
    preflight_selected_root: Callable[[], None] | None = None,
    prepare_selected_root: Callable[[], None] | None = None,
    publish_ready: Callable[[], None] | None = None,
) -> tuple[list[dict[str, Any]], bool | None]:
    """Read or prepare every CIU root committed at this checkout's exact HEAD."""
    from . import workspace as workspace_adapter
    from .workspace_env import generate_ciu_env, read_generated_facts

    if workspace_context is None:
        raise WorktreeError(
            "[S16] cannot certify worktree readiness without its shared "
            "workspace record for committed-root metadata"
        )
    # The fork point is the checkout selected by this allocation. A later
    # ensure may run after the branch has acquired commits of its own; using
    # today's HEAD would silently change which roots the original allocation
    # was required to prepare. Adopt records have no fork point, but their
    # durable base_ref is the exact HEAD captured before the first write.
    commit = allocation_commit or _allocated_commit_sha(record, workspace_context)

    primary = primary_worktree_root(repo_root).resolve()
    # CIU-247: the allocation-time set is enumerated in the PRIMARY worktree at
    # the record's fork point, and only there. A CIU root committed LATER on the
    # judged worktree's branch has no marker in that primary tree, so it can
    # never enter `root_entries` — which is why the runtime verification refused
    # with "0 committed runtime entries" and why `ensure` re-derived the same
    # stale set. When the record's selected root lives inside its own linked
    # checkout, that checkout IS the tree being judged: its own HEAD joins the
    # allocation set (which stays the required minimum, so CIU-107's
    # moved-target rule is untouched), and every offset is computed relative to
    # the tree that produced it.
    enumeration: list[tuple[Path, str]] = [(primary, commit)]
    own_checkout = _own_checkout_committed_roots(record, primary)
    if own_checkout is not None:
        enumeration.append((own_checkout[0], "HEAD"))

    physical_primary = Path(workspace_context.physical_worktree_path)
    specs: list[tuple[Path, Path, object]] = []
    seen_offsets: set[Path] = set()
    for enumeration_root, enumeration_base in enumeration:
        for discovered in workspace_adapter.discover_committed_roots(
            enumeration_root, base=enumeration_base
        ):
            relative = discovered.relative_to(enumeration_root)
            if relative in seen_offsets:
                continue
            seen_offsets.add(relative)
            target_root = (record.git_worktree_path / relative).resolve()
            if not _ciu_root_marker_present(target_root):
                raise WorktreeError(
                    f"[S16] committed CIU root marker did not materialize at {target_root}"
                )
            root_context = workspace_adapter.context_for_root(
                target_root, physical_git_root=physical_primary
            )
            specs.append((relative, target_root, root_context))

    workspace_adapter.assert_root_identity_distinct(
        [root_context for _relative, _target_root, root_context in specs]
    )
    ordered_specs = sorted(specs, key=lambda item: str(item[0]))
    selected_root_found = any(
        target_root.resolve() == record.ciu_root.resolve()
        for _relative, target_root, _root_context in ordered_specs
    )
    if (preflight_selected_root or prepare_selected_root) and not selected_root_found:
        raise WorktreeError(
            f"[S16] selected CIU root {record.ciu_root} is absent from the "
            f"committed root set at {commit}"
        )

    root_entries: list[dict[str, Any]] = []
    with ExitStack() as locks:
        for _relative, _target_root, root_context in ordered_specs:
            locks.enter_context(workspace_adapter.root_lock(root_context))
        if prepare and preflight_selected_root is not None:
            # Validate the selected root's identity collision before creating
            # generated files in any sibling root.
            preflight_selected_root()
        for relative, target_root, root_context in ordered_specs:
            selected_root = target_root.resolve() == record.ciu_root.resolve()
            if prepare and selected_root:
                if prepare_selected_root is not None:
                    prepare_selected_root()
            elif prepare:
                generate_ciu_env(target_root, notice_stream=None)
            facts = read_generated_facts(target_root)
            root_entries.append({
                "offset": relative.as_posix() if relative != Path(".") else ".",
                "generated_facts_path": str(
                    workspace_adapter._shared().canonical_path(
                        target_root / "ciu.instance.generated.toml"
                    )
                ),
                "root_instance_id": root_context.root_instance_id,
                "workspace_id": root_context.workspace_id,
                "network": facts.get("network", ""),
                "state": "ready",
            })
        if persist:
            # Keep per-root locks until the matching aggregate metadata is
            # committed, so no generated identity can change between read and
            # the readiness evidence write.
            _write_committed_root_entries(workspace_context, root_entries)
            if publish_ready is not None:
                # Keep every root lock until the CIU-facing completion claim
                # is durable as well as the shared aggregate evidence.
                publish_ready()
        elif verify_persisted:
            # Read the aggregate metadata before releasing root locks. A
            # concurrent root regeneration cannot invalidate the facts
            # between this comparison and ensure()'s ready fast return.
            shared = _shared_worktree()
            with shared.workspace_lock(workspace_context.git_common_dir):
                generic_record = shared.read_record(workspace_context.record_path)
            return root_entries, generic_record.metadata.get("root_entries") == root_entries
    return root_entries, True if persist else None


def _own_checkout_committed_roots(
    record: WorktreeInstanceRecord, primary: Path
) -> tuple[Path, tuple[Path, ...]] | None:
    """CIU-247: the JUDGED checkout's own committed CIU roots, when it is one.

    ``(toplevel, committed roots)`` for the checkout this record judges, or
    ``None`` when that checkout is the primary worktree (there the shared-base
    rule stays the whole answer: the allocation commit is what that checkout's
    sibling set means and CIU-107 still refuses a moved primary HEAD), and when
    the record's selected CIU root lies outside its recorded checkout.

    A checkout whose own HEAD cannot be enumerated is a REFUSAL, never a silent
    fall-back to the recorded set: "could not look" and "there is nothing there"
    are different answers, and only the second one may reuse the stale set.
    """
    judged = Path(record.git_worktree_path).resolve()
    if judged == primary:
        return None
    try:
        Path(record.ciu_root).resolve().relative_to(judged)
    except ValueError:
        return None

    from .workspace import CiuWorkspaceError, discover_committed_roots

    try:
        roots = discover_committed_roots(judged, base="HEAD")
    except CiuWorkspaceError as exc:
        raise WorktreeError(
            f"[CIU-247] [S16] could not enumerate the committed CIU roots of the "
            f"judged checkout {judged} at its own HEAD: {exc}"
        ) from exc
    return judged, roots


def _write_committed_root_entries(
    workspace_context: object | None,
    root_entries: list[dict[str, Any]],
) -> None:
    if workspace_context is None:
        raise WorktreeError(
            "[S16] cannot persist committed-root metadata without a shared "
            "workspace context"
        )
    shared = _shared_worktree()
    # Preserve opaque metadata and lease updates across this atomic read-modify-write.
    with shared.workspace_lock(workspace_context.git_common_dir):
        generic_record = shared.read_record(workspace_context.record_path)
        shared.write_record(
            replace(
                generic_record,
                metadata={
                    **dict(generic_record.metadata),
                    "root_entries": root_entries,
                },
            )
        )


def _write_shared_ciu_record_snapshot(
    workspace_context: object | None,
    record: WorktreeInstanceRecord,
    *,
    checkout_reset_phase: str | None = None,
) -> None:
    """Keep the recoverable CIU allocation snapshot in the shared record."""
    if workspace_context is None:
        raise WorktreeError(
            "[S16] cannot checkpoint CIU record recovery without a shared workspace"
        )
    if (
        checkout_reset_phase is not None
        and checkout_reset_phase not in _CIU_CHECKOUT_RESET_PHASES
    ):
        raise WorktreeError(
            f"[S16] invalid durable checkout-reset phase {checkout_reset_phase!r}"
        )
    snapshot = record
    if record.state == "ready":
        if record.schema_version >= WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION:
            snapshot = replace(snapshot, initial_overlay=None)
        if record.schema_version >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION:
            snapshot = replace(snapshot, initial_overlay_pending=False)
        if record.schema_version >= WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION:
            snapshot = replace(snapshot, checkout_reset_pending=False)

    shared = _shared_worktree()
    with shared.workspace_lock(workspace_context.git_common_dir):
        generic_record = shared.read_record(workspace_context.record_path)
        metadata = {
            **dict(generic_record.metadata),
            _CIU_WORKTREE_RECORD_METADATA: snapshot.to_dict(),
        }
        if checkout_reset_phase is not None:
            metadata[_CIU_CHECKOUT_RESET_PHASE_METADATA] = checkout_reset_phase
        shared.write_record(replace(generic_record, metadata=metadata))


def _shared_checkout_reset_phase(workspace_context: object | None) -> str | None:
    """Read the durable first-reset phase from the family-owned record."""
    if workspace_context is None:
        raise WorktreeError(
            "[S16] cannot recover the checkout reset without its shared workspace record"
        )
    shared = _shared_worktree()
    with shared.workspace_lock(workspace_context.git_common_dir):
        generic_record = shared.read_record(workspace_context.record_path)
    phase = generic_record.metadata.get(_CIU_CHECKOUT_RESET_PHASE_METADATA)
    if phase is not None and phase not in _CIU_CHECKOUT_RESET_PHASES:
        raise WorktreeError(
            f"[S16] shared workspace has invalid checkout-reset phase {phase!r}"
        )
    return phase


def _ready_roots_are_complete(
    repo_root: Path,
    record: WorktreeInstanceRecord,
    workspace_context: object | None,
) -> bool:
    """Recognize historical ready records before ensure fast-returns."""
    if workspace_context is None:
        return False
    try:
        commit = _allocated_commit_sha(record, workspace_context)
        _entries, matches = _committed_root_entries(
            repo_root, record, workspace_context, prepare=False, persist=False,
            allocation_commit=commit, verify_persisted=True,
        )
        return matches is True
    except Exception:
        # ensure() first demotes this unverifiable claim, then retries through
        # the normal path, which gives a concrete refusal if provenance or
        # generated facts cannot be established.
        return False


def _finish_allocation(
    repo_root: Path,
    record: WorktreeInstanceRecord,
    *,
    checkout_required: bool,
    claim_unlabeled_network: bool = False,
    workspace_context: object | None = None,
    recover_initial_overlay: bool = False,
) -> WorktreeInstanceRecord:
    if workspace_context is None:
        _mark_recovery(record, "env-generation-failed")
        raise WorktreeError(
            "[S16] cannot certify worktree readiness without its shared "
            "workspace record"
        )
    if checkout_required:
        if (
            record.schema_version < WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION
            or record.checkout_reset_pending is not True
        ):
            raise WorktreeError(
                f"[S16] cannot perform the initial checkout reset for "
                f"{record.logical_name!r}: its durable reset phase is missing"
            )
        reset_phase = _shared_checkout_reset_phase(workspace_context)
        if reset_phase != "not-started":
            raise WorktreeError(
                f"[S16] cannot perform the initial checkout reset for "
                f"{record.logical_name!r}: its shared phase is {reset_phase!r}, "
                "not definitely `not-started`"
            )
        # Persist that the destructive operation may begin before invoking Git.
        # If the process stops during reset, recovery stays operator-directed.
        _assert_allocation_checkout_reset_is_safe(record)
        _write_shared_ciu_record_snapshot(
            workspace_context, record, checkout_reset_phase="started"
        )
        checkout = _git(["reset", "--hard", record.base_ref], record.git_worktree_path)
        if checkout.returncode != 0:
            _mark_recovery(record, "checkout-incomplete")
            raise WorktreeError(
                f"[S16] allocated {record.git_worktree_path}, but checkout of "
                f"{record.base_ref!r} failed: {(checkout.stderr or checkout.stdout).strip()}. "
                f"Resume with `ciu worktree ensure {record.logical_name}`."
            )
        # CIU-106: capture the fork point from the linked checkout after the
        # reset. `base_ref` is already the immutable commit snapshot validated
        # before allocation, so this value must equal it; reading HEAD here
        # also verifies that the exact intended tree was checked out.
        head = _git(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
                    record.git_worktree_path)
        candidate = head.stdout.strip() if head.returncode == 0 else ""
        if not _FULL_SHA_RE.fullmatch(candidate):
            _mark_recovery(record, "checkout-incomplete")
            raise WorktreeError(
                f"[S16] checkout of {record.base_ref!r} completed for "
                f"{record.git_worktree_path}, but CIU could not checkpoint its "
                "exact HEAD. The initial reset will not be repeated automatically."
            )
        # The reset result and cleared pending marker are published together.
        # Publish the exact checked-out commit in the shared snapshot before
        # the local record. If the local record is then lost, recovery knows
        # the reset completed and does not need to repeat it.
        record = replace(
            record,
            fork_point_sha=candidate,
            checkout_reset_pending=False,
        )
        _write_shared_ciu_record_snapshot(
            workspace_context, record, checkout_reset_phase="complete"
        )
        _write_instance_record(record)

    # An adopt record carries a durable no-reset marker from its first write.
    # Keep it through all initialization, including nested-root preparation.
    adopting = record.adopted is True and record.fork_point_sha is None
    allocating = replace(
        record,
        state="recovery-required" if adopting else "allocating",
        recovery_status="env-generation-failed" if adopting else None,
    )
    _write_instance_record(allocating)
    recovery_status = "env-generation-failed"

    try:
        # CIU-135: the exact rendered overlay intent is checkpointed in the
        # initial record before allocation mutates the checkout. Publish or
        # verify that payload only after a new checkout has been reset and its
        # fork point saved. An interruption before publication then leaves a
        # checkout that `ensure` can safely resume; a ready checkout's local
        # overlay remains operator-owned and is never rewritten here.
        if (
            recover_initial_overlay
            and allocating.schema_version
            >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION
            and allocating.initial_overlay_pending
        ):
            _ensure_initial_overlay(allocating)

        # A generic Git worktree can lack a root marker while still containing
        # committed nested CIU roots. Prepare all of them before publishing
        # this aggregate record as ready.
        selected_root_identity: tuple[str, str] | None = None

        def preflight_selected_root() -> None:
            nonlocal allocating, recovery_status, selected_root_identity
            rc = _generate_env_in(record.ciu_root, identity_only=True)
            if rc != 0:
                raise WorktreeError(
                    f"[S16] worktree exists at {record.git_worktree_path}, but "
                    f"`ciu env generate` failed in {record.ciu_root} (exit {rc}). "
                    f"Resume with `ciu worktree ensure {record.logical_name}`."
                )
            instance_id, network = _runtime_identity(record.ciu_root)
            try:
                _check_runtime_collision(repo_root, allocating, instance_id, network)
            except RuntimeNetworkOwnershipError:
                recovery_status = "runtime-collision"
                raise
            except RuntimeNetworkVerificationError:
                recovery_status = "runtime-verification-failed"
                raise
            try:
                allocating = _verify_and_record_network(
                    allocating,
                    instance_id,
                    network,
                    claim_unlabeled_network=claim_unlabeled_network,
                )
            except RuntimeNetworkOwnershipError:
                recovery_status = "runtime-collision"
                raise
            except RuntimeNetworkVerificationError:
                recovery_status = "runtime-verification-failed"
                raise
            allocating = replace(
                allocating, instance_id=instance_id, network=network,
            )
            _write_instance_record(allocating)

            selected_root_identity = (instance_id, network)

        def prepare_selected_root() -> None:
            nonlocal allocating, recovery_status
            if selected_root_identity is None:
                raise WorktreeError(
                    "[S16] selected root identity preflight did not complete"
                )
            instance_id, network = selected_root_identity
            rc = _generate_env_in(
                record.ciu_root, allocation_lock_held=True
            )
            if rc != 0:
                raise WorktreeError(
                    f"[S16] worktree exists at {record.git_worktree_path}, but full "
                    f"`ciu env generate` failed in {record.ciu_root} (exit {rc}). "
                    f"Resume with `ciu worktree ensure {record.logical_name}`."
                )
            confirmed_id, confirmed_network = _runtime_identity(record.ciu_root)
            if (confirmed_id, confirmed_network) != (instance_id, network):
                recovery_status = "runtime-verification-failed"
                raise WorktreeError(
                    "[S16] runtime identity changed between identity-only and full env generation"
                )
            try:
                allocating = _verify_and_record_network(
                    allocating,
                    instance_id,
                    network,
                    claim_unlabeled_network=claim_unlabeled_network,
                )
            except RuntimeNetworkOwnershipError:
                recovery_status = "runtime-collision"
                raise
            except RuntimeNetworkVerificationError:
                recovery_status = "runtime-verification-failed"
                raise
            _write_instance_record(allocating)

        def publish_ready() -> None:
            ready = replace(
                allocating,
                state="ready",
                recovery_status=None,
                **(
                    {"initial_overlay_pending": False}
                    if allocating.schema_version
                    >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION
                    else {}
                ),
            )
            # The shared snapshot is written first. If the process stops
            # before the checkout-local record replacement, `ensure` can
            # restore this ready state without replaying initial overlay data.
            _write_shared_ciu_record_snapshot(
                workspace_context,
                ready,
                checkout_reset_phase=("complete" if not ready.adopted else None),
            )
            _write_instance_record(ready)

        _committed_root_entries(
            repo_root, allocating, workspace_context, prepare=True, persist=True,
            preflight_selected_root=(
                preflight_selected_root
                if _ciu_root_marker_present(record.ciu_root) else None
            ),
            prepare_selected_root=(
                prepare_selected_root
                if _ciu_root_marker_present(record.ciu_root) else None
            ),
            publish_ready=publish_ready,
        )
    except Exception as exc:
        _mark_recovery(allocating, recovery_status)
        if isinstance(exc, WorktreeError):
            raise
        raise WorktreeError(
            f"[S16] multi-root preparation failed in {record.git_worktree_path}: {exc}"
        ) from exc

    return replace(
        allocating,
        state="ready",
        recovery_status=None,
        **(
            {"initial_overlay_pending": False}
            if allocating.schema_version
            >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION
            else {}
        ),
    )


def _local_base_branch(repo_root: Path, base: str, base_commit: str) -> str | None:
    """The short LOCAL branch name *base* denotes iff it still points at
    *base_commit*; ``None`` for every other spelling (tag, SHA, remote-tracking
    ref, ``HEAD``) or a branch that moved since the commit was frozen."""
    name = base[len("refs/heads/"):] if base.startswith("refs/heads/") else base
    if not _valid_base_branch_ref(name):
        return None
    # `rev-parse refs/heads/<name>^{commit}` also accepts revision syntax
    # (`main~0`, `main^0`, `main@{0}`); `show-ref --verify` names exactly one
    # existing ref, so only a real local branch gets through.
    exact = _git(["show-ref", "--verify", "--quiet", f"refs/heads/{name}"], repo_root)
    if exact.returncode != 0:
        return None
    resolved = _git(
        ["rev-parse", "--verify", "--quiet", "--end-of-options",
         f"refs/heads/{name}^{{commit}}"],
        repo_root,
    )
    if resolved.returncode != 0 or resolved.stdout.strip() != base_commit:
        return None
    return name


def require_current_primary_facts(repo_root: Path) -> None:
    """CIU-180: refuse early, naming the PRIMARY root, when its facts are outdated.

    Worktree operations read the primary CIU root's generated identity (image
    map comparison, family admission). A schema-v1 / header-less file written
    by an older CIU there cannot be repaired from inside a linked checkout, so
    the refusal must name the primary root and the command to run THERE.
    """
    from .workspace_env import (
        WorkspaceEnvError,
        generated_facts_path,
        read_generated_facts,
    )

    try:
        primary = primary_ciu_root(Path(repo_root).resolve())
    except WorktreeError:
        return  # not a resolvable family: the caller's own checks report it
    if not generated_facts_path(primary).is_file():
        return
    try:
        read_generated_facts(primary, allow_repair=False)
    except WorkspaceEnvError as exc:
        raise WorktreeError(
            f"[CIU-180] the primary checkout's generated facts are not current "
            f"({exc}). Run `ciu env generate` in the primary CIU root "
            f"(cd {shlex.quote(str(primary))} && ciu env generate), then retry. "
            "If `ciu env generate` itself refuses because the primary stack is "
            "still running, stop that stack first (the refusal names the exact "
            "`ciu clean --identity <old id>` to run), rerun `ciu env generate`, "
            "then retry; no worktree can be prepared from outdated primary facts."
        ) from exc


def _report_docker_endpoint_for_preparation(repo_root: Path) -> None:
    """CIU-239: say, BEFORE any Git work, when the new checkout gets no gid.

    Preparation never REQUIRES the Docker socket (CIU-161: the new checkout's
    ``ciu env generate`` child runs with ``CIU_PREPARE_WITHOUT_DOCKER_GID=1``), so
    a missing endpoint yields an empty ``docker_gid`` rather than a failure. What
    was wrong is the ordering and the wording: the operator learned it only after
    the checkout and both records existed, from a message that advised exporting
    ``DOCKER_GID`` — an input CIU-160 removed. This reports the same fact once,
    BEFORE ``create`` touches the Git family, naming every path tried and both
    supported escapes. A root that declares ``[ciu] offline = true`` in its own
    ``ciu.global.defaults.toml.j2`` writes the placeholder instead and needs no
    socket at all, so it gets no line.

    Refusing here instead would reverse CIU-161's shipped decision ("preparing a
    worktree must not require the Docker socket"); a later verb that STARTS
    containers is where the hard, remedy-bearing refusal belongs, and it names
    the same two escapes.
    """
    from .workspace_env import (
        DockerGidUnavailableError,
        _detect_docker_gid,
        offline_declared,
    )

    if offline_declared(repo_root):
        return
    try:
        _detect_docker_gid()
    except DockerGidUnavailableError as exc:
        print(
            "[INFO] preparing this worktree without a Docker group id: its "
            f"generated identity will carry an empty docker_gid. {exc} "
            "This checkout has no rendered ciu.global.toml: `ciu worktree "
            "create` is prepare-only (CIU-161) and renders NO ciu template, "
            "so `ciu render` or `ciu up` renders it later — and both need the "
            "reachable Docker endpoint named above (set DOCKER_HOST to this "
            "environment's socket first). A consumer that reads the file "
            "before either has run is reading an ABSENT file, not a "
            "misdirected CIU.",
            flush=True,
        )


def _allocation_remedy(exc: Exception, logical_name: str) -> str:
    """Remedy text for a refused allocation whose path is still recorded (CIU-174)."""
    if "already recorded" not in str(exc):
        return ""
    return (
        "\n[S16] a record for that path remains in the shared workspace registry "
        "(typically after the checkout was removed with `git worktree remove` by hand). "
        f"Resume it with `ciu worktree ensure {logical_name}`, then discard it with "
        f"`ciu worktree rm {logical_name}` if it is not wanted; or pick another path/name."
    )


def create(
    repo_root: Path,
    logical_name: str,
    *,
    base: str = "main",
    profile: str | None = None,
    worktree_dir: str = DEFAULT_WORKTREE_DIR,
    display_name: str | None = None,
    prefix: str | None = None,
    feature: str | None = None,
    branch: str | None = None,
    path: Path | None = None,
    shared_infra: str | None = None,
    shared_infra_services: str | None = None,
    shared_infra_ref_projects: str | None = None,
    shared_infra_ref_services: str | None = None,
) -> WorktreeInstanceRecord:
    """Create a new managed worktree after family-wide collision admission.

    Creates ``<primary-git-root>/<worktree_dir>/<display>`` off
    *base*, then generates that checkout's own identity facts — which is what gives
    it a distinct ``INSTANCE_ID``, network and container prefix (S2).
    Worktree-local configuration is persisted separately in
    ``ciu.global.instance.toml.j2`` and survives env regeneration and clean.

    The worktree lives UNDER the repo root deliberately. A consumer whose gating
    test container bind-mounts the repo can then see it for free; a worktree in
    ``/tmp`` is invisible to that container and its tests cannot be gated there.

    Deploy is deliberately NOT performed: `create` prepares an instance, it does
    not decide that you want it running.

    With *shared_infra* (S16.1/CIU-22), joins this instance's declared
    diverging-tier services onto an EXISTING reference worktree's shared-infra
    network instead of standing up a second copy of heavy, rarely-diverging
    infrastructure. *shared_infra* is the reference worktree (the same
    basename-or-absolute-path grammar as :func:`find_worktree`);
    *shared_infra_services* and *shared_infra_ref_projects* are raw
    comma-separated lists (this function owns validation, not argparse). All
    three are an all-or-nothing group — partial input is a loud
    :class:`WorktreeError`, never silent inference from a compose file. The
    reference is fully validated (registered, its own
    overlay-declared network, every declared reference project actually running on
    it) BEFORE any side effect; `create` records the resolved intent into the
    new worktree's own local config overlay but never joins anything itself — the actual
    ``docker network connect`` calls happen later, at ``ciu up`` time, in the
    new worktree's own process (see :func:`connect_shared_infra_after_up`).
    This instance keeps its OWN ``DOCKER_NETWORK_INTERNAL`` throughout; only
    the declared diverging services later gain a SECOND membership.

    *shared_infra_ref_services* (S16.1/CIU-52) is OPTIONAL and, unlike the
    three above, describes the REFERENCE's services rather than this
    instance's own: ``alias[,alias=ref_service]``. For each, CIU derives the
    reference's qualified container name from the reference's OWN rendered
    config, authenticates it against live Docker state, and records it as this
    instance's ``topology.services.<alias>.internal_host``. Supplying it still
    requires the rest of the group; omitting it changes nothing.
    """
    repo_root = Path(repo_root).resolve()
    _validate_name(logical_name, label="logical name")
    if bool(prefix) != bool(feature):
        raise WorktreeError("[S16] --prefix and --feature must be supplied together")
    if display_name is not None and prefix is not None:
        raise WorktreeError("[S16] explicit display name conflicts with generated naming")
    if display_name is not None:
        _validate_name(display_name, label="display name")
    if branch is not None and not branch:
        raise WorktreeError("[S16] --branch cannot be empty")
    require_current_primary_facts(repo_root)
    # CIU-239: the endpoint is a FACT derived here, in the parent, before the
    # first side effect — so the operator hears it at the start, not after the
    # checkout and its records exist.
    _report_docker_endpoint_for_preparation(repo_root)

    shared_infra_intent: SharedInfraIntent | None = None
    if (
        shared_infra is not None or shared_infra_services is not None
        or shared_infra_ref_projects is not None
        or shared_infra_ref_services is not None
    ):
        if not (shared_infra and shared_infra_services and shared_infra_ref_projects):
            raise WorktreeError(
                "[S16.1] --shared-infra requires --shared-infra-services, "
                "and --shared-infra-ref-projects all together; got a partial "
                "group. No mode may infer a tier from "
                "a compose file."
            )
        shared_infra_intent = _preflight_shared_infra_for_add(
            repo_root,
            shared_infra=shared_infra,
            shared_infra_services=shared_infra_services,
            shared_infra_ref_projects=shared_infra_ref_projects,
            shared_infra_ref_services=shared_infra_ref_services,
        )

    # Validate and render the complete initial overlay before touching the
    # Git family, its exclude file, or either lifecycle record. The same
    # payload is then checkpointed in the CIU record so `ensure` can recover
    # an interruption between record creation and overlay publication.
    initial_overlay = _worktree_overlay_text(profile, shared_infra_intent)

    offset = _ciu_root_offset(repo_root)
    primary = primary_worktree_root(repo_root).resolve()
    instant = _utc_now()
    generated_base = (
        generated_worktree_name(prefix, feature, now=instant)
        if prefix is not None and feature is not None else None
    )

    with _allocation_lock(repo_root):
        resolved_base = _git(
            ["rev-parse", "--verify", "--quiet", "--end-of-options",
             f"{base}^{{commit}}"],
            repo_root,
        )
        base_commit = (
            resolved_base.stdout.strip()
            if resolved_base.returncode == 0 else ""
        )
        if not _FULL_SHA_RE.fullmatch(base_commit):
            raise WorktreeError(
                f"[S16] cannot verify selected base {base!r} as a commit"
            )
        base_branch_ref = _local_base_branch(repo_root, base, base_commit)
        if initial_overlay is not None:
            # The overlay's selected root, the new Git workspace, and its first
            # reset all use this same immutable commit. A symbolic branch may
            # move at any time; resolving it again after this preflight could
            # publish an overlay under a root absent from the actual checkout.
            _assert_overlay_root_in_commit(repo_root, base_commit, offset)

        candidate_display = display_name or generated_base or logical_name
        _validate_name(candidate_display, label="display name")
        requested_path = (
            (path if path.is_absolute() else primary / path)
            if path is not None else primary / worktree_dir / candidate_display
        ).resolve()
        suffixable_generated_name = (
            generated_base is not None and branch is None and path is None
        )
        if find_instance_record(
            repo_root,
            logical_name,
            target_path=None if suffixable_generated_name else requested_path,
        ) is not None:
            raise WorktreeError(
                f"[S16] logical worktree identity {logical_name!r} already exists; "
                "use `ciu worktree ensure` to resume it"
            )
        _ensure_record_is_excluded(repo_root, offset)

        suffix = 1
        while True:
            candidate_display = display_name or generated_base or logical_name
            if generated_base is not None and suffix > 1:
                candidate_display = f"{generated_base}-{suffix}"
            _validate_name(candidate_display, label="display name")
            candidate_branch = branch or candidate_display
            target = (
                (path if path.is_absolute() else primary / path)
                if path is not None else primary / worktree_dir / candidate_display
            ).resolve()
            occupied = (
                target.exists() or _branch_exists(repo_root, candidate_branch)
                or any(wt.path.resolve() == target for wt in list_worktrees(repo_root))
            )
            if generated_base is not None and branch is None and path is None and occupied:
                suffix += 1
                continue
            if occupied:
                raise WorktreeError(
                    f"[S16] requested branch/path is occupied: branch "
                    f"{candidate_branch!r}, path {target}"
                )
            break

        if generated_base is not None and (
            candidate_branch != candidate_display or target.name != candidate_display
        ):
            raise WorktreeError(
                "[S16] generated branch and worktree directory basename must be identical"
            )

        # Prepare the CIU record before either record store is written. The
        # shared workspace record carries this exact snapshot so `ensure` can
        # recover if the process stops after Git/shared allocation but before
        # the checkout-local CIU record is durable.
        record = WorktreeInstanceRecord(
            logical_name=logical_name,
            display_name=candidate_display,
            branch=candidate_branch,
            git_worktree_path=target,
            ciu_root_offset=offset,
            created_at_utc=instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            base_ref=base_commit,
            state="allocating",
            initial_overlay=initial_overlay,
            overlay_intent_known=True,
            initial_overlay_pending=True,
            adopted=False,
            checkout_reset_pending=True,
            schema_version=WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
            base_branch_ref=base_branch_ref,
        )

        try:
            # Git lifecycle and the family allocation record belong to the
            # neutral library. CIU's record below remains the adapter-owned
            # root/runtime state and is intentionally separate.
            shared = _shared_worktree()
            physical_target = _physical_workspace_target(repo_root, target)
            shared_context = shared.create_workspace(
                repo_root,
                target,
                branch=candidate_branch,
                base=base_commit,
                purpose="ciu",
                physical_target=physical_target,
                labels={"ciu.logical_name": logical_name},
                metadata={
                    "ciu_root_offset": str(offset),
                    _CIU_CHECKOUT_RESET_PHASE_METADATA: "not-started",
                    "root_entries": [],
                    _CIU_WORKTREE_RECORD_METADATA: record.to_dict(),
                },
            )
        except Exception as exc:
            if isinstance(exc, WorktreeError):
                raise
            raise WorktreeError(
                f"[S16] shared workspace allocation failed: {exc}"
                + _allocation_remedy(exc, logical_name)
            ) from exc

        # CIU-106: `fork_point_sha` remains unset until `_finish_allocation`
        # resets to this exact `base_commit` and reads the resulting HEAD.
        _write_instance_record(record)
        try:
            return _finish_allocation(
                repo_root, record, checkout_required=True,
                workspace_context=shared_context,
                recover_initial_overlay=True,
            )
        except WorktreeError:
            # CIU-174: preparation failed AFTER the checkout and both records
            # exist. They are a resumable partial allocation, not litter: say so
            # and name both ways out instead of leaving the operator to
            # `git worktree remove` by hand (which orphans the shared record).
            # The exception itself propagates unchanged (callers classify on its type).
            print(
                f"[S16] the checkout {target} and its record were kept as a partial "
                f"allocation: resume with `ciu worktree ensure {logical_name}`, or "
                f"discard it with `ciu worktree rm {logical_name}`.",
                file=sys.stderr,
            )
            raise


def ensure(
    repo_root: Path,
    logical_name: str,
    **create_kwargs: Any,
) -> WorktreeInstanceRecord:
    """Return an exact ready match or resume one CIU-owned partial allocation."""
    _validate_name(logical_name, label="logical name")
    require_current_primary_facts(repo_root)
    with _allocation_lock(repo_root):
        record = find_instance_record(repo_root, logical_name)
        if record is None:
            record = _restore_missing_instance_record(repo_root, logical_name)
        claim_unlabeled_network = create_kwargs.pop(
            "adopt_existing_network", False
        )
        if type(claim_unlabeled_network) is not bool:
            raise WorktreeError("[S16] adopt_existing_network must be boolean")
        if record is not None:
            overlay_options = (
                "profile", "shared_infra", "shared_infra_services",
                "shared_infra_ref_projects", "shared_infra_ref_services",
            )
            if any(create_kwargs.get(key) is not None for key in overlay_options):
                raise WorktreeError(
                    f"[S16] ensure found existing worktree {logical_name!r}; "
                    "initial overlay options are not reapplied to an existing "
                    "record. Omit them to resume from the saved allocation "
                    "intent; after readiness, edit the operator-owned overlay directly."
                )
            requested_prefix = create_kwargs.get("prefix")
            requested_feature = create_kwargs.get("feature")
            if bool(requested_prefix) != bool(requested_feature):
                raise WorktreeError("[S16] --prefix and --feature must be supplied together")
            if requested_prefix and requested_feature:
                created = datetime.fromisoformat(record.created_at_utc.replace("Z", "+00:00"))
                expected_base = generated_worktree_name(
                    requested_prefix, requested_feature, now=created
                )
                if not (
                    record.display_name == expected_base
                    or re.fullmatch(
                        re.escape(expected_base) + r"-(?:[2-9]|[1-9][0-9]+)",
                        record.display_name,
                    )
                ):
                    raise WorktreeError(
                        f"[S16] ensure generated-name mismatch: record has "
                        f"{record.display_name!r}, requested base is {expected_base!r}"
                    )
            constraints = {
                "display_name": create_kwargs.get("display_name"),
                "branch": create_kwargs.get("branch"),
                "git_worktree_path": create_kwargs.get("path"),
            }
            for field, expected in constraints.items():
                if expected is None:
                    continue
                actual = getattr(record, field)
                if field == "git_worktree_path":
                    requested_path = Path(expected)
                    expected = (
                        requested_path if requested_path.is_absolute()
                        else primary_worktree_root(repo_root) / requested_path
                    ).resolve()
                    actual = Path(actual).resolve()
                if actual != expected:
                    raise WorktreeError(
                        f"[S16] ensure mismatch for {field}: record has "
                        f"{actual!r}, caller requested {expected!r}"
                    )
            requested_base = create_kwargs.get("base")
            if requested_base is not None:
                _assert_explicit_ensure_base_matches(
                    repo_root, record, requested_base
                )
            requested_worktree_dir = create_kwargs.get("worktree_dir")
            if requested_worktree_dir is not None and create_kwargs.get("path") is None:
                requested_dir = Path(requested_worktree_dir)
                requested_path = (
                    primary_worktree_root(repo_root) / requested_dir / record.display_name
                ).resolve()
                actual_path = Path(record.git_worktree_path).resolve()
                if actual_path != requested_path:
                    raise WorktreeError(
                        f"[S16] ensure mismatch for worktree_dir: record path is "
                        f"{actual_path!r}, caller requested {requested_path!r}"
                    )
            workspace_context = _ensure_shared_record(repo_root, record)
            allocation_was_ready = record.state == "ready"
            checkout_required = False
            if record.state == "ready":
                if _ready_roots_are_complete(
                    repo_root, record, workspace_context
                ):
                    if record.instance_id is not None and record.network is not None:
                        try:
                            verified = _verify_and_record_network(
                                record,
                                record.instance_id,
                                record.network,
                                claim_unlabeled_network=claim_unlabeled_network,
                            )
                        except RuntimeNetworkOwnershipError:
                            _mark_recovery(record, "runtime-collision")
                            raise
                        except RuntimeNetworkOwnershipUnprovenError:
                            _mark_recovery(
                                record, "runtime-verification-failed"
                            )
                            raise
                        if verified != record:
                            _write_shared_ciu_record_snapshot(
                                workspace_context, verified
                            )
                            _write_instance_record(verified)
                        return verified
                    if claim_unlabeled_network:
                        raise WorktreeError(
                            "[S16] cannot adopt a runtime network for a "
                            "record without runtime identity"
                        )
                    return record
                # Do not leave an unverified historical ready claim visible if
                # its saved allocation target or generated root evidence is
                # incomplete. Repair it in place, never by resetting to a
                # mutable base reference.
                record = replace(
                    record,
                    schema_version=max(
                        record.schema_version,
                        WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
                    ),
                    state="allocating",
                    recovery_status=None,
                    initial_overlay_pending=False,
                    checkout_reset_pending=False,
                )
                _write_instance_record(record)
                try:
                    _allocated_commit_sha(record, workspace_context)
                except WorktreeError:
                    _mark_recovery(record, "env-generation-failed")
                    raise
            else:
                if record.schema_version == WORKTREE_INSTANCE_OVERLAY_SCHEMA_VERSION:
                    raise WorktreeError(
                        f"[S16] cannot safely resume {record.logical_name!r}: its "
                        "schema-v3 allocation predates the durable first-allocation "
                        "marker, so CIU cannot distinguish incomplete creation from "
                        "an interrupted repair of a ready worktree; inspect the "
                        "checkout and choose an operator-directed recovery"
                    )
                has_completed_allocation_marker = (
                    record.schema_version
                    >= WORKTREE_INSTANCE_OVERLAY_PENDING_SCHEMA_VERSION
                    and not record.initial_overlay_pending
                )
                if (
                    not record.overlay_intent_known
                    and not has_completed_allocation_marker
                ):
                    raise WorktreeError(
                        f"[S16] cannot safely resume {record.logical_name!r}: its "
                        "instance record predates durable overlay intent; inspect "
                        "the checkout and choose an operator-directed recovery"
                    )
                checkout_required = (
                    record.fork_point_sha is None
                    and (
                        record.state == "allocating"
                        or record.recovery_status == "checkout-incomplete"
                    )
                )
                if checkout_required:
                    reset_phase = _shared_checkout_reset_phase(workspace_context)
                    if (
                        record.checkout_reset_pending is not True
                        or reset_phase != "not-started"
                    ):
                        raise WorktreeError(
                            f"[S16] cannot safely resume {record.logical_name!r}: the "
                            "initial checkout reset may already have run, but its exact "
                            f"commit was not checkpointed (shared phase {reset_phase!r}). "
                            "CIU will not repeat that destructive reset; inspect the "
                            "checkout and choose an operator-directed recovery."
                        )
                try:
                    _allocated_commit_sha(record, workspace_context)
                except WorktreeError:
                    _mark_recovery(record, "env-generation-failed")
                    raise
            if record.schema_version < WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION:
                # A completed checkout can safely migrate to the recovery
                # schema before any further runtime preparation. Incomplete
                # reset state is refused above and is never inferred here.
                record = replace(
                    record,
                    schema_version=WORKTREE_INSTANCE_RECOVERY_SCHEMA_VERSION,
                    checkout_reset_pending=False,
                )
                _write_instance_record(record)
            # The allocation target was proven from its record or the neutral
            # workspace record above. Automatic recovery never repeats an
            # initial reset whose resulting commit was not checkpointed.
            return _finish_allocation(
                repo_root, record, checkout_required=checkout_required,
                claim_unlabeled_network=claim_unlabeled_network,
                workspace_context=workspace_context,
                recover_initial_overlay=not allocation_was_ready,
            )
        if claim_unlabeled_network:
            raise WorktreeError(
                f"[S16] cannot adopt a runtime network for absent worktree "
                f"{logical_name!r}; create/adopt the worktree first"
            )
    absent_kwargs = dict(create_kwargs)
    for optional_default in ("base", "worktree_dir"):
        if absent_kwargs.get(optional_default) is None:
            absent_kwargs.pop(optional_default, None)
    return create(repo_root, logical_name, **absent_kwargs)


def adopt(
    repo_root: Path,
    logical_name: str,
    target: str,
    *,
    profile: str | None = None,
    adopt_existing_network: bool = False,
    shared_infra: str | None = None,
    shared_infra_services: str | None = None,
    shared_infra_ref_projects: str | None = None,
    shared_infra_ref_services: str | None = None,
) -> WorktreeInstanceRecord:
    """Explicitly take ownership of one registered, unmanaged linked checkout."""
    repo_root = Path(repo_root).resolve()
    _validate_name(logical_name, label="logical name")
    if type(adopt_existing_network) is not bool:
        raise WorktreeError("[S16] adopt_existing_network must be boolean")
    shared_infra_intent: SharedInfraIntent | None = None
    if (
        shared_infra is not None or shared_infra_services is not None
        or shared_infra_ref_projects is not None
        or shared_infra_ref_services is not None
    ):
        if not (shared_infra and shared_infra_services and shared_infra_ref_projects):
            raise WorktreeError(
                "[S16.1] adopt shared-infra is an all-or-nothing group: requires "
                "--shared-infra, "
                "--shared-infra-services, and --shared-infra-ref-projects"
            )
        shared_infra_intent = _preflight_shared_infra_for_add(
            repo_root, shared_infra=shared_infra,
            shared_infra_services=shared_infra_services,
            shared_infra_ref_projects=shared_infra_ref_projects,
            shared_infra_ref_services=shared_infra_ref_services,
        )
    initial_overlay = _worktree_overlay_text(profile, shared_infra_intent)
    with _allocation_lock(repo_root):
        wt = find_worktree(repo_root, target)
        if wt is None:
            raise WorktreeError(f"[S16] {target!r} is not a registered worktree")
        if find_instance_record(repo_root, logical_name) is not None:
            raise WorktreeError(f"[S16] logical identity {logical_name!r} is already managed")
        if wt.is_primary or wt.branch in ("(detached)", "(unknown)"):
            raise WorktreeError("[S16] adopt requires one non-primary attached-branch worktree")
        offset = _ciu_root_offset(repo_root)
        record_path = wt.path / offset / WORKTREE_INSTANCE_RECORD
        if record_path.exists():
            raise WorktreeError(f"[S16] {wt.path} already has a managed instance record")
        overlay_path = wt.path / offset / GLOBAL_CONFIG_INSTANCE_OVERRIDES
        if initial_overlay is not None and os.path.lexists(overlay_path):
            raise WorktreeError(
                f"[S16] {overlay_path} already has an instance override; "
                "refusing to replace it with adopt flags"
            )
        head = _git(["rev-parse", "HEAD"], wt.path)
        if head.returncode != 0:
            raise WorktreeError(f"[S16] cannot derive adopted checkout HEAD: {head.stderr.strip()}")
        if initial_overlay is not None:
            commit = head.stdout.strip()
            if not _FULL_SHA_RE.fullmatch(commit):
                raise WorktreeError(
                    "[S16] cannot verify the adopted checkout's exact HEAD for "
                    "the requested initial overlay"
                )
            _assert_overlay_root_in_commit(wt.path, commit, offset)
        _ensure_record_is_excluded(repo_root, offset)
        record = WorktreeInstanceRecord(
            logical_name=logical_name, display_name=wt.path.name, branch=wt.branch,
            git_worktree_path=wt.path.resolve(), ciu_root_offset=offset,
            created_at_utc=_utc_now().isoformat().replace("+00:00", "Z"),
            base_ref=head.stdout.strip(), state="recovery-required",
            recovery_status="env-generation-failed",
            initial_overlay=initial_overlay,
            overlay_intent_known=True,
            initial_overlay_pending=True,
            adopted=True,
            checkout_reset_pending=False,
            schema_version=WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION,
            base_branch_ref=None,
        )
        _write_instance_record(record)
        workspace_context = _ensure_shared_record(repo_root, record)
        # An adopt record carries a durable recovery marker from its first
        # write. `ensure` compares HEAD with this recorded target and resumes
        # without a checkout; it never resets an adopted tree. Keeping the
        # marker through `_finish_allocation` also covers a hard interruption
        # after identity generation has started.
        return _finish_allocation(
            repo_root, record, checkout_required=False,
            claim_unlabeled_network=adopt_existing_network,
            workspace_context=workspace_context,
            recover_initial_overlay=True,
        )


_REMOVAL_PHASES = (
    "target_resolution", "resource_cleanup", "lease_release",
    "lifecycle_preflight", "checkout_deletion",
    "privileged_retry", "git_registration", "branch_removal", "ciu_record_removal",
    "shared_record_removal",
)


def _new_removal_phase_report() -> dict[str, Any]:
    phases = {name: "not-run" for name in _REMOVAL_PHASES}
    phases["target_resolution"] = "running"
    phases["privileged_retry"] = "skipped"
    return {"schema_version": 2, "phases": phases}


def _safe_root_offset(value: object, *, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise WorktreeError(f"[CIU-151] {label} has no CIU-root offset")
    offset = Path(value)
    if offset.is_absolute() or ".." in offset.parts:
        raise WorktreeError(f"[CIU-151] {label} has an unsafe CIU-root offset {value!r}")
    return offset


def _instance_record_from_shared(
    shared_record: object, logical_name: str,
) -> WorktreeInstanceRecord | None:
    """Read the CIU record or its checked shared snapshot for one exact path."""
    labels = shared_record.labels
    if (
        shared_record.purpose != "ciu"
        or labels.get("ciu.logical_name") != logical_name
    ):
        return None
    metadata = shared_record.metadata
    snapshot = metadata.get(_CIU_WORKTREE_RECORD_METADATA)
    offset = _safe_root_offset(
        metadata.get("ciu_root_offset"),
        label=f"shared CIU workspace {logical_name!r}",
    )
    record_path = shared_record.worktree_path / offset / WORKTREE_INSTANCE_RECORD
    try:
        mode = record_path.lstat().st_mode
    except FileNotFoundError:
        mode = None
    except OSError as exc:
        raise WorktreeError(
            f"[CIU-151] could not inspect CIU record {record_path}: {exc}"
        ) from exc
    try:
        if mode is not None:
            if not stat.S_ISREG(mode):
                raise WorktreeError(
                    f"[CIU-151] CIU record {record_path} is not a regular file"
                )
            record = read_instance_record(record_path)
        elif isinstance(snapshot, dict):
            record = _record_from_dict(snapshot, record_path)
        else:
            raise WorktreeError(
                f"[CIU-151] shared CIU workspace {logical_name!r} has neither "
                "a readable checkout record nor a durable record snapshot"
            )
    except WorktreeError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise WorktreeError(
            f"[CIU-151] could not read the shared CIU record for "
            f"{logical_name!r}: {exc}"
        ) from exc
    if (
        record.logical_name != logical_name
        or record.git_worktree_path.resolve() != shared_record.worktree_path.resolve()
        or record.branch != shared_record.branch
        or record.ciu_root_offset != offset
    ):
        raise WorktreeError(
            f"[CIU-151] shared CIU record for {logical_name!r} disagrees with "
            "the exact worktree path, branch, or root offset"
        )
    return record


def _primary_ciu_root_for_record(
    repo_root: Path, record: WorktreeInstanceRecord,
) -> Path:
    primary = primary_worktree_root(repo_root)
    if not _ciu_root_committed_at_checkout(primary, record.ciu_root_offset):
        raise WorktreeError(
            f"[CIU-151] primary checkout {primary} does not contain the recorded "
            f"CIU root at offset {record.ciu_root_offset}"
        )
    candidate = primary / record.ciu_root_offset
    if not candidate.is_dir() or not _ciu_root_marker_present(candidate):
        raise WorktreeError(
            f"[CIU-151] cannot find the shared CIU root for {record.logical_name!r} "
            f"at {candidate}"
        )
    return candidate


_AMBIENT_IDENTITY_CHECK_KEYS = (
    "INSTANCE_ID", "DOCKER_NETWORK_INTERNAL", "PHYSICAL_REPO_ROOT", "REPO_ROOT",
)


def _foreign_ambient_identity(
    repo_root: Path,
    record: WorktreeInstanceRecord,
    ciu_root: Path,
) -> str | None:
    """CIU-191: a refusal message when the shell names a THIRD instance.

    The cleanup identity is read from the record and the target checkout only
    (the child's environment is scrubbed), so ambient identity can no longer
    steer a removal. Refusing a shell that exports an identity belonging to
    neither the target worktree nor the primary checkout still catches the
    wrong-tab slip loudly. The primary's own identity is the normal ambient
    state of a devcontainer shell and is accepted, because refusing it would
    refuse every ordinary removal.
    """
    from .workspace_env import WorkspaceEnvError, read_instance_identity_env

    allowed: list[Mapping[str, str]] = []
    try:
        allowed.append(read_instance_identity_env(ciu_root))
    except WorkspaceEnvError:
        return None  # the cleanup itself will report the unreadable identity
    try:
        allowed.append(
            read_instance_identity_env(_primary_ciu_root_for_record(repo_root, record))
        )
    except (WorktreeError, WorkspaceEnvError):
        pass
    for key in _AMBIENT_IDENTITY_CHECK_KEYS:
        ambient = os.environ.get(key, "")
        if not ambient:
            continue
        known = {identity.get(key, "") for identity in allowed}
        if ambient not in known:
            target = allowed[0].get(key, "")
            return (
                f"[CIU-191] the shell exports {key}={ambient!r}, which is neither "
                f"the identity of {record.logical_name!r} ({key}={target!r}) nor the "
                "primary checkout's; it belongs to another instance. Nothing was "
                "cleaned or removed. Run the removal from a clean environment, "
                f"e.g. `env -u {' -u '.join(_CIU_IDENTITY_ENV_KEYS)} "
                f"ciu worktree rm {record.logical_name}`"
            )
    return None


def _cleaned_roots_text(entries: list[dict[str, Any]]) -> str:
    cleaned = [item["root"] for item in entries if item["status"] == "cleaned"]
    return ", ".join(cleaned) if cleaned else "none"


def _record_less_identityless_refusal(
    checkout: Path,
    ciu_root: Path,
    sibling_roots: list[Path],
    *,
    marker_present: bool,
    record_less: bool,
) -> str | None:
    """CIU-229 item 2: ONE refusal for a checkout CIU never recorded.

    A plain `git worktree add` checkout has no `ciu.worktree-instance.json`, so
    CIU owns no lifecycle record of it and nothing of its own to clean beyond
    Git's own removal. It can still carry several committed CIU roots, and when
    any of them has no readable generated instance identity CIU cannot prove
    what to clean there. This returns that as ONE message, naming the roots,
    instead of letting the per-root clean preflight emit one `[S16] ... carries
    no generated instance identity` refusal per folder. ``None`` means the
    ordinary per-root path applies (a managed instance, or every root provable).
    """
    if not record_less:
        return None
    roots = [Path(root) for root in sibling_roots]
    if marker_present:
        roots.append(Path(ciu_root))
    from .workspace_env import (
        WorkspaceEnvError,
        outdated_generated_identity,
        read_instance_identity_env,
    )

    identityless: list[Path] = []
    for root in roots:
        try:
            # Read-only on both paths: `outdated_generated_identity` checks an
            # old-format table without repairing it, and the current read does
            # not migrate either. A repair here would generate an identity for
            # a checkout that is about to be removed.
            available = (
                outdated_generated_identity(root) is not None
                or bool(read_instance_identity_env(root))
            )
        except WorkspaceEnvError:
            available = False
        if not available:
            identityless.append(root)
    if not identityless:
        return None
    return (
        f"{checkout} is not a CIU-managed worktree instance "
        f"(no {WORKTREE_INSTANCE_RECORD} record and no shared record), and "
        f"{len(identityless)} of the {len(roots)} committed CIU root(s) it "
        "carries have no readable generated instance identity, so CIU cannot "
        "prove or clean their resources: "
        f"{_format_changed_paths([str(root) for root in identityless])}. "
        "Nothing was cleaned and the checkout was not changed. For a plain Git "
        f"worktree use `git worktree remove {checkout}` (and `git branch -d "
        "<branch>` for the branch this report's branch plan names); CIU's own "
        "removal can only add resource cleanup, which needs `ciu env generate` "
        "in that checkout first."
    )


def _preflight_clean_roots(
    sibling_roots: list[Path],
    selected_root: Path,
    *,
    include_selected: bool,
    json_output: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Check every root's clean plan before `worktree rm` removes anything."""
    targets = [("sibling", root) for root in sibling_roots]
    if include_selected:
        targets.append(("selected", selected_root))

    results: list[dict[str, Any]] = []
    failures: list[str] = []
    for role, root in targets:
        entry: dict[str, Any] = {
            "root": str(root), "role": role, "status": "failed",
        }
        results.append(entry)
        try:
            if not _ciu_root_marker_present(root):
                raise WorktreeError(
                    f"[CIU-138] committed CIU root {root} has no marker in "
                    "the checkout; refusing to guess its identity"
                )
            rc = _clean_in(
                root, yes=False, plan_only=True, json_output=json_output,
            )
        except WorktreeError as exc:
            entry["error"] = str(exc)
            failures.append(
                f"{role} CIU root {root}: cleanup preflight unavailable: {exc}"
            )
            continue
        if rc != 0:
            entry["exit_code"] = rc
            failures.append(
                f"{role} CIU root {root}: clean preflight (`ciu clean --dry-run`) "
                f"failed (exit {rc})"
            )
            continue
        entry["status"] = "ready"
    return results, failures


def _sibling_committed_roots(checkout: Path, selected_root: Path) -> list[Path]:
    """CIU-138: committed CIU roots at *checkout*'s own HEAD, minus the selected one.

    Discovery uses ``git ls-tree`` at the exact target checkout's HEAD (never
    the primary's), so an ignored overlay cannot invent a root. A discovery
    failure is a refusal: guessing "no other roots" could strand resources.
    """
    from .workspace import CiuWorkspaceError, discover_committed_roots

    try:
        roots = discover_committed_roots(checkout, base="HEAD")
    except CiuWorkspaceError as exc:
        raise WorktreeError(
            f"[CIU-138] cannot discover the committed CIU roots of {checkout}: {exc}"
        ) from exc
    selected = Path(selected_root).resolve()
    inside = Path(checkout).resolve()
    siblings: list[Path] = []
    for root in roots:
        resolved = root.resolve()
        if resolved == selected:
            continue
        # A working-tree directory swapped for a symlink after the commit must
        # not send `ciu clean` outside the checkout.
        if resolved != inside and inside not in resolved.parents:
            raise WorktreeError(
                f"[CIU-138] committed CIU root {root} resolves outside the "
                f"checkout {inside}; refusing to clean it"
            )
        siblings.append(root)
    return siblings


def _clean_with_primary_identity(
    primary_ciu_root: Path,
    instance_id: str,
    *,
    expected_checkout: Path,
    yes: bool,
    json_output: bool = False,
) -> int:
    """Run identity-scoped clean from the primary root, proving the old owner."""
    import os

    env = {key: value for key, value in os.environ.items() if key not in _CIU_IDENTITY_ENV_KEYS}
    argv = [
        sys.executable, "-m", "ciu.cli", "clean", "--root-folder",
        str(primary_ciu_root), "--identity", instance_id,
        "--expected-checkout", str(expected_checkout),
    ]
    if yes:
        argv.append("--yes")
    try:
        return _run_cleanup_child(
            argv, cwd=primary_ciu_root, env=env, json_output=json_output
        )
    except OSError as exc:
        raise WorktreeError(
            f"[CIU-151] could not run identity-scoped clean from "
            f"{primary_ciu_root}: {exc}"
        ) from exc


def _mergedness_refs(repo_root: Path, base: str) -> list[str]:
    """CIU-229 item 3: the refs that may prove *base*'s mergedness, in order.

    A landed branch is merged into the trunk the operator actually integrates
    with — the base branch's CONFIGURED upstream, or this repository's
    ``origin/<base>`` — while a local ``main`` may be many commits behind
    (exactly the state a ``--dry-run`` after a push leaves behind). The order is
    fixed and EVERY resolvable candidate is compared, so the report can name the
    refs that answered instead of guessing which one did.
    """
    upstream = _git(
        [
            "rev-parse", "--abbrev-ref", "--symbolic-full-name",
            f"{base}@{{upstream}}",
        ],
        repo_root,
    )
    candidates: list[str] = []
    configured = upstream.stdout.strip() if upstream.returncode == 0 else ""
    if configured:
        candidates.append(configured)
    candidates.extend((f"refs/remotes/origin/{base}", f"refs/heads/{base}"))
    refs: list[str] = []
    for candidate in candidates:
        resolved = _git(
            [
                "rev-parse", "--verify", "--quiet", "--end-of-options",
                f"{candidate}^{{commit}}",
            ],
            repo_root,
        )
        if resolved.returncode == 0 and candidate not in refs:
            refs.append(candidate)
    return refs


def _branch_removal_plan(
    repo_root: Path,
    wt: WorktreeInfo,
    record: WorktreeInstanceRecord | None,
    *,
    keep_branch: bool,
    delete_branch: bool,
) -> dict[str, Any]:
    if wt.branch in {"(detached)", "(bare)", "(unknown)", "HEAD"}:
        return {
            "name": None, "tip": None, "outcome": "skipped-detached",
            "delete": False, "reason": "checkout has no local branch",
        }
    tip_result = _git(
        ["rev-parse", "--verify", f"refs/heads/{wt.branch}"], repo_root
    )
    if tip_result.returncode != 0:
        raise WorktreeError(
            f"[CIU-153] could not read branch tip for {wt.branch!r}: "
            f"{(tip_result.stderr or tip_result.stdout).strip()}"
        )
    tip = tip_result.stdout.strip()
    if keep_branch:
        return {
            "name": wt.branch, "tip": tip, "outcome": "kept-by-option",
            "delete": False, "reason": "--keep-branch was supplied",
        }
    if delete_branch:
        return {
            "name": wt.branch, "tip": tip, "outcome": "deleted",
            "delete": True, "reason": "--delete-branch was supplied",
        }

    base: str | None = None
    if record is not None and record.base_branch_ref is not None:
        base = record.base_branch_ref
    elif record is not None and record.schema_version < WORKTREE_INSTANCE_BASE_BRANCH_SCHEMA_VERSION:
        candidate = record.base_ref
        if _git(["rev-parse", "--verify", f"refs/heads/{candidate}"], repo_root).returncode == 0:
            base = candidate
    if base is None:
        base = _default_branch(repo_root)
    if base is None:
        base = next(
            (
                candidate for candidate in _MAINLINE_FALLBACKS
                if _git(["rev-parse", "--verify", f"refs/heads/{candidate}"], repo_root).returncode == 0
            ),
            None,
        )
    if base is None:
        return {
            "name": wt.branch, "tip": tip, "outcome": "kept-unmerged",
            "delete": False, "reason": "no base branch proves this tip merged",
        }
    refs = _mergedness_refs(repo_root, base)
    checked = ", ".join(refs) if refs else (
        f"refs/remotes/origin/{base}, refs/heads/{base}"
    )
    if not refs:
        return {
            "name": wt.branch, "tip": tip, "outcome": "kept-unmerged",
            "delete": False,
            "reason": (
                f"base branch {base!r} is unavailable (checked {checked}); "
                "mergedness is unproven"
            ),
        }
    containing: list[str] = []
    unproven: str | None = None
    for ref in refs:
        merged = _git(["merge-base", "--is-ancestor", tip, ref], repo_root)
        if merged.returncode == 0:
            containing.append(ref)
        elif merged.returncode != 1:
            unproven = (
                f"could not prove mergedness into {ref}: "
                f"{(merged.stderr or merged.stdout).strip()}"
            )
    if containing:
        return {
            "name": wt.branch, "tip": tip, "outcome": "deleted",
            "delete": True,
            "reason": (
                f"tip is contained in {', '.join(containing)} "
                f"(base branch {base!r})"
            ),
        }
    if unproven is not None:
        return {
            "name": wt.branch, "tip": tip, "outcome": "kept-unmerged",
            "delete": False, "reason": unproven,
        }
    return {
        "name": wt.branch, "tip": tip, "outcome": "kept-unmerged",
        "delete": False,
        "reason": (
            f"tip is not contained in base branch {base!r} (compared {checked})"
        ),
    }


def _path_identity(path: Path) -> dict[str, int]:
    """Capture a local filesystem inode identity without following a link."""
    info = path.lstat()
    return {"device": info.st_dev, "inode": info.st_ino}


def _resolved_gitdir_link(base: Path, value: str) -> Path:
    linked = Path(value)
    if not linked.is_absolute():
        linked = base / linked
    return linked.resolve(strict=False)


def _checkout_admin_identity(
    checkout: Path, git_common_dir: Path,
) -> dict[str, Any]:
    """Read the exact linked-worktree admin path and both sides of its link."""
    git_file = checkout / ".git"
    try:
        git_info = git_file.lstat()
        if not stat.S_ISREG(git_info.st_mode):
            raise WorktreeError(
                f"checkout .git marker is not a regular file: {git_file}"
            )
        git_file_value = git_file.read_text(encoding="utf-8").strip()
        if not git_file_value.startswith("gitdir:"):
            raise WorktreeError(f"checkout .git marker has no gitdir link: {git_file}")
        raw_admin = git_file_value.split(":", 1)[1].strip()
        admin = _resolved_gitdir_link(git_file.parent, raw_admin)
        admin_root = (git_common_dir / "worktrees").resolve()
        admin.relative_to(admin_root)
        admin_info = admin.lstat()
        if not stat.S_ISDIR(admin_info.st_mode):
            raise WorktreeError(f"Git administration path is not a directory: {admin}")
        reverse_link = (admin / "gitdir").read_text(encoding="utf-8").strip()
    except WorktreeError:
        raise
    except (OSError, ValueError) as exc:
        raise WorktreeError(
            f"could not verify linked-worktree administration identity for "
            f"{checkout}: {exc}"
        ) from exc
    reverse_target = _resolved_gitdir_link(admin, reverse_link)
    if reverse_target != git_file.resolve(strict=False):
        raise WorktreeError(
            f"Git administration reverse link {reverse_target} does not identify "
            f"{git_file}"
        )
    return {
        "path": str(admin),
        "device": admin_info.st_dev,
        "inode": admin_info.st_ino,
        "gitdir_link": reverse_link,
        "checkout_gitfile": git_file_value,
    }


def _permission_error_path(error: str) -> list[Path]:
    """Extract only quoted paths attached to an explicit Git permission error."""
    pattern = re.compile(
        r"(?:'([^']+)'|\"((?:\\.|[^\"])*)\")\s*:\s*"
        r"(?:permission denied|operation not permitted)",
        re.IGNORECASE,
    )
    found: list[Path] = []
    for line in error.splitlines():
        if not any(token in line.lower() for token in (
            "permission denied", "operation not permitted", "eacces", "eperm",
        )):
            continue
        for match in pattern.finditer(line):
            raw = match.group(1) if match.group(1) is not None else match.group(2)
            found.append(Path(raw))
    return found


def _permission_retry_candidates(
    checkout: Path, git_error: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Find concrete blocked descendants without following symlinks.

    A nonempty directory lacking write+execute permission blocks removal of
    its contents. An empty read-only directory does not: its writable parent
    can remove it, so it is deliberately not offered for privileged deletion.
    """
    checkout_info = checkout.lstat()
    if not stat.S_ISDIR(checkout_info.st_mode):
        raise WorktreeError(
            f"permission retry checkout is not a real directory: {checkout}"
        )
    root = checkout.resolve(strict=True)
    candidates: dict[str, dict[str, Any]] = {}
    remaining_budget = _IGNORED_STATE_MAX_TOTAL_ENTRIES
    inventory_capped = False

    def add(path: Path) -> None:
        try:
            info = path.lstat()
            parent_info = path.parent.lstat()
            if stat.S_ISLNK(info.st_mode):
                return
            if not stat.S_ISDIR(parent_info.st_mode):
                return
            resolved = path.resolve(strict=True)
            relative = resolved.relative_to(root)
        except (OSError, ValueError):
            return
        if not relative.parts:
            return
        # Refuse a symlink in any parent component; the helper must never
        # follow a path that leaves the verified checkout.
        cursor = root
        for part in relative.parts:
            cursor = cursor / part
            try:
                if stat.S_ISLNK(cursor.lstat().st_mode):
                    return
            except OSError:
                return
        rel = relative.as_posix()
        candidates[rel] = {
            "path": rel, "device": info.st_dev, "inode": info.st_ino,
            "mode": stat.S_IFMT(info.st_mode),
            "parent_device": parent_info.st_dev,
            "parent_inode": parent_info.st_ino,
        }

    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
                continue
            entries = []
            with os.scandir(directory) as iterator:
                for entry in iterator:
                    if remaining_budget <= 0:
                        inventory_capped = True
                        break
                    remaining_budget -= 1
                    entries.append(entry)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EPERM} and directory != root:
                add(directory)
            continue
        if inventory_capped:
            break
        if entries and not os.access(
            directory, os.W_OK | os.X_OK, effective_ids=True
        ):
            add(directory)
            continue
        for entry in entries:
            child = Path(entry.path)
            try:
                mode = entry.stat(follow_symlinks=False).st_mode
            except OSError as exc:
                if exc.errno in {errno.EACCES, errno.EPERM}:
                    add(child)
                continue
            if stat.S_ISDIR(mode) and not stat.S_ISLNK(mode):
                pending.append(child)
    if pending:
        inventory_capped = True

    for candidate in _permission_error_path(git_error):
        if not candidate.is_absolute():
            candidate = root / candidate
        add(candidate)

    # Keep only the narrowest set of actual blockers. If a blocked directory
    # is selected, its descendants are inside that one failed target.
    ordered = sorted(candidates.values(), key=lambda item: (item["path"].count("/"), item["path"]))
    selected: list[dict[str, Any]] = []
    selected_paths: list[str] = []
    for item in ordered:
        if any(item["path"].startswith(parent + "/") for parent in selected_paths):
            continue
        selected.append(item)
        selected_paths.append(item["path"])
    return selected, inventory_capped


def _validated_retry_target(
    checkout: Path,
    item: Mapping[str, Any],
    *,
    expected_checkout_identity: Mapping[str, Any],
    allow_missing: bool = False,
) -> Path | None:
    """Resolve one recorded blocker below the same checkout inode."""
    try:
        root_info = checkout.lstat()
    except FileNotFoundError:
        if allow_missing:
            return None
        raise WorktreeError(f"verified checkout disappeared: {checkout}")
    if not stat.S_ISDIR(root_info.st_mode):
        raise WorktreeError(f"verified checkout is not a real directory: {checkout}")
    if (root_info.st_dev, root_info.st_ino) != (
        expected_checkout_identity.get("device"),
        expected_checkout_identity.get("inode"),
    ):
        raise WorktreeError(f"verified checkout path was replaced: {checkout}")
    raw_relative = item.get("path")
    if not isinstance(raw_relative, str) or not raw_relative:
        raise WorktreeError("permission retry target has no relative path")
    relative = PurePosixPath(raw_relative)
    if relative.is_absolute() or ".." in relative.parts or "." in relative.parts:
        raise WorktreeError(f"permission retry target is unsafe: {raw_relative!r}")
    target = checkout.joinpath(*relative.parts)
    try:
        info = target.lstat()
    except FileNotFoundError:
        if allow_missing:
            return None
        raise WorktreeError(f"permission retry target disappeared: {target}")
    root_real = checkout.resolve(strict=True)
    target_real = target.resolve(strict=True)
    try:
        target_real.relative_to(root_real)
    except ValueError as exc:
        raise WorktreeError(
            f"permission retry target escapes the checkout through a symlink: {target}"
        ) from exc
    cursor = root_real
    for part in relative.parts:
        cursor = cursor / part
        if stat.S_ISLNK(cursor.lstat().st_mode):
            raise WorktreeError(
                f"permission retry target contains a symlink: {cursor}"
            )
    if (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode)) != (
        item.get("device"), item.get("inode"), item.get("mode"),
    ):
        raise WorktreeError(f"permission retry target was replaced: {target}")
    if target == root_real:
        raise WorktreeError("permission retry may not target the checkout root")
    try:
        parent_info = target.parent.lstat()
    except OSError as exc:
        raise WorktreeError(
            f"could not inspect permission retry target parent: {target.parent}: {exc}"
        ) from exc
    if (
        not stat.S_ISDIR(parent_info.st_mode)
        or (parent_info.st_dev, parent_info.st_ino)
        != (item.get("parent_device"), item.get("parent_inode"))
    ):
        raise WorktreeError(
            f"permission retry target parent was replaced: {target.parent}"
        )
    return target


def _permission_retry_tree_snapshot(
    checkout: Path,
    checkpoint: Mapping[str, Any],
    candidates: list[dict[str, Any]],
    *,
    enforce_checkpoint_time: bool = True,
) -> dict[str, tuple[int, int, int, int, int, int, bool]]:
    """Boundedly inspect a leftover checkout without following symlinks."""
    checkpoint_time = checkpoint.get("checkpoint_time_ns")
    if (
        not isinstance(checkpoint_time, int)
        or isinstance(checkpoint_time, bool)
        or checkpoint_time < 0
    ):
        raise WorktreeError("permission checkpoint has no valid checkpoint time")
    ignored_state = checkpoint.get("ignored_state")
    if not isinstance(ignored_state, list):
        raise WorktreeError("permission checkpoint has no ignored-state inventory")
    blocker_paths: set[str] = set()
    for item in candidates:
        raw_relative = item.get("path") if isinstance(item, dict) else None
        if not isinstance(raw_relative, str) or not raw_relative:
            raise WorktreeError("permission checkpoint has a malformed target")
        relative = PurePosixPath(raw_relative)
        if (
            relative.is_absolute()
            or not relative.parts
            or any(part in {".", ".."} for part in relative.parts)
        ):
            raise WorktreeError("permission checkpoint has an unsafe retry target")
        blocker_paths.add(relative.as_posix())
    protected_components: set[str] = set()
    protected_descendant_roots: set[tuple[str, ...]] = set()
    for item in ignored_state:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise WorktreeError("permission checkpoint has a malformed ignored-state inventory")
        relative = PurePosixPath(item["path"])
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise WorktreeError("permission checkpoint has an unsafe ignored-state path")
        if item.get("class") == "protected":
            if item.get("protected_reason") == "descendant":
                # Only this reason proves that CIU saw a protected name below
                # a Git-collapsed ignored parent at checkpoint time. Size caps,
                # unreadable entries and name-only protection do not prove
                # that an additional nested protected name was present.
                protected_descendant_roots.add(relative.parts)
            for index, part in enumerate(relative.parts):
                if part == ".assay" or part.startswith("vol-"):
                    protected_components.add("/".join(relative.parts[: index + 1]))

    snapshot: dict[str, tuple[int, int, int, int, int, int, bool]] = {}
    pending: list[tuple[Path, str]] = [(checkout, ".")]
    visited = 0
    while pending:
        path, relative_path = pending.pop()
        try:
            info = path.lstat()
        except OSError as exc:
            raise WorktreeError(
                f"could not inspect leftover checkout entry {path}: {exc}"
            ) from exc
        visited += 1
        if enforce_checkpoint_time and info.st_mtime_ns > checkpoint_time:
            raise WorktreeError(
                f"leftover checkout entry changed after the permission checkpoint: "
                f"{relative_path}"
            )
        relative = PurePosixPath(relative_path)
        parts = () if relative_path == "." else relative.parts
        for index, part in enumerate(parts):
            if part == ".assay" or part.startswith("vol-"):
                component_parts = parts[: index + 1]
                component = "/".join(component_parts)
                checkpointed = component in protected_components
                if not checkpointed:
                    checkpointed = any(
                        component_parts[:parent_length] in protected_descendant_roots
                        for parent_length in range(1, len(component_parts))
                    )
                if not checkpointed:
                    raise WorktreeError(
                        f"leftover checkout contains new protected-state component: "
                        f"{component}"
                    )
        is_directory = stat.S_ISDIR(info.st_mode)
        snapshot[relative_path] = (
            info.st_dev,
            info.st_ino,
            stat.S_IFMT(info.st_mode),
            stat.S_IMODE(info.st_mode),
            info.st_size,
            info.st_mtime_ns,
            is_directory,
        )
        # The consented helper removes this exact blocker. Its contents may be
        # unreadable to the unprivileged caller, so retain the directory's own
        # lstat identity and stop the walk at the target boundary.
        if is_directory and relative_path not in blocker_paths:
            try:
                with os.scandir(path) as children:
                    for child in children:
                        if visited + len(pending) >= _PERMISSION_RETRY_WALK_MAX_ENTRIES:
                            raise WorktreeError(
                                f"permission retry checkout walk reached its "
                                f"{_PERMISSION_RETRY_WALK_MAX_ENTRIES}-entry limit"
                            )
                        child_relative = (
                            child.name if relative_path == "."
                            else f"{relative_path}/{child.name}"
                        )
                        pending.append((Path(child.path), child_relative))
            except WorktreeError:
                raise
            except OSError as exc:
                raise WorktreeError(
                    f"could not enumerate leftover checkout directory {path}: {exc}"
                ) from exc
    return snapshot


def _compare_permission_retry_snapshots(
    before: Mapping[str, tuple[int, int, int, int, int, int, bool]],
    after: Mapping[str, tuple[int, int, int, int, int, int, bool]],
    candidates: list[dict[str, Any]],
) -> None:
    """Allow only removals below the already-consented helper targets."""
    allowed: list[str] = []
    for item in candidates:
        relative = item.get("path") if isinstance(item, dict) else None
        path = PurePosixPath(relative) if isinstance(relative, str) else None
        if path is None or path.is_absolute() or ".." in path.parts or not path.parts:
            raise WorktreeError("permission checkpoint has a malformed retry target")
        allowed.append(path.as_posix())

    def is_allowed_removal(relative: str) -> bool:
        return any(
            relative == root or relative.startswith(root + "/") for root in allowed
        )

    for relative, old in before.items():
        current = after.get(relative)
        if current is None:
            if not is_allowed_removal(relative):
                raise WorktreeError(
                    f"leftover checkout entry disappeared outside a retry target: {relative}"
                )
            continue
        if old[:4] != current[:4] or old[6] != current[6]:
            raise WorktreeError(
                f"leftover checkout entry changed during permission retry: {relative}"
            )
        if not old[6] and old[4:6] != current[4:6]:
            raise WorktreeError(
                f"leftover checkout file changed during permission retry: {relative}"
            )
    for relative in after.keys() - before.keys():
        raise WorktreeError(
            f"new leftover checkout entry appeared during permission retry: {relative}"
        )


def _refresh_permission_retry_checkpoint_time(
    checkout: Path,
    checkpoint: dict[str, Any],
    before: Mapping[str, tuple[int, int, int, int, int, int, bool]],
    candidates: list[dict[str, Any]],
) -> None:
    """Recheck helper side effects, then move the durable cutoff forward."""
    after = _permission_retry_tree_snapshot(
        checkout, checkpoint, candidates, enforce_checkpoint_time=False
    )
    _compare_permission_retry_snapshots(before, after, candidates)
    previous_time = checkpoint["checkpoint_time_ns"]
    checkpoint["checkpoint_time_ns"] = time.time_ns()
    try:
        _permission_retry_tree_snapshot(checkout, checkpoint, candidates)
    except WorktreeError:
        checkpoint["checkpoint_time_ns"] = previous_time
        raise


def _physical_retry_target(
    shared_record: object, repo_root: Path, checkout: Path, target: Path,
) -> Path:
    """Re-derive and verify the Git-family host path before helper dispatch."""
    logical_root = Path(shared_record.worktree_path)
    recorded_root = logical_root.resolve(strict=False)
    if checkout.resolve(strict=False) != recorded_root:
        raise WorktreeError(
            f"retry checkout {checkout} differs from shared record {logical_root}"
        )
    physical_root = _physical_workspace_target(repo_root, checkout)
    recorded_physical_root = Path(shared_record.physical_worktree_path)
    if physical_root != recorded_physical_root:
        raise WorktreeError(
            f"mountinfo-derived physical checkout {physical_root} differs from "
            f"shared record physical path {recorded_physical_root}"
        )
    try:
        relative = target.relative_to(checkout)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("retry target is not a strict checkout descendant")
        physical_target = physical_root.joinpath(*relative.parts)
        physical_target.relative_to(physical_root)
    except ValueError as exc:
        raise WorktreeError(
            f"translated retry target escapes physical checkout: {target}"
        ) from exc
    return physical_target


def _store_removal_checkpoint(
    shared: Any,
    shared_record: object,
    checkpoint: dict[str, Any] | None,
) -> None:
    """Write or clear CIU's removal evidence under the Git-family lock."""
    with shared.workspace_lock(shared_record.git_common_dir):
        current = shared.read_record(shared_record.record_path)
        if (
            current.workspace_id != shared_record.workspace_id
            or current.worktree_path != shared_record.worktree_path
            or current.physical_worktree_path != shared_record.physical_worktree_path
            or current.git_common_dir != shared_record.git_common_dir
            or current.branch != shared_record.branch
            # CIU-240: this compares two STORED record values (the record did
            # not change under us), never a record against a live path, so the
            # creating checkout's tombstone is not a mismatch here.
            or current.source_git_root != shared_record.source_git_root
        ):
            raise WorktreeError(
                "shared worktree identity changed while saving removal recovery evidence"
            )
        metadata = dict(current.metadata)
        if checkpoint is None:
            metadata.pop(_CIU_WORKTREE_REMOVAL_METADATA, None)
        else:
            existing = metadata.get(_CIU_WORKTREE_REMOVAL_METADATA)
            if isinstance(existing, dict) and any(
                existing.get(key) != checkpoint.get(key)
                for key in ("workspace_id", "worktree_path", "branch", "checkout_identity")
            ):
                raise WorktreeError(
                    "a different removal checkpoint already owns this workspace"
                )
            metadata[_CIU_WORKTREE_REMOVAL_METADATA] = dict(checkpoint)
        shared.write_record(replace(current, metadata=metadata))


def _source_root_accepted(
    repo_root: Path, common: Path, invoking_top: Path, recorded: object,
) -> tuple[bool, str]:
    """CIU-240: may this recorded ``source_git_root`` be accepted?

    The repository identity is the Git COMMON dir, which every caller compares
    separately; ``source_git_root`` only records WHICH checkout of that
    repository ran ``create``. A checkout may be a linked worktree that is
    later removed, so its recorded path becomes a tombstone while the instance
    stays this repository's own.

    Accepted: the invoking checkout; any worktree Git still registers for this
    repository; and a path that no longer exists (a removed linked worktree —
    the common dir already proves the repository). Refused: a live path that
    is neither, because CIU cannot tell one repository's checkout from another —
    and a record or checkpoint that carries no path at all.

    ``recorded`` comes from TWO shapes of the same fact: a
    ``WorkspaceRecord``/``WorkspaceContext`` holds ``source_git_root`` as a
    ``Path``, while CIU's removal checkpoint stores it as ``str``. Both are
    the recorded path; only an absent, empty or otherwise unusable value is a
    refusal.
    """
    try:
        recorded_text = os.fspath(recorded) if isinstance(
            recorded, (str, os.PathLike)
        ) else None
    except TypeError:
        recorded_text = None
    if not isinstance(recorded_text, str) or not recorded_text.strip():
        return False, "missing (the record carries no creating checkout path)"
    resolved = Path(recorded_text).resolve(strict=False)
    invoking = Path(invoking_top).resolve(strict=False)
    if resolved == invoking:
        return True, f"the invoking checkout {invoking}"
    if not resolved.exists():
        return True, (
            f"the removed linked worktree {resolved} of this repository "
            f"(Git common dir {common} matches)"
        )
    for worktree in list_worktrees(repo_root):
        if worktree.path.resolve(strict=False) == resolved:
            return True, f"the worktree {resolved} of this repository"
    return False, (
        f"{resolved}, which exists but is neither the invoking checkout "
        f"{invoking} nor a worktree of this repository (Git common dir {common})"
    )


def _resourced_shared_record(
    shared: Any, shared_record: object, invoking_top: Path,
) -> object:
    """CIU-240: give a tombstoned creating checkout a live one before removal.

    ``libraries/worktree.remove_workspace`` re-derives the Git facts of the
    record's ``source_git_root`` and refuses unless that path still resolves to
    its recorded toplevel; a record whose creating checkout was removed can
    therefore never be removed through the library. CIU-240 accepts that
    tombstone because the Git COMMON dir proves the repository, so this re-sources
    the record — under the workspace lock, and only for the removal this helper
    serves — to the invoking checkout, which the callers have already verified
    belongs to the same repository. The removal deletes the record; a live
    recorded source is left untouched.
    """
    source = getattr(shared_record, "source_git_root", None)
    try:
        source_text = (
            os.fspath(source) if isinstance(source, (str, os.PathLike)) else None
        )
    except TypeError:
        source_text = None
    if not isinstance(source_text, str) or not source_text.strip():
        return shared_record
    resolved = Path(source_text).resolve(strict=False)
    invoking = Path(invoking_top).resolve(strict=False)
    if resolved == invoking or resolved.exists():
        return shared_record
    with shared.workspace_lock(shared_record.git_common_dir):
        current = shared.read_record(shared_record.record_path)
        if (
            current.workspace_id != shared_record.workspace_id
            or current.worktree_path != shared_record.worktree_path
            or current.physical_worktree_path != shared_record.physical_worktree_path
            or current.git_common_dir != shared_record.git_common_dir
            or current.branch != shared_record.branch
            or current.source_git_root != shared_record.source_git_root
        ):
            raise WorktreeError(
                "shared worktree identity changed before re-sourcing its removed "
                "creating checkout"
            )
        healed = replace(current, source_git_root=invoking)
        shared.write_record(healed)
    return healed


def _verify_permission_retry_identity(
    repo_root: Path,
    name: str,
    managed: WorktreeInstanceRecord | None,
    shared_record: object,
    checkpoint: Mapping[str, Any],
    git_admin_dir: Path,
) -> None:
    """Recheck all ownership facts immediately before each privileged target."""
    shared = _shared_worktree()
    family_root, common = shared.discover_git_root(repo_root)
    record_source_ok, _record_source_detail = _source_root_accepted(
        repo_root, common, family_root, shared_record.source_git_root,
    )
    checkpoint_source_ok, _checkpoint_source_detail = _source_root_accepted(
        repo_root, common, family_root, checkpoint.get("source_git_root"),
    )
    if (
        not record_source_ok
        or common != shared_record.git_common_dir
        or not checkpoint_source_ok
        or checkpoint.get("git_common_dir") != str(common)
        or checkpoint.get("worktree_path") != str(shared_record.worktree_path)
        or checkpoint.get("physical_worktree_path") != str(shared_record.physical_worktree_path)
        or checkpoint.get("branch") != shared_record.branch
        or checkpoint.get("logical_name") != name
    ):
        raise WorktreeError("removal checkpoint no longer identifies this Git target")
    current_shared = shared.find_workspace(common, shared_record.worktree_path)
    current_source_ok = current_shared is not None and _source_root_accepted(
        repo_root, common, family_root, current_shared.source_git_root,
    )[0]
    if current_shared is None or (
        current_shared.workspace_id != shared_record.workspace_id
        or current_shared.worktree_path != shared_record.worktree_path
        or current_shared.physical_worktree_path != shared_record.physical_worktree_path
        or current_shared.branch != shared_record.branch
        or not current_source_ok
    ):
        raise WorktreeError("shared worktree record is missing or changed")
    checkout = Path(shared_record.worktree_path)
    expected_checkout = checkpoint.get("checkout_identity")
    if not isinstance(expected_checkout, dict):
        raise WorktreeError("removal checkpoint has no checkout inode identity")
    try:
        actual_checkout = _path_identity(checkout)
    except OSError as exc:
        raise WorktreeError(f"could not inspect verified checkout {checkout}: {exc}") from exc
    if actual_checkout != expected_checkout:
        raise WorktreeError(f"verified checkout path was replaced: {checkout}")
    git_file = checkout / ".git"
    try:
        raw = git_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise WorktreeError(f"could not verify checkout Git link {git_file}: {exc}") from exc
    if not raw.startswith("gitdir:"):
        raise WorktreeError(f"checkout Git link is malformed: {git_file}")
    linked_admin = _resolved_gitdir_link(
        git_file.parent, raw.split(":", 1)[1].strip()
    )
    expected_admin = Path(str(checkpoint.get("git_admin_path", "")))
    if linked_admin != expected_admin or git_admin_dir.resolve(strict=False) != expected_admin:
        raise WorktreeError("checkout Git link changed from the captured admin directory")
    admin_identity = checkpoint.get("git_admin_identity")
    if not isinstance(admin_identity, dict):
        raise WorktreeError("removal checkpoint has no Git admin inode identity")
    try:
        admin_info = expected_admin.lstat()
    except FileNotFoundError:
        admin_info = None
    except OSError as exc:
        raise WorktreeError(f"could not inspect Git admin directory {expected_admin}: {exc}") from exc
    if admin_info is not None:
        if (admin_info.st_dev, admin_info.st_ino) != (
            admin_identity.get("device"), admin_identity.get("inode"),
        ):
            raise WorktreeError("Git administration directory was replaced")
        try:
            reverse = (expected_admin / "gitdir").read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise WorktreeError(f"could not recheck Git admin reverse link: {exc}") from exc
        if _resolved_gitdir_link(expected_admin, reverse) != (
            checkout / ".git"
        ).resolve(strict=False):
            raise WorktreeError("Git admin reverse link no longer identifies this checkout")
    for entry in shared.list_git_worktrees(repo_root):
        entry_path = Path(entry.path)
        if entry_path.resolve(strict=False) == checkout.resolve(strict=False):
            if entry.branch != shared_record.branch:
                raise WorktreeError("Git registration branch changed during removal")
            continue
        other_git_file = entry_path / ".git"
        try:
            other_link = other_git_file.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if other_link.startswith("gitdir:") and _resolved_gitdir_link(
            other_git_file.parent, other_link.split(":", 1)[1].strip()
        ) == expected_admin:
            raise WorktreeError(
                f"another registered checkout {entry_path} owns Git admin path "
                f"{expected_admin}"
            )
    if managed is not None:
        record_path = managed.record_path
        try:
            local = read_instance_record(record_path)
        except (OSError, WorktreeError) as exc:
            # Git may remove the checkout-local record as part of its own
            # partial-failure sequence.  The shared ledger snapshot used to
            # reconstruct ``managed`` is the durable evidence for this retry;
            # tolerate only actual absence, never a corrupt or unreadable file.
            try:
                record_path.lstat()
            except FileNotFoundError:
                local = None
            except OSError as inspect_exc:
                raise WorktreeError(
                    f"could not inspect CIU record {record_path}: {inspect_exc}"
                ) from inspect_exc
            else:
                raise WorktreeError(
                    f"could not recheck CIU record {record_path}: {exc}"
                ) from exc
        if local is not None and (
            local.logical_name != name
            or local.git_worktree_path.resolve(strict=False) != checkout.resolve(strict=False)
            or local.branch != shared_record.branch
            or local.instance_id != managed.instance_id
            or local.ciu_root_offset != managed.ciu_root_offset
        ):
            raise WorktreeError("CIU worktree identity record changed during removal")


def _removal_leaks(checkout: Path) -> list[dict[str, str]]:
    """Entries a removal run by this uid could not delete (CIU-182 dry-run).

    Read-only entries the caller owns are made writable by ``rm``; what stays
    is a directory owned by another uid that this uid cannot write, or any
    directory it cannot list. Only the top-most such directory is reported, and
    nothing is followed through symlinks or modified.
    """
    uid = os.getuid()
    leaks: list[dict[str, str]] = []
    pending = [checkout]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                children = list(entries)
        except OSError as exc:
            leaks.append({"path": str(current), "reason": f"unreadable: {exc}"})
            continue
        if current != checkout and children:
            try:
                owner = current.lstat().st_uid
            except OSError as exc:
                leaks.append({"path": str(current), "reason": f"unreadable: {exc}"})
                continue
            if owner != uid and not os.access(current, os.W_OK | os.X_OK):
                leaks.append({
                    "path": str(current),
                    "reason": (
                        f"directory owned by uid {owner} is not writable by uid "
                        f"{uid}; its {len(children)} entr(ies) need the root helper"
                    ),
                })
                continue
        pending.extend(
            Path(child.path) for child in children
            if child.is_dir(follow_symlinks=False)
        )
    return sorted(leaks, key=lambda item: item["path"])


def _leftover_protected_entries(checkout: Path) -> list[str]:
    """Protected-by-name state (``.assay``, ``vol-*``) in an unregistered leftover."""
    found: list[str] = []
    pending = [checkout]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                children = list(entries)
        except OSError:
            found.append(str(current))  # unreadable counts as protected
            continue
        for child in children:
            if child.name == ".assay" or child.name.startswith("vol-"):
                found.append(child.path)
            elif child.is_dir(follow_symlinks=False):
                pending.append(Path(child.path))
    return sorted(found)


def remove(
    repo_root: Path,
    name: str,
    *,
    yes: bool = False,
    force: bool = False,
    keep_branch: bool = False,
    delete_branch: bool = False,
    root_escalation: str | tuple[str, ...] | list[str] | None = None,
    discard_protected_state: str | tuple[str, ...] | list[str] | None = None,
    discard_changes: str | tuple[str, ...] | list[str] | None = None,
    dry_run: bool = False,
    _json_output: bool = False,
    _phase_report: dict[str, Any] | None = None,
    _details: dict[str, Any] | None = None,
) -> Path:
    """Clean and remove one checkout, retaining unmerged or requested refs."""
    repo_root = Path(repo_root).resolve()
    report = _new_removal_phase_report()
    if _phase_report is not None:
        _phase_report.clear()
        _phase_report.update(report)
        report = _phase_report
    details = _details if _details is not None else {}

    def mark(phase: str, status: str) -> None:
        report["phases"][phase] = status

    def fail(message: str, *, phase: str | None = None) -> WorktreeRemovalError:
        if phase is not None:
            mark(phase, "failed")
        for phase_name, current in report["phases"].items():
            if current == "running":
                report["phases"][phase_name] = "failed"
            elif current == "not-run":
                report["phases"][phase_name] = "skipped"
        recovery_command = details.get("privileged_retry", {}).get("command")
        if recovery_command:
            message += f" Recovery command after reviewing the remaining paths: `{recovery_command}`"
        return WorktreeRemovalError(
            f"[S16] worktree removal failed for {name!r}: {message}; "
            f"phase report: {report['phases']}", report,
        )

    def resume_permission_retry(
        logical_shared: object,
        managed: WorktreeInstanceRecord | None,
    ) -> Path:
        """Resume a permission retry after Git already removed its registration."""
        checkpoint = logical_shared.metadata.get(_CIU_WORKTREE_REMOVAL_METADATA)
        if not isinstance(checkpoint, dict) or checkpoint.get("state") != "permission-failed":
            raise fail(
                f"Git no longer registers a worktree named {name!r}, and there is "
                "no durable successful-cleanup permission checkpoint for it"
            )
        path = Path(logical_shared.worktree_path)
        branch_name = logical_shared.branch
        branch = checkpoint.get("branch_plan")
        if (
            checkpoint.get("version") != 1
            or checkpoint.get("logical_name") != name
            or checkpoint.get("workspace_id") != logical_shared.workspace_id
            # CIU-240: the checkpoint and the shared record both hold a CREATING
            # checkout path, which may legitimately differ (a retry may run from
            # another worktree of the same repository) and may name a removed
            # linked worktree. Their live acceptance is checked below against
            # this repository's Git common dir, never by string equality here.
            or checkpoint.get("git_common_dir") != str(logical_shared.git_common_dir)
            or checkpoint.get("worktree_path") != str(logical_shared.worktree_path)
            or checkpoint.get("physical_worktree_path") != str(logical_shared.physical_worktree_path)
            or checkpoint.get("branch") != branch_name
            or checkpoint.get("resource_cleanup") not in {"complete", "skipped-no-resources"}
            or not isinstance(branch, dict)
        ):
            raise fail("durable permission checkpoint does not match the shared worktree record")
        if branch_name in {"HEAD", "(detached)", "(bare)", "(unknown)"}:
            raise fail("permission retry has no local branch for exact consent")
        if root_consent != branch_name:
            command = shlex.join([
                "ciu", "worktree", "rm", name,
                f"--root-escalation={branch_name}",
            ])
            details["privileged_retry"] = {
                "status": "awaiting-consent", "targets": checkpoint.get("permission_blockers", []),
                "command": command, "resumed": True,
            }
            raise fail(
                f"Git already dropped the registration for {path}; the saved clean "
                "succeeded and a permission failure was recorded. Inspect the exact "
                f"remaining paths, then rerun with --root-escalation {branch_name} "
                "to authorize those paths"
            )
        candidates = checkpoint.get("permission_blockers")
        if not isinstance(candidates, list):
            raise fail("permission checkpoint has no blocked-target inventory")
        checkout_identity = checkpoint.get("checkout_identity")
        admin_identity = checkpoint.get("git_admin_identity")
        admin_path = checkpoint.get("git_admin_path")
        admin_link = checkpoint.get("git_admin_gitdir_link")
        if (
            not isinstance(checkout_identity, dict)
            or not isinstance(admin_identity, dict)
            or not isinstance(admin_path, str)
            or not isinstance(admin_link, str)
        ):
            raise fail("permission checkpoint is missing checkout or Git-admin identity")
        shared = _shared_worktree()
        family_root, common = shared.discover_git_root(repo_root)
        record_source_ok, record_source_detail = _source_root_accepted(
            repo_root, common, family_root, logical_shared.source_git_root,
        )
        checkpoint_source_ok, checkpoint_source_detail = _source_root_accepted(
            repo_root, common, family_root, checkpoint.get("source_git_root"),
        )
        if (
            not record_source_ok
            or not checkpoint_source_ok
            or common != logical_shared.git_common_dir
            or _resolved_gitdir_link(Path(admin_path), admin_link)
            != (path / ".git").resolve(strict=False)
        ):
            raise fail(
                "permission checkpoint no longer proves the same Git family and "
                f"checkout: the recorded source root is {record_source_detail}; "
                f"the checkpoint's is {checkpoint_source_detail}. Re-register a "
                "worktree of this repository at that path (`git worktree add "
                "<path> <branch>`) and re-run; never hand-edit the record"
            )
        try:
            registrations = shared.list_git_worktrees(repo_root)
        except Exception as exc:
            raise fail(f"could not recheck Git registration before retry: {exc}") from exc
        if any(Path(entry.path).resolve(strict=False) == path.resolve(strict=False) for entry in registrations):
            raise fail(
                f"Git again registers {path}; retry ordinary `ciu worktree rm` so "
                "the live registration is revalidated"
            )
        try:
            root_info = path.lstat()
        except FileNotFoundError:
            root_info = None
        except OSError as exc:
            raise fail(f"could not inspect remaining checkout {path}: {exc}") from exc
        if root_info is not None and (root_info.st_dev, root_info.st_ino) != (
            checkout_identity.get("device"), checkout_identity.get("inode"),
        ):
            raise fail(f"checkout path was replaced since the permission failure: {path}")
        details["record"] = managed if managed is not None else details.get("record")
        details["branch"] = {
            key: value for key, value in branch.items() if key != "delete"
        }
        details["ignored_state"] = checkpoint.get("ignored_state", [])
        details["discarded_state"] = checkpoint.get("discarded_state", [])
        details["removed_by_clean"] = checkpoint.get("removed_by_clean", [])
        details["discarded_changes"] = checkpoint.get("discarded_changes", [])
        details["uncommitted_changes"] = checkpoint.get("uncommitted_changes", [])
        mark("target_resolution", "complete")
        mark("resource_cleanup", checkpoint["resource_cleanup"])
        mark("lease_release", checkpoint.get("lease_release", "complete"))
        mark("lifecycle_preflight", "complete")
        mark("checkout_deletion", "running")
        mark("privileged_retry", "running")
        retry_status = {
            "status": "running", "targets": [item.get("path") for item in candidates
                                                 if isinstance(item, dict)],
            "resumed": True,
        }
        details["privileged_retry"] = retry_status
        engine = None
        try:
            tree_before = (
                _permission_retry_tree_snapshot(path, checkpoint, candidates)
                if root_info is not None else None
            )
            from . import engine as engine_module
            engine = engine_module
            for item in candidates:
                if not isinstance(item, dict):
                    raise WorktreeError("permission checkpoint has a malformed target")
                try:
                    target = _validated_retry_target(
                        path, item, expected_checkout_identity=checkout_identity,
                        allow_missing=True,
                    )
                except WorktreeError:
                    raise
                if target is None:
                    continue
                _verify_permission_retry_identity(
                    repo_root, name, managed, logical_shared, checkpoint,
                    Path(admin_path),
                )
                physical_target = _physical_retry_target(
                    logical_shared, repo_root, path, target
                )
                engine.privileged_rmtree(
                    physical_target,
                    target_identity=(item.get("device"), item.get("inode")),
                    parent_identity=(
                        item.get("parent_device"), item.get("parent_inode"),
                    ),
                )
                if target.exists() or target.is_symlink():
                    raise WorktreeError(
                        f"S6.5 helper returned but blocked target remains: {target}"
                    )
            if root_info is not None:
                assert tree_before is not None
                _refresh_permission_retry_checkpoint_time(
                    path, checkpoint, tree_before, candidates
                )
                _store_removal_checkpoint(shared, logical_shared, checkpoint)
                _permission_retry_tree_snapshot(path, checkpoint, candidates)
                try:
                    shutil.rmtree(path)
                except OSError as exc:
                    raise WorktreeError(
                        f"remaining checkout could not be removed after the recorded "
                        f"permission retry: {path}: {exc}"
                    ) from exc
            if path.exists() or path.is_symlink():
                raise WorktreeError(f"checkout remains after permission retry: {path}")
            mark("checkout_deletion", "complete")
            mark("privileged_retry", "complete")
            mark(
                "ciu_record_removal",
                "complete" if managed is not None else "skipped-no-record",
            )

            def resume_phase(phase: str, status: str) -> None:
                if phase == "branch_removal" and status == "kept":
                    status = branch["outcome"]
                mark(phase, status)

            shared.finish_workspace_removal(
                logical_shared,
                git_admin_dir=admin_path,
                expected_admin_identity=(
                    admin_identity["device"], admin_identity["inode"],
                ),
                expected_gitdir_link=admin_link,
                delete_branch=bool(branch["delete"]),
                expected_branch_tip=branch["tip"] if branch["delete"] else None,
                on_phase=resume_phase,
            )
        except Exception as exc:
            retry_status["status"] = "failed"
            retry_status["error"] = str(exc)
            remaining: list[str] = []
            for item in candidates:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    continue
                candidate = path / item["path"]
                try:
                    candidate.lstat()
                except FileNotFoundError:
                    continue
                except OSError:
                    # An unreadable path is still unresolved state; name it so
                    # the refusal does not imply that the helper removed it.
                    pass
                remaining.append(str(candidate))
            try:
                path.lstat()
            except FileNotFoundError:
                checkout_remains = False
            except OSError:
                checkout_remains = True
            else:
                checkout_remains = True
            if checkout_remains and str(path) not in remaining:
                remaining.append(str(path))
            try:
                Path(admin_path).lstat()
            except FileNotFoundError:
                pass
            except OSError:
                remaining.append(admin_path)
            else:
                remaining.append(admin_path)
            retry_status["remaining"] = remaining
            remaining_text = (
                "; remaining paths: " + _format_changed_paths(remaining) if remaining
                else "; no inventoried checkout or Git-admin path remains"
            )
            raise fail(
                f"permission retry failed; remaining checkout/Git state is "
                f"reported in the phase report: {exc}{remaining_text}",
                phase=("branch_removal" if report["phases"].get("branch_removal") == "failed"
                       else "privileged_retry"),
            ) from exc
        retry_status["status"] = "complete"
        details["resumed"] = True
        details["branch"] = {
            **details["branch"],
            "outcome": "deleted" if branch["delete"] else branch["outcome"],
        }
        return path

    def adopt_leftover(
        leftover: Path,
        logical_shared: object,
        managed: WorktreeInstanceRecord | None,
    ) -> Path:
        """CIU-182: finish a checkout that a failed `rm --force` deregistered.

        Git no longer knows the directory, so nothing about it can be read from
        Git: ownership is proven by the shared record plus the dangling `.git`
        pointer, protected state is found by name, and tracked changes cannot be
        inspected, so both exact consents are required. Only the exact
        `<worktrees dir>/NAME` path is removed; the branch is always kept.

        CIU-183: the callers' `managed` record is threaded in because it is the
        ONLY thing that can name the dead instance's Docker/port records once
        Git is gone. The checkout is not deleted until an identity-scoped
        `ciu clean` has PROVED those resources are removable (the same seam the
        no-marker arm of `remove` uses); a leftover whose instance CIU cannot
        name, or whose cleanup failed, is REFUSED with the checkout left on
        disk rather than deleted on an assumption.
        """
        shared = _shared_worktree()
        resolved = leftover.resolve()
        worktrees_dir = (repo_root / DEFAULT_WORKTREE_DIR).resolve()
        if resolved.parent != worktrees_dir or resolved.name != name:
            raise fail(f"refusing to adopt {leftover}: it resolves outside {worktrees_dir}")
        if Path(logical_shared.worktree_path).resolve() != resolved:
            raise fail(
                f"refusing to adopt {leftover}: the shared record for {name!r} "
                f"names {logical_shared.worktree_path}"
            )
        gitfile = resolved / ".git"
        try:
            pointer = (
                gitfile.read_text(encoding="utf-8").strip()
                if gitfile.is_file() and not gitfile.is_symlink() else ""
            )
        except OSError as exc:
            raise fail(f"could not read {gitfile}: {exc}") from exc
        if not pointer.startswith("gitdir:"):
            raise fail(f"refusing to adopt {leftover}: it has no `.git` pointer file")
        admin = Path(pointer[len("gitdir:"):].strip())
        admin = (admin if admin.is_absolute() else resolved / admin).resolve(strict=False)
        try:
            admin.relative_to(Path(logical_shared.git_common_dir) / "worktrees")
        except ValueError as exc:
            raise fail(
                f"refusing to adopt {leftover}: its `.git` pointer {admin} is "
                "outside this repository's worktree administration"
            ) from exc
        if admin.exists():
            raise fail(
                f"{leftover} still has Git administration at {admin}; it is not a "
                "deregistered leftover, so ordinary removal must handle it"
            )
        branch_name = logical_shared.branch
        if branch_name in {"HEAD", "(detached)", "(bare)", "(unknown)"}:
            raise fail(
                f"refusing to adopt detached leftover {leftover}: it has no branch "
                "name for the exact consent options"
            )
        try:
            mounted = shared.mounts_under(resolved)
        except shared.WorkspaceError as exc:
            raise fail(str(exc), phase="lifecycle_preflight") from exc
        if mounted:
            raise fail(
                f"refusing to remove {resolved}: mount(s) at or under the checkout: "
                + "; ".join(f"{item} (detach it first)" for item in mounted)
                + ". Nothing was removed or unmounted.",
                phase="lifecycle_preflight",
            )
        protected = _leftover_protected_entries(resolved)
        leaks = _removal_leaks(resolved)
        consents = {
            "protected": discard_names == [branch_name],
            "changes": discard_change_names == [branch_name],
        }
        blockers: list[str] = []
        if protected and not consents["protected"]:
            blockers.append(
                f"protected state ({_format_changed_paths(protected)}); pass "
                f"--discard-protected-state {branch_name}"
            )
        if not consents["changes"]:
            blockers.append(
                "tracked and untracked changes cannot be inspected without Git "
                f"registration; pass --discard-changes {branch_name}"
            )
        tip = _git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch_name}"],
                   repo_root).stdout.strip() or None
        details["branch"] = {
            "name": branch_name, "tip": tip, "outcome": "kept-leftover",
            "reason": "an adopted leftover never deletes its branch",
        }
        details["ignored_state"] = []
        details["removed_by_clean"] = []
        details["discarded_changes"] = []
        details["discarded_state"] = [
            {"path": item, "class": "protected", "file_count": 0, "bytes": 0}
            for item in protected
        ] if consents["protected"] else []
        details["uncommitted_changes"] = []

        def leftover_clean_plan() -> dict[str, Any]:
            """CIU-183: what a real run must PROVE before it may delete this path.

            Nothing here may consult Git: this branch is reached only when Git
            no longer registers the checkout, so the instance identity comes
            from the shared record (`managed`) alone. The identity-scoped clean
            removes only Docker objects carrying BOTH the exact
            `ciu.instance` id and the matching `ciu.repo-root` label, which is
            why `--expected-checkout` must name the PHYSICAL path recorded in
            the leftover's own generated facts.
            """
            if managed is None:
                return {
                    "status": "refused",
                    "reason": (
                        f"the shared record for {name!r} does not prove a "
                        "managed CIU instance owns this leftover; CIU cannot "
                        "verify resources to clean"
                    ),
                }
            if not managed.instance_id:
                return {
                    "status": "refused",
                    "reason": (
                        "the shared worktree record has no instance id; CIU "
                        "cannot verify resources to clean"
                    ),
                }
            try:
                primary_ciu_root = _primary_ciu_root_for_record(repo_root, managed)
                expected_checkout = _physical_checkout_for_identity_clean(
                    managed.ciu_root, managed.instance_id
                )
            except WorktreeError as exc:
                return {"status": "failed", "reason": str(exc)}
            return {
                "status": "pending",
                "instance_id": managed.instance_id,
                "primary_ciu_root": str(primary_ciu_root),
                "expected_checkout": str(expected_checkout),
                "command": shlex.join([
                    "ciu", "clean", "--root-folder", str(primary_ciu_root),
                    "--identity", managed.instance_id,
                    "--expected-checkout", str(expected_checkout),
                    *(["--yes"] if yes else []),
                ]),
            }

        # Computed BEFORE the dry-run return, because `--dry-run` must name this
        # same prediction (CIU-182's promise: a dry run predicts and changes
        # nothing). The plan is a pure read of the records and generated facts.
        clean_plan = leftover_clean_plan()
        if dry_run:
            details["dry_run"] = {
                "path": str(resolved), "adopt_leftover": True,
                "blockers": blockers, "leaks": leaks,
                "resource_cleanup": clean_plan,
            }
            return resolved
        if blockers:
            raise fail(
                f"unregistered leftover {resolved} needs explicit consent: "
                + "; ".join(blockers)
            )
        if clean_plan["status"] != "pending":
            mark("resource_cleanup", "failed")
            raise fail(str(clean_plan["reason"]), phase="resource_cleanup")
        try:
            rc = _clean_with_primary_identity(
                Path(clean_plan["primary_ciu_root"]),
                clean_plan["instance_id"],
                expected_checkout=Path(clean_plan["expected_checkout"]),
                yes=yes,
                **({"json_output": True} if _json_output else {}),
            )
        except WorktreeError as exc:
            mark("resource_cleanup", "failed")
            raise fail(str(exc)) from exc
        if rc != 0:
            mark("resource_cleanup", "failed")
            raise fail(
                f"`ciu clean --identity {clean_plan['instance_id']}` failed "
                f"(exit {rc}) for the leftover {resolved}; NOT removing the "
                "checkout, because its resources are unverified and may still "
                "be running",
                phase="resource_cleanup",
            )
        mark("resource_cleanup", "complete")
        # Released only AFTER the clean above proved the resources are gone: a
        # failed clean must leave the lease exactly as it was, because the lease
        # is the evidence that something still owns those Docker resources. The
        # shared record is the one this branch still holds — `release_own_lease`
        # cannot serve here, because its mirror step rediscovers the checkout's
        # Git family through the dangling `.git` pointer that DEFINES a leftover
        # (this branch refuses a live administration above), so it would raise
        # `[S16.9] could not update shared workspace lease` on every adoption.
        # This is the same lock-protected `shared.release_lease(record)` write the
        # no-marker arm performs once a record's own instance store is gone.
        try:
            shared.release_lease(logical_shared)
        except Exception as exc:
            mark("lease_release", "failed")
            raise fail(
                f"could not release the CIU worktree lease: {exc}"
            ) from exc
        mark("lease_release", "complete")
        from . import engine as engine_module
        mark("target_resolution", "complete")
        mark("lifecycle_preflight", "complete")
        mark("checkout_deletion", "running")
        try:
            with shared.workspace_lock(logical_shared.git_common_dir):
                engine_module._rmtree_with_fallback(resolved, repo_root=repo_root)
                if resolved.exists() or resolved.is_symlink():
                    raise WorktreeError(f"leftover checkout remains: {resolved}")
                mark("checkout_deletion", "complete")
                Path(logical_shared.record_path).unlink(missing_ok=True)
        except Exception as exc:
            raise fail(
                f"could not finish the leftover checkout {resolved}: {exc}",
                phase="checkout_deletion",
            ) from exc
        mark("git_registration", "complete")
        mark("shared_record_removal", "complete")
        mark("ciu_record_removal", "complete")
        mark("branch_removal", "kept-leftover")
        details["resumed"] = True
        return resolved

    if keep_branch and delete_branch:
        raise fail("--keep-branch and --delete-branch cannot be used together")
    if root_escalation is None or root_escalation == [] or root_escalation == ():
        root_consent: str | None = None
    elif isinstance(root_escalation, str):
        root_consent = root_escalation
    else:
        root_names = list(root_escalation)
        if len(root_names) != 1:
            raise fail("rm accepts one exact --root-escalation branch")
        root_consent = root_names[0]
    if discard_protected_state is None:
        discard_names: list[str] = []
    elif isinstance(discard_protected_state, str):
        discard_names = [discard_protected_state]
    else:
        discard_names = list(discard_protected_state)
    if len(discard_names) > 1:
        raise fail("rm accepts one exact --discard-protected-state branch")
    if discard_changes is None:
        discard_change_names: list[str] = []
    elif isinstance(discard_changes, str):
        discard_change_names = [discard_changes]
    else:
        discard_change_names = list(discard_changes)
    if len(discard_change_names) > 1:
        raise fail("rm accepts one exact --discard-changes branch")

    try:
        path_hint = find_worktree(repo_root, name)
        logical_shared = _shared_record_for_logical_name(repo_root, name)
        if path_hint is None and logical_shared is not None:
            path_hint = find_worktree(repo_root, str(logical_shared.worktree_path))
        managed = find_instance_record(
            repo_root, name,
            target_path=path_hint.path if path_hint is not None else None,
        )
        if managed is None and logical_shared is not None:
            checkpointed_removal = isinstance(
                logical_shared.metadata.get(_CIU_WORKTREE_REMOVAL_METADATA), dict
            )
            snapshot = logical_shared.metadata.get(_CIU_WORKTREE_RECORD_METADATA)
            if checkpointed_removal and not isinstance(snapshot, dict):
                # A short-lived shared record for a legacy/unmanaged checkout
                # carries sufficient removal evidence but no CIU instance
                # record. Do not reinterpret that absence as a malformed
                # managed-record snapshot during the supported retry.
                managed = None
            else:
                managed = _instance_record_from_shared(logical_shared, name)
        if managed is not None:
            details["record"] = managed
        wt = (
            find_worktree(repo_root, str(managed.git_worktree_path))
            if managed is not None else path_hint
        )
        if wt is None:
            if logical_shared is not None and isinstance(
                logical_shared.metadata.get(_CIU_WORKTREE_REMOVAL_METADATA), dict
            ):
                return resume_permission_retry(logical_shared, managed)
            leftover = repo_root / DEFAULT_WORKTREE_DIR / name
            if leftover.is_dir() and not leftover.is_symlink() and logical_shared is not None:
                return adopt_leftover(leftover, logical_shared, managed)
            hint = (
                f"; an unregistered leftover checkout directory exists at "
                f"{leftover} but no shared record proves it belongs to {name!r}: "
                "review it, then remove it by hand with `rm -rf` (make read-only "
                "entries writable first with `chmod -R u+w`)"
                if leftover.is_dir() else ""
            )
            raise fail(
                f"no worktree named {name!r} under {repo_root}; "
                f"`ciu worktree list` shows what exists{hint}"
            )
        if wt.is_primary or wt.path.resolve() == repo_root.resolve():
            raise fail(
                f"refusing to remove {wt.path}: that is the PRIMARY checkout, "
                "not a worktree instance"
            )
        git_branch = "HEAD" if wt.branch == "(detached)" else wt.branch
        if logical_shared is not None and logical_shared.worktree_path.resolve() != wt.path.resolve():
            raise fail(
                f"shared record for {name!r} names {logical_shared.worktree_path}, "
                f"but Git selected {wt.path}"
            )
        shared = _shared_worktree()
        try:
            family_root, common, _family_branch, _family_head = shared.discover_git_context(repo_root)
            worktree_top, worktree_common, worktree_branch, _worktree_head = (
                shared.discover_git_context(wt.path)
            )
            if (
                worktree_top != wt.path.resolve()
                or worktree_common != common
                or worktree_branch != git_branch
            ):
                raise WorktreeError(
                    f"checkout Git facts changed before removal: path={worktree_top}, "
                    f"common={worktree_common}, branch={worktree_branch}"
                )
            shared_record = shared.find_workspace(common, wt.path.resolve())
        except Exception as exc:
            raise fail(f"could not verify shared Git ownership: {exc}") from exc
        if shared_record is None and logical_shared is not None:
            shared_record = logical_shared
        if managed is not None and (
            managed.git_worktree_path.resolve() != wt.path.resolve()
            or managed.branch != git_branch
        ):
            raise fail(
                f"CIU identity record does not match checkout path/branch for {wt.path}"
            )
        if shared_record is not None:
            source_ok, source_detail = _source_root_accepted(
                repo_root, common, family_root, shared_record.source_git_root,
            )
            if (
                shared_record.worktree_path.resolve() != wt.path.resolve()
                or shared_record.git_common_dir != common
                or shared_record.branch != git_branch
                or not source_ok
            ):
                raise fail(
                    f"shared worktree record does not match the exact checkout "
                    f"path, Git family, or branch for {wt.path}: the recorded "
                    f"source root is {source_detail}. A removed linked worktree of "
                    "this repository is accepted as-is; for a live path CIU will "
                    "not guess: re-register a worktree of this repository there "
                    "(`git worktree add <path> <branch>`) or remove this instance "
                    "from the checkout that created it, and never hand-edit the "
                    "record"
                )
        mark("target_resolution", "complete")
    except WorktreeRemovalError:
        raise
    except WorktreeError as exc:
        raise fail(str(exc)) from exc

    mark("ciu_record_removal", "not-run" if managed is not None else "skipped-no-record")
    report["phases"]["shared_record_removal"] = "not-run"
    path = wt.path
    if dry_run:
        # CIU-182: report what a removal would do or leave behind; change nothing.
        # F2: Git must not refresh the index or take index.lock for a read-only plan.
        previous_locks = os.environ.get("GIT_OPTIONAL_LOCKS")
        os.environ["GIT_OPTIONAL_LOCKS"] = "0"
        try:
            dry_ignored = _ignored_state_summary(wt.path)
            dry_dirty = _worktree_change_paths(wt.path, managed)
            dry_branch = _branch_removal_plan(
                repo_root, wt, managed,
                keep_branch=keep_branch, delete_branch=delete_branch,
            )
            dry_mounts = [str(item) for item in _shared_worktree().mounts_under(wt.path)]
            dry_leaks = _removal_leaks(wt.path)
        except (WorktreeError, _shared_worktree().WorkspaceError) as exc:
            raise fail(str(exc)) from exc
        finally:
            if previous_locks is None:
                os.environ.pop("GIT_OPTIONAL_LOCKS", None)
            else:
                os.environ["GIT_OPTIONAL_LOCKS"] = previous_locks
        dry_branch_name = (
            None if wt.branch in {"(detached)", "(bare)", "(unknown)", "HEAD"}
            else wt.branch
        )
        dry_blockers = [
            f"mount at or under the checkout: {item} (detach it first; --force "
            "does not override)" for item in dry_mounts
        ]
        dry_protected = [item for item in dry_ignored if item["class"] == "protected"]
        if dry_protected:
            dry_blockers.append(
                "protected ignored state ("
                + ", ".join(_format_ignored_state_item(item) for item in dry_protected)
                + f"); pass --discard-protected-state {dry_branch_name}"
            )
        if dry_dirty:
            dry_blockers.append(
                f"uncommitted changes ({_format_changed_paths(dry_dirty)}); pass "
                f"--discard-changes {dry_branch_name}"
            )
        # CIU-191: the dry run also shows the cleanup plan (containers, volumes
        # and networks by name, and what is left alone) in the child's output.
        try:
            dry_ciu_root = (
                managed.ciu_root if managed is not None
                else wt.path / _ciu_root_offset(repo_root)
            )
            dry_marker_present = _ciu_root_marker_present(dry_ciu_root)
            dry_sibling_roots = _sibling_committed_roots(wt.path, dry_ciu_root)
            dry_refusal = _record_less_identityless_refusal(
                wt.path, dry_ciu_root, dry_sibling_roots,
                marker_present=dry_marker_present,
                record_less=managed is None and shared_record is None,
            )
            if dry_refusal is not None:
                dry_blockers_extra = [dry_refusal]
            else:
                _preflight_entries, dry_blockers_extra = _preflight_clean_roots(
                    dry_sibling_roots,
                    dry_ciu_root,
                    include_selected=False,
                    json_output=_json_output,
                )
                if dry_marker_present:
                    try:
                        selected_rc = _clean_in(
                            dry_ciu_root, yes=False, plan_only=True,
                            **({"json_output": True} if _json_output else {}),
                        )
                    except WorktreeError as exc:
                        dry_blockers_extra.append(
                            f"cleanup plan unavailable: {exc}"
                        )
                    else:
                        if selected_rc != 0:
                            dry_blockers_extra.append(
                                f"selected CIU root {dry_ciu_root}: clean preflight "
                                f"(`ciu clean --dry-run`) failed (exit {selected_rc})"
                            )
        except WorktreeError as exc:
            dry_blockers_extra = [f"clean preflight unavailable: {exc}"]
        details["branch"] = {key: value for key, value in dry_branch.items() if key != "delete"}
        details["ignored_state"] = dry_ignored
        details["uncommitted_changes"] = dry_dirty
        dry_blockers.extend(dry_blockers_extra)
        details["dry_run"] = {
            "path": str(wt.path), "adopt_leftover": False,
            "blockers": dry_blockers, "leaks": dry_leaks,
        }
        return wt.path
    # WT-OW-01: refuse before `ciu clean` / any cleanup can touch content that
    # lives on a mount under the checkout. The shared library repeats the check
    # right before deletion; this one protects the adapter's earlier phases.
    try:
        mounted = _shared_worktree().mounts_under(wt.path)
    except _shared_worktree().WorkspaceError as exc:
        raise fail(str(exc), phase="lifecycle_preflight") from exc
    if mounted:
        raise fail(
            f"refusing to remove {wt.path}: mount(s) at or under the checkout: "
            + "; ".join(f"{item} (detach it first)" for item in mounted)
            + ". Nothing was removed or unmounted; --force does not override this check.",
            phase="lifecycle_preflight",
        )
    try:
        ciu_root = (
            managed.ciu_root if managed is not None
            else wt.path / _ciu_root_offset(repo_root)
        )
        marker_present = _ciu_root_marker_present(ciu_root)
    except WorktreeError as exc:
        mark("resource_cleanup", "failed")
        raise fail(str(exc)) from exc
    rootless_managed = (
        managed is not None
        and managed.state == "ready"
        and managed.instance_id is None
        and managed.network is None
        and not marker_present
    )
    try:
        ignored_state = _ignored_state_summary(wt.path)
    except WorktreeError as exc:
        mark("resource_cleanup", "skipped-ignored-state-unknown")
        raise fail(str(exc)) from exc
    protected_state = [item for item in ignored_state if item["class"] == "protected"]
    details["ignored_state"] = ignored_state
    details["discarded_state"] = []
    details["removed_by_clean"] = []
    details["discarded_changes"] = []
    details["uncommitted_changes"] = []
    exact_disposition = discard_names[0] if discard_names else None
    exact_change_disposition = (
        discard_change_names[0] if discard_change_names else None
    )
    branch_name = (
        None if wt.branch in {"(detached)", "(bare)", "(unknown)", "HEAD"}
        else wt.branch
    )
    if root_consent is not None and root_consent != branch_name:
        raise fail(
            f"--root-escalation must name the exact checkout branch "
            f"{branch_name!r}, got {root_consent!r}"
        )
    if exact_disposition == "all":
        raise fail("--discard-protected-state requires one exact branch name, not 'all'")
    if exact_change_disposition == "all":
        raise fail("--discard-changes requires one exact branch name, not 'all'")
    try:
        dirty_paths = _worktree_change_paths(wt.path, managed)
    except WorktreeError as exc:
        mark("resource_cleanup", "failed-status-inspection")
        raise fail(str(exc)) from exc
    details["uncommitted_changes"] = dirty_paths
    if protected_state and branch_name is None:
        mark("resource_cleanup", "skipped-protected-state")
        raise fail(
            f"protected ignored state remains in detached checkout {path}; "
            "it has no branch name for the exact discard option. Preserve or "
            "move that state, or attach the checkout to a local branch before "
            "authorizing its removal"
        )
    if protected_state and exact_disposition != branch_name:
        mark("resource_cleanup", "skipped-protected-state")
        paths = ", ".join(
            _format_ignored_state_item(item) for item in protected_state
        )
        unreadable = any(item.get("size_error") for item in protected_state)
        recovery = (
            "; unreadable protected data remains retained; inspect it and pass "
            f"--discard-protected-state {wt.branch} only if its loss is intended"
            if unreadable else ""
        )
        raise fail(
            f"protected ignored state remains in {path}: {paths}; to discard this "
            f"branch's state explicitly, pass --discard-protected-state {wt.branch}"
            f"{recovery}"
        )
    if exact_disposition is not None:
        if branch_name is None:
            raise fail(
                "--discard-protected-state applies only to a checkout attached "
                "to a local branch"
            )
        if exact_disposition != branch_name:
            raise fail(
                f"--discard-protected-state must name the exact checkout branch "
                f"{branch_name!r}, got {exact_disposition!r}"
            )
        # This exact branch flag is an idempotent authorization. `ciu clean`
        # may have removed the protected state during an earlier attempt.

    if dirty_paths and branch_name is None:
        mark("resource_cleanup", "skipped-dirty-changes")
        raise fail(
            f"uncommitted changes remain in detached checkout {path}: "
            f"{_format_changed_paths(dirty_paths)}; attach it to a local branch before removal"
        )
    if dirty_paths and exact_change_disposition != branch_name:
        mark("resource_cleanup", "skipped-dirty-changes")
        if exact_change_disposition is None:
            raise fail(
                f"uncommitted changes remain in {path}: "
                f"{_format_changed_paths(dirty_paths)}; "
                f"to discard this branch's changes explicitly, pass "
                f"--discard-changes {branch_name}"
            )
        raise fail(
            f"--discard-changes must name the exact checkout branch "
            f"{branch_name!r}, got {exact_change_disposition!r}; changed paths: "
            f"{_format_changed_paths(dirty_paths)}"
        )
    if exact_change_disposition is not None:
        if branch_name is None:
            raise fail("--discard-changes applies only to a checkout on a local branch")
        if exact_change_disposition != branch_name:
            raise fail(
                f"--discard-changes must name the exact checkout branch "
                f"{branch_name!r}, got {exact_change_disposition!r}"
            )

    try:
        branch = _branch_removal_plan(
            repo_root, wt, managed,
            keep_branch=keep_branch, delete_branch=delete_branch,
        )
    except WorktreeError as exc:
        raise fail(str(exc)) from exc
    details["branch"] = {
        key: value for key, value in branch.items() if key != "delete"
    }

    # CIU-138: every OTHER committed CIU root in this checkout owns containers
    # and host data under its own identity. Clean each of them before the
    # selected root (so a sibling failure leaves the selected root's lease and
    # all records untouched) and before any checkout deletion.
    details["root_cleanups"] = []
    # Refuse a checkout that gained uncommitted changes since the initial
    # inventory BEFORE any sibling `ciu clean` tears resources down; the later
    # recheck (after the selected root is cleaned) stays as the final guard.
    try:
        early_dirty_paths = _worktree_change_paths(wt.path, managed)
    except WorktreeError as exc:
        raise fail(
            f"could not recheck uncommitted changes before sibling cleanup: {exc}"
        ) from exc
    early_new_dirty = sorted(set(early_dirty_paths) - set(dirty_paths))
    if early_new_dirty:
        mark("resource_cleanup", "skipped-dirty-changes")
        raise fail(
            "uncommitted changes changed since the initial inventory; review "
            f"the newly changed paths ({_format_changed_paths(early_new_dirty)}) "
            "and retry; no sibling root was cleaned"
        )
    if managed is not None and marker_present and not rootless_managed:
        foreign_ambient = _foreign_ambient_identity(repo_root, managed, ciu_root)
        if foreign_ambient is not None:
            mark("resource_cleanup", "refused-ambient-identity")
            raise fail(foreign_ambient)
    try:
        sibling_roots = _sibling_committed_roots(wt.path, ciu_root)
    except WorktreeError as exc:
        mark("resource_cleanup", "failed-root-discovery")
        raise fail(str(exc)) from exc

    # CIU-229 item 2: a checkout CIU never recorded is refused ONCE here, before
    # any per-root clean preflight, instead of once for every identity-less
    # committed root it carries.
    recordless_refusal = _record_less_identityless_refusal(
        wt.path, ciu_root, sibling_roots,
        marker_present=marker_present,
        record_less=managed is None and shared_record is None,
    )
    if recordless_refusal is not None:
        mark("resource_cleanup", "refused-not-ciu-managed")
        raise fail(recordless_refusal, phase="resource_cleanup")

    preflight_entries: list[dict[str, Any]] = []
    preflight_failures: list[str] = []
    if sibling_roots:
        preflight_entries, preflight_failures = _preflight_clean_roots(
            sibling_roots,
            ciu_root,
            include_selected=marker_present,
            json_output=_json_output,
        )
    selected_preflight_errors = [
        entry for entry in preflight_entries
        if entry["role"] == "selected" and "error" in entry
    ]
    if selected_preflight_errors:
        mark("resource_cleanup", "failed")
        raise fail(
            "selected-root clean preflight was unavailable; no CIU root was "
            "cleaned: " + "; ".join(preflight_failures),
            phase="resource_cleanup",
        )
    if preflight_failures and not force:
        mark("resource_cleanup", "failed")
        raise fail(
            "CIU clean preflight failed; no CIU root was cleaned: "
            + "; ".join(preflight_failures),
            phase="resource_cleanup",
        )
    sibling_failure: str | None = None
    for sibling in sibling_roots:
        entry: dict[str, Any] = {"root": str(sibling), "status": "failed"}
        details["root_cleanups"].append(entry)
        try:
            if not _ciu_root_marker_present(sibling):
                raise WorktreeError(
                    f"[CIU-138] committed CIU root {sibling} has no marker in "
                    "the checkout; refusing to guess its identity"
                )
            sibling_rc = _clean_in(
                sibling, yes=yes,
                **({"json_output": True} if _json_output else {}),
            )
        except WorktreeError as exc:
            mark("resource_cleanup", "failed-sibling-root")
            if not force:
                raise fail(
                    f"{exc}; NOT removing the checkout. Roots already cleaned: "
                    f"{_cleaned_roots_text(details['root_cleanups'])}"
                ) from exc
            sibling_failure = str(exc)
            continue
        if sibling_rc != 0:
            mark("resource_cleanup", "failed-sibling-root")
            if not force:
                raise fail(
                    f"`ciu clean` failed (exit {sibling_rc}) in sibling CIU "
                    f"root {sibling}; NOT removing the checkout. Roots already "
                    f"cleaned: {_cleaned_roots_text(details['root_cleanups'])}",
                    phase="resource_cleanup",
                )
            sibling_failure = f"exit {sibling_rc} in {sibling}"
            continue
        try:
            release_own_lease(sibling)
        except Exception as exc:
            mark("lease_release", "failed")
            raise fail(
                f"could not release the lease of cleaned sibling root "
                f"{sibling}: {exc}"
            ) from exc
        entry["status"] = "cleaned"

    if rootless_managed:
        rc = 0
        mark("resource_cleanup", "skipped-no-resources")
    elif managed is not None and not marker_present:
        if not managed.instance_id:
            mark("resource_cleanup", "failed")
            raise fail(
                f"cannot find a CIU root at {ciu_root} and the shared worktree "
                "record has no instance id; CIU cannot verify resources to clean"
            )
        try:
            primary_ciu_root = _primary_ciu_root_for_record(repo_root, managed)
            physical_checkout = _physical_checkout_for_identity_clean(
                managed.ciu_root, managed.instance_id
            )
            rc = _clean_with_primary_identity(
                primary_ciu_root,
                managed.instance_id,
                expected_checkout=physical_checkout,
                yes=yes,
                **({"json_output": True} if _json_output else {}),
            )
        except WorktreeError as exc:
            mark("resource_cleanup", "failed")
            raise fail(str(exc)) from exc
        if rc == 0:
            mark("resource_cleanup", "complete")
        else:
            mark("resource_cleanup", "failed")
    else:
        try:
            rc = _clean_in(
                ciu_root, yes=yes,
                **({"json_output": True} if _json_output else {}),
            )
        except WorktreeError as exc:
            mark("resource_cleanup", "failed")
            raise fail(str(exc)) from exc
        if rc == 0:
            mark("resource_cleanup", "complete")
        else:
            mark("resource_cleanup", "failed")
    if rc != 0 and not force:
        raise fail(
            f"`ciu clean` failed (exit {rc}) in {ciu_root}; NOT removing the "
            "checkout. Fix the cleanup cause and retry, or pass --force only "
            "when you explicitly accept that resources may be stranded",
            phase="resource_cleanup",
        )
    if rc != 0 or sibling_failure is not None:
        mark("resource_cleanup", "failed-forced")

    if rc == 0 and not rootless_managed:
        try:
            record_path = managed.record_path if managed is not None else None
            if record_path is not None and not record_path.exists() and shared_record is not None:
                shared.release_lease(shared_record)
            elif managed is not None:
                released_record = release_own_lease(ciu_root)
                if managed.lease is not None:
                    expected_record = release_lease(managed)
                    if (
                        released_record is None
                        or released_record.to_dict() != expected_record.to_dict()
                    ):
                        raise WorktreeError(
                            f"CIU worktree record changed during cleanup at "
                            f"{managed.record_path}; refusing removal"
                        )
            mark("lease_release", "complete")
        except Exception as exc:
            mark("lease_release", "failed")
            raise fail(f"could not release the CIU worktree lease: {exc}") from exc
    else:
        mark(
            "lease_release",
            "skipped-no-resources" if rootless_managed else "skipped-clean-failed",
        )

    shared_record_created = False

    def report_library_phase(phase: str, status: str) -> None:
        if phase == "checkout_deletion" and status == "running":
            mark("lifecycle_preflight", "complete")
        if phase == "branch_removal" and status == "kept":
            status = branch["outcome"]
        if (
            phase == "shared_record_removal"
            and status == "complete"
            and (shared_record is None or shared_record_created)
        ):
            status = "created-and-removed"
        mark(phase, status)
        if phase == "checkout_deletion" and status == "complete":
            details["discarded_state"] = latest_ignored_state
            details["discarded_changes"] = dirty_paths
            mark(
                "ciu_record_removal",
                "complete" if managed is not None else "skipped-no-record",
            )

    removal_checkpoint: dict[str, Any] | None = None
    recovery_state: dict[str, Any] = {
        "permission_failure": None,
        "permission_blockers": [],
        "status": "not-triggered",
    }

    def retry_permission_failure(
        context: object, git_admin_dir: Path, git_failure: WorktreeError,
    ) -> bool:
        """Offer exact-path recovery only after Git reports EACCES or EPERM."""
        recovery_state["permission_failure"] = str(git_failure)
        # This callback is installed only after CIU has persisted the exact
        # removal checkpoint above; recovery without it is a caller invariant
        # failure, not a reason to invent a new checkpoint.
        assert removal_checkpoint is not None
        removal_checkpoint["checkpoint_time_ns"] = time.time_ns()
        blockers, inventory_capped = _permission_retry_candidates(
            Path(context.worktree_path), str(git_failure)
        )
        recovery_state["permission_blockers"] = blockers
        if inventory_capped:
            recovery_state["status"] = "refused-inventory-capped"
            details["privileged_retry"] = {
                "status": "refused-inventory-capped",
                "targets": [item["path"] for item in blockers],
                "error": str(git_failure),
                "limit": _IGNORED_STATE_MAX_TOTAL_ENTRIES,
            }
            mark("privileged_retry", "refused-inventory-capped")
            return False
        if not blockers:
            recovery_state["status"] = "refused-no-blocked-target"
            details["privileged_retry"] = {
                "status": "refused-no-blocked-target", "targets": [],
                "error": str(git_failure),
            }
            mark("privileged_retry", "refused-no-blocked-target")
            return False
        command = (
            shlex.join([
                "ciu", "worktree", "rm", name,
                f"--root-escalation={branch_name}",
            ])
            if branch_name is not None and shared_record is not None
            and removal_checkpoint is not None else None
        )
        retry_document: dict[str, Any] = {
            "status": "offered",
            "targets": [item["path"] for item in blockers],
            "error": str(git_failure),
        }
        if command is not None:
            retry_document["command"] = command
        details["privileged_retry"] = retry_document
        recovery_state["status"] = "offered"
        mark("privileged_retry", "offered")
        if (
            root_consent is None or root_consent != branch_name
            or shared_record is None or removal_checkpoint is None
        ):
            return False

        tree_before = _permission_retry_tree_snapshot(
            path, removal_checkpoint, blockers
        )
        mark("privileged_retry", "running")
        retry_document["status"] = "running"
        try:
            from . import engine
            for item in blockers:
                target = _validated_retry_target(
                    path, item,
                    expected_checkout_identity=removal_checkpoint["checkout_identity"],
                )
                if target is None:
                    raise WorktreeError(
                        f"permission retry target disappeared before helper call: {item['path']}"
                    )
                _verify_permission_retry_identity(
                    repo_root, name, managed, shared_record,
                    removal_checkpoint, git_admin_dir,
                )
                physical_target = _physical_retry_target(
                    shared_record, repo_root, path, target
                )
                engine.privileged_rmtree(
                    physical_target,
                    target_identity=(item["device"], item["inode"]),
                    parent_identity=(item["parent_device"], item["parent_inode"]),
                )
                try:
                    target.lstat()
                except FileNotFoundError:
                    pass
                else:
                    raise WorktreeError(
                        f"S6.5 helper returned but blocked target remains: {target}"
                    )
            _refresh_permission_retry_checkpoint_time(
                path, removal_checkpoint, tree_before, blockers
            )
        except Exception as exc:
            recovery_state["status"] = "failed"
            recovery_state["error"] = str(exc)
            retry_document["status"] = "failed"
            retry_document["error"] = str(exc)
            mark("privileged_retry", "failed")
            raise
        recovery_state["status"] = "complete"
        retry_document["status"] = "complete"
        mark("privileged_retry", "complete")
        return True

    def guard_residual_checkout(checkout: Path) -> None:
        """Recheck the checkpoint immediately before the library's local rmtree."""
        if checkout != path:
            raise WorktreeError(
                "permission retry has no matching residual-checkout checkpoint"
            )
        assert removal_checkpoint is not None
        # This guard only runs after the permission-recovery callback returns
        # success, which records this inventory in the enclosing recovery state.
        retry_candidates = recovery_state["permission_blockers"]
        _permission_retry_tree_snapshot(
            checkout, removal_checkpoint, retry_candidates
        )

    try:
        mark("lifecycle_preflight", "running")
        try:
            latest_ignored_state = _ignored_state_summary(wt.path)
        except WorktreeError as exc:
            raise fail(
                f"could not recheck ignored state before checkout removal: {exc}"
            ) from exc
        details["ignored_state"] = latest_ignored_state
        details["removed_by_clean"] = _ignored_state_removed_by_clean(
            ignored_state, latest_ignored_state
        )
        ignored_changes = _ignored_state_changes(
            ignored_state, latest_ignored_state, checkout=wt.path, record=managed
        )
        if ignored_changes:
            raise fail(
                "ignored state changed since the initial inventory: "
                f"{_format_changed_paths(ignored_changes)}; review the "
                "reported inventory and retry"
            )
        try:
            latest_dirty_paths = _worktree_change_paths(wt.path, managed)
        except WorktreeError as exc:
            raise fail(
                f"could not recheck uncommitted changes before checkout removal: {exc}"
            ) from exc
        new_dirty_paths = sorted(set(latest_dirty_paths) - set(dirty_paths))
        details["uncommitted_changes"] = latest_dirty_paths
        if new_dirty_paths:
            raise fail(
                "uncommitted changes changed since the initial inventory; review "
                "the newly changed paths "
                f"({_format_changed_paths(new_dirty_paths)}) "
                "and retry"
            )
        if rc == 0 and shared_record is None:
            try:
                if managed is not None:
                    _ensure_shared_record(repo_root, managed)
                else:
                    shared.adopt_workspace(
                        family_root,
                        wt.path,
                        purpose="ciu",
                        physical_target=_physical_workspace_target(repo_root, wt.path),
                        labels={"ciu.logical_name": name},
                        metadata={
                            "ciu_root_offset": str(_ciu_root_offset(repo_root)),
                            "legacy_record": True,
                        },
                    )
                shared_record = shared.find_workspace(common, wt.path.resolve())
                if shared_record is None:
                    raise WorktreeError(
                        "workspace adoption returned without an exact shared record"
                    )
                shared_record_created = True
            except Exception as exc:
                raise fail(
                    f"could not create exact shared removal evidence: {exc}",
                    phase="lifecycle_preflight",
                ) from exc
        if rc == 0 and shared_record is not None:
            try:
                admin = _checkout_admin_identity(wt.path, common)
                _git_top, _git_common, _git_branch, full_head = (
                    shared.discover_git_context(wt.path)
                )
                removal_checkpoint = {
                    "version": 1,
                    "state": "attempting",
                    "logical_name": name,
                    "workspace_id": shared_record.workspace_id,
                    "source_git_root": str(family_root),
                    "git_common_dir": str(common),
                    "worktree_path": str(shared_record.worktree_path),
                    "physical_worktree_path": str(shared_record.physical_worktree_path),
                    "branch": git_branch,
                    "head": full_head,
                    "resource_cleanup": report["phases"]["resource_cleanup"],
                    "lease_release": report["phases"]["lease_release"],
                    "branch_plan": dict(branch),
                    "checkout_identity": _path_identity(wt.path),
                    "checkpoint_time_ns": time.time_ns(),
                    "git_admin_path": admin["path"],
                    "git_admin_identity": {
                        "device": admin["device"], "inode": admin["inode"],
                    },
                    "git_admin_gitdir_link": admin["gitdir_link"],
                    "checkout_gitfile": admin["checkout_gitfile"],
                    "ignored_state": latest_ignored_state,
                    "discarded_state": latest_ignored_state,
                    "removed_by_clean": details["removed_by_clean"],
                    "discarded_changes": dirty_paths,
                    "uncommitted_changes": latest_dirty_paths,
                    "permission_blockers": [],
                }
                _store_removal_checkpoint(shared, shared_record, removal_checkpoint)
            except Exception as exc:
                raise fail(
                    f"could not save exact removal recovery evidence: {exc}",
                    phase="lifecycle_preflight",
                ) from exc
        # CIU-181: read-only entries this uid owns (0444 files, 0555 dirs) must not
        # leave `git worktree remove --force` half-done after it deregisters.
        # It runs as the library's pre-removal callback, i.e. after every library
        # refusal (lease, record mismatch, mounts), so a refused removal changes
        # no permissions.
        from . import engine as _engine_module

        def make_checkout_writable(_context: object) -> None:
            _engine_module._make_tree_writable(wt.path)

        if shared_record is not None:
            # CIU-240: a removed creating checkout is this repository's own, but
            # the library's removal still needs a LIVE source checkout path.
            shared_record = _resourced_shared_record(
                shared, shared_record, family_root,
            )
            shared.remove_workspace(
                shared_record,
                cleanup=make_checkout_writable,
                force=force,
                delete_branch=bool(branch["delete"]),
                expected_branch_tip=branch["tip"] if branch["delete"] else None,
                checkout_recovery=retry_permission_failure if rc == 0 else None,
                residual_checkout_guard=guard_residual_checkout,
                on_phase=report_library_phase,
            )
        else:
            shared.remove_unrecorded_workspace(
                repo_root,
                wt.path,
                expected_branch=git_branch,
                purpose="ciu-legacy",
                force=force,
                cleanup=make_checkout_writable,
                delete_branch=bool(branch["delete"]),
                expected_branch_tip=branch["tip"] if branch["delete"] else None,
                on_phase=report_library_phase,
            )
    except Exception as exc:
        checkpoint_error = None
        if shared_record is not None and removal_checkpoint is not None:
            try:
                if recovery_state["permission_failure"] is not None:
                    removal_checkpoint["state"] = (
                        "permission-failed"
                        if recovery_state["permission_blockers"]
                        and recovery_state["status"] != "refused-inventory-capped"
                        else "permission-unconfirmed"
                    )
                    removal_checkpoint["permission_error"] = recovery_state["permission_failure"]
                    removal_checkpoint["permission_blockers"] = recovery_state["permission_blockers"]
                    removal_checkpoint["retry_status"] = recovery_state["status"]
                    _store_removal_checkpoint(shared, shared_record, removal_checkpoint)
                elif Path(shared_record.record_path).is_file():
                    _store_removal_checkpoint(shared, shared_record, None)
            except Exception as save_exc:
                checkpoint_error = str(save_exc)
        retry_doc = details.get("privileged_retry")
        if isinstance(retry_doc, dict) and recovery_state["permission_failure"] is not None:
            remaining_paths = []
            for item in recovery_state["permission_blockers"]:
                try:
                    candidate = Path(path) / str(item["path"])
                    candidate.lstat()
                except (FileNotFoundError, OSError, KeyError, TypeError):
                    continue
                remaining_paths.append(str(candidate))
            retry_doc["remaining"] = remaining_paths or (
                [str(path)] if path.exists() else []
            )
            retry_doc["status"] = recovery_state["status"]
            if checkpoint_error:
                retry_doc["checkpoint_error"] = checkpoint_error
        phase = next(
            (
                item for item in (
                    "checkout_deletion", "privileged_retry", "git_registration",
                    "shared_record_removal", "branch_removal",
                )
                if report["phases"].get(item) == "failed"
            ),
            None,
        )
        message = f"shared worktree removal failed: {exc}"
        if retry_doc and retry_doc.get("remaining"):
            message += (
                "; remaining checkout paths: "
                + _format_changed_paths(retry_doc["remaining"])
            )
        if checkpoint_error:
            message += f"; could not persist retry checkpoint: {checkpoint_error}"
        raise fail(message, phase=phase) from exc
    return wt.path


def _network_container_ids(network: str) -> set[str]:
    """The FULL (untruncated) container IDs currently members of *network*.

    Matched against ``docker ps --no-trunc`` IDs in
    :func:`connect_shared_infra_after_up` — ``docker ps``'s default ``.ID``
    format is a truncated 12-char ID, while ``docker network inspect``'s
    ``.Containers`` map is keyed by the FULL 64-char ID; comparing a truncated
    ID against a full one would never match, silently treating every target as
    absent. ``--no-trunc`` on the ``ps`` side is what keeps this comparison
    valid.
    """
    try:
        res = procutil.docker(
            [
                "network", "inspect", network,
                "--format", "{{range $id, $c := .Containers}}{{$id}} {{end}}",
            ],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.1] could not inspect shared-infra network {network!r} "
            f"membership: {exc}"
        ) from exc
    if res.returncode != 0:
        raise WorktreeError(
            f"[S16.1] could not inspect shared-infra network {network!r} "
            f"membership: {(res.stderr or res.stdout or '').strip()}"
        )
    return set((res.stdout or "").split())


def _disconnect_rollback(network: str, connected_ids: list[str]) -> list[str]:
    """Disconnect *connected_ids* from *network* in REVERSE order — only IDs
    THIS invocation itself connected, never a pre-existing member or a
    concurrent no-op. Returns human-readable failure strings for any
    disconnect that itself failed; the caller appends them to the original
    failure rather than swallowing them."""
    failures: list[str] = []
    for cid in reversed(connected_ids):
        try:
            res = procutil.docker(
                ["network", "disconnect", network, cid], capture=True, check=False
            )
        except (FileNotFoundError, OSError) as exc:
            failures.append(f"{cid}: {exc}")
            continue
        if res.returncode != 0:
            failures.append(f"{cid}: {(res.stderr or res.stdout or '').strip()}")
    return failures


def _connect_failure_message(
    cname: str, cid: str, network: str, detail: str, rollback_failures: list[str]
) -> str:
    message = (
        f"[S16.1] could not connect {cname!r} ({cid}) to shared-infra network "
        f"{network!r}: {detail}"
    )
    if rollback_failures:
        message += "; rollback also failed for: " + "; ".join(rollback_failures)
    return message


def connect_shared_infra_after_up(
    repo_root: Path,
    compose_project: str,
    intent: SharedInfraIntent,
) -> None:
    """S16.1/CIU-22 — after a SUCCESSFUL non-dry-run ``docker compose up`` of
    THIS instance's own stack, join its declared diverging-tier services onto
    *intent*'s reference network. Called from ``engine.main_execution`` and
    ``engine.run_shipped``, never before Compose has succeeded and never for a
    dry run.

    This instance's own ``DOCKER_NETWORK_INTERNAL`` and its base compose/
    overlay network declarations are NEVER touched — only the declared
    diverging-service containers gain a SECOND membership, on the reference
    network, via imperative ``docker network connect`` calls outside compose.

    Every precondition below is checked BEFORE any connect is attempted:

    1. Re-resolve *intent.ref_path* against the CURRENT ``git worktree list``
       (the reference may have been removed since `add`); re-read its
       explicit ``[ciu.instance.generated]`` facts; require their
       ``network`` still
       equal *intent.network* (catches a stale recording); refuse any
       declared reference project equal to *compose_project* (a reference
       must belong to the OTHER instance); then re-run the same AND-combined
       reference-liveness check `add` used, so a reference stopped between
       verbs is caught here too.
    2. (S16.1/CIU-52) For every recorded *intent.ref_services* entry, re-run
       the SAME live-name query `add` authenticated the derivation with and
       require the recorded container to still be present under that service
       label on the reference network — an `add`-time record is write-once, so
       a reference re-created under a new identity is caught here rather than
       silently addressed. A no-op when none is declared.
    3. For every declared service, require at least one RUNNING container in
       *compose_project* carrying that service's label — a previously joined
       child masquerading as live infra never satisfies this because it
       carries its OWN project's label, not the reference's.
    4. Only once every precondition above holds does this snapshot the
       reference network's membership and connect each declared-service
       container ABSENT from that snapshot. On every NON-ZERO connect result,
       re-inspect the network for that SAME container ID (Docker STATE, never
       Docker diagnostic TEXT): present means a successful CONCURRENT no-op
       (this invocation never connected it, so it is not recorded and never
       rolled back); absent means a genuine failure, which disconnects only
       this invocation's own zero-return connects, in reverse order, and
       re-raises.

    Never runs ``docker compose down`` on failure: this instance's own stack
    stays up, on its own network, observably not joined.
    """
    from .workspace_env import WorkspaceEnvError, read_generated_facts

    ref = find_worktree(repo_root, str(intent.ref_path))
    if ref is None:
        raise WorktreeError(
            f"[S16.1] shared-infra reference {intent.ref_path} is no longer a "
            f"registered worktree under {repo_root}; it may have been removed. "
            "Restore it, re-run `ciu worktree create --shared-infra` to update the "
            "recorded reference, or `ciu down` this instance."
        )

    # CIU-75: the reference's CURRENT network is a fact read, so it comes from
    # that checkout's own `[ciu.instance.generated]` facts file.
    ref_ciu_root = ref.path / _ciu_root_offset(repo_root)
    try:
        ref_facts = read_generated_facts(ref_ciu_root)
    # CIU-62's three distinct failures — the read (`OSError`), a non-UTF-8 byte
    # (`UnicodeDecodeError`) and a malformed table — still all refuse; the
    # reader normalizes them to `WorkspaceEnvError` at the seam so no call site
    # has to re-derive that the last two are sibling `ValueError` subclasses.
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[S16.1] could not read {ref_ciu_root}: {exc}") from exc

    current_network = ref_facts.get("network", "")
    if not current_network or current_network != intent.network:
        raise WorktreeError(
            f"[S16.1] shared-infra reference network changed (recorded "
            f"{intent.network!r}, now {current_network or '(absent)'!r}); "
            "refusing to join a network that may no longer be the reference's "
            "own."
        )

    for project in intent.ref_projects:
        if project == compose_project:
            raise WorktreeError(
                f"[S16.1] declared reference project {project!r} is this "
                "instance's OWN compose project; a reference project must "
                "belong to the reference instance, not the one joining it."
            )

    _check_reference_network_and_projects(intent.network, intent.ref_projects)

    # S16.1/CIU-52: every recorded reference-service address is re-proven
    # against live Docker state HERE, still inside the every-precondition-
    # before-any-side-effect region — a container name resolved at `create` time
    # is a write-once record, and the reference may have been re-created under
    # a new identity since. A no-op (and zero Docker calls) when none is
    # declared. Nothing has been connected yet, so a refusal here has nothing
    # to roll back.
    _authenticate_ref_services(intent.network, intent.ref_services, recorded=True)

    targets: list[tuple[str, str]] = []
    for service in intent.services:
        try:
            res = procutil.docker(
                [
                    "ps", "--no-trunc",
                    "--filter", f"label=com.docker.compose.project={compose_project}",
                    "--filter", f"label=com.docker.compose.service={service}",
                    "--format", "{{.ID}}\t{{.Names}}",
                ],
                capture=True, check=False,
            )
        except (FileNotFoundError, OSError) as exc:
            raise WorktreeError(
                f"[S16.1] could not query shared-infra service {service!r} in "
                f"project {compose_project!r}: {exc}"
            ) from exc
        rows = [line for line in (res.stdout or "").splitlines() if line.strip()]
        if res.returncode != 0 or not rows:
            raise WorktreeError(
                f"[S16.1] declared shared-infra service {service!r} has no "
                f"running container in compose project {compose_project!r}; "
                "cannot join a service Compose did not start."
            )
        for row in rows:
            cid, _, cname = row.partition("\t")
            targets.append((cid, cname))

    # Deterministic connect order.
    targets.sort(key=lambda t: t[1])

    existing_members = _network_container_ids(intent.network)
    absent = [(cid, cname) for cid, cname in targets if cid not in existing_members]

    connected: list[str] = []
    for cid, cname in absent:
        try:
            result = procutil.docker(
                ["network", "connect", intent.network, cid], capture=True, check=False
            )
        except (FileNotFoundError, OSError) as exc:
            rollback_failures = _disconnect_rollback(intent.network, connected)
            raise WorktreeError(
                _connect_failure_message(
                    cname, cid, intent.network, str(exc), rollback_failures
                )
            ) from exc

        if result.returncode == 0:
            connected.append(cid)
            continue

        # Non-zero: Docker STATE, not Docker diagnostic TEXT, decides the
        # outcome. Re-inspect membership for this SAME target ID. A failure
        # HERE must still roll back this invocation's own earlier successful
        # connects (`connected`) rather than propagate straight past them.
        try:
            members_now = _network_container_ids(intent.network)
        except WorktreeError as exc:
            rollback_failures = _disconnect_rollback(intent.network, connected)
            message = str(exc)
            if rollback_failures:
                message += "; rollback also failed for: " + "; ".join(rollback_failures)
            raise WorktreeError(message) from exc
        if cid in members_now:
            # Another actor joined it between the snapshot and this connect
            # call: a successful concurrent no-op. This invocation never
            # connected it, so it is not recorded and never rolled back.
            continue

        rollback_failures = _disconnect_rollback(intent.network, connected)
        detail = (result.stderr or result.stdout or "").strip()
        raise WorktreeError(
            _connect_failure_message(cname, cid, intent.network, detail, rollback_failures)
        )


# ===========================================================================
# S16.3 — worktree instance concurrency budget (CIU-24)
# ===========================================================================
#
# A repository's git-worktree family shares one host, so nothing today caps
# how many `ciu worktree` instances can be deployed at once against what the
# host can actually sustain. This is deliberately NOT a `[governance]` /
# `[<root>.governance]` value and does NOT participate in CIU-13's global/
# stack governance merge (see governance.resolve_stack_governance): capacity
# is one policy for the whole git-worktree family, never a property of the
# single stack being launched — a stack that raised its own budget could
# starve every sibling instance on the host.
#
# The ONLY file-level configuration source is the PRIMARY *Git* worktree's
# own CIU root's global table:
#
#   [ciu.worktree]
#   max_concurrent_instances = 3
#
# "Primary Git worktree" and "this process's own CIU configuration root" are
# NOT the same path in a monorepo (dev.py:resolve_repo_root walks up to a CIU
# marker, which may sit below `git rev-parse --show-toplevel`) — the offset
# between them is derived once (`_ciu_root_offset`) and re-applied, verbatim,
# to every linked worktree so a candidate's CIU root is never assumed to
# equal its raw git worktree path.

_MAX_CONCURRENT_ENV = "CIU_MAX_CONCURRENT_WORKTREES"
_MAX_CONCURRENT_DECIMAL_RE = re.compile(r"^[1-9][0-9]*$")
_BUDGET_LOCK_NAME = "ciu-worktree-budget.lock"

# The CLOSED key vocabulary of `[ciu.worktree]`. An unknown key here has
# always been a hard refusal rather than a silent ignore, and stays one:
# a misspelled capacity or lease policy that quietly does nothing is exactly
# the "defaults are hazards" shape this estate refuses. `exec_targets`
# (S16.7's per-alias grammar, validated separately by
# `resolve_exec_targets_config`/`parse_exec_targets`) is a member of this
# same table too (CIU-69) — its own contents are NOT re-validated here, only
# its presence as a top-level key is accepted rather than refused.
WORKTREE_TABLE_KEYS = frozenset(
    {
        "max_concurrent_instances", "lease_ttl_hours", "exec_targets", "up",
        "shared_image_tags", "project_images",
    }
)


def _validate_project_images(declared: Any) -> None:
    """Shape check for ``[ciu.worktree] project_images`` (CIU-173)."""
    if (
        not isinstance(declared, list)
        or any(not isinstance(ref, str) or not ref.strip() for ref in declared)
    ):
        raise WorktreeError(
            "[CIU-173] [ciu.worktree] project_images must be an array of "
            "non-empty image references"
        )


def _validate_worktree_table(raw: Any) -> None:
    """Shape + closed-key check for one `[ciu.worktree]` table (S16.3/S16.9)."""
    if not isinstance(raw, Mapping):
        raise WorktreeError(
            f"[S16.3] [ciu.worktree] must be a table, got "
            f"{type(raw).__name__}: {raw!r}"
        )
    unknown = set(raw) - set(WORKTREE_TABLE_KEYS)
    if unknown:
        raise WorktreeError(
            f"[S16.3] unknown key(s) in [ciu.worktree]: "
            f"{', '.join(sorted(unknown))}"
        )
    if "up" in raw:
        profiles = raw["up"]
        if (
            not isinstance(profiles, list)
            or not profiles
            or any(not isinstance(name, str) or not name.strip() for name in profiles)
        ):
            raise WorktreeError(
                "[S16.1] [ciu.worktree] up must be a non-empty array of "
                "profile names"
            )
        normalized = [name.strip() for name in profiles]
        if len(set(normalized)) != len(normalized):
            raise WorktreeError(
                "[S16.1] [ciu.worktree] up contains a duplicate profile name"
            )
    if "shared_image_tags" in raw and not isinstance(raw["shared_image_tags"], bool):
        raise WorktreeError(
            "[CIU-117] [ciu.worktree] shared_image_tags must be a boolean"
        )
    if "project_images" in raw:
        _validate_project_images(raw["project_images"])


def resolve_worktree_image_tag_suffix(
    repo_root: Path,
    *,
    allow_shared_tag: bool = False,
) -> str | None:
    """Return the image-tag suffix for a linked checkout, or ``None``.

    The Git primary checkout keeps declared image tags. A linked checkout uses
    its generated instance identity unless the committed project policy sets
    ``[ciu.worktree].shared_image_tags = true`` or the operator explicitly
    passes ``--allow-shared-tag``. Identity is read from CIU's generated facts
    and, for a managed worktree, must agree with the lifecycle record.
    """
    from .workspace import CiuWorkspaceError, resolve_worktree_git_root

    try:
        git_root = resolve_worktree_git_root(repo_root)
    except CiuWorkspaceError as exc:
        # Preserve standalone source trees, but do not turn a broken .git
        # pointer into the primary-checkout behavior. A .git marker exists
        # somewhere above a real or damaged checkout; if discovery failed in
        # that case the image owner is unknown and the safe answer is refusal.
        candidate = Path(repo_root).resolve()
        try:
            parents = (candidate, *candidate.parents)
            has_git_marker = any(
                (parent / ".git").exists() for parent in parents
            )
        except OSError as marker_error:
            raise WorktreeError(
                f"[CIU-117] could not determine whether {candidate} belongs to "
                f"a Git checkout: {marker_error}"
            ) from marker_error
        if has_git_marker:
            raise WorktreeError(
                f"[CIU-117] could not resolve the checkout's Git identity: {exc}"
            ) from exc
        # A non-Git CIU source tree has no linked-worktree image identity.
        return None
    try:
        entries = list_worktrees(git_root)
    except (RuntimeError, ValueError) as exc:
        raise WorktreeError(
            f"[CIU-117] cannot inspect Git worktree ownership for {git_root}"
        ) from exc
    current = [entry for entry in entries if entry.path.resolve() == git_root.resolve()]
    primaries = [entry for entry in entries if entry.is_primary]
    if len(current) != 1 or len(primaries) != 1:
        raise WorktreeError(
            f"[CIU-117] could not identify exactly one current and primary Git "
            f"worktree for {git_root}"
        )
    if current[0].is_primary:
        return None

    # This is repository-family policy, so a linked branch cannot opt itself
    # out by changing its own copy of the config. It follows the same primary
    # root authority as the capacity cap and lease TTL.
    raw = _primary_worktree_table(Path(repo_root))
    shared = False
    if raw is not None:
        _validate_worktree_table(raw)
        shared = raw.get("shared_image_tags", False)
    if shared or allow_shared_tag:
        return None

    record_path = Path(repo_root) / WORKTREE_INSTANCE_RECORD
    record = None
    if record_path.is_file():
        record = read_instance_record(record_path)
        if record.state != "ready" or not record.instance_id:
            raise WorktreeError(
                f"[CIU-117] linked checkout {git_root} has no ready CIU image identity; "
                "resume it with `ciu worktree ensure` before baking or deploying"
            )

    from .workspace_env import WorkspaceEnvError, read_generated_facts

    try:
        facts = read_generated_facts(Path(repo_root), allow_repair=False)
    except WorkspaceEnvError as exc:
        raise WorktreeError(f"[CIU-117] could not read worktree image identity: {exc}") from exc
    instance_id = facts.get("instance_id")
    if not instance_id:
        raise WorktreeError(
            f"[CIU-117] linked checkout {git_root} has no generated instance_id; "
            "run `ciu env generate` in this checkout before baking or deploying"
        )
    if record is not None and record.instance_id != instance_id:
        raise WorktreeError(
            f"[CIU-117] linked checkout identity disagrees: {record_path} records "
            f"{record.instance_id!r}, generated facts contain {instance_id!r}"
        )
    return instance_id


def declared_project_images(config: Mapping[str, Any]) -> frozenset[str]:
    """Image references the project declares as built here (CIU-173).

    ``[ciu.worktree] project_images`` in the rendering checkout's configuration
    lists images that are project-built although no rendered Compose service
    carries ``build:`` (a stack whose images come from ``ciu bake``). They are
    instance-scoped in a linked worktree exactly like build-declared ones. The
    key only ADDS scoping, so editing it can never weaken isolation. Empty when
    the key is absent.
    """
    ciu = config.get("ciu", {})
    raw = ciu.get("worktree") if isinstance(ciu, Mapping) else None
    if not isinstance(raw, Mapping) or "project_images" not in raw:
        return frozenset()
    _validate_project_images(raw["project_images"])
    return frozenset(ref.strip() for ref in raw["project_images"])


def image_scope_kwargs(config: Mapping[str, Any]) -> dict[str, Any]:
    """Keyword arguments for ``engine.scope_worktree_compose_images`` (CIU-173)."""
    declared = declared_project_images(config)
    return {"declared_images": declared} if declared else {}


def resolve_worktree_up_profiles(
    global_config: Mapping[str, Any],
) -> tuple[str, ...] | None:
    """Validate and return the committed profile list for ``worktree up``."""
    ciu = global_config.get("ciu", {})
    if not isinstance(ciu, Mapping):
        raise WorktreeError("[S16.1] [ciu] must be a table")
    worktree_cfg = ciu.get("worktree")
    if worktree_cfg is None:
        return None
    _validate_worktree_table(worktree_cfg)
    if "up" not in worktree_cfg:
        return None
    names = tuple(name.strip() for name in worktree_cfg["up"])
    from .deploy_pkg.profiles import resolve_profiles

    # An explicit empty env prevents this config check from accidentally
    # validating against a shell's CIU_SERVICES_PROFILE.
    try:
        resolve_profiles(dict(global_config), list(names), env={})
    except ValueError as exc:
        raise WorktreeError(
            f"[S16.1] invalid [ciu.worktree].up profile list: {exc}"
        ) from exc
    return names


def primary_worktree_root(repo_root: Path) -> Path:
    """The registered PRIMARY **Git** worktree of *repo_root*'s family (S16.3).

    This is the git-rooted checkout, NOT necessarily this process's own CIU
    configuration root — see :func:`primary_ciu_root` for the translation.
    Zero or multiple primary entries is a loud ``[S16.3]`` failure; the path
    is never chosen by iteration order.
    """
    primaries = [wt for wt in list_worktrees(repo_root) if wt.is_primary]
    if len(primaries) != 1:
        raise WorktreeError(
            f"[S16.3] expected exactly one primary git worktree under "
            f"{repo_root}, found {len(primaries)}"
        )
    return primaries[0].path


def git_toplevel(repo_root: Path) -> Path:
    """``git rev-parse --show-toplevel`` from *repo_root* (S16.3).

    This is the GIT root, which may sit ABOVE this process's own CIU root in
    a monorepo (see :func:`primary_ciu_root`) — never substituted for it.
    """
    try:
        top, _common = _shared_worktree().discover_git_root(repo_root)
    except WorktreeError as exc:
        raise WorktreeError(
            f"[S16.3] `git rev-parse --show-toplevel` failed in {repo_root}: {exc}"
        ) from exc
    if not top.is_absolute() or not top.is_dir():
        raise WorktreeError(
            f"[S16.3] `git rev-parse --show-toplevel` in {repo_root} did not "
            f"return one absolute, existing directory: {str(top)!r}"
        )
    return top


def _ciu_root_offset(repo_root: Path) -> Path:
    """The relative offset from this process's own git toplevel to its CIU
    root (``Path(".")`` for a standalone CIU git repository). Computed once
    here and re-applied, verbatim, to every linked worktree by both
    :func:`primary_ciu_root` and the candidate translation in
    :func:`worktree_budget_slot` — the sole namespace translation this
    feature uses, never re-derived differently in two places.
    """
    repo_root = Path(repo_root).resolve()
    top = git_toplevel(repo_root)
    try:
        return repo_root.relative_to(top)
    except ValueError as exc:
        raise WorktreeError(
            f"[S16.3] CIU root {repo_root} is not under its own git "
            f"top-level {top}; cannot derive the git-root-to-CIU-root offset"
        ) from exc


def _derived_primary_ciu_root(repo_root: Path) -> tuple[Path, Path, Path]:
    """``(primary git worktree, CIU-root offset, derived primary CIU root)``.

    The whole namespace translation, in one place: *repo_root*'s own offset
    from its Git toplevel, applied verbatim to the registered primary Git
    worktree. The third element may NOT exist as a directory (CIU-167: a CIU
    root that lives only in a linked worktree has no primary checkout), and
    each caller decides what that absence means.
    """
    repo_root = Path(repo_root).resolve()
    offset = _ciu_root_offset(repo_root)
    primary = primary_worktree_root(repo_root)
    return primary, offset, primary / offset


def primary_ciu_root(repo_root: Path) -> Path:
    """This process's family's PRIMARY CIU configuration root (S16.3).

    Applies the EXACT relative offset between *repo_root* (this process's own
    CIU root) and its git toplevel to the registered primary GIT worktree —
    never the git root itself, and never a linked (non-primary) worktree's
    own branch, which may carry a conflicting policy. Failure to derive the
    offset, or an absent derived root, is a loud ``[S16.3]`` failure: silently
    falling back to the git root is exactly the bug this function exists to
    prevent in a monorepo where the CIU marker sits below the git top-level.
    A caller for which "no primary CIU root" means "no policy" must ask
    :func:`_derived_primary_ciu_root` and interpret the absence itself —
    :func:`_primary_worktree_table` is that caller (CIU-167).
    """
    primary, offset, candidate = _derived_primary_ciu_root(repo_root)
    if not candidate.is_dir():
        raise WorktreeError(
            f"[S16.3] derived primary CIU root {candidate} (primary "
            f"worktree {primary} + offset {offset}) does not exist. CIU "
            "derives this checkout's primary root as primary-worktree + this "
            "checkout's CIU-root offset; a root that lives only in a linked "
            "worktree has no primary checkout (CIU-247). Remedy: land this root "
            "marker at the same offset on the primary checkout, or create the "
            "worktree from a base that already contains it."
        )
    return candidate


def resolve_max_concurrent_instances(
    raw: Mapping[str, Any] | None,
    *,
    environ: Mapping[str, str] | None = None,
) -> int | None:
    """S16.3 — validate the file-declared ``[ciu.worktree]`` table and apply
    the ``CIU_MAX_CONCURRENT_WORKTREES`` ambient override.

    *raw* is validated even when an ambient override is also present — an
    ambient override never masks an invalid file table. There is no
    ``0 == unlimited`` sentinel: only absence at BOTH sources means no cap.
    """
    file_value: int | None = None
    if raw is not None:
        _validate_worktree_table(raw)
        if "max_concurrent_instances" in raw:
            value = raw["max_concurrent_instances"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise WorktreeError(
                    "[S16.3] [ciu.worktree] max_concurrent_instances must be "
                    f"a positive integer, got {value!r}"
                )
            file_value = value

    env = os.environ if environ is None else environ
    ambient = env.get(_MAX_CONCURRENT_ENV)
    if ambient is None:
        return file_value
    if not _MAX_CONCURRENT_DECIMAL_RE.match(ambient):
        raise WorktreeError(
            f"[S16.3] ${_MAX_CONCURRENT_ENV} must be a positive decimal "
            f"integer (no sign, no leading zero, no decimal point, no "
            f"surrounding whitespace), got {ambient!r}"
        )
    return int(ambient)


def resolve_worktree_cap(repo_root: Path) -> int | None:
    """S16.3/CIU-24 — the sole concurrency-budget cap for THIS process, read
    once from the PRIMARY CIU root's global ``[ciu.worktree]`` table (never
    the current stack's own render, and never governance.py's CIU-13 global/
    stack merge — see the module banner above).

    A *repo_root* that is not inside a git work tree at all has no worktree
    family and therefore no file-level policy to read. This mirrors the
    codebase's own existing precedent for exactly this condition
    (``engine._check_gitignore``, S1.7): skip the file lookup silently
    rather than raise. An explicit ``CIU_MAX_CONCURRENT_WORKTREES`` ambient
    override is still honoured even then — a caller CAN set that outside
    git — and :func:`worktree_budget_slot` itself will refuse loudly the
    moment it tries to enumerate worktrees for a non-``None`` cap it cannot
    actually honour.
    """
    return resolve_max_concurrent_instances(_primary_worktree_table(repo_root))


def _primary_worktree_table(repo_root: Path) -> Any:
    """The PRIMARY CIU root's raw ``[ciu.worktree]`` table, or ``None``.

    One reader for the whole table, shared by the capacity cap (S16.3) and
    the lease TTL (S16.9), so the two policies can never disagree about WHICH
    checkout's configuration is authoritative.
    """
    repo_root = Path(repo_root).resolve()
    try:
        _shared_worktree().discover_git_root(repo_root)
    except WorktreeError as exc:
        # CIU-163/CIU-222: a root with POSITIVELY no Git metadata has no
        # worktree family, so it has no family policy (see
        # `resolve_worktree_cap`). An indeterminate Git context — metadata up
        # the ancestry, an external GIT_DIR, a broken repository — is NOT
        # "no policy": dropping a configured cap silently is the failure this
        # distinction exists to prevent.
        if _path_may_have_git_context(repo_root):
            raise WorktreeError(
                f"[S16.3] could not establish the Git family of {repo_root}: {exc}"
            ) from exc
        return None
    _primary, _offset, root = _derived_primary_ciu_root(repo_root)
    if not root.is_dir():
        # CIU-167 (operator decision 2026-12-17): an absent derived primary
        # CIU root means "the primary checkout has no policy for this root" —
        # the same answer as an absent `ciu.global.defaults.toml.j2` there.
        # No cap, no lock, no lease TTL. A cap that cannot be enforced is not
        # dropped silently: `worktree_budget_slot` still refuses loudly for a
        # non-None cap (an ambient CIU_MAX_CONCURRENT_WORKTREES is honoured by
        # `resolve_max_concurrent_instances` even against a None table).
        return None
    try:
        root_global = config_model.render_global_chain(
            root, root, write_rendered=False
        )
    except ValueError as exc:
        if not str(exc).startswith("[ERROR] No global configuration found."):
            raise
        root_global = {}
    return root_global.get("ciu", {}).get("worktree")


def resolve_lease_ttl_hours(raw: Mapping[str, Any] | None) -> float | None:
    """S16.9 — the declared ``[ciu.worktree].lease_ttl_hours``, or ``None``.

    ``None`` (the key absent) means NO lease is ever acquired by ``ciu up``
    for this project. That absence is the whole additive-safety story: a
    consumer who configures nothing keeps exactly today's behavior and takes
    on zero new expiry risk for anything already running. There is
    deliberately no non-zero default — a default TTL would start silently
    expiring leases on instances whose operators never opted in.
    """
    if raw is None:
        return None
    _validate_worktree_table(raw)
    if "lease_ttl_hours" not in raw:
        return None
    value = raw["lease_ttl_hours"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        raise WorktreeError(
            "[S16.9] [ciu.worktree] lease_ttl_hours must be a positive "
            f"number of hours, got {value!r}"
        )
    return float(value)


def resolve_worktree_lease_ttl(repo_root: Path) -> float | None:
    """S16.9 — this family's lease TTL, from the PRIMARY CIU root's own
    ``[ciu.worktree]`` table (same authority as the capacity cap). There is
    no ambient override: a lease's lifetime is a repository policy, not
    something a single shell can quietly shorten for one `ciu up`."""
    return resolve_lease_ttl_hours(_primary_worktree_table(repo_root))


@dataclass(frozen=True)
class _BudgetCandidate:
    """One registered, renderable worktree instance, resolved BEFORE the
    S16.3 family lock is taken."""

    worktree_path: Path
    stack: Path
    network: str | None
    project: str | None
    unknown_owner: bool = False


def _candidate_project(candidate_global: dict, candidate_stack: Path) -> str:
    # Lazy import: engine.py imports worktree.py for the budget slot, so a
    # module-level `worktree -> engine` import would cycle.
    from . import engine

    return engine.compose_project_name(candidate_global, candidate_stack)


def _resolve_budget_candidates(
    repo_root: Path, stack_rel: Path
) -> list[_BudgetCandidate]:
    """S16.3 — pre-lock candidate resolution: translate every git-registered
    worktree into its OWN CIU-root/stack/network/compose-project identity,
    rendered against that candidate's OWN explicit
    ``[ciu.instance.generated]`` facts — never the caller's ambient
    IDENTITY. A candidate whose stack is genuinely absent on its checked-out
    branch is skipped (logged, not an error); everything else that cannot be
    resolved truthfully is a loud ``[S16.3]`` failure, never evidence of an
    inactive instance.

    CIU-75 changed the render environment's SHAPE along with its source, and
    the change is deliberate. The pre-cutover code passed the candidate's
    parsed ``ciu.env`` and NOTHING else, so a candidate template referencing
    any non-identity variable (``$USER_UID``, ``$DOCKER_GID``) got it from
    that file. The generated facts file carries identity facts only, so the environment is
    now the ambient process environment MINUS every CIU identity key, PLUS the
    candidate's own facts — the same rule :func:`_sanitized_target_env` uses.
    Identity still comes exclusively from the candidate (which is the property
    this function exists to hold); machine facts, which are identical in every
    checkout on this host, come live from this process instead of from a file
    that may predate a rebuild.
    """
    from .workspace_env import (
        WorkspaceEnvError,
        generated_facts_path,
        identity_env_from_facts,
        read_generated_facts,
    )

    offset = _ciu_root_offset(repo_root)

    candidates: list[_BudgetCandidate] = []
    network_owners: dict[str, Path] = {}
    for entry in list_worktrees(repo_root):
        candidate_ciu_root = entry.path / offset
        candidate_stack = candidate_ciu_root / stack_rel
        if not candidate_stack.is_dir():
            print(
                f"[INFO] [S16.3] {entry.path} has no stack at {stack_rel} on "
                "its checked-out branch; not deployed, excluded from the "
                "worktree capacity count.",
                flush=True,
            )
            continue

        facts_path = generated_facts_path(entry.path)
        try:
            candidate_facts = read_generated_facts(entry.path)
        # CIU-62: the read (`OSError`), a non-UTF-8 byte (`UnicodeDecodeError`,
        # a ValueError SIBLING of WorkspaceEnvError rather than a subclass) and
        # a malformed table are three distinct failures; the reader normalizes
        # all three to WorkspaceEnvError so covering them here is one name.
        except WorkspaceEnvError as exc:
            print(
                f"[WARN] [S16.3] could not read/parse {facts_path}: {exc}; "
                "counting this sibling as a possible active instance.",
                file=sys.stderr, flush=True,
            )
            candidates.append(_BudgetCandidate(
                worktree_path=entry.path, stack=candidate_stack,
                network=None, project=None, unknown_owner=True,
            ))
            continue
        if not candidate_facts:
            # A raw git worktree, never registered as a CIU instance.
            continue
        network = candidate_facts.get("network", "")
        if not network:
            print(
                f"[WARN] [S16.3] {facts_path} declares no instance network; "
                "counting this sibling as a possible active instance.",
                file=sys.stderr, flush=True,
            )
            candidates.append(_BudgetCandidate(
                worktree_path=entry.path, stack=candidate_stack,
                network=None, project=None, unknown_owner=True,
            ))
            continue
        candidate_env = {
            k: v for k, v in os.environ.items() if k not in _CIU_IDENTITY_ENV_KEYS
        }
        candidate_env.update(identity_env_from_facts(candidate_facts))
        if network in network_owners:
            raise WorktreeError(
                f"[S16.3] DOCKER_NETWORK_INTERNAL {network!r} is registered "
                f"to both {network_owners[network]} and {entry.path}; "
                "refusing to count worktree capacity against an ambiguous "
                "network."
            )
        network_owners[network] = entry.path

        try:
            candidate_global = config_model.render_global_chain(
                candidate_stack, candidate_ciu_root,
                write_rendered=False, environ=candidate_env,
            )
        except ValueError as exc:
            print(
                f"[WARN] [S16.3] could not render the global configuration "
                f"for candidate {candidate_stack}: {exc}; counting this "
                "sibling as a possible active instance.",
                file=sys.stderr, flush=True,
            )
            candidates.append(_BudgetCandidate(
                worktree_path=entry.path, stack=candidate_stack,
                network=None, project=None, unknown_owner=True,
            ))
            continue
        try:
            project = _candidate_project(candidate_global, candidate_stack)
        except ValueError as exc:
            print(
                f"[WARN] [S16.3] could not derive the compose project for "
                f"candidate {candidate_stack}: {exc}; counting this sibling "
                "as a possible active instance.",
                file=sys.stderr, flush=True,
            )
            candidates.append(_BudgetCandidate(
                worktree_path=entry.path, stack=candidate_stack,
                network=None, project=None, unknown_owner=True,
            ))
            continue

        candidates.append(_BudgetCandidate(
            worktree_path=entry.path, stack=candidate_stack,
            network=network, project=project,
        ))

    return candidates


def _candidate_deployed(candidate: _BudgetCandidate) -> bool:
    """S16.3 — true only when a container carrying *candidate*'s OWN EXACT
    compose-project label also lists *candidate*'s OWN network.

    Value-qualified, never a bare label-presence check: a P02 child
    container may list the reference network too, but it carries the
    CHILD's project label, never the reference's, so it can never satisfy
    the reference candidate's own query here.
    """
    try:
        result = procutil.docker(
            [
                "ps",
                "--filter", f"label=com.docker.compose.project={candidate.project}",
                "--format", "{{.Networks}}",
            ],
            capture=True, check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        raise WorktreeError(
            f"[S16.3] could not query Docker for candidate project "
            f"{candidate.project!r}: {exc}"
        ) from exc
    if result.returncode != 0:
        raise WorktreeError(
            f"[S16.3] `docker ps` failed for candidate project "
            f"{candidate.project!r}: "
            f"{(result.stderr or result.stdout or '').strip()}"
        )
    for line in (result.stdout or "").splitlines():
        networks = {n.strip() for n in line.split(",") if n.strip()}
        if candidate.network in networks:
            return True
    return False


def _git_common_dir(repo_root: Path) -> Path:
    """The ``.git`` directory shared by every linked worktree of *repo_root*'s
    family (S16.3) — the S16.3 lock lives here so it is visible to, and
    shared by, every sibling worktree regardless of which one takes it."""
    try:
        _top, common = _shared_worktree().discover_git_root(repo_root)
    except WorktreeError as exc:
        raise WorktreeError(
            f"[S16.3] `git rev-parse --git-common-dir` failed in {repo_root}: {exc}"
        ) from exc
    return common


@contextmanager
def worktree_budget_slot(
    repo_root: Path,
    cap: int | None,
    current_network: str,
    stack_rel: Path,
) -> Iterator[None]:
    """S16.3/CIU-24 — the locked count-and-start critical section.

    ``cap is None`` (no configured budget) yields immediately: no candidate
    resolution, no Docker call, no lock. Otherwise every candidate's identity
    is resolved BEFORE the family-wide flock is acquired — only the Docker
    queries, the count decision, and the caller's own compose executor
    (invoked INSIDE this context, at the ``yield``) run while the lock is
    held. The lock is released in a ``finally`` on every return or raise from
    that caller code, so a Compose failure leaves no lasting reservation.

    If *current_network* is already deployed, this yields even when the
    observed count is at or over *cap* — an already-running instance may be
    reconciled (e.g. re-``up``) after the policy is later lowered. Otherwise
    a count ``>= cap`` refuses before the caller's executor ever runs.
    """
    if cap is None:
        yield
        return

    repo_root = Path(repo_root).resolve()
    if stack_rel.is_absolute():
        raise WorktreeError(
            f"[S16.3] stack_rel must be relative to repo_root, got {stack_rel!r}"
        )

    candidates = _resolve_budget_candidates(repo_root, stack_rel)
    networks = {c.network for c in candidates if c.network is not None}
    if current_network not in networks:
        raise WorktreeError(
            f"[S16.3] current network {current_network!r} is not among the "
            f"registered worktree instances' own DOCKER_NETWORK_INTERNAL "
            f"values ({sorted(networks)}); cannot count capacity for an "
            "unregistered instance."
        )

    lock_path = _git_common_dir(repo_root) / _BUDGET_LOCK_NAME
    lock_fh = open(lock_path, "a+")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            deployed_count = sum(1 for c in candidates if c.unknown_owner)
            current_deployed = False
            for candidate in candidates:
                if candidate.unknown_owner:
                    continue
                assert candidate.network is not None
                assert candidate.project is not None
                is_deployed = _candidate_deployed(candidate)
                if candidate.network == current_network:
                    current_deployed = is_deployed
                elif is_deployed:
                    deployed_count += 1
            if not current_deployed and deployed_count >= cap:
                raise WorktreeError(
                    f"[S16.3] worktree capacity refused: {deployed_count} "
                    f"other instance(s) already deployed >= cap {cap} "
                    f"(current network {current_network!r} not yet deployed)"
                )
            yield
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    finally:
        lock_fh.close()
