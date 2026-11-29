"""B601: every ``gate/tests`` file is in the `tooling-tests` lane or excluded by name.

The lane names its files one at a time, so a new ``gate/tests/test_*.py`` was in
no short pre-merge lane and a `tooling-tests` PASS said nothing about it. This
check fails when a file is in neither the lane's argv nor the exclusion table
below, when an exclusion names a file that no longer exists, or when an
exclusion is also in the lane. Every exclusion carries the reason the file is
not collected here: what it needs that this lane lacks, or that `tester-unified`
collects the whole suite and this lane does not repeat it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from gate.tests.support import PROJECT_ROOT

RUN_GATE_FILE = PROJECT_ROOT / "run-gate.toml"
LANE = "tooling-tests"
GATE_TESTS = PROJECT_ROOT / "gate" / "tests"

# path -> why this lane does not run it
EXCLUSIONS: dict[str, str] = {
    "gate/tests/test_analysis_r2_pilot.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_analysis_r2_pilot_host_check.py": (
        "host-side checks of a real B131 pilot's evidence after the judge "
        "container exits; needs that run's artifacts, not a lane-only checkout"
    ),
    "gate/tests/test_b105_report_check_real_plan.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_b110_pilot_report_check.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_b110_screen_report_check.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_dependency_purity.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_distribution_build_release.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_distribution_release_wheel.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_gate_failure_diagnostics.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_go_helper_is_packaged.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_javascript_qualification_node_version.py": (
        "needs a Node toolchain on PATH (gate/tests/node_toolchain.py); the "
        "tester-unified image ships none"
    ),
    "gate/tests/test_qualify_sql.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_resource_limit_cgroup.py": (
        "needs the tester-unified outer runner's resource-observer socket and "
        "live cgroup v2 ancestor counters (ASSAY_RESOURCE_OBSERVER_SOCKET)"
    ),
    "gate/tests/test_self_hosting.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_standalone.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/test_verdict_schema_wheel.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/qualification/test_go_r1_real.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
    "gate/tests/qualification/test_javascript_real_vitest.py": (
        "not yet evaluated for this lane; collected by tester-unified"
    ),
}


def _lane_test_paths() -> set[str]:
    config = tomllib.loads(RUN_GATE_FILE.read_text(encoding="utf-8"))
    lane = config["lanes"][LANE]
    paths: set[str] = set()
    for argument in lane["argv"]:
        if not isinstance(argument, str):
            continue
        for token in argument.split():
            if token.startswith("gate/tests/") and token.endswith(".py"):
                paths.add(token)
    return paths


def test_every_gate_test_file_is_in_the_tooling_lane_or_excluded() -> None:
    lane_paths = _lane_test_paths()
    collected = {
        path.relative_to(PROJECT_ROOT).as_posix()
        for path in GATE_TESTS.rglob("test_*.py")
    }

    assert collected, "no gate/tests files found; the check would be vacuous"
    unreported = sorted(collected - lane_paths - set(EXCLUSIONS))
    assert not unreported, (
        "these gate/tests files run in neither the tooling-tests lane nor an "
        "exclusion; add them to run-gate.toml or to EXCLUSIONS with a reason: "
        + ", ".join(unreported)
    )

    duplicated = sorted(set(EXCLUSIONS) & lane_paths)
    assert not duplicated, (
        "these files are both excluded and listed in the tooling-tests lane: "
        + ", ".join(duplicated)
    )

    for path, reason in EXCLUSIONS.items():
        assert (PROJECT_ROOT / path).is_file(), (
            f"stale exclusion: {path} does not exist"
        )
        assert reason.strip(), f"exclusion {path} has no reason"
        assert "\n" not in reason, f"exclusion {path} must be a one-line reason"
