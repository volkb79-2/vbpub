from __future__ import annotations

import ast
import builtins
import hashlib
import importlib
import json
import py_compile
import re
import subprocess
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "assay" / "src"))
from assay import git as assay_git
from assay.process_tree import ProcessTreeEvidence
from assay.resource_limits import ResourceLimitCounters, ResourceLimitEvidence

sys.path.insert(0, str(Path(__file__).parent))
import mutation_campaign
import project_fixture


def test_registered_mutation_lanes_have_no_elapsed_child_limit():
    config = tomllib.loads(
        (REPO_ROOT / "cmru" / "run-gate.toml").read_text(encoding="utf-8")
    )
    for lane_name in ("mutation", "r2"):
        command = "\n".join(config["lanes"][lane_name]["argv"])
        assert "--timeout-seconds" not in command
        assert config["lanes"][lane_name]["exit_map"]["2"] == "ERROR"
        assert "PYTHONUNBUFFERED=1" in command


def test_elapsed_timeout_option_is_removed_without_a_compatibility_alias():
    with pytest.raises(SystemExit) as error:
        mutation_campaign._parser().parse_args(["--timeout-seconds", "1800"])

    assert error.value.code == 2


def test_disposable_fixture_copies_shared_libraries_and_estate_configs(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    workspace = tmp_path / "fixture"
    workspace.mkdir()
    project.mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "tests" / "test_fixture.py").write_text(
        "def test_fixture(): assert 'original' == 'original'\n", encoding="utf-8",
    )
    (project / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\n", encoding="utf-8",
    )
    (project / ".gitignore").write_text(
        ".run-gate/\n.assay/\ncoverage.json\njunit-coverage.xml\n", encoding="utf-8",
    )
    for relative in project_fixture.SHARED_LIBRARIES:
        package_name = relative.name.replace("-", "_")
        package = repo / relative / "src" / package_name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            f"name = {package_name!r}\n", encoding="utf-8"
        )
    for relative in (Path("topos/cmru.toml"), Path("nyxloom/cmru.toml")):
        source = repo / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(f"name = {relative.parts[0]!r}\n", encoding="utf-8")

    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "libraries", "topos", "nyxloom"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"],
        check=True,
    )
    (project / ".run-gate" / "inflight").mkdir(parents=True)
    (project / ".run-gate" / "inflight" / "mutation.json").write_text("{}\n", encoding="utf-8")
    (project / ".assay").mkdir()
    (project / ".assay" / "progress.jsonl").write_text("{}\n", encoding="utf-8")
    (project / "coverage.json").write_text("{}\n", encoding="utf-8")
    (project / "junit-coverage.xml").write_text("<testsuite/>\n", encoding="utf-8")
    (project / "untracked.py").write_text("SHOULD_NOT_COPY = True\n", encoding="utf-8")

    monkeypatch.setattr(project_fixture, "ROOT_CMRU_ARTIFACTS", ())
    monkeypatch.setattr(project_fixture, "EXTERNAL_DOC_ARTIFACTS", ())
    monkeypatch.setattr(
        project_fixture,
        "ESTATE_CONFIG_FIXTURES",
        (Path("topos/cmru.toml"), Path("nyxloom/cmru.toml")),
    )

    copied = project_fixture.copy_project_fixture(
        repo_root=repo, project_root=project, workspace=workspace
    )

    assert copied == workspace / "cmru"
    for relative in project_fixture.SHARED_LIBRARIES:
        package_name = relative.name.replace("-", "_")
        copied_package = workspace / relative / "src" / package_name / "__init__.py"
        assert copied_package.read_text(encoding="utf-8") == (
            f"name = {package_name!r}\n"
        )
    for relative in project_fixture.ESTATE_CONFIG_FIXTURES:
        assert (workspace / relative).read_text(encoding="utf-8") == (
            f"name = {relative.parts[0]!r}\n"
        )
    assert not (copied / ".run-gate").exists()
    assert not (copied / ".assay").exists()
    assert not (copied / "coverage.json").exists()
    assert not (copied / "junit-coverage.xml").exists()
    assert not (copied / "untracked.py").exists()
    manifest = mutation_campaign._test_manifest(repo, Path("cmru"))
    assert mutation_campaign._fixture_matches_manifest(
        template_root=workspace,
        project_prefix=Path("cmru"),
        manifest=manifest,
    )

    (project / "tests" / "test_fixture.py").write_text(
        "def test_fixture(): assert 'changed' == 'changed'\n", encoding="utf-8",
    )
    candidate_workspace = tmp_path / "candidate"
    candidate_workspace.mkdir()
    frozen_candidate = mutation_campaign._copy_frozen_fixture(
        template_root=workspace,
        project_prefix=Path("cmru"),
        workspace=candidate_workspace,
    )
    assert (frozen_candidate / "tests" / "test_fixture.py").read_text(encoding="utf-8") == (
        "def test_fixture(): assert 'original' == 'original'\n"
    )
    assert mutation_campaign._fixture_matches_manifest(
        template_root=workspace,
        project_prefix=Path("cmru"),
        manifest=manifest,
    )
    (workspace / "cmru" / "tests" / "test_fixture.py").write_text(
        "def test_fixture(): assert False\n", encoding="utf-8",
    )
    assert not mutation_campaign._fixture_matches_manifest(
        template_root=workspace,
        project_prefix=Path("cmru"),
        manifest=manifest,
    )


def test_test_manifest_fingerprints_dangling_fixture_symlinks_without_following_them(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text(
        "def test_ok(): assert True\n", encoding="utf-8",
    )
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    linked = repo / "libraries" / "worktree" / "run-gate.py"
    linked.parent.mkdir(parents=True)
    linked.symlink_to("missing-run-gate.py")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "libraries/worktree"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    manifest = mutation_campaign._test_manifest(repo, Path("cmru"))

    assert manifest["fixture_files"]["libraries/worktree/run-gate.py"] == hashlib.sha256(
        b"symlink\0missing-run-gate.py"
    ).hexdigest()


def _job(path: str = "cmru/src/cmru/thing.py", line: int = 7):
    return SimpleNamespace(
        path=path,
        site=SimpleNamespace(
            lineno=line,
            operator="python:compare-swap",
            description="Eq->NotEq",
        ),
    )


def _make_assay_source(repo: Path) -> Path:
    assay = repo / "assay"
    (assay / "src" / "assay").mkdir(parents=True)
    (assay / "src" / "assay" / "__init__.py").write_text(
        "__version__ = '1'\n", encoding="utf-8",
    )
    (assay / "analysis" / "src" / "assay_analysis").mkdir(parents=True)
    (assay / "analysis" / "src" / "assay_analysis" / "__init__.py").write_text(
        "VALUE = 1\n", encoding="utf-8",
    )
    (assay / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools]\npackage-dir = {'' = 'src'}\n"
        "[tool.setuptools.packages.find]\nwhere = ['src', 'analysis/src']\n",
        encoding="utf-8",
    )
    return assay


def _make_assay_source_with_sibling_package(repo: Path) -> tuple[Path, Path]:
    assay = _make_assay_source(repo)
    package = repo / "libraries" / "cowtree" / "src" / "cowtree"
    package.mkdir(parents=True)
    package_file = package / "__init__.py"
    package_file.write_text("VALUE = 1\n", encoding="utf-8")
    (assay / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools]\n"
        "package-dir = {'' = 'src', 'cowtree' = '../libraries/cowtree/src/cowtree'}\n"
        "[tool.setuptools.packages.find]\n"
        "where = ['src', 'analysis/src', '../libraries/cowtree/src']\n",
        encoding="utf-8",
    )
    return assay, package_file


def test_assay_package_paths_accept_the_declared_sibling_library_roots(tmp_path):
    repo = tmp_path / "repo"
    assay, _package_file = _make_assay_source_with_sibling_package(repo)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", "libraries"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    roots = mutation_campaign._assay_source_package_paths(assay)

    assert "../libraries/cowtree/src" in roots
    assert "../libraries/cowtree/src/cowtree" in roots
    assert "pyproject.toml" in roots


def test_assay_install_preflight_tracks_a_declared_sibling_package_root(tmp_path):
    repo = tmp_path / "repo"
    assay, package_file = _make_assay_source_with_sibling_package(repo)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", "libraries"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    assert mutation_campaign._assay_install_tree_status(assay) == ""
    package_file.write_text("VALUE = 2\n", encoding="utf-8")

    status = mutation_campaign._assay_install_tree_status(assay)
    assert "libraries/cowtree/src/cowtree/__init__.py" in status
    source_status = mutation_campaign._assay_source_tree_status(assay)
    assert "libraries/cowtree/src/cowtree/__init__.py" in source_status


def test_assay_package_roots_refuse_a_source_outside_the_git_worktree(tmp_path):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    outside = tmp_path / "outside" / "src"
    outside.mkdir(parents=True)
    (assay / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools.packages.find]\nwhere = ['src', '../../outside/src']\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    with pytest.raises(RuntimeError, match="escapes its Git worktree"):
        mutation_campaign._assay_source_package_paths(assay)


def test_assay_package_roots_refuse_symlink_components_in_sibling_sources(tmp_path):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    actual = repo / "libraries" / "cowtree-real" / "src"
    (actual / "cowtree").mkdir(parents=True)
    (actual / "cowtree" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "libraries" / "cowtree").symlink_to(actual.parent, target_is_directory=True)
    (assay / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools.packages.find]\nwhere = ['src', '../libraries/cowtree/src']\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", "libraries/cowtree-real"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    with pytest.raises(RuntimeError, match="symlinked path component"):
        mutation_campaign._assay_source_package_paths(assay)


def test_assay_install_status_refuses_even_ignored_build_hooks(tmp_path):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    (repo / ".gitignore").write_text(
        "assay/setup.py\nassay/.assay/\nassay/.run-gate/\n"
        "assay/src/assay/__pycache__/\nassay/src/assay/*.pyc\n"
        "assay/.hypothesis/\nassay/coverage.json\nassay/junit-coverage.xml\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    (assay / "setup.py").write_text("raise RuntimeError('must not execute')\n", encoding="utf-8")
    (assay / ".assay").mkdir()
    (assay / ".assay" / "progress.jsonl").write_text("{}\n", encoding="utf-8")
    (assay / ".run-gate").mkdir()
    (assay / ".run-gate" / "history.json").write_text("{}\n", encoding="utf-8")
    cache = assay / "src" / "assay" / "__pycache__"
    cache.mkdir()
    (cache / "module.pyc").write_bytes(b"generated")
    hypothesis_constants = assay / ".hypothesis" / "constants"
    hypothesis_constants.mkdir(parents=True)
    (hypothesis_constants / "example-cache").write_bytes(b"generated")
    unicode_cache = assay / ".hypothesis" / "unicode_data" / "16.0.0"
    unicode_cache.mkdir(parents=True)
    (unicode_cache / "charmap.json.gz").write_bytes(b"generated")
    (assay / "coverage.json").write_text("{}\n", encoding="utf-8")
    (assay / "junit-coverage.xml").write_text("<testsuite/>\n", encoding="utf-8")

    status = mutation_campaign._assay_install_tree_status(assay)

    assert "assay/setup.py" in status
    for generated in (
        ".assay", ".run-gate", "__pycache__", ".hypothesis",
        "coverage.json", "junit-coverage.xml",
    ):
        assert generated not in status
    (assay / "setup.py").unlink()
    assert mutation_campaign._assay_install_tree_status(assay) == ""


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ("[tool.setuptools.packages.find\nwhere = ['src']\n", "could not derive"),
        ("[tool.setuptools]\n", "could not derive"),
        ("[tool.setuptools.packages.find]\nwhere = []\n", "non-empty"),
        ("[tool.setuptools.packages.find]\nwhere = '../src'\n", "non-empty"),
        ("[tool.setuptools.packages.find]\nwhere = ['/tmp/assay']\n", "unsafe package source root"),
        ("[tool.setuptools.packages.find]\nwhere = ['src', 'src']\n", "duplicate package source root"),
        ("[tool.setuptools.packages.find]\nwhere = ['missing']\n", "escapes or is missing"),
        ("[tool.setuptools]\ndata-files = { share = ['data.txt'] }\n"
         "[tool.setuptools.packages.find]\nwhere = ['src']\n", "unsupported setuptools settings"),
        ("[tool.setuptools]\next-modules = []\n"
         "[tool.setuptools.packages.find]\nwhere = ['src']\n", "unsupported setuptools settings"),
        ("[tool.setuptools]\nfuture-setting = true\n"
         "[tool.setuptools.packages.find]\nwhere = ['src']\n", "unsupported setuptools settings"),
        ("[tool.setuptools.packages.find]\nwhere = [1]\n", "invalid package source root"),
        ("[tool.setuptools.packages.find]\nwhere = ['']\n", "invalid package source root"),
        ("[tool.setuptools.packages.find]\nwhere = ['src/*']\n", "non-literal package source root"),
        ("[tool.setuptools]\npackage-dir = 'bad'\n"
         "[tool.setuptools.packages.find]\nwhere = ['src']\n", "package-dir.*mapping"),
        ("[tool.setuptools]\npackage-dir = { 'bad/name' = 'src' }\n"
         "[tool.setuptools.packages.find]\nwhere = ['src']\n", "invalid package-dir key"),
    ],
)
def test_assay_package_roots_refuse_unreadable_or_unsupported_build_metadata(
    tmp_path, metadata, message,
):
    source = tmp_path / "assay"
    (source / "src").mkdir(parents=True)
    (source / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n" + metadata,
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match=message):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_py_modules_until_import_binding_is_supported(tmp_path):
    source = tmp_path / "assay"
    (source / "src").mkdir(parents=True)
    (source / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    (source / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools]\npy-modules = ['helper']\n"
        "[tool.setuptools.packages.find]\nwhere = ['src']\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="unsupported setuptools settings: py-modules"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_a_missing_pyproject(tmp_path):
    source = tmp_path / "assay"
    source.mkdir()

    with pytest.raises(RuntimeError, match="regular file"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_a_non_setuptools_build_backend(tmp_path):
    source = tmp_path / "assay"
    (source / "src").mkdir(parents=True)
    (source / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'hatchling.build'\n\n"
        "[tool.setuptools.packages.find]\nwhere = ['src']\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="setuptools.build_meta"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_a_symlinked_source_directory(tmp_path):
    source = tmp_path / "assay"
    external = tmp_path / "external"
    source.mkdir()
    external.mkdir()
    (source / "src").symlink_to(external, target_is_directory=True)
    (source / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools.packages.find]\nwhere = ['src']\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="symlinked path component"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_a_symlink_component_inside_a_declared_root(tmp_path):
    source = tmp_path / "assay"
    source.mkdir()
    (source / "real" / "src").mkdir(parents=True)
    (source / "link").symlink_to(source / "real", target_is_directory=True)
    (source / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[tool.setuptools.packages.find]\nwhere = ['link/src']\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="symlinked path component"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_package_roots_refuse_symlinked_package_files(tmp_path):
    source = _make_assay_source(tmp_path / "repo")
    outside = tmp_path / "outside.py"
    outside.write_text("VALUE = 1\n", encoding="utf-8")
    (source / "src" / "assay" / "helper.py").symlink_to(outside)

    with pytest.raises(RuntimeError, match="contains a symlink entry"):
        mutation_campaign._assay_source_package_paths(source)


def test_assay_source_status_detects_ignored_core_package_files_even_if_assay_git_lies(
    tmp_path, monkeypatch,
):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    (repo / ".gitignore").write_text("core\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )

    ignored_module = assay / "analysis" / "src" / "assay_analysis" / "core" / "hidden.py"
    ignored_module.parent.mkdir(parents=True)
    ignored_module.write_text("VALUE = 1\n", encoding="utf-8")

    monkeypatch.setattr(assay_git, "run", lambda *args, **kwargs: "")
    assert mutation_campaign._assay_source_tree_status(assay)


def test_assay_source_status_allows_only_generated_cache_and_egg_info(tmp_path):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    (repo / ".gitignore").write_text(
        "__pycache__/\n*.pyc\n*.egg-info/\n", encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    cache = assay / "src" / "assay" / "__pycache__"
    cache.mkdir()
    (cache / "module.cpython-313.pyc").write_bytes(b"cache")
    egg_info = assay / "analysis" / "src" / "assay_analysis.egg-info"
    egg_info.mkdir()
    (egg_info / "PKG-INFO").write_text("generated\n", encoding="utf-8")

    assert mutation_campaign._assay_source_tree_status(assay) == ""


def test_mutation_campaign_uses_a_fresh_cache_before_importing_assay_source(
    tmp_path, monkeypatch,
):
    source_root = tmp_path / "source"
    package = source_root / "assay_cache_probe"
    cache = package / "__pycache__"
    cache.mkdir(parents=True)
    source = package / "__init__.py"
    source.write_text("VALUE = 'unchecked cache'\n", encoding="utf-8")
    bytecode = cache / f"__init__.{sys.implementation.cache_tag}.pyc"
    py_compile.compile(
        str(source),
        cfile=str(bytecode),
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
    )
    source.write_text("VALUE = 'committed source'\n", encoding="utf-8")
    stale = bytearray(bytecode.read_bytes())
    stale[4:8] = (1).to_bytes(4, "little")  # PEP 552 unchecked-hash cache.
    bytecode.write_bytes(stale)

    monkeypatch.delitem(sys.modules, "assay_cache_probe", raising=False)

    original_sys_path = list(sys.path)

    def import_from_assay_source(_argv, *, template_root):
        assert template_root.is_absolute()
        assert sys.pycache_prefix is not None
        assert "cmru-mutation-campaign-" in sys.pycache_prefix
        sys.path.insert(0, str(source_root))
        try:
            module = importlib.import_module("assay_cache_probe")
            return 0 if module.VALUE == "committed source" else 1
        finally:
            sys.path[:] = original_sys_path

    monkeypatch.setattr(mutation_campaign, "_run_campaign", import_from_assay_source)

    assert mutation_campaign.run([]) == 0
    sys.modules.pop("assay_cache_probe", None)


def test_assay_source_status_refuses_a_stale_pyc_outside_pycache(tmp_path):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    (repo / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    stale_bytecode = assay / "src" / "assay" / "removed_module.pyc"
    stale_bytecode.write_bytes(b"old importable bytecode")

    assert mutation_campaign._assay_source_tree_status(assay)


@pytest.mark.parametrize("index_flag", ["--assume-unchanged", "--skip-worktree"])
def test_assay_source_status_refuses_hidden_index_entries(tmp_path, index_flag):
    repo = tmp_path / "repo"
    assay = _make_assay_source(repo)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    source_file = assay / "src" / "assay" / "__init__.py"
    subprocess.run(
        ["git", "-C", str(repo), "update-index", index_flag, "assay/src/assay/__init__.py"],
        check=True,
    )
    source_file.write_text("__version__ = 'changed'\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="assume-unchanged or skip-worktree"):
        mutation_campaign._assay_source_tree_status(assay)


def test_campaign_status_ignores_a_shared_library_released_artifact_tree(tmp_path):
    """M2/L3: only `libraries/test-policy/src` is carried, so a released tree is clean.

    The repository root `.gitignore` ignores these released output directories
    with its `**/artifacts/`, `**/evidence/` and `**/logs/` rules;
    the dirty check excuses caches only.
    A whole-tree pathspec would therefore refuse a checkout that is committed and
    clean -- the same "control dies before a mutant" class as KI-209.
    """
    repo = tmp_path / "repo"
    project = repo / "cmru"
    (project / "tests").mkdir(parents=True)
    (project / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    policy = repo / "libraries" / "test-policy"
    (policy / "src" / "estate_test_policy").mkdir(parents=True)
    (policy / "src" / "estate_test_policy" / "plugin.py").write_text(
        "pytest_plugins = ()\n", encoding="utf-8",
    )
    (repo / "libraries" / "worktree" / "src" / "worktree").mkdir(parents=True)
    (repo / "libraries" / "worktree" / "src" / "worktree" / "__init__.py").write_text(
        "", encoding="utf-8",
    )
    (repo / ".gitignore").write_text("libraries/test-policy/artifacts/\n"
                                       "libraries/test-policy/evidence/\n"
                                       "libraries/test-policy/logs/\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", "cmru", "libraries", ".gitignore"], check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "commit", "-qm", "base"],
        check=True,
    )
    # A released test-policy tree, exactly as the estate has it: a wheel beside
    # its digest, evidence JSON and lane logs, all ignored and all untracked.
    release = policy / "artifacts" / "test-policy-v0.1.0" / "dist"
    release.mkdir(parents=True)
    (release / "test_policy-0.1.0-py3-none-any.whl").write_text("wheel\n", encoding="utf-8")
    (release / "test_policy-0.1.0-py3-none-any.whl.sha256").write_text("digest\n", encoding="utf-8")
    (policy / "artifacts" / "test-policy-v0.1.0" / "latest.json").write_text("{}\n", encoding="utf-8")
    evidence = policy / "evidence" / "cmru-release" / "test-policy-v0.1.0"
    evidence.mkdir(parents=True)
    (evidence / "evidence.json").write_text("{}\n", encoding="utf-8")
    logs = policy / "logs" / "cmru-release" / "test-policy-v0.1.0"
    logs.mkdir(parents=True)
    (logs / "run-tests.log").write_text("ok\n", encoding="utf-8")

    assert mutation_campaign._campaign_tree_status(repo, Path("cmru")) == ""

    # The dirty check still sees the tracked library's own source change.
    (policy / "src" / "estate_test_policy" / "plugin.py").write_text(
        "pytest_plugins = ()\n# changed\n", encoding="utf-8",
    )
    status = mutation_campaign._campaign_tree_status(repo, Path("cmru"))
    assert "libraries/test-policy/src/estate_test_policy/plugin.py" in status


def test_campaign_status_refuses_ignored_test_files_but_allows_pytest_cache(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    (project / "tests").mkdir(parents=True)
    (project / "tests" / "test_ok.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (repo / ".gitignore").write_text(
        "cmru/tests/hidden_test.py\ncmru/.pytest_cache/\ncmru/.run-gate/\n"
        "cmru/.assay/\ncmru/coverage.json\ncmru/junit-coverage.xml\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", ".gitignore"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    (project / "tests" / "hidden_test.py").write_text("def test_hidden(): assert False\n", encoding="utf-8")
    cache = project / ".pytest_cache" / "v" / "cache"
    cache.mkdir(parents=True)
    (cache / "nodeids").write_text("[]\n", encoding="utf-8")
    run_gate_state = project / ".run-gate" / "inflight"
    run_gate_state.mkdir(parents=True)
    (run_gate_state / "inflight.lock").write_text("lock\n", encoding="utf-8")
    (project / ".assay").mkdir()
    (project / ".assay" / "progress.jsonl").write_text("{}\n", encoding="utf-8")
    (project / "coverage.json").write_text("{}\n", encoding="utf-8")
    (project / "junit-coverage.xml").write_text("<testsuite/>\n", encoding="utf-8")

    status = mutation_campaign._campaign_tree_status(repo, Path("cmru"))
    assert "hidden_test.py" in status
    for generated in (".pytest_cache", ".run-gate", ".assay", "coverage.json", "junit-coverage.xml"):
        assert generated not in status


def test_assay_import_must_come_from_a_configured_source_root(tmp_path):
    source = _make_assay_source(tmp_path / "repo")

    assert mutation_campaign._assay_import_is_bound_to_source(
        source, str(source / "src" / "assay" / "__init__.py"),
    )
    assert not mutation_campaign._assay_import_is_bound_to_source(
        source, str(tmp_path / "installed" / "assay" / "__init__.py"),
    )
    assert not mutation_campaign._assay_import_is_bound_to_source(source, None)


def test_assay_import_binding_accepts_a_real_import_from_a_configured_root(tmp_path):
    import importlib.util

    source = _make_assay_source(tmp_path / "repo")
    package_file = source / "src" / "assay" / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        "assay", package_file, submodule_search_locations=[str(package_file.parent)],
    )
    assert spec is not None and spec.loader is not None
    imported = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imported)

    assert mutation_campaign._assay_import_is_bound_to_source(source, imported.__file__)


def test_mutation_campaign_refuses_dirty_analysis_source_before_baseline(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "src" / "cmru" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project / "tests").mkdir()
    (project / "tests" / "test_ok.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    dirty = assay / "analysis" / "src" / "assay_analysis" / "new_module.py"
    dirty.write_text("VALUE = 2\n", encoding="utf-8")
    import assay as assay_module

    monkeypatch.setattr(
        assay_module, "__file__", str(assay / "src" / "assay" / "__init__.py"),
    )
    monkeypatch.setattr(assay_git, "run", lambda *_args, **_kwargs: "")
    real_import = builtins.__import__

    def refuse_assay_import(name, *args, **kwargs):
        if name == "assay":
            pytest.fail("dirty Assay source was imported before the independent Git check")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse_assay_import)
    original_sys_path = list(sys.path)

    def baseline_must_not_run(*_args, **_kwargs):
        pytest.fail("campaign baseline ran before the Assay source closure check")

    monkeypatch.setattr(mutation_campaign, "_read_resource_limit_counters", baseline_must_not_run)
    monkeypatch.setattr(mutation_campaign, "_run", baseline_must_not_run)
    try:
        with pytest.raises(ValueError, match="clean Assay source tree"):
            mutation_campaign.run([
                "--repo-root", str(repo),
                "--project-root", str(project),
                "--assay-source", str(assay),
                "--base", head,
                "--max-mutants", "1",
                "--evidence", str(project / ".assay" / "evidence.json"),
                "--progress", str(project / ".assay" / "progress.jsonl"),
                "--", sys.executable, "-m", "pytest", "tests",
            ])
    finally:
        sys.path[:] = original_sys_path


def test_mutation_resume_refusal_happens_before_baseline(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "src" / "cmru" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project / "tests").mkdir()
    (project / "tests" / "test_ok.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    evidence = project / ".assay" / "evidence.json"
    evidence.parent.mkdir()
    evidence.write_text('{"schema_version": 4}', encoding="utf-8")
    import assay as assay_module

    monkeypatch.setattr(assay_module, "__file__", str(assay / "src" / "assay" / "__init__.py"))
    monkeypatch.setattr(
        mutation_campaign, "_run",
        lambda *_args, **_kwargs: pytest.fail("baseline ran before resume evidence was validated"),
    )
    original_sys_path = list(sys.path)
    try:
        with pytest.raises(
            ValueError,
            match="unsupported schema version; expected 8",
        ):
            mutation_campaign.run([
                "--repo-root", str(repo),
                "--project-root", str(project),
                "--assay-source", str(assay),
                "--base", head,
                "--max-mutants", "1",
                "--evidence", str(evidence),
                "--progress", str(project / ".assay" / "progress.jsonl"),
                "--resume",
                "--", sys.executable, "-m", "pytest", "tests",
            ])
    finally:
        sys.path[:] = original_sys_path


def test_resume_requires_an_assay_source_root_argument(tmp_path):
    with pytest.raises(TypeError, match="assay_source_root"):
        mutation_campaign._resume_results(
            evidence_path=tmp_path / "missing.json",
            repo_root=tmp_path,
            resume=False,
            base="base",
            head="head",
            project_prefix=Path("cmru"),
            assay_source_commit="assay",
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        )


def test_resume_refuses_an_explicit_none_assay_source_root(tmp_path):
    with pytest.raises(ValueError, match="requires an Assay source root"):
        mutation_campaign._resume_results(
            evidence_path=tmp_path / "missing.json",
            repo_root=tmp_path,
            resume=False,
            base="base",
            head="head",
            project_prefix=Path("cmru"),
            assay_source_commit="assay",
            assay_source_root=None,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        )


@pytest.mark.parametrize(
    ("changed_path", "pathspec"),
    [
        ("assay/analysis/src/assay_analysis/__init__.py", "assay/analysis/src"),
        ("libraries/cowtree/src/cowtree/__init__.py", "libraries/cowtree/src"),
    ],
)
def test_resume_compares_assay_source_from_its_linked_worktree(
        tmp_path, changed_path, pathspec):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay, _sibling_package = _make_assay_source_with_sibling_package(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests").mkdir()
    (project / "tests" / "test_thing.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", "cmru", "assay", "libraries"], check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()

    linked_root = repo / ".worktrees" / "assay-source"
    linked_root.parent.mkdir()
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "--detach", "-q", str(linked_root), base],
        check=True,
    )
    linked_assay = linked_root / "assay"
    changed_file = linked_root / changed_path
    changed_file.write_text("VALUE = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(linked_root), "add", pathspec], check=True)
    subprocess.run(
        ["git", "-C", str(linked_root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "change Assay source"],
        check=True,
    )
    changed_assay_commit = subprocess.run(
        ["git", "-C", str(linked_root), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    job = _job()
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": base,
        "head": base,
        "project_prefix": "cmru",
        "assay_source_commit": base,
        "max_mutants": 1,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "silence_policy": mutation_campaign._IDLE_BOUND_POLICY,
        "candidate_count": 1,
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [{
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
            "exit_code": 1,
            "outcome": "killed",
            "resource_limit_evidence": _zero_resource_evidence(),
        }],
    }
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=base,
            head=base,
            project_prefix=Path("cmru"),
            assay_source_commit=changed_assay_commit,
            assay_source_root=linked_assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]


def _zero_resource_evidence():
    counter = {"before": 0, "after": 0, "delta": 0}
    return {
        "cgroup_version": 2,
        "pids_events": {"max": dict(counter)},
        "memory_events": {
            "max": dict(counter),
            "oom": dict(counter),
            "oom_kill": dict(counter),
            "oom_group_kill": dict(counter),
        },
    }


def _limited_resource_evidence():
    evidence = _zero_resource_evidence()
    evidence["memory_events"]["oom_kill"]["after"] = 1
    evidence["memory_events"]["oom_kill"]["delta"] = 1
    return evidence


def _process_tree_evidence(
    *, leader_status: str = "exited", outliving_descendants: int = 0,
    descendants_signalled: int = 0,
):
    return {
        "protocol": "assay-process-tree/2",
        "leader_status": leader_status,
        "group_signalled_before_reap": leader_status == "timeout-killed",
        "outliving_descendants": outliving_descendants,
        "descendants_signalled": descendants_signalled,
        "signal": 9 if leader_status == "timeout-killed" else None,
        "descendants": [
            {"pid": 100 + index, "ppid": 50, "comm": "python"}
            for index in range(outliving_descendants)
        ],
        "clean": True,
    }


def _silence_evidence(*, idle_window=420.0, pressure_cap=360.0, gap=30.0, output_bytes=12):
    return {
        "idle_window_seconds": idle_window,
        "pressure_credit_cap_seconds": pressure_cap,
        "pressure_credit_seconds": 0.0,
        "max_effective_idle_seconds": idle_window + pressure_cap,
        "longest_output_gap_upper_bound_seconds": gap,
        "output_gap_measurement_resolution_seconds": 30.0,
        "output_bytes": output_bytes,
    }


def test_process_tree_evidence_fixture_matches_the_assay_wire_schema():
    evidence = _process_tree_evidence()

    assert ProcessTreeEvidence.from_dict(evidence).to_dict() == evidence


def test_assay_resource_limit_advisories_are_recorded_in_candidate_evidence():
    signature = (
        ("/cg", 1, True, True, True, True, True, True, False, False),
    )
    before = ResourceLimitCounters(
        pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=0,
        memory_oom_group_kill=0, limit_signature=signature,
        limit_values=((100, 200),),
    )
    after = ResourceLimitCounters(
        pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=0,
        memory_oom_group_kill=0, limit_signature=signature,
        limit_values=((120, 200),),
    )
    resource_evidence, advisories = mutation_campaign._resource_limit_evidence(
        before, after,
    )
    result = mutation_campaign._candidate_result(
        _job(), returncode=1, elapsed_seconds=2, idle_stopped=False,
        resource_limit_evidence=resource_evidence,
        resource_limit_advisories=advisories,
        process_tree_evidence=_process_tree_evidence(),
        silence_evidence=_silence_evidence(),
    )

    assert isinstance(resource_evidence, ResourceLimitEvidence)
    assert resource_evidence.limit_hit is False
    assert advisories == ("cgroup[0].pids.max changed: 100 -> 120",)
    assert asdict(result)["resource_limit_advisories"] == advisories


@pytest.mark.parametrize("control_idle_timeout", [False, True])
def test_campaign_control_unpacks_and_records_assay_resource_advisories(
    tmp_path, monkeypatch, capsys, control_idle_timeout,
):
    import assay
    from assay import diff as assay_diff
    from assay import mutation as assay_mutation

    repo = tmp_path / "repo"
    project = repo / "cmru"
    project.mkdir(parents=True)
    assay_source, _package_file = _make_assay_source_with_sibling_package(repo)
    before = ResourceLimitCounters(
        pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=0,
        memory_oom_group_kill=0,
        limit_signature=(("/cg", 1, True, True, True, True, True, True, False, False),),
        limit_values=((100, 200),),
    )
    after = ResourceLimitCounters(
        pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=0,
        memory_oom_group_kill=0,
        limit_signature=(("/cg", 1, True, True, True, True, True, True, False, False),),
        limit_values=((120, 200),),
    )
    resource_reads = iter((before, after))

    monkeypatch.setattr(mutation_campaign, "_assay_source_package_paths", lambda _source: ["src"])
    monkeypatch.setattr(mutation_campaign, "_assay_source_tree_status", lambda _source: "")
    monkeypatch.setattr(mutation_campaign, "_assay_import_is_bound_to_source", lambda *_args: True)
    monkeypatch.setattr(mutation_campaign, "_campaign_tree_status", lambda *_args: "")
    monkeypatch.setattr(mutation_campaign, "_git_head", lambda _root: "head")
    monkeypatch.setattr(mutation_campaign, "_test_manifest", lambda *_args: {})
    monkeypatch.setattr(mutation_campaign, "_fixture_matches_manifest", lambda **_kwargs: True)
    monkeypatch.setattr(mutation_campaign, "copy_project_fixture", lambda **_kwargs: None)
    monkeypatch.setattr(
        mutation_campaign, "_copy_frozen_fixture",
        lambda *, workspace, **_kwargs: workspace,
    )
    monkeypatch.setattr(mutation_campaign, "_read_resource_limit_counters", lambda: next(resource_reads))
    def fake_run(*_args, **kwargs):
        if control_idle_timeout:
            raise mutation_campaign.NoOutputGrowthExpired(
                ["pytest"],
                silence_evidence=_silence_evidence(
                    idle_window=kwargs["idle_window_seconds"],
                    pressure_cap=kwargs["pressure_credit_cap_seconds"],
                ),
                stdout="",
                process_tree_evidence=_process_tree_evidence(
                    leader_status="timeout-killed",
                ),
                descendants_killed=0,
            )
        return SimpleNamespace(
            returncode=0, stdout="", descendants_killed=0,
            process_tree_evidence=_process_tree_evidence(),
            silence_evidence=_silence_evidence(
                idle_window=kwargs["idle_window_seconds"],
                pressure_cap=kwargs["pressure_credit_cap_seconds"],
            ),
        )

    monkeypatch.setattr(mutation_campaign, "_run", fake_run)
    monkeypatch.setattr(assay_git, "resolve_base", lambda *_args, **_kwargs: "base")
    monkeypatch.setattr(assay_git, "run", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(assay_diff, "parse_added_lines", lambda _diff: [])
    monkeypatch.setattr(assay_mutation, "resolve_mutation_targets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(assay_mutation, "collect_mutation_sites", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(assay, "__file__", str(assay_source / "src" / "assay" / "__init__.py"))

    evidence_path = tmp_path / "mutation.json"
    progress_path = tmp_path / "progress.jsonl"
    result = mutation_campaign._run_campaign(
        [
            "--repo-root", str(repo), "--project-root", str(project),
            "--assay-source", str(assay_source), "--base", "base",
            "--max-mutants", "1",
            "--evidence", str(evidence_path), "--progress", str(progress_path),
            "--", sys.executable, "-m", "pytest", "tests",
        ],
        template_root=tmp_path / "fixture-template",
    )

    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence["baseline_resource_limit_advisories"] == [
        "cgroup[0].pids.max changed: 100 -> 120",
    ]
    if control_idle_timeout:
        progress = [
            json.loads(line) for line in progress_path.read_text(encoding="utf-8").splitlines()
        ]
        output = capsys.readouterr().out
        assert result == 2
        assert evidence["status"] == "inconclusive"
        assert evidence["baseline_exit_code"] == 124
        assert evidence["baseline_termination"] == "no-output"
        assert evidence["candidate_silence_bounds"] is None
        assert evidence["results"] == []
        assert progress[-1]["status"] == "inconclusive"
        assert "exit=2" in output
        assert "passed" not in output
    else:
        assert result == 0


@pytest.mark.parametrize("candidate_limit_hit", [False, True])
def test_campaign_candidate_unpacks_and_records_assay_resource_advisories(
    tmp_path, monkeypatch, candidate_limit_hit,
):
    import assay
    from assay import diff as assay_diff
    from assay import mutation as assay_mutation

    repo = tmp_path / "repo"
    project = repo / "cmru"
    project.mkdir(parents=True)
    assay_source, _package_file = _make_assay_source_with_sibling_package(repo)
    signature = (
        ("/cg", 1, True, True, True, True, True, True, False, False),
    )

    def counters(*, pids_max_value=100, oom_kill=0):
        return ResourceLimitCounters(
            pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=oom_kill,
            memory_oom_group_kill=0, limit_signature=signature,
            limit_values=((pids_max_value, 200),),
        )

    baseline = counters()
    candidate_after = counters(
        pids_max_value=120,
        oom_kill=1 if candidate_limit_hit else 0,
    )
    resource_reads = iter((baseline, baseline, baseline, candidate_after))
    job = SimpleNamespace(
        path="cmru/src/cmru/thing.py",
        original_text="value = 1\n",
        site=SimpleNamespace(
            lineno=7,
            operator="python:compare-swap",
            description="Eq->NotEq",
            apply=lambda _source: b"value = 2\n",
        ),
    )
    run_calls = 0

    def run(_argv, **_kwargs):
        nonlocal run_calls
        run_calls += 1
        return SimpleNamespace(
            returncode=0 if run_calls == 1 else 1,
            stdout="",
            descendants_killed=0,
            process_tree_evidence=_process_tree_evidence(),
            silence_evidence=_silence_evidence(
                idle_window=_kwargs["idle_window_seconds"],
                pressure_cap=_kwargs["pressure_credit_cap_seconds"],
            ),
        )

    def copy_candidate_fixture(*, workspace, project_prefix, **_kwargs):
        candidate_project = workspace / project_prefix
        target = candidate_project / "src" / "cmru" / "thing.py"
        target.parent.mkdir(parents=True)
        target.write_text(job.original_text, encoding="utf-8")
        return candidate_project

    monkeypatch.setattr(mutation_campaign, "_assay_source_package_paths", lambda _source: ["src"])
    monkeypatch.setattr(mutation_campaign, "_assay_source_tree_status", lambda _source: "")
    monkeypatch.setattr(mutation_campaign, "_assay_import_is_bound_to_source", lambda *_args: True)
    monkeypatch.setattr(mutation_campaign, "_campaign_tree_status", lambda *_args: "")
    monkeypatch.setattr(mutation_campaign, "_git_head", lambda _root: "head")
    monkeypatch.setattr(mutation_campaign, "_test_manifest", lambda *_args: {})
    monkeypatch.setattr(mutation_campaign, "_fixture_matches_manifest", lambda **_kwargs: True)
    monkeypatch.setattr(mutation_campaign, "copy_project_fixture", lambda **_kwargs: None)
    monkeypatch.setattr(mutation_campaign, "_copy_frozen_fixture", copy_candidate_fixture)
    monkeypatch.setattr(mutation_campaign, "_read_resource_limit_counters", lambda: next(resource_reads))
    monkeypatch.setattr(mutation_campaign, "_run", run)
    monkeypatch.setattr(assay_git, "resolve_base", lambda *_args, **_kwargs: "base")
    monkeypatch.setattr(assay_git, "run", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(assay_diff, "parse_added_lines", lambda _diff: [])
    monkeypatch.setattr(assay_mutation, "resolve_mutation_targets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(assay_mutation, "collect_mutation_sites", lambda *_args, **_kwargs: [job])
    monkeypatch.setattr(assay, "__file__", str(assay_source / "src" / "assay" / "__init__.py"))

    evidence_path = tmp_path / "mutation.json"
    progress_path = tmp_path / "progress.jsonl"
    argv = [
        "--repo-root", str(repo), "--project-root", str(project),
        "--assay-source", str(assay_source), "--base", "base",
        "--max-mutants", "1",
        "--evidence", str(evidence_path), "--progress", str(progress_path),
        "--", sys.executable, "-m", "pytest", "tests",
    ]

    if candidate_limit_hit:
        with pytest.raises(RuntimeError, match="resource-limit event occurred during candidate 0"):
            mutation_campaign._run_campaign(
                argv, template_root=tmp_path / "fixture-template",
            )
    else:
        assert mutation_campaign._run_campaign(
            argv, template_root=tmp_path / "fixture-template",
        ) == 0

    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    candidate_record = evidence["results"][0]
    assert evidence["schema_version"] == mutation_campaign.EVIDENCE_SCHEMA_VERSION
    assert candidate_record["resource_limit_advisories"] == [
        "cgroup[0].pids.max changed: 100 -> 120",
    ]
    assert ResourceLimitEvidence.from_dict(
        candidate_record["resource_limit_evidence"]
    ).limit_hit is candidate_limit_hit
    assert candidate_record["outcome"] == ("crashed" if candidate_limit_hit else "killed")
    assert candidate_record["termination"] == ("resource-limit" if candidate_limit_hit else "exit")

    progress = [json.loads(line) for line in progress_path.read_text(encoding="utf-8").splitlines()]
    candidate_event = next(event for event in progress if event["event"] == "candidate")
    assert candidate_event["outcome"] == candidate_record["outcome"]
    assert ResourceLimitEvidence.from_dict(
        candidate_event["resource_limit_evidence"]
    ).limit_hit is candidate_limit_hit
    assert candidate_event["resource_limit_advisories"] == candidate_record[
        "resource_limit_advisories"
    ]
    assert evidence["status"] == ("infrastructure-error" if candidate_limit_hit else "passed")


def _with_process_tree_contract(document, *, jobs=None):
    document["schema_version"] = mutation_campaign.EVIDENCE_SCHEMA_VERSION
    document["candidate_isolation"] = "process-tree/1"
    identities = jobs if jobs is not None else document.get("results", [])
    document["candidate_manifest"] = [
        {
            "index": index,
            "path": item.path if hasattr(item, "path") else item["path"],
            "line": item.site.lineno if hasattr(item, "site") else item["line"],
            "operator": item.site.operator if hasattr(item, "site") else item["operator"],
            "description": (
                item.site.description if hasattr(item, "site") else item["description"]
            ),
        }
        for index, item in enumerate(identities)
    ]
    document["candidate_count"] = len(document["candidate_manifest"])
    document["candidate_indices"] = list(range(len(document["candidate_manifest"])))
    document["scope"] = "whole"
    document["shard"] = None
    document["silence_policy"] = dict(mutation_campaign._IDLE_BOUND_POLICY)
    document.setdefault("baseline_exit_code", 0)
    document.setdefault("baseline_termination", "exit")
    document.setdefault("baseline_resource_limit_evidence", _zero_resource_evidence())
    document["baseline_resource_limit_advisories"] = []
    document["baseline_process_tree_evidence"] = _process_tree_evidence()
    document["baseline_silence_evidence"] = _silence_evidence(
        idle_window=mutation_campaign._CONTROL_IDLE_WINDOW_SECONDS,
        pressure_cap=mutation_campaign._pressure_credit_cap(
            mutation_campaign._CONTROL_IDLE_WINDOW_SECONDS,
        ),
        gap=30.0,
    )
    candidate_window = mutation_campaign.candidate_idle_window_seconds(30.0)
    candidate_pressure_cap = mutation_campaign._pressure_credit_cap(candidate_window)
    document["candidate_silence_bounds"] = {
        "idle_window_seconds": candidate_window,
        "pressure_credit_cap_seconds": candidate_pressure_cap,
        "max_effective_idle_seconds": candidate_window + candidate_pressure_cap,
    }
    for result in document.get("results", []):
        if result is None:
            continue
        result.setdefault("resource_limit_evidence", _zero_resource_evidence())
        result.setdefault("resource_limit_advisories", [])
        if result.get("silence_evidence") is None:
            result["silence_evidence"] = _silence_evidence(
                idle_window=candidate_window,
                pressure_cap=candidate_pressure_cap,
            )
        if result.get("outcome") == "killed":
            result.setdefault("termination", "exit")
        status = "timeout-killed" if result.get("outcome") == "timeout" else "exited"
        result["process_tree_evidence"] = _process_tree_evidence(
            leader_status=status,
            outliving_descendants=result.get("descendants_killed", 0),
            descendants_signalled=result.get("descendants_killed", 0),
        )
    return document


def _shard_evidence_document(
    shard_index, shard_count, *, head="head", base="base", manifest_change=None,
    missing_candidate=None, survivor_candidate=None, timeout_candidate=None,
):
    jobs = [_job(line=20 + index) for index in range(5)]
    manifest = mutation_campaign._candidate_manifest(jobs)
    if manifest_change is not None:
        manifest[manifest_change]["description"] += " changed"
    candidate_indices = mutation_campaign._shard_candidate_indices(
        len(jobs), (shard_index, shard_count),
    )
    results = [None] * len(jobs)
    for candidate_index in candidate_indices:
        if candidate_index == missing_candidate:
            continue
        idle_stopped = candidate_index == timeout_candidate
        returncode = 0 if candidate_index == survivor_candidate else 1
        result = mutation_campaign._candidate_result(
            jobs[candidate_index],
            returncode=None if idle_stopped else returncode,
            elapsed_seconds=1,
            idle_stopped=idle_stopped,
            resource_limit_evidence=ResourceLimitEvidence.from_dict(
                _zero_resource_evidence()
            ),
            process_tree_evidence=_process_tree_evidence(
                leader_status="timeout-killed" if idle_stopped else "exited",
            ),
            silence_evidence=_silence_evidence(),
        )
        results[candidate_index] = asdict(result)
    shard_outcome = (
        "passed"
        if all(
            results[index] is not None and results[index]["outcome"] == "killed"
            for index in candidate_indices
        )
        else "failed"
    )
    return {
        "schema_version": mutation_campaign.EVIDENCE_SCHEMA_VERSION,
        "candidate_isolation": "process-tree/1",
        "tool": "test fixture",
        "assay_source": "assay",
        "assay_source_commit": "assay-head",
        "assay_distribution_version": "test-version",
        "base": base,
        "head": head,
        "project_prefix": "cmru",
        "max_mutants": 100,
        "silence_policy": dict(mutation_campaign._IDLE_BOUND_POLICY),
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "test_manifest": {"files": {}, "fixture_files": {}, "pyproject_sha256": "test"},
        "candidate_count": len(jobs),
        "candidate_manifest": manifest,
        "candidate_indices": candidate_indices,
        "scope": "shard",
        "shard": {"index": shard_index, "count": shard_count},
        "shard_complete": True,
        "shard_outcome": shard_outcome,
        "status": "partial",
        "results": results,
        "control_seconds": 1794.0,
        "baseline_exit_code": 0,
        "baseline_termination": "exit",
        "baseline_resource_limit_evidence": _zero_resource_evidence(),
        "baseline_resource_limit_advisories": [],
        "baseline_process_tree_evidence": _process_tree_evidence(),
        "baseline_silence_evidence": _silence_evidence(
            idle_window=mutation_campaign._CONTROL_IDLE_WINDOW_SECONDS,
            pressure_cap=mutation_campaign._pressure_credit_cap(
                mutation_campaign._CONTROL_IDLE_WINDOW_SECONDS,
            ),
            gap=30.0,
        ),
        "candidate_silence_bounds": {
            "idle_window_seconds": mutation_campaign.candidate_idle_window_seconds(30.0),
            "pressure_credit_cap_seconds": mutation_campaign._pressure_credit_cap(
                mutation_campaign.candidate_idle_window_seconds(30.0),
            ),
            "max_effective_idle_seconds": mutation_campaign._MAX_EFFECTIVE_IDLE_SECONDS,
        },
    }


def _write_shard_document(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_shard_spec_uses_assay_zero_based_syntax_and_ordered_round_robin():
    assert mutation_campaign._parse_shard_spec("0/3") == (0, 3)
    assert mutation_campaign._shard_candidate_indices(10, (0, 3)) == [0, 3, 6, 9]
    assert mutation_campaign._shard_candidate_indices(10, (1, 3)) == [1, 4, 7]
    assert mutation_campaign._shard_candidate_indices(10, (2, 3)) == [2, 5, 8]
    with pytest.raises(ValueError, match="INDEX/COUNT"):
        mutation_campaign._parse_shard_spec("1 of 3")


def _r2_lane_command() -> tuple[dict, str]:
    config = tomllib.loads((REPO_ROOT / "cmru" / "run-gate.toml").read_text(encoding="utf-8"))
    lane = config["lanes"]["r2"]
    return lane, "\n".join(lane["argv"])


def _r2_lane_shard_paths(shard_arg: str | None) -> tuple[str, str]:
    _lane, command = _r2_lane_command()
    match = re.search(r"<<'PY'\n(.*?)\nPY\n", command, re.DOTALL)
    assert match is not None, "r2 lane prelude python block is missing"
    lane_args = [] if shard_arg is None else ["--shard", shard_arg]
    result = subprocess.run(
        [sys.executable, "-c", match.group(1), *lane_args],
        cwd=REPO_ROOT / "cmru",
        capture_output=True, text=True, check=True,
    )
    lines = result.stdout.splitlines()
    assert len(lines) == 2, result.stdout
    return lines[0], lines[1]


def test_shard_evidence_paths_name_each_shard_and_keep_whole_campaign_names():
    assert mutation_campaign.shard_evidence_paths((2, 8)) == (
        ".assay/mutation-cmru-shard2of8.json",
        ".assay/progress-mutation-cmru-shard2of8.jsonl",
    )
    assert mutation_campaign.shard_evidence_paths(None) == (
        ".assay/mutation-cmru.json",
        ".assay/progress-mutation-cmru.jsonl",
    )


def test_r2_lane_guard_runs_before_expensive_steps_and_forwards_only_a_shard():
    lane, command = _r2_lane_command()

    assert lane["accepts_args"] is True
    assert "validate_r2_lane_args(sys.argv[1:])" in command
    assert "shard = validate_r2_lane_args" in command
    assert "shard_evidence_paths(shard)" in command
    assert command.index("validate_r2_lane_args") < command.index("check_assay_source.py")
    assert command.index("validate_r2_lane_args") < command.index("pip install")
    assert command.index("validate_r2_lane_args") < command.index("local_baseline_facts.py")
    assert '--evidence "$SHARD_EVIDENCE"' in command
    assert '--progress "$SHARD_PROGRESS"' in command
    assert "--evidence .assay/mutation-cmru.json" not in command
    assert "--progress .assay/progress-mutation-cmru.jsonl" not in command
    assert '--resume "$@" --' in command


def test_r2_lane_prelude_derives_whole_and_shard_paths_from_the_real_helper():
    assert _r2_lane_shard_paths(None) == (
        ".assay/mutation-cmru.json",
        ".assay/progress-mutation-cmru.jsonl",
    )
    assert _r2_lane_shard_paths("2/8") == (
        ".assay/mutation-cmru-shard2of8.json",
        ".assay/progress-mutation-cmru-shard2of8.jsonl",
    )
    assert _r2_lane_shard_paths("0/3") == (
        ".assay/mutation-cmru-shard0of3.json",
        ".assay/progress-mutation-cmru-shard0of3.jsonl",
    )


def test_r2_lane_declares_whole_and_every_shard_artifact_without_globbing():
    lane, _command = _r2_lane_command()
    artifacts = lane["artifacts"]
    assert ".assay/mutation-cmru.json" in artifacts
    assert ".assay/progress-mutation-cmru.jsonl" in artifacts
    assert not any("*" in entry for entry in artifacts)
    for index in range(8):
        assert f".assay/mutation-cmru-shard{index}of8.json" in artifacts
        assert f".assay/progress-mutation-cmru-shard{index}of8.jsonl" in artifacts


def test_two_local_shards_in_one_checkout_keep_distinct_complete_evidence(tmp_path):
    project = tmp_path / "cmru-worktree"
    paths = []
    for index in range(2):
        evidence_relative, progress_relative = _r2_lane_shard_paths(f"{index}/2")
        assert progress_relative == f".assay/progress-mutation-cmru-shard{index}of2.jsonl"
        evidence_path = project / evidence_relative
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        mutation_campaign._write_evidence(
            evidence_path,
            _shard_evidence_document(index, 2),
        )
        paths.append(evidence_path)

    assert paths[0] != paths[1]
    assert all(path.is_file() for path in paths)
    for index, path in enumerate(paths):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["scope"] == "shard"
        assert document["shard"] == {"index": index, "count": 2}
        assert document["shard_outcome"] == "passed"

    merged = mutation_campaign.merge_shard_evidence(
        shard_count=2,
        evidence_paths=paths,
        output_path=project / ".assay" / "mutation-cmru-merged.json",
    )
    assert merged["scope"] == "whole"
    assert merged["status"] == "passed"


def test_r2_lane_argument_guard_accepts_only_empty_or_one_shard_selector():
    assert mutation_campaign.validate_r2_lane_args([]) is None
    assert mutation_campaign.validate_r2_lane_args(["--shard", "1/3"]) == (1, 3)


@pytest.mark.parametrize(
    "argv",
    [
        ["--base", "HEAD~1"],
        ["--help"],
        ["--evidence", "somewhere.json"],
        ["--shard", "0/3", "--"],
        ["--shard", "3/3"],
    ],
)
def test_r2_lane_argument_guard_refuses_overrides_and_malformed_shards(argv):
    with pytest.raises(ValueError):
        mutation_campaign.validate_r2_lane_args(argv)


def test_merge_requires_exactly_one_complete_evidence_file_per_shard(tmp_path):
    evidence_paths = [
        _write_shard_document(
            tmp_path / f"shard-{index}.json",
            _shard_evidence_document(index, 3),
        )
        for index in range(3)
    ]
    output = tmp_path / "merged.json"

    merged = mutation_campaign.merge_shard_evidence(
        shard_count=3,
        evidence_paths=evidence_paths,
        output_path=output,
    )

    assert output.is_file()
    assert merged["scope"] == "whole"
    assert merged["status"] == "passed"
    assert merged["shard"] is None
    assert merged["candidate_indices"] == list(range(5))
    assert all(result["outcome"] == "killed" for result in merged["results"])
    assert [item["index"] for item in merged["shard_merge"]["shards"]] == [0, 1, 2]

    cli_output = tmp_path / "cli-merged.json"
    cli_argv = ["--merge-shards", "3"]
    for path in evidence_paths:
        cli_argv.extend(["--shard-evidence", str(path)])
    cli_argv.extend(["--merge-output", str(cli_output)])
    assert mutation_campaign._run_campaign(cli_argv, template_root=tmp_path) == 0
    assert json.loads(cli_output.read_text(encoding="utf-8"))["scope"] == "whole"
    with pytest.raises(ValueError, match="campaign option.*--base"):
        mutation_campaign._run_campaign(
            [*cli_argv, "--base", "ignored"], template_root=tmp_path,
        )
    assert not cli_output.exists()

    with pytest.raises(ValueError, match="requires exactly 3 .* got 2"):
        mutation_campaign.merge_shard_evidence(
            shard_count=3,
            evidence_paths=evidence_paths[:2],
            output_path=tmp_path / "short-merge.json",
        )


@pytest.mark.parametrize(
    ("bad_shard", "change", "message"),
    [
        (1, {"shard_index": 0}, "duplicate shard 0/3"),
        (1, {"head": "other-head"}, "shard 1/3 .* head differs"),
        (1, {"base": "other-base"}, "shard 1/3 .* base differs"),
        (1, {"manifest_change": 0}, "shard 1/3 .* candidate_manifest differs"),
        (2, {"missing_candidate": 2}, "shard 2/3: candidate 2 has no completed result"),
    ],
)
def test_merge_refuses_duplicate_mismatched_or_incomplete_named_shards(
    tmp_path, bad_shard, change, message,
):
    paths = []
    for index in range(3):
        shard_index = change.get("shard_index", index) if index == bad_shard else index
        kwargs = (
            {key: value for key, value in change.items() if key != "shard_index"}
            if index == bad_shard else {}
        )
        document = _shard_evidence_document(shard_index, 3, **kwargs)
        paths.append(_write_shard_document(tmp_path / f"shard-{index}.json", document))

    with pytest.raises(ValueError, match=message):
        mutation_campaign.merge_shard_evidence(
            shard_count=3,
            evidence_paths=paths,
            output_path=tmp_path / "merged.json",
        )


def test_merge_marks_whole_change_failed_when_a_complete_shard_has_a_survivor(tmp_path):
    paths = [
        _write_shard_document(
            tmp_path / f"shard-{index}.json",
            _shard_evidence_document(
                index, 3, survivor_candidate=1 if index == 1 else None,
            ),
        )
        for index in range(3)
    ]

    merged = mutation_campaign.merge_shard_evidence(
        shard_count=3,
        evidence_paths=paths,
        output_path=tmp_path / "merged.json",
    )

    assert merged["scope"] == "whole"
    assert merged["status"] == "failed"
    assert merged["results"][1]["outcome"] == "survived"


def test_merge_keeps_candidate_timeout_in_its_own_failed_bucket(tmp_path):
    paths = [
        _write_shard_document(
            tmp_path / f"shard-{index}.json",
            _shard_evidence_document(
                index, 3, timeout_candidate=0 if index == 0 else None,
            ),
        )
        for index in range(3)
    ]

    merged = mutation_campaign.merge_shard_evidence(
        shard_count=3,
        evidence_paths=paths,
        output_path=tmp_path / "merged.json",
    )

    assert merged["status"] == "failed"
    assert merged["results"][0]["outcome"] == "timeout"
    assert merged["results"][0]["termination"] == "no-output"
    assert merged["results"][0]["exit_code"] == 124


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"baseline_exit_code": 2}, "baseline_exit_code must be 0"),
        ({"baseline_resource_limit": True}, "baseline resource limit was hit"),
        ({"baseline_tree_clean": False}, "baseline process tree is not clean"),
        ({"head": ""}, "missing non-empty common field head"),
        ({"assay_source_commit": ""}, "missing non-empty common field assay_source_commit"),
        ({"candidate_count": 0}, "candidate_count must be positive"),
        ({"test_argv": []}, "test_argv must be a non-empty string list"),
        ({"test_manifest": {}}, "test_manifest must be non-empty"),
        ({"operators": []}, "operators must be a non-empty string list"),
        ({"max_mutants": 0}, "max_mutants must be positive"),
        ({"silence_policy": {}}, "silence_policy does not match schema 8"),
    ],
)
def test_merge_requires_clean_baseline_and_nonempty_common_fields(
    tmp_path, change, message,
):
    paths = []
    for index in range(3):
        document = _shard_evidence_document(index, 3)
        if index == 1:
            if "baseline_exit_code" in change:
                document["baseline_exit_code"] = change["baseline_exit_code"]
            if change.get("baseline_resource_limit"):
                document["baseline_resource_limit_evidence"] = _limited_resource_evidence()
            if "baseline_tree_clean" in change:
                document["baseline_process_tree_evidence"]["clean"] = change["baseline_tree_clean"]
            for field in (
                "head", "base", "project_prefix", "assay_source_commit",
                "assay_distribution_version", "candidate_count", "test_argv",
                "test_manifest", "operators", "max_mutants", "silence_policy",
            ):
                if field in change:
                    document[field] = change[field]
        paths.append(_write_shard_document(tmp_path / f"shard-{index}.json", document))

    with pytest.raises(ValueError, match=message):
        mutation_campaign.merge_shard_evidence(
            shard_count=3,
            evidence_paths=paths,
            output_path=tmp_path / "merged.json",
        )


def test_refused_merge_removes_stale_pass_file_after_alias_checks(tmp_path):
    paths = [
        _write_shard_document(
            tmp_path / f"shard-{index}.json",
            _shard_evidence_document(index, 3),
        )
        for index in range(3)
    ]
    paths[1].write_text('{"schema_version": 7}\n', encoding="utf-8")
    output = tmp_path / "merged.json"
    output.write_text('{"scope":"whole","status":"passed"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported schema_version; expected 8, got 7"):
        mutation_campaign.merge_shard_evidence(
            shard_count=3,
            evidence_paths=paths,
            output_path=output,
        )

    assert not output.exists()


def test_merge_same_file_alias_check_preserves_the_input_evidence_path(tmp_path):
    evidence = _write_shard_document(
        tmp_path / "shard.json", _shard_evidence_document(0, 1),
    )
    hard_link = tmp_path / "merge-hard-link.json"
    hard_link.hardlink_to(evidence)

    with pytest.raises(ValueError, match="same file as --shard-evidence"):
        mutation_campaign.merge_shard_evidence(
            shard_count=1,
            evidence_paths=[evidence],
            output_path=hard_link,
        )

    assert evidence.is_file()
    assert hard_link.is_file()


def _make_resume_case(
    tmp_path, *, baseline_advisories, candidate_advisories, jobs=None, shard=None,
):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text(
        "def test_ok(): assert True\n", encoding="utf-8",
    )
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    jobs = list(jobs or [_job()])
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": head,
        "head": head,
        "project_prefix": "cmru",
        "assay_source_commit": head,
        "max_mutants": max(1, len(jobs)),
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": len(jobs),
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [
            asdict(mutation_campaign._candidate_result(
                job,
                returncode=1,
                elapsed_seconds=1,
                idle_stopped=False,
                resource_limit_evidence=ResourceLimitEvidence.from_dict(
                    _zero_resource_evidence()
                ),
                process_tree_evidence=_process_tree_evidence(),
            ))
            for job in jobs
        ],
    }
    document = _with_process_tree_contract(previous, jobs=jobs)
    if shard is not None:
        candidate_indices = mutation_campaign._shard_candidate_indices(len(jobs), shard)
        document["scope"] = "shard"
        document["shard"] = {"index": shard[0], "count": shard[1]}
        document["candidate_indices"] = candidate_indices
        document["results"] = [
            result if index in candidate_indices else None
            for index, result in enumerate(document["results"])
        ]
        document["status"] = "partial"
        document["shard_complete"] = False
        document["shard_outcome"] = None
    document["baseline_resource_limit_advisories"] = baseline_advisories
    first_completed = next(
        (result for result in document["results"] if result is not None), None,
    )
    if first_completed is not None:
        first_completed["resource_limit_advisories"] = candidate_advisories
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(document), encoding="utf-8")

    def resume_results(shard_override=shard):
        return mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=head,
            head=head,
            project_prefix=Path("cmru"),
            assay_source_commit=head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=jobs,
            max_mutants=max(1, len(jobs)),
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
            shard=shard_override,
        )

    return evidence, resume_results


def test_resume_accepts_valid_baseline_and_candidate_resource_advisories(tmp_path):
    evidence, resume_results = _make_resume_case(
        tmp_path,
        baseline_advisories=["baseline advisory"],
        candidate_advisories=["candidate advisory"],
    )

    resumed = resume_results()

    assert resumed[0]["resource_limit_advisories"] == ["candidate advisory"]
    assert json.loads(evidence.read_text(encoding="utf-8"))[
        "baseline_resource_limit_advisories"
    ] == ["baseline advisory"]


def test_shard_resume_reuses_only_its_recorded_candidates(tmp_path):
    evidence, resume_results = _make_resume_case(
        tmp_path,
        baseline_advisories=[],
        candidate_advisories=[],
        jobs=[_job(line=7), _job(line=8), _job(line=9)],
        shard=(1, 2),
    )

    resumed = resume_results()

    assert resumed[0] is None
    assert resumed[1]["outcome"] == "killed"
    assert resumed[2] is None
    assert resume_results((0, 2)) == [None, None, None]

    document = json.loads(evidence.read_text(encoding="utf-8"))
    document["results"][0] = dict(document["results"][1])
    evidence.write_text(json.dumps(document), encoding="utf-8")
    assert resume_results() == [None, None, None]


@pytest.mark.parametrize(
    ("scope", "invalid_value"),
    [
        ("baseline", "missing"),
        ("baseline", None),
        ("baseline", [1]),
        ("baseline", [""]),
        ("candidate", "missing"),
        ("candidate", None),
        ("candidate", [1]),
        ("candidate", [""]),
    ],
)
def test_resume_refuses_baseline_and_reruns_candidate_resource_advisories(
    tmp_path, scope, invalid_value,
):
    evidence, resume_results = _make_resume_case(
        tmp_path,
        baseline_advisories=["baseline advisory"],
        candidate_advisories=["candidate advisory"],
    )
    document = json.loads(evidence.read_text(encoding="utf-8"))
    field = (
        "baseline_resource_limit_advisories"
        if scope == "baseline" else "resource_limit_advisories"
    )
    target = document if scope == "baseline" else document["results"][0]
    if invalid_value == "missing":
        target.pop(field)
    else:
        target[field] = invalid_value
    evidence.write_text(json.dumps(document), encoding="utf-8")

    if scope == "baseline":
        with pytest.raises(ValueError, match="invalid baseline resource advisories"):
            resume_results()
    else:
        assert resume_results() == [None]


def _make_clean_survivor(document, *, index=0):
    result = document["results"][index]
    result.update({
        "outcome": "survived",
        "termination": "exit",
        "exit_code": 0,
        "descendants_killed": 0,
        "resource_limit_evidence": _zero_resource_evidence(),
        "resource_limit_advisories": [],
        "process_tree_evidence": _process_tree_evidence(),
    })
    return result


def test_resume_reuses_only_a_complete_event_free_survivor(tmp_path):
    evidence, resume_results = _make_resume_case(
        tmp_path, baseline_advisories=[], candidate_advisories=[],
    )
    document = json.loads(evidence.read_text(encoding="utf-8"))
    survivor = _make_clean_survivor(document)
    evidence.write_text(json.dumps(document), encoding="utf-8")

    assert resume_results() == [survivor]


@pytest.mark.parametrize("event", ["resource", "process-tree"])
def test_resume_reruns_a_survivor_with_an_event(tmp_path, event):
    evidence, resume_results = _make_resume_case(
        tmp_path, baseline_advisories=[], candidate_advisories=[],
    )
    document = json.loads(evidence.read_text(encoding="utf-8"))
    survivor = _make_clean_survivor(document)
    if event == "resource":
        counter = survivor["resource_limit_evidence"]["memory_events"]["oom_kill"]
        counter.update({"after": 1, "delta": 1})
    else:
        survivor["process_tree_evidence"].update({
            "outliving_descendants": 1,
            "descendants_signalled": 1,
            "descendants": [{"pid": 101, "ppid": 50, "comm": "python"}],
        })
    evidence.write_text(json.dumps(document), encoding="utf-8")

    assert resume_results() == [None]


@pytest.mark.parametrize("fingerprint", ["campaign", "assay-source", "test", "fixture"])
def test_resume_reruns_a_survivor_when_a_fingerprint_changes(tmp_path, fingerprint):
    evidence, resume_results = _make_resume_case(
        tmp_path, baseline_advisories=[], candidate_advisories=[],
    )
    document = json.loads(evidence.read_text(encoding="utf-8"))
    _make_clean_survivor(document)
    if fingerprint == "campaign":
        document["max_mutants"] += 1
    elif fingerprint == "assay-source":
        document["assay_source_commit"] = None
    elif fingerprint == "test":
        document["test_manifest"]["pyproject_sha256"] = "changed"
    else:
        document["test_manifest"]["fixture_files"]["changed.txt"] = "changed"
    evidence.write_text(json.dumps(document), encoding="utf-8")

    assert resume_results() == [None]


def test_resume_reuses_41_survivors_and_advances_past_a_timeout(tmp_path, monkeypatch):
    import assay
    from assay import diff as assay_diff
    from assay import mutation as assay_mutation

    repo = tmp_path / "repo"
    project = repo / "cmru"
    project.mkdir(parents=True)
    assay_source, _package_file = _make_assay_source_with_sibling_package(repo)
    source = project / "src" / "cmru" / "thing.py"
    source.parent.mkdir(parents=True)
    source.write_text("value = 1\n", encoding="utf-8")
    (project / "tests").mkdir()
    (project / "tests" / "test_thing.py").write_text(
        "def test_ok(): assert True\n", encoding="utf-8",
    )
    (project / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\n", encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay", "libraries"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test",
         "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    jobs = [
        SimpleNamespace(
            path="cmru/src/cmru/thing.py",
            original_text="value = 1\n",
            site=SimpleNamespace(
                lineno=20 + index,
                operator="python:compare-swap",
                description=f"candidate {index}",
                apply=lambda _source: b"value = 2\n",
            ),
        )
        for index in range(43)
    ]

    def survivor(job):
        return asdict(mutation_campaign._candidate_result(
            job, returncode=0, elapsed_seconds=1, idle_stopped=False,
            resource_limit_evidence=ResourceLimitEvidence.from_dict(
                _zero_resource_evidence()
            ),
            process_tree_evidence=_process_tree_evidence(),
            silence_evidence=_silence_evidence(),
        ))

    timeout = asdict(mutation_campaign._candidate_result(
        jobs[41], returncode=None, elapsed_seconds=120, idle_stopped=True,
        resource_limit_evidence=ResourceLimitEvidence.from_dict(
            _zero_resource_evidence()
        ),
        process_tree_evidence=_process_tree_evidence(
            leader_status="timeout-killed",
        ),
        silence_evidence=_silence_evidence(),
    ))
    previous = _with_process_tree_contract({
        "base": "base",
        "head": head,
        "project_prefix": "cmru",
        "assay_source_commit": head,
        "max_mutants": 100,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": [sys.executable, "-m", "pytest", "tests"],
        "test_manifest": {},
        "results": [survivor(job) for job in jobs[:41]] + [timeout, None],
    }, jobs=jobs)
    evidence_path = tmp_path / "mutation.json"
    evidence_path.write_text(json.dumps(previous), encoding="utf-8")
    prior = json.loads(evidence_path.read_text(encoding="utf-8"))
    progress_path = tmp_path / "progress.jsonl"
    candidate_runs = []

    def copy_candidate_fixture(*, workspace, project_prefix, **_kwargs):
        candidate_project = workspace / project_prefix
        target = candidate_project / "src" / "cmru" / "thing.py"
        target.parent.mkdir(parents=True)
        target.write_text("value = 1\n", encoding="utf-8")
        return candidate_project

    def run(_argv, **kwargs):
        label = kwargs["progress_label"]
        if label != "known-good control":
            candidate_runs.append(int(label.split()[1].split("/")[0]) - 1)
        return SimpleNamespace(
            returncode=0,
            stdout="",
            descendants_killed=0,
            process_tree_evidence=_process_tree_evidence(),
            silence_evidence=_silence_evidence(
                idle_window=kwargs["idle_window_seconds"],
                pressure_cap=kwargs["pressure_credit_cap_seconds"],
                gap=30.0 if label == "known-good control" else 60.0,
            ),
        )

    signature = (
        ("/cg", 1, True, True, True, True, True, True, False, False),
    )
    counters = ResourceLimitCounters(
        pids_max=0, memory_oom=0, memory_max=0, memory_oom_kill=0,
        memory_oom_group_kill=0, limit_signature=signature,
        limit_values=((100, 200),),
    )
    monkeypatch.setattr(mutation_campaign, "_assay_source_package_paths", lambda _source: ["src"])
    monkeypatch.setattr(mutation_campaign, "_assay_source_tree_status", lambda _source: "")
    monkeypatch.setattr(mutation_campaign, "_assay_import_is_bound_to_source", lambda *_args: True)
    monkeypatch.setattr(mutation_campaign, "_campaign_tree_status", lambda *_args: "")
    monkeypatch.setattr(mutation_campaign, "_git_head", lambda _root: head)
    monkeypatch.setattr(mutation_campaign, "_test_manifest", lambda *_args: {})
    monkeypatch.setattr(mutation_campaign, "_fixture_matches_manifest", lambda **_kwargs: True)
    monkeypatch.setattr(mutation_campaign, "copy_project_fixture", lambda **_kwargs: None)
    monkeypatch.setattr(mutation_campaign, "_copy_frozen_fixture", copy_candidate_fixture)
    monkeypatch.setattr(mutation_campaign, "_read_resource_limit_counters", lambda: counters)
    monkeypatch.setattr(mutation_campaign, "_run", run)
    monkeypatch.setattr(assay_git, "resolve_base", lambda *_args, **_kwargs: "base")
    monkeypatch.setattr(assay_git, "run", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(assay_diff, "parse_added_lines", lambda _diff: [])
    monkeypatch.setattr(assay_mutation, "resolve_mutation_targets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(assay_mutation, "collect_mutation_sites", lambda *_args, **_kwargs: jobs)
    monkeypatch.setattr(assay, "__file__", str(assay_source / "src" / "assay" / "__init__.py"))

    with pytest.raises(RuntimeError, match="did not kill every candidate"):
        mutation_campaign._run_campaign(
            [
                "--repo-root", str(repo), "--project-root", str(project),
                "--assay-source", str(assay_source), "--base", "base",
                "--max-mutants", "100", "--resume",
                "--evidence", str(evidence_path), "--progress", str(progress_path),
                "--", sys.executable, "-m", "pytest", "tests",
            ],
            template_root=tmp_path / "fixture-template",
        )

    progress = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    reused = [
        event["candidate_index"] for event in progress
        if event.get("event") == "candidate" and event.get("reused") is True
    ]
    assert reused == list(range(41))
    assert candidate_runs == [41, 42]
    completed = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert completed["results"][:41] == prior["results"][:41]
    assert completed["results"][41]["outcome"] == "survived"
    assert completed["results"][42]["outcome"] == "survived"


def _run_in_subreaper_process(argv, *, cwd, idle_window_seconds, output_dir, full_log=None):
    helper = '''
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
import mutation_campaign
log = open(sys.argv[7], "w+b") if len(sys.argv) > 7 else None
try:
    result = mutation_campaign._run(
        json.loads(sys.argv[3]), cwd=Path(sys.argv[4]),
        idle_window_seconds=float(sys.argv[5]), pressure_credit_cap_seconds=0.0,
        pressure_reader=lambda: None, output_dir=Path(sys.argv[6]),
        full_output_log=log,
    )
    payload = {
        "returncode": result.returncode,
        "stdout": result.stdout,
        "descendants_killed": result.descendants_killed,
        "process_tree_evidence": result.process_tree_evidence,
    }
except mutation_campaign.NoOutputGrowthExpired as exc:
    payload = {
        "idle_stopped": True,
        "stdout": exc.stdout,
        "descendants_killed": exc.descendants_killed,
        "process_tree_evidence": exc.process_tree_evidence,
        "silence_evidence": exc.silence_evidence,
    }
except mutation_campaign.CandidateIsolationError as exc:
    payload = {"isolation_error": str(exc)}
print(json.dumps(payload))
'''
    process = subprocess.run(
        [
            sys.executable, "-c", helper,
            str(Path(mutation_campaign.__file__).parent),
            str(REPO_ROOT / "assay" / "src"), json.dumps(list(argv)),
            str(cwd), str(idle_window_seconds), str(output_dir),
            *([str(full_log)] if full_log is not None else []),
        ],
        cwd=cwd, capture_output=True, text=True, timeout=20, check=False,
    )
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


def test_silent_hung_control_has_no_running_heartbeat_after_poll_expiries(
        monkeypatch, tmp_path, capsys):
    process_tree = importlib.import_module("assay.process_tree")
    now = [0.0]
    poll_seconds = 2.0
    monkeypatch.setattr(
        mutation_campaign, "_MUTATION_PROGRESS_INTERVAL_SECONDS", poll_seconds,
    )

    class FakeProcess:
        def __init__(self):
            self.waits = 0

        def wait(self, timeout=None):
            self.waits += 1
            now[0] += timeout
            raise subprocess.TimeoutExpired(["fake-command"], timeout)

    class FakeWindow:
        def __init__(self, cleanup_seconds):
            self.process = FakeProcess()
            self.finished_timed_out = False
            self.child_env = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def spawn(self, *args, **kwargs):
            self.child_env = kwargs["env"]
            return self.process

        def finish(self, **kwargs):
            self.finished_timed_out = kwargs.get("timed_out", False)
            return SimpleNamespace(
                outliving_descendants=0,
                to_dict=lambda: {"leader_status": "timeout-killed"},
            )

    created = []

    def new_window(*args, **kwargs):
        window = FakeWindow(*args, **kwargs)
        created.append(window)
        return window

    monkeypatch.setattr(process_tree, "ProcessTreeWindow", new_window)

    with pytest.raises(mutation_campaign.NoOutputGrowthExpired):
        mutation_campaign._run(
            ["fake-command"], cwd=tmp_path, idle_window_seconds=7.0,
            pressure_credit_cap_seconds=0.0,
            progress_label="known-good control", clock=lambda: now[0],
            pressure_reader=lambda: None,
        )

    output = capsys.readouterr().out
    assert created[0].process.waits == 4
    assert created[0].finished_timed_out is True
    assert created[0].child_env["PYTHONUNBUFFERED"] == "1"
    assert "mutation: known-good control starting" in output
    assert "mutation: known-good control still running" not in output


def test_running_heartbeat_requires_output_growth(monkeypatch, tmp_path, capsys):
    process_tree = importlib.import_module("assay.process_tree")
    now = [0.0]
    monkeypatch.setattr(mutation_campaign, "_MUTATION_PROGRESS_INTERVAL_SECONDS", 2.0)

    class FakeProcess:
        def __init__(self):
            self.waits = 0
            self.output = None

        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                self.output.write(b"pytest progress\n")
                self.output.flush()
                now[0] += timeout
                raise subprocess.TimeoutExpired(["fake-command"], timeout)
            if self.waits == 2:
                now[0] += timeout
                raise subprocess.TimeoutExpired(["fake-command"], timeout)
            return 0

    class FakeWindow:
        def __init__(self, cleanup_seconds):
            self.process = FakeProcess()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def spawn(self, *args, **kwargs):
            self.process.output = kwargs["stdout"]
            self.child_env = kwargs["env"]
            return self.process

        def finish(self, **kwargs):
            return SimpleNamespace(
                outliving_descendants=0,
                to_dict=lambda: {"leader_status": "exited"},
            )

    monkeypatch.setattr(process_tree, "ProcessTreeWindow", FakeWindow)
    result = mutation_campaign._run(
        ["fake-command"], cwd=tmp_path, idle_window_seconds=8.0,
        pressure_credit_cap_seconds=0.0, progress_label="candidate 1/1",
        clock=lambda: now[0], pressure_reader=lambda: None,
    )
    output = capsys.readouterr().out
    assert result.returncode == 0
    assert output.count("mutation: candidate 1/1 still running") == 1
    assert "output_bytes=" in output
    assert result.silence_evidence["longest_output_gap_upper_bound_seconds"] == 4.0
    assert "mutation: candidate 1/1 command exited 0" in output


def test_mutation_subprocess_stops_after_no_output_growth(tmp_path):
    result = _run_in_subreaper_process(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=tmp_path, idle_window_seconds=2.0, output_dir=tmp_path,
    )
    assert result["idle_stopped"] is True
    assert result["descendants_killed"] == 0


def test_mutation_idle_stop_reaps_a_setsid_grandchild_before_returning(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    child = (
        "import os,time; os.setsid(); "
        f"open({str(pid_file)!r},'w').write(str(os.getpid())); "
        "print('detached-output', flush=True); time.sleep(30)"
    )
    parent = (
        "import subprocess,sys,time; print('parent-output', flush=True); "
        "subprocess.Popen([sys.executable,'-c',sys.argv[1]]); time.sleep(30)"
    )
    result = _run_in_subreaper_process(
        [sys.executable, "-c", parent, child],
        cwd=tmp_path, idle_window_seconds=2.0, output_dir=tmp_path,
    )

    child_pid = int(pid_file.read_text(encoding="ascii"))
    assert result["idle_stopped"] is True
    assert result["descendants_killed"] >= 1
    assert "parent-output" in result["stdout"]
    assert "detached-output" in result["stdout"]
    assert not Path(f"/proc/{child_pid}").exists()


def test_mutation_normal_exit_with_setsid_grandchild_is_crashed(tmp_path):
    pid_file = tmp_path / "normal-grandchild.pid"
    child = (
        "import os,time; os.setsid(); "
        f"open({str(pid_file)!r},'w').write(str(os.getpid())); "
        "print('grandchild-output', flush=True); time.sleep(30)"
    )
    parent = (
        "import pathlib,subprocess,sys,time; "
        "subprocess.Popen([sys.executable,'-c',sys.argv[1]]); "
        "pid_file=pathlib.Path(sys.argv[2]); "
        "exec('while not pid_file.exists():\\n time.sleep(0.01)'); "
        "print('parent-output', flush=True); sys.exit(1)"
    )
    result = _run_in_subreaper_process(
        [sys.executable, "-c", parent, child, str(pid_file)],
        cwd=tmp_path, idle_window_seconds=5, output_dir=tmp_path,
    )

    child_pid = int(pid_file.read_text(encoding="ascii"))
    assert result["returncode"] == 1
    assert result["descendants_killed"] >= 1
    assert result["process_tree_evidence"]["outliving_descendants"] >= 1
    assert not Path(f"/proc/{child_pid}").exists()


def test_mutation_output_is_bounded_to_the_last_mebibyte(tmp_path):
    result = _run_in_subreaper_process(
        [sys.executable, "-c", "print('x' * ((1 << 20) + 100))"],
        cwd=tmp_path, idle_window_seconds=5, output_dir=tmp_path,
    )
    assert len(result["stdout"].encode("utf-8")) == \
        mutation_campaign._CANDIDATE_OUTPUT_TAIL_BYTES


def test_full_output_log_keeps_everything_the_bounded_tail_drops(tmp_path):
    """KI-87: the control's FAILURES section may sit before the last 1 MiB."""
    log = tmp_path / "full.log"
    result = _run_in_subreaper_process(
        [sys.executable, "-c",
         "print('FIRST-LINE'); print('x' * ((1 << 20) + 100)); print('LAST-LINE')"],
        cwd=tmp_path, idle_window_seconds=10, output_dir=tmp_path, full_log=log,
    )
    assert "FIRST-LINE" not in result["stdout"]  # the in-memory tail is bounded
    complete = log.read_text(encoding="utf-8")
    assert complete.startswith("FIRST-LINE\n") and complete.endswith("LAST-LINE\n")
    assert len(complete) > mutation_campaign._CANDIDATE_OUTPUT_TAIL_BYTES


def test_full_output_log_is_also_kept_when_the_command_is_idle_stopped(tmp_path):
    log = tmp_path / "full.log"
    result = _run_in_subreaper_process(
        [sys.executable, "-c", "print('before-hang', flush=True); import time; time.sleep(30)"],
        cwd=tmp_path, idle_window_seconds=2.0, output_dir=tmp_path, full_log=log,
    )
    assert result["idle_stopped"] is True
    assert log.read_text(encoding="utf-8") == "before-hang\n"


def test_stream_control_output_writes_the_complete_log_to_stderr(tmp_path, capfd):
    import tempfile
    with tempfile.TemporaryFile(mode="w+b") as log:
        log.write(b"complete control output\n")
        mutation_campaign._stream_control_output(log)
    err = capfd.readouterr().err
    assert "complete control output\n" in err
    assert "known-good mutation control" in err


@pytest.mark.parametrize(
    ("control_gap", "expected"),
    [(0, 420), (50, 420), (210, 420), (211, 422), (390, 600), (480, 600)],
)
def test_candidate_idle_window_scales_from_measured_control_output_gap(
    control_gap, expected,
):
    assert mutation_campaign.candidate_idle_window_seconds(control_gap) == expected


@pytest.mark.parametrize("control_gap", [0.0, 30.0, 150.0, 300.0, 301.0, 450.0, 480.0])
def test_candidate_window_stays_a_margin_above_every_known_silent_stretch(control_gap):
    longest = max(control_gap, mutation_campaign._SUITE_SILENT_TIMEOUT_SECONDS)
    window = mutation_campaign.candidate_idle_window_seconds(control_gap)

    assert window >= control_gap + mutation_campaign._CANDIDATE_IDLE_MARGIN_SECONDS
    assert window > longest
    assert window >= (
        mutation_campaign._SUITE_SILENT_TIMEOUT_SECONDS
        + mutation_campaign._CANDIDATE_IDLE_MARGIN_SECONDS
    )


@pytest.mark.parametrize("control_gap", [480.001, 500.0, 600.0, 780.0])
def test_control_gap_without_margin_under_the_cap_derives_no_candidate_window(control_gap):
    with pytest.raises(mutation_campaign.ControlGapTooWide, match="candidate silence cap"):
        mutation_campaign.candidate_idle_window_seconds(control_gap)


def test_no_tracked_test_declares_a_longer_silent_timeout_than_the_policy_assumes():
    declared = {
        (path.name, keyword.value.value)
        for path in (REPO_ROOT / "cmru" / "tests").rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "timeout"
        and isinstance(keyword.value, ast.Constant)
        and isinstance(keyword.value.value, (int, float))
    }

    assert max(value for _name, value in declared) == \
        mutation_campaign._SUITE_SILENT_TIMEOUT_SECONDS


def test_resumed_kill_with_an_earlier_window_merges_with_the_new_control(tmp_path):
    documents = [_shard_evidence_document(index, 3) for index in range(3)]
    # Shard 0 was resumed: its control measured a wider gap than the control that
    # judged its first, reused kill (which keeps the 420s window).
    resumed = documents[0]
    window = mutation_campaign.candidate_idle_window_seconds(250.0)
    cap = mutation_campaign._pressure_credit_cap(window)
    resumed["baseline_silence_evidence"]["longest_output_gap_upper_bound_seconds"] = 250.0
    resumed["candidate_silence_bounds"] = {
        "idle_window_seconds": window,
        "pressure_credit_cap_seconds": cap,
        "max_effective_idle_seconds": window + cap,
    }
    first, second = resumed["candidate_indices"][:2]
    resumed["results"][second]["silence_evidence"] = _silence_evidence(
        idle_window=window, pressure_cap=cap,
    )
    assert resumed["results"][first]["silence_evidence"]["idle_window_seconds"] != window
    paths = [
        _write_shard_document(tmp_path / f"shard-{index}.json", document)
        for index, document in enumerate(documents)
    ]

    merged = mutation_campaign.merge_shard_evidence(
        shard_count=3, evidence_paths=paths, output_path=tmp_path / "merged.json",
    )

    assert merged["status"] == "passed"


def test_merge_refuses_an_unjudged_candidate_with_foreign_silence_bounds(tmp_path):
    documents = [_shard_evidence_document(index, 3, timeout_candidate=0) for index in range(3)]
    documents[0]["results"][0]["silence_evidence"] = _silence_evidence(
        idle_window=500.0, pressure_cap=280.0,
    )
    paths = [
        _write_shard_document(tmp_path / f"shard-{index}.json", document)
        for index, document in enumerate(documents)
    ]

    with pytest.raises(ValueError, match="does not match the shard's candidate bounds"):
        mutation_campaign.merge_shard_evidence(
            shard_count=3, evidence_paths=paths, output_path=tmp_path / "merged.json",
        )


@pytest.mark.parametrize(("idle_window", "pressure_cap"), [(420, 360), (500, 200), (601, 179)])
def test_candidate_evidence_with_bounds_the_policy_cannot_derive_is_refused(
    idle_window, pressure_cap,
):
    evidence = _silence_evidence(idle_window=idle_window, pressure_cap=pressure_cap)

    def validate():
        return mutation_campaign._validate_silence_evidence(
            evidence, source="candidate", allow_control_window=False,
        )

    if (idle_window, pressure_cap) == (420, 360):
        assert validate() is evidence
    else:
        with pytest.raises(ValueError, match="not ones the policy derives"):
            validate()


@pytest.mark.parametrize(("idle_window", "pressure_cap"), [(420, 360), (600, 180)])
def test_pressure_credit_is_capped_inside_the_r2_stall_window(idle_window, pressure_cap):
    credit = mutation_campaign._pressure_credit_cap(idle_window)

    assert credit == pressure_cap
    assert idle_window + credit == mutation_campaign._MAX_EFFECTIVE_IDLE_SECONDS
    assert credit <= mutation_campaign._MAX_PRESSURE_CREDIT_SECONDS
    assert (
        idle_window + credit + mutation_campaign._MUTATION_PROGRESS_INTERVAL_SECONDS
        + mutation_campaign._CANDIDATE_CLEANUP_SECONDS
        < mutation_campaign._R2_STALL_TIMEOUT_SECONDS
    )


def test_memory_pressure_credit_matches_rg320_threshold_and_cap():
    pressure = [6.0]
    watch = mutation_campaign._OutputGrowthWatch(
        idle_window_seconds=4.0,
        pressure_credit_cap_seconds=2.0,
        started_at=0.0,
        initial_size=0,
        clock=lambda: 0.0,
        pressure_reader=lambda: pressure[0],
    )

    assert watch.idle_age(1.0) == 1.0
    assert watch.idle_age(3.0) == 1.0
    assert watch.expired(6.0) is True
    assert watch.evidence(now=6.0, size=0)["pressure_credit_seconds"] == 2.0

    no_pause = mutation_campaign._OutputGrowthWatch(
        idle_window_seconds=4.0,
        pressure_credit_cap_seconds=2.0,
        started_at=0.0,
        initial_size=0,
        clock=lambda: 0.0,
        pressure_reader=lambda: 5.0,
    )
    assert no_pause.expired(4.0) is True
    assert no_pause.evidence(now=4.0, size=0)["pressure_credit_seconds"] == 0.0


def test_candidate_idle_timeout_is_a_distinct_non_kill_outcome():
    result = mutation_campaign._candidate_result(
        _job(), returncode=None, elapsed_seconds=120, idle_stopped=True,
        process_tree_evidence=_process_tree_evidence(leader_status="timeout-killed"),
    )
    assert result.outcome == "timeout"
    assert result.termination == "no-output"
    assert result.exit_code == 124


@pytest.mark.parametrize("schema_version", [1, 2, 3, 4, 5, 6, 7])
def test_legacy_resume_evidence_without_idle_bound_schema_is_refused(
        tmp_path, schema_version):
    evidence = tmp_path / "mutation.json"
    evidence.write_text(json.dumps({"schema_version": schema_version}), encoding="utf-8")
    with pytest.raises(
        ValueError,
        match=f"unsupported schema version; expected 8, got {schema_version}.*{evidence}",
    ):
        mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=tmp_path,
            resume=True,
            base="base",
            head="head",
            project_prefix=Path("cmru"),
            assay_source_commit="assay",
            assay_source_root=tmp_path,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        )


def test_resource_limit_event_overrides_a_test_failure_kill():
    evidence = SimpleNamespace(
        limit_hit=True,
        to_dict=lambda: _limited_resource_evidence(),
    )
    result = mutation_campaign._candidate_result(
        _job(), returncode=1, elapsed_seconds=2, idle_stopped=False,
        resource_limit_evidence=evidence,
        process_tree_evidence=_process_tree_evidence(),
    )
    assert result.outcome == "crashed"
    assert result.termination == "resource-limit"
    assert result.resource_limit_evidence == _limited_resource_evidence()


def test_descendant_leak_is_crashed_and_cannot_count_as_a_kill():
    result = mutation_campaign._candidate_result(
        _job(), returncode=1, elapsed_seconds=2, idle_stopped=False,
        descendants_killed=1,
        process_tree_evidence=_process_tree_evidence(
            outliving_descendants=1, descendants_signalled=1
        ),
    )
    assert result.outcome == "crashed"
    assert result.termination == "descendant-leak"


def test_resume_reuses_killed_candidates_and_retries_other_outcomes(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    jobs = [_job(line=7), _job(line=8), _job(line=9)]
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": head,
        "head": head,
        "project_prefix": "cmru",
        "assay_source_commit": head,
        "max_mutants": 10,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": 3,
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [
            {
                "path": jobs[0].path,
                "line": jobs[0].site.lineno,
                "operator": jobs[0].site.operator,
                "description": jobs[0].site.description,
                "exit_code": 1,
                "outcome": "killed",
                "resource_limit_evidence": _zero_resource_evidence(),
            },
            {
                "path": jobs[1].path,
                "line": jobs[1].site.lineno,
                "operator": jobs[1].site.operator,
                "description": jobs[1].site.description,
                "outcome": "crashed",
            },
            {
                "path": jobs[2].path,
                "line": jobs[2].site.lineno,
                "operator": jobs[2].site.operator,
                "description": jobs[2].site.description,
                "exit_code": 124,
                "outcome": "timeout",
                "termination": "no-output",
            },
        ],
    }
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    missing_manifest = dict(previous)
    missing_manifest.pop("test_manifest")
    evidence.write_text(
        json.dumps(_with_process_tree_contract(missing_manifest)), encoding="utf-8",
    )

    def resume_results():
        return mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=head,
            head=head,
            project_prefix=Path("cmru"),
            assay_source_commit=head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=jobs,
            max_mutants=10,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        )

    # An incomplete campaign fingerprint cannot make an old outcome reusable.
    assert resume_results() == [None, None, None]

    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    resumed = resume_results()
    assert resumed[0] == previous["results"][0]
    assert resumed[1] is None
    assert resumed[2] is None  # timeout outcomes are retried, never reused.

    # A candidate that was not killed must carry the file's own bounds.
    document = json.loads(evidence.read_text(encoding="utf-8"))
    document["results"][2]["silence_evidence"]["idle_window_seconds"] += 1
    document["results"][2]["silence_evidence"]["pressure_credit_cap_seconds"] -= 1
    evidence.write_text(json.dumps(document), encoding="utf-8")
    assert resume_results() == [previous["results"][0], None, None]
    # A kill reused from an earlier run keeps that run's window.
    document = json.loads(evidence.read_text(encoding="utf-8"))
    document["results"][2]["silence_evidence"]["idle_window_seconds"] -= 1
    document["results"][2]["silence_evidence"]["pressure_credit_cap_seconds"] += 1
    document["results"][0]["silence_evidence"]["idle_window_seconds"] += 1
    document["results"][0]["silence_evidence"]["pressure_credit_cap_seconds"] -= 1
    evidence.write_text(json.dumps(document), encoding="utf-8")
    assert resume_results()[0] == document["results"][0]
    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=head,
            head=head,
            project_prefix=Path("cmru"),
            assay_source_commit=head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=jobs,
            max_mutants=11,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None, None, None]


def test_resume_reruns_changed_source(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    source = project / "src" / "cmru" / "thing.py"
    source.write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    previous_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    source.write_text("value = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "cmru/src"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "source change"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    # Raw Git would now see the replaced old commit as the new HEAD and reuse
    # results for a source tree whose Assay-discovered candidate set changed.
    subprocess.run(["git", "-C", str(repo), "replace", previous_head, head], check=True)
    raw_diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "--quiet", previous_head, head, "--", "cmru/src"],
        check=False,
    )
    assert raw_diff.returncode == 0
    job = _job()
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(_with_process_tree_contract({
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": previous_head,
        "head": previous_head,
        "project_prefix": "cmru",
        "assay_source_commit": previous_head,
        "max_mutants": 1,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": 1,
        "results": [{
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
            "outcome": "killed",
            "resource_limit_evidence": _zero_resource_evidence(),
        }],
    })), encoding="utf-8")

    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=previous_head,
            head=head,
            project_prefix=Path("cmru"),
            assay_source_commit=head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]


def test_resume_reruns_changed_shared_library_in_the_executed_fixture(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    dependency = repo / "libraries" / "worktree" / "src" / "worktree" / "__init__.py"
    dependency.parent.mkdir(parents=True)
    dependency.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay", "libraries/worktree"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    job = _job()
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": base,
        "head": base,
        "project_prefix": "cmru",
        "assay_source_commit": base,
        "max_mutants": 1,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": 1,
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [{
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
            "exit_code": 1,
            "outcome": "killed",
            "resource_limit_evidence": _zero_resource_evidence(),
        }],
    }
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    dependency.write_text("value = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "libraries/worktree"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "change copied library"],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()

    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=base,
            head=head,
            project_prefix=Path("cmru"),
            assay_source_commit=head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]


def test_resume_reruns_added_or_changed_test_files(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    assay = _make_assay_source(repo)
    (project / "src" / "cmru").mkdir(parents=True)
    tests = project / "tests"
    tests.mkdir()
    source = project / "src" / "cmru" / "thing.py"
    source.write_text("value = 1\n", encoding="utf-8")
    test_file = tests / "test_thing.py"
    test_file.write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    previous_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    job = _job()
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": previous_head,
        "head": previous_head,
        "project_prefix": "cmru",
        "assay_source_commit": previous_head,
        "max_mutants": 1,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": 1,
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [{
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
            "exit_code": 1,
            "outcome": "killed",
            "resource_limit_evidence": _zero_resource_evidence(),
        }],
    }
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    (tests / "test_more_contracts.py").write_text(
        "def test_more(): assert True\n", encoding="utf-8"
    )
    subprocess.run(["git", "-C", str(repo), "add", "cmru/tests"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "add tests"],
        check=True,
    )
    additive_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()

    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=previous_head,
            head=additive_head,
            project_prefix=Path("cmru"),
            assay_source_commit=additive_head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]

    test_file.write_text("def test_ok(): assert False\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "cmru/tests"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "rewrite existing test"],
        check=True,
    )
    changed_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=previous_head,
            head=changed_head,
            project_prefix=Path("cmru"),
            assay_source_commit=changed_head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]


def test_resume_accepts_monorepo_commits_with_unchanged_assay_source(tmp_path):
    repo = tmp_path / "repo"
    project = repo / "cmru"
    (project / "src" / "cmru").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "cmru" / "thing.py").write_text("value = 1\n", encoding="utf-8")
    (project / "tests" / "test_thing.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    assay = repo / "assay"
    (assay / "src" / "assay").mkdir(parents=True)
    (assay / "src" / "assay" / "__init__.py").write_text("__version__ = '1'\n", encoding="utf-8")
    (assay / "analysis" / "src" / "assay_analysis").mkdir(parents=True)
    (assay / "analysis" / "src" / "assay_analysis" / "__init__.py").write_text(
        "VALUE = 1\n", encoding="utf-8",
    )
    (assay / "pyproject.toml").write_text(
        "[build-system]\nbuild-backend = 'setuptools.build_meta'\n\n"
        "[project]\nname = 'assay'\n"
        "[tool.setuptools.packages.find]\nwhere = ['src', 'analysis/src']\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "cmru", "assay"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"],
        check=True,
    )
    previous_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    job = _job()
    previous = {
        "schema_version": 3,
        "candidate_isolation": "subreaper/1",
        "base": previous_head,
        "head": previous_head,
        "project_prefix": "cmru",
        "assay_source_commit": previous_head,
        "max_mutants": 1,
        "operators": list(mutation_campaign.OPERATORS),
        "test_argv": ["pytest", "tests"],
        "candidate_count": 1,
        "test_manifest": mutation_campaign._test_manifest(repo, Path("cmru")),
        "results": [{
            "path": job.path,
            "line": job.site.lineno,
            "operator": job.site.operator,
            "description": job.site.description,
            "exit_code": 1,
            "outcome": "killed",
            "resource_limit_evidence": _zero_resource_evidence(),
        }],
    }
    evidence = project / ".assay" / "mutation-cmru.json"
    evidence.parent.mkdir()
    evidence.write_text(json.dumps(_with_process_tree_contract(previous)), encoding="utf-8")

    (repo / "other").mkdir()
    (repo / "other" / "note.md").write_text("documentation only\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "other"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "add docs"],
        check=True,
    )
    additive_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()

    resumed = mutation_campaign._resume_results(
        evidence_path=evidence,
        repo_root=repo,
        resume=True,
        base=previous_head,
        head=additive_head,
        project_prefix=Path("cmru"),
        assay_source_commit=additive_head,
        assay_source_root=assay,
        assay_git=assay_git,
        test_argv=["pytest", "tests"],
        jobs=[job],
        max_mutants=1,
        silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
    )
    assert resumed == [previous["results"][0]]

    (assay / "analysis" / "src" / "assay_analysis" / "new_module.py").write_text(
        "VALUE = 2\n", encoding="utf-8",
    )
    with pytest.raises(ValueError, match="requires a clean Assay source tree"):
        mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=previous_head,
            head=additive_head,
            project_prefix=Path("cmru"),
            assay_source_commit=additive_head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        )
    (assay / "analysis" / "src" / "assay_analysis" / "new_module.py").unlink()
    (assay / "analysis" / "src" / "assay_analysis" / "__init__.py").write_text(
        "VALUE = 2\n", encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "assay/analysis/src"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "change assay"],
        check=True,
    )
    changed_assay_head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, text=True,
        stdout=subprocess.PIPE,
    ).stdout.strip()
    assert mutation_campaign._resume_results(
            evidence_path=evidence,
            repo_root=repo,
            resume=True,
            base=previous_head,
            head=changed_assay_head,
            project_prefix=Path("cmru"),
            assay_source_commit=changed_assay_head,
            assay_source_root=assay,
            assay_git=assay_git,
            test_argv=["pytest", "tests"],
            jobs=[job],
            max_mutants=1,
            silence_policy=mutation_campaign._IDLE_BOUND_POLICY,
        ) == [None]


def _judged_base_repo(root: Path) -> tuple[Path, str, str, str]:
    """A repository whose HEAD is a merge, with the selected tag on neither parent tip.

    ``tag`` is the base the lane would pass. The first parent adds a CMRU
    source change after the tag, and the merged-in branch adds another, so an
    undeligated (first-parent) resolution would judge only the merge's own
    payload while a delegated one judges both. Returns (project, tag_commit,
    first_parent, merge_head).
    """
    repo = root / "repo"
    project = repo / "cmru"
    source = project / "src" / "cmru" / "module.py"
    source.parent.mkdir(parents=True)
    source.write_text("first\n", encoding="utf-8")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=Test",
             "-c", "user.email=test@example.invalid", *args],
            check=True, text=True, stdout=subprocess.PIPE,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    git("add", "cmru")
    git("commit", "-qm", "tagged base")
    tag_commit = git("rev-parse", "HEAD")
    git("tag", "cmru-v1.0.0")
    source.write_text("second\n", encoding="utf-8")
    git("commit", "-qam", "first-parent source change")
    first_parent = git("rev-parse", "HEAD")
    git("checkout", "-q", "-B", "incoming", tag_commit)
    (project / "src" / "cmru" / "other.py").write_text("incoming\n", encoding="utf-8")
    git("add", "cmru/src/cmru/other.py")
    git("commit", "-qm", "second-parent source change")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "--no-edit", "incoming")
    return project, tag_commit, first_parent, git("rev-parse", "HEAD")


def test_campaign_judges_a_merge_head_against_the_selected_tag_not_the_first_parent(tmp_path):
    """KI-211: the campaign's own base resolution, at the boundary it uses."""
    from assay import diff as assay_diff

    project, tag_commit, first_parent, merge_head = _judged_base_repo(tmp_path)
    repo_root = project.parent

    # Assay's undelegated answer for this shape, and the one the campaign must use.
    assert assay_git.resolve_base(repo_root, tag_commit) == first_parent
    judged = mutation_campaign._judged_base(repo_root, tag_commit, assay_git)
    assert judged == tag_commit

    # The judged diff is tag..HEAD: both parents' source changes.
    diff_text = assay_git.run(repo_root, "diff", "--unified=0", judged, merge_head)
    added = sorted(assay_diff.parse_added_lines(diff_text).by_file)
    assert "cmru/src/cmru/module.py" in added
    assert "cmru/src/cmru/other.py" in added
    # An undelegated (first-parent) comparison would MISS the first parent's own
    # source change after the tag -- the narrowing this fix removes.
    merge_payload = assay_git.run(repo_root, "diff", "--unified=0", first_parent, merge_head)
    assert sorted(assay_diff.parse_added_lines(merge_payload).by_file) == [
        "cmru/src/cmru/other.py",
    ]
