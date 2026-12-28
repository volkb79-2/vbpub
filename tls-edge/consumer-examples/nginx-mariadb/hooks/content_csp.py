"""Host-side content CSP derivation for nginx-mariadb (thin wrapper).

The scanner implementation is the shared canonical core in
``consumer-examples/shared/csp_core.py``, vendored byte-for-byte into this
stack's ``hooks/_csp_core.py`` by ``tls-edge/tools/sync_consumer_shared.py``.
This wrapper keeps nginx-mariadb's public Python API, CLI flags, report text
and user-visible messages.

Scans a webroot directory (the imported site content) and derives a
Content-Security-Policy from what the content actually references: external
scripts/styles/images/fonts/frames/connections/media and inline script/style
usage. Nothing is guessed from a fixed list of third-party origins; an own
host (the configured domain set) is covered by ``'self'`` and never repeated.

The shared scanning rules, symlink policy (never follow), CSS ``ws://``/
``wss://`` ``connect-src`` rule and URL left word-boundary rule are documented
in ``consumer-examples/shared/csp_core.py``, ``docs/SECURITY.md`` and
``README.md``.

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

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _csp_core as core  # noqa: E402

MAX_FILE_BYTES = core.MAX_FILE_BYTES
SCAN_SUFFIXES = core.SCAN_SUFFIXES
DIRECTIVE_ORDER = core.DIRECTIVE_ORDER
FIXED_TAIL = core.FIXED_TAIL
GENERIC_DEFAULT_CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    + FIXED_TAIL
)


def validate_policy(policy: object) -> str:
    """Refuse a CSP value that is unsafe to put in a quoted nginx directive.

    The policy lands inside ``add_header Content-Security-Policy "<value>"`` in
    a Jinja-rendered template, so quotes, CR/LF, backslashes, ``$`` and Jinja
    delimiters are refused before export. The generated policy must also start
    with ``default-src 'self'`` and end with the fixed tail.
    """
    return core.validate_policy(policy, allow_bare_default=True)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scan(root: os.PathLike[str] | str, own_hosts: object = None) -> dict:
    """Scan ``root`` and return the findings used by :func:`policy_from`.

    Never follows symlinks; skipped symlinks are recorded in ``files_skipped``.
    """
    found = core.scan(root, own_hosts)
    findings: dict = {
        "root": found.root,
        "files_scanned": found.files_scanned,
        "files_skipped": list(found.files_skipped),
        "directives": {},
    }
    for directive, bucket in found.directives.items():
        target = findings["directives"].setdefault(directive, {})
        for token, entry in bucket.items():
            target[token] = {
                "count": entry.count,
                "examples": sorted(entry.files)[:5],
            }
    return findings


def policy_from(findings: dict) -> str:
    """Build the derived CSP from scanner findings (fixed order and tail)."""
    if not isinstance(findings, dict):
        findings = {}
    tokens = {
        directive: set(bucket)
        for directive, bucket in findings.get("directives", {}).items()
    }
    return validate_policy(core.render_policy(tokens))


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
