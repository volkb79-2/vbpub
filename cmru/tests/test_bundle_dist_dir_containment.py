"""KI-175: ``dist_dir`` must be a strict descendant of ``project_root``.

The legacy no-variant build removes the whole ``dist_dir`` tree, so a value that resolves to the
project, its parent or any outside directory would delete data the build never owned. Every case
here uses a scratch tree with sentinels in the project, its parent and an unrelated sibling and
asserts that nothing is touched.
"""
from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import bundle
from cmru.config import VariantConfig
from tests._git_isolation import git_isolation  # noqa: F401

pytestmark = pytest.mark.usefixtures("git_isolation")

PY311 = VariantConfig(name="py311", build_arg="3.11", label=None)

BASE = (
    'project_root = "."\n'
    'dist_dir = "{dist_dir}"\n'
    '[wheel]\nenabled = false\n'
    '[archive]\nname_template = "{template}"\nversion_env = "VERSION"\nformat = "xztar"\n'
    '[copy]\nfiles = ["app.py"]\ndirs = []\n'
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("VERSION", "1.2.3")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")


class Scratch:
    """A project one level below a parent directory, plus an unrelated sibling directory."""

    def __init__(self, tmp_path: Path, dist_dir: str, template: str = "demo-v{version}.tar.xz"):
        self.parent = tmp_path / "parent"
        self.project = self.parent / "proj"
        self.sibling = tmp_path / "sibling"
        for directory in (self.project, self.sibling):
            directory.mkdir(parents=True)
        (self.project / "app.py").write_text("print('x')\n", encoding="utf-8")
        self.sentinels = {
            "project": self.project / "sentinel.txt",
            "parent": self.parent / "sentinel.txt",
            "sibling": self.sibling / "sentinel.txt",
        }
        for name, path in self.sentinels.items():
            path.write_text(f"{name}\n", encoding="utf-8")
        self.config = self.project / "bundle.toml"
        self.write(dist_dir, template)

    def write(self, dist_dir: str, template: str = "demo-v{version}.tar.xz") -> None:
        self.config.write_text(
            BASE.replace("{dist_dir}", dist_dir).replace("{template}", template), encoding="utf-8",
        )

    def snapshot(self) -> dict[str, bytes]:
        return {
            str(path.relative_to(self.parent.parent)): path.read_bytes()
            for path in sorted(self.parent.parent.rglob("*")) if path.is_file()
        }

    def assert_untouched(self, before: dict[str, bytes]) -> None:
        assert self.snapshot() == before
        for path in self.sentinels.values():
            assert path.is_file()


def _escaping(scratch: Scratch) -> list[str]:
    return [".", "..", "../..", "../sibling-not-here", str(scratch.sibling), str(scratch.project),
            str(scratch.parent)]


def _init_git(project: Path, tracked: tuple[str, ...]) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=project, check=True)
    for relative in tracked:
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{relative}\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", *tracked], cwd=project, check=True)


@pytest.mark.parametrize("which", range(7))
def test_parse_config_refuses_dist_dir_outside_project(tmp_path, which):
    scratch = Scratch(tmp_path, "dist")
    value = _escaping(scratch)[which]
    scratch.write(value)
    before = scratch.snapshot()

    with pytest.raises(ValueError) as caught:
        bundle.parse_config(scratch.config)

    message = str(caught.value)
    assert "dist_dir" in message and "project_root" in message
    assert str(Path(value if Path(value).is_absolute() else scratch.project / value).resolve()) in message
    scratch.assert_untouched(before)


@pytest.mark.parametrize("which", range(7))
def test_legacy_build_refuses_escaping_dist_dir_before_touching_anything(tmp_path, which):
    scratch = Scratch(tmp_path, "dist")
    scratch.write(_escaping(scratch)[which])
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="dist_dir.*project_root"):
        bundle.run_bundle(scratch.config)

    scratch.assert_untouched(before)


def test_legacy_build_refuses_dist_symlink_to_outside_directory(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    (scratch.project / "dist").symlink_to(scratch.sibling, target_is_directory=True)
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="dist_dir must not resolve through a symlink"):
        bundle.run_bundle(scratch.config)

    scratch.assert_untouched(before)
    assert (scratch.project / "dist").is_symlink()


def test_variant_build_refuses_escaping_dist_dir(tmp_path):
    scratch = Scratch(tmp_path, str(tmp_path / "sibling"), template="demo-v{version}-{variant}.tar.xz")
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="dist_dir.*project_root"):
        bundle.run_bundle(scratch.config, variant=PY311)

    scratch.assert_untouched(before)


def test_ordinary_dist_dir_still_builds_and_cleans_only_its_own_output(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    stale = scratch.project / "dist" / "stale.txt"
    stale.parent.mkdir()
    stale.write_text("stale\n", encoding="utf-8")
    before = scratch.snapshot()

    archive = bundle.run_bundle(scratch.config)

    assert archive.is_file() and archive.parent == (scratch.project / "dist").resolve()
    assert not stale.exists()
    after = scratch.snapshot()
    assert {key: value for key, value in after.items() if "/dist/" not in key} == {
        key: value for key, value in before.items() if "/dist/" not in key
    }


def test_nested_dist_dir_inside_project_is_accepted(tmp_path):
    scratch = Scratch(tmp_path, "out/dist")
    assert bundle.parse_config(scratch.config).dist_dir == (scratch.project / "out" / "dist").resolve()


@pytest.mark.parametrize(
    ("dist_dir", "tracked"),
    [("src", "src/tracked.py"), ("reports", "reports/tracked.txt")],
)
def test_ki181_refuses_dist_dir_containing_git_tracked_paths(
    tmp_path, dist_dir, tracked,
):
    scratch = Scratch(tmp_path, dist_dir)
    _init_git(scratch.project, (tracked,))
    before = scratch.snapshot()

    with pytest.raises(ValueError, match=rf"tracked path {tracked}"):
        bundle.parse_config(scratch.config)

    scratch.assert_untouched(before)


def test_ki181_refuses_a_dist_dir_under_git_administration(tmp_path):
    scratch = Scratch(tmp_path, ".git")
    _init_git(scratch.project, ("app.py",))
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="Git administrative directory"):
        bundle.parse_config(scratch.config)

    scratch.assert_untouched(before)


def test_ki181_refuses_dist_symlink_to_another_project_directory(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    other = scratch.project / "other-project"
    other.mkdir()
    precious = other / "precious.txt"
    precious.write_text("precious\n", encoding="utf-8")
    (scratch.project / "dist").symlink_to(other, target_is_directory=True)

    with pytest.raises(ValueError, match="must not resolve through a symlink"):
        bundle.parse_config(scratch.config)

    assert precious.read_text(encoding="utf-8") == "precious\n"
    assert (scratch.project / "dist").is_symlink()


def test_ki181_untracked_dist_dir_still_builds_in_a_git_repository(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    _init_git(scratch.project, ("app.py",))

    archive = bundle.run_bundle(scratch.config)

    assert archive.is_file() and archive.parent == (scratch.project / "dist").resolve()


def test_ki181_broken_git_metadata_fails_closed(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    (scratch.project / ".git").write_text("not a gitdir\n", encoding="utf-8")

    with pytest.raises(ValueError, match="cannot inspect Git ownership"):
        bundle.parse_config(scratch.config)


def test_broken_git_metadata_reports_a_decoded_diagnostic(tmp_path):
    scratch = Scratch(tmp_path, "dist")
    (scratch.project / ".git").write_text("not a gitdir\n", encoding="utf-8")

    with pytest.raises(ValueError) as caught:
        bundle.parse_config(scratch.config)

    message = str(caught.value)
    assert "cannot inspect Git ownership" in message
    assert "fatal:" in message
    assert "b'" not in message


def test_broken_git_metadata_without_diagnostic_uses_a_clear_fallback(tmp_path, monkeypatch):
    scratch = Scratch(tmp_path, "dist")
    (scratch.project / ".git").write_text("not a gitdir\n", encoding="utf-8")
    monkeypatch.setattr(
        bundle.subprocess, "run",
        lambda *_a, **_k: _git_result(1, stderr=""),
    )

    with pytest.raises(ValueError, match="git rev-parse failed"):
        bundle.parse_config(scratch.config)


def _git_result(returncode: int, stdout: str = "", stderr: str = "") -> SimpleNamespace:
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.mark.parametrize(
    ("failed_option", "label"),
    [
        ("--absolute-git-dir", "Git administrative directory"),
        ("--git-common-dir", "Git common directory"),
    ],
)
def test_ki181_git_layout_query_failure_fails_closed(
    tmp_path, monkeypatch, failed_option, label,
):
    project = tmp_path / "project"
    project.mkdir()
    path = project / "dist"

    def fake_run(argv, **_kwargs):
        if "--show-toplevel" in argv:
            return _git_result(0, f"{project}\n")
        if failed_option in argv:
            return _git_result(1, stderr="layout query failed")
        if "--absolute-git-dir" in argv:
            return _git_result(0, f"{project / '.git'}\n")
        raise AssertionError(argv)

    monkeypatch.setattr(bundle.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=label):
        bundle._git_staging_path_conflict(path, project)


@pytest.mark.parametrize(
    ("failed_option", "returncode", "stdout", "stderr", "expected"),
    [
        ("--absolute-git-dir", 0, "", "", "git rev-parse failed"),
        ("--git-common-dir", 1, "/not-an-admin-dir\n", "layout denied", "layout denied"),
        ("--git-common-dir", 1, "", "", "git rev-parse failed"),
    ],
)
def test_git_layout_query_reports_empty_output_or_failure(
    tmp_path, monkeypatch, failed_option, returncode, stdout, stderr, expected,
):
    project = tmp_path / "project"
    project.mkdir()
    admin = project / ".git"
    admin.mkdir()

    def fake_run(argv, **_kwargs):
        if "--show-toplevel" in argv:
            return _git_result(0, f"{project}\n")
        if failed_option in argv:
            return _git_result(returncode, stdout, stderr)
        if "--absolute-git-dir" in argv:
            return _git_result(0, f"{admin}\n")
        raise AssertionError(argv)

    monkeypatch.setattr(bundle.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=expected):
        bundle._validate_staging_paths(
            project / "dist", project / "dist" / "bundle", project / "dist" / "client",
            project_root=project,
        )


def test_ki181_relative_common_git_dir_is_resolved_against_project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    admin = project / ".git"
    admin.mkdir()

    def fake_run(argv, **_kwargs):
        if "--show-toplevel" in argv:
            return _git_result(0, f"{project}\n")
        if "--absolute-git-dir" in argv:
            return _git_result(0, f"{admin}\n")
        if "--git-common-dir" in argv:
            return _git_result(0, ".git\n")
        if "ls-files" in argv:
            return _git_result(0)
        raise AssertionError(argv)

    monkeypatch.setattr(bundle.subprocess, "run", fake_run)
    assert bundle._git_staging_path_conflict(project / "dist", project) is None


def test_ki181_tracked_path_query_failure_fails_closed(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    admin = project / ".git"
    admin.mkdir()

    def fake_run(argv, **_kwargs):
        if "--show-toplevel" in argv:
            return _git_result(0, f"{project}\n")
        if "--absolute-git-dir" in argv:
            return _git_result(0, f"{admin}\n")
        if "--git-common-dir" in argv:
            return _git_result(0, f"{admin}\n")
        if "ls-files" in argv:
            return _git_result(1, stderr="tracked query failed")
        raise AssertionError(argv)

    monkeypatch.setattr(bundle.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="cannot inspect tracked paths"):
        bundle._git_staging_path_conflict(project / "dist", project)


@pytest.mark.parametrize("stderr, expected", [("tracked query denied", "tracked query denied"), ("", "git ls-files failed")])
def test_git_tracked_query_reports_diagnostic_or_fallback(
    tmp_path, monkeypatch, stderr, expected,
):
    project = tmp_path / "project"
    project.mkdir()
    admin = project / ".git"
    admin.mkdir()

    def fake_run(argv, **_kwargs):
        if "--show-toplevel" in argv:
            return _git_result(0, f"{project}\n")
        if "--absolute-git-dir" in argv or "--git-common-dir" in argv:
            return _git_result(0, f"{admin}\n")
        if "ls-files" in argv:
            return _git_result(1, stderr=stderr)
        raise AssertionError(argv)

    monkeypatch.setattr(bundle.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=expected):
        bundle._validate_staging_paths(
            project / "dist", project / "dist" / "bundle", project / "dist" / "client",
            project_root=project,
        )


def test_cleanup_recheck_refuses_dist_dir_that_escapes_after_parse(tmp_path, monkeypatch):
    """A config object that already holds an outside ``dist_dir`` never reaches ``rmtree``."""
    scratch = Scratch(tmp_path, "dist")
    parsed = bundle.parse_config(scratch.config)
    outside = scratch.sibling.resolve()
    unsafe = replace(
        parsed, dist_dir=outside, bundle_dir=outside / "bundle", client_dir=outside / "client",
    )
    monkeypatch.setattr(bundle, "parse_config", lambda *_args: unsafe)
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="dist_dir.*project_root"):
        bundle.run_bundle(scratch.config)

    scratch.assert_untouched(before)


def test_cleanup_recheck_refuses_dist_parent_swapped_to_outside_symlink(tmp_path, monkeypatch):
    """A path component redirected between parse and removal must not be followed into deletion."""
    scratch = Scratch(tmp_path, "out/dist")
    victim = scratch.sibling / "dist"
    victim.mkdir()
    victim_file = victim / "precious.txt"
    victim_file.write_text("precious\n", encoding="utf-8")
    real_dist = scratch.project / "out" / "dist"
    real_dist.mkdir(parents=True)
    (real_dist / "old.txt").write_text("old\n", encoding="utf-8")
    real_log = bundle.log_info

    def swap_after_first_validation(message: str) -> None:
        real_log(message)
        if message == "Preparing dist directories":
            (scratch.project / "out").rename(scratch.project / "out-saved")
            (scratch.project / "out").symlink_to(scratch.sibling, target_is_directory=True)

    monkeypatch.setattr(bundle, "log_info", swap_after_first_validation)

    with pytest.raises(ValueError, match="before cleanup|project_root"):
        bundle.run_bundle(scratch.config)

    assert victim_file.read_text(encoding="utf-8") == "precious\n"
    assert scratch.sentinels["sibling"].is_file()


def test_validate_staging_paths_requires_strict_descendant_of_project_root(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    for dist_dir in (project, tmp_path, tmp_path / "other"):
        with pytest.raises(ValueError, match="dist_dir.*project_root"):
            bundle._validate_staging_paths(
                dist_dir, dist_dir / "bundle", dist_dir / "client", project_root=project,
            )
    bundle._validate_staging_paths(
        project / "dist", project / "dist" / "bundle", project / "dist" / "client",
        project_root=project,
    )


@pytest.mark.parametrize("target", ["dist_dir", "bundle_dir", "client_dir"])
def test_removal_helper_itself_refuses_a_config_whose_dist_dir_is_outside_project(tmp_path, target):
    """The removal helper rechecks on its own, whatever the caller validated earlier."""
    scratch = Scratch(tmp_path, "dist")
    parsed = bundle.parse_config(scratch.config)
    outside = scratch.sibling.resolve()
    victim = outside / "bundle"
    victim.mkdir()
    (victim / "precious.txt").write_text("precious\n", encoding="utf-8")
    unsafe = replace(parsed, dist_dir=outside, bundle_dir=victim, client_dir=outside / "client")
    before = scratch.snapshot()

    with pytest.raises(ValueError, match="dist_dir.*project_root"):
        bundle._remove_staging_tree(unsafe, getattr(unsafe, target))

    scratch.assert_untouched(before)
    assert (victim / "precious.txt").is_file()


def test_unresolvable_project_root_is_refused_before_anything_is_removed(tmp_path, monkeypatch):
    scratch = Scratch(tmp_path, "dist")
    stale = scratch.project / "dist" / "stale.txt"
    stale.parent.mkdir()
    stale.write_text("stale\n", encoding="utf-8")
    real_resolve = Path.resolve
    root = scratch.project

    def fail_for_project_root(path, *args, **kwargs):
        if path == root:
            raise OSError("injected project_root resolution failure")
        return real_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_for_project_root)

    with pytest.raises(ValueError, match="project_root cannot be resolved safely"):
        bundle._validate_staging_paths(
            root / "dist", root / "dist" / "bundle", root / "dist" / "client", project_root=root,
        )

    assert stale.is_file()
