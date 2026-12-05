"""The packaged QEMU image base must match its CMRU age and digest record."""
from __future__ import annotations

import json
import re
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DOCKERFILE = ROOT / "src" / "vm_lab" / "qemu-image" / "Dockerfile"
RECORD = ROOT / "versions" / "oci-images.json"
TARGET = "oci.debian.trixie"


def _age_window_days(target: dict) -> int:
    root = tomllib.loads((REPO / "cmru.orchestration.toml").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
    return int(
        target.get(
            "age_window_days",
            project.get("versions", {}).get("age_window_days", root["versions"]["age_window_days"]),
        )
    )


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _assert_debian_pin(dockerfile: str, entry: dict, oci: dict) -> None:
    assert oci["image"] == entry["image"] == "docker.io/library/debian"
    release_args = re.findall(r"^ARG DEBIAN_RELEASE=(\S+)$", dockerfile, re.MULTILINE)
    digest_args = re.findall(r"^ARG DEBIAN_IMAGE_DIGEST=(sha256:[0-9a-f]{64})$", dockerfile, re.MULTILINE)
    from_lines = re.findall(r"^FROM\s+(.+)$", dockerfile, re.MULTILINE)
    assert len(release_args) == 1, "the pinned Debian release must have one Docker ARG"
    assert len(digest_args) == 1, "the pinned Debian digest must have one Docker ARG"
    assert from_lines.count("debian:${DEBIAN_RELEASE}-slim@${DEBIAN_IMAGE_DIGEST}") == 1
    assert f"{release_args[0]}-slim" == entry["tag"] == oci["tag"]
    assert digest_args[0] == entry["digest"]


def test_qemu_image_debian_base_matches_the_cmru_record_and_age_window() -> None:
    assert RECORD.is_file(), f"{RECORD} is missing: run `cmru versions resolve vm-lab` and commit versions/"
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    assert record["generated_by"] == "cmru versions resolve"
    entry = record["targets"][TARGET]

    project = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
    target = project["versions"]["targets"][TARGET]
    oci = target["oci"]
    assert target["constraint"] == "*"
    assert oci["selection"] == "rolling"
    _assert_debian_pin(DOCKERFILE.read_text(encoding="utf-8"), entry, oci)

    window = _age_window_days(target)
    assert window == 14
    assert target["resolved"]["age_window_days"] == window
    assert target["resolved"]["sources"]["oci"]["digest"] == entry["digest"]
    cutoff = _parse_time(record["resolved_at"]) - timedelta(days=window)
    assert _parse_time(entry["released_at"]) <= cutoff, (
        f"{entry['tag']} is newer than the {window}-day cutoff {cutoff.isoformat()}"
    )


def test_tag_only_qemu_base_is_rejected() -> None:
    entry = {"image": "docker.io/library/debian", "tag": "trixie-20261104-slim", "digest": "sha256:" + "a" * 64}
    oci = {"image": entry["image"], "tag": entry["tag"]}
    reverted = (
        "ARG DEBIAN_RELEASE=trixie-20261104\n"
        "ARG DEBIAN_IMAGE_DIGEST=trixie-20261104-slim\n"
        "FROM debian:trixie-20261104-slim\n"
    )
    with pytest.raises(AssertionError, match="pinned Debian digest"):
        _assert_debian_pin(reverted, entry, oci)
