"""Host-side content CSP derivation for nginx-mariadb.

Scans a webroot directory (the imported site content) and derives a
Content-Security-Policy from what the content actually references: external
scripts/styles/images/fonts/frames/connections/media and inline script/style
usage. Nothing is guessed from a fixed list of third-party origins; an own
host (the configured domain set) is covered by ``'self'`` and never repeated.

Text-only content is not swept for URL literals: ``.txt``, ``.json`` and
``.xml`` without an actual ``<script>``/``<link>``/``<img>`` tag contribute no
CSP origins, so license text, ``robots.txt`` and sitemap ``<loc>`` URLs never
enter the policy; ``.svg`` is parsed as markup. In script code, runtime-loaded
resources are classified: a ``src`` assignment on an element created with
``createElement('script')`` or ``createElement('iframe'/'frame')``, or a
``<script src=...>`` / ``<iframe ... src=...>`` tag string (with ``'``, ``"``
or backtick template-literal quoting), is ``script-src`` / ``frame-src``.
Only JavaScript ``<script>`` blocks (no type, ``module``, or a
``javascript``/``ecmascript`` MIME type) are scanned as code; non-JavaScript
``<script type>`` data blocks are data and contribute neither
``'unsafe-inline'`` nor origins. A plain URL literal in script code (inline or
external) gets no directive by default; it is classified only by
``ws://``/``wss://``, runtime-injection or import/API-call adjacency
(``fetch(...)``, ``axios(...)``, ``.open(method, url)``,
``createClient(...)`` and the other API call patterns), or an asset extension
(``.js``/``.mjs``, ``.css``, image, font, media). A
protocol-relative ``//host/...`` literal follows the same rule with an
``https`` origin. CSS ``@import`` is ``style-src``, ``@font-face`` and
font-file URLs are ``font-src``, and any other CSS ``url(...)`` is ``img-src``.
``'unsafe-inline'`` is added to ``script-src`` for a non-empty inline JS
``<script>`` block without ``src`` (a ``<script src>`` block's fallback body
adds none), an inline ``on*=`` attribute, or a ``javascript:`` link on
``<a>``/``<area>``; every non-empty ``on*=`` attribute value and
``javascript:`` link body is also scanned as JS code with the same
classification rules as an inline script body. SVG ``<image href>`` is
``img-src``; ``<source src>`` is ``img-src`` when it is an image (extension or
``type=image/...``) else ``media-src``. ``.php`` files are scanned by the same
``_tokenize_markup(..., php=True)`` tokenizer as markup after normalising PHP
string escapes ``\\"``/``\\'`` to ``"``/``'`` (a documented approximation),
and the whole-file API-call scan runs over the normalised text outside inactive
spans, so a tag, inline handler, API call or inline script emitted from PHP
code still contributes its origin or ``'unsafe-inline'``. ``data:image/...``
adds ``data:`` to ``img-src`` and ``data:font/...`` adds ``data:`` to
``font-src`` only outside inactive spans (comments, CDATA, declarations and
non-JS ``<script type>`` blocks; ``.css``/``.js``/``.mjs`` are scanned whole).

Stdlib only, pure Python. Importable API:

    scan(root, own_hosts=[]) -> findings
    policy_from(findings) -> str

CLI:

    content_csp.py --root DIR [--own-host HOST ...] [--format csp|report|json]
                   [--write FILE] [--domains "a b"]
    content_csp.py --validate POLICY
    content_csp.py --count-origins POLICY

``--write FILE`` writes ``FILE`` as ``CSP=...\\nEXPORTED_AT=...\\n`` (mode 0600)
and a human-readable ``csp-report.txt`` beside it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

MAX_FILE_BYTES = 2 * 1024 * 1024
SCAN_SUFFIXES = frozenset({
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".xml", ".svg", ".php", ".txt",
})
DIRECTIVE_ORDER = (
    "script-src", "style-src", "img-src", "font-src",
    "frame-src", "connect-src", "media-src",
)
FIXED_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
GENERIC_DEFAULT_CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    + FIXED_TAIL
)

_FONT_EXT = (".woff2", ".woff", ".ttf", ".otf", ".eot")
_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".avif")
_MEDIA_EXT = (".mp4", ".webm", ".ogg", ".mp3", ".wav", ".m4a", ".m3u8", ".mov", ".oga")
_ORIGIN_RE = re.compile(r"^(?:(?P<scheme>https?|wss?)://|//)(?P<authority>[^/?#\s]+)", re.I)
_HOST_RE = re.compile(
    r"(?:\*\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*"
)
_URL_RE = re.compile(r"(?:(?:https?|wss?):)?//[^\s\"'`<>\\]+", re.I)
_ASSET_TAG_RE = re.compile(r"<\s*(?:script|link|img)\b", re.IGNORECASE)
_DATA_IMAGE_RE = re.compile(r"data:image/[a-z0-9.+-]+", re.IGNORECASE)
_DATA_FONT_RE = re.compile(
    r"data:(?:font/|application/(?:x-)?font|application/vnd\.ms-fontobject)", re.IGNORECASE
)
_RAW_TEXT_CLOSE = {
    "script": re.compile(r"</script(?=[\s/>])", re.IGNORECASE),
    "style": re.compile(r"</style(?=[\s/>])", re.IGNORECASE),
}
_PHP_API_PATTERNS = (
    re.compile(r"\bfetch\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\baxios(?:\.[a-z]+)?\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\bnew\s+WebSocket\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\.open\s*\(\s*['\"][A-Za-z]+['\"]\s*,\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\bnew\s+EventSource\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\.ajax\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\bsendBeacon\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\bcreateClient\s*\(\s*[`'\"]([^`'\"\s]+)", re.IGNORECASE),
    re.compile(r"\bcurl_init\s*\(\s*['\"]([^'\"]+)", re.IGNORECASE),
    re.compile(r"\bCURLOPT_URL\s*(?:=>|,)\s*['\"]([^'\"]+)", re.IGNORECASE),
    re.compile(r"\bcurl_setopt\s*\([^;,\n]+,\s*CURLOPT_URL\s*,\s*['\"]([^'\"]+)", re.IGNORECASE),
)
_CREATE_ELEMENT_RE = re.compile(
    r"createElement\s*\(\s*['\"`](?P<tag>script|iframe|frame)['\"`]\s*\)", re.IGNORECASE
)
_TAG_SRC_PREFIX_RE = re.compile(
    r"<\s*(?P<tag>script|iframe|frame|img)\b[^<>]*\bsrc\s*=\s*[\"'`]?\s*$", re.IGNORECASE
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
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(
    r"url\s*\(\s*(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<uq>[^)\"'\s]+))\s*\)",
    re.IGNORECASE,
)
_CSS_IMPORT_RE = re.compile(
    r"@import\s+(?:url\s*\(\s*)?"
    r"(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<uq>[^)\"'\s;]+))"
    r"\s*\)?",
    re.IGNORECASE,
)
_FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]*\}", re.IGNORECASE)
_FORBIDDEN_POLICY_SUBSTRINGS = (
    ('"', 'a double quote'),
    ("\r", "a carriage return"),
    ("\n", "a newline"),
    ("\\", "a backslash"),
    ("$", "a dollar sign"),
    ("{{", "the Jinja opener '{{'"),
    ("{%", "the Jinja opener '{%'"),
    ("{#", "the Jinja opener '{#'"),
)


def validate_policy(policy: object) -> str:
    """Refuse a CSP value that is unsafe to put in a quoted nginx directive.

    The policy lands inside ``add_header Content-Security-Policy "<value>"`` in
    a Jinja-rendered template, so quotes, CR/LF, backslashes, ``$`` and Jinja
    delimiters are refused before export. The generated policy must also start
    with ``default-src 'self'`` and end with the fixed tail.
    """
    if not isinstance(policy, str) or not policy:
        raise ValueError("a CSP policy must be a non-empty string")
    for needle, label in _FORBIDDEN_POLICY_SUBSTRINGS:
        if needle in policy:
            raise ValueError(f"refusing CSP containing {label}")
    if any(ord(char) < 32 or ord(char) == 127 for char in policy):
        raise ValueError("refusing CSP containing a control character")
    if policy != "default-src 'self'" and not policy.startswith("default-src 'self';"):
        raise ValueError("a derived CSP must start with default-src 'self'")
    if not policy.endswith(FIXED_TAIL):
        raise ValueError(f"a derived CSP must end with: {FIXED_TAIL}")
    return policy


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalise_own_hosts(own_hosts: object) -> set[str]:
    hosts: set[str] = set()
    for entry in own_hosts or []:
        if not isinstance(entry, str):
            continue
        for token in re.split(r"[,\s]+", entry.strip()):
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
    return hosts


def _own_host(host: str, own_hosts: set[str]) -> bool:
    return host.rstrip(".").lower() in own_hosts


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


def _record(findings: dict, directive: str, token: str, rel: str) -> None:
    bucket = findings["directives"].setdefault(directive, {})
    entry = bucket.setdefault(token, {"count": 0, "examples": []})
    entry["count"] += 1
    if rel not in entry["examples"] and len(entry["examples"]) < 5:
        entry["examples"].append(rel)


def _record_origin(
    findings: dict, directive: str, raw: str, rel: str, own_hosts: set[str]
) -> None:
    origin = _origin_from_url(raw)
    if not origin:
        return
    host = origin.split("://", 1)[1]
    if host.startswith("["):
        host = host[1:].split("]", 1)[0]
    else:
        host = host.split(":", 1)[0]
    if _own_host(host, own_hosts):
        return
    _record(findings, directive, origin, rel)


def _record_data_image(findings: dict, raw: str, rel: str) -> bool:
    value = (raw or "").strip().strip("\"'").lower()
    if value.startswith("data:image/"):
        _record(findings, "img-src", "data:", rel)
        return True
    return False


def _classify_by_extension(url: str) -> str | None:
    """Classify a URL literal by its asset extension, or ``None`` when it has none."""
    path = urlsplit(url).path.lower()
    if path.endswith(_FONT_EXT):
        return "font-src"
    if path.endswith(_IMAGE_EXT):
        return "img-src"
    if path.endswith(_MEDIA_EXT):
        return "media-src"
    if path.endswith((".js", ".mjs")):
        return "script-src"
    if path.endswith(".css"):
        return "style-src"
    return None


def _element_tag_for_var(text: str, before_pos: int, obj: str) -> str | None:
    pattern = re.compile(
        r"\b" + re.escape(obj)
        + r"\s*=\s*(?:[A-Za-z_$][\w$]*\s*\.\s*)*createElement\s*\(\s*"
        + r"['\"`](script|iframe|frame)['\"`]\s*\)",
        re.IGNORECASE,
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


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def _record_markup_url(
    findings: dict, directive: str, raw: str, rel: str, own_hosts: set[str]
) -> None:
    for value in _urls_in_value(raw):
        if _record_data_image(findings, value, rel):
            continue
        _record_origin(findings, directive, value, rel, own_hosts)


def _record_srcset(
    findings: dict, directive: str, raw: str, rel: str, own_hosts: set[str]
) -> None:
    for value in _urls_in_value(raw, srcset=True):
        if _record_data_image(findings, value, rel):
            continue
        _record_origin(findings, directive, value, rel, own_hosts)


def _classify_link(
    attrs: dict[str, str], findings: dict, rel: str, own_hosts: set[str]
) -> None:
    href = attrs.get("href", "")
    if not href:
        return
    rel_tokens = set(attrs.get("rel", "").lower().split())
    as_value = attrs.get("as", "").lower()
    if "stylesheet" in rel_tokens:
        _record_markup_url(findings, "style-src", href, rel, own_hosts)
    elif rel_tokens & {"icon", "apple-touch-icon", "shortcut", "mask-icon"}:
        _record_markup_url(findings, "img-src", href, rel, own_hosts)
    elif "modulepreload" in rel_tokens:
        _record_markup_url(findings, "script-src", href, rel, own_hosts)
    elif "preload" in rel_tokens:
        mapping = {
            "script": "script-src",
            "style": "style-src",
            "font": "font-src",
            "image": "img-src",
            "audio": "media-src",
            "video": "media-src",
            "track": "media-src",
            "fetch": "connect-src",
            "document": "frame-src",
        }
        directive = mapping.get(as_value)
        if directive:
            _record_markup_url(findings, directive, href, rel, own_hosts)


def _handle_tag_attrs(
    tag: str, attrs: dict[str, str], rel: str, findings: dict, own_hosts: set[str]
) -> None:
    for name, value in attrs.items():
        if name.startswith("on") and len(name) > 2 and value.strip():
            _record(findings, "script-src", "'unsafe-inline'", rel)
            _scan_js(value, rel, findings, own_hosts)
        elif name == "style" and value.strip():
            _record(findings, "style-src", "'unsafe-inline'", rel)
            _scan_css(value, rel, findings, own_hosts)

    if tag == "script":
        if attrs.get("src"):
            _record_markup_url(findings, "script-src", attrs["src"], rel, own_hosts)
    elif tag in ("iframe", "frame"):
        if attrs.get("src"):
            _record_markup_url(findings, "frame-src", attrs["src"], rel, own_hosts)
    elif tag == "img":
        if attrs.get("src"):
            _record_markup_url(findings, "img-src", attrs["src"], rel, own_hosts)
        if attrs.get("srcset"):
            _record_srcset(findings, "img-src", attrs["srcset"], rel, own_hosts)
    elif tag == "input":
        if attrs.get("type", "").lower() == "image" and attrs.get("src"):
            _record_markup_url(findings, "img-src", attrs["src"], rel, own_hosts)
    elif tag == "link":
        _classify_link(attrs, findings, rel, own_hosts)
    elif tag == "video":
        if attrs.get("src"):
            _record_markup_url(findings, "media-src", attrs["src"], rel, own_hosts)
        if attrs.get("poster"):
            _record_markup_url(findings, "img-src", attrs["poster"], rel, own_hosts)
    elif tag == "audio":
        if attrs.get("src"):
            _record_markup_url(findings, "media-src", attrs["src"], rel, own_hosts)
    elif tag == "source":
        url_type = attrs.get("type", "").lower()
        for raw in _urls_in_value(attrs.get("src", "")):
            directive = (
                "img-src"
                if urlsplit(raw).path.lower().endswith(_IMAGE_EXT)
                or url_type.startswith("image/")
                else "media-src"
            )
            _record_markup_url(findings, directive, raw, rel, own_hosts)
        _record_srcset(findings, "img-src", attrs.get("srcset", ""), rel, own_hosts)
    elif tag == "track":
        if attrs.get("src"):
            _record_markup_url(findings, "media-src", attrs["src"], rel, own_hosts)
    elif tag == "image":  # SVG <image href=...>
        href = attrs.get("href") or attrs.get("xlink:href")
        if href:
            _record_markup_url(findings, "img-src", href, rel, own_hosts)
    elif tag in ("a", "area"):
        href = attrs.get("href", "").strip()
        if href.lower().startswith("javascript:"):
            _record(findings, "script-src", "'unsafe-inline'", rel)
            _scan_js(href[len("javascript:"):], rel, findings, own_hosts)
    elif tag == "embed":
        if attrs.get("src"):
            _record_markup_url(findings, "frame-src", attrs["src"], rel, own_hosts)
    elif tag == "object":
        if attrs.get("data"):
            _record_markup_url(findings, "frame-src", attrs["data"], rel, own_hosts)
    elif tag == "meta":
        key = (attrs.get("property", "") or attrs.get("name", "")).lower()
        if key in ("og:image", "og:image:url", "twitter:image"):
            _record_markup_url(findings, "img-src", attrs.get("content", ""), rel, own_hosts)


def _scan_markup(
    text: str, rel: str, findings: dict, own_hosts: set[str], *, php: bool = False
) -> list[tuple[int, int]]:
    events, inactive = _tokenize_markup(text, php=php)
    for event in events:
        kind = event[0]
        if kind == "tag":
            _handle_tag_attrs(event[1], event[2], rel, findings, own_hosts)
        elif kind == "script":
            _kind, attrs, body, _closed, _start, _end = event
            if not _is_js_script_type(attrs.get("type", "")):
                continue
            _handle_tag_attrs("script", attrs, rel, findings, own_hosts)
            if body.strip():
                if "src" not in attrs:
                    _record(findings, "script-src", "'unsafe-inline'", rel)
                _scan_js(body, rel, findings, own_hosts)
        elif kind == "style":
            _kind, attrs, body, _closed, _start, _end = event
            _handle_tag_attrs("style", attrs, rel, findings, own_hosts)
            if body.strip():
                _record(findings, "style-src", "'unsafe-inline'", rel)
                _scan_css(body, rel, findings, own_hosts)
    return inactive


def _scan_php_api_urls(
    text: str,
    inactive_spans: list[tuple[int, int]],
    rel: str,
    findings: dict,
    own_hosts: set[str],
) -> None:
    """Classify fetch/axios/WebSocket/ajax/cURL/createClient URLs in PHP code.

    Inactive spans (comments, CDATA, declarations and non-JavaScript
    ``<script type>`` data blocks) are skipped.
    """
    for entry in _PHP_API_PATTERNS:
        for match in entry.finditer(text):
            if _in_spans(match.start(), inactive_spans):
                continue
            url = _trim_url_token(match.group(1), code=True)
            _record_origin(findings, "connect-src", url, rel, own_hosts)
    for match in _URL_RE.finditer(text):
        if _in_spans(match.start(), inactive_spans):
            continue
        url = _trim_url_token(match.group(0), code=True)
        if url.lower().startswith(("ws://", "wss://")):
            _record_origin(findings, "connect-src", url, rel, own_hosts)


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


def _scan_js(text: str, rel: str, findings: dict, own_hosts: set[str]) -> None:
    # Real API call sites: the URL literal is immediately the call argument.
    for entry in _PHP_API_PATTERNS:
        for api_match in entry.finditer(text):
            url = _trim_url_token(api_match.group(1), code=True)
            _record_origin(findings, "connect-src", url, rel, own_hosts)
    for match in _URL_RE.finditer(text):
        url = _trim_url_token(match.group(0), code=True)
        before = text[max(0, match.start() - 140):match.start()].lower()
        runtime = _runtime_url_directive(text, match.start())
        if url.lower().startswith(("ws://", "wss://")):
            directive = "connect-src"
        elif runtime is not None:
            directive = runtime
        elif re.search(r"importscript[s]?\s*\(\s*['\"`]?$", before):
            directive = "script-src"
        elif re.search(r"import\s*\(\s*['\"`]?$", before):
            directive = "script-src"
        elif re.search(r"createclient\s*\(\s*['\"`]?$", before):
            directive = "connect-src"
        elif re.search(
            r"(?:fetch|xmlhttprequest|\.open\s*\(|websocket|eventsource|"
            r"sendbeacon|axios|\.ajax)\s*[\(\.]?",
            before[-80:],
        ):
            # A bare URL literal after an API-name mention gets no directive;
            # real call sites were already recorded by the API patterns above.
            continue
        else:
            directive = _classify_by_extension(url)
            if directive is None:
                # A plain JS URL literal gets no directive by default.
                continue
        _record_origin(findings, directive, url, rel, own_hosts)


def _scan_css(text: str, rel: str, findings: dict, own_hosts: set[str]) -> None:
    import_spans: list[tuple[int, int]] = []
    for match in _CSS_IMPORT_RE.finditer(text):
        import_spans.append((match.start(), match.end()))
        raw = _trim_url_token(_css_match_value(match))
        if _record_data_image(findings, raw, rel):
            continue
        _record_origin(findings, "style-src", raw, rel, own_hosts)

    font_spans = [(m.start(), m.end()) for m in _FONT_FACE_RE.finditer(text)]

    def in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
        return any(start <= pos < end for start, end in spans)

    for match in _CSS_URL_RE.finditer(text):
        if in_spans(match.start(), import_spans):
            continue
        raw = _trim_url_token(_css_match_value(match))
        if _record_data_image(findings, raw, rel):
            continue
        origin = _origin_from_url(raw)
        if not origin:
            continue
        host = origin.split("://", 1)[1]
        if host.startswith("["):
            host = host[1:].split("]", 1)[0]
        else:
            host = host.split(":", 1)[0]
        if _own_host(host, own_hosts):
            continue
        if in_spans(match.start(), font_spans) or urlsplit(raw).path.lower().endswith(_FONT_EXT):
            directive = "font-src"
        else:
            directive = "img-src"
        _record(findings, directive, origin, rel)


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def scan(root: os.PathLike[str] | str, own_hosts: object = None) -> dict:
    """Scan ``root`` and return the findings used by :func:`policy_from`."""
    root_path = Path(root)
    if not root_path.exists():
        raise ValueError(f"content root does not exist: {root_path}")
    if not root_path.is_dir():
        raise ValueError(f"content root is not a directory: {root_path}")
    try:
        with os.scandir(root_path) as iterator:
            next(iterator, None)
    except OSError as exc:
        raise ValueError(f"content root is not readable: {root_path} ({exc})") from exc
    root_path = root_path.resolve()
    own = _normalise_own_hosts(own_hosts)
    findings: dict = {"root": str(root_path), "files_scanned": 0, "files_skipped": [], "directives": {}}

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dirnames[:] = sorted(
            name for name in dirnames
            if (not name.startswith(".") or name == ".well-known")
            and not os.path.islink(os.path.join(dirpath, name))
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root_path).as_posix()
            suffix = path.suffix.lower()
            if suffix not in SCAN_SUFFIXES:
                continue
            if path.is_symlink():
                target = path.resolve()
                if not _within(target, root_path) or not target.is_file():
                    findings["files_skipped"].append(rel)
                    continue
                source = target
            else:
                source = path
            try:
                stat = source.stat()
                if not source.is_file() or stat.st_size > MAX_FILE_BYTES:
                    findings["files_skipped"].append(rel)
                    continue
                data = source.read_bytes()
            except OSError:
                findings["files_skipped"].append(rel)
                continue
            if b"\x00" in data[:8192]:
                findings["files_skipped"].append(rel)
                continue
            text = data.decode("utf-8", errors="ignore")
            findings["files_scanned"] += 1
            if suffix == ".php":
                text = _php_unescape(text)
            if suffix in (".css", ".js", ".mjs"):
                # These suffixes have no markup tokens; data: tokens are scanned whole.
                if _DATA_IMAGE_RE.search(text):
                    _record(findings, "img-src", "data:", rel)
                if _DATA_FONT_RE.search(text):
                    _record(findings, "font-src", "data:", rel)
            if suffix == ".php":
                # PHP files use the same quote/comment/CDATA-aware tokenizer as
                # HTML but treat ``<?``/``<?php``/``<?=`` as plain PHP text
                # (not declarations), so tags, scripts and styles emitted from
                # PHP code are still extracted; comments/CDATA stay inactive.
                inactive = _scan_markup(text, rel, findings, own, php=True)
                masked = _mask_spans(text, inactive)
                if _DATA_IMAGE_RE.search(masked):
                    _record(findings, "img-src", "data:", rel)
                if _DATA_FONT_RE.search(masked):
                    _record(findings, "font-src", "data:", rel)
                _scan_php_api_urls(masked, [], rel, findings, own)
            elif suffix in (".html", ".htm", ".svg"):
                inactive = _scan_markup(text, rel, findings, own)
                masked = _mask_spans(text, inactive)
                if _DATA_IMAGE_RE.search(masked):
                    _record(findings, "img-src", "data:", rel)
                if _DATA_FONT_RE.search(masked):
                    _record(findings, "font-src", "data:", rel)
            elif suffix == ".css":
                _scan_css(text, rel, findings, own)
            elif suffix in (".js", ".mjs"):
                _scan_js(text, rel, findings, own)
            elif suffix in (".xml", ".txt") and _ASSET_TAG_RE.search(text):
                # Text-only by default; only an actual asset tag makes it markup.
                inactive = _scan_markup(text, rel, findings, own)
                masked = _mask_spans(text, inactive)
                if _DATA_IMAGE_RE.search(masked):
                    _record(findings, "img-src", "data:", rel)
                if _DATA_FONT_RE.search(masked):
                    _record(findings, "font-src", "data:", rel)
            # .json and tag-free .xml/.txt contribute no CSP origins.
    return findings


def policy_from(findings: dict) -> str:
    """Build the derived CSP from scanner findings (fixed order and tail)."""
    directives = findings.get("directives", {}) if isinstance(findings, dict) else {}
    parts = ["default-src 'self'"]
    for directive in DIRECTIVE_ORDER:
        bucket = directives.get(directive) or {}
        if not bucket:
            continue
        keywords: list[str] = []
        if "'unsafe-inline'" in bucket:
            keywords.append("'unsafe-inline'")
        if "data:" in bucket:
            keywords.append("data:")
        origins = sorted(token for token in bucket if token not in ("'unsafe-inline'", "data:"))
        if not (keywords or origins):
            continue
        sources = ["'self'", *keywords, *origins]
        parts.append(f"{directive} {' '.join(sources)}")
    parts.append(FIXED_TAIL)
    policy = "; ".join(parts)
    return validate_policy(policy)


def count_origins(policy: str) -> int:
    """Count distinct concrete origins (scheme://...) named in a policy."""
    tokens = re.split(r"[\s;]+", policy or "")
    return len({token for token in tokens if "://" in token})


def report_text(findings: dict, policy: str) -> str:
    lines = [
        "Content-Security-Policy derivation report",
        f"root: {findings.get('root', '')}",
        f"files scanned: {findings.get('files_scanned', 0)}",
    ]
    skipped = findings.get("files_skipped") or []
    if skipped:
        lines.append(f"files skipped: {', '.join(str(item) for item in skipped)}")
    lines.append(f"policy: {policy}")
    directives = findings.get("directives", {})
    found = False
    for directive in DIRECTIVE_ORDER:
        bucket = directives.get(directive) or {}
        if not bucket:
            continue
        found = True
        lines.append(f"{directive}:")
        for token in sorted(bucket):
            entry = bucket[token]
            examples = ", ".join(entry.get("examples", []))
            lines.append(
                f"  {token}  count={entry.get('count', 0)}  examples: {examples or '-'}"
            )
    for directive in sorted(set(directives) - set(DIRECTIVE_ORDER)):
        lines.append(f"{directive}: (unexpected directive ignored by policy)")
    if not found:
        lines.append("no external origins or inline script/style found")
    return "\n".join(lines) + "\n"


def _write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    os.chmod(path, 0o600)


def _write_report(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _write_outputs(write_path: Path, policy: str, report: str) -> None:
    validate_policy(policy)
    env_text = f"CSP={policy}\nEXPORTED_AT={_now()}\n"
    _write_private(write_path, env_text)
    _write_report(write_path.parent / "csp-report.txt", report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="derive a CSP from webroot content")
    parser.add_argument("--root", help="webroot directory to scan")
    parser.add_argument("--own-host", action="append", default=[], help="own host (repeatable)")
    parser.add_argument("--domains", default="", help="configured domain set (space or comma separated)")
    parser.add_argument("--format", choices=("csp", "report", "json"), default="csp")
    parser.add_argument("--write", metavar="FILE", help="write csp.env here (mode 0600) + csp-report.txt")
    parser.add_argument("--validate", metavar="POLICY", help="validate a CSP policy and exit")
    parser.add_argument("--count-origins", metavar="POLICY", help="print the distinct origin count")
    args = parser.parse_args(argv)

    if args.count_origins is not None:
        print(count_origins(args.count_origins))
        return 0
    if args.validate is not None:
        try:
            validate_policy(args.validate)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    if not args.root:
        parser.error("--root is required unless --validate/--count-origins is used")

    own_hosts = list(args.own_host)
    own_hosts.extend(re.split(r"[,\s]+", args.domains))
    try:
        findings = scan(args.root, own_hosts=own_hosts)
        policy = policy_from(findings)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    report = report_text(findings, policy)
    if args.write:
        try:
            _write_outputs(Path(args.write), policy, report)
        except (ValueError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if args.format == "report":
        print(report, end="")
    elif args.format == "json":
        print(json.dumps({
            "policy": policy,
            "directives": findings.get("directives", {}),
            "files_scanned": findings.get("files_scanned", 0),
            "files_skipped": findings.get("files_skipped", []),
        }, indent=2, sort_keys=True))
    else:
        print(policy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
