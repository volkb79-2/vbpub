"""KI-233 refresh commands must reproduce the record's own owning context."""

from __future__ import annotations

import shlex
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import versions


def _result(target_id: str = "pypi.demo") -> versions.TargetResult:
    now = datetime(2026, 12, 14, tzinfo=timezone.utc)
    return versions.TargetResult(
        target_id=target_id,
        version="1.2.3",
        resolved_at=now,
        age_cutoff=now - timedelta(days=14),
        sources={},
        override=False,
        reason=None,
        expires=None,
        owner="demo",
        age_window_days=14,
    )


def _stale_record(resolved_regime: str = "released") -> dict[str, object]:
    return {
        "version": "1.2.3",
        "resolved_at": "2026-01-01T00:00:00Z",
        "resolved_regime": resolved_regime,
    }


def _project_record_command(
    root: Path,
    *,
    resolved_regime: str = "released",
) -> dict:
    forge = SimpleNamespace(
        versions={},
        projects={"demo": SimpleNamespace(
            versions={"targets": {"pypi.demo": {"resolved": _stale_record(resolved_regime)}}},
        )},
    )
    return versions._recorded_versions(
        forge,
        {},
        {"demo": {"pypi.demo": _result()}},
        {"demo": {"pypi.demo": {"mode": "single", "constraint": "*"}}},
        now=datetime(2026, 12, 14, tzinfo=timezone.utc),
        report_config=root,
        orchestration_config=root,
    )[0]


def test_project_refresh_command_uses_root_config_and_positional_project():
    root = Path("/srv/repo copy/cmru.orchestration.toml")
    command = versions._record_refresh_command(root, "pypi.demo", project="demo project")

    assert shlex.split(command) == [
        "cmru", "versions", "resolve",
        "--config", str(root), "demo project", "--target", "pypi.demo",
    ]


def test_root_refresh_command_names_root_config_without_a_project():
    root = Path("/srv/repo/cmru.orchestration.toml")
    command = versions._record_refresh_command(root, "pypi.demo")

    assert shlex.split(command) == [
        "cmru", "versions", "resolve",
        "--config", str(root), "--target", "pypi.demo",
    ]


@pytest.mark.parametrize(
    ("resolved_regime", "expected"),
    (("dev-build", True), ("released", False)),
)
def test_project_refresh_command_reproduces_the_records_regime(
    tmp_path: Path, resolved_regime: str, expected: bool,
):
    root = tmp_path / "cmru.orchestration.toml"
    record = _project_record_command(root, resolved_regime=resolved_regime)
    argv = shlex.split(record["refresh_record"])

    assert record["stale_record"] is True
    assert ("--dev-build" in argv) is expected
    assert argv[argv.index("--config") + 1] == str(root)
    assert argv.index("demo") < argv.index("--target")
    assert argv[-2:] == ["--target", "pypi.demo"]


def test_project_refresh_command_is_none_without_a_known_orchestration_root(
    tmp_path: Path,
):
    project_config = tmp_path / "demo" / "cmru.toml"
    record = versions._recorded_versions(
        SimpleNamespace(
            versions={},
            projects={"demo": SimpleNamespace(
                versions={"targets": {"pypi.demo": {"resolved": _stale_record()}}},
            )},
        ),
        {},
        {"demo": {"pypi.demo": _result()}},
        {"demo": {"pypi.demo": {"mode": "single", "constraint": "*"}}},
        now=datetime(2026, 12, 14, tzinfo=timezone.utc),
        report_config=project_config,
    )[0]

    assert record["stale_record"] is True
    assert record["refresh_record"] is None
