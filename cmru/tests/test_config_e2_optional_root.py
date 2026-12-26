"""E2′: [github] and [targets] are optional for resolve-only configs.

A project ``cmru.toml`` or orchestration root that declares only ``[versions]``
loads without ``[github]``/``[targets]``; ``cmru versions`` preview/resolve work
on it; every verb that needs forge/registry facts fails closed with a message
that names the missing table instead of crashing on ``None`` or inventing one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from cmru import cli, config, doctor, getpy, versions


PROJECT_RESOLVE_ONLY = f'''schema_version = 1

[runtime]
kind = "none"

[project]
id = "demo"
description = "Resolve-only demo"
prefix = "demo-v"
artifacts = ["wheel"]
template_revision = 4

[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"
artifact_dirs = ["dist"]

[versions]
age_window_days = 14

[versions.targets."pypi.requests"]
mode = "single"
constraint = ">=2.31.0,<3.0.0"

[versions.targets."pypi.requests".pypi]
name = "requests"
registry = "https://pypi.org"

[steps.run-tests]
quiet = true
commands = [{{ label = "test", argv = ["true"], cwd = "." }}]

[steps.build]
quiet = true
commands = [{{ label = "build", argv = ["true"], cwd = "." }}]

[steps.push]
quiet = true
commands = [{{ label = "push", argv = ["true"], cwd = "." }}]
'''


def _project_only(tmp_path: Path, text: str = PROJECT_RESOLVE_ONLY) -> Path:
    path = tmp_path / "cmru.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _root_resolve_only(tmp_path: Path) -> Path:
    demo = tmp_path / "demo"
    demo.mkdir()
    (demo / "cmru.toml").write_text(PROJECT_RESOLVE_ONLY, encoding="utf-8")
    path = tmp_path / "cmru.orchestration.toml"
    path.write_text(
        '''schema_version = 1

[orchestration]
project_order = ["demo"]
default_steps = ["run-tests", "build", "push"]
execution_mode = "project-first"

[orchestration.project.demo]
config = "demo/cmru.toml"
depends_on = []
''',
        encoding="utf-8",
    )
    return path


def test_project_config_without_github_and_targets_loads(tmp_path):
    forge = config.load_forge_config(_project_only(tmp_path))
    assert forge.github is None and forge.targets is None
    assert list(forge.projects) == ["demo"]


def test_project_config_with_only_one_table_is_refused(tmp_path, capsys):
    text = PROJECT_RESOLVE_ONLY.replace(
        "[runtime]\n",
        '[github]\nowner = "o"\nrepo = "r"\nowner_type = "org"\ntoken_source = "cmru"\n\n[runtime]\n',
    )
    with pytest.raises(SystemExit) as error:
        config.load_forge_config(_project_only(tmp_path, text))
    assert error.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "[targets]" in diagnostic and "declare both" in diagnostic


def test_orchestration_root_without_github_targets_and_cleanup_loads(tmp_path):
    forge = config.load_forge_config(_root_resolve_only(tmp_path), require_orchestration=True)
    assert forge.github is None and forge.targets is None and forge.cleanup is None
    assert list(forge.projects) == ["demo"]


def test_orchestration_root_with_github_still_requires_cleanup(tmp_path, capsys):
    path = _root_resolve_only(tmp_path)
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "schema_version = 1\n",
        'schema_version = 1\n\n[github]\nowner = "o"\nrepo = "r"\nowner_type = "org"\n'
        'token_source = "cmru"\n\n[targets]\nhost = "github"\nregistry = []\n',
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        config.load_forge_config(path, require_orchestration=True)
    assert error.value.code == 2
    assert "[cleanup] is required" in capsys.readouterr().err


def _stub_candidates(monkeypatch):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    candidate = versions.registry.Candidate("2.32.0", now - timedelta(days=100), "fixture")
    monkeypatch.setattr(
        versions, "candidates", lambda _family, _source, *_args: {"2.32.0": candidate},
    )


def test_versions_preview_works_on_resolve_only_project_config(tmp_path, monkeypatch, capsys):
    cfg = _project_only(tmp_path)
    _stub_candidates(monkeypatch)
    rc = versions.main(["preview", "demo", "--config", str(cfg), "--json"])
    assert rc in (0, versions.exit_codes.REFUSED)
    assert "pypi.requests" in capsys.readouterr().out


def test_versions_resolve_dry_run_works_on_resolve_only_project_config(
    tmp_path, monkeypatch, capsys,
):
    cfg = _project_only(tmp_path)
    _stub_candidates(monkeypatch)
    before = cfg.read_bytes()
    assert versions.main(["resolve", "demo", "--config", str(cfg), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Dry run: no files written." in out
    assert cfg.read_bytes() == before


def test_release_fails_closed_naming_the_missing_github_table(tmp_path, capsys):
    cfg = _project_only(tmp_path)
    rc = cli.main(["release", "--dry-run", "--config", str(cfg)])
    assert rc == 2
    assert "[github]" in capsys.readouterr().err


def test_cleanup_policy_fails_closed_naming_the_missing_github_table(tmp_path, capsys):
    cfg = _project_only(tmp_path)
    rc = cli.main(["cleanup", "--policy", "--config", str(cfg), "--dry-run"])
    assert rc == 2
    assert "[github]" in capsys.readouterr().err


def test_resolve_fails_closed_naming_the_missing_github_table(tmp_path, capsys):
    cfg = _project_only(tmp_path)
    rc = cli.main(["resolve", "demo", "--config", str(cfg)])
    assert rc == 2
    assert "[github]" in capsys.readouterr().err


def test_installer_render_fails_closed_naming_the_missing_github_table(tmp_path):
    cfg = _project_only(tmp_path)
    with pytest.raises(getpy.RenderError, match=r"\[github\] is required to render get\.py"):
        getpy.render_from_config("demo", cfg)


def test_doctor_credentials_reports_skip_for_resolve_only_config(tmp_path, monkeypatch):
    cfg = _project_only(tmp_path)
    monkeypatch.chdir(tmp_path)
    for name in doctor.CREDENTIAL_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    result = doctor.check_credentials()
    assert result.status == "skip"
    assert "resolve-only" in result.summary
