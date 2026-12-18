"""CIU-162 / CIU-165 — a dry run REPORTS; it does not DO.

SEAM A, observed through two different effects: a dry run must not create or
join a Docker network, and must not leave a ``vol-*`` hostdir for the next real
run to refuse at ``[S6.3]``. Each oracle here is paired with the NEGATIVE half
that makes it mean something:

* the REAL run still creates the network and attaches the devcontainer, naming
  the container (CIU-162);
* the run AFTER a dry run behaves exactly like a run with no dry run before it
   — it creates the hostdir, and a second pass finds it compatible, not
  refused (CIU-165's own acceptance clause).

``env generate`` is the identity verb and takes the same pure branch: it reports
"would create ... / would connect ..." and mutates nothing.

The fake Docker client is a recording `subprocess.run`: every non-``docker``
argv is delegated to the real runner, every ``docker`` argv is answered from a
fixed script, and any MUTATING docker argv is recorded so the assertion can
name exactly what a dry run must never issue.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy, engine, procutil, workspace_env as we  # noqa: E402
from tests.test_ciu_engine_up_dry_run_pin import _stub_pipeline  # noqa: E402
from tests.test_ciu_shipped import (  # noqa: E402
    SHIPPED_COMPOSE, SHIPPED_COMPOSE_BODY, _write_env_file,
)

# Captured before any fixture/monkeypatch can replace them: these are the REAL
# product functions this file asks the pipeline to reach.
REAL_ENSURE_NETWORK = engine.ensure_workspace_network
_REAL_SUBPROCESS_RUN = subprocess.run

MUTATING_SUBCOMMANDS = frozenset({"create", "connect", "disconnect", "rm"})
NETWORK = "ciu-162-network"
CONTAINER = "ciu-pkg11-cockpit"
HOSTDIR_NAME = "vol-app-data"

STACK_COMPOSE = "services:\n  app:\n    image: example:literal\n"


def _cp(argv, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(argv, returncode, stdout, stderr)


class FakeDockerClient:
    """Recording Docker client: read-only answers, mutating argv recorded."""

    def __init__(self, *, network_exists: bool = False):
        self.network_exists = network_exists
        self.calls: list[list[str]] = []

    def run(self, argv, *args, **kwargs):
        argv = list(argv)
        if not (argv and Path(str(argv[0])).name == "docker"):
            return _REAL_SUBPROCESS_RUN(argv, *args, **kwargs)
        self.calls.append(argv)
        rest = argv[1:]
        if not rest or rest[0] == "info":
            return _cp(argv)
        if rest[0] == "inspect":
            # A container/tmp-mount probe: an empty answer is "nothing to read".
            return _cp(argv)
        if rest[0] == "network" and len(rest) > 1:
            action = rest[1]
            if action == "inspect":
                if "--format" in rest:
                    members = f"{CONTAINER} " if self.network_exists else ""
                    return _cp(argv, stdout=members)
                return _cp(
                    argv,
                    0 if self.network_exists else 1,
                    "" if self.network_exists else "",
                    "" if self.network_exists else "No such network",
                )
            if action in MUTATING_SUBCOMMANDS:
                # The mutating argv is recorded; the assertion is about it
                # having been ISSUED, so a success status changes nothing.
                return _cp(argv)
        return _cp(argv)

    def mutating(self) -> list[list[str]]:
        return [
            argv for argv in self.calls
            if len(argv) > 2 and argv[1] == "network" and argv[2] in MUTATING_SUBCOMMANDS
        ]


@pytest.fixture
def fake_docker(monkeypatch):
    client = FakeDockerClient(network_exists=False)
    monkeypatch.setattr(procutil, "run_cmd", client.run)
    monkeypatch.setattr(we, "_docker_available", lambda: True)
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", NETWORK)
    monkeypatch.setenv("ENV_TYPE", "devcontainer")
    monkeypatch.setenv("DEVCONTAINER_NAME", CONTAINER)
    return client


def _repo_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / deploy.GLOBAL_CONFIG_DEFAULTS).write_text("", encoding="utf-8")
    return root


def _stack(root: Path) -> Path:
    stack = root / "stack"
    stack.mkdir()
    (stack / "compose.yml").write_text(STACK_COMPOSE, encoding="utf-8")
    return stack


# ---------------------------------------------------------------------------
# CIU-162 — the pure derivation
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_network_side_effects")
def test_env_generate_reports_the_network_it_would_create_and_mutates_nothing(
    tmp_path, monkeypatch, capsys, fake_docker,
):
    """`ciu env generate` is the IDENTITY verb: report, never create/attach."""
    root = _repo_root(tmp_path)
    monkeypatch.setattr(we, "_detect_docker_gid", lambda: "999")

    assert deploy.action_generate_env(None, root) == 0

    out = capsys.readouterr().out
    # The name the plan reports is the one `env generate` DERIVED and seeded,
    # not the ambient value the invocation was scrubbed of (S2.7): read the
    # outcome, never re-derive it in the assertion.
    derived = os.environ["DOCKER_NETWORK_INTERNAL"]
    assert fake_docker.mutating() == [], (
        "env generate issued a mutating docker network command: "
        f"{fake_docker.mutating()}"
    )
    assert f"{we.PLAN_NETWORK_CREATE} {derived}" in out
    assert f"{we.PLAN_NETWORK_CONNECT} {CONTAINER} to network {derived}" in out
    assert (root / we.ENV_FILE_NAME).is_file()


@pytest.mark.usefixtures("real_network_side_effects")
def test_up_dry_run_reports_and_issues_no_mutating_docker_command(
    tmp_path, monkeypatch, capsys, fake_docker,
):
    """`ciu up --dry-run` completes with zero create/connect argv."""
    root = _repo_root(tmp_path)
    stack = _stack(root)
    _stub_pipeline(monkeypatch)
    # `_stub_pipeline` replaces exactly the step under test; put the REAL
    # network step back so the oracle observes the product, not a stub.
    monkeypatch.setattr(engine, "ensure_workspace_network", REAL_ENSURE_NETWORK)

    result = engine.main_execution(
        stack, compose_file="compose.yml", dry_run=True, define_root=root,
        skip_hostdir_check=True, skip_hooks=True, skip_secrets=True,
    )

    out = capsys.readouterr().out
    assert result["status"] == "success"
    assert fake_docker.mutating() == [], (
        "up --dry-run issued a mutating docker network command: "
        f"{fake_docker.mutating()}"
    )
    assert f"{we.PLAN_NETWORK_CREATE} {NETWORK}" in out
    assert f"{we.PLAN_NETWORK_CONNECT} {CONTAINER} to network {NETWORK}" in out


@pytest.mark.usefixtures("real_network_side_effects")
def test_the_plan_reports_an_existing_network_and_an_existing_membership(
    monkeypatch, capsys,
):
    """The read-only branches both `env generate` can legitimately meet."""
    client = FakeDockerClient(network_exists=True)
    monkeypatch.setattr(procutil, "run_cmd", client.run)
    monkeypatch.setattr(we, "_docker_available", lambda: True)
    monkeypatch.setenv("ENV_TYPE", "devcontainer")
    monkeypatch.setenv("DEVCONTAINER_NAME", CONTAINER)

    we.plan_workspace_network(NETWORK, auto_connect=True)

    out = capsys.readouterr().out
    assert client.mutating() == []
    assert f"docker network {NETWORK} {we.PLAN_NETWORK_EXISTS}" in out
    assert f"devcontainer {CONTAINER} {we.PLAN_NETWORK_ATTACHED} {NETWORK}" in out


@pytest.mark.usefixtures("real_network_side_effects")
def test_an_unreachable_endpoint_is_reported_without_a_daemon_call(
    monkeypatch, capsys,
):
    """A plan is a REPORT, not a refusal: the mutating step would raise here."""
    monkeypatch.setenv("ENV_TYPE", "devcontainer")
    monkeypatch.setenv("DEVCONTAINER_NAME", CONTAINER)
    monkeypatch.setattr(we, "_docker_available", lambda: False)
    monkeypatch.setattr(
        procutil, "run_cmd",
        lambda argv, *_a, **_k: pytest.fail(f"a dry run reached the daemon: {argv}"),
    )

    we.plan_workspace_network(NETWORK, auto_connect=True)

    out = capsys.readouterr().out
    assert f"{we.PLAN_NETWORK_CREATE} {NETWORK} if absent" in out
    assert we.PLAN_NETWORK_UNVERIFIED in out
    assert f"{we.PLAN_NETWORK_CONNECT} {CONTAINER} to network {NETWORK}" in out


@pytest.mark.usefixtures("real_network_side_effects")
def test_an_unreachable_endpoint_on_a_native_host_names_no_container(monkeypatch, capsys):
    """Reachable state: no Docker endpoint AND nothing to attach (S1.9).

    The other half of ``test_an_unreachable_endpoint_is_reported_without_a_daemon_call``:
    there ``ENV_TYPE=devcontainer`` gives the plan a container to name, so the
    "would connect" line is printed. A native host (``ENV_TYPE`` not
    ``devcontainer``) has no container, so the plan states what it would
    create and its own unverified-endpoint caveat and stops — it must not
    invent an attach line for a container that does not exist.
    """
    monkeypatch.setenv("ENV_TYPE", "native")
    monkeypatch.delenv("DEVCONTAINER_NAME", raising=False)
    monkeypatch.setattr(we, "_docker_available", lambda: False)
    monkeypatch.setattr(
        procutil, "run_cmd",
        lambda argv, *_a, **_k: pytest.fail(f"a dry run reached the daemon: {argv}"),
    )

    we.plan_workspace_network(NETWORK, auto_connect=True)

    out = capsys.readouterr().out
    assert f"{we.PLAN_NETWORK_CREATE} {NETWORK} if absent" in out
    assert we.PLAN_NETWORK_UNVERIFIED in out
    assert we.PLAN_NETWORK_CONNECT not in out
    assert we.PLAN_NETWORK_EXISTS not in out


@pytest.mark.usefixtures("real_network_side_effects")
def test_a_shipped_dry_run_also_reports_only(tmp_path, monkeypatch, capsys, fake_docker):
    """`--shipped --dry-run` takes the same pure branch (one explicit call site)."""
    for key, value in {
        "REPO_ROOT": str(tmp_path),
        "PHYSICAL_REPO_ROOT": str(tmp_path),
        "DOCKER_NETWORK_INTERNAL": NETWORK,
        "INSTANCE_ID": "abc123",
        "CONTAINER_UID": "1000",
        "CONTAINER_GID": "1000",
        "DOCKER_GID": "999",
        "SKIP_DEPENDENCY_CHECK": "1",
        "CIU_SKIP_DOOD_PREFLIGHT": "1",
    }.items():
        monkeypatch.setenv(key, value)
    _write_env_file(tmp_path)
    (tmp_path / "ciu.global.defaults.toml.j2").write_text("", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("**/.ciu/\n", encoding="utf-8")
    stack = tmp_path / "vendor" / "legacy"
    stack.mkdir(parents=True)
    (stack / SHIPPED_COMPOSE).write_text(SHIPPED_COMPOSE_BODY, encoding="utf-8")

    result = engine.run_shipped(stack, dry_run=True, define_root=tmp_path)

    out = capsys.readouterr().out
    assert result["status"] == "success"
    assert fake_docker.mutating() == []
    assert f"{we.PLAN_NETWORK_CREATE} {NETWORK}" in out


def test_an_empty_network_name_is_still_the_s2_2_hard_failure(monkeypatch):
    """The pure derivation keeps the one check it shares with the real step."""
    monkeypatch.delenv("DOCKER_NETWORK_INTERNAL", raising=False)
    with pytest.raises(we.WorkspaceEnvError, match="DOCKER_NETWORK_INTERNAL"):
        we.plan_workspace_network("", auto_connect=True)


def test_the_suite_gate_silences_the_plan_and_reaches_no_daemon(monkeypatch, capsys):
    """CIU-87: a plan prints no narration under ciu's own suite (nothing leaks
    into another test's stdout contract), and it needs no Docker client."""
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", NETWORK)
    monkeypatch.setattr(
        procutil, "run_cmd",
        lambda argv, *_a, **_k: pytest.fail(f"a gated plan reached the daemon: {argv}"),
    )

    we.plan_workspace_network(NETWORK, auto_connect=True)

    assert capsys.readouterr().out == ""


@pytest.mark.usefixtures("real_network_side_effects")
def test_a_native_run_has_no_attach_line(monkeypatch, capsys):
    """S1.9: `ENV_TYPE != devcontainer` attaches nothing, so a plan names none."""
    client = FakeDockerClient(network_exists=False)
    monkeypatch.setattr(procutil, "run_cmd", client.run)
    monkeypatch.setattr(we, "_docker_available", lambda: True)
    monkeypatch.setenv("ENV_TYPE", "native")

    we.plan_workspace_network(NETWORK, auto_connect=True)

    out = capsys.readouterr().out
    assert client.mutating() == []
    assert f"{we.PLAN_NETWORK_CREATE} {NETWORK}" in out
    assert we.PLAN_NETWORK_CONNECT not in out


class _Boundary(RuntimeError):
    """Stop the real run at a named step; the step BEFORE it already ran."""


@pytest.mark.usefixtures("real_network_side_effects")
def test_a_real_run_still_creates_the_network_and_attaches_the_container(
    tmp_path, monkeypatch, fake_docker,
):
    """THE NEGATIVE HALF: a "pure" fix that stops the real run is not a fix."""
    root = _repo_root(tmp_path)
    stack = _stack(root)
    _stub_pipeline(monkeypatch)
    monkeypatch.setattr(engine, "ensure_workspace_network", REAL_ENSURE_NETWORK)

    def stop_after_the_network(*_args, **_kwargs):
        raise _Boundary("created")

    monkeypatch.setattr(engine, "create_hostdirs", stop_after_the_network)

    with pytest.raises(_Boundary):
        engine.main_execution(
            stack, compose_file="compose.yml", dry_run=False, define_root=root,
            skip_hostdir_check=False, skip_hooks=True, skip_secrets=True,
        )

    assert ["docker", "network", "create", NETWORK] in fake_docker.calls
    connect = [
        argv for argv in fake_docker.mutating()
        if len(argv) > 2 and argv[2] == "connect"
    ]
    assert connect == [["docker", "network", "connect", NETWORK, CONTAINER]], (
        "the real run must attach the devcontainer, naming the exact container"
    )


# ---------------------------------------------------------------------------
# CIU-165 — the hostdirs
# ---------------------------------------------------------------------------


def _pipeline_with_a_hostdir(monkeypatch) -> dict:
    # `stub_hostdirs=False`: the REAL Step-8 function stays installed, so the
    # oracle observes the product and never has to re-install it (a witness
    # patch outside the repo can then neuter that one seam).
    merged = _stub_pipeline(monkeypatch, stub_hostdirs=False)
    # Ownership this test process can apply itself: the subject is WHAT the
    # dry run leaves behind, not the S6.5 privilege path (CIU-227/CIU-230).
    merged["demo"] = {"name": "app", "hostdir": {"data": ""}}
    merged["deploy"] = {"env": {"shared": {
        "CONTAINER_UID": str(os.getuid()),
        "DOCKER_GID": str(os.getgid()),
    }}}
    return merged


def _hostdir_config() -> dict:
    return {
        "deploy": {"env": {"shared": {
            "CONTAINER_UID": str(os.getuid()),
            "DOCKER_GID": str(os.getgid()),
        }}},
        "demo": {"name": "app", "hostdir": {"data": ""}},
    }


def test_up_dry_run_leaves_no_vol_hostdir(tmp_path, monkeypatch, capsys):
    """The dry run still REPORTS the declaration and creates no directory."""
    root = _repo_root(tmp_path)
    stack = _stack(root)
    _pipeline_with_a_hostdir(monkeypatch)

    result = engine.main_execution(
        stack, compose_file="compose.yml", dry_run=True, define_root=root,
        skip_hostdir_check=False, skip_hooks=True, skip_secrets=True,
    )

    out = capsys.readouterr().out
    assert result["status"] == "success"
    assert [p.name for p in stack.glob("vol-*")] == []
    assert f"Would create: {stack / HOSTDIR_NAME}" in out


def test_two_dry_runs_then_a_real_step_behave_like_a_run_with_no_dry_run(
    tmp_path, monkeypatch, capsys,
):
    """CIU-165's own acceptance clause, without a privileged-ownership detour.

    A control stack gets NO dry run first. Both stacks then perform the REAL
    S6 step: the dry-run stack must not be refused (``[S6.3]``), must create
    the same directory with the same owner/mode, and a second real pass must
    find it COMPATIBLE rather than incompatible.
    """
    root = _repo_root(tmp_path)
    stack = _stack(root)
    control = root / "control"
    control.mkdir()
    _pipeline_with_a_hostdir(monkeypatch)

    for _ in range(2):
        engine.main_execution(
            stack, compose_file="compose.yml", dry_run=True, define_root=root,
            skip_hostdir_check=False, skip_hooks=True, skip_secrets=True,
        )
    assert list(stack.glob("vol-*")) == []

    own = (os.getuid(), os.getgid())
    engine.create_hostdirs(_hostdir_config(), stack, repo_root=root, physical_root=root)
    target = stack / HOSTDIR_NAME
    assert target.is_dir()
    assert (target.stat().st_uid, target.stat().st_gid) == own
    assert stat.S_IMODE(target.stat().st_mode) == 0o775

    # The control run proves the dry-run stack is not merely "already there":
    # it produces the SAME directory shape with no dry run before it.
    engine.create_hostdirs(_hostdir_config(), control, repo_root=root, physical_root=root)
    control_target = control / HOSTDIR_NAME
    assert (control_target.stat().st_uid, control_target.stat().st_gid) == own
    assert stat.S_IMODE(control_target.stat().st_mode) == 0o775

    # A second real pass over the dry-run stack is compatible, not refused.
    engine.create_hostdirs(_hostdir_config(), stack, repo_root=root, physical_root=root)
    out = capsys.readouterr().out
    assert "[S6.3]" not in out
    assert f"Exists with compatible ownership: {target}" in out


def test_the_real_hostdir_step_creates_and_chowns(tmp_path, monkeypatch, capsys):
    """The POSITIVE arm of the hostdir oracle: the real step still creates.

    Kept separate from the dry-run test so a witness that neuters the dry-run
    guard can be shown to turn only the NEGATIVE arm red.
    """
    config = _hostdir_config()
    engine.create_hostdirs(config, tmp_path, repo_root=tmp_path, physical_root=tmp_path)
    target = tmp_path / HOSTDIR_NAME
    assert target.is_dir()
    assert (target.stat().st_uid, target.stat().st_gid) == (os.getuid(), os.getgid())
    out = capsys.readouterr().out
    assert f"Created: {target}" in out
