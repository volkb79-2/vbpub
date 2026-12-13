"""User-facing usage docs keep their linked contracts and closed choices."""

from __future__ import annotations

import json
import re
import runpy
import sys
import urllib.parse
from pathlib import Path

import pytest

from nyxloom.session_extract.usage.anchors import COVERAGE_ASSUMPTIONS, KINDS, SOURCES
from nyxloom.session_extract.usage import enum_docs
from nyxloom.session_extract.usage.enum_docs import (
    ENUM_BLOCK_END,
    ENUM_BLOCK_START,
    render_enum_block,
    replace_enum_block,
)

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
NL70_REPORT = (
    PROJECT
    / "nyxloom-trove"
    / "reports"
    / "nyxloom-NL70-series-report-2026-12-13.md"
)
NL70_RECEIPT = (
    PROJECT
    / "nyxloom-trove"
    / "reports"
    / "nyxloom-NL70-tester-unified-receipt-2026-12-13.json"
)
RECEIPT_ROW_START = "<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW -->"
RECEIPT_ROW_END = "<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"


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


def _invoke_enum_docs(args: list[str], monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["enum_docs", *args])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(Path(enum_docs.__file__)), run_name="__main__")
    return result.value.code, capsys.readouterr()


def _render_nl70_receipt_row(receipt: dict[str, object]) -> str:
    claims = receipt["claims"]
    r0 = claims[0]
    r1 = claims[1]
    assert r0["rigor"] == "R0"
    assert r1["rigor"] == "R1"
    coverage = r1["coverage"]
    artifacts = receipt["artifact_paths"]
    return (
        f"| `{receipt['run_id']}` at commit `{receipt['commit']}` on "
        f"`{receipt['host']}`, lane `{receipt['lane']}` | "
        f"`{receipt['outcome']}`, exit "
        f"`{receipt['exit_code']}`; base `{receipt['judgment']['resolved']['base']}`; "
        f"R0 `{r0['status']}` / R1 `{r1['status']}`; "
        f"R1 `{receipt['judgment']['r1']['mode']}`: "
        f"{coverage['covered']:,}/{coverage['executable']:,} changed executable lines, "
        f"{coverage['branches_covered']:,}/{coverage['branches_total']:,} branches "
        f"in that judgment, {coverage['pct']:.1f}% combined line+branch coverage, "
        f"{coverage['considered']} changed source files; scope `{receipt['scope']}`; "
        f"slice OOM-kill event delta `{receipt['slice_oom_kill_delta']}` | "
        f"`{artifacts['committed_receipt']}`; `{artifacts['wrapper_log']}`; "
        f"`{artifacts['verdict_json']}`; `{artifacts['controller_artifacts_dir']}` |"
    )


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
    assert enum_docs.DEFAULT_README == SESSION_USAGE_README
    assert enum_docs.DEFAULT_SCHEMA == SESSION_USAGE_SCHEMA
    schema = json.loads(SESSION_USAGE_SCHEMA.read_text(encoding="utf-8"))
    readme = _read_lf_text(SESSION_USAGE_README)
    assert readme.count(ENUM_BLOCK_START) == 1, (
        "session-family-usage README must contain exactly one enum block start marker"
    )
    assert readme.count(ENUM_BLOCK_END) == 1, (
        "session-family-usage README must contain exactly one enum block end marker"
    )

    start = readme.index(ENUM_BLOCK_START)
    end = readme.index(ENUM_BLOCK_END)
    assert start < end, "session-family-usage enum block markers are out of order"
    assert start == 0 or readme[start - 1] == "\n", (
        "session-family-usage enum start marker must occupy its own line"
    )
    end_after_marker = end + len(ENUM_BLOCK_END)
    assert end_after_marker == len(readme) or readme[end_after_marker] == "\n", (
        "session-family-usage enum end marker must occupy its own line"
    )

    actual = readme[start:end_after_marker]
    expected = render_enum_block(schema)
    assert actual == expected, (
        "session-family-usage README enum block must exactly match the "
        "schema-derived JSON Pointer locations and values"
    )


def test_enum_docs_cli_render_mode_is_read_only_and_tracks_schema(
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema = {"properties": {"state": {"enum": ["new", "done"]}}}
    readme = (
        f"before\n{ENUM_BLOCK_START}\nold block\n{ENUM_BLOCK_END}\nafter"
    )
    schema_path.write_text(json.dumps(schema), encoding="utf-8")
    readme_path.write_text(readme, encoding="utf-8")
    original = readme_path.read_bytes()

    code, output = _invoke_enum_docs(
        ["--schema", str(schema_path), "--readme", str(readme_path)],
        monkeypatch,
        capsys,
    )

    assert code == 0
    expected = f"before\n{render_enum_block(schema)}\nafter"
    assert output.out == expected
    assert output.err == ""
    assert readme_path.read_bytes() == original

    changed_schema = {"properties": {"state": {"enum": ["new", "paused"]}}}
    schema_path.write_text(json.dumps(changed_schema), encoding="utf-8")
    changed_code, changed_output = _invoke_enum_docs(
        ["--schema", str(schema_path), "--readme", str(readme_path)],
        monkeypatch,
        capsys,
    )
    assert changed_code == 0
    assert changed_output.out != output.out
    assert "  - `paused`" in changed_output.out
    assert "  - `done`" not in changed_output.out
    assert readme_path.read_bytes() == original


def test_enum_docs_cli_check_mode_reports_current_and_stale_without_writing(
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema = {"properties": {"state": {"enum": ["new", "done"]}}}
    schema_path.write_text(json.dumps(schema), encoding="utf-8")
    readme_path.write_text(
        f"before\n{render_enum_block(schema)}\nafter\n", encoding="utf-8"
    )
    original = readme_path.read_bytes()

    current_code, current_output = _invoke_enum_docs(
        ["--check", "--schema", str(schema_path), "--readme", str(readme_path)],
        monkeypatch,
        capsys,
    )

    assert current_code == 0
    assert current_output.out == ""
    assert "README enum block is current" in current_output.err
    assert readme_path.read_bytes() == original

    schema_path.write_text(
        json.dumps({"properties": {"state": {"enum": ["new", "paused"]}}}),
        encoding="utf-8",
    )
    stale_code, stale_output = _invoke_enum_docs(
        ["--check", "--schema", str(schema_path), "--readme", str(readme_path)],
        monkeypatch,
        capsys,
    )

    assert stale_code == 1
    assert stale_output.out == ""
    assert "README enum block is stale" in stale_output.err
    assert "--write" in stale_output.err
    assert readme_path.read_bytes() == original


def test_enum_docs_cli_rejects_mutually_exclusive_write_and_check(
    monkeypatch, capsys
):
    code, output = _invoke_enum_docs(["--write", "--check"], monkeypatch, capsys)

    assert code == 2
    assert "not allowed with argument" in output.err


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_enum_docs_cli_write_mode_preserves_newline_convention(
    tmp_path, monkeypatch, capsys, newline
):
    schema = {"properties": {"state": {"enum": ["ready", "blocked"]}}}
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema_path.write_text(json.dumps(schema), encoding="utf-8")
    original = (
        f"before{newline}{ENUM_BLOCK_START}{newline}old block{newline}"
        f"{ENUM_BLOCK_END}{newline}after{newline}"
    )
    readme_path.write_bytes(original.encode("utf-8"))

    code, output = _invoke_enum_docs(
        [
            "--write",
            "--schema",
            str(schema_path),
            "--readme",
            str(readme_path),
        ],
        monkeypatch,
        capsys,
    )

    assert code == 0
    assert output.out == ""
    assert output.err == ""
    expected_block = render_enum_block(schema).replace("\n", newline)
    assert readme_path.read_bytes() == (
        f"before{newline}{expected_block}{newline}after{newline}".encode("utf-8")
    )


def test_enum_docs_cli_refuses_mixed_enum_without_writing(
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema_path.write_text(
        json.dumps({"properties": {"state": {"enum": ["ready", None]}}}),
        encoding="utf-8",
    )
    readme_path.write_text(
        f"{ENUM_BLOCK_START}\nold block\n{ENUM_BLOCK_END}\n", encoding="utf-8"
    )
    original = readme_path.read_bytes()

    code, output = _invoke_enum_docs(
        [
            "--write",
            "--schema",
            str(schema_path),
            "--readme",
            str(readme_path),
        ],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert "enum at /properties/state/enum contains a non-string value at index 1" in output.err
    assert output.out == ""
    assert readme_path.read_bytes() == original


def test_enum_docs_cli_refuses_prefixed_end_marker_without_writing(
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema_path.write_text(
        json.dumps({"properties": {"state": {"enum": ["ready"]}}}),
        encoding="utf-8",
    )
    original = (
        f"{ENUM_BLOCK_START}\nold block\n"
        f"prefix {ENUM_BLOCK_END}\n"
    ).encode("utf-8")
    readme_path.write_bytes(original)

    code, output = _invoke_enum_docs(
        [
            "--write",
            "--schema",
            str(schema_path),
            "--readme",
            str(readme_path),
        ],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert "README enum end marker must start on its own line" in output.err
    assert output.out == ""
    assert readme_path.read_bytes() == original


def test_enum_docs_cli_refuses_fused_start_marker_without_writing(
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema_path.write_text(
        json.dumps({"properties": {"state": {"enum": ["ready"]}}}),
        encoding="utf-8",
    )
    original = (
        f"{ENUM_BLOCK_START}<!-- fused text\nold block\n"
        f"{ENUM_BLOCK_END}\n"
    ).encode("utf-8")
    readme_path.write_bytes(original)

    code, output = _invoke_enum_docs(
        [
            "--write",
            "--schema",
            str(schema_path),
            "--readme",
            str(readme_path),
        ],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert "README enum start marker must occupy its own line" in output.err
    assert output.out == ""
    assert readme_path.read_bytes() == original


@pytest.mark.parametrize(
    ("readme", "message"),
    [
        ("", "exactly one enum start marker"),
        (f"{ENUM_BLOCK_START}\n", "exactly one enum end marker"),
        (
            f"{ENUM_BLOCK_START}\n{ENUM_BLOCK_END}\n{ENUM_BLOCK_END}",
            "exactly one enum end marker",
        ),
        (
            f"{ENUM_BLOCK_START}\n{ENUM_BLOCK_START}\n{ENUM_BLOCK_END}",
            "exactly one enum start marker",
        ),
        (
            f"{ENUM_BLOCK_END}\n{ENUM_BLOCK_START}",
            "start marker must precede its end marker",
        ),
        (
            f"prefix {ENUM_BLOCK_START}\n{ENUM_BLOCK_END}",
            "start marker must occupy its own line",
        ),
        (
            f"{ENUM_BLOCK_START}fused text\n{ENUM_BLOCK_END}",
            "start marker must occupy its own line",
        ),
        (
            f"{ENUM_BLOCK_START}\n{ENUM_BLOCK_END} suffix",
            "end marker must occupy its own line",
        ),
        (
            f"{ENUM_BLOCK_START}\nold block\nprefix {ENUM_BLOCK_END}",
            "end marker must start on its own line",
        ),
    ],
)
def test_enum_docs_refuses_damaged_marker_blocks(readme, message):
    with pytest.raises(ValueError, match=message):
        replace_enum_block(readme, render_enum_block({}))


def test_enum_docs_escapes_json_pointer_segments_and_rejects_non_array_enum():
    block = render_enum_block({"properties": {"a/b~c": {"enum": ["value"]}}})
    assert "`/properties/a~1b~0c/enum`" in block
    with pytest.raises(ValueError, match="enum at /properties/state must be an array"):
        render_enum_block({"properties": {"state": {"enum": "ready"}}})


def test_enum_docs_accepts_end_marker_at_eof_without_adding_a_final_newline():
    readme = f"{ENUM_BLOCK_START}\nold block\n{ENUM_BLOCK_END}"
    updated = replace_enum_block(readme, render_enum_block({}))
    assert updated == render_enum_block({})
    assert not updated.endswith("\n")


def test_nl70_tester_unified_receipt_row_matches_json_excerpt_exactly():
    receipt = json.loads(NL70_RECEIPT.read_text(encoding="utf-8"))
    report = NL70_REPORT.read_text(encoding="utf-8")
    assert "assay_version" in receipt
    assert receipt["assay_version"] == "12.4.2.dev3027+g7aa1d2838"
    commit_suffixes = re.findall(r"\+g([0-9a-fA-F]+)", receipt["assay_version"])
    assert len(commit_suffixes) == 1
    commit_suffix = commit_suffixes[0]
    assert receipt["assay_version"].endswith(f"+g{commit_suffix}")
    assert receipt["commit"].startswith(commit_suffix)
    assert report.count(RECEIPT_ROW_START) == 1
    assert report.count(RECEIPT_ROW_END) == 1
    start = report.index(RECEIPT_ROW_START)
    end = report.index(RECEIPT_ROW_END)
    assert start < end
    assert report.rfind("\n", 0, start) == report.rfind("\n", 0, end)
    actual = report[start + len(RECEIPT_ROW_START) : end]
    expected = _render_nl70_receipt_row(receipt)
    assert f"|{actual}|" == expected
    assert f"lane `{receipt['lane']}`" in f"|{actual}|"
    coverage = receipt["claims"][1]["coverage"]
    assert (
        f"{coverage['pct']:.1f}% combined line+branch coverage" in expected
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
