"""Crawl a WordPress site into a workspace: archive, then a rewritten mirror."""

from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import log, sitemap
from . import report as report_mod
from .errors import FetchError, PathEscapeError, RobotsDisallowed, WorkspaceError
from .extract import css_urls, extract
from .net import Fetcher
from .paths import assert_disjoint, write_bytes
from .urls import Site, looks_like_asset, looks_like_html

MANIFEST_NAME = "manifest.json"


@dataclass
class Workspace:
    work_dir: str
    raw_dir: str
    site_dir: str
    api_dir: str

    @property
    def report_path(self) -> str:
        return os.path.join(self.work_dir, report_mod.REPORT_NAME)

    @property
    def manifest_path(self) -> str:
        return os.path.join(self.work_dir, MANIFEST_NAME)

    @classmethod
    def open(cls, work_dir: str) -> Workspace:
        raw = os.path.join(work_dir, "originals")
        site = os.path.join(work_dir, "site")
        api = os.path.join(work_dir, "api")
        assert_disjoint(raw, site, "originals", "site")
        for p in (raw, site, api):
            os.makedirs(p, exist_ok=True)
        return cls(work_dir=work_dir, raw_dir=raw, site_dir=site, api_dir=api)


@dataclass
class Limits:
    max_pages: int = 2000
    max_depth: int = 6
    max_bytes: int = 1 << 30
    max_response_bytes: int = 64 << 20
    max_duration: float = 1800.0


@dataclass
class Options:
    base_url: str
    work_dir: str = "salvage"
    delay: float = 0.2
    timeout: float = 30.0
    insecure: bool = False
    ignore_robots: bool = False
    user_agent: str | None = None
    refresh: bool = False
    resume: bool = True
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    wxr_path: str | None = None
    with_seo_files: bool = False
    keep_wp_links: bool = False
    harvest_rest: bool = True
    limits: Limits = field(default_factory=Limits)


@dataclass
class Result:
    pages: list[dict] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    failures: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    stopped: str | None = None
    bytes_total: int = 0
    requests: int = 0
    sitemap_documents: int = 0
    sitemap_urls: int = 0


class Crawler:
    def __init__(self, opts: Options):
        self.opts = opts
        self.site = Site(opts.base_url)
        self.ws = Workspace.open(opts.work_dir)
        self.fetcher = Fetcher(
            self.site,
            delay=opts.delay, timeout=opts.timeout, insecure=opts.insecure,
            ignore_robots=opts.ignore_robots,
            max_response_bytes=opts.limits.max_response_bytes,
            **({"user_agent": opts.user_agent} if opts.user_agent else {}),
        )
        self.include = [re.compile(p) for p in opts.include] if opts.include else []
        self.exclude = [re.compile(p) for p in opts.exclude] if opts.exclude else []

        self.result = Result()
        self.seen: set[str] = set()
        self.manifest: dict[str, dict] = {}
        self._pages: deque[tuple[str, int]] = deque()
        self._assets: deque[tuple[str, int]] = deque()
        self._asset_keys: set[str] = set()
        self._started = time.monotonic()

    # ------------- policy -------------

    def _filtered(self, url: str) -> bool:
        if self.include and not any(r.search(url) for r in self.include):
            return True
        if self.exclude and any(r.search(url) for r in self.exclude):
            return True
        return False

    def _budget_left(self) -> float:
        return self.opts.limits.max_duration - (time.monotonic() - self._started)

    def _stop(self, why: str) -> None:
        if self.result.stopped is None:
            self.result.stopped = why
            log.warn("stopping early: %s", why,
                     hint="raise the corresponding --max-* budget and re-run")

    # ------------- discovery -------------

    def preflight(self) -> None:
        try:
            resp = self.fetcher.get(self.site.base_url)
        except RobotsDisallowed as exc:
            raise WorkspaceError("robots.txt forbids the home page",
                                 "re-run with --ignore-robots if you own the site") from exc
        except FetchError as exc:
            raise FetchError(self.site.base_url,
                             f"cannot reach the site: {exc.reason}", hint=exc.hint) from exc
        if not looks_like_html(resp.content_type, resp.body[:400]):
            log.warn("home page is %s, not HTML; this may not be a WordPress site",
                     resp.content_type,
                     hint="check the URL; a login wall or WAF may be in front")

    def discover(self) -> list[str]:
        seeds = [self.site.base_url]
        from_robots: list[str] = []
        try:
            robots = self.fetcher.get(self.site.root + "/robots.txt")
        except (FetchError, RobotsDisallowed):
            robots = None
        if robots is not None and robots.status == 200:
            for line in robots.body.decode("utf-8", "replace").splitlines():
                if line.lower().startswith("sitemap:"):
                    from_robots.append(line.split(":", 1)[1].strip())

        found = sitemap.discover(self.fetcher, self.site.root, from_robots=from_robots)
        self.result.sitemap_documents = len(found.documents)
        self.result.sitemap_urls = len(found)
        for err in found.errors:
            log.debug("sitemap: %s", err)
        if len(found):
            log.info("sitemap seeds: %d urls from %d document(s)",
                     len(found), len(found.documents))
        for url in found.urls:
            canonical = self.site.canonical(url)
            if self.site.is_internal(canonical) and not looks_like_asset(urlsplit(canonical).path):
                seeds.append(canonical)
        return seeds

    def seed_assets(self, urls: list[str]) -> None:
        for url in urls:
            if self.site.is_internal(url):
                self.add_asset(self.site.canonical(url), depth=0)

    # ------------- scheduling -------------

    def add_page(self, url: str, depth: int) -> None:
        if not self.site.is_internal(url):
            return
        path = urlsplit(url).path
        if looks_like_asset(path) or "/wp-login" in path or "/wp-admin" in path:
            return
        if self._filtered(url):
            return
        key = self.site.key(url)
        if key in self.manifest or url in self.seen:
            return
        if any(u == url for u, _ in self._pages):
            return
        self._pages.append((url, depth))

    def add_asset(self, url: str, depth: int = 0) -> None:
        if not self.site.is_internal(url):
            return
        key = self.site.key(url)
        if key in self.manifest or key in self._asset_keys:
            return
        self._asset_keys.add(key)
        self._assets.append((url, depth))

    # ------------- storage -------------

    def _cached(self, url: str) -> str | None:
        if self.opts.refresh or not self.opts.resume:
            return None
        entry = self.manifest.get(self.site.key(url))
        if not entry:
            return None
        rel = entry.get("path")
        if rel and os.path.exists(os.path.join(self.ws.raw_dir, rel)):
            return rel
        return None

    def _store(self, url: str, resp, *, kind: str, depth: int) -> str:
        try:
            rel = self.site.local_path(url, resp.content_type)
        except PathEscapeError as exc:
            self.result.failures.append({"url": url, "reason": exc.message,
                                         "kind": "unsafe-path"})
            log.error("unsafe path from %s: %s", url, exc.message)
            raise
        data = resp.body
        if len(self.result.files) and self.result.bytes_total + len(data) > self.opts.limits.max_bytes:
            self._stop(f"--max-bytes exhausted ({self.opts.limits.max_bytes} bytes)")
            raise WorkspaceError("total byte budget exhausted")
        write_bytes(self.ws.raw_dir, rel, data)
        self.result.bytes_total += len(data)
        self.result.files[self.site.key(url)] = rel
        self.manifest[self.site.key(url)] = {
            "url": url, "final_url": resp.final_url, "path": rel, "kind": kind,
            "content_type": resp.content_type, "depth": depth,
            "size": len(data), "redirects": resp.redirects,
        }
        return rel

    def _save_manifest(self) -> None:
        with open(self.ws.manifest_path, "w", encoding="utf-8") as fh:
            json.dump(self.manifest, fh, indent=2, ensure_ascii=False)

    def _load_manifest(self) -> None:
        if not os.path.exists(self.ws.manifest_path):
            return
        try:
            with open(self.ws.manifest_path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            log.warn("ignoring unreadable manifest at %s", self.ws.manifest_path)
            return
        if not isinstance(data, dict):
            return
        if any(entry.get("url") for entry in data.values()):
            if self.opts.refresh:
                log.debug("--refresh: discarding cached manifest state")
                return
            self.manifest = data
            log.info("resume: %d cached entries in the manifest", len(data))

    # ------------- phases -------------

    def run(self, extra_assets: list[str] | None = None) -> Result:
        self.preflight()
        self._load_manifest()
        if self.opts.refresh and os.path.isdir(self.ws.raw_dir):
            for name in os.listdir(self.ws.raw_dir):
                p = os.path.join(self.ws.raw_dir, name)
                if os.path.isfile(p) and name != "__wpsalvage_keep":
                    os.remove(p)

        for url in self.discover():
            self.add_page(url, 0)
        self.seed_assets(extra_assets or [])

        self._crawl_pages()
        self._crawl_assets()
        self._save_manifest()
        log.info("crawl: %d pages, %d files, %.1f MB, %d requests%s",
                 len(self.result.pages), len(self.result.files),
                 self.result.bytes_total / 1e6, self.fetcher.requests_made,
                 f", stopped: {self.result.stopped}" if self.result.stopped else "")
        return self.result

    def _crawl_pages(self) -> None:
        while self._pages:
            if self._budget_left() <= 0:
                self._stop("--max-duration exhausted")
                return
            if len(self.result.pages) >= self.opts.limits.max_pages:
                self._stop(f"--max-pages reached ({self.opts.limits.max_pages})")
                return
            url, depth = self._pages.popleft()
            if url in self.seen:
                continue
            self.seen.add(url)
            if depth > self.opts.limits.max_depth:
                continue

            cached = self._cached(url)
            if cached is not None:
                rel = cached
                log.debug("cached page: %s", url)
                html = _read(os.path.join(self.ws.raw_dir, rel))
            else:
                try:
                    resp = self.fetcher.get(url)
                except RobotsDisallowed:
                    self.result.skipped.append(url)
                    continue
                except FetchError as exc:
                    self.result.failures.append({"url": url, "reason": exc.message,
                                                 "hint": exc.hint, "kind": "page"})
                    log.error("page failed: %s", exc.message, hint=exc.hint)
                    continue
                if not looks_like_html(resp.content_type, resp.body[:400]):
                    self.add_asset(url, depth)
                    continue
                try:
                    rel = self._store(url, resp, kind="page", depth=depth)
                except WorkspaceError:
                    return
                self.result.pages.append({
                    "url": url, "final_url": resp.final_url, "path": rel,
                    "depth": depth, "status": resp.status, "bytes": resp.size,
                })
                html = resp.body.decode("utf-8", "replace")

            found = extract(self.site, self.manifest[self.site.key(url)].get("final_url") or url,
                            html)
            for p in found.pages:
                self.add_page(p, depth + 1)
            for a in found.assets:
                self.add_asset(a, depth + 1)

    def _crawl_assets(self) -> None:
        while self._assets:
            if self._budget_left() <= 0:
                self._stop("--max-duration exhausted")
                return
            url, depth = self._assets.popleft()
            key = self.site.key(url)
            if key in self.manifest:
                continue
            cached = self._cached(url)
            if cached is not None:
                continue
            try:
                resp = self.fetcher.get(url)
            except RobotsDisallowed:
                self.result.skipped.append(url)
                continue
            except FetchError as exc:
                self.result.failures.append({"url": url, "reason": exc.message,
                                             "hint": exc.hint, "kind": "asset"})
                log.warn("asset failed: %s", exc.message, hint=exc.hint)
                continue
            try:
                rel = self._store(url, resp, kind="asset", depth=depth)
            except WorkspaceError:
                return
            log.debug("asset %s (%s, %d B)", rel, resp.content_type, resp.size)
            ctype = (resp.content_type or "").split(";")[0].lower()
            if ctype == "text/css" and depth < 4:
                css = resp.body.decode("utf-8", "replace")
                for ref in css_urls(self.site.canonical(resp.final_url), css):
                    self.add_asset(ref, depth + 1)


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def write_report(result: Result, ws: Workspace, *, site_root: str,
                 findings: list[dict] | None = None,
                 verification: dict | None = None) -> dict:
    stats = {
        "pages": len(result.pages),
        "files": len(result.files),
        "bytes": result.bytes_total,
        "requests": result.requests,
        "failure_count": len(result.failures),
        "robots_skipped": len(result.skipped),
        "sitemap_documents": result.sitemap_documents,
        "sitemap_urls": result.sitemap_urls,
        "stopped": result.stopped,
    }
    payload = report_mod.build(
        site_root=site_root, stats=stats, pages=result.pages, files=result.files,
        failures=result.failures, skipped=result.skipped,
        findings=findings or [], verification=verification,
    )
    report_mod.write(ws.report_path, payload)
    return payload
