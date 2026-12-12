"""Remote acceptance lanes must bind their comparison base to the request."""

from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    not (REPO_ROOT / ".git").exists(),
    reason="remote gate contracts are checked only in a complete estate checkout",
)
def test_nyxloom_tester_lane_accepts_an_explicit_comparison_base():
    assay_file = tomllib.loads(
        (REPO_ROOT / "nyxloom" / "assay.toml").read_text(encoding="utf-8")
    )
    judge = assay_file["lanes"]["tester-unified"]["judge"]

    assert judge["base_source"] == "request"
    assert "base" not in judge
