#!/usr/bin/env python3
"""Host-side content CSP scanner for apache-mariadb (thin wrapper).

The scanner implementation is the shared canonical core in
``consumer-examples/shared/csp_core.py``, vendored byte-for-byte into this
stack's ``hooks/_csp_core.py`` by ``tls-edge/tools/sync_consumer_shared.py``.
This wrapper keeps apache-mariadb's public Python API, CLI flags, report text
and user-visible messages.

Scans the host-side webroot (``vol-web-html``) and derives a conservative
Content-Security-Policy from the content actually present, instead of a policy
committed to the stack. The result is recorded at ``configure`` time in
``.ciu/apache-mariadb/run/csp.env`` (``CSP=<value>`` and ``EXPORTED_AT=<ts>``,
mode 0600) and exported by ``bootstrap.sh`` as ``APACHE_MARIADB_CSP`` for
every template render. With no content and no recorded ``csp.env`` the Apache
template renders its strict generic default.

The shared scanning rules, symlink policy (never follow), CSS ``ws://``/
``wss://`` ``connect-src`` rule and URL left word-boundary rule are documented
in ``consumer-examples/shared/csp_core.py``, ``docs/SECURITY.md`` and
``README.md``.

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
import sys
from dataclasses import dataclass, field
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _csp_core as core  # noqa: E402

TEXT_SUFFIXES = core.TEXT_SUFFIXES
MARKUP_SUFFIXES = core.MARKUP_SUFFIXES
ASSET_TAG_RE = core.ASSET_TAG_RE
MAX_FILE_BYTES = core.MAX_FILE_BYTES
CSP_TAIL = core.CSP_TAIL
DIRECTIVE_ORDER = core.DIRECTIVE_ORDER

origin_of = core.origin_of
host_of = core.host_of
is_own_origin = core.is_own_origin


@dataclass
class Findings:
    """Scanner findings in apache-mariadb's public shape."""

    directives: dict[str, dict[str, set[str]]] = field(
        default_factory=lambda: {name: {} for name in DIRECTIVE_ORDER}
    )
    inline_script: bool = False
    inline_style: bool = False
    data_img: bool = False
    data_font: bool = False
    files_scanned: int = 0
    files_skipped: list[str] = field(default_factory=list)
    root: str = ""


def _from_core(found: core.Findings) -> Findings:
    result = Findings(
        root=found.root,
        inline_script=found.inline_script,
        inline_style=found.inline_style,
        data_img=found.data_img,
        data_font=found.data_font,
        files_scanned=found.files_scanned,
        files_skipped=list(found.files_skipped),
    )
    for directive, bucket in found.directives.items():
        target = result.directives.setdefault(directive, {})
        for token, entry in bucket.items():
            if token in ("'unsafe-inline'", "data:"):
                continue
            target.setdefault(token, set()).update(entry.files)
    return result


def scan(
    root: os.PathLike[str] | str,
    own_hosts: object = None,
    domains: object = None,
) -> Findings:
    """Scan ``root`` and return its :class:`Findings`.

    Never follows symlinks; skipped symlinks are recorded in ``files_skipped``.
    Raises ``ValueError`` when ``root`` is missing, not a directory or
    unreadable.
    """
    return _from_core(core.scan(root, own_hosts, domains))


def _tokens(findings: Findings) -> dict[str, set[str]]:
    tokens = {
        directive: set(bucket)
        for directive, bucket in findings.directives.items()
    }
    if findings.inline_script:
        tokens.setdefault("script-src", set()).add("'unsafe-inline'")
    if findings.inline_style:
        tokens.setdefault("style-src", set()).add("'unsafe-inline'")
    if findings.data_img:
        tokens.setdefault("img-src", set()).add("data:")
    if findings.data_font:
        tokens.setdefault("font-src", set()).add("data:")
    return tokens


def policy_from(findings: Findings) -> str:
    """Render the CSP string for a :class:`Findings`."""
    return core.render_policy(_tokens(findings))


def validate_csp(value: str) -> str:
    """Validate a generated CSP value and return it.

    The value is rendered inside a quoted Apache directive and a Jinja
    template, so quotes, CR/LF, backslash, ``$``, Jinja delimiters and control
    characters are refused. It must start with ``default-src 'self'`` and end
    with the non-negotiable tail.
    """
    return core.validate_policy(value)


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
