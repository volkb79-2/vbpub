"""User-facing usage docs keep their linked contracts and closed choices."""

from __future__ import annotations

import json
import re
import runpy
import sys
import tomllib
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
NL70_RECEIPT_TOOL = PROJECT / "tools" / "nl70_receipt_row.py"
BACKLOG_TYPE_DOCS = (
    PROJECT / "docs" / "backlog-entries-spec.md",
    PROJECT / "docs" / "spine-documents-spec.md",
    PROJECT / "docs" / "CLI-REFERENCE.md",
)
NL70_RECEIPT = (
    PROJECT
    / "nyxloom-trove"
    / "reports"
    / "nyxloom-NL70-tester-unified-receipt-2026-12-13.json"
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


def _invoke_nl70_receipt_row(args: list[str], monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [str(NL70_RECEIPT_TOOL), *args])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(NL70_RECEIPT_TOOL), run_name="__main__")
    return result.value.code, capsys.readouterr()


def _nl70_receipt_inputs(tmp_path):
    receipt = json.loads(NL70_RECEIPT.read_text(encoding="utf-8"))
    receipt_path = tmp_path / "receipt.json"
    report_path = tmp_path / "series-report.md"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    return receipt, receipt_path, report_path


def _nl70_row_renderer():
    return runpy.run_path(str(NL70_RECEIPT_TOOL))["render_nl70_receipt_row"]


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
    tmp_path, monkeypatch, capsys
):
    schema_path = tmp_path / "schema.json"
    readme_path = tmp_path / "README.md"
    schema_path.write_text(json.dumps({"properties": {}}), encoding="utf-8")
    original = f"{ENUM_BLOCK_START}\nold block\n{ENUM_BLOCK_END}\n".encode()
    readme_path.write_bytes(original)

    code, output = _invoke_enum_docs(
        [
            "--write",
            "--check",
            "--schema",
            str(schema_path),
            "--readme",
            str(readme_path),
        ],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert output.out == ""
    assert readme_path.read_bytes() == original


def test_enum_docs_accepts_horizontal_space_after_start_marker_and_rewrites_it():
    readme = (
        f"before\r\n{ENUM_BLOCK_START} \t\r\nold block\r\n"
        f"{ENUM_BLOCK_END}\r\nafter\r\n"
    )

    updated = replace_enum_block(readme, render_enum_block({"properties": {}}))

    expected_block = render_enum_block({"properties": {}}).replace("\n", "\r\n")
    assert updated == f"before\r\n{expected_block}\r\nafter\r\n"
    assert f"{ENUM_BLOCK_START} \t" not in updated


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


def test_nl70_receipt_renderer_and_commit_suffix_oracle():
    receipt = json.loads(NL70_RECEIPT.read_text(encoding="utf-8"))
    assert "assay_version" in receipt
    assay_version = receipt["assay_version"]
    assert isinstance(assay_version, str)
    assert assay_version.count("+g") == 1
    suffix_match = re.search(r"\+g([0-9a-fA-F]+)$", assay_version)
    assert suffix_match is not None
    commit_suffix = suffix_match.group(1)
    assert len(commit_suffix) >= 7
    assert isinstance(receipt["commit"], str)
    assert receipt["commit"].startswith(commit_suffix)

    renderer = _nl70_row_renderer()
    row = renderer(receipt)
    assert f"lane `{receipt['lane']}`" in row
    assert (
        f"{receipt['claims'][1]['coverage']['pct']:.1f}% "
        "combined line+branch coverage"
    ) in row


@pytest.mark.parametrize(
    "case,path,value,delete,expected_message",
    [
        (
            "claims-missing",
            ("claims",),
            None,
            True,
            "invalid NL-70 receipt shape: 'claims'",
        ),
        (
            "claims-not-list",
            ("claims",),
            {},
            False,
            "receipt claims must contain R0 and R1 entries",
        ),
        (
            "claims-too-short",
            ("claims",),
            [{"rigor": "R0"}],
            False,
            "receipt claims must contain R0 and R1 entries",
        ),
        (
            "R0-not-mapping",
            ("claims", 0),
            None,
            False,
            "receipt R0 and R1 claims must be objects",
        ),
        (
            "R1-not-mapping",
            ("claims", 1),
            None,
            False,
            "receipt R0 and R1 claims must be objects",
        ),
        (
            "R0-wrong-rigor",
            ("claims", 0, "rigor"),
            "R1",
            False,
            "receipt claims must be ordered R0 then R1",
        ),
        (
            "R1-wrong-rigor",
            ("claims", 1, "rigor"),
            "R0",
            False,
            "receipt claims must be ordered R0 then R1",
        ),
        (
            "coverage-not-mapping",
            ("claims", 1, "coverage"),
            [],
            False,
            "receipt R1 coverage must be an object",
        ),
        (
            "judgment-not-mapping",
            ("judgment",),
            [],
            False,
            "receipt judgment must be an object",
        ),
        (
            "r1-judgment-not-mapping",
            ("judgment", "r1"),
            [],
            False,
            "receipt judgment and artifact paths must be objects",
        ),
        (
            "resolved-not-mapping",
            ("judgment", "resolved"),
            [],
            False,
            "receipt judgment and artifact paths must be objects",
        ),
        (
            "artifact-paths-not-mapping",
            ("artifact_paths",),
            [],
            False,
            "receipt judgment and artifact paths must be objects",
        ),
        (
            "missing-required-run-id",
            ("run_id",),
            None,
            True,
            "invalid NL-70 receipt shape: 'run_id'",
        ),
    ],
)
def test_nl70_receipt_renderer_rejects_malformed_shapes(
    case, path, value, delete, expected_message
):
    receipt = json.loads(NL70_RECEIPT.read_text(encoding="utf-8"))
    if case == "claims-not-list":
        value = tuple(receipt["claims"])
    parent = receipt
    for key in path[:-1]:
        parent = parent[key]
    if delete:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value

    with pytest.raises(
        ValueError, match=rf"^{re.escape(expected_message)}$"
    ):
        _nl70_row_renderer()(receipt)


def _is_exact_top_level_tool_file(
    root: str,
    top_level_tools: set[str],
    project_root: Path = PROJECT,
) -> bool:
    return root in top_level_tools and (project_root / root).is_file()


def _tool_roots_from_source_roots(
    source_roots: list[str], top_level_tools: set[str]
) -> set[str]:
    assert source_roots.count("src") == 1
    assert len(source_roots) == len(set(source_roots))
    assert all(
        root == "src" or _is_exact_top_level_tool_file(root, top_level_tools)
        for root in source_roots
    )
    return set(source_roots) - {"src"}


def test_tester_unified_judges_or_explains_every_top_level_python_tool():
    assay = tomllib.loads(
        (PROJECT / "assay.toml").read_text(encoding="utf-8")
    )
    lane = assay["lanes"]["tester-unified"]
    source_roots = lane["judge"]["source_roots"]
    top_level_tools = {
        f"tools/{path.name}"
        for path in (PROJECT / "tools").glob("*.py")
        if path.is_file()
    }
    tool_roots = _tool_roots_from_source_roots(source_roots, top_level_tools)

    # Keep R1 scoped to the two tool files it currently judges. Other top-level
    # tools have explicit role-based exclusions so adding a tool cannot silently
    # claim complete inventory coverage without a policy decision.
    required_tool_roots = {
        "tools/jsonl-metrics.py",
        "tools/nl70_receipt_row.py",
    }
    # This test checks exact exclusion paths and nonblank reasons; semantic
    # reason quality remains reviewer-owned.
    excluded_tools = {
        "tools/count_changed_lines.py": (
            "Out-of-band evidence helper that independently recounts changed "
            "executable lines for a branch."
        ),
        "tools/pack.py": (
            "Standalone orientation-pack builder that assembles agent "
            "orientation payloads."
        ),
        "tools/remote_mutation_audit.py": (
            "Remote mutation audit worker that runs configured campaigns in a "
            "disposable tester clone."
        ),
        "tools/remote_mutation_zfs_broker.py": (
            "Host-side ZFS lifecycle broker used by remote mutation audit "
            "infrastructure."
        ),
        "tools/test_pack.py": (
            "Standalone test source for the orientation-pack builder, rather "
            "than nyxloom application source."
        ),
        "tools/extract_planner_corpus.py": (
            "Fixture-generation utility that writes the committed planner "
            "differential corpus from historical event logs."
        ),
    }

    assert "R1" in lane["rigor"]
    assert required_tool_roots <= tool_roots
    assert all(
        _is_exact_top_level_tool_file(root, top_level_tools)
        and Path(root).parent == Path("tools")
        and Path(root).suffix == ".py"
        and not any(character in root for character in "*?[]")
        for root in tool_roots
    )
    assert all(reason.strip() for reason in excluded_tools.values())
    assert tool_roots.isdisjoint(excluded_tools)
    assert set(excluded_tools).issubset(top_level_tools)
    assert top_level_tools == tool_roots | set(excluded_tools)


@pytest.mark.parametrize(
    "root",
    [
        ".",
        "src/..",
        "tools/..",
        "./tools",
        "src/../tools",
        "tools",
        str(PROJECT / "tools"),
        str(PROJECT.parent),
        str(PROJECT / "tools" / "nl70_receipt_row.py"),
        "./tools/nl70_receipt_row.py",
        "tools/../tools/nl70_receipt_row.py",
    ],
    ids=[
        "project-root",
        "src-parent-alias",
        "tools-parent-alias",
        "dot-tools-alias",
        "src-tools-parent-alias",
        "canonical-tools-directory",
        "absolute-tools-directory",
        "absolute-parent-directory",
        "absolute-tool-file",
        "dot-tool-file-alias",
        "nested-parent-tool-file-alias",
    ],
)
def test_nl70_tool_inventory_rejects_noncanonical_tools_root_aliases(root):
    top_level_tools = {
        f"tools/{path.name}"
        for path in (PROJECT / "tools").glob("*.py")
        if path.is_file()
    }

    with pytest.raises(AssertionError):
        _tool_roots_from_source_roots(["src", root], top_level_tools)


def test_nl70_tool_inventory_rejects_directory_named_python_file(tmp_path):
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "directory.py").mkdir()
    synthetic_tools = {"tools/directory.py"}

    assert not _is_exact_top_level_tool_file(
        "tools/directory.py", synthetic_tools, project_root=tmp_path
    )


def test_nl70_receipt_row_replacement_rejects_invalid_utf8():
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    report = (
        b"\xff"
        + module["RECEIPT_ROW_START"].encode()
        + b" old "
        + module["RECEIPT_ROW_END"].encode()
    )
    with pytest.raises(ValueError, match=r"^report is not valid UTF-8$"):
        module["replace_receipt_row"](report, "row")


@pytest.mark.parametrize("newline", ["\n", "\r"], ids=["lf", "cr"])
def test_nl70_receipt_row_replacement_rejects_multiline_rows(newline):
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    report = (
        module["RECEIPT_ROW_START"].encode()
        + b" old "
        + module["RECEIPT_ROW_END"].encode()
    )

    with pytest.raises(ValueError):
        module["replace_receipt_row"](report, f"first{newline}second")


def test_nl70_receipt_row_default_paths_and_report_are_current(
    monkeypatch, capsys
):
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    expected_report = (
        PROJECT
        / "nyxloom-trove"
        / "reports"
        / "nyxloom-NL70-series-report-2026-12-13.md"
    )

    assert module["PROJECT_DIR"] == PROJECT
    assert module["DEFAULT_RECEIPT"] == NL70_RECEIPT
    assert module["DEFAULT_REPORT"] == expected_report
    assert module["PROJECT_DIR"].is_dir()
    assert module["DEFAULT_RECEIPT"].is_file()
    assert module["DEFAULT_REPORT"].is_file()
    defaults = module["_parser"]().parse_args(["--check"])
    assert defaults.receipt == NL70_RECEIPT
    assert defaults.report == expected_report

    code, output = _invoke_nl70_receipt_row(["--check"], monkeypatch, capsys)

    assert code == 0
    assert output.out == ""
    assert output.err == "nl70_receipt_row: report row is current\n"


def test_nl70_receipt_row_cli_default_prints_updated_report_without_writing(
    tmp_path, monkeypatch, capsys
):
    _, receipt_path, report_path = _nl70_receipt_inputs(tmp_path)
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    start = module["RECEIPT_ROW_START"].encode()
    end = module["RECEIPT_ROW_END"].encode()
    row = module["render_nl70_receipt_row"](
        json.loads(receipt_path.read_text(encoding="utf-8"))
    )
    original = b"before\n|" + start + b" stale " + end + b"|\nafter\n"
    report_path.write_bytes(original)
    expected = b"before\n|" + start + b" " + row.encode() + b" " + end + b"|\nafter\n"

    code, output = _invoke_nl70_receipt_row(
        ["--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )

    assert code == 0
    assert output.out == expected.decode("utf-8")
    assert output.err == ""
    assert report_path.read_bytes() == original


def test_nl70_receipt_row_cli_check_current_and_stale_without_writing(
    tmp_path, monkeypatch, capsys
):
    _, receipt_path, report_path = _nl70_receipt_inputs(tmp_path)
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    start = module["RECEIPT_ROW_START"].encode()
    end = module["RECEIPT_ROW_END"].encode()
    row = module["render_nl70_receipt_row"](
        json.loads(receipt_path.read_text(encoding="utf-8"))
    ).encode()
    current = b"before\n|" + start + b" " + row + b" " + end + b"|\nafter\n"
    report_path.write_bytes(current)

    current_code, current_output = _invoke_nl70_receipt_row(
        ["--check", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )
    assert current_code == 0
    assert current_output.out == ""
    assert report_path.read_bytes() == current

    stale = b"before\n|" + start + b" stale " + end + b"|\nafter\n"
    report_path.write_bytes(stale)
    stale_code, stale_output = _invoke_nl70_receipt_row(
        ["--check", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )
    assert stale_code == 1
    assert stale_output.out == ""
    assert stale_output.err == (
        "nl70_receipt_row: report row is stale; "
        "re-run with --write (instead of --check)\n"
    )
    assert report_path.read_bytes() == stale


def test_nl70_receipt_row_cli_write_changes_only_marked_row(
    tmp_path, monkeypatch, capsys
):
    _, receipt_path, report_path = _nl70_receipt_inputs(tmp_path)
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    start = module["RECEIPT_ROW_START"].encode()
    end = module["RECEIPT_ROW_END"].encode()
    row = module["render_nl70_receipt_row"](
        json.loads(receipt_path.read_text(encoding="utf-8"))
    ).encode()
    prefix = "preserve ☃\n|".encode("utf-8") + start
    suffix = end + b"|\nafter\n"
    report_path.write_bytes(prefix + b" old row " + suffix)

    code, output = _invoke_nl70_receipt_row(
        ["--write", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )

    assert code == 0
    assert output.out == ""
    assert output.err == ""
    assert report_path.read_bytes() == prefix + b" " + row + b" " + suffix


def test_nl70_receipt_row_cli_write_current_row_does_not_rewrite_report(
    tmp_path, monkeypatch, capsys
):
    receipt, receipt_path, report_path = _nl70_receipt_inputs(tmp_path)
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    start = module["RECEIPT_ROW_START"].encode()
    end = module["RECEIPT_ROW_END"].encode()
    row = module["render_nl70_receipt_row"](receipt).encode()
    current = b"before\n|" + start + b" " + row + b" " + end + b"|\nafter\n"
    report_path.write_bytes(current)

    write_attempts = []
    write_bytes = Path.write_bytes

    def record_write(path, data):
        if path == report_path:
            write_attempts.append(data)
        return write_bytes(path, data)

    monkeypatch.setattr(Path, "write_bytes", record_write)
    code, output = _invoke_nl70_receipt_row(
        ["--write", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )

    assert code == 0
    assert output.out == ""
    assert output.err == ""
    assert write_attempts == []
    assert report_path.read_bytes() == current


@pytest.mark.parametrize(
    "report",
    [
        b"missing markers\n",
        b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> row",
        (
            b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> first "
            b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> second "
            b"<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"
        ),
        (
            b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW --> row "
            b"<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW --> then "
            b"<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"
        ),
        (
            b"<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"
            b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW -->"
        ),
        (
            b"<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW -->\nrow\n"
            b"<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"
        ),
    ],
)
def test_nl70_receipt_row_cli_rejects_malformed_markers_without_writing(
    tmp_path, monkeypatch, capsys, report
):
    _, receipt_path, report_path = _nl70_receipt_inputs(tmp_path)
    report_path.write_bytes(report)

    code, output = _invoke_nl70_receipt_row(
        ["--write", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert output.out == ""
    assert report_path.read_bytes() == report


def test_nl70_receipt_row_cli_invalid_input_and_conflicting_flags_do_not_write(
    tmp_path, monkeypatch, capsys
):
    receipt_path = tmp_path / "receipt.json"
    report_path = tmp_path / "series-report.md"
    receipt_path.write_text("not JSON", encoding="utf-8")
    original = b"unchanged report"
    report_path.write_bytes(original)

    invalid_code, invalid_output = _invoke_nl70_receipt_row(
        ["--check", "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )
    assert invalid_code == 2
    assert invalid_output.out == ""
    assert report_path.read_bytes() == original

    read_error_code, read_error_output = _invoke_nl70_receipt_row(
        [
            "--check",
            "--receipt",
            str(tmp_path / "missing-receipt.json"),
            "--report",
            str(report_path),
        ],
        monkeypatch,
        capsys,
    )
    assert read_error_code == 2
    assert read_error_output.out == ""
    assert report_path.read_bytes() == original

    valid_receipt = json.loads(NL70_RECEIPT.read_text(encoding="utf-8"))
    receipt_path.write_text(json.dumps(valid_receipt), encoding="utf-8")
    conflicting_code, conflicting_output = _invoke_nl70_receipt_row(
        [
            "--write",
            "--check",
            "--receipt",
            str(receipt_path),
            "--report",
            str(report_path),
        ],
        monkeypatch,
        capsys,
    )
    assert conflicting_code == 2
    assert conflicting_output.out == ""
    assert report_path.read_bytes() == original


@pytest.mark.parametrize("mode", ["--check", "--write"], ids=["check", "write"])
def test_nl70_receipt_row_cli_rejects_valid_non_object_json_without_writing(
    mode, tmp_path, monkeypatch, capsys
):
    receipt_path = tmp_path / "receipt.json"
    report_path = tmp_path / "series-report.md"
    receipt_path.write_text("[]", encoding="utf-8")
    module = runpy.run_path(str(NL70_RECEIPT_TOOL))
    original = (
        b"before\n|"
        + module["RECEIPT_ROW_START"].encode()
        + b" stale "
        + module["RECEIPT_ROW_END"].encode()
        + b"|\nafter\n"
    )
    report_path.write_bytes(original)

    code, output = _invoke_nl70_receipt_row(
        [mode, "--receipt", str(receipt_path), "--report", str(report_path)],
        monkeypatch,
        capsys,
    )

    assert code == 2
    assert output.out == ""
    assert output.err == "nl70_receipt_row: receipt JSON must contain an object\n"
    assert report_path.read_bytes() == original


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
