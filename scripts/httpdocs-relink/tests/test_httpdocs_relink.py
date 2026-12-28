"""Offline witness tests for scripts/httpdocs-relink (stdlib + pytest only).

Every fixture uses reserved .example/.test host names.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOL_PATH = Path(__file__).resolve().parents[1] / "httpdocs_relink.py"
_spec = importlib.util.spec_from_file_location("httpdocs_relink", TOOL_PATH)
assert _spec is not None and _spec.loader is not None
relink = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(relink)


def run(argv, capsys):
    code = relink.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def make_root(tmp_path: Path, files: dict[str, str | bytes]) -> tuple[Path, Path]:
    root = tmp_path / "site"
    root.mkdir()
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return root, tmp_path / "out"


def read_json(out: Path) -> dict:
    return json.loads((out / "relink-report.json").read_text(encoding="utf-8"))


def test_html_content_refs_rewritten_change_log_and_backup(tmp_path, capsys):
    original = (
        '<a href="https://old.example/path?q=1#frag">one</a>\n'
        '<img srcset="https://old.example/a.png 1x, http://old.example/b.png 2x">\n'
        '<img src=http://old.example/a.png>\n'
        '<script src="//old.example/x.js"></script>\n'
        '<a href="https://old.example">bare</a>\n'
        '<a href="about.html">rel</a> <a href="/root-relative">abs</a>\n'
        '<link rel="stylesheet" href="https://cdn.other.test/x.css">\n'
    )
    root, out = make_root(tmp_path, {"index.html": original})
    code, stdout, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'href="/path?q=1#frag"' in converted
    assert 'srcset="/a.png 1x, /b.png 2x"' in converted
    assert "src=/a.png" in converted
    assert 'src="/x.js"' in converted
    assert 'href="/">bare' in converted
    assert 'href="about.html"' in converted
    assert 'href="/root-relative"' in converted
    assert 'href="https://cdn.other.test/x.css"' in converted
    assert "old.example" not in converted

    report = read_json(out)
    assert report["mode"] == "apply"
    assert report["old_hosts"] == ["old.example"]
    findings = report["findings"]["index.html"]
    assert [f["line"] for f in findings] == [1, 2, 2, 3, 4, 5]
    assert all(f["applied"] is True for f in findings)
    assert findings[0]["category"] == "content"
    assert findings[0]["old"] == "https://old.example/path?q=1#frag"
    assert findings[0]["new"] == "/path?q=1#frag"
    assert report["third_party"][0]["origin"] == "https://cdn.other.test"
    summary = report["summary"]
    assert summary["files_scanned"] == 1
    assert summary["files_changed"] == 1
    assert summary["replacements"] == 6
    assert summary["per_rule"] == {"content": 6, "domain-bound": 0, "review": 0}
    assert summary["per_old_host"] == {"old.example": 6}
    assert summary["third_party_origins"] == 1
    assert summary["manual_checks"] == len(report["manual"])

    markdown = (out / "relink-changes.md").read_text(encoding="utf-8")
    assert "# httpdocs-relink change log" in markdown
    assert "- Mode: apply" in markdown
    assert "## Summary" in markdown
    assert "## Changed files" in markdown
    assert "### `index.html`" in markdown
    assert "L1: content — https://old.example/path?q=1#frag → /path?q=1#frag" in markdown
    assert "## Needs manual check" in markdown
    assert "Third-party origins left untouched" in markdown
    assert "Files with no changes: 0" in markdown

    plan = (out / "relink-changes.plan.md").read_text(encoding="utf-8")
    assert "apply (plan, not yet written)" in plan
    assert "https://old.example/path?q=1#frag → /path?q=1#frag" in plan

    assert (out / "backup" / "index.html").read_text(encoding="utf-8") == original


def test_css_url_and_import_rewritten(tmp_path, capsys):
    root, out = make_root(
        tmp_path,
        {"style.css": 'a{background:url(https://old.example/img.png)}\n@import "https://old.example/x.css";\n'},
    )
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    css = (root / "style.css").read_text(encoding="utf-8")
    assert "url(/img.png)" in css
    assert '@import "/x.css"' in css
    assert "old.example" not in css


def test_js_json_xml_and_template_literal(tmp_path, capsys):
    js = (
        'const a = "https://old.example/a";\n'
        "fetch('https://old.example/api');\n"
        "const t = `https://old.example/api/${id}`;\n"
        "const origin = location.origin;\n"
    )
    root, out = make_root(
        tmp_path,
        {
            "app.js": js,
            "data.json": '{"link": "https://old.example/x"}\n',
            "feed.xml": "<link>https://old.example/y</link>\n",
        },
    )
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "app.js").read_text(encoding="utf-8")
    assert 'const a = "/a"' in converted
    assert "fetch('/api')" in converted
    assert "const t = `https://old.example/api/${id}`" in converted
    assert "const origin = location.origin;" in converted
    assert (root / "data.json").read_text(encoding="utf-8") == '{"link": "/x"}\n'
    assert (root / "feed.xml").read_text(encoding="utf-8") == "<link>/y</link>\n"

    report = read_json(out)
    categories = {(entry["line"], entry["category"]) for entry in report["manual"] if entry["file"] == "app.js"}
    assert (3, "template-literal") in categories
    assert (4, "runtime-js") in categories
    assert report["summary"]["replacements"] == 4


def test_domain_bound_with_new_domain(tmp_path, capsys):
    html = (
        '<link rel="canonical" href="https://old.example/x">\n'
        '<link rel="alternate" hreflang="en" href="https://old.example/en">\n'
        '<meta property="og:url" content="https://old.example/p">\n'
        '<meta property="og:image" content="https://old.example/img.png">\n'
        '<script type="application/ld+json">{"@id": "https://old.example/#org", "url": "https://old.example/x"}</script>\n'
    )
    sitemap = (
        "<urlset>\n"
        "<url><loc>https://old.example/page</loc></url>\n"
        '<xhtml:link rel="alternate" hreflang="de" href="https://old.example/de"/>\n'
        "</urlset>\n"
    )
    robots = "User-agent: *\nSitemap: https://old.example/sitemap.xml\n"
    root, out = make_root(
        tmp_path,
        {"index.html": html, "sitemap.xml": sitemap, "robots.txt": robots},
    )
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--new-domain", "new.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'rel="canonical" href="https://new.example/x"' in converted
    assert 'hreflang="en" href="https://new.example/en"' in converted
    assert 'property="og:url" content="https://new.example/p"' in converted
    # og:image stays untouched and is reported as a manual check.
    assert 'property="og:image" content="https://old.example/img.png"' in converted
    assert '"@id": "https://new.example/#org"' in converted
    assert '"url": "https://new.example/x"' in converted
    assert "<loc>https://new.example/page</loc>" in (root / "sitemap.xml").read_text(encoding="utf-8")
    assert 'href="https://new.example/de"' in (root / "sitemap.xml").read_text(encoding="utf-8")
    assert "Sitemap: https://new.example/sitemap.xml" in (root / "robots.txt").read_text(encoding="utf-8")

    report = read_json(out)
    assert report["findings"]["index.html"][0]["category"] == "domain-bound"
    manual = {(e["file"], e["category"]) for e in report["manual"]}
    assert ("index.html", "social-image") in manual
    assert report["summary"]["per_rule"]["domain-bound"] == 8


def test_domain_bound_without_new_domain_is_manual(tmp_path, capsys):
    original = (
        '<link rel="canonical" href="https://old.example/x">\n'
        '<meta property="og:url" content="https://old.example/p">\n'
    )
    root, out = make_root(tmp_path, {"index.html": original})
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "index.html").read_text(encoding="utf-8") == original
    report = read_json(out)
    assert report["findings"] == {}
    entries = [e for e in report["manual"] if e["file"] == "index.html"]
    assert len(entries) == 2
    assert all(e["category"] == "domain-bound" for e in entries)
    assert all("--new-domain" in e["hint"] for e in entries)


def test_multiline_domain_bound_tags_and_json(tmp_path, capsys):
    html = (
        '<link rel="canonical"\n'
        '      href="https://old.example/canonical">\n'
        '<meta property="og:url"\n'
        '      content="https://old.example/og">\n'
        '<meta property="og:image"\n'
        '      content="https://old.example/og.png">\n'
    )
    jsonld = (
        '<script type="application/ld+json">\n'
        '{\n'
        '  "@id":\n'
        '    "https://old.example/#org",\n'
        '  "url":\n'
        '    "https://old.example/x"\n'
        '}\n'
        '</script>\n'
    )
    root, out = make_root(tmp_path, {"index.html": html + jsonld})
    args = [
        "--root", str(root), "--old-host", "old.example",
        "--new-domain", "new.example", "--report-dir", str(out),
    ]
    code, _, stderr = run(args + ["--apply"], capsys)
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'href="https://new.example/canonical"' in converted
    assert 'content="https://new.example/og"' in converted
    assert 'content="https://old.example/og.png"' in converted
    assert '"https://new.example/#org"' in converted
    assert '"https://new.example/x"' in converted
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["line"] for f in findings] == [2, 4, 10, 12]
    assert all(f["category"] == "domain-bound" for f in findings)
    assert any(
        e["category"] == "social-image" and e["line"] == 6 for e in report["manual"]
        if e["file"] == "index.html"
    )

    # Without --new-domain the domain-bound references are left untouched.
    (tmp_path / "no-new").mkdir()
    root2, out2 = make_root(tmp_path / "no-new", {"index.html": html})
    original = (root2 / "index.html").read_text(encoding="utf-8")
    code, _, stderr = run(
        ["--root", str(root2), "--old-host", "old.example", "--apply", "--report-dir", str(out2)],
        capsys,
    )
    assert code == 0, stderr
    assert (root2 / "index.html").read_text(encoding="utf-8") == original
    report2 = read_json(out2)
    assert report2["findings"] == {}
    domain_manual = [
        e for e in report2["manual"]
        if e["file"] == "index.html" and e["category"] == "domain-bound"
    ]
    assert sorted(e["line"] for e in domain_manual) == [2, 4]


def test_quoted_gt_in_multiline_domain_bound_tags(tmp_path, capsys):
    html = (
        '<html><head>\n'
        '<link rel="canonical" data-note="a > b"\n'
        '      href="https://old.example/canon">\n'
        '<meta property="og:url" data-note="a > b"\n'
        '      content="https://old.example/og">\n'
        '</head><body>x</body></html>\n'
    )
    (tmp_path / "with-new").mkdir()
    root, out = make_root(tmp_path / "with-new", {"index.html": html})
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--new-domain", "new.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'data-note="a > b"' in converted
    assert 'href="https://new.example/canon"' in converted
    assert 'content="https://new.example/og"' in converted
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["line"] for f in findings] == [3, 5]
    assert all(f["category"] == "domain-bound" for f in findings)
    assert not any(e["file"] == "index.html" for e in report["manual"])

    # Without --new-domain they stay untouched and are reported as domain-bound.
    (tmp_path / "no-new").mkdir()
    root2, out2 = make_root(tmp_path / "no-new", {"index.html": html})
    code, _, stderr = run(
        ["--root", str(root2), "--old-host", "old.example", "--apply", "--report-dir", str(out2)],
        capsys,
    )
    assert code == 0, stderr
    assert (root2 / "index.html").read_text(encoding="utf-8") == html
    report2 = read_json(out2)
    assert report2["findings"] == {}
    entries = [e for e in report2["manual"] if e["file"] == "index.html"]
    assert len(entries) == 2
    assert all(e["category"] == "domain-bound" for e in entries)


def test_quoted_gt_in_ordinary_tag_still_content_rewrite(tmp_path, capsys):
    original = '<a title="a > b" href="https://old.example/x">x</a>\n'
    root, out = make_root(tmp_path, {"index.html": original})
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == '<a title="a > b" href="/x">x</a>\n'
    report = read_json(out)
    assert report["findings"]["index.html"][0]["category"] == "content"
    assert not any(e["file"] == "index.html" for e in report["manual"])


def test_quoted_gt_in_ld_json_script_and_tag_boundary(tmp_path, capsys):
    ld = (
        '<script data-note="a > b" type="application/ld+json">'
        '{"url": "https://old.example/x"}</script>\n'
    )
    not_ld = (
        '<scriptfoo type="application/ld+json">'
        '{"url": "https://old.example/x"}</scriptfoo>\n'
    )
    root, out = make_root(tmp_path, {"index.html": ld, "notld.html": not_ld})
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--new-domain", "new.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'data-note="a > b"' in converted
    assert '"url": "https://new.example/x"' in converted
    assert report_finding_category(out, "index.html") == "domain-bound"
    assert (root / "notld.html").read_text(encoding="utf-8") == (
        '<scriptfoo type="application/ld+json">{"url": "/x"}</scriptfoo>\n'
    )
    assert report_finding_category(out, "notld.html") == "content"


def report_finding_category(out: Path, rel: str) -> str:
    report = read_json(out)
    return report["findings"][rel][0]["category"]


def test_axios_methods_and_quoted_plus(tmp_path, capsys):
    js = (
        "axios.get(\n"
        '  "https://old.example/api/" + id\n'
        ");\n"
        'axios.post("https://old.example/api", {a: 1});\n'
        'fetch("https://old.example/x?sum=a+b");\n'
    )
    root, out = make_root(tmp_path, {"app.js": js})
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "app.js").read_text(encoding="utf-8") == (
        "axios.get(\n"
        '  "https://old.example/api/" + id\n'
        ");\n"
        'axios.post("/api", {a: 1});\n'
        'fetch("/x?sum=a+b");\n'
    )
    report = read_json(out)
    app_manual = [
        (e["line"], e["category"]) for e in report["manual"] if e["file"] == "app.js"
    ]
    assert (2, "runtime-js") in app_manual
    assert not any("sum=a+b" in e["text"] for e in report["manual"])
    findings = report["findings"]["app.js"]
    assert [f["line"] for f in findings] == [4, 5]
    assert all(f["category"] == "content" for f in findings)


def test_nested_template_literals_are_manual(tmp_path, capsys):
    js = (
        "const a = `a ${`b`} https://old.example/x`;\n"
        "const b = `x ${fn(`a`)} https://old.example/y`;\n"
        "const c = `https://old.example/plain`;\n"
    )
    root, out = make_root(tmp_path, {"app.js": js})
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "app.js").read_text(encoding="utf-8") == (
        "const a = `a ${`b`} https://old.example/x`;\n"
        "const b = `x ${fn(`a`)} https://old.example/y`;\n"
        "const c = `/plain`;\n"
    )
    report = read_json(out)
    app_manual = {(e["line"], e["category"]) for e in report["manual"] if e["file"] == "app.js"}
    assert (1, "template-literal") in app_manual
    assert (2, "template-literal") in app_manual
    assert not any(line == 3 for line, _cat in app_manual)
    findings = report["findings"]["app.js"]
    assert len(findings) == 1
    assert findings[0]["line"] == 3
    assert findings[0]["category"] == "content"


def test_multiline_template_fetch_and_unclosed_left_manual(tmp_path, capsys):
    js = (
        "const t = `https://old.example/api/\n"
        "${id}`;\n"
        "fetch(\n"
        '  "https://old.example/data/" + id\n'
        ");\n"
    )
    html = '<a href="https://old.example/unclosed"\n'
    root, out = make_root(tmp_path, {"app.js": js, "index.html": html})
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "app.js").read_text(encoding="utf-8") == js
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    app_manual = {(e["line"], e["category"]) for e in report["manual"] if e["file"] == "app.js"}
    assert (1, "template-literal") in app_manual
    assert (4, "runtime-js") in app_manual
    html_manual = {(e["line"], e["category"]) for e in report["manual"] if e["file"] == "index.html"}
    assert (1, "manual-context") in html_manual


def test_double_leading_slash_collapsed(tmp_path, capsys):
    html = (
        '<a href="https://old.example//double/slash">x</a>\n'
        '<link rel="canonical" href="https://old.example//canon/path">\n'
    )
    root, out = make_root(tmp_path, {"index.html": html})
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--new-domain", "new.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'href="/double/slash"' in converted
    assert 'href="https://new.example/canon/path"' in converted
    assert "//double" not in converted


def test_new_domain_rescan_is_clean(tmp_path, capsys):
    html = (
        '<link rel="canonical" href="https://old.example/x">\n'
        '<a href="https://old.example/path">p</a>\n'
        '<a href="http://new.example/downgraded">d</a>\n'
        '<link rel="stylesheet" href="https://old.example/a.css">\n'
    )
    root, out = make_root(tmp_path, {"index.html": html})
    args = [
        "--root", str(root), "--old-host", "old.example",
        "--new-domain", "new.example", "--report-dir", str(out),
    ]
    code, _, stderr = run(args + ["--apply"], capsys)
    assert code == 0, stderr
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert 'href="https://new.example/x"' in converted
    assert 'href="/path"' in converted
    assert 'href="/a.css"' in converted
    assert 'href="http://new.example/downgraded"' in converted

    code, _, stderr = run(args, capsys)
    assert code == 0, stderr
    report = read_json(out)
    assert report["mode"] == "scan"
    assert report["findings"] == {}
    assert report["third_party"] == []
    assert report["summary"]["replacements"] == 0
    assert report["summary"]["files_changed"] == 0
    index_manual = [e for e in report["manual"] if e["file"] == "index.html"]
    assert not any(e["category"] == "mixed-content" for e in index_manual)
    assert not any(e["category"] == "domain-bound" for e in index_manual)


def test_non_jsonld_pretty_json_url_is_domain_bound(tmp_path, capsys):
    data = (
        '{\n'
        '  "api": {\n'
        '    "url":\n'
        '      "https://old.example/api/v1"\n'
        '  }\n'
        '}\n'
    )
    root, out = make_root(tmp_path, {"app.json": data})
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--new-domain", "new.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "app.json").read_text(encoding="utf-8")
    assert '"https://new.example/api/v1"' in converted
    report = read_json(out)
    findings = report["findings"]["app.json"]
    assert findings == [{
        "line": 4,
        "category": "domain-bound",
        "old": "https://old.example/api/v1",
        "new": "https://new.example/api/v1",
        "applied": True,
    }]


def test_htaccess_and_config_never_rewritten(tmp_path, capsys):
    htaccess = (
        "RewriteCond %{HTTP_HOST} ^old\\.example$ [NC]\n"
        "RewriteRule ^ https://www.old.example%{REQUEST_URI} [R=301,L]\n"
        "Header set Content-Security-Policy \"default-src 'self'; img-src https://old.example https://cdn.other.test\"\n"
    )
    root, out = make_root(tmp_path, {".htaccess": htaccess})
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--old-host", "www.old.example", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    assert (root / ".htaccess").read_text(encoding="utf-8") == htaccess
    report = read_json(out)
    assert report["findings"] == {}
    entries = [e for e in report["manual"] if e["file"] == ".htaccess"]
    assert [e["line"] for e in entries] == [1, 2, 3]
    assert "RewriteCond %{HTTP_HOST} ^old\\.example$" in entries[0]["text"]
    assert "https://www.old.example%{REQUEST_URI}" in entries[1]["text"]
    assert entries[2]["category"] == "server-config-csp"
    assert "Content-Security-Policy" in entries[2]["text"]
    assert report["third_party"] == []


def test_php_default_reports_and_include_php_rewrites_review(tmp_path, capsys):
    php = (
        "<?php\n"
        "echo '<a href=\"https://old.example/a\">x</a>';\n"
        "mail('to@example.test', 'subj', \"https://old.example/body\");\n"
    )
    root, out = make_root(tmp_path, {"admin.php": php})
    default_out = tmp_path / "out-default"
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--report-dir", str(default_out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "admin.php").read_text(encoding="utf-8") == php
    default_report = read_json(default_out)
    assert default_report["findings"] == {}
    entries = {(e["line"], e["category"]): e for e in default_report["manual"] if e["file"] == "admin.php"}
    assert (2, "php") in entries
    assert "--include-php" in entries[(2, "php")]["hint"]
    assert (3, "php-payload") in entries
    assert "payload" in entries[(3, "php-payload")]["hint"]

    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--include-php", "--apply", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    converted = (root / "admin.php").read_text(encoding="utf-8")
    assert 'href="/a"' in converted
    assert 'mail(\'to@example.test\', \'subj\', "https://old.example/body")' in converted
    report = read_json(out)
    findings = report["findings"]["admin.php"]
    assert len(findings) == 1
    assert findings[0]["line"] == 2
    assert findings[0]["category"] == "review"
    assert findings[0]["applied"] is True
    assert report["summary"]["per_rule"]["review"] == 1
    manual_payload = [e for e in report["manual"] if e["file"] == "admin.php" and e["category"] == "php-payload"]
    assert len(manual_payload) == 1
    assert manual_payload[0]["line"] == 3


def test_reminders_runtime_js_and_mixed_content(tmp_path, capsys):
    root, out = make_root(
        tmp_path,
        {
            "app.js": "const origin = location.origin;\nconst u = 'https://old.example/a';\n",
            "index.html": '<link rel="stylesheet" href="http://third.test/x.css">\n',
        },
    )
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    report = read_json(out)
    categories = {(e["file"], e["category"]) for e in report["manual"]}
    assert ("app.js", "runtime-js") in categories
    assert ("index.html", "mixed-content") in categories
    reminder_text = " ".join(e["text"] for e in report["manual"] if e["category"] == "reminder")
    assert "MySQL" in reminder_text and "MariaDB" in reminder_text
    assert "Supabase" in reminder_text and "WordPress" in reminder_text
    assert "wp search-replace" in reminder_text
    markdown = (out / "relink-changes.md").read_text(encoding="utf-8")
    assert "wp search-replace" in markdown
    assert "## Needs manual check" in markdown


def test_idempotent_scan_and_first_backup_preserved(tmp_path, capsys):
    first = '<a href="https://old.example/first">x</a>\n'
    root, out = make_root(tmp_path, {"index.html": first})
    args = ["--root", str(root), "--old-host", "old.example", "--report-dir", str(out)]
    code, _, stderr = run(args + ["--apply"], capsys)
    assert code == 0, stderr
    assert (root / "index.html").read_text(encoding="utf-8") == '<a href="/first">x</a>\n'
    assert (out / "backup" / "index.html").read_text(encoding="utf-8") == first

    # Re-run scan on converted content: zero changes.
    code, _, stderr = run(args, capsys)
    assert code == 0, stderr
    report = read_json(out)
    assert report["mode"] == "scan"
    assert report["findings"] == {}
    assert report["summary"]["replacements"] == 0
    assert report["summary"]["files_changed"] == 0
    markdown = (out / "relink-changes.md").read_text(encoding="utf-8")
    assert "No files had replacements." in markdown

    # A second apply after content changes must not overwrite the first backup.
    second = '<a href="https://old.example/second">y</a>\n'
    (root / "index.html").write_text(second, encoding="utf-8")
    code, _, stderr = run(args + ["--apply"], capsys)
    assert code == 0, stderr
    assert (root / "index.html").read_text(encoding="utf-8") == '<a href="/second">y</a>\n'
    assert (out / "backup" / "index.html").read_text(encoding="utf-8") == first


def test_report_dir_inside_root_refused_and_allow_flag(tmp_path, capsys):
    root, _ = make_root(tmp_path, {"index.html": '<a href="https://old.example/x">x</a>\n'})
    inside = root / "sub" / "report"
    original = (root / "index.html").read_text(encoding="utf-8")
    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--apply", "--report-dir", str(inside),
        ],
        capsys,
    )
    assert code == 1
    assert "inside --root" in stderr
    assert "--allow-report-inside" in stderr
    assert (root / "index.html").read_text(encoding="utf-8") == original

    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example",
            "--dry-run", "--report-dir", str(inside), "--allow-report-inside",
        ],
        capsys,
    )
    assert code == 0, stderr
    assert (inside / "relink-changes.md").is_file()


def test_symlink_encoding_binary_and_oversize_skipped(tmp_path, capsys):
    root, out = make_root(tmp_path, {})
    outside = tmp_path / "outside.html"
    outside.write_text('<a href="https://old.example/outside">x</a>\n', encoding="utf-8")
    (root / "link.html").symlink_to(outside)
    (root / "broken.html").symlink_to(tmp_path / "missing.html")
    bad = b'<a href="https://old.example/bad">x</a>\xff\xfe\n'
    (root / "bad.html").write_bytes(bad)
    (root / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    big = '<a href="https://old.example/big">' + ("x" * 80) + "</a>\n"
    (root / "big.html").write_text(big, encoding="utf-8")

    code, _, stderr = run(
        [
            "--root", str(root), "--old-host", "old.example", "--apply",
            "--max-file-bytes", "50", "--report-dir", str(out),
        ],
        capsys,
    )
    assert code == 0, stderr
    # Symlinks were not followed and the outside target is untouched.
    assert (root / "link.html").is_symlink()
    assert outside.read_text(encoding="utf-8") == '<a href="https://old.example/outside">x</a>\n'
    assert (root / "bad.html").read_bytes() == bad
    assert (root / "big.html").read_text(encoding="utf-8") == big

    report = read_json(out)
    skipped = {(e["file"], e["reason"]) for e in report["skipped"]}
    assert ("link.html", "symlink") in skipped
    assert ("broken.html", "symlink") in skipped
    assert ("bad.html", "encoding") in skipped
    assert ("pic.png", "unsupported-extension") in skipped
    assert ("big.html", "size") in skipped
    manual = {(e["file"], e["category"]) for e in report["manual"]}
    assert ("bad.html", "encoding") in manual
    assert ("big.html", "size") in manual
    assert ("link.html", "symlink") in manual
    assert report["summary"]["skipped_by_extension"] == {".png": 1}


def test_detection_suggestion_without_old_host_never_rewrites(tmp_path, capsys):
    root, out = make_root(
        tmp_path,
        {
            "index.html": '<link rel="canonical" href="https://old.example/x">\n'
                          '<a href="https://old.example/a">a</a>\n',
            ".htaccess": "RewriteCond %{HTTP_HOST} ^old\\.example$ [NC]\n",
        },
    )
    original = (root / "index.html").read_text(encoding="utf-8")
    code, stdout, stderr = run(
        ["--root", str(root), "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert "detected site hosts:" in stdout
    assert "old.example" in stdout
    assert "re-run with --old-host" in stdout
    assert (root / "index.html").read_text(encoding="utf-8") == original
    report = read_json(out)
    assert report["old_hosts"] == []
    assert report["findings"] == {}


def test_validation_and_exit_codes(tmp_path, capsys):
    root, out = make_root(tmp_path, {"index.html": '<a href="https://old.example/x">x</a>\n'})

    # Usage errors -> 2.
    assert run(["--old-host", "old.example"], capsys)[0] == 2
    assert run(["--root", str(root), "--unknown-flag"], capsys)[0] == 2
    assert run(["--root", str(root), "--old-host", "old.example", "--json"], capsys)[0] == 2
    # --version is argparse's exit 0.
    code, stdout, _ = run(["--version"], capsys)
    assert code == 0 and relink.VERSION in stdout

    # Refusals / I/O -> 1.
    assert run(["--root", str(tmp_path / "missing"), "--old-host", "old.example"], capsys)[0] == 1
    assert run(["--root", str(root), "--old-host", "https://old.example"], capsys)[0] == 1
    assert run(["--root", str(root), "--old-host", "old.example,www.old.example"], capsys)[0] == 1
    code, _, stderr = run(
        ["--root", str(root), "--apply", "--report-dir", str(out)],
        capsys,
    )
    assert code == 1
    assert "--old-host" in stderr
    assert (root / "index.html").read_text(encoding="utf-8").startswith("<a")

    symlink_root = tmp_path / "root-link"
    symlink_root.symlink_to(root)
    assert run(
        ["--root", str(symlink_root), "--old-host", "old.example", "--report-dir", str(out)],
        capsys,
    )[0] == 1

    # Success 0 for scan and dry-run (no content write).
    code, _, stderr = run(
        ["--root", str(root), "--old-host", "old.example", "--apply", "--dry-run", "--report-dir", str(out)],
        capsys,
    )
    assert code == 0, stderr
    assert (root / "index.html").read_text(encoding="utf-8").startswith('<a href="https://old.example/x"')


def test_extension_filters_and_json_report_deterministic(tmp_path, capsys):
    root, out = make_root(
        tmp_path,
        {
            "index.html": '<a href="https://old.example/a">a</a>\n',
            "style.css": "a{background:url(https://old.example/i.png)}\n",
        },
    )
    args = ["--root", str(root), "--old-host", "old.example", "--report-dir", str(out)]
    code, _, stderr = run(args + ["--ext", "html"], capsys)
    assert code == 0, stderr
    report = read_json(out)
    assert set(report["findings"]) == {"index.html"}
    assert any(e["file"] == "style.css" and e["reason"] == "unsupported-extension" for e in report["skipped"])
    first_bytes = (out / "relink-report.json").read_bytes()
    code, _, stderr = run(args + ["--ext", "html"], capsys)
    assert code == 0, stderr
    assert (out / "relink-report.json").read_bytes() == first_bytes

    # --exclude-ext removes an extension from the default set.
    code, _, stderr = run(args + ["--exclude-ext", "html"], capsys)
    assert code == 0, stderr
    excluded = read_json(out)
    assert "index.html" not in excluded["findings"]
    assert set(excluded["findings"]) == {"style.css"}


def _apply_fixture(tmp_path, capsys, name, content, new_domain=None):
    base = tmp_path / name
    base.mkdir()
    root, out = make_root(base, {"index.html": content})
    args = [
        "--root", str(root), "--old-host", "old.example", "--apply",
        "--report-dir", str(out),
    ]
    if new_domain:
        args += ["--new-domain", new_domain]
    code, _, stderr = run(args, capsys)
    assert code == 0, stderr
    return root, out


def _file_manual(report, rel="index.html"):
    return [e for e in report["manual"] if e["file"] == rel]


def test_comment_apostrophes_domain_bound_canonical(tmp_path, capsys):
    html = (
        "<!-- it's one -->\n"
        '<link rel="canonical" href="https://old.example/canon">\n'
        "<!-- it's two -->\n"
    )
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        "<!-- it's one -->\n"
        '<link rel="canonical" href="https://new.example/canon">\n'
        "<!-- it's two -->\n"
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound"]
    assert not _file_manual(report)


def test_comment_apostrophes_domain_bound_og_url(tmp_path, capsys):
    html = (
        "<!-- it's one -->\n"
        '<meta property="og:url" content="https://old.example/og">\n'
        "<!-- it's two -->\n"
    )
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        "<!-- it's one -->\n"
        '<meta property="og:url" content="https://new.example/og">\n'
        "<!-- it's two -->\n"
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound"]
    assert not _file_manual(report)


def test_single_apostrophe_comment_following_link_rewritten(tmp_path, capsys):
    html = "<!-- it's one -->\n" '<a href="https://old.example/x">x</a>\n'
    expected = "<!-- it's one -->\n" '<a href="/x">x</a>\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_unclosed_comment_domain_bound_canonical(tmp_path, capsys):
    html = (
        "<!-- it's one\n"
        '<link rel="canonical" href="https://old.example/canon">\n'
    )
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        "<!-- it's one\n"
        '<link rel="canonical" href="https://new.example/canon">\n'
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound"]
    assert not _file_manual(report)


@pytest.mark.parametrize(
    "body",
    [
        'for (var i=0;i<n;i++) { var u = "https://old.example/x"; }',
        'if (a<b) { var u = "https://old.example/x"; }',
    ],
    ids=["lt-var", "lt-expr"],
)
def test_script_raw_text_comparison_is_not_a_tag(tmp_path, capsys, body):
    html = f"<script>{body}</script>\n"
    expected = f"<script>{body.replace('https://old.example/x', '/x')}</script>\n"
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_comment_text_url_and_following_link_content(tmp_path, capsys):
    html = (
        "<!-- https://old.example/x -->\n"
        '<a href="https://old.example/y">y</a>\n'
    )
    expected = (
        "<!-- /x -->\n"
        '<a href="/y">y</a>\n'
    )
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content", "content"]
        assert not _file_manual(report)


def test_comment_containing_domain_bound_tag_and_link(tmp_path, capsys):
    html = (
        '<!-- <link rel="canonical" href="https://old.example/canon"> -->\n'
        '<a href="https://old.example/y">y</a>\n'
    )
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html.replace(
        "https://old.example/y", "/y"
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["content"]
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        '<!-- <link rel="canonical" href="https://new.example/canon"> -->\n'
        '<a href="/y">y</a>\n'
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound", "content"]
    assert not _file_manual(report)


def test_comment_containing_anchor_is_rewritten(tmp_path, capsys):
    html = '<!-- <a href="https://old.example/x">x</a> -->\n'
    expected = '<!-- <a href="/x">x</a> -->\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_cdata_domain_bound_canonical(tmp_path, capsys):
    html = '<![CDATA[ <link rel="canonical" href="https://old.example/canon"> ]]>\n'
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        '<![CDATA[ <link rel="canonical" href="https://new.example/canon"> ]]>\n'
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound"]
    assert not _file_manual(report)


def test_cdata_containing_anchor_is_rewritten(tmp_path, capsys):
    html = '<![CDATA[ <a href="https://old.example/x">x</a> ]]>\n'
    expected = '<![CDATA[ <a href="/x">x</a> ]]>\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_cdata_text_url_is_content(tmp_path, capsys):
    html = "<![CDATA[ https://old.example/x ]]>\n"
    expected = "<![CDATA[ /x ]]>\n"
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_short_comment_before_link_is_content(tmp_path, capsys):
    html = '<!-- c --> <a href="https://old.example/x">x</a>\n'
    expected = '<!-- c --> <a href="/x">x</a>\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_script_and_link_content_rewrites(tmp_path, capsys):
    html = (
        '<script>var u = "https://old.example/api/";</script>\n'
        '<a href="https://old.example/y">y</a>\n'
    )
    expected = (
        '<script>var u = "/api/";</script>\n'
        '<a href="/y">y</a>\n'
    )
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content", "content"]
        assert not _file_manual(report)


def test_style_raw_text_url_is_content(tmp_path, capsys):
    html = '<style>body { background: url("https://old.example/bg.png"); }</style>\n'
    expected = '<style>body { background: url("/bg.png"); }</style>\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_comment_opener_inside_quoted_attribute_is_not_a_comment(tmp_path, capsys):
    html = '<div data-x="<!--"><a href="https://old.example/x">x</a></div>\n'
    expected = '<div data-x="<!--"><a href="/x">x</a></div>\n'
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_script_literal_and_lt_inside_quoted_attributes_are_not_tags(tmp_path, capsys):
    html = (
        '<div data-x="<script>" title="a < b">'
        '<a href="https://old.example/x">x</a></div>\n'
    )
    expected = (
        '<div data-x="<script>" title="a < b">'
        '<a href="/x">x</a></div>\n'
    )
    for name, new_domain in (("no-new", None), ("with-new", "new.example")):
        root, out = _apply_fixture(tmp_path, capsys, name, html, new_domain)
        assert (root / "index.html").read_text(encoding="utf-8") == expected
        report = read_json(out)
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["content"]
        assert not _file_manual(report)


def test_unclosed_tag_after_comment_is_manual(tmp_path, capsys):
    html = '<!-- c -->\n<a href="https://old.example/x"\n'
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["manual-context"]


def test_unquoted_self_closing_attribute_value_drops_slash(tmp_path, capsys):
    html = '<meta content="https://old.example/og" property=og:url/>\n'
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]

    root, out = _apply_fixture(tmp_path, capsys, "with-new", html, "new.example")
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == (
        '<meta content="https://new.example/og" property=og:url/>\n'
    )
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["domain-bound"]
    assert not _file_manual(report)


def test_overlong_tag_stops_at_cap(tmp_path, capsys):
    huge = "<div " + "x" * (relink.MAX_TAG_BYTES + 32) + "'\n"
    html = huge + '<a href="https://old.example/x">x</a>\n'
    root, out = _apply_fixture(tmp_path, capsys, "no-new", html)
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == huge + '<a href="/x">x</a>\n'
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["content"]
    assert not _file_manual(report)


N3_DOMAIN_BOUND_ROWS = [
    (
        "n3_canon",
        '<script>var s = \'<link rel="canonical" href="https://old.example/canon">\';</script>\n',
    ),
    (
        "n3_og",
        '<script>var s = \'<meta property="og:url" content="https://old.example/og">\';</script>\n',
    ),
    (
        "n3_xhtml",
        '<script>var s = \'<xhtml:link rel="canonical" href="https://old.example/canon">\';</script>\n',
    ),
    (
        "n3_style_embedded",
        '<style>/* \'<link rel="canonical" href="https://old.example/canon">\' */</style>\n',
    ),
    (
        "n3_canon_escaped",
        '<script>var s = "<link rel=\\"canonical\\" href=\\"https://old.example/canon\\">";</script>\n',
    ),
    (
        "n3_style_embedded_escaped",
        '<style>/* "<link rel=\\"canonical\\" href=\\"https://old.example/canon\\">" */</style>\n',
    ),
    (
        "n3_canon_escaped_single",
        "<script>var s = '<link rel=\\'canonical\\' href=\\'https://old.example/canon\\'>';</script>\n",
    ),
]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
@pytest.mark.parametrize(
    "name,html", N3_DOMAIN_BOUND_ROWS, ids=[row[0] for row in N3_DOMAIN_BOUND_ROWS]
)
def test_raw_text_embedded_domain_bound_is_manual_both_modes(
    tmp_path, capsys, name, html, new_domain
):
    root, out = _apply_fixture(
        tmp_path, capsys, f"{name}-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert len(entries) == 1
    assert entries[0]["category"] == "domain-bound"
    assert entries[0]["text"] == (
        "https://old.example/canon"
        if "canon" in html else "https://old.example/og"
    )
    assert "raw-text <script>/<style> body" in entries[0]["hint"]
    assert "runtime-emitted markup" in entries[0]["hint"]


def test_raw_text_embedded_domain_bound_with_new_domain_not_rewritten(tmp_path, capsys):
    html = N3_DOMAIN_BOUND_ROWS[0][1]
    root, out = _apply_fixture(
        tmp_path, capsys, "explicit-new", html, "new.example"
    )
    converted = (root / "index.html").read_text(encoding="utf-8")
    assert converted == html
    assert "https://new.example/canon" not in converted
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_raw_text_embedded_domain_bound_mixed_plain_url(tmp_path, capsys, new_domain):
    html = (
        '<script>var s = \'<link rel="canonical" href="https://old.example/canon">\'; '
        'var t = "https://old.example/x";</script>\n'
    )
    expected = html.replace("https://old.example/x", "/x")
    root, out = _apply_fixture(
        tmp_path, capsys, f"mixed-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == expected
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert len(findings) == 1
    assert findings[0]["category"] == "content"
    assert findings[0]["old"] == "https://old.example/x"
    assert findings[0]["new"] == "/x"
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]
    assert entries[0]["text"] == "https://old.example/canon"


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_raw_text_escaped_embedded_domain_bound_mixed_plain_url(
    tmp_path, capsys, new_domain
):
    html = (
        '<script>var s = "<link rel=\\"canonical\\" href=\\"https://old.example/canon\\">"; '
        'var t = "https://old.example/x";</script>\n'
    )
    expected = html.replace("https://old.example/x", "/x")
    root, out = _apply_fixture(
        tmp_path, capsys, f"mixed-escaped-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == expected
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert len(findings) == 1
    assert findings[0]["category"] == "content"
    assert findings[0]["old"] == "https://old.example/x"
    assert findings[0]["new"] == "/x"
    entries = _file_manual(report)
    assert [e["category"] for e in entries] == ["domain-bound"]
    assert entries[0]["text"] == "https://old.example/canon"
    assert entries[0]["hint"] == relink.RAW_TEXT_DOMAIN_BOUND_HINT


JS_DOMAIN_BOUND_ROWS = [
    (
        "js_canon_unescaped",
        "var s = '<link rel=\"canonical\" href=\"https://old.example/canon\">';\n",
    ),
    (
        "js_canon_escaped",
        'var s = "<link rel=\\"canonical\\" href=\\"https://old.example/canon\\">";\n',
    ),
]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
@pytest.mark.parametrize(
    "name,js", JS_DOMAIN_BOUND_ROWS, ids=[row[0] for row in JS_DOMAIN_BOUND_ROWS]
)
def test_js_string_literal_embedded_domain_bound_is_manual_both_modes(
    tmp_path, capsys, name, js, new_domain
):
    base = tmp_path / f"{name}-{new_domain or 'none'}"
    base.mkdir()
    root, out = make_root(base, {"app.js": js})
    args = [
        "--root", str(root), "--old-host", "old.example", "--apply",
        "--report-dir", str(out),
    ]
    if new_domain:
        args += ["--new-domain", new_domain]
    code, _, stderr = run(args, capsys)
    assert code == 0, stderr
    assert (root / "app.js").read_text(encoding="utf-8") == js
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report, "app.js")
    assert len(entries) == 1
    assert entries[0]["category"] == "domain-bound"
    assert entries[0]["text"] == "https://old.example/canon"
    assert entries[0]["hint"] == relink.JS_DOMAIN_BOUND_HINT


def test_js_domain_bound_hint_wording():
    assert relink.JS_DOMAIN_BOUND_HINT == (
        "markup-shaped domain-bound reference inside a JS string literal "
        "(runtime-emitted markup); left untouched — review manually"
    )
    assert "raw-text" not in relink.JS_DOMAIN_BOUND_HINT


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_js_plain_url_literal_remains_content_rewrite(tmp_path, capsys, new_domain):
    js = 'var u = "https://old.example/x";\n'
    base = tmp_path / f"js-plain-{new_domain or 'none'}"
    base.mkdir()
    root, out = make_root(base, {"app.js": js})
    args = [
        "--root", str(root), "--old-host", "old.example", "--apply",
        "--report-dir", str(out),
    ]
    if new_domain:
        args += ["--new-domain", new_domain]
    code, _, stderr = run(args, capsys)
    assert code == 0, stderr
    assert (root / "app.js").read_text(encoding="utf-8") == 'var u = "/x";\n'
    report = read_json(out)
    findings = report["findings"]["app.js"]
    assert [f["category"] for f in findings] == ["content"]
    assert not _file_manual(report, "app.js")


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_raw_text_plain_urls_and_non_domain_bound_markup_remain_content(
    tmp_path, capsys, new_domain
):
    html = (
        '<script>var u = "https://old.example/x";</script>\n'
        '<script>var s = \'<a href="https://old.example/a">a</a>\';</script>\n'
        '<style>body { background: url("https://old.example/bg.png"); }</style>\n'
    )
    expected = (
        '<script>var u = "/x";</script>\n'
        '<script>var s = \'<a href="/a">a</a>\';</script>\n'
        '<style>body { background: url("/bg.png"); }</style>\n'
    )
    root, out = _apply_fixture(
        tmp_path, capsys, f"guards-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == expected
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["content", "content", "content"]
    assert not _file_manual(report)


SLASH_CLOSE_ROWS = [
    (
        "slash_link",
        '<script>x</script/><link rel="canonical" href="https://old.example/canon">\n',
        '<script>x</script/><link rel="canonical" href="https://new.example/canon">\n',
    ),
    (
        "slash_og",
        '<script>x</script/><meta property="og:url" content="https://old.example/og">\n',
        '<script>x</script/><meta property="og:url" content="https://new.example/og">\n',
    ),
]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
@pytest.mark.parametrize(
    "name,html,converted_new",
    SLASH_CLOSE_ROWS,
    ids=[row[0] for row in SLASH_CLOSE_ROWS],
)
def test_raw_text_slash_close_restores_following_domain_bound_tag(
    tmp_path, capsys, name, html, converted_new, new_domain
):
    root, out = _apply_fixture(
        tmp_path, capsys, f"{name}-{new_domain or 'none'}", html, new_domain
    )
    final = (root / "index.html").read_text(encoding="utf-8")
    report = read_json(out)
    if new_domain:
        assert final == converted_new
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["domain-bound"]
        assert not _file_manual(report)
    else:
        assert final == html
        assert report["findings"] == {}
        entries = _file_manual(report)
        assert [e["category"] for e in entries] == ["domain-bound"]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_raw_text_slash_close_following_anchor_is_content(tmp_path, capsys, new_domain):
    html = '<script>x</script/><a href="https://old.example/x">x</a>\n'
    expected = '<script>x</script/><a href="/x">x</a>\n'
    root, out = _apply_fixture(
        tmp_path, capsys, f"slash-guard-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == expected
    report = read_json(out)
    findings = report["findings"]["index.html"]
    assert [f["category"] for f in findings] == ["content"]
    assert not _file_manual(report)


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_ld_json_slash_close_restores_following_raw_text_domain_bound(
    tmp_path, capsys, new_domain
):
    html = (
        '<script type="application/ld+json">{"x":1}</script/>'
        '<script>var s=\'<link rel="canonical" href="https://old.example/canon">\';</script>\n'
    )
    root, out = _apply_fixture(
        tmp_path, capsys, f"ld-slash-{new_domain or 'none'}", html, new_domain
    )
    assert (root / "index.html").read_text(encoding="utf-8") == html
    report = read_json(out)
    assert report["findings"] == {}
    entries = _file_manual(report)
    assert len(entries) == 1
    assert entries[0]["category"] == "domain-bound"
    assert entries[0]["text"] == "https://old.example/canon"
    assert entries[0]["hint"] == relink.RAW_TEXT_DOMAIN_BOUND_HINT


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_ld_json_url_remains_domain_bound_guard(tmp_path, capsys, new_domain):
    html = '<script type="application/ld+json">{"url": "https://old.example/x"}</script>\n'
    converted = '<script type="application/ld+json">{"url": "https://new.example/x"}</script>\n'
    root, out = _apply_fixture(
        tmp_path, capsys, f"ld-guard-{new_domain or 'none'}", html, new_domain
    )
    report = read_json(out)
    if new_domain:
        assert (root / "index.html").read_text(encoding="utf-8") == converted
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["domain-bound"]
        assert not _file_manual(report)
    else:
        assert (root / "index.html").read_text(encoding="utf-8") == html
        assert report["findings"] == {}
        entries = _file_manual(report)
        assert [e["category"] for e in entries] == ["domain-bound"]


@pytest.mark.parametrize(
    "new_domain", [None, "new.example"], ids=["no-new", "with-new"]
)
def test_ld_json_slash_close_following_domain_bound_markup_guard(
    tmp_path, capsys, new_domain
):
    html = (
        '<script type="application/ld+json">{"x":1}</script/>'
        '<link rel="canonical" href="https://old.example/canon">\n'
    )
    converted = (
        '<script type="application/ld+json">{"x":1}</script/>'
        '<link rel="canonical" href="https://new.example/canon">\n'
    )
    root, out = _apply_fixture(
        tmp_path, capsys, f"ld-slash-markup-{new_domain or 'none'}", html, new_domain
    )
    report = read_json(out)
    if new_domain:
        assert (root / "index.html").read_text(encoding="utf-8") == converted
        findings = report["findings"]["index.html"]
        assert [f["category"] for f in findings] == ["domain-bound"]
        assert not _file_manual(report)
    else:
        assert (root / "index.html").read_text(encoding="utf-8") == html
        assert report["findings"] == {}
        entries = _file_manual(report)
        assert [e["category"] for e in entries] == ["domain-bound"]


def test_version_is_0_1_5(capsys):
    assert relink.VERSION == "0.1.5"
    code, stdout, _ = run(["--version"], capsys)
    assert code == 0
    assert stdout.strip() == "httpdocs-relink 0.1.5"
