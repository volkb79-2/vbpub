"""User-facing usage docs keep their linked contracts and closed choices."""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

from nyxloom.session_extract.usage.anchors import COVERAGE_ASSUMPTIONS, KINDS, SOURCES

PROJECT = Path(__file__).resolve().parents[1]
DOCS = {
    PROJECT / "README.md",
    PROJECT / "docs" / "DESIGN-GUIDE.md",
    PROJECT / "docs" / "CONSUMERS.md",
}
SESSION_USAGE_DOCS = (
    PROJECT / "src" / "nyxloom" / "session_extract" / "README.md",
    PROJECT / "docs" / "CONSUMERS.md",
    PROJECT / "docs" / "DESIGN-GUIDE.md",
)
SESSION_USAGE_SCHEMA = (
    PROJECT
    / "src"
    / "nyxloom"
    / "schemas"
    / "session-family-usage-v1.schema.json"
)
BACKLOG_TYPE_DOCS = (
    PROJECT / "docs" / "backlog-entries-spec.md",
    PROJECT / "docs" / "spine-documents-spec.md",
    PROJECT / "docs" / "CLI-REFERENCE.md",
)


def _slug(heading: str) -> str:
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[^\w -]", "", text.lower())
    return re.sub(r"\s+", "-", text.strip())


def _heading_ids(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    headings = re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, flags=re.MULTILINE)
    return {_slug(heading) for heading in headings}


def _schema_enum_strings(node):
    if isinstance(node, dict):
        enum_values = node.get("enum")
        if isinstance(enum_values, list):
            yield from (value for value in enum_values if isinstance(value, str))
        for child in node.values():
            yield from _schema_enum_strings(child)
    elif isinstance(node, list):
        for child in node:
            yield from _schema_enum_strings(child)


def test_usage_docs_resolve_every_cross_document_anchor():
    unresolved: list[str] = []
    for source in DOCS:
        text = source.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = target.split()[0]
            file_part, separator, fragment = target.partition("#")
            destination = (source.parent / file_part).resolve() if file_part else source.resolve()
            if destination not in DOCS or not separator:
                continue
            anchor = urllib.parse.unquote(fragment)
            if anchor not in _heading_ids(destination):
                unresolved.append(f"{source.relative_to(PROJECT)} -> {target}")

    assert unresolved == []


def test_usage_anchor_choice_values_are_documented():
    human_docs = "\n".join(path.read_text(encoding="utf-8") for path in DOCS)
    for choice in KINDS | SOURCES | COVERAGE_ASSUMPTIONS:
        assert f"`{choice}`" in human_docs


def test_every_backlog_type_choice_is_documented():
    schema = json.loads(
        (PROJECT / "src" / "nyxloom" / "schemas" / "backlog-entry.schema.json").read_text(
            encoding="utf-8"
        )
    )
    human_docs = "\n".join(path.read_text(encoding="utf-8") for path in BACKLOG_TYPE_DOCS)
    for choice in schema["properties"]["type"]["enum"]:
        assert choice in human_docs


def test_every_session_family_usage_enum_value_is_documented():
    schema = json.loads(SESSION_USAGE_SCHEMA.read_text(encoding="utf-8"))
    human_docs = "\n".join(
        path.read_text(encoding="utf-8") for path in SESSION_USAGE_DOCS
    )
    undocumented = sorted({
        value
        for value in _schema_enum_strings(schema)
        if re.search(
            rf"`{re.escape(value)}`|"
            rf"{re.escape(json.dumps(value, ensure_ascii=False))}",
            human_docs,
        ) is None
    })

    assert undocumented == [], (
        "session-family-usage-v1 enum values need a standalone inline-code "
        f"token or quoted JSON value in a human doc: {undocumented}"
    )


def test_usage_anchor_docs_distinguish_missing_default_and_explicit_stores():
    for path in DOCS:
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "absent default anchor store is normal" in text
        assert "missing explicitly selected anchor file" in text
        assert "unreadable" in text


def test_every_usage_report_format_is_documented():
    human_docs = "\n".join(path.read_text(encoding="utf-8") for path in DOCS)
    for value in ("table", "json", "csv", "html", "pdf"):
        assert f"`{value}`" in human_docs


def test_usage_privacy_anchor_and_active_span_semantics_are_in_all_human_docs():
    for path in DOCS:
        text = path.read_text(encoding="utf-8")
        assert "stable hash" in text and "project_id" in text
        assert "agent_type" in text
        assert "--anchor-file" in text
        assert "ACTIVE SPAN SUM" in text
        assert "can exceed wall duration" in text
        assert "conflicted" in text
        assert "missing parent directories" in text
