"""Focused tests for workspace environment autodetection fallbacks."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import workspace_env  # noqa: E402

# CIU-160: ordinary tests pin the DERIVATION to a value; a test that exercises the
# real derivation puts it back — captured here, before any fixture runs.
_REAL_DETECT_DOCKER_GID = workspace_env._detect_docker_gid


def test_detect_env_type_defaults_to_native_without_markers(monkeypatch) -> None:
    """A host without CI/container markers gets the complete native contract."""
    for name in ("ENV_TYPE", "GITHUB_ACTIONS", "REMOTE_CONTAINERS", "WORKSPACE_DIR"):
        monkeypatch.delenv(name, raising=False)

    real_exists = Path.exists

    def marker_absent(path: Path) -> bool:
        if path == Path("/.dockerenv"):
            return False
        return real_exists(path)

    with patch.object(Path, "exists", marker_absent):
        assert workspace_env._detect_env_type() == {
            "ENV_TYPE": "native",
            "IS_DEVCONTAINER": "0",
            "IS_GITHUB_ACTIONS": "0",
            "IS_NATIVE": "1",
        }


def test_detect_docker_gid_uses_the_client_default_socket(monkeypatch) -> None:
    """Without DOCKER_HOST the Docker client's own default socket wins (CIU-160).

    The classic order is the socket a plain client talks to first
    (``/var/run/docker.sock``), then the ``docker-host.sock`` relay mount — so a
    host with both derives the group of the endpoint the client would actually
    use, not of a relay it may not mount.
    """
    monkeypatch.delenv("DOCKER_GID", raising=False)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(workspace_env, "_detect_docker_gid", _REAL_DETECT_DOCKER_GID)
    default_socket = Path("/var/run/docker.sock")
    relay_socket = Path("/var/run/docker-host.sock")

    assert workspace_env._docker_socket_candidates() == [
        str(default_socket), str(relay_socket),
    ]

    real_exists = Path.exists

    def both_exist(path: Path) -> bool:
        if path in (default_socket, relay_socket):
            return True
        return real_exists(path)

    def controlled_stat(path: Path, *args, **kwargs):
        assert path == default_socket, "the client default socket is probed first"
        return SimpleNamespace(st_gid=24680)

    with (
        patch.object(Path, "exists", both_exist),
        patch.object(Path, "stat", controlled_stat),
    ):
        assert workspace_env._detect_docker_gid() == "24680"
