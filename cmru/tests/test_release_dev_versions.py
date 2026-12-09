from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import tomllib

import pytest

from cmru import cli
from cmru.version import ReleasePlanRefused
from cmru import version_registry, versions
from cmru import version_config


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


def _resolve_internal_record(tmp_path: Path, monkeypatch, *, dev_build: bool):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True, exist_ok=True)
    config_path = project_root / "cmru.toml"
    config_path.write_text(
        '''[project]
id = "demo"

[versions]
age_window_days = 14

[versions.targets."oci.private"]
mode = "single"
constraint = "*"
version = "1.2.3"
reason = "fixture pin"

[versions.targets."oci.private".oci]
image = "registry.example.test/team/tool"
tag = "v{version}"
internal = true
''',
        encoding="utf-8",
    )
    target = {
        "mode": "single", "constraint": "*", "version": "1.2.3",
        "reason": "fixture pin",
        "oci": {
            "image": "registry.example.test/team/tool", "tag": "v{version}",
            "internal": True,
        },
    }
    project = SimpleNamespace(
        project_root=project_root, artifacts=[],
        versions={"targets": {"oci.private": target}},
    )
    forge = SimpleNamespace(
        repo_root=repo, versions={"targets": {}, "outputs": {}},
        projects={"demo": project}, orchestration=None,
    )
    context = SimpleNamespace(config_path=config_path, config_kind="project")
    resolved_at = datetime(2026, 12, 9, tzinfo=timezone.utc)
    candidate = version_registry.Candidate(
        "1.2.3", resolved_at - timedelta(days=30), "fixture", "v1.2.3",
    )

    monkeypatch.setattr(versions, "resolve_invocation_context", lambda _path: context)
    monkeypatch.setattr(versions, "load_forge_config", lambda _path: forge)
    monkeypatch.setattr(versions, "_selected_projects", lambda *_args: ["demo"])
    monkeypatch.setattr(versions, "_versions_for_project", lambda *_args: project.versions)
    monkeypatch.setattr(versions, "_resume_path", lambda _path: tmp_path / "resume.json")
    monkeypatch.setattr(versions, "_merged_outputs", lambda *_args: {})
    monkeypatch.setattr(versions, "_native_output_files", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(versions, "_compile_python_constraints", lambda *_args: [])
    monkeypatch.setattr(versions, "candidate_for", lambda *_args, **_kwargs: candidate)

    argv = ["resolve", "demo", "--config", str(config_path)]
    if dev_build:
        argv.append("--dev-build")
    assert versions.main(argv) == 0
    written = tomllib.loads(config_path.read_text(encoding="utf-8"))
    return repo, project_root, config_path, written["versions"]["targets"]["oci.private"]["resolved"]


def test_versions_resolve_records_dev_build_and_released_regimes(tmp_path, monkeypatch):
    _repo, _project_root, _path, released = _resolve_internal_record(
        tmp_path / "released", monkeypatch, dev_build=False,
    )
    _repo, _project_root, _path, dev_build = _resolve_internal_record(
        tmp_path / "dev-build", monkeypatch, dev_build=True,
    )

    assert released["resolved_regime"] == "released"
    assert dev_build["resolved_regime"] == "dev-build"


def test_release_refuses_the_record_written_by_versions_resolve_dev_build(
    tmp_path, monkeypatch,
):
    repo, project_root, config_path, resolved = _resolve_internal_record(
        tmp_path, monkeypatch, dev_build=True,
    )
    assert resolved["resolved_regime"] == "dev-build"
    before = config_path.read_bytes()
    configs = {"demo": SimpleNamespace(project_root=project_root)}
    vargs = SimpleNamespace(
        allow_dev_versions=False, dry_run=False, resolve_versions=False,
    )

    with pytest.raises(ReleasePlanRefused) as refused:
        cli._check_release_dev_versions(config_path, repo, configs, ["demo"], vargs)

    message = str(refused.value)
    assert "demo:oci.private" in message
    assert "resolved_regime=dev-build" in message
    assert "cmru versions resolve" in message
    assert "--resolve-versions" in message
    assert config_path.read_bytes() == before


def test_release_override_accepts_the_written_dev_build_record_without_editing_it(
    tmp_path, monkeypatch, capsys,
):
    repo, project_root, config_path, resolved = _resolve_internal_record(
        tmp_path, monkeypatch, dev_build=True,
    )
    assert resolved["resolved_regime"] == "dev-build"
    before = config_path.read_bytes()
    configs = {"demo": SimpleNamespace(project_root=project_root)}
    vargs = SimpleNamespace(
        allow_dev_versions=True, dry_run=False, resolve_versions=False,
    )

    cli._check_release_dev_versions(config_path, repo, configs, ["demo"], vargs)

    output = capsys.readouterr()
    assert "demo:oci.private" in output.out + output.err
    assert "resolved_regime=dev-build" in output.out + output.err
    assert config_path.read_bytes() == before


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


def test_root_dev_build_record_is_not_duplicated_for_an_inheriting_project_overlay(tmp_path):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    orchestration = repo / "cmru.orchestration.toml"
    orchestration.write_text(
        "[versions]\n" + _record_block(internal=True), encoding="utf-8",
    )
    (project_root / "cmru.toml").write_text(
        '''[project]
id = "demo"

[versions.targets."oci.private"]
mode = "single"
constraint = "*"

[versions.targets."oci.private".oci]
image = "registry.example.test/team/tool"
tag = "v{version}"
internal = true
''',
        encoding="utf-8",
    )
    configs = {"demo": SimpleNamespace(project_root=project_root)}

    findings = cli._release_dev_build_internal_targets(
        orchestration, repo, configs, ["demo"],
    )

    assert [name for name, _reason in findings] == ["root:oci.private"]


def test_version_record_scan_refuses_an_os_read_error(tmp_path, monkeypatch):
    repo, config_path, configs = _project_config(tmp_path, internal=True)
    original_read_text = Path.read_text

    def fail_project_read(path, *args, **kwargs):
        if path == config_path:
            raise PermissionError("fixture access denied")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_project_read)
    with pytest.raises(ReleasePlanRefused, match="cannot read release version records.*fixture access denied"):
        cli._release_dev_build_internal_targets(config_path, repo, configs, ["demo"])


def test_version_record_scan_handles_invalid_parser_target_shapes(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    orchestration = repo / "cmru.orchestration.toml"
    orchestration.write_text("[versions]\n", encoding="utf-8")
    (project_root / "cmru.toml").write_text("[project]\nid = \"demo\"\n", encoding="utf-8")

    responses = iter(({"targets": []}, {"targets": []}))
    monkeypatch.setattr(version_config, "parse_versions_section", lambda *_args: next(responses))
    assert cli._release_dev_build_internal_targets(
        orchestration, repo, {}, ["demo"],
    ) == []

    responses = iter((
        {"targets": {"malformed": None}},
        {"targets": {}},
    ))
    monkeypatch.setattr(version_config, "parse_versions_section", lambda *_args: next(responses))
    assert cli._release_dev_build_internal_targets(
        orchestration, repo, {}, ["demo"],
    ) == []


def _stub_dry_release_child(monkeypatch, repo: Path, changed):
    workspace = SimpleNamespace(path=repo, base="fixture-base")
    monkeypatch.setattr(cli, "_transaction_workspace_from_env", lambda _root: workspace)
    monkeypatch.setattr(cli, "_validate_release_body_handlers", lambda *_args: None)
    monkeypatch.setattr(cli, "_prepare_dry_run_external_versions", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("cmru.version.detect_changed_projects", lambda *_args, **_kwargs: changed)
    monkeypatch.setattr(cli, "_known_project_scope_names", lambda _configs: frozenset())
    monkeypatch.setattr(cli, "_check_release_tool_dependencies", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_release_version_plan", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_refuse_existing_release_targets", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_release_gates_plan", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_announce_gates_skipped", lambda *_args: None)
    monkeypatch.setattr(cli, "_preview_release_bodies", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("cmru.version.release_cmd", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli.transaction, "mark_plan_refused", lambda *_args: None)
    return workspace


def test_dry_release_child_resolves_requested_versions_only_once(monkeypatch, tmp_path):
    configs = {"demo": SimpleNamespace(name="demo")}
    workspace = _stub_dry_release_child(monkeypatch, tmp_path, changed=[])
    calls = []

    def mark_resolved(_repo, _candidate, vargs, _names, *, expected_base):
        calls.append(expected_base)
        vargs._release_versions_resolved = True
        return True

    monkeypatch.setattr(cli, "_resolve_versions_for_release", mark_resolved)
    vargs = SimpleNamespace(
        dry_run=True, resolve_versions=True, from_worktree=False,
        allow_tag_ahead_of_head=False, allow_stale_tool_deps=False,
        minor=False, major=False, set_version=None, no_build=False,
        config="demo/cmru.toml", allow_dev_versions=False,
    )

    cli._release_child(
        vargs, tmp_path, configs, configs, ["demo"], ["demo"],
        SimpleNamespace(), SimpleNamespace(), None,
    )

    assert workspace.path == tmp_path
    assert calls == ["fixture-base"]


def test_release_child_converts_dev_build_record_to_typed_plan_refusal(
    monkeypatch, tmp_path, capsys,
):
    repo, _config_path, configs = _project_config(tmp_path, internal=True)
    workspace = _stub_dry_release_child(
        monkeypatch, repo, changed=[("demo", configs["demo"], "demo-v1.2.3", "patch")],
    )
    vargs = SimpleNamespace(
        dry_run=True, resolve_versions=False, from_worktree=False,
        allow_tag_ahead_of_head=False, allow_stale_tool_deps=False,
        minor=False, major=False, set_version=None, no_build=False,
        config="demo/cmru.toml", allow_dev_versions=False,
    )

    with pytest.raises(SystemExit) as exited:
        cli._release_child(
            vargs, repo, configs, configs, ["demo"], ["demo"],
            SimpleNamespace(), SimpleNamespace(), None,
        )

    assert workspace.path == repo
    assert exited.value.code == cli.exit_codes.REFUSED == 4
    error = capsys.readouterr().err
    assert "internal target(s): demo:oci.private (resolved_regime=dev-build)" in error

def test_missing_project_config_has_no_dev_build_records(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    assert cli._release_dev_build_internal_targets(
        repo / "cmru.orchestration.toml", repo, (), ["demo"],
    ) == []


@pytest.mark.parametrize("configs", [{}, ()], ids=["missing-entry", "non-mapping"])
def test_project_config_fallback_finds_internal_dev_build_record(tmp_path, configs):
    repo, config_path, _ = _project_config(tmp_path, internal=True)

    findings = cli._release_dev_build_internal_targets(
        config_path, repo, configs, ["demo"],
    )

    assert [name for name, _reason in findings] == ["demo:oci.private"]


@pytest.mark.parametrize(
    "contents",
    [
        "[versions\n",
        '[versions]\nunknown = 1\n',
    ],
    ids=["invalid-toml", "invalid-versions-section"],
)
def test_existing_unparseable_project_config_is_a_typed_refusal(tmp_path, contents):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    config_path = project_root / "cmru.toml"
    config_path.write_text(contents, encoding="utf-8")

    with pytest.raises(ReleasePlanRefused, match="cannot parse release version records"):
        cli._release_dev_build_internal_targets(
            config_path, repo, {}, ["demo"],
        )


def test_existing_non_utf8_project_config_is_a_typed_refusal(tmp_path):
    repo = tmp_path / "repo"
    project_root = repo / "demo"
    project_root.mkdir(parents=True)
    config_path = project_root / "cmru.toml"
    config_path.write_bytes(b"\xff")

    with pytest.raises(ReleasePlanRefused, match="cannot decode release version records"):
        cli._release_dev_build_internal_targets(
            config_path, repo, {}, ["demo"],
        )
