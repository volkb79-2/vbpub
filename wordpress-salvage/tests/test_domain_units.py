"""Unit tests for the domain modules that stand between the CLI and the network.

Each test here targets a structural guarantee the external review demanded:
path containment, symlink refusal, staged publish, sitemap discovery without a
hand-rolled regex, and reference verification.
"""

from __future__ import annotations

import os
from pathlib import Path

import cli_extended  # noqa: F401  (its availability is the harness precondition)
import pytest

from wpsalvage import publish, verify
from wpsalvage.errors import PathEscapeError, WorkspaceError
from wpsalvage.paths import assert_disjoint, safe_relative, within, write_bytes
from wpsalvage.sitemap import _parse_locs
from wpsalvage.urls import Site


@pytest.mark.parametrize("candidate", ["../escape", "/ok/../../etc/passwd", "a\\b", "", "C:/x"])
def test_safe_relative_refuses_escapes(candidate):
    with pytest.raises(PathEscapeError):
        safe_relative(candidate)


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [("a/b.html", "a/b.html"), ("/a/b.html", "a/b.html"), ("a//b.html", "a/b.html")],
)
def test_safe_relative_normalises_inside_paths(candidate, expected):
    assert safe_relative(candidate) == expected


def test_write_bytes_refuses_a_symlink_destination(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.txt"
    target.write_text("secret", encoding="utf-8")
    os.symlink(target, root / "link.txt")
    with pytest.raises(PathEscapeError):
        write_bytes(str(root), "link.txt", b"new")


def test_within_stays_inside_the_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert within(str(root), "a/b") == str(root / "a" / "b")
    with pytest.raises(PathEscapeError):
        within(str(root), "../root2/x")


def test_assert_disjoint_refuses_nested_roots(tmp_path):
    a = tmp_path / "a"
    (a / "b").mkdir(parents=True)
    with pytest.raises(PathEscapeError):
        assert_disjoint(str(a), str(a / "b"), "--raw", "--out")


def test_publish_stage_refuses_to_replace_foreign_output(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "index.html").write_text("<html></html>", encoding="utf-8")
    out = tmp_path / "site"
    out.mkdir()
    (out / "keep.txt").write_text("not ours", encoding="utf-8")
    with pytest.raises(WorkspaceError):
        publish.stage(str(raw), str(out))
    assert (out / "keep.txt").is_file(), "a refusal must not destroy foreign output"


def test_publish_stage_writes_the_mirror(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "index.html").write_text("<html>hi</html>", encoding="utf-8")
    out = tmp_path / "site"
    staged = publish.stage(str(raw), str(out))
    assert Path(staged, "index.html").is_file()


def test_sitemap_parses_a_urlset_and_an_index():
    urlset = b"""<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.org/a</loc></url>
      <url><loc> https://example.org/b </loc></url>
    </urlset>"""
    index = b"""<?xml version="1.0"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.org/sitemap-1.xml</loc></sitemap>
    </sitemapindex>"""
    locs, is_index = _parse_locs(urlset)
    assert locs == ["https://example.org/a", "https://example.org/b"]
    assert not is_index
    locs, is_index = _parse_locs(index)
    assert locs == ["https://example.org/sitemap-1.xml"]
    assert is_index


def test_verify_flags_a_missing_relative_reference(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    (out / "index.html").write_text(
        '<a href="about.html">ok</a><a href="gone.html">broken</a>', encoding="utf-8")
    (out / "about.html").write_text("<html>about</html>", encoding="utf-8")
    result = verify.run(str(out), Site("https://example.org"))
    assert result.pages >= 1
    assert any(item.get("ref") == "gone.html" for item in result.broken)
    assert not any(item.get("ref") == "about.html" for item in result.broken)


def test_verify_resolves_the_bare_root_and_a_document_relative_link(tmp_path):
    # The pre-fix resolver returned "/index.html" for href="/", i.e. an ABSOLUTE
    # target: os.path.join(out_dir, target) discarded out_dir and the reference
    # was reported broken even though the mirror root existed.
    site = tmp_path / "site"
    (site / "sub").mkdir(parents=True)
    (site / "index.html").write_text('<a href="/">root</a>', encoding="utf-8")
    (site / "sub" / "page.html").write_text(
        '<a href="../">up</a> <a href="?page_id=3">legacy query</a>', encoding="utf-8"
    )

    result = verify.run(str(site), Site("https://example.org"))

    assert result.broken == []
    assert result.pages == 2
