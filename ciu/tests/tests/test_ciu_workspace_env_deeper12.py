"""Host-temporary-directory discovery failure contract."""
from __future__ import annotations

import sys
from pathlib import Path
from subprocess import TimeoutExpired

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import procutil, workspace_env  # noqa: E402


def test_missing_docker_client_never_exports_a_host_tmp_bind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cockpit without the Docker executable has no trustworthy host ``/tmp``.

    ``HOST_MDT_TMP`` is consumed by sibling containers as a host bind source.
    If the Docker client cannot inspect the cockpit, discovery must safely emit
    the explicit empty value instead of inventing a host path that could expose
    or hide the wrong worktree.
    """
    monkeypatch.delenv("HOST_MDT_TMP", raising=False)
    monkeypatch.setenv("DEVCONTAINER_NAME", "ciu-cockpit")

    def docker_client_missing(*_args: object, **_kwargs: object) -> object:
        raise FileNotFoundError("docker")

    monkeypatch.setattr(procutil, "run_cmd", docker_client_missing)

    assert workspace_env._detect_host_mdt_tmp() == ""


def test_a_docker_query_that_does_not_answer_is_a_failed_probe_naming_its_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CIU-233: silence is a FAILED ``CompletedProcess``, never a hang or a traceback."""

    def timed_out(argv: list[str], **kwargs: object) -> object:
        raise TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(procutil, "run_cmd", timed_out)

    result = workspace_env._docker_query(["info"])

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "docker did not answer within 30s"
    assert workspace_env._docker_available() is False


@pytest.mark.usefixtures("real_network_side_effects")
def test_a_network_create_that_does_not_answer_names_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The site's OWN refusal names the bound instead of inventing a channel."""

    def timed_out(argv: list[str], **kwargs: object) -> object:
        raise TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(workspace_env, "_docker_available", lambda: True)
    monkeypatch.setattr(procutil, "run_cmd", timed_out)

    with pytest.raises(workspace_env.WorkspaceEnvError, match="did not answer within 30s"):
        workspace_env._ensure_network_exists("ciu-x-network")
