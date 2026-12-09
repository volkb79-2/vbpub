"""The estate's own artifacts opt out of the age window, and every one of them must say so.

The age window hedges against somebody else's release. An artifact this estate publishes
itself (`ghcr.io/volkb79-2/...`) is supposed to be usable the moment it is published, so it
carries `age_window_days = 0`. Measured 2026-12-09: `nyxloom`'s `oci.pwmcp` and `topos`'s
`oci.pwmcp` omitted that line while `nyxloom`'s `oci.mdt-base` had it, so a pwmcp we had just
published stayed unusable for the whole inherited window (14 days by default).

These tests read the real `cmru.toml` files rather than a fixture: the defect was a missing
line in a checked-in declaration, so a fixture could not have caught it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "libraries" / "worktree" / "src"))

import cmru.config as cmru_config  # noqa: E402  (path set above)

# Every target in the estate that points at an image we publish ourselves.
OWN_IMAGE_PREFIX = "ghcr.io/volkb79-2/"


def _declared_targets():
    """Yield (config_path, target_id, target_table) for every checked-in cmru.toml."""
    for config_path in sorted(REPO_ROOT.glob("*/cmru.toml")):
        text = config_path.read_text(encoding="utf-8")
        if OWN_IMAGE_PREFIX not in text:
            continue
        for target_id, table in _versions_targets(text, config_path).items():
            if not isinstance(table, dict):
                continue
            for source_type, source in table.items():
                if isinstance(source, dict) and str(source.get("image", "")).startswith(OWN_IMAGE_PREFIX):
                    yield config_path, target_id, table
                    break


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


def test_every_own_image_target_opts_out_of_the_age_window():
    """A target pointing at our own registry declares `age_window_days = 0` explicitly."""
    offenders: list[str] = []
    checked = 0
    for config_path, target_id, table in _declared_targets():
        checked += 1
        if table.get("age_window_days") != 0:
            offenders.append(f"{config_path.relative_to(REPO_ROOT)}: {target_id}")
    assert checked, "no own-image target found; the scanner is broken, not the estate"
    assert not offenders, (
        "own artifacts must opt out of the age window with `age_window_days = 0`; "
        "missing at: " + ", ".join(offenders)
    )


def test_scan_covers_the_two_targets_that_were_missing():
    """Positive control: the scanner really reaches the targets the 2026-12-09 defect missed."""
    found = {(p.relative_to(REPO_ROOT).as_posix(), tid) for p, tid, _t in _declared_targets()}
    assert ("nyxloom/cmru.toml", "oci.pwmcp") in found
    assert ("topos/cmru.toml", "oci.pwmcp") in found
    assert ("nyxloom/cmru.toml", "oci.mdt-base") in found
