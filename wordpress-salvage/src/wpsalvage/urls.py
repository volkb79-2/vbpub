"""The target site: what is internal, and where a URL lands on disk."""

from __future__ import annotations

import hashlib
import posixpath
import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit, urlunsplit

from .paths import safe_relative

# Query parameters that only bust caches; the resource is the same without them.
CACHE_PARAMS = frozenset({
    "ver", "v", "version", "_", "cb", "t", "ts", "time", "timestamp",
    "nocache", "cache", "rand", "random",
})

CT_EXT = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "application/rss+xml": ".xml",
    "application/atom+xml": ".xml",
    "application/json": ".json",
    "text/plain": ".txt",
    "text/css": ".css",
    "text/javascript": ".js",
    "application/javascript": ".js",
    "image/svg+xml": ".svg",
}

ASSET_EXT_RE = re.compile(
    r"(?i)\.(?:css|js|mjs|jpg|jpeg|png|gif|svg|webp|avif|ico|bmp|tif|tiff|"
    r"woff2?|ttf|otf|eot|mp4|webm|ogv|mov|mp3|ogg|wav|m4a|flac|pdf|zip|gz|"
    r"tgz|rar|7z|docx?|xlsx?|pptx?|odt|ods|csv|xml|xsl|xslt|json|txt|rtf|"
    r"epub|dmg|exe|apk|bin|iso)"
)


def looks_like_asset(path: str) -> bool:
    return bool(ASSET_EXT_RE.search(path or ""))


def meaningful_query(query: str) -> str:
    """Drop cache-busting params, keep everything that selects a resource."""
    if not query:
        return ""
    kept = []
    for part in query.split("&"):
        if not part:
            continue
        name = part.split("=", 1)[0].lower()
        if name in CACHE_PARAMS:
            continue
        kept.append(part)
    return "&".join(kept)


def query_token(query: str) -> str:
    """Collision-free short token for a content-selecting query string."""
    return hashlib.sha1(query.encode("utf-8")).hexdigest()[:8]


@dataclass
class Site:
    """One salvage target, including subdirectory installs."""

    base_url: str
    host_variants: frozenset[str] = field(default_factory=frozenset)
    scheme: str = "https"
    host: str = ""
    port: int = 0
    path_prefix: str = ""

    def __post_init__(self) -> None:
        p = urlsplit(self.base_url)
        if p.scheme not in ("http", "https"):
            raise ValueError(f"--base-url needs an http(s) scheme: {self.base_url!r}")
        if p.username or p.password:
            raise ValueError("--base-url must not embed credentials")
        if p.query or p.fragment:
            raise ValueError("--base-url must not carry a query or fragment")
        self.scheme = p.scheme
        self.host = (p.hostname or "").lower()
        self.port = p.port or (443 if self.scheme == "https" else 80)
        self.path_prefix = p.path.rstrip("/") if p.path.strip("/") else ""
        if not self.host_variants:
            bare = self.host.removeprefix("www.")
            self.host_variants = frozenset({bare, "www." + bare})

    @property
    def netloc(self) -> str:
        return self.host if self.port in (80, 443) else f"{self.host}:{self.port}"

    @property
    def root(self) -> str:
        return f"{self.scheme}://{self.netloc}{self.path_prefix}"

    def is_internal(self, url: str) -> bool:
        try:
            p = urlsplit(url)
        except ValueError:
            return False
        if p.scheme not in ("http", "https", ""):
            return False
        if (p.hostname or "").lower() not in self.host_variants:
            return False
        path = p.path or "/"
        if self.path_prefix:
            return (path + "/").startswith(self.path_prefix + "/")
        return True

    def canonical(self, url: str) -> str:
        p = urlsplit(url)
        if (p.hostname or "").lower() not in self.host_variants:
            return url
        return urlunsplit((self.scheme, self.netloc, p.path or "/", p.query, ""))

    def relative_path(self, url: str) -> str | None:
        path = unquote(urlsplit(url).path or "/")
        if self.path_prefix:
            if not (path + "/").startswith(self.path_prefix + "/"):
                return None
            path = path[len(self.path_prefix):] or "/"
        return path if path.startswith("/") else "/" + path

    def key(self, url: str) -> str:
        """Dedupe key: install-relative path plus any content-selecting query."""
        rel = self.relative_path(url)
        if rel is None:
            return url
        q = meaningful_query(urlsplit(url).query)
        return rel + ("?" + q if q else "")

    def local_path(self, url: str, content_type: str | None = None) -> str:
        """Workspace-relative file path for this URL.

        Raises PathEscapeError when the URL path would leave the workspace.
        """
        rel = self.relative_path(url)
        if rel is None:
            raise ValueError(f"not an internal URL: {url}")
        q = meaningful_query(urlsplit(url).query)
        ext = self._ext_from_content_type(content_type)

        dirish = rel.endswith("/") or rel == "/"
        path = posixpath.normpath(rel)
        if path == "/":
            path, dirish = "/index.html", True
        elif dirish or "." not in posixpath.basename(path):
            path = path + "/index.html"

        if path.endswith("/index.html") and ext and ext != ".html":
            path = path[: -len(".html")] + ext

        if q:
            d, name = posixpath.split(path)
            stem, suffix = posixpath.splitext(name)
            path = posixpath.join(d, f"{stem}.q-{query_token(q)}{suffix or '.html'}")

        return safe_relative(path)

    @staticmethod
    def _ext_from_content_type(content_type: str | None) -> str | None:
        if not content_type:
            return None
        return CT_EXT.get(content_type.split(";", 1)[0].strip().lower())


def looks_like_html(content_type: str | None, head: bytes = b"") -> bool:
    if content_type:
        ct = content_type.split(";", 1)[0].strip().lower()
        if ct in ("text/html", "application/xhtml+xml"):
            return True
        if ct and not ct.startswith(("text/", "image/", "audio/", "video/",
                                     "application/octet-stream", "font/",
                                     "application/javascript", "text/javascript")):
            return False
    opening = head[:400].lstrip().lower()
    return opening.startswith(b"<!doctype html") or b"<html" in opening


def relative_link(cur_rel_file: str, target_rel_file: str) -> str:
    cur_dir = posixpath.dirname(cur_rel_file) or "."
    return posixpath.relpath(target_rel_file, cur_dir)
