"""Rewrite site-internal references to portable relative file paths."""

from __future__ import annotations

import os
import posixpath
import re
from collections import defaultdict
from urllib.parse import unquote, urlsplit

from .paths import within
from .urls import Site, relative_link

TEXT_EXTS = (".html", ".htm", ".css", ".js", ".xml", ".xsl")

# Consumed by search engines and social platforms, not by the renderer.
PROTECT_RE = re.compile(
    r"<script[^>]*application/ld\+json[^>]*>.*?</script>"
    r"|<link[^>]+rel=['\"](?:canonical|shortlink)['\"][^>]*>"
    r"|<meta[^>]+(?:property|name)=['\"](?:og:|twitter:|msapplication-)"
    r"[^>]*>",
    re.IGNORECASE | re.DOTALL,
)

ATTR_RE = re.compile(
    r"(\b(?:href|src|action|poster|data-src|data-lazy-src|data-original)=)"
    r"(['\"])([^'\"]*)(['\"])",
    re.IGNORECASE,
)
SRCSET_RE = re.compile(
    r"(\b(?:srcset|data-srcset|data-lazy-srcset|imagesrcset)=)"
    r"(['\"])([^'\"]*)(['\"])",
    re.IGNORECASE,
)
LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
WP_DEAD_KEYS = ("wp-json", "xmlrpc", "wlwmanifest", "oembed", "api.w.org",
                "application/rsd+xml")


def _mask(text: str) -> tuple[str, list[str]]:
    held: list[str] = []

    def grab(m: re.Match) -> str:
        held.append(m.group(0))
        return f"\x00P{len(held) - 1}\x00"

    return PROTECT_RE.sub(grab, text), held


def _unmask(text: str, held: list[str]) -> str:
    for i, original in enumerate(held):
        text = text.replace(f"\x00P{i}\x00", original)
    return text


def _strip_dead_wp_links(text: str) -> str:
    def decide(m: re.Match) -> str:
        tag = m.group(0).lower()
        return "" if any(k in tag for k in WP_DEAD_KEYS) else m.group(0)
    return LINK_TAG_RE.sub(decide, text)


def _fragment(ref: str) -> str:
    return "#" + ref.split("#", 1)[1] if "#" in ref else ""


class Rewriter:
    def __init__(self, out_dir: str, site: Site, files: dict[str, str],
                 *, strip_wp_links: bool = True):
        self.out_dir = out_dir
        self.site = site
        self.strip_wp_links = strip_wp_links

        self.lookup: dict[str, str] = {}
        for key, rel in files.items():
            if not rel:
                continue
            self.lookup[key] = rel
            base, _, query = key.partition("?")
            if not query and base != "/" and not base.endswith("/"):
                self.lookup.setdefault(base + "/", rel)
                self.lookup.setdefault(base + "/index.html", rel)

        hosts = "|".join(re.escape(h) for h in sorted(site.host_variants))
        self.abs_re = re.compile(
            rf"(?:https?:)?//(?:{hosts})(?![A-Za-z0-9.-])(?::\d+)?"
            rf"(?:/[^\"'\s<>()\\]*)?")

        self.changed = 0
        self.hits = 0
        self.unresolved: dict[str, list[str]] = defaultdict(list)

    # ---------- resolution ----------

    def _target_for_path(self, ref: str) -> str | None:
        path = unquote(ref.split("#", 1)[0])
        if not path.startswith("/"):
            return None
        rel = self.site.relative_path("http://h" + path)
        if rel is None:
            return None
        query = urlsplit("http://h" + path).query
        key = rel + ("?" + query if query else "")
        hit = self.lookup.get(key)
        if hit is None:
            hit = (self.lookup.get(rel + "/") or self.lookup.get(rel.rstrip("/"))
                   or self.lookup.get(rel + "/index.html"))
        return hit

    def _target_for_abs(self, raw: str) -> str | None:
        url = raw if raw.startswith("http") else "http:" + raw
        key = self.site.key(url)
        hit = self.lookup.get(key)
        if hit is None:
            base = key.split("?", 1)[0]
            hit = (self.lookup.get(base + "/") or self.lookup.get(base.rstrip("/"))
                   or self.lookup.get(base + "/index.html"))
        return hit

    # ---------- per file ----------

    def process(self, full_path: str, rel_path: str) -> bool:
        ext = os.path.splitext(full_path)[1].lower()
        if ext not in TEXT_EXTS:
            return False
        with open(full_path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            text = fh.read()

        is_html = ext in (".html", ".htm")
        work = text
        held: list[str] = []
        if is_html:
            if self.strip_wp_links:
                work = _strip_dead_wp_links(work)
            work = self._localise_base(work, rel_path)
            work, held = _mask(work)

        if any(h in work for h in self.site.host_variants):
            work = self.abs_re.sub(lambda m: self._abs(m, rel_path), work)

        if is_html or ext in (".js", ".xml"):
            work = ATTR_RE.sub(lambda m: self._attr(m, rel_path), work)
            work = SRCSET_RE.sub(lambda m: self._srcset(m, rel_path), work)

        if ext == ".css" or is_html:
            work = self._css(work, rel_path)

        work = _unmask(work, held)
        if work != text:
            self.changed += 1
            with open(full_path, "w", encoding="utf-8",
                      errors="surrogateescape") as fh:
                fh.write(work)
            return True
        return False

    BASE_RE = re.compile(r"(<base\b[^>]*href=)(['\"])([^'\"]+)(['\"])", re.IGNORECASE)

    def _localise_base(self, text: str, rel_path: str) -> str:
        m = self.BASE_RE.search(text)
        if not m:
            return text
        raw = m.group(3)
        url = raw if raw.startswith(("http://", "https://", "//")) else \
            self.site.root + "/" + raw.lstrip("/")
        if not self.site.is_internal(url):
            return text
        rel_root = posixpath.dirname(relative_link(rel_path, "index.html")) or "."
        rel_root = "" if rel_root == "." else rel_root + "/"
        return (text[:m.start()] + m.group(1) + m.group(2) + (rel_root or "./")
                + m.group(4) + text[m.end():])

    def _abs(self, m: re.Match, rel_path: str) -> str:
        raw = m.group(0)
        target = self._target_for_abs(raw)
        if target is None:
            self.unresolved[rel_path].append(raw[:110])
            return raw
        self.hits += 1
        return relative_link(rel_path, target) + _fragment(raw)

    def _attr(self, m: re.Match, rel_path: str) -> str:
        pre, quote, value, post = m.groups()
        if not value.startswith("/") or value.startswith("//"):
            return m.group(0)
        target = self._target_for_path(value)
        if target is None:
            return m.group(0)
        self.hits += 1
        return f"{pre}{quote}{relative_link(rel_path, target)}{_fragment(value)}{post}"

    def _srcset(self, m: re.Match, rel_path: str) -> str:
        pre, quote, value, post = m.groups()
        out: list[str] = []
        changed = False
        for candidate in value.split(","):
            bits = candidate.strip().split()
            if not bits:
                continue
            if bits[0].startswith("/") and not bits[0].startswith("//"):
                target = self._target_for_path(bits[0])
                if target:
                    bits[0] = relative_link(rel_path, target) + _fragment(bits[0])
                    changed = True
            out.append(" ".join(bits))
        if not changed:
            return m.group(0)
        self.hits += 1
        return f"{pre}{quote}{', '.join(out)}{post}"

    def _css(self, text: str, rel_path: str) -> str:
        from .extract import CSS_URL_RE

        def repl(m: re.Match) -> str:
            quote, ref = m.group(1), m.group(2)
            if ref.startswith(("data:", "#")):
                return m.group(0)
            target = None
            if ref.startswith("/") and not ref.startswith("//"):
                target = self._target_for_path(ref)
            elif ref.startswith(("http://", "https://", "//")):
                target = self._target_for_abs(ref)
            if target is None:
                return m.group(0)
            self.hits += 1
            return f"url({quote}{relative_link(rel_path, target)}{_fragment(ref)}{quote})"

        return CSS_URL_RE.sub(repl, text)

    # ---------- driver ----------

    def run(self) -> tuple[int, int, dict[str, list[str]]]:
        root = os.path.abspath(self.out_dir)
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                if os.path.splitext(name)[1].lower() not in TEXT_EXTS:
                    continue
                full = within(root, os.path.relpath(
                    os.path.join(dirpath, name), root).replace(os.sep, "/"))
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                self.process(full, rel)
        return self.changed, self.hits, dict(self.unresolved)
