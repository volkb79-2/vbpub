"""CIU-221 — `ciu up --dir` carries its profile's ``topology_overrides``.

CIU-208 fixed PROFILE-mode ``ciu up``. The ``--dir`` path renders the stack
from the global chain on disk, so without the profile's accumulated override
the two paths DISAGREE for the same selection. The override is deep-merged
OVER the chain THAT render produced (never in place of it), so a nested chain
layer the profile does not override keeps its own value.

The oracle is driven through the REAL single-stack engine path
(``derive_ciu_context=True``, exactly what ``ciu up --dir`` passes), on the
CIU-208 fixture. ``--dir`` still applies no ``env_overrides``/``compose_profiles``:
that is a separate decision and CIU-221 deliberately leaves it open.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import deploy, engine  # noqa: E402
from tests.test_ciu_render_selection_context import _add_stack, _build_repo  # noqa: E402

PROBE = (
    "\n[ciumeta]\n"
    'topo_host = "{{ topology.services.redis.internal_host }}"\n'
    'topo_port = "{{ topology.services.redis.port }}"\n'
    'topo_nested = "{{ topology.services.other.internal_host }}"\n'
)
# The ROOT committed chain (appended to the copied global defaults): the
# values NO profile overrides, which every render must keep.
ROOT_CHAIN = (
    "[topology.services.redis]\n"
    "port = 6379\n"
    "[topology.services.other]\n"
    'internal_host = "root-other"\n'
)
# The checkout's INSTANCE overlay: the default selection `--dir` resolves
# exactly (S7.5) plus the active profile's accumulated override (S7.4).
ROOT_TOPOLOGY = (
    "[ciu.instance]\n"
    'service_profiles = ["peer"]\n'
    "\n[topology.services.redis]\n"
    'internal_host = "base-default"\n'
    "[deploy.profiles.peer.topology_overrides.services.redis]\n"
    'internal_host = "profile-peer"\n'
)
# A committed chain LAYER between the repo root and the stack. The instance
# overlay does not mention this key, so after the deep merge the render must
# still see THIS layer's value (the override merges OVER the chain, it never
# replaces the chain).
NESTED_LAYER = "[topology.services.redis]\nport = 7002\n"
DISK_CHAIN_PORT = "7002"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CIU_SECRET_LICENSE", "demo")
    monkeypatch.delenv("CIU_SERVICES_PROFILE", raising=False)
    return _build_repo(tmp_path, monkeypatch)


def _stack(repo_root: Path) -> Path:
    (repo_root / "ciu.global.defaults.toml.j2").write_text(
        (repo_root / "ciu.global.defaults.toml.j2").read_text(encoding="utf-8")
        + "\n" + ROOT_CHAIN,
        encoding="utf-8",
    )
    (repo_root / "ciu.global.instance.toml.j2").write_text(ROOT_TOPOLOGY, encoding="utf-8")
    stack = _add_stack(repo_root)
    cfg = stack / "config.toml.j2"
    cfg.write_text(cfg.read_text(encoding="utf-8") + PROBE, encoding="utf-8")
    # A layer BETWEEN the repo root and the stack: the profile must merge OVER
    # it, not replace the chain this render produced.
    (repo_root / "applications" / "ciu.global.defaults.toml.j2").write_text(
        NESTED_LAYER, encoding="utf-8",
    )
    return stack


def _rendered(stack: Path) -> str:
    files = list((stack / ".ciu" / "rendered").rglob("config.toml"))
    assert files, "configfile was not rendered"
    return files[0].read_text(encoding="utf-8")


def _dir_up(monkeypatch, repo_root: Path, stack: Path) -> int:
    result = engine.main_execution(
        working_dir=stack,
        compose_file=engine.CIU_COMPOSE_TEMPLATE,
        dry_run=True,
        define_root=repo_root,
        derive_ciu_context=True,
    )
    return 0 if result["status"] == "success" else 1


@pytest.mark.ciu_test_repo_reader
def test_dir_up_renders_the_profile_overridden_value_over_the_disk_chain(
    repo, monkeypatch,
):
    """THE ORACLE: the `--dir` render carries the override AND the nested layer."""
    stack = _stack(repo)
    assert _dir_up(monkeypatch, repo, stack) == 0
    body = _rendered(stack)
    assert 'topo_host = "profile-peer"' in body
    assert f'topo_port = "{DISK_CHAIN_PORT}"' in body, (
        "a chain layer the profile does not override must survive the merge"
    )
    assert 'topo_nested = "root-other"' in body


@pytest.mark.ciu_test_repo_reader
def test_without_the_profile_the_disk_chain_value_renders(repo, monkeypatch):
    """The converse: no selected profile, no override — the same fixture."""
    stack = _stack(repo)
    # No `[ciu.instance] service_profiles`: the DEFAULT (all-phases) selection,
    # which carries no topology override at all.
    (repo / "ciu.global.instance.toml.j2").write_text(
        ROOT_TOPOLOGY.replace(
            '[ciu.instance]\nservice_profiles = ["peer"]\n\n', "",
        ),
        encoding="utf-8",
    )
    assert _dir_up(monkeypatch, repo, stack) == 0
    body = _rendered(stack)
    assert 'topo_host = "base-default"' in body
    assert f'topo_port = "{DISK_CHAIN_PORT}"' in body


@pytest.mark.ciu_test_repo_reader
def test_single_stack_selection_carries_the_override_and_the_facts(repo):
    """The resolver returns both halves; the facts-only wrapper is unchanged."""
    stack = _stack(repo)
    context, overrides = engine.single_stack_selection(repo, stack)
    assert context["selected_profiles"] == ["peer"]
    assert overrides == {"services": {"redis": {"internal_host": "profile-peer"}}}
    assert engine.single_stack_ciu_context(repo, stack) == context


def test_the_dir_path_never_applies_a_compose_profiles_override(repo, monkeypatch):
    """CIU-221's open half stays open: no `env_overrides`/`compose_profiles`."""
    stack = _stack(repo)
    seen: dict = {}

    def record_global(working_dir, repo_root, **kwargs):
        seen["kwargs"] = kwargs
        return {"topology": {}, "deploy": {}}

    monkeypatch.setattr(engine.config_model, "render_global_chain", record_global)
    monkeypatch.setattr(engine, "check_runtime_dependencies", lambda: None)
    monkeypatch.setattr(engine, "bootstrap_workspace_env", lambda **_k: None)
    monkeypatch.setattr(engine, "enforce_standalone_root", lambda _d: None)
    monkeypatch.setattr(engine, "resolve_env_root", lambda *_a: repo)
    monkeypatch.setattr(engine, "configure_logging", lambda _l: None)
    monkeypatch.setattr(engine.config_model, "render_stack", lambda *_a, **_k: {})
    with pytest.raises(ValueError):
        # No selection record / no compose inputs are configured here; the
        # render context is what this test reads, so a later refusal is fine.
        engine.main_execution(
            working_dir=stack, dry_run=True, define_root=repo,
            derive_ciu_context=True,
        )
    assert "compose_profiles" not in seen["kwargs"]
    assert "topology_overrides" not in seen["kwargs"], (
        "the override is merged AFTER the chain render, exactly as profile mode"
    )
