"""KI-165 remaining items: stale variant archives and SOURCE_DATE_EPOCH preflight."""
from __future__ import annotations

import argparse
import tarfile
from pathlib import Path

import pytest

from cmru import bundle, handlers
from cmru.config import VariantConfig

PY311 = VariantConfig(name="py311", build_arg="3.11", label=None)
PY313 = VariantConfig(name="py313", build_arg="3.13", label=None)

BASE = (
    'project_root = "."\n'
    'dist_dir = "dist"\n'
    'bundle_dir = "bundle"\n'
    'client_dir = "client"\n'
    '[wheel]\nenabled = false\n'
    '[archive]\nname_template = "{template}"\nversion_env = "VERSION"\nformat = "{fmt}"\n'
    '[copy]\nfiles = ["app.py"]\ndirs = []\n'
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("VERSION", "1.2.3")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")


def _write(
    tmp_path: Path,
    *,
    template: str = "demo-v{version}-{variant}.tar.xz",
    fmt: str = "xztar",
    manifest: bool = False,
) -> Path:
    (tmp_path / "app.py").write_text("print('x')\n", encoding="utf-8")
    text = BASE.replace("{template}", template).replace("{fmt}", fmt)
    if manifest:
        text += "[manifest]\nname = \"manifest.json\"\n"
    config = tmp_path / "bundle.toml"
    config.write_text(text, encoding="utf-8")
    return config


def _files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*")) if path.is_file()
    }


# --- item 1: stale sibling archives of the same variant family -------------
def test_variant_rebuild_removes_only_same_variant_stale_archives(tmp_path, monkeypatch):
    config = _write(tmp_path)
    dist = tmp_path / "dist"
    monkeypatch.setenv("VERSION", "1.0.0")
    py311_old = bundle.run_bundle(config, variant=PY311)
    py313_old = bundle.run_bundle(config, variant=PY313)
    unrelated = dist / "notes.txt"
    unrelated.write_text("keep me\n", encoding="utf-8")
    py313_next = dist / "demo-v1.1.0-py313.tar.xz"
    py313_next.write_bytes(b"sibling py313 archive for the next version")

    monkeypatch.setenv("VERSION", "1.1.0")
    rebuilt = bundle.run_bundle(config, variant=PY311)

    assert rebuilt.name == "demo-v1.1.0-py311.tar.xz"
    assert rebuilt.is_file() and tarfile.is_tarfile(rebuilt)
    assert not py311_old.exists(), "stale archive of the rebuilt variant survived"
    assert py313_old.is_file() and tarfile.is_tarfile(py313_old)
    assert py313_next.read_bytes() == b"sibling py313 archive for the next version"
    assert unrelated.read_text(encoding="utf-8") == "keep me\n"
    assert {path.name for path in dist.iterdir()} == {
        "demo-v1.1.0-py311.tar.xz",
        "demo-v1.0.0-py313.tar.xz",
        "demo-v1.1.0-py313.tar.xz",
        "notes.txt",
    }


def test_variant_cleanup_escapes_template_literals_and_keeps_non_regular_entries(tmp_path):
    config = _write(tmp_path, template="demo[1]-v{version}-{variant}.tar.xz")
    dist = tmp_path / "dist"
    dist.mkdir()
    stale = dist / "demo[1]-v0.9.0-py311.tar.xz"
    stale.write_bytes(b"stale matching file")
    glob_lookalike = dist / "demo1-v0.9.0-py311.tar.xz"
    glob_lookalike.write_bytes(b"not the template literal")
    stale_dir = dist / "demo[1]-v0.8.0-py311.tar.xz"
    stale_dir.mkdir()
    (stale_dir / "inside.txt").write_text("directory\n", encoding="utf-8")
    target = tmp_path / "link-target.bin"
    target.write_bytes(b"target")
    stale_link = dist / "demo[1]-v0.7.0-py311.tar.xz"
    stale_link.symlink_to(target)

    archive = bundle.run_bundle(config, variant=PY311)

    assert archive.is_file()
    assert not stale.exists()
    assert glob_lookalike.read_bytes() == b"not the template literal"
    assert (stale_dir / "inside.txt").read_text(encoding="utf-8") == "directory\n"
    assert stale_link.is_symlink() and target.read_bytes() == b"target"

    # A dotted variant name must be escaped too: the regex dot in ``py3.11``
    # must not match the ``x`` in the lookalike sibling ``py3x11``.
    dotted_root = tmp_path / "dotted"
    dotted_root.mkdir()
    dotted_config = _write(dotted_root)
    dotted_dist = dotted_root / "dist"
    dotted_dist.mkdir()
    stale_dotted = dotted_dist / "demo-v1.0.0-py3.11.tar.xz"
    stale_dotted.write_bytes(b"stale dotted-variant archive")
    lookalike = dotted_dist / "demo-v1.0.0-py3x11.tar.xz"
    lookalike.write_bytes(b"lookalike sibling archive")
    dotted_archive = bundle.run_bundle(
        dotted_config,
        variant=VariantConfig(name="py3.11", build_arg="3.11", label=None),
    )

    assert dotted_archive.name == "demo-v1.2.3-py3.11.tar.xz"
    assert not stale_dotted.exists(), "same-family archive of a dotted variant survived"
    assert lookalike.read_bytes() == b"lookalike sibling archive"


# --- item 6: SOURCE_DATE_EPOCH validated before any cleanup ----------------
@pytest.mark.parametrize("value", [None, ""])
def test_missing_source_date_epoch_preserves_legacy_dist_tree(tmp_path, monkeypatch, value):
    config = _write(tmp_path, template="demo-v{version}.tar.xz")
    dist = tmp_path / "dist"
    (dist / "app").mkdir(parents=True)
    (dist / "app/sentinel.txt").write_bytes(b"previous output\n")
    (dist / "demo-v0.9.0.tar.xz").write_bytes(b"old archive bytes")
    before = _files(dist)

    if value is None:
        monkeypatch.delenv("SOURCE_DATE_EPOCH")
    else:
        monkeypatch.setenv("SOURCE_DATE_EPOCH", value)
    with pytest.raises(RuntimeError, match="SOURCE_DATE_EPOCH is not set"):
        bundle.run_bundle(config)

    assert _files(dist) == before
    assert (dist / "app/sentinel.txt").read_bytes() == b"previous output\n"
    assert (dist / "demo-v0.9.0.tar.xz").read_bytes() == b"old archive bytes"


@pytest.mark.parametrize("value", [None, ""])
def test_missing_source_date_epoch_preserves_variant_staging_and_sibling_archive(
    tmp_path, monkeypatch, value,
):
    config = _write(tmp_path)
    dist = tmp_path / "dist"
    (dist / "bundle").mkdir(parents=True)
    (dist / "bundle/keep.txt").write_text("staged bundle\n", encoding="utf-8")
    (dist / "client").mkdir()
    (dist / "client/keep.whl").write_text("staged client\n", encoding="utf-8")
    (dist / "demo-v1.0.0-py313.tar.xz").write_bytes(b"sibling archive")
    before = _files(dist)

    if value is None:
        monkeypatch.delenv("SOURCE_DATE_EPOCH")
    else:
        monkeypatch.setenv("SOURCE_DATE_EPOCH", value)
    with pytest.raises(RuntimeError, match="SOURCE_DATE_EPOCH is not set"):
        bundle.run_bundle(config, variant=PY311)

    assert _files(dist) == before
    assert (dist / "bundle/keep.txt").is_file()
    assert (dist / "client/keep.whl").is_file()
    assert (dist / "demo-v1.0.0-py313.tar.xz").read_bytes() == b"sibling archive"


@pytest.mark.parametrize(
    "variant, template",
    [
        (None, "demo-v{version}.tar.xz"),
        (PY311, "demo-v{version}-{variant}.tar.xz"),
    ],
)
def test_non_integer_source_date_epoch_refused_before_removal(
    tmp_path, monkeypatch, variant, template,
):
    config = _write(tmp_path, template=template)
    dist = tmp_path / "dist"
    (dist / "bundle").mkdir(parents=True)
    (dist / "bundle/keep.txt").write_text("staged bundle\n", encoding="utf-8")
    (dist / "client").mkdir()
    (dist / "client/keep.whl").write_text("staged client\n", encoding="utf-8")
    (dist / "previous.bin").write_bytes(b"previous output")
    before = _files(dist)

    monkeypatch.setenv("SOURCE_DATE_EPOCH", "not-an-integer")
    with pytest.raises(ValueError):
        bundle.run_bundle(config, variant=variant)

    assert _files(dist) == before


def test_gztar_without_manifest_builds_without_source_date_epoch(tmp_path, monkeypatch):
    config = _write(tmp_path, template="demo-v{version}.tar.gz", fmt="gztar")

    monkeypatch.delenv("SOURCE_DATE_EPOCH")
    archive = bundle.run_bundle(config)

    assert archive.name == "demo-v1.2.3.tar.gz" and archive.is_file()
    with tarfile.open(archive, "r:gz") as tf:
        assert "bundle/app.py" in tf.getnames()


def test_gztar_with_manifest_still_requires_source_date_epoch(tmp_path, monkeypatch):
    config = _write(tmp_path, template="demo-v{version}.tar.gz", fmt="gztar", manifest=True)
    dist = tmp_path / "dist"
    (dist / "bundle").mkdir(parents=True)
    (dist / "bundle/keep.txt").write_text("staged bundle\n", encoding="utf-8")
    before = _files(dist)

    monkeypatch.delenv("SOURCE_DATE_EPOCH")
    with pytest.raises(RuntimeError, match="SOURCE_DATE_EPOCH is not set"):
        bundle.run_bundle(config, manifest_project="demo", manifest_tag="demo-v1.2.3")

    assert _files(dist) == before


@pytest.mark.parametrize(
    "epoch, exit_code",
    [(None, 3), ("not-an-integer", 2)],
)
def test_handler_maps_source_date_epoch_refusal_without_removing_output(
    tmp_path, monkeypatch, capsys, epoch, exit_code,
):
    from cmru import config as cfg

    config = _write(tmp_path, template="demo-v{version}.tar.xz")
    dist = tmp_path / "dist"
    (dist / "bundle").mkdir(parents=True)
    (dist / "bundle/keep.txt").write_text("staged bundle\n", encoding="utf-8")
    before = _files(dist)
    cmru_toml = tmp_path / "cmru.toml"
    cmru_toml.write_text("placeholder", encoding="utf-8")
    forge = type("Forge", (), {"projects": {"demo": type("P", (), {
        "prefix": "demo", "variants": [], "vendored": (), "installer": None,
    })()}})()
    monkeypatch.setattr(cfg, "load_forge_config", lambda path: forge)
    if epoch is None:
        monkeypatch.delenv("SOURCE_DATE_EPOCH")
    else:
        monkeypatch.setenv("SOURCE_DATE_EPOCH", epoch)
    args = argparse.Namespace(
        bundle_config=str(config), cmru_config=str(cmru_toml), name="demo", variant="all",
    )

    with pytest.raises(SystemExit) as raised:
        handlers.cmd_bundle_build(args)

    assert raised.value.code == exit_code
    err = capsys.readouterr().err
    if epoch is None:
        assert "SOURCE_DATE_EPOCH" in err
    else:
        assert "not-an-integer" in err
    assert _files(dist) == before
