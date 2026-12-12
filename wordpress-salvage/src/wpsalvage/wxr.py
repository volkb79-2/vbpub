"""WordPress WXR export: parse, build a content kit, and compare against a crawl."""

from __future__ import annotations

import csv
import json
import os
import posixpath
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from . import log
from .errors import PathEscapeError, WxrError
from .paths import safe_relative, write_bytes

NS = {
    "wp": "http://wordpress.org/export/1.2/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "excerpt": "http://wordpress.org/export/1.2/excerpt/",
}
MAX_WXR_BYTES = 512 << 20

SHORTCODE_RE = re.compile(r"\[(?:/)?([A-Za-z_][A-Za-z0-9_-]*)([\s\]])")
BLOCK_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
TYPO_MAP = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
            "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00a0": " "}


@dataclass
class Post:
    id: str
    type: str
    title: str
    link: str
    slug: str
    status: str
    parent: str
    menu_order: str
    modified: str
    raw_content: str
    excerpt: str
    attachment_url: str = ""
    meta: dict[str, str] = field(default_factory=dict)
    terms: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @property
    def path(self) -> str:
        raw = urlsplit(self.link).path.strip("/") or "index"
        try:
            return safe_relative(raw)
        except PathEscapeError as exc:
            raise WxrError(f"export contains an unsafe permalink: {self.link!r}",
                           "the WXR comes from a site whose URLs cannot be trusted") from exc


@dataclass
class Doc:
    path: str
    base_url: str
    site_title: str
    wxr_version: str
    posts: list[Post] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    terms: list[dict] = field(default_factory=list)

    def by_type(self, *types: str) -> list[Post]:
        return [p for p in self.posts if p.type in types]

    @property
    def attachments(self) -> list[Post]:
        return self.by_type("attachment")

    @property
    def menu_terms(self) -> dict[str, str]:
        return {t.get("slug", "") or t.get("term_slug", ""):
                t.get("name", "") or t.get("term_name", "")
                for t in self.terms
                if (t.get("taxonomy") or t.get("term_taxonomy")) == "nav_menu"}


def parse(path: str) -> Doc:
    if not os.path.exists(path):
        raise WxrError(f"export file not found: {path}",
                       "pass the .xml produced by Tools -> Export")
    if os.path.getsize(path) > MAX_WXR_BYTES:
        raise WxrError(f"export is larger than {MAX_WXR_BYTES // (1 << 20)} MiB",
                       "this is not a WordPress export; refusing to parse it")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise WxrError(f"{path} is not parseable XML: {exc}",
                       "the download may be truncated; re-export") from exc
    channel = root.find("channel")
    if channel is None:
        raise WxrError(f"{path} has no <channel>; not a WXR export")

    def t(elem, tag, default=""):
        found = elem.find(tag, NS)
        return (found.text or default) if found is not None else default

    doc = Doc(path=path, base_url=t(channel, "wp:base_blog_url") or t(channel, "link"),
              site_title=t(channel, "title"), wxr_version=t(channel, "wp:wxr_version") or "1.2")
    doc.authors = [t(a, "wp:author_display_name") or t(a, "wp:author_login")
                   for a in channel.findall("wp:author", NS)]
    for tag in ("wp:category", "wp:tag", "wp:term"):
        for e in channel.findall(tag, NS):
            rec = {child.tag.split("}", 1)[-1].replace("term_", ""): (child.text or "")
                   for child in e}
            doc.terms.append(rec)

    for item in channel.findall("item"):
        meta = {}
        for me in item.findall("wp:postmeta", NS):
            key = t(me, "wp:meta_key")
            if key:
                meta[key] = t(me, "wp:meta_value")
        terms: dict[str, list[str]] = defaultdict(list)
        for cat in item.findall("category"):
            terms[cat.get("domain") or "category"].append(cat.text or "")
        doc.posts.append(Post(
            id=t(item, "wp:post_id"), type=t(item, "wp:post_type"),
            title=t(item, "title"), link=t(item, "link"),
            slug=t(item, "wp:post_name"), status=t(item, "wp:status"),
            parent=t(item, "wp:post_parent"), menu_order=t(item, "wp:menu_order"),
            modified=t(item, "wp:post_modified"),
            raw_content=t(item, "content:encoded"), excerpt=t(item, "excerpt:encoded"),
            attachment_url=t(item, "wp:attachment_url"), meta=meta, terms=terms,
        ))
    log.info("WXR: %d items (%s)", len(doc.posts),
             ", ".join(f"{k}={v}" for k, v in sorted(Counter(p.type for p in doc.posts).items())))
    return doc


def visible_text(html: str) -> str:
    html = BLOCK_COMMENT_RE.sub("", html or "")
    html = re.sub(r"(?i)<(script|style).*?</\1>", "", html, flags=re.DOTALL)
    return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ", strip=True)).strip()


def normalise(text: str) -> str:
    text = SHORTCODE_RE.sub(" ", text or "")
    for bad, good in TYPO_MAP.items():
        text = text.replace(bad, good)
    return re.sub(r"\s+", " ", text).strip()


def shortcodes_in(text: str) -> list[str]:
    return sorted({m.group(1) for m in SHORTCODE_RE.finditer(text or "")})


def export_content(doc: Doc, content_dir: str) -> dict:
    os.makedirs(content_dir, exist_ok=True)
    parents = {p.id: p for p in doc.posts}
    manifest: list[dict] = []

    for post in sorted(doc.by_type("page"), key=lambda p: (p.parent, p.menu_order, p.id)):
        rel = post.path
        html_rel = posixpath.join("pages", rel, "content.html")
        write_bytes(content_dir, html_rel, post.raw_content.encode("utf-8"))
        text_rel = posixpath.join("text", rel.replace("/", "_") + ".txt")
        body = f"{post.title}\n{'=' * len(post.title)}\n\n{visible_text(post.raw_content)}"
        write_bytes(content_dir, text_rel, body.encode("utf-8"))
        parent = parents.get(post.parent)
        manifest.append({
            "id": post.id, "path": rel, "slug": post.slug, "title": post.title,
            "parent_slug": parent.slug if parent else "", "menu_order": post.menu_order,
            "status": post.status, "modified": post.modified,
            "template": post.meta.get("_wp_page_template", ""),
            "shortcodes": shortcodes_in(post.raw_content),
            "original_url": post.link, "body_html": html_rel, "body_text": text_rel,
            "body_bytes": len(post.raw_content),
        })

    write_bytes(content_dir, "manifest.json",
                json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"))
    if manifest:
        rows = [{k: v for k, v in r.items() if k not in ("shortcodes",)}
                for r in manifest]
        for r, src in zip(rows, manifest):
            r["shortcodes"] = ",".join(src["shortcodes"])
        import io as _io
        buf = _io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
        write_bytes(content_dir, "pages.csv", buf.getvalue().encode("utf-8"))

    media = []
    for att in doc.attachments:
        meta = att.meta.get("_wp_attachment_metadata", "")
        width = re.search(r"<key>width</key>\s*<int>(\d+)</int>", meta)
        height = re.search(r"<key>height</key>\s*<int>(\d+)</int>", meta)
        media.append({
            "id": att.id,
            "file": posixpath.basename(att.meta.get("_wp_attached_file", "")
                                       or urlsplit(att.attachment_url).path),
            "source_url": att.attachment_url, "title": att.title,
            "alt": att.meta.get("_wp_attachment_image_alt", ""),
            "width": int(width.group(1)) if width else None,
            "height": int(height.group(1)) if height else None,
        })
    write_bytes(content_dir, "media.json",
                json.dumps(media, indent=2, ensure_ascii=False).encode("utf-8"))

    menus = {}
    for slug, name in doc.menu_terms.items():
        items = sorted([p for p in doc.by_type("nav_menu_item") if name in p.terms.get("nav_menu", [])],
                       key=lambda p: p.menu_order)
        if items:
            menus[slug or name] = {"name": name, "items": [
                {"title": i.title, "url": i.meta.get("_menu_item_url") or i.link,
                 "type": i.meta.get("_menu_item_type", ""),
                 "parent": i.meta.get("_menu_item_menu_item_parent", ""),
                 "order": i.menu_order} for i in items]}
    write_bytes(content_dir, "nav.json",
                json.dumps(menus, indent=2, ensure_ascii=False).encode("utf-8"))

    return {"pages": len(manifest), "media": len(media), "menus": len(menus)}


def compare(doc: Doc, manifest: dict[str, dict], raw_dir: str,
            site_prefix: str = "") -> dict:
    """Compare the export against the crawl manifest, by identity and on disk."""
    stored = {entry.get("path") for entry in manifest.values() if entry.get("path")}

    def mirrored(link: str) -> bool:
        path = urlsplit(link).path
        if site_prefix and path.startswith(site_prefix):
            path = path[len(site_prefix):]
        rel = path.lstrip("/")
        if not rel:
            rel = "index.html"
        candidates = {rel, rel.rstrip("/") + "/index.html" if rel else rel}
        for c in candidates:
            if c in stored:
                return True
        return False

    pages = doc.by_type("page")
    posts = doc.by_type("post")
    attachments = doc.attachments

    missing_pages = [p for p in pages if not mirrored(p.link)]
    missing_media = [a for a in attachments if a.attachment_url and not mirrored(a.attachment_url)]
    non_public = [p for p in doc.posts
                  if p.type in ("page", "post") and p.status != "publish"]

    return {
        "pages_in_export": len(pages),
        "posts_in_export": len(posts),
        "attachments_in_export": len(attachments),
        "menus_in_export": len(doc.menu_terms),
        "files_in_crawl": len(stored),
        "missing_pages": [{"title": p.title, "url": p.link} for p in missing_pages],
        "missing_media": [{"title": a.title, "url": a.attachment_url} for a in missing_media],
        "non_public_items": [{"title": p.title, "status": p.status, "type": p.type}
                             for p in non_public],
        "complete": not (missing_pages or missing_media or non_public or posts),
    }
