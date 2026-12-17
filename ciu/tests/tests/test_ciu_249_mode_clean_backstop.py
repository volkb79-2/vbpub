"""CIU-249 carve (c) — `ciu clean` is the volume backstop, and it is mode-agnostic.

The transition (carve (c-ii)) removes CONTAINERS; volumes belong to ``clean``.
This file is a WITNESS on existing behaviour, not a change of it: if it fails,
that is a CIU-43-class finding, not something to paper over by widening
ownership.

Why a mode cannot change what clean sees: ``compose_project_name`` is
``{project}-{env_tag}-{stack dir basename}`` and a mode is an extra ``-f``
OVERLAY, so it can change SERVICES but never ``-p``. Clean's volume passes
therefore key on exactly that project name — pass 1 on the
``{project}-{env_tag}-`` name prefix, pass 2 (CIU-43, which exists because a
stack's named volumes carry the bare project prefix) on
``label=com.docker.compose.project=<project>``.

The test renders a mode whose one-shot service declares a named volume, runs NO
transition, and shows ``clean``'s own volume pass removing that volume.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import config_model, deploy, engine, mode_record  # noqa: E402
from tests.test_ciu_249_modes import (  # noqa: E402
    _declare_modes,
    _deploy,
    _rendered,
    _stack_with_mode_templates,
)
from tests.test_ciu_render_selection_context import _build_repo  # noqa: E402

#: The init mode owns a NAMED volume (what a one-time install typically creates).
VOLUME_INIT_TEMPLATE = (
    "services:\n"
    "  installer:\n"
    "    image: busybox:1.36\n"
    "    volumes:\n"
    "      - install-data:/var/lib/install\n"
    "volumes:\n"
    "  install-data: {}\n"
)


@pytest.fixture
def repo(tmp_path, monkeypatch, shared_test_repo_read_lock):
    monkeypatch.setenv("CIU_SECRET_LICENSE", "demo")
    monkeypatch.delenv("CIU_SERVICES_PROFILE", raising=False)
    return _build_repo(tmp_path, monkeypatch)


def _fake_docker(monkeypatch, states: dict) -> list[list[str]]:
    """Script the volume passes: both listings, and the removal that empties them.

    `states["volume"]` is read on EVERY call, not captured once: `_remove_project_volumes`
    (`deploy.py:6591`) LISTS, removes, then RE-LISTS (`deploy.py:6601`) to report
    survivors, and each listing is a fresh `docker volume ls`. A closure-local copy
    would answer the re-list with the volume `rm` already deleted, so the survivors
    list could never be empty even when the product is correct.
    """
    calls: list[list[str]] = []

    def docker(argv, **_kwargs):
        argv = list(argv)
        calls.append(argv)
        if argv[:2] == ["volume", "ls"]:
            labelled = any(
                arg.startswith("label=com.docker.compose.project=") for arg in argv
            )
            return subprocess.CompletedProcess(
                argv, 0, f"{states['volume']}\n" if (labelled and states["volume"]) else "", ""
            )
        if argv[:2] == ["volume", "rm"]:
            states["volume"] = ""
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(f"clean's volume pass must not run {argv!r}")

    monkeypatch.setattr(deploy.procutil, "docker", docker)
    return calls


def test_clean_alone_removes_a_modes_volumes_with_no_transition_run(
    repo, monkeypatch
):
    """POSITIVE: with NO transition ever run, clean's own pass takes the volume.

    The mode's own volume is enumerated by the compose-LABEL pass, keyed on the
    project name that a mode cannot move — so switching or not switching modes
    is irrelevant to what clean removes.
    """
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    (stack / "ciu.compose.init.yml.j2").write_text(
        VOLUME_INIT_TEMPLATE, encoding="utf-8"
    )
    # Renders the init file set exactly as `ciu up --mode init` would; dry-run
    # starts nothing, so no transition and no mode record ever exists.
    assert _deploy(monkeypatch, repo, None, mode="init") == 0
    rendered = yaml.safe_load(
        _rendered(stack, "ciu.compose.init.yml").read_text(encoding="utf-8")
    )
    assert "install-data" in rendered["volumes"]

    global_cfg = deploy.load_global_config(repo, write_rendered=False)
    mode_merged = config_model.deep_merge(global_cfg, rendered)
    project = engine.compose_project_name(mode_merged, stack)
    # THE MECHANISM: the mode changed the service set, NOT the compose project.
    assert project == engine.compose_project_name(global_cfg, stack)
    assert project.endswith("-app-config")

    volume = f"{project}-install-data"
    states = {"volume": volume}
    calls = _fake_docker(monkeypatch, states)

    survivors = deploy._remove_project_volumes(mode_merged, stack_projects=[project])

    assert survivors == []
    assert ["volume", "rm", volume] in calls
    # The removal came from the LABEL pass (CIU-43), not the name prefix: the
    # labelled listing is what reported a volume the prefix pass never saw.
    assert any(
        "label=com.docker.compose.project=" in arg for call in calls for arg in call
    )
    assert not mode_record.record_path(stack).exists()
