"""Estate-wide host-to-lane environment forwarding contracts."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tomllib

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
LANE = "tester-unified"
VARIABLE = "PYTEST_XDIST_AUTO_NUM_WORKERS"


def _host_value_reaches_assay(root_gate, project_gate, assay_file, lane_name, variable):
    run_gate_lane = project_gate.get("lanes", {}).get(lane_name, {})
    environment_name = run_gate_lane.get("environment")

    # Run-Gate resolves a project environment as a whole-table shadow of the
    # central one, including when that project table omits forward_env.
    project_environments = project_gate.get("environments", {})
    if environment_name in project_environments:
        effective_environment = project_environments[environment_name]
    else:
        effective_environment = root_gate.get("environments", {}).get(environment_name)
    if not isinstance(effective_environment, dict):
        return False

    # Assay's effective passthrough is the union of project defaults and the lane list.
    defaults = assay_file.get("defaults", {}).get("env_passthrough", [])
    assay_lane_name = run_gate_lane.get("assay_lane") or lane_name
    lane_passthrough = assay_file.get("lanes", {}).get(assay_lane_name, {}).get(
        "env_passthrough", []
    )
    effective_passthrough = set(defaults) | set(lane_passthrough)
    return (
        variable in effective_environment.get("forward_env", [])
        and variable in effective_passthrough
    )


@pytest.fixture
def gate_configs():
    if not (REPO_ROOT / ".git").exists():
        pytest.skip("host environment policy is checked only in a complete estate checkout")
    return (
        tomllib.loads((REPO_ROOT / "run-gate.root.toml").read_text(encoding="utf-8")),
        tomllib.loads((REPO_ROOT / "nyxloom" / "run-gate.toml").read_text(encoding="utf-8")),
        tomllib.loads((REPO_ROOT / "nyxloom" / "assay.toml").read_text(encoding="utf-8")),
    )


def test_host_owned_xdist_cap_reaches_the_bound_assay_lane(gate_configs):
    root_gate, project_gate, assay_file = gate_configs
    assert _host_value_reaches_assay(
        root_gate, project_gate, assay_file, LANE, VARIABLE
    )


def test_environment_forwarding_oracle_rejects_each_missing_hop(gate_configs):
    root_gate, project_gate, assay_file = gate_configs
    lane_environment = project_gate["lanes"][LANE]["environment"]

    missing_root_hop = deepcopy(root_gate)
    missing_root_hop["environments"][lane_environment]["forward_env"].remove(VARIABLE)
    assert not _host_value_reaches_assay(
        missing_root_hop, project_gate, assay_file, LANE, VARIABLE
    )

    missing_assay_hop = deepcopy(assay_file)
    missing_assay_hop["lanes"][LANE]["env_passthrough"].remove(VARIABLE)
    assert not _host_value_reaches_assay(
        root_gate, project_gate, missing_assay_hop, LANE, VARIABLE
    )

    wrong_environment = deepcopy(project_gate)
    wrong_environment["lanes"][LANE]["environment"] = "tester-unified-rust"
    assert not _host_value_reaches_assay(
        root_gate, wrong_environment, assay_file, LANE, VARIABLE
    )

    wrong_assay_lane = deepcopy(project_gate)
    wrong_assay_lane["lanes"][LANE]["assay_lane"] = "session-extract"
    assert not _host_value_reaches_assay(
        root_gate, wrong_assay_lane, assay_file, LANE, VARIABLE
    )

    project_environment_shadow = deepcopy(project_gate)
    project_environment_shadow.setdefault("environments", {})[
        lane_environment
    ] = {"forward_env": []}
    assert not _host_value_reaches_assay(
        root_gate, project_environment_shadow, assay_file, LANE, VARIABLE
    )


def test_assay_project_default_passthrough_is_effective(gate_configs):
    root_gate, project_gate, assay_file = gate_configs
    defaults_passthrough = deepcopy(assay_file)
    defaults_passthrough.setdefault("defaults", {})["env_passthrough"] = [VARIABLE]
    defaults_passthrough["lanes"][LANE].pop("env_passthrough", None)

    assert _host_value_reaches_assay(
        root_gate, project_gate, defaults_passthrough, LANE, VARIABLE
    )
