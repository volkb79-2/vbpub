"""Release-image contract for the registered tester-unified image project."""
from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_image.py"
DIGEST = "sha256:940c7f7ab4a4860c7a27453db4aa2a1c5ad98175ef5c95e7247ab3fc84b4b7f1"


def load_release_image():
    spec = importlib.util.spec_from_file_location("tester_unified_release_image", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_release_record_is_an_internal_zero_age_tester_base_pin():
    config = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
    target = config["versions"]["targets"]["oci.tester-base"]
    resolved = target["resolved"]
    source = resolved["sources"]["oci"]
    assert "age_window_days" not in target
    assert target["oci"] == {
        "image": "ghcr.io/volkb79-2/tester-base",
        "tag": "{version}",
        "internal": True,
        "username_env": "GITHUB_USERNAME",
        "password_env": "GITHUB_PUSH_PAT",
    }
    assert resolved["age_window_days"] == 0
    assert resolved["internal"] is True
    assert resolved["resolved_regime"] == "released"
    assert source["tag"] == "0.2.0"
    assert source["digest"] == DIGEST


def test_release_base_uses_the_recorded_tag_and_digest():
    module = load_release_image()
    base, version = module.release_base()
    assert version == "0.2.0"
    assert base == f"ghcr.io/volkb79-2/tester-base:0.2.0@{DIGEST}"


def test_release_base_refuses_duplicated_age_policy_and_a_non_released_override(tmp_path):
    module = load_release_image()
    source = (ROOT / "cmru.toml").read_text(encoding="utf-8")
    duplicated = tmp_path / "duplicated.toml"
    duplicated.write_text(
        source.replace(
            'constraint = ">=0.2.0,<0.3.0"',
            'constraint = ">=0.2.0,<0.3.0"\nage_window_days = 0',
            1,
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="derive its zero age window"):
        module.release_base(duplicated)

    dev_build = tmp_path / "dev-build.toml"
    dev_build.write_text(
        source.replace('resolved_regime = "released"', 'resolved_regime = "dev-build"'),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="resolved in the released regime"):
        module.release_base(dev_build)


def test_release_build_uses_the_digest_and_a_private_candidate_tag(tmp_path):
    module = load_release_image()
    calls = []
    tested = "sha256:" + "b" * 64

    def runner(argv, **_kwargs):
        calls.append(argv)
        if argv[:3] == ["git", "rev-parse", "HEAD"]:
            return "a" * 40
        if argv[:3] == ["docker", "image", "inspect"]:
            return tested
        return ""

    record = tmp_path / "tested-image.json"
    candidate = module.build(runner=runner, path=record)
    build_call = next(call for call in calls if call[0].endswith("build-image.sh"))
    assert candidate == "tester-unified:release-aaaaaaaaaaaa"
    assert build_call[build_call.index("--base-image") + 1] == f"ghcr.io/volkb79-2/tester-base:0.2.0@{DIGEST}"
    assert build_call[build_call.index("--run-gate-published") + 1] == "latest"
    assert "--no-cache" in build_call
    assert json.loads(record.read_text(encoding="utf-8"))["image_id"] == tested


def test_release_tags_push_latest_first_and_version_last():
    module = load_release_image()
    assert module.release_tags("1.2.3") == [
        "ghcr.io/volkb79-2/tester-unified:latest",
        "ghcr.io/volkb79-2/tester-unified:1.2.3",
    ]


def test_cmru_release_guard_rejects_a_dev_build_base_without_the_existing_escape(tmp_path):
    """Hand-mutating the committed regime must fail closed in cmru's release path."""
    from cmru.cli import _check_release_dev_versions
    from cmru.version import ReleasePlanRefused

    project = tmp_path / "tester-unified"
    project.mkdir()
    source = (ROOT / "cmru.toml").read_text(encoding="utf-8")
    assert 'resolved_regime = "released"' in source
    (project / "cmru.toml").write_text(
        source.replace('resolved_regime = "released"', 'resolved_regime = "dev-build"'),
        encoding="utf-8",
    )
    configs = {"tester-unified": SimpleNamespace(project_root=project)}
    vargs = SimpleNamespace(dry_run=False, resolve_versions=False, allow_dev_versions=False)
    with pytest.raises(ReleasePlanRefused, match="resolved_regime=dev-build"):
        _check_release_dev_versions(None, tmp_path, configs, ["tester-unified"], vargs)
    vargs.allow_dev_versions = True
    _check_release_dev_versions(None, tmp_path, configs, ["tester-unified"], vargs)
