"""User-facing usage docs keep their linked contracts and closed choices."""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator
from pathlib import Path

from nyxloom.session_extract.usage.anchors import COVERAGE_ASSUMPTIONS, KINDS, SOURCES

PROJECT = Path(__file__).resolve().parents[1]
DOCS = {
    PROJECT / "README.md",
    PROJECT / "docs" / "DESIGN-GUIDE.md",
    PROJECT / "docs" / "CONSUMERS.md",
}
SESSION_USAGE_README = PROJECT / "src" / "nyxloom" / "session_extract" / "README.md"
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
SESSION_USAGE_ENUM_START = "<!-- BEGIN GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->"
SESSION_USAGE_ENUM_END = "<!-- END GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->"


def _slug(heading: str) -> str:
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[^\w -]", "", text.lower())
    return re.sub(r"\s+", "-", text.strip())


def _heading_ids(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    headings = re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, flags=re.MULTILINE)
    return {_slug(heading) for heading in headings}


def _read_lf_text(path: Path) -> str:
    # Newline convention for exact Markdown comparisons: UTF-8 with CRLF and
    # bare CR normalized to LF before comparing the block.
    text = path.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _json_pointer_escape(segment: str | int) -> str:
    return str(segment).replace("~", "~0").replace("/", "~1")


def _schema_string_enums(
    node: object, pointer: str = ""
) -> Iterator[tuple[str, tuple[str, ...]]]:
    if isinstance(node, dict):
        enum_values = node.get("enum")
        if isinstance(enum_values, list) and all(
            isinstance(value, str) for value in enum_values
        ):
            yield pointer + "/enum", tuple(enum_values)
        for key, child in node.items():
            yield from _schema_string_enums(
                child, pointer + "/" + _json_pointer_escape(key)
            )
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _schema_string_enums(child, pointer + "/" + str(index))


def _render_session_usage_enum_block(schema: object) -> str:
    lines = [SESSION_USAGE_ENUM_START]
    for location, values in sorted(_schema_string_enums(schema)):
        lines.append(f"- `{location}`")
        lines.extend(f"  - `{value}`" for value in values)
    lines.append(SESSION_USAGE_ENUM_END)
    return "\n".join(lines)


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


def test_session_family_usage_enum_block_matches_schema_exactly():
    schema = json.loads(SESSION_USAGE_SCHEMA.read_text(encoding="utf-8"))
    readme = _read_lf_text(SESSION_USAGE_README)
    assert readme.count(SESSION_USAGE_ENUM_START) == 1, (
        "session-family-usage README must contain exactly one enum block start marker"
    )
    assert readme.count(SESSION_USAGE_ENUM_END) == 1, (
        "session-family-usage README must contain exactly one enum block end marker"
    )

    start = readme.index(SESSION_USAGE_ENUM_START)
    end = readme.index(SESSION_USAGE_ENUM_END)
    assert start < end, "session-family-usage enum block markers are out of order"
    assert start == 0 or readme[start - 1] == "\n", (
        "session-family-usage enum start marker must occupy its own line"
    )
    end_after_marker = end + len(SESSION_USAGE_ENUM_END)
    assert end_after_marker == len(readme) or readme[end_after_marker] == "\n", (
        "session-family-usage enum end marker must occupy its own line"
    )

    actual = readme[start:end_after_marker]
    expected = _render_session_usage_enum_block(schema)
    assert actual == expected, (
        "session-family-usage README enum block must exactly match the "
        "schema-derived JSON Pointer locations and values"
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
