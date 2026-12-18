"""CIU-216 — `ciu worktree create` states that `ciu.global.toml` is rendered later.

The SPLIT (operator decision 2026-12-18): ciu keeps `create` prepare-only
(CIU-161) and gives the honest diagnosis it owns — the file named by a consumer
is rendered by `ciu render` or `ciu up`, not by this verb. The early refusal
naming the file, its producer and `DOCKER_HOST=unix://…` belongs to the
consumer (run-gate) and is filed elsewhere; there is deliberately NO refusal
here.

The environment is clean by construction: `DOCKER_HOST` unset and the only
Docker socket candidate is a NON-DEFAULT path that does not exist, so the INFO
path (and not a quietly derivable gid) is what runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import procutil, workspace_env as we  # noqa: E402
from ciu import worktree  # noqa: E402

_REAL_DETECT_DOCKER_GID = we._detect_docker_gid
NON_DEFAULT_SOCKET = "/run/ciu-216-not-the-default-path/docker.sock"


@pytest.fixture
def clean_environment(monkeypatch):
    """No `DOCKER_HOST`, no derivable default socket, no docker client call."""
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_GID", raising=False)
    monkeypatch.setattr(we, "_docker_socket_candidates", lambda: [NON_DEFAULT_SOCKET])
    # These tests exercise the REAL derivation (a missing endpoint must still
    # answer "no gid"), so the suite-wide pin is put back.
    monkeypatch.setattr(we, "_detect_docker_gid", _REAL_DETECT_DOCKER_GID)

    def no_docker_command(argv, *_args, **_kwargs):
        raise AssertionError(f"preparation issued a docker command: {argv}")

    monkeypatch.setattr(procutil, "run_cmd", no_docker_command)


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    (path / "ciu.global.defaults.toml.j2").write_text("", encoding="utf-8")
    return path


def test_the_prepare_only_info_names_what_renders_ciu_global_toml(clean_environment, root, capsys):
    assert worktree._report_docker_endpoint_for_preparation(root) is None, (
        "prepare-only must NOT refuse: the missing file is rendered later"
    )

    out = capsys.readouterr().out
    assert "[INFO] preparing this worktree without a Docker group id" in out
    assert "ciu.global.toml" in out
    assert "`ciu render` or `ciu up` renders it later" in out
    assert "DOCKER_HOST" in out
    assert "[ERROR]" not in out
    assert NON_DEFAULT_SOCKET in out, "the diagnosis must name every path it tried"


def test_an_offline_root_gets_no_endpoint_line(clean_environment, root, capsys):
    """The converse: a root that never touches Docker needs no such advice."""
    (root / "ciu.global.defaults.toml.j2").write_text(
        "[ciu]\noffline = true\n", encoding="utf-8",
    )
    assert worktree._report_docker_endpoint_for_preparation(root) is None
    assert capsys.readouterr().out == ""
