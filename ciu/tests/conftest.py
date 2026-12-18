"""Shared pytest fixtures for CIU's test suite.

Autouse env-scrubbing fixture (ciu-P13, CIU-57): this devcontainer's ambient
shell carries identity/policy environment variables left over from an
unrelated checkout (``REPO_ROOT``, ``PHYSICAL_REPO_ROOT``, ``REPO_NAME``,
``INSTANCE_ID``, ``DOCKER_NETWORK_INTERNAL``, ``PUBLIC_FQDN``) plus CIU's own
``CIU_EXIT_ON``/``CIU_KSM`` policy variables. Left ambiently set, these can
leak into any test that reads them (directly, or via e.g. ``workspace_env``
machine-identity resolution, ``warn_policy``'s env fallback, or
``governance.resolve_ksm_optin``'s ambient override), making a test's outcome
depend on the invoking shell OR on whichever earlier test in the same xdist
worker process last set the variable — rather than on that test's own
fixtures/monkeypatches.

``CIU_KSM`` (CIU-57) was missing from this list despite being a previously
hunted flake source (see CHANGES.md's own history of one-off ``CIU_KSM=off``
pins scattered across individual fixtures) — those were local patches on
individual flakes, not a fix of this fixture's actual coverage. Confirmed
live: ``test_absolute_governance_ksm_path_is_preserved_in_overlay``
(``test_ciu_composefile_branch109.py``) intermittently failed with
``KeyError: 'volumes'`` because ``resolve_ksm_optin`` reads ``CIU_KSM`` fresh
on every call and the test never pins it — a leaked ambient/leftover value
from another test in the same worker silently changed its outcome.

Scrub them before every test body runs, via ``monkeypatch`` rather than direct
``os.environ`` mutation: ``monkeypatch.delenv`` auto-restores the ambient value
after each test (including on failure), so nothing leaks across tests the way
a plain ``del os.environ[...]`` would. This fixture is function-scoped
(``monkeypatch`` itself is function-scoped) and autouse, so it runs before
every test body; a test's own ``monkeypatch.setenv``/``monkeypatch.delenv``
calls compose normally afterward, in fixture-then-test-body order.

Docker-network side-effect containment (ciu-P48, CIU-87)
--------------------------------------------------------
Two mechanisms, both defined below:

1. ``CIU_TEST_SUITE=1`` — the product-side gate. Set at conftest IMPORT time
   (so collection-time code and any ``ciu`` subprocess a test spawns inherit
   it) and re-asserted per test through ``monkeypatch`` (so a test that
   mutates it is restored afterwards, failures included).
2. ``_track_real_docker_networks`` — the autouse teardown net. It records the
   networks a test's own ``_ensure_network_exists``/
   ``_connect_devcontainer_to_network`` calls really created/joined, and
   releases exactly those. It is deliberately NOT a
   ``docker network ls --filter name=...`` sweep: this devcontainer is a
   SHARED host and other sessions have legitimate, concurrent, not-yet-torn-
   down networks of their own on it. A test's teardown may only ever touch
   what that same test created.

A test that must exercise the real gated path asks for the
``real_network_side_effects`` fixture, which lifts mechanism 1 for that test
only and leaves mechanism 2 armed.

Shared ``test-repo/`` serialization (ciu-P51, CIU-91/CIU-58)
-----------------------------------------------------------
``--dist loadfile`` keeps one FILE's tests on one worker but says nothing
about two different files, and ``test-repo/`` is one physical directory that
one test file renders into in place while three others copy out of. The
``ciu_test_repo_inplace`` / ``ciu_test_repo_reader`` marks and the autouse
``_serialize_shared_test_repo_access`` fixture below close that cross-worker
TOCTOU with an ``fcntl`` writer/reader lock; see that section's own comment
for why ``pytest.mark.xdist_group`` cannot be used here.

Direct-child guard opt-out (CIU-223) and estate test policy
-----------------------------------------------------------
The autouse ``_no_leftover_direct_children`` guard fails any test that leaves
a new direct child of pytest behind. A test whose contract legitimately
requires a child to outlive its body declares
``@pytest.mark.allow_direct_children``; the marker is registered in
``pytest_configure`` below and documented on the fixture itself. The guard
never signals or reaps a child, and the opted-out child must end within its
own bounded lifetime.

``estate_test_policy`` is loaded from this repository's source and runs in
``warn`` mode. It owns process/thread/fd leak enforcement across the suite;
the CIU-223 guard remains the narrower report-only direct-child check. A
process-signalling test declares ``requires_contained_cgroup`` and is
responsible for waiting on every child it starts.
"""
from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

import pytest


def _policy_source() -> Path:
    """Find estate_test_policy's source tree, including tests run from a copy."""
    project = Path(__file__).resolve().parents[1]
    cwd = Path.cwd().resolve()
    for root in (*project.parents, cwd, *cwd.parents):
        candidate = root / "libraries" / "test-policy" / "src"
        if (candidate / "estate_test_policy" / "plugin.py").is_file():
            return candidate.resolve()
    raise RuntimeError("cannot locate libraries/test-policy/src from ciu tests")


_POLICY_SRC = _policy_source()
sys.path.insert(0, str(_POLICY_SRC))

from estate_test_policy import policy as _estate_policy  # noqa: E402

_ORIGINAL_ESTATE_ANALYZE = _estate_policy.analyze_source

def _analyze_test_source(source: str, **kwargs):
    """Temporary shim for libraries/test-policy TP-18.

    TP-18 (controller files it): analyze_source fails on a method with column-0
    string-literal lines; remove the shim when it lands.
    """
    indent = source[: len(source) - len(source.lstrip())]
    normalized = "".join(
        line[len(indent):] if indent and line.startswith(indent) else line
        for line in source.splitlines(keepends=True)
    )
    return _ORIGINAL_ESTATE_ANALYZE(normalized, **kwargs)

_estate_policy.analyze_source = _analyze_test_source

# CIU-87. Captured at import time, before any test can `monkeypatch.setattr`
# `subprocess.run` (which several boundary tests do, on the shared module
# object). Teardown must reach the real daemon while a test's fake is
# installed, and must not append to a fake's recorded-argv list and break that
# test's own assertions.
_REAL_SUBPROCESS_RUN = subprocess.run

# The reviewed CLI catalog (docs/cli-review.toml, AC-17/AC-22): at collection the library's plugin
# fails the session unless every active catalog row links a collected test through
# ``@pytest.mark.cli_case``. A focused run of a few test files must pass ``--cli-case-partial``
# (the full gate and the full suite need no flag).
pytest_plugins = [
    "cli_extended.pytest_plugin",
    "pytester",
    "estate_test_policy.plugin",
]

CIU_TEST_SUITE_ENV = "CIU_TEST_SUITE"
_CIU_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def python_child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build a source-mode child env whose import paths survive a foreign cwd.

    Run-Gate's lane paths are relative to ``ciu/`` for the test runner. A child
    may run with a temporary checkout as cwd, so resolve inherited relative
    entries against this test file's project root before passing them on.
    """
    env = dict(os.environ if environ is None else environ)
    source_paths = (
        _CIU_PROJECT_ROOT / "src",
        _CIU_PROJECT_ROOT.parent / "cmru" / "src",
        _CIU_PROJECT_ROOT.parent / "libraries" / "worktree" / "src",
    )
    python_paths = [str(path.resolve()) for path in source_paths]
    for entry in env.get("PYTHONPATH", "").split(os.pathsep):
        if not entry:
            continue
        path = Path(entry)
        if not path.is_absolute():
            path = _CIU_PROJECT_ROOT / path
        python_paths.append(str(path.resolve()))
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(python_paths))
    return env

# Mechanism 1, at import time: collection-time module bodies and any `ciu`
# subprocess a test spawns both read os.environ, and neither sees a fixture.
os.environ[CIU_TEST_SUITE_ENV] = "1"


def _disable_git_auto_maintenance_in_env() -> None:
    """Turn git's automatic maintenance off for every git process the suite spawns.

    A git command that runs ``gc --auto`` or ``maintenance run --auto`` detaches a
    child that outlives the test; the test-policy plugin makes pytest the
    subreaper, so that child becomes a direct child of pytest and the CIU-223
    guard fails the test (observed with git 2.56.1). The settings travel as
    ``GIT_CONFIG_COUNT`` entries (appended after any the caller already set),
    never as a global git config.
    """
    count = int(os.environ.get("GIT_CONFIG_COUNT", "0") or "0")
    for offset, (key, value) in enumerate((("gc.auto", "0"), ("maintenance.auto", "false"))):
        os.environ[f"GIT_CONFIG_KEY_{count + offset}"] = key
        os.environ[f"GIT_CONFIG_VALUE_{count + offset}"] = value
    os.environ["GIT_CONFIG_COUNT"] = str(count + 2)


_disable_git_auto_maintenance_in_env()


def _ensure_ciu_distribution_metadata() -> None:
    """Give a source-mode run the installed-distribution metadata ``ciu`` resolves its version from.

    ``CliIdentity.resolve`` reads the version from the ``ciu`` distribution (and a build-time
    ``_version.py``) and, by design, never invents one. The gate's tester image installs
    cli-extended but NOT ciu (the tests import ``src``), so without this the CLI refuses to start
    (exit 3). A minimal ``.dist-info`` in a throwaway directory on ``sys.path`` -- and on
    ``PYTHONPATH``, so every ``ciu`` subprocess a test spawns resolves the same version -- stands in
    for the install. A real install (or an editable one) is left alone.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        version("ciu")
        return
    except PackageNotFoundError:
        pass
    import atexit
    import sys

    root = Path(tempfile.mkdtemp(prefix="ciu-test-dist-"))
    info = root / "ciu-0.0.0+tests.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: ciu\nVersion: 0.0.0+tests\n", encoding="utf-8"
    )
    sys.path.insert(0, str(root))
    pythonpath = python_child_env()["PYTHONPATH"]
    os.environ["PYTHONPATH"] = os.pathsep.join((str(root), pythonpath))
    atexit.register(shutil.rmtree, root, True)


_ensure_ciu_distribution_metadata()

_AMBIENT_ENV_VARS = (
    "REPO_ROOT",
    "PHYSICAL_REPO_ROOT",
    "REPO_NAME",
    "INSTANCE_ID",
    "DOCKER_NETWORK_INTERNAL",
    "PUBLIC_FQDN",
    "CIU_EXIT_ON",
    "CIU_KSM",
    # Set process-wide by the registered ``--log-prefix-time-short`` global; a leaked "1" would
    # prefix every later diagnostic with a wall-clock time.
    "CIU_LOG_PREFIX_TIME_SHORT",
)


# ---------------------------------------------------------------------------
# CIU-91 / CIU-58 — cross-worker serialization of the shared `test-repo/` tree
# ---------------------------------------------------------------------------
#
# `test-repo/` is BOTH the committed reference fixture and a tree several tests
# render INTO IN PLACE (`.gitignore`'s own comment: "ciu-P47. The integration
# suite generates into the committed test-repo/"). Two disjoint test FILES
# therefore share one physical directory:
#
#   * writers — `test_ciu_test_repo.py` renders `ciu.toml` / `ciu.toml.j2` /
#     `.ciu/` / `vol-*` directly into the committed stacks, and its
#     `_clean_stack_artifacts` `.unlink()`s those same paths as prep;
#   * readers — `test_ciu_render_selection_context.py`,
#     `test_spec_contracts.py` and `test_ciu_identity_cutover_ciu75.py` each
#     `shutil.copytree` a stack subtree OUT of that same directory into their
#     own `tmp_path`.
#
# `run-ciu-tests.py`'s `--dist loadfile` only keeps ONE FILE's tests on one
# worker; it says nothing about two different files. So a reader's
# `shutil.copytree` can have its `os.scandir` snapshot list `ciu.toml`, and a
# writer in a DIFFERENT worker process can unlink that file before the copy's
# own `copy_function` reaches it a few lines later — the confirmed CIU-91
# TOCTOU, observed as `shutil.Error: [Errno 2] No such file or directory`.
#
# **Why not `pytest.mark.xdist_group`** (CIU-91's own fix direction (b), first
# half): that marker is honoured ONLY by the `loadgroup` scheduler. Measured
# on this suite's own pinned pytest-xdist 3.8.0: four tests carrying the same
# `xdist_group` name landed on four DIFFERENT workers under `--dist loadfile`
# and on one worker under `--dist loadgroup` (`xdist/remote.py`'s group-suffix
# rewrite is guarded by `if config.getvalue("loadgroup")`). Moving the runner
# to `--dist loadgroup` would make every UNMARKED test its own work unit —
# i.e. plain `load` distribution — which is exactly the non-deterministic
# coverage split CIU-56 adopted `loadfile` to fix. So this uses direction
# (b)'s OTHER named alternative, a lock. It must be a FILESYSTEM lock rather
# than the "module-scoped lock" CIU-91's wording suggests: xdist workers are
# separate PROCESSES, so an in-process lock would serialize nothing.
#
# Readers take `LOCK_SH` and writers `LOCK_EX` on one lockfile keyed by the
# resolved `test-repo/` path, so readers never block each other and a writer
# never overlaps a reader. The lockfile lives in the system temp dir, not in
# the repo: `test-repo/` itself is forbidden fixture content, and a repo-root-
# keyed name still gives two DIFFERENT checkouts (or worktrees) their own
# independent locks while covering two concurrent pytest runs against the SAME
# checkout.
#
# Opt in with `@pytest.mark.ciu_test_repo_inplace` (writer) or
# `@pytest.mark.ciu_test_repo_reader` (reader) — both registered below, since
# neither is a pytest/xdist built-in. The lock is held for the whole test,
# which is what a writer needs anyway (`_clean_stack_artifacts` at the start,
# the render mid-body), and keeps the reader side to one decorator rather than
# threading a context manager through helpers that ~20 tests call.

_TEST_REPO_DIR = Path(__file__).resolve().parent.parent / "test-repo"

_TEST_REPO_INPLACE_MARK = "ciu_test_repo_inplace"
_TEST_REPO_READER_MARK = "ciu_test_repo_reader"
_NO_AUTO_CIU_ROOT_MARK = "ciu_no_auto_root"
_ALLOW_DIRECT_CHILDREN_MARK = "allow_direct_children"

# Most older engine/CLI tests build a temporary checkout by writing ciu.env
# and setting REPO_ROOT.  S1.1 deliberately stopped treating either as a root
# selector, so those fixtures need the committed marker as well.  Keep this
# compatibility aid scoped to the suites that exercise a CIU root; generic
# filesystem tests must not acquire a surprising extra file.
_CIU_ROOT_FIXTURE_FILES = frozenset({
    "test_ciu_clean_identity_project.py",
    "test_ciu_cli_luna_medium58.py",
    "test_ciu_config_model_layouts_eager.py",
    "test_ciu_deploy_deeper10.py",
    "test_ciu_engine_branch101.py",
    "test_ciu_engine_deep_remaining.py",
    "test_ciu_engine_deeper12.py",
    "test_ciu_engine_deeper15.py",
    "test_ciu_engine_deeper16.py",
    "test_ciu_engine_deeper17.py",
    "test_ciu_engine_deeper18.py",
    "test_ciu_engine_deeper2.py",
    "test_ciu_engine_deeper8.py",
    "test_ciu_engine_direct86.py",
    "test_ciu_engine_direct87.py",
    "test_ciu_engine_direct88.py",
    "test_ciu_engine_direct89.py",
    "test_ciu_engine_direct90.py",
    "test_ciu_engine_direct91.py",
    "test_ciu_engine_direct92.py",
    "test_ciu_engine_direct94.py",
    "test_ciu_engine_direct99.py",
    "test_ciu_engine_luna_medium97.py",
    "test_ciu_engine_remaining_boundaries.py",
    "test_ciu_engine_shared_infra.py",
    "test_ciu_engine_worktree_budget.py",
    "test_ciu_env_generate_ambient_identity.py",
    "test_ciu_env_generate_public_fqdn.py",
    "test_ciu_hook_persisted_secrets.py",
    "test_ciu_hooks_execution.py",
    "test_ciu_host_secrets.py",
    "test_ciu_identity_cutover_ciu75.py",
    "test_ciu_migration_check.py",
    "test_ciu_shipped.py",
    "test_ciu_ssh.py",
    "test_ciu_thin_deploy.py",
    "test_ciu_workspace_env_branch106.py",
    "test_ciu_workspace_env_deeper9.py",
    "test_ciu_workspace_env_luna_medium44.py",
    "test_ciu_workspace_env_luna_medium56.py",
    "test_ciu_worktree_lease.py",
    "test_ciu_worktree_lifecycle.py",
    "test_ciu_worktree_reap.py",
    "test_ciu_worktree_shared_infra.py",
    "test_physical_root_mount_table.py",
    "test_spec_contracts.py",
})


def _test_repo_lock_path() -> Path:
    digest = hashlib.sha256(str(_TEST_REPO_DIR).encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"ciu-test-repo-inplace-{digest}.lock"


def _hold_test_repo_lock(mode: int) -> Iterator[None]:
    """Hold *mode* (``fcntl.LOCK_SH``/``LOCK_EX``) on the shared lockfile."""
    lock_path = _test_repo_lock_path()
    # "a+" never truncates, so two workers racing to create the file cannot
    # clobber each other's open descriptor mid-flight.
    handle = open(lock_path, "a+")  # noqa: SIM115 — released in the finally below
    try:
        fcntl.flock(handle.fileno(), mode)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{_TEST_REPO_INPLACE_MARK}: this test MUTATES the shared, committed "
        "test-repo/ tree in place (CIU-91/CIU-58) — hold the cross-worker "
        "exclusive lock for its whole body.",
    )
    config.addinivalue_line(
        "markers",
        f"{_TEST_REPO_READER_MARK}: this test WALKS/COPIES the shared, "
        "committed test-repo/ tree out of place (CIU-91/CIU-58) — hold the "
        "cross-worker shared lock for its whole body.",
    )
    config.addinivalue_line(
        "markers",
        f"{_NO_AUTO_CIU_ROOT_MARK}: this test intentionally exercises a "
        "temporary tree without the default CIU root marker.",
    )
    config.addinivalue_line(
        "markers",
        f"{_ALLOW_DIRECT_CHILDREN_MARK}: this test intentionally leaves a "
        "direct child of pytest behind (CIU-223); the child must have its "
        "own bounded lifetime and must never be signalled.",
    )
    config.addinivalue_line(
        "markers",
        "os_integration: requires the registered tester-unified lane and its isolated Docker daemon.",
    )
    config.addinivalue_line(
        "markers",
        "real_clean_guard: keep the real engine.guard_clean_stack (CIU-141); every other "
        "test gets a no-op so `ciu clean` unit tests never query a real Docker daemon.",
    )


def _read_process_stat(pid: int) -> tuple[str, str, int, int] | None:
    """Read ``(comm, state, ppid, starttime)`` for *pid*, or None when it is gone."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    head, separator, tail = text.rpartition(")")
    if not separator:
        return None
    fields = tail.split()
    if len(fields) <= 19:
        return None
    try:
        return head.partition("(")[2], fields[0], int(fields[1]), int(fields[19])
    except ValueError:
        return None


def _direct_children() -> dict[tuple[int, int], tuple[str, str]]:
    """Return this process's direct children, zombies included, keyed by pid/starttime."""
    task_root = f"/proc/{os.getpid()}/task"
    try:
        tasks = os.listdir(task_root)
    except OSError as exc:
        raise RuntimeError(
            "the leftover-child guard requires Linux /proc; "
            f"cannot enumerate {task_root}: {exc}"
        ) from exc
    found: dict[tuple[int, int], tuple[str, str]] = {}
    readable = False
    for task in tasks:
        try:
            with open(
                os.path.join(task_root, task, "children"), encoding="utf-8"
            ) as handle:
                child_pids = handle.read().split()
        except OSError:
            continue
        readable = True
        for child_pid in child_pids:
            try:
                pid = int(child_pid)
            except ValueError:
                continue
            stat = _read_process_stat(pid)
            if stat is not None and stat[2] == os.getpid():
                found[(pid, stat[3])] = (stat[0], stat[1])
    if not readable:
        raise RuntimeError(
            f"the leftover-child guard cannot read any {task_root}/*/children file"
        )
    return found


def _child_cmdline(pid: int) -> str:
    """Return *pid*'s command line for a failure message, or ``<unavailable>``."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            raw = handle.read()
    except OSError:
        return "<unavailable>"
    text = raw.replace(b"\0", b" ").strip().decode("utf-8", errors="replace")
    return text or "<empty; zombie or kernel process>"


def _leftover_child_descriptions(
    before: set[tuple[int, int]],
) -> list[str]:
    """Describe direct children not present in *before*, without signalling them."""
    leaked = []
    for (pid, starttime), (comm, state) in _direct_children().items():
        if (pid, starttime) in before:
            continue
        leaked.append(
            f"pid {pid} state {state} comm {comm!r} "
            f"cmdline {_child_cmdline(pid)!r}"
        )
    return leaked


@pytest.fixture(autouse=True)
def _no_leftover_direct_children(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """Fail a test that leaves a new direct child of pytest behind (CIU-223).

    Assay makes the pytest leader its child subreaper, so a daemonised git
    maintenance child becomes direct when pytest is judged. This guard
    deliberately only reports and never signals: the test must wait for
    whatever it starts. A test that intentionally leaves a child outlives the
    test body declares ``@pytest.mark.allow_direct_children``; the marker is
    registered in ``pytest_configure``.
    """
    if request.node.get_closest_marker(_ALLOW_DIRECT_CHILDREN_MARK) is not None:
        yield
        return
    before = set(_direct_children())
    yield
    leaked = _leftover_child_descriptions(before)
    if leaked:
        pytest.fail(
            "the test left direct child process(es) of pytest behind: "
            + "; ".join(leaked),
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _no_real_docker_in_clean_one_shot_guard(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`action_clean` evaluates the one-shot guard before removing anything; its
    `docker ps` query must not reach a real daemon from unit tests."""
    if request.node.get_closest_marker("real_clean_guard") is not None:
        return
    from ciu import engine

    monkeypatch.setattr(engine, "guard_clean_stack", lambda *_a, **_k: None)


@pytest.fixture(autouse=True)
def _serialize_shared_test_repo_access(request: pytest.FixtureRequest) -> Iterator[None]:
    """Serialize marked tests against the one on-disk ``test-repo/`` tree.

    A writer's exclusive lock outranks a reader's shared one when a test
    somehow carries both marks — the writer's own mutations are the thing that
    must not be observed half-applied.

    **Self-deadlock hazard, verified live (ciu-P51 adversarial review):** this
    covers the mark+mark case, but NOT a test that carries
    ``@pytest.mark.ciu_test_repo_inplace`` (this fixture, autouse, acquires
    ``LOCK_EX``) while ALSO requesting the ``shared_test_repo_read_lock``
    fixture directly (a second, independent ``LOCK_SH`` acquisition). Both
    locks are held by the SAME process on separate file descriptors —
    ``fcntl`` locking is per-process/per-fd, not reentrant — so the second
    acquisition blocks on the first FOREVER (measured: ``LOCK_NB`` on that
    combination raises immediately rather than granting, confirming the
    would-be blocking call never returns). No test currently does this. If
    you ever need both a writer mark and the read-lock fixture on one test,
    do NOT request ``shared_test_repo_read_lock`` — the ``LOCK_EX`` this
    fixture already holds covers reads too (exclusive subsumes shared).
    """
    if request.node.get_closest_marker(_TEST_REPO_INPLACE_MARK) is not None:
        yield from _hold_test_repo_lock(fcntl.LOCK_EX)
    elif request.node.get_closest_marker(_TEST_REPO_READER_MARK) is not None:
        yield from _hold_test_repo_lock(fcntl.LOCK_SH)
    else:
        yield


@pytest.fixture
def shared_test_repo_read_lock() -> Iterator[None]:
    """Explicitly-requested form of the ``ciu_test_repo_reader`` mark.

    Same shared lock, for the case where the copy out of ``test-repo/`` lives
    in a FIXTURE rather than in a test body: a fixture cannot carry a mark, and
    listing this as one of its own parameters is both shorter and harder to
    forget than decorating every test that happens to request that fixture.
    """
    yield from _hold_test_repo_lock(fcntl.LOCK_SH)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    """CIU-192: no test may leak a process-environment change to the next one.

    ``bootstrap_workspace_env`` (and a few tests that assign ``os.environ[...]``
    directly) write identity/machine facts into the process environment on
    purpose, so any test that drives a verb used to leave them behind for
    whichever test the xdist worker ran next. ``--dist loadfile`` hands files to
    workers nondeterministically, so a later test saw an environment that
    depended on scheduling (a leaked empty ``USER_UID`` made a real
    ``ciu env generate`` write an empty ``container_uid``, which then failed the
    release gate with "Missing required workspace environment variables:
    CONTAINER_UID" in only some runs). Wrapping the WHOLE protocol (fixture
    setup and teardown included) snapshots before the first fixture and restores
    after the last, so it composes with every ``monkeypatch`` undo.
    """
    before = dict(os.environ)
    try:
        yield
    finally:
        if dict(os.environ) != before:
            os.environ.clear()
            os.environ.update(before)


@pytest.fixture(autouse=True)
def _scrub_ambient_identity_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear ambient identity/policy env vars before each test body runs."""
    for name in _AMBIENT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _absolute_pythonpath_for_child_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep CIU source imports stable when a product child changes its cwd."""
    monkeypatch.setenv("PYTHONPATH", python_child_env()["PYTHONPATH"])


@pytest.fixture(autouse=True)
def _default_docker_gid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep ordinary tests independent of the host Docker group and socket.

    CIU-160 split this into two consumers, and an ordinary test must be pinned
    on BOTH: the environment value (`DOCKER_GID`) is what hostdir and secret
    ownership, the TLS probe and the compose environment read, and the
    DERIVATION is what `ciu env generate` calls to compute it. Pinning only the
    environment value would let generation stat a socket the test host may or
    may not have — the exact host-dependence this fixture exists to remove.

    The pinned value is this process's OWN group, never an arbitrary
    "docker-looking" number. Ownership is not just a string here: the hostdir
    and secret steps chown to `CONTAINER_UID:DOCKER_GID`, and
    `_hostdir_needs_privileged_ownership` sends anything the process could not
    set itself to `privileged_fs_op`, the one-shot `alpine` root helper. That
    helper needs TWO host facts an ordinary test must not depend on — a loaded
    slice named by `CGROUP_PARENT_DEV_INTERACTIVE` (absent in the registered
    gate container by design, and CIU-230 gives it no fallback) and a reachable
    daemon (absent from the gate image) — so a foreign gid turns every ordinary
    pipeline test into a privileged-chown test. A gid the process owns keeps
    that chown a no-op, which is what this suite did before CIU-160 removed the
    environment input.

    Tests of the derivation itself put the real function back with
    `monkeypatch.setattr(workspace_env, "_detect_docker_gid", _REAL_...)`
    (each such module captures it at import, before any fixture runs); tests of
    the detection *contract* clear or set the environment value themselves.
    """
    from ciu import workspace_env

    own_gid = str(os.getgid())
    monkeypatch.setenv("DOCKER_GID", own_gid)
    monkeypatch.setattr(workspace_env, "_detect_docker_gid", lambda: own_gid)


@pytest.fixture(autouse=True)
def _default_cgroup_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    """CIU-194: governance's cgroup parent is pinned, never read from the runner.

    ``resolve_cgroup_parent`` falls back to ``$CGROUP_PARENT_DEV_BACKGROUND``,
    which a devcontainer injects but a gate container only has when the launcher
    forwards it. Tests that reach governance without configuring a parent used to
    pass only through an ``os.environ`` leak from an earlier test (removed by
    CIU-192). Tests of the missing-parent refusal ``delenv`` it explicitly.
    """
    monkeypatch.setenv("CGROUP_PARENT_DEV_BACKGROUND", "dev-background.slice")


@pytest.fixture(autouse=True)
def _no_ambient_own_container(monkeypatch: pytest.MonkeyPatch) -> None:
    """CIU-176: tests never read the real cockpit's own container id."""
    from ciu import workspace_env

    monkeypatch.setattr(workspace_env, "_own_container_id", lambda: "")


@pytest.fixture(autouse=True)
def _ciu_test_suite_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-assert the CIU-87 product-side gate for every test body.

    The import-time assignment above already covers collection and spawned
    subprocesses; this restores the value after any test that changes it —
    including ``real_network_side_effects``, which deletes it on purpose.
    """
    monkeypatch.setenv(CIU_TEST_SUITE_ENV, "1")


@pytest.fixture(autouse=True)
def _adapt_legacy_ciu_root_fixtures(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """Give legacy temporary CIU roots the now-required committed marker."""
    filename = Path(str(request.node.fspath)).name
    if filename not in _CIU_ROOT_FIXTURE_FILES:
        return
    if request.node.get_closest_marker(_NO_AUTO_CIU_ROOT_MARK) is not None:
        return
    (tmp_path / "ciu.global.defaults.toml.j2").touch()


Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def docker_cli_available() -> bool:
    """True when a ``docker`` client binary is on PATH (CIU-87).

    Teardown never *needs* Docker: a suite run on a host without the client
    cannot have created a network in the first place.
    """
    return shutil.which("docker") is not None


def run_docker(argv: list[str], *, runner: Optional[Runner] = None):
    """Run ``docker <argv>`` for teardown purposes, never raising (CIU-87).

    ``runner`` is the injection seam the unit tests drive; production teardown
    uses the import-time-captured real :func:`subprocess.run`.
    """
    real = runner or _REAL_SUBPROCESS_RUN
    try:
        return real(
            ["docker", *argv], capture_output=True, text=True, check=False
        )
    except OSError:  # docker vanished mid-run; nothing to clean up by hand
        return subprocess.CompletedProcess(["docker", *argv], 1, "", "")


def network_exists(name: str, *, runner: Optional[Runner] = None) -> bool:
    """Whether Docker currently knows a network called *name* (CIU-87)."""
    return run_docker(["network", "inspect", name], runner=runner).returncode == 0


def network_has_container(
    name: str, container: str, *, runner: Optional[Runner] = None
) -> bool:
    """Whether *container* is currently attached to network *name* (CIU-87).

    The membership half of the tracker's "did THIS call cause it?" rule. An
    unnamed cockpit, an absent network and an unreachable daemon all answer
    False — teardown may act only on a membership it positively observed
    appearing, never on one it merely failed to rule out.
    """
    if not container:
        return False
    probe = run_docker(
        [
            "network", "inspect", name,
            "--format", "{{range .Containers}}{{.Name}} {{end}}",
        ],
        runner=runner,
    )
    return probe.returncode == 0 and container in probe.stdout.split()


def release_test_network(
    name: str,
    container: str,
    *,
    remove: bool,
    runner: Optional[Runner] = None,
) -> list[list[str]]:
    """Undo one test's Docker-network side effects (CIU-87).

    Mirrors the order the product's own teardown uses (``deploy.py`` /
    ``worktree.py``): DISCONNECT the cockpit first, then remove the network —
    the daemon refuses to remove a network a container is still joined to,
    which is exactly why the leak was permanent. Both steps tolerate "already
    gone"; *remove* is False for a network the test merely joined and did not
    create, so a pre-existing network is never destroyed.

    Returns the argv actually issued (for the unit tests that pin the order).
    """
    issued: list[list[str]] = []
    if container:
        issued.append(["network", "disconnect", "-f", name, container])
        run_docker(issued[-1], runner=runner)
    if remove:
        issued.append(["network", "rm", name])
        run_docker(issued[-1], runner=runner)
    return issued


class NetworkSideEffectTracker:
    """Ledger of the Docker networks ONE test really created and joined.

    Kept as a plain object rather than fixture-local closures so its rules are
    directly assertable (``tests/tests/test_ciu87_network_side_effect_gate.py``
    drives it with fakes): "register a side effect only when THIS call is what
    caused it" is the whole difference between a surgical teardown and a
    blanket sweep that would eat a co-tenant's live network.

    Both ledgers obey that rule symmetrically, via a before/after observation
    of the daemon: ``created`` needs the network to have come into existence
    across the call, ``joined`` needs the cockpit's membership to have
    appeared across it. The membership half was NOT observation-gated in the
    first cut of this fixture (ciu-P48 review B1) — it recorded every name the
    product was ASKED to connect, so a boundary test that fully mocked
    ``subprocess.run`` and merely NAMED a network still had teardown issue a
    real ``docker network disconnect -f`` against the live daemon. That is the
    precise shared-host hazard this whole fixture exists to prevent, reached
    from the inside.
    """

    def __init__(
        self,
        *,
        exists: Callable[[str], bool],
        attached: Callable[[str], bool],
        suppressed: Callable[[], bool],
    ) -> None:
        self._exists = exists
        self._attached = attached
        self._suppressed = suppressed
        self.created: list[str] = []
        self.joined: list[str] = []

    def wrap_ensure(self, original: Callable[..., None]) -> Callable[..., None]:
        def _ensure(network_name: str, **kwargs: Any) -> None:
            if self._suppressed():
                return original(network_name, **kwargs)
            existed = self._exists(network_name)
            try:
                return original(network_name, **kwargs)
            finally:
                # A network that was already there belongs to whoever made it —
                # possibly another agent's live work on this shared host.
                if not existed and self._exists(network_name):
                    self.created.append(network_name)

        return _ensure

    def wrap_connect(self, original: Callable[[str], None]) -> Callable[[str], None]:
        def _connect(network_name: str) -> None:
            if self._suppressed():
                return original(network_name)
            attached = self._attached(network_name)
            try:
                return original(network_name)
            finally:
                # Same discipline as `wrap_ensure`, for the same reason: a
                # membership that did not appear across this call is not this
                # test's to undo. A pre-existing attachment belongs to whoever
                # made it, and a mocked seam creates no attachment at all.
                if not attached and self._attached(network_name):
                    self.joined.append(network_name)

        return _connect

    def release(
        self,
        container: str,
        *,
        releaser: Callable[..., object] = release_test_network,
    ) -> list[str]:
        """Undo the ledger. Networks merely JOINED are only disconnected;
        only networks this test CREATED are also removed."""
        names = list(dict.fromkeys([*self.joined, *self.created]))
        for name in names:
            releaser(name, container, remove=name in self.created)
        return names


@pytest.fixture(autouse=True)
def _track_real_docker_networks(monkeypatch: pytest.MonkeyPatch):
    """Release exactly the networks THIS test really created/joined (CIU-87).

    A yield-fixture, not an end-of-test call: the teardown half runs even when
    the test body raises, which is the failure mode a plain cleanup call in the
    test body would skip.

    The wrappers are pass-throughs while mechanism 1's gate is active (or on a
    host with no docker client), since the product code cannot then reach the
    daemon at all — the tracking cost is paid only by a test that deliberately
    opted out.

    Yields the tracker, so a test can assert on the ledger the teardown is
    about to act on (that is how the B1 regression above is pinned).

    The cockpit name is resolved ONCE here, before the test body can rewrite
    ``DEVCONTAINER_NAME``/``HOSTNAME``. A boundary test that sets a fictional
    cockpit name must not make the membership probe ask about a container that
    does not exist, and teardown must disconnect the same container the probe
    watched.
    """
    from ciu import workspace_env

    cockpit = workspace_env.detect_devcontainer_name()
    tracker = NetworkSideEffectTracker(
        exists=network_exists,
        attached=lambda name: network_has_container(name, cockpit),
        suppressed=lambda: (
            workspace_env._test_suite_gate_active() or not docker_cli_available()
        ),
    )
    monkeypatch.setattr(
        workspace_env,
        "_ensure_network_exists",
        tracker.wrap_ensure(workspace_env._ensure_network_exists),
    )
    monkeypatch.setattr(
        workspace_env,
        "_connect_devcontainer_to_network",
        tracker.wrap_connect(workspace_env._connect_devcontainer_to_network),
    )

    yield tracker

    if tracker.created or tracker.joined:
        tracker.release(cockpit)


@pytest.fixture
def real_network_side_effects(_ciu_test_suite_gate, monkeypatch: pytest.MonkeyPatch) -> None:
    """Opt this test OUT of the CIU-87 gate (mechanism 1).

    For the boundary tests whose whole subject IS the gated code — they drive
    it through a controlled ``subprocess.run``/``_docker_available`` seam, so
    no daemon is reached, but the gate would otherwise return before the
    behavior under test ran. ``_track_real_docker_networks`` stays armed for
    every one of them, per CIU-87's requirement that an opted-out test carry
    the teardown net.

    Depends on ``_ciu_test_suite_gate`` explicitly so the ordering is a stated
    fact rather than a property of pytest's autouse-first heuristic.
    """
    monkeypatch.delenv(CIU_TEST_SUITE_ENV, raising=False)


@pytest.fixture
def write_instance_facts():
    """Write a checkout's ``ciu.instance.generated.toml`` facts (CIU-75).

    The post-cutover stand-in for the many fixtures that used to fabricate a
    ``ciu.env``: since ciu 7.7.0 CIU reads instance identity ONLY from the
    ``[ciu.instance.generated]`` table — carried by its own file since ciu-P47
    — so a test that wants a directory to look like a provisioned CIU instance
    writes it here instead. Goes through the shipped writer
    (``write_generated_facts``) rather than hand-rolled TOML, so a fixture can
    never encode a file shape the product would not itself produce.

    Unspecified facts default to ``""`` — the same shape ``ciu env generate``
    writes for a fact it could not derive (an FQDN-less workspace).
    """
    from ciu.workspace_env import (
        GENERATED_FACTS_KEYS,
        MACHINE_FACT_ENV_KEYS,
        write_generated_facts,
    )

    def _write(ciu_root: Path | str, **facts: str) -> Path:
        payload = {key: "" for key in GENERATED_FACTS_KEYS}
        payload.update(facts)
        machine = {
            key: os.environ.get(env_key, "")
            for key, env_key in MACHINE_FACT_ENV_KEYS.items()
        }
        for key in ("container_uid", "container_gid", "docker_uid", "docker_gid"):
            machine[key] = machine[key] or "0"
        return write_generated_facts(Path(ciu_root), payload, machine_facts=machine)

    return _write
