"""The wheel-publish default comes from the distribution, never the tag prefix."""

from __future__ import annotations

import fnmatch
import zipfile
from pathlib import Path

import pytest

from cmru import handlers, release_preconditions


class _GH:
    def __init__(self) -> None:
        self.assets: list[str] = []
        self.publications: list[list[str]] = []

    def asset_download_url(self, tag: str, name: str) -> str:
        return f"https://example.test/{tag}/{name}"

    def publish(self, _tag, _title, _notes, assets, **_options):
        self.assets = [Path(asset).name for asset in assets]
        self.publications.append(self.assets)
        return {"id": 1}


def _wheel(project: Path, distribution: str = "estate_test_policy") -> Path:
    project.mkdir(parents=True, exist_ok=True)
    dist = project / "dist"
    dist.mkdir()
    wheel = dist / f"{distribution}-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            f"{distribution}-0.1.0.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: {distribution}\nVersion: 0.1.0\n\n",
        )
    return wheel


def test_wheel_publish_without_glob_uses_scm_dist_not_the_prefix(tmp_path, monkeypatch, capsys):
    project = tmp_path / "test-policy"
    _wheel(project)
    (project / "cmru.toml").write_text(
        '[project]\nid = "test-policy"\nscm_dist = "estate-test-policy"\n',
        encoding="utf-8",
    )
    gh = _GH()
    monkeypatch.setattr(handlers, "GitHubReleases", lambda *_args, **_kwargs: gh)
    for name, value in (
        ("GITHUB_PUSH_PAT", "token"),
        ("GITHUB_USERNAME", "owner"),
        ("GITHUB_REPO", "repo"),
    ):
        monkeypatch.setenv(name, value)

    assert handlers.main([
        "wheel-publish", "--prefix", "test-policy", "--cwd", str(project),
    ]) == 0

    assert any(
        "estate_test_policy-0.1.0-py3-none-any.whl" in assets
        for assets in gh.publications
    )
    assert "estate_test_policy-0.1.0-py3-none-any.whl" in capsys.readouterr().out


def test_wheel_distribution_prefers_the_retained_build_record(tmp_path):
    record = {"manifest": {"artifacts": [{"files": [
        {"path": "estate_test_policy-0.1.0-py3-none-any.whl"},
    ]}]}}

    assert handlers._wheel_distribution_name(tmp_path, record) == "estate_test_policy"


def test_wheel_distribution_falls_back_when_retained_record_has_no_wheel(tmp_path):
    record = {"manifest": {"artifacts": [{"files": [{"path": "README.md"}]}]}}
    (tmp_path / "cmru.toml").write_text(
        '[project]\nid = "test-policy"\nscm_dist = "estate-test-policy"\n',
        encoding="utf-8",
    )

    assert handlers._wheel_distribution_name(tmp_path, record) == "estate-test-policy"


def test_wheel_distribution_refuses_ambiguous_retained_distributions(tmp_path):
    record = {"manifest": {"artifacts": [{"files": [
        {"path": "alpha-1.0-py3-none-any.whl"},
        {"path": "beta-1.0-py3-none-any.whl"},
    ]}]}}

    with pytest.raises(RuntimeError, match="several distributions"):
        handlers._wheel_distribution_name(tmp_path, record)


def test_wheel_distribution_falls_back_to_one_built_wheel_without_scm_dist(tmp_path):
    _wheel(tmp_path, "actual_dist")
    (tmp_path / "cmru.toml").write_text('[project]\nid = "other"\n', encoding="utf-8")

    assert handlers._wheel_distribution_name(tmp_path, None) == "actual_dist"


@pytest.mark.parametrize(
    ("wheels", "message"),
    [
        ([], "cannot derive a wheel distribution"),
        (["alpha-1.0-py3-none-any.whl", "beta-1.0-py3-none-any.whl"],
         "several distributions"),
    ],
)
def test_wheel_distribution_fallback_refuses_no_or_ambiguous_wheels(
    tmp_path, wheels, message,
):
    dist = tmp_path / "dist"
    dist.mkdir()
    for wheel in wheels:
        (dist / wheel).write_bytes(b"wheel")

    with pytest.raises(RuntimeError, match=message):
        handlers._wheel_distribution_name(tmp_path, None)


def test_wheel_distribution_refuses_malformed_scm_config(tmp_path):
    (tmp_path / "cmru.toml").write_text("[project\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="cannot read"):
        handlers._wheel_distribution_name(tmp_path, None)


def test_release_config_usage_reads_wheel_and_gate_commands():
    usage = release_preconditions.release_config_handler_usage(
        '[steps.build]\n'
        'commands = [{ argv = ["cmru", "handler", "wheel-build", "--cwd", "."] }]\n'
        '[steps.push]\n'
        'commands = [{ argv = ["cmru", "handler", "wheel-publish", "--prefix", "p", '
        '"--cwd", ".", "--glob", "p_dist-*.whl"] }]\n'
        '[steps.run-tests]\n'
        'commands = [{ argv = ["cmru", "tester-gate", "--enable-docker"] }]\n'
    )

    assert usage.wheel_build is True
    assert usage.tester_gate is True
    assert usage.dind is True
    assert usage.wheel_publish_globs == ("p_dist-*.whl",)


def test_release_config_usage_ignores_malformed_and_glob_without_value():
    usage = release_preconditions.release_config_handler_usage(
        'steps = "not a table"\n'
    )
    assert not usage.wheel_build and not usage.tester_gate and not usage.dind
    assert usage.wheel_publish_globs == ()

    usage = release_preconditions.release_config_handler_usage(
        '[steps.push]\n'
        'commands = [{ argv = ["cmru", "handler", "wheel-publish", "--glob"] }]\n'
    )
    assert usage.wheel_publish_globs == (None,)


def test_project_scm_dist_returns_none_for_a_missing_or_empty_declaration():
    assert release_preconditions.project_scm_dist('[project]\nid = "x"\n') is None
    assert release_preconditions.project_scm_dist(
        '[project]\nid = "x"\nscm_dist = "  "\n'
    ) is None


def test_explicit_publish_selector_must_match_distribution_and_version():
    usage = release_preconditions.ReleaseHandlerUsage(
        wheel_build=True, tester_gate=False, dind=False,
        wheel_publish_globs=("test_policy-*.whl",),
    )

    row = release_preconditions.wheel_publish_selector_precondition(
        usage, project="test-policy",
        distribution="estate-test-policy", version="0.1.0",
    )

    assert row is not None
    assert row.status == "FAIL"
    assert "test_policy-*.whl" in row.detail
    assert row.remedy.startswith("Use --glob estate_test_policy-*.whl")


def test_publish_selector_passes_when_it_matches_the_planned_wheel():
    usage = release_preconditions.ReleaseHandlerUsage(
        wheel_build=True, tester_gate=False, dind=False,
        wheel_publish_globs=("estate_test_policy-0.1.0-py3-none-any.whl",),
    )

    row = release_preconditions.wheel_publish_selector_precondition(
        usage, project="test-policy",
        distribution="estate-test-policy", version="0.1.0",
    )

    assert row is not None and row.status == "PASS"
    assert fnmatch.fnmatchcase(
        "estate_test_policy-0.1.0-py3-none-any.whl",
        usage.wheel_publish_globs[0],
    )


def test_publish_selector_passes_for_the_handler_derived_default():
    usage = release_preconditions.ReleaseHandlerUsage(
        wheel_build=True, tester_gate=False, dind=False,
        wheel_publish_globs=(None,),
    )

    row = release_preconditions.wheel_publish_selector_precondition(
        usage, project="test-policy",
        distribution="estate-test-policy", version="0.1.0",
    )

    assert row is not None and row.status == "PASS"


def test_publish_selector_is_absent_without_a_wheel_publish_command():
    usage = release_preconditions.ReleaseHandlerUsage(
        wheel_build=True, tester_gate=False, dind=False,
        wheel_publish_globs=(),
    )
    assert release_preconditions.wheel_publish_selector_precondition(
        usage, project="test-policy",
        distribution="estate-test-policy", version="0.1.0",
    ) is None


@pytest.mark.parametrize(
    ("distribution", "version", "detail"),
    [
        (None, "0.1.0", "declares no [project] scm_dist"),
        ("estate-test-policy", None, "did not derive a release version"),
    ],
)
def test_publish_selector_is_skipped_when_the_prebuild_identity_is_unknown(
    distribution, version, detail,
):
    usage = release_preconditions.ReleaseHandlerUsage(
        wheel_build=True, tester_gate=False, dind=False,
        wheel_publish_globs=("estate_test_policy-*.whl",),
    )

    row = release_preconditions.wheel_publish_selector_precondition(
        usage, project="test-policy", distribution=distribution, version=version,
    )

    assert row is not None and row.status == "SKIPPED"
    assert detail in row.detail


def test_handler_image_rows_are_exactly_the_images_the_commands_use(monkeypatch):
    images = {
        "CMRU_WHEEL_BUILDER_IMAGE": "wheel-builder:test",
        "CMRU_TESTER_CGROUP_PROBE_IMAGE": "probe@sha256:" + "a" * 64,
        "CMRU_TESTER_DIND_IMAGE": "docker@sha256:" + "d" * 64,
    }
    calls: list[list[str]] = []
    monkeypatch.setattr(
        release_preconditions.shutil, "which", lambda _command: "/usr/bin/docker",
    )
    monkeypatch.setattr(
        release_preconditions.subprocess, "run",
        lambda argv, **_kwargs: calls.append(argv) or type(
            "Completed", (), {"returncode": 0, "stdout": "[]", "stderr": ""},
        )(),
    )

    wheel_config = (
        '[steps.build]\n'
        'commands = [{ argv = ["cmru", "handler", "wheel-build", "--cwd", "."] }]\n'
    )
    tester_config = (
        '[steps.run-tests]\n'
        'commands = [{ argv = ["cmru", "tester-gate", "--", "pytest"] }]\n'
    )
    no_handler_config = (
        '[steps.run-tests]\n'
        'commands = [{ argv = ["true"] }]\n'
    )

    wheel_rows = release_preconditions.check_release_handler_images_precondition(
        release_preconditions.release_config_handler_usage(wheel_config),
        images, project="estate", require_docker=True, distinguish=True,
    )
    tester_rows = release_preconditions.check_release_handler_images_precondition(
        release_preconditions.release_config_handler_usage(tester_config),
        images, project="gate", require_docker=True, distinguish=True,
    )
    no_rows = release_preconditions.check_release_handler_images_precondition(
        release_preconditions.release_config_handler_usage(no_handler_config),
        images, project="plain", require_docker=True,
    )

    assert [row.check for row in wheel_rows] == [
        "Wheel-builder image (estate)", "Cgroup probe image (estate)",
    ]
    assert [row.check for row in tester_rows] == [
        "Cgroup probe image (gate)",
    ]
    assert no_rows == []
    assert calls == [
        ["docker", "image", "inspect", "wheel-builder:test"],
        ["docker", "image", "inspect", images["CMRU_TESTER_CGROUP_PROBE_IMAGE"]],
        ["docker", "image", "inspect", images["CMRU_TESTER_CGROUP_PROBE_IMAGE"]],
    ]
