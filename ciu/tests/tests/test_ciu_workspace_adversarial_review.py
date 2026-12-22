"""Adversarial witnesses for CIU's shared workspace adapter boundaries."""
from __future__ import annotations

import builtins
import subprocess
from subprocess import TimeoutExpired
from contextlib import contextmanager, nullcontext
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from ciu import composefile, workspace, workspace_env, worktree
from ciu.config_constants import GLOBAL_CONFIG_DEFAULTS


IDENTITY = {
    "repo_name": "repo",
    "instance_id": "abc123",
    "network": "repo-abc123-network",
    "physical_repo_root": "/host/repo",
    "repo_root": "/workspaces/repo",
    "public_fqdn": "repo.example",
}
MACHINE = {key: "value" for key in workspace_env.MACHINE_FACTS_KEYS}


def _fake_import_fallback(monkeypatch, module_name: str, loader):
    real_import = builtins.__import__
    first = True

    def import_once_missing(name, *args, **kwargs):
        nonlocal first
        if name == module_name and first:
            first = False
            raise ModuleNotFoundError(name)
        if name == module_name:
            return loader
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_once_missing)


def test_workspace_adapter_loader_uses_source_fallback(monkeypatch):
    fake = SimpleNamespace()
    monkeypatch.setitem(__import__("sys").modules, "worktree", fake)
    _fake_import_fallback(monkeypatch, "worktree", fake)
    assert workspace._shared() is fake


def test_workspace_adapter_loader_reports_missing_library(monkeypatch):
    real_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "worktree":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    monkeypatch.setattr(workspace.Path, "is_dir", lambda _path: False)
    with pytest.raises(ModuleNotFoundError, match="worktree"):
        workspace._shared()


def test_ciu_worktree_loader_uses_and_reports_source_fallback(monkeypatch):
    fake = SimpleNamespace()
    monkeypatch.setitem(__import__("sys").modules, "worktree", fake)
    _fake_import_fallback(monkeypatch, "worktree", fake)
    assert worktree._shared_worktree() is fake

    real_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "worktree":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    monkeypatch.setattr(worktree.Path, "is_dir", lambda _path: False)
    with pytest.raises(ModuleNotFoundError, match="worktree"):
        worktree._shared_worktree()


def test_root_context_namespace_and_explicit_root_refusal(tmp_path):
    context = workspace.RootContext(
        workspace=SimpleNamespace(workspace_id="w1"),
        ciu_root=tmp_path, ciu_root_offset=Path("."), root_instance_id="r1",
        physical_ciu_root=tmp_path,
    )
    assert context.root_namespace == "w1-r1"
    with pytest.raises(workspace.CiuWorkspaceError, match="missing"):
        workspace.resolve_ciu_root(tmp_path, root_folder=tmp_path / "missing")


def test_root_context_is_frozen_and_root_lock_is_reentrant_for_setup(
    tmp_path,
):
    context = workspace.RootContext(
        workspace=SimpleNamespace(
            workspace_id="w1", git_common_dir=tmp_path / ".git-common"
        ),
        ciu_root=tmp_path,
        ciu_root_offset=Path("."),
        root_instance_id="r1",
        physical_ciu_root=tmp_path,
    )
    with pytest.raises(FrozenInstanceError):
        context.root_instance_id = "changed"

    # The second admission must work after the first created the lock
    # directory.  A mutated ``exist_ok=True`` would fail here.
    with workspace.root_lock(context):
        pass
    with workspace.root_lock(context):
        pass


def test_instance_registry_scan_value_objects_are_frozen(tmp_path):
    problem = worktree._InstanceRecordProblem(
        record_path=tmp_path / "instance.json",
        worktree_path=tmp_path / "checkout",
        logical_name="demo",
        detail="invalid record",
    )
    scan = worktree._InstanceRegistryScan(records=(), problems=(problem,))

    with pytest.raises(FrozenInstanceError):
        problem.detail = "changed after scan"
    with pytest.raises(FrozenInstanceError):
        scan.problems = ()


def test_context_for_root_refuses_root_outside_discovered_git_family(monkeypatch, tmp_path):
    fake = SimpleNamespace(
        discover_git_context=lambda _root: (tmp_path / "git", tmp_path / ".git", "main", "a" * 40)
    )
    monkeypatch.setattr(workspace, "_shared", lambda: fake)
    with pytest.raises(workspace.CiuWorkspaceError, match="escapes Git root"):
        workspace.context_for_root(tmp_path / "nested")


def test_committed_root_and_marker_validation_fail_closed(monkeypatch, tmp_path):
    fail = subprocess.CompletedProcess([], 1, stdout="", stderr="bad ls-tree")
    monkeypatch.setattr(workspace.procutil, "run_cmd", lambda *args, **kwargs: fail)
    with pytest.raises(workspace.CiuWorkspaceError, match="cannot inspect"):
        workspace.discover_committed_roots(tmp_path)

    for result, message in (
        (subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"missing"), "cannot read"),
        (subprocess.CompletedProcess([], 0, stdout=b"[x]\x00", stderr=b""), "NUL byte"),
        (subprocess.CompletedProcess([], 0, stdout=b"\xff", stderr=b""), "not UTF-8"),
        (subprocess.CompletedProcess([], 0, stdout=b"# comment\n", stderr=b""), "no TOML table"),
    ):
        monkeypatch.setattr(workspace.procutil, "run_cmd", lambda *args, result=result, **kwargs: result)
        with pytest.raises(workspace.CiuWorkspaceError, match=message):
            workspace._validate_committed_marker(tmp_path, "HEAD", "ciu.global.defaults.toml.j2")


def test_git_reads_report_an_unanswered_query_as_a_failed_probe(monkeypatch, tmp_path):
    def timed_out(argv, **kwargs):
        raise TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(workspace.procutil, "run_cmd", timed_out)

    with pytest.raises(workspace.CiuWorkspaceError, match="did not answer within 30s"):
        workspace.discover_committed_roots(tmp_path)
    # The byte-preserving marker read has the same bound and keeps bytes:
    with pytest.raises(workspace.CiuWorkspaceError, match="cannot read marker"):
        workspace._validate_committed_marker(tmp_path, "HEAD", "marker.toml.j2")


def test_committed_root_errors_preserve_stderr_and_subprocess_contract(monkeypatch, tmp_path):
    result = subprocess.CompletedProcess(
        [], 1, stdout="stdout-detail", stderr="stderr-detail"
    )
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(workspace.procutil, "run_cmd", run)
    with pytest.raises(workspace.CiuWorkspaceError, match="stderr-detail"):
        workspace.discover_committed_roots(tmp_path)
    assert calls[0][1] == {
        "cwd": str(tmp_path.resolve()),
        "timeout": workspace._GIT_READ_TIMEOUT_SECONDS,
        "binary": False,
    }

    calls.clear()
    valid = subprocess.CompletedProcess([], 0, stdout=b"[ciu]\n", stderr=b"")
    monkeypatch.setattr(workspace.procutil, "run_cmd", lambda *args, **kwargs: valid)
    workspace._validate_committed_marker(
        tmp_path, "HEAD", "ciu.global.defaults.toml.j2"
    )
    # The marker is bytes until the explicit UTF-8 decode, and Git failures are
    # handled as data so the adapter can report its typed refusal.
    assert calls == []

    marker_calls = []

    def marker_run(*args, **kwargs):
        marker_calls.append((args, kwargs))
        return valid

    monkeypatch.setattr(workspace.procutil, "run_cmd", marker_run)
    workspace._validate_committed_marker(
        tmp_path, "HEAD", "ciu.global.defaults.toml.j2"
    )
    assert marker_calls[0][1] == {
        "cwd": str(tmp_path.resolve()),
        "timeout": workspace._GIT_READ_TIMEOUT_SECONDS,
        "binary": True,
    }


def test_tracked_blob_checks_both_git_type_outcomes(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workspace.procutil,
        "run_cmd",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, stdout="blob", stderr=""),
    )
    assert workspace._tracked_blob(tmp_path, "HEAD", "file") is True
    monkeypatch.setattr(
        workspace.procutil,
        "run_cmd",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 1, stdout="blob", stderr=""),
    )
    assert workspace._tracked_blob(tmp_path, "HEAD", "file") is False


def test_tracked_blob_preserves_binary_git_probe_contract(monkeypatch, tmp_path):
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess([], 0, stdout="blob", stderr="")

    monkeypatch.setattr(workspace.procutil, "run_cmd", run)
    assert workspace._tracked_blob(tmp_path, "HEAD", "file") is True
    assert calls[0][1] == {
        "cwd": str(tmp_path.resolve()),
        "timeout": workspace._GIT_READ_TIMEOUT_SECONDS,
        "binary": False,
    }


def test_root_names_and_identity_collision_are_distinct():
    same = SimpleNamespace(workspace_id="same", root_instance_id="same")
    different = SimpleNamespace(workspace_id="w", root_instance_id="r")
    assert workspace.root_identity_suffix("same", "same") == "same"
    assert workspace.root_identity_suffix("w", "r") == "w-r"
    assert workspace.root_runtime_names(same, stack="App_stack")["network"] == "ciu-same-network"
    assert workspace.root_runtime_names(different, stack="App_stack")["project"] == "ciu-w-r-app-stack"
    assert workspace_env._compute_network_name(
        Path("/repo"), workspace_id="w", root_instance_id="r"
    )["DOCKER_NETWORK_INTERNAL"] == "repo-w-r-network"
    first = SimpleNamespace(root_instance_id="short", physical_ciu_root=Path("/one"))
    second = SimpleNamespace(root_instance_id="short", physical_ciu_root=Path("/two"))
    with pytest.raises(workspace.CiuWorkspaceError, match="identity collision"):
        workspace.assert_root_identity_distinct([first, second])


def test_generated_facts_render_rejects_unknown_and_invalid_machine_values():
    with pytest.raises(workspace_env.WorkspaceEnvError, match="unknown keys"):
        workspace_env.render_generated_facts_block({**IDENTITY, "unexpected": "x"})
    with pytest.raises(workspace_env.WorkspaceEnvError, match="must be strings"):
        workspace_env.render_generated_facts_block({**IDENTITY, "repo_name": 3})
    with pytest.raises(workspace_env.WorkspaceEnvError, match="machine facts incomplete"):
        workspace_env.render_generated_facts_block(IDENTITY, {"env_type": "native"})
    with pytest.raises(workspace_env.WorkspaceEnvError, match="machine facts contain unknown"):
        workspace_env.render_generated_facts_block(IDENTITY, {**MACHINE, "other": "x"})
    with pytest.raises(workspace_env.WorkspaceEnvError, match="machine facts must be strings"):
        workspace_env.render_generated_facts_block(IDENTITY, {**MACHINE, "env_type": 3})


def test_machine_facts_rejects_missing_and_unknown_keys_together(monkeypatch, tmp_path):
    table = {"schema_version": 2, **MACHINE}
    table.pop(next(iter(MACHINE)))
    table["unexpected"] = "x"
    monkeypatch.setattr(
        workspace_env,
        "generated_facts_document",
        lambda _root: {"ciu": {"instance": {"machine": table}}},
    )
    with pytest.raises(workspace_env.WorkspaceEnvError, match="invalid"):
        workspace_env.read_generated_machine_facts(tmp_path)


@pytest.mark.parametrize(
    ("missing", "unknown", "diagnostic"),
    [(True, False, "missing="), (False, True, "unknown=")],
    ids=("missing-only", "unknown-only"),
)
def test_machine_facts_reject_each_invalid_key_axis_independently(
    monkeypatch, tmp_path, missing, unknown, diagnostic
):
    """Either defect must refuse on its own; testing both together masks OR→AND."""
    table = {"schema_version": 2, **MACHINE}
    if missing:
        table.pop(next(iter(MACHINE)))
    if unknown:
        table["unexpected"] = "x"
    monkeypatch.setattr(
        workspace_env,
        "generated_facts_document",
        lambda _root: {"ciu": {"instance": {"machine": table}}},
    )

    with pytest.raises(workspace_env.WorkspaceEnvError, match="invalid") as exc:
        workspace_env.read_generated_machine_facts(tmp_path)
    assert diagnostic in str(exc.value)


@pytest.mark.parametrize(
    "version",
    [True, False, 2.0, 3],
    ids=("true-is-not-int", "false-is-not-int", "float-is-not-int", "unsupported"),
)
def test_generated_facts_reader_rejects_invalid_schema_versions(
    monkeypatch, tmp_path, version
):
    """Reject bool/float impostors and unsupported integer schema versions."""
    table = {"schema_version": version, **IDENTITY}
    monkeypatch.setattr(
        workspace_env,
        "generated_facts_document",
        lambda _root: {"ciu": {"instance": {"generated": table}}},
    )

    with pytest.raises(workspace_env.WorkspaceEnvError, match="schema_version"):
        workspace_env.read_generated_facts(tmp_path)


@pytest.mark.parametrize(
    "version",
    [True, False, 2.0, 3],
    ids=("true-is-not-int", "false-is-not-int", "float-is-not-int", "unsupported"),
)
def test_machine_facts_reader_rejects_invalid_schema_versions(
    monkeypatch, tmp_path, version
):
    """Exercise the machine table reader whose type/version guards are distinct."""
    table = {"schema_version": version, **MACHINE}
    monkeypatch.setattr(
        workspace_env,
        "generated_facts_document",
        lambda _root: {"ciu": {"instance": {"machine": table}}},
    )

    with pytest.raises(workspace_env.WorkspaceEnvError, match="schema_version"):
        workspace_env.read_generated_machine_facts(tmp_path)


def test_identity_fallback_rejects_default_repair_and_handles_partial_identity(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(
        workspace,
        "_shared",
        lambda: SimpleNamespace(workspace_id_for_path=lambda _path: "derived"),
    )
    one_missing = workspace_env._compute_network_name(
        tmp_path, workspace_id="explicit", root_instance_id=None
    )
    other_missing = workspace_env._compute_network_name(
        tmp_path, workspace_id=None, root_instance_id="explicit"
    )
    assert one_missing["INSTANCE_ID"] == "derived"
    assert other_missing["INSTANCE_ID"] == "derived"

    monkeypatch.setattr(workspace_env, "seed_identity_env", lambda _root: {})
    monkeypatch.setattr(
        workspace_env,
        "generate_ciu_env",
        lambda *_args, **_kwargs: pytest.fail("default repair must be refused"),
    )
    with pytest.raises(workspace_env.WorkspaceEnvError, match="no complete"):
        workspace_env._seed_identity_or_repair(tmp_path, generated=False)


def test_compose_ksm_sources_require_a_logical_repo_root(tmp_path):
    stack = tmp_path / "stack"
    stack.mkdir()
    with pytest.raises(ValueError, match="repo_root is required for the builtin"):
        composefile.generate_overlay(
            stack, {}, [], compose_yaml_text="services:\n  app: {image: example}\n",
            governance={"enabled": True, "ksm_optin": "builtin"},
            repo_root=None, physical_root=tmp_path,
        )
    with pytest.raises(ValueError, match="repo_root is required for a relative"):
        composefile.generate_overlay(
            stack, {}, [], compose_yaml_text="services:\n  app: {image: example}\n",
            governance={"enabled": True, "ksm_optin": "hooks/ksm.so"},
            repo_root=None, physical_root=tmp_path,
        )


@pytest.mark.parametrize(
    ("parsed", "message"),
    [
        ({"ciu": "broken"}, "malformed"),
        ({"ciu": {"instance": {"machine": "broken"}}}, "is not a table"),
        ({"ciu": {"instance": {"machine": {"schema_version": 1}}}}, "schema_version"),
        ({"ciu": {"instance": {"machine": {"schema_version": 2, "other": "x"}}}}, "invalid"),
        ({"ciu": {"instance": {"machine": {"schema_version": 2, **{**MACHINE, "env_type": 3}}}}}, "not a string"),
    ],
)
def test_machine_facts_reader_rejects_malformed_documents(monkeypatch, tmp_path, parsed, message):
    monkeypatch.setattr(workspace_env, "generated_facts_document", lambda _root: parsed)
    with pytest.raises(workspace_env.WorkspaceEnvError, match=message):
        workspace_env.read_generated_machine_facts(tmp_path)


def test_machine_facts_reader_returns_empty_when_table_is_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(workspace_env, "generated_facts_document", lambda _root: {"ciu": {"instance": {}}})
    assert workspace_env.read_generated_machine_facts(tmp_path) == {}


def test_generate_env_does_not_swallow_git_failure_in_a_git_checkout(monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(workspace_env, "_detect_physical_repo_root", lambda _root: tmp_path)
    # This oracle is about Git error propagation; Docker identity is an
    # unrelated host fact and is absent in tester-unified.
    monkeypatch.setattr(workspace_env, "_detect_docker_gid", lambda: "999")
    monkeypatch.setattr(
        workspace,
        "_shared",
        lambda: SimpleNamespace(
            discover_git_context=lambda _root: (_ for _ in ()).throw(RuntimeError("git unavailable"))
        ),
    )
    with pytest.raises(workspace_env.WorkspaceEnvError, match="git unavailable") as raised:
        workspace_env.generate_ciu_env(tmp_path)
    assert isinstance(raised.value.__cause__, RuntimeError)


def test_atomic_facts_writer_supports_unmasked_mode(tmp_path):
    path = tmp_path / "facts"
    workspace_env._atomic_write_text(path, "value\n")
    assert path.read_text(encoding="utf-8") == "value\n"


def test_bootstrap_refuses_missing_machine_facts(monkeypatch, tmp_path):
    env_file = tmp_path / workspace_env.ENV_FILE_NAME
    env_file.write_text("export REPO_ROOT=/workspaces/repo\n")
    monkeypatch.setattr(workspace_env, "resolve_env_root", lambda *args: tmp_path)
    monkeypatch.setattr(workspace_env, "_seed_identity_or_repair", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_env, "read_generated_machine_facts", lambda _root: {})
    with pytest.raises(workspace_env.WorkspaceEnvError, match="no complete"):
        workspace_env.bootstrap_workspace_env(
            tmp_path, None, GLOBAL_CONFIG_DEFAULTS, False, False, []
        )


def _record(path: Path, *, offset: Path = Path("."), state: str = "allocating"):
    return worktree.WorktreeInstanceRecord(
        logical_name="demo", display_name="demo", branch="demo", git_worktree_path=path,
        ciu_root_offset=offset, created_at_utc="2026-01-01T00:00:00Z", base_ref="main",
        state=state,
    )


def test_shared_record_lookup_and_lease_sync_failures(monkeypatch, tmp_path):
    class SharedError(Exception):
        def __init__(self, message, category="other"):
            super().__init__(message)
            self.category = category

    shared = SimpleNamespace(
        WorkspaceError=SharedError,
        discover_git_context=lambda _path: (_ for _ in ()).throw(SharedError("not git", "git-error")),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    assert worktree._shared_record_for_checkout(tmp_path) is None
    shared.discover_git_context = lambda _path: (_ for _ in ()).throw(SharedError("bad", "other"))
    with pytest.raises(
        worktree.WorktreeError, match="cannot determine Git-family ownership.*bad"
    ) as caught:
        worktree._shared_record_for_checkout(tmp_path)
    assert isinstance(caught.value.__cause__, SharedError)
    monkeypatch.setattr(worktree, "_shared_record_for_checkout", lambda _path: (_ for _ in ()).throw(RuntimeError("lease write")))
    with pytest.raises(worktree.WorktreeError, match="could not update shared"):
        worktree._sync_shared_lease(tmp_path, None)


def test_finish_allocation_accepts_a_generic_git_worktree_without_ciu_marker(monkeypatch, tmp_path):
    record = _record(tmp_path)
    from worktree.core import WorkspaceRecord

    shared_record = WorkspaceRecord(
        workspace_id="generic", source_git_root=tmp_path,
        worktree_path=tmp_path, physical_worktree_path=tmp_path,
        git_common_dir=tmp_path / ".git", branch="demo", base_commit="a" * 40,
        purpose="ciu", state="ready", created_at_utc="2026-01-01T00:00:00Z",
    )
    shared = SimpleNamespace(
        read_record=lambda _path: shared_record,
        write_record=lambda _record: None,
        canonical_path=lambda path: Path(path),
        workspace_lock=lambda _common_dir: nullcontext(),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_git", _fake_git)
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda root: root)
    monkeypatch.setattr(workspace, "discover_committed_roots", lambda *_a, **_kw: ())
    written = []
    monkeypatch.setattr(worktree, "_write_instance_record", lambda value: written.append(value))
    workspace_context = SimpleNamespace(
        record_path=tmp_path / "neutral.json", physical_worktree_path=tmp_path,
        git_common_dir=tmp_path / ".git", base_commit="a" * 40,
    )
    ready = worktree._finish_allocation(
        tmp_path, record, checkout_required=False,
        workspace_context=workspace_context,
    )
    assert ready.state == "ready" and written[-1].state == "ready"


def _fake_git(args, *_rest, **_kwargs):
    """Answer commit lookups with a full SHA and report a pristine checkout.

    The first-allocation safety probe runs ``git status`` on the unpopulated
    linked checkout and expects no entries; every other call is a commit
    resolution.
    """
    if args and args[0] == "status":
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    return SimpleNamespace(returncode=0, stdout="a" * 40, stderr="")


def _create_setup(monkeypatch, tmp_path, *, roots, materialize=True, failure=None):
    primary = tmp_path / "primary"
    primary.mkdir()
    target = primary / ".worktrees" / "thing"
    generic = SimpleNamespace(
        workspace_id="generic", physical_worktree_path=target,
        record_path=tmp_path / "generic.json", git_common_dir=tmp_path / ".git",
    )
    from worktree.core import WorkspaceRecord
    shared_record = WorkspaceRecord(
        workspace_id="generic", source_git_root=primary, worktree_path=target,
        physical_worktree_path=target, git_common_dir=tmp_path / ".git",
        branch="thing", base_commit="a" * 40, purpose="ciu", state="ready",
        created_at_utc="2026-01-01T00:00:00Z",
        metadata={
            worktree._CIU_CHECKOUT_RESET_PHASE_METADATA: "not-started",
            "root_entries": [],
        },
    )

    def allocate(_source, allocated, **_kwargs):
        if materialize:
            for root in roots:
                relative = root.relative_to(primary)
                destination = allocated / relative
                destination.mkdir(parents=True, exist_ok=True)
                (destination / GLOBAL_CONFIG_DEFAULTS).write_text("[ciu]\n", encoding="utf-8")
        return generic

    shared_state = {"record": shared_record}
    shared = SimpleNamespace(
        physical_path=lambda path, **kwargs: Path(path),
        create_workspace=allocate,
        canonical_path=lambda path: Path(path),
        read_record=lambda _path: shared_state["record"],
        write_record=lambda record: shared_state.update(record=record),
        workspace_lock=lambda _common_dir: nullcontext(),
    )
    monkeypatch.setattr(worktree, "_allocation_lock", lambda _root: nullcontext())
    # CIU-247: this fake checkout carries no Git repository, so the judged
    # checkout's own HEAD cannot be enumerated; the allocation set is the
    # whole answer here (real-git fixtures in test_ciu_worktree.py and
    # test_ciu_247_nested_root_later_commit.py exercise that path).
    monkeypatch.setattr(
        worktree, "_own_checkout_committed_roots", lambda *_args: None
    )
    monkeypatch.setattr(worktree, "_ciu_root_offset", lambda _root: Path("."))
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda _root: primary)
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(worktree, "_ensure_record_is_excluded", lambda *_args: None)
    monkeypatch.setattr(worktree, "_branch_exists", lambda *_args: False)
    monkeypatch.setattr(worktree, "list_worktrees", lambda *_args: [])
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_write_instance_record", lambda _record: None)
    monkeypatch.setattr(worktree, "_write_worktree_overlay", lambda *_args: None)
    monkeypatch.setattr(worktree, "_git", _fake_git)
    monkeypatch.setattr(worktree, "_generate_env_in", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(worktree, "_runtime_identity", lambda _root: ("abc123", "net"))
    monkeypatch.setattr(worktree, "_check_runtime_collision", lambda *_args: None)
    monkeypatch.setattr(worktree, "_docker_network_exists", lambda _network: False)
    monkeypatch.setattr(workspace_env, "_detect_physical_repo_root", lambda _root: primary)
    monkeypatch.setattr(workspace, "discover_committed_roots", lambda *_args, **_kwargs: tuple(roots))
    monkeypatch.setattr(workspace, "context_for_root", lambda root, **kwargs: SimpleNamespace(
        root_instance_id=f"root-{root.name}", workspace_id="generic", physical_ciu_root=root
    ))
    monkeypatch.setattr(workspace, "assert_root_identity_distinct", lambda _contexts: None)
    monkeypatch.setattr(workspace, "root_lock", lambda _context: nullcontext())
    monkeypatch.setattr(workspace_env, "generate_ciu_env", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(workspace_env, "read_generated_facts", lambda _root: {"network": "net"})
    if failure is not None:
        monkeypatch.setattr(worktree, "_mark_recovery", lambda record, status: record)
    return primary, target, shared


def test_create_refuses_when_shared_allocation_fails(monkeypatch, tmp_path):
    shared = SimpleNamespace(create_workspace=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("allocator")))
    monkeypatch.setattr(worktree, "_allocation_lock", lambda _root: nullcontext())
    monkeypatch.setattr(worktree, "_ciu_root_offset", lambda _root: Path("."))
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda root: root)
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(worktree, "_ensure_record_is_excluded", lambda *_args: None)
    monkeypatch.setattr(worktree, "_branch_exists", lambda *_args: False)
    monkeypatch.setattr(worktree, "list_worktrees", lambda *_args: [])
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_git", _fake_git)
    with pytest.raises(worktree.WorktreeError, match="shared workspace allocation failed"):
        worktree.create(tmp_path, "demo", path=tmp_path / ".worktrees" / "demo")


def test_legacy_record_migration_wraps_shared_adoption_failure(monkeypatch, tmp_path):
    class SharedError(Exception):
        category = "workspace-error"

    shared = SimpleNamespace(
        WorkspaceError=SharedError,
        adopt_workspace=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            SharedError("adoption refused")
        ),
    )
    record = SimpleNamespace(
        git_worktree_path=tmp_path / "checkout",
        logical_name="legacy",
        ciu_root_offset=Path("."),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_shared_record_for_checkout", lambda _path: None)
    monkeypatch.setattr(worktree, "_physical_workspace_target", lambda *_args: tmp_path / "physical")
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda _root: tmp_path)
    with pytest.raises(worktree.WorktreeError, match="adopt CIU checkout into shared workspace lifecycle"):
        worktree._ensure_shared_record(tmp_path, record)


def test_legacy_record_migration_preserves_shared_record_metadata(monkeypatch, tmp_path):
    captured = {}
    shared = SimpleNamespace(
        WorkspaceError=RuntimeError,
        adopt_workspace=lambda *args, **kwargs: captured.update(kwargs) or "shared",
    )
    record = SimpleNamespace(
        git_worktree_path=tmp_path / "checkout",
        logical_name="legacy",
        ciu_root_offset=Path("nested"),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_shared_record_for_checkout", lambda _path: None)
    monkeypatch.setattr(
        worktree, "_physical_workspace_target", lambda *_args: tmp_path / "physical"
    )
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda _root: tmp_path)

    assert worktree._ensure_shared_record(tmp_path, record) == "shared"
    assert captured["metadata"] == {"ciu_root_offset": "nested", "legacy_record": True}


def test_create_refuses_a_committed_root_marker_that_did_not_materialize(monkeypatch, tmp_path):
    primary, _target, _shared = _create_setup(monkeypatch, tmp_path, roots=[tmp_path / "primary"], materialize=False)
    with pytest.raises(worktree.WorktreeError, match="did not materialize"):
        worktree.create(tmp_path, "demo", path=primary / ".worktrees" / "thing")


def test_create_records_all_nested_roots_before_returning_ready(monkeypatch, tmp_path):
    _primary, target, _shared = _create_setup(
        monkeypatch, tmp_path, roots=[tmp_path / "primary" / "nested"]
    )
    writes = []
    resolved_bases = []
    persist_record = _shared.write_record

    def write_record(record):
        # Keep the fake store coherent: later read-modify-write snapshots
        # (reset phase, ready snapshot) must see earlier root entries.
        writes.append(record)
        persist_record(record)

    _shared.write_record = write_record
    original_instance_writer = worktree._write_instance_record

    def write_instance_record(record):
        if record.state == "ready":
            assert writes
            assert writes[-1].metadata["root_entries"]
        original_instance_writer(record)

    # This oracle checks the actual persistence ordering, not only the final
    # values returned after create has already completed.
    monkeypatch.setattr(worktree, "_write_instance_record", write_instance_record)
    monkeypatch.setattr(
        workspace, "discover_committed_roots",
        lambda _root, *, base: resolved_bases.append(base) or (
            tmp_path / "primary" / "nested",
        ),
    )
    ready = worktree.create(tmp_path, "demo", base="moving-main", path=target)
    assert ready.state == "ready"
    assert resolved_bases == ["a" * 40]
    entries = writes[-1].metadata["root_entries"]
    assert [entry["offset"] for entry in entries] == ["nested"]


def test_committed_root_entries_requires_shared_context(tmp_path):
    record = _record(tmp_path)
    with pytest.raises(worktree.WorktreeError, match="without its shared workspace record"):
        worktree._committed_root_entries(
            tmp_path, record, None, prepare=False, persist=False,
            allocation_commit="a" * 40,
        )


def test_committed_root_entries_checks_selected_root_and_optional_hooks(
    monkeypatch, tmp_path
):
    primary = tmp_path / "primary"
    primary.mkdir()
    (primary / GLOBAL_CONFIG_DEFAULTS).write_text("[ciu]\n", encoding="utf-8")
    record = _record(primary)
    shared_context = SimpleNamespace(
        physical_worktree_path=primary,
        record_path=tmp_path / "workspace.json",
        git_common_dir=tmp_path / ".git",
    )
    root_context = SimpleNamespace(
        root_instance_id="root-one", workspace_id="workspace-one",
    )
    monkeypatch.setattr(worktree, "primary_worktree_root", lambda _root: primary)
    monkeypatch.setattr(
        workspace, "discover_committed_roots", lambda *_args, **_kwargs: ()
    )
    with pytest.raises(worktree.WorktreeError, match="selected CIU root .* is absent"):
        worktree._committed_root_entries(
            tmp_path, record, shared_context, prepare=True, persist=False,
            allocation_commit="a" * 40,
            preflight_selected_root=lambda: None,
        )

    monkeypatch.setattr(
        workspace, "discover_committed_roots", lambda *_args, **_kwargs: (primary,)
    )
    monkeypatch.setattr(
        workspace, "context_for_root", lambda *_args, **_kwargs: root_context
    )
    monkeypatch.setattr(workspace, "assert_root_identity_distinct", lambda _roots: None)
    monkeypatch.setattr(workspace, "root_lock", lambda _context: nullcontext())
    monkeypatch.setattr(
        workspace, "_shared", lambda: SimpleNamespace(canonical_path=lambda path: path)
    )
    monkeypatch.setattr(workspace_env, "read_generated_facts", lambda _root: {
        "network": "network-one",
    })
    monkeypatch.setattr(worktree, "_write_committed_root_entries", lambda *_args: None)

    entries, verified = worktree._committed_root_entries(
        tmp_path, record, shared_context, prepare=True, persist=False,
        allocation_commit="a" * 40,
    )
    assert entries[0]["offset"] == "."
    assert verified is None

    entries, verified = worktree._committed_root_entries(
        tmp_path, record, shared_context, prepare=False, persist=True,
        allocation_commit="a" * 40,
    )
    assert entries[0]["network"] == "network-one"
    assert verified is True


def test_finish_allocation_refuses_selected_root_without_preflight_identity(
    monkeypatch, tmp_path
):
    _primary, target, _shared = _create_setup(
        monkeypatch, tmp_path, roots=[tmp_path / "primary"], failure=True
    )
    marker_checks = iter([False, True, True])
    monkeypatch.setattr(
        worktree, "_ciu_root_marker_present", lambda _root: next(marker_checks)
    )
    with pytest.raises(
        worktree.WorktreeError, match="selected root identity preflight did not complete"
    ):
        worktree.create(tmp_path, "demo", path=target)
    assert list(marker_checks) == []


def test_adopted_full_sha_is_the_allocation_target_and_moved_head_refuses(
    monkeypatch, tmp_path
):
    record = replace(
        _record(tmp_path, state="recovery-required"), base_ref="b" * 40
    )
    context = SimpleNamespace(base_commit="a" * 40)
    monkeypatch.setattr(worktree, "_git", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout="b" * 40, stderr=""
    ))
    assert worktree._allocated_commit_sha(
        record, context, require_current_head=True
    ) == "b" * 40

    monkeypatch.setattr(worktree, "_git", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout="c" * 40, stderr=""
    ))
    with pytest.raises(worktree.WorktreeError, match="HEAD moved from recorded allocation commit"):
        worktree._allocated_commit_sha(
            record, context, require_current_head=True
        )


def test_allocated_commit_refuses_invalid_in_memory_fork_point(monkeypatch, tmp_path):
    """A value that bypassed record parsing still cannot be certified."""
    record = replace(_record(tmp_path), fork_point_sha="not-a-full-sha")
    monkeypatch.setattr(
        worktree,
        "_git",
        lambda *_args, **_kwargs: pytest.fail("invalid saved value must not read Git"),
    )
    with pytest.raises(
        worktree.WorktreeError,
        match="allocation commit is unavailable from both",
    ):
        worktree._allocated_commit_sha(record, SimpleNamespace(base_commit="a" * 40))


def test_ready_record_refuses_to_infer_allocation_commit_from_a_moved_head(
    monkeypatch, tmp_path
):
    record = replace(_record(tmp_path, state="ready"), base_ref="main")
    workspace_context = SimpleNamespace(base_commit="a" * 40)
    writes = []
    monkeypatch.setattr(worktree, "_allocation_lock", lambda _root: nullcontext())
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args: record)
    monkeypatch.setattr(
        worktree, "_ensure_shared_record", lambda *_args: workspace_context
    )
    monkeypatch.setattr(worktree, "_write_instance_record", writes.append)
    monkeypatch.setattr(worktree, "_git", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stdout="b" * 40, stderr=""
    ))
    with pytest.raises(worktree.WorktreeError, match="HEAD moved from recorded allocation commit"):
        worktree.ensure(tmp_path, "demo")
    assert [item.state for item in writes] == ["allocating", "recovery-required"]
    assert writes[-1].recovery_status == "env-generation-failed"


def test_finish_allocation_requires_shared_context_to_certify_ready(tmp_path):
    record = worktree.WorktreeInstanceRecord(
        logical_name="demo", display_name="demo", branch="demo",
        git_worktree_path=tmp_path, ciu_root_offset=Path("."),
        created_at_utc="2026-01-01T00:00:00Z", base_ref="main", state="allocating",
    )
    with pytest.raises(worktree.WorktreeError, match="without its shared workspace record"):
        worktree._finish_allocation(
            tmp_path, record, checkout_required=False, workspace_context=None
        )
    failed = worktree.read_instance_record(record.record_path)
    assert failed.state == "recovery-required"
    assert failed.recovery_status == "env-generation-failed"
    assert not worktree._ready_roots_are_complete(
        tmp_path, replace(record, state="ready"), None
    )
    with pytest.raises(worktree.WorktreeError, match="without a shared workspace context"):
        worktree._write_committed_root_entries(None, [])


def test_committed_root_metadata_read_modify_write_uses_family_lock(monkeypatch, tmp_path):
    from worktree.core import WorkspaceRecord

    record = WorkspaceRecord(
        workspace_id="generic", source_git_root=tmp_path,
        worktree_path=tmp_path, physical_worktree_path=tmp_path,
        git_common_dir=tmp_path / ".git", branch="demo", base_commit="a" * 40,
        purpose="ciu", state="ready", created_at_utc="2026-01-01T00:00:00Z",
        metadata={"opaque": "preserve", "root_entries": []},
    )
    state = {"record": record, "locked": False}

    @contextmanager
    def family_lock(common_dir):
        assert common_dir == record.git_common_dir
        assert not state["locked"]
        state["locked"] = True
        try:
            yield
        finally:
            state["locked"] = False

    def read(_path):
        assert state["locked"]
        return state["record"]

    def write(updated):
        assert state["locked"]
        state["record"] = updated

    monkeypatch.setattr(worktree, "_shared_worktree", lambda: SimpleNamespace(
        workspace_lock=family_lock, read_record=read, write_record=write,
    ))
    context = SimpleNamespace(
        record_path=record.record_path, git_common_dir=record.git_common_dir
    )
    entries = [{"offset": "nested", "state": "ready"}]
    worktree._write_committed_root_entries(context, entries)
    # A lease mirror may have read the record before the root metadata write.
    # Its locked re-read must preserve the newer root_entries value.
    monkeypatch.setattr(worktree, "_shared_record_for_checkout", lambda _root: record)
    lease = SimpleNamespace(holder="test-agent")
    worktree._sync_shared_lease(tmp_path, lease)
    assert not state["locked"]
    assert state["record"].metadata == {
        "opaque": "preserve", "root_entries": entries,
    }
    assert state["record"].lease is lease


def test_ensure_does_not_reset_a_checkout_after_fork_point_was_recorded(
    monkeypatch, tmp_path
):
    record = replace(
        _record(tmp_path, state="recovery-required"),
        fork_point_sha="a" * 40,
        recovery_status="env-generation-failed",
        initial_overlay=None,
        overlay_intent_known=True,
    )
    calls = {}
    monkeypatch.setattr(worktree, "_allocation_lock", lambda _root: nullcontext())
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args: record)
    monkeypatch.setattr(
        worktree, "_ensure_shared_record",
        lambda *_args: SimpleNamespace(physical_worktree_path=tmp_path),
    )
    monkeypatch.setattr(worktree, "_git", _fake_git)
    monkeypatch.setattr(
        worktree, "_finish_allocation",
        lambda _root, _record, **kwargs: calls.update(kwargs) or record,
    )
    worktree.ensure(tmp_path, "demo")
    assert calls["checkout_required"] is False


def test_ensure_refuses_schema_v3_incomplete_allocation(monkeypatch, tmp_path):
    record = replace(
        _record(tmp_path, state="recovery-required"),
        fork_point_sha="a" * 40,
        recovery_status="env-generation-failed",
        schema_version=3,
        initial_overlay=None,
        overlay_intent_known=True,
    )
    monkeypatch.setattr(worktree, "_allocation_lock", lambda _root: nullcontext())
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args: record)
    monkeypatch.setattr(
        worktree, "_ensure_shared_record",
        lambda *_args: SimpleNamespace(physical_worktree_path=tmp_path),
    )
    monkeypatch.setattr(
        worktree, "_finish_allocation",
        lambda *_args, **_kwargs: pytest.fail("schema-v3 allocation must not resume"),
    )
    with pytest.raises(worktree.WorktreeError, match="predates the durable first-allocation"):
        worktree.ensure(tmp_path, "demo")


def test_adopt_shared_infra_requires_every_value_before_side_effects(tmp_path):
    with pytest.raises(worktree.WorktreeError, match="all-or-nothing"):
        worktree.adopt(
            tmp_path,
            "demo",
            "target",
            shared_infra="primary",
            shared_infra_services=None,
            shared_infra_ref_projects="project",
        )


def test_create_marks_partial_multi_root_preparation_and_preserves_worktree_error(
    monkeypatch, tmp_path
):
    primary, target, shared = _create_setup(
        monkeypatch, tmp_path, roots=[tmp_path / "primary" / "nested"], failure=True
    )
    calls = []
    monkeypatch.setattr(worktree, "_mark_recovery", lambda record, status: calls.append(status) or record)
    count = 0
    original_read_record = shared.read_record

    def read_facts(_root):
        nonlocal count
        count += 1
        if count == 1:
            raise worktree.WorktreeError("nested facts invalid")
        return {"network": "net"}

    def read_record(path):
        # The first-reset phase read happens before nested preparation; only
        # the repair read after the nested failure is broken.
        if count >= 1:
            raise RuntimeError("repair failed")
        return original_read_record(path)

    monkeypatch.setattr(workspace_env, "read_generated_facts", read_facts)
    shared.read_record = read_record
    with pytest.raises(worktree.WorktreeError, match="nested facts invalid"):
        worktree.create(tmp_path, "demo", path=target)
    assert calls == ["env-generation-failed"]


def test_generic_root_stays_non_ready_during_nested_preparation_and_ensure_retries(
    monkeypatch, tmp_path
):
    primary, target, shared = _create_setup(
        monkeypatch, tmp_path,
        roots=[tmp_path / "primary" / "nested"],
    )
    records = {}
    monkeypatch.setattr(
        worktree, "_write_instance_record",
        lambda record: records.update({record.logical_name: record}),
    )
    monkeypatch.setattr(
        worktree, "find_instance_record",
        lambda _root, name, **_kwargs: records.get(name),
    )
    monkeypatch.setattr(worktree, "_current_git_facts", lambda *_args: {})
    workspace_context = SimpleNamespace(
        physical_worktree_path=target, record_path=tmp_path / "generic.json",
        git_common_dir=tmp_path / ".git",
    )
    monkeypatch.setattr(
        worktree, "_ensure_shared_record", lambda *_args: workspace_context
    )

    observed = []

    def fail_once(root, *, notice_stream):
        observed.append(worktree.inspect_instance(primary, "demo")["status"])
        raise worktree.WorktreeError("nested env generation failed once")

    monkeypatch.setattr(workspace_env, "generate_ciu_env", fail_once)
    with pytest.raises(worktree.WorktreeError, match="failed once"):
        worktree.create(tmp_path, "demo", path=target)
    assert observed == ["allocating"]
    failed = records["demo"]
    assert failed.state == "recovery-required"
    assert failed.recovery_status == "env-generation-failed"
    assert not (target / "nested" / "ciu.instance.generated.toml").exists()

    def recover(root, *, notice_stream):
        (root / "ciu.instance.generated.toml").write_text("recovered\n", encoding="utf-8")

    monkeypatch.setattr(workspace_env, "generate_ciu_env", recover)
    ready = worktree.ensure(primary, "demo")
    assert ready.state == "ready"
    assert (target / "nested" / "ciu.instance.generated.toml").is_file()
    assert shared.read_record(tmp_path / "generic.json").metadata["root_entries"]


def test_ensure_repairs_a_legacy_ready_record_missing_nested_facts(monkeypatch, tmp_path):
    primary, target, shared = _create_setup(
        monkeypatch, tmp_path, roots=[tmp_path / "primary" / "nested"]
    )
    records = {}
    monkeypatch.setattr(
        worktree, "_write_instance_record",
        lambda record: records.update({record.logical_name: record}),
    )
    monkeypatch.setattr(
        worktree, "find_instance_record",
        lambda _root, name, **_kwargs: records.get(name),
    )
    monkeypatch.setattr(worktree, "_current_git_facts", lambda *_args: {})
    workspace_context = SimpleNamespace(
        physical_worktree_path=target, record_path=tmp_path / "generic.json",
        git_common_dir=tmp_path / ".git",
    )
    monkeypatch.setattr(
        worktree, "_ensure_shared_record", lambda *_args: workspace_context
    )
    generated = []

    def generate(root, *, notice_stream):
        generated.append(root)
        (root / "ciu.instance.generated.toml").write_text("ready\n", encoding="utf-8")

    def read_facts(root):
        if not (root / "ciu.instance.generated.toml").is_file():
            raise worktree.WorktreeError("generated facts absent")
        return {"network": "nested-network"}

    monkeypatch.setattr(workspace_env, "generate_ciu_env", generate)
    monkeypatch.setattr(workspace_env, "read_generated_facts", read_facts)
    ready = worktree.create(tmp_path, "demo", path=target)
    assert ready.state == "ready"
    nested_facts = target / "nested" / "ciu.instance.generated.toml"
    nested_facts.unlink()
    shared_state = shared.read_record(tmp_path / "generic.json")
    shared.write_record(replace(
        shared_state,
        metadata={**dict(shared_state.metadata), "root_entries": []},
    ))

    git_calls = []
    real_git = worktree._git

    def record_git(args, *positional, **kwargs):
        git_calls.append((list(args), dict(kwargs)))
        return real_git(args, *positional, **kwargs)

    monkeypatch.setattr(worktree, "_git", record_git)
    repaired = worktree.ensure(primary, "demo")
    assert repaired.state == "ready"
    assert nested_facts.is_file()
    assert len(generated) == 2
    # Readiness repair must not check out the recorded base again; ensure is
    # repairing missing facts rather than reallocating the checkout.
    assert not any(args[:2] == ["reset", "--hard"] for args, _kwargs in git_calls)


def test_create_wraps_a_non_workspace_multi_root_failure(monkeypatch, tmp_path):
    primary, target, _shared = _create_setup(
        monkeypatch, tmp_path, roots=[tmp_path / "primary" / "nested"], failure=True
    )
    calls = []
    monkeypatch.setattr(worktree, "_mark_recovery", lambda record, status: calls.append(status) or record)
    count = 0

    def read_facts(_root):
        nonlocal count
        count += 1
        if count == 1:
            raise RuntimeError("nested generation broke")
        return {"network": "net"}

    monkeypatch.setattr(workspace_env, "read_generated_facts", read_facts)
    with pytest.raises(worktree.WorktreeError, match="multi-root preparation failed"):
        worktree.create(tmp_path, "demo", path=target)
    assert calls == ["env-generation-failed"]


def _removal_fixture(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    path = repo / ".worktrees" / "demo"
    path.mkdir(parents=True)
    (path / ".git").write_text("gitdir: x\n", encoding="utf-8")
    wt = worktree.WorktreeInfo(path, "demo", "a" * 8, is_primary=False)
    monkeypatch.setattr(worktree, "find_instance_record", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(worktree, "find_worktree", lambda *_args: wt)
    monkeypatch.setattr(worktree, "_ciu_root_offset", lambda _root: Path("."))
    monkeypatch.setattr(worktree, "_clean_in", lambda *_args, **_kwargs: 0)
    # The synthetic checkout is not a Git repository; CIU-138 discovery of
    # sibling committed roots has its own real-Git tests.
    monkeypatch.setattr(worktree, "_sibling_committed_roots", lambda *_args: [])
    monkeypatch.setattr(worktree, "release_own_lease", lambda *_args: None)
    monkeypatch.setattr(worktree, "_ignored_state_summary", lambda _path: [])
    monkeypatch.setattr(worktree, "_worktree_change_paths", lambda *_args: [])
    monkeypatch.setattr(
        worktree,
        "_branch_removal_plan",
        lambda *_args, **_kwargs: {
            "name": "demo", "tip": "a" * 8, "outcome": "kept-unmerged",
            "delete": False, "reason": "synthetic checkout",
        },
    )
    return repo, path


def test_remove_reports_shared_ownership_lookup_failure(monkeypatch, tmp_path):
    repo, _path = _removal_fixture(monkeypatch, tmp_path)
    shared_error = worktree._shared_worktree().WorkspaceError
    shared = SimpleNamespace(
        WorkspaceError=shared_error,
        discover_git_context=lambda _path: (_ for _ in ()).throw(
            shared_error("ownership unavailable")
        ),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    with pytest.raises(
        worktree.WorktreeError,
        match="cannot inspect shared worktree records.*ownership unavailable",
    ):
        worktree.remove(repo, "demo")


def test_remove_reports_shared_legacy_removal_failure(monkeypatch, tmp_path):
    repo, _path = _removal_fixture(monkeypatch, tmp_path)
    shared_error = worktree._shared_worktree().WorkspaceError
    temporary = SimpleNamespace(
        workspace_id="temporary-id",
        worktree_path=_path,
        physical_worktree_path=_path,
        git_common_dir=repo / ".git",
        source_git_root=repo,
        branch="demo",
        record_path=repo / ".git" / "temporary-record.json",
        metadata={},
    )
    shared = SimpleNamespace(
        WorkspaceError=shared_error,
        discover_git_context=lambda selected: (
            Path(selected).resolve(), repo / ".git", "demo", "a" * 8
        ),
        list_workspaces=lambda _common: (),
        mounts_under=lambda *_args, **_kwargs: [],
        find_workspace=lambda _common, selected: temporary if Path(selected) == _path else None,
        adopt_workspace=lambda *_args, **_kwargs: temporary,
        remove_workspace=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("remove failed")
        ),
    )
    monkeypatch.setattr(worktree, "_checkout_admin_identity", lambda *_args: {
        "path": str(repo / ".git" / "worktrees" / "demo"),
        "device": 1, "inode": 2, "gitdir_link": str(_path / ".git"),
        "checkout_gitfile": f"gitdir: {repo / '.git' / 'worktrees' / 'demo'}",
    })
    monkeypatch.setattr(worktree, "_store_removal_checkpoint", lambda *_args: None)
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    with pytest.raises(
        worktree.WorktreeError,
        match="shared worktree removal failed: remove failed",
    ):
        worktree.remove(repo, "demo")


def test_forced_cleanup_failure_uses_the_legacy_unrecorded_removal_adapter(
    monkeypatch, tmp_path
):
    repo, path = _removal_fixture(monkeypatch, tmp_path)
    calls = []
    shared_error = worktree._shared_worktree().WorkspaceError
    shared = SimpleNamespace(
        WorkspaceError=shared_error,
        discover_git_context=lambda selected: (
            Path(selected).resolve(), repo / ".git", "demo", "a" * 8
        ),
        list_workspaces=lambda _common: (),
        mounts_under=lambda *_args, **_kwargs: [],
        find_workspace=lambda *_args: None,
        remove_unrecorded_workspace=lambda *args, **kwargs: calls.append((args, kwargs)),
        adopt_workspace=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("forced failed cleanup must not create removal evidence")
        ),
    )
    monkeypatch.setattr(worktree, "_shared_worktree", lambda: shared)
    monkeypatch.setattr(worktree, "_clean_in", lambda *_args, **_kwargs: 1)

    result = worktree.remove(repo, "demo", force=True)

    assert result == path
    assert len(calls) == 1
    assert calls[0][1]["purpose"] == "ciu-legacy"
    assert calls[0][1]["force"] is True
