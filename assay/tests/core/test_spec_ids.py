"""Keep public SPEC pointers and implementation citations mechanically sound."""

from __future__ import annotations

import re


SPEC_ID = re.compile(r"[A-Z]+-\d{3,}\Z")
SPEC_BOLD_BULLET = re.compile(r"^[ \t]*[-*+][ \t]+\*\*(.*?)(\*\*|$)", re.MULTILINE)
SPEC_REFERENCE = re.compile(r"\bSPEC\b\s+(?:[*`_\[]\s*)*(\S+)")
CITATION = re.compile(
    r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+):"
    r"(\d+(?:-\d+)?(?:,\s*\d+(?:-\d+)?)*)"
)
SPEC_EXEMPTIONS = {
    "PUR-030": "SPEC states the rigor definitions without a code citation.",
}


def _chapter_prefixes(spec_text: str) -> set[str]:
    section = re.search(
        r"^## 0\. How to read this document(?P<body>.*?)(?=^## |\Z)",
        spec_text,
        re.MULTILINE | re.DOTALL,
    )
    if section is None:
        return set()
    match = re.search(r"prefix names\s+the\s+chapter\s*\(([^)]+)\)", section["body"])
    return set(re.findall(r"[A-Z]+", match[1])) if match else set()


def validate_spec(
    spec_text: str,
    documents: dict[str, str],
    files: dict[str, str],
) -> tuple[list[str], dict[str, int]]:
    """Return contract violations and parser counts using supplied text only."""
    errors: list[str] = []
    counts = {"ids": 0, "citations": 0, "references": 0}
    prefixes = _chapter_prefixes(spec_text)
    section_one = re.search(r"^## 1\b.*$", spec_text, re.MULTILINE)
    section_text = spec_text[section_one.end():] if section_one else ""
    requirement_starts = []
    for match in SPEC_BOLD_BULLET.finditer(section_text):
        requirement_id = match[1].strip()
        requirement_starts.append((match.start(), requirement_id))
        if match[2] != "**":
            errors.append(f"malformed requirement id: {requirement_id} (unclosed bold token)")
    counts["ids"] = 0
    seen: set[str] = set()
    for _, requirement_id in requirement_starts:
        if not SPEC_ID.fullmatch(requirement_id):
            errors.append(f"malformed requirement id: {requirement_id}")
            continue
        counts["ids"] += 1
        if requirement_id in seen:
            errors.append(f"duplicate requirement id: {requirement_id}")
        seen.add(requirement_id)
        if requirement_id.split("-", 1)[0] not in prefixes:
            errors.append(f"unknown chapter prefix: {requirement_id}")

    for name, document in documents.items():
        for match in SPEC_REFERENCE.finditer(document):
            # (B615) A linked reference carries its Markdown destination in the
            # same capture: `SPEC [ABC-010](SPEC.md#x)` and `[SPEC ABC-010](SPEC.md)`
            # both put `](...)` after the id, and `SPEC [ABC-010][ref]` puts `][`.
            # The rule is about the label, so cut the token before the existing
            # right-strip rather than changing which names count as attempts.
            # (B626) The destination itself is not validated: a link that points
            # elsewhere passes.
            requirement_id = re.split(r"\]\(|\]\[", match[1], maxsplit=1)[0].rstrip("*`_])}.,;:!?")
            is_attempt = bool(re.match(r"^[A-Za-z]+(?:[-_]\d|\d)", requirement_id)) or any(
                requirement_id.startswith(prefix + separator)
                for prefix in prefixes
                for separator in "-_"
            )
            if not is_attempt:
                continue
            counts["references"] += 1
            if requirement_id not in seen:
                errors.append(f"{name}: unknown or malformed reference: {requirement_id}")

    for index, (start, requirement_id) in enumerate(requirement_starts):
        end = requirement_starts[index + 1][0] if index + 1 < len(requirement_starts) else len(section_text)
        block = section_text[start:end]
        if not SPEC_ID.fullmatch(requirement_id):
            continue
        heading = block.splitlines()[0]
        if re.search(
            r"\*\*" + re.escape(requirement_id) + r"\*\*\s*(?:PLANNED\b|WITHDRAWN\b)",
            heading,
        ):
            continue
        citations = list(CITATION.finditer(block))
        counts["citations"] += len(citations)
        has_code_citation = any(citation[1].startswith("src/") for citation in citations)
        if not has_code_citation and requirement_id not in SPEC_EXEMPTIONS:
            errors.append(f"missing code citation: {requirement_id}")
        for citation in citations:
            path, line_spec = citation.groups()
            content = files.get(path)
            if content is None:
                errors.append(f"{requirement_id}: missing citation file: {path}")
                continue
            line_count = len(content.splitlines())
            for item in line_spec.split(","):
                bounds = item.strip().split("-", 1)
                start = int(bounds[0])
                end = int(bounds[1]) if len(bounds) == 2 else start
                if start > end:
                    errors.append(f"{requirement_id}: reversed citation range in {path}: {item.strip()}")
                for line_number in (start, end):
                    if line_number < 1 or line_number > line_count:
                        errors.append(
                            f"{requirement_id}: citation line outside {path} (1-{line_count}): {line_number}"
                        )
    return errors, counts


def test_synthetic_inputs_fail_each_rule() -> None:
    duplicate = """## 0. How to read this document
- The prefix names the chapter (ABC).
## 1. Requirements
- **ABC-010** text. `src/a.py:1`
- **ABC-010** repeated. `src/a.py:1`
"""
    errors, _ = validate_spec(duplicate, {}, {"src/a.py": "one\n"})
    assert any("duplicate requirement id" in error for error in errors)

    malformed = """## 0. How to read this document
- The prefix names the chapter (ABC).
## 1. Requirements
- **ABC-010** no citation here
- **LIV-60** malformed.
- **LIV-060a** malformed and is a block boundary. `src/a.py:1`
- **ABC-020** implemented. `src/a.py:1`
- **LIV_060** malformed.
- **liv-070** malformed.
"""
    errors, counts = validate_spec(malformed, {}, {"src/a.py": "one\n"})
    assert counts["ids"] == 2
    assert any("malformed requirement id: LIV-60" in error for error in errors)
    assert any("malformed requirement id: LIV-060a" in error for error in errors)
    assert any("malformed requirement id: LIV_060" in error for error in errors)
    assert any("malformed requirement id: liv-070" in error for error in errors)
    assert any("missing code citation: ABC-010" in error for error in errors)

    borrowed_citation = malformed.replace(
        "- **ABC-010** no citation here\n- **LIV-60** malformed.\n- **LIV-060a** malformed and is a block boundary. `src/a.py:1`",
        "- **ABC-010** no citation here\n- **LIV-060a** text. `src/a.py:1`",
    )
    errors, _ = validate_spec(borrowed_citation, {}, {"src/a.py": "one\n"})
    assert any("malformed requirement id: LIV-060a" in error for error in errors)
    assert any("missing code citation: ABC-010" in error for error in errors)

    valid = """## 0. How to read this document
- The prefix names the chapter (ABC).
## 1. Requirements
- **ABC-010** text. `src/a.py:1`
"""
    errors, _ = validate_spec(valid, {"README.md": "SPEC XYZ-010 and SPEC ABC-1"}, {"src/a.py": "one\n"})
    assert any("unknown or malformed reference: XYZ-010" in error for error in errors)
    assert any("unknown or malformed reference: ABC-1" in error for error in errors)

    wrapped_references = {
        "README.md": "SPEC\n**ABC-010** and SPEC `ABC-010` and SPEC [ABC-010]. Ordinary SPEC prose."
    }
    errors, counts = validate_spec(valid, wrapped_references, {"src/a.py": "one\n"})
    assert not errors
    assert counts["references"] == 3

    linked_references = {
        "README.md": (
            "SPEC [ABC-010](SPEC.md#abc-010) and [SPEC ABC-010](SPEC.md) "
            "and SPEC [ABC-010][ref]."
        )
    }
    errors, counts = validate_spec(valid, linked_references, {"src/a.py": "one\n"})
    assert not errors
    assert counts["references"] == 3

    # (B626) Only the label is checked; any destination is accepted.
    other_destinations = {
        "README.md": "SPEC [ABC-010](other.md) and SPEC [ABC-010](SPEC.md#other-id)."
    }
    errors, counts = validate_spec(valid, other_destinations, {"src/a.py": "one\n"})
    assert not errors
    assert counts["references"] == 2

    linked_must_fail = {
        "README.md": "SPEC [ABC-010x](SPEC.md#abc-010) and [SPEC ABC-010x](SPEC.md)"
    }
    errors, counts = validate_spec(valid, linked_must_fail, {"src/a.py": "one\n"})
    assert counts["references"] == 2
    assert any("unknown or malformed reference: ABC-010x" in error for error in errors)

    malformed_references = {
        "docs/CONSUMERS.md": "SPEC RIG_010; SPEC RIG-1; SPEC **RIG-999**"
    }
    errors, _ = validate_spec(valid, malformed_references, {"src/a.py": "one\n"})
    assert any("unknown or malformed reference: RIG_010" in error for error in errors)
    assert any("unknown or malformed reference: RIG-1" in error for error in errors)
    assert any("unknown or malformed reference: RIG-999" in error for error in errors)
    trailing_letter_reference = {"README.md": "SPEC RIG-010x"}
    errors, _ = validate_spec(valid, trailing_letter_reference, {"src/a.py": "one\n"})
    assert any("unknown or malformed reference: RIG-010x" in error for error in errors)

    missing_citation = valid.replace(" `src/a.py:1`", "")
    errors, _ = validate_spec(missing_citation, {}, {"src/a.py": "one\n"})
    assert any("missing code citation" in error for error in errors)

    missing_file = valid.replace("src/a.py", "src/missing.py")
    errors, _ = validate_spec(missing_file, {}, {})
    assert any("missing citation file" in error for error in errors)

    docs_only = valid.replace("src/a.py:1", "docs/guide.md:1")
    errors, _ = validate_spec(docs_only, {}, {"docs/guide.md": "one\n"})
    assert any("missing code citation: ABC-010" in error for error in errors)

    reversed_range = valid.replace("src/a.py:1", "src/a.py:9-3")
    errors, _ = validate_spec(reversed_range, {}, {"src/a.py": "one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\nnine\n"})
    assert any("reversed citation range" in error for error in errors)

    listed_ranges = valid.replace("src/a.py:1", "src/a.py:1-2, 3")
    errors, counts = validate_spec(
        listed_ranges, {}, {"src/a.py": "one\ntwo\nthree\n"}
    )
    assert not errors
    assert counts["citations"] == 1

    status_blocks = """## 0. How to read this document
- The prefix names the chapter (ABC).
## 1. Requirements
- **ABC-010** PLANNED. docs/plan.md:1
- **ABC-020** WITHDRAWN (2026-01-01, reason).
- **ABC-030** implemented but has no citation
"""
    errors, _ = validate_spec(
        status_blocks,
        {},
        {"docs/plan.md": "plan\n"},
    )
    assert not any("missing code citation: ABC-010" in error for error in errors)
    assert not any("missing code citation: ABC-020" in error for error in errors)
    assert any("missing code citation: ABC-030" in error for error in errors)

    past_end = valid.replace(":1", ":2")
    errors, _ = validate_spec(past_end, {}, {"src/a.py": "one\n"})
    assert any("citation line outside" in error for error in errors)


def test_real_spec_ids_and_citations_parse() -> None:
    from pathlib import Path

    assay_root = Path(__file__).resolve().parents[2]
    spec_text = (assay_root / "docs/SPEC.md").read_text()
    documents = {
        name: (assay_root / path).read_text()
        for name, path in {
            "README.md": "README.md",
            "docs/CONSUMERS.md": "docs/CONSUMERS.md",
            "docs/DESIGN-GUIDE.md": "docs/DESIGN-GUIDE.md",
        }.items()
    }
    citation_paths = {match[1] for match in CITATION.finditer(spec_text)}
    files = {
        path: (assay_root / path).read_text()
        for path in citation_paths
        if (assay_root / path).is_file()
    }
    errors, counts = validate_spec(spec_text, documents, files)
    assert counts["ids"] > 0
    assert counts["citations"] > 0
    assert counts["references"] > 0
    assert not errors, "\n".join(errors)
