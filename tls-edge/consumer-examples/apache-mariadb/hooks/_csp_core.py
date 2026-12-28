#!/usr/bin/env python3
"""Canonical content-CSP scanner core (shared by both consumer-example stacks).

This is the ONE implementation of the content-CSP scanner used by both
``apache-mariadb`` and ``nginx-mariadb``. It is vendored byte-for-byte into
each stack as ``hooks/_csp_core.py`` by
``tls-edge/tools/sync_consumer_shared.py``; edit this canonical file and run
the sync tool, never edit a vendored copy by hand.

The shared core carries the tokenizer, markup/CSS/JS/PHP scanning, URL/origin
extraction, own-host normalisation, findings accumulation, policy rendering
and policy validation. Each stack's ``hooks/content_csp.py`` remains a thin
wrapper that keeps that stack's public Python API, CLI flags and user-visible
report text.

Unified scanning rules
----------------------

* Text files only, capped at 2 MiB each: ``.html .htm .css .js .mjs .json
  .xml .svg .php .txt``. Binary files (NUL byte in the first 8 KiB) are
  skipped, as are unreadable, oversize and non-regular entries. Symlinks are
  never followed: a symlinked file is skipped and a symlinked directory is
  not descended into; skipped symlinks are counted in ``files_skipped``.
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
  A CSS ``url(...)``/``@import`` referencing ``ws://`` or ``wss://`` records
  ``connect-src`` in addition to its asset directive.
* URL matching uses a left word boundary before the scheme, so
  a longer identifier such as ``xwss://`` or ``xhttps://`` is not a URL.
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
  after normalising PHP string escapes (``php_unescape``: every backslash-
  escaped ``\"``/``\'`` pair anywhere in the ``.php`` file is normalised
  before scanning, a documented approximation for a literal backslash-quote
  in PHP single-quoted text), so a tag, inline handler or API call emitted from
  PHP code contributes as it would in markup.
* Protocol-relative ``//host`` URLs in HTML attributes are treated as
  ``https://host``. Only concrete origins (``scheme://host[:port]``) are
  emitted, one per directive, deduplicated and sorted. A leading ``*.`` is
  kept only when the source text itself used a wildcard. Origins are never
  invented.
* The site's own hosts (``--own-host`` repeated, plus every host in
  ``--domains``) are excluded from every directive: ``'self'`` covers the same
  origin, so an absolute link to a configured host is not repeated. Own hosts
  accept ``host``, ``*.host``, ``scheme://host[:port]`` and ``[v6]`` forms,
  and an origin wildcard ``*.host`` is excluded when ``host`` is an own host.
* ``'unsafe-inline'`` is added to ``script-src`` only when a non-empty inline
  ``<script>`` block without ``src`` (or a ``javascript:`` link) or an inline
  ``on*=`` attribute exists, and to ``style-src`` only when a non-empty
  ``<style>`` block or a non-empty ``style=`` attribute exists. ``data:`` is
  added to ``img-src`` only when a ``data:image/...`` occurrence exists in
  active scanned content (outside comments, CDATA, declarations and non-JS
  ``<script type>`` blocks; ``.css``, ``.js`` and ``.mjs`` are scanned whole),
  and to ``font-src`` only when a data font occurrence exists there.
* Directive order: ``default-src 'self'`` first, then (only when they carry
  sources beyond ``'self'``) ``script-src``, ``style-src``, ``img-src``,
  ``font-src``, ``frame-src``, ``connect-src``, ``media-src``, and always the
  fixed tail ``form-action 'self'; frame-ancestors 'none'; base-uri 'none';
  object-src 'none'``.
"""
from __future__ import annotations

import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

TEXT_SUFFIXES = frozenset({
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".xml", ".svg", ".php", ".txt",
})
SCAN_SUFFIXES = TEXT_SUFFIXES
MARKUP_SUFFIXES = frozenset({".html", ".htm", ".svg"})
ASSET_TAG_RE = re.compile(r"<\s*(?:script|link|img)\b", re.I)
MAX_FILE_BYTES = 2 * 1024 * 1024

CSP_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
FIXED_TAIL = CSP_TAIL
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
_URL_RE = re.compile(r"(?<![\w])(?:(?:https?|wss?):)?//[^\s\"'`<>\\]+", re.I)
_WS_RE = re.compile(r"(?<![\w])wss?://[^\s\"'`<>()\\]+", re.I)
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
_CREATE_CLIENT_CONTEXT_RE = re.compile(r"createclient\s*\(\s*['\"`]?\s*$", re.I)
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
    if host in own_hosts:
        return True
    if host.startswith("*.") and host[2:] in own_hosts:
        return True
    return False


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


def php_unescape(text: str) -> str:
    """Normalise PHP backslash-quote escapes before scanning a .php file.

    Replaces every ``\\"`` with ``"`` and every ``\\'`` with ``'`` anywhere in
    the ``.php`` file, so tags and attributes emitted by PHP string literals
    are tokenised with aligned spans. This is a documented approximation: it
    also normalises a literal backslash-quote in PHP single-quoted text (and
    escaped quotes in literal HTML/JS outside PHP tags).
    """
    return re.sub(r'\\(["\'])', r'\1', text)


_php_unescape = php_unescape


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
class FindingEntry:
    """One token/origin bucket entry: occurrence count and contributing files."""

    count: int = 0
    files: set[str] = field(default_factory=set)


@dataclass
class Findings:
    """Everything the canonical scanner found in one webroot."""

    directives: dict[str, dict[str, FindingEntry]] = field(default_factory=dict)
    inline_script: bool = False
    inline_style: bool = False
    data_img: bool = False
    data_font: bool = False
    files_scanned: int = 0
    files_skipped: list[str] = field(default_factory=list)
    root: str = ""

    def add(self, directive: str, origin: str, rel: str) -> None:
        bucket = self.directives.setdefault(directive, {})
        entry = bucket.setdefault(origin, FindingEntry())
        entry.count += 1
        entry.files.add(rel)
        if origin == "'unsafe-inline'":
            if directive == "script-src":
                self.inline_script = True
            elif directive == "style-src":
                self.inline_style = True
        elif origin == "data:":
            if directive == "img-src":
                self.data_img = True
            elif directive == "font-src":
                self.data_font = True


def add_origin(
    findings: Findings, directive: str, raw: str, rel: str, own_hosts: set[str]
) -> None:
    origin = _origin_from_url(raw)
    if not origin or is_own_origin(origin, own_hosts):
        return
    findings.add(directive, origin, rel)


def normalise_own_hosts(own_hosts: object, domains: object = None) -> set[str]:
    """Normalise own-host entries: ``host``, ``*.host``, scheme URLs, ``[v6]``."""
    hosts: set[str] = set()

    def _consume(value: object) -> None:
        if value is None:
            return
        if isinstance(value, str):
            items: list[object] = re.split(r"[,\s]+", value)
        else:
            items = list(value)  # type: ignore[arg-type]
        for item in items:
            if not isinstance(item, str):
                continue
            for token in re.split(r"[,\s]+", item.strip()):
                if not token:
                    continue
                if "://" in token:
                    try:
                        token = urlsplit(token).hostname or ""
                    except ValueError:
                        token = ""
                else:
                    token = token.split("/", 1)[0]
                    if token.startswith("["):
                        token = token.rsplit("]", 1)[0].lstrip("[")
                    elif token.count(":") == 1:
                        token = token.split(":", 1)[0]
                token = token.strip().rstrip(".").lower()
                if token:
                    hosts.add(token)

    _consume(own_hosts)
    _consume(domains)
    return hosts


_parse_own_hosts = normalise_own_hosts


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
    import_spans: list[tuple[int, int]] = []
    for match in _CSS_IMPORT_RE.finditer(text):
        import_spans.append((match.start(), match.end()))
        raw = _trim_url_token(_css_match_value(match))
        add_origin(findings, "style-src", raw, rel, own_hosts)
        origin = _origin_from_url(raw)
        if origin and origin.startswith(("ws://", "wss://")) and not is_own_origin(origin, own_hosts):
            findings.add("connect-src", origin, rel)

    font_spans = [(m.start(), m.end()) for m in _FONT_FACE_RE.finditer(text)]
    for match in _FONT_FACE_RE.finditer(text):
        for url_match in _CSS_URL_RE.finditer(match.group(1)):
            raw = _trim_url_token(_css_match_value(url_match))
            add_origin(findings, "font-src", raw, rel, own_hosts)
            origin = _origin_from_url(raw)
            if origin and origin.startswith(("ws://", "wss://")) and not is_own_origin(origin, own_hosts):
                findings.add("connect-src", origin, rel)
    masked = _mask_spans(text, font_spans)
    for match in _CSS_URL_RE.finditer(masked):
        if _in_spans(match.start(), import_spans):
            continue
        raw = _trim_url_token(_css_match_value(match))
        url = raw
        directive = "font-src" if _is_font_url(url) else "img-src"
        add_origin(findings, directive, url, rel, own_hosts)
        origin = _origin_from_url(url)
        if origin and origin.startswith(("ws://", "wss://")) and not is_own_origin(origin, own_hosts):
            findings.add("connect-src", origin, rel)


def _handle_markup_attrs(
    tag: str, attrs: dict[str, str], rel: str, findings: Findings, own_hosts: set[str]
) -> None:
    for key, value in attrs.items():
        if key.startswith("on") and len(key) > 2 and value.strip():
            findings.add("script-src", "'unsafe-inline'", rel)
            _scan_code_context(value, rel, findings, own_hosts, js_literals=True)
    if attrs.get("style", "").strip():
        findings.add("style-src", "'unsafe-inline'", rel)
        _scan_css(attrs["style"], rel, findings, own_hosts)
    if tag == "script":
        for url in _urls_in_value(attrs.get("src", "")):
            add_origin(findings, "script-src", url, rel, own_hosts)
    elif tag == "link":
        _scan_link(attrs, rel, findings, own_hosts)
    elif tag == "img":
        for url in _urls_in_value(attrs.get("src", "")):
            add_origin(findings, "img-src", url, rel, own_hosts)
        for url in _urls_in_value(attrs.get("srcset", ""), srcset=True):
            add_origin(findings, "img-src", url, rel, own_hosts)
    elif tag == "source":
        for url in _urls_in_value(attrs.get("srcset", ""), srcset=True):
            add_origin(findings, "img-src", url, rel, own_hosts)
        for url in _urls_in_value(attrs.get("src", "")):
            url_type = attrs.get("type", "").lower()
            path = urlsplit(url).path.lower()
            directive = (
                "img-src"
                if path.endswith(_IMAGE_EXTENSIONS) or url_type.startswith("image/")
                else "media-src"
            )
            add_origin(findings, directive, url, rel, own_hosts)
    elif tag in ("video", "audio", "track"):
        for url in _urls_in_value(attrs.get("src", "")):
            add_origin(findings, "media-src", url, rel, own_hosts)
        if tag == "video":
            for url in _urls_in_value(attrs.get("poster", "")):
                add_origin(findings, "img-src", url, rel, own_hosts)
    elif tag in ("iframe", "embed", "frame"):
        for url in _urls_in_value(attrs.get("src", "")):
            add_origin(findings, "frame-src", url, rel, own_hosts)
    elif tag == "object":
        for url in _urls_in_value(attrs.get("data", "")):
            add_origin(findings, "frame-src", url, rel, own_hosts)
    elif tag == "meta":
        key = (attrs.get("property", "") or attrs.get("name", "")).lower()
        if key in ("og:image", "og:image:url", "twitter:image"):
            for url in _urls_in_value(attrs.get("content", "")):
                add_origin(findings, "img-src", url, rel, own_hosts)
    elif tag == "input" and attrs.get("type", "").lower() == "image":
        for url in _urls_in_value(attrs.get("src", "")):
            add_origin(findings, "img-src", url, rel, own_hosts)
    elif tag in ("a", "area"):
        href = attrs.get("href", "").strip()
        if href.lower().startswith("javascript:"):
            findings.add("script-src", "'unsafe-inline'", rel)
            _scan_code_context(
                href[len("javascript:"):], rel, findings, own_hosts, js_literals=True
            )
    elif tag == "image":
        href = attrs.get("href") or attrs.get("xlink:href")
        if href:
            for url in _urls_in_value(href):
                add_origin(findings, "img-src", url, rel, own_hosts)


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
                findings.add("script-src", "'unsafe-inline'", rel)
            _scan_code_context(
                text=body, rel=rel, findings=findings, own_hosts=own_hosts,
                js_literals=True,
            )
        elif kind == "style":
            _kind, attrs, body, _closed, _start, _end = event
            _handle_markup_attrs("style", attrs, rel, findings, own_hosts)
            if body.strip():
                findings.add("style-src", "'unsafe-inline'", rel)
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
        add_origin(findings, directive, url, rel, own_hosts)


def _scan_code_context(
    text: str, rel: str, findings: Findings, own_hosts: set[str], *,
    js_literals: bool = False, runtime: bool = True,
) -> None:
    for entry in _API_PATTERNS:
        for match in entry.finditer(text):
            url = _trim_url_token(match.group(1), code=True)
            add_origin(findings, "connect-src", url, rel, own_hosts)
    for match in _WS_RE.finditer(text):
        url = _trim_url_token(match.group(0), code=True)
        add_origin(findings, "connect-src", url, rel, own_hosts)
    for match in _URL_RE.finditer(text):
        url = _trim_url_token(match.group(0), code=True)
        directive = _runtime_url_directive(text, match.start()) if runtime else None
        if directive is not None:
            add_origin(findings, directive, url, rel, own_hosts)
            continue
        if not js_literals:
            continue
        if url.lower().startswith(("ws://", "wss://")):
            continue
        before = text[max(0, match.start() - 140):match.start()]
        if _IMPORT_CONTEXT_RE.search(before):
            add_origin(findings, "script-src", url, rel, own_hosts)
            continue
        if _CREATE_CLIENT_CONTEXT_RE.search(before):
            # createClient(...) is already recorded as connect-src by the API sweep.
            continue
        if _CONNECT_CONTEXT_RE.search(before[-80:]):
            continue
        literal_directive = _classify_by_extension(url)
        if literal_directive is None:
            continue
        add_origin(findings, literal_directive, url, rel, own_hosts)


def _scan_file(text: str, suffix: str, rel: str, findings: Findings, own_hosts: set[str]) -> None:
    if suffix == ".json":
        return
    if suffix == ".php":
        text = php_unescape(text)
    text_only = suffix in (".txt", ".xml")
    if text_only and ASSET_TAG_RE.search(text) is None:
        return
    if suffix in (".css", ".js", ".mjs"):
        if _DATA_IMG_RE.search(text):
            findings.add("img-src", "data:", rel)
        if _DATA_FONT_RE.search(text):
            findings.add("font-src", "data:", rel)
    if suffix == ".css":
        _scan_css(text, rel, findings, own_hosts)
    elif suffix in (".js", ".mjs"):
        _scan_code_context(text, rel, findings, own_hosts, js_literals=True)
    elif suffix == ".php":
        inactive = _scan_markup(text, rel, findings, own_hosts, php=True)
        masked = _mask_spans(text, inactive)
        if _DATA_IMG_RE.search(masked):
            findings.add("img-src", "data:", rel)
        if _DATA_FONT_RE.search(masked):
            findings.add("font-src", "data:", rel)
        _scan_code_context(masked, rel, findings, own_hosts, runtime=False)
    elif suffix in MARKUP_SUFFIXES or text_only:
        inactive = _scan_markup(text, rel, findings, own_hosts)
        masked = _mask_spans(text, inactive)
        if _DATA_IMG_RE.search(masked):
            findings.add("img-src", "data:", rel)
        if _DATA_FONT_RE.search(masked):
            findings.add("font-src", "data:", rel)
        return
    else:
        return


def scan(
    root: os.PathLike[str] | str,
    own_hosts: object = None,
    domains: object = None,
) -> Findings:
    """Scan ``root`` and return its canonical :class:`Findings`.

    Never follows symlinks: a symlinked file is skipped and a symlinked
    directory is not descended into; both are counted in ``files_skipped``.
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
    own = normalise_own_hosts(own_hosts, domains)
    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        kept: list[str] = []
        for name in sorted(dirnames):
            if _skip_dir(name):
                continue
            entry = Path(dirpath) / name
            if entry.is_symlink():
                findings.files_skipped.append(entry.relative_to(root_path).as_posix())
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root_path).as_posix()
            if path.is_symlink():
                findings.files_skipped.append(rel)
                continue
            if path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
                    findings.files_skipped.append(rel)
                    continue
                data = path.read_bytes()
            except OSError:
                findings.files_skipped.append(rel)
                continue
            if b"\x00" in data[:8192]:
                findings.files_skipped.append(rel)
                continue
            text = data.decode("utf-8", errors="replace")
            findings.files_scanned += 1
            _scan_file(text, path.suffix.lower(), rel, findings, own)
    return findings


def findings_tokens(findings: Findings) -> dict[str, set[str]]:
    """Return directive -> token/origin set from a canonical :class:`Findings`."""
    return {
        directive: set(bucket)
        for directive, bucket in findings.directives.items()
    }


def render_policy(tokens: dict[str, set[str]]) -> str:
    """Render a CSP string from directive -> token/origin sets."""
    parts = ["default-src 'self'"]
    for directive in DIRECTIVE_ORDER:
        bucket = set(tokens.get(directive) or ())
        keywords: list[str] = []
        if "'unsafe-inline'" in bucket:
            keywords.append("'unsafe-inline'")
        if "data:" in bucket:
            keywords.append("data:")
        origins = sorted(
            token for token in bucket if token not in ("'unsafe-inline'", "data:")
        )
        if not (keywords or origins):
            continue
        parts.append(f"{directive} 'self' " + " ".join([*keywords, *origins]))
    parts.append(CSP_TAIL)
    return "; ".join(parts)


def policy_from(findings: Findings) -> str:
    """Render the CSP string for a canonical :class:`Findings`."""
    return render_policy(findings_tokens(findings))


def validate_policy(value: str, *, allow_bare_default: bool = False) -> str:
    """Validate a CSP value and return it.

    The value is rendered inside a quoted template directive, so quotes,
    CR/LF, backslash, ``$``, Jinja delimiters and control characters are
    refused. It must start with ``default-src 'self'`` (the nginx wrapper also
    accepts exactly that value) and end with ``"; "`` followed by the
    non-negotiable tail.
    """
    if not isinstance(value, str) or not value:
        raise ValueError("a CSP policy must be a non-empty string")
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
    if allow_bare_default:
        if value != "default-src 'self'" and not value.startswith("default-src 'self';"):
            raise ValueError("a derived CSP must start with default-src 'self'")
    elif not value.startswith("default-src 'self'"):
        raise ValueError("CSP value must start with \"default-src 'self'\"")
    if not value.endswith("; " + CSP_TAIL):
        raise ValueError("CSP value must end with the fixed tail: " + CSP_TAIL)
    return value


validate_csp = validate_policy
