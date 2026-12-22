"""README document links must reach the document that owns the capability."""

from __future__ import annotations

import re
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
README = PROJECT / "README.md"
CONSUMERS = PROJECT / "docs" / "CONSUMERS.md"
USAGE_BULLET = "Session-family usage report"
USAGE_TARGET = "docs/CONSUMERS.md#extract-a-session-family-usage-report"


def _slug(heading: str) -> str:
    """GitHub heading slug, the same rule test_usage_documentation.py uses."""
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[^\w -]", "", text.lower())
    return re.sub(r"\s+", "-", text.strip())


def _section(text: str, heading: str) -> str:
    """Return the body of the first level-2 section named *heading*."""
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)",
        text, flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, f"README has no '## {heading}' section"
    return match.group(1)


def _anchor_section(text: str, anchor: str) -> str:
    """Return the body of the heading whose GitHub slug equals *anchor*."""
    headings = list(re.finditer(r"^(#{1,6})\s+(.+?)\s*#*\s*$", text, flags=re.MULTILINE))
    for index, heading in enumerate(headings):
        if _slug(heading.group(2)) != anchor:
            continue
        level = len(heading.group(1))
        end = len(text)
        for later in headings[index + 1:]:
            if len(later.group(1)) <= level:
                end = later.start()
                break
        return text[heading.end():end]
    raise AssertionError(f"no heading with slug {anchor!r}")


def test_readme_session_family_usage_bullet_links_to_the_adoption_section():
    """N3: the README's feature bullet must reach the document that describes it.

    A `docs/USAGE.md` pointer promises a section that document does not carry;
    the WHAT/WHY/HOW live in `docs/CONSUMERS.md`, whose heading exists already.
    """
    readme = README.read_text(encoding="utf-8")
    documents = _section(readme, "Documents")
    bullets = re.findall(
        r"^- \[([^\]]+)\]\(([^)\s]+)\)", documents, flags=re.MULTILINE,
    )
    targets = [target for label, target in bullets if label == USAGE_BULLET]
    assert len(targets) == 1, (
        "README's Documents section must carry exactly one "
        f"{USAGE_BULLET!r} bullet"
    )
    assert targets[0] == USAGE_TARGET

    consumers = CONSUMERS.read_text(encoding="utf-8")
    anchor = USAGE_TARGET.partition("#")[2]
    body = _anchor_section(consumers, anchor)
    assert "nyxloom-harness extract-usage" in body
