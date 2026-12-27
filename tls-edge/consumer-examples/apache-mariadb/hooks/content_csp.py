#!/usr/bin/env python3
"""Host-side content CSP scanner for apache-mariadb.

Scans the host-side webroot (``vol-web-html``) and derives a conservative
Content-Security-Policy from the content actually present, instead of a policy
committed to the stack. The result is recorded at ``configure`` time in
``.ciu/apache-mariadb/run/csp.env`` (``CSP=<value>`` and ``EXPORTED_AT=<ts>``,
mode 0600) and exported by ``bootstrap.sh`` as ``APACHE_MARIADB_CSP`` for
every template render. With no content and no recorded ``csp.env`` the Apache
template renders its strict generic default.

Scanning rules
--------------

* Text files only, capped at 2 MiB each: ``.html .htm .css .js .mjs .json
  .xml .svg .php .txt``. Binary files are skipped. Symlinks are never followed.
  ``.git`` and dot-directories (except ``.well-known``) are skipped.
* Exact resource attributes are classified into their directive:
  ``<script src>`` -> ``script-src``; ``<link rel=stylesheet>``, ``@import`` and
  preload ``as=style`` -> ``style-src``; ``<img src/srcset>``,
  ``<source srcset>``, CSS ``url()`` outside ``@font-face`` (including the CSS
  ``style=`` attribute), ``<link rel=icon>``,
  ``<meta property="og:image">``, ``<video poster>`` and SVG
  ``<image href/xlink:href>`` -> ``img-src``; ``@font-face`` URLs, font-file
  URLs and preload ``as=font`` -> ``font-src``; ``<iframe src>``,
  ``<embed src>``, ``<frame src>`` and ``<object data>`` -> ``frame-src``;
  ``<video/audio/track src>`` and ``<source src>`` when it is not an image
  -> ``media-src``; ``ws://`` / ``wss://`` literals and URLs found in fetch /
  XHR / axios / ajax / WebSocket / EventSource / sendBeacon /
  ``createClient(...)`` (any quote form) / PHP cURL calls -> ``connect-src``.
* Runtime-injected resources written in inline/script code are recognised:
  a URL literal assigned to ``src`` (``.src=``, ``setAttribute('src', ...)``
  or ``src:``) on an element created with ``createElement('script')`` or
  ``createElement('iframe'/'frame')``, and a ``<script src=...>`` or
  ``<iframe ... src=...>`` tag string inside script code, are classified as
  ``script-src`` or ``frame-src`` respectively. Single, double and backtick
  template-literal quotes are accepted. ``import()``/``importScripts()``
  URLs are ``script-src``. Non-JavaScript ``<script type>`` data blocks
  (``application/ld+json``, ``application/json``, ``text/template``, ...)
  contribute neither ``'unsafe-inline'`` nor origins. A plain URL literal in
  script code (inline or external) is classified only by its asset extension
  (``.js``/``.mjs`` -> ``script-src``, ``.css`` -> ``style-src``, image ->
  ``img-src``, font -> ``font-src``, media -> ``media-src``); a
  protocol-relative ``//host/...`` literal follows the same rule with an
  ``https`` origin. A ``javascript:`` link on ``<a>``/``<area>`` counts as
  inline script.
* Plain text is never swept for URL literals: ``.json`` produces no origins,
  and ``.txt``/``.xml`` only when they contain an actual asset tag
  (``<script>``, ``<link>`` or ``<img>``), so license text and sitemap ``<loc>``
  URLs never enter the policy. ``.svg`` is scanned as markup, and ``.php``
  files are scanned for raw markup tags too, so a tag emitted from PHP code
  still contributes its origin.
* Protocol-relative ``//host`` URLs in HTML attributes are treated as
  ``https://host``. Only concrete origins (``scheme://host[:port]``) are
  emitted, one per directive, deduplicated and sorted. A leading ``*.`` is
  kept only when the source text itself used a wildcard. Origins are never
  invented.
* The site's own hosts (``--own-host`` repeated, plus every host in
  ``--domains``) are excluded from every directive: ``'self'`` covers the same
  origin, so an absolute link to a configured host is not repeated.
* ``'unsafe-inline'`` is added to ``script-src`` only when a non-empty inline
  ``<script>`` block without ``src`` (or a ``javascript:`` link) or an inline
  ``on*=`` attribute exists,
  and to ``style-src`` only when a non-empty ``<style>`` block or a non-empty
  ``style=`` attribute exists. ``data:`` is added to ``img-src`` only when a
  ``data:image/...`` occurrence exists in scanned markup/script/style content,
  and to ``font-src`` only when a data font occurrence exists.
* Directive order: ``default-src 'self'`` first, then (only when they carry
  sources beyond ``'self'``) ``script-src``, ``style-src``, ``img-src``,
  ``font-src``, ``frame-src``, ``connect-src``, ``media-src``, and always the
  fixed tail ``form-action 'self'; frame-ancestors 'none'; base-uri 'none';
  object-src 'none'``.

CLI::

    content_csp.py --root DIR [--own-host HOST ...] [--domains "a b"]
                   [--format csp|report|json] [--write FILE] [--report FILE]
    content_csp.py --read-env FILE

``--write FILE`` writes ``CSP=...`` / ``EXPORTED_AT=...`` (mode 0600) and a
report ``csp-report.txt`` beside it (or at ``--report FILE`` when given).
``--read-env FILE`` validates a recorded env file and prints its CSP value.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

TEXT_SUFFIXES = frozenset({
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".xml", ".svg", ".php", ".txt",
})
MARKUP_SUFFIXES = frozenset({".html", ".htm", ".svg", ".php"})
ASSET_TAG_RE = re.compile(r"<\s*(?:script|link|img)\b", re.I)
MAX_FILE_BYTES = 2 * 1024 * 1024

CSP_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
DIRECTIVE_ORDER = (
    "script-src", "style-src", "img-src", "font-src", "frame-src", "connect-src", "media-src",
)
_FONT_EXTENSIONS = (".woff", ".woff2", ".ttf", ".otf", ".eot")
_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".avif")
_MEDIA_EXTENSIONS = (".mp4", ".webm", ".ogg", ".mp3", ".wav", ".m4a", ".m3u8", ".mov", ".oga")

_ORIGIN_RE = re.compile(r"^(?:(?P<scheme>https?|wss?)://|//)(?P<authority>[^/?#\s]+)", re.I)
_HOST_RE = re.compile(
    r"(?:\*\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*"
)
_EXT_URL_RE = re.compile(r"(?:(?:https?|wss?):)?//[^\s\"'`<>\\]+", re.I)
_WS_RE = re.compile(r"\bwss?://[^\s\"'`<>()\\]+", re.I)
_DATA_IMG_RE = re.compile(r"data:image/[a-z0-9.+-]+", re.I)
_DATA_FONT_RE = re.compile(
    r"data:(?:font/|application/(?:x-)?font|application/vnd\.ms-fontobject)", re.I
)
_TAG_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9:-]*)((?:\"[^\"]*\"|'[^']*'|[^>\"'])*)>", re.S)
_ATTR_RE = re.compile(
    r"([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))", re.S
)
_SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)(?:</script\s*>|\Z)", re.I | re.S)
_STYLE_BLOCK_RE = re.compile(r"<style\b([^>]*)>(.*?)</style\s*>", re.I | re.S)
_CSS_IMPORT_RE = re.compile(
    r"@import\s+(?:url\(\s*)?[\"']?([^\"')\s;]+)", re.I
)
_FONT_FACE_RE = re.compile(r"@font-face\s*\{([^}]*)\}", re.I | re.S)
_CSS_URL_RE = re.compile(
    r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)\"'\s]+))\s*\)", re.I
)
_API_PATTERNS = (
    re.compile(r"\bfetch\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\baxios(?:\.[a-z]+)?\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\bnew\s+WebSocket\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\.open\s*\(\s*['\"][A-Za-z]+['\"]\s*,\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\bsendBeacon\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\bnew\s+EventSource\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\.ajax\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
    re.compile(r"\bcurl_init\s*\(\s*['\"]([^'\"]+)", re.I),
    re.compile(r"\bCURLOPT_URL\s*(?:=>|,)\s*['\"]([^'\"]+)", re.I),
    re.compile(r"\bcurl_setopt\s*\([^;,\n]+,\s*CURLOPT_URL\s*,\s*['\"]([^'\"]+)", re.I),
    re.compile(r"\bcreateClient\s*\(\s*[`'\"]([^`'\"\s]+)", re.I),
)
_CREATE_ELEMENT_RE = re.compile(
    r"createElement\s*\(\s*['\"`](?P<tag>script|iframe|frame)['\"`]\s*\)", re.I
)
_TAG_SRC_PREFIX_RE = re.compile(
    r"<\s*(?P<tag>script|iframe|frame|img)\b[^<>]*\bsrc\s*=\s*[\"'`]?\s*$", re.I
)
_TAG_DIRECTIVES = {
    "script": "script-src",
    "iframe": "frame-src",
    "frame": "frame-src",
    "img": "img-src",
}
_SRC_ASSIGN_RE = re.compile(
    r"(?:(?P<obj>[A-Za-z_$][\w$]*)\s*\.\s*(?:src\s*=|setAttribute\s*\(\s*['\"`]src['\"`]\s*,)"
    r"|(?P<direct>createElement\s*\(\s*['\"`](?P<tag>script|iframe|frame)['\"`]\s*\)\s*\."
    r"\s*(?:src\s*=|setAttribute\s*\(\s*['\"`]src['\"`]\s*,))"
    r"|(?P<objlit>\bsrc\s*:))",
    re.I,
)
_CONNECT_CONTEXT_RE = re.compile(
    r"(?:fetch|xmlhttprequest|\.open\s*\(|websocket|eventsource|sendbeacon|axios|\.ajax)\s*[\(\.]?",
    re.I,
)
_IMPORT_CONTEXT_RE = re.compile(
    r"(?:importscripts?\s*\(|(?<![\w$])import\s*\()\s*['\"`]?\s*$", re.I
)


def origin_of(url: str) -> str | None:
    """Return the concrete origin (``scheme://host[:port]``) of an external URL.

    Protocol-relative ``//host/...`` is treated as ``https://host/...``. The
    returned origin may carry a leading ``*.`` when the URL itself did. Returns
    ``None`` for relative URLs, ``data:`` URIs and malformed authorities.
    """
    if not isinstance(url, str):
        return None
    match = _ORIGIN_RE.match(url.strip())
    if match is None:
        return None
    scheme = (match.group("scheme") or "https").lower()
    authority = match.group("authority").rsplit("@", 1)[-1]
    if authority.startswith("["):
        return None
    host, sep, port = authority.partition(":")
    host = host.lower().rstrip(".")
    if sep and port and not port.isdigit():
        return None
    if not host or _HOST_RE.fullmatch(host) is None:
        return None
    if port and not (
        (scheme == "http" and port == "80") or (scheme in ("https", "wss") and port == "443")
    ):
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


def host_of(origin: str) -> str:
    """The host portion of an origin (no scheme, no port), lower-cased."""
    body = origin.split("://", 1)[-1]
    body = body.rsplit("@", 1)[-1]
    return body.split(":", 1)[0].rstrip(".").lower()


def is_own_origin(origin: str, own_hosts: set[str]) -> bool:
    """True when the origin addresses one of the configured own hosts."""
    host = host_of(origin)
    if host.startswith("*."):
        host = host[2:]
    return host in own_hosts


def _clean_url(value: str) -> str:
    token = value.strip()
    if not token:
        return ""
    return token.rstrip("),;")


def _urls_in_value(value: str, *, srcset: bool = False) -> list[str]:
    """Extract external URL tokens from an HTML attribute value."""
    urls: list[str] = []
    chunks = value.split(",") if srcset else [value]
    for chunk in chunks:
        candidate = chunk.strip()
        if srcset and candidate:
            candidate = candidate.split()[0]
        if not candidate:
            continue
        if candidate.lower().startswith("data:"):
            urls.append(candidate)
            continue
        match = _EXT_URL_RE.search(candidate)
        if match:
            urls.append(_clean_url(match.group(0)))
    return urls


def _parse_attrs(raw: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for match in _ATTR_RE.finditer(raw):
        name = match.group(1).lower()
        value = match.group(2)
        if value is None:
            value = match.group(3)
        if value is None:
            value = match.group(4) or ""
        attrs[name] = value
    return attrs


@dataclass
class Findings:
    """Everything the scanner found in one webroot."""

    directives: dict[str, dict[str, set[str]]] = field(
        default_factory=lambda: {name: {} for name in DIRECTIVE_ORDER}
    )
    inline_script: bool = False
    inline_style: bool = False
    data_img: bool = False
    data_font: bool = False
    files_scanned: int = 0
    root: str = ""

    def add(self, directive: str, origin: str | None, rel: str, own_hosts: set[str]) -> None:
        if not origin or is_own_origin(origin, own_hosts):
            return
        bucket = self.directives.setdefault(directive, {})
        bucket.setdefault(origin, set()).add(rel)


def _parse_own_hosts(own_hosts: object, domains: object) -> set[str]:
    hosts: set[str] = set()

    def _consume(value: object) -> None:
        if value is None:
            return
        if isinstance(value, str):
            items = re.split(r"[,\s]+", value)
        else:
            items = list(value)  # type: ignore[arg-type]
        for item in items:
            if not isinstance(item, str):
                continue
            host = item.strip().lower().rstrip(".")
            if host:
                hosts.add(host)

    _consume(own_hosts)
    _consume(domains)
    return hosts


def _skip_dir(name: str) -> bool:
    if name == ".git":
        return True
    return name.startswith(".") and name != ".well-known"


def _is_font_url(url: str) -> bool:
    path = url.split("?", 1)[0].split("#", 1)[0].lower()
    return path.endswith(_FONT_EXTENSIONS)


def _classify_by_extension(url: str) -> str:
    """Classify a URL literal by its asset extension, else none.

    The ``connect-src`` return is a sentinel for "no asset extension": callers
    skip a bare literal rather than treating it as a connection.
    """
    path = urlsplit(url).path.lower()
    if path.endswith(_FONT_EXTENSIONS):
        return "font-src"
    if path.endswith(_IMAGE_EXTENSIONS):
        return "img-src"
    if path.endswith(_MEDIA_EXTENSIONS):
        return "media-src"
    if path.endswith((".js", ".mjs")):
        return "script-src"
    if path.endswith(".css"):
        return "style-src"
    return "connect-src"


def _is_js_script_type(raw_type: str) -> bool:
    """True when a ``<script>`` type attribute names executable JavaScript.

    An absent/empty type, ``module`` and any MIME type ending in
    ``javascript`` or ``ecmascript`` execute; data blocks such as
    ``application/ld+json``, ``application/json`` or ``text/template`` do not.
    """
    value = (raw_type or "").split(";", 1)[0].strip().lower()
    if not value or value == "module":
        return True
    return value.endswith(("javascript", "ecmascript"))


def _script_blocks(text: str) -> list[tuple[int, int, int, bool, str, str]]:
    """Return ``(block_start, body_start, block_end, is_js, attrs_raw, body)``.

    A block whose ``type`` does not name executable JavaScript is a data span
    running from the ``<script`` open through the closing ``</script>`` (or to
    the end of the text when unclosed, conservatively).
    """
    blocks = []
    for match in _SCRIPT_BLOCK_RE.finditer(text):
        attrs_raw = match.group(1)
        attrs = _parse_attrs(attrs_raw)
        is_js = _is_js_script_type(attrs.get("type", ""))
        blocks.append(
            (match.start(), match.start(2), match.end(), is_js, attrs_raw, match.group(2))
        )
    return blocks


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def _mask_spans(text: str, spans: list[tuple[int, int]]) -> str:
    """Replace the given ``(start, end)`` spans with spaces, preserving length."""
    if not spans:
        return text
    parts: list[str] = []
    cursor = 0
    for start, end in sorted(spans):
        start = max(cursor, min(start, len(text)))
        end = min(max(end, start), len(text))
        if start > cursor:
            parts.append(text[cursor:start])
        parts.append(" " * (end - start))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def _non_js_script_spans(text: str) -> list[tuple[int, int]]:
    return [
        (start, end)
        for start, _body_start, end, is_js, _attrs, _body in _script_blocks(text)
        if not is_js
    ]


def _element_tag_for_var(text: str, before_pos: int, obj: str) -> str | None:
    pattern = re.compile(
        r"\b" + re.escape(obj)
        + r"\s*=\s*(?:[A-Za-z_$][\w$]*\s*\.\s*)*createElement\s*\(\s*"
        + r"['\"`](script|iframe|frame)['\"`]\s*\)",
        re.I,
    )
    start = max(0, before_pos - 1200)
    last = None
    for match in pattern.finditer(text, start, before_pos):
        last = match
    return last.group(1).lower() if last is not None else None


def _runtime_url_directive(text: str, start: int) -> str | None:
    prefix = text[max(0, start - 240):start]
    tag_match = _TAG_SRC_PREFIX_RE.search(prefix)
    if tag_match is not None:
        return _TAG_DIRECTIVES.get(tag_match.group("tag").lower())
    assign_match = None
    for match in _SRC_ASSIGN_RE.finditer(prefix):
        assign_match = match
    if assign_match is None:
        return None
    if any(char in prefix[assign_match.end():] for char in ";{}"):
        return None
    direct_tag = assign_match.group("tag")
    if direct_tag:
        return _TAG_DIRECTIVES.get(direct_tag.lower())
    if assign_match.group("objlit"):
        window = text[max(0, start - 400):start]
        creations = list(_CREATE_ELEMENT_RE.finditer(window))
        if creations:
            return _TAG_DIRECTIVES.get(creations[-1].group("tag").lower())
        return None
    obj = assign_match.group("obj")
    if obj:
        base = max(0, start - 240)
        tag = _element_tag_for_var(text, base + assign_match.start(), obj)
        if tag:
            return _TAG_DIRECTIVES.get(tag)
    return None


def _scan_css(text: str, rel: str, findings: Findings, own_hosts: set[str]) -> None:
    import_spans = []
    for match in _CSS_IMPORT_RE.finditer(text):
        import_spans.append((match.start(), match.end()))
        url = _clean_url(match.group(1))
        findings.add("style-src", origin_of(url), rel, own_hosts)

    def _font_face_urls(block_text: str) -> None:
        for url_match in _CSS_URL_RE.finditer(block_text):
            raw = next(g for g in url_match.groups() if g is not None)
            findings.add("font-src", origin_of(raw), rel, own_hosts)

    font_spans = [(m.start(), m.end()) for m in _FONT_FACE_RE.finditer(text)]
    for match in _FONT_FACE_RE.finditer(text):
        _font_face_urls(match.group(1))
    masked = _mask_spans(text, font_spans)
    for match in _CSS_URL_RE.finditer(masked):
        if _in_spans(match.start(), import_spans):
            continue
        raw = next(g for g in match.groups() if g is not None)
        url = _clean_url(raw)
        directive = "font-src" if _is_font_url(url) else "img-src"
        findings.add(directive, origin_of(url), rel, own_hosts)


def _scan_markup(text: str, rel: str, findings: Findings, own_hosts: set[str]) -> None:
    blocks = _script_blocks(text)
    non_js_spans = [
        (start, end)
        for start, _body_start, end, is_js, _attrs, _body in blocks
        if not is_js
    ]
    # Raw markup tags never come from a <script> block body: JS bodies are
    # scanned as code below, and non-JS <script type> data blocks are ignored
    # completely (neither 'unsafe-inline' nor origins). The opening JS tag
    # itself stays outside its body span so <script src> is still read.
    raw_exclude_spans = non_js_spans + [
        (body_start, end)
        for _start, body_start, end, is_js, _attrs, _body in blocks
        if is_js
    ]
    for _start, _body_start, _end, is_js, attrs_raw, body in blocks:
        if not is_js:
            continue
        attrs = _parse_attrs(attrs_raw)
        if "src" not in attrs and body.strip():
            findings.inline_script = True
        _scan_code_context(
            text=body, rel=rel, findings=findings, own_hosts=own_hosts,
            js_literals=True,
        )
    for match in _STYLE_BLOCK_RE.finditer(text):
        if _in_spans(match.start(), raw_exclude_spans):
            continue
        if match.group(2).strip():
            findings.inline_style = True
        _scan_css(match.group(2), rel, findings, own_hosts)

    for match in _TAG_RE.finditer(text):
        if match.group(1) or _in_spans(match.start(), raw_exclude_spans):
            continue
        tag = match.group(2).lower()
        attrs = _parse_attrs(match.group(3))
        if any(
            key.startswith("on") and len(key) > 2 and value.strip()
            for key, value in attrs.items()
        ):
            findings.inline_script = True
        if attrs.get("style", "").strip():
            findings.inline_style = True
            _scan_css(attrs["style"], rel, findings, own_hosts)
        if tag == "script":
            for url in _urls_in_value(attrs.get("src", "")):
                findings.add("script-src", origin_of(url), rel, own_hosts)
        elif tag == "link":
            _scan_link(attrs, rel, findings, own_hosts)
        elif tag == "img":
            for url in _urls_in_value(attrs.get("src", "")):
                findings.add("img-src", origin_of(url), rel, own_hosts)
            for url in _urls_in_value(attrs.get("srcset", ""), srcset=True):
                findings.add("img-src", origin_of(url), rel, own_hosts)
        elif tag == "source":
            for url in _urls_in_value(attrs.get("srcset", ""), srcset=True):
                findings.add("img-src", origin_of(url), rel, own_hosts)
            for url in _urls_in_value(attrs.get("src", "")):
                url_type = attrs.get("type", "").lower()
                path = urlsplit(url).path.lower()
                directive = (
                    "img-src"
                    if path.endswith(_IMAGE_EXTENSIONS) or url_type.startswith("image/")
                    else "media-src"
                )
                findings.add(directive, origin_of(url), rel, own_hosts)
        elif tag in ("video", "audio", "track"):
            for url in _urls_in_value(attrs.get("src", "")):
                findings.add("media-src", origin_of(url), rel, own_hosts)
            if tag == "video":
                for url in _urls_in_value(attrs.get("poster", "")):
                    findings.add("img-src", origin_of(url), rel, own_hosts)
        elif tag in ("iframe", "embed", "frame"):
            for url in _urls_in_value(attrs.get("src", "")):
                findings.add("frame-src", origin_of(url), rel, own_hosts)
        elif tag == "object":
            for url in _urls_in_value(attrs.get("data", "")):
                findings.add("frame-src", origin_of(url), rel, own_hosts)
        elif tag == "meta":
            key = (attrs.get("property", "") or attrs.get("name", "")).lower()
            if key in ("og:image", "og:image:url", "twitter:image"):
                for url in _urls_in_value(attrs.get("content", "")):
                    findings.add("img-src", origin_of(url), rel, own_hosts)
        elif tag == "input" and attrs.get("type", "").lower() == "image":
            for url in _urls_in_value(attrs.get("src", "")):
                findings.add("img-src", origin_of(url), rel, own_hosts)
        elif tag in ("a", "area") and attrs.get("href", "").strip().lower().startswith("javascript:"):
            findings.inline_script = True
        elif tag == "image":
            href = attrs.get("href") or attrs.get("xlink:href")
            if href:
                for url in _urls_in_value(href):
                    findings.add("img-src", origin_of(url), rel, own_hosts)


def _scan_link(
    attrs: dict[str, str], rel: str, findings: Findings, own_hosts: set[str]
) -> None:
    link_rel = attrs.get("rel", "").lower().split()
    href = attrs.get("href", "")
    as_value = attrs.get("as", "").lower()
    directive: str | None = None
    if "stylesheet" in link_rel:
        directive = "style-src"
    elif any(token in link_rel for token in ("icon", "apple-touch-icon", "shortcut", "mask-icon")):
        directive = "img-src"
    elif "modulepreload" in link_rel:
        directive = "script-src"
    elif "preload" in link_rel:
        directive = {
            "script": "script-src",
            "style": "style-src",
            "font": "font-src",
            "image": "img-src",
            "audio": "media-src",
            "video": "media-src",
            "track": "media-src",
            "fetch": "connect-src",
            "document": "frame-src",
        }.get(as_value)
    if directive is None:
        return
    for url in _urls_in_value(href):
        findings.add(directive, origin_of(url), rel, own_hosts)


def _scan_code_context(
    text: str, rel: str, findings: Findings, own_hosts: set[str], *,
    js_literals: bool = False,
) -> None:
    for entry in _API_PATTERNS:
        for match in entry.finditer(text):
            url = _clean_url(match.group(1))
            findings.add("connect-src", origin_of(url), rel, own_hosts)
    for match in _WS_RE.finditer(text):
        url = _clean_url(match.group(0))
        findings.add("connect-src", origin_of(url), rel, own_hosts)
    for match in _EXT_URL_RE.finditer(text):
        url = _clean_url(match.group(0))
        directive = _runtime_url_directive(text, match.start())
        if directive is not None:
            findings.add(directive, origin_of(url), rel, own_hosts)
            continue
        if not js_literals:
            continue
        if url.lower().startswith(("ws://", "wss://")):
            continue
        before = text[max(0, match.start() - 140):match.start()]
        if _IMPORT_CONTEXT_RE.search(before):
            findings.add("script-src", origin_of(url), rel, own_hosts)
            continue
        if _CONNECT_CONTEXT_RE.search(before[-80:]):
            continue
        literal_directive = _classify_by_extension(url)
        if literal_directive == "connect-src":
            continue
        findings.add(literal_directive, origin_of(url), rel, own_hosts)


def _scan_file(text: str, suffix: str, rel: str, findings: Findings, own_hosts: set[str]) -> None:
    if suffix == ".json":
        return
    text_only = suffix in (".txt", ".xml")
    if text_only and ASSET_TAG_RE.search(text) is None:
        return
    if _DATA_IMG_RE.search(text):
        findings.data_img = True
    if _DATA_FONT_RE.search(text):
        findings.data_font = True
    if suffix == ".css":
        _scan_css(text, rel, findings, own_hosts)
        _scan_code_context(text, rel, findings, own_hosts)
    elif suffix in (".js", ".mjs"):
        _scan_code_context(text, rel, findings, own_hosts, js_literals=True)
    elif suffix in MARKUP_SUFFIXES:
        _scan_markup(text, rel, findings, own_hosts)
        _scan_code_context(
            _mask_spans(text, _non_js_script_spans(text)), rel, findings, own_hosts
        )
    elif text_only:
        # Asset tag present: scan the markup tags, never sweep XML/TXT text.
        _scan_markup(text, rel, findings, own_hosts)
        return
    else:
        return


def scan(
    root: os.PathLike[str] | str,
    own_hosts: object = None,
    domains: object = None,
) -> Findings:
    """Scan ``root`` and return its :class:`Findings`.

    Raises ``ValueError`` when ``root`` is missing, not a directory or
    unreadable.
    """
    root_path = Path(root)
    if not root_path.exists() or not root_path.is_dir():
        raise ValueError(f"content root {str(root_path)!r} does not exist or is not a directory")
    try:
        with os.scandir(root_path):
            pass
    except OSError as exc:
        raise ValueError(f"content root {str(root_path)!r} is not readable: {exc}") from exc
    findings = Findings(root=str(root_path))
    own = _parse_own_hosts(own_hosts, domains)
    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not _skip_dir(name))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            findings.files_scanned += 1
            rel = path.relative_to(root_path).as_posix()
            _scan_file(text, path.suffix.lower(), rel, findings, own)
    return findings


def policy_from(findings: Findings) -> str:
    """Render the CSP string for a :class:`Findings`."""
    parts = ["default-src 'self'"]
    for directive in DIRECTIVE_ORDER:
        tokens: list[str] = []
        if directive == "script-src" and findings.inline_script:
            tokens.append("'unsafe-inline'")
        if directive == "style-src" and findings.inline_style:
            tokens.append("'unsafe-inline'")
        if directive == "img-src" and findings.data_img:
            tokens.append("data:")
        if directive == "font-src" and findings.data_font:
            tokens.append("data:")
        tokens.extend(sorted(findings.directives.get(directive, {})))
        if tokens:
            parts.append(f"{directive} 'self' " + " ".join(tokens))
    parts.append(CSP_TAIL)
    return "; ".join(parts)


def validate_csp(value: str) -> str:
    """Validate a generated CSP value and return it.

    The value is rendered inside a quoted Apache directive and a Jinja
    template, so quotes, CR/LF, backslash, ``$``, Jinja delimiters and control
    characters are refused. It must start with ``default-src 'self'`` and end
    with the non-negotiable tail.
    """
    if not isinstance(value, str) or not value:
        raise ValueError("CSP value is empty")
    for char, label in (
        ('"', 'a double quote'),
        ("\r", "a carriage return"),
        ("\n", "a newline"),
        ("\\", "a backslash"),
        ("$", "a dollar sign"),
        ("{{", "the Jinja opener '{{'"),
        ("{%", "the Jinja opener '{%'"),
        ("{#", "the Jinja opener '{#'"),
    ):
        if char in value:
            raise ValueError(f"CSP value contains {label}")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("CSP value contains a control character")
    if not value.startswith("default-src 'self'"):
        raise ValueError("CSP value must start with \"default-src 'self'\"")
    if not value.endswith("; " + CSP_TAIL):
        raise ValueError(
            "CSP value must end with the fixed tail: " + CSP_TAIL
        )
    return value


def report_text(findings: Findings, policy: str) -> str:
    """Human-readable report: what was found per directive and its files."""
    lines = [
        "content CSP report",
        f"root: {findings.root}",
        f"files scanned: {findings.files_scanned}",
        f"inline script: {'yes' if findings.inline_script else 'no'}",
        f"inline style: {'yes' if findings.inline_style else 'no'}",
        f"data:image: {'yes' if findings.data_img else 'no'}",
        f"data font: {'yes' if findings.data_font else 'no'}",
        f"policy: {policy}",
        "directives:",
    ]
    any_origin = False
    for directive in DIRECTIVE_ORDER:
        origins = findings.directives.get(directive, {})
        if not origins:
            continue
        any_origin = True
        lines.append(f"  {directive}:")
        for origin in sorted(origins):
            files = ", ".join(sorted(origins[origin]))
            lines.append(f"    {origin}  (files: {files})")
    if not any_origin:
        lines.append("  (no external origins found)")
    return "\n".join(lines) + "\n"


def findings_json(findings: Findings, policy: str) -> str:
    """JSON report with per-origin directives and example files."""
    payload = {
        "root": findings.root,
        "csp": policy,
        "files_scanned": findings.files_scanned,
        "inline_script": findings.inline_script,
        "inline_style": findings.inline_style,
        "data_img": findings.data_img,
        "data_font": findings.data_font,
        "directives": {
            directive: {
                origin: sorted(files)
                for origin, files in sorted(findings.directives.get(directive, {}).items())
            }
            for directive in DIRECTIVE_ORDER
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def write_env(path: os.PathLike[str] | str, policy: str) -> None:
    """Write ``CSP=<policy>`` and ``EXPORTED_AT=<ts>`` to ``path`` (mode 0600)."""
    value = validate_csp(policy)
    target = Path(path)
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = f"CSP={value}\nEXPORTED_AT={stamp}\n".encode("utf-8")
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, data)
    finally:
        os.close(fd)


def read_env(path: os.PathLike[str] | str) -> str:
    """Read and validate the ``CSP=`` value from a recorded env file."""
    target = Path(path)
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"cannot read {str(target)!r}: {exc}") from exc
    value = None
    for line in lines:
        if line.startswith("CSP="):
            value = line[len("CSP="):]
            break
    if value is None:
        raise ValueError(f"{str(target)!r} carries no CSP= line")
    return validate_csp(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="derive a CSP from webroot content")
    parser.add_argument("--root", help="webroot directory to scan")
    parser.add_argument("--own-host", action="append", default=[], help="own hostname to exclude")
    parser.add_argument("--domains", default="", help="configured domain set (space/comma separated)")
    parser.add_argument("--format", choices=("csp", "report", "json"), default="csp")
    parser.add_argument("--write", help="write CSP=.../EXPORTED_AT=... to this env file (0600)")
    parser.add_argument("--report", help="write the human-readable report to this file")
    parser.add_argument("--read-env", help="validate a recorded env file and print its CSP value")
    args = parser.parse_args(argv)

    if args.read_env:
        try:
            print(read_env(args.read_env))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    if not args.root:
        print("content_csp: --root is required (or --read-env FILE)", file=sys.stderr)
        return 2
    try:
        findings = scan(args.root, own_hosts=args.own_host, domains=args.domains)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    policy = validate_csp(policy_from(findings))
    report = report_text(findings, policy)
    if args.write:
        try:
            write_env(args.write, policy)
        except (ValueError, OSError) as exc:
            print(f"content_csp: cannot write {args.write}: {exc}", file=sys.stderr)
            return 2
    report_path = args.report
    if report_path is None and args.write:
        report_path = str(Path(args.write).parent / "csp-report.txt")
    if report_path:
        try:
            Path(report_path).write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"content_csp: cannot write report {report_path}: {exc}", file=sys.stderr)
            return 2
    if args.format == "csp":
        print(policy)
    elif args.format == "report":
        sys.stdout.write(report)
    else:
        sys.stdout.write(findings_json(findings, policy))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
