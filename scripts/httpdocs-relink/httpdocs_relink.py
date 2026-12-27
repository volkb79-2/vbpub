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
VERSION = "0.1.0"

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

LD_START_RE = re.compile(r"<script[^>]*\btype\s*=\s*[\"']?application/ld\+json", re.IGNORECASE)
SCRIPT_END_RE = re.compile(r"</script\s*>", re.IGNORECASE)
BASE_RE = re.compile(r"<\s*base\b[^>]*\bhref\s*=", re.IGNORECASE)
LOC_OPEN_RE = re.compile(r"<\s*loc\s*>\s*$", re.IGNORECASE)
ROBOTS_SITEMAP_RE = re.compile(r"^\s*Sitemap\s*:\s*$", re.IGNORECASE)
JSON_KEY_RE = re.compile(r"[\"'](?:url|@id)[\"']\s*:\s*[\"']\s*$", re.IGNORECASE)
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
FETCH_CONCAT_RE = re.compile(r"\b(?:fetch|axios)\s*\([^)]*\+", re.IGNORECASE)
TEMPLATE_RE = re.compile(r"`[^`]*\$\{[^}]*\}[^`]*`")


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
    parser.add_argument("--json", action="store_true",
                        help="write relink-report.json (always written next to the .md)")
    parser.add_argument("--max-file-bytes", type=_positive_int, default=5 * 1024 * 1024,
                        metavar="N", help="skip files larger than N bytes (default 5 MiB)")
    parser.add_argument("--quiet", action="store_true", help="suppress informational output")
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {VERSION}")
    return parser


# ---------------------------------------------------------------------------
# URL / line classification


def enclosing_tag(line: str, pos: int) -> str:
    """Return the HTML/XML tag containing pos, or '' if pos is in text."""
    lt = line.rfind("<", 0, pos)
    if lt == -1:
        return ""
    if ">" in line[lt:pos]:
        return ""
    gt = line.find(">", pos)
    if gt == -1:
        return ""
    return line[lt:gt + 1]


def in_template_with_interpolation(line: str, pos: int) -> bool:
    """True when pos lies inside a backtick template literal with ${...}."""
    i = 0
    length = len(line)
    while i < length:
        if line[i] != "`":
            i += 1
            continue
        j = i + 1
        while j < length:
            if line[j] == "\\":
                j += 2
                continue
            if line[j] == "`":
                break
            j += 1
        end = j if j < length else length - 1
        if i < pos <= end and "${" in line[i + 1:end]:
            return True
        i = end + 1
    return False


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


def content_path(rest: str) -> str:
    """Turn a URL tail into a root-relative path (bare host -> '/')."""
    if not rest:
        return "/"
    if rest.startswith("?") or rest.startswith("#"):
        return "/" + rest
    if not rest.startswith("/"):
        return "/" + rest
    return rest


def canonical_url(new_domain: str, rest: str) -> str:
    tail = rest
    if not tail:
        tail = "/"
    elif tail.startswith("?") or tail.startswith("#"):
        tail = "/" + tail
    return f"https://{new_domain}{tail}"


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
        root_resolved = self.root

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
                    if resolved == root_resolved and path != self.root:
                        pass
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
        in_ld_json = False
        new_lines: list[str] = []
        file_findings: list[dict[str, Any]] = []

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
            ld_start = LD_START_RE.search(original_content)
            ld_this_line = in_ld_json or bool(ld_start) or ext == ".json"

            replacements: list[tuple[int, int, str]] = []
            line_template_url = False

            for match in URL_RE.finditer(original_content):
                host = match.group("host").lower()
                scheme = match.group("scheme").lower()
                port = match.group("port") or ""
                if host not in self.old_host_set:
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

                tag = enclosing_tag(original_content, match.start())
                tag_lower = tag.lower()

                if tag_lower.startswith("<base"):
                    self.add_manual(
                        rel, lineno, "base", original_content.strip(),
                        "<base href> is left untouched; verify how links resolve",
                    )
                    continue

                if tag_lower.startswith("<meta"):
                    prop_match = re.search(
                        r"(?:property|name)\s*=\s*[\"']?([^\"'\s>]+)", tag, re.IGNORECASE
                    )
                    prop = prop_match.group(1).lower() if prop_match else ""
                    if prop in ("og:image", "twitter:image"):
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

                if in_template_with_interpolation(original_content, match.start()):
                    line_template_url = True
                    self.add_manual(
                        rel, lineno, "template-literal", match.group(0),
                        "template literal with ${...} is runtime-built; not rewritten",
                    )
                    continue

                if ext in JS_LIKE_EXTS and FETCH_CONCAT_RE.search(original_content):
                    self.add_manual(
                        rel, lineno, "runtime-js", match.group(0),
                        "fetch()/axios call builds the URL with string concatenation; "
                        "review manually",
                    )
                    continue

                is_domain_bound = False
                if tag_lower.startswith("<link"):
                    rel_match = re.search(r"\brel\s*=\s*[\"']?([^\"'\s>]+)", tag, re.IGNORECASE)
                    rel_value = rel_match.group(1).lower() if rel_match else ""
                    if "canonical" in rel_value:
                        is_domain_bound = True
                    elif "alternate" in rel_value and re.search(r"\bhreflang\s*=", tag, re.IGNORECASE):
                        is_domain_bound = True
                elif tag_lower.startswith("<meta"):
                    prop_match = re.search(
                        r"(?:property|name)\s*=\s*[\"']?([^\"'\s>]+)", tag, re.IGNORECASE
                    )
                    prop = prop_match.group(1).lower() if prop_match else ""
                    if prop == "og:url":
                        is_domain_bound = True
                elif tag_lower.startswith("<xhtml:link"):
                    is_domain_bound = True
                elif LOC_OPEN_RE.search(original_content[: match.start()]):
                    is_domain_bound = True
                elif ld_this_line and JSON_KEY_RE.search(original_content[: match.start()]):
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
                if FETCH_CONCAT_RE.search(original_content):
                    self.add_manual(
                        rel, lineno, "runtime-js", original_content.strip(),
                        "fetch()/axios call builds the URL with string concatenation; review manually",
                    )
                if not line_template_url:
                    tmpl = TEMPLATE_RE.search(original_content)
                    if tmpl:
                        self.add_manual(
                            rel, lineno, "template-literal", tmpl.group(0),
                            "template literal with ${...} is runtime-built; review manually",
                        )

            # Multi-line JSON-LD script tracking.
            if in_ld_json:
                if SCRIPT_END_RE.search(original_content):
                    in_ld_json = False
            elif ld_start:
                after = original_content[ld_start.end():]
                if not SCRIPT_END_RE.search(after):
                    in_ld_json = True

            new_lines.append(content + ending)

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
