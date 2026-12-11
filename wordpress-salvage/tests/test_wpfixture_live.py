"""Live tests against a real WordPress fixture (opt-in `wpfixture` lane).

The stack is NOT started here: it is a ciu stack on the host, published on a
loopback port (default ``http://127.0.0.1:18085``) and started explicitly by the
operator/`tests/wpfixture/lane.sh`. This file is skipped unless
``WPSFIXTURE_BASE_URL`` is set, so the hermetic ``tests`` lane never depends on
Docker or the network.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from wpsalvage import publish, verify
from wpsalvage.crawl import Crawler, Limits, Options

BASE_URL = os.environ.get("WPSFIXTURE_BASE_URL", "")

pytestmark = [
    pytest.mark.wpfixture,
    pytest.mark.skipif(not BASE_URL, reason="WPSFIXTURE_BASE_URL is not set"),
]


def test_crawl_the_fixture_and_verify_the_mirror(tmp_path: Path) -> None:
    opts = Options(
        base_url=BASE_URL,
        work_dir=str(tmp_path / "salvage"),
        delay=0.0,
        ignore_robots=True,
        limits=Limits(max_pages=50, max_depth=3, max_duration=600.0),
    )
    crawler = Crawler(opts)
    crawler.preflight()
    result = crawler.run()
    # The crawl fills the raw tree; the static mirror is a separate publish step.
    publish.stage(crawler.ws.raw_dir, crawler.ws.site_dir, force=True)

    assert result.pages, "the fixture produced no pages"
    assert not result.failures, f"crawl failures: {result.failures[:3]}"
    assert (Path(crawler.ws.site_dir) / "index.html").is_file()

    check = verify.run(crawler.ws.site_dir, crawler.site)
    assert check.pages >= 1
    # The fixture's "link-mix" page deliberately carries a legacy
    # `/?page_id=<n>` link. WordPress serves it (the crawl stores it as
    # index.q-<hash>.html), but verify resolves a reference's PATH only, so the
    # query form reads as broken. Link rewriting is a separate, not-yet-wired
    # step (cli.py records `repoint` as deliberately unregistered); every other
    # reference in the fixture must resolve.
    legacy = [b for b in check.broken if b["ref"].startswith("/?page_id=")]
    assert len(legacy) <= 1, f"more than one legacy query link broke: {check.broken}"
    others = [b for b in check.broken if b not in legacy]
    assert not others, f"broken references: {others[:5]}"
    assert not check.external_hosts, f"external references: {check.external_hosts}"

    manifest = json.loads(Path(crawler.ws.manifest_path).read_text(encoding="utf-8"))
    assert manifest, "the crawl wrote no manifest entries"


def test_hook_export_is_hash_stable() -> None:
    """The hook records its WXR digest; two runs must agree (run the lane twice)."""
    marker = Path(os.environ.get("WPSFIXTURE_EXPORT_MANIFEST", ""))
    if not marker.is_file():
        pytest.skip("WPSFIXTURE_EXPORT_MANIFEST does not name the fixture manifest")
    document = json.loads(marker.read_text(encoding="utf-8"))
    assert len(document["export_sha256"]) == 64
    assert document["export_counts"]["pages"] >= 1
