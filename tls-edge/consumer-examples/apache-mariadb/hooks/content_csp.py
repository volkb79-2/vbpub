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
  inline script, and every non-empty ``on*=`` attribute value or
  ``javascript:`` link body is scanned as JS code with the same classification
  rules as an inline script body.
* Plain text is never swept for URL literals: ``.json`` produces no origins,
  and ``.txt``/``.xml`` only when they contain an actual asset tag
  (``<script>``, ``<link>`` or ``<img>``), so license text and sitemap ``<loc>``
  URLs never enter the policy. ``.svg`` is scanned as markup, and ``.php``
  files are scanned by the same ``_tokenize_markup(..., php=True)`` tokenizer
  after normalising PHP string escapes ``\\"``/``\\'`` to ``"``/``'`` (a
  documented approximation), so a tag, inline handler or API call emitted from
  PHP code contributes as it would in markup.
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
  ``data:image/...`` occurrence exists in active scanned content (outside
  comments, CDATA, declarations and non-JS ``<script type>`` blocks; ``.css``,
  ``.js`` and ``.mjs`` are scanned whole), and to ``font-src`` only when a data
  font occurrence exists there.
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
MARKUP_SUFFIXES = frozenset({".html", ".htm", ".svg"})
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
_URL_RE = re.compile(r"(?:(?:https?|wss?):)?//[^\s\"'`<>\\]+", re.I)
_WS_RE = re.compile(r"\bwss?://[^\s\"'`<>()\\]+", re.I)
_DATA_IMG_RE = re.compile(r"data:image/[a-z0-9.+-]+", re.I)
_DATA_FONT_RE = re.compile(
    r"data:(?:font/|application/(?:x-)?font|application/vnd\.ms-fontobject)", re.I
)
_RAW_TEXT_CLOSE = {
    "script": re.compile(r"</script(?=[\s/>])", re.I),
    "style": re.compile(r"</style(?=[\s/>])", re.I),
}
_CSS_IMPORT_RE = re.compile(
    r"@import\s+(?:url\s*\(\s*)?"
    r"(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<uq>[^)\"'\s;]+))"
    r"\s*\)?",
    re.I,
)
_FONT_FACE_RE = re.compile(r"@font-face\s*\{([^}]*)\}", re.I | re.S)
_CSS_URL_RE = re.compile(
    r"url\s*\(\s*(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<uq>[^)\"'\s]+))\s*\)",
    re.I,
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


def _origin_from_url(url: str, *, scheme_hint: str = "https") -> str | None:
    """Return the concrete origin (``scheme://host[:port]``) of an external URL.

    Protocol-relative ``//host/...`` is treated as ``https://host/...``
    (``scheme_hint``). Only ``http``/``https``/``ws``/``wss`` are accepted,
    IPv6 literal authorities are refused, the host is lower-cased with a
    trailing dot stripped, a wildcard is allowed only as a leading ``*.`` and
    the default port (80 for http/ws, 443 for https/wss) is omitted.
    """
    if not isinstance(url, str):
        return None
    value = url.strip().strip("\"'")
    if not value:
        return None
    if value.startswith("//"):
        value = f"{scheme_hint}:{value}"
    match = _ORIGIN_RE.match(value)
    if match is None:
        return None
    scheme = (match.group("scheme") or scheme_hint).lower()
    if scheme not in ("http", "https", "ws", "wss"):
        return None
    authority = match.group("authority").rsplit("@", 1)[-1]
    if authority.startswith("["):
        return None
    host, sep, port = authority.partition(":")
    if sep and (not port or not port.isdigit()):
        return None
    host = host.lower().rstrip(".")
    if not host or _HOST_RE.fullmatch(host) is None:
        return None
    default_port = 443 if scheme in ("https", "wss") else 80
    if port and int(port) != default_port:
        return f"{scheme}://{host}:{int(port)}"
    return f"{scheme}://{host}"


def origin_of(url: str) -> str | None:
    """Return the concrete origin (``scheme://host[:port]``) of an external URL."""
    return _origin_from_url(url)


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


def _trim_url_token(url: str, *, code: bool = False) -> str:
    """Trim trailing punctuation from an extracted URL token.

    Attribute-context tokens drop ``.,;:``; code-context tokens also drop
    trailing ``)``/``}`` before extension classification.
    """
    trimmed = url.strip().rstrip(".,;:")
    if code:
        trimmed = trimmed.rstrip(")}")
    return trimmed


def _urls_in_value(value: str, *, srcset: bool = False) -> list[str]:
    """Extract external URL tokens from an HTML attribute value."""
    urls: list[str] = []
    chunks = value.split(",") if srcset else [value]
    for chunk in chunks:
        candidate = chunk.strip()
        if srcset and candidate:
            candidate = candidate.split()[0]
        candidate = candidate.strip().strip("\"'")
        if not candidate:
            continue
        if candidate.lower().startswith("data:"):
            urls.append(candidate)
            continue
        match = _URL_RE.search(candidate)
        if match:
            urls.append(_trim_url_token(match.group(0)))
    return urls


def _php_unescape(text: str) -> str:
    """Normalise PHP double-quoted string escapes before scanning a .php file.

    Replaces ``\\"`` with ``"`` and ``\\'`` with ``'`` so tags and attributes
    emitted by PHP string literals are tokenised. A literal backslash-quote in
    PHP single-quoted text is normalised the same way (documented
    approximation).
    """
    return re.sub(r'\\(["\'])', r'\1', text)


def _css_match_value(match: re.Match[str]) -> str:
    """Return the quoted or unquoted URL capture of a CSS regex match."""
    for key in ("dq", "sq", "uq"):
        value = match.group(key)
        if value is not None:
            return value
    return ""


def _parse_start_tag(text: str, start: int):
    """Parse one start tag at ``start`` (``text[start] == '<'``).

    Quote-aware: a quoted attribute value may contain ``>``, ``<``, ``=`` and
    any other character without ending or breaking the tag. Returns
    ``((name, attrs, end), next_pos)`` or ``(None, next_pos)`` for an
    incomplete/unprovable tag: no closing ``>`` before EOF, an unterminated
    quote (consumes to EOF), or an unquoted ``<`` followed by a letter or
    ``/`` (scanning resumes at the nested ``<`` so the text after stays
    scannable). Attributes are lower-cased, first occurrence wins, and a
    boolean attribute is recorded with an empty value.
    """
    n = len(text)
    index = start + 1
    while index < n and text[index] not in " \t\r\n\f/>":
        index += 1
    name = text[start + 1:index].lower()
    if not name:
        return None, start + 1
    attrs: dict[str, str] = {}
    while True:
        while index < n and text[index] in " \t\r\n\f/":
            index += 1
        if index >= n:
            return None, n
        char = text[index]
        if char == ">":
            return (name, attrs, index + 1), index + 1
        if char == "<":
            nxt = text[index + 1] if index + 1 < n else ""
            if nxt.isascii() and (nxt.isalpha() or nxt == "/"):
                return None, index
            index += 1
            continue
        attr_start = index
        while index < n and text[index] not in " \t\r\n\f=/><":
            index += 1
        attr_name = text[attr_start:index].lower()
        if not attr_name:
            index += 1
            continue
        probe = index
        while probe < n and text[probe] in " \t\r\n\f":
            probe += 1
        if probe < n and text[probe] == "=":
            probe += 1
            while probe < n and text[probe] in " \t\r\n\f":
                probe += 1
            if probe >= n:
                return None, n
            if text[probe] in "\"'":
                quote = text[probe]
                close = text.find(quote, probe + 1)
                if close == -1:
                    return None, n
                value = text[probe + 1:close]
                index = close + 1
            else:
                value_start = probe
                while probe < n and text[probe] not in " \t\r\n\f>":
                    if text[probe] == "<":
                        nxt = text[probe + 1] if probe + 1 < n else ""
                        if nxt.isascii() and (nxt.isalpha() or nxt == "/"):
                            return None, probe
                    probe += 1
                value = text[value_start:probe]
                index = probe
            if attr_name not in attrs:
                attrs[attr_name] = value
        else:
            if attr_name not in attrs:
                attrs[attr_name] = ""
            index = probe


def _tokenize_markup(text: str, php: bool = False):
    """Tokenize markup quote-, comment- and CDATA-aware.

    Returns ``(events, inactive_spans)``. Events are ``("tag", name, attrs,
    start, end)``, ``("script", attrs, body, closed, start, end)`` or
    ``("style", attrs, body, closed, start, end)``. ``inactive_spans`` covers
    comments, CDATA, declarations, HTML processing instructions (outside PHP)
    and non-JavaScript ``<script type>`` blocks so API-call sweeps mask them.
    In ``.php`` mode ``<?``/``<?php``/``<?=`` are ordinary text so tags and
    blocks emitted by PHP code are still extracted.
    """
    n = len(text)
    events: list[tuple] = []
    inactive: list[tuple[int, int]] = []
    index = 0
    while index < n:
        char = text[index]
        if char != "<":
            index += 1
            continue
        if text.startswith("<!--", index):
            close = text.find("-->", index + 4)
            end = n if close == -1 else close + 3
            inactive.append((index, end))
            index = end
            continue
        if text.startswith("<![CDATA[", index):
            close = text.find("]]>", index + 9)
            end = n if close == -1 else close + 3
            inactive.append((index, end))
            index = end
            continue
        if text.startswith("<!", index):
            close = text.find(">", index + 2)
            end = n if close == -1 else close + 1
            inactive.append((index, end))
            index = end
            continue
        if not php and text.startswith("<?", index):
            close = text.find(">", index + 2)
            end = n if close == -1 else close + 1
            inactive.append((index, end))
            index = end
            continue
        nxt = text[index + 1] if index + 1 < n else ""
        if nxt.isascii() and nxt.isalpha():
            tag, next_index = _parse_start_tag(text, index)
            if tag is None:
                index = next_index if next_index > index else index + 1
                continue
            name, attrs, end = tag
            if name in _RAW_TEXT_CLOSE:
                body_start = end
                close_match = _RAW_TEXT_CLOSE[name].search(text, body_start)
                if close_match is None:
                    body = text[body_start:]
                    block_end = n
                    closed = False
                else:
                    close_gt = text.find(">", close_match.end())
                    if close_gt == -1:
                        body = text[body_start:]
                        block_end = n
                        closed = False
                    else:
                        body = text[body_start:close_match.start()]
                        block_end = close_gt + 1
                        closed = True
                events.append((name, attrs, body, closed, index, block_end))
                if name == "script" and not _is_js_script_type(attrs.get("type", "")):
                    inactive.append((index, block_end))
                index = block_end
                continue
            events.append(("tag", name, attrs, index, end))
            index = end
            continue
        if (
            nxt == "/"
            and index + 2 < n
            and text[index + 2].isascii()
            and text[index + 2].isalpha()
        ):
            close = text.find(">", index + 2)
            index = n if close == -1 else close + 1
            continue
        index += 1
    return events, inactive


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


def _classify_by_extension(url: str) -> str | None:
    """Classify a URL literal by its asset extension, or ``None`` when it has none."""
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
    return None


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
        url = _trim_url_token(_css_match_value(match))
        findings.add("style-src", origin_of(url), rel, own_hosts)

    def _font_face_urls(block_text: str) -> None:
        for url_match in _CSS_URL_RE.finditer(block_text):
            raw = _trim_url_token(_css_match_value(url_match))
            findings.add("font-src", origin_of(raw), rel, own_hosts)

    font_spans = [(m.start(), m.end()) for m in _FONT_FACE_RE.finditer(text)]
    for match in _FONT_FACE_RE.finditer(text):
        _font_face_urls(match.group(1))
    masked = _mask_spans(text, font_spans)
    for match in _CSS_URL_RE.finditer(masked):
        if _in_spans(match.start(), import_spans):
            continue
        raw = _css_match_value(match)
        url = _trim_url_token(raw)
        directive = "font-src" if _is_font_url(url) else "img-src"
        findings.add(directive, origin_of(url), rel, own_hosts)


def _handle_markup_attrs(
    tag: str, attrs: dict[str, str], rel: str, findings: Findings, own_hosts: set[str]
) -> None:
    for key, value in attrs.items():
        if key.startswith("on") and len(key) > 2 and value.strip():
            findings.inline_script = True
            _scan_code_context(value, rel, findings, own_hosts, js_literals=True)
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
    elif tag in ("a", "area"):
        href = attrs.get("href", "").strip()
        if href.lower().startswith("javascript:"):
            findings.inline_script = True
            _scan_code_context(
                href[len("javascript:"):], rel, findings, own_hosts, js_literals=True
            )
    elif tag == "image":
        href = attrs.get("href") or attrs.get("xlink:href")
        if href:
            for url in _urls_in_value(href):
                findings.add("img-src", origin_of(url), rel, own_hosts)


def _scan_markup(
    text: str, rel: str, findings: Findings, own_hosts: set[str], *, php: bool = False
) -> list[tuple[int, int]]:
    events, inactive = _tokenize_markup(text, php=php)
    for event in events:
        kind = event[0]
        if kind == "tag":
            _handle_markup_attrs(event[1], event[2], rel, findings, own_hosts)
        elif kind == "script":
            _kind, attrs, body, _closed, _start, _end = event
            if not _is_js_script_type(attrs.get("type", "")):
                continue
            _handle_markup_attrs("script", attrs, rel, findings, own_hosts)
            if "src" not in attrs and body.strip():
                findings.inline_script = True
            _scan_code_context(
                text=body, rel=rel, findings=findings, own_hosts=own_hosts,
                js_literals=True,
            )
        elif kind == "style":
            _kind, attrs, body, _closed, _start, _end = event
            _handle_markup_attrs("style", attrs, rel, findings, own_hosts)
            if body.strip():
                findings.inline_style = True
                _scan_css(body, rel, findings, own_hosts)
    return inactive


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
    js_literals: bool = False, runtime: bool = True,
) -> None:
    for entry in _API_PATTERNS:
        for match in entry.finditer(text):
            url = _trim_url_token(match.group(1), code=True)
            findings.add("connect-src", origin_of(url), rel, own_hosts)
    for match in _WS_RE.finditer(text):
        url = _trim_url_token(match.group(0), code=True)
        findings.add("connect-src", origin_of(url), rel, own_hosts)
    for match in _URL_RE.finditer(text):
        url = _trim_url_token(match.group(0), code=True)
        directive = _runtime_url_directive(text, match.start()) if runtime else None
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
        if literal_directive is None:
            continue
        findings.add(literal_directive, origin_of(url), rel, own_hosts)


def _scan_file(text: str, suffix: str, rel: str, findings: Findings, own_hosts: set[str]) -> None:
    if suffix == ".json":
        return
    if suffix == ".php":
        text = _php_unescape(text)
    text_only = suffix in (".txt", ".xml")
    if text_only and ASSET_TAG_RE.search(text) is None:
        return
    if suffix in (".css", ".js", ".mjs"):
        # These suffixes have no markup tokens; data: tokens are scanned whole.
        if _DATA_IMG_RE.search(text):
            findings.data_img = True
        if _DATA_FONT_RE.search(text):
            findings.data_font = True
    if suffix == ".css":
        _scan_css(text, rel, findings, own_hosts)
        _scan_code_context(text, rel, findings, own_hosts)
    elif suffix in (".js", ".mjs"):
        _scan_code_context(text, rel, findings, own_hosts, js_literals=True)
    elif suffix == ".php":
        inactive = _scan_markup(text, rel, findings, own_hosts, php=True)
        masked = _mask_spans(text, inactive)
        if _DATA_IMG_RE.search(masked):
            findings.data_img = True
        if _DATA_FONT_RE.search(masked):
            findings.data_font = True
        _scan_code_context(masked, rel, findings, own_hosts, runtime=False)
    elif suffix in MARKUP_SUFFIXES or text_only:
        # Markup suffixes (and XML/TXT only after the asset-tag gate): scan
        # real tags/blocks only, never sweep visible prose for URL literals.
        inactive = _scan_markup(text, rel, findings, own_hosts)
        masked = _mask_spans(text, inactive)
        if _DATA_IMG_RE.search(masked):
            findings.data_img = True
        if _DATA_FONT_RE.search(masked):
            findings.data_font = True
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
