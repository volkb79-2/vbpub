"""Docker-GID fallback contracts for the workspace environment generator."""
from __future__ import annotations

import grp
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import workspace_env  # noqa: E402

# CIU-160: the test suite pins the DERIVATION for ordinary tests, so a contract
# test that exercises the real one puts it back — captured before any fixture.
_REAL_DETECT_DOCKER_GID = workspace_env._detect_docker_gid


def test_docker_gid_never_falls_back_to_a_group_name(monkeypatch) -> None:
    """A host without a Docker socket has NO group-name fallback (CIU-160).

    The old last resort was ``getgrnam("docker")``, which inside an image can
    name another gid entirely; the gid is a property of the ENDPOINT. The
    witness: with a ``docker`` group fully DEFINED and no socket present, the
    derivation still refuses — and the refusal names the paths it tried and the
    two supported escapes.
    """
    monkeypatch.delenv("DOCKER_GID", raising=False)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(workspace_env, "_detect_docker_gid", _REAL_DETECT_DOCKER_GID)
    monkeypatch.setattr(workspace_env.Path, "exists", lambda _path: False)
    consulted: list[str] = []
    monkeypatch.setattr(
        grp, "getgrnam", lambda name: consulted.append(name) or SimpleNamespace(gr_gid=4242)
    )

    with pytest.raises(workspace_env.WorkspaceEnvError, match="DOCKER_GID not found") as err:
        workspace_env._detect_docker_gid()

    assert consulted == [], "CIU-160 removed the getgrnam(\"docker\") fallback"
    text = str(err.value)
    assert "/var/run/docker.sock" in text and "/var/run/docker-host.sock" in text
    assert "DOCKER_HOST=unix://" in text and "offline = true" in text
    assert "export DOCKER_GID=" not in text, "no export remedy: the input is gone"
