"""Behavioral witnesses for release-gate coverage gaps.

These cases exercise the public diagnostic and contextual-selection edges that
the normal happy-path suite does not reach.  They deliberately assert the
refusal or output, rather than merely executing a line for coverage.
"""
from __future__ import annotations

import io
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, cli_support, config, getpy, resolve as resolve_module, runner, scaffold, standards, tester_gate, tool_deps
from cmru.cli_support import select_target_names


@pytest.fixture(autouse=True)
def _no_untagged_publication_record(monkeypatch):
    """KI-98: these tests drive the release transaction with a fake (non-git) workspace; the
    untagged-publication record is covered by tests/test_cli_abandon.py, not here."""
    monkeypatch.setattr(cli.transaction, "start_untagged_publication_record", lambda *a, **k: None)
    monkeypatch.setattr(cli.transaction, "mark_untagged_publication_started", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def default_source_for_synthetic_release_workspaces(monkeypatch):
    monkeypatch.setattr(cli.transaction, "read_release_source", lambda *_args: None)
    monkeypatch.setattr(cli.transaction, "source_git_root_for_projects", lambda root, _projects: root)


def _loaded(projects, order=None):
    order = list(order or projects)
    return (
        Path("/repo"), projects, order, order, ["run-tests"], "project-first",
        {}, None, cli.GitHubConfig("owner", "repo", "token", "user"),
        cli.ReleaseEnvConfig({}, None),
    )


def _minimal_project(name: str = "demo") -> str:
    return f'''schema_version = 1

[runtime]
kind = "none"

[project]
id = "{name}"
description = "{name} project"
prefix = "{name}-v"
artifacts = ["wheel"]

[project.version]
strategy = "scm"
bump = "patch"

[project.release]
git_tag = true
build_step = "build"

[steps.run-tests]
quiet = true
commands = [{{label = "test", argv = ["true"], cwd = "."}}]

[steps.build]
quiet = true
commands = [{{label = "build", argv = ["true"], cwd = "."}}]

[steps.push]
quiet = true
commands = [{{label = "push", argv = ["true"], cwd = "."}}]
'''


def test_selector_uses_declared_order_for_an_estate_without_context():
    assert select_target_names(None, {"a": object(), "b": object()}, ["b", "a"]) == ["b", "a"]


def test_config_parser_refuses_io_and_reserved_names(tmp_path, monkeypatch):
    path = tmp_path / "cmru.toml"
    path.write_text(_minimal_project(), encoding="utf-8")
    original_open = Path.open

    def fail_open(self, *args, **kwargs):
        if self == path:
            raise OSError("permission denied")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_open)
    with pytest.raises(SystemExit):
        config._read_toml(path, "cmru.toml")

    reserved = tmp_path / "reserved" / "cmru.toml"
    reserved.parent.mkdir()
    reserved.write_text(_minimal_project("all"), encoding="utf-8")
    with pytest.raises(SystemExit):
        config._parse_project_document(reserved, require_repository_facts=False)


def test_project_config_rejects_one_central_fact_duplicate(tmp_path):
    path = tmp_path / "cmru.toml"
    path.write_text(
        "schema_version = 1\n[github]\nowner = 'o'\nrepo = 'r'\nowner_type = 'user'\ntoken_source = 'cmru'\n\n"
        + _minimal_project().split("schema_version = 1\n", 1)[1],
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        config._parse_project_document(path, require_repository_facts=False)


def test_invocation_context_is_immutable():
    context = config.InvocationContext(
        Path("/repo/cmru.toml"), "project", Path("/repo"), "demo", "project"
    )
    with pytest.raises(FrozenInstanceError):
        context.scope = "estate"


def _orchestration_with_entry(tmp_path: Path, entry_name: str, config_path: str) -> Path:
    path = tmp_path / "cmru.orchestration.toml"
    path.write_text(
        f'''schema_version = 1
[github]
owner = "o"
repo = "r"
owner_type = "user"
token_source = "cmru"
[targets]
host = "github"
registry = []
[orchestration]
project_order = ["{entry_name}"]
default_projects = ["{entry_name}"]
default_steps = ["run-tests"]
execution_mode = "project-first"
[orchestration.project.{entry_name}]
config = "{config_path}"
depends_on = []
[cleanup]
release_tag_prefixes = ["*"]
keep_release_tags = []
ghcr_packages = []
ghcr_delete_packages = []
''',
        encoding="utf-8",
    )
    return path


def test_orchestration_rejects_reserved_and_mismatched_project_ids(tmp_path, monkeypatch):
    reserved = _orchestration_with_entry(tmp_path, "all", "all/cmru.toml")
    with pytest.raises(SystemExit):
        config.load_forge_config(reserved, require_orchestration=True)

    mismatch = _orchestration_with_entry(tmp_path, "wanted", "wanted/cmru.toml")
    monkeypatch.setattr(
        config,
        "_parse_project_document",
        lambda *_args, **_kwargs: (SimpleNamespace(name="other"), None, None),
    )
    with pytest.raises(SystemExit):
        config.load_forge_config(mismatch, require_orchestration=True)


def test_context_discovery_refuses_non_file_and_outside_project(tmp_path, monkeypatch):
    bad = tmp_path / "cmru.orchestration.toml"
    bad.mkdir()
    with pytest.raises(SystemExit):
        config.resolve_invocation_context(cwd=tmp_path)

    project = tmp_path / "cmru.toml"
    project.write_text(_minimal_project(), encoding="utf-8")
    outside = tmp_path.parent / "outside-context"
    outside.mkdir()
    monkeypatch.setattr(
        config,
        "_nearest_file",
        lambda _cwd, filename: project if filename == "cmru.toml" else None,
    )
    monkeypatch.setattr(
        config,
        "load_forge_config",
        lambda _path: SimpleNamespace(projects={"demo": object()}),
    )
    with pytest.raises(SystemExit):
        config.resolve_invocation_context(cwd=outside)


def test_context_helpers_cover_standalone_and_invalid_selection(monkeypatch, tmp_path):
    assert config._project_for_directory(SimpleNamespace(orchestration=None), tmp_path) is None
    assert config._refuse_unregistered_project(SimpleNamespace(orchestration=None), tmp_path) is None
    with pytest.raises(SystemExit):
        config.resolve_invocation_context(cwd=tmp_path)

    monkeypatch.setattr(config, "_error", lambda _message: None)
    with pytest.raises(AssertionError, match="unreachable"):
        config.resolve_invocation_context(tmp_path / "wrong-name.toml", cwd=tmp_path)


def test_cli_native_logging_and_candidate_integrity_edges(tmp_path, monkeypatch):
    monkeypatch.setenv("CMRU_NATIVE_RELEASE_LOGGING", "0")
    cli._configure_native_release_logging(tmp_path, append=False)
    monkeypatch.delenv("CMRU_NATIVE_RELEASE_LOGGING", raising=False)
    real_popen = cli.subprocess.Popen
    tee_argv = []

    def recording_popen(*args, **kwargs):
        tee_argv.append(args[0])
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(cli.subprocess, "Popen", recording_popen)
    with cli._native_release_logging_scope():
        cli._configure_native_release_logging(tmp_path, append=True)
        tee = cli._ACTIVE_NATIVE_RELEASE_LOGGING.process
        assert tee.poll() is None
    assert tee.returncode == 0
    assert tee_argv == [["tee", "-a", str(tmp_path / "cmru.release.log")]]
    assert (tmp_path / "cmru.release.log").read_text(encoding="utf-8") == "\n---\n"

    monkeypatch.setattr(cli, "_git", lambda *_args: "actual")
    with pytest.raises(RuntimeError, match="moved HEAD"):
        cli._assert_release_candidate_unchanged(
            tmp_path, "demo", "expected", phase="after build",
        )
    monkeypatch.setattr(cli, "_git", lambda *_args: "same")
    monkeypatch.setattr(
        cli, "_assert_release_gate_source_matches_commit",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("candidate source after build has non-ignored changes")
        ),
    )
    with pytest.raises(RuntimeError, match="non-ignored changes"):
        cli._assert_release_candidate_unchanged(
            tmp_path, "demo", "same", phase="after build",
        )

    marker = object()
    monkeypatch.setattr(cli, "resolve_invocation_context", lambda *_args, **_kwargs: marker)
    assert cli._invocation_context(None) is marker


def test_config_diagnostic_flushes_both_lines(monkeypatch):
    calls = []
    monkeypatch.setattr(
        cli_support,
        "print",
        lambda *args, **kwargs: calls.append((args, kwargs)),
        raising=False,
    )

    cli_support.write_config_diagnostic("bad")

    assert len(calls) == 2
    assert all(call[1]["flush"] is True for call in calls)


def test_cli_file_strategy_rechecks_the_changed_candidate(monkeypatch, tmp_path):
    project = cli.ProjectConfig(
        "demo", {}, {}, prefix="demo-v", version=cli.VersionSpec(strategy="file:VERSION"),
    )
    workspace = cli.transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/release/x", "a" * 40)
    calls = []
    monkeypatch.setattr(cli.transaction, "write_release_progress", lambda *args: None)
    monkeypatch.setattr(cli.transaction, "clear_release_promotion_failure", lambda *_a, **_k: None)
    monkeypatch.setattr(cli.transaction, "push_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "promote_workspace", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli.transaction, "write_release_result", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "apply_project_release_env", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_prepare_release_projects", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_run_release_gates", lambda *args, **kwargs: calls.append("gate"))
    git_calls = []

    def fake_git(*_args, **_kwargs):
        # HEAD is read before and after the gate (it must not move: both
        # "gated"), then after versioning, where the file strategy has committed
        # a version bump ("candidate") that the gate must judge again.
        git_calls.append(1)
        return "gated" if len(git_calls) <= 2 else "candidate"

    monkeypatch.setattr(cli, "_git", fake_git)
    monkeypatch.setattr(cli, "_assert_release_gate_source_matches_commit", lambda *_a, **_k: None)
    monkeypatch.setattr("cmru.version.release_cmd", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_tag_on_head", lambda *args: None)
    cli._release_projects_sequentially(
        tmp_path, {"demo": project}, workspace, ["demo"],
        github_config=cli.GitHubConfig("o", "r", "t", "user"),
        env_config=cli.ReleaseEnvConfig({}, None), no_build=True,
    )
    assert calls == ["gate", "gate"]


def _sequential_release_doubles(monkeypatch, tmp_path, *, receipts):
    """Stub only the collaborators around ``_release_projects_sequentially``'s tag
    decision; the ordering and refusals under test are the product's own."""
    events = []
    monkeypatch.setattr(cli.transaction, "write_release_progress", lambda *args: None)
    monkeypatch.setattr(cli.transaction, "push_backup_branch", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli.transaction, "promote_workspace",
        lambda *args, **kwargs: events.append("promote"),
    )
    monkeypatch.setattr(
        cli.transaction, "write_release_result",
        lambda *args, **kwargs: events.append("result"),
    )
    monkeypatch.setattr(cli, "apply_project_release_env", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_prepare_release_projects", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "_run_release_gates_on_exact_head", lambda *args, **kwargs: next(receipts))
    monkeypatch.setattr(cli, "_git", lambda *args, **kwargs: "candidate")
    monkeypatch.setattr("cmru.version.release_cmd", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        cli, "_tag_on_head", lambda *args: events.append("tag") or "demo-v1.0.0",
    )
    monkeypatch.setattr(
        cli, "_push_tags", lambda _root, tags, **_kwargs: events.append(("push", tuple(tags))),
    )
    return events


def _sequential_release(tmp_path, *, no_build):
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v")
    workspace = cli.transaction.ReleaseWorkspace(
        tmp_path, tmp_path / "child", "cmru/release/x", "a" * 40,
    )
    return cli._release_projects_sequentially(
        tmp_path, {"demo": project}, workspace, ["demo"],
        github_config=cli.GitHubConfig("o", "r", "t", "user"),
        env_config=cli.ReleaseEnvConfig({}, None), no_build=no_build,
    )


def test_a_regated_candidate_that_still_differs_from_its_receipt_is_never_tagged(
    monkeypatch, tmp_path,
):
    """Versioning moves HEAD, the gate is re-run, and the re-run's receipt is for a
    different commit than the one now checked out: CMRU refuses before any tag."""
    events = _sequential_release_doubles(
        monkeypatch, tmp_path, receipts=iter(("gated", "regated-elsewhere")),
    )

    with pytest.raises(RuntimeError) as refused:
        _sequential_release(tmp_path, no_build=True)

    assert str(refused.value) == (
        "demo: refusing to tag candidate candidate because its gate receipt is "
        "for regated-else"
    )
    assert events == []  # no tag created, nothing pushed or promoted


def test_a_failure_before_tag_publication_discards_the_unpushed_local_tag(
    monkeypatch, tmp_path,
):
    """release_cmd tagged locally; a refusal before _push_tags must hand the
    tagged commit and its cause to the local-tag cleanup, then re-raise."""
    events = _sequential_release_doubles(
        monkeypatch, tmp_path, receipts=iter(("gated", "regated-elsewhere")),
    )
    discarded = []
    monkeypatch.setattr(
        cli, "_discard_unpushed_release_tags",
        lambda _root, _workspace, prefix, commit, *, cause: discarded.append(
            (prefix, commit, str(cause)),
        ),
    )

    with pytest.raises(RuntimeError, match="refusing to tag candidate"):
        _sequential_release(tmp_path, no_build=True)

    assert discarded == [(
        "demo-v", "candidate",
        "demo: refusing to tag candidate candidate because its gate receipt is "
        "for regated-else",
    )]
    assert not any(isinstance(event, tuple) and event[0] == "push" for event in events)


def test_unpushed_tag_cleanup_deletes_only_this_attempts_exact_local_tag(monkeypatch, tmp_path):
    workspace = cli.transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/release/x", "a" * 40)
    monkeypatch.setattr(
        cli.transaction, "read_release_tag_snapshot",
        lambda *_a: {"refs/tags/demo-v0.9.0": "1" * 40},
    )
    monkeypatch.setattr(
        cli.transaction, "read_release_tag_attempts",
        lambda *_a: {"refs/tags/demo-v0.8.0": "2" * 40},
    )
    listed = []
    monkeypatch.setattr(
        cli, "_git",
        lambda *args, **_kw: listed.append(args[1:]) or (
            "other-v1\ndemo-v1-latest\ndemo-v0.9.0\ndemo-v0.8.0\ndemo-v0.7.0\ndemo-v1.0.0\n"
        ),
    )
    monkeypatch.setattr(
        cli, "local_git_tag_oid",
        lambda _root, tag, **_kw: {"demo-v1.0.0": "c" * 40}.get(tag),
    )
    deleted = []
    monkeypatch.setattr(
        cli, "delete_git_tag_local",
        lambda _root, tag, dry_run, **kw: deleted.append((tag, dry_run, kw)),
    )
    logged = []
    monkeypatch.setattr(cli, "log_error", logged.append)

    cli._discard_unpushed_release_tags(
        tmp_path, workspace, "demo-v", "f" * 40, cause=RuntimeError("gate failed"),
    )

    assert listed == [("tag", "--points-at", "f" * 40, "--list", "demo-v*")]
    # Not another project's tag, not a moving pointer, not a tag origin had at
    # the start, not one CMRU attempted to push, not one already gone.
    assert deleted == [
        ("demo-v1.0.0", False, {"expected_present": True, "expected_oid": "c" * 40}),
    ]
    assert logged == [
        "demo-v1.0.0: removed the never-pushed local release tag after a failure "
        "before tag publication (gate failed); the candidate stays resumable",
    ]


def test_unpushed_tag_cleanup_failure_prints_manual_recovery_without_raising(
    monkeypatch, tmp_path,
):
    workspace = cli.transaction.ReleaseWorkspace(tmp_path, tmp_path / "child", "cmru/release/x", "a" * 40)

    def unreadable(*_args):
        raise RuntimeError("tag snapshot unreadable")

    monkeypatch.setattr(cli.transaction, "read_release_tag_snapshot", unreadable)
    monkeypatch.setattr(
        cli, "delete_git_tag_local",
        lambda *_a, **_k: pytest.fail("nothing may be deleted without the protected-tag facts"),
    )
    logged = []
    monkeypatch.setattr(cli, "log_error", logged.append)

    cli._discard_unpushed_release_tags(
        tmp_path, workspace, "demo-v", "f" * 40, cause=RuntimeError("gate failed"),
    )

    assert logged == [
        "could not remove a never-pushed local demo-v* release tag after a failure before "
        "tag publication (tag snapshot unreadable). Inspect `git tag --points-at "
        f"{'f' * 12} --list 'demo-v*'` and delete a tag that origin does not have with "
        "`git tag -d <tag>` before resuming",
    ]


def test_a_candidate_that_changes_after_its_tag_is_pushed_rolls_the_tag_back(
    monkeypatch, tmp_path,
):
    """The tag is pushed but unpublished; if the candidate moved while pushing it,
    the pushed tag is rolled back (pinned to its cause) and nothing is built,
    published or promoted."""
    events = _sequential_release_doubles(
        monkeypatch, tmp_path, receipts=iter(("candidate",)),
    )
    rolled_back = []

    def unchanged(_root, _name, _sha, *, phase):
        events.append(("check", phase))
        if phase == "after tag publication":
            raise RuntimeError("candidate moved while the tag was pushed")

    monkeypatch.setattr(cli, "_assert_release_candidate_unchanged", unchanged)
    monkeypatch.setattr(
        cli, "_rollback_unpublished_release_tag",
        lambda _root, _workspace, tag, **kwargs: rolled_back.append((tag, str(kwargs["cause"]))),
    )
    monkeypatch.setattr(
        cli, "_run_tagged_build_and_publish",
        lambda *args, **kwargs: pytest.fail("nothing may be built after the rollback"),
    )

    with pytest.raises(RuntimeError, match="candidate moved while the tag was pushed"):
        _sequential_release(tmp_path, no_build=False)

    assert rolled_back == [("demo-v1.0.0", "candidate moved while the tag was pushed")]
    assert events == [
        "tag",
        ("check", "before tag publication"),
        ("push", ("demo-v1.0.0",)),
        ("check", "after tag publication"),
    ]


def test_cli_status_from_console_entrypoint_does_not_configure_native_logging(monkeypatch, tmp_path):
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v")
    monkeypatch.setattr(cli, "_resolve_config", lambda _arg: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _path: _loaded({"demo": project}))
    monkeypatch.setattr(cli, "apply_release_env", lambda *_args: None)
    monkeypatch.setattr(
        cli.transaction,
        "project_git_family_groups",
        lambda root, projects: {root: list(projects)},
    )
    monkeypatch.setattr(
        cli,
        "_configs_for_git_family",
        lambda configs, names, _root: {name: configs[name] for name in names},
    )
    calls = []
    monkeypatch.setattr(
        cli,
        "_configure_native_release_logging",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    monkeypatch.setattr("cmru.version.status_cmd", lambda *args, **kwargs: None)
    monkeypatch.setattr(sys, "argv", ["cmru", "status", "demo"])
    assert cli.main() == 0
    assert calls == []  # CLI-01: status is read-only and owns no release log

    assert cli.main(["status", "demo"]) == 0
    assert calls == []


def test_project_loader_requires_both_repository_fact_tables(monkeypatch, tmp_path, capsys):
    """E2′: one table without the other is a config error (exit 2), not an AssertionError.

    Both absent loads as a resolve-only config; both present loads as before;
    exactly one is refused with a diagnostic naming the missing table.
    """
    github = SimpleNamespace(owner="owner", repo="repo", owner_type="user")
    targets = SimpleNamespace(host="github", registry=[])
    project = SimpleNamespace(name="demo", env={})
    monkeypatch.setattr(config, "_load_repository_secrets", lambda *_args: (None, {}))
    path = tmp_path / "cmru.toml"

    monkeypatch.setattr(config, "_parse_project_document", lambda *_args: (project, github, None))
    with pytest.raises(SystemExit) as error:
        config._load_project_config(path)
    assert error.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "[targets] is missing" in diagnostic and "declare both" in diagnostic

    monkeypatch.setattr(config, "_parse_project_document", lambda *_args: (project, None, targets))
    with pytest.raises(SystemExit) as error:
        config._load_project_config(path)
    assert error.value.code == 2
    assert "[github] is missing" in capsys.readouterr().err

    monkeypatch.setattr(config, "_parse_project_document", lambda *_args: (project, None, None))
    forge = config._load_project_config(path)
    assert forge.github is None and forge.targets is None


def test_cli_changelog_backfill_rejects_bad_assignments(monkeypatch, tmp_path, capsys):
    projects = {
        "demo": cli.ProjectConfig("demo", {}, {}, prefix="demo-v", project_root=tmp_path),
        "other": cli.ProjectConfig("other", {}, {}, prefix="other-v", project_root=tmp_path),
    }
    loaded = _loaded(projects, ["demo", "other"])
    monkeypatch.setattr(cli, "_resolve_config", lambda _arg: tmp_path / "cmru.orchestration.toml")
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    assert cli.main(["changelog", "demo", "--backfill-tag", "other-v1"]) != 0
    assert cli.main(["changelog", "demo", "--backfill-tag", "demo-v1", "--backfill-tag", "demo-v2"]) != 0
    assert cli.main(["changelog", "all", "--backfill-tag", "demo-v1"]) != 0
    assert cli.main(["changelog", "demo", "--config", str(tmp_path / "cmru.orchestration.toml")]) != 0
    assert "required" in capsys.readouterr().err


def test_cli_changelog_backfill_diagnostic_discloses_no_prefix_match(monkeypatch, tmp_path, capsys):
    project = cli.ProjectConfig("demo", {}, {}, prefix="demo-v", project_root=tmp_path)
    cfg = tmp_path / "cmru.orchestration.toml"
    monkeypatch.setattr(cli, "_resolve_config", lambda _arg: cfg)
    monkeypatch.setattr(cli, "load_config", lambda _path: _loaded({"demo": project}))

    assert cli.main(["changelog", "demo", "--backfill-tag", "other-v1"]) != 0

    assert "matched none" in capsys.readouterr().err


def test_cleanup_rejects_wrong_scope_and_missing_project(monkeypatch, tmp_path):
    projects = {"demo": cli.ProjectConfig("demo", {}, {}, prefix="demo-v", project_root=tmp_path)}
    loaded = _loaded(projects)
    monkeypatch.setattr(cli, "_resolve_config", lambda _arg: tmp_path / "cmru.toml")
    monkeypatch.setattr(cli, "load_config", lambda _path: loaded)
    monkeypatch.setattr(cli, "_select_projects", lambda *_args: ["demo", "other"])
    assert cli.main(["cleanup", "all", "--delete-unmanaged-release-tag", "x-v1", "--dry-run"]) != 0
    monkeypatch.setattr(cli, "_select_projects", lambda *_args: ["demo", "other"])
    assert cli.main(["cleanup", "demo", "--delete-build-output", "x", "--dry-run"]) != 0
    monkeypatch.setattr(cli, "_select_projects", lambda *_args: ["missing"])
    assert cli.main(["cleanup", "demo", "--delete-unmanaged-release-tag", "x-v1", "--dry-run"]) != 0
    assert cli.main(["cleanup", "demo", "--delete-build-output", "x", "--dry-run"]) != 0


def _patch_loader(monkeypatch, module, config_path, loaded):
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: config_path)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: loaded)
    monkeypatch.setattr(module, "resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"), raising=False)


def test_getpy_context_outputs_and_rejections(monkeypatch, tmp_path, capsys):
    project = SimpleNamespace(prefix="demo-v", github_token="", installer=None)
    loaded = _loaded({"demo": project, "other": project}, ["demo", "other"])
    cfg = tmp_path / "cmru.toml"
    cfg.write_text("", encoding="utf-8")
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    one_loaded = _loaded({"demo": project})
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: one_loaded)
    monkeypatch.setattr(getpy, "render_from_config", lambda name, _path: f"# {name}\n")
    getpy.getpy_main([])
    assert "# demo" in capsys.readouterr().out
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: loaded)
    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    # CLI-12: an estate-root run selecting several projects refuses to
    # concatenate their installers on stdout.
    assert getpy.getpy_main([]) == 2
    refused = capsys.readouterr()
    assert "get.py Project" not in refused.out
    assert "2 projects selected (demo, other)" in refused.err
    orch = tmp_path / "cmru.orchestration.toml"
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: orch)
    assert getpy.getpy_main([]) == 2
    assert "2 projects selected" in capsys.readouterr().err

    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    getpy.getpy_main(["demo"])
    assert "# demo" in capsys.readouterr().out
    assert getpy.getpy_main(["all", "--output", str(tmp_path / "one")]) == 2
    assert getpy.getpy_main(["demo", "--output", "one", "--output-dir", str(tmp_path / "many")]) == 2
    getpy.getpy_main(["all", "--output-dir", str(tmp_path / "many")])
    assert (tmp_path / "many/demo-get.py").is_file()
    assert "Written to" in capsys.readouterr().out

    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    assert getpy.getpy_main(["all"]) == 2
    assert "stdout carries one installer" in capsys.readouterr().err


def test_getpy_render_refuses_unknown_and_non_installer(tmp_path, monkeypatch):
    cfg = tmp_path / "cmru.toml"
    cfg.write_text(_minimal_project(), encoding="utf-8")
    # The renderer's behavior is independent of repository-fact parsing; use a
    # loaded fixture so both project-level refusals are reached directly.
    # ``github`` is present (a real ForgeConfig carries the field either way).
    from cmru import config as config_module
    monkeypatch.setattr(config_module, "load_forge_config", lambda _path: SimpleNamespace(
        github=SimpleNamespace(owner="o", repo="r"),
        projects={"demo": SimpleNamespace(installer=None)},
    ))
    with pytest.raises(ValueError, match="not found"):
        getpy.render_from_config("missing", cfg)
    with pytest.raises(ValueError, match="no .*installer"):
        getpy.render_from_config("demo", cfg)


def test_resolve_context_and_multi_formats(monkeypatch, tmp_path, capsys):
    project = SimpleNamespace(prefix="demo-v", github_token="", installer=None)
    loaded = _loaded({"demo": project, "other": SimpleNamespace(prefix="other-v", github_token="", installer=None)}, ["demo", "other"])
    cfg = tmp_path / "cmru.toml"
    monkeypatch.setattr(resolve_module, "resolve", lambda *_args, **_kwargs: {"version": "1", "tag": "demo-v1", "url": "https://x"})
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: loaded)
    monkeypatch.setattr("cmru.config.load_forge_config", lambda _p: SimpleNamespace(projects={
        "demo": SimpleNamespace(installer=None), "other": SimpleNamespace(installer=None)}))
    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    monkeypatch.setattr("cmru.hosts.github.GitHubReleaseHost", lambda **_kwargs: object())
    assert resolve_module.resolve_main(["all", "--format", "env"]) == 0
    assert "# Project: demo" in capsys.readouterr().out
    assert resolve_module.resolve_main(["all", "--format", "url"]) == 0
    assert "Resolve Project" in capsys.readouterr().out
    assert resolve_module.resolve_main(["all", "--format", "json"]) == 0
    assert '"demo"' in capsys.readouterr().out


def test_resolve_standalone_implicit_target(monkeypatch, tmp_path, capsys):
    cfg = tmp_path / "cmru.toml"
    project = SimpleNamespace(prefix="demo-v", github_token="", installer=None)
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: _loaded({"demo": project}))
    monkeypatch.setattr("cmru.config.load_forge_config", lambda _p: SimpleNamespace(projects={"demo": project}))
    monkeypatch.setattr(resolve_module, "resolve", lambda *_args, **_kwargs: {"version": "1", "url": "https://x"})
    monkeypatch.setattr("cmru.hosts.github.GitHubReleaseHost", lambda **_kwargs: object())
    assert resolve_module.resolve_main([]) == 0
    assert '"version": "1"' in capsys.readouterr().out


def test_resolve_orchestration_context_without_explicit_target(monkeypatch, tmp_path, capsys):
    cfg = tmp_path / "cmru.orchestration.toml"
    project = SimpleNamespace(prefix="demo-v", github_token="", installer=None)
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: _loaded({"demo": project}))
    monkeypatch.setattr("cmru.config.load_forge_config", lambda _p: SimpleNamespace(projects={"demo": project}))
    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    monkeypatch.setattr(resolve_module, "resolve", lambda *_args, **_kwargs: {"version": "1", "url": "https://x"})
    monkeypatch.setattr("cmru.hosts.github.GitHubReleaseHost", lambda **_kwargs: object())
    assert resolve_module.resolve_main([]) == 0
    assert '"version": "1"' in capsys.readouterr().out


def test_standards_reports_explicit_tester_resources():
    env = {key: "set" for key in standards.REQUIRED_TESTER_ENV}
    command = SimpleNamespace(argv=["python", "tester-gate"])
    project = SimpleNamespace(
        template_revision=4, changelog="CHANGES.md", steps={"run-tests": [command]},
        runner_steps={"run-tests": SimpleNamespace(quiet=True)}, env=env,
    )
    result = standards.assess_projects(Path("."), {"demo": project}, ["demo"], ["demo"])[0]
    assert "explicit tester resources and host probe image" in result.messages


def test_standards_contextual_target_paths(monkeypatch, tmp_path):
    project = SimpleNamespace(template_revision=4, changelog="CHANGES.md", steps={}, runner_steps={}, env={})
    loaded = _loaded({"demo": project})
    cfg = tmp_path / "cmru.toml"
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: loaded)
    monkeypatch.setattr(standards, "assess_projects", lambda *args: [])
    standards.standards_main([])
    orch = tmp_path / "cmru.orchestration.toml"
    monkeypatch.setattr(standards, "resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"), raising=False)
    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: orch)
    standards.standards_main([])


def test_scaffold_validation_edges(monkeypatch, tmp_path):
    from cli_extended import CliFailure
    from tests.prompt_fakes import ScriptedPrompts

    with pytest.raises(SystemExit):
        scaffold._artifact_selection("wheel,,bundle")
    with pytest.raises(SystemExit):
        scaffold._artifact_selection("wheel,wheel")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("git unavailable")))
    assert scaffold._git_owner_repo(tmp_path) == ("", "")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout="git@github.com:acme/vbpub.git\n"))
    assert scaffold._git_owner_repo(tmp_path) == ("acme", "vbpub")
    with pytest.raises(CliFailure):  # no option and no prompt API: nothing to ask
        scaffold._ask_project(tmp_path, {}, scaffold._NoPrompts())
    with pytest.raises(SystemExit):  # an invalid id is refused before anything else
        scaffold._ask_project(tmp_path, {}, ScriptedPrompts(["bad id", "Description", "python"]))
    project = scaffold._ask_project(tmp_path, {}, ScriptedPrompts(
        ["demo", "Demo", "python", "generic", "wheel", "yes", "build", "publish"]))
    assert project["artifacts"] == ["wheel"]
    assert project["build_argv"] == ["build"] and project["push_argv"] == ["publish"]
    with pytest.raises(SystemExit):  # an unknown project kind from a (mis)behaving driver
        scaffold._ask_project(tmp_path, {"project_type": "weird"}, ScriptedPrompts(
            ["demo", "Demo", "wheel", "yes"]))


def test_scaffold_collect_plan_refuses_invalid_adoption_inputs(monkeypatch, tmp_path):
    cases = (
        {"root": str(tmp_path / "missing")},
        {"owner": "", "repo": "r", "owner_type": "user", "layout": "single"},
        {"owner": "o", "repo": "", "owner_type": "user", "layout": "single"},
        {"owner": "o", "repo": "r", "owner_type": "bad", "layout": "single"},
        {"owner": "o", "repo": "r", "owner_type": "user", "layout": "bad"},
    )
    for options in cases:
        with pytest.raises(SystemExit):
            scaffold.collect_plan(options, tmp_path)


def test_scaffold_monorepo_path_and_standards_failure(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CGROUP_PARENT_DEV_GATES", "dev-gates.slice")
    (tmp_path / "child").mkdir()
    from tests.prompt_fakes import ScriptedPrompts

    monorepo = {"owner": "o", "repo": "r", "owner_type": "user", "layout": "monorepo"}
    plan = scaffold.collect_plan(
        monorepo, tmp_path, ScriptedPrompts(["child", "child", "Child", "python", "wheel", "yes"]),
    )
    files = scaffold.build_files(plan, tmp_path)

    def failing_standards_run(**kwargs):
        assert kwargs["argv"][0] == "--config"
        kwargs["stdout"].write("bad")
        kwargs["stderr"].write("standards")
        return 1

    monkeypatch.setattr(
        standards,
        "standards_cli",
        lambda: SimpleNamespace(run=failing_standards_run),
    )
    with pytest.raises(SystemExit) as error:
        scaffold.validate(files, tmp_path)
    assert error.value.code == 2
    assert "generated contracts fail `cmru standards`" in capsys.readouterr().err

    outside = tmp_path.parent / "outside-project"
    outside.mkdir(exist_ok=True)
    with pytest.raises(SystemExit):
        scaffold.collect_plan(monorepo, tmp_path, ScriptedPrompts(
            [str(outside), "x", "X", "python", "wheel", "yes"]))

    scaffold.collect_plan(monorepo, tmp_path, ScriptedPrompts(
        ["child", "child", "Child", "python", "wheel", "yes"]))
    with pytest.raises(SystemExit):
        scaffold.collect_plan(monorepo, tmp_path, ScriptedPrompts(["missing"]))
    plan = scaffold.collect_plan(monorepo, tmp_path, ScriptedPrompts(
        [str(tmp_path), "demo", "Demo", "python", "wheel", "yes"]))
    assert plan["projects"][0]["config"] == "cmru.toml"

    # Directly exercise both optional command substitutions in the renderer.
    scaffold.render_project_toml(
        project_id="demo", description="d", owner="o", repo="r", owner_type="user",
        generated_by="test", centralized=True, build_argv=["make", "build"],
    )
    scaffold.render_project_toml(
        project_id="demo", description="d", owner="o", repo="r", owner_type="user",
        generated_by="test", centralized=False, push_argv=["make", "publish"],
    )
    scaffold.render_project_toml(
        project_id="demo", description="d", owner="o", repo="r", owner_type="user",
        generated_by="test", centralized=True,
    )


def test_tester_gate_forwards_gate_slice(monkeypatch):
    argv = tester_gate.build_docker_command(
        repo_root=Path("/repo"), relative_cwd=".", memory="1g", memory_swap="2g",
        cpus="1", pids_limit="64", image="tester", command=["true"],
        cgroup_parent_dev_gates="dev-gates.slice",
        cgroup_parent="dev-gates.slice",
    )
    assert "CGROUP_PARENT_DEV_GATES=dev-gates.slice" in argv


def test_tool_deps_implicit_standalone_context(monkeypatch, tmp_path):
    project = SimpleNamespace(tool_dependencies=[], project_root=tmp_path)
    loaded = _loaded({"demo": project})
    cfg = tmp_path / "cmru.toml"
    monkeypatch.setattr("cmru.cli._resolve_config", lambda _arg: cfg)
    monkeypatch.setattr("cmru.cli.load_config", lambda _path: loaded)
    monkeypatch.setattr("cmru.config.resolve_invocation_context", lambda *_args, **_kwargs: SimpleNamespace(project_name=None, scope="estate"))
    # No dependencies means the command has a valid empty report.
    tool_deps.tool_deps_main([])
