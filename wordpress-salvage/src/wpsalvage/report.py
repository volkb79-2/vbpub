"""Versioned run report: the machine-readable result of a salvage."""

from __future__ import annotations

import json
import os
import time

SCHEMA_VERSION = 1
REPORT_NAME = "report.json"


def build(*, site_root: str, stats: dict, pages: list[dict], files: dict[str, str],
          failures: list[dict], skipped: list[str], findings: list[dict],
          verification: dict | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "wpsalvage",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "site": site_root,
        "stats": stats,
        "pages": pages,
        "files": dict(sorted(files.items())),
        "failures": failures,
        "skipped_by_robots": skipped,
        "findings": findings,
        "verification": verification,
    }


def write(path: str, report: dict) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    return path


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def has_errors(report: dict) -> bool:
    """True when the run is incomplete or unverified."""
    if report.get("failures"):
        return True
    verification = report.get("verification") or {}
    return bool(verification.get("broken") or verification.get("to_origin"))
