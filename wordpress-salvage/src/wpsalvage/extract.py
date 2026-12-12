"""Reference extraction from HTML documents and CSS stylesheets."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .urls import Site, looks_like_asset

CSS_URL_RE = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""", re.IGNORECASE)
CSS_IMPORT_RE = re.compile(r"""@import\s+(['"])([^'"]+)\1""", re.IGNORECASE)

URL_ATTRS = ("src", "data-src", "data-lazy-src", "data-original", "poster")
SRCSET_ATTRS = ("srcset", "data-srcset", "data-lazy-srcset", "imagesrcset")
SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "sms:", "callto:",
                "whatsapp:", "skype:", "ftp:", "#")


@dataclass
class Extraction:
    pages: list[str] = field(default_factory=list)
    assets: list[str] = field(default_factory=list)
    base_href: str | None = None
    unparsable: bool = False


def resolve(base: str, ref: str) -> str | None:
    ref = (ref or "").strip()
    if not ref or ref.lower().startswith(SKIP_SCHEMES):
        return None
    try:
        return urljoin(base, ref)
    except ValueError:
        return None


def css_urls(base_url: str, css: str) -> list[str]:
    out: list[str] = []
    for m in CSS_URL_RE.finditer(css or ""):
        u = resolve(base_url, m.group(2))
        if u:
            out.append(u)
    for m in CSS_IMPORT_RE.finditer(css or ""):
        u = resolve(base_url, m.group(2))
        if u:
            out.append(u)
    return out


def extract(site: Site, page_url: str, html: str) -> Extraction:
    res = Extraction()
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:                                  # noqa: BLE001
        res.unparsable = True
        return res

    base = page_url
    tag = soup.find("base", href=True)
    if tag:
        resolved = resolve(page_url, tag["href"])
        if resolved and resolved != page_url:
            base = resolved
            res.base_href = resolved

    def internal(u: str | None) -> str | None:
        if not u:
            return None
        return site.canonical(u) if site.is_internal(u) else None

    for tag in soup.find_all(True):
        name = tag.name.lower()

        if name == "a":
            u = internal(resolve(base, tag.get("href")))
            if u:
                (res.assets if looks_like_asset(urlsplit(u).path) else res.pages).append(u)
            continue

        if name == "link":
            rel = " ".join(tag.get("rel") or []).lower()
            typ = (tag.get("type") or "").lower()
            href = tag.get("href")
            if not href:
                continue
            if any(k in rel for k in ("canonical", "shortlink", "manifest",
                                      "pingback", "edituri", "api.w.org")):
                continue
            if "alternate" in rel and not ("rss" in typ or "atom" in typ):
                continue
            u = internal(resolve(base, href))
            if u:
                res.assets.append(u)
            continue

        if name in ("script", "iframe", "embed", "audio", "video", "track",
                    "input", "source", "object", "img"):
            for attr in (("data", "src") if name == "object" else URL_ATTRS):
                u = internal(resolve(base, tag.get(attr)))
                if u:
                    res.assets.append(u)
            for attr in SRCSET_ATTRS:
                value = tag.get(attr)
                if not value:
                    continue
                for candidate in value.split(","):
                    bits = candidate.strip().split()
                    if bits:
                        u = internal(resolve(base, bits[0]))
                        if u:
                            res.assets.append(u)

        if name == "meta":
            prop = (tag.get("property") or tag.get("name") or "").lower()
            if prop in ("og:image", "og:image:url", "og:image:secure_url",
                        "twitter:image", "twitter:image:src",
                        "msapplication-tileimage"):
                u = internal(resolve(base, tag.get("content")))
                if u:
                    res.assets.append(u)

        style = tag.get("style")
        if style:
            for ref in css_urls(base, style):
                u = internal(ref)
                if u:
                    res.assets.append(u)

    for st in soup.find_all("style"):
        for ref in css_urls(base, st.string or ""):
            u = internal(ref)
            if u:
                res.assets.append(u)

    return res
