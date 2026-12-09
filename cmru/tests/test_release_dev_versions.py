from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli
from cmru.version import ReleasePlanRefused


def _record_block(*, internal: bool) -> str:
    return f'''[versions.targets."oci.private"]
mode = "single"
constraint = "*"

[versions.targets."oci.private".oci]
image = "registry.example.test/team/tool"
tag = "v{{version}}"
internal = {str(internal).lower()}

[versions.targets."oci.private".resolved]
version = "1.2.3"
resolved_at = "2026-12-01T00:00:00Z"
age_cutoff = "2026-11-17T00:00:00Z"
age_window_days = 0
internal = {str(internal).lower()}
resolved_regime = "dev-build"

[versions.targets."oci.private".resolved.sources.oci]
version = "1.2.3"
released_at = "2026-11-30T00:00:00Z"
age_source = "fixture"
tag = "v1.2.3"
'''


def _project_config(tmp_path: Path, *, internal: bool):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    config_path = project_root / "cmru.toml"
    config_path.write_text(
        "[project]\nid = \"demo\"\n\n" + _record_block(internal=internal),
        encoding="utf-8",
    )
    configs = {"demo": SimpleNamespace(project_root=project_root)}
    return repo, config_path, configs


def test_internal_dev_build_record_is_refused_with_target_and_remedy(tmp_path):
    repo, config_path, configs = _project_config(tmp_path, internal=True)
    before = config_path.read_bytes()
    vargs = SimpleNamespace(
        allow_dev_versions=False, dry_run=False, resolve_versions=False,
    )

    with pytest.raises(ReleasePlanRefused) as refused:
        cli._check_release_dev_versions(
            config_path, repo, configs, ["demo"], vargs,
        )

    assert "demo:oci.private" in str(refused.value)
    assert "resolved_regime=dev-build" in str(refused.value)
    assert "cmru versions resolve" in str(refused.value)
    assert "--resolve-versions" in str(refused.value)
    assert config_path.read_bytes() == before


def test_override_prints_each_dev_target_and_keeps_record_bytes_unchanged(
    tmp_path, capsys,
):
    repo, config_path, configs = _project_config(tmp_path, internal=True)
    before = config_path.read_bytes()
    vargs = SimpleNamespace(
        allow_dev_versions=True, dry_run=False, resolve_versions=False,
    )

    cli._check_release_dev_versions(config_path, repo, configs, ["demo"], vargs)

    output = capsys.readouterr().out
    assert "demo:oci.private" in output
    assert "resolved_regime=dev-build" in output
    assert "reason:" in output
    assert config_path.read_bytes() == before


def test_external_dev_build_record_does_not_require_override(tmp_path, capsys):
    repo, config_path, configs = _project_config(tmp_path, internal=False)
    before = config_path.read_bytes()
    vargs = SimpleNamespace(
        allow_dev_versions=False, dry_run=False, resolve_versions=False,
    )

    cli._check_release_dev_versions(config_path, repo, configs, ["demo"], vargs)

    assert capsys.readouterr().err == ""
    assert config_path.read_bytes() == before


def test_root_internal_dev_build_record_is_reported_once(tmp_path):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    orchestration = repo / "cmru.orchestration.toml"
    orchestration.write_text(
        "[versions]\n" + _record_block(internal=True)
        + '\n[orchestration.project.demo]\nconfig = "demo/cmru.toml"\n',
        encoding="utf-8",
    )
    (project_root / "cmru.toml").write_text("[project]\nid = \"demo\"\n", encoding="utf-8")
    configs = {"demo": SimpleNamespace(project_root=project_root)}

    findings = cli._release_dev_build_internal_targets(
        orchestration, repo, configs, ["demo"],
    )

    assert findings == [("root:oci.private", findings[0][1])]
    assert "does not prove a released artifact" in findings[0][1]
