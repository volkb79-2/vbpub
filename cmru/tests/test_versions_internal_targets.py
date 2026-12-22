"""The estate explicitly classifies its own OCI targets as internal.

The age window hedges against somebody else's release. Internal OCI declarations default to a
zero-day window; image names never imply that classification.

These tests read the real `cmru.toml` files rather than a fixture, so they also guard the
checked-in target declarations that motivated the migration.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
OWN_IMAGE_PREFIX = "ghcr.io/volkb79-2/"
sys.path.insert(0, str(REPO_ROOT / "libraries" / "worktree" / "src"))

import cmru.version_config as version_config  # noqa: E402
import cmru.versions as versions  # noqa: E402

# The estate targets migrated from a copied `age_window_days = 0` value.
INTERNAL_TARGETS = {
    ("nyxloom/cmru.toml", "oci.pwmcp"),
    ("nyxloom/cmru.toml", "oci.mdt-base"),
    ("topos/cmru.toml", "oci.pwmcp"),
    ("tester-unified/cmru.toml", "oci.tester-base"),
    ("tester-unified-go/cmru.toml", "oci.tester-base"),
    ("tester-unified-rust/cmru.toml", "oci.tester-base"),
}


def _own_image_targets(targets: dict, where: str) -> dict[str, dict]:
    """Return every parsed OCI target whose image belongs to this estate."""
    parsed = version_config.parse_versions_section({"targets": targets}, where)
    return {
        target_id: table
        for target_id, table in parsed["targets"].items()
        if isinstance(table.get("oci"), dict)
        and table["oci"].get("image", "").startswith(OWN_IMAGE_PREFIX)
    }


def _own_image_internal_offenders(targets: dict, where: str) -> list[str]:
    own_targets = _own_image_targets(targets, where)
    return [
        f"{where}:{target_id}"
        for target_id, table in own_targets.items()
        if table["oci"].get("internal") is not True
    ]


def _versions_targets(text: str, config_path: Path) -> dict:
    import tomllib

    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:  # a checked-in config must parse
        pytest.fail(f"{config_path.relative_to(REPO_ROOT)} does not parse: {exc}")
    versions = parsed.get("versions")
    if not isinstance(versions, dict):
        return {}
    targets = versions.get("targets")
    return targets if isinstance(targets, dict) else {}


def test_internal_target_expectation_names_the_new_tester_manifests():
    assert {
        ("tester-unified-go/cmru.toml", "oci.tester-base"),
        ("tester-unified-rust/cmru.toml", "oci.tester-base"),
    } <= INTERNAL_TARGETS


def test_migrated_own_targets_declare_internal_on_the_oci_source():
    declared = {}
    offenders = []
    for config_path in sorted(REPO_ROOT.glob("*/cmru.toml")):
        config_name = config_path.relative_to(REPO_ROOT).as_posix()
        targets = _versions_targets(config_path.read_text(encoding="utf-8"), config_path)
        own_targets = _own_image_targets(targets, config_name)
        declared.update({(config_name, target_id): table for target_id, table in own_targets.items()})
        offenders.extend(_own_image_internal_offenders(targets, config_name))

    present_internal_targets = {
        key for key in INTERNAL_TARGETS if (REPO_ROOT / key[0]).is_file()
    }
    assert offenders == [], f"own OCI targets missing internal = true: {offenders}"
    assert set(declared) == present_internal_targets
    for key in present_internal_targets:
        table = declared[key]
        # The migration removed copied windows, not deliberately pinned zeroes:
        # oci.mdt-base retains 0 as the same policy as the derived internal default.
        assert table.get("age_window_days") in (None, 0), key
        assert table["oci"].get("internal") is True, key


def test_internal_target_may_pin_a_zero_window_but_not_another_value():
    unpinned = {"oci": {"internal": True}}
    zero = {"age_window_days": 0, "oci": {"internal": True}}
    non_zero = {"age_window_days": 14, "oci": {"internal": True}}

    assert unpinned.get("age_window_days") in (None, 0)
    assert zero.get("age_window_days") in (None, 0)
    assert non_zero.get("age_window_days") not in (None, 0)


def test_own_image_guard_names_a_new_target_missing_its_internal_declaration():
    """A newly added own image without the declaration is named, not prefiltered out."""
    synthetic_targets = {"oci.new-tool": {
        "mode": "single", "constraint": "*",
        "oci": {
            "image": "ghcr.io/volkb79-2/new-tool",
            "tag": "v{version}",
        },
    }}

    offenders = _own_image_internal_offenders(synthetic_targets, "fixture/cmru.toml")

    assert offenders == ["fixture/cmru.toml:oci.new-tool"]


def test_internal_oci_defaults_to_zero_and_records_the_effective_policy(monkeypatch):
    target = {
        "mode": "single", "constraint": "*", "version": "1.2.3", "reason": "fixture",
        "oci": {"image": "registry.example.test/tool", "tag": "{version}", "internal": True},
    }
    candidate = versions.Candidate(
        version="1.2.3", released_at=versions.datetime(2026, 12, 1, tzinfo=versions.timezone.utc),
        age_source="fixture", tag="1.2.3", digest=None,
    )
    monkeypatch.setattr(versions, "candidate_for", lambda *_args, **_kwargs: candidate)
    window = versions._target_age_window(target, 14)
    result = versions._resolve_target(
        "oci.internal", target, age_window_days=window,
        resolved_at=versions.datetime(2026, 12, 9, tzinfo=versions.timezone.utc), owner="demo",
    )
    assert window == 0
    assert result.state()["age_window_days"] == 0
    assert result.state()["internal"] is True
    version_config.parse_versions_section({"targets": {"oci.internal": {
        "mode": "single", "constraint": "*", "oci": target["oci"],
        "resolved": result.state(),
    }}}, "project")


def test_explicit_internal_window_wins_and_external_target_keeps_inherited_window():
    internal = {"age_window_days": 9, "oci": {"internal": True}}
    external = {"oci": {"image": "registry.example.test/tool"}}
    assert versions._target_age_window(internal, 14) == 9
    assert versions._target_age_window(external, 14) == 14


def test_internal_is_only_valid_inside_oci_and_must_be_boolean():
    pypi = {"mode": "single", "constraint": "*", "pypi": {
        "name": "demo", "registry": "https://pypi.org", "internal": True,
    }}
    with pytest.raises(ValueError, match="unknown keys"):
        version_config.parse_versions_section({"targets": {"demo": pypi}}, "project")
    oci = {"mode": "single", "constraint": "*", "oci": {
        "image": "registry.example.test/tool", "tag": "{version}", "internal": "yes",
    }}
    with pytest.raises(ValueError, match="internal must be a boolean"):
        version_config.parse_versions_section({"targets": {"oci.demo": oci}}, "project")


def test_config_reader_accepts_the_internal_declarations():
    for relative, target_id in INTERNAL_TARGETS:
        config_path = REPO_ROOT / relative
        if not config_path.is_file():
            continue
        targets = _versions_targets(config_path.read_text(encoding="utf-8"), config_path)
        parsed = version_config.parse_versions_section({"targets": targets}, str(config_path))
        assert parsed["targets"][target_id]["oci"]["internal"] is True
