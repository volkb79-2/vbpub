#!/usr/bin/env python3
"""httpdocs-relink - scan and rewrite absolute site-host links in an httpdocs tree.

Stdlib only. Default mode is a read-only scan; ``--apply`` (or the ``convert``
subcommand) rewrites ordinary content references to root-relative paths. The
tool never rewrites server configuration (.htaccess / *.conf) and reports every
manual-check item with a line number in a human-readable change log.
"""
from __future__ import annotations

import argparse
import datetime
import ipaddress
import json
import os
import re
import shlex
import stat
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

TOOL_NAME = "httpdocs-relink"
VERSION = "0.1.5"

REPORT_MD = "relink-changes.md"
PLAN_MD = "relink-changes.plan.md"
REPORT_JSON = "relink-report.json"
REPORT_FILES = {REPORT_MD, PLAN_MD, REPORT_JSON}

CONTENT_EXTS = {
    ".html",
    ".htm",
    ".css",
    ".js",
    ".mjs",
    ".cjs",
    ".json",
    ".xml",
    ".svg",
    ".txt",
    ".md",
    ".webmanifest",
}
PHP_EXTS = {".php", ".phtml", ".inc"}
CONFIG_EXTS = {".htaccess", ".conf"}
DEFAULT_EXTS = CONTENT_EXTS | PHP_EXTS | CONFIG_EXTS
JS_LIKE_EXTS = {".js", ".mjs", ".cjs", ".html", ".htm", ".php", ".phtml", ".inc", ".svg", ".xml"}
JS_SCRIPT_EXTS = {".js", ".mjs", ".cjs"}

LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
HOST_SEPARATORS = re.compile(r"[,\s]+")

# Generic URL match: http://, https://, or protocol-relative //host. The host
# requires at least one dot, so `// comment` in JS/CSS is not a match.
URL_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<scheme>https?://|//)"
    r"(?P<host>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+)"
    r"(?P<port>:\d+)?"
    r"(?P<rest>[/?#][^\s\"'<>`)\\]*)?",
    re.IGNORECASE,
)

SCRIPT_END_RE = re.compile(r"</script(?=[\s/>])", re.IGNORECASE)
RAW_TEXT_END_RE = {
    "script": re.compile(r"</script(?=[\s/>])", re.IGNORECASE),
    "style": re.compile(r"</style(?=[\s/>])", re.IGNORECASE),
}
RAW_TEXT_DOMAIN_BOUND_HINT = (
    "markup-shaped domain-bound reference inside a raw-text <script>/<style> body "
    "(runtime-emitted markup); left untouched — review manually"
)
JS_DOMAIN_BOUND_HINT = (
    "markup-shaped domain-bound reference inside a JS string literal "
    "(runtime-emitted markup); left untouched — review manually"
)
MAX_TAG_BYTES = 4096
JSON_LOOKBACK = 1024
BASE_RE = re.compile(r"<\s*base\b[^>]*\bhref\s*=", re.IGNORECASE)
ROBOTS_SITEMAP_RE = re.compile(r"^\s*Sitemap\s*:\s*$", re.IGNORECASE)
JSON_KEY_RE = re.compile(r"[\"'](?:url|@id)[\"']\s*:\s*[\"']\s*$", re.IGNORECASE)
FETCH_CALL_RE = re.compile(r"\b(?:fetch|axios(?:\.[A-Za-z]+)?)\s*\(", re.IGNORECASE)
PAYLOAD_RE = re.compile(
    r"\b(?:mail|header|curl_\w+|curl_init|curl_exec|curl_setopt|json_encode)\s*\("
    r"|\b(?:SELECT|INSERT|UPDATE|DELETE)\b"
    r"|\b(?:mysqli?_query|query)\s*\(",
    re.IGNORECASE,
)
CSP_RE = re.compile(r"\bHeader\s+(?:always\s+)?set\s+Content-Security-Policy\b", re.IGNORECASE)
CONFIG_DIRECTIVE_RE = re.compile(
    r"\b(?:RewriteCond|RewriteRule|Redirect|RedirectMatch|Header|ProxyPass|Alias|SetEnvIf)\b",
    re.IGNORECASE,
)
LOCATION_RE = re.compile(r"\b(?:window\.location|location\.(?:host|origin|protocol|href))\b", re.IGNORECASE)


class Refusal(Exception):
    """A refusal or I/O condition that exits 1 (not a usage error)."""


# ---------------------------------------------------------------------------
# validation / path helpers


def is_bare_hostname(value: Any) -> bool:
    """True for a bare DNS hostname: LABEL.LABEL..., no scheme, port or path."""
    if not isinstance(value, str) or not value or len(value) > 253:
        return False
    labels = value.split(".")
    if len(labels) < 2 or not all(LABEL_RE.fullmatch(label) for label in labels):
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return True
    return False


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an integer: {value!r}") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive integer: {value!r}")
    return number


def _norm_exts(values: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for raw in values:
        for part in str(raw).split(","):
            token = part.strip().lower()
            if not token:
                continue
            if not token.startswith("."):
                token = "." + token
            out.add(token)
    return out


def _file_ext(name: str) -> str:
    lower = name.lower()
    if lower == ".htaccess":
        return ".htaccess"
    return os.path.splitext(lower)[1]


# ---------------------------------------------------------------------------
# CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description=(
            "Scan an httpdocs/webroot tree for absolute references to the site's own "
            "host(s). Default is a read-only scan; --apply (or the convert subcommand) "
            "rewrites ordinary content links to root-relative paths."
        ),
        epilog=(
            "Exit codes: 0 scan/apply ok; 1 refused or I/O error; 2 usage error."
        ),
    )
    parser.add_argument("action", nargs="?", choices=("scan", "convert"), default="scan",
                        help="scan (read-only, default) or convert (same as --apply)")
    parser.add_argument("--root", required=True, help="content directory to scan")
    parser.add_argument("--old-host", action="append", default=[], metavar="HOST",
                        help="site host currently used in content; repeatable")
    parser.add_argument("--new-domain", metavar="HOST",
                        help="canonical new bare host for domain-bound references")
    parser.add_argument("--apply", action="store_true", help="perform the rewrites")
    parser.add_argument("--dry-run", action="store_true", help="never write content files")
    parser.add_argument("--report-dir", metavar="DIR",
                        help="output directory (default: <cwd>/relink-report)")
    parser.add_argument("--allow-report-inside", action="store_true",
                        help="allow --report-dir / --backup-dir inside --root")
    parser.add_argument("--backup-dir", metavar="DIR",
                        help="original copies before rewrite (default: <report-dir>/backup)")
    parser.add_argument("--ext", action="append", default=[], metavar="EXT",
                        help="override scanned extensions (comma separated or repeatable)")
    parser.add_argument("--exclude-ext", action="append", default=[], metavar="EXT",
                        help="remove extensions from the scanned set")
    parser.add_argument("--include-php", dest="include_php", action="store_true",
                        help="rewrite PHP/PHTML/INC files (flagged review)")
    parser.add_argument("--no-php", dest="include_php", action="store_false",
                        help="report PHP references only (default)")
    parser.set_defaults(include_php=False)
    parser.add_argument("--max-file-bytes", type=_positive_int, default=5 * 1024 * 1024,
                        metavar="N", help="skip files larger than N bytes (default 5 MiB)")
    parser.add_argument("--quiet", action="store_true", help="suppress informational output")
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {VERSION}")
    return parser


# ---------------------------------------------------------------------------
# URL / line classification


_TAG_NAME_START = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_TAG_START_NEXT = _TAG_NAME_START + "/"


def _tag_name(tag: str) -> str:
    match = re.match(r"<\s*([A-Za-z][A-Za-z0-9:_-]*)", tag)
    return match.group(1).lower() if match else ""


def _tag_attrs(tag: str) -> dict[str, str]:
    """Parse tag attributes quote-aware; '>' inside a quoted value stays in the value.

    An unquoted value drops a trailing '/' before '>'. The consumer-example CSP
    hooks' _parse_start_tag keeps '/' in unquoted values per HTML5; this
    declared divergence is intentional and pinned by the relink tests.
    """
    attrs: dict[str, str] = {}
    match = re.match(r"<\s*[A-Za-z][A-Za-z0-9:_-]*", tag)
    i = match.end() if match else 1
    length = len(tag)
    while i < length:
        char = tag[i]
        if char in " \t\r\n\f/":
            i += 1
            continue
        if char == ">":
            break
        start = i
        while i < length and tag[i] not in " \t\r\n\f=>/\"'":
            i += 1
        name = tag[start:i].lower()
        if not name:
            i += 1
            continue
        while i < length and tag[i] in " \t\r\n\f":
            i += 1
        value = ""
        if i < length and tag[i] == "=":
            i += 1
            while i < length and tag[i] in " \t\r\n\f":
                i += 1
            if i < length and tag[i] in "\"'":
                quote = tag[i]
                i += 1
                vstart = i
                while i < length and tag[i] != quote:
                    i += 1
                value = tag[vstart:i]
                if i < length:
                    i += 1
            else:
                vstart = i
                while i < length and tag[i] not in " \t\r\n\f>":
                    if tag[i] == "/":
                        after = i + 1
                        while after < length and tag[after] in " \t\r\n\f":
                            after += 1
                        if after < length and tag[after] == ">":
                            break
                    i += 1
                value = tag[vstart:i]
        attrs.setdefault(name, value)
    return attrs


def _tag_spans(text: str) -> list[tuple[int, int, bool]]:
    """Return (start, end, closed) spans for markup tags, quote-aware.

    One linear tokenizer models the markup states explicitly:

    * text (default): ordinary characters; a URL here has no enclosing tag.
    * comment opener ``<!--``: not a tag; only the opener is consumed and the
      interior continues in text state, so apostrophes/quotes inside a comment
      never open attribute-quote state and never hide following markup.
    * CDATA opener ``<![CDATA[``: same as a comment opener -- only the opener is
      consumed, and the interior continues in text state.
    * other declarations (``<!...>`` / ``<?...>``): consumed through the next
      ``>`` (or to EOF when unclosed) without producing a tag span; a URL inside
      them is text.
    * tag: ``<`` followed by an ASCII letter or ``/``; a quote-aware scan to the
      first ``>`` outside ``'``/``"`` quotes. A ``<`` inside a quoted attribute
      value never starts a tag. A stray unquoted ``<`` followed by a letter or
      ``/``, or a tag longer than MAX_TAG_BYTES, makes the tag unprovable
      (closed=False); the over-long scan breaks at the cap.
    * raw text: after a closed ``<script ...>`` or ``<style ...>`` start tag,
      the body runs raw to the matching ``</script``/``</style`` (followed by
      whitespace, ``>`` or ``/``, through its ``>``) or to EOF. Nothing in the
      body is a tag, so a URL there has no enclosing tag.

    Spans never overlap.
    """
    spans: list[tuple[int, int, bool]] = []
    i = 0
    length = len(text)
    while i < length:
        if text[i] != "<" or i + 1 >= length:
            i += 1
            continue
        if text.startswith("<!--", i):
            i += 4
            continue
        if text.startswith("<![CDATA[", i):
            i += 9
            continue
        nxt = text[i + 1]
        if nxt in "!?":
            gt = text.find(">", i + 2)
            i = length if gt == -1 else gt + 1
            continue
        if nxt not in _TAG_START_NEXT:
            i += 1
            continue
        start = i
        j = i + 1
        quote = ""
        closed = False
        ambiguous = False
        too_long = False
        while j < length:
            ch = text[j]
            if quote:
                if ch == quote:
                    quote = ""
            elif ch in "\"'":
                quote = ch
            elif ch == ">":
                j += 1
                closed = True
                break
            elif ch == "<":
                if j + 1 < length and text[j + 1] in _TAG_START_NEXT:
                    break
                ambiguous = True
            j += 1
            if j - start > MAX_TAG_BYTES:
                too_long = True
                break
        if not closed or ambiguous or too_long:
            closed = False
        end = j
        if end <= start:
            end = start + 1
        spans.append((start, end, closed))
        if closed:
            name = _tag_name(text[start:end])
            end_re = RAW_TEXT_END_RE.get(name)
            if end_re is not None:
                match = end_re.search(text, end)
                if match is None:
                    break
                gt = text.find(">", match.end())
                if gt == -1:
                    spans.append((match.start(), length, False))
                    break
                spans.append((match.start(), gt + 1, True))
                i = gt + 1
                continue
        i = end
    return spans


def _raw_text_body_spans(
    text: str, tag_spans: list[tuple[int, int, bool]]
) -> list[tuple[int, int]]:
    """Return raw-text body spans for closed ``<script>``/``<style>`` start tags."""
    spans: list[tuple[int, int]] = []
    for idx, (start, end, closed) in enumerate(tag_spans):
        if not closed:
            continue
        name = _tag_name(text[start:end])
        end_re = RAW_TEXT_END_RE.get(name)
        if end_re is None:
            continue
        body_end = len(text)
        if idx + 1 < len(tag_spans):
            nstart, _nend, _nclosed = tag_spans[idx + 1]
            if end_re.match(text, nstart):
                body_end = nstart
        spans.append((end, body_end))
    return spans


def _tag_span_at(spans: list[tuple[int, int, bool]], pos: int) -> tuple[int, int, bool] | None:
    low, high = 0, len(spans)
    while low < high:
        mid = (low + high) // 2
        if spans[mid][0] <= pos:
            low = mid + 1
        else:
            high = mid
    idx = low - 1
    if idx < 0:
        return None
    start, end, _closed = spans[idx]
    if start <= pos < end:
        return spans[idx]
    return None


def enclosing_tag(
    text: str, pos: int, spans: list[tuple[int, int, bool]] | None = None
) -> tuple[str, bool]:
    """Return (tag, closed) for the markup tag containing pos in whole text.

    Tag scanning is quote-aware, so '>' inside a quoted attribute value does not
    end the tag. A tag split across lines is returned in full. When the tag is
    not closed (or exceeds the span cap, or contains an ambiguous unquoted '<'),
    the partial text before pos is returned with closed=False so the caller
    reports the URL as manual instead of rewriting it.
    """
    if spans is None:
        spans = _tag_spans(text)
    span = _tag_span_at(spans, pos)
    if span is None:
        return "", True
    start, end, closed = span
    if closed:
        return text[start:end], True
    return text[start:pos], False


def _template_lex(
    text: str, i: int, spans: list[tuple[int, int, bool]]
) -> tuple[int, bool]:
    """Consume one backtick literal at text[i], recording nested literals too."""
    start = i
    j = i + 1
    length = len(text)
    has_interp = False
    while j < length:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "`":
            spans.append((start, j, has_interp))
            return j + 1, has_interp
        if ch == "$" and j + 1 < length and text[j + 1] == "{":
            has_interp = True
            j = _skip_js_expr(text, j + 2, spans)
            continue
        j += 1
    spans.append((start, length, has_interp))
    return length, has_interp


def _skip_js_expr(text: str, i: int, spans: list[tuple[int, int, bool]]) -> int:
    """Skip a ${...} expression body, tracking braces, strings and nested literals."""
    j = i
    length = len(text)
    depth = 1
    while j < length and depth > 0:
        ch = text[j]
        if ch in "\"'":
            quote = ch
            j += 1
            while j < length:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                j += 1
            continue
        if ch == "`":
            j, _ = _template_lex(text, j, spans)
            continue
        if ch == "/" and j + 1 < length and text[j + 1] == "/":
            j += 2
            while j < length and text[j] not in "\r\n":
                j += 1
            continue
        if ch == "/" and j + 1 < length and text[j + 1] == "*":
            j += 2
            while j + 1 < length and not (text[j] == "*" and text[j + 1] == "/"):
                j += 1
            j = min(length, j + 2)
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                j += 1
                break
        j += 1
    return j


def _template_spans(text: str) -> list[tuple[int, int, bool]]:
    """Return (start, end, has_interpolation) spans for backtick literals.

    Nesting-aware: a template literal inside a ${...} expression is tracked, and
    the outer literal keeps its true end across the nested literal.
    """
    spans: list[tuple[int, int, bool]] = []
    i = 0
    length = len(text)
    while i < length:
        if text[i] != "`":
            i += 1
            continue
        i, _ = _template_lex(text, i, spans)
    spans.sort()
    return spans


def in_template_with_interpolation(spans: list[tuple[int, int, bool]], pos: int) -> bool:
    """True when pos lies inside a backtick template literal with ${...}."""
    return any(start < pos <= end and has for start, end, has in spans)


def _is_ld_json_script_tag(tag: str) -> bool:
    if _tag_name(tag) != "script":
        return False
    attrs = _tag_attrs(tag)
    return attrs.get("type", "").split(";")[0].strip().lower() == "application/ld+json"


def _ld_json_spans(
    text: str, tag_spans: list[tuple[int, int, bool]] | None = None
) -> list[tuple[int, int]]:
    """Return whole-text spans for <script type="application/ld+json"> bodies."""
    if tag_spans is None:
        tag_spans = _tag_spans(text)
    spans: list[tuple[int, int]] = []
    for start, end, closed in tag_spans:
        if not closed:
            continue
        tag = text[start:end]
        if not _is_ld_json_script_tag(tag):
            continue
        close = SCRIPT_END_RE.search(text, end)
        body_end = close.start() if close else len(text)
        spans.append((start, body_end))
    return spans


def _in_ld_json(spans: list[tuple[int, int]], pos: int) -> bool:
    return any(start <= pos <= end for start, end in spans)


def _fetch_concat_spans(text: str) -> list[tuple[int, int]]:
    """Return whole-text spans for fetch()/axios() calls built with '+'.

    Only a '+' outside a quoted string/template counts, so a literal query
    string such as '?sum=a+b' is not treated as concatenation.
    """
    spans: list[tuple[int, int]] = []
    for match in FETCH_CALL_RE.finditer(text):
        i = match.end()
        depth = 1
        quote = ""
        has_plus = False
        while i < len(text) and depth > 0:
            char = text[i]
            if quote:
                if char == "\\":
                    i += 2
                    continue
                if char == quote:
                    quote = ""
            elif char in "\"'`":
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "+":
                has_plus = True
            i += 1
        if has_plus:
            spans.append((match.start(), i))
    return spans


def in_fetch_concat(spans: list[tuple[int, int]], pos: int) -> bool:
    return any(start <= pos <= end for start, end in spans)


def _spans_overlap(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(s < end and e > start for s, e in spans)


def _json_key_before(text: str, pos: int) -> bool:
    window = text[max(0, pos - JSON_LOOKBACK):pos]
    return bool(JSON_KEY_RE.search(window))


def _in_open_loc(text: str, pos: int) -> bool:
    lt = text.rfind("<", 0, pos)
    if lt == -1:
        return False
    return bool(re.match(r"<\s*loc\s*>\s*\Z", text[lt:pos], re.IGNORECASE))


def _meta_prop(tag: str) -> str:
    attrs = _tag_attrs(tag)
    return attrs.get("property", attrs.get("name", "")).lower()


def _tag_domain_bound(tag: str) -> bool:
    name = _tag_name(tag)
    attrs = _tag_attrs(tag)
    if name == "link":
        rel_tokens = attrs.get("rel", "").lower().split()
        if "canonical" in rel_tokens:
            return True
        if "alternate" in rel_tokens and "hreflang" in attrs:
            return True
    elif name == "meta":
        if _meta_prop(tag) == "og:url":
            return True
    elif name == "xhtml:link":
        return True
    return False


def _unescape_tag_text(tag: str) -> str:
    """Decode one level of JS/PHP backslash-escaped quotes for classification."""
    return tag.replace('\\"', '"').replace("\\'", "'")


def _embedded_tag_span(text: str, lt: int, limit: int) -> tuple[int, str | None]:
    """Scan a tag-shaped construct at text[lt]; return (stop, tag or None).

    Attribute quote state follows the decoded one-level escape form: a
    backslash before a quote is consumed with the quote as one unit, so an
    escaped ``\"`` closes/opens a quoted attribute value in the same place
    the decoded tag would. Plain markup has no backslashes and keeps exactly
    its existing quote behaviour. ``stop`` is the index where the scan ended
    (after ``>`` on success, or where it stopped on failure) so callers can
    advance linearly without rescanning.
    """
    j = lt + 1
    quote = ""
    closed = False
    ambiguous = False
    too_long = False
    while j < limit:
        ch = text[j]
        escaped = ch == "\\" and j + 1 < limit and text[j + 1] in "\"'"
        if escaped:
            ch = text[j + 1]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == ">":
            j += 2 if escaped else 1
            closed = True
            break
        elif ch == "<":
            if j + 1 < limit and text[j + 1] in _TAG_START_NEXT:
                break
            ambiguous = True
        j += 2 if escaped else 1
        if j - lt > MAX_TAG_BYTES:
            too_long = True
            break
    if not closed or ambiguous or too_long:
        return j, None
    return j, text[lt:j]


def _embedded_tag_spans(
    text: str, start: int, end: int
) -> list[tuple[int, int, bool]]:
    """Return (start, end, domain_bound) spans for embedded tags in [start, end).

    One linear pass over the range: each candidate is parsed once with
    escape-aware quote state and classified on its unescaped copy, while the
    returned span end stays in original text coordinates.
    """
    spans: list[tuple[int, int, bool]] = []
    i = start
    while i < end:
        if text[i] != "<" or i + 1 >= end or text[i + 1] not in _TAG_START_NEXT:
            i += 1
            continue
        stop, tag = _embedded_tag_span(text, i, end)
        if tag is None:
            i = max(i + 1, stop)
            continue
        spans.append((i, stop, _tag_domain_bound(_unescape_tag_text(tag))))
        i = stop
    return spans


def _embedded_span_at(
    spans: list[tuple[int, int, bool]], pos: int
) -> tuple[int, int, bool] | None:
    low, high = 0, len(spans)
    while low < high:
        mid = (low + high) // 2
        if spans[mid][0] <= pos:
            low = mid + 1
        else:
            high = mid
    idx = low - 1
    if idx < 0:
        return None
    start, end, _domain_bound = spans[idx]
    if start <= pos < end:
        return spans[idx]
    return None


def _raw_text_embedded_tag_spans(
    text: str, raw_spans: list[tuple[int, int]]
) -> list[tuple[int, int, bool]]:
    spans: list[tuple[int, int, bool]] = []
    for body_start, body_end in raw_spans:
        spans.extend(_embedded_tag_spans(text, body_start, body_end))
    return spans


def _js_string_literal_spans(text: str) -> list[tuple[int, int]]:
    """Return (start, end) content spans for JS single/double/template strings.

    Comments are skipped so quotes there never start a literal; backslash
    escapes are honoured; template ``${...}`` expressions are walked
    recursively and their nested string literals recorded too. Quotes inside
    regex literals are not distinguished (conservative and rare).
    """
    spans: list[tuple[int, int]] = []
    _js_string_walk(text, 0, len(text), spans, stop_at_brace=False)
    spans.sort()
    return spans


def _js_string_walk(
    text: str, i: int, limit: int, spans: list[tuple[int, int]], stop_at_brace: bool
) -> int:
    depth = 0
    while i < limit:
        ch = text[i]
        if ch == "/" and i + 1 < limit:
            nxt = text[i + 1]
            if nxt == "/":
                i += 2
                while i < limit and text[i] not in "\r\n":
                    i += 1
                continue
            if nxt == "*":
                i += 2
                while i + 1 < limit and not (text[i] == "*" and text[i + 1] == "/"):
                    i += 1
                i = min(limit, i + 2)
                continue
        if ch in "\"'":
            quote = ch
            start = i + 1
            j = start
            while j < limit:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == quote:
                    break
                j += 1
            end = min(j, limit)
            spans.append((start, end))
            i = min(limit, end + 1) if j < limit else limit
            continue
        if ch == "`":
            i = _js_template_walk(text, i + 1, limit, spans)
            continue
        if stop_at_brace:
            if ch == "{":
                depth += 1
            elif ch == "}":
                if depth == 0:
                    return i + 1
                depth -= 1
        i += 1
    return limit


def _js_template_walk(
    text: str, i: int, limit: int, spans: list[tuple[int, int]]
) -> int:
    seg_start = i
    while i < limit:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "`":
            spans.append((seg_start, min(i, limit)))
            return min(limit, i + 1)
        if ch == "$" and i + 1 < limit and text[i + 1] == "{":
            spans.append((seg_start, i))
            i = _js_string_walk(text, i + 2, limit, spans, stop_at_brace=True)
            seg_start = i
            continue
        i += 1
    spans.append((seg_start, limit))
    return limit


def _js_literal_embedded_tag_spans(text: str) -> list[tuple[int, int, bool]]:
    spans: list[tuple[int, int, bool]] = []
    for start, end in _js_string_literal_spans(text):
        spans.extend(_embedded_tag_spans(text, start, end))
    return spans


def config_manual_category(line: str, old_hosts: set[str]) -> str | None:
    """Classify a server-config line that hard-codes a host or CSP origins."""
    if CSP_RE.search(line):
        return "server-config-csp"
    normalized = line.replace("\\.", ".")
    lowered = normalized.lower()
    old_present = any(host in lowered for host in old_hosts)
    if old_present and (CONFIG_DIRECTIVE_RE.search(line) or "//" in normalized):
        return "server-config"
    return None


def _root_tail(rest: str) -> str:
    """Normalise a URL tail to one leading slash (bare host -> '/')."""
    if not rest:
        return "/"
    if rest.startswith("?") or rest.startswith("#"):
        return "/" + rest
    tail = rest if rest.startswith("/") else "/" + rest
    return re.sub(r"^/+", "/", tail)


def content_path(rest: str) -> str:
    """Turn a URL tail into a root-relative path (bare host -> '/')."""
    return _root_tail(rest)


def canonical_url(new_domain: str, rest: str) -> str:
    return f"https://{new_domain}{_root_tail(rest)}"


def _trimmed_rest(raw_rest: str) -> tuple[str, int]:
    """Strip trailing sentence punctuation from a matched URL tail."""
    rest = raw_rest
    removed = 0
    while rest and rest[-1] in ".,;:":
        rest = rest[:-1]
        removed += 1
    return rest, removed


def _truncate(value: str, limit: int = 120) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# report rendering


def _line_label(line_numbers: list[int]) -> str:
    ordered = sorted(set(line_numbers))
    if not ordered:
        return "?"
    if len(ordered) == 1:
        return f"L{ordered[0]}"
    if ordered[-1] - ordered[0] == len(ordered) - 1:
        return f"L{ordered[0]}-L{ordered[-1]}"
    return ",".join(f"L{n}" for n in ordered)


def render_markdown(
    *,
    report: dict[str, Any],
    command_line: str,
    root_display: str,
    timestamp: str,
    mode_label: str,
) -> str:
    summary = report["summary"]
    findings = report["findings"]
    manual = report["manual"]
    third_party = report["third_party"]
    skipped = report["skipped"]

    out: list[str] = []
    out.append("# httpdocs-relink change log")
    out.append("")
    out.append(f"- Command: `{command_line}`")
    out.append(f"- Root: `{root_display}`")
    old_hosts = report["old_hosts"]
    out.append("- Old hosts: " + (", ".join(f"`{h}`" for h in old_hosts) if old_hosts else "(not supplied)"))
    new_domain = report["new_domain"]
    out.append(f"- New domain: {('`' + new_domain + '`') if new_domain else '(not supplied)'}")
    out.append(f"- Timestamp: {timestamp}")
    out.append(f"- Mode: {mode_label}")
    out.append("")

    out.append("## Summary")
    out.append("")
    out.append("| Metric | Value |")
    out.append("|---|---|")
    out.append(f"| Files scanned | {summary['files_scanned']} |")
    out.append(f"| Files changed | {summary['files_changed']} |")
    out.append(f"| Total replacements | {summary['replacements']} |")
    per_rule = summary["per_rule"]
    out.append(f"| Rule content | {per_rule.get('content', 0)} |")
    out.append(f"| Rule domain-bound | {per_rule.get('domain-bound', 0)} |")
    out.append(f"| Rule review | {per_rule.get('review', 0)} |")
    for host, count in summary["per_old_host"].items():
        out.append(f"| Old host `{host}` | {count} |")
    out.append(f"| Third-party origins | {summary['third_party_origins']} |")
    out.append(f"| Manual checks | {summary['manual_checks']} |")
    out.append(f"| Skipped files | {summary['skipped']} |")
    out.append("")

    out.append("## Changed files")
    out.append("")
    if not findings:
        out.append("No files had replacements.")
        out.append("")
    for rel in sorted(findings):
        items = findings[rel]
        out.append(f"### `{rel}`")
        out.append("")
        counts = Counter(item["category"] for item in items)
        out.append("Rule counts: " + ", ".join(f"{k}={counts[k]}" for k in sorted(counts)))
        out.append("")
        grouped: list[tuple[tuple[str, str, str], list[int]]] = []
        for item in items:
            key = (item["category"], _truncate(item["old"]), _truncate(item["new"]))
            if grouped and grouped[-1][0] == key:
                grouped[-1][1].append(item["line"])
            else:
                grouped.append((key, [item["line"]]))
        for (category, old, new), lines in grouped:
            suffix = f" (×{len(lines)})" if len(lines) > 1 else ""
            out.append(f"- {_line_label(lines)}: {category} — {old} → {new}{suffix}")
        out.append("")

    out.append("## Needs manual check")
    out.append("")
    per_file_manual: dict[str, list[dict[str, Any]]] = defaultdict(list)
    global_manual: list[dict[str, Any]] = []
    for entry in manual:
        if entry.get("file"):
            per_file_manual[entry["file"]].append(entry)
        else:
            global_manual.append(entry)
    if not per_file_manual and not global_manual:
        out.append("No manual-check items were found.")
        out.append("")
    for rel in sorted(per_file_manual):
        out.append(f"### `{rel}`")
        out.append("")
        for entry in sorted(per_file_manual[rel], key=lambda e: (e["line"], e["category"], e["text"])):
            label = f"L{entry['line']}" if entry.get("line") else "(file)"
            hint = f" — {entry['hint']}" if entry.get("hint") else ""
            out.append(f"- {label}: {entry['category']} — {_truncate(entry['text'], 200)}{hint}")
        out.append("")
    if global_manual:
        out.append("### Global reminders")
        out.append("")
        for entry in global_manual:
            hint = f" — {entry['hint']}" if entry.get("hint") else ""
            out.append(f"- {entry['category']}: {entry['text']}{hint}")
        out.append("")

    out.append("## Third-party origins left untouched (verify they are still reachable and correct)")
    out.append("")
    if not third_party:
        out.append("None.")
    else:
        for item in third_party:
            files = ", ".join(f"`{f}`" for f in item["files"])
            out.append(f"- `{item['origin']}`: {item['count']} reference(s) in {files}")
    out.append("")

    out.append("## Skipped files")
    out.append("")
    if not skipped:
        out.append("None.")
    else:
        by_ext = summary.get("skipped_by_extension", {})
        if by_ext:
            out.append("Skipped by extension: " + ", ".join(
                f"`{ext}`={count}" for ext, count in sorted(by_ext.items())
            ))
            out.append("")
        for item in skipped:
            detail = f" ({item['detail']})" if item.get("detail") else ""
            out.append(f"- `{item['file']}`: {item['reason']}{detail}")
    out.append("")

    no_change = max(int(summary["files_scanned"]) - int(summary["files_changed"]), 0)
    out.append(f"Files with no changes: {no_change}")
    out.append("")
    return "\n".join(out)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def atomic_write_bytes(path: Path, data: bytes, mode: int) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".relink-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, stat.S_IMODE(mode))
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# scanning core


class ScanContext:
    def __init__(
        self,
        *,
        root: Path,
        report_dir: Path,
        backup_dir: Path,
        scan_exts: set[str],
        old_hosts: list[str],
        new_domain: str | None,
        include_php: bool,
        max_file_bytes: int,
    ) -> None:
        self.root = root
        self.report_dir = report_dir
        self.backup_dir = backup_dir
        self.scan_exts = scan_exts
        self.old_hosts = old_hosts
        self.old_host_set = set(old_hosts)
        self.new_domain = new_domain
        self.include_php = include_php
        self.max_file_bytes = max_file_bytes

        self.files_scanned = 0
        self.findings: dict[str, list[dict[str, Any]]] = {}
        self.manual: list[dict[str, Any]] = []
        self._manual_seen: set[tuple[Any, ...]] = set()
        self.third_party_counts: Counter[str] = Counter()
        self.third_party_files: dict[str, set[str]] = defaultdict(set)
        self.skipped: list[dict[str, Any]] = []
        self.binary_counts: Counter[str] = Counter()
        self.old_host_counts: Counter[str] = Counter()
        self.pending: list[dict[str, Any]] = []
        self.host_counts: Counter[str] = Counter()
        self.signal_hosts: set[str] = set()
        self.detection_mode = not old_hosts

    def add_manual(self, rel: str | None, line: int, category: str, text: str, hint: str = "") -> None:
        entry = {
            "file": rel,
            "line": int(line),
            "category": category,
            "text": str(text)[:500],
            "hint": hint,
        }
        key = (entry["file"], entry["line"], entry["category"], entry["text"], entry["hint"])
        if key in self._manual_seen:
            return
        self._manual_seen.add(key)
        self.manual.append(entry)

    def add_skip(self, rel: str, reason: str, detail: str = "") -> None:
        entry = {"file": rel, "reason": reason}
        if detail:
            entry["detail"] = detail
        self.skipped.append(entry)

    # -- tree walk ---------------------------------------------------------

    def walk(self) -> list[tuple[str, Path]]:
        collected: list[tuple[str, Path]] = []

        def visit(directory: Path) -> None:
            try:
                entries = sorted(os.scandir(directory), key=lambda e: e.name)
            except OSError as exc:
                rel = "." if directory == self.root else directory.relative_to(self.root).as_posix()
                self.add_manual(rel, 0, "unreadable", f"unreadable: {exc}", "directory could not be listed")
                self.add_skip(rel, "unreadable", str(exc))
                return
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(self.root).as_posix()
                if entry.is_symlink():
                    self.add_skip(rel, "symlink", "symlinks are never followed or rewritten")
                    self.add_manual(rel, 0, "symlink", rel, "symlink skipped; never followed")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    resolved = path.resolve()
                    if resolved == self.backup_dir or _inside(resolved, self.backup_dir):
                        continue
                    if self.report_dir != self.root and (
                        resolved == self.report_dir or _inside(resolved, self.report_dir)
                    ):
                        continue
                    visit(path)
                    continue
                if entry.is_file(follow_symlinks=False):
                    collected.append((rel, path))
                    continue
                self.add_skip(rel, "special", "not a regular file")

        visit(self.root)
        collected.sort(key=lambda item: item[0])
        return collected

    # -- detection / per-file processing ----------------------------------

    def process_file(self, rel: str, path: Path) -> None:
        ext = _file_ext(path.name)
        if ext not in self.scan_exts:
            self.add_skip(rel, "unsupported-extension", f"extension {ext or '(none)'} skipped")
            self.binary_counts[ext or "(none)"] += 1
            return
        if self.report_dir == self.root and path.name in REPORT_FILES:
            self.add_skip(rel, "report-file", "generated report file skipped")
            return
        try:
            st = path.stat()
        except OSError as exc:
            self.add_skip(rel, "unreadable", str(exc))
            self.add_manual(rel, 0, "unreadable", f"unreadable: {exc}", "file was not read or changed")
            return
        if st.st_size > self.max_file_bytes:
            self.add_skip(rel, "size", f"{st.st_size} bytes > {self.max_file_bytes}")
            self.add_manual(rel, 0, "size", rel, f"larger than --max-file-bytes {self.max_file_bytes}; skipped")
            return
        try:
            original = path.read_bytes()
        except OSError as exc:
            self.add_skip(rel, "unreadable", str(exc))
            self.add_manual(rel, 0, "unreadable", f"unreadable: {exc}", "file was not read or changed")
            return
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            self.add_skip(rel, "encoding", f"not valid UTF-8: {exc}")
            self.add_manual(rel, 0, "encoding", rel, "file is not valid UTF-8; not touched")
            return

        self.files_scanned += 1

        if self.detection_mode:
            self._collect_detection(text, rel, ext, path.name.lower())
            return

        is_config = ext in CONFIG_EXTS
        if is_config:
            self._scan_config(text, rel)
            return

        self._scan_content(text, rel, ext, path.name.lower(), path, st.st_mode, original)

    def _collect_detection(self, text: str, rel: str, ext: str, name_lower: str) -> None:
        for line in text.splitlines():
            for match in URL_RE.finditer(line):
                host = match.group("host").lower()
                self.host_counts[host] += 1
            low = line.lower()
            if ext in CONFIG_EXTS:
                if "httphost" in low.replace("{", "").replace("_", "") or "http_host" in low:
                    after = line
                    normalized = after.replace("\\.", ".")
                    for token in re.findall(
                        r"(?<![A-Za-z0-9.-])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![A-Za-z0-9.-])",
                        normalized,
                    ):
                        self.signal_hosts.add(token.lower())
                if "rewriterule" in low or "rewritecond" in low:
                    for match in URL_RE.finditer(line):
                        self.signal_hosts.add(match.group("host").lower())
            else:
                signal_line = False
                if "canonical" in low and "rel" in low:
                    signal_line = True
                if "og:url" in low:
                    signal_line = True
                if "<loc>" in low:
                    signal_line = True
                if name_lower == "robots.txt" and low.strip().startswith("sitemap:"):
                    signal_line = True
                if signal_line:
                    for match in URL_RE.finditer(line):
                        self.signal_hosts.add(match.group("host").lower())

    def _scan_config(self, text: str, rel: str) -> None:
        for lineno, raw in enumerate(text.splitlines(), start=1):
            category = config_manual_category(raw, self.old_host_set)
            if category:
                hint = ""
                if category == "server-config-csp":
                    hint = "CSP origins are hard-coded; review them for the new domain"
                else:
                    hint = "server config is never auto-rewritten; regenerate host rules for the new domain"
                self.add_manual(rel, lineno, category, raw.strip(), hint)

    def _scan_content(
        self,
        text: str,
        rel: str,
        ext: str,
        name_lower: str,
        path: Path,
        mode: int,
        original: bytes,
    ) -> None:
        lines = text.splitlines(keepends=True)
        tag_spans = _tag_spans(text)
        raw_text_spans = _raw_text_body_spans(text, tag_spans)
        ld_spans = _ld_json_spans(text, tag_spans)
        template_spans = _template_spans(text)
        fetch_spans = _fetch_concat_spans(text)
        raw_embedded_spans = (
            []
            if ext in JS_SCRIPT_EXTS
            else _raw_text_embedded_tag_spans(text, raw_text_spans)
        )
        js_embedded_spans = (
            _js_literal_embedded_tag_spans(text) if ext in JS_SCRIPT_EXTS else []
        )
        new_lines: list[str] = []
        file_findings: list[dict[str, Any]] = []
        line_start = 0

        for lineno, raw_line in enumerate(lines, start=1):
            if raw_line.endswith("\r\n"):
                content, ending = raw_line[:-2], "\r\n"
            elif raw_line.endswith("\n"):
                content, ending = raw_line[:-1], "\n"
            elif raw_line.endswith("\r"):
                content, ending = raw_line[:-1], "\r"
            else:
                content, ending = raw_line, ""

            original_content = content
            line_end = line_start + len(original_content)

            replacements: list[tuple[int, int, str]] = []
            line_template_url = False

            for match in URL_RE.finditer(original_content):
                host = match.group("host").lower()
                scheme = match.group("scheme").lower()
                port = match.group("port") or ""
                abs_pos = line_start + match.start()
                if host not in self.old_host_set:
                    if self.new_domain and host == self.new_domain:
                        continue
                    origin = (scheme if scheme.startswith("http") else "//") + host + port
                    self.third_party_counts[origin] += 1
                    self.third_party_files[origin].add(rel)
                    if scheme == "http://":
                        self.add_manual(
                            rel,
                            lineno,
                            "mixed-content",
                            match.group(0),
                            "plain http:// third-party URL is mixed content under HTTPS",
                        )
                    continue

                self.old_host_counts[host] += 1
                raw_rest = match.group("rest") or ""
                rest, removed = _trimmed_rest(raw_rest)
                match_end = match.end() - removed
                old_text = original_content[match.start():match_end]

                tag, tag_closed = enclosing_tag(text, abs_pos, tag_spans)
                tag_lower = tag.lower()

                if not tag_closed:
                    if _tag_domain_bound(tag) or _in_open_loc(text, abs_pos):
                        self.add_manual(
                            rel, lineno, "domain-bound", match.group(0),
                            "markup tag is not closed; domain-bound reference left untouched",
                        )
                    else:
                        self.add_manual(
                            rel, lineno, "manual-context", match.group(0),
                            "URL appears inside an unclosed tag; context cannot be proven and "
                            "it was not rewritten",
                        )
                    continue

                if tag_lower.startswith("<base"):
                    self.add_manual(
                        rel, lineno, "base", original_content.strip(),
                        "<base href> is left untouched; verify how links resolve",
                    )
                    continue

                if tag_lower.startswith("<meta"):
                    if _meta_prop(tag) in ("og:image", "twitter:image"):
                        self.add_manual(
                            rel, lineno, "social-image", original_content.strip(),
                            "social image URL references the old host; OG/Twitter expected an absolute URL",
                        )
                        continue

                is_php = ext in PHP_EXTS
                if is_php:
                    if PAYLOAD_RE.search(original_content):
                        self.add_manual(
                            rel, lineno, "php-payload", match.group(0),
                            "may be an email/API payload; a root-relative URL would be wrong there",
                        )
                        continue
                    if not self.include_php:
                        self.add_manual(
                            rel, lineno, "php", match.group(0),
                            "PHP file not rewritten by default; pass --include-php to rewrite and review",
                        )
                        continue

                if in_template_with_interpolation(template_spans, abs_pos):
                    line_template_url = True
                    self.add_manual(
                        rel, lineno, "template-literal", match.group(0),
                        "template literal with ${...} is runtime-built; not rewritten",
                    )
                    continue

                if ext in JS_LIKE_EXTS and in_fetch_concat(fetch_spans, abs_pos):
                    self.add_manual(
                        rel, lineno, "runtime-js", match.group(0),
                        "fetch()/axios call builds the URL with string concatenation; "
                        "review manually",
                    )
                    continue

                if _tag_span_at(tag_spans, abs_pos) is None and not _in_ld_json(
                    ld_spans, abs_pos
                ):
                    embedded = _embedded_span_at(raw_embedded_spans, abs_pos)
                    if embedded is not None and embedded[2]:
                        self.add_manual(
                            rel, lineno, "domain-bound", match.group(0),
                            RAW_TEXT_DOMAIN_BOUND_HINT,
                        )
                        continue

                if ext in JS_SCRIPT_EXTS:
                    embedded = _embedded_span_at(js_embedded_spans, abs_pos)
                    if embedded is not None and embedded[2]:
                        self.add_manual(
                            rel, lineno, "domain-bound", match.group(0),
                            JS_DOMAIN_BOUND_HINT,
                        )
                        continue

                is_domain_bound = False
                if _tag_domain_bound(tag):
                    is_domain_bound = True
                elif _in_open_loc(text, abs_pos):
                    is_domain_bound = True
                elif (ext == ".json" or _in_ld_json(ld_spans, abs_pos)) and _json_key_before(
                    text, abs_pos
                ):
                    is_domain_bound = True
                elif name_lower == "robots.txt" and ROBOTS_SITEMAP_RE.match(
                    original_content[: match.start()]
                ):
                    is_domain_bound = True

                category: str
                if is_domain_bound:
                    if not self.new_domain:
                        self.add_manual(
                            rel, lineno, "domain-bound", match.group(0),
                            "domain-bound reference must stay absolute; pass --new-domain HOST",
                        )
                        continue
                    new_value = canonical_url(self.new_domain, rest)
                    category = "domain-bound"
                else:
                    new_value = content_path(rest)
                    category = "review" if is_php else "content"

                if new_value == old_text:
                    continue
                replacements.append((match.start(), match_end, new_value))
                file_findings.append({
                    "line": lineno,
                    "category": category,
                    "old": old_text,
                    "new": new_value,
                    "applied": False,
                })

            if replacements:
                content = original_content
                for start, end, new_value in sorted(replacements, reverse=True):
                    content = content[:start] + new_value + content[end:]

            # Line-level manual detectors on the original line.
            if BASE_RE.search(original_content):
                self.add_manual(
                    rel, lineno, "base", original_content.strip(),
                    "<base href> is left untouched; verify how links resolve",
                )
            if ext in JS_LIKE_EXTS:
                for match in LOCATION_RE.finditer(original_content):
                    self.add_manual(
                        rel, lineno, "runtime-js", original_content.strip(),
                        "runtime-built URL uses location/window; cannot be made root-relative statically",
                    )
                    break
                if _spans_overlap(fetch_spans, line_start, line_end):
                    self.add_manual(
                        rel, lineno, "runtime-js", original_content.strip(),
                        "fetch()/axios call builds the URL with string concatenation; review manually",
                    )
                if not line_template_url:
                    for ts, te, has_interp in template_spans:
                        if has_interp and line_start <= ts < line_end:
                            self.add_manual(
                                rel, lineno, "template-literal", text[ts:te],
                                "template literal with ${...} is runtime-built; review manually",
                            )
                            break

            new_lines.append(content + ending)
            line_start += len(raw_line)

        if file_findings:
            self.findings[rel] = file_findings
            new_text = "".join(new_lines)
            if new_text != text:
                self.pending.append({
                    "rel": rel,
                    "path": path,
                    "original": original,
                    "new": new_text.encode("utf-8"),
                    "mode": mode,
                    "findings": file_findings,
                })

    # -- finalisation ------------------------------------------------------

    def final_report(self, mode: str, command_line: str) -> dict[str, Any]:
        findings_out = {rel: self.findings[rel] for rel in sorted(self.findings)}
        manual_sorted = sorted(
            self.manual,
            key=lambda e: (e["file"] or "", e["line"], e["category"], e["text"], e["hint"]),
        )
        third_party = [
            {
                "origin": origin,
                "count": self.third_party_counts[origin],
                "files": sorted(self.third_party_files[origin]),
            }
            for origin in sorted(self.third_party_counts)
        ]
        skipped_sorted = sorted(self.skipped, key=lambda e: (e["file"], e["reason"], e.get("detail", "")))

        per_rule: Counter[str] = Counter()
        total_replacements = 0
        for items in findings_out.values():
            for item in items:
                per_rule[item["category"]] += 1
                total_replacements += 1

        summary = {
            "files_scanned": self.files_scanned,
            "files_changed": len(findings_out),
            "replacements": total_replacements,
            "per_rule": {
                "content": per_rule.get("content", 0),
                "domain-bound": per_rule.get("domain-bound", 0),
                "review": per_rule.get("review", 0),
            },
            "per_old_host": {host: self.old_host_counts.get(host, 0) for host in self.old_hosts},
            "third_party_origins": len(third_party),
            "manual_checks": len(manual_sorted),
            "skipped": len(skipped_sorted),
            "skipped_by_extension": dict(sorted(self.binary_counts.items())),
        }
        return {
            "tool": TOOL_NAME,
            "root": str(self.root),
            "old_hosts": list(self.old_hosts),
            "new_domain": self.new_domain,
            "mode": mode,
            "findings": findings_out,
            "manual": manual_sorted,
            "third_party": third_party,
            "skipped": skipped_sorted,
            "summary": summary,
        }


# ---------------------------------------------------------------------------
# main


def _prepare(argv: list[str] | None) -> tuple[argparse.Namespace, dict[str, Any]]:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        raise _UsageExit(code) from exc

    raw_old_hosts = list(args.old_host or [])
    apply_requested = bool(args.apply or args.action == "convert")
    apply = apply_requested and not args.dry_run

    if apply and not raw_old_hosts:
        raise Refusal(
            "--apply requires at least one explicit --old-host; run a scan first and use "
            "the detected site hosts suggestion"
        )

    for raw in raw_old_hosts:
        if not is_bare_hostname(raw):
            raise Refusal(
                f"invalid --old-host {raw!r}: must be a bare DNS hostname with no scheme, "
                "port, path, space or comma"
            )
    old_hosts = sorted({h.lower() for h in raw_old_hosts})

    new_domain = args.new_domain
    if new_domain is not None:
        if not is_bare_hostname(new_domain):
            raise Refusal(
                f"invalid --new-domain {new_domain!r}: must be a bare DNS hostname with no "
                "scheme, port, path or space"
            )
        new_domain = new_domain.lower()

    root_path = Path(args.root)
    if root_path.is_symlink():
        raise Refusal(f"--root {args.root!r} is a symlink; refuse to scan through it")
    if not root_path.exists():
        raise Refusal(f"--root {args.root!r} does not exist")
    if not root_path.is_dir():
        raise Refusal(f"--root {args.root!r} is not a directory")
    root = root_path.resolve()

    report_dir = Path(args.report_dir) if args.report_dir else Path.cwd() / "relink-report"
    report_dir = report_dir.resolve()
    if _inside(report_dir, root) and not args.allow_report_inside:
        raise Refusal(
            f"report directory {str(report_dir)!r} is inside --root {str(root)!r}; reports "
            "must not be served from the content tree. Choose another --report-dir or pass "
            "--allow-report-inside"
        )
    if report_dir.exists() and not report_dir.is_dir():
        raise Refusal(f"report directory {str(report_dir)!r} exists and is not a directory")

    backup_dir = Path(args.backup_dir) if args.backup_dir else report_dir / "backup"
    backup_dir = backup_dir.resolve()
    if _inside(backup_dir, root) and not args.allow_report_inside:
        raise Refusal(
            f"backup directory {str(backup_dir)!r} is inside --root {str(root)!r}; choose "
            "another --backup-dir or pass --allow-report-inside"
        )
    if backup_dir.exists() and not backup_dir.is_dir():
        raise Refusal(f"backup directory {str(backup_dir)!r} exists and is not a directory")

    if args.ext:
        scan_exts = _norm_exts(args.ext)
    else:
        scan_exts = set(DEFAULT_EXTS)
    exclude = _norm_exts(args.exclude_ext)
    scan_exts -= exclude

    if argv is None:
        raw_argv = os.sys.argv[1:]
    else:
        raw_argv = list(argv)
    command_line = " ".join(shlex.quote(a) for a in [TOOL_NAME, *raw_argv])

    config = {
        "args": args,
        "apply": apply,
        "old_hosts": old_hosts,
        "new_domain": new_domain,
        "root": root,
        "report_dir": report_dir,
        "backup_dir": backup_dir,
        "scan_exts": scan_exts,
        "command_line": command_line,
        "root_display": str(root),
    }
    return args, config


class _UsageExit(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _detected_hosts(ctx: ScanContext) -> list[str]:
    candidates = [h for h in ctx.signal_hosts if ctx.host_counts.get(h, 0) > 0]
    return sorted(candidates, key=lambda h: (-ctx.host_counts[h], h))


def _print_detection(ctx: ScanContext, old_hosts: list[str]) -> None:
    if old_hosts:
        return
    detected = _detected_hosts(ctx)
    if detected:
        suggestion = " ".join(f"--old-host {h}" for h in detected)
        print(f"detected site hosts: {', '.join(detected)} (re-run with {suggestion})")
    else:
        print("detected site hosts: none (re-run with --old-host HOST)")


def _ensure_reminders(ctx: ScanContext) -> None:
    ctx.add_manual(
        None,
        0,
        "reminder",
        "database-stored content is invisible to this file scan: rewrite rows in "
        "MySQL/MariaDB/Supabase/WordPress separately (WordPress: `wp search-replace`, "
        "as used by wp-aio; other apps: app-specific SQL)",
        "a file scan cannot see database rows",
    )
    ctx.add_manual(
        None,
        0,
        "reminder",
        "server config (.htaccess / *.conf) host rules and CSP origins are never "
        "auto-rewritten; regenerate them for the new domain",
        "operator data owns the domain set",
    )
    if ctx.binary_counts:
        detail = ", ".join(f"{ext}={count}" for ext, count in sorted(ctx.binary_counts.items()))
        ctx.add_manual(
            None,
            0,
            "skipped-binary",
            f"non-text files skipped by extension: {detail}",
            "verify binary assets do not embed absolute links (for example SVG/PDF metadata)",
        )


def _write_plan_and_reports(
    ctx: ScanContext,
    *,
    report_dir: Path,
    command_line: str,
    root_display: str,
    mode: str,
    timestamp: str,
) -> dict[str, Any]:
    _ensure_reminders(ctx)
    report = ctx.final_report(mode, command_line)
    mode_label = "apply (applied)" if mode == "apply" else mode
    markdown = render_markdown(
        report=report,
        command_line=command_line,
        root_display=root_display,
        timestamp=timestamp,
        mode_label=mode_label,
    )
    write_text(report_dir / REPORT_MD, markdown)
    write_json(report_dir / REPORT_JSON, report)
    return report


def main(argv: list[str] | None = None) -> int:
    try:
        args, config = _prepare(argv)
    except _UsageExit as exc:
        return exc.code
    except Refusal as exc:
        print(f"{TOOL_NAME}: error: {exc}", file=os.sys.stderr)
        return 1

    apply = bool(config["apply"])
    root: Path = config["root"]
    report_dir: Path = config["report_dir"]
    backup_dir: Path = config["backup_dir"]
    old_hosts: list[str] = config["old_hosts"]
    new_domain: str | None = config["new_domain"]

    ctx = ScanContext(
        root=root,
        report_dir=report_dir,
        backup_dir=backup_dir,
        scan_exts=config["scan_exts"],
        old_hosts=old_hosts,
        new_domain=new_domain,
        include_php=bool(args.include_php),
        max_file_bytes=int(args.max_file_bytes),
    )

    try:
        files = ctx.walk()
        for rel, path in files:
            ctx.process_file(rel, path)

        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if not apply:
            report = _write_plan_and_reports(
                ctx,
                report_dir=report_dir,
                command_line=config["command_line"],
                root_display=config["root_display"],
                mode="scan",
                timestamp=timestamp,
            )
            if ctx.detection_mode:
                _print_detection(ctx, old_hosts)
            if not args.quiet:
                summary = report["summary"]
                print(
                    f"{TOOL_NAME}: mode=scan files_scanned={summary['files_scanned']} "
                    f"files_changed={summary['files_changed']} replacements={summary['replacements']} "
                    f"manual={summary['manual_checks']} skipped={summary['skipped']}"
                )
                print(f"report: {report_dir / REPORT_MD}")
                print(f"report: {report_dir / REPORT_JSON}")
            return 0

        # Apply mode: write the plan first, then write changed files atomically.
        _ensure_reminders(ctx)
        plan_mode = "apply (plan, not yet written)"
        plan_markdown = render_markdown(
            report=ctx.final_report("apply", config["command_line"]),
            command_line=config["command_line"],
            root_display=config["root_display"],
            timestamp=timestamp,
            mode_label=plan_mode,
        )
        write_text(report_dir / PLAN_MD, plan_markdown)

        for item in ctx.pending:
            rel = item["rel"]
            path: Path = item["path"]
            backup_path = backup_dir / Path(rel)
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            if not backup_path.exists():
                backup_path.write_bytes(item["original"])
                try:
                    os.chmod(backup_path, stat.S_IMODE(item["mode"]))
                except OSError:
                    pass
            atomic_write_bytes(path, item["new"], item["mode"])
            for finding in item["findings"]:
                finding["applied"] = True

        report = _write_plan_and_reports(
            ctx,
            report_dir=report_dir,
            command_line=config["command_line"],
            root_display=config["root_display"],
            mode="apply",
            timestamp=timestamp,
        )
        if not args.quiet:
            summary = report["summary"]
            print(
                f"{TOOL_NAME}: mode=apply files_scanned={summary['files_scanned']} "
                f"files_changed={summary['files_changed']} replacements={summary['replacements']} "
                f"manual={summary['manual_checks']} skipped={summary['skipped']}"
            )
            print(f"report: {report_dir / REPORT_MD}")
            print(f"report: {report_dir / REPORT_JSON}")
            print(f"plan: {report_dir / PLAN_MD}")
        return 0
    except Refusal as exc:
        print(f"{TOOL_NAME}: error: {exc}", file=os.sys.stderr)
        return 1
    except OSError as exc:
        print(f"{TOOL_NAME}: error: I/O error: {exc}", file=os.sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
