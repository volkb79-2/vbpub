"""Isolated, source-first release transactions.

``cmru release`` is deliberately launched from an ordinary developer checkout but
never publishes from it.  A transaction pins ``origin/main`` to a commit, creates
an isolated worktree on a private ``cmru-release-<id>`` branch, and executes the
release child there.  The caller's uncommitted files therefore cannot leak into a
wheel, image, tag, or release asset.

The parent process owns a repository-local flock for the lifetime of its child.
The child builds and publishes from the fixed candidate, then pushes that exact
branch tip to ``origin/main``. When ``origin/main`` advanced during the gate the
push is rejected; the candidate is then never rebased or force-pushed. Instead
``origin/main`` is merged INTO the candidate (``--no-ff``, at most three
attempts). A clean merge promotes even when ``origin/main`` advanced the
released project's paths; that difference is reported because the tag still
points at the released candidate. A conflict or non-conflict merge failure
stops with recovery instructions (REL-04, see :func:`promote_workspace`).
"""
from __future__ import annotations

import ctypes
import errno
import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator, Mapping, NamedTuple, Sequence

from cmru.git_auth import (
    GitHubGitAuth,
    run_local_git,
    run_remote_git,
    without_publisher_tokens,
)
from cmru.credential_handoff import (
    CHILD_ENV,
    CREDENTIAL_FD_ENV,
    CREDENTIAL_STATE_ENV,
    CredentialHandoff,
    encode as encode_credentials,
)
# RefusedBeforeChange / ReleaseLockHeld live in the domain-error family
# (``cmru.errors``); re-exported here because callers know them as
# ``transaction.RefusedBeforeChange``.
from cmru.errors import (  # noqa: F401
    CmruError,
    RefusedBeforeChange,
    ReleaseLockHeld,
    UnsafeRecord,
    UsageRefusal,
)


# CHILD_ENV is imported from cmru.credential_handoff (single definition).
BRANCH_ENV = "CMRU_RELEASE_BRANCH"
BASE_ENV = "CMRU_RELEASE_BASE"
RELEASE_CONTROLLER_VERSION_ENV = "CMRU_RELEASE_CONTROLLER_VERSION"
RELEASE_CONTROLLER_WHEEL_SHA256_ENV = "CMRU_RELEASE_CONTROLLER_WHEEL_SHA256"
RELEASE_CONTROLLER_FILES_SHA256_ENV = "CMRU_RELEASE_CONTROLLER_FILES_SHA256"
# Redesign section D: the bound launcher handed to project steps is internal.
INTERNAL_BIN_ENV = "CMRU_INTERNAL_BIN"
# KI-81: the interpreter of the RUNNING cmru (its ``sys.executable``), handed to every
# project step. The bound launcher above is a ``/bin/sh`` wrapper that execs it, so a step
# that needs the controller's Python environment (the host release-gate driver) reads it
# here instead of parsing that wrapper. tools/run_release_gate.py spells the same name and a
# test pins the two together.
INTERNAL_PYTHON_ENV = "CMRU_INTERNAL_PYTHON"
_LEGACY_RESUME_METADATA_KEY = "transaction_scope"
_LEGACY_RESUME_METADATA_VALUE = "legacy-release-resume"
# REL-14: one commit-id grammar for sidecars and abandon -- SHA-1 (40 hex) and
# SHA-256 (64 hex) object formats alike.
COMMIT_ID_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def is_transaction_child(repo_root: Path) -> bool:
    """Return whether this process is running in its exact managed child worktree.

    The environment carries routing facts from :func:`run_child`, but it is not
    ownership evidence by itself: callers can set environment variables. Verify
    the Git worktree, same-family source root, transaction branch, and shared
    CMRU ownership record (or a validated legacy release adoption) before
    allowing the in-place path. A parser switch is not part of the public grammar.
    """
    if os.environ.get(CHILD_ENV) != "1":
        return False
    expected_path = os.environ.get("CMRU_WORKSPACE_PATH", "").strip()
    expected_source_root = os.environ.get("CMRU_SOURCE_GIT_ROOT", "").strip()
    expected_branch = os.environ.get(BRANCH_ENV, "").strip()
    expected_base = os.environ.get(BASE_ENV, "").strip()
    expected_workspace_id = os.environ.get("CMRU_WORKSPACE_ID", "").strip()
    if not all((expected_path, expected_source_root, expected_branch,
                expected_base, expected_workspace_id)):
        raise RuntimeError("incomplete CMRU transaction child context")
    expected_path_obj = Path(expected_path).expanduser().resolve()
    source_root_obj = Path(expected_source_root).expanduser().resolve()
    if expected_path_obj != Path(repo_root).resolve():
        raise RuntimeError(
            "CMRU transaction child context does not match the loaded repository root"
        )

    shared = _shared_worktree()
    try:
        child_top, child_common, actual_branch, child_head = shared.discover_git_context(
            expected_path_obj
        )
        source_top, source_common, _source_branch, _source_head = shared.discover_git_context(
            source_root_obj
        )
        worktrees = shared.list_git_worktrees(source_top)
        record = shared.find_workspace(child_common, child_top)
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(f"invalid CMRU transaction child worktree: {exc}") from exc

    child_top = Path(child_top).resolve()
    source_top = Path(source_top).resolve()
    if child_top != expected_path_obj or source_top != source_root_obj:
        raise RuntimeError("CMRU transaction child paths do not resolve to Git worktree roots")
    if Path(child_common).resolve() != Path(source_common).resolve():
        raise RuntimeError("CMRU transaction child belongs to a different Git family")
    if actual_branch != expected_branch:
        raise RuntimeError(
            f"CMRU transaction child branch mismatch: expected {expected_branch!r}, "
            f"found {actual_branch!r}"
        )

    if _is_release_branch(actual_branch):
        purpose = "release"
    elif _is_build_branch(actual_branch):
        purpose = "build"
    else:
        raise RuntimeError(
            f"CMRU transaction child branch is not managed: {actual_branch!r}"
        )

    matches = [
        entry for entry in worktrees
        if Path(entry.path).resolve() == child_top
    ]
    if len(matches) != 1 or matches[0].is_primary or matches[0].branch != actual_branch:
        raise RuntimeError("CMRU transaction child is not a registered secondary worktree")

    if record is None:
        raise RuntimeError("CMRU transaction child has no shared ownership record")
    _require_cmru_record_purpose(record, purpose, child_top)
    if record.purpose == "cmru-legacy" and purpose != "release":
        raise RuntimeError("recordless legacy compatibility is release-resume only")
    if record.branch != actual_branch or Path(record.worktree_path).resolve() != child_top:
        raise RuntimeError("CMRU shared transaction record does not match its worktree")
    if Path(record.source_git_root).resolve() != source_root_obj:
        raise RuntimeError("CMRU shared transaction record has a different source root")
    if record.workspace_id != expected_workspace_id:
        raise RuntimeError("CMRU transaction child workspace ID does not match its record")
    if record.base_commit != expected_base:
        raise RuntimeError("CMRU transaction child base does not match its record")
    if record.purpose == "cmru-legacy":
        metadata = getattr(record, "metadata", None)
        if (
            not isinstance(metadata, Mapping)
            or metadata.get(_LEGACY_RESUME_METADATA_KEY) != _LEGACY_RESUME_METADATA_VALUE
        ):
            raise RuntimeError(
                "legacy CMRU release child has no validated resume metadata"
            )
        _validate_legacy_release_progress(
            source_root_obj, child_top, actual_branch, child_head,
        )

    return True


def internal_launcher(repo_root: Path) -> str | None:
    """Return the ``CMRU_INTERNAL_BIN`` launcher, only inside a transaction child.

    Redesign section D: an operator's ambient environment must never choose the
    executable a release child runs. The value is honoured only when this
    process is verifiably its managed transaction child; an invalid child
    context fails closed (ignored) rather than trusting the variable.
    """
    value = os.environ.get(INTERNAL_BIN_ENV, "").strip()
    if not value:
        return None
    try:
        child = is_transaction_child(repo_root)
    except RuntimeError:
        return None
    return value if child else None


def _git(repo_root: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo_root, text=True, capture_output=True, check=False,
    )
    if check and result.returncode:
        raise RuntimeError(
            f"git {' '.join(args)} failed ({result.returncode}): "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout.strip()


def _common_git_dir(repo_root: Path) -> Path:
    return _shared_worktree().discover_git_root(repo_root)[1]


class TransactionDirectoryRootError(RuntimeError):
    """A transaction directory could not be created beneath its required root."""


def _require_real_directory_root(
    root: Path, operation: str, *, original: OSError | None = None,
) -> None:
    """Require an existing, non-symlink directory for one filesystem operation."""
    try:
        root_info = root.lstat()
    except FileNotFoundError as exc:
        error = TransactionDirectoryRootError(
            f"cannot {operation}: directory root is missing: {root}"
        )
        raise error from (original if original is not None else exc)
    if not stat.S_ISDIR(root_info.st_mode):
        error = TransactionDirectoryRootError(
            f"cannot {operation}: directory root is not a real directory: {root}"
        )
        if original is not None:
            raise error from original
        raise error


def _mkdir_below(
    root: Path, directory: Path, operation: str, *, exist_ok: bool = True,
) -> None:
    """Create missing directory levels below an existing, real root only."""
    _require_real_directory_root(root, operation)
    relative = directory.relative_to(root)
    current = root
    for index, part in enumerate(relative.parts):
        current /= part
        try:
            current.mkdir(exist_ok=exist_ok if index == len(relative.parts) - 1 else True)
        except FileNotFoundError as exc:
            _require_real_directory_root(root, operation, original=exc)
            raise


def _remove_empty_evidence_parent_chain(
    evidence_parent: Path,
    project_root: Path,
    rollback_errors: list[Exception],
) -> None:
    """Remove only empty evidence parents strictly below the project boundary."""
    current = evidence_parent
    while current != project_root and current.exists():
        # The project root is never release cleanup state.  Keep this explicit
        # even though the loop condition should stop here, so a boolean mutation
        # reaches this refusal instead of attempting to remove the checkout.
        if current == project_root or current.parent == current:
            rollback_errors.append(TransactionDirectoryRootError(
                "cannot roll back retained release evidence: "
                f"refusing to remove project boundary {current}"
            ))
            break
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _shared_workspace_record(shared: Any, common: Path, path: Path) -> Any | None:
    """Find the shared lifecycle record for one literal Git worktree path."""
    return shared.find_workspace(common, path)


def _require_cmru_record_purpose(record: Any, purpose: str, path: Path) -> None:
    """Refuse to treat another product's shared checkout as a CMRU transaction.

    ``cmru-legacy`` records either the compatibility removal bridge or a
    validated adoption of an older release candidate; its branch still has to
    match the requested CMRU operation before that record can be resumed or
    discarded.
    """
    expected = f"cmru-{purpose}"
    if record.purpose not in {expected, "cmru-legacy"}:
        raise RuntimeError(
            f"{path} is recorded as workspace purpose {record.purpose!r}, "
            f"not a CMRU {purpose} transaction"
        )


@dataclass(frozen=True)
class ReleaseWorkspace:
    """The immutable source snapshot and private branch for one release."""

    repo_root: Path
    path: Path
    branch: str
    base: str
    context: object | None = None
    is_prunable: bool = False

    @property
    def workspace_id(self) -> str | None:
        value = getattr(self.context, "workspace_id", None)
        if value:
            return str(value)
        return _shared_worktree().workspace_id_for_path(self.path)


def _validate_legacy_release_progress(
    repo_root: Path, path: Path, branch: str, head: str,
) -> str:
    """Require a valid, committed legacy-release checkpoint at or before HEAD."""
    if not _is_release_branch(branch):
        raise RuntimeError(f"{path} is not a retained cmru release branch (got {branch!r})")
    if not COMMIT_ID_RE.fullmatch(head):
        raise RuntimeError(f"{path} has an invalid Git HEAD; refusing legacy resume")
    progress_workspace = ReleaseWorkspace(
        repo_root=repo_root.resolve(), path=path.resolve(), branch=branch, base=head,
    )
    progress = read_release_progress(repo_root, progress_workspace)
    if progress is None or not COMMIT_ID_RE.fullmatch(progress):
        raise RuntimeError(
            f"{path} has no valid CMRU release progress record; refusing legacy resume"
        )
    progress_check = run_local_git(
        path, "merge-base", "--is-ancestor", progress, head,
        capture_output=True, text=True, check=False,
    )
    if progress_check.returncode == 1:
        raise RuntimeError(
            f"{path} release progress is not an ancestor of the retained candidate; "
            "refusing legacy resume"
        )
    if progress_check.returncode != 0:
        detail = progress_check.stderr.strip() or progress_check.stdout.strip() or "no diagnostic output"
        raise RuntimeError(
            f"cannot validate legacy release progress for {path} "
            f"({progress_check.returncode}): {detail}"
        )
    return progress


# The operational failures the worktree library, git and the filesystem raise
# (``worktree.WorkspaceError`` is a ``RuntimeError``).  Sites that translate a
# library/OS failure into a clean ``RuntimeError`` catch exactly these, so a
# programming error (KeyError, TypeError, AttributeError...) keeps its traceback
# instead of being flattened to ``str(exc)`` (CLI-06).
_DOMAIN_ERRORS = (RuntimeError, OSError, ValueError, subprocess.SubprocessError)


def _shared_worktree():
    """Load the internal source dependency in checkout and wheel modes."""
    try:
        import worktree
        return worktree
    except ModuleNotFoundError:
        # Source-tree test runners import cmru/src directly.  Wheels include
        # this same package through pyproject's package-dir mapping; this
        # fallback only makes direct source execution use that canonical source.
        library_src = Path(__file__).resolve().parents[3] / "libraries" / "worktree" / "src"
        if library_src.is_dir():
            sys.path.insert(0, str(library_src))
            import worktree
            return worktree
        raise


def project_git_family_groups(
    repo_root: Path, projects: Sequence[object],
) -> dict[Path, list[object]]:
    """Group selected projects by their actual Git object/ref family.

    The CMRU root is orchestration scope, not automatically a Git root.  A
    central orchestration file may therefore coordinate projects from several
    repositories, but each family gets its own transaction workspace.  The
    insertion order is retained so release ordering remains the configured
    project order within each family.
    """

    shared = _shared_worktree()
    groups: dict[tuple[Path, Path], list[object]] = {}
    for project in projects:
        project_root = getattr(project, "project_root", None)
        if project_root is None:
            raise RuntimeError("CMRU project has no project_root; cannot resolve its Git family")
        selected = Path(project_root)
        if not selected.is_absolute():
            selected = repo_root / selected
        selected = selected.resolve()
        try:
            top, common, _branch, _head = shared.discover_git_context(selected)
        except _DOMAIN_ERRORS as exc:
            raise RuntimeError(
                f"CMRU project root {selected} is not inside a usable Git worktree: {exc}"
            ) from exc
        groups.setdefault((common, top), []).append(project)
    if not groups:
        try:
            top, _common, _branch, _head = shared.discover_git_context(repo_root)
        except _DOMAIN_ERRORS as exc:
            raise RuntimeError(
                f"CMRU root {repo_root} has no selected project Git family: {exc}"
            ) from exc
        return {top: []}
    by_root: dict[Path, list[object]] = {}
    for (_common, top), members in groups.items():
        by_root[top] = members
    return by_root


def source_git_root_for_projects(repo_root: Path, projects: Sequence[object]) -> Path:
    """Resolve the sole Git family for one transaction child.

    Multi-family callers split the operation with
    :func:`project_git_family_groups`; retaining this strict helper prevents a
    single child from accidentally treating independent repositories as one
    worktree.
    """
    groups = project_git_family_groups(repo_root, projects)
    if len(groups) != 1:
        details = ", ".join(str(root) for root in sorted(groups))
        raise UsageRefusal(
            "selected CMRU projects belong to independent Git families; split the "
            f"transaction by family before allocating a worktree ({details})"
        )
    return next(iter(groups))


class _SyncLocalMainResult(NamedTuple):
    """The private outcome of one caller-main synchronization attempt."""

    ok: bool
    reason: str = ""


@contextmanager
def release_lock(repo_root: Path) -> Iterator[None]:
    """Serialize local release transactions without relying on a mutable checkout."""
    common_dir = _common_git_dir(repo_root)
    _mkdir_below(common_dir, common_dir, "create release lock")
    lock_path = common_dir / "cmru-release.lock"
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ReleaseLockHeld("Another cmru release transaction is already running.") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def fetch_origin_main(
    repo_root: Path, *, git_auth: GitHubGitAuth | None = None,
) -> str:
    """Fetch and return the exact remote commit authoritative for a new release."""
    run_remote_git(
        repo_root, "fetch", "--prune", "origin", "main", auth=git_auth, check=True,
    )
    return _git(repo_root, "rev-parse", "origin/main")


def local_main_divergence(
    repo_root: Path, *, ref: str = "main", against: str = "origin/main",
) -> tuple[int, int]:
    """Return commits ``(ahead, behind)`` for ``ref`` relative to ``against``.

    KI-20: ``ref`` always reads the SHARED ``refs/heads/main`` unless a caller
    overrides it -- in a repo with many worktrees, ``refs/heads/main`` is one
    object-store-wide ref, unrelated to which worktree/commit the invoking
    checkout actually has checked out. Pass ``ref="origin/main"`` (or any
    git-resolvable ref, including ``"HEAD"`` for "whatever this invocation's
    own checkout has") to evaluate against something other than the literal
    local ``main`` branch.

    ``against`` defaults to ``origin/main``. KI-238 keeps these counts
    advisory: a release may select the checked-out commit or the fetched
    ``origin/main`` snapshot, but the caller still uses this comparison to
    describe local-main divergence rather than to gate the selected source.
    """
    try:
        counts = _git(repo_root, "rev-list", "--left-right", "--count", f"{ref}...{against}")
        ahead, behind = counts.split()
        return int(ahead), int(behind)
    except (RuntimeError, ValueError) as exc:
        label = "local main" if ref == "main" else repr(ref)
        raise RefusedBeforeChange(
            f"Cannot compare {label} with {against}; fetch/repair the ref, or pass a "
            "different --ahead-check-ref, before starting a release."
        ) from exc


#: How a retained build's source commit was chosen: the checked-out commit
#: (``head``, possibly unpushed) or the fetched ``origin/main`` (``origin-main``).
BUILD_SOURCE_MODES = ("head", "origin-main")


def assert_build_source_publishable(
    repo_root: Path, project_name: str, manifest: Mapping[str, Any],
    *, git_auth: GitHubGitAuth | None = None,
) -> None:
    """Refuse to publish a ``head`` build whose commit origin/main does not contain (H1).

    A default ``cmru build`` snapshots the checked-out commit, which may be an
    unpushed or feature-branch commit.  Such bytes are good locally but must not
    become a normal published artifact: publication requires the source commit to
    be an ancestor of a freshly fetched ``origin/main``.  ``origin-main`` builds
    are unchanged; a record without ``source_mode`` is checked like a ``head`` build.
    """
    mode = manifest.get("source_mode")
    if mode == "origin-main":
        return
    # ``head`` builds, and records WITHOUT the field: a dev cmru wrote HEAD builds
    # without it after KI-95, so absence proves nothing. The ancestor check is free
    # for a genuine (older) origin/main build, whose commit is on origin/main.
    commit = str(manifest.get("source_commit", ""))
    try:
        fetch_origin_main(repo_root, git_auth=git_auth)
    except (subprocess.CalledProcessError, OSError, RuntimeError) as exc:
        raise UnsafeRecord(
            f"{project_name}: cannot verify that build source {commit[:12]} is contained "
            f"in origin/main (fetch failed: {type(exc).__name__}); refusing to publish. "
            "Fix connectivity/credentials and retry."
        ) from exc
    result = subprocess.run(
        ["git", "-C", str(repo_root), "merge-base", "--is-ancestor", commit, "origin/main"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise UnsafeRecord(
            f"{project_name}: this build used the checked-out commit {commit[:12]} (a HEAD "
            "build), which is not contained in the freshly fetched origin/main, so its bytes "
            "must not be published as a normal artifact. Push/merge that commit to origin/main "
            "and publish again, or rebuild from the published source with "
            "`cmru build --from-origin-main` and publish that output."
        )


def local_head_commit(repo_root: Path) -> str:
    """Return the full commit id the caller's checkout (or worktree) is on."""
    return _git(repo_root, "rev-parse", "HEAD")


def local_head_branch(repo_root: Path) -> str | None:
    """Return the checked-out local branch name, or ``None`` when HEAD is detached.

    A Git failure is not a detached HEAD: :func:`_git` raises with the command's
    status and stderr instead of collapsing it into ``None``.
    """
    return _git(repo_root, "branch", "--show-current") or None


def _upstream_ref_resolves(repo_root: Path, ref: str) -> bool:
    """Return whether ``ref`` resolves to a commit in ``repo_root``.

    A non-resolution (``git rev-parse --verify --quiet`` exits 1) returns
    ``False``; any other Git failure raises instead of masquerading as a
    missing upstream.
    """
    result = run_local_git(
        repo_root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise RuntimeError(
        f"git rev-parse --verify --quiet {ref}^{{commit}} failed "
        f"({result.returncode}): "
        f"{result.stderr.strip() or result.stdout.strip()}"
    )


def local_branch_upstream_ref(repo_root: Path, branch: str) -> str | None:
    """Return ``branch``'s configured upstream ref if it resolves, or ``None``.

    The result is the full remote-tracking or local ref stored in the branch's
    upstream configuration (for example ``refs/remotes/origin/main``), not the
    branch itself; a build snapshot that tracks it reproduces the ordinary
    checkout's fork point.  A configured ref that no longer resolves to a
    commit (for example a pruned remote-tracking ref) is treated as no usable
    upstream, so the caller warns and leaves the snapshot untracked instead of
    failing the build.  A Git failure while querying raises.
    """
    configured = _git(
        repo_root, "for-each-ref", "--format=%(upstream)", f"refs/heads/{branch}",
    )
    if not configured or not _upstream_ref_resolves(repo_root, configured):
        return None
    return configured


def ahead_paths(
    repo_root: Path, *, ref: str = "main", against: str = "origin/main",
    paths: Sequence[str] = (),
) -> list[str] | None:
    """Paths under ``paths`` touched by commits ``ref`` has but ``origin/main`` does not.

    KI-238: the release guard used to REFUSE whenever ``refs/heads/main`` was
    ahead of ``origin/main``. In a shared checkout ``refs/heads/main`` is one
    object-store-wide ref that any concurrent session may advance with work for
    another project, so an ahead state can be ordinary even when the selected
    source is not local ``main``. The release reports the ahead paths as
    advisory information, including when the checked-out HEAD is the default
    source, rather than turning that state into a refusal.

    ``paths`` are repo-root relative project roots. ``None`` means the question
    could NOT be answered -- no scope was known, or the query failed -- and the
    caller must say "impact undetermined" rather than "touches no project"; an
    empty list means the query ran and found nothing.

    Two git details this must not get wrong: a root that names a project is
    handed over as a LITERAL pathspec (``:(literal)``) so a root containing
    pathspec magic, a wildcard or a leading ``:`` cannot select other files;
    and merge commits contribute their FIRST-PARENT diff (``-m --first-parent``)
    because plain ``git log --name-only`` hides a merge's changes, which would
    otherwise report a merged change under a released path as untouched.
    """
    if not paths:
        return None
    try:
        out = _git(
            repo_root, "log", "-m", "--first-parent", "--format=", "--name-only",
            f"{against}..{ref}", "--", *[f":(literal){path}" for path in paths],
        )
    except RuntimeError:
        return None
    return sorted({line for line in out.splitlines() if line.strip()})


@dataclass(frozen=True)
class MainDivergence:
    """Advisory result of comparing a caller-side ref with origin/main (KI-238).

    ``touched`` is ``None`` when the touched-path question could not be
    answered (unknown scope or a failed query); the caller then warns that the
    impact is undetermined instead of claiming no released project is touched.
    """

    ahead: int = 0
    behind: int = 0
    touched: tuple[str, ...] | None = ()
    error: str | None = None


def local_main_divergence_report(
    repo_root: Path, *, ref: str = "main", against: str = "origin/main",
    paths: Sequence[str] = (),
) -> MainDivergence:
    """Advisory ``MainDivergence`` for ``ref`` versus origin/main; never refuses.

    The comparison remains against ``origin/main``. A behind ``ref`` can mean
    the selected checked-out commit does not contain newer origin commits; an
    ahead ``ref`` can include the default HEAD release input. Neither is an
    error (KI-238): the caller reports both by source mode, naming the ahead
    files when they touch a released project's paths.

    The report is fail-open in every dimension, because nothing about it can
    make a release unsafe now that it does not gate one: an uncomparable ref
    yields ``error``, an unanswerable path question yields ``touched=None``.
    """
    try:
        ahead, behind = local_main_divergence(repo_root, ref=ref, against=against)
    except (RefusedBeforeChange, RuntimeError) as exc:
        # RuntimeError too: a ref that does not resolve must inform, never abort.
        return MainDivergence(error=str(exc))
    touched = ahead_paths(repo_root, ref=ref, against=against, paths=paths)
    return MainDivergence(
        ahead=ahead, behind=behind,
        touched=None if touched is None else tuple(touched),
    )


_SCOPE_INVALID_RE = re.compile(r"[^a-z0-9-]+")


def _sanitize_scope(scope: str | None) -> str:
    """Normalise a target (or the unscoped ``all``) into a branch/path-safe
    token (KI-16): lowercase, ``[a-z0-9-]`` only, collapsed, never empty. A
    project name is already constrained by config validation, but this feeds
    directly into a branch name and a worktree directory and must not assume
    that holds -- an unscoped run, an empty string, or an unexpected character
    must all still produce a safe, non-empty token."""
    if not scope:
        return "all"
    cleaned = _SCOPE_INVALID_RE.sub("-", scope.strip().lower()).strip("-")
    return cleaned or "all"


# Transaction branch prefixes. The FLAT ``cmru-<purpose>-`` scheme is what this
# code now creates (KI-16, aligned to ciu's ``<prefix>-<YYYYMMDD_HHMMSS>-<feat>``
# naming): the branch string and its worktree directory basename are then one and
# the same, with no nested ref path. The OLD nested ``cmru/<purpose>/`` scheme is
# still recognised for discovery/resume/cleanup so retained worktrees created
# before this change stay just as removable -- a transaction created under either
# scheme must remain identifiable as the release/build it is.
_FLAT_RELEASE_PREFIX = "cmru-release-"
_FLAT_BUILD_PREFIX = "cmru-build-"
_NESTED_RELEASE_PREFIX = "cmru/release/"
_NESTED_BUILD_PREFIX = "cmru/build/"
_MAX_FS_COMPONENT_BYTES = 255
_LONGEST_SCOPE_SIDECAR_SUFFIX = ".promotion-failure.json"


def _is_release_branch(branch: str) -> bool:
    """True for a release transaction branch under EITHER naming scheme."""
    return branch.startswith(_FLAT_RELEASE_PREFIX) or branch.startswith(_NESTED_RELEASE_PREFIX)


def _is_build_branch(branch: str) -> bool:
    """True for a build transaction branch under EITHER naming scheme."""
    return branch.startswith(_FLAT_BUILD_PREFIX) or branch.startswith(_NESTED_BUILD_PREFIX)


def _is_transaction_branch(branch: str) -> bool:
    return _is_release_branch(branch) or _is_build_branch(branch)


def workspace_purpose(branch: str) -> str:
    """The transaction purpose ("release" or "build") ``branch`` belongs to,
    under EITHER naming scheme (KI-21). A flat ``cmru-<purpose>-...`` branch
    has no ``/`` at all -- callers must use this instead of index-splitting
    the branch string, which crashes on exactly that shape. This is a display
    helper, not a validity check: an unrecognized legacy nested
    ``cmru/<kind>/<token>`` branch still has a middle segment worth showing
    (preserving the old ``split("/", 2)[1]`` behavior for exactly that
    shape); an unrecognized flat branch has no separator to extract from and
    falls back to the raw branch name."""
    if _is_release_branch(branch):
        return "release"
    if _is_build_branch(branch):
        return "build"
    parts = branch.split("/", 2)
    return parts[1] if len(parts) >= 2 else branch


def _new_transaction_branch(
    purpose: str,
    scope: str | None,
    *,
    identity: str,
    suffix: int = 1,
) -> str:
    """Return a readable transaction branch without a second UUID identity.

    Flat single-token name -- no nested ref path -- so the branch string IS the
    worktree directory basename (see :func:`_worktree_dirname`). The ``_``
    between date and time matches ciu's ``<prefix>-<YYYYMMDD_HHMMSS>-<feature>``
    scheme and keeps the date/time boundary visually distinct from the ``-``
    field separators. An oversized project list is replaced by a count and
    digest, while the full list remains in the release scope sidecar (KI-240).
    UTC timestamp for chronological sort and a numeric suffix for the rare
    same-second/same-scope allocation collision. The shared
    allocator's six-character path identity is the ownership identity and is
    persisted in its record; CMRU does not invent a second UUID namespace.
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix_text = "" if suffix == 1 else f"-{suffix}"
    head = f"cmru-{purpose}-{timestamp}-"
    tail = f"-{identity}{suffix_text}"
    # The branch is also a worktree basename. Its prefix-free token names
    # sidecar files; that filename can be longer than the branch itself.
    sidecar_overhead = f"{timestamp}--{identity}{suffix_text}{_LONGEST_SCOPE_SIDECAR_SUFFIX}"
    scope_limit = min(
        _MAX_FS_COMPONENT_BYTES - len((head + tail).encode("ascii")),
        _MAX_FS_COMPONENT_BYTES - len(sidecar_overhead.encode("ascii")),
    )
    scope_token = _sanitize_scope(scope)
    if len(scope_token.encode("ascii")) > scope_limit:
        raw_scope = scope or ""
        scope_token = (
            f"{len(raw_scope.split(','))}-projects-"
            f"{hashlib.sha256(raw_scope.encode('utf-8')).hexdigest()[:12]}"
        )
    if len(scope_token.encode("ascii")) > scope_limit:
        raise ValueError("transaction identity leaves no room for a safe scope token")
    return f"{head}{scope_token}{tail}"


def _discard_failed_workspace(context: object, shared: Any) -> None:
    """Best-effort removal of a workspace whose post-allocation step failed."""
    try:
        with without_publisher_tokens():
            shared.remove_workspace(context, force=True)
    except _DOMAIN_ERRORS:
        # Best-effort cleanup: the failure raised by the caller is the error
        # worth reporting, not a failed removal of its worktree.
        pass


def _worktree_dirname(branch: str) -> str:
    """The worktree directory basename for ``branch`` (KI-16).

    For a flat ``cmru-<purpose>-...`` branch this is the identity: branch string
    and directory basename are exactly equal -- true 1:1 naming, nothing to
    reconstruct in either direction. A legacy nested ``cmru/<purpose>/...``
    branch (never created here any more) still maps its ``/`` to ``-`` so an
    older retained worktree's on-disk basename remains derivable.
    """
    return branch.replace("/", "-")


def create_workspace(
    repo_root: Path, *, base: str | None = None, purpose: str = "release", scope: str | None = None,
    source_git_root: Path | None = None, git_auth: GitHubGitAuth | None = None,
    require_remote_branch_absent: bool = False,
    feature_source: bool = False,
    source_mode: str | None = None,
    upstream_ref: str | None = None,
) -> ReleaseWorkspace:
    """Create a worktree at one already-fetched authoritative remote commit.

    ``purpose`` is intentionally visible in the branch/path. A successful
    default-mode release is ephemeral; a successful feature-source release is
    retained as a PR branch, while a normal build is retained for inspection
    and must never be mistaken for a failed, resumable release attempt.
    ``scope`` is the target value when the run is scoped, else ``None`` (recorded
    as ``all``) -- see :func:`_new_transaction_branch`. When ``upstream_ref`` is
    given, the snapshot branch is set to track that source ref (the source
    branch's configured upstream ref for a HEAD build) before the workspace is
    returned for project steps.

    Discovery, resume, and cleanup recognise a transaction branch through
    :func:`_is_release_branch` / :func:`_is_build_branch`, which accept BOTH the
    flat ``cmru-<purpose>-`` names created here and the legacy nested
    ``cmru/<purpose>/`` names -- so retained worktrees from either the current
    scheme or the OLD ``cmru/<purpose>/<12-hex>`` one remain equally
    discoverable, resumable, and removable.
    """
    if purpose not in {"release", "build"}:
        raise ValueError(f"unknown CMRU workspace purpose: {purpose}")
    if feature_source and (purpose != "release" or not require_remote_branch_absent):
        raise ValueError(
            "feature-source workspaces require release purpose and an absent-origin-branch preflight"
        )
    if source_mode is None:
        source_mode = "worktree" if feature_source else "origin-main"
    if source_mode not in (*BUILD_SOURCE_MODES, "worktree"):
        raise ValueError(f"unknown CMRU source mode: {source_mode}")
    if feature_source != (source_mode == "worktree"):
        raise ValueError("feature-source workspaces require source_mode='worktree'")
    source_root = (source_git_root or repo_root).resolve()
    if base is None:
        base = fetch_origin_main(source_root, git_auth=git_auth)
    shared = _shared_worktree()
    parent = source_root / ".worktrees"
    _mkdir_below(source_root, parent, "create transaction worktree directory")
    # The visible allocation identity is derived before the final branch/path
    # is named. This avoids the impossible self-reference of hashing a path
    # whose basename contains the hash itself; the durable shared record stores
    # this explicit canonical seed path, so ownership admission and resume use
    # the same identity input.
    seed_branch = _new_transaction_branch(
        purpose, scope, identity=_shared_worktree().workspace_id_for_path(parent / "allocation-seed")
    )
    visible_identity = _shared_worktree().workspace_id_for_path(parent / seed_branch)
    branch = _new_transaction_branch(purpose, scope, identity=visible_identity)
    path = parent / _worktree_dirname(branch)
    if require_remote_branch_absent:
        assert_origin_branch_absent(source_root, branch, git_auth=git_auth)
    # Uniqueness is admitted by the shared family allocator and its path-derived
    # record identity, so there is nothing to mkdtemp+rmdir for. Explicitly
    # refuse an existing path rather than
    # trusting `git worktree add` to: git only fails closed on a NON-EMPTY
    # existing directory -- it silently ADOPTS an empty pre-existing one,
    # which would not be "this ONE transaction exclusively owns the name it
    # created" if that ever happened (an allocation collision or stale leftover).
    if path.exists():
        raise RefusedBeforeChange(
            f"worktree path already exists: {path}; refusing to reuse an occupied transaction name"
        )
    try:
        with without_publisher_tokens():
            context = shared.create_workspace(
                source_root,
                # The workspace allocator must operate on the selected Git
                # family, never on an orchestration directory above it.
                path,
                branch=branch,
                base=base,
                purpose=f"cmru-{purpose}",
                labels={
                    "cmru.purpose": purpose,
                    "cmru.scope": _sanitize_scope(scope),
                    "cmru.source_mode": source_mode,
                },
                metadata={"transaction_scope": _sanitize_scope(scope)},
                identity_path=parent / seed_branch,
            )
        # The neutral allocator deliberately admits a checkout with no
        # files so CIU can write its adapter record before its own reset.
        # CMRU has no such staged allocation phase: its child must see the
        # committed project documents before it starts, so materialize the
        # exact requested snapshot before returning the workspace.
        checkout = run_local_git(
            path, "reset", "--hard", base,
            text=True,
            capture_output=True,
            check=False,
        )
        if checkout.returncode:
            _discard_failed_workspace(context, shared)
            raise RuntimeError(
                f"git reset --hard {base} failed ({checkout.returncode}): "
                f"{(checkout.stderr or checkout.stdout).strip()}"
            )
        if upstream_ref is not None:
            upstream = run_local_git(
                path, "branch", f"--set-upstream-to={upstream_ref}", branch,
                text=True,
                capture_output=True,
                check=False,
            )
            if upstream.returncode:
                _discard_failed_workspace(context, shared)
                raise RuntimeError(
                    f"git branch --set-upstream-to={upstream_ref} {branch} failed "
                    f"({upstream.returncode}): "
                    f"{(upstream.stderr or upstream.stdout).strip()}"
                )
        return ReleaseWorkspace(
            repo_root=source_root, path=path, branch=branch, base=base, context=context,
        )
    except shared.WorkspaceError as exc:
        raise RuntimeError(str(exc)) from exc


def resume_workspace(
    repo_root: Path, path: Path, *, git_auth: GitHubGitAuth | None = None,
) -> ReleaseWorkspace:
    """Validate and reopen a retained release worktree (flat ``cmru-release-*``
    or legacy nested ``cmru/release/*``)."""
    path = path.resolve()
    if not path.is_dir():
        raise UsageRefusal(f"release worktree does not exist: {path}")
    shared = _shared_worktree()
    try:
        path_top, path_common, _path_branch, _path_head = shared.discover_git_context(path)
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(f"{path} is not a worktree: {exc}") from exc
    try:
        expected_common = _common_git_dir(repo_root)
    except RuntimeError:
        expected_common = None
    if expected_common is not None and path_common != expected_common:
        raise UsageRefusal(f"{path} is not a worktree of {repo_root}")
    # New transactions resume directly from their CMRU record. Legacy
    # candidates, including a removal-bridge record, must revalidate progress
    # and refresh origin/main before returning or completing adoption.
    try:
        _top, common, _branch, _head = shared.discover_git_context(path)
        record = _shared_workspace_record(shared, common, path)
        if record is not None:
            _require_cmru_record_purpose(record, "release", path)
            context = shared.ensure_workspace(record)
            if not _is_release_branch(context.branch):
                raise UsageRefusal(
                    f"{path} is not a retained cmru release branch (got {context.branch!r})"
                )
            if record.purpose == "cmru-legacy":
                metadata = getattr(record, "metadata", None)
                if not isinstance(metadata, Mapping):
                    raise UnsafeRecord(
                        f"{path} has invalid legacy CMRU workspace metadata; refusing resume"
                    )
                scope = metadata.get(_LEGACY_RESUME_METADATA_KEY)
                if scope not in (None, _LEGACY_RESUME_METADATA_VALUE):
                    raise UnsafeRecord(
                        f"{path} has an unrecognized legacy CMRU transaction scope; "
                        "refusing resume"
                    )
                _top, _common, retained_branch, retained_head = shared.discover_git_context(path)
                _validate_legacy_release_progress(
                    repo_root, path, retained_branch, retained_head,
                )
                run_remote_git(
                    path, "fetch", "--prune", "origin", "main",
                    auth=git_auth, check=True,
                )
                if scope is None:
                    metadata = dict(metadata)
                    metadata[_LEGACY_RESUME_METADATA_KEY] = _LEGACY_RESUME_METADATA_VALUE
                    context = shared.ensure_workspace(record, metadata=metadata)
            return ReleaseWorkspace(
                repo_root=repo_root.resolve(),
                path=path,
                branch=context.branch,
                base=context.base_commit,
                context=context,
            )
    except subprocess.CalledProcessError:
        raise
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(str(exc)) from exc
    branch = _git(path, "branch", "--show-current")
    if not _is_release_branch(branch):
        raise UsageRefusal(f"{path} is not a retained cmru release branch (got {branch!r})")
    if expected_common is None:
        raise RuntimeError(
            f"cannot validate legacy release worktree {path}: source Git family is unknown"
        )
    head = _git(path, "rev-parse", "HEAD")
    _validate_legacy_release_progress(repo_root, path, branch, head)
    try:
        source_top, source_common, _source_branch, _source_head = shared.discover_git_context(
            repo_root
        )
        if (
            source_common != path_common
            or Path(source_top).resolve() != repo_root.resolve()
            or Path(path_top).resolve() != path
        ):
            raise RuntimeError("legacy release worktree and source root do not share the exact Git family")
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(f"cannot adopt validated legacy release worktree {path}: {exc}") from exc
    run_remote_git(
        path_top, "fetch", "--prune", "origin", "main", auth=git_auth, check=True,
    )
    try:
        context = shared.adopt_workspace(
            source_top,
            path,
            purpose="cmru-legacy",
            labels={"cmru.purpose": "release"},
            metadata={_LEGACY_RESUME_METADATA_KEY: _LEGACY_RESUME_METADATA_VALUE},
            identity_path=path,
        )
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(f"cannot adopt validated legacy release worktree {path}: {exc}") from exc
    return ReleaseWorkspace(
        repo_root=repo_root.resolve(), path=path, branch=branch,
        base=context.base_commit, context=context,
    )


def assert_resume_workspace_committed(path: Path) -> None:
    """Refuse to resume while operator fixes are still outside the candidate commit.

    The resumed prepare and gate run against this exact branch tip. Requiring a
    clean worktree prevents a successful tag/promotion from silently omitting
    an uncommitted correction that the operator expected to ship.
    """
    changes = _git(path, "status", "--porcelain=v1", "--untracked-files=normal")
    if changes:
        raise RefusedBeforeChange(
            "retained release worktree has uncommitted changes. Commit the fixes on "
            "that release branch, then rerun `cmru release --resume`; the resumed "
            "prepare and required gate will run against and ship that commit."
        )


def remove_workspace(workspace: ReleaseWorkspace) -> None:
    """Remove a successful ephemeral worktree and its private branch."""
    # The aggregate release gate owns attached `cmru-gate-*` snapshots as
    # sidecars of its candidate worktree. Remove them through the shared
    # workspace lifecycle before Git removes their source checkout.
    if (workspace.path / ".git").exists():
        from cmru.gate_snapshot import remove_gate_snapshots_for_source

        remove_gate_snapshots_for_source(workspace.path)
    if workspace.context is not None:
        try:
            with without_publisher_tokens():
                _shared_worktree().remove_workspace(workspace.context)
            return
        except _DOMAIN_ERRORS as exc:
            raise RuntimeError(str(exc)) from exc
    try:
        with without_publisher_tokens():
            _shared_worktree().remove_unrecorded_workspace(
                workspace.repo_root,
                workspace.path,
                expected_branch=workspace.branch,
                purpose="cmru-legacy",
                force=True,
            )
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(str(exc)) from exc


def _release_token(workspace: ReleaseWorkspace) -> str:
    """The ``<timestamp>_<scope>`` token that names this transaction's
    sidecar state files, stripped of its scheme prefix so the token is stable
    and prefix-free under both naming schemes: a flat ``cmru-<purpose>-<token>``
    branch drops the ``cmru-release-``/``cmru-build-`` head; a legacy nested
    ``cmru/<purpose>/<token>`` branch takes its last path segment."""
    branch = workspace.branch
    for prefix in (_FLAT_RELEASE_PREFIX, _FLAT_BUILD_PREFIX):
        if branch.startswith(prefix):
            return branch[len(prefix):]
    return branch.rsplit("/", 1)[-1]


def _scope_dir(repo_root: Path) -> Path:
    return _common_git_dir(repo_root) / "cmru-release-scopes"


def _ensure_scope_dir(repo_root: Path) -> Path:
    """Create the transaction metadata directory beneath Git's existing common dir."""
    common_dir = _common_git_dir(repo_root)
    scope_dir = common_dir / "cmru-release-scopes"
    _mkdir_below(common_dir, scope_dir, "create release scope directory")
    return scope_dir


def write_release_scope(repo_root: Path, workspace: ReleaseWorkspace, project_names: Sequence[str]) -> None:
    """Record which projects a release attempt targets, in the shared common git
    dir (never inside the worktree — S-REL.4a's undeclared-write guard must never
    see it). The first-class ``cmru abandon`` command reports this exact scope.

    A resumed attempt plans only the projects still changed, so an earlier
    project that already completed is absent from ``project_names``. Its
    recorded result must stay inside the scope: dropping it would make the next
    resume refuse the result as foreign and make ``abandon`` read a complete
    feature publication as a partial one."""
    scope_dir = _ensure_scope_dir(repo_root)
    completed = read_release_results(repo_root, workspace)
    (scope_dir / f"{_release_token(workspace)}.json").write_text(
        json.dumps(sorted(set(project_names) | set(completed))), encoding="utf-8",
    )


def write_release_source(
    repo_root: Path, workspace: ReleaseWorkspace, *, branch: str, commit: str,
) -> None:
    """Bind a feature-source transaction to the exact caller branch and commit."""
    if not _valid_local_branch_name(branch, repo_root) or branch in ("main", "HEAD"):
        raise RuntimeError("feature-source release metadata has an invalid source branch")
    if not COMMIT_ID_RE.fullmatch(commit) or commit != workspace.base:
        raise RuntimeError("feature-source release metadata does not match the transaction base")
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.source.json"
    payload = {
        "schema_version": 1,
        "mode": "worktree",
        "source_ref": f"refs/heads/{branch}",
        "source_commit": commit,
    }
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(f"release source record already exists: {path}") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def read_release_source(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str] | None:
    """Return validated feature-source provenance, or None for head/origin-main releases.

    The record's ``source_commit`` is compared with the transaction's RECORDED
    base (the shared workspace record's ``base_commit``). ``workspace.base`` is
    that same commit for a workspace created or resumed here, but a workspace
    listed by :func:`list_cmru_workspaces` carries the worktree's current HEAD
    there, which moves past the base with the first prepare commit; comparing
    against it made every failed feature-source candidate "malformed" (KI-86).
    """
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.source.json"
    recorded_base = getattr(workspace.context, "base_commit", None)
    namespace = getattr(workspace.context, "namespace", None)
    labels = getattr(namespace, "labels", None)
    if labels is not None and not isinstance(labels, Mapping):
        raise RuntimeError("CMRU workspace source-mode labels are malformed")
    source_mode = labels.get("cmru.source_mode") if isinstance(labels, Mapping) else None
    if source_mode not in (None, *BUILD_SOURCE_MODES, "worktree"):
        raise RuntimeError("CMRU workspace has an unknown release source mode")
    if source_mode in BUILD_SOURCE_MODES and path.exists():
        raise RuntimeError(
            "release source record exists for a workspace whose source mode is not worktree"
        )
    try:
        info = path.lstat()
    except FileNotFoundError:
        if source_mode == "worktree":
            raise RuntimeError(
                "feature-source transaction identity record is missing; refusing to treat it "
                "as a default origin/main release"
            )
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release source record {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release source record is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release source record {path}: {exc}") from exc
    if (
        not isinstance(raw, dict)
        or set(raw) != {"schema_version", "mode", "source_ref", "source_commit"}
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != 1
        or raw.get("mode") != "worktree"
        or not isinstance(raw.get("source_ref"), str)
        or not raw["source_ref"].startswith("refs/heads/")
        or not _valid_local_branch_name(
            raw["source_ref"].removeprefix("refs/heads/"), workspace.repo_root,
        )
        or raw["source_ref"] in ("refs/heads/main", "refs/heads/HEAD")
        or not isinstance(raw.get("source_commit"), str)
        or not COMMIT_ID_RE.fullmatch(raw["source_commit"])
        or raw["source_commit"] != (recorded_base or workspace.base)
    ):
        raise RuntimeError(f"release source record is malformed or does not match {workspace.branch}")
    return {key: str(value) for key, value in raw.items() if key != "schema_version"}


def read_release_source_mode(
    repo_root: Path, workspace: ReleaseWorkspace,
    *, feature_source: bool | None = None,
) -> str:
    """Return the source mode selected when this release transaction was created.

    New transactions record ``head``, ``origin-main``, or ``worktree`` in the
    workspace labels. A retained transaction created before this field existed
    has no mode label; those transactions really did release ``origin/main``, so
    absence means ``origin-main`` and a resume must keep that mode.
    """
    namespace = getattr(workspace.context, "namespace", None)
    labels = getattr(namespace, "labels", None)
    if labels is not None and not isinstance(labels, Mapping):
        raise RuntimeError("CMRU workspace source-mode labels are malformed")
    recorded = labels.get("cmru.source_mode") if isinstance(labels, Mapping) else None
    if recorded is None:
        # Transactions retained before the mode label existed all released
        # origin/main. Feature-source transactions already recorded a
        # cmru.source_mode=worktree label when that mode was introduced.
        recorded = "origin-main"
    if recorded not in (*BUILD_SOURCE_MODES, "worktree"):
        raise RuntimeError("CMRU workspace has an unknown release source mode")
    if feature_source is None:
        feature_source = read_release_source(repo_root, workspace) is not None
    if (recorded == "worktree") != feature_source:
        raise RuntimeError("CMRU workspace source mode disagrees with its feature-source record")
    return recorded


_RELEASE_VERSION_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+-]*")


def write_release_version_plan(
    repo_root: Path, workspace: ReleaseWorkspace, versions: Mapping[str, str | None],
) -> None:
    """Record the resolved per-project version plan before any release side effect (D-001).

    ``versions`` maps each project of the attempt to the exact version CMRU will
    tag, or ``None`` where CMRU does not derive one (an external-version or
    no-tag project). The record is bound to this transaction's branch and base
    commit and is created exactly once: a retry reuses it, never rewrites it.
    """
    if not versions or any(
        not isinstance(name, str) or not name
        or (version is not None and not _RELEASE_VERSION_RE.fullmatch(version))
        for name, version in versions.items()
    ):
        raise RuntimeError("release version plan is empty or names an invalid version")
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.version-plan.json"
    payload = {
        "schema_version": 1,
        "transaction": workspace.branch,
        "base": workspace.base,
        "versions": dict(sorted(versions.items())),
    }
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(f"release version plan already exists: {path}") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def read_release_version_plan(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str | None] | None:
    """Return the validated recorded version plan, or None when none was recorded.

    ``None`` means only "no record exists" (a new transaction before planning,
    or one created before D-001). A record that is unreadable, malformed, or
    bound to another transaction branch or base is an error, never a default.
    """
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.version-plan.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release version plan {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release version plan is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release version plan {path}: {exc}") from exc
    versions = raw.get("versions") if isinstance(raw, dict) else None
    if (
        not isinstance(raw, dict)
        or set(raw) != {"schema_version", "transaction", "base", "versions"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or raw["transaction"] != workspace.branch
        or raw["base"] != workspace.base
        or not isinstance(versions, dict)
        or not versions
        or any(
            not name
            or (version is not None and (
                not isinstance(version, str) or not _RELEASE_VERSION_RE.fullmatch(version)
            ))
            for name, version in versions.items()
        )
    ):
        raise RuntimeError(
            f"release version plan is malformed or does not match {workspace.branch}: {path}"
        )
    return dict(versions)


def write_release_gates(
    repo_root: Path, workspace: ReleaseWorkspace, skip_reason: str | None,
) -> None:
    """Record, once, whether this transaction skips its run-tests gate (CMRU-SKIP-01).

    ``skip_reason`` is the operator's single-line ``--skip-gates`` reason, or
    ``None`` for an ordinary gated release. Recording the gated case too makes
    "no record" mean only "created before this feature". The record is bound to
    this transaction's branch and base and is never rewritten: a resume uses it
    and can neither add nor remove a skip.
    """
    if skip_reason is not None and (not skip_reason.strip() or "\n" in skip_reason):
        raise RuntimeError("release gates record needs a non-empty single-line reason")
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.gates.json"
    payload = {
        "schema_version": 1,
        "transaction": workspace.branch,
        "base": workspace.base,
        "gates": {"skipped": skip_reason is not None, "reason": skip_reason},
    }
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(f"release gates record already exists: {path}") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def read_release_gates(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, object] | None:
    """Return the validated ``{"skipped": bool, "reason": str | None}`` record.

    ``None`` means only "no record exists". A record that is unreadable,
    malformed, or bound to another transaction is an error, never a default.
    """
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.gates.json"
    return _read_gates_file(path, branch=workspace.branch, base=workspace.base)


def _read_gates_file(
    path: Path, *, branch: str | None, base: str | None,
) -> dict[str, object] | None:
    """Parse one gates sidecar; ``branch``/``base`` ``None`` accept the record's own binding."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release gates record {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release gates record is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release gates record {path}: {exc}") from exc
    gates = raw.get("gates") if isinstance(raw, dict) else None
    reason = gates.get("reason") if isinstance(gates, dict) else None
    if (
        not isinstance(raw, dict)
        or set(raw) != {"schema_version", "transaction", "base", "gates"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or not isinstance(raw["transaction"], str)
        or not isinstance(raw["base"], str)
        or (branch is not None and raw["transaction"] != branch)
        or (base is not None and raw["base"] != base)
        or not isinstance(gates, dict)
        or set(gates) != {"skipped", "reason"}
        or type(gates["skipped"]) is not bool
        or gates["skipped"] != (reason is not None)
        or (reason is not None and (not isinstance(reason, str) or not reason.strip()))
    ):
        raise RuntimeError(
            f"release gates record is malformed or does not match its transaction: {path}"
        )
    return {"skipped": gates["skipped"], "reason": reason}


def find_release_gates_for_tag(
    repo_root: Path, tag: str, tag_oid: str, *, warn: Callable[[str], None] = lambda _m: None,
) -> dict[str, object] | None:
    """The gates fact of the retained transaction that created exactly this tag object.

    ``tag_oid`` is the tag REF's own object id (``git rev-parse refs/tags/<tag>``,
    unpeeled: the annotated tag object CMRU creates), which is what a
    transaction's tag-attempt record stores. Binding on the object rather than
    the commit means a reused tag name, even at the same commit, never matches
    another transaction's record.

    Only a record that could bind to this tag counts. A file that cannot be
    parsed, or is not a record at all, cannot name this tag: it is skipped with
    ``warn``. A record that names this tag with anything but an object id is
    malformed and an error. ``None`` means no retained transaction names this
    tag object, or the one that does has no gates record (older than
    CMRU-SKIP-01): the fact is then UNDETERMINED, never assumed gated. Two
    transactions with different facts, or an unreadable matching gates record,
    is an error.
    """
    scope_dir = _scope_dir(repo_root)
    facts: list[dict[str, object]] = []
    for attempts in sorted(scope_dir.glob("*.tag-attempts.json")):
        try:
            raw = json.loads(
                attempts.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object,
            )
        except (OSError, UnicodeError, ValueError) as exc:
            warn(f"skipping unreadable tag attempt record {attempts}: {exc}")
            continue
        if not isinstance(raw, dict):
            warn(f"skipping tag attempt record {attempts}: not a record")
            continue
        if f"refs/tags/{tag}" not in raw:
            continue
        recorded = raw[f"refs/tags/{tag}"]
        if not isinstance(recorded, str) or not COMMIT_ID_RE.fullmatch(recorded):
            raise RuntimeError(f"release tag attempt record {attempts} is malformed for {tag}")
        if recorded != tag_oid:
            continue
        token = attempts.name[: -len(".tag-attempts.json")]
        fact = _read_gates_file(scope_dir / f"{token}.gates.json", branch=None, base=None)
        if fact is not None:
            facts.append(fact)
    if not facts:
        return None
    if any(fact != facts[0] for fact in facts):
        raise RuntimeError(
            f"retained transactions disagree on whether {tag} was released without gates"
        )
    return facts[0]


def _valid_local_branch_name(branch: str, repo_root: Path) -> bool:
    if not branch or branch.startswith("-"):
        return False
    result = run_local_git(
        repo_root, "check-ref-format", f"refs/heads/{branch}",
        capture_output=True, text=True, check=False,
    )
    return result.returncode == 0


def write_release_tag_snapshot(
    repo_root: Path, workspace: ReleaseWorkspace, tag_refs: Mapping[str, str],
) -> None:
    """Record origin's exact tag refs before this release attempt can create any.

    The snapshot is a separate shared-Git sidecar so old project-scope records
    remain readable. A resume must preserve the original snapshot rather than
    replacing it with the post-failure remote state.
    """
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.tags.json"
    for ref, oid in tag_refs.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
        ):
            raise RuntimeError("origin tag snapshot contains a malformed ref record")
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(f"release tag snapshot already exists: {path}") from exc
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(sorted(tag_refs.items())), indent=2) + "\n")


def read_release_tag_snapshot(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str] | None:
    """Return the immutable pre-attempt remote tag set, or None for legacy workspaces."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.tags.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release tag snapshot {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release tag snapshot is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release tag snapshot {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"release tag snapshot is malformed: {path}")
    snapshot: dict[str, str] = {}
    for ref, oid in raw.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
        ):
            raise RuntimeError(f"release tag snapshot is malformed: {path}")
        snapshot[ref] = oid
    return snapshot


def list_local_tag_refs(repo_root: Path) -> dict[str, str]:
    """Return local tag refs and their exact object IDs without folding errors into absence."""
    result = run_local_git(
        repo_root, "for-each-ref", "--format=%(refname)%09%(objectname)", "refs/tags/",
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"cannot inspect local release tags ({result.returncode}): {detail}")
    refs: dict[str, str] = {}
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if (
            len(fields) != 2
            or not _valid_ls_remote_ref(fields[0], "refs/tags/")
            or not COMMIT_ID_RE.fullmatch(fields[1])
        ):
            raise RuntimeError(f"local tag listing returned a malformed ref record: {line!r}")
        ref, oid = fields
        if ref in refs:
            raise RuntimeError(f"local tag listing returned a duplicate ref record: {ref}")
        refs[ref] = oid
    return refs


def write_release_tag_attempts(
    repo_root: Path,
    workspace: ReleaseWorkspace,
    tag_refs: Mapping[str, str],
) -> None:
    """Record exact local release tags before CMRU attempts to push them."""
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.tag-attempts.json"
    incoming: dict[str, str] = {}
    for ref, oid in tag_refs.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
        ):
            raise RuntimeError("local release tag attempt contains a malformed ref record")
        incoming[ref] = oid
    try:
        existing = read_release_tag_attempts(repo_root, workspace) or {}
    except RuntimeError:
        raise
    absence_proofs: dict[str, str] | None = None
    for ref, oid in incoming.items():
        previous = existing.get(ref)
        if previous is not None and previous != oid:
            if absence_proofs is None:
                absence_proofs = read_confirmed_absent_release_tag_attempts(
                    repo_root, workspace,
                )
            if absence_proofs.get(ref) != previous:
                raise RuntimeError(
                    f"release tag {ref} changed after a prior push attempt without "
                    "an exact origin-absence confirmation"
                )
        existing[ref] = oid
    # Clear proofs before replacing their matching attempt OIDs. If the later
    # attempts-file write fails, the candidate remains fail-closed: its older
    # proof cannot accidentally authorize the newly generated local tag.
    clear_release_tag_absence(repo_root, workspace, incoming)
    _mkdir_below(path.parent.parent, path.parent, "create release tag attempt directory")
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(12)}")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(sorted(existing.items())), indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_release_tag_attempts(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str] | None:
    """Return exact local tags attempted by CMRU, or None for older transactions."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.tag-attempts.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release tag attempt record {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release tag attempt record is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release tag attempt record {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"release tag attempt record is malformed: {path}")
    attempts: dict[str, str] = {}
    for ref, oid in raw.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
        ):
            raise RuntimeError(f"release tag attempt record is malformed: {path}")
        attempts[ref] = oid
    return attempts


def write_confirmed_absent_release_tag_attempts(
    repo_root: Path,
    workspace: ReleaseWorkspace,
    tag_refs: Mapping[str, str],
) -> None:
    """Record exact tag attempts CMRU confirmed absent remotely and removed locally."""
    attempts = read_release_tag_attempts(repo_root, workspace) or {}
    local_tags = list_local_tag_refs(repo_root)
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.tag-absent.json"
    existing = read_confirmed_absent_release_tag_attempts(repo_root, workspace)
    incoming: dict[str, str] = {}
    for ref, oid in tag_refs.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
        ):
            raise RuntimeError("confirmed absent release tag record contains a malformed ref")
        if attempts.get(ref) != oid:
            raise RuntimeError(
                f"confirmed absent release tag {ref} does not match its recorded push attempt"
            )
        if ref in local_tags:
            raise RuntimeError(
                f"confirmed absent release tag {ref} still exists in the local repository"
            )
        incoming[ref] = oid
    existing.update(incoming)
    _mkdir_below(path.parent.parent, path.parent, "create absent release tag record directory")
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(12)}")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(sorted(existing.items())), indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_confirmed_absent_release_tag_attempts(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str]:
    """Return CMRU's exact remote-absence confirmations for prior tag attempts."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.tag-absent.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise RuntimeError(f"cannot inspect release tag absence record {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"release tag absence record is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read release tag absence record {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"release tag absence record is malformed: {path}")
    proofs: dict[str, str] = {}
    attempts = read_release_tag_attempts(repo_root, workspace) or {}
    for ref, oid in raw.items():
        if (
            not isinstance(ref, str)
            or not _valid_ls_remote_ref(ref, "refs/tags/")
            or not isinstance(oid, str)
            or not COMMIT_ID_RE.fullmatch(oid)
            or attempts.get(ref) != oid
        ):
            raise RuntimeError(f"release tag absence record is malformed: {path}")
        proofs[ref] = oid
    return proofs


def clear_release_tag_absence(
    repo_root: Path, workspace: ReleaseWorkspace, tag_refs: Mapping[str, str],
) -> None:
    """Invalidate absence proofs whenever CMRU makes another attempt for those refs."""
    if not tag_refs:
        return
    existing = read_confirmed_absent_release_tag_attempts(repo_root, workspace)
    changed = False
    for ref in tag_refs:
        changed = existing.pop(ref, None) is not None or changed
    if not changed:
        return
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.tag-absent.json"
    if not existing:
        path.unlink(missing_ok=True)
        return
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(12)}")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(sorted(existing.items())), indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate object keys instead of accepting the last sidecar value."""
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON object key: {key}")
        value[key] = item
    return value


def _valid_ls_remote_ref(ref: str, namespace: str) -> bool:
    """Apply Git's ref-name restrictions to a remote advertisement row."""
    if namespace == "refs/tags/" and ref.endswith("^{}"):
        name = ref[:-3]
    else:
        name = ref
    if not name.startswith(namespace) or name == namespace:
        return False
    if (
        name.startswith("/") or name.endswith(("/", "."))
        or "//" in name or ".." in name or "@{" in name
        or "\\" in name
        or any(ord(char) <= 32 or ord(char) == 127 or char in "~^:?*[" for char in name)
    ):
        return False
    return all(
        component and not component.startswith(".")
        and not component.endswith(".lock")
        for component in name.split("/")
    )


def parse_ls_remote_refs(
    output: str, *, namespace: str, description: str,
) -> dict[str, str]:
    """Parse successful ``git ls-remote`` output without folding bad rows into absence."""
    refs: dict[str, str] = {}
    for line in output.splitlines():
        if not line:
            continue
        fields = line.split("\t")
        if len(fields) != 2:
            raise RuntimeError(f"{description} returned a malformed ref record: {line!r}")
        oid, ref = fields
        valid_ref = _valid_ls_remote_ref(ref, namespace)
        if not COMMIT_ID_RE.fullmatch(oid) or not valid_ref:
            raise RuntimeError(f"{description} returned a malformed ref record: {line!r}")
        if ref in refs:
            raise RuntimeError(f"{description} returned a duplicate ref record: {ref}")
        refs[ref] = oid
    return refs


def _origin_branch_oid(
    repo_root: Path, branch: str, *, git_auth: GitHubGitAuth | None = None,
) -> str | None:
    if not _valid_local_branch_name(branch, repo_root):
        raise UsageRefusal(f"invalid origin branch name: {branch!r}")
    ref = f"refs/heads/{branch}"
    result = run_remote_git(
        repo_root, "ls-remote", "--heads", "origin", ref,
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"cannot inspect origin branch {ref}: {detail}")
    refs = parse_ls_remote_refs(
        result.stdout, namespace="refs/heads/", description="origin branch lookup",
    )
    unexpected = set(refs) - {ref}
    if unexpected:
        raise RuntimeError(
            "origin branch lookup returned unexpected ref(s): " + ", ".join(sorted(unexpected))
        )
    return refs.get(ref)


def assert_origin_branch_absent(
    repo_root: Path, branch: str, *, git_auth: GitHubGitAuth | None = None,
) -> None:
    """Refuse a CMRU candidate allocation that would collide on origin."""
    existing = _origin_branch_oid(repo_root, branch, git_auth=git_auth)
    if existing is not None:
        raise RefusedBeforeChange(
            f"origin candidate branch refs/heads/{branch} already exists at {existing[:12]}; "
            "no transaction worktree was created. Inspect or retire that exact candidate, "
            "then start a new release."
        )


def fetch_origin_branch(
    repo_root: Path, branch: str, *, git_auth: GitHubGitAuth | None = None,
) -> str:
    """Fetch one exact origin branch and return its verified fetched commit."""
    ref = f"refs/heads/{branch}"
    advertised = _origin_branch_oid(repo_root, branch, git_auth=git_auth)
    if advertised is None:
        raise RefusedBeforeChange(
            f"origin branch {ref} does not exist; push the checked-out branch to "
            f"origin/{branch} before releasing from this worktree"
        )
    fetched = run_remote_git(
        repo_root, "fetch", "--no-tags", "origin",
        f"+{ref}:refs/remotes/origin/{branch}",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if fetched.returncode != 0:
        detail = fetched.stderr.strip() or fetched.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"could not fetch origin/{branch}: {detail}")
    tracking_ref = f"refs/remotes/origin/{branch}"
    try:
        fetched_oid = _git(repo_root, "rev-parse", "--verify", f"{tracking_ref}^{{commit}}")
    except RuntimeError as exc:
        raise RuntimeError(f"fetched origin/{branch} has no resolvable commit") from exc
    current = _origin_branch_oid(repo_root, branch, git_auth=git_auth)
    if current is None or current != fetched_oid:
        raise RefusedBeforeChange(
            f"origin/{branch} moved while CMRU fetched it; rerun after the branch settles"
        )
    return fetched_oid


def read_release_scope(repo_root: Path, workspace: ReleaseWorkspace) -> list[str] | None:
    """The recorded project scope for a retained worktree, or None if it predates
    this feature (an older retained worktree) — callers should treat None
    conservatively (not auto-abandon it)."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_release_scope_for_workspace(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> list[str] | None:
    """Read release scope using Git-family metadata, without inspecting the path.

    ``list_cmru_workspaces`` may return a literal path from another filesystem
    namespace. The scope sidecar lives under the shared Git directory, so its
    contents can be read from ``repo_root`` without statting that worktree path.
    Missing legacy metadata returns ``None``; malformed or unreadable metadata
    raises so callers cannot mistake uncertainty for absence.
    """
    if not _is_release_branch(workspace.branch):
        raise RuntimeError(
            f"{workspace.branch!r} is not a retained CMRU release branch"
        )
    metadata = _scope_dir(repo_root) / f"{_release_token(workspace)}.json"
    try:
        metadata.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect recorded release scope {metadata}: {exc}") from exc
    try:
        scope = json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read recorded release scope {metadata}: {exc}") from exc
    if (
        not isinstance(scope, list)
        or not scope
        or any(not isinstance(name, str) or not name or name.strip() != name for name in scope)
        or len(scope) != len(set(scope))
    ):
        raise RuntimeError(f"recorded release scope is malformed: {metadata}")
    return scope


def read_release_scope_for_path(path: Path) -> list[str] | None:
    """Read the exact saved scope for a retained release worktree.

    Unlike :func:`read_release_scope`, this resolves the owning Git family from
    the candidate itself. It is used before project selection during resume,
    when the project scope is the fact needed to choose that Git family.
    Missing metadata is represented by ``None`` for legacy candidates; malformed
    or unreadable metadata is an error so it can never be mistaken for absence.
    """
    path = Path(path).expanduser().resolve()
    if not path.is_dir():
        raise UsageRefusal(f"release worktree does not exist: {path}")
    shared = _shared_worktree()
    try:
        top, _common, branch, head = shared.discover_git_context(path)
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(f"{path} is not a readable Git worktree: {exc}") from exc
    top = Path(top).resolve()
    if top != path:
        raise RuntimeError(f"release resume path must name the worktree root: {path}")
    if not _is_release_branch(branch):
        raise RuntimeError(f"{path} is not a retained CMRU release branch (got {branch!r})")
    workspace = ReleaseWorkspace(repo_root=top, path=path, branch=branch, base=head)
    return read_release_scope_for_workspace(top, workspace)


def release_sidecar_paths(repo_root: Path, branch: str) -> list[Path]:
    """Every regular sidecar file in the shared scope directory that belongs to
    the transaction token of ``branch`` (``<token>.*``), sorted. Used by
    ``cmru abandon`` to find and retire sidecars whose worktree and branches are
    already gone (a candidate removed by hand or by an older cmru that did not
    know every sidecar name)."""
    if not _is_transaction_branch(branch):
        raise ValueError(f"{branch!r} is not a CMRU transaction branch")
    token = _release_token(ReleaseWorkspace(repo_root, repo_root, branch, ""))
    try:
        scope_dir = _scope_dir(repo_root)
    except RuntimeError:
        # No Git common directory means no scope directory, hence no sidecars.
        return []
    if not scope_dir.is_dir():
        return []
    return sorted(
        path for path in scope_dir.glob(f"{token}.*")
        if path.is_file() and not path.is_symlink()
    )


def forget_release_scope(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Remove this workspace's scope + progress-checkpoint marker files. Callers:
    abandon_workspace() (a discarded attempt) and a successful release (its scope
    marker is otherwise never cleaned up — see remove_workspace())."""
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.source.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.version-plan.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.gates.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.tags.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.tag-attempts.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.tag-absent.json").unlink(missing_ok=True)
    _forget_release_progress(repo_root, workspace)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.results.json").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.promotion-failure.json").unlink(
        missing_ok=True,
    )
    _untagged_publication_path(repo_root, workspace).unlink(missing_ok=True)
    _forget_plan_refused(repo_root, workspace)
    _forget_backup_pushed(repo_root, workspace)


def mark_backup_pushed(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Record that :func:`push_backup_branch` actually pushed this exact
    transaction's durability backup to origin (KI-15).

    :func:`remove_backup_branch` checks :func:`backup_was_pushed` before
    attempting any delete, instead of special-casing every caller known
    (today) not to have pushed one -- a dry run, a "nothing to release" run,
    and a refused release plan (S12.2a/S12.2b) all reach a successful exit
    without ever calling :func:`push_backup_branch`, and an unconditional
    best-effort delete on those paths is exactly what made a genuinely
    successful, side-effect-free run print `error: unable to delete '...':
    remote ref does not exist` / `error: failed to push some refs to '...'`.
    Tracking this transaction's OWN observed push state -- rather than
    enumerating which call sites are "known safe" -- also guards the opposite,
    worse failure: a push that genuinely happened must still be reliably
    recognised as pushed, or its backup branch is orphaned on origin forever.
    """
    scope_dir = _ensure_scope_dir(repo_root)
    (scope_dir / f"{_release_token(workspace)}.backup-pushed").write_text("1", encoding="utf-8")


def backup_was_pushed(repo_root: Path, workspace: ReleaseWorkspace) -> bool:
    """True if :func:`mark_backup_pushed` was called for this exact workspace."""
    return (_scope_dir(repo_root) / f"{_release_token(workspace)}.backup-pushed").exists()


def mark_backup_removed(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Record that explicit abandonment verified absence of the origin candidate ref."""
    scope_dir = _ensure_scope_dir(repo_root)
    (scope_dir / f"{_release_token(workspace)}.backup-removed").write_text("1", encoding="utf-8")


def backup_was_removed(repo_root: Path, workspace: ReleaseWorkspace) -> bool:
    """True after abandonment has verified its remote candidate-ref deletion."""
    return (_scope_dir(repo_root) / f"{_release_token(workspace)}.backup-removed").exists()


def _forget_backup_pushed(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.backup-pushed").unlink(missing_ok=True)
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.backup-removed").unlink(missing_ok=True)


def mark_plan_refused(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Record that this transaction's release-plan integrity check
    (S12.2a/S12.2b) refused before any project's cycle started. Nothing was
    gated, promoted, or tagged, so the worktree is safe to discard exactly
    like a success would be -- the parent process checks
    :func:`plan_was_refused` (its child exited non-zero, same as any other
    failure) to tell that apart from a genuine mid-release failure, which
    MUST be retained for inspection instead."""
    scope_dir = _ensure_scope_dir(repo_root)
    (scope_dir / f"{_release_token(workspace)}.plan-refused").write_text("1", encoding="utf-8")


def plan_was_refused(repo_root: Path, workspace: ReleaseWorkspace) -> bool:
    """True if :func:`mark_plan_refused` was called for this exact workspace."""
    return (_scope_dir(repo_root) / f"{_release_token(workspace)}.plan-refused").exists()


def clear_plan_refused(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Clear the child-to-parent refusal marker before another transaction attempt."""
    _forget_plan_refused(repo_root, workspace)


def _forget_plan_refused(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.plan-refused").unlink(missing_ok=True)


def write_release_result(
    repo_root: Path, workspace: ReleaseWorkspace, project: str, immutable_id: str,
) -> None:
    """Record a completed project’s immutable release coordinate for retention.

    Stored alongside the scope, outside a worktree, so the parent can safely move
    selected outputs only after the child reports whole-transaction success.
    """
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.results.json"
    try:
        current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cannot read release result record {path}") from exc
    if not isinstance(current, dict):
        raise RuntimeError(f"invalid release result record {path}")
    current[project] = immutable_id
    common_dir = path.parent.parent
    _mkdir_below(common_dir, path.parent, "create release result directory")
    path.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_release_results(repo_root: Path, workspace: ReleaseWorkspace) -> dict[str, str]:
    """Return project → immutable tag/source coordinate recorded by the child."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.results.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cannot read release result record {path}") from exc
    if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        raise RuntimeError(f"invalid release result record {path}")
    return raw


def write_release_promotion_failure(
    repo_root: Path,
    workspace: ReleaseWorkspace,
    *,
    candidate_commit: str,
    error: str,
) -> None:
    """Record that publication completed but promoting ``origin/main`` did not."""
    if not COMMIT_ID_RE.fullmatch(candidate_commit):
        raise RuntimeError("promotion failure record has an invalid candidate commit")
    path = _ensure_scope_dir(repo_root) / f"{_release_token(workspace)}.promotion-failure.json"
    payload = {
        "schema_version": 1,
        "transaction": workspace.branch,
        "base": workspace.base,
        "candidate_commit": candidate_commit,
        "error": error,
    }
    _atomic_write_durable(
        path, json.dumps(payload, indent=2, sort_keys=True) + "\n",
    )


def read_release_promotion_failure(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> dict[str, str] | None:
    """Return the validated post-publication promotion failure, if one was recorded."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.promotion-failure.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError(f"cannot inspect promotion failure record {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"promotion failure record is not a regular file: {path}")
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError(f"cannot read promotion failure record {path}: {exc}") from exc
    if (
        not isinstance(raw, dict)
        or set(raw) != {
            "schema_version", "transaction", "base", "candidate_commit", "error",
        }
        or type(raw.get("schema_version")) is not int
        or raw["schema_version"] != 1
        or raw.get("transaction") != workspace.branch
        or raw.get("base") != workspace.base
        or not isinstance(raw.get("candidate_commit"), str)
        or not COMMIT_ID_RE.fullmatch(raw["candidate_commit"])
        or not isinstance(raw.get("error"), str)
    ):
        raise RuntimeError(
            f"promotion failure record is malformed or does not match {workspace.branch}"
        )
    return {
        key: str(raw[key]) for key in ("candidate_commit", "error")
    }


def clear_release_promotion_failure(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> None:
    """Remove a stale promotion-failure record after a later resume promotes."""
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.promotion-failure.json").unlink(
        missing_ok=True,
    )


def _digest_tree(path: Path) -> list[dict[str, str]]:
    """Describe regular artifact files deterministically for retained release.json."""
    entries: list[dict[str, str]] = []
    for item in sorted(path.rglob("*")):
        if not item.is_file():
            continue
        digest = hashlib.sha256()
        with item.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        entries.append({
            "path": item.relative_to(path).as_posix(),
            "sha256": digest.hexdigest(),
            "bytes": str(item.stat().st_size),
        })
    return entries


def _safe_digest_tree(path: Path, *, exclude_root: frozenset[str] = frozenset()) -> list[dict[str, str]]:
    """Inventory regular files without following any symlink or special path."""
    if path.is_symlink() or not path.is_dir():
        raise RuntimeError(f"build output path is missing or unsafe: {path}")
    entries: list[dict[str, str]] = []
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise RuntimeError(f"build output contains a symlink: {item}")
        if item.is_dir():
            continue
        if not item.is_file():
            raise RuntimeError(f"build output contains a non-regular path: {item}")
        relative = item.relative_to(path).as_posix()
        if "/" not in relative and relative in exclude_root:
            continue
        entries.append({
            "path": relative,
            "sha256": _sha256_file(item),
            "bytes": str(item.stat().st_size),
        })
    return entries


def validate_build_output_tree(
    artifact_root: Path, project_name: str, output_id: str,
) -> dict[str, Any]:
    """Validate one retained artifact directory against its immutable build manifest.

    This shared validator is used by `cmru publish` and the built-in publisher
    adapters, so the path and digest rules have one implementation. Every way the
    record can be unsafe, incomplete or tampered with is an ``UnsafeRecord`` (a
    refusal, exit 4); a malformed ID is a ``UsageRefusal`` (exit 2).
    """
    try:
        return _validate_build_output_tree(artifact_root, project_name, output_id)
    except CmruError:
        raise
    except RuntimeError as exc:
        raise UnsafeRecord(str(exc)) from exc


def _validate_build_output_tree(
    artifact_root: Path, project_name: str, output_id: str,
) -> dict[str, Any]:
    if not is_build_output_id(output_id):
        raise UsageRefusal(f"invalid retained build output ID: {output_id!r}")
    if artifact_root.name != output_id or artifact_root.is_symlink() or not artifact_root.is_dir():
        raise RuntimeError(f"{project_name}: retained build output is missing or unsafe: {artifact_root}")
    manifest_path = artifact_root / "build.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise RuntimeError(f"{project_name}: retained build manifest is missing or unsafe: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"{project_name}: invalid retained build manifest: {manifest_path}") from exc
    base_keys = {
        "schema_version", "kind", "publication", "project", "build_id",
        "source_commit", "source_commit_date", "source_tree_changes", "logs", "artifacts",
    }
    if not isinstance(manifest, dict) or (
        # ``source_mode`` is optional so older records still validate, but
        # publication treats a record WITHOUT it like a HEAD build (an ancestor
        # check against origin/main): a dev cmru wrote HEAD builds without it.
        set(manifest) not in (base_keys, base_keys | {"source_mode"})
        or manifest.get("source_mode", "head") not in BUILD_SOURCE_MODES
        or manifest.get("schema_version") != 1
        or manifest.get("kind") != "cmru-local-build"
        or manifest.get("publication") not in {"eligible", "forbidden"}
        or manifest.get("project") != project_name
        or manifest.get("build_id") != output_id
    ):
        raise RuntimeError(
            f"{project_name}: retained build manifest does not authorize publication: {manifest_path}"
        )
    source_commit = manifest.get("source_commit")
    if (
        not isinstance(source_commit, str)
        or not re.fullmatch(r"[0-9a-f]{40}", source_commit)
        or not output_id.endswith("_" + source_commit)
    ):
        raise RuntimeError(f"{project_name}: build manifest source commit does not match {output_id}")
    raw_source_date = manifest.get("source_commit_date")
    if not isinstance(raw_source_date, str) or not raw_source_date:
        raise RuntimeError(f"{project_name}: build manifest has no source commit date")
    try:
        source_date = datetime.fromisoformat(raw_source_date)
    except ValueError as exc:
        raise RuntimeError(f"{project_name}: build manifest source commit date is invalid") from exc
    if (
        source_date.tzinfo is None
        or source_date.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        != output_id.split("_", 1)[0]
    ):
        raise RuntimeError(f"{project_name}: build manifest source date does not match {output_id}")
    if not isinstance(manifest.get("source_tree_changes"), list) or any(
        not isinstance(item, str) for item in manifest["source_tree_changes"]
    ):
        raise RuntimeError(f"{project_name}: build manifest source tree changes are invalid")
    if manifest["source_tree_changes"]:
        raise RuntimeError(
            f"{project_name}: retained build output has source tree changes; "
            "only a clean source tree can be published"
        )
    if manifest["publication"] != "eligible":
        raise RuntimeError(
            f"{project_name}: retained build manifest does not authorize publication: {manifest_path}"
        )

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise RuntimeError(f"{project_name}: build manifest has no publishable artifacts")
    expected: dict[str, tuple[str, int]] = {}
    artifact_dirs: list[Path] = []
    seen_dirs: set[str] = set()
    malformed_directory = f"{project_name}: malformed artifact directory in build manifest"
    unsafe_coordinate = f"{project_name}: unsafe file coordinate in build manifest"
    for artifact in artifacts:
        if not isinstance(artifact, dict) or set(artifact) != {"directory", "files"}:
            raise RuntimeError(f"{project_name}: malformed artifact inventory in build manifest")
        directory = artifact["directory"]
        files = artifact["files"]
        if not isinstance(directory, str):
            raise RuntimeError(malformed_directory)
        if not directory:
            raise RuntimeError(malformed_directory)
        directory_path = PurePosixPath(directory)
        if "\\" in directory:
            raise RuntimeError(malformed_directory)
        if directory_path.is_absolute():
            raise RuntimeError(malformed_directory)
        if len(directory_path.parts) != 1:
            raise RuntimeError(malformed_directory)
        if directory_path.as_posix() != directory:
            raise RuntimeError(malformed_directory)
        if directory in {".", "..", "build.json"}:
            raise RuntimeError(malformed_directory)
        if directory in seen_dirs:
            raise RuntimeError(malformed_directory)
        if not isinstance(files, list):
            raise RuntimeError(malformed_directory)
        if not files:
            raise RuntimeError(malformed_directory)
        seen_dirs.add(directory)
        artifact_dir = artifact_root / directory
        if artifact_dir.is_symlink() or not artifact_dir.is_dir():
            raise RuntimeError(f"{project_name}: declared artifact directory is missing or unsafe: {artifact_dir}")
        artifact_dirs.append(artifact_dir)
        for entry in files:
            if not isinstance(entry, dict) or set(entry) != {"path", "sha256", "bytes"}:
                raise RuntimeError(f"{project_name}: malformed file inventory in build manifest")
            relative = entry["path"]
            digest = entry["sha256"]
            byte_count = entry["bytes"]
            if not isinstance(relative, str):
                raise RuntimeError(unsafe_coordinate)
            if not relative:
                raise RuntimeError(unsafe_coordinate)
            relative_path = PurePosixPath(relative)
            if "\\" in relative:
                raise RuntimeError(unsafe_coordinate)
            if relative_path.is_absolute():
                raise RuntimeError(unsafe_coordinate)
            if not relative_path.parts:
                raise RuntimeError(unsafe_coordinate)
            if relative_path.as_posix() != relative:
                raise RuntimeError(unsafe_coordinate)
            if ".." in relative_path.parts:
                raise RuntimeError(unsafe_coordinate)
            if not isinstance(digest, str):
                raise RuntimeError(unsafe_coordinate)
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise RuntimeError(unsafe_coordinate)
            if not isinstance(byte_count, str):
                raise RuntimeError(unsafe_coordinate)
            if not byte_count.isdecimal():
                raise RuntimeError(unsafe_coordinate)
            if str(int(byte_count)) != byte_count:
                raise RuntimeError(unsafe_coordinate)
            coordinate = f"{directory}/{relative_path.as_posix()}"
            if coordinate in expected:
                raise RuntimeError(f"{project_name}: duplicate file coordinate in build manifest: {coordinate}")
            expected[coordinate] = (digest, int(byte_count))

    actual = _safe_digest_tree(artifact_root, exclude_root=frozenset({"build.json"}))
    actual_map = {
        item["path"]: (item["sha256"], int(item["bytes"]))
        for item in actual
    }
    if actual_map != expected:
        missing = sorted(set(expected) - set(actual_map))
        extra = sorted(set(actual_map) - set(expected))
        changed = sorted(
            path for path in set(actual_map) & set(expected)
            if actual_map[path] != expected[path]
        )
        raise RuntimeError(
            f"{project_name}: retained artifact bytes differ from build.json "
            f"(missing={missing}, extra={extra}, changed={changed})"
        )
    return {"manifest": manifest, "artifact_root": artifact_root, "artifact_dirs": artifact_dirs}


def validate_retained_build_output(
    project: object, project_name: str, output_id: str,
) -> dict[str, Any]:
    """Validate the complete project build record before any publisher runs.

    Any way the record is unsafe or incomplete is an ``UnsafeRecord`` (exit 4)."""
    try:
        return _validate_retained_build_output(project, project_name, output_id)
    except CmruError:
        raise
    except RuntimeError as exc:
        raise UnsafeRecord(str(exc)) from exc


def _validate_retained_build_output(
    project: object, project_name: str, output_id: str,
) -> dict[str, Any]:
    raw_root = getattr(project, "project_root", None)
    if raw_root is None:
        raise RuntimeError(f"{project_name}: cannot resolve a retained build output without project_root")
    main_project_root = Path(raw_root)
    if main_project_root.is_symlink() or not main_project_root.is_dir():
        raise RuntimeError(f"{project_name}: project root is missing or unsafe: {main_project_root}")
    main_project_root = main_project_root.resolve()
    artifact_root = main_project_root / "artifacts" / output_id
    logs_root = main_project_root / "logs" / output_id
    _assert_no_symlink_components(main_project_root, artifact_root, project_name)
    _assert_no_symlink_components(main_project_root, logs_root, project_name)
    result = validate_build_output_tree(artifact_root, project_name, output_id)
    if logs_root.is_symlink() or not logs_root.is_dir():
        raise RuntimeError(f"{project_name}: retained build logs are missing or unsafe: {logs_root}")
    recorded_logs = result["manifest"].get("logs")
    actual_logs = _safe_digest_tree(logs_root)
    if not isinstance(recorded_logs, list) or actual_logs != recorded_logs:
        raise RuntimeError(f"{project_name}: retained build logs differ from build.json: {logs_root}")
    declared = tuple(getattr(project, "artifact_dirs", ()) or ())
    expected_dirs = {Path(item).name for item in declared}
    actual_dirs = {path.name for path in result["artifact_dirs"]}
    if not declared or expected_dirs != actual_dirs:
        raise RuntimeError(
            f"{project_name}: current artifact_dirs do not match retained build output "
            f"(declared={sorted(expected_dirs)}, retained={sorted(actual_dirs)})"
        )
    return {**result, "logs_root": logs_root}


_BUILD_OUTPUT_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z_[0-9a-f]{40}$")


def is_build_output_id(value: str) -> bool:
    """Return whether a value is the exact public ID format emitted by build."""
    if not isinstance(value, str) or _BUILD_OUTPUT_ID_RE.fullmatch(value) is None:
        return False
    try:
        datetime.strptime(value.split("_", 1)[0], "%Y%m%dT%H%M%SZ")
    except ValueError:
        return False
    return True


def _require_build_output_id(output_id: str) -> None:
    if not is_build_output_id(output_id):
        raise UsageRefusal(
            "--delete-build-output must be the exact <commit-date>_<40-hex-commit> "
            "coordinate printed by cmru build"
        )


def build_output_id(workspace: ReleaseWorkspace) -> tuple[str, str, str]:
    """Return the immutable local-output coordinate for the built source tree.

    The coordinate is deliberately source-derived rather than wall-clock-derived:
    rebuilding an unchanged commit addresses the same local evidence record and
    therefore refuses to overwrite it.  ``cmru cleanup --delete-build-output``
    is the explicit way to discard that record before another build of the same
    source snapshot.
    """
    source_commit = _git(workspace.path, "rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise RuntimeError(f"invalid build source commit: {source_commit!r}")
    raw_epoch = _git(workspace.path, "show", "-s", "--format=%ct", "HEAD")
    if not raw_epoch.isdecimal():
        raise RuntimeError(f"invalid build source commit timestamp: {raw_epoch!r}")
    source_date = _git(workspace.path, "show", "-s", "--format=%cI", "HEAD")
    output_id = (
        datetime.fromtimestamp(int(raw_epoch), timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + f"_{source_commit}"
    )
    return output_id, source_commit, source_date


def _project_roots_for_retention(
    repo_root: Path, workspace: ReleaseWorkspace, project: object, name: str,
) -> tuple[Path, Path]:
    """Resolve one project in the caller checkout and its transaction copy."""
    project_root = getattr(project, "project_root", None)
    if project_root is None:
        raise RuntimeError(f"{name}: cannot retain outputs without project_root")
    main_project_root = Path(project_root).resolve()
    try:
        relative = main_project_root.relative_to(workspace.repo_root.resolve())
    except ValueError as exc:
        raise RuntimeError(
            f"{name}: project_root is outside selected Git workspace "
            f"{workspace.repo_root}: {main_project_root}"
        ) from exc
    return main_project_root, workspace.path / relative


def _declared_evidence_path(name: str, raw_path: object) -> Path:
    """Validate one runtime evidence declaration and return its safe path."""
    if not isinstance(raw_path, str) or not raw_path:
        raise RuntimeError(f"{name}: evidence_paths must contain non-empty strings")
    relative = Path(raw_path)
    if relative.is_absolute() or ".." in relative.parts or relative == Path("."):
        raise RuntimeError(
            f"{name}: evidence path must be project-relative and may not contain '..' or '.'"
        )
    return relative


def _assert_no_symlink_components(
    root: Path, path: Path, name: str, *, subject: str = "evidence",
) -> None:
    """Refuse a path that reaches its source or destination through a symlink."""
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"{name}: {subject} path escaped its project root: {path}") from exc
    if root.is_symlink():
        raise RuntimeError(f"{name}: {subject} project root is a symlink: {root}")
    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise RuntimeError(f"{name}: {subject} path is or crosses a symlink: {current}")


def _resolve_release_drain_root(repo_root: Path, drain_root: Path | str) -> Path:
    """Resolve an explicit, existing durable root outside the caller worktree."""
    raw = Path(drain_root).expanduser()
    if not raw.is_absolute():
        raw = Path.cwd() / raw
    current = Path(raw.anchor)
    for part in raw.parts[1:]:
        current /= part
        if current.is_symlink():
            message = f"release drain root path is or crosses a symlink: {current}"
            raise RefusedBeforeChange(message)
    try:
        resolved = raw.resolve(strict=True)
    except FileNotFoundError as exc:
        raise RefusedBeforeChange(
            f"release drain root is absent: {raw}; create the durable directory first"
        ) from exc
    except OSError as exc:
        raise RefusedBeforeChange(
            f"cannot inspect release drain root {raw}: {exc}"
        ) from exc
    if not resolved.is_dir():
        message = f"release drain root is not a directory: {resolved}"
        raise RefusedBeforeChange(message)
    caller = repo_root.expanduser().resolve()
    if resolved == caller or caller in resolved.parents:
        message = (
            "release drain root must be outside the caller worktree so removing that "
            f"worktree cannot delete retained evidence: caller={caller}, drain={resolved}"
        )
        raise RefusedBeforeChange(message)
    return resolved


def _require_release_drain_root_outside_transaction(
    drain_destination: Path, transaction_root: Path,
) -> None:
    """Refuse a drain root inside the transaction worktree removed on success."""
    transaction_root = transaction_root.resolve()
    if (
        drain_destination == transaction_root
        or transaction_root in drain_destination.parents
    ):
        message = (
            "release drain root must be outside the internal release transaction "
            f"worktree, which is removed after success: transaction={transaction_root}, "
            f"drain={drain_destination}"
        )
        raise RefusedBeforeChange(message)


def _retained_coordinate_id(name: str, immutable_id: object) -> str:
    """Return one safe directory component for an immutable release result."""
    if not isinstance(immutable_id, str) or not immutable_id:
        raise RuntimeError(f"{name}: release result has no immutable ID")
    coordinate = Path(immutable_id)
    if coordinate.name != immutable_id or coordinate.is_absolute() or immutable_id in {".", ".."}:
        raise RuntimeError(
            f"{name}: release result is not a safe immutable coordinate: {immutable_id!r}"
        )
    return immutable_id


def _require_drain_coordinate(root: Path, path: Path, name: str) -> None:
    """Refuse a drain coordinate that crosses a symlink or escapes its root."""
    try:
        _assert_no_symlink_components(root, path, name, subject="drain destination")
    except RuntimeError as exc:
        raise RefusedBeforeChange(str(exc)) from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _evidence_hashes(path: Path, coordinate: Path, name: str) -> list[dict[str, str]]:
    """Validate a retained evidence path and return hashes relative to its record."""
    if path.is_symlink():
        raise RuntimeError(f"{name}: declared evidence path is a symlink: {path}")
    if path.is_file():
        return [{
            "path": coordinate.as_posix(),
            "sha256": _sha256_file(path),
            "bytes": str(path.stat().st_size),
        }]
    if not path.is_dir():
        raise RuntimeError(f"{name}: declared evidence path is missing or not a file/directory: {path}")

    entries: list[dict[str, str]] = []
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise RuntimeError(f"{name}: declared evidence contains a symlink: {item}")
        if item.is_dir():
            continue
        if not item.is_file():
            raise RuntimeError(f"{name}: declared evidence contains a non-regular path: {item}")
        entries.append({
            "path": (coordinate / item.relative_to(path)).as_posix(),
            "sha256": _sha256_file(item),
            "bytes": str(item.stat().st_size),
        })
    return entries


def retain_successful_build_outputs(
    repo_root: Path,
    workspace: ReleaseWorkspace,
    projects: Mapping[str, object],
    project_names: Sequence[str],
    *,
    source_mode: str,
) -> list[Path]:
    """Copy a successful non-release build's evidence into the caller checkout.

    A normal ``cmru build`` is useful precisely because its artifacts can be
    consumed locally.  After a successful child build this function copies the
    declared artifact directories and project-local logs into immutable,
    commit-addressed records, then lets the caller remove the isolated worktree.
    A record can feed explicit artifact-only publication only when the recorded
    source tree is clean and its complete digest inventory revalidates; it is
    not a source release candidate. The manifest records tracked and untracked
    source changes left by ``prepare`` or later build steps.

    Every destination is first staged and validated.  Existing coordinates are a
    hard error; overwriting an earlier build would make its provenance mutable.
    Sources remain in the worktree until all copying succeeds, so a retention
    error leaves the worktree intact for diagnosis.
    """
    output_id, source_commit, source_date = build_output_id(workspace)
    retained: list[Path] = []
    retention_root = workspace.repo_root.resolve()
    source_changes = _git(
        workspace.path, "status", "--porcelain=v1", "--untracked-files=all",
    ).splitlines()

    for name in project_names:
        project = projects.get(name)
        if project is None:
            raise RuntimeError(f"build result names unknown project: {name}")
        artifact_dirs = tuple(getattr(project, "artifact_dirs", ()) or ())
        if not artifact_dirs:
            raise RuntimeError(
                f"{name}: cmru build requires project.release.artifact_dirs so it can retain "
                "the successful local output"
            )
        main_project_root, child_project_root = _project_roots_for_retention(
            repo_root, workspace, project, name,
        )
        source_logs = child_project_root / "logs"
        if not source_logs.is_dir() or source_logs.is_symlink():
            raise RuntimeError(f"{name}: build logs are missing or unsafe: {source_logs}")

        source_artifacts: list[tuple[str, Path]] = []
        for raw_dir in artifact_dirs:
            source = child_project_root / raw_dir
            if not source.is_dir() or source.is_symlink():
                raise RuntimeError(f"{name}: declared artifact directory is missing or unsafe: {source}")
            source_artifacts.append((raw_dir, source))

        target_logs = main_project_root / "logs" / output_id
        target_artifacts = main_project_root / "artifacts" / output_id
        if target_logs.exists() or target_artifacts.exists():
            raise RuntimeError(
                f"{name}: build output {output_id} already exists; inspect it or remove it with "
                f"cmru cleanup {name} --delete-build-output {output_id} --yes"
            )

        _mkdir_below(
            retention_root, main_project_root, "create retained build project directory",
        )
        stage = Path(tempfile.mkdtemp(prefix=".cmru-build-retain-", dir=main_project_root))
        staged_logs = stage / "logs"
        staged_artifacts = stage / "artifacts"
        moved_logs = False
        try:
            _require_real_directory_root(retention_root, "copy retained build logs")
            shutil.copytree(source_logs, staged_logs, symlinks=True)
            _mkdir_below(stage, staged_artifacts, "create staged build artifacts directory")
            copied_artifacts: list[dict[str, object]] = []
            for raw_dir, source in source_artifacts:
                target = staged_artifacts / Path(raw_dir).name
                if target.exists():
                    raise RuntimeError(f"{name}: artifact directory name collision: {target.name}")
                _require_real_directory_root(retention_root, "copy retained build artifacts")
                shutil.copytree(source, target, symlinks=True)
                files = _safe_digest_tree(target)
                if not files:
                    raise RuntimeError(f"{name}: declared artifact directory is empty: {source}")
                copied_artifacts.append({"directory": target.name, "files": files})

            manifest = {
                "schema_version": 1,
                "kind": "cmru-local-build",
                "publication": "eligible" if not source_changes else "forbidden",
                "project": name,
                "build_id": output_id,
                "source_commit": source_commit,
                "source_commit_date": source_date,
                "source_mode": source_mode,
                "source_tree_changes": source_changes,
                "logs": _safe_digest_tree(staged_logs),
                "artifacts": copied_artifacts,
            }
            (staged_artifacts / "build.json").write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8",
            )

            # Recheck immediately before the irreversible rename; another shell
            # must not turn an immutable output record into an overwrite.
            if target_logs.exists() or target_artifacts.exists():
                raise RuntimeError(f"{name}: build output destination appeared during retention: {output_id}")
            _mkdir_below(retention_root, target_logs.parent, "create retained build logs directory")
            _mkdir_below(retention_root, target_artifacts.parent, "create retained build artifacts directory")
            staged_logs.replace(target_logs)
            moved_logs = True
            try:
                staged_artifacts.replace(target_artifacts)
            except Exception:  # re-raises below after restoring the first rename
                # The sources are still safe in the retained worktree.  Restore
                # the first rename so the caller checkout remains all-or-nothing.
                target_logs.replace(staged_logs)
                moved_logs = False
                raise
            retained.extend((target_logs, target_artifacts))
        finally:
            if moved_logs:
                # A later unexpected exception must not leave a partial record.
                if target_logs.exists() and not target_artifacts.exists():
                    target_logs.replace(staged_logs)
                    retained[:] = [
                        path for path in retained
                        if path not in {target_logs, target_artifacts}
                    ]
                    shutil.rmtree(stage, ignore_errors=True)
                    raise RuntimeError(
                        f"{name}: retained artifact destination disappeared during retention"
                    )
            shutil.rmtree(stage, ignore_errors=True)
    return retained


@dataclass(frozen=True)
class RetainedBuildOutputIdentity:
    """Filesystem identity captured by a cleanup preview for one build output."""

    project_name: str
    output_id: str
    artifact_root: Path
    artifact_root_stat: tuple[int, int, int, int, int, int]
    artifact_tree_stat: tuple[tuple[str, tuple[int, int, int, int, int, int]], ...]
    manifest_stat: tuple[int, int, int, int, int, int]
    manifest_sha256: str
    logs_root: Path
    logs_root_stat: tuple[int, int, int, int, int, int]
    logs_tree_stat: tuple[tuple[str, tuple[int, int, int, int, int, int]], ...]


def _filesystem_stat_identity(info: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (
        info.st_dev, info.st_ino, info.st_mode, info.st_size,
        info.st_mtime_ns, info.st_ctime_ns,
    )


def _directory_open_flags() -> int:
    required = ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")
    if any(not hasattr(os, name) for name in required):
        raise RuntimeError("safe descriptor-relative build-output cleanup is unavailable")
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _open_directory_path_nofollow(path: Path) -> int:
    """Open an absolute directory one component at a time without following symlinks."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"cannot safely open non-canonical directory path: {path}")
    flags = _directory_open_flags()
    current_fd = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, flags, dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
        return current_fd
    except BaseException:  # fd cleanup only; always re-raised (incl. KeyboardInterrupt)
        os.close(current_fd)
        raise


@contextmanager
def _retained_build_output_parent_fds(
    repo_root: Path, project: object, project_name: str, output_id: str,
) -> Iterator[tuple[Path, int, int]]:
    """Hold no-follow descriptors for the project and both cleanup parents."""
    _require_build_output_id(output_id)
    main_project_root, _child_project_root = _project_roots_for_retention(
        repo_root,
        ReleaseWorkspace(repo_root=repo_root, path=repo_root, branch="", base=""),
        project,
        project_name,
    )
    artifact_root = main_project_root / "artifacts" / output_id
    logs_root = main_project_root / "logs" / output_id
    _assert_no_symlink_components(
        main_project_root, artifact_root, project_name, subject="retained build output",
    )
    _assert_no_symlink_components(
        main_project_root, logs_root, project_name, subject="retained build output",
    )
    root_fd = artifact_parent_fd = logs_parent_fd = None
    try:
        root_fd = _open_directory_path_nofollow(main_project_root)
        flags = _directory_open_flags()
        artifact_parent_fd = os.open("artifacts", flags, dir_fd=root_fd)
        logs_parent_fd = os.open("logs", flags, dir_fd=root_fd)
    except OSError as exc:
        for descriptor in (logs_parent_fd, artifact_parent_fd, root_fd):
            if descriptor is not None:
                os.close(descriptor)
        if exc.errno == errno.ELOOP:
            raise UnsafeRecord(
                f"{project_name}: retained build output path is or crosses a symlink"
            ) from exc
        raise UnsafeRecord(
            f"{project_name}: retained build record is incomplete or unsafe for {output_id}; "
            "remove it manually after inspection"
        ) from exc
    except BaseException:  # fd cleanup only; always re-raised (incl. KeyboardInterrupt)
        for descriptor in (logs_parent_fd, artifact_parent_fd, root_fd):
            if descriptor is not None:
                os.close(descriptor)
        raise
    assert artifact_parent_fd is not None and logs_parent_fd is not None
    assert root_fd is not None
    try:
        yield main_project_root, artifact_parent_fd, logs_parent_fd
    finally:
        os.close(logs_parent_fd)
        os.close(artifact_parent_fd)
        os.close(root_fd)


def _filesystem_tree_identity_fd(
    root_fd: int,
) -> tuple[tuple[str, tuple[int, int, int, int, int, int]], ...]:
    """Snapshot a tree through directory descriptors without following symlinks."""
    entries: list[tuple[str, tuple[int, int, int, int, int, int]]] = []
    pending: list[tuple[str, tuple[int, int, int, int, int, int]]] = [
        ("", _filesystem_stat_identity(os.fstat(root_fd))),
    ]
    flags = _directory_open_flags()
    while pending:
        prefix, expected_identity = pending.pop()
        parent_fd = os.dup(root_fd)
        try:
            if prefix:
                for part in Path(prefix).parts:
                    child_fd = os.open(part, flags, dir_fd=parent_fd)
                    os.close(parent_fd)
                    parent_fd = child_fd
            if _filesystem_stat_identity(os.fstat(parent_fd)) != expected_identity:
                raise RuntimeError("retained build output changed during inspection")
            for name in os.listdir(parent_fd):
                info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                relative = f"{prefix}/{name}" if prefix else name
                identity = _filesystem_stat_identity(info)
                entries.append((relative, identity))
                if stat.S_ISDIR(info.st_mode):
                    pending.append((relative, identity))
        finally:
            os.close(parent_fd)
    return tuple(sorted(entries))


def _read_regular_file_at(
    parent_fd: int, name: str, project_name: str, path: Path,
) -> tuple[bytes, tuple[int, int, int, int, int, int]]:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(name, flags, dir_fd=parent_fd)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise UnsafeRecord(
                f"{project_name}: retained build record is incomplete or unsafe: {path}"
            )
        chunks = []
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        after = os.fstat(descriptor)
        if _filesystem_stat_identity(before) != _filesystem_stat_identity(after):
            raise RuntimeError(f"{project_name}: retained build manifest changed during inspection")
        return b"".join(chunks), _filesystem_stat_identity(after)
    finally:
        os.close(descriptor)


def _retained_build_output_cleanup_facts(
    project_name: str,
    output_id: str,
    main_project_root: Path,
    artifact_parent_fd: int,
    logs_parent_fd: int,
) -> tuple[list[Path], RetainedBuildOutputIdentity]:
    _require_build_output_id(output_id)
    artifact_root = main_project_root / "artifacts" / output_id
    logs_root = main_project_root / "logs" / output_id
    artifact_fd = logs_fd = None
    open_flags = _directory_open_flags()
    try:
        artifact_fd = os.open(output_id, open_flags, dir_fd=artifact_parent_fd)
        logs_fd = os.open(output_id, open_flags, dir_fd=logs_parent_fd)
    except OSError as exc:
        for descriptor in (logs_fd, artifact_fd):
            if descriptor is not None:
                os.close(descriptor)
        if exc.errno == errno.ELOOP:
            raise UnsafeRecord(
                f"{project_name}: retained build output path is or crosses a symlink"
            ) from exc
        raise UnsafeRecord(
            f"{project_name}: retained build record is incomplete or unsafe for {output_id}; "
            "remove it manually after inspection"
        ) from exc
    except BaseException:  # fd cleanup only; always re-raised (incl. KeyboardInterrupt)
        for descriptor in (logs_fd, artifact_fd):
            if descriptor is not None:
                os.close(descriptor)
        raise
    assert artifact_fd is not None and logs_fd is not None
    try:
        identity = _retained_build_output_identity_from_fds(
            project_name, output_id, main_project_root, artifact_fd, logs_fd,
        )
        return [logs_root, artifact_root], identity
    finally:
        os.close(logs_fd)
        os.close(artifact_fd)


def _retained_build_output_identity_from_fds(
    project_name: str,
    output_id: str,
    main_project_root: Path,
    artifact_fd: int,
    logs_fd: int,
) -> RetainedBuildOutputIdentity:
    _require_build_output_id(output_id)
    artifact_root = main_project_root / "artifacts" / output_id
    logs_root = main_project_root / "logs" / output_id
    manifest_path = artifact_root / "build.json"
    try:
        manifest_bytes, manifest_stat = _read_regular_file_at(
            artifact_fd, "build.json", project_name, manifest_path,
        )
    except OSError as exc:
        raise UnsafeRecord(
            f"{project_name}: retained build record is incomplete or unsafe for {output_id}; "
            "remove it manually after inspection"
        ) from exc
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise RuntimeError(
            f"{project_name}: invalid retained build manifest: {manifest_path}"
        ) from exc
    if not isinstance(manifest, dict) or (
        manifest.get("schema_version") != 1
        or manifest.get("kind") != "cmru-local-build"
        or manifest.get("publication") not in {"forbidden", "eligible"}
        or manifest.get("project") != project_name
        or manifest.get("build_id") != output_id
    ):
        raise RuntimeError(
            f"{project_name}: retained build manifest does not authorize cleanup: {manifest_path}"
        )

    artifact_root_stat = _filesystem_stat_identity(os.fstat(artifact_fd))
    logs_root_stat = _filesystem_stat_identity(os.fstat(logs_fd))
    artifact_tree_stat = _filesystem_tree_identity_fd(artifact_fd)
    logs_tree_stat = _filesystem_tree_identity_fd(logs_fd)
    if (
        _filesystem_stat_identity(os.fstat(artifact_fd)) != artifact_root_stat
        or _filesystem_stat_identity(os.fstat(logs_fd)) != logs_root_stat
    ):
        raise RuntimeError("retained build output changed during inspection")
    return RetainedBuildOutputIdentity(
        project_name=project_name,
        output_id=output_id,
        artifact_root=artifact_root,
        artifact_root_stat=artifact_root_stat,
        artifact_tree_stat=artifact_tree_stat,
        manifest_stat=manifest_stat,
        manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        logs_root=logs_root,
        logs_root_stat=logs_root_stat,
        logs_tree_stat=logs_tree_stat,
    )


def retained_build_output_identity(
    repo_root: Path, project: object, project_name: str, output_id: str,
) -> RetainedBuildOutputIdentity:
    """Validate and capture the exact local record selected for cleanup."""
    with _retained_build_output_parent_fds(
        repo_root, project, project_name, output_id,
    ) as (main_project_root, artifact_parent_fd, logs_parent_fd):
        return _retained_build_output_cleanup_facts(
            project_name, output_id, main_project_root,
            artifact_parent_fd, logs_parent_fd,
        )[1]


def _create_private_cleanup_stage(parent_fd: int, output_id: str) -> tuple[str, int]:
    flags = _directory_open_flags()
    for _attempt in range(8):
        stage_name = f".cmru-cleanup-{output_id}-{secrets.token_hex(12)}"
        try:
            os.mkdir(stage_name, mode=0o700, dir_fd=parent_fd)
        except FileExistsError:
            continue
        try:
            return stage_name, os.open(stage_name, flags, dir_fd=parent_fd)
        except BaseException:  # stage-dir cleanup only; always re-raised
            os.rmdir(stage_name, dir_fd=parent_fd)
            raise
    raise RuntimeError("could not allocate a private build-output cleanup directory")


def _restore_cleanup_stage_record(
    parent_fd: int, stage_fd: int, output_id: str,
) -> bool:
    """Restore a staged record only when its original name remains vacant."""
    try:
        os.stat("record", dir_fd=stage_fd, follow_symlinks=False)
    except FileNotFoundError:
        return True
    try:
        os.stat(output_id, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return _rename_noreplace_at(
            "record", stage_fd, output_id, parent_fd,
        )
    return False


def _rename_noreplace_at(
    source: str, source_fd: int, destination: str, destination_fd: int,
) -> bool:
    """Use Linux renameat2(RENAME_NOREPLACE); refuse a racy fallback."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
    except (AttributeError, OSError):
        return False
    renameat2.argtypes = [
        ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint,
    ]
    renameat2.restype = ctypes.c_int
    rename_noreplace = 1  # RENAME_NOREPLACE from <linux/fs.h>.
    result = renameat2(
        source_fd, os.fsencode(source), destination_fd, os.fsencode(destination),
        rename_noreplace,
    )
    if result == 0:
        return True
    error_number = ctypes.get_errno()
    if error_number in {errno.EEXIST, errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP}:
        return False
    raise OSError(error_number, os.strerror(error_number), destination)


def _staged_cleanup_identity_matches(
    expected: RetainedBuildOutputIdentity,
    staged: RetainedBuildOutputIdentity,
) -> bool:
    """Compare a moved record while allowing rename to update root timestamps."""
    # Moving a directory into its private staging folder may update the root's
    # timestamps. The pre-move identity was already checked; this comparison
    # still binds the inode and every entry to that same reviewed record.
    return (
        expected.project_name == staged.project_name
        and expected.output_id == staged.output_id
        and expected.artifact_root == staged.artifact_root
        and expected.artifact_root_stat[:4] == staged.artifact_root_stat[:4]
        and expected.artifact_tree_stat == staged.artifact_tree_stat
        and expected.manifest_stat == staged.manifest_stat
        and expected.manifest_sha256 == staged.manifest_sha256
        and expected.logs_root == staged.logs_root
        and expected.logs_root_stat[:4] == staged.logs_root_stat[:4]
        and expected.logs_tree_stat == staged.logs_tree_stat
    )


def delete_retained_build_output(
    repo_root: Path,
    project: object,
    project_name: str,
    output_id: str,
    *,
    dry_run: bool,
    expected_identity: RetainedBuildOutputIdentity | None = None,
) -> list[Path]:
    """Delete one verified local build record, never a glob or age range."""
    with _retained_build_output_parent_fds(
        repo_root, project, project_name, output_id,
    ) as (main_project_root, artifact_parent_fd, logs_parent_fd):
        targets, current_identity = _retained_build_output_cleanup_facts(
            project_name, output_id, main_project_root,
            artifact_parent_fd, logs_parent_fd,
        )
        if expected_identity is not None and current_identity != expected_identity:
            raise RuntimeError(
                f"{project_name}: retained build record changed after cleanup preview for "
                f"{output_id}; inspect it and retry"
            )
        if dry_run:
            return targets
        if not shutil.rmtree.avoids_symlink_attacks:
            raise RuntimeError("safe descriptor-relative build-output cleanup is unavailable")

        # Move both entries under private, descriptor-pinned names. Recheck the
        # moved records before deleting so a last-moment replacement at the
        # public ID cannot be mistaken for the previewed output.
        stages: list[tuple[int, str, int]] = []
        moved: list[tuple[int, str, int]] = []
        try:
            logs_stage_name, logs_stage_fd = _create_private_cleanup_stage(
                logs_parent_fd, output_id,
            )
            stages.append((logs_parent_fd, logs_stage_name, logs_stage_fd))
            artifacts_stage_name, artifacts_stage_fd = _create_private_cleanup_stage(
                artifact_parent_fd, output_id,
            )
            stages.append((artifact_parent_fd, artifacts_stage_name, artifacts_stage_fd))

            os.rename(
                output_id, "record",
                src_dir_fd=logs_parent_fd, dst_dir_fd=logs_stage_fd,
            )
            moved.append((logs_parent_fd, logs_stage_name, logs_stage_fd))
            os.rename(
                output_id, "record",
                src_dir_fd=artifact_parent_fd, dst_dir_fd=artifacts_stage_fd,
            )
            moved.append((artifact_parent_fd, artifacts_stage_name, artifacts_stage_fd))

            open_flags = _directory_open_flags()
            staged_artifact_fd = os.open("record", open_flags, dir_fd=artifacts_stage_fd)
            try:
                staged_logs_fd = os.open("record", open_flags, dir_fd=logs_stage_fd)
                try:
                    staged_identity = _retained_build_output_identity_from_fds(
                        project_name, output_id, main_project_root,
                        staged_artifact_fd, staged_logs_fd,
                    )
                finally:
                    os.close(staged_logs_fd)
            finally:
                os.close(staged_artifact_fd)
            if not _staged_cleanup_identity_matches(current_identity, staged_identity):
                raise RuntimeError(
                    f"{project_name}: retained build record changed during cleanup for "
                    f"{output_id}; inspect it and retry"
                )

            # These names are private to directories created with mode 0700,
            # and the validated parent descriptors remain open until deletion.
            shutil.rmtree("record", dir_fd=logs_stage_fd)
            shutil.rmtree("record", dir_fd=artifacts_stage_fd)
            for parent_fd, stage_name, _stage_fd in stages:
                os.rmdir(stage_name, dir_fd=parent_fd)
            return targets
        except BaseException as exc:  # restores staged records, then always re-raises
            restore_failures: list[Path] = []
            for parent_fd, stage_name, stage_fd in reversed(moved):
                try:
                    restored = _restore_cleanup_stage_record(
                        parent_fd, stage_fd, output_id,
                    )
                except OSError:
                    restored = False
                if not restored:
                    restore_failures.append(
                        main_project_root / (
                            "logs" if parent_fd == logs_parent_fd else "artifacts"
                        ) / stage_name / "record"
                    )
            if restore_failures:
                raise RuntimeError(
                    f"{project_name}: cleanup stopped and retained records need inspection at "
                    + ", ".join(map(str, restore_failures))
                ) from exc
            for parent_fd, stage_name, _stage_fd in stages:
                try:
                    os.rmdir(stage_name, dir_fd=parent_fd)
                except FileNotFoundError:
                    pass
            raise
        finally:
            for _parent_fd, _stage_name, stage_fd in reversed(stages):
                os.close(stage_fd)


def discard_build_workspace(
    repo_root: Path,
    path: Path,
    *,
    dry_run: bool,
    expected_workspace: ReleaseWorkspace | None = None,
) -> ReleaseWorkspace:
    """Discard one inspected failed build worktree (flat ``cmru-build-*`` or
    legacy nested ``cmru/build/*``) by exact path."""
    path = path.resolve()
    expected_parent = (repo_root / ".worktrees").resolve()
    if path.parent != expected_parent:
        raise UsageRefusal(f"{path} is outside this repository's managed .worktrees directory")
    if not path.is_dir() or _common_git_dir(path) != _common_git_dir(repo_root):
        raise UsageRefusal(f"{path} is not a worktree of {repo_root}")
    branch = _git(path, "branch", "--show-current")
    if not _is_build_branch(branch):
        raise UsageRefusal(f"{path} is not a retained cmru build worktree (got {branch!r})")
    context = None
    shared = _shared_worktree()
    try:
        _top, common, _branch, _head = shared.discover_git_context(path)
        record = _shared_workspace_record(shared, common, path)
        if record is not None:
            _require_cmru_record_purpose(record, "build", path)
            context = shared.ensure_workspace(record)
    except _DOMAIN_ERRORS as exc:
        raise RuntimeError(str(exc)) from exc
    workspace = ReleaseWorkspace(
        repo_root=repo_root,
        path=path,
        branch=branch,
        base=_git(path, "rev-parse", "HEAD"),
        context=context,
    )
    if expected_workspace is not None:
        same_git_identity = (
            workspace.path.resolve() == expected_workspace.path.resolve()
            and workspace.branch == expected_workspace.branch
            and workspace.base == expected_workspace.base
        )
        if expected_workspace.context is None:
            same_recorded_identity = workspace.context is None
        else:
            same_recorded_identity = (
                workspace.context is not None
                and workspace.workspace_id == expected_workspace.workspace_id
            )
        if not same_git_identity or not same_recorded_identity:
            raise RuntimeError(
                "retained build worktree identity changed after cleanup preview; "
                "inspect it and request a new preview"
            )
    if not dry_run:
        remove_workspace(workspace)
    return workspace


RELEASE_EVIDENCE_DEGRADED_EXIT_CODE = 6
RELEASE_EVIDENCE_DEGRADED_OUTCOME = "SUCCEEDED-WITH-DEGRADED-EVIDENCE"


class ReleaseEvidenceRetentionDegraded(CmruError):
    """The release succeeded, but one or more declared evidence paths were absent."""

    default_exit_code = RELEASE_EVIDENCE_DEGRADED_EXIT_CODE
    outcome = RELEASE_EVIDENCE_DEGRADED_OUTCOME

    def __init__(
        self,
        *,
        retained: Sequence[Path],
        missing_paths: Sequence[str],
    ) -> None:
        self.retained = tuple(retained)
        self.missing_paths = tuple(missing_paths)
        missing_detail = "\n".join(f"  - {path}" for path in self.missing_paths)
        retained_detail = "\n".join(f"  - {path}" for path in self.retained)
        message = (
            "Release published and promoted successfully, but evidence retention is "
            f"incomplete ({self.outcome}).\n"
            f"Missing declared evidence paths:\n{missing_detail}\n"
            f"Retained available outputs:\n{retained_detail}\n"
            "The retained set is incomplete. The release tag and promoted content are "
            "unaffected; inspect the missing declarations before relying on retention "
            "as complete release evidence."
        )
        super().__init__(message)


def retain_success_outputs(
    repo_root: Path,
    workspace: ReleaseWorkspace,
    projects: dict[str, object],
    results: dict[str, str],
    *,
    retain_logs: bool,
    retain_artifacts: bool,
    retain_evidence: bool = True,
    drain_root: Path | str | None = None,
    drain_root_resolved: bool = False,
) -> list[Path]:
    """Move selected completed-release evidence out before deleting the worktree.

    Destinations are project-local and immutable by coordinate.  Existing targets
    are an error: overwriting a retained record would turn provenance into a
    mutable cache.  Artifact retention is best-effort per project: a project that
    declares no ``project.release.artifact_dirs`` simply has nothing to retain and
    is skipped without error (retention is now the release default, applied across
    every orchestrated project, not all of which build a local artifact). A
    project that DOES declare ``artifact_dirs`` and then fails to produce one is a
    real build defect and still raises. Declared gate evidence lives under a
    separate ``evidence`` coordinate and has its own integrity manifest; it is
    never treated as a publishable artifact. A missing declared evidence path
    does not discard the other evidence, logs, or artifacts: all available
    outputs are retained, the evidence manifest records the missing declarations,
    and the whole release ends with :class:`ReleaseEvidenceRetentionDegraded`.

    ``drain_root`` is an explicit durable destination outside the caller worktree.
    When supplied, the same project-relative coordinates move there instead of
    into the caller checkout. The root must already exist; destination
    coordinates may not cross symlinks or overwrite an existing immutable
    record. Root validation happens before any output move; each project's
    destination is validated before that project's first move. The caller keeps
    the internal transaction for inspection on refusal.

    ``drain_root_resolved`` is for the release launcher, which resolves and
    validates the root once in preflight and passes that exact path here. Direct
    callers leave it false so their supplied root is validated at entry.
    """
    retained: list[Path] = []
    missing_evidence: list[str] = []
    if drain_root is None:
        drain_destination = None
    elif drain_root_resolved:
        drain_destination = Path(drain_root)
        if not drain_destination.is_absolute():
            raise RuntimeError("a preflight-resolved release drain root must be absolute")
    else:
        drain_destination = _resolve_release_drain_root(workspace.repo_root, drain_root)
    transaction_root = workspace.path.resolve()
    if drain_destination is not None:
        _require_release_drain_root_outside_transaction(
            drain_destination, transaction_root,
        )
    retention_root = drain_destination or workspace.repo_root.resolve()
    for name, raw_immutable_id in results.items():
        project = projects.get(name)
        if project is None:
            raise RuntimeError(f"release result names unknown project: {name}")
        immutable_id = _retained_coordinate_id(name, raw_immutable_id)
        project_root = getattr(project, "project_root", None)
        if project_root is None:
            raise RuntimeError(f"{name}: cannot retain outputs without project_root")
        project_root = Path(project_root).resolve()
        try:
            relative = project_root.relative_to(workspace.repo_root.resolve())
        except ValueError as exc:
            raise RuntimeError(
                f"{name}: project_root is outside the selected Git workspace "
                f"{workspace.repo_root}: {project_root}"
            ) from exc
        destination_project_root = (
            retention_root / relative
            if drain_destination is not None
            else project_root
        )
        child_root = workspace.path / relative
        source_logs = child_root / "logs"
        target_logs = destination_project_root / "logs" / "cmru-release" / immutable_id
        if drain_destination is not None:
            _require_drain_coordinate(drain_destination, target_logs, name)
        if retain_logs and source_logs.exists() and target_logs.exists():
            error = (
                RefusedBeforeChange
                if drain_destination is not None
                else RuntimeError
            )
            raise error(f"{name}: retained log destination already exists: {target_logs}")

        artifact_dirs: tuple[str, ...] = ()
        target_root = destination_project_root / "artifacts" / immutable_id
        if drain_destination is not None:
            _require_drain_coordinate(drain_destination, target_root, name)
        artifact_sources: list[tuple[str, Path, Path]] = []
        if retain_artifacts:
            artifact_dirs = tuple(getattr(project, "artifact_dirs", ()) or ())
        # Retention is the release default now, applied uniformly across every
        # orchestrated project -- a project that declares no artifact_dirs has
        # nothing to retain and is silently skipped, not an error (unlike a
        # declared directory that fails to actually appear, below).
        attempt_artifacts = retain_artifacts and bool(artifact_dirs)
        if attempt_artifacts:
            if target_root.exists():
                error = (
                    RefusedBeforeChange
                    if drain_destination is not None
                    else RuntimeError
                )
                raise error(f"{name}: retained artifact destination already exists: {target_root}")
            seen_names: set[str] = set()
            for raw_dir in artifact_dirs:
                source = child_root / raw_dir
                if not source.is_dir():
                    raise RuntimeError(f"{name}: declared artifact directory is missing: {source}")
                target_name = Path(raw_dir).name
                if target_name in seen_names:
                    raise RuntimeError(f"{name}: artifact directory name collision: {target_name}")
                seen_names.add(target_name)
                target = target_root / target_name
                if target.exists():
                    error = (
                        RefusedBeforeChange
                        if drain_destination is not None
                        else RuntimeError
                    )
                    raise error(
                        f"{name}: artifact directory destination already exists: {target}"
                    )
                artifact_sources.append((target_name, source, target))

        evidence_paths = tuple(getattr(project, "evidence_paths", ()) or ())
        evidence_root = destination_project_root / "evidence" / "cmru-release" / immutable_id
        evidence_sources: list[tuple[str, Path, Path, str]] = []
        project_missing: list[str] = []
        attempt_evidence = retain_evidence and bool(evidence_paths)
        if attempt_evidence:
            if drain_destination is not None:
                _require_drain_coordinate(drain_destination, evidence_root, name)
            else:
                _assert_no_symlink_components(project_root, evidence_root, name)
            if evidence_root.exists() or evidence_root.is_symlink():
                error = (
                    RefusedBeforeChange
                    if drain_destination is not None
                    else RuntimeError
                )
                raise error(
                    f"{name}: retained evidence destination already exists: {evidence_root}"
                )
            seen_paths: list[tuple[Path, str]] = []
            for raw_path in evidence_paths:
                relative = _declared_evidence_path(name, raw_path)
                if relative == Path("evidence.json"):
                    raise RuntimeError(
                        f"{name}: evidence path collides with the retention manifest: {raw_path}"
                    )
                for previous, previous_raw in seen_paths:
                    if relative == previous or previous in relative.parents or relative in previous.parents:
                        raise RuntimeError(
                            f"{name}: evidence path collision/overlap: {previous_raw} and {raw_path}"
                        )
                seen_paths.append((relative, raw_path))
                source = child_root / relative
                _assert_no_symlink_components(child_root, source, name)
                if source.is_symlink():
                    raise RuntimeError(f"{name}: declared evidence path is a symlink: {source}")
                if not source.exists():
                    missing = f"{name}: {raw_path}"
                    project_missing.append(raw_path)
                    missing_evidence.append(missing)
                    continue
                kind = "file" if source.is_file() else "directory" if source.is_dir() else "other"
                if kind == "other":
                    raise RuntimeError(
                        f"{name}: declared evidence path is not a file/directory: {source}"
                    )
                _evidence_hashes(source, relative, name)
                target = evidence_root / relative
                if drain_destination is not None:
                    _require_drain_coordinate(drain_destination, target, name)
                else:
                    _assert_no_symlink_components(project_root, target, name)
                if target.exists() or target.is_symlink():
                    error = (
                        RefusedBeforeChange
                        if drain_destination is not None
                        else RuntimeError
                    )
                    raise error(f"{name}: evidence destination already exists: {target}")
                evidence_sources.append((relative.as_posix(), source, target, kind))

        will_write = (retain_logs and source_logs.exists()) or attempt_artifacts or attempt_evidence
        if will_write:
            _mkdir_below(
                retention_root, destination_project_root,
                "create retained release project directory",
            )

        log_parent = target_logs.parent
        log_parent_existed = log_parent.exists()
        artifact_parent = target_root.parent
        artifact_parent_existed = artifact_parent.exists()
        evidence_parent = evidence_root.parent
        evidence_parent_existed = evidence_parent.exists()
        moved_sources: list[tuple[Path, Path]] = []
        created_target_root = False
        created_evidence_root = False
        moved_logs = False
        try:
            # All destination creation is deliberately before the first move.
            if retain_logs and source_logs.exists():
                _mkdir_below(retention_root, log_parent, "create retained release logs directory")
            if attempt_artifacts:
                _mkdir_below(
                    retention_root, target_root, "create retained release artifact record",
                    exist_ok=False,
                )
                created_target_root = True
            if attempt_evidence:
                _mkdir_below(
                    retention_root, evidence_root, "create retained release evidence record",
                    exist_ok=False,
                )
                created_evidence_root = True
                for _raw_path, _source, target, _kind in evidence_sources:
                    _mkdir_below(
                        evidence_root, target.parent,
                        "create retained release evidence path",
                    )
                    if drain_destination is not None:
                        _require_drain_coordinate(drain_destination, target, name)
                    else:
                        _assert_no_symlink_components(project_root, target, name)

            if retain_logs and source_logs.exists():
                _require_real_directory_root(retention_root, "move retained release logs")
                shutil.move(str(source_logs), str(target_logs))
                moved_sources.append((source_logs, target_logs))
                moved_logs = True
            moved: list[dict[str, object]] = []
            if attempt_artifacts:
                for target_name, source, target in artifact_sources:
                    _require_real_directory_root(retention_root, "move retained release artifacts")
                    shutil.move(str(source), str(target))
                    moved_sources.append((source, target))
                    moved.append({"directory": target_name, "files": _digest_tree(target)})
                manifest = {
                    "schema_version": 1,
                    "project": name,
                    "immutable_id": immutable_id,
                    "source_commit": _git(workspace.path, "rev-parse", "HEAD"),
                    "artifacts": moved,
                }
                (target_root / "release.json").write_text(
                    json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
                )
            if attempt_evidence:
                for _raw_path, source, target, _kind in evidence_sources:
                    _require_real_directory_root(retention_root, "move retained release evidence")
                    shutil.move(str(source), str(target))
                    moved_sources.append((source, target))
                evidence_manifest = {
                    "schema_version": 1,
                    "kind": "cmru-release-evidence",
                    "project": name,
                    "immutable_id": immutable_id,
                    "source_commit": _git(workspace.path, "rev-parse", "HEAD"),
                    "paths": [
                        {
                            "path": raw_path,
                            "type": kind,
                            "files": _evidence_hashes(target, Path(raw_path), name),
                        }
                        for raw_path, _source, target, kind in evidence_sources
                    ],
                }
                if project_missing:
                    evidence_manifest["missing_paths"] = project_missing
                (evidence_root / "evidence.json").write_text(
                    json.dumps(evidence_manifest, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
            if moved_logs:
                retained.append(target_logs)
            if attempt_artifacts:
                retained.append(target_root)
            if attempt_evidence:
                retained.append(evidence_root)
        except Exception:  # rolls the moves back, then always re-raises
            rollback_errors: list[Exception] = []
            for source, target in reversed(moved_sources):
                try:
                    _require_real_directory_root(retention_root, "roll back retained release output")
                    shutil.move(str(target), str(source))
                except (OSError, TransactionDirectoryRootError) as rollback_exc:
                    rollback_errors.append(rollback_exc)
            if created_target_root and target_root.exists():
                try:
                    shutil.rmtree(target_root)
                except OSError as rollback_exc:
                    rollback_errors.append(rollback_exc)
            if created_evidence_root and evidence_root.exists():
                try:
                    shutil.rmtree(evidence_root)
                except OSError as rollback_exc:
                    rollback_errors.append(rollback_exc)
            if not artifact_parent_existed and artifact_parent.exists():
                try:
                    artifact_parent.rmdir()
                except OSError:
                    pass
            if not log_parent_existed and log_parent.exists():
                try:
                    log_parent.rmdir()
                except OSError:
                    pass
            if not evidence_parent_existed:
                _remove_empty_evidence_parent_chain(
                    evidence_parent, destination_project_root, rollback_errors
                )
            if rollback_errors:
                raise RuntimeError(f"{name}: retention rollback failed") from rollback_errors[0]
            raise
    if missing_evidence:
        raise ReleaseEvidenceRetentionDegraded(
            retained=retained,
            missing_paths=missing_evidence,
        )
    return retained


def write_release_progress(repo_root: Path, workspace: ReleaseWorkspace, sha: str) -> None:
    """Record the commit SHA as of the last *fully completed* project in a
    per-project release run (build-all-projects-after-another: S-REL — each
    project's prepare/gate/tag/build/publish/promote cycle finishes before the
    next project's starts). It identifies the last complete source candidate
    for inspection and resume reporting; current releases never use it to
    manufacture a source-tree revert."""
    scope_dir = _ensure_scope_dir(repo_root)
    (scope_dir / f"{_release_token(workspace)}.progress").write_text(sha, encoding="utf-8")


def read_release_progress(repo_root: Path, workspace: ReleaseWorkspace) -> str | None:
    """The last-fully-completed-project checkpoint for a workspace, or None if no
    project has completed yet (or this predates the feature)."""
    path = _scope_dir(repo_root) / f"{_release_token(workspace)}.progress"
    if not path.exists():
        return None
    try:
        sha = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return sha or None


def _untagged_publication_path(repo_root: Path, workspace: ReleaseWorkspace) -> Path:
    return _scope_dir(repo_root) / f"{_release_token(workspace)}.untagged-publish.json"


def _atomic_write_durable(path: Path, text: str) -> None:
    """Write *text* so a crash leaves the old content or the new, never a torn file:
    temp file in the same directory, fsync it, ``os.replace``, fsync the directory."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def start_untagged_publication_record(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    """Create the (empty) record of untagged publications this transaction began.

    Its presence proves the transaction was run by code that marks a publication
    BEFORE it starts, so `abandon` can trust an absent entry (KI-98). It is
    created ONLY for a brand-new transaction: if the branch token already has a
    progress, result, or tag-attempt/absence record, an older cmru may already
    have published an untagged project without leaving a trace, so no record is
    created and `abandon` keeps withholding (legacy). An existing record is kept.
    Call it BEFORE the run seeds its own progress record.
    """
    path = _untagged_publication_path(repo_root, workspace)
    if path.exists():
        return
    scope_dir = _ensure_scope_dir(repo_root)
    token = _release_token(workspace)
    if any(
        (scope_dir / f"{token}{suffix}").exists()
        for suffix in (".progress", ".results.json", ".tag-attempts.json", ".tag-absent.json")
    ):
        return
    _atomic_write_durable(path, json.dumps({"started": []}) + "\n")


def mark_untagged_publication_started(
    repo_root: Path, workspace: ReleaseWorkspace, project: str,
) -> None:
    """Durably note that *project*'s untagged build/publish is about to run.

    A legacy transaction (no record) stays record-less: marking must never
    upgrade it to "trusted".
    """
    current = read_untagged_publication_record(repo_root, workspace)
    if current is None:
        return
    if project not in current:
        current.append(project)
    _atomic_write_durable(
        _untagged_publication_path(repo_root, workspace),
        json.dumps({"started": sorted(current)}) + "\n",
    )


def read_untagged_publication_record(
    repo_root: Path, workspace: ReleaseWorkspace,
) -> list[str] | None:
    """Projects whose untagged publication began, or None when no record exists
    (a transaction from before KI-98: publication state cannot be proven)."""
    path = _untagged_publication_path(repo_root, workspace)
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cannot read untagged publication record {path}") from exc
    started = raw.get("started") if isinstance(raw, dict) else None
    if not isinstance(started, list) or not all(isinstance(n, str) for n in started):
        raise RuntimeError(f"untagged publication record is malformed: {path}")
    return list(started)


def _forget_release_progress(repo_root: Path, workspace: ReleaseWorkspace) -> None:
    (_scope_dir(repo_root) / f"{_release_token(workspace)}.progress").unlink(missing_ok=True)


def list_cmru_workspaces(repo_root: Path) -> list[ReleaseWorkspace]:
    """Every retained release or build worktree, under either the flat
    ``cmru-release-*``/``cmru-build-*`` scheme or the legacy nested
    ``cmru/release/*``/``cmru/build/*`` one.

    ``git worktree add`` records the absolute path it was given at creation
    time, and ``git worktree list --porcelain -z`` reports that literal path
    without re-resolving it from the current process's vantage point. This
    repository is bind-mounted at different absolute paths in the cockpit and
    on the Docker host. The shared Git inventory carries Git's ``prunable``
    fact, so this adapter need not stat a path belonging to another namespace.
    That marker describes Git's registration state, not path visibility;
    preserve the reported HEAD for prunable worktrees too. Callers that need to
    mutate a worktree must withhold actions for prunable entries and let
    lifecycle preflight validate every non-prunable target.
    """
    shared = _shared_worktree()
    entries = shared.list_git_worktrees(repo_root)
    records = {
        record.worktree_path: record
        for record in shared.list_workspaces(_common_git_dir(repo_root))
    }
    workspaces: list[ReleaseWorkspace] = []
    cmru_purposes = {"cmru-release", "cmru-build", "cmru-legacy"}
    for record in records.values():
        purpose_matches_branch = (
            record.purpose == "cmru-release" and _is_release_branch(record.branch)
        ) or (
            record.purpose == "cmru-build" and _is_build_branch(record.branch)
        ) or (
            record.purpose == "cmru-legacy" and _is_transaction_branch(record.branch)
        )
        if record.purpose in cmru_purposes and not purpose_matches_branch:
            raise RuntimeError(
                f"shared CMRU record {record.record_path} has purpose "
                f"{record.purpose!r} but branch {record.branch!r}; refusing to "
                "classify it as a retained transaction"
            )
    for entry in entries:
        branch = entry.branch
        if not branch:
            continue
        if not _is_transaction_branch(branch):
            continue
        purpose = workspace_purpose(branch)
        record = records.get(entry.path)
        context = None
        if record is not None:
            # A branch-name collision with another product is not CMRU
            # ownership. Legacy CMRU worktrees have no shared record; those
            # remain discoverable by their historical branch convention.
            if record.purpose not in {f"cmru-{purpose}", "cmru-legacy"}:
                continue
            if record.branch != branch:
                raise RuntimeError(
                    f"Git reports branch {branch!r} at {entry.path}, but its "
                    f"shared record says {record.branch!r}"
                )
            context = record.context()
        base = entry.head or ""
        workspaces.append(
            ReleaseWorkspace(
                repo_root,
                entry.path,
                branch,
                base,
                context=context,
                is_prunable=entry.is_prunable,
            )
        )
    return workspaces


def list_retained_workspaces(repo_root: Path) -> list[ReleaseWorkspace]:
    """Non-prunable retained release worktrees, for release-resume machinery only."""
    return [
        workspace
        for workspace in list_cmru_workspaces(repo_root)
        if _is_release_branch(workspace.branch) and not workspace.is_prunable
    ]


def abandon_workspace(
    repo_root: Path, workspace: ReleaseWorkspace, *,
    git_auth: GitHubGitAuth | None = None,
    expected_remote_candidate_oid: str | None = None,
    expected_remote_main_oid: str | None = None,
    allow_missing_remote_candidate: bool = False,
    expected_remote_tag_refs: Mapping[str, str] | None = None,
    release_tag_prefixes: Sequence[str] | None = None,
    expected_local_tag_refs: Mapping[str, str] | None = None,
    local_tags_to_remove: Mapping[str, str] | None = None,
) -> None:
    """Fully discard a retained release attempt and its origin candidate branch when present.

    Unlike ``remove_workspace`` (the success path), this never touches
    ``origin/main``. The current release order leaves a failed candidate out of
    main, so deleting the candidate is the only source cleanup required here.
    """
    ref = "refs/heads/" + workspace.branch
    requested_refs = [ref]
    if expected_remote_main_oid is not None:
        requested_refs.append("refs/heads/main")
    remote = run_remote_git(
        repo_root, "ls-remote", "--heads", "origin", *requested_refs,
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if remote.returncode != 0:
        raise RuntimeError("cannot determine origin candidate state; retained transaction was not removed")
    remote_refs = parse_ls_remote_refs(
        remote.stdout, namespace="refs/heads/", description="origin branch lookup",
    )
    if set(remote_refs) - set(requested_refs):
        raise RuntimeError("origin branch lookup returned an unexpected ref; retained transaction was not removed")
    remote_candidate_oid = remote_refs.get(ref)
    if (
        expected_remote_main_oid is not None
        and remote_refs.get("refs/heads/main") != expected_remote_main_oid
    ):
        raise RuntimeError("origin/main changed after abandonment inspection; retained transaction was not removed")
    if (
        expected_remote_candidate_oid is not None
        and remote_candidate_oid != expected_remote_candidate_oid
    ):
        raise RuntimeError("origin candidate ref changed after abandonment inspection; retained transaction was not removed")
    present = remote_candidate_oid is not None
    pushed = backup_was_pushed(repo_root, workspace)
    removed = backup_was_removed(repo_root, workspace)
    if pushed and not removed and not present and not allow_missing_remote_candidate:
        raise RuntimeError("origin candidate ref is missing but its removal was not recorded; refusing stale transaction metadata")
    if (not pushed or removed) and present:
        raise RuntimeError("origin candidate ref exists without matching active transaction state")
    completed_feature_release = bool(
        read_release_source(repo_root, workspace)
        and read_release_results(repo_root, workspace)
    )
    if pushed and not removed and completed_feature_release:
        candidate_tip = _git(repo_root, "rev-parse", f"refs/heads/{workspace.branch}")
        progress = read_release_progress(repo_root, workspace)
        remote_main_oid = remote_refs.get("refs/heads/main")
        if (
            progress != candidate_tip
            or (remote_candidate_oid is not None and remote_candidate_oid != candidate_tip)
            or remote_main_oid is None
            or expected_remote_main_oid != remote_main_oid
        ):
            raise RuntimeError(
                "published feature candidate, progress, and origin refs changed after "
                "abandonment inspection; retained transaction was not removed"
            )
        merged = run_local_git(
            repo_root, "merge-base", "--is-ancestor", candidate_tip, remote_main_oid,
            capture_output=True, text=True, check=False,
        )
        if merged.returncode != 0:
            raise RuntimeError(
                "the exact published feature candidate is not verified in origin/main; "
                "retained transaction was not removed"
            )
    if expected_remote_tag_refs is not None:
        tags = run_remote_git(
            repo_root, "ls-remote", "--tags", "origin",
            auth=git_auth, capture_output=True, text=True, check=False,
        )
        if tags.returncode != 0:
            raise RuntimeError("cannot recheck origin release tags; retained transaction was not removed")
        current_tag_refs = parse_ls_remote_refs(
            tags.stdout, namespace="refs/tags/", description="origin release tag lookup",
        )
        current_tag_refs = _scoped_tag_refs(current_tag_refs, release_tag_prefixes)
        if current_tag_refs != dict(expected_remote_tag_refs):
            raise RuntimeError("origin release tags changed after abandonment inspection; retained transaction was not removed")
    if expected_local_tag_refs is not None:
        current_local_tag_refs = _scoped_tag_refs(
            list_local_tag_refs(repo_root), release_tag_prefixes,
        )
        if current_local_tag_refs != dict(expected_local_tag_refs):
            raise RuntimeError("local release tags changed after abandonment inspection; retained transaction was not removed")
    if pushed and not removed:
        if remote_candidate_oid is None:
            if not completed_feature_release:
                raise RuntimeError(
                    "an absent origin candidate can be retired only for a completed feature release"
                )
            # A hosting service may delete a PR head branch after its merge.
            # Record its absence only after proving the candidate is merged.
            mark_backup_removed(repo_root, workspace)
        else:
            if not COMMIT_ID_RE.fullmatch(remote_candidate_oid):
                raise RuntimeError("origin candidate object ID is unavailable; retained transaction was not removed")
            result = run_remote_git(
                repo_root, "push",
                f"--force-with-lease={ref}:{remote_candidate_oid}",
                "origin", f":{ref}",
                auth=git_auth, capture_output=True, text=True, check=False,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"could not delete origin candidate ref {ref}; local worktree and transaction metadata were retained\n"
                    f"{result.stderr.strip()}"
                )
            verify = run_remote_git(
                repo_root, "ls-remote", "--heads", "origin", ref,
                auth=git_auth, capture_output=True, text=True, check=False,
            )
            if verify.returncode != 0:
                raise RuntimeError(f"origin candidate ref {ref} still exists or could not be verified; local transaction was retained")
            remaining_refs = parse_ls_remote_refs(
                verify.stdout, namespace="refs/heads/", description="origin candidate deletion verification",
            )
            if remaining_refs:
                raise RuntimeError(f"origin candidate ref {ref} still exists or could not be verified; local transaction was retained")
            mark_backup_removed(repo_root, workspace)
    for tag_ref, expected_oid in sorted((local_tags_to_remove or {}).items()):
        if (
            not _valid_ls_remote_ref(tag_ref, "refs/tags/")
            or not COMMIT_ID_RE.fullmatch(expected_oid)
        ):
            raise RuntimeError("abandonment has a malformed local release-tag cleanup target")
        current_oid = list_local_tag_refs(repo_root).get(tag_ref)
        if current_oid is None:
            continue
        if current_oid != expected_oid:
            raise RuntimeError(
                f"local release tag {tag_ref} changed after abandonment inspection; "
                "the retained worktree was not removed"
            )
        result = run_local_git(
            repo_root, "update-ref", "-d", tag_ref, expected_oid,
            capture_output=True, text=True, check=False,
        )
        remaining_oid = list_local_tag_refs(repo_root).get(tag_ref)
        if remaining_oid is not None:
            if remaining_oid != expected_oid:
                raise RuntimeError(
                    f"local release tag {tag_ref} changed during abandonment; "
                    "the retained worktree was not removed"
                )
            detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
            raise RuntimeError(
                f"could not remove local release tag {tag_ref} ({result.returncode}); "
                f"the retained worktree was not removed: {detail}"
            )
    remove_workspace(workspace)
    forget_release_scope(repo_root, workspace)


@dataclass(frozen=True)
class RemoteCandidate:
    """An origin-only release candidate branch (KI-35): no local worktree/branch."""

    branch: str
    oid: str
    main_oid: str
    #: Commits on the candidate that origin/main does not contain.
    unique_commits: int


def inspect_remote_candidate(
    repo_root: Path, branch: str, *, git_auth: GitHubGitAuth | None = None,
) -> RemoteCandidate | None:
    """Read-only facts about one origin ``cmru-release-*`` branch with no local
    worktree. ``None`` means the branch is not on origin. Raises ``RuntimeError``
    when a fact cannot be established (never folds it into "absent")."""
    if not _is_release_branch(branch):
        raise RuntimeError(f"{branch!r} is not a CMRU release transaction branch")
    ref = "refs/heads/" + branch
    remote = run_remote_git(
        repo_root, "ls-remote", "--heads", "origin", ref, "refs/heads/main",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if remote.returncode != 0:
        raise RuntimeError(
            "could not determine origin branch state: "
            + (remote.stderr.strip() or "git ls-remote failed")
        )
    refs = parse_ls_remote_refs(
        remote.stdout, namespace="refs/heads/", description="origin branch lookup",
    )
    if set(refs) - {ref, "refs/heads/main"}:
        raise RuntimeError("origin branch lookup returned an unexpected ref")
    oid = refs.get(ref)
    if oid is None:
        return None
    main_oid = refs.get("refs/heads/main")
    if main_oid is None:
        raise RuntimeError("origin/main ref is missing; cannot tell whether the candidate was promoted")
    fetch_hint = f"run `git fetch origin {branch} main` and retry"
    counted = run_local_git(
        repo_root, "rev-list", "--count", oid, f"^{main_oid}",
        capture_output=True, text=True, check=False,
    )
    if counted.returncode != 0 or not counted.stdout.strip().isdigit():
        raise RuntimeError(
            f"candidate tip {oid[:12]} or origin/main {main_oid[:12]} is not available "
            f"locally; {fetch_hint}"
        )
    return RemoteCandidate(branch, oid, main_oid, int(counted.stdout.strip()))


def retire_remote_candidate(
    repo_root: Path, candidate: RemoteCandidate, *,
    git_auth: GitHubGitAuth | None = None,
) -> None:
    """Delete an origin-only candidate branch whose every commit is already on
    origin/main, then drop its orphan sidecars. Never touches main, tags or assets."""
    if candidate.unique_commits:
        raise RuntimeError(
            f"{candidate.branch} holds {candidate.unique_commits} commit(s) that origin/main "
            "does not contain; refusing to delete it"
        )
    if not (COMMIT_ID_RE.fullmatch(candidate.oid) and _is_release_branch(candidate.branch)):
        raise RuntimeError("malformed remote candidate; nothing was deleted")
    ref = "refs/heads/" + candidate.branch
    local = run_local_git(
        repo_root, "show-ref", "--verify", "--quiet", ref,
        capture_output=True, text=True, check=False,
    )
    if local.returncode == 0:
        raise RuntimeError(
            f"a local branch {candidate.branch} exists; abandon its worktree or delete it first"
        )
    result = run_remote_git(
        repo_root, "push", f"--force-with-lease={ref}:{candidate.oid}",
        "origin", f":{ref}",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"could not delete origin candidate ref {ref}\n{result.stderr.strip()}"
        )
    verify = run_remote_git(
        repo_root, "ls-remote", "--heads", "origin", ref,
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if verify.returncode != 0 or parse_ls_remote_refs(
        verify.stdout, namespace="refs/heads/", description="origin candidate deletion verification",
    ):
        raise RuntimeError(f"origin candidate ref {ref} still exists or could not be verified")
    forget_release_scope(
        repo_root, ReleaseWorkspace(repo_root, repo_root, candidate.branch, candidate.oid),
    )


def _tag_refs_for_prefixes(
    tag_refs: Mapping[str, str], prefixes: Sequence[str],
) -> dict[str, str]:
    """Select complete tag-ref records in the named project release namespaces."""
    if not prefixes:
        return dict(tag_refs)
    selected: dict[str, str] = {}
    for ref, oid in tag_refs.items():
        name = ref.removeprefix("refs/tags/")
        if name.endswith("^{}"):
            name = name[:-3]
        if any(name.startswith(prefix) for prefix in prefixes):
            selected[ref] = oid
    return selected


def _scoped_tag_refs(
    tag_refs: Mapping[str, str], prefixes: Sequence[str] | None,
) -> dict[str, str]:
    """``None`` selects every tag (legacy callers); an EMPTY sequence selects none.

    A release scope with no tagged project owns no tag namespace, so an empty
    prefix set must not widen to "all tags" (KI-98).
    """
    if prefixes is not None and len(prefixes) == 0:
        return {}
    return _tag_refs_for_prefixes(tag_refs, prefixes or ())


PROMOTE_MERGE_ATTEMPTS = 3
# Git's stderr for a push that lost a fast-forward race.
_NON_FAST_FORWARD_MARKERS = ("non-fast-forward", "fetch first", "[rejected]")


def _promotion_recovery(workspace: ReleaseWorkspace) -> str:
    return (
        "The release itself is complete and must NOT be repeated: its tag and published "
        "artifacts stay as they are. To land the candidate by hand, run in the retained "
        f"worktree:\n  cd {workspace.path}\n  git fetch origin main\n"
        "  git merge --no-ff origin/main     # resolve any conflict, then commit\n"
        "  git push origin HEAD:refs/heads/main\n"
        "Never force-push main."
    )


def _merge_origin_main_into_candidate(
    workspace: ReleaseWorkspace,
    *,
    git_auth: GitHubGitAuth | None,
    project_paths: Sequence[str],
    release_label: str,
) -> bool:
    """Fetch origin/main and merge it into the candidate (``--no-ff``).

    Returns False when origin/main is already contained in the candidate (the
    rejection then had another cause). Raises, leaving the candidate unchanged,
    when the merge fails. If origin/main advanced the released project's paths,
    the difference is reported but is not a refusal: the release tag points at
    the candidate, so main's newer project commits do not change what was
    gated, tagged, and published.
    """
    path = workspace.path
    fetched = run_remote_git(
        path, "fetch", "--prune", "origin", "main",
        auth=git_auth, capture_output=True, text=True, check=False,
    )
    if fetched.returncode != 0:
        raise RuntimeError(
            "release candidate was not promoted: fetching origin/main failed "
            f"({(fetched.stderr or '').strip()}). {_promotion_recovery(workspace)}"
        )
    origin_main = _git(path, "rev-parse", "origin/main")
    contained = run_local_git(
        path, "merge-base", "--is-ancestor", origin_main, "HEAD",
        capture_output=True, text=True, check=False,
    )
    if contained.returncode == 0:
        return False
    if contained.returncode != 1:
        raise RuntimeError(
            "release candidate was not promoted: could not compare the candidate with "
            f"origin/main. {_promotion_recovery(workspace)}"
        )
    merge_base = _git(path, "merge-base", "HEAD", origin_main)
    touched = (
        _git(path, "diff", "--name-only", merge_base, origin_main, "--", *project_paths)
        if project_paths
        else ""
    )
    if touched:
        touched_paths = touched.splitlines()
        preview = ", ".join(touched_paths[:5])
        if len(touched_paths) > 5:
            preview += "..."
        print(
            "[INFO] origin/main advanced while the release ran and changed project "
            f"paths: {preview}. The release tag points at the candidate commit, so "
            "the gated and published content is unaffected; the clean merge records "
            "release metadata on main alongside its newer project commits.",
            flush=True,
        )
    label = release_label or workspace.branch
    merge_detail = (
        "origin/main advanced while the release ran; the clean merge preserves its "
        "newer project changes while the release tag continues to identify the "
        "candidate content that was gated, built, and published."
        if touched
        else
        "origin/main advanced while the release ran; the clean merge did not touch "
        "the released project's paths and preserves the candidate content."
    )
    merged = run_local_git(
        path, "merge", "--no-ff", "-m",
        f"Merge origin/main into release candidate {label}\n\n{merge_detail}",
        origin_main,
        capture_output=True, text=True, check=False,
    )
    if merged.returncode != 0:
        run_local_git(path, "merge", "--abort", capture_output=True, text=True, check=False)
        detail = (merged.stdout or merged.stderr or "").strip()
        raise RuntimeError(
            "release candidate was not promoted: merging origin/main into the candidate "
            f"conflicted or otherwise failed ({detail}); the merge was aborted and "
            "the candidate is unchanged. "
            f"{_promotion_recovery(workspace)}"
        )
    return True


def promote_workspace(
    workspace: ReleaseWorkspace,
    *,
    git_auth: GitHubGitAuth | None = None,
    project_paths: Sequence[str] = (),
    release_label: str = "",
    max_attempts: int = PROMOTE_MERGE_ATTEMPTS,
) -> None:
    """Land the release candidate on ``origin/main`` without ever force-pushing.

    The candidate is built and published before this function is called, so the
    gated commit must stay an ancestor of what lands: the candidate is never
    rebased. When origin/main advanced during the (long) gate, the push is
    rejected as non-fast-forward; REL-04: fetch, merge origin/main into the
    candidate (``--no-ff``, naming the release), and push again, at most
    ``max_attempts`` times. A clean merge promotes even when origin/main advanced
    the released project's paths; that difference is reported, because the tag
    points at the candidate rather than main's tip. A conflict or other merge
    failure stops with recovery instructions; the tag and published state are kept.
    """
    attempts = 0
    while True:
        result = run_remote_git(
            workspace.path, "push", "origin", "HEAD:refs/heads/main",
            auth=git_auth, capture_output=True, text=True,
        )
        if result.returncode == 0:
            return
        stderr = result.stderr or ""
        failure = (
            "release candidate was not promoted to origin/main; the candidate may "
            "have lost a fast-forward race or the remote rejected the push. The "
            f"candidate branch {getattr(workspace, 'branch', '<unknown>')} was retained "
            f"for inspection.\n{stderr}"
        )
        if not any(marker in stderr for marker in _NON_FAST_FORWARD_MARKERS):
            # Authentication, hook or network failures are not a lost race:
            # merging main into the candidate cannot help, so fail immediately.
            raise RuntimeError(failure)
        if attempts >= max_attempts:
            raise RuntimeError(
                f"{failure}\nGave up after {attempts} merge attempt(s) because origin/main "
                f"kept advancing. {_promotion_recovery(workspace)}"
            )
        attempts += 1
        if not _merge_origin_main_into_candidate(
            workspace, git_auth=git_auth, project_paths=project_paths,
            release_label=release_label,
        ):
            raise RuntimeError(failure)
        # KI-55: the merge commit exists only in the local worktree until the
        # push lands; refresh the durable origin backup so a failed retry or a
        # crash leaves the merged tip inspectable on origin.
        push_backup_branch(workspace, git_auth=git_auth)


def push_backup_branch(
    workspace: ReleaseWorkspace, *, git_auth: GitHubGitAuth | None = None,
    require_feature_source: bool = False,
) -> None:
    """Push the current release candidate to its durable origin branch.

    This is called initially, after each prepare/tag commit, and before each
    public build or publish step. A crashed machine or lost worktree after any
    such call still leaves an inspectable copy of the exact candidate on origin;
    ``main`` itself is untouched by this push.

    In origin/main mode, ``--force`` is safe because ``workspace.branch`` is an
    allocator-scoped name this ONE transaction created and exclusively owns.
    Feature-source mode creates the remote ref only under an empty-ref lease,
    then refreshes it under an expected-old-value lease after verifying the
    remote tip is an ancestor of the local candidate. If the first push reached
    origin before its local marker was written, an exact remote match to the
    current candidate HEAD is recorded without rewriting that ref.

    Records that THIS transaction actually pushed the backup
    (:func:`mark_backup_pushed`, KI-15) — the state :func:`remove_backup_branch`
    later checks before attempting any cleanup delete.
    """
    source = read_release_source(workspace.repo_root, workspace)
    if require_feature_source and source is None:
        raise RefusedBeforeChange(
            "feature-source transaction lost its source identity record; refusing to push or "
            "promote the candidate as a default origin/main release"
        )
    if source is None:
        run_remote_git(
            workspace.path, "push", "--force", "origin",
            f"HEAD:refs/heads/{workspace.branch}", auth=git_auth, check=True,
        )
    else:
        ref = f"refs/heads/{workspace.branch}"
        remote_oid = _origin_branch_oid(
            workspace.repo_root, workspace.branch, git_auth=git_auth,
        )
        local_head = _git(workspace.path, "rev-parse", "HEAD")
        if not backup_was_pushed(workspace.repo_root, workspace):
            if remote_oid is not None:
                if remote_oid == local_head:
                    # The first push may have reached origin just before the
                    # process stopped, before its local ownership marker was
                    # written. The exact candidate commit is already present;
                    # recording that observed fact does not overwrite the ref.
                    mark_backup_pushed(workspace.repo_root, workspace)
                    return
                raise RefusedBeforeChange(
                    f"origin candidate branch {ref} appeared after allocation at "
                    f"{remote_oid[:12]}; refusing to overwrite it"
                )
            lease = f"--force-with-lease={ref}:"
        else:
            if remote_oid is None:
                raise RefusedBeforeChange(
                    f"origin candidate branch {ref} disappeared during this transaction; "
                    "refusing to recreate it without inspection"
                )
            ancestor = run_local_git(
                workspace.path, "merge-base", "--is-ancestor", remote_oid, local_head,
                capture_output=True, text=True, check=False,
            )
            if ancestor.returncode == 1:
                raise RefusedBeforeChange(
                    f"origin candidate branch {ref} at {remote_oid[:12]} is not an ancestor "
                    f"of local candidate {local_head[:12]}; inspect the branch before resuming"
                )
            if ancestor.returncode != 0:
                detail = ancestor.stderr.strip() or ancestor.stdout.strip() or "no diagnostic output"
                raise RuntimeError(f"cannot verify origin candidate ancestry: {detail}")
            lease = f"--force-with-lease={ref}:{remote_oid}"
        run_remote_git(
            workspace.path, "push", lease, "origin", f"HEAD:{ref}",
            auth=git_auth, check=True,
        )
    mark_backup_pushed(workspace.repo_root, workspace)


def remove_backup_branch(
    workspace: ReleaseWorkspace, *, git_auth: GitHubGitAuth | None = None,
) -> None:
    """Delete the durability backup branch from origin after a fully successful release.

    Only attempted when THIS transaction actually pushed one
    (:func:`backup_was_pushed`, KI-15) — a dry run, a "nothing to release" run,
    and a refused release plan (S12.2a/S12.2b) all reach a successful exit
    without ever calling :func:`push_backup_branch`; unconditionally attempting
    a delete on those paths is exactly what made a genuinely successful,
    side-effect-free run print `error: unable to delete '...': remote ref does
    not exist` / `error: failed to push some refs to '...'` — training operators
    to read this release tool's `error:` output as noise.

    When a push DID happen, the delete still always runs — this transaction
    state is tracked precisely so that case is never mistaken for "nothing to
    clean up" either, which would orphan a real backup branch on origin
    forever. Best-effort: output is captured rather than left to reach the
    real stderr, so even a genuine failure here (branch already gone,
    network blip) stays silent rather than alarming — a release that already
    succeeded should not fail, or look like it failed, over cleanup of a
    branch whose job is already done.
    """
    if not backup_was_pushed(workspace.repo_root, workspace):
        return
    run_remote_git(
        workspace.path, "push", "origin", "--delete", workspace.branch,
        auth=git_auth, check=False, capture_output=True, text=True,
    )


def promotion_landed(
    repo_root: Path, workspace: ReleaseWorkspace, *,
    git_auth: GitHubGitAuth | None = None,
) -> bool:
    """Legacy inspector for transactions created by the pre-candidate-order flow.

    The current release path promotes only after publication and does not call
    this function. It remains available to inspect an older retained attempt
    without making that historical state part of the normal failure path.
    """
    run_remote_git(
        repo_root, "fetch", "--prune", "origin", "main", auth=git_auth, check=True,
    )
    origin_main = _git(repo_root, "rev-parse", "origin/main")
    branch_tip = _git(workspace.path, "rev-parse", workspace.branch)
    return origin_main == branch_tip


@dataclass(frozen=True)
class RevertResult:
    ok: bool          # False ⇒ needs manual cleanup (didn't apply cleanly / push rejected)
    reverted: bool    # True ⇒ a revert commit was actually pushed; False ⇒ nothing needed it


def revert_promotion(
    workspace: ReleaseWorkspace, *, from_sha: str | None = None,
    git_auth: GitHubGitAuth | None = None,
) -> RevertResult:
    """Legacy recovery helper for a transaction created by the old release order.

    The current release path never calls this function: failed candidates are
    withheld from ``origin/main`` and retained on their own branch. For an older
    retained attempt, this still best-effort undoes source commits on
    ``origin/main`` by pushing a revert.

    ``from_sha`` scopes the revert to ``(from_sha, branch tip]`` instead of the whole
    transaction (``workspace.base``) — pass the last-fully-completed-project checkpoint
    (:func:`read_release_progress`) in a per-project release run so a later project's
    failure only undoes its own promoted changes, never an earlier project's already
    -published release. Defaults to ``workspace.base`` (revert everything promoted this
    transaction) when omitted, preserving the whole-transaction behavior.

    Caller MUST have already confirmed :func:`promotion_landed` — this never rewrites
    history (no force-push), it only adds a new revert commit on top, so it is safe
    to attempt even if the precondition was checked slightly earlier.

    ``RevertResult.ok`` is False (manual cleanup required) when the revert does not
    apply cleanly or the push is rejected (e.g. someone pushed to main meanwhile).
    ``RevertResult.reverted`` distinguishes "there was nothing to revert" (ok=True,
    reverted=False — e.g. the failing project never got as far as its own promote)
    from "a revert commit was actually pushed" (ok=True, reverted=True) — callers
    that log "reverted" should check ``.reverted``, not just ``.ok``, or they'll
    claim a revert happened when nothing was there to undo.
    """
    base = from_sha if from_sha is not None else workspace.base
    branch_tip = _git(workspace.path, "rev-parse", workspace.branch)
    if base == branch_tip:
        return RevertResult(ok=True, reverted=False)
    result = run_local_git(
        workspace.path, "revert", "--no-edit", "--no-commit", f"{base}..{branch_tip}",
    )
    if result.returncode != 0:
        run_local_git(workspace.path, "revert", "--abort", check=False)
        return RevertResult(ok=False, reverted=False)
    run_local_git(
        workspace.path, "commit", "-m", f"revert: undo failed release {workspace.branch}",
        check=True,
    )
    push = run_remote_git(
        workspace.path, "push", "origin", "HEAD:refs/heads/main", auth=git_auth,
    )
    return RevertResult(ok=push.returncode == 0, reverted=push.returncode == 0)


_SYNC_DIRTY_REASON = (
    "Could not sync local main automatically: the caller checkout is dirty "
    "(tracked or untracked changes), "
    "so no merge update was attempted and local main plus those files "
    "were left untouched. Commit or stash all changes, then run "
    "cleanup again from the clean checkout."
)


_SYNC_IGNORED_COLLISION_REASON = (
    "Could not sync local main automatically: origin/main adds file(s) at path(s) that "
    "are ignored (and present) in the caller checkout, which a checkout would silently "
    "overwrite (or they could not be inspected). Local main and those files were left "
    "untouched. Move them away (or `git stash -a`), then rerun cleanup."
)


def _ignored_paths_origin_would_overwrite(repo_root: Path) -> list[str] | None:
    """Ignored local files that updating to origin/main would create-over (None: unknown)."""
    try:
        added = _git(
            repo_root, "diff", "--name-only", "--diff-filter=ACR", "-z",
            "HEAD", "origin/main",
        )
        ignored = _git(
            repo_root, "ls-files", "--others", "--ignored", "--exclude-standard", "-z",
        )
    except RuntimeError:
        return None
    incoming = {name for name in added.split("\0") if name}
    return sorted(name for name in ignored.split("\0") if name in incoming)


def _git_path_exists(repo_root: Path, name: str) -> bool | None:
    """Return whether a Git state path exists, or ``None`` if it is unreadable."""
    try:
        raw = _git(repo_root, "rev-parse", "--git-path", name)
    except RuntimeError:
        return None
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = repo_root / path
    try:
        return path.exists()
    except OSError:
        return None


def _rebase_in_progress(repo_root: Path) -> bool | None:
    """Inspect both Git rebase state layouts without guessing on read failure."""
    merge = _git_path_exists(repo_root, "rebase-merge")
    apply = _git_path_exists(repo_root, "rebase-apply")
    if merge is None or apply is None:
        return None
    return merge or apply


def _sync_local_main_result(
    repo_root: Path, *, git_auth: GitHubGitAuth | None = None,
) -> _SyncLocalMainResult:
    """Perform caller-main synchronization and retain its exact per-call outcome."""
    try:
        run_remote_git(
            repo_root, "fetch", "--prune", "origin", "main", auth=git_auth, check=True,
        )
    except (subprocess.CalledProcessError, OSError, RuntimeError) as exc:
        # REL-06: this runs after the release already completed (or failed and was
        # reported). A transient fetch failure must not change that outcome.
        return _SyncLocalMainResult(
            False,
            "Could not sync local main automatically: fetching origin/main failed "
            f"({exc}). Local main was left untouched; run `git fetch origin main` and "
            "`git merge --ff-only origin/main` from the caller checkout when origin is "
            "reachable.",
        )
    current = _git(repo_root, "branch", "--show-current", check=False)
    if current == "main":
        # Tracked and untracked (non-ignored) changes always block. Ignored files
        # (REL-13) block only where origin/main would actually create a file at
        # an ignored path: a checkout silently overwrites those, but ordinary
        # ignored build output must not make every release warn.
        status = _git(
            repo_root,
            "status",
            "--porcelain",
            "--untracked-files=all",
        )
        if status:
            return _SyncLocalMainResult(False, _SYNC_DIRTY_REASON)
        collisions = _ignored_paths_origin_would_overwrite(repo_root)
        if collisions is None or collisions:
            return _SyncLocalMainResult(False, _SYNC_IGNORED_COLLISION_REASON)
        try:
            ahead, behind = local_main_divergence(repo_root)
        except _DOMAIN_ERRORS as exc:
            return _SyncLocalMainResult(
                False,
                "Could not sync local main automatically: comparing local main with "
                f"origin/main failed ({exc}); local main was left untouched. Inspect "
                "the refs, then retry synchronization.",
            )
        if ahead > 0:
            return _SyncLocalMainResult(
                False,
                "Could not sync local main automatically: local main has commits of "
                f"its own ({ahead} ahead / {behind} behind), so it was left untouched; "
                "cmru will not rewrite the caller's history. If those commits are "
                "intended for origin/main, run `git push origin main`; if they are "
                "your own local work to replay, run `git rebase origin/main`.",
            )
        if _rebase_in_progress(repo_root) is True:
            return _SyncLocalMainResult(
                False,
                "Could not sync local main automatically: a rebase is already in progress "
                "in the clean-looking caller checkout, so no merge update was attempted. "
                "Finish or abort that existing rebase, then retry cleanup.",
            )
        if behind == 0:
            return _SyncLocalMainResult(True)
        result = run_local_git(
            repo_root, "merge", "--ff-only", "origin/main", capture_output=True,
        )
        if result.returncode == 0:
            return _SyncLocalMainResult(True)
        detail = (result.stderr or result.stdout).strip()
        if not detail:
            detail = f"git exited {result.returncode}"
        return _SyncLocalMainResult(
            False,
            "Could not sync local main automatically: `git merge --ff-only origin/main` "
            f"failed ({detail}); local main was left untouched. Inspect Git's refusal "
            "and retry synchronization.",
        )
    try:
        worktrees = _shared_worktree().list_git_worktrees(repo_root)
    except _DOMAIN_ERRORS as exc:
        return _SyncLocalMainResult(
            False,
            "Could not sync local main automatically: Git's worktree inventory could "
            f"not be read ({exc}); local main was left untouched. Inspect "
            "`git worktree list --porcelain` from the caller checkout, then retry "
            "synchronization.",
        )
    main_worktrees = [item for item in worktrees if item.branch == "main"]
    if len(main_worktrees) > 1:
        paths = ", ".join(shlex.quote(str(item.path)) for item in main_worktrees)
        return _SyncLocalMainResult(
            False,
            "Could not sync local main automatically: Git reports `main` checked out "
            f"in multiple worktrees ({paths}); local main was left untouched. "
            "Resolve the duplicate worktree checkouts before synchronizing.",
        )
    if main_worktrees:
        main_worktree = main_worktrees[0]
        if main_worktree.is_prunable:
            return _SyncLocalMainResult(
                False,
                "Could not sync local main automatically: Git marks the worktree "
                f"registered for `main` as prunable ({main_worktree.path}); local main "
                "was left untouched. Inspect `git worktree list --porcelain` and clear "
                "the stale registration before retrying synchronization.",
            )
        remedy = f"git -C {shlex.quote(str(main_worktree.path))} pull --ff-only"
        return _SyncLocalMainResult(
            False,
            "Could not sync local main automatically: `main` is checked out in another "
            f"worktree at {main_worktree.path}; local main was left untouched. Run "
            f"`{remedy}` from the main worktree's environment to fast-forward it.",
        )

    local_main = _git(repo_root, "rev-parse", "main", check=False)
    if local_main:
        merge_base = _git(repo_root, "merge-base", "main", "origin/main", check=False)
        if merge_base != local_main:
            return _SyncLocalMainResult(
                False,
                "Could not sync local main automatically: local main has commits of its own "
                "and is not checked out, so it was not force-moved and will not be "
                "rewritten. Reconcile that ref manually; no caller checkout "
                "synchronization is claimed.",
            )
    result = run_local_git(repo_root, "branch", "-f", "main", "origin/main")
    if result.returncode == 0:
        return _SyncLocalMainResult(True)
    return _SyncLocalMainResult(
        False,
        "Could not sync local main automatically: updating the non-current local main ref "
        "failed; local main was left untouched. Inspect the ref and synchronize it manually.",
    )


def sync_local_main(
    repo_root: Path, *, git_auth: GitHubGitAuth | None = None,
) -> bool:
    """Bring the caller's local ``main`` up to date with ``origin/main``.

    The historical public API remains a boolean. The CLI uses the private
    per-call result helper so a false result is reported from the operation
    that produced it, rather than classified by a later checkout inspection.
    """
    return _sync_local_main_result(repo_root, git_auth=git_auth).ok


def run_child(
    workspace: ReleaseWorkspace, child_args: Sequence[str], *, verb: str = "release",
    project_names: Sequence[str] | None = None,
    credentials: CredentialHandoff | None = None,
    controller_identity: Mapping[str, str] | None = None,
) -> int:
    """Run a CMRU verb from the snapshot, preserving terminal output.

    Release children use the installed ``cmru`` executable. For CMRU's own
    release, prepend the candidate's source roots so that the code being shipped
    also owns its transaction, including Git transport authentication.

    A release caller also supplies its installed-wheel identity. The child
    checks that its wheel and installed-file hashes still match before any
    release plan or project gate can run.

    The publisher credential resolved by the parent reaches the child ONLY over
    a private inherited pipe (*credentials*): never argv, never a file in the
    worktree. Without *credentials* the child receives no handoff and fails
    closed instead of reading a secret file from its own root.
    """
    env = os.environ.copy()
    env.pop(CREDENTIAL_FD_ENV, None)
    env.pop(CREDENTIAL_STATE_ENV, None)
    env[CHILD_ENV] = "1"
    env[BRANCH_ENV] = workspace.branch
    env[BASE_ENV] = workspace.base
    if workspace.workspace_id:
        env["CMRU_WORKSPACE_ID"] = workspace.workspace_id
    env["CMRU_WORKSPACE_PATH"] = str(workspace.path)
    env["CMRU_SOURCE_GIT_ROOT"] = str(workspace.repo_root)
    if controller_identity is not None:
        try:
            version = controller_identity["version"]
            wheel_sha256 = controller_identity["wheel_sha256"]
            files_sha256 = controller_identity["distribution_sha256"]
        except KeyError as exc:
            raise RuntimeError(
                "release controller identity is incomplete before child launch"
            ) from exc
        if (
            not isinstance(version, str)
            or not version
            or not isinstance(wheel_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", wheel_sha256) is None
            or not isinstance(files_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", files_sha256) is None
        ):
            raise RuntimeError("release controller identity is malformed before child launch")
        env[RELEASE_CONTROLLER_VERSION_ENV] = version
        env[RELEASE_CONTROLLER_WHEEL_SHA256_ENV] = wheel_sha256
        env[RELEASE_CONTROLLER_FILES_SHA256_ENV] = files_sha256
    if project_names is not None:
        env["CMRU_TRANSACTION_PROJECTS"] = ",".join(project_names)
        candidate_cmru = workspace.path / "cmru" / "src"
        if "cmru" in project_names and (candidate_cmru / "cmru" / "cli.py").is_file():
            # D10: a self-release runs the candidate cmru against the
            # installed cli-extended wheel its floor names, never a candidate
            # source checkout of the library.
            source_roots = [
                candidate_cmru,
                workspace.path / "libraries" / "worktree" / "src",
            ]
            source_paths = [str(path) for path in source_roots if path.is_dir()]
            inherited = env.get("PYTHONPATH", "")
            if inherited:
                source_paths.extend(inherited.split(os.pathsep))
            env["PYTHONPATH"] = os.pathsep.join(source_paths)
    launcher = [
        internal_launcher(workspace.repo_root) or shutil.which("cmru") or "cmru"
    ]
    command = [*launcher, verb, *child_args]
    if credentials is None:
        return subprocess.run(command, cwd=workspace.path, env=env).returncode
    read_fd, write_fd = os.pipe()
    try:
        try:
            payload = encode_credentials(credentials)
            if os.write(write_fd, payload) != len(payload):
                raise RuntimeError("short write while handing off publisher credential")
        finally:
            os.close(write_fd)
        env[CREDENTIAL_FD_ENV] = str(read_fd)
        return subprocess.run(
            command, cwd=workspace.path, env=env, pass_fds=(read_fd,),
        ).returncode
    finally:
        os.close(read_fd)
