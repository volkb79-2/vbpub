"""Lifecycle and failed-Docker contracts for ``ciu.workspace_env``.

These tests use only controlled subprocess and file seams.  They never talk
to a Docker daemon, the public-IP endpoint, or the host mount table.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import workspace_env  # noqa: E402


def _result(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_failed_docker_discovery_never_selects_stdout_as_physical_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed Docker query must fall back to this repo, not stale output.

    A broken daemon/wrapper can emit a previous devcontainer label on stdout
    despite a nonzero exit.  Accepting it would bind the current repository
    under the wrong host path.
    """
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.delenv("PHYSICAL_REPO_ROOT", raising=False)
    monkeypatch.setattr(workspace_env, "_physical_root_from_mountinfo", lambda _root: None)
    monkeypatch.setattr(
        workspace_env.subprocess,
        "run",
        lambda *_args, **_kwargs: _result(returncode=1, stdout="/host/unrelated-repo\n", stderr="daemon down"),
    )

    assert workspace_env._detect_physical_repo_root(repo_root) == repo_root.resolve()


def test_failed_docker_inspect_never_exports_tmp_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nonzero inspect cannot make sibling containers use an invented bind."""
    monkeypatch.delenv("HOST_MDT_TMP", raising=False)
    monkeypatch.setenv("DEVCONTAINER_NAME", "ciu-cockpit")
    monkeypatch.setattr(
        workspace_env.subprocess,
        "run",
        lambda *_args, **_kwargs: _result(returncode=1, stdout="/host/stale-tmp\n", stderr="not found"),
    )

    assert workspace_env._detect_host_mdt_tmp() == ""


def test_bootstrap_env_init_reloads_generated_network_then_probes_tls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_instance_facts
) -> None:
    """Generated identity drives the network step, which precedes the TLS probe.

    CIU-75: the stub writes BOTH records because the real `generate_ciu_env`
    does — identity into the overlay table (which is what bootstrap now seeds
    the network step from) and the machine facts into `ciu.env`.
    """
    env_path = tmp_path / "ciu.env"
    events: list[tuple[str, str | None]] = []
    kwargs_seen: list[dict[str, object]] = []

    def generate(root: Path) -> Path:
        assert root == tmp_path
        env_path.write_text(
            'export PUBLIC_TLS_CRT_PEM="/cert"\n'
            'export PUBLIC_TLS_KEY_PEM="/key"\n',
            encoding="utf-8",
        )
        write_instance_facts(root, network="generated-net")
        events.append(("generate", None))
        return env_path

    monkeypatch.delenv("DOCKER_NETWORK_INTERNAL", raising=False)
    monkeypatch.setattr(workspace_env, "generate_ciu_env", generate)
    monkeypatch.setattr(
        workspace_env,
        "ensure_workspace_network",
        lambda name, **kwargs: events.append(("network", name)) or kwargs_seen.append(kwargs),
    )
    monkeypatch.setattr(workspace_env, "_check_tls_access", lambda: events.append(("tls", None)))

    assert workspace_env.bootstrap_env_init(tmp_path) == env_path
    assert events == [("generate", None), ("network", "generated-net"), ("tls", None)]
    assert len(kwargs_seen) == 1
    assert kwargs_seen[0]["verify_managed_instance"] is True
    assert kwargs_seen[0]["allocation_lock_held"] is False
    assert kwargs_seen[0]["allow_allocating_instance"] is False
    # CIU-162: the same partial-assert risk the exact-dict doubles in
    # test_ciu_workspace_env_branch106.py have — this double swallows any
    # new kwarg, so name the one the product added. `plan_only` is
    # `report_only` (workspace_env.py:2812), False unless the caller asks
    # for the report (workspace_env.py:2751), and this call asks nothing.
    assert kwargs_seen[0]["plan_only"] is False


def test_bootstrap_env_init_generated_identity_beats_inconsistent_caller_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_instance_facts
) -> None:
    """CIU-41 / S2.7: after a generate in the same run, the derived RECORD
    outranks an inconsistent ambient value for the network step — the
    pre-2026-08 behavior (ambient 'caller-net' silently winning over the
    just-written record) is the masked default CIU-41 withdrew.

    CIU-75 makes this a three-way oracle, because there are now three
    candidates and only one may win: ambient says ``caller-net``, the legacy
    export says ``legacy-file-net``, and the overlay — the only identity
    source since 7.7.0 — says ``generated-net``. A regression toward EITHER of
    the other two is visible here.
    """
    env_path = tmp_path / "ciu.env"
    env_path.write_text('DOCKER_NETWORK_INTERNAL="legacy-file-net"\n', encoding="utf-8")
    write_instance_facts(tmp_path, network="generated-net")
    events: list[str] = []
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", "caller-net")
    monkeypatch.setattr(workspace_env, "generate_ciu_env", lambda _root: env_path)
    monkeypatch.setattr(workspace_env, "ensure_workspace_network", lambda name, **_kw: events.append(name))
    monkeypatch.setattr(workspace_env, "_check_tls_access", lambda: None)

    assert workspace_env.bootstrap_env_init(tmp_path) == env_path
    assert events == ["generated-net"]


def test_bootstrap_env_init_consistent_caller_network_stays_silent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write_instance_facts,
) -> None:
    """A pre-set network EQUAL to the generated one is a no-op, no warning."""
    env_path = tmp_path / "ciu.env"
    env_path.write_text('DOCKER_NETWORK_INTERNAL="same-net"\n', encoding="utf-8")
    # CIU-75: written to the record the seed actually reads, so this test
    # cannot pass merely because nothing overrode the ambient value.
    write_instance_facts(tmp_path, network="same-net")
    events: list[str] = []
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", "same-net")
    monkeypatch.delenv("REPO_NAME", raising=False)
    monkeypatch.delenv("INSTANCE_ID", raising=False)
    monkeypatch.setattr(workspace_env, "generate_ciu_env", lambda _root: env_path)
    monkeypatch.setattr(workspace_env, "ensure_workspace_network", lambda name, **_kw: events.append(name))
    monkeypatch.setattr(workspace_env, "_check_tls_access", lambda: None)

    assert workspace_env.bootstrap_env_init(tmp_path) == env_path
    assert events == ["same-net"]
    assert capsys.readouterr().err == ""


def test_bootstrap_env_init_warns_on_network_failure_but_still_probes_tls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write_instance_facts,
) -> None:
    """Network setup is best-effort; a TLS accessibility warning remains observable."""
    env_path = tmp_path / "ciu.env"
    env_path.write_text('DOCKER_NETWORK_INTERNAL="generated-net"\n', encoding="utf-8")
    write_instance_facts(tmp_path, network="generated-net")
    events: list[str] = []
    monkeypatch.delenv("DOCKER_NETWORK_INTERNAL", raising=False)
    monkeypatch.setattr(workspace_env, "generate_ciu_env", lambda _root: env_path)
    monkeypatch.setattr(
        workspace_env,
        "ensure_workspace_network",
        lambda _name, **_kw: (_ for _ in ()).throw(workspace_env.WorkspaceEnvError("daemon unavailable")),
    )
    monkeypatch.setattr(workspace_env, "_check_tls_access", lambda: events.append("tls"))

    assert workspace_env.bootstrap_env_init(tmp_path) == env_path
    assert "Network setup skipped: daemon unavailable" in capsys.readouterr().out
    assert events == ["tls"]


def test_bootstrap_env_init_machine_facts_override_ambient_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_instance_facts
) -> None:
    """Both generated tables override inherited shell state at bootstrap."""
    env_path = tmp_path / "ciu.env"
    env_path.write_text(
        'export DOCKER_NETWORK_INTERNAL="stale-file-net"\n'
        'export PUBLIC_FQDN="stale-file.example"\n'
        'export ENV_TYPE="devcontainer"\n',
        encoding="utf-8",
    )
    write_instance_facts(
        tmp_path, network="fresh-net", public_fqdn="file-value.example"
    )
    events: list[str] = []
    monkeypatch.delenv("REPO_NAME", raising=False)
    monkeypatch.delenv("INSTANCE_ID", raising=False)
    monkeypatch.setenv("PUBLIC_FQDN", "ambient-value.example")
    monkeypatch.setenv("ENV_TYPE", "native")
    monkeypatch.delenv("DOCKER_NETWORK_INTERNAL", raising=False)
    monkeypatch.setattr(workspace_env, "generate_ciu_env", lambda _root: env_path)
    monkeypatch.setattr(workspace_env, "ensure_workspace_network", lambda name, **_kw: events.append(name))
    monkeypatch.setattr(workspace_env, "_check_tls_access", lambda: None)

    workspace_env.bootstrap_env_init(tmp_path)

    import os
    assert os.environ["PUBLIC_FQDN"] == "file-value.example"
    assert os.environ["DOCKER_NETWORK_INTERNAL"] == "fresh-net"
    assert os.environ["ENV_TYPE"] == workspace_env.read_generated_machine_facts(tmp_path)["env_type"]
    assert os.environ["ENV_TYPE"] != "native"
