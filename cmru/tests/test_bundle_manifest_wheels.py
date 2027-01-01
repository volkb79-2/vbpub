"""KI-208: bundle-build writes Seam-3 per-distribution wheel manifest entries.

A bundle built by ``cmru handler bundle-build`` for a project that declares
``[[project.installer.wheels]]`` records ``manifest[<distribution>] =
{"sha256", "wheel", "size"}`` for each declared distribution over the final
staged bundle tree, matching the installer's ``tree.glob(path)`` rule. Projects
without declared wheels keep byte-identical manifests.
"""
from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import bundle, handlers
from cmru.config import InstallerWheel
from cmru.manifest import build_bundle_manifest
from cmru.release import sha256_file


@pytest.fixture(autouse=True)
def _build_environment(monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    monkeypatch.setenv("DEMO_VERSION", "1.2.3")


def _write_bundle_config(root: Path, *, stage: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    rows = [
        'project_root = "."',
        'dist_dir = "dist"',
        'bundle_dir = "app"',
        "[wheel]",
        "enabled = false",
        "[archive]",
        'name_template = "demo-v{version}.tar.xz"',
        'version_env = "DEMO_VERSION"',
        'format = "xztar"',
        "[copy]",
        "files = []",
        'dirs = ["src"]',
        "[manifest]",
        'name = "manifest.json"',
    ]
    if stage:
        rows.extend(["[stage]", 'argv = ["stage", "{bundle_dir}"]'])
    config = root / "bundle.toml"
    config.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return config


def _make_tree(root: Path, wheels: dict[str, bytes]) -> Path:
    config_path = _write_bundle_config(root)
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    bundle_root = root / "dist" / "app"
    (bundle_root / "src").mkdir(parents=True)
    (bundle_root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    if wheels:
        (bundle_root / "wheels").mkdir()
        for name, data in wheels.items():
            (bundle_root / "wheels" / name).write_bytes(data)
    return config_path


def _installer_ns() -> dict:
    """Execute a rendered hardened get.py and return its namespace."""
    from cmru.getpy import render_get_py

    src = render_get_py(
        project_name="demo", repo_owner="o", repo_name="r",
        tag_prefix="demo-v", install_dir_system="/opt/demo",
        install_dir_user="demo", manifest_name="manifest.json",
        signature_name="manifest.json.minisig",
    )
    ns: dict = {}
    exec(compile(src, "<rendered-get.py>", "exec"), ns)
    return ns


def test_write_bundle_manifest_records_per_distribution_entries(tmp_path):
    jinja = "jinja2-3.1.2-py3-none-any.whl"
    markup = "markupsafe-2.1.5-py3-none-any.whl"
    config_path = _make_tree(tmp_path, {
        jinja: b"jinja wheel bytes",
        markup: b"markup wheel bytes",
    })
    config = bundle.parse_config(config_path)
    declarations = (
        InstallerWheel(path="wheels/jinja2-*.whl", distribution="Jinja2"),
        InstallerWheel(path="wheels/markupsafe-*.whl", distribution="MarkupSafe"),
    )

    bundle.write_bundle_manifest(
        config, project="demo", tag="demo-v1.2.3", installer_wheels=declarations,
    )

    manifest = json.loads(
        (config.bundle_dir / "manifest.json").read_text(encoding="utf-8")
    )
    for distribution, filename in (("Jinja2", jinja), ("MarkupSafe", markup)):
        wheel = config.bundle_dir / "wheels" / filename
        assert manifest[distribution] == {
            "sha256": sha256_file(wheel),
            "wheel": filename,
            "size": wheel.stat().st_size,
        }, "declared distribution key must keep the declared spelling exactly"
        # The wheel remains a regular member in `files`: the top-level entry is additional.
        assert f"wheels/{filename}" in manifest["files"]
    assert "wheels" not in manifest

    # The pre-archive inventory check only compares `files`, so extra entries are harmless.
    bundle._verify_manifest_inventory(config)

    # The rendered installer reads exactly this entry shape and accepts it.
    ns = _installer_ns()
    for distribution, filename in (("Jinja2", jinja), ("MarkupSafe", markup)):
        wheel = config.bundle_dir / "wheels" / filename
        expected = ns["_verify_wheel_sha256"](wheel, manifest, distribution)
        assert expected == manifest[distribution]["sha256"]


def test_project_without_declared_wheels_keeps_byte_identical_manifest(tmp_path):
    config_path = _make_tree(tmp_path, {})
    config = bundle.parse_config(config_path)

    bundle.write_bundle_manifest(
        config, project="demo", tag="demo-v1.2.3",
        installer_wheels=(),
    )
    manifest_path = config.bundle_dir / "manifest.json"
    first = manifest_path.read_bytes()
    bundle.write_bundle_manifest(
        config, project="demo", tag="demo-v1.2.3",
        installer_wheels=(),
    )
    assert manifest_path.read_bytes() == first

    manifest = json.loads(first.decode("utf-8"))
    assert set(manifest) == {"schema_version", "project", "tag", "created", "files"}

    # An explicitly empty wheel map is exactly the same as omitting it.
    omitted = build_bundle_manifest(
        project="demo", tag="demo-v1.2.3", bundle_root=config.bundle_dir,
    )
    empty = build_bundle_manifest(
        project="demo", tag="demo-v1.2.3", bundle_root=config.bundle_dir,
        installer_wheels={},
    )
    assert omitted == empty == manifest


def test_zero_matching_wheels_refuses_naming_distribution(tmp_path):
    config_path = _make_tree(tmp_path, {})
    config = bundle.parse_config(config_path)
    declarations = (
        InstallerWheel(path="wheels/jinja2-*.whl", distribution="Jinja2"),
    )

    with pytest.raises(ValueError) as raised:
        bundle.write_bundle_manifest(
            config, project="demo", tag="demo-v1.2.3",
            installer_wheels=declarations,
        )

    message = str(raised.value)
    assert "Jinja2" in message
    assert "wheels/jinja2-*.whl" in message
    assert "0 wheel(s)" in message
    assert "none" in message


def test_multiple_matching_wheels_refuses_naming_distribution(tmp_path):
    config_path = _make_tree(tmp_path, {
        "jinja2-3.1.2-py3-none-any.whl": b"old",
        "jinja2-3.2.0-py3-none-any.whl": b"new",
    })
    config = bundle.parse_config(config_path)
    declarations = (
        InstallerWheel(path="wheels/jinja2-*.whl", distribution="Jinja2"),
    )

    with pytest.raises(ValueError) as raised:
        bundle.write_bundle_manifest(
            config, project="demo", tag="demo-v1.2.3",
            installer_wheels=declarations,
        )

    message = str(raised.value)
    assert "Jinja2" in message
    assert "2 wheel(s)" in message
    assert "jinja2-3.1.2-py3-none-any.whl" in message
    assert "jinja2-3.2.0-py3-none-any.whl" in message
    assert not (config.bundle_dir / "manifest.json").exists()


def test_run_bundle_threads_declarations_into_final_manifest(tmp_path):
    wheel_bytes = b"staged jinja wheel"
    config_path = _write_bundle_config(tmp_path, stage=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")

    def runner(_argv, _cwd):
        wheels = tmp_path / "dist" / "app" / "wheels"
        wheels.mkdir(parents=True, exist_ok=True)
        (wheels / "jinja2-3.1.2-py3-none-any.whl").write_bytes(wheel_bytes)

    archive = bundle.run_bundle(
        config_path, runner=runner, manifest_project="demo", manifest_tag="demo-v1.2.3",
        installer_wheels=(
            InstallerWheel(path="wheels/jinja2-*.whl", distribution="Jinja2"),
        ),
    )

    with tarfile.open(archive) as tf:
        manifest = json.loads(tf.extractfile("app/manifest.json").read())
    assert manifest["Jinja2"]["wheel"] == "jinja2-3.1.2-py3-none-any.whl"
    assert manifest["Jinja2"]["size"] == len(wheel_bytes)
    assert manifest["Jinja2"]["sha256"] == hashlib.sha256(wheel_bytes).hexdigest()
    assert "wheels/jinja2-3.1.2-py3-none-any.whl" in manifest["files"]


def test_bundle_build_handler_uses_declared_installer_wheels(tmp_path):
    wheel_bytes = b"handler jinja wheel"
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    cmru_toml = tmp_path / "cmru.toml"
    cmru_toml.write_text(
        '''schema_version = 1
[runtime]
kind = "none"
[github]
owner = "octocat"
repo = "demo"
owner_type = "user"
token_source = "cmru"
[targets]
host = "github"
registry = []
[project]
id = "demo"
description = "bundle wheel manifest test"
template_revision = 4
prefix = "demo-v"
artifacts = ["bundle"]
[project.installer]
install_dir_system = "/opt/demo"
install_dir_user = "demo"
asset_suffix = ".tar.xz"
manifest_name = "manifest.json"
[[project.installer.wheels]]
path = "wheels/jinja2-*.whl"
distribution = "Jinja2"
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
''',
        encoding="utf-8",
    )
    stage_code = (
        "import pathlib; pathlib.Path('wheels').mkdir(); "
        "pathlib.Path('wheels/jinja2-3.1.2-py3-none-any.whl').write_bytes("
        + repr(wheel_bytes) + ")"
    )
    bundle_toml = tmp_path / "bundle.toml"
    bundle_toml.write_text(
        'project_root = "."\n'
        'dist_dir = "dist"\n'
        'bundle_dir = "bundle"\n'
        'client_dir = "client"\n'
        '[wheel]\nenabled = false\n'
        '[archive]\nname_template = "demo-v{version}.tar.xz"\nversion_env = "DEMO_VERSION"\n'
        'format = "xztar"\n'
        '[copy]\nfiles = ["src/app.py"]\ndirs = []\n'
        '[manifest]\nname = "manifest.json"\n'
        '[stage]\nargv = ["python3", "-c", ' + json.dumps(stage_code) + ']\n',
        encoding="utf-8",
    )

    handlers.cmd_bundle_build(SimpleNamespace(
        bundle_config=str(bundle_toml), cmru_config=str(cmru_toml),
        name="demo", variant="all",
    ))

    archive = tmp_path / "dist" / "demo-v1.2.3.tar.xz"
    with tarfile.open(archive) as tf:
        manifest = json.loads(tf.extractfile("bundle/manifest.json").read())
    assert manifest["Jinja2"] == {
        "sha256": hashlib.sha256(wheel_bytes).hexdigest(),
        "wheel": "jinja2-3.1.2-py3-none-any.whl",
        "size": len(wheel_bytes),
    }


@pytest.mark.parametrize(
    "reserved",
    ["files", "vendored", "project", "schema_version", "tag", "created"],
)
def test_reserved_distribution_name_refused(tmp_path, reserved):
    config_path = _make_tree(tmp_path, {"jinja2-3.1.2-py3-none-any.whl": b"bytes"})
    config = bundle.parse_config(config_path)

    with pytest.raises(ValueError) as raised:
        build_bundle_manifest(
            project="demo", tag="demo-v1.2.3", bundle_root=config.bundle_dir,
            installer_wheels={
                reserved: {
                    "sha256": "0" * 64,
                    "wheel": "jinja2-3.1.2-py3-none-any.whl",
                    "size": 5,
                },
            },
        )
    message = str(raised.value)
    assert reserved in message
    assert "reserved" in message

    declarations = (
        InstallerWheel(path="wheels/jinja2-*.whl", distribution=reserved),
    )
    with pytest.raises(ValueError) as raised:
        bundle._bundled_wheel_entries(config.bundle_dir, declarations)
    message = str(raised.value)
    assert reserved in message
    assert "reserved" in message

    with pytest.raises(ValueError) as raised:
        bundle.write_bundle_manifest(
            config, project="demo", tag="demo-v1.2.3",
            installer_wheels=declarations,
        )
    message = str(raised.value)
    assert reserved in message
    assert "reserved" in message
    assert not (config.bundle_dir / "manifest.json").exists()


def test_duplicate_declared_distribution_refused(tmp_path):
    config_path = _make_tree(tmp_path, {
        "jinja2-a-1.0-py3-none-any.whl": b"first",
        "jinja2-b-1.0-py3-none-any.whl": b"second",
    })
    config = bundle.parse_config(config_path)
    declarations = (
        InstallerWheel(
            path="wheels/jinja2-a-*.whl", distribution="Jinja2",
        ),
        InstallerWheel(
            path="wheels/jinja2-b-*.whl", distribution="Jinja2",
        ),
    )

    with pytest.raises(ValueError) as raised:
        bundle.write_bundle_manifest(
            config, project="demo", tag="demo-v1.2.3",
            installer_wheels=declarations,
        )

    message = str(raised.value)
    assert "Jinja2" in message
    assert "duplicate" in message
    assert not (config.bundle_dir / "manifest.json").exists()


def test_multiple_matches_report_bundle_relative_paths(tmp_path):
    config_path = _make_tree(tmp_path, {})
    config = bundle.parse_config(config_path)
    (config.bundle_dir / "wheels" / "a").mkdir(parents=True)
    (config.bundle_dir / "wheels" / "b").mkdir(parents=True)
    for sub in ("a", "b"):
        (config.bundle_dir / "wheels" / sub / "jinja2-3.1.2-py3-none-any.whl").write_bytes(
            sub.encode("utf-8"),
        )
    declarations = (
        InstallerWheel(path="wheels/*/jinja2-*.whl", distribution="Jinja2"),
    )

    with pytest.raises(ValueError) as raised:
        bundle.write_bundle_manifest(
            config, project="demo", tag="demo-v1.2.3",
            installer_wheels=declarations,
        )

    message = str(raised.value)
    assert "Jinja2" in message
    assert "2 wheel(s)" in message
    assert "wheels/a/jinja2-3.1.2-py3-none-any.whl" in message
    assert "wheels/b/jinja2-3.1.2-py3-none-any.whl" in message
