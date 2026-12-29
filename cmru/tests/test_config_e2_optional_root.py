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


def test_tool_deps_fails_closed_naming_the_missing_github_table(tmp_path, capsys):
    """E2′: tool-deps reads GitHub releases, so a resolve-only root refuses
    (exit 2) naming [github] even when no project declares a tool dependency
    and no --refresh was asked; it must never crash on the absent table."""
    root = _root_resolve_only(tmp_path)
    rc = cli.main(["tool-deps", "demo", "--config", str(root)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "cmru tool-deps requires [github]" in err


def test_tool_deps_refuses_a_resolve_only_root_without_a_selected_dependency(tmp_path, capsys):
    """The guard stands on its own: with no dependency declared anywhere, a
    resolve-only root is still refused at the [github] check (the crash this
    test pins was ``github_config.owner`` on None)."""
    from cmru import tool_deps

    root = _root_resolve_only(tmp_path)
    rc = tool_deps.tool_deps_main(["demo", "--json", "--config", str(root)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "cmru tool-deps requires [github]" in err
    assert "AttributeError" not in err


def test_tool_deps_on_a_config_with_github_and_no_declared_dependency_is_a_no_op(monkeypatch, tmp_path, capsys):
    """Control: the same verb on a config that DOES declare [github] still
    reaches its ordinary no-op path (nothing invented, nothing refused)."""
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v", project_root=tmp_path)
    github = cli.GitHubConfig("o", "r", "tok", "org")
    loaded = (
        tmp_path, {"demo": project}, ["demo"], ["demo"], [], "project-first", {},
        cli.CleanupConfig([], [], [], []), github, cli.ReleaseEnvConfig({}, None),
    )
    monkeypatch.setattr(cli, "_resolve_config", lambda _arg: tmp_path / "cmru.orchestration.toml")
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    from cmru import tool_deps

    assert tool_deps.tool_deps_main(["demo"]) == 0
    assert "no project declares a tool dependency" in capsys.readouterr().out


def test_apply_release_env_accepts_a_resolve_only_config_without_inventing_github_facts(monkeypatch):
    """E2′: apply_release_env(github=None, ...) applies declared env and
    reserved-key checks, and writes NO GITHUB_* repository facts."""
    import os

    for name in ("GITHUB_USERNAME", "GITHUB_REPO", "GITHUB_OWNER_TYPE", "REGISTRY",
                 "GITHUB_PUSH_PAT", "GITHUB_TOKEN", "CMRU_GIT_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    cli.apply_release_env(None, cli.ReleaseEnvConfig({"CMRU_TEST_E2": "v"}, None))
    assert os.environ["CMRU_TEST_E2"] == "v"
    for name in ("GITHUB_USERNAME", "GITHUB_REPO", "GITHUB_OWNER_TYPE", "REGISTRY",
                 "GITHUB_PUSH_PAT", "GITHUB_TOKEN", "CMRU_GIT_AUTH_TOKEN"):
        assert name not in os.environ, name


def test_orchestration_root_with_only_one_of_github_targets_is_refused(tmp_path, capsys):
    """E2′ both-or-neither for the ORCHESTRATION root: [github] alone is
    refused naming [targets] (the mirror of the project-config case)."""
    path = _root_resolve_only(tmp_path)
    text = path.read_text(encoding="utf-8").replace(
        "schema_version = 1\n",
        'schema_version = 1\n\n[github]\nowner = "o"\nrepo = "r"\nowner_type = "org"\n'
        'token_source = "cmru"\n',
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        config.load_forge_config(path, require_orchestration=True)
    assert error.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "[targets] is missing" in diagnostic and "declare both" in diagnostic


def test_orchestration_root_bad_schema_version_is_refused(tmp_path, capsys):
    """E2′: the orchestration root keeps the strict schema_version = 1 gate."""
    path = _root_resolve_only(tmp_path)
    text = path.read_text(encoding="utf-8").replace("schema_version = 1\n", "schema_version = 2\n", 1)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        config.load_forge_config(path, require_orchestration=True)
    assert error.value.code == 2
    assert "schema_version must be exactly 1" in capsys.readouterr().err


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
