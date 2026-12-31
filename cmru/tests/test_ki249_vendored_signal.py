"""KI-249: a moved vendored provider is a release signal.

Witnesses the four close-when conditions: declaration, plan-time INCLUDE with the
old -> new + baseline tag line, silence while the recorded version matches, and the
wp-aio/ciu 7.29.0 -> 7.30.0 fixture. No network escapes: every request is served by a
fake ``tool_deps.urlopen`` or a mocked tool_deps seam.
"""
from __future__ import annotations

import io
import json
import tarfile
import urllib.error
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from cmru import bundle, cli, handlers, release, tool_deps, version
from cmru.config import VendoredProvider, load_forge_config
from cmru.version import (
    _manifest_from_bundle,
    _recorded_vendored_version,
    _select_bundle_asset,
    _vendored_provider_moves,
    _wheel_distribution_and_version,
    detect_changed_projects,
)


# ---------------------------------------------------------------------------
# Shared fixtures / helpers
# ---------------------------------------------------------------------------

VALID_SHA = "6224f784f96f5ad9d10264a69dd69594639959c5eda847dcede822a7adc515bf"

MINIMAL_GITHUB = """schema_version = 1

[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"

[targets]
host = "github"
registry = []

[runtime]
kind = "none"
"""


def _project_toml(extra_project: str = "", *, installer: bool = False) -> str:
    installer_block = (
        '[project.installer]\n'
        'install_dir_system = "/opt/demo"\n'
        'install_dir_user = "alpha-data"\n'
        'asset_suffix = ".tar.xz"\n'
        'manifest_name = "manifest.json"\n'
        if installer
        else ""
    )
    return (
        MINIMAL_GITHUB
        + """
[project]
id = "naf"
description = "test product"
template_revision = 4
prefix    = "naf-v"
artifacts = ["bundle"]
"""
        + installer_block
        + extra_project
        + """
[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"

[steps.run-tests]
quiet = true
commands = [{ label = "test", argv = ["true"], cwd = "." }]

[steps.build]
quiet = true
commands = [{ label = "build", argv = ["true"], cwd = "." }]

[steps.push]
quiet = true
commands = [{ label = "push", argv = ["true"], cwd = "." }]
"""
    )


def _write_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "cmru.toml"
    path.write_text(body)
    return path


def _vendored_toml(project: str = "ciu", distribution: str = "ciu") -> str:
    return (
        "[[project.vendored]]\n"
        f'project = "{project}"\n'
        f'distribution = "{distribution}"\n'
    )


def _declaration(project: str = "ciu", distribution: str = "ciu") -> VendoredProvider:
    return VendoredProvider(project=project, distribution=distribution)


def _bundle_tar(
    manifest: object | bytes,
    *,
    top: str = "bundle",
    manifest_name: str = "manifest.json",
    extra: tuple[tuple[str, bytes], ...] = (),
) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as archive:
        directory = tarfile.TarInfo(f"{top}/")
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
        if manifest is not None:
            data = manifest if isinstance(manifest, bytes) else json.dumps(manifest).encode()
            info = tarfile.TarInfo(f"{top}/{manifest_name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        for name, content in extra:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def _manifest_for(vendored: dict | None = None) -> dict:
    manifest = {
        "schema_version": 1,
        "project": "wp-aio",
        "tag": "wp-aio-v0.1.0",
        "files": {"app.py": {"sha256": "0" * 64, "size": 1, "mode": 420}},
    }
    if vendored is not None:
        manifest["vendored"] = vendored
    return manifest


class _Response:
    def __init__(self, status: int = 200, body: bytes = b"{}"):
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self) -> bytes:
        return self._body


def _http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", status, "err", {}, io.BytesIO(b""))


def _project(**overrides) -> SimpleNamespace:
    fields = dict(
        prefix="wp-aio-v",
        cwd="wp-aio",
        paths=["wp-aio"],
        version=SimpleNamespace(bump="patch"),
        vendored=(_declaration(),),
        github_owner="o",
        github_repo="r",
        asset_suffix=".tar.xz",
        manifest_name="manifest.json",
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _provider(prefix: str | None = "ciu-v") -> SimpleNamespace:
    return SimpleNamespace(prefix=prefix, cwd="ciu", paths=["ciu"])


def _network(
    monkeypatch,
    *,
    provider_releases: object | list | None = None,
    tag_release: object | dict | None = None,
    bundle_bytes: bytes = b"",
    asset_status: int = 200,
    tag_status: int = 200,
) -> list[tuple[str, int]]:
    """Route tool_deps.urlopen by URL; records (url, timeout)."""
    calls: list[tuple[str, int]] = []
    releases = provider_releases if provider_releases is not None else [
        {"tag_name": "ciu-v7.29.0", "draft": False, "prerelease": False},
        {"tag_name": "ciu-v7.30.0", "draft": False, "prerelease": False},
    ]
    release = tag_release if tag_release is not None else {
        "assets": [
            {"name": "other-v1.tar.xz", "browser_download_url": "http://x/other"},
            {
                "name": "wp-aio-v0.1.0.tar.xz",
                "browser_download_url": "http://x/bundle.tar.xz",
            },
            {
                "name": "wp-aio-v0.1.0.tar.xz.sha256",
                "browser_download_url": "http://x/sidecar",
            },
        ],
    }

    def fake_urlopen(req, timeout):
        url = req.full_url
        calls.append((url, timeout))
        if url.startswith("https://api.github.com/repos/o/r/releases?"):
            body = releases if isinstance(releases, bytes) else json.dumps(releases).encode()
            return _Response(200, body)
        if url.startswith("https://api.github.com/repos/o/r/releases/tags/"):
            if tag_status != 200:
                raise _http_error(tag_status)
            body = release if isinstance(release, bytes) else json.dumps(release).encode()
            return _Response(200, body)
        if url == "http://x/bundle.tar.xz":
            if asset_status != 200:
                return _Response(asset_status, b"")
            return _Response(200, bundle_bytes)
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(tool_deps, "urlopen", fake_urlopen)
    return calls


def _detect(monkeypatch, project, *, provider=None, check_tag_at_head=False, known=None, relationship="behind"):
    monkeypatch.setattr(version, "_latest_tag_for_prefix", lambda *_a, **_k: "wp-aio-v0.1.0")
    monkeypatch.setattr(version, "_git_log", lambda *_a, **_k: [])
    monkeypatch.setattr(version, "_git", lambda *_a, **_k: "a" * 40)
    monkeypatch.setattr(version, "_tag_head_relationship", lambda *_a, **_k: relationship)
    known_projects = known if known is not None else {"wp-aio": project, "ciu": provider or _provider()}
    return detect_changed_projects(
        Path("."), {"wp-aio": project},
        check_tag_at_head=check_tag_at_head, known_projects=known_projects,
    )


# ---------------------------------------------------------------------------
# Declaration parsing: [[project.vendored]]
# ---------------------------------------------------------------------------

def test_vendored_declaration_parses_and_trims_distribution(tmp_path):
    cfg = _write_config(
        tmp_path,
        _project_toml("[[project.vendored]]\nproject = \"ciu\"\ndistribution = \"  CIU_wheel  \"\n"),
    )
    project = load_forge_config(cfg).projects["naf"]
    assert project.vendored == [
        VendoredProvider(project="ciu", distribution="CIU_wheel"),
    ]


def test_vendored_multiple_distinct_declarations_and_empty_array(tmp_path):
    cfg = _write_config(
        tmp_path,
        _project_toml(_vendored_toml("ciu", "ciu") + _vendored_toml("assay", "assay-py")),
    )
    assert [d.project for d in load_forge_config(cfg).projects["naf"].vendored] == ["ciu", "assay"]
    cfg.write_text(_project_toml("vendored = []\n"))
    assert load_forge_config(cfg).projects["naf"].vendored == []
    cfg.write_text(_project_toml())
    assert load_forge_config(cfg).projects["naf"].vendored == []


@pytest.mark.parametrize("declaration, message", [
    ("vendored = 1\n", "must be an array of tables"),
    ("vendored = [1]\n", "must be a table"),
    ("[[project.vendored]]\nproject = \"ciu\"\ndistribution = \"ciu\"\nbogus = 1\n", "unknown keys"),
    ("[[project.vendored]]\ndistribution = \"ciu\"\n", "project is required"),
    ("[[project.vendored]]\nproject = \"ciu\"\n", "distribution is required"),
    ("[[project.vendored]]\nproject = 1\ndistribution = \"ciu\"\n", "lowercase project identifier"),
    ("[[project.vendored]]\nproject = \"Ciu\"\ndistribution = \"ciu\"\n", "lowercase project identifier"),
    ("[[project.vendored]]\nproject = \"naf\"\ndistribution = \"ciu\"\n", "may not declare a vendored provider on itself"),
    ("[[project.vendored]]\nproject = \"ciu\"\ndistribution = 1\n", "non-empty single-line string"),
    ("[[project.vendored]]\nproject = \"ciu\"\ndistribution = \"   \"\n", "non-empty single-line string"),
    ("[[project.vendored]]\nproject = \"ciu\"\ndistribution = \"\"\n", "non-empty single-line string"),
    ("[[project.vendored]]\nproject = \"ciu\"\ndistribution = \"a\\nb\"\n", "non-empty single-line string"),
    (_vendored_toml("ciu", "ciu") + _vendored_toml("ciu", "other"), "duplicate declaration"),
])
def test_vendored_declaration_errors(tmp_path, capsys, declaration, message):
    cfg = _write_config(tmp_path, _project_toml(declaration))
    with pytest.raises(SystemExit) as raised:
        load_forge_config(cfg)
    assert raised.value.code == 2
    assert message in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Build-time record: staged wheels -> manifest["vendored"]
# ---------------------------------------------------------------------------

def test_build_time_vendored_versions_normalise_names_and_skip_odd_wheels(tmp_path):
    root = tmp_path / "bundle"
    wheels = root / "wheels"
    wheels.mkdir(parents=True)
    for name in (
        "not-a-wheel.whl",
        "-1.0.whl",
        "ciu-.whl",
        "Ciu_Wheel-7.29.0-py3-none-any.whl",
        "other-9.9.9-py3-none-any.whl",
    ):
        (wheels / name).write_bytes(b"x")
    (root / "README.md").write_text("readme\n")
    versions = bundle._bundled_vendored_versions(
        root, (_declaration("ciu", "CIU-wHeel"),),
    )
    assert versions == {"ciu": "7.29.0"}


def test_build_time_vendored_versions_refuse_missing_and_ambiguous(tmp_path):
    root = tmp_path / "bundle"
    wheels = root / "wheels"
    wheels.mkdir(parents=True)
    with pytest.raises(ValueError, match="no wheel for declared vendored distribution"):
        bundle._bundled_vendored_versions(root, (_declaration(),))
    (wheels / "ciu-7.29.0-py3-none-any.whl").write_bytes(b"x")
    (wheels / "ciu-7.30.0-py3-none-any.whl").write_bytes(b"y")
    with pytest.raises(ValueError, match="multiple versions.*7.29.0, 7.30.0"):
        bundle._bundled_vendored_versions(root, (_declaration(),))


def test_build_bundle_manifest_vendored_map_only_when_non_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    (tmp_path / "app.py").write_text("print('x')\n")
    from cmru.manifest import build_bundle_manifest

    assert "vendored" not in build_bundle_manifest(
        project="wp-aio", tag="wp-aio-v0.1.0", bundle_root=tmp_path,
    )
    manifest = build_bundle_manifest(
        project="wp-aio", tag="wp-aio-v0.1.0", bundle_root=tmp_path,
        vendored={"ciu": "7.29.0", "assay": "2.0.0"},
    )
    assert manifest["vendored"] == {"assay": "2.0.0", "ciu": "7.29.0"}


def test_write_bundle_manifest_records_vendored_and_omits_when_undeclared(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("print('x')\n")
    (tmp_path / "bundle.toml").write_text(
        'project_root = "."\n'
        'dist_dir = "dist"\n'
        'bundle_dir = "app"\n'
        '[wheel]\nenabled = false\n'
        '[archive]\nname_template = "demo-v{version}.tar.xz"\nversion_env = "VERSION"\n'
        'format = "xztar"\n'
        '[copy]\nfiles = []\ndirs = ["src"]\n'
        '[stage]\nargv = ["seed"]\n'
        '[manifest]\nname = "manifest.json"\n'
    )
    config = bundle.parse_config(tmp_path / "bundle.toml")
    config.bundle_dir.mkdir(parents=True)
    (config.bundle_dir / "wheels").mkdir()
    (config.bundle_dir / "wheels" / "ciu-7.29.0-py3-none-any.whl").write_bytes(b"x")
    path = bundle.write_bundle_manifest(
        config, project="wp-aio", tag="wp-aio-v0.1.0",
        vendored=(_declaration(),),
    )
    assert json.loads(path.read_text())["vendored"] == {"ciu": "7.29.0"}

    config.bundle_dir.mkdir(parents=True, exist_ok=True)
    (config.bundle_dir / "app.py").write_text("x\n")
    path = bundle.write_bundle_manifest(config, project="wp-aio", tag="wp-aio-v0.1.0")
    assert "vendored" not in json.loads(path.read_text())


def test_run_bundle_threads_vendored_into_archive_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    monkeypatch.setenv("VERSION", "1.2.3")
    (tmp_path / "app.py").write_text("x\n")
    (tmp_path / "bundle.toml").write_text(
        'project_root = "."\n'
        'dist_dir = "dist"\n'
        'bundle_dir = "bundle"\n'
        'client_dir = "client"\n'
        '[wheel]\nenabled = false\n'
        '[archive]\nname_template = "demo-v{version}.tar.xz"\nversion_env = "VERSION"\n'
        'format = "xztar"\n'
        '[copy]\nfiles = ["app.py"]\ndirs = []\n'
        '[manifest]\nname = "manifest.json"\n'
        '[stage]\nargv = ["seed"]\n'
    )
    config = bundle.parse_config(tmp_path / "bundle.toml")

    def runner(_argv, cwd):
        wheels = Path(cwd) / "wheels"
        wheels.mkdir()
        (wheels / "ciu-7.29.0-py3-none-any.whl").write_bytes(b"x")

    archive = bundle.run_bundle(
        tmp_path / "bundle.toml", manifest_project="wp-aio", manifest_tag="wp-aio-v0.1.0",
        vendored=(_declaration(),), runner=runner,
    )
    with tarfile.open(archive) as tf:
        manifest = json.loads(tf.extractfile("bundle/manifest.json").read())
    assert manifest["vendored"] == {"ciu": "7.29.0"}


def test_bundle_build_handler_records_vendored_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    monkeypatch.setenv("VERSION", "0.1.0")
    (tmp_path / "app.py").write_text("x\n")
    cmru_toml = tmp_path / "cmru.toml"
    cmru_toml.write_text(
        MINIMAL_GITHUB
        + """
[project]
id = "wp-aio"
description = "bundle consumer"
template_revision = 4
prefix = "wp-aio-v"
artifacts = ["bundle"]

[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"

[[project.vendored]]
project = "ciu"
distribution = "ciu"

[steps.run-tests]
quiet = true
commands = [{ label = "test", argv = ["true"], cwd = "." }]

[steps.build]
quiet = true
commands = [{ label = "build", argv = ["true"], cwd = "." }]

[steps.push]
quiet = true
commands = [{ label = "push", argv = ["true"], cwd = "." }]
"""
    )
    bundle_toml = tmp_path / "bundle.toml"
    stage = (
        "import pathlib; pathlib.Path('wheels').mkdir(); "
        "pathlib.Path('wheels/ciu-7.29.0-py3-none-any.whl').write_bytes(b'x')"
    )
    bundle_toml.write_text(
        'project_root = "."\n'
        'dist_dir = "dist"\n'
        'bundle_dir = "bundle"\n'
        'client_dir = "client"\n'
        '[wheel]\nenabled = false\n'
        '[archive]\nname_template = "wp-aio-v{version}.tar.xz"\nversion_env = "VERSION"\n'
        'format = "xztar"\n'
        '[copy]\nfiles = ["app.py"]\ndirs = []\n'
        '[manifest]\nname = "manifest.json"\n'
        '[stage]\nargv = ["python3", "-c", ' + json.dumps(stage) + ']\n'
    )
    args = SimpleNamespace(
        bundle_config=str(bundle_toml), cmru_config=str(cmru_toml),
        name="wp-aio", variant="all",
    )
    handlers.cmd_bundle_build(args)
    archive = tmp_path / "dist" / "wp-aio-v0.1.0.tar.xz"
    with tarfile.open(archive) as tf:
        manifest = json.loads(tf.extractfile("bundle/manifest.json").read())
    assert manifest["vendored"] == {"ciu": "7.29.0"}


# ---------------------------------------------------------------------------
# Plan-time probe: helpers
# ---------------------------------------------------------------------------

def test_wheel_filename_parse_branches():
    assert _wheel_distribution_and_version("README.md") is None
    assert _wheel_distribution_and_version("notawheel.whl") is None
    assert _wheel_distribution_and_version("-1.0-py3.whl") is None
    assert _wheel_distribution_and_version("ciu--py3.whl") is None
    assert _wheel_distribution_and_version("Ciu_Wheel-7.29.0-py3.whl") == (
        "Ciu_Wheel", "7.29.0",
    )


def test_recorded_vendored_version_all_branches():
    declaration = _declaration()
    assert _recorded_vendored_version([], declaration) is None
    # vendored map present: malformed/non-string/empty all fold to None.
    assert _recorded_vendored_version({"vendored": []}, declaration) is None
    assert _recorded_vendored_version({"vendored": {"ciu": 7}}, declaration) is None
    assert _recorded_vendored_version({"vendored": {"ciu": "  "}}, declaration) is None
    assert _recorded_vendored_version({"vendored": {"ciu": " 7.29.0 "}}, declaration) == "7.29.0"
    # vendored map present but missing this provider is not an older manifest fallback.
    assert _recorded_vendored_version(
        {"vendored": {"other": "1.0"}, "files": {"wheels/ciu-7.29.0-py3.whl": {}}},
        declaration,
    ) is None
    # Older manifest (no vendored key): files map fallback.
    assert _recorded_vendored_version({"files": []}, declaration) is None
    assert _recorded_vendored_version({}, declaration) is None
    manifest = {
        "files": {
            1: {"sha256": "0" * 64},
            "README.md": {"sha256": "0" * 64},
            "wheels/Ciu_Wheel-7.29.0-py3-none-any.whl": {"sha256": "0" * 64},
            "wheels/other-1.0.0-py3-none-any.whl": {"sha256": "0" * 64},
        },
    }
    assert _recorded_vendored_version(
        manifest, _declaration("ciu", "ciu-Wheel"),
    ) == "7.29.0"
    ambiguous = {
        "files": {
            "wheels/ciu-7.29.0-py3.whl": {},
            "wheels/ciu-7.30.0-py3.whl": {},
        },
    }
    assert _recorded_vendored_version(ambiguous, declaration) is None


def test_manifest_from_bundle_branches():
    manifest = _manifest_for({"ciu": "7.29.0"})
    assert _manifest_from_bundle(_bundle_tar(manifest), "manifest.json") == manifest
    assert _manifest_from_bundle(_bundle_tar(None), "manifest.json") is None
    # member paths with wrong depth or wrong manifest name are ignored.
    assert _manifest_from_bundle(
        _bundle_tar(
            None,
            extra=(("bundle/sub/manifest.json", b"{}"), ("manifest.json", b"{}")),
        ),
        "manifest.json",
    ) is None
    assert _manifest_from_bundle(_bundle_tar(manifest, manifest_name="other.json"), "manifest.json") is None
    # non-object JSON returns None.
    assert _manifest_from_bundle(_bundle_tar([]), "manifest.json") is None


def test_select_bundle_asset_branches():
    assert _select_bundle_asset([], "tag", ".tar.xz") is None
    assert _select_bundle_asset({}, "tag", ".tar.xz") is None
    assert _select_bundle_asset({"assets": "no"}, "tag", ".tar.xz") is None
    assert _select_bundle_asset({"assets": []}, "tag", ".tar.xz") is None
    assets = [
        "not-a-dict",
        {"name": 1, "browser_download_url": "http://x/bad-name"},
        {"name": "tag.tar.xz", "browser_download_url": 2},
        {"name": "other-v1.tar.xz", "browser_download_url": "http://x/other"},
        {"name": "tag.tar.xz.sha256", "browser_download_url": "http://x/sidecar"},
        {"name": "tag-b.tar.xz", "browser_download_url": "http://x/b"},
        {"name": "tag-a.tar.xz", "browser_download_url": "http://x/a"},
    ]
    assert _select_bundle_asset({"assets": assets}, "tag", ".tar.xz") == "http://x/a"


def test_vendored_provider_moves_skips_missing_configuration_and_unknown_provider():
    project = _project()
    assert _vendored_provider_moves(_project(vendored=()), "wp-aio-v0.1.0", {}) == []
    assert _vendored_provider_moves(_project(github_owner=""), "wp-aio-v0.1.0", {"ciu": _provider()}) == []
    assert _vendored_provider_moves(_project(github_repo=""), "wp-aio-v0.1.0", {"ciu": _provider()}) == []
    assert _vendored_provider_moves(_project(asset_suffix=""), "wp-aio-v0.1.0", {"ciu": _provider()}) == []
    assert _vendored_provider_moves(_project(manifest_name=""), "wp-aio-v0.1.0", {"ciu": _provider()}) == []
    assert _vendored_provider_moves(project, "wp-aio-v0.1.0", {}) == []
    assert _vendored_provider_moves(project, "wp-aio-v0.1.0", {"ciu": _provider(None)}) == []


def test_no_prefix_explicit_known_project_entry_falls_back_to_facts(monkeypatch, capsys):
    """A known_projects stub without a usable prefix still resolves from facts."""
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    project = _project(known_project_facts={"ciu": _provider("ciu-v")})
    changed = _detect(
        monkeypatch, project,
        known={"wp-aio": project, "ciu": SimpleNamespace(prefix=None)},
    )
    out = capsys.readouterr().out
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert (
        "[INFO] Vendored provider moved: wp-aio "
        "(vendored ciu 7.29.0 -> 7.30.0 since wp-aio-v0.1.0)"
    ) in out


# ---------------------------------------------------------------------------
# Plan-time probe: the bug fixture and silence cases
# ---------------------------------------------------------------------------

def test_bug_fixture_moved_provider_includes_project_with_old_new_and_tag(monkeypatch, capsys):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    calls = _network(monkeypatch, bundle_bytes=bundle_bytes)
    project = _project()
    changed = _detect(monkeypatch, project, check_tag_at_head=True)
    out = capsys.readouterr().out
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert changed[0][2:] == ("wp-aio-v0.1.0", "patch")
    assert (
        "[INFO] Vendored provider moved: wp-aio "
        "(vendored ciu 7.29.0 -> 7.30.0 since wp-aio-v0.1.0)"
    ) in out
    assert "no commits under" not in out
    assert all(timeout == tool_deps.DEFAULT_TIMEOUT for _url, timeout in calls)


def test_moved_provider_also_signals_without_tag_at_head_check(monkeypatch, capsys):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    changed = _detect(monkeypatch, _project(), check_tag_at_head=False)
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert "Vendored provider moved" in capsys.readouterr().out


@pytest.mark.parametrize("recorded", ["7.30.0", "7.31.0"])
def test_matching_or_newer_recorded_version_stays_unchanged_and_silent(monkeypatch, capsys, recorded):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": recorded}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    changed = _detect(monkeypatch, _project(), check_tag_at_head=True)
    out = capsys.readouterr().out
    assert changed == []
    assert "Vendored provider moved" not in out
    assert "no commits under wp-aio/" in out
    assert "since wp-aio-v0.1.0" in out


def test_project_without_vendored_declaration_keeps_current_behaviour_and_no_network(monkeypatch, capsys):
    def fail_urlopen(*_args, **_kwargs):
        raise AssertionError("no network call for an undeclared project")

    monkeypatch.setattr(tool_deps, "urlopen", fail_urlopen)
    changed = _detect(monkeypatch, _project(vendored=()), check_tag_at_head=False)
    assert changed == [] and capsys.readouterr().out == ""


def test_equal_tag_state_still_reports_without_vendored_move(monkeypatch, capsys):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.30.0"}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    changed = _detect(monkeypatch, _project(), check_tag_at_head=True, relationship="equal")
    out = capsys.readouterr().out
    assert changed == []
    assert "already released as wp-aio-v0.1.0" in out


def test_multiple_providers_one_moved_one_stable(monkeypatch, capsys):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0", "assay": "2.0.0"}))
    _network(
        monkeypatch,
        provider_releases=[
            {"tag_name": "ciu-v7.30.0", "draft": False, "prerelease": False},
            {"tag_name": "assay-v2.0.0", "draft": False, "prerelease": False},
        ],
        bundle_bytes=bundle_bytes,
    )
    project = _project(vendored=(_declaration("ciu", "ciu"), _declaration("assay", "assay")))
    changed = _detect(
        monkeypatch, project,
        known={"wp-aio": project, "ciu": _provider(), "assay": _provider("assay-v")},
    )
    out = capsys.readouterr().out
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert "vendored ciu 7.29.0 -> 7.30.0" in out
    assert "vendored assay" not in out


def test_files_map_fallback_old_manifest_is_a_witness(monkeypatch, capsys):
    manifest = _manifest_for()
    manifest["files"]["wheels/Ciu_Wheel-7.29.0-py3-none-any.whl"] = {"sha256": "0" * 64}
    bundle_bytes = _bundle_tar(manifest)
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    project = _project(vendored=(_declaration("ciu", "ciu-wheel"),))
    changed = _detect(monkeypatch, project)
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert "vendored ciu 7.29.0 -> 7.30.0" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Plan-time probe: advisory failures never fail or crash the plan
# ---------------------------------------------------------------------------

def _assert_advisory_unchanged(monkeypatch, capsys, project=None):
    changed = _detect(monkeypatch, project or _project(), check_tag_at_head=True)
    out = capsys.readouterr().out
    assert changed == []
    assert "Vendored provider moved" not in out
    assert "no commits under wp-aio/" in out


def test_probe_missing_previous_release_falls_back(monkeypatch, capsys):
    _network(monkeypatch, tag_status=404, bundle_bytes=_bundle_tar(_manifest_for({"ciu": "7.29.0"})))
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_missing_asset_falls_back(monkeypatch, capsys):
    _network(
        monkeypatch,
        tag_release={"assets": [{"name": "other.tar.xz", "browser_download_url": "http://x/o"}]},
        bundle_bytes=_bundle_tar(_manifest_for({"ciu": "7.29.0"})),
    )
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_asset_download_error_falls_back(monkeypatch, capsys):
    _network(
        monkeypatch, asset_status=500,
        bundle_bytes=_bundle_tar(_manifest_for({"ciu": "7.29.0"})),
    )
    _assert_advisory_unchanged(monkeypatch, capsys)


@pytest.mark.parametrize("bundle_bytes", [
    b"not an xz archive",
    _bundle_tar(b"not json"),
    _bundle_tar([]),
    _bundle_tar(None),
    _bundle_tar(_manifest_for()),
    _bundle_tar(_manifest_for({"vendored": "bad"})),
    _bundle_tar(_manifest_for({"ciu": "7.30.0"})),
])
def test_probe_malformed_or_unhelpful_manifest_falls_back(monkeypatch, capsys, bundle_bytes):
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_malformed_release_response_falls_back(monkeypatch, capsys):
    _network(monkeypatch, tag_release=[], bundle_bytes=_bundle_tar(_manifest_for({"ciu": "7.29.0"})))
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_resolver_network_error_falls_back(monkeypatch, capsys):
    def down(*_args, **_kwargs):
        raise tool_deps.NetworkUnavailable("offline")

    monkeypatch.setattr(tool_deps, "resolve_latest_release", down)
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_resolver_returns_none_or_bad_version_falls_back(monkeypatch, capsys):
    monkeypatch.setattr(tool_deps, "resolve_latest_release", lambda *_a, **_k: None)
    _assert_advisory_unchanged(monkeypatch, capsys)
    for bad in ({"version": 7}, {"version": ""}, {}):
        monkeypatch.setattr(tool_deps, "resolve_latest_release", lambda *_a, _bad=bad, **_k: _bad)
        _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_semver_unparsable_falls_back(monkeypatch, capsys):
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)

    def broken_key(_value):
        raise ValueError("unparsable")

    monkeypatch.setattr(release, "_semver_key", broken_key)
    _assert_advisory_unchanged(monkeypatch, capsys)


def test_probe_unreachable_network_through_urlopen_falls_back(monkeypatch, capsys):
    def unreachable(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(tool_deps, "urlopen", unreachable)
    _assert_advisory_unchanged(monkeypatch, capsys)


# ---------------------------------------------------------------------------
# CLI config plumbing: ProjectConfig carries the probe fields
# ---------------------------------------------------------------------------

ORCHESTRATION = """schema_version = 1

[orchestration]
project_order = ["alpha"]
default_projects = ["alpha"]
default_steps = ["run-tests", "build", "push"]
execution_mode = "project-first"

[orchestration.project.alpha]
config = "alpha/cmru.toml"
depends_on = []

[cleanup]
release_tag_prefixes = ["*"]
keep_release_tags = ["alpha-latest"]
ghcr_packages = ["*"]
ghcr_delete_packages = []
"""


def _orchestration(*, forge: bool) -> str:
    if not forge:
        return ORCHESTRATION
    head = ORCHESTRATION.replace(
        "schema_version = 1\n",
        'schema_version = 1\n'
        '\n[github]\nowner = "octocat"\nrepo = "demo"\nowner_type = "user"\n'
        'token_source = "cmru"\n\n[targets]\nhost = "github"\nregistry = ["ghcr.io"]\n',
        1,
    )
    return head


def _project_doc(*, installer: bool, vendored: bool) -> str:
    ins = (
        '[project.installer]\n'
        'install_dir_system = "/opt/alpha"\n'
        'install_dir_user = "alpha-data"\n'
        if installer
        else ""
    )
    vend = _vendored_toml("ciu", "ciu") if vendored else ""
    return (
        """schema_version = 1
[runtime]
kind = "none"
[project]
id = "alpha"
description = "alpha"
template_revision = 2
prefix = "alpha-v"
artifacts = ["wheel"]
scm_dist = "alpha"
"""
        + ins
        + vend
        + """
[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"

[steps.run-tests]
quiet = true
commands = [ { label = "test", argv = ["true"], cwd = "." } ]

[steps.build]
quiet = true
commands = [ { label = "build", argv = ["true"], cwd = "." } ]

[steps.push]
quiet = true
commands = [ { label = "push", argv = ["true"], cwd = "." } ]
"""
    )


@pytest.mark.parametrize("forge, installer, vendored", [
    (True, True, True),
    (True, False, True),
    (False, False, True),
])
def test_cli_load_config_carries_vendored_probe_fields(
    tmp_path, monkeypatch, forge, installer, vendored,
):
    monkeypatch.setattr(
        "cmru.config.resolve_invocation_context",
        lambda *_a, **_k: SimpleNamespace(project_name=None, scope="estate"),
    )
    config_path = tmp_path / "cmru.orchestration.toml"
    config_path.write_text(_orchestration(forge=forge))
    alpha = tmp_path / "alpha" / "cmru.toml"
    alpha.parent.mkdir()
    alpha.write_text(_project_doc(installer=installer, vendored=vendored))
    _root, projects, *_rest = cli.load_config(config_path)
    project = projects["alpha"]
    assert project.vendored == (VendoredProvider("ciu", "ciu"),)
    assert project.github_owner == ("octocat" if forge else "")
    assert project.github_repo == ("demo" if forge else "")
    assert project.asset_suffix == (".tar.xz" if installer else "")
    assert project.manifest_name == ("manifest.json" if installer else "")
    assert isinstance(project.known_project_facts, MappingProxyType)


@pytest.mark.parametrize("installer, loaded", [(True, True), (False, False)])
def test_release_snapshot_config_carries_vendored_probe_fields(tmp_path, monkeypatch, installer, loaded):
    text = _project_doc(installer=installer, vendored=True)
    monkeypatch.setattr(
        cli, "_cmru_snapshot_config_text",
        lambda *_a, **_k: (Path("alpha/cmru.toml"), text),
    )
    configs = (
        {"cmru": SimpleNamespace(github_owner="octocat", github_repo="demo")}
        if loaded
        else {}
    )
    project = cli._project_config_for_release_snapshot(
        tmp_path, "d" * 40, tmp_path / "cmru.orchestration.toml", configs,
    )
    assert project.vendored == (VendoredProvider("ciu", "ciu"),)
    assert project.github_owner == ("octocat" if loaded else "")
    assert project.github_repo == ("demo" if loaded else "")
    assert project.asset_suffix == (".tar.xz" if installer else "")
    assert project.manifest_name == ("manifest.json" if installer else "")


def test_snapshot_preflight_config_resolves_provider_outside_known_projects(
    tmp_path, monkeypatch, capsys,
):
    """The release-gate snapshot carries full-estate facts for out-of-family providers."""
    text = _project_doc(installer=True, vendored=True)
    monkeypatch.setattr(
        cli, "_cmru_snapshot_config_text",
        lambda *_a, **_k: (Path("alpha/cmru.toml"), text),
    )
    provider = _provider("ciu-v")
    loaded_consumer = SimpleNamespace(
        name="cmru", github_owner="o", github_repo="r",
        known_project_facts={"ciu": provider},
    )
    snapshot = cli._project_config_for_release_snapshot(
        tmp_path, "d" * 40, tmp_path / "cmru.orchestration.toml",
        {"cmru": loaded_consumer},
    )
    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    calls = _network(monkeypatch, bundle_bytes=bundle_bytes)
    changed = _detect(monkeypatch, snapshot, known={"wp-aio": snapshot})
    out = capsys.readouterr().out
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert (
        "[INFO] Vendored provider moved: wp-aio "
        "(vendored ciu 7.29.0 -> 7.30.0 since wp-aio-v0.1.0)"
    ) in out
    assert any("/releases?" in url for url, _timeout in calls)
    assert snapshot.known_project_facts["ciu"] is provider


# ---------------------------------------------------------------------------
# Targeted release child: scoped configs must still resolve the provider (KI-249 fix)
# ---------------------------------------------------------------------------

def _release_child_project_doc(name: str, prefix: str, extra: str = "") -> str:
    return (
        f"""schema_version = 1
[runtime]
kind = "none"
[project]
id = "{name}"
description = "{name}"
template_revision = 2
prefix = "{prefix}"
artifacts = ["wheel"]
scm_dist = "{name}"
"""
        + extra
        + """
[project.version]
strategy = "scm"
bump = "conventional"

[project.release]
git_tag = true
build_step = "build"

[steps.run-tests]
quiet = true
commands = [ { label = "test", argv = ["true"], cwd = "." } ]

[steps.build]
quiet = true
commands = [ { label = "build", argv = ["true"], cwd = "." } ]

[steps.push]
quiet = true
commands = [ { label = "push", argv = ["true"], cwd = "." } ]
"""
    )


def test_scoped_release_child_plan_includes_project_for_moved_provider(tmp_path, monkeypatch, capsys):
    """The real child load_config with only the consumer selected still probes ciu."""
    from cmru import credential_handoff

    orchestration = tmp_path / "cmru.orchestration.toml"
    orchestration.write_text(
        """schema_version = 1
[github]
owner = "o"
repo = "r"
owner_type = "user"
token_source = "cmru"
[targets]
host = "github"
registry = []
[orchestration]
project_order = ["ciu", "wp-aio"]
default_projects = ["ciu", "wp-aio"]
default_steps = ["run-tests", "build", "push"]
execution_mode = "project-first"
[orchestration.project.ciu]
config = "ciu/cmru.toml"
depends_on = []
[orchestration.project.wp-aio]
config = "wp-aio/cmru.toml"
depends_on = []
[cleanup]
release_tag_prefixes = ["*"]
keep_release_tags = []
ghcr_packages = ["*"]
ghcr_delete_packages = []
""",
        encoding="utf-8",
    )
    ciu_doc = tmp_path / "ciu" / "cmru.toml"
    ciu_doc.parent.mkdir()
    ciu_doc.write_text(_release_child_project_doc("ciu", "ciu-v"), encoding="utf-8")
    consumer_extra = (
        '[project.installer]\n'
        'install_dir_system = "/opt/wp-aio"\n'
        'install_dir_user = "wp-aio-data"\n'
        'asset_suffix = ".tar.xz"\n'
        'manifest_name = "manifest.json"\n\n'
        + _vendored_toml("ciu", "ciu")
    )
    wp_doc = tmp_path / "wp-aio" / "cmru.toml"
    wp_doc.parent.mkdir()
    wp_doc.write_text(
        _release_child_project_doc("wp-aio", "wp-aio-v", consumer_extra), encoding="utf-8",
    )
    candidate = tmp_path / "candidate"
    candidate_wp = candidate / "wp-aio" / "cmru.toml"
    candidate_wp.parent.mkdir(parents=True)
    candidate_wp.write_text(wp_doc.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.setattr(cli.transaction, "is_transaction_child", lambda _root: True)
    monkeypatch.setenv(cli.transaction.CHILD_ENV, "1")
    monkeypatch.setenv("CMRU_WORKSPACE_PATH", str(candidate))
    monkeypatch.setenv("CMRU_SOURCE_GIT_ROOT", str(tmp_path))
    monkeypatch.setenv("CMRU_TRANSACTION_PROJECTS", "wp-aio")
    monkeypatch.setattr(
        credential_handoff, "_CACHE",
        credential_handoff.CredentialHandoff(root="test-credential"),
    )

    _root, projects, *_rest = cli.load_config(orchestration)
    assert list(projects) == ["wp-aio"]

    bundle_bytes = _bundle_tar(_manifest_for({"ciu": "7.29.0"}))
    _network(monkeypatch, bundle_bytes=bundle_bytes)
    monkeypatch.setattr(version, "_latest_tag_for_prefix", lambda *_a, **_k: "wp-aio-v0.1.0")
    monkeypatch.setattr(version, "_git_log", lambda *_a, **_k: [])
    monkeypatch.setattr(version, "_git", lambda *_a, **_k: "a" * 40)
    monkeypatch.setattr(version, "_tag_head_relationship", lambda *_a, **_k: "behind")

    changed = detect_changed_projects(
        Path("."), projects,
        require_pushed_baseline=True, check_tag_at_head=True,
        known_projects=projects,
        known_project_names=cli._known_project_scope_names(projects),
    )
    out = capsys.readouterr().out
    assert [entry[0] for entry in changed] == ["wp-aio"]
    assert changed[0][2:] == ("wp-aio-v0.1.0", "patch")
    assert (
        "[INFO] Vendored provider moved: wp-aio "
        "(vendored ciu 7.29.0 -> 7.30.0 since wp-aio-v0.1.0)"
    ) in out
    assert "no commits under" not in out
