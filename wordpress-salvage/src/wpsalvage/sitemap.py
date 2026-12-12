"""Sitemap discovery with a real XML parser, gzip support and hard budgets."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .errors import FetchError, RobotsDisallowed
from .net import Fetcher

# Common locations, in the order a WordPress site most often uses them.
CANDIDATES = ("/wp-sitemap.xml", "/sitemap_index.xml", "/sitemap.xml",
              "/sitemap-index.xml", "/sitemapindex.xml")

MAX_SITEMAPS = 50          # documents fetched in total
MAX_INDEX_DEPTH = 3
MAX_SITEMAP_BYTES = 32 << 20


@dataclass
class Discovery:
    urls: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.urls)


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _parse_locs(body: bytes) -> tuple[list[str], bool]:
    """Return (locations, is_index) for one sitemap document."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return [], False
    is_index = _localname(root.tag) == "sitemapindex"
    locs = [e.text.strip() for e in root.iter()
            if _localname(e.tag) == "loc" and e.text and e.text.strip()]
    return locs, is_index


def _fetch(fetcher: Fetcher, url: str, errors: list[str]) -> bytes | None:
    try:
        resp = fetcher.get(url)
    except (FetchError, RobotsDisallowed) as exc:
        errors.append(f"{url}: {getattr(exc, 'reason', str(exc))}")
        return None
    body = resp.body
    if len(body) > MAX_SITEMAP_BYTES:
        errors.append(f"{url}: sitemap larger than {MAX_SITEMAP_BYTES} bytes")
        return None
    if url.endswith(".gz") or resp.headers.get("Content-Encoding", "").lower() == "gzip":
        try:
            body = gzip.decompress(body)[: MAX_SITEMAP_BYTES * 2]
        except OSError:
            errors.append(f"{url}: not valid gzip")
            return None
    return body


def discover(fetcher: Fetcher, site_root: str, *, from_robots: list[str] | None = None,
             extra_candidates: tuple[str, ...] = CANDIDATES) -> Discovery:
    """Collect page URLs from the site's sitemap(s), if it publishes any."""
    out = Discovery()
    seeds = list(from_robots or [])
    visited: set[str] = set()

    def walk(url: str, depth: int) -> list[str]:
        if len(out.documents) >= MAX_SITEMAPS or url in visited or depth > MAX_INDEX_DEPTH:
            return []
        visited.add(url)
        body = _fetch(fetcher, url, out.errors)
        if body is None:
            return []
        out.documents.append(url)
        locs, is_index = _parse_locs(body)
        if not locs:
            out.errors.append(f"{url}: no <loc> entries")
            return []
        if is_index:
            collected: list[str] = []
            for child in locs:
                collected.extend(walk(child, depth + 1))
            return collected
        return locs

    urls: list[str] = []
    for seed in seeds:
        urls.extend(walk(seed, 0))
    if not urls:
        for candidate in extra_candidates:
            probe = site_root.rstrip("/") + candidate
            got = walk(probe, 0)
            if got:
                urls.extend(got)
                break

    seen: set[str] = set()
    for url in urls:
        if url not in seen:
            seen.add(url)
            out.urls.append(url)
    return out
