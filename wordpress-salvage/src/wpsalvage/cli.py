"""``wpsalvage`` command surface, registered with cli-extended.

The grammar is owned by :class:`~cli_extended.CliRegistry`; this module only
declares verbs (``VerbSpec``/``ArgumentSpec``/``OptionSpec``) and implements the
handlers. Behaviour shared with every consumer of the library (exit codes,
``--json``, ``--dry-run``, ``--yes``, logging, help rendering, banner) is
cli-extended's, never re-implemented here.

Exit status: ``0`` scope passed/help/version, ``1`` an asset failure, broken
reference, coverage gap or exhausted budget, ``2`` invalid invocation or a
refused/unsafe target (raised as :class:`CliFailure`), ``130`` Ctrl-C.
Handlers return ``None`` on success.

``repoint`` is declared in the reviewed CLI surface but deliberately NOT
registered yet: the agreed semantic ("rewrite absolute links from one parsed
origin to another") needs a function that does not exist in ``rewrite.py``
yet, and registering a verb whose behaviour is guessed would be worse than
leaving it out.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cli_extended import (
    ArgumentSpec,
    CliFailure,
    CliIdentity,
    CliRegistry,
    CliRuntime,
    OptionSpec,
    RegisteredCli,
    VerbGroup,
    VerbSpec,
)

from . import report as report_mod
from . import serve as serve_mod
from . import verify as verify_mod
from . import wxr
from .crawl import Crawler, Limits, Options, Workspace
from .errors import SalvageError
from .urls import Site

PROG = "wpsalvage"


def _git_version() -> str | None:
    """Checkout-accurate version from the release tag (``None`` when unknown).

    ``CliIdentity.resolve`` treats a probe returning ``None`` as "this source
    could not tell", so a source checkout without git metadata falls back to
    the installed distribution instead of failing. A repo that IS present but
    cannot describe the tag raises, which is the point: a release build without
    its tag must fail rather than invent a number.
    """
    root = Path(__file__).resolve().parents[2]
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "describe", "--tags", "--dirty", "--long",
             "--match", "wordpress-salvage-v*"],
            capture_output=True, text=True, timeout=20, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    described = proc.stdout.strip()
    match = re.match(r"^wordpress-salvage-v(\d+(?:\.\d+)+)", described)
    return match.group(1) if match else None


def identity() -> CliIdentity:
    return CliIdentity.resolve(
        name="wpsalvage",
        long_name="WordPress Salvage",
        command=PROG,
        distribution="wordpress-salvage",
        version_probe=_git_version,
    )


def _opt(flags: str, description: str, *, group: str = "OPTIONS",
         metavar: str | None = None, **kwargs: Any) -> OptionSpec:
    return OptionSpec(tuple(flags.split("/")), description, group=group,
                      metavar=metavar, parser_kwargs=kwargs)


def _refuse(message: str) -> CliFailure:
    return CliFailure(message, exit_code=2)


def _emit(rt: CliRuntime, document: dict[str, Any], human: str) -> None:
    if rt.json_mode:
        # primary() serialises the object itself in json mode; pre-dumping it
        # would emit a JSON string containing JSON.
        rt.output.primary(document)
    else:
        rt.output.primary(human)


def _options(args: argparse.Namespace) -> Options:
    try:
        Site(args.url)
    except ValueError as exc:
        # A malformed target is a usage refusal (exit 2), never a runtime report.
        raise _refuse(str(exc)) from None
    return Options(
        base_url=args.url,
        work_dir=args.work_dir,
        delay=args.delay,
        timeout=args.timeout,
        insecure=args.insecure,
        ignore_robots=args.ignore_robots,
        user_agent=args.user_agent,
        refresh=args.refresh,
        resume=not args.no_resume,
        include=tuple(args.include or ()),
        exclude=tuple(args.exclude or ()),
        wxr_path=args.wxr,
        with_seo_files=args.with_seo_files,
        keep_wp_links=args.keep_wp_links,
        harvest_rest=not args.no_rest,
        limits=Limits(
            max_pages=args.max_pages,
            max_depth=args.max_depth,
            max_bytes=args.max_bytes,
            max_response_bytes=args.max_response_bytes,
            max_duration=args.max_duration,
        ),
    )


def _crawl(args: argparse.Namespace, rt: CliRuntime) -> tuple[Crawler, Any]:
    crawler = Crawler(_options(args))
    if rt.dry_run:
        crawler.preflight()
        return crawler, None
    crawler.preflight()
    return crawler, crawler.run()


def _finish(rt: CliRuntime, ws: Workspace, result: Any, verification: Any | None) -> int:
    findings = list(getattr(verification, "broken", []) or []) if verification else []
    document = report_mod.build(
        site_root=ws.site_dir,
        stats={
            "pages": len(result.pages), "files": len(result.files),
            "requests": result.requests, "bytes": result.bytes_total,
        },
        pages=result.pages,
        files=result.files,
        failures=result.failures,
        skipped=result.skipped,
        findings=findings,
        verification=verification.as_dict() if verification else None,
    )
    report_path = report_mod.write(ws.report_path, document)
    failed = bool(result.failures) or bool(findings) or result.stopped is not None
    _emit(
        rt,
        {"report": report_path, **document},
        f"report: {report_path} ({len(result.pages)} pages, "
        f"{len(result.files)} files, {len(result.failures)} failures"
        + (f", stopped: {result.stopped}" if result.stopped else "")
        + ")",
    )
    return 1 if failed else 0


def _run(args: argparse.Namespace, rt: CliRuntime) -> int:
    crawler, result = _crawl(args, rt)
    if result is None:
        rt.output.primary(f"dry-run: would crawl {args.url} into {crawler.opts.work_dir}")
        return 0
    check = verify_mod.run(crawler.ws.site_dir, crawler.site)
    return _finish(rt, crawler.ws, result, check)


def _crawl_only(args: argparse.Namespace, rt: CliRuntime) -> int:
    crawler, result = _crawl(args, rt)
    if result is None:
        rt.output.primary(f"dry-run: would crawl {args.url} into {crawler.opts.work_dir}")
        return 0
    return _finish(rt, crawler.ws, result, None)


def _verify(args: argparse.Namespace, rt: CliRuntime) -> int:
    ws = Workspace.open(args.work_dir)
    if not os.path.exists(ws.report_path):
        raise _refuse(
            f"{ws.report_path} not found; run `{PROG} crawl <url> --work-dir "
            f"{args.work_dir}` first so the mirror records its origin"
        )
    origin = report_mod.load(ws.report_path).get("site")
    check = verify_mod.run(ws.site_dir, Site(origin))
    if check.broken:
        for item in check.broken[:20]:
            rt.output.emit("error", f"{item['kind']}: {item['file']} -> {item.get('ref')}")
    _emit(rt,
          check.as_dict(),
          f"verified {check.pages} pages, {check.scanned} references, "
          f"{len(check.broken)} broken")
    return 1 if check.broken else 0


def _serve(args: argparse.Namespace, rt: CliRuntime) -> int:
    ws = Workspace.open(args.work_dir)
    if rt.dry_run:
        rt.output.primary(f"dry-run: would serve {ws.site_dir} on {args.host}:{args.port}")
        return 0
    serve_mod.serve(ws.site_dir, port=args.port, host=args.host)
    return 0


def _inspect_wxr(args: argparse.Namespace, rt: CliRuntime) -> int:
    document = wxr.parse(args.file)
    summary = {
        "file": document.path, "wxr_version": document.wxr_version,
        "base_url": document.base_url, "site_title": document.site_title,
        "posts": len(document.by_type("post")), "pages": len(document.by_type("page")),
        "attachments": len(document.attachments), "authors": document.authors,
        "menu_terms": document.menu_terms,
    }
    if args.against:
        ws = Workspace.open(args.against)
        manifest = json.loads(Path(ws.manifest_path).read_text(encoding="utf-8"))
        summary["against"] = wxr.compare(document, manifest, ws.raw_dir)
    _emit(rt, summary, f"{document.wxr_version} export from {document.base_url}: "
          f"{summary['posts']} posts, {summary['pages']} pages, "
          f"{summary['attachments']} attachments")
    return 0


def _export_wxr(args: argparse.Namespace, rt: CliRuntime) -> int:
    document = wxr.parse(args.file)
    if rt.dry_run:
        rt.output.primary(f"dry-run: would export {len(document.posts)} items "
                          f"into {args.content_dir}")
        return 0
    manifest = wxr.export_content(document, args.content_dir)
    _emit(rt, manifest,
          f"exported {len(manifest.get('pages', []))} pages into {args.content_dir}")
    return 0


def _doctor(args: argparse.Namespace, rt: CliRuntime) -> int:
    checks = [
        {"name": "python", "ok": sys_version_ok()},
        {"name": "work-dir-writable", "ok": _writable(args.work_dir)},
        {"name": "imports", "ok": _imports_ok()},
    ]
    failed = [c["name"] for c in checks if not c["ok"]]
    _emit(rt, {"checks": checks, "failed": failed},
          f"doctor: {len(checks) - len(failed)}/{len(checks)} checks passed"
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def sys_version_ok() -> bool:
    import sys
    return sys.version_info >= (3, 11)


def _writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".wpsalvage-doctor")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        os.unlink(probe)
    except OSError:
        return False
    return True


def _imports_ok() -> bool:
    try:
        import bs4  # noqa: F401
        import cli_extended  # noqa: F401
        import requests  # noqa: F401
    except ImportError:
        return False
    return True


_CRAWL_OPTIONS = (
    _opt("--work-dir", "workspace holding originals/, site/, api/ and the report", metavar="DIR", default="salvage"),
    _opt("--delay", "pause between requests", metavar="SECONDS", default=0.2, type=float),
    _opt("--timeout", "per-request timeout", metavar="SECONDS", default=30.0, type=float),
    _opt("--insecure", "do not verify TLS certificates", action="store_true"),
    _opt("--ignore-robots", "ignore robots.txt (you take responsibility)", action="store_true"),
    _opt("--user-agent", "override the User-Agent", metavar="AGENT", default=None),
    _opt("--wxr", "seed discovery from a WordPress export", metavar="FILE", default=None),
    _opt("--no-rest", "do not harvest the REST API", action="store_true"),
    _opt("--with-seo-files", "also mirror sitemap/robots/feed files", action="store_true"),
    _opt("--keep-wp-links", "keep wp-content/wp-admin links instead of stripping them", action="store_true"),
    _opt("--include", "only crawl URLs matching REGEX (repeatable)", metavar="REGEX", action="append"),
    _opt("--exclude", "skip URLs matching REGEX (repeatable)", metavar="REGEX", action="append"),
    _opt("--refresh", "discard progress and start over", action="store_true"),
    _opt("--no-resume", "ignore existing progress without deleting it", action="store_true"),
    _opt("--max-pages", "page budget", metavar="N", default=2000, type=int),
    _opt("--max-depth", "link-depth budget", metavar="N", default=6, type=int),
    _opt("--max-bytes", "aggregate download budget", metavar="N", default=1 << 30, type=int),
    _opt("--max-response-bytes", "per-response size cap", metavar="N", default=64 << 20, type=int),
    _opt("--max-duration", "wall-clock budget", metavar="SECONDS", default=1800.0, type=float),
)

_URL_ARG = ArgumentSpec("url", "http(s) install base to mirror (may include a /blog/ prefix)")

_COMMON_WORK = _opt("--work-dir", "workspace holding originals/, site/, api/ and the report",
                    metavar="DIR", default="salvage")


def build_cli(cli_identity: CliIdentity | None = None) -> RegisteredCli:
    registry = CliRegistry(
        cli_identity or identity(),
        prog=PROG,
        description="Mirror a WordPress site into a static copy and a CMS-agnostic content kit.",
        getting_started=(f"{PROG} run https://example.org", f"{PROG} verify", f"{PROG} doctor"),
        logging_logger="wpsalvage",
        expected_exceptions=(SalvageError,),
        unexpected_exceptions="report",
    )
    explore = VerbGroup.EXPLORATION.value
    modify = VerbGroup.MODIFICATION.value

    registry.register(VerbSpec(
        "run",
        description="crawl, verify and report in one pass (the default verb)",
        group=modify, mutating=True, dry_run=True, fallback=True,
        arguments=(_URL_ARG,), options=_CRAWL_OPTIONS,
        handler=_run,
        examples=(f"{PROG} run https://example.org/blog",),
    ))
    registry.register(VerbSpec(
        "crawl",
        description="crawl into the workspace without the verification pass",
        group=modify, mutating=True, dry_run=True,
        arguments=(_URL_ARG,), options=_CRAWL_OPTIONS,
        handler=_crawl_only,
    ))
    registry.register(VerbSpec(
        "verify",
        description="check the mirror for broken or escaping references",
        group=explore, options=(_COMMON_WORK,), handler=_verify,
    ))
    registry.register(VerbSpec(
        "serve",
        description="serve the mirror on loopback for a local look",
        group=explore, interactive=True, include_progress=False,
        options=(
            _COMMON_WORK,
            _opt("--port", "listen port", metavar="PORT", default=8080, type=int),
            _opt("--host", "bind address (loopback only by default)", metavar="HOST", default="127.0.0.1"),
        ),
        handler=_serve,
    ))
    registry.register(VerbSpec(
        "inspect-wxr",
        description="summarise a WordPress export, optionally against a mirror",
        group=explore, include_progress=False,
        arguments=(ArgumentSpec("file", "WXR .xml file"),),
        options=(_opt("--against", "compare against a workspace's manifest", metavar="DIR", default=None),),
        handler=_inspect_wxr,
    ))
    registry.register(VerbSpec(
        "export-wxr",
        description="turn a WordPress export into the content kit (pages/ + text/)",
        group=modify, mutating=True, dry_run=True,
        arguments=(ArgumentSpec("file", "WXR .xml file"),),
        options=(_opt("--content-dir", "output directory for the content kit", metavar="DIR", default="./content"),),
        handler=_export_wxr,
    ))
    registry.register(VerbSpec(
        "doctor",
        description="check the environment this tool needs",
        group=explore, include_progress=False,
        options=(_COMMON_WORK,), handler=_doctor,
    ))
    return registry.build()


def main(argv: Sequence[str] | None = None) -> int:
    try:
        app = build_cli()
    except Exception as exc:  # version resolution is the only pre-parse failure
        print(f"[ERROR] {exc}", file=os.sys.stderr)
        return 1
    return app.run(argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
