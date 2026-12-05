"""Both Python bases must match their CMRU age and digest record."""
from __future__ import annotations

import json
import re
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
DOCKERFILE = ROOT / "Dockerfile"
RECORD = ROOT / "versions" / "oci-images.json"
TARGET = "oci.python.314"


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


def _assert_python_pin(dockerfile: str, entry: dict, oci: dict) -> None:
    assert oci["image"] == entry["image"] == "docker.io/library/python"
    version_args = re.findall(r"^ARG PYTHON_VERSION=(\S+)$", dockerfile, re.MULTILINE)
    digest_args = re.findall(r"^ARG PYTHON_IMAGE_DIGEST=(sha256:[0-9a-f]{64})$", dockerfile, re.MULTILINE)
    from_lines = re.findall(r"^FROM\s+(.+)$", dockerfile, re.MULTILINE)
    expected = "python:${PYTHON_VERSION}-slim@${PYTHON_IMAGE_DIGEST}"
    assert len(version_args) == 1, "the pinned Python version must have one Docker ARG"
    assert len(digest_args) == 1, "the pinned Python digest must have one Docker ARG"
    assert from_lines.count(f"{expected} AS builder") == 1, "the builder FROM must use both recorded Python ARGs"
    assert from_lines.count(expected) == 1, "the final FROM must use both recorded Python ARGs"
    assert f"{version_args[0]}-slim" == entry["tag"] == oci["tag"]
    assert digest_args[0] == entry["digest"]


def test_both_python_bases_match_the_cmru_record_and_age_window() -> None:
    assert RECORD.is_file(), f"{RECORD} is missing: run `cmru versions resolve cgprofile` and commit versions/"
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    assert record["generated_by"] == "cmru versions resolve"
    entry = record["targets"][TARGET]

    project = tomllib.loads((ROOT / "cmru.toml").read_text(encoding="utf-8"))
    target = project["versions"]["targets"][TARGET]
    oci = target["oci"]
    assert target["constraint"] == "*"
    assert oci["selection"] == "rolling"
    _assert_python_pin(DOCKERFILE.read_text(encoding="utf-8"), entry, oci)

    window = _age_window_days(target)
    assert window == 14
    cutoff = _parse_time(record["resolved_at"]) - timedelta(days=window)
    assert _parse_time(entry["released_at"]) <= cutoff, (
        f"{entry['tag']} is newer than the {window}-day cutoff {cutoff.isoformat()}"
    )


def test_tag_only_python_bases_are_rejected() -> None:
    entry = {"image": "docker.io/library/python", "tag": "3.14.9-slim", "digest": "sha256:" + "a" * 64}
    oci = {"image": entry["image"], "tag": entry["tag"]}
    reverted = (
        "ARG PYTHON_VERSION=3.14.9\n"
        "ARG PYTHON_IMAGE_DIGEST=3.14.9-slim\n"
        "FROM python:3.14.9-slim AS builder\n"
        "FROM python:3.14.9-slim\n"
    )
    with pytest.raises(AssertionError, match="pinned Python digest"):
        _assert_python_pin(reverted, entry, oci)
