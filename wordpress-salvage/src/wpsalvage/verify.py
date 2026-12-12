"""Integrity checks for a built mirror."""

from __future__ import annotations

import os
import posixpath
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from .errors import WorkspaceError
from .extract import CSS_URL_RE
from .urls import Site

TEXT_EXTS = (".html", ".htm", ".css")


@dataclass
class Verification:
    scanned: int = 0
    pages: int = 0
    broken: list[dict] = field(default_factory=list)
    to_origin: list[dict] = field(default_factory=list)
    expected_absolute: list[dict] = field(default_factory=list)
    external_hosts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "scanned": self.scanned, "pages": self.pages,
            "broken": self.broken, "to_origin": self.to_origin,
            "expected_absolute": len(self.expected_absolute),
            "external_hosts": self.external_hosts,
        }


def _external(ref: str) -> bool:
    return ref.startswith(("http://", "https://", "//", "mailto:", "tel:",
                           "javascript:", "data:", "#"))


def _resolve(rel_file: str, ref: str) -> str | None:
    # A query-only reference (`?page_id=3`) or an empty href stays on the CURRENT
    # document; stripping the query first used to collapse it to "" and the
    # caller then filed a legitimate self-reference as broken.
    raw = ref.split("#", 1)[0]
    if raw.startswith("?"):
        return rel_file
    ref = unquote(raw.split("?", 1)[0])
    if not ref:
        return rel_file
    if ref.startswith("/"):
        joined = posixpath.normpath(ref)
    else:
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(rel_file) or ".", ref))
    if joined.startswith(".."):
        return None
    joined = joined.lstrip("/")
    if ref.endswith("/"):
        joined += "/index.html"
    # `joined` may be "/index.html" for the bare root; without this strip the
    # caller's os.path.join(out_dir, target) treats it as ABSOLUTE and discards
    # out_dir, so a legitimate href="/" is reported broken.
    return joined.lstrip("/")


def _refs(path: str, rel_file: str) -> list[tuple[str, str]]:
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8", "replace")
    out: list[tuple[str, str]] = []
    soup = BeautifulSoup(text, "html.parser")

    base_dir = None
    base_tag = soup.find("base", href=True)
    if base_tag:
        href = base_tag["href"].strip()
        if href.startswith("/"):
            base_dir = posixpath.normpath(href)
        elif not _external(href) and not href.startswith("#"):
            base_dir = posixpath.normpath(
                posixpath.join(posixpath.dirname(rel_file) or ".", href))

    def keep(ref: str) -> str:
        if base_dir is None or ref.startswith(("/", "#")) or _external(ref):
            return ref
        resolved = posixpath.normpath(posixpath.join(base_dir, ref))
        return ref if resolved.startswith("..") else "/" + resolved.lstrip("/")

    for tag in soup.find_all(True):
        name = tag.name.lower()
        rel = " ".join(tag.get("rel") or []).lower()
        attrs: tuple[str, ...] = ()
        if name in ("a", "link"):
            attrs = ("href",)
        elif name in ("script", "img", "source", "iframe", "embed", "video",
                      "audio", "track", "object"):
            attrs = ("src", "data-src", "poster", "data")
        elif name == "meta":
            prop = (tag.get("property") or tag.get("name") or "").lower()
            if prop in ("og:image", "og:image:url", "og:url", "twitter:image",
                        "twitter:image:src", "msapplication-tileimage"):
                attrs = ("content",)
        for attr in attrs:
            value = tag.get(attr)
            if value:
                kind = "canonical" if attr == "href" and "canonical" in rel \
                    else f"{name}[{attr}]"
                out.append((kind, keep(value.strip())))
        for attr in ("srcset", "data-srcset"):
            value = tag.get(attr)
            if value:
                for candidate in value.split(","):
                    bits = candidate.strip().split()
                    if bits:
                        out.append((f"{name}[{attr}]", keep(bits[0])))
        style = tag.get("style")
        if style:
            for m in CSS_URL_RE.finditer(style):
                out.append((f"{name}[style]", keep(m.group(2).strip())))
    for st in soup.find_all("style"):
        for m in CSS_URL_RE.finditer(st.string or ""):
            out.append(("style-block", keep(m.group(2).strip())))
    return out


def run(out_dir: str, site: Site) -> Verification:
    if not os.path.isdir(out_dir):
        raise WorkspaceError(f"mirror not found: {out_dir}",
                             "run the crawl phase first")
    v = Verification()
    marker = site.host.removeprefix("www.")
    external: Counter[str] = Counter()

    for dirpath, _dirs, names in os.walk(out_dir):
        for name in names:
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXTS:
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, out_dir).replace(os.sep, "/")
            if os.path.islink(full):
                v.broken.append({"file": rel, "kind": "symlink", "ref": "?", "target": "?"})
                continue
            v.scanned += 1
            if ext in (".html", ".htm"):
                v.pages += 1
                refs = _refs(full, rel)
            else:
                with open(full, "rb") as fh:
                    css = fh.read().decode("utf-8", "replace")
                refs = [("css:url", m.group(2).strip())
                        for m in CSS_URL_RE.finditer(css)]

            for kind, ref in refs:
                if not ref or ref.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
                    continue
                if _external(ref):
                    if marker in ref:
                        if kind == "canonical" or (kind.startswith("meta[")
                                                   and "content" in kind):
                            v.expected_absolute.append({"file": rel, "ref": ref})
                        else:
                            v.to_origin.append({"file": rel, "kind": kind, "ref": ref})
                    else:
                        external[urlsplit(ref).hostname or ref[:30]] += 1
                    continue
                target = _resolve(rel, ref)
                if target is None or not os.path.isfile(os.path.join(out_dir, target)):
                    v.broken.append({"file": rel, "kind": kind, "ref": ref,
                                     "target": target})

    v.external_hosts = dict(external)
    return v
